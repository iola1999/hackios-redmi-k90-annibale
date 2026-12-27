# 无 SEP 守护进程与 `memorystatus`／`jetsamproperties` 核查（2026-12-27）

本文记录 Wave 5 Track I6 面向 REDMI K90（SM8750，XNU 12377.121.6，iOS 26.6.2 / `23G90`）完成的无 SEP 守护进程筛选、`launchd` 变体覆盖排查，以及内核 `memorystatus` 与 `com.apple.jetsamproperties.V57.plist` 加载链路核查，关联 [S11](../backlog/system.md)、[P23](../backlog/platform.md)、[X3](2026-12-01-rca-x3-backboardd-boot-wait.md) 与 [ENG-28](../backlog/engineering.md)。

核查基于本仓库代码、`23G90` 原版系统卷二进制与 plist 静态反汇编，以及既有 K90 真机运行日志，同时对照 [iDroid 参考对照](2026-12-27-idroid-reference-review.md) §3.5 提出的四组候选对象逐项实测确认。

## 1. 核查范围与结论摘要

本轮共定位并修复三类根因问题，并确认两类在 `tiann/iDroid` 中需禁用但在 K90 上正常工作的服务应予保留。

| 类别 | 核查对象 | K90 实测状态 | 处理决策 |
| --- | --- | --- | --- |
| 无 SEP 崩溃循环 | `com.apple.lskdd`、`com.apple.lskdP7d` | 两者均注册 `MachServices: com.apple.lskdd` 且 `ThrottleInterval=0`，依赖缺失的 `FairPlayIOKitUserClient` 与 SEP；实机载荷实际打入 `com.apple.lskdP7d.plist` | ✅ 已加入 `mkjobs.py` `DENY` |
| 无 SEP 端口滞留 | `com.apple.fairplayd.{H2,A2,T2}` | `23G90` 仅含 `fairplayd.H2`（已在 `DENY`）；`com.apple.fairplaydeviceidentityd` 保持放行 | ✅ 已补齐 `A2`/`T2` 防护并保留断言 |
| 特性开关回归风险 | `com.apple.fileindexerd` | `23G90` 因缺失 `FileIndexer/IndexerDaemon` 开关默认 `Disabled=True`，尚未生成 | ✅ 显式加入 `DENY`，防后续开关变化引入 `ENODEV` 循环 |
| 变体 plist 遮蔽 | `_LimitLoadToVariant` 为 `IsDarwinOS` 或 `HasFactoryContent` 的 4 份 plist | `*.darwinos.plist` 按字典序排在 `.plist` 之前，导致 `package.py` 注册 DarwinOS 变体并跳过真实 iOS `sysdiagnose`/`corerepaird` | ✅ 已在 `mkjobs.py --rest` 过滤非标准 iOS 变体 |
| K90 原生蓝牙链路 | `com.apple.accessibility.heard`、`com.apple.cloudpaird` | K90 真机日志显示 `bluetoothd`、`audioaccessoryd` 与 `heard` 均单次正常签到，无重启循环 | ✅ 保持放行并加回归断言 |
| Jetsam 数据库缺失 | `com.apple.jetsamproperties.V57.plist` | `stage0.c` 与 `init_mount.inc` 以非 union `bindfs` 覆盖 `/System/Library/LaunchDaemons`，隐藏系统卷原文件，导致 `launchd` 置空 `hw.mempath` 且 `RunningBoard` 无法载入数据库 | ✅ 已通过 `mkcache.py`、`package_jetsam.py`、`userland/build.sh` 与 `tools/k90auto/package.py` 全链路接入 |

## 2. 无 SEP 守护进程与变体遮蔽分析

### 2.1 `com.apple.lskdd` 与 `com.apple.lskdP7d`

在 `23G90` 系统卷中，`/usr/libexec/lskdd`（20.6 MB）与 `/usr/libexec/lskdP7d`（17.7 MB）是唯二绑定 `device-supports-gf2` 门控并调用 `FairPlayIOKitUserClient`、`FairPlayUserClient` 与 `com.apple.keystore.sik.access` 的守护进程。两者的 plist 分别声明 `_LimitLoadFromDeviceTree: device-supports-gf2` 与 `_LimitLoadToDeviceTree: device-supports-gf2`，均注册相同服务名 `MachServices: {com.apple.lskdd: true}` 且设置 `ThrottleInterval = 0`。

