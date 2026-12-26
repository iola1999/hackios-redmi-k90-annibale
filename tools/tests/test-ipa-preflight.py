#!/usr/bin/env python3
"""Host tests for tools/ipa-preflight.py and its integration in tools/k90auto/install-ipa.py."""
from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import plistlib
import struct
import subprocess
import sys
import tempfile
import warnings
import zipfile

ROOT = Path(__file__).resolve().parents[2]
PREFLIGHT_PY = ROOT / "tools/ipa-preflight.py"
INSTALL_IPA_PY = ROOT / "tools/k90auto/install-ipa.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


INSTALL = _load_module("install_ipa_test_mod", INSTALL_IPA_PY)
PF = INSTALL.IPA_PREFLIGHT


def make_macho64(
    cputype: int = PF.CPU_TYPE_ARM64,
    cpusubtype: int = 0,
    filetype: int = PF.MH_EXECUTE,
    cryptid: int | None = 0,
    use_crypt64: bool = True,
    extra_cmds: bytes = b"",
    extra_ncmds: int = 0,
    override_sizeofcmds: int | None = None,
) -> bytes:
    cmds = bytearray()
    ncmds = extra_ncmds
    if cryptid is not None:
        if use_crypt64:
            cmds += struct.pack("<IIIIII", PF.LC_ENCRYPTION_INFO_64, 24, 0, 4096, cryptid, 0)
        else:
            cmds += struct.pack("<IIIII", PF.LC_ENCRYPTION_INFO, 20, 0, 4096, cryptid)
        ncmds += 1
    cmds += extra_cmds
    sizeofcmds = len(cmds) if override_sizeofcmds is None else override_sizeofcmds
    hdr = struct.pack("<8I", PF.MH_MAGIC_64, cputype, cpusubtype, filetype, ncmds, sizeofcmds, 0, 0)
    return hdr + bytes(cmds) + b"\x00" * 64


def make_macho32(cputype: int = 12, filetype: int = PF.MH_EXECUTE) -> bytes:
    return struct.pack("<7I", PF.MH_MAGIC_32, cputype, 9, filetype, 0, 0, 0) + b"\x00" * 32


def make_fat(slices: list[tuple[int, int, bytes]], fat64: bool = False, overlap: bool = False) -> bytes:
    header_end = 8 + len(slices) * (32 if fat64 else 20)
    align_base = max(header_end, 4096)
    entries = bytearray()
    body = bytearray(b"\x00" * (align_base - header_end))
    cur_off = align_base
    for idx, (cputype, cpusubtype, blob) in enumerate(slices):
        off = cur_off
        if overlap and idx == 1:
            off = align_base + 16
        if fat64:
            entries += struct.pack(">IIQQII", cputype, cpusubtype, off, len(blob), 12, 0)
        else:
            entries += struct.pack(">IIIII", cputype, cpusubtype, off, len(blob), 12)
        if not (overlap and idx == 1):
            body += blob
            pad = (4096 - (len(blob) % 4096)) % 4096
            body += b"\x00" * pad
            cur_off += len(blob) + pad
    magic = PF.FAT_MAGIC_64 if fat64 else PF.FAT_MAGIC
    return struct.pack(">II", magic, len(slices)) + bytes(entries) + bytes(body)


def write_ipa(
    path: Path,
    macho: bytes | None = None,
    bundle_id: str = "com.example.demo",
    executable: str = "DemoApp",
    extra_files: dict[str, bytes] | None = None,
    symlinks: list[tuple[str, str]] | None = None,
    raw_info_plist: bytes | None = None,
    app_name: str = "Demo.app",
    include_plist: bool = True,
) -> Path:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if include_plist:
            if raw_info_plist is not None:
                zf.writestr(f"Payload/{app_name}/Info.plist", raw_info_plist)
            else:
                info = {
                    "CFBundleIdentifier": bundle_id,
                    "CFBundleExecutable": executable,
                    "CFBundleDisplayName": "Demo",
                    "CFBundleShortVersionString": "1.2.3",
                    "CFBundleVersion": "42",
                    "MinimumOSVersion": "26.0",
                }
                zf.writestr(f"Payload/{app_name}/Info.plist", plistlib.dumps(info))
        if macho is not None:
            zi = zipfile.ZipInfo(f"Payload/{app_name}/{executable}")
            zi.create_system = 3
            zi.external_attr = (0o100755 << 16)
            zf.writestr(zi, macho)
        for name, data in (extra_files or {}).items():
            zf.writestr(name, data)
        for link_path, target in (symlinks or []):
            zi = zipfile.ZipInfo(link_path)
            zi.create_system = 3
            zi.external_attr = (0o120777 << 16)
            zf.writestr(zi, target.encode("utf-8"))
    return path


