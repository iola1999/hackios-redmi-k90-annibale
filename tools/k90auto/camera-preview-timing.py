#!/usr/bin/env python3
"""Measure camera and display intervals in one boot's explicit camera timing logs."""

import argparse
from bisect import bisect_left, bisect_right
from collections import namedtuple
from decimal import Decimal
import json
from pathlib import Path
import re

Frame = namedtuple("Frame", "seq fll sensor received begin end prepare render_begin render_end worker", defaults=[None])
FRAME = re.compile(r"preview_us seq=(\d+) fll=(\d+) sensor=(\d+) received=(\d+) begin=(\d+) end=(\d+)"
                   r"(?: prepare=(\d+) render_begin=(\d+) render_end=(\d+))?")
WORKER_STAGES = ("setup", "meter", "tune", "exposure", "ae_trace", "af_config",
                 "focus", "metadata", "stream_lock", "select_output")
WORKER = re.compile(r"worker_us seq=(\d+) sensor=(\d+)" + "".join(
    rf" {stage}=(\d+)/(-?\d+)" for stage in WORKER_STAGES))
REQUEST = re.compile(r"annibale: camera: (\d+\.\d+) stream: a photograph asked")
READY = re.compile(r"tl: v (\d+) ready (\d+) shown \d+ done \d+")
LATCH = re.compile(r"tl: l (\d+) at (\d+) frame \d+ source ctl_flush")


def read_logs(paths):
    frames, workers, requests, ready, latches = {}, {}, set(), {}, {}
    for path in paths:
        with path.open(errors="replace") as stream:
            for line in stream:
                for match in FRAME.finditer(line):
                    f = Frame(*(int(x) if x is not None else None for x in match.groups()))
                    key = (f.sensor, f.seq)
                    old = frames.get(key)
                    if old is not None and old != f:
                        if old[:6] != f[:6] or (old.prepare is not None and f.prepare is not None):
                            raise ValueError(f"conflicting camera samples at {f.sensor}")
                        if f.prepare is None:
                            continue
                    frames[key] = f
                for match in WORKER.finditer(line):
                    seq, sensor, *values = map(int, match.groups())
                    stages = {stage: {"wall_us": wall, "cpu_us": cpu if cpu >= 0 else None}
                              for stage, wall, cpu in zip(WORKER_STAGES, values[::2], values[1::2])}
                    if workers.setdefault((sensor, seq), stages) != stages:
                        raise ValueError(f"conflicting worker samples at {sensor}")
                for stamp in REQUEST.findall(line):
                    requests.add(int(Decimal(stamp) * 1_000_000))
                for pattern, table in ((READY, ready), (LATCH, latches)):
                    for seq, stamp in pattern.findall(line):
                        if table.setdefault(int(seq), int(stamp)) != int(stamp):
                            raise ValueError(f"conflicting display samples for swap {seq}; use logs from one boot")
    samples = [f._replace(worker=workers.get(key)) for key, f in frames.items()]
    return sorted(samples, key=lambda f: f.sensor), sorted(requests), ready, latches


CaptureCall = namedtuple("CaptureCall", "ioctl_start ioctl_end read_start read_end")
CALL_BOUNDARY = re.compile(r"event (\d+) (ioctl_start|ioctl_end|read_start|read_end|lost) (\d+)")
CSID = re.compile(r"csid (\d+) (\d+) (\d+) (\d+) (\d+)")
CSIDClock = namedtuple("CSIDClock", "sample_us sof eof previous_eof")


def read_capture_calls(path, clocks=None):
    """Read complete successful capture/read pairs from a single capture worker."""
    starts, calls, pending = [], [], []
    previous = -1
    with path.open(errors="replace") as stream:
        for line in stream:
            if clocks is not None and len(pending) == 1 and line.startswith("csid "):
                match = CSID.fullmatch(line.rstrip())
                if match:
                    sample, seq, sof, eof, previous_eof = map(int, match.groups())
                    key = pending[0], seq
                    clocks[key] = None if key in clocks else CSIDClock(sample, sof, eof, previous_eof)
                continue
            match = CALL_BOUNDARY.fullmatch(line.rstrip())
            if match is None:
                continue
            stamp, kind, error = int(match[1]), match[2], int(match[3])
            if stamp < previous:
                raise ValueError("capture events are out of time order")
            previous = stamp
            if kind == "ioctl_start":
                pending = []
            if kind != CaptureCall._fields[len(pending)] or error:
                pending = []
                continue
            pending.append(stamp)
            if len(pending) == len(CaptureCall._fields):
                calls.append(CaptureCall(*pending))
                starts.append(pending[0])
                pending = []
    return starts, calls


def capture_window(stamps, capture_calls):
    starts, calls = capture_calls
    i = bisect_right(starts, stamps["sensor"]) - 1
    if i < 0:
        return None
    call = calls[i]
    if not call.ioctl_start <= stamps["sensor"] <= call.ioctl_end <= call.read_end <= stamps["received"]:
        return None
    if i + 1 < len(calls) and stamps["received"] > calls[i + 1].ioctl_start:
        return None
    return call._asdict()


