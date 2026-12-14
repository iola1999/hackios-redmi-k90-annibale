<div align="center">

# REDMI K90 运行原生 iOS 26

**`hackios-redmi-k90-annibale` · XNU 12377 + 原版 iOS 26.6.2 (23G90)**

将 [HackiOS](https://github.com/oosexgang/hackios-xnu-kernel)（XNU + 未修改的 iOS 用户态）移植到 **REDMI K90（骁龙 8 至尊版 / SM8750，代号 `annibale`）**，保留原厂 Android 双系统切换。

[![release](https://img.shields.io/badge/release-v0.3.2-blue)](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) ![iOS](https://img.shields.io/badge/iOS-26.6.2%20(23G90)-lightgrey) [![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

[亮点](#1-亮点) · [支持状态](#2-支持状态) · [体验与安装](#3-体验与安装) · [常见问题](#4-常见问题) · [工作原理](#5-工作原理) · [开发与仓库](#6-开发与仓库) · [免责声明](#7-免责声明)

</div>

> **实验阶段**：项目目前仅在一台 256 GB 的 REDMI K90 上完成完整验证，其他存储容量或屏幕批次的机型需自行核对兼容性。首次安装会在线缩容 Android 的 `userdata` 分区，操作前请先备份个人数据，并阅读文末的[免责声明](#7-免责声明)。

## 1. 亮点

- **真机原生运行**：由本项目维护的 XNU 12377 内核直接驱动 SM8750 硬件，搭载来自 iPhone 17 的原版未裁剪 iOS 26.6.2（23G90）系统镜像。
- **120 Hz 硬件渲染**：Adreno 830 硬件图形加速，桌面翻页与资源库滚动达 110～112 fps，大型 3D 游戏（王者荣耀）可达 120 fps；支持 H.264 与 HEVC 10-bit 硬件解码。
- **蜂窝与无线互联**：插入实体 SIM 卡支持 5G SA/LTE 双栈移动数据、VoNR 双向通话与短信收发；支持 Wi-Fi 自动重连、隔空投送（AirDrop）以及通过 Iris 硬件编码向 Mac 屏幕镜像（约 56.9 fps）。
- **多媒体与完整触感**：支持前后摄实时预览、拍照与后摄自动对焦，双扬声器外放与内置麦克风录音，以及对齐 iPhone 轻重层次的系统触觉反馈。
- **双系统与独立持久化**：Android 保留在另一槽位，通过开机菜单随时切换；`darwin_var` 可写 APFS 数据卷与 `darwin_nvram` 分区跨重启保存应用、设置、屏幕亮度与 NVRAM。
- **本地合成体验**：预装 `TrollStore`，可直接安装解密后的 `.ipa`／`.tipa` 应用；体验安装只需 Release 预构建包、Apple IPSW 与本机固件，无需 Xcode 或 Docker。

## 2. 支持状态

✅ 支持　🟡 部分支持　❌ 暂不支持 / 不列入目标

| 状态 | 功能 | 说明 |
| :---: | --- | --- |
| ✅ | 系统与基础应用 | 简体中文锁屏、主屏、控制中心、通知中心及设置、Safari、照片、天气、地图、备忘录、日历等基础应用可用 |
| 🟡 | 桌面小组件 | 桌面天气小组件仍在排查 |
| ✅ | 双系统与数据保留 | 开机菜单无需电脑自由切换 iOS 或 Android；独立 APFS 数据卷与 `darwin_nvram` 跨重启保存系统设置、已安装应用与 NVRAM |
| 🟡 | 图形与显示 | 120 Hz 硬件渲染，桌面翻页与资源库滚动 110～112 fps，王者荣耀可达 120 fps；通知栏与控制中心下拉约 69～73 fps，Safari 多标签概览及部分 3D 场景偶现显示异常 |
| ✅ | 亮度与手电筒 | 亮度滑块、跨重启亮度记忆与手电筒档位调节可用 |
| ✅ | 触摸与按键 | 多点触控、电源键、音量键与自动锁屏计时可用 |
| 🟡 | 声音与触感 | 双扬声器外放、音量调节、内置麦克风录音及系统触觉反馈（多任务、长按、开关、键盘轻重层次对齐 iPhone）可用；充电振动偏弱，蓝牙音频仍在完善 |
| ✅ | Wi-Fi | 正常联网，重启后自动重连已保存网络 |
| 🟡 | 蜂窝网络 | 插入实体 SIM 卡后支持 5G SA/LTE 驻网、IPv4/IPv6 双栈移动数据、VoNR 双向通话与短信收发，状态栏与设置正常显示运营商和信号格；`v0.3.1` 验收中曾出现首次开机启动失败、重启恢复的现象 |
| 🟡 | 隔空投送 | 默认开启，已验证与 Mac 配对并双向传送 PNG；首次接收偶尔超时，大文件直连较慢，详见[真机记录](docs/analysis/2026-12-01-rca-p17-airdrop-awdl.md#14-回传时的发送队列) |
| 🟡 | 屏幕镜像 | 通过 Iris 硬件编码 H.264 投屏到同一局域网内的 Mac，[连续翻页测试](docs/progress/2026-12-14-release-v0.3.2.md#3-真机验收)显示约 56.9 fps；开始与停止镜像时仍有丢帧 |
| 🟡 | 无线 CarPlay | 已恢复无线 CarPlay 所需配件服务，可在设置中搜索车辆；尚未连接车机实测 |
| 🟡 | 相机 | 前后摄实时预览、前后切换、常规拍照、闪光灯、后摄自动对焦、曝光调节与连拍保存可用；前摄人像模式暂不可用，复杂光线成像仍在调优 |
| ✅ | 视频与网页 | 支持 H.264 与 HEVC 10-bit 硬件解码，Safari 可正常浏览网页并播放带音频的在线视频 |
| ✅ | 应用安装 | 预装 TrollStore，可直接安装解密后的 `.ipa`／`.tipa` 应用 |
| 🟡 | 传感器 | 接近传感器底层已初步接入；自动旋转、步数、自动亮度与通话贴耳灭屏仍在开发中 |
| 🟡 | 电池与温控 | 支持电量与充电状态即时显示（连电脑 USB-A 口也能充电）、处理器与图形动态调频及过热降频，锁屏静置无明显温热；连续高负载下仍会触发温控限频 |
| 🟡 | 蓝牙与定位 | 蓝牙可扫描附近设备；配对与音频、卫星定位仍在开发中 |
| ❌ | FairPlay 与 App Store | 原生 FairPlay 与 App Store 不列入项目目标，离线解密经 TrollStore 安装的可行性见[专题调研](docs/analysis/2026-11-27-fairplay-appstore-feasibility.md) |

[下载最新版](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) · [更新日志与升级说明](CHANGELOG.md)

**后续计划**：完善蓝牙配对与音频、自动旋转与自动亮度等传感器能力、桌面天气小组件及复杂光线相机成像。

## 3. 体验与安装

从 [Releases](https://github.com/iola1999/hackios-redmi-k90-annibale/releases) 下载预构建包，按[体验说明](docs/user-guide.md)在本地电脑合成引导镜像并写入手机，全程不需要 Xcode 和 Docker。

### 让 AI Agent 引导体验

如果习惯使用 AI 编程助手，可直接把下面这段提示词交给它，它会按手册逐步核对环境与分区，并在每次写盘或刷机前等待你确认：

```text
请协助我体验 https://github.com/iola1999/hackios-redmi-k90-annibale 。按仓库里的 docs/user-guide.md 操作，遇到细节再读其中链接的手册。先问清我的电脑系统、手机存储容量和想给 iOS 数据盘分多少空间；只读核对机型、bootloader 解锁状态、root、当前 Android 槽位和 UFS LUN 0 分区表，并建议我先备份。从 Releases 下载最新版并校验，准备 IPSW、读取手机固件、合成引导镜像，划分区之前先临时启动确认屏幕能显示开机菜单。每次写分区、写系统盘、刷引导镜像或切换槽位前，列出设备、目标分区、LBA 范围、文件哈希和恢复方法，等我确认。
```

### 准备与流程概览

- **手机**：已解锁 bootloader 并获取 root（Magisk / KernelSU）的 REDMI K90；`/data` 剩余空间需留出 iOS 系统盘（16 GiB）与自选大小的数据盘（末尾 32 MiB 为 `darwin_nvram`），写入阶段还需在 `/data/local/tmp` 暂存单个约 9.8 GB 的镜像文件。
- **电脑**：macOS 或 Linux（WSL 未验证），装有 Python 3.10+、`cryptography`、7-Zip 23+、`adb` 与 `fastboot`，并预留约 30 GB 空闲空间（Linux 另需 `liblzfse1`）。
- **步骤**：先按[分区备份与恢复](docs/backup/README.md)备份原厂 `boot` 与个人数据 → 下载 Release 并准备 iPhone 17 IPSW 与本机固件合成 `out/boot-ios.img` → 用 `fastboot boot payload/loader-shell.img` 临时启动确认开机菜单显示正常 → 按[双系统部署手册](docs/plan/dual-boot-setup.md)缩容划分分区、写入系统盘、建立 APFS 数据卷并将 `boot-ios.img` 刷入闲置槽位。详细命令见[体验说明](docs/user-guide.md)。

## 4. 常见问题

- **会清空 Android 数据吗，能卸载恢复吗？** 使用在线缩容划分独立分区以保留 Android 数据，操作前仍需按[分区备份与恢复](docs/backup/README.md)做好备份；卸载时写回备份的 GPT 分区表与原厂 `boot` 即可恢复原有空间与系统，见[体验说明 · 卸载](docs/user-guide.md#13-卸载)。
- **为什么不直接提供完整刷机包下载？** 仓库和 Release 不包含任何 iOS 系统文件与手机厂商固件，系统盘由使用者在本地从 Apple IPSW 下载提取，固件与 Wi-Fi 出厂地址从本人手机读取后合成，见[体验说明 · 准备 iOS 系统镜像](docs/user-guide.md#4-准备-ios-系统镜像)。
- **支持哪些机型与容量？** 目前只在一台 256 GB 的 REDMI K90 上验证过；512 GB／1 TB 等容量在缩容时传入对应 `--var-gib`，且切分区前必须先用 `loader-shell.img` 临时启动检查屏幕显示。其他机型需要独立移植。
- **如何升级到新版本？** 只有修订号变化时，通常可沿用已提取的固件与 IPSW 重新合成并刷入 `boot-ios.img` 保留数据；跨次版本或早期 `ANNFS001` 数据盘的迁移步骤见[更新日志与升级说明](CHANGELOG.md#1-升级说明)。
- **能用 App Store 吗，怎么安装应用？** 原生 FairPlay 与 App Store 不列入项目目标；系统预装 `TrollStore`，可通过「文件」App 或直接导入安装解密后的 `.ipa`／`.tipa` 应用，说明见[应用安装指南](docs/user-guide.md#11-日常使用与切换)。
- **遇到卡死或还原设置异常怎么办？** 请暂勿使用系统设置中的「还原所有设置」（`v0.2.8` 已知操作后会停在进度条）；连电脑运行时五指长按屏幕 1.5 秒可落盘并退回 `xnuloader`，更多已知问题见[体验说明 · 已知问题](docs/user-guide.md#14-已知问题)。

## 5. 工作原理

主机侧通过 Release 中的 `tools/release/assemble.py` 在本地下载并解密 Apple 官方 iPhone 17 IPSW 镜像，读取用户手机上已有的 GPU、Wi-Fi、蓝牙、Iris 视频与相机固件及 Wi-Fi 出厂地址，与预构建内核、loader 和根盘合成为该设备专用的 `boot-ios.img`。

手机端保留原厂高通 LK 引导程序及另一槽位的 Android 系统；从 iOS 槽位开机时，LK 从 96 MiB `boot` 分区启动 Mu-Silicium UEFI 与 `xnuloader`，经开机菜单进入本项目维护的 XNU 12377 内核与原版 iOS 26.6.2 用户态。UFS LUN 0 末尾划分的 `darwin`（16 GiB）挂载为只读系统卷，`darwin_var` 挂载为 `/private/var` 可写 APFS 数据卷，`darwin_nvram`（32 MiB）保存 NVRAM 与内核 panic 日志；完整架构见[架构总览](docs/plan/architecture.md)。

## 6. 开发与仓库

从源码构建内核、用户态和引导镜像需要 Mac（Xcode）和 Docker，步骤见[开发指南](docs/development.md)，生成 Release 的流程也在其中。排查与测试前先读[排查与协作手册](docs/plan/debugging-and-collaboration.md)和[真机调试手册](docs/plan/device-test-playbook.md)。

- [文档入口](docs/README.md)：集中索引[进度表](docs/plan/2026-10-23-tracking.md)、[待办与候选](docs/backlog/README.md)、[路线图](docs/plan/2026-10-26-roadmap.md)、[架构总览](docs/plan/architecture.md)、调研与实测（`docs/analysis/`）及运行记录（`docs/progress/`）。
- `tools/`：主机脚本与远控工具，无人值守测试见 [k90auto 说明](tools/k90auto/README.md)，生成 Release 与本地合成见 `tools/release/`；在 Mac 上点按操作设备用 [K90Remote 远控小窗](tools/k90remote/README.md)（fastboot 扫描输出出画面、`anntouch` 注入输入，横竖屏自动跟随）。

| 仓库 | 内容 | 分支 |
|---|---|---|
| [hackios-redmi-k90-annibale](https://github.com/iola1999/hackios-redmi-k90-annibale) | 本仓库：文档、脚本，以及两个子模块的版本 | `main` |
| [hackios-xnu-kernel](https://github.com/iola1999/hackios-xnu-kernel) | XNU、loader、Metal 驱动 | `k90-port` |
| [hackios-xnu-userland](https://github.com/iola1999/hackios-xnu-userland) | 用户态适配、镜像与图形工具 | `k90-port` |
| [TrollStore](https://github.com/iola1999/TrollStore) | TrollStore 应用安装器与 `trollstorehelper`（iOS 26 / K90 移植分支） | `k90-port` |
| [hackios-mu-silicium](https://github.com/iola1999/hackios-mu-silicium) | loader 镜像里的 annibale UEFI（Mu-Silicium 副本，单独克隆） | `k90-port` |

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
