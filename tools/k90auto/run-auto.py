#!/usr/bin/env python3
"""Run a payload, collect logs, take screenshots only when asked, then leave the loader idle again.

usage: tools/k90auto/run-auto.py RUN_DIR [SECONDS] [SHOT_EVERY,SHOT_FROM,LOG_EVERY]
       tools/k90auto/run-auto.py --reuse SOURCE_ROUND NEW_ROUND ["KEY=VALUE ..."]

RUN_DIR is what make-payload.py printed. Its manifest.json names the payload, helper root and small
resident boot image. The iOS system APFS volume stays on UFS and is mounted by init.

The third argument defaults to 0,100,20: no periodic screenshots, log snapshots every 20 seconds.
A periodic screenshot costs the USB channel a 11.6 MB transfer, and the log is what a round is read
from, so the default spends the channel on logs. SHOT_EVERY>0 still takes a shot every that many
seconds from SHOT_FROM on, for a round that wants a time series instead of the log.

Commands for the running iOS go the same way: tools/k90auto/rsh.py drops RUN_DIR/run/cmd-request-*.txt,
the run sends each one with `oem sh` (to /annibale/bin/annsh, which must be in the round's rc.jobs),
writes the loader's answer to cmd-reply-*.json and reads the log a few times over the next 18 s
into cmd-SEQ.log, which is where rsh.py finds the output. A file for the running iOS goes the same
way: RUN_DIR/run/push-request-*.txt names a host file of at most 16 MB, the run sends it with
`oem push` and `stage` into the kernel's inbox and writes push-reply-*.json; annsh "pull" then writes
it on the phone (tools/k90auto/install-ipa.py).

Screenshots are otherwise on demand. A run watches RUN_DIR/shot-request; whoever performed an action
worth recording writes that file (tools/k90auto/shot-now.py does it), and the run takes exactly one
shot when it next looks, named by the elapsed second the shot was taken at, so the file name still
reads the same way as in the rounds taken with a fixed interval. Set SHOT_ON_ACTION=0 to ignore the
request file.

Teardown saves logs before resetting a returned or hung kernel. Unsupported or malformed states
preserve the device state and stop the queue.
"""
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import time

WORKSPACE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import screenrec  # noqa: E402  (tools/k90auto/screenrec.py: frames of the screen stream, read in this loop)
from frame_watchdog import FrameWatchdog, frame_progress  # noqa: E402
from rsh import command_end  # noqa: E402
import shotraw  # noqa: E402
from boot_profile import boot_options, check_firmware, effective_options, factory_wifi, needs_factory_wifi  # noqa: E402
screenrec_mtime = Path(screenrec.__file__).stat().st_mtime
MEMSIZE_ALIGN = 0x02000000
MEMSIZE_FALLBACK = 0x180000000
MEMSIZE_MAX = 0x380000000
# Mirrors xnuloader/mkpayload.py after the worst-case loader additions and NUL.
LEGACY_MAX = 1024 - 174 - 1
EXTENDED_MAX = 4096 - 174 - 1
EXTENDED_ABI = b"annibale.bootargs.v3:4096"


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            result.update(chunk)
    return result.hexdigest()


def payload_entries(path):
    """Read XNUP entry names and hashes without loading the whole payload into memory."""
    entries = {}
    total = path.stat().st_size
    with path.open("rb") as source:
        header = source.read(8)
        if len(header) != 8:
            raise SystemExit(f"refusing to run: {path} has no complete XNUP header")
        magic, body_size = struct.unpack("<II", header)
        if magic != 0x50554E58 or body_size != total - 8:
            raise SystemExit(f"refusing to run: {path} has an invalid XNUP size or signature")
        offset, ended = 8, False
        while offset < total:
            raw = source.read(24)
            if len(raw) != 24:
                break
            entry_start = offset
            offset += 24
            if not any(raw):
                ended = offset == total
                break
            name_raw, size, _reserved = struct.unpack("<16sII", raw)
            try:
                name = name_raw.split(b"\0", 1)[0].decode("ascii")
            except UnicodeDecodeError as error:
                raise SystemExit(f"refusing to run: {path} has a non-ASCII entry name") from error
            extended = name == "kernel4k"
            if extended:
                name = "kernel"
            if not name or name in entries or b"\0" not in name_raw:
                raise SystemExit(f"refusing to run: {path} has an invalid or duplicate entry name")
            hasher = hashlib.sha256()
            value = bytearray() if name in ("cmdline", "memsize") else None
            if value is not None and size > 4096:
                raise SystemExit(f"refusing to run: oversized {name} entry")
            can_extend = False
            tail = b""
            remaining = size
            while remaining:
                chunk = source.read(min(1 << 20, remaining))
                if not chunk:
                    raise SystemExit(f"refusing to run: {path} ends inside entry {name}")
                hasher.update(chunk)
                if name == "kernel" and not can_extend:
                    can_extend = EXTENDED_ABI in tail + chunk
                    tail = chunk[1 - len(EXTENDED_ABI):]
                if value is not None:
                    value.extend(chunk)
                remaining -= len(chunk)
            offset += size
            padding = (-size) % 16
            if len(source.read(padding)) != padding:
                raise SystemExit(f"refusing to run: {path} ends inside entry padding")
            offset += padding
            entries[name] = {"bytes": size, "sha256": hasher.hexdigest()}
            if name == "kernel":
                entries[name].update(offset=entry_start, extended=extended, can_extend=can_extend)
            if value is not None:
                if not value.endswith(b"\0") or b"\0" in value[:-1]:
                    raise SystemExit(f"refusing to run: invalid {name} terminator")
                entries[name]["text"] = value[:-1].decode("ascii")
                if name == "cmdline":
                    entries[name]["span"] = (entry_start, offset)
    if not ended:
        raise SystemExit(f"refusing to run: {path} has no final XNUP terminator")
    if "kernel" in entries and "cmdline" in entries:
        kernel = entries["kernel"]
        limit = EXTENDED_MAX if kernel["extended"] else LEGACY_MAX
        if (kernel["extended"] and not kernel["can_extend"]) or len(entries["cmdline"]["text"]) > limit:
            raise SystemExit("refusing to run: command line incompatible with kernel entry")
    return entries


