# K90 显示：硬件 VSync 与 HBM／EDR 亮度详细设计（2026-12-20）

跟进：`S7`（[图形待办](../backlog/graphics.md)）与 `P19`（[外设待办](../backlog/platform.md)）。适用版本：XNU 12377（`k90-port`）+ 原版 iOS 26.6.2（`23G90`，iPhone18,3／V57AP）。文档性质：只读静态分析与实现设计，未改动任何代码。

## 1. 目标与范围

本文把两个已定因、尚未实现的事项合成一份可执行设计：面板逐帧硬件 VSync 通知（`S7`），以及 HBM 高亮区间、面板硬件渐变与 EDR 能力发布（`P19`）。两项共用 DSI／DCS 链路与同一套温控前提，合并设计可以避免重复改动同一批文件。

S7 的 DPU 硬件缩放与按变化行复制已经验收，本文不涉及缩放算法本身，只处理与它共用 CTL／INTF 寄存器的刷新事件来源。P19 的 SDR 调光、开机抖动与 `bl_arb`／`bl_dedup` 仲裁已经验收，本文只在它们之上扩展 HBM 与 EDR。

## 2. 现状与证据

### 2.1 刷新事件：链路已通，来源是软件定时器

- 寄存器定义已存在：`hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferFlip.inc:50` 定义 `FLIP_INTF_TEAR_COUNT 0x298`，`:51` 定义 `FLIP_INTF_TEAR_VSYNC 0x288`，`:54` 定义 `FLIP_EXTERNAL_TE (1u << 20)`。
- `flip_look_intfs()`（`MiniFramebufferFlip.inc:183`）已按 200 ms 间隔读取该寄存器，并明确注释其语义：`INTF_TEAR_INT_COUNT_VAL` 记录命令模式读指针的计数，高 16 位是帧号、低 16 位是行号，打印代码为 `reads[n] >> 16` 与 `reads[n] & 0xffff`。
- `flip_note_taken()`（`MiniFramebufferFlip.inc:243`）在 `CTL_FLUSH` 清零、确认锁存后记录 `flip.taken`（`mach_absolute_time`）与 `flip.taken_frame`（`INTF_FRAME_COUNT`，`0xac`）。
- 用户态通知在 `MiniFramebufferUserClient.inc:91` 的 `armVSync()` 与 `:109` 的 `vsync()`：按 `refreshHz()` 用 `thread_call_enter_delayed` 每拍触发，时间戳取计划时刻 `fVSyncTime`；面板实际锁存时刻另由 `flip.taken` 记录。
- 现成诊断出口是 `kern.annibale.display_activity`（`MiniFramebufferSysctls.inc:55`），已输出 `vsync_ticks`、`vsync_sent`、`dcs_mode`、`brightness_requested`、`brightness_sent`、`mdss_readable`、`intf`、`frames`、`tear`、`autorefresh`。
- `flip_probe_autorefresh()`（`MiniFramebufferFlip.inc:632` 附近）会临时清 `FLIP_EXTERNAL_TE` 并关闭 autorefresh，探测期间读写 `TEAR_VSYNC`；通知路径必须与它互斥。

### 2.2 亮度：正常档已通，HBM 与 EDR 未发

