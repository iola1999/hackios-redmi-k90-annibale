#!/usr/bin/env python3
"""Pure-stdlib macOS /var/run/usbmuxd and K90M v1 side-channel client.

Speaks the native macOS usbmuxd plist protocol over /var/run/usbmuxd (overrideable
via USBMUXD_SOCKET for offline tests) and the K90M v1 binary protocol on device
loopback TCP port 29090 (on-demand launchd socket activation; zero idle power).

Locked wire layout:
  Request  <4sHHII (16 B LE): magic="K90M", ver=1, op, flags, len
  Response <4sHHiI (16 B LE): magic="K90M", ver=1, op (echoed), status (0 or errno), len
"""
from __future__ import annotations

from dataclasses import dataclass
import errno
import io
import os
from pathlib import Path
import plistlib
import socket
import struct
import subprocess
import time
import zlib

USBMUXD_DEFAULT_SOCK = "/var/run/usbmuxd"
K90M_PORT = 29090
K90M_MAGIC = b"K90M"
K90M_VERSION = 1

REQ_HDR = struct.Struct("<4sHHII")
RSP_HDR = struct.Struct("<4sHHiI")
EXEC_REQ_HDR = struct.Struct("<I")
EXEC_RSP_HDR = struct.Struct("<iI")
SHOT_RSP_HDR = struct.Struct("<IIIIII")
PUSH_REQ_HDR = struct.Struct("<IIIIHH")
PULL_RSP_HDR = struct.Struct("<QII")
LOG_REQ_HDR = struct.Struct("<I")
SAFEMODE_REQ_HDR = struct.Struct("<I")

OP_INFO = 0x0001
OP_EXEC = 0x0002
OP_SCREENSHOT = 0x0003
OP_PUSH = 0x0004
OP_PULL = 0x0005
OP_LOG = 0x0006
OP_RETURN_LOADER = 0x0007
OP_SAFEMODE_REBOOT = 0x0008

FLAG_SHOT_ZLIB = 1 << 0
FLAG_PUSH_APPEND = 1 << 0

SHOT_FMT_BGRA = 0
SHOT_FMT_L10R = 1
SHOT_COMP_RAW = 0
SHOT_COMP_ZLIB = 1

MAX_REQ_PAYLOAD = 32 << 20
MAX_RSP_PAYLOAD = 64 << 20
PUSH_CHUNK_BYTES = 16 << 20
APPLE_IOS_PID_MIN = 0x1290
APPLE_IOS_PID_MAX = 0x12AF


class UsbmuxError(RuntimeError):
    """Transport or protocol error talking to usbmuxd or K90M."""


class AmbiguousK90Error(UsbmuxError):
    """Multiple K90 devices responded on usbmux without K90_USBMUX_SERIAL."""


class K90StatusError(UsbmuxError):
    """Remote K90M daemon returned a non-zero errno status."""

    def __init__(self, op: int, status: int, detail: str = ""):
        self.op = op
        self.status = status
        msg = f"K90M op=0x{op:04x} failed with status={status} ({os.strerror(status) if status > 0 else 'error'})"
        if detail:
            msg += f": {detail}"
        super().__init__(msg)


@dataclass(frozen=True)
class K90Device:
    device_id: int
    serial: str
    product_id: int
    info: dict[str, str]


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise EOFError(f"unexpected EOF after {len(buf)}/{n} bytes")
        buf.extend(chunk)
    return bytes(buf)


def _norm_serial(value: str) -> str:
    return value.strip().upper().replace("-", "")


def _usbmuxd_socket_path(sock_path: str | None = None) -> str:
    if sock_path is not None:
        return sock_path
    return os.environ.get("USBMUXD_SOCKET", USBMUXD_DEFAULT_SOCK)


