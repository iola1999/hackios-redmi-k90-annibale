#!/usr/bin/env python3
"""Make a desktop payload (kernel + root image + boot-args) for an unattended run.

usage: tools/k90auto/make-payload.py [--minimal] [--memsize HEX] [--identity NAME] NAME LABEL RAMDISK "EXTRA BOOT-ARGS"

NAME is a registered kernel build; RAMDISK a packed root image (for an unattended run one
whose etc/rc.jobs is rc.jobs.desktop). EXTRA BOOT-ARGS override desktop defaults, including the
kernel's own (hackios-xnu-kernel/xnu/files/pexpert/gen/annibale_boot_defaults.h).
Use --minimal for lower-level diagnostics: it turns the kernel's defaults off (boot_defaults=0) and
keeps the required arguments and EXTRA BOOT-ARGS only. K90_WIFI_MAC_FILE (default
hackios-xnu-kernel/fw-wifi/mac) supplies the device's address when pcie=10. Prints the run directory.
Run from the top of the workspace.

env: K90_EVIDENCE (default docs/progress/evidence/k90auto), CPU_ARGS (default
"cpus=2 bootcpu=7 small_cores_after=0"), GPU_SPEED (adreno8_speed, default 3: up to 342 MHz with load;
kernels before 34209c1 need 1), GPU_STAGE (adreno8, default 23; 0 boots without the GPU),
BOOT_IMAGE (workspace-relative flashboot APFS image, default hackios-xnu-kernel/userland/flashboot.apfs),
MEMSIZE and IDENTITY (required via env or --memsize/--identity, passed to mkpayload.py; the usual
K90 iOS 26 values are a 13 GiB request cap and the v57 identity).
"""
from pathlib import Path
import hashlib
import json
import os
import re
import struct
import subprocess
import sys

from boot_profile import DESKTOP_ARGS, boot_options, check_firmware, factory_wifi, kernel_defaults, needs_factory_wifi

VALID_IDENTITIES = ("v57", "d22")
MEMSIZE_ALIGN = 0x02000000       # 32 MiB (xnuloader BASE_ALIGN)
MEMSIZE_MIN = 0x180000000        # 6 GiB (minimum iOS memory window)
MEMSIZE_MAX = 0x380000000        # 14 GiB (xnuloader MAX_MEM_SIZE_LIMIT)


def parse_cli(argv, env):
    """Parse optional leading --memsize/--identity flags before positional arguments."""
    cli_memsize = None
    cli_identity = None
    minimal = False
    pos = []
    idx = 0
    while idx < len(argv):
        arg = argv[idx]
        if pos:
            pos.append(arg)
            idx += 1
            continue
        if arg in ("-h", "--help"):
            print(__doc__.strip())
            sys.exit(0)
        if arg == "--":
            pos.extend(argv[idx + 1:])
            break
        if arg == "--minimal":
            minimal = True
            idx += 1
            continue
        if arg == "--memsize":
            if idx + 1 >= len(argv):
                sys.exit("--memsize requires a hex value (e.g. 340000000)")
            cli_memsize = argv[idx + 1]
            idx += 2
            continue
        if arg.startswith("--memsize="):
            cli_memsize = arg.split("=", 1)[1]
            idx += 1
            continue
        if arg == "--identity":
            if idx + 1 >= len(argv):
                sys.exit(f"--identity requires a value ({', '.join(VALID_IDENTITIES)})")
            cli_identity = argv[idx + 1]
            idx += 2
            continue
        if arg.startswith("--identity="):
            cli_identity = arg.split("=", 1)[1]
            idx += 1
            continue
        if arg.startswith("-"):
            sys.exit(f"unknown option: {arg}")
        pos.append(arg)
        idx += 1

    if len(pos) < 4:
        sys.exit(__doc__)

    env_memsize = env.get("MEMSIZE", "")
    env_identity = env.get("IDENTITY", "")
    if cli_memsize is not None and env_memsize and cli_memsize != env_memsize:
        sys.exit(f"conflicting memsize: --memsize={cli_memsize!r} vs MEMSIZE={env_memsize!r}")
    if cli_identity is not None and env_identity and cli_identity != env_identity:
        sys.exit(f"conflicting identity: --identity={cli_identity!r} vs IDENTITY={env_identity!r}")

    memsize = cli_memsize if cli_memsize is not None else env_memsize
    identity = cli_identity if cli_identity is not None else env_identity
    return pos[0], pos[1], pos[2], pos[3], memsize, identity, minimal


