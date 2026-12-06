#!/usr/bin/env python3
"""Check that camera intervals use consecutive sensor and display identifiers."""

import importlib.util
from pathlib import Path
import tempfile
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "camera-preview-timing.py"
spec = importlib.util.spec_from_file_location("camera_preview_timing", SOURCE)
timing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(timing)


class CameraPreviewTimingTest(unittest.TestCase):
    def test_missing_frame_and_swap_are_not_joined(self):
        lines = [
            "annibale: camera: 0.100 stream: a photograph asked",
            "preview_us seq=1 fll=6250 sensor=90000 received=90100 begin=90200 end=90300",
            "preview_us seq=2 fll=6250 sensor=110000 received=110100 begin=110200 end=110300",
            "preview_us seq=5 fll=6250 sensor=200000 received=200100 begin=200200 end=200300",
            "preview_us seq=6 fll=6250 sensor=230000 received=230200 begin=231200 end=231300",
            "preview_us seq=7 fll=6250 sensor=260000 received=260200 begin=0 end=0",
            "tl: l 1 at 108000 frame 55 source ctl_flush",
            "tl: l 4 at 208000 frame 67 source ctl_flush",
            "tl: l 5 at 240000 frame 71 source ctl_flush",
            "tl: v 4 ready 201000 shown 201100 done 202000",
            "tl: v 5 ready 237000 shown 237100 done 238000",
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "camera.log"
            path.write_text("\n".join(lines + lines))
            frames, requests, ready, latches = timing.read_logs([path])
        self.assertEqual(requests, [100000])
        result = timing.summarize(frames, ready, latches, requests[0], 150000)
        self.assertFalse(result["continuous_sensor_window"])
        self.assertEqual(result["longest_preview"]["sequences"], [5, 6])
        self.assertEqual(result["longest_preview"]["interval_us"]["end"], 31000)
        self.assertEqual(result["longest_latch"]["swaps"], [4, 5])
        self.assertEqual(result["longest_latch"]["ready_interval_us"], 36000)
        self.assertEqual(result["longest_latch"]["preview_completions_in_interval"], [6])

    def test_worker_clocks_join_by_sensor_time_and_sequence(self):
        def record(seq, stamp, cpu):
            stages = " ".join(f"{name}=12/{cpu}" for name in timing.WORKER_STAGES)
            return (f"worker_us seq={seq} sensor={stamp} {stages}\n"
                    f"preview_us seq={seq} fll=6250 sensor={stamp} received={stamp + 1} "
                    f"begin={stamp + 2} end={stamp + 3}\n")

        first, second = record(8, 1000, -1), record(9, 2000, 7)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "trace"
            path.write_text(second + first + second)
            frames, _, _, _ = timing.read_logs([path])
        result = timing.summarize(frames, {}, {}, 1000, 1000)
        focus = result["longest_preview"]["worker_stages"]["focus"]
        self.assertEqual(focus["earlier"], {"wall_us": 12, "cpu_us": None})
        self.assertEqual(focus["later"], {"wall_us": 12, "cpu_us": 7})
        self.assertEqual(focus["wall_delta_us"], 0)
        self.assertIsNone(focus["cpu_delta_us"])
        self.assertEqual(focus["earlier_window_us"], [1073, 1085])
        self.assertEqual(focus["later_window_us"], [2073, 2085])

    def test_capture_calls_require_complete_ordered_boundaries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events"
            path.write_text("event 1 read_end 0\nevent 2 ioctl_start 0\nevent 3 lost 1\n"
                            "event 4 ioctl_end 0\nevent 5 read_start 0\nevent 6 read_end 0\n"
                            "event 7 ioctl_start 0\nevent 8 ioctl_end 5\n"
                            "event 10 ioctl_start 0\nevent 12 ioctl_end 0\n"
                            "event 13 read_start 0\nevent 15 read_end 0\n"
                            "event 20 ioctl_start 0\nevent 25 ioctl_end 0\n"
                            "event 26 read_start 0\nevent 29 read_end 0\n")
            calls = timing.read_capture_calls(path)
        self.assertEqual(calls[0], [10, 20])
        self.assertIsNone(timing.capture_window({"sensor": 3, "received": 6}, calls))
        self.assertIsNone(timing.capture_window({"sensor": 13, "received": 16}, calls))
        self.assertIsNone(timing.capture_window({"sensor": 11, "received": 21}, calls))
        self.assertEqual(timing.capture_window({"sensor": 11, "received": 16}, calls)["read_end"], 15)

    def test_hardware_cadence_requires_matching_sequence_and_capture_call(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "events"
            path.write_text("event 10 ioctl_start 0\ncsid 12 1 640000 700000 60000\n"
                            "event 13 ioctl_end 0\nevent 14 read_start 0\nevent 15 read_end 0\n"
                            "event 20 ioctl_start 0\ncsid 22 2 1920000 1980000 1340000\n"
                            "event 23 ioctl_end 0\nevent 24 read_start 0\nevent 25 read_end 0\n")
            clocks = {}
            _, calls = timing.read_capture_calls(path, clocks)
        pair = {"earlier_us": {"sensor": 11}, "later_us": {"sensor": 21}, "sequences": [1, 2]}
        bounds = [call._asdict() for call in calls]
        result = timing.csid_interval(pair, bounds, clocks)
        self.assertEqual(result["eof_interval_us"], 66666.667)
        self.assertEqual(result["later_eof_period_us"], 33333.333)
        self.assertFalse(result["previous_eof_matches"])
        pair["later_us"]["sensor"] = 23
        self.assertIsNone(timing.csid_interval(pair, bounds, clocks))
        pair["later_us"]["sensor"] = 21
        pair["sequences"] = [1, 3]
        self.assertIsNone(timing.csid_interval(pair, bounds, clocks))

    def test_stage_times_belong_to_the_same_two_frames(self):
        frames = [timing.Frame(i, 6250, t, t + 1, t + 8, t + 10, t + 2, t + 3, t + 7)
                  for i, t in enumerate([10, 30, 50, 70])]
        result = timing.summarize(frames, {}, {}, 20, 40)
        self.assertTrue(result["continuous_sensor_window"])
        self.assertEqual(result["observed_latch_pairs"], 0)
        self.assertNotIn("longest_latch", result)
        self.assertEqual(result["longest_preview"]["interval_us"]["render_end"], 20)


if __name__ == "__main__":
    unittest.main()
