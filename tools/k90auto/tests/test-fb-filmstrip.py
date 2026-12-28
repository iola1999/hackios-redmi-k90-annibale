#!/usr/bin/env python3
"""Unit tests for tools/k90auto/fb_filmstrip.py (RWREC003 parsing, tl: correlation, and anomaly detectors)."""
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
TOOL = ROOT / "tools/k90auto/fb_filmstrip.py"


def write_rwrec(path: Path, frames: list[np.ndarray], times_ms: list[float], oldest: int = 0, began_s: float = 12.5):
    h, w, c = frames[0].shape
    assert c == 3
    out = bytearray(struct.pack("<8sIIIIQ", b"RWREC003", w, h, len(frames), oldest, int(began_s * 1e9)))
    for pic, ms in zip(frames, times_ms):
        out += struct.pack("<Q", int(ms * 1e6))
        out += np.ascontiguousarray(pic, dtype=np.uint8).tobytes()
    path.write_bytes(bytes(out))


def test_clean_and_ring_wrap():
    w, h = 96, 160
    frames = []
    for i in range(6):
        pic = np.full((h, w, 3), 120 + i * 4, dtype=np.uint8)
        frames.append(pic)
    # The kernel logs the physical index before the filmstrip rotates the ring.
    phys_frames = frames[4:] + frames[:4]
    phys_times = [96.0, 112.0, 32.0, 48.0, 64.0, 80.0]
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        rec = td / "clean.bin"
        out_dir = td / "out"
        write_rwrec(rec, phys_frames, phys_times, oldest=2, began_s=10.0)
        log = td / "loader.log"
        log.write_text(
            "tl: rec 0 swap 98 us 10000000 buf 1 drew 1 set 0x1 clr 0x0 sids 151,0,0,0 band 0..160 bseq 0->1 all 1\n"
            "tl: rec 1 swap 99 us 10016000 buf 0 drew 1 set 0x3 clr 0x0 sids 149,2,0,0 band 0..160 bseq 1->2 all 1\n"
            "tl: rec 2 swap 101 us 10032000 buf 1 drew 1 set 0x3 clr 0x0 sids 147,1,0,0 band 0..160 bseq 2->3 all 1\n"
            "tl: rec 3 swap 103 us 10048000 buf 0 drew 1 set 0x2 clr 0x0 sids 0,14,0,0 band 0..160 bseq 3->4 all 1\n"
            "tl: rec 4 swap 105 us 10064000 buf 1 drew 1 set 0x3 clr 0x1 sids 0,14,0,0 band 0..160 bseq 4->5 all 1\n"
            "tl: rec 4 swap 106 us 10064000 buf 1 drew 1 set 0x3 clr 0x0 sids 148,1,0,0 band 0..160 bseq 4->5 all 1\n"
            "tl: rec 0 swap 111 us 10096000 buf 1 drew 1 set 0x3 clr 0x1 sids 0,14,0,0 band 0..160 bseq 6->7 all 1\n"
        )
        subprocess.run([sys.executable, str(TOOL), "--recording", str(rec), "--log", str(log),
                        "--out-dir", str(out_dir)], check=True)
        rep = json.loads((out_dir / "report.json").read_text())
        assert rep["frames"] == 6
        assert rep["anomaly_counts"] == {}, rep["anomalies"]
        assert [s["time_ms"] for s in rep["frame_stats"]] == [32.0, 48.0, 64.0, 80.0, 96.0, 112.0]
        rows = rep["frame_stats"]
        assert rep["tl_correlated_frames"] == 3
        assert [s["rec_idx"] for s in rows] == [2, 3, 4, 5, 0, 1]
        assert [s["tl"]["swap"] for s in rows if s["tl"]] == [101, 103, 111]
        assert [s["slot0"] for s in rows] == ["submitted", "omitted", "unknown", "unknown", "cleared", "unknown"]
        assert [s["tl_match"] for s in rows] == ["matched", "matched", "ambiguous", "missing", "matched", "time_mismatch"]
        assert (out_dir / "filmstrip.png").is_file()


