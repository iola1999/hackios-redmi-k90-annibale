# hackios-redmi-k90-annibale — REDMI K90 上的 iOS 26

把 [HackiOS](https://github.com/oosexgang/hackios-xnu-kernel)（XNU + 未修改的 iOS 用户态）移植到 **REDMI K90（SM8750，代号 `annibale`）**。真机运行未修改的 iOS 26.6.2（23G90，取自 iPhone 17）和本项目维护的 XNU 12377 内核，Android 保留在另一个槽位，随时可以切回。项目仍在实验阶段，目前只在一台 K90 上验证过，其他机型需要独立移植。

## 1. 当前进展

| 方面 | 状态 |
|---|---|
| 桌面与系统应用 | 简体中文锁屏、主屏、控制中心、通知中心及设置、Safari、照片、天气、地图、备忘录、日历等基础应用可用；桌面天气小组件仍在排查 |
| 双系统与数据 | 开机菜单自由切换 iOS 或 Android，无需连接电脑；独立分区保存系统设置与已安装应用，重启后保留 |
| 图形与显示 | 120 Hz 硬件渲染，桌面翻页与资源库滚动达 110～112 fps，支持大型 3D 游戏（王者荣耀可达 120 fps）；通知栏与控制中心下拉约 69～73 fps，Safari 多标签概览及部分 3D 场景偶现显示异常 |
| 亮度与手电筒 | 亮度滑块、跨重启亮度记忆与手电筒档位调节可用 |
| 触摸与按键 | 触控、电源键、音量键及自动锁屏计时可用 |
| 声音与触感 | 双扬声器外放、音量调节、内置麦克风录音及系统触觉反馈（多任务、长按、开关、键盘轻重层次对齐 iPhone）可用；充电振动偏弱，蓝牙音频仍在完善 |
| 网络与无线 | Wi-Fi 可正常联网并自动重连；插入实体 SIM 卡后支持 5G SA/LTE 驻网、IPv4/IPv6 双栈移动数据、VoNR 双向通话与短信收发，状态栏与设置正常显示运营商和信号格；蓝牙配对与音频、卫星定位仍在开发中 |
| 隔空投送 | 当前源码构建默认启用。已验证与 Mac 配对和双向传送 PNG，首次接收偶尔超时，大文件直连较慢，详见[真机记录](docs/analysis/2026-12-01-rca-p17-airdrop-awdl.md#14-回传时的发送队列) |
| 相机 | 前后摄实时预览、前后切换、常规拍照、闪光灯、后摄自动对焦、曝光调节与连拍保存可用；前摄人像模式暂不可用，复杂光线成像仍在调优 |
| 视频与网页 | 支持 H.264 与 HEVC 10-bit 硬件解码，Safari 可正常浏览网页并播放带音频的在线视频 |
| 安装应用 | 预装 TrollStore，可直接安装解密后的 `.ipa`／`.tipa` 应用 |
| 传感器 | 接近传感器底层已初步接入；自动旋转、步数、自动亮度与通话贴耳灭屏仍在开发中 |
| 电池与温控 | 支持电量与充电状态即时显示（连电脑 USB-A 口也能正常充电）、处理器与图形动态调频及过热降频；锁屏静置时机身可保持室温、无明显温热；连续高负载下仍会触发温控限频 |

最新版本为 [v0.3.0](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.0)（2026-12-13），在 [v0.2.8](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.8) 基础上打通 5G SA/LTE 双栈移动数据（IPA 5.5 + 原生蜂窝接口与 Skywalk 委托）、VoNR 双向通话、原生短信收发及高通 QTEE Smart Transmit 许可校验，将独立启动容器上限扩大至 128 MiB，并修复控制中心 Wi-Fi 切换竞态与多项基带稳定性问题。

从 `v0.2.3`～`v0.2.8` 升级只需重新合成并刷入 `boot-ios.img`，从 `v0.2.0`～`v0.2.2` 升级需补采 `wifi-mac` 并重新合成刷入，更早版本需先按 `v0.2.0` 发布说明迁移数据盘，完整更新日志见 [Releases](https://github.com/iola1999/hackios-redmi-k90-annibale/releases)。

详细开发追踪与实测记录见[进度表](docs/plan/2026-10-23-tracking.md)、[待办目录](docs/backlog/README.md)、[架构总览](docs/plan/architecture.md)与[路线图](docs/plan/2026-10-26-roadmap.md)。原生 FairPlay 与 App Store 不列入项目目标，离线解密后经 `TrollStore` 安装的可行性评估见[FairPlay 与 App Store 可行性调研](docs/analysis/2026-11-27-fairplay-appstore-feasibility.md)。

## 2. 体验

从 [Releases](https://github.com/iola1999/hackios-redmi-k90-annibale/releases) 下载预构建包，按[体验说明](docs/user-guide.md)在自己的电脑上合成引导镜像，再写入手机。整个过程不需要 Xcode 和 Docker。

- 手机：已解锁 bootloader 并获取 root 的 REDMI K90。
- 电脑：macOS 或 Linux，装有 Python 3、7-Zip、`adb` 与 `fastboot`。
- 首次安装要从 Android 的 `userdata` 划出 iOS 系统盘（16 GiB）和数据盘（大小自选），写分区前请先备份个人数据。

体验说明第 1 节有一段提示词，可以直接交给 AI Agent。它会按说明逐步检查和准备，写分区或刷机前先等你确认。

## 3. 开发

从源码构建内核、用户态和引导镜像需要 Mac（Xcode）和 Docker，步骤见[开发指南](docs/development.md)，生成 Release 的流程也在其中。排查前先读[排查与协作手册](docs/plan/debugging-and-collaboration.md)和[真机调试手册](docs/plan/device-test-playbook.md)。

- [文档入口](docs/README.md)：[待办与候选](docs/backlog/README.md)、操作手册与执行计划（`docs/plan/`）、调研与实测（`docs/analysis/`）、运行记录（`docs/progress/`）。
- `tools/`：主机脚本，无人值守测试见 [k90auto 说明](tools/k90auto/README.md)，生成 Release 与本地合成见 `tools/release/`。在 Mac 上点按操作设备（游戏、翻页这类交互）用 [K90Remote 远控小窗](tools/k90remote/README.md)：fastboot 扫描输出出画面、anntouch 注入输入，横竖屏自动跟随。

## 4. 仓库

| 仓库 | 内容 | 分支 |
|---|---|---|
| [hackios-redmi-k90-annibale](https://github.com/iola1999/hackios-redmi-k90-annibale) | 本仓库：文档、脚本，以及两个子模块的版本 | `main` |
| [hackios-xnu-kernel](https://github.com/iola1999/hackios-xnu-kernel) | XNU、loader、Metal 驱动 | `k90-port` |
| [hackios-xnu-userland](https://github.com/iola1999/hackios-xnu-userland) | 用户态适配、镜像与图形工具 | `k90-port` |
| [TrollStore](https://github.com/iola1999/TrollStore) | TrollStore 应用安装器与 `trollstorehelper`（iOS 26 / K90 移植分支） | `k90-port` |
| [hackios-mu-silicium](https://github.com/iola1999/hackios-mu-silicium) | loader 镜像里的 annibale UEFI（Mu-Silicium 副本，单独克隆） | `k90-port` |

本项目基于 [OOSEX GANG](https://github.com/oosexgang) 的 HackiOS 内核与用户态仓库，感谢原作者开放 XNU 移植、loader、用户态适配和图形工具。UEFI 基于 [Project Silicium](https://github.com/Project-Silicium) 的 Mu-Silicium。原有许可证和版权声明保留在各仓库中。仓库和 Release 都不含 iOS 文件与手机厂商固件，这些由使用者从自己的 IPSW 和手机中取得。

顶层仓库的原创脚本和文档采用 MIT 许可证。分发副本或实质性部分时，须保留版权声明和许可声明。三个子模块和第三方材料的许可见各自的版权文件。[顶层许可证](LICENSE)

## 5. Star History

[![Star History Chart](https://api.star-history.com/chart?repos=iola1999/hackios-redmi-k90-annibale&type=date&legend=top-left)](https://www.star-history.com/?repos=iola1999%2Fhackios-redmi-k90-annibale&type=date&legend=top-left)
