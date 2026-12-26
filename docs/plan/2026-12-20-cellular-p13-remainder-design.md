# P13 蜂窝尾项技术设计：IPA Q6 GSI 停机、MPSS SSR 与剩余收尾

日期：2026-12-20（2026-12-26 独立复核修订）。适用版本：`hackios-xnu-kernel`（`9c4ad31d`）、`hackios-xnu-userland`（`k90-port`）、iOS 26.6.2（`23G90`）与 K90 原厂 `ipam.ko`／`gsim.ko`（IPA 5.5）。

## 1. 结论与范围

本文覆盖蜂窝 P13 的非音频剩余项：IPA 5.5 Q6 EE1 GSI 停机与 MPSS SSR 自动恢复、GH `#7`（设置「4G」开关与状态栏 LTE/4G 标签）、`libannibale-bb.dylib`（§9.27）替换项收口、双卡剩余真机验证与 GH `#66` 来电无响应的基带侧排查。音频 ADSP／麦克风／功放链路由音频侧独立负责，本文只记录与基带的协同边界。

2026-12-26 复核对照当前源码、K90 原厂 `ipam.ko`／`gsim.ko` 反汇编、`gsi-5_5-regs.json` 与 iOS 26.6.2 共享缓存反汇编，确认原 12 月 20 日稿存在四处会导致实现直接失败或引发硬件风险的缺陷，以及三处已过时状态，本次修订全部纠正：

- **缺陷 1（SSR 死锁判定）**：`annibale_ipa_return_safe()` 返回 `!ipa_power_started && !ipa_gsi_dma_active`（`annibale_ipa_data.inc:84-88`），`ipa_power_started` 在首次上电后有意永不清零（供退回 loader 判定）。原稿在 `annibale_ipa_q6_halt_all()` 之后仍用 `!annibale_ipa_return_safe()` 拦截 SSR，实装后只要 IPA 启动过就必然走 `left off: IPA active`，永远无法到达 `modem_bringup_sequence()`。
- **缺陷 2（Q6 EE1 `0x26000` 预读跳过与硬等待门控）**：原稿在发 `EE_GENERIC_CMD` 前先读 Q6 EE1 `CH_k_CNTXT_0`（`0x26000 + 0x80*k`）决定是否跳过，停机后再轮询该寄存器 100 ms 作为通过条件。原厂 `ipam.ko`（`ipa3_halt_q6_gsi_channels`，`0x60f8`）与 `gsim.ko`（`gsi_halt_channel_ee`，`0xff24`）从未用 EE1 预读跳过或做通过门控，全部 9 条通道无条件发 `HALT` 并仅凭 AP EE0 `SCRATCH_0` 状态 `1`/`2` 判成败。AP 访问未实测的 Q6 EE1 MMIO 若被 XPU 返回全 0，会误判全跳过并在 Q6 DMA 存活时重启 MPSS 触发整机 `HARD_RESET`。
- **缺陷 3（`GLOB_IRQ_STTS`／`GLOB_IRQ_CLR` 遗漏与 `SCRATCH_0` 重读错位）**：原稿只置 `GLOB_IRQ_EN`（`0x25204`），既不读也不清 `GLOB_IRQ_STTS`（`0x25200`）／`GLOB_IRQ_CLR`（`0x25208`），且把原厂 `gsi.c:5033-5046` 中「`GP_INT1` 置位但 `SCRATCH_0` 仍为 0 时等 1～2 ms 重读」错放到 1252 ms 超时之后。
- **缺陷 4（跨编译单元接口缺失、`modem_ssr_force` 唤醒缺陷与重建隐患）**：`ipa_q6_halt` 位于 `annibale_ipa.c` 而 `modem_ssr_handle_crash()` 位于 `annibale_modem.c`，缺少跨文件访问函数；诊断注入缺少原子写、`smp2p_mpss_set_stop()` 与 `annibale_modem_kick()`；原稿未排查 SSR 重建时 `ipa_hw_init_core_and_sram()` 重复执行与 `annibale_ipa_qmi.inc:514` 跳过 `INIT_MODEM_DRIVER_CMPLT` 的风险。
- **状态同步**：原稿排除的双卡 6 个文件已于 12 月 20 日合入 `42c4e94f`（并在 `ec1eecce`、`edd11d44` 更新）；无卡待机 `#5` 已通过 `annibale_scm_waitq.inc`（P13 §9.26）修复并关闭；`#18` 与 `#20` 已于 12 月 24 日关闭。原稿略过的 `#7`、§9.27 与 `#66` 基带侧问题本次补齐静态依据与实施设计。

