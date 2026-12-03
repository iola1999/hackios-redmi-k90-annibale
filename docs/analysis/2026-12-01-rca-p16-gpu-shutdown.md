# P16 GPU 停机序列根因排查（2026-12-01）

跟进：docs/backlog/platform.md P16。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/p11/notes.md` P16 节（已确认 11/推测 3/缺口 5）。

## 1. 结论（故障后保留 GPU 资源）

adreno8_gpu8_block_stop 在 reset_required 或存在保留资源时返回。允许清理时，其实现包括屏蔽中断及复位 CM3。GPU 正常软关仍缺完整顺序：context 排空、带宽归零、GX collapse/RSCC idle 确认和 OOB 释放。Iris VPU 已通过 DMA 排空后断电的验证，现行提交为 `195b97b3`，见[播放结束后的停机验证](2026-11-11-multimedia-validation.md#121-播放结束后的-vpu-停机11-24)。

## 2. 现象与已有记录

uni3 轮实测旁证：GPU 故障后只能 `retain resources until host cold reset` 停车（`out/rca-2026-12-01/uni-analysis/findings.md`），与「无软关路径」一致。

## 3. 根因与证据链（已确认）

- `adreno8_gpu8_block_stop()` 存在调用者。adreno8.c:478 在未设 keep 且满足配置进度条件时调用它。进入函数后还要检查 reset_required 与 adreno8_memory_retained()，uni3 的故障退出记录只验证了保留资源分支。
- `AnnibaleGPUStop()` 生产零调用者（git grep 仅声明+定义两条命中核实），关机连 context close 都不做，其注释引用的 `annibale_adreno.c` 已不存在。

## 4. 推测

软关顺序可照 VPU/Iris 原厂顺序复刻，具体见 notes（标注推测）。

## 5. 已排除的原因

当前资料没有覆盖正常关机期间全部 GPU 拆除步骤的实测。

## 6. 修复方向

把软关零件串成链并接进关机路径；建议与 P9 休眠捆绑立项（需用户决定，已列 needs-user 候选）。

## 7. 缺口与所需条件

缺口 5 条见 notes；需先实现才能排真机轮。

## 8. 轮次与产物

本轮纯静态；notes 同 P11。复核记录：`adreno8.c:279-281` 拒绝分支与 AnnibaleGPUStop 零调用者核对一致。