def validate_runtime_params(memsize, identity):
    """Enforce required and loader-valid MEMSIZE/IDENTITY before reading build inputs."""
    # Refuse the batch-3 mistake before touching anything (2026-11-25-batch4-identity.md): every payload
    # this script makes is an iOS 26 one (the cmdline below is fixed to iOS 26's launchd and root volume,
    # and register-kernel.py only names 12377 kernels), and without the two entries the loader falls back
    # to its built-in iPhone X (d22) identity and a 6 GiB window (loader_01_base_log_dt.inc). cycle.py
    # always sets both; an experiment that wants other values still has to set them explicitly.
    missing = [var for var, value in (("MEMSIZE", memsize), ("IDENTITY", identity)) if not value]
    if missing:
        effect = {"MEMSIZE": "the loader caps the window at 6 GiB when the payload omits memsize",
                  "IDENTITY": "without the identity entry the loader boots its built-in iPhone X (d22) identity, "
                              "so every UIKit process raises \"Misconfigured Device\" at startup"}
        sys.exit(f"missing {' and '.join(missing)}: {'; '.join(effect[var] for var in missing)} "
                 "(batch 3's manual packs had neither, see docs/progress/2026-11-25-batch4-identity.md). "
                 "Pack the way cycle.py does:\n"
                 "\n"
                 "    MEMSIZE=340000000 IDENTITY=v57 python3 tools/k90auto/make-payload.py NAME LABEL RAMDISK \"EXTRA BOOT-ARGS\"\n")

    if identity not in VALID_IDENTITIES:
        sys.exit(f"invalid IDENTITY {identity!r}: must be one of {', '.join(VALID_IDENTITIES)} "
                 "(iOS 26 uses v57)")

    if not re.fullmatch(r"[0-9a-fA-F]+", memsize):
        sys.exit(f"invalid MEMSIZE {memsize!r}: expected bare hex bytes without 0x prefix "
                 "(e.g. 340000000 for 13 GiB)")
    mem_bytes = int(memsize, 16)
    if mem_bytes < MEMSIZE_MIN or mem_bytes > MEMSIZE_MAX:
        sys.exit(f"invalid MEMSIZE {memsize!r} ({mem_bytes:#x}): must be within "
                 f"{MEMSIZE_MIN:#x}..{MEMSIZE_MAX:#x} (6 GiB..14 GiB)")
    if mem_bytes & (MEMSIZE_ALIGN - 1):
        sys.exit(f"invalid MEMSIZE {memsize!r} ({mem_bytes:#x}): must be aligned to "
                 f"{MEMSIZE_ALIGN:#x} (32 MiB)")
    return memsize.lower(), identity


name, label, ramdisk_arg, extra, memsize, identity, minimal = parse_cli(sys.argv[1:], os.environ)
assert re.fullmatch(r"[a-z0-9-]+", label) and re.fullmatch(r"[A-Za-z0-9_=.,: -]*", extra)
memsize, identity = validate_runtime_params(memsize, identity)
overrides = boot_options(extra)
# The rest of the desktop is the kernel's default; --minimal turns those off and
# names the GPU settings and input devices a minimal run still needs.
if minimal:
    profile = ("boot_defaults=0 adreno8_pause=0 adreno8_fine=0 adreno8_watch=0 adreno8_keep=1 adreno8_return=0 "
               "adreno8_secure_preflight=4 touchscreen=2 buttons=1 battery=1")
else:
    profile = f"battery=1 {DESKTOP_ARGS}"
# Default: the physical modem behind the native bridge with IPA 5.5 WAN data, WDS PDN control,
# 23G90 SIM activation, and data-centric usage preference (modem_nas_usage=2 keeps MPSS on 5G SA
# and prevents the ~3-4 min voice-centric rtsar_framework.c:3546 Smart Transmit crash). An explicit
# modem=0 keeps the bridge without the modem; any other explicit modem= mode gets none of these.
if not minimal and overrides.get("modem", "0") == "0":
    profile += " modem=3 bb=1 ipa_data=1 modem_no_wds=0 bb_sim_activation=1 modem_nas_usage=2"
