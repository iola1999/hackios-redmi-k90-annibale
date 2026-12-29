# 「K90 控制」无根环境、安全模式与设置扩展（2026-12-27）

本文跟踪 [K90 控制](2026-12-27-ios-control-app-design.md) 的安全模式、无根环境和设置扩展。`v0.3.6` 发布后的代码与实测范围见第 7 节。

## 1. 当前基线与合规边界

截至 `v0.3.6` 准备基线，K90 已具备机内控制应用、特权守护进程、持久化数据卷与 NVRAM 启动参数合并能力，详细契约见[K90 原生 iOS 系统控制与持久化设置 App 技术设计](2026-12-27-ios-control-app-design.md)。

- 首次开机时，`annibale-settingsd` 会安装 `/annibale/share/AnnibaleControl.ipa`。设置保存在 `/private/var/annibale-settings/settings.plist`。允许写入的 12 项启动参数经 `annibale-boot-args` 与 loader 跨重启生效。
- 固件包含 K90 控制、安装程序、软件包清单和许可声明。首次安装按第 7.5 节选择 Irisin 布局。原有 Procursus 与 Sileo 环境沿用第 2.2 节的清单和目录规则。
- 无根环境和插件开关默认关闭。停用时移除由控制服务管理的链接，保留已安装软件包、软件源与配置。

## 2. 无根环境的存储与安装

早期实验脚本（`hackios-xnu-userland/tools/mk-jb.sh`）与挂载逻辑（`userland/src/boot/init_mount.inc`）是在 `/private/var` 仍为易失 `ramfs` 的阶段编写的，需要把只读 `/jb` 符号链接嫁接到 `/private/preboot/jb-rw/procursus`。K90 当前已由 UFS `darwin_var`（`/dev/disk1s2`）提供支持 S35 写时复制的可写 APFS `/private/var`，无根前缀可以直接持久化落盘。

### 2.1 存储布局与激活切换

- 软件包、包数据库和相关配置保存在 `/private/var/annibale-jb/procursus`，随 APFS 数据卷跨重启和固件更新保留。
- `annibale-settingsd` 仅在正常启动且用户已开启 Sileo 或 Irisin Rootless 时维护 `/private/var/jb` 到持久化目录的链接。已有文件或其他链接时保留原内容。空目录和可备份的旧目录按第 7.2 节分别处理。
- 控制应用和服务分开检查。控制应用在下载前核对可用状态，服务按请求方身份和实时文件状态复核。明确清除时，安装记录与当前容器路径、程序摘要都相符时才会移除软件包管理器。

### 2.2 Procursus 与 Sileo 安装过程

1. 用户确认来源、许可和空间后，应用通过 `NSURLSession` 依次获取 `apt.procurs.us` 的 1900 系列 bootstrap 和 GitHub 上的 Sileo 2.5.1。下载目录为 `/private/var/tmp/annibale-jb-stage`，由 `mobile` 持有，权限为 `0700`。取消或失败时清理不完整的文件，重试时逐份校验。
   - GitHub 在收到首个字节前发生连接超时、解析或建连失败时，只向清单内的 `apt.procurs.us` 请求一次同名包。两份 `.deb` 在宿主上逐字节相同。TLS、重定向或文件校验失败会中止下载。
2. 安装服务只接受固定操作。独立工作线程启动 `/annibale/bin/annibale-bootstrap`，服务主线程继续处理其他查询。导入程序读完两份输入并校验长度和 SHA-256 后，解码同一份内存中的数据。
   - 校验下载目录的属主、权限和打开前后的文件身份。归档须为单链接普通文件。使用安装目录前核验 `.annibale-bootstrap` 版本标记、属主和包数据库，来源不明时停用安装与清除操作。
