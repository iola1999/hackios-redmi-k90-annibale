# iOS 27 升级前瞻笔记：内核 ABI 与用户态契约变化（ENG-12 / ENG-17，2026-12-27）

本文汇总 REDMI K90 在 `ENG-12` 与 `ENG-17` 下的 iOS 27 前瞻评估资料，合并本仓既有静态内核接口核对与上游 [tiann/iDroid](https://github.com/tiann/iDroid)（`1a7bdada`，iOS 27.2.1 `24B156`）公开文档和工程记录中观察到的用户态变更。本文为只读静态整理，未启动 iOS 27 用户态，不改变 K90 当前继续专注 iOS 26.6.2（`23G90`）的既定决策。

## 1. 当前结论与适用范围

- **现行路线不变**：按[路线图 §3.2](../plan/2026-10-26-roadmap.md#32-选择-ios-26-与-iphone-17)与 [ENG-12 评估](2026-12-01-rca-eng12-ios27-abi.md)，K90 当前继续以 `xnu-12377.121.6` 运行 iOS 26.6.2（`23G90`，`iPhone18,3`）。iOS 27 升级维持延后状态，待苹果公开对应 XNU 源码或用户按 `ENG-17` 正式决定切换后再立项实施。
- **参考来源边界**：内核 ABI 差异取自本仓对 iOS 27.0.1（`24A446`）与 `iPhoneOS27.1.sdk` 的静态清点（[2026-10-26 ABI 分析](2026-10-26-ios26-27-kernel-abi.md)）；iOS 27.2.1（`24B156`）用户态与系统服务行为变化参考 [tiann/iDroid](https://github.com/tiann/iDroid)（`1a7bdada`）的公开说明，本地对照目录只以环境变量 `IDROID_DIR` 指代。

## 2. 内核 ABI 差异基线（K90 静态核对）

`xnu-12377.121.6` 已覆盖 iOS 26.6.2 全部 449 个 BSD 系统调用、63 个 Mach trap、MIG 编号与 6 GiB 共享区。对照 iOS 27 用户态，已知 5 类未合入差异（0/5 合入），升级时须优先解决前两项阻断性布局与地址空间冲突：

| 差异类别 | iOS 26.6.2 / `xnu-12377` | iOS 27（`24A446` / `27.1 SDK`） | 对 K90 的影响与处理方向 |
|---|---|---|---|
| `_posix_spawnattr` 结构布局 | 大小 `0xf8`，`psa_ports` 偏移 `0xc0`；`0xac`/`0xb0` 为 `psa_crash_count` 与 `psa_throttle_timeout` | 大小增至 `0x100`，`psa_ports` 移至 `0xc8`，`0xac`/`0xb0` 新增字段 | 高优先阻断项。12377 直接读取会错位解析端口与属性，须按 iOS 27 用户态实参布局在 XNU 补齐结构兼容，或升级至苹果公开的 27 系列内核源码 |
| 共享缓存区大小 | `SHARED_REGION_SIZE_ARM64 = 6 GiB`；26 缓存占 `0x142cf8000`（5.04 GiB） | 27 缓存占 `0x185804000`（6.09 GiB），超出 6 GiB 上限 | 高优先阻断项。须将 `SHARED_REGION_SIZE_ARM64` 扩至至少 7～8 GiB，并复核 K90 物理内存窗口与内核 zone map 排布 |
| 新增 BSD 系统调用（8 个） | 在 `xnu-12377` 中为 `nosys`，调用默认发送 `SIGSYS` | 新增 `148` `pipe2`、`149` `dup3`、`214` `fchflagsat`、`215` `getumask`、`246` `aio_readv`、`247` `aio_writev`、`249` `fsctlat`、`352` `guarded_ftruncate_np` | 调用方触发即被 `SIGSYS` 终止。其中 `pipe2`/`dup3`/`fchflagsat`/`getumask`/`fsctlat`/`guarded_ftruncate_np` 可在 BSD 层直接实现语义，AIO 向量接口可按需补齐 |
| 新增 MIG 编号（4 个） | `xnu-12377` 未定义该子系统 | 新增 `4904` `mach_memory_entry_region_info` 与 `866900`～`866902` `virtual_env_create`/`get_current`/`get_info` | 须在真机或离线核查 27 系统服务对 `4904` 与 `virtual_env` 的强依赖程度，按实际调用路径在 XNU 补齐或确认错误码回退行为 |
| 新增只读 sysctl | `xnu-12377` 不存在 | 核心库新增查询 `security.mac.lockdown_mode_state_public` | 补注册只读 sysctl 返回默认非锁定态（0）即可满足调用方读取 |

iOS 27.2.1（`24B156`）与 26.6.2 均仅提供 `arm64e` 共享缓存且保持 63 个 Mach trap 不变；现有内核已具备的无 PAC 密钥 `arm64e` 运行路径可继续用作验证起点，但仍须在升级前复核是否存在新的 PAC 校验或结构偏移变化。

## 3. iOS 27.2.1（24B156）用户态与系统服务变化观察

从 `tiann/iDroid` 在 `24B156` 上的工程实践与框架行为记录中，可以提前识别五组影响 K90 未来升级的苹果用户态契约变化。下表只提取被证实的苹果系统框架行为，不含任何二进制补丁或绕过实现：

### 3.1 蓝牙 A2DP 与 Skywalk user pipe

- 在 `24B156` 上，音频服务与 `bluetoothd` 之间通过 **Skywalk user pipe** 交换 A2DP 媒体数据（固定尺寸分组环形缓冲），与 K90 当前在 23G90 整理的[蓝牙设计](../plan/2026-12-20-bluetooth-design.md)一致，属于后续升级必须保持通畅的内核 Skywalk 通道。
- `24B156` 设置页发起的经典蓝牙搜索时长变为 `5.12 s`，低功耗扫描依赖单项 filter accept list 与 LE Extended Advertising，升级后须对照核验 WCN7850 HCI 垫片与事件掩码裁剪。

### 3.2 `launchd` 服务集、App Cryptex 与内存回收

- **无 SEP 下的守护进程阻塞**：`24B156` 中 `com.apple.lskdd` 在缺 SEP 时每秒以退出码 `92` 崩溃循环，若保留其 `com.apple.lskdd.xpc` 端口会令 `mediaplaybackd` 在 HLS 起播阶段阻塞直至 100 秒 watchdog 超时；`com.apple.fairplayd.*` 若进程禁用而 `MachServices` 残留，会挂死 `locationd` 同步请求；`com.apple.accessibility.heard` 在缺失配对音频辅助服务时会持续重连占用 `launchd`。
- **App Cryptex 缺失引发的挂起**：若系统根盘缺少 `/private/preboot/Cryptexes/App`，`launchd` 仍保留相关 `MachServices` 时会令 `xpcproxy` 以 `78` 退出并永久挂起客户端 XPC 请求。K90 升级时须保持 App Cryptex 挂载与 `mkjobs.py` 服务列表同步。
- **后台扩展与内存回收**：`24B156` 扩展了 Apple Intelligence、Proactive 与 Duet 后台服务，且 RunningBoard 对 `.appex` 与 `kIdleExit` 守护进程更依赖 `memorystatus_control` 回收信号；在 12 GB 机型（`ENG-28`）上升级时需提前评估压缩池与后台保活阈值。

### 3.3 PosterBoard、相机、AirPlay 与 Vision 框架契约

| 组件 | 在 `24B156` 观察到的原生行为变化 | K90 升级前的核对重点 |
|---|---|---|
| `PosterBoard` / `PhotosFormats` / `ChronoServices` | 临时路径 `contentsURL` 为空触发中止；`_imageForView:` 要求非空 Metal 命令队列；P3 广色域快照生成双平面 `'b3a8'`；壁纸归档与小组件图标缓存默认请求 HEIC（`'hvc1'`）编码，编码返回 `-12782` 时报无法保存壁纸 | K90 有真 Metal 驱动（无 nil 队列问题），但须核对 `'b3a8'` 双平面格式支持，以及 Iris 硬件 HEVC 编码是否已完整支持静态单帧／HEIF 路径 |
| `CMCapture`（`cameracaptured`） | 启动期无条件调用 `FigCapturePreloadShaders`，后台打开多个 Apple ISP `VideoProcessor` 包并编译大量未使用的 compute 管线 | 升级后核对启动期 `libannibaleair` 编译风暴耗时，配合管线预热队列避让与崩溃隔离（`I1`）评估启动影响 |
| `AVIOKitOutputSettingsAssistant` | 60 fps 录像预设默认假定 H.264 编码器支持 `AverageNonDroppableFrameRate`，编码器拒绝该键时 `AVAssetWriterInput` 抛出异常 | K90 的 Iris H.264 VideoToolbox 编码插件（`I3`）须正确协商该属性，避免 60 fps 预设崩溃 |
| `AirPlaySupport` / `VideoProcessing` | AirPlay 实时音频默认注册 `rtPTPClockServer`（依赖内核 `IOTimeSync` 的 `CM8021ASClock`），缺失时报 `-16060`；AirPlay 视频流 HEVC 编码启用帧级码控统计，缺失统计字段时报 `-12902` | 推进无线投屏与音频同步时，在内核与 Iris 编码插件层核查 `IOTimeSync` 服务与码控属性契约 |
| `Vision` | `VNGenerateInstanceMaskDetector` 仅向 ANE 宣告计算设备，无 ANE 时实例抠图无法启动 | 核查与现有 `mediaanalysisd` CPU 回退（`Espresso` 平台判断）是否复用同一机制 |

### 3.4 固件镜像与共享缓存格式变化

- **APFS 哈希与设备身份**：`iOS 27.2.1` 部分新机型（如 `iPhone19,4`）镜像使用 SHA3-256 哈希变体；选择升级目标设备身份时，须提前核对 `tools/ipsw/`、`tools/release/assemble.py` 与内核 APFS 挂载路径的兼容范围。
- **PACGA 子缓存规模**：`24B156` 含 732 个 PACGA 镜像，文本子缓存段位于 `0x7c04000`～`0x7d34000`，离线解析与符号工具（如 `dsc.py`、`build-logarchive.py`）须同步复核映射范围。

## 4. K90 未来升级的原生适配原则

若后续正式启动 iOS 27 移植，必须严格遵守 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守)，不得将 `tiann/iDroid` 在 `cache.go` 中的 `dyld_shared_cache` 机器码补丁搬入 K90：

1. **内核 ABI 归位 XNU**：`_posix_spawnattr`、`SHARED_REGION_SIZE_ARM64`、8 个 BSD syscall、4 个 MIG 与 `lockdown_mode_state_public` 均在 XNU 内核补齐（或等待苹果公开 27 系列内核源码后整基线迁移）。
2. **编解码能力归位原生硬件栈**：HEIF/HEVC 壁纸编码、60 fps `AverageNonDroppableFrameRate` 与 AirPlay 编码码控全部通过 Iris 硬件编码器与原生 VideoToolbox 插件（`/System/Library/VideoEncoders/`）满足，不通过补丁强改上层格式常量。
3. **服务集与内存管理归位 `mkjobs.py` 与内核**：沿用系统盘只读策略，仅在启动作业清单与内核 `memorystatus`／Skywalk 层对齐原生依赖。

## 5. 触发升级的前置条件与验收清单

满足以下任一前置条件并经用户按 `ENG-17` 确认后，才开启 iOS 27 移植分支：

- 苹果公开发布对应 iOS 27 系列的 XNU 开源版本，或团队确认 27 用户态带来 K90 必需的新特性且 `_posix_spawnattr` 与 8 GiB 共享区在 `xnu-12377` 上无额外未公开内核结构冲突。
- 升级立项前须先完成最小离线验证：下载目标 `BuildManifest` 与 SystemOS 镜像做完整符号／ABI 差分，核实 `darwin` 16 GiB 分区容量是否需要触发 `ENG-13` 扩容规划，并确认现有 `AnnibaleMetal` 协议反射与 `test-metal-driver-contract.py` 在目标共享缓存上无新增必需方法缺失。