def test_log_only_layer_updates():
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        log = td / "loader.log"
        log.write_text(
            "tl: rec 0 swap 10 us 1000 buf 1 drew 1 set 0x1 clr 0x0 sids 7,0,0,0 band 0..160 bseq 0->1 all 1\n"
            "MiniIOMobileFramebuffer: recording begins at 20.000 s (385x836, scanout=1)\n"
            "MiniIOMobileFramebuffer: swap #1491: surfaces in layers 0x2 now (0x3 before): 0 14 0 0\n"
            "MiniIOMobileFramebuffer: swap #1492: surfaces in layers 0x3 now (0x2 before): 147 1 0 0"
            " swap_id=70 set=0x3 clr=0x0 direct=0 drew=1 black=0\n"
            "MiniIOMobileFramebuffer: swap #1494: surfaces in layers 0x2 now (0x3 before): 0 14 0 0"
            " swap_id=72 set=0x2 clr=0x0 direct=0 drew=1 black=0\n"
            "MiniIOMobileFramebuffer: swap #1498: surfaces in layers 0x1 now (0x2 before): 148 0 0 0"
            " swap_id=77 set=0x3 clr=0x2 direct=1 drew=1 black=0\n"
            "MiniIOMobileFramebuffer: swap #1499: surfaces in layers 0x2 now (0x1 before): 0 2 0 0"
            " swap_id=78 set=0x3 clr=0x1 direct=0 drew=0 black=0\n"
            "tl: s 72 38 617 backboardd at 19999990\n"
            "tl: rec 0 swap 72 us 20000000 buf 1 drew 1 set 0x2 clr 0x0 sids 0,14,0,0 band 0..2400 bseq 0->1 all 1\n"
            "tl: rec 1 swap 75 us 20016000 buf 0 drew 1 set 0x3 clr 0x1 sids 0,14,0,0 band 0..2400 bseq 1->2 all 1\n"
            "tl: rec 2 swap 77 us 20032000 buf 1 drew 0 set 0x2 clr 0x1 sids 0,14,0,0 band -1..-1 bseq 2->2 all 0\n"
            "tl: rec 3 swap 78 us 20048000 buf 1 drew 1 set 0x3 clr 0x0 sids 1,2 band 0..2400 bseq 2->3 all 1\n"
            "tl: rec 0 swap 81 us 20064000 buf 0 drew 1 set 0x3 clr 0x0 sids 149,2,0,0 band 0..2400 bseq 3->4 all 1\n"
            "tl: rec 1 swap 83 us 2008"
        )
        subprocess.run([sys.executable, str(TOOL), "--log", str(log), "--out-dir", str(td)], check=True)
        rep = json.loads((td / "report.json").read_text())
        assert rep["tl_correlated_frames"] == 0 and rep["tl_incomplete_lines"] == 1
        assert rep["recording"] is None and "RWREC003" in rep["note"]
        changes = rep["layer_changes"]
        assert [c["shown"] for c in changes] == [1491, 1492, 1494, 1498, 1499]
        assert [c["swap_id"] for c in changes] == [None, 70, 72, 77, 78]
        assert [c["slot0"] for c in changes] == ["unknown", "submitted", "omitted", "submitted", "cleared"]
        assert changes[0]["sids"] == "0,14,0,0" and changes[0]["set"] is None and changes[0]["drew"] is None
        assert changes[3]["direct"] == 1 and changes[4]["drew"] == 0 and changes[4]["black"] == 0
        rows = rep["frame_stats"]
        assert [r["tl"]["swap"] for r in rows] == [72, 75, 77, 78, 81]
        assert [r["slot0"] for r in rows] == ["omitted", "cleared", "inconsistent", "incomplete", "submitted"]
        assert [r["tl_match"] for r in rows] == ["ambiguous", "log_only", "log_only", "log_only", "ambiguous"]
        assert rows[0]["tl"]["submit"]["proc"] == "backboardd" and rows[2]["tl"]["drew"] == 0


