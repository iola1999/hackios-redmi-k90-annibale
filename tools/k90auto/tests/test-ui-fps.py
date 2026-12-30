#!/usr/bin/env python3
"""Offline unit tests for tools/k90auto/ui-fps.py."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))

_spec = importlib.util.spec_from_file_location("ui_fps", TOOLS / "ui-fps.py")
ui_fps = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ui_fps)


def make_log():
    """Synthesize a timeline log covering pre-t0 touches, moving phase, and post-release animation."""
    lines = [
        "System shell connected: <BKSystemShellClient: 0x1; SpringBoard.29; 0>",
        # Old touch before t0=500000: must be filtered out by filter_touch_log
        "tl: p 1 0 100 100 at 100000",
        "tl: p 2 0 120 100 at 120000",
        "tl: p 3 0 120 100 at 140000",
        # Period 0 ("pull"): 1000000..1030000 moving (2x1-beat, 1x3-beat P+G), then 2x1-beat post-release, then 12-beat idle gap
        "tl: p 1 0 500 100 at 1000000",
        "tl: p 2 0 510 100 at 1005000",
        "tl: p 2 0 520 100 at 1015000",
        "tl: p 2 0 530 100 at 1040000",
        "tl: p 3 0 530 100 at 1046000",
        # Swaps & latches (120 Hz -> 8333.33 us/beat; wrap 0xffffffff -> 0)
        "tl: s 10 29 1 backboardd at 1001000",
        "tl: v 10 ready 1002000 shown 1002000 done 1003000",
        "tl: l 10 at 1004000 frame 4294967295 source ctl_flush",
        "tl: s 11 29 1 backboardd at 1009000",
        "tl: v 11 ready 1010000 shown 1010000 done 1011000",
        "tl: l 11 at 1012333 frame 0 source ctl_flush",
        # 3-beat stall at swap 12 (25 ms): P > 8.33 ms, G > 8.33 ms, C = 2 ms
        "tl: Q 11 MercuryPosterExtension at 1013000: 1 buffers, 0 big, 4 words",
        "tl: Q 11 backboardd at 1020000: 1 buffers, 0 big, 4 words",
        "tl: s 12 29 1 backboardd at 1021000",
        "tl: v 12 ready 1034000 shown 1034000 done 1036000",
        "tl: l 12 at 1037333 frame 3 source ctl_flush",
        # 1 beat moving (1037333 -> 1045667)
        "tl: s 13 29 1 backboardd at 1043000",
        "tl: v 13 ready 1044000 shown 1044000 done 1045000",
        "tl: l 13 at 1045667 frame 4 source ctl_flush",
        # Post-release (after 1046000): 2 x 1-beat intervals, then 12-beat (100 ms >= 90 ms) idle gap
        "tl: s 14 29 1 backboardd at 1051000",
        "tl: v 14 ready 1052000 shown 1052000 done 1053000",
        "tl: l 14 at 1054000 frame 5 source ctl_flush",
        "tl: s 15 29 1 backboardd at 1059000",
        "tl: v 15 ready 1060000 shown 1060000 done 1061000",
        "tl: l 15 at 1062333 frame 6 source ctl_flush",
        # Idle gap >= 90 ms (12 beats = 100 ms) ends post-release animation; next frame must NOT be counted
        "tl: l 16 at 1162333 frame 18 source ctl_flush",
        "tl: l 17 at 1170667 frame 19 source ctl_flush",
    ]
    return "\n".join(lines) + "\n"


class UiFpsTests(unittest.TestCase):
    def test_touch_window_includes_initial_wait_and_excludes_inflight_swap(self):
        text = ui_fps.filter_touch_log(make_log(), 500000)
        # The first displayed swap started before touch down. The two threads can differ.
        for swap, begin in [(10, 999000), (11, 1008100), (12, 1019500), (13, 1040000)]:
            text += f"\ntl: b {swap} 29 2 backboardd at {begin}\n" * 2
        res = ui_fps.analyze_scene(text, ["pull"])
        window, = res["touch_windows"]
        self.assertEqual(res["touch_clock"], "ctl_flush")
        self.assertIsNone(res["ctl_flush_windows"])
        self.assertEqual(window["first_us"], 12333)
        self.assertEqual(window["second_us"], 37333)
        self.assertEqual(window["swaps"], 3)
        self.assertEqual(window["duration_us"], 46000)
        self.assertEqual(res["subgroups"]["pull"]["touch_window"]["fps"], 65.22)
        self.assertEqual(res["subgroups"]["all"]["moving"]["fps"], 72.0)

    def test_last_refresh_before_release_observed_after_release(self):
        text = ui_fps.filter_touch_log(make_log(), 500000).replace("l 13 at 1045667", "l 13 at 1046200")
        for swap, begin, taken in [(10, 999000, 1003500), (11, 1008100, 1011833),
                                   (12, 1019500, 1036833), (13, 1040000, 1045167)]:
            text += f"tl: b {swap} 29 2 backboardd at {begin}\n"
            text += f"tl: fi {swap} taken {taken} shown 0 requested 0 pulse 0 period 8333333 at {taken + 1100}\n"
        res = ui_fps.analyze_scene(text)
        self.assertEqual(res["touch_clock"], "frame_info")
        refresh, = res["touch_windows"]
        observed, = res["ctl_flush_windows"]
        self.assertEqual((refresh["swaps"], refresh["second_us"]), (3, 36833))
        self.assertEqual((observed["swaps"], observed["second_us"]), (2, 37333))

    def test_touch_window_flags_ambiguous_or_missing_swaps(self):
        text = ui_fps.filter_touch_log(make_log(), 500000)
        for swap, begin in [(10, 1000100), (11, 1008100), (12, 1019500), (13, 1040000)]:
            text += f"\ntl: b {swap} 29 2 backboardd at {begin}\n"
        for log in [text + "tl: s 11 29 1 backboardd at 1009500\n",
                    text.replace("tl: l 11 at", "omitted"), text.replace("tl: b 11 29", "tl: b 11 31")]:
            res = ui_fps.analyze_scene(log)
            self.assertIsNone(res["subgroups"]["all"]["touch_window"]["fps"])
            self.assertIsNone(res["touch_windows"][0]["second_us"])

    def test_command_lengths_under_119_bytes(self):
        for scene in ui_fps.ALL_SCENES:
            spec = ui_fps.build_scene_spec(scene, swipe_rounds=3, pull_rounds=4, pages=3, no_shots=False)
            for cmd in spec["setup"] + spec["cleanup"]:
                self.assertLessEqual(len(cmd.encode("utf-8")), 119, cmd)
            for step in spec["steps"]:
                for cmd, _ in step["cmds"]:
                    self.assertLessEqual(len(cmd.encode("utf-8")), 119, cmd)

    def test_filter_touch_log_keeps_context_and_drops_old_touches(self):
        raw = make_log()
        sliced = ui_fps.filter_touch_log(raw, 500000)
        self.assertNotIn("at 100000\n", sliced)
        self.assertNotIn("at 140000\n", sliced)
        self.assertIn("at 1000000", sliced)
        self.assertIn("tl: l 10 at 1004000", sliced)

    def test_analyze_scene_moving_and_post_release(self):
        sliced = ui_fps.filter_touch_log(make_log(), 500000)
        res = ui_fps.analyze_scene(sliced, labels=["pull"], hz=120.0, pause_ms=90.0, expected_periods=1)
        self.assertEqual(res["periods"], 1)
        self.assertFalse(res["insufficient"])
        self.assertFalse(res["gpu_stopped"])
        self.assertEqual(res["springboard_pids"], ["29"])

        all_sub = res["subgroups"]["all"]
        # Moving intervals: swap 11 (1 beat), swap 12 (3 beats), swap 13 (1 beat) => 5 beats over 3 intervals
        self.assertEqual(all_sub["moving"]["intervals"], 3)
        self.assertEqual(all_sub["moving"]["fps"], 72.0)
        self.assertEqual(all_sub["moving"]["over_25ms"], 1)
        # Post-release: swap 15 (t_prev=1054000 >= 1046000, 1 beat), then swap 16 is 12 beats (>=90ms) -> stops!
        self.assertEqual(all_sub["post_release"]["intervals"], 1)
        self.assertEqual(all_sub["post_release"]["fps"], 120.0)
        # Full touch+anim: 11, 12, 13, 14 (t_prev=1045667 < 1046000), 15 => 7 beats over 5 intervals = 85.7 fps
        self.assertEqual(all_sub["touch_anim"]["intervals"], 5)
        self.assertEqual(all_sub["touch_anim"]["fps"], 85.7)
        self.assertEqual(res["long_causes"], {"P+G": 1})
        self.assertEqual(res["long_other_gpu_clients"], {"MercuryPosterExtension": 1})

    def test_offline_analyze_cli_json_and_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "nc" / "run").mkdir(parents=True)
            (root / "nc" / "run" / "s000.log").write_text(ui_fps.filter_touch_log(make_log(), 500000), encoding="utf-8")
            meta = {
                "scenes": [
                    {"name": "nc", "t0": 500000, "labels": ["pull"], "expected_periods": 2},
                ]
            }
            (root / "meta.json").write_text(json.dumps(meta), encoding="utf-8")

            proc_json = subprocess.run(
                [sys.executable, str(TOOLS / "ui-fps.py"), "--analyze", str(root), "--json"],
                capture_output=True,
                text=True,
                check=True,
            )
            payload = json.loads(proc_json.stdout)
            self.assertEqual(payload["scenes"]["nc"]["periods"], 1)
            self.assertTrue(payload["scenes"]["nc"]["insufficient"])

            proc_md = subprocess.run(
                [sys.executable, str(TOOLS / "ui-fps.py"), "--analyze", str(root)],
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("通知栏", proc_md.stdout)
            self.assertIn("样本不足 (1/2)", proc_md.stdout)


if __name__ == "__main__":
    unittest.main()
