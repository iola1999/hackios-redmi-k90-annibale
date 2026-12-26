# S19 timebase 19.2 MHz 换算评估（2026-12-01）

跟进：docs/backlog/system.md S19。适用版本：分支 k90-port 当前工作树。分析范围：静态+上游源码印证。逐条出处见 `out/rca-2026-12-01/s19/notes.md` S19 节（已确认 10/推测 3/缺口 3）。

## 1. 结论（已定因：定案维持，建议结项）

在「不修改 iOS 用户态」约束下 19.2 MHz 硬件计数器数学上不存在免补丁的用户态快路径：上游 libsyscall arm64 直读分支只有 raw CNTVCT+commpage offset、全程无 scaling 乘法，CNTVOFF 只能加偏移。当前实现经 SVC 获取换算后的计数。实现链从 PExpert 频率 override（78 号补丁在 dec_clock_rate_hz 为硬件频率时设置 timebase_frequency_hz，保留硬件 decrementer 频率）、rtclock numer/denom=125/3（与真 iPhone 完全相同）、commpage USER_TIMEBASE_NONE、locore 快路径汇编到 decrementer 反向 ceil 换算全部核实闭合。功能正确性已有真机实证：AudioSessionClock 告警 13→0、107.1 fps 渲染、带音频播放验收。

## 2. 现象与已有记录

批 12 定案记录在案：苹果系统库硬编码 24000000 常量，libsystem_kernel 在 timebase_type != 0 时直读不乘 numer/denom。

## 3. 根因与证据链（已确认）

频率 override 链（`78-pexpert%arm%pe_identify_machine.c.patch:24-30`）、numer/denom 约分（`rtclock.c:107-141`）、pe_init 上报（`pe_init.c:594-604`）逐项核实。

## 4. 推测

量化 svc 代价无决策价值——没有可替代实现（推测项见 notes）。

## 5. 已排除的原因

「用户态免补丁快路径」——数学上不存在，排除。

## 6. 修复方向

无（定案维持）。

## 7. 缺口与所需条件

缺口 3 条见 notes（不阻塞结项）。

## 8. 轮次与产物

不建议排真机轮；notes：`out/rca-2026-12-01/s19/notes.md`。用户决定：按评估完成结项 vs 保留量化待办（建议结项，已列 needs-user 候选）。

## 9. 2026-12-27 补充：EL0 `CNTFRQ_EL0`／`CNTVCT_EL0` 权限放行（GH `#8`）

在 `USER_TIMEBASE_NONE` 保持不变的前提下，原先 `42-osfmk%arm64%machine_routines.c.patch` 在 `_enable_timebase_event_stream()` 中同时清除 `CNTKCTL_EL1.PL0PCTEN` 与 `CNTKCTL_EL1.PL0VCTEN`，导致 Go 1.26 等第三方运行时在 EL0 直接执行 `MRS CNTFRQ_EL0` 或 `MRS CNTVCT_EL0`（例如 `runtime.procyieldAsm`）时陷入 EL1 并触发 `SIGILL`。

对 iOS 26.6.2（23G90）dyld 共享缓存 25 个核心系统框架、`dyld` 与系统守护进程的静态扫描表明：

- 所有苹果系统组件均未执行 `MRS CNTFRQ_EL0` 或 `MRS CNTPCT_EL0`。
- `libsystem_kernel`、`libsystem_platform` 与 `dyld` 中的全部 `MRS CNTVCT_EL0` 分支均受 commpage 标志（`_COMM_PAGE_USER_TIMEBASE`、`_COMM_PAGE_CONT_HWCLOCK`）门控，在 `USER_TIMEBASE_NONE` 下保持为 `0`，苹果系统调用继续走 24 MHz 5/4 SVC 快路径。

实现改动：`hackios-xnu-kernel/xnu/files/osfmk/arm64/arm64_el0_cntkctl_policy.h` 定义 `arm64_cntkctl_apply_el0_policy()`，已接入 `hackios-xnu-kernel/xnu26/patches/42-osfmk%arm64%machine_routines.c.patch` 的 `_enable_timebase_event_stream()`：在 `USER_TIMEBASE_NONE` 下置位 `CNTKCTL_EL1_PL0VCTEN`（允许 EL0 读取 `CNTVCT_EL0` 与 `CNTFRQ_EL0`，频率统一为 19.2 MHz）并保持 `CNTKCTL_EL1_PL0PCTEN` 清零。详细分析见 [Wave 3 专题记录](2026-12-27-wave3-sys-apfs-touchid-s19-bt.md)。
