<div align="center">

# REDMI K90 运行原生 iOS 26

**`hackios-redmi-k90-annibale` · XNU 12377 + 原版 iOS 26.6.2 (23G90)**

将 [HackiOS](https://github.com/oosexgang/hackios-xnu-kernel)（XNU + 未修改的 iOS 用户态）移植到 **REDMI K90（骁龙 8 至尊版 / SM8750，代号 `annibale`）**，保留原厂 Android 双系统切换。

[![release](https://img.shields.io/badge/release-v0.3.8-blue)](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) [![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[亮点](#1-亮点) · [支持状态](#2-支持状态) · [体验与安装](#3-体验与安装) · [常见问题](#4-常见问题) · [工作原理](#5-工作原理) · [开发与仓库](#6-开发与仓库) · [免责声明](#7-免责声明)

</div>

> **实验阶段**：项目目前仅在一台 256 GB 的 REDMI K90 上完成完整验证，其他存储容量或屏幕批次的机型需自行核对兼容性。首次安装会在线缩容 Android 的 `userdata` 分区，操作前请先备份个人数据，并阅读文末的[免责声明](#7-免责声明)。

## 1. 亮点

- **真机直接运行 iOS 26**：直接在手机硬件上运行原版 iOS 26.6.2，锁屏、控制中心、主屏天气小组件以及 Safari、照片、天气和地图等系统应用均可正常使用，支持截屏与电量、储存空间统计。
- **120 Hz 高刷、原彩显示与芯片级待机**：支持 120 Hz 硬件渲染、零拷贝扫描输出、原彩显示与夜览硬件色彩调节，桌面流畅翻页并支持锁屏自定义编辑，可运行常见 Metal 与 OpenGL ES 3D 应用和游戏；熄屏空闲时整颗芯片休眠，测试机待机平均约 0.29 W。
- **5G 通话上网与跨设备互联**：插卡可使用 5G 上网、VoNR 通话和短信；支持 Wi-Fi 自动重连、蓝牙耳机播放通话、蓝牙键鼠外设、室外卫星定位，以及与 Mac 的隔空投送和无线投屏。
- **屏下指纹、钥匙串加密与系统控制**：支持锁屏密码、TrustZone 硬件绑定的钥匙串类密钥加密、超声波屏下指纹（Touch ID）录入与熄屏按压解锁；内置「K90 控制」应用随刷机开机自动安装，可实时调节灵动岛遮罩、性能悬浮窗、可选原生 USB 模式与启动选项，并支持本地 IPA 预检与脱敏诊断导出；同时支持红外遥控与 NFC 门禁卡功能。
- **拍照、实况照片与细腻震感**：前后摄像头均可预览拍照（后摄支持自动对焦与闪光灯）、实况照片（Live Photo）拍摄与 1080p 30 fps 录像，配双扬声器外放与通话听筒，支持内置麦克风录音和对齐 iPhone 的系统触觉反馈。
- **双系统一键切换，重启保留数据**：Android 保留在另一槽位，开机菜单无需连电脑即可自由切换；独立 APFS 数据卷支持写时复制克隆，应用、设置与屏幕亮度跨重启自动保存。
- **自由安装应用，上手门槛低**：预装 `TrollStore`，可从「文件」App 原地打开并安装第三方 `.ipa`／`.tipa` 应用；刷机准备只需常见工具，安装过程不需要 Xcode 和 Docker。

## 2. 支持状态

✅ 支持　🟡 部分支持　❌ 暂不支持 / 不列入目标

### 系统、存储与安全

| 状态 | 功能 | 说明 |
| :---: | --- | --- |
| ✅ | 系统与基础应用 | 支持锁屏、锁屏自定义编辑、主屏、控制中心、通知中心及设置、Safari、照片、天气、地图、日历等系统应用，内置「K90 控制」应用用于系统调节、本地 IPA 预检与诊断导出 |
| ✅ | 天气与小组件 | 天气搜城预报与主屏天气小组件均可正常定位、取数与刷新 |
| ✅ | 双系统与数据保留 | 开机菜单无需电脑自由切换 iOS 或 Android；独立 APFS 数据卷支持写时复制克隆，系统设置、已安装应用与偏好配置跨重启保留 |
| ✅ | 应用安装 | 预装 TrollStore，支持直接导入或从「文件」App 原地打开安装解密后的 `.ipa`／`.tipa` 应用 |
| 🟡 | 锁屏密码与钥匙串 | 支持设置、更改密码与锁屏验证，钥匙串类密钥采用本机硬件密钥与密码加密；缺少 Apple SEP 硬件隔离与原生逐文件数据保护。[保护范围](docs/plan/2026-12-25-keychain-class-key-design.md) |
| 🟡 | 屏下指纹（Touch ID） | 默认启用超声波屏下指纹，支持指纹录入、亮屏与熄屏按压解锁及 5 套指示动效切换；依赖软件信任、无 Apple SEP。[实现与边界](docs/analysis/2026-12-25-touchid-feasibility.md) |
| ❌ | FairPlay 与 App Store | 原生 FairPlay 与 App Store 不列入项目目标，离线解密经 TrollStore 安装的可行性见[专题调研](docs/analysis/2026-11-27-fairplay-appstore-feasibility.md) |

### 显示、图形与交互

| 状态 | 功能 | 说明 |
| :---: | --- | --- |
| ✅ | 图形与显示 | 支持 120 Hz 硬件渲染与零拷贝扫描输出，可运行常见 Metal 与 OpenGL ES 3D 应用和游戏，支持深色模式图标、实时调节灵动岛遮罩与性能悬浮窗 |
| ✅ | 亮度、色彩与手电筒 | 亮度滑块、跨重启亮度记忆、原彩显示与夜览硬件色彩调节、电池温控背光上限及手电筒档位调节均可用 |
| ✅ | 触摸与按键 | 多点触控、电源键和音量键可用，支持自动锁屏计时与熄屏单击唤醒 |
| ✅ | 声音与触感 | 双扬声器外放、通话听筒与音量调节可用，支持内置麦克风录音与对齐 iPhone 的系统触觉反馈 |

### 网络、通信与外设

| 状态 | 功能 | 说明 |
| :---: | --- | --- |
| ✅ | Wi-Fi | 正常联网并在重启后自动重连已保存网络，支持加密与开放无线网络接入 |
| ✅ | 蜂窝网络 | 插入实体 SIM 卡后支持 5G SA／LTE 移动数据、VoNR 双向通话与短信收发，状态栏与设置正常显示运营商和信号格，支持双卡槽位管理 |
| ✅ | 蓝牙 | 支持蓝牙耳机配对、音乐播放、通话与自动重连，以及蓝牙键盘、鼠标等外接 HID 外设 |
| ✅ | 卫星定位 | 室外支持卫星定位，可在地图和天气等应用中获取当前位置 |
| ✅ | 隔空投送与无线投屏 | 隔空投送默认开启，支持与 Mac 配对双向传图；控制中心屏幕镜像支持将画面无线投屏到同一局域网内的 Mac |
| ✅ | 无线 CarPlay | 支持无线 CarPlay 配件发现与投屏服务，可在设置中搜索并连接车辆 |
| ✅ | 红外遥控 | 内置常见家电与空调码库，可遥控电视、机顶盒、空调等设备 |
| 🟡 | USB 设备模式 | 默认保持 Fastboot 调试连接；可在「K90 控制」中开启可选的原生 USB 设备模式（保留安全模式与开机菜单恢复 Fastboot）。[说明](docs/plan/2026-12-20-native-usb-design.md) |
| 🟡 | NFC | 支持模拟 Android 侧预置门禁卡与普通标签读取（需手动开启），不支持 Apple Pay／Apple Wallet。[说明](docs/analysis/2026-12-25-nfc-access-card-feasibility.md) |

### 媒体、传感与电源

| 状态 | 功能 | 说明 |
| :---: | --- | --- |
| ✅ | 相机 | 前后摄预览、切换、闪光灯、自动对焦、曝光调节、拍照、实况照片（Live Photo）与 1080p 30 fps 录像可用 |
| ✅ | 屏幕录制 | 控制中心可录制屏幕并直接保存到相册 |
| ✅ | 视频播放与网页 | 支持 H.264、HEVC 10-bit、VP9 与 AV1 硬件解码，Safari 与第三方应用可正常浏览网页并播放带音频的在线视频 |
| ✅ | 传感器 | 支持加速度计、陀螺仪、磁力计、计步器、横竖屏切换、环境光自动亮度、原彩显示与通话贴耳接近感应 |
| ✅ | 电池与温控 | 支持电量与充电管理、80% 充电上限、温控保护与整颗芯片熄屏休眠（测试机待机平均约 0.29 W） |

[下载最新版](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) · [更新日志与升级说明](CHANGELOG.md)

## 3. 体验与安装

从 [Releases](https://github.com/iola1999/hackios-redmi-k90-annibale/releases) 下载预构建包，按[体验说明](docs/user-guide.md)合成引导镜像并写入手机，全程不需要 Xcode 和 Docker。

### 让 AI Agent 引导体验

直接把下面这段话发给 AI 编程助手，引导完成下载、合成与安装：

```text
请先阅读 https://github.com/iola1999/hackios-redmi-k90-annibale 中的 docs/user-guide.md，先向我确认电脑系统、手机容量和 iOS 数据盘大小，只读检查设备并提醒备份后，引导我完成下载、合成与安装；每次分区或刷机写入前先等我确认。
```

### 准备与流程概览

- **手机**：已解锁 bootloader 并获取 root（Magisk / KernelSU）的 REDMI K90；`/data` 剩余空间需留出 iOS 系统盘（16 GiB）与自选大小的数据盘（末尾 32 MiB 为 `darwin_nvram`），写入阶段还需在 `/data/local/tmp` 暂存单个约 9.8 GB 的镜像文件。
- **电脑**：macOS 或 Linux，装有 Python 3.10+、`cryptography`、7-Zip 23+、`adb` 与 `fastboot`，并预留约 30 GB 空闲空间（Linux 另需 `liblzfse1`）。
- **步骤**：先按[分区备份与恢复](docs/backup/README.md)备份原厂 `boot` 与个人数据 → 下载 Release 并准备 iPhone 17 IPSW 与本机固件合成 `out/boot-ios.img` → [临时启动对应的 loader](docs/user-guide.md#7-临时启动检查屏幕)，确认菜单显示和返回 Android 正常 → 按[双系统部署手册](docs/plan/dual-boot-setup.md)缩容划分分区、写入系统盘、建立 APFS 数据卷并将 `boot-ios.img` 刷入闲置槽位。详细命令见[体验说明](docs/user-guide.md)。

## 4. 常见问题

- **会清空 Android 数据吗，能卸载恢复吗？** 使用在线缩容划分独立分区以保留 Android 数据，操作前仍需按[分区备份与恢复](docs/backup/README.md)做好备份；卸载时写回备份的 GPT 分区表与原厂 `boot` 即可恢复原有空间与系统，见[体验说明 · 卸载](docs/user-guide.md#13-卸载)。
- **为什么不直接提供完整刷机包下载？** 仓库和 Release 不包含任何 iOS 系统文件与手机厂商固件，系统盘由使用者在本地从 Apple IPSW 下载提取，固件与 Wi-Fi 出厂地址从本人手机读取后合成，见[体验说明 · 准备 iOS 系统镜像](docs/user-guide.md#4-准备-ios-系统镜像)。
- **支持哪些机型与容量？** 完整验证使用 256 GB 的 REDMI K90。全球版 POCO F8 Pro（2510DPC44G）已有 [512 GB 设备用 v3 启动 iOS 的反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/80#issuecomment-8131756529)。切分区前先按[体验说明](docs/user-guide.md#7-临时启动检查屏幕)检查启动菜单，按实际容量和可用空间选择 `--var-gib`。
- **如何升级到新版本？** 只有修订号变化时，通常可沿用已提取的固件与 IPSW 重新合成并刷入 `boot-ios.img` 保留数据；跨次版本或早期 `ANNFS001` 数据盘的迁移步骤见[更新日志与升级说明](CHANGELOG.md#1-升级说明)。
- **能用 App Store 吗，怎么安装应用？** 原生 FairPlay 与 App Store 不列入项目目标；系统预装 `TrollStore`，可通过「文件」App 或直接导入安装解密后的 `.ipa`／`.tipa` 应用，说明见[应用安装指南](docs/user-guide.md#11-日常使用与切换)。
- **遇到卡死怎么退出恢复？** 连电脑运行时，亮屏状态下五指长按屏幕 1.5 秒可落盘并退回 `xnuloader`；更多已知问题见 [GitHub Issues](https://github.com/iola1999/hackios-redmi-k90-annibale/issues) 与[体验说明 · 已知问题](docs/user-guide.md#14-已知问题)。

## 5. 工作原理

主机侧通过 Release 中的 `tools/release/assemble.py` 在本地下载并解密 Apple 官方 iPhone 17 IPSW 镜像，读取用户手机上已有的 GPU、Wi-Fi、蓝牙、Iris 视频与相机固件及 Wi-Fi 出厂地址，与预构建内核、loader 和根盘合成为该设备专用的 `boot-ios.img`。

手机端保留原厂高通 LK 引导程序及另一槽位的 Android 系统；从 iOS 槽位开机时，LK 从 96 MiB `boot` 分区启动 Mu-Silicium UEFI 与 `xnuloader`，经开机菜单进入本项目维护的 XNU 12377 内核与原版 iOS 26.6.2 用户态。UFS LUN 0 末尾划分的 `darwin`（16 GiB）挂载为只读系统卷，`darwin_var` 挂载为 `/private/var` 可写 APFS 数据卷，`darwin_nvram`（32 MiB）保存 NVRAM 与内核 panic 日志；完整架构见[架构总览](docs/plan/architecture.md)。

## 6. 开发与仓库

从源码构建内核、用户态和引导镜像需要 Mac（Xcode）和 Docker，步骤见[开发指南](docs/development.md)，生成 Release 的流程也在其中。排查与测试前先读[排查与协作手册](docs/plan/debugging-and-collaboration.md)和[真机调试手册](docs/plan/device-test-playbook.md)。

- [文档入口](docs/README.md)：集中索引[进度表](docs/plan/2026-10-23-tracking.md)、[待办与候选](docs/backlog/README.md)、[路线图](docs/plan/2026-10-26-roadmap.md)、[架构总览](docs/plan/architecture.md)、调研与实测（`docs/analysis/`）及运行记录（`docs/progress/`）。
- `tools/`：主机脚本与远控工具，无人值守测试见 [k90auto 说明](tools/k90auto/README.md)，生成 Release 与本地合成见 `tools/release/`；在 Mac 上点按操作设备用 [K90Remote 远控小窗](tools/k90remote/README.md)（fastboot 扫描输出出画面、`anntouch` 注入输入，横竖屏自动跟随）。

| 仓库 | 内容 | 分支 |
|---|---|---|
| [hackios-redmi-k90-annibale](https://github.com/iola1999/hackios-redmi-k90-annibale) | 本仓库：文档、脚本，以及三个子模块的版本 | `main` |
| [hackios-xnu-kernel-redmi-k90-annibale](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale) | XNU、loader、Metal 驱动（本地子模块目录 `hackios-xnu-kernel/`） | `k90-port` |
| [hackios-xnu-userland-redmi-k90-annibale](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale) | 用户态适配、镜像与图形工具（本地子模块目录 `hackios-xnu-userland/`） | `k90-port` |
| [TrollStore-redmi-k90-annibale](https://github.com/iola1999/TrollStore-redmi-k90-annibale) | TrollStore 应用安装器与 `trollstorehelper`（本地子模块目录 `TrollStore/`） | `k90-port` |
| [hackios-mu-silicium-redmi-k90-annibale](https://github.com/iola1999/hackios-mu-silicium-redmi-k90-annibale) | loader 镜像里的 annibale UEFI（Mu-Silicium 副本，单独克隆） | `k90-port` |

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
