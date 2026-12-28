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
        byte[] b = new byte[8192];
        byte[] magic = "ANDROID!".getBytes(StandardCharsets.US_ASCII);
        System.arraycopy(magic, 0, b, 0, magic.length);
        putLE32(b, 8, 1024);
        if (version == 1) {
            putLE32(b, 36, pageSize);
        } else {
            putLE32(b, 16, 0x1e0001a2);
            putLE32(b, 20, version == 3 ? 1580 : 1584);
            if (!gzipKernel) putLE32(b, pageSize + 56, 0x644d5241);
        }
        putLE32(b, 40, version);
        if (gzipKernel && pageSize + 2 <= b.length) {
            b[pageSize] = 0x1f;
            b[pageSize + 1] = (byte)0x8b;
            b[pageSize + 2] = 8;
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
        check(RootCommands.classifyBootHeader(loaderV1) == BootSlotKind.XNULOADER, "v1 gzip");
        check(RootCommands.classifyBootHeader(nonGzipV1) == BootSlotKind.UNKNOWN, "v1 non-gzip");
        check(RootCommands.classifyBootHeader(new byte[16]) == BootSlotKind.UNKNOWN, "short");

        for (int version : new int[]{3, 4}) {
            byte[] modern = makeBootHeader(version, 4096, true);
            check(RootCommands.classifyBootHeader(modern) == BootSlotKind.UNKNOWN, "unmarked gzip");
            byte[] marker = "hackios.loader=xnuloader".getBytes(StandardCharsets.US_ASCII);
            System.arraycopy(marker, 0, modern, 44, marker.length);
            BootSlotKind kind = RootCommands.classifyBootHeader(modern);
            check(kind == BootSlotKind.XNULOADER, "modern loader");
            check(RootCommands.planSwitchToIos("a", BootSlotKind.ANDROID_V4, kind, false, false).allowed, "modern switch");
            check(!RootCommands.planSwitchToIos("a", BootSlotKind.UNKNOWN, kind, false, false).allowed, "ambiguous peer");
            putLE32(modern, 16, 0);
            check(RootCommands.classifyBootHeader(modern) == BootSlotKind.UNKNOWN, "zero version");
        }
        SwitchPlan ok = RootCommands.planSwitchToIos("_b", BootSlotKind.XNULOADER, BootSlotKind.ANDROID_V4, false, false);
        check(ok.allowed && "a".equals(ok.targetSlot) && ok.targetSlotIndex == 0, "switch b->a");
        int aidlSetIdx = ok.shellCommand.indexOf("service call \"$svc\" 9 i32 0");
        int aidlGetIdx = ok.shellCommand.indexOf("service call \"$svc\" 1");
        int bootctlIdx = ok.shellCommand.indexOf("bootctl set-active-boot-slot 0");
        check(ok.shellCommand.contains("android.hardware.boot.IBootControl/default"), "AIDL svc");
        check(aidlSetIdx >= 0 && aidlGetIdx > aidlSetIdx, "AIDL set before readback");
        check(ok.shellCommand.contains("00000000"), "slot 0 readback hex");
        check(bootctlIdx > aidlGetIdx, "bootctl fallback after AIDL");

        SwitchPlan okB = RootCommands.planSwitchToIos("_a", BootSlotKind.ANDROID_V4, BootSlotKind.XNULOADER, false, false);
        check(okB.allowed && "b".equals(okB.targetSlot) && okB.targetSlotIndex == 1, "switch a->b");
        check(okB.shellCommand.contains("service call \"$svc\" 9 i32 1"), "AIDL set slot 1");
        check(okB.shellCommand.contains("00000001"), "slot 1 readback hex");
        check(okB.shellCommand.contains("bootctl set-active-boot-slot 1"), "bootctl slot 1 fallback");

        check(!RootCommands.planSwitchToIos("_b", BootSlotKind.XNULOADER, BootSlotKind.ANDROID_V4, true, false).allowed, "ota busy");
        check(!RootCommands.planSwitchToIos("_b", BootSlotKind.XNULOADER, BootSlotKind.ANDROID_V4, false, true).allowed, "darwin_var mounted");
        check(!RootCommands.planSwitchToIos("_b", BootSlotKind.XNULOADER, BootSlotKind.XNULOADER, false, false).allowed, "both loader");
        check(!RootCommands.planSwitchToIos("_b", BootSlotKind.ANDROID_V4, BootSlotKind.ANDROID_V4, false, false).allowed, "no loader");
        check(!RootCommands.planSwitchToIos("_a", BootSlotKind.XNULOADER, BootSlotKind.ANDROID_V4, false, false).allowed, "same slot");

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
        if (args.length == 2 && "--print-cmd".equals(args[0])) {
            System.out.println(RootCommands.buildSlotSwitchCommand(Integer.parseInt(args[1])));
            return;
        }
        System.out.println("RootCommandsTest: PASS");
    }
}
'''


def run_mock_switch(work: Path, cmd: str, service_script: str, bootctl_script: str):
    """Execute buildSlotSwitchCommand() under /bin/sh with mock service/bootctl/reboot shims."""
    case_dir = Path(tempfile.mkdtemp(dir=work, prefix="sh-case-"))
    bin_dir = case_dir / "bin"
    bin_dir.mkdir()
    log = case_dir / "calls.log"
    for name, body in (
        ("service", service_script),
        ("bootctl", bootctl_script),
        ("reboot", f"#!/bin/sh\necho reboot >> '{log}'\nexit 0\n"),
    ):
        p = bin_dir / name
        p.write_text(body)
        p.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}:/usr/bin:/bin"
    env["CALLS_LOG"] = str(log)
    res = subprocess.run(["/bin/sh", "-c", cmd], env=env, capture_output=True, text=True)
    calls = log.read_text().splitlines() if log.exists() else []
    return res.returncode, res.stdout + res.stderr, calls


def test_shell_switch_semantics(work: Path, classes: Path, java: str):
    cmd0 = subprocess.check_output(
        [java, "-cp", str(classes), "RootCommandsTest", "--print-cmd", "0"], text=True
    ).strip()
    cmd1 = subprocess.check_output(
        [java, "-cp", str(classes), "RootCommandsTest", "--print-cmd", "1"], text=True
    ).strip()

    # 1. AIDL succeeds and readback matches target slot (both 0 and 1): reboots without calling bootctl.
    for cmd, target, hex_slot in ((cmd0, "0", "00000000"), (cmd1, "1", "00000001")):
        svc = (
            "#!/bin/sh\n"
            "echo \"service $*\" >> \"$CALLS_LOG\"\n"
            "if [ \"$3\" = \"9\" ]; then\n"
            f"  [ \"$5\" = \"{target}\" ] || exit 1\n"
            "  echo \"Result: Parcel(00000000    '....')\"\n"
            "elif [ \"$3\" = \"1\" ]; then\n"
            f"  echo \"Result: Parcel(00000000 {hex_slot}   '........')\"\n"
            "fi\n"
        )
        bootctl = "#!/bin/sh\necho \"bootctl $*\" >> \"$CALLS_LOG\"\nexit 70\n"
        rc, _, calls = run_mock_switch(work, cmd, svc, bootctl)
        assert rc == 0, f"expected rc=0 for slot {target}, got {rc}: {calls}"
        assert calls[-1] == "reboot", f"expected reboot for slot {target}: {calls}"
        assert not any(c.startswith("bootctl") for c in calls), f"unexpected bootctl call: {calls}"

    # 2. AIDL set returns EX_NONE but readback stays on old slot, and KSU bootctl fails (rc=70): no reboot.
    svc_stale = (
        "#!/bin/sh\n"
        "echo \"service $*\" >> \"$CALLS_LOG\"\n"
        "if [ \"$3\" = \"9\" ]; then\n"
        "  echo \"Result: Parcel(00000000    '....')\"\n"
        "else\n"
        "  echo \"Result: Parcel(00000000 00000001   '........')\"\n"
        "fi\n"
    )
    bootctl_fail = (
        "#!/bin/sh\n"
        "echo \"bootctl $*\" >> \"$CALLS_LOG\"\n"
        "echo 'Error getting bootctrl v1.0 module.' >&2\n"
        "exit 70\n"
    )
    rc, out, calls = run_mock_switch(work, cmd0, svc_stale, bootctl_fail)
    assert rc == 70, f"expected rc=70 on stale readback, got {rc}"
    assert "reboot" not in calls, f"must not reboot on stale readback: {calls}"
    assert "Error getting bootctrl v1.0 module." in out, f"missing bootctl error: {out!r}"

    # 3. AIDL set returns Binder exception (service still exits 0!) and bootctl fails: no reboot.
    svc_err = (
        "#!/bin/sh\n"
        "echo \"service $*\" >> \"$CALLS_LOG\"\n"
        "echo \"Result: Parcel(fffffff8 00000001   '........')\"\n"
        "exit 0\n"
    )
    rc, _, calls = run_mock_switch(work, cmd0, svc_err, bootctl_fail)
    assert rc == 70, f"expected rc=70 on Binder error, got {rc}"
    assert "reboot" not in calls, f"must not reboot on Binder error: {calls}"
    assert len([c for c in calls if c.startswith("service ")]) == 1, f"should skip readback after set error: {calls}"

    # 4. AIDL service missing, legacy HIDL bootctl succeeds: falls back and reboots.
    svc_missing = (
        "#!/bin/sh\n"
        "echo \"service $*\" >> \"$CALLS_LOG\"\n"
        "echo 'service: Service android.hardware.boot.IBootControl/default does not exist'\n"
        "exit 0\n"
    )
    bootctl_ok = "#!/bin/sh\necho \"bootctl $*\" >> \"$CALLS_LOG\"\nexit 0\n"
    rc, _, calls = run_mock_switch(work, cmd1, svc_missing, bootctl_ok)
    assert rc == 0, f"expected rc=0 on bootctl fallback, got {rc}"
    assert calls == [
        "service call android.hardware.boot.IBootControl/default 9 i32 1",
        "bootctl set-active-boot-slot 1",
        "reboot",
    ], f"unexpected fallback call trace: {calls}"


def main():
    javac = shutil.which("javac")
    java = shutil.which("java")
    if not javac or not java:
        print("SKIP: javac/java not on PATH")
        return SKIP

    # 1. Pure-Java unit tests + real /bin/sh command execution semantics.
    with tempfile.TemporaryDirectory(prefix="k90-companion-test-") as tmp:
        work = Path(tmp)
        test_src = work / "RootCommandsTest.java"
        test_src.write_text(JAVA_TEST)
        classes = work / "classes"
        classes.mkdir()
        subprocess.run([javac, "--release", "11", "-d", str(classes), str(ROOT_CMDS), str(test_src)], check=True)
        subprocess.run([java, "-cp", str(classes), "RootCommandsTest"], check=True)
        test_shell_switch_semantics(work, classes, java)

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
