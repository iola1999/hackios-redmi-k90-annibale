<div align="center">

**简体中文** · [English](README.en.md)

# REDMI K90 运行原生 iOS 26

[HackiOS](https://github.com/oosexgang/hackios-xnu-kernel) 让 **REDMI K90（骁龙 8 至尊版，代号 `annibale`）** 直接运行 iOS 26.6.2。保留原厂 Android，开机时可选择系统。

[![release](https://img.shields.io/badge/release-v0.3.15-blue)](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) [![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[亮点](#1-亮点) · [支持状态](#2-支持状态) · [体验与安装](#3-体验与安装) · [常见问题](#4-常见问题) · [工作原理](#5-工作原理) · [开发与仓库](#6-开发与仓库) · [免责声明](#7-免责声明)

</div>

> **本项目仍处于实验阶段。** 安装 iOS 后，Android 可用的存储空间会减少（[可卸载恢复](docs/user-guide.md#13-卸载)）。请先备份重要数据并阅读[风险说明](#7-免责声明)。

## 1. 亮点

- **开机时切换 iOS 和 Android**，无需连接电脑。重启后保留应用、设置和数据。
- **120 Hz 屏幕**支持原彩显示和夜览，熄屏时也能用屏下指纹解锁。
- 插入实体 SIM 卡即可使用 **5G 上网、VoNR 通话和短信**。还能与 Mac 互传照片、无线投屏。
- 前后摄像头均可拍摄**实况照片和 1080p 30 fps 视频**。

## 2. 支持状态

### 系统、存储与安全

| 功能 | 状态 | 说明 |
| --- | :---: | --- |
| 系统与内置应用 | ✅ 支持 | 可自定义锁屏、截屏，使用主屏、控制中心、通知中心和常用系统应用。天气和主屏小组件会按当前位置更新。 |
| K90 控制 | ✅ 支持 | 可调整灵动岛遮罩、性能悬浮窗、USB 模式和启动选项，检查本地 IPA 并导出脱敏诊断信息。[使用指南](docs/k90-control.md) |
| 双系统 | ✅ 支持 | 开机时选择系统，iOS 应用和设置保存在独立数据卷中。 |
| 应用安装 | ✅ 支持 | 可在预装的 TrollStore 中导入已解密的 `.ipa` 或 `.tipa`，也可从「文件」打开。 |
| 锁屏密码与钥匙串 | 🟡 部分支持 | 可设置和更改锁屏密码。钥匙串类密钥由设备硬件密钥和锁屏密码共同保护。iOS 数据卷缺少原生逐文件保护，照片和普通应用文件仍可从数据分区离线读取。[保护范围](docs/plan/2026-12-25-keychain-class-key-design.md) |
| 屏下指纹（Touch ID） | 🟡 部分支持 | 可录入指纹，在亮屏或熄屏时按压解锁。指纹验证依赖软件，缺少 Apple 安全隔区（SEP）的硬件隔离。[安全边界](docs/analysis/2026-12-25-touchid-feasibility.md) |
| App Store 与 FairPlay | 🟡 部分支持 | 必须使用 Rootless 无根环境（不支持 RootHide），安装 ElleKit 并开启插件注入，并在「K90 控制」安装 Apple Auth 兼容包。支持 Apple 账户、iCloud 登录与 App Store 下载安装；加密应用需导入本人账号的 FairPlay 授权。不含 APNs 推送。[使用指南](docs/apple-account-guide.md) |

### 显示、图形与交互

| 功能 | 状态 | 说明 |
| --- | :---: | --- |
| 图形与显示 | ✅ 支持 | 支持 120 Hz 刷新率和硬件加速，可运行常见的 Metal 与 OpenGL ES 应用和游戏。 |
| 亮度与色彩 | ✅ 支持 | 支持自动亮度、原彩显示和夜览，重启后保留亮度设置。 |
| 触摸与按键 | ✅ 支持 | 支持多点触控、电源键、音量键、自动锁屏和轻点唤醒。 |
| 声音与触感 | ✅ 支持 | 支持双扬声器外放、听筒通话、麦克风录音和系统触觉反馈。 |

### 网络、通信与外设

| 功能 | 状态 | 说明 |
| --- | :---: | --- |
| Wi-Fi | ✅ 支持 | 可连接开放或加密网络，重启后自动重连已保存的网络。 |
| 蜂窝网络 | ✅ 支持 | 实体 SIM 卡支持 5G SA／LTE 上网、VoNR 通话和短信收发，可管理两个卡槽。 |
| 蓝牙 | ✅ 支持 | 蓝牙耳机支持播放、通话和自动重连，可连接蓝牙键盘和鼠标。 |
| 卫星定位 | ✅ 支持 | 地图等应用可在室外获取当前位置。 |
| 隔空投送 | ✅ 支持 | 默认开启，可与 Mac 双向传送照片。 |
| 屏幕镜像 | ✅ 支持 | 可从控制中心无线投屏到同一局域网内的 Mac。 |
| 无线 CarPlay | ✅ 支持 | 可在设置中搜索并连接车辆，在车载屏幕上使用 CarPlay。 |
| 红外遥控 | ✅ 支持 | 可遥控电视、机顶盒、空调等家电。 |
| USB 设备模式 | 🟡 部分支持 | 默认使用 Fastboot。可在「K90 控制」中启用原生 USB 模式，通过安全模式或开机菜单恢复 Fastboot。[说明](docs/plan/2026-12-20-native-usb-design.md) |
| NFC | 🟡 部分支持 | 手动开启后可读取普通标签，模拟在 Android 中预先配置的门禁卡。不支持 Apple Pay 或 Apple Wallet。[使用条件](docs/analysis/2026-12-25-nfc-access-card-feasibility.md) |

### 媒体、传感与电源

| 功能 | 状态 | 说明 |
| --- | :---: | --- |
| 相机 | ✅ 支持 | 前后摄像头支持拍照、实况照片、曝光调节和 1080p 30 fps 录像。后摄支持自动对焦和闪光灯。 |
| 屏幕录制 | ✅ 支持 | 从控制中心录屏并保存到相册。 |
| 视频播放 | ✅ 支持 | 支持 H.264、10 位 HEVC、VP9 和 AV1 硬件解码，可在浏览器和应用中播放在线视频。 |
| 传感器 | ✅ 支持 | 支持加速度计、陀螺仪、磁力计、计步、屏幕旋转和通话贴耳感应。 |
| 电池与温控 | ✅ 支持 | 可将充电上限设为 80%。支持温控保护和熄屏空闲时的芯片休眠。 |

[下载最新版](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) · [更新日志与升级说明](CHANGELOG.md)

## 3. 体验与安装

从 [Releases](https://github.com/iola1999/hackios-redmi-k90-annibale/releases) 下载主包 `hackios-k90-<版本号>.tar.gz` 和同名的 `.sha256` 校验文件，按[体验说明](docs/user-guide.md)合成引导镜像并写入手机，全程不需要 Xcode 和 Docker。

### 让 AI Agent 引导体验

把下面这段话发给 AI 编程助手。

```text
请按 https://github.com/iola1999/hackios-redmi-k90-annibale 的 docs/user-guide.md 引导我安装。先确认电脑系统、手机型号、存储容量和 iOS 数据盘大小。只读核对设备与 Android 槽位，提醒我备份。下载并校验发布包，合成镜像。分区前先临时启动，确认菜单显示正常且能返回 Android。每次改分区、写入镜像或切换槽位前，说明目标、风险和恢复方法，等我确认。
```

### 准备与流程概览

- **手机**需要解锁 bootloader 并取得 root 权限。解锁会清空用户数据，请先备份。为 iOS 预留 16 GiB 系统空间和自选大小的数据空间，写入时还需要约 9.8 GB 临时空间。
- **电脑**需要 macOS 或 Linux、约 30 GB 可用空间，以及能保留 POSIX 权限和符号链接的文件系统。工具和安装命令见[准备条件](docs/user-guide.md#2-准备条件)。
- **安装前**先[备份分区和个人数据](docs/backup/README.md)，确认 Android 所在槽位。合成镜像后[临时启动](docs/user-guide.md#7-临时启动检查屏幕)，确认菜单显示正常且能返回 Android，再按[部署手册](docs/plan/dual-boot-setup.md)划分分区并安装。

## 4. 常见问题

- **支持哪些机型？** 主要支持 REDMI K90。全球版 POCO F8 Pro（2510DPC44G）可试装，先按[临时启动说明](docs/user-guide.md#7-临时启动检查屏幕)试用 v3 镜像。
- **安装后还能保留 Android 和原来的数据吗？** 正常安装会保留 Android 和已有数据，从剩余空间里划出一部分给 iOS。分区操作有丢失数据的风险，请先[做好备份](docs/backup/README.md)。如需恢复原有空间和系统，请按[卸载说明](docs/user-guide.md#13-卸载)还原分区表和原厂引导镜像。
- **为什么要在本地合成镜像？** 发布包不含 iOS 系统文件和厂商固件。安装工具从 [Apple 的 iPhone 17 IPSW](docs/user-guide.md#4-准备-ios-系统镜像) 和你的手机提取所需文件，生成这台手机专用的引导镜像。
- **如何升级？** 先备份数据，按[升级说明](CHANGELOG.md#1-升级说明)查找当前安装的版本，确认能否保留数据及是否需要迁移数据卷。
- **怎样安装应用？** 在「文件」中用 TrollStore 打开已解密的 `.ipa` 或 `.tipa`。[安装与管理应用](docs/user-guide.md#11-日常使用与切换)
- **手机卡住时怎么退出？** 如果开机前已连接电脑并保持连接，亮屏时用五指同时按住屏幕 1.5 秒，可退回 Fastboot 调试模式。[重启与切换系统](docs/user-guide.md#11-日常使用与切换) · [已知问题](docs/user-guide.md#14-已知问题)

## 5. 工作原理

Android 和 iOS 使用不同的启动槽位。选择 iOS 时，引导程序启动适配 K90 的 XNU 内核，运行原版 iOS 用户态。iOS 系统卷只读，应用和个人数据保存在独立的可写 APFS 卷中。[架构总览](docs/plan/architecture.md)

## 6. 开发与仓库

从源码构建需要装有 Xcode 和 Docker 的 Mac。参阅[开发指南](docs/development.md)、[排查与协作手册](docs/plan/debugging-and-collaboration.md)和[真机调试手册](docs/plan/device-test-playbook.md)。

[文档目录](docs/README.md) · [自动化测试](tools/k90auto/README.md) · [Mac 远程控制](tools/k90remote/README.md)

| 仓库 | 内容 | 分支 |
|---|---|---|
| [hackios-redmi-k90-annibale](https://github.com/iola1999/hackios-redmi-k90-annibale) | 文档、脚本和子模块版本 | `main` |
| [hackios-xnu-kernel-redmi-k90-annibale](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale) | XNU、引导程序与 Metal 驱动 | `k90-port` |
| [hackios-xnu-userland-redmi-k90-annibale](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale) | 用户态适配、镜像与图形工具 | `k90-port` |
| [TrollStore-redmi-k90-annibale](https://github.com/iola1999/TrollStore-redmi-k90-annibale) | 应用安装器 | `k90-port` |
| [hackios-mu-silicium-redmi-k90-annibale](https://github.com/iola1999/hackios-mu-silicium-redmi-k90-annibale) | K90 的 UEFI，需单独克隆 | `k90-port` |
| [hackios-k90-annibale-release](https://github.com/3939687517/hackios-k90-annibale-release) | v0.4.0 预编译固件包（App Store 新应用获取、APNs 推送、本机生成 2FA 验证码，含 cpupower1 与 camfix2）与打包脚本 | `main` |

本项目基于 [OOSEX GANG](https://github.com/oosexgang) 的 HackiOS 内核与用户态仓库，感谢原作者开放 XNU 移植、loader、用户态适配和图形工具；UEFI 基于 [Project Silicium](https://github.com/Project-Silicium) 的 Mu-Silicium，原有许可证和版权声明保留在各仓库中。

顶层仓库的原创脚本和文档采用 MIT 许可证，分发副本或实质性部分时须保留版权声明和许可声明；三个子模块和第三方材料的许可见各自的版权文件，详见[顶层许可证](LICENSE)。

## 7. 免责声明

<details>

<summary>下载、构建、安装或使用本项目，即表示你已阅读并同意以下条款（点击展开）</summary>

- 本项目仍处于实验阶段，按现状提供，不附带任何明示或默示的担保，包括但不限于适销性、特定用途适用性与不侵权的担保。
- 解锁 bootloader、修改 GPT 分区表与刷入第三方引导镜像存在风险，可能导致数据丢失、设备无法启动或影响保修；操作前请自行完整备份并评估风险。
- 作者与贡献者不对因使用或误用本项目及其工具脚本而产生的任何直接或间接损失承担责任。
- 本项目与 Apple Inc.、Xiaomi / REDMI 及 Qualcomm 没有任何关联，仓库和 Release 不包含也不分发任何 iOS 系统文件与手机厂商固件，相关文件由使用者自行合法获取并遵守对应许可协议。

</details>

## 8. Star History

[![Star History Chart](https://api.star-history.com/chart?repos=iola1999/hackios-redmi-k90-annibale&type=date&legend=top-left)](https://www.star-history.com/?repos=iola1999%2Fhackios-redmi-k90-annibale&type=date&legend=top-left)