def assert_fails(ipa: Path, expected_code: int, needle: str = "") -> None:
    try:
        PF.preflight_ipa(ipa)
    except PF.PreflightError as exc:
        assert exc.code == expected_code, f"expected code {expected_code}, got {exc.code}: {exc.message}"
        if needle:
            assert needle.lower() in exc.message.lower(), f"expected {needle!r} in {exc.message!r}"
        return
    raise AssertionError(f"expected PreflightError(code={expected_code}) for {ipa.name}, but passed")


def test_valid_macho_variants(tmp: Path) -> None:
    # Thin arm64
    p1 = write_ipa(tmp / "thin_arm64.ipa", macho=make_macho64(cryptid=0))
    rep = PF.preflight_ipa(p1)
    assert rep.bundle_id == "com.example.demo"
    assert rep.executable == "DemoApp"
    assert [s.arch for s in rep.slices] == ["arm64"]

    # Thin arm64e with ptrauth capability bit set in cpusubtype
    p2 = write_ipa(tmp / "thin_arm64e.ipa", macho=make_macho64(cpusubtype=0x80000002, cryptid=None))
    rep2 = PF.preflight_ipa(p2)
    assert [s.arch for s in rep2.slices] == ["arm64e"]

    # Universal FAT_MAGIC (x86_64 + arm64)
    x86_64 = make_macho64(cputype=0x01000007, cpusubtype=3, cryptid=None)
    arm64 = make_macho64(cputype=PF.CPU_TYPE_ARM64, cpusubtype=0, cryptid=0, use_crypt64=False)
    p3 = write_ipa(tmp / "fat32.ipa", macho=make_fat([(0x01000007, 3, x86_64), (PF.CPU_TYPE_ARM64, 0, arm64)], fat64=False))
    rep3 = PF.preflight_ipa(p3)
    assert any(s.arch == "arm64" for s in rep3.slices)

    # Universal FAT_MAGIC_64 (arm64 + arm64e) + AppleDouble metadata ignored
    arm64e = make_macho64(cputype=PF.CPU_TYPE_ARM64, cpusubtype=2, cryptid=0)
    p4 = write_ipa(
        tmp / "fat64.ipa",
        macho=make_fat([(PF.CPU_TYPE_ARM64, 0, arm64), (PF.CPU_TYPE_ARM64, 2, arm64e)], fat64=True),
        extra_files={
            "__MACOSX/Payload/Demo.app/._Info.plist": b"appledouble",
            "Payload/Demo.app/._DemoApp": b"appledouble",
        },
    )
    rep4 = PF.preflight_ipa(p4)
    assert [s.arch for s in rep4.slices] == ["arm64", "arm64e"]
    print("  [PASS] valid thin arm64/arm64e, FAT_MAGIC, FAT_MAGIC_64, AppleDouble skip")


