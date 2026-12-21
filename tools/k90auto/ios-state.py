#!/usr/bin/env python3
"""Collect read-only iOS state through the running round's existing rsh channel.

usage: tools/k90auto/ios-state.py ROUND_DIR [--ls PATH] [--sysctl NAME] [--threads PID]
       [--process PID] [--output FILE] [--bluetooth]

The default report includes ps, trollstorehelper list, /Applications and the standard IPA/download staging
directories. trollstorehelper list covers user-installed bundles; use trollstorehelper open and the home screen to check
system-registered applications. Extra queries are read-only. The JSON keeps each command's exit status and output so a
missing path stays distinguishable from a transport failure. This script never talks to fastboot
itself. With --bluetooth, collect ps and Bluetooth counters instead of the default inventory.
For a running-held round rsh.py talks directly to the device; only use the current round when idle.
"""
import argparse
import datetime
import json
import rsh
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
BT_COUNTERS = ("bt_ready", "bt_ended", "bt_piece", "bt_uart_baud", "bt_uart_rx_overruns", "btstat")
DEFAULT_COMMANDS = (
    ("processes", ("ps",)),
    ("installed_apps", ("/annibale/bin/trollstorehelper", "list")),
    ("applications", ("ls", "/Applications")),
    ("downloads", ("ls", "/private/var/mobile/Library/Downloads")),
    ("ipa_staging", ("ls", "/private/var/tmp/ipa")),
)


def collect(round_dir, extra_ls=(), sysctls=(), thread_pids=(), output=None, *, process_pids=(), bluetooth=False):
    run = round_dir / "run"
    if not run.is_dir() or ((run / "reboot.json").exists() and not (bluetooth and rsh.left_running(run))):
        raise RuntimeError(f"{run} is not a running round")
    commands = list(DEFAULT_COMMANDS[:1] if bluetooth else DEFAULT_COMMANDS)
    if bluetooth:
        sysctls = [*(f"kern.annibale.{key}" for key in BT_COUNTERS), *sysctls]
    commands.extend((f"ls:{path}", ("ls", path)) for path in extra_ls)
    commands.extend((f"sysctl:{name}", ("sysctl", name)) for name in sysctls)
    for pid in thread_pids:
        commands.append((f"threads:{pid}", ("threads", str(pid))))
        commands.append((f"thread_dump:{pid}", ("dump", str(pid))))
    commands.extend((f"process:{pid}", ("process", str(pid))) for pid in process_pids)

    report = {
        "round_dir": str(round_dir),
        "started_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "commands": [],
        "status": "collecting",
    }
    for name, words in commands:
        result = subprocess.run(
            [sys.executable, str(HERE / "rsh.py"), str(round_dir), *words],
            capture_output=True, text=True,
        )
        record = {
            "name": name,
            "command": list(words),
            "exit": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
        report["commands"].append(record)
        print(f"{name}: exit {result.returncode}, {len(result.stdout.splitlines())} output lines", flush=True)
        if result.returncode in (2, 3):
            report["status"] = "transport_failed"
            report["failed_command"] = name
            break
    else:
        report["status"] = "complete"
    report["finished_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    destination = output or run / f"ios-state-{time.time_ns()}.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"state: {report['status']}; report: {destination}")
    return report, destination


def positive_pid(value):
    try:
        pid = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("PID must be an integer from 1 to 2147483647") from None
    if not 1 <= pid <= 2147483647:
        raise argparse.ArgumentTypeError("PID must be an integer from 1 to 2147483647")
    return pid


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round_dir", type=Path)
    parser.add_argument("--bluetooth", action="store_true", help="collect ps and Bluetooth startup counters")
    parser.add_argument("--ls", dest="extra_ls", action="append", default=[], metavar="PATH")
    parser.add_argument("--sysctl", dest="sysctls", action="append", default=[], metavar="NAME")
    parser.add_argument("--threads", action="append", type=int, default=[], metavar="PID")
    parser.add_argument("--process", dest="processes", action="append", type=positive_pid, default=[], metavar="PID")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    try:
        report, _ = collect(args.round_dir, args.extra_ls, args.sysctls, args.threads, args.output,
                            process_pids=args.processes, bluetooth=args.bluetooth)
    except (OSError, RuntimeError) as error:
        parser.exit(2, f"ios-state: {error}\n")
    return 2 if report["status"] == "transport_failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
