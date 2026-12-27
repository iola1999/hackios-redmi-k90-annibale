#!/usr/bin/env python3
"""Check cycle startup against complete fastboot replies without a device."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "cycle.py"
sys.path.insert(0, str(SOURCE.parent))
spec = importlib.util.spec_from_file_location("cycle", SOURCE)
cycle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cycle)


class LoaderStateTests(unittest.TestCase):
    def check_state(self, **overrides):
        # boot-menu answers empty, as a loader from before the variable does
        replies = {"devices": "xnuloader\tfastboot\n", "product": "xnuloader",
                   "result": "idle", "boot-menu": "", "ramdisk-state": "idle 0 0 0"}
        replies.update(overrides)
        calls = []

        def run(argv, **kwargs):
            calls.append(argv)
            key = "devices" if argv == ["fastboot", "devices"] else argv[-1]
            self.assertTrue(argv == ["fastboot", "devices"] or
                            argv[:4] == ["fastboot", "-s", "xnuloader", "getvar"])
            value = replies[key]
            output = value if key == "devices" else f"(bootloader) {key}: {value}\nFinished. Total time: 0.003s\n"
            return subprocess.CompletedProcess(argv, overrides.get("rc", 0), output, "")

        with patch.object(cycle.subprocess, "run", side_effect=run):
            result = cycle.loader_ready()
        return result, calls

    def test_valid_idle_forms_and_unallocated_window(self):
        for state in ("idle", "idle 0 0"):
            for window in ("0", "300000000"):
                with self.subTest(state=state, window=window):
                    self.assertIsNone(self.check_state(**{"result": state, "ramdisk-state": "idle 0 0 " + window})[0])

    def test_missing_exact_serial_stops_before_queries(self):
        for devices in ("", "\tfastboot\n", "xnuloader-other\tfastboot\n", "xnuloader\tfastboot\nxnuloader\tfastboot\n"):
            with self.subTest(devices=devices):
                result, calls = self.check_state(devices=devices)
                self.assertIsNotNone(result)
                self.assertEqual(calls, [["fastboot", "devices"]])

    def test_nonzero_fields_duplicate_responses_and_failure_stop(self):
        for config in ({"result": "idle 1 0"}, {"result": "idle 0 1"},
                       {"result": "idle 0 0 0"}, {"result": "idle\nresult: running"},
                       {"result": "idle\nFAILED (remote: query failed)"},
                       {"ramdisk-state": "ready 400000 400000 300000000"},
                       {"ramdisk-state": "idle 0 0 0 extra"}, {"product": "annibale"}, {"rc": 1}):
            with self.subTest(config=config):
                self.assertIsNotNone(self.check_state(**config)[0])

    def test_idle_from_a_counting_boot_menu_is_not_ready(self):
        self.assertEqual(self.check_state(**{"boot-menu": "active"})[0], "loader boot menu is still counting down")
        for menu in ("off", ""):
            with self.subTest(menu=menu):
                result, calls = self.check_state(**{"boot-menu": menu})
                self.assertIsNone(result)
                self.assertIn(["fastboot", "-s", "xnuloader", "getvar", "boot-menu"], calls)

    def test_restart_noted_by_recovery_is_printed(self):
        note = "RESTARTED: the loader answered from its boot menu; the device had reset and started again"
        recovered = subprocess.CompletedProcess([], 0, note + "\nloader Fastboot idle and empty RAM verified\n", "")
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(cycle, "EVIDENCE", Path(directory)), \
                patch.object(cycle.subprocess, "run", return_value=recovered), \
                patch.object(cycle, "loader_ready", return_value=None), \
                patch("builtins.print") as printed:
            self.assertIsNone(cycle.ensure_loader_idle())
        self.assertTrue(any(note in str(call.args[0]) for call in printed.call_args_list))

    def test_shared_recovery_is_followed_by_independent_state_checks(self):
        sent = []

        def run(argv, **kwargs):
            sent.append([str(x) for x in argv])
            self.assertTrue(str(argv[1]).endswith("recover-loader.py"))
            return subprocess.CompletedProcess(argv, 0, "recovered\n", "")

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(cycle, "EVIDENCE", Path(directory)), \
                patch.object(cycle.subprocess, "run", side_effect=run), \
                patch.object(cycle, "loader_ready", return_value=None) as ready:
            self.assertIsNone(cycle.ensure_loader_idle())
            ready.assert_called_once()
        self.assertEqual(len(sent), 1)

    def test_successful_recovery_does_not_accept_invalid_final_state(self):
        recovered = subprocess.CompletedProcess([], 0, "recovered\n", "")
        for failure in ("no xnuloader in fastboot devices", "loader result is not idle",
                        "loader RAM disk is not empty", "loader product is not xnuloader"):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory, \
                    patch.object(cycle, "EVIDENCE", Path(directory)), \
                    patch.object(cycle.subprocess, "run", return_value=recovered), \
                    patch.object(cycle, "loader_ready", return_value=failure):
                self.assertEqual(cycle.ensure_loader_idle(), failure)

    def test_recovery_failure_stops_before_further_device_queries(self):
        failed = subprocess.CompletedProcess([], 1, "", "stop failed")
        with tempfile.TemporaryDirectory() as directory, \
                patch.object(cycle, "EVIDENCE", Path(directory)), \
                patch.object(cycle.subprocess, "run", return_value=failed) as run, \
                patch.object(cycle, "loader_ready") as ready:
            self.assertIsNotNone(cycle.ensure_loader_idle())
            ready.assert_not_called()
            run.assert_called_once()
            self.assertTrue(str(run.call_args.args[0][1]).endswith("recover-loader.py"))

    def test_recovery_exception_is_recorded(self):
        for error in (OSError("missing client"), subprocess.TimeoutExpired(["python3"], 180)):
            with self.subTest(error=type(error).__name__), tempfile.TemporaryDirectory() as directory, \
                    patch.object(cycle, "EVIDENCE", Path(directory)), \
                    patch.object(cycle.subprocess, "run", side_effect=error), \
                    patch.object(cycle, "loader_ready") as ready:
                self.assertIsNotNone(cycle.ensure_loader_idle())
                self.assertTrue((Path(directory) / "cycle-recovery.json").is_file())
                ready.assert_not_called()

    def test_round_sends_requested_loader_once_and_keeps_slot_preflight(self):
        for recovered_image in (False, True):
            with self.subTest(recovered_image=recovered_image), tempfile.TemporaryDirectory() as directory, \
                    patch.object(cycle, "EVIDENCE", Path(directory)), \
                    patch.dict(sys.modules, {"numpy": object()}), \
                    patch.dict(cycle.os.environ, {"ANDROID_SERIAL": "test-device", "LOADER_IMAGE": "new.img"}, clear=True), \
                    patch.object(sys, "argv", ["cycle.py", "test", "--reuse", "source"]), \
                    patch.object(cycle, "loader_ready", return_value=None), \
                    patch.object(cycle, "slot_preflight", return_value="stop before upload") as slot, \
                    patch.object(cycle.subprocess, "Popen", side_effect=AssertionError("unexpected command")):
                boots = []
                in_lk = recovered_image

                def run(argv, **kwargs):
                    nonlocal in_lk
                    reply = ""
                    if argv[1].name == "run-auto.py":
                        argv[-2].mkdir()
                        (argv[-2] / "manifest.json").write_text('{"cmdline":""}')
                    elif argv[1].name == "reboot-lk.py":
                        self.assertFalse(boots, "the first recovery already booted the requested image")
                        in_lk = True
                    else:
                        self.assertEqual(argv[1].name, "recover-loader.py")
                        if in_lk:
                            boots.append(cycle.os.environ["LOADER_IMAGE"])
                            reply = "LOADER_IMAGE sent, idle loader verified\n"
                    return subprocess.CompletedProcess(argv, 0, reply, "")

                with patch.object(cycle, "run", side_effect=run), patch("builtins.print"):
                    self.assertEqual(cycle.main(), 1)
                self.assertEqual(boots, ["new.img"])
                slot.assert_called_once()

    def test_checkpoint_uses_shared_native_recovery_after_verified_lk(self):
        with patch.dict(cycle.os.environ, {"ANDROID_SERIAL": "test-device"}), \
                patch.object(cycle, "run", return_value=subprocess.CompletedProcess([], 0)) as run, \
                patch.object(cycle, "ensure_loader_idle", return_value=None) as recover:
            self.assertIsNone(cycle.checkpoint())
            self.assertTrue(str(run.call_args.args[0][1]).endswith("reboot-lk.py"))
            recover.assert_called_once()

    def test_checkpoint_failure_never_attempts_slot_selection(self):
        with patch.dict(cycle.os.environ, {"ANDROID_SERIAL": "test-device"}), \
                patch.object(cycle, "run", return_value=subprocess.CompletedProcess([], 1)), \
                patch.object(cycle, "ensure_loader_idle") as recover:
            self.assertIsNotNone(cycle.checkpoint())
            recover.assert_not_called()

    def test_command_errors_and_timeouts_stop(self):
        devices = subprocess.CompletedProcess(["fastboot", "devices"], 0, "xnuloader\tfastboot\n", "")
        for failure in (OSError("missing client"), subprocess.TimeoutExpired(["fastboot"], 5)):
            for before_query in (False, True):
                with self.subTest(failure=type(failure).__name__, before_query=before_query):
                    replies = [devices, failure] if before_query else [failure]
                    with patch.object(cycle.subprocess, "run", side_effect=replies):
                        self.assertIsNotNone(cycle.loader_ready())

    def test_slot_budget_resets_only_below_three_and_rejects_missing_reading(self):
        for reading in ("3", "5", "6", "7"):
            with patch.object(cycle, "loader_var", return_value=reading), patch.object(cycle, "checkpoint") as reset:
                self.assertIsNone(cycle.slot_preflight())
                reset.assert_not_called()
        for reading in ("0", "1", "2"):
            with patch.object(cycle, "loader_var", return_value=reading), \
                    patch.object(cycle, "checkpoint", return_value=None) as reset:
                self.assertIsNone(cycle.slot_preflight())
                reset.assert_called_once()
        for reading in ("", "8", "-1", "7\nslot-retry-count:a: 0"):
            with patch.object(cycle, "loader_var", return_value=reading), patch.object(cycle, "checkpoint") as reset:
                self.assertIsNotNone(cycle.slot_preflight())
                reset.assert_not_called()

    def test_fastboot_requires_valid_and_enumerated_serial(self):
        for serial in ("", " ", "test serial"):
            with self.subTest(serial=serial), patch.object(cycle.subprocess, "run") as run:
                with self.assertRaises(RuntimeError):
                    cycle.fastboot("reboot", serial=serial)
                run.assert_not_called()
        enumeration = subprocess.CompletedProcess(["fastboot", "devices"], 0, "\tfastboot\n", "")
        with patch.object(cycle.subprocess, "run", return_value=enumeration) as run:
            with self.assertRaises(RuntimeError):
                cycle.fastboot("reboot")
            run.assert_called_once_with(["fastboot", "devices"], capture_output=True, text=True, timeout=5)

    def test_cycle_leaves_utc_sampling_to_the_usb_runner(self):
        for extra in ("", "boot_epoch=1800000000"):
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as directory, \
                    patch.object(cycle, "EVIDENCE", Path(directory)), \
                    patch.dict(sys.modules, {"numpy": object()}), \
                    patch.dict(cycle.os.environ, {}, clear=True), \
                    patch.object(sys, "argv", ["cycle.py", "test", "--boot-args", extra]), \
                    patch.object(cycle, "recover_loader", return_value=(None, False)) as idle, \
                    patch.object(cycle, "slot_preflight", return_value=None) as slot, \
                    patch.object(cycle.time, "time", return_value=1801929600.75) as clock:
                def run(argv, **kwargs):
                    if argv[1].name == "package.py":
                        clock.assert_not_called()
                        return subprocess.CompletedProcess(argv, 0)
                    idle.assert_not_called()
                    slot.assert_not_called()
                    self.assertEqual(argv[1].name, "make-payload.py")
                    self.assertEqual([arg for arg in argv[-1].split() if arg.startswith("boot_epoch=")],
                                     [extra] if extra else [])
                    return subprocess.CompletedProcess(argv, 1, "", "")

                with patch.object(cycle, "run", side_effect=run) as child, patch("builtins.print"):
                    self.assertEqual(cycle.main(), 1)
                    self.assertEqual(child.call_count, 2)
                clock.assert_not_called()

    def test_read_only_nas_options_cannot_be_overridden(self):
        for override in ("modem_no_wds=0", "bb=1", "modem_pin_verify=1", "modem_enroll=1", "modem_loc_probe=1",
                         "ipa_data=1"):
            with self.subTest(override=override), \
                    patch.object(sys, "argv", ["cycle.py", "test", "--nas-read-only", "--boot-args", override]), \
                    patch.object(cycle, "run") as run, patch("sys.stderr"):
                with self.assertRaises(SystemExit):
                    cycle.main()
                run.assert_not_called()


class UnhealthyRoundTests(unittest.TestCase):
    SHELL = ("2026-11-18 01:38:15.400737+0800 backboardd[329:3602] [SystemShell] System shell connected: "
             "<BKSystemShellClient: 0x10a550510; SpringBoard.{pid}; bundleIdentifier: com.apple.springboard>\n")

    def check(self, *logs):
        with tempfile.TemporaryDirectory() as td:
            for i, text in enumerate(logs):
                (Path(td) / f"s{i:03d}.log").write_bytes(b"\xff\x00binary\n" + text.encode())
            return cycle.unhealthy(Path(td))

    def test_healthy_round_is_left_running(self):
        self.assertIsNone(self.check(self.SHELL.format(pid=30), self.SHELL.format(pid=30) + "other lines\n"))

    def test_held_round_reports_late_cpu_peak_after_cooling(self):
        with tempfile.TemporaryDirectory() as td, patch("builtins.print") as printed:
            base = Path(td)
            logs = base / "run"
            logs.mkdir()
            early = "cpufreq: domain 0 in 30 s: 384 MHz 60%; 3 changes, 18 us each; 0 times at the limit; hottest 83.0 C\n"
            (logs / "s000.log").write_text(early)
            self.assertTrue(cycle.write_render_report(base, None))
            report = base / "render-report.txt"
            self.assertIn("domain 1 unavailable", report.read_text())
            (logs / "s001.log").write_text(early +
                "cpufreq: domain 1 in 30 s: 4320 MHz 50%; 2 changes, 22 us each; 2 times at the limit; hottest 100.8 C\n"
                "cpufreq: domain 1 in 30 s: 1017 MHz 100%; 0 changes, 0 us each; 0 times at the limit; hottest 34.1 C\n")
            self.assertTrue(cycle.write_render_report(base, None))
            line = next(s for s in report.read_text().splitlines() if s.startswith("CPU peaks:"))
            self.assertIn("domain 0 83.0 C, domain 1 100.8 C", line)
            self.assertIn("WARNING", line)
            printed.assert_any_call(line, flush=True)

    def test_stopped_gpu_or_restarting_springboard_is_torn_down(self):
        stop = "adreno8: external BO health check failed; submissions closed and pages retained until cold reset\n"
        self.assertEqual(self.check(self.SHELL.format(pid=30), stop), "the GPU stopped")
        self.assertEqual(self.check(self.SHELL.format(pid=30), self.SHELL.format(pid=335) + self.SHELL.format(pid=352)),
                         "SpringBoard ran as 3 processes")


if __name__ == "__main__":
    unittest.main()