def test_encryption_and_macho_rejections(tmp: Path) -> None:
    # LC_ENCRYPTION_INFO_64 cryptid=1 -> exit 2
    p_enc64 = write_ipa(tmp / "enc64.ipa", macho=make_macho64(cryptid=1, use_crypt64=True))
    assert_fails(p_enc64, PF.EXIT_ENCRYPTED, "encrypted")

    # LC_ENCRYPTION_INFO (32-bit cmd) cryptid=1 -> exit 2
    p_enc32 = write_ipa(tmp / "enc32.ipa", macho=make_macho64(cryptid=1, use_crypt64=False))
    assert_fails(p_enc32, PF.EXIT_ENCRYPTED, "encrypted")

    # Universal where arm64e slice is encrypted -> exit 2
    arm64_ok = make_macho64(cputype=PF.CPU_TYPE_ARM64, cpusubtype=0, cryptid=0)
    arm64e_enc = make_macho64(cputype=PF.CPU_TYPE_ARM64, cpusubtype=2, cryptid=1)
    p_fat_enc = write_ipa(
        tmp / "fat_enc.ipa",
        macho=make_fat([(PF.CPU_TYPE_ARM64, 0, arm64_ok), (PF.CPU_TYPE_ARM64, 2, arm64e_enc)]),
    )
    assert_fails(p_fat_enc, PF.EXIT_ENCRYPTED, "encrypted")

    # x86_64-only -> exit 4
    p_x86 = write_ipa(tmp / "x86_only.ipa", macho=make_macho64(cputype=0x01000007, cryptid=None))
    assert_fails(p_x86, PF.EXIT_NO_ARM64, "arm64")

    # 32-bit armv7-only -> exit 4
    p_arm32 = write_ipa(tmp / "armv7.ipa", macho=make_macho32())
    assert_fails(p_arm32, PF.EXIT_NO_ARM64, "arm64")

    # Missing CFBundleExecutable -> exit 3
    p_noexec = write_ipa(tmp / "noexec.ipa", macho=None)
    assert_fails(p_noexec, PF.EXIT_MISSING_EXEC, "missing")

    # MH_DYLIB instead of MH_EXECUTE -> exit 1
    p_dylib = write_ipa(tmp / "dylib.ipa", macho=make_macho64(filetype=6, cryptid=0))
    assert_fails(p_dylib, PF.EXIT_INVALID, "MH_EXECUTE")

    # Truncated load commands -> exit 1
    p_trunc_lc = write_ipa(tmp / "trunc_lc.ipa", macho=make_macho64(cryptid=0, override_sizeofcmds=99999))
    assert_fails(p_trunc_lc, PF.EXIT_INVALID, "load commands")

    # Overlapping universal slices -> exit 1
    p_overlap = write_ipa(
        tmp / "overlap.ipa",
        macho=make_fat([(PF.CPU_TYPE_ARM64, 0, arm64_ok), (PF.CPU_TYPE_ARM64, 2, arm64_ok)], overlap=True),
    )
    assert_fails(p_overlap, PF.EXIT_INVALID, "overlap")
    print("  [PASS] encryption (32/64/fat), no-arm64, missing exec, dylib, truncated LC, overlapping slices")


