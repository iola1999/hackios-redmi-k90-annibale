#!/usr/bin/env python3
"""Assemble the iOS 26 root image (/annibale) that make-payload.py packs beside the kernel.

The base is hackios-xnu-kernel/userland/root, which `IOS=../ios26 bash build.sh` stages
(COMPILE_ONLY=1 is enough: this script does not use the images build.sh writes). The base is copied,
then this script puts in:

  - the libraries it builds from the current source: the Metal driver (tools/userland-driver/),
    the SpringBoard shim, libannibale-sb26 and the optional injection libraries;
  - the current HID input service and command mailbox, plus the signed AIR library;
  - etc/inject.conf, the gesture script as etc/rc.jobs, and the launchd jobs from jobs/ plus orientd
    (in the job plists and in the launchd cache, which must agree);
  - the Wi-Fi firmware, when hackios-xnu-kernel/out/fw-wifi has it, and with BT_FW=1 the Bluetooth firmware
    from hackios-xnu-kernel/out/fw-bt.

root.apfs is then built with tools/apfs/mkapfs.py and compared with an image of the untouched base:
every path that differs has to be one this script meant to change.

usage: python3 tools/k90auto/package.py      (from the workspace root)

The products stay in the ignored build directory
`hackios-xnu-kernel/out/ios26-resume/bbmetal-device/` (root image, the libraries,
manifest.json, the logs); `jobs/` beside this script is the tracked copy of the launchd jobs it
puts into the root image.
"""
from pathlib import Path
import hashlib
import json
import os
import plistlib
import shutil
import re
import struct
import subprocess
import sys
import zlib

import package_bluetooth, package_control, package_jetsam, package_touchid, package_video
from package_diagnostics import enabled_probes, extension_environment

HERE = Path(__file__).resolve().parent        # tools/k90auto/
REPO = HERE.parents[1]
KERNEL_DIR = REPO / "hackios-xnu-kernel"
USERLAND_DIR = REPO / "hackios-xnu-userland"
WORKSPACE = KERNEL_DIR      # the kernel checkout, from <workspace>/tools/k90auto
# The sources below compile with the kernel checkout as their working directory and reach the userland
# repository through links in it (userland, ios26, tools/apfs, tools/mesa), so the paths the build and the
# manifest record are the same in every checkout. The kernel's .gitignore keeps the links out of Git, so a
# fresh clone has none until this makes them.
for _name in ("userland", "ios26", "tools/apfs", "tools/mesa"):
    _link = KERNEL_DIR / _name
    if not _link.exists() and not _link.is_symlink():
        _link.symlink_to(os.path.relpath(USERLAND_DIR / _name, _link.parent))
OUT = WORKSPACE / "out/ios26-resume/bbmetal-device"   # where the products and the logs stay
# PAYLOAD_SRC_ROOT packs from a clean copy of the sources instead of the working tree, so a package
# can be built while somebody else has an edit in flight (and the manifest records which sources).
SRC_ROOT = Path(os.environ.get("PAYLOAD_SRC_ROOT", str(WORKSPACE)))
# PAYLOAD_PROGRAMS=path[:path] installs programs built outside build.sh into /bin of the root image.
DEFAULT_PROGRAMS = [WORKSPACE / "out/ios26-resume/trollstore/trollstorehelper"]
EXTRA_PROGRAMS = ([Path(p) for p in os.environ["PAYLOAD_PROGRAMS"].split(":") if p]
                  if "PAYLOAD_PROGRAMS" in os.environ
                  else [p for p in DEFAULT_PROGRAMS if p.is_file()])
# The AIR library is not compiled here; tools/k90auto/build-air.py is the only entry point that
# builds it, because the arm64e build reads its own copy of the sources and an unsynced edit builds
# a valid library that is missing what the round is meant to measure. Its record says which library
# that build produced and which format strings it holds: both are checked here, and
# PAYLOAD_AIR_STRINGS (colon separated) adds the fields this round depends on.
AIR_RECORD = WORKSPACE / "out/ios26-resume/mesa-arm64e/air-build-record.json"
AIR_REQUIRED = [t for t in os.environ.get("PAYLOAD_AIR_STRINGS", "").split(":") if t]
# PROBE=1 builds userland/src/lsprobe.m into /bin/lsprobe and adds one line to rc.jobs that runs it
# at 60 s and 300 s. It is read-only: it asks LSApplicationWorkspace and MobileInstallationLookup for
# the application list and prints the count, the bundle identifiers and the extension records each
# proxy carries. The console cannot answer that question on its own -- SpringBoard says six lines in a
# whole boot -- and two icons on a desktop that may have had fifteen is exactly the difference between
# "LaunchServices knows two applications" and "LaunchServices knows them all and none renders".
PROBE = os.environ.get("PROBE") == "1"
PROBE_SOURCES = ["userland/src/apps/lsprobe.m"]
PROBE_FLAGS = ["-Os", "-Wall", "-Wextra", "-framework", "Foundation"]
# Two processes, not one with two offsets: the t=60 side has been observed to disappear before it
# reaches its second offset, and the answers at t=300 do not depend on the earlier ones. Each is
# backgrounded so a slow probe cannot hold the rest of the boot script.
PROBE_LINE = "/annibale/bin/lsprobe 60 &\n/annibale/bin/lsprobe 300 &\n"
# The Wi-Fi card's firmware goes into fw/ of the image, from the directory
# hackios-xnu-kernel/tools/mk-fw-wifi.py extracted out of the phone's own modem partition (not in git).
# By default, when that directory has them, only the four files the driver reads on the K90 go in
# (cycle.py's pcie=10 pcie_bdf=bd_p11.elf; kernel-12377-cmd83-wd32): amss20.bin (the card is hardware 2.0),
# regdb.bin, bd_p11.elf and phy_ucode20.elf, about 6.9 MB. All of them, about 27 MB, do not fit beside a
# /private/var seed in the 40.9 MB between the kernel and the resident system image (make-payload.py).
# WIFI_FW=1 puts in every file, for the driver's diagnostic rounds; WIFI_FW=0 none.
# The kernel's PCIe step 7 (pcie=7, mhi_pcie_fw.c) boots the card with amss20.bin or amss.bin from there;
# step 9 (mhi_pcie_wlfw.c) sends it the regulatory database, the board data file named by its board id
# and the M3 image. bd_p11*.elf, regdb_xiaomi.bin and qdss_trace_config_v2.cfg are what Android's cnss2
# sends on this phone (pcie_bdf= picks a board data file by name, pcie_qdss=1 sends the QDSS file).
# lfw-*.bin, when there, are linux-firmware's ath12k/WCN7850/hw2.0 amss.bin and m3.bin, copied by hand
# (pcie_fw=3).
WIFI_FW_DIR = (KERNEL_DIR / "out/fw-wifi" if (KERNEL_DIR / "out/fw-wifi").is_dir()
               else REPO / "out/fw-wifi" if (REPO / "out/fw-wifi").is_dir()
               else WORKSPACE / "out/fw-wifi")
WIFI_FW_USED = ["amss20.bin", "regdb.bin", "bd_p11.elf", "phy_ucode20.elf"]
WIFI_FW_MODE = os.environ.get("WIFI_FW", "used" if all((WIFI_FW_DIR / n).exists() for n in WIFI_FW_USED) else "0")
WIFI_FW = WIFI_FW_MODE != "0"
WIFI_FW_FILES = (WIFI_FW_USED if WIFI_FW_MODE == "used" else
                 ["amss.bin", "amss20.bin", "regdb.bin", "regdb_xiaomi.bin", "phy_ucode20.elf"] +
                 sorted(p.name for p in WIFI_FW_DIR.glob("bdwlan.e*")) +
                 sorted(p.name for p in WIFI_FW_DIR.glob("bd_p11*.elf")) +
                 sorted(p.name for p in WIFI_FW_DIR.glob("qdss_trace_config*.cfg")) +
                 sorted(p.name for p in WIFI_FW_DIR.glob("lfw-*.bin")) if WIFI_FW else [])
# By default, when hackios-xnu-kernel/tools/mk-fw-bt.py has extracted the phone's bluetooth partition
# into out/fw-bt, the three files WCN7850 ROM 0x20 board 0 uses on the K90 go into fw/ (hmtbtfw20.tlv,
# hmtbtfw20.ver and hmtnv20.bin, 285 KB; kernel-12377-st2-r1). BT_FW=all puts in every hmt* file; BT_FW=0 none.
BT_FW_DIR = (KERNEL_DIR / "out/fw-bt" if (KERNEL_DIR / "out/fw-bt").is_dir()
             else REPO / "out/fw-bt" if (REPO / "out/fw-bt").is_dir()
             else WORKSPACE / "out/fw-bt")
BT_FW_USED = ["hmtbtfw20.tlv", "hmtbtfw20.ver", "hmtnv20.bin"]
BT_FW_MODE = os.environ.get("BT_FW", "used" if all((BT_FW_DIR / n).exists() for n in BT_FW_USED) else "0")
BT_FW = BT_FW_MODE != "0"
BT_FW_FILES = (BT_FW_USED if BT_FW_MODE in ("used", "1") and all((BT_FW_DIR / n).exists() for n in BT_FW_USED) else
               sorted(p.name for p in BT_FW_DIR.glob("hmt*")) if BT_FW else [])
assert not BT_FW or BT_FW_FILES, f"BT_FW={BT_FW_MODE}, but {BT_FW_DIR} has no hmt* files (tools/mk-fw-bt.py extract)"
IRIS_FW_DIR = (KERNEL_DIR / "out/fw-iris" if (KERNEL_DIR / "out/fw-iris").is_dir()
               else REPO / "out/fw-iris" if (REPO / "out/fw-iris").is_dir()
               else WORKSPACE / "out/fw-iris" if (WORKSPACE / "out/fw-iris").is_dir()
               else WORKSPACE / "fw-iris")
IRIS_FW_FILE = "vpu35_4v.mbn"
IRIS_FW = os.environ.get("IRIS_FW", "1" if (IRIS_FW_DIR / IRIS_FW_FILE).is_file() else "0") == "1"
assert not IRIS_FW or (IRIS_FW_DIR / IRIS_FW_FILE).is_file(), f"IRIS_FW=1, but {IRIS_FW_DIR / IRIS_FW_FILE} is missing"
# configd gives an interface a network service (DHCP and the rest) at the first boot of a data volume;
# for one that appears later, InterfaceNamer adds a service only when its control preference
# ConfigureNewInterfaces is set (configd's ifnamer.c: on iOS it "normally" configures no interface after
# the first boot). en0 appears about 30 s after configd starts, so without the preference it never gets
# an address, and wifid, which waits for the joined network to become routable, gives the join up. With
# WIFI_FW the preference goes into fw/ and two lines of the data volume template copy it to
# /Library/Preferences/SystemConfiguration (a link to /private/var/preferences) before configd starts.
WIFI_CONTROL = "com.apple.InterfaceNamer.control.plist"
WIFI_CONTROL_PLIST = plistlib.dumps({"ConfigureNewInterfaces": True})
WIFI_CONTROL_LINES = ["d\t755\t0\t0\t/private/var/preferences/SystemConfiguration",
                      f"f\t644\t0\t0\t/private/var/preferences/SystemConfiguration/{WIFI_CONTROL}\t/fw/{WIFI_CONTROL}"]