defaults = " ".join(arg for arg in profile.split() if arg.split("=", 1)[0] not in overrides)
evidence = Path(os.environ.get("K90_EVIDENCE", "docs/progress/evidence/k90auto"))
record = json.loads((evidence / ("kernel-" + name) / "kernel.json").read_text())
base = evidence / f"kernel-{name}-{label}"
# The round directory is what keeps two packs with the same label from sharing a record, so the
# collision is checked here. Creating it here instead left an empty directory behind whenever an
# assertion below fired (hit on 2026-10-28); it is created when the record is ready to write.
assert not base.exists(), f"{base} already exists: this label has a round record"
root = Path("hackios-xnu-kernel")
kernel = Path(record["kernel"]["path"])
ramdisk = (root / ramdisk_arg if (root / ramdisk_arg).is_file()
           else Path("hackios-xnu-userland") / ramdisk_arg if (Path("hackios-xnu-userland") / ramdisk_arg).is_file()
           else Path(ramdisk_arg))
payload = root / f"out/handoff-{name}-{label}.bin"

def digest(path):
    """Hash build inputs without keeping the whole file in memory."""
    result = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            result.update(chunk)
    return result.hexdigest()


assert digest(kernel) == record["kernel"]["sha256"]


def kernel_top(path):
    """The end of the kernel's highest segment, as an offset from boot_args.virtBase."""
    data = Path(path).read_bytes()
    magic, _, _, _, ncmds, _, _, _ = struct.unpack_from("<IiiIIIII", data)
    assert magic == 0xfeedfacf, f"{path} is not a 64-bit Mach-O"
    at, top = 32, 0
    for _ in range(ncmds):
        cmd, size = struct.unpack_from("<II", data, at)
        if cmd == 0x19:                                  # LC_SEGMENT_64
            vmaddr, vmsize = struct.unpack_from("<QQ", data, at + 24)
            if vmsize and vmaddr >= 0xFFFFFFF004000000:
                top = max(top, vmaddr + vmsize - 0xFFFFFFF004000000)
        at += size
    return top


def resident_rd_offset(kernel_root):
    """Read RESIDENT_RD_OFFSET from xnuloader/loader_01_base_log_dt.inc (single source of truth)."""
    header = (kernel_root / "xnuloader/loader_01_base_log_dt.inc").read_text()
    match = re.search(r"^#define\s+RESIDENT_RD_OFFSET\s+(0x[0-9a-fA-F]+)(?:ULL|UL|U)?\b", header, re.M)
    assert match, "RESIDENT_RD_OFFSET not found in xnuloader/loader_01_base_log_dt.inc"
    return int(match.group(1), 16)


# The loader places the helper root immediately after the kernel. Both must end below the resident
# boot image (xnuloader: RESIDENT_RD_OFFSET).
page = 0x4000
room = resident_rd_offset(root) - (kernel_top(kernel) + page - 1) // page * page
assert (ramdisk.stat().st_size + page - 1) // page * page <= room, (
    f"{ramdisk} is {ramdisk.stat().st_size} bytes and only {room} fit between the kernel and the resident image")
default_boot = Path("hackios-xnu-kernel/userland/flashboot.apfs")
if not default_boot.is_file() and Path("hackios-xnu-userland/userland/flashboot.apfs").is_file():
    default_boot = Path("hackios-xnu-userland/userland/flashboot.apfs")
boot_image = Path(os.environ.get("BOOT_IMAGE", str(default_boot)))
assert boot_image.is_file(), f"{boot_image} is missing; build with FLASHBOOT=1 CRYPTEXES=flash"
boot_bytes = boot_image.stat().st_size
MAX_BOOT_IMAGE_BYTES = 64 * 1024 * 1024
assert 0 < boot_bytes <= MAX_BOOT_IMAGE_BYTES, (
    f"{boot_image} is {boot_bytes} bytes; the resident boot image limit is {MAX_BOOT_IMAGE_BYTES}")
