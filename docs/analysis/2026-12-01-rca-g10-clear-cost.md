# G10 clear 开销根因排查（2026-12-01）

跟进：docs/backlog/graphics.md G10。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/g10/notes.md` G10 节（已确认 18/推测 7/缺口 8。agent 已脚本复核全部 path:line 引用零缺失）。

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

先测量启用 clear 的 pass 耗时。Metal 的附件加载动作应覆盖整个附件。如缩小内部执行范围，须证明未覆盖区域的内容符合后续读回、混合和 resolve 的契约。

## 7. 缺口与所需条件

缺口 8 条见 notes。pass 级测量探针。

## 8. 轮次与产物

notes：`out/rca-2026-12-01/g10/notes.md`。

## 9. 已标记 Clear 的绘制窗口

在 g31r5 的 `g31-trace.txt` 中按进程名、PID 和绘制序号去重。WebKit GPU 进程有 25 条 color0 的 load action 为 Clear 的已采绘制，其中 20 条目标为 64×64，5 条为 1216×1536。backboardd 有 3015 条，其中 1139 条的宽高均不超过 160。该探针按绘制记录并筛选尺寸、纹理类型或采样纹理，同一 pass 可有多条绘制。这里的比例只描述被采到的绘制。

将 5 条 1216×1536 记录与同进程 `tl: Q` 对齐。编码侧时间为 262811722、263074270、269391054、269483305、270855992 µs，之后最近一次同进程队列提交分别相隔 4810、756、816、1805、865 µs。原记录见 `kernel-12377-sdp1-g31r5/run/s032.log` 至 `s035.log`。绘制日志没有 command buffer 或 fence 编号，GPU 提交也没有单独的 Clear 开始和结束时间，因此这些差值不能给出 Clear 的 GPU 执行成本。