class UsbmuxClient:
    """Minimal pure-stdlib client for macOS /var/run/usbmuxd."""

    def __init__(self, sock_path: str | None = None, timeout: float = 15.0):
        self.sock_path = _usbmuxd_socket_path(sock_path)
        self.timeout = timeout
        self._tag = 1

    def _open(self) -> socket.socket:
        if not self.sock_path:
            raise UsbmuxError("usbmuxd socket path is empty")
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        try:
            s.connect(self.sock_path)
        except OSError as exc:
            s.close()
            raise UsbmuxError(f"cannot connect to {self.sock_path}: {exc}") from exc
        return s

    def _rpc(self, sock: socket.socket, payload: dict) -> dict:
        body = plistlib.dumps(payload, fmt=plistlib.FMT_XML)
        tag = self._tag
        self._tag += 1
        hdr = struct.pack("<IIII", 16 + len(body), 1, 8, tag)
        sock.sendall(hdr + body)
        rhdr = _recv_exact(sock, 16)
        rlen, _rver, _rmsg, _rtag = struct.unpack("<IIII", rhdr)
        if rlen < 16 or rlen > (4 * 1024 * 1024):
            raise UsbmuxError(f"invalid usbmuxd packet length {rlen}")
        rbody = _recv_exact(sock, rlen - 16)
        return plistlib.loads(rbody)

    def list_devices(self) -> list[dict]:
        s = self._open()
        try:
            rsp = self._rpc(s, {
                "MessageType": "ListDevices",
                "ProgName": "k90auto",
                "ClientVersionString": "1.0",
            })
            return list(rsp.get("DeviceList", []))
        finally:
            s.close()

    def connect(self, device_id: int, port: int = K90M_PORT) -> socket.socket:
        s = self._open()
        try:
            rsp = self._rpc(s, {
                "MessageType": "Connect",
                "DeviceID": int(device_id),
                "PortNumber": socket.htons(int(port)),
                "ProgName": "k90auto",
                "ClientVersionString": "1.0",
            })
            num = int(rsp.get("Number", -1))
            if num != 0:
                raise UsbmuxError(f"usbmuxd Connect(dev={device_id}, port={port}) refused (Number={num})")
            return s
        except Exception:
            s.close()
            raise


def k90m_exchange(sock: socket.socket, op: int, payload: bytes = b"", flags: int = 0) -> bytes:
    """Send one K90M v1 request frame and return the validated response payload."""
    if len(payload) > MAX_REQ_PAYLOAD:
        raise ValueError(f"K90M request payload too large: {len(payload)} > {MAX_REQ_PAYLOAD}")
    sock.sendall(REQ_HDR.pack(K90M_MAGIC, K90M_VERSION, op, flags, len(payload)))
    if payload:
        sock.sendall(payload)
    rhdr = _recv_exact(sock, RSP_HDR.size)
    magic, ver, rsp_op, status, rlen = RSP_HDR.unpack(rhdr)
    if magic != K90M_MAGIC or ver != K90M_VERSION or rsp_op != op:
        raise UsbmuxError(f"bad K90M response header: magic={magic!r} ver={ver} op=0x{rsp_op:04x}")
    if rlen > MAX_RSP_PAYLOAD:
        raise UsbmuxError(f"K90M response payload too large: {rlen}")
    body = _recv_exact(sock, rlen) if rlen else b""
    if status != 0:
        detail = body.decode("utf-8", errors="replace").strip() if body else ""
        raise K90StatusError(op, status, detail)
    return body


def parse_info_payload(body: bytes) -> dict[str, str]:
    info: dict[str, str] = {}
    for line in body.decode("utf-8", errors="replace").splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            k = k.strip()
            if k:
                info[k] = v.strip()
    return info


