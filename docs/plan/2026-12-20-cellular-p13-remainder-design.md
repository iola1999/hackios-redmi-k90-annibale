# P13 蜂窝尾项技术设计：IPA Q6 GSI 停机、MPSS SSR 与剩余验收

日期：2026-12-20，2026-12-25 按原厂模块修订停机流程。状态：设计稿，未改代码。范围：P13 中除双卡外的剩余项。

## 1. 结论与范围

P13 当前已通过 5G SA 注册、VoNR、短信、纯蜂窝双栈与 QTEE CPFM 长稳。剩余阻塞点是 IPA 活动时 MPSS SSR 无法自动重启：`annibale_ipa_return_safe()` 只确认 AP EE0 的 GSI 通道已停，Q6 EE1 的 9 条 GSI 通道未被确认停止；直接执行第二次 `modem_bringup_sequence()` 会触发 `PS_HOLD@RESET type HARD_RESET`。本文给出 Q6 EE GSI 停机的寄存器级设计、SSR 时序、失败回退与剩余项验收矩阵。

- 本文覆盖：IPA 5.5 Q6 EE GSI 停机、带 IPA 活动的 MPSS SSR、弱信号与多运营商验收、无卡待机复核、RPMB #20 冷启动复核、SystemStatus 界面验收、高流量压测。
- 本文不覆盖：双卡/DSDS、UIM 分槽、NAS 分订阅端口、BSP 激活。这些由另一会话负责，本文不修改对应文件。
- 本文不覆盖：GPS、传感器、蓝牙、显示、Wi-Fi；这些已有独立设计文档。
- 本文不覆盖：原版 CommCenter 接管与必要的二进制副本改写；该路径按 P13 既有授权单独推进。
- 本文是静态分析与设计文档，不包含代码补丁。文中的伪代码用于固定接口、寄存器和判定顺序，落地时按仓库代码风格改写。

已知双卡会话占用的文件如下。本文只读引用，不修改；落地前用 `git status` 再核对一次，若并行会话扩大范围，以实际占用为准。

| 仓库 | 文件 |
| --- | --- |
| `hackios-xnu-kernel` | `tools/tests/test-annibale-bb-activation.py` |
| `hackios-xnu-kernel` | `tools/tests/test-annibale-bb-mux.py` |
| `hackios-xnu-kernel` | `xnu/files/bsd/dev/annibale/annibale_bb_activation.h` |
| `hackios-xnu-kernel` | `xnu/files/bsd/dev/annibale/annibale_bb_qmux.h` |
| `hackios-xnu-kernel` | `xnu/files/iokit/Kernel/AnnibaleBaseband.cpp` |
| `hackios-xnu-kernel` | `xnu/files/iokit/Kernel/AnnibaleBasebandPolicy.inc` |

## 2. 关键决策

| 编号 | 决策 | 理由与可调整点 |
| --- | --- | --- |
| D1 | 以 Q6 EE GSI 停机作为主修复，先不做 IPA 全量重置 | 原厂 `ipam.ko` 的 SSR 路径包含 Q6 停机；全量重置影响面更大，留作 Q6 停机无效时的后备方案 |
| D2 | 新增接口 `bool annibale_ipa_q6_halt_all(void)` | 返回值直接表达“Q6 是否已停止并可重启 MPSS”，调用方不需要理解寄存器细节 |
| D3 | 调用点放在 PAS_SHUTDOWN 与 AOSS 下电之后、重启判定之前 | Q6 固件已经停止，此时发 halt 不会与 Q6 活动通道竞争；与 `ipa3_q6_post_shutdown_cleanup` 的顺序一致 |
| D4 | 状态码 6（重试）最多重试 10 次，每次间隔 5～10 ms。重试用尽、命令超时、状态码 3～5 或 7、chstate 未回到 idle 时判定失败，让 MPSS 保持离线 | 重试次数和间隔与原厂一致，出处见 §4.4。失败时保持离线比再次触发整机 HARD_RESET 安全；设备仍可使用 iOS 桌面和 Wi-Fi |
| D5 | 首个诊断载荷默认 `ipa_q6_halt=0`，显式置 1 验证；验收通过后默认改为 1 | 先隔离新路径的变量；通过后按“功能默认开启”规则切为默认开启，保留 0 作为回退 |
| D6 | 不修改双卡会话占用的 6 个文件 | 避免与并行工作树冲突；Q6 halt 通过导出函数供后续双卡路径复用 |
| D7 | 首版在停止通道前执行 HOLB 规避，不实现 Q6 pre-shutdown 流控与 Q6 filter/routing 表清理 | 原厂 `ipa3_q6_post_shutdown_cleanup` 在停止通道前调用 `ipa3_q6_avoid_holb`，它属于停机后步骤。流控和表清理只在 `ipa3_q6_pre_shutdown_cleanup` 中，首版先验证停机后步骤是否足够 |

### 2.1 对外接口

```c
/* 返回 true：Q6 EE1 的 9 条 GSI 通道均已处于可重启 MPSS 的状态，或 IPA 从未启动。
 * 返回 false：Q6 halt 未确认；调用方必须让 MPSS 保持离线。 */
bool annibale_ipa_q6_halt_all(void);
```

接口语义：

- `true` 覆盖三种情况：IPA 从未启动且 GSI 窗口未映射；所有 Q6 通道在 halt 后处于 `NOT_ALLOCATED`、`ALLOCATED` 或 `STOPPED`；通道原本就处于这三种状态。
- `false` 覆盖：GSI 窗口已映射但读取失败；任一通道 halt 超时；状态码 6 重试 10 次后仍为 6；状态码为 3～5 或 7；halt 后 chstate 仍为 `STARTED`、`STOP_IN_PROC`、`FLOW_CONTROL` 或 `ERROR`。
- 该函数先对 5 个 Q6 接收端点打开 HOLB 丢包，再停止 Q6 EE1 通道。它不触碰 AP EE0 的 WAN TX/RX/CMD 通道和端点，也不修改 IPA endpoint 映射。

