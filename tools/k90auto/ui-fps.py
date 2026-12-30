#!/usr/bin/env python3
"""Measure and summarize 120 Hz UI gesture frame rates on a running K90 iOS device.

Usage:
  Live device capture + analysis (requires running iOS with touch_lat=1):
    python3 tools/k90auto/ui-fps.py [--out DIR] [--scenes desktop,applib,nc,cc]
                                    [--swipe-rounds 3] [--pull-rounds 4] [--pages 2]
                                    [--init-right 0] [--hz 120] [--pause-ms 90]
                                    [--no-shots] [--keep-temp] [--json]

  Offline re-analysis of an existing output directory:
    python3 tools/k90auto/ui-fps.py --analyze DIR [--hz 120] [--pause-ms 90] [--json]
"""
import argparse
import bisect
import collections
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import hitch  # noqa: E402
import shotraw  # noqa: E402

MAX_ANNSH_BYTES = 119
ALL_SCENES = ("desktop", "applib", "nc", "cc")
SCENE_NAMES = {
    "desktop": "桌面翻页",
    "applib": "App 资源库滚动",
    "nc": "通知栏",
    "cc": "控制中心",
}

P_ANY_RE = re.compile(r"tl: p \d+ \d+ \d+ \d+ at (\d+)")
P_DOWN_RE = re.compile(r"tl: p 1 \d+ \d+ \d+ at (\d+)")
SB_RE = re.compile(r"System shell connected: <BKSystemShellClient: 0x[0-9a-f]+; SpringBoard\.(\d+);")


def anntouch_cmd(steps_text):
    """Build an `/annibale/bin/anntouch ...` line and verify the 119-byte Fastboot limit."""
    cmd = f"/annibale/bin/anntouch {steps_text}".strip()
    if len(cmd.encode("utf-8")) > MAX_ANNSH_BYTES:
        raise ValueError(f"anntouch command exceeds {MAX_ANNSH_BYTES} bytes: {cmd!r}")
    return cmd


def drag(x0, y0, x1, y1, ms):
    """A drag with a sample every 4 ms, as a finger on this 240 Hz panel gives. (anntouch's swipe sends one
    every 8 ms: some refreshes then have no new position and the window server skips them.)"""
    return f"drag {x0:g} {y0:g} {x1:g} {y1:g} {ms} 0 0 4"


