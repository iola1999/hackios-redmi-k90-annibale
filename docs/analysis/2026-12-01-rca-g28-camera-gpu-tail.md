# G28 相机拍照处理的 GPU 派发尾项根因排查（2026-12-01）

跟进：docs/backlog/graphics.md G28。日期：2026-12-01。适用版本：分支 k90-port 当前工作树。分析范围：静态源码与既有真机记录复核。逐条出处见 `out/rca-2026-12-01/g28/notes.md`（统计口径覆盖 G28/S5/P14：已确认 24、推测 7、缺口 14）。

## 1. 结论（部分定因，相机长提交已测得，前导段仍待分解）

拍照后残余 62～124 ms 显示间隔的最可信模型是两段叠加：静帧编码、PhotonicEngine CPU 侧准备与缓存/内存竞争形成候选前导段。相机 GPU 长提交在默认单 RB0 队列中阻塞 backboardd 合成形成后段。抢占配置的首个故障条件仍待核实，参见 [X4 分析](2026-12-01-rca-x4-preempt-gpu-crash.md)。

第二遍静态分析给出 preempt 之外的修复排序，详见 `out/rca-2026-12-01/g28-second-pass.md`：

- 方向 D 优先：相机大 compute 提交按 threadgroup 空间切片，AIR grid split 机制已有基础，已有实现的单片耗时见下文。
- 方向 C：前导段先做捕获 worker QoS 与统一时间线（低成本），再评估 M2Scaler SIMD 化。

g28v2 验收轮（2026-12-02，kernel-12377-x4f5-g28v2）对方向 D 的既有实现（a07712d8 空间切片+pacing）给出实测判决——验收不通过：

- 机制层成立：pacing 真实进入拍照路径。commit 335（3 片 56ms）与 346（2 片 29ms）标记 paced；kernelRec709DownsampleYFilterOrder2、VarianceSharpening_kernel_5x5 切片实证。
- 片长不达标：拍照窗 piece 执行 7.3～10.9ms（R 行 eop-sop 五样本），中位约 7.7ms，部分样本超过 120 Hz 的帧间隔 8.33 ms；g28v1 开机 burst 的 787µs 属轻 kernel 假象，不能代表拍照重 kernel。
- 首拍的 commit 337 有 12 个 work。实测 175.037 ms 发生在最终 flush 之前，随后对应的 GPU 提交执行 1.211 ms。该次用时不能作为一片 GPU 工作连续占用 175 ms 的依据。
- 系统尾延迟恶化：拍照窗 backboardd fence wait max≥11485µs（v1 旁证的 5.4 倍）、cp total max≥35641µs；相机帧间隔实测 65.8ms（其中 59.8ms 处理停顿）。
- 修复方向定量修正：切片尺寸/触发阈值对拍照重 kernel 不足——piece 目标执行时长应显式化（如 2～4ms）而非仅按线程数切；commit 337 的提交前用时需要单独分析。g28v1 轮相机触发失败根因已定位为 tour 步 wait-N 参数前台判定问题，与系统无关。
- 方向 A：多 RB 仅作 submission-boundary 调度实验；firmware 在 preemption=0 下是否 honor RB1 priority 未闭环。

已定位拍照链中若干较长的 GPU 派发；提交前开销和显示缺口的逐帧对应仍待分解。

## 2. 现象与已有记录

- F1 修复后，快门窗内预览最大间隔由约 133.6 ms 降至 17～68 ms，但出片完成后仍有 62～124 ms 的 `tl:l` 缺口。
- 锐化 scratch 优化后，相机最长单次 GPU 执行由 513/691 ms 降至约 46.7 ms，桌面合成最长排队 63/65 ms；两张计量照片仍有 149.379/141.759 ms 连续编号面板锁存间隔。
- 批 21 已清零 `kernelRec709DownsampleYFilterOrder2: 324 > 256` 报错，176 次调度不再被拒。
- mediaanalysisd 人脸链与拍照后显示间隔是两条相邻但独立的尾链；人脸链剩余阻塞在 E5RT/ANE-only 模型资产与 compute operation 创建。

## 3. 根因与证据链（已确认）

