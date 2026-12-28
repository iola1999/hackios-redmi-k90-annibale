#!/usr/bin/env python3
"""Host verification tests for tools/k90auto/package_control.py and
hackios-xnu-userland/userland/compile_targets.py AnnibaleControl targets.
"""
import os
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

sys.path.insert(0, str(USERLAND / "userland"))

import control_ipa  # noqa: E402
import package_control  # noqa: E402


def verify_png(data: bytes, expected_size: int) -> None:
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    w, h, bit_depth, color_type = struct.unpack(">IIBB", data[16:26])
    assert (w, h, bit_depth, color_type) == (expected_size, expected_size, 8, 2)
    assert b"sRGB" in data[:64], "AppIcon PNG missing sRGB chunk"


def verify_build_sh_icon_parity(tmpdir: Path) -> None:
    build_sh = (USERLAND / "userland/build.sh").read_text()
    assert "python3 control_ipa.py obj obj" in build_sh
    icon_dir = tmpdir / "out/AnnibaleControl.app"
    for size, scale in ((120, 2), (180, 3)):
        got = (icon_dir / f"AppIcon60x60@{scale}x.png").read_bytes()
        want = control_ipa.render_app_icon_png(size)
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

    irisin_job = plistlib.loads((USERLAND / "userland" / package_control.IRISIN_JOB).read_bytes())
    assert irisin_job["MachServices"] == {"wiki.qaq.irisin.service": True}
    assert irisin_job["ProgramArguments"] == ["/annibale/bin/annibale-bootstrap", "serve-irisin"]
    assert not irisin_job.get("KeepAlive") and not irisin_job.get("RunAtLoad")
    assert package_control.IRISIN_JOB in (USERLAND / "userland/build.sh").read_text()

    # 2. Verify generated PNG app icons
    verify_png(control_ipa.render_app_icon_png(120), 120)
    verify_png(control_ipa.render_app_icon_png(180), 180)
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
                    for lproj in (
                        "en.lproj/InfoPlist.strings",
                        "en.lproj/Localizable.strings",
                        "zh-Hans.lproj/InfoPlist.strings",
                        "zh-Hans.lproj/Localizable.strings",
                    ):
                        assert "Payload/AnnibaleControl.app/" + lproj in names
                        assert zf.read("Payload/AnnibaleControl.app/" + lproj) == (USERLAND / "userland/src/apps/control_l10n" / lproj).read_bytes()
                    for name in ("packages.json", "irisin.json", "NOTICE.txt"):
                        assert zf.read("Payload/AnnibaleControl.app/" + name) == (USERLAND / "userland/src/bootstrap" / name).read_bytes()
                    assert not any(name.endswith((".deb", ".tar.zst")) for name in names)
                    info = plistlib.loads(zf.read("Payload/AnnibaleControl.app/Info.plist"))
                    assert info["CFBundleIdentifier"] == "com.annibale.control"
                    assert info["CFBundleExecutable"] == "AnnibaleControl"
                    assert info["CFBundleDevelopmentRegion"] == "en"
                    assert info["CFBundleLocalizations"] == ["en", "zh-Hans"]
                    assert info["CFBundleIcons"]["CFBundlePrimaryIcon"]["CFBundleIconFiles"] == ["AppIcon60x60"]
                    assert info["CFBundleIcons"]["CFBundlePrimaryIcon"]["UIPrerenderedIcon"] is True
                    assert info["CFBundleSignature"] == "????"
                    assert info["CFBundleSupportedPlatforms"] == ["iPhoneOS"]
                # A timestamp or second packaging path must not reinstall an app the user removed.
                stamp = 1_700_000_000
                os.utime(obj_dir / package_control.APP_TARGET, (stamp, stamp))
                subprocess.run([sys.executable, "control_ipa.py", str(obj_dir), str(obj_dir)],
                               cwd=USERLAND / "userland", check=True)
                assert (obj_dir / ipa_path.name).read_bytes() == ipa_path.read_bytes()
                staged = package_control.stage_control_ipa(ipa_path, tmpdir / "staged-root")
                assert staged == tmpdir / "staged-root/share/AnnibaleControl.ipa"
                assert staged.read_bytes() == ipa_path.read_bytes()
                assert (staged.stat().st_mode & 0o777) == 0o644
                importer = tmpdir / "staged-root/bin" / package_control.IMPORTER
                assert (importer.stat().st_mode & 0o777) == 0o755
                subprocess.run(["/usr/bin/codesign", "--verify", str(importer)], check=True)
                assert str(Path.home()).encode() not in importer.read_bytes()
                tweaks_lib = tmpdir / "staged-root/lib" / package_control.TWEAKS_TARGET
                assert tweaks_lib.is_file() and (tweaks_lib.stat().st_mode & 0o777) == 0o755
                subprocess.run(["/usr/bin/codesign", "--verify", str(tweaks_lib)], check=True)
                # Cross-check the freshly built arm64e AnnibaleControl.ipa passes ipa-preflight.py
                subprocess.run(
                    [sys.executable, str(ROOT / "tools/ipa-preflight.py"), str(ipa_path)],
                    check=True,
                )
                print(f"  [PASS] compile_targets.py arm64e build + AnnibaleControl.ipa ({ipa_path.stat().st_size} B) + stage + ipa-preflight")
            else:
                print("  [SKIP] iPhoneOS SDK unavailable")
                return 77
        else:
            dummy = tmpdir / "dummy"
            dummy.write_bytes(b"\xfe\xed\xfa\xcf" + b"\x00" * 64)
            _, ipa_path = control_ipa.assemble_app_and_ipa(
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