现有 K90 打包清单 `jobs_effective`（566 项）中实际包含了 `com.apple.lskdP7d.plist`。原因在于 `mkjobs.py` 未屏蔽两者，而 `tools/k90auto/package.py` 的 `add_rest_jobs()` 按文件名升序遍历时，`com.apple.lskdP7d.plist` 排在 `com.apple.lskdd.plist` 之前并先占用了 `com.apple.lskdd` 服务名。K90 既无 `device-supports-gf2` 设备树属性也无 SEP／FairPlay 驱动，客户端一旦向 `com.apple.lskdd` 发起请求，进程即因缺少 FairPlay 驱动退出，而 `launchd` 仍持有接收权并以零间隔重复拉起，触发与 `fairplayd.H2` 相同的客户端超时风险（如 `mediaplaybackd` HLS 起播等待至 100 秒 XPC 看门狗超时）。

改动后，[mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py) 将 `com.apple.lskdd`、`com.apple.lskdP7d` 与 `fairplayd.H2`、`fairplayd.A2`、`fairplayd.T2` 一并纳入 `DENY`，同时保持 `com.apple.fairplaydeviceidentityd` 放行。

### 2.2 `com.apple.fileindexerd` 与已验证正常的蓝牙相关服务

`com.apple.fileindexerd.plist` 在 `23G90` 中声明 `Disabled: {#IfFeatureFlagDisabled: FileIndexer/IndexerDaemon, #Then: true}`，因系统卷不存在该特性开关，现有 `mkjobs.py` 已经跳过该任务。考虑到 `fileindexerd` 依赖 EndpointSecurity 与未支持的 APFS／HFS `fsctl` 调用，显式将其加入 `DENY` 可避免未来固件开关变更时引入开机阶段 `ENODEV` 崩溃循环。

对于 `com.apple.accessibility.heard` 与 `com.apple.cloudpaird`（`/usr/libexec/audioaccessoryd`），K90 与无蓝牙环境存在本质差异。实机运行日志（`p33c-cap3` 与 `touchid25-fp-b12r2` 轮次）显示，K90 的 WCN7850 蓝牙栈运行稳定，`bluetoothd`（单 PID）持续与 `audioaccessoryd` 完成 `BTServer.cloudpairing` 签到，`heard` 亦只启动一次并完成 `com.apple.accessibility.heard-central` 签到，未出现重连自旋或多 PID 崩溃。同理，`com.apple.replicatord` 已在 `tools/k90auto/jobs/` 中按需提供给 `chronod` 与桌面小组件使用，上述三项均保留放行，并在 `mkjobs.py` 与 `test_mkjobs.py` 中加入防误删断言。

### 2.3 `_LimitLoadToVariant` 非标准 iOS 变体遮蔽

检查 `23G90` `/System/Library/LaunchDaemons/` 全部条件加载键发现，有 4 份 plist 通过 `_LimitLoadToVariant` 限定仅在 `IsDarwinOS` 或 `HasFactoryContent` 变体加载：`com.apple.sysdiagnose.darwinos.plist`、`com.apple.corerepaird.darwinos.plist`、`com.apple.sysmond.darwinos.plist` 与 `com.apple.systemstatusd-nonui.plist`。

由于字符 `.` 后的 `d` 排在 `p` 之前，`*.darwinos.plist` 在 `add_rest_jobs()` 中先于真实 iOS 的 `com.apple.sysdiagnose.plist` 与 `com.apple.corerepaird.plist` 被扫描，因共享相同 `Label` 导致真实 iOS plist 被跳过，而 `launchd` 运行时又拒绝加载 `IsDarwinOS` 变体，使 `sysdiagnose` 静默失效。

