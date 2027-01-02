"""Build and stage AnnibaleControl.app / .ipa and annibale-settingsd daemon."""
from pathlib import Path
import shutil
import subprocess
import sys

JOB = "com.annibale.settingsd.plist"
IRISIN_JOB = "wiki.qaq.irisind.plist"
DAEMON_TARGET = "annibale-settingsd"
APP_TARGET = "annibale_control"
TWEAKS_TARGET = "libannibale-tweaks.dylib"
IPA_PATH = "/share/AnnibaleControl.ipa"
IMPORTER = "annibale-bootstrap"
IMPORTER_PATH = "/bin/" + IMPORTER
TWEAKS_PATH = "/lib/" + TWEAKS_TARGET
IPA_PATHS = {"/share", IPA_PATH, IMPORTER_PATH, TWEAKS_PATH}

SOURCES = [
    "userland/control_ipa.py",
    "userland/com.annibale.settingsd.plist",
    "userland/" + IRISIN_JOB,
    "userland/src/apps/annibale_settings_core.h",
    "userland/src/apps/annibale_settings_catalog.inc",
    "userland/src/apps/annibale_settings_core.c",
    "userland/src/apps/annibale_diag_export.h",
    "userland/src/apps/annibale_diag_sanitize.inc",
    "userland/src/apps/annibale_diag_export.c",
    "userland/src/apps/annibale_builtin_app.h",
    "userland/src/apps/annibale_builtin_app.c",
    "userland/src/apps/annibale_safemode.h",
    "userland/src/apps/annibale_roothide.inc",
    "userland/src/apps/annibale_directory.inc",
    "userland/src/apps/annibale_safemode.c",
    "userland/src/apps/annibale_jb_daemons.h",
    "userland/src/apps/annibale_jb_daemons_launchd.inc",
    "userland/src/apps/annibale_jb_daemons.c",
    "userland/src/apps/annibale_settingsd_ext.inc",
    "userland/src/apps/annibale_settingsd_packages.inc",
    "userland/src/apps/annibale_settingsd_wait.inc",
    "userland/src/apps/annibale_settingsd.c",
    "userland/src/apps/annibale_exec_inject.h",
    "userland/src/inject/annibale_tweak_filter.h",
    "userland/src/inject/inject_tweaks.c",
    "userland/src/apps/annibale_fod_render.h",
    "userland/src/apps/annibale_usbc_parse.h",
    "userland/src/apps/annibale_ipa_preflight.h",
    "userland/src/apps/control_app_l10n.h",
    "userland/src/apps/control_app_client.h",
    "userland/src/apps/control_app_client.m",
    "userland/src/apps/control_app_fod_vc.m",
    "userland/src/apps/control_app_island_vc.m",
    "userland/src/apps/control_app_diag_vc.m",
    "userland/src/apps/control_app_system_vc.m",
    "userland/src/apps/control_app_jb_vc.m",
    "userland/src/apps/control_app_usb_vc.m",
    "userland/src/apps/control_app_ipa_vc.m",
    "userland/src/apps/control_app_apple_vc.m",
    "userland/src/apps/control_app_download.inc",
    "userland/src/apps/control_app_irisin.inc",
    "userland/src/apps/control_app_overlay.inc",
    "userland/src/apps/control_app_power.inc",
    "userland/src/apps/control_app_main.m",
    "userland/src/apps/control_app.plist",
    "userland/src/apps/control_app.entitlements",
    "userland/src/apps/control_l10n/en.lproj/InfoPlist.strings",
    "userland/src/apps/control_l10n/en.lproj/Localizable.strings",
    "userland/src/apps/control_l10n/zh-Hans.lproj/InfoPlist.strings",
    "userland/src/apps/control_l10n/zh-Hans.lproj/Localizable.strings",
    *["userland/src/bootstrap/" + name for name in (
        "ellekit.gpg", "havoc.gpg", "chariz.gpg", "memo.gpg",
        "build.sh", "packages.json", "irisin.json", "appleauth.json", "appleauth.go", "irisin.go", "irisin_service.go", "roothide.go", "archive.go", "metadata.go", "install.go", "go.mod", "go.sum", "NOTICE.txt",
    )],
]


def build_control_ipa(src_root: Path, obj_dir: Path, out_dir: Path) -> tuple[Path, list[str]]:
    """Build the app and its on-demand importer from the same package manifest."""
    build = src_root / "userland/src/bootstrap/build.sh"
    with (out_dir / f"{IMPORTER}.build.log").open("w") as log:
        subprocess.run(["sh", str(build), str(out_dir / IMPORTER)], check=True,
                       stdout=log, stderr=log, cwd=src_root)
    for target in (APP_TARGET, TWEAKS_TARGET):
        tcmd = [
            sys.executable,
            str(src_root / "userland/compile_targets.py"),
            "--obj-dir", str(obj_dir),
            "--target", target,
        ]
        with (out_dir / f"{target}.build.log").open("w") as log:
            subprocess.run(tcmd, stdout=log, stderr=log, check=True, cwd=src_root)
        if target == APP_TARGET:
            cmd = tcmd
    shutil.copy2(obj_dir / TWEAKS_TARGET, out_dir / TWEAKS_TARGET)
    subprocess.run([sys.executable, str(src_root / "userland/control_ipa.py"), str(obj_dir), str(out_dir)],
                   check=True, cwd=src_root)
    return out_dir / "AnnibaleControl.ipa", cmd


def stage_control_ipa(control_ipa: Path, dest: Path) -> Path:
    """Stage AnnibaleControl.ipa, annibale-bootstrap, and libannibale-tweaks.dylib."""
    share = dest / "share"
    share.mkdir(parents=True, exist_ok=True)
    target = share / "AnnibaleControl.ipa"
    shutil.copy2(control_ipa, target)
    target.chmod(0o644)
    bindir = dest / "bin"
    bindir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(control_ipa.parent / IMPORTER, bindir / IMPORTER)
    (bindir / IMPORTER).chmod(0o755)
    libdir = dest / "lib"
    libdir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(control_ipa.parent / TWEAKS_TARGET, libdir / TWEAKS_TARGET)
    (libdir / TWEAKS_TARGET).chmod(0o755)
    return target