- 面板写入只发 `DCS 0x51` 两字节，`dcs_write()`（`MiniFramebufferDCS.inc:312`）把值钳在 `DCS_PANEL_MIN (5)` 与 `DCS_PANEL_MAX (0x1a5e)`（`:98`）之间，每刷新至多一次，前 8 次变更后读 `0x52` 校验。
- `MiniIOMobileFramebufferDCS()`（`MiniFramebufferDCS.inc:508`）按 `dcs.sentAt + period` 安排写入，`MiniIOMobileFramebufferDCSWanted()`（`:524`）暴露目标值。
- `MiniAppleARMBacklight.cpp:47` 的 `kBLValueMax` 是 `0x1a5e`，`:49` 的 `kBLMilliNitsMax` 是 `400000`；`publish()`（`:229`）只发布 `brightness`、`rawBrightness`、`BrightnessMilliNits` 三个范围字典。
- `publish_calibration()`（`MiniAppleARMBacklight.cpp:246`）只发布 `backlight-calibration-parameters`、`backlight-marketing-table` 与三个 `use-*` 零 data 键；营销表是 11 点猜测曲线。
- 全仓 `git grep` 与代码复核确认没有发布 `edr-max-nits`、`user-accessible-max-nits`、`EDRPotentialHeadroom`、`EDRReferenceHeadroom`、`MaxNitsEDR`，也没有 HBM 命令对。
- UEFI 面板初始化序列（`hackios-xnu-kernel/Mu-Silicium/Platforms/Xiaomi/annibalePkg/RawFiles/Panel_xiaomi_p11_42_0d_0a_dsc_cmd.xml:348`）末尾是 `39 53 20` 与 `39 51 00 00`，没有 `53 28`；内核目前也不发 `53 28`，控制寄存器实际状态需要读回确认。

### 2.3 面板 DTS 取值（`docs/analysis/data/annibale.dts.gz`）

| 属性 | 取值 | 用途 |
|---|---|---|
| `mi,max-brightness-normal` | `0x1a5e`（6750） | 正常档 DBV 上限 |
| `qcom,mdss-dsi-bl-max-level` | `0x3fff`（16383） | 含 HBM 的全量程上限 |
| `qcom,mdss-dsi-bl-min-level` | `0x05` | 最低 DBV |
| `qcom,mdss-brightness-init-level` | `0x35a`（858） | 开机初始 DBV |
| `mi,doze-lbm-dbv-level` / `mi,doze-hbm-dbv-level` | `0x2e` / `0x261` | Doze 亮度 |
| `mi,mdss-dsi-hbm-on-command` | `39 00 00 00 00 00 03 51 34 bc` | HBM 打开（DBV `0x34bc`） |
| `mi,mdss-dsi-hbm-off-command` | `39 00 00 00 00 00 03 51 15 54` | HBM 关闭（DBV `0x1554`） |
| `mi,mdss-dsi-dimmingon-command` / `off` | `15 00 00 00 00 00 02 53 28` / `53 20` | 面板硬件渐变开关 |
| `mi,panel-on-dimming-delay` | `0x78`（120 ms） | 开机渐变延迟 |
| `qcom,platform-te-gpio` | `tlmm 0x56`（GPIO 86） | 主显示 TE |
| `qcom,mdss-dsi-panel-framerate` | `0x78`（120 Hz） | 刷新率 |
| `qcom,mdp-transfer-time-us` | `0x1efd`（7933 µs） | 每帧传输时间 |
| `mi,mdss-dsi-csc-by-temper-comp-32-36` 等 | `F0 AA 1A` / `B0 01` / `6B 01..06` | 32～45 °C 四档温度色域 |
| `qcom,mdss-dsi-panel-peak-brightness` | `0x1e84800`（32,000,000） | 按 1/10000 nit 换算为 3200 nits，单位待驱动核对 |
| UEFI 面板 XML 的 DBV 表 | `5, 15, 30, 46, 128, 302, 609, 1356, 2601, 5090, 6750, 13500, 16383` | 13 点 DBV 断点，出现在 `39 D3`～`D6`、`BA`、`BB`、`C9`、`CD`、`D1`、`D5` 等命令 |

### 2.4 阶段 0 只读收口结果（2026-12-20）