def test_geometry_and_latches():
    # Reuse actual recorder output. Only the hardware observations are synthetic.
    producer = ROOT / "hackios-xnu-kernel/tools/tests/test-fb-swap-layers.py"
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        subprocess.run([sys.executable, str(producer), "--out-dir", str(td)], check=True)

        def analyze(name, lines, with_frames=True):
            log = td / "trace.log"
            log.write_text("\n".join(lines) + "\n")
            args = ["--recording", str(td / f"{name}.bin")] if with_frames else []
            subprocess.run([sys.executable, str(TOOL), *args, "--log", str(log), "--out-dir", str(td)], check=True)
            return json.loads((td / "report.json").read_text())

        raw = (td / "swap.log").read_text().splitlines()
        logs = ["MiniIOMobileFramebuffer: swap #702: surfaces in layers 0x1 now (0x2 before): 5 0 0 0"
                " swap_id=699 set=0x1 clr=0x0 direct=1 drew=1 black=0"]
        for i, line in enumerate(raw):
            fields = line.split()
            swap, us = int(fields[4]), int(fields[6])
            logs.append(line)
            if swap in (705, 706, 707):
                done = us + 10 if swap == 705 else us
                logs.append(f"tl: v {swap} ready {us - 80} shown {us - 70} done {done}")
                end = us + 1 if swap == 707 else us - 1
                logs.append(f"tl: src {swap} begin {us - 50} end {end} layers 3")
            if swap == 707:
                logs.append(f"tl: l 703 at {us + 40} frame 100 source ctl_flush")
            at = us - 1 if swap == 708 else us + 100
            logs.append(f"tl: l {swap} at {at} frame {100 + 2*i} source ctl_flush")
        report = analyze("swap", logs)
        assert report["tl_correlated_frames"] == 12 and not report["tl_incomplete_lines"]
        assert report["layer_changes"][0]["swap_id"] == 699
        rows = {r["tl"]["swap"]: r for r in report["frame_stats"]}
        assert rows[702]["slot0"] == "retained" and rows[704]["slot0"] == "cleared"
        assert rows[706]["tl"]["resolved"] == "0x3"
        assert rows[706]["tl"]["direct"] == 0 and rows[706]["tl"]["fmt"] == "0x42475241"
        assert rows[706]["tl"]["source"] == {
            "layers": 3, "before_us": 20, "duration_us": 49, "after_us": 1}
        assert "source" not in rows[705]["tl"] and "source" not in rows[707]["tl"]
        assert report["source_summary"] == [
            {"layers": "0x3", "direct": 0, "count": 1, "p50_us": 49, "p95_us": 49}]
        assert rows[707]["tl"]["named"] == "0x3" and rows[707]["tl"]["resolved"] == "0x2"
        assert rows[701]["observation_gap_us"] == 16667 and rows[701]["refreshes_to_next"] == 2
        assert rows[707]["latch_status"] == rows[708]["latch_status"] == "unconfirmed"
        assert rows[710]["latch_status"] == "not_drawn" and rows[709]["refreshes_to_next"] is None
        assert rows[711]["latch_status"] == "latched" and rows[712]["refreshes_to_next"] is None

        geo = (td / "geometry.log").read_text().splitlines()
        report = analyze("geometry", geo)
        assert all(r["latch_status"] == "unconfirmed" for r in report["frame_stats"])
        assert [(r["tl"]["en"], r["tl"]["empty_src"], r["tl"]["empty_dst"]) for r in report["frame_stats"]] == [
            ("0x2", "0x0", "0x0"), ("0x0", "0x0", "0x0"), ("0x2", "0x2", "0x2"),
            ("0x0", "0x2", "0x2"), ("0x2", "0x2", "0x0"), ("0x2", "0x0", "0x2"),
        ]
        # Old recordings contain only the submitted IDs, before layer expansion.
        legacy = raw[1].split(" resolved=")[0].replace("sids 2,3,", "sids 0,3,")
        cut = raw[3].split("empty_dst=")[0] + "empty_dst=0x"
        masks_only = raw[5].split(" direct=")[0]
        report = analyze("swap", [legacy, cut, masks_only], with_frames=False)
        assert report["tl_incomplete_lines"] == 1
        first, incomplete, full = report["frame_stats"]
        assert first["slot0"] == "omitted" and incomplete["slot0"] == "cleared"
        assert first["tl"]["resolved"] is None and incomplete["tl"]["empty_src"] is None
        assert full["tl"]["resolved"] == "0x3"
        assert full["tl"]["direct"] is None and full["tl"]["fmt"] is None


