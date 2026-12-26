#!/usr/bin/env python3
"""Mac native XNU baseline recorder and HackiOS host ABI regression runner.

Modes:
  record [probe...]     Run Mac native probes twice (determinism check) and write
                        tools/abi/expected/<probe>.txt from this Mac's XNU/APFS/Metal.
  xnu [probe...]        Run Mac native probes and verify strict 0-deviation match
                        against tools/abi/expected/<probe>.txt.
  host [probe...]       Compile and run HackiOS host implementations (real kernel
                        apfs_write.c on fresh mkapfs.py images; real extracted
                        AnnibaleMetalDevice methods from annibalemetal_{device_caps,texture}.inc)
                        and compare against expected/<probe>.txt using two-way deviations.txt.
  build-ios [probe...]  Cross-compile arm64e iOS probe binaries into out/abi-ios/ for
                        optional live K90 execution (never touches device tools).
"""
import argparse
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ABI_DIR = Path(__file__).resolve().parent
ROOT = ABI_DIR.parents[1]
KERNEL = ROOT / "hackios-xnu-kernel"
USERLAND = ROOT / "hackios-xnu-userland"
PROBES_DIR = ABI_DIR / "probes"
EXPECTED_DIR = ABI_DIR / "expected"
DEVIATIONS_FILE = ABI_DIR / "deviations.txt"

sys.path.insert(0, str(ABI_DIR))
import abi_compare  # noqa: E402

ALL_PROBES = ("apfs_write", "apfs_clone", "metal_caps", "el0_timer")
HOST_PROBES = ("apfs_write", "apfs_clone", "metal_caps")