在 `mkjobs.py --rest` 中新增 `is_non_ios_variant()` 过滤 `IsDarwinOS` 与 `HasFactoryContent` 后（保留 `com.apple.logd.plist` 的 `HasFullLogging`），实测 `23G90` 输出为 557 份按需 plist，4 份变体遮蔽文件全部移除，真实 `com.apple.sysdiagnose.plist`、`com.apple.corerepaird.plist` 与 `com.apple.systemstatusd.plist` 恢复生成。

## 3. XNU 12377 `memorystatus`、`kIdleExit` 与 `ENG-28` 12 GB 机制核查

核查 `kern_memorystatus.o.json` 编译参数确认，HackiOS 真机内核以 `-DXNU_TARGET_OS_IOS`、`-DCONFIG_EMBEDDED`、`-DCONFIG_MEMORYSTATUS`、`-DCONFIG_DEFERRED_RECLAIM`、`-DCONFIG_JETSAM`、`-DCONFIG_FREEZE`、`-DVM_PRESSURE_EVENTS` 与 `-DCONFIG_SECLUDED_MEMORY` 编译。

对照 `bsd/kern/kern_memorystatus.c`（L280–L339、L2060–L2150、L4324–L4360、L6816–L6900）及补丁 `10-bsd%kern%kern_memorystatus.c.patch`、`11-bsd%kern%kern_memorystatus_internal.h.patch`，内核原生已完整具备以下回收能力。

- 内存基数按 `sane_size` 计算（扣除 ramdisk 与内核预留），12 GB K90 可用窗口约 9 GiB，16 GB K90 约 13 GiB，均进入 `> 6 GiB` 大内存档位。
- 默认阈值为 `critical = 4%`、`idle = 8%`、`soft/pressure = 12%`、`reaper = 19%`（12 GB 约 1.71 GiB，16 GB 约 2.47 GiB）。
- `XNU_TARGET_OS_IOS && !XNU_TARGET_OS_XR` 下 `MEMORYSTATUS_REAPER_ENABLED_DEFAULT = TRUE`，主动回收器针对 `<= JETSAM_PRIORITY_IDLE`（优先级 0）且 `relaunch_mask` 命中 `LOW | UNKNOWN`、停留超过 300 秒的空闲进程执行周期性扫描回收（间隔 30 秒）。
- 既有日志中的 `memorystatus: Failed attempt to set vm.freeze_enabled sysctl` 位于 `kern_memorystatus_freeze.c:1471`，因未启用交换文件 freezer swap（`VM_CONFIG_FREEZER_SWAP_IS_ACTIVE` 为假）返回 `EINVAL`，与 `kIdleExit` 和主动回收路径相互独立。

由此确认，内核侧 `memorystatus_control` 与空闲回收机制已按原生 iOS 契约启用，无需额外改写 `kern_memorystatus.c`；真正的运行期缺口位于用户态 Jetsam 属性配置的分发链路。

## 4. `bindfs` 覆盖导致 `com.apple.jetsamproperties.V57.plist` 缺失的根因与修复

### 4.1 静态反汇编验证的加载链路

对 `23G90` `/sbin/launchd`、`JetsamProperties.framework`、`RunningBoard.framework` 以及 XNU 12377 `iokit/Kernel/IOPMrootDomain.cpp` 的联合核查还原出完整加载契约。

1. `IOPMrootDomain.cpp:1547-1570` 注册只读 sysctl `hw.jetsam_properties_product_type`：若 `/product` 节点无覆写属性，则回退读取设备树根节点 `target-type`。K90 使用 [identity_v57.h](../../hackios-xnu-kernel/xnuloader/identity_v57.h)，`target-type` 为 `"V57"`。
2. `/sbin/launchd` 在 `0x10004fb40` 读取 `hw.jetsam_properties_product_type`，随后在 `0x10000d9fc` 按序查找 `NonUI`、`/AppleInternal/...` 与 `/System/Library/LaunchDaemons/com.apple.jetsamproperties.V57.plist`。文件加载函数 `0x100042500` 仅校验 `open(..., O_RDONLY)` 成功、`fstat` 返回 `st_uid == 0` 且 `(st_mode & 0o022) == 0`。加载成功后将路径写入 `sysctl hw.mempath` 并解析 `Version4` 字典；若文件缺失，则将 `hw.mempath` 置为空串并静默跳过全部属性。
3. `JetsamProperties.framework` 通过 `hw.mempath` 读取数据库；`RunningBoard.framework`（`RBJetsamPropertyManager`）直接读取 `/System/Library/LaunchDaemons/com.apple.jetsamproperties.<target>.plist`，缺失时输出 `Unable to load jetsam database!` 并退回默认限制。

