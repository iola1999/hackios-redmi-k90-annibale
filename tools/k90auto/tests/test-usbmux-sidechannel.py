#!/usr/bin/env python3
"""Offline host tests for tools/k90auto/usbmux.py and k90auto Native USB auto-fallback.

Runs a local AF_UNIX mock /var/run/usbmuxd + K90M v1 daemon in a temporary
directory (zero hardware required) and verifies:
  - usbmuxd ListDevices + Connect (htons(29090)) + multi-device K90 vs real iPhone disambiguation
  - All K90M v1 opcodes (INFO, EXEC >119 B, SCREENSHOT raw/zlib bgra/l10r, PUSH single+append,
    PULL + CRC-32 error detection, LOG, RETURN_LOADER, SAFEMODE_REBOOT)
  - End-to-end auto-fallback of rsh.py, shotraw.py, fetch.py, push-tree.py, and recover-loader.py
"""
from __future__ import annotations

import errno
import io
import json
import os
from pathlib import Path
import plistlib
import socket
import stat
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from unittest.mock import patch
import zlib

K90AUTO = Path(__file__).resolve().parents[1]
if str(K90AUTO) not in sys.path:
    sys.path.insert(0, str(K90AUTO))

import shotraw  # noqa: E402
import usbmux  # noqa: E402


