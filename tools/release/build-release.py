#!/usr/bin/env python3
"""Make a GitHub release of the K90 port out of a built workspace (maintainer side, macOS).

usage: build-release.py VERSION --kernel FILE --loader-image FILE [-o DIR] [--expect-boot FILE]
                        [--allow-dirty]

The workspace has to be built first, as docs/development.md describes: the 12377 kernel, the
userland and the AIR library, `tools/k90auto/package.py` (its root tree and root.apfs), the boot
volume flashboot.apfs, xnuloader/loader-phone.efi, tools/android/build.sh, apfs-tool for the
data-partition migration (tools/release/build-all.sh apfstool), and ios26/fetch.sh's extraction of
the IPSW. --loader-image is any loader image whose UEFI, device tree and ramdisk the
release keeps (out/handoff-loader-vN.img, or a boot image made from one); --expect-boot is a boot
image made from the same inputs, for a byte-for-byte comparison.

The root tree is split into what this project wrote (the release's root/) and recipes for the rest
(local-files.plist, see localfiles.py): files identical to an iOS file, iOS programs with changed
instructions, launchd jobs and the launchd cache made from iOS's, the /private/var template, and the phone's firmware. Before anything is
written, the split is checked by making every recipe again from the local extraction and packing
the root image, which has to come out as the root.apfs package.py made.

Output: DIR/hackios-k90-VERSION/ (the bundle, with assemble.py and the scripts it runs at the same
paths as in the workspace) and DIR/hackios-k90-VERSION.tar.gz with its .sha256.
"""
import argparse
import datetime
import json
import os
import plistlib
import re
import shutil
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
K = REPO / "hackios-xnu-kernel"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO / "tools/k90auto"))
import localfiles  # noqa: E402
import package_control  # noqa: E402
import package_video  # noqa: E402
from localfiles import file_sha256 as digest  # noqa: E402

PACKED = K / "out/ios26-resume/bbmetal-device"
IOS = REPO / "hackios-xnu-userland/ios26"
IOS_VOLUMES = {"os": IOS / "rootfs", "systemos": IOS / "cryptex", "appos": IOS / "cryptex-app"}
IPSW = K / "out/ipsw/v57/26"
# where assemble.py downloads the three disk images from: iPhone 17's IPSW of the extracted build
IPSW_SOURCE = {"url": "https://updates.cdn-apple.com/2026SummerFCS/c2f9fa07-0acc-4038-99f4-d7a4b1ac9c06/"
                      "iPhone18,3_26.6.2_23G90_Restore.ipsw",
               "zip_bytes": 11481186987,
               "members": {"os": "094-96558-090.dmg.aea", "systemos": "094-95851-092.dmg.aea",
                           "appos": "094-96441-094.dmg", "kernelcache": "kernelcache.release.v57"}}
USB_BIND = "hackios-xnu-kernel/tools/usb-bind-23G90.json"
USB_STAMP_MAGIC = b"ANNBUSB1"
USB_RESERVED_SECTIONS = {
    ("__TEXT", "__usb_ro"),
    ("__TEXT_EXEC", "__usb_text"),
    ("__DATA_CONST", "__usb_const"),
    ("__DATA", "__usb_data"),
}
# the phone's own firmware: which of assemble.py's sources each file comes from
VENDOR_FIRMWARE = {"gen80000_zap.mbn": "zap", "vpu35_4v.mbn": "iris",
                   "amss20.bin": "modem", "regdb.bin": "modem", "bd_p11.elf": "modem", "phy_ucode20.elf": "modem",
                   "hmtbtfw20.tlv": "bluetooth", "hmtbtfw20.ver": "bluetooth", "hmtnv20.bin": "bluetooth",
                   "camera-ov20b-front-mode4.tab": "camera", "camera-ovx8000-wide-mode24.tab": "camera",
                   "camera-ov20b40.isp": "camera-tuning", "camera-ovx8000.isp": "camera-tuning"}
# the camera's register tables: camsensor.py --profile of a sensor module in /odm/lib64/camera/ of
# the phone, in the mode userland/build.sh makes them with
CAMERA_PROFILES = {"camera-ov20b-front-mode4.tab": ("com.qti.sensormodule.annibale_sunny_ov20b40_front_i.bin", 4),
                   "camera-ovx8000-wide-mode24.tab": ("com.qti.sensormodule.annibale_aac_ovx8000_wide_i.bin", 24)}
# the camera's colour tuning: camtuning.py of a Chromatix tuning file of the phone, with the sensor
# module and mode its lens shading is mapped to, as userland/build.sh makes it
CAMERA_TUNINGS = {"camera-ov20b40.isp": ("com.qti.tuned.annibale_sunny_ov20b40_front_i.bin",
                                         "com.qti.sensormodule.annibale_sunny_ov20b40_front_i.bin", 4),
                  "camera-ovx8000.isp": ("com.qti.tuned.annibale_aac_ovx8000_wide_i.bin",
                                         "com.qti.sensormodule.annibale_aac_ovx8000_wide_i.bin", 24)}
# directories of the root image holding iOS property lists with the project's edits, other than the
# jobs: root directory -> the iOS directory (userland/mkcameraresources.py)
PLIST_SOURCES = {"lib/CMCaptureResources/V57/": "os:System/Library/PrivateFrameworks/CMCapture.framework/V57/"}
# patched Apple programs, made again from the user's IPSW: root file -> (recipe kind, iOS file)
PATCHED_BINARIES = {
    "lib/CommCenter": ("commcenter", "os:System/Library/Frameworks/CoreTelephony.framework/Support/CommCenter"),
    "bin/bluetoothd": ("bluetoothd", "os:usr/sbin/bluetoothd")}
# fw/ files a release may carry: the GPU firmware of firmware-gen8/ (Qualcomm's redistribution
# licence beside it) and package.py's own InterfaceNamer preference
RELEASE_FIRMWARE = {"gen80000_aqe.fw", "gen80000_gmu.bin", "gen80000_sqe.fw", "LICENSE.qcom.txt", "NOTICE.qcom.txt",
                    "com.apple.InterfaceNamer.control.plist"}
