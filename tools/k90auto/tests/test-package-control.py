#!/usr/bin/env python3
"""Host verification tests for tools/k90auto/package_control.py and
hackios-xnu-userland/userland/compile_targets.py AnnibaleControl targets.
"""
from pathlib import Path
import plistlib
import struct
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[3]
K90AUTO = ROOT / "tools/k90auto"
USERLAND = ROOT / "hackios-xnu-userland"
sys.path.insert(0, str(K90AUTO))

import package_control  # noqa: E402


def verify_png(data: bytes, expected_size: int) -> None:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    w, h, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    assert (w, h, bit_depth, color_type) == (expected_size, expected_size, 8, 2)
    assert b"sRGB" in data[:64], "AppIcon PNG missing sRGB chunk"


def verify_build_sh_icon_parity(tmpdir: Path) -> None:
    build_sh = (USERLAND / "userland/build.sh").read_text()
    start = build_sh.index("python3 - obj/AnnibaleControl.app <<-'PY'")
    body_start = build_sh.index("\n", start) + 1
    body_end = build_sh.index("\n\t\tPY\n", body_start)
    script = "\n".join(line[2:] if line.startswith("\t\t") else line for line in build_sh[body_start:body_end].splitlines())
    icon_dir = tmpdir / "build-sh-icons"
    icon_dir.mkdir()
    subprocess.run([sys.executable, "-c", script, str(icon_dir)], check=True)
    for size, scale in ((120, 2), (180, 3)):
        got = (icon_dir / f"AppIcon60x60@{scale}x.png").read_bytes()
        want = package_control.render_app_icon_png(size)
        assert got == want, f"build.sh AppIcon60x60@{scale}x.png differs from package_control.py"
        if sys.platform == "darwin":
            out = subprocess.run(
                ["/usr/bin/sips", "-g", "pixelWidth", "-g", "pixelHeight", "-g", "space", "-g", "hasAlpha",
                 str(icon_dir / f"AppIcon60x60@{scale}x.png")],
                capture_output=True, text=True, check=True,
            ).stdout
            assert f"pixelWidth: {size}" in out and f"pixelHeight: {size}" in out
            assert "space: RGB" in out and "hasAlpha: no" in out
    assert "install -m 0644 obj/AnnibaleControl.ipa root/share/AnnibaleControl.ipa" in build_sh
    assert "${CONTROL_APP_IN_APPLICATIONS-0}" in build_sh


def verify_package_py_wiring() -> None:
    pkg = (K90AUTO / "package.py").read_text()
    assert len(pkg.splitlines()) <= 1200, f"package.py exceeds 1200 lines ({len(pkg.splitlines())})"
    assert "package_control.stage_control_ipa(control_ipa, dest)" in pkg
    assert "package_control.IPA_PATH" in pkg
    assert "package_control.IPA_PATHS" in pkg


def main() -> int:
    # 1. Verify all declared SOURCES exist
    for rel in package_control.SOURCES:
        assert (USERLAND / rel).is_file(), f"missing source: {rel}"

    # 2. Verify generated PNG app icons
    verify_png(package_control.render_app_icon_png(120), 120)
    verify_png(package_control.render_app_icon_png(180), 180)
    print("  [PASS] package_control.py SOURCES & AppIcon 120x120 / 180x180 PNGs")

    # 3. Verify compile_targets.py builds real arm64e annibale-settingsd & annibale_control
    #    and assemble_app_and_ipa produces valid signed AnnibaleControl.app + .ipa
    with tempfile.TemporaryDirectory(prefix="pkg-ctrl-") as td:
        tmpdir = Path(td)
        obj_dir = tmpdir / "obj"
        out_dir = tmpdir / "out"
        obj_dir.mkdir()
        out_dir.mkdir()

        if sys.platform == "darwin":
            sdk = subprocess.run(["/usr/bin/xcrun", "--sdk", "iphoneos", "--show-sdk-path"], capture_output=True)
            if sdk.returncode == 0:
                ct = USERLAND / "userland/compile_targets.py"
                subprocess.run(
                    [sys.executable, str(ct), "--obj-dir", str(obj_dir), "--target", package_control.DAEMON_TARGET],
                    check=True, cwd=USERLAND,
                )
                daemon_bin = obj_dir / package_control.DAEMON_TARGET
                assert daemon_bin.is_file() and daemon_bin.stat().st_size > 16384

                ipa_path, _ = package_control.build_control_ipa(USERLAND, obj_dir, out_dir)
                assert ipa_path.is_file() and ipa_path.stat().st_size > 32768
                with zipfile.ZipFile(ipa_path, "r") as zf:
                    names = set(zf.namelist())
                    assert "Payload/AnnibaleControl.app/AnnibaleControl" in names
                    assert "Payload/AnnibaleControl.app/Info.plist" in names
                    assert "Payload/AnnibaleControl.app/PkgInfo" in names
                    assert "Payload/AnnibaleControl.app/AppIcon60x60@2x.png" in names
                    assert "Payload/AnnibaleControl.app/AppIcon60x60@3x.png" in names
                    info = plistlib.loads(zf.read("Payload/AnnibaleControl.app/Info.plist"))
                    assert info["CFBundleIdentifier"] == "com.annibale.control"
                    assert info["CFBundleExecutable"] == "AnnibaleControl"
                    assert info["CFBundleIcons"]["CFBundlePrimaryIcon"]["CFBundleIconFiles"] == ["AppIcon60x60"]
                    assert info["CFBundleIcons"]["CFBundlePrimaryIcon"]["UIPrerenderedIcon"] is True
                    assert info["CFBundleSignature"] == "????"
                    assert info["CFBundleSupportedPlatforms"] == ["iPhoneOS"]
                staged = package_control.stage_control_ipa(ipa_path, tmpdir / "staged-root")
                assert staged == tmpdir / "staged-root/share/AnnibaleControl.ipa"
                assert staged.read_bytes() == ipa_path.read_bytes()
                assert (staged.stat().st_mode & 0o777) == 0o644
                # Cross-check the freshly built arm64e AnnibaleControl.ipa passes ipa-preflight.py
                subprocess.run(
                    [sys.executable, str(ROOT / "tools/ipa-preflight.py"), str(ipa_path)],
                    check=True,
                )
                print(f"  [PASS] compile_targets.py arm64e build + AnnibaleControl.ipa ({ipa_path.stat().st_size} B) + stage + ipa-preflight")
            else:
                print("  [SKIP] iPhoneOS SDK unavailable")
        else:
            dummy = tmpdir / "dummy"
            dummy.write_bytes(b"\xfe\xed\xfa\xcf" + b"\x00" * 64)
            _, ipa_path = package_control.assemble_app_and_ipa(
                dummy,
                USERLAND / "userland/src/apps/control_app.plist",
                USERLAND / "userland/src/apps/control_app.entitlements",
                out_dir,
                codesign=False,
            )
            assert ipa_path.is_file()
            print("  [PASS] IPA assembly check (non-Darwin)")

        verify_build_sh_icon_parity(tmpdir)
        verify_package_py_wiring()
        print("  [PASS] build.sh icon byte-parity, sips RGB/sRGB check, and package.py <= 1200L staging wiring")

    print("PASS: package_control host & arm64e packaging tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
