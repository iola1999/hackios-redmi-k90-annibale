#!/usr/bin/env python3
"""Report hardware-latch intervals during finger movement (requires touch_lat=1).

With frame info on (fb_frameinfo=1), a latch is the refresh that took the frame, as the kernel
computed it from the panel's tear-check counter (tl: fi). Without it, a latch is the moment the
kernel saw the flush taken and INTF_FRAME_COUNT read then; that counter steps some 4.9 ms after the
panel takes a frame, so a pair of single refreshes can read as 0 and 2.

Both latches must fall inside the same completed finger-down period. By default,
any coordinate change by that finger between the latches qualifies, including a
reversal that ends at its starting position. --all also includes stationary
intervals while the finger is down. Post-release animations need their own window.

--labels names the periods in touch-down order, e.g. 6:page-fast,6:page-slow.
Periods after the last label are omitted. Overlapping contacts count each interval
once, under the first period that qualifies. --hz sets the panel rate used to
convert INTF_FRAME_COUNT deltas to time (default 120; verify the rate for the run).

P is the time from the previous SwapEnd's estimated return to this SwapEnd, G is
GPU time as estimated by frame-split.py, and C is the panel copy. A missing phase
record leaves attribution unavailable without discarding display timing.
"""
import argparse
import bisect
import collections
import math
import os
import re
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import summary


def touch_periods(text):
    touches = sorted({(int(m.group(5)), int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)))
                      for m in re.finditer(r'tl: p (\d+) (\d+) (\d+) (\d+) at (\d+)', text)})
    periods, down = [], {}
    for at, typ, finger, x, y in touches:
        if typ == 1:
            down[finger] = (at, (x, y), [])
        elif typ == 2 and finger in down:
            start, position, moved = down[finger]
            if position != (x, y):
                moved.append(at)
                down[finger] = (start, (x, y), moved)
        elif typ == 3 and finger in down:
            start, _, moved = down.pop(finger)
            periods.append((start, at, moved))
    return sorted(periods, key=lambda p: p[0])


def latch_times(text):
    """Return CTL_FLUSH observations and any matching FrameInfo refresh estimates by swap."""
    seen = {int(m[1]): (int(m[2]), int(m[3]))
            for m in re.finditer(r'tl: l (\d+) at (\d+) frame (\d+) source ctl_flush(?:\s|$)', text)}
    taken = {int(m[1]): (int(m[2]), int(m[3])) for m in re.finditer(
        r'tl: fi (\d+) taken (\d+) shown \d+ requested \d+ pulse \d+ period (\d+) at \d+', text)}
    taken = sorted((at, n, period / 1e3) for n, (at, period) in taken.items() if n in seen and at and period)
    if not taken:
        return seen, {}
    result, refresh, last = {}, 0, taken[0][0]
    for at, n, period in taken:
        refresh += round((at - last) / period)
        last = at
        result[n] = (at, refresh)
    return seen, result


def latches(text):
    """{swap: (time in us, refresh number)} of the frames the panel took."""
    observed, refreshes = latch_times(text)
    return refreshes or observed


def source_spans(text, shown):
    spans = collections.defaultdict(set)
    rows = collections.defaultdict(set)
    for match in re.finditer(r'tl: src (\d+) begin (\d+) end (\d+) layers (\d+)(?=\s|$)([^\r\n]*)', text):
        swap, begin, end, layers = map(int, match.groups()[:4])
        spans[swap].add((begin, end, layers))
        suffix = match[5].strip()
        if suffix:
            detail = re.match(r'dirty (\d+) draw (\d+) mode (unchanged|inline|helper|dpu) band (\d+)(?:\s|$)', suffix)
            rows[swap].add(detail.groups() if detail else None)
    result = {}
    split = {}
    for swap, candidates in spans.items():
        if swap not in shown or len(candidates) != 1:
            continue
        begin, end, layers = next(iter(candidates))
        ready, start, done = shown[swap]
        if ready <= start <= begin <= end <= done and layers <= 15:
            result[swap] = (begin - start, end - begin, done - end, layers)
            if layers == 1 and len(rows[swap]) == 1 and None not in rows[swap]:
                dirty, draw, mode, band = next(iter(rows[swap]))
                dirty, draw, band = int(dirty), int(draw), int(band)
                other = end - begin - dirty - draw
                if other >= 0 and (mode != 'unchanged' or draw == band == 0):
                    split[swap] = (dirty, draw, other, mode, band)
    return result, split


