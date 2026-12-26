#!/usr/bin/env python3
"""Analyze frame presentation gaps (>= 50 ms / >= 100 ms, median, P95, P99, max) and ready-to-present latency.

Supports two input formats (auto-detected):
  1. HackiOS k90auto round directory or log file containing `tl: fi`, `tl: l`, or `tl: v` lines
     (reuses summary.merged_log and hitch.latches; works with or without touch_lat input periods).
  2. 3-column nanosecond presentation captures (`period_ns` header + `request present ready` rows).

Usage:
  python3 tools/k90auto/frame-gaps.py [--hz 120] [--min-ms 50] [--pause-ms MS] [--top 10]
                                      [--format auto|k90|latency] [--markdown] [--json] TARGET
"""
import argparse
import collections
import gzip
import json
import math
import re
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import hitch  # noqa: E402
import summary  # noqa: E402

MAX_INT64 = (1 << 63) - 1
TL_V_RE = re.compile(r"tl: v (\d+) ready (\d+) shown (\d+) done (\d+)(?=\s|$)")
TL_ANY_RE = re.compile(r"\btl:\s+(?:fi|l|v)\s+\d+")


def _quantile(ordered, p):
    idx = max(0, min(len(ordered) - 1, math.ceil(p * len(ordered)) - 1))
    return ordered[idx]


def parse_latency_capture(lines):
    """Parse 3-column nanosecond presentation snapshots into (period_ns, [(present_ns, ready_ns|None, id)])."""
    period = None
    windows = []
    first_for_ready = {}
    ready_for_present = {}
    for lineno, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        try:
            cols = [int(tok) for tok in line.split()]
        except ValueError:
            raise ValueError(f"line {lineno}: expected integer nanosecond timestamps") from None
        if len(cols) == 1:
            if not (0 < cols[0] <= MAX_INT64):
                raise ValueError(f"line {lineno}: period must be positive 64-bit integer")
            if period is not None and cols[0] != period:
                raise ValueError(f"line {lineno}: period changed from {period} to {cols[0]}")
            period = cols[0]
            windows.append(set())
            continue
        if period is None:
            raise ValueError(f"line {lineno}: period header missing before timestamps")
        if len(cols) != 3:
            raise ValueError(f"line {lineno}: expected 3 timestamps (request present ready)")
        if not all(0 < t < MAX_INT64 for t in cols):
            continue
        _req, present, ready = cols
        windows[-1].add(present)
        if ready not in first_for_ready or present < first_for_ready[ready]:
            first_for_ready[ready] = present
        if ready > present or (present in ready_for_present and ready_for_present[present] != ready):
            ready_for_present[present] = None
        else:
            ready_for_present[present] = ready

    prev = None
    for cur in windows:
        if prev and prev.isdisjoint(cur):
            raise ValueError("non-overlapping capture windows (frames may have been dropped)")
        prev = cur
    unique_presents = sorted(set(first_for_ready.values()))
    if len(unique_presents) < 2:
        raise ValueError("fewer than two valid frames")
    records = [(t, ready_for_present[t], idx) for idx, t in enumerate(unique_presents)]
    return period, records


def parse_k90_timeline(text, hz=120.0):
    """Extract (period_ns, [(present_ns, ready_ns|None, swap_id)]) from HackiOS `tl:` logs."""
    if not math.isfinite(hz) or hz <= 0:
        raise ValueError("--hz must be finite and positive")
    period_ns = int(round(1e9 / hz))

    ready_candidates = collections.defaultdict(set)
    shown_candidates = collections.defaultdict(set)
    for m in TL_V_RE.finditer(text):
        swap, ready_us, shown_us, done_us = map(int, m.groups())
        ready_candidates[swap].add(ready_us)
        shown_candidates[swap].add((ready_us, shown_us, done_us))

    latch = hitch.latches(text)
    records = []
    if latch:
        ordered = sorted((at_us, swap) for swap, (at_us, _frame) in latch.items())
        for at_us, swap in ordered:
            pres_ns = at_us * 1000
            rset = ready_candidates.get(swap)
            ready_ns = None
            if rset and len(rset) == 1:
                r_us = next(iter(rset))
                if 0 < r_us <= at_us:
                    ready_ns = r_us * 1000
            records.append((pres_ns, ready_ns, swap))
    else:
        # Fallback when only `tl: v` completion records exist without `tl: l`/`tl: fi`.
        for swap, cands in sorted(shown_candidates.items()):
            if len(cands) != 1:
                continue
            r_us, _s_us, done_us = next(iter(cands))
            if done_us > 0:
                ready_ns = r_us * 1000 if 0 < r_us <= done_us else None
                records.append((done_us * 1000, ready_ns, swap))
        records.sort(key=lambda item: item[0])

    # Deduplicate identical presentation timestamps safely.
    dedup = []
    for pres_ns, ready_ns, swap in records:
        if dedup and dedup[-1][0] == pres_ns:
            dedup[-1] = (pres_ns, None, dedup[-1][2])
        else:
            dedup.append((pres_ns, ready_ns, swap))
    if len(dedup) < 2:
        raise ValueError("fewer than two presentation records found in timeline log")
    return period_ns, dedup


