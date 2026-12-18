#!/usr/bin/env python3
"""Pull the ANNIBALE_THUMB_RAW file dumps off the device and decode them to PNGs.

usage: tools/k90auto/rawfetch.py ROUND_DIR

The driver's raw dump writes one manifest text file per texture inside the game's temporary
directory plus one .bin per mip level, and names the manifest in the log (`rwa raw 0xPTR: ...
-> PATH`). This reads the round's merged log for those lines, pulls every manifest and level
with fetch.py, then decodes: compressed formats through the astc-decode Metal tool, common
uncompressed formats with NumPy. Writes fulldump-PTR-LK.png and a copy of every bin/manifest
into ROUND_DIR/raw/.
"""
import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW_LINE = re.compile(r"rwa raw (0x[0-9a-f]+): \S+ \S+ \d+x\d+ levels \d+ -> (\S+)")


def merged(run_dir):
    spec = importlib.util.spec_from_file_location("render_health", HERE / "render-health.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    text, _ = module.merge(Path(run_dir) / "run")
    return text


def fetch(round_dir, device_path, out):
    # while no run-auto.py owns the USB channel "-" reads at outbox speed; a round still being
    # collected falls back to the slow cat channel inside fetch.py
    rc = subprocess.run([sys.executable, str(HERE / "fetch.py"), "-", device_path, str(out)],
                        capture_output=True, text=True, timeout=180)
    return rc.returncode == 0 and Path(out).exists()


def decode_uncompressed(manifest, level, bin_path, out_path):
    import numpy as np
    from PIL import Image
    data = np.fromfile(bin_path, np.uint8)
    w, h, stride, rows = level["width"], level["height"], level["stride"], level["rows"]
    pipe = manifest["pipe"]
    arr = None
    if pipe in ("PIPE_FORMAT_R8G8B8A8_UNORM", "PIPE_FORMAT_R8G8B8A8_SRGB") and stride >= w * 4:
        arr = data[: stride * rows].reshape(rows, stride)[:, : w * 4].reshape(rows, w, 4)
    elif pipe in ("PIPE_FORMAT_B8G8R8A8_UNORM", "PIPE_FORMAT_B8G8R8A8_SRGB") and stride >= w * 4:
        arr = data[: stride * rows].reshape(rows, stride)[:, : w * 4].reshape(rows, w, 4)[:, :, [2, 1, 0, 3]]
    elif pipe in ("PIPE_FORMAT_A8_UNORM", "PIPE_FORMAT_R8_UNORM") and stride >= w:
        one = data[: stride * rows].reshape(rows, stride)[:, :w].reshape(rows, w, 1)
        arr = np.repeat(one, 3, axis=2)
        arr = np.concatenate([arr, np.full((rows, w, 1), 255, np.uint8)], axis=2)
    if arr is None:
        # float formats decode into a tone-mapped 8-bit image: x/(1+x) so HDR values read.
        f = None
        if pipe == "PIPE_FORMAT_R32G32B32A32_FLOAT" and stride >= w * 16:
            f = data[: stride * rows].reshape(rows, stride)[:, : w * 16].copy().view(np.float32).reshape(rows, w, 4)
        elif pipe == "PIPE_FORMAT_R16G16B16A16_FLOAT" and stride >= w * 8:
            f = data[: stride * rows].reshape(rows, stride)[:, : w * 8].copy().view(np.uint16).reshape(rows, w, 4)
            f = f.astype(np.uint16).view(np.float16).astype(np.float32)
        elif pipe == "PIPE_FORMAT_R32_FLOAT" and stride >= w * 4:
            f = data[: stride * rows].reshape(rows, stride)[:, : w * 4].copy().view(np.float32).reshape(rows, w, 1)
            f = np.repeat(f, 3, axis=2)
        elif pipe == "PIPE_FORMAT_R11G11B10_FLOAT" and stride >= w * 4:
            packed = data[: stride * rows].reshape(rows, stride)[:, : w * 4].copy().view(np.uint32).reshape(rows, w)

            def fp(bits, expbits):
                signifbits = bits - expbits - 1  # no sign bit in these packed floats
                mant = packed & ((1 << signifbits) - 1)
                exp = (packed >> signifbits) & ((1 << expbits) - 1)
                val = np.zeros_like(packed, np.float32)
                norm = exp > 0
                val[norm] = (1 + mant[norm] / (1 << signifbits)) * 2.0 ** (exp[norm] - (1 << (expbits - 1)) + 1)
                sub = ~norm
                val[sub] = (mant[sub] / (1 << signifbits)) * 2.0 ** (1 - (1 << (expbits - 1)) + 1)
                return val

            r = fp_r = (packed & 0x7FF).astype(np.float32)
            # r11: 5 bits exponent bias 15, 6 bits mantissa; g11 same; b10: 5/5
            def unpack11(v):
                mant = (v & 63) / 64.0
                exp = (v >> 6) & 31
                return np.where(exp == 0, mant * 2.0 ** -14, (1 + mant) * 2.0 ** (exp.astype(np.float32) - 15))
            def unpack10(v):
                mant = (v & 31) / 32.0
                exp = (v >> 5) & 31
                return np.where(exp == 0, mant * 2.0 ** -14, (1 + mant) * 2.0 ** (exp.astype(np.float32) - 15))
            r = unpack11(packed & 0x7FF)
            g = unpack11((packed >> 11) & 0x7FF)
            b = unpack10((packed >> 22) & 0x3FF)
            f = np.stack([r, g, b], axis=2)
        if f is not None:
            nanmask = ~np.isfinite(f)
            f = np.where(nanmask, 8.0, f)  # NaN/inf shows as saturated magenta below
            mapped = (f / (1.0 + np.abs(f)) * 255).clip(0, 255).astype(np.uint8)
            if mapped.shape[2] == 3:
                magenta = np.zeros_like(mapped) + np.array([255, 0, 255], np.uint8)
                for c in range(3):
                    mapped[:, :, c] = np.where(nanmask[:, :, c] if nanmask.ndim == 3 else nanmask, magenta[:, :, c], mapped[:, :, c])
            arr = mapped[:h]
            Image.fromarray(arr[:, :, :3]).save(out_path)
            return True
        return False
    arr = arr[:h]
    Image.fromarray(arr[:, :, :3]).save(out_path)
    return True


def main():
    if len(sys.argv) < 2:
        print(__doc__.strip())
        return 2
    round_dir = Path(sys.argv[1])
    outdir = round_dir / "raw"
    outdir.mkdir(exist_ok=True)
    seen = {}
    for line in merged(round_dir).splitlines():
        m = RAW_LINE.search(line)
        if m:
            seen[m.group(1)] = m.group(2)
    if not seen:
        print("no raw file dumps in this round's log")
        return 1
    print(f"{len(seen)} textures dumped on device")
    decoded = []
    for ptr, manifest_path in sorted(seen.items()):
        local_manifest = outdir / f"fulldump-{ptr[2:]}.txt"
        if not fetch(round_dir, manifest_path, local_manifest):
            print(f"{ptr}: manifest fetch failed: {manifest_path}")
            continue
        fields = {}
        levels = []
        for line in local_manifest.read_text().splitlines():
            parts = line.split()
            if parts and parts[0] == "level" and "file" in parts:
                entry = dict(width=int(parts[3]), height=int(parts[5]), stride=int(parts[7]),
                             rows=int(parts[9]), bytes=int(parts[11]), file=parts[13], level=int(parts[1]))
                levels.append(entry)
            elif len(parts) == 2:
                fields[parts[0]] = parts[1]
        manifest = dict(fields)
        manifest["levels_desc"] = levels
        (outdir / f"fulldump-{ptr[2:]}.json").write_text(json.dumps(manifest, indent=2))
        for level in levels:
            local_bin = outdir / f"fulldump-{ptr[2:]}-L{level['level']}.bin"
            if not local_bin.exists() and not fetch(round_dir, level["file"], local_bin):
                print(f"{ptr} L{level['level']}: bin fetch failed")
                continue
        print(f"{ptr}: {fields.get('mtl')} {fields.get('width')}x{fields.get('height')}, "
              f"{len(levels)} levels pulled")
        decoded.append(ptr)
    print(f"{len(decoded)} textures pulled into {outdir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
