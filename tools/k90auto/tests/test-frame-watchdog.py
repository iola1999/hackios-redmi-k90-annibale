#!/usr/bin/env python3
"""Exercise transitions between a locked panel, a lit panel and a stalled kernel clock."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from frame_watchdog import FrameWatchdog, frame_progress

OFF = "MiniAppleARMBacklight: backboardd[38] to the backlight: DisplayBrightness=0; panel off (0), keeping 5.000 nits\n"
ON = "MiniAppleARMBacklight: backboardd[38] to the backlight: brightness=5; value 5, 5.000 nits, level 12 of 1024"
FRAME = "tl: v 111 ready 999999 shown 1000000 done 1000000\n"


class FrameWatchdogTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "snapshot"
        self.watch = FrameWatchdog()

    def observe(self, now, log, clock):
        self.path.write_text(log + f"tl: p 2 0 32 64 at {clock}\n")
        return self.watch.observe(frame_progress(self.path), now, 20)

    def test_locked_then_woken(self):
        self.assertIsNone(self.observe(0, FRAME, 1000000))
        dark = FRAME + OFF + ON + ", not written\n"
        self.assertIsNone(self.observe(5, dark, 6000000))
        self.assertIsNone(self.observe(26, dark, 27000000))
        lit = dark + ON + "\n"
        self.assertIsNone(self.observe(30, lit, 31000000))
        self.assertIsNone(self.observe(49, lit, 50000000))
        reason = self.observe(50, lit, 51000000)
        self.assertEqual(reason["frame_trailing_seconds"], 20)
        self.assertFalse(reason["panel_off"])

    def test_dark_panel_with_stopped_clock(self):
        self.assertIsNone(self.observe(0, OFF, 1000000))
        self.assertIsNone(self.observe(21, OFF, 1000000))
        reason = self.observe(91, OFF, 1000000)
        self.assertEqual(reason["no_new_frame_seconds"], 91)
        self.assertTrue(reason["panel_off"])

    def test_locked_compositor_heartbeat(self):
        data = FRAME + OFF
        self.assertIsNone(self.observe(0, data, 1000000))
        data += "say 38 backboardd: annibalemetal[backboardd 38]: tl: cnt 0 0 0 0 0 24000000\n"
        self.assertIsNone(self.observe(23, data, 1000000))
        self.assertIsNone(self.observe(112, data, 1000000))
        self.assertIsNotNone(self.observe(114, data, 1000000))

    def test_dark_kernel_still_talks(self):
        data = FRAME + OFF
        self.assertIsNone(self.observe(0, data, 1000000))
        data += "annibale-buttons: 60 reads\n"
        self.assertIsNone(self.observe(80, data, 1000000))
        self.assertIsNone(self.observe(160, data, 1000000))
        self.assertIsNotNone(self.observe(171, data, 1000000))

    def test_old_quiet_notice_and_fresh_frame(self):
        data = "framewatch: still no frames, 24 s at 800000\n" + FRAME
        self.assertIsNone(self.observe(0, data, 1000000))
        self.assertIsNone(self.observe(3, data + OFF, 4000000))
        self.assertIsNone(self.observe(25, FRAME.replace("111 ", "112 ").replace("done 1000000", "done 26000000")
                                       + ON + "\n", 26000000))


if __name__ == "__main__":
    unittest.main()
