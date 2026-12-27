#!/usr/bin/env python3
"""Replay off-screen compositor captures and controlled scrolling against fb_flash_check."""
import json
from pathlib import Path
import runpy
import struct
import subprocess
import sys
import tempfile
import unittest

import numpy as np


ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "tools/k90auto/fb_flash_check.py"
COMPOSITOR = ROOT / "hackios-xnu-kernel/tools/tests/test-framebuffer-yuv-composite.py"
sys.path.insert(0, str(TOOL.parent))
import fb_flash_check as check


def recording(path, pictures, oldest=0):
    h, w, _ = pictures[0].shape
    with path.open("wb") as stream:
        stream.write(struct.pack("<8sIIIIQ", b"RWREC003", w, h, len(pictures), oldest, 1_000_000_000))
        for idx in range(len(pictures)):
            i = (idx - oldest) % len(pictures)
            stream.write(struct.pack("<Q", i * 16_667_000))
            stream.write(pictures[i].tobytes())


def sample(report, i):
    return next(row for row in report["samples"] if row["frame"] == i)


class FlashCheck(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="flash-check-")
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.rec = self.folder / "recording.bin"
        self.log = self.folder / "loader.log"

    def test_production_compositor(self):
        driver = runpy.run_path(str(COMPOSITOR))
        driver["build_and_run"](str(self.folder), "compositor").check_returncode()

        def replay(name):
            return check.analyze(self.folder / (name + ".bin"), self.folder / (name + ".log"))

        normal, white, three = (replay(name) for name in ("normal", "white", "three"))
        self.assertEqual([x["match"] for x in (normal, white, three)],
                         [{"matched": 8}, {"matched": 8}, {"matched": 10}])
        self.assertEqual(normal["slot0"], white["slot0"])
        self.assertEqual(normal["samples"], [])
        self.assertEqual(white["high_coverage"]["video"]["white"], 3)
        self.assertEqual(white["joint"]["white"], [3, 6])  # Frame 0 has no earlier neighbor.
        self.assertEqual([sample(white, i)["swap"] for i in (3, 6)], [507, 513])
        self.assertEqual(white["candidate_slot0"], {"omitted": 2})
        self.assertEqual([e["recovered"] for e in white["runs"]["ui"]["white"]], [1, 0])
        self.assertEqual(white["latch"], {"unconfirmed": 8})
        self.assertEqual(three["joint"]["white"], [6, 8])
        self.assertEqual(three["joint"]["black"], [])
        self.assertEqual(three["runs"]["ui"]["black"][0]["first"], 7)
        self.assertEqual(sample(three, 7)["ui"]["zero"], 1)
        self.assertEqual([sample(three, i)["swap"] for i in (6, 7, 8)], [613, 615, 617])
        self.assertEqual([sample(three, i)["resolved"] for i in (6, 7, 8)], [7, 4, 7])
        self.assertEqual(three["candidate_slot0"], {"submitted": 2, "omitted": 1})

    def test_scroll_bright_background_and_short_return(self):
        base = np.full((60, 40, 3), 100, dtype=np.uint8)
        base[20:] = 255
        base[24::8, :32] = 45
        pictures = []
        for i in range(10):
            pic = base.copy()
            pic[20:] = np.roll(pic[20:], i * 3, axis=0)
            pictures.append(pic)
        recording(self.rec, pictures)
        stable = check.analyze(self.rec, split=1/3)
        self.assertEqual(stable["samples"], [])
        self.assertEqual(stable["high_coverage"]["ui"]["white"], 10)
        for i in (1, 2):
            pictures[i][:20] = 245
        for i in (4, 5, 6):
            pictures[i][:] = 0
        recording(self.rec, pictures, oldest=8)
        report = check.analyze(self.rec, split=1/3)
        self.assertEqual(report["joint"], {"white": [], "black": [4, 5, 6]})
        event, = report["runs"]["video"]["white"]
        self.assertEqual((event["first"], event["last"], event["return_mad"]), (1, 2, 0))
        self.assertEqual(sample(report, 2)["rec_idx"], 0)
        self.assertEqual(report["match"], {"missing": 10})
        self.assertEqual(check.analyze(self.rec, split=1/3, max_frames=2)["joint"]["black"], [])

    def test_slot_updates_independent_of_high_coverage(self):
        # Brightness falls on omission. Later retained frames have the same
        # mean, but one has changed pixels. Clearing must end the comparison.
        slots = [(7, 4, 9), (2, 0, 0), (2, 0, 0), (7, 4, 8),
                 (2, 0, 8), (2, 0, 8), (3, 1, 0), (2, 0, 0)]
        frames, rows, log = [], [], []
        for i, (bits, clear, sid) in enumerate(slots):
            idx = (6 + i) % len(slots)
            pic = np.full((12, 12, 3), 200 + i, dtype=np.uint8)
            pic[:6] = 100 if sid else 34
            if i == 5:
                pic[:6, :6], pic[:6, 6:] = 80, 120
            diff = np.abs(pic.astype(int) - frames[-1]) if frames else np.zeros_like(pic)
            frames.append(pic)
            rows.append([idx, i * 16667000, pic[:6].mean(), pic[6:].mean(), diff[:6].mean(), diff[6:].mean()])
            mask = 3 if sid else 2
            log.append(f"tl: rec {idx} swap {50+i} us {1000000+i*16667} buf 1 drew 1 set {bits:#x} clr {clear:#x} "
                       f"sids {sid},2,0,0 band 0..12 bseq 2->3 all 1 resolved={mask:#x} en={mask:#x} "
                       "empty_src=0x0 empty_dst=0x0")
        self.log.write_text("\n".join(log))
        recording(self.rec, frames, oldest=6)
        raw = check.analyze(self.rec, self.log)
        self.assertFalse(raw["samples"])
        self.assertEqual(raw["slot0"], {"submitted": 2, "omitted": 3, "retained": 2, "cleared": 1})
        self.assertEqual(raw["slot0_levels"]["omitted"]["video"], {"n": 3, "min": 34, "median": 34, "max": 34})
        self.assertEqual(raw["slot0_transitions"]["submitted_to_omitted"]["video_mad"]["median"], 66)
        follows = raw["slot0_after_submit"]
        self.assertEqual(follows["omitted"]["video_mean_delta"]["n"], 2)
        self.assertEqual(follows["retained"]["video_mean_delta"]["max"], 0)
        self.assertEqual(follows["retained"]["video_mad"], {"n": 2, "min": 0, "median": 10, "max": 20})
        metrics, report = self.folder / "metrics.json", self.folder / "report.json"
        metrics.write_text(json.dumps(rows))
        report.write_text(json.dumps(raw))
        replay = check.analyze_metrics(metrics, report, self.log)
        for key in ("slot0", "match", "slot0_levels", "slot0_transitions"):
            self.assertEqual(replay[key], raw[key])
        for state, fields in replay["slot0_after_submit"].items():
            self.assertEqual(set(fields), {"video_mean_delta", "ui_mean_delta"})
            for key in fields:
                self.assertEqual(fields[key], follows[state][key])

    def test_old_trace_wrap_ambiguity_and_numeric_output(self):
        base = np.full((12, 12, 3), 135, dtype=np.uint8)
        recording(self.rec, [base, base * 0 + 7, base, base], oldest=3)
        lines = ["tl: s 81 30 300 private-test-name at 1010000", "the draw failed: private-test-data"]
        for i in range(4):
            swap, us = 80 + i, 1_000_000 + i * 16667
            lines += [f"tl: rec {(i+3)%4} swap {swap} us {us+1} buf 1 drew 1 set 0x1 clr 0x0 "
                      "sids 3,0,0,0 band 0..12 bseq 2->3 all 1",
                      f"tl: l {swap} at {us+300} frame {68+i} source ctl_flush"]
        self.log.write_text("\n".join(lines))
        files = set(self.folder.iterdir())
        output = subprocess.run([sys.executable, TOOL, "--recording", self.rec, "--log", self.log],
                                capture_output=True, text=True, check=True)
        self.assertEqual(files, set(self.folder.iterdir()))
        self.assertEqual(output.stderr, "")
        self.assertNotIn("private-test", output.stdout)
        report = json.loads(output.stdout)

        def numeric(value):
            if isinstance(value, dict):
                return all(numeric(v) for v in value.values())
            if isinstance(value, list):
                return all(numeric(v) for v in value)
            return type(value) in (int, float)

        self.assertTrue(numeric(report))
        frame = sample(report, 1)
        self.assertEqual(report["ctl"]["observation_gap_us"], {"n": 3, "min": 16667, "median": 16667, "max": 16667})
        self.assertEqual(report["slot0_after_submit"], {})
        self.assertEqual((frame["swap"], frame["ctl_frame"], frame["refreshes_to_next"]), (81, 69, 1))
        self.assertEqual(frame["submit_us"], 1010000)
        self.assertEqual((frame["ui"]["black"], frame["ui"]["zero"]), (1, 0))
        self.assertNotIn("resolved", frame)
        self.log.write_text("\n".join(lines + [lines[4]]))
        report = check.analyze(self.rec, self.log)
        self.assertEqual(report["match"]["ambiguous"], 1)
        self.assertNotIn("swap", sample(report, 1))
        self.assertNotIn("ctl_frame", sample(report, 1))


if __name__ == "__main__":
    unittest.main()
