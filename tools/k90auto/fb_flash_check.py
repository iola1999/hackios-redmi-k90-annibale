#!/usr/bin/env python3
"""Check an offline RWREC003 recording for short white or black flashes.

Run with --recording recording.bin [--log loader.log] [--split 0.5]. JSON contains
only numeric measurements. Frames are zero-based in capture order. White means
all channels >=243, black means all <=12, zero means exact black. A candidate
needs a frame outside its threshold on each side and at least 35 levels of mean RGB
change at each edge. A return is close when the before/after difference is at
most half the smaller edge change. 'joint' lists simultaneous candidate frames.
Missing logs leave pixel detection intact. Only observed CTL_FLUSH is reported.
Lengths count recorded frames, which may span more than one hardware refresh.

Slot statistics are independent of the flash detector. They describe the image
in each region, not a particular layer's pixels. 'mean_delta' is the absolute
change of the region mean. 'mad' averages the absolute per-channel pixel changes.
Transitions compare consecutive frames. slot0_after_submit compares other-layer
updates with the last drawn submission of slot 0 with confirmed geometry.
For saved numeric observations use --metrics metrics.json --report report.json
--log loader.log. Each metric row is [rec_idx, ns, video_mean, ui_mean, video_mad,
ui_mad] in capture order. This mode cannot rerun the pixel threshold checks or
measure pixel differences from a non-adjacent reference.
"""
import argparse
from collections import Counter, defaultdict, deque
import json
from pathlib import Path
import struct

import numpy as np

import fb_filmstrip as film


HEADER = struct.Struct("<8sIIIIQ")
TIME = struct.Struct("<Q")
COLORS = ("white", "black")


def frames(source, width, height, count, oldest):
    # Same physical indices as fb_filmstrip.load_rwrec. Read the ring in two
    # sequential spans so even long recordings need only a few resident frames.
    size = width * height * 3
    for first, end in ((oldest, count), (0, oldest)):
        source.seek(HEADER.size + first * (TIME.size + size))
        for idx in range(first, end):
            ns, = TIME.unpack(source.read(TIME.size))
            pixels = np.frombuffer(source.read(size), dtype=np.uint8).reshape(height, width, 3)
            yield idx, ns, pixels


def measure(pixels):
    peak = pixels.max(axis=2)
    return {"white": float((pixels.min(axis=2) >= 243).mean()),
            "black": float((peak <= 12).mean()), "zero": float((peak == 0).mean())}


def mad(a, b):
    return float(np.abs(np.subtract(a, b, dtype=np.int16)).mean())


def transitions(history, region, length, end):
    before, first = history[-length - 2][region], history[-length - 1][region]
    last, after = history[-2][region], history[-1][region]
    enter, leave = mad(before, first), mad(last, after)
    if min(enter, leave) < 35:
        return None
    back = mad(before, after)
    return {"first": end - length, "last": end - 1,
            "enter_mad": round(enter, 2), "exit_mad": round(leave, 2),
            "return_mad": round(back, 2), "recovered": int(2 * back <= min(enter, leave))}


def numeric_trace(row):
    tl = row["tl"]
    if not tl:
        return {}
    trace = {key: tl[key] for key in ("swap", "us", "buf", "drew", "all", "band", "bseq") if tl.get(key) is not None}
    if tl.get("direct") is not None:
        trace["direct"] = tl["direct"]
    for key in ("set", "clr", "named", "resolved", "en", "empty_src", "empty_dst", "fmt"):
        if tl.get(key) is not None:
            trace[key] = int(tl[key], 16)
    ids = tl["sids"].split(",")
    if len(ids) == 4 and all(ids):
        trace["sids"] = list(map(int, ids))
    if tl.get("submit") and tl["submit"]["submit_us"] <= tl["us"]:
        trace["submit_us"] = tl["submit"]["submit_us"]
    if tl.get("latch"):
        trace["ctl_us"] = tl["latch"]["us"]
        trace["ctl_frame"] = tl["latch"]["frame"]
        for key in ("refreshes_to_next", "observation_gap_us"):
            if row.get(key) is not None:
                trace[key] = row[key]
    return trace


def read_trace(log):
    if log is None:
        return {}, 0
    with log.open(errors="replace") as lines:
        relevant = (line for line in lines if "tl: rec " in line or "tl: l " in line or "tl: s " in line or
                    "armed runtime recording" in line or "recording begins at" in line)
        meta, _, incomplete, _ = film.parse_logs(relevant, latest_only=False)
    return meta, incomplete