# the scripts assemble.py runs and the files they read, at their workspace paths; mkstandalone.py
# reads the kernel's boot-args defaults to refuse a kernel built without them
BUNDLED_TOOLS = ["tools/release/assemble.py", "tools/release/localfiles.py",
                 "tools/ipsw/fetch.py", "tools/ipsw/aea-key.py", "tools/ipsw/aea.py",
                 "hackios-xnu-kernel/xnuloader/mkstandalone.py", "hackios-xnu-kernel/xnuloader/mkpayload.py",
                 "hackios-xnu-kernel/xnu/files/pexpert/gen/annibale_boot_defaults.h",
                 "hackios-xnu-kernel/xnuloader/wifi_mac.py",
                 "hackios-xnu-kernel/xnuloader/loader-phone.efi",
                 "hackios-xnu-kernel/tools/loader_image.py",
                 "hackios-xnu-kernel/tools/reseal-loader-img.py", "hackios-xnu-kernel/prebuilt/uefi/mkbootimg.py",
                 "hackios-xnu-kernel/tools/mk-fw-wifi.py", "hackios-xnu-kernel/tools/mk-fw-bt.py",
                 "hackios-xnu-kernel/tools/camsensor.py", "hackios-xnu-kernel/tools/camsensor_profile.py",
                 "hackios-xnu-kernel/tools/camsensor_v5.py", "hackios-xnu-kernel/tools/camtuning.py",
                 "hackios-xnu-kernel/tools/userdata-dual-carve.py",
                 "hackios-xnu-kernel/tools/usb_inject.py", "hackios-xnu-kernel/tools/usb_macho.py", USB_BIND,
                 "hackios-xnu-userland/tools/apfs/mkapfs.py", "hackios-xnu-userland/tools/apfs/apfs.py",
                 "hackios-xnu-userland/tools/apfs/apfs_reader.py", "hackios-xnu-userland/tools/apfs/apfs_super.py",
                 "hackios-xnu-userland/ios26/full-system.py",
                 *(script for script, _ in localfiles.PATCHERS.values()),
                 "hackios-xnu-kernel/prebuilt/avb/avbtool.py",
                 "hackios-xnu-userland/tools/apfs/annfs-to-apfs.py", "hackios-xnu-userland/tools/apfs/build-apfsck.sh",
                 "hackios-xnu-userland/tools/apfs/apfsprogs-host.patch"]
LICENSES = {"hackios-redmi-k90-annibale.LICENSE": REPO / "LICENSE",
            "hackios-xnu-kernel.LICENSE": K / "LICENSE", "hackios-xnu-kernel.NOTICES.md": K / "NOTICES.md",
            "hackios-xnu-userland.LICENSE": REPO / "hackios-xnu-userland/LICENSE",
            "TrollStore.LICENSE": REPO / "TrollStore/LICENSE",
            "qualcomm-gpu-firmware.LICENSE.txt": REPO / "hackios-xnu-userland/firmware-gen8/LICENSE.qcom.txt",
            "qualcomm-gpu-firmware.NOTICE.txt": REPO / "hackios-xnu-userland/firmware-gen8/NOTICE.qcom.txt",
            "sapd-unicorn.GPL-2.0.txt": REPO / "hackios-xnu-userland/userland/src/sapd/LICENSE.unicorn.GPL-2.0.txt",
            "sapd-ipatool.LICENSE.txt": REPO / "hackios-xnu-userland/userland/src/sapd/LICENSE.ipatool.txt"}
# Provenance and license summary written into LICENSES/THIRD_PARTY_PROVENANCE.json for release review (ENG-19).
THIRD_PARTY_PROVENANCE = {
    "hackios-xnu-kernel/prebuilt/uefi/mkbootimg.py": {
        "origin": "Android Open Source Project (system/tools/mkbootimg)",
        "license": "Apache-2.0",
        "license_note": "Inline header in mkbootimg.py",
    },
    "hackios-xnu-kernel/prebuilt/avb/avbtool.py": {
        "origin": "Android Open Source Project (external/avb)",
        "license": "MIT",
        "license_note": "Inline header in avbtool.py",
    },
    "TrollStore": {
        "origin": "TrollStore submodule (https://github.com/opa334/TrollStore, k90-port)",
        "license": "MIT / BSD-4-Clause (RootHelper/uicache.m)",
        "license_file": "LICENSES/TrollStore.LICENSE",
    },
    "qualcomm-gpu-firmware": {
        "files": ["gen80000_aqe.fw", "gen80000_gmu.bin", "gen80000_sqe.fw"],
        "origin": "Qualcomm Adreno 8xx firmware redistribution (firmware-gen8/)",
        "license": "Qualcomm firmware redistribution license",
        "license_file": "LICENSES/qualcomm-gpu-firmware.LICENSE.txt",
        "notice_file": "LICENSES/qualcomm-gpu-firmware.NOTICE.txt",
    },
    "apfs-tool": {
        "files": ["apfs-tool-Darwin", "apfs-tool-Linux-x86_64", "apfs-tool-Linux-aarch64"],
        "origin": "Built from hackios-xnu-userland/tools/apfs/apfs-tool.c and hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_lib.c",
        "license": "Project kernel/userland licenses",
        "license_file": "LICENSES/hackios-xnu-userland.LICENSE",
    },
    "sapd": {
        "files": ["payload/flashboot.apfs (/bin/sapd)"],
        "origin": "Built from hackios-xnu-userland/userland/src/sapd with github.com/majd/ipatool/v2@v2.7.0 and unicorn-engine/unicorn@2.1.4 into flashboot.apfs (mounted at /private/preboot/bin/sapd, standalone HTTP 127.0.0.1:8099 daemon; Apple CoreFP assets are not distributed and are fetched on device into /private/var)",
        "license": "MIT (sapd, ipatool) and GPL-2.0-only (Unicorn, sapd executable only; complete corresponding source archive hackios-k90-VERSION-sapd-src.tar.gz emitted alongside release)",
        "license_file": "LICENSES/sapd-unicorn.GPL-2.0.txt",
        "notice_file": "LICENSES/sapd-ipatool.LICENSE.txt",
    },
    "vendor-firmware-local-extract": {
        "files": sorted(VENDOR_FIRMWARE),
        "origin": "Extracted locally from the user's own device partitions by assemble.py (not distributed in release)",
        "license": "Device vendor proprietary (not redistributed)",
    },
}
ANDROID_TOOLS = ["f2fs-resize", "blkpg-tool"]
# annfs-to-apfs.py runs these from tools/apfs/prebuilt/ (made by build-all.sh into out/apfs-tool/)
APFS_TOOLS = ["apfs-tool-Darwin", "apfs-tool-Linux-x86_64", "apfs-tool-Linux-aarch64"]


