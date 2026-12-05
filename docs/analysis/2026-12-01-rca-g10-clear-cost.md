# G10 clear 开销根因排查（2026-12-01）

G10 涉及 Metal 的附件加载动作和 A830 的清屏开销。12 月 1 日的分析基于 Mesa 26.2.5。12 月 5 日在 K90 上对照 Clear 和 Load，结果见第 10 节。

## 1. 结论（已定因：整附件执行+scissor 忽略，收窄需先补 Freedreno 矩形语义）

clear 当前整附件执行，且 Mesa 26.2.5 Freedreno `fd_clear()` 忽略 scissor、fast clear 强制每 tile 无条件 clear IB（`air_metal_clear.inc:22-35`、`freedreno_draw.c:463-467`、`fd6_gmem.cc:863-880`）。主屏既有采样显示 Clear 稀少且纵向覆盖超过 90%，收窄 clear 需先补 Freedreno 矩形语义和 pass 级测量。

## 2. 现象与已有记录

既有采样 Clear 稀少但纵向覆盖 >90%——即使收窄收益也有限，量级判断见 notes。

## 3. 复核依据

air_metal_clear.inc 对附件调用 pipe->clear 时传 NULL 矩形，图形待办记载 528 个观测窗口覆盖全高。

## 4. 推测

矩形语义补齐后 clear 开销可降（推测，真机判据为 pass 级测量对照）。

## 5. 已排除的原因

按次数和覆盖率尚不能给出 clear 所占 GPU 时间。

## 6. 修复方向

保持附件加载动作覆盖整个附件。下一步在 WebKit 原场景同时记录加载动作、实际渲染目标、pass 的 GPU 时间和显示间隔，以确定清屏对卡顿的影响。

## 7. 缺口与所需条件

独立绘制已取得 pass 级 GPU 时间。真实页面仍缺加载动作与同一次 GPU pass 的关联。

## 8. 轮次与产物

notes：`out/rca-2026-12-01/g10/notes.md`。

## 9. 已标记 Clear 的绘制窗口

在 g31r5 的 `g31-trace.txt` 中按进程名、PID 和绘制序号去重。WebKit GPU 进程有 25 条 color0 的 load action 为 Clear 的已采绘制，其中 20 条目标为 64×64，5 条为 1216×1536。backboardd 有 3015 条，其中 1139 条的宽高均不超过 160。该探针按绘制记录并筛选尺寸、纹理类型或采样纹理，同一 pass 可有多条绘制。这里的比例只描述被采到的绘制。

将 5 条 1216×1536 记录与同进程 `tl: Q` 对齐。编码侧时间为 262811722、263074270、269391054、269483305、270855992 µs，之后最近一次同进程队列提交分别相隔 4810、756、816、1805、865 µs。原记录见 `kernel-12377-sdp1-g31r5/run/s032.log` 至 `s035.log`。绘制日志没有 command buffer 或 fence 编号，GPU 提交也没有单独的 Clear 开始和结束时间，因此这些差值不能给出 Clear 的 GPU 执行成本。

## 10. 固定 16×16 绘制区域的清屏成本

12 月 5 日，K90 的四组进程使用相同的 BGRA8 附件、着色器、16×16 居中裁剪和 Store。每组提交 40 次单三角形绘制，每次等待完成，间隔 150 ms。初始附件为红色，三角形写绿色，Clear 组轮换背景色。结束时读取整张纹理，与预期逐像素比较。64×64 的 4,096 个像素和 1216×1536 的 1,867,776 个像素，在 K90 和原生 Mac 的四组测试中均全部匹配。[Metal 用例](../../hackios-xnu-userland/tools/air/clear-pass.m) · [着色器](../../hackios-xnu-userland/tools/air/clear-pass.metal)

| 画布与加载动作 | 驱动路径 | 计时窗口内 pass 数 | pass 平均／最长 | GPU 执行时间中位数（EOP−SOP） |
|---|---|---:|---:|---:|
| 64×64 Clear | GMEM，1 bin | 33 | 36／39 µs | 45 µs |
| 64×64 Load | sysmem | 33 | 39／42 µs | 49 µs |
| 1216×1536 Clear | GMEM，1 bin | 33 | 257／260 µs | 268 µs |
| 1216×1536 Load | sysmem | 33 | 39／42 µs | 49 µs |

每组 41 个队列记录均能配对完成记录。表中 pass 数来自约 5.13 秒的 Mesa 时间戳汇总；最后一列是从 GPU SOP 到 EOP 的时间，包括该提交上其他工作。

大附件 Clear 的 pass 均值比同尺寸 Load 高 218 µs，两组驱动选择的渲染路径也不同。Load 后裁剪框外保留红色，Clear 后裁剪框外变为最后一次指定的蓝色。沿用绘制裁剪来缩小加载清屏会留下错误像素。本次未计量原应用中这些 pass 与长帧的重合情况。
