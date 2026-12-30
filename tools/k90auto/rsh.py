#!/usr/bin/env python3
"""Run one command on the iOS that a round is running, and print its output.

usage: tools/k90auto/rsh.py ROUND_DIR COMMAND...
       tools/k90auto/rsh.py - COMMAND...

ROUND_DIR is the directory make-payload.py printed and run-auto.py is running. The round must carry
/annibale/bin/annsh in its rc.jobs and boot a kernel and loader with the command mailbox (kernel
loader_live magic3, loader "oem sh"). run-auto.py stays the only process that talks to the device:
this drops the command into ROUND_DIR/run/cmd-request-*.txt and waits for run-auto.py to send it
and to read the log into ROUND_DIR/run/cmd-SEQ.log. Later completion can also be read from
the latest periodic s*.log snapshot.

A round that run-auto.py left running on the device (cycle.py without --hold or --teardown; its
run/reboot.json says "left": "running-held") has no run-auto.py to relay commands. For it, and for
"-" in place of ROUND_DIR, this sends the command itself with fastboot oem sh and reads the
loader's log until the command ends. Use that only while no other process talks to the device.

The command is either one line of up to 119 UTF-8 bytes sent directly with `oem sh`, or a longer /
multi-line script (up to 1 MiB, without CR or NUL) staged into `kern.annibale.inbox` and run with
`annsh`'s `inbox` built-in (note: staging a script into the inbox replaces any binary file pushed
earlier with `oem push`, so run `pull` as its own single-line command first). Words on each line
are split on blanks with no quoting; the built-ins are listed in
hackios-xnu-userland/userland/src/apps/annsh.c. annsh applies its own command
deadline, and a slow native call can also finish after the default output wait. Set
RSH_OUTPUT_TIMEOUT for callers that need a longer observation window.

Exit status: the command's own, 2 when it could not be sent, 3 when no end of its output arrived.
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
try:
    import usbmux  # noqa: E402
except ImportError:
    usbmux = None  # noqa: E402

SEND_TIMEOUT = int(os.environ.get("RSH_SEND_TIMEOUT", "30"))  # run-auto.py looks at requests every half second
OUTPUT_TIMEOUT = int(os.environ.get("RSH_OUTPUT_TIMEOUT", "40"))  # Native calls and log snapshots can outlast the default wait


def end_pattern(seq):
    # Not anchored at the line start: another process's unfinished console line can precede
    # annsh's (kernel-12377-s2h-s2h cmd-63.log: "2026-11-29 21:43:57.annsh 63| pull: ...").
    return re.compile(rf"annsh {seq} exit (-?\d+) (\d+) ms$", re.M)


def command_end(seq, text):
    done = end_pattern(seq).search(text)
    # A live ring can wrap during the copy. Wait for another snapshot of the same command.
    if done and text.find(f"annsh {seq} start ", done.end()) >= 0:
        return None
    return done


def finish(seq, text_seen, where, observe=None):
    """Print the output lines of command SEQ and return its exit status, or 3 without its end."""
    done = command_end(seq, text_seen)
    if done is None and end_pattern(seq).search(text_seen):
        print(f"rsh: annsh {seq} exit precedes its start in {where}", file=sys.stderr)
        return 3
    line_mark = f"annsh {seq}| "
    for line in text_seen.splitlines():
        at = line.find(line_mark)
        if at >= 0:
            print(line[at + len(line_mark):])
        elif f"annsh {seq} dropped" in line:
            print(f"rsh: {line}", file=sys.stderr)
    if done is None:
        started = f"annsh {seq} start" in text_seen
        print(f"rsh: no end of the output in {where}"
              f"{'' if started else ', and annsh never started it (is /annibale/bin/annsh in rc.jobs?)'}; "
              f"later lines may be in the round's next s*.log", file=sys.stderr)
        return 3
    if observe is not None:
        observe(seq, text_seen, done.start())
    # Keep buffered native output before the completion record in merged logs.
    sys.stdout.flush()
    print(f"rsh: exit {done.group(1)} after {done.group(2)} ms", file=sys.stderr)
    return int(done.group(1)) & 0xff


def stage_inbox_direct(payload_bytes):
    """Push PAYLOAD_BYTES into the running kernel's inbox directly over fastboot."""
    staged_file = Path(f"/tmp/rsh-inbox-{time.time_ns()}-{os.getpid()}.txt")
    try:
        staged_file.write_bytes(payload_bytes)
        pushed = subprocess.run(["fastboot", "-s", "xnuloader", "oem", "push"], capture_output=True, text=True)
        if pushed.returncode != 0 or "FAILED" in pushed.stdout + pushed.stderr:
            print(f"rsh: oem push failed:\n{pushed.stdout}{pushed.stderr}", file=sys.stderr)
            return False
        staged = subprocess.run(["fastboot", "-s", "xnuloader", "stage", str(staged_file)],
                                capture_output=True, text=True)
        if staged.returncode != 0 or "FAILED" in staged.stdout + staged.stderr:
            print(f"rsh: inbox stage failed:\n{staged.stdout}{staged.stderr}", file=sys.stderr)
            return False
        return True
    finally:
        staged_file.unlink(missing_ok=True)


