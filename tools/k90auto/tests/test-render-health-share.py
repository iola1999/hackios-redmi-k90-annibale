#!/usr/bin/env python3
"""Check that the acceptance export contains only fixed labels and statistics."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

TOOL = Path(__file__).resolve().parents[1] / "render-health.py"


class ShareStatsTest(unittest.TestCase):
    def test_export_and_local_report(self):
        text = (
            "2026-01-01 12:34:56.000+0000 SpringBoard[712:1] startup\n"
            "2026-01-01 12:34:57.000+0000 SpringBoard[713:1] startup\n"
            "annibalemetal[fakeproc 42]: the draw failed: fake-reason-a\n"
            "annibalemetal[otherproc 43]: the draw failed: fake-reason-b\n"
            "annibalemetal[fakeproc 42]: unexpected invalid fake-unclassified\n"
            "tl: Q 33 fake-submission\n"
            "adreno8: submissions closed fake-stop-detail\n"
            "annibalemetal[fakeproc 42]: g31-trace #3 us=101 fake-trace\n"
            "annibalemetal[fakeproc 42]: g32-probe fake-probe\n"
        )
        markers = ("fakeproc", "otherproc", "fake-reason-a", "fake-reason-b", "fake-unclassified",
                   "fake-submission", "fake-stop-detail", "fake-trace", "fake-probe",
                   "fake-command-trace", "fake-path", "SpringBoard", "12:34:56", "712", "713")
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            current, baseline = root / "fake-path-current", root / "fake-path-baseline"
            for directory, logs in ((current, text), (baseline, "the draw failed: fake-reason-a\n")):
                (directory / "run").mkdir(parents=True)
                (directory / "run/s000.log").write_text(logs)
                (directory / "run/cmd-001.log").write_text("g31-trace fake-command-trace\n")
            args = [sys.executable, str(TOOL), str(current), "--baseline", str(baseline)]
            output = subprocess.run(args + ["--share-stats"], text=True, capture_output=True, check=True)
            self.assertEqual(output.stderr, "")
            for marker in markers:
                self.assertNotIn(marker, output.stdout)
            result = json.loads(output.stdout)
            self.assertEqual(set(result), {"round", "baseline"})
            round_stats = result["round"]
            self.assertEqual(set(round_stats), {"merge_gaps", "gpu_stopped", "restarted_watched_processes",
                                               "classified", "unclassified"})
            self.assertEqual(round_stats["classified"]["draw-failed"], 2)
            self.assertEqual(round_stats["classified"]["gpu"], 1)
            self.assertEqual(sum(round_stats["classified"].values()), 3)
            self.assertEqual(round_stats["unclassified"], 1)
            self.assertEqual(round_stats["restarted_watched_processes"], 1)
            self.assertEqual(round_stats["merge_gaps"], 0)
            self.assertIs(round_stats["gpu_stopped"], True)
            self.assertEqual(result["baseline"]["classified"]["draw-failed"], 1)
            self.assertIs(result["baseline"]["gpu_stopped"], False)
            for directory in (current, baseline):
                self.assertEqual({p.name for p in directory.iterdir()}, {"run"})
                self.assertEqual({p.name for p in (directory / "run").iterdir()}, {"s000.log", "cmd-001.log"})
            no_examples = subprocess.check_output(args + ["--examples", "0"], text=True)
            self.assertIn("fake-reason-a", no_examples)  # A classification key still carries input text.
            self.assertIn("fake-submission", no_examples)  # The hang section is separate from examples.
            local = subprocess.check_output(args, text=True)
            for marker in ("fake-reason-a", "fake-submission", "fake-unclassified", "SpringBoard"):
                self.assertIn(marker, local)
            self.assertIn("fake-command-trace", (current / "g31-trace.txt").read_text())
            self.assertIn("fake-probe", (current / "g32-probe.txt").read_text())

    def test_missing_round_fails_without_printing_path(self):
        with TemporaryDirectory() as tmp:
            result = subprocess.run([sys.executable, str(TOOL), str(Path(tmp) / "fake-missing-path"),
                                     "--share-stats"], text=True, capture_output=True)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout, "")
        self.assertEqual(result.stderr, "render-health: could not read input round\n")


if __name__ == "__main__":
    unittest.main()
