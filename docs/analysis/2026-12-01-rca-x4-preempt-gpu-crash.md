# X4：adreno8_preempt=1 引发 GPU 停车与系统崩溃循环（2026-12-01）

适用版本：kernel 12377-sdp1，uni3 轮（adreno8_preempt=1 变量轮）。出处：`out/rca-2026-12-01/x4/notes.md`。

## 1. 结论（部分定因）

uni3 与 x4p5r1 均在启用抢占的配置下出现 GPU 停止接受提交。x4p5r1 的 `run/s017.log.gz` 记录健康检查失败，随后 BO 分配和新客户端被拒。该条失败日志同时覆盖多个检查条件，缺少失败瞬间的独立电源和时钟读数。现有轮次可解释为何此后所有客户端受影响，仍无法判定最初触发条件。

x4r1/x4r2 已补抢占参数和 bin timeout，故障仍出现。x4p5r1 的跨队列样本读到非零 context-switch 地址。preemption deadlock、缺少 post-start 初始化以及瞬时电源变化均不能作为已定根因。

## 2. 现象与已有记录

- uni3 轮以 `adreno8_preempt=1` 启动（cmd-42.log:41）；启动自检通过（ctx1/ctx2 双上下文 pass）。
- 进桌面后固件密集发 F2H_MSG_PROCESS_TRACE（155/0x9b），驱动仅打印头部未消费。
- 停车点：`tl: Q 1084 backboardd` 后无 EOP；随后 `GPU power, HFI or translation check failed; OOB requested=1 acknowledged=1; resources retained until cold reset`。
- 死后现场：无 CP fault、无 SMMU fault bits、HFI 队列读写在相等位置——该时刻没有单独记录固件阻塞点。
- 用户态连锁：WidgetRenderer Mesa submit `Operation timed out`、`msm_pipe_wait` `Device not configured`；SpringBoard/backboardd 反复重启（pid 29/308/322/336 等）。

## 3. 根因与证据链

逐项对照上游 gen8 HWSCHED preemption 契约（notes.md 第 2 节五条）：

1. feature data 只发 `{2, enable, 0}`——缺 preemption level 与 GMEM 策略（`adreno8_hwsched.c:137-160`）。
2. bin timeout 未设——卡死无 602/context-bad 出口，与「SOP 走 EOP 不走、HFI 空、GMU 活」现场吻合。
3. context pointers 用旧布局，缺 version/gmu_context_queue/dcvs_profile。
4. CONTEXT_FLAGS 硬编码 RB0/1。
5. 恢复层整体缺失：无可重放 inflight 列表、无 HFI 150 后软复位与队列重建（`adreno8_context.c:78-84,633-641` 仅有 16 条死后现场历史）。

## 4. 推测

若补齐 2.1（feature data+bin timeout），preemption 或可不立即卡死，但缺恢复层意味着任何切换失败仍扩大为全 GPU 故障——小修只能取证不能交付。

## 5. 故障现场与采样顺序

x4p5r1 在组合健康检查报错之后才读取 SMMU 故障位，读取时结果为零。转储同时记录 GX 已关闭，CP 寄存器未读取。两项检查均未取得第一次错误发生时的值。随后多个客户端被拒的时间顺序可以确认。[G11 快照分析](2026-12-01-rca-g11-gpu-hang.md)

## 6. 修复方向

不立项。如未来重启 preempt 路线：先补 feature data/bin timeout/HFI 155 消费做取证轮，再评估恢复层（inflight 跟踪、软复位、重放）月级工程。

## 7. 缺口与所需条件

缺第一次组合健康检查失败时各检查项的原始读数，包括该时刻的供电、时钟与地址翻译状态。uni3 的结果足以保留已有抢占默认配置。

## 8. 轮次与产物

- 轮次：kernel-12377-sdp1-uni3（既有，preempt 判决性阴性）。
- 产物：`out/rca-2026-12-01/x4/notes.md`（逐条日志行号与源码行号）。

## 9. x4r1/x4r2 验证轮与对照结果（2026-12-02 凌晨）

修复验证序列按第 6 节方向推进两轮，根因逐层收窄：

**x4r1（kernel-12377-x4f1，feature data 0xd+HFI bin timeout 修复）**：HFI 11/13 ACK 全接受、preempt=1 启动确认、uni3 同款 tour 全 15 步完成、全程零 wedge——boot 即 wedge 的失败链修复确认。但暴露新形态：backboardd 等客户端 framebuffer/MTLTexture 分配失败 12490 行贯穿全轮、`AnnibaleGPU client refused` 42 行；对照 sdp1 正常轮（g35c/g31r4）三项全零，异常为 preempt=1 特有。

**静态分析与第二轮修复（x4f2）**：client 槽位耗尽假设被排除（IOServiceOpen 不创建 context）。修复三项缺陷——slot 2-15 内存生命周期（freeBuffer 漏等致 GPU 使用中解除映射）、VRB bank[10/11/12] ctxrecord 尺寸（firmware 计算 preemption record 所需，数值 upstream-unverified）、GMEM save/restore 寄存器写入；另加 UserClient start 四分支诊断。编译零 error、宿主测试全过。

**x4r2（kernel-12377-x4f2）**：wedge 保持为零，但分配失败与 client refused 未消除。四分支诊断首轮即立功：refused 全为 availability 分支 `reported 1, ready 0`——GPU 已报告但 `annibale_gpu_ready()` 持续失败，内存分配分支排除。

