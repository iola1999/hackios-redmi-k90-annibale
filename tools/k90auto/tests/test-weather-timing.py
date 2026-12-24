#!/usr/bin/env python3
"""Host checks for the offline S12 weather timing parser."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "tools/k90auto/weather-timing.py"


def run_tool(*args):
    return subprocess.run(
        [sys.executable, "-B", str(TOOL), *map(str, args)],
        capture_output=True,
        text=True,
        check=False,
    )


class WeatherTimingTests(unittest.TestCase):
    def test_main_program_race_and_frames(self):
        with tempfile.TemporaryDirectory(prefix="weather-timing-") as temporary:
            root = Path(temporary)
            log = root / "run.log"
            frames = root / "frames.jsonl"
            manifest = root / "manifest.json"
            log.write_text(
                "tl: p 3 0 0 0 at 2000000\n"
                "say 1 Weather: oslog default: Starting request: SECRET-ID for resource: PRIVATE\n"
                "say 1 Weather: oslog default: Attempting request with identifier: SECRET-ID for resource: PRIVATE\n"
                "tl: f 1 2 fence 1 at 2500000\n"
                "say 1 Weather: oslog error: AMSFairPlayGetHardwareInfo: Failed to fetch hardware info. Error = -42184\n"
                "say 1 Weather: oslog error: AMSMescal: Failed\n"
                "say 1 Weather: oslog default: Ignoring error found during request racing while waiting on the other attempt: request SECRET-ID error: SECRET\n"
                "say 1 Weather: oslog default: Retrying: false request SECRET-ID due to error: SECRET\n"
                "say 1 Weather: oslog default: Request failed: SECRET-ID\n"
                "tl: f 1 2 fence 2 at 3500000\n"
                "say 1 Weather: oslog default: Fetched weather for location from CloudKit; modified PRIVATE\n",
                encoding="utf-8",
            )
            frames.write_text(json.dumps({"n": 2, "kernel_s": 3.2}) + "\n", encoding="utf-8")
            manifest.write_text(json.dumps({"ramdisk": {"sha256": "a" * 64}, "pack": {"root_sha256": "b" * 64}}), encoding="utf-8")
            result = run_tool("--log", log, "--manifest", manifest, "--action", "preview", "--lines", "1-10", "--frames", frames, "--first-valid-frame", "2")
            self.assertEqual(result.returncode, 0, result.stderr)
            output = json.loads(result.stdout)
            self.assertEqual(output["counts"]["request_start"], 1)
            self.assertEqual(output["counts"]["race_wait"], 1)
            self.assertEqual(output["counts"]["retry_false"], 1)
            self.assertEqual(output["counts"]["fairplay_failure"], 1)
            self.assertEqual(output["counts"]["cloudkit_fetch"], 0)
            self.assertEqual(output["first_frame_ms"], 1200.0)
            self.assertEqual(output["manifest"]["jobs_effective"], 0)
            self.assertNotIn("SECRET", result.stdout)
            self.assertNotIn("PRIVATE", result.stdout)

    def test_widget_cache_window_and_private_values(self):
        with tempfile.TemporaryDirectory(prefix="weather-timing-") as temporary:
            root = Path(temporary)
            log = root / "run.log"
            log.write_text(
                "say 2 WeatherWidget: oslog default: About to fetch cached weather data; location=PRIVATE\n"
                "say 2 WeatherWidget: oslog default: About to fetch cached weather data; location=PRIVATE\n"
                "say 2 WeatherWidget: oslog error: Weather data NOT found in cache and not successfully interpolated ... falling back to server; location=PRIVATE\n"
                "say 2 WeatherWidget: oslog error: About to build an error timeline for PRIVATE. error=WeatherWidget.ForecastEntry.Error.noWeatherData\n"
                "say 2 WeatherWidget: oslog default: Returning error timeline for PRIVATE\n",
                encoding="utf-8",
            )
            result = run_tool("--log", log, "--action", "timeline")
            self.assertEqual(result.returncode, 0, result.stderr)
            output = json.loads(result.stdout)
            self.assertEqual(output["process"], "WeatherWidget")
            self.assertEqual(output["counts"]["cache_fetch"], 2)
            self.assertEqual(output["counts"]["cache_miss"], 1)
            self.assertEqual(output["counts"]["no_weather_data"], 1)
            self.assertNotIn("PRIVATE", result.stdout)

    def test_invalid_arguments(self):
        with tempfile.TemporaryDirectory(prefix="weather-timing-") as temporary:
            log = Path(temporary) / "run.log"
            log.write_text("", encoding="utf-8")
            result = run_tool("--log", log, "--action", "preview", "--lines", "9-2")
            self.assertEqual(result.returncode, 2)
            result = run_tool("--log", log, "--action", "preview", "--frames", Path(temporary) / "missing")
            self.assertEqual(result.returncode, 2)

    def test_lines_window_constrains_touch_up_in_multi_action_log(self):
        with tempfile.TemporaryDirectory(prefix="weather-timing-") as temporary:
            root = Path(temporary)
            log = root / "run.log"
            frames = root / "frames.jsonl"
            log.write_text(
                "tl: p 3 0 0 0 at 2000000\n"
                "say 1 Weather: oslog default: Starting request: R1 for resource: PRIVATE\n"
                "say 1 Weather: oslog default: User witnessed 1.2s of loading\n"
                "tl: p 3 0 0 0 at 5000000\n"
                "say 1 Weather: oslog default: Starting request: R2 for resource: PRIVATE\n"
                "say 1 Weather: oslog default: User witnessed 1.5s of loading\n",
                encoding="utf-8",
            )
            frames.write_text(
                json.dumps({"n": 2, "kernel_s": 3.2}) + "\n"
                + json.dumps({"n": 5, "kernel_s": 6.5}) + "\n",
                encoding="utf-8",
            )
            first = run_tool("--log", log, "--action", "preview", "--lines", "1-3",
                             "--frames", frames, "--first-valid-frame", "2")
            self.assertEqual(first.returncode, 0, first.stderr)
            out1 = json.loads(first.stdout)
            self.assertTrue(out1["complete"])
            self.assertEqual(out1["first_frame_ms"], 1200.0)
            self.assertEqual(out1["reported_load_ms"], 1200.0)
            self.assertEqual(out1["counts"]["request_start"], 1)
            self.assertNotIn("multiple touch-up events in the selected lines", out1["warnings"])

            second = run_tool("--log", log, "--action", "reopen", "--lines", "4-6",
                              "--frames", frames, "--first-valid-frame", "5")
            self.assertEqual(second.returncode, 0, second.stderr)
            out2 = json.loads(second.stdout)
            self.assertTrue(out2["complete"])
            self.assertEqual(out2["first_frame_ms"], 1500.0)
            self.assertEqual(out2["reported_load_ms"], 1500.0)

    def test_negative_frame_duration_is_rejected_not_clamped_to_zero(self):
        with tempfile.TemporaryDirectory(prefix="weather-timing-") as temporary:
            root = Path(temporary)
            log = root / "run.log"
            frames = root / "frames.jsonl"
            log.write_text(
                "tl: p 3 0 0 0 at 3000000\n"
                "say 1 Weather: oslog default: Starting request: R1 for resource: PRIVATE\n",
                encoding="utf-8",
            )
            frames.write_text(json.dumps({"n": 2, "kernel_s": 2.5}) + "\n", encoding="utf-8")
            result = run_tool("--log", log, "--action", "preview", "--lines", "1-2",
                              "--frames", frames, "--first-valid-frame", "2")
            self.assertEqual(result.returncode, 0, result.stderr)
            output = json.loads(result.stdout)
            self.assertFalse(output["complete"])
            self.assertIsNone(output["first_frame_ms"])
            self.assertIn("first valid frame precedes touch-up", output["missing"])

    def test_cross_process_events_do_not_mix_complete_load_or_retry(self):
        with tempfile.TemporaryDirectory(prefix="weather-timing-") as temporary:
            root = Path(temporary)
            log = root / "run.log"
            log.write_text(
                "say 2 WeatherWidget: oslog default: About to fetch cached weather data; location=PRIVATE\n"
                "say 2 WeatherWidget: oslog default: Retrying: true request W1 due to error: X\n"
                "say 2 WeatherWidget: oslog default: User witnessed 9.5s of loading\n"
                "say 3 weatherd: oslog default: Retrying: false request D1 due to error: X\n"
                "say 3 weatherd: oslog default: User witnessed 4.0s of loading\n",
                encoding="utf-8",
            )
            missing_target = run_tool("--log", log, "--action", "preview", "--lines", "1-5")
            self.assertEqual(missing_target.returncode, 0, missing_target.stderr)
            out_missing = json.loads(missing_target.stdout)
            self.assertFalse(out_missing["complete"])
            self.assertEqual(sum(out_missing["counts"].values()), 0)
            self.assertIsNone(out_missing["reported_load_ms"])
            self.assertEqual(out_missing["warnings"], [])

            log.write_text(
                log.read_text(encoding="utf-8")
                + "say 1 Weather: oslog default: Starting request: R1 for resource: PRIVATE\n"
                + "say 1 Weather: oslog default: Retrying: false request R1 due to error: X\n"
                + "say 1 Weather: oslog default: User witnessed 1.25s of loading\n",
                encoding="utf-8",
            )
            with_target = run_tool("--log", log, "--action", "preview", "--lines", "1-8")
            self.assertEqual(with_target.returncode, 0, with_target.stderr)
            out_target = json.loads(with_target.stdout)
            self.assertTrue(out_target["complete"])
            self.assertEqual(out_target["reported_load_ms"], 1250.0)
            self.assertEqual(out_target["counts"]["retry_false"], 1)
            self.assertEqual(out_target["counts"]["retry_true"], 0)
            self.assertNotIn("both retry decisions were observed", out_target["warnings"])


if __name__ == "__main__":
    unittest.main()
