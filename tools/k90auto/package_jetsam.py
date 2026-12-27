"""Stage and verify Apple target jetsamproperties plists alongside /annibale/LaunchDaemons.

On HackiOS, stage0.c (RAM boot) and init_mount.inc (flash boot) bind-mount /annibale/LaunchDaemons
over /System/Library/LaunchDaemons. Both launchd (via hw.jetsam_properties_product_type -> hw.mempath)
and RunningBoard (RBJetsamPropertyManager) read /System/Library/LaunchDaemons/com.apple.jetsamproperties.<target>.plist
directly from the filesystem, while expecting it NOT to appear inside /System/Library/xpc/launchd.plist's
LaunchDaemons job dictionary.
"""
import os
import plistlib
import shutil
from pathlib import Path

JETSAM_PREFIX = "com.apple.jetsamproperties."
REQUIRED_SECTIONS = ("System", "Daemon", "Extension")

# On K90, iconservicesagent loads libAnnibaleMetal + Mesa/freedreno whose idle dirty footprint
# exceeds stock V57's 15 MB InactiveHardMemoryLimit, causing memorystatus to kill it while idle
# and forcing a ~0.5 s cold respawn when SpringBoard re-renders dynamic Calendar/Clock icons.
K90_INACTIVE_HARD_MIN_MB = {
    "com.apple.iconservices.iconservicesagent": 256,
}

# On K90 with opt-in apple_jpeg=1, annibale-jpegd maps 12 MP+ (18+ MB) camera/CMPhoto IOSurfaces.
# 23G90 launchd (0x10000df54..0x10000dfd4) resolves Version4.Daemon.Override[label] ahead of
# Override.Global (ActiveSoft/InactiveHard = 6 MB), which in turn precedes the job's own plist.
K90_DAEMON_JETSAM_OVERRIDES = {
    "com.annibale.jpegd": {
        "ActiveSoftMemoryLimit": 256,
        "InactiveHardMemoryLimit": 256,
        "JetsamPriority": 140,
    },
}


def apply_k90_jetsam_overrides(doc):
    """Apply K90-specific daemon memory overrides in Version4.Daemon.Override."""
    overrides = doc.get("Version4", {}).get("Daemon", {}).get("Override")
    if not isinstance(overrides, dict):
        return []
    patched = []
    for label, min_mb in K90_INACTIVE_HARD_MIN_MB.items():
        entry = overrides.get(label)
        if not isinstance(entry, dict):
            continue
        cur = entry.get("InactiveHardMemoryLimit")
        if isinstance(cur, int) and not isinstance(cur, bool) and 0 < cur < min_mb:
            entry["InactiveHardMemoryLimit"] = min_mb
            patched.append(label)
    for label, spec in K90_DAEMON_JETSAM_OVERRIDES.items():
        entry = overrides.get(label)
        if not isinstance(entry, dict):
            overrides[label] = dict(spec)
            patched.append(label)
            continue
        changed = False
        for key, want in spec.items():
            cur = entry.get(key)
            if cur is None or (isinstance(cur, int) and not isinstance(cur, bool) and 0 < cur < want):
                entry[key] = want
                changed = True
        if changed:
            patched.append(label)
    return patched


def is_jetsam_properties_plist(name):
    """Return True for target jetsamproperties configuration plists (not launchd jobs)."""
    return name.startswith(JETSAM_PREFIX) and name.endswith(".plist")


def validate_jetsam_properties(data, source_name):
    """Verify the plist carries a well-formed Version4 jetsam database."""
    doc = plistlib.loads(data)
    if not isinstance(doc, dict):
        raise ValueError(f"{source_name}: jetsamproperties root is not a dict")
    v4 = doc.get("Version4")
    if not isinstance(v4, dict):
        raise ValueError(f"{source_name}: missing Version4 dictionary")
    missing = [sec for sec in REQUIRED_SECTIONS if not isinstance(v4.get(sec), dict)]
    if missing:
        raise ValueError(f"{source_name}: Version4 missing sections {missing}")
    return doc


def stage_jetsam_properties(rootfs, dest_launchdaemons):
    """Copy target com.apple.jetsamproperties.*.plist from rootfs into dest_launchdaemons.

    Enforces mode 0644 so launchd's stat check (st_uid == 0 and (st_mode & 0o022) == 0) succeeds
    once mkapfs.py packs the directory with root ownership. Returns sorted staged filenames.
    """
    src_dir = Path(rootfs) / "System/Library/LaunchDaemons"
    dest_dir = Path(dest_launchdaemons)
    if not src_dir.is_dir():
        return []
    dest_dir.mkdir(parents=True, exist_ok=True)
    staged = []
    for src in sorted(src_dir.glob(JETSAM_PREFIX + "*.plist")):
        if not src.is_file():
            continue
        raw = src.read_bytes()
        doc = validate_jetsam_properties(raw, src.name)
        dst = dest_dir / src.name
        if apply_k90_jetsam_overrides(doc):
            dst.write_bytes(plistlib.dumps(doc, fmt=plistlib.FMT_BINARY))
        else:
            shutil.copyfile(src, dst)
        os.chmod(dst, 0o644)
        staged.append(src.name)
    return staged


def verify_jetsam_properties_staged(after_records, cache, staged):
    """Assert staged jetsamproperties files are packed in /LaunchDaemons and omitted from the job cache."""
    jobs = cache.get("LaunchDaemons", {})
    for name in staged:
        packed_path = "/LaunchDaemons/" + name
        if packed_path not in after_records:
            raise AssertionError(f"{packed_path} missing from packed root.apfs")
        cache_key = "/System/Library/LaunchDaemons/" + name
        if cache_key in jobs:
            raise AssertionError(f"{cache_key} must not be registered as a launchd job in xpc/launchd.plist")
