#!/usr/bin/env python3
"""Offline checks for frame statistics, the unattended queue, and the runner's teardown."""
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock

from boot_clock_cases import BootClockCases

HERE = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("summary", HERE / "summary.py")
summary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(summary)

# The loader as run-auto.py meets it: one state, changed only by the commands the runner sends.
# FB_AFTER_STOP is what `oem stop` leaves behind -- hung-held is what a kernel that held the GPU
# reaches, and the sample taken before the stop still says running.
FAKE_FASTBOOT = r'''#!/usr/bin/env python3
import hashlib, json, os, pathlib, sys
args = sys.argv[1:]
lk_target = args[:2] == ["-s", "test-android"]
if args[:2] in (["-s", "xnuloader"], ["-s", "test-android"]):
    args = args[2:]
with pathlib.Path(os.environ["FB_LOG"]).open("a") as stream:
    stream.write(json.dumps(args) + "\n")
state_path = pathlib.Path(os.environ["FB_STATE"])
state = state_path.read_text().strip()


def say(text):
    # fastboot prints its own progress line after the bootloader's answer; a parser that takes
    # everything after the key would read that too.
    sys.stdout.write(text + "\nFinished. Total time: 0.000s\n")


if args == ["devices"]:
    seen_path = pathlib.Path(os.environ["FB_DEVICES"])
    seen = int(seen_path.read_text()) if seen_path.exists() else 0
    seen_path.write_text(str(seen + 1))
    gap = state_path.with_name("reset-sent").exists() and not os.environ.get("FB_NO_GAP") and seen == 0
    say("test-android\tfastboot" if state == "lk" else "" if gap else "xnuloader\tfastboot")
elif args[:1] == ["getvar"]:
    key = args[1]
    if lk_target:
        active = state_path.with_name("lk-active").exists()
        values = {"product": "annibale", "is-userspace": "no", "current-slot": "a" if active else "b",
                  "slot-retry-count:a": "7" if active else "5", "slot-unbootable:a": "no",
                  "slot-successful:a": "no", "slot-successful:b": "yes",
                  "slot-unbootable:b": os.environ.get("FB_B_UNBOOTABLE", "no")}
        say(key + ": " + values[key])
    elif key == "product":
        product_key = "FB_PRODUCT_AFTER_STOP" if state_path.with_name("stopped").exists() else "FB_PRODUCT"
        say("product: " + os.environ.get(product_key, "xnuloader"))
    elif key == "result":
        pending = state_path.with_name("stop-reads")
        if state == "running" and pending.exists():
            left = int(pending.read_text()) - 1
            if left > 0:
                pending.write_text(str(left))
            else:
                pending.unlink()
                state = os.environ["FB_AFTER_STOP"]
                state_path.write_text(state)
        drop_after = int(os.environ.get("FB_DROP_AFTER", "0"))
        if drop_after and state == "running":
            reads_path = state_path.with_name("result-reads")
            reads = int(reads_path.read_text()) if reads_path.exists() else 0
            reads_path.write_text(str(reads + 1))
            if reads >= drop_after:
                state = os.environ.get("FB_DROP_TO", "returned")
                state_path.write_text(state)
                if state.startswith("idle"):    # a loader that started again holds nothing
                    pathlib.Path(os.environ["FB_RAMDISK"]).write_text("idle 0 0 0")
        say("result: " + state)
    elif key == "boot-menu" and os.environ.get("FB_BOOT_MENU") == "error":
        say("FAILED (remote: unknown variable)")
    elif key == "boot-menu" and os.environ.get("FB_BOOT_MENU"):
        # a loader with the variable: its menu counts down from each start until oem recovery
        held = state_path.with_name("menu-held").exists()
        say("boot-menu: " + ("active" if state.startswith("idle") and not held else "off"))
    elif key == "build-id":
        say("build-id: " + os.environ.get("FB_BUILD_ID", "unknown"))
    elif key == "ramdisk-protocol":
        say("ramdisk-protocol: 1")
    elif key == "ramdisk-state":
        say("ramdisk-state: " + pathlib.Path(os.environ["FB_RAMDISK"]).read_text().strip())
        if "FB_TAMPER_TEMPLATE" in os.environ:
            with pathlib.Path(os.environ["FB_TAMPER_TEMPLATE"]).open("ab") as stream:
                stream.write(b"tampered after initial validation")
    elif key == "screen" and "FB_SCREEN" in os.environ:
        say("screen: " + os.environ["FB_SCREEN"])
    else:
        say(key + ": ")
elif args[:2] == ["oem", "run"]:
    first_run = state_path.with_name("first-run")
    if os.environ.get("FB_PANIC_FIRST") and not first_run.exists():
        first_run.touch()
        state_path.write_text("returned")
    else:
        state_path.write_text(os.environ.get("FB_AFTER_RUN", "running"))
    state_path.with_name("menu-held").unlink(missing_ok=True)   # an idle from now on is a new start
elif args[:2] == ["oem", "stop"]:
    state_path.with_name("stopped").touch()
    if "FB_AFTER_STOP_RAMDISK" in os.environ:
        pathlib.Path(os.environ["FB_RAMDISK"]).write_text(os.environ["FB_AFTER_STOP_RAMDISK"])
    # The loader only asks the kernel to stop. One that held the GPU stops answering, and the loader
    # reports hung-held after its own silence window, which FB_STOP_AFTER_READS stands in for.
    delay = int(os.environ.get("FB_STOP_AFTER_READS", "0"))
    if delay:
        state_path.with_name("stop-reads").write_text(str(delay))
    else:
        state_path.write_text(os.environ["FB_AFTER_STOP"])
elif args == ["oem", "recovery"] and os.environ.get("LOADER_IMAGE") and not state.startswith("idle"):
    say("FAILED (remote: kernel resources are unavailable for recovery)")
elif args == ["oem", "recovery"] and os.environ.get("FB_RECOVERY_REFUSED"):
    say("FAILED (remote: recovery refused)")
elif args == ["oem", "recovery"]:
    state_path.with_name("menu-held").touch()
    say("OKAY")
elif args == ["oem", "android"]:
    if os.environ.get("FB_ANDROID_REFUSED") or not state.startswith("returned "):
        say("FAILED (remote: kernel resources are unavailable for Android)")
    else:
        state_path.write_text("lk")
        say("OKAY")
elif lk_target and args == ["set_active", "a"]:
    state_path.with_name("lk-active").touch()
    say("OKAY")
elif lk_target and args[:1] == ["boot"]:
    state_path.with_name("reset-sent").touch()
    state_path.write_text("idle")
    pathlib.Path(os.environ["FB_RAMDISK"]).write_text("idle 0 0 0")
    pathlib.Path(os.environ["FB_DEVICES"]).write_text("0")
    say("OKAY")
elif args == ["oem", "ramdisk"]:
    pathlib.Path(os.environ["FB_RAMDISK"]).write_text("staging 0 0 0")
elif args[:1] == ["stage"]:
    image = pathlib.Path(args[1])
    ramdisk_path = pathlib.Path(os.environ["FB_RAMDISK"])
    if ramdisk_path.read_text().startswith("staging "):
        size = image.stat().st_size
        pathlib.Path(os.environ["FB_STAGE_LOG"]).write_text(f"{image} {size}\n")
        reported = size + int(os.environ.get("FB_STAGE_SIZE_DELTA", "0"))
        window = os.environ.get("FB_WINDOW", "180000000")
        ramdisk_path.write_text(f"ready {reported:x} {reported:x} {window}")
    else:
        state_path.with_name("payload-stage-sha").write_text(hashlib.sha256(image.read_bytes()).hexdigest())
elif args[:1] == ["reboot"]:
    if os.environ.get("FB_PANIC_FIRST"):
        import time
        time.sleep(1.05)  # The second attempt must sample a different UTC second.
    if "FB_REBOOT_RC" in os.environ:
        say("FAILED (remote: reset refused)")
        sys.exit(int(os.environ["FB_REBOOT_RC"]))
    state_path.with_name("reset-sent").touch()
    state_path.write_text(os.environ.get("FB_AFTER_REBOOT", "idle"))
    pathlib.Path(os.environ["FB_RAMDISK"]).write_text("idle 0 0 0")
elif args[:2] == ["oem", "sh"]:
    # what the loader answers to a command for annsh: the new mailbox number, as INFO and OKAY
    seq_path = state_path.with_name("cmd-seq")
    seq = int(seq_path.read_text()) + 1 if seq_path.exists() else 1
    seq_path.write_text(str(seq))
    say("(bootloader) %d\nOKAY [  0.000s]" % seq)
elif args[:1] == ["get_staged"]:
    target = pathlib.Path(args[1])
    seq_path = state_path.with_name("cmd-seq")
    if target.name.startswith("cmd-") and seq_path.exists():
        seq = int(seq_path.read_text())
        target.write_text("console log\nannsh %d start echo hi\nannsh %d| hi\nannsh %d exit 0 3 ms\n" % (seq, seq, seq))
    elif ".raw" in target.name and "FB_SHOT_BYTES" in os.environ:
        target.write_bytes(bytes(int(os.environ["FB_SHOT_BYTES"])))
    else:
        target.write_text(os.environ.get("FB_KERNEL_LOG", "console log\n"))
else:
    say("OKAY")
'''

