#!/usr/bin/env python3
import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools/k90auto"))
import package_bluetooth  # noqa: E402


class BluetoothPatchTests(unittest.TestCase):
    def test_23g90_startup_patch_and_entitlements(self):
        source = ROOT / "hackios-xnu-userland/ios26/rootfs/usr/sbin/bluetoothd"
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), package_bluetooth.SOURCE_SHA256)
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "bluetoothd"
            package_bluetooth.patch_bluetoothd(source, dest)
            patched = dest.read_bytes()
            original = source.read_bytes()
            for offset, expected in package_bluetooth.PATCHES:
                self.assertEqual(original[offset:offset + 4], expected)
                self.assertEqual(patched[offset:offset + 4], package_bluetooth.NOP_ARM64)
            changed = {i // 4096 for i in range(0, len(original)) if original[i] != patched[i]}
            code_limit = package_bluetooth.signature_tools().parse_macho(original)["code_sig"][0]
            # one code page, and its hash in the signature
            self.assertEqual({page for page in changed if page < code_limit // 4096}, {0x581208 // 4096})
            self.assertEqual(len(original), len(patched))
            subprocess.run(["/usr/bin/codesign", "--verify", "--strict", str(dest)], check=True)
            signature = subprocess.run(
                ["/usr/bin/codesign", "-dv", str(dest)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("Signature=adhoc", signature.stderr)
            entitlements = [subprocess.run(
                ["/usr/bin/codesign", "-d", "--entitlements", ":-", str(path)],
                capture_output=True,
                check=True,
            ).stdout for path in (source, dest)]
            self.assertIn(b"com.apple.keystore.device", entitlements[1])
            self.assertEqual(entitlements[0], entitlements[1])

    def test_another_build_is_refused(self):
        with self.assertRaisesRegex(ValueError, "targets 23G90"):
            package_bluetooth.patch_bluetoothd_bytes(b"another build")


if __name__ == "__main__":
    unittest.main()
