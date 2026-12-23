#!/usr/bin/env python3
"""Read two K90 idle snapshots without touching the screen or the network."""
import argparse
import json
from pathlib import Path
import re
from statistics import mean
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
BATTERY = ("battery_temperature_c", "battery_charging", "battery_charger_present")
COUNTERS = ("irq", "timer", "ipi", "c4", "c4_err", "cl5")
RING_SOURCES = ("timeout", "signal", "irq", "other")
COMMAND = "\n".join([*(f"sysctl kern.annibale.{key}" for key in (*BATTERY, "cpus")), "ps"])
RING_COMMAND = "sysctl kern.annibale.wifi_rings"
UFS_COUNTERS = ("interrupts", "requests", "bytes", "writes", "write_bytes")
UFS_COMMAND = "\n".join(f"sysctl kern.annibale.ufs_native_{key}" for key in UFS_COUNTERS)
POWER_CAPTURE = "kern.annibale.battery_power_capture"
POWER_REPORT = "kern.annibale.battery_power_report"
POWER_COLUMNS = "uptime_ms utc_ms usb_uV usb_uA battery_uV battery_uA temp_centiC soc shown ext status slept_ms"
BATTERY_STATUS_FULL = 4
# Allow the kernel's 5 s poll interval plus scheduling and PMIC response delay.
POWER_MAX_GAP_MS = 7000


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
            fields = dict(re.findall(r"\b(irq|timer|ipi|c4|c4_err|cl5|c4_call_us) (\d+)\b", line))
            if set(COUNTERS) <= fields.keys():
                cpus[int(match[1])] = {key: int(val) for key, val in fields.items()}
        elif match := re.fullmatch(r"\s*(\d+)\s+\d+\s+\d+\s+(\d+\.\d+)\s+(\d+\.\d+)\s+\d+\s+(.+)", line):
            processes[(int(match[1]), match[4])] = float(match[2]) + float(match[3])
    if not cpus or not processes or idle is None or any(key not in battery for key in BATTERY):
        raise ValueError("incomplete battery, CPU or process output")
    return battery, idle, cpus, processes


def wifi_rings(text):
    prefix = "kern.annibale.wifi_rings = "
    for line in text.splitlines():
        if line.startswith(prefix):
            fields = dict(re.findall(r"\b([a-z_]+)=(\d+)\b", line[len(prefix):]))
            if all(key in fields for source in RING_SOURCES for key in (source, f"{source}_work")):
                return {key: int(value) for key, value in fields.items()}
    raise ValueError("missing Wi-Fi ring counters; boot a kernel that provides wifi_rings")


def compare(before, after, seconds, include_rings=False, include_ufs=False):
    a, idle, cpus, processes = parse(before)
    b, end_idle, end_cpus, end_processes = parse(after)
    if idle != end_idle or cpus.keys() != end_cpus.keys():
        raise ValueError("CPU configuration changed between samples")
    counters = {key: sum(end_cpus[cpu][key] - cpus[cpu][key] for cpu in cpus) for key in COUNTERS}
    if any(end_cpus[cpu][key] < cpus[cpu][key] for cpu in cpus for key in COUNTERS):
        raise ValueError("CPU counters went backwards")
    usage = sorted(((end_processes[k] - processes[k], *k) for k in processes.keys() & end_processes.keys()),
                   reverse=True)
    report = {
        "interval_s": round(seconds, 3), "battery": [a, b], "cpu_idle": idle, "cpu_counter_delta": counters,
        "cpu_rate_per_s": {key: round(counters[key] / seconds, 1) for key in ("irq", "timer", "ipi")},
        "process_cpu_s": [{"name": name, "pid": pid, "cpu_s": round(cpu_s, 2)} for cpu_s, pid, name in usage],
        "exited": sorted(name for _, name in processes.keys() - end_processes.keys()),
        "started": sorted(name for _, name in end_processes.keys() - processes.keys()),
    }
    if all("c4_call_us" in row for snapshot in (cpus, end_cpus) for row in snapshot.values()):
        elapsed = {cpu: end_cpus[cpu]["c4_call_us"] - cpus[cpu]["c4_call_us"] for cpu in cpus}
        if any(value < 0 for value in elapsed.values()):
            raise ValueError("C4 call time went backwards")
        report["c4_call_us_by_cpu"] = elapsed
    if include_rings:
        first, last = wifi_rings(before), wifi_rings(after)
        report["wifi_rings"] = {}
        for source in RING_SOURCES:
            scans, work = (last[key] - first[key] for key in (source, f"{source}_work"))
            if scans < 0 or work < 0:
                raise ValueError("Wi-Fi ring counters went backwards")
            report["wifi_rings"][source] = {"scans": scans, "work": work, "scans_per_s": round(scans / seconds, 1)}
    if include_ufs:
        deltas = {}
        for key in UFS_COUNTERS:
            values = [re.findall(rf"^kern\.annibale\.ufs_native_{key} = (\d+)$", text, re.M)
                      for text in (before, after)]
            if any(len(sample) != 1 for sample in values):
                raise ValueError(f"each idle snapshot must contain one UFS {key} counter")
            first, last = (int(sample[0]) for sample in values)
            if last < first:
                raise ValueError(f"UFS {key} went backwards")
            deltas[key] = last - first
        irq = deltas.pop("interrupts")
        report["ufs_interrupts"] = {"delta": irq, "per_s": round(irq / seconds, 1)}
        report["ufs_work"] = deltas
    return report


def process_io(text):
    items = {}
    for match in re.finditer(r"^io (\d+) (\d+) (\d+) (\d+) (\d+) (.+)$", text, re.M):
        pid, start, read, written, logical = map(int, match.groups()[:5])
        items[pid, start, match[6]] = read, written, logical
    if not items:
        raise ValueError("missing per-process I/O counters; use an annsh that supports 'ps io'")
    return items


