#!/usr/bin/env python3
"""Offline unit tests for make-payload.py runtime --identity/--memsize validation and XNUP output."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

WORKSPACE = Path(__file__).resolve().parents[3]
MAKE_PAYLOAD = WORKSPACE / "tools/k90auto/make-payload.py"
MKPAYLOAD = WORKSPACE / "hackios-xnu-kernel/xnuloader/mkpayload.py"
FACTORY = "02:00:00:00:00:01"


def make_min_macho64(vmsize=0x4000):
    """Build a minimal 64-bit Mach-O with one LC_SEGMENT_64 of the given vmsize."""
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, 0x0100000C, 0, 2, 1, 72, 0, 0)
    seg = struct.pack(
        "<II16sQQQQiiii",
        0x19,               # LC_SEGMENT_64
        72,                 # cmdsize
        b"__TEXT",
        0xFFFFFFF004000000, # vmaddr
        vmsize,             # vmsize
        0,                  # fileoff
        0,                  # filesize
        5, 5, 0, 0,
    )
    return header + seg


def parse_xnup_entries(blob):
    """Parse XNUP payload header and return a dict of {entry_name: raw_bytes}."""
    magic, body_size = struct.unpack_from("<II", blob, 0)
    assert magic == 0x50554E58, f"unexpected magic {magic:#x}"
    assert len(blob) == 8 + body_size
    entries = {}
    pos = 8
    while pos < len(blob):
        raw_name, size, _ = struct.unpack_from("<16sII", blob, pos)
        pos += 24
        name = raw_name.split(b"\0", 1)[0].decode("ascii")
        if not name:
            break
        entries[name] = blob[pos:pos + size]
        pos += size + (-size % 16)
    return entries


def prepare_fake_workspace(root):
    """Create a minimal workspace tree with a dummy kernel, ramdisk, manifest, and flashboot."""
    kernel_repo = root / "hackios-xnu-kernel"
    (kernel_repo / "xnuloader").mkdir(parents=True)
    (kernel_repo / "out").mkdir(parents=True)
    (kernel_repo / "userland").mkdir(parents=True)
    (kernel_repo / "xnuloader/mkpayload.py").symlink_to(MKPAYLOAD)
    (kernel_repo / "xnuloader/wifi_mac.py").symlink_to(MKPAYLOAD.with_name("wifi_mac.py"))
    (kernel_repo / "xnuloader/loader_01_base_log_dt.inc").symlink_to(
        MKPAYLOAD.with_name("loader_01_base_log_dt.inc")
    )
    (kernel_repo / "fw-wifi").mkdir()
    (kernel_repo / "fw-wifi/mac").write_text(FACTORY + "\n")

    kernel_path = kernel_repo / "out/xnu12377-test.bin"
    kernel_bytes = make_min_macho64()
    kernel_path.write_bytes(kernel_bytes)
    kernel_sha = hashlib.sha256(kernel_bytes).hexdigest()

    ramdisk_dir = kernel_repo / "out/pack"
    ramdisk_dir.mkdir(parents=True)
    ramdisk_path = ramdisk_dir / "root.apfs"
    ramdisk_bytes = b"R" * 4096
    ramdisk_path.write_bytes(ramdisk_bytes)
    ramdisk_sha = hashlib.sha256(ramdisk_bytes).hexdigest()
    (ramdisk_dir / "manifest.json").write_text(json.dumps({
        "root_sha256": ramdisk_sha,
        "gpu_speed": 3,
        "wifi_fw": dict.fromkeys(["amss20.bin", "regdb.bin", "bd_p11.elf", "phy_ucode20.elf"], "fixture"),
        "bt_fw": dict.fromkeys(["hmtbtfw20.tlv", "hmtbtfw20.ver", "hmtnv20.bin"], "fixture"),
    }))

    boot_path = kernel_repo / "userland/flashboot.apfs"
    boot_path.write_bytes(b"B" * 4096)

    evidence = root / "evidence"
    kdir = evidence / "kernel-12377-test"
    kdir.mkdir(parents=True)
    (kdir / "kernel.json").write_text(json.dumps({
        "kernel": {
            "path": "hackios-xnu-kernel/out/xnu12377-test.bin",
            "bytes": len(kernel_bytes),
            "sha256": kernel_sha,
        }
    }))
    return evidence


class MakePayloadValidationTests(unittest.TestCase):
    def invoke(self, args, env_overrides=None, cwd=None):
        env = {k: v for k, v in os.environ.items() if k not in ("MEMSIZE", "IDENTITY", "K90_WIFI_MAC_FILE")}
        if env_overrides:
            env.update(env_overrides)
        return subprocess.run(
            [sys.executable, str(MAKE_PAYLOAD), *args],
            cwd=cwd or WORKSPACE,
            env=env,
            capture_output=True,
            text=True,
        )

    def test_missing_both_memsize_and_identity_fails_fast(self):
        res = self.invoke(["12377-test", "r1", "out/pack/root.apfs", ""])
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("missing MEMSIZE and IDENTITY", res.stderr)

    def test_missing_only_memsize_or_identity(self):
        r1 = self.invoke(["12377-test", "r1", "out/pack/root.apfs", ""], {"IDENTITY": "v57"})
        self.assertNotEqual(r1.returncode, 0)
        self.assertIn("missing MEMSIZE", r1.stderr)

        r2 = self.invoke(["12377-test", "r1", "out/pack/root.apfs", ""], {"MEMSIZE": "300000000"})
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("missing IDENTITY", r2.stderr)

    def test_invalid_identity_rejected(self):
        for bad in ("v58", "V57", "iphone17", "d22 "):
            res = self.invoke(
                ["12377-test", "r1", "out/pack/root.apfs", ""],
                {"MEMSIZE": "300000000", "IDENTITY": bad},
            )
            self.assertNotEqual(res.returncode, 0, bad)
            self.assertIn("invalid IDENTITY", res.stderr)

    def test_invalid_memsize_format_range_and_alignment_rejected(self):
        cases = [
            ("0x300000000", "expected bare hex"),
            ("nothex", "expected bare hex"),
            ("0", "must be within"),
            ("10000000", "must be within"),
            ("400000000", "must be within"),
            ("300000001", "must be aligned"),
            ("301000000", "must be aligned"),
        ]
        for bad, snippet in cases:
            res = self.invoke(
                ["12377-test", "r1", "out/pack/root.apfs", ""],
                {"MEMSIZE": bad, "IDENTITY": "v57"},
            )
            self.assertNotEqual(res.returncode, 0, bad)
            self.assertIn(snippet, res.stderr)

    def test_conflicting_cli_and_env_rejected(self):
        r1 = self.invoke(
            ["--identity", "d22", "12377-test", "r1", "out/pack/root.apfs", ""],
            {"MEMSIZE": "300000000", "IDENTITY": "v57"},
        )
        self.assertNotEqual(r1.returncode, 0)
        self.assertIn("conflicting identity", r1.stderr)

        r2 = self.invoke(
            ["--memsize=180000000", "12377-test", "r1", "out/pack/root.apfs", ""],
            {"MEMSIZE": "300000000", "IDENTITY": "v57"},
        )
        self.assertNotEqual(r2.returncode, 0)
        self.assertIn("conflicting memsize", r2.stderr)

    def test_read_only_payload_rejects_enrollment_key(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = prepare_fake_workspace(root)
            env = {"K90_EVIDENCE": str(evidence), "MEMSIZE": "300000000", "IDENTITY": "v57"}
            for index, extra in enumerate(("modem_enroll", "modem_enroll=0", "modem=3 modem_enroll=1")):
                with self.subTest(extra=extra):
                    tag = f"enroll-{index}"
                    result = self.invoke(["12377-test", tag, "out/pack/root.apfs", extra], env, cwd=root)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("forbid-cmd: cmdline carries modem_enroll", result.stderr)
                    self.assertFalse((evidence / f"kernel-12377-test-{tag}/manifest.json").exists())
                    self.assertFalse((root / f"hackios-xnu-kernel/out/handoff-12377-test-{tag}.bin").exists())
            control = self.invoke(
                ["12377-test", "read-uim", "out/pack/root.apfs", "modem_uim_extended=1"], env, cwd=root,
            )
            self.assertEqual(control.returncode, 0, control.stderr)
            manifest = json.loads((evidence / "kernel-12377-test-read-uim/manifest.json").read_text())
            entries = parse_xnup_entries((root / manifest["payload"]["path"]).read_bytes())
            tokens = entries["cmdline"].rstrip(b"\0").decode().split()
            self.assertIn("modem_uim_extended=1", tokens)
            self.assertNotIn("modem_enroll", [arg.split("=", 1)[0] for arg in tokens])

    def test_warn_when_reusing_a_root_from_an_older_packer(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = prepare_fake_workspace(root)
            path = root / "hackios-xnu-kernel/out/pack/manifest.json"
            pack = json.loads(path.read_text())
            pack["package_script_sha256"] = "0" * 64
            pack["package_control_sha256"] = hashlib.sha256(MAKE_PAYLOAD.with_name("package_control.py").read_bytes()).hexdigest()
            path.write_text(json.dumps(pack))
            env = {"K90_EVIDENCE": str(evidence), "MEMSIZE": "300000000", "IDENTITY": "v57"}
            result = self.invoke(["12377-test", "replay", "out/pack/root.apfs", ""], env, cwd=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("different package.py", result.stderr)
            self.assertNotIn("different package_control.py", result.stderr)

    def test_absolute_kernel_and_userland_root_pack(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = prepare_fake_workspace(root)
            kdir = evidence / "kernel-12377-test"
            record = json.loads((kdir / "kernel.json").read_text())
            record["kernel"]["path"] = str(root / record["kernel"]["path"])
            (kdir / "kernel.json").write_text(json.dumps(record))
            (root / "hackios-xnu-userland").mkdir()
            pack = (root / "hackios-xnu-kernel/out/pack").rename(root / "hackios-xnu-userland/pack")
            env = {"K90_EVIDENCE": str(evidence), "MEMSIZE": "300000000", "IDENTITY": "v57"}

            result = self.invoke(["12377-test", "custom-root", str(pack / "root.apfs"), "pcie=0"], env, cwd=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = json.loads((evidence / "kernel-12377-test-custom-root/manifest.json").read_text())
            entries = parse_xnup_entries((root / manifest["payload"]["path"]).read_bytes())
            self.assertEqual(entries["kernel"], make_min_macho64())
            self.assertEqual(entries["ramdisk"], (pack / "root.apfs").read_bytes())

    def test_end_to_end_env_and_cli_flags_embed_entries_and_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = prepare_fake_workspace(root)

            r_env = self.invoke(
                ["12377-test", "r-env", "out/pack/root.apfs", "gpu_tl=1"],
                {"K90_EVIDENCE": str(evidence), "MEMSIZE": "340000000", "IDENTITY": "v57"},
                cwd=root,
            )
            self.assertEqual(r_env.returncode, 0, r_env.stderr)
            manifest_env = json.loads((evidence / "kernel-12377-test-r-env/manifest.json").read_text())
            self.assertEqual(manifest_env["memsize"], "340000000")
            self.assertEqual(manifest_env["identity"], "v57")
            entries_env = parse_xnup_entries((root / manifest_env["payload"]["path"]).read_bytes())
            self.assertEqual(entries_env["memsize"], b"340000000\0")
            self.assertEqual(entries_env["identity"], b"v57\0")
            cmdline = entries_env["cmdline"].rstrip(b"\0").decode()
            self.assertEqual([arg for arg in cmdline.split() if arg.startswith("wifi_awdl=")], ["wifi_awdl=1"])
            self.assertTrue({"pcie=10", "wifi_station=1", "wifi_ba=1", "wifi_mac=" + FACTORY, "bt=4", "cam=5",
                             "touchscreen=2", "buttons=1", "battery=1", "metal=1",
                             "modem=3", "bb=1", "ipa_data=1", "modem_no_wds=0",
                             "bb_sim_activation=1", "modem_nas_usage=2"}
                            <= set(cmdline.split()))
            self.assertFalse(any(word.startswith("sensors_") for word in cmdline.split()))
            self.assertNotIn(FACTORY, str(manifest_env))
            self.assertEqual(manifest_env["factory_wifi_cmdline_sha256"], hashlib.sha256(cmdline.encode()).hexdigest())
            self.assertIn("--forbid-entry", manifest_env["argv"])
            forbid_pairs = [
                manifest_env["argv"][i + 1]
                for i, tok in enumerate(manifest_env["argv"][:-1])
                if tok == "--forbid-entry"
            ]
            self.assertIn("usb_handoff", forbid_pairs)

            r_cli = self.invoke(
                ["--memsize", "300000000", "--identity=v57", "12377-test", "r-cli", "out/pack/root.apfs",
                 "-v modem=3 modem_no_wds=1 wifi_awdl=0 wifi_ba=0"],
                {"K90_EVIDENCE": str(evidence)},
                cwd=root,
            )
            self.assertEqual(r_cli.returncode, 0, r_cli.stderr)
            manifest_cli = json.loads((evidence / "kernel-12377-test-r-cli/manifest.json").read_text())
            self.assertEqual(manifest_cli["memsize"], "300000000")
            self.assertEqual(manifest_cli["identity"], "v57")
            self.assertIn("-v", manifest_cli["cmdline"].split())
            self.assertIn("modem=3", manifest_cli["cmdline"].split())
            self.assertNotIn("bb=1", manifest_cli["cmdline"].split())
            entries_cli = parse_xnup_entries((root / manifest_cli["payload"]["path"]).read_bytes())
            args = entries_cli["cmdline"].rstrip(b"\0").decode().split()
            self.assertEqual([arg for arg in args if arg.startswith("wifi_awdl=")], ["wifi_awdl=0"])
            self.assertIn("wifi_station=1", args)
            self.assertEqual([arg for arg in args if arg.startswith("wifi_ba=")], ["wifi_ba=0"])
            self.assertEqual(entries_cli["memsize"], b"300000000\0")
            self.assertEqual(entries_cli["identity"], b"v57\0")

    def test_kernel_with_default_table_gets_short_cmdline(self):
        sys.path.insert(0, str(WORKSPACE / "tools/k90auto"))
        from boot_profile import kernel_defaults
        table = " ".join(f"{key}={value}" for key, value in kernel_defaults().items()).encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = prepare_fake_workspace(root)
            kernel = root / "hackios-xnu-kernel/out/xnu12377-test.bin"
            kernel.write_bytes(kernel.read_bytes() + table + b"\0")
            record_path = evidence / "kernel-12377-test/kernel.json"
            record = json.loads(record_path.read_text())
            record["kernel"].update(bytes=kernel.stat().st_size, sha256=hashlib.sha256(kernel.read_bytes()).hexdigest())
            record_path.write_text(json.dumps(record))
            env = {"K90_EVIDENCE": str(evidence), "MEMSIZE": "340000000", "IDENTITY": "v57"}

            result = self.invoke(["12377-test", "short", "out/pack/root.apfs", "gpu_tl=1"], env, cwd=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn("ANNIBALE_BOOT_DEFAULTS", result.stderr)
            manifest = json.loads((evidence / "kernel-12377-test-short/manifest.json").read_text())
            args = manifest["cmdline"].split()
            for expected in ("battery=1", "pcie=10", "cam=5", "wifi_awdl=1", "dl_max=1", "modem=3", "bb=1"):
                self.assertIn(expected, args)
            for absent in ("touchscreen", "metal", "bt", "wifi_station", "wifi_ba", "fb_hz", "boot_defaults"):
                self.assertNotIn(absent, [arg.split("=", 1)[0] for arg in args])

            minimal = self.invoke(["--minimal", "12377-test", "min", "out/pack/root.apfs", "pcie=0"], env, cwd=root)
            self.assertEqual(minimal.returncode, 0, minimal.stderr)
            args = json.loads((evidence / "kernel-12377-test-min/manifest.json").read_text())["cmdline"].split()
            self.assertIn("boot_defaults=0", args)
            self.assertNotIn("modem", [arg.split("=", 1)[0] for arg in args])

    def test_missing_wifi_input_fails_before_payload_and_offline_is_explicit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = prepare_fake_workspace(root)
            env = {"K90_EVIDENCE": str(evidence), "MEMSIZE": "300000000", "IDENTITY": "v57"}
            (root / "hackios-xnu-kernel/fw-wifi/mac").unlink()
            args = ["12377-test", "wifi", "out/pack/root.apfs"]
            result = self.invoke([*args, ""], env, cwd=root)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing factory Wi-Fi address", result.stderr)
            self.assertFalse((evidence / "kernel-12377-test-wifi").exists())
            result = self.invoke([*args, "pcie=0 bt=0"], env, cwd=root)
            self.assertEqual(result.returncode, 0, result.stderr)
            manifest = json.loads((evidence / "kernel-12377-test-wifi/manifest.json").read_text())
            self.assertNotIn("wifi_mac", manifest["cmdline"])
            self.assertNotIn("pcie=10", manifest["cmdline"])

    def test_resident_offset_192mib_room_and_boundary(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evidence = prepare_fake_workspace(root)
            env = {"K90_EVIDENCE": str(evidence), "MEMSIZE": "340000000", "IDENTITY": "v57"}
            kpath = root / "hackios-xnu-kernel/out/xnu12377-test.bin"
            kjson = evidence / "kernel-12377-test/kernel.json"

            # Kernel vmsize = 128 MiB + 4 KiB ramdisk crosses 128 MiB but fits below 192 MiB.
            kb_ok = make_min_macho64(0x08000000)
            kpath.write_bytes(kb_ok)
            rec = json.loads(kjson.read_text())
            rec["kernel"].update(bytes=len(kb_ok), sha256=hashlib.sha256(kb_ok).hexdigest())
            kjson.write_text(json.dumps(rec))
            ok = self.invoke(["12377-test", "over128", "out/pack/root.apfs", "pcie=0"], env, cwd=root)
            self.assertEqual(ok.returncode, 0, ok.stderr)

            # Kernel vmsize = 192 MiB + 4 KiB ramdisk crosses 192 MiB and must fail.
            kb_bad = make_min_macho64(0x0C000000)
            kpath.write_bytes(kb_bad)
            rec["kernel"].update(bytes=len(kb_bad), sha256=hashlib.sha256(kb_bad).hexdigest())
            kjson.write_text(json.dumps(rec))
            bad = self.invoke(["12377-test", "over192", "out/pack/root.apfs", "pcie=0"], env, cwd=root)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("fit between the kernel and the resident image", bad.stderr)


if __name__ == "__main__":
    unittest.main()
