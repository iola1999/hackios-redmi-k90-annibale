# 「K90 控制」可选无根越狱、插件注入与设置扩展设计（v0.3.6 后规划，2026-12-27）

本文档评估 `v0.3.6` 发布后在 `AnnibaleControl.app`（「K90 控制」）与 `annibale-settingsd` 中引入可选无根越狱环境（`/var/jb` + Procursus + Sileo）、独立插件注入开关（`ElleKit` 兼容）、崩溃循环自动安全模式、单次安全模式启动及参考 [tiann/iDroid](https://github.com/tiann/iDroid) 整理的设置项扩展方案。本文档仅做方案评估与契约设计，全部代码实现排在 `v0.3.6` 发布之后，不进入 `v0.3.6` 交付范围。

## 1. 当前基线与合规边界

截至 `v0.3.6` 准备基线，K90 已具备机内控制应用、特权守护进程、持久化数据卷与 NVRAM 启动参数合并能力，详细契约见[K90 原生 iOS 系统控制与持久化设置 App 技术设计](2026-12-27-ios-control-app-design.md)。

- **现有基线**：`AnnibaleControl.app` 打包为 `/annibale/share/AnnibaleControl.ipa` 并由 `annibale-settingsd` 首次开机经 `trollstorehelper` 自动安装；配置落盘于 `/private/var/annibale-settings/settings.plist`，12 项白名单启动参数经 `IODTNVRAM` `annibale-boot-args` 与 `xnuloader` `loader_04b_nvram_bootargs.inc` 跨重启生效；已具备一键导出脱敏诊断报告（`EXPORT_DIAG`）与静态 IPA 预检（`tools/ipa-preflight.py`）。
- **零第三方二进制入仓原则**：HackiOS 仓库与 GitHub Release 发布包不打包、不分发 Procursus、`dpkg`/`apt`、Sileo 或 ElleKit 的任何二进制与安装包。用户显式开启对应开关后，由设备端直接从上游项目源（`apt.procurs.us`、`github.com/Sileo`、`ellekit.space`）按需下载，界面弹窗明确列出上游来源、各自开源许可与所需存储空间。下游解耦外置扩展包（如[FairPlay 与 App Store 解耦外置无根扩展包参考架构](../analysis/2026-11-27-fairplay-appstore-feasibility.md#4-解耦外置无根扩展包参考架构2026-12-27)）也以此分层边界为前提，始终与基础系统仓库隔离。
- **默认关闭与无损停用**：无根越狱环境与插件注入两项开关默认均为关闭，且彼此解耦；普通用户未开启时，系统启动路径、内存占用、注入列表与安全边界与出厂固件完全一致。

## 2. 可选无根越狱环境（`/var/jb` + Procursus + Sileo）架构

早期实验脚本（`hackios-xnu-userland/tools/mk-jb.sh`）与挂载逻辑（`userland/src/boot/init_mount.inc`）是在 `/private/var` 仍为易失 `ramfs` 的阶段编写的，需要把只读 `/jb` 符号链接嫁接到 `/private/preboot/jb-rw/procursus`。K90 当前已由 UFS `darwin_var`（`/dev/disk1s2`）提供支持 S35 写时复制的可写 APFS `/private/var`，无根前缀可以直接持久化落盘。

### 2.1 存储布局与激活切换

- **持久化目录**：所有无根引导包、包管理数据库与用户安装的命令行工具存放在 `/private/var/annibale-jb/procursus`（真实 APFS 目录树，跨重启与固件升级保留，不使用符号链接嫁接）。
- **受控开关链接**：`/private/var/jb`（即 `/var/jb`）由 `init` 与 `annibale-settingsd` 维护。开启（`jb_enabled=1`）且未进入安全模式时，建立符号链接 `/private/var/jb -> /private/var/annibale-jb/procursus`；关闭（`jb_enabled=0`）时，启动阶段移除 `/private/var/jb` 符号链接，停止加载 `/var/jb` 下的服务与插件，同时完整保留 `/private/var/annibale-jb/procursus` 中的用户包与配置。
- **彻底清除入口**：在确认弹窗下提供独立的「彻底清除越狱环境」动作，仅删除 `/private/var/annibale-jb`、移除 `/private/var/jb` 并经 `trollstorehelper remove` 卸载 Sileo，不影响系统数据、照片与普通已安装应用。

### 2.2 代码签名、AMFI 与 K90 实测适配点

对照 `hackios-xnu-kernel/xnu/files/bsd/kern/kern_minimac.c`、`tools/mk-jb.sh` 与 `userland/src/boot/init_mount.inc`，Procursus 与 Sileo 在 XNU 12377 上运行需满足六项具体契约：

| 适配项 | K90 实测依据 | 落地处理 |
|---|---|---|
| 代码签名与 AMFI | `kern_minimac.c` 的 `miniamfi_vnode_check_signature()` 放行 ad-hoc 签名并置 `CS_SIGNED \| CS_ENTITLEMENTS_VALIDATED`（容器外同时置 `CS_PLATFORM_BINARY`），`miniamfi_mark_entitlements_usable()` 置 `CS_DEBUGGED`，`0x5a` 返回 `0x1ff`、`0x60` 返回 `0x86` | Procursus 与 ElleKit 的 ad-hoc 签名 Mach-O 二进制可直接执行，无需修改内核签名放行策略；若遇到未签名的第三方工具，由安装流程按需补 ad-hoc 签名 |
| `Sileo.app` 注册 | `init_mount.inc` 第 406～408 行实测确认 iOS 26 LaunchServices 拒绝直接注册位于 `/private/var` 下的符号链接 `.app`（报 `Unable to register`） | 将解包得到的 `Sileo.app` 打包或直接经 `/annibale/bin/trollstorehelper install` 安装到 `MCMAppContainer`（`/private/var/containers/Bundle/Application/`），与 `AnnibaleControl.app` 走同一原生容器路径；用户通过 `dpkg` 安装到 `/var/jb/Applications/*.app` 的其他界面应用，需在阶段 2 实测是否通过 post-install 钩子转交 `trollstorehelper` 注册 |
| `giveMeRoot` 提权位 | `mk-jb.sh` 第 52～58 行记录 Sileo 调用包内 setuid-root 程序 `giveMeRoot`（`4755 root:wheel`）执行 `apt`/`dpkg` | `annibale-settingsd` 以 root 解包并保留 `giveMeRoot`、`login`、`su`、`sudo` 的 setuid 位；阶段 2 首轮实测须核对 `/private/var` 挂载标志是否含 `MNT_NOSUID`（若容器目录禁 setuid，则改由 `giveMeRoot` 包装器通过 `LOCAL_PEERCRED` 调用 `annibale-settingsd` 受限子命令） |
| `libiosexec` 用户库 | `init_mount.inc` 第 446～468 行记录 Procursus 工具链接 `libiosexec`，查询 `/var/jb/etc/pwd.db` 且不读 `/etc/passwd` | 引导初始化及每次重装后自动执行 `/var/jb/usr/sbin/pwd_mkdb -p /var/jb/etc/master.passwd`，并将 `/var/jb/var/mobile` 与 `/var/jb/var/lib/apt/sileolists` 属主设为 `501:501` |
| `apt` TLS 与虚拟包 | `mk-jb.sh` 第 121～188 行记录 Procursus `gnutls` 查询系统 `trustd` 失败，且 `shshd`/`libkrw0`/`libdimentio0` 缺少内核读写插件导致 `apt` 依赖断裂 | 自动写入 `/var/jb/etc/apt/apt.conf.d/10annibale.conf` 指向 `/var/jb/etc/ssl/certs/cacert.pem`，剔除 `shshd`/`libkrw0`/`libdimentio0`，并向 `dpkg/status` 注入 `firmware (= 26.6.2)` 与 `ellekit` 虚拟声明，同步整理 `/var/jb/Library/MobileSubstrate/DynamicLibraries -> /var/jb/usr/lib/TweakInject` 目录结构 |
| 第三方守护进程 | iOS 26 `launchd` 只读取 `/System/Library/xpc/launchd.plist` 缓存，不直接扫描 `/var/jb/Library/LaunchDaemons` | 不修改系统 `launchd.plist` 缓存；阶段 2 仅支持用户显式按需启用或白名单拉起 `/var/jb/Library/LaunchDaemons` 中的服务（如用户手动安装的 `sshd`），且安全模式下完全跳过 |

### 2.3 设备端下载、校验与安全解包流程

1. 用户在 `AnnibaleControl.app` 点击开启「无根越狱环境（Procursus + Sileo）」，弹出二次确认页，展示上游下载地址、许可协议说明与磁盘占用预估。
2. 确认后，`AnnibaleControl.app` 经 `NSURLSession` 将 Procursus bootstrap（`bootstrap-iphoneos-arm64.tar.zst`）、Sileo `.deb` 与基础依赖（`debianutils`、`ca-certificates`、`preferenceloader`）下载至 `/private/var/tmp/annibale-jb-stage/`，同时把下载进度回显到界面。
3. 下载完成后通知 `annibale-settingsd`（UID 0）校验每个归档的 SHA-256（对照内置版本清单或用户确认的上游 `Release`/`Packages` 校验和），采用与 `tools/ipa-preflight.py` 一致的归档安全规则（拒绝绝对路径、`..` 遍历、越界符号链接、非目录父节点及特殊设备节点）流式解压至 `/private/var/annibale-jb/procursus.new`，完成配置修补与 `pwd_mkdb` 后原子重命名为 `/private/var/annibale-jb/procursus`。
4. 写入 `/private/var/jb` 符号链接并调用 `trollstorehelper install` 注册 `Sileo.app`，完成后通知前端可立即打开 Sileo。下载或校验中途失败时自动清理 `.new` 暂存目录，不破坏现有系统状态。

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

- **方案 A（推荐）：CHRP NVRAM 专用键 `annibale-safemode=1`**。`AnnibaleControl.app` 经 `annibale-settingsd` 调用既有 `IORegistryEntrySetCFProperty(IODeviceTree:/options, "annibale-safemode", "1")` 与 `IONVRAM-SYNCNOW-PROPERTY` 落盘，随后由用户确认重启。`xnuloader` 的 `loader_04b_nvram_bootargs.inc` 在合并 `annibale-boot-args` 前先检查该键，命中时跳过全部 `annibale-boot-args`，改为向内核命令行追加 `annibale_safemode=1`（勾选安全图形模式时再追加 `annibale_safe_gfx=1`）。
- **方案 A 的消费清除与容错边界**：系统成功进入安全模式后，`annibale-settingsd` 在 `apply-boot` 阶段立即调用 `IONVRAM-DELETE-PROPERTY` 删除 `annibale-safemode` 并执行 `SYNCNOW`，下一次正常重启即自动恢复全部原设置。该方案复用已验证的 `IODTNVRAM` 通道，不新增分区偏移；若安全模式早期即启动失败，设备仍保持安全模式直至成功拉起。
- **方案 B（备选）：`darwin_nvram` 偏移 `0x6000` 独立 4 KiB 魔数块 `ANNSAFE1`**。沿用 `loader_04_fault_payload_nvram.inc` 中的 `ANNFAST1`（`0x4000`）及 [P20 方案 §5](../analysis/2026-12-27-p20-shutdown-sidebutton-and-54-wakeups.md#5-ios-内一键切换回-android-方案120-p3) 预留的 `ANNBNXT1`（`0x5000`）消费即清零模式，由 `xnuloader` 启动内核前清零。该方案需新增内核块写 `sysctl` 供用户态写入，且半途崩溃不会保持保护，综合上述两点优先采用方案 A，同时保留 `boot_defaults=0` 与 `annibale_nvram_args=0` 作为 Fastboot 兜底。
- **`annibale_safemode=1` 的全链路语义**：
  1. `xnuloader`：跳过 `annibale-boot-args` 中全部用户覆盖参数（恢复出厂内核参数）。
  2. `init` 与 `annibale-settingsd`：不重放 `settings.plist` 中的自定义运行时覆盖，不挂载 `/private/var/jb`，不拉起任何第三方 `/var/jb/Library/LaunchDaemons`，并清除 `annibale-safemode` 键。
  3. `libannibale-tweaks.dylib`：检测到 `annibale_safemode=1` 时跳过全部用户插件。
  4. 可选 `annibale_safe_gfx=1`：在内核侧将 `adreno8_governor=0`、`fb_still=0`、`fb_pcc=0`、`fb_framephase=0` 强制设为最保守基线，用于排查显示或图形驱动异常。

## 5. `iDroid` 设置项全量对照审计（针对 K90 裸机）

参照 [tiann/iDroid](https://github.com/tiann/iDroid) 的设置页分组（设备、显示与图形、导航与输入、应用与文件、硬件与权限、语言、反馈与诊断、关于与更新），逐项核对 K90 裸机架构下的归属与契约：

| `iDroid` 分类与设置项 | K90 当前状态 | `v0.3.6` 后建议 | K90 裸机契约与说明 |
|---|---|---|---|
| **设备**：安全模式重启（Safe Mode） | 未实现 | **高优先级新增（阶段 P1）** | CHRP NVRAM `annibale-safemode=1` + `loader_04b` + `annibale-settingsd` 消费清除 |
| **设备**：Sileo / 无根环境与插件注入 | 仅早期离线脚本 `mk-jb.sh` | **高优先级新增（阶段 P2/P3）** | `/private/var/annibale-jb/procursus` + 独立 `tweaks_enabled` + 崩溃自动安全模式 |
| **设备**：切换系统（返回 Android） | 已预留 `ANNBNXT1` 设计 | **中优先级新增（阶段 P4）** | 待 [P20 关机与切系统设计](../analysis/2026-12-27-p20-shutdown-sidebutton-and-54-wakeups.md) `ANNBNXT1` 落地后接入一键确认重启至 Android |
| **设备**：序列号查看与自定义 | `56e5b8ba` 已实现每机确定性派生 | **中优先级新增（阶段 P1，仅只读展示）** | 默认脱敏展示（点击显隐）实时 `SerialNumber` 与型号；**不建议提供任意手改序列号／ECID**，避免破坏 `BBUpdater` `apticket.der` 一致性与确定性设备标识契约 |
| **设备**：多系统切换 / 删除虚拟机 / Watch 充电器 / 下载并发连接数 | — | **不适用（N/A）** | K90 为裸机单 iOS 26.6.2 实例，无 Android 宿主机多系统虚拟化管理器 |
| **显示与图形**：灵动岛遮罩、性能悬浮窗、静止节能、帧时序、GPU 调频与目标 | **已在 `AnnibaleControl` 实现** | 保持 | 已有 `fb_island`、`fb_island_rect`、`fb_overlay`（0/1/2）、`fb_still`、`fb_frameinfo`、`adreno8_governor`、`gpu_target` |
| **显示与图形**：原彩／夜览硬件 PCC、自适应帧相位与冷启动提速 | Wave 5 已合入内核（默认保守值） | **中优先级新增（阶段 P4）** | 待 K90 真机验证通过后，开放 `kern.annibale.fb_pcc`、`kern.annibale.fb_framephase` 与 `launch_boost` 控制项 |
| **显示与图形**：界面缩放 / 沉浸模式 / Vulkan 驱动切换 / 渲染画质降级 | — | **不适用（N/A）** | K90 走原生 `1206×2622` 120 Hz 直扫与单一 Mesa `ir3` 后端，无 Android 窗口缩放或 Turnip/PanVK 切换 |
| **导航与输入**：Touch ID 屏下 4 套样式、缩放、透明度与配色 | **已在 `AnnibaleControl` 实现** | 保持 | 经 `notifyd` `com.annibale.fod.style` 即时同步至 `inject_sb26_fod.c` |
| **导航与输入**：悬浮球 / 快捷动作 / 画中画 / Android 导航栏 / Mac 触摸板 | — | **不适用（N/A）** | iOS 原生手势与辅助触控已由系统提供，无 Android 宿主机叠加层 |
| **应用与文件**：内置控制应用自动安装、离线 IPA 静态预检 | **已实现（`tools/ipa-preflight.py` + `annibale_builtin_app`）** | **可选低优先级（阶段 P4）** | 机内已有 `TrollStore.app`；后续可按需在控制应用增加「本地 IPA 预检」只读核验入口，不重复造安装器 |
| **应用与文件**：剪贴板桥接 / 共享 Android 目录 / Mac DMG 提取 | 双系统文件交换见 [k90prep 设计](2026-12-27-k90prep-companion-and-dualboot-share.md) | **单列独立项** | 裸机无并发 Android 宿主，跨系统文件互通归入独立的 `darwin_share` + `NSFileProviderExtension` 规划 |
| **硬件与权限**：电源遥测、仅电池供电、手电限时、Wi-Fi 省电、NFC/IR/Touch ID 开关、天气本地签名 | **已在 `AnnibaleControl` 实现** | 保持 | 已覆盖 40 项运行时与白名单启动参数 |
| **硬件与权限**：Android 相机/麦克风/定位/电池优化/本地网络权限桥接 | — | **不适用（N/A）** | K90 硬件直接由 XNU 内核驱动接管，权限由 iOS 原生 TCC 管理 |
| **语言**：应用界面语言 / 客户机系统语言覆写 | — | **不适用（N/A）** | iOS 原生「设置 -> 通用 -> 语言与地区」已持久化生效，无需跨宿主语言同步 |
| **反馈与诊断**：一键导出脱敏诊断报告 | **已在 `AnnibaleControl` 实现（`UX-15`）** | 保持并增强 | 已支持 `EXPORT_DIAG`、隐私计数、全文预览、复制与系统分享表单 |
| **反馈与诊断**：应用崩溃报告列表与脱敏预览、网络连通性自检 | 仅导出文件名清单 | **高优先级新增（阶段 P1）** | 新增「应用崩溃报告」二级页（按时间展示最近 `.ips` 摘要，经 `ann_diag_sanitize_text` 脱敏后再显示/分享）与「网络连通性自检」（用户手动触发检查 Wi-Fi IP、DNS、WeatherKit/`sapd`、Procursus 与 GitHub 连通性，无后台轮询） |
| **关于与更新**：版本信息、构建哈希、开源许可与手动检查更新 | 未实现 | **高优先级新增（阶段 P1）** | 展示实时 `kern.osversion`、`kern.version`、`AnnibaleControl` 版本、项目地址与第三方许可摘要；支持用户主动点击「检查新版本」（读取 GitHub Releases 最新标签，绝不做后台静默巡检或弹窗打扰） |

## 6. 安全、隐私与架构红线

- **严守权限最小化**：`AnnibaleControl.app`（UID 501）不直接修改 `/private/var/jb`、`/private/var/annibale-settings` 或 NVRAM；全部特权写入与安装由 `annibale-settingsd`（UID 0）经 `LOCAL_PEERCRED` 校验后执行，文件落盘一律使用 `O_CREAT | O_EXCL | O_NOFOLLOW`、`fsync()` 与 `lstat()` 防符号链接劫持。
- **归档安全复用**：设备端解压 Procursus `.tar.zst` 与 Sileo/ElleKit `.deb` 必须执行路径规范化校验（拒绝 `..`、绝对路径、越界符号链接与非目录父节点），禁止调用 shell 字符串拼接执行解包或安装命令。
- **隐私脱敏一致**：新增的崩溃报告预览与设备标识页面均复用 `annibale_diag_sanitize.inc` 的脱敏规则；序列号默认遮盖显示，分享与导出文本不携带设备序列号、ECID、UDID、MAC、内网 IP、Wi-Fi 名称或凭据。
- **零后台打扰与零表象绕过**：网络自检、版本检查与诊断导出全部采用用户主动触发；不修改苹果原版系统卷只读文件，不把第三方越狱组件写死进内核默认启动链。

## 7. `v0.3.6` 后分阶段实施与验收计划

全部实现工作在 `v0.3.6` 发版并完成回归后按四个独立阶段推进，每阶段须补齐 ASan+UBSan 宿主单测、真实 `arm64e` / 独立 `xnuloader` 编译校验与真机实测：

| 阶段 | 交付内容 | 核心验收标准 |
|---|---|---|
| **P1：安全模式与诊断扩展** | CHRP NVRAM `annibale-safemode=1`（`loader_04b` + `annibale-settingsd` 消费清除）、「以安全模式启动」入口、SpringBoard 崩溃循环计数器骨架、「关于与开源许可」、「应用崩溃报告」脱敏预览、「网络连通性自检」与脱敏设备标识查看 | 宿主单测覆盖 `loader_04b` 跳过 `annibale-boot-args`、崩溃计数器 2 次熔断与 20 秒清零、崩溃摘要零隐私泄漏；K90 实机验证单次安全模式跳过实验参数且下次正常重启自动恢复 |
| **P2：可选无根环境（`/var/jb` + Sileo）** | `AnnibaleControl` 二次确认与下载进度页、`annibale-settingsd` SHA-256 校验与安全解压至 `/private/var/annibale-jb/procursus`、`pwd_mkdb` + TLS + 虚拟包修补、`trollstorehelper` 注册 `Sileo.app`、停用保留数据与彻底清除流程 | 核实 `/private/var` `MNT_NOSUID` 实机行为与 `giveMeRoot` 提权链路；K90 实机确认默认关闭零残留，开启后可安装并打开 Sileo、完成 `apt update` 与 CLI 包安装，关闭重启后 `/var/jb` 停用且原包数据不丢失 |
| **P3：独立插件注入与崩溃自动恢复** | 独立 `tweaks_enabled` 开关、`libannibale-tweaks.dylib` 门控与系统进程硬排除列表、崩溃面包屑定位、安全模式恢复弹窗与 `AnnibaleControl` 提示卡、`ElleKit` + `PreferenceLoader` 联调 | 宿主单测验证硬排除列表拦截通配 `.plist` 与 `AnnibaleControl` 自豁免；K90 实机用故意崩溃测试 `.dylib` 验证 2 次崩溃自动切入安全模式、桌面可恢复、可打开 Sileo 或一键关闭注入并恢复正常 |
| **P4：硬件能力与生态控制收口** | 接入已真机验证的 `fb_pcc`、`fb_framephase`、`launch_boost`、一键重启至 Android（`ANNBNXT1`）及可选本机 IPA 只读预检入口 | 仅开放已在 K90 通过硬件验证且登记于 `docs/contracts/numbers.toml` 的开关，保持全部设置可一键恢复出厂默认 |