def clock_cmdline(cmdline, mode, epoch):
    pattern = r"(?<!\S)boot_epoch(?:=\S*)?(?!\S)"
    matches = list(re.finditer(pattern, cmdline))
    if mode == "rtc":
        if matches:
            raise SystemExit("refusing to run: K90_BOOT_CLOCK=rtc requires a template without boot_epoch")
        return cmdline
    if mode != "host":
        raise SystemExit("refusing to run: K90_BOOT_CLOCK must be host or rtc")
    if len(matches) > 1 or (matches and not re.fullmatch(r"boot_epoch=[0-9]{10}", matches[0][0])):
        raise SystemExit("refusing to run: template has duplicate or malformed boot_epoch")
    if not 1700000000 <= epoch < 4102444800:
        raise SystemExit("refusing to run: host UTC is outside the kernel boot_epoch range")
    # Put the epoch first so the loader's bounded command-line copy retains it.
    without_epoch = re.sub(pattern + r"[ \t]?", "", cmdline)
    result = f"boot_epoch={epoch} {without_epoch}"
    if len(result) > EXTENDED_MAX:
        raise SystemExit("refusing to run: the refreshed cmdline leaves no room for loader arguments")
    return result


def stage_boot_payload(source_path, destination, entries, source_sha, cmdline):
    """Refresh the command line, selecting the extended kernel entry if needed."""
    kernel = entries["kernel"]
    extended = len(cmdline) > LEGACY_MAX
    if len(cmdline) > EXTENDED_MAX or (extended and not kernel["can_extend"]):
        raise SystemExit("refusing to stage: command line exceeds kernel capacity")
    entry_start, entry_end = entries["cmdline"]["span"]
    data = cmdline.encode("ascii") + b"\0"
    entry = struct.pack("<16sII", b"cmdline", len(data), 0) + data + bytes(-len(data) % 16)
    original_hash = hashlib.sha256()
    new_hash = hashlib.sha256()
    with source_path.open("rb") as source, tempfile.NamedTemporaryFile(dir=destination.parent) as draft:
        old_header = source.read(8)
        if len(old_header) != 8:
            raise SystemExit("refusing to run: XNUP template changed before staging")
        magic, size = struct.unpack("<II", old_header)
        if magic != 0x50554E58 or not entry_end - 8 <= size <= 0x08000000 - 8:
            raise SystemExit("refusing to run: XNUP template changed before staging")
        new_size = size + len(entry) - (entry_end - entry_start)
        if not 0 < new_size <= 0x08000000 - 8:
            raise SystemExit("refusing to run: refreshed payload exceeds loader container limit")
        original_hash.update(old_header)

        def emit(data):
            draft.write(data)
            new_hash.update(data)

        def copy(count):
            while count:
                chunk = source.read(min(count, 1 << 20))
                if not chunk:
                    raise SystemExit("refusing to run: XNUP template changed before staging")
                original_hash.update(chunk)
                emit(chunk)
                count -= len(chunk)

        emit(struct.pack("<II", magic, new_size))
        changes = [(entry_start, entry_end, entry)]
        if extended != kernel["extended"]:
            offset = kernel["offset"]
            changes.append((offset, offset + 16, struct.pack("<16s", b"kernel4k" if extended else b"kernel")))
        for start, end, replacement in sorted(changes):
            copy(start - source.tell())
            original_hash.update(source.read(end - start))
            emit(replacement)
        copy(size + 8 - source.tell())
        if source.read(1) or original_hash.hexdigest() != source_sha:
            raise SystemExit("refusing to run: XNUP template changed before staging")
        draft.flush()
        candidate = Path(draft.name)
        actual_sha = digest(candidate)
        verified = payload_entries(candidate)
        expected_kernel = dict(kernel, extended=extended)
        if kernel["offset"] >= entry_end:
            expected_kernel["offset"] += new_size - size
        if (actual_sha != new_hash.hexdigest()
                or verified["cmdline"]["text"] != cmdline
                or verified != {**entries, "cmdline": verified["cmdline"], "kernel": expected_kernel}):
            raise SystemExit("refusing to run: refreshed payload failed readback")
        # Publish the private staging file only after readback. The template stays reusable.
        os.link(draft.name, destination)
    return {"path": destination.name, "bytes": new_size + 8, "sha256": actual_sha}


def checked_cmdline(entries, manifest):
    cmdline = entries["cmdline"]["text"]
    approved = manifest.get("cmdline")
    if "factory_wifi_cmdline_sha256" in manifest:
        prefix, sep, address = cmdline.rpartition(" wifi_mac=")
        if (hashlib.sha256(cmdline.encode()).hexdigest() != manifest["factory_wifi_cmdline_sha256"] or
                not sep or not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", address) or
                prefix + sep + "@factory" != approved):
            raise SystemExit("refusing to run: personalized boot arguments differ from the approved payload")
    elif cmdline != approved or "wifi_mac" in boot_options(cmdline):
        raise SystemExit("refusing to run: payload cmdline differs from its manifest or contains an unsealed address")
    return cmdline


