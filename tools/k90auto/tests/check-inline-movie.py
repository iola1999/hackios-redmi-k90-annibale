#!/usr/bin/env python3
"""Measure only a stable portrait segment from the foreground inline_movie test app.

Use --mode half or full and --recording recording.bin [--log tl.log]. A nonzero
exit reports a missing UI marker or unexpected list state. Motion and slot 2
observations are independent of the UI verdict. Keep separate segments for
mode transitions. The JSON output contains no frame contents or log lines.
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fb_flash_check as flash


PANEL = (1156, 2510)


def has_list(lower):
    # A plain window background can match the dark palette. Require both
    # alternating row colours, assigning each pixel to at most one of them.
    pixels = lower.astype(np.int16)
    a = np.abs(pixels - [11, 41, 54]).max(axis=2)
    b = np.abs(pixels - [24, 32, 61]).max(axis=2)
    return (np.minimum(a, b) <= 22).mean() >= .60 and min(
        ((a < b) & (a <= 22)).mean(), ((b < a) & (b <= 22)).mean()) >= .05


def analyze(recording, mode, log=None, window=(0, 0, *PANEL)):
    left, top, width, height = window
    if min(left, top) < 0 or left + width > PANEL[0] or top + height > PANEL[1]:
        raise ValueError("window outside panel")
    meta, incomplete = flash.read_trace(log)
    with recording.open("rb") as stream:
        header = stream.read(flash.HEADER.size)
        if header.find(b"RWREC003") != 0:
            raise ValueError("invalid recording")
        _, w, h, count, oldest, began = flash.HEADER.unpack(header)
        step, = [s for s in range(2, 9) if (PANEL[0] // s, PANEL[1] // s) == (w, h)]
        if oldest >= count or min(width, height) < 48 * step:
            raise ValueError("invalid ring or window")

        def point(u, v):
            # recordScanout samples panel pixel (step*x+1, step*y+1).
            return round((left + u * width - 1) / step), round((top + v * height - 1) / step)

        markers = {"pink": (point(.10, .14), [255, 33, 108]),
                   "bookmark": (point(.90, .14), [255, 196, 0]),
                   "mode_button": (point(.60, .43), [255, 191, 53])}
        if mode == "half":
            markers["scroll_button"] = (point(.10, .43), [35, 228, 206])
        radius = max(1, round(.015 * width / step))
        samples = (2 * radius + 1) ** 2
        min_hits = dict.fromkeys(markers, samples)
        bx, by = markers["bookmark"][0]
        br = radius * 3
        x0, y0 = point(.10, .19)
        x1, y1 = point(.90, .37)
        _, y2 = point(.10, .58)
        _, y3 = point(.90, .90)
        present, motion, matches, slot = Counter(), Counter(), Counter(), Counter()
        failed, first_failures = 0, []
        previous = anchor = last_ui = None
        for i, (idx, ns, pic) in enumerate(flash.frames(stream, w, h, count, oldest)):
            if not i:
                first_ns = ns
            video, lower = pic[y0:y1, x0:x1], pic[y2:y3, x0:x1]
            bookmark = pic[by-br:by+br+1, bx-br:bx+br+1]
            visible = {}
            for key, ((x, y), colour) in markers.items():
                crop = pic[y-radius:y+radius+1, x-radius:x+radius+1].astype(np.int16)
                hits = int((np.abs(crop - colour).max(axis=2) <= 65).sum())
                min_hits[key] = min(min_hits[key], hits)
                visible[key] = 2 * hits >= samples
            visible["list"] = bool(has_list(lower))
            present.update(visible)
            wrong = [key for key in markers if not visible[key]]
            if visible["list"] != (mode == "half"):
                wrong.append("list")
            if wrong:
                failed += 1
                if len(first_failures) < 8:
                    first_failures.append({"frame": i, "rec_idx": idx, "unexpected": wrong})
            tl, match = flash.film.frame_log(meta.get(idx), round((began + ns) / 1000))
            matches[match] += 1
            if previous:
                motion["video_changed"] += int(not np.array_equal(previous[0], video))
                motion["lower_changed"] += int(not np.array_equal(previous[1], lower))
                motion["bookmark_changed"] += int(not np.array_equal(previous[2], bookmark))
            # Compare only continuous runs with two resolved, enabled layers
            # and nonempty geometry. Slot 1 is UI and slot 2 is video here.
            if (mode == "half" and tl and tl["drew"] and tl["named"] == tl["resolved"] == tl["en"] == "0x6"
                    and tl["empty_src"] == tl["empty_dst"] == "0x0"):
                ids = tl["sids"].split(",")
                updated, cleared = int(tl["set"], 16), int(tl["clr"], 16)
                if updated & 4 and not (cleared & 4):
                    slot["submitted"] += 1
                    if anchor:
                        slot["changed_between_submits"] += int(not np.array_equal(anchor[1], video))
                    anchor = ids[2], video, lower
                elif updated == 2 and not cleared:
                    slot["slot1_only"] += 1
                    if anchor:
                        slot["compared"] += 1
                        slot["same_sid"] += int(ids[2] == anchor[0])
                        slot["slot1_new_sid"] += int(ids[1] != last_ui)
                        slot["same_video"] += int(np.array_equal(anchor[1], video))
                        slot["changed_list"] += int(not np.array_equal(anchor[2], lower))
                    if anchor and ids[2] != anchor[0]:
                        anchor = None
                else:
                    anchor = None
                last_ui = ids[1]
            else:
                anchor = None
            previous = video, lower, bookmark
    return {"frames": count, "duration_s": round((ns - first_ns) / 1e9, 6), "mode": mode,
            "present": present, "failed_frames": failed, "first_failures": first_failures,
            "samples_per_marker": samples, "minimum_hits": min_hits,
            "motion": motion, "slot2": slot, "log_match": matches, "incomplete": incomplete}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--recording", type=Path, required=True)
    parser.add_argument("--mode", choices=("half", "full"), required=True)
    parser.add_argument("--log", type=Path)
    parser.add_argument("--window", type=int, nargs=4, default=(0, 0, *PANEL), metavar=("X", "Y", "W", "H"),
                        help="app window in physical panel pixels, default is the whole K90 panel")
    try:
        result = analyze(**vars(parser.parse_args()))
    except (OSError, ValueError, struct.error):
        parser.error("invalid recording, log or window")
    print(json.dumps(result))
    sys.exit(bool(result["failed_frames"]))