def process_io_delta(before, after):
    a, b = process_io(before), process_io(after)
    rows = []
    for pid, start, name in a.keys() & b.keys():
        delta = tuple(y - x for x, y in zip(a[pid, start, name], b[pid, start, name]))
        if min(delta[:2]) >= 0 and any(delta):
            rows.append(dict(pid=pid, name=name, disk_read_bytes=delta[0],
                             disk_write_bytes=delta[1], logical_write_bytes=delta[2]))
    return sorted(rows, key=lambda row: (-row["logical_write_bytes"], -row["disk_write_bytes"], row["pid"]))


def power_report(text, duration_s):
    lines = text.splitlines()
    info = re.fullmatch(re.escape(POWER_REPORT) + r" = active=0 rows=(\d+) limit=(\d+)", lines[0]) if lines else None
    fields = POWER_COLUMNS.split()
    values = [tuple(map(int, line.split())) for line in lines[2:]]
    if (not info or lines[1:2] != [POWER_COLUMNS] or len(values) != int(info[1])
            or any(len(row) != len(fields) for row in values)):
        raise ValueError("incomplete in-memory battery power output")
    gaps = [b[0] - a[0] for a, b in zip(values, values[1:])]
    if any(gap <= 0 for gap in gaps):
        raise ValueError("battery power sample uptime did not increase")
    rows = [dict(zip(fields, row)) for row in values]
    full = [row for row in rows if row["ext"] == 1 and row["status"] == BATTERY_STATUS_FULL
            and min(row["usb_uV"], row["usb_uA"], row["battery_uV"]) > 0]
    span = sum(gaps)
    max_gap = max(gaps, default=0)
    result = {"samples": rows, "full_valid_samples": len(full), "sample_span_ms": span,
              "max_sample_gap_ms": max_gap,
              "full_usb_window": (1 < len(full) == len(rows) < int(info[2]) and max_gap <= POWER_MAX_GAP_MS
                                  and span >= duration_s * 1000 - 2 * POWER_MAX_GAP_MS)}
    if result["full_usb_window"]:
        usb = [row["usb_uV"] * row["usb_uA"] / 1e12 for row in rows]
        battery = [row["battery_uV"] * row["battery_uA"] / 1e12 for row in rows]
        result.update(usb_w=round(mean(usb), 3), battery_w=round(mean(battery), 3),
                      estimated_load_w=round(mean(usb) - mean(battery), 3),
                      usb_range_w=[round(min(usb), 3), round(max(usb), 3)])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round", type=Path)
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--wifi-rings", action="store_true", help="also measure Wi-Fi ring scans by wake source")
    parser.add_argument("--ufs", action="store_true", help="also measure UFS controller interrupts and traffic")
    parser.add_argument("--power", action="store_true", help="capture USB and battery samples in kernel memory")
    parser.add_argument("--process-io", action="store_true", help="also measure per-process I/O deltas")
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("--seconds must be at least 1")
    if args.power and args.seconds < 15:
        parser.error("--power needs at least 15 seconds to capture multiple samples")

    command = "\n".join(cmd for cmd in (UFS_COMMAND if args.ufs else "",
                                        RING_COMMAND if args.wifi_rings else "", COMMAND) if cmd)

    def remote(script, require_complete=False):
        result = subprocess.run([sys.executable, HERE / "rsh.py", args.round, script],
                                capture_output=True, text=True, check=True)
        if require_complete and "dropped" in result.stderr:
            raise ValueError("annsh truncated its output")
        return result.stdout

    def capture(value):
        if remote(f"sysctl {POWER_CAPTURE}={value}").strip() != f"{POWER_CAPTURE} = {value}":
            raise ValueError("missing battery power capture acknowledgement")

    def sample():
        start = time.monotonic()
        text = remote(command, require_complete=True)
        return (start + time.monotonic()) / 2, text

    try:
        if args.power:
            status = remote(f"sysctl {POWER_CAPTURE}\nsysctl kern.annibale.battery_trace").splitlines()
            if status != [f"{POWER_CAPTURE} = 0", "kern.annibale.battery_trace = 0"]:
                raise ValueError("battery power capture and disk trace must both be off before sampling")
        io_before = remote("ps io", require_complete=True) if args.process_io else ""
        t0, before = sample()
        try:
            if args.power:
                capture(1)
            time.sleep(args.seconds)
        finally:
            if args.power:
                capture(0)
        t1, after = sample()
        report = compare(before, after, t1 - t0, args.wifi_rings, args.ufs)
        if args.process_io:
            report["process_io"] = process_io_delta(io_before, remote("ps io", require_complete=True))
        if args.power:
            report["power"] = power_report(remote(f"sysctl {POWER_REPORT}", require_complete=True), args.seconds)
        out = args.round / "run" / f"idle-sample-{time.time_ns()}.json"
        with out.open("x") as file:
            json.dump(report, file, indent=2)
            file.write("\n")
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"idle-sample: {getattr(exc, 'stderr', None) or exc}")
    print(f"{out}: {report['battery'][0]['battery_temperature_c']} -> "
          f"{report['battery'][1]['battery_temperature_c']} C; {report['cpu_rate_per_s']}; "
          f"top CPU: {report['process_cpu_s'][:5]}")
    if args.wifi_rings:
        print(f"Wi-Fi rings: {report['wifi_rings']}")
    if args.power:
        measure = report["power"]
        print(f"Full USB samples: {measure['full_valid_samples']}/{len(measure['samples'])}; "
              f"USB input: {measure.get('usb_w', 'n/a')} W; battery: {measure.get('battery_w', 'n/a')} W")


if __name__ == "__main__":
    main()