def test_all_four_glitches_and_tl_correlation():
    w, h = 96, 192
    base = np.full((h, w, 3), 140, dtype=np.uint8)

    # Frame 0: clean home screen
    f0 = base.copy()
    # Frame 1: BLACK_FLASH (MISC-8 app open black frame)
    f1 = np.zeros((h, w, 3), dtype=np.uint8)
    # Frame 2: clean bright app
    f2 = base.copy()
    # Frame 3: HORIZ_BAND (MISC-8 App Switcher horizontal black band across middle rows 70..110)
    f3 = base.copy()
    f3[70:110, :, :] = 0
    # Frame 4: back to clean bright app
    f4 = base.copy()
    # Frame 5: FLICKER_ALT (MISC-7 Files whole-screen / half-screen alternating buffer jump)
    f5 = base.copy()
    f5[16:128, 16:80, :] = 230
    # Frame 6: reverts to f4 (completing f4 -> f5 -> f6 A->B->A flash)
    f6 = base.copy()
    # Frame 7: DARK_FRINGE (MISC-7 lifted icon with pure-black 2px border around bright interior)
    f7 = base.copy()
    f7[40:84, 24:68, :] = 0
    f7[42:82, 26:66, :] = 220

    frames = [f0, f1, f2, f3, f4, f5, f6, f7]
    times = [i * 16.67 for i in range(len(frames))]
    log_lines = [
        "MiniIOMobileFramebuffer: armed runtime recording for 3 s into 64 MB at 0x123400000 (scanout=0)",
        "tl: s 501 38 617 backboardd at 20016000",
        "tl: rec 0 swap 500 us 20000000 buf 1 drew 1 set 0x1 clr 0x0 sids 11,0,0,0 band 0..2400 bseq 0->1 all 1",
        "tl: rec 1 swap 501 us 20016670 buf 0 drew 1 set 0x1 clr 0x1 sids 0,0,0,0 band 0..2400 bseq 1->2 all 1",
        "tl: rec 3 swap 503 us 20050010 buf 0 drew 1 set 0x1 clr 0x0 sids 12,0,0,0 band 0..700 bseq 3->4 all 0",
        "annibalemetal[com.apple.MapKit.SnapshotService 331]: command buffer failed: sample error",
        "adreno8: no page table for GPU address 0x8f800000: a buffer of 28672 KB is refused",
        "2026-11-17 03:00:15.410984+0800 backboardd[38:488] [Metal] Failed to allocate [1206 x 2622] BGRA framebuffer",
    ]
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        rec = td / "glitches.bin"
        log = td / "loader.log"
        out_dir = td / "out"
        write_rwrec(rec, frames, times, oldest=0, began_s=20.0)
        log.write_text("\n".join(log_lines) + "\n")
        subprocess.run(
            [sys.executable, str(TOOL), "--recording", str(rec), "--log", str(log), "--out-dir", str(out_dir)],
            check=True,
        )
        rep = json.loads((out_dir / "report.json").read_text())
        counts = rep["anomaly_counts"]
        assert counts.get("BLACK_FLASH") == 1, rep["anomalies"]
        assert counts.get("HORIZ_BAND") == 1, rep["anomalies"]
        assert counts.get("FLICKER_ALT") == 1, rep["anomalies"]
        assert counts.get("DARK_FRINGE") == 1, rep["anomalies"]
        assert rep["tl_correlated_frames"] == 3, rep
        assert rep["frame_stats"][1]["tl"]["submit"]["proc"] == "backboardd"
        assert len(rep["gpu_errors"]) == 3
        assert (out_dir / "filmstrip.png").is_file()


def check_split_match(step):
    h, w = 40, 32
    frames = [np.full((h, w, 3), fill, dtype=np.uint8) for fill in (50, 180)]
    first = np.repeat(np.repeat(frames[0], step, axis=0), step, axis=1)
    last = np.repeat(np.repeat(frames[1], step, axis=0), step, axis=1)
    split_at = step * 20 + 1
    split = np.concatenate((first[:split_at], last[split_at:]))
    with tempfile.TemporaryDirectory() as tmp:
        td = Path(tmp)
        rec = td / "scanout.bin"
        write_rwrec(rec, frames, [0.0, 94.5])
        index = []
        for name, rgb in (("still.raw", first), ("mixed.raw", split)):
            raw = td / name
            height, width = step * h + 1, step * w + 2
            bgra = np.zeros((height, width, 4), dtype=np.uint8)
            bgra[:step * h, :step * w, :3] = rgb[:, :, ::-1]
            raw.write_bytes(bgra.tobytes())
            Path(f"{raw}.json").write_text(json.dumps(
                {"width": width, "height": height, "stride": 4 * width, "format": "bgra"}))
            index.append({"ok": True, "file": name})
        (td / "usb-shots.json").write_text(json.dumps(index))
        subprocess.run([sys.executable, str(TOOL), "--recording", str(rec), "--out-dir", str(td)], check=True)
        still, mixed = json.loads((td / "report.json").read_text())["usb_overlap"]
        assert still["rec_step"] == mixed["rec_step"] == step
        assert still["single_mae"] == still["split_mae"] == 0
        assert mixed["single_mae"] > 50 and mixed["split_mae"] == 0
        assert (mixed["split_y"], mixed["top_frame"], mixed["bottom_frame"], mixed["frame_gap_ms"]) == (
            split_at, 0, 1, 94.5)


def test_usb_split_match():
    for step in (3, 8):
        check_split_match(step)


def main():
    test_clean_and_ring_wrap()
    test_log_only_layer_updates()
    test_geometry_and_latches()
    test_all_four_glitches_and_tl_correlation()
    test_usb_split_match()
    print("PASS: fb_filmstrip parsing, correlation, anomaly detection, and USB split matching")


if __name__ == "__main__":
    main()
