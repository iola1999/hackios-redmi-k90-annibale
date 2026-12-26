#!/usr/bin/env python3
"""Thermal-resilient interleaved A/B benchmark comparator (BASE HEAD HEAD BASE ...).

Usage:
  Live interleaved command runs:
    python3 tools/k90auto/bench-compare.py [--rounds N] [--warmup W] [--limit PCT]
                                           [--higher-is-better] [--summary FILE] [--json]
                                           --base-cmd CMD --head-cmd CMD

  Offline paired metric files (plain `<metric> <val> [ms|fps]` or JSON, incl. ui-fps --json):
    python3 tools/k90auto/bench-compare.py [--limit PCT] [--higher-is-better]
                                           [--summary FILE] [--json]
                                           --base-runs F1 F2 ... --head-runs G1 G2 ...

Interleaving (BASE HEAD, then HEAD BASE, repeating) cancels slow thermal drift and host
load variance. A metric is flagged as regressed only when BOTH its median AND its best
run (fastest for lower-is-better, highest for higher-is-better) degrade strictly beyond
--limit percent. Arithmetic uses Decimal so exact boundary values never suffer float drift.
Exits 0 when no metric regressed, 1 on any regression or invalid run.
"""
import argparse
from decimal import Decimal, InvalidOperation
import json
import math
import shlex
import subprocess
import sys
from pathlib import Path
import re

METRIC_LINE_RE = re.compile(
    r"^\s*([A-Za-z0-9_./:-][^\t=]*?)(?:\s*=\s*|\s+)"
    r"(-?[0-9]+(?:\.[0-9]+)?|[+-]?(?i:inf(?:inity)?|nan))\s*(ms|us|s|fps)?\s*$"
)


def _validate_decimal(name, raw_text):
    try:
        fval = float(raw_text)
    except ValueError as exc:
        raise ValueError(f"metric {name!r}: invalid number {raw_text!r}") from exc
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f"metric {name!r}: must be finite and positive, got {raw_text!r}")
    try:
        dec = Decimal(str(raw_text))
    except InvalidOperation as exc:
        raise ValueError(f"metric {name!r}: invalid decimal {raw_text!r}") from exc
    if not dec.is_finite() or dec <= 0:
        raise ValueError(f"metric {name!r}: must be finite and positive, got {raw_text!r}")
    return dec


def _flatten_json(obj, prefix="", out=None):
    if out is None:
        out = {}
    if isinstance(obj, dict):
        # Special-case ui-fps.py --json schema so scene FPS & P95 metrics flatten cleanly.
        if "scenes" in obj and isinstance(obj["scenes"], dict) and not prefix:
            for scene, sdata in obj["scenes"].items():
                all_sub = (sdata.get("subgroups") or {}).get("all") if isinstance(sdata, dict) else None
                if not isinstance(all_sub, dict):
                    continue
                for phase in ("moving", "post_release", "touch_anim"):
                    pdata = all_sub.get(phase)
                    if not isinstance(pdata, dict):
                        continue
                    for field in ("fps", "p50_ms", "p95_ms", "p99_ms", "max_ms"):
                        val = pdata.get(field)
                        if isinstance(val, (int, float)) and not isinstance(val, bool) and val > 0:
                            out[f"{scene}.{phase}.{field}"] = _validate_decimal(f"{scene}.{phase}.{field}", str(val))
            if out:
                return out
        for k, v in obj.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                _flatten_json(v, key, out)
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                out[key] = _validate_decimal(key, str(v))
    return out


def parse_metrics(text, source="<input>"):
    """Parse `<metric> <val> [unit]` lines or a JSON object into {name: Decimal}."""
    stripped = text.strip()
    if not stripped:
        raise ValueError(f"{source}: empty output")
    if stripped.startswith("{"):
        try:
            obj = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{source}: invalid JSON: {exc}") from exc
        metrics = _flatten_json(obj)
        if not metrics:
            raise ValueError(f"{source}: JSON contained no positive numeric metrics")
        return metrics

    metrics = {}
    for line in text.splitlines():
        m = METRIC_LINE_RE.match(line)
        if not m:
            continue
        name = m.group(1).strip()
        val_s = m.group(2)
        if name in metrics:
            raise ValueError(f"{source}: duplicate metric {name!r}")
        metrics[name] = _validate_decimal(name, val_s)
    if not metrics:
        raise ValueError(f"{source}: no metrics parsed")
    return metrics