def git(directory, *args):
    return subprocess.run(["git", "-C", str(directory), *args], check=True, capture_output=True,
                          text=True).stdout.strip()


def sources(allow_dirty):
    """The commits the build came from; a dirty tree is refused unless asked for."""
    trees = {"workspace": (REPO, ["git", "-C", str(REPO)]),
             "hackios-xnu-kernel": (K, ["git", "-C", str(K)]),
             "hackios-xnu-userland": (REPO / "hackios-xnu-userland", ["git", "-C", str(REPO / "hackios-xnu-userland")]),
             "TrollStore": (REPO / "TrollStore", ["git", "-C", str(REPO / "TrollStore")])}
    commits = {}
    for name, (cwd, cmd) in trees.items():
        run = lambda *a: subprocess.run([*cmd, *a], cwd=cwd, check=True, capture_output=True, text=True).stdout
        commits[name] = run("rev-parse", "HEAD").strip()
        dirty = run("status", "--porcelain", "--untracked-files=no").strip()
        if dirty and not allow_dirty:
            raise SystemExit(f"{name} has uncommitted changes; a release is built from commits (--allow-dirty for a trial)")
        if dirty:
            commits[name] += "+dirty"
    return commits


def ios_index(sizes):
    """iOS files with one of the given sizes: size -> [(volume, path)]."""
    found = {}
    for volume, base in IOS_VOLUMES.items():
        for directory, _, files in os.walk(base):
            for name in files:
                path = Path(directory) / name
                try:
                    st = path.lstat()
                except OSError:
                    continue
                if stat.S_ISREG(st.st_mode) and st.st_size in sizes:
                    found.setdefault(st.st_size, []).append((volume, path.relative_to(base).as_posix()))
    return found


def read_ios(ref):
    volume, path = ref.split(":", 1)
    return (IOS_VOLUMES[volume] / path).read_bytes()


def split(root):
    """(recipes, review): the recipe of every root file a release does not carry."""
    files = {rel: root / rel for rel, kind, _, _ in localfiles.tree(root) if kind == "file"}
    sizes = {p.stat().st_size for p in files.values() if p.stat().st_size > 8}  # PkgInfo's 8 bytes are not iOS's
    index = ios_index(sizes)
    recipes, review = {}, []
    for rel, path in files.items():
        data = path.read_bytes()
        name = path.name
        if rel.startswith("fw/") and name not in RELEASE_FIRMWARE:
            if name not in VENDOR_FIRMWARE:
                raise SystemExit(f"{rel}: firmware this script does not know; add it to VENDOR_FIRMWARE or RELEASE_FIRMWARE")
            recipes[rel] = {"kind": "firmware", "name": name, "source": VENDOR_FIRMWARE[name]}
            if name in CAMERA_PROFILES:
                recipes[rel]["module"], recipes[rel]["mode"] = CAMERA_PROFILES[name]
            if name in CAMERA_TUNINGS:
                recipes[rel]["tuned"], recipes[rel]["module"], recipes[rel]["mode"] = CAMERA_TUNINGS[name]
            continue
        same = [ref for ref in index.get(len(data), []) if read_ios(":".join(ref)) == data] if len(data) > 8 else []
        if same:
            recipes[rel] = {"kind": "copy", "from": ":".join(same[0])}
        elif rel == "xpc/launchd.plist":
            recipes[rel] = {"kind": "cache", "from": "os:System/Library/xpc/launchd.plist"}
        elif rel == "etc/var.skel":
            recipes[rel] = {"kind": "skeleton"}
        elif rel in PATCHED_BINARIES:
            kind, ref = PATCHED_BINARIES[rel]
            recipes[rel] = {"kind": kind, "from": ref}
        elif any(rel.startswith(d) for d in PLIST_SOURCES):
            d = next(d for d in PLIST_SOURCES if rel.startswith(d))
            recipes[rel] = {"kind": "plist", "from": PLIST_SOURCES[d] + rel[len(d):]}
        elif rel.startswith("LaunchDaemons/"):
            for kind in ("LaunchDaemons", "LaunchAngels"):
                if (IOS_VOLUMES["os"] / "System/Library" / kind / name).is_file():
                    recipes[rel] = {"kind": "plist", "from": f"os:System/Library/{kind}/{name}"}
                    break
        # what package.py writes under an Apple name besides the jobs: worth a look before publishing
        if rel not in recipes and name.startswith("com.apple.") and not rel.startswith("var/") \
                and name not in RELEASE_FIRMWARE:
            review.append(rel)
    refuse_apple_programs({rel: path for rel, path in files.items() if rel not in recipes})
    return recipes, review


def macho_uuid(path):
    """LC_UUID of a 64-bit Mach-O file, which patching and signing it again leave as it was; None for others."""
    with open(path, "rb") as f:
        header = f.read(32)
        if len(header) < 32 or header[:4] != b"\xcf\xfa\xed\xfe":
            return None
        count, size = struct.unpack_from("<2I", header, 16)
        commands = f.read(size)
    offset = 0
    for _ in range(count):
        command, length = struct.unpack_from("<2I", commands, offset)
        if command == 0x1B:
            return commands[offset + 8:offset + 24]
        offset += length
    return None


