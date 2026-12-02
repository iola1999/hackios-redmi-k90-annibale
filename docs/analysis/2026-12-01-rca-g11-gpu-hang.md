# G11 GPU 挂起与恢复根因排查（2026-12-01）

跟进：docs/backlog/graphics.md G11。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/g10/notes.md` G11 节（已确认 15/推测 5/缺口 6）。

## 1. 结论（部分定因：防护零件齐备，自然长期挂起样本仍缺失）

IB/CP 进度采样、HFI/hang dump 与 GX off 不读 CP 的守卫已在当前内核源码确认（`adreno8_gpu.c:916-968`、`AnnibaleGPUWait.inc:1-22`、`:60-92`），但自然长期挂起样本仍缺失。`gpu_recover` 与 `adreno8_preempt` 默认关闭，preempt 单变量轮已因 GPU 崩溃不可用于验证。

## 2. 现象与已有记录

uni3 轮启用 preempt 后曾停止接受 GPU 提交。健康检查失败的扩散过程与首个触发条件分别见 [X4 分析](2026-12-01-rca-x4-preempt-gpu-crash.md)。

## 3. 复核依据

test-adreno8-g11-hang.py 在宿主验证 GX-off 与 CP 采样守卫，X4 的实际日志记录 GPU 失败后的拒绝。

## 4. 推测

长期挂起若发生，现有采样足以定位（推测，缺自然样本验证）。

## 5. 已排除的原因

「无任何防护」——守卫链齐备，排除。

## 6. 修复方向

抢占场景的故障条件仍待核实。恢复机制验收待自然样本或故障注入（需用户决定故障注入授权）。

## 7. 缺口与所需条件

缺口 6 条见 notes。自然挂起样本或注入授权。

## 8. 轮次与产物

notes：`out/rca-2026-12-01/g10/notes.md`。GPU 故障注入需主会话或用户决定。

## 9. 失败现场的采样边界

逐行解压 `kernel-12377-x4p5rx1-x4p5r1/run/s017.log.gz`。先记录 `GPU power, HFI or translation check failed`，同一行的 OOB 请求位和应答位均为 1；随后记录 context 和外部 BO 的提交关闭。稍后的 SMMU 采样为 `no fault bits set`，挂起转储打印 `GX is off, no CP registers`。

因此只知道取样时两个 OOB 位均置位。CP 寄存器当时未读到，SMMU 也是故障之后查询；这份样本不足以排除失败瞬间出现的 CP 或转换问题。故障发生在启用抢占的实验载荷，自然长时间运行的故障率和恢复率仍缺对照。