- `b5r4` 测量显示 99/108 ms 缺口在 PhotonicEngine GPU 链开始之前已封账，GPU 配速无法解释这段前导（`2026-11-25-batch5-ane-fallback.md:53-55`）。
- 批 6 内核分段显示捕获线程被渲染/编码抢占，`wait-spin` 缺口由窗外基线 6～10 ms 增至 22～43 ms；槽位推进 adv 由 348 µs 膨胀到 544～1052 µs，编码写出极值 2848 µs。
- 同一批确认寄存器串行与镜头步进贡献为零（`2026-11-26-batch6-stall-verdict.md:12-20`）。
- 静帧 demosaic 已移出取帧 worker：`still_prepare()` 只复制 RAW 入队，`still_run()` 在串行队列渲染，`still_deliver()` 经 deliver 队列调 CMCapture handler。
- 静帧 demosaic 默认受治理：宽 hw.ncpu/2 至少两片 QoS UTILITY；预览为 24 片 USER_INTERACTIVE；编码与 PhotonicEngine 仍在 handler 下游。
- 窗内剩余两项大 GPU 工作是 Rec.709 降采样约 42.8 ms 与全尺寸亮度锐化约 46.7 ms；Rec.709 含亮度色度两项未拆。
- 窗内相机 GPU 执行占 121.360/122.807 ms，backboardd 只占 7.449/8.355 ms（`2026-11-22-global-review.md:260-279`）。
- `b5r64` 实际命令行没有 `adreno8_preempt=1`；内核默认关闭并使用单 RB0 context。
- 开启 preempt 后才注册 RB0/RB1 与槽位 2～15，`annibale_gpu_caller_slot()` 也只在该参数为真时把 backboardd 分入 high slot（`adreno8.c:73`、`399`、`annibale_gpu_dispatch.c:137-165`）。

### commit 337 的提交前后计时

以 g28v2 的 `run/s026.log` 为同一份原始快照。manifest 登记的 `annibalemetal_commandbuffer_submit.inc`、`annibalemetal_timing.inc` 和 `annibalemetal_completion.inc` 三份源码的完整哈希与复核时的内核子模块相同。

| 阶段 | 时长 | 读数与范围 |
|---|---:|---|
| 进入 commit 至最终 flush 之前 | 175.037 ms | `tl: cb 337 encode 175037 refresh 37 flush 390`。encode 取方法入口以来的墙钟时间，已含 0.037 ms 的纹理刷新。 |
| 首次取得提交锁 | <23 ms | 第一条逐 work 进度行打印 `22 ms`，毫秒数向下取整；该行位于成功取得 `rw_commit_lock` 后的工作循环中。因此至少约 152 ms 发生在取得初始锁之后。随后 68、143 ms 的记录也来自工作循环。 |
| 最终 flush | 0.390 ms | 该段包括 flush 调用和取得提交 fence。相机的 Q5265 记录时间为 1243134797 µs，19 µs 后打印 cb 337；两者前后最近的其他相机提交分别为 Q5156 和 Q5266。 |
| Q5265 的固件排队与执行 | 执行 1.211 ms | `tl: R 5265 ctx 1 sub 1243136116 sop 1243136114 eop 1243137325`。eop 减 sop 为 1211 µs。sop 比 sub 早 2 µs，该对时间戳不足以分辨正的排队时间。 |
| 完成回调 | 排队 47.453 ms，等待 fence 0.001 ms | `tl: cp 337 queue 47453 fence 1 writeback 0 total 47454 status completed`。queue 是回调入队至开始执行的时间，与前面的 encode 属于不同时间段。 |

两次相机提交 Q5156 和 Q5265 之间的 108 个编号均有记录，提交者全部是 backboardd。工作循环的慢日志在每个 work 执行前检查一次累计用时，达到阈值时打印。三条进度行不能定位某一个 work 内的长等待，也不能按 12 个 work 平均分配 175 ms。

该提交没有逐工作项的编译起止、线程运行时间或锁等待时长。若只考察 encode 内同步编译的墙钟贡献，现有记录只能给出 0 至 175.037 ms 的范围；同窗 CPU 运算、调度等待和编译无法分别计量。实测的 7.3～10.9 ms GPU 片长来自其他已辨认的派发。历史 CCPortrait 探针单独测量管线反射，测量范围见 [M11](2026-12-01-rca-m11-shader-compile-time.md)。

## 4. 推测

- 根因模型是两段叠加：前导段由静帧编码、PhotonicEngine CPU 侧准备及缓存/内存竞争造成；GPU 链开始后，相机提交在单 RB0 队列挡住 backboardd 合成，形成后段显示缺口。
- 蜂群治理削弱 demosaic 抢占，但未消除编码 handler、CPU 准备、缓存冲刷与 GPU 队列串行化。
- preempt 预计只缩短 GPU 链开始后的合成排队，不能消除链开始前已封账部分。真机判据是轮 B 的后段排队下降，而 `b5r4` 类前导段仍在。

## 5. 已排除的原因