def refuse_apple_programs(files):
    """Refuse a release file (name -> path) that is an iOS program, changed or not."""
    ours = {uuid: rel for rel, path in files.items() if (uuid := macho_uuid(path))}
    for volume, base in IOS_VOLUMES.items():
        for directory, _, names in os.walk(base):
            for name in names:
                path = os.path.join(directory, name)
                st = os.lstat(path)
                if not stat.S_ISREG(st.st_mode) or st.st_size < 32:
                    continue
                rel = ours.get(macho_uuid(path))
                if rel:
                    raise SystemExit(f"{rel}: iOS's {volume}:{os.path.relpath(path, base)} with changes; "
                                     "a release makes it from the user's IPSW, add it to PATCHED_BINARIES")


def fill_edits(root, recipes, skeleton_text):
    """The edit lists, then every recipe made again and compared with the root tree."""
    jobs = {p.name: p.read_bytes() for p in sorted((root / "LaunchDaemons").glob("*.plist"))}
    patch = localfiles.binary_patcher(REPO)
    for rel, recipe in recipes.items():
        wanted = (root / rel).read_bytes()
        recipe["path"] = rel
        recipe["sha256"] = localfiles.sha256(wanted)
        if recipe["kind"] == "plist":
            recipe["edits"] = localfiles.plist_edits(plistlib.loads(read_ios(recipe["from"])), plistlib.loads(wanted))
        elif recipe["kind"] == "cache":
            base = localfiles.cache_base(read_ios(recipe["from"]), jobs)
            recipe["edits"] = localfiles.plist_edits(base, plistlib.loads(wanted))
        elif recipe["kind"] == "skeleton":
            recipe["edits"] = localfiles.skeleton_edits(skeleton_text, wanted.decode())
    for rel, recipe in recipes.items():
        made = localfiles.make(recipe, read_ios, skeleton_text, jobs,
                               lambda name: (root / "fw" / name).read_bytes(), patch)
        if made != (root / rel).read_bytes():
            raise SystemExit(f"{rel}: the recipe does not make the file back")


def run(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], check=True, **kw)


def volume_name():
    log = (PACKED / "root-build.log").read_text()
    match = re.search(r'volume 0 "([^"]+)"', log)
    if not match:
        raise SystemExit(f"{PACKED / 'root-build.log'}: no volume name; run tools/k90auto/package.py")
    return match.group(1)


def seal_variants(bundle, work, loader_image, minimal, payload):
    reseal = [sys.executable, K / "tools/reseal-loader-img.py"]
    hashes = {}
    for version, (filename, key) in localfiles.BOOT_HEADERS.items():
        shell = bundle / "payload" / filename
        flags = ["--header-version", str(version)]
        run([*reseal, loader_image, minimal, *flags, "-o", shell], stdout=subprocess.DEVNULL)
        boot, reference = work / "boot.img", work / "reference.img"
        run([*reseal, shell, payload, "-o", boot], stdout=subprocess.DEVNULL)
        run([*reseal, loader_image, payload, *flags, "-o", reference], stdout=subprocess.DEVNULL)
        hashes[key] = digest(boot)
        if hashes[key] != digest(reference):
            raise SystemExit(f"boot image sealed with {filename} differs from --loader-image (v{version})")
    return hashes


def loader_version(loader_efi):
    """The version a built loader shows in its boot menu: the text after its XNULOADER-VERSION: tag
    (xnuloader/loader_06_usb_entry.inc, LC-BID), None when the image carries no such tag."""
    data = Path(loader_efi).read_bytes()
    match = re.search(rb"XNULOADER-VERSION:([0-9A-Za-z._+-]{1,31})\0", data)
    return match.group(1).decode() if match else None


def verify_bundled_ipa(ipa_path, app_name):
    """Verify a bundled IPA carries Info.plist, its executable, and every icon declared in CFBundleIcons."""
    prefix = f"Payload/{app_name}.app/"
    try:
        with zipfile.ZipFile(ipa_path) as zf:
            names = set(zf.namelist())
            info_entry = prefix + "Info.plist"
            if info_entry not in names:
                raise SystemExit(f"{ipa_path}: missing {info_entry}")
            info = plistlib.loads(zf.read(info_entry))
            executable = info.get("CFBundleExecutable")
            if not isinstance(executable, str) or not executable or (prefix + executable) not in names:
                raise SystemExit(f"{ipa_path}: missing executable {prefix}{executable}")
            icon_files = (
                info.get("CFBundleIcons", {})
                .get("CFBundlePrimaryIcon", {})
                .get("CFBundleIconFiles")
            )
            if not isinstance(icon_files, list) or not icon_files:
                raise SystemExit(f"{ipa_path}: CFBundleIcons.CFBundlePrimaryIcon.CFBundleIconFiles is missing or empty")
            for base in icon_files:
                if not isinstance(base, str) or not base:
                    raise SystemExit(f"{ipa_path}: invalid icon name {base!r} in CFBundleIcons")
                for scale in (2, 3):
                    icon_entry = f"{prefix}{base}@{scale}x.png"
                    if icon_entry not in names:
                        raise SystemExit(f"{ipa_path}: missing declared icon asset {icon_entry}")
                    if not zf.read(icon_entry).startswith(b"\x89PNG\r\n\x1a\n"):
                        raise SystemExit(f"{ipa_path}: {icon_entry} is not a valid PNG")
    except (OSError, ValueError, zipfile.BadZipFile, plistlib.InvalidFileException) as exc:
        raise SystemExit(f"{ipa_path}: unreadable bundled IPA: {exc}") from exc