def reuse_payload(source_round, destination, extra):
    """Keep the kernel, helper root and resident image; change only checked boot arguments."""
    manifest = json.loads((source_round / "manifest.json").read_text())
    if manifest.get("root_apfs") != "ufs_darwin":
        raise SystemExit("refusing to reuse a non-UFS round")
    for key in ("payload", "ramdisk", "resident_boot"):
        record = manifest.get(key)
        if not isinstance(record, dict) or not {"path", "bytes", "sha256"} <= record.keys():
            raise SystemExit(f"refusing to reuse: missing {key} size or digest")
        path = WORKSPACE / record["path"]
        if not path.is_file() or path.stat().st_size != record["bytes"] or digest(path) != record["sha256"]:
            raise SystemExit(f"refusing to reuse: {key} does not match source manifest")
    payload = WORKSPACE / manifest["payload"]["path"]
    entries = payload_entries(payload)
    if ({"rdimage", "rdfile", "rdres"} & entries.keys() or
            entries["ramdisk"]["sha256"] != manifest["ramdisk"]["sha256"]):
        raise SystemExit("refusing to reuse: invalid helper or resident image entries")
    current = boot_options(checked_cmdline(entries, manifest))
    changes = boot_options(extra)
    if not re.fullmatch(r"[A-Za-z0-9_=.,: -]*", extra):
        raise SystemExit("invalid boot argument text")
    if {"rootdev", "root_apfs", "ufs", "ufs_native", "rd", "loader_return_after",
        "modem_enroll", "wifi_mac", "boot_epoch"} & changes.keys():
        raise SystemExit("reuse accepts diagnostic arguments only; root, time and factory address are managed by the tools")
    current.pop("wifi_mac", None)
    baseline_wifi = needs_factory_wifi(current)
    kernel_view = effective_options(current)
    if kernel_view.get("modem", "0") == "0" and kernel_view.get("bb", "0") != "0" and changes.get("modem", "0") != "0":
        # A desktop's UI-only bridge must not silently give CommCenter a live modem.
        changes.setdefault("bb", "0")
    current.update(changes)
    if needs_factory_wifi(current) and not baseline_wifi:
        raise SystemExit("use make-payload.py with Wi-Fi firmware to enable Wi-Fi on an offline baseline")
    if "pack" in manifest:
        check_firmware(manifest["pack"], current)
    if {"rd", "modem_enroll", "loader_return_after"} & current.keys():
        raise SystemExit("refusing to reuse a round with out-of-scope boot arguments")
    cmdline = " ".join(key if value is None else f"{key}={value}" for key, value in current.items())
    private = cmdline
    manifest.pop("factory_wifi_cmdline_sha256", None)
    if needs_factory_wifi(current):
        _, address = factory_wifi(WORKSPACE / "hackios-xnu-kernel")
        private += " wifi_mac=" + address
        cmdline += " wifi_mac=@factory"
        manifest["factory_wifi_cmdline_sha256"] = hashlib.sha256(private.encode()).hexdigest()
    refreshed = clock_cmdline(private, "host", 1800000000)
    if len(refreshed) > LEGACY_MAX and not entries["kernel"]["can_extend"]:
        raise SystemExit("refusing to reuse: refreshed command line requires a 4 KiB kernel")
    destination.mkdir(mode=0o700)
    prepared = stage_boot_payload(payload, destination / "handoff.bin", entries, manifest["payload"]["sha256"], private)
    prepared["path"] = str(destination / prepared["path"])
    manifest.update(reused_payload_sha256=manifest["payload"]["sha256"], payload=prepared,
                    cmdline=cmdline, boot_cmdline=cmdline, extra_boot_args=extra)
    manifest.pop("argv", None)
    (destination / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(destination)


if len(sys.argv) > 1 and sys.argv[1] == "--reuse":
    if len(sys.argv) not in (4, 5):
        raise SystemExit("usage: run-auto.py --reuse SOURCE_ROUND NEW_ROUND [\"KEY=VALUE ...\"]")
    reuse_payload(Path(sys.argv[2]).resolve(), Path(sys.argv[3]).resolve(), sys.argv[4] if len(sys.argv) == 5 else "")
    sys.exit(0)

base = Path(sys.argv[1])
duration = int(sys.argv[2]) if len(sys.argv) > 2 else 240
shot_every, shot_from, log_every = (int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "0,100,20").split(","))
# A request file is how an action taken outside this process asks for one shot. The run unlinks it
# before shooting, so a request that arrives while the shot is being staged is served next time.
shot_on_action = os.environ.get("SHOT_ON_ACTION", "1") != "0"
# A desktop that stops producing frames never ends a fixed-length round by itself: the kernel keeps
# logging and the loader keeps answering running until the clock runs out. The round therefore ends
# early once frames have stopped for this many seconds, which is about one snapshot interval plus
# the snapshot cadence. K90_FREEZE_SECONDS=0 or K90_FREEZE_OFF=1 keeps the old fixed-length behaviour.
freeze_seconds = int(os.environ.get("K90_FREEZE_SECONDS", "20"))
freeze_watch = freeze_seconds > 0 and os.environ.get("K90_FREEZE_OFF", "0") != "1"
manifest = json.loads((base / "manifest.json").read_text())
# A failed pack leaves no new payload behind, and the queue used to run whatever directory it was
# handed: on 2026-10-28 make-payload.py stopped on an existing directory and the round ran the first
# version of the payload instead, with none of that round's changes in it. The run therefore starts
# only when both files still hash to what the manifest recorded, and when they also match what the
# operator says they should be. The two hashes go into the run log so a later reader can tell which
# payload a round actually booted without asking anyone.
payload_path = WORKSPACE / manifest["payload"]["path"]
ramdisk_path = WORKSPACE / manifest["ramdisk"]["path"]
resident_boot = manifest.get("resident_boot")
if (manifest.get("root_apfs") != "ufs_darwin" or not isinstance(resident_boot, dict)
        or not {"path", "bytes", "sha256"} <= resident_boot.keys()
        or type(resident_boot.get("bytes")) is not int):
    raise SystemExit(f"refusing to run: {base}/manifest.json uses the old resident system-image format")
