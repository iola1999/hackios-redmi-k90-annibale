#!/usr/bin/env python3
"""Exercise annsh log publication and ring wrap without a device."""
import ast
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import rsh

START = "annsh 9 start ps io\nannsh 9| first\n"
END = "annsh 9| last\nconsole.annsh 9 exit 0 11 ms\n"


def runner(call, **namespace):
    program = ast.parse((HERE / "run-auto.py").read_text())
    funcs = [node for node in program.body if isinstance(node, ast.FunctionDef)
             and node.name in ("publish_log", "publish_reply", "follow_command", "serve_commands")
             and node.name not in namespace]
    namespace.update(call=call, json=json)
    exec(compile(ast.Module(body=funcs, type_ignores=[]), "run-auto.py", "exec"), namespace)
    return namespace


class CommandLogTests(unittest.TestCase):
    def test_only_a_finished_transfer_replaces_the_previous_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ("cmd-9.log", "s012.log"):
                path = Path(directory) / name
                path.write_text("previous")

                def download(args, *ignored):
                    action, target = args
                    self.assertEqual(action, "get_staged")
                    target.write_text(END)
                    self.assertEqual(path.read_text(), "previous")
                    self.assertEqual(list(path.parent.glob(path.stem + "*.log")), [path])
                    if error:
                        return error
                    target.write_text(START + END)
                    return {"rc": 0, "output": "OKAY"}

                publish = runner(download)["publish_log"]
                for error in ({"rc": 124, "output": ""}, {"rc": 0, "output": "FAILED"}, None):
                    with self.subTest(path=name, error=error):
                        self.assertEqual(publish(path), error is None)
                        self.assertEqual(path.read_text(), "previous" if error else START + END)
                        self.assertFalse(path.with_suffix(".part").exists())

    def test_round_skips_reordered_command_log_and_uses_newer_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            publish = runner(None)["publish_reply"]

            def reply(delay):
                request, = run.glob("cmd-request-*.txt")
                name = request.name.replace("request", "reply").replace("txt", "json")
                publish(run / name, {"seq": 9})
                (run / "cmd-9.log").write_text(END + START)
                (run / "s999.log").write_text(START)
                (run / "s1000.log").write_text(START + END)

            observe = Mock()
            with patch.object(rsh.time, "sleep", side_effect=reply) as wait, \
                    contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(rsh.via_round(run, "ps io", observe), 0)
            wait.assert_called_once()
            observe.assert_called_once_with(9, START + END, (START + END).index("annsh 9 exit"))
            self.assertEqual(out.getvalue(), "first\nlast\n")

    def test_direct_repeats_log_reads_only(self):
        reads = iter([END + START, START + END])
        sends = []

        def fake_loader(args, **kwargs):
            verb, value = args[3:]
            if verb == "get_staged":
                Path(value).write_text(next(reads))
            elif value != "log":
                sends.append(value)
            return subprocess.CompletedProcess(args, 0, "(bootloader) 9\n", "")

        with patch.object(rsh, "usbmux", None), patch.object(rsh.subprocess, "run", side_effect=fake_loader), \
                patch.object(rsh.time, "sleep"), contextlib.redirect_stdout(io.StringIO()) as out, \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rsh.direct("ps io"), 0)
        self.assertEqual(out.getvalue(), "first\nlast\n")
        self.assertEqual(sends, ["sh ps io"])

    def test_reordered_timeout_and_complete_exit_after_start_aged_out(self):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rsh.finish(9, END + START, "cmd-9.log"), 3)
            self.assertEqual(out.getvalue(), "")
            self.assertIsNone(rsh.command_end(9, START + "annsh 9 exit 0"))
            self.assertEqual(rsh.finish(9, END + "annsh 90 start ps\n", "s013.log"), 0)
            self.assertEqual(out.getvalue(), "last\n")

    def test_runner_checks_raw_request_utf8_length_before_usb(self):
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
                runner(**namespace)["serve_commands"]()
                reply = json.loads((run / "cmd-reply-test.json").read_text())
                self.assertEqual(reply["seq"], 9 if allowed else None)
                self.assertEqual(sent, [["oem", "sh", command]] if allowed else [])

    def test_runner_follows_a_quick_command_until_its_end_line(self):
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
                             "CMD_FAST_FOLLOW": 1.0, "command_end": rsh.command_end}
                self.assertEqual(runner(**namespace)["follow_command"](9), expected)
                if expected:
                    self.assertEqual(len(reads), 2)
                else:
                    self.assertGreaterEqual(len(reads), 3)


if __name__ == "__main__":
    unittest.main()