def find_kernelcache(ipsw_dir):
    """Locate the decompressed 23G90 Mach-O kernelcache in the local IPSW directory."""
    for name in ("kernelcache.release.v57.macho", "kernelcache.macho"):
        path = Path(ipsw_dir) / name
        if path.is_file():
            return path
    return Path(ipsw_dir) / "kernelcache.release.v57.macho"


def verify_kernel_uninjected(kernel_path):
    """Refuse any kernel carrying injected Apple USB kexts or an ANNBUSB1 stamp."""
    data = Path(kernel_path).read_bytes()
    if USB_STAMP_MAGIC in data:
        raise SystemExit(f"{kernel_path}: contains injected USB stamp (ANNBUSB1); pass an uninjected kernel")
    if len(data) < 32 or data[:4] != b"\xcf\xfa\xed\xfe":
        return
    ncmds, sizeofcmds = struct.unpack_from("<2I", data, 16)
    if 32 + sizeofcmds > len(data):
        return
    off = 32
    for _ in range(ncmds):
        if off + 8 > 32 + sizeofcmds:
            break
        cmd, cmdsize = struct.unpack_from("<2I", data, off)
        if cmdsize < 8 or off + cmdsize > 32 + sizeofcmds:
            break
        if cmd == 0x19 and cmdsize >= 72:  # LC_SEGMENT_64
            nsects = struct.unpack_from("<I", data, off + 64)[0]
            for i in range(nsects):
                so = off + 72 + i * 80
                if so + 80 > off + cmdsize:
                    break
                sect = data[so:so + 16].split(b"\0", 1)[0].decode("ascii", "ignore")
                seg = data[so + 16:so + 32].split(b"\0", 1)[0].decode("ascii", "ignore")
                if (seg, sect) in USB_RESERVED_SECTIONS:
                    sz, foff = struct.unpack_from("<QI", data, so + 40)
                    if foff + sz <= len(data) and data[foff:foff + sz].strip(b"\x00"):
                        raise SystemExit(
                            f"{kernel_path}: reserved section {seg},{sect} is non-zero; pass an uninjected kernel"
                        )
        off += cmdsize


def verify_release_root(root):
    """Refuse test-only files, invalid bundled app icons, or an oversized etc/inject.conf in a release root."""
    if (root / "lib/libannibale-ax.dylib").exists():
        raise SystemExit(f"{root / 'lib/libannibale-ax.dylib'}: test-only ax library must be stripped "
                         "(run tools/k90auto/package.py with AX='')")
    if (root / "share/av-test-4s.mp4").exists():
        raise SystemExit(f"{root / 'share/av-test-4s.mp4'}: test-only media fixture must not be shipped in a release")
    control_ipa = root / "share/AnnibaleControl.ipa"
    if control_ipa.is_file():
        verify_bundled_ipa(control_ipa, "AnnibaleControl")
    inject = root / "etc/inject.conf"
    if inject.is_file():
        raw = inject.read_bytes()
        if len(raw.rstrip(b"\n ")) >= 4095:
            raise SystemExit(f"{inject}: {len(raw.rstrip(b'\\n '))} bytes exceeds 4094 kern.exec_inject limit")
        if "libannibale-ax.dylib" in raw.decode("utf-8", errors="replace"):
            raise SystemExit(f"{inject}: references test-only libannibale-ax.dylib (pack with AX='')")


def flashboot_file_bytes(flashboot, member_path):
    """Read one regular file out of a packed flashboot.apfs container, or None if absent."""
    apfs_dir = str(REPO / "hackios-xnu-userland/tools/apfs")
    if apfs_dir not in sys.path:
        sys.path.insert(0, apfs_dir)
    import apfs

    container = apfs.Container(str(flashboot))
    try:
        volume = apfs.pick_volume(container, None)
        found = volume.lookup(member_path)
        if not found:
            return None
        fid, kind = found
        if kind != 8:
            return None
        return volume.inode(fid).contents()
    finally:
        container.close()


