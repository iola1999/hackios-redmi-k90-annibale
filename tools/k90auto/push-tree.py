#!/usr/bin/env python3
"""Copy a host directory into a directory on the phone over USB while iOS runs.

usage: tools/k90auto/push-tree.py ROUND_DIR|- LOCAL_DIR DEVICE_DIR [--force] [--verify-only]

Every file under LOCAL_DIR goes to the same relative path under DEVICE_DIR, an absolute path on
the Data volume (/private/var/...). mkdir -p creates DEVICE_DIR and the subdirectories first;
then the files go one by one, in pieces of at most 15 MiB, through the kernel inbox and annsh
"pull" into /private/var/tmp/annibale-tpiece, and "mv" renames each into place (devpush.py).
A file already at its size on the phone is skipped; --force sends it again. Afterwards every
file's size on the phone is compared with the host's; --verify-only does only that. annsh has
no hash command, so contents are not compared on the phone.

ROUND_DIR is used as rsh.py uses it: the pieces and commands go through run-auto.py while it runs
the round, and directly with fastboot for a round left running-held or for "-". No sshd is needed.

Paths may not contain blanks (annsh splits words on them), empty files cannot be sent (the loader
refuses an empty push), and Finder's .DS_Store files are left out.

Exit status: 0 when every file is on the phone at its size, 1 when a transfer or the check failed,
2 for bad arguments or a round that is not running.
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import devpush  # noqa: E402

TAG = "push-tree"
TEMP = "/private/var/tmp/annibale-tpiece"
LEFT_OUT = {".DS_Store"}


def local_files(root):
    """(relative posix path, size) of every file under ROOT, sorted; a symlink to a file counts
    as that file, a symlinked directory is not entered."""
    files = []
    for dirpath, _, names in os.walk(root):
        for name in names:
            path = Path(dirpath) / name
            if name not in LEFT_OUT and path.is_file():
                files.append((path.relative_to(root).as_posix(), path.stat().st_size))
    return sorted(files)


def main():
    flags = {"--force", "--verify-only"}
    args = [a for a in sys.argv[1:] if a not in flags]
    if len(args) != 3 or any(a.startswith("--") for a in args):
        print(__doc__.strip())
        return 2
    round_dir, local, device = args[0], Path(args[1]), args[2]
    force, verify_only = "--force" in sys.argv[1:], "--verify-only" in sys.argv[1:]
    if not local.is_dir():
        print(f"{TAG}: {local} is not a directory")
        return 2
    if not device.startswith("/") or not device.rstrip("/") or any(c.isspace() for c in device):
        print(f"{TAG}: DEVICE_DIR must be an absolute path below / without blanks, not '{device}'")
        return 2
    device = device.rstrip("/")
    if devpush.channel(round_dir) is None:
        print(f"{TAG}: {round_dir} is not a running round (run/ missing, or run/reboot.json "
              f"does not say running-held); pass a running ROUND_DIR or '-'")
        return 2

    files = local_files(local)
    if not files:
        print(f"{TAG}: no files under {local}")
        return 2
    refused = [(rel, "blank in the path") for rel, _ in files if any(c.isspace() for c in rel)]
    refused += [(rel, "empty file") for rel, size in files if size == 0]
    for rel, why in refused:
        print(f"{TAG}: cannot send {rel}: {why}")
    if refused:
        return 2

    total = sum(size for _, size in files)
    pieces = sum((size + devpush.PIECE - 1) // devpush.PIECE for _, size in files)
    print(f"{TAG}: {len(files)} files, {total / 1e6:.1f} MB in {pieces} piece(s), {local} -> {device}")
    ok = verify_only or devpush.push_tree(round_dir, local, device, files, force, TEMP, TAG)
    ok = ok and devpush.verify_tree(round_dir, device, files, TAG)
    print(f"{TAG}: sizes only: annsh has no hash command, so contents were not compared on the phone")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
