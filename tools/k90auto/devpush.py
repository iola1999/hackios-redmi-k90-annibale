#!/usr/bin/env python3
"""Copy host files into the file system of the iOS a round is running, over the USB fastboot channel.

Shared by push-weights.py and push-tree.py; not a command of its own.

Each file goes in pieces of at most PIECE bytes through the kernel's 16 MB inbox: the piece is
pushed ("oem push", then "stage"), annsh "pull TEMP OFFSET" writes it into a short temporary path,
and once every piece is there "mv TEMP REMOTE" gives the file its own name. The pull line has to
fit one 119-byte "oem sh" command: rsh.py sends a longer or multi-line command through the same
inbox, which would replace the piece waiting there. mkdir, ls and mv may be longer, because no
piece is waiting when they run. TEMP has to be on the file system of the target for the rename;
/private/var/tmp is on the Data volume with the rest of /private/var.

The pieces travel the way rsh.py's commands do: through run-auto.py's push requests
(ROUND_DIR/run/push-request-*.txt) while it runs the round, and directly with fastboot for a round
it left running-held (run/reboot.json) or for "-". Only one process may talk to the device then.

Files are compared by size only: annsh has no hash command. A file already at its size on the
phone is skipped unless force is set.
"""
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIECE = 15 << 20      # below the kernel's 16 MB inbox (LOADER_INBOX_SIZE in loader_return.c)
CMD_LIMIT = 119       # bytes of one "oem sh" command (AGENTS.md section 5)

_spec = importlib.util.spec_from_file_location("install_ipa", HERE / "install-ipa.py")
ipa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ipa)
find_running_round = ipa.find_running_round


def rsh(round_dir, *words):
    """rsh.py run for one command: returncode is the command's exit status (2 when it could not
    be sent, 3 when its output did not end), stdout its output lines."""
    return subprocess.run([sys.executable, str(HERE / "rsh.py"), str(round_dir), *words],
                          capture_output=True, text=True)


def channel(round_dir):
    """"relay" while run-auto.py runs the round, "direct" for "-" or a round left running-held,
    None for a round that has ended (or a directory that is no round)."""
    if str(round_dir) == "-":
        return "direct"
    run = Path(round_dir) / "run"
    if not run.is_dir():
        return None
    try:
        left = json.loads((run / "reboot.json").read_text()).get("left")
    except FileNotFoundError:
        return "relay"
    except (OSError, ValueError, AttributeError):
        return None
    return "direct" if left == "running-held" else None


def push(round_dir, data):
    """One piece into the kernel's inbox. install-ipa.py's push sends it directly only for "-",
    so a running-held round is handed over as "-"."""
    return ipa.push("-" if channel(round_dir) == "direct" else round_dir, data)


def parent(rel):
    return str(Path(rel).parent) if "/" in rel else ""


def remote_sizes(round_dir, root, dirs):
    """relpath -> size of what is already under ROOT, by listing each of DIRS (relative to ROOT,
    "" for ROOT itself); subdirectories map to -1."""
    sizes = {}
    for d in sorted(dirs):
        answer = rsh(round_dir, "ls", f"{root}/{d}" if d else root).stdout
        for line in answer.splitlines():
            parts = line.split()
            if len(parts) == 3 and parts[0] in ("f", "d"):
                sizes[f"{d}/{parts[2]}".strip("/")] = int(parts[1]) if parts[0] == "f" else -1
    return sizes


def push_tree(round_dir, local_root, remote_root, files, force, temp, tag):
    """FILES, (relative posix path, size) pairs under LOCAL_ROOT, to the same paths under
    REMOTE_ROOT. Prints progress lines starting with TAG and returns whether every file arrived."""
    widest = f"pull {temp} {max(size for _, size in files)}"
    if len(widest.encode("utf-8")) > CMD_LIMIT:
        print(f"{tag}: '{widest}' does not fit one {CMD_LIMIT}-byte oem sh command")
        return False
    dirs = {parent(rel) for rel, _ in files}
    existing = remote_sizes(round_dir, remote_root, dirs)
    mkdir_lines = [f"mkdir -p {remote_root}"] + [f"mkdir -p {remote_root}/{d}" for d in sorted(dirs) if d]
    made = rsh(round_dir, "\n".join(mkdir_lines))   # multi-line: staged through the inbox, no piece waits yet
    if made.returncode != 0:
        print(f"{tag}: mkdir under {remote_root} failed (rsh exit {made.returncode}):\n"
              f"{(made.stdout + made.stderr)[-300:]}")
        return False

    done = skipped = 0
    started = time.monotonic()
    for rel, size in files:
        if not force and existing.get(rel) == size:
            skipped += 1
            continue
        remote = f"{remote_root}/{rel}"
        print(f"{tag}: {rel} ({size / 1e6:.1f} MB, {(size + PIECE - 1) // PIECE} piece(s))")
        rsh(round_dir, "rm", temp)   # "pull TEMP OFFSET" does not truncate what an earlier file left
        with open(Path(local_root) / rel, "rb") as source:
            for at in range(0, size, PIECE):
                piece = source.read(PIECE)
                if not push(round_dir, piece):
                    print(f"{tag}: the piece at {at} of {rel} did not reach the phone")
                    return False
                answer = rsh(round_dir, "pull", temp, str(at)).stdout
                # the pull line names byte count, path and offset, success or not; a failure appends ": <error>"
                written = f"{len(piece)} bytes to {temp} at {at}"
                if written not in answer or ": " in answer.split(written, 1)[1].split("\n", 1)[0]:
                    print(f"{tag}: the phone did not write the piece at {at} of {rel}:\n{answer[-300:]}")
                    return False
        moved = rsh(round_dir, "mv", temp, remote)
        # positive confirmation: the annsh mv builtin says nothing on success, and a spawnp
        # failure's wording has already once slipped past a prefix check -- ask the directory
        present = remote_sizes(round_dir, remote_root, {parent(rel)})
        if present.get(rel) != size:
            print(f"{tag}: {rel} is {present.get(rel, 'absent')} after the move, not {size}\n"
                  f"{(moved.stdout + moved.stderr)[-300:]}")
            return False
        done += 1
    rate = sum(s for r, s in files if existing.get(r) != s or force) / 1e6 / max(time.monotonic() - started, 1)
    print(f"{tag}: {done} files pushed, {skipped} already in place ({rate:.1f} MB/s)")
    return True


def verify_tree(round_dir, remote_root, files, tag):
    """Whether every one of FILES is at its size under REMOTE_ROOT; prints up to ten that are not."""
    present = remote_sizes(round_dir, remote_root, {parent(rel) for rel, _ in files})
    missing = [(rel, size) for rel, size in files if present.get(rel) != size]
    if not missing:
        print(f"{tag}: verified: all {len(files)} files at their size in {remote_root}")
        return True
    print(f"{tag}: {len(missing)} of {len(files)} files missing or wrong-sized:")
    for rel, size in missing[:10]:
        print(f"  {rel}: {present.get(rel, 'absent')} vs {size}")
    return False