## 2. 关键决策

### 2.1 对外接口与职责边界

IPA 与 Modem 跨编译单元新增四个函数，保持 `annibale_ipa_return_safe()` 语义不变以保护退回 loader 路径（`annibale_modem_boot.inc:1169`）：

| 函数 | 归属 | 签名与返回语义 | 调用时机 |
|---|---|---|---|
| `annibale_ipa_q6_halt_enabled` | `annibale_ipa_q6.inc`（`annibale_ipa.c`） | `bool annibale_ipa_q6_halt_enabled(void)`；返回 `ipa_q6_halt != 0` | `modem_ssr_handle_crash()` 选择 SSR 放行条件 |
| `annibale_ipa_ssr_ap_stopped` | `annibale_ipa_q6.inc`（`annibale_ipa.c`） | `bool annibale_ipa_ssr_ap_stopped(void)`；返回 `!ipa_gsi_dma_active` 且 `ipa_bringup_state.stage != IPA_BRINGUP_FAILED` | `ipa_q6_halt=1` 且 Q6 停机成功后判定 AP 侧可重启 |
| `annibale_ipa_q6_pre_shutdown` | `annibale_ipa_q6.inc` | `void annibale_ipa_q6_pre_shutdown(void)`；对 5 个 Q6 CONS 端点（18～22）各写两次 `HOL_BLOCK_EN_n = 1` | `annibale_ipa_modem_stop()` 之后、`PAS_SHUTDOWN(4)` 之前 |
| `annibale_ipa_q6_halt_all` | `annibale_ipa_q6.inc` | `int annibale_ipa_q6_halt_all(void)`；`0` 表示 9 条 Q6 通道均返回状态 `1`/`2`，非零表示失败 | `PAS_SHUTDOWN(4)` 之后、`modem_bringup_sequence()` 之前 |

`annibale_ipa_q6_halt_all()` 在 `ipa_q6_halt=0` 时返回 `-EOPNOTSUPP`，在未映射 IPA 寄存器或从未起过 IPA 时返回 `0`（无需停机）。任一 Q6 通道返回非 `1`/`2` 状态或超时即中止后续重启，让 MPSS 保持离线并等待人工或后续恢复，避免在 Q6 DMA 存活时二次 `PAS_MEM_SETUP`／`PAS_AUTH_AND_RESET` 触发整机硬复位。

### 2.2 启动参数

| 参数 | 默认值 | 含义与切默认条件 |
|---|---|---|
| `ipa_q6_halt` | 首个验证版 `0`，验收后改 `1` | `0` 沿用现有保守路径（IPA 活跃时不自动重启 MPSS）；`1` 启用 `pre_shutdown` HOLB 与 Q6 EE1 9 通道停机。连续 3 次真机 SSR 恢复并完成数据与通话回归后再将默认值改为 `1`。 |
| `modem_ssr_force` | 不设默认开启（仅 `ipa_q6_halt=1` 诊断轮显式触发） | 经 `kern.annibale.modem_ssr_force` 触发受控诊断：`1` 执行停机、`SMP2P_MPSS_STOP_ACK`、`PAS_SHUTDOWN(4/38)` 与 Q6 9 通道停机并保持离线（不调用 `modem_start()`）；`2` 执行含 `modem_start()` 的完整 SSR。日常载荷默认关闭。 |

### 2.3 策略与代码规模约束