| 收口项 | 结果 | 证据 |
|---|---|---|
| UEFI 是否下发 `53 28` | 否。末尾为 `39 53 20`（BCTRL=1、DD=0，渐变关闭），随后 `39 51 00 00` | `Panel_xiaomi_p11_42_0d_0a_dsc_cmd.xml:348` |
| 控制寄存器读回 | `0x53` 的读命令是 `0x54`（Get CTRL Display） | MIPI DCS 命令表；Linux `include/video/mipi_display.h` |
| DBV 断点 | 13 点，从 `5` 到 `16383`，含正常上限 `6750`、HBM `13500` | UEFI 面板 XML 的 `39 D3` 等命令 |
| 峰值亮度单位 | `0x1e84800 = 32,000,000`，按 1/10000 nit 换算为 3200 nits | 数值换算；单位仍需原厂驱动核对 |
| `TEAR_COUNT` 语义 | 高 16 位帧号、低 16 位行号，120 Hz 下约 9 分钟回绕 | `MiniFramebufferFlip.inc:183` 的读取与打印 |
| `TEAR_COUNT` 是否实际前进 | 未验证 | 需 R1 同时读 `FRAME_COUNT` 对照；不前进时按 `tear_unavailable` 回退 |
| swap 逐帧亮度字段 | 未确认；`+0x354`／`+0x35e` 是旧分析的推测 | 全镜像扫描只找到同偏移的全局结构访问与其它对象写入 |

阶段 0 剩余三项：`TEAR_COUNT` 是否随面板刷新前进、DBV 断点对应的 nits（原厂驱动或分光计），以及 swap 请求里的亮度字段（内核请求转储或 kernelcache 反汇编）。

## 3. 需要先确认的决策

| 决策项 | 推荐方案 | 备选 | 理由 |
|---|---|---|---|
| VSync 事件来源 | 读 `TEAR_COUNT` 的帧号字段，附着在现有 `flip_taken()` 轮询上 | 打开 TE 中断 | 现成轮询已经每帧执行，新增中断需要注册 PDC 唤醒与 ISR，收益不足以抵消复杂度 |
| 通知时序 | 保留六标量格式，值改为「锁存时刻 + 硬件计数」 | 改 XPC 协议 | QuartzCore 与 CoreAnimation 已按现有格式消费，改格式会波及多进程 |
| HBM 切换方式 | 跨阈值时发 DTS 的 HBM 命令对，再写目标 DBV | 直接把 `0x51` 写到 `0x34bc` | DTS 明确 HBM 由独立命令对完成，直接写会绕过面板状态机 |
| EDR 上限分层 | `edr-max-nits` 取 HBM 峰值，`user-accessible-max-nits` 压回 SDR | 直接抬高 millinits 上限 | `BrightnessControl` 用 `user-accessible-max-nits` 覆盖 `MaxNits`，`MaxNitsPanel` 保留 millinits 上限，这是原生分层契约 |
| 逐帧亮度 | 单独开关，默认关闭 | 随 HBM 一起启用 | G42 的 EDR 跳变说明逐帧契约未验证前启用会直接复现亮度不一致 |

## 4. S7 设计：硬件 VSync

### 4.1 计数语义

`INTF_TEAR_INT_COUNT_VAL`（`0x298`）是打包值：bits 31:16 为读指针帧号，bits 15:0 为行号。帧号只有 16 位，按 120 Hz 计算约 9 分钟回绕一次。设计上必须：

```c
static inline uint32_t tear_frames(uint32_t raw) { return raw >> 16; }
/* 32-bit extension, wrap-safe */
flip.tear_total += (uint16_t)(tear_frames(raw) - flip.tear_last);
flip.tear_last = tear_frames(raw);
```

`tear_total` 用 32 位累加，通知里发低 32 位即可覆盖约 414 天，回绕可忽略。

### 4.2 采集点

在 `flip_note_taken()`（`MiniFramebufferFlip.inc:243`）内、`flip.taken_frame` 赋值之后增加一次读取，写入 `flip.taken_tear`：

```c
uint32_t raw = flip_rd(FLIP_INTF(flip.intf) + FLIP_INTF_TEAR_COUNT);
flip.tear_total += (uint16_t)((raw >> 16) - flip.tear_last);
flip.tear_last = raw >> 16;
flip.taken_tear = flip.tear_total;
```