def verify_app_pack(packed, source_root, flashboot=None):
    """Bind the released app library, injection list and helper executables to the pack inputs."""
    manifest = packed / "manifest.json"
    rebuild = "rerun tools/release/build-all.sh package"
    try:
        record = json.loads(manifest.read_text())
    except (OSError, ValueError) as exc:
        raise SystemExit(f"{manifest}: unreadable pack manifest; {rebuild}") from exc

    if not isinstance(record, dict) or not isinstance(record.get("sources"), dict):
        raise SystemExit(f"{manifest}: invalid app pack manifest; {rebuild}")
    if record.get("openh264_archive_sha256"):
        raise SystemExit(f"{manifest}: experimental OpenH264 pack; unset OPENH264_ARCHIVE and {rebuild}")

    def require(path, fields, key):
        expected = fields.get(key)
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise SystemExit(f"{manifest}: missing or invalid SHA-256 for {key}; {rebuild}")
        if not path.is_file() or digest(path) != expected:
            raise SystemExit(f"{path}: differs from the app pack record; {rebuild}")

    require(packed / "root.apfs", record, "root_sha256")
    require(packed / "root/lib/libannibale-app.dylib", record, "app_dylib_sha256")
    require(packed / "root/etc/inject.conf", record, "inject_conf_sha256")
    require(source_root / "tools/k90auto/package.py", record, "package_script_sha256")
    require(source_root / "tools/k90auto/package_video.py", record, "package_video_sha256")
    for name in ("inject_app.c", "inject_app_network.inc"):
        rel = f"userland/src/inject/{name}"
        require(source_root / "hackios-xnu-userland" / rel, record["sources"], rel)
    require(packed / "root/bin/input26-service", record, "input26_sha256")
    require(packed / "root/bin/annsh", record, "annsh_sha256")
    userland = source_root / "hackios-xnu-userland"
    video_files = {
        "media_dylib_sha256": packed / "root/lib/libannibale-media.dylib",
        "vt_dylib_sha256": packed / "root/lib/libannibale-vt.dylib",
        "h264h7_sha256": packed / "root" / package_video.H264H7_PATH.lstrip("/"),
    }
    video_inputs = set(package_video.MEDIA_INPUTS + package_video.CODEC_INPUTS)
    if (any(key in record or path.is_file() for key, path in video_files.items()) or
            any(rel in record["sources"] or (userland / rel).is_file() for rel in video_inputs)):
        for key, path in video_files.items():
            require(path, record, key)
        for rel in sorted(video_inputs):
            require(userland / rel, record["sources"], rel)
        # Release builds always use Iris, even if the caller has an OpenH264 archive set.
        require(source_root / "hackios-xnu-kernel" / package_video.IRIS_HEADER, record["sources"], package_video.IRIS_HEADER)
    # The app, daemon and importer are built together. A stale pack can lack all three.
    control_ipa = packed / "root" / package_control.IPA_PATH.lstrip("/")
    control_files = {
        "package_control_sha256": source_root / "tools/k90auto/package_control.py",
        "settingsd_sha256": packed / "root/bin" / package_control.DAEMON_TARGET,
        "bootstrap_sha256": packed / "root/bin" / package_control.IMPORTER,
        "tweaks_dylib_sha256": packed / "root" / package_control.TWEAKS_PATH.lstrip("/"),
        "control_ipa_sha256": control_ipa,
    }
    if (any(key in record or path.is_file() for key, path in control_files.items()) or
            any(rel in record["sources"] or (userland / rel).is_file() for rel in package_control.SOURCES)):
        for key, path in control_files.items():
            require(path, record, key)
        for rel in package_control.SOURCES:
            require(userland / rel, record["sources"], rel)
        try:
            with zipfile.ZipFile(control_ipa) as archive:
                for name in ("packages.json", "irisin.json", "NOTICE.txt"):
                    rel = f"userland/src/bootstrap/{name}"
                    resource = archive.read(f"Payload/AnnibaleControl.app/{name}")
                    if localfiles.sha256(resource) != record["sources"][rel]:
                        raise SystemExit(f"{control_ipa}: bundled {name} differs from {rel}; {rebuild}")
        except (KeyError, OSError, zipfile.BadZipFile) as exc:
            raise SystemExit(f"{control_ipa}: cannot read bundled resources: {exc}; {rebuild}") from exc
    jpegd_bin = packed / "root/bin" / package_video.JPEGD_TARGET
    if ("jpegd_sha256" in record or jpegd_bin.is_file() or
            any(rel in record["sources"] or (userland / rel).is_file() for rel in package_video.JPEGD_INPUTS)):
        require(jpegd_bin, record, "jpegd_sha256")
        for rel in package_video.JPEGD_INPUTS:
            require(userland / rel, record["sources"], rel)
        k_jpeg_hdr = source_root / "hackios-xnu-kernel" / package_video.JPEG_KERNEL_HEADER
        require(k_jpeg_hdr, record["sources"], package_video.JPEG_KERNEL_HEADER)
        if k_jpeg_hdr.read_bytes() != (userland / package_video.JPEG_USER_HEADER).read_bytes():
            raise SystemExit(f"{k_jpeg_hdr}: kernel and userland annibale_jpeg.h differ; {rebuild}")
    if (packed / "root/lib/libBKDM1.dylib").is_file():
        for rel in ("userland/src/services/bkdm1_mesa.m", "userland/src/apps/fptool.c"):
            require(source_root / "hackios-xnu-userland" / rel, record["sources"], rel)
    jetsam_files = record.get("jetsam_properties")
    if jetsam_files is not None:
        if not isinstance(jetsam_files, list) or not all(
            isinstance(n, str) and n.startswith(localfiles.JETSAM_PROPERTIES_PREFIX) and n.endswith(".plist")
            for n in jetsam_files
        ):
            raise SystemExit(f"{manifest}: invalid jetsam_properties list; {rebuild}")
        for name in jetsam_files:
            if not (packed / "root/LaunchDaemons" / name).is_file():
                raise SystemExit(f"{packed / 'root/LaunchDaemons' / name}: listed in jetsam_properties but missing; {rebuild}")
        require(source_root / "tools/k90auto/package_jetsam.py", record, "package_jetsam_sha256")
    for rel in ("userland/compile_targets.py", "userland/src/apps/annsh.c", "userland/src/services/input26_service.c",
                "userland/src/services/input26_service.entitlements"):
        require(source_root / "hackios-xnu-userland" / rel, record["sources"], rel)
    input26_extra = (
        "userland/src/services/input26_ext_hid.c",
        "userland/src/services/input26_ext_hid.h",
        "userland/src/services/annibale_ext_hid.h",
        "userland/src/services/annibale_ext_hid_ios.h",
        "userland/src/services/input26_pedometer.inc",
    )
    if any(rel in record["sources"] or (userland / rel).is_file() for rel in input26_extra):
        for rel in input26_extra:
            require(userland / rel, record["sources"], rel)
    audio_inputs = (
        "userland/src/services/audio_plugin.c",
        "userland/src/services/audio_plugin_actuator.inc",
        "userland/src/services/audio_plugin_controls.inc",
    )
    if ((packed / "root/lib/AnnibaleAudio.driver/AnnibaleAudio").is_file() or
            any(rel in record["sources"] or (userland / rel).is_file() for rel in audio_inputs)):
        for rel in audio_inputs:
            require(userland / rel, record["sources"], rel)
    if record.get("mescal"):
        require(packed / "root/lib/libannibale-mescal.dylib", record, "mescal_dylib_sha256")
        expected_sapd = record.get("sapd_sha256")
        if not isinstance(expected_sapd, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_sapd):
            raise SystemExit(f"{manifest}: missing or invalid SHA-256 for sapd_sha256; {rebuild}")
        for rel in ("userland/src/inject/inject_mescal.m", "userland/src/inject/mescal_patch.c",
                    "userland/src/inject/mescal_patch.h", "userland/src/inject/mescal_sapd.c",
                    "userland/src/inject/mescal_sapd.h", "userland/src/sapd/main.go",
                    "userland/src/sapd/build.sh", "userland/src/sapd/sapd.entitlements"):
            require(source_root / "hackios-xnu-userland" / rel, record["sources"], rel)
        if flashboot is not None:
            sapd_bytes = flashboot_file_bytes(flashboot, "/bin/sapd")
            if sapd_bytes is None:
                raise SystemExit(f"{flashboot}: missing /bin/sapd required by mescal; rebuild flashboot.apfs")
            if localfiles.sha256(sapd_bytes) != expected_sapd:
                raise SystemExit(f"{flashboot}: /bin/sapd differs from sapd_sha256 in {manifest}; {rebuild}")
            if str(Path.home()).encode() in sapd_bytes:
                raise SystemExit(f"{flashboot}: /bin/sapd carries this machine's home directory path")


