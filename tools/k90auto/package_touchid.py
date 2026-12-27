"""Build and stage Touch ID (Mesa) userland plugin and fptool diagnostic utility."""
import os

ENABLED = os.environ.get("TOUCHID", "1") == "1"
JOB = "com.apple.biometrickitd.mesa.plist"
BKDM1_SOURCES = ["userland/src/services/bkdm1_mesa.m"]
FPTOOL_SOURCES = ["userland/src/apps/fptool.c"]
HEADERS = [
    "xnu/files/bsd/sys/annibale_fp.h",
    "userland/src/services/annibale_fp.h",
    "userland/src/services/bkdm1_alignment.h",
    "userland/src/services/bkdm1_catacomb.inc",
    "userland/src/services/bkdm1_policy.h",
    "userland/src/services/bkdm1_trace.inc",
    "userland/src/services/bkdm1_private.h",
    "userland/src/services/stubs/BiometricSupport.framework/BiometricSupport.tbd",
    "userland/src/services/stubs/BiometricKit.framework/BiometricKit.tbd",
]
BKDM1_FLAGS = [
    "-Os", "-fobjc-arc", "-Wall", "-Wextra", "-Werror",
    "-Fuserland/src/services/stubs",
    "-framework", "Foundation", "-framework", "IOKit",
    "-framework", "BiometricSupport", "-framework", "BiometricKit",
]
if os.environ.get("TOUCHID_TRACE") == "1":
    BKDM1_FLAGS.append("-DBKDM1_TRACE=1")

FPTOOL_FLAGS = ["-O1", "-Wall", "-Wextra", "-Werror"]


def build_all(build, sha, src_root, out_dir):
    assert sha(src_root / "xnu/files/bsd/sys/annibale_fp.h") == sha(src_root / "userland/src/services/annibale_fp.h"), (
        "kernel and userland annibale_fp.h differ")
    bkdm1 = out_dir / "libBKDM1.dylib"
    fptool = out_dir / "fptool"
    cmds = {
        "bkdm1": build(BKDM1_SOURCES, "/usr/lib/libBKDM1.dylib", BKDM1_FLAGS, bkdm1),
        "fptool": build(FPTOOL_SOURCES, "", FPTOOL_FLAGS, fptool, dynamic=False),
    }
    return bkdm1, fptool, cmds
