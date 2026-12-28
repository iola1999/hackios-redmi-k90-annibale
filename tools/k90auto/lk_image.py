"""Local checks for a K90 loader image sent to LK for temporary boot."""

import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hackios-xnu-kernel/tools"))
from loader_image import parse_header


# Recovery can also find an idle loader without sending an image.
IMAGE_SENT = "LOADER_IMAGE sent, idle loader verified"


def validate_loader_image(path):
    with Path(path).open("rb") as stream:
        parse_header(stream.read(8192), os.fstat(stream.fileno()).st_size)