boot_image = WORKSPACE / resident_boot["path"]
if not 0 < resident_boot["bytes"] <= 64 * 1024 * 1024:
    raise SystemExit(f"refusing to run: resident boot image is {resident_boot['bytes']} bytes; limit is 67108864")
if not boot_image.is_file():
    raise SystemExit(f"refusing to run: the resident boot image {boot_image} named by {base}/manifest.json is gone")
if boot_image.stat().st_size != resident_boot["bytes"]:
    raise SystemExit(f"refusing to run: resident boot image size is {boot_image.stat().st_size}, "
                     f"manifest records {resident_boot['bytes']}")
for what, path, stated in (("payload", payload_path, manifest["payload"]["sha256"]),
                           ("packed root", ramdisk_path, manifest["ramdisk"]["sha256"]),
                           ("resident boot image", boot_image, resident_boot["sha256"])):
    if not path.is_file():
        raise SystemExit(f"refusing to run: the {what} {path} named by {base}/manifest.json is gone")
    actual = digest(path)
    if actual != stated:
        raise SystemExit(f"refusing to run: the {what} {path} hashes to {actual[:16]} but its manifest "
                         f"recorded {stated[:16]}; this directory does not describe the file in it")
expected = {"payload": manifest["payload"]["sha256"], "root": manifest["ramdisk"]["sha256"]}
for name, key in (("payload", "EXPECT_PAYLOAD_SHA256"), ("root", "EXPECT_ROOT_SHA256"),
                  ("boot", "EXPECT_BOOT_SHA256")):
    wanted = os.environ.get(key)
    actual = resident_boot["sha256"] if name == "boot" else expected[name]
    if wanted and wanted != actual:
        raise SystemExit(f"refusing to run: {key}={wanted[:16]} but this payload's {name} is "
                         f"{actual[:16]}; the pack that was meant to produce it did not")
entries = payload_entries(payload_path)
if {"kernel", "ramdisk", "cmdline"} - entries.keys():
    raise SystemExit(f"refusing to run: payload entries are incomplete: {sorted(entries)}")
expected_kernel_bytes = entries["kernel"]["bytes"]
if {"rdimage", "rdfile", "rdres"} & entries.keys():
    raise SystemExit("refusing to run: unattended payload contains a resident-image entry")
if entries["ramdisk"] != {"bytes": ramdisk_path.stat().st_size, "sha256": manifest["ramdisk"]["sha256"]}:
    raise SystemExit("refusing to run: payload helper root does not match its manifest")
cmdline = checked_cmdline(entries, manifest)
expected_cmdline = manifest.get("cmdline")
options = boot_options(cmdline)
if needs_factory_wifi(options) and "factory_wifi_cmdline_sha256" not in manifest:
    raise SystemExit("refusing to run: Wi-Fi needs a sealed factory address; use cycle.py or cycle.py --reuse")
for key, value in (("rootdev", "md0"), ("root_apfs", "ufs_darwin"), ("ufs", "2"), ("ufs_native", "1")):
    if [arg for arg in cmdline.split() if arg.split("=", 1)[0] == key] != [f"{key}={value}"]:
        raise SystemExit(f"refusing to run: payload requires exactly one {key}={value}")
if any(arg.split("=", 1)[0] == "rd" for arg in cmdline.split()):
    raise SystemExit("refusing to run: rd= makes launchd boot as a restore environment")
requested_window = int(entries.get("memsize", {}).get("text", f"{MEMSIZE_FALLBACK:x}"), 16)
if not 0 < requested_window <= MEMSIZE_MAX or requested_window % MEMSIZE_ALIGN:
    raise SystemExit("refusing to run: invalid payload memory window")
print(f"GUARD payload={expected['payload'][:16]} root={expected['root'][:16]} dir={base.name}")
run = base / "run"
# A run directory is one run's record: files left by an earlier attempt would be read as this one's.
assert not run.exists() or not any(run.iterdir()), f"{run} is not empty"
run.mkdir(exist_ok=True)
shot_request = run / "shot-request"

# The loader calls a kernel that stopped answering hung-held once it has been silent for its own
# SILENCE_SECONDS (50 in loader_02_platform_cpu_ufs_survey.inc); a stop is only answered before that.
# K90_STOP_WAIT shortens the wait, which the offline tests use.
STOP_WAIT_SECONDS = int(os.environ.get("K90_STOP_WAIT", "70"))


def call(args, cap=10, check=True):
    start = time.monotonic()
    try:
        result = subprocess.run(["fastboot", "-s", "xnuloader", *map(str, args)], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, timeout=cap)
        rc, output = result.returncode, result.stdout
    except subprocess.TimeoutExpired as error:
        rc, output = 124, str(error.stdout or "")
    record = {"args": list(map(str, args)), "rc": rc, "output": output, "host_monotonic": start,
              "seconds": time.monotonic() - start}
    with (run / "commands.jsonl").open("a") as stream:
        stream.write(json.dumps(record) + "\n")
    if check:
        assert rc == 0 and "FAILED" not in output, record
    return record


def state():
    """Return the loader state; an unanswered or ambiguous query stops teardown without reset."""
    return variable("result", check=False).split()[0]


def fresh_loader(requested_window=None):
    """Idle over an empty RAM disk: the state a run starts from, and the state a reset ends in."""
    if (variable("product", check=False) != "xnuloader" or
            not re.fullmatch(r"idle(?: 0 0)?", variable("result", check=False))):
        return False
    idle = re.fullmatch(r"idle 0 0 ([0-9a-fA-F]+)", variable("ramdisk-state", check=False))
    if idle and requested_window is not None and int(idle[1], 16) not in (0, requested_window):
        raise SystemExit("loader has a different memory window allocated; reboot before starting this round")
    return idle is not None