def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            result.update(chunk)
    return result.hexdigest()


class ToolsTests(unittest.TestCase):
    def test_frame_buckets_exclude_gpu_wait_and_include_under_10_ms(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "sample"
            run = base / "run"
            run.mkdir(parents=True)
            (base / "manifest.json").write_text(json.dumps({"commit": "test", "cmdline": ""}))
            (run / "s000.log").write_text(
                "MiniIOMobileFramebuffer: 100 frames in 5000 ms (20 a second), 2000 us each in the driver, "
                "after 999999 us waiting for the GPU\n"
                "MiniIOMobileFramebuffer: from one frame to the next: 10 times under 10 ms, 20 under 18, "
                "30 under 26, 25 under 35, 15 longer (the longest 40 ms); half under 17 ms, "
                "95 in 100 under 18 ms; 0 pauses\n")
            result = summary.summarize(str(base))
            self.assertEqual(result["under18"], 30)
            self.assertEqual(result["mid"], 55)
            self.assertEqual(result["long"], 15)
            self.assertEqual(result["long_count"], 15)

    def test_summary_merges_overlapping_snapshots(self):
        """The harness pulls the loader's ring repeatedly, so a window the ring later dropped has to be
        read from the snapshot that still had it, and the overlapping part counted once."""
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory) / "sample"
            run = base / "run"
            run.mkdir(parents=True)
            (base / "manifest.json").write_text(json.dumps({"commit": "test", "cmdline": ""}))
            window = ("MiniIOMobileFramebuffer: 100 frames in 5000 ms (20 a second), 2000 us each in the driver, "
                      "after 0 us waiting for the GPU and, 90 of them, 8000 us for the next refresh; 0 swaps "
                      "waited for the frame before, 0 gave up; 3 swaps came a refresh late themselves\n"
                      "MiniIOMobileFramebuffer: from one frame to the next: 10 times under 10 ms, "
                      "20 under 18, 30 under 26, 25 under 35, 15 longer (the longest 86 ms); half under 17 ms, "
                      "95 in 100 under 18 ms; 0 pauses\n")
            filler = "".join(f"cpufreq: domain 1 in 30 s: 1017 MHz 100%; filler line {k}\n" for k in range(400))
            (run / "s000.log").write_text(window + filler)
            (run / "s001.log").write_text(filler + window.replace("100 frames in 5000 ms (20 a second)",
                                                                  "120 frames in 5000 ms (24 a second)"))
            result = summary.summarize(str(base))
            self.assertEqual(result["long_count"], 30)
            self.assertEqual(result["fps"], 22.0)
            self.assertEqual(result["under18"], 30)

    def run_queue(self, failed):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bins = root / "bin"
            bins.mkdir()
            marker = root / "runs"
            # Two kinds of python3 call reach this shim: the queue's own `python3 -c` that reads the
            # manifest guard, and the runner itself. Only the second one records a run, so `-c` goes
            # to the real interpreter.
            python = bins / "python3"
            python.write_text('#!/bin/bash\n'
                              'if [ "$1" = "-c" ]; then exec ' + sys.executable + ' "$@"; fi\n'
                              'echo "$2" >> "$QUEUE_MARKER"\n'
                              'exit "${QUEUE_EXIT:-0}"\n')
            fastboot = bins / "fastboot"
            fastboot.write_text('#!/bin/bash\necho "result: idle" >&2\n')
            for tool in (python, fastboot):
                tool.chmod(0o755)
            # Each run directory carries the manifest the queue reads back; a directory without one
            # is the case the guard refuses.
            for name in ("first", "second"):
                run_dir = root / name
                run_dir.mkdir()
                payload = run_dir / "payload.bin"
                payload.write_bytes(b"XNUP" + bytes(60))
                (run_dir / "manifest.json").write_text(json.dumps(
                    {"payload": {"path": str(payload), "sha256": digest(payload)}}) + "\n")
            env = dict(os.environ, PATH=str(bins) + os.pathsep + os.environ["PATH"],
                       QUEUE_MARKER=str(marker), QUEUE_EXIT=str(7 if failed else 0))
            result = subprocess.run(["bash", str(HERE / "run-queue.sh"), str(root / "first"), str(root / "second")],
                                    env=env, capture_output=True, text=True)
            return result, marker.read_text().splitlines()

    def test_failed_run_stops_queue_even_if_loader_is_idle(self):
        result, runs = self.run_queue(True)
        self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
        self.assertEqual(len(runs), 1)

    def test_successful_runs_continue(self):
        result, runs = self.run_queue(False)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(runs), 2)


