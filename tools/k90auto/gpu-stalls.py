#!/usr/bin/env python3
"""Correlate GPU retirements, waits and input in one ui-fps scene at a time.

Each scene must contain pre.log and raw.log from the same boot, with touch_lat=1
and gpu_tl=1. Times are microseconds. No process names or touch coordinates are
retained. By default the window starts on the first new input, even mid-gesture.
"""

import argparse
import bisect
import itertools
import json
from collections import Counter, defaultdict
from pathlib import Path

LONG_US = 13_000
PERIOD_US = 1_280_000


def latch_intervals(latches, start, end):
    # Use frame-split.py's limits, applying the pause cutoff to the observed gap.
    samples = sorted(row for row in latches if start <= row[0] <= end)
    for (t0, swap0, f0), (t1, swap1, f1) in itertools.pairwise(samples):
        delta = (f1 - f0) & 0xFFFFFFFF
        if swap1 == swap0 + 1 and 0 < t1 - t0 < 90_000 and f0 and 0 < delta <= 240:
            yield t0, t1, delta


def predecessors(gpu, n, begin):
    """Accumulate only the single-context execution inside [begin, SOP)."""
    cutoff = gpu[n][1]
    duration, slow = 0, []
    while n > 1 and begin < cutoff:
        n -= 1
        if n not in gpu:
            return None, slow
        _, sop, eop = gpu[n]
        if sop > eop or eop > cutoff:
            return None, slow
        if eop <= begin:
            break
        duration += eop - max(begin, sop)
        if eop - sop >= LONG_US:
            slow.append(n)
        cutoff = sop
    return duration, slow


