<div align="center">

[简体中文](README.md) · **English**

# Run iOS 26 natively on the REDMI K90

**`hackios-redmi-k90-annibale` · XNU 12377 + stock iOS 26.6.2 (23G90)**

This port of [HackiOS](https://github.com/oosexgang/hackios-xnu-kernel) runs XNU and an unmodified iOS userland on the **REDMI K90** (Snapdragon 8 Elite, SM8750, codename `annibale`). You can keep the factory Android installation and choose either system at boot.

[![Release](https://img.shields.io/badge/release-v0.3.9-blue)](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) [![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Highlights](#1-highlights) · [Feature support](#2-feature-support) · [Installation](#3-installation) · [FAQ](#4-faq) · [How it works](#5-how-it-works) · [Development](#6-development-and-repositories) · [Disclaimer](#7-disclaimer)

</div>

> **This project is experimental.** Installing iOS leaves less storage space for Android. You can [uninstall HackiOS](docs/user-guide.md#13-卸载) to reclaim that space. Back up your data and [review the risks](#7-disclaimer) before you begin.

## 1. Highlights

- **Native iOS 26.** The Lock Screen, Control Center, Home Screen weather widget and built-in apps such as Safari, Photos, Weather and Maps run on the phone. Screenshots, battery readings and storage statistics work.
- **120 Hz display.** Hardware rendering and zero-copy scanout support Home Screen animations, Lock Screen customization and common Metal and OpenGL ES games and apps. True Tone and Night Shift use hardware color adjustment. The SoC sleeps when the screen is off and the phone is idle. The test device averaged about 0.29 W in standby.
- **Calls and connectivity.** Use 5G data, VoNR calls and SMS with a physical SIM. Wi-Fi reconnects automatically. Bluetooth headsets, keyboards and mice work, as do outdoor satellite positioning, AirDrop and screen mirroring to a Mac.
- **Security and controls.** Set a passcode and enroll fingerprints with the ultrasonic sensor for screen-off unlock. Keychain class keys use TrustZone hardware binding. The built-in K90 Control app (`K90 控制`) manages the Dynamic Island mask, performance overlay, USB mode and boot options. It can inspect local IPA packages and export redacted diagnostics. Infrared remote control and NFC access cards are also available.
- **Camera and audio.** Use either camera for photos, Live Photos and 1080p video at 30 fps. The rear camera supports autofocus and flash. The port also supports stereo speakers, the earpiece, microphone recording and system haptics.
- **Dual boot.** On the K90, the boot menu lets you switch systems without a computer. A separate APFS data volume supports copy-on-write clones. Apps, preferences and screen brightness persist across restarts.
- **App installation.** Open decrypted `.ipa` or `.tipa` files in Files to install them with the bundled TrollStore. Installing a prebuilt release requires neither Xcode nor Docker.

## 2. Feature support

✅ Supported　🟡 Partial support　❌ Unavailable or outside the project scope

### System, storage and security

| Status | Feature | Details |
| :---: | --- | --- |
| ✅ | System and built-in apps | Lock Screen editing, Home Screen, Control Center, Notification Center, Settings, Safari, Photos, Weather, Maps and Calendar work. K90 Control provides system settings, local IPA checks and diagnostic exports. |
| ✅ | Weather and widgets | City search, forecasts and the Home Screen widget support location, data retrieval and refresh. |
| ✅ | Dual boot and persistent data | Choose iOS or Android at startup. The APFS data volume supports copy-on-write clones and retains apps and settings across reboots. |
| ✅ | App installation | TrollStore accepts decrypted `.ipa` and `.tipa` packages directly or through Files. |
| 🟡 | Passcode and Keychain | Set or change a passcode and use it to unlock the device. Device hardware keys and the passcode protect Keychain class keys. Apple Secure Enclave isolation and native per-file Data Protection are unavailable. [Security model](docs/plan/2026-12-25-keychain-class-key-design.md) |
| 🟡 | Under-display fingerprint sensor (Touch ID) | Enroll fingerprints, unlock with the screen on or off and choose from five animations. Fingerprint authentication relies on software trust without an Apple Secure Enclave. [Implementation and limits](docs/analysis/2026-12-25-touchid-feasibility.md) |
| ❌ | FairPlay and App Store | Native FairPlay and App Store support are outside the project scope. [App installation research](docs/analysis/2026-11-27-fairplay-appstore-feasibility.md) |

### Display, graphics and input

| Status | Feature | Details |
| :---: | --- | --- |
| ✅ | Graphics and display | 120 Hz hardware rendering, zero-copy scanout, Metal and OpenGL ES 3D apps and games, dark mode icons, an adjustable Dynamic Island mask and a performance overlay. |
| ✅ | Brightness, color and flashlight | Brightness control and restoration after reboot, hardware True Tone and Night Shift, thermal backlight limits and flashlight intensity control. |
| ✅ | Touch and buttons | Multitouch, power and volume buttons, automatic locking and tap to wake. |
| ✅ | Audio and haptics | Stereo speakers, call audio through the earpiece, volume controls, built-in microphone recording and iOS system haptics. |

### Networking, communication and peripherals

| Status | Feature | Details |
| :---: | --- | --- |
| ✅ | Wi-Fi | Join open or secured networks and reconnect to saved networks after reboot. |
| ✅ | Cellular | Physical SIMs support 5G SA and LTE data, two-way VoNR calls and SMS. Carrier and signal information appear in Settings and the status bar. Both SIM slots can be managed. |
| ✅ | Bluetooth | Headsets support pairing, playback, calls and automatic reconnection. Keyboards, mice and other Bluetooth HID devices work. |
| ✅ | Satellite positioning | Maps, Weather and other apps can obtain the current location outdoors. |
| ✅ | AirDrop and screen mirroring | AirDrop is on by default and supports photo transfers in both directions with a Mac. Use Screen Mirroring in Control Center to cast to a Mac on the same local network. |
| ✅ | Wireless CarPlay | Discover accessories, search for vehicles in Settings and use CarPlay on the vehicle display. |
| ✅ | Infrared | Built-in codes cover TVs, set-top boxes, air conditioners and other appliances. |
| 🟡 | USB device mode | Fastboot is the default debugging connection. Enable native USB device mode in K90 Control. Safe mode and the boot menu can restore Fastboot. [USB guide](docs/plan/2026-12-20-native-usb-design.md) |
| 🟡 | NFC | Manually enable NFC to read ordinary tags or emulate access cards provisioned in Android. Apple Pay and Apple Wallet are unavailable. [NFC details](docs/analysis/2026-12-25-nfc-access-card-feasibility.md) |

### Media, sensors and power

| Status | Feature | Details |
| :---: | --- | --- |
| ✅ | Cameras | Front and rear preview, camera switching, flash, autofocus, exposure adjustment, still photos, Live Photos and 1080p video at 30 fps. |
| ✅ | Screen recording | Record the screen from Control Center and save directly to Photos. |
| ✅ | Video and web browsing | Hardware decoding for H.264, 10-bit HEVC, VP9 and AV1. Safari and third-party apps can browse the web and stream video with audio. |
| ✅ | Sensors | Accelerometer, gyroscope, magnetometer, step counting, screen rotation, automatic brightness, True Tone and proximity detection during calls. |
| ✅ | Battery and thermals | Battery monitoring and charging management, an 80% charge limit, thermal protection and SoC sleep with the display off. The test phone averaged about 0.29 W in standby. |

[Download the latest release](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) · [Changelog and upgrade instructions](CHANGELOG.md)

## 3. Installation

Download `hackios-k90-<version>.tar.gz` and its matching `.sha256` file from [Releases](https://github.com/iola1999/hackios-redmi-k90-annibale/releases). The main archive contains the tools to build a boot image for your phone. The `-sapd-src` archive and GitHub's source archives are for developers. The detailed [installation guide](docs/user-guide.md) and most technical documents are in Chinese.

### Getting help from a coding assistant

You can give a coding assistant the following instructions.

```text
Read docs/user-guide.md in https://github.com/iola1999/hackios-redmi-k90-annibale and guide me through the installation in English. Confirm my computer's operating system, phone model, storage capacity and desired iOS data volume size. Start with read-only device checks and remind me to back up my data. Walk me through downloading the release, building the images and installing them. Wait for my confirmation before each partition change or flash operation.
```

### Requirements and installation order

- The **REDMI K90** needs an unlocked bootloader and root access through Magisk or KernelSU. Reserve 16 GiB for the iOS system and space for your chosen data volume. The last 32 MiB of that allocation hold `darwin_nvram`. You also need room in `/data/local/tmp` to stage a single image of about 9.8 GB.
- On your **computer**, use macOS or Linux with Python 3.10 or later, `cryptography`, 7-Zip 23 or later, `adb`, `fastboot` and about 30 GB of free space. Linux also needs `liblzfse1`.

1. [Back up the original boot partitions](docs/backup/README.md) and your personal data. Identify the Android slot before any write.
2. Verify and extract the main package. Prepare the iPhone 17 IPSW and your phone's firmware following the [installation guide](docs/user-guide.md).
3. Complete the [boot check](docs/user-guide.md#7-临时启动检查屏幕). If it passes, follow the [dual-boot guide](docs/plan/dual-boot-setup.md) to allocate space for iOS and install it.

## 4. FAQ

**Which phones can run this port?**

The REDMI K90 is the primary target. [A community member booted the 1 TB model to the iOS Home Screen](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/58#issuecomment-8149782719). You can also try the global POCO F8 Pro (2510DPC44G), though testing on that model has been limited.

**Can I keep Android and my data?**

A normal installation keeps Android and your existing data, using some of the remaining space for iOS. Partition changes carry a risk of data loss, so [back up first](docs/backup/README.md). To reclaim the space and restore the original system, follow the [uninstall instructions](docs/user-guide.md#13-卸载) to restore the partition table and stock boot image.

**Why do I need to build the final image locally?**

The project distributes neither iOS system files nor the phone manufacturer's firmware. The tools extract the required files from [Apple's iPhone 17 IPSW](docs/user-guide.md#4-准备-ios-系统镜像) and your own device.

**How do I upgrade?**

For a patch release you can usually reuse the extracted IPSW and firmware and flash a rebuilt `boot-ios.img` while keeping your data. For minor version changes and older `ANNFS001` data volumes, follow the [upgrade instructions](CHANGELOG.md#1-升级说明).

**Can I install apps from the App Store?**

Native FairPlay and App Store support are outside the project scope. Use the bundled TrollStore to install decrypted `.ipa` or `.tipa` packages from Files. See [installing apps](docs/user-guide.md#11-日常使用与切换).

**What if the phone stops responding?**

With a computer connected and the screen on, press and hold five fingers on the display for 1.5 seconds to flush pending writes and return to `xnuloader`. See [known issues](docs/user-guide.md#14-已知问题) and [GitHub Issues](https://github.com/iola1999/hackios-redmi-k90-annibale/issues).

## 5. How it works

The included `tools/release/assemble.py` script downloads and decrypts the official iPhone 17 IPSW images on your computer. It builds a root image with the GPU, Wi-Fi, Bluetooth, Iris video and camera firmware from your phone. It then packages the root image with the prebuilt kernel, the loader and your factory Wi-Fi address into a device-specific `boot-ios.img`.

The phone retains Qualcomm's stock LK bootloader and Android in the other slot. On the iOS slot, LK loads Mu-Silicium UEFI and `xnuloader` from the 96 MiB `boot` partition. The boot menu starts the project's XNU 12377 kernel with the stock iOS 26.6.2 userland.

At the end of UFS LUN 0, `darwin` holds the 16 GiB read-only system volume, `darwin_var` provides the writable APFS data volume mounted at `/private/var`, and the 32 MiB `darwin_nvram` partition stores NVRAM and kernel panic logs. See the [architecture overview](docs/plan/architecture.md).

## 6. Development and repositories

Building the kernel, userland and boot image from source requires a Mac with Xcode and Docker. The [development guide](docs/development.md) covers building and packaging releases. Read the [debugging guide](docs/plan/debugging-and-collaboration.md) and [device testing guide](docs/plan/device-test-playbook.md) before testing on hardware.

- The [documentation index](docs/README.md) links to [project status](docs/plan/2026-10-23-tracking.md), the [backlog](docs/backlog/README.md), the [roadmap](docs/plan/2026-10-26-roadmap.md), the [architecture](docs/plan/architecture.md), technical analysis in `docs/analysis/` and test reports in `docs/progress/`.
- `tools/` includes [k90auto](tools/k90auto/README.md) for unattended tests and `tools/release/` for packaging and local assembly. [K90Remote](tools/k90remote/README.md) lets you view and control the phone from a Mac. It reads the display over Fastboot, sends touch input through `anntouch` and follows screen rotation.

| Repository | Contents | Branch |
|---|---|---|
| [hackios-redmi-k90-annibale](https://github.com/iola1999/hackios-redmi-k90-annibale) | Documentation, scripts and the three submodule revisions | `main` |
| [hackios-xnu-kernel-redmi-k90-annibale](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale) | XNU, loader and Metal driver in `hackios-xnu-kernel/` | `k90-port` |
| [hackios-xnu-userland-redmi-k90-annibale](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale) | Userland adaptations, image tools and graphics tools in `hackios-xnu-userland/` | `k90-port` |
| [TrollStore-redmi-k90-annibale](https://github.com/iola1999/TrollStore-redmi-k90-annibale) | TrollStore installer and `trollstorehelper` in `TrollStore/` | `k90-port` |
| [hackios-mu-silicium-redmi-k90-annibale](https://github.com/iola1999/hackios-mu-silicium-redmi-k90-annibale) | Mu-Silicium fork providing UEFI for `annibale`. Clone separately. | `k90-port` |

This project builds on the HackiOS kernel, loader, userland and graphics tools released by [OOSEX GANG](https://github.com/oosexgang). The UEFI port is based on Mu-Silicium from [Project Silicium](https://github.com/Project-Silicium). Each repository retains its original licenses and copyright notices.

Original scripts and documentation in the top-level repository use the MIT License. Redistributed copies or substantial portions must retain the copyright and permission notices. The three submodules and third-party materials carry their own licenses. See the [top-level license](LICENSE).

## 7. Disclaimer

<details>

<summary>By downloading, building, installing or using this project, you acknowledge that you have read and agreed to the following terms. Click to expand.</summary>

- This experimental project is provided as is, without express or implied warranties, including merchantability, fitness for a particular purpose and non-infringement.
- Unlocking the bootloader, changing the GPT and flashing third-party boot images can cause data loss, prevent the phone from starting or affect your warranty. Make a complete backup and assess the risks before proceeding.
- The authors and contributors accept no liability for direct or indirect losses resulting from the use or misuse of this project or its tools and scripts.
- This project is unaffiliated with Apple Inc., Xiaomi, REDMI and Qualcomm. The repositories and releases do not distribute iOS system files or phone manufacturer firmware. Obtain those files lawfully and comply with their licenses.

</details>

## 8. Star History

[![Star History Chart](https://api.star-history.com/chart?repos=iola1999/hackios-redmi-k90-annibale&type=date&legend=top-left)](https://www.star-history.com/?repos=iola1999%2Fhackios-redmi-k90-annibale&type=date&legend=top-left)