def stage_inbox_via_round(run, payload_bytes):
    """Ask run-auto.py to push PAYLOAD_BYTES into the running kernel's inbox."""
    tag = f"{time.time_ns()}-{os.getpid()}"
    payload_file = run / f".rsh-inbox-{tag}.txt"
    partial = run / f".push-request-{tag}.tmp"
    reply = run / f"push-reply-{tag}.json"
    try:
        payload_file.write_bytes(payload_bytes)
        partial.write_text(str(payload_file.resolve()) + "\n")
        partial.rename(run / f"push-request-{tag}.txt")
        deadline = time.monotonic() + SEND_TIMEOUT
        while not reply.exists():
            if time.monotonic() > deadline:
                print("rsh: run-auto.py did not pick up the inbox push; is the round still running?", file=sys.stderr)
                return False
            time.sleep(0.2)
        answer = json.loads(reply.read_text())
        if not answer.get("ok"):
            print(f"rsh: inbox push failed:\n{answer.get('output', '').strip()}", file=sys.stderr)
            return False
        return True
    finally:
        partial.unlink(missing_ok=True)
        (run / f"push-request-{tag}.txt").unlink(missing_ok=True)
        payload_file.unlink(missing_ok=True)


def direct_usbmux(text, dev, observe=None):
    """Run TEXT over the K90M usbmux side-channel (no 119-byte limit)."""
    try:
        client = usbmux.K90SideChannelClient(device=dev)
        exit_code, elapsed_ms, output = client.exec_cmd(text, timeout_ms=OUTPUT_TIMEOUT * 1000)
    except Exception as exc:
        print(f"rsh: usbmux exec failed: {exc}", file=sys.stderr)
        return usbmux.errno_to_exit_code(exc)
    decoded = output.decode("utf-8", errors="replace")
    if decoded:
        sys.stdout.write(decoded)
        if not decoded.endswith("\n"):
            sys.stdout.write("\n")
    if observe is not None:
        observe(0, decoded, len(decoded))
    sys.stdout.flush()
    print(f"rsh: exit {exit_code} after {elapsed_ms} ms", file=sys.stderr)
    return int(exit_code) & 0xff