def test_zip_security_and_symlinks(tmp: Path) -> None:
    good_macho = make_macho64(cryptid=0)

    # Path traversal '..'
    p_trav = write_ipa(tmp / "trav.ipa", macho=good_macho, extra_files={"Payload/Demo.app/../../evil.txt": b"x"})
    assert_fails(p_trav, PF.EXIT_INVALID, "traversal")

    # Leading slash
    p_abs = write_ipa(tmp / "abs.ipa", macho=good_macho, extra_files={"/etc/evil": b"x"})
    assert_fails(p_abs, PF.EXIT_INVALID, "absolute")

    # Backslash smuggling
    p_bs = write_ipa(tmp / "bs.ipa", macho=good_macho, extra_files={"Payload\\Demo.app\\x": b"x"})
    assert_fails(p_bs, PF.EXIT_INVALID, "backslash")

    # Raw NUL byte patched into Central Directory & Local File Header
    p_nul_cd = write_ipa(tmp / "nul_cd.ipa", macho=good_macho, extra_files={"Payload/Demo.app/safeXname": b"ok"})
    raw = bytearray(p_nul_cd.read_bytes())
    idx_lfh = raw.find(b"safeXname")
    idx_cd = raw.rfind(b"safeXname")
    assert idx_lfh != -1 and idx_cd != -1 and idx_lfh != idx_cd
    raw_cd_only = bytearray(raw)
    raw_cd_only[idx_cd + 4] = 0
    (tmp / "nul_cd_only.ipa").write_bytes(raw_cd_only)
    assert_fails(tmp / "nul_cd_only.ipa", PF.EXIT_INVALID, "NUL")

    raw_lfh_only = bytearray(raw)
    raw_lfh_only[idx_lfh + 4] = 0
    (tmp / "nul_lfh_only.ipa").write_bytes(raw_lfh_only)
    assert_fails(tmp / "nul_lfh_only.ipa", PF.EXIT_INVALID, "NUL")

    # CD vs LFH filename mismatch smuggling
    raw_mismatch = bytearray(raw)
    raw_mismatch[idx_lfh + 4] = ord("Y")
    (tmp / "mismatch.ipa").write_bytes(raw_mismatch)
    assert_fails(tmp / "mismatch.ipa", PF.EXIT_INVALID, "disagree")

    # Unicode Path extra field (0x7075) NUL injection
    p_upath = tmp / "upath_nul.ipa"
    with zipfile.ZipFile(p_upath, "w") as zf:
        zf.writestr("Payload/Demo.app/Info.plist", plistlib.dumps({"CFBundleIdentifier": "a.b", "CFBundleExecutable": "DemoApp"}))
        zi = zipfile.ZipInfo("Payload/Demo.app/DemoApp")
        zi.extra = struct.pack("<HHBI", 0x7075, 1 + 4 + 9, 1, 0) + b"Demo\x00App!"
        zf.writestr(zi, good_macho)
    assert_fails(p_upath, PF.EXIT_INVALID, "Unicode Path")

    # Symlink escaping app bundle
    p_sym_esc = write_ipa(
        tmp / "sym_esc.ipa",
        macho=good_macho,
        symlinks=[("Payload/Demo.app/escape", "../../outside.txt")],
    )
    assert_fails(p_sym_esc, PF.EXIT_INVALID, "escapes")

    # Symlink loop
    p_sym_loop = write_ipa(
        tmp / "sym_loop.ipa",
        macho=good_macho,
        symlinks=[("Payload/Demo.app/a", "b"), ("Payload/Demo.app/b", "a")],
    )
    assert_fails(p_sym_loop, PF.EXIT_INVALID, "loop")

    # Symlink directory write-through (member under symlinked parent)
    p_sym_parent = write_ipa(
        tmp / "sym_parent.ipa",
        macho=good_macho,
        extra_files={"Payload/Demo.app/linkdir/payload.txt": b"pwn"},
        symlinks=[("Payload/Demo.app/linkdir", "realdir")],
    )
    assert_fails(p_sym_parent, PF.EXIT_INVALID, "non-directory parent")

    # Valid intra-bundle leaf symlink + safe extraction
    p_sym_ok = write_ipa(
        tmp / "sym_ok.ipa",
        macho=good_macho,
        extra_files={"Payload/Demo.app/Frameworks/Foo.framework/Versions/A/Foo": b"lib"},
        symlinks=[("Payload/Demo.app/Frameworks/Foo.framework/Foo", "Versions/A/Foo")],
    )
    extract_dir = tmp / "extracted"
    rep = PF.preflight_ipa(p_sym_ok, extract_dir=extract_dir)
    assert rep.bundle_id == "com.example.demo"
    link_dst = extract_dir / "Payload/Demo.app/Frameworks/Foo.framework/Foo"
    assert link_dst.is_symlink() and os.readlink(link_dst) == "Versions/A/Foo"
    assert (extract_dir / "Payload/Demo.app/DemoApp").stat().st_mode & 0o111

    # Duplicate non-directory member
    p_dup = tmp / "dup.ipa"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(p_dup, "w") as zf:
            zf.writestr("Payload/Demo.app/Info.plist", plistlib.dumps({"CFBundleIdentifier": "a.b", "CFBundleExecutable": "DemoApp"}))
            zf.writestr("Payload/Demo.app/DemoApp", good_macho)
            zf.writestr("Payload/Demo.app/DemoApp", good_macho)
    assert_fails(p_dup, PF.EXIT_INVALID, "duplicate")

    # Case-insensitive regular-file collision (prevents APFS extract-time executable swap)
    p_case_file = write_ipa(
        tmp / "case_file.ipa",
        macho=good_macho,
        extra_files={"Payload/Demo.app/demoapp": make_macho64(cryptid=1)},
    )
    assert_fails(p_case_file, PF.EXIT_INVALID, "case-insensitive member collision")

    # Case-insensitive symlink parent collision (critical on macOS APFS)
    p_case = write_ipa(
        tmp / "case_sym.ipa",
        macho=good_macho,
        extra_files={"Payload/Demo.app/LinkDir/data.txt": b"x"},
        symlinks=[("Payload/Demo.app/linkdir", "realdir")],
    )
    assert_fails(p_case, PF.EXIT_INVALID, "non-directory parent")

    # POSIX FIFO special file rejected
    p_fifo = tmp / "fifo.ipa"
    with zipfile.ZipFile(p_fifo, "w") as zf:
        zf.writestr("Payload/Demo.app/Info.plist", plistlib.dumps({"CFBundleIdentifier": "a.b", "CFBundleExecutable": "DemoApp"}))
        zf.writestr("Payload/Demo.app/DemoApp", good_macho)
        zi = zipfile.ZipInfo("Payload/Demo.app/pipe")
        zi.create_system = 3
        zi.external_attr = (0o010644 << 16)
        zf.writestr(zi, b"")
    assert_fails(p_fifo, PF.EXIT_INVALID, "special file")

    # Oversized Info.plist rejected (> 16 MiB)
    p_big_plist = write_ipa(tmp / "big_plist.ipa", macho=good_macho, raw_info_plist=b" " * (PF.MAX_PLIST_BYTES + 16))
    assert_fails(p_big_plist, PF.EXIT_INVALID, "exceeds size limit")

    # Multiple .app bundles
    p_multi = write_ipa(tmp / "multi.ipa", macho=good_macho, extra_files={"Payload/Other.app/Info.plist": b"x"})
    assert_fails(p_multi, PF.EXIT_INVALID, "multiple")
    print("  [PASS] ZIP NUL (CD/LFH/0x7075), mismatch, traversal, symlink escape/loop/parent/case, FIFO, big plist, safe extract")