def analyze_records(period_ns, records, min_ms=50.0, pause_ms=None, top_n=10):
    """Compute gap distribution, >= 50/100 ms hitch counts, ready-to-present wait, and worst gaps."""
    origin = records[0][0]
    span_ns = records[-1][0] - origin
    if span_ns <= 0:
        raise ValueError("non-positive presentation span")

    all_gaps = []
    for (t0, _r0, _s0), (t1, r1, s1) in zip(records, records[1:]):
        gap_ns = t1 - t0
        if gap_ns <= 0:
            continue
        all_gaps.append({
            "gap_ns": gap_ns,
            "start_ns": t0,
            "end_ns": t1,
            "ready_ns": r1,
            "swap": s1,
        })
    if not all_gaps:
        raise ValueError("no positive frame intervals")

    active = (
        [g for g in all_gaps if g["gap_ns"] < pause_ms * 1_000_000]
        if pause_ms is not None
        else all_gaps
    )
    excluded_pauses = len(all_gaps) - len(active)
    target = active if active else all_gaps

    sorted_ns = sorted(g["gap_ns"] for g in target)
    active_span_s = sum(sorted_ns) / 1e9
    bins = collections.Counter(max(1, round(g / period_ns)) for g in sorted_ns)

    waits_ns = sorted(p - r for p, r, _s in records if r is not None and p >= r)
    wait_stats = None
    if waits_ns:
        wait_stats = {
            "matched": len(waits_ns),
            "total": len(records),
            "median_ms": round(statistics.median(waits_ns) / 1e6, 2),
            "p95_ms": round(_quantile(waits_ns, 0.95) / 1e6, 2),
            "max_ms": round(waits_ns[-1] / 1e6, 2),
        }

    min_ns = min_ms * 1_000_000
    over_min = [g for g in target if g["gap_ns"] >= min_ns]
    worst = []
    for g in sorted(over_min, key=lambda item: -item["gap_ns"])[:top_n]:
        wait_ms = None if g["ready_ns"] is None else round((g["end_ns"] - g["ready_ns"]) / 1e6, 2)
        worst.append({
            "swap": g["swap"],
            "offset_start_ms": round((g["start_ns"] - origin) / 1e6, 2),
            "offset_end_ms": round((g["end_ns"] - origin) / 1e6, 2),
            "gap_ms": round(g["gap_ns"] / 1e6, 2),
            "ready_to_present_ms": wait_ms,
        })

    return {
        "frames": len(records),
        "intervals": len(sorted_ns),
        "excluded_pauses": excluded_pauses,
        "period_ms": round(period_ns / 1e6, 3),
        "span_s": round(active_span_s, 3),
        "fps": round(len(sorted_ns) / active_span_s, 2) if active_span_s > 0 else 0.0,
        "median_ms": round(statistics.median(sorted_ns) / 1e6, 2),
        "p95_ms": round(_quantile(sorted_ns, 0.95) / 1e6, 2),
        "p99_ms": round(_quantile(sorted_ns, 0.99) / 1e6, 2),
        "max_ms": round(sorted_ns[-1] / 1e6, 2),
        "over_50ms": sum(1 for g in sorted_ns if g >= 50_000_000),
        "over_100ms": sum(1 for g in sorted_ns if g >= 100_000_000),
        "over_min_ms": len(over_min),
        "min_ms": min_ms,
        "refresh_bins": {f"{k}x": v for k, v in sorted(bins.items())},
        "ready_to_present": wait_stats,
        "worst_gaps": worst,
    }


def load_input(target, fmt="auto", hz=120.0):
    p = Path(target)
    if not p.exists():
        raise FileNotFoundError(f"path not found: {target}")
    if p.is_dir():
        rd = Path(summary.round_dir(str(p)))
        run_dir = rd / "run"
        text = summary.merged_log(str(run_dir if run_dir.is_dir() else p))
        return parse_k90_timeline(text, hz=hz)
    with p.open("rb") as raw:
        magic = raw.read(2)
        raw.seek(0)
        data = gzip.GzipFile(fileobj=raw).read() if magic == b"\x1f\x8b" else raw.read()
    text = data.decode("utf-8", errors="replace").replace("\x00", "")
    if fmt == "k90" or (fmt == "auto" and TL_ANY_RE.search(text)):
        return parse_k90_timeline(text, hz=hz)
    return parse_latency_capture(text.splitlines())


