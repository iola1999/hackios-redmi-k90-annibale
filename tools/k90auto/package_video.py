"""Build the Iris VideoToolbox plugin, native H264H7.videoencoder, or OpenH264 comparison build."""
from pathlib import Path
import os
import shutil
import subprocess
import tarfile
import tempfile

ARCHIVE = os.environ.get("OPENH264_ARCHIVE")
ARCHIVE_SHA256 = "5178775c8b440073e70920e97d195efff721c0e56d0a78cc82c919e95d54924d"
SOURCES = ["userland/src/inject/videotoolbox_iris.c", "userland/src/inject/videotoolbox_avc.mm",
           "userland/src/inject/videotoolbox_replaykit.mm"]
H264H7_SOURCES = ["userland/src/inject/h264h7_plugin.c", "userland/src/inject/videotoolbox_avc.mm"]
ALL_SOURCES = [*SOURCES, "userland/src/inject/h264h7_plugin.c"]
HEADERS = ["userland/src/inject/avfcapture_caps.inc", "userland/src/inject/annibale_avc_vui.h"] + (
    [] if ARCHIVE else ["xnu/files/bsd/sys/annibale_iris.h"])
FLAGS = ["-Os", "-Wall", "-Wextra", "-Werror", "-Wno-four-char-constants", "-framework", "CoreFoundation",
         "-framework", "CoreMedia", "-framework", "CoreVideo", "-framework", "VideoToolbox", "-framework", "IOSurface",
         "-framework", "Accelerate", "-framework", "Foundation", "-DANNIBALE_AVC"]
H264H7_INSTALL = "/System/Library/VideoEncoders/H264H7.videoencoder"
H264H7_PATH = "/lib/VideoEncoders/H264H7.videoencoder"
H264H7_PATHS = {"/lib/VideoEncoders", H264H7_PATH}


def _build_plugin(build, sha, sources, install, extra_flags, out):
    if not ARCHIVE:
        return build(sources, install, [*FLAGS, *extra_flags, "-iquote", "xnu/files/bsd/sys"], out)
    if sha(ARCHIVE) != ARCHIVE_SHA256:
        raise ValueError("OPENH264_ARCHIVE must be the upstream v2.7.0 source tar.gz")
    with tempfile.TemporaryDirectory(prefix="vt-avc-") as directory:
        with tarfile.open(ARCHIVE, "r:gz") as archive:
            archive.extractall(directory, filter="data")
        source = Path(directory) / "openh264-2.7.0"
        with (out.parent / "openh264.build.log").open("w") as log:
            subprocess.run(["make", "-j6", "OS=ios", "ARCH=arm64e", "SDK_MIN=26.0", "USE_ASM=Yes",
                            "libopenh264.a"], cwd=source, stdout=log, stderr=subprocess.STDOUT, check=True)
        flags = [*FLAGS, *extra_flags, "-DANNIBALE_OPENH264",
                 "-I" + str(source / "codec/api"), str(source / "libopenh264.a"), "-lc++"]
        return build(sources, install, flags, out)


def build_vt(build, sha, out):
    return _build_plugin(build, sha, SOURCES, "/annibale/lib/libannibale-vt.dylib", [], out)


def build_h264h7(build, sha, out):
    return _build_plugin(build, sha, H264H7_SOURCES, H264H7_INSTALL,
                         ["-Wl,-not_for_dyld_shared_cache"], out)


def stage_h264h7(h264h7, dest):
    out_dir = dest / "lib/VideoEncoders"
    out_dir.mkdir(exist_ok=True)
    target = out_dir / "H264H7.videoencoder"
    shutil.copy2(h264h7, target)
    sig = subprocess.run(["/usr/bin/codesign", "-dv", str(target)], capture_output=True, text=True)
    assert "Signature=adhoc" in sig.stderr, f"{target} is not adhoc signed: {sig.stderr}"
