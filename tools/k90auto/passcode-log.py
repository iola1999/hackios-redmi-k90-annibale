#!/usr/bin/env python3
"""Show Settings authentication events without printing credential data."""
import argparse
import json
from pathlib import Path
import re
import subprocess


PREDICATE = ('(process IN {"Preferences", "coreauthd", "LocalAuthenticationUIService"} AND subsystem IN '
             '{"com.apple.LocalAuthentication", "com.apple.PasscodeAndBiometricsSettings"}) OR '
             '(subsystem == "com.apple.SpringBoard.auth" AND category == "Controller") OR '
             '(process == "securityd" AND category == "SecCritical" AND eventMessage CONTAINS "aks_ref_key") OR '
             '(process == "securityd" AND category == "item" AND eventMessage BEGINSWITH "insert") OR '
             '(process == "passwordbreachd" AND category == "keychain") OR '
             'category == "PasswordBreachAwareness"')
CACHE_23G90 = "46E741B7-0E75-3F19-A308-0464F4140B00"
CALLS = {
    0x1A92E47E4: "credential encoding failed",
    0x23F656228: "passcode service completion",
    0x23F663910: "dismiss passcode prompt",
    0x2688D0EB4: "passcode validation failed",
    0x2688D46E8: "pop to Settings home",
    0x2688D0360: "passcode validation succeeded",
    0x2688B3F28: "passcode pane loaded",
    0x2688B6718: "starting passcode change",
    0x2688B6DD4: "keychain state updated",
    0x2688B6EE4: "passcode change request completed",
    0x1C170C6C0: "revoking authentication",
    0x1C16ECBB0: "authentication state changed",
    0x23F619F7C: "authentication UI reported success",
    0x1BAC0E9C8: "canary keychain item creation failed",
}


def describe(row):
    message = row.get("eventMessage") or ""
    fields = []
    if "credentialEncodingSeed" in message:
        fields.append("credentialEncodingSeed")
    caller = re.search(r"evaluateACL:.*?ContextProxy\[(\d+):", message, re.DOTALL)
    if caller:
        fields.append(f"evaluateACL caller={caller[1]}")
    if row.get("category") == "item":
        if message.startswith("inserted "):
            fields.append("keychain insert succeeded")
        elif message.startswith("insert failed"):
            fields.append("keychain insert failed")
    if row.get("category") == "keychain":
        fields.append("keychain request")
    if "aks_ref_key" in message:
        fields.append("aks_ref_key")
    fields.extend(re.findall(r"\b(?:rid:\d+|Code=-?\d+)\b", message))
    if row.get("senderImageUUID") == CACHE_23G90:
        address = 0x180000000 + row["senderProgramCounter"]
        fields.append(hex(address))
        if address in CALLS:
            fields.append(CALLS[address])
    if fields or row.get("messageType") in ("Error", "Fault"):
        if row.get("activityIdentifier") and (caller or row.get("category") in ("item", "keychain")):
            fields.append(f"activity={row['activityIdentifier']}")
        process = Path(row.get("processImagePath") or "").name or row["subsystem"]
        return f"{row['timestamp']} {process}[{row['processID']}] {row['messageType']} {' '.join(fields)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--start", required=True)
    parser.add_argument("--end", required=True)
    args = parser.parse_args()
    command = ["/usr/bin/log", "show", "--archive", args.archive, "--start", args.start,
               "--end", args.end, "--info", "--debug", "--style", "ndjson", "--predicate", PREDICATE]
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True) as records:
        for line in records.stdout:
            row = json.loads(line)
            if row.get("eventType") == "logEvent":
                result = describe(row)
                if result:
                    print(result)
        return records.wait()


if __name__ == "__main__":
    raise SystemExit(main())