3. `archive.go` 将文件展开至 `procursus.new`。只允许 `var/jb` 下的目录、普通文件和留在前缀内的链接。拒绝路径穿越、非目录父节点、设备文件和重复文件，去除特殊权限位。指向系统时区的外部链接不随归档写入。
4. `metadata.go` 从系统卷的 `SystemVersion.plist` 读取版本，登记固件、架构和 Swift 运行时，写入 Sileo 软件包记录及文件列表。TLS 使用归档内的证书集合。依赖 iPhone 内核访问接口的三个组件不参与这个环境，软件包记录也同步处理。
   - 首次创建 `ellekit.sources` 时，导入程序将 [Procursus 的 dhinakg-keyring 2023.04.02](https://apt.procurs.us/pool/main/iphoneos-arm64-rootless/1900/dhinakg-keyring/dhinakg-keyring_2023.04.02_all.deb) 中的公钥写入 `/var/jb/etc/apt/keyrings/ellekit.gpg`，通过 `Signed-By` 限定给 ElleKit 源使用。已有环境遇到 `NO_PUBKEY 015D4A9B1D4A2370` 时，可从 Procursus 安装 `dhinakg-keyring` 后刷新软件源。
5. 首次安装在仅 root 可进入的暂存目录创建用户数据库。Sileo 通过现有应用安装服务注册，同名应用已在设备上时跳过注册。成功后将暂存目录改名为正式目录，由控制服务启用；已存在的正式目录不重复解包。

### 2.3 构建与回归

[应用打包](../../tools/k90auto/package_control.py)和[用户态构建](../../hackios-xnu-userland/userland/build.sh)共用 [packages.json](../../hackios-xnu-userland/userland/src/bootstrap/packages.json)。导入程序使用 Go 1.25.5、`klauspost/compress` 和 `ulikunitz/xz` 处理 zstd 和 xz。23G90 的 `libarchive.2.dylib` 在 `0x1c1f8fb98` 引用 `Using external zstd program for zstd decompression`，系统库本身不能完成该归档的解压。

`test-control-download.py` 使用隔离网络请求测试取消、重试、长度和摘要，`test-annibale-bootstrap.py` 支持通过 `ANNIBALE_BOOTSTRAP_INPUTS` 从本地加载 Procursus 和 Sileo 发行包。`ANNIBALE_IRISIN_INPUTS` 指向两份 Irisin 发行包所在的目录。`test-annibale-safemode.py` 用临时目录验证服务的安装请求、启停、配置保留、异常恢复和清除。

## 3. 独立插件注入开关（`插件注入`）与 ElleKit 兼容性

插件注入风险高于命令行包管理，必须作为独立开关 `tweaks_enabled`（默认 `0`）位于无根越狱分组内，仅在 `jb_enabled=1` 且已安装 `ElleKit` 时允许打开，并要求二次确认。

### 3.1 与 `kern.exec_inject` 及 `libannibale-tweaks.dylib` 的协同架构

核对 `hackios-xnu-kernel/xnu26/patches/09-bsd%kern%kern_exec.c.patch`（第 286～355 行）与 `hackios-xnu-userland/userland/src/inject/inject_tweaks.c` 可知，K90 已具备两条原生底座：

- **内核多库组合注入**：`kern.exec_inject`（上限 4094 字节，`CTLFLAG_RW`）允许按分号声明多组 `"LIBRARY NAME..."`，同一进程命中多组时由内核自动拼接为冒号分隔的 `DYLD_INSERT_LIBRARIES=libA:libB`，与现有 `libannibale-sb26.dylib`、`libannibale-app.dylib`、`libannibale-mescal.dylib`、`libannibale-media.dylib`、`libannibale-vt.dylib` 并存。
- **自有受控加载器 + ElleKit 挂钩引擎**：`inject_tweaks.c` 注释记录上游 `ellekit/libinjector.dylib` 在 HackiOS 上静默失效，而项目自研的 `libannibale-tweaks.dylib` 已完整解析 `/var/jb/usr/lib/TweakInject/*.plist` 与 `/var/jb/Library/MobileSubstrate/DynamicLibraries/*.plist` 的 `Filter`（`Bundles`、`Executables`、`Classes` 与 `Mode=Any`）并打印逐条加载日志。用户从上游安装的 `ElleKit` 提供 `/var/jb/usr/lib/libellekit.dylib`（及 `libsubstrate.dylib`、`libhooker.dylib`、`CydiaSubstrate.framework` 软链），承担实际的方法与函数挂钩工作。
- **不膨胀 `kern.exec_inject` 的按需挂载方式**：`etc/inject.conf` 不枚举第三方应用名，防止触及 4094 字节上限。实际加载由已注入 `SpringBoard` 的 `libannibale-sb26.dylib`、已注入普通应用的 `libannibale-app.dylib` 及设置进程规则在入口检查门控后按需 `dlopen("/annibale/lib/libannibale-tweaks.dylib")`，或由 `libannibale-tweaks.dylib` 构造函数第一时间核查两道本地状态门控：
  1. `/private/var/annibale-settings/tweaks.enabled` 存在且 `/private/var/jb/usr/lib/libellekit.dylib` 可读。
  2. 未处于安全模式（内核 `kern.bootargs` 不含 `annibale_safemode=1` 且 `/private/var/annibale-settings/safemode.active` 不存在）。

### 3.2 关键系统进程硬排除列表与 ARM64/ARM64e 边界

- **系统进程硬排除列表（Denylist）**：即使某第三方插件的 `.plist` 未写 `Filter` 或匹配了通用 `UIKit`/`NSObject`，`libannibale-tweaks.dylib` 也必须无条件跳过以下核心进程，防止插件破坏显示、输入、网络、存储或恢复通道：`launchd`、`xpcproxy`、`annibale-settingsd`、`trollstorehelper`、`AnnibaleControl`、`input26-service`、`orientd`、`annsh`、`backboardd`、`WindowServer`、`CommCenter`、`bluetoothd`、`wifid`、`securityd`、`containermanagerd`、`lsd`、`installd`、`mobileactivationd`、`sapd`。将 `AnnibaleControl` 列入硬排除列表可保证用户随时能打开「K90 控制」关闭插件注入。
- **ARM64 / ARM64e 与 iOS 26 ABI 兼容说明**：SM8750 硬件无苹果专有 PAC 指令，XNU 12377 以无硬件 PAC 模式兼容运行苹果系统 `arm64e` 二进制，Procursus 与 ElleKit 提供含 `arm64` 切片的通用或单架构库。部分面向旧版 iOS 15～18 的 SpringBoard 插件依赖已变更的私有类或实例变量偏移，或硬编码苹果 PAC 指针签名假设，容易导致 SpringBoard 闪退。第 4 节的崩溃循环自动安全模式须作为开放「插件注入」开关的前置门槛。

## 4. 崩溃循环自动安全模式与单次安全模式启动

为保证异常插件或实验性内核启动参数都具备一键自救路径，设计用户态崩溃熔断与引导层单次安全启动两层互补机制。

```mermaid
flowchart TD
    Boot["正常启动 / SpringBoard 启动"] --> CheckNVRAM{"kern.bootargs 含 annibale_safemode=1?"}
    CheckNVRAM -->|"是（单次安全模式）"| SafeBoot["跳过 NVRAM 自定义参数、/var/jb 与插件注入；清除 annibale-safemode 键"]
    CheckNVRAM -->|"否"| CheckFile{"存在 safemode.active?"}
    CheckFile -->|"是（崩溃自动安全模式）"| SafeSB["跳过全部用户插件；弹窗提示候选故障插件并提供 Sileo / 关闭入口"]
    CheckFile -->|"否"| LoadTweaks["写入 sb-tweak-boot.state（计数 +1）并逐条 dlopen 插件"]
    LoadTweaks --> Stable{"SpringBoard 连续存活 >= 20 秒?"}
    Stable -->|"是"| ClearCount["计数清零，保持正常运行"]
    Stable -->|"否（60 秒内异常退出 >= 2 次）"| Trip["写入 safemode.active（记录最后加载与候选插件列表）并触发通知"]
    Trip --> SafeSB
```

### 4.1 层一：SpringBoard 连续崩溃自动安全模式

- **状态文件与信号面包屑**：`libannibale-tweaks.dylib` 仅在注入 `SpringBoard` 且准备加载用户插件时，向 `/private/var/annibale-settings/sb-tweak-boot.state`（root 创建、mobile 可写或经 `annibale-settingsd` IPC 更新，推荐由 `annibale-settingsd` 经 UNIX 套接字原子维护以保 root 属主边界）记录本次启动时间戳、PID、连续崩溃计数，并在每次 `dlopen(tweak_dylib)` 前更新 `loading_tweak=<name>`。若在构造函数阶段触发崩溃，该字段可精确定位嫌疑 `.dylib`；若在桌面运行初期崩溃，则保留本轮已加载的完整插件清单作为候选。
- **触发阈值与自动清零**：`SpringBoard` 启动后存活满 20 秒（通过单次 `dispatch_after` 通知 `annibale-settingsd`）即把 `consecutive_crashes` 清零。若 60 秒窗口内 `SpringBoard` 在插件开启状态下连续异常退出 `>= 2` 次，守护进程立即写入 `/private/var/annibale-settings/safemode.active`（含触发时间、崩溃次数、嫌疑/已加载插件名列表）并发送 Darwin 通知 `com.annibale.safemode.triggered`。
- **安全模式界面与恢复动作**：下次 `SpringBoard` 拉起时检测到 `safemode.active`，跳过全部用户插件，保留 `libannibale-sb26.dylib` 原生桌面适配以维持屏幕与触摸可用，同时由系统弹窗（或状态提示）及「K90 控制」首页顶部橙色卡片告知已进入安全模式与嫌疑插件名，提供三个一键操作：「打开 Sileo 卸载插件」、「关闭插件注入」以及「退出安全模式并注销桌面（`respring`）」。全链路事件驱动，无后台周期轮询。

### 4.2 层二：单次安全模式启动（`以安全模式启动`）

- **单次启动请求**。`annibale-settingsd` 向 `IODeviceTree:/options` 写入 `annibale-safemode`。`1` 表示安全模式，`2` 额外请求保守图形模式。用户确认重启后，`xnuloader` 跳过 `annibale-boot-args`，在内核命令行追加 `annibale_safemode=1`，第二种模式再追加 `annibale_safe_gfx=1`。
- **请求清除**。XNU 12377 的 `IONVRAM.cpp` 中，普通删除键忽略删除结果，`syncInternal(true)` 受频率限制时仍可返回成功。单次请求改用 `IONVRAM-DELETEWRET-PROPERTY` 和 `IONVRAM-FORCESYNCNOW-PROPERTY`。启动参数读取失败时跳过设置重放，保留单次请求。退出桌面崩溃安全模式仅清理崩溃记录。
- **`annibale_safemode=1` 的全链路语义**：
  1. `xnuloader`：跳过 `annibale-boot-args` 中全部用户覆盖参数（恢复出厂内核参数）。
  2. `init` 与 `annibale-settingsd`：不重放 `settings.plist` 中的自定义运行时覆盖，不挂载 `/private/var/jb`，不拉起任何第三方 `/var/jb/Library/LaunchDaemons`，并清除 `annibale-safemode` 键。
  3. `libannibale-tweaks.dylib`：检测到 `annibale_safemode=1` 时跳过全部用户插件。
  4. 同时指定 `annibale_safemode=1` 和 `annibale_safe_gfx=1` 时，内核在初始化阶段将 `adreno8_governor`、`fb_still`、`fb_pcc` 和 `fb_framephase` 置零。运行时仍可由用户调节。

## 5. `iDroid` 设置项全量对照审计（针对 K90 裸机）

参照 [tiann/iDroid](https://github.com/tiann/iDroid) 的设置页分组（设备、显示与图形、导航与输入、应用与文件、硬件与权限、语言、反馈与诊断、关于与更新），逐项核对 K90 裸机架构下的归属与契约：

| `iDroid` 分类与设置项 | K90 当前状态 | `v0.3.6` 后建议 | K90 裸机契约与说明 |
|---|---|---|---|
| 安全模式重启 | 已实现单次启动请求与消费 | P1 真机复验 | 使用含 `9519c0dd` 的 loader 连续验证安全启动与正常启动 |
| 无根环境与插件管理 | 官方包下载、验证、受控发布、停用和清除 | P2、P3 | 设备隔离测试与实际系统注册的范围见 §7.2 |
| **设备**：切换系统（返回 Android） | 已预留 `ANNBNXT1` 设计 | **中优先级新增（阶段 P4）** | 待 [P20 关机与切系统设计](../analysis/2026-12-27-p20-shutdown-sidebutton-and-54-wakeups.md) `ANNBNXT1` 落地后接入一键确认重启至 Android |
| 设备标识 | 已实现只读查看 | P1 已核对 | 默认遮盖序列号中段，保留每机固定派生的标识 |
| **设备**：多系统切换 / 删除虚拟机 / Watch 充电器 / 下载并发连接数 | — | **不适用（N/A）** | K90 为裸机单 iOS 26.6.2 实例，无 Android 宿主机多系统虚拟化管理器 |
| **显示与图形**：灵动岛遮罩、性能悬浮窗、静止节能、帧时序、GPU 调频与目标 | **已在 `AnnibaleControl` 实现** | 保持 | 已有 `fb_island`、`fb_island_rect`、`fb_overlay`（0/1/2）、`fb_still`、`fb_frameinfo`、`adreno8_governor`、`gpu_target` |
| 原彩与夜览、帧时序、应用启动提速 | 运行时开关已接入设置目录 | P4 | `fb_pcc`、`fb_framephase`、`launch_boost` 均开放已实测的 `0/1`，开机默认关闭 |
| **显示与图形**：界面缩放 / 沉浸模式 / Vulkan 驱动切换 / 渲染画质降级 | — | **不适用（N/A）** | K90 走原生 `1206×2622` 120 Hz 直扫与单一 Mesa `ir3` 后端，无 Android 窗口缩放或 Turnip/PanVK 切换 |
| **导航与输入**：Touch ID 屏下 5 套样式、缩放、透明度与配色 | **已在 `AnnibaleControl` 实现** | 保持 | 经 `notifyd` `com.annibale.fod.style` 即时同步至 `inject_sb26_fod.c` |
| **导航与输入**：悬浮球 / 快捷动作 / 画中画 / Android 导航栏 / Mac 触摸板 | — | **不适用（N/A）** | iOS 原生手势与辅助触控已由系统提供，无 Android 宿主机叠加层 |
| **应用与文件**：内置控制应用自动安装、离线 IPA 静态预检 | **已实现（`tools/ipa-preflight.py` + `annibale_builtin_app`）** | **可选低优先级（阶段 P4）** | 机内已有 `TrollStore.app`；后续可按需在控制应用增加「本地 IPA 预检」只读核验入口，不重复造安装器 |
| **应用与文件**：剪贴板桥接 / 共享 Android 目录 / Mac DMG 提取 | 双系统文件交换见 [k90prep 设计](2026-12-27-k90prep-companion-and-dualboot-share.md) | **单列独立项** | 裸机无并发 Android 宿主，跨系统文件互通归入独立的 `darwin_share` + `NSFileProviderExtension` 规划 |
| **硬件与权限**：电源遥测、仅电池供电、手电限时、Wi-Fi 省电、NFC/IR/Touch ID 开关、天气本地签名 | **已在 `AnnibaleControl` 实现** | 保持 | 已覆盖 44 项运行时与白名单启动参数 |
| **硬件与权限**：Android 相机/麦克风/定位/电池优化/本地网络权限桥接 | — | **不适用（N/A）** | K90 硬件直接由 XNU 内核驱动接管，权限由 iOS 原生 TCC 管理 |
| **语言**：应用界面语言 / 客户机系统语言覆写 | — | **不适用（N/A）** | iOS 原生「设置 -> 通用 -> 语言与地区」已持久化生效，无需跨宿主语言同步 |
| **反馈与诊断**：一键导出脱敏诊断报告 | **已在 `AnnibaleControl` 实现（`UX-15`）** | 保持并增强 | 已支持 `EXPORT_DIAG`、隐私计数、全文预览、复制与系统分享表单 |
| 应用崩溃报告与网络自检 | 崩溃报告脱敏预览、网络与版本自检 | P1 | 网络自检查看本机链路、DNS 和固定上游的响应头。只在用户点按时联网 |
| 关于与更新 | 已显示系统、内核、应用版本和开源许可 | P1 | 手动读取项目最新发布标签，应用版本与固件标签分开展示 |

## 6. 安全、隐私与架构红线

- **严守权限最小化**：`AnnibaleControl.app`（UID 501）不直接修改 `/private/var/jb`、`/private/var/annibale-settings` 或 NVRAM；全部特权写入与安装由 `annibale-settingsd`（UID 0）经 `LOCAL_PEERCRED` 校验后执行，文件落盘一律使用 `O_CREAT | O_EXCL | O_NOFOLLOW`、`fsync()` 与 `lstat()` 防符号链接劫持。
- 解包只接受固定清单内的归档，核对展开路径、链接目标和父目录。进程间请求不接收任意路径、网址或命令。
- **隐私脱敏一致**：新增的崩溃报告预览与设备标识页面均复用 `annibale_diag_sanitize.inc` 的脱敏规则；序列号默认遮盖显示，分享与导出文本不携带设备序列号、ECID、UDID、MAC、内网 IP、Wi-Fi 名称或凭据。
- 网络自检、版本检查与诊断导出由用户主动触发。系统卷保持只读，插件默认关闭。

## 7. `v0.3.6` 后分阶段实施与验收计划

内核 `9519c0dd`、用户态 `c52e6a6` 已实现单次安全模式、崩溃计数、应用搜索、设备信息、崩溃预览及本地无根目录开关。以下按阶段列出完整验收条件。

| 阶段 | 交付内容 | 核心验收标准 |
|---|---|---|
| **P1：安全模式与诊断扩展** | CHRP NVRAM `annibale-safemode=1`（`loader_04b` + `annibale-settingsd` 消费清除）、「以安全模式启动」入口、SpringBoard 崩溃循环计数器骨架、「关于与开源许可」、「应用崩溃报告」脱敏预览、「网络连通性自检」与脱敏设备标识查看 | 宿主单测覆盖 `loader_04b` 跳过 `annibale-boot-args`、崩溃计数器 2 次熔断与 20 秒清零、崩溃摘要零隐私泄漏；K90 实机验证单次安全模式跳过实验参数且下次正常重启自动恢复 |
| **P2：可选无根环境（`/var/jb` + Sileo）** | `AnnibaleControl` 二次确认与下载进度页、`annibale-settingsd` SHA-256 校验与安全解压至 `/private/var/annibale-jb/procursus`、`pwd_mkdb` + TLS + 虚拟包修补、`trollstorehelper` 注册 `Sileo.app`、停用保留数据与彻底清除流程 | 核实 `/private/var` `MNT_NOSUID` 实机行为与 `giveMeRoot` 提权链路；K90 实机确认默认关闭零残留，开启后可安装并打开 Sileo、完成 `apt update` 与 CLI 包安装，关闭重启后 `/var/jb` 停用且原包数据不丢失 |
| **P3：独立插件注入与崩溃自动恢复** | 独立 `tweaks_enabled` 开关、`libannibale-tweaks.dylib` 门控与系统进程硬排除列表、崩溃面包屑定位、安全模式恢复弹窗与 `AnnibaleControl` 提示卡、`ElleKit` + `PreferenceLoader` 联调 | 宿主单测验证硬排除列表拦截通配 `.plist` 与 `AnnibaleControl` 自豁免；K90 实机用故意崩溃测试 `.dylib` 验证 2 次崩溃自动切入安全模式、桌面可恢复、可打开 Sileo 或一键关闭注入并恢复正常 |
| **P4：硬件能力与生态控制收口** | 接入已真机验证的 `fb_pcc`、`fb_framephase`、`launch_boost`、一键重启至 Android（`ANNBNXT1`）及可选本机 IPA 只读预检入口 | 仅开放已在 K90 通过硬件验证且登记于 `docs/contracts/numbers.toml` 的开关，保持全部设置可一键恢复出厂默认 |

### 7.1 2026-12-27 设备与宿主验证范围

W6E-2 从原驻留 `v0.3.6` loader 启动 23G90 内存载荷，应用自动更新一次成功。首页显示 44 项设置，搜索 `Fb` 得到 15 项，中文完整，点击第一项进入性能悬浮窗。关于页默认遮盖序列号。安装日志见本地 `docs/progress/evidence/k90auto/reuse-w6e-safe/run/s050.log` 第 23165 行，界面记录见 `docs/analysis/local/w6e-safe/`。

当时 Wi-Fi 已连接，DNS 解析成功，Procursus 可达，GitHub 项目、发布标签和 Sileo 的 GitHub 地址超时。备用下载来源和重试条件已通过宿主测试。

本次临时引导后进入了对侧 Android，已恢复原槽。随后的常规重启中，安全模式测试键和自定义参数键均读回为空，见本地 `docs/analysis/local/w6g-ns/progress.log`。使用新版 loader 验证一次安全启动后再正常重启的流程仍待完成，详见[引导记录](../analysis/annibale-uefi-build.md#6-w6e-2-临时引导后进入-android2026-12-27)。

W10-3 自动升级到 K90 控制 1.1（2）。「液态玻璃」使用新增样式 4，预览与锁屏指示器共用绘制代码，保留原有 0～3 的选择。真机从白色玻璃环切到新样式再恢复，大小、不透明度、颜色均未变化。恢复后的设置文件与测试前逐字节相同。局部预览见本地 `docs/analysis/local/w10-glass/` 的 `ring.png`、`glass.png` 和 `restored.png`。按压和五种配色的像素一致性由[宿主回归](../../hackios-xnu-userland/tools/tests/test-sb26-fod-styles.py)检查。

W12-1 从 1.1（2）自动升级到 1.2（3），一次成功。升级前已使用样式 4、纯白、大小及不透明度 100%，升级后配置文件逐字节一致。缺省和重置使用样式 4，保留旧编号的测试见[设置回归](../../hackios-xnu-userland/tools/tests/test-annibale-settings.py)。

### 7.2 2026-12-27 归档验证与设备目录保护

W6E-1 在 K90 上运行 `TestRealDistribution`，使用与上游清单一致的两个文件。临时目录内完成校验、解压、包数据库整理、生成 IPA、注册失败后的清理和再次导入，耗时 13.82 秒。账户数据库生成和应用注册使用测试替身。记录见本地 `docs/analysis/local/w6e-qmux/test-import.log`。

K90 上的 `/private/var/jb` 是非空实体目录，顶层只有 `usr`、`etc` 和 `var`。抽查六处共 24 项，至少 18 项为非目录条目。其中 22 项的名称和类型与 [2026-11-23 临时调试工具清单](../progress/2026-11-23-ssh-over-wifi.md)相符，另两项来源未明。未发现可识别的包数据库、Sileo 或该路径下的挂载点。只读统计见本地 `docs/analysis/local/w12-directory/`，未读取文件内容，无法据此确认创建者。

[目录检查](../../hackios-xnu-userland/userland/src/apps/annibale_directory.inc)只在用户明确确认安装后尝试用 `rmdir` 移除受信任的空目录。含扩展属性的目录仍按已有内容保护。符合旧布局且无包管理记录的目录可由用户单独确认备份。服务在同一卷上以排他方式重命名，记录目录的 inode，备份与软件包目录相互独立。恢复时再次检查标记、原位置和安装状态。已有链接、未知布局、挂载点或权限不符时保留原状。

真机界面同时显示「目录已占用」和「备份旧目录」，见本地 `docs/analysis/local/w12-control/directory.json`。未点击确认，原目录保持不变。备份、恢复、目标已占用及清除后保留备份均用宿主临时目录验证。正式安装、打开 Sileo、更新软件源和安装普通包仍需独立的空前缀。

普通构建即使发现本地旧版软件包目录，也不将其复制进镜像。只有显式选用 `jobs/rc.jobs.sileo` 且有对应输入时，完整构建才带入这棵目录树。完整构建仅复用上次成功生成的普通镜像，专用任务或构建失败后会重新生成。启动时遇到已有目录、文件、符号链接或无法确认入口为空时，保留原内容。旧版临时卷挂载或链接失败即停止处理该目录。

新导入器在写入文件前创建版本标记，临时 IPA 也放在本次导入目录内。清理中断安装前核对目录与标记的归属、权限和版本，遇到同名的外部文件或未识别链接时保留。宿主回归覆盖[镜像选择与挂载](../../hackios-xnu-userland/tools/tests/test-init-data-mount.py)、[目录清理](../../hackios-xnu-userland/userland/src/bootstrap/install_test.go)和[启动时的链接检查](../../hackios-xnu-userland/tools/tests/test-annibale-safemode.py)。这些检查未对真机原有目录执行安装或卸载。

### 7.3 iAuth 兼容性评估

[iAuth 0.6.0](https://iauth.cc/zh/) 的适用环境是高于 0.12.0 版本的 iDroid 与 iPhone 版 iOS 27.2.1。K90 使用 XNU 12377 与 iOS 26.6.2，缺少前述 Android 宿主。上游在小米 17 上的验收只覆盖其列出的环境。

| 检查项 | K90 集成判断 |
|---|---|
| 安装与依赖 | [安装说明](https://iauth.cc/zh/install/)要求包环境和运行时插件都已开启。[冲突说明](https://iauth.cc/zh/troubleshooting/#ellekit)记录同 ElleKit 的文件冲突。保留两个独立开关，软件包安装状态与插件可用状态分别显示。 |
| 登录与退出 | [登录说明](https://iauth.cc/zh/sign-in/)提示可能出现陌生 Mac 登录提醒。[退出故障](https://iauth.cc/zh/troubleshooting/#sign-out)与宿主上报的联网状态有关。兼容性验收须包含离线、取消、重启、退出与本地账户数据清理。 |
| 功能范围 | 设备登录、iCloud 同步、商店下载及已购应用运行分别验收。上游说明仍将第三方应用的「通过 Apple 登录」、Apple Music 和 iCloud 云盘列为不可用。 |
| 发布与隐私 | 上游项目标注 [GPL-3.0](https://github.com/tiann/iauth/blob/main/LICENSE)。本次只核对公开文档，固件未捆绑该组件。K90 控制不采集账户凭据，测试中未登录真实账户。 |

用户入口见[K90 控制使用指南](../k90-control.md#4-apple-账户icloud-与-app-store)。无根环境由 [#74](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/74) 跟踪，账户组件的兼容性需求记录在 [#46](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/46#issuecomment-8115655088)。

2026-12-29 已确定以独立 GPL-3.0-or-later 包移植 iAuth 用户态组件并接入 K90 控制，见 [K90 的 iAuth 方案移植与 Apple 账户、App Store 接入设计](2026-12-29-iauth-k90-port-design.md)。

### 7.4 iDroid 包管理更新对照（2026-12-29）

[iDroid v0.12.0 的 Android 设置页](https://github.com/tiann/iDroid/blob/v0.12.0/app/src/dev/idroid/panel/SettingsActivity.java#L1496-L1497)依次下载 Procursus 和 Sileo 2.5.1。[两份文件的主地址、长度和 SHA-256](https://github.com/tiann/iDroid/blob/v0.12.0/tools/fwprep/sileo.go#L43-L56) 与 K90 一致。K90 另有第 2.2 节所述的 Sileo 备用地址。

[v0.13.0 的 iPhone 安装入口](https://github.com/tiann/iDroid/blob/v0.13.0/app/src/dev/idroid/panel/SettingsActivity.java#L1677-L1745)默认选择 RootHide 并勾选 OwnGoal。用户仍可选择 Rootless，界面会提示新版 iOS 的兼容性风险。Android 设置页将安装请求交给 iOS 内的服务处理。

安装服务查询 [Irisin 的 GitHub 最新发布信息](https://github.com/tiann/iDroid/blob/v0.13.0/guest/daemon/Daemon/Bootstrap/GuestIrisinInstaller+Release.swift#L42-L63)，按布局选择软件包并校验 SHA-256。勾选 OwnGoal 时，服务还会安装 [`owngoal-bootstrap-vphone`](https://github.com/tiann/iDroid/blob/v0.13.0/guest/daemon/Daemon/Bootstrap/GuestIrisinInstaller+InitialPackages.swift#L9-L11)。主分支 `adfd4294` 沿用这条流程。

K90 的安装和卸载依赖第 2.1 节的持久化目录。iDroid 在[清理 Rootless 环境](https://github.com/tiann/iDroid/blob/v0.13.0/guest/daemon/Daemon/Bootstrap/Rootless/GuestIrisinInstaller+Rootless.swift#L8-L27)时只接受指向 `/private/preboot/` 下的 `/var/jb` 链接。两者的目录规则不同。采用 Irisin 前需明确旧环境的识别、保留与卸载方式，并重新验证第 7 节的包管理验收项。

v0.13.0 之后，旧导入工具修正了[跨段沿用包名](https://github.com/tiann/iDroid/commit/a38266ef)和[硬链接复制时的权限](https://github.com/tiann/iDroid/commit/bf755ec8)。K90 的 [metadata.go](../../hackios-xnu-userland/userland/src/bootstrap/metadata.go) 按包名字段拆分记录，[archive.go](../../hackios-xnu-userland/userland/src/bootstrap/archive.go) 拒绝硬链接条目，两项修复都没有对应的执行路径。

### 7.5 Irisin 安装方案与验收条件

首次安装页列出 Irisin 版本、两种布局和 OwnGoal 选项。新装时选择一种布局。默认选中 RootHide，明确需要 Rootless 软件包时可改选 Rootless。沿用 iDroid 的 OwnGoal 基础包选项，默认勾选。确认页列出所选布局、软件来源、版本、许可、Irisin 下载量与空间需求，另行提示基础包及依赖会增加用量。

| 设备状态 | 预期行为 |
|---|---|
| 首次安装 | 选择布局后显示匹配的安装包。切换布局时更新包信息，返回上一步时保留选择。 |
| 已安装 Sileo 或 Irisin | 显示现有管理器和布局。停用后再次开启时复用原环境，保留软件包、软件源和配置。 |
| 已有目录与安装记录不符 | 停止安装，保留原目录，按第 7.2 节处理。 |
| 变更布局 | 先提示备份范围及清除影响。只有用户单独确认清除且原环境已清理，才重新开放布局选择。 |

2026-12-29 在宿主上核对 [Irisin v5.2.2](https://github.com/Lakr233/Irisin/releases/tag/v5.2.2) 的两个发行包。RootHide 对应 `iphoneos-arm64e`（5,048,612 字节），Rootless 对应 `iphoneos-arm64`（5,046,132 字节）。两个文件的长度和 SHA-256 均与发布信息一致，包名均为 `wiki.qaq.irisin`。两者声明的最低固件版本均为 15.0。

上线前，两种布局都要在 K90 上验证首次安装、打开 Irisin、软件源刷新、普通包安装与卸载、重启、停用和清除。分别检查勾选和跳过 OwnGoal 的结果。核对 OpenSSH 等可选服务首次安装后的运行状态，按现有规则保持默认关闭。另用已有 Sileo 环境验证升级后仍能打开原应用，停用和重新启用后保留原配置。第 7.2 节的临时目录测试只覆盖原有导入器。

### 7.6 2026-12-29 安装页验证与服务依赖

[原生设置页](../../hackios-xnu-userland/userland/src/apps/control_app_irisin.inc)在 iOS 27 模拟器的独立测试应用中验证了默认选择、切换布局、兼容性提示和 OwnGoal 选择保留。两个安装包由宿主执行实际下载代码，校验后与第 7.5 节的发行包逐字节相同。控制应用的 arm64e 构建、签名和 IPA 检查通过。界面与打包记录见本地 `docs/analysis/local/irisin-20261229/`。

控制应用随固件携带[固定版本清单](../../hackios-xnu-userland/userland/src/bootstrap/irisin.json)。[下载回归](../../hackios-xnu-userland/tools/tests/test-control-download.py)覆盖两种布局的独立选包、重定向、校验失败、取消、超时与已验证文件复用。控制应用 1.3 在安装服务声明支持 Irisin 且未安装其他环境时打开布局选择页。控制应用和安装程序各自核对文件大小与摘要。

两个发行包的 `wiki.qaq.irisind.plist` 都声明了 Mach 服务 `wiki.qaq.irisin.service`。[K90 的可选服务管理器](../../hackios-xnu-userland/userland/src/apps/annibale_jb_daemons.h)只负责启动和停止进程。iOS 26 启动时从[构建生成的缓存](../../hackios-xnu-userland/userland/mkcache.py)读取服务声明。完整构建和临时载荷都将 [Irisin 按需任务](../../hackios-xnu-userland/userland/wiki.qaq.irisind.plist) 写入缓存。启动程序核对受管目录、工具摘要、环境状态和安全模式，满足条件时才启动服务。停用时先撤销启用状态，再停止服务。

[OwnGoal 软件包索引](https://apt.owngoal.dev/Packages)中的 `owngoal-bootstrap-vphone` 1.2.0 在两个 iPhone 架构上都依赖 `openssh-server` 和 `owngoal-essential-apps`。后者 1.0.1 还会引入 Fila、iGhostVT、Xrash 和 Inspector。仅凭依赖清单无法判断安装后哪些服务会启动。

### 7.7 Sileo 安装与全部更新（2026-12-29）

[Sileo 2.5.1 的下载器](https://github.com/Sileo/Sileo/blob/2.5.1/Sileo/Backend/Download%20Manager/DownloadManager.swift#L379-L390)校验软件包后调用[文件移动函数](https://github.com/Sileo/Sileo/blob/2.5.1/Sileo/Backend/Root%20Wrapper/RootWrapper.swift#L298-L308)，后者忽略了移动和权限设置的返回值。[命令路径](https://github.com/Sileo/Sileo/blob/2.5.1/Sileo/Backend/Root%20Wrapper/CommandPaths.swift#L26-L74)按系统识别结果选择。识别为其他系统时，文件移动使用 `/bin/mv`，APT 则从 `/var/jb/usr/bin` 启动。APT 收到 `--no-download` 时要求所需归档已在缓存内。

原日常启动卷缺少 `/jb-bin`。真机在两个索引下都能解析 ElleKit 1.2，缓存中没有对应文件，禁止再次下载后退出 100。修订后的启动卷通过原有只读联合挂载提供六个命令链接。只有受管的 Sileo 环境启用时，链接才经 `sileo-bin` 指向受管目录的 `usr/bin`。初始读数和后续实测保存在本地 `docs/analysis/local/irisin-20261229/device-sileo/`。

真机安装的 `shell-cmds` 版本为 309，Procursus 1900 的优先级为 1001，模拟升级会降到 278-2。用原归档中的公钥核验 3000 的 InRelease 和索引摘要后，3000 也只列出 278-2。保留 Procursus 1900。软件源和公钥见第 7.9 节。

### 7.8 K90 临时启动验证（2026-12-29）

`iris-a-1229r1` 在 iOS 26.6.2 上临时启动。内核、辅助盘和启动卷 SHA-256 前缀分别为 `eadf309ad464`、`3eff1ea6cc18` 和 `ebf7bf5821e7`。K90 控制自动更新至 1.3（4）。原有 70 个软件包的清单、包数据库、软件源和偏好文件摘要与重启前一致。从无根环境页点「打开 Sileo」进入首页，见本轮 `run/ui-sileo-existing.png` 和 `run/ui-sileo-launch.png`。记录位于第 7.7 节的本地目录。

| 验证项 | 结果 | 记录 |
|---|---|---|
| Sileo 命令 | 原系统缺少六条命令。重启后六条路径均指向属主为 root、权限为 0755 的程序，`/bin/mv --version` 返回 GNU coreutils 9.5。 | `pre-02-bin.log`、`post-sileobin.log`、`sileo-testmv.log` |
| ElleKit 单包预检 | 仅使用临时缓存。空缓存时 `--no-download` 退出 100。按 Sileo 的顺序执行移动、设置属主和权限，331,444 字节的下载包摘要不变。普通索引与 Sileo 索引下的模拟安装均退出 0。 | `sileo-empty.log`、`sileo-verified.log`、`sileo-cached.log`、`sileo-normal-cached.log` |
| Sileo 更新预检 | 按签名索引核对三份归档，缓存名中的版本分隔符按 APT 规则编码。使用 `install --reinstall --no-download -s` 指定 debianutils 5.19、launchctl 1:1.2.0 和 uikittools 2.1.8，退出 0。普通索引需要更多归档，只有这三份时仍退出 100。 | `sileo-precise-upgrade.log`、`sileo-upgrade-normal.log` |
| Irisin 两种布局 | 两份真实发行包在真机临时目录完成校验、解压、IPA 构建和归属检查。注册与移除使用测试替身，真机保留原 Sileo。 | `iris-device-test.log` |
| 安装服务状态 | 启动初期首次查询退出 15。后续两次查询成功，均识别为启用的 Sileo，无目录冲突。首次失败的原因尚未确认。 | `post-status.log`、`post-status-2.log`、`iris-device-state2.log` |

本轮复测覆盖缓存交接与 APT 预检。未在 Sileo 界面提交安装或全部更新。Irisin 首次注册、实际服务请求、OwnGoal 依赖安装和清除仍需在空白环境验证。

### 7.9 Rootless 软件源与版本检查（2026-12-29）

[初始化程序](../../hackios-xnu-userland/userland/src/bootstrap/metadata.go)保留已有的同名源文件，缺少时写入下表对应的 Deb822 配置，以 `Signed-By` 为每个新增源指定独立公钥。Procursus、Havoc 和 Chariz 的公钥取自已核对 SHA-256 的 Procursus 1900 归档。ElleKit 使用 Procursus 发布的 `dhinakg-keyring` 2023.04.02 中的公钥。Irisin Rootless 初始化基础包时也使用 1900，RootHide 的软件源独立。

| 软件源 | 发行系列 | 已验证的发布文件 | 签名指纹 |
|---|---|---|---|
| [Procursus](https://apt.procurs.us/) | 1900 main | InRelease | `C59F3798A305ADD7E7E6C7256430292CF9551B0E` |
| [ElleKit](https://ellekit.space/) | ./ | InRelease | `71C9AF96CD2F3A8A837EFFBB015D4A9B1D4A2370` |
| [Havoc](https://havoc.app/) | ./ | Release、Release.gpg | `C101A4205F8616491D9B23BAB4532449E1E8AA68` |
| [Chariz](https://repo.chariz.com/) | ./ | Release、Release.gpg | `3D32F8ECD0930A1BC4F2A4A817C6BB3FC4114BDF` |

宿主独立验证了 Havoc 的 Packages 文件 SHA-256 和 Chariz 的 Packages 文件 SHA-512。公钥和源配置由[导入测试](../../hackios-xnu-userland/userland/src/bootstrap/install_test.go)核对。

### 7.10 K90 实装与彻底清除排查（2026-12-29）

在 K90 上通过 Sileo 实测完成了 `debianutils`（5.17-1 升至 5.19）、`launchctl`（1:1.1.1 升至 1:1.2.0）、`uikittools`（2.1.7 升至 2.1.8）升级，以及 `ellekit 1.2` 安装。全量 71 个软件包在 `dpkg/status` 中均为 `install ok installed`，`shell-cmds` 保持 309 未降级，`libellekit.dylib`（762,656 字节）已就位。

安装 `ellekit 1.2` 时，界面出现错误提示但仍报告安装成功。核对 `CrashReporter` 与 `ellekit.postinst` 确认：该脚本未设置 `set -e`，在未识别的越狱环境下会执行上游 `/var/jb/usr/libexec/ellekit/loader`。该程序在 Swift `main` 中触发 `SIGTRAP` 断言（`loader-2026-12-29-014721.ips`），错误行输出到终端后脚本继续执行 `finish usreboot` 并以 0 退出。K90 通过固件内的 `libannibale-tweaks.dylib` 加载 `libellekit.dylib`，不依赖 `ellekit/loader`。

随后停用无根环境并执行「彻底清除」时，界面提示清除未完成。真机复测 `/annibale/bin/trollstorehelper remove org.coolstar.SileoStore` 返回 1，日志为注销失败。根因是 `uikittools` 升级时触发 `uicache -a`，将 LaunchServices 中 `org.coolstar.SileoStore` 的已注册路径改写为 `/private/var/annibale-jb/procursus/Applications/Sileo.app`；`TrollStore` 的 `immutableAppBundleIdentifiers()` 仅排除了 `/private/var/containers` 前缀，误将 `/var/containers/` 及受管无根目录下的应用判为不可变系统应用而拒绝注销。

修复 `TrollStore` 的路径前缀判断，统一识别 `/[private/]var/containers/` 与 `/[private/]var/annibale-jb/`、`/var/jb/` 下的应用，并在卸载时先注销 LaunchServices 当前记录的 `bundleURL`。在 K90 实测新版 `trollstorehelper remove org.coolstar.SileoStore` 退出 0 并移除应用容器，随后执行 `WIPE_JB` 返回 `OK wiped=1`（耗时 8.75 秒），`jb_present=0`、`jb_conflict=0`，原有 `previous` 备份目录保留完整。

### 7.11 RootHide 原生契约适配与 OwnGoal 真机验收（2026-12-29）

在 `v0.3.10` 的 K90 上实测 Irisin RootHide 安装 OwnGoal 基础包时，第 58 步 `openssh-server.extrainst_` 执行 `dash` 因找不到 `@loader_path/.jbroot/usr/lib/libiosexec.1.dylib` 中止（退出码 134）。反编译真机 `roothideinit.dylib` 与 `irisin-install` 确认上游 RootHide 存在两项目录契约：`roothideinit.dylib` 构造函数断言根目录名为 `.jbroot-<16HEX>`（末字节为前 7 字节异或且非零）并将 `___roothideinit_JBROOT` 拼为 `/var/containers/Bundle/Application/.jbroot-<16HEX>`；`irisin-install` 仅在路径含 `.jbroot-` 或 `rootfs == "/rootfs"` 时按 RootHide 模式运行。

按上游契约重构 RootHide 安装与管理路径：`annibale-bootstrap`（新增 `roothide.go`）与 `annibale-settingsd`（新增 `annibale_roothide.inc`）将 RootHide 安装至 `/private/var/containers/Bundle/Application/.jbroot-<16HEX>` 并以 `.annibale-bootstrap`（`3\n`）标定归属，补齐标准及嵌套 Mach-O 目录的 `.jbroot` 符号链接、`rootfs -> /`、`dev -> /dev`、`var/tmp -> ../tmp`、`/etc/{passwd,group,master.passwd}`、`pwd_mkdb` 账户库与 `ssh-keygen -A` 主机密钥，`WIPE_JB` 仅删除受管目录并兼容清除旧版 `procursus` 残留。

K90 首次全量配置时，80 个包全部解包通过，但在第 85 步 `wiki.qaq.fila.postinst` 调用 `icli svc load` 报 `launchd status 154 (Requestor is not a platform binary)`。检查 `com.icli.icli 1.2.1` 签名确认 `ldid` 生成的 `CodeDirectory` 未置 `CS_ADHOC`（`flags=0x0`）且路径位于 `/private/var/containers/Bundle/Application/.jbroot-<16HEX>/` 下，被内核 `kern_minimac.c` 排除在平台二进制之外。

修正 `kern_minimac.c` 对 `.jbroot-<16HEX>` 路径及声明 `platform-application` 的 `ldid` 程序的判定后，K90 实测完成 `INSTALL_IRISIN_ROOTHIDE`、`INSTALL_OWNGOAL`（95/95 步、`irisin-install exit 0`）、`id root`/`id mobile`、`jbroot`/`jbrand`、`sudo -V`、账户库与 SSH 主机密钥检查以及完整 90 包环境的 `WIPE_JB`（`OK wiped=1`，25.3 秒，无残留 `.jbroot-*` 且同级 UUID 容器完好）。

### 7.12 Rootless OwnGoal 首次安装耗时与无进度提示（2026-12-29）

2026-12-29 首次在空白 K90 Rootless 环境实测 Irisin 安装 OwnGoal 基础包。22:26:19 `annibale-settingsd` 拉起 `annibale-bootstrap owngoal`，随后 `irisin-cli` 启动；22:28:45 `irisind`/`irisin-install` 开始 88 个包的事务，22:29:05 进入 Bootstrap Install 放置阶段，22:31:05 开始 176 步 unpack/configure，22:35:29 `irisin-install exit 0`，总耗时约 9 分 10 秒。慢点在逐文件解包（`vim` 约 31 秒、`git` 约 10 秒、`zsh` 约 26 秒），日志持续推进，未出现源或网络错误。RootHide 的 OwnGoal 全流程已在 v0.3.11 验收，本次补齐 Rootless 空白环境的结果：安装成功。

用户可见的问题是控制页在整段安装期间只有静态文案「正在安装 OwnGoal 基础包…」，没有进度、步骤或已用时；状态区在完成前仍显示「无根环境 未安装」，容易让人误判为卡死并触发重试。详细进度只写入设备上的 `/private/var/annibale-jb/procursus/var/log/irisin-install.log`，控制应用和主机无法直接看到。

同时记录一个超时风险：`annibale-bootstrap` 的 `invoke()` 对 `irisin-cli` 使用 15 分钟 `exec.CommandContext` 超时，本次剩余余量约 5 分 50 秒；超时只终止直接子进程 `irisin-cli`，已独立运行的 `irisind`/`irisin-install` 仍可能继续执行并把事务做完，设置服务却会返回 `ERR 5 owngoal_failed`，界面显示失败并可能诱导用户重试。

改进方向是为安装动作提供进度或已用时状态、完成前正确展示进行中，并处理超时后的存活事务及子进程退出；相关跟进登记在[系统待办 S41](../backlog/system.md)。控制页已在本次改动中实现 `GET_JB_PROGRESS` 轮询和已用时显示，超时误报仍待处理。

### 7.13 iAuth K90 真机验收阶段结果与启动时序修复（2026-12-29）

使用现有内核 `12377-roothide29`、新 `root.apfs`（38,907,904 B，初版 SHA-256 `5f2283bc…`）和现有 `flashboot.apfs` 临时启动 K90，不刷写分区、不改 `darwin_var`。新控制 App 可见「Apple 账户与 App Store」页面并显示 Rootless 已就绪、插件注入已关闭、ElleKit 未安装；从 GitHub Release 下载 `com.annibale.appleauth_0.7.0-k90.1_iphoneos-arm64.deb`（2,438,564 B，SHA-256 `974fb79f…`），校验后安装成功，版本文件为 `0.7.0-k90.1`。

三个后台服务经控制页启用后分别监听 6969、19836、6968；`nacd` 完成 `AppleAccount_26A434` 拉取与校验（4,771,992 B，SHA-256 `3ce4f8ab…`）。安装 ElleKit 1.2 并开启插件注入后重启同一新载荷，三个服务自动运行；`fairplayd` 被 kill 后由 `annibale-settingsd` 约 1 秒自动重启，验证了 KeepAlive 监督路径。

重启后的 `auth-compat.log` 只出现 weatherd、ind、Preferences 三个进程，maps 核对确认 akd、accountsd、installd、mobileactivationd 等早期启动的认证与商店守护进程没有加载 `libannibale-tweaks.dylib`、`libellekit.dylib` 与 `AuthCompat.dylib`。根因是 `tools/k90auto/package.py` 打包时重建 `etc/inject.conf`，原实现没有写入 `libannibale-tweaks.dylib` 的固定守护进程 clause；`annibale-settingsd` 启动后动态写 `kern.exec_inject` 晚于这些守护进程的 exec。

已将注入配置抽到 `tools/k90auto/package_inject.py` 并在 `package.py` 生成的 `etc/inject.conf` 中加入 19 个固定目标（akd accountsd appleaccountd cdpd cloudd apsd ind identityservicesd familycircled mobileactivationd appstored installd amsaccountsd itunesstored amsengagementd storekitd jetpackassetd weatherd WeatherWidget），重打包的 `root.apfs` 为 38,907,904 B、SHA-256 `bb0a1737…`；`test-package-control.py` 通过。

修复后的 iauth3 载荷（`root.apfs` `bb0a1737…`）随后在真机启动。`auth-compat.log` 显示 akd、accountsd、appleaccountd、cdpd、cloudd、apsd、identityservicesd、mobileactivationd、installd、appstored、storekitd、amsaccountsd、amsengagementd、jetpackassetd、itunesstored 等已加载 `libannibale-tweaks.dylib`、`libellekit.dylib`、`AuthCompat.dylib` 并安装 hook；`mobileactivationd` 加载 2 个 MAD hook。设置中的 Apple 账户与 App Store 登录均已成功。原始日志在本地 `docs/progress/evidence/k90auto/kernel-12377-roothide29-iauth3/`。

随后自然重启出现 iCloud 要求重新登录。启动计时显示早期文件 I/O 使 `annibale-settingsd` 的 `ann_jb_reconcile_boot()` 耗时约 68 秒、`ann_jbd_boot_start()` 约 10 秒，`anisetted`/`nacd` 在开机约 85–100 秒后才就绪；早期认证守护进程的 anisette 请求全部失败，`accountsd` 的 `renewCredentials` 返回 `res=1`（被拒绝）。修复采用 `AuthCompat 0.7.0-k90.2`：对已启用的 `anisetted`/`nacd`，开机 240 秒内连接被拒时每 250 ms 重试、最长等待 150 秒；同时将 `ann_jbd_boot_start()` 提前到设置应用前。修复后的自然启动中，提前启动的守护进程等待本地端口就绪后继续，`anisette HTTP ... failed` 计数为 0；因旧会话已被拒绝，仍需在手机登录一次，后续重启的登录保持待复验。
