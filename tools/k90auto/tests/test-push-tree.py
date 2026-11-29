#!/usr/bin/env python3
"""Offline tests for push-tree.py, the shared transfer in devpush.py and push-weights.py's use of it.

No device is touched: every rsh.py and fastboot run goes to FakePhone, which keeps annsh's file
builtins (ls, mkdir -p, rm, pull PATH OFFSET, mv) over a dictionary and the kernel inbox as bytes.
"""
import contextlib
import importlib.util
import io
import json
import posixpath
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
import devpush  # noqa: E402


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


push_tree = load("push_tree", "push-tree.py")
push_weights = load("push_weights", "push-weights.py")

DEVICE = "/private/var/annibale/baseband/Mav25"


class FakePhone:
    """The phone as devpush.py meets it through rsh.py and fastboot."""

    def __init__(self):
        self.dirs = {"/", "/private", "/private/var", "/private/var/tmp"}
        self.files = {}
        self.inbox = b""
        self.seq = 0
        self.events = []            # ("cmd", line), ("script", text), ("piece", length) in order
        self.fastboot_calls = []
        self.rsh_targets = []
        self.fail_mkdir = False
        self.pull_error = None      # annsh's own failure wording is appended to the pull line
        self.stage_fails = False
        self.short_after_mv = False

    def run(self, cmd, **_):
        if cmd[0] == "fastboot":
            return self.fastboot(cmd[3:])
        if not cmd[1].endswith("rsh.py"):
            raise AssertionError(f"unexpected command {cmd}")
        self.rsh_targets.append(cmd[2])
        text = " ".join(cmd[3:]).strip()
        if len(text.encode("utf-8")) > devpush.CMD_LIMIT or "\n" in text:
            self.deliver((text + "\n").encode("utf-8"), "script")   # rsh.py stages it in the inbox
        out, status = [], 0
        for line in text.split("\n"):
            status = self.annsh(line.split(), out)
            if status:
                break
        return subprocess.CompletedProcess(cmd, status, "".join(f"{line}\n" for line in out), "")

    def fastboot(self, args):
        self.fastboot_calls.append(args)
        if args == ["oem", "push"]:
            return subprocess.CompletedProcess(args, 0, "", "OKAY\n")
        if args[0] == "stage":
            if self.stage_fails:
                return subprocess.CompletedProcess(args, 1, "", "FAILED (remote: 'short transfer')\n")
            self.deliver(Path(args[1]).read_bytes(), "piece")
            return subprocess.CompletedProcess(args, 0, "", "OKAY\n")
        raise AssertionError(f"unexpected fastboot {args}")

    def deliver(self, data, kind):
        self.inbox = data
        self.seq += 1
        self.events.append((kind, len(data) if kind == "piece" else data.decode()))

    def annsh(self, words, out):
        self.events.append(("cmd", " ".join(words)))
        name = words[0]
        if name == "ls":
            path = words[1]
            if path not in self.dirs:
                out.append(f"ls {path}: No such file or directory")
                return 1
            out += [f"d {64:10d} .", f"d {64:10d} .."]
            out += [f"d {64:10d} {posixpath.basename(d)}" for d in sorted(self.dirs)
                    if d != path and posixpath.dirname(d) == path]
            out += [f"f {len(data):10d} {posixpath.basename(f)}" for f, data in sorted(self.files.items())
                    if posixpath.dirname(f) == path]
            return 0
        if name == "mkdir":
            path = words[-1]
            if self.fail_mkdir:
                out.append(f"mkdir {path}: Permission denied")
                return 1
            while path not in self.dirs:
                self.dirs.add(path)
                path = posixpath.dirname(path)
            return 0
        if name == "rm":
            if self.files.pop(words[1], None) is None:
                out.append(f"rm {words[1]}: No such file or directory")
                return 1
            return 0
        if name == "pull":
            path, at = words[1], int(words[2])
            line = f"pull: push {self.seq}, {len(self.inbox)} bytes to {path} at {at}"
            if self.pull_error:
                out.append(f"{line}: {self.pull_error}")
                return 1
            data = self.files.setdefault(path, bytearray())
            data.extend(b"\0" * max(0, at + len(self.inbox) - len(data)))
            data[at:at + len(self.inbox)] = self.inbox
            out.append(line)
            return 0
        if name == "mv":
            source, target = words[1], words[2]
            if source not in self.files or posixpath.dirname(target) not in self.dirs:
                out.append(f"mv {source} {target}: No such file or directory")
                return 1
            self.files[target] = self.files.pop(source)
            if self.short_after_mv:
                del self.files[target][-1:]
            return 0
        raise AssertionError(f"unexpected annsh command {words}")

    def pulls(self):
        return [line.split()[2] for kind, line in self.events if kind == "cmd" and line.startswith("pull ")]

    def pieces(self):
        return [length for kind, length in self.events if kind == "piece"]


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.local = self.tmp / "local"
        self.local.mkdir()
        self.phone = FakePhone()
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, rel, data):
        path = self.local / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return data

    def on_phone(self, rel):
        return bytes(self.phone.files[f"{DEVICE}/{rel}"])

    def invoke(self, *args, target="-"):
        output = io.StringIO()
        argv = ["push-tree.py", str(target), str(self.local), DEVICE, *args]
        with patch.object(sys, "argv", argv), \
                patch.object(subprocess, "run", side_effect=self.phone.run) as run, \
                contextlib.redirect_stdout(output):
            status = push_tree.main()
        self.calls = run.call_count
        return status, output.getvalue()


