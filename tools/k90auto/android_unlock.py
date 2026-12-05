#!/usr/bin/env python3
"""Dismiss the Android keyguard and keep an unlocked screen awake while plugged in.

One PIN attempt is available on a recognized device PIN screen. Other prompts need manual input.
Select the phone with --serial or ANDROID_SERIAL.
"""

import argparse
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET


class UnlockError(Exception):
    pass


def adb_shell(serial, *args, stdin=None):
    # Older callers sometimes export a device PIN. Keep it out of child processes.
    env = os.environ.copy()
    env.pop("ANDROID_UNLOCK_PIN", None)
    result = subprocess.run(
        ["adb", "-s", serial, "shell", *args],
        env=env, input=stdin, capture_output=True, text=True, timeout=15, check=True,
    )
    return result.stdout.strip()


def require_sim_clear(serial):
    states = adb_shell(serial, "getprop", "gsm.sim.state").split(",")
    if any(state.strip() not in {"ABSENT", "LOADED", "READY"} for state in states):
        raise UnlockError("Check SIM status on the phone before continuing.")


def lock_state(serial):
    trust = adb_shell(serial, "dumpsys", "trust")
    current = [
        line for line in trust.splitlines()
        if line.lstrip().startswith("User ") and " (current):" in line
    ]
    if len(current) != 1:
        raise UnlockError("Could not confirm the current Android user.")
    header, status = current[0].rsplit(" (current):", 1)
    user = re.search(r"\(id=([0-9]+),[^)]*\)$", header)
    locked = re.findall(r"\bdeviceLocked=(\w+)", status)
    if not user or locked not in (["0"], ["1"]):
        raise UnlockError("Could not confirm the current user's lock state.")
    return user.group(1), locked == ["1"]


def require_unlocked(serial, user):
    require_sim_clear(serial)
    if lock_state(serial) != (user, False):
        raise UnlockError("Unlock the current user on the phone and run again.")
    window = adb_shell(serial, "dumpsys", "window")
    if set(re.findall(r'\bmDreamingLockscreen=(\w+)', window)) != {"false"}:
        raise UnlockError("Dismiss the lock screen on the phone and run again.")
    power = adb_shell(serial, "dumpsys", "power")
    if set(re.findall(r'\bmWakefulness=(\w+)', power)) != {"Awake"}:
        raise UnlockError("Wake the phone and run again.")


def require_device_pin_field(serial, user, expected_digits):
    require_sim_clear(serial)
    if lock_state(serial) != (user, True):
        raise UnlockError("The current user or lock state changed before input.")
    snapshot = adb_shell(serial, "uiautomator", "dump", "/dev/tty")
    end = snapshot.find("</hierarchy>")
    if end < 0:
        raise UnlockError("Could not read the lock screen controls.")
    try:
        tree = ET.fromstring(snapshot[:end + len("</hierarchy>")])
    except ET.ParseError:
        raise UnlockError("Could not read the lock screen controls.") from None
    nodes = list(tree.iter("node"))
    prefix = "com.android.systemui:id/"
    if any("puk" in node.get("resource-id", "").lower()
           or "sim" in node.get("resource-id", "").removeprefix(prefix).lower()
           for node in nodes):
        raise UnlockError("SIM controls are visible. Check the phone.")
    fields = [node for node in nodes if node.get("focused") == "true"]
    if len(fields) != 1:
        raise UnlockError("Could not confirm the focused device PIN field.")
    field = fields[0]
    if (field.get("package") != "com.android.systemui" or
            field.get("resource-id") != prefix + "pinEntry" or
            field.get("password") != "true" or field.get("enabled") != "true" or
            not any(parent.get("resource-id") == prefix + "keyguard_pin_view" and
                    parent.get("package") == "com.android.systemui" and field in parent.iter()
                    for parent in nodes) or field.get("text") is None or len(field.get("text")) != expected_digits):
        raise UnlockError("The focused control is not a confirmed device PIN field.")


def dismiss(serial, pin):
    require_sim_clear(serial)
    user, locked = lock_state(serial)
    if not locked:
        require_unlocked(serial, user)
        return user
    # WAKEUP is idempotent for an awake display. It does not submit the keyguard.
    adb_shell(serial, "input", "keyevent", "KEYCODE_WAKEUP")
    require_sim_clear(serial)
    if lock_state(serial)[0] != user:
        raise UnlockError("The active user changed.")
    adb_shell(serial, "wm", "dismiss-keyguard")
    state = lock_state(serial)
    if state == (user, True):
        if not pin:
            raise UnlockError("Unlock the current user on the phone or supply a device PIN.")
        require_device_pin_field(serial, user, 0)
        # Android shell input targets the current focus. The snapshot cannot reserve the field.
        adb_shell(serial, 'IFS= read -r pin && input text "$pin"', stdin=pin + "\n")
        time.sleep(0.5)
        if lock_state(serial) == (user, True):
            require_device_pin_field(serial, user, len(pin))
            adb_shell(serial, "input", "keyevent", "KEYCODE_ENTER")
            time.sleep(0.5)
    require_unlocked(serial, user)
    return user


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--serial", default=os.environ.get("ANDROID_SERIAL"))
    parser.add_argument("--pin", default=os.environ.get("ANDROID_UNLOCK_PIN"), help="Device lock PIN")
    args = parser.parse_args()
    if not args.serial or not args.serial.strip():
        print("Select a device with --serial or ANDROID_SERIAL.", file=sys.stderr)
        return 2

    if args.pin is not None and not re.fullmatch(r"[0-9]+", args.pin):
        print("The device PIN must contain only ASCII digits.", file=sys.stderr)
        return 2

    try:
        user = dismiss(args.serial, args.pin)
        adb_shell(args.serial, "settings", "put", "global", "stay_on_while_plugged_in", "3")
        adb_shell(args.serial, "settings", "--user", user, "put", "system", "screen_off_timeout", "1800000")
        stay = adb_shell(args.serial, "settings", "get", "global", "stay_on_while_plugged_in")
        timeout = adb_shell(args.serial, "settings", "--user", user, "get", "system", "screen_off_timeout")
        if stay != "3" or timeout != "1800000":
            raise UnlockError("Could not verify the screen power settings.")
        require_unlocked(args.serial, user)
    except UnlockError as exc:
        print(exc, file=sys.stderr)
        return 1
    except (subprocess.SubprocessError, OSError, UnicodeError):
        print("ADB could not complete the request. Check the device connection.", file=sys.stderr)
        return 1
    print("Screen awake and unlocked. Plugged-in power settings verified.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