def analyze(text, moving=True, hz=120):
    beat = 1e6 / hz
    swaps = {int(m.group(1)): int(m.group(2)) for m in re.finditer(r'tl: s (\d+) \d+ \d+ \S+ at (\d+)', text)}
    begins = collections.defaultdict(set)
    for match in re.finditer(r'tl: b (\d+) \d+ \d+ backboardd at (\d+)(?=\s|$)', text):
        begins[int(match[1])].add(int(match[2]))
    completions = collections.defaultdict(set)
    for match in re.finditer(r'tl: v (\d+) ready (\d+) shown (\d+) done (\d+)(?=\s|$)', text):
        swap, ready, start, done = map(int, match.groups())
        completions[swap].add((ready, start, done))
    shown = {swap: next(iter(records)) for swap, records in completions.items() if len(records) == 1}
    source, split = source_spans(text, shown)
    latch = latches(text)
    subs = sorted({(int(m.group(3)), m.group(2), int(m.group(4)))
                   for m in re.finditer(r'tl: Q (\d+) (\S+) at (\d+): \d+ buffers, \d+ big, (\d+) words', text)})
    sub_t = [s[0] for s in subs]
    periods = touch_periods(text)
    ordered = sorted((t, n) for n, (t, _) in latch.items())
    latch_t = [t for t, _ in ordered]

    rows = {}
    first_latch = {}
    for period, (start, end, moved) in enumerate(periods):
        lo = bisect.bisect_left(latch_t, start)
        hi = bisect.bisect_right(latch_t, end)
        for t, n in ordered[lo:hi]:
            if n in swaps and start <= swaps[n] <= t:
                first_latch.setdefault(period, t - start)
            if n in rows or n - 1 not in latch:
                continue
            t0, frame0 = latch[n - 1]
            if not start <= t0 < t:
                continue
            if moving:
                i = bisect.bisect_right(moved, t0)
                if i == len(moved) or moved[i] > t:
                    continue
            delta = (latch[n][1] - frame0) & 0xffffffff
            observed = t - t0
            # Allow one beat of latch-observation error and 1% difference from the nominal rate.
            if delta == 0 or abs(delta * beat - observed) > beat + observed * 0.01:
                continue
            row = rows[n] = dict(n=n, t0=t0, t=t, beats=delta, period=period, P=None, G=None, C=None, subs=None)
            if n - 1 in shown and len(begins.get(n, ())) == 1:
                begin = next(iter(begins[n]))
                if n in swaps and begin <= swaps[n] <= t:
                    row['before_begin_us'] = max(0, min(t, begin) - max(t0, shown[n - 1][2]))
            if n in source:
                row['source_span'] = source[n]
            if n in split:
                row['row_split'] = split[n]
            row['others'] = collections.Counter(s[1] for s in subs[bisect.bisect_right(sub_t, t0):bisect.bisect_right(sub_t, t)]
                                                 if s[1] != 'backboardd')
            if n in swaps and n - 1 in swaps and n in shown and n - 1 in shown:
                ready, copy_at, done = shown[n]
                returned = max(swaps[n - 1], shown[n - 2][2]) if n - 2 in shown else swaps[n - 1]
                k0, k1 = bisect.bisect_right(sub_t, returned), bisect.bisect_right(sub_t, swaps[n])
                mine = [s for s in subs[k0:k1] if s[1] == 'backboardd']
                first = mine[0][0] if mine else swaps[n]
                row.update(P=swaps[n] - returned, G=ready - max(first, shown[n - 1][0]), C=done - copy_at,
                           subs=len(mine))
    return periods, list(rows.values()), first_latch