def csid_interval(pair, calls, clocks):
    """Compare two RDI0 snapshots taken inside the corresponding successful ioctls."""
    samples = []
    for seq, side, call in zip(pair["sequences"], ("earlier_us", "later_us"), calls):
        if call is None:
            return None
        sample = clocks.get((call["ioctl_start"], seq))
        if sample is None or not pair[side]["sensor"] <= sample.sample_us <= call["ioctl_end"]:
            return None
        if not sample.sof or not 0 < sample.previous_eof < sample.eof:
            return None
        samples.append(sample)
    earlier, later = samples
    if later.eof < earlier.eof or later.sof < earlier.sof:
        return None
    return {
        "sof_interval_us": round((later.sof - earlier.sof) * 5 / 96, 3),
        "eof_interval_us": round((later.eof - earlier.eof) * 5 / 96, 3),
        "later_eof_period_us": round((later.eof - later.previous_eof) * 5 / 96, 3),
        "previous_eof_matches": later.previous_eof == earlier.eof,
        "sof_after_eof": [sample.sof > sample.eof for sample in samples],
    }


def summarize(frames, ready, latches, request, duration):
    until = request + duration
    # A sensor sequence can restart when Camera changes streams. Time defines the session.
    left = bisect_left(frames, request, key=lambda f: f.sensor)
    right = bisect_right(frames, until, key=lambda f: f.sensor)
    window = frames[left:right]
    bracket = frames[max(left - 1, 0):right + 1]
    covered = bool(bracket and bracket[0].sensor <= request and bracket[-1].sensor >= until
                   and all(b.seq == a.seq + 1 for a, b in zip(bracket, bracket[1:])))
    adjacent = [(a, b) for a, b in zip(window, window[1:]) if b.seq == a.seq + 1]
    delivered = [(a, b) for a, b in adjacent if a.end and b.end]
    result = {"request_us": request, "sensor_frames": len(window), "consecutive_pairs": len(adjacent),
              "delivered_pairs": len(delivered), "continuous_sensor_window": covered, "fll": sorted({f.fll for f in window})}
    if delivered:
        a, b = max(delivered, key=lambda pair: pair[1].end - pair[0].end)
        fields = ["sensor", "received", "begin", "end"]
        if a.prepare and b.prepare and a.render_end and b.render_end:
            fields[2:2] = ["prepare", "render_begin", "render_end"]
        result["longest_preview"] = {
            "sequences": [a.seq, b.seq],
            "interval_us": {key: getattr(b, key) - getattr(a, key) for key in fields},
            "earlier_us": {key: getattr(a, key) for key in fields},
            "later_us": {key: getattr(b, key) for key in fields},
        }

        if a.worker is not None and b.worker is not None:
            stages = {}
            first_start, second_start = a.received, b.received
            for name in WORKER_STAGES:
                earlier, later = a.worker[name], b.worker[name]
                cpu_a, cpu_b = earlier["cpu_us"], later["cpu_us"]
                first_end = first_start + earlier["wall_us"]
                second_end = second_start + later["wall_us"]
                stages[name] = {"earlier": earlier, "later": later,
                                "earlier_window_us": [first_start, first_end],
                                "later_window_us": [second_start, second_end],
                                "wall_delta_us": later["wall_us"] - earlier["wall_us"],
                                "cpu_delta_us": cpu_b - cpu_a if None not in (cpu_a, cpu_b) else None}
                first_start, second_start = first_end, second_end
            result["longest_preview"]["worker_stages"] = stages

    # Only consecutive swap IDs with both endpoints in the window give a measured interval.
    swaps = [n for n, end in latches.items() if n - 1 in latches and
             request <= latches[n - 1] < end <= until]
    result["observed_latch_pairs"] = len(swaps)
    if swaps:
        n = max(swaps, key=lambda k: latches[k] - latches[k - 1])
        start, end = latches[n - 1], latches[n]
        display = {"swaps": [n - 1, n], "start_us": start, "end_us": end, "interval_us": end - start,
                   "preview_completions_in_interval": sorted(f.seq for f in frames if start < f.end <= end)}
        if n - 1 in ready and n in ready:
            display["ready_interval_us"] = ready[n] - ready[n - 1]
        result["longest_latch"] = display
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path, help="one boot's camera and framebuffer records")
    parser.add_argument("--window-ms", type=int, default=1200, help="interval starting at each shutter request")
    parser.add_argument("--acquisition", type=Path,
                        help="optional same-boot capture worker ioctl/read event file in Mach microseconds")
    args = parser.parse_args()
    if args.window_ms <= 0:
        parser.error("--window-ms must be positive")
    frames, requests, ready, latches = read_logs(args.logs)
    if not frames or not requests:
        parser.exit(1, "need preview_us records and shutter requests from the same capture\n")
    windows = [summarize(frames, ready, latches, t, args.window_ms * 1000) for t in requests]
    if args.acquisition is not None:
        clocks = {}
        capture_calls = read_capture_calls(args.acquisition, clocks)
        for window in windows:
            pair = window.get("longest_preview")
            if pair is None:
                continue
            early = capture_window(pair["earlier_us"], capture_calls)
            late = capture_window(pair["later_us"], capture_calls)
            pair["acquisition_us"] = {"earlier": early, "later": late}
            if clocks:
                pair["csid"] = csid_interval(pair, (early, late), clocks)
            if late is not None:
                pair["acquisition_us"]["previous_callback_to_ioctl"] = late["ioctl_start"] - pair["earlier_us"]["end"]
    print(json.dumps(windows, ensure_ascii=False, indent=2))
    return 0 if all(w["delivered_pairs"] and w["observed_latch_pairs"] for w in windows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
