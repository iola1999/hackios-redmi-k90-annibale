#!/usr/bin/env python3
"""Check factory address export and release image verification without a connected phone."""
import contextlib
import io
import json
import os
import plistlib
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import assemble


class AssembleWifiTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.work = Path(self.temp.name)
        self.address = self.work / "factory.txt"
        # 00-00-5E-00-53 is reserved for documentation.
        self.example = bytes.fromhex("00005e0053ad").hex(":")
        self.serial = "fixture-device"

    def export(self, result):
        with patch.object(assemble.subprocess, "run", return_value=result) as adb:
            with contextlib.redirect_stdout(io.StringIO()) as output:
                assemble.export_wifi_mac(self.serial, self.address)
            self.assertNotIn(self.example, output.getvalue())
            self.assertNotIn(self.serial, output.getvalue())
            self.assertEqual(adb.call_args.args[0], ["adb", "-s", self.serial, "shell", "ethtool", "-P", "wlan0"])

    def test_export_is_canonical_and_private(self):
        self.address.write_text("old")
        self.address.chmod(0o644)
        reply = f"Permanent address: {self.example.upper()}\r\n".encode()
        self.export(subprocess.CompletedProcess([], 0, stdout=reply))
        self.assertEqual(self.address.read_text(), self.example + "\n")
        self.assertEqual(self.address.stat().st_mode & 0o777, 0o600)

    def test_export_falls_back_to_su_when_unprivileged_fails_or_masks(self):
        good = subprocess.CompletedProcess([], 0, stdout=f"Permanent address: {self.example.upper()}\n".encode())
        for first in [
            subprocess.CompletedProcess([], 1, stdout=b"", stderr=b"Cannot get permanent address: Operation not permitted\n"),
            subprocess.CompletedProcess([], 0, stdout=b"Permanent address: 00:00:00:00:00:00\n"),
            subprocess.CompletedProcess([], 0, stdout=b""),
        ]:
            with self.subTest(first_rc=first.returncode, first_out=first.stdout):
                if self.address.exists():
                    self.address.unlink()
                with patch.object(assemble.subprocess, "run", side_effect=[first, good]) as adb:
                    with contextlib.redirect_stdout(io.StringIO()) as output:
                        assemble.export_wifi_mac(self.serial, self.address)
                self.assertEqual(adb.call_count, 2)
                self.assertEqual(adb.call_args_list[0].args[0],
                                 ["adb", "-s", self.serial, "shell", "ethtool", "-P", "wlan0"])
                self.assertEqual(adb.call_args_list[1].args[0],
                                 ["adb", "-s", self.serial, "shell", "su -c 'ethtool -P wlan0'"])
                self.assertNotIn(self.example, output.getvalue())
                self.assertNotIn(self.serial, output.getvalue())
                self.assertEqual(self.address.read_text(), self.example + "\n")
                self.assertEqual(self.address.stat().st_mode & 0o777, 0o600)

    def test_export_timeout_on_su_fallback_preserves_existing_file(self):
        self.address.write_text("original")
        denied = subprocess.CompletedProcess([], 1, stdout=b"", stderr=self.serial.encode())
        with patch.object(assemble.subprocess, "run", side_effect=[denied, subprocess.TimeoutExpired("adb", 20)]):
            with self.assertRaises(SystemExit) as error:
                assemble.export_wifi_mac(self.serial, self.address)
        self.assertNotIn(self.serial, str(error.exception))
        self.assertEqual(self.address.read_text(), "original")

    def test_bad_export_preserves_existing_file(self):
        self.address.write_text("original")
        one = f"Permanent address: {self.example}"
        for reply, code in [(one, 1), ("", 0), (one + "\n" + one, 0),
                            ("Permanent address: 02:00:00:00:00:00", 0),
                            ("Permanent address: ff:ff:ff:ff:ff:ff", 0)]:
            with self.subTest(reply=reply, code=code), self.assertRaises(SystemExit) as error:
                self.export(subprocess.CompletedProcess([], code, stdout=reply.encode(), stderr=self.serial.encode()))
            self.assertNotIn(self.serial, str(error.exception))
            self.assertNotIn(self.example, str(error.exception))
            self.assertEqual(self.address.read_text(), "original")

    def test_release_requires_a_matching_kernel_digest(self):
        kernel = self.work / "payload/kernel.bin"
        kernel.parent.mkdir()
        kernel.write_bytes(b"release kernel fixture")
        manifest = self.work / "manifest.json"
        (self.work / "local-files.plist").write_bytes(
            plistlib.dumps({"format": assemble.localfiles.FORMAT, "files": []})
        )
        with patch.object(assemble, "RELEASE", self.work):
            manifest.write_text(json.dumps({"files": {}}))
            with self.assertRaisesRegex(SystemExit, "payload/kernel.bin.*missing"):
                assemble.load_release()
            manifest.write_text(json.dumps({"files": {"payload/kernel.bin": assemble.digest(kernel)}}))
            absent = self.work / "kernel-held"
            kernel.rename(absent)
            with self.assertRaisesRegex(SystemExit, "payload/kernel.bin: missing"):
                assemble.load_release()
            absent.rename(kernel)
            self.assertEqual(assemble.load_release()[1], [])
            kernel.write_bytes(b"different kernel fixture")
            with self.assertRaisesRegex(SystemExit, "payload/kernel.bin.*differs"):
                assemble.load_release()

    def test_manifest_and_device_specific_boot(self):
        self.address.write_text(self.example + "\n")
        assemble.check_wifi_mac_input({}, None)
        with self.assertRaises(SystemExit):
            assemble.check_wifi_mac_input({}, self.address)
        with self.assertRaises(SystemExit):
            assemble.check_wifi_mac_input({"requires_factory_wifi_mac": True}, None)
        assemble.check_wifi_mac_input({"requires_factory_wifi_mac": True}, self.address)
        def write_image(command, **options):
            if str(command[1]).endswith("reseal-loader-img.py"):
                Path(command[-1]).write_bytes(b"test image")

        image = self.work / "boot"
        with patch.object(assemble, "run", side_effect=write_image) as run:
            assemble.seal_boot(self.work / "root", self.work / "payload", image, self.address)
        self.assertEqual(image.stat().st_mode & 0o777, 0o600)
        argv = run.call_args_list[0].args[0]
        self.assertEqual(argv[-2:], ["--wifi-mac-file", self.address])
        self.assertNotIn(self.example, " ".join(map(str, argv)))

    def test_build_checks_generic_reference_before_using_address(self):
        for name in assemble.DMGS:
            (self.work / f"{name}.dmg").write_bytes(b"x")
        self.address.write_text(self.example + "\n")
        output = self.work / "out"
        args = SimpleNamespace(ipsw=self.work, modem=self.address, bluetooth=self.address, zap=self.address,
                               iris=None, output=output, header_version=1, wifi_mac_file=self.address)
        empty = self.work / "empty"
        empty.mkdir()
        reference = self.work / "root.apfs"
        assemble.run([sys.executable, assemble.U / "tools/apfs/mkapfs.py", "-z", "-o", reference, f"test={empty}"],
                     stdout=subprocess.DEVNULL)
        expected = dict(tree_sha256=assemble.localfiles.tree_digest(empty), root_sha256=assemble.digest(reference),
                        boot_sha256=assemble.localfiles.sha256(b"generic"), firmware_sha256={})
        manifest = {"requires_factory_wifi_mac": True, "root": {"entries": []}, "volume": "test",
                    "files": {"payload/loader-shell.img": "fixture"},
                    "ios": {"dmg_bytes": dict.fromkeys(assemble.DMGS, 1)}, "expected": expected}
        def seal(root, payload, image, address=None, **options):
            self.assertEqual(options["header_version"], args.header_version)
            image.write_bytes(b"generic" if address is None else b"personal")
        with (patch.object(assemble, "load_release", return_value=(manifest, [])),
              patch.object(assemble, "seven_zip", return_value="7zz"), patch.object(assemble, "extract_ios"),
              patch.object(assemble, "var_skeleton"), patch.object(assemble, "firmware", return_value={}),
              patch.object(assemble, "seal_boot", side_effect=seal) as sealer,
              contextlib.redirect_stdout(io.StringIO())):
            assemble.build(args)
            self.assertEqual(sealer.call_count, 2)
            self.assertEqual((output / "boot-ios.img").read_bytes(), b"personal")
            sealer.reset_mock()
            expected["boot_sha256"] = "invalid"
            with self.assertRaisesRegex(SystemExit, "generic boot image"):
                assemble.build(args)
            self.assertEqual(sealer.call_count, 1)
            self.assertEqual((output / "boot-ios.img").read_bytes(), b"personal")

            manifest["files"] = {"payload/loader-shell-v3.img": "fixture"}
            args.header_version = 3
            with self.assertRaisesRegex(SystemExit, "no verified v3"):
                assemble.build(args)
            expected["boot_v3_sha256"] = assemble.localfiles.sha256(b"generic")
            assemble.build(args)
            self.assertEqual((output / "boot-ios.img").read_bytes(), b"personal")

    def test_build_checks_packed_metadata_before_sealing(self):
        for name in assemble.DMGS:
            (self.work / f"{name}.dmg").write_bytes(b"x")
        root = self.work / "root"
        (root / "sbin").mkdir(parents=True)
        program = root / "sbin/init"
        program.write_bytes(b"init")
        program.chmod(0o755)
        (root / "driver").symlink_to("lib/driver")
        args = SimpleNamespace(ipsw=self.work, modem=program, bluetooth=program, zap=program, iris=None,
                               output=self.work / "out", header_version=1, wifi_mac_file=None)
        expected = dict(tree_sha256=assemble.localfiles.tree_digest(root), root_sha256="different", zlib="test",
                        boot_sha256="unused", firmware_sha256={"fw": assemble.localfiles.sha256(b"reference")})
        manifest = {"root": {"entries": assemble.localfiles.tree(root)}, "volume": "test", "expected": expected,
                    "files": {"payload/loader-shell.img": "fixture"}, "ios": {"dmg_bytes": dict.fromkeys(assemble.DMGS, 1)}}
        run = assemble.run

        def pack(command, **kw):
            # Reproduce a writer seeing different metadata after the parent hashed the staging tree.
            tree = Path(command[-1].split("=", 1)[1])
            self.assertEqual(assemble.localfiles.tree_digest(tree), expected["tree_sha256"])
            if change == "mode":
                (tree / "sbin/init").chmod(0o644)
            elif change == "missing":
                (tree / "sbin/init").unlink()
            elif change in ("file", "target"):
                link = tree / "driver"
                link.unlink()
                if change == "file":
                    link.write_text("lib/driver")
                else:
                    link.symlink_to("lib/other")
            return run(command, **kw)

        with (patch.object(assemble, "RELEASE", self.work), patch.object(assemble, "load_release", return_value=(manifest, [])),
              patch.object(assemble, "seven_zip"), patch.object(assemble, "extract_ios"), patch.object(assemble, "var_skeleton"),
              patch.object(assemble, "firmware") as firmware, patch.object(assemble, "run", side_effect=pack),
              patch.object(assemble, "seal_boot", side_effect=lambda r, p, img, *a, **kw: img.write_bytes(b"boot")) as seal,
              contextlib.redirect_stdout(io.StringIO())):
            for fw in (b"reference", b"local"):
                firmware.return_value = {"fw": fw}
                for change, error in [("mode", "/sbin/init: expected file 0755, got file 0644"),
                                      ("missing", "/sbin/init: expected file 0755, got missing"),
                                      ("file", "/driver: expected link -> 'lib/driver', got file"),
                                      ("target", "/driver: expected link -> 'lib/driver', got link -> 'lib/other'")]:
                    with self.subTest(fw=fw, change=change), self.assertRaisesRegex(SystemExit, error):
                        assemble.build(args)
                    seal.assert_not_called()
                change = None
                assemble.build(args)
                seal.assert_called_once()
                seal.reset_mock()

    def test_build_under_umask_077_keeps_root_inode_0755_and_child_modes(self):
        import apfs

        for name in assemble.DMGS:
            (self.work / f"{name}.dmg").write_bytes(b"x")
        self.address.write_text(self.example + "\n")
        output = self.work / "out"
        args = SimpleNamespace(ipsw=self.work, modem=self.address, bluetooth=self.address, zap=self.address,
                               iris=None, output=output, header_version=1, wifi_mac_file=None)
        ref = self.work / "ref"
        (ref / "etc/secret").mkdir(parents=True)
        (ref / "etc").chmod(0o755)
        (ref / "etc/secret").chmod(0o700)
        manifest = {
            "requires_factory_wifi_mac": False,
            "files": {"payload/loader-shell.img": "fixture"},
            "root": {"entries": [["etc", "dir", 0o755, ""], ["etc/secret", "dir", 0o700, ""]]},
            "volume": "test",
            "ios": {"dmg_bytes": dict.fromkeys(assemble.DMGS, 1)},
            "expected": {
                "tree_sha256": assemble.localfiles.tree_digest(ref),
                "root_sha256": "skip-generic-match",
                "boot_sha256": "unused",
                "zlib": "test",
                "firmware_sha256": {},
            },
        }
        old_umask = os.umask(0o077)
        try:
            with (patch.object(assemble, "load_release", return_value=(manifest, [])),
                  patch.object(assemble, "seven_zip", return_value="7zz"), patch.object(assemble, "extract_ios"),
                  patch.object(assemble, "var_skeleton"), patch.object(assemble, "firmware", return_value={}),
                  patch.object(assemble, "seal_boot", side_effect=lambda r, p, img, a=None, **kw: img.write_bytes(b"boot")),
                  contextlib.redirect_stdout(io.StringIO())):
                assemble.build(args)
        finally:
            os.umask(old_umask)

        c = apfs.Container(str(output / "root.apfs"))
        try:
            vol = c.volumes()[0]
            self.assertEqual(stat.S_IMODE(vol.inode(apfs.ROOT_DIR_INO_NUM).mode), 0o755)
            etc_id, _ = vol.lookup("/etc")
            secret_id, _ = vol.lookup("/etc/secret")
            self.assertEqual(stat.S_IMODE(vol.inode(etc_id).mode), 0o755)
            self.assertEqual(stat.S_IMODE(vol.inode(secret_id).mode), 0o700)
        finally:
            c.close()

    def test_sensors_export_sanitization_and_build_packing(self):
        import apfs
        import tarfile

        def make_raw_tar(entries):
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as tf:
                for name, body, kind in entries:
                    ti = tarfile.TarInfo(name)
                    if kind == "link":
                        ti.type = tarfile.SYMTYPE
                        ti.linkname = "/etc/passwd"
                        tf.addfile(ti)
                    else:
                        ti.type = tarfile.REGTYPE
                        ti.size = len(body)
                        tf.addfile(ti, io.BytesIO(body))
            return buf.getvalue()

        valid_raw = make_raw_tar([
            ("./vendor/etc/sensors/sns_reg_config", b"version=1\n", "file"),
            ("odm/etc/sensors/config/json.lst", b"sm8750_lsm6dsv_0.json\n", "file"),
            ("mnt/vendor/persist/sensors/registry/registry/cal.json", b"{}\n", "file"),
        ])
        sensors_out = self.work / "fw/sensors.tar"
        with patch.object(assemble.subprocess, "run",
                          return_value=subprocess.CompletedProcess([], 0, stdout=valid_raw)):
            with contextlib.redirect_stdout(io.StringIO()) as out_text:
                assemble.export_sensors(self.serial, sensors_out)
        self.assertNotIn(self.serial, out_text.getvalue())
        self.assertEqual(sensors_out.stat().st_mode & 0o777, 0o600)

        # Invalid archives (missing required files, path traversal, symlinks) are rejected without clobbering.
        for bad_entries in [
            [("vendor/etc/sensors/sns_reg_config", b"v", "file")],
            [("vendor/etc/sensors/../../etc/shadow", b"v", "file"),
             ("odm/etc/sensors/config/json.lst", b"j", "file"),
             ("persist/sensors/registry/registry/c", b"c", "file")],
            [("vendor/etc/sensors/sns_reg_config", b"v", "file"),
             ("odm/etc/sensors/config/json.lst", b"j", "file"),
             ("persist/sensors/registry/registry/link", b"", "link")],
        ]:
            raw = make_raw_tar(bad_entries)
            with patch.object(assemble.subprocess, "run",
                              return_value=subprocess.CompletedProcess([], 0, stdout=raw)):
                with self.assertRaises(SystemExit) as err:
                    assemble.export_sensors(self.serial, sensors_out)
                self.assertNotIn(self.serial, str(err.exception))

        for name in assemble.DMGS:
            (self.work / f"{name}.dmg").write_bytes(b"x")
        empty = self.work / "empty_ref"
        empty.mkdir()
        ref_img = self.work / "root.apfs"
        assemble.run([sys.executable, assemble.U / "tools/apfs/mkapfs.py", "-z", "--plain", "fw",
                      "-o", ref_img, f"test={empty}"], stdout=subprocess.DEVNULL)
        expected = dict(tree_sha256=assemble.localfiles.tree_digest(empty),
                        root_sha256=assemble.digest(ref_img),
                        boot_sha256=assemble.localfiles.sha256(b"generic"),
                        firmware_sha256={})
        manifest = {"requires_factory_wifi_mac": False, "root": {"entries": []}, "volume": "test",
                    "files": {"payload/loader-shell.img": "fixture"},
                    "ios": {"dmg_bytes": dict.fromkeys(assemble.DMGS, 1)}, "expected": expected}
        output = self.work / "out_sensors"
        args = SimpleNamespace(ipsw=self.work, modem=sensors_out, bluetooth=sensors_out, zap=sensors_out,
                               iris=None, output=output, header_version=1, wifi_mac_file=None,
                               sensors=sensors_out)

        def seal(root, payload, image, address=None, **options):
            image.write_bytes(b"personal" if options.get("private_output") else b"generic")

        with (patch.object(assemble, "load_release", return_value=(manifest, [])),
              patch.object(assemble, "seven_zip", return_value="7zz"), patch.object(assemble, "extract_ios"),
              patch.object(assemble, "var_skeleton"), patch.object(assemble, "firmware", return_value={}),
              patch.object(assemble, "seal_boot", side_effect=seal) as sealer,
              contextlib.redirect_stdout(io.StringIO())):
            assemble.build(args)
        self.assertEqual(sealer.call_count, 2)
        self.assertEqual((output / "boot-ios.img").read_bytes(), b"personal")
        self.assertEqual((output / "root.apfs").stat().st_mode & 0o777, 0o600)
        c = apfs.Container(str(output / "root.apfs"))
        try:
            vol = c.volumes()[0]
            tar_ino, _ = vol.lookup("/fw/sensors.tar")
            self.assertEqual(stat.S_IMODE(vol.inode(tar_ino).mode), 0o600)
        finally:
            c.close()


if __name__ == "__main__":
    unittest.main()
