#!/usr/bin/env python3
"""Run the host tests of top-level tools, hackios-xnu-kernel and hackios-xnu-userland without a device.

Each test runs as its own process from its repository root. fastboot and adb on PATH are
replaced by stubs that fail and record the call, and ANDROID_SERIAL is cleared: a test
that reaches for a device is reported as failed. A test exits 0 on success and 77 when an
optional input is missing (reported as SKIP); any other status is a failure.

Tests that compare production code with external sources run only when the inputs are set:
  ADRENO8_GRAPHICS_DIR       graphics-kernel sources, pin in test-adreno8-gpu.py (gpu, hfi-layout,
                             vrb, and global-fault/halt/hwcg-inherited/sqe-halt/sqe-markers/ucode-mapping)
  ADRENO8_KGSL_MODULE        annibale msm_kgsl.ko, SHA-256 in test-adreno8-gpu.py (gpu and the six above)
  ADRENO8_VENDOR_KERNEL_DIR  vendor kernel tree containing drivers/clk/qcom (clock)
  ADRENO8_MICODE_DIR         MiCode Xiaomi_Kernel_OpenSource annibale-w-oss tree (aperture, early-tlb)
  ADRENO8_MAINLINE_DIR       Linux adreno sources, pin in test-adreno8-ordinary.py (ordinary)
  IR3_MESA_ARCHIVE           mesa-26.2.5.tar.xz (ir3 regressions; Python packages and tools
                             are listed in hackios-xnu-userland/tools/mesa/tests/README.md)
The XNU source that xnu26/apply.sh fetches enables test-video-scroll.py, test-fsid-lookup.py
and the kernel-flag build of test_mc_ce_crypto.py; APFS_IMAGE enables the image steps of
tools/apfs/run-tests.sh.

Usage: python3 tools/run-host-tests.py [SUBSTRING ...]   (run the tests whose path contains one)
"""
import argparse
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KERNEL = ROOT / "hackios-xnu-kernel"
USERLAND = ROOT / "hackios-xnu-userland"
SKIP = 77
TIMEOUT = 600

GPU_INPUTS = [("ADRENO8_GRAPHICS_DIR", "--vendor-dir"), ("ADRENO8_KGSL_MODULE", "--kgsl-module")]
IR3_TESTS = ("test-ir3-output-contracts.py", "test-ir3-uclz.py", "test-ir3-a830-fixes.py")
INPUTS = {
    **{name: GPU_INPUTS for name in (
        "test-adreno8-gpu.py", "test-adreno8-global-fault.py", "test-adreno8-halt.py",
        "test-adreno8-hwcg-inherited.py", "test-adreno8-sqe-halt.py", "test-adreno8-sqe-markers.py",
        "test-adreno8-ucode-mapping.py")},
    "test-adreno8-hfi-layout.py": [("ADRENO8_GRAPHICS_DIR", "--vendor-dir")],
    "test-adreno8-vrb.py": [("ADRENO8_GRAPHICS_DIR", "--vendor-dir")],
    "test-adreno8-clock.py": [("ADRENO8_VENDOR_KERNEL_DIR", "--vendor-dir")],
    "test-adreno8-aperture.py": [("ADRENO8_MICODE_DIR", "--micode-dir")],
    "test-adreno8-early-tlb.py": [("ADRENO8_MICODE_DIR", "--micode-dir")],
    "test-adreno8-ordinary.py": [("ADRENO8_MAINLINE_DIR", "--mainline-dir")],
    **{name: [("IR3_MESA_ARCHIVE", "--archive")] for name in IR3_TESTS},
}
LONG = {name: 3600 for name in IR3_TESTS}

DEVICE_STUB = """#!/bin/sh
echo "$(basename "$0") $*" >> "$HOST_TESTS_DEVICE_LOG"
echo "run-host-tests: $(basename "$0") is not available to host tests" >&2
exit 1
"""


# Non-host CLI probes or tests whose external fixtures/anchors live outside host CI.
TOP_EXCLUDED = {
    "test-background-urlsession.py",
    "test-metal-texture-lifetime.py",
    "test-package-weatherd-urlsession.py",
    "test-video-combined-nir.py",
    "test_backlight_window.py",
}


