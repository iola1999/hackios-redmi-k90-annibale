#!/usr/bin/env python3
"""One unattended desktop round from the working tree: pack, boot, tour, render report.

usage: tools/k90auto/cycle.py LABEL [--baseline ROUND_DIR] [--seconds N] [--kernel NAME | --reuse ROUND]
                              [--require-wifi] [--nas-read-only] [--hold | --teardown] [--tour STEP ...]

  1. package.py with the interactive jobs and annsh (the caller's environment goes through, so
     ICON_METAL=1 and the other package switches work as they do there).
  2. recover_loader() uses recover-loader.py to reach an enumerated, idle xnuloader with an
     empty resident boot image, then checks that state independently. LOADER_IMAGE or
     CYCLE_CHECKPOINT=1 requests an LK checkpoint with ANDROID_SERIAL. A temporary boot
     during recovery satisfies that request. The slot A retry budget is checked in either case.
  3. make-payload.py for kernel NAME (default KERNEL) with four cores and the current host UTC.
     round-run.py in the background; once SpringBoard reports the boot unlock, tour.py runs TOUR or --tour
     (only its first step when the GPU has already stopped). By default run-auto.py is then asked to
     leave iOS running (run/leave-running) and the device stays on the home screen, unless unhealthy()
     finds a stopped GPU or a restarting SpringBoard in the round's logs. --teardown asks
     the round to stop instead (run/stop-request). With --hold the round runs until respin.py --stop
     or the N seconds, and respin.py changes settings and restarts processes in it meanwhile. No boot
     unlock within UNLOCK_WAIT skips the tour and stops the round.
  4. render-health.py, against --baseline when given, into ROUND_DIR/render-report.txt.
  5. With --teardown, or when unhealthy() kept iOS from being left running, ensure_loader_idle() again.

Exit code: 0 when the round ran (and, with --teardown, the loader came back idle), 1 otherwise.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from boot_profile import boot_options, needs_factory_wifi
from lk_image import IMAGE_SENT

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[1]
EVIDENCE = Path(os.environ.get("K90_EVIDENCE", WORKSPACE / "docs/progress/evidence/k90auto")).resolve()
UNLOCK_LINE = "sb26: boot unlock done"
GPU_STOP = "submissions closed"   # after this the compositor draws in software, so the tour is cut short
UNLOCK_WAIT = 420           # boot to the home screen
SETTINGS_ICON = (0.385, 0.70)   # second column, fifth row; 0.616 is the empty space beside it
# Kernel record used unless --kernel selects another build.
KERNEL = "12377-fb-overlay7"
# Additional host-built programs to copy into /annibale/bin; package.py builds annsh
# and checks that trollstorehelper is present.
BOOT_PROGRAMS = []
# These are observations used by cycle's report, not desktop defaults.
TRACE_ARGS = "gpu_log=1 touch_lat=1 fb_overlay=1"
NAS_READ_ONLY_ARGS = "modem=3 bb=0 modem_no_wds=1 modem_nas_subscription=1 modem_nas_trace=1"
NAS_UNSAFE_KEYS = {"modem_pin_verify", "modem_wds_manual", "modem_enroll", "modem_loc_probe", "ipa_data"}
TOUR = [
    "home@3*2",
    "icons-layers=notify com.annibale.layers.Icon@4*0",
    "wallpaper-layers=notify com.annibale.layers.Wallpaper@4*0",
    "statusbar-layers=notify com.annibale.layers.StatusBar@4*0",
    "full-layers=notify com.annibale.layers.full@4*0",
    "settings=/annibale/bin/trollstorehelper open com.apple.Preferences@4*2",
    "settings-scrolled=/annibale/bin/anntouch swipe 0.5 0.7 0.5 0.35 300@3*2",
    "home-again=/annibale/bin/anntouch swipe 0.5 0.995 0.5 0.55 200@4*1",
    "control-center=/annibale/bin/anntouch swipe 0.9 0.005 0.9 0.6 300@3*2",
    "cc-closed=/annibale/bin/anntouch swipe 0.5 0.995 0.5 0.55 200@3*1",
    "notifications=/annibale/bin/anntouch swipe 0.3 0.005 0.3 0.7 300@3*1",
    "nc-closed=/annibale/bin/anntouch swipe 0.5 0.995 0.5 0.55 200@3*1",
]


def run(args, **kw):
    print("+", " ".join(str(a) for a in args), flush=True)
    return subprocess.run([str(a) for a in args], cwd=WORKSPACE, **kw)


def fastboot(*args, serial="xnuloader", timeout=20):
    if not serial or any(c.isspace() for c in serial):
        raise RuntimeError("fastboot serial is empty or contains whitespace")
    devices = subprocess.run(["fastboot", "devices"], capture_output=True, text=True, timeout=5)
    found = [line.split() for line in devices.stdout.splitlines()]
    if devices.returncode or "FAILED" in devices.stdout + devices.stderr or found.count([serial, "fastboot"]) != 1:
        raise RuntimeError("requested fastboot serial is not uniquely enumerated")
    result = subprocess.run(["fastboot", "-s", serial, *args], capture_output=True, text=True,
                            timeout=timeout)
    output = result.stdout + result.stderr
    if result.returncode or "FAILED" in output:
        raise RuntimeError(f"fastboot {args[0]} failed (exit {result.returncode})")
    return output


def loader_enumerated():
    try:
        devices = subprocess.run(["fastboot", "devices"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    found = [line.split() for line in devices.stdout.splitlines()]
    if devices.returncode or "FAILED" in devices.stdout + devices.stderr:
        return None
    if found.count(["xnuloader", "fastboot"]) != 1:
        return False
    return True


def loader_var(key):
    try:
        output = fastboot("getvar", key, timeout=8)
    except (OSError, subprocess.SubprocessError, RuntimeError):
        return ""
    values = re.findall(r"^(?:\(bootloader\)[ \t]*)?" + re.escape(key) +
                        r":[ \t]*([^\r\n]*?)[ \t\r]*$", output, re.M)
    return values[0] if len(values) == 1 else ""


def loader_ready():
    enum = loader_enumerated()
    if enum is None:
        return "fastboot enumeration failed"
    if not enum:
        return "no xnuloader in fastboot devices"
    if loader_var("product") != "xnuloader":
        return "loader product is not xnuloader"
    if re.fullmatch(r"idle(?: 0 0)?", loader_var("result")) is None:
        return "loader result is not idle"
    # the boot menu also answers idle and boots boot_a when its countdown ends; a loader without
    # getvar boot-menu answers an empty value
    if loader_var("boot-menu") == "active":
        return "loader boot menu is still counting down"
    if re.fullmatch(r"idle 0 0 [0-9a-fA-F]+", loader_var("ramdisk-state")) is None:
        return "loader RAM disk is not empty"
    return None


def recover_loader():
    """Return the recovery error, if any, and whether LK already received LOADER_IMAGE."""
    try:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        rec_dir = EVIDENCE / f"loader-recover-{time.time_ns()}"
        rec = run([sys.executable, HERE / "recover-loader.py", rec_dir], capture_output=True, text=True)
        if rec.returncode:
            return "recover-loader.py failed; see its command records", False
        for line in rec.stdout.splitlines():
            if line.startswith("RESTARTED"):
                print(f"recover-loader.py: {line} (records in {rec_dir})", flush=True)
        problem = loader_ready()
        return problem, problem is None and IMAGE_SENT in rec.stdout.splitlines()
    except (OSError, subprocess.SubprocessError, RuntimeError, ValueError) as error:
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        (EVIDENCE / "cycle-recovery.json").write_text(json.dumps({"error": str(error)}) + "\n")
        return str(error), False


def ensure_loader_idle():
    problem, _ = recover_loader()
    return problem


def checkpoint():
    """LK step of the reset: through reboot-lk.py to LK, set_active a, reboot to the loader."""
    serial = os.environ.get("ANDROID_SERIAL")
    if not serial or serial == "xnuloader" or any(c.isspace() for c in serial):
        return "ANDROID_SERIAL is not set, and LK is addressed by it"
    out = EVIDENCE / f"reboot-lk-cycle-{time.time_ns()}"
    prepare = WORKSPACE / "hackios-xnu-kernel/out/ios26-resume/reboot-lk-prepare/annibale-reboot-lk-prepare.bin"
    sha = "6b81e800ae789cf30adbaaa9c98768012e264c66a4e56110c6449cecf93fb7d7"
    if run([sys.executable, HERE / "reboot-lk.py", out, "--payload", prepare, "--sha256", sha,
            "--serial", serial], capture_output=True, text=True).returncode != 0:
        return "reboot-lk.py failed"
    # The shared recovery entry verifies slot B and restores A's retry count at LK.
    return ensure_loader_idle()


def slot_preflight():
    """Read the A-slot budget and reset it through LK below the three-try floor."""
    retry = loader_var("slot-retry-count:a")
    if not re.fullmatch(r"[0-7]", retry):
        return "loader did not report a valid slot A retry count"
    if int(retry) >= 3:
        return None
    print("slot A retry count is below 3; resetting through LK", flush=True)
    try:
        return checkpoint()
    except (OSError, subprocess.SubprocessError, RuntimeError) as error:
        return str(error)


def newest_log(run_dir):
    logs = sorted(run_dir.glob("s[0-9]*.log"))
    return logs[-1].read_bytes().decode("utf-8", "replace") if logs else ""


SHELL_LINE = re.compile(rb"System shell connected: <BKSystemShellClient: 0x[0-9a-f]+; SpringBoard\.(\d+);")


def unhealthy(run_dir):
    """Why iOS should not be left running after this round, or None.

    A stopped GPU refuses every new client, so SpringBoard dies whenever it next needs Metal, and backboardd
    turns the backlight off and on with each death: the whole screen flashes until the kernel is stopped
    (cam3-trace2, 2026-11-18). Both show in the round's logs: the GPU_STOP line, or SpringBoard connecting to
    backboardd as more than one process.
    """
    springboards = set()
    for log in sorted(run_dir.glob("s[0-9]*.log")):
        data = log.read_bytes()
        if GPU_STOP.encode() in data:
            return "the GPU stopped"
        springboards.update(SHELL_LINE.findall(data))
    if len(springboards) > 1:
        return f"SpringBoard ran as {len(springboards)} processes"
    return None


def write_render_report(round_dir, baseline):
    report = run([sys.executable, HERE / "render-health.py", round_dir,
                  *(["--baseline", baseline] if baseline else [])], capture_output=True, text=True)
    if report.returncode:
        print(f"render-health.py failed: {report.stderr[-400:]}", file=sys.stderr)
        return False
    (round_dir / "render-report.txt").write_text(report.stdout)
    print(f"report: {round_dir / 'render-report.txt'}  sheet: {round_dir / 'run/tour-sheet.png'}")
    for line in report.stdout.splitlines():
        if line.startswith("CPU peaks: "):
            print(line, flush=True)
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("label")
    ap.add_argument("--baseline")
    ap.add_argument("--seconds", type=int, default=900)
    source = ap.add_mutually_exclusive_group()
    source.add_argument("--kernel", default=KERNEL)
    source.add_argument("--reuse", type=Path, metavar="ROUND", help="reuse an existing kernel and both boot volumes")
    ap.add_argument("--boot-args", default="", help="one override or diagnostic boot argument per key")
    ap.add_argument("--nas-read-only", action="store_true", help="probe both subscriptions with WDS disabled")
    ap.add_argument("--require-wifi", action="store_true", help="wait for en0 IPv4 and default route before the tour")
    ap.add_argument("--hold", action="store_true", help="keep the round up after the tour, for respin.py")
    ap.add_argument("--teardown", action="store_true", help="explicitly teardown and return to xnuloader after the round")
    ap.add_argument("--tour", nargs="+", help="tour.py steps instead of TOUR")
    args = ap.parse_args()
    if not re.fullmatch(r"[a-z0-9-]+", args.label):
        ap.error("label must use lowercase letters, digits and hyphens")
    if args.hold and "--seconds" not in sys.argv:
        args.seconds = 0
    if args.nas_read_only:
        if (boot_options(NAS_READ_ONLY_ARGS).keys() | NAS_UNSAFE_KEYS) & boot_options(args.boot_args).keys():
            ap.error("--nas-read-only manages modem mode and excludes PIN, data, enrollment and LOC probe options")
        args.boot_args = f"{NAS_READ_ONLY_ARGS} {args.boot_args}".strip()
    try:
        import numpy  # noqa: F401  (tour.py, summary.py and the screen tools read shots with it)
    except ImportError:
        print(f"{sys.executable} has no numpy: run cycle.py with an interpreter that has numpy and Pillow")
        return 1
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    round_dir = EVIDENCE / (f"reuse-{args.label}" if args.reuse else f"kernel-{args.kernel}-{args.label}")
    if round_dir.exists():
        print(f"{round_dir} already exists: this label has a round record")
        return 1
    # GPU up to 1100 MHz (speed 14; kernels from 12377-rate6 lower it to what the bin has, older ones
    # stop the GPU bring-up when asked for more than they list: 7 up to rate1, 10 for rate2 to rate4).
    gpu_speed = os.environ.get("GPU_SPEED", "14")
    # CYCLE_PROGRAMS=path[:path] puts more files into /annibale/bin of the image beside the ones
    # userland/build.sh stages there.
    env = dict(os.environ, GPU_SPEED=gpu_speed,
               JOBS_SOURCE=os.environ.get("JOBS_SOURCE", "tools/k90auto/jobs/rc.jobs.interactive"),
               PAYLOAD_PROGRAMS=":".join([*[p for p in BOOT_PROGRAMS if (WORKSPACE / p).exists()],
                                          *[p for p in os.environ.get("CYCLE_PROGRAMS", "").split(":") if p]]))
    # CYCLE_FIXED_ARGS replaces the desktop profile for experiments that need an exact command line.
    default_boot = ("hackios-xnu-userland/userland/flashboot.apfs"
                    if not (WORKSPACE / "hackios-xnu-kernel/userland/flashboot.apfs").is_file()
                    and (WORKSPACE / "hackios-xnu-userland/userland/flashboot.apfs").is_file()
                    else "hackios-xnu-kernel/userland/flashboot.apfs")
    payload_env = dict(os.environ, GPU_SPEED=gpu_speed,
                       CPU_ARGS=os.environ.get("CYCLE_CPU_ARGS", "cpumask=0x3f bootcpu=5 small_cores_after=0"),
                       BOOT_IMAGE=os.environ.get("BOOT_IMAGE", default_boot),
                       K90_EVIDENCE=str(EVIDENCE), MEMSIZE=os.environ.get("MEMSIZE", "340000000"), IDENTITY="v57")
    fixed = os.environ.get("CYCLE_FIXED_ARGS")
    chosen_args = boot_options(args.boot_args)
    defaults = TRACE_ARGS if fixed is None else fixed
    boot_args = " ".join([args.boot_args, *(word for word in defaults.split()
                                            if word.split("=", 1)[0] not in chosen_args)])
    if args.reuse:
        made = run([sys.executable, HERE / "run-auto.py", "--reuse", args.reuse, round_dir, args.boot_args],
                   capture_output=True, text=True)
    else:
        with open(EVIDENCE / f"pack-{args.label}.log", "w") as log:
            if run([sys.executable, HERE / "package.py"], env=env, stdout=log, stderr=subprocess.STDOUT).returncode:
                print(f"package.py failed, see {log.name}")
                return 1
        made = run([sys.executable, HERE / "make-payload.py", *(["--minimal"] if fixed is not None else []),
                    args.kernel, args.label, "out/ios26-resume/bbmetal-device/root.apfs", boot_args.strip()],
                   env=payload_env, capture_output=True, text=True)
    if made.returncode:
        print(f"payload preparation failed: {made.stdout[-400:]}{made.stderr[-400:]}")
        return 1
    manifest = json.loads((round_dir / "manifest.json").read_text())
    options = boot_options(manifest["cmdline"])
    if args.nas_read_only:
        if (not boot_options(NAS_READ_ONLY_ARGS).items() <= options.items() or
                any(options.get(key, "0") != "0" for key in NAS_UNSAFE_KEYS)):
            print("--nas-read-only requires the read-only modem profile without PIN, data, enrollment or LOC probes")
            return 1
    if args.require_wifi and not needs_factory_wifi(options):
        print("--require-wifi requires a desktop payload with pcie=10")
        return 1
    problem, image_sent = recover_loader()
    if problem:
        print(f"loader not ready before the round: {problem}")
        return 1
    if not image_sent and (os.environ.get("LOADER_IMAGE") or os.environ.get("CYCLE_CHECKPOINT") == "1"):
        try:
            problem = checkpoint()
        except (OSError, subprocess.SubprocessError, RuntimeError) as error:
            problem = str(error)
        if problem:
            print(f"checkpoint failed: {problem}")
            return 1
    problem = slot_preflight()
    if problem:
        print(f"slot preflight failed: {problem}")
        return 1
    out = open(EVIDENCE / f"cycle-{args.label}.out", "w")
    teardown = args.teardown
    rounder = subprocess.Popen([sys.executable, str(HERE / "round-run.py"), str(round_dir), str(args.seconds),
                                "0,0,5"], cwd=WORKSPACE, stdout=out, stderr=subprocess.STDOUT,
                               env=dict(os.environ, K90_FREEZE_OFF="1"))
    begun = time.monotonic()
    run_dir = round_dir / "run"
    passed = False
    while (rounder.poll() is None and not (run_dir / "boot-unlocked").is_file()
           and (args.require_wifi or UNLOCK_LINE not in newest_log(run_dir))):
        if time.monotonic() - begun > UNLOCK_WAIT:
            print("no boot unlock seen; the tour is skipped")
            (run_dir / "stop-request").touch()
            break
        time.sleep(0.5)
    if rounder.poll() is None and ((run_dir / "boot-unlocked").is_file()
                                   or (not args.require_wifi and UNLOCK_LINE in newest_log(run_dir))):
        gpu_stopped = GPU_STOP in newest_log(round_dir / "run")
        if gpu_stopped:
            print("the GPU stopped before the tour; only the home screen is taken")
        tour = args.tour or TOUR
        if not args.require_wifi or run([sys.executable, HERE / "wifi-ready.py", round_dir]).returncode == 0:
            passed = run([sys.executable, HERE / "tour.py", round_dir,
                          *(tour[:1] if gpu_stopped else tour)]).returncode == 0
        else:
            print("Wi-Fi verification failed; the tour was skipped")
        if args.hold:
            write_render_report(round_dir, args.baseline)
            print(f"held: tools/k90auto/respin.py {round_dir} ... (--stop ends it)", flush=True)
        elif args.teardown:
            (round_dir / "run" / "stop-request").write_text("")
        elif (problem := unhealthy(round_dir / "run")):
            print(f"not left running: {problem}; the round is torn down instead")
            (round_dir / "run" / "stop-request").write_text("")
            teardown = True
            passed = False
        else:
            (round_dir / "run" / "leave-running").write_text("")
    rounder.wait()

    # --hold keeps sampling after the first report, including later thermal windows.
    if not write_render_report(round_dir, args.baseline):
        passed = False

    # The round is over: its raw screenshots (11.6 MB each) become lossless PNGs in run/png, which
    # summary.py and visual-audit.py read as well; one round's 13 shots go from 171 MB to 46 MB in 6 s.
    sheets = run(["bash", HERE / "sheets.sh", round_dir / "run", sys.executable], stdout=subprocess.DEVNULL)

    if teardown:
        problem = ensure_loader_idle()
        if problem:
            print(f"loader not ready after the round: {problem}")
            return 1
    if sheets.returncode:
        print(f"screenshot conversion failed: {round_dir / 'run'}")
        return 1
    return 0 if rounder.returncode == 0 and passed else 1


if __name__ == "__main__":
    sys.exit(main())
