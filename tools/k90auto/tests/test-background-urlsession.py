#!/usr/bin/env python3
"""Check live callbacks or launch-on-completion against a K90 loopback listener."""
import argparse
import contextlib
import io
import plistlib
import re
import secrets
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent
sys.path.insert(0, str(TOOLS))
from rsh import execute, left_running
from ui import rsh


def probe_log(round_dir, identifier):
    events = []
    pattern = re.compile(r"say (\d+) BackgroundURLSession: download-probe: " + re.escape(identifier) + r" (.+)")

    def observe(_seq, snapshot, end):
        events.extend((int(m[1]), m[2]) for m in pattern.finditer(snapshot, 0, end))

    errors = io.StringIO()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(errors):
        status = execute(str(round_dir), "sysctl kern.annibale.frames", observe)
    if status:
        raise RuntimeError(f"could not read the device log (rsh exit {status}): {errors.getvalue().strip()}")
    return events


def check_download(round_dir, ui, helper, identifier, port):
    printed = set()

    def wait_for(prefix, seconds, pid=None):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            events = probe_log(round_dir, identifier)
            for event in events:
                if event not in printed:
                    print(f"pid={event[0]} {event[1]}", flush=True)
                    printed.add(event)
            for sender, message in events:
                if (pid is None or pid == sender) and message.startswith(prefix):
                    return sender, message
            time.sleep(0.5)
        raise RuntimeError(f"did not see {prefix}")

    if port:
        listing = rsh(round_dir, helper, "list")
        bundle = next(line.split("\t", 1)[1] for line in listing.splitlines() if line.startswith(identifier + "\t"))
        rsh(round_dir, "bg", bundle + "/BackgroundURLSession", "--serve", identifier, str(port))
        server, _ = wait_for("server ready", 5)
    subprocess.run([*ui, "open", identifier], check=True, timeout=35)
    initial, _ = wait_for("client uid=501", 10)
    if not port:
        return wait_for("result=", 24, initial)[1] == "result=pass"

    _, submitted = wait_for("submitted task=", 3, initial)
    task = submitted.split("=", 1)[1]
    wait_for("server request received", 10, server)
    subprocess.run([*ui, "home"], check=True, timeout=25)
    wait_for("initial client exiting in background", 6, initial)
    if any(line.split() and line.split()[0] == str(initial) for line in rsh(round_dir, "ps").splitlines()):
        raise RuntimeError("initial client still present; held response was not released")
    print(f"pid={initial} absent before HTTP response", flush=True)
    rsh(round_dir, "notify", identifier)
    wait_for("server response sent", 5, server)
    resumed, result = wait_for("result=relaunch-", 24)
    if resumed in (initial, server) or result != "result=relaunch-pass":
        return False
    wait_for("launch event expected_session=1", 3, resumed)
    wait_for(f"download task={task} bytes=14 expected_body=1", 3, resumed)
    wait_for(f"complete task={task} status=200 error=none/0", 3, resumed)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("round", type=Path)
    parser.add_argument("--relaunch", action="store_true", help="reply only after the first client has exited")
    args = parser.parse_args()
    logs = args.round / "run"
    held = left_running(logs)
    if not (logs / "boot-unlocked").is_file() or ((logs / "reboot.json").exists() and not held):
        parser.error("requires a running cycle.py round after cold unlock")
    helper = "/annibale/bin/trollstorehelper"
    ui = [sys.executable, str(TOOLS / "ui.py"), str(args.round)]
    with tempfile.TemporaryDirectory(prefix="k90-urlsession-") as directory:
        stage = Path(directory)
        bundle = stage / "Payload/BackgroundURLSession.app"
        bundle.mkdir(parents=True)
        probe = bundle / "BackgroundURLSession"
        identifier = "local.hackios.download.p" + uuid.uuid4().hex
        port = 49152 + secrets.randbelow(16384) if args.relaunch else 0
        info = {
            "CFBundleExecutable": probe.name,
            "CFBundleIdentifier": identifier,
            "CFBundleName": "Background Download Probe",
            "CFBundlePackageType": "APPL",
            "CFBundleVersion": "1",
            "CFBundleSupportedPlatforms": ["iPhoneOS"],
            "MinimumOSVersion": "18.0",
            "UIDeviceFamily": [1],
            "UILaunchScreen": {},
        }
        if port:
            info["ProbePort"] = port
        (bundle / "Info.plist").write_bytes(plistlib.dumps(info))
        subprocess.run(["xcrun", "--sdk", "iphoneos", "clang", "-arch", "arm64e", "-fobjc-arc",
                        "-miphoneos-version-min=18.0", "-Wall", "-Wextra", "-Werror", "-framework", "Foundation",
                        "-framework", "UIKit",
                        str(HERE / "background-urlsession.m"), "-o", str(probe)], check=True)
        entitlements = stage / "entitlements.plist"
        entitlements.write_bytes(plistlib.dumps({"application-identifier": identifier}))
        subprocess.run(["codesign", "-s", "-", "-i", identifier, "--entitlements", str(entitlements),
                        str(bundle)], check=True)
        ipa = stage / "BackgroundURLSession.ipa"
        with zipfile.ZipFile(ipa, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in bundle.rglob("*"):
                if path.is_file():
                    archive.write(path, path.relative_to(stage).as_posix())
        subprocess.run([sys.executable, str(TOOLS / "install-ipa.py"), "-" if held else str(args.round), str(ipa)],
                       check=True, timeout=55)
        try:
            return 0 if check_download(args.round, ui, helper, identifier, port) else 1
        finally:
            try:
                subprocess.run([*ui, "home"], check=True, timeout=25)
            finally:
                print(rsh(args.round, helper, "remove", identifier), end="")


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RuntimeError as error:
        sys.exit(f"background-urlsession: {error}")