def discover(serial: str | None = None, sock_path: str | None = None,
             port: int = K90M_PORT, timeout: float = 1.5) -> K90Device | None:
    """Find the single connected K90 running the K90M side-channel over usbmux.

    Distinguishes K90 from real iPhones by probing OP_INFO on port 29090 and
    checking board=annibale. Raises AmbiguousK90Error if >1 K90 responds.
    """
    wanted_serial = serial if serial is not None else os.environ.get("K90_USBMUX_SERIAL")
    wanted_norm = _norm_serial(wanted_serial) if wanted_serial else None
    client = UsbmuxClient(sock_path=sock_path, timeout=timeout)
    try:
        devices = client.list_devices()
    except UsbmuxError:
        return None

    matched: list[K90Device] = []
    for dev in devices:
        props = dev.get("Properties", {})
        if props.get("ConnectionType") != "USB":
            continue
        dev_serial = str(props.get("SerialNumber", ""))
        pid = int(props.get("ProductID", 0))
        if wanted_norm:
            if _norm_serial(dev_serial) != wanted_norm:
                continue
        elif not (APPLE_IOS_PID_MIN <= pid <= APPLE_IOS_PID_MAX):
            continue
        dev_id = int(dev.get("DeviceID", -1))
        if dev_id < 0:
            continue
        try:
            sock = client.connect(dev_id, port=port)
        except UsbmuxError:
            continue
        try:
            body = k90m_exchange(sock, OP_INFO)
            info = parse_info_payload(body)
            if info.get("board") == "annibale":
                matched.append(K90Device(dev_id, dev_serial, pid, info))
        except (OSError, EOFError, UsbmuxError):
            continue
        finally:
            sock.close()

    if len(matched) > 1:
        raise AmbiguousK90Error(
            f"{len(matched)} K90 devices responded on usbmux; set K90_USBMUX_SERIAL to select one"
        )
    return matched[0] if matched else None


