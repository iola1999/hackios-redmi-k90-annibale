# REDMI K90 更新日志

[下载最新版](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) · [首次安装](docs/user-guide.md) · [全部发布包](https://github.com/iola1999/hackios-redmi-k90-annibale/releases)

## 1. 升级说明

升级到 `v0.3.x` 前，先备份个人数据。按手机上已安装的版本选择步骤：

| 当前版本 | 升级步骤 |
|---|---|
| `v0.2.3`～`v0.2.8`、`v0.3.0`～`v0.3.15`、`v0.3.8-bb.1`、`v0.3.8-boot.1`、`v0.3.4-rpmb.1`、`v0.3.5-g48.1` | 复用同一台手机的固件和 Wi-Fi 出厂地址，重新[合成](docs/user-guide.md#6-合成引导镜像)并[刷入引导镜像](docs/user-guide.md#10-刷入引导镜像)。保留原分区、系统盘、数据盘、Rootless 环境、已安装兼容包与已导入的 FairPlay 授权。 |
| `v0.2.0`～`v0.2.2` | 先在 Android 下按[第 5 步](docs/user-guide.md#5-读取手机固件)补采 `wifi-mac`，再合成并刷入引导镜像。 |
| `v0.1.2`～`v0.1.4` | 先按[部署手册](docs/plan/dual-boot-setup.md#4-建立数据卷)将 `ANNFS001` 数据盘转为 APFS 并划出 `darwin_nvram`，再补采 Wi-Fi 地址、合成并刷入引导镜像。 |
| `v0.1.0`、`v0.1.1` | 旧数据盘无法转换。备份后按[部署手册](docs/plan/dual-boot-setup.md#4-建立数据卷)重建数据卷，再按[体验说明](docs/user-guide.md)准备固件和引导镜像。重建会清空原 iOS 数据。 |

从 `v0.3.6` 或更早版本升级时，如果原 `ipsw/` 目录缺少 `kernelcache.macho`，先用本版的 `python3 tools/release/assemble.py ipsw ipsw` 补齐。

若升级期间更新过 Android，刷入前先按[槽位轮换说明](docs/plan/dual-boot-setup.md#6-android-系统内更新ota与槽位轮换)确认当前闲置槽位。

`v0.3.6` 起 `darwin_var` 启用 APFS 写时复制克隆（共享块引用计数），首次以 `v0.3.6` 挂载后请勿再降级刷回 `v0.3.5` 或更早内核直接挂载同一数据卷，详见[兼容性不变量](docs/analysis/2026-11-16-apfs-write-path.md#53-s35-与旧内核的兼容性不变量及防混挂约束2026-12-27)。

`v0.3.15`、`v0.3.16` 以及后续 `v0.3.x` 修订版默认都只需重新合成并刷入引导镜像。分区、系统盘和数据盘的结构只有在该版发布说明明确要求时才需要调整；Apple Auth 兼容包的更新在「K90 控制」中完成，不需要为了更新兼容包重新刷机。使用 Apple 账户或 App Store 前请确认当前是 Rootless 布局；RootHide 布局需先备份并清除，再安装 Rootless 环境、ElleKit 与兼容包。

## 2. v0.3.x

### [v0.3.16](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.16)（2027-01-02，预发布，未经过真机实测）

> **预发布版说明：本版未经过 K90 真机实测。** 本次发布仅完成静态分析、iOS 26.6.2 共享缓存反汇编核对、宿主回归测试与离线构建合成校验；GitHub 最新正式版仍保持 [v0.3.15](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.15)。刷入测试前请先备份个人数据并保留上一版可正常启动的 `boot-ios.img`；本版未改动分区表、系统卷与 `darwin_var` 数据卷落盘结构，若遇到启动或运行异常，可通过开机 5 秒菜单或 Fastboot 直接刷回 `v0.3.15` 的 `boot-ios.img` 恢复。

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.15...v0.3.16) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.15...v0.3.16) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.15...v0.3.16)

沿用 iOS 26.6.2（23G90）。从此前的 v0.3.x 升级只需重新合成并刷入引导镜像，保留现有分区、系统卷、数据卷、无根环境与已导入的 FairPlay 授权；首次安装或指南针与运动传感器未初始化的设备，可在 Android 下运行 `assemble.py sensors` 提取本机传感器配置与校准数据并在合成时传入 `--sensors fw/sensors.tar`。

- 修复 1,447 和 1,448 字节 TCP 报文发送时多算 2 字节尾长、超出以太网 1,514 字节帧上限被路由器丢弃的问题 [#116](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/116)。修正 WCN7850 原生 Wi-Fi 模式的多缓冲聚合帧接收与头部扩展，动态省电超时设为 200 ms [#112](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/112)、[#119](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/119)。个人热点请求直接返回不支持状态码，停止无效重试 [#107](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/107)。
- 图形管线预热后台清理增加文件锁与打开后元数据复核，消除清理旧记录时误删前台新管线文件的竞态 [#111](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/111)。移植 Adreno 830 缓存刷写时间戳释放、帧缓冲自读屏障与双波顶点重收敛等 `fd6`/`ir3`/AIR 修复，异步管线编译改用 4 线程固定池 [#54](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/54)、[#104](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/104)。
- 硬件缩放器修正水平与垂直翻转位序以解决微信前摄倒置 [#101](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/101)，补齐三平面 YUV 纹理与 Iris 异步 B 帧显示序输出 [#100](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/100)，相机移除多摄并发标记并开启人脸检测元数据 [#88](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/88)。
- 听筒补齐助听兼容控制项、会话激活通知与数字增益调整，音频插件增加双输出流 500 ms 保持仲裁与回声消除参考环回，语音备忘录改用单声道采集配置 [#95](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/95)、[#117](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/117)。补齐 Mach 服务沙盒扩展与通话服务按需拉起事件 [#91](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/91)。
- 新增 `assemble.py sensors` 提取传感器配置与出厂校准归档，配合 100 字节九轴融合报告供指南针与定位服务读取 [#114](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/114)。
- APFS 补齐文档标识查询、转移与同步根查询三项接口；对齐 iPhone 17 内存水位表、开发态内存统计与后台进程回收检查，黑屏时暂停指纹后台轮询 [#119](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/119)。
- 修正 Rootless 下 Irisin 应用镜像同步、软件包工具升级自愈与后台服务按需加载，应用兼容层改为 `arm64` 与 `arm64e` 双架构 [#74](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/74)、[#110](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/110)、[#118](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/118)。
- 外置 Apple Auth 兼容包更新至 `0.7.0-k90.4` [#115](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/115)，可在「K90 控制」中直接在线更新，详情见[上游与同类生态核查](docs/analysis/2027-01-02-upstream-peer-review.md)与[Apple 账户指南](docs/apple-account-guide.md)。

### [v0.3.15](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.15)（2026-12-31）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.13...v0.3.15) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/ca6fb9717701a85d71a371d522791c26f80a9a58...v0.3.15) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.13...v0.3.15)

沿用 iOS 26.6.2（23G90）。从此前的 v0.3.x 升级，只需重新合成并刷入引导镜像，保留现有分区、系统卷和数据卷。

- 沿用 v0.3.13 的双路显示缩放。从已撤回的 v0.3.14 升级后，主屏恢复双路显示，避开整幅缩放下横滑时出现的横向色带。部分画面仍可能出现中央细缝。
- 减少图形管线预热的重复写入、文件替换引起的额外同步和绘制统计开销，优化双层 BGRA 合成。修正部分着色器提前返回时的渲染错误，以及触摸期间偶发的 CPU 降频。测量条件见[性能与功耗复测](docs/progress/2026-12-30-issue-audit.md#5-性能与功耗复测)。
- 改进 Wi-Fi 异常恢复、基带重启和蜂窝数据服务绑定，修正充电读数偶发超时和恢复供电后更新过慢的问题。「K90 控制」的后台服务更早开始接受请求，空闲时等待事件。
- 修正对焦锁定和重复纹理下的相位对焦判断。已停用的音频流不再切换输出，减少重复音量写入。
- 默认改用美版 iPhone 17 的机型和销售地区标识。保留数据升级后，部分应用的联网提示与原有权限仍待[原机复测](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/108)。

### v0.3.14（已转为草稿，2026-12-30）

单管线整幅缩放消除了实体屏中央竖缝，但主屏翻页时出现横向色带，色带上下的图标移动不同步。撤回后，公开下载恢复到 [v0.3.13](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.13)。已安装 `v0.3.14` 的设备可直接升级到 `v0.3.15`。详见[撤回记录](docs/progress/2026-12-30-release-v0.3.14.md)。

### [v0.3.13](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.13)（2026-12-30）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.12...v0.3.13) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.12...v0.3.13) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.12...v0.3.13)

沿用 iOS 26.6.2（23G90）。本版为修订号更新，升级只需重新合成并刷入 `boot-ios.img`，保留原分区、系统盘、数据卷、Rootless 环境、已安装兼容包和已导入的 FairPlay 授权。

- 修复 Apple Auth 兼容包 `0.7.0-k90.2` 在 K90 上的后台续签循环：`fmflocatord` 不在上游 iAuth 的 Find My 屏蔽列表内，而 K90 保留了该后台进程；`accountsd` 因此约每 60–75 秒做一次完整 Apple 账户登录，约半小时后触发 Apple 的密码验证提示。
- `AuthCompat 0.7.0-k90.3` 将 `fmflocatord` 纳入续签屏蔽，成功续签缓存从 60 秒延长到 6 小时，并在缓存窗口内统一返回续签成功，避免后台客户端收到 `Rejected` 后重试；同时为 iOS 26 的 `ACDKeychainManager` 更新选择器增加实例方法回退。
- 「K90 控制」改为每次刷新时从 iAuth 最新 GitHub Release 的 `appleauth.json` 获取版本、下载地址、大小和 SHA-256，不再把版本写死在控制应用里；当前最新为 `0.7.0-k90.3`。刷入本版并更新内置控制应用后，在「Apple 账户与 App Store」中更新兼容包即可；后续 iAuth 发版无需再次更新控制应用。无需重新导入 FairPlay 授权；使用现象与升级步骤见[使用指南](docs/apple-account-guide.md)。

### [v0.3.12](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.12)（2026-12-30）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.11...v0.3.12) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.11...v0.3.12) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.11...v0.3.12)

沿用 iOS 26.6.2（23G90）。本版为修订号更新，升级只需重新合成并刷入 `boot-ios.img`，保留原分区、系统盘、数据卷、Rootless 环境、已安装兼容包和已导入的 FairPlay 授权。Apple 账户、App Store 与兼容包更新步骤见[使用指南](docs/apple-account-guide.md)。

#### Apple 账户、iCloud 与 App Store（Rootless）

- 「K90 控制」新增「Apple 账户与 App Store」页面：下载、校验、安装、更新和卸载 Apple Auth 兼容包，管理 Anisette、NAC、FairPlay 三个后台服务，导入和清除 FairPlay 授权。兼容包只支持 Rootless（`/var/jb`），不能使用 RootHide；需要安装 ElleKit 并开启插件注入。
- K90 iAuth 移植版独立维护为 GPL-3.0-or-later 仓库，本版锁定兼容包 `0.7.0-k90.2`：支持在设置中登录 Apple 账户与 iCloud，登录 App Store 后获取和安装未付费或已购买的通用应用；加密应用使用已导入的本人账号 FairPlay 授权在下载阶段完成明文转换。
- 修复 `tools/k90auto/package.py` 打包时重建 `etc/inject.conf` 漏掉固定守护进程注入 clause 的问题，akd、accountsd、appleaccountd、cdpd、cloudd、apsd、identityservicesd、installd、appstored、storekitd、amsaccountsd、itunesstored、amsengagementd、jetpackassetd 等早期认证与商店守护进程在首次 exec 时加载 AuthCompat。
- `AuthCompat 0.7.0-k90.2` 在开机 240 秒窗口内对已启用的 `anisetted`/`nacd` 连接失败每 250 ms 重试，最长等待 150 秒，避免早期认证请求在本地服务启动前失败导致 `accountsd` 拒绝续签、自然重启后要求重新登录。本版同时把 jb 守护进程启动提前到设置项应用之前。
- 首次安装 Irisin 时默认选择 Rootless；OwnGoal 基础包安装显示步骤与已用时进度。Apple 账户与 App Store 为可选扩展，不随固件预装；完整安装步骤、FairPlay 授权导出、常见操作现象与限制见[Apple 账户、iCloud 与 App Store 使用指南](docs/apple-account-guide.md)。

#### 设备信息、自定义序列号与容量显示

- 「K90 控制」的「设备信息与关于」新增「自定义序列号」入口，可设置整机、主板、电池、前后摄像头、显示屏、红外、点阵、快门序列号以及 Wi-Fi、蓝牙、蜂窝地址和正背面颜色代码，支持逐项保存、逐项重置和全部重置，重启后生效。修改的是系统报告和页面显示的设备信息，不改变硬件真实标识。
- loader 补齐 iPhone 17 的公开机型字段（`MG744`、`CH/A`、`A3521`），并支持从 NVRAM 覆盖整机/主板序列号、Wi-Fi MAC 和蓝牙 MAC；缺省或值非法时回退到按硬件派生的值。
- 注入库 `libannibale-hwinfo` 支持上述组件序列号、蜂窝地址键 `EthernetMacAddress` 与颜色代码的覆盖显示；修复覆盖项数量上限截断末尾颜色字段的问题。设备信息的存储容量按实际文件系统分区动态判断，不再固定显示 128 GB。

### [v0.3.11](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.11)（2026-12-29）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.10...v0.3.11) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.10...v0.3.11) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.10...v0.3.11)

沿用 iOS 26.6.2（23G90）。从 `v0.3.7`～`v0.3.10` 升级，复用同一台手机的固件、Wi-Fi 出厂地址和含 `kernelcache.macho` 的 `ipsw/` 目录，重新合成并刷入 `boot-ios.img`。保留原分区、系统盘和数据卷。更早版本的升级步骤见[升级说明](#1-升级说明)。

#### Irisin RootHide 原生适配与 OwnGoal 基础包

- 完整适配 RootHide 原生目录与运行契约：`annibale-bootstrap` 与 `annibale-settingsd` 将受管 RootHide 环境安装至 `/private/var/containers/Bundle/Application/.jbroot-<16HEX>`（符合 `roothideinit.dylib` 校验和规则并带 `.annibale-bootstrap` 归属标记），自动补齐 `.jbroot` 符号链接（含 OwnGoal 安装后的嵌套 Mach-O 目录补链）、`rootfs`/`dev`/`var/tmp`、`etc/{passwd,group,master.passwd}`、`pwd_mkdb` 账户库与 `ssh-keygen -A` 主机密钥；同时兼容清除 `v0.3.10` 落在 `procursus` 的旧 RootHide 目录且不触碰其他 App 容器。
- 内核 `MiniAMFI`（`kern_minimac.c`）为校验通过的 `.jbroot-<16HEX>` 路径及声明 `platform-application` 的 `ldid` 签名程序（如 `icli`）授予 `CS_PLATFORM_BINARY`，保持 UUID 第三方 App 容器的原有非平台策略不变，解决 `wiki.qaq.fila.postinst` 调用 `icli svc load` 触发 `launchd status 154` 的问题。K90 实测完成 `INSTALL_IRISIN_ROOTHIDE`、`INSTALL_OWNGOAL`（`owngoal-bootstrap-vphone 1.2.0` 全量 95 步 `irisin-install exit 0`）、`id`/`jbroot`/`jbrand`/`sudo` 与 `WIPE_JB` 全流程验收。

#### 「K90 控制」1.4（5）双语本地化与原生 USB 守卫策略

- 「K90 控制」1.4（5）新增完整英文与简体中文本地化（`en.lproj`、`zh-Hans.lproj`，697 项文案全部覆盖并通过静态与运行时测试），升级固件后自动更新内置应用。
- 原生 USB 120 秒启动守卫改为仅在开发版/预发布版 loader 且未设置锁屏密码时生效，正式版 `vMAJOR.MINOR.PATCH` 或已设锁屏密码（BFU）开机不再触发自动回退重启。

### [v0.3.10](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.10)（2026-12-29）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.9...v0.3.10) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.9...v0.3.10) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.9...v0.3.10)

沿用 iOS 26.6.2（23G90）。从 `v0.3.7`～`v0.3.9` 升级，复用同一台手机的固件、Wi-Fi 出厂地址和含 `kernelcache.macho` 的 `ipsw/` 目录，重新合成并刷入 `boot-ios.img`。保留原分区、系统盘和数据卷。更早版本的升级步骤见[升级说明](#1-升级说明)。

#### 认证与第三方 VPN

- 修复 [#90](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/90) 第三方 VPN 无法保存配置的问题：内核复合认证改为 iOS 26 原生 `KofN`（密码或指纹），补齐 ACM 上下文容量上报并保留指纹内存池；同时修复未设密码时移动用户（`-501`）查询设备锁屏状态失败导致仍误弹密码框的问题。K90 实测已设密码、录入指纹及未设密码三种状态下均可正常授权并保存配置。

#### 无根环境与「K90 控制」1.3

- 修复日常启动卷缺少 `/bin/{mv,cp,ln,mkdir,chmod,rm}` 导致 Sileo 2.5.1 无法将已下载软件包移入缓存的问题（仅在受管 Sileo 环境启用时经 `sileo-bin` 生效）。K90 实测完成 `uikittools`、`launchctl`、`debianutils` 升级与 `ElleKit 1.2` 安装，原有 `shell-cmds 309` 未降级。
- Rootless 默认软件源补齐 Havoc 与 Chariz，保留 Procursus 1900 与 ElleKit，各源指定独立公钥。
- 「K90 控制」1.3（4）新增 Irisin 安装入口，支持首次安装时选择 RootHide 或 Rootless 布局与 OwnGoal 基础包选项，固件预注册按需服务 `wiki.qaq.irisind.plist`；已安装 Sileo 的设备保留原环境。
- 修复 `uicache -a` 将受管无根应用注册至 `/private/var/annibale-jb/` 后被 `TrollStore` 误判为不可变系统应用、导致「彻底清除」报错未完成的问题。K90 实测注销移除 Sileo 并执行 `WIPE_JB` 返回 `OK wiped=1`。

#### 图形、显示与系统稳定性

- 优化 10 位视频与界面的合成。半屏播放 30 fps 视频并滚动列表时，呈现耗时中位数从 30.121 ms 降至 26.755 ms，降低 11.2%。
- 新增双 BGRA 图层硬件合成（实验功能，默认关闭）。开启后，自制半屏样例的列表滚动从 70.88 fps 提升到 119.80 fps，单拍占比从 30.70% 升至 99.83%。底图仍以约 30 fps 更新。
- 视频缩放、着色器 IR 复用与管线预热缓存后台清理已合入。六组同进程对照中，合成函数耗时中位数降低 17.35%；缓存清理移至后台后，同一条管线的首次构建从 13.25 秒缩短到 63.16 毫秒。以上图形数据来自一台 K90 在 120 Hz、关闭基带时的[分项实测](docs/analysis/2026-12-27-idroid-reference-review.md#10-k90-真机对照2026-12-28)。
- 原生 USB 停用路径持有 XDCI 工作循环门锁，延迟启动卷 XPC 绑定，封装发布引导镜像前增加 APFS 元数据校验。

### [v0.3.9](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.9)（2026-12-28）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.8...v0.3.9) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.8...v0.3.9) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.8...v0.3.9)

沿用 iOS 26.6.2（23G90）。从 `v0.3.7`、`v0.3.8` 及其两个测试版升级，复用同一台手机的固件、Wi-Fi 出厂地址和含 `kernelcache.macho` 的 `ipsw/` 目录，重新合成并刷入 `boot-ios.img`。保留原分区、系统盘和数据卷。更早版本的升级步骤见[升级说明](#1-升级说明)。

- 修复部分设备启动或重启后持续搜网、调制解调器固件版本空白和 SIM 卡无效的问题。系统在基带服务就绪后再建立首次连接。[#83 反馈者](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/83#issuecomment-8138895033)使用同一修复的测试包，在首次启动、正常重启和从 Android 切回 iOS 后均能驻网、通话和使用蜂窝数据。
- 「K90 控制」的脱敏报告增加基带、射频和数据通道状态，便于排查无服务问题。
- 修复 [#87](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/87) 重复锁屏或处于密码宽限期时，指纹匹配成功却无法解锁的问题。开机后首次解锁仍需输入密码。
- 开启持久化原生 USB 后，若引导器已识别电脑，交接后 120 秒仍未完成枚举且数据连接和供电仍在，手机会尝试正常重启并停在 Fastboot，保留原有偏好。默认 USB 模式仍为 Fastboot。
- 引导菜单支持识别项目生成的 v1、v3 和 v4 镜像。REDMI K90 继续默认使用 v1。其他镜像头的选择和临时启动步骤见[体验说明](docs/user-guide.md#7-临时启动检查屏幕)。
- 保留用户选择的系统语言和地区。旧版已将语言改回简体中文的设备，升级后请在设置中重新选择首选语言。

### [v0.3.8-boot.1](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.8-boot.1)（2026-12-28，预发布）

本测试包基于正式版 `v0.3.8`，供 [#80](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/80) 复测引导与语言切换。只检查全球版 POCO F8 Pro 的启动菜单可下载 `loader-shell-v3.img.gz`，解压后临时启动。安装或升级下载 `hackios-k90-v0.3.8-boot.1.tar.gz`，其中包含三种临时镜像。

- REDMI K90 沿用默认的 `loader-shell.img` 和 v1。选用 v3 或 v4 时，按[临时启动说明](docs/user-guide.md#7-临时启动检查屏幕)选择对应的合成参数。手工重封的旧镜像要用新包重新合成，才能识别带标识的 loader 槽位。
- SpringBoard 保留用户选择的系统语言和地区。旧版本已改回简体中文的设备，升级后需在设置中重新选择首选语言。
- 从 `v0.3.8` 升级可沿用分区和系统卷。设备端的双向切换和语言保持待真机复测，离线结果见[镜像检查](docs/analysis/annibale-uefi-build.md#73-三种镜像头的离线回归)与[语言偏好检查](docs/analysis/rootfs-strategy.md#62-英文首选语言在-springboard-启动时被改写2026-12-28)。

### [v0.3.8](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.8)（2026-12-28）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.7...v0.3.8) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.7...v0.3.8) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.7...v0.3.8)

沿用 iOS 26.6.2（23G90）。从 `v0.3.7` 升级可直接复用已有 `ipsw/` 目录（含 `kernelcache.macho`）、本机固件与 Wi-Fi 出厂地址重新合成并刷入 `boot-ios.img`；从 `v0.3.6` 及更早版本升级前请先对已有 `ipsw/` 目录补跑一次 `assemble.py ipsw ipsw` 拉取 `kernelcache`。首次以 `v0.3.6` 及以上版本挂载过的数据卷请勿降级刷回 `v0.3.5` 及更早内核。

#### 原生 USB 运维侧通道与远控双通道

- 原生 USB（`usbmux`）零待机功耗运维侧通道：新增按需拉起的设备端守护进程 `annibale-remoted`（`launchd` 套接字按需激活、无常驻进程、全部断开 2 秒后自动退出、`ThrottleInterval=0` 支持 0.085～0.114 秒即时重拉）及 `K90M` v1 二进制协议，使开启原生 USB 模式后仍可经 macOS `/var/run/usbmuxd` 执行多行命令、抓取 `zlib` 压缩截屏（0.35 秒）、收发文件（2.9 MB/s）与抓取实时内核日志。[设计说明](docs/plan/2026-12-28-usbmux-sidechannel-design.md)
- 本机沙盒隔离与一键退回引导器：内核在接收连接时核验对端套接字必须来自内核态 USB 复路器，直接重置本机普通应用或第三方沙盒应用的回环连接；新增一键写入单次 Fastboot 标记并重启退回 `xnuloader` 空闲态的能力，退回期间保留用户的原生 USB 模式偏好。
- `K90Remote` 与 `tools/k90auto/` 自动双通道支持：`K90Remote` 支持在 `Fastboot` 与 `原生 USB (usbmux)` 之间自动切换（无需安装 `iproxy`，失焦／暂停／退出即主动断连以保持零额外待机功耗），「设备」菜单新增「返回引导器 (Fastboot)」入口；`rsh.py`、`shotraw.py`、`push-tree.py`、`devpush.py`、`fetch.py` 与 `recover-loader.py` 均支持原生 USB 自动切换并消除无 `xnuloader` 时的 `fastboot` 挂起回退，K90 实机完成 26.97 秒无人值守退回 `xnuloader idle`。[K90Remote 说明](tools/k90remote/README.md)

#### 已知限制与兼容性提醒

- 升级至 `v0.3.6` 及以上版本挂载 `darwin_var` 后请勿降级刷回 `v0.3.5` 或更早内核。
- 原生 USB 设备模式继续默认关闭（维持 Fastboot 调试通道），开启后可通过 `K90Remote`、`recover-loader.py`、安全模式或开机菜单随时切回 Fastboot。
- 其余安全边界（无 Apple SEP、数据卷未启用逐文件数据保护）与 SM8750 活跃基带 1.280 秒周期性 GPU 短暂停顿同 `v0.3.7`。

### [v0.3.7](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.7)（2026-12-28）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.6...v0.3.7) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.6...v0.3.7) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.6...v0.3.7)

沿用 iOS 26.6.2（23G90）。从 `v0.3.6` 或 `v0.2.3`～`v0.3.5` 升级只需重新合成并刷入 `boot-ios.img`，无需重刷 `darwin` 系统盘；首次以 `v0.3.6` 及以上版本挂载过的数据卷请勿降级刷回 `v0.3.5` 及更早内核。

#### 相机、视频与音频

- 实况照片默认启用：补齐系统相机实况照片编码与解码链路及 `1920x1440` 硬件视频录流并默认开启，K90 实测保存成对 `.HEIC` 与 `.MOV` 文件且在相册正常播放。[实况照片契约](docs/analysis/2026-12-28-live-photo-applejpeg-contract.md)
- 视频切集与网页硬解 [#77](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/77)：修复多数组 HEVC 参数集解析与视频切集准入，K90 实测 18 组切集用例全部通过；VP9 与 AV1 硬件解码及 Safari 网页视频（`vp9.webm`、`av1.mp4`、`av1.webm`、`h264.mp4`）均以 120 FPS 正常播放。
- 相机预览与成像修复 [#72](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/72)：新增独立实时预览处理池减少编码抢占，修复 Bayer 边缘色度与低内存回退问题；补齐扬声器与音频静音控制及即时唤醒。

#### 图形、显示与色彩

- 原彩显示与夜览默认启用：默认开启 SM8750 DPU 硬件色彩矩阵，「设置 → 显示与亮度」原生提供「原彩显示」与「夜览」开关，K90 实测切换过程顺滑且零闪烁。[硬件 PCC 色彩矩阵](docs/analysis/2026-12-27-wave5-hardware-pcc-color-matrix.md)
- 修复通知中心长按进入锁屏编辑时黑屏、半屏视频遮挡评论标题及画面超出面板时的裁剪残留。见 [#71](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/71) 和 [#76](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/76)。
- 调整双路显示的缩放初相和右侧管线顺序。[#78](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/78) 反馈的实体屏中央竖缝在 [v0.3.8-bb.1 实屏复测](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/84)中仍可见。
- 系统着色器全量编译通过：补齐 32 槽变元打包与计算着色器检查，21 份系统着色器库全部已翻译模块（`1,587/1,587`）零失败编译并运行于 K90。

#### 流畅度与调度

- 120 Hz 交互加速默认开启 [#54](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/54)、[#79](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/79)：默认启用周期 GPU 调频、自适应帧时序、帧释放回调与冷启动提速，修复交互突发期驱逐核芯与在途线程绑定竞态导致的内核重启，开机排队延迟下降 92%。
- 活跃基带周期停顿定界 [#54](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/54)：完成多组控制变量与基带路径排查，确认开启基带时每 1.280 秒的短暂 GPU 帧停顿属于 SM8750 基带射频共存硬件边界。

#### 安全、存储、控制应用与侧载

- 钥匙串类密钥硬件绑定加密：启用基于高通 TrustZone 硬件包装密钥与 PBKDF2-HMAC-SHA256（下限 200,000 次迭代）的 RFC 3394 类密钥加密，新增原地迁移工具 `aks-migrate`；K90 双启动实测自动升级钥匙串并原地迁移 275 个条目，跨重启解包零错误且 Wi-Fi 凭据自动重连。[钥匙串类密钥设计](docs/plan/2026-12-25-keychain-class-key-design.md)
- 存储性能与故障恢复加固：实现 `O(N)` 目录遍历与扩展目录读取，修复 APFS 写路径位图环越界、可重试刷新重臂、事务失败完整回滚及只读挂载传播。
- 「K90 控制」与无根环境更新 [#73](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/73)、[#74](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/74)、[#75](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/75)：新增只读「本地 IPA 预检」页、原生 USB 模式开关页（默认关闭）、液态玻璃指纹样式与单次安全启动；配置升级为稀疏覆盖格式，旧版配置开机自动迁移且保留新默认开关；修复无根插件过滤逻辑与动态多目标注入，补齐安全模式弹窗提示。
- 引导与侧载改进 [#75](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/75)：修复临时引导下的槽位变量读出与无注入内核持久化 USB 防呆校验；TrollStore 改进并发安装安全性并采用两遍索引加快大体积 IPA 打开速度。

#### 外设、连接与发布工具

- 蓝牙外接 HID 桥接：合入原生 `IOHIDResource` 桥接与 HID 1.11 解析器，支持已配对蓝牙键盘、鼠标、手写笔事件及键盘指示灯反向同步，并补齐游戏手柄虚拟属性识别。[外部 HID 设计](docs/plan/2026-12-27-external-hid-peripherals-design.md)
- 蜂窝、传感器与连接：补齐启用数据通道后的完整基带子系统重启与在线自动恢复，新增硬件计步器、UFS 存储温度上报与磁力计校准回退，并优化 Wi-Fi 扫描与蓝牙冷启队列。
- 发布合成与切系统工具：合成脚本接入原生 USB 驱动本地注入（发布包继续保持零苹果代码），同步加固打包溯源校验并更新 Android 切系统伴侣工具对 AIDL 切槽接口的支持。

#### 已知限制与兼容性提醒

- 升级至 `v0.3.6` 及以上版本挂载 `darwin_var` 后请勿降级刷回 `v0.3.5` 或更早内核。
- 钥匙串条目密钥已启用本机硬件绑定加密，但设备缺少 Apple SEP 且数据卷尚未启用逐文件数据保护，照片与聊天数据库等文件仍可从数据分区读取；已迁移前的旧版异或包装数据可能残留在存储空闲块中，介意残留的用户可自行抹除数据后重新登录。
- 原生 USB 设备模式默认保持关闭（默认停留在 Fastboot 调试通道），开启前请保留安全模式或开机菜单切回 Fastboot 的恢复路径。
- 蜂窝基带启用时，每 1.280 秒存在一次由基带射频唤醒周期引发的短暂 GPU 帧停顿，属于 SM8750 基带硬件共存边界。

### [v0.3.6](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.6)（2026-12-27）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.5...v0.3.6) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.5...v0.3.6) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.5...v0.3.6)

沿用 iOS 26.6.2（23G90）。从 `v0.3.5` 或 `v0.2.3`～`v0.3.4` 升级只需重新合成并刷入 `boot-ios.img`，无需重刷 `darwin` 系统盘，但 `v0.3.6` 挂载过的数据卷请勿降级回 `v0.3.5` 及更早内核。

#### 相机录像与音频

- 系统相机录像 [#34](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/34)：合入原生 `/System/Library/VideoEncoders/H264H7.videoencoder`、对齐单摄 `AVGestalt` 与高清视频 ITU-R BT.709 色彩矩阵，支持 `'420v'`／`'420f'` 帧直通与 NEON 范围转换。K90 实录 `1920x1080` 30 fps H.264 视频轨与 AAC 音频轨均正常保存并生成缩略图，退出相机后 Iris VPU 正常下电。[相机录像分析](docs/analysis/2026-12-27-wave3-camera-video-and-live-photo-audit.md)
- 开启 Siri 音频路由 [#41](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/41)：在内核 `GenericARMPE` 与 `xnuloader` 补齐 V57 设备树 `/product/audio/supports-barge-in`，解决开启 Siri 时 `VirtualAudio` 抛出 `'fiid'` 异常导致外放无声和音量条变灰的问题。K90 实测开启 Siri 后扬声器路由与音量控制保持正常，同时合入常规扬声器、延迟开麦与空闲麦克风事件驱动等待修复 [#9](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9)、[#64](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/64)。[音频分析](docs/analysis/2026-12-12-ux02-speaker-playback.md)
- 视频编解码：新增 Iris VP9 与 AV1 硬件解码 VideoToolbox 支持，优化 ReplayKit 录屏缩放与相机捕获池容量。

#### 系统、安全、存储与控制应用

- APFS 写时复制克隆 [#60](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/60)：`darwin_var` 实现共享块引用计数 `clonefile`，消除大文件安装或复制时的整机卡顿与蓝牙断开；TrollStore 支持从「文件」App 原地打开并安装 `.ipa`／`.tipa`。
- 内置「K90 控制」应用（`AnnibaleControl.app`）：刷机后首次开机自动安装并随新版本同步更新（同版本手动卸载后不强装），支持实时调节灵动岛、紧凑／全尺寸性能悬浮窗、指纹动效样式、重启生效启动参数（CHRP NVRAM 白名单）与一键导出脱敏诊断报告。[设计说明](docs/plan/2026-12-27-ios-control-app-design.md)
- 一机一码不可逆设备标识：`xnuloader` 从 SM8750 SMEM `socinfo` 硬件种子经域隔离 SHA-256 确定性派生每台手机独立的序列号、MLB、本地管理型 Wi-Fi／蓝牙 MAC 与 53 位 ECID（不向日志输出原始种子或标识），启动阶段自动同步 `apticket.der` 供 `BBUpdater` 校验，诊断导出同步脱敏全部标识字段。
- 超声波屏下指纹（Touch ID）：默认启用 QFS4008 驱动、20 向量 BGE 自动校准、`libBKDM1` XPC 服务、锁屏触控路由与熄屏按压唤醒；无 Apple SEP 硬件隔离，安全边界同锁屏密码。[实现与边界](docs/analysis/2026-12-25-touchid-feasibility.md)
- 天气本机签名 [#8](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/8)：默认开启本机 `sapd` 转发（无需 Apple ID），天气搜城与主屏天气小组件均可正常取数刷新。
- 系统与守护进程修复：修复「还原所有设置」卡死 [#16](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/16)、`mobileassetd` 与 `cryptexd` 崩溃 [#61](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/61)、EL0 `CNTVCT_EL0` 计时器读写 [#8](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/8)，补齐 `com.apple.jetsamproperties.V57.plist` 并精简无 SEP 后台守护进程。

#### 图形、显示与 120 Hz 流畅度

- DPU `DMA0` 硬件性能悬浮窗：性能悬浮窗改由 SM8750 DPU 独立 `DMA0` 通道硬件叠层，开启紧凑／全尺寸悬浮窗时保持 `fb_direct=1` 零拷贝扫描输出（零拷贝回退次数为 0），并与灵动岛开关自由组合。[性能悬浮窗分析](docs/analysis/2026-12-19-framebuffer-performance-overlay.md)
- 120 Hz 流畅度优化 [#54](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/54)：合入 CPU 20 ms 交互提频保持、GPU DCVS 无锁预排空与热路径 Metal 冗余日志门控，大幅减少滑动期 CPU 锯齿降频与栅栏等锁。
- 原彩显示与夜览硬件通路：接入 SM8750 DPU 12.0 硬件 PCC 矩阵（`fb_pcc`，修复运行时 `sysctl` 写入只读常量崩溃）与前置色温传感器 CIE XYZ 输出。
- 画面与渲染修复：修复黑屏卡死 [#63](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/63)、视频层偶发白闪 [#55](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/55) 与预览扫描文稿闪退 [#65](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/65)。
- 界面显示与 Metal 契约：修复深色模式控制中心卡死 [#26](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/26)、图标条纹 [#35](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/35) 与灵动岛重叠和顶部对齐 [#32](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/32)；合入 Metal 管线预热隔离、LRU 裁剪与 `threadgroup` 零初始化，6/6 项硬件契约在 K90 真机全部通过。

#### 网络、蜂窝、蓝牙与外设

- Wi-Fi [#28](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/28)、[#40](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40)：修复开放网络与网页认证（Captive Portal）入口、补齐 TKIP 组播与 26 个中国区信道；修复关闭再开启 Wi-Fi 后扫描卡死的问题，并优化 QoS TX 128 字节 DMA 对齐与 LPI 选择性中断派发。
- 蜂窝与基带 [#7](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/7)：修复 QMI NAS 4G／5G 切换参数与重启重应用逻辑，加固双卡与 IPA RX 内存路径，并修复多处并发日志锁竞争。
- 红外遥控与 NFC：默认启用 `/dev/annibale-ir` 驱动与 `irtool`（支持 32 个品牌家电与空调码库）；提供可选 SN220U NFC 门禁卡模拟与标签读取（`nfc=1`，修复 `ce-stop` 后读卡 `IO_ERROR`）。

#### 电源、充电、待机与按键

- 原生软件关机与侧键组合 [#40](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40)：移除旧版 SpringBoard 关机方法交换，在 `xnuloader` 接入 PMK8550 `PS_HOLD` 硬件下电，K90 实测支持「电源 + 音量上」短按截屏、长按弹出原版关机／SOS 滑块，以及滑动关机后经 `launchd` 完整卸载卷并保存 NVRAM 后交还 loader。
- 手电筒与充电管理 [#59](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/59)、[#37](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/37)：解除手电筒 30 秒硬上限并加入逐级热保护降档；支持 80% 充电上限（`CHLS`）、`pmic_adc5=2` 热敏遥测、安全 5 V PD／PPS 2500 mA 限流恢复，并优化 DDR 休眠顺序与空闲唤醒。

#### 安装、构建与仓库

- 修复非 root 的 `adb shell` 下 `assemble.py wifi-mac` 读取失败 [#69](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/69)，强化发布构建对内置应用图标、压缩包隐私路径与固件输入的自动校验。
- 三个子模块及 UEFI 仓库同步更名为 `*-redmi-k90-annibale`，通用化全部指南与手册中的 A/B 槽位说明，并新增 `xnuloader` USB 热插拔探测与可选自适应帧相位／冷启动提速开关。

#### 已知限制与兼容性提醒

- 升级至 `v0.3.6` 挂载 `darwin_var` 后请勿降级刷回 `v0.3.5` 或更早内核。
- 锁屏密码与屏下指纹无 Apple SEP 硬件隔离，仅保护系统界面。
- 蜂窝基带启用（`modem=3`）时，每 1.280 秒存在一次由基带唤醒周期引发的短暂 GPU 帧停顿（`modem=0` 对比下主屏滑动达 118.7 fps），后续版本将进一步隔离底层竞争。

### [v0.3.5](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.5)（2026-12-25）

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.4...v0.3.5) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.4...v0.3.5) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.4...v0.3.5)

沿用 iOS 26.6.2（23G90）。从 v0.3.4 或测试包 v0.3.5-g48.1 升级，只需重新合成并刷入引导镜像。其他版本见[升级说明](#1-升级说明)。

#### 待机、功耗与流畅度

- 熄屏待机 [#37](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/37)、[#54](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/54)：熄屏空闲时整颗芯片进入睡眠，屏幕、触控、相机、传感器、Wi-Fi 和蓝牙在不使用时停止工作。测试机改用电池供电，九段各 15 分钟的熄屏待机平均 0.29 W，范围 0.26～0.35 W。整晚待机仍待用户复测。[待机实测](docs/analysis/2026-12-23-soc-sleep-standby.md)
- 桌面翻页：画面节拍与屏幕刷新对齐，由显示硬件直接读取并缩放系统画面，处理器不再逐帧拷贝。稳定段由约 108 fps 提高到 119.5～120 fps，电池供电下的功耗由约 3.8 W 降到 3.1～3.3 W。[翻页实测](docs/analysis/2026-12-22-display-clock-and-scroll-power.md)
- 修复熄屏较久后点击屏幕要等几秒才亮、连点两下又熄屏的问题。熄屏点击改用 iOS 的点击唤醒，模拟点击约 0.15 秒开始点亮。[分析](docs/analysis/2026-12-23-soc-sleep-standby.md#1015-熄屏较久后点击唤醒慢)
- 修复读取碎片很多的大文件时每次都从头查找位置的问题。它会占满存储、拖慢其他应用并增加耗电。

#### 传感器与定位

- 应用可以读取加速度计、陀螺仪和设备姿态，已验证 Safari 随手机转为横屏。[传感器分析](docs/analysis/2026-12-21-p14-device-motion-spu.md)
- 支持卫星定位。室外测试最多有 24 颗卫星参与定位，地图能显示当前位置，系统报告的水平精度半径为 7 米和 14 米。[定位实测](docs/analysis/2026-12-21-p14-gnss-contract.md)
- 修复天气小组件请求定位时定位服务崩溃的问题。

#### 蓝牙、通话与网络

- 蓝牙耳机 [#33](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/33)：修复播放断断续续，以及播放约 5 分钟后蓝牙卡死的问题。测试机连续播放超过 10 分钟，暂停、恢复和断开重连正常，反馈者也已在测试包上确认。
- 通话声音默认从听筒输出，可在通话中切换扬声器。由 [Myer921](https://github.com/Myer921) 贡献。
- Wi-Fi [#40](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40)：修复接收停住的几种情况，包括信号对端编号为 0、接收缓冲补充失败和断开时的残留数据。连上后无法上网的场景仍待反馈者复测。
- 双卡 [#20](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/20)：修正副卡的激活参数，双卡同时驻网仍待真机验收。

#### 图形、显示与应用

- 修复使用 OpenGL ES 的应用画面上下颠倒 [#38](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/38)。反馈者已确认《星露谷物语》、《植物大战僵尸》和网易云音乐歌词正常。
- 修复哔哩哔哩多数页面闪退、视频黑屏 [#53](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/53)。
- 修复截屏有声音但不生成图片 [#52](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/52)，以及拨号 `*#06#` 后不显示条码 [#50](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/50)。
- 修复相机切换到「视频」时退回桌面 [#39](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/39)。录像保存仍有问题，在 [#34](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/34) 跟进。
- 修复横屏时液态玻璃背景错位 [#57](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/57)，以及动态活动出现时灵动岛重叠显示 [#32](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/32)。
- [性能面板](docs/analysis/2026-12-19-framebuffer-performance-overlay.md)改为按每帧实际耗时计算帧率，静止画面不再误报低帧率，曲线覆盖最近 6 秒。正式版仍默认关闭。

#### 文件与设置

- 修复库乐队无法新建和保存工程 [#42](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/42)。
- 修复设置中的电池用量一直加载、「iPhone 储存空间」不显示应用占用、屏幕使用时间没有数据 [#56](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/56)。

#### 安装与开发

- 电脑的 `umask` 为 `077` 时，合成的镜像不再出现无法进入系统的问题 [#13](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/13)。
- 划分分区时如果 Android 数据占用了末尾空间，脚本会说明占用范围和处理方法 [#25](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/25)。
- 引导程序支持最长 4 KiB 的启动参数 [#44](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/44)，旧格式的镜像仍可启动。
- 系统日志归档可以还原系统框架的日志文本。天气计时脚本和主机测试入口的问题已修正 [#45](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/45)。
- 蓝牙服务程序改为由 `assemble.py` 从用户自己的 IPSW 生成，发布包不再携带。
- 新增[一加平板 2 Pro macOS 移植的参考对照](docs/analysis/2026-12-24-erhai-macos-reference.md)，其中的候选项均未排期。

#### 已知问题

- 安装或复制很大的文件时，其他应用可能停顿十几秒，蓝牙服务可能因此重启，已连接的耳机可能断开。旧版本同样存在。[原因](docs/analysis/2026-11-16-apfs-write-path.md#51-克隆大文件时其他进程的等待)
- 系统更新服务 `mobileassetd` 开机后可能崩溃一两次，目前没有发现它影响日常使用。

### [v0.3.4](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.4)（2026-12-20）

[构建与真机验证记录](docs/progress/2026-12-20-release-v0.3.4.md) · [主仓 13 个提交](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.3...v0.3.4) · [内核 11 个提交](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.3...v0.3.4) · [用户态 11 个提交](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.3...v0.3.4)

沿用 iOS 26.6.2（23G90）。从 v0.3.3 或 v0.3.4-rpmb.1 升级，只需重新合成并刷入引导镜像。其他版本见[升级说明](#1-升级说明)。

#### 锁屏与设置

- [锁屏密码 #30](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/30)：可以打开密码设置、启用和更改密码。修复正确输入后返回设置首页、确认按钮持续转圈，以及按电源键锁屏后再次点亮无需输入密码的问题。系统服务会保存密码状态，并接收锁定和解锁通知。
- 修复手机闲置时后台钥匙串请求反复弹出密码框的问题。首次解锁后，允许后台访问的项目在重新锁屏后仍可使用。要求用户在场的项目和跨重启读取仍待验证。[实测与限制](docs/analysis/2026-12-19-s33-passcode-ratchet.md)
- **安全范围**：锁屏密码只保护系统界面。K90 缺少 Apple SEP 硬件隔离，数据卷也未启用原生文件数据保护。请勿依靠锁屏密码保护离线数据。

#### 蓝牙与蜂窝网络

- 蓝牙控制器在启动期间输出转储时，系统可在加载 Wi-Fi 固件前独立复位蓝牙，清空串口残留数据后重试。初始化失败时，BlueTool 会报告错误并限制重试频率，修复 `bluetoothd` 反复重启的问题。已验证附近设备扫描，耳机配对、重连和音频仍待验收。[启动记录](docs/analysis/2026-12-01-rca-p5-bluetooth-transport.md#26-p6-低速握手失败后的蓝牙服务重启)
- [基带启动 #20](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/20)：合入 `v0.3.4-rpmb.1` 的修复，按存储设备报告的上限读取 RPMB，解决旧的 64 帧限制导致 82 帧请求失败的问题。反馈设备的实际驻网结果仍需确认。
- [双卡 #18](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/18)：分别跟踪两张卡的身份、网络注册状态和网络偏好。拔卡后清除对应缓存，忽略迟到的旧卡读取结果。已通过宿主测试，双卡同时驻网、通话和数据业务仍待真机验收。

#### 录屏与显示

- [控制中心录屏 #29](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/29)：补齐录制和写入进程的编码器注册，修复开始录制即失败、停止时保存失败及成片只有少量视频帧的问题。超出硬件编码尺寸的 SDR 录屏会缩小后使用 H.264，测试机已连续保存 882×1920 视频，实测约 16～18 fps。HDR 和尺寸已符合要求的录制保留原格式。[录屏实测](docs/progress/2026-12-17-issue29-screen-recording.md)
- 新增[屏幕性能面板](docs/analysis/2026-12-19-framebuffer-performance-overlay.md)，可查看实际帧率、近期曲线、CPU、GPU、内存和温度，支持横竖屏。静止画面不再因面板重复刷新，关闭后立即恢复原画面。正式版默认关闭，开发测试轮默认开启。

#### 游戏与图形

- 《原神》默认模式：修复加载后黑屏、白屏、单色场景和着色器编译闪退。修正天空、草地、水面、光照和角色颜色异常，以及人物身上大面积暗色、面部色块和轮廓闪烁。[纹理绑定](docs/analysis/2026-12-17-rca-g44-genshin-texture-type.md) · [编译崩溃](docs/analysis/2026-12-18-rca-g45-genshin-ir3-uclz.md) · [画面复测](docs/analysis/2026-12-18-rca-g46-genshin-residual-rendering.md)
- 图形驱动修正纹理类型不匹配时的采样、压缩纹理创建与复制、立方体纹理分面渲染、分离深度和模板附件的处理。着色器按名称匹配顶点输出与片元输入，并支持动态面剔除、顶点绕序、填充模式和深度偏移。
- 修复比较采样校验过严导致整批绘制失败的问题。已观察到场景持续更新，[兼容模式](docs/analysis/2026-12-18-rca-g47-genshin-compat-shadow.md)开关和阴影画面仍待人工确认。

#### 开发与诊断

- 图形抓取记录顶点布局、着色器、缓冲区、采样器和附件，支持按绘制规模筛选、逐级提取纹理、解码 ASTC 并在主机回放。原始纹理导出需显式开启。
- 日志归档保留较晚到达的事件，新增密码请求摘要和钥匙串回归测试。使用 [ios-state.py 的蓝牙选项](tools/k90auto/README.md)可一次采集进程、启动状态、波特率和接收溢出次数。
- 修复干净构建中方向服务已在基础盘、打包阶段却要求再次新增该文件的问题。打包继续核对可执行文件、作业配置和启动缓存。
- [文档目录](docs/README.md)补充了显示、充电、温控、休眠、USB、蓝牙、蜂窝、定位、传感器、指纹及其他外设方案，并更新天气、推送、游戏渲染和上游 UEFI 调研。这些设计稿不计入已交付功能。

### [v0.3.3](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.3)（2026-12-16）

- 修复从桌面打开应用后画面变亮、回到桌面又变暗的问题。HDR 内容暂按普通亮度范围显示。[分析](docs/analysis/2026-12-16-rca-g42-edr-brightness.md)
- 修复 PiliPlus 打开视频即闪退的问题。第三方应用现在可以创建 OpenGL ES 上下文，已验证 PiliPlus 播放、暂停、恢复和退出。[分析](docs/analysis/2026-12-14-rca-g40-opengles-registry.md)
- 修复从「照片」选照片设为墙纸时，编辑界面转圈后墙纸选择器反复重新加载的问题。[分析](docs/analysis/2026-12-15-rca-g41-photo-wallpaper.md)
- CPU 和 GPU 温控按原厂设备树调整：90 °C 开始降频，95 °C 降到最低档，电池到 42 °C 和 45 °C 时分两级限频。CPU 频率上限放开到原厂的中核 3532 MHz、大核 4320 MHz
- 存储空闲 50 ms 后进入低功耗状态（UFS Auto-Hibern8），发布包首次默认开启。日常测试载荷的五组 USB 供电锁屏对照中，开启后整机负载低 0.56～0.98 W。[依据](docs/analysis/2026-12-01-rca-p23-idle-power-gap.md#纳入日常载荷)
- 修复系统普通重启时停在卸载 `/dev` 的问题。USB 临时启动下 loader 已能收到重启请求，从开机菜单启动后能否自动重新进入 iOS 尚未验证。[复测](docs/analysis/2026-12-01-rca-p20-shutdown-restart.md#10-修复后复测2026-12-14)
- 修复连接 Wi-Fi 时设置页排队的扫描请求被丢弃的问题。

### [v0.3.2](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.2)（2026-12-14）

- 控制中心的「屏幕镜像」可以直接投到同一局域网内的 Mac。打开 Mac 自带的隔空播放接收器，在手机上选中这台 Mac，然后在 Mac 上接受请求。[使用方法](docs/user-guide.md#11-日常使用与切换)
- H.264 编码改用骁龙 SM8750 的 Iris 视频硬件，优化桌面缩放和色彩转换。用发布包刷入一台 K90 后连续翻页，Mac 在 12.029 秒内显示 684 帧，约 56.9 fps。开始和停止镜像时仍有丢帧。[发布验证记录](docs/progress/2026-12-14-release-v0.3.2.md#3-真机验收)

### [v0.3.1](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.1)（2026-12-14）

- 隔空投送默认开启。在「照片」里可以向 Mac 发送图片，Mac 发来的图片会存入图库。已用 PNG 验证双向传输，首次接收偶尔超时，大文件传输较慢。[真机记录](docs/analysis/2026-12-01-rca-p17-airdrop-awdl.md#15-默认配置验收)
- 修复 PiliPlus 只有页面布局、文字和图标空白的问题。已在 2.2.1 上验证首页、搜索页和重新启动后的显示。[Issue #14](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/14)
- 控制中心的「屏幕镜像」可以列出同一局域网内的接收设备。发布包未包含实验性 H.264 编码器，实时画面仅在本地实验包与 Mac 上修改过的 UxPlay 之间验证通过。[接收端测试](docs/analysis/2026-12-01-rca-p17-airdrop-awdl.md#163-接收端结果)
- 恢复无线 CarPlay 所需的配件服务。可在「设置 → 通用 → CarPlay 车载」搜索车辆，尚未连接车机验证。[测试范围](docs/analysis/2026-12-14-p26-carplay.md#7-12-月-14-日无车实测)

测试机首次开机时基带启动失败，重启后恢复。系统报告无 SIM 卡，本轮未复测移动数据、通话和短信。[发布验证记录](docs/progress/2026-12-14-release-v0.3.1.md)

### [v0.3.0](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.0)（2026-12-13）

- 实体 SIM 卡支持 5G SA/LTE 双栈移动数据、VoNR 双向通话和原生短信收发。
- 修复基带启动约 217 秒后停机的问题，以及在控制中心快速开关 Wi-Fi 时的连接异常。独立启动容器上限由 55 MiB 提高到 128 MiB。

## 3. v0.2.x

### [v0.2.8](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.8)（2026-12-09）

修复部分设备开机加载固件时因内核映射空间耗尽而崩溃的问题。[Issue #4](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/4)

### [v0.2.7](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.7)（2026-12-09）

支持实体 SIM 卡驻网并显示运营商和信号。改善 120 Hz 桌面滚动和电脑 USB-A 口充电，新增 macOS 远控窗口 K90Remote。

### [v0.2.6](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.6)（2026-11-30）

调整多任务、长按、开关和键盘的触觉反馈。插拔充电线后，电池图标和充电状态会在 1 秒内更新。

### [v0.2.5](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.5)（2026-11-28）

恢复天气城市卡片、预报温标和空气质量地图的显示。改进 Safari 视频播放、后摄自动对焦和媒体音量调节。

### [v0.2.4](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.4)（2026-11-28）

修复锁屏和通知中心黑屏、后摄无法打开及前摄方向问题。蓝牙可以扫描附近设备。

### [v0.2.3](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.3)（2026-11-27）

支持内置麦克风录音，修复图库缩略图空白和桌面翻页冻结。合成引导镜像时开始导入本机 Wi-Fi 出厂地址。

### [v0.2.2](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.2)（2026-11-22）

拍照后可保存到图库。修复后摄条纹和前摄偏色，支持点按对焦与曝光补偿。

### [v0.2.1](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.1)（2026-11-18）

修复蓝牙启动失败导致的设置和控制中心卡死。重启解锁后保留屏幕亮度，内核崩溃日志加入调用栈。

### [v0.2.0](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.0)（2026-11-16）

iOS 数据盘改用 APFS，新增独立的 `darwin_nvram` 分区。引导镜像带有自己的 AVB 页脚，修复刷入较大镜像后直接进入 Android 的问题。

## 4. v0.1.x

### [v0.1.4](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.1.4)（2026-11-16）

修复 Safari、短信和相机闪退。扬声器可以播放声音，支持 H.264 硬件解码和通过 TrollStore 从「文件」安装应用。

### [v0.1.3](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.1.3)（2026-11-13）

Wi-Fi 开机后自动连接已保存的网络。修正亮度滑块与屏幕亮度不同步的问题，支持调节手电筒亮度。

### [v0.1.2](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.1.2)（2026-11-10）

引入 `ANNFS001` 数据盘、GPU 按需调频和跨重启着色器缓存。

### [v0.1.1](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.1.1)（2026-11-09）

替代已撤下的 `v0.1.0`。提供预构建内核、引导程序和本地合成工具，支持在 REDMI K90 上启动 iOS 26.6.2。