def discover():
    tests = []
    for repo, patterns in (
        (ROOT, ["tools/tests/test-*.py", "tools/k90auto/tests/test[-_]*.py",
                "tools/release/test-*.py", "tools/test-*.py"]),
        (KERNEL, ["tools/tests/test[-_]*.py", "xnuloader/test_*.py", "tools/tests/guard-test.sh",
                  "tools/tests/guard-volume-test.sh", "tools/qmi-test/run.sh", "tools/wpa-test/run.sh"]),
        (USERLAND, ["tools/tests/test-*.py", "userland/test_*.py", "tools/apfs/test_wfs_*.py", "tools/apfs/test_annfs.py",
                    "tools/apfs/run-tests.sh", "tools/mesa/tests/test-*.py"]),
        (ROOT / "TrollStore", ["tests/test-ipa-file.sh"] if sys.platform == "darwin" else []),
    ):
        for pattern in patterns:
            for path in sorted(repo.glob(pattern)):
                if repo is ROOT and path.name in TOP_EXCLUDED:
                    continue
                tests.append((repo, path))
    return tests


def run(repo, path, scratch, env):
    command = ["bash", str(path)] if path.suffix == ".sh" else [sys.executable, str(path)]
    if repo == USERLAND and path.name.startswith("test_wfs_"):
        checker = USERLAND / "xnu-deps/build/apfsprogs/apfsck/apfsck"
        if not checker.is_file():
            return SKIP, "missing apfsck (tools/apfs/build-apfsck.sh)", 0.0
        tool = scratch / "apfs-tool"
        env = {**env, "APFS_TOOL": str(tool)}
        command = ["bash", "-ec", 'bash tools/apfs/build-tool.sh "$APFS_TOOL" && exec "$@"', "apfs", *command]
    if path.name == "test-package-bluetooth.py" and not (USERLAND / "ios26/rootfs/usr/sbin/bluetoothd").is_file():
        return SKIP, "missing ios26/rootfs/usr/sbin/bluetoothd", 0.0
    missing = []
    for variable, flag in INPUTS.get(path.name, []):
        if os.environ.get(variable):
            command += [flag, os.environ[variable]]
        else:
            missing.append(variable)
    if missing:
        return SKIP, "missing " + ", ".join(missing), 0.0
    if path.name in IR3_TESTS:
        command += ["--work-dir", str(scratch / path.stem)]
    log = scratch / "device-calls.log"
    log.unlink(missing_ok=True)
    started = time.monotonic()
    try:
        result = subprocess.run(command, cwd=repo, env={**env, "HOST_TESTS_DEVICE_LOG": str(log)},
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                timeout=LONG.get(path.name, TIMEOUT))
        status, output = result.returncode, result.stdout
    except subprocess.TimeoutExpired as exc:
        status, output = "timeout", (exc.stdout or b"").decode(errors="replace")
    elapsed = time.monotonic() - started
    if log.exists():
        status, output = "device", output + "\ndevice tool called:\n" + log.read_text()
    return status, output, elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("filters", nargs="*", metavar="SUBSTRING")
    args = parser.parse_args()
    tests = [(repo, path) for repo, path in discover()
             if not args.filters or any(f in str(path.relative_to(ROOT)) for f in args.filters)]
    counts = {"PASS": 0, "SKIP": 0, "FAIL": 0}
    failed = []
    with tempfile.TemporaryDirectory(prefix="ht-") as directory:
        scratch = Path(directory)
        stubs = scratch / "bin"
        stubs.mkdir()
        for tool in ("fastboot", "adb"):
            (stubs / tool).write_text(DEVICE_STUB)
            (stubs / tool).chmod(0o755)
        env = {key: value for key, value in os.environ.items() if key != "ANDROID_SERIAL"}
        env.update(PATH=f"{stubs}:{os.environ.get('PATH', '')}", PYTHONDONTWRITEBYTECODE="1")
        for repo, path in tests:
            name = str(path.relative_to(ROOT))
            with tempfile.TemporaryDirectory(dir=scratch, prefix="") as case_dir:
                case_env = {**env, "TMPDIR": case_dir, "TMP": case_dir, "TEMP": case_dir}
                status, output, elapsed = run(repo, path, Path(case_dir), case_env)
            verdict = "PASS" if status == 0 else "SKIP" if status == SKIP else "FAIL"
            counts[verdict] += 1
            detail = next((line for line in output.splitlines() if line.startswith(("SKIP", "missing"))),
                          "") if verdict == "SKIP" else ""
            print(f"{verdict} {elapsed:6.1f}s {name}" + (f"  ({detail})" if detail else ""), flush=True)
            if verdict == "FAIL":
                failed.append(name)
                print("\n".join(f"    {line}" for line in output.rstrip().splitlines()[-30:]), flush=True)
    print(f"\n{counts['PASS']} passed, {counts['SKIP']} skipped, {counts['FAIL']} failed")
    for name in failed:
        print(f"FAIL {name}")
    cleanup = subprocess.run([sys.executable, ROOT / "tools/check-batch-clean.py", scratch])
    return 1 if failed or cleanup.returncode else 0


if __name__ == "__main__":
    sys.exit(main())
