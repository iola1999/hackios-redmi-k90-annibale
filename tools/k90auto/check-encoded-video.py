#!/usr/bin/env python3
"""Decode video_encode_test Annex B output independently and check frame order and luma."""
import argparse
import json
import math
from pathlib import Path
import subprocess


def check_chart(args):
    """Compare the decoded 8-bit YUV samples to video_encode_test.m's fill_chart."""
    import numpy as np

    w, h = args.width, args.height
    x = np.arange(w, dtype=np.uint32)[None, :]
    y = np.arange(h // 2, dtype=np.uint32)[:, None]
    ramp = (48 + 112 * x // w + 48 * y // h).astype(np.int16)
    cb = (144 - 24 * x[:, ::2] // w).astype(np.int16)
    cr = (112 + 48 * y // h).astype(np.int16)
    y += h // 2
    n = w * h
    ramp_error = detail_error = uv_error = 0
    # Keep the video range. ffmpeg's gray conversion would expand 16..235 to 0..255.
    with subprocess.Popen(["ffmpeg", "-v", "error", "-xerror", "-i", args.stream, "-pix_fmt", "yuv420p",
                           "-f", "rawvideo", "-"], stdout=subprocess.PIPE) as proc:
        for frame in range(args.frames):
            data = proc.stdout.read(3 * n // 2)
            if len(data) != 3 * n // 2:
                raise SystemExit(f"short frame {frame}")
            decoded = np.frombuffer(data, dtype=np.uint8)
            top, bottom = decoded[:n].reshape(2, h // 2, w)
            u, v = decoded[n:].reshape(2, h // 2, w // 2)
            offset = x + 3 * frame
            edge = (offset + 5 * y // 8) % 137
            pattern = 82 + 49 * (((offset // 7) ^ (y // 9)) & 1)
            base = np.where(edge < 3, 224, np.where(edge < 9, 36, pattern)).astype(np.int16)
            # Match the unsigned 32-bit arithmetic in the test program.
            noise = (y * w + x + frame * n) * 2654435761
            noise = (noise ^ (noise >> 16)) * 2246822519
            detail = base - 8 + (noise >> 28).astype(np.int16)
            # Adjacent frames move three pixels. A dropped or repeated frame must not pass as low PSNR.
            row = bottom[:, 3:-3]
            current = np.abs(row - base[:, 3:-3]).sum()
            if current >= min(np.abs(row - base[:, :-6]).sum(), np.abs(row - base[:, 6:]).sum()):
                raise SystemExit(f"unexpected chart position at frame {frame}")
            ramp_error += np.square(top - ramp, dtype=np.int32).sum()
            detail_error += np.square(bottom - detail, dtype=np.int32).sum()
            uv_error += np.square(u - cb, dtype=np.int32).sum() + np.square(v - cr, dtype=np.int32).sum()
        if proc.stdout.read(1) or proc.wait():
            raise SystemExit("unexpected extra data or decode error")

    def psnr(error):
        return 10 * math.log10(255 ** 2 * args.frames * (n // 2) / error) if error else math.inf

    # Raw Annex B has no container timestamps. The synthetic test submits at 30 fps.
    mbps = args.stream.stat().st_size * 8 * 30 / (args.frames * 1e6)
    print(f"{mbps:.3f} Mb/s at 30 fps, PSNR (dB) ramp={psnr(ramp_error):.2f} "
          f"detail={psnr(detail_error):.2f} chroma={psnr(uv_error):.2f}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("codec", choices=["avc1", "hvc1"])
    parser.add_argument("width", type=int)
    parser.add_argument("height", type=int)
    parser.add_argument("frames", type=int)
    parser.add_argument("stream", type=Path)
    parser.add_argument("--chart", action="store_true", help="check the optional chart_bps pattern (needs NumPy)")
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
    if args.chart:
        if not args.frames or min(w, h) < 16 or (w | h) & 1:
            raise SystemExit("invalid chart dimensions or frame count")
        check_chart(args)
        print(f"{codec} {w}x{h}: {args.frames} frames, key frames {keys}")
        return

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
