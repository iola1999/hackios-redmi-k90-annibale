"""Injection configuration for the K90 root image packer."""

import os

from package_diagnostics import enabled_probes, extension_environment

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
# iconservicesagent renders the icons applications ask IconServices for. Without a Metal device it
# renders them in software, and IconRendering then refuses to serialize every one of them
# ("TextureIOError.usingSoftwareRenderer", 230 times in the ffma1 round): the General page of
# Settings showed grey squares. ICON_METAL=1, the default, gives it the same registration as
# backboardd; the GPU stop that kept it off in lock2cpu4 (2026-10-30) has not recurred since render47.
# ICON_METAL=0 leaves iconservicesagent in software.
ICON_METAL = os.environ.get("ICON_METAL", "1") == "1"
# The per-executable environment is read by inject_app.c or inject_posterboard.c.
EXT_ENV = extension_environment(os.environ)
# Fixed targets whose auth/store daemons need libannibale-tweaks.dylib before settingsd
# can rewrite kern.exec_inject at boot. The loader gates actual tweak loading at runtime.
TWEAK_DAEMONS = (
    "akd accountsd appleaccountd cdpd cloudd apsd ind identityservicesd familycircled "
    "mobileactivationd appstored installd amsaccountsd itunesstored amsengagementd storekitd "
    "jetpackassetd weatherd WeatherWidget"
).split()
INJECT = (
    "/annibale/lib/libannibale-sbmetal-experiment.dylib SpringBoard backboardd" +
    (" iconservicesagent" if ICON_METAL else "") +
    (" MercuryPosterExtension" if POSTER_METAL else "") + "\n" +
    ("/annibale/lib/libannibale.dylib backboardd\n" if TOUCH_LAT else "") +
    "/annibale/lib/libannibale-sb26.dylib SpringBoard PosterBoard MercuryPosterExtension WidgetRenderer_Default SharingUIService Preferences lsd wifid" + (" " + " ".join(SB26_EXTRA) if SB26_EXTRA else "") + "\n" +
    "/annibale/lib/libannibale-media.dylib cameracaptured mediaserverd deferredmediad\n"
    # Mirroring creates its compression session inside airplayd. Camera video recording encodes
    # inside cameracaptured. AVAssetWriter checks encoder availability in the caller and uses
    # mediaplaybackd for its remote writer; ReplayKit runs in replayd; VoiceMemos aligns AVGestalt
    # non-FOA microphone capability before RCSpatialAudioCaptureAvailable.
    "/annibale/lib/libannibale-vt.dylib videocodecd mediaserverd cameracaptured Camera com.apple.WebKit.GPU video_decode_test video_player_test airplayd mediaplaybackd replayd VoiceMemos\n" +
    "/annibale/lib/libannibale-app.dylib Calculator MobileNotes Reminders MobileCal Preferences MobileSMS systemstatusd Weather weatherd Maps geod MobileSafari com.apple.WebKit.Networking com.apple.WebKit.WebContent nsurlsessiond chronod" +
    (" com.apple.WebKit.GPU" if "com.apple.WebKit.GPU" in EXT_ENV else "") +
    # EXT_ENV is the only reason to put the application library into a game: its constructor
    # reads /annibale/etc/env/NAME, and there is no other road for a variable into the process.
    (" Yuanshen" if "Yuanshen" in EXT_ENV else "") + "\n" +
    "".join(f"/annibale/lib/{p.filename} {' '.join(p.processes)}\n" for p in LOG_PROBES) +
    ("/annibale/lib/libannibale-ax.dylib " + " ".join(AX_PROCESSES) + "\n" if AX_PROCESSES else "") +
    ("/annibale/lib/libannibale-statusbar.dylib " + " ".join(STATUSBAR_PROCESSES) + "\n" if STATUSBAR_PROCESSES else "") + ("/annibale/lib/libannibale-bb.dylib CommCenter\n" if os.environ.get("BB_INJECT", "1") == "1" else "") +
    ("/annibale/lib/libannibale-tweaks.dylib " + " ".join(TWEAK_DAEMONS) + "\n") +
    ("/annibale/lib/libannibale-mescal.dylib " + " ".join(MESCAL_PROCESSES) + "\n" if MESCAL else "") +
    ("/annibale/lib/libannibale-mad.dylib mobileactivationd\n" if MAD else "") +
    ("/annibale/lib/libannibale-hwinfo.dylib mobile_diagnostics_relay lockdownd\n" if HWINFO else ""))