读取必须放在 `flip_taken()` 成功分支内，且该路径由 presenter 线程独占，不需要额外加锁。`flip.taken_tear` 与 `taken`、`taken_frame` 共用 `taken_valid` 生命周期，由 `flip_latch()`（`:275`）一次性消费。

### 4.3 通知改造

`vsync()`（`MiniFramebufferUserClient.inc:109`）取值顺序改为：

1. 先调用 `flip_latch()`；成功时 `now = latch.at`，`count = latch.tear`，并递增 `gFBVSyncHardware`。
2. 失败时 `now = fVSyncTime`，`count = gFBVSyncTicks`，并递增 `gFBVSyncFallbacks`。
3. 两条路径都继续 `armVSync()`，保持既有 `kIOUserNotifyOptionCanDrop` 与去抖行为。

`armVSync()` 保留为兜底：锁屏停刷或 `flip.ready == false` 时仍按 `refreshHz()` 推进，避免订阅方饿死。`flip_probe_autorefresh()` 期间 `flip.pending == 0` 且 `TEAR_VSYNC` 被改写，此时 `flip_latch()` 必然失败，通知自动走兜底，不需要额外分支。

启动时增加一次可用性判定：连续两次间隔 200 ms 读取 `TEAR_COUNT` 与 `FRAME_COUNT`。若 `FRAME_COUNT` 前进而 `TEAR_COUNT` 的帧号字段不动，置 `flip.tear_unavailable`，通知计数改用 `FRAME_COUNT` 增量（仍是硬件时序引擎计数），并打印一次日志；`TEAR_COUNT` 恢复前进后自动切回。

### 4.4 诊断扩展

`kern.annibale.display_activity`（`MiniFramebufferSysctls.inc:55`）追加两个字段：`vsync_hw`、`vsync_fallback`，并把现有 `tear` 拆成 `tear_frame`（高 16 位）与 `tear_line`（低 16 位），便于直接对照通知计数。

### 4.5 验收判据

| 项 | 判据 |
|---|---|
| 来源 | 正常桌面负载 10 秒，`vsync_hw` 增量 ≥ 通知总数的 95% |
| 计数 | 同窗口内通知 `count` 增量与 `tear_total` 增量之差 ≤ 1 |
| 相位 | 连续 200 次通知，`time` 与 `flip.taken` 偏差 ≤ 1 ms |
| 回绕 | 连续运行 10 分钟（帧号回绕 1 次以上），计数单调不减 |
| 可用性 | R1 同时记录 `TEAR_COUNT` 与 `FRAME_COUNT`；若前者不前进，`tear_unavailable` 置位且通知仍按硬件计数前进 |
| 兜底 | 锁屏停刷 30 秒，通知仍按 `refreshHz()` 到达，`vsync_fallback` 增长且时间戳非 0 |
| 回归 | 主屏翻页、资源库进出、相机预览与 DCS 亮度读写维持既有读数 |

## 5. P19 设计：HBM、渐变与 EDR

### 5.1 DBV 分档

面板有三个 DBV 区间，进入与退出各自只发一次命令：

| 区间 | DBV 范围 | 命令 |
|---|---|---|
| 正常 | `5 .. 0x1a5e` | 仅 `51 hi lo` |
| HBM 进入 | 首次 `> 0x1a5e` | 先 `51 34 bc`，再 `51 hi lo` |
| HBM 退出 | 首次 `<= 0x1a5e` | 先 `51 15 54`，再 `51 hi lo` |
| 上限 | `0x1a5e .. 0x3fff` | `DCS_PANEL_MAX` 扩到 `0x3fff` |

`dcs_write()` 用 `dcs.hbm` 记录当前是否在 HBM 档，只有跨档时才发切换命令。`dcs_write_checked()` 的回读仍校验目标值；若 HBM 命令后 `0x52` 读回 `0x34bc` 而非目标值，说明面板拒绝目标，记录 `dcs.hbm_rejected` 并强制回 `0x1a5e`，避免停在错误亮度。

### 5.2 面板硬件渐变