在当前 HackiOS 启动路径中，[stage0.c](../../hackios-xnu-userland/userland/src/boot/stage0.c) 与 [init_mount.inc](../../hackios-xnu-userland/userland/src/boot/init_mount.inc) 均以非 union `bindfs` 将 `/annibale/LaunchDaemons` 挂载覆盖在 `/System/Library/LaunchDaemons` 上，而 `userland/build.sh` 与 `tools/k90auto/package.py` 均未复制系统卷中的 `com.apple.jetsamproperties.V57.plist`（123,332 字节）。

因此 `launchd` 与 `runningboardd` 在每次启动时都缺失全部 639 项 Daemon、168 项 Extension、112 项 XPCService、34 项 Angel、9 项 SystemApp 与全局 `System`（`UserReclaimableLimit: 58`、`KernelHighWaterMark: 74`）配置。

### 4.2 V57 限制值兼容性核对与分阶段落地方案

逐项核对 `com.apple.jetsamproperties.V57.plist` 中核心进程与定制守护进程的限制值确认安全边界如下。

- 核心系统服务与注入进程均无紧绷硬上限：`com.apple.backboardd` 为全无限制（`-1`），`com.apple.SpringBoard` 为 `ActiveSoft = 550 MB`、`InactiveHard = -1`，`com.apple.cameracaptured` 为 `ActiveSoft = 4310 MB`、`InactiveHard = 150 MB`，`com.apple.WebKit.WebContent` 为 `2048 MB` 且可冻结，`com.apple.PosterBoard` 为 `450 MB` 软上限，`com.apple.bluetoothd`（`EnablePressuredExit = False`、`ActiveSoft = 34 MB`）与 `com.apple.CommCenter`（`ActiveSoft = 36 MB`）均为活跃软上限，`com.apple.biometrickitd.mesa` 已内置 `JetsamPriority = 140`。
- `com.annibale.*` 自定义守护进程（`input26`、`orientd`、`settingsd`、`trollstore`、`wifi`、`demo`）均未声明 `EnablePressuredExit: true`，不会进入 clean 态触发 `Daemon.Global` 的 `InactiveHardMemoryLimit = 6 MB`，其 `ActiveSoftMemoryLimit = 6 MB` 仅在系统内存不足时作为软指标参与排序；其中 `input26-service` 仅创建 2 个线程，远低于 `ThreadLimit = 32`。
- 原版 `/System/Library/xpc/launchd.plist` 的 `LaunchDaemons` 字典不包含 `jetsamproperties` 条目，因此必须同步修改 [mkcache.py](../../hackios-xnu-userland/userland/mkcache.py) 排除 `com.apple.jetsamproperties.*` 前缀，确保该文件仅作为配置文件存在于 `/System/Library/LaunchDaemons/`，不会作为守护进程任务进入 `launchd` 缓存。

本次改动按两个独立提交落地并全部完成接入。

- **Stage 1（已合入）**：更新 `mkjobs.py`（禁用 `lskdd`/`lskdP7d`/`fairplayd.{A2,T2}`/`fileindexerd` 并过滤非标准 iOS `_LimitLoadToVariant`）、更新 `mkcache.py`（跳过 `com.apple.jetsamproperties.*`）、新增 [package_jetsam.py](../../tools/k90auto/package_jetsam.py) 校验与拷贝模块，并补齐 `test_mkjobs.py` 与 `test-package-jetsam.py` 宿主回归。
- **Stage 2（已完成）**：在 `annibale_mic.c`（`32ac7bdc`）将 `mic_capture_thread()` 空闲等待改为无周期定时器的事件驱动 `assert_wait()`；在 `userland/build.sh` 以 `0644` 权限复制 `com.apple.jetsamproperties.*.plist` 到 `root/LaunchDaemons/`，并在 `tools/k90auto/package.py` 接入 `package_jetsam.stage_jetsam_properties()` 与 `verify_jetsam_properties_staged()`（保持 `package.py <= 1200` 行，清单记录 `jetsam_properties`）。

