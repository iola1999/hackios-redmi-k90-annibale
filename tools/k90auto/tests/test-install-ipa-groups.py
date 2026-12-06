#!/usr/bin/env python3
"""An IPA must not cause LaunchServices to assign another application's groups."""
import importlib.util
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch
import zipfile

SPEC = importlib.util.spec_from_file_location("install_ipa", Path(__file__).resolve().parents[1] / "install-ipa.py")
install = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(install)
GROUP_KEY = "com.apple.security.application-groups"


class AppGroupTest(unittest.TestCase):
    def test_resigning_preserves_only_declared_groups(self):
        with tempfile.TemporaryDirectory() as directory:
            ipa = Path(directory) / "sample.ipa"
            groups = ["group.local.test.client"]
            signed = {}

            def sign(binary, entitlements):
                signed[binary.name] = plistlib.loads(entitlements.read_bytes())
                return True

            for name, original in (("Client", {GROUP_KEY: groups}), ("Plugin", {})):
                with zipfile.ZipFile(ipa, "w") as archive:
                    archive.writestr(f"Payload/Client.app/{name}", b"\xcf\xfa\xed\xfe")
                with patch.object(install, "embedded_entitlements", return_value=original.copy()), \
                        patch.object(install, "sign_binary", side_effect=sign):
                    install.prepare_ipa(ipa)
            self.assertEqual(signed["Client"][GROUP_KEY], groups)
            self.assertNotIn(GROUP_KEY, signed["Plugin"])


if __name__ == "__main__":
    unittest.main()
