#!/usr/bin/env python3
"""Scan source files for non-SPDX inline license & copyright notices to maintain NOTICES files.

Usage:
  python3 tools/release/source-terms.py [--root DIR] [--include-spdx] [--json]
                                        [--check-notices FILE] [PATH ...]
  git -C hackios-xnu-kernel ls-files | python3 tools/release/source-terms.py --root hackios-xnu-kernel -
  python3 tools/release/source-terms.py --git-tracked hackios-xnu-kernel [--check-notices hackios-xnu-kernel/NOTICES.md]

Reads only the first 40 KiB of each regular text file, skips binary files and files with an
explicit SPDX-License-Identifier (unless --include-spdx is set), extracts the comment block
starting at the first copyright holder line, preserves wrapped copyright lines, and groups
files that share identical normalized license terms.
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

READ_LIMIT = 40960
SPDX_RE = re.compile(r"SPDX-License-Identifier\s*:")
COMMENT_LINE_RE = re.compile(r"^\s*(/\*|\*|//|#|;|--)")
MARKER_STRIP_RE = re.compile(r"^\s*(?:/\*+|\*+(?!/)|//+|#+|;+|--)\s?")
BLOCK_CLOSE_RE = re.compile(r"\s*\*+/\s*$")
HOLDER_LINE_RE = re.compile(
    r"(?i)^\s*(?:copyright\s*(?:\(c\)|©|\d|by\b)|\(c\)\s*\d|©\s*\d)"
)
TERMS_RE = re.compile(
    r"(?i)\b(?:permission|redistribution|licen[cs]e|warranty|apache|bsd|mit|gnu|gpl|lgpl|apsl|isc|mpl)\b"
)


def extract_source_terms(text, *, include_spdx=False):
    """Extract (block_text, normalized_terms_key, holder_lines) or None if skipped/absent."""
    if not include_spdx and SPDX_RE.search(text):
        return None

    start_pos = None
    in_block = False
    offset = 0
    for raw_line in text.splitlines(True):
        stripped = MARKER_STRIP_RE.sub("", raw_line)
        is_comment = in_block or bool(COMMENT_LINE_RE.match(raw_line))
        if is_comment and HOLDER_LINE_RE.match(stripped):
            start_pos = offset
            break
        open_idx = raw_line.rfind("/*")
        close_idx = raw_line.rfind("*/")
        if open_idx >= 0 and close_idx < open_idx:
            in_block = True
        elif close_idx >= 0:
            in_block = False
        offset += len(raw_line)

    if start_pos is None:
        return None

    eol = text.find("\n", start_pos)
    first_line = text[start_pos:] if eol < 0 else text[start_pos:eol]
    in_block = in_block or first_line.lstrip().startswith("/*")

    extracted = []
    for raw_line in text[start_pos:].splitlines():
        if not in_block and not COMMENT_LINE_RE.match(raw_line):
            break
        end_idx = raw_line.find("*/") if in_block else -1
        piece = raw_line[: end_idx + 2] if end_idx != -1 else raw_line
        cleaned = MARKER_STRIP_RE.sub("", BLOCK_CLOSE_RE.sub("", piece)).rstrip()
        extracted.append(cleaned)
        if end_idx != -1:
            break

    holders = []
    terms_lines = []
    in_holder = False
    for line in extracted:
        if HOLDER_LINE_RE.match(line):
            in_holder = True
            holders.append(line.strip())
        elif in_holder and line.strip() and not TERMS_RE.search(line):
            holders[-1] = holders[-1] + " " + line.strip()
        else:
            in_holder = False
            terms_lines.append(line)

    terms_body = "\n".join(terms_lines)
    if not TERMS_RE.search(terms_body):
        return None
    norm_key = " ".join(terms_body.split()).lower()
    return "\n".join(extracted).strip("\n"), norm_key, holders


def _is_binary(sample_bytes):
    return b"\x00" in sample_bytes


def _display_path(path, root):
    p = Path(path).resolve()
    if root is not None:
        try:
            return p.relative_to(Path(root).resolve()).as_posix()
        except ValueError:
            pass
    return Path(path).as_posix()


def collect_paths(args):
    paths = []
    if args.git_tracked:
        repo = Path(args.git_tracked).resolve()
        out = subprocess.check_output(["git", "-C", str(repo), "ls-files"], text=True)
        for rel in out.splitlines():
            if rel:
                paths.append(repo / rel)
    for item in args.paths:
        if item == "-":
            base = Path(args.root).resolve() if args.root else Path.cwd()
            for raw in sys.stdin.read().splitlines():
                raw = raw.strip()
                if not raw:
                    continue
                cand = Path(raw)
                paths.append(cand if cand.is_absolute() else base / cand)
        else:
            p = Path(item)
            if p.is_dir():
                for dirpath, dirnames, filenames in os.walk(p):
                    dirnames[:] = sorted(d for d in dirnames if d not in (".git", "out", "build", "BUILD", "xnu-src"))
                    for fn in sorted(filenames):
                        paths.append(Path(dirpath) / fn)
            else:
                paths.append(p)
    return paths


def scan_files(paths, *, root=None, include_spdx=False):
    groups = {}
    scanned = 0
    for path in paths:
        p = Path(path)
        if not p.is_file():
            continue
        try:
            with p.open("rb") as fh:
                raw = fh.read(READ_LIMIT)
        except OSError:
            continue
        if _is_binary(raw):
            continue
        scanned += 1
        text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n")
        found = extract_source_terms(text, include_spdx=include_spdx)
        if not found:
            continue
        block, key, holders = found
        rel = _display_path(p, root)
        if key not in groups:
            groups[key] = {"body": block, "files": [], "holders": set()}
        groups[key]["files"].append(rel)
        groups[key]["holders"].update(holders)

    ordered = []
    for key, entry in groups.items():
        ordered.append({
            "files": entry["files"],
            "holders": sorted(entry["holders"]),
            "body": entry["body"],
            "key": key,
        })
    return scanned, ordered


def check_notices(groups, notices_path):
    """Return list of groups whose copyright holders or distinctive terms are missing from notices_path."""
    notices_text = Path(notices_path).read_text(encoding="utf-8", errors="replace")
    notices_norm = " ".join(notices_text.split()).lower()
    missing = []
    for g in groups:
        # Consider covered if the full normalized terms snippet or every extracted holder line appears.
        snippet = g["key"][:120]
        if snippet and snippet in notices_norm:
            continue
        uncovered = [h for h in g["holders"] if " ".join(h.split()).lower() not in notices_norm]
        if uncovered:
            missing.append({"first_file": g["files"][0], "count": len(g["files"]), "uncovered_holders": uncovered})
    return missing


def format_text(groups):
    parts = []
    for g in groups:
        extra = f" and {len(g['files']) - 1} more" if len(g["files"]) > 1 else ""
        parts.append(f"--- {g['files'][0]}{extra}")
        parts.append(g["body"])
        parts.append("")
    return "\n".join(parts)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", help="files, directories, or '-' for stdin path list")
    ap.add_argument("--git-tracked", metavar="REPO", help="scan `git ls-files` of REPO")
    ap.add_argument("--root", metavar="DIR", help="strip DIR prefix from printed paths")
    ap.add_argument("--include-spdx", action="store_true", help="also extract headers from SPDX-tagged files")
    ap.add_argument("--check-notices", metavar="FILE", help="verify discovered terms/holders appear in FILE")
    ap.add_argument("--json", action="store_true", dest="as_json", help="emit JSON report")
    args = ap.parse_args(argv)

    root = args.root or args.git_tracked
    paths = collect_paths(args)
    if not paths:
        ap.error("no input paths given (pass PATH..., --git-tracked REPO, or '-')")

    scanned, groups = scan_files(paths, root=root, include_spdx=args.include_spdx)
    missing = check_notices(groups, args.check_notices) if args.check_notices else []

    if args.as_json:
        payload = {
            "scanned_files": scanned,
            "distinct_terms": len(groups),
            "groups": [{k: v for k, v in g.items() if k != "key"} for g in groups],
        }
        if args.check_notices:
            payload["missing_from_notices"] = missing
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        sys.stdout.write(format_text(groups))
        if missing:
            sys.stderr.write(f"source-terms.py: {len(missing)} notice group(s) not covered in {args.check_notices}:\n")
            for item in missing:
                sys.stderr.write(f"  {item['first_file']} ({item['count']} files): {item['uncovered_holders'][0]}\n")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
