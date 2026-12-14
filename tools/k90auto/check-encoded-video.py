#!/usr/bin/env python3
"""Decode video_encode_test Annex B output independently and check frame order and luma."""
import argparse
import json
from pathlib import Path
import subprocess


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codec", choices=["avc1", "hvc1"])
    parser.add_argument("width", type=int)
    parser.add_argument("height", type=int)
    parser.add_argument("frames", type=int)
    parser.add_argument("stream", type=Path)
    args = parser.parse_args()
    w, h = args.width, args.height
    codec = {"avc1": "h264", "hvc1": "hevc"}[args.codec]
    meta = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                                    "stream=codec_name,width,height:frame=key_frame", "-of", "json", args.stream])
    info = json.loads(meta)
    stream, = info["streams"]
    if (stream["codec_name"], stream["width"], stream["height"]) != (codec, w, h):
        raise SystemExit(f"unexpected stream: {stream}")
    keys = [i for i, frame in enumerate(info["frames"]) if frame["key_frame"]]
    if 0 not in keys or (args.frames > 30 and 30 not in keys):
        raise SystemExit(f"missing initial or requested key frame: {keys}")

    # Sample inside the moving 48-pixel tiles, away from lossy edges.
    samples = 0
    with subprocess.Popen(["ffmpeg", "-v", "error", "-xerror", "-i", args.stream, "-pix_fmt", "gray",
                           "-f", "rawvideo", "-"], stdout=subprocess.PIPE) as proc:
        for frame in range(args.frames):
            data = proc.stdout.read(w * h)
            if len(data) != w * h:
                raise SystemExit(f"short frame {frame}")
            for y in range(19, h, 48):
                for x in range(6, w, 48):
                    shifted = x + frame * 5
                    if 4 <= shifted % 48 < 44:
                        light = ((shifted // 48) ^ (y // 48)) & 1
                        if (data[y * w + x] > 120) != light:
                            raise SystemExit(f"unexpected luma at frame {frame}, ({x}, {y})")
                        samples += 1
        if proc.stdout.read(1) or proc.wait() or not samples:
            raise SystemExit("unexpected extra data, decode error or no samples")
    print(f"{codec} {w}x{h}: {args.frames} frames, {samples} samples, key frames {keys}")


if __name__ == "__main__":
    main()
