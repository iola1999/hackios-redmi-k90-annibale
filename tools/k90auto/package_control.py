"""Build and stage AnnibaleControl.app / .ipa and annibale-settingsd daemon."""
import math
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import zipfile
import zlib

JOB = "com.annibale.settingsd.plist"
DAEMON_TARGET = "annibale-settingsd"
APP_TARGET = "annibale_control"
IPA_PATH = "/share/AnnibaleControl.ipa"
IPA_PATHS = {"/share", IPA_PATH}

SOURCES = [
    "userland/com.annibale.settingsd.plist",
    "userland/src/apps/annibale_settings_core.h",
    "userland/src/apps/annibale_settings_catalog.inc",
    "userland/src/apps/annibale_settings_core.c",
    "userland/src/apps/annibale_diag_export.h",
    "userland/src/apps/annibale_diag_sanitize.inc",
    "userland/src/apps/annibale_diag_export.c",
    "userland/src/apps/annibale_builtin_app.h",
    "userland/src/apps/annibale_builtin_app.c",
    "userland/src/apps/annibale_safemode.h",
    "userland/src/apps/annibale_safemode.c",
    "userland/src/apps/annibale_settingsd_ext.inc",
    "userland/src/apps/annibale_settingsd.c",
    "userland/src/apps/annibale_fod_render.h",
    "userland/src/apps/control_app_client.h",
    "userland/src/apps/control_app_client.m",
    "userland/src/apps/control_app_fod_vc.m",
    "userland/src/apps/control_app_island_vc.m",
    "userland/src/apps/control_app_diag_vc.m",
    "userland/src/apps/control_app_system_vc.m",
    "userland/src/apps/control_app_jb_vc.m",
    "userland/src/apps/control_app_main.m",
    "userland/src/apps/control_app.plist",
    "userland/src/apps/control_app.entitlements",
]


def _png_chunk(kind: bytes, body: bytes) -> bytes:
    return (
        struct.pack(">I", len(body))
        + kind
        + body
        + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)
    )


def render_app_icon_png(size: int) -> bytes:
    """Generate a crisp native iOS-style app icon (deep slate gradient + three cyan/white sliders)."""
    rows = bytearray()
    s = float(size)
    row_ys = (0.31 * s, 0.50 * s, 0.69 * s)
    knob_xs = (0.36 * s, 0.66 * s, 0.44 * s)
    track_x0 = 0.21 * s
    track_x1 = 0.79 * s
    track_half = max(1.5, 0.032 * s)
    knob_r = max(4.0, 0.088 * s)

    for y in range(size):
        rows.append(0)
        fy = y + 0.5
        t = fy / s
        bg_r = 16.0 + 12.0 * (1.0 - t)
        bg_g = 26.0 + 22.0 * (1.0 - t)
        bg_b = 46.0 + 38.0 * (1.0 - t)
        for x in range(size):
            fx = x + 0.5
            r, g, b = bg_r, bg_g, bg_b

            # Soft upper cyan atmospheric glow
            gd = math.hypot((fx - 0.5 * s) / (0.65 * s), (fy - 0.18 * s) / (0.55 * s))
            if gd < 1.0:
                glow = (1.0 - gd) * (1.0 - gd) * 0.28
                r += (56.0 - r) * glow
                g += (189.0 - g) * glow
                b += (248.0 - b) * glow

            # Three control sliders (rounded track + active cyan fill + white thumb)
            for ty, kx in zip(row_ys, knob_xs):
                cx = max(track_x0, min(track_x1, fx))
                td = math.hypot(fx - cx, fy - ty)
                if td <= track_half + 0.8:
                    alpha = max(0.0, min(1.0, track_half + 0.5 - td))
                    if fx <= kx:
                        tr, tg, tb = 56.0, 214.0, 245.0
                    else:
                        tr, tg, tb = 88.0, 108.0, 138.0
                    r = r + (tr - r) * alpha
                    g = g + (tg - g) * alpha
                    b = b + (tb - b) * alpha

                kd = math.hypot(fx - kx, fy - ty)
                if kd <= knob_r + 1.0:
                    alpha = max(0.0, min(1.0, knob_r + 0.5 - kd))
                    shade = 0.94 + 0.06 * max(0.0, 1.0 - kd / knob_r)
                    kr, kg, kb = 250.0 * shade, 253.0 * shade, 255.0
                    r = r + (kr - r) * alpha
                    g = g + (kg - g) * alpha
                    b = b + (kb - b) * alpha

            rows.append(max(0, min(255, int(round(r)))))
            rows.append(max(0, min(255, int(round(g)))))
            rows.append(max(0, min(255, int(round(b)))))

    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + _png_chunk(b"sRGB", b"\x00")
        + _png_chunk(b"IDAT", zlib.compress(bytes(rows), 9))
        + _png_chunk(b"IEND", b"")
    )