- 寄存器串行与镜头步进：批 6 已确认贡献为零。
- `kernelRec709DownsampleYFilterOrder2` 调度拒绝：批 21 已清零，不再是残余缺口来源。
- mediaanalysisd 人脸链作为预览缺口直接原因：已排除，它是相邻独立尾链。
- demosaic 直接在取帧 worker 内执行：已通过 still_prepare/still_run/still_deliver 拆分排除。

## 6. 修复方向

按 A830 原生派发能力启用并验收 RB0/RB1 与优先级槽位，让 backboardd 合成在相机长提交期间获得高优先级；同时拆分或降低 Rec.709 降采样与全尺寸亮度锐化的连续 GPU 占用。前导段应按编码、PhotonicEngine CPU 准备、缓存/内存竞争继续分解，不能用隐藏帧、伪造完成或绕过相机管线的方式掩盖延迟。

## 7. 缺口与所需条件

- 缺 preempt 与默认单 RB0 的同场景相机 A/B；批 21 虽实现 16 槽位，验收轮未启用。
- 缺 handler→PhotoEncoder 完成→PhotonicEngine 首个 GPU commit→backboardd 下一笔提交的统一时间线。
- 蜂群治理后的 CPU 抢占、缓存冲刷与内存带宽未重新量化。
- Rec.709 亮度与色度未分别计时。
- mediaanalysisd 人脸链 revision、compute mask 与模型资产运行态确认缺失。

## 8. 轮次与产物

- 轮 A 使用当前默认参数，轮 B 只追加 `adreno8_preempt=1`；固定明亮场景后摄 30 fps，预热一张后连拍三张。
- 采集 `tl:l`、`tl:Q`/fence 起止、相机与 backboardd 按 fence 配对、pace 逐帧。系统相机使用日常快门提示音，设备操作遵循[真机测试约定](../../AGENTS.md#5-真机无人值守约束必须遵守)。
- 静态初查记录为 `out/rca-2026-12-01/g28/notes.md` G28 节与本文档。
- 复核记录：`adreno8.c:73` 注释「default 0: single RB0 context」逐字核对一致；`camera_device_stream.inc:513-520` 的 still 不入 worker 注释核对一致。

## 9. 12 月 5 日的系统相机实拍

首轮自动闪光，实际写入 4 张照片，测试前已有的文件均保留。每次触发含预闪和正式帧两次回调。预热后的三张照片，在触发后 1.2 秒内测得的最大连续显示间隔为 74.322、67.316、98.265 ms。末张来自重新打开相机后的会话。[快门和显示统计](../../out/g28-camera-shot.diNMk84n/summary.json) · [文件对照](../../out/g28-camera-shot.diNMk84n/persisted.json)

另一轮关闭系统相机闪光灯，在同一会话拍 1 张预热照和 3 张计量照，确认 4 张文件落盘。启用 `gpu_tl=1` 后，按 fence 编号配对相机提交和硬件执行记录。每张计量照触发后 1.2 秒内的 33、26、17 笔相机提交均有对应记录。经 AO 与 Mach 时间校准后，这些相机提交的 GPU 执行区间与三处最长显示间隔均无重叠。下表列各窗的最大值，同列的最大值可能来自不同提交。[逐 fence 数据](../../out/g33-final-reclaim.zzTkGt9A/device/retire-pairs.json) · [显示与提交前耗时](../../out/g33-final-reclaim.zzTkGt9A/device/summary.json)

| 计量照 | 最大显示间隔（ms） | 相机最终 flush 前耗时（ms） | 相机 GPU 执行（ms） | 相机固件排队（ms） | 显示缺口内 backboardd GPU 执行（ms） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 72.999 | 26.188 | 10.783 | 8.617 | 7.290 |
| 2 | 75.180 | 26.444 | 10.952 | 6.546 | 8.180 |
| 3 | 75.565 | 25.884 | 10.671 | 5.022 | 7.479 |

两轮现场光线偏暗。三处长间隔已在关闭闪光灯时复现，原明亮场景、预览帧交付和显示合成之间的逐帧对应仍待验证。

同轮每次快门前 1.2 秒内，三次计量各有 17 个连续锁存间隔，中位数分别为 66.61、66.60、66.20 ms，最大值分别为 69.63、74.05、70.98 ms。快门后三处最长间隔的起点在请求后 925～966 ms；各窗口附近的相邻传感器帧约相隔 66 ms，帧长寄存器读数为 12,500。后续评估拍照额外造成的停顿，需同时对照快门前的预览频率和同次显示提交。[快门前后时间线](../../out/g33-final-reclaim.zzTkGt9A/device/gap-timeline.json)
