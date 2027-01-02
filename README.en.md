<div align="center">

[简体中文](README.md) · **English**

# Run iOS 26 natively on the REDMI K90

[HackiOS](https://github.com/oosexgang/hackios-xnu-kernel) runs iOS 26.6.2 directly on the **REDMI K90** (Snapdragon 8 Elite, codename `annibale`). Keep the factory Android installation and choose either system at startup.

[![Release](https://img.shields.io/badge/release-v0.3.15-blue)](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) [![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[Highlights](#1-highlights) · [Feature support](#2-feature-support) · [Installation](#3-installation) · [FAQ](#4-faq) · [How it works](#5-how-it-works) · [Development](#6-development-and-repositories) · [Disclaimer](#7-disclaimer)

</div>

> **This project is experimental.** Installing iOS leaves less storage space for Android. You can [uninstall HackiOS](docs/user-guide.md#13-卸载) to reclaim that space. Back up your data and [review the risks](#7-disclaimer) before you begin.

## 1. Highlights

- **Switch between iOS and Android** at startup without a computer. Apps, settings and data persist across restarts.
- The **120 Hz display** supports True Tone and Night Shift. The fingerprint sensor works even when the screen is off.
- Use a physical SIM for **5G data, VoNR calls and SMS**. You can also exchange photos with a Mac or mirror your screen wirelessly.
- Both cameras capture **Live Photos and 1080p video at 30 fps**.

## 2. Feature support

### System, storage and security

| Feature | Status | Details |
| --- | :---: | --- |
| System and apps | ✅ Supported | Customize the Lock Screen, use the Home Screen, Control Center, Notification Center and built-in apps, and take screenshots. Weather and its widget update automatically using your location. |
| K90 Control | ✅ Supported | Adjust the Dynamic Island mask, performance overlay, USB mode and boot options. Check local IPA files and export redacted diagnostics. [K90 Control guide](docs/k90-control.md) |
| Dual boot | ✅ Supported | Choose either system at startup. A separate volume stores iOS apps and settings. |
| App installation | ✅ Supported | Import decrypted `.ipa` or `.tipa` packages into the bundled TrollStore or open them from Files. |
| Passcode and Keychain | 🟡 Partial | Set or change a passcode. Device hardware keys and the passcode protect Keychain class keys. Without native per-file Data Protection, photos and ordinary app files remain readable offline from the data partition. [Security model](docs/plan/2026-12-25-keychain-class-key-design.md) |
| Fingerprint sensor (Touch ID) | 🟡 Partial | Enroll fingerprints and unlock with the screen on or off. Authentication relies on software without Apple Secure Enclave isolation. [Security limits](docs/analysis/2026-12-25-touchid-feasibility.md) |
| App Store and FairPlay | 🟡 Partial | Requires the Rootless environment (RootHide is not supported), ElleKit, tweak injection and the Apple Auth package from K90 Control. Supports Apple Account and iCloud sign-in and App Store downloads and installs; encrypted apps need a FairPlay authorization imported from your own account. APNs push is not included. [Guide](docs/apple-account-guide.md) |

### Display, graphics and input

| Feature | Status | Details |
| --- | :---: | --- |
| Graphics and display | ✅ Supported | 120 Hz refresh rate and hardware acceleration for common Metal and OpenGL ES apps and games. |
| Brightness and color | ✅ Supported | Auto-Brightness, True Tone and Night Shift. Brightness settings persist across restarts. |
| Touch and buttons | ✅ Supported | Multitouch, power and volume buttons, automatic locking and tap to wake. |
| Audio and haptics | ✅ Supported | Stereo speakers, earpiece calls, microphone recording and system haptics. |

### Networking, communication and peripherals

| Feature | Status | Details |
| --- | :---: | --- |
| Wi-Fi | ✅ Supported | Join open or secured networks and reconnect to saved networks after reboot. |
| Cellular | ✅ Supported | Use a physical SIM for 5G SA or LTE data, VoNR calls and SMS. Manage both SIM slots. |
| Bluetooth | ✅ Supported | Headsets support playback, calls and automatic reconnection. Bluetooth keyboards and mice also work. |
| Satellite positioning | ✅ Supported | Maps and other apps can obtain your location outdoors. |
| AirDrop | ✅ Supported | On by default. Send and receive photos with a Mac. |
| Screen mirroring | ✅ Supported | Mirror the screen from Control Center to a Mac on the same local network. |
| Wireless CarPlay | ✅ Supported | Find and connect to a car in Settings to use CarPlay on its display. |
| Infrared | ✅ Supported | Control TVs, set-top boxes, air conditioners and other appliances. |
| USB device mode | 🟡 Partial | Fastboot is the default. Enable native USB in K90 Control. Safe mode and the boot menu can restore Fastboot. [USB guide](docs/plan/2026-12-20-native-usb-design.md) |
| NFC | 🟡 Partial | Manually enable NFC to read ordinary tags or emulate access cards configured in Android. Apple Pay and Apple Wallet are unavailable. [NFC details](docs/analysis/2026-12-25-nfc-access-card-feasibility.md) |

### Media, sensors and power

| Feature | Status | Details |
| --- | :---: | --- |
| Cameras | ✅ Supported | Both cameras support photos, Live Photos, exposure control and 1080p video at 30 fps. The rear camera supports autofocus and flash. |
| Screen recording | ✅ Supported | Record from Control Center and save directly to Photos. |
| Video playback | ✅ Supported | Hardware decoding for H.264, 10-bit HEVC, VP9 and AV1. Stream video in the browser and apps. |
| Sensors | ✅ Supported | Accelerometer, gyroscope, magnetometer, step counting, screen rotation and proximity detection during calls. |
| Battery and thermals | ✅ Supported | Optional 80% charge limit, thermal protection and a low-power sleep mode when the screen is off and the phone is idle. |

[Download the latest release](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) · [Changelog and upgrade instructions](CHANGELOG.md)

## 3. Installation

Download `hackios-k90-<version>.tar.gz` and its matching `.sha256` file from [Releases](https://github.com/iola1999/hackios-redmi-k90-annibale/releases). Follow the [installation guide](docs/user-guide.md) (in Chinese) to build and flash the boot image. You can install a prebuilt release without Xcode or Docker.

### Getting help from a coding assistant

You can give a coding assistant the following instructions.

```text
Read docs/user-guide.md in https://github.com/iola1999/hackios-redmi-k90-annibale and guide me through the installation in English. Confirm my computer's operating system, phone model, storage capacity and desired iOS data volume size. Start with read-only checks of the phone and Android slot. Remind me to back up. Download and verify the release, then build the image. Before partitioning, test the boot menu and confirm I can return to Android. Before each partition change, image write or slot switch, explain the target, risks and recovery steps and wait for my confirmation.
```

### Requirements and installation order

- Your **phone** needs an unlocked bootloader and root access. Unlocking erases user data, so back up first. Reserve 16 GiB for the iOS system, your chosen amount of data space and about 9.8 GB of temporary space during installation.
- Your **computer** needs macOS or Linux with about 30 GB of free space and a filesystem that preserves POSIX permissions and symbolic links. See the [required tools and installation commands](docs/user-guide.md#2-准备条件).
- **Before installation**, [back up the partitions and personal data](docs/backup/README.md) and identify the Android slot. After building the image, [test the boot menu](docs/user-guide.md#7-临时启动检查屏幕) and confirm you can return to Android before following the [dual-boot guide](docs/plan/dual-boot-setup.md) to partition the phone.

## 4. FAQ

**Which phones can run this port?**

The REDMI K90 is the primary target. For an experimental installation on the global POCO F8 Pro (2510DPC44G), [test the v3 boot image](docs/user-guide.md#7-临时启动检查屏幕) first.

**Can I keep Android and my data?**

A normal installation keeps Android and your existing data, using some of the remaining space for iOS. Partition changes carry a risk of data loss, so [back up first](docs/backup/README.md). To reclaim the space and restore the original system, follow the [uninstall instructions](docs/user-guide.md#13-卸载) to restore the partition table and stock boot image.

**Why do I need to build the final image locally?**

The release omits iOS system files and manufacturer firmware. The tools extract the necessary files from [Apple's iPhone 17 IPSW](docs/user-guide.md#4-准备-ios-系统镜像) and your phone to build a boot image specific to that device.

**How do I upgrade?**

Back up your data and find your installed version in the [upgrade instructions](CHANGELOG.md#1-升级说明). Check whether you can keep your data and whether you need to migrate the data volume.

**How do I install apps?**

In Files, open a decrypted `.ipa` or `.tipa` package with TrollStore. See [installing and managing apps](docs/user-guide.md#11-日常使用与切换).

**What if the phone stops responding?**

If the phone has been connected to a computer since before startup, turn on the screen and hold five fingers on it for 1.5 seconds to return to Fastboot diagnostics. [Restarting and switching systems](docs/user-guide.md#11-日常使用与切换) · [Known issues](docs/user-guide.md#14-已知问题)

## 5. How it works

Android and iOS use separate boot slots. When you select iOS, the bootloader starts the K90 port of the XNU kernel with the stock iOS userland. The iOS system volume is read-only. A separate writable APFS volume stores apps and personal data. See the [architecture overview](docs/plan/architecture.md).

## 6. Development and repositories

Building from source requires a Mac with Xcode and Docker. See the [development guide](docs/development.md), [debugging guide](docs/plan/debugging-and-collaboration.md) and [device testing guide](docs/plan/device-test-playbook.md).

[Documentation](docs/README.md) · [Automated tests](tools/k90auto/README.md) · [Remote control from a Mac](tools/k90remote/README.md)

| Repository | Contents | Branch |
|---|---|---|
| [hackios-redmi-k90-annibale](https://github.com/iola1999/hackios-redmi-k90-annibale) | Documentation, scripts and submodule revisions | `main` |
| [hackios-xnu-kernel-redmi-k90-annibale](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale) | XNU, bootloader and Metal driver | `k90-port` |
| [hackios-xnu-userland-redmi-k90-annibale](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale) | Userland adaptations, image and graphics tools | `k90-port` |
| [TrollStore-redmi-k90-annibale](https://github.com/iola1999/TrollStore-redmi-k90-annibale) | App installer | `k90-port` |
| [hackios-mu-silicium-redmi-k90-annibale](https://github.com/iola1999/hackios-mu-silicium-redmi-k90-annibale) | UEFI for the K90. Clone separately. | `k90-port` |
| [hackios-k90-annibale-release](https://github.com/3939687517/hackios-k90-annibale-release) | v0.4.0 prebuilt package (App Store app downloads, APNs push, on-device 2FA codes, cpupower1 and camfix2) and packaging scripts | `main` |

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
