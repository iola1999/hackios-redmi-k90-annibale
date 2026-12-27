"""Local checks for a K90 loader image sent to LK for temporary boot."""

import os
from pathlib import Path
import struct


# Recovery can also find an idle loader without sending an image.
IMAGE_SENT = "LOADER_IMAGE sent, idle loader verified"


def validate_loader_image(path):
    """Check the Android v1 header and compressed kernel prefix before device I/O."""
    with Path(path).open("rb") as stream:
        head = stream.read(48)
        if len(head) != 48 or head[:8] != b"ANDROID!":
            raise ValueError("expected an Android boot image")
        size, = struct.unpack_from("<I", head, 8)
        page, version, os_version = struct.unpack_from("<III", head, 36)
        if version != 1 or os_version == 0:
            raise ValueError("expected a K90 v1 header with nonzero os_version")
        if page < 2048 or size < 2 or page + size > os.fstat(stream.fileno()).st_size:
            raise ValueError("kernel bounds are invalid")
        stream.seek(page)
        if stream.read(2) != b"\x1f\x8b":
            raise ValueError("compressed loader prefix is missing")
