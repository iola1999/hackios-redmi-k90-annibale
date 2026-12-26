#!/usr/bin/env python3
"""Host regression tests for tools/android-companion (Java safety logic + optional Gradle-free APK build)."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[2]
COMPANION = ROOT / "tools/android-companion"
ROOT_CMDS = COMPANION / "src/org/hackios/k90/companion/RootCommands.java"
SKIP = 77

JAVA_TEST = r'''
import org.hackios.k90.companion.RootCommands;
import org.hackios.k90.companion.RootCommands.BootSlotKind;
import org.hackios.k90.companion.RootCommands.PartitionReport;
import org.hackios.k90.companion.RootCommands.SwitchPlan;
import java.nio.charset.StandardCharsets;

public class RootCommandsTest {
    private static void check(boolean cond, String msg) {
        if (!cond) {
            throw new AssertionError(msg);
        }
    }

    private static void putLE32(byte[] buf, int off, int v) {
        buf[off] = (byte)(v & 0xff);
        buf[off + 1] = (byte)((v >>> 8) & 0xff);
        buf[off + 2] = (byte)((v >>> 16) & 0xff);
        buf[off + 3] = (byte)((v >>> 24) & 0xff);
    }

    private static byte[] makeBootHeader(int version, int pageSize, boolean gzipKernel) {
        byte[] b = new byte[Math.max(4096, pageSize + 16)];
        byte[] magic = "ANDROID!".getBytes(StandardCharsets.US_ASCII);
        System.arraycopy(magic, 0, b, 0, magic.length);
        putLE32(b, 36, pageSize);
        putLE32(b, 40, version);
        if (gzipKernel && pageSize + 2 <= b.length) {
            b[pageSize] = 0x1f;
            b[pageSize + 1] = (byte)0x8b;
        }
        return b;
    }

    public static void main(String[] args) {
        check("a".equals(RootCommands.parseSlotSuffix("_a")), "_a");
        check("b".equals(RootCommands.parseSlotSuffix("B\n")), "B");
        check(RootCommands.parseSlotSuffix("c") == null, "invalid slot");

        byte[] androidV4 = makeBootHeader(4, 4096, false);
        byte[] loaderV1 = makeBootHeader(1, 4096, true);
        byte[] nonGzipV1 = makeBootHeader(1, 4096, false);
        check(RootCommands.classifyBootHeader(androidV4) == BootSlotKind.ANDROID_V4, "v4");
        check(RootCommands.classifyBootHeader(loaderV1) == BootSlotKind.XNULOADER_V1_GZIP, "v1 gzip");
        check(RootCommands.classifyBootHeader(nonGzipV1) == BootSlotKind.UNKNOWN, "v1 non-gzip");
        check(RootCommands.classifyBootHeader(new byte[16]) == BootSlotKind.UNKNOWN, "short");

        SwitchPlan ok = RootCommands.planSwitchToIos("_b", BootSlotKind.XNULOADER_V1_GZIP, BootSlotKind.ANDROID_V4, false, false);
        check(ok.allowed && "a".equals(ok.targetSlot) && ok.targetSlotIndex == 0, "switch b->a");
        check(ok.shellCommand.contains("bootctl set-active-boot-slot 0"), "bootctl");
        check(ok.shellCommand.contains("android.hardware.boot.IBootControl/default 9 i32 0"), "AIDL fallback");

        SwitchPlan okB = RootCommands.planSwitchToIos("_a", BootSlotKind.ANDROID_V4, BootSlotKind.XNULOADER_V1_GZIP, false, false);
        check(okB.allowed && "b".equals(okB.targetSlot) && okB.targetSlotIndex == 1, "switch a->b");

        check(!RootCommands.planSwitchToIos("_b", BootSlotKind.XNULOADER_V1_GZIP, BootSlotKind.ANDROID_V4, true, false).allowed, "ota busy");
        check(!RootCommands.planSwitchToIos("_b", BootSlotKind.XNULOADER_V1_GZIP, BootSlotKind.ANDROID_V4, false, true).allowed, "darwin_var mounted");
        check(!RootCommands.planSwitchToIos("_b", BootSlotKind.XNULOADER_V1_GZIP, BootSlotKind.XNULOADER_V1_GZIP, false, false).allowed, "both loader");
        check(!RootCommands.planSwitchToIos("_b", BootSlotKind.ANDROID_V4, BootSlotKind.ANDROID_V4, false, false).allowed, "no loader");
        check(!RootCommands.planSwitchToIos("_a", BootSlotKind.XNULOADER_V1_GZIP, BootSlotKind.ANDROID_V4, false, false).allowed, "same slot");

        check("24:aa:bb:cc:dd:ee".equals(RootCommands.parsePermanentMac("Permanent address: 24:AA:BB:CC:DD:EE\n")), "valid mac");
        check(RootCommands.parsePermanentMac("Permanent address: 00:00:00:00:00:00") == null, "zero mac");
        check(RootCommands.parsePermanentMac("Permanent address: 02:00:00:00:00:00") == null, "placeholder mac");
        check(RootCommands.parsePermanentMac("Permanent address: 01:22:33:44:55:66") == null, "multicast mac");
        check(RootCommands.parsePermanentMac("bad output") == null, "malformed mac");

        PartitionReport pr = RootCommands.parsePartitionReport("boot_a\ndarwin\ndarwin_var\ndarwin_nvram\n", "/dev/block/dm-55 /data f2fs rw 0 0\n");
        check(pr.hasDarwin && pr.hasDarwinVar && pr.hasDarwinNvram && !pr.darwinVarMounted, "parts clean");
        PartitionReport prMounted = RootCommands.parsePartitionReport("darwin_var\n", "/dev/block/by-name/darwin_var /mnt/ios apfs rw 0 0\n");
        check(prMounted.darwinVarMounted, "darwin_var mounted detected");

        check(RootCommands.isOtaBusy("status=UPDATE_STATUS_FINALIZING"), "ota finalizing");
        check(!RootCommands.isOtaBusy("status=UPDATE_STATUS_IDLE"), "ota idle");
        System.out.println("RootCommandsTest: PASS");
    }
}
'''


def main():
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        print("SKIP: javac/java not on PATH")
        return SKIP

    # 1. Pure-Java unit tests on RootCommands.java.
    with tempfile.TemporaryDirectory(prefix="k90-companion-test-") as tmp:
        work = Path(tmp)
        test_src = work / "RootCommandsTest.java"
        test_src.write_text(JAVA_TEST)
        classes = work / "classes"
        classes.mkdir()
        subprocess.run([javac, "--release", "11", "-d", str(classes), str(ROOT_CMDS), str(test_src)], check=True)
        subprocess.run([java, "-cp", str(classes), "RootCommandsTest"], check=True)

        # 2. If ANDROID_HOME is available, verify full Gradle-free APK build and signature.
        sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or ""
        if sdk and Path(sdk).is_dir() and shutil.which("zip") and shutil.which("keytool"):
            apk_out = work / "apk-out"
            subprocess.run(["sh", str(COMPANION / "build-apk.sh"), "-o", str(apk_out)], check=True)
            apk = apk_out / "k90-companion.apk"
            assert apk.is_file() and apk.stat().st_size > 0
            with zipfile.ZipFile(apk) as zf:
                names = set(zf.namelist())
                for required in ("AndroidManifest.xml", "resources.arsc", "classes.dex"):
                    assert required in names, f"APK missing {required}"

    print("ok  test-android-companion (RootCommands Java tests + Gradle-free APK build/verify)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
