#!/usr/bin/env python3
"""Wait for active en0 with IPv4 and an IPv4 default route through en0."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent


def probe(round_dir, deadline):
    checks = (("interface", ("/sbin/ifconfig", "en0")), ("route", ("/sbin/route", "-n", "get", "default")))
    sample = {"elapsed_seconds": 0, "ipv4": False, "link_active": False, "default_route_en0": False, "exit": {}}
    for name, args in checks:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        try:
            result = subprocess.run([sys.executable, str(HERE / "rsh.py"), str(round_dir), *args],
                                    capture_output=True, text=True, timeout=remaining)
        except subprocess.TimeoutExpired:
            sample["exit"][name] = 124
            break
        sample["exit"][name] = result.returncode
        if result.returncode in (2, 3):
            break
        if result.returncode != 0:
            continue
        if name == "interface":
            sample["link_active"] = bool(re.search(r"(?m)^\s*status: active\s*$", result.stdout))
            sample["ipv4"] = bool(re.search(r"(?m)^\s*inet (?!0\.0\.0\.0\b|169\.254\.)\d+\.\d+\.\d+\.\d+\b",
                                            result.stdout))
        else:
            sample["default_route_en0"] = bool(re.search(r"(?m)^\s*interface:\s+en0\s*$", result.stdout))
    return sample


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round_dir", type=Path)
    parser.add_argument("--seconds", type=int, default=60)
    args = parser.parse_args()
    run = args.round_dir / "run"
    if args.seconds <= 0 or not (run / "boot-unlocked").is_file():
        parser.error("use a boot-unlocked round and a positive timeout")
    start = time.monotonic()
    deadline = start + args.seconds
    samples = []
    ready = False
    while time.monotonic() < deadline:
        sample = probe(args.round_dir, deadline)
        sample["elapsed_seconds"] = round(time.monotonic() - start, 2)
        samples.append(sample)
        ready = sample["ipv4"] and sample["link_active"] and sample["default_route_en0"]
        if ready or any(code in (2, 3, 127, 124) for code in sample["exit"].values()):
            break
        time.sleep(min(2, max(0, deadline - time.monotonic())))
    report = run / f"wifi-ready-{time.time_ns()}.json"
    report.write_text(json.dumps({"ready": ready, "samples": samples}, indent=2) + "\n")
    print(f"{'Wi-Fi ready: en0 has IPv4 and the default route' if ready else 'Wi-Fi verification failed'} ({report})")
    return 0 if ready else 1


if __name__ == "__main__":
    sys.exit(main())