def private(bundle):
    """Refuse a bundle with an ssh key (userland/build.sh without SHARE=1), Apple binaries, or this machine's home path."""
    home = str(Path.home()).encode()
    verify_release_root(bundle / "root")
    if (bundle / "payload/kernel.bin").is_file():
        verify_kernel_uninjected(bundle / "payload/kernel.bin")
    for rel, (kind, _) in PATCHED_BINARIES.items():
        if (bundle / "root" / rel).exists():
            raise SystemExit(f"{bundle / 'root' / rel}: patched Apple binary must come from a {kind} recipe")
    for path in bundle.rglob("*"):
        if ".ssh" in path.parts or path.name.startswith("ssh_host_"):
            raise SystemExit(f"{path}: an ssh key; build the userland with SHARE=1")
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as stream:
                tail = b""
                for chunk in iter(lambda: stream.read(1 << 20), b""):
                    block = tail + chunk
                    if home in block:
                        raise SystemExit(f"{path}: carries this machine's home directory path")
                    tail = block[-len(home):]
            if path.suffix == ".ipa":
                with zipfile.ZipFile(path) as zf:
                    for member in zf.namelist():
                        if not member.endswith("/") and home in zf.read(member):
                            raise SystemExit(f"{path}!{member}: carries this machine's home directory path")


