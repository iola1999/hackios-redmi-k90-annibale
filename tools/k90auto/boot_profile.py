"""Defaults and Wi-Fi input checks for K90 desktop payloads."""
from pathlib import Path
import os
import re
import sys

WIFI_BDF = "bd_p11.elf"
# What the kernel does not read alone: the loader sets up Wi-Fi memory, the camera and the battery
# from pcie=, cam= and battery= on the payload's command line, and the injected libraries read
# autounlock=, dl_max= and wifi_awdl= from kern.bootargs. Everything else the desktop needs is the
# kernel's own default (KERNEL_DEFAULTS).
DESKTOP_ARGS = "autounlock=1 dl_max=1 pcie=10 wifi_awdl=1 cam=5"
KERNEL_DEFAULTS = (Path(__file__).resolve().parents[2] /
                   "hackios-xnu-kernel/xnu/files/pexpert/gen/annibale_boot_defaults.h")
WIFI_FIRMWARE = ("amss20.bin", "regdb.bin", WIFI_BDF, "phy_ucode20.elf")
BT_FIRMWARE = ("hmtbtfw20.tlv", "hmtbtfw20.ver", "hmtnv20.bin")


def boot_options(cmdline):
    options = {}
    for word in cmdline.split():
        key, sep, value = word.partition("=")
        if key in options:
            raise SystemExit(f"duplicate {key} boot argument")
        options[key] = value if sep else None
    return options


def kernel_defaults():
    """ANNIBALE_BOOT_DEFAULTS: the values the kernel takes for arguments its command line lacks."""
    body = KERNEL_DEFAULTS.read_text().split("#define ANNIBALE_BOOT_DEFAULTS", 1)[1].split("#endif", 1)[0]
    return boot_options(" ".join(re.findall(r'"([^"]*)"', body)))


def effective_options(options):
    """The arguments the kernel reads: the command line's, then its defaults unless boot_defaults=0."""
    if options.get("boot_defaults") == "0":
        return dict(options)
    return {**kernel_defaults(), **options}


def needs_factory_wifi(options):
    return options.get("pcie") == "10"


def factory_wifi(root):
    path = Path(os.environ.get("K90_WIFI_MAC_FILE") or root / "fw-wifi/mac")
    if not path.is_file():
        raise SystemExit("missing factory Wi-Fi address: set K90_WIFI_MAC_FILE or import fw-wifi/mac; "
                         "use pcie=0 for an offline round")
    sys.path.insert(0, str(root / "xnuloader"))
    from wifi_mac import read_factory_mac
    try:
        return path.resolve(), read_factory_mac(path)
    except ValueError as error:
        raise SystemExit(str(error)) from error


def check_firmware(pack, options):
    options = effective_options(options)
    if needs_factory_wifi(options):
        needed = (set(WIFI_FIRMWARE) - {WIFI_BDF}) | {options.get("pcie_bdf", WIFI_BDF)}
        if not needed <= (pack.get("wifi_fw") or {}).keys():
            raise SystemExit("Wi-Fi firmware missing from packed root; see k90auto README §1")
    if options.get("bt") == "4" and not set(BT_FIRMWARE) <= (pack.get("bt_fw") or {}).keys():
        raise SystemExit("Bluetooth firmware missing from packed root; see k90auto README §1 or use bt=0")