# Application containers are created by MobileContainerManager from the bundle identifier.
# The packer keeps only generic parent directories in userland/var.skel.extra and never assigns
# a process-specific home, AppGroup UUID, or temporary directory.
# userland/build.sh's staging directory; xpc/launchd.plist is there only when it ran with IOS=../ios26
BASE = SRC_ROOT / "userland/root" if (SRC_ROOT / "userland/root").is_dir() else USERLAND_DIR / "userland/root"
TOOLS = WORKSPACE / "tools/apfs"
LOG_PROBES = enabled_probes(os.environ)
# libannibale-ax.dylib (userland/src/inject/ax.m): dumps UI frames on com.annibale.ax for ui.py;
# release builds pass AX="" to omit it. libannibale-statusbar.dylib (statusbar26.m): widens the
# status bar gap by 12 pt in each named GUI process (docs/analysis/2026-11-02-status-bar-layout.md).
DEFAULT_GUI_INJECT = "SpringBoard Preferences MobileSafari Weather MobileSMS MobileNotes MobileMail MobileCal Files"
AX_PROCESSES = os.environ.get("AX", DEFAULT_GUI_INJECT).split()
STATUSBAR_PROCESSES = os.environ.get("STATUSBAR", DEFAULT_GUI_INJECT).split()
# MercuryPosterExtension, the provider of the default wallpaper, gets the Metal device unless
# POSTER_METAL=0: it draws the wallpaper with its own Metal shaders (default.metallib in its bundle),
# and without a device the wallpaper window hosts its context empty. It is an ExtensionKit service
# with no launchd job, so the inserted library is the whole switch (sb_metal_registration_sequence.inc).
POSTER_METAL = os.environ.get("POSTER_METAL", "1") == "1"
# TOUCH_LAT=1 inserts libannibale.dylib (userland/src/inject/inject.c) into backboardd for its run loop
# probe, which also needs the boot-arg touch_lat=1. Its window server and brightness hooks check iOS 16.5
# (20F66) addresses and find other code there on 23G90, so on iOS 26 they install nothing; its touch
# thread stays off where the input26-service job exists, the one reader /dev/annibale-touch has.
TOUCH_LAT = os.environ.get("TOUCH_LAT") == "1"
SB26_EXTRA = os.environ.get("SB26_EXTRA", "").split()
# MESCAL=1 (default on; MESCAL=0 disables) forwards the weather FairPlay (Mescal) request signature
# to the local sapd. It injects libannibale-mescal.dylib into the three weather signing processes
# and starts /private/preboot/bin/sapd (packed in flashboot.apfs, open-source Go + ipatool + Unicorn
# binary with no Apple assets) at boot with -home /private/var/annibale-sapd/sapd-home so Apple's
# CoreFP assets are cached on the persistent data volume on first network boot. Authorised by
# AGENTS.md section 6's weather exception.
# See docs/plan/2026-12-20-s12-mescal-forwarding-design.md section 11.
MESCAL = os.environ.get("MESCAL", "1") == "1"
MESCAL_PROCESSES = ["Weather", "WeatherWidget", "com.apple.weatherkit.authservice"]
MESCAL_JOB_LINE = "/private/preboot/bin/sapd -home /private/var/annibale-sapd/sapd-home &\n"
# MAD=1 (default on; MAD=0 disables) injects libannibale-mad.dylib into mobileactivationd: replaces
# -[DeviceType should_hactivate] and -[MobileActivationDaemon getActivationStateWithCompletionBlock:]
# so MobileActivation.framework callers receive ActivationState = Activated. See
# docs/analysis/2026-12-29-mobileactivationd-activation-spoof.md.
MAD = os.environ.get("MAD", "1") == "1"
MAD_SOURCES = ["userland/src/inject/inject_mad26.m"]
MAD_FLAGS = ["-O2", "-Wall", "-Wextra", "-Werror", "-fobjc-arc", "-fblocks", "-framework", "Foundation"]
# HWINFO=1 (default on; HWINFO=0 disables) injects libannibale-hwinfo.dylib into
# mobile_diagnostics_relay and lockdownd, where it answers the component MobileGestalt keys i4Tools
# needs for its verification report. It does not create a factory record; see
# docs/analysis/2026-12-29-i4tools-verification-data-gaps.md.
HWINFO = os.environ.get("HWINFO", "1") == "1"
HWINFO_SOURCES = ["userland/src/inject/inject_hwinfo.c"]
HWINFO_FLAGS = ["-O2", "-Wall", "-Wextra", "-Werror", "-framework", "CoreFoundation", "-framework", "IOKit", "-lMobileGestalt"]
# The per-executable environment is read by inject_app.c or inject_posterboard.c.
EXT_ENV = extension_environment(os.environ)
INJECT = (
    "/annibale/lib/libannibale-sbmetal-experiment.dylib SpringBoard backboardd" +
    (" iconservicesagent" if os.environ.get("ICON_METAL", "1") == "1" else "") +
    (" MercuryPosterExtension" if POSTER_METAL else "") + "\n" +
    ("/annibale/lib/libannibale.dylib backboardd\n" if TOUCH_LAT else "") +
    "/annibale/lib/libannibale-sb26.dylib SpringBoard PosterBoard MercuryPosterExtension WidgetRenderer_Default SharingUIService Preferences lsd wifid" + (" " + " ".join(SB26_EXTRA) if SB26_EXTRA else "") + "\n" +
    "/annibale/lib/libannibale-media.dylib cameracaptured mediaserverd deferredmediad\n"
    # Mirroring creates its compression session inside airplayd. Camera video recording encodes
    # inside cameracaptured. AVAssetWriter checks encoder availability in the caller and uses
    # mediaplaybackd for its remote writer; ReplayKit runs in replayd.
    "/annibale/lib/libannibale-vt.dylib videocodecd mediaserverd cameracaptured Camera com.apple.WebKit.GPU video_decode_test video_player_test airplayd mediaplaybackd replayd\n" +
    "/annibale/lib/libannibale-app.dylib Calculator MobileNotes Reminders MobileCal Preferences MobileSMS systemstatusd Weather weatherd Maps geod MobileSafari com.apple.WebKit.Networking com.apple.WebKit.WebContent nsurlsessiond chronod" +
    (" com.apple.WebKit.GPU" if "com.apple.WebKit.GPU" in EXT_ENV else "") +
    # EXT_ENV is the only reason to put the application library into a game: its constructor
    # reads /annibale/etc/env/NAME, and there is no other road for a variable into the process.
    (" Yuanshen" if "Yuanshen" in EXT_ENV else "") + "\n" +
    "".join(f"/annibale/lib/{p.filename} {' '.join(p.processes)}\n" for p in LOG_PROBES) +
    ("/annibale/lib/libannibale-ax.dylib " + " ".join(AX_PROCESSES) + "\n" if AX_PROCESSES else "") +
    ("/annibale/lib/libannibale-statusbar.dylib " + " ".join(STATUSBAR_PROCESSES) + "\n" if STATUSBAR_PROCESSES else "") + ("/annibale/lib/libannibale-bb.dylib CommCenter\n" if os.environ.get("BB_INJECT", "1") == "1" else "") +
    ("/annibale/lib/libannibale-mescal.dylib " + " ".join(MESCAL_PROCESSES) + "\n" if MESCAL else "") +
    ("/annibale/lib/libannibale-mad.dylib mobileactivationd\n" if MAD else "") +
    ("/annibale/lib/libannibale-hwinfo.dylib mobile_diagnostics_relay lockdownd\n" if HWINFO else ""))
JOBS = "etc/rc.jobs"
# JOBS_SOURCE=... runs a different touch script than the acceptance one. A diagnostic that has
# to catch the screen mid-drag needs its own timing, and the acceptance script stays as it is.
DEFAULT_JOBS = HERE / "jobs/rc.jobs.interactive" if (HERE / "jobs/rc.jobs.interactive").exists() else HERE / "rc.jobs.desktop"
JOBS_SOURCE = Path(os.environ.get("JOBS_SOURCE", DEFAULT_JOBS))
# Whether the name above came from the environment or from the default. A round that ran the
# default and a round that asked for that same file are different statements, and the archive has
# to carry which one happened: two rounds with 3550 and 17 frames differ by their gesture script,
# and that was not recoverable from either manifest before this field existed.
JOBS_SOURCE_GIVEN = "JOBS_SOURCE" in os.environ
JOB = "LaunchDaemons/com.apple.backboardd.plist"
CACHE_KEY = "/System/Library/LaunchDaemons/com.apple.backboardd.plist"
ORIENTD_JOB = "com.annibale.orientd.plist"
REMOTED_JOB = "com.annibale.remoted.plist"
# iconservicesagent renders the icons applications ask IconServices for. Without a Metal device it
# renders them in software, and IconRendering then refuses to serialize every one of them
# ("TextureIOError.usingSoftwareRenderer", 230 times in the ffma1 round): the General page of
# Settings showed grey squares. ICON_METAL=1, the default, gives it the same registration as
# backboardd; the GPU stop that kept it off in lock2cpu4 (2026-10-30) has not recurred since render47.
# ICON_METAL=0 leaves iconservicesagent in software.
ICON_METAL = os.environ.get("ICON_METAL", "1") == "1"
# backboardd draws only the dirty regions of a frame by default (DIRTY_REGIONS=1); DIRTY_REGIONS=0 sets
# CA_DISABLE_DIRTY_REGIONS=1 to draw every frame whole for comparison.
DIRTY_REGIONS = os.environ.get("DIRTY_REGIONS", "1") == "1"
ICON_JOB = "LaunchDaemons/com.apple.iconservices.iconservicesagent.plist"
ICON_CACHE_KEY = "/System/Library/LaunchDaemons/com.apple.iconservices.iconservicesagent.plist"
# MSAA=1 asks the driver for four samples on both processes that encode render passes:
# backboardd draws the window server's layers, SpringBoard its own, and a run of one without
# the other compares two different devices. Off by default, because the answer changes what
# every application that asks -supportsSampleCount: does.
MSAA = os.environ.get("MSAA") == "1"
MSAA_JOBS = ["com.apple.backboardd.plist", "com.apple.SpringBoard.plist"]
# JOB_ENV="a.plist:KEY=VALUE b.plist:KEY=VALUE" adds one environment variable per item to a job, in
# its plist and in the launchd cache. The ones in use: OS_ACTIVITY_DT_MODE=YES sends a job's os_log
# to stderr and so to the console (backboardd, iconservicesagent and chronod have it already);
# ANNIBALE_SYNC_DRAWS=1 makes the driver wait after every draw and name the one the GPU did not
# finish (annibalemetal_diag.inc); FD_MESA_DEBUG is freedreno's own debug switch.
JOB_ENV = []
for item in os.environ.get("JOB_ENV", "").split():
    job_name, _, setting = item.partition(":")
    key, _, value = setting.partition("=")
    if not job_name.endswith(".plist") or not key:
        raise SystemExit(f"JOB_ENV item {item!r} is not NAME.plist:KEY=VALUE")
    JOB_ENV.append((job_name, key, value.replace("~", " ")))


