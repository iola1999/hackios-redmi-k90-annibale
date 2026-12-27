#!/usr/bin/env python3
"""Synthetic portrait frames for the dedicated inline_movie checker."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

import numpy as np

CHECK = Path(__file__).with_name("check-inline-movie.py")


def picture(*, full=False, shade=110, offset=0, letterbox=False):
    image = np.zeros((313, 144, 3), np.uint8)
    image[:] = [32, shade, 83]
    marker_y, button_y = (58, 138) if letterbox else (44, 135)
    if letterbox:
        image[:19] = image[294:] = 0
    image[marker_y-5:marker_y+6, 9:20] = [255, 33, 108]
    image[marker_y-6:marker_y+7, 124:137] = [18, 30, 51]
    image[marker_y-4:marker_y+5, 127:134] = [255, 196, 0]
    image[button_y-6:button_y+7, 80:135] = [255, 191, 53]
    if not full:
        image[129:142, 9:64] = [35, 228, 206]
        for y in range(157, 313):
            image[y] = [11, 41, 54] if ((y + offset) // 27) % 2 else [24, 32, 61]
    return image


class InlineChecks(unittest.TestCase):
    def check_clip(self, frames, mode="half", log=None, status=0, letterbox=False):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "recording.bin"
            count = len(frames)
            with path.open("wb") as stream:
                stream.write(struct.pack("<8sIIIIQ", b"RWREC003", 144, 313, count, count-1, 1_000_000_000))
                for i in list(range(1, count)) + [0]:
                    stream.write(struct.pack("<Q", 10_000_000 * i))
                    stream.write(frames[i].tobytes())
            cmd = [sys.executable, CHECK, "--recording", path, "--mode", mode]
            if letterbox:
                cmd.extend(["--window", "0", "155", "1156", "2200"])
            if log:
                trace = Path(temp) / "tl.log"
                trace.write_text(log)
                cmd.extend(["--log", trace])
            result = subprocess.run(cmd, text=True, capture_output=True, timeout=20)
            self.assertEqual(result.returncode, status, result.stderr + result.stdout)
            return json.loads(result.stdout)

    def test_scrolling_uses_last_video(self):
        lines = []
        for i, (ui, video, changed, clear) in enumerate(((1, 8, 7, 1), (2, 8, 2, 0), (3, 9, 7, 1))):
            lines.append(f"tl: rec {(i+2)%3} swap {7+i} us {1000000+10000*i} buf 1 drew 1 "
                         f"set 0x{changed} clr 0x{clear} sids 0,{ui},{video},0 band 0..2510 bseq 1->2 all 1 "
                         "resolved=0x6 en=0x6 empty_src=0x0 empty_dst=0x0")
        result = self.check_clip([picture(), picture(offset=4), picture(shade=130, offset=8)], log="\n".join(lines))
        self.assertEqual(result["slot2"], dict(submitted=2, changed_between_submits=1, slot1_only=1,
                                              compared=1, same_sid=1, slot1_new_sid=1, same_video=1, changed_list=1))
        self.assertEqual(result["motion"], dict(video_changed=1, lower_changed=2, bookmark_changed=0))
        self.assertEqual(result["minimum_hits"]["bookmark"], 25)

    def test_full_screen_with_insets(self):
        result = self.check_clip([picture(full=True, letterbox=True, shade=shade) for shade in (75, 85)],
                                 mode="full", letterbox=True)
        self.assertEqual(result["present"], dict(pink=2, bookmark=2, mode_button=2, list=0))

    def test_isolated_losses_and_plain_window(self):
        frames = [picture() for _ in range(7)]
        frames[1][38:51, 9:20] = [32, 110, 83]
        frames[3][38:51, 124:137] = [18, 30, 51]
        frames[5][157:] = [16, 28, 51]  # Actual window background without the list.
        result = self.check_clip(frames, status=1)
        self.assertEqual(result["failed_frames"], 3)
        self.assertEqual([(f["frame"], f["unexpected"]) for f in result["first_failures"]],
                         [(1, ["pink"]), (3, ["bookmark"]), (5, ["list"])])


if __name__ == "__main__":
    unittest.main(verbosity=2)