class PieceTests(Base):
    def test_piece_fits_the_inbox(self):
        self.assertLess(devpush.PIECE, 16 << 20)

    def test_files_at_and_past_the_piece_limit(self):
        exact = self.write("exact.mbn", bytes(range(256)) * (devpush.PIECE // 256))
        over = self.write("over.mbn", exact + b"!")
        status, output = self.invoke()
        self.assertEqual(status, 0, output)
        self.assertEqual(self.phone.pieces(), [devpush.PIECE, devpush.PIECE, 1])
        self.assertEqual(self.phone.pulls(), ["0", "0", str(devpush.PIECE)])
        self.assertEqual((self.on_phone("exact.mbn"), self.on_phone("over.mbn")), (exact, over))

    def test_small_piece_limit_splits_every_file_at_its_multiples(self):
        sizes = {"a": 7, "b": 8, "c": 9, "sub/d": 16, "sub/e": 17}
        data = {rel: self.write(rel, bytes((n + i) % 256 for i in range(n))) for rel, n in sizes.items()}
        with patch.object(devpush, "PIECE", 8):
            status, output = self.invoke()
        self.assertEqual(status, 0, output)
        self.assertEqual(self.phone.pulls(), ["0", "0", "0", "8", "0", "8", "0", "8", "16"])
        self.assertTrue(all(length <= 8 for length in self.phone.pieces()))
        self.assertEqual({rel: self.on_phone(rel) for rel in sizes}, data)

    def test_every_pull_line_fits_one_oem_sh_command(self):
        self.write("x" * 200, b"data")
        status, output = self.invoke()
        self.assertEqual(status, 0, output)
        pulls = [line for kind, line in self.phone.events if kind == "cmd" and line.startswith("pull ")]
        self.assertTrue(pulls and all(len(line.encode()) <= devpush.CMD_LIMIT for line in pulls))
        self.assertTrue(any(kind == "script" and text.startswith("mv ") for kind, text in self.phone.events))

    def test_pull_line_longer_than_one_command_is_refused_before_any_device_command(self):
        self.write("a", b"data")
        with patch.object(push_tree, "TEMP", "/private/var/tmp/" + "t" * 110):
            status, output = self.invoke()
        self.assertEqual((status, self.calls), (1, 0))
        self.assertIn("does not fit one 119-byte oem sh command", output)


class SkipAndResendTests(Base):
    def test_files_at_their_size_are_skipped_and_force_resends_them(self):
        self.write("a", b"1234567")
        self.write("b", b"other")
        self.phone.dirs.add(DEVICE)
        self.phone.files[f"{DEVICE}/a"] = bytearray(b"xxxxxxx")
        status, output = self.invoke()
        self.assertEqual(status, 0, output)
        self.assertIn("1 files pushed, 1 already in place", output)
        self.assertEqual((self.on_phone("a"), self.on_phone("b")), (b"xxxxxxx", b"other"))
        status, output = self.invoke("--force")
        self.assertEqual(status, 0, output)
        self.assertIn("2 files pushed, 0 already in place", output)
        self.assertEqual(self.on_phone("a"), b"1234567")

    def test_wrong_sized_file_is_sent_again(self):
        self.write("a", b"1234567")
        self.phone.dirs.add(DEVICE)
        self.phone.files[f"{DEVICE}/a"] = bytearray(b"abc")
        status, output = self.invoke()
        self.assertEqual(status, 0, output)
        self.assertEqual(self.on_phone("a"), b"1234567")
        self.assertIn("1 files pushed, 0 already in place", output)

    def test_longer_leftover_temporary_file_is_removed_first(self):
        self.write("a", b"short")
        self.phone.files[push_tree.TEMP] = bytearray(b"y" * 100)
        status, output = self.invoke()
        self.assertEqual(status, 0, output)
        self.assertEqual(self.on_phone("a"), b"short")

    def test_verify_only_sends_nothing(self):
        self.write("a", b"1234567")
        self.phone.dirs.add(DEVICE)
        self.phone.files[f"{DEVICE}/a"] = bytearray(b"1234567")
        status, output = self.invoke("--verify-only")
        self.assertEqual(status, 0, output)
        self.assertEqual((self.phone.pieces(), self.phone.pulls()), ([], []))
        self.assertIn("verified: all 1 files at their size", output)
        self.assertIn("sizes only: annsh has no hash command", output)


class MkdirTests(Base):
    def test_target_and_subdirectories_are_made_before_the_first_piece(self):
        self.write("top.mbn", b"t")
        self.write("sub/deeper/f.mbn", b"f")
        status, output = self.invoke()
        self.assertEqual(status, 0, output)
        self.assertTrue({DEVICE, f"{DEVICE}/sub", f"{DEVICE}/sub/deeper"} <= self.phone.dirs)
        kinds = [(kind, str(value)) for kind, value in self.phone.events]
        first_mkdir = next(i for i, (kind, line) in enumerate(kinds) if kind == "cmd" and line.startswith("mkdir -p"))
        first_piece = next(i for i, (kind, _) in enumerate(kinds) if kind == "piece")
        self.assertLess(first_mkdir, first_piece)
        self.assertEqual((self.on_phone("top.mbn"), self.on_phone("sub/deeper/f.mbn")), (b"t", b"f"))


class FailureTests(Base):
    def test_mkdir_failure_stops_before_any_piece(self):
        self.write("a", b"data")
        self.phone.fail_mkdir = True
        status, output = self.invoke()
        self.assertEqual(status, 1)
        self.assertEqual(self.phone.pieces(), [])
        self.assertIn("mkdir under", output)
        self.assertIn("Permission denied", output)

    def test_pull_failure_exits_non_zero(self):
        self.write("a", b"data")
        self.phone.pull_error = "No space left on device"
        status, output = self.invoke()
        self.assertEqual(status, 1)
        self.assertIn("did not write the piece at 0 of a", output)

    def test_piece_that_does_not_reach_the_phone_exits_non_zero(self):
        self.write("a", b"data")
        self.phone.stage_fails = True
        status, output = self.invoke()
        self.assertEqual(status, 1)
        self.assertIn("did not reach the phone", output)

    def test_wrong_size_after_the_move_exits_non_zero(self):
        self.write("a", b"data")
        self.phone.short_after_mv = True
        status, output = self.invoke()
        self.assertEqual(status, 1)
        self.assertIn("a is 3 after the move, not 4", output)

    def test_verify_only_reports_missing_and_wrong_sized_files(self):
        self.write("a", b"data")
        self.write("b", b"data")
        self.phone.dirs.add(DEVICE)
        self.phone.files[f"{DEVICE}/a"] = bytearray(b"dat")
        status, output = self.invoke("--verify-only")
        self.assertEqual(status, 1)
        self.assertIn("2 of 2 files missing or wrong-sized", output)
        self.assertIn("a: 3 vs 4", output)
        self.assertIn("b: absent vs 4", output)

    def test_ended_round_is_refused_without_a_device_command(self):
        self.write("a", b"data")
        round_dir = self.tmp / "round"
        (round_dir / "run").mkdir(parents=True)
        (round_dir / "run/reboot.json").write_text(json.dumps({"left": "idle"}))
        status, output = self.invoke(target=round_dir)
        self.assertEqual((status, self.calls), (2, 0))
        self.assertIn("is not a running round", output)

    def test_blank_names_and_empty_files_are_refused_without_a_device_command(self):
        self.write("has blank.mbn", b"data")
        self.write("empty.mbn", b"")
        status, output = self.invoke()
        self.assertEqual((status, self.calls), (2, 0))
        self.assertIn("cannot send has blank.mbn: blank in the path", output)
        self.assertIn("cannot send empty.mbn: empty file", output)

    def test_relative_device_dir_is_refused(self):
        self.write("a", b"data")
        with patch.object(sys, "argv", ["push-tree.py", "-", str(self.local), "var/x"]), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(push_tree.main(), 2)


class ChannelTests(Base):
    def round_dir(self, reboot=None):
        round_dir = self.tmp / "round"
        (round_dir / "run").mkdir(parents=True)
        if reboot is not None:
            (round_dir / "run/reboot.json").write_text(json.dumps(reboot))
        return round_dir

    def test_held_round_sends_pieces_with_fastboot(self):
        self.write("a", b"data")
        round_dir = self.round_dir({"left": "running-held"})
        status, output = self.invoke(target=round_dir)
        self.assertEqual(status, 0, output)
        self.assertIn(["oem", "push"], self.phone.fastboot_calls)
        self.assertEqual(set(self.phone.rsh_targets), {str(round_dir)})
        self.assertEqual(list((round_dir / "run").glob("push-request-*")), [])

    def test_running_round_relays_pieces_through_run_auto(self):
        data = self.write("a", b"x" * 20)
        round_dir = self.round_dir()
        run, served, stop = round_dir / "run", [], threading.Event()

        def serve_pushes():   # what run-auto.py's serve_pushes does with each request
            while not stop.is_set():
                for request in sorted(run.glob("push-request-*.txt")):
                    piece = Path(request.read_text().strip())
                    request.unlink()
                    self.phone.deliver(piece.read_bytes(), "piece")
                    served.append(piece.stat().st_size)
                    reply = run / request.name.replace("push-request-", "push-reply-").replace(".txt", ".json")
                    reply.with_suffix(".tmp").write_text(json.dumps({"ok": True}))
                    reply.with_suffix(".tmp").rename(reply)
                time.sleep(0.02)

        server = threading.Thread(target=serve_pushes)
        server.start()
        try:
            with patch.object(devpush, "PIECE", 8):
                status, output = self.invoke(target=round_dir)
        finally:
            stop.set()
            server.join()
        self.assertEqual(status, 0, output)
        self.assertEqual((served, self.phone.fastboot_calls), ([8, 8, 4], []))
        self.assertEqual(self.on_phone("a"), data)


class PushWeightsTests(Base):
    def invoke_weights(self, *args):
        staging = self.local
        output = io.StringIO()
        with patch.object(push_weights, "assemble", return_value=True), \
                patch.object(push_weights, "STAGING", staging), \
                patch.object(sys, "argv", ["push-weights.py", "--round", "-", *args]), \
                patch.object(subprocess, "run", side_effect=self.phone.run), \
                contextlib.redirect_stdout(output):
            status = push_weights.main()
        return status, output.getvalue()

    def test_staging_tree_goes_to_the_weights_root_through_devpush(self):
        weight = self.write("MRC5heads.espresso.weights", b"w" * 9)
        bundle = self.write("mubb/md7/universal.bundle/universal.e5", b"e5")
        status, output = self.invoke_weights()
        self.assertEqual(status, 0, output)
        files = self.phone.files
        self.assertEqual(bytes(files[f"{push_weights.REMOTE_ROOT}/MRC5heads.espresso.weights"]), weight)
        self.assertEqual(bytes(files[f"{push_weights.REMOTE_ROOT}/mubb/md7/universal.bundle/universal.e5"]), bundle)
        self.assertIn("push-weights: 2 files pushed, 0 already in place", output)
        self.assertIn(f"push-weights: verified: all 2 files at their size in {push_weights.REMOTE_ROOT}", output)
        pulled = {line.split()[1] for kind, line in self.phone.events if kind == "cmd" and line.startswith("pull ")}
        self.assertEqual(pulled, {push_weights.TEMP})

    def test_verify_only_reports_a_missing_weight(self):
        self.write("a.weights", b"w")
        status, output = self.invoke_weights("--verify-only")
        self.assertEqual(status, 1)
        self.assertIn("push-weights: 1 of 1 files missing or wrong-sized", output)


if __name__ == "__main__":
    unittest.main()
