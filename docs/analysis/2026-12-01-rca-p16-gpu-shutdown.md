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

## 9. 正常停机与重启完整链路实现（2026-12-28）

已完成 P16 正常停机与再次启动链路实现及主机回归验证（待 Wave 14 K90 真机验收）：

- **有序停机前段（`annibale_gpu_stop()` / `AnnibaleGPUStop()`）**：`AnnibaleGPUStop()` 持有 `gGPULock` 时先置位 `gGPUReported = true`（阻断并发 `gpuWait()` 误触发故障恢复），按序执行 `adreno8_context_wait_idle("GPU shutdown")` 排空活跃上下文、`adreno8_context_close()` 注销 HWSCHED 上下文、`adreno8_hfi_quiesce()` 发送 HFI 30 `{1, 1, 0}` 将 GX 降至最低档并将 DDR 带宽归零（CN0 关闭），随后无条件释放 `OOB_GPU`（`adreno8_gpu_oob_force_release()`，即使 `adreno8_ifpc=0` 仍放行 GX 断电）并发送完整载荷 `{0, 0}` 的 HFI 33 `HFI_H2F_MSG_PREPARE_SLUMBER`（100 ms 有界等待，固件拒收时不中止 `SECURE_XFER_READY`）。
- **有序停机后段与 fail-closed**：挂起 BO 准入（`adreno8_bo_suspend()` -> `BO_STOPPED`，保留 `SECURE_XFER_READY`）、静默 HFI 中断并唤醒等待线程（`adreno8_hfi_irq_quiesce()`）、执行 `adreno8_gmu_clean_stop()`（返回布尔确认 RSCC TCS 空闲、CM3 复位、GX/CX GBIF halt、GX GDSC collapse、`RSCC_ASLEEP` 与 `annibale_busy(ANNIBALE_BUSY_GPU, false)`），解锁后取消等待 `gGPUIdleCall`。任一阶段失败均 fail-closed 退回 `adreno8_bo_stop()`（`BO_FAILED`）保留映射直至冷复位。
- **正常重启链（`annibale_gpu_restart()` / `AnnibaleGPURestart()`）**：不依赖 `gpu_recover=1`，仅在正常停机（`BO_STOPPED`）且 CX/ZAP/SMMU 无故障时执行 `adreno8_gmu_prepare_for_restart()`、重载 GMU 固件并唤醒 RSCC、重建 HFI 队列与 DCVS/BW 表、启动 HWSCHED 与最小 DCVS 投票、校验 CB0/LPAC、完成 CP 初始化与 scratch 自检、重绑活跃上下文（保持单调时间戳与 `SECURE_XFER_READY`）、恢复 BO 准入与 HFI 中断，并在 `adreno8_ifpc=1` 时重新释放 `OOB_GPU` 恢复 IFPC（同时补齐 `annibale_gpu_recover()` 恢复后缺失的 IFPC `OOB_GPU` 释放），最后清除 `gGPUReported = false`。
- **退回引导器接入与 SMMU 拆除**：`loader_return.c` 的 `loader_stop_poll()` 与 `loader_return_timer()` 在停核前调用 `AnnibaleGPUStop()`；锁外 `adreno8_return_quiesce()` 在 `adreno8_gmu_quiesce_for_return()` 之后依次调用 `adreno8_gpu_memory_quiesce()`（将 `LPAC_MATCH` 置 `FAULT` 并关闭 `adreno8_gpu_space` CB0）与 `adreno8_space_off(&adreno8_gmu_space, GMU_MATCH)`。
- **主机验证**：新增 `hackios-xnu-kernel/tools/tests/test-adreno8-shutdown.py`（ASan+UBSan `-Wall -Wextra -Werror`），覆盖 `ifpc=0/1` 两次连续停机／重启循环、HFI 33 拒收安全回退、5 类 fail-closed 故障注入、CB0+LPAC 拆除、`AnnibaleGPUStop()`/`AnnibaleGPURestart()` 锁序及 7 组编译变异拦截。