def variable(key, check=True):
    """One getvar's value. fastboot prints the bootloader's answer among its own progress lines,
    sometimes with a "(bootloader) " prefix, so the value is what follows the key on its line."""
    reply = call(["getvar", key], 8, check)
    output = reply["output"]
    values = re.findall(r"^(?:\(bootloader\)[ \t]*)?" + re.escape(key) + r":[ \t]*([^\r\n]*?)[ \t\r]*$", output, re.M)
    if reply["rc"] == 0 and "FAILED" not in output and len(values) == 1 and values[0]:
        return values[0]
    assert not check, f"loader did not report {key}: {output}"
    return "unknown"


def hold_boot_menu():
    """None when no boot menu is counting down, else whether `oem recovery` held the loader in Fastboot.

    The countdown answers `getvar result` with idle, as Fastboot does, and boots boot_a's own payload
    when it runs out. Round s1a (2026-11-29) restarted early in the kernel's start, and its teardown
    took that idle for a loader the round never left. `getvar boot-menu` says active only during the
    countdown; a loader without the variable answers an empty value or an error, read as no menu."""
    if variable("boot-menu", check=False) != "active":
        return None
    reply = call(["oem", "recovery"], 8, False)
    return reply["rc"] == 0 and "FAILED" not in reply["output"] and variable("boot-menu", check=False) == "off"


# The loader's build-id says which build is resident; a build without the RAM disk protocol would
# silently mis-stage, so the capability is what this checks and the identity is what it records.
loader_build_id = variable("build-id")
assert variable("ramdisk-protocol") == "1", "the loader does not offer the RAM disk protocol"
assert hold_boot_menu() is not False, "the loader's boot menu did not end on oem recovery; refusing to stage"
assert fresh_loader(requested_window), "loader is not idle over an empty RAM disk; refusing to overwrite resident data"

clock_mode = os.environ.get("K90_BOOT_CLOCK", "host")
clock_sample = time.monotonic()
boot_epoch = int(time.time()) if clock_mode == "host" else None
actual_cmdline = clock_cmdline(cmdline, clock_mode, boot_epoch)
if len(actual_cmdline) > LEGACY_MAX:
    if not entries["kernel"]["can_extend"] or variable("boot-line-length", check=False) != "4096":
        raise SystemExit("refusing to stage: long command line requires a 4 KiB kernel and loader")
if clock_mode == "host":
    payload = run / "staged-payload.bin"
    staged = stage_boot_payload(payload_path, payload, entries, expected["payload"], actual_cmdline)
else:
    payload = payload_path
    if digest(payload) != expected["payload"]:
        raise SystemExit("refusing to run: XNUP template changed before staging")
    staged = {"path": manifest["payload"]["path"], "bytes": payload.stat().st_size,
              "sha256": expected["payload"]}
# Preserve the input manifest for reuse; record the bytes selected for this attempt separately.
staged.update(template_sha256=expected["payload"], clock_source=clock_mode, boot_epoch=boot_epoch,
              cmdline=clock_cmdline(expected_cmdline, clock_mode, boot_epoch),
              requested_window_bytes=requested_window)
staged_record = run / "staged-payload.json"
staged_record.write_text(json.dumps(staged, indent=2) + "\n")
call(["stage", payload], 25)
call(["oem", "ramdisk"])
call(["stage", boot_image], 120)
ready = variable("ramdisk-state")
match = re.fullmatch(r"ready ([0-9a-fA-F]+) ([0-9a-fA-F]+) ([0-9a-fA-F]+)", ready)
if match is None:
    raise SystemExit(f"invalid ramdisk-state: {ready}")
received, total, actual_window = (int(value, 16) for value in match.groups())
if received != total or total != resident_boot["bytes"]:
    raise SystemExit(f"boot volume length mismatch in ramdisk-state: {ready}")
minimum_window = min(requested_window, MEMSIZE_FALLBACK)
if not minimum_window <= actual_window <= requested_window or actual_window % MEMSIZE_ALIGN:
    raise SystemExit(f"invalid memory window for request {requested_window:#x} in ramdisk-state: {ready}")
staged["actual_window_bytes"] = actual_window
staged_record.write_text(json.dumps(staged, indent=2) + "\n")
start = time.monotonic()
launch = call(["oem", "run"])
if boot_epoch is not None:
    staged["sample_to_oem_run_seconds"] = launch["host_monotonic"] - clock_sample
    staged_record.write_text(json.dumps(staged, indent=2) + "\n")
print("RUN_STARTED", flush=True)