cpu_args = os.environ.get("CPU_ARGS", "cpus=2 bootcpu=7 small_cores_after=0")
gpu_speed = int(os.environ.get("GPU_SPEED", "3"))
# GPU_STAGE=0 boots without the GPU: the kernel can then return to the loader (with the GPU it waits
# for a cold reset, see adreno8_quiesce), which is what a file left in kern.annibale.outbox needs.
gpu_stage = int(os.environ.get("GPU_STAGE", "23"))
# rootdev=md0 keeps the initial root on the boot volume; rd=md0 would do the same for the kernel, but launchd
# reads it as a restore environment and skips its boot tasks. root_apfs=ufs_darwin makes init mount
# the iOS APFS volume from UFS and switch to it. launchd_unsecure_cache=1 lets iOS 26's launchd take its jobs
# and its 733 AppExtensions records from /System/Library/xpc/launchd.plist, and launchd_cache_loader
# hands that cache over only with this boot-arg (it otherwise has to verify Apple's signature). Without
# them launchd prints "Skipping boot-task" instead of "Using unsecure cache" and no extension record
# ever reaches it. Every run before this harness carried them; the desktop of 2026-10-27 12:40 on the
# same root image (15 icons, two named widgets, four Dock icons) is one of those runs.
cmdline = (f"debug=0x10e rootdev=md0 root_apfs=ufs_darwin ufs=2 ufs_native=1 launchd_unsecure_cache=1 {cpu_args} "
           f"adreno8={gpu_stage} adreno8_speed={gpu_speed} {extra} {defaults}").strip()
# A kernel built before the default table (or with another one) takes nothing for what the command
# line leaves out: its payload carries this tree's defaults itself.
table = kernel_defaults()
if not minimal and " ".join(f"{key}={value}" for key, value in table.items()).encode() not in kernel.read_bytes():
    named = boot_options(cmdline)
    # SPU kernels have carried these three defaults since the provider landed.
    # Expanding them on older kernels overflows the loader's command line.
    spu_defaults = {"sensors_accel_diag", "sensors_gyro_diag", "sensors_mag_diag"}
    cmdline += "".join(f" {key}={value}" for key, value in table.items()
                       if key not in named and key not in spu_defaults)
    print(f"{kernel} has no ANNIBALE_BOOT_DEFAULTS of this tree: the command line carries them", file=sys.stderr)
# Fail here rather than discover it 400 seconds into a run: a payload that boots into a desktop with
# two icons looks exactly like a registration problem, and it took two days to see that the cache
# never arrived. REQUIRED is recorded in the manifest so a later diff shows whether a run had them.
REQUIRED = ("rootdev=md0", "root_apfs=ufs_darwin", "launchd_unsecure_cache=1",
            f"adreno8_speed={gpu_speed}")
absent = [arg for arg in REQUIRED if arg not in cmdline.split()]
assert not absent, f"boot-args lost {absent}: iOS 26's launchd will run with no cache and no AppExtensions"
for key in ("rootdev", "root_apfs", "ufs", "ufs_native"):
    assert sum(arg.split("=", 1)[0] == key for arg in cmdline.split()) == 1, f"duplicate {key} boot-arg"
assert not any(arg.split("=", 1)[0] == "rd" for arg in cmdline.split()), "rd= makes launchd boot as a restore environment"
options = boot_options(cmdline)
if "wifi_mac" in options:
    sys.exit("import the local Wi-Fi address via K90_WIFI_MAC_FILE instead of including it in boot arguments")
mac_path = None
if needs_factory_wifi(options):
    mac_path, factory_mac = factory_wifi(root)
    private_dir = evidence / ".device-payloads"
    private_dir.mkdir(mode=0o700, exist_ok=True, parents=True)
    payload = private_dir / payload.name
