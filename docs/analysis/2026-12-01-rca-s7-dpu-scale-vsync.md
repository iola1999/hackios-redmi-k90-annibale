# S7 DPU 硬件缩放与 vsync 根因排查（2026-12-01）

跟进：docs/backlog/system.md S7。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/s3/notes.md` S7 节。

## 1. 结论（已定因：主路径完整、截图条纹定案。vsync 缺硬件事件为架构缺口）

DPU 缩放主路径已实现：单层全屏帧复制到 splash A/B 槽，QSEED3LITE 做 1206×2622→1156×2510 硬件缩放（`MiniFramebufferDpuScale.inc:2-11`、`:175-229`）。`fb_threads` 并行复制接入同一行分片 helper，批 23 实测均值 2.69 ms（`MiniFramebufferRows.inc:207-250`、`:483-549`，helper 结构经主会话逐字核对）。截图条纹根因定案：驻留旧 xnuloader 缺 `KERNEL_LIVE_MAGIC6` 仍按启动几何误读缩放源，批 21/23 像素差重解释均支持。vsync 现状：硬件翻页靠 CTL_FLUSH 清除轮询，用户态 `kFBNotifyVSync` 按 refreshHz() 用软件定时器触发，缺面板硬件 vsync 事件（`MiniFramebufferFlip.inc:233-253`、`:289-305`、`MiniFramebufferUserClient.inc:88-134`）。

## 2. 现象与已有记录

内核→loader→主机工具链源码层已连通（`loader_return.c:90-120`/`:541-575`、`MiniFramebufferDpuScale.inc:338-346`、`loader_04_fault_payload_nvram.inc:594-665`、`loader_06_usb_entry.inc:706-714`/`:823-830`、`run-auto.py:421-434`、`shotraw.py:27-90`）。

## 3. 复核依据

MiniFramebufferDpuScale.inc 的 QSEED3LITE 配置。MiniFramebufferFlip.inc。批 21/23 对照

## 4. 推测

`scanout_pa` 在 flush 后立即发布严格说指向下一帧 buffer。实时几何没有序号或双读一致性协议，模式切换瞬间存在配错地址与几何的低概率窗口（推测，影响截图正确性边缘场景）。

## 5. 已排除的原因

「缩放/并行复制未实现」——已落地并实测，排除。截图条纹旧解释——像素差重解释定案为 loader 几何误读。

## 6. 修复方向

严格对齐面板刷新需评估硬件 vsync 中断或 INTF_FRAME_COUNT 相位校准——架构投入项，需用户确认后立项（已列 needs-user 候选）。scanout_pa 序号为可选最小修复。

## 7. 缺口与所需条件

面板硬件 vsync 事件路径、几何一致性协议——缺口见 notes。

## 8. 轮次与产物

真机一轮正确 loader 复验：同一内核与 `fb_dpu_scale=1 fb_threads=2`，检查 `getvar screen`、raw 字节数、sidecar、`shotraw.py` 解码与画面连续性。notes：`out/rca-2026-12-01/s3/notes.md`。
