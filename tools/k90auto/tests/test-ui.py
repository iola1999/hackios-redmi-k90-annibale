#!/usr/bin/env python3
"""Offline command failures and AX freshness checks; K90_UI_SOURCE selects an older ui.py."""
import ast
import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent.parent
SOURCE = Path(os.environ.get("K90_UI_SOURCE", HERE / "ui.py"))
PACKAGE = HERE / "package.py"
sys.path.insert(0, str(HERE))

from package_diagnostics import enabled_probes, extension_environment

OLD = "# Demo pid 41 screen 100 200\n10 20 20 40\tUIButton\tOld\t\n"
CURRENT = "# Demo pid 42 screen 100 200\n10 20 20 40\tUIButton\tTarget\t\n"


class UICommandTests(unittest.TestCase):
    def test_usage_runs_without_screenshot_dependencies(self):
        result = subprocess.run([sys.executable, "-S", str(SOURCE)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage:", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_unlock_ignores_old_and_late_confirmations(self):
        import rsh
        import ui

        already = "sb26: unlock notification: not locked\n"
        end = "annsh 42 exit 0 1117 ms\n"
        with patch.object(ui, "execute", side_effect=lambda _, command, observe:
                          rsh.finish(42, already + f"annsh 42 start {command}\n"
                                     + end + already, "stub", observe)) as send, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(ui.unlock("round"))
            self.assertEqual(send.call_count, 3)

    def test_unlock_gives_springboard_more_time_on_retry(self):
        import rsh
        import ui

        def execute(_, command, observe):
            accepted = "sb26: unlock notification: not locked\n" if command.endswith("wait 5") else ""
            return rsh.finish(42, f"annsh 42 start {command}\n{accepted}annsh 42 exit 0 2117 ms\n",
                              "stub", observe)

        with patch.object(ui, "execute", side_effect=execute) as send, \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertTrue(ui.unlock("round"))
            self.assertEqual(send.call_count, 2)

    def test_open_waits_for_springboard_and_checks_native_result(self):
        import rsh
        import ui

        def execute(_, command, observe):
            return rsh.finish(42, f"annsh 42 start {command}\n"
                              "sb26: unlock notification-retry: answer=1 locked_after=0\n"
                              "annsh 42 exit 0 1117 ms\n", "stub", observe)

        with patch.object(ui, "execute", side_effect=execute), \
                patch.object(ui, "rsh", side_effect=["NOT OPENED\n",
                                                     "trollstorehelper: com.apple.Preferences opened\n"]) as open_app, \
                patch.object(sys, "argv", [str(SOURCE), "round", "open", "com.apple.Preferences"]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ui.main(), 1)
            self.assertEqual(ui.main(), 0)
            open_app.assert_called_with(Path("round"), "/annibale/bin/trollstorehelper", "open",
                                        "com.apple.Preferences")

    def test_held_round_screenshot_uses_usb_without_a_queue(self):
        import screenrec
        import shotraw
        import ui

        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory) / "run"
            run.mkdir()
            (run / "reboot.json").write_text('{"left":"running-held"}')

            def fastboot(*args, timeout):
                if args[0] == "get_staged":
                    args[1].write_bytes(bytes([5, 10, 20, 255]))
                return True, {("getvar", "result"): "result: running 0 0\n",
                              ("getvar", "screen"): "screen: 1 1 4 bgra\n"}.get(args, "")

            def verify(raw, png):
                self.assertEqual(raw.read_bytes(), bytes([5, 10, 20, 255]))
                self.assertEqual(shotraw.inspect_shot(raw), (1, 1, 4, "bgra"))
                self.assertTrue(raw.name.startswith("ui-held-"))
                self.assertEqual(png, run / "held.png")

            with patch.object(screenrec, "fastboot", side_effect=fastboot) as usb, \
                    patch.object(shotraw, "to_png", side_effect=verify) as export, \
                    patch.object(sys, "argv", [str(SOURCE), directory, "shot", "held"]), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(ui.main(), 0)
                self.assertEqual([call.args[0] for call in usb.call_args_list],
                                 ["getvar", "oem", "get_staged", "getvar"])
                export.assert_called_once()
            self.assertFalse((run / "shot-request").exists())

    def invoke(self, command, *, fail_at=None, missing_download=False, old=OLD):
        calls = []
        with tempfile.TemporaryDirectory() as directory:
            round_dir = Path(directory)
            ax = round_dir / "run" / "ax"
            ax.mkdir(parents=True)
            local = ax / "ax-Demo.txt"
            if old is not None:
                local.write_text(old)

            def run(argv, **kwargs):
                tool = Path(argv[1]).name
                words = tuple(map(str, argv[3:]))
                calls.append((tool, words))
                status = 2 if len(calls) == fail_at else 0
                output = ""
                if tool == "rsh.py":
                    if words == ("ls", "/private/var/tmp"):
                        output = "f 80 ax-Demo.txt\n"
                    elif words[0] not in ("rm", "notify", "/annibale/bin/anntouch"):
                        self.fail(f"unexpected rsh command: {words}")
                elif tool == "fetch.py":
                    if status == 0 and not missing_download:
                        Path(argv[-1]).write_text(CURRENT)
                else:
                    self.fail(f"unexpected tool: {tool}")
                result = subprocess.CompletedProcess(argv, status, output,
                                                     "transport failed\n" if status else "")
                if kwargs.get("check"):
                    result.check_returncode()
                return result

            output, errors = io.StringIO(), io.StringIO()
            with patch.object(sys, "argv", [str(SOURCE), str(round_dir), *command]), \
                    patch("subprocess.run", side_effect=run), patch("time.sleep"), \
                    patch.dict(sys.modules, {"tour": types.ModuleType("tour")}), \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                with self.assertRaises(SystemExit) as exited:
                    runpy.run_path(str(SOURCE), run_name="__main__")
            data = local.read_text() if local.exists() else None
            return exited.exception.code, output.getvalue(), errors.getvalue(), data, calls

    def test_fetch_failure_preserves_old_file_and_rejects_old_result(self):
        status, output, errors, data, calls = self.invoke(["dump"], fail_at=5)
        self.assertEqual(status, 1)
        self.assertNotIn("Old", output)
        self.assertIn("transport failed", errors)
        self.assertEqual(data, OLD)
        self.assertEqual(len(calls), 5)

    def test_fetch_failure_does_not_tap_old_target(self):
        status, output, errors, data, calls = self.invoke(["tap", "Old"], fail_at=5)
        self.assertEqual(status, 1)
        self.assertIn("transport failed", errors)
        self.assertEqual(data, OLD)
        self.assertEqual(len(calls), 5)

    def test_rsh_failures_stop_before_fetch_or_tap(self):
        for failed_step in (1, 2, 3, 4):
            with self.subTest(failed_step=failed_step):
                status, _, errors, data, calls = self.invoke(["tap", "Target"], fail_at=failed_step)
                self.assertEqual(status, 1)
                self.assertIn("transport failed", errors)
                self.assertEqual(data, OLD)
                self.assertEqual(len(calls), failed_step)

    def test_failed_tap_returns_failure(self):
        status, _, errors, data, calls = self.invoke(["tap", "Target"], fail_at=6)
        self.assertEqual(status, 1)
        self.assertIn("transport failed", errors)
        self.assertEqual(data, CURRENT)
        self.assertEqual(len(calls), 6)

    def test_accessibility_notify_failure_returns_failure(self):
        status, output, errors, _, calls = self.invoke(["accessibility"], fail_at=1)
        self.assertEqual(status, 1)
        self.assertNotIn("asked for", output)
        self.assertIn("transport failed", errors)
        self.assertEqual(len(calls), 1)

    def test_wait_stops_after_failed_query(self):
        status, _, errors, _, calls = self.invoke(["wait", "Old", "30"], fail_at=5)
        self.assertEqual(status, 1)
        self.assertIn("transport failed", errors)
        self.assertEqual(len(calls), 5)

    def test_successful_dump_uses_new_download(self):
        status, output, errors, data, calls = self.invoke(["dump"])
        self.assertEqual(status, 0)
        self.assertIn("Target", output)
        self.assertNotIn("Old", output)
        self.assertEqual(errors, "")
        self.assertEqual(data, CURRENT)
        self.assertEqual(calls[:4], [
            ("rsh.py", ("ls", "/private/var/tmp")),
            ("rsh.py", ("rm", "/private/var/tmp/ax-Demo.txt")),
            ("rsh.py", ("notify", "com.annibale.ax")),
            ("rsh.py", ("ls", "/private/var/tmp")),
        ])

    def test_successful_tap_uses_current_coordinates(self):
        status, output, errors, data, calls = self.invoke(["tap", "Target", "--exact"])
        self.assertEqual(status, 0)
        self.assertIn("'Target'", output)
        self.assertEqual(errors, "")
        self.assertEqual(data, CURRENT)
        self.assertEqual(calls[-1], ("rsh.py", ("/annibale/bin/anntouch", "tap", "0.2000", "0.2000")))

    def test_missing_download_is_reported(self):
        status, _, errors, data, calls = self.invoke(["dump"], old=None, missing_download=True)
        self.assertEqual(status, 1)
        self.assertIn("ax-Demo.txt", errors)
        self.assertIsNone(data)
        self.assertEqual(len(calls), 5)


class PackageInjectSplitTests(unittest.TestCase):
    def eval_inject_config(self, env_overrides):
        tree = ast.parse(PACKAGE.read_text(), filename=str(PACKAGE))
        wanted = {"LOG_PROBES", "EXT_ENV", "DEFAULT_GUI_INJECT",
                  "AX_PROCESSES", "STATUSBAR_PROCESSES", "POSTER_METAL", "TOUCH_LAT",
                  "SB26_EXTRA", "INJECT", "AX_SOURCES", "STATUSBAR_SOURCES",
                  "MESCAL", "MESCAL_PROCESSES", "MESCAL_JOB_LINE"}
        selected = [node for node in tree.body
                    if isinstance(node, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id in wanted for t in node.targets)]
        ns = {"os": types.SimpleNamespace(environ={**env_overrides}),
              "enabled_probes": enabled_probes, "extension_environment": extension_environment}
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(PACKAGE), "exec"), ns)
        return ns

    def test_ax_and_statusbar_are_split_and_within_inject_limit(self):
        ns = self.eval_inject_config({})
        self.assertEqual(ns["AX_SOURCES"], ["userland/src/inject/ax.m"])
        self.assertEqual(ns["STATUSBAR_SOURCES"], ["userland/src/inject/statusbar26.m"])
        inject = ns["INJECT"]
        self.assertLess(len(inject.rstrip("\n ").encode()), 4095)
        self.assertIn("/annibale/lib/libannibale-ax.dylib SpringBoard ", inject)
        self.assertIn("/annibale/lib/libannibale-statusbar.dylib SpringBoard ", inject)

    def test_mescal_injects_only_weather_processes_by_default_and_can_be_disabled(self):
        cfg = self.eval_inject_config({})
        inject = cfg["INJECT"]
        line = next(l for l in inject.splitlines() if l.startswith("/annibale/lib/libannibale-mescal.dylib "))
        self.assertEqual(line.split()[1:],
                         ["Weather", "WeatherWidget", "com.apple.weatherkit.authservice"])
        self.assertEqual(cfg["MESCAL_JOB_LINE"],
                         "/private/preboot/bin/sapd -home /private/var/annibale-sapd/sapd-home &\n")
        self.assertLess(len(inject.rstrip("\n ").encode()), 4095)
        self.assertNotIn("libannibale-mescal", self.eval_inject_config({"MESCAL": "0"})["INJECT"])
        self.assertNotIn("libannibale-mescal", self.eval_inject_config({"MESCAL": ""})["INJECT"])

    def test_airplay_uses_in_process_video_encoder(self):
        inject = self.eval_inject_config({})["INJECT"]
        self.assertEqual([line.split()[0] for line in inject.splitlines() if "airplayd" in line.split()[1:]],
                         ["/annibale/lib/libannibale-vt.dylib"])

    def test_camera_recording_injects_vt_encoder(self):
        import package_video

        inject = self.eval_inject_config({})["INJECT"]
        self.assertEqual([line.split()[0] for line in inject.splitlines() if "cameracaptured" in line.split()[1:]],
                         ["/annibale/lib/libannibale-media.dylib", "/annibale/lib/libannibale-vt.dylib"])
        self.assertEqual([line.split()[0] for line in inject.splitlines() if "Camera" in line.split()[1:]],
                         ["/annibale/lib/libannibale-vt.dylib"])
        self.assertEqual(package_video.H264H7_PATH, "/lib/VideoEncoders/H264H7.videoencoder")
        self.assertIn("userland/src/inject/h264h7_plugin.c", package_video.H264H7_SOURCES)
        self.assertIn("userland/src/inject/annibale_avc_vui.h", package_video.CODEC_INPUTS)
        self.assertIn("userland/src/inject/avfcapture_caps.inc", package_video.CODEC_INPUTS)

    def test_gpu_app_library_is_limited_to_diagnostic_runs(self):
        def app_targets(env):
            return next(line.split()[1:] for line in self.eval_inject_config(env)["INJECT"].splitlines()
                        if line.startswith("/annibale/lib/libannibale-app.dylib "))
        self.assertNotIn("com.apple.WebKit.GPU", app_targets({}))
        self.assertIn("com.apple.WebKit.GPU", app_targets({"EXT_ENV": "com.apple.WebKit.GPU:G31=1"}))

    def test_release_strips_ax_while_preserving_statusbar(self):
        ns = self.eval_inject_config({"AX": ""})
        self.assertEqual(ns["AX_PROCESSES"], [])
        self.assertTrue(ns["STATUSBAR_PROCESSES"])
        self.assertNotIn("libannibale-ax.dylib", ns["INJECT"])
        self.assertIn("/annibale/lib/libannibale-statusbar.dylib SpringBoard ", ns["INJECT"])

    def test_statusbar_can_be_disabled_without_affecting_ax(self):
        ns = self.eval_inject_config({"STATUSBAR": ""})
        self.assertEqual(ns["STATUSBAR_PROCESSES"], [])
        self.assertIn("/annibale/lib/libannibale-ax.dylib SpringBoard ", ns["INJECT"])
        self.assertNotIn("libannibale-statusbar.dylib", ns["INJECT"])

    def test_sb26_extra_appends_only_when_set(self):
        base = self.eval_inject_config({})
        self.assertEqual(base["SB26_EXTRA"], [])
        self.assertIn(
            "/annibale/lib/libannibale-sb26.dylib SpringBoard PosterBoard MercuryPosterExtension "
            "WidgetRenderer_Default SharingUIService Preferences lsd wifid\n",
            base["INJECT"],
        )
        extra = self.eval_inject_config({"SB26_EXTRA": "Weather"})
        self.assertEqual(extra["SB26_EXTRA"], ["Weather"])
        self.assertIn(
            "/annibale/lib/libannibale-sb26.dylib SpringBoard PosterBoard MercuryPosterExtension "
            "WidgetRenderer_Default SharingUIService Preferences lsd wifid Weather\n",
            extra["INJECT"],
        )
        self.assertLess(len(extra["INJECT"].rstrip("\n ").encode()), 4095)


if __name__ == "__main__":
    unittest.main()