argv = ["python3", "xnuloader/mkpayload.py", "-o", os.path.relpath(payload, root),
        "kernel=" + os.path.relpath(kernel, root), "ramdisk=" + os.path.relpath(ramdisk, root),
        "--cmdline", cmdline, "--exact-cmd", cmdline, "--require", "kernel=" + digest(kernel),
        "--require", "ramdisk=" + digest(ramdisk), "--forbid-cmd", "loader_return_after",
        "--forbid-cmd", "modem_enroll",
        "--forbid-entry", "rdimage", "--forbid-entry", "rdfile", "--forbid-entry", "rdres",
        "--forbid-entry", "usb_handoff",
        "--memsize", memsize, "--identity", identity]
if mac_path:
    private_cmdline = cmdline + " wifi_mac=" + factory_mac
    record["factory_wifi_cmdline_sha256"] = hashlib.sha256(private_cmdline.encode()).hexdigest()
    cmdline += " wifi_mac=@factory"
    argv[argv.index("--exact-cmd") + 1] = cmdline
    argv.extend(["--wifi-mac-file", str(mac_path)])
# The pack manifest beside the packed root says what that pack put in: whether the probe was added,
# which skeleton lines had to be appended because the base root was older
# than userland/var.skel.extra, and which driver the round will run. Without copying it here the round
# record answers "which files were uploaded" but not "what was in them", and the only copy lives in
# out/, which the next pack overwrites.
pack_manifest = ramdisk.parent / "manifest.json"
assert pack_manifest.is_file(), f"{pack_manifest} is missing: without it a round cannot say what it ran"
pack_record = json.loads(pack_manifest.read_text())
# The whole record, not a chosen list. A list was here until 2026-10-28 and it silently dropped every
# field added to the pack after the list was written: the freeze round ran the current package.py,
# which writes jobs_source, probe_sources, air_sources and jobs_effective_count, and the round record
# carried none of them. Copying the record keeps a future field from needing a second edit here.
pack = dict(pack_record)
assert pack["root_sha256"] == digest(ramdisk), (
    f"the pack beside {ramdisk} records root {str(pack['root_sha256'])[:16]} but the file hashes to "
    f"{digest(ramdisk)[:16]}: this root is not the one that pack made")
for field, script in (("package_script_sha256", "package.py"), ("package_control_sha256", "package_control.py")):
    if field in pack and pack[field] != digest(Path(__file__).with_name(script)):
        print(f"warning: {ramdisk} was built with a different {script}. "
              "Run tools/k90auto/package.py again unless replaying a historical build.", file=sys.stderr)
# Patches that did not apply, written by mk-mesa.sh beside the build. Copied verbatim: the parsing
# that decides what is a patch belongs to the script that applies them, and a round that lists its
# rejected patches can be read the same way a month later.
patch_rejects = ""
patch_rejects_file = Path(__file__).resolve().parent.parent.parent / "out/patch-rejects.txt"
if patch_rejects_file.is_file():
    patch_rejects = patch_rejects_file.read_text()

if pack["gpu_speed"] is not None:
    assert int(pack["gpu_speed"]) == gpu_speed, (
        f"the pack ran adreno8_speed={pack['gpu_speed']} but this payload boots adreno8_speed={gpu_speed}")
check_firmware(pack, options)
subprocess.run(argv, cwd=root, check=True)
record.update({"ramdisk": {"path": str(ramdisk), "bytes": ramdisk.stat().st_size, "sha256": digest(ramdisk)},
               "cmdline": cmdline, "boot_cmdline": cmdline, "gpu_speed": gpu_speed,
               "memsize": memsize, "identity": identity,
               "cpu_args": cpu_args, "extra_boot_args": extra, "argv": argv,
               "required_cmdline": list(REQUIRED),
               "root_apfs": "ufs_darwin",
               "resident_boot": {"path": str(boot_image), "bytes": boot_bytes,
                                 "sha256": digest(boot_image)},
               "payload": {"path": str(payload), "bytes": payload.stat().st_size, "sha256": digest(payload)},
               "pack": pack, "patch_rejects": patch_rejects})
base.mkdir()
(base / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
print(base)
# The GPU speed is the one setting whose default (3) differs from what almost every earlier round
# used (1), so a round that forgets GPU_SPEED silently runs a different clock than the one it is being
# compared with. Printing it with the directory makes the real value part of what the operator pastes
# back, and the manifest keeps it next to the full cmdline.
print(f"gpu_speed={gpu_speed}")