- **运行时替换边界**：遵守 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定) 与 [P13 §9.27](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#927-commcenter-注入库的运行时替换项)，`libannibale-bb.dylib` 只保留登记表内的已授权替换项；`BB_LAND_MASK` 默认保持 `0`，不新增未登记的 dyld 缓存函数改写。
- **单文件行数**：遵守 [AGENTS.md §2](../../AGENTS.md#2-代码行数约定)，`annibale_ipa.c`（1175 行）、`annibale_ipa_data.inc`（1158 行）、`annibale_modem.c`（1107 行）、`AnnibaleBaseband.cpp`（1160 行）、`annibale_bb_qmux.h`（1142 行）和 `inject_bb.c`（1200 行）均临近或达到 1200 行上限。Q6 停机主逻辑独立放进 `annibale_ipa_q6.inc`，`inject_bb.c` 任何净增行前先移除无用代码或拆分文件。

## 3. 当前状态与剩余项

| 项目 | 当前状态 | 说明与出处 |
|---|---|---|
| 双卡 UIM／NAS／激活内核改造 | ✅ 通过/已完成（代码已入库） | 6 个文件已合入 `42c4e94f`，后续补 `0x50/0x51=3`（`ec1eecce`）与 PDS GNSS（`edd11d44`）；双物理卡同时驻网真机待测。 |
| 无卡待机持续搜索（GH `#5`） | ✅ 通过/已完成 | TZ waitq 争用导致 `PAS_AUTH_AND_RESET` 失败，已由 `annibale_scm_waitq.inc` 修复（P13 §9.26），GH `#5` 已于 12 月 24 日关闭。 |
| RPMB 248 帧与联通单卡（GH `#20`） | ✅ 通过/已完成 | `c8102945`（v0.3.4）与 `ec1eecce` 修复，GH `#20` 与 `#18` 已于 12 月 24 日关闭。 |
| IPA Q6 EE1 停机与 MPSS SSR | ⚠️ 有风险/需注意（无 IPA 全量 SSR 已通过，待补 `ipa_data=1` 差异 B） | `9519c0dd` 补齐 `DSM1`/`DSM2` 停机归还与重启重分配及 `RESTART_DONE` 清 `smp2p_prev` 后，Wave 6B `r2`（`ipa_data=0 ipa_q6_halt=1 modem_ssr_force=2`）实测通过：`HYP_UNASSIGN dsm1=(0,0) dsm2=(0,0)` → `SMP2P READY in 700 ms` → `modem_state=4`（0 复位，`2615` 次 APFS 提交 0 失败）。下一步补齐 `ipa_data=1` 停机前 Q6 通道停机与过滤／路由表清理，当前维持 `ipa_q6_halt=0`，详见 [Wave 6B r2 验收](../analysis/2026-12-27-wave3-cellular-p66-ipa-audit.md#74-wave-6b-r2-实测验收差异-a-修复消除无-ipa-二次拉起复位9519c0dd)。 |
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

`annibale_ipa_irq.inc` 当前只使能 `GSI_TYPE_IEOB`（未使能 `GSI_TYPE_GLOB_EE`），因此停机时在 `ipa_bringup_lock` 下直接轮询 `SCRATCH_0` 与 `GLOB_IRQ_STTS` 不会与 `ipa_gsi_interrupt()` 竞争 `GP_INT1`。单通道函数 `ipa_q6_halt_one(uint8_t ch)` 逻辑如下：

```c
#define GSI_Q6_EE               1u
#define GSI_Q6_GP_INT1          (1u << 1)
#define GSI_Q6_SCRATCH_SHIFT    5u
#define GSI_Q6_SCRATCH_MASK     (0x7u << GSI_Q6_SCRATCH_SHIFT)
#define GSI_Q6_HALT_POLL_MS     1252u
#define GSI_Q6_HALT_RETRIES     10u
#define GSI_Q6_HALT_RETRY_MS    5u

static int
ipa_q6_halt_one(uint8_t ch, uint32_t *last_status_out)
{
	uint32_t orig_en = ipa_gsi_rd(GSI_REG_CNTXT_GLOB_IRQ_EN);
	ipa_gsi_wr(GSI_REG_CNTXT_GLOB_IRQ_EN, orig_en | GSI_Q6_GP_INT1);

	int rc = -ETIMEDOUT;
	uint32_t status = 0;

	for (unsigned attempt = 0; attempt <= GSI_Q6_HALT_RETRIES; attempt++) {
		ipa_gsi_wr(GSI_REG_CNTXT_GLOB_IRQ_CLR, GSI_Q6_GP_INT1);
		uint32_t sc = ipa_gsi_rd(GSI_REG_CNTXT_SCRATCH_0);
		ipa_gsi_wr(GSI_REG_CNTXT_SCRATCH_0, sc & ~GSI_Q6_SCRATCH_MASK);
		(void)ipa_gsi_rd(GSI_REG_CNTXT_SCRATCH_0);

		uint32_t cmd = 1u | (((uint32_t)ch & 0xffu) << 5) | (GSI_Q6_EE << 13);
		ipa_gsi_wr(GSI_REG_EE_GENERIC_CMD, cmd);

		status = 0;
		bool gp_seen = false;
		for (unsigned ms = 0; ms < GSI_Q6_HALT_POLL_MS; ms++) {
			uint32_t stts = ipa_gsi_rd(GSI_REG_CNTXT_GLOB_IRQ_STTS);
			status = (ipa_gsi_rd(GSI_REG_CNTXT_SCRATCH_0) >> GSI_Q6_SCRATCH_SHIFT) & 0x7u;
			if (status != 0u) {
				break;
			}
			if ((stts & GSI_Q6_GP_INT1) != 0u) {
				gp_seen = true;
				ipa_gsi_wr(GSI_REG_CNTXT_GLOB_IRQ_CLR, GSI_Q6_GP_INT1);
				delay_for_interval(2u, NSEC_PER_MSEC);
				status = (ipa_gsi_rd(GSI_REG_CNTXT_SCRATCH_0) >> GSI_Q6_SCRATCH_SHIFT) & 0x7u;
				if (status != 0u) {
					break;
				}
			}
			delay_for_interval(1u, NSEC_PER_MSEC);
		}
		ipa_gsi_wr(GSI_REG_CNTXT_GLOB_IRQ_CLR, GSI_Q6_GP_INT1);

		if (status == 1u || status == 2u) {
			rc = 0;
			break;
		}
		if (status == 6u && attempt < GSI_Q6_HALT_RETRIES) {
			delay_for_interval(GSI_Q6_HALT_RETRY_MS, NSEC_PER_MSEC);
			continue;
		}
		rc = (status == 0u) ? (gp_seen ? -EIO : -ETIMEDOUT) : -EAGAIN;
		break;
	}

	ipa_gsi_wr(GSI_REG_CNTXT_GLOB_IRQ_EN, orig_en & ~GSI_Q6_GP_INT1);
	if (last_status_out != NULL) {
		*last_status_out = status;
	}
	return rc;
}
```

### 5.2 全通道流程与 pre-shutdown HOLB

1. `annibale_ipa_q6_pre_shutdown()`：持有 `ipa_bringup_lock`，当 `ipa_q6_halt != 0` 且 `ipa_reg_vbase != 0` 且 `ipa_power_started` 为真时，对表 §4.2 中的 5 个 Q6 CONS 端点 `{18, 19, 20, 21, 22}` 依次向 `IPA_ENDP_INIT_HOL_BLOCK_EN_n` 连续写两次 `1u`，读回一次做写屏障。
2. `annibale_ipa_q6_halt_all()`：持有 `ipa_bringup_lock`。若 `ipa_q6_halt == 0` 返回 `-EOPNOTSUPP`；若 `!ipa_power_started` 返回 `0`；若 `ipa_gsi_vbase == 0`（已上电但 GSI 寄存器窗未映射）返回 `-ENODEV`。先按原厂 `ipam.ko` `ipa3_q6_post_shutdown_cleanup`（`0x5eb8`）再次对 5 个 Q6 CONS 端点（18～22）双写 `HOL_BLOCK_EN_n = 1`，随后按 `{0, 1, 2, 3, 4, 5, 6, 7, 8}` 依次调用 `ipa_q6_halt_one(ch, &st, &attempts, &stts)`，记录每条通道的状态码与重试次数。全部 9 条返回 `0` 时打印汇总日志并返回 `0`；任一失败立即打印失败通道、状态码与 `GLOB_IRQ_STTS` 并返回负错误码。

### 5.3 代码落点与行数预算

| 文件 | 当前行数 | 改动内容 | 预计变动 |
|---|---:|---|---:|
| `xnu/files/bsd/dev/annibale/annibale_ipa_q6.inc` | 新增 | `ipa_q6_halt` bootarg、`annibale_ipa_q6_halt_enabled()`、`annibale_ipa_ssr_ap_stopped()`、`annibale_ipa_q6_pre_shutdown()`、`annibale_ipa_q6_halt_all()` 与单通道停机状态机 | +220 行 |
| `xnu/files/bsd/dev/annibale/annibale_ipa_gsi.inc` | 427 | 补齐 `GSI_REG_EE_GENERIC_CMD`、`GSI_REG_CNTXT_GLOB_IRQ_STTS`/`EN`/`CLR`、`GSI_GLOB_IRQ_GP_INT1` 常量（按同一基址基准核对） | +5 行 |
| `xnu/files/bsd/dev/annibale/annibale_ipa_smem_cmd.inc` | 575 | 在 `ipa_data_prep_hw_and_cmd_pipe()` 中用 `static bool ipa_core_inited` 仅守护 `ipa_hw_init_core_and_sram()`，保持 `IPA_EP_CMD_TX` 与 `IPA_GSI_CMD_TX_CH` 在 SSR 重建 | +5 行 |
| `xnu/files/bsd/dev/annibale/annibale_ipa_data.inc` | 1158 | `#include "annibale_ipa_q6.inc"` 并在 `annibale_ipa_init()` 解析 `ipa_q6_halt` | +3 行 |
| `xnu/files/bsd/dev/annibale/annibale_modem.c` | 1107 | 声明跨编译单元 IPA Q6／SSR 接口 | +4 行 |
| `xnu/files/bsd/dev/annibale/annibale_modem_ssr.inc` | 229 | 在 `modem_ssr_handle_crash()` 接入 `pre_shutdown`、`halt_all`、`annibale_ipa_ssr_ap_stopped()` 与受控 `modem_ssr_force` 诊断入口 | +60 行 |

全部既有文件改动后均保持在 1200 行以内。

### 5.4 初始化、电源前提与 SSR 重建风险

- **电源与时钟前提**：`annibale_ipa_q6_pre_shutdown()` 与 `annibale_ipa_q6_halt_all()` 仅在 `ipa_power_started == true`（IP0 时钟、ICC 带宽、SMMU S1 旁路与 PAS 15 `ipa_fws` 已激活）时访问 IPA／GSI MMIO。`annibale_ipa_modem_stop()` 停掉 AP EE0 通道并停止 GSI 中断，但保留 IP0 时钟与 PAS 15，符合 Q6 停机前提。
- **重建时避免重复 core/SRAM 初始化**：`annibale_ipa_modem_stop()` 将阶段回退到 `IPA_BRINGUP_GSI` 并递增 `ipa_ssr_generation`。现有 `ipa_data_prep_hw_and_cmd_pipe()`（`annibale_ipa_smem_cmd.inc`）每次进入都会重跑 `ipa_hw_init_core_and_sram()`，而原厂 `ipam.ko` 仅在首次启动执行一次 `ipa3_init_hw()`。Phase 2 实现仅对 `ipa_hw_init_core_and_sram()` 增加成功后置位的 `static bool ipa_core_inited` 闩锁，同时保留 `IPA_EP_CMD_TX` 与 `IPA_GSI_CMD_TX_CH` 在 SSR 中重建，避免首次启动未到 GSI 阶段就崩溃时跳过 core/SRAM 初始化。
- **QMI `INIT_MODEM_DRIVER_CMPLT`（`0x0035`）握手**：现有 `annibale_ipa_qmi.inc:514` 在 `s->is_ssr_bootup == true` 时跳过等待 `0x0035`，而原厂 `ipa_qmi_service.c` 在 SSR 后把 `ipa3_modem_init_cmplt` 清零，并依据 MPSS `INDICATION_REGISTER`/`INIT_MODEM_DRIVER_REQ` 的 `init_pending` 位决定是否等待 `0x0035`。首个真机 SSR 轮须完整打印 `is_ssr_bootup` 下的 QMI 握手序列并按实测对齐。

### 5.5 诊断注入与并发上下文

- **受控 SSR 诊断注入**：若提供 `modem_ssr_force` 诊断入口，不得直接无锁写 `mpss_crashed = true`。必须在调用侧先发 `smp2p_mpss_set_stop()` 通知 MPSS 停机，用原子写置位 `mpss_crashed`，随后调用 `annibale_modem_kick()` 唤醒可能睡眠在 `annibale_ipcc_wait` 的工作线程；同时在 `modem_ssr_handle_crash()` 进入重启前清空 `smp2p_prev` 的 `SMP2P_MPSS_READY` 旧态，防止重启速度过快导致 50 ms 轮询漏掉上升沿。
- **锁序**：`modem_ssr_handle_crash()` 在 modem 工作线程单线程上下文执行；调用 IPA 接口时不持有 `modem_lock`，IPA 内部独占 `ipa_bringup_lock`，不存在互锁环。

## 6. MPSS SSR 完整时序

`modem_ssr_handle_crash()` 调整后的完整顺序如下：

1. 停用活动会话与代理：`annibale_bb_modem_reset()`、`annibale_qrtr_detach_node(QRTR_NODE_MPSS)`、`mpss_qrtr_stop()`、停用 RMTFS/TFTP 活动请求并递增 `mpss_restart_count`。
2. 停用 AP 侧 IPA/GSI 通道：`annibale_ipa_modem_stop()`（停 AP EE0 RX/TX 通道、关 GSI IRQ、清 `ipa_gsi_dma_active`、回退 `stage = IPA_BRINGUP_GSI` 并递增 `ipa_ssr_generation`）。
3. 若 `annibale_ipa_q6_halt_enabled()` 为真，调用 `annibale_ipa_q6_pre_shutdown()` 对 Q6 CONS 端点 18～22 写两次 `HOL_BLOCK_EN_n = 1`。
4. 关闭 MPSS 子系统：`PAS_SHUTDOWN(4)`。
5. 若 `annibale_ipa_q6_halt_enabled()` 为真：
   - 调用 `int q6_rc = annibale_ipa_q6_halt_all()`。
   - 若 `q6_rc != 0` 或 `!annibale_ipa_ssr_ap_stopped()`，记录失败码与原因，保持 MPSS 离线并返回，禁止进入重启。
6. 若 `annibale_ipa_q6_halt_enabled()` 为假：
   - 沿用原保守门控：若 `!annibale_ipa_return_safe()`，记录 `left off: IPA active` 并保持 MPSS 离线返回。
7. 清理 `smp2p_prev` 的旧 `READY` 位，调用 `modem_bringup_sequence()` 重新装载、鉴权并拉起 MPSS。
8. MPSS 重新发出 `SMP2P_MPSS_READY` 与 QRTR 服务公告后，恢复 `AnnibaleBaseband`、`QMI_IPA` 握手、AP GSI 通道重建、`pdp_ip0`/`pdp_ip1` 数据面与 IMS 注册。

2026-12-27 真机进展：`9519c0dd` 已补齐 `DSM1`/`DSM2` 停机归还与重启重分配及 `RESTART_DONE` 清 `smp2p_prev`，Wave 6B `r2`（`ipa_data=0 ipa_q6_halt=1 modem_ssr_force=2`）实测完成无 IPA 全量冷启 SSR（`HYP_UNASSIGN dsm1/dsm2=(0,0)` → `SMP2P READY in 700 ms` → `modem_state=4`，0 复位）。

下一步针对 `ipa_data=1` 补齐原厂 `ipam.ko` 差异 B：将第 5 步 `annibale_ipa_q6_halt_all()` 前移至第 4 步 `PAS_SHUTDOWN(4)` 之前，并补齐 Q6 过滤／路由表清理与 Q6 PROD 挂起后再复测 `ipa_data=1 ipa_q6_halt=1 modem_ssr_force=2`，详见 [Wave 6B r2 验收](../analysis/2026-12-27-wave3-cellular-p66-ipa-audit.md#74-wave-6b-r2-实测验收差异-a-修复消除无-ipa-二次拉起复位9519c0dd)。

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
| `tools/tests/test-annibale-ipa-q6.py`（新增） | 9 条 Q6 通道顺序与命令字 `1 \| (ch<<5) \| (1<<13)`、`GLOB_IRQ_CLR`/`EN` 读写顺序、`SCRATCH_0` 状态 `1`/`2` 通过、状态 `6` 重试 10 次成功与超限失败、`GP_INT1` 置位但 `SCRATCH_0==0` 时 2 ms 重读、非 `1`/`2` 与超时立即中止、不访问 EE1 `0x26000`、`annibale_ipa_q6_pre_shutdown()` 对 5 个 Q6 CONS 端点各写两次 `HOL_BLOCK_EN_n=1`、含至少 6 个针对性 mutation 检查 |
| `tools/tests/test-annibale-modem-ssr.py`（扩展） | `ipa_q6_halt=0` 时保持 `!annibale_ipa_return_safe()` 拦截；`ipa_q6_halt=1` 且 `ipa_power_started=true`、`ipa_gsi_dma_active=false`、Q6 halt 成功时放行 `modem_bringup_sequence()`；Q6 halt 失败或 `ipa_gsi_dma_active=true` 时拦截并保持离线；`annibale_ipa_return_safe()` 退回 loader 语义不变 |
| `tools/tests/test-annibale-bb-mux.py`（扩展） | 分订阅 `0xa5=0` → 下发 `0x11`（无 bit 6）+ `0x2e=3` + `0x17=0`（副卡先经 `0x45` 绑定）；`0xa5=1` → 下发 `0x11`（含 bit 6）+ `0x2e=0`；关 5G 期间 CommCenter 后续标准 `0x33` `TLV 0x11` 的 bit 6 被掩码清除；MPSS 复位清空 `bb_rat` 状态 |
| `tools/tests/test-annibale-bb-activation.py` | 既有双槽激活回归保持全部成功 |

### 10.2 真机批次

| 批次 | 依赖前提 | 验证项与通过标准 |
|---|---|---|
| 批次 A（SSR 专项） | 无 SIM 即可启动首轮验证（有 SIM 更好） | A1：`ipa_q6_halt=1` 触发单次受控 SSR，确认 9 条 Q6 通道全部返回 `1`/`2`、无 `HARD_RESET`、MPSS 回到 `SMP2P_MPSS_READY`、确认 `QMI_IPA` `is_ssr_bootup` 握手与无重复 `ipa_hw_init_core_and_sram()` 异常；A2：连续 3 次 SSR 均恢复且无内存／端口泄漏；A3：带 SIM 时每次 SSR 后重新驻网并恢复 `pdp_ip0` 流量。 |
| 批次 B（`#7` 与 §9.27） | 已插物理 SIM 且用户解锁 PIN | B1：设置切「4G」后 `oem log` 出现 `0x33`（`0x11`+`0x2e=3`）`error 0`、`0x34` 读回生效、服务系统切至 LTE；B2：LTE 下状态栏显示 `4G`（确认 `DataIndicatorOverrideForLTE` 生效）；B3：切回「自动 5G」恢复 5G；B4：单变量移除 `inject_bb.c` 项 3 后收发短信正常。 |
| 批次 C（`#66` 与双卡／长稳） | 已插物理 SIM（双卡需两张卡） | C1：复现首通电话挂断后的二次来电，区分音频侧与基带侧日志；C2：暗屏进入 SS3 后呼入测试 IPCC/IPA 唤醒；C3：双物理卡同时驻网与默认数据切换；C4：飞行模式 3 次与 30 分钟纯蜂窝流量压测。 |

## 11. 分阶段实施与风险回退

1. **阶段 2A（IPA Q6 停机与 MPSS SSR）**：新增 `annibale_ipa_q6.inc`，接入 `annibale_ipa.c`、`annibale_ipa_gsi.inc`、`annibale_ipa_data.inc`、`annibale_ipa_qmi.inc`、`annibale_modem_ssr.inc`，先以 `ipa_q6_halt=0` 默认值交付并通过 `test-annibale-ipa-q6.py` 与 `test-annibale-modem-ssr.py`。回退方式：命令行保持 `ipa_q6_halt=0` 即退回现有行为。
2. **阶段 2B（GH `#7` 4G 开关）**：在 `AnnibaleBasebandPolicy.inc` 与 `AnnibaleBaseband.cpp` 实现分订阅 `bb_rat`（`0xa5` → `0x11` + `0x2e` + `0x17=0` 及后续 `0x11` bit 6 掩码），补齐 `test-annibale-bb-mux.py`。回退方式：回退对应提交即可恢复原样，且 `TLV 0x17=0` 不写调制解调器持久 NV。
3. **阶段 2C（§9.27 清理与 `#66` 真机定因）**：取得确认后单变量移除 `inject_bb.c` 无效项 3；待带 SIM 真机完成批次 A～C 实测后，按日志根因决定是否需要补 IPCC/IPA 唤醒或 `RTPManager` 释放保护，再统一将 `ipa_q6_halt` 默认值切为 `1`。

## 12. 参考

- [P13 基带根因分析与真机进展](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md)（含 §9.26 waitq、§9.27 `libannibale-bb.dylib` 登记表、§9.28 `#66`）
- [蜂窝与天气后续计划（2026-12-08）](2026-12-08-cellular-weather-followup.md)
- [电源与休眠设计（2026-12-21）](2026-12-21-power-sleep-usb-design.md)（含 §4.6 SM8750 PDC 唤醒区间）
- [P33 与 P13 交接记录（2026-12-26）](../progress/2026-12-26-p33-p13-handoff.md)
- [硬件映射表](../analysis/annibale-hw-map.md)
- [UniXNU 变更复核（2026-12-25）](../analysis/2026-12-25-unixnu-changelog-review.md)