def direct(text, observe=None):
    """Send TEXT over xnuloader fastboot, or auto-fallback to K90M usbmux side-channel."""
    if usbmux is not None:
        try:
            transport, dev = usbmux.select_direct_transport()
        except usbmux.UsbmuxError as exc:
            print(f"rsh: {exc}", file=sys.stderr)
            return 2
        if transport == "usbmux" and dev is not None:
            return direct_usbmux(text, dev, observe)
    raw = text.encode("utf-8")
    wire = text
    if len(raw) > 119 or "\n" in text:
        if not stage_inbox_direct(raw + b"\n"):
            return 2
        wire = "inbox"
    sent = subprocess.run(["fastboot", "-s", "xnuloader", "oem", f"sh {wire}"], capture_output=True, text=True)
    match = re.search(r"^\(bootloader\) (\d+)\s*$", sent.stdout + sent.stderr, re.M)
    if sent.returncode != 0 or match is None:
        print(f"rsh: the loader did not take the command:\n{sent.stdout}{sent.stderr}", file=sys.stderr)
        return 2
    seq = int(match.group(1))
    log = Path(f"/tmp/rsh-direct-{seq}-{os.getpid()}.log")
    text_seen = ""
    deadline = time.monotonic() + OUTPUT_TIMEOUT
    poll_delays = (0.11, 0.08, 0.12, 0.2, 0.3) if wire.startswith("pull ") else (0.03, 0.06, 0.12, 0.2, 0.3)
    attempt = 0
    try:
        while time.monotonic() < deadline:
            time.sleep(poll_delays[min(attempt, len(poll_delays) - 1)])
            attempt += 1
            subprocess.run(["fastboot", "-s", "xnuloader", "oem", "log"], capture_output=True)
            pulled = subprocess.run(["fastboot", "-s", "xnuloader", "get_staged", str(log)], capture_output=True)
            if pulled.returncode == 0 and log.exists():
                text_seen = log.read_text(errors="replace")
                if command_end(seq, text_seen):
                    break
    finally:
        log.unlink(missing_ok=True)
    return finish(seq, text_seen, "the loader log", observe)


def via_round(run, text, observe=None):
    """Hand TEXT to the run-auto.py of RUN and read its cmd-SEQ.log and snapshots."""
    raw = text.encode("utf-8")
    wire = text
    if len(raw) > 119 or "\n" in text:
        if not stage_inbox_via_round(run, raw + b"\n"):
            return 2
        wire = "inbox"
    name = f"cmd-request-{time.time_ns()}-{os.getpid()}"
    partial = run / f".{name}.tmp"
    partial.write_text(wire + "\n")
    partial.rename(run / f"{name}.txt")

    reply = run / f"cmd-reply-{name[len('cmd-request-'):]}.json"
    deadline = time.monotonic() + SEND_TIMEOUT
    while not reply.exists():
        if time.monotonic() > deadline:
            print("rsh: run-auto.py did not pick the command up; is the round still running?", file=sys.stderr)
            return 2
        time.sleep(0.05)
    answer = json.loads(reply.read_text())
    if answer["seq"] is None:
        print(f"rsh: the loader did not take the command:\n{answer['output'].strip()}", file=sys.stderr)
        return 2
    seq = answer["seq"]

    log = run / f"cmd-{seq}.log"
    deadline = time.monotonic() + OUTPUT_TIMEOUT
    text_seen = ""
    while time.monotonic() < deadline:
        logs = [log]
        snapshots = [path for path in run.glob("s*.log") if re.fullmatch(r"s[0-9]+\.log", path.name)]
        if snapshots:
            logs.append(max(snapshots, key=lambda path: int(path.stem[1:])))
        for source in logs:
            if source.exists():
                candidate = source.read_text(errors="replace")
                if command_end(seq, candidate):
                    return finish(seq, candidate, source.name, observe)
                if source == log:
                    text_seen = candidate
        time.sleep(0.1)
    return finish(seq, text_seen, log.name, observe)


def left_running(run):
    try:
        return json.loads((run / "reboot.json").read_text()).get("left") == "running-held"
    except (OSError, ValueError):
        return False


def execute(target, text, observe=None):
    """Run one remote command; observe(seq, log, end_offset) can inspect its completed log."""
    text = text.strip()
    raw = text.encode("utf-8")
    if not text or len(raw) > (1 << 20) or "\r" in text or "\x00" in text:
        print("rsh: the command must be 1 to 1048576 UTF-8 bytes without CR or NUL", file=sys.stderr)
        return 2
    if target == "-":
        return direct(text, observe)
    run = Path(target) / "run"
    if run.is_dir() and not (run / "reboot.json").exists():
        return via_round(run, text, observe)
    if run.is_dir() and left_running(run):
        return direct(text, observe)
    print(f"rsh: {run} is not a running round", file=sys.stderr)
    return 2


def main():
    if len(sys.argv) < 3:
        print(__doc__.strip())
        return 2
    return execute(sys.argv[1], " ".join(sys.argv[2:]))


if __name__ == "__main__":
    sys.exit(main())
