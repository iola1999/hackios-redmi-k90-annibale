#!/usr/bin/env python3
"""Synthetic single-context timelines for gpu-stalls.py."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location("gpu_stalls", Path(__file__).resolve().parents[1] / "gpu-stalls.py")
stalls = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stalls)


CLOCK = "tl: R clock ao 1400 mach 1300"
TOUCH = "tl: p 1 0 0 0 at 1000"
END = "tl: Q 7 server at 50000: 2 buffers, 1 big, 42 words"


class StallTest(unittest.TestCase):
    def scene(self, lines, last_down=0):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "pre.log").write_text(CLOCK + "\ntl: p 1 0 0 0 at 900\n")
            (path / "raw.log").write_text("\n".join([CLOCK, TOUCH, *lines, END]))
            return stalls.read_scene(path, last_down)

    def test_queued_behind_two_submissions(self):
        report = self.scene(
            [
                "tl: Q 1 server at 1500: 2 buffers, 1 big, 42 words",
                "tl: Q 2 server at 1700: 2 buffers, 1 big, 42 words",
                "tl: R 3 ctx 1 sub 2200 sop 20110 eop 21110",
                "tl: R 2 ctx 1 sub 2000 sop 19105 eop 20105",
                "tl: R 1 ctx 1 sub 1590 sop 1600 eop 19100",
                "tl: i 2 posted 2100 read 2111 sent 2211",
                "tl: cf 0 10 2400 at 3300 t1 w1 o1",
                "tl: l 4 at 1000 frame 4294967295 source ctl_flush",
                "tl: l 5 at 12000 frame 1 source ctl_flush",
                "tl: l 6 at 19000 frame 4 source ctl_flush",
                "tl: l 7 at 40000 frame 9 source ctl_flush",
                "tl: F 1 3 fence 3 5000 at 3010",
                "tl: F 1 4 fence 2 5000 at 3050",
                "tl: f 1 3 fence 18100 at 21100",
                "tl: f 1 3 fence 18100 at 21100",
            ]
        )
        self.assertEqual(report["waits"], 1)
        (wait,) = report["long_waits"]
        self.assertEqual(wait["slow_fences"], [1])
        self.assertEqual(wait["queue_us"] - wait["prior_us"], 10)
        self.assertEqual((wait["entry_us"], wait["execute_us"], wait["tail_us"]), (10, 1000, 90))
        self.assertEqual(sum(wait[k] for k in ("entry_us", "queue_us", "execute_us", "tail_us")), 18100)
        (gx,) = report["long_gpu"]
        self.assertEqual((gx["sop_us"], gx["eop_us"], gx["touch_age_us"]), (1500, 19000, 500))
        self.assertEqual((gx["read_max_us"], gx["sent_max_us"], gx["peers_us"]), (11, 111, [1000]))
        self.assertEqual(gx["cpu_changes"], [(1800, 0, 2400)])
        self.assertEqual(gx["max_latch_beats"], 3)

    def test_latch_gaps_and_missing_counters(self):
        rows = [
            (0, 1, 30),
            (10, 2, 31),
            (90010, 3, 42),
            (91000, 5, 43),
            (92000, 6, 0),
            (93000, 7, 51),
            (94000, 8, 52),
        ]
        self.assertEqual(list(stalls.latch_intervals(rows, 10, 93000)), [])
        self.assertEqual(list(stalls.latch_intervals(rows, 0, 94000)), [(0, 10, 1), (93000, 94000, 1)])

    def test_partial_gesture_and_lock_interval(self):
        lines = [
            "tl: F 1 2 fence 1 5000 at 2000",
            "tl: R 1 ctx 1 sub 1040 sop 1050 eop 4100",
            "tl: L 3 4 sel 0x42 7000 at 9000",
            "tl: f 1 2 fence 17000 at 19000",
            "tl: p 1 0 0 0 at 20000",
        ]
        (wait,) = self.scene(lines)["long_waits"]
        self.assertEqual((wait["tail_us"], wait["lock_overlap_us"]), (15000, [("0x42", 5000)]))
        self.assertEqual(self.scene(lines, last_down=1)["waits"], 0)

    def test_incomplete_or_failed_wait(self):
        report = self.scene(
            [
                "tl: R 1 ctx 1 sub 1320 sop 1580 eop 15900",
                "tl: F 1 2 fence 1 5000 at 2000",
                "tl: X 1 2 fence 1 retired 0 last 1 at 15999",
                "tl: f 1 2 fence 14000 at 16000",
                "tl: f 1 2 fence 13000 at 30000",
                "tl: F 1 2 fence 2 5000 at 31000",
                "tl: f 1 2 fence 13000 at 44000",
            ]
        )
        self.assertEqual(report["unmatched_long"], {"entry": 1, "failed": 1, "retire": 1})
        self.assertFalse(report["long_waits"])
        for history in ({}, {1: (10, 20, 120)}):
            self.assertIsNone(stalls.predecessors({**history, 2: (10, 100, 200)}, 2, 40)[0])

    def test_ambiguous_clock_or_context(self):
        for line in ("tl: R clock ao 2000 mach 1500", "tl: R 2 ctx 2 sub 50 sop 60 eop 100"):
            with self.assertRaises(ValueError):
                self.scene(["tl: R 1 ctx 1 sub 50 sop 60 eop 100", line])


if __name__ == "__main__":
    unittest.main()