class K90SideChannelClient:
    """One-shot or context-managed K90M v1 client over macOS usbmuxd."""

    def __init__(self, device: K90Device | None = None, sock_path: str | None = None,
                 port: int = K90M_PORT, timeout: float = 30.0):
        self.sock_path = _usbmuxd_socket_path(sock_path)
        self.port = port
        self.timeout = timeout
        if device is None:
            found = discover(sock_path=self.sock_path, port=self.port, timeout=min(timeout, 2.0))
            if found is None:
                raise UsbmuxError("no K90 device responding on usbmux")
            device = found
        self.device = device

    def _call(self, op: int, payload: bytes = b"", flags: int = 0, timeout: float | None = None) -> bytes:
        eff_timeout = self.timeout if timeout is None else timeout
        mux = UsbmuxClient(sock_path=self.sock_path, timeout=eff_timeout)
        sock = mux.connect(self.device.device_id, port=self.port)
        try:
            sock.settimeout(eff_timeout)
            return k90m_exchange(sock, op, payload=payload, flags=flags)
        finally:
            sock.close()

    def info(self) -> dict[str, str]:
        return parse_info_payload(self._call(OP_INFO, timeout=5.0))

    def exec_cmd(self, command: str, timeout_ms: int = 45000) -> tuple[int, int, bytes]:
        cmd_bytes = command.encode("utf-8")
        req = EXEC_REQ_HDR.pack(int(timeout_ms)) + cmd_bytes
        sock_timeout = max(10.0, timeout_ms / 1000.0 + 10.0)
        body = self._call(OP_EXEC, req, timeout=sock_timeout)
        if len(body) < EXEC_RSP_HDR.size:
            raise UsbmuxError(f"truncated EXEC response ({len(body)} bytes)")
        exit_code, elapsed_ms = EXEC_RSP_HDR.unpack_from(body, 0)
        return exit_code, elapsed_ms, body[EXEC_RSP_HDR.size:]

    def screenshot(self, compress: bool = True) -> tuple[int, int, int, str, bytes]:
        flags = FLAG_SHOT_ZLIB if compress else 0
        body = self._call(OP_SCREENSHOT, flags=flags, timeout=30.0)
        if len(body) < SHOT_RSP_HDR.size:
            raise UsbmuxError(f"truncated SCREENSHOT response ({len(body)} bytes)")
        width, height, stride, fmt_id, comp, raw_len = SHOT_RSP_HDR.unpack_from(body, 0)
        fmt = "l10r" if fmt_id == SHOT_FMT_L10R else "bgra"
        if fmt_id not in (SHOT_FMT_BGRA, SHOT_FMT_L10R):
            raise UsbmuxError(f"unknown screenshot format id {fmt_id}")
        raw_payload = body[SHOT_RSP_HDR.size:]
        if comp == SHOT_COMP_ZLIB:
            pixels = zlib.decompress(raw_payload)
        elif comp == SHOT_COMP_RAW:
            pixels = raw_payload
        else:
            raise UsbmuxError(f"unknown screenshot compression id {comp}")
        if len(pixels) != raw_len or width <= 0 or height <= 0 or stride < width * 4 or raw_len != stride * height:
            raise UsbmuxError(
                f"invalid screenshot geometry {width}x{height} stride={stride} raw_len={raw_len} got={len(pixels)}"
            )
        return width, height, stride, fmt, pixels

    def push_stream(self, stream, remote_path: str, mode: int = 0o644,
                    uid: int = 0, gid: int = 0) -> int:
        """Stream bytes from a binary file-like object in PUSH_CHUNK_BYTES chunks.

        Avoids buffering multi-hundred-MB archives in RAM; returns cumulative CRC-32.
        """
        path_bytes = remote_path.encode("utf-8")
        if not path_bytes or len(path_bytes) > 0xFFFF or b"\x00" in path_bytes:
            raise ValueError(f"invalid remote path: {remote_path!r}")
        total_crc = 0
        first = True
        while True:
            chunk = stream.read(PUSH_CHUNK_BYTES)
            if not chunk and not first:
                break
            chunk_crc = zlib.crc32(chunk) & 0xFFFFFFFF
            total_crc = zlib.crc32(chunk, total_crc) & 0xFFFFFFFF
            hdr = PUSH_REQ_HDR.pack(mode & 0xFFFF, uid, gid, chunk_crc, len(path_bytes), 0)
            flags = 0 if first else FLAG_PUSH_APPEND
            self._call(OP_PUSH, hdr + path_bytes + chunk, flags=flags, timeout=120.0)
            first = False
            if not chunk:
                break
        return total_crc

    def push_bytes(self, data: bytes, remote_path: str, mode: int = 0o644,
                   uid: int = 0, gid: int = 0) -> int:
        return self.push_stream(io.BytesIO(data), remote_path, mode=mode, uid=uid, gid=gid)

    def push_file(self, local_path: Path | str, remote_path: str, mode: int | None = None,
                  uid: int = 0, gid: int = 0) -> int:
        p = Path(local_path)
        st = p.stat()
        eff_mode = (0o755 if st.st_mode & 0o111 else 0o644) if mode is None else mode
        with p.open("rb") as fp:
            return self.push_stream(fp, remote_path, mode=eff_mode, uid=uid, gid=gid)

    def pull_bytes(self, remote_path: str) -> bytes:
        path_bytes = remote_path.encode("utf-8")
        if not path_bytes or b"\x00" in path_bytes:
            raise ValueError(f"invalid remote path: {remote_path!r}")
        body = self._call(OP_PULL, path_bytes, timeout=120.0)
        if len(body) < PULL_RSP_HDR.size:
            raise UsbmuxError(f"truncated PULL response ({len(body)} bytes)")
        size, expected_crc, _rsv = PULL_RSP_HDR.unpack_from(body, 0)
        data = body[PULL_RSP_HDR.size:]
        if len(data) != size:
            raise UsbmuxError(f"PULL size mismatch: expected {size}, got {len(data)}")
        actual_crc = zlib.crc32(data) & 0xFFFFFFFF
        if actual_crc != expected_crc:
            raise UsbmuxError(f"PULL CRC-32 mismatch: expected 0x{expected_crc:08x}, got 0x{actual_crc:08x}")
        return data

    def pull_file(self, remote_path: str, out_path: Path | str) -> int:
        data = self.pull_bytes(remote_path)
        out = Path(out_path)
        tmp = out.with_name(f".{out.name}.part")
        try:
            tmp.write_bytes(data)
            tmp.replace(out)
        finally:
            tmp.unlink(missing_ok=True)
        return len(data)

    def read_log(self, max_bytes: int = 0) -> bytes:
        req = LOG_REQ_HDR.pack(int(max_bytes)) if max_bytes > 0 else b""
        return self._call(OP_LOG, req, timeout=15.0)

    def return_loader(self) -> None:
        self._call(OP_RETURN_LOADER, timeout=15.0)

    def safemode_reboot(self, level: int = 1) -> None:
        if level not in (1, 2):
            raise ValueError(f"safemode level must be 1 or 2, got {level}")
        self._call(OP_SAFEMODE_REBOOT, SAFEMODE_REQ_HDR.pack(int(level)), timeout=15.0)