# The wallpaper and the widgets are drawn by two services this boot does not start, and each
# lookup for them fails: SpringBoard and iconservicesagent ask for
# com.apple.posterboardservices.services, which is the wallpaper, and the home screen's widget
# stays on "Waiting…" because nothing hosts a widget extension. The plists are the real ones:
# chronod's from the 2026-10-25 QEMU image, PosterBoard's from
# System/Library/LaunchAngels/com.apple.PosterBoard.plist with one change -- the real one marks
# its service _ExperimentalNonLaunching so that RunningBoard, not launchd, starts the angel, and
# nothing here asks RunningBoard for an angel scene.
EXTRA_JOBS = ["com.apple.chronod.plist", "com.apple.PosterBoard.plist",
              "com.apple.replicatord.plist", "com.apple.mobile.installd.plist",
              "com.apple.biomed.plist", "com.apple.ReportCrash.plist", "com.apple.linkd.plist",
              "com.apple.contextstored.plist", "com.apple.dasd.plist",
              "com.apple.appprotectiond.plist",
              *([package_touchid.JOB] if package_touchid.ENABLED else []), ORIENTD_JOB, package_control.JOB, package_control.IRISIN_JOB, package_video.JPEGD_JOB, REMOTED_JOB]
# Keep Apple's on-demand MachService/ExceptionServer triggers without forcing RunAtLoad (biomed,
# ReportCrash, linkd, contextstored, dasd, appprotectiond, biometrickitd.mesa); com.apple.biomesyncd is omitted.
ON_DEMAND_JOBS = {"com.apple.biomed.plist", "com.apple.ReportCrash.plist", "com.apple.linkd.plist",
                  "com.apple.contextstored.plist", "com.apple.dasd.plist",
                  "com.apple.appprotectiond.plist", package_touchid.JOB, package_control.IRISIN_JOB, REMOTED_JOB}
# installd's stock plist specifies _installd, which is absent in the boot skeleton; run as root so
# LaunchServices and pluginkit can resolve application and widget extension records.
JOB_USERS = {"com.apple.mobile.installd.plist": "root"}
# Delay chronod's first start until after LaunchServices/pluginkit finish registering extensions.
LATE_JOBS = {"com.apple.chronod.plist": {"StartInterval": 120}}
JOBS_DIR = HERE / "jobs"
# REST=1 (default) registers remaining iOS 26 LaunchDaemons/LaunchAngels on demand (mkjobs.py --rest)
# so clients do not spin reconnecting to unregistered Mach services.
REST = os.environ.get("REST", "1") == "1"
REST_DIR = OUT / "rest-jobs"
# Allow com.apple.dmd (prevents Catalyst tight reconnects) and audio/bluetooth jobs when enabled;
# AnnibaleSMC terminates key enumeration so PerfPowerServices can maintain CurrentPowerlog.PLSQL.
AUDIO = os.environ.get("AUDIO", "1") == "1"
AUDIO_SOURCES = ["userland/src/services/audio_plugin.c"]
AUDIO_FLAGS = ["-Os", "-Wall", "-Wextra", "-bundle", "-framework", "CoreFoundation"]
AUDIO_PLUGIN = "/lib/AnnibaleAudio.driver/AnnibaleAudio"
# BLUETOOTH=1 (on by default when BT_FW carries the WCN7850 firmware, or when REST_ALLOW names bluetooth)
# builds userland/src/services/bluetool.c into /bin/bluetool, points com.apple.BlueTool at it, lets the bluetooth
# jobs through mkjobs.py's DENY, sets the H4 transport, and patches bluetoothd's off-state startup.
BLUETOOTH = (os.environ.get("BLUETOOTH", "1" if BT_FW else "0") == "1" or "bluetooth" in os.environ.get("REST_ALLOW", "").split())
BLUETOOL_SOURCES = ["userland/src/services/bluetool.c"]
BLUETOOL_FLAGS = ["-Os", "-Wall", "-Wextra", "-Werror", "-fblocks"]
REST_TRIAL = (os.environ.get("REST_ALLOW", "").split() + (["audio"] if AUDIO else []) + (["bluetooth"] if BLUETOOTH else []))
REST_ALLOW = ["com.apple.dmd"] + REST_TRIAL
REST_DENY = ["com.apple.syncdefaultsd"]
# THERMALMONITORD=1 (default off, P10 T2b) passes com.apple.thermalmonitord explicitly to mkjobs.py --rest
# so stock KeepAlive.SuccessfulExit=false, LaunchEvents, and MachServices stay intact while DENY stays unchanged.
THERMALMONITORD = os.environ.get("THERMALMONITORD", "0") == "1"
# BB_PATCH_COMM_CENTER stages the mkcommcenter.py copy of the stock CommCenter at lib/CommCenter and points both
# com.apple.CommCenter jobs at it in add_rest_jobs. Default on (device-verified 2026-12-12); BB_PATCH_COMM_CENTER=0 keeps the stock binary.
BB_PATCH_COMM_CENTER = os.environ.get("BB_PATCH_COMM_CENTER", "1") == "1"
COMM_CENTER_SOURCE = WORKSPACE / "ios26/rootfs/System/Library/Frameworks/CoreTelephony.framework/Support/CommCenter"
SDK = ["/usr/bin/xcrun", "-sdk", "iphoneos", "clang", "-arch", "arm64e", "-miphoneos-version-min=26.0",
       "-Iuserland/src/boot", "-Iuserland/src/inject", "-Iuserland/src/gfx", "-Iuserland/src/services", "-Iuserland/src/apps", "-Iuserland/src/tests"]

# SHIM_FLAGS are build.sh's flags for the same library.
SHIM_SOURCES = ["userland/src/inject/sb_metal_experiment.m"]
SHIM_FLAGS = ["-Os", "-Wall", "-Wextra", "-Werror", "-framework", "Foundation", "-framework", "Metal",
              "-framework", "UIKit", "-framework", "IOKit"]
# The iOS 26 driver's sources live in the kernel checkout under tools/userland-driver/, not under
# userland/src/: that tree is excluded by the checkout's .gitignore, so a print added there has no
# rebuildable origin. The library this pack ships is built from exactly these files, and the build
# is reproducible: 241,488 bytes, sha256 9d66dd36… from clang 21.0.0 and SDK 27.1, provided the
# output keeps the name libannibalemetal.dylib -- the adhoc signature's identifier is
# <filename>-<UUID>, so any other output name yields a different whole-file hash with the same
# __text and LC_UUID. Steps are in docs/analysis/2026-10-28-arm64e-userland-build-path.md §1.1.
DRIVER_SOURCES = ["tools/userland-driver/annibalemetal.m",
                  "tools/userland-driver/annibaledrawable.m"]
DRIVER_FLAGS = ["-O1", "-framework", "Foundation", "-framework", "IOKit", "-framework", "Metal"]
# Everything the two driver sources include. The manifest used to name only annibalemetal_blit.inc, and
# when the shipped 827045e4… had to be traced to a commit the file that differed was
# annibalemetal_commandbuffer.inc, which no manifest recorded: the .m hashes matched and the product
# hash did not, so the search could only end by rebuilding from candidate trees. The driver writes quoted
# project includes relative to the including file, so the complete input set can be computed from the
# sources themselves.
def driver_include_closure():
    quoted = re.compile(r'^\s*#\s*include\s+"([^"]+)"')
    pending = list(DRIVER_SOURCES)
    seen = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        path = SRC_ROOT / name
        if not path.is_file():
            raise SystemExit(f"driver input {name} is missing")
        for line in path.read_text(errors="replace").splitlines():
            match = quoted.match(line)
            if not match:
                continue
            child = os.path.normpath(os.path.join(os.path.dirname(name), match.group(1)))
            if os.path.isabs(child) or child.startswith("../") or not (SRC_ROOT / child).is_file():
                raise SystemExit(f"{name} includes {match.group(1)}, which is not a relative project file")
            pending.append(child)
    return sorted(seen - set(DRIVER_SOURCES))


DRIVER_INCLUDES = driver_include_closure()

# SpringBoard's 23G90 adaptations: the local activation state, the software icon selection, the
# lock screen dismissal after boot (com.annibale.unlock dismisses it again) and the frame rate readback
# with its boot-arg switches (inject_sb26_rate.c: dl_max, dl_log, ax_rt, ax_rm). The pack builds it
# from the current source and injects it; without it the iOS 26 lock screen stays up. The same
# library is injected into PosterBoard, where only inject_posterboard.c's constructor acts: it logs
# the errors behind the data store PosterBoard cannot create, which is why the wallpaper is empty.
SB26_SOURCES = ["userland/src/inject/inject_sb26.c", "userland/src/inject/inject_sb26_layers.c",
                "userland/src/inject/inject_sb26_rate.c", "userland/src/inject/inject_sb26_fod.c", "userland/src/inject/inject_posterboard.c"]
SB26_FLAGS = ["-Os", "-Wall", "-Wextra", "-Werror", "-framework", "CoreFoundation", "-framework", "Metal",
              "-lMobileGestalt"]
AX_SOURCES = ["userland/src/inject/ax.m"]
STATUSBAR_SOURCES = ["userland/src/inject/statusbar26.m"]
AX_FLAGS = ["-Os", "-Wall", "-Wextra", "-Werror", "-framework", "UIKit", "-framework", "Foundation", "-framework", "CoreGraphics"]
STATUSBAR_FLAGS = AX_FLAGS
MESCAL_SOURCES = ["userland/src/inject/inject_mescal.m", "userland/src/inject/mescal_patch.c",
                  "userland/src/inject/mescal_sapd.c"]
MESCAL_HEADERS = ["userland/src/inject/mescal_patch.h", "userland/src/inject/mescal_sapd.h"]
MESCAL_FLAGS = ["-O1", "-Wall", "-Wextra", "-Werror", "-fno-objc-arc", "-framework", "Foundation"]
SAPD_INPUTS = ["userland/src/sapd/main.go", "userland/src/sapd/build.sh",
               "userland/src/sapd/sapd.entitlements"]
USERLAND_SOURCES = ["userland/src/inject/inject.c"]
USERLAND_FLAGS = ["-O1", "-framework", "CoreFoundation", "-framework", "IOKit"]
MEDIA_FLAGS = ["-O2", "-framework", "CoreFoundation", "-framework", "CoreMedia", "-framework", "CoreVideo",
               "-framework", "IOSurface", "-lMobileGestalt"]
BUNDLE_FLAGS = ["-bundle", *DRIVER_FLAGS]
VDEC_TEST_SOURCES = ["userland/src/tests/video_decode_test.m"]
VDEC_TEST_FLAGS = ["-O1", "-fobjc-arc", "-Wall", "-Wextra", "-Werror", "-framework", "Foundation",
                   "-framework", "AVFoundation", "-framework", "CoreMedia", "-framework", "CoreVideo",
                   "-framework", "VideoToolbox"]
VPLAY_TEST_SOURCES = ["userland/src/tests/video_player_test.m"]
VPLAY_TEST_FLAGS = ["-O1", "-fobjc-arc", "-Wall", "-Wextra", "-Werror", "-framework", "Foundation",
                    "-framework", "AVFoundation", "-framework", "CoreMedia", "-framework", "CoreVideo"]
VCOMB_TEST_SOURCES = ["userland/src/tests/video_combined_test.m"]
VCOMB_TEST_FLAGS = ["-O1", "-Wall", "-Wextra", "-Werror", "-Wno-deprecated-declarations",
                    "-framework", "Foundation", "-framework", "Metal", "-framework", "CoreVideo",
                    "-framework", "IOSurface"]
REFLECTION_TEST_SOURCES = ["tools/userland-driver/metal_reflection_test.m"]
REFLECTION_TEST_FLAGS = ["-O1", "-Wall", "-Wextra", "-Werror", "-Wno-deprecated-declarations",
                         "-framework", "Foundation", "-framework", "Metal"]
