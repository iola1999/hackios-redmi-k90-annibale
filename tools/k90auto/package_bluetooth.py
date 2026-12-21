"""Prepare the 23G90 bluetoothd used by the packed root image.

At boot with defaultPoweredState=off, bluetoothd still calls its power-on and
power-off methods back to back. That transient power-on makes Settings briefly
observe Powered=1 and can leave the Bluetooth page stuck when the process is
relaunched on demand. Skip those two startup calls and keep the original
entitlements when the image is re-signed.
"""

from pathlib import Path
import hashlib
import subprocess
import tempfile

SOURCE_SHA256 = "a2a6065394e66cb91d637d6a480e1e07d8d3ed92f558ebbc4279bf8556517941"
NOP_ARM64 = bytes.fromhex("1f2003d5")
PATCHES = (
    (0x581208, bytes.fromhex("92000094")),
    (0x581210, bytes.fromhex("82010094")),
)


def patch_bluetoothd(source: Path, dest: Path) -> None:
    data = bytearray(source.read_bytes())
    digest = hashlib.sha256(data).hexdigest()
    if digest != SOURCE_SHA256:
        raise RuntimeError(
            f"unsupported bluetoothd SHA-256 {digest}; the startup patch targets 23G90 {SOURCE_SHA256}"
        )
    for offset, expected in PATCHES:
        actual = bytes(data[offset:offset + len(expected)])
        if actual != expected:
            raise RuntimeError(
                f"bluetoothd patch at {offset:#x} expected {expected.hex()}, found {actual.hex()}"
            )
        data[offset:offset + len(expected)] = NOP_ARM64

    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    dest.chmod(0o755)
    with tempfile.TemporaryDirectory() as temp:
        entitlements = Path(temp) / "bluetoothd.entitlements"
        with entitlements.open("wb") as output:
            subprocess.run(
                ["/usr/bin/codesign", "-d", "--entitlements", ":-", str(source)],
                stdout=output,
                stderr=subprocess.DEVNULL,
                check=True,
            )
        subprocess.run(
            [
                "/usr/bin/codesign",
                "--force",
                "--sign",
                "-",
                "--entitlements",
                str(entitlements),
                str(dest),
            ],
            stderr=subprocess.DEVNULL,
            check=True,
        )
    signed = subprocess.run(
        ["/usr/bin/codesign", "-dv", str(dest)],
        capture_output=True,
        text=True,
        check=True,
    )
    if "Signature=adhoc" not in signed.stderr:
        raise RuntimeError(f"{dest} is not ad-hoc signed after the startup patch")