def xnuloader_fastboot_present(timeout: float = 2.0) -> bool:
    """Return True when xnuloader is currently enumerated in `fastboot devices`."""
    try:
        res = subprocess.run(["fastboot", "devices"], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return False
    if res.returncode != 0 or "FAILED" in res.stdout + res.stderr:
        return False
    rows = [line.split() for line in res.stdout.splitlines()]
    return rows.count(["xnuloader", "fastboot"]) == 1


def _has_usb_candidate(serial: str | None = None, sock_path: str | None = None,
                       timeout: float = 1.0) -> bool:
    """Return True if usbmuxd currently lists any USB iOS candidate matching SERIAL/Apple PID."""
    wanted_serial = serial if serial is not None else os.environ.get("K90_USBMUX_SERIAL")
    wanted_norm = _norm_serial(wanted_serial) if wanted_serial else None
    client = UsbmuxClient(sock_path=sock_path, timeout=timeout)
    try:
        devices = client.list_devices()
    except UsbmuxError:
        return False
    for dev in devices:
        props = dev.get("Properties", {})
        if props.get("ConnectionType") != "USB":
            continue
        dev_serial = str(props.get("SerialNumber", ""))
        pid = int(props.get("ProductID", 0))
        if wanted_norm:
            if _norm_serial(dev_serial) == wanted_norm:
                return True
        elif APPLE_IOS_PID_MIN <= pid <= APPLE_IOS_PID_MAX:
            return True
    return False


def discover_with_retry(serial: str | None = None, sock_path: str | None = None,
                        port: int = K90M_PORT, timeout: float = 1.0,
                        retry_budget: float = 2.0) -> K90Device | None:
    """Discover K90 over usbmux with bounded retry when a USB candidate is present."""
    deadline = time.monotonic() + max(0.0, retry_budget)
    attempt = 0
    while True:
        dev = discover(serial=serial, sock_path=sock_path, port=port, timeout=timeout)
        if dev is not None:
            return dev
        attempt += 1
        remaining = deadline - time.monotonic()
        if remaining <= 0.05 or attempt >= 4:
            return None
        if not _has_usb_candidate(serial=serial, sock_path=sock_path, timeout=min(0.5, remaining)):
            return None
        time.sleep(min(0.25, remaining))


def select_direct_transport(timeout: float = 1.0, retry_budget: float = 2.0) -> tuple[str, K90Device | None]:
    """Choose direct transport for k90auto: ('fastboot', None) or ('usbmux', K90Device).

    Honors K90_TRANSPORT=auto|fastboot|usbmux (default: auto).
    In auto mode, never returns ('fastboot', None) unless xnuloader is actually
    enumerated in `fastboot devices` (prevents hanging in `< waiting for xnuloader >`).
    If xnuloader is absent, probes usbmux (with bounded retry while a USB candidate
    is attached) and raises UsbmuxError if neither transport is available.
    """
    mode = os.environ.get("K90_TRANSPORT", "auto").strip().lower()
    if mode == "fastboot":
        return "fastboot", None
    if mode == "usbmux":
        dev = discover_with_retry(timeout=timeout, retry_budget=retry_budget)
        if dev is None:
            raise UsbmuxError("K90_TRANSPORT=usbmux requested, but no K90 device responded on usbmux")
        return "usbmux", dev
    if mode != "auto":
        raise ValueError(f"invalid K90_TRANSPORT={mode!r} (expected auto, fastboot, or usbmux)")
    if xnuloader_fastboot_present():
        return "fastboot", None
    dev = discover_with_retry(timeout=timeout, retry_budget=retry_budget)
    if dev is not None:
        return "usbmux", dev
    raise UsbmuxError("neither xnuloader Fastboot nor Native USB K90 is available")


def errno_to_exit_code(exc: Exception) -> int:
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return 3
    if isinstance(exc, K90StatusError) and exc.status == errno.ETIMEDOUT:
        return 3
    return 2
