#!/usr/bin/env python3
"""Two-way comparator for HackiOS ABI probe recordings against Mac native XNU baselines.

Recordings consist of lines of the form:
  @ <key>: <value>
terminated by:
  @ __end__: ok

Deviations live in tools/abi/deviations.txt, one pipe-separated rule per line:
  probe | key | hackios_value | reason

Two-way validation enforces BOTH directions:
  - Any undocumented difference from the Mac XNU baseline fails (regression).
  - Any documented deviation that now matches the Mac baseline fails (stale deviation).
  - Any documented deviation that changed to a third value fails.
  - Any deviation naming a key absent from expected/<probe>.txt fails (orphan deviation).
"""
import argparse
import sys
from pathlib import Path

END_KEY = "__end__"
END_VALUE = "ok"


class AbiParseError(ValueError):
    """Raised when a recording or deviations file violates format invariants."""


def parse_records(text: str, source: str = "<input>") -> dict[str, str]:
    records: dict[str, str] = {}
    saw_end = False
    for lineno, raw in enumerate(text.splitlines(), 1):
        if not raw.startswith("@ "):
            continue
        if saw_end:
            raise AbiParseError(f"{source}:{lineno}: unexpected record after @ {END_KEY}: {END_VALUE}")
        body = raw[2:]
        if ": " not in body:
            raise AbiParseError(f"{source}:{lineno}: malformed record (missing ': '): {raw!r}")
        key, val = body.split(": ", 1)
        if not key or key != key.strip():
            raise AbiParseError(f"{source}:{lineno}: empty or untrimmed key in {raw!r}")
        if key == END_KEY:
            if val != END_VALUE:
                raise AbiParseError(f"{source}:{lineno}: expected '@ {END_KEY}: {END_VALUE}', got {raw!r}")
            saw_end = True
            continue
        if key in records:
            raise AbiParseError(f"{source}:{lineno}: duplicate key {key!r}")
        records[key] = val
    if not saw_end:
        raise AbiParseError(f"{source}: missing terminal '@ {END_KEY}: {END_VALUE}'")
    return records


def parse_deviations(text: str, source: str = "deviations.txt") -> dict[tuple[str, str], tuple[str, str]]:
    devs: dict[tuple[str, str], tuple[str, str]] = {}
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) != 4:
            raise AbiParseError(
                f"{source}:{lineno}: expected 4 pipe-separated fields (probe | key | value | reason)"
            )
        probe, key, value, reason = parts
        if not probe or not key or not reason:
            raise AbiParseError(f"{source}:{lineno}: probe, key, and reason must be non-empty")
        if (probe, key) in devs:
            raise AbiParseError(f"{source}:{lineno}: duplicate deviation for ({probe}, {key})")
        devs[(probe, key)] = (value, reason)
    return devs


def compare_probe(
    probe: str,
    expected: dict[str, str],
    actual: dict[str, str],
    deviations: dict[tuple[str, str], tuple[str, str]] | None = None,
    strict_xnu: bool = False,
) -> tuple[list[str], int]:
    errors: list[str] = []
    matched_devs = 0
    probe_devs = {}
    if deviations and not strict_xnu:
        probe_devs = {k: v for (p, k), v in deviations.items() if p == probe}

    for key in sorted(probe_devs):
        if key not in expected:
            errors.append(f"{probe}: orphan deviation for key {key!r} (not in expected baseline)")

    for key in sorted(expected):
        if key not in actual:
            errors.append(f"{probe}: missing key {key!r} (expected {expected[key]!r})")
            continue
        exp_val = expected[key]
        act_val = actual[key]
        if act_val == exp_val:
            if key in probe_devs:
                dev_val, _ = probe_devs[key]
                errors.append(
                    f"{probe}: stale deviation for key {key!r}: actual now matches baseline {exp_val!r} "
                    f"(deviations.txt still lists {dev_val!r})"
                )
        else:
            if key not in probe_devs:
                errors.append(f"{probe}: mismatch on {key!r}: expected {exp_val!r}, got {act_val!r}")
            else:
                dev_val, _ = probe_devs[key]
                if act_val == dev_val:
                    matched_devs += 1
                else:
                    errors.append(
                        f"{probe}: deviation changed on {key!r}: baseline {exp_val!r}, "
                        f"deviations.txt {dev_val!r}, got {act_val!r}"
                    )

    for key in sorted(actual):
        if key not in expected:
            errors.append(f"{probe}: unexpected extra key {key!r} = {actual[key]!r}")

    return errors, matched_devs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--probe", required=True, help="Probe name")
    ap.add_argument("--expected", type=Path, required=True, help="Mac XNU baseline file")
    ap.add_argument("--actual", type=Path, required=True, help="Actual recording file (or - for stdin)")
    ap.add_argument("--deviations", type=Path, help="Path to deviations.txt")
    ap.add_argument("--strict-xnu", action="store_true", help="Disallow all deviations (Mac XNU self-check)")
    args = ap.parse_args()

    try:
        expected = parse_records(args.expected.read_text(encoding="utf-8"), str(args.expected))
        actual_text = sys.stdin.read() if str(args.actual) == "-" else args.actual.read_text(encoding="utf-8")
        actual = parse_records(actual_text, str(args.actual))
        devs = (
            parse_deviations(args.deviations.read_text(encoding="utf-8"), str(args.deviations))
            if args.deviations and args.deviations.is_file()
            else {}
        )
    except (OSError, AbiParseError) as exc:
        print(f"abi-compare: {exc}", file=sys.stderr)
        return 1

    errors, matched = compare_probe(args.probe, expected, actual, devs, strict_xnu=args.strict_xnu)
    if errors:
        for err in errors:
            print(f"FAIL {err}", file=sys.stderr)
        return 1
    suffix = f" ({matched} documented deviations)" if matched else ""
    print(f"PASS {args.probe}: {len(expected)} keys verified{suffix}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
