"""Prepare the 23G90 bluetoothd used by the packed root image.

At boot with defaultPoweredState=off, bluetoothd still calls its power-on and
power-off methods back to back. That transient power-on makes Settings briefly
observe Powered=1 and can leave the Bluetooth page stuck when the process is
relaunched on demand. Skip those two startup calls and update the page hashes of
the original code signature in place, which keeps its entitlements.

A release makes the file from the user's own IPSW with patch_bluetoothd_bytes()
(tools/release/localfiles.py), so this has to run on Linux as well.
"""

from pathlib import Path
import hashlib
import importlib.util

SOURCE_SHA256 = "a2a6065394e66cb91d637d6a480e1e07d8d3ed92f558ebbc4279bf8556517941"
NOP_ARM64 = bytes.fromhex("1f2003d5")
PATCHES = (
    (0x581208, bytes.fromhex("92000094")),
    (0x581210, bytes.fromhex("82010094")),
)
SIGNATURE_TOOLS = Path(__file__).resolve().parents[2] / "hackios-xnu-userland/userland/mkcommcenter.py"


def signature_tools():
    spec = importlib.util.spec_from_file_location("mkcommcenter", SIGNATURE_TOOLS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def patch_bluetoothd_bytes(data: bytes) -> tuple[bytes, dict]:
    """The patched program and its signature record (identifier, cdhash, entitlements)."""
    digest = hashlib.sha256(data).hexdigest()
    if digest != SOURCE_SHA256:
        raise ValueError(
            f"unsupported bluetoothd SHA-256 {digest}; the startup patch targets 23G90 {SOURCE_SHA256}"
        )
    patched = bytearray(data)
    for offset, expected in PATCHES:
        actual = bytes(data[offset:offset + len(expected)])
        if actual != expected:
            raise ValueError(
                f"bluetoothd patch at {offset:#x} expected {expected.hex()}, found {actual.hex()}"
            )
        patched[offset:offset + len(expected)] = NOP_ARM64
    macho = signature_tools()
    layout = macho.parse_macho(data)
    macho.rehash_codesig(patched, layout, [{"patch_offset": offset} for offset, _ in PATCHES])
    return bytes(patched), macho.parse_code_signature(bytes(patched), layout)


def patch_bluetoothd(source: Path, dest: Path) -> None:
    patched, _ = patch_bluetoothd_bytes(source.read_bytes())
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(patched)
    dest.chmod(0o755)
