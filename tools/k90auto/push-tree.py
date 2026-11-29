#!/usr/bin/env python3
"""Copy a host directory into a directory on the phone over USB while iOS runs.

usage: tools/k90auto/push-tree.py ROUND_DIR|- LOCAL_DIR DEVICE_DIR [--owner UID:GID]
       tools/k90auto/push-tree.py ROUND_DIR|- LOCAL_DIR DEVICE_DIR --per-file [--force]
       tools/k90auto/push-tree.py ROUND_DIR|- LOCAL_DIR DEVICE_DIR --verify-only

Every file and directory under LOCAL_DIR goes to the same relative path under DEVICE_DIR, an
absolute path on the Data volume (/private/var/...). By default the tree travels as one ustar
archive in pieces of at most 15 MiB through the kernel inbox and annsh "pull" into
/private/var/tmp/annibale-tree.tar, and annsh "untar" unpacks it into DEVICE_DIR (mkdir -p) and
removes the archive, also after a failure. Files already on the phone are replaced. Empty files and
empty directories go too. Every entry gets the owner UID:GID (default 0:0, root, as annsh's own
files) and the host's mtime; directories get mode 755, files 755 when they have an execute bit on
the host and 644 otherwise. untar reports the counts and the CRC-32 of the archive it read, and
they have to match the archive that was sent (devpush.py).

--per-file is the older transfer, for a root image whose annsh has no untar: mkdir -p first, then
each file in pieces into /private/var/tmp/annibale-tpiece and an annsh "mv" into place, five
round trips per file. A file already at its size on the phone is skipped; --force sends it again.
It cannot send empty files (the loader refuses an empty push), and afterwards every file's size
on the phone is compared with the host's.

--verify-only compares the sizes on the phone with the host's (annsh "ls" per directory) and
sends nothing.

ROUND_DIR is used as rsh.py uses it: the pieces and commands go through run-auto.py while it runs
the round, and directly with fastboot for a round left running-held or for "-". No sshd is needed.

Paths may not contain blanks (annsh splits words on them), and Finder's .DS_Store files are left
out. A symlink to a file counts as that file; a symlinked directory is left out.

Exit status: 0 when the tree is on the phone, 1 when a transfer or the check failed, 2 for bad
arguments or a round that is not running.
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
ARCHIVE = "/private/var/tmp/annibale-tree.tar"
LEFT_OUT = {".DS_Store"}


def local_tree(root):
    """Directories (relative posix paths) and files ((relative posix path, size)) under ROOT,
    each sorted."""
    dirs, files = [], []
    for dirpath, dirnames, names in os.walk(root):
        here = Path(dirpath)
        dirs += [(here / d).relative_to(root).as_posix() for d in dirnames if not (here / d).is_symlink()]
        for name in names:
            path = here / name
            if name not in LEFT_OUT and path.is_file():
                files.append((path.relative_to(root).as_posix(), path.stat().st_size))
    return sorted(dirs), sorted(files)


def parse_owner(text):
    try:
        uid, gid = (int(part) for part in text.split(":"))
    except ValueError:
        return None
    return (uid, gid) if uid >= 0 and gid >= 0 else None


def main():
    argv = sys.argv[1:]
    owner, owner_given = (0, 0), "--owner" in argv
    if owner_given:
        at = argv.index("--owner")
        owner = parse_owner(argv[at + 1]) if at + 1 < len(argv) else None
        del argv[at:at + 2]
    flags = {"--force", "--verify-only", "--per-file"}
    args = [a for a in argv if a not in flags]
    force, verify_only, per_file = ("--force" in argv, "--verify-only" in argv, "--per-file" in argv)
    bad_mix = (owner_given and (per_file or verify_only)) or (verify_only and per_file)
    if len(args) != 3 or any(a.startswith("--") for a in args) or owner is None or bad_mix:
        print(__doc__.strip())
        return 2
    round_dir, local, device = args[0], Path(args[1]), args[2]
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

    dirs, files = local_tree(local)
    if not files:
        print(f"{TAG}: no files under {local}")
        return 2
    names = dirs + [rel for rel, _ in files]
    refused = [(rel, "blank in the path") for rel in names if any(c.isspace() for c in rel)]
    if per_file:
        refused += [(rel, "empty file (use the archive transfer)") for rel, size in files if size == 0]
    for rel, why in refused:
        print(f"{TAG}: cannot send {rel}: {why}")
    if refused:
        return 2

    total = sum(size for _, size in files)
    print(f"{TAG}: {len(files)} files, {total / 1e6:.1f} MB, {local} -> {device}")
    if verify_only or per_file:
        ok = verify_only or devpush.push_tree(round_dir, local, device, files, force, TEMP, TAG)
        ok = ok and devpush.verify_tree(round_dir, device, files, TAG)
        print(f"{TAG}: sizes only: annsh has no hash command, so contents were not compared on the phone")
    else:
        entries = sorted([(d, None) for d in dirs] + files, key=lambda entry: entry[0])
        ok = devpush.push_archive(round_dir, local, device, entries, owner, ARCHIVE, TAG)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
