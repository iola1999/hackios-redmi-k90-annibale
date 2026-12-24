#!/usr/bin/env python3
"""Extract reproducible S12 weather timing facts from one boot's log and manifest."""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path


LINE = re.compile(r"^say\s+(?P<pid>\d+)\s+(?P<process>[^:]+):\s+oslog\s+[^:]+:\s*(?P<text>.*)$")
TIMELINE = re.compile(r"^tl:\s+\S+.*\bat\s+(?P<us>\d+)\s*$")
TOUCH_UP = re.compile(r"^tl:\s+p\s+3\b.*\bat\s+(?P<us>\d+)\s*$")
REQUEST = re.compile(r"\bStarting request:\s*(\S+)\s+for resource:")
ATTEMPT = re.compile(r"\bAttempting request with identifier:\s*(\S+)\s+for resource:")
ERROR = re.compile(r"\b(Ignoring error found during request racing|Short circuiting request race|Retrying:\s*(true|false)|Request failed:|Weather data NOT found in cache|About to fetch cached weather data|Fetched weather for location from CloudKit|Just cached currentWeather|noWeatherData)\b")
REPORTED_LOAD = re.compile(r"User witnessed\s+(\d+(?:\.\d+)?)s\s+of loading")


def read_manifest(path):
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError, TypeError):
        return {}
    pack = data.get("pack") if isinstance(data, dict) else None
    if not isinstance(pack, dict):
        return {}
    return {
        "ramdisk_sha256": (data.get("ramdisk") or {}).get("sha256"),
        "root_sha256": pack.get("root_sha256"),
        "jobs_effective": pack.get("jobs_effective") or [],
    }


def classify(text):
    found = set()
    if REQUEST.search(text):
        found.add("request_start")
    if "Sending request with User Agent=" in text:
        found.add("request_send")
    if ATTEMPT.search(text):
        found.add("attempt")
    match = ERROR.search(text)
    if match:
        value = match.group(1)
        if value.startswith("Ignoring error"):
            found.add("race_wait")
        elif value.startswith("Short circuiting"):
            found.add("race_short_circuit")
        elif value.startswith("Retrying:"):
            found.add("retry_false" if value.endswith("false") else "retry_true")
        elif value.startswith("Request failed"):
            found.add("request_failed")
        elif value.startswith("Weather data NOT"):
            found.add("cache_miss")
        elif value.startswith("About to fetch cached weather"):
            found.add("cache_fetch")
        elif value.startswith("Fetched weather for location from CloudKit"):
            found.add("cloudkit_fetch")
        elif value.startswith("Just cached currentWeather"):
            found.add("cache_store")
        elif value.startswith("noWeatherData"):
            found.add("no_weather_data")
    if "-42184" in text:
        found.add("fairplay_failure")
    if "AMSMescal" in text:
        found.add("mescal")
    if "AMSFairPlayGetHardwareInfo" in text:
        found.add("hardware_info")
    if "Timeline requested" in text:
        found.add("timeline_requested")
    if "watchdog fired" in text:
        found.add("watchdog")
    if "Reload failed" in text:
        found.add("reload_failed")
    return found


def parse_log(path, first=None, last=None):
    events = defaultdict(lambda: defaultdict(list))
    timeline = []
    touch_up = []
    reported_loads = {}
    with open(path, errors="replace") as stream:
        for number, line in enumerate(stream, 1):
            if (first is not None and number < first) or (last is not None and number > last):
                continue
            touch = TOUCH_UP.match(line)
            if touch:
                touch_up.append((number, int(touch.group("us"))))
            stamp = TIMELINE.match(line)
            if stamp:
                timeline.append((number, int(stamp.group("us"))))
            match = LINE.match(line)
            if not match:
                continue
            process = match.group("process").strip()
            text = match.group("text")
            load = REPORTED_LOAD.search(text)
            if load:
                try:
                    reported_loads[process] = round(float(load.group(1)) * 1000.0, 3)
                except ValueError:
                    pass
            for kind in classify(text):
                events[process][kind].append(number)
    return events, timeline, touch_up, reported_loads


