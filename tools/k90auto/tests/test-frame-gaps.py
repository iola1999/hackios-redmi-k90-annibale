#!/usr/bin/env python3
"""Offline unit tests for tools/k90auto/frame-gaps.py."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("frame_gaps", TOOLS / "frame-gaps.py")
frame_gaps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(frame_gaps)


def make_k90_timeline():
    # Timestamps in microseconds:
    # 1000000 -> 1008333 (8.33 ms, 1x)
    # 1008333 -> 1016667 (8.33 ms, 1x)
    # 1016667 -> 1075000 (58.33 ms, 7x -> >= 50 ms)
    # 1075000 -> 1083333 (8.33 ms, 1x)
    # 1083333 -> 1200000 (116.67 ms, 14x -> >= 50 ms & >= 100 ms)
    # 1200000 -> 1208333 (8.33 ms, 1x)
    swaps = [
        (10, 998000, 1000000, 100),
        (11, 1006333, 1008333, 101),
        (12, 1014667, 1016667, 102),
        (13, 1070000, 1075000, 109),
        (14, 1081333, 1083333, 110),
        (15, 1190000, 1200000, 124),
        (16, 1206333, 1208333, 125),
    ]
    lines = []
    for swap, ready_us, latch_us, frame in swaps:
        lines.append(f"tl: v {swap} ready {ready_us} shown {ready_us + 500} done {ready_us + 1000}")
        lines.append(f"tl: l {swap} at {latch_us} frame {frame} source ctl_flush")
    # Add an inverted ready (> latch) on a later swap to verify safe None handling
    lines.append("tl: v 17 ready 1220000 shown 1220500 done 1221000")
    lines.append("tl: l 17 at 1216667 frame 126 source ctl_flush")
    return "\n".join(lines) + "\n"


def make_latency_capture():
    period = 8_333_333  # 120 Hz in ns
    # Two overlapping windows; includes one unsignalled MAX_INT64 row and one 60 ms gap
    t0 = 1_000_000_000
    rows1 = [
        (t0 - 3_000_000, t0, t0 - 1_500_000),
        (t0 + 5_000_000, t0 + 8_333_333, t0 + 6_333_333),
        (t0 + 65_000_000, t0 + 68_333_333, t0 + 65_333_333),  # 60 ms gap
        (t0 + 70_000_000, (1 << 63) - 1, (1 << 63) - 1),      # unsignalled fence -> ignored
    ]
    rows2 = [
        (t0 + 65_000_000, t0 + 68_333_333, t0 + 65_333_333),  # overlap with window 1
        (t0 + 185_000_000, t0 + 188_333_333, t0 + 184_333_333),  # 120 ms gap
    ]
    lines = [str(period)] + [f"{a} {b} {c}" for a, b, c in rows1]
    lines += [str(period)] + [f"{a} {b} {c}" for a, b, c in rows2]
    return "\n".join(lines) + "\n"


class FrameGapsTests(unittest.TestCase):
    def test_k90_round_dir_gaps_ready_wait_and_pause_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "round-a" / "run"
            run_dir.mkdir(parents=True)
            (run_dir / "s000.log").write_text(make_k90_timeline(), encoding="utf-8")

            period_ns, records = frame_gaps.load_input(str(Path(tmp) / "round-a"), hz=120.0)
            stats = frame_gaps.analyze_records(period_ns, records, min_ms=50.0, top_n=5)
            self.assertEqual(stats["frames"], 8)
            self.assertEqual(stats["intervals"], 7)
            self.assertEqual(stats["over_50ms"], 2)
            self.assertEqual(stats["over_100ms"], 1)
            self.assertAlmostEqual(stats["max_ms"], 116.67, places=2)
            self.assertAlmostEqual(stats["median_ms"], 8.33, places=2)
            self.assertEqual(stats["ready_to_present"]["matched"], 7)  # swap 17 inverted -> excluded
            self.assertEqual(stats["worst_gaps"][0]["swap"], 15)
            self.assertAlmostEqual(stats["worst_gaps"][0]["ready_to_present_ms"], 10.0, places=2)

            # With --pause-ms 100, the 116.67 ms idle pause is excluded leaving only the 58.33 ms hitch
            active = frame_gaps.analyze_records(period_ns, records, min_ms=50.0, pause_ms=100.0)
            self.assertEqual(active["excluded_pauses"], 1)
            self.assertEqual(active["over_50ms"], 1)
            self.assertEqual(active["over_100ms"], 0)

    def test_latency_capture_format_and_validation(self):
        period_ns, records = frame_gaps.parse_latency_capture(make_latency_capture().splitlines())
        self.assertEqual(period_ns, 8_333_333)
        stats = frame_gaps.analyze_records(period_ns, records, min_ms=50.0)
        self.assertEqual(stats["frames"], 4)
        self.assertEqual(stats["over_50ms"], 2)
        self.assertEqual(stats["over_100ms"], 1)
        self.assertEqual(stats["ready_to_present"]["matched"], 4)

        # Disjoint windows must raise ValueError
        disjoint = "8333333\n1 100 90\n8333333\n2 200 190\n"
        with self.assertRaises(ValueError):
            frame_gaps.parse_latency_capture(disjoint.splitlines())

        # Period change mid-capture must raise ValueError
        changed = "8333333\n1 100 90\n16666666\n1 100 90\n"
        with self.assertRaises(ValueError):
            frame_gaps.parse_latency_capture(changed.splitlines())

    def test_cli_json_and_markdown_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "capture.log"
            log.write_text(make_k90_timeline(), encoding="utf-8")

            proc_json = subprocess.run(
                [sys.executable, str(TOOLS / "frame-gaps.py"), str(log), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc_json.stdout)
            self.assertEqual(payload["over_50ms"], 2)
            self.assertEqual(payload["over_100ms"], 1)

            proc_md = subprocess.run(
                [sys.executable, str(TOOLS / "frame-gaps.py"), str(log), "--markdown"],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("| frames | fps | median | p95 | p99 | max | >=50ms | >=100ms |", proc_md.stdout)


if __name__ == "__main__":
    unittest.main()