`0x53`（Write CTRL Display）的读命令是 `0x54`（Get CTRL Display）。按 MIPI DCS 定义，返回字节的 bit 5 是 BCTRL、bit 3 是 DD、bit 2 是 BL。阶段 0 已确认 UEFI 只发 `53 20`（BCTRL=1、DD=0），不发 `53 28`（DD=1），因此面板硬件渐变默认关闭：

- 启动后第一次 `dcs_write()` 之前，用现有 `dcs_read()` 流程读一次 `0x54`，记录返回值 `dcs.ctrl_display`。
- 若 `0x54` 显示 DD 已置位：认定硬件渐变生效，维持每帧至多一次 `0x51` 写入。
- 若 DD 未置位（当前预期）：默认只记录，保持已验收的逐帧写入行为；需要启用渐变时由 `fb_dim_dcs=1` 在第一次写入前补发一次 `15 00 00 00 00 00 02 53 28`，随后再读 `0x54` 确认 DD=1。
- 运行时确认：`bl_trace=1` 记录每次 `0x51` 的时间戳，配合高速相机或光电探头观察亮度斜率；亮度按面板渐变时间常数爬升即说明硬件渐变生效。

### 5.3 EDR 能力发布

`publish_calibration()` 增加四个键，只发布一次：

| 键 | 类型 | 取值 |
|---|---|---|
| `edr-max-nits` | 16.16 定点 | HBM 峰值 nits |
| `user-accessible-max-nits` | 16.16 定点 | SDR 用户上限 nits |
| `EDRPotentialHeadroom` | float／number | `edr-max / user-max` |
| `EDRReferenceHeadroom` | float／number | 同上，避免 CoreBrightness 取 0.0 缺省 |

`BrightnessControl` 的生成规则（`2026-11-30-ro-brightness-capabilities.md` 已确认）：`MaxNitsEDR` 优先取 `edr-max-nits`，缺失回退 millinits 上限；`user-accessible-max-nits` 覆盖 `MaxNits`，`MaxNitsPanel` 保留 millinits 上限。因此 `publish()` 的 `BrightnessMilliNits` 上限要同步抬到 HBM 峰值，否则 `MaxNitsPanel` 仍被钳在 400。

营销表也要同步重建：现有 `kBLMarketingMilliNits` 11 个点只到 400,000，一旦 millinits 上限抬高，`millinits_to_slider16()` 在 400 nits 以上会直接返回 65536，滑块上半段失去分辨率。设计上把表的最后一个点改为 HBM 峰值，其余 10 点按同一曲线重新采样，保持 0、0.5、1 三处与校准参数的 lMin／lMid／lMax 对齐。

### 5.4 nits 标定缺口与阶段 0