def table(name, rows, first_latch, periods, beat):
    if rows:
        beats = sorted(r['beats'] for r in rows)
        total = len(beats)
        seconds = sum(beats) * beat / 1e6
        one = beats.count(1)
        two = beats.count(2)
        quantile = lambda p: beats[math.ceil(p * total) - 1] * beat / 1e3
        count = lambda ms: sum(b * beat >= ms * 1e3 for b in beats)
        print(f'{name:16s} {total:5d} intervals {seconds:5.1f} s  {total / seconds:5.1f} fps  '
              f'1 beat {100 * one / total:5.1f}%  2 {100 * two / total:5.1f}%  '
              f'3+ {100 * (total - one - two) / total:5.1f}%  '
              f'p50/p95/p99/max {quantile(.50):.2f}/{quantile(.95):.2f}/{quantile(.99):.2f}/{quantile(1):.2f} ms  '
              f'25/50/90 ms+ {count(25)}/{count(50)}/{count(90)}')
    else:
        print(f'{name}: no display intervals')
    times = sorted(first_latch[p] for p in periods if p in first_latch)
    latency = f'{times[math.ceil(len(times) / 2) - 1] / 1e3:.2f} ms' if times else 'n/a'
    print(f'  touch-down to first latch of a new swap (observed) p50 {latency} ({len(times)}/{len(periods)} periods)')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('rounds', nargs='+')
    parser.add_argument('--all', action='store_true', dest='include_holds')
    parser.add_argument('--labels')
    parser.add_argument('--top', type=int, default=12)
    parser.add_argument('--hz', type=float, default=120)
    args = parser.parse_args()
    if not math.isfinite(args.hz) or args.hz <= 0:
        parser.error('--hz must be positive and finite')
    beat = 1e6 / args.hz
    labels = []
    if args.labels:
        try:
            for part in args.labels.split(','):
                count, name = part.split(':', 1)
                if int(count) <= 0 or not name:
                    raise ValueError
                labels.extend([name] * int(count))
        except ValueError:
            parser.error('--labels expects positive counts and names (e.g. 6:page-fast,6:page-slow)')
    for round_arg in args.rounds:
        text = summary.merged_log(summary.round_dir(round_arg) + '/run')
        periods, rows, first_latch = analyze(text, not args.include_holds, args.hz)
        print(f'{os.path.basename(round_arg.rstrip("/"))}: {len(periods)} complete finger-down periods, '
              f'{sum(b - a for a, b, _ in periods) / 1e6:.1f} s; {args.hz:g} Hz; '
              f'intervals {"under a finger" if args.include_holds else "with finger movement"}')
        selected = range(min(len(labels), len(periods)) if labels else len(periods))
        rows = [r for r in rows if r['period'] in selected]
        table('all', rows, first_latch, selected, beat)
        for name in dict.fromkeys(labels):
            group = [i for i in selected if labels[i] == name]
            table(name, [r for r in rows if r['period'] in group], first_latch, group, beat)
        if any('source_span' in r for r in rows):
            for label, group in [('one beat', [r for r in rows if r['beats'] == 1]),
                                 ('three or more beats', [r for r in rows if r['beats'] >= 3])]:
                spans = [r['source_span'] for r in group if 'source_span' in r]
                print(f'  source timing for {label}: {len(spans)}/{len(group)} intervals')
                for mask in sorted({span[3] for span in spans}):
                    matching = [span for span in spans if span[3] == mask]
                    fields = ' / '.join(f'{statistics.median(phase) / 1e3:.2f}' for phase in zip(*(span[:3] for span in matching)))
                    print(f'    layers {mask:#x}, {len(matching)} intervals: pre-source / source / submit {fields} ms')
                if any('row_split' in r for r in rows):
                    for scene in dict.fromkeys(labels[r['period']] if labels else 'all' for r in group):
                        selected_rows = [r for r in group if not labels or labels[r['period']] == scene]
                        parts = [r['row_split'] for r in selected_rows if 'row_split' in r]
                        counts = collections.Counter(p[3] for p in parts)
                        print(f'    {scene}: RGB rows {len(parts)}/{len(selected_rows)}; {dict(counts)}')
                        for mode in sorted(counts):
                            fields = zip(*(p[:3] + (p[4],) for p in parts if p[3] == mode))
                            dirty, draw, other, band = map(statistics.median, fields)
                            print(f'      {mode}: dirtyBand / row draw / other {dirty / 1000:.3f} / '
                                  f'{draw / 1000:.3f} / {other / 1000:.3f} ms; candidate band {band:g} rows')
        long = [r for r in rows if r['beats'] >= 3]
        stalls = [r for r in rows if r['beats'] * beat >= 100000]
        measured = [r['before_begin_us'] for r in stalls if 'before_begin_us' in r]
        if measured:
            print(f'  intervals >=100 ms: previous copy done to next SwapBegin within latch window '
                  f'{statistics.median(measured) / 1000:.2f} ms median ({len(measured)}/{len(stalls)} matched)')
        cause = collections.Counter(
            ('+'.join(k for k in 'PGC' if r[k] > beat) or 'none over a beat') if r['P'] is not None
            else 'phase records missing' for r in long)
        print('  3+ beat intervals by what was over a beat:', dict(cause.most_common()))
        others = sum((r['others'] for r in long), collections.Counter())
        print(f'  {sum(1 for r in long if r["others"])} of {len(long)} had other programs submit to the GPU:', dict(others.most_common(6)))
        for r in sorted(long, key=lambda r: -r['beats'])[:args.top]:
            label = labels[r['period']] if labels else ''
            phase = 'phase records missing' if r['P'] is None else (
                f"P {r['P'] / 1e3:7.1f} G {r['G'] / 1e3:6.1f} C {r['C'] / 1e3:5.1f} ms  {r['subs']} subs")
            print(f"    swap {r['n']:6d} at {r['t0'] / 1e6:8.2f} s {r['beats']:3d} beats  {phase}  {label:14s} {dict(r['others'])}")


if __name__ == '__main__':
    main()