def format_report(stats, markdown=False):
    if markdown:
        r2p = stats["ready_to_present"]
        r2p_s = f"{r2p['median_ms']:.2f} / {r2p['p95_ms']:.2f} ms" if r2p else "n/a"
        lines = [
            "| frames | fps | median | p95 | p99 | max | >=50ms | >=100ms | ready->present (p50/p95) |",
            "| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            f"| {stats['frames']} | {stats['fps']:.2f} | {stats['median_ms']:.2f} ms | "
            f"{stats['p95_ms']:.2f} ms | {stats['p99_ms']:.2f} ms | {stats['max_ms']:.2f} ms | "
            f"{stats['over_50ms']} | {stats['over_100ms']} | {r2p_s} |",
        ]
        return "\n".join(lines) + "\n"

    lines = [
        f"frames: {stats['frames']} ({stats['intervals']} intervals, {stats['span_s']:.3f} s, {stats['fps']:.2f} fps"
        + (f", {stats['excluded_pauses']} idle pauses excluded" if stats["excluded_pauses"] else "")
        + ")",
        f"gaps (ms): median {stats['median_ms']:.2f}, p95 {stats['p95_ms']:.2f}, "
        f"p99 {stats['p99_ms']:.2f}, max {stats['max_ms']:.2f}",
        f"hitches: >=50ms {stats['over_50ms']}, >=100ms {stats['over_100ms']}"
        + (f", >={stats['min_ms']:g}ms {stats['over_min_ms']}" if stats["min_ms"] not in (50, 100) else ""),
        f"refreshes ({stats['period_ms']:.3f} ms): "
        + ", ".join(f"{k}:{v}" for k, v in stats["refresh_bins"].items()),
    ]
    r2p = stats["ready_to_present"]
    if r2p:
        lines.append(
            f"ready->present: {r2p['matched']}/{r2p['total']} frames, "
            f"median {r2p['median_ms']:.2f} ms, p95 {r2p['p95_ms']:.2f} ms, max {r2p['max_ms']:.2f} ms"
        )
    else:
        lines.append(f"ready->present: 0/{stats['frames']} frames")
    for g in stats["worst_gaps"]:
        w = "unknown" if g["ready_to_present_ms"] is None else f"{g['ready_to_present_ms']:.2f} ms"
        lines.append(
            f"  +{g['offset_start_ms']:.2f}..+{g['offset_end_ms']:.2f} ms: "
            f"gap {g['gap_ms']:.2f} ms, swap {g['swap']}, ready->present {w}"
        )
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", help="round directory, log file, or 3-column latency capture")
    ap.add_argument("--hz", type=float, default=120.0, help="panel refresh rate for k90 logs (default 120)")
    ap.add_argument("--min-ms", type=float, default=50.0, help="minimum gap ms to list in worst_gaps (default 50)")
    ap.add_argument("--pause-ms", type=float, default=None, help="exclude idle pauses >= pause-ms")
    ap.add_argument("--top", type=int, default=10, help="worst gaps to print (default 10)")
    ap.add_argument("--format", choices=("auto", "k90", "latency"), default="auto")
    ap.add_argument("--markdown", action="store_true", help="emit single-row Markdown summary")
    ap.add_argument("--json", action="store_true", dest="as_json", help="emit JSON report")
    args = ap.parse_args(argv)
    if args.min_ms <= 0 or not math.isfinite(args.min_ms):
        ap.error("--min-ms must be finite and positive")
    if args.pause_ms is not None and (args.pause_ms <= 0 or not math.isfinite(args.pause_ms)):
        ap.error("--pause-ms must be finite and positive")
    try:
        period_ns, records = load_input(args.target, fmt=args.format, hz=args.hz)
        stats = analyze_records(period_ns, records, min_ms=args.min_ms, pause_ms=args.pause_ms, top_n=args.top)
    except (OSError, ValueError) as exc:
        sys.exit(f"frame-gaps.py: {exc}")
    if args.as_json:
        print(json.dumps(stats, indent=2, sort_keys=True))
    else:
        sys.stdout.write(format_report(stats, markdown=args.markdown))
    return 0


if __name__ == "__main__":
    sys.exit(main())