def distribution(hist):
    n = sum(hist.values())
    values = sorted(hist)
    cumulative = 0
    left = None
    for value in values:
        cumulative += hist[value]
        if left is None and 2 * cumulative >= n:
            left = value
        if 2 * cumulative > n:
            break
    return {"n": n, "min": values[0], "median": round((left + value) / 2, 4), "max": values[-1]}


class SlotStats:
    def __init__(self, log):
        self.meta, self.incomplete = read_trace(log)
        self.slot0, self.matches, self.latches = Counter(), Counter(), Counter()
        self.ctl = defaultdict(Counter)
        self.groups = {key: {} for key in ("slot0_levels", "slot0_transitions", "slot0_after_submit")}
        self.previous = self.anchor = None

    def add(self, group, state, **values):
        # Thousandths match the saved observations. Each RGB histogram has at
        # most 255001 distinct keys regardless of recording length.
        hist = self.groups[group].setdefault(state, defaultdict(Counter))
        for name, value in values.items():
            hist[name][round(value, 3)] += 1

    def observe(self, frame, idx, ns, began_ns, video, ui, video_mad, ui_mad, pixels=None):
        tl, match = film.frame_log(self.meta.get(idx), round((began_ns + ns) / 1000))
        state = film.slot0_state(tl)
        row = {"frame": frame, "rec_idx": idx, "ns": ns, "tl": tl, "tl_match": match,
               "state": state, "video_mean": video, "ui_mean": ui}
        prev = self.previous
        film.latch_stats([prev, row] if prev else [row])
        self.previous = row
        self.matches[match] += 1
        self.latches[row["latch_status"]] += 1
        self.slot0[state] += 1
        if tl and tl.get("latch"):
            self.ctl["delay_us"][tl["latch"]["us"] - tl["us"]] += 1
        if prev:
            for name in ("observation_gap_us", "refreshes_to_next"):
                if prev[name] is not None:
                    self.ctl[name][prev[name]] += 1
        self.add("slot0_levels", state, video=video, ui=ui)
        if prev and prev["tl"] and tl:
            self.add("slot0_transitions", prev["state"] + "_to_" + state,
                     video_mean_delta=abs(video - prev["video_mean"]), ui_mean_delta=abs(ui - prev["ui_mean"]),
                     video_mad=video_mad, ui_mad=ui_mad)

        # A slot ID alone cannot confirm that the backing surface was found or
        # had usable geometry. Older logs still contribute to levels and steps.
        if not tl or not tl["drew"] or tl["resolved"] is None:
            self.anchor = None
            return row
        usable = (int(tl["resolved"], 16) & int(tl["en"], 16) &
                  ~int(tl["empty_src"], 16) & ~int(tl["empty_dst"], 16))
        updated = usable & int(tl["set"], 16) & ~int(tl["clr"], 16)
        sid = tl["sids"].split(",")[0]
        if state == "submitted" and updated & 1:
            self.anchor = (sid, video, ui, pixels)
        elif self.anchor and (state == "omitted" or
                              (state == "retained" and usable & 1 and sid == self.anchor[0])):
            if updated & 0xe:
                differences = {}
                if pixels is not None:
                    differences = {area + "_mad": mad(pixels[area], self.anchor[3][area]) for area in pixels}
                self.add("slot0_after_submit", state,
                         video_mean_delta=abs(video - self.anchor[1]), ui_mean_delta=abs(ui - self.anchor[2]),
                         **differences)
        else:
            self.anchor = None
        return row

    def report(self):
        result = {"match": self.matches, "incomplete": self.incomplete, "latch": self.latches, "slot0": self.slot0}
        result["ctl"] = {name: distribution(hist) for name, hist in self.ctl.items()}
        for group, states in self.groups.items():
            result[group] = {state: {name: distribution(hist) for name, hist in fields.items()}
                             for state, fields in states.items()}
        return result


def analyze_metrics(metrics, report, log):
    with report.open() as stream:
        header = json.load(stream)
    fields = {key: int(header[key]) for key in ("width", "height", "split_y", "frames", "began_ns")}
    with metrics.open() as stream:
        rows = json.load(stream)
    if len(rows) != fields["frames"] or not rows:
        raise ValueError("frame count mismatch")
    stats = SlotStats(log)
    for i, (idx, ns, video, ui, dv, du) in enumerate(rows):
        if idx != (rows[0][0] + i) % len(rows) or not all(0 <= n <= 255 for n in (video, ui, dv, du)):
            raise ValueError("invalid frame measurements")
        stats.observe(i, idx, ns, fields["began_ns"], video, ui, dv, du)
    return {**fields, **stats.report()}


