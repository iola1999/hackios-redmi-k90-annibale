# P9 熄屏、系统休眠与唤醒链根因排查（2026-12-01）

跟进：docs/backlog/platform.md P9。日期：2026-12-01。适用版本：分支 k90-port 当前工作树。分析范围：静态源码与既有记录复核。详细出处见 `out/rca-2026-12-01/p8/notes.md` P9 节与 `docs/analysis/2026-11-30-ro-sleep-wake.md`。

## 1. 结论（已定因：平台电源实现缺口，XNU 睡眠状态机已编入）

系统休眠被项目主动拒绝，因为平台侧缺少 CPU 下线恢复与唤醒源；IOPMrootDomain 与睡眠确认状态机本身随 XNU 完整编入。熄屏链的实现缺口是 selector 12 只直接返回成功，背光服务未实现显示电源键、模式切换完成与电源完成通知。

## 2. 现象与已有记录

- 待办记录的原始现象是关屏、系统休眠与唤醒未完成，显示电源 selector 直接成功，系统休眠默认禁用。
- 当前默认补丁把 `gSleepDisabledFlag` 置为 1；`syssleep=1` 可恢复上游行为，但平台恢复链未齐备。
- 显示侧 selector 12 已定义，却没有真实电源切换动作；背光服务只处理亮度键。

## 3. 根因与证据链（已确认）

- IOPMrootDomain 与睡眠状态机随 XNU 编入；缺的是平台侧 CPU 下线恢复与唤醒源（`2026-11-30-ro-sleep-wake.md:96-111`）。
- 补丁默认 `gSleepDisabledFlag=1`，`syssleep=1` 可恢复原行为（`23-iokit%Kernel%IOPMrootDomain.cpp.patch:8-33`）。
- IOMobileFramebuffer selector 12 已定义但实现直接返回成功。
- 背光服务未实现 `DisplayPowerOff`、`DisplayMode`、`DisplayModeChangeComplete` 与电源完成通知。

## 4. 推测

无。

## 5. 已排除的原因

- XNU 睡眠状态机未编入：已排除，IOPMrootDomain 与确认状态机在源码中存在。
- selector 12 完全未定义：已排除，它已定义但实现为空转成功。

## 6. 修复方向

按平台原生电源语义补齐 CPU 下线恢复与唤醒源，再恢复系统休眠。显示侧应按 iOS 契约实现 selector 12 的真实电源切换、背光 `DisplayPowerOff`/`DisplayMode`/`DisplayModeChangeComplete` 与电源完成通知，不能用伪造成功状态替代硬件动作。

## 7. 缺口与所需条件

- IOMobileFramebuffer 输入为零时 selector 0x11 前置路径未闭合。
- 电源通知完成语义未闭合。
- 唤醒事件分发未闭合。
- 需要先通过 iPhone18,3 反编译补齐契约，再谈真机验证；当前不建议开真机轮。

## 8. 轮次与产物

本轮未执行真机，也不建议现阶段开 P9 真机轮；产物为 `out/rca-2026-12-01/p8/notes.md` P9 节与本文档。复核记录：补丁文件 `gSleepDisabledFlag` 初值 0→1 与 `syssleep` 恢复分支核对一致。