def frame_duration(log, frames, first_valid, first=None, last=None):
    if not frames or first_valid is None:
        return None
    touch = None
    with open(log, errors="replace") as stream:
        for number, line in enumerate(stream, 1):
            if (first is not None and number < first) or (last is not None and number > last):
                continue
            match = TOUCH_UP.match(line)
            if match:
                touch = int(match.group("us"))
    selected = None
    with open(frames, errors="replace") as stream:
        for line in stream:
            try:
                frame = json.loads(line)
                number = int(frame["n"])
                kernel_s = float(frame["kernel_s"])
            except (ValueError, KeyError, TypeError):
                continue
            if number == first_valid:
                selected = kernel_s
                break
    if touch is None or selected is None:
        return None
    return round(selected * 1000.0 - touch / 1000.0, 3)


def choose_process(action):
    if action in ("timeline",):
        return "WeatherWidget"
    if action in ("preview", "reopen", "suggest"):
        return "Weather"
    if action == "background":
        return "weatherd"
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--action", choices=("suggest", "preview", "reopen", "timeline", "background"), required=True)
    parser.add_argument("--lines", metavar="FIRST-LAST")
    parser.add_argument("--frames", type=Path)
    parser.add_argument("--first-valid-frame", type=int)
    args = parser.parse_args(argv)
    if args.log.is_dir() or not args.log.is_file():
        print("weather-timing: --log must be a readable file", file=sys.stderr)
        return 1
    first = last = None
    if args.lines:
        try:
            first_text, last_text = args.lines.split("-", 1)
            first, last = int(first_text), int(last_text)
            if first < 1 or last < first:
                raise ValueError
        except ValueError:
            print("weather-timing: --lines must be FIRST-LAST with FIRST <= LAST", file=sys.stderr)
            return 2
    if (args.frames is None) != (args.first_valid_frame is None):
        print("weather-timing: --frames and --first-valid-frame are required together", file=sys.stderr)
        return 2
    if args.frames is not None and (args.frames.is_dir() or not args.frames.is_file()):
        print("weather-timing: --frames must be a readable file", file=sys.stderr)
        return 1
    try:
        events, timeline, touch_up, reported_loads = parse_log(args.log, first, last)
    except OSError as error:
        print(f"weather-timing: cannot read log: {error.__class__.__name__}", file=sys.stderr)
        return 1
    process = choose_process(args.action)
    if process is not None:
        selected = events.get(process, {})
        reported_load = reported_loads.get(process)
    else:
        selected = defaultdict(list)
        for values in events.values():
            for kind, lines in values.items():
                selected[kind].extend(lines)
        reported_load = next(iter(reported_loads.values()), None)
    manifest = read_manifest(args.manifest) if args.manifest else {}
    frame_ms = frame_duration(args.log, args.frames, args.first_valid_frame, first, last) if args.frames else None
    complete = True
    missing = []
    warnings = []
    if frame_ms is not None and frame_ms < 0:
        frame_ms = None
        complete = False
        missing.append("first valid frame precedes touch-up")
    elif args.frames is not None and frame_ms is None:
        complete = False
        missing.append("missing touch-up or first valid frame")
    result = {
        "schema": 1,
        "action": args.action,
        "process": process,
        "counts": {kind: len(selected.get(kind, [])) for kind in (
            "request_start", "request_send", "attempt", "race_wait", "race_short_circuit",
            "retry_false", "retry_true", "request_failed", "cloudkit_fetch",
            "cache_fetch", "cache_miss", "cache_store", "no_weather_data",
            "fairplay_failure", "mescal", "hardware_info", "timeline_requested",
            "watchdog", "reload_failed")},
        "line_ranges": {kind: [min(lines), max(lines)] for kind, lines in selected.items() if lines},
        "manifest": {key: (value if key != "jobs_effective" else len(value)) for key, value in manifest.items()},
        "reported_load_ms": reported_load,
        "first_frame_ms": frame_ms,
        "complete": complete,
        "missing": missing,
        "warnings": warnings,
    }
    if not selected:
        result["complete"] = False
        result["missing"].append("no weather oslog events for the target process in the selected lines")
    if selected.get("retry_false") and selected.get("retry_true"):
        result["warnings"].append("both retry decisions were observed")
    if len(touch_up) > 1:
        result["warnings"].append("multiple touch-up events in the selected lines")
    if touch_up and args.frames is None:
        result["warnings"].append("touch-up events were found but no frame index was supplied")
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
