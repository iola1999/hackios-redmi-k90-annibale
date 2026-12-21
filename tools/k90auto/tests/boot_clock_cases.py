"""USB clock cases for the offline loader runner tests."""
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import time


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class BootClockCases:
    def test_usb_accepts_and_records_smaller_memory_window(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, memsize="340000000")
            result = self.invoke(root, base, FB_WINDOW="240000000", FB_AFTER_STOP="returned")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            staged = json.loads((base / "run/staged-payload.json").read_text())
            self.assertEqual(staged["requested_window_bytes"], 13 << 30)
            self.assertEqual(staged["actual_window_bytes"], 9 << 30)
            self.assertIn(["oem", "run"], self.sent(root))

    def test_invalid_loader_window_stops_before_kernel(self):
        for window in ("0", "17e000000", "240000001", "380000000"):
            with self.subTest(window=window), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                base = self.prepare(root, memsize="340000000")
                result = self.invoke(root, base, FB_WINDOW=window)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("invalid memory window", result.stderr)
                self.assertNotIn(["oem", "run"], self.sent(root))

    def test_preallocated_different_window_stops_before_upload(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, memsize="340000000")
            result = self.invoke(root, base, FB_INITIAL_RAMDISK="idle 0 0 300000000")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("different memory window allocated", result.stderr)
            self.assertFalse(any(call[0] == "stage" or call == ["oem", "run"] for call in self.sent(root)))

    def test_reuse_restores_wifi_and_keeps_non_command_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = self.CMDLINE + " pcie=10 wifi_station=1 modem_no_wds=1"
            base = self.prepare(root, cmdline=old, memsize="300000000")
            source = root / "hackios-xnu-kernel/out/payload.bin"
            before = self.xnup_entries(source.read_bytes())
            original = digest(source)
            output = root / "next"
            factory = "02:00:00:00:00:01"
            local = root / "radio-address"
            local.write_text(factory + "\n")
            result = subprocess.run([sys.executable, str(root / "tools/k90auto/run-auto.py"),
                                     "--reuse", str(base), str(output), "modem_nas_subscription=1"],
                                    cwd=root, capture_output=True, text=True,
                                    env=dict(os.environ, K90_WIFI_MAC_FILE=str(local)))
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(digest(source), original)
            new = self.xnup_entries((output / "handoff.bin").read_bytes())
            new_cmdline = new.pop(b"cmdline")[24:].rstrip(b"\0").decode()
            before.pop(b"cmdline")
            self.assertEqual(new, before)
            self.assertIn("modem_no_wds=1", new_cmdline.split())
            self.assertIn("modem_nas_subscription=1", new_cmdline.split())
            self.assertIn("wifi_mac=" + factory, new_cmdline.split())
            self.assertNotIn(factory, (output / "manifest.json").read_text() + result.stdout)

    def test_runner_rejects_unsealed_wifi_before_touching_usb(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, cmdline=self.CMDLINE + " pcie=10 wifi_station=1")
            result = self.invoke(root, base)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("needs a sealed factory address", result.stderr)
            self.assertEqual(self.sent(root), [])

    def test_reuse_requires_explicit_bridge_for_live_modem(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, cmdline=self.CMDLINE + " modem=0 bb=1 modem_no_wds=1")
            for i, (options, bridge) in enumerate((("", "bb=1"), ("modem=3", "bb=0"), ("modem=3 bb=1", "bb=1"))):
                with self.subTest(options=options):
                    output = root / f"next-{i}"
                    result = subprocess.run([sys.executable, str(root / "tools/k90auto/run-auto.py"),
                                             "--reuse", str(base), str(output), options],
                                            cwd=root, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    manifest = json.loads((output / "manifest.json").read_text())
                    args = manifest["cmdline"].split()
                    self.assertEqual([arg for arg in args if arg.startswith("bb=")], [bridge])
                    self.assertIn("modem_no_wds=1", args)

    @staticmethod
    def xnup_entries(data):
        magic, size = struct.unpack_from("<II", data)
        assert magic == 0x50554E58 and size == len(data) - 8
        entries = {}
        offset = 8
        while offset < len(data) - 24:
            name, size, _ = struct.unpack_from("<16sII", data, offset)
            end = offset + 24 + size + (-size % 16)
            entries[name.rstrip(b"\0")] = data[offset:end]
            offset = end
        assert data[offset:] == bytes(24)
        return entries

    def test_usb_replaces_stale_epoch_and_hashes_the_staged_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            old = self.CMDLINE + " boot_epoch=1800000000 wifi_mac=02:00:00:00:00:01"
            public = old.rsplit("=", 1)[0] + "=@factory"
            base = self.prepare(root, cmdline=old, manifest_cmdline=public, memsize="180000000")
            manifest_path = base / "manifest.json"
            manifest = json.loads(manifest_path.read_text())
            manifest["factory_wifi_cmdline_sha256"] = hashlib.sha256(old.encode()).hexdigest()
            manifest_path.write_text(json.dumps(manifest))
            template = root / manifest["payload"]["path"]
            before = template.read_bytes()
            start = int(time.time())
            result = self.invoke(root, base, K90_BOOT_CLOCK="host", FB_AFTER_STOP="returned",
                                 EXPECT_PAYLOAD_SHA256=digest(template))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            run = base / "run"
            stage = json.loads((run / "staged-payload.json").read_text())
            reboot = json.loads((run / "reboot.json").read_text())
            staged_path = run / stage["path"]
            self.assertIn(["stage", str(staged_path)], self.sent(root))
            self.assertEqual(template.read_bytes(), before)
            self.assertEqual(json.loads(manifest_path.read_text()), manifest)
            self.assertEqual(stage["template_sha256"], digest(template))
            self.assertEqual(stage["sha256"], digest(staged_path))
            self.assertEqual(stage["sha256"], (root / "payload-stage-sha").read_text())
            self.assertEqual(stage["sha256"], reboot["payload_sha256"])
            self.assertEqual(stage["bytes"], staged_path.stat().st_size)
            self.assertEqual(stage["clock_source"], "host")
            epoch = stage["boot_epoch"]
            self.assertLessEqual(start, epoch)
            self.assertLessEqual(epoch, int(time.time()))
            self.assertGreaterEqual(stage["sample_to_oem_run_seconds"], 0)
            self.assertEqual(stage["cmdline"], f"boot_epoch={epoch} {self.CMDLINE} wifi_mac=@factory")
            old_entries, new_entries = map(self.xnup_entries, (before, staged_path.read_bytes()))
            old_entries.pop(b"cmdline")
            cmd = new_entries.pop(b"cmdline")[24:].rstrip(b"\0").decode()
            self.assertEqual(cmd, f"boot_epoch={epoch} {self.CMDLINE} wifi_mac=02:00:00:00:00:01")
            self.assertEqual(old_entries, new_entries)

    def test_rtc_mode_stages_an_unchanged_template_without_host_time(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            result = self.invoke(root, base, K90_BOOT_CLOCK="rtc", FB_AFTER_STOP="returned")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            stage = json.loads((base / "run/staged-payload.json").read_text())
            template = root / stage["path"]
            self.assertEqual(stage["boot_epoch"], None)
            self.assertEqual(stage["clock_source"], "rtc")
            self.assertEqual(stage["cmdline"], self.CMDLINE)
            self.assertIn(["stage", str(template.resolve())], self.sent(root))
            self.assertEqual(stage["sha256"], (root / "payload-stage-sha").read_text())
            self.assertEqual(stage["sha256"], stage["template_sha256"])
            self.assertNotIn("sample_to_oem_run_seconds", stage)

    def test_usb_clock_rejects_ambiguous_time_and_templates_changed_after_preflight(self):
        for mode, suffix, expected in (
            ("host", " boot_epoch=1800000000 boot_epoch=1800000001", "duplicate boot_epoch"),
            ("host", " boot_epoch=1", "duplicate or malformed"),
            ("rtc", " boot_epoch=1800000000", "rtc requires a template without"),
            ("fixed", "", "must be host or rtc"),
            ("host", "", "changed before staging"),
        ):
            with self.subTest(mode=mode, suffix=suffix), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                base = self.prepare(root, cmdline=self.CMDLINE + suffix)
                template = root / "hackios-xnu-kernel/out/payload.bin"
                tamper = {"FB_TAMPER_TEMPLATE": template} if expected == "changed before staging" else {}
                result = self.invoke(root, base, K90_BOOT_CLOCK=mode, **tamper)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn(expected, result.stderr)
                self.assertFalse(any(args[0] == "stage" for args in self.sent(root)))
                self.assertFalse((base / "run/staged-payload.bin").exists())

    def test_clock_expansion_requires_both_ends_to_support_long_arguments(self):
        kernel = b"annibale.bootargs.v3:4096"
        cmd = (self.CMDLINE + " pad=").ljust(838, "x") + " last=7"
        for image, capacity in ((b"old", "4096"), (kernel, ""), (kernel, "4096")):
            with self.subTest(image=image, capacity=capacity), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                base = self.prepare(root, cmdline=cmd, kernel=image)
                result = self.invoke(root, base, FB_LINE_LENGTH=capacity, FB_AFTER_STOP="returned")
                if image != kernel or not capacity:
                    self.assertIn("requires a 4 KiB kernel and loader", result.stderr)
                    self.assertFalse(any(call[0] == "stage" for call in self.sent(root)))
                    continue
                self.assertEqual(result.returncode, 0, result.stderr)
                entries = self.xnup_entries((base / "run/staged-payload.bin").read_bytes())
                self.assertEqual(entries[b"kernel4k"][24:24+len(image)], image)
                self.assertTrue(entries[b"cmdline"][24:].rstrip(b"\0").endswith(cmd.encode()))

    def test_round_retry_archives_staged_bytes_and_refreshes_epoch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            result = self.invoke(root, base, runner="round-run.py", K90_BOOT_CLOCK="host",
                                 K90_PANIC_RETRY="2", FB_PANIC_FIRST="1", FB_AFTER_STOP="returned",
                                 FB_KERNEL_LOG="PANIC caller 0x1: UBSAN trap\n")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            first, second = base / "run-attempt-1", base / "run"
            attempts = json.loads((second / "attempts.json").read_text())["attempts"]
            self.assertEqual([x["lottery"] for x in attempts], [True, False])
            records = [json.loads((run / "staged-payload.json").read_text()) for run in (first, second)]
            self.assertLess(records[0]["boot_epoch"], records[1]["boot_epoch"])
            self.assertEqual(records[0]["template_sha256"], records[1]["template_sha256"])
            self.assertNotEqual(records[0]["sha256"], records[1]["sha256"])
            for run, record, attempt in zip((first, second), records, attempts):
                self.assertEqual(digest(run / record["path"]), record["sha256"])
                self.assertEqual(attempt["payload_sha256"], record["sha256"])