def write_tar(bundle, archive):
    def clean(info):
        info.uid = info.gid = 0
        info.uname = info.gname = ""
        info.mtime = 0
        return info
    with tarfile.open(archive, "w:gz", format=tarfile.PAX_FORMAT) as tar:
        tar.add(bundle, arcname=bundle.name, filter=clean)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("version", help="vMAJOR.MINOR.PATCH or vMAJOR.MINOR.PATCH-topic.N")
    ap.add_argument("--kernel", type=Path, required=True)
    ap.add_argument("--loader-image", type=Path, required=True)
    ap.add_argument("--expect-boot", type=Path)
    ap.add_argument("-o", "--output", type=Path, default=REPO / "out/release")
    ap.add_argument("--allow-dirty", action="store_true")
    args = ap.parse_args()
    if len(args.version) > 31 or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z][a-z0-9]*\.[1-9][0-9]*)?", args.version):
        raise SystemExit("expected v0.1.0 or v0.1.0-topic.1 (up to 31 characters)")

    commits = sources(args.allow_dirty)
    root, root_image = PACKED / "root", PACKED / "root.apfs"
    flashboot, loader_efi = REPO / "hackios-xnu-userland/userland/flashboot.apfs", K / "xnuloader/loader-phone.efi"
    kernelcache, usb_bind_path = find_kernelcache(IPSW), REPO / USB_BIND
    android = [K / "tools/android" / n for n in ANDROID_TOOLS]
    apfs_tools = [REPO / "out/apfs-tool" / n for n in APFS_TOOLS]
    for path in [root_image, args.kernel, args.loader_image, flashboot, loader_efi, kernelcache, usb_bind_path,
                 IOS / "rootfs.slt", *android, *apfs_tools]:
        if not path.is_file():
            raise SystemExit(f"{path}: missing; build it first (docs/development.md)")
    verify_kernel_uninjected(args.kernel)
    usb_bind_doc = json.loads(usb_bind_path.read_text())
    kc_bytes = int(usb_bind_doc["kc_bytes"])
    kc_sha = str(usb_bind_doc["kc_sha256"])
    if kernelcache.stat().st_size != kc_bytes or digest(kernelcache) != kc_sha:
        raise SystemExit(f"{kernelcache}: does not match {USB_BIND} (expected {kc_bytes} bytes, sha256 {kc_sha})")
    shown = loader_version(loader_efi)
    if shown != args.version:
        raise SystemExit(f"{loader_efi} shows loader version {shown}, not {args.version}: build it with "
                         f"RELEASE_VERSION={args.version} tools/release/build-all.sh loader")
    volume = volume_name()
    verify_release_root(root)
    verify_app_pack(PACKED, REPO, flashboot=flashboot)
    system = plistlib.loads((IOS_VOLUMES["os"] / "System/Library/CoreServices/SystemVersion.plist").read_bytes())

    print("build-release: splitting the root tree")
    recipes, review = split(root)
    skeleton_text = run([sys.executable, IOS / "full-system.py", "skeleton", IOS / "rootfs.slt"],
                        capture_output=True, text=True).stdout
    fill_edits(root, recipes, skeleton_text)
    entries = localfiles.tree(root)

    bundle = args.output / f"hackios-k90-{args.version}"
    if bundle.exists():
        shutil.rmtree(bundle)
    (bundle / "root").mkdir(parents=True)
    (bundle / "root").chmod(0o755)
    for rel, kind, mode, target in entries:
        dest = bundle / "root" / rel
        if kind == "dir":
            dest.mkdir()
        elif kind == "link":
            os.symlink(target, dest)
        elif rel not in recipes:
            shutil.copyfile(root / rel, dest)
            os.chmod(dest, mode)
    for rel, kind, mode, _ in reversed(entries):
        if kind == "dir":
            os.chmod(bundle / "root" / rel, mode)

    with tempfile.TemporaryDirectory(prefix="release-") as tmp:
        work = Path(tmp)
        # the expected hashes come from root.apfs and the recipes from the root tree: they must be one build
        run([sys.executable, REPO / "hackios-xnu-userland/tools/apfs/mkapfs.py", "-z", "--plain", "fw",
             "-o", work / "root.apfs", f"{volume}={root}"], stdout=subprocess.DEVNULL)
        if digest(work / "root.apfs") != digest(root_image):
            raise SystemExit("the root tree does not pack into root.apfs: run tools/k90auto/package.py again")

        print("build-release: the loader image without its payload")
        minimal = work / "loader-only.bin"
        run([sys.executable, K / "xnuloader/mkpayload.py", "-o", minimal, f"loader.efi={loader_efi}",
             "--identity", "v57", "--usb"], stdout=subprocess.DEVNULL)
        (bundle / "payload").mkdir()
        boot_kernel = work / "kernel-usb.bin"
        run([sys.executable, K / "tools/usb_inject.py", "inject", "--kc", kernelcache, "--bind", usb_bind_path,
             "--kernel", args.kernel, "-o", boot_kernel], stdout=subprocess.DEVNULL)
        payload = work / "standalone.bin"
        run([sys.executable, K / "xnuloader/mkstandalone.py", "--kernel", boot_kernel, "--ramdisk", root_image,
             "--boot-image", flashboot, "-o", payload, "--no-lz4"], stdout=subprocess.DEVNULL)
        boot_hashes = seal_variants(bundle, work, args.loader_image, minimal, payload)
        if args.expect_boot and boot_hashes["boot_sha256"] != digest(args.expect_boot):
            raise SystemExit(f"the v1 boot image made here differs from {args.expect_boot}")

    shutil.copyfile(args.kernel, bundle / "payload/kernel.bin")
    shutil.copyfile(flashboot, bundle / "payload/flashboot.apfs")
    (bundle / "android").mkdir()
    for path in android:
        shutil.copyfile(path, bundle / "android" / path.name)
        os.chmod(bundle / "android" / path.name, 0o755)
    for rel in BUNDLED_TOOLS:
        (bundle / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / rel, bundle / rel)
    prebuilt = bundle / "hackios-xnu-userland/tools/apfs/prebuilt"
    prebuilt.mkdir()
    for path in apfs_tools:
        shutil.copyfile(path, prebuilt / path.name)
        os.chmod(prebuilt / path.name, 0o755)
    (bundle / "LICENSES").mkdir()
    for name, path in LICENSES.items():
        if not path.is_file():
            raise SystemExit(f"{path}: missing required license/notice file for {name}")
        shutil.copyfile(path, bundle / "LICENSES" / name)
    (bundle / "LICENSES/THIRD_PARTY_PROVENANCE.json").write_text(
        json.dumps(THIRD_PARTY_PROVENANCE, indent=2) + "\n")
    (bundle / "local-files.plist").write_bytes(plistlib.dumps(
        {"format": localfiles.FORMAT, "files": [recipes[rel] for rel in sorted(recipes)]}, fmt=plistlib.FMT_BINARY))

    manifest = {
        "version": args.version,
        "built": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commits": commits,
        "ios": {"version": system["ProductVersion"], "build": system["ProductBuildVersion"], "device": "iPhone18,3",
                "ipsw": IPSW_SOURCE,
                "dmg_bytes": {n: (IPSW / f"{n}.dmg").stat().st_size for n in ("os", "systemos", "appos")},
                "kernelcache_bytes": kc_bytes, "kernelcache_sha256": kc_sha},
        "usb_bind": USB_BIND,
        "volume": volume,
        "requires_factory_wifi_mac": True,
        "root": {"entries": [list(e) for e in entries]},
        "expected": {"tree_sha256": localfiles.tree_digest(root), "root_sha256": digest(root_image),
                     **boot_hashes, "zlib": zlib.ZLIB_RUNTIME_VERSION,
                     "firmware_sha256": {r["name"]: r["sha256"] for r in recipes.values() if r["kind"] == "firmware"}},
        "files": {},
    }
    for path in sorted(p for p in bundle.rglob("*") if p.is_file() and not p.is_symlink()):
        manifest["files"][path.relative_to(bundle).as_posix()] = digest(path)
    (bundle / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")

    private(bundle)
    archive = args.output / f"{bundle.name}.tar.gz"
    write_tar(bundle, archive)
    (args.output / f"{archive.name}.sha256").write_text(f"{digest(archive)}  {archive.name}\n")
    sapd_src = args.output / f"{bundle.name}-sapd-src.tar.gz"
    run(["sh", REPO / "hackios-xnu-userland/userland/src/sapd/build.sh", "--source-archive", sapd_src],
        stdout=subprocess.DEVNULL)
    (args.output / f"{sapd_src.name}.sha256").write_text(f"{digest(sapd_src)}  {sapd_src.name}\n")
    print(f"build-release: {sapd_src} ({sapd_src.stat().st_size} bytes)")
    sizes = {}
    for r in recipes.values():
        sizes[r["kind"]] = sizes.get(r["kind"], 0) + 1
    # bytes of the values the edit lists publish, to review what a release carries of iOS's files
    published = sum(len(localfiles.dump_plist({"v": e[-1]})) for r in recipes.values() if r["kind"] in ("plist", "cache")
                    for e in r["edits"] if e[0] in ("set", "insert"))
    print(f"build-release: {archive} ({archive.stat().st_size} bytes)")
    print(f"build-release: local files by kind {sizes}; property list edits carry {published} bytes of values")
    print(f"build-release: expected root.apfs {manifest['expected']['root_sha256']}, boot images {boot_hashes}")
    for rel in review:
        print(f"build-release: review: {rel} is in the release under an Apple name")


if __name__ == "__main__":
    main()
