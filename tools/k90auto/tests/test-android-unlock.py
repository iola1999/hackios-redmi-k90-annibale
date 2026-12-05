#!/usr/bin/env python3
"""Exercise the Android unlock CLI with a fake adb process and synthetic lock states."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "android_unlock.py"
SERIAL = "fixture-device"
SECRET = "928401"
UNLOCKED = 'User "Owner" (id=0, flags=0x13) (current): deviceLocked=0, trustManaged=0'
LOCKED = UNLOCKED.replace("deviceLocked=0", "deviceLocked=1")
FIELD = ('<hierarchy><node package="com.android.systemui" resource-id="com.android.systemui:id/keyguard_pin_view">'
         '<node package="com.android.systemui" resource-id="com.android.systemui:id/pinEntry" '
         'password="true" focused="true" enabled="true" text=""/></node></hierarchy>')


FAKE = r'''
import json, os, pathlib, sys

serial, scenario, log = os.environ["TEST_SERIAL"], json.loads(os.environ["SCENARIO"]), pathlib.Path(os.environ["COMMAND_LOG"])
assert sys.argv[1:4] == ["-s", serial, "shell"]
assert "ANDROID_UNLOCK_PIN" not in os.environ
args = sys.argv[4:]
calls = log.read_text().splitlines()
with log.open("a") as stream:
    stream.write(json.dumps(args) + "\n")
if scenario.get("fail") == args:
    print("fixture-device fixture-private-value", file=sys.stderr)
    sys.exit(1)
if args == ["getprop", "gsm.sim.state"]:
    if any("wm" in cmd for cmd in calls) and "later_sim" in scenario:
        print(scenario["later_sim"])
    else:
        print(scenario["sim"])
elif args == ["input", "keyevent", "KEYCODE_WAKEUP"]:
    pass
elif args == ["uiautomator", "dump", "/dev/tty"]:
    if "uiautomator" in "".join(calls):
        print(scenario.get("after_field", scenario["field"].replace('text=""', 'text="******"')))
    else:
        print(scenario["field"])
elif args == ['IFS= read -r pin && input text "$pin"']:
    assert sys.stdin.read() == "928401\n"
elif args == ["input", "keyevent", "KEYCODE_ENTER"]:
    pass
elif args == ["wm", "dismiss-keyguard"]:
    pass
elif args == ["dumpsys", "trust"]:
    prior_reads = calls.count(json.dumps(args))
    if scenario.get("auto") and any("input text" in cmd for cmd in calls):
        print(scenario["unlocked"])
    elif scenario.get("unlock") and any("KEYCODE_ENTER" in cmd for cmd in calls):
        print(scenario["unlocked"])
    else:
        print(scenario.get("final_trust", scenario["trust"]) if prior_reads else scenario["trust"])
elif args == ["dumpsys", "power"]:
    print("mWakefulness=" + scenario["power"])
elif args == ["dumpsys", "window"]:
    print(scenario["window"])
elif args[:3] == ["settings", "put", "global"] or args[:4] == ["settings", "--user", scenario["id"], "put"]:
    pass
elif args == ["settings", "get", "global", "stay_on_while_plugged_in"]:
    print("3")
elif args == ["settings", "--user", scenario["id"], "get", "system", "screen_off_timeout"]:
    print(scenario.get("read_timeout", "1800000"))
else:
    sys.exit(17)
'''


class AndroidUnlockTests(unittest.TestCase):
    def invoke(self, options=(), **overrides):
        scenario = dict(sim="READY,ABSENT", window="mDreamingLockscreen=false", power="Awake",
                        id="0", trust=UNLOCKED, unlocked=UNLOCKED, field=FIELD)
        scenario.update(overrides)
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "adb"
            stub.write_text("#!" + sys.executable + "\n" + FAKE)
            stub.chmod(0o755)
            log = Path(tmp) / "calls"
            log.touch()
            serial = "explicit-target" if "--serial" in options else SERIAL
            env = {**os.environ, "PATH": tmp, "ANDROID_SERIAL": SERIAL, "TEST_SERIAL": serial,
                   "ANDROID_UNLOCK_PIN": SECRET, "SCENARIO": json.dumps(scenario), "COMMAND_LOG": str(log)}
            result = subprocess.run([sys.executable, str(SCRIPT), *options], env=env, text=True,
                                    capture_output=True, timeout=8)
            self.assertNotIn(SECRET, result.stderr + result.stdout + log.read_text())
            self.assertNotIn(serial, result.stderr + result.stdout)
            calls = [json.loads(line) for line in log.read_text().splitlines()]
            return result.returncode, calls

    def test_legacy_pin_is_not_forwarded(self):
        for options in (("--pin", SECRET), ("--pin=" + SECRET,)):
            rc, _ = self.invoke(options=options)
            self.assertEqual(rc, 0)
            rc, calls = self.invoke(options=options, sim="PUK_REQUIRED,ABSENT")
            self.assertNotEqual(rc, 0)
            self.assertEqual(calls, [["getprop", "gsm.sim.state"]])

    def test_device_pin_once(self):
        for auto in (True, False):
            with self.subTest(auto=auto):
                rc, calls = self.invoke(trust=LOCKED, unlock=True, auto=auto)
                self.assertEqual(rc, 0)
                self.assertEqual(sum("input text" in cmd[0] for cmd in calls), 1)
                self.assertEqual(calls.count(["input", "keyevent", "KEYCODE_ENTER"]), int(not auto))

    def test_unrecognized_focus_or_other_prompt(self):
        for field in ("broken", FIELD.replace("keyguard_pin_view", "keyguard_sim_puk_view"),
                      FIELD.replace('focused="true"', 'focused="false"'), FIELD.replace("pinEntry", "other"),
                      FIELD.replace('text=""', 'text="already-entered"')):
            with self.subTest(field=field):
                rc, calls = self.invoke(trust=LOCKED, field=field)
                self.assertNotEqual(rc, 0)
                self.assertFalse(any("input text" in cmd[0] or "KEYCODE_ENTER" in cmd or cmd[0] == "settings"
                                     for cmd in calls))
        for after in (FIELD.replace("keyguard_pin_view", "keyguard_sim_pin_view"), FIELD):
            rc, calls = self.invoke(trust=LOCKED, after_field=after)
            self.assertNotEqual(rc, 0)
            self.assertEqual(sum("input text" in cmd[0] for cmd in calls), 1)
            self.assertFalse(any("KEYCODE_ENTER" in cmd or cmd[0] == "settings" for cmd in calls))

    def test_sim_changes_after_dismiss(self):
        rc, calls = self.invoke(trust=LOCKED, later_sim="PIN_REQUIRED,ABSENT")
        self.assertNotEqual(rc, 0)
        self.assertFalse(any("input text" in cmd[0] or "KEYCODE_ENTER" in cmd or cmd[0] == "settings"
                             for cmd in calls))

    def test_invalid_pin(self):
        for invalid in ("１２３４", "abc", "3;echo", ""):
            rc, calls = self.invoke(options=("--pin", invalid))
            self.assertNotEqual(rc, 0)
            self.assertEqual(calls, [])

    def test_sim_locked_or_unknown(self):
        for sim in ("PUK_REQUIRED,ABSENT", "ABSENT,PIN_REQUIRED", "UNKNOWN", ""):
            with self.subTest(sim=sim):
                rc, calls = self.invoke(sim=sim)
                self.assertNotEqual(rc, 0)
                self.assertEqual(calls, [["getprop", "gsm.sim.state"]])

    def test_awake_and_locked_or_unconfirmed(self):
        for case in (dict(trust=LOCKED), dict(trust="deviceLocked=0"), dict(trust=UNLOCKED+"\n"+UNLOCKED),
                     dict(window=""), dict(window="mDreamingLockscreen=true"), dict(power="Asleep")):
            with self.subTest(case=case):
                rc, calls = self.invoke(**case)
                self.assertNotEqual(rc, 0)
                self.assertFalse(any(cmd[0] == "settings" for cmd in calls))

    def test_current_user_and_serial(self):
        other = UNLOCKED.replace(" (current):", ":")
        current = UNLOCKED.replace("id=0,", "id=10,")
        rc, calls = self.invoke(options=("--serial", "explicit-target"),
                                trust=other + "\n" + current, id="10")
        self.assertEqual(rc, 0)
        self.assertIn(["settings", "--user", "10", "put", "system", "screen_off_timeout", "1800000"], calls)
        rc, calls = self.invoke(trust=other + "\n" + current.replace("deviceLocked=0", "deviceLocked=1"))
        self.assertNotEqual(rc, 0)
        self.assertFalse(any(cmd[0] == "settings" for cmd in calls))

    def test_failures_are_reported(self):
        for case in (dict(trust=LOCKED, fail=["wm", "dismiss-keyguard"]), dict(fail=["dumpsys", "trust"]),
                     dict(fail=["settings", "put", "global", "stay_on_while_plugged_in", "3"]),
                     dict(read_timeout="15"), dict(final_trust=LOCKED),
                     dict(final_trust=UNLOCKED.replace("id=0,", "id=10,"))):
            with self.subTest(case=case):
                rc, _ = self.invoke(**case)
                self.assertNotEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