def check_boot_header(snap_path, expected_kernel_bytes):
    """Verify log header: must not be fallback resident loader or mismatched kernel size."""
    if not snap_path:
        return
    path = Path(snap_path)
    if not path.is_file() or path.stat().st_size == 0:
        return
    text = path.read_text(errors="replace")
    is_fallback = False
    reason = None
    if "== XNULOADER v3 ==" in text:
        is_fallback = True
        reason = "log contains '== XNULOADER v3 =='"
    elif "== XNULOADER" in text and "== XNULOADER run (usb) ==" not in text:
        is_fallback = True
        reason = "log contains '== XNULOADER' without '== XNULOADER run (usb) =='"
    elif "payload entry 'kernel' size " in text:
        match = re.search(r"payload entry 'kernel' size ([0-9a-fA-F]+)", text)
        if match:
            kernel_bytes = int(match.group(1), 16)
            if kernel_bytes != expected_kernel_bytes:
                is_fallback = True
                reason = f"kernel byte count mismatch: recorded {kernel_bytes} != expected {expected_kernel_bytes}"
    elif "== XNULOADER run (usb) ==" in text:
        is_fallback = True
        reason = "missing 'payload entry kernel size' line"

    if is_fallback:
        print(f"RESET_FALLBACK_DETECTED: {reason} in {path.name}", flush=True)
        summary = {
            "off_seen": False,
            "mode": "loader",
            "seconds": 0.0,
            "left": "idle",
            "reset": True,
            "fallback": True,
            "failed": {"state": "RESET_FALLBACK_DETECTED", "reason": reason, "snapshot": path.name},
            "samples": index if "index" in globals() else 0,
            "loader_build_id": loader_build_id if "loader_build_id" in globals() else "unknown",
            "payload_sha256": staged["sha256"],
            "resident_boot_sha256": resident_boot["sha256"],
            "status": "idle",
            "product": "xnuloader",
            "shots": shots if "shots" in globals() else 0,
            "ready_for_next_run": False,
            "logs": {p.name: p.stat().st_size for p in sorted(run.glob("*.log"))}
        }
        (run / "reboot.json").write_text(json.dumps(summary, indent=2) + "\n")
        print("REBOOT_END", summary, flush=True)
        sys.exit(1)


# Initial command snapshots after `oem sh`. Native calls can outlast these reads;
# rsh.py also checks the latest periodic snapshot for its command's completion.
CMD_FOLLOW_SECONDS = (2, 5, 10, 18)
# Before those, the log is read every 0.2 s for up to this long. Most commands end within a few
# hundred milliseconds on the device, and rsh.py then answers in under a second instead of at the
# 2 s read; the round's own snapshots and screenshots wait meanwhile.
CMD_FAST_FOLLOW = 3.0
command_reads = []      # (host time due, seq)


def publish_log(path):
    """Expose a complete transfer to readers polling cmd-SEQ.log or sNNN.log."""
    partial = path.with_suffix(".part")
    try:
        reply = call(["get_staged", partial], 20, False)
        if reply["rc"] or "FAILED" in reply["output"] or not partial.is_file():
            return False
        partial.replace(path)
        return True
    finally:
        partial.unlink(missing_ok=True)


def publish_reply(path, record):
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(record) + "\n")
    partial.replace(path)


def follow_command(seq):
    """Read the log into cmd-SEQ.log every 0.2 s until command SEQ's end line is in it; False when
    CMD_FAST_FOLLOW passes first."""
    log = run / f"cmd-{seq}.log"
    deadline = time.monotonic() + CMD_FAST_FOLLOW
    while time.monotonic() < deadline:
        time.sleep(0.2)
        if (call(["oem", "log"], 8, False)["rc"] == 0 and publish_log(log)
                and command_end(seq, log.read_text(errors="replace"))):
            return True
    return False


def serve_commands():
    """Send the commands rsh.py left, oldest first, and read the log when their output is due."""
    for request in sorted(run.glob("cmd-request-*.txt")):
        text = request.read_text().strip()
        request.unlink()
        if not text or len(text.encode("utf-8")) > 119 or "\n" in text or "\r" in text:
            record = {"rc": 2, "output": "command must be one line of 1 to 119 UTF-8 bytes"}
        else:
            record = call(["oem", "sh", text], 8, False)
        # fastboot prints the loader's INFO answer, the new sequence number, as "(bootloader) N"
        match = re.search(r"^\(bootloader\) (\d+)\s*$", record["output"], re.M)
        seq = int(match.group(1)) if match and record["rc"] == 0 and "FAILED" not in record["output"] else None
        reply = run / request.name.replace("cmd-request-", "cmd-reply-").replace(".txt", ".json")
        publish_reply(reply, {"text": text, "seq": seq, "rc": record["rc"], "output": record["output"]})
        if seq is not None and not follow_command(seq):
            command_reads.extend((time.monotonic() + after, seq) for after in CMD_FOLLOW_SECONDS)
    for due in sorted(item for item in command_reads if item[0] <= time.monotonic()):
        command_reads.remove(due)
        if call(["oem", "log"], 8, False)["rc"] == 0:
            publish_log(run / f"cmd-{due[1]}.log")


def requests_waiting():
    """Whether rsh.py or devpush.py has left a command or push request."""
    return any(entry.name.endswith(".txt") and entry.name.startswith(("cmd-request-", "push-request-"))
               for entry in os.scandir(run))


def serve_pushes():
    """Put each file a push request names into the running kernel's inbox, oldest first."""
    for request in sorted(run.glob("push-request-*.txt")):
        path = request.read_text().strip()
        request.unlink()
        pushed = call(["oem", "push"], 8, False)
        staged = call(["stage", path], 60, False) if pushed["rc"] == 0 and "FAILED" not in pushed["output"] else pushed
        ok = staged["rc"] == 0 and "FAILED" not in staged["output"]
        reply = run / request.name.replace("push-request-", "push-reply-").replace(".txt", ".json")
        publish_reply(reply, {"path": path, "ok": ok, "output": staged["output"][-300:]})


def take_shot(elapsed):
    """One screenshot at the given elapsed second. The name keeps the fixed-interval format so a
    reader converts a file name to a moment the same way it did for the earlier rounds."""
    def fastboot(*args, timeout):
        record = call(args, timeout, False)
        return record["rc"] == 0 and "FAILED" not in record["output"], record["output"]

    return shotraw.capture(run / f"shot-{int(elapsed * 10):05d}.raw", fastboot)


