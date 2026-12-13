"""Defaults and Wi-Fi input checks for K90 desktop payloads."""
from pathlib import Path
import os
import sys

WIFI_BDF = "bd_p11.elf"
DESKTOP_ARGS = (
    "metal=1 cpufreq=1 fb_threads=2 gpu_coherent=1 autounlock=1 "
    "fb_flip=2 fb_beat=0 fb_hz=120 fb_ca_hz=120 fb_idle_probe=3 dl_max=1 "
    f"touch_poll_us=4000 pcie=10 pcie_power=1 pcie_sleep_clock=board pcie_bdf={WIFI_BDF} "
    "pcie_smps_hpm=1 pcie_bt_en=1 pcie_aop_pdc=1 pcie_rddm=1 wifi=1 wifi_mlo=1 wifi_station=1 wifi_awdl=1 "
    "ufs_write=1 ufs_native_auto_hibern8=2 bt=4 cam=5 fbwidth=1206 fbheight=2622 fbpitch=460"
)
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
    if needs_factory_wifi(options):
        needed = (set(WIFI_FIRMWARE) - {WIFI_BDF}) | {options.get("pcie_bdf", WIFI_BDF)}
        if not needed <= (pack.get("wifi_fw") or {}).keys():
            raise SystemExit("Wi-Fi firmware missing from packed root; see k90auto README §1")
    if options.get("bt") == "4" and not set(BT_FIRMWARE) <= (pack.get("bt_fw") or {}).keys():
        raise SystemExit("Bluetooth firmware missing from packed root; see k90auto README §1 or use bt=0")