def write_app_icons(app_dir: Path) -> None:
    for size, scale in ((120, 2), (180, 3)):
        (app_dir / f"AppIcon60x60@{scale}x.png").write_bytes(render_app_icon_png(size))


def assemble_app_and_ipa(
    binary: Path,
    info_plist: Path,
    entitlements: Path,
    out_dir: Path,
    codesign: bool = True,
) -> tuple[Path, Path]:
    """Assemble signed AnnibaleControl.app bundle and TrollStore-installable AnnibaleControl.ipa."""
    app_dir = out_dir / "AnnibaleControl.app"
    ipa_path = out_dir / "AnnibaleControl.ipa"
    if app_dir.exists():
        shutil.rmtree(app_dir)
    app_dir.mkdir(parents=True, exist_ok=True)

    exe_dst = app_dir / "AnnibaleControl"
    shutil.copy2(binary, exe_dst)
    exe_dst.chmod(0o755)
    shutil.copy2(info_plist, app_dir / "Info.plist")
    (app_dir / "PkgInfo").write_bytes(b"APPL????")
    write_app_icons(app_dir)

    if codesign and sys.platform == "darwin":
        subprocess.run(
            ["/usr/bin/codesign", "--force", "--sign", "-", "--entitlements", str(entitlements), str(app_dir)],
            check=True,
        )

    if ipa_path.exists():
        ipa_path.unlink()
    with zipfile.ZipFile(ipa_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(app_dir.rglob("*")):
            if item.is_file():
                arc = Path("Payload") / app_dir.name / item.relative_to(app_dir)
                zf.write(item, str(arc))
    return app_dir, ipa_path


def build_control_ipa(src_root: Path, obj_dir: Path, out_dir: Path) -> tuple[Path, list[str]]:
    """Compile annibale_control via compile_targets.py and assemble AnnibaleControl.ipa."""
    cmd = [
        sys.executable,
        str(src_root / "userland/compile_targets.py"),
        "--obj-dir", str(obj_dir),
        "--target", APP_TARGET,
    ]
    with (out_dir / f"{APP_TARGET}.build.log").open("w") as log:
        subprocess.run(cmd, stdout=log, stderr=log, check=True, cwd=src_root)
    binary = obj_dir / APP_TARGET
    binary.chmod(0o755)
    _, ipa_path = assemble_app_and_ipa(
        binary,
        src_root / "userland/src/apps/control_app.plist",
        src_root / "userland/src/apps/control_app.entitlements",
        out_dir,
    )
    return ipa_path, cmd


def stage_control_ipa(control_ipa: Path, dest: Path) -> Path:
    """Stage AnnibaleControl.ipa into root/share/AnnibaleControl.ipa for boot auto-install."""
    share = dest / "share"
    share.mkdir(parents=True, exist_ok=True)
    target = share / "AnnibaleControl.ipa"
    shutil.copy2(control_ipa, target)
    target.chmod(0o644)
    return target