**当时的候选，见第 10 节复核**：ready 判据链为 BO_ENABLED+commands/memory/hwsched_ready+hfi_poll 无 fault。最可疑断点：缺上游 preemption post-start 初始化——`CP_SET_PSEUDO_REGISTER`（SET_PSEUDO_PRIV_NON_SECURE_SAVE_ADDR 指向 per-RB preemption record）全库未提交，CP 首次跨 RB 保存/恢复状态时无有效 record 地址，表现为 SOP 进 EOP 停、HFI/GMU 随后判死、ready 归零。preempt=0 不暴露此缺陷因为只注册 slot0/RB0、不触发跨 RB 保存恢复。

**下一步**：先加一次性寄存器/HFI 取证（确认 post-start 缺失的实际表现），再按上游 gen8_post_start 等价物修复（kind4 nonsecure records+CP_SET_PSEUDO_REGISTER+postamble/scratch 布局）；不再调 VRB/GMEM 参数。preempt 路线维持「非正式立项、取证小修」定位。

## 10. x4p5r1 取证轮判决：健康检查失败的下游影响与缺失读数（2026-12-02）

x4p5r1 轮（kernel-12377-x4p5rx1，2026-12-02 凌晨真机，x4probe 寄存器与 preemption record 取证）完整分析在 `out/rca-2026-12-01/x4-forensic-analysis.md`，本节读数与行号出处以该报告为准。

**判决一：第 9 节的 post-start 缺失假设证伪。**

- kind4 preemption record 的 magic `0xae399d6e`、cntl `0x20c` 与上游 `reset_rb_preempt_record()` 精确匹配；本地 VRB 的 ctxrecord/AQE/GMEM 尺寸与分配值按上游 HWSCHED 快照公式完全吻合。
- cp-init 时 `pnsr/psr/npr` 为 0 属上游兼容状态：上游 HWSCHED 的 `gen8_hwsched_cp_init()` 本就不提交 post-start `CP_SET_PSEUDO_REGISTER` 序列，host 端无注入义务。
- first-cross 读数显示第一次跨 RB 前固件已自行完成伪寄存器编程（`pnsr 0:10049000`、`psr 0:f0000000`）；host 端补 post-start 等价物的修复方向撤销，x4r2 的 VRB/GMEM/record 投入同时失去依据。

**判决二：alloc-fail 与 client refused 因果链完整闭合，全部为健康检查下游后果。** 链程四项：

- `gpu_accessible()` 单次失败即被 `gpu_fail()` 永久置 `GPU_FAILED`，首条失败为 `GPU power, HFI or translation check failed`。
- context health 级联关闭 submissions，BO health 关闭分配入口。
- `gpuWait()` 触发 `annibale_gpu_recover()`；本轮 cmdline 无 `gpu_recover=1`，恢复函数第一层即 terminal abort。
- 此后全部 client refused（`reported 1, ready 0`，33 个新 pid）与分配失败都是同一永久状态的后果，无迹象表明各自对应独立 GPU 故障。

**候选触发条件为失败瞬间的电源或时钟读数。**

- `gpu_accessible()` 失败输入五项中 OOB 已 ack 且无释放路径、HWSCHED started 未变、memory failure 事前无日志、SMMU fault 寄存器事后为零，失败后的状态不足以还原采样瞬间的所有输入。
- postmortem 实测 power/clk 为 0（按 `GMU_PWR_GX_UP` 语义供电与 clock 都在）、GMU firmware 与 HFI 仍活着——一次瞬态是候选解释，现存采样未记录对应的状态转换。
- 动态频率切换（`adreno8_speed_tick()` 下发的 HFI 30 vote）是合理怀疑方向；弱链路是失败瞬间原始 power 值未打印，目前不能从事后读数确定是哪项输入触发失败。

**判决四：preemption deadlock 未证明。** 末笔客户端提交到健康检查等待开始至多约 0.84 ms，远短于上下文等待的 2 s/5 s/30 s 级超时；无 HFI 150 context-bad、EOP timeout 或 SMMU fault 明细。本轮数据同样不能作为 preemption restore 正确性的正面证明。

**修复方向修正，按优先级**：

- 防抖：`GMU_PWR_CLK_STATUS` bit0/bit1 非零不得单次采样即 `GPU_FAILED`；短窗口重复采样并记录每次值，持续异常再进 hang/recovery 路径。
- 诊断增强：`gpu_status_ok()`/`gpu_accessible()` 拆分打印各项失败原始值；`gpu_fail` 前先保存 CP/power/SMMU 快照（当前 `GPU_FAILED` 后 hang dump 直接跳过 CP 寄存器，毁掉最有用的现场）；恢复路径拒绝时打印具体原因；补齐 GMU trace buffer read-index 消费与 preempt trigger/done 解码。
- recover 评估：本轮故障扩大的直接原因之一是 cmdline 缺 `gpu_recover=1` 时恢复第一层即 terminal abort。
- 明确不做：不动 VRB/GMEM/record 布局与 secure ownership，不加 host 端 post-start 序列，不屏蔽 F2H 155（它需要正确消费与解码）。

上述检查也用于默认配置，是否在默认配置下出现同样的触发条件仍待验证。x4p5r1 同时带有蓝牙 UART 改动，无法单独衡量 GPU 补丁对故障概率的影响。