APP_SOURCES = ["userland/src/inject/inject_app.c"]
APP_FLAGS = ["-O1", "-fblocks"]

# make-payload.py defaults this to 3 while nearly every comparable round used 1, so a forgotten
# GPU_SPEED changes the GPU clock without changing the request. It is recorded here as well as in the
# round manifest, and a note that names a different speed stops the pack.
GPU_SPEED = int(os.environ.get("GPU_SPEED", "3"))
# ANNIBALE_DIAG=1 puts a diagnostic variable in the driver processes' environment. Diagnostic prints
# (the driver's load address today, anything else added for one investigation later) are behind it,
# so enabling one does not change the library. The manifest records whether this round carried them.
ANNIBALE_DIAG = os.environ.get("ANNIBALE_DIAG") == "1"
# JOBS_DROP="a.plist b.plist" packs without those jobs. A round changes one thing, and EXTRA_JOBS
# accumulates what earlier rounds proved: without a way to leave one out, adding the next job also
# changes the previous one's result. The names dropped are recorded in the manifest, so a round says
# what it did not carry as well as what it did.
JOBS_DROP = {n.strip() for n in os.environ.get("JOBS_DROP", "").split() if n.strip()}
missing_drop = JOBS_DROP - set(EXTRA_JOBS)
assert not missing_drop, f"JOBS_DROP names jobs that are not in EXTRA_JOBS: {sorted(missing_drop)}"

sys.path.insert(0, str(TOOLS))
from package_apfs import records, check_change   # noqa: E402


def dirty_sources():
    """What is uncommitted in the trees a pack is built from, as one git status per repository.

    The result goes into the pack record so a round states what it was built from. It does not stop
    the pack."""
    reports = []
    for name, command, cwd in (
            ("userland repository",
             ["git", "status", "--short"], REPO / "hackios-xnu-userland"),
            ("trollstore repository",
             ["git", "status", "--short"], REPO / "TrollStore"),
            ("kernel repository",
             ["git", "status", "--short"], WORKSPACE),
            ("top repository (packaging code)",
             ["git", "status", "--short", "--", "tools/k90auto"], REPO)):
        try:
            result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=60)
        except (OSError, subprocess.SubprocessError) as error:
            reports.append(f"{name}: could not be read ({error})")
            continue
        if result.returncode != 0:
            reports.append(f"{name}: could not be read ({result.stderr.strip() or result.returncode})")
            continue
        if result.stdout.strip():
            reports.append(f"{name}:\n{result.stdout.rstrip()}")
    return reports


def sha(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(8 * 1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


# Every library in this image is loaded by an arm64e process, and dyld refuses an arm64 slice in one
# by discarding it without a line: the processes then run with none of the library's work done, which
# reads as the library not being injected at all. 0x80000002 is ARM64E with the LIB64 bit, which is
# what build.sh's own gate (:885-922) requires of everything it stages.
ARM64E_WITH_LIB64 = 0x80000002


def cpusubtype(path):
    """The cpusubtype of a thin Mach-O, read from its header."""
    with Path(path).open("rb") as source:
        header = source.read(12)
    magic, _cputype, cpusubtype = struct.unpack("<Iii", header)
    assert magic in (0xFEEDFACF, 0xFEEDFACE), f"{path} is not a thin Mach-O (magic {magic:#x})"
    return cpusubtype & 0xFFFFFFFF


def build(sources, install_name, flags, out, dynamic=True):
    """One arm64e library (or one program, dynamic=False) from the current source, signed as build.sh signs one."""
    kind = ["-dynamiclib", "-install_name", install_name] if dynamic else []
    arc = [] if "-fobjc-arc" in flags else ["-fno-objc-arc"]
    command = SDK + flags + [*arc, *kind, *sources, "-lobjc", "-o", str(out)]
    with out.with_suffix(".build.log").open("w") as log:
        log.write(" ".join(command) + "\n")
        subprocess.run(command, stdout=log, stderr=log, check=True, cwd=SRC_ROOT)
    subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(out)], check=True)
    # Match the executable modes of the base image even under a private host umask.
    out.chmod(0o755)
    return command


def add_switch(root):
    """ANNIBALE_SB_METAL=1 for backboardd (and iconservicesagent with ICON_METAL=1), in the job
    plists and in the launchd cache. Returns backboardd's job."""
    cache_path = root / "xpc/launchd.plist"
    cache = plistlib.loads(cache_path.read_bytes())
    jobs = []
    targets = [(JOB, CACHE_KEY)] + ([(ICON_JOB, ICON_CACHE_KEY)] if ICON_METAL else [])
    for relative, key in targets:
        job_path = root / relative
        job = plistlib.loads(job_path.read_bytes())
        job.setdefault("EnvironmentVariables", {})["ANNIBALE_SB_METAL"] = "1"
        if relative == JOB:
            if DIRTY_REGIONS:
                job["EnvironmentVariables"].pop("CA_DISABLE_DIRTY_REGIONS", None)
            else:
                job["EnvironmentVariables"]["CA_DISABLE_DIRTY_REGIONS"] = "1"
        blob = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
        job_path.write_bytes(blob)
        assert plistlib.loads(blob) == job, "the job plist did not survive the round trip"
        cache["LaunchDaemons"][key] = job
        jobs.append(job)
    cache_path.write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))
    return jobs[0]


def add_diag(root, cache):
    """ANNIBALE_DIAG=1 for the two processes that load the driver, when ANNIBALE_DIAG=1 asks.

    Diagnostic prints sit behind this variable so a round can turn them on without a different
    library, and the manifest records whether the round carried them. Without the variable the driver
    prints none of them."""
    for name in MSAA_JOBS:
        job_path = root / "LaunchDaemons" / name
        job = plistlib.loads(job_path.read_bytes())

        job.setdefault("EnvironmentVariables", {})["ANNIBALE_DIAG"] = "1"
        blob = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
        job_path.write_bytes(blob)
        cache["LaunchDaemons"]["/System/Library/LaunchDaemons/" + name] = job
    (root / "xpc/launchd.plist").write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))
    return cache


def cache_key(name):
    """Keep native angels under LaunchAngels so launchd and RunningBoard classify them as angels."""
    rootfs = WORKSPACE / "ios26/rootfs/System/Library"
    if (rootfs / "LaunchAngels" / name).exists() and not (rootfs / "LaunchDaemons" / name).exists():
        return "/System/Library/LaunchAngels/" + name
    return "/System/Library/LaunchDaemons/" + name


def add_env(root, cache, settings):
    """Each (job, key, value) in the job's environment, in its plist and in the launchd cache."""
    for name, key, value in settings:
        job_path = root / "LaunchDaemons" / name
        job = plistlib.loads(job_path.read_bytes())
        job.setdefault("EnvironmentVariables", {})[key] = value
        job_path.write_bytes(plistlib.dumps(job, fmt=plistlib.FMT_BINARY))
        cache["LaunchDaemons"][cache_key(name)] = job
    (root / "xpc/launchd.plist").write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))
    return cache


def add_msaa(root):
    """ANNIBALE_MSAA=1 for the two processes that encode render passes, when MSAA=1 asks."""
    cache_path = root / "xpc/launchd.plist"
    cache = plistlib.loads(cache_path.read_bytes())

    for name in MSAA_JOBS:
        job_path = root / "LaunchDaemons" / name
        job = plistlib.loads(job_path.read_bytes())

        job.setdefault("EnvironmentVariables", {})["ANNIBALE_MSAA"] = "1"
        blob = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
        job_path.write_bytes(blob)
        cache["LaunchDaemons"][cache_key(name)] = job
    cache_path.write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))


def add_rest_jobs(root, cache):
    """REST=1: the jobs userland/mkjobs.py --rest makes that are not registered already."""
    if REST_DIR.exists():
        shutil.rmtree(REST_DIR)
    subprocess.run([sys.executable, str(WORKSPACE / "userland/mkjobs.py"), "--rest",
                    str(WORKSPACE / "ios26/rootfs"), str(REST_DIR),
                    *(["com.apple.thermalmonitord"] if THERMALMONITORD else [])],
                   check=True, stdout=subprocess.DEVNULL,
                   env=dict(os.environ, ALLOW=" ".join(REST_ALLOW)))
    jobs = cache["LaunchDaemons"]
    labels = {job["Label"] for job in jobs.values()}
    services = {name for job in jobs.values() for name in job.get("MachServices", {})}
    added = []
    for path in sorted(REST_DIR.glob("*.plist")):
        data = path.read_bytes()
        job = plistlib.loads(data)
        # CommCenter's two plists share one label and its Mach names, and launchd loads one of them
        # by the device tree's "baseband" node (_LimitLoadToDeviceTree / _LimitLoadFromDeviceTree):
        # a job whose condition is the complement of a registered job of its label goes in beside it.
        node_to, node_from = job.get("_LimitLoadToDeviceTree"), job.get("_LimitLoadFromDeviceTree")
        twin = any(other.get("Label") == job["Label"] and
                   ((node_to and other.get("_LimitLoadFromDeviceTree") == node_to) or
                    (node_from and other.get("_LimitLoadToDeviceTree") == node_from))
                   for other in jobs.values())
        shared = set() if twin else services & set(job["MachServices"])
        if shared and any(word in path.name for word in REST_TRIAL):
            # The system image's SpringBoard and duetexpertd jobs both list
            # com.apple.proactive.HomeScreenSuggestion.xpc, and a registered name keeps the whole
            # job out; a job on trial gives up the names another job holds and keeps the rest.
            for name in shared:
                del job["MachServices"][name]
            data = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
            shared = set()
        if ((job["Label"] in labels and not twin) or job["Label"] in REST_DENY or shared
                or (root / "LaunchDaemons" / path.name).exists()):
            continue
        if BLUETOOTH and path.name == "com.apple.BlueTool.plist":
            job["ProgramArguments"] = ["/annibale/bin/bluetool"]
            job.pop("Program", None)
            job["UserName"] = "root"
            data = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
        elif BLUETOOTH and path.name == "com.apple.bluetoothd.plist":
            job["ProgramArguments"] = ["/annibale/bin/bluetoothd"]
            job.pop("Program", None)
            job["KeepAlive"] = False
            job["RunAtLoad"] = True
            env = job.setdefault("EnvironmentVariables", {})
            env.setdefault("BT_HCI_TRANSPORT", "H4:POSIX")
            env.setdefault("BT_CHIP", "ACI BT")
            env.setdefault("OS_ACTIVITY_DT_MODE", "YES")
            data = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
        elif BB_PATCH_COMM_CENTER and path.name in ("com.apple.CommCenter.plist", "com.apple.CommCenter-noncellular.plist"):
            job["ProgramArguments"] = ["/annibale/lib/CommCenter"]
            job.pop("Program", None)
            data = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
        (root / "LaunchDaemons" / path.name).write_bytes(data)
        jobs[cache_key(path.name)] = job
        labels.add(job["Label"])
        services |= set(job["MachServices"])
        added.append(path.name)
    (root / "xpc/launchd.plist").write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))
    return cache, added


def added_job_paths(before):
    return {"/LaunchDaemons/" + name for name in EXTRA_JOBS if name not in JOBS_DROP} - set(before)