### 2.2 启动参数

| 参数 | 首版默认 | 验收后默认 | 作用 |
| --- | --- | --- | --- |
| `ipa_q6_halt` | 0 | 1 | 0 时 SSR 保持当前“检测到 IPA 活动就下电基带”的行为；1 时执行 Q6 halt |
| `modem_ssr_test` | 0 | 0 | 1 时允许写 `kern.annibale.modem_ssr_force`，把 `mpss_crashed` 置位以注入一轮 SSR |
| `ipa_q6_flowctl` | 0 | 0 | 预留；首版不实现。Q6 halt 不足时再启用 pre-shutdown 流控分支 |

## 3. 当前状态与剩余项

| 项目 | 状态 | 当前证据 | 本文动作 |
| --- | --- | --- | --- |
| 5G SA、VoNR、短信、纯蜂窝双栈 | ✅ 通过 | `p13-qtee3` 内核 SHA-256 前缀 `db3e75b5e92b`，`qtee_pfm_ok=7/7`，连续 16 分钟以上 `mpss_stops=0` | 作为回归基线 |
| 带 IPA 活动的 MPSS SSR | ❌ 失败 | `p13-ipa21-ssr1` 实测 PAS_SHUTDOWN、AOSS 下电与投票释放均完成；未停 Q6 就重启会触发整机 HARD_RESET | 本文核心设计 |
| 弱信号切网与多运营商 | 🔍 未验证 | 现有验收集中在固定位置 5G SA 注册，缺少小区边缘、飞行模式与多运营商对照 | 第 7 节验收矩阵 |
| 无卡待机 #5 | 🔍 待复核 | 当前测试机显示静止灰点，NAS 最后报告搜索中；反馈者的持续搜网画面未在同版复现 | 第 8.1 节对照 |
| RPMB #20 | ⚠️ 有风险 | 248 帧固定限制已修，宿主回归成功；原机原卡冷启动待验 | 第 9.1 节 |
| SystemStatus 界面 | 🔍 待验证 | 宿主回退测试已覆盖；实卡 5G、独立模式回退与 SSR 后清旧状态待真机确认 | 第 8.2 节 |
| 双卡 | 另一会话 | 电信与广电双卡显示重复、广电卡业务异常 | 本文不涉及 |

## 4. Q6 EE GSI 停机静态依据

原厂 `ipam.ko` 在 MPSS 停机后调用 `ipa3_q6_post_shutdown_cleanup`：先递增 IPA 时钟，再调用 `ipa3_q6_avoid_holb`，然后在 `ipa_hw_type >= 0xe` 时调用 `ipa3_halt_q6_gsi_channels(1)`，最后递减时钟。`ipa3_halt_q6_gsi_channels` 遍历 IPA endpoint 映射表，对每个 Q6 EE 条目调用 `gsi_halt_channel_ee(ch_id, ee, &err)`。K90 的 IPA 5.5 对应 `ipa3_ep_mapping` 第 22 行。

| 对象 | 地址/字段 | 结论 |
| --- | --- | --- |
| `ipam.ko` `ipa3_q6_post_shutdown_cleanup` | `0x5e68` | 增时钟；`0x5eb8` 调用 `ipa3_q6_avoid_holb`；`ipa_hw_type >= 0xe` 时在 `0x5ed4` 调用 `ipa3_halt_q6_gsi_channels(1)`；减时钟 |
| `ipam.ko` `ipa3_q6_avoid_holb` | `0x5d00` | 对每个有效的 Q6 接收端点写 `IPA_ENDP_INIT_HOL_BLOCK_EN_n = 1`；`ipa_hw_type >= 0xe` 时在 `0x5e28` 再写一次 |
| `ipam.ko` `ipa3_halt_q6_gsi_channels` | `0x60f8` | 遍历索引 `0..0x85`，跳过 `ipa_get_ep_mapping(idx) == -1`；对有效 Q6 条目调用 `gsi_halt_channel_ee`；返回 -12 时在 `0x6284`～`0x62b4` 重试 |
| `ipam.ko` `ipa3_ep_mapping` | `.rodata 0x66d54`，行大小 `0x1b38`，条目 `0x34` | IPA 5.5 为第 22 行；`+0x18` 为 GSI channel，`+0x24` 为 EE |
| `gsim.ko` `gsi_halt_channel_ee` | `0xff24` | 参数顺序 `(ch_id, ee, int *err)`；寄存器序列与状态码见下 |
| `gsi-5_5-regs.json` | EE stride `0x12000` | AP EE0 控制窗口在 `0x25000` 段；Q6 EE1 通道上下文在 `0x26000` 段 |

### 4.1 寄存器

Q6 halt 命令由 AP EE0 的控制窗口发出，目标 EE 写在命令字段里。Q6 通道状态从 EE1 的通道上下文读取。

| 名称 | 偏移 | 用途 |
| --- | --- | --- |
| `GSI_EE_n_CNTXT_GLOB_IRQ_EN` | `0x25204` | halt 前置位 bit 1，结束后恢复原值 |
| `GSI_EE_n_GSI_EE_GENERIC_CMD` | `0x25018` | 写入 halt 命令 |
| `GSI_EE_n_CNTXT_SCRATCH_0` | `0x25400` | bits 5..7 为命令完成状态；写命令前清 bits 5..7 |
| `IPA_ENDP_INIT_HOL_BLOCK_EN_n` | IPA 配置窗口 `0x102c + 0x80 * ep` | 写 1 打开 HOLB 丢包；K90 已有定义 `IPA_EP_HOL_BLOCK_EN(n)` |
| `GSI_EE_n_GSI_STATUS` | `0x25000` | AP EE0 状态；调试时可读 |
| `GSI_EE_n_GSI_CH_k_CNTXT_0` | `0x14000 + 0x12000 * ee + 0x80 * k` | chstate 位于 bits 23..20 |
| Q6 EE1 通道上下文 | `0x26000 + 0x80 * k` | 读取 Q6 通道 chstate |
| Q6 EE1 控制窗口 | `0x37000` | 只读调试；halt 命令仍从 AP EE0 发出 |

