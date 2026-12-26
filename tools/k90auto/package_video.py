"""Build the Iris VideoToolbox plugin or the OpenH264 comparison build."""
from pathlib import Path
import os
import subprocess
import tarfile
import tempfile

ARCHIVE = os.environ.get("OPENH264_ARCHIVE")
ARCHIVE_SHA256 = "5178775c8b440073e70920e97d195efff721c0e56d0a78cc82c919e95d54924d"
SOURCES = ["userland/src/inject/videotoolbox_iris.c", "userland/src/inject/videotoolbox_avc.mm",
           "userland/src/inject/videotoolbox_replaykit.mm"]
HEADERS = ["userland/src/inject/avfcapture_caps.inc"] + ([] if ARCHIVE else ["xnu/files/bsd/sys/annibale_iris.h"])
FLAGS = ["-Os", "-Wall", "-Wextra", "-Werror", "-Wno-four-char-constants", "-framework", "CoreFoundation",
         "-framework", "CoreMedia", "-framework", "CoreVideo", "-framework", "VideoToolbox", "-framework", "IOSurface",
         "-framework", "Foundation", "-DANNIBALE_AVC"]


def build_vt(build, sha, out):
    install = "/annibale/lib/libannibale-vt.dylib"
    if not ARCHIVE:
        return build(SOURCES, install, [*FLAGS, "-iquote", "xnu/files/bsd/sys"], out)
    if sha(ARCHIVE) != ARCHIVE_SHA256:
        raise ValueError("OPENH264_ARCHIVE must be the upstream v2.7.0 source tar.gz")
    with tempfile.TemporaryDirectory(prefix="vt-avc-") as directory:
        with tarfile.open(ARCHIVE, "r:gz") as archive:
            archive.extractall(directory, filter="data")
        source = Path(directory) / "openh264-2.7.0"
        with (out.parent / "openh264.build.log").open("w") as log:
            subprocess.run(["make", "-j6", "OS=ios", "ARCH=arm64e", "SDK_MIN=26.0", "USE_ASM=Yes",
                            "libopenh264.a"], cwd=source, stdout=log, stderr=subprocess.STDOUT, check=True)
        flags = [*FLAGS, "-DANNIBALE_OPENH264",
                 "-I" + str(source / "codec/api"), str(source / "libopenh264.a"), "-lc++"]
        return build(SOURCES, install, flags, out)