def add_extra_jobs(root):
    """The wallpaper, widget services and orientd, in the LaunchDaemons directory and the cache."""
    cache_path = root / "xpc/launchd.plist"
    cache = plistlib.loads(cache_path.read_bytes())
    for name in EXTRA_JOBS:
        if name in JOBS_DROP:
            continue
        job = plistlib.loads(((JOBS_DIR / name) if (JOBS_DIR / name).is_file() else SRC_ROOT / "userland" / name).read_bytes())
        # RunAtLoad for all: nothing else here asks for them early. KeepAlive off, so a service
        # that cannot run in this boot is seen dead once in the log rather than restarted for the
        # length of the run. The jobs in LATE_JOBS are the exception: their first start is put off
        # by StartInterval instead, so it lands after pluginkit has registered the extensions.
        if name not in ON_DEMAND_JOBS and name not in (ORIENTD_JOB, package_control.JOB):
            job["RunAtLoad"] = True
            job["KeepAlive"] = False
        user = JOB_USERS.get(name)
        if user is not None:
            job["UserName"] = user
            job.pop("GroupName", None)
        late = LATE_JOBS.get(name)
        if late is not None:
            job["RunAtLoad"] = False
            job.update(late)
        blob = plistlib.dumps(job, fmt=plistlib.FMT_BINARY)
        (root / "LaunchDaemons" / name).write_bytes(blob)
        cache["LaunchDaemons"][cache_key(name)] = job
    cache_path.write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))
    return cache