class MockUsbmuxK90Server:
    """In-process AF_UNIX mock of macOS usbmuxd + K90M v1 device daemon."""

    def __init__(self, sock_path: Path, devices: list[dict], remote_root: Path,
                 return_marker: Path | None = None):
        self.sock_path = sock_path
        self.devices = devices
        self.remote_root = remote_root
        self.return_marker = return_marker
        self.files: dict[str, bytes] = {}
        self.push_calls: list[tuple[str, int, int]] = []
        self.exec_calls: list[str] = []
        self.return_loader_calls = 0
        self.safemode_levels: list[int] = []
        self.corrupt_pull_crc = False
        self.shot_fmt = usbmux.SHOT_FMT_BGRA
        self.shot_w = 8
        self.shot_h = 6
        self.shot_stride = 8 * 4
        self.shot_pixels = bytes((i * 17) & 0xFF for i in range(self.shot_stride * self.shot_h))
        self.log_text = b"k90: boot ok\nk90: s8 native usb ready\n"
        self._stop = threading.Event()
        self._srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._srv.bind(str(sock_path))
        self._srv.listen(32)
        self._srv.settimeout(0.1)
        self._threads: list[threading.Thread] = []
        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()

    def close(self) -> None:
        self._stop.set()
        try:
            self._srv.close()
        except OSError:
            pass
        self._accept_thread.join(timeout=2.0)
        for t in self._threads:
            t.join(timeout=1.0)
        self.sock_path.unlink(missing_ok=True)

    def _accept_loop(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
            self._threads.append(t)
            t.start()

    @staticmethod
    def _recv_exact(conn: socket.socket, n: int) -> bytes:
        buf = bytearray()
        while len(buf) < n:
            chunk = conn.recv(n - len(buf))
            if not chunk:
                raise EOFError
            buf.extend(chunk)
        return bytes(buf)

    @staticmethod
    def _send_mux(conn: socket.socket, tag: int, payload: dict) -> None:
        body = plistlib.dumps(payload, fmt=plistlib.FMT_XML)
        conn.sendall(struct.pack("<IIII", 16 + len(body), 1, 8, tag) + body)

    def _handle_client(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(5.0)
            hdr = self._recv_exact(conn, 16)
            length, _ver, _msg, tag = struct.unpack("<IIII", hdr)
            req = plistlib.loads(self._recv_exact(conn, length - 16))
            mtype = req.get("MessageType")
            if mtype == "ListDevices":
                dev_list = [
                    {
                        "DeviceID": d["id"],
                        "MessageType": "Attached",
                        "Properties": {
                            "ConnectionType": d.get("conn", "USB"),
                            "DeviceID": d["id"],
                            "ProductID": d.get("pid", 0x12A8),
                            "SerialNumber": d["serial"],
                        },
                    }
                    for d in self.devices
                ]
                self._send_mux(conn, tag, {"DeviceList": dev_list})
                return
            if mtype == "Connect":
                dev_id = int(req.get("DeviceID", -1))
                port = socket.ntohs(int(req.get("PortNumber", 0)))
                dev = next((d for d in self.devices if d["id"] == dev_id), None)
                if dev is None or port != usbmux.K90M_PORT or not dev.get("k90", False):
                    self._send_mux(conn, tag, {"MessageType": "Result", "Number": 3})
                    return
                self._send_mux(conn, tag, {"MessageType": "Result", "Number": 0})
                self._serve_k90m(conn, dev)
        except (EOFError, OSError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _serve_k90m(self, conn: socket.socket, dev: dict) -> None:
        while not self._stop.is_set():
            try:
                hdr = self._recv_exact(conn, usbmux.REQ_HDR.size)
            except (EOFError, socket.timeout, OSError):
                return
            magic, ver, op, flags, plen = usbmux.REQ_HDR.unpack(hdr)
            if magic != usbmux.K90M_MAGIC or ver != usbmux.K90M_VERSION:
                return
            payload = self._recv_exact(conn, plen) if plen else b""
            status, body = self._dispatch(op, flags, payload, dev)
            conn.sendall(usbmux.RSP_HDR.pack(usbmux.K90M_MAGIC, usbmux.K90M_VERSION, op, status, len(body)))
            if body:
                conn.sendall(body)

    def _dispatch(self, op: int, flags: int, payload: bytes, dev: dict) -> tuple[int, bytes]:
        if op == usbmux.OP_INFO:
            board = dev.get("board", "annibale")
            text = (
                f"board={board}\n"
                "osversion=23G90\n"
                "protocol=1\n"
                f"screen={self.shot_w} {self.shot_h} {self.shot_stride} "
                f"{'l10r' if self.shot_fmt == usbmux.SHOT_FMT_L10R else 'bgra'}\n"
                "annibale_usb=1\n"
                "uptime_s=42\n"
            )
            return 0, text.encode("utf-8")

        if op == usbmux.OP_EXEC:
            timeout_ms = usbmux.EXEC_REQ_HDR.unpack_from(payload, 0)[0]
            cmd = payload[4:].decode("utf-8")
            self.exec_calls.append(cmd)
            if cmd == "sleep_timeout" or timeout_ms == 1:
                return errno.ETIMEDOUT, b"timed out"
            if cmd.startswith("untar "):
                _, arc_path, dest_dir = cmd.split(None, 2)
                raw = self.files.get(arc_path)
                if raw is None:
                    return errno.ENOENT, b"missing archive"
                crc = zlib.crc32(raw) & 0xFFFFFFFF
                files_n = dirs_n = data_n = 0
                with tarfile.open(fileobj=io.BytesIO(raw), mode="r:") as tf:
                    for m in tf.getmembers():
                        if m.isdir():
                            dirs_n += 1
                        elif m.isfile():
                            files_n += 1
                            data_n += m.size
                            fobj = tf.extractfile(m)
                            assert fobj is not None
                            rel = m.name.lstrip("./")
                            self.files[f"{dest_dir.rstrip('/')}/{rel}"] = fobj.read()
                self.files.pop(arc_path, None)
                out = (
                    f"untar: {files_n} files, {dirs_n} directories, {data_n} bytes "
                    f"from a {len(raw)}-byte archive, crc32 {crc:08x}, into {dest_dir}\n"
                ).encode("utf-8")
                return 0, usbmux.EXEC_RSP_HDR.pack(0, 12) + out
            if cmd == "fail42":
                return 0, usbmux.EXEC_RSP_HDR.pack(42, 3) + b"failed\n"
            out = f"ran:{len(cmd)}:{cmd}\n".encode("utf-8")
            return 0, usbmux.EXEC_RSP_HDR.pack(0, 7) + out

        if op == usbmux.OP_SCREENSHOT:
            use_zlib = (flags & usbmux.FLAG_SHOT_ZLIB) != 0
            data = zlib.compress(self.shot_pixels, 1) if use_zlib else self.shot_pixels
            hdr = usbmux.SHOT_RSP_HDR.pack(
                self.shot_w, self.shot_h, self.shot_stride,
                self.shot_fmt,
                usbmux.SHOT_COMP_ZLIB if use_zlib else usbmux.SHOT_COMP_RAW,
                len(self.shot_pixels),
            )
            return 0, hdr + data

        if op == usbmux.OP_PUSH:
            mode, uid, gid, crc, path_len, _rsv = usbmux.PUSH_REQ_HDR.unpack_from(payload, 0)
            _ = (mode, uid, gid)
            path = payload[20:20 + path_len].decode("utf-8")
            chunk = payload[20 + path_len:]
            if (zlib.crc32(chunk) & 0xFFFFFFFF) != crc:
                return errno.EILSEQ, b"crc mismatch"
            if flags & usbmux.FLAG_PUSH_APPEND:
                self.files[path] = self.files.get(path, b"") + chunk
            else:
                self.files[path] = chunk
            self.push_calls.append((path, flags, len(chunk)))
            return 0, b""

        if op == usbmux.OP_PULL:
            path = payload.decode("utf-8")
            data = self.files.get(path)
            if data is None:
                return errno.ENOENT, b"no such file"
            crc = zlib.crc32(data) & 0xFFFFFFFF
            if self.corrupt_pull_crc:
                crc ^= 0x1
            return 0, usbmux.PULL_RSP_HDR.pack(len(data), crc, 0) + data

        if op == usbmux.OP_LOG:
            max_bytes = usbmux.LOG_REQ_HDR.unpack_from(payload, 0)[0] if len(payload) >= 4 else 0
            out = self.log_text[-max_bytes:] if max_bytes > 0 else self.log_text
            return 0, out

        if op == usbmux.OP_RETURN_LOADER:
            self.return_loader_calls += 1
            if self.return_marker is not None:
                self.return_marker.write_text("returned\n")
            return 0, b""

        if op == usbmux.OP_SAFEMODE_REBOOT:
            level = usbmux.SAFEMODE_REQ_HDR.unpack_from(payload, 0)[0]
            self.safemode_levels.append(level)
            return 0, b""

        return errno.ENOTSUP, b"unsupported"


def make_stub_bin(bin_dir: Path, return_marker: Path) -> None:
    """Create stub fastboot & adb binaries: fastboot enumerates xnuloader only after return_marker exists."""
    fb = bin_dir / "fastboot"
    fb.write_text(
        f"""#!/usr/bin/env python3
import pathlib, sys
marker = pathlib.Path({str(return_marker)!r})
args = sys.argv[1:]
if args == ["devices"]:
    if marker.exists():
        print("xnuloader\\tfastboot")
    sys.exit(0)
if args[:2] == ["-s", "xnuloader"]:
    sub = args[2:]
    if sub == ["oem", "recovery"]:
        print("OKAY")
        sys.exit(0)
    if sub == ["getvar", "product"]:
        print("product: xnuloader")
        sys.exit(0)
    if sub == ["getvar", "build-id"]:
        print("build-id: v0.3.7-mock")
        sys.exit(0)
    if sub == ["getvar", "result"]:
        print("result: idle")
        sys.exit(0)
    if sub == ["getvar", "ramdisk-state"]:
        print("ramdisk-state: idle 0 0 0")
        sys.exit(0)
    if sub == ["getvar", "boot-menu"]:
        print("boot-menu: off")
        sys.exit(0)
print("FAILED (stub)", file=sys.stderr)
sys.exit(1)
"""
    )
    fb.chmod(0o755)
    adb = bin_dir / "adb"
    adb.write_text("#!/bin/sh\nexit 0\n")
    adb.chmod(0o755)


class UsbmuxSideChannelTests(unittest.TestCase):
    def test_discovery_disambiguation_and_all_opcodes(self) -> None:
        with tempfile.TemporaryDirectory(prefix="k90-mux-") as td:
            root = Path(td)
            sock = root / "usbmuxd.sock"
            devices = [
                {"id": 10, "serial": "REAL-IPHONE-0001", "pid": 0x12A8, "k90": False},
                {"id": 20, "serial": "K90-MOCK-0001", "pid": 0x12A8, "k90": True, "board": "annibale"},
            ]
            srv = MockUsbmuxK90Server(sock, devices, root)
            try:
                dev = usbmux.discover(sock_path=str(sock))
                self.assertIsNotNone(dev)
                assert dev is not None
                self.assertEqual(dev.device_id, 20)
                self.assertEqual(dev.serial, "K90-MOCK-0001")
                self.assertEqual(dev.info["board"], "annibale")

                # Second K90 triggers AmbiguousK90Error unless K90_USBMUX_SERIAL is set.
                devices.append({"id": 30, "serial": "K90-MOCK-0002", "pid": 0x12A8, "k90": True, "board": "annibale"})
                with self.assertRaises(usbmux.AmbiguousK90Error):
                    usbmux.discover(sock_path=str(sock))
                picked = usbmux.discover(serial="k90mock0002", sock_path=str(sock))
                self.assertIsNotNone(picked)
                assert picked is not None
                self.assertEqual(picked.device_id, 30)
                devices.pop()

                client = usbmux.K90SideChannelClient(device=dev, sock_path=str(sock))
                # EXEC > 119 bytes multi-line + non-zero exit + timeout
                long_cmd = "echo " + ("A" * 200) + "\necho line2"
                rc, ms, out = client.exec_cmd(long_cmd)
                self.assertEqual(rc, 0)
                self.assertEqual(ms, 7)
                self.assertIn("echo line2", out.decode())
                rc2, _, _ = client.exec_cmd("fail42")
                self.assertEqual(rc2, 42)
                with self.assertRaises(usbmux.K90StatusError) as ctx:
                    client.exec_cmd("sleep_timeout")
                self.assertEqual(usbmux.errno_to_exit_code(ctx.exception), 3)

                # SCREENSHOT raw & zlib (BGRA & l10r)
                for compress in (False, True):
                    w, h, stride, fmt, pixels = client.screenshot(compress=compress)
                    self.assertEqual((w, h, stride, fmt), (8, 6, 32, "bgra"))
                    self.assertEqual(pixels, srv.shot_pixels)
                srv.shot_fmt = usbmux.SHOT_FMT_L10R
                raw_path = root / "shot.raw"
                with patch.dict(os.environ, {"USBMUXD_SOCKET": str(sock)}):
                    self.assertTrue(shotraw.capture_usbmux(raw_path, device=dev, compress=True))
                self.assertEqual(shotraw.inspect_shot(raw_path), (8, 6, 32, "l10r"))

                # PUSH single + chunked stream append + empty file + PULL + CRC-32 error detection
                payload = bytes(range(256)) * 12  # 3072 B
                with patch.object(usbmux, "PUSH_CHUNK_BYTES", 1024):
                    got_crc = client.push_stream(io.BytesIO(payload), "/private/var/tmp/chunked.bin", mode=0o755)
                self.assertEqual(got_crc, zlib.crc32(payload) & 0xFFFFFFFF)
                self.assertEqual(len(srv.push_calls), 3)
                self.assertEqual([c[1] for c in srv.push_calls], [0, usbmux.FLAG_PUSH_APPEND, usbmux.FLAG_PUSH_APPEND])
                self.assertEqual(client.pull_bytes("/private/var/tmp/chunked.bin"), payload)
                empty_crc = client.push_bytes(b"", "/private/var/tmp/empty.bin", mode=0o644)
                self.assertEqual(empty_crc, 0)
                self.assertEqual(client.pull_bytes("/private/var/tmp/empty.bin"), b"")

                srv.corrupt_pull_crc = True
                with self.assertRaises(usbmux.UsbmuxError):
                    client.pull_bytes("/private/var/tmp/chunked.bin")
                srv.corrupt_pull_crc = False

                # LOG, RETURN_LOADER, SAFEMODE_REBOOT
                self.assertEqual(client.read_log(), srv.log_text)
                self.assertEqual(client.read_log(max_bytes=10), srv.log_text[-10:])
                client.return_loader()
                self.assertEqual(srv.return_loader_calls, 1)
                client.safemode_reboot(2)
                self.assertEqual(srv.safemode_levels, [2])
            finally:
                srv.close()

    def test_cli_scripts_auto_fallback_and_recover_loader(self) -> None:
        with tempfile.TemporaryDirectory(prefix="k90-cli-") as td:
            root = Path(td)
            sock = root / "usbmuxd.sock"
            marker = root / "returned.flag"
            stub_bin = root / "bin"
            stub_bin.mkdir()
            make_stub_bin(stub_bin, marker)

            devices = [
                {"id": 10, "serial": "REAL-IPHONE-0001", "pid": 0x12A8, "k90": False},
                {"id": 21, "serial": "K90-CLI-0001", "pid": 0x12A8, "k90": True, "board": "annibale"},
            ]
            srv = MockUsbmuxK90Server(sock, devices, root, return_marker=marker)
            srv.files["/private/var/tmp/from-phone.txt"] = b"hello from native usb k90\n"
            env = {
                **os.environ,
                "PATH": f"{stub_bin}:{os.environ.get('PATH', '')}",
                "USBMUXD_SOCKET": str(sock),
                "K90_TRANSPORT": "auto",
            }
            env.pop("K90_USBMUX_SERIAL", None)
            env.pop("ANDROID_SERIAL", None)
            try:
                # 1. rsh.py - auto-fallback with >119 B command
                long_arg = "x" * 150
                r = subprocess.run([sys.executable, str(K90AUTO / "rsh.py"), "-", "echo", long_arg],
                                   env=env, capture_output=True, text=True, check=False)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn(long_arg, r.stdout)

                # 2. shotraw.py capture auto-fallback
                shot_out = root / "cli-shot.raw"
                r = subprocess.run([sys.executable, str(K90AUTO / "shotraw.py"), "capture", str(shot_out)],
                                   env=env, capture_output=True, text=True, check=False)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(shotraw.inspect_shot(shot_out), (8, 6, 32, "bgra"))

                # 3. fetch.py - auto-fallback via PULL
                pulled = root / "pulled.txt"
                r = subprocess.run([sys.executable, str(K90AUTO / "fetch.py"), "-",
                                    "/private/var/tmp/from-phone.txt", str(pulled)],
                                   env=env, capture_output=True, text=True, check=False)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertEqual(pulled.read_bytes(), b"hello from native usb k90\n")
                self.assertIn("(usbmux)", r.stdout)

                # 4. push-tree.py - auto-fallback via PUSH + untar
                src_tree = root / "tree"
                (src_tree / "sub").mkdir(parents=True)
                (src_tree / "sub/a.txt").write_bytes(b"payload-a")
                r = subprocess.run([sys.executable, str(K90AUTO / "push-tree.py"), "-",
                                    str(src_tree), "/private/var/tmp/dest"],
                                   env=env, capture_output=True, text=True, check=False)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(srv.files.get("/private/var/tmp/dest/sub/a.txt"), b"payload-a")

                # 5. recover-loader.py automatic RETURN_LOADER -> xnuloader Fastboot idle
                rec_dir = root / "recover-out"
                r = subprocess.run([sys.executable, str(K90AUTO / "recover-loader.py"), str(rec_dir)],
                                   env=env, capture_output=True, text=True, check=False)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertEqual(srv.return_loader_calls, 1)
                self.assertIn("verified via usbmux", r.stdout)
                cmds = json.loads((rec_dir / "commands.json").read_text())
                self.assertTrue(any(c["argv"][:2] == ["usbmux", "return_loader"] for c in cmds))
            finally:
                srv.close()

    def test_absent_fastboot_and_usbmux_fails_without_hanging_fastboot_s(self) -> None:
        """When neither xnuloader nor K90 usbmux is available, rsh/shotraw/fetch fail fast
        without ever invoking `fastboot -s xnuloader` (which would hang forever)."""
        with tempfile.TemporaryDirectory(prefix="k90-nohang-") as td:
            root = Path(td)
            sock = root / "usbmuxd.sock"
            fb_log = root / "fb-calls.log"
            stub_bin = root / "bin"
            stub_bin.mkdir()
            fb = stub_bin / "fastboot"
            fb.write_text(
                f"""#!/usr/bin/env python3
import pathlib, sys
args = sys.argv[1:]
with open({str(fb_log)!r}, "a") as fp:
    fp.write(" ".join(args) + "\\n")
if args == ["devices"]:
    sys.exit(0)
sys.exit(99)
"""
            )
            fb.chmod(0o755)
            # Mock usbmuxd with a busy/non-K90 iPhone (refuses port 29090 -> exercises bounded retry).
            devices = [{"id": 10, "serial": "REAL-IPHONE-0001", "pid": 0x12A8, "k90": False}]
            srv = MockUsbmuxK90Server(sock, devices, root)
            env = {
                **os.environ,
                "PATH": f"{stub_bin}:{os.environ.get('PATH', '')}",
                "USBMUXD_SOCKET": str(sock),
                "K90_TRANSPORT": "auto",
            }
            env.pop("K90_USBMUX_SERIAL", None)
            try:
                r = subprocess.run([sys.executable, str(K90AUTO / "rsh.py"), "-", "echo", "hi"],
                                   env=env, capture_output=True, text=True, timeout=10, check=False)
                self.assertEqual(r.returncode, 2)
                self.assertIn("neither xnuloader Fastboot nor Native USB K90", r.stderr)

                r2 = subprocess.run([sys.executable, str(K90AUTO / "shotraw.py"), "capture",
                                     str(root / "none.raw")],
                                    env=env, capture_output=True, text=True, timeout=10, check=False)
                self.assertEqual(r2.returncode, 1)
                self.assertIn("neither xnuloader Fastboot nor Native USB K90", r2.stderr)

                r3 = subprocess.run([sys.executable, str(K90AUTO / "fetch.py"), "-",
                                     "/private/var/tmp/x", str(root / "out.bin")],
                                    env=env, capture_output=True, text=True, timeout=10, check=False)
                self.assertEqual(r3.returncode, 1)
                self.assertIn("neither xnuloader Fastboot nor Native USB K90", r3.stderr)

                calls = fb_log.read_text().splitlines() if fb_log.exists() else []
                self.assertTrue(all(c == "devices" for c in calls), f"unexpected fastboot calls: {calls}")
            finally:
                srv.close()


if __name__ == "__main__":
    unittest.main()
