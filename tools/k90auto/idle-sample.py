#!/usr/bin/env python3
"""Read two K90 idle snapshots without touching the screen or the network."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
BATTERY = ("battery_temperature_c", "battery_charging", "battery_current_ma")
COUNTERS = ("irq", "timer", "ipi", "c4", "c4_err", "cl5")
COMMAND = "\n".join([*(f"sysctl kern.annibale.{key}" for key in (*BATTERY, "cpus")), "ps"])


def parse(text):
    battery = {}
    cpus = {}
    processes = {}
    idle = None
    for line in text.splitlines():
        if match := re.fullmatch(r"kern\.annibale\.(battery_\w+) = (-?\d+)", line):
            battery[match[1]] = int(match[2])
        elif line.startswith("kern.annibale.cpus = "):
            idle = line.partition(" = ")[2]
        elif match := re.match(r"cpu (\d+) ", line):
            fields = dict(re.findall(r"\b(irq|timer|ipi|c4|c4_err|cl5) (\d+)\b", line))
            if fields.keys() == set(COUNTERS):
                cpus[int(match[1])] = {key: int(val) for key, val in fields.items()}
        elif match := re.fullmatch(r"\s*(\d+)\s+\d+\s+\d+\s+(\d+\.\d+)\s+(\d+\.\d+)\s+\d+\s+(.+)", line):
            processes[(int(match[1]), match[4])] = float(match[2]) + float(match[3])
    if not cpus or not processes or idle is None or any(key not in battery for key in BATTERY):
        raise ValueError("incomplete battery, CPU or process output")
    return battery, idle, cpus, processes


def compare(before, after, seconds):
    a, idle, cpus, processes = parse(before)
    b, end_idle, end_cpus, end_processes = parse(after)
    if idle != end_idle or cpus.keys() != end_cpus.keys():
        raise ValueError("CPU configuration changed between samples")
    counters = {key: sum(end_cpus[cpu][key] - cpus[cpu][key] for cpu in cpus) for key in COUNTERS}
    if any(end_cpus[cpu][key] < cpus[cpu][key] for cpu in cpus for key in COUNTERS):
        raise ValueError("CPU counters went backwards")
    usage = sorted(((end_processes[k] - processes[k], *k) for k in processes.keys() & end_processes.keys()),
                   reverse=True)
    return {
        "interval_s": round(seconds, 3), "battery": [a, b], "cpu_idle": idle, "cpu_counter_delta": counters,
        "cpu_rate_per_s": {key: round(counters[key] / seconds, 1) for key in ("irq", "timer", "ipi")},
        "process_cpu_s": [{"name": name, "pid": pid, "cpu_s": round(cpu_s, 2)} for cpu_s, pid, name in usage],
        "exited": sorted(name for _, name in processes.keys() - end_processes.keys()),
        "started": sorted(name for _, name in end_processes.keys() - processes.keys()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round", type=Path)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("--seconds must be at least 1")

    def sample():
        result = subprocess.run([sys.executable, HERE / "rsh.py", args.round, COMMAND],
                                capture_output=True, text=True, check=True)
        return time.monotonic(), result.stdout

    try:
        t0, before = sample()
        time.sleep(args.seconds)
        t1, after = sample()
        report = compare(before, after, t1 - t0)
        out = args.round / "run" / f"idle-sample-{time.time_ns()}.json"
        with out.open("x") as file:
            json.dump(report, file, indent=2)
            file.write("\n")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"idle-sample: {getattr(exc, 'stderr', None) or exc}")
    print(f"{out}: {report['battery'][0]['battery_temperature_c']} -> "
          f"{report['battery'][1]['battery_temperature_c']} C; {report['cpu_rate_per_s']}; "
          f"top CPU: {report['process_cpu_s'][:5]}")


if __name__ == "__main__":
    main()
