# K90 显示：刷新通知与 HBM／EDR 亮度详细设计（2026-12-20，2026-12-26 复审修订）

跟进：`S7`（[图形待办](../backlog/graphics.md)）与 `P19`（[外设待办](../backlog/platform.md)）。适用版本：XNU 12377（`k90-port`）与原版 iOS 26.6.2（`23G90`，iPhone18,3／V57AP）。本文档于 2026-12-26 基于现行内核源码、`annibale.dts.gz`、V57AP 设备树与 `23G90` 共享缓存反汇编完成独立复审并重写，随后落地轨 1 与轨 2 实现；2026-12-27 补齐原厂 7 点 HBM 实测表以及轨 3 的 `QuartzCore` 增量状态与 SM8750 DPU 12.0 DSPP PCC 寄存器设计。

## 1. 目标与范围

本文把显示子系统两项未完成工作整理为可执行设计：一是 `S7` 剩余的 `IOMobileFramebuffer` 类型 7 通知（`RelbufInfo`），二是 `P19` 的面板控制位诊断、板温限幅、原生能力发布、HBM 区间放开与逐帧同步亮度。

S7 的 DPU 硬件缩放、按变化行复制、基于 `INTF_TEAR_INT_COUNT_VAL` 低 16 位的面板 TE 时钟、`FrameInfo`（类型 3 通知）、`SwapWait` 与零拷贝直接送显均已合入并验收，见[刷新时钟对齐](../analysis/2026-12-22-display-clock-and-scroll-power.md)。UBWC 5.0 压缩送显另按[更新对照 §4.2](../analysis/2026-12-25-unixnu-changelog-review.md#42-ubwc-压缩画面直接送显p22s7)独立推进。

P19 的 SDR 调光与开机背光仲裁（`bl_arb`／`bl_dedup`）已归档，K90 原厂 33 点 SDR 曲线（1～776.64 nits）与 21 点滑杆表已于 2026-12-25 合入 `f7cbf2d8`，待专项真机验收，见[UniXNU 吸收进展](../progress/2026-12-25-unixnu-absorption.md)。

## 2. 2026-12-26 独立复审结论与现行基线

### 2.1 初版设计缺陷与过期假设清单

2026-12-20 初版设计稿存在 11 处技术错误，以及 3 处被 2026-12-21 至 12-25 提交取代的过期前提。下表逐条给出核对依据与修订结论。

| 编号 | 初版设计写法 | 实测依据与问题 | 修订结论 |
|---|---|---|---|
| A1 | 改造 `vsync()` 发送类型 5（`kFBNotifyVSync`）硬件 VSync | `23G90` `QuartzCore 0x1840A1124` 只订阅类型 3（`FrameInfo`、`0x2294ba28c`）、类型 7（`RelbufInfo`、`0x2294ba174`）及条件订阅类型 0（`HotPlugDetect`），从不订阅类型 5 | 放弃类型 5 改造，保留现有 `vsync()` 兼容兜底；S7 剩余工作聚焦类型 7 `RelbufInfo` |
| A2 | 用 `INTF_TEAR_INT_COUNT_VAL`（`0x298`）高 16 位做帧号累加 | SM8750 DPU 12.0 `INTF1` 实测（[刷新时钟对齐 §3](../analysis/2026-12-22-display-clock-and-scroll-power.md#3-面板时序)与 `MiniFramebufferFrameInfo.inc:55`）确认高 16 位恒为 0，低 16 位在 `2510..5206` 随 TE 循环计数；`raw >> 16` 恒返回 0 | 沿用 `MiniFramebufferFrameInfo.inc` 已验证的低 16 位 TE 时钟与 `INTF_FRAME_COUNT` |
| A3 | 在 `vsync()`（`thread_call` 回调）内调用 `flip_latch()` | `flip_latch()`（`MiniFramebufferFlip.inc:305`）无锁、限定 presenter 线程独占，且一次性清空 `pending_swap` 与 `taken_valid`，已由 `noteLatch()`（`MiniIOMobileFramebuffer.cpp:758`）消费 | 禁止在 `vsync()` 调用 `flip_latch()`；类型 7 通知挂接在 `noteLatch()`／`frameInfoDone()` 同一条锁存路径 |
| A4 | 跨 `0x1a5e` 时先发 `51 34 bc`（进 HBM）或 `51 15 54`（退 HBM），再写目标 DBV | `annibale.dts.gz` 中 `mi,mdss-dsi-hbm-on-command` 只是一条 DBV=`0x34bc`（2000 nits）的 `DCS 0x51` 预设，`mi,mdss-dsi-hbm-off-command` 配有 `mi,mdss-dsi-hbm-off-command-update = <0x51 0x00 0x02>` 供原厂驱动覆写 DBV 字节；按初版写法会在每次跨档时把屏幕闪到 2000 nits 或跌回 `0x1554` | 移除 HBM 开关命令对；直接写 14 位 `DCS 0x51` 目标 DBV，DDIC 按内部 13 点 DBV 分段表响应 |
| A5 | `EDRPotentialHeadroom` 与 `EDRReferenceHeadroom` 发布为 float／number | `BrightnessControl`（`0x2294cf760..0x2294cfcfc`）校验 `NSData` 长度 >= 4，按 16.16 定点乘 `2^-16`；`CoreBrightness`（`0x1e2651088`）校验 `CFDataGetLength == 4`；V57AP `/backlight` 四个键全为 4 字节小端 `OSData` | 四个 EDR 属性全部按 4 字节小端有符号 16.16 定点 `OSData` 发布 |
| A6 | 拉长营销表末端到 HBM 峰值，让用户滑块覆盖 400 nits 以上 | `CoreBrightness`（`0x1e274309c..0x1e274313c`）在 `panelMax > user-accessible-max-nits` 时把营销表上半段乘以 `1 + t * (userAccessibleMax / panelMax - 1)`，用户滑块 1.0 落在 `user-accessible-max-nits`（SDR 上限） | 放开 HBM 时营销表跨 `1..155..HBM_max` 供 CoreBrightness 缩放到 SDR，`millinits_to_slider16()` 必须反算缩放后的 `1..776.64` SDR 曲线并在更高值处钳至 65536 |
| A7 | 在 `MiniDrivers.h` 的「MobileGestalt 表」里打开 `DeviceSupportsFrameSynchronousBrightness` | `MiniDrivers.h` 只有 69 行 C++ 前向声明；`23G90` `libMobileGestalt.dylib`（`0x1f1e80318` 经 `0x1b22abebc`）查 `IODeviceTree:/core-brightness` 的 `syncdbv-supported`（4 字节 `0x01000000`） | 按内核既有模式在 `gIODTPlane` 挂载 `/core-brightness` 节点，按 `fb_frame_nits` 设置 `syncdbv-supported` |
| A8 | 推测 swap 逐帧亮度偏移为 `+0x39c`／`+0x3a6`，遗漏其余 EDR 字段 | `IOMobileFramebuffer` `SwapBegin`（`0x229493a8c`）清零 `fb+0x18` 起 `0x588` 字节，`SwapSetBrightness`（`0x2294952e8`）写 `fb+0x36c` 与 `fb+0x376`，换算相对 `0x588` 缓冲为 `+0x354`／`+0x35e`（偏差 72 字节）；另含 `SwapSetBrightnessLimit`、`SwapSetDisplayEdr`、`SwapSetDisplayEdrHeadroom` 与越过 `fSwap` `0x4b4` 边界的 `SwapSetLayerEDRCompensation` | 采用反汇编实测的完整 5 组偏移，`double` 均按 `memcpy` 读取，并在 `SwapEnd` 截断前提取逐层补偿字段 |
| A9 | 复用 `MiniFramebufferDim.inc` 给 EDR 做逐帧像素补偿 | `MiniFramebufferDim.inc:98` 拒绝 `staged != 1`（与 `fb_direct=1` 灵动岛双图层冲突）；`MiniFramebufferFlip.inc:656` 与 `MiniFramebufferStill.inc:98` 在 `dim.ready` 为真时直接停用静止降刷与息屏停刷；该路径还在 `bl.lock` 下异步刷 `LM`，存在单帧闪烁与 gamma 2.0 近似误差 | 禁止复用 `MiniFramebufferDim.inc`；逐帧 EDR 补偿改为在 `flip_program()` 单次 `CTL_FLUSH` 内原子提交 DPU 硬件缩放／颜色矩阵 |
| A10 | 在 `annibale_cpufreq.c` 用 CPU 70／75 °C 写 `bl_nits_cap`，且不消费 `BLNitsCap` | `annibale_cpufreq.c` 已改用 CPU 90／95 °C 与电池 42／45 °C；[温控设计 §4.6](2026-12-20-thermal-clpc-design.md#46-背光充电和其他动作)明确禁止用 CPU 结温代替板温；实测 CPU 曾到 96.5 °C 而电池 33 °C，且户外高亮烤屏未必触发 CPU 高温；用户态 CoreBrightness 主动向内核写 `brightness-nits-cap` 与 `BLNitsCap` | 改为在 `MiniAppleARMBacklight.cpp` 基于电池／显示温区（对照 K90 原厂 36～45 °C 限幅表）做单点限幅，分存用户目标与实际输出，同时消费用户态 `brightness-nits-cap` 与 `BLNitsCap` |
| A11 | DTS 传输时间写为 `0x1efd`（7933 µs），且规划按硬件渐变 `53 28` 叠在逐帧调光上 | K90 主屏 `qcom,mdss_dsi_p11_42_0d_0a_dsc_cmd` 实际为 `qcom,mdss-mdp-transfer-time-us = <0x1c84>`（7300 µs）；DDIC 多帧硬件渐变（`53 28`，DD=1）会与 CoreBrightness 120 Hz 软件曲线和单帧同步 EDR 产生相位冲突 | 修正 DTS 记录为 7300 µs；保持 `53 20`（DD=0）为默认，`0x54` 仅做只读诊断，`fb_dim_dcs=1` 限定在 `fb_frame_nits=0` 场景试验 |
| S1 | 认为刷新时钟仍是软件定时器、无硬件 TE 源 | 2026-12-22 `MiniFramebufferFrameInfo.inc` 已按 `INTF_TEAR_INT_COUNT_VAL` 低 16 位建立 TE 时钟并支撑 119.5～120.0 fps 翻页 | S7 只需补齐类型 7 `RelbufInfo` 通知，不再重复建设 TE 采集 |
| S2 | 认为亮度仍停在 11 点 400 nits 估算表、HBM 需靠 `0x1e84800` 推算 3200 nits | 2026-12-25 `f7cbf2d8` 已合入 K90 官方 OTA `mdss_dsi_p11_42_0d_0a_dsc_cmd_bl.json` 的 33 点实测 SDR 曲线（1～776.64 nits）与 21 点滑杆表；同文件含 40 点，剩余 7 点对应 HBM 区间（`6750..13500`） | 阶段 0 收敛为从同一 OTA JSON 提取剩余 7 点 HBM 映射，不再估算 3200 nits |
| S3 | 未覆盖 12-22 后新增的 `MiniFramebufferStill.inc`、`MiniFramebufferPanelSleep.inc` 与 `MiniFramebufferLinkSleep.inc` | 新增模块均共用 `dcs.lock`，且面板存在 `panel.asleep`、`panel.dark` 与 `still_paused()` 停刷态 | 新增 `0x54` 读取与 HBM `0x51` 写入必须遵守 `dcs.lock`、休眠守卫与静止态恢复语义 |

### 2.2 刷新与送显基线（2026-12-26）

- `MiniFramebufferFrameInfo.inc`（322 行）：采集 `INTF_TEAR_INT_COUNT_VAL` 低 16 位（`0x298`，初值 `0x294` 为 `2510`，在 `19.2 MHz / 59` 下每拍约 3.07 µs，于 TE 归位），提供选择器 72／73（`SupportedFrameInfo`／`ChangeFrameInfo`）与类型 3 通知（`Presentation_time`、`Requested_presentation`、`Last_Fence_or_Event_Time`），并在 `frameInfoHold()` 按 `gFrameInfoLeadUs = 5000` µs 提前量约束提前完成的帧。
- `MiniFramebufferDirect.inc` 与 `MiniFramebufferPacing.inc`：支持零拷贝直扫（`fb_direct=1`）、`SwapWait` 同步与动态岛覆盖层双阶段混合。
- `MiniFramebufferStill.inc`、`MiniFramebufferPanelSleep.inc`、`MiniFramebufferLinkSleep.inc`：静止时切 60 Hz 或暂停刷新，熄屏时发 `28`/`10` 休眠并挂起 DSI 链路。
- `MiniFramebufferUserClient.inc:315`：已支持 0..7 共 `kFBNotifyTypes = 8` 类通知槽位（`MiniIOMobileFramebuffer.cpp:88`），目前仅处理类型 3（`FrameInfo`）与类型 5（`VSync`，无人订阅）。
- `MiniFramebufferSysctls.inc:56`：`kern.annibale.display_activity` 已输出 `vsync_ticks`、`vsync_sent`、`dcs_mode`、`brightness_requested`、`brightness_sent`、`mdss_readable`、`intf`、`frames`、`tear`、`autorefresh` 等字段。

### 2.3 亮度与背光基线（2026-12-26）

- `MiniFramebufferDCS.inc`（573 行）：`DCS_PANEL_MIN = 5`、`DCS_PANEL_MAX = 0x1a5e`（6750）；`dcs_write()` 每刷新至多写一次 2 字节 `DCS 0x51`，`dcs_write_checked()` 读 `0x52` 校验；所有访问在 `dcs.lock` 下执行，已接入 `still_paused()` 与 `panel.asleep` 恢复路径。
- `MiniAppleARMBacklight.cpp`（975 行）：`kBLValueMax = 0x1a5e`、`kBLMilliNitsMax = 776640`（776.64 nits），`kBLPanel[33]` 来自 K90 原厂 `mdss_dsi_p11_42_0d_0a_dsc_cmd_bl.json`（按 `libmiBrightness.so` `RemapDBV` 线性插值），`kBLMarketingMilliNits[21]` 沿用 V57AP 下半段（50% 约 155 nits）并按对数比例缩放到 776.64 nits。
- 尚未实现：`edr-max-nits`、`user-accessible-max-nits`、`EDRPotentialHeadroom`、`EDRReferenceHeadroom` 四个能力键，`brightness-nits-cap` 与 `BLNitsCap` 消费点，板温限幅，`0x54` 控制寄存器读回，以及逐帧同步亮度。
- 当前临时止血：`hackios-xnu-userland/userland/var/preferences/com.apple.libEDR.plist` 写入 `MinEDRScalingFactorLimit = 1.0` 关闭软件 EDR，消除 G42 亮度跳变（见 [G42 分析](../analysis/2026-12-16-rca-g42-edr-brightness.md)），待逐帧同步亮度验收后移除。

### 2.4 K90 面板 DTS 与 V57AP 设备树对照

下表汇总 `docs/analysis/data/annibale.dts.gz` 中 `qcom,mdss_dsi_p11_42_0d_0a_dsc_cmd` 节点、UEFI 面板序列与 `DeviceTree.v57ap.bin` 原生契约的核对值。

| 来源与属性 | 核对取值 | 说明 |
|---|---|---|
| K90 DTS `mi,max-brightness-normal` | `0x1a5e`（6750） | 正常 SDR 档 DBV 上限，对应 OTA JSON 776.64 nits |
| K90 DTS `qcom,mdss-dsi-bl-max-level` / `min` | `0x3fff`（16383）／`0x05` | 全量程 14 位 DBV 区间 |
| K90 DTS `qcom,mdss-brightness-init-level` | `0x35a`（858） | 开机初始 DBV |
| K90 DTS `mi,doze-lbm-dbv-level` / `hbm` | `0x2e`／`0x261` | AOD／Doze 亮度档 |
| K90 DTS `mi,mdss-dsi-hbm-on-command` | `39 00 00 00 00 00 03 51 34 bc` | 仅设置 DBV=`0x34bc`（13500）的 `DCS 0x51` 预设，无模式切换命令 |
| K90 DTS `mi,mdss-dsi-hbm-off-command` 与 `-update` | `51 15 54` 配 `<0x51 0x00 0x02>` | `-update` 指示驱动在发送前把 2 字节负载替换为目标 DBV |
| K90 DTS `mi,mdss-dsi-dimmingon` / `off` | `15 ... 53 28`／`53 20` | 面板硬件渐变开关（DD=1／DD=0），UEFI 末尾为 `39 53 20` |
| K90 DTS `qcom,mdss-mdp-transfer-time-us` | `0x1c84`（7300 µs） | 120 Hz 单帧传输预算（`qcom,platform-te-gpio = tlmm 0x56`） |
| K90 UEFI XML DBV 断点（13 点） | `5, 15, 30, 46, 128, 302, 609, 1356, 2601, 5090, 6750, 13500, 16383` | 出现在 `39 D3..D6`、`BA`、`BB` 等初始化命令 |
| V57AP DT `/backlight` | `user-accessible-max-nits = 00002404`（1060）、`edr-max-nits = 00004006`（1600）、`EDRPotentialHeadroom = 00000800`（8.0）、`EDRReferenceHeadroom = 00000c00`（12.0） | 全为 4 字节小端 16.16 `OSData`；另含 `use-syncdbv = 01000000` 与 101 点营销表（1..155..3000） |
| V57AP DT `/core-brightness` | `syncdbv-supported = 01000000`、`sync-display-state-control = 01000000` | MobileGestalt `DeviceSupportsFrameSynchronousBrightness` 查询来源 |

## 3. 架构决策与边界

下表列出影响接口、数据模型和硬件行为的决策；编码前需由评审确认。

| 决策项 | 采用方案 | 备选方案 | 理由 |
|---|---|---|---|
| S7 剩余通知类型 | 实现类型 7（`RelbufInfo`）并受 `fb_relbuf` 控制；保持类型 5 `vsync()` 原样 | 改造类型 5 VSync | `23G90` QuartzCore 只订阅类型 3 与类型 7，类型 5 无人消费 |
| HBM 亮度写入方式 | `DCS_PANEL_MAX` 扩到标定上限，直接写 14 位 `DCS 0x51` 目标 DBV | 跨档发 `51 34 bc`／`51 15 54` | DTS 证明二者是普通 `0x51` 预设，多发一次会引发 2000 nits 瞬时闪亮或跌亮 |
| 面板硬件渐变（`53 28`） | 保持 UEFI 的 `53 20`（DD=0）默认，开机读 `0x54` 诊断；`fb_dim_dcs=1` 仅在 `fb_frame_nits=0` 时可选试验 | 默认开启 `53 28` | 面板多帧硬件渐变会打断 CoreBrightness 软件曲线和逐帧同步亮度相位 |
| EDR 能力键与滑杆曲线 | 四个 EDR 键统一按 4 字节小端 16.16 `OSData` 发布；营销表末端与 `lMaxPanel` 对齐 HBM 峰值，滑杆反算按 CoreBrightness 缩放后的 SDR 曲线 | 发布 `OSNumber` 或让滑块直达 HBM | 实测反汇编证实 `OSNumber` 会被静默忽略，且 CoreBrightness 会把上半段表缩放到 `user-accessible-max-nits` |
| 温控限幅来源与分层 | `MiniAppleARMBacklight.cpp` 读 `annibale_battery_temperature()`（后续接 `pm8550_display_therm` `0x149`），按 K90 原厂 36～45 °C 档位限幅，并与用户态 `brightness-nits-cap`／`BLNitsCap` 取最小值 | 在 `annibale_cpufreq.c` 用 CPU 70／75 °C 限幅 | 遵守[温控设计 §4.6](2026-12-20-thermal-clpc-design.md#46-背光充电和其他动作)，避免 CPU 结温误限或烤屏漏限，同时打通 CoreBrightness 原生 cap |
| 逐帧 EDR 像素补偿 | 在 `flip_program()` 单次 `CTL_FLUSH` 内原子下发 DPU 颜色缩放／LM 系数，不改动 `MiniFramebufferDim.inc` | 复用 `MiniFramebufferDim.inc` | `MiniFramebufferDim.inc` 禁用静止降刷与息屏休眠、拒绝双图层直扫且存在异步刷 `LM` 的单帧闪变 |

## 4. S7 设计：类型 7 通知（RelbufInfo）与刷新收尾

### 4.1 现状边界与放弃类型 5 VSync 的原因

`23G90` `QuartzCore` 显示初始化路径（`0x1840A1124`）只注册三类通知：类型 3（`IOMobileFramebufferFrameInfo`，回调 `0x183f33a44`）、类型 7（`IOMobileFramebufferRelbufInfo`，回调 `0x183f6c6b4`），以及 `[display+0x7347] == 1` 时的类型 0（`HotPlugDetect`）。类型 5（`kFBNotifyVSync`）在 `23G90` 无订阅者，真机 `vsync_ticks` 与 `vsync_sent` 长期为 0。

硬件 TE 采集已经在 `MiniFramebufferFrameInfo.inc` 中以低 16 位 `INTF_TEAR_INT_COUNT_VAL` 落地，不需要新增 TE 中断，也不应改动 `vsync()` 或让它触碰锁存状态 `flip_latch()`。

### 4.2 类型 7 通知契约（23G90 实测反汇编）

`IOMobileFramebuffer.framework` 与 `QuartzCore.framework` 实测反汇编给出类型 7 通知的完整契约。

1. 能力门控：`IOMobileFramebuffer` 注册函数 `0x2294ba174` 先调 `0x229498948` 查询服务 IORegistry 属性 `SupportRelbufInfoCb`（32 位 `OSNumber` 非 0）。属性缺失或为 0 时直接返回不支持，QuartzCore 退回纯心跳定时。
2. 注册与反注册：`SupportRelbufInfoCb` 为非 0 时，用户态经既有选择器 `kFBMethodNotifications`（`type = 7`，`in[0] = callback`，`in[1] = refcon`，`in[2] = 7`）开启或关闭；端口经 `registerNotificationPort(..., type = 7, ...)` 登记。
3. 线格式（`0x229494aec`）：跳板强制校验 `scalarCount == 5`（`cmp w3, #5`），否则直接丢弃。五个 `io_user_reference_t` 标量按如下布局解码，跳板使用 `orr x21, x8, x9, lsl #32` 与 `orr x22, x10, x8, lsl #32` 拼装，因此 `args[1..4]` 的高 32 位必须清零：
   - `args[0]`：`swap_id`（低 32 位有效）。
   - `args[1]`、`args[2]`：`t1` 低 32 位、高 32 位（64 位 `mach_continuous_time` 刻度，表示缓冲释放／锁存时刻）。
   - `args[3]`、`args[4]`：`t2` 低 32 位、高 32 位（64 位 `mach_continuous_time` 刻度，表示通知完成／投递时刻）。
4. 消费语义（`QuartzCore 0x183f6c6b4` 与 `0x183f6c2bc`）：
   - `[display + 0x737e] == 1`（连续时钟模式，与类型 3 一致）时，回调调 `mach_get_times` 把 `t1`、`t2` 减去 `(cont - abs)` 转为绝对时间，在 `[display + 0x65e0..0x65e8]` 中按 `swap_id` 写入 `[swap_record + 0xc8] = (t1, t2)`。
   - 回调以释放序 `stlr` 把 `t1` 写入 `[display + 0x7328]`，并唤醒条件变量 `[display + 0x72f8]`。
   - 主渲染唤醒前调用 `0x183f6c2bc(display, deadline_abs)`（位于 `0x183f486c8`）：若 `last_t1 + 0.75 ms > deadline_abs` 则立即返回，否则在条件变量上等待至多 `deadline_abs - now`。
5. 时钟相位注意：`MiniFramebufferFrameInfo.inc` 的类型 3 `Presentation_time` 相对 TE 提前了 `gFrameInfoLeadUs = 5000 µs`（`shown = info->taken - lead`），而实际 `noteLatch()` 发生在 TE 附近（距下一帧 `deadline_abs` 约 3.33 ms）。因此 `t1` 与 `deadline_abs` 的相位必须先经实机观测确认：`t1` 候选为硬件锁存时刻 `absolutetime_to_continuoustime(latched)`，并与 `t1 = shown` 方案在 R2 单变量对比唤醒延迟和帧率，确认收益前默认 `fb_relbuf=0`。

### 4.3 内核实现落点与锁序

- `MiniIOMobileFramebuffer.cpp`：新增常量 `kFBNotifyRelbufInfo = 7`；在 `IOMobileFramebuffer::start()` 内，若 `gFBRelbuf != 0` 则调用 `setProperty("SupportRelbufInfoCb", 1, 32)`。
- `MiniFramebufferFrameInfo.inc`：
  - 新增 `relbufInfoClient(IOMobileFramebufferUserClient * client, bool on)`，复用 `fFrameInfoLock` 维护独立订阅槽（与类型 3 隔离，互不影响开关状态）。
  - 新增 `relbufInfoDone(uint32_t swap, uint64_t t1_abs, uint64_t t2_abs)`，在 `noteLatch()` 与未上屏回退路径中随 `frameInfoDone()` 同步调用，把 `t1_abs`／`t2_abs` 转为 `mach_continuous_time()` 后组装 5 个高 32 位清零的标量，在锁外调用 `client->relbufInfo(swap, t1_cont, t2_cont)`。
  - 若 `t1_abs == 0`（如丢弃或未变化帧），用当前 `mach_absolute_time()` 兜底，保证 `t1 <= t2` 且单调。
- `MiniFramebufferUserClient.inc`：
  - 新增 `IOMobileFramebufferUserClient::relbufInfo(uint32_t swap, uint64_t t1, uint64_t t2)`：在 `fLock` 下拷贝 `fPorts[kFBNotifyRelbufInfo]`、`fCallbacks[...]`、`fRefcons[...]`，对端口 `ipc_port_copy_send`，解锁后发送 5 标量 `sendAsyncResult64WithOptions(..., kIOUserNotifyOptionCanDrop)` 并释放端口引用（遵守[电源与休眠设计](2026-12-21-power-sleep-usb-design.md)的锁外发送约定）。
  - 在 `kFBMethodNotifications`（`:315`）处理 `in[2] == kFBNotifyRelbufInfo`，并在 `clientClose()`（`:33`）自动退订。
- 锁序：`fFrameInfoLock` 内只拷贝客户端指针列表并引用计数，投递前释放 `fFrameInfoLock`；`relbufInfo()` 内获取 `fLock` 拷贝端口，锁外发送，杜绝与 `fLock`／`fSwapLock` 交叉持锁。

### 4.4 诊断出口与宿主测试

- `MiniFramebufferSysctls.inc`：新增读写 sysctl `kern.annibale.fb_relbuf`（反映开关状态，启动期由 boot-arg `fb_relbuf` 决定是否发布 `SupportRelbufInfoCb`），在 `kern.annibale.display_activity` 追加 `relbuf_clients`、`relbuf_sent`、`relbuf_dropped`。
- 宿主测试：扩展 `hackios-xnu-kernel/tools/tests/test-fb-frame-info.py`，覆盖 5 标量 32 位掩码编解码（含 64 位高位非零值，验证 `x8 | (x9 << 32)` 还原无污染）、订阅／退订／`clientClose()` 清理、端口缺失不发送、`t1 <= t2` 单调性，以及 `fb_relbuf=0` 时不发布 `SupportRelbufInfoCb`。

### 4.5 验收判据

| 项 | 判据 |
|---|---|
| 协议协商 | `fb_relbuf=1` 时 QuartzCore 自动订阅类型 7，`relbuf_clients >= 1`，无 `0xe00002c7` 报错；`fb_relbuf=0` 时不订阅且行为与基线一致 |
| 投递计数 | 主屏翻页 10 秒，`relbuf_sent` 增量与 `frame_info_sent` 增量一致，`relbuf_dropped == 0` |
| 帧率与功耗 | 主屏翻页稳定段保持 119.5～120.0 fps，无掉帧、无渲染线程卡顿，待机静止降刷与息屏停刷不退化 |
| 生命周期 | 注销客户端或重启 `backboardd` 后 `relbuf_clients` 归零，无悬空指针或端口泄漏 |

## 5. P19 设计：HBM、渐变诊断、EDR 与温控限幅

### 5.1 DBV 量程与 HBM 写入方式

K90 主屏 `qcom,mdss_dsi_p11_42_0d_0a_dsc_cmd` 使用连续 14 位 `DCS 0x51`（`5 .. 0x3fff`），DDIC 内部按 13 点 DBV 分段表自动衔接正常档与 HBM 区间，不存在独立的 HBM 模式切换命令。此前误认为命令对的 `51 34 bc` 与 `51 15 54` 只是原厂预设亮度值，严禁在跨档时插入。

- 正常档（`fb_hbm=0`，当前默认）：`dcs_write()` 仍钳在 `DCS_PANEL_MIN (5)` 与 `DCS_PANEL_NORMAL_MAX (0x1a5e)` 之间。
- 放开 HBM 后（`fb_hbm=1`，须满足 §5.4 准入条件与 §5.5 温控前提）：`dcs_max()` 返回标定上限 `0x34bc`（13500，对应 §5.4 实测 1999.71 nits），`dcs_write()` 直接写 2 字节大端 `51 hi lo`。
- 校验与回退：`dcs_write_checked()` 对首次进入 `> 0x1a5e` 的前 8 次变更读回 `0x52`；若面板回读值与目标偏差超过容差（如被 DDIC 钳回 `0x1a5e` 或拒绝），递增 `dcs.hbm_rejected`，记录日志并退回 `0x1a5e` 上限。
- 并发与休眠边界：所有 `DCS 0x51`／`0x52`／`0x54` 均在 `dcs.lock` 内执行；处于 `panel.asleep` 或 `panel.dark` 时只更新 `dcs.wanted` 不写总线；处于 `still_paused()` 时走既有 `still_paused() || flip_resume_probe_locked(...)` 路径，不破坏静止省电与亮屏恢复。

### 5.2 面板硬件渐变诊断（0x54）与 DD=0 默认策略

UEFI 初始化序列（`Panel_xiaomi_p11_42_0d_0a_dsc_cmd.xml:348`）末尾发送 `39 53 20`（`BCTRL=1`、`DD=0`、`BL=0`）与 `39 51 00 00`。开启 DDIC 多帧硬件渐变（`53 28`，`DD=1`）会平滑掉 CoreBrightness 自身按 120 Hz 发送的淡入淡出步进，并在启用逐帧同步 EDR 时破坏单帧亮度对齐。

- 只读诊断（默认执行）：在 `MiniFramebufferDCS.inc` 启动自检（读 `0x0a` 与 `0x52` 的同一处，持有 `dcs.lock`）追加一次 `dcs_read(0x54)`（MIPI DCS Get CTRL Display），保存至 `dcs.ctrl_display` 并通过 `kern.annibale.display_activity` 输出（`ctrl=0x..`，解析 bit 5 BCTRL、bit 3 DD、bit 2 BL）。
- 默认保持 `DD=0`：内核默认不发 `53 28`，维持当前逐帧直写行为。
- 可选试验开关：`fb_dim_dcs=1`（默认 `0`）仅在 `fb_frame_nits=0` 时生效，在首次有效 `0x51` 前发送一次 `15 00 00 00 00 00 02 53 28`（短包），并再读 `0x54` 校验 DD=1；若同时设置 `fb_frame_nits=1`，忽略 `fb_dim_dcs` 并记录日志提示互斥。

### 5.3 EDR 能力发布与滑杆曲线对齐

根据 `23G90` `BrightnessControl`（`BCAppleBacklightBrtControl initWithService:`，`0x2294cf760..0x2294cfcfc`）与 `CoreBrightness`（`loadFixedFloat:toDestination:`，`0x1e2651088`；`0x1e272d534`；`0x1e2742bb8`）反汇编，以及 `DeviceTree.v57ap.bin` `/backlight` 实值，下表列出四个 EDR 能力键的契约。

| 键名 | 必选类型与字节序 | 读取方与校验 | 取值（HBM 开启后） |
|---|---|---|---|
| `user-accessible-max-nits` | 4 字节小端有符号 16.16 定点 `OSData` | `BrightnessControl` 与 `CoreBrightness`（`CFDataGetLength == 4`） | SDR 用户上限（776.64 nits） |
| `edr-max-nits` | 4 字节小端有符号 16.16 定点 `OSData` | `BrightnessControl` 与 `CoreBrightness` | `1999.71` nits（§5.4 表项 `[39]`，`0x07cfb5c2`） |
| `EDRPotentialHeadroom` | 4 字节小端有符号 16.16 定点 `OSData` | `BrightnessControl`（`NSData` len >= 4） | `2.5748`（`1999710 / 776640`，16.16 定点 `0x00029327`） |
| `EDRReferenceHeadroom` | 4 字节小端有符号 16.16 定点 `OSData` | `BrightnessControl`（向 8 字节清零栈槽拷 4 字节 `NSData`） | `2.5748`（满 SDR 基准参考余量） |

发布 `OSNumber` 会被 `isKindOfClass:[NSData class]` 与 `CFDataGetTypeID()` 直接拒绝。封装辅助函数 `publish_fixed16(service, key, millinits)`，按 `int32_t v = (int32_t)(((uint64_t)millinits << 16) / 1000)` 写入 4 字节 `OSData`。

`BrightnessMilliNits` 与营销表必须匹配 CoreBrightness 缩放公式（`0x1e274309c..0x1e274313c`）。

- `BrightnessMilliNits.max`（即 `lMaxPanel`／`lMaxProduct`）高于 `user-accessible-max-nits` 时，CoreBrightness 对营销表上半段（`i = N/2 .. N-1`）乘以 `1.0 + t * (userAccessibleMax / panelMax - 1.0)`（`t = (i - N/2) / ((N-1) - N/2)`），使滑块 1.0 精确落在 `user-accessible-max-nits`（776.64 nits），EDR 余量由 `CBEDR` 在 `user-accessible-max-nits .. edr-max-nits` 之间按需抬升。
- 若直接抬高 `lMaxPanel` 到 HBM 峰值而营销表末端仍留在 776.64 nits，CoreBrightness 会把滑块 1.0 误压成 `776.64 * (776.64 / HBM_max)`（例如 2000 nits 下跌至 301.6 nits）。
- 对应规则为：`fb_hbm=0` 时保持现有 `kBLMilliNitsMax = 776640`、21 点 SDR 营销表与不发布大于 1.0 的 EDR 余量；`fb_hbm=1` 时，`BrightnessMilliNits.max`、`lMaxPanel`、`lMaxProduct` 与 `edr-max-nits` 同步抬升到标定 HBM 上限，`backlight-marketing-table` 末端同步生成到 HBM 上限（使 CoreBrightness 上半段缩放后重新落回 776.64 nits），同时 `MiniAppleARMBacklight.cpp` 内部的 `millinits_to_slider16()` 保持反算 SDR 区间 `1..776.64` nits 并在 `> 776.64` nits 时钳至 `65536`。

### 5.4 nits 标定缺口与阶段 0

SE6 升压旁路与面板亮度分开处理。两份 K90 树都只给 HL7603 配置普通阈值，缺少原厂 HBM 回调所查的 `support_hbm`。本板在 HBM 开关和恢复流程中保持 SE6 不变。标定时记录面板供电与温控条件，如有供电异常先回正常亮度，再按[外设设计 §9](2026-12-20-nonstandard-peripherals-design.md#9-供电与音频功放)复核。异板需要重新核对该属性、实际电路和阈值来源。

2026-12-25 的 `f7cbf2d8` 已从 K90 官方 OTA（`odm/etc/display/mdss_dsi_p11_42_0d_0a_dsc_cmd_bl.json`）导入前 33 点实测 DBV→nits 映射（DBV `5..6750` 对应 `1..776.64` nits），并经反编译 `libmiBrightness.so` 的 `RemapDBV` 确认原厂在表项间线性插值，见[更新对照 §4.4](../analysis/2026-12-25-unixnu-changelog-review.md#44-亮度曲线与扬声器音色p19m3)。

2026-12-27 已从同一份 OTA 配置（`RemapPointNum = 40`、`RemapThreshold = 13500`、`RemapThresholdZone3 = 800.0,2000.0,6750,13500`）提取出剩余 7 点 HBM 区间实测映射，并对照同包 `display_id_4630947238302509459.xml` 核对上限。下表列出从 SDR 上限锚点 `[32]` 到全屏 HBM 上限 `[39]` 的完整映射。

| 表项索引 | DBV（十进制／十六进制） | 实测亮度（nits） | 毫尼特（millinits） | 区间与用途 |
|---|---|---|---|---|
| `[32]` | `6750`（`0x1a5e`） | `776.64` | `776640` | SDR 上限锚点（已合入 `kBLPanel[33]`） |
| `[33]` | `7644`（`0x1ddc`） | `908.53` | `908530` | HBM 区间（Zone 3） |
| `[34]` | `8316`（`0x207c`） | `1010.82` | `1010820` | HBM 区间 |
| `[35]` | `9632`（`0x25a0`） | `1224.48` | `1224480` | HBM 区间 |
| `[36]` | `10744`（`0x29f8`） | `1412.56` | `1412560` | HBM 区间 |
| `[37]` | `11820`（`0x2e2c`） | `1614.98` | `1614980` | HBM 区间 |
| `[38]` | `12784`（`0x31f0`） | `1817.18` | `1817180` | HBM 区间 |
| `[39]` | `13500`（`0x34bc`） | `1999.71` | `1999710` | 全屏持久 HBM 上限（`RemapThreshold`） |

`display_id_4630947238302509459.xml` 的对应节点为 `0.411976560 -> 800 nits`（`6750 / 16383`）、`0.824014162 -> 2000 nits`（`13500 / 16383`）与 `1.0 -> 3500 nits`（局部窗口峰值，未写入 40 点全屏表），`sdrHdrRatioMap` 允许的最大 HDR 比例为 `8.0`。由此确定轨 3 放开 `fb_hbm=1` 时的标定参数，不再沿用 `qcom,mdss-dsi-panel-peak-brightness = 0x1e84800` 推算 3200 nits。

1. 全屏 HBM 上限固定在 `kBLValueHBMMax = 0x34bc`（13500），对应 `kBLMilliNitsHBMMax = 1999710`（1999.71 nits）；`13500..16383` 属于小窗口瞬时峰值，不纳入全屏 HBM 量程。
2. `fb_hbm=1` 时的四个 16.16 `OSData` 能力键取值为：`user-accessible-max-nits = 776.64`（`776640 mn`）、`edr-max-nits = 1999.71`（`1999710 mn`）、`EDRPotentialHeadroom = 2.5748`（`1999710 / 776640`，16.16 定点 `0x00029327`）、`EDRReferenceHeadroom = 2.5748`。
3. 放开 `> 0x1a5e` 的准入条件保持不变：须先在真机完成 `0x54` 控制寄存器读回、33 点 SDR 曲线实机观感与 §5.5 板温限幅验收，再经用户明确确认后才解除 `DCS_PANEL_MAX = 0x1a5e` 钳制。

### 5.5 温控限幅与原生 cap 消费

依据[温控设计 §4.6](2026-12-20-thermal-clpc-design.md#46-背光充电和其他动作)与[亮度内核侧分析 §3、§5](../analysis/2026-11-30-ro-backlight-kernel.md)，背光限幅必须与板温／显示温区联动，严禁用 `annibale_cpufreq.c` 的 CPU 结温代替，也不修改 `annibale_cpufreq.c`。

1. 状态分层：在 `MiniAppleARMBacklight.cpp` 维护四个独立变量（均在 `bl.lock` 保护下）：
   - `bl.user_target_mn`：用户态最近一次请求的原始目标 millinits（不受限幅覆盖）。
   - `bl.user_cap_mn`：用户态通过 `AppleARMBacklight` 属性 `brightness-nits-cap`（16.16 定点 nits）与 `IOMobileFramebuffer` 属性 `BLNitsCap`（16.16 定点 nits）下发的动态上限，未设置或为 0 时视为无限制。
   - `bl.thermal_cap_mn`：内核板温／显示温区安全上限。
   - `bl.effective_mn = min(bl.user_target_mn, bl.user_cap_mn, bl.thermal_cap_mn)`（再钳入 `[kBLMilliNitsMin, activeMax]`）。
2. 温度源与档位：
   - 现阶段读取 `annibale_battery_temperature()`（`annibale_battery_state.c:18`，未知时返回 `-273` 不限幅）；待温控专题 T3 接入 `pm8550_display_therm`（PM8550 VADC `0x149`）后优先取显示温区与电池温区较高值。
   - 档位直接对照 K90 原厂 `common_multi_factor_thermal_brightness_control.xml`（[更新对照 §4.4](../analysis/2026-12-25-unixnu-changelog-review.md#44-亮度曲线与扬声器音色p19m3)）：`36 / 38 / 40 / 42 / 45 °C` 对应 `600 / 500 / 400 / 250 / 160` nits（升档触发，降 2 °C 回差恢复，去抖 1000 ms）；在 36 °C 以下不限制 SDR／HBM。
   - 在 `MiniAppleARMBacklight.cpp` 内使用低频 `thread_call`（例如 2 秒，仅亮屏期间运行，息屏取消，不引入休眠唤醒）周期刷新 `bl.thermal_cap_mn`：收紧时立即按 `bl.user_target_mn` 重算 `bl.effective_mn` 并写面板，温度回落后按 `bl.user_target_mn` 平滑恢复。
3. 原生用户态 cap 消费：
   - `AppleARMBacklight::setProperties()` 消费 `brightness-nits-cap`（`OSNumber` 无符号 16.16 定点 nits，按 `(val * 1000) >> 16` 转 millinits）。
   - `IOMobileFramebuffer::setProperties()` 消费 `BLNitsCap` 并转发 `MiniAppleARMBacklightSetCap()`。
   - 温控专题 T2 启用 `thermalmonitord` 后，CoreBrightness 既会自行降低 `CBEDR availableHeadroom`，也会下发 `brightness-nits-cap`／`BLNitsCap`，与内核安全上限同向收敛。
4. 诊断接口：新增只读 sysctl `kern.annibale.bl_nits_cap`，输出 `temp_c`、`thermal_cap_mn`、`user_cap_mn`、`user_target_mn`、`effective_mn`，以及可读写的测试注入开关（仅诊断用，默认关闭）供宿主测试与 R4 验证。

### 5.6 逐帧同步亮度与原生 EDR 补偿（默认关闭）

恢复原生 EDR 且不复现 G42 亮度跳变，必须完整实现苹果 `23G90` 逐帧同步亮度契约与 SM8750 DPU 12.0 硬件原子补偿。下述用户态地址与寄存器布局均经 `23G90` 共享缓存反汇编、K90 设备树及原厂 `msm_drm.ko` 二进制核实。

#### 5.6.1 MobileGestalt 声明与 QuartzCore 建链

1. `libMobileGestalt.dylib`（`0x1f1e80318` 经 `0x1b22abebc`）通过 `IODeviceTree:/core-brightness` 的 `syncdbv-supported`（4 字节 `OSData` `0x01000000`）判定 `DeviceSupportsFrameSynchronousBrightness`。`QuartzCore` 在 `0x18418bb10` 读取该键（支持 CFPref `SynchronousBrightnessTransactions` 覆盖），在 `0x184020470` 核对 `IsVirtualDevice`（K90 为 false）。
2. 内屏满足 `([display + 0x2a0] & 0x1c00) == 0` 且上述能力为真时，`QuartzCore`（`0x1840a1388..0x1840a13c8`）置 `[display + 0x7391] = 1` 并调用 `_IOMobileFramebufferSetBrightnessControlCallback`（`0x2294b94dc`），加载 `BrightnessControl.framework` 绑定能力字典中 `BuiltIn = true`（`0x2839d6240`）的 `BCAppleBacklightBrtControl`（`AppleARMBacklight` 已满足）。
3. K90 上 `[display + 0x389]` bit 4（`supports_edr`）已为 1；`[display + 0x7391] == 1` 时，`0x183efddac` 直接跳过 `libEDR`（`0x183f5d43c`）软件路径，由 `QuartzCore` 经 `SwapSet*` 逐帧下发亮度与 EDR 参数。
4. 参照 `GenericARMPE.cpp:247` 与 `AnnibaleBasebandClients.inc:936` 的内核既有模式，仅在 `fb_frame_nits=1` 时于 `MiniIOMobileFramebuffer::start()` 向 `gIODTPlane` 挂载 `/core-brightness` 并写入 `syncdbv-supported = 0x01000000`，同时在 `/backlight` 写入 `use-syncdbv = 0x01000000`；`fb_frame_nits=0` 时保持关闭。

#### 5.6.2 Swap 偏移、增量编码语义与内核锁存状态

`SwapBegin`（`0x229493a8c`）清零 `fb + 0x18` 起 `0x588` 字节，`SwapEnd`（`0x229494b8c`）将完整 `0x588` 字节送入内核；`miniFramebufferSwapPayload()` 返回 `input + 0x48`（`SWAP_ID` 位于 `swap + 0x50`，即缓冲 `+0x98`）。所有 `double` 字段均为 2 字节对齐，内核须按 `memcpy` 读取。

| 用户态 API（23G90 地址） | `fb` 对象偏移（flag / double） | `0x588` 缓冲偏移（flag / double） | 相对 `swap` 偏移 | QuartzCore 写入规则与调用址 |
|---|---|---|---|---|
| `SwapSetBrightness`（`0x2294952e8`） | `+0x36c`／`+0x376` | `+0x354`／`+0x35e` | `+0x30c`／`+0x316` | `0x183f54930..0x183f54990`：写 `sdr_nits * H_display`，相对 `[display+0x6b48]` 变化才置 flag |
| `SwapSetBrightnessLimit`（`0x2294babcc`） | `+0x371`／`+0x38e` | `+0x359`／`+0x376` | `+0x311`／`+0x32e` | `0x183f54ac0..0x183f54afc`：相对 `[display+0x6b50]` 变化才置 flag |
| `SwapSetDisplayEdr`（`0x2294953a4`） | `+0x372`／`+0x396` | `+0x35a`／`+0x37e` | `+0x312`／`+0x336` | `0x183f55b40..0x183f55bc8`：物理 `H_display >= 1.0`，相对 `[display+0x6740]` 变化才置 flag |
| `SwapSetDisplayEdrHeadroom`（`0x2294bac34`） | `+0x374`／`+0x3fe` | `+0x35c`／`+0x3e6` | `+0x314`／`+0x39e` | `0x183f55a40..0x183f55af0`：SDR 帧写 `1.0`、EDR 帧写 `H_display`，相对 `[display+0x6748]` 变化才置 flag |
| `SwapSetLayerEDRCompensation`（`0x2294bad60`） | `+0x554+9*l`／`+0x54c+9*l` | `+0x53c+9*l`／`+0x534+9*l` | 超出 `SWAP_SIZE` | `l = 0..3`，`QuartzCore` 无直接调用点，仍在 `SwapEnd` 截断前提取 |

因为四个显示级字段全部采用增量编码，内核必须在 `SwapEnd`（`MiniFramebufferUserClient.inc:245`）拷贝截断 `0x4b4` 之前提取全部 5 组字段写入伴随结构 `struct fb_swap_brightness` 并随 `fSwap[slot]` 入队，同时在 presenter 侧维护跨 swap 锁存状态。

- 锁存变量初值：`active_brightness_nits = 0`（未收到前不接管）、`active_brightness_limit_nits = 0`（无上限）、`active_display_edr = 1.0`、`active_headroom_hint = 1.0`。仅在伴随结构对应 flag 非 0 时更新对应字段。
- 线性光补偿比：每帧按 `gain_linear = (active_display_edr > 1.0) ? clamp(active_headroom_hint / active_display_edr, 0.0, 1.0) : 1.0` 计算；若同时收到 `layer_edr_comp[l]`，记录诊断计数并参与范围校验。
- 面板 DBV 仲裁：收到首帧带 `SwapSetBrightness` 标志的 swap 后，`bl_arb` 让出面板写入权，同一刷新周期的面板 DBV 按 `min(active_brightness_nits, active_brightness_limit_nits, bl.user_cap_mn, bl.thermal_cap_mn)` 经 `dcs_write()` 写入，`AppleARMBacklight` 仅维护注册表状态与 cap。

#### 5.6.3 SM8750 DPU 12.0 DSPP PCC v6.0 原子硬件补偿

`MiniFramebufferDim.inc` 拒绝 `staged != 1`（破坏 `fb_direct=1` 灵动岛双图层）、在 `dim.ready` 为真时禁用静止降刷与息屏休眠，且异步刷 `LM`，不得复用。逐帧 EDR 像素补偿在 `flip_program()`（`MiniFramebufferFlip.inc:344`）的单次 `CTL_FLUSH` 内直接原子编程 SM8750 DPU 12.0 `DSPP_PCC`（v6.0）。

1. 硬件地址与活动通路（核对 `annibale.dts.gz` 与 `MiniFramebufferFlip.inc`）：
   - `DSPP(n) = MDSS + 0x55000 + 0x2000 * n`（即 `FLIP_MDP + 0x54000 + 0x2000 * n`，`n = 0..3`，均位于已映射 `FLIP_MDSS_SIZE = 0x94000` 内），与 `LM(n)` 一一对应。
   - 初始化时读取 `CTL_LAYER_ACTIVE`（`FLIP_CTL(flip.ctl) + 0x130`）低 4 位枚举活动 `DSPP` 掩码（K90 开机由 `ctl0` 驱动 `lm0`/`lm1`，对应 `DSPP_0` `0x55000` 与 `DSPP_1` `0x57000`）。
2. PCC v6.0 寄存器表（核对 `annibale.dts.gz` `qcom,sde-dspp-pcc = <0x1700 0x60000>` 及 K90 原厂 `msm_drm.ko` `dspp_pcc` `0x10273c`、`sde_setup_dspp_pccv4` `0xec254`、`reg_dmav1_setup_dspp_pcc_common` `0xdb868`、`reg_dmav1_setup_dspp_pccv5` `0xdbfec`）：
   - PCC v5.0／v6.0 与 v4 共用同一组 34 个寄存器，基址 `PCC_BASE(n) = DSPP(n) + 0x1700`，系数格式为有符号 `s3.15` 定点（`1.0 = 0x8000 = 32768`）。
   - `+0x00`：`PCC_EN`，写 `0` 关闭直通，写 `1` 使能（bit 16 `0x10001` 为 `PCC_BEFORE` 控制位，默认写 `1`）。
   - `+0x04..+0x84`：共 33 个系数寄存器（11 组多项式项，每组按 R／G／B 三通道占 `+0/+4/+8`）：常数项 `C` 位于 `+0x04/+0x08/+0x0c`；一次项对角 `R.r / G.g / B.b` 位于 `+0x10 / +0x20 / +0x30`（组基址 `R +0x10`、`G +0x1c`、`B +0x28`）；二次项对角 `RR.r / GG.g / BB.b` 位于 `+0x64 / +0x74 / +0x84`（组基址 `RR +0x64`、`GG +0x70`、`BB +0x7c`）；其余交叉项与常数项写 `0`。
3. SM8750 分层刷新掩码（核对 K90 原厂 `msm_drm.ko` `sde_ctl_parse_dt` `0xf8ea0..0xf8f68`、`sde_hw_ctl_update_bitmask_dspp_subblk` `0x109da4`、`sde_hw_ctl_trigger_flush_v1` `0x107d68`、`_dspp_pcc_install_property` `0xc48c8`、`_sde_cp_dspp_flush_helper` `0xc3880` 与 `dspp_sub_blk_flush_tbl` `.rodata+0x827f4`）：
   - DPU 12.0 开启 CTL 能力 bit 6（`SDE_CTL_DSPP_SUB_BLOCK_FLUSH`），禁止使用旧版 `CTL_FLUSH BIT(13+n)`。
   - PCC 对应 `feature = 1 -> dspp_sub_blk = 2 -> dspp_sub_blk_flush_tbl[2] = 4`（`BIT(4) = 0x10`）。每个活动 `DSPP(n)` 更新系数或 `PCC_EN` 后，先写 `CTL_DSPP_n_FLUSH`（`FLIP_CTL(flip.ctl) + 0x13c + 4*n`）`= (1u << 4)`，再在 `flip_program()` 同一条 `CTL_FLUSH`（`+0x018`）写操作中并入 `BIT(29)`（`0x20000000`），与 `SSPP` 地址切换在同一个 TE 边界原子锁存。
   - `gain_linear >= 1.0` 时写 `PCC_EN = 0`（并触发一次上述 flush）切回硬件直通，减少额外算力开销；后续连续直通帧不再重复置 `BIT(29)`。
4. 传输曲线与色彩域处理：
   - DSPP 管线内 `PCC` 位于 `IGC v5.0`（`+0x1260`，EOTF）之后、`GC v2.0`（`+0x17c0`，OETF）之前。UEFI 保持 `IGC`/`GC` 旁路时，输入 `PCC` 的像素处于 sRGB／P3 非线性编码域；直接乘 `gain_linear` 会导致画面偏暗，仅做一次编码域缩放 `V' = oetf(gain_linear) * V` 在 5% 暗灰（`H = 2.575`）会产生 +16.6% 相对亮度误差。
   - 优先使用 PCC 硬件二阶对角多项式 `V' = a * V + b * V^2`（`C = 0` 保证黑电平保持为 0，`a + b = srgb_oetf(gain_linear)` 保证白点无误差，无需写入 `IGC`/`GC` 查找表）：在 `H = 1.2..2.575` 区间，10%～100% 亮度相对误差控制在 `<= 1.82%`（`H = 1.2` 时 `<= 0.30%`，`H = 2.0` 时 `<= 1.27%`）。若实机需要更严格的 1% 暗部线性度，再启用一次性 `IGC`/`GC` sRGB 查找表并改由 PCC 一次项直接乘 `gain_linear`。
5. 实机硬件探针前置门控与退出清理：
   - K90 原厂 `msm_drm.ko` `dspp_pcc`（`0x10279c`）对 PCC v5.0／v6.0 只接 `reg_dma`（`qcom,sde-reg-dma-off = <0x00 0x800>`、`trigger = 0x119c`），未注册 CPU 直写回退；主线 Linux `dpu_hw_dspp.c` 则直接经 CPU MMIO 写入相同偏移。
   - 轨 3 实施前须在真机执行一次单变量只读与单帧探针：读取 `DSPP_{0,1}` 的 `IGC`（`+0x1260`）、`PCC_EN`（`+0x1700`）与 `GC`（`+0x17c0`）初值，并验证 CPU MMIO 写 `DSPP_{0,1} + 0x1700` 配合 `CTL_DSPP_{0,1}_FLUSH = 0x10` 与 `CTL_FLUSH |= (1u << 29)` 能否在下个 TE 清零并生效；若硬件强制要求 `reg_dma`，再按 `qcom,sde-reg-dma-*` 补最小提交路径。Night Shift 与 True Tone（`IOMobileFramebufferSetMatrix`/`GetMatrix` selector 55/54）对应的独立硬件 PCC 接入与 `fb_pcc` 开关见 [Wave 5 轨 I4 硬件色彩矩阵分析](../analysis/2026-12-27-wave5-hardware-pcc-color-matrix.md)。
   - `MiniIOMobileFramebufferQuiesce()` 与 `MiniIOMobileFramebufferPowerOff()` 返回 loader 或关机前，若曾使能 PCC，必须将活动 `DSPP(n)` 的 `PCC_EN` 置 `0` 并同步 `CTL_DSPP_n_FLUSH = 0x10`、`CTL_FLUSH |= (1u << 29)` 等 `flip_taken()` 确认锁存。
6. 止血文件收尾：待 R5 验收通过后，移除 `hackios-xnu-userland/userland/var/preferences/com.apple.libEDR.plist`，并在后续开机清理已有数据卷中的该文件。

### 5.7 验收判据

| 层级 | 判据 |
|---|---|
| 33 点 SDR 基线 | 滑块 0～1 对应 DBV `5..0x1a5e`（1～776.64 nits），50% 约 155 nits，`0x52` 回读一致，息屏再亮屏亮度保持 |
| `0x54` 诊断 | `display_activity` 正常输出 `ctrl` 十六进制值，默认确认 `DD=0`、`BCTRL=1` |
| 温控与 cap | 温度跨 36／38／40／42／45 °C 时 `bl_nits_cap` 与面板亮度同步降档，回落 2 °C 后恢复用户目标且无抖动；用户态写 `brightness-nits-cap`／`BLNitsCap` 生效 |
| HBM 与能力字典 | `fb_hbm=1` 时跨 `0x1a5e` 直接写目标 DBV、`dcs.hbm_rejected == 0`；`capabilities` 中 `MaxNits == 776.64`、`MaxNitsPanel == MaxNitsEDR == HBM 上限`、`EDRPotentialHeadroom > 1.0`；用户滑块 1.0 仍稳定落在 SDR 上限 |
| 逐帧同步与 EDR | `DeviceSupportsFrameSynchronousBrightness == true`，Swap 5 组字段解析命中，桌面与设置／应用间切换亮度差 <= 2%，G42 1.2 倍跳变不复现 |

## 6. 分轨实现顺序与文件所有权

为避免与并行工作流冲突，实现分为三条独立轨道，并明确文件所有权边界：

| 轨道 | 范围 | 拟改文件 | 前置条件与协作边界 |
|---|---|---|---|
| 轨 1（S7，Wave 2 已实现待真机验收） | 类型 7 `RelbufInfo` 通知与宿主测试 | `MiniFramebufferFrameInfo.inc`、`MiniFramebufferUserClient.inc`、`MiniIOMobileFramebuffer.cpp`、`MiniFramebufferSysctls.inc`、`tools/tests/test-fb-frame-info.py` | 不触碰 Wave 1 已改文件（`MiniFramebuffer{Direct,Flip,Pacing,Still}.inc`）；默认 `fb_relbuf=0`，待 R2 单变量验收 |
| 轨 2（P19 预备，Wave 2 已实现待真机验收） | `0x54` 读回诊断、板温限幅、原生 `brightness-nits-cap`／`BLNitsCap` 消费、`OSData` 16.16 发布辅助与宿主测试 | `MiniAppleARMBacklight.cpp`、`MiniAppleARMBacklightCap.inc`、`MiniFramebufferDCS.inc`、`MiniFramebufferSysctls.inc`、`MiniIOMobileFramebuffer.cpp`（转发 `BLNitsCap`）、`tools/tests/backlight_fixture.cpp`、`tools/tests/test_challenger_m6_backlight.py` | 不修改 `annibale_cpufreq.c`；T3 `annibale_spmi_adc5.h`（`pm8550_display_therm` `0x149`）落地后仅替换温度读取回调 |
| 轨 3A（P19 温控限幅 HBM 与 DCS 渐变加固，Wave 13 已实现待真机 R4 验收） | 写入已提取的 7 点 OTA HBM 曲线（40 点至 `0x34bc`／`1999.71` nits）、`fb_hbm` 开关（强制依赖 `bl_thermal_cap=1` 且未知温度回落 SDR）、四项 16.16 `OSData` EDR 能力键与营销表上半段逆映射、NVRAM 仅保存 SDR、DCS `0x52` HBM 回读自动回退及 `fb_dim_dcs` 退出恢复 `53 20` | `MiniAppleARMBacklight.cpp`、`MiniAppleARMBacklightCap.inc`、`MiniFramebufferDCS.inc`、`MiniFramebufferFlip.inc`、`MiniFramebufferSysctls.inc`、`tools/tests/backlight_fixture.cpp`、`tools/tests/test_challenger_m6_backlight.py`、`tools/tests/test-fb-dcs-hbm.py` | 默认 `fb_hbm=0` 保持 SDR `0x1a5e`；同时完成轨 1 `frameInfoDone()` 锁外投递与类型 3 端口引用计数加固，以及轨 I4 硬件 PCC 静态屏唤醒与末尾帧延迟刷新加固 |
| 轨 3B（P19 逐帧 EDR，设计定稿待解锁） | `/core-brightness` 节点、`SwapEnd` 5 组字段提取与增量锁存、原子 `DSPP_PCC` 补偿与移除 `com.apple.libEDR.plist` | `MiniFramebufferSwap.h`、`MiniIOMobileFramebuffer.cpp`、`MiniFramebufferUserClient.inc`、`MiniFramebufferFlip.inc`、`MiniFramebufferPCC.inc`、`userland/var/preferences/com.apple.libEDR.plist` | 纯整数基础件已落于 `MiniFramebufferTrack3.h`（`test-fb-track3-pcc.py` 通过）；待 R1～R4 真机确认并获用户同意后接通 |

所有修改文件遵守 `AGENTS.md` §2 单文件 <= 1200 行上限；当前 `MiniIOMobileFramebuffer.cpp` 为 1191 行，新增逻辑须放进 `MiniFramebufferPCC.inc` 或对应 `.inc` 文件，防止该文件超限。

## 7. 开关与回退

| 开关 | 默认 | 作用 |
|---|---|---|
| `fb_relbuf` | `0` | 置 `1` 发布 `SupportRelbufInfoCb` 并发送类型 7 通知；R2 验收稳定后再评估默认开启 |
| `fb_hbm` | `0` | 放开 `> 0x1a5e` HBM 量程与 EDR 能力键；阶段 0 标定、轨 2 温控与用户确认后改默认 |
| `fb_frame_nits` | `0` | 挂载 `/core-brightness` `syncdbv-supported=1` 并启用逐帧同步亮度与原子 EDR 补偿 |
| `fb_dcs` | `4` | 既有 DCS 调光等级，`4` 为实际写入 |
| `fb_dim_dcs` | `0` | 仅在 `fb_frame_nits=0` 时允许试验补发 `53 28`（DD=1）；`0` 保持 UEFI 默认 `DD=0` |

| 风险 | 回退方式 |
|---|---|
| `RelbufInfo` 唤醒相位引入掉帧或额外唤醒 | `fb_relbuf=0` 立即关闭 `SupportRelbufInfoCb`，退回已验收的类型 3 `FrameInfo` |
| HBM DBV 被面板拒绝或供电异常 | `dcs.hbm_rejected` 计数并钳回 `0x1a5e`；`fb_hbm=0` 完全回退 SDR 区间 |
| 板温限幅在边界附近反复跳变 | 2 °C 滞回与 1000 ms 去抖；按 `user_target_mn` 无损恢复 |
| 逐帧亮度与 `bl_arb` 冲突或画面偏色 | `fb_frame_nits=0` 退回 `AppleARMBacklight` 主写与 `com.apple.libEDR.plist` 止血态 |
| `fb_dim_dcs=1` 导致过渡延迟或闪烁 | `fb_dim_dcs=0` 保持 `DD=0`，仅保留 `0x54` 诊断 |

## 8. 验收轮次

| 轮次 | 对应轨道 | 内容 | 核心观测项 |
|---|---|---|---|
| R1 | 轨 2（只读与 SDR 基线） | 33 点 SDR 曲线实机验收、`0x54` 读回与当前 `capabilities` 日志 | 50% 亮度观感、`ctrl` 寄存器的 BCTRL／DD 位、`0x52` 回读、息屏恢复 |
| R2 | 轨 1（S7 单变量） | `fb_relbuf=1` 与 `0` 对照 | `relbuf_clients`、`relbuf_sent`、`relbuf_dropped`、翻页帧率（119.5～120.0 fps）与静止降刷 |
| R3 | 轨 2（温控单变量） | 板温限幅与用户态 `brightness-nits-cap`／`BLNitsCap` | `kern.annibale.bl_nits_cap` 各档降额与回差恢复，无亮度抖动 |
| R4 | 轨 3（HBM 单变量） | 写入已提取的 7 点 HBM 曲线并启用 `fb_hbm=1`（`fb_frame_nits=0`） | `capabilities` 四个 16.16 键（`edr-max-nits == 1999.71`、`EDRPotentialHeadroom == 2.5748`）、滑块 1.0 落在 776.64 nits、跨 `0x1a5e` 无闪亮且 `dcs.hbm_rejected == 0` |
| R5 | 轨 3（逐帧 EDR 单变量） | 先过 `DSPP_{0,1}` PCC MMIO 探针，再启用 `fb_frame_nits=1` 与移除 `com.apple.libEDR.plist` | `DeviceSupportsFrameSynchronousBrightness == true`、5 组 swap 字段计数、`CTL_DSPP_{0,1}_FLUSH` 原子锁存、桌面与应用切换亮度差 <= 2% |

每轮保持一轮一个变量，留存 `render-report.txt`、`kern.annibale.display_activity`、`kern.annibale.bl_nits_cap` 读数与截图；原始串口日志保存在 Git 忽略的本地目录。