def swipe_n_cmds(direction_args, count):
    """Pack repeated identical swipes into <=119-byte anntouch commands."""
    cmds = []
    pair = f"{direction_args} wait 1 {direction_args}"
    for _ in range(count // 2):
        cmds.append(anntouch_cmd(pair))
    if count % 2:
        cmds.append(anntouch_cmd(direction_args))
    return cmds


def build_scene_spec(scene, swipe_rounds=3, pull_rounds=4, pages=2, no_shots=False):
    """Return setup, measurement steps, cleanup, labels, and expected period count for SCENE."""
    if scene == "desktop":
        step = anntouch_cmd(f"{drag(.85, .55, .15, .55, 400)} wait 1.2 {drag(.15, .55, .85, .55, 400)}")
        steps = [{"cmds": [(step, 1.2)], "shot": None} for _ in range(swipe_rounds)]
        return {
            "setup": [],
            "steps": steps,
            "cleanup": [],
            "labels": ["left", "right"] * swipe_rounds,
            "expected_periods": swipe_rounds * 2,
        }
    if scene == "applib":
        setup = swipe_n_cmds("swipe 0.85 0.55 0.15 0.55 250", pages)
        up = anntouch_cmd(drag(.5, .78, .5, .25, 450))
        down = anntouch_cmd(drag(.5, .35, .5, .75, 450))
        both = anntouch_cmd(f"{drag(.5, .78, .5, .25, 450)} wait 1.2 {drag(.5, .35, .5, .75, 450)}")
        steps = []
        for idx in range(swipe_rounds):
            if idx == 0 and not no_shots:
                steps.append({"cmds": [(up, 0.8)], "shot": "applib-scrolled.png"})
                steps.append({"cmds": [(down, 1.2)], "shot": None})
            else:
                steps.append({"cmds": [(both, 1.2)], "shot": None})
        return {
            "setup": setup,
            "setup_shot": None if no_shots else "applib-before.png",
            "steps": steps,
            "cleanup": [anntouch_cmd("swipe 0.5 0.995 0.5 0.55 200")],
            "labels": ["up", "down"] * swipe_rounds,
            "expected_periods": swipe_rounds * 2,
        }
    if scene in ("nc", "cc"):
        pull = anntouch_cmd(drag(.3, .005, .3, .75, 450) if scene == "nc" else drag(.9, .005, .9, .70, 450))
        close = anntouch_cmd(drag(.5, .995, .5, .45, 250))
        steps = []
        for idx in range(pull_rounds):
            steps.append({"cmds": [(pull, 0.8)], "shot": f"{scene}.png" if idx == 0 and not no_shots else None})
            steps.append({"cmds": [(close, 0.8)], "shot": None})
        return {
            "setup": [],
            "steps": steps,
            "cleanup": [],
            "labels": ["pull", "close"] * pull_rounds,
            "expected_periods": pull_rounds * 2,
        }
    raise ValueError(f"unknown scene: {scene}")


def filter_touch_log(text, t0):
    """Drop `tl: p` touch lines at or before `t0` while keeping all other timeline lines."""
    out = []
    for line in text.splitlines(keepends=True):
        match = P_ANY_RE.search(line)
        if match and int(match.group(1)) <= t0:
            continue
        out.append(line)
    return "".join(out)


def _summarize_beats(beats_list, beat_us):
    if not beats_list:
        return None
    ordered = sorted(beats_list)
    total = len(ordered)
    seconds = sum(ordered) * beat_us / 1e6
    one = ordered.count(1)
    two = ordered.count(2)
    q = lambda p: ordered[math.ceil(p * total) - 1] * beat_us / 1e3
    return {
        "intervals": total,
        "seconds": round(seconds, 3),
        "fps": round(total / seconds, 1),
        "one_beat_pct": round(100.0 * one / total, 1),
        "two_beat_pct": round(100.0 * two / total, 1),
        "three_plus_pct": round(100.0 * (total - one - two) / total, 1),
        "p50_ms": round(q(0.50), 2),
        "p95_ms": round(q(0.95), 2),
        "p99_ms": round(q(0.99), 2),
        "max_ms": round(q(1.00), 2),
        "over_25ms": sum(b * beat_us >= 25_000 for b in ordered),
        "over_50ms": sum(b * beat_us >= 50_000 for b in ordered),
        "over_90ms": sum(b * beat_us >= 90_000 for b in ordered),
    }


def _swap_phases(text):
    phases = collections.defaultdict(set)
    for m in re.finditer(r"tl: ([bs]) (\d+) (\d+) \d+ backboardd at (\d+)(?=\s|$)", text):
        phases[m[1], int(m[2])].add((int(m[3]), int(m[4])))
    return phases


def _touch_windows(phases, periods, latch, labels):
    """Count swaps begun and latched during each contact, including the wait before the first."""
    ordered = sorted((at, n) for n, (at, _) in latch.items())
    times = [at for at, _ in ordered]
    windows = []
    for i, (start, end, _) in enumerate(periods):
        seen = ordered[bisect.bisect_left(times, start):bisect.bisect_right(times, end)]
        gaps = sum(b != ((a + 1) & 0xffffffff) for (_, a), (_, b) in zip(seen, seen[1:]))
        unmatched = 0
        fresh = []
        for at, swap in seen:
            begin, finish = phases["b", swap], phases["s", swap]
            if len(begin) != 1 or len(finish) != 1:
                unmatched += 1
                continue
            (pid, b), = begin
            (owner, s), = finish
            if pid != owner or not b <= s <= at:
                unmatched += 1
            elif start <= b:
                fresh.append(at - start)
        # Without continuous coverage even the order of the first two swaps is uncertain.
        complete = bool(seen) and not (gaps or unmatched) and end > start
        windows.append({
            "label": labels[i] if i < len(labels) else "", "duration_us": end - start,
            "latches": len(seen), "gaps": gaps, "unmatched": unmatched,
            "swaps": len(fresh) if complete else None,
            "first_us": fresh[0] if complete and fresh else None,
            "second_us": fresh[1] if complete and len(fresh) >= 2 else None,
        })
    return windows


def _collect_animation_beats(latch, periods, label_list, hz, pause_ms):
    beat_us = 1e6 / hz
    pause_us = pause_ms * 1000.0
    latches = sorted((t, n, fr) for n, (t, fr) in latch.items())
    latch_t = [item[0] for item in latches]

    groups = collections.defaultdict(lambda: {"post": [], "full": []})
    for idx, (start, end, _moved) in enumerate(periods):
        win_end = periods[idx + 1][0] if idx + 1 < len(periods) else start + 2_000_000
        lo = bisect.bisect_left(latch_t, start)
        hi = bisect.bisect_left(latch_t, win_end)
        tag = label_list[idx] if idx < len(label_list) else None
        for t, n, fr in latches[lo:hi]:
            if n - 1 not in latch:
                continue
            t_prev, fr_prev = latch[n - 1]
            if t_prev < start:
                continue
            delta = (fr - fr_prev) & 0xFFFFFFFF
            obs = t - t_prev
            if delta == 0 or abs(delta * beat_us - obs) > beat_us + obs * 0.01:
                continue
            if delta * beat_us >= pause_us:
                if t_prev >= end:
                    break
                continue
            groups["all"]["full"].append(delta)
            if tag:
                groups[tag]["full"].append(delta)
            if t_prev >= end:
                groups["all"]["post"].append(delta)
                if tag:
                    groups[tag]["post"].append(delta)
    return {
        key: {
            "post_release": _summarize_beats(val["post"], beat_us),
            "touch_anim": _summarize_beats(val["full"], beat_us),
        }
        for key, val in groups.items()
    }


def analyze_scene(text, labels=None, hz=120.0, pause_ms=90.0, expected_periods=None):
    """Compute moving-finger (`hitch.py`) and post-release animation metrics for one scene log."""
    beat_us = 1e6 / hz
    periods, rows, first_latch = hitch.analyze(text, moving=True, hz=hz)
    label_list = list(labels) if labels else []
    selected = list(range(min(len(label_list), len(periods)) if label_list else len(periods)))
    rows = [r for r in rows if r["period"] in selected]
    measured = [periods[i] for i in selected]
    observed, refreshes = hitch.latch_times(text)
    latch = refreshes or observed
    phases = _swap_phases(text)
    windows = _touch_windows(phases, measured, latch, label_list)

    def moving_stats(subset_periods, subset_rows):
        stats = _summarize_beats([r["beats"] for r in subset_rows], beat_us)
        times = sorted(first_latch[p] for p in subset_periods if p in first_latch)
        p50_touch = round(times[math.ceil(len(times) / 2) - 1] / 1e3, 2) if times else None
        duration = sum(windows[p]["duration_us"] for p in subset_periods)
        counts = [windows[p]["swaps"] for p in subset_periods]
        swaps = sum(counts) if counts and None not in counts else None
        return {
            "moving": stats,
            "touch_window": {
                "duration_us": duration, "swaps": swaps,
                "fps": round(1e6 * swaps / duration, 2) if swaps is not None else None,
            },
            "touch_to_latch_p50_ms": p50_touch,
            "matched_periods": len(times),
            "total_periods": len(subset_periods),
        }

    anim = _collect_animation_beats(latch, measured, label_list, hz, pause_ms)
    subgroups = collections.OrderedDict()
    subgroups["all"] = {**moving_stats(selected, rows), **anim.get("all", {"post_release": None, "touch_anim": None})}
    for name in dict.fromkeys(label_list):
        group_idx = [i for i in selected if label_list[i] == name]
        group_rows = [r for r in rows if r["period"] in group_idx]
        subgroups[name] = {
            **moving_stats(group_idx, group_rows),
            **anim.get(name, {"post_release": None, "touch_anim": None}),
        }

    long_rows = [r for r in rows if r["beats"] >= 3]
    causes = collections.Counter(
        ("+".join(k for k in "PGC" if r[k] > beat_us) or "none over a beat")
        if r["P"] is not None
        else "phase records missing"
        for r in long_rows
    )
    others = sum((r["others"] for r in long_rows), collections.Counter())
    top_long = [
        {
            "swap": r["n"],
            "at_s": round(r["t0"] / 1e6, 2),
            "beats": r["beats"],
            "P_ms": round(r["P"] / 1e3, 1) if r["P"] is not None else None,
            "G_ms": round(r["G"] / 1e3, 1) if r["G"] is not None else None,
            "C_ms": round(r["C"] / 1e3, 1) if r["C"] is not None else None,
            "subs": r["subs"],
            "label": label_list[r["period"]] if r["period"] < len(label_list) else "",
            "others": dict(r["others"]),
        }
        for r in sorted(long_rows, key=lambda x: -x["beats"])[:6]
    ]

    sb_pids = sorted(set(SB_RE.findall(text)))
    gpu_stopped = "submissions closed" in text
    insufficient = expected_periods is not None and len(periods) < expected_periods
    return {
        "periods": len(periods),
        "expected_periods": expected_periods,
        "insufficient": insufficient,
        "gpu_stopped": gpu_stopped,
        "springboard_pids": sb_pids,
        "touch_clock": "frame_info" if refreshes else "ctl_flush",
        "touch_windows": windows,
        "ctl_flush_windows": _touch_windows(phases, measured, observed, label_list) if refreshes else None,
        "subgroups": subgroups,
        "long_causes": dict(causes.most_common()),
        "long_other_gpu_clients": dict(others.most_common(6)),
        "top_long": top_long,
    }


def _fastboot_raw(*args, timeout=20):
    proc = subprocess.run(["fastboot", "-s", "xnuloader", *args], capture_output=True, text=True, timeout=timeout)
    output = proc.stdout + proc.stderr
    return (proc.returncode == 0 and "FAILED" not in output), output


def _check_device_running():
    ok_p, out_p = _fastboot_raw("getvar", "product", timeout=8)
    ok_r, out_r = _fastboot_raw("getvar", "result", timeout=8)
    if not ok_p or "xnuloader" not in out_p:
        raise RuntimeError(f"xnuloader not ready: {out_p.strip()}")
    if not ok_r or "running" not in out_r:
        raise RuntimeError(f"device is not in running state: {out_r.strip()}")


def _run_rsh(cmd):
    proc = subprocess.run(
        [sys.executable, str(HERE / "rsh.py"), "-", cmd],
        cwd=WORKSPACE,
        capture_output=True,
        text=True,
        timeout=40,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"rsh failed ({proc.returncode}) for {cmd!r}: {proc.stdout}{proc.stderr}")


def _pull_log(dest_path):
    ok_o, out_o = _fastboot_raw("oem", "log", timeout=15)
    if not ok_o:
        raise RuntimeError(f"fastboot oem log failed: {out_o.strip()}")
    ok_g, out_g = _fastboot_raw("get_staged", str(dest_path), timeout=30)
    if not ok_g:
        raise RuntimeError(f"fastboot get_staged failed: {out_g.strip()}")
    text = dest_path.read_bytes().decode("utf-8", "replace")
    times = [int(m.group(1)) for m in P_ANY_RE.finditer(text)]
    return text, max(times) if times else 0


def _capture_png(shots_dir, filename):
    raw = shots_dir / f"{filename}.raw"
    png = shots_dir / filename
    if not shotraw.capture(raw, _fastboot_raw):
        raw.unlink(missing_ok=True)
        raw.with_name(raw.name + ".json").unlink(missing_ok=True)
        raise RuntimeError(f"screenshot capture failed: {filename}")
    try:
        shotraw.to_png(raw, png)
    finally:
        raw.unlink(missing_ok=True)
        raw.with_name(raw.name + ".json").unlink(missing_ok=True)
    return png


def capture_live(out_dir, scenes, swipe_rounds, pull_rounds, pages, init_right, no_shots):
    """Run requested scenes on the connected device and save sliced logs + meta.json."""
    _check_device_running()
    shots_dir = out_dir / "shots"
    shots_dir.mkdir(parents=True, exist_ok=True)
    for cmd in swipe_n_cmds("swipe 0.15 0.55 0.85 0.55 250", init_right):
        _run_rsh(cmd)
        time.sleep(0.8)

    meta = {"hz": None, "scenes": []}
    for scene in scenes:
        spec = build_scene_spec(scene, swipe_rounds=swipe_rounds, pull_rounds=pull_rounds, pages=pages, no_shots=no_shots)
        scene_dir = out_dir / scene
        (scene_dir / "run").mkdir(parents=True, exist_ok=True)
        for cmd in spec["setup"]:
            _run_rsh(cmd)
            time.sleep(0.8)
        if spec.get("setup_shot"):
            time.sleep(0.8)
            _capture_png(shots_dir, spec["setup_shot"])
        _, t0 = _pull_log(scene_dir / "pre.log")
        for step in spec["steps"]:
            for cmd, wait_s in step["cmds"]:
                _run_rsh(cmd)
                if wait_s > 0:
                    time.sleep(wait_s)
            if step["shot"]:
                _capture_png(shots_dir, step["shot"])
        raw_text, _ = _pull_log(scene_dir / "raw.log")
        for cmd in spec["cleanup"]:
            _run_rsh(cmd)
            time.sleep(0.8)
        s000 = scene_dir / "run" / "s000.log"
        s000.write_text(filter_touch_log(raw_text, t0), encoding="utf-8")
        meta["scenes"].append(
            {
                "name": scene,
                "t0": t0,
                "labels": spec["labels"],
                "expected_periods": spec["expected_periods"],
            }
        )
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    return meta


def format_markdown_report(results):
    lines = [
        "| 场景 | 子项 | 跟手 FPS | 单拍占比 | p50 / p95 / max (ms) | 25 / 50 ms+ | 首帧 p50 (ms) | 松手动画 FPS | 跟手+松手 FPS |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for scene, res in results.items():
        title = SCENE_NAMES.get(scene, scene)
        for sub, data in res["subgroups"].items():
            mv = data["moving"] or {}
            pr = data["post_release"] or {}
            ta = data["touch_anim"] or {}
            mv_fps = f"{mv['fps']:.1f}" if mv else "n/a"
            one = f"{mv['one_beat_pct']:.1f}%" if mv else "n/a"
            p_str = f"{mv['p50_ms']:.2f} / {mv['p95_ms']:.2f} / {mv['max_ms']:.2f}" if mv else "n/a"
            c_str = f"{mv['over_25ms']} / {mv['over_50ms']}" if mv else "n/a"
            t2l = f"{data['touch_to_latch_p50_ms']:.2f}" if data["touch_to_latch_p50_ms"] is not None else "n/a"
            pr_fps = f"{pr['fps']:.1f}" if pr else "n/a"
            ta_fps = f"{ta['fps']:.1f}" if ta else "n/a"
            row_title = title if sub == "all" else f"└ {sub}"
            lines.append(f"| {row_title} | {sub} | {mv_fps} | {one} | {p_str} | {c_str} | {t2l} | {pr_fps} | {ta_fps} |")
    lines.append("")
    for scene, res in results.items():
        status = []
        if res["insufficient"]:
            status.append(f"样本不足 ({res['periods']}/{res['expected_periods']})")
        else:
            status.append(f"样本 {res['periods']} 段")
        if res["gpu_stopped"]:
            status.append("GPU_STOPPED")
        if len(res["springboard_pids"]) > 1:
            status.append(f"SpringBoard_RESTART({res['springboard_pids']})")
        cause_str = f"3+拍归因={res['long_causes']}" if res["long_causes"] else "无 3+ 拍卡顿"
        other_str = f", 并发GPU={res['long_other_gpu_clients']}" if res["long_other_gpu_clients"] else ""
        lines.append(f"- {SCENE_NAMES.get(scene, scene)} ({scene}): {', '.join(status)}; {cause_str}{other_str}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--analyze", type=Path, help="re-analyze an existing ui-fps output directory offline")
    ap.add_argument("--out", type=Path, help="save logs and screenshots to DIR (defaults to a temp dir)")
    ap.add_argument("--scenes", default=",".join(ALL_SCENES), help="comma-separated subset of desktop,applib,nc,cc")
    ap.add_argument("--swipe-rounds", type=int, default=3, help="desktop/applib up-down or left-right round pairs")
    ap.add_argument("--pull-rounds", type=int, default=4, help="nc/cc pull-and-close round pairs")
    ap.add_argument("--pages", type=int, default=2, help="left swipes from home page 1 to reach App Library")
    ap.add_argument("--init-right", type=int, default=0, help="initial right swipes to return to home page 1")
    ap.add_argument("--hz", type=float, default=120.0, help="display refresh rate in Hz (default 120)")
    ap.add_argument("--pause-ms", type=float, default=90.0, help="idle gap threshold ending post-release animation")
    ap.add_argument("--no-shots", action="store_true", help="skip verification screenshots during live capture")
    ap.add_argument("--keep-temp", action="store_true", help="keep auto-created temporary directory")
    ap.add_argument("--json", action="store_true", dest="as_json", help="print structured JSON summary")
    args = ap.parse_args()

    if not math.isfinite(args.hz) or args.hz <= 0:
        ap.error("--hz must be positive and finite")
    scenes = [s.strip() for s in args.scenes.split(",") if s.strip()]
    for s in scenes:
        if s not in ALL_SCENES:
            ap.error(f"unknown scene {s!r}; expected {', '.join(ALL_SCENES)}")

    temp_dir = None
    work_dir = args.analyze or args.out
    if work_dir is None:
        temp_dir = Path(tempfile.mkdtemp(prefix="k90-ui-fps-"))
        work_dir = temp_dir

    try:
        if args.analyze:
            meta = json.loads((work_dir / "meta.json").read_text(encoding="utf-8"))
        else:
            meta = capture_live(
                work_dir,
                scenes,
                swipe_rounds=args.swipe_rounds,
                pull_rounds=args.pull_rounds,
                pages=args.pages,
                init_right=args.init_right,
                no_shots=args.no_shots,
            )

        results = collections.OrderedDict()
        for entry in meta["scenes"]:
            name = entry["name"]
            log_text = (work_dir / name / "run" / "s000.log").read_text(encoding="utf-8", errors="replace")
            results[name] = analyze_scene(
                log_text,
                labels=entry.get("labels"),
                hz=args.hz,
                pause_ms=args.pause_ms,
                expected_periods=entry.get("expected_periods"),
            )

        if args.as_json:
            print(json.dumps({"hz": args.hz, "pause_ms": args.pause_ms, "scenes": results}, indent=2, ensure_ascii=False))
        else:
            print(format_markdown_report(results))
    finally:
        if temp_dir is not None and not args.keep_temp:
            shutil.rmtree(temp_dir, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