def analyze(recording, log=None, split=0.5, coverage=0.85, max_frames=3):
    if not (0 < split < 1 and 0.5 < coverage <= 1 and 1 <= max_frames <= 8):
        raise ValueError("invalid detection parameters")
    stats = SlotStats(log)
    runs = {"video": {color: [] for color in COLORS}, "ui": {color: [] for color in COLORS}}
    streak = Counter()
    totals = {region: Counter(white=0, black=0, zero=0) for region in runs}
    peaks = {region: dict.fromkeys(totals[region], 0) for region in runs}
    history = deque(maxlen=max_frames + 2)
    recent = deque(maxlen=max_frames + 2)
    selected = {}
    with recording.open("rb") as source:
        header = source.read(HEADER.size)
        if header.find(b"RWREC003") != 0:
            raise ValueError("invalid recording")
        _, w, h, count, oldest, began_ns = HEADER.unpack(header)
        y = round(h * split)
        if not (0 < w <= 4096 and 0 < y < h <= 4096 and oldest < count):
            raise ValueError("invalid geometry or ring")
        for i, (idx, ns, pic) in enumerate(frames(source, w, h, count, oldest)):
            regions = {"video": pic[:y], "ui": pic[y:]}
            row = stats.observe(i, idx, ns, began_ns,
                                round(float(regions["video"].mean()), 3), round(float(regions["ui"].mean()), 3),
                                mad(regions["video"], history[-1]["video"]) if history else 0,
                                mad(regions["ui"], history[-1]["ui"]) if history else 0, regions)
            history.append(regions)
            recent.append(row)
            for region, pixels in history[-1].items():
                levels = measure(pixels)
                row[region] = {key: round(value, 5) for key, value in levels.items()}
                for key, value in row[region].items():
                    peaks[region][key] = max(peaks[region][key], value)
                totals[region]["zero"] += int(levels["zero"] == 1)
                for color in COLORS:
                    key = region, color
                    if levels[color] >= coverage:
                        totals[region][color] += 1
                        streak[key] += 1
                        continue
                    length = streak.pop(key, 0)
                    if 0 < length <= max_frames and i > length:
                        event = transitions(history, region, length, i)
                        if event:
                            runs[region][color].append(event)
                            selected.update((r["frame"], r) for r in list(recent)[-length - 2:])

    candidates = set()
    joint = {}
    for color in COLORS:
        indices = []
        for region in runs:
            found = set()
            for event in runs[region][color]:
                found.update(range(event["first"], event["last"] + 1))
            candidates.update(found)
            indices.append(found)
        joint[color] = sorted(indices[0] & indices[1])
    samples = []
    for i in sorted(selected):
        row = selected[i]
        data = {key: row[key] for key in ("frame", "rec_idx", "ns", "video", "ui")}
        data.update(numeric_trace(row))
        samples.append(data)
    return {"width": w, "height": h, "split_y": y, "frames": count, "began_ns": began_ns,
            "coverage": coverage, "max_frames": max_frames, "high_coverage": totals,
            "peak_coverage": peaks, **stats.report(),
            "candidate_slot0": Counter(selected[i]["state"] for i in candidates),
            "runs": runs, "joint": joint, "samples": samples}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--recording", type=Path)
    inputs.add_argument("--metrics", type=Path)
    parser.add_argument("--report", type=Path, help="original report with began_ns for --metrics")
    parser.add_argument("--log", type=Path)
    parser.add_argument("--split", type=float, default=0.5, help="top/video fraction of height")
    parser.add_argument("--coverage", type=float, default=0.85, help="required area fraction in (0.5, 1]")
    parser.add_argument("--max-frames", type=int, default=3, help="maximum transient length (1 to 8)")
    args = parser.parse_args()
    try:
        if args.metrics:
            if not args.report or not args.log:
                parser.error("--metrics requires --report and --log")
            result = analyze_metrics(args.metrics, args.report, args.log)
        else:
            if args.report:
                parser.error("--report requires --metrics")
            result = analyze(args.recording, args.log, args.split, args.coverage, args.max_frames)
        print(json.dumps(result, allow_nan=False))
    except (OSError, ValueError, TypeError, KeyError, struct.error):
        parser.error("cannot read input or invalid frame geometry, measurements or thresholds")


if __name__ == "__main__":
    main()
