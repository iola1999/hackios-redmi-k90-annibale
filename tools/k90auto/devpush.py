#!/usr/bin/env python3
"""Copy host files into the file system of the iOS a round is running, over the USB fastboot channel.

Shared by push-weights.py and push-tree.py; not a command of its own.

push_archive sends a whole tree as one ustar archive: its pieces go to TEMP the way a single
file's do below, the first with "pull TEMP" (which replaces whatever an earlier run left there),
and annsh "untar TEMP DIR" unpacks it and removes TEMP. untar's last line carries the counts, the
archive size and the CRC-32 the phone computed; they are compared with the archive that was sent.
Every annsh command and every piece is one host round trip, so a tree costs two per piece and one
for the unpacking, where push_tree costs five per file.

push_tree sends file by file. Each file goes in pieces of at most PIECE bytes through the kernel's
16 MB inbox: the piece is pushed ("oem push", then "stage"), annsh "pull TEMP OFFSET" writes it
into a short temporary path, and once every piece is there "mv TEMP REMOTE" gives the file its own
name. Files are compared by size only, and a file already at its size on the phone is skipped
unless force is set.

Both keep each pull line within one 119-byte "oem sh" command: rsh.py sends a longer or multi-line
command through the same inbox, which would replace the piece waiting there. mkdir, ls, mv and
untar may be longer, because no piece is waiting when they run. TEMP has to be on the file system
of the target for the renames; /private/var/tmp is on the Data volume with the rest of
/private/var.

The pieces travel the way rsh.py's commands do: through run-auto.py's push requests
(ROUND_DIR/run/push-request-*.txt) while it runs the round, and directly with fastboot for a round
it left running-held (run/reboot.json) or for "-". Only one process may talk to the device then.
"""
import importlib.util
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import time
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
try:
    import usbmux  # noqa: E402
except ImportError:
    usbmux = None  # noqa: E402

PIECE = 15 << 20      # below the kernel's 16 MB inbox (LOADER_INBOX_SIZE in loader_return.c)
CMD_LIMIT = 119       # bytes of one "oem sh" command (AGENTS.md section 5)
UNTAR_WAIT = 300      # seconds for "untar" to report: it reads the archive and writes the tree once

_spec = importlib.util.spec_from_file_location("install_ipa", HERE / "install-ipa.py")
ipa = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ipa)
find_running_round = ipa.find_running_round


def rsh(round_dir, *words, wait=None):
    """rsh.py run for one command: returncode is the command's exit status (2 when it could not
    be sent, 3 when its output did not end), stdout its output lines. WAIT replaces rsh.py's
    default output wait, in seconds."""
    env = None if wait is None else dict(os.environ, RSH_OUTPUT_TIMEOUT=str(wait))
    return subprocess.run([sys.executable, str(HERE / "rsh.py"), str(round_dir), *words],
                          capture_output=True, text=True, env=env)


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


def _usbmux_direct_device(round_dir):
    """Return K90Device when ROUND_DIR is direct and usbmux side-channel is active."""
    if usbmux is None or channel(round_dir) != "direct":
        return None
    mode = os.environ.get("K90_TRANSPORT", "auto").strip().lower()
    if mode == "fastboot":
        return None
    dev = usbmux.discover_with_retry(timeout=1.0, retry_budget=2.0)
    if dev is None:
        return None
    if mode == "usbmux":
        return dev
    return None if usbmux.xnuloader_fastboot_present() else dev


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

    mux_dev = _usbmux_direct_device(round_dir)
    if mux_dev is not None:
        client = usbmux.K90SideChannelClient(device=mux_dev)
        done = skipped = 0
        started = time.monotonic()
        for rel, size in files:
            if not force and existing.get(rel) == size:
                skipped += 1
                continue
            remote = f"{remote_root}/{rel}"
            print(f"{tag}: {rel} ({size / 1e6:.1f} MB, usbmux)")
            try:
                client.push_file(Path(local_root) / rel, remote)
            except Exception as exc:
                print(f"{tag}: usbmux push to {remote} failed: {exc}")
                return False
            done += 1
        rate = sum(s for r, s in files if existing.get(r) != s or force) / 1e6 / max(time.monotonic() - started, 1)
        print(f"{tag}: {done} files pushed, {skipped} already in place ({rate:.1f} MB/s)")
        return True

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
                reply = rsh(round_dir, "pull", temp, str(at))
                answer = reply.stdout
                # the pull line names byte count, path and offset, success or not; a failure appends ": <error>"
                written = f"{len(piece)} bytes to {temp} at {at}"
                if reply.returncode or not any(line.endswith(" " + written) for line in answer.splitlines()):
                    print(f"{tag}: the phone did not write the piece at {at} of {rel}:\n{answer[-300:]}")
                    return False
        moved = rsh(round_dir, "mv", temp, remote)
        if moved.returncode:
            print(f"{tag}: move to {remote} failed (rsh exit {moved.returncode}):\n"
                  f"{(moved.stdout + moved.stderr)[-300:]}")
            return False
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