class CommandBoundsTests(unittest.TestCase):
    def test_rsh_rejects_cr_or_oversized_inbox_before_creating_request(self):
        spec = importlib.util.spec_from_file_location("rsh_mod", HERE / "rsh.py")
        rsh_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rsh_mod)
        for command in ("echo\rhi", "   ", "x" * ((1 << 20) + 1)):
            with self.subTest(len=len(command)), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "run").mkdir()
                with unittest.mock.patch.object(sys, "argv", [str(HERE / "rsh.py"), str(root), command]):
                    rc = rsh_mod.main()
                self.assertEqual(rc, 2)
                self.assertEqual(list((root / "run").iterdir()), [])

    def test_annsh_inbox_and_4096_env_buffer_on_host(self):
        annsh_dir = HERE.parents[1] / "hackios-xnu-userland/userland/src/apps"
        annsh_src = (annsh_dir / "annsh.c").read_text()
        body = annsh_src.split("int\nmain(void)\n{")[0]
        harness = (
            "#define sysctlbyname test_sysctlbyname\n"
            "#include <errno.h>\n#include <stdint.h>\n#include <stdio.h>\n#include <stdlib.h>\n#include <string.h>\n"
            "static char fake_env[4096];\n"
            "static char last_emitted[8192];\n"
            "static unsigned char fake_inbox[8192];\n"
            "static size_t fake_inbox_len;\n"
            "static int test_sysctlbyname(const char *name, void *oldp, size_t *oldlenp, void *newp, size_t newlen) {\n"
            "    if (strcmp(name, \"kern.annibale.env\") == 0) {\n"
            "        if (oldp && oldlenp) { size_t n = strlen(fake_env); if (n > *oldlenp) return -1; memcpy(oldp, fake_env, n); *oldlenp = n; }\n"
            "        if (newp) { if (newlen > sizeof(fake_env)) { errno = ENOMEM; return -1; } memcpy(fake_env, newp, newlen); }\n"
            "        return 0;\n"
            "    }\n"
            "    if (strcmp(name, \"kern.annibale.inbox\") == 0) {\n"
            "        if (oldlenp && !oldp) { *oldlenp = fake_inbox_len; return 0; }\n"
            "        if (oldp && oldlenp) { memcpy(oldp, fake_inbox, fake_inbox_len); *oldlenp = fake_inbox_len; return 0; }\n"
            "    }\n"
            "    errno = ENOENT; return -1;\n"
            "}\n"
            "#undef sysctlbyname\n"
            + body.replace("sysctlbyname(", "test_sysctlbyname(").replace(
                "write(2, line, (size_t)n + 1);",
                "do { memcpy(last_emitted, line, (size_t)n); last_emitted[n] = 0; } while (0);")
            + "\nint main(void) {\n"
            "    uint64_t seq = 1;\n"
            "    char script[3000];\n"
            "    size_t off = (size_t)snprintf(script, sizeof(script), \"# comment\\nsetenv \");\n"
            "    for (int i = 0; i < 60; i++) off += (size_t)snprintf(script + off, sizeof(script) - off, \"SpringBoard:K%d=%d \", i, i);\n"
            "    off += (size_t)snprintf(script + off, sizeof(script) - off, \"\\naddenv backboardd:EXTRA=1\\n\");\n"
            "    memcpy(fake_inbox, &seq, 8);\n"
            "    memcpy(fake_inbox + 8, script, off);\n"
            "    fake_inbox_len = 8 + off;\n"
            "    char cmd1[] = \"inbox\";\n"
            "    if (run(cmd1) != 0) return 10;\n"
            "    if (strlen(fake_env) < 1100 || strstr(fake_env, \"backboardd:EXTRA=1\") == NULL) return 11;\n"
            "    if (strlen(last_emitted) < 1100 || strstr(last_emitted, \"backboardd:EXTRA=1\") == NULL) return 14;\n"
            "    char cmd2[] = \"inbox\";\n"
            "    if (run(cmd2) == 0) return 12; /* duplicate seq must fail */\n"
            "    seq = 2;\n"
            "    memcpy(fake_inbox, &seq, 8);\n"
            "    fake_inbox[8] = 'p'; fake_inbox[9] = 's'; fake_inbox[10] = 0; fake_inbox_len = 11;\n"
            "    char cmd3[] = \"inbox\";\n"
            "    if (run(cmd3) == 0) return 13; /* binary NUL payload must be refused */\n"
            "    return 0;\n"
            "}\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            (tmp / "test_annsh.c").write_text(harness)
            subprocess.run(["cc", "-O1", "-Wall", "-Wno-unused-function", "-I", str(annsh_dir),
                            "-o", str(tmp / "test_annsh"), str(tmp / "test_annsh.c")], check=True)
            res = subprocess.run([str(tmp / "test_annsh")], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, res.stderr)

    def test_rsh_routes_long_or_multiline_commands_via_inbox_push(self):
        for command in ("setenv " + "SpringBoard:FOO=1 " * 20, "ps\nls /annibale/bin"):
            with self.subTest(command=command[:24]), tempfile.TemporaryDirectory() as directory:
                base = Path(directory)
                run = base / "run"
                run.mkdir()
                (run / "cmd-7.log").write_text("annsh 7 start inbox\nannsh 7| inbox-ok\nannsh 7 exit 0 4 ms\n")
                captured = {}

                def worker_fn():
                    deadline = time.monotonic() + 5
                    while time.monotonic() < deadline:
                        pushes = list(run.glob("push-request-*.txt"))
                        if pushes and "pushed" not in captured:
                            staged_path = Path(pushes[0].read_text().strip())
                            captured["pushed"] = staged_path.read_text()
                            reply = pushes[0].name.replace("push-request-", "push-reply-").replace(".txt", ".json")
                            pushes[0].unlink()
                            (run / reply).write_text(json.dumps({"ok": True, "output": "OKAY"}))
                        cmds = list(run.glob("cmd-request-*.txt"))
                        if cmds:
                            captured["wire"] = cmds[0].read_text().strip()
                            reply = cmds[0].name.replace("cmd-request-", "cmd-reply-").replace(".txt", ".json")
                            cmds[0].unlink()
                            (run / reply).write_text(json.dumps({"seq": 7, "rc": 0, "output": "(bootloader) 7"}))
                            return
                        time.sleep(0.01)

                worker = threading.Thread(target=worker_fn)
                worker.start()
                try:
                    result = subprocess.run([sys.executable, str(HERE / "rsh.py"), str(base), command],
                                            env=dict(os.environ, RSH_OUTPUT_TIMEOUT="2"),
                                            capture_output=True, text=True, timeout=8)
                finally:
                    worker.join(timeout=6)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("inbox-ok", result.stdout)
                self.assertEqual(captured.get("wire"), "inbox")
                self.assertEqual(captured.get("pushed"), command.strip() + "\n")

    def test_verify_userland_equiv_catches_stripped_root_entitlements(self):
        spec = importlib.util.spec_from_file_location("verify_equiv", HERE / "verify-userland-equiv.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        macho = {"magic": "0xfeedfacf", "cputype": "0x0100000c", "cpusubtype": "0x80000002", "filetype": 2}
        baseline = {
            "targets": {"helper": {"macho": macho, "symbols": [], "dylibs": [], "entitlements_sha256": "abcd1234" * 8}},
            "root_files": {"bin/helper": {"macho": macho, "entitlements_sha256": "abcd1234" * 8, "sha256": "11" * 32}},
            "images": {},
        }
        stripped = {
            "targets": {"helper": {"macho": macho, "symbols": [], "dylibs": [], "entitlements_sha256": "abcd1234" * 8}},
            "root_files": {"bin/helper": {"macho": macho, "entitlements_sha256": "", "sha256": "22" * 32}},
            "images": {},
        }
        ok, diffs = mod.compare_baselines(baseline, stripped)
        self.assertFalse(ok)
        self.assertTrue(any("root/bin/helper: entitlements digest mismatch" in d for d in diffs), diffs)
        self.assertTrue(any("staged entitlements mismatch vs obj/helper" in d for d in diffs), diffs)

    def test_runner_checks_raw_request_utf8_length_before_usb(self):
        tree = ast.parse((HERE / "run-auto.py").read_text())
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "serve_commands")
        for command, allowed in (("x" * 119, True), ("你" * 39, True),
                                 ("x" * 120, False), ("你" * 40, False), ("echo\nhi", False)):
            with self.subTest(bytes=len(command.encode("utf-8"))), tempfile.TemporaryDirectory() as directory:
                run = Path(directory)
                (run / "cmd-request-test.txt").write_text(command + "\n")
                sent = []

                def call(args, *_):
                    sent.append(args)
                    return {"rc": 0, "output": "(bootloader) 9\nOKAY\n"}

                namespace = {"run": run, "call": call, "json": json, "re": __import__("re"),
                             "time": time, "CMD_FOLLOW_SECONDS": (2, 5, 10, 18), "command_reads": [],
                             "follow_command": lambda seq: False}
                exec(compile(ast.Module(body=[function], type_ignores=[]), "run-auto.py", "exec"), namespace)
                namespace["serve_commands"]()
                reply = json.loads((run / "cmd-reply-test.json").read_text())
                self.assertEqual(reply["seq"], 9 if allowed else None)
                self.assertEqual(sent, [["oem", "sh", command]] if allowed else [])

    def test_runner_follows_a_quick_command_until_its_end_line(self):
        tree = ast.parse((HERE / "run-auto.py").read_text())
        function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "follow_command")
        for end_after, expected in ((2, True), (None, False)):
            with self.subTest(end_after=end_after), tempfile.TemporaryDirectory() as directory:
                run = Path(directory)
                reads = []

                def call(args, *_):
                    if args[0] == "get_staged":
                        reads.append(args)
                        done = end_after is not None and len(reads) >= end_after
                        Path(args[1]).write_text("annsh 9 out\n" + ("annsh 9 exit 0 3 ms\n" if done else ""))
                    return {"rc": 0, "output": "OKAY\n"}

                namespace = {"run": run, "call": call, "re": __import__("re"), "time": time,
                             "CMD_FAST_FOLLOW": 1.0}
                exec(compile(ast.Module(body=[function], type_ignores=[]), "run-auto.py", "exec"), namespace)
                self.assertEqual(namespace["follow_command"](9), expected)
                if expected:
                    self.assertEqual(len(reads), 2)
                else:
                    self.assertGreaterEqual(len(reads), 3)