def run_command(cmd_str, timeout_s=300):
    argv = shlex.split(cmd_str)
    if not argv:
        raise ValueError("empty command")
    proc = subprocess.run(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
        timeout=timeout_s,
    )
    if proc.returncode != 0:
        tail = proc.stdout[-1500:]
        raise ValueError(f"{cmd_str!r}: exit status {proc.returncode}:\n{tail}")
    return parse_metrics(proc.stdout, source=cmd_str)


def summarize_samples(name, samples, higher_is_better=False):
    if not samples:
        raise ValueError(f"metric {name!r}: no samples")
    ordered = sorted(samples)
    n = len(ordered)
    mid = ordered[(n - 1) // 2 : n // 2 + 1]
    if not math.isfinite(sum(float(x) for x in mid)):
        raise ValueError(f"metric {name!r}: median overflow")
    median = sum(mid) / Decimal(len(mid))
    best = ordered[-1] if higher_is_better else ordered[0]
    return median, best


def compare_series(base_runs, head_runs, limit_pct, higher_is_better=False):
    """Compare paired lists of {metric: Decimal} runs under the dual median+best regression gate."""
    if not base_runs or not head_runs or len(base_runs) != len(head_runs):
        raise ValueError("base and head must have equal non-zero run counts")
    names = list(base_runs[0].keys())
    expected = set(names)
    for label, runs in (("base", base_runs), ("head", head_runs)):
        for idx, run in enumerate(runs):
            if set(run.keys()) != expected:
                raise ValueError(
                    f"{label} run {idx}: metric set {sorted(run.keys())} != expected {sorted(expected)}"
                )

    limit = Decimal(str(limit_pct))
    rows = []
    regressed = []
    for name in names:
        b_samples = [r[name] for r in base_runs]
        h_samples = [r[name] for r in head_runs]
        bm, bb = summarize_samples(name, b_samples, higher_is_better=higher_is_better)
        hm, hb = summarize_samples(name, h_samples, higher_is_better=higher_is_better)
        dm = (hm - bm) * Decimal(100) / bm
        db = (hb - bb) * Decimal(100) / bb
        if higher_is_better:
            bad = dm < -limit and db < -limit
        else:
            bad = dm > limit and db > limit
        if bad:
            regressed.append(name)
        rows.append({
            "metric": name,
            "base_median": bm,
            "head_median": hm,
            "delta_median_pct": dm,
            "base_best": bb,
            "head_best": hb,
            "delta_best_pct": db,
            "regressed": bad,
        })
    return rows, regressed


def execute_interleaved(base_cmd, head_cmd, rounds, warmup=1, timeout_s=300):
    """Run optional warmup then alternate BASE/HEAD and HEAD/BASE across rounds."""
    expected = None
    for _ in range(warmup):
        expected = set(run_command(base_cmd, timeout_s).keys())
    base_runs, head_runs = [], []
    for i in range(rounds):
        order = (("base", base_cmd), ("head", head_cmd)) if i % 2 == 0 else (("head", head_cmd), ("base", base_cmd))
        for which, cmd in order:
            metrics = run_command(cmd, timeout_s)
            if expected is None:
                expected = set(metrics.keys())
            elif set(metrics.keys()) != expected:
                raise ValueError(f"{which} round {i}: metrics {sorted(metrics)} != {sorted(expected)}")
            (base_runs if which == "base" else head_runs).append(metrics)
    return base_runs, head_runs


def format_table(rows, rounds, limit_pct, higher_is_better, regressed, unit=""):
    best_col = "highest" if higher_is_better else "fastest"
    header = ("metric", "base median", "head median", "delta", f"base {best_col}", f"head {best_col}", "delta", "")
    suffix = f" {unit}" if unit else ""
    cells = [header]
    for r in rows:
        cells.append((
            r["metric"],
            f"{r['base_median']:.2f}{suffix}",
            f"{r['head_median']:.2f}{suffix}",
            f"{r['delta_median_pct']:+.1f}%",
            f"{r['base_best']:.2f}{suffix}",
            f"{r['head_best']:.2f}{suffix}",
            f"{r['delta_best_pct']:+.1f}%",
            "regressed" if r["regressed"] else "",
        ))
    widths = [max(len(row[i]) for row in cells) for i in range(len(header))]
    text_lines = ["  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip() for row in cells]
    verdict = (
        f"regressed beyond {limit_pct:g}%: {', '.join(regressed)}"
        if regressed
        else f"no regression beyond {limit_pct:g}%"
    )
    text_lines.append(f"{rounds} rounds each (interleaved); {verdict}")

    md_lines = [
        "### Benchmark comparison (base vs head)",
        "",
        "| " + " | ".join(header) + " |",
        "|" + " --- |" * len(header),
    ]
    for row in cells[1:]:
        md_lines.append("| " + " | ".join(row) + " |")
    md_lines.append("")
    md_lines.append(f"{rounds} rounds each (interleaved BASE/HEAD, HEAD/BASE). Verdict: {verdict}.")
    return "\n".join(text_lines) + "\n", "\n".join(md_lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rounds", type=int, default=10, help="paired runs per build (default 10)")
    ap.add_argument("--warmup", type=int, default=1, help="discarded warmup runs on base (default 1)")
    ap.add_argument("--limit", type=float, default=15.0, help="regression threshold percent (default 15.0)")
    ap.add_argument("--timeout", type=int, default=300, help="per-run command timeout seconds")
    ap.add_argument("--higher-is-better", action="store_true", help="treat higher values (e.g. fps) as better")
    ap.add_argument("--unit", default="", help="optional display unit label (e.g. ms or fps)")
    ap.add_argument("--summary", help="append Markdown table to FILE")
    ap.add_argument("--json", action="store_true", dest="as_json", help="emit JSON report")
    ap.add_argument("--base-cmd", help="command string producing base metrics")
    ap.add_argument("--head-cmd", help="command string producing head metrics")
    ap.add_argument("--base-runs", nargs="+", help="offline metric files for base")
    ap.add_argument("--head-runs", nargs="+", help="offline metric files for head")
    args = ap.parse_args(argv)

    if args.rounds < 1:
        ap.error("--rounds must be at least 1")
    if args.warmup < 0:
        ap.error("--warmup must be non-negative")
    if not math.isfinite(args.limit) or args.limit < 0:
        ap.error("--limit must be finite and non-negative")

    try:
        if args.base_runs or args.head_runs:
            if not (args.base_runs and args.head_runs):
                ap.error("provide both --base-runs and --head-runs")
            base_runs = [parse_metrics(Path(p).read_text(encoding="utf-8", errors="replace"), p) for p in args.base_runs]
            head_runs = [parse_metrics(Path(p).read_text(encoding="utf-8", errors="replace"), p) for p in args.head_runs]
            rounds = len(base_runs)
        elif args.base_cmd and args.head_cmd:
            base_runs, head_runs = execute_interleaved(
                args.base_cmd, args.head_cmd, args.rounds, warmup=args.warmup, timeout_s=args.timeout
            )
            rounds = args.rounds
        else:
            ap.error("specify --base-cmd/--head-cmd or --base-runs/--head-runs")
        rows, regressed = compare_series(base_runs, head_runs, args.limit, higher_is_better=args.higher_is_better)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"bench-compare.py: {exc}")

    text_out, md_out = format_table(rows, rounds, args.limit, args.higher_is_better, regressed, unit=args.unit)
    if args.summary:
        with open(args.summary, "a", encoding="utf-8") as fh:
            fh.write(md_out)
    if args.as_json:
        payload = {
            "rounds": rounds,
            "limit_pct": args.limit,
            "higher_is_better": args.higher_is_better,
            "regressed": regressed,
            "rows": [
                {k: (float(v) if isinstance(v, Decimal) else v) for k, v in r.items()}
                for r in rows
            ],
        }
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        sys.stdout.write(text_out)
    return 1 if regressed else 0


if __name__ == "__main__":
    sys.exit(main())