`GSI_EE_n_GSI_EE_GENERIC_CMD` 的 v3.0 字段：

| 字段 | 位 | 值 |
| --- | --- | --- |
| opcode | 4..0 | 1（halt） |
| channel | 12..5 | 0..8 |
| EE | 16..13 | 1（Q6） |

示例：channel 7 的命令值为 `1 | (7 << 5) | (1 << 13) = 0x20e1`。channel 0 为 `0x2001`，channel 8 为 `0x2101`。

### 4.2 Q6 通道表

下表来自 `ipa3_ep_mapping` 第 22 行的 EE=1 条目，按 channel 升序排列。二进制中的原顺序为 3、0、7、1、2、5、6、4、8，halt 循环不依赖顺序。

| GSI channel | IPA endpoint | client | HOLB 规避 |
| ---: | ---: | --- | --- |
| 0 | 12 | `Q6_WAN_PROD` | 否 |
| 1 | 13 | `Q6_CMD_PROD` | 否 |
| 2 | 15 | `Q6_DL_NLO_DATA_PROD` | 否 |
| 3 | 18 | `Q6_LAN_CONS` | 是 |
| 4 | 19 | `Q6_QBAP_STATUS_CONS` | 是 |
| 5 | 20 | `Q6_UL_NLO_DATA_CONS` | 是 |
| 6 | 21 | `Q6_UL_NLO_ACK_CONS` | 是 |
| 7 | 22 | `Q6_WAN_CONS` | 是 |
| 8 | 5 | `Q6_DL_NLO_LL_DATA_PROD` | 否 |