class RshTests(unittest.TestCase):
    def invoke(self, snapshots, output_wait=2):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            run = base / "run"
            run.mkdir()
            (run / "cmd-7.log").write_text("annsh 7 start\nannsh 7| waiting\n")
            for name, body in snapshots.items():
                (run / name).write_text(body)

            def reply():
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    requests = list(run.glob("cmd-request-*.txt"))
                    if requests:
                        name = requests[0].name.replace("cmd-request-", "cmd-reply-").replace(".txt", ".json")
                        (run / name).write_text(json.dumps({"seq": 7, "rc": 0, "output": "(bootloader) 7"}))
                        return
                    time.sleep(0.01)

            worker = threading.Thread(target=reply)
            worker.start()
            try:
                result = subprocess.run([sys.executable, str(HERE / "rsh.py"), str(base), "echo", "hi"],
                                        env=dict(os.environ, RSH_OUTPUT_TIMEOUT=str(output_wait)),
                                        capture_output=True, text=True, timeout=8)
            finally:
                worker.join(timeout=6)
            self.assertFalse(worker.is_alive())
            return result

    def test_late_native_completion_in_periodic_snapshot(self):
        for status in (0, 1):
            with self.subTest(status=status):
                result = self.invoke({"s037.log": f"annsh 7| finished\nannsh 7 exit {status} 24035 ms\n"})
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn("finished", result.stdout)
                self.assertIn(f"exit {status} after 24035 ms", result.stderr)

    def test_output_after_another_process_unfinished_line_is_kept(self):
        # kernel-12377-s2h-s2h cmd-63.log: an os_log line stopped after its timestamp
        result = self.invoke({"s037.log": "2026-11-29 21:43:57.annsh 7| pull: push 16, 15728640 bytes\n"
                                          "tl: x 1.annsh 7 exit 0 70 ms\nannsh 17 exit 1 1 ms\n"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "pull: push 16, 15728640 bytes\n")
        self.assertIn("exit 0 after 70 ms", result.stderr)

    def test_snapshot_number_is_compared_as_an_integer(self):
        result = self.invoke({"s999.log": "annsh 8 exit 9 1 ms\n",
                              "s1000.log": "annsh 7| latest\nannsh 7 exit 0 24035 ms\n"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("latest", result.stdout)

    def test_another_sequence_cannot_complete_the_request(self):
        result = self.invoke({"s037.log": "annsh 8| other\nannsh 8 exit 0 24035 ms\n"}, output_wait=1)
        self.assertEqual(result.returncode, 3)
        self.assertNotIn("other", result.stdout)

    def direct(self, target_of):
        """Run rsh.py uname against a fake fastboot; TARGET_OF(root) gives the ROUND_DIR argument."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            bins = root / "bin"
            bins.mkdir()
            fb_log = root / "fb.jsonl"
            fb = bins / "fastboot"
            fb.write_text(
                "#!/usr/bin/env python3\n"
                "import json, pathlib, sys\n"
                f"pathlib.Path({str(fb_log)!r}).open('a').write(json.dumps(sys.argv[1:]) + '\\n')\n"
                "if sys.argv[3:] == ['oem', 'sh uname']:\n"
                "    print('(bootloader) 42\\nOKAY')\n"
                "elif sys.argv[3] == 'get_staged':\n"
                "    pathlib.Path(sys.argv[4]).write_text('annsh 42 start\\nannsh 42| Darwin\\nannsh 42 exit 0 2 ms\\n')\n"
            )
            fb.chmod(0o755)
            env = dict(os.environ, PATH=str(bins) + os.pathsep + os.environ["PATH"])
            result = subprocess.run([sys.executable, str(HERE / "rsh.py"), target_of(root), "uname"],
                                    env=env, capture_output=True, text=True, timeout=8)
            calls = [json.loads(line) for line in fb_log.read_text().splitlines()] if fb_log.exists() else []
            return result, calls

    @staticmethod
    def finished_round(root, left):
        run = root / "round/run"
        run.mkdir(parents=True)
        (run / "reboot.json").write_text(json.dumps({"left": left}))
        return str(root / "round")

    def test_direct_dash_mode_strips_dash_and_cleans_tmp_log(self):
        result, calls = self.direct(lambda root: "-")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Darwin\n")
        self.assertIn(["-s", "xnuloader", "oem", "sh uname"], calls)
        self.assertEqual(list(Path("/tmp").glob("rsh-direct-42-*.log")), [])

    def test_round_left_running_is_reached_directly(self):
        result, calls = self.direct(lambda root: self.finished_round(root, "running-held"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "Darwin\n")
        self.assertIn(["-s", "xnuloader", "oem", "sh uname"], calls)

    def test_round_back_at_the_loader_is_refused_without_fastboot(self):
        result, calls = self.direct(lambda root: self.finished_round(root, "idle"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("is not a running round", result.stderr)
        self.assertEqual(calls, [])


class FetchTests(unittest.TestCase):
    def test_fetch_retries_on_console_dropped_line_and_succeeds(self):
        import base64
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tools = root / "tools"
            tools.mkdir()
            shutil.copy(HERE / "fetch.py", tools / "fetch.py")
            payload = bytes(range(96))
            b0 = base64.b64encode(payload[:48]).decode()
            b1 = base64.b64encode(payload[48:]).decode()
            attempts = root / "attempts"
            fake_rsh = tools / "rsh.py"
            fake_rsh.write_text(
                "#!/usr/bin/env python3\n"
                "import pathlib, sys\n"
                "if 'outbox' in sys.argv:\n"
                "    sys.exit(2)\n"
                f"p = pathlib.Path({str(attempts)!r})\n"
                "n = int(p.read_text()) + 1 if p.exists() else 1\n"
                "p.write_text(str(n))\n"
                "if n == 1:\n"
                f"    print('cat 48 {b1}\\ncat end 96 next 96')\n"
                "elif n == 2:\n"
                f"    print('cat 0 {b0}')\n"
                "else:\n"
                f"    print('cat 0 {b0}\\ncat 48 {b1}\\ncat end 96 next 96')\n"
            )
            fake_rsh.chmod(0o755)
            out = root / "out.bin"
            result = subprocess.run([sys.executable, str(tools / "fetch.py"), "-", "/var/tmp/x", str(out)],
                                    capture_output=True, text=True, timeout=8)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(out.read_bytes(), payload)
            self.assertEqual(int(attempts.read_text()), 3)


    def test_fetch_takes_the_outbox_when_nothing_else_uses_the_device(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            tools = root / "tools"
            tools.mkdir()
            shutil.copy(HERE / "fetch.py", tools / "fetch.py")
            payload = bytes(range(256)) * 3
            (tools / "rsh.py").write_text(
                "import sys\n"
                "assert sys.argv[2:] == ['outbox', '/var/tmp/x'], sys.argv\n"
                f"print('outbox /var/tmp/x: {len(payload)} of {len(payload)} bytes')\n")
            (root / "payload").write_bytes(payload)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            fake = bin_dir / "fastboot"
            # the last oem command decides what get_staged hands over: the log, or the staged bytes
            fake.write_text(
                "#!/usr/bin/env python3\n"
                "import pathlib, shutil, sys\n"
                f"root = pathlib.Path({str(root)!r})\n"
                "args = sys.argv[3:]\n"
                "if args[0] == 'oem':\n"
                "    (root / 'last').write_text(args[1])\n"
                "elif args[0] == 'get_staged':\n"
                "    last = (root / 'last').read_text()\n"
                "    if last == 'log':\n"
                f"        pathlib.Path(args[1]).write_text('outbox: {len(payload)} bytes for the host at 0xa1b2c000\\n')\n"
                f"    elif last == 'stage a1b2c000 {len(payload):x}':\n"
                "        shutil.copy(root / 'payload', args[1])\n"
                "    else:\n"
                "        sys.exit(1)\n")
            fake.chmod(0o755)
            out = root / "out.bin"
            env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}")
            result = subprocess.run([sys.executable, str(tools / "fetch.py"), "-", "/var/tmp/x", str(out)],
                                    capture_output=True, text=True, timeout=8, env=env)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(out.read_bytes(), payload)
            self.assertIn("(outbox)", result.stdout)


class RunAutoTests(BootClockCases, unittest.TestCase):
    """run-auto.py against a loader stand-in: what the teardown leaves behind, and what it stages."""

    MAX_BOOT_IMAGE = 64 * 1024 * 1024
    CMDLINE = "rootdev=md0 root_apfs=ufs_darwin ufs=2 ufs_native=1"

    def prepare(self, root, boot_bytes=4096, payload_entry=None, legacy=False, boot_sha256=None,
                cmdline=None, manifest_cmdline=None, memsize=None):
        cmdline = self.CMDLINE if cmdline is None else cmdline
        manifest_cmdline = cmdline if manifest_cmdline is None else manifest_cmdline
        for path in ("tools/k90auto", "bin", "hackios-xnu-kernel/tools", "hackios-xnu-kernel/out",
                     "hackios-xnu-kernel/userland", "run-dir"):
            (root / path).mkdir(parents=True, exist_ok=True)
        for name in ("run-auto.py", "frame_watchdog.py", "boot_profile.py"):
            shutil.copy(HERE / name, root / "tools/k90auto" / name)
        (root / "hackios-xnu-kernel/xnuloader").mkdir()
        (root / "hackios-xnu-kernel/xnuloader/wifi_mac.py").symlink_to(
            HERE.parents[1] / "hackios-xnu-kernel/xnuloader/wifi_mac.py")
        shutil.copy(HERE / "recover-loader.py", root / "tools/k90auto/recover-loader.py")
        shutil.copy(HERE / "round-run.py", root / "tools/k90auto/round-run.py")
        shutil.copy(HERE / "screenrec.py", root / "tools/k90auto/screenrec.py")
        shutil.copy(HERE / "shotraw.py", root / "tools/k90auto/shotraw.py")
        for name, body in (("fastboot", FAKE_FASTBOOT), ("adb", "#!/bin/bash\nexit 0\n")):
            (root / "bin" / name).write_text(body)
            (root / "bin" / name).chmod(0o755)
        payload = root / "hackios-xnu-kernel/out/payload.bin"
        ramdisk = root / "hackios-xnu-kernel/out/ramdisk.img"
        ramdisk.write_bytes(b"XNUR" + bytes(60))
        entries = [("kernel", b"kernel"), ("ramdisk", ramdisk.read_bytes()),
                   ("cmdline", cmdline.encode() + b"\0")]
        if memsize is not None:
            entries.append(("memsize", memsize.encode() + b"\0"))
        if payload_entry:
            entries.append((payload_entry, b"legacy resident image"))
        body = b"".join(struct.pack("<16sII", name.encode(), len(data), 0) + data +
                        bytes(-len(data) % 16) for name, data in entries) + bytes(24)
        payload.write_bytes(struct.pack("<II", 0x50554E58, len(body)) + body)
        boot_image = root / "hackios-xnu-kernel/userland/flashboot.apfs"
        with boot_image.open("wb") as stream:
            stream.truncate(boot_bytes)
        record = {"payload": {"path": "hackios-xnu-kernel/out/payload.bin", "bytes": payload.stat().st_size,
                              "sha256": digest(payload)},
                  "ramdisk": {"path": "hackios-xnu-kernel/out/ramdisk.img", "bytes": ramdisk.stat().st_size,
                              "sha256": digest(ramdisk)},
                  "cmdline": manifest_cmdline}
        if not legacy:
            record["root_apfs"] = "ufs_darwin"
            record["resident_boot"] = {
                "path": "hackios-xnu-kernel/userland/flashboot.apfs", "bytes": boot_bytes,
                "sha256": boot_sha256 or digest(boot_image)}
        else:
            record["system"] = {"path": "hackios-xnu-kernel/userland/system.apfs", "bytes": boot_bytes,
                                 "sha256": "0" * 64}
        (root / "run-dir/manifest.json").write_text(json.dumps(record, indent=2) + "\n")
        return root / "run-dir"

    def invoke(self, root, base, runner="run-auto.py", **extra):
        (root / "state").write_text(extra.pop("FB_INITIAL_STATE", "idle"))
        (root / "ramdisk").write_text(extra.pop("FB_INITIAL_RAMDISK", "idle 0 0 0"))
        env = dict(os.environ, PATH=str(root / "bin") + os.pathsep + os.environ["PATH"],
                   FB_LOG=str(root / "fastboot.jsonl"), FB_STATE=str(root / "state"),
                   FB_RAMDISK=str(root / "ramdisk"), FB_DEVICES=str(root / "devices"),
                   FB_STAGE_LOG=str(root / "stage.log"), FB_AFTER_STOP="hung-held", K90_STOP_WAIT="6")
        env.update({k: str(v) for k, v in extra.items()})
        return subprocess.run([sys.executable, str(root / "tools/k90auto" / runner), str(base), "1"],
                              env=env, capture_output=True, text=True, cwd=root, timeout=180)

    def sent(self, root):
        log = root / "fastboot.jsonl"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def teardown_case(self, **extra):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            result = self.invoke(root, base, **extra)
            summary = json.loads((base / "run/reboot.json").read_text())
            return result, summary, self.sent(root), sorted(p.name for p in (base / "run").iterdir())

    def test_freeze_uses_mach_timestamps_from_known_fields(self):
        frames = ("tl: v 42 ready 11000000 shown 11100000 done 11200000\n"
                  "tl: td 17 tid 9 bt+ 34 301000000\n"
                  "tl: l 42 at 11210000 frame 500000000 source ctl_flush\n")
        with self.subTest("live frame after a thread dump"):
            result, summary, _, _ = self.teardown_case(FB_KERNEL_LOG=frames)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("frozen", summary)
        with self.subTest("touch continues while frames stop"):
            result, summary, _, _ = self.teardown_case(
                FB_KERNEL_LOG=frames + "tl: p 2 0 32 64 at 33200000\n")
            self.assertEqual(summary["frozen"]["frame_trailing_seconds"], 22.0)
            self.assertNotEqual(result.returncode, 0)

    def test_stop_into_hung_held_saves_the_log_and_resets(self):
        """The documented cold reset preserves logs before clearing a hung kernel's resources."""
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="hung-held")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(summary["left"], "hung-held")
        self.assertIn("hung-held.log", files)
        self.assertIn(["oem", "log"], sent)
        self.assertIn(["reboot"], sent)
        self.assertEqual([summary["mode"], summary["off_seen"]], ["loader", True])
        self.assertIn("result: idle", summary["status"])

    def test_a_region_the_kernel_names_is_saved_before_the_reset(self):
        log = "console log\npcie: rddm: copied for the host; fetch: rddm 0x8a1200000 0x780000\n"
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="hung-held", FB_KERNEL_LOG=log)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("rddm.bin", files)
        stage = sent.index(["oem", "stage", "8a1200000", "780000"])
        self.assertLess(stage, sent.index(["reboot"]))

    def test_stop_into_returned_saves_the_log_and_resets(self):
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="returned")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(summary["left"], "returned")
        self.assertIn("returned.log", files)
        self.assertIn(["reboot"], sent)

    def test_held_return_fails_the_round_even_when_recovery_succeeds(self):
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="returned-held 20 0")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(summary["left"], "returned-held")
        self.assertEqual(summary["failed"]["state"], "returned-held")
        self.assertTrue(summary["ready_for_next_run"])
        self.assertIn("returned-held.log", files)
        self.assertIn(["reboot"], sent)

    def test_kernel_that_leaves_running_mid_run_stops_the_queue(self):
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="returned", FB_DROP_AFTER="1",
                                                          FB_DROP_TO="returned")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(summary["failed"]["state"], "returned")
        self.assertIn("returned.log", files)
        self.assertIn(["reboot"], sent)

    def test_an_idle_loader_is_left_alone(self):
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="idle")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual([summary["left"], summary["mode"], summary["off_seen"]], ["idle", "loader", False])
        self.assertFalse(summary["ready_for_next_run"])
        self.assertNotIn(["reboot"], sent)
        self.assertIn("result: idle", summary["status"])

    def test_a_restart_into_the_boot_menu_is_held_and_recorded(self):
        """Round s1a: the device reset early in the kernel's start and came back in its boot menu, whose
        idle the teardown took for a loader never left; the menu then booted boot_a by itself."""
        menu, recovery = ["getvar", "boot-menu"], ["oem", "recovery"]
        for config in ({"FB_DROP_AFTER": "1", "FB_DROP_TO": "idle"},
                       {"FB_AFTER_STOP": "idle", "FB_AFTER_STOP_RAMDISK": "idle 0 0 0"}):
            with self.subTest(config=config):
                result, summary, sent, files = self.teardown_case(FB_BOOT_MENU="1", **config)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("RESTARTED", result.stdout)
                self.assertTrue(summary["restarted"])
                self.assertIn(summary["failed"]["state"], ("idle", "restarted"))
                self.assertEqual([summary["left"], summary["mode"], summary["reset"]], ["idle", "loader", False])
                # held once before staging (the menu of the start), once after the restart
                started = sent.index(["oem", "run"])
                self.assertIn(recovery, sent[:started])
                self.assertIn(menu, sent[started:])
                self.assertIn(recovery, sent[started:])
                self.assertTrue(summary["ready_for_next_run"])
                self.assertNotIn(["reboot"], sent)

    def test_a_boot_menu_that_refuses_recovery_is_not_staged_over(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = self.invoke(root, self.prepare(root), FB_BOOT_MENU="1", FB_RECOVERY_REFUSED="1")
            sent = self.sent(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("boot menu did not end", result.stderr)
        self.assertFalse(any(args[:1] == ["stage"] for args in sent))

    def test_an_idle_without_a_boot_menu_reading_keeps_the_earlier_teardown(self):
        for menu in ("error", ""):
            with self.subTest(menu=menu):
                result, summary, sent, files = self.teardown_case(
                    FB_BOOT_MENU=menu, FB_AFTER_STOP="idle", FB_AFTER_STOP_RAMDISK="idle 0 0 0")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse(summary["restarted"])
                self.assertEqual([summary["left"], summary["mode"]], ["idle", "loader"])
                self.assertNotIn(["oem", "recovery"], sent)

    def test_final_idle_requires_complete_state_and_product(self):
        for config in ({"FB_AFTER_STOP": "idle 1 0"},
                       {"FB_AFTER_STOP": "idle 0 1"},
                       {"FB_AFTER_STOP": "idle 0 0 extra"},
                       {"FB_AFTER_STOP": "idle", "FB_PRODUCT_AFTER_STOP": "annibale"}):
            with self.subTest(config=config):
                result, summary, sent, files = self.teardown_case(
                    FB_AFTER_STOP_RAMDISK="idle 0 0 0", **config)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertFalse(summary["ready_for_next_run"])
                self.assertNotIn(["reboot"], sent)

    def test_unknown_stop_state_is_preserved_without_reset(self):
        result, summary, sent, files = self.teardown_case(
            FB_AFTER_STOP="idle\nresult: running 0 0")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(summary["left"], "unknown")
        self.assertFalse(summary["ready_for_next_run"])
        self.assertNotIn(["reboot"], sent)

    def test_unsupported_states_preserve_logs_without_reset_or_memory_staging(self):
        for state in ("not-started 0 0", "reset-failed 1 0", "stop-failed 5 0", "unknown-state"):
            with self.subTest(state=state):
                result, summary, sent, files = self.teardown_case(FB_AFTER_STOP=state)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertFalse(summary["reset"])
                self.assertFalse(summary["ready_for_next_run"])
                self.assertIn(state.split()[0] + ".log", files)
                self.assertNotIn(["reboot"], sent)
                self.assertFalse(any(command[:2] == ["oem", "stage"] for command in sent))

    def test_incomplete_return_status_does_not_reset(self):
        for state in ("returned 12 1", "returned 12 0 extra", "returned not-hex 0", "hung-held 0 bad"):
            with self.subTest(state=state):
                result, summary, sent, files = self.teardown_case(FB_AFTER_STOP=state)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertEqual(summary["left"], "unknown")
                self.assertFalse(summary["ready_for_next_run"])
                self.assertNotIn(["reboot"], sent)

    def test_complete_return_status_can_reset(self):
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="returned 1444016 0")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(summary["reset"])
        self.assertTrue(summary["ready_for_next_run"])

    def test_hexadecimal_return_status_can_reset(self):
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="returned 10ab 0")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(summary["ready_for_next_run"])
        self.assertIn(["reboot"], sent)

    def test_loader_image_teardown_uses_identified_lk_and_returns_idle(self):
        result, summary, sent, files = self.teardown_case(
            FB_AFTER_STOP="returned 10ab 0", LOADER_IMAGE="test-loader-only.img", ANDROID_SERIAL="test-android")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(summary["ready_for_next_run"])
        self.assertIn(["oem", "android"], sent)
        self.assertIn(["getvar", "slot-unbootable:b"], sent)
        self.assertIn(["boot", "test-loader-only.img"], sent)
        self.assertNotIn(["reboot"], sent)
        self.assertFalse(any(command[:1] == ["flash"] for command in sent))
        self.assertIn("loader-recovery", files)

    def test_loader_image_teardown_stops_after_refused_native_transition(self):
        result, summary, sent, files = self.teardown_case(
            FB_AFTER_STOP="returned 10ab 0", LOADER_IMAGE="test-loader-only.img", ANDROID_SERIAL="test-android",
            FB_ANDROID_REFUSED="1")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse(summary["ready_for_next_run"])
        self.assertFalse(summary["reset"])
        self.assertNotIn(["reboot"], sent)
        self.assertFalse(any(command[:1] in (["boot"], ["set_active"], ["flash"]) for command in sent))

    def test_loader_image_teardown_preserves_unbootable_b(self):
        result, summary, sent, files = self.teardown_case(
            FB_AFTER_STOP="returned 10ab 0", LOADER_IMAGE="test-loader-only.img", ANDROID_SERIAL="test-android",
            FB_B_UNBOOTABLE="yes")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse(summary["ready_for_next_run"])
        self.assertFalse(any(command[:1] in (["boot"], ["set_active"], ["reboot"], ["flash"]) for command in sent))

    def test_reboot_failure_is_not_reported_as_acknowledged(self):
        for code in ("0", "1"):
            with self.subTest(code=code):
                result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="returned", FB_REBOOT_RC=code)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertFalse(summary["reset"])
                self.assertFalse(summary["ready_for_next_run"])
                self.assertEqual(sent.count(["reboot"]), 1)

    def test_hung_held_appears_only_after_the_loaders_silence_window(self):
        """What the device did: three `oem stop` acknowledgements, still running, and hung-held only
        once the loader's own 50 s of silence had passed. A teardown that samples once misses it."""
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="hung-held", FB_STOP_AFTER_READS="2")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([summary["left"], summary["reset"], summary["mode"]], ["hung-held", True, "loader"])
        self.assertIn("hung-held.log", files)
        self.assertEqual(sent.count(["oem", "stop"]), 1)
        self.assertIn(["reboot"], sent)

    def test_a_stop_the_kernel_never_answers_is_reported_not_reset(self):
        """The loader refuses a reboot while a kernel runs, so this is reported and left for a host
        reset rather than answered with a command that cannot succeed."""
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="hung-held", FB_STOP_AFTER_READS="999")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual([summary["left"], summary["reset"], summary["mode"]], ["running", False, "unknown"])
        self.assertIn("running.log", files)
        self.assertNotIn(["reboot"], sent)

    def test_a_reset_too_fast_to_see_the_gap_still_counts(self):
        """The device re-enumerates inside one poll, so requiring a disconnect would fail a run that
        recovered; a loader that answers idle over an empty RAM disk is the fresh one."""
        result, summary, sent, files = self.teardown_case(FB_AFTER_STOP="returned", FB_NO_GAP="1")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual([summary["left"], summary["mode"], summary["off_seen"]], ["returned", "loader", False])
        self.assertIn("result: idle", summary["status"])

    def test_a_command_from_rsh_is_sent_and_its_output_collected(self):
        """rsh.py drops a request, run-auto.py sends it with oem sh and reads the log into
        cmd-SEQ.log, and rsh.py prints the output lines of that number."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            shutil.copy(HERE / "rsh.py", root / "tools/k90auto/rsh.py")
            (root / "state").write_text("idle")
            (root / "ramdisk").write_text("idle 0 0 0")
            env = dict(os.environ, PATH=str(root / "bin") + os.pathsep + os.environ["PATH"],
                       FB_LOG=str(root / "fastboot.jsonl"), FB_STATE=str(root / "state"),
                       FB_RAMDISK=str(root / "ramdisk"), FB_DEVICES=str(root / "devices"),
                       FB_STAGE_LOG=str(root / "stage.log"), FB_AFTER_STOP="returned", K90_STOP_WAIT="6",
                       K90_FREEZE_OFF="1")
            runner = subprocess.Popen([sys.executable, str(root / "tools/k90auto/run-auto.py"), str(base), "8"],
                                      env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=root)
            for _ in range(100):
                if (root / "state").read_text().strip() == "running":
                    break
                time.sleep(0.1)
            shell = subprocess.run([sys.executable, str(root / "tools/k90auto/rsh.py"), str(base), "echo", "hi"],
                                   env=env, capture_output=True, text=True, timeout=60)
            output = runner.communicate(timeout=120)[0]
            sent = self.sent(root)
            files = sorted(p.name for p in (base / "run").iterdir())
        self.assertEqual(runner.returncode, 0, output)
        self.assertEqual(shell.returncode, 0, shell.stdout + shell.stderr)
        self.assertEqual(shell.stdout, "hi\n")
        self.assertIn(["oem", "sh", "echo hi"], sent)
        self.assertIn("cmd-1.log", files)
        self.assertFalse([name for name in files if name.startswith("cmd-request-")])

    def test_on_demand_screenshot_writes_geometry_sidecar(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            (root / "state").write_text("idle")
            (root / "ramdisk").write_text("idle 0 0 0")
            env = dict(os.environ, PATH=str(root / "bin") + os.pathsep + os.environ["PATH"],
                       FB_LOG=str(root / "fastboot.jsonl"), FB_STATE=str(root / "state"),
                       FB_RAMDISK=str(root / "ramdisk"), FB_DEVICES=str(root / "devices"),
                       FB_STAGE_LOG=str(root / "stage.log"), FB_AFTER_STOP="returned",
                       FB_SCREEN="1206 2622 4864 l10r", FB_SHOT_BYTES=str(4864 * 2622),
                       K90_STOP_WAIT="6", K90_FREEZE_OFF="1")
            runner = subprocess.Popen(
                [sys.executable, str(root / "tools/k90auto/run-auto.py"), str(base), "3"],
                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, cwd=root,
            )
            run_dir = base / "run"
            for _ in range(100):
                if (root / "state").read_text().strip() == "running" and run_dir.is_dir():
                    break
                time.sleep(0.05)
            (run_dir / "shot-request").write_text("")
            output = runner.communicate(timeout=120)[0]
            shots = sorted(run_dir.glob("shot-*.raw"))
            sidecars = [Path(f"{p}.json") for p in shots if Path(f"{p}.json").is_file()]
            meta = json.loads(sidecars[0].read_text()) if sidecars else None
        self.assertEqual(runner.returncode, 0, output)
        self.assertEqual(len(shots), 1, output)
        self.assertEqual(meta, {"width": 1206, "height": 2622, "stride": 4864, "format": "l10r"})

    def test_small_boot_volume_is_the_only_resident_image_staged(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, boot_bytes=20 * 1024 * 1024)
            result = self.invoke(root, base, FB_AFTER_STOP="returned")
            sent = self.sent(root)
            staged_path, staged_bytes = (root / "stage.log").read_text().split()
            summary = json.loads((base / "run/reboot.json").read_text())
            boot_sha = digest(Path(staged_path))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(Path(staged_path).name, "flashboot.apfs")
        self.assertEqual(int(staged_bytes), 20 * 1024 * 1024)
        self.assertIn(["oem", "ramdisk"], sent)
        self.assertIn(["stage", staged_path], sent)
        self.assertLess(sent.index(["stage", str(base / "run/staged-payload.bin")]),
                        sent.index(["oem", "ramdisk"]))
        self.assertFalse(any("system.apfs" in arg or "dsu" in arg for call in sent for arg in call))
        self.assertEqual(summary["resident_boot_sha256"], boot_sha)

    def test_old_system_image_manifest_is_refused_before_device_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, legacy=True)
            result = self.invoke(root, base)
            sent = self.sent(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("old resident system-image format", result.stderr)
        self.assertEqual(sent, [])

    def test_nonempty_resident_area_is_read_only_and_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            result = self.invoke(root, base, FB_INITIAL_RAMDISK="ready 160bc1000 160bc1000 300000000")
            sent = self.sent(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("empty RAM disk", result.stderr)
        self.assertFalse(any(args[:1] in (["stage"], ["reboot"]) or args[:2] == ["oem", "ramdisk"]
                             for args in sent))

    def test_full_loader_state_and_identity_are_checked_before_stage(self):
        for config in ({"FB_INITIAL_STATE": "idle 1 0"},
                       {"FB_INITIAL_STATE": "idle 0 1"},
                       {"FB_INITIAL_STATE": "idle 0 0 0"},
                       {"FB_INITIAL_STATE": "idle\nresult: running 0 0"},
                       {"FB_INITIAL_RAMDISK": "idle 0 0 0 extra"},
                       {"FB_PRODUCT": "annibale"}):
            with self.subTest(config=config), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                result = self.invoke(root, self.prepare(root), **config)
                self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse(any(call[0] in ("stage", "reboot", "oem") for call in self.sent(root)))

    def test_idle_zero_fields_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            result = self.invoke(root, self.prepare(root), FB_INITIAL_STATE="idle 0 0",
                                 FB_AFTER_STOP="idle 0 0", FB_AFTER_STOP_RAMDISK="idle 0 0 0")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_legacy_rdfile_payload_is_refused_before_device_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, payload_entry="rdfile")
            result = self.invoke(root, base)
            sent = self.sent(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("resident-image entry", result.stderr)
        self.assertEqual(sent, [])

    def test_resident_boot_over_limit_is_refused_before_hashing_or_device_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, boot_bytes=self.MAX_BOOT_IMAGE + 1, boot_sha256="0" * 64)
            result = self.invoke(root, base)
            sent = self.sent(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("resident boot image is", result.stderr)
        self.assertEqual(sent, [])

    def test_loader_size_mismatch_stops_before_kernel(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            result = self.invoke(root, base, FB_STAGE_SIZE_DELTA="1")
            sent = self.sent(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ramdisk-state: ready", result.stderr)
        self.assertNotIn(["oem", "run"], sent)

    def test_payload_cmdline_mismatch_is_refused_before_device_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, cmdline=self.CMDLINE.replace("ufs_native=1", "ufs_native=0"),
                                manifest_cmdline=self.CMDLINE)
            result = self.invoke(root, base)
            sent = self.sent(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("payload cmdline differs from its manifest", result.stderr)
        self.assertEqual(sent, [])

    def test_duplicate_root_apfs_is_refused_before_device_commands(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, cmdline=self.CMDLINE + " root_apfs=ufs_darwin")
            result = self.invoke(root, base)
            sent = self.sent(root)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("root_apfs", result.stderr)
        self.assertEqual(sent, [])

    def test_loader_window_mismatch_stops_before_kernel(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root, memsize="300000000")
            result = self.invoke(root, base, FB_WINDOW="180000000")
            sent = self.sent(root)
            staged_path, staged_bytes = (root / "stage.log").read_text().split()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ramdisk-state: ready", result.stderr)
        self.assertEqual(Path(staged_path).name, "flashboot.apfs")
        self.assertEqual(int(staged_bytes), 4096)
        self.assertNotIn(["oem", "run"], sent)


    def test_idle_state_after_oem_run_fails_immediately_without_retry(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            start_t = time.monotonic()
            result = self.invoke(root, base, FB_AFTER_RUN="idle")
            elapsed = time.monotonic() - start_t
            self.assertEqual(result.returncode, 1)
            self.assertIn("NOT_RUNNING idle", result.stdout)
            self.assertLess(elapsed, 15)
            summary_path = base / "run/reboot.json"
            self.assertTrue(summary_path.is_file())
            summary_data = json.loads(summary_path.read_text())
            self.assertEqual(summary_data["failed"]["state"], "idle")

    def test_boot_header_detects_xnuloader_v3_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            log = "== XNULOADER v3 ==\nCurrentEL=1 MIDR=514f0014\n"
            result = self.invoke(root, base, FB_KERNEL_LOG=log)
            self.assertEqual(result.returncode, 1)
            self.assertIn("RESET_FALLBACK_DETECTED", result.stdout)
            summary_path = base / "run/reboot.json"
            self.assertTrue(summary_path.is_file())
            summary_data = json.loads(summary_path.read_text())
            self.assertTrue(summary_data["reset"])
            self.assertTrue(summary_data["fallback"])
            self.assertEqual(summary_data["failed"]["state"], "RESET_FALLBACK_DETECTED")

    def test_boot_header_detects_missing_run_usb_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            log = "== XNULOADER standalone ==\npayload entry 'kernel' size 1234\n"
            result = self.invoke(root, base, FB_KERNEL_LOG=log)
            self.assertEqual(result.returncode, 1)
            self.assertIn("RESET_FALLBACK_DETECTED", result.stdout)
            summary_path = base / "run/reboot.json"
            self.assertTrue(summary_path.is_file())
            summary_data = json.loads(summary_path.read_text())
            self.assertTrue(summary_data["reset"])
            self.assertTrue(summary_data["fallback"])

    def test_boot_header_detects_kernel_byte_count_mismatch(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = self.prepare(root)
            log = "== XNULOADER run (usb) ==\npayload entry 'kernel' size 99999\n"
            result = self.invoke(root, base, FB_KERNEL_LOG=log)
            self.assertEqual(result.returncode, 1)
            self.assertIn("RESET_FALLBACK_DETECTED", result.stdout)
            summary_path = base / "run/reboot.json"
            self.assertTrue(summary_path.is_file())
            summary_data = json.loads(summary_path.read_text())
            self.assertTrue(summary_data["reset"])
            self.assertTrue(summary_data["fallback"])


if __name__ == "__main__":
    unittest.main()
