#!/usr/bin/env python3
"""Static security and compatibility preflight for iOS .ipa archives.

Validates raw ZIP headers, path safety, symlink boundaries, Info.plist metadata,
ARM64 Mach-O executable structure, and FairPlay encryption (cryptid == 0) before
extraction, signing, or transfer to a HackiOS device.

Usage:
  tools/ipa-preflight.py <file.ipa> [--extract DIR] [--json]

Exit status:
  0  valid unencrypted ARM64 .ipa
  1  malformed archive, unsafe path/symlink, invalid Info.plist or Mach-O
  2  App Store encrypted binary (LC_ENCRYPTION_INFO[_64] cryptid != 0)
  3  CFBundleExecutable missing or not a regular file
  4  no ARM64 executable slice present
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, field
import io
import json
import os
from pathlib import Path
import plistlib
import shutil
import stat
import struct
import sys
import zipfile

EXIT_OK = 0
EXIT_INVALID = 1
EXIT_ENCRYPTED = 2
EXIT_MISSING_EXEC = 3
EXIT_NO_ARM64 = 4

MAX_PLIST_BYTES = 16 * 1024 * 1024
MAX_SYMLINK_TARGET_BYTES = 4096
MAX_SYMLINK_HOPS = 40
MAX_FAT_ARCHES = 64
MAX_LOAD_CMDS_BYTES = 16 * 1024 * 1024
COPY_CHUNK_BYTES = 65536

# Mach-O & universal binary constants
MH_MAGIC_32 = 0xFEEDFACE
MH_CIGAM_32 = 0xCEFAEDFE
MH_MAGIC_64 = 0xFEEDFACF
MH_CIGAM_64 = 0xCFFAEDFE
FAT_MAGIC = 0xCAFEBABE
FAT_CIGAM = 0xBEBAFECA
FAT_MAGIC_64 = 0xCAFEBABF
FAT_CIGAM_64 = 0xBFBAFECA

CPU_TYPE_ARM64 = 0x0100000C
CPU_SUBTYPE_MASK = 0x00FFFFFF
CPU_SUBTYPE_ARM64E = 2
MH_EXECUTE = 2

LC_ENCRYPTION_INFO = 0x21
LC_ENCRYPTION_INFO_64 = 0x2C

# ZIP record signatures
SIG_LFH = b"PK\x03\x04"
SIG_CDH = b"PK\x01\x02"
SIG_EOCD = b"PK\x05\x06"
SIG_ZIP64_EOCD = b"PK\x06\x06"
SIG_ZIP64_LOC = b"PK\x06\x07"
EXTRA_ZIP64 = 0x0001
EXTRA_UNICODE_PATH = 0x7075


class PreflightError(Exception):
    """Structured preflight failure carrying a CLI exit code."""

    def __init__(self, message: str, code: int = EXIT_INVALID):
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass
class SliceInfo:
    arch: str
    cputype: int
    cpusubtype: int
    filetype: int
    offset: int
    size: int
    cryptid: int


@dataclass
class PreflightReport:
    ipa_path: str
    app_dir: str
    bundle_id: str
    display_name: str
    executable: str
    version: str
    build: str
    min_os: str
    slices: list[SliceInfo] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


@dataclass
class _ArchiveEntry:
    norm_path: str
    kind: str  # "dir", "file", "symlink"
    info: zipfile.ZipInfo
    link_target: str = ""
    mode: int = 0


def _check_extra_fields(extra: bytes, context: str) -> bytes | None:
    """Inspect ZIP extra fields for NUL bytes in Info-ZIP Unicode Path (0x7075) and return ZIP64 payload."""
    pos = 0
    total = len(extra)
    zip64_payload: bytes | None = None
    while pos + 4 <= total:
        tag, size = struct.unpack_from("<HH", extra, pos)
        pos += 4
        if pos + size > total:
            raise PreflightError(f"{context}: truncated ZIP extra field 0x{tag:04x}")
        payload = extra[pos:pos + size]
        pos += size
        if tag == EXTRA_UNICODE_PATH:
            if len(payload) < 5:
                raise PreflightError(f"{context}: truncated Unicode Path extra field")
            if payload[0] == 1 and b"\x00" in payload[5:]:
                raise PreflightError(f"{context}: NUL byte in Unicode Path extra field")
        elif tag == EXTRA_ZIP64:
            zip64_payload = payload
    return zip64_payload


def _find_eocd(f, file_size: int) -> tuple[int, int, int, int]:
    """Locate EOCD (with optional ZIP64 locator) and return (cd_entries, cd_size, cd_offset, eocd_pos)."""
    if file_size < 22:
        raise PreflightError("archive is too small to be a valid ZIP")
    scan_len = min(file_size, 22 + 65535)
    f.seek(file_size - scan_len)
    tail = f.read(scan_len)

    eocd_rel = -1
    search_end = len(tail)
    while True:
        idx = tail.rfind(SIG_EOCD, 0, search_end)
        if idx < 0:
            break
        if idx + 22 <= len(tail):
            comment_len = struct.unpack_from("<H", tail, idx + 20)[0]
            if idx + 22 + comment_len == len(tail):
                eocd_rel = idx
                break
        search_end = idx
    if eocd_rel < 0:
        raise PreflightError("missing ZIP End of Central Directory record")

    eocd_pos = file_size - scan_len + eocd_rel
    (_, _, _, cd_entries, cd_size, cd_offset, _) = struct.unpack_from("<HHHHIIH", tail, eocd_rel + 4)

    need_zip64 = (cd_entries == 0xFFFF or cd_size == 0xFFFFFFFF or cd_offset == 0xFFFFFFFF)
    if need_zip64:
        if eocd_pos < 20:
            raise PreflightError("missing ZIP64 EOCD locator")
        f.seek(eocd_pos - 20)
        loc = f.read(20)
        if len(loc) != 20 or loc[:4] != SIG_ZIP64_LOC:
            raise PreflightError("invalid ZIP64 EOCD locator")
        z64_off = struct.unpack_from("<Q", loc, 8)[0]
        if z64_off + 56 > file_size:
            raise PreflightError("ZIP64 EOCD offset out of bounds")
        f.seek(z64_off)
        z64 = f.read(56)
        if len(z64) != 56 or z64[:4] != SIG_ZIP64_EOCD:
            raise PreflightError("invalid ZIP64 EOCD record")
        (_, _, _, _, _, z_entries, z_size, z_offset) = struct.unpack_from("<QHHIIQQQ", z64, 4)
        if cd_entries == 0xFFFF:
            cd_entries = z_entries
        if cd_size == 0xFFFFFFFF:
            cd_size = z_size
        if cd_offset == 0xFFFFFFFF:
            cd_offset = z_offset

    if cd_offset + cd_size > file_size:
        raise PreflightError("ZIP Central Directory extends past end of file")
    return cd_entries, cd_size, cd_offset, eocd_pos


def audit_raw_zip_headers(ipa_path: Path) -> None:
    """Inspect raw Central Directory and Local File Headers for NUL bytes, mismatches, and truncation."""
    try:
        file_size = ipa_path.stat().st_size
    except OSError as exc:
        raise PreflightError(f"cannot stat archive: {exc}") from exc

    with ipa_path.open("rb") as f:
        cd_entries, cd_size, cd_offset, _ = _find_eocd(f, file_size)
        f.seek(cd_offset)
        cd_bytes = f.read(cd_size)
        if len(cd_bytes) != cd_size:
            raise PreflightError("truncated ZIP Central Directory")

        pos = 0
        seen = 0
        while pos < cd_size:
            if pos + 46 > cd_size:
                raise PreflightError("truncated Central Directory header")
            if cd_bytes[pos:pos + 4] != SIG_CDH:
                raise PreflightError(f"unexpected Central Directory signature at offset {cd_offset + pos}")
            comp_sz, uncomp_sz, fname_len, extra_len, comment_len = struct.unpack_from("<IIHHH", cd_bytes, pos + 20)
            lfh_off = struct.unpack_from("<I", cd_bytes, pos + 42)[0]
            rec_end = pos + 46 + fname_len + extra_len + comment_len
            if rec_end > cd_size:
                raise PreflightError("Central Directory entry extends past directory end")

            fname_raw = cd_bytes[pos + 46:pos + 46 + fname_len]
            extra_raw = cd_bytes[pos + 46 + fname_len:pos + 46 + fname_len + extra_len]
            if b"\x00" in fname_raw:
                raise PreflightError("NUL byte in ZIP Central Directory filename")
            z64 = _check_extra_fields(extra_raw, "Central Directory")

            if lfh_off == 0xFFFFFFFF:
                if z64 is None:
                    raise PreflightError("ZIP64 local header offset missing in extra field")
                zpos = 0
                if uncomp_sz == 0xFFFFFFFF:
                    zpos += 8
                if comp_sz == 0xFFFFFFFF:
                    zpos += 8
                if zpos + 8 > len(z64):
                    raise PreflightError("truncated ZIP64 local header offset")
                lfh_off = struct.unpack_from("<Q", z64, zpos)[0]

            if lfh_off + 30 > file_size:
                raise PreflightError("ZIP Local File Header offset out of bounds")
            f.seek(lfh_off)
            lfh_fixed = f.read(30)
            if len(lfh_fixed) != 30 or lfh_fixed[:4] != SIG_LFH:
                raise PreflightError(f"invalid Local File Header at offset {lfh_off}")
            lfh_fname_len, lfh_extra_len = struct.unpack_from("<HH", lfh_fixed, 26)
            if lfh_off + 30 + lfh_fname_len + lfh_extra_len > file_size:
                raise PreflightError("truncated Local File Header metadata")
            lfh_fname_raw = f.read(lfh_fname_len)
            lfh_extra_raw = f.read(lfh_extra_len)
            if b"\x00" in lfh_fname_raw:
                raise PreflightError("NUL byte in ZIP Local File Header filename")
            _check_extra_fields(lfh_extra_raw, "Local File Header")
            if lfh_fname_raw != fname_raw:
                raise PreflightError("ZIP Central Directory and Local File Header filenames disagree")

            pos = rec_end
            seen += 1

        if seen != cd_entries:
            raise PreflightError(f"ZIP Central Directory entry count mismatch ({seen} != {cd_entries})")


def _is_appledouble(parts: list[str]) -> bool:
    return bool(parts) and (parts[0] == "__MACOSX" or any(p.startswith("._") for p in parts))


def _normalize_member_path(raw_name: str) -> tuple[str, list[str], bool]:
    """Validate and normalize a ZIP member name; returns (norm_path, parts, is_trailing_slash)."""
    if not raw_name:
        raise PreflightError("empty ZIP member name")
    if "\x00" in raw_name:
        raise PreflightError("NUL byte in ZIP member name")
    if "\\" in raw_name:
        raise PreflightError(f"backslash not allowed in ZIP member name: {raw_name!r}")
    if raw_name.startswith("/"):
        raise PreflightError(f"absolute path not allowed in ZIP member name: {raw_name!r}")

    trailing_slash = raw_name.endswith("/")
    raw_parts = raw_name.split("/")
    parts: list[str] = []
    for part in raw_parts:
        if part in ("", "."):
            continue
        if part == "..":
            raise PreflightError(f"path traversal ('..') in ZIP member name: {raw_name!r}")
        parts.append(part)
    if not parts:
        raise PreflightError(f"member path collapses to root: {raw_name!r}")
    return "/".join(parts), parts, trailing_slash


def _read_bounded(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limit: int, label: str) -> bytes:
    """Read a ZIP member up to limit bytes without buffering unbounded output."""
    if info.file_size > limit:
        raise PreflightError(f"{label} exceeds size limit ({info.file_size} > {limit} bytes)")
    chunks: list[bytes] = []
    total = 0
    with zf.open(info, "r") as stream:
        while True:
            chunk = stream.read(min(COPY_CHUNK_BYTES, limit - total + 1))
            if not chunk:
                break
            total += len(chunk)
            if total > limit:
                raise PreflightError(f"{label} decompressed size exceeds limit ({limit} bytes)")
            chunks.append(chunk)
    return b"".join(chunks)


def _build_archive_index(zf: zipfile.ZipFile) -> dict[str, _ArchiveEntry]:
    """Validate all ZIP entries, reject shadowing/non-dir parents, and collect symlink targets."""
    entries: dict[str, _ArchiveEntry] = {}
    case_map: dict[str, str] = {}

    for info in zf.infolist():
        norm, parts, trailing_slash = _normalize_member_path(info.filename)
        if _is_appledouble(parts):
            continue

        posix_mode = (info.external_attr >> 16) & 0xFFFF
        ftype = stat.S_IFMT(posix_mode)
        if ftype in (stat.S_IFIFO, stat.S_IFCHR, stat.S_IFBLK, stat.S_IFSOCK):
            raise PreflightError(f"special file type not allowed in archive: {norm}")

        if ftype == stat.S_IFLNK:
            if trailing_slash:
                raise PreflightError(f"symlink entry cannot end with '/': {info.filename!r}")
            kind = "symlink"
            raw_target = _read_bounded(zf, info, MAX_SYMLINK_TARGET_BYTES, f"symlink {norm}")
            if b"\x00" in raw_target:
                raise PreflightError(f"NUL byte in symlink target for {norm}")
            try:
                link_target = raw_target.decode("utf-8")
            except UnicodeDecodeError as exc:
                raise PreflightError(f"non-UTF-8 symlink target for {norm}") from exc
            if not link_target or link_target.startswith("/") or "\\" in link_target:
                raise PreflightError(f"unsafe symlink target for {norm}: {link_target!r}")
        elif ftype == stat.S_IFDIR or trailing_slash:
            kind = "dir"
            link_target = ""
        else:
            kind = "file"
            link_target = ""

        if norm in entries:
            if not (entries[norm].kind == "dir" and kind == "dir"):
                raise PreflightError(f"duplicate archive member: {norm}")
            continue

        folded = norm.casefold()
        if folded in case_map and case_map[folded] != norm:
            prev = entries[case_map[folded]]
            if not (prev.kind == "dir" and kind == "dir"):
                raise PreflightError(f"case-insensitive member collision: {case_map[folded]} vs {norm}")
        else:
            case_map[folded] = norm

        entries[norm] = _ArchiveEntry(
            norm_path=norm,
            kind=kind,
            info=info,
            link_target=link_target,
            mode=posix_mode,
        )

    # Every ancestor directory of every entry must not be a file or symlink (exact or case-folded).
    for norm in entries:
        parts = norm.split("/")
        for depth in range(1, len(parts)):
            parent = "/".join(parts[:depth])
            parent_entry = entries.get(parent)
            if parent_entry is None:
                folded_parent = case_map.get(parent.casefold())
                if folded_parent is not None:
                    parent_entry = entries[folded_parent]
            if parent_entry is not None and parent_entry.kind != "dir":
                raise PreflightError(
                    f"archive member {norm} traverses non-directory parent {parent_entry.norm_path} ({parent_entry.kind})"
                )

    # Validate every symlink target upfront (expanding intermediate symlinks before '..').
    for norm, entry in entries.items():
        if entry.kind == "symlink":
            _resolve_path(entries, norm)
            parts = norm.split("/")
            if len(parts) >= 3 and parts[0] == "Payload" and parts[1].endswith(".app"):
                app_prefix = f"{parts[0]}/{parts[1]}"
                resolved = _resolve_path(entries, norm)
                if resolved != app_prefix and not resolved.startswith(app_prefix + "/"):
                    raise PreflightError(
                        f"symlink {norm} -> {entry.link_target!r} escapes app bundle {app_prefix}"
                    )

    return entries


def _resolve_path(entries: dict[str, _ArchiveEntry], path: str) -> str:
    """Resolve an archive path, expanding symlinks before applying '..' with loop detection."""
    queue = [p for p in path.split("/") if p and p != "."]
    resolved: list[str] = []
    hops = 0

    while queue:
        comp = queue.pop(0)
        if comp == "" or comp == ".":
            continue
        if comp == "..":
            if not resolved:
                raise PreflightError(f"symlink escape above archive root while resolving {path}")
            resolved.pop()
            continue

        resolved.append(comp)
        cur = "/".join(resolved)
        entry = entries.get(cur)
        if entry is not None and entry.kind == "symlink":
            hops += 1
            if hops > MAX_SYMLINK_HOPS:
                raise PreflightError(f"symlink loop detected while resolving {path}")
            resolved.pop()
            target_parts = [p for p in entry.link_target.split("/") if p and p != "."]
            queue = target_parts + queue

    if not resolved:
        raise PreflightError(f"resolved path is empty for {path}")
    return "/".join(resolved)


def safe_extract_payload(
    zf: zipfile.ZipFile,
    dest_dir: Path,
    raw_path: Path | None = None,
) -> Path:
    """Safely extract a ZIP archive into dest_dir: raw header audit, regular files first, leaf symlinks last."""
    src_path = raw_path if raw_path is not None else (Path(zf.filename) if zf.filename else None)
    if src_path is not None and src_path.is_file():
        audit_raw_zip_headers(src_path)

    entries = _build_archive_index(zf)
    dest_dir.mkdir(parents=True, exist_ok=True)
    root_real = dest_dir.resolve()

    def _safe_dest(rel: str) -> Path:
        parts = rel.split("/")
        cur = root_real
        for part in parts[:-1]:
            cur = cur / part
            if cur.is_symlink():
                raise PreflightError(f"refusing to traverse existing symlink {cur}")
        target = (cur / parts[-1])
        try:
            target.parent.resolve().relative_to(root_real)
        except ValueError as exc:
            raise PreflightError(f"extraction target escapes root: {rel}") from exc
        return target

    created_dirs: set[str] = set()

    def _ensure_dir(rel_dir: str) -> None:
        if not rel_dir or rel_dir in created_dirs:
            return
        parts = rel_dir.split("/")
        cur = root_real
        for i, part in enumerate(parts):
            sub = "/".join(parts[:i + 1])
            cur = cur / part
            if cur.is_symlink():
                raise PreflightError(f"refusing to create directory over symlink: {sub}")
            if not cur.exists():
                cur.mkdir(mode=0o755)
            elif not cur.is_dir():
                raise PreflightError(f"refusing to create directory over file: {sub}")
            created_dirs.add(sub)

    # Stage 1: directories
    for norm, entry in sorted(entries.items()):
        if entry.kind == "dir":
            _ensure_dir(norm)

    # Stage 2: regular files
    for norm, entry in sorted(entries.items()):
        if entry.kind != "file":
            continue
        parent_rel = norm.rsplit("/", 1)[0] if "/" in norm else ""
        if parent_rel:
            _ensure_dir(parent_rel)
        dst = _safe_dest(norm)
        if dst.is_symlink() or dst.is_dir():
            raise PreflightError(f"refusing to overwrite non-regular target: {norm}")
        with zf.open(entry.info, "r") as src, dst.open("wb") as out:
            while True:
                buf = src.read(COPY_CHUNK_BYTES)
                if not buf:
                    break
                out.write(buf)
        # Preserve execute bit safely; never set setuid/setgid/sticky bits.
        exec_bit = bool(entry.mode & 0o111)
        dst.chmod(0o755 if exec_bit else 0o644)

    # Stage 3: validated leaf symlinks LAST
    for norm, entry in sorted(entries.items()):
        if entry.kind != "symlink":
            continue
        parent_rel = norm.rsplit("/", 1)[0] if "/" in norm else ""
        if parent_rel:
            _ensure_dir(parent_rel)
        dst = _safe_dest(norm)
        if dst.exists() or dst.is_symlink():
            raise PreflightError(f"refusing to overwrite existing path with symlink: {norm}")
        os.symlink(entry.link_target, dst)

    return root_real


def _read_exact(stream, offset: int, size: int, label: str) -> bytes:
    stream.seek(offset)
    data = stream.read(size)
    if len(data) != size:
        raise PreflightError(f"truncated {label} (expected {size} bytes at offset {offset}, got {len(data)})")
    return data


def _arch_label(cputype: int, cpusubtype: int) -> str:
    if cputype == CPU_TYPE_ARM64:
        sub = cpusubtype & CPU_SUBTYPE_MASK
        return "arm64e" if sub == CPU_SUBTYPE_ARM64E else "arm64"
    return f"0x{cputype:x}"


def _inspect_thin_slice(
    stream,
    slice_offset: int,
    slice_size: int,
    expected_cputype: int | None = None,
) -> SliceInfo:
    if slice_size < 28:
        raise PreflightError("Mach-O slice smaller than header")
    head = _read_exact(stream, slice_offset, min(32, slice_size), "Mach-O header")
    magic_le = struct.unpack_from("<I", head, 0)[0]

    if magic_le in (MH_MAGIC_32, MH_CIGAM_32):
        endian = "<" if magic_le == MH_MAGIC_32 else ">"
        _, cputype, cpusubtype, filetype, _, _, _ = struct.unpack_from(endian + "7I", head, 0)
        if expected_cputype is not None and cputype != expected_cputype:
            raise PreflightError("fat slice cputype does not match embedded Mach-O header")
        return SliceInfo(
            arch=_arch_label(cputype, cpusubtype),
            cputype=cputype,
            cpusubtype=cpusubtype,
            filetype=filetype,
            offset=slice_offset,
            size=slice_size,
            cryptid=0,
        )

    if magic_le != MH_MAGIC_64:
        raise PreflightError(f"unsupported or corrupt Mach-O magic: 0x{magic_le:08x}")
    if slice_size < 32:
        raise PreflightError("truncated 64-bit Mach-O header")

    _, cputype, cpusubtype, filetype, ncmds, sizeofcmds, _, _ = struct.unpack_from("<8I", head, 0)
    if expected_cputype is not None and cputype != expected_cputype:
        raise PreflightError("fat slice cputype does not match embedded Mach-O header")

    if 32 + sizeofcmds > slice_size:
        raise PreflightError("Mach-O load commands extend past end of slice")
    if sizeofcmds > MAX_LOAD_CMDS_BYTES:
        raise PreflightError("Mach-O load commands exceed safety limit")

    # Non-ARM64 64-bit slices (e.g. x86_64 simulator slice) do not need ARM64 execute check.
    if cputype != CPU_TYPE_ARM64:
        return SliceInfo(
            arch=_arch_label(cputype, cpusubtype),
            cputype=cputype,
            cpusubtype=cpusubtype,
            filetype=filetype,
            offset=slice_offset,
            size=slice_size,
            cryptid=0,
        )

    if filetype != MH_EXECUTE:
        raise PreflightError(f"ARM64 Mach-O main binary is not MH_EXECUTE (filetype={filetype})")

    cmds = _read_exact(stream, slice_offset + 32, sizeofcmds, "Mach-O load commands")
    pos = 0
    cryptid = 0
    for idx in range(ncmds):
        if pos + 8 > sizeofcmds:
            raise PreflightError(f"truncated Mach-O load command #{idx}")
        cmd, cmdsize = struct.unpack_from("<II", cmds, pos)
        if cmdsize < 8 or (cmdsize % 4) != 0 or pos + cmdsize > sizeofcmds:
            raise PreflightError(f"malformed Mach-O load command #{idx} (cmd=0x{cmd:x}, size={cmdsize})")
        if cmd == LC_ENCRYPTION_INFO:
            if cmdsize < 20:
                raise PreflightError("truncated LC_ENCRYPTION_INFO command")
            cid = struct.unpack_from("<I", cmds, pos + 16)[0]
            if cid != 0:
                cryptid = cid
        elif cmd == LC_ENCRYPTION_INFO_64:
            if cmdsize < 24:
                raise PreflightError("truncated LC_ENCRYPTION_INFO_64 command")
            cid = struct.unpack_from("<I", cmds, pos + 16)[0]
            if cid != 0:
                cryptid = cid
        pos += cmdsize

    return SliceInfo(
        arch=_arch_label(cputype, cpusubtype),
        cputype=cputype,
        cpusubtype=cpusubtype,
        filetype=filetype,
        offset=slice_offset,
        size=slice_size,
        cryptid=cryptid,
    )


def inspect_macho_stream(stream, total_size: int) -> list[SliceInfo]:
    """Inspect a thin or universal (FAT_MAGIC / FAT_MAGIC_64) Mach-O binary stream."""
    if total_size < 4:
        raise PreflightError("executable is too small to be a Mach-O binary")
    magic_bytes = _read_exact(stream, 0, 4, "Mach-O magic")
    magic_be = struct.unpack(">I", magic_bytes)[0]
    magic_le = struct.unpack("<I", magic_bytes)[0]

    slices: list[SliceInfo] = []
    if magic_be in (FAT_MAGIC, FAT_CIGAM, FAT_MAGIC_64, FAT_CIGAM_64):
        wide = magic_be in (FAT_MAGIC_64, FAT_CIGAM_64)
        endian = ">" if magic_be in (FAT_MAGIC, FAT_MAGIC_64) else "<"
        if total_size < 8:
            raise PreflightError("truncated universal Mach-O header")
        nfat = struct.unpack(endian + "I", _read_exact(stream, 4, 4, "nfat_arch"))[0]
        if nfat == 0 or nfat > MAX_FAT_ARCHES:
            raise PreflightError(f"invalid universal Mach-O slice count: {nfat}")
        entry_size = 32 if wide else 20
        header_end = 8 + nfat * entry_size
        if header_end > total_size:
            raise PreflightError("universal Mach-O header table extends past EOF")
        table = _read_exact(stream, 8, nfat * entry_size, "fat_arch table")

        raw_slices: list[tuple[int, int, int, int]] = []
        for i in range(nfat):
            if wide:
                cputype, _, off, sz, _, _ = struct.unpack_from(endian + "IIQQII", table, i * 32)
            else:
                cputype, _, off, sz, _ = struct.unpack_from(endian + "IIIII", table, i * 20)
            if off < header_end or sz < 28 or off + sz > total_size:
                raise PreflightError(f"universal Mach-O slice #{i} out of bounds (off={off}, size={sz})")
            raw_slices.append((off, off + sz, cputype, sz))

        raw_slices.sort(key=lambda item: item[0])
        for prev, curr in zip(raw_slices, raw_slices[1:]):
            if prev[1] > curr[0]:
                raise PreflightError("universal Mach-O slices overlap")

        for off, _, cputype, sz in raw_slices:
            slices.append(_inspect_thin_slice(stream, off, sz, expected_cputype=cputype))
    elif magic_le in (MH_MAGIC_64, MH_MAGIC_32, MH_CIGAM_32):
        slices.append(_inspect_thin_slice(stream, 0, total_size))
    else:
        raise PreflightError(f"executable is not a valid Mach-O binary (magic={magic_bytes.hex()})")

    arm64_slices = [s for s in slices if s.cputype == CPU_TYPE_ARM64]
    if not arm64_slices:
        raise PreflightError("no ARM64 executable slice found", code=EXIT_NO_ARM64)
    for s in arm64_slices:
        if s.cryptid != 0:
            raise PreflightError(
                f"executable slice {s.arch} is FairPlay encrypted (cryptid={s.cryptid}); a decrypted IPA is required",
                code=EXIT_ENCRYPTED,
            )
    return slices


def inspect_macho_bytes(data: bytes) -> list[SliceInfo]:
    """Inspect a thin or universal Mach-O binary from an in-memory bytes buffer."""
    return inspect_macho_stream(io.BytesIO(data), len(data))


def _find_single_app_bundle(entries: dict[str, _ArchiveEntry]) -> str:
    """Locate the unique Payload/<Name>.app directory inside the archive index."""
    apps: set[str] = set()
    for norm in entries:
        parts = norm.split("/")
        if len(parts) >= 2 and parts[0] == "Payload" and parts[1].endswith(".app") and len(parts[1]) > 4:
            apps.add(f"Payload/{parts[1]}")
    if not apps:
        raise PreflightError("archive contains no Payload/*.app bundle")
    if len(apps) > 1:
        raise PreflightError(f"archive contains multiple .app bundles: {', '.join(sorted(apps))}")
    return next(iter(apps))


def preflight_ipa(ipa_path: Path, extract_dir: Path | None = None) -> PreflightReport:
    """Run full static security & compatibility preflight on ipa_path (and optional safe extraction)."""
    ipa_path = Path(ipa_path)
    if not ipa_path.is_file():
        raise PreflightError(f"IPA file not found: {ipa_path}")

    audit_raw_zip_headers(ipa_path)

    try:
        zf_ctx = zipfile.ZipFile(ipa_path, "r")
    except zipfile.BadZipFile as exc:
        raise PreflightError(f"corrupt ZIP archive: {exc}") from exc

    with zf_ctx as zf:
        entries = _build_archive_index(zf)
        app_dir = _find_single_app_bundle(entries)

        plist_rel = f"{app_dir}/Info.plist"
        plist_resolved = _resolve_path(entries, plist_rel) if plist_rel in entries else plist_rel
        plist_entry = entries.get(plist_resolved)
        if plist_entry is None or plist_entry.kind != "file":
            raise PreflightError(f"missing Info.plist inside {app_dir}")

        plist_bytes = _read_bounded(zf, plist_entry.info, MAX_PLIST_BYTES, plist_rel)
        try:
            info = plistlib.loads(plist_bytes)
        except Exception as exc:
            raise PreflightError(f"invalid Info.plist: {exc}") from exc
        if not isinstance(info, dict):
            raise PreflightError("Info.plist root object must be a dictionary")

        bundle_id = info.get("CFBundleIdentifier")
        executable = info.get("CFBundleExecutable")
        if not isinstance(bundle_id, str) or not bundle_id.strip():
            raise PreflightError("Info.plist missing non-empty CFBundleIdentifier")
        if not isinstance(executable, str) or not executable.strip():
            raise PreflightError("Info.plist missing non-empty CFBundleExecutable")
        if "/" in executable or "\\" in executable or "\x00" in executable or executable in (".", ".."):
            raise PreflightError(f"unsafe CFBundleExecutable value: {executable!r}")

        exec_rel = f"{app_dir}/{executable}"
        if exec_rel not in entries:
            raise PreflightError(f"missing CFBundleExecutable {exec_rel}", code=EXIT_MISSING_EXEC)
        exec_resolved = _resolve_path(entries, exec_rel)
        if exec_resolved != app_dir and not exec_resolved.startswith(app_dir + "/"):
            raise PreflightError(f"CFBundleExecutable resolves outside {app_dir}")
        exec_entry = entries.get(exec_resolved)
        if exec_entry is None or exec_entry.kind != "file":
            raise PreflightError(f"CFBundleExecutable is not a regular file: {exec_rel}", code=EXIT_MISSING_EXEC)

        with zf.open(exec_entry.info, "r") as exec_stream:
            slices = inspect_macho_stream(exec_stream, exec_entry.info.file_size)

        if extract_dir is not None:
            created_fresh = not extract_dir.exists()
            try:
                safe_extract_payload(zf, extract_dir, raw_path=ipa_path)
            except Exception:
                if created_fresh and extract_dir.exists():
                    shutil.rmtree(extract_dir, ignore_errors=True)
                raise

        display_name = str(info.get("CFBundleDisplayName") or info.get("CFBundleName") or executable)
        return PreflightReport(
            ipa_path=str(ipa_path),
            app_dir=app_dir,
            bundle_id=bundle_id,
            display_name=display_name,
            executable=executable,
            version=str(info.get("CFBundleShortVersionString") or ""),
            build=str(info.get("CFBundleVersion") or ""),
            min_os=str(info.get("MinimumOSVersion") or ""),
            slices=slices,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Static preflight validator for iOS .ipa packages.")
    parser.add_argument("ipa", type=Path, help="Path to the .ipa file")
    parser.add_argument("--extract", type=Path, default=None, help="Safely extract validated archive into DIR")
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON report to stdout")
    args = parser.parse_args(argv)

    try:
        report = preflight_ipa(args.ipa, extract_dir=args.extract)
    except PreflightError as exc:
        if args.as_json:
            print(json.dumps({"ok": False, "code": exc.code, "error": exc.message}))
        else:
            print(f"ipa-preflight: {exc.message}", file=sys.stderr)
        return exc.code

    if args.as_json:
        payload = asdict(report)
        payload["ok"] = True
        print(json.dumps(payload, indent=2))
    else:
        arches = ", ".join(s.arch for s in report.slices)
        ver = f" {report.version}" if report.version else ""
        print(f"OK: {report.display_name}{ver} ({report.bundle_id}) [{arches}] exec={report.executable}")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
