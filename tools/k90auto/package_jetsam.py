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

# On K90, processes loading libAnnibaleMetal + Mesa/freedreno carry extra dirty footprint,
# and several 23G90 daemons/extensions either lack a V57 Override entry (falling into
# Override.Global = 6 MB) or carry caps too tight for neural third-party keyboards / snapshots:
# - iconservicesagent: raise InactiveHardMemoryLimit (stock 15 MB -> 256 MB) while preserving
#   existing ActiveSoftMemoryLimit (1124 MB) and JetsamPriority (140).
# - com.annibale.jpegd: 256 MB ActiveSoft/InactiveHard for 12 MP+ IOSurface mapping.
# - com.apple.gamepolicyd: absent from V57 Daemon.Override (would hit 6 MB Global cap).
# - com.apple.CallHistorySyncHelper: raise from stock 16/12 MB to 48/32 MB for CallKit sync.
# - com.apple.keyboard-service: raise from stock 177/177 MB (ThreadLimit 32) to 512/384 MB
#   (ThreadLimit 64) for neural third-party IMEs + Metal/Mesa dirty pages.
# - com.apple.NTKFaceSnapshotService: raise from stock 150/150 MB to 256/192 MB.
K90_INACTIVE_HARD_MIN_MB = {
    "com.apple.iconservices.iconservicesagent": 256,
}

K90_DAEMON_JETSAM_OVERRIDES = {
    "com.annibale.jpegd": {
        "ActiveSoftMemoryLimit": 256,
        "InactiveHardMemoryLimit": 256,
        "JetsamPriority": 140,
    },
    "com.apple.gamepolicyd": {
        "ActiveSoftMemoryLimit": 48,
        "InactiveHardMemoryLimit": 32,
    },
    "com.apple.CallHistorySyncHelper": {
        "ActiveSoftMemoryLimit": 48,
        "InactiveHardMemoryLimit": 32,
    },
}

K90_SECTION_JETSAM_OVERRIDES = {
    "Daemon": K90_DAEMON_JETSAM_OVERRIDES,
    "Extension": {
        "com.apple.keyboard-service": {
            "ActiveHardMemoryLimit": 512,
            "InactiveHardMemoryLimit": 384,
            "ThreadLimit": 64,
        },
    },
    "XPCService": {
        "com.apple.NTKFaceSnapshotService": {
            "ActiveSoftMemoryLimit": 256,
            "InactiveHardMemoryLimit": 192,
        },
    },
}


def _raise_override_map(overrides, specs):
    patched = []
    for label, spec in specs.items():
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


def apply_k90_jetsam_overrides(doc):
    """Apply K90-specific memory/thread overrides across Version4 sections."""
    v4 = doc.get("Version4")
    if not isinstance(v4, dict):
        return []
    patched = []
    daemon_ov = v4.get("Daemon", {}).get("Override") if isinstance(v4.get("Daemon"), dict) else None
    if isinstance(daemon_ov, dict):
        for label, min_mb in K90_INACTIVE_HARD_MIN_MB.items():
            entry = daemon_ov.get(label)
            if not isinstance(entry, dict):
                continue
            cur = entry.get("InactiveHardMemoryLimit")
            if isinstance(cur, int) and not isinstance(cur, bool) and 0 < cur < min_mb:
                entry["InactiveHardMemoryLimit"] = min_mb
                patched.append(label)
    for section, specs in K90_SECTION_JETSAM_OVERRIDES.items():
        sec_dict = v4.get(section)
        if not isinstance(sec_dict, dict):
            continue
        overrides = sec_dict.get("Override")
        if not isinstance(overrides, dict):
            continue
        for label in _raise_override_map(overrides, specs):
            if label not in patched:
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