def main():
    userland_sub = USERLAND_DIR / "userland/src"
    kernel_userland = SRC_ROOT / "userland/src"
    if userland_sub.is_dir() and kernel_userland.is_dir():
        try:
            is_same = kernel_userland.samefile(userland_sub)
        except OSError:
            is_same = False
        if not is_same:
            diff_res = subprocess.run(["diff", "-rq", str(userland_sub), str(kernel_userland)],
                                      capture_output=True, text=True)
            assert diff_res.returncode == 0, (
                f"userland/src out of sync between hackios-xnu-userland and hackios-xnu-kernel:\n{diff_res.stdout}")
    dirty = dirty_sources()
    if dirty:
        print("工作树有未提交的改动，打包照常进行。改动清单写进 pack 记录的 worktree_status，"
              "这一轮由什么构成以那一份清单为准。")
    notes = os.environ.get("ROUND_NOTES", "")
    claimed = set(re.findall(r"(?:adreno8_speed|gpu_speed|GPU_SPEED|speed)\s*[=:]\s*(\d+)", notes))
    wrong = sorted(value for value in claimed if int(value) != GPU_SPEED)
    if wrong:
        raise SystemExit(
            f"round notes name GPU speed {', '.join(wrong)} but this pack runs adreno8_speed={GPU_SPEED} "
            f"(GPU_SPEED defaults to 3). Set GPU_SPEED to the value the round is meant to run, or fix "
            f"the note; a record that says one thing while the round runs another is what this check is for.")

    assert (BASE / "xpc/launchd.plist").is_file(), (
        f"{BASE} is not staged for iOS 26: run `IOS=../ios26 COMPILE_ONLY=1 bash build.sh` in "
        f"hackios-xnu-kernel/userland first")

    shim = OUT / "libannibale-sbmetal-experiment.dylib"
    driver = OUT / "libannibalemetal.dylib"
    driver_bundle = OUT / "AnnibaleMetal"
    air = OUT / "libannibaleair.dylib"
    sb26 = OUT / "libannibale-sb26.dylib"
    userland = OUT / "libannibale.dylib"
    media = OUT / "libannibale-media.dylib"
    vt = OUT / "libannibale-vt.dylib"
    h264h7 = OUT / "H264H7.videoencoder"
    vdec_test = OUT / "video_decode_test"
    vplay_test = OUT / "video_player_test"
    vcomb_test = OUT / "video_combined_test"
    reflection_test = OUT / "metal_reflection_test"
    app = OUT / "libannibale-app.dylib"
    input26 = OUT / "input26-obj/input26-service"
    annsh, orientd, settingsd, jpegd, remoted = (input26.with_name("annsh"), input26.with_name("orientd"),
                                        input26.with_name("annibale-settingsd"), input26.with_name(package_video.JPEGD_TARGET), input26.with_name("annibale-remoted"))
    package_video.assert_jpeg_header_parity(SRC_ROOT, USERLAND_DIR if USERLAND_DIR.is_dir() else SRC_ROOT)
    assert air.is_file(), (f"{air} is missing; tools/k90auto/build-air.py writes it and signs it, "
                           "and ninja alone does not")
    assert AIR_RECORD.is_file(), "AIR build record is missing; run tools/k90auto/build-air.py"
    record = json.loads(AIR_RECORD.read_text())
    got = sha(air)
    assert got == record["library_sha256"], (
        f"the AIR library here is {got[:16]}, but the last build-air.py run made "
        f"{record['library_sha256'][:16]}; run tools/k90auto/build-air.py")
    assert sha(SRC_ROOT / "tools/userland-driver/air_metal_reflection.h") == record.get(
        "tree_sha256:air_metal_reflection.h"), (
        "driver reflection ABI differs from the AIR build; run tools/k90auto/build-air.py")
    air_source = record.get("source_sha256:air_metal.c")
    # Record every copied source and build-tree digest for the library used by this image.
    air_sources = {key: value for key, value in record.items()
                   if str(key).startswith(("source_sha256:", "tree_sha256:"))}
    # The ninja build leaves the library unsigned, and dyld refuses it: the image then boots,
    # composits on the CPU and records plausible frame times with no GPU submission at all.
    signed = subprocess.run(["/usr/bin/codesign", "-dv", str(air)], capture_output=True, text=True)
    assert "Signature=adhoc" in signed.stderr, (
        f"{air} is not signed adhoc, and dyld will refuse it. The file to pack is "
        "out/ios26-resume/bbmetal-device/libannibaleair.dylib, which build-air.py signs with "
        "codesign --force --sign -; the copy ninja leaves under "
        "out/ios26-resume/mesa-arm64e/build/src/gallium/drivers/freedreno/ is unsigned by "
        "construction, so it can never pass this check. Run tools/k90auto/build-air.py")
    commands = {"shim": build(SHIM_SOURCES, "/annibale/lib/libannibale-sbmetal-experiment.dylib",
                              SHIM_FLAGS, shim),
                "driver": build(DRIVER_SOURCES, "/annibale/lib/libannibalemetal.dylib",
                                DRIVER_FLAGS, driver),
                "driver_bundle": build(DRIVER_SOURCES, "", BUNDLE_FLAGS, driver_bundle, dynamic=False),
                "sb26": build(SB26_SOURCES, "/annibale/lib/libannibale-sb26.dylib", SB26_FLAGS, sb26),
                "userland": build(USERLAND_SOURCES, "/annibale/lib/libannibale.dylib", USERLAND_FLAGS, userland),
                "media": build(package_video.MEDIA_SOURCES, "/annibale/lib/libannibale-media.dylib", MEDIA_FLAGS, media),
                "vt": package_video.build_vt(build, sha, vt),
                "h264h7": package_video.build_h264h7(build, sha, h264h7),
                "video_decode_test": build(VDEC_TEST_SOURCES, "", VDEC_TEST_FLAGS, vdec_test, dynamic=False),
                "video_player_test": build(VPLAY_TEST_SOURCES, "", VPLAY_TEST_FLAGS, vplay_test, dynamic=False),
                "video_combined_test": build(VCOMB_TEST_SOURCES, "", VCOMB_TEST_FLAGS, vcomb_test, dynamic=False),
                "metal_reflection_test": build(REFLECTION_TEST_SOURCES, "", REFLECTION_TEST_FLAGS, reflection_test, dynamic=False),
                "app": build(APP_SOURCES, "/annibale/lib/libannibale-app.dylib", APP_FLAGS, app)}
    encode_test = input26.with_name("video_encode_test")
    for target, binary in (("input26", input26), ("annsh", annsh), ("orientd", orientd), ("settingsd", settingsd), ("jpegd", jpegd), ("remoted", remoted), ("video_encode_test", encode_test)):
        commands[target] = [sys.executable, str(SRC_ROOT / "userland/compile_targets.py"),
                            "--obj-dir", str(binary.parent), "--target", binary.name]
        with (OUT / f"{target}.build.log").open("w") as log:
            subprocess.run(commands[target], stdout=log, stderr=log, check=True, cwd=SRC_ROOT)
        binary.chmod(0o755)
    control_ipa, commands["annibale_control"] = package_control.build_control_ipa(SRC_ROOT, input26.parent, OUT)
    for probe_config in LOG_PROBES:
        commands[probe_config.name] = build([probe_config.source], "/annibale/lib/" + probe_config.filename,
                                            probe_config.flags, OUT / probe_config.filename)
    audio = OUT / "AnnibaleAudio"
    if AUDIO:
        commands["audio"] = build(AUDIO_SOURCES, "", AUDIO_FLAGS, audio, dynamic=False)
    bluetool = OUT / "bluetool"
    if BLUETOOTH:
        commands["bluetool"] = build(BLUETOOL_SOURCES, "", BLUETOOL_FLAGS, bluetool, dynamic=False)
    bkdm1, fptool = OUT / "libBKDM1.dylib", OUT / "fptool"
    if package_touchid.ENABLED:
        bkdm1, fptool, fp_cmds = package_touchid.build_all(build, sha, SRC_ROOT, OUT)
        commands.update(fp_cmds)
    ax = OUT / "libannibale-ax.dylib"
    if AX_PROCESSES:
        commands["ax"] = build(AX_SOURCES, "/annibale/lib/libannibale-ax.dylib", AX_FLAGS, ax)
    statusbar = OUT / "libannibale-statusbar.dylib"
    if STATUSBAR_PROCESSES:
        commands["statusbar"] = build(STATUSBAR_SOURCES, "/annibale/lib/libannibale-statusbar.dylib",
                                      STATUSBAR_FLAGS, statusbar)
    mad = OUT / "libannibale-mad.dylib"
    if MAD:
        commands["mad"] = build(MAD_SOURCES, "/annibale/lib/libannibale-mad.dylib", MAD_FLAGS, mad)
    hwinfo = OUT / "libannibale-hwinfo.dylib"
    if HWINFO:
        commands["hwinfo"] = build(HWINFO_SOURCES, "/annibale/lib/libannibale-hwinfo.dylib", HWINFO_FLAGS, hwinfo)
    mescal = OUT / "libannibale-mescal.dylib"
    sapd_sha = None
    if MESCAL:
        commands["mescal"] = build(MESCAL_SOURCES, "/annibale/lib/libannibale-mescal.dylib",
                                   MESCAL_FLAGS, mescal)
        flashboot = SRC_ROOT / "userland/flashboot.apfs"
        assert flashboot.is_file(), f"{flashboot} is missing; build with FLASHBOOT=1 FLASHBOOT_ONLY=1 CRYPTEXES=flash"
        fb_meta, fb_bodies = records(flashboot)
        assert "/bin/sapd" in fb_meta, (
            f"{flashboot} has no /bin/sapd; rebuild it with FLASHBOOT=1 FLASHBOOT_ONLY=1 CRYPTEXES=flash bash build.sh")
        assert str(Path.home()).encode() not in fb_bodies["/bin/sapd"], "flashboot /bin/sapd carries host home directory path"
        sapd_sha = fb_meta["/bin/sapd"]["sha256"]
    probe = OUT / "lsprobe"
    if PROBE:
        commands["probe"] = build(PROBE_SOURCES, "", PROBE_FLAGS, probe, dynamic=False)
    sources = {name: sha(SRC_ROOT / name)
               for name in [*SHIM_SOURCES, *DRIVER_SOURCES, *DRIVER_INCLUDES, *SB26_SOURCES,
                            *(p.source for p in LOG_PROBES), *(h for p in LOG_PROBES for h in p.includes),
                            *(AX_SOURCES if AX_PROCESSES else []),
                            *(STATUSBAR_SOURCES if STATUSBAR_PROCESSES else []),
                            *(MESCAL_SOURCES + MESCAL_HEADERS + SAPD_INPUTS if MESCAL else []),
                            *(AUDIO_SOURCES + ["userland/src/services/audio_plugin_actuator.inc", "userland/src/services/audio_plugin_controls.inc"] if AUDIO else []),
                            *(BLUETOOL_SOURCES if BLUETOOTH else []), *(["userland/mkcommcenter.py"] if BB_PATCH_COMM_CENTER else []),
                            *(package_touchid.BKDM1_SOURCES + package_touchid.FPTOOL_SOURCES + package_touchid.HEADERS if package_touchid.ENABLED else []),
                            *(MAD_SOURCES if MAD else []),
                            *(HWINFO_SOURCES if HWINFO else []),
                            "userland/src/inject/inject_sb26_airdrop.inc",
                            "userland/src/inject/inject_sb26_loc.inc", "userland/src/inject/inject_sb26_layers_extra.inc",
                            "userland/src/inject/sb_metal_registration_sequence.inc",
                            "userland/src/inject/sb_metal_compression_policy.inc",
                            *package_video.MEDIA_INPUTS,
                            "userland/compile_targets.py", "userland/src/apps/annsh.c", "userland/src/apps/orientd.c", "userland/com.annibale.orientd.plist", "userland/src/apps/annibale_remoted.c", "userland/src/apps/annibale_remoted_proto.h", "userland/com.annibale.remoted.plist", *package_control.SOURCES, *package_video.JPEGD_INPUTS, "userland/src/tests/video_encode_test.m",
                            "userland/src/services/input26_service.c",
                            "userland/src/services/annibale_input.h", "userland/src/services/input26_touch.inc",
                            "userland/src/services/input26_ext_hid.c", "userland/src/services/input26_ext_hid.h",
                            "userland/src/services/annibale_ext_hid.h", "userland/src/services/annibale_ext_hid_ios.h",
                            "userland/src/services/input26_pedometer.inc",
                            "userland/src/services/input26_service.entitlements",
                            "userland/src/inject/inject_app.c",
                            "userland/src/inject/inject_app_network.inc",
                            "userland/src/tests/torch_test.c",
                            "userland/src/tests/sound_test.c",
                            "userland/src/tests/record_test.c",
                            *package_video.CODEC_INPUTS, package_video.JPEG_KERNEL_HEADER, *([] if package_video.ARCHIVE else [package_video.IRIS_HEADER]),
                            *VDEC_TEST_SOURCES,
                            *VPLAY_TEST_SOURCES, *VCOMB_TEST_SOURCES,
                            *REFLECTION_TEST_SOURCES, "tools/mesa/air/air_metal.c", "tools/mesa/air/air_to_nir.c",
                            "tools/mesa/air/air_metal_yuv.h", "tools/mesa/air/air_metal_yuv.inc",
                            *(PROBE_SOURCES if PROBE else [])]}
    # The probe goes first, not last. init runs a job file one line at a time and waits for each, so a
    # probe line appended after a few minutes of gestures only starts when the gestures are over: on
    # 2026-10-28 the two lsprobe lines sat behind 500 s of drags and never ran, while the same lines at
    # the top of the file run from the first second of the round.
    jobs_source_bytes = JOBS_SOURCE.read_bytes()
    jobs = (MESCAL_JOB_LINE.encode() if MESCAL else b"") + (PROBE_LINE.encode() if PROBE else b"") + jobs_source_bytes

    # The untouched base as an image, built the way root.apfs is below: what the comparison at the
    # end measures against.
    base_image = OUT / "base.apfs"
    with (OUT / "base-build.log").open("w") as log:
        subprocess.run([sys.executable, str(TOOLS / "mkapfs.py"), "-z", "--plain", "fw",
                        "-o", str(base_image), "annibale=" + str(BASE)],
                       stdout=log, stderr=log, check=True, cwd=WORKSPACE)
    before, _ = records(base_image)
    protected = {str(base_image): sha(base_image)}

    dest = OUT / "root"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(BASE, dest, symlinks=True)
    # The base root is a build product, and a line added to userland/build.sh does not reach a pack
    # until build.sh is run again: on 2026-10-28 the two directories added to the data volume template
    # were still missing from the packed etc/var.skel, and the round that was meant to test them ran
    # without them. var.skel.extra is the one place those lines are written down; build.sh appends it
    # when it builds the skeleton, and this step appends whatever the base root is too old to have.
    skeleton = dest / "etc/var.skel"
    raw_wanted = [line for line in (WORKSPACE / "userland/var.skel.extra").read_text().splitlines()
                  if line and not line.startswith("#")] + (WIFI_CONTROL_LINES if WIFI_FW else [])
    present = skeleton.read_text()
    template_dirs = {line.split("\t")[-1] for line in present.splitlines() if line.startswith("d\t")}
    seen_dirs = set()
    wanted = []
    for line in raw_wanted:
        if line.startswith("d\t"):
            d = line.split("\t")[-1]
            if d in template_dirs or d in seen_dirs:
                continue
            seen_dirs.add(d)
        wanted.append(line)
    appended = [line for line in wanted if line + "\n" not in present]
    # init stops at the first directory it cannot create, so a path the template already has (with
    # another owner or mode) leaves every later line undone and skips the logd markers (bo60).
    repeated = [line for line in appended if line.startswith("d\t") and line.split("\t")[-1] in template_dirs]
    assert not repeated, f"userland/var.skel.extra repeats directories of the template: {repeated}"
    if appended:
        with skeleton.open("a") as out:
            out.write("".join(line + "\n" for line in appended))
    stale = [line for line in appended if line not in WIFI_CONTROL_LINES]
    if stale:
        print(f"etc/var.skel in the base root is older than userland/var.skel.extra: added "
              f"{len(stale)} line(s); rerun userland/build.sh to rebuild the base root")
    # The count of lines added is a middle quantity: it says what this step did, not what the image
    # carries. These two names are what a round is measured on, so the pack fails when either is
    # missing from the packed skeleton, whoever broke it and however.
    for required in ("/private/var/mobile/Library/MobileInstallation",
                     "/private/var/mobile/Library/SpringBoard"):
        assert required in skeleton.read_text(), (
            f"the packed etc/var.skel has no line for {required}: init will not create that "
            f"directory and the round cannot test anything that needs it")
    shutil.copy2(shim, dest / "lib/libannibale-sbmetal-experiment.dylib")
    shutil.copy2(driver, dest / "lib/libannibalemetal.dylib")
    (dest / "lib/AnnibaleMetal.bundle").mkdir(exist_ok=True)
    shutil.copy2(driver_bundle, dest / "lib/AnnibaleMetal.bundle/AnnibaleMetal")
    # What lands in the image has to be the library that was just built: on 2026-10-29 a pack left
    # 9d66dd36… in the root while the staging copy was d296b5a4…, and nothing noticed.
    assert sha(dest / "lib/libannibalemetal.dylib") == sha(driver), \
        "the driver in the image is not the one this pack built"
    shutil.copy2(air, dest / "lib/libannibaleair.dylib")
    shutil.copy2(sb26, dest / "lib/libannibale-sb26.dylib")
    for probe_config in LOG_PROBES:
        shutil.copy2(OUT / probe_config.filename, dest / "lib" / probe_config.filename)
    if AX_PROCESSES:
        shutil.copy2(ax, dest / "lib/libannibale-ax.dylib")
    if STATUSBAR_PROCESSES:
        shutil.copy2(statusbar, dest / "lib/libannibale-statusbar.dylib")
    if MAD:
        shutil.copy2(mad, dest / "lib/libannibale-mad.dylib")
    if HWINFO:
        shutil.copy2(hwinfo, dest / "lib/libannibale-hwinfo.dylib")
    if MESCAL:
        shutil.copy2(mescal, dest / "lib/libannibale-mescal.dylib")
    if AUDIO:
        shutil.copy2(audio, dest / AUDIO_PLUGIN.lstrip("/"))
    if BLUETOOTH:
        shutil.copy2(bluetool, dest / "bin/bluetool")
        package_bluetooth.patch_bluetoothd(WORKSPACE / "ios26/rootfs/usr/sbin/bluetoothd", dest / "bin/bluetoothd")
    if package_touchid.ENABLED:
        shutil.copy2(bkdm1, dest / "lib/libBKDM1.dylib")
        shutil.copy2(fptool, dest / "bin/fptool")
    if BB_PATCH_COMM_CENTER:
        with (OUT / "mkcommcenter.log").open("w") as log:
            subprocess.run([sys.executable, str(SRC_ROOT / "userland/mkcommcenter.py"), str(COMM_CENTER_SOURCE), str(OUT / "CommCenter.bbpatched")], stdout=log, stderr=log, check=True, cwd=SRC_ROOT)
        shutil.copy2(OUT / "CommCenter.bbpatched", dest / "lib/CommCenter")
    shutil.copy2(userland, dest / "lib/libannibale.dylib")
    shutil.copy2(media, dest / "lib/libannibale-media.dylib")
    shutil.copy2(vt, dest / "lib/libannibale-vt.dylib")
    package_video.stage_h264h7(h264h7, dest)
    package_control.stage_control_ipa(control_ipa, dest)
    for src, rel in ((vdec_test, "bin/video_decode_test"), (vplay_test, "bin/video_player_test"), (vcomb_test, "bin/video_combined_test")):
        shutil.copy2(src, dest / rel)
    test_media = os.environ.get("AV_TEST") == "1"
    if test_media:
        shutil.copy2(SRC_ROOT / "out/av-test-4s.mp4", dest / "share/av-test-4s.mp4")
    elif (dest / "share/av-test-4s.mp4").exists():
        raise SystemExit("rebuild userland/root without AV_TEST=1 to remove the test movie")
    shutil.copy2(reflection_test, dest / "bin/metal_reflection_test")
    shutil.copy2(app, dest / "lib/libannibale-app.dylib")
    for binary in (input26, annsh, orientd, settingsd, jpegd, remoted, encode_test):
        shutil.copy2(binary, dest / "bin" / binary.name)
    assert sha(dest / "lib/libannibale.dylib") == sha(userland), \
        "libannibale.dylib in the image is not the one this pack built"
    assert cpusubtype(dest / "lib/libannibale.dylib") == ARM64E_WITH_LIB64, (
        f"libannibale.dylib is cpusubtype {cpusubtype(dest / 'lib/libannibale.dylib'):#x}, and this "
        "image's processes are arm64e: rebuild it with -arch arm64e and an iOS 26 SDK, as build.sh "
        "does for its other libraries, then sign it")
    for dylib_file in sorted((dest / "lib").glob("*.dylib")):
        sig = subprocess.run(["/usr/bin/codesign", "-dv", str(dylib_file)], capture_output=True, text=True)
        assert "Signature=adhoc" in sig.stderr, f"{dylib_file} is not adhoc signed: {sig.stderr}"
    for check_dir in (dest / "sbin", dest / "bin"):
        if check_dir.is_dir():
            for exe_file in sorted(check_dir.iterdir()):
                if exe_file.is_file() and not exe_file.is_symlink():
                    sig = subprocess.run(["/usr/bin/codesign", "-dv", str(exe_file)], capture_output=True, text=True)
                    if "not signed at all" in sig.stderr:
                        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", str(exe_file)], check=True)
    for program in EXTRA_PROGRAMS:
        if program.name in {input26.name, annsh.name}:
            raise SystemExit(f"{program.name} is built by the packer; remove it from PAYLOAD_PROGRAMS")
        assert program.is_file(), f"{program} is named in PAYLOAD_PROGRAMS and is not a file"
        shutil.copy2(program, dest / "bin" / program.name)
    for required_bin in ("bin/annsh", "bin/trollstorehelper"):
        assert (dest / required_bin).is_file(), f"missing /{required_bin} in packed root; run userland/build.sh"
    # /annibale programs must be present in the helper image before its jobs are packaged.
    for plist_path in sorted((dest / "LaunchDaemons").glob("*.plist")):
        plist_data = plistlib.loads(plist_path.read_bytes())
        program = (plist_data.get("ProgramArguments") or [plist_data.get("Program")])[0]
        # Programs under /usr, /bin and /System come from the system volume. mkjobs.py checks
        # their source files while generating jobs; this loop checks the helper image's files.
        if not program or not program.startswith("/annibale/"):
            continue
        # this image is what mounts at /annibale, so /annibale/sbin/init is dest/sbin/init here
        relative = program[len("/annibale"):] if program.startswith("/annibale/") else program
        assert (dest / relative.lstrip("/")).exists(), (
            f"{plist_path.name} runs {program}, which is missing from the helper image")
    held = set()
    for text in [air.read_bytes()]:
        held = set(t for t in AIR_REQUIRED if t.encode() in text)
    missing = [t for t in AIR_REQUIRED if t not in held]
    assert not missing, f"the AIR library does not hold {missing}; check build-air.py --check"
    for name, present in record.get("holds", {}).items():
        assert present or name not in AIR_REQUIRED, f"build-air.py recorded {name} as absent"
    assert len(INJECT.rstrip("\n ").encode()) < 4095, f"etc/inject.conf is {len(INJECT)} bytes, over 4094"
    (dest / "etc/inject.conf").write_text(INJECT)
    for ext_name, settings in EXT_ENV.items():
        (dest / "etc/env").mkdir(exist_ok=True)
        (dest / "etc/env" / ext_name).write_text("".join(s + "\n" for s in settings))
    if PROBE:
        shutil.copy2(probe, dest / "bin/lsprobe")
    if WIFI_FW or BT_FW or IRIS_FW:
        (dest / "fw").mkdir(exist_ok=True)
    for name in WIFI_FW_FILES if WIFI_FW else []:
        shutil.copy2(WIFI_FW_DIR / name, dest / "fw" / name)
    if WIFI_FW:
        (dest / "fw" / WIFI_CONTROL).write_bytes(WIFI_CONTROL_PLIST)
    for name in BT_FW_FILES:
        shutil.copy2(BT_FW_DIR / name, dest / "fw" / name)
    if IRIS_FW:
        shutil.copy2(IRIS_FW_DIR / IRIS_FW_FILE, dest / "fw" / IRIS_FW_FILE)
    # the desktop's own gesture script in place of build.sh's etc/rc.jobs: an acceptance run needs
    # the eight rounds the harness measures. The probe's line ends with "&": init runs the lines of rc.jobs
    # one after another and would otherwise hold the gestures for the probe's last offset.
    (dest / JOBS).write_bytes(jobs)
    job = add_switch(dest)
    if MSAA:
        add_msaa(dest)
    cache = add_extra_jobs(dest)
    cache, rest_added = add_rest_jobs(dest, cache) if REST else (cache, [])
    jetsam_staged = package_jetsam.stage_jetsam_properties(WORKSPACE / "ios26/rootfs", dest / "LaunchDaemons")
    if ANNIBALE_DIAG:
        cache = add_diag(dest, cache)
        # add_diag rewrote this job too; the assertion further down compares the packed plist with
        # what this variable holds, so it has to be read again rather than kept from add_switch.
        job = plistlib.loads((dest / JOB).read_bytes())
    if JOB_ENV:
        cache = add_env(dest, cache, JOB_ENV)
        job = plistlib.loads((dest / JOB).read_bytes())
    (dest / "xpc/launchd.plist").write_bytes(plistlib.dumps(cache, fmt=plistlib.FMT_BINARY))
    # What launchd will know this boot, names only: the cache is the authority (iOS 26 takes its jobs
    # from /System/Library/xpc/launchd.plist, not from the LaunchDaemons directory), so reading the
    # labels back out of it answers "which jobs did this round carry" without replaying EXTRA_JOBS,
    # ON_DEMAND_JOBS and JOBS_DROP in the reader's head.
    jobs_effective = sorted(Path(key).name for key in cache["LaunchDaemons"])

    with (OUT / "root-build.log").open("w") as log:
        subprocess.run([sys.executable, str(TOOLS / "mkapfs.py"), "-z", "--plain", "fw",
                        "-o", str(OUT / "root.apfs"), "annibale=" + str(dest)],
                       stdout=log, stderr=log, check=True, cwd=WORKSPACE)

    after, bodies = records(OUT / "root.apfs")
    # Verify bytes from the finished image, including the control app's package importer.
    for name, product in (("/lib/libannibale.dylib", userland), ("/lib/libannibale-vt.dylib", vt), (package_video.H264H7_PATH, h264h7),
                          ("/bin/video_encode_test", encode_test), ("/lib/libannibalemetal.dylib", driver),
                          ("/bin/input26-service", input26), ("/bin/annsh", annsh), ("/bin/orientd", orientd), ("/bin/annibale-settingsd", settingsd), ("/bin/annibale-jpegd", jpegd), ("/bin/annibale-remoted", remoted), (package_control.IPA_PATH, control_ipa),
                          (package_control.IMPORTER_PATH, OUT / package_control.IMPORTER),
                          (package_control.TWEAKS_PATH, OUT / package_control.TWEAKS_TARGET),
                          ("/lib/libannibale-app.dylib", app), ("/lib/libannibale-media.dylib", media),
                          *([("/lib/libannibale-mad.dylib", mad)] if MAD else ()),
                          *([("/lib/libannibale-hwinfo.dylib", hwinfo)] if HWINFO else ()),
                          *([("/lib/libBKDM1.dylib", bkdm1), ("/bin/fptool", fptool)] if package_touchid.ENABLED else ()),
                          *([("/lib/libannibale-mescal.dylib", mescal)] if MESCAL else ())):
        assert after[name]["sha256"] == sha(product), \
            f"{name} in root.apfs is not what this pack built"
    added = (added_job_paths(before)
             | ({"/bin/input26-service", "/bin/annsh", "/bin/orientd", "/bin/annibale-settingsd", "/bin/annibale-jpegd", "/bin/annibale-remoted", "/bin/video_encode_test"} - set(before)) | ({"/bin/lsprobe"} if PROBE and "/bin/lsprobe" not in before else set())
             | (package_control.IPA_PATHS - set(before))
             | ({"/bin/bluetool", "/bin/bluetoothd"} - set(before) if BLUETOOTH else set()) | ({"/lib/CommCenter"} - set(before) if BB_PATCH_COMM_CENTER else set())
             | ({"/lib/libBKDM1.dylib", "/bin/fptool"} - set(before) if package_touchid.ENABLED else set())
             | (({"/bin/video_decode_test", "/bin/video_player_test", "/bin/video_combined_test", "/bin/metal_reflection_test"} | ({"/share/av-test-4s.mp4"} if test_media else set())) - set(before))
             | ({"/fw"} - set(before) if (WIFI_FW or BT_FW or IRIS_FW) else set())
             | ({"/fw/" + name for name in [*WIFI_FW_FILES, WIFI_CONTROL]} - set(before) if WIFI_FW else set())
             | ({"/fw/" + name for name in BT_FW_FILES} - set(before))
             | ({"/fw/" + IRIS_FW_FILE} - set(before) if IRIS_FW else set())
             | {"/bin/" + program.name for program in EXTRA_PROGRAMS if "/bin/" + program.name not in before}
             | ({"/lib/" + p.filename for p in LOG_PROBES} - set(before))
             | ({"/lib/libannibale-ax.dylib"} if AX_PROCESSES else set()) | ({"/lib/libannibale-statusbar.dylib"} if STATUSBAR_PROCESSES else set())
             | ({"/lib/libannibale-mad.dylib"} if MAD else set())
             | ({"/lib/libannibale-hwinfo.dylib"} if HWINFO else set())
             | ({"/lib/libannibale-mescal.dylib"} if MESCAL else set())
             | ({"/lib/libannibale-vt.dylib"} | package_video.H264H7_PATHS) - set(before)
             | {"/LaunchDaemons/" + name for name in rest_added} | ({"/LaunchDaemons/" + name for name in jetsam_staged} - set(before))
             | ({"/etc/env"} | {"/etc/env/" + name for name in EXT_ENV} if EXT_ENV else set())
             # build.sh stages the AIR library only when build-air.py had already written it
             | ({"/lib/libannibaleair.dylib"} - set(before)))
    actual = set(after) - set(before)
    assert actual == added, f"unexpected files: {sorted(actual - added)}; missing files: {sorted(added - actual)}"
    assert set(before) - set(after) == set(), sorted(set(before) - set(after))
    changes = {n: {k: [before[n][k], after[n][k]] for k in before[n] if before[n][k] != after[n][k]}
               for n in before if before[n] != after[n]}
    for name in added:
        changes[name] = {"sha256": [None, after[name]["sha256"]]}
    expected = {"/lib/libannibale-sbmetal-experiment.dylib", "/lib/libannibalemetal.dylib",
                "/lib/AnnibaleMetal.bundle/AnnibaleMetal",
                "/lib/libannibaleair.dylib", "/lib/libannibale.dylib", "/lib/libannibale-sb26.dylib",
                "/lib/libannibale-media.dylib", "/lib/libannibale-vt.dylib", *package_video.H264H7_PATHS, "/lib/libannibale-app.dylib",
                "/bin/input26-service", "/bin/annsh", "/bin/orientd", "/bin/annibale-settingsd", "/bin/annibale-jpegd", "/bin/annibale-remoted", "/bin/video_encode_test", "/bin/video_decode_test", "/bin/video_player_test", "/bin/video_combined_test",
                "/bin/metal_reflection_test", *package_control.IPA_PATHS, *(["/share/av-test-4s.mp4"] if test_media else []),
                *("/lib/" + p.filename for p in LOG_PROBES),
                *(["/lib", "/lib/libannibale-ax.dylib"] if AX_PROCESSES else []), *(["/lib", "/lib/libannibale-statusbar.dylib"] if STATUSBAR_PROCESSES else []),
                *(["/lib", "/lib/libannibale-mad.dylib"] if MAD else []),
                *(["/lib", "/lib/libannibale-hwinfo.dylib"] if HWINFO else []),
                *(["/lib", "/lib/libannibale-mescal.dylib"] if MESCAL else []),
                *([AUDIO_PLUGIN] if AUDIO else []),
                *(["/bin/bluetool", "/bin/bluetoothd"] if BLUETOOTH else []), *(["/lib/CommCenter"] if BB_PATCH_COMM_CENTER else []),
                *(["/lib", "/lib/libBKDM1.dylib", "/bin", "/bin/fptool"] if package_touchid.ENABLED else []),
                "/etc/inject.conf",
                "/etc/rc.jobs", "/" + JOB, *(["/" + ICON_JOB] if ICON_METAL else []),
                "/xpc/launchd.plist", *["/bin/" + program.name for program in EXTRA_PROGRAMS],
                # Anything added under a directory changes that directory's own times, and records()
                # reports the directory alongside the file, so the parent of every added file belongs
                # in this set. /bin is the only one today: the extra jobs' directory is listed on the
                # next line with the same reason. A new file somewhere else needs its parent added
                # here or the comparison above fails on a directory nobody meant to change.
                *(["/bin"] if any(name.startswith("/bin/") for name in added) else []),
                *(["/lib"] if any(name.startswith("/lib/") for name in added) else []),
                *(["/etc", "/etc/env", *("/etc/env/" + name for name in EXT_ENV)] if EXT_ENV else []),
                *(["/bin/lsprobe"] if PROBE else []),
                *(["/fw", *("/fw/" + name for name in [*WIFI_FW_FILES, WIFI_CONTROL])] if WIFI_FW else []),
                *(["/fw", *("/fw/" + name for name in BT_FW_FILES)] if BT_FW else []),
                *(["/fw", "/fw/" + IRIS_FW_FILE] if IRIS_FW else []),
                # the two jobs below change this directory's own times as well
                "/LaunchDaemons", *["/LaunchDaemons/" + name for name in EXTRA_JOBS if name not in JOBS_DROP],
                *["/LaunchDaemons/" + name for name in rest_added], *["/LaunchDaemons/" + name for name in jetsam_staged],
                # the diagnostic switch rewrites the two jobs whose processes load the driver
                *(["/LaunchDaemons/" + name for name in MSAA_JOBS] if ANNIBALE_DIAG else []),
                *{"/LaunchDaemons/" + name for name, _, _ in JOB_ENV},
                # the skeleton is rewritten only when the base root is too old to carry a line that
                # userland/var.skel.extra names, or with WIFI_FW (WIFI_CONTROL_LINES); an empty
                # skeleton_appended means it was left alone
                *(["/etc/var.skel"] if appended else [])}
    # A file this pack installs can equal the base's copy (build.sh builds the shim and sb26 with the
    # same command), so the set is an upper bound; the checks below read back what has to be there.
    assert set(changes) <= expected, f"unexpected changes: {sorted(set(changes) - expected)}"
    for name, diff in changes.items():
        check_change(name, diff, before.get(name), after[name])

    assert bodies["/etc/inject.conf"].decode() == INJECT
    assert bodies["/etc/rc.jobs"] == jobs
    assert plistlib.loads(bodies["/" + JOB]) == job
    cache = plistlib.loads(bodies["/xpc/launchd.plist"])
    package_jetsam.verify_jetsam_properties_staged(after, cache, jetsam_staged)
    assert cache["LaunchDaemons"][CACHE_KEY] == job, "the launchd cache and the job plist disagree"
    assert job["EnvironmentVariables"]["ANNIBALE_SB_METAL"] == "1"
    if ICON_METAL:
        icon_job = plistlib.loads(bodies["/" + ICON_JOB])
        assert cache["LaunchDaemons"][ICON_CACHE_KEY] == icon_job, "iconservicesagent: cache and plist disagree"
        assert icon_job["EnvironmentVariables"]["ANNIBALE_SB_METAL"] == "1"
    for name in EXTRA_JOBS:
        if name in JOBS_DROP:
            continue
        extra = plistlib.loads(bodies["/LaunchDaemons/" + name])
        if name in ON_DEMAND_JOBS:
            assert "RunAtLoad" not in extra and extra.get("EnablePressuredExit", False) is (name not in (package_touchid.JOB, package_control.IRISIN_JOB, REMOTED_JOB)), name
            assert extra.get("MachServices") or extra.get("Sockets"), name
            assert cache["LaunchDaemons"][cache_key(name)] == extra, name
            continue
        assert extra["KeepAlive"] is (name in (ORIENTD_JOB, package_control.JOB)), name
        if name in LATE_JOBS:
            assert extra["RunAtLoad"] is False and extra["StartInterval"] == 120, name
        else:
            assert extra["RunAtLoad"] is True, name
        assert cache["LaunchDaemons"][cache_key(name)] == extra, name
    for name, path in [("/lib/libannibale-sbmetal-experiment.dylib", shim),
                       ("/lib/libannibalemetal.dylib", driver),
                       ("/lib/libannibaleair.dylib", air),
                       *[("/bin/" + program.name, program) for program in EXTRA_PROGRAMS],
                       *([("/bin/lsprobe", probe)] if PROBE else [])]:
        assert hashlib.sha256(bodies[name]).hexdigest() == sha(path), name

    driver_sha, air_sha = sha(driver), sha(air)

    report = {
        "base": str(BASE.relative_to(SRC_ROOT)), "base_root_sha256": protected[str(base_image)],
        "driver_sha256": driver_sha, "air_sha256": air_sha, "shim_sha256": sha(shim),
        "air_source_sha256": air_source,
        "userland_sha256": sha(userland), "userland_bytes": userland.stat().st_size,
        "inject_source_sha256": sha(SRC_ROOT / "userland/src/inject/inject.c"),
        "air_sources": air_sources,
        # Every source this pack read, with its sha256: shim, driver, probe, AIR, and the kernel commit
        # is in `kernel` below. Without this section a round cannot be asked which code it ran.
        "sources": sources,
        "openh264_archive_sha256": package_video.ARCHIVE_SHA256 if package_video.ARCHIVE else None,
        "package_video_sha256": sha(package_video.__file__),
        "package_control_sha256": sha(package_control.__file__),
        "package_jetsam_sha256": sha(package_jetsam.__file__),
        "jobs_source": {"path": str(JOBS_SOURCE.relative_to(WORKSPACE))
                        if JOBS_SOURCE.is_relative_to(WORKSPACE) else str(JOBS_SOURCE),
                        "sha256": sha(JOBS_SOURCE),
                        "given": JOBS_SOURCE_GIVEN},
        "probe_sources": {name: sources[name] for name in PROBE_SOURCES if name in sources},
        "build_commands": commands, "source_sha256": sources,
        "inject_conf": INJECT.strip(),
        "package_script_sha256": sha(Path(__file__).resolve()),
        "app_dylib_sha256": after["/lib/libannibale-app.dylib"]["sha256"],
        "media_dylib_sha256": after["/lib/libannibale-media.dylib"]["sha256"],
        "vt_dylib_sha256": after["/lib/libannibale-vt.dylib"]["sha256"],
        "h264h7_sha256": after[package_video.H264H7_PATH]["sha256"],
        "input26_sha256": after["/bin/input26-service"]["sha256"],
        "bootstrap_sha256": after[package_control.IMPORTER_PATH]["sha256"],
        "tweaks_dylib_sha256": after[package_control.TWEAKS_PATH]["sha256"],
        "annsh_sha256": after["/bin/annsh"]["sha256"], "orientd_sha256": after["/bin/orientd"]["sha256"], "settingsd_sha256": after["/bin/annibale-settingsd"]["sha256"], "jpegd_sha256": after["/bin/annibale-jpegd"]["sha256"], "remoted_sha256": after["/bin/annibale-remoted"]["sha256"], "control_ipa_sha256": sha(control_ipa),
        "inject_conf_sha256": after["/etc/inject.conf"]["sha256"],
        "jobs_sha256": hashlib.sha256(jobs).hexdigest(), "probe": PROBE,
        "skeleton_appended": appended, "jobs_dropped": sorted(JOBS_DROP), "job_env": [f"{n}:{k}={v}" for n, k, v in JOB_ENV],
        "ext_env": [f"{n}:{s}" for n, settings in EXT_ENV.items() for s in settings],
        "jobs_effective": jobs_effective, "jobs_effective_count": len(jobs_effective),
        "rest": REST, "rest_added_count": len(rest_added), "rest_allow": REST_ALLOW, "rest_deny": REST_DENY, "jetsam_properties": jetsam_staged,
        **({"thermalmonitord": True} if THERMALMONITORD else {}),
        "annibale_diag": ANNIBALE_DIAG, **({"bb_patch_comm_center": True} if BB_PATCH_COMM_CENTER else {}), **({"bb_inject": True} if os.environ.get("BB_INJECT", "1") == "1" else {}), **({"mescal": True, "mescal_dylib_sha256": after["/lib/libannibale-mescal.dylib"]["sha256"], "sapd_sha256": sapd_sha} if MESCAL else {}), **({"mad": True, "mad_dylib_sha256": after["/lib/libannibale-mad.dylib"]["sha256"]} if MAD else {}), **({"hwinfo": True, "hwinfo_dylib_sha256": after["/lib/libannibale-hwinfo.dylib"]["sha256"]} if HWINFO else {}),
        "wifi_fw": {name: sha(WIFI_FW_DIR / name) for name in WIFI_FW_FILES}
                   if WIFI_FW else None,
        "bt_fw": {name: sha(BT_FW_DIR / name) for name in BT_FW_FILES} if BT_FW else None,
        "changes": changes,
        "dirty_worktree": bool(dirty), "worktree_status": dirty,
        # A round can change more than the one variable its request names. Anything passed here is
        # carried into the archive so the round is read as what it actually ran.
        "round_notes": [note.strip() for note in os.environ.get("ROUND_NOTES", "").split(";") if note.strip()],
        "gpu_speed": GPU_SPEED, "dirty_regions": DIRTY_REGIONS,
        "root_sha256": sha(OUT / "root.apfs"), "root_bytes": (OUT / "root.apfs").stat().st_size,
        "expected_runtime_log": ["annibalemetal[SpringBoard", "annibalemetal[backboardd",
                                 "sbmetal26: registration completed device=1",
                                 "MiniIOMobileFramebuffer:", "AnnibaleGPU: submission"],
        "must_not_appear": ["incompatible architecture", "unrecognized selector",
                            "OS_REASON_COREANIMATION", "nowhere for that store to go"],
        "protected_verified": protected,
    }
    # The manifest has to say which sources this pack read. quiet20 is unaccountable for exactly one
    # reason: its manifest carried no `sources` section, so nothing recorded whether the driver in the
    # image came from the tree that has the dealloc prints. A pack that cannot name its inputs is not
    # written at all, rather than left for somebody to reconstruct later.
    required = [*SHIM_SOURCES, *DRIVER_SOURCES, *DRIVER_INCLUDES,
                "userland/src/inject/inject_app_network.inc",
                "tools/mesa/air/air_metal.c", "tools/mesa/air/air_to_nir.c"]
    absent = [name for name in required if not report.get("sources", {}).get(name)]
    if not report.get("sources") or absent:
        raise SystemExit("the manifest would not record the build inputs, missing: "
                         + (", ".join(absent) if absent else "the whole sources section")
                         + f"\n(the kernel commit is {report.get('kernel', {}).get('commit', '?')})")
    (OUT / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in
                      ["base_root_sha256", "shim_sha256", "driver_sha256", "air_sha256",
                       "root_sha256", "root_bytes"]}, indent=2))


if __name__ == "__main__":
    main()
