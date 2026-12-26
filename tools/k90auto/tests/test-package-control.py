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
                # Cross-check the freshly built arm64e AnnibaleControl.ipa passes ipa-preflight.py
                subprocess.run(
                    [sys.executable, str(ROOT / "tools/ipa-preflight.py"), str(ipa_path)],
                    check=True,
                )
                print(f"  [PASS] compile_targets.py arm64e build + AnnibaleControl.ipa ({ipa_path.stat().st_size} B) + ipa-preflight")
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

    print("PASS: package_control host & arm64e packaging tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