SE6 升压旁路与面板亮度分开处理。两份 K90 树都只给 HL7603 配置普通阈值，缺少原厂 HBM 回调所查的 `support_hbm`。本板在 HBM 开关和恢复流程中保持 SE6 不变。标定时记录面板供电与温控条件，如有供电异常先回正常亮度，再按[外设设计 §9](2026-12-20-nonstandard-peripherals-design.md#9-供电与音频功放)复核。异板需要重新核对该属性、实际电路和阈值来源。

K90 缺 DBV→nits 的实测映射：DTS 的 `qcom,mdss-dsi-panel-peak-brightness = 0x1e84800` 单位未确认，`mi,mdss-dsi-panel-peak-brightness = 0xc65d40` 同样未定。HBM 峰值不能靠比例猜测写死。阶段 0 必须先完成一项只读收口：

阶段 0 已取得两项数据：UEFI 面板 XML 的 13 点 DBV 断点（`5 .. 16383`），以及 `qcom,mdss-dsi-panel-peak-brightness = 0x1e84800` 按 1/10000 nit 换算正好 3200 nits 的估值。仍缺的是断点对应的 nits 与插值方式。收口步骤：

1. 从 K90 原厂 Android 面板驱动（`/vendor/lib64/...` 与 `qcom,mdss_dsi_p11_...` 节点）取 DBV 映射表与 HBM 触发条件，核对 13 个断点各自对应的 nits。
2. 若驱动只给分段线性表，按表内插值；若完全没有，用分光计在 13 个断点上实测，至少覆盖 `5`、`0x1a5e`、`0x34bc`、`0x3fff` 四点。
3. 用 `0x54` 的 DD／BCTRL 位与实测斜率交叉确认渐变状态。
4. 把结果写入 `MiniAppleARMBacklight.cpp` 常量，并在文档记录实测条件与设备温度。

在阶段 0 完成前，`edr-max-nits` 与 `user-accessible-max-nits` 只能取保守值（SDR 400），HBM 开关保持默认关闭。

### 5.5 温控限幅

HBM 必须与温度联动，否则面板与电池会在高亮下持续升温。设计采用内核单点限幅：

- `annibale_cpufreq.c` 的温度采样在 70 °C 与 75 °C 两档写入 `kern.annibale.bl_nits_cap`（millinits，只读）。
- `MiniAppleARMBacklight` 在 `bl_take()` 入口按该 cap 钳制目标 millinits，超过时按比例回落到 SDR 上限。
- cap 采用 5 °C 回差与 500 ms 去抖，只在跨档时更新，避免亮度抖动。
- 用户态 `BLNitsCap` 只读诊断，不参与实际钳制，避免双写竞争。

### 5.6 逐帧同步亮度（默认关闭）

G42 的跳变根因是 MobileGestalt `DeviceSupportsFrameSynchronousBrightness` 为假，CoreAnimation 走 libEDR 软件缩放。恢复 EDR 前需要补齐逐帧契约：

1. 内核把 `DeviceSupportsFrameSynchronousBrightness` 报为真（`MiniDrivers.h` 的 MobileGestalt 表）。
2. `MiniFramebufferSwap.h` 现在只解析到图层字段，0x588 请求相对 0x46c 布局偏移 `+0x48`。较早分析把队列布局的 `+0x354` 标志字节与 `+0x35e` double 标为推测（`docs/analysis/2026-11-02-brightness-control.md:26`）。本轮全镜像扫描在 QuartzCore 只找到同偏移的全局结构访问，在 IOMobileFramebuffer 找到 `strb w8, [x19, #0x3a6]`（等于 `+0x35e+0x48`），但上下文属于其它对象，不能作为 swap 字段证据。编码前须用内核侧请求转储或 23G90 kernelcache 的 swap 处理函数确认这两个偏移。
3. `flip_present()` 读取本帧 nits，转 DBV 后走 `dcs_write()`；无字段时沿用上一帧值。
4. 帧内 headroom 低于当前值时，复用 `MiniFramebufferDim.inc` 的 alpha 路径做像素补偿，保证桌面玻璃材质与应用画面亮度一致。
5. 启用逐帧路径时 `bl_arb` 自动让出写权限，`AppleARMBacklight` 只更新状态。

### 5.7 验收判据

| 层级 | 判据 |
|---|---|
| 正常档 | 滑块全程 `5..0x1a5e`，`0x52` 回读一致，无 HBM 命令 |
| HBM | 跨 `0x1a5e` 出现 `51 34 bc` 再写目标值，回落出现 `51 15 54`，`dcs.hbm_rejected == 0` |
| 能力字典 | `capabilities` 中 `MaxNits == user-accessible-max-nits`、`MaxNitsPanel == edr-max-nits`、`EDRPotentialHeadroom > 1.0` |
| 滑块线性 | 滑块从 0 到 1 的 16 个采样点，`brightness` 位置单调递增，400 nits 以上仍有分辨率 |
| 温控 | 70／75 °C 档位下 `bl_nits_cap` 下降，HBM 目标被钳回 SDR，亮度无抖动 |
| 渐变 | `0x54` 读回 DD／BCTRL 位；`0x51` 写入后亮度按渐变时间常数爬升，`fb_dim_dcs=1` 前后斜率一致 |
| 逐帧 | 桌面玻璃材质与应用画面亮度差 ≤ 2%，G42 的 1.2 倍跳变不复现 |

## 6. 实现落点与顺序

| 阶段 | 文件 | 改动 |
|---|---|---|
| 0 | 只读 | `0x54` 控制位、DBV→nits 断点映射、swap 亮度字段偏移三项收口 |
| 1 | `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferFlip.inc` | `flip_note_taken()` 增读 `TEAR_COUNT`，`flip_latch()` 输出 `tear`，新增 `tear_total`／`tear_last` |
| 2 | `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferUserClient.inc` | `vsync()` 优先取锁存值，新增 `gFBVSyncHardware`／`gFBVSyncFallbacks` |
| 3 | `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferSysctls.inc` | 输出 `vsync_hw`、`vsync_fallback`、`tear_frame`、`tear_line` |
| 4 | `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDCS.inc` | `DCS_PANEL_MAX` 扩到 `0x3fff`，HBM 命令对、`dcs.hbm`、可选的 `53 28` 补发 |
| 5 | `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp` | 发布四个 EDR 键，`kBLValueMax` 与 millinits 上限同步，`bl_take()` 按 cap 钳制 |
| 6 | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_cpufreq.c` | 70／75 °C 两档写 `kern.annibale.bl_nits_cap` |
| 7 | `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferSwap.h`、`MiniFramebufferFlip.inc`、`MiniDrivers.h` | 逐帧亮度字段、`flip_present()` 写入、MobileGestalt 标志 |

1～3 可独立验收并先合入；4～5 依赖 1～3 的 `dcs` 状态结构；6 依赖 5 的 cap 消费点；7 默认关闭，单独开关 `fb_frame_nits=1`。

## 7. 开关与回退

| 开关 | 默认 | 作用 |
|---|---|---|
| `fb_vsync` | `1` | 硬件 VSync 通知，`0` 回到纯软件定时器 |
| `fb_hbm` | `0` | HBM 区间与命令对，阶段 0 与标定完成后改默认 |
| `fb_frame_nits` | `0` | 逐帧同步亮度 |
| `fb_dcs` | `4` | 既有 DCS 调光等级，`4` 为实际写入 |
| `fb_dim_dcs` | `0` | 首次亮度写入前补发 `53 28`（DD=1），用于试验面板硬件渐变；`0` 保持当前逐帧写入 |

| 风险 | 回退 |
|---|---|
| `TEAR_COUNT` 在探测窗口被改写 | 探测期间自动走兜底；计数用 16 位差值累加，不产生负值 |
| HBM 命令被面板拒绝 | `dcs.hbm_rejected` 计数并强制回 `0x1a5e`，`fb_hbm=0` 完全关闭 |
| 补发 `53 28` 后亮度跳变或闪烁 | `fb_dim_dcs=0` 回到逐帧写入，`0x54` 只读诊断 |
| 温控 cap 抖动 | 5 °C 回差 + 500 ms 去抖 |
| 逐帧亮度与 `bl_arb` 双写 | `fb_frame_nits=0` 即恢复现状 |

## 8. 验收轮次

| 轮次 | 内容 | 观测项 |
|---|---|---|
| R1 | 只读诊断 | `TEAR_COUNT` 高低 16 位、`0x54` 控制位、`capabilities` 字典 |
| R2 | 硬件 VSync 单变量 | 桌面翻页、资源库、相机预览下的通知来源与相位 |
| R3 | HBM 单变量 | 跨 `0x1a5e` 命令序列、`0x52` 回读、`dcs.hbm_rejected` |
| R4 | 温控联动 | 70／75 °C 档位下 `bl_nits_cap`、HBM 回落与亮度稳定性 |
| R5 | EDR／逐帧亮度 | `EDRPotentialHeadroom`、桌面与应用亮度一致性 |

每轮遵守一轮一个变量，保留 `render-report.txt`、`kern.annibale.display_activity` 读数与截图；原始串口流按批次清理规则处理。