def leave_running(elapsed):
    """cycle.py's leave-running request: take a last snapshot and end with the kernel still running."""
    global index
    (run / "leave-running").unlink()
    for open_stream in list(screenrec.streams.values()):
        open_stream.close()
    print("LEAVE_RUNNING_REQUESTED", round(elapsed, 1), flush=True)
    if call(["oem", "log"], 8, False)["rc"] == 0:
        publish_log(run / f"s{index:03d}.log")
        check_boot_header(run / f"s{index:03d}.log", expected_kernel_bytes)
        index += 1
    summary = {"off_seen": False, "mode": "ios", "seconds": 0.0, "left": "running-held", "reset": False,
               "failed": failed, "samples": index, "loader_build_id": loader_build_id,
               "payload_sha256": staged["sha256"],
               "resident_boot_sha256": resident_boot["sha256"],
               "status": "running", "product": "xnuloader", "shots": shots,
               "ready_for_next_run": False,
               "logs": {path.name: path.stat().st_size for path in sorted(run.glob("*.log"))}}
    if frozen is not None:
        summary["frozen"] = frozen
    (run / "reboot.json").write_text(json.dumps(summary, indent=2) + "\n")
    print("REBOOT_END", summary, flush=True)
    sys.exit(0 if failed is None else 1)


index = 0
failed = None
last_shot = -1e9
shots = 0
frame_watchdog = FrameWatchdog()
frozen = None
boot_unlocked = False
next_log_due = 0.0
while duration <= 0 or time.monotonic() - start < duration:
    elapsed = time.monotonic() - start
    # RUN_DIR/run/stop-request ends a long interactive round early, through the normal teardown.
    if (run / "stop-request").exists():
        (run / "stop-request").unlink()
        print("STOP_REQUESTED", round(elapsed, 1), flush=True)
        break
    if (run / "leave-running").exists():
        leave_running(elapsed)
    name = state()
    if name != "running":
        retries = 0
        while name == "unknown" and retries < int(os.environ.get("K90_STATE_RETRIES", "20")):
            time.sleep(1)
            name = state()
            retries += 1
        if name != "running":
            failed = {"state": name, "elapsed_seconds": elapsed}
            print("NOT_RUNNING", name, flush=True)
            break
    if elapsed >= next_log_due:
        if call(["oem", "log"], 8, False)["rc"] == 0:
            publish_log(run / f"s{index:03d}.log")
        snap_path = run / f"s{index:03d}.log"
        index += 1
        check_boot_header(snap_path, expected_kernel_bytes)
        if not boot_unlocked and snap_path.is_file() and "sb26: boot unlock done" in snap_path.read_text(errors="replace"):
            boot_unlocked = True
            (run / "boot-unlocked").write_text(f"{elapsed:.2f}\n")
        step = min(log_every, 1) if (not boot_unlocked and elapsed < 60 and log_every > 0) else log_every
        next_log_due = elapsed + max(step, 1)
        if freeze_watch:
            reading = frame_progress(snap_path)
            if reading is not None:
                frozen = frame_watchdog.observe(reading, time.monotonic(), freeze_seconds)
                if frozen is not None:
                    frozen.update(elapsed_seconds=elapsed, snapshot=snap_path.name)
                    print(f"FROZEN_AT {elapsed:.1f}", flush=True)
                    failed = {"state": "frozen", "elapsed_seconds": elapsed}
                    break
    if shot_every > 0 and elapsed >= shot_from and elapsed - last_shot >= shot_every:
        last_shot = elapsed
        shots += take_shot(elapsed)
    if shot_on_action and shot_request.exists():
        shot_request.unlink()
        shots += take_shot(elapsed)
    serve_commands()
    serve_pushes()
    try:
        # A fix to screenrec.py takes effect between recordings, without a new round.
        if not screenrec.streams and Path(screenrec.__file__).stat().st_mtime != screenrec_mtime:
            screenrec = importlib.reload(screenrec)
            screenrec_mtime = Path(screenrec.__file__).stat().st_mtime
        screenrec.serve(run)
    except Exception as error:  # a broken recording must not end the round
        print("SCREENREC_ERROR", repr(error), flush=True)
    # Half a second before the next look at the loader, cut short by a request from rsh.py or
    # devpush.py: otherwise each of their round trips waits out the rest of it, about half of the
    # 1 s that every annsh command and pushed piece took in kernel-12377-s2h-s2h.
    idle_until = time.monotonic() + 0.5
    while time.monotonic() < idle_until and not requests_waiting():
        time.sleep(0.05)
for open_stream in list(screenrec.streams.values()):
    open_stream.close()
print("SAMPLED_SECONDS", time.monotonic() - start, "failed_call", failed, flush=True)
if (run / "leave-running").exists():
    leave_running(time.monotonic() - start)


FETCH_LINE = re.compile(rb"fetch: (\w+) 0x([0-9a-f]+) 0x([0-9a-f]+)")


def fetch_regions():
    """What the kernel kept in its window for the host, by the "fetch: NAME ADDRESS LENGTH" lines of
    the logs saved so far (the Wi-Fi card's RAM dump with pcie_rddm=1): the last line per name."""
    found = {}
    for path in sorted(run.glob("*.log")):
        for match in FETCH_LINE.finditer(path.read_bytes()):
            found[match.group(1).decode()] = (match.group(2).decode(), match.group(3).decode())
    return found


