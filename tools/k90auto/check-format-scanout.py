#!/usr/bin/env python3
"""Verify the seven scanout captures from the isolated BGRA/l10r display test."""
import argparse
import hashlib
from pathlib import Path

from shotraw import inspect_shot

PHASES = ("bgra", "bgra_same", "l10r", "l10r_same", "bgra_back", "bgra_dirty", "bgra_dirty_other_slot")
EDGES = (300, 400, 1800, 1900)


def check_frame(path, phase):
    width, height, stride, fmt = inspect_shot(path)
    if (width, height, stride, fmt) != (1156, 2510, 4624, "bgra"):
        raise ValueError(f"{path.name}: unexpected scanout geometry")
    digest = hashlib.sha256()
    count = 0
    with path.open("rb") as stream:
        for y in range(height):
            row = stream.read(stride)
            digest.update(row)
            source_y = (y + 0.5) * 2622 / height - 0.5
            # The top contains the island; filter taps mix colors at each band edge.
            if y < 160 or any(abs(source_y - edge) < 3 for edge in EDGES):
                continue
            bgr = (48, 70, 252) if phase.startswith("l10r") else (192, 104, 36)
            if phase.startswith("bgra_dirty") and 300 < source_y < 400:
                bgr = (41, 87, 131)
            if phase == "bgra_dirty_other_slot" and 1800 < source_y < 1900:
                bgr = (211, 66, 81)
            for channel, value in enumerate(bgr):
                if row[channel::4].count(value) != width:
                    raise ValueError(f"{path.name}: wrong color in scanout row {y}")
            count += width
    return digest.hexdigest(), count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("screens", type=Path)
    args = parser.parse_args()
    digests = {}
    for phase in PHASES:
        digests[phase], count = check_frame(args.screens / (phase + ".raw"), phase)
        print(f"{phase}: {count} interior pixels matched")
    for before, after in (("bgra", "bgra_same"), ("l10r", "l10r_same"), ("bgra", "bgra_back")):
        if digests[before] != digests[after]:
            raise ValueError(f"{before} and {after}: full frames differ")


if __name__ == "__main__":
    main()
