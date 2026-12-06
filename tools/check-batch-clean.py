#!/usr/bin/env python3
"""Check that a batch released its scratch directories and Git worktrees."""
import argparse
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def check(paths, repos):
    leftovers = set()
    for path in paths:
        try:
            path.lstat()
        except FileNotFoundError:
            continue
        leftovers.add(f"scratch path still exists: {path}")

    roots = [path.resolve() for path in paths]
    for repo in repos:
        if not (repo / ".git").exists():
            continue
        listing = subprocess.check_output(
            ["git", "-C", repo, "worktree", "list", "--porcelain", "-z"]
        )
        for field in listing.split(b"\0"):
            if field.startswith(b"worktree "):
                tree = Path(os.fsdecode(field[len(b"worktree "):])).resolve()
                if any(root == tree or root in tree.parents for root in roots):
                    leftovers.add(f"worktree still registered in {repo.name}: {tree}")
    for message in sorted(leftovers):
        print(message, file=sys.stderr)
    return 1 if leftovers else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, help="scratch paths owned by this batch")
    args = parser.parse_args()
    try:
        return check(args.paths, [ROOT, ROOT / "hackios-xnu-kernel", ROOT / "hackios-xnu-userland"])
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"batch cleanup check failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
