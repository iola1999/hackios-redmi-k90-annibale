#!/usr/bin/env python3
"""Capture or analyze RWREC003 framebuffer recordings, correlate tl: logs, and stitch filmstrips.

Usage:
  Live capture:
    python3 tools/k90auto/fb_filmstrip.py --arm 4 --cmd $'open com.apple.Preferences\\nsleep 1500' --out-dir out/rec-prefs
  Compare live USB screenshots with recorded scanout frames:
    python3 tools/k90auto/fb_filmstrip.py --arm 4 --scanout --usb-shots 8 --out-dir out/rec-scanout
  Offline analysis:
    python3 tools/k90auto/fb_filmstrip.py --recording out/rec-prefs/recording.bin --log out/rec-prefs/loader.log --out-dir out/rec-prefs
  Inspect layer changes and the latest non-streaming recording log without matching them to pixels:
    python3 tools/k90auto/fb_filmstrip.py --log out/rec-prefs/loader.log --out-dir out/rec-prefs
"""
import argparse
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import time

import numpy as np
from PIL import Image, ImageDraw

import hitch
import shotraw
from screenrec import fastboot

HERE = Path(__file__).resolve().parent
RSH = HERE / "rsh.py"

RE_TL_REC = re.compile(
    r"tl: rec (\d+) swap (\d+) us (\d+) buf (-?\d+) drew (\d+) "
    r"set (0x[0-9a-fA-F]+) clr (0x[0-9a-fA-F]+) sids ([\d,]+) "
    r"band (-?\d+)\.\.(-?\d+) bseq (\d+)->(\d+) all ([01])\b"
)
RE_REC_MASKS = re.compile(
    r"resolved=(?P<resolved>0x[\da-fA-F]) en=(?P<en>0x[\da-fA-F]) "
    r"empty_src=(?P<empty_src>0x[\da-fA-F]) empty_dst=(?P<empty_dst>0x[\da-fA-F])"
    r"(?: direct=(?P<direct>[01]) fmt=(?P<fmt>0x[\da-fA-F]{8}))?"
)
RE_LATCH = re.compile(r"tl: l (\d+) at (\d+) frame (\d+) source ctl_flush(?:\s|$)")
RE_TL_SWAP = re.compile(r"tl: s (\d+) (\d+) (\d+) (\S+) at (\d+)")
RE_SHOWN = re.compile(r"tl: v (\d+) ready (\d+) shown (\d+) done (\d+)(?=\s|$)")
RE_LAYER_CHANGE = re.compile(
    r"\bswap #(?P<shown>\d+): surfaces in layers (?P<layers>0x[0-9a-fA-F]+) now "
    r"\((?P<previous>0x[0-9a-fA-F]+) before\): (?P<sids>\d+ \d+ \d+ \d+)(?=\s|$)"
    r"(?: swap_id=(?P<swap_id>\d+) set=(?P<set>0x[0-9a-fA-F]+) clr=(?P<clr>0x[0-9a-fA-F]+) "
    r"direct=(?P<direct>[01]) drew=(?P<drew>[01]) black=(?P<black>[01])\b)?"
)
RE_GPU_ERR = re.compile(
    r"(command buffer failed: .*|the draw failed: .*|"
    r"no page table for GPU address .*|no GPU addresses for a buffer .*|"
    r"AnnibaleGPU: no (?:addresses|handles|memory) .*|"
    r"the GPU driver would not allocate .*|\[Metal\] Failed to allocate .*)"
)