def test_cli_and_install_ipa_integration(tmp: Path) -> None:
    good = write_ipa(tmp / "cli_ok.ipa", macho=make_macho64(cryptid=0))
    enc = write_ipa(tmp / "cli_enc.ipa", macho=make_macho64(cryptid=1))
    trav = write_ipa(tmp / "cli_trav.ipa", macho=make_macho64(cryptid=0), extra_files={"Payload/Demo.app/../../x": b"1"})

    # CLI --json success
    res = subprocess.run([sys.executable, str(PREFLIGHT_PY), str(good), "--json"], capture_output=True, text=True, check=True)
    obj = json.loads(res.stdout)
    assert obj["ok"] is True and obj["bundle_id"] == "com.example.demo"

    # CLI encrypted exit code 2
    res_enc = subprocess.run([sys.executable, str(PREFLIGHT_PY), str(enc)], capture_output=True, text=True)
    assert res_enc.returncode == PF.EXIT_ENCRYPTED

    # install-ipa.py --preflight passes valid, rejects encrypted (code 2) and traversal (code 1)
    r_ok = subprocess.run([sys.executable, str(INSTALL_IPA_PY), "--preflight", str(good)], capture_output=True, text=True)
    assert r_ok.returncode == 0, r_ok.stdout + r_ok.stderr

    r_enc = subprocess.run([sys.executable, str(INSTALL_IPA_PY), "--preflight", str(enc)], capture_output=True, text=True)
    assert r_enc.returncode == PF.EXIT_ENCRYPTED, r_enc.stdout + r_enc.stderr

    r_trav = subprocess.run([sys.executable, str(INSTALL_IPA_PY), "--preflight", str(trav)], capture_output=True, text=True)
    assert r_trav.returncode == PF.EXIT_INVALID, r_trav.stdout + r_trav.stderr

    # install-ipa.prepare_ipa() rejects traversal archive directly
    try:
        INSTALL.prepare_ipa(trav)
    except PF.PreflightError as exc:
        assert exc.code == PF.EXIT_INVALID
    else:
        raise AssertionError("install-ipa.prepare_ipa should reject traversal IPA")

    print("  [PASS] CLI --json/exit codes and install-ipa.py preflight + safe extraction integration")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="ipa-preflight-test-") as td:
        tmp = Path(td)
        test_valid_macho_variants(tmp)
        test_encryption_and_macho_rejections(tmp)
        test_zip_security_and_symlinks(tmp)
        test_cli_and_install_ipa_integration(tmp)
    print("PASS: all ipa-preflight & install-ipa tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