def teardown():
    """Save available logs and reset only supported terminal states. Return the final observed
    state and whether the reset command was acknowledged.

    Every action re-reads the state. `oem stop` only asks: a kernel that held the GPU stops
    answering, and the loader reports hung-held once that kernel has been silent for its own 50 s,
    which is far longer than the stop takes to be acknowledged. A reboot is refused while a kernel
    is running, so a state that never leaves running is reported instead of reset."""
    stopped = False
    for _ in range(3):
        name = state()
        if name == "unknown":
            return name, False
        if name == "idle":
            return name, False
        if name == "running":
            if stopped:
                call(["oem", "log"], 8, False)
                call(["get_staged", run / "running.log"], 40, False)
                check_boot_header(run / "running.log", expected_kernel_bytes)
                return name, False
            stopped = True
            call(["oem", "stop"], 20, False)
            deadline = time.monotonic() + STOP_WAIT_SECONDS
            while time.monotonic() < deadline and state() == "running":
                time.sleep(1)
            continue
        # The HUNG branch composed the kernel log into the staging area already; "oem log" would
        # compose the loader's own serial log over it (32,767 bytes, `log_buf`), which is how the
        # 2026-10-27 rounds lost the stop-side lines. Take that snapshot first and keep both.
        call(["get_staged", run / f"{name}.log"], 40, False)
        check_boot_header(run / f"{name}.log", expected_kernel_bytes)
        call(["oem", "log"], 8, False)
        call(["get_staged", run / f"{name}-serial.log"], 40, False)
        check_boot_header(run / f"{name}-serial.log", expected_kernel_bytes)
        if name not in ("returned", "returned-held", "hung", "hung-held"):
            return name, False
        if re.fullmatch(re.escape(name) + r"(?: [0-9a-fA-F]+ 0)?", variable("result", check=False)) is None:
            return "unknown", False
        # the reset below clears what the kernel kept for the host, so it is saved first, as NAME.bin
        for label, (address, length) in fetch_regions().items():
            staged = call(["oem", "stage", address, length], 8, False)
            if staged["rc"] == 0 and "FAILED" not in staged["output"]:
                call(["get_staged", run / f"{label}.bin"], 120, False)
        # A kernel that came back ("returned"; one that held the GPU never does) leaves its file for
        # the host (annsh "outbox", kern.annibale.outbox) as the run's recording; without one: FAIL.
        staged = call(["oem", "recording"], 8, False) if name == "returned" else None
        if staged and staged["rc"] == 0 and "FAILED" not in staged["output"]:
            call(["get_staged", run / "outbox.bin"], 300, False)
        if os.environ.get("LOADER_IMAGE"):
            recovery = subprocess.run([sys.executable, str(Path(__file__).with_name("recover-loader.py")),
                                       str(run / "loader-recovery")], capture_output=True, text=True)
            (run / "loader-recovery.log").write_text(recovery.stdout + recovery.stderr)
            return name, recovery.returncode == 0
        reply = call(["reboot"], 10, False)
        return name, reply["rc"] == 0 and "FAILED" not in reply["output"]
    return state(), False


left, reset = teardown()
if left == "returned-held" and failed is None:
    failed = {"state": left, "elapsed_seconds": time.monotonic() - start}
off_seen, mode, seconds = False, "unknown", 0.0
restarted = False
if left == "idle":
    # idle after `oem run` from a boot menu that still counts down: the device reset and started
    # again on its own, which the round records and fails on; otherwise the loader never went away
    menu = hold_boot_menu()
    restarted = menu is not None
    if restarted:
        print("RESTARTED: the loader answered from its boot menu; the device had reset and started again",
              flush=True)
        if failed is None:
            failed = {"state": "restarted", "elapsed_seconds": time.monotonic() - start}
    mode = "unknown" if menu is False else "loader"
elif reset:
    watch = time.monotonic()
    while time.monotonic() - watch < 90:
        try:
            enumeration = subprocess.run(["fastboot", "devices"], capture_output=True, text=True, timeout=3)
        except (OSError, subprocess.SubprocessError):
            time.sleep(0.5)
            continue
        if enumeration.returncode or "FAILED" in enumeration.stdout + enumeration.stderr:
            time.sleep(0.5)
            continue
        devices = [line.split() for line in enumeration.stdout.splitlines()]
        if devices.count(["xnuloader", "fastboot"]) == 1:
            # Interrupt standalone boot_a's 5 s countdown menu so it stays in Fastboot idle mode.
            recovery = call(["oem", "recovery"], 8, False)
            # A reset can finish between two polls, so the gap is recorded rather than required:
            # a loader that answers idle over an empty RAM disk is the fresh one the next run needs.
            if recovery["rc"] == 0 and "FAILED" not in recovery["output"] and fresh_loader():
                mode = "loader"
                break
        else:
            off_seen = True
            android = subprocess.run(["adb", "devices"], capture_output=True, text=True, timeout=3).stdout
            if any(len(parts := line.split()) == 2 and parts[1] == "device" for line in android.splitlines()):
                mode = "android"
                break
        time.sleep(0.5)
    seconds = time.monotonic() - watch
summary = {"off_seen": off_seen, "mode": mode, "seconds": seconds, "left": left, "reset": reset,
           "restarted": restarted, "failed": failed, "samples": index, "loader_build_id": loader_build_id,
           "payload_sha256": staged["sha256"],
           "resident_boot_sha256": resident_boot["sha256"],
           "status": call(["getvar", "result"], 8, False)["output"] if mode == "loader" else None,
           # the daily evidence for "the device never stays somewhere only a person can leave it":
           # after every round the loader must still identify as xnuloader and answer idle.
           "product": call(["getvar", "product"], 8, False)["output"] if mode == "loader" else None}
# Log sizes are what the round's coverage claim rests on, so the teardown records them instead of
# leaving the reader to stat the directory.
summary["shots"] = shots
if frozen is not None:
    summary["frozen"] = frozen
summary["logs"] = {path.name: path.stat().st_size
                   for path in sorted(run.glob("*.log"))}
summary["ready_for_next_run"] = mode == "loader" and fresh_loader()
for p in sorted(run.glob("*.log")):
    check_boot_header(p, expected_kernel_bytes)
(run / "reboot.json").write_text(json.dumps(summary, indent=2) + "\n")
print("REBOOT_END", summary, flush=True)
if failed is not None or not summary["ready_for_next_run"]:
    sys.exit(1)