def load_rwrec(path: Path):
    with path.open("rb") as source:
        header = source.read(32)
    if len(header) < 32:
        raise ValueError(f"{path}: truncated header ({len(header)} bytes)")
    magic, w, h, count, oldest, began_ns = struct.unpack("<8sIIIIQ", header)
    if magic != b"RWREC003":
        raise ValueError(f"{path}: unexpected magic {magic!r}")
    if not (0 < w <= 4096 and 0 < h <= 4096):
        raise ValueError(f"{path}: invalid geometry {w}x{h}")
    dtype = np.dtype([("ns", "<u8"), ("rgb", np.uint8, (h, w, 3))])
    count = min(count, (path.stat().st_size - 32) // dtype.itemsize)
    times_s, pics = [], []
    if count:
        frames = np.memmap(path, dtype=dtype, mode="r", offset=32, shape=(count,))
        times_s = (frames["ns"] / 1e9).tolist()
        pics = list(frames["rgb"])
    if 0 < oldest < len(times_s):
        times_s = times_s[oldest:] + times_s[:oldest]
        pics = pics[oldest:] + pics[:oldest]
    return {
        "began_s": began_ns / 1e9,
        "oldest": oldest if oldest < count else 0,
        "width": w,
        "height": h,
        "times_s": times_s,
        "pics": pics,
    }


def slot0_state(tl):
    if not tl or tl.get("set") is None or tl.get("clr") is None:
        return "unknown"
    sids = tl["sids"].split(",")
    if len(sids) != 4 or not all(sids):
        return "incomplete"
    # SwapSetLayer(NULL) marks the slot in both masks. An omitted slot has neither bit.
    state = int(tl["set"], 16) & 1, int(tl["clr"], 16) & 1, int(sids[0]) != 0
    return {(0, 0, False): "omitted", (0, 0, True): "retained",
            (1, 1, False): "cleared", (1, 0, True): "submitted"}.get(state, "inconsistent")


def parse_logs(lines, latest_only):
    rec_meta = {}
    swaps = {}
    layer_changes = []
    gpu_errors = []
    incomplete = 0
    pending = None
    shown = None
    latch_index = 0
    for line_num, line in enumerate(lines, 1):
        # Layer transitions have no timestamp or recording index. Preserve log order across sessions.
        if "surfaces in layers" in line and (change := RE_LAYER_CHANGE.search(line)):
            row = change.groupdict()
            for key in ("shown", "swap_id", "direct", "drew", "black"):
                if row[key] is not None:
                    row[key] = int(row[key])
            row["sids"] = row["sids"].replace(" ", ",")
            row["slot0"] = slot0_state(row)
            row["line"] = line_num
            layer_changes.append(row)
        if "armed runtime recording" in line:
            swaps.clear()
        if "armed runtime recording" in line or "recording begins at" in line:
            pending = None
            latch_index += 1
            if latest_only:
                rec_meta.clear()
                incomplete = 0
        # show() records the programmed buffer. The presenter observes CTL_FLUSH
        # before the next recording. Swap numbers can skip or be reused.
        if "tl: l " in line:
            latch_index += 1
            if pending and (latch := RE_LATCH.search(line)):
                swap, at, counter = map(int, latch.groups())
                if swap == pending["swap"] and at >= pending["us"]:
                    pending["latch"] = {"us": at, "frame": counter, "index": latch_index}
            pending = None
        # The recorder and tl: v use the same completion timestamp. A reused
        # swap number alone cannot identify the source interval in the ring.
        if pending and "tl: v " in line and (v := RE_SHOWN.search(line)):
            swap, ready, start, done = map(int, v.groups())
            if swap == pending["swap"] and done == pending["us"]:
                shown = (ready, start, done)
        if pending and shown and "tl: src " in line:
            swap = pending["swap"]
            spans, _ = hitch.source_spans(line, {swap: shown})
            if swap in spans:
                before, duration, after, layers = spans[swap]
                pending["source"] = {"layers": layers, "before_us": before,
                                     "duration_us": duration, "after_us": after}
                shown = None
        ms = RE_TL_SWAP.search(line)
        if ms:
            swaps[int(ms.group(1))] = {
                "pid": int(ms.group(2)),
                "tid": int(ms.group(3)),
                "proc": ms.group(4),
                "submit_us": int(ms.group(5)),
            }
        if "tl: rec " not in line:
            me = RE_GPU_ERR.search(line)
            if me:
                gpu_errors.append(me.group(1).strip())
            continue
        pending = None
        shown = None
        m = RE_TL_REC.search(line)
        if not m:
            incomplete += 1
            continue
        idx = int(m.group(1))
        us = int(m.group(3))
        swap_id = int(m.group(2))
        # All four masks have one bit per slot. A cut suffix cannot prove absence.
        suffix = line[m.end():].strip()
        masks = RE_REC_MASKS.fullmatch(suffix)
        if suffix and not masks:
            incomplete += 1
        ids = m.group(8).split(",")
        row = {
            "swap": swap_id,
            "us": us,
            "buf": int(m.group(4)),
            "drew": int(m.group(5)),
            "set": m.group(6),
            "clr": m.group(7),
            "sids": m.group(8),
            "named": hex(sum(1 << i for i, sid in enumerate(ids) if int(sid))) if len(ids) == 4 and all(ids) else None,
            **(masks.groupdict() if masks else dict.fromkeys(RE_REC_MASKS.groupindex)),
            "band": [int(m.group(9)), int(m.group(10))],
            "bseq": [int(m.group(11)), int(m.group(12))],
            "all": int(m.group(13)),
            "submit": swaps.pop(swap_id, None),
            "latch": None,
        }
        if row["direct"] is not None:
            row["direct"] = int(row["direct"])
        rec_meta.setdefault(idx, []).append(row)
        if row["drew"]:
            pending = row
    return rec_meta, gpu_errors[-20:], incomplete, layer_changes


def frame_log(records, frame_us):
    if not records:
        return None, "missing"
    # The header and frame times are independently rounded to nanoseconds.
    matches = [tl for tl in records if abs(tl["us"] - frame_us) <= 1]
    if len(matches) == 1:
        return matches[0], "matched"
    return None, "ambiguous" if matches else "time_mismatch"


def latch_stats(rows):
    """Attach observed hardware timing only to uniquely matched recording frames."""
    previous = None
    for i, row in enumerate(rows):
        tl = row["tl"] if row["tl_match"] == "matched" else None
        current = tl.get("latch") if tl else None
        row["latch_status"] = ("unmatched" if not tl else "not_drawn" if not tl["drew"]
                               else "latched" if current else "unconfirmed")
        row["refreshes_to_next"] = row["observation_gap_us"] = None
        if current and previous and current["index"] == previous["index"] + 1 and current["us"] > previous["us"]:
            rows[i - 1]["observation_gap_us"] = current["us"] - previous["us"]
            delta = (current["frame"] - previous["frame"]) & 0xffffffff
            if previous["frame"] and 0 < delta <= 240:  # IOMobileFramebuffer::noteLatch
                rows[i - 1]["refreshes_to_next"] = delta
        previous = current


def cell_mad(a: np.ndarray, b: np.ndarray, cell: int = 16) -> np.ndarray:
    h, w, _ = a.shape
    hh, ww = (h // cell) * cell, (w // cell) * cell
    if hh == 0 or ww == 0:
        return np.zeros((1, 1), dtype=np.float32)
    ca = a[:hh, :ww].astype(np.int16).reshape(hh // cell, cell, ww // cell, cell, 3)
    cb = b[:hh, :ww].astype(np.int16).reshape(hh // cell, cell, ww // cell, cell, 3)
    return np.abs(ca - cb).mean(axis=(1, 3, 4))


def detect_horiz_band(pic: np.ndarray):
    h, w, _ = pic.shape
    y_lo, y_hi = max(2, int(h * 0.08)), min(h - 2, int(h * 0.92))
    if y_hi - y_lo < 12:
        return None
    row_luma = pic.mean(axis=(1, 2))
    row_dark_frac = (pic.max(axis=2) <= 10).mean(axis=1)
    min_band = max(8, h // 28)
    y = y_lo
    while y < y_hi:
        if row_luma[y] < 6.0 and row_dark_frac[y] >= 0.90:
            y0 = y
            while y < y_hi and row_luma[y] < 6.0 and row_dark_frac[y] >= 0.90:
                y += 1
            y1 = y
            if y1 - y0 >= min_band:
                above = row_luma[max(0, y0 - 8):y0].mean() if y0 > 0 else 0.0
                below = row_luma[y1:min(h, y1 + 8)].mean() if y1 < h else 0.0
                if above >= 28.0 and below >= 28.0:
                    return {"y0": int(y0), "y1": int(y1), "above_luma": round(float(above), 1), "below_luma": round(float(below), 1)}
        else:
            y += 1
    return None


def detect_dark_fringe(prev_pic: np.ndarray, pic: np.ndarray):
    diff = np.abs(pic.astype(np.int16) - prev_pic.astype(np.int16)).max(axis=2)
    changed = diff > 24
    h, w = changed.shape
    changed_frac = float(changed.mean())
    if changed_frac < 0.005 or changed_frac > 0.45:
        return None
    ys, xs = np.nonzero(changed)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    if (y1 - y0) < 16 or (x1 - x0) < 16:
        return None
    roi = pic[y0:y1, x0:x1]
    bright = roi.mean(axis=2) >= 60.0
    if bright.sum() < 64:
        return None
    # 1-pixel dilated perimeter around bright interior inside ROI
    pad = np.pad(bright, 2, mode="constant", constant_values=False)
    dil = (
        pad[1:-3, 2:-2] | pad[3:-1, 2:-2] | pad[2:-2, 1:-3] | pad[2:-2, 3:-1]
        | pad[0:-4, 2:-2] | pad[4:, 2:-2] | pad[2:-2, 0:-4] | pad[2:-2, 4:]
    )
    ring = dil & ~bright
    if ring.sum() < 24:
        return None
    prev_roi = prev_pic[y0:y1, x0:x1]
    was_bright_bg = prev_roi.mean(axis=2) >= 40.0
    active_ring = ring & was_bright_bg
    if active_ring.sum() < 20:
        return None
    pure_black = (roi.max(axis=2) <= 6) & active_ring
    black_ratio = float(pure_black.sum()) / float(active_ring.sum())
    if black_ratio >= 0.30:
        return {
            "bbox": [x0, y0, x1, y1],
            "black_ring_ratio": round(black_ratio, 3),
            "ring_pixels": int(active_ring.sum()),
        }
    return None


def analyze_recording(rec: dict, rec_meta: dict = None, cell: int = 16):
    rec_meta = rec_meta or {}
    pics = rec["pics"]
    times = rec["times_s"]
    nframes = len(pics)
    anomalies = []
    frame_stats = []

    lumas = [float(p.mean()) for p in pics]
    dark_fracs = [float((p.max(axis=2) <= 12).mean()) for p in pics]

    for i, pic in enumerate(pics):
        # RWREC003 stores a physical buffer index even after the ring wraps.
        idx = (rec["oldest"] + i) % nframes
        tl, match = frame_log(rec_meta.get(idx), round((rec["began_s"] + times[i]) * 1e6))
        step_diff = float(np.abs(pic.astype(np.int16) - pics[i - 1].astype(np.int16)).mean()) if i > 0 else 0.0
        identical_prev = bool(i > 0 and np.array_equal(pic, pics[i - 1]))
        frame_stats.append({
            "frame": i,
            "time_ms": round(times[i] * 1000.0, 2),
            "luma": round(lumas[i], 2),
            "dark_frac": round(dark_fracs[i], 3),
            "mad_prev": round(step_diff, 2),
            "identical_prev": identical_prev,
            "rec_idx": idx,
            "tl": tl,
            "tl_match": match,
            "slot0": slot0_state(tl),
            "flags": [],
        })

    latch_stats(frame_stats)

    # 1. BLACK_FLASH: transient near-black frame surrounded by bright content within <= 4 frames
    for i in range(nframes):
        if lumas[i] < 8.0 and dark_fracs[i] >= 0.85:
            before_bright = any(lumas[j] >= 25.0 for j in range(max(0, i - 4), i))
            after_bright = any(lumas[j] >= 25.0 for j in range(i + 1, min(nframes, i + 5)))
            if before_bright or after_bright:
                detail = {"kind": "BLACK_FLASH", "frame": i, "time_ms": frame_stats[i]["time_ms"], "luma": frame_stats[i]["luma"]}
                anomalies.append(detail)
                frame_stats[i]["flags"].append("BLACK_FLASH")

    # 2. HORIZ_BAND: transient dark horizontal band bounded by bright content above and below
    for i in range(nframes):
        hb = detect_horiz_band(pics[i])
        if hb is not None:
            # Verify it is transient (absent on at least one neighbor within +-4 frames, or whole clip short)
            neighbors = [j for j in range(max(0, i - 4), min(nframes, i + 5)) if j != i]
            if not neighbors or any(detect_horiz_band(pics[j]) is None for j in neighbors):
                detail = {"kind": "HORIZ_BAND", "frame": i, "time_ms": frame_stats[i]["time_ms"], **hb}
                anomalies.append(detail)
                frame_stats[i]["flags"].append("HORIZ_BAND")

    # 3. FLICKER_ALT: cell-level A -> B -> A oscillation (1 or 2 frame return)
    for i in range(1, nframes - 1):
        if frame_stats[i]["flags"] or "BLACK_FLASH" in frame_stats[i - 1]["flags"]:
            continue
        d_in = cell_mad(pics[i], pics[i - 1], cell)
        moved = d_in > 35.0
        if not moved.any():
            continue
        for k in (1, 2):
            if i + k >= nframes:
                break
            d_back = cell_mad(pics[i + k], pics[i - 1], cell)
            flash = moved & (d_back < 8.5)
            count = int(flash.sum())
            if count >= 4:
                ys, xs = np.nonzero(flash)
                detail = {
                    "kind": "FLICKER_ALT",
                    "frame": i,
                    "span_frames": k,
                    "time_ms": frame_stats[i]["time_ms"],
                    "cells": count,
                    "rows": [int(ys.min() * cell), int((ys.max() + 1) * cell)],
                    "cols": [int(xs.min() * cell), int((xs.max() + 1) * cell)],
                }
                anomalies.append(detail)
                frame_stats[i]["flags"].append("FLICKER_ALT")
                break

    # 4. DARK_FRINGE: pure-black halo appearing around newly drawn/lifted bright element
    for i in range(1, nframes):
        fringe = detect_dark_fringe(pics[i - 1], pics[i])
        if fringe is not None:
            detail = {"kind": "DARK_FRINGE", "frame": i, "time_ms": frame_stats[i]["time_ms"], **fringe}
            anomalies.append(detail)
            frame_stats[i]["flags"].append("DARK_FRINGE")

    return {"frame_stats": frame_stats, "anomalies": anomalies}


def source_summary(frame_stats):
    """Group observed presenter intervals by active layers and scanout path."""
    groups = {}
    for frame in frame_stats:
        tl = frame["tl"]
        if frame["tl_match"] != "matched" or not tl.get("source") or tl["direct"] is None:
            continue
        source = tl["source"]
        groups.setdefault((source["layers"], tl["direct"]), []).append(source["duration_us"])
    return [{"layers": hex(mask), "direct": direct, "count": len(values),
             "p50_us": float(np.median(values)), "p95_us": round(float(np.percentile(values, 95)), 2)}
            for (mask, direct), values in sorted(groups.items())]


def select_display_frames(frame_stats: list, max_tiles: int = 48):
    n = len(frame_stats)
    if n == 0:
        return []
    keep = []
    i = 0
    while i < n:
        j = i + 1
        while j < n and frame_stats[j]["identical_prev"] and not frame_stats[j]["flags"]:
            j += 1
        keep.append((i, j - i))
        if j - i > 2 and (j < n and frame_stats[j]["flags"]):
            keep.append((j - 1, 1))
        i = j
    if len(keep) <= max_tiles:
        return keep
    pinned = {idx for idx, (fidx, _) in enumerate(keep) if frame_stats[fidx]["flags"] or idx in (0, len(keep) - 1)}
    step = max(1, len(keep) // max_tiles)
    sampled = [item for idx, item in enumerate(keep) if idx in pinned or idx % step == 0]
    return sampled[:max_tiles]


def render_filmstrip(rec: dict, analysis: dict, out_png: Path, cols: int = 6, max_tiles: int = 48):
    pics = rec["pics"]
    stats = analysis["frame_stats"]
    selected = select_display_frames(stats, max_tiles=max_tiles)
    if not selected:
        return
    h, w, _ = pics[0].shape
    scale = 1 if w <= 240 else (0.5 if w > 400 else 1)
    tw, th = max(1, int(w * scale)), max(1, int(h * scale))
    hdr_h = 44
    pad = 8
    ncols = min(cols, len(selected))
    nrows = (len(selected) + ncols - 1) // ncols
    canvas = Image.new("RGB", (ncols * (tw + pad) + pad, nrows * (th + hdr_h + pad) + pad), (24, 26, 30))
    draw = ImageDraw.Draw(canvas)

    for tile_idx, (fidx, repeat) in enumerate(selected):
        r, c = divmod(tile_idx, ncols)
        x0 = pad + c * (tw + pad)
        y0 = pad + r * (th + hdr_h + pad)
        st = stats[fidx]
        flags = st["flags"]
        border = (235, 64, 52) if flags else (70, 76, 88)
        draw.rectangle([x0 - 2, y0 - 2, x0 + tw + 1, y0 + hdr_h + th + 1], outline=border, width=2 if flags else 1)
        tl = st.get("tl") or {}
        swap_txt = f"sw={tl['swap']} b={tl['buf']}" if "swap" in tl else f"L={st['luma']:.0f}"
        rep_txt = f" x{repeat}" if repeat > 1 else ""
        line1 = f"#{fidx}{rep_txt} +{st['time_ms']:.0f}ms {swap_txt}"
        line2 = ",".join(flags) if flags else (f"sids={tl.get('sids', '-')} d={st['mad_prev']:.1f}")
        draw.text((x0 + 3, y0 + 2), line1[:34], fill=(235, 238, 245))
        draw.text((x0 + 3, y0 + 20), line2[:34], fill=(255, 120, 110) if flags else (165, 175, 190))
        im = Image.fromarray(np.ascontiguousarray(pics[fidx]))
        if (tw, th) != (w, h):
            im = im.resize((tw, th), Image.Resampling.BILINEAR)
        canvas.paste(im, (x0, y0 + hdr_h))

    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)


def run_rsh(round_arg: str, command: str) -> str:
    res = subprocess.run([sys.executable, str(RSH), round_arg, command], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"rsh failed ({res.returncode}): {res.stderr.strip()}")
    return res.stdout.strip()


def stage_window(pa_hex: str, used_hex: str, dest: Path) -> bytes:
    """Stage DEST = [PA, PA+USED) from the kernel memory window; return the file's first 8 bytes."""
    st = subprocess.run(["fastboot", "-s", "xnuloader", "oem", "stage", pa_hex, used_hex], capture_output=True, text=True)
    if st.returncode != 0 or "FAILED" in st.stdout + st.stderr:
        raise RuntimeError(f"oem stage {pa_hex} {used_hex} failed: {st.stdout}{st.stderr}")
    dl = subprocess.run(["fastboot", "-s", "xnuloader", "get_staged", str(dest)], capture_output=True, text=True)
    if dl.returncode != 0 or not dest.is_file():
        raise RuntimeError(f"get_staged {dest.name} failed: {dl.stdout}{dl.stderr}")
    with dest.open("rb") as fh:
        return fh.read(8)


def capture_live(args, out_dir: Path):
    round_arg = str(args.round_dir) if args.round_dir else "-"
    arm_val = -abs(args.arm) if args.scanout else abs(args.arm)
    shots = []
    out_dir.mkdir(parents=True, exist_ok=True)
    run_rsh(round_arg, f"sysctl kern.annibale.rec_arm={arm_val}")
    try:
        if args.cmd:
            run_rsh(round_arg, args.cmd)
        else:
            until = time.monotonic() + abs(args.arm)
            for i in range(args.usb_shots):
                if time.monotonic() >= until:
                    break
                path = out_dir / f"usb-{i + 1:02d}.raw"
                started = time.time_ns()
                ok = shotraw.capture(path, fastboot)
                shots.append({"file": path.name, "started_ns": started, "ended_ns": time.time_ns(), "ok": ok})
                print(f"fb_filmstrip: USB shot {path.name}: {'saved' if ok else 'failed'}", flush=True)
            time.sleep(max(0, until - time.monotonic()))
    finally:
        run_rsh(round_arg, "sysctl kern.annibale.rec_arm=0")
    if args.usb_shots:
        (out_dir / "usb-shots.json").write_text(json.dumps(shots, indent=2) + "\n")
    info = run_rsh(round_arg, "sysctl kern.annibale.rec_info")
    # Expected format: "kern.annibale.rec_info = 0xPA USED FRAMES W H ACTIVE" (or ":")
    vals = re.split(r"[:=]", info.splitlines()[0], maxsplit=1)[-1].strip().split()
    if len(vals) < 5 or vals[0] == "0x0" or int(vals[1]) <= 32:
        raise RuntimeError(f"recording empty or unavailable: {info!r}")
    pa_hex = vals[0].lower().removeprefix("0x")
    used_hex = f"{int(vals[1]):x}"
    rec_bin = out_dir / "recording.bin"
    log_file = out_dir / "loader.log"
    subprocess.run(["fastboot", "-s", "xnuloader", "oem", "log"], capture_output=True, text=True)
    subprocess.run(["fastboot", "-s", "xnuloader", "get_staged", str(log_file)], capture_output=True, text=True)
    head = stage_window(pa_hex, used_hex, rec_bin)
    if head != b"RWREC003" and log_file.is_file():
        # Older kernels report the shared loader slot in rec_info; an outbox export can replace it.
        # The boot-time "reserved ... at 0x.." line still names the framebuffer's buffer.
        reserved = re.findall(r"runtime recording buffer at (0x[0-9a-fA-F]+)", log_file.read_text(errors="replace"))
        if reserved and reserved[-1].lower().removeprefix("0x") != pa_hex:
            pa_hex = reserved[-1].lower().removeprefix("0x")
            head = stage_window(pa_hex, used_hex, rec_bin)
    if head != b"RWREC003":
        raise RuntimeError(
            f"staged data at {pa_hex} has no RWREC003 header (magic {head!r}): "
            f"rec_info PA {vals[0]} does not hold the recording (loader_recording repointed by an outbox write?)"
        )
    for shot in shots:
        if shot["ok"]:
            path = out_dir / shot["file"]
            shotraw.to_png(path, path.with_suffix(".png"))
    return rec_bin, (log_file if log_file.is_file() else None)


def compare_usb_shots(rec: dict, folder: Path):
    """Fit each USB image to one recorded frame and to two frames split along a row."""
    index = folder / "usb-shots.json"
    if not index.is_file() or not rec["pics"]:
        return []
    h, w = rec["height"], rec["width"]
    # Skip the status bar and bottom controls.
    y0, y1 = h * 8 // 100, h * 92 // 100
    margin = max(1, (y1 - y0) // 10)
    rows = np.arange(margin, y1 - y0 - margin)
    if not len(rows):
        return []
    refs = np.asarray([pic[y0:y1, ::4] for pic in rec["pics"]], dtype=np.int16)
    results = []
    for shot in json.loads(index.read_text()):
        if not shot["ok"]:
            continue
        path = folder / shot["file"]
        width, height, _, fmt = shotraw.inspect_shot(path)
        # RWREC003 stores the floor-divided dimensions, but not rec_step.
        steps = [s for s in range(2, 9) if (height // s, width // s) == (h, w)]
        if fmt != "bgra" or len(steps) != 1:
            continue
        step = steps[0]
        pic = shotraw.decode_shot_rgb(path)[step * y0 + 1:step * y1:step, 1:step * w:4 * step]
        row_error = np.abs(refs - pic).mean(axis=(2, 3))
        prefix = row_error.cumsum(axis=1)
        total = prefix[:, -1:]
        top = prefix[:, rows - 1]
        bottom = total - top
        split_error = top.min(axis=0) + bottom.min(axis=0)
        cut = int(split_error.argmin())
        first, last = int(top[:, cut].argmin()), int(bottom[:, cut].argmin())
        match = int(total.argmin())
        results.append({"shot": path.name, "rec_step": step, "single_frame": match,
                        "single_mae": round(float(total[match, 0]) / (y1 - y0), 2),
                        "split_y": int(step * (y0 + rows[cut]) + 1),
                        "top_frame": first, "bottom_frame": last,
                        "frame_gap_ms": round((rec["times_s"][last] - rec["times_s"][first]) * 1000, 2),
                        "split_mae": round(float(split_error[cut]) / (y1 - y0), 2)})
    return results


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--arm", type=int, default=0, help="arm live kernel screen recording for N seconds")
    ap.add_argument("--scanout", action="store_true", help="sample physical DPU scanout buffer directly")
    ap.add_argument("--cmd", default="", help="annsh script to run while recording is armed")
    ap.add_argument("--usb-shots", type=int, default=0, metavar="N",
                    help="take N USB screenshots while the held device records")
    ap.add_argument("--round-dir", type=Path, default=None, help="active run-auto round dir (omit for '-')")
    ap.add_argument("--recording", type=Path, default=None, help="existing RWREC003 .bin file")
    ap.add_argument("--log", type=Path, default=None, help="loader/kernel log with layer changes or tl: records")
    ap.add_argument("--out-dir", type=Path, required=True, help="directory for filmstrip.png and report.json")
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--max-tiles", type=int, default=48)
    args = ap.parse_args()

    if args.usb_shots < 0 or (args.usb_shots and (args.arm <= 0 or not args.scanout or args.cmd or args.round_dir)):
        ap.error("--usb-shots requires --arm and --scanout on a held device, without --cmd or --round-dir")
    if args.arm > 0:
        rec_path, log_path = capture_live(args, args.out_dir)
    elif args.recording is not None:
        rec_path, log_path = args.recording, args.log
    elif args.log is not None:
        rec_path, log_path = None, args.log
    else:
        ap.error("provide --arm SECS, --recording FILE.bin or --log FILE")

    rec_meta, gpu_errors, incomplete, layer_changes = {}, [], 0, []
    if log_path is not None and log_path.is_file():
        with log_path.open(errors="replace") as lines:
            rec_meta, gpu_errors, incomplete, layer_changes = parse_logs(lines, latest_only=rec_path is None)
    elif rec_path is None:
        ap.error(f"log file not found: {log_path}")
    if rec_path is None:
        rows = [{"rec_idx": idx, "tl": tl, "slot0": slot0_state(tl),
                 "tl_match": "ambiguous" if len(records) > 1 else "log_only"}
                for idx, records in rec_meta.items() for tl in records]
        rows.sort(key=lambda row: row["tl"]["us"])
        note = ("Sparse layer logs cannot establish duration. A matching RWREC003 recording is needed "
                "to check for visible flashes.")
        report = {"recording": None, "tl_correlated_frames": 0, "tl_incomplete_lines": incomplete,
                  "frame_stats": rows, "layer_changes": layer_changes, "note": note}
        args.out_dir.mkdir(parents=True, exist_ok=True)
        (args.out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
        print(f"fb_filmstrip: {len(rows)} tl: rec entries, {incomplete} incomplete lines, "
              f"{len(layer_changes)} layer changes. {note}")
        return

    rec = load_rwrec(rec_path)
    duration_s = rec["times_s"][-1] if rec["times_s"] else 0.0

    analysis = analyze_recording(rec, rec_meta=rec_meta)
    filmstrip_png = args.out_dir / "filmstrip.png"
    render_filmstrip(rec, analysis, filmstrip_png, cols=args.cols, max_tiles=args.max_tiles)

    counts = {}
    for item in analysis["anomalies"]:
        counts[item["kind"]] = counts.get(item["kind"], 0) + 1
    report = {
        "recording": str(rec_path),
        "width": rec["width"],
        "height": rec["height"],
        "frames": len(rec["pics"]),
        "duration_ms": round(duration_s * 1000.0, 2),
        "began_s": round(rec["began_s"], 3),
        "tl_correlated_frames": sum(st["tl"] is not None for st in analysis["frame_stats"]),
        "source_summary": source_summary(analysis["frame_stats"]),
        "tl_incomplete_lines": incomplete,
        "layer_changes": layer_changes,
        "gpu_errors": gpu_errors,
        "anomaly_counts": counts,
        "anomalies": analysis["anomalies"],
        "filmstrip": str(filmstrip_png),
        "frame_stats": analysis["frame_stats"],
    }
    usb_overlap = compare_usb_shots(rec, rec_path.parent)
    if usb_overlap:
        report["usb_overlap"] = usb_overlap
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"fb_filmstrip: {report['frames']} frames ({report['duration_ms']:.1f} ms), "
        f"tl_matched={report['tl_correlated_frames']}, anomalies={counts or 'none'} -> {filmstrip_png}"
    )


if __name__ == "__main__":
    main()