client 名称按表项索引对应[厂商枚举](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/include/uapi/linux/msm_ipa.h#L401-L509)。`_CONS` 端点由 IPA 写出、Q6 接收，需要 HOLB 规避；`_PROD` 端点不写该寄存器。

AP EE0 的已知通道为 ch11/ep2、ch1/ep24、ch12/ep14、ch4/ep23。Q6 halt 不得触碰这些通道。channel 号按 EE 独立解释；ch1 与 ch4 在 EE0 与 EE1 是不同通道，命令中的 EE 字段保证只命中 Q6 侧。

### 4.3 状态判定

`GSI_EE_n_GSI_CH_k_CNTXT_0` 的 chstate：

| chstate | 含义 | 处理 |
| ---: | --- | --- |
| 0 | `NOT_ALLOCATED` | 跳过 |
| 1 | `ALLOCATED` | 跳过；已分配但未启动，不产生 DMA |
| 2 | `STARTED` | 发 halt |
| 3 | `STOPPED` | 跳过 |
| 4 | `STOP_IN_PROC` | 发 halt，等待进入 `STOPPED` |
| 5 | `FLOW_CONTROL` | 发 halt |
| 0xf | `ERROR` | 发 halt；失败即中止 |

`GSI_EE_n_CNTXT_SCRATCH_0` 的 bits 5..7：

| 状态值 | 厂商含义 | 处理 |
| ---: | --- | --- |
| 0 | 未返回 | 轮询到 1252 ms，再等 1～2 ms 复读一次；仍为 0 判超时 |
| 1 | `SUCCESS` | 命令完成，继续检查 chstate |
| 2 | `CHANNEL_NOT_RUNNING` | 通道本就未运行，继续检查 chstate |
| 3、4、5 | 方向错误、通道类型错误、通道号错误 | 判失败；说明通道表或命令编码有误，不重试 |
| 6 | `RETRY` | 等 5～10 ms 后重发同一命令，最多重试 10 次；用尽后判失败 |
| 7 | `OUT_OF_RESOURCES` | 判失败，不重试 |

原厂对 `gsi_halt_channel_ee` 的非零、非 6 状态都返回成功，只记录状态码。本文对 3、4、5、7 判失败，因为原厂停机后不依赖返回值决定是否重启，K90 需要据此避免 HARD_RESET。

### 4.4 时间与次数的出处

下表的源码行号来自 [OnePlus SM8750 dataipa `d50b305f`](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/tree/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm)，模块地址来自 K90 自己的 `gsim.ko` 与 `ipam.ko`。两者一致。

| 参数 | 源码 | K90 模块 | 本文取值 |
| --- | --- | --- | --- |
| 单条命令等待 | `gsi/gsi.c:33`、`:5016-5017` | `gsim.ko` `0x10020`，`0x139`，即 313 个 jiffies | 1252 ms |
| 无应答复读 | `gsi/gsi.c:45-46`、`:5033-5045` | `gsim.ko` `0x102e8`，1000～2000 µs | 1～2 ms 后读一次 |
| 状态码 6 的含义 | `gsi/gsi.h:1676`、`gsi/gsi.c:5026-5031` | `gsim.ko` `0x10050`，等于 6 时返回 -12 | 重试 |
| 状态码 7 的含义 | `gsi/gsi.h:1677` | halt 函数没有单独分支 | 判失败 |
| 重试次数 | `ipa/ipa_v3/ipa_i.h:302`、`ipa/ipa_v3/ipa.c:4837-4849` | `ipam.ko` `0x62a4`～`0x62b4` | 首次之外最多 10 次 |
| 重试间隔 | `ipa/ipa_v3/ipa_i.h:407-408` | `ipam.ko` `0x6284`，5000～10000 µs | 5～10 ms |
| HOLB 规避的位置 | `ipa/ipa_v3/ipa.c:5580-5597` | `ipam.ko` `0x5eb8`，早于 `0x5ed4` 的停止调用 | 停止通道之前 |
| HOLB 写两次 | `ipa/ipa_v3/ipa.c:4785-4805` | `ipam.ko` `0x5e08`、`0x5e28` | 写两次，不改定时器 |

- 返回值 -12 是 `-GSI_STATUS_AGAIN`（`gsi/gsi.h:136`），数值与 Linux 的 `-ENOMEM` 相同，不能按 errno 解读。
- 源码中 `GSI_CMD_TIMEOUT` 为 `5*HZ`，又经 `msecs_to_jiffies()` 换算，实际等待随 HZ 变化。313 个 jiffies 与 HZ=250 的换算结果相符，折合 1252 ms。K90 内核的 HZ 没有另行读取。
- 源码注释要求不要把 Q6 端点的 HOLB 定时器清零。K90 现有的 `ipa_ep_holb_drop()` 会先写 0 并清零定时器，因此不能直接用于 Q6 端点。

## 5. Q6 停机实现设计

### 5.1 单通道流程

1. 读取 `GLOB_IRQ_EN`，置位 bit 1，写回。
2. 读取 `SCRATCH_0`，清 bits 5..7，写回。
3. 写入 `GENERIC_CMD = 1 | (ch << 5) | (1 << 13)`。
4. 每次间隔 1 ms 读取 `SCRATCH_0` bits 5..7，最多 1252 次。状态非零即退出轮询。
5. 到上限仍为 0 时，等 2 ms 再读一次；仍为 0 判超时。
6. 恢复 `GLOB_IRQ_EN` 原值。
7. 状态为 6 且重试未满 10 次时，等 5 ms 后回到第 1 步。重试间隔取原厂区间的下限，实际延时不会短于 5 ms。
8. 最终状态为 1 或 2 返回 true，由调用方继续检查 chstate。其余情况返回 false，并把状态码交给调用方记录。

伪代码：

```c
#define GSI_Q6_EE               1u
#define GSI_Q6_HALT_POLLS       1252u   /* gsim.ko 0x10020: 313 jiffies */
#define GSI_Q6_HALT_RETRIES     10u     /* IPA_GSI_CHANNEL_STOP_MAX_RETRY */
#define GSI_Q6_HALT_RETRY_MS    5u      /* IPA_GSI_CHANNEL_HALT_MIN_SLEEP */

enum { GSI_GEN_OK = 1, GSI_GEN_NOT_RUNNING = 2, GSI_GEN_RETRY = 6 };

/* 一条命令：返回 SCRATCH_0 的状态码，0 表示超时。 */
static uint32_t
ipa_q6_halt_command(uint32_t ch)
{
	uint32_t irq = ipa_gsi_rd(GSI_REG_CNTXT_GLOB_IRQ_EN);
	uint32_t scratch, status = 0;

	ipa_gsi_wr(GSI_REG_CNTXT_GLOB_IRQ_EN, irq | (1u << 1));
	scratch = ipa_gsi_rd(GSI_REG_CNTXT_SCRATCH_0);
	ipa_gsi_wr(GSI_REG_CNTXT_SCRATCH_0, scratch & ~0xE0u);
	ipa_gsi_wr(GSI_REG_GSI_EE_GENERIC_CMD,
	    1u | ((ch & 0xffu) << 5) | (GSI_Q6_EE << 13));

	for (unsigned i = 0; i < GSI_Q6_HALT_POLLS && status == 0; i++) {
		delay_for_interval(1, NSEC_PER_MSEC);
		status = (ipa_gsi_rd(GSI_REG_CNTXT_SCRATCH_0) >> 5) & 7u;
	}
	if (status == 0) {
		delay_for_interval(2, NSEC_PER_MSEC);
		status = (ipa_gsi_rd(GSI_REG_CNTXT_SCRATCH_0) >> 5) & 7u;
	}
	ipa_gsi_wr(GSI_REG_CNTXT_GLOB_IRQ_EN, irq);
	return status;
}

static bool
ipa_q6_halt_one(uint32_t ch, uint32_t *status_out, unsigned *retries_out)
{
	uint32_t status = ipa_q6_halt_command(ch);
	unsigned retries = 0;

	while (status == GSI_GEN_RETRY && retries < GSI_Q6_HALT_RETRIES) {
		delay_for_interval(GSI_Q6_HALT_RETRY_MS, NSEC_PER_MSEC);
		status = ipa_q6_halt_command(ch);
		retries++;
	}
	*status_out = status;
	*retries_out = retries;
	return status == GSI_GEN_OK || status == GSI_GEN_NOT_RUNNING;
}

/* 停止通道前：5 个 Q6 接收端点各写两次，不碰定时器。 */
static void
ipa_q6_avoid_holb(void)
{
	static const uint8_t cons_eps[] = { 18, 19, 20, 21, 22 };

	for (unsigned i = 0; i < sizeof(cons_eps); i++) {
		ipa_device_ep_ops.wr(IPA_EP_HOL_BLOCK_EN(cons_eps[i]), 1u);
		ipa_device_ep_ops.wr(IPA_EP_HOL_BLOCK_EN(cons_eps[i]), 1u);
	}
}
```

`ipa_gsi_rd`/`ipa_gsi_wr` 已经包含 `dsb`，halt 序列不额外插入屏障。

### 5.2 全通道流程

1. 若 `ipa_gsi_vbase == 0`，返回 `!ipa_power_started`。IPA 从未启动时没有 Q6 通道需要停；IPA 启动过但窗口未映射时无法确认，返回 false。
2. 调用 `ipa_q6_avoid_holb()`。IPA 配置窗口未映射时跳过后续步骤并返回 false。
3. 按第 4.2 节的 9 条通道依次读取 chstate。
4. `NOT_ALLOCATED`、`ALLOCATED`、`STOPPED` 直接跳过。
5. `STARTED`、`STOP_IN_PROC`、`FLOW_CONTROL`、`ERROR` 调用 `ipa_q6_halt_one`。
6. 单通道失败立即中止，剩余通道标记未验证。原厂会记录错误并继续停止其余通道；本文失败后基带保持离线，不再需要后续通道的结果。
7. halt 成功后最多再等 100 ms，让 chstate 更新；仍未回到 `NOT_ALLOCATED`、`ALLOCATED` 或 `STOPPED` 判失败。这 100 ms 是本文自定的上限，原厂停机后不检查 chstate。
8. 打印一行汇总：`annibale-ipa: Q6 halt: halted=%u skipped=%u failed=%u retries=%u status=%u idle=%d`。
9. 任一步失败返回 false；全部通过返回 true。

9 条通道都很快返回重试码时，重试间隔合计不超过 1 秒。单条命令超时约 1.25 秒并立即中止。全函数另设 4 秒总上限，防止多条命令都接近超时才返回而长时间占用 modem 工作线程。总上限由本文自定，到时按失败处理。

重启后由 Q6 重新配置自己的端点，HOLB 丢包是否随之关闭没有静态依据。首轮真机在 `nas_reg=1` 后读回 5 个端点的 `HOL_BLOCK_EN`，并与 SSR 前比较。

### 5.3 代码落点

| 文件 | 改动 | 估计行数 |
| --- | --- | ---: |
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_q6.inc` | 新建；寄存器定义、通道表、HOLB 规避、重试、单通道与全通道实现、诊断 sysctl | 220～270 |
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c` | 增加 `annibale_ipa_q6_init()` 与 `annibale_ipa_q6_halt_all()` 原型；在文件末尾 `annibale_ipa_data.inc` 之后包含新文件 | 5 |
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_data.inc` | `annibale_ipa_init()` 中调用 `annibale_ipa_q6_init()` | 1 |
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c` | 增加 `extern bool annibale_ipa_q6_halt_all(void);`；解析 `modem_ssr_test` 启动参数 | 3 |
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_ssr.inc` | PAS_SHUTDOWN 后调用 Q6 halt；调整重启判定顺序；日志增加 Q6 字段；诊断 sysctl | 20～30 |
| `hackios-xnu-kernel/tools/tests/test-annibale-ipa-q6.py` | 新建宿主测试；模拟寄存器、命令编码、HOLB 写入顺序、超时、状态 6 重试、状态 7、chstate 检查 | 260～320 |
| `hackios-xnu-kernel/tools/tests/test-annibale-ipa-gsi.py` | 增加新寄存器偏移与 Q6 EE1 上下文基址的静态断言 | 5 |
| `hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py` | 增加 Q6 halt 成功、失败、超时三条判定分支 | 30～50 |

新文件保持在 1200 行以内；`annibale_modem_ssr.inc` 当前约 220 行，增加后仍远低于限额。

### 5.4 初始化与电源前提

`annibale_ipa_q6_init()` 只解析 `ipa_q6_halt` 与 `ipa_q6_flowctl`，不访问寄存器。当前 IPA 实现成功执行 `ipa_data_power_acquire()` 后保留 IP0/ICC 投票，`ipa_gsi_vbase` 也保持映射；Q6 halt 直接复用该窗口，不重复投票。若后续加入 IPA 电源释放，必须在释放前完成 Q6 halt，或在 halt 前重新获取投票。

### 5.5 诊断注入

真机注入使用 `modem_ssr_test=1` 启动参数与 `kern.annibale.modem_ssr_force` 写接口：

- 写入 1 时把 `mpss_crashed` 置位，`modem_ssr_tick` 按正常 err-fatal 路径调用 `modem_ssr_handle_crash()`。
- 该接口只在 `modem_ssr_test=1` 时接受写入，其他情况返回 `EPERM`。
- 发布载荷不设置 `modem_ssr_test=1`，接口保持不可用。
- 注入轮仍需满足“一轮一个变量”；同一轮只改变 Q6 halt 开关，不叠加弱信号或无卡变量。

### 5.6 并发与上下文

`annibale_ipa_q6_halt_all()` 在 modem 工作线程中调用，调用链为 `modem_ssr_tick` → `modem_ssr_handle_crash`。同一线程在 `annibale_ipa_modem_step()` 之前完成 halt，当前不存在 IPA bring-up 并发。`annibale_ipa_modem_stop()` 已经在内部持有并释放 `ipa_bringup_lock`；Q6 halt 不重复加锁。若以后把 halt 暴露给其他线程，需要在入口处获取 `ipa_bringup_lock`，并在调用前确认 `ipa_gsi_vbase` 仍有效。GSI 类型中断掩码目前只开 IEOB，halt 期间打开的 GP_INT1 不会触发 K90 的中断处理，完成状态靠轮询读取。

## 6. MPSS SSR 完整时序

```text
err-fatal 上升
  -> mpss_qrtr_stop()
       -> annibale_ipa_modem_stop()
            -> 停 AP EE0 WAN TX/RX/CMD 通道与事件环
            -> 确认 ipa_gsi_dma_active == false
  -> modem_ssr_forget_clients()
  -> modem_wds_route_remove()
  -> PAS_SHUTDOWN(modem, 4) / PAS_SHUTDOWN(modem_dtb, 38)
  -> AOSS load_state off + 代理投票释放
  -> 清 MPSS 持有的 SMEM 锁
  -> annibale_ipa_q6_halt_all()          [新增]
       -> 5 个 Q6 接收端点打开 HOLB 丢包
       -> 停止 9 条 Q6 通道，状态码 6 有限重试
  -> annibale_ipa_return_safe()          [保持 AP 侧语义]
  -> modem_bringup_sequence()
  -> IPA QMI 握手 is_ssr_bootup=1
  -> Q6 通道由 IPA 固件重新分配
```

重启判定按下表顺序执行，先命中的分支生效：

| 条件 | `outcome` | 行为 |
| --- | --- | --- |
| `!terminal` | `left off: PAS transaction not settled` | 保持离线 |
| `!was_running` | `left off: it had not reached READY` | 保持离线 |
| `!released` | `left off: PAS_SHUTDOWN failed` | 保持离线 |
| `mpss_stopping` | `left off: stop requested` | 保持离线，按正常停机收尾 |
| `ipa_q6_halt=1 && !q6_halted` | `left off: Q6 GSI active` | 保持离线；日志记录失败通道与状态 |
| `!annibale_ipa_return_safe()` | `left off: IPA active` | 保持离线；AP teardown 未确认 |
| `mpss_restart_count >= MPSS_SSR_MAX_RESTARTS` | `left off: restart limit reached` | 保持离线 |
| 其他 | `restarting` | `modem_bringup_sequence()` |

`q6_halted` 只在 `released && was_running && !mpss_stopping && ipa_q6_halt=1` 时执行 halt 并赋值。其他情况不调用 halt，避免在正常停机或未运行状态下增加延迟。`ipa_q6_halt=0` 时跳过 Q6 分支，回落到现有 `annibale_ipa_return_safe()` 判定，日志与当前版本一致。

重启后检查：

- `ipa_bringup_state.stage` 从 `IPA_BRINGUP_GSI` 继续，最终到 `READY`。
- `kern.annibale.ipa_status` 的 `ready=1`，`qmi=1`，`dpm=1`。
- Q6 通道 chstate 回到 `STARTED` 或 `ALLOCATED`。
- `pdp_ip0` 双栈、`rd0`、`ipsec2/ipsec3` 恢复。
- VoNR 与短信在 120 秒内恢复。

## 7. 弱信号、多运营商与飞行模式

现有验收集中在固定位置的 5G SA 注册，缺少小区边缘、飞行模式和多运营商对照。首轮只做观测与验收，不预设 NAS 代码修改；发现重选或重试异常后再按日志定因。

| 场景 | 操作 | 观测 | 通过条件 |
| --- | --- | --- | --- |
| 静止弱信号 | 同版同地点，记录 10 分钟 | `nas_reg`、`nas_radio`、`nas_changes`、`signal_bars`、`rsrp_dbm`、`mpss_stops` | 保持注册或按预期重选；无 MPSS 停机；无反复注册请求 |
| 飞行模式 | 开 10 秒后关 | 关闭到 `nas_reg=1` 的时间、数据恢复时间、IMS 恢复时间 | 60 秒内注册；30 秒内数据恢复；120 秒内 IMS 恢复；`mpss_stops` 不增加 |
| Wi-Fi 切换 | 蜂窝数据活动时开/关 Wi-Fi | `pdp_ip0` 默认路由、`rd0` 转发、`ipa_status` | Wi-Fi 关闭后蜂窝接管；无 `rxe` 增长；无 HARD_RESET |
| 多运营商单卡 | 移动、联通、电信分别单卡 | 运营商名、MCC/MNC、`nas_reg`、`nas_radio`、数据、短信、VoNR | 各运营商均可注册；数据与短信通过；VoNR 按运营商支持情况验收 |
| 小区边缘/重选 | 受控衰减或步行跨小区 | `nas_changes`、`nas_radio`、`mpss_stops`、切换前后数据 | 重选后 60 秒内恢复数据；无 MPSS 停机；无 HARD_RESET |

注意事项：

- 不把 4G 选项无效的问题混入本轮。P13 已知该选项当前无效，单独登记。
- 多运营商验收只做单卡，双卡由另一会话负责。
- 记录中不写具体地址、小区标识或运营商账号；只保留 RSRP、SINR、制式、MCC/MNC 与时间。

## 8. 无卡待机与界面

### 8.1 无卡待机 #5

当前 K90 测试机在无卡时显示静止灰点，NAS 最后报告搜索中，锁屏未见反复注册请求。反馈者的持续搜网画面需要在同版本复核。

| 对照 | 条件 | 观测 | 通过条件 |
| --- | --- | --- | --- |
| 无卡 | 同版同地点，空槽，锁屏 10 分钟 | `modem_state`、`nas_reg`、`mpss_stops`、`ipa_status`、电流、CPU 空闲 | 状态栏静止灰点或无服务；无反复注册；无 MPSS 重启；电流接近 `modem=0` 基线 |
| 实卡 | 同版同地点，已注册，锁屏 10 分钟 | 同上 | 作为功耗对照 |
| 关基带 | `modem=0` | 同上 | 作为最低功耗基线 |

判定：

- 若当前版本无卡待机已稳定，按“当前版本未复现”关闭 #5，附版本、截图与 10 分钟读数。
- 若反馈者版本出现持续转圈，采集该版本截图、`modem_nas_trace` 与 `bb_sahara`，确认是 NAS 重复请求还是 SystemStatus 使用了旧快照。
- 电流对照以同亮度、同锁屏、同 Wi-Fi 状态为前提；差值阈值先按 50 mA 记录，实测后再定。

### 8.2 SystemStatus 界面

| 场景 | 操作 | 通过条件 |
| --- | --- | --- |
| 实卡 5G | `modem=3 bb=1`，注册 5G SA | 状态栏显示运营商与 5G，无重复运营商 |
| 独立模式回退 | `modem=3 bb=0` | 显示无服务或回退状态，不显示旧运营商 |
| 关基带 | `modem=0` | 状态栏清空旧运营商与制式 |
| SSR 后 | 注入一轮 SSR，等待恢复 | 30 秒内清除旧状态并显示新状态；无 SpringBoard/CommCenter 崩溃 |

宿主已有 `test-cellular-service-state.py` 覆盖 sysctl 失败、空运营商与信号为零的回退；真机只验证实际显示，不改 UI 代码。

## 9. RPMB 与高流量压测

### 9.1 RPMB #20

248 帧固定限制已修，宿主回归成功；需要用原机原卡冷启动确认。

| 步骤 | 观测 | 通过条件 |
| --- | --- | --- |
| 冷启动 | `qteels`、`qtee_pfm_ok`、`qtee_pfm_err`、`qtee_rpmb_ops` | `qteels rc=0 status=0` 且应答非空；`CPFM 7/7`；`qtee_pfm_err=0`；`rpmb_ops>0` |
| 越过 48 秒 | `mpss_stops`、`nas_reg`、`modem_state` | `mpss_stops=0`；`nas_reg=1`；无 217 秒断言 |
| 越过 217 秒 | 同上，加数据与短信 | 数据收发正常；短信收发正常；无 MPSS 停机 |
| 重复冷启动 | 连续 3 次 | 3 次均通过 |

该轮使用原机原卡，避免把卡或设备差异混入结论。

### 9.2 高流量压测

| 项目 | 设置 |
| --- | --- |
| 网络 | 关闭 Wi-Fi，`pdp_ip0` 为默认路由 |
| 时长 | 30 分钟 |
| 负载 | 持续下载与上传；中途注入 1 次 SSR |
| 观测 | `ipa_status` 的 `tx/txc/rx/rxe`、`mpss_stops`、`qtee_pfm_ok`、温度、电流 |
| 通过 | 无 RX 错误增长；注入 SSR 后 30 秒内数据恢复；无热关机；无 HARD_RESET |

若 217 秒断言再次出现，保留 `rtsar` 日志与 `ipa_status` 快照，停止本轮，不继续加压。

## 10. 测试矩阵

### 10.1 宿主测试

| 测试 | 覆盖 |
| --- | --- |
| `test-annibale-ipa-q6.py` | 新寄存器偏移、命令编码、9 条通道；HOLB 对 ep 18～22 各写两次、早于首条命令且不写定时器；状态 6 在第 10 次重试内成功、用尽后失败；状态 0 超时与末次复读成功；状态 1/2 通过，3/4/5/7 失败且不重试；总上限；chstate 跳过与失败；IPA 未启动分支 |
| `test-annibale-ipa-gsi.py` | Q6 EE1 上下文基址、`GLOB_IRQ_EN`/`GENERIC_CMD`/`SCRATCH_0` 偏移 |
| `test-annibale-modem-ssr.py` | Q6 成功、Q6 失败、Q6 超时三条重启判定；原有 PAS/AOSS/投票分支不回归 |
| `test-annibale-modem-loader.py` | `annibale_ipa_return_safe()` 语义不变；loader 收尾不回归 |
| `test-annibale-ipa-bringup.py` | IPA 初始化新增 `annibale_ipa_q6_init()` 后原有电源与 bring-up 断言不回归 |
| `test-annibale-ipa-hw-qmi.py` | `annibale_ipa_return_safe()` 语义不变；QMI 收尾不回归 |

### 10.2 真机批次

| 批次 | 轮次 | 变量 | 操作 | 通过条件 |
| --- | --- | --- | --- | --- |
| A | `p13-q6a` | `ipa_q6_halt=1` | 5G SA + 数据活动，注入 1 次 SSR | 设备不复位；`left off` 不出现；日志给出每条通道的状态码与重试次数，`failed=0`、`idle=1`；数据 30 秒内恢复；读回 5 个端点的 `HOL_BLOCK_EN` |
| A | `p13-q6b` | 同上 | 连续注入 3 次 SSR；每次等待 `nas_reg=1` 后再注入下一次 | 3 次均恢复；`mpss_restart_count` 不超过上限；无 HARD_RESET |
| A | `p13-q6c` | 同上 | 30 分钟数据压测，中途注入 1 次 SSR | 无 RX 错误增长；SSR 后恢复；无热关机 |
| B | `p13-weak1` | 弱信号/飞行模式 | 静止弱信号、飞行模式开关、Wi-Fi 切换 | 第 7 节通过条件 |
| B | `p13-nosim1` | 无卡 | 空槽锁屏 10 分钟 | 第 8.1 节通过条件 |
| B | `p13-ui1` | 界面 | 实卡 5G、`modem=3 bb=0`、`modem=0`、SSR 后 | 第 8.2 节通过条件 |
| C | `p13-rpmb1` | RPMB | 原机原卡冷启动，越过 48 秒与 217 秒 | 第 9.1 节通过条件 |
| C | `p13-soak1` | 长稳 | 30 分钟纯蜂窝数据 | 第 9.2 节通过条件 |

批次上限按仓库约束执行：每批最多 3 轮，一轮一个变量；上一批没有结论先改测法，不靠增加轮次堆读数。

## 11. 分阶段实施

| 阶段 | 内容 | 产出 | 门禁 |
| --- | --- | --- | --- |
| 0 | 静态复核 | 2026-12-25 已用 `ipam.ko`/`gsim.ko` 核对 Q6 通道表、状态码、等待、重试与 HOLB；命令字段编码待随宿主测试再核一次 | 第 4 节数据与二进制一致 |
| 1 | 宿主测试 | 新建 `test-annibale-ipa-q6.py`，更新 GSI/SSR 测试 | 全部宿主测试成功 |
| 2 | 内核补丁 | 新 inc、原型、初始化、SSR 调用、启动参数、诊断 sysctl | 内核构建成功；无新增编译告警 |
| 3 | 批次 A | `p13-q6a/b/c` | Q6 halt 成功；SSR 后数据恢复；无 HARD_RESET |
| 4 | 批次 B/C | 弱信号、无卡、界面、RPMB、长稳 | 第 7～9 节通过 |
| 5 | 文档收尾 | 更新 P13 分析、进度与 `docs/backlog/platform.md` 状态 | 结论、读数与剩余项写清 |

在 `hackios-xnu-kernel/` 下构建，并按仓库约定把输出写入磁盘日志：

```sh
bash xnu26/build-macos.sh > out/xnu26-build.log 2>&1
```

## 12. 风险与回退

| 风险 | 触发 | 处理 |
| --- | --- | --- |
| Q6 halt 超时 | GSI 固件无应答或寄存器窗口不可访问 | 约 1.25 秒后中止，保持 MPSS 离线；设备保留桌面与 Wi-Fi |
| 状态码 6 重试用尽 | GSI 固件持续忙 | 首次之外重试 10 次后判失败，不重启 MPSS；记录通道号、重试次数与 chstate |
| 状态码 7 | GSI 固件资源不足 | 直接判失败，不重试；与状态码 6 分开记录 |
| HOLB 丢包未恢复 | 重启后 Q6 没有重写自己的端点配置 | 下行无数据时先读 5 个端点的 `HOL_BLOCK_EN`，与 SSR 前比较后再决定是否恢复原值 |
| halt 后 chstate 未 idle | 状态更新延迟或通道仍活动 | 再等 100 ms；仍不 idle 判失败 |
| AP teardown 未确认 | `ipa_gsi_dma_active` 仍为 true | 现有 `annibale_ipa_return_safe()` 已拦截；保持离线 |
| Q6 halt 成功但重启仍 HARD_RESET | pre-shutdown 流控或 Q6 表未清 | 回退 `ipa_q6_halt=0`；下一轮再实现 `ipa3_q6_pre_shutdown_cleanup` 的流控与表清理 |
| 重启后数据不通 | Q6 通道未重新分配或 QMI 握手失败 | 读 `ipa_status` 与 Q6 chstate；必要时走 IPA 全量重置后备方案 |
| 与双卡会话冲突 | 修改了 `AnnibaleBaseband.cpp` 等 6 个文件 | 本文明确不修改；Q6 halt 只通过导出函数供后续复用 |
| 寄存器访问异常 | GSI 窗口未映射或跨 EE 读取失败 | 返回 false，保持离线；不在 halt 内做任何写操作以外的恢复 |

回退顺序：

1. 启动参数 `ipa_q6_halt=0`，恢复当前“IPA 活动时保持基带离线”的行为。
2. 若 Q6 halt 造成新的重启或数据问题，回退内核补丁，保留宿主测试与文档。
3. 若首版 halt 不足，按 D7 增加 pre-shutdown 流控与 Q6 表清理；仍不足再评估 IPA 全量重置。

## 13. 验收清单

以下为实施后的验收项，当前均未开始：

- [ ] 宿主测试全部成功，包含 Q6 命令编码、HOLB 写入顺序、超时、状态 6 有限重试、状态 7 直接失败、chstate 与 SSR 判定。
- [ ] 内核构建成功，`out/xnu26-build.log` 无新增错误。
- [ ] `p13-q6a`：注入 1 次 SSR 后设备不复位，数据 30 秒内恢复。
- [ ] `p13-q6b`：连续 3 次 SSR 均恢复，`mpss_stops` 与重启次数符合预期。
- [ ] `p13-q6c`：30 分钟数据压测中注入 SSR 后恢复，无 RX 错误增长与热关机。
- [ ] `p13-weak1`：弱信号、飞行模式、Wi-Fi 切换、多运营商单卡通过。
- [ ] `p13-nosim1`：无卡锁屏 10 分钟无反复注册，功耗接近 `modem=0` 基线。
- [ ] `p13-ui1`：实卡 5G、独立模式回退、关基带、SSR 后显示正确。
- [ ] `p13-rpmb1`：原机原卡冷启动 3 次均通过，`qteels rc=0 status=0`，越过 48 秒与 217 秒无停机。
- [ ] `p13-soak1`：30 分钟纯蜂窝数据通过。
- [ ] 双卡由另一会话完成后，再评估 Q6 halt 是否需要与双卡 SSR 路径合并。

## 14. 参考

- [MPSS 停机、SSR 与 IPA 活动态保护](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#12-月-13-日移动数据与-ims-注册根因收尾)
- [联通单卡开机后无服务与 RPMB 248 帧](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#12-月-16-日联通单卡开机后无服务)
- [P13 移动数据与 IMS 验收](../progress/2026-12-13-task9-start-handover.md#8-移动数据与-ims-注册验收2026-12-13)
- [P13 待办与验收条件](../backlog/platform.md)
- [P13 测试与授权范围](2026-12-03-issue-fix-sweep.md#31-基带与蜂窝网络)
- [无卡待机与锁屏功耗对照](../analysis/2026-12-01-rca-p23-idle-power-gap.md#1122-无-sim-卡时的状态栏和锁屏功耗)
- 本机静态分析产物：`out/p13-ipa-vendor-dlkm/ipam.ko`、`out/p13-ipa-vendor-dlkm/gsim.ko`、`out/p13-ipa-gsi-transport.al3hLxyA/gsi-5_5-regs.json`、`out/p13-ipa-endpoint-tx.b00a155f/gsi-ee-checklist.md`。这些文件未跟踪，结论已写入第 4 节。
