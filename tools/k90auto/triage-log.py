#!/usr/bin/env python3
"""Cluster and rank crashes, aborts, GPU faults, restarts, and PON resets in K90 logs and .ips files.

Usage:
  python3 tools/k90auto/triage-log.py [--top N | --all] [--json] [--baseline PATH]
                                      [--ips PATH ...] TARGET [TARGET ...]

TARGET may be a round directory (<round> or <round>/run, merged via summary.merged_log),
a single plain or gzipped log file, an Apple .ips JSON crash file, or a directory of .ips files.
"""
import argparse
import collections
import gzip
import json
import os
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import summary  # noqa: E402

WATCHED_PROCS = (
    "SpringBoard",
    "backboardd",
    "cameracaptured",
    "audiomxd",
    "CommCenter",
    "wifid",
    "powerd",
    "bluetoothd",
    "mediaserverd",
    "launchd",
)

USERTRAP_RE = re.compile(
    r"\busertrap:\s+(\S+)\[(\d+)\]\s+exception\s+(\d+)\s+code\s+(0x[0-9a-fA-F]+)\s+(0x[0-9a-fA-F]+):\s+"
    r"pc\s+(0x[0-9a-fA-F]+)\s+lr\s+(0x[0-9a-fA-F]+)\s+sp\s+(0x[0-9a-fA-F]+)"
    r"(?:,\s+shared cache slide\s+(0x[0-9a-fA-F]+))?"
)
USERTRAP_REG_RE = re.compile(r"\busertrap:\s+x(\d+)\s+->\s+\"([^\"]+)\"")
USERTRAP_FRAME_RE = re.compile(r"\busertrap:\s+called from\s+(0x[0-9a-fA-F]+)")
USERABORT_RE = re.compile(
    r"\buserabort:\s+(\S+)\[(\d+)\]\s+aborts(?:,\s+shared cache slide\s+(0x[0-9a-fA-F]+))?;"
    r"\s+called from:(.*)"
)
ABORT_HINT_RE = re.compile(
    r"(libc\+\+abi:\s+terminating.*|Assertion failed:.*|Terminating app due to uncaught exception.*|"
    r"Fatal error:.*|NSInvalidArgumentException.*)"
)
PAYLOAD_RE = re.compile(
    r"\b(abort_with_payload|terminate_with_payload|os_fault_with_payload)\b([^\r\n]*)"
)
EXITED_DUE_RE = re.compile(
    r"(?:([A-Za-z0-9_.+-]+)\[(\d+)\]\s+)?exited due to\s+([^\r\n]+)"
)
SIGKILL_RE = re.compile(
    r"(?:([A-Za-z0-9_.+-]+)\[(\d+)\]\s+)?(?:killed by|received|ended by)\s+([^\r\n]*?(?:SIGKILL|signal\s+9|jetsam)[^\r\n]*)",
    re.I,
)
JETSAM_RE = re.compile(
    r"\b(?:memorystatus:\s+killing_\S+\s+pid\s+\d+\s+\[([^\]]+)\][^\r\n]*|jetsam:\s+([^\r\n]+))"
)
GPU_RE = re.compile(
    r"(adreno8:\s+[^\r\n]*(?:timeout failed|submissions closed|hang detected|page ?fault|SMMU fault|"
    r"HFI fatal message|GPU fault)[^\r\n]*|THE GPU DID NOT FINISH[^\r\n]*|"
    r"AnnibaleGPU\s+client refused[^\r\n]*|annibale:\s+stall[^\r\n]*|AIRFAIL begin\s+\S+\s+\S+)"
)
PON_RE = re.compile(
    r"(pmic-pon:\s+(?:last|prev|cycle|PMK8550)[^\r\n]*|panic\(cpu\s+\d+[^\r\n]*|"
    r"PANIC caller[^\r\n]*|apfs:\s+write[^\r\n]*(?:failed|refused)[^\r\n]*|"
    r"loader:\s+(?:return|halt requested)[^\r\n]*)"
)
SHELL_CONN_RE = re.compile(r"System shell connected: <BKSystemShellClient: 0x[0-9a-fA-F]+;\s*([^.;]+)\.(\d+);")
NO_SYS_APPS_RE = re.compile(r"No system apps remain\.")
OSLOG_PID_RE = re.compile(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d+[+-]\d{4}\s+([^\[\s]+)\[(\d+):\d+\]")
PROC_PID_RE = re.compile(r"\b(" + "|".join(WATCHED_PROCS) + r")\[(\d+)\]")
HEX_LONG_RE = re.compile(r"0x[0-9a-fA-F]{6,}")
PID_BRACKET_RE = re.compile(r"\[\d+(?::\d+)?\]")
PID_WORD_RE = re.compile(r"\bpid\s+\d+\b", re.I)

DSC_LOW_VA = 0x180000000


def _unslide(addr_hex, slide_hex):
    addr = int(addr_hex, 16)
    slide = int(slide_hex, 16) if slide_hex else 0
    if slide and addr >= DSC_LOW_VA + slide:
        return f"dsc+{addr - slide:#x}"
    return f"{addr:#x}"


def _norm_reason(text):
    text = text.strip()
    text = PID_BRACKET_RE.sub("[#]", text)
    text = PID_WORD_RE.sub("pid #", text)
    text = HEX_LONG_RE.sub("0x_", text)
    text = re.sub(r"\s+", " ", text)
    return text[:140]


def read_text_file(path):
    p = Path(path)
    with p.open("rb") as raw:
        magic = raw.read(2)
        raw.seek(0)
        data = gzip.GzipFile(fileobj=raw).read() if magic == b"\x1f\x8b" else raw.read()
    text = data.decode("utf-8", errors="replace").replace("\x00", "")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_ips_file(path):
    """Parse an Apple two-part JSON .ips crash file and return a normalized cluster key + detail."""
    raw = read_text_file(path).strip()
    if not raw:
        return None
    dec = json.JSONDecoder()
    try:
        first, idx = dec.raw_decode(raw)
    except json.JSONDecodeError:
        return None
    rest = raw[idx:].lstrip()
    payload = first
    header = {}
    if rest:
        try:
            second, _ = dec.raw_decode(rest)
            if isinstance(second, dict):
                header = first if isinstance(first, dict) else {}
                payload = second
        except json.JSONDecodeError:
            pass
    if not isinstance(payload, dict):
        return None

    proc = payload.get("procName") or header.get("app_name") or header.get("name") or "?"
    exc = payload.get("exception") if isinstance(payload.get("exception"), dict) else {}
    exc_type = exc.get("type") or exc.get("signal") or "unknown"
    exc_sig = exc.get("signal") or ""
    term = payload.get("termination") if isinstance(payload.get("termination"), dict) else {}
    term_ns = term.get("namespace") or ""
    term_code = term.get("code")
    term_ind = term.get("indicator") or ""

    frame_loc = "unknown"
    ft = payload.get("faultingThread")
    threads = payload.get("threads")
    images = payload.get("usedImages")
    if isinstance(ft, int) and isinstance(threads, list) and 0 <= ft < len(threads):
        frames = threads[ft].get("frames") if isinstance(threads[ft], dict) else None
        if isinstance(frames, list) and frames:
            top = frames[0] if isinstance(frames[0], dict) else {}
            img_idx = top.get("imageIndex")
            off = top.get("imageOffset")
            img_name = None
            if isinstance(img_idx, int) and isinstance(images, list) and 0 <= img_idx < len(images):
                img_name = images[img_idx].get("name") if isinstance(images[img_idx], dict) else None
            if img_name and isinstance(off, int):
                frame_loc = f"{img_name}+{off:#x}"
            elif isinstance(off, int):
                frame_loc = f"+{off:#x}"

    sig_part = f"{exc_type}/{exc_sig}" if exc_sig and exc_sig != exc_type else str(exc_type)
    term_part = ""
    if term_ns or term_code is not None:
        code_s = f"{term_code:#x}" if isinstance(term_code, int) else str(term_code)
        term_part = f" term={term_ns}:{code_s}"
        if term_ind:
            term_part += f"({term_ind})"
    return f"{proc}  {sig_part}{term_part}  at {frame_loc}"


def triage_text(text, ips_files=()):
    """Extract ranked triage clusters and summary totals from merged log text and optional .ips files."""
    buckets = {
        "usertrap": collections.Counter(),
        "userabort": collections.Counter(),
        "ips_crashes": collections.Counter(),
        "payload_and_kills": collections.Counter(),
        "gpu_faults": collections.Counter(),
        "pon_and_panics": collections.Counter(),
    }
    proc_pids = collections.defaultdict(set)
    watched_set = set(WATCHED_PROCS)
    shell_connects = 0
    no_sys_apps = 0

    lines = text.splitlines()
    last_hint = ""
    pending_trap = None

    def flush_trap():
        nonlocal pending_trap
        if pending_trap is None:
            return
        key = pending_trap["key"]
        if pending_trap["msg"]:
            key += f'  "{_norm_reason(pending_trap["msg"])[:60]}"'
        buckets["usertrap"][key] += 1
        pending_trap = None

    for line in lines:
        m_os = OSLOG_PID_RE.match(line)
        if m_os and m_os.group(1) in watched_set:
            proc_pids[m_os.group(1)].add(int(m_os.group(2)))
        else:
            for pm in PROC_PID_RE.finditer(line):
                proc_pids[pm.group(1)].add(int(pm.group(2)))

        m_sc = SHELL_CONN_RE.search(line)
        if m_sc:
            shell_connects += 1
            proc_pids[m_sc.group(1)].add(int(m_sc.group(2)))
        if NO_SYS_APPS_RE.search(line):
            no_sys_apps += 1

        if pending_trap is not None:
            m_reg = USERTRAP_REG_RE.search(line)
            if m_reg:
                if not pending_trap["msg"]:
                    pending_trap["msg"] = m_reg.group(2)
                continue
            if USERTRAP_FRAME_RE.search(line):
                continue
            flush_trap()

        m_hint = ABORT_HINT_RE.search(line)
        if m_hint:
            last_hint = m_hint.group(1)

        m_trap = USERTRAP_RE.search(line)
        if m_trap:
            proc, pid_s, exc, c0, _c1, pc, _lr, _sp, slide = m_trap.groups()
            proc_pids[proc].add(int(pid_s))
            unslid = _unslide(pc, slide)
            pending_trap = {"key": f"{proc}  exc={exc} code={c0}  pc={unslid}", "msg": ""}
            continue

        m_abort = USERABORT_RE.search(line)
        if m_abort:
            proc, pid_s, slide, frames_s = m_abort.groups()
            proc_pids[proc].add(int(pid_s))
            frames = re.findall(r"0x[0-9a-fA-F]+", frames_s or "")
            top = _unslide(frames[0], slide) if frames else "unknown"
            hint = f'  "{_norm_reason(last_hint)[:70]}"' if last_hint else ""
            buckets["userabort"][f"{proc}  top={top}{hint}"] += 1
            last_hint = ""
            continue

        m_pay = PAYLOAD_RE.search(line)
        if m_pay:
            buckets["payload_and_kills"][f"{m_pay.group(1)}  {_norm_reason(m_pay.group(2))}"] += 1
            continue

        m_jet = JETSAM_RE.search(line)
        if m_jet:
            who = m_jet.group(1) or _norm_reason(m_jet.group(2))
            buckets["payload_and_kills"][f"jetsam  {who}"] += 1
            continue

        m_exit = EXITED_DUE_RE.search(line)
        if m_exit:
            who = m_exit.group(1) or "?"
            if m_exit.group(2):
                proc_pids[who].add(int(m_exit.group(2)))
            buckets["payload_and_kills"][f"{who}  exited: {_norm_reason(m_exit.group(3))}"] += 1
            continue

        m_kill = SIGKILL_RE.search(line)
        if m_kill:
            who = m_kill.group(1) or "?"
            buckets["payload_and_kills"][f"{who}  kill: {_norm_reason(m_kill.group(3))}"] += 1
            continue

        m_gpu = GPU_RE.search(line)
        if m_gpu:
            buckets["gpu_faults"][_norm_reason(m_gpu.group(1))] += 1
            continue

        m_pon = PON_RE.search(line)
        if m_pon:
            buckets["pon_and_panics"][_norm_reason(m_pon.group(1))] += 1

    flush_trap()

    for ips_path in ips_files:
        parsed = parse_ips_file(ips_path)
        if parsed:
            buckets["ips_crashes"][parsed] += 1

    restarts = {
        proc: sorted(pids)
        for proc, pids in sorted(proc_pids.items())
        if proc in watched_set and len(pids) > 1
    }
    totals = {name: sum(cnt.values()) for name, cnt in buckets.items()}
    totals["watched_restarts"] = len(restarts)
    totals["shell_connects"] = shell_connects
    totals["no_system_apps"] = no_sys_apps
    return {
        "buckets": {k: sorted(v.items(), key=lambda kv: (-kv[1], kv[0])) for k, v in buckets.items()},
        "restarts": restarts,
        "totals": totals,
    }


def load_targets(targets, extra_ips=()):
    chunks = []
    ips_files = []
    seen_runs = set()
    seen_files = set()
    seen_ips = set()

    def add_ips(path):
        rp = path.resolve()
        if rp not in seen_ips:
            seen_ips.add(rp)
            ips_files.append(path)

    for raw in targets:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"path not found: {raw}")
        if p.is_dir():
            for ips_path in sorted(p.glob("*.ips")):
                add_ips(ips_path)
            rd = Path(summary.round_dir(str(p)))
            run_dir = rd / "run"
            merge_dir = run_dir if run_dir.is_dir() else (p if any(p.glob("s*.log*")) else None)
            if merge_dir is not None:
                rm = merge_dir.resolve()
                if rm not in seen_runs:
                    seen_runs.add(rm)
                    chunks.append(summary.merged_log(str(merge_dir)))
        elif p.suffix == ".ips":
            add_ips(p)
        else:
            rp = p.resolve()
            if rp not in seen_files:
                seen_files.add(rp)
                chunks.append(read_text_file(p))

    for raw in extra_ips:
        p = Path(raw)
        if not p.exists():
            raise FileNotFoundError(f"path not found: {raw}")
        if p.is_dir():
            for ips_path in sorted(p.glob("*.ips")):
                add_ips(ips_path)
        else:
            add_ips(p)
    return "\n".join(c for c in chunks if c), ips_files


def format_report(result, top_n=30, baseline=None):
    titles = [
        ("usertrap", "usertrap exceptions (proc, exc, code, pc)"),
        ("userabort", "userabort aborts (proc, top frame, hint)"),
        ("ips_crashes", ".ips crash reports"),
        ("payload_and_kills", "payload aborts, SIGKILL, exits, and jetsam"),
        ("gpu_faults", "GPU stalls, hangs, SMMU faults, and AIRFAIL"),
        ("pon_and_panics", "PMIC PON resets, panics, APFS write errors, and loader returns"),
    ]
    out = []
    base_maps = {k: dict(v) for k, v in baseline["buckets"].items()} if baseline else {}
    for key, title in titles:
        out.append(f"\n== {title}")
        items = result["buckets"][key]
        shown = items if top_n is None else items[:top_n]
        for label, count in shown:
            if baseline is not None:
                bcount = base_maps.get(key, {}).get(label, 0)
                delta = count - bcount
                tag = "NEW" if bcount == 0 else f"{delta:+d}"
                out.append(f"  {count:5d} (base {bcount:4d}, {tag:>5s})  {label}")
            else:
                out.append(f"  {count:5d}  {label}")
        if baseline is not None:
            cur_keys = {k for k, _ in items}
            for label, bcount in sorted(base_maps.get(key, {}).items(), key=lambda kv: (-kv[1], kv[0])):
                if label not in cur_keys:
                    out.append(f"      0 (base {bcount:4d},  GONE)  {label}")

    out.append("\n== watched daemon restarts (distinct PIDs > 1)")
    for proc, pids in result["restarts"].items():
        out.append(f"  {len(pids):3d} pids  {proc}: {', '.join(str(x) for x in pids[:10])}")
    if result["totals"]["no_system_apps"]:
        out.append(
            f"  shell_connects={result['totals']['shell_connects']} "
            f"no_system_apps={result['totals']['no_system_apps']}"
        )

    t = result["totals"]
    out.append("\n== totals")
    out.append(
        f"usertrap={t['usertrap']} userabort={t['userabort']} ips={t['ips_crashes']} "
        f"kills={t['payload_and_kills']} gpu={t['gpu_faults']} pon_panic={t['pon_and_panics']} "
        f"restarts={t['watched_restarts']}"
    )
    return "\n".join(out) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("targets", nargs="+", help="log file(s), round dir(s), or .ips path(s)")
    parser.add_argument("--ips", action="append", default=[], help="additional .ips file or directory")
    parser.add_argument("--top", type=int, default=30, help="max entries per section (default 30)")
    parser.add_argument("--all", action="store_true", help="show every entry in each section")
    parser.add_argument("--baseline", help="optional baseline log/round/.ips path for count diffs")
    parser.add_argument("--json", action="store_true", dest="as_json", help="emit JSON report")
    args = parser.parse_args(argv)
    if args.top < 1:
        parser.error("--top must be positive")
    try:
        text, ips_files = load_targets(args.targets, args.ips)
        result = triage_text(text, ips_files)
        base_res = None
        if args.baseline:
            btext, bips = load_targets([args.baseline])
            base_res = triage_text(btext, bips)
    except (OSError, ValueError) as exc:
        sys.exit(f"triage-log.py: {exc}")
    if args.as_json:
        payload = {"result": result, "baseline": base_res} if base_res is not None else result
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        sys.stdout.write(format_report(result, None if args.all else args.top, base_res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
