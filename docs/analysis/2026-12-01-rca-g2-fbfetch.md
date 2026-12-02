# G2 framebuffer fetch 根因排查（2026-12-01）

跟进：docs/backlog/graphics.md G2。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/g2/notes.md` G2 节（已确认 10/推测 3/缺口 4）。

## 1. 结论（部分覆盖）

已实现双附件 framebuffer fetch，源码可定位 sRGB 描述符位、样本索引和分块地址重设，跨 bin 相干性 bug 已被 0003b 补丁根因修复过一次（CA 标签阴影现场实证）。剩余未测项：MSAA 子项需显式启用采样，memoryless 子项需实现相应分配方式、整数子项是显式拒绝的设计决策——真正值得做的只有 sRGB/94 格式与大画布多 bin 的 ENG-09 双端对照扩展。2026-11-28 的 [批 18 记录](../progress/2026-11-28-batch18-results.md) 给出 b5r55 的 18/18 通过结果。8 位附件允许 1 个码值，RGBA16F 的实测最大误差为 0.0014648。

## 2. 现象与已有记录

硬件描述符实证：fb-read 描述符带 SRGB 位（`fd6_gmem.cc:460`）与 MSAA 采样数（`:449`），GMEM 模式按 bin 重补丁到 tile 内存（`:439`）。

## 3. 复核依据

userland 的 Mesa 0003b 已调整跨 bin 的 framebuffer fetch 相干性。批 18 b5r55 的 ENG-09 为 18/18，两个 glass 样本保留独立像素容差。

## 4. 推测

sRGB/94 格式与大画布多 bin 对照可能暴露残余问题（推测，待真机扩展）。

## 5. 已排除的原因

memoryless 子项——本移植尚缺对应的分配路径。整数 fbfetch——设计决策非缺陷。

## 6. 修复方向

扩展 ENG-09 三类 case（sRGB/94 格式、大画布多 bin、同轮 GMEM 与 FD_DBG=NOBIN 双路径）。整数 fbfetch 建议保持拒绝（用户决定小项，已列 needs-user 候选）。

## 7. 缺口与所需条件

缺口 4 条见 notes。真机一轮（同轮开机内两渲染路径，变量单一）。

## 8. 轮次与产物

轮次设计：扩展 ENG-09 双端对照，同轮默认 GMEM 与 NOBIN 各一遍。notes：`out/rca-2026-12-01/g2/notes.md`。