def build_archive(local_root, entries, owner, archive, tag):
    """ENTRIES of LOCAL_ROOT, (relative posix path, None) for a directory and (path, size) for a
    file, each directory before what it holds, as one ustar archive into the open binary file
    ARCHIVE. Every entry gets the numeric owner OWNER, (uid, gid), and the host's mtime. Modes are
    those pull and mkdir -p gave: 755 for a directory, 755 for a file with an execute bit on the
    host and 644 for any other file; trees copied off Android carry 600 modes that would leave a
    root-owned file unreadable to the daemons. Returns (files, directories, bytes of file data),
    or None after printing why an entry cannot go into the archive."""
    files = dirs = data = 0
    with tarfile.open(fileobj=archive, mode="w", format=tarfile.USTAR_FORMAT) as tar:
        for rel, size in entries:
            path = Path(local_root) / rel
            info = tarfile.TarInfo(rel)
            info.uid, info.gid = owner
            info.uname = info.gname = ""
            try:
                st = path.stat()
                info.mtime = int(st.st_mtime)
                if size is None:
                    info.type, info.mode = tarfile.DIRTYPE, 0o755
                    tar.addfile(info)
                    dirs += 1
                    continue
                info.mode = 0o755 if st.st_mode & 0o111 else 0o644
                info.size = st.st_size
                with path.open("rb") as stream:
                    tar.addfile(info, stream)
            except (OSError, ValueError) as error:   # ValueError: a name past ustar's 155 + 100 bytes
                print(f"{tag}: cannot archive {rel}: {error}")
                return None
            files += 1
            data += info.size
    return files, dirs, data


def push_archive(round_dir, local_root, remote_root, entries, owner, temp, tag):
    """ENTRIES of LOCAL_ROOT (as build_archive takes them) to the same paths under REMOTE_ROOT as
    one archive, unpacked by annsh "untar". Prints progress lines starting with TAG and returns
    whether the phone unpacked the same counts from an archive of the same size and CRC-32."""
    with tempfile.TemporaryFile() as archive:
        counts = build_archive(local_root, entries, owner, archive, tag)
        if counts is None:
            return False
        size = archive.seek(0, os.SEEK_END)
        mux_dev = _usbmux_direct_device(round_dir)
        if mux_dev is not None:
            print(f"{tag}: {counts[0]} files and {counts[1]} directories, {counts[2] / 1e6:.1f} MB "
                  f"in a {size / 1e6:.1f} MB archive (usbmux)")
            started = time.monotonic()
            archive.seek(0)
            push_start = time.monotonic()
            try:
                crc = usbmux.K90SideChannelClient(device=mux_dev).push_stream(archive, temp, mode=0o644)
            except Exception as exc:
                print(f"{tag}: usbmux archive push failed: {exc}")
                rsh(round_dir, "rm", temp)
                return False
            push_seconds = time.monotonic() - push_start
            pull_seconds = 0.0
            unpack_start = time.monotonic()
            unpacked = rsh(round_dir, "untar", temp, remote_root, wait=UNTAR_WAIT)
            unpack_seconds = time.monotonic() - unpack_start
        else:
            widest = f"pull {temp} {(size - 1) // PIECE * PIECE}"
            if len(widest.encode("utf-8")) > CMD_LIMIT:
                print(f"{tag}: '{widest}' does not fit one {CMD_LIMIT}-byte oem sh command")
                return False
            pieces = (size + PIECE - 1) // PIECE
            print(f"{tag}: {counts[0]} files and {counts[1]} directories, {counts[2] / 1e6:.1f} MB "
                  f"in a {size / 1e6:.1f} MB archive, {pieces} piece(s)")
            started = time.monotonic()
            push_seconds = pull_seconds = 0.0
            archive.seek(0)
            crc = 0
            for at in range(0, size, PIECE):
                piece = archive.read(PIECE)
                crc = zlib.crc32(piece, crc)
                push_start = time.monotonic()
                if not push(round_dir, piece):
                    print(f"{tag}: the piece at {at} of the archive did not reach the phone")
                    rsh(round_dir, "rm", temp)
                    return False
                push_seconds += time.monotonic() - push_start
                # "pull TEMP" answers "... N bytes to TEMP", "pull TEMP AT" "... N bytes to TEMP at AT";
                # a failed write appends ": <error>" or names only the path
                words = ("pull", temp) if at == 0 else ("pull", temp, str(at))
                written = f" {len(piece)} bytes to {temp}" + ("" if at == 0 else f" at {at}")
                pull_start = time.monotonic()
                reply = rsh(round_dir, *words)
                pull_seconds += time.monotonic() - pull_start
                answer = reply.stdout
                if reply.returncode or not any(line.endswith(written) for line in answer.splitlines()):
                    print(f"{tag}: the phone did not write the piece at {at} of the archive:\n{answer[-300:]}")
                    rsh(round_dir, "rm", temp)
                    return False
            unpack_start = time.monotonic()
            unpacked = rsh(round_dir, "untar", temp, remote_root, wait=UNTAR_WAIT)
            unpack_seconds = time.monotonic() - unpack_start
    expected = (f"untar: {counts[0]} files, {counts[1]} directories, {counts[2]} bytes from a {size}-byte "
                f"archive, crc32 {crc:08x}, into {remote_root}")
    if unpacked.returncode == 0 and expected in unpacked.stdout.splitlines():
        elapsed = max(time.monotonic() - started, 0.001)
        print(f"{tag}: unpacked on the phone, crc32 {crc:08x} of the archive matched, "
              f"{elapsed:.1f} s ({size / 1e6 / elapsed:.1f} MB/s)")
        print(f"{tag}: host elapsed by command: push {push_seconds:.3f} s, "
              f"pull {pull_seconds:.3f} s, untar including CRC {unpack_seconds:.3f} s")
        return True
    if unpacked.returncode == 127 and "untar: No such file or directory" in unpacked.stdout:
        print(f"{tag}: this round's annsh has no untar built-in (a root image built before it); "
              f"run again with --per-file")
        rsh(round_dir, "rm", temp)
        return False
    print(f"{tag}: unpacking on the phone failed (rsh exit {unpacked.returncode}); expected the line\n"
          f"  {expected}\n{(unpacked.stdout + unpacked.stderr)[-600:]}")
    return False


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