def read_scene(scene, last_down):
    clocks, touches, inputs = set(), set(), set()
    changes, locks, latches = set(), set(), set()
    entries, waits, failures = defaultdict(set), set(), set()
    retire, submit = {}, {}
    prior = end = 0
    for filename in ("pre.log", "raw.log"):
        path = scene / filename
        if not path.stat().st_size:
            raise ValueError(f"{filename}: empty timeline snapshot")
        with path.open("rb") as stream:
            for line in stream:
                pos = line.find(b"tl: ")
                if pos < 0:
                    continue
                x = line[pos + 4 :].split()
                if not x:
                    continue
                tag = x[0]
                try:
                    if tag == b"R" and x[1] == b"clock":
                        clocks.add(int(x[3]) - int(x[5]))
                    elif tag == b"R":
                        n = int(x[1])
                        sample = tuple(map(int, (x[3], x[5], x[7], x[9])))
                        if retire.setdefault(n, sample) != sample:
                            raise RuntimeError("conflicting retirements for one fence")
                    elif tag == b"Q":
                        t = int(x[4].rstrip(b":"))
                        submit[int(x[1])] = t, int(x[5]), int(x[7]), int(x[9])
                        if filename == "raw.log":
                            end = max(end, t)
                    elif tag == b"p":
                        t = int(x[6])
                        if filename == "pre.log":
                            prior = max(prior, t)
                        elif t > prior:
                            touches.add((t, int(x[1])))
                    elif tag == b"i":
                        inputs.add((int(x[3]), int(x[5]), int(x[7])))
                    elif tag == b"cf":
                        changes.add((int(x[5]), int(x[1]), int(x[3])))
                    elif tag == b"l" and x[7] == b"ctl_flush":
                        latches.add((int(x[3]), int(x[1]), int(x[5])))
                    elif tag == b"L":
                        locks.add((int(x[7]), int(x[5]), int(x[4], 0)))
                    elif tag == b"F" and x[3] == b"fence":
                        entries[x[1], x[2]].add((int(x[7]), int(x[4])))
                    elif tag == b"f" and x[3] == b"fence":
                        waits.add((int(x[6]), int(x[4]), x[1], x[2]))
                    elif tag == b"X" and x[3] == b"fence":
                        failures.add((x[1], x[2], int(x[4]), int(x[10])))
                except (ValueError, IndexError):
                    continue  # A ring boundary can cut a line short.
    if len(clocks) != 1 or {v[0] for v in retire.values()} != {1}:
        raise ValueError("expected one AO/Mach offset and only GPU context 1")
    downs = sorted(t for t, kind in touches if kind == 1)
    if not touches or last_down < 0 or last_down > len(downs):
        raise ValueError("insufficient new input for selected window")
    start = downs[-last_down] if last_down else min(touches)[0]
    if start >= end:
        raise ValueError("no new submission after input")
    (shift,) = clocks
    gpu = {n: (sub - shift, a - shift, b - shift) for n, (_, sub, a, b) in retire.items()}
    times = sorted(t for t, _ in touches)
    intervals = list(latch_intervals(latches, start, end))
    long_gpu = []
    for n, (sub, a, b) in sorted(gpu.items()):
        if b - a < LONG_US or not start <= b <= end:
            continue
        row = {
            "fence": n,
            "sop_us": a,
            "eop_us": b,
            "phase_us": b % PERIOD_US,
            "queue_us": a - sub if a >= sub else None,
            "execute_us": b - a,
        }
        row["max_latch_beats"] = max((d for t0, t1, d in intervals if t0 < b and t1 > a), default=None)
        if n in submit:
            t = submit[n][0]
            pos = bisect.bisect_right(times, t)
            row["touch_age_us"] = t - times[pos - 1] if pos else None
            row["peers_us"] = [
                y - x
                for m, (_, x, y) in gpu.items()
                if m != n
                and start <= y <= end
                and x <= y
                and abs(x - a) <= 50_000
                and m in submit
                and submit[m][1:] == submit[n][1:]
            ]
        posted = [(rd - p, sent - p) for p, rd, sent in inputs if a <= p < b]
        row["inputs"] = len(posted)
        row["read_max_us"] = max((r for r, _ in posted), default=None)
        row["sent_max_us"] = max((s for _, s in posted), default=None)
        row["cpu_changes"] = sorted((t - a, domain, mhz) for t, domain, mhz in changes if a <= t < b)
        long_gpu.append(row)

    ordered = {thread: sorted(events) for thread, events in entries.items()}
    long_waits = []
    count, unknown = 0, Counter()
    for t, duration, pid, tid in sorted(waits):
        if not start <= t <= end:
            continue
        count += 1
        if duration < LONG_US:
            continue
        events = ordered.get((pid, tid), [])
        pos = bisect.bisect_right(events, (t, 1 << 32))
        # The duration and the absolute timestamps are truncated independently.
        if not pos or events[pos - 1][0] < t - duration - 1:
            unknown["entry"] += 1
            continue
        entry, n = events[pos - 1]
        if any((p, h, f) == (pid, tid, n) and entry <= at <= t for p, h, f, at in failures):
            unknown["failed"] += 1
            continue
        if n not in gpu or not gpu[n][1] <= gpu[n][2] <= t:
            unknown["retire"] += 1
            continue
        begin = max(entry, t - duration)
        _, a, b = gpu[n]
        prior_us, slow = predecessors(gpu, n, begin)
        if b > begin and b - a >= LONG_US:
            slow.insert(0, n)
        overlaps = [
            (hex(sel), min(t, when) - max(begin, b, when - length))
            for when, length, sel in sorted(locks)
            if min(t, when) > max(begin, b, when - length)
        ]
        long_waits.append(
            {
                "fence": n,
                "end_us": t,
                "wait_us": duration,
                "entry_us": begin - (t - duration),
                "queue_us": max(0, a - begin),
                "prior_us": prior_us,
                "execute_us": max(0, b - max(begin, a)),
                "tail_us": t - max(begin, b),
                "slow_fences": slow,
                "lock_overlap_us": overlaps,
            }
        )
    return {
        "scene": scene.name,
        "start_us": start,
        "end_us": end,
        "offset_us": shift,
        "waits": count,
        "unmatched_long": unknown,
        "long_waits": long_waits,
        "long_gpu": long_gpu,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenes", type=Path, nargs="+")
    parser.add_argument(
        "--last-down",
        type=int,
        default=0,
        help="start at the Nth last down instead of the first new pointer event",
    )
    args = parser.parse_args()
    try:
        print(json.dumps([read_scene(scene, args.last_down) for scene in args.scenes], indent=2))
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
