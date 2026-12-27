# P13 蜂窝尾项技术设计：IPA Q6 GSI 停机、MPSS SSR 与剩余收尾

2026-12-20 起草，2026-12-27 对照内核 `9519c0dd` 及后续工作树复核。适用于 REDMI K90、iOS 26.6.2（`23G90`）与原厂 `ipam.ko`、`gsim.ko`（IPA 5.5）。

## 1. 结论与范围

本文覆盖蜂窝 P13 的非音频剩余项：IPA 5.5 Q6 EE1 GSI 停机与 MPSS SSR 自动恢复、GH `#7`（设置「4G」开关与状态栏 LTE/4G 标签）、`libannibale-bb.dylib`（§9.27）替换项收口、双卡剩余真机验证与 GH `#66` 来电无响应的基带侧排查。音频 ADSP／麦克风／功放链路由音频侧独立负责，本文只记录与基带的协同边界。

W6D 真机已验证启用 IPA 时的 MPSS 停机、重新启动和双环重建。W6E-1 推迟发送 CTL Sync 后，CommCenter 重新获得 71 个客户端。射频仍处于 `SHUTTING_DOWN`，需继续验证上层无线模式选择和实卡业务。默认配置和诊断配置见 §2，原厂时序和实测范围见[蜂窝审计 §7](../analysis/2026-12-27-wave3-cellular-p66-ipa-audit.md#7-wave-5-r3b-实测复盘llcc0-断言与二次拉起复位分析)。

## 2. 关键决策

### 2.1 对外接口与职责边界

[MPSS 重启处理](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_ssr.inc)负责决定能否重新拉起基带。[IPA 驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_data.inc)负责关闭数据通路，在确认 DMA 停止前保留内存。

| 接口 | 返回值与用途 |
|---|---|
| `annibale_ipa_q6_halt_enabled()` | 读取 `ipa_q6_halt`。默认关闭。 |
| `annibale_ipa_modem_ssr_stop()` | MPSS 异常或诊断停机时收回 AP 资源。启用 Q6 停机且 IPA 已上电时还需先清表、核实 TAG、停止 Q6。返回非零时阻止诊断路径重启。 |
| `annibale_ipa_ssr_ap_stopped()` | 确认 `ipa_gsi_dma_active` 已清零且 IPA 未进入失败状态。 |
| `annibale_ipa_return_safe()` | 仅 IPA 尚未上电且 DMA 不活跃时允许退回 loader。完成 Q6 停机不会改变本条件。 |

### 2.2 启动参数

| 参数 | 默认值 | 行为 |
|---|---|---|
| `ipa_q6_halt` | `0` | 日常只启动 WAN，IPA 上电后发生基带故障则保持离线。`1` 在 `ipa_data=1` 时启用常驻 LAN 接收与 Q6 停机，允许通过检查的 SSR 重新启动 MPSS。连续 3 次真机 SSR 恢复并完成数据与通话回归后再调整默认值。 |
| `kern.annibale.modem_ssr_force` | 无自动触发 | 仅在 `ipa_q6_halt=1` 且 MPSS 正常运行时接受诊断请求。`1` 停机后保持离线，`2` 在满足 §6 的条件后尝试完整重启。 |

### 2.3 策略与代码规模约束

- **运行时替换边界**：遵守 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定) 与 [P13 §9.27](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#927-commcenter-注入库的运行时替换项)，`libannibale-bb.dylib` 只保留登记表内的已授权替换项；`BB_LAND_MASK` 默认保持 `0`，不新增未登记的 dyld 缓存函数改写。
- **单文件行数**遵守 [AGENTS.md §2](../../AGENTS.md#2-代码行数约定)。Q6 通道控制、清表指令与 LAN 接收分文件维护，见 §5。

## 3. 当前状态与剩余项

| 项目 | 当前状态 | 说明与出处 |
|---|---|---|
| 双卡 UIM／NAS／激活内核改造 | ✅ 通过/已完成（代码已入库） | 6 个文件已合入 `42c4e94f`，后续补 `0x50/0x51=3`（`ec1eecce`）与 PDS GNSS（`edd11d44`）；双物理卡同时驻网真机待测。 |
| 无卡待机持续搜索（GH `#5`） | ✅ 通过/已完成 | TZ waitq 争用导致 `PAS_AUTH_AND_RESET` 失败，已由 `annibale_scm_waitq.inc` 修复（P13 §9.26），GH `#5` 已于 12 月 24 日关闭。 |
| RPMB 248 帧与联通单卡（GH `#20`） | ✅ 通过/已完成 | `c8102945`（v0.3.4）与 `ec1eecce` 修复，GH `#20` 与 `#18` 已于 12 月 24 日关闭。 |
| IPA Q6 EE1 停机与 MPSS SSR | 🔍 未验证/待确认 | [W6D 实测](../analysis/2026-12-27-wave3-cellular-p66-ipa-audit.md#77-w6d-带-ipa-的停机和重启2026-12-27)已验证 A1 停机及 A2 的 MPSS、IPA 和 LOC 恢复。[W6E-1](../analysis/2026-12-27-wave3-cellular-p66-ipa-audit.md#79-w6e-1-qmux-恢复与射频状态2026-12-27)已确认客户端重建，DMS 恢复和实卡业务仍需验证。 |
| 设置「4G」开关无效（GH `#7` 项 1） | ✅ 通过/已完成（代码已入库，实卡待复测） | `a3147b27` 已合入分订阅 `TLV 0xa5 -> 0x11+0x2e` 与 bit 6 掩码并通过 24 项 mutation 宿主测试，待实卡复测，见 §7.1。 |
| 状态栏 LTE 与 4G 标签（GH `#7` 项 2） | 🔍 未验证/待确认 | 23G90 `CommCenter` 与四大国行 CarrierBundle 已确认原生读 `DataIndicatorOverrideForLTE=4G`，待 LTE 驻网实测确认，见 §7.2。 |
| `libannibale-bb.dylib` 项 3（`SMS/TransportFallback`） | ✅ 通过/已完成（代码已入库） | `b5b64c4` 已移除 CommCenter 从未读取的 `IMSConfig/SMS/TransportFallback` 并同步 P13 §9.27，见 §8。 |
| 来电无响应（GH `#66` 基带与休眠侧） | 🔍 未验证/待确认 | 区分 v0.3.5 息屏 SS3 唤醒缺失与 v0.3.4/v0.3.5 首次通话后 100% 复现两类根因，见 §9.2。 |
| 双物理卡同时驻网／WDS 切卡与弱信号长稳 | 🔍 未验证/待确认 | 受真机物理 SIM 与 PIN 解锁前提约束，见 §9.1、§9.3。 |

## 4. Q6 EE GSI 停机静态依据

以下全部偏移、位域、通道表与重试参数均已于 2026-12-26 对照 K90 原厂 `out/p13-ipa-vendor-dlkm/ipam.ko`、`gsim.ko`、`out/p13-ipa-gsi-transport.al3hLxyA/gsi-5_5-regs.json` 及 Qualcomm SM8750 参考源码 `refs/gsi.c`、`refs/ipa.c` 逐项复核。

### 4.1 寄存器

GSI MMIO 相对 `IPA_PHYS`（`0x03e00000`）或已映射的 `ipa_reg_vbase`（`ipa_gsi_rd`/`ipa_gsi_wr` 相对于 `IPA_GSI_BASE`，当前内核中 `GSI_REG_CNTXT_SCRATCH_0` 等宏已按 `IPA_GSI_BASE` 偏移编写；实现前须核对 `annibale_ipa_gsi.inc` 基址基准，统一使用相对 `IPA_GSI_BASE` 的偏移）。以下给出 `gsi-5_5-regs.json` 中的 GSI 相对偏移及 `ipam.ko` 中的 IPA 偏移：

| 寄存器 | 偏移（相对 GSI 基址／IPA 基址） | 访问方式与作用 |
|---|---|---|
| `GSI_EE_0_GSI_EE_GENERIC_CMD` | GSI `+0x25018`（151576） | 写：AP EE0 向 GSI MCS 固件下发跨 EE 通用命令 |
| `GSI_EE_0_CNTXT_GLOB_IRQ_STTS` | GSI `+0x25200`（152064） | 读：bit 1（`0x2`）为 `GP_INT1`，标识 `EE_GENERIC_CMD` 完成中断 |
| `GSI_EE_0_CNTXT_GLOB_IRQ_EN` | GSI `+0x25204`（152068） | 读写：置 bit 1（`0x2`）允许 `GP_INT1` 置位，退出时清回 |
| `GSI_EE_0_CNTXT_GLOB_IRQ_CLR` | GSI `+0x25208`（152072） | 写：写 `0x2` 清除 `GP_INT1` 锁存状态 |
| `GSI_EE_0_CNTXT_SCRATCH_0` | GSI `+0x25400`（152576） | 读写：bits 7..5（`(val >> 5) & 0x7`）承载 `HALT_CHANNEL` 状态码 |
| `GSI_EE_1_GSI_CH_k_CNTXT_0` | GSI `+0x26000 + 0x80*k`（`0x14000 + 1*0x12000 + 0x80*k`） | 仅作原厂超时转储参考（`gsi_dump_halt_debug_reg`），**禁止进入停机控制流与成败门控** |
| `IPA_ENDP_INIT_HOL_BLOCK_EN_n` | IPA 寄存器窗 `+0x102c + 0x80*ep`（`ipahal_reg_objs[0x18][0x34]`） | 写：对 Q6 CONS 端点写 `1` 两次以防 HOLB（`ipa3_q6_avoid_holb`，`0x5d00`） |

`gsireg_construct_gsi_ee_generic_cmd_v3_0`（`gsim.ko` `0x18f34`）指令级验证命令编码为：

- bits 4..0：`opcode = 1`（`GSI_GEN_EE_CMD_HALT_CHANNEL`）
- bits 12..5：`ch`（`ubfiz w9, w8, #5, #8`）
- bits 16..13：`ee = 1`（`ubfiz w9, w8, #13, #4`）
- bits 31..24：`params = 0`

组合公式为 `1u | ((ch & 0xffu) << 5) | (1u << 13)`。

### 4.2 Q6 通道表

来自 K90 `ipam.ko` `.rodata+0x66d54`（`ipa3_ep_mapping[22]`，`IPA_HW_v5_5` 行跨度 `0x1b38`、项跨度 `0x34`），`ee == 1` 的表项共计 9 条：

| Q6 GSI ch | IPA ep | 客户端编码 | 方向／HOLB 适用 | 备注 |
|---:|---:|---:|---|---|
| 0 | 12 | `0x34` | PROD | Q6 上行／控制通道 |
| 1 | 13 | `0x36` | PROD | Q6 上行／控制通道 |
| 2 | 15 | `0x4a` | PROD | Q6 上行通道 |
| 3 | 18 | `0x33` | CONS（需 `avoid_holb`） | Q6 下行消费端点 |
| 4 | 19 | `0x4f` | CONS（需 `avoid_holb`） | Q6 下行消费端点 |
| 5 | 20 | `0x4b` | CONS（需 `avoid_holb`） | Q6 下行消费端点 |
| 6 | 21 | `0x4d` | CONS（需 `avoid_holb`） | Q6 下行消费端点 |
| 7 | 22 | `0x35` | CONS（需 `avoid_holb`） | Q6 下行消费端点 |
| 8 | 5 | `0x7a` | PROD | Q6 通道 8 |

### 4.3 状态判定

`GSI_EE_0_CNTXT_SCRATCH_0` bits 7..5（`(val >> 5) & 0x7`）由 GSI MCS 固件写入，按 `gsim.ko` `gsi_halt_channel_ee`（`0xff24`）与 `refs/gsi.c:5033-5092` 判定：

| 状态码 | 含义 | 处理动作 |
|---:|---|---|
| `0` | 尚未回填 | 继续轮询；若 `GLOB_IRQ_STTS` bit 1（`GP_INT1`）已置位而仍为 `0`，延时 2 ms 重读一次 |
| `1` | `GSI_STATUS_SUCCESS` | 本通道停机成功 |
| `2` | `GSI_STATUS_CHANNEL_NOT_RUNNING` | 本通道未运行或未分配，按成功处理 |
| `6` | `GSI_STATUS_AGAIN`（`-12`） | 延时 5 ms 重试，单通道最多重试 10 次（含首次共 11 次） |
| `3`/`4`/`5`/`7` 或超时 | 固件拒绝、非法状态或无应答 | 立即返回失败，保留日志，阻止重启 MPSS |

不读取 Q6 EE1 `0x26000 + 0x80*k` 做预跳过或二次通过检查，原因见 §1 缺陷 2；是否开放 AP 侧读 `0x26000` 仅在单变量只读探针确认不触发总线异常后，作为超时诊断转储考虑。

### 4.4 时间与次数的出处

- 单次等待上限：1252 ms，来自 `gsim.ko` `0x10020` `wait_for_completion_timeout(..., 313)`（`HZ=250`，约 1252 ms）。
- `GP_INT1` 已置位但 `SCRATCH_0` 为 0 的重读延时：2 ms，来自 `refs/gsi.c:5033-5046`（`usleep_range(1000, 2000)`）。
- 状态 `6`（`AGAIN`）重试次数与退避：最多重试 10 次、每次 5 ms，来自 `ipam.ko` `ipa3_halt_q6_gsi_channels`（`0x60f8`，`cmp w23, #8; b.hi` 对应首次加 10 次重试，间隔 `usleep_range(5000, 10000)`）。
- `HOL_BLOCK_EN_n` 双写：来自 `ipam.ko` `ipa3_q6_avoid_holb`（`0x5d00`），IPA 硬件版本 `>= 0xe`（IPA 5.5 为 `0x18`）时跳过 `IPA_ENDP_INIT_CTRL_n`（`0x31`）与 `HOL_BLOCK_TIMER`，仅对每个 Q6 CONS 端点连续写两次 `IPA_ENDP_INIT_HOL_BLOCK_EN_n`（`0x34`）`= 1`。

## 5. Q6 停机与后备实现设计

### 5.1 单通道流程

[`ipa_q6_command()`](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_q6.inc) 在 AP EE0 上串行执行流控与停机。每次发命令前清除 `GP_INT1` 和 `SCRATCH_0` 中的旧状态，写入命令后按 §4.3 判定结果。只有 HALT 遇到 `AGAIN` 才重发。没有应答时停止发送后续 EE 命令，防止迟到的应答被下一条命令误收。

### 5.2 常驻 LAN 接收与 DMA 归属

`ipa_data=1 ipa_q6_halt=1` 时，[`ipa_lan_start()`](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_lan.inc) 在原有 128 KiB 连续 DMA 区内配置第二条接收通路。它先检查硬件容量、通道 14 和事件环 1 的空闲状态。MHI 保留事件环 9～11。初始化失败时只回收已取得的资源。

| 通路 | AP EE0 通道 | 事件环 | 内存分配 |
|---|---|---|---|
| WAN | 11 发送、1 接收 | 0 | 沿用原有收发环和缓冲区。启动时的 6 条初始化命令也在此环等待完成。 |
| LAN 与清表命令 | 14 接收、12 发送 | 1 | LAN 传输环 `0x18400`、事件环 `0x19000`、3 个 8192 字节缓冲区从 `0x1a000` 到 `0x20000`（右端不含）。通道 12 在启动命令完成并释放后重新分配，复用原有命令内存。 |

[中断处理](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_irq.inc)只屏蔽和确认 IEOB 并唤醒工作线程。两个事件环独立维护消费位置。工作线程处理两者后再开中断，任一环达到单次处理上限就继续调度。关闭时先撤销发送回调，等待在途调用退出，停止中断并收完 TX。所有绑定通道都确认释放后才释放各自事件环。任一通道或事件环无法停下时，保留 DMA 内存并阻止重启。

### 5.3 清表和接收 TAG

[清表指令](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_q6_tables.inc)按 [K90 原厂时序](../analysis/2026-12-27-wave3-cellular-p66-ipa-audit.md#75-k90-的-ipa-55-停机依赖2026-12-27)执行。每批只有最后一条描述符请求 EOT。最后一批同时等待命令发送完成和来自端点 14、发往端点 17 的 TAG 包。每次用独立的 64 位序号匹配载荷。仅收到发送完成、接收错误、旧序号或超时都不能放行。

### 5.4 初始化、电源前提与 SSR 重建风险

首次初始化通过后保持 IP0 和 PAS 15，`ipa_core_inited` 防止重复执行 `ipa_hw_init_core_and_sram()`。新一轮重建 GSI 通道与事件环，再执行 SRAM 表初始化、IPA QMI 握手、DPM 和端点设置。`ipa_ssr_generation` 决定是否在请求中携带 `is_ssr_bootup`。

`ipa_qmi_handshake_ready()` 在 SSR 启动时沿用现有 `0x0035` 等待规则。真机应逐项核对 `master_ind`、`modem_cmplt`、`ssr` 与数据收发，单独收到服务公告不足以确认数据面恢复。

### 5.5 诊断触发与并发上下文

`modem_ssr_request_force()` 检查模式和运行状态，原子记录请求并唤醒 modem 工作线程。`modem_ssr_handle_crash()` 在调用 IPA 前释放 `mpss_glink_lock`，期间不持有 `modem_lock`。IPA 持有 `ipa_bringup_lock` 串行操作 DMA 和 GSI，不在中断上下文等待 TAG。处理完一次 SSR 后，工作线程丢弃当轮旧 GLINK 状态。

## 6. MPSS SSR 完整时序

1. 标记 MPSS 已停止提供服务，禁止新的 GLINK 发送。调用 `annibale_ipa_modem_ssr_stop()`，停止 AP 新请求并收完在途 TX。
2. 诊断配置下，IPA 已上电时依次开启 Q6 PROD 流控，对 Q6 CONS 执行 HOLB 双写，清理过滤表、路由表和缓存，重设异常路径并等待 TAG。随后解除流控，再次双写 HOLB，向通道 0～8 发 HALT。原厂命令与边界见 §4、§5。
3. 停止 AP 通道和事件环，撤回 QRTR 节点，清除旧 QMI、WDS 与客户端会话。诊断停机要求在 5000 ms 内看到新的 `SMP2P_MPSS_STOP_ACK`，同时出现 `FATAL` 时保持离线。自然崩溃不等待诊断 ACK。
4. 执行 `PAS_SHUTDOWN(4/38)`。确认释放后撤销电源投票、处理 MPSS 持有的 SMEM 锁，归还 DSM1、DSM2。前序失败仍需完成可执行的停机清理。
5. 若此前未到 READY、PAS 未释放、已要求停止、超过每次开机 3 次重启上限，或本轮只要求停机，保持离线。启用 Q6 停机时，清表、TAG、Q6 或 AP 停机失败以及 DSM 归还不全也会阻止重启。默认配置沿用 `annibale_ipa_return_safe()` 的限制。
6. 允许重启后再调用 `modem_start()`，按新的 `RESTART_DONE` 清除旧 `READY` 记录。核对 MPSS 重新就绪、GLINK 和 QRTR 重新上线、IPA 重建及数据与通话恢复。
7. [基带桥](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp)在节点撤销时立即作废旧客户端。重启后的工作线程先释放旧端口，等节点 0 的 DMS、NAS、UIM 三项重新公告后再向两条 QMUX 通道各发一次 CTL Sync。检查服务时不持有桥锁，入队时持有桥锁。WDS、Voice、WMS 和 LOC 不阻塞这三类客户端重建。若最终保持离线、重新启动失败或工作线程退出，则直接通知。
8. `bb=1` 时 CommCenter 决定无线模式。先核对 `bb_sahara` 的 `dms_sets`、`dms_ack`、`dms_seen` 和 `dms_prev`，再对照 MPSS 当前 GET 应答。`NAS` 注册状态和无线接口类型不参与 DMS 模式确认。确认规则见[蜂窝审计 §7.9](../analysis/2026-12-27-wave3-cellular-p66-ipa-audit.md#79-w6e-1-qmux-恢复与射频状态2026-12-27)。

## 7. 5G/4G 开关与 LTE 制式标签（#7）

### 7.1 设置「4G」开关根因与实现设计

对照 iOS 26.6.2 共享缓存 `libCommCenterMCommandDrivers.dylib` 反汇编确认：

- `QMINetworkRegistrationDriver::enable5G(SimSlot, uint32_t, SetMaxRateSource, bool)`（`0x23e365d28`）在用户切换「语音与数据」的 5G／4G 时发出 QMI NAS `0x0033`（`Set System Selection Preference`），仅携带三个 Apple 私有 TLV：`0xa5`（`nas::tlv::EnableNr`，1 字节布尔，`0`=关 5G、`1`=开 5G）、`0xa4`（`nas::tlv::EnableNrUpdateReason`，4 字节）、`0xa6`（`nas::tlv::NrRoamingConfig`，5 字节）。现有 `AnnibaleBasebandPolicy.inc` 将纯 Apple TLV 的 `0x33` 直接本地回 `error 0`，未向 MPSS 下发任何制式偏好。
- `QMINetworkRegistrationDriver::enable5GStandalone(...)`（`0x23e366164` → `0x23e371d8c` → 序列化 `0x23e192888`）发出同一消息 `0x0033`，携带标准 Qualcomm 4 字节 **`TLV 0x2e`（`nas::tlv::NRDisableMode`：`0=NONE`、`1=SA`、`2=NSA`、`3=SA+NSA`）**。
- 此前 `k38-5g-switch.patch` 失败的原因有三点：其一仅发送 `TLV 0x11 = 0x003c`（未发 `TLV 0x2e = 3` 禁用 SA+NSA）；其二复用单一未按订阅绑定 `0x45` 的 `bb_usage_port`；其三未拦截 CommCenter 后续发出的带标准 `TLV 0x11`（含 bit 6 `0x40` NR5G）的 `0x33`，导致模式偏好可能被后续请求覆盖回 5G。

Phase 2 实现方案（落点 `AnnibaleBasebandPolicy.inc` + `AnnibaleBaseband.cpp`）：

1. 按订阅维维护 `bb_rat[BBQ_NAS_SUBS]`（记录 `off`、`want`、`node`、`port`），在 `bb_nas_sub_local()` 拦截带 `0xa5` 的 `0x33` 时按 `c->nas_sub` 更新目标订阅的 `off = (v[0] == 0)` 并置 `want = true`（`annibale_bb_modem_reset()` 时清零）。
2. 在 `bb_usage_poll()` 中复用已按订阅完成 `0x45` 绑定的 `bb_usage_port[sub]`，向 MPSS 发送标准 `NAS 0x0033`，同时携带：
   - `TLV 0x11`（`mode_pref`，2 字节）：关 5G 为 `0x003f`（保留 CDMA/GSM/UMTS/LTE/TDSCDMA，清 bit 6 NR5G `0x40`）；开 5G 为 `0x007f`。
   - `TLV 0x2e`（`nr5g_disable_mode`，4 字节小端）：关 5G 为 `3`（禁用 SA+NSA）；开 5G 为 `0`（启用）。
   - `TLV 0x17`（`change_duration`，1 字节）：`0`（本次上电周期有效，与 `bb_usage` 一致，避免污染调制解调器 NV）。
3. 当 `bb_rat[sub].off == true` 时，若 CommCenter 随后通过共用端口下发含标准 `TLV 0x11` 的 `0x33`，在转发前清除该 `TLV 0x11` 的 bit 6（`0x40`），防止 CommCenter 初始化序列把 MPSS 写回 5G。
4. 收到 `0x0033` 应答后记录错误码；真机验证时辅以一次 `NAS 0x0034`（`Get System Selection Preference`）读回确认 MPSS 实际生效的 `mode_pref` 与 `nr5g_disable_mode`。

### 7.2 状态栏 LTE 与 4G 标签

对照 23G90 `CommCenter` 反汇编（`0x1003209ec`）与 rootfs 内全部四份国行 CarrierBundle（`CMCC_cn.bundle`、`Unicom_cn.bundle`、`ChinaTelecom_USIM_cn.bundle`、`CBN_cn.bundle`）确认：

- `CommCenter` 原生查询 CarrierBundle 键 `DataIndicatorOverrideForLTE`，未命中时回退默认字符串 `"LTE"`（`0x101ffb300`）。
- 四份国行运营商包均已显式配置 `DataIndicatorOverrideForLTE = "4G"`。
- 2026-12-08 观察到状态栏显示 `LTE` 时 `bb_sim_activation=1` 尚未默认开启（12 月 13 日默认开启），当时未命中运营商包。此项不需要改动 `statusbar26.m` 或 CommCenter，待 §7.1 让手机在 `bb_sim_activation=1` 下切回 LTE 驻网后直接真机核对状态栏是否显示 `4G`。

## 8. `libannibale-bb.dylib` 替换项核对（§9.27）

[P13 §9.27](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#927-commcenter-注入库的运行时替换项) 登记的 4 项替换中，项 3（`IMSConfig["SMS"]["TransportFallback"] = true`，见 `inject_bb.c:794-850`）标注为 `🔍` 待单变量移除验证。本次静态复核 `CommCenter` 二进制与全部 CommCenter／Telephony／IMS／SMS 共享缓存 dylib 确认：

- `CommCenter` 仅在 `0x10126fe34` 读取 `["SMSSettings", "TransportFallback"]`（以及 `0x101277ed8` 读取 `["SMSSettings", "TransportFallbackForSTKSMS"]`）；当该键缺失时，`0x10126fed4`（`mov w20, #1`）默认返回 `true`。
- 四份国行 CarrierBundle 中，`CMCC_cn` 设 `SMSSettings.TransportFallback = True`，`CBN_cn` 缺省（落入 `true`），`Unicom_cn` 与 `ChinaTelecom_USIM_cn` 设 `SMSSettings.TransportFallback = False`；四份包的 `IMSConfig.SMS` 均不含 `TransportFallback`。
- `CommCenter` 与相关共享缓存 dylib 均无任何代码读取 `IMSConfig["SMS"]["TransportFallback"]`。

因此 `inject_bb.c` 中项 3 写入的是 CommCenter 从未读取的键路径。待取得协调与用户确认后，按单变量验证移除项 3（并同步更新 `inject_bb_host_test.c` 与 P13 §9.27 登记表），同时可把 `inject_bb.c` 从 1200 行上限压回约 1170 行。其余 3 项已验证必需替换保持不变，`BB_LAND_MASK` 继续保持 `0`。

## 9. 双卡收尾、#66 来电无响应协查与运营场景验收

### 9.1 双卡剩余验证与 SIM PIN 约束

- 已完成代码：`42c4e94f`（双槽 ICCID/IMSI 激活、`BBQ_NAS_SUBS = 2` 分订阅共用端口、分订阅 `bb_usage_port[2]` `0x45` 绑定）与 `ec1eecce`（`0x50/0x51=3`）。
- 剩余真机待测项：双物理卡同时插卡驻网（`42c4e94f` 提交说明已注明未实测双物理卡）、副卡 WDS 数据附着、切换默认移动数据卡时的 `BBQ_DSD_SWITCH_DDS`（`0x004e`）与 `BBQ_WDS_BIND_MUX`（`0x00a2`）跨 `pdp_ip0..3` 路由一致性。
- SIM PIN 约束：测试卡开启 PIN 锁时，原生 `modem_bb=1` 路径下 `annibale_modem_pin.inc` 有意禁用，需要由用户在锁屏／设置界面输入 PIN 解锁后才能进入注册、数据、通话与 4G 开关真机测试，不得在 `modem_bb=1` 下自动注入 PIN。

### 9.2 `#66` 来电无响应基带侧排查方向

GH `#66` 报告「来电无响应，尤其锁屏后，以及接听完一次电话后后续来电 100% 复现」，且在 v0.3.4（无整片 SS3 睡眠）和 v0.3.5（含 `8df78e83` 整片 SS3 睡眠）均有复现。排查必须拆分两个独立变量，避免混淆：

1. **息屏 SS3 唤醒链（v0.3.5+，与电源休眠侧协同）**：`8df78e83` 提交说明明确标注 `Not tested: ... a call while dark`。对照 [合并 DTS](../analysis/data/annibale.dts.gz) 与 [电源与休眠设计](2026-12-21-power-sleep-usb-design.md#46-唤醒源与中断路由)，`ipcc@406000`（SPI 229）与 `ipa@3e00000`（SPI 432/655）均不在 `qcom,pdc-ranges` 区间内，`annibale_ipcc.c` 与 `annibale_ipa_irq.inc` 当前也未登记 PDC 唤醒。真机须在暗屏进入 SS3 后实测来电／短信能否经 IPCC 或 IPA GSI 唤醒 APSS，确认是否需要补充唤醒路由或在活跃 IMS/呼叫期间通过 `annibale_busy` 保活。
2. **首通电话挂断后的第二次来电 100% 复现（v0.3.4 与 v0.3.5 共有，与音频侧协同）**：音频侧正修复 `annibale_adsp.c` 与 `annibale_mic_hw.inc`（释放后重建遗漏与 KVA 泄漏）。基带侧在带 SIM 真机复现时同步采集内核 `oem log` 与 CommCenter 日志，核对三点：第一通 VoLTE 挂断后 `libannibale-bb.dylib` 的 `RTPManager` 别名（`m_controllers[Baseband] -> AP`）是否触发 `AVCRTPStackController` 重复释放或状态卡死；`pdp_ip1` IMS 承载与 IPA GSI RX 环是否仍正常收包（`SIP INVITE` 是否抵达 CommCenter）；QMI VOICE（`0x09`）与 IPCC 门铃计数在二次来电时是否递增。

### 9.3 弱信号、多运营商、飞行模式与长稳验收

- 弱信号与飞行模式切换：开关飞行模式 3 次，确认每次恢复注册、`pdp_ip0` 恢复连通且不触发 MPSS 复位；弱信号跌落再恢复后确认 NAS 指示与数据连接自动恢复。
- 多运营商与长稳：在纯蜂窝（关 Wi-Fi）下连续运行 30 分钟以上，记录 `pdp_ip0` 收发字节、IPA RX/TX 计数、`annibale_bb` 超时计数与 MPSS 重启次数（目标 0 次非预期复位、0 次内核 panic）。

## 10. 测试矩阵

### 10.1 宿主测试

| 测试套件 | 覆盖内容 |
|---|---|
| `tools/tests/test-annibale-ipa-gsi.py` | EE0 事件环和通道容量、已有占用、MHI 保留范围与释放失败。 |
| `tools/tests/test-annibale-ipa-q6.py` | 9 个 HALT 命令字、双写 HOLB、流控命令和等待上限、错误状态、超时及 `GP_INT1` 提前到达。 |
| `tools/tests/test-annibale-ipa-hw-qmi.py` | 启动和停止通道 12、14，按描述符核对滤表、路由、缓存、状态目的端点与 EOT，覆盖分段 TAG、旧 TAG、错误完成和 DMA 未停时保留内存。 |
| `tools/tests/test-annibale-modem-ssr.py` | IPA 停机先于 PAS，失败时阻止重启，诊断 ACK 与 FATAL 区分、DSM 归还失败、重新打开 GLINK 及异常离线等待。 |
| `tools/tests/test-annibale-bb-mux.py`、`tools/tests/annibale-bb-restart.inc`、`tools/tests/annibale-bb-dms.inc` | 服务撤销和重新公告、旧端口关闭、双通道单次通知、旧事务应答作废、NAS 客户端重建，以及 DMS 请求、应答和事件匹配。 |
| `tools/tests/test-annibale-bb-mux.py`（扩展） | 分订阅 `0xa5=0` → 下发 `0x11`（无 bit 6）+ `0x2e=3` + `0x17=0`（副卡先经 `0x45` 绑定）；`0xa5=1` → 下发 `0x11`（含 bit 6）+ `0x2e=0`；关 5G 期间 CommCenter 后续标准 `0x33` `TLV 0x11` 的 bit 6 被掩码清除；MPSS 复位清空 `bb_rat` 状态 |
| `tools/tests/test-annibale-bb-activation.py` | 既有双槽激活回归保持全部成功 |

### 10.2 真机批次

| 批次 | 依赖前提 | 验证项与通过标准 |
|---|---|---|
| A0 日常对照 | `modem=3 bb=1 ipa_data=1 ipa_q6_halt=0` | 确认 `kern.annibale.ipa_status` 报 `ready=1`、GSI、IMM、DPM 与 QMI 均就绪，`modem_state` 至少为 4，`bb_sahara` 中 `mpss_stops` 不增加。 |
| A1 停机 | 仅将 `ipa_q6_halt` 改为 `1`，先确认 LAN 和原 WAN 都就绪 | 单次触发 `modem_ssr_force=1`。核对 TAG 匹配、4 个 PROD 流控、9 个 HALT 状态、AP 停机、STOP_ACK、PAS 及 DSM 释放，最后应保持离线。 |
| A2 重启 | A1 全部通过后重新开机，沿用 A1 启动参数 | 触发 `modem_ssr_force=2`。要求按 A1 条件完成停机，再次 READY、重建双环、`ssr=1` 握手、DPM 和端点均就绪，`mpss_stops` 只增加一次。核对 `dms_sets` 增量、NAS 两条共享端口是否重新打开、`nas_reg` 是否恢复为已知值。若出现超时、DMA 未停、SMMU 故障或复位，立即保留日志并停止后续触发。 |
| A3 连续恢复 | A2 通过且有 SIM | 连续 3 次 SSR 均恢复，核对端口和 DMA 归属、重新驻网、`pdp_ip0` 数据与通话。 |
| 批次 B（`#7` 与 §9.27） | 已插物理 SIM 且用户解锁 PIN | B1：设置切「4G」后 `oem log` 出现 `0x33`（`0x11`+`0x2e=3`）`error 0`、`0x34` 读回生效、服务系统切至 LTE；B2：LTE 下状态栏显示 `4G`（确认 `DataIndicatorOverrideForLTE` 生效）；B3：切回「自动 5G」恢复 5G；B4：单变量移除 `inject_bb.c` 项 3 后收发短信正常。 |
| 批次 C（`#66` 与双卡／长稳） | 已插物理 SIM（双卡需两张卡） | C1：复现首通电话挂断后的二次来电，区分音频侧与基带侧日志；C2：暗屏进入 SS3 后呼入测试 IPCC/IPA 唤醒；C3：双物理卡同时驻网与默认数据切换；C4：飞行模式 3 次与 30 分钟纯蜂窝流量压测。 |

## 11. 分阶段实施与风险回退

1. **阶段 2A（IPA Q6 停机与 MPSS SSR）** 按 §10.2 分开验证日常配置、单次停机和完整重启。`ipa_q6_halt=0` 沿用原有 WAN 数据通路。
2. **阶段 2B（GH `#7` 4G 开关）**：在 `AnnibaleBasebandPolicy.inc` 与 `AnnibaleBaseband.cpp` 实现分订阅 `bb_rat`（`0xa5` → `0x11` + `0x2e` + `0x17=0` 及后续 `0x11` bit 6 掩码），补齐 `test-annibale-bb-mux.py`。回退方式：回退对应提交即可恢复原样，且 `TLV 0x17=0` 不写调制解调器持久 NV。
3. **阶段 2C（§9.27 清理与 `#66` 真机定因）**：取得确认后单变量移除 `inject_bb.c` 无效项 3；待带 SIM 真机完成批次 A～C 实测后，按日志根因决定是否需要补 IPCC/IPA 唤醒或 `RTPManager` 释放保护，再统一将 `ipa_q6_halt` 默认值切为 `1`。

## 12. 参考

- [P13 基带根因分析与真机进展](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md)（含 §9.26 waitq、§9.27 `libannibale-bb.dylib` 登记表、§9.28 `#66`）
- [蜂窝与天气后续计划（2026-12-08）](2026-12-08-cellular-weather-followup.md)
- [电源与休眠设计（2026-12-21）](2026-12-21-power-sleep-usb-design.md)（含 §4.6 SM8750 PDC 唤醒区间）
- [P33 与 P13 交接记录（2026-12-26）](../progress/2026-12-26-p33-p13-handoff.md)
- [硬件映射表](../analysis/annibale-hw-map.md)
- [UniXNU 变更复核（2026-12-25）](../analysis/2026-12-25-unixnu-changelog-review.md)