### 4.3 K90 `iconservicesagent` 非活跃硬上限调优（GH `#79-5`）

原版 `com.apple.jetsamproperties.V57.plist` 为 `com.apple.iconservices.iconservicesagent` 设置了 `ActiveSoftMemoryLimit = 1124 MB`、`InactiveHardMemoryLimit = 15 MB` 与 `JetsamPriority = 140`，且对应任务启用了 `EnablePressuredExit = true`。在 K90 上，`iconservicesagent` 属于四个加载 `libAnnibaleMetal` 与 `Mesa/freedreno` 的进程之一（其余三个中 `SpringBoard` 与 `backboardd` 的非活跃硬上限均为 `-1`，`com.apple.posterkit.provider` 为 `130 MB`），其空闲常驻内存远超 `15 MB`。

用户在不含日历或时钟的主屏页面停留后，`iconservicesagent` 转入空闲态即因超过 `15 MB` 硬上限被 `memorystatus` 终止。再次滑回第一屏时，SpringBoard 对日历与时钟两个动态分层图标发出 `Ignoring cache for dynamic icon request` 请求，先显示半透明占位图标，等待 `launchd` 冷重启 `iconservicesagent` 并重新初始化 Metal／Mesa 管线后才恢复（约 0.5 秒）。

本次在 [package_jetsam.py](../../tools/k90auto/package_jetsam.py) 的 `apply_k90_jetsam_overrides()` 与 [build.sh](../../hackios-xnu-userland/userland/build.sh) 的同步打包路径中，仅将 `com.apple.iconservices.iconservicesagent` 的 `InactiveHardMemoryLimit` 由 `15` 提升至 `256`（仅在原值满足 `0 < limit < 256` 时生效，保留 `ActiveSoftMemoryLimit = 1124`、`JetsamPriority = 140` 及其他守护进程限制不变），并在 [test-package-jetsam.py](../../tools/k90auto/tests/test-package-jetsam.py) 覆盖合成与实机 `23G90` 配置校验。

## 5. 宿主验证结果与待上机核查项

- ✅ `python3 -m unittest -v hackios-xnu-userland/userland/test_mkjobs.py`：13/13 成功，覆盖无 SEP 屏蔽、蓝牙与 `fairplaydeviceidentityd` 保留、非标准 iOS 变体过滤以及 `mkcache.py` 排除 `jetsamproperties`。
- ✅ `python3 tools/run-host-tests.py package-jetsam package-bluetooth package-control package-native-containers test-ui`、`test-package-weatherd-urlsession.py --ios-rootfs` 与 `bash -n hackios-xnu-userland/userland/build.sh` 全部成功；实测 `23G90` 生成 557 份按需 plist，`com.apple.jetsamproperties.V57.plist` 通过 `Version4` 结构、`0644` 权限与缓存隔离校验。
- ✅ `annibale_mic.c` 空闲唤醒修复（`32ac7bdc`）：`5/5` 音频／麦克风／空闲唤醒宿主测试（含 11 项 ASan+UBSan 变异校验）与 XNU 12377 `arm64` `-Wshadow -fsyntax-only` 全部成功。
- 🔍 待下一轮真机打包后，在 K90 上核查四项实机指标：`sysctl hw.mempath` 返回 `/System/Library/LaunchDaemons/com.apple.jetsamproperties.V57.plist`、`RunningBoard` 日志无 `Unable to load jetsam database!`、`/usr/libexec/jetsam_priority` 显示 V57 优先级与内存上限生效、以及 `kern.memorystatus.reaper_stats_*` 在长驻后正常统计回收。
