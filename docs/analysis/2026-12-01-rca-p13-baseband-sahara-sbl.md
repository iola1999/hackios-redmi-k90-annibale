# P13 基带第二阶段 sahara 无应答根因排查（2026-12-01）

适用版本：分支 k90-port 当前工作树，iOS 26.6.2。详细逐条出处见 `out/rca-2026-12-01/s11/notes.md` P13 节，协议细节见 `docs/analysis/2026-11-30-ro-baseband-sahara.md`、`2026-11-30-ro-baseband-pci-kernel.md`、`2026-11-30-ro-bbupdater-outer-loop.md`、`2026-11-30-ro-baseband-itemlist-followup.md`。

## 1. 结论（已定因，待用户决定）

第二阶段 sahara 无应答的直接根因已静态定案：项目内核桥尚未实现非 qmux 通道应答，BBUpdater 第二阶段会停在等 Hello，直至 40000 ms 超时。

## 2. 现象与已有记录

- 批 29 真机状态中，第一阶段 `done = 0` 通过。
- 第一阶段已覆盖 `pbl opened`。
- 第一阶段已覆盖寄存器读。
- 第一阶段已覆盖 `sendImage` 完成。
- 第二阶段停在等 Hello。
- 批 29 记录 §12.6 原文为「需要用户决定」。

## 3. 根因与证据链（已确认）

- 项目内核桥对非 qmux 通道只记录写、不回帧。
- `AnnibaleBaseband.cpp:254` 注释自述 `Nothing answers the other channels yet`。
- BBUpdater 第二阶段必然停在等 Hello，直至 40000 ms 超时。
- 这属于尚未实现的功能；未知缺陷假设不成立。
- MAV25 镜像为 MAV25 基带硬件构建。
- MAV25 镜像按 MAV25 基带硬件签名。
- 目标硬件与 SM8750 内置调制解调器不同。
- MPSS 已在运行。
- Sahara 是 boot 期协议。
- 项目桥写路径 `BB_FRAME_MAX` 限 64 KiB。
- `AnnibaleBaseband.cpp:562` 对超限返回 NULL。
- b3-10 notes §7.3 第 8 条「bb_copy_in 不限」与当前源码不符，已纠正。
- 原厂 10 个数据入口已按 selector、虚表和 provider 逐项对应。普通 MHI channel 每段校验上限为 32 KiB，允许请求先进入软件队列。
- 项目桥能发布数据面服务及 13 个 selector，第二阶段仍缺应答。
- 已核实项目桥按单帧读取和写入；原厂 abort/flush 对已提交数据请求的全部完成状态尚未核实。
- `registerRead` 行为已满足。
- `sendImage` 行为已满足。
- `startChannel` 行为已满足。
- entitlement 未做，但不阻碍 BBUpdater。

## 4. 推测

- ABM 在 BBUpdater 报成功后是否依赖苹果侧「AMSS 后接口重建」事件，尚未静态确认。
- 项目桥恒发布全部 18 通道，且无 execenv 状态机。
- 若 ABM 等待重建事件，可能在引导完成后卡住。

## 5. 已排除的原因

- 另找真实传输路径：静态上无存在依据，证据见第 3 节 MAV25 构建签名、目标硬件差异与 MPSS 运行状态。
- 必须走 Command Mode 或 Maverick：模拟 SBL 的最小消息序列可完全避开二者，backlog 行的「programmer 命令模式」是可选项。

## 6. 修复方向

- 模拟 SBL 的最小消息序列已齐备：Hello(mode 0)→Hello Response→Read Data→原始 payload→End(status 0)→Done→Done Response(+8=1 Complete)。
- 该序列是理论最小单会话、单镜像、单段方案。
- 受 `BB_FRAME_MAX` 限制，模拟端 Read Data 的 length 须 ≤约 32 KiB。

## 7. 缺口与所需条件

- 需要用户决定。
- 补 B 已定位同步等待与异步完成以及通道排队行为，仍缺 V57 控制器报告的对齐值与部分完成状态。
- V57 配置的射频枚举 18、厂商枚举 1 已由 [BBUpdater 设备表](2026-11-30-ro-bbupdater-outer-loop.md#31-电台枚举的来源2026-12-02-补-e) 核对。后续传输契约仍需区分真实硬件与项目桥。
- 原生 PCI 请求的提交与完成可分开观察。ring 满时的行为与分段粒度见 [PCI 用户态接口](2026-11-30-ro-baseband-pci-kernel.md)。
- 模拟路线按设计稿预估约 300 行内核状态机。
- 残余风险可先静态分析 libBasebandManager。
- 残余风险也可直接真机一轮看 qmux 是否打开。
- 实现后需一轮真机验收。
- 验收观察项：`sahara opened`。
- 验收观察项：Hello 往来。
- 验收观察项：`All images transferred`。
- 验收观察项：qmux 通道打开。
- 验收观察项：QMI CTL 建客户端。

## 8. 轮次与产物

- 本轮产物为静态定案与模拟路线设计，尚未进入实现。
- 复核记录：`AnnibaleBaseband.cpp:252-256` 注释原文与写路径逐字核对，一致。
- 复核记录：同文件 560-564 行 `len > BB_FRAME_MAX` 返回 NULL 逐字核对，一致。
- 详细出处为开头所列 notes 与四份协议分析文档。