def extract_objc_method(path: Path, signature_prefix: str) -> str:
    """Extract a complete Objective-C method body starting with signature_prefix."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip().startswith(signature_prefix):
            start = i
            break
    if start is None:
        raise RuntimeError(f"method {signature_prefix!r} not found in {path}")
    out = []
    depth = 0
    saw_open = False
    for line in lines[start:]:
        out.append(line)
        for ch in line:
            if ch == "{":
                depth += 1
                saw_open = True
            elif ch == "}":
                depth -= 1
        if saw_open and depth == 0:
            return "\n".join(out)
    raise RuntimeError(f"unterminated method {signature_prefix!r} in {path}")


def build_mac_probe(probe: str, work: Path) -> Path:
    exe = work / f"{probe}_mac"
    if probe in ("apfs_write", "apfs_clone", "el0_timer"):
        src = PROBES_DIR / f"{probe}_mac.c"
        subprocess.run(
            ["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
             f"-I{ABI_DIR}", str(src), "-o", str(exe)],
            check=True,
        )
    elif probe == "metal_caps":
        src = PROBES_DIR / "metal_caps_mac.m"
        subprocess.run(
            ["clang", "-fobjc-arc", "-O2", "-Wall", "-Wextra", "-Werror",
             f"-I{ABI_DIR}", str(src), "-framework", "Foundation", "-framework", "Metal",
             "-o", str(exe)],
            check=True,
        )
    else:
        raise ValueError(f"unknown probe {probe}")
    return exe


def run_mac_probe(probe: str, work: Path) -> str:
    exe = build_mac_probe(probe, work)
    cmd = [str(exe), str(work)] if probe.startswith("apfs_") else [str(exe)]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    return res.stdout


def build_apfs_hackios_probe(probe: str, work: Path) -> Path:
    """Compile a HackiOS host probe directly against real kernel apfs_write.c."""
    src_dir = KERNEL / "xnu/files/bsd/miscfs/apfs"
    tools_dir = USERLAND / "tools/apfs"
    exe = work / f"{probe}_hackios"
    deflate_o = work / "apfs_deflate.o"
    if not deflate_o.is_file():
        subprocess.run(
            ["cc", "-std=c11", "-O2", "-Wall", "-Wextra", "-Wno-sign-compare",
             "-Wno-unused-parameter", f"-I{tools_dir / 'host-shim'}",
             "-c", "-o", str(deflate_o), str(src_dir / "apfs_deflate.c")],
            check=True,
        )
    crypto_flags = (
        [f"-I{tools_dir / 'host-shim/commoncrypto'}"]
        if sys.platform == "darwin"
        else ["-include", str(tools_dir / "host-shim/linux/compat.h")]
    )
    libs = ["-lz", "-pthread"] if sys.platform == "darwin" else ["-lz", "-lcrypto", "-pthread"]
    subprocess.run(
        [
            "cc", "-std=c11", "-D_DEFAULT_SOURCE", "-O1", "-g",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
            "-Wall", "-Wextra", "-Wno-unused-parameter",
            f"-I{src_dir}", f"-I{tools_dir}", f"-I{ABI_DIR}",
            *crypto_flags,
            "-o", str(exe),
            str(PROBES_DIR / f"{probe}_hackios.c"),
            str(tools_dir / "img.c"),
            str(src_dir / "apfs_lib.c"),
            str(src_dir / "apfs_write.c"),
            str(src_dir / "apfs_store.c"),
            str(src_dir / "apfs_zbitmap.c"),
            str(deflate_o),
            *libs,
        ],
        check=True,
    )
    return exe


def run_apfs_hackios_probe(probe: str, work: Path) -> str:
    exe = build_apfs_hackios_probe(probe, work)
    img = work / f"{probe}.apfs"
    empty = work / f"{probe}-empty"
    empty.mkdir(exist_ok=True)
    subprocess.run(
        [sys.executable, str(USERLAND / "tools/apfs/mkapfs.py"),
         "--blocks", "4096", "-o", str(img), f"AbiData={empty}"],
        stdout=subprocess.DEVNULL, check=True,
    )
    res = subprocess.run([str(exe), str(img)], capture_output=True, text=True, check=True)
    # Also verify apfsck -cw on the mutated image when built on host.
    apfsck = USERLAND / "xnu-deps/build/apfsprogs/apfsck/apfsck"
    if apfsck.is_file():
        chk = subprocess.run([str(apfsck), "-cw", str(img)], capture_output=True, text=True, check=False)
        if chk.returncode != 0:
            raise RuntimeError(f"apfsck -cw failed after {probe}_hackios: {chk.stdout}{chk.stderr}")
    return res.stdout


def run_metal_hackios_probe(work: Path) -> str:
    """Extract and run real AnnibaleMetalDevice capability & alignment methods."""
    caps_inc = KERNEL / "tools/userland-driver/annibalemetal_device_caps.inc"
    tex_inc = KERNEL / "tools/userland-driver/annibalemetal_texture.inc"

    methods = [
        extract_objc_method(caps_inc, "- (MTLSize)maxThreadsPerThreadgroup"),
        extract_objc_method(caps_inc, "- (NSUInteger)maxThreadgroupMemoryLength"),
        extract_objc_method(caps_inc, "- (BOOL)hasUnifiedMemory"),
        extract_objc_method(caps_inc, "- (BOOL)isDepth24Stencil8PixelFormatSupported"),
        extract_objc_method(caps_inc, "- (BOOL)supportsSampleCount:"),
        extract_objc_method(tex_inc, "- (NSUInteger)minimumLinearTextureAlignmentForPixelFormat:"),
        extract_objc_method(tex_inc, "- (NSUInteger)minimumTextureBufferAlignmentForPixelFormat:"),
    ]

    harness = work / "metal_caps_hackios.m"
    harness.write_text(
        "#import <Foundation/Foundation.h>\n"
        "#import <Metal/Metal.h>\n"
        "#include <stdlib.h>\n"
        '#include "abi_record.h"\n\n'
        "@interface FakeSuperMTLDevice : NSObject\n"
        "- (NSUInteger)minimumLinearTextureAlignmentForPixelFormat:(MTLPixelFormat)format;\n"
        "- (BOOL)supportsSampleCount:(NSUInteger)count;\n"
        "- (BOOL)supportsTextureSampleCount:(NSUInteger)count;\n"
        "@end\n"
        "@implementation FakeSuperMTLDevice\n"
        "- (NSUInteger)minimumLinearTextureAlignmentForPixelFormat:(MTLPixelFormat)format {\n"
        "\treturn format == MTLPixelFormatInvalid ? 0 : 16;\n"
        "}\n"
        "- (BOOL)supportsSampleCount:(NSUInteger)count { (void)count; return NO; }\n"
        "- (BOOL)supportsTextureSampleCount:(NSUInteger)count { return [self supportsSampleCount:count]; }\n"
        "@end\n\n"
        "@interface AnnibaleMetalHostProbe : FakeSuperMTLDevice\n"
        "@end\n"
        "@implementation AnnibaleMetalHostProbe\n"
        + "\n".join(methods)
        + "\n@end\n\n"
        "int main(void) {\n"
        "\t@autoreleasepool {\n"
        "\t\tunsetenv(\"ANNIBALE_MSAA\");\n"
        "\t\tAnnibaleMetalHostProbe *dev = [[AnnibaleMetalHostProbe alloc] init];\n"
        "\t\tMTLSize tg = [dev maxThreadsPerThreadgroup];\n"
        '\t\tabi_record("device.unified_memory", "%d", [dev hasUnifiedMemory] ? 1 : 0);\n'
        '\t\tabi_record("device.max_threads_per_tg", "%lux%lux%lu", (unsigned long)tg.width, (unsigned long)tg.height, (unsigned long)tg.depth);\n'
        '\t\tabi_record("device.max_tg_memory_bytes", "%lu", (unsigned long)[dev maxThreadgroupMemoryLength]);\n'
        '\t\tabi_record("device.depth24_stencil8", "%d", [dev isDepth24Stencil8PixelFormatSupported] ? 1 : 0);\n'
        '\t\tabi_record("device.sample_count_1", "%d", [dev supportsTextureSampleCount:1] ? 1 : 0);\n'
        '\t\tabi_record("device.sample_count_2", "%d", [dev supportsTextureSampleCount:2] ? 1 : 0);\n'
        '\t\tabi_record("device.sample_count_4", "%d", [dev supportsTextureSampleCount:4] ? 1 : 0);\n'
        '\t\tabi_record("device.sample_count_8", "%d", [dev supportsTextureSampleCount:8] ? 1 : 0);\n'
        "\t\tconst struct { const char *name; MTLPixelFormat fmt; } fmts[] = {\n"
        '\t\t\t{ "r8_unorm",      MTLPixelFormatR8Unorm },\n'
        '\t\t\t{ "rg8_unorm",     MTLPixelFormatRG8Unorm },\n'
        '\t\t\t{ "rgba8_unorm",   MTLPixelFormatRGBA8Unorm },\n'
        '\t\t\t{ "bgra8_unorm",   MTLPixelFormatBGRA8Unorm },\n'
        '\t\t\t{ "bgra8_srgb",    MTLPixelFormatBGRA8Unorm_sRGB },\n'
        '\t\t\t{ "rgb10a2_unorm", MTLPixelFormatRGB10A2Unorm },\n'
        '\t\t\t{ "bgr10a2_unorm", MTLPixelFormatBGR10A2Unorm },\n'
        '\t\t\t{ "rg32_float",    MTLPixelFormatRG32Float },\n'
        '\t\t\t{ "rgba16_float",  MTLPixelFormatRGBA16Float },\n'
        '\t\t\t{ "rgba32_float",  MTLPixelFormatRGBA32Float },\n'
        "\t\t};\n"
        "\t\tfor (size_t i = 0; i < sizeof(fmts) / sizeof(fmts[0]); i++) {\n"
        "\t\t\tchar k[64];\n"
        "\t\t\tNSUInteger lin = [dev minimumLinearTextureAlignmentForPixelFormat:fmts[i].fmt];\n"
        '\t\t\tsnprintf(k, sizeof(k), "linear_align.%s", fmts[i].name);\n'
        '\t\t\tabi_record(k, "%lu", (unsigned long)lin);\n'
        "\t\t}\n"
        '\t\tabi_record("texbuf_align.equals_linear_rgba8", "%d", [dev minimumTextureBufferAlignmentForPixelFormat:MTLPixelFormatRGBA8Unorm] == [dev minimumLinearTextureAlignmentForPixelFormat:MTLPixelFormatRGBA8Unorm] ? 1 : 0);\n'
        '\t\tabi_record("texbuf_align.equals_linear_rgba16f", "%d", [dev minimumTextureBufferAlignmentForPixelFormat:MTLPixelFormatRGBA16Float] == [dev minimumLinearTextureAlignmentForPixelFormat:MTLPixelFormatRGBA16Float] ? 1 : 0);\n'
        '\t\tabi_record("texbuf_align.equals_linear_rgba32f", "%d", [dev minimumTextureBufferAlignmentForPixelFormat:MTLPixelFormatRGBA32Float] == [dev minimumLinearTextureAlignmentForPixelFormat:MTLPixelFormatRGBA32Float] ? 1 : 0);\n'
        "\t\tabi_end();\n"
        "\t}\n"
        "\treturn 0;\n"
        "}\n",
        encoding="utf-8",
    )
    exe = work / "metal_caps_hackios"
    subprocess.run(
        [
            "clang", "-fobjc-arc", "-O1", "-g",
            "-fsanitize=address,undefined", "-fno-sanitize-recover=all",
            "-Wall", "-Wextra", "-Werror", f"-I{ABI_DIR}",
            str(harness), "-framework", "Foundation", "-framework", "Metal",
            "-o", str(exe),
        ],
        check=True,
    )
    res = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
    return res.stdout


def verify_el0_timer_binary(exe: Path) -> None:
    """Confirm the compiled arm64/arm64e binary emits real MRS CNTFRQ_EL0 and CNTVCT_EL0."""
    dis = subprocess.check_output(["xcrun", "objdump", "-d", str(exe)], text=True)
    for reg in ("CNTFRQ_EL0", "CNTVCT_EL0"):
        if not re.search(rf"\bmrs\s+x\d+,\s*{reg}\b", dis, re.IGNORECASE):
            raise RuntimeError(f"{exe} missing expected 'mrs xN, {reg}' instruction in disassembly")


def build_ios_probes(probes: list[str], out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    for probe in probes:
        dst = out_dir / f"abi_{probe}"
        if probe in ("apfs_write", "apfs_clone", "el0_timer"):
            src = PROBES_DIR / f"{probe}_mac.c"
            cmd = [
                "xcrun", "--sdk", "iphoneos", "clang", "-arch", "arm64e",
                "-mios-version-min=17.0", "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                f"-I{ABI_DIR}", str(src), "-o", str(dst),
            ]
        else:
            src = PROBES_DIR / "metal_caps_mac.m"
            cmd = [
                "xcrun", "--sdk", "iphoneos", "clang", "-arch", "arm64e",
                "-mios-version-min=17.0", "-fobjc-arc", "-O2", "-Wall", "-Wextra", "-Werror",
                f"-I{ABI_DIR}", str(src), "-framework", "Foundation", "-framework", "Metal",
                "-o", str(dst),
            ]
        subprocess.run(cmd, check=True)
        if probe == "el0_timer":
            verify_el0_timer_binary(dst)
        print(f"BUILT iOS arm64e: {dst}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=("record", "xnu", "host", "build-ios"))
    ap.add_argument("probes", nargs="*", help="Subset of probes (default: all)")
    ap.add_argument("--ios-out", type=Path, default=ROOT / "out/abi-ios", help="Output dir for build-ios")
    args = ap.parse_args()

    default_probes = HOST_PROBES if args.mode == "host" else ALL_PROBES
    probes = list(args.probes) if args.probes else list(default_probes)
    for p in probes:
        if p not in ALL_PROBES:
            print(f"run-abi: unknown probe {p!r} (valid: {', '.join(ALL_PROBES)})", file=sys.stderr)
            return 2
        if args.mode == "host" and p not in HOST_PROBES:
            print(
                f"run-abi: probe {p!r} requires real ARM64 EL0 execution on device "
                f"(build via 'build-ios {p}' and run out/abi-ios/abi_{p} on K90)",
                file=sys.stderr,
            )
            return 2

    if args.mode == "build-ios":
        return build_ios_probes(probes, args.ios_out)

    devs = (
        abi_compare.parse_deviations(DEVIATIONS_FILE.read_text(encoding="utf-8"), str(DEVIATIONS_FILE))
        if DEVIATIONS_FILE.is_file()
        else {}
    )
    failures = 0

    with tempfile.TemporaryDirectory(prefix="hackios-abi-") as td:
        work = Path(td)
        if args.mode == "record":
            EXPECTED_DIR.mkdir(parents=True, exist_ok=True)
            for probe in probes:
                r1 = run_mac_probe(probe, work)
                r2 = run_mac_probe(probe, work)
                rec1 = abi_compare.parse_records(r1, f"{probe}#1")
                rec2 = abi_compare.parse_records(r2, f"{probe}#2")
                if rec1 != rec2:
                    print(f"FAIL {probe}: non-deterministic Mac XNU recording!", file=sys.stderr)
                    failures += 1
                    continue
                out_file = EXPECTED_DIR / f"{probe}.txt"
                out_file.write_text(r1, encoding="utf-8")
                print(f"RECORDED {probe}: {len(rec1)} keys -> {out_file.relative_to(ROOT)}")
            return 1 if failures else 0

        for probe in probes:
            exp_path = EXPECTED_DIR / f"{probe}.txt"
            if not exp_path.is_file():
                print(f"FAIL {probe}: missing baseline {exp_path}", file=sys.stderr)
                failures += 1
                continue
            expected = abi_compare.parse_records(exp_path.read_text(encoding="utf-8"), str(exp_path))
            if args.mode == "xnu":
                actual_raw = run_mac_probe(probe, work)
                strict = True
            else:
                if probe.startswith("apfs_"):
                    actual_raw = run_apfs_hackios_probe(probe, work)
                else:
                    actual_raw = run_metal_hackios_probe(work)
                strict = False
            actual = abi_compare.parse_records(actual_raw, f"{probe}({args.mode})")
            errs, matched = abi_compare.compare_probe(probe, expected, actual, devs, strict_xnu=strict)
            if errs:
                failures += 1
                for e in errs:
                    print(f"FAIL {e}", file=sys.stderr)
            else:
                suffix = f" ({matched} documented deviations)" if matched else ""
                print(f"PASS {probe} [{args.mode}]: {len(expected)} keys verified{suffix}")

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
