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

12 月 1 日静态核对确认系统休眠缺省关闭，详见 `out/rca-2026-12-01/p8/notes.md` 的 P9 节。

12 月 5 日在正常运行的 K90 上执行锁屏、唤醒、上划进入桌面、横划换页及返回。锁屏后的 framebuffer 截图全部为黑色，唤醒后取得锁屏画面，两次桌面翻页也取得不同图像。结束时 Wi-Fi 默认路由和蓝牙均正常，系统进程在运行，GPU 继续接受提交。

本轮没有面板电源或整机电流读数。面板实际断电、SoC 进入系统休眠和硬件唤醒源仍待验收。[同次联网回归](2026-12-01-rca-p3-wifi-stability.md#11-关联重试的等待与设置扫描)

## 9. 锁屏后的静帧检测

宿主原先在 20 秒没有新帧时结束测试。K90 正常锁屏后，背光服务已经请求熄屏，合成器停止交帧；首次开机的 41 份快照中，宿主在第 49.1 秒误判为冻结并退回 loader。

修复后，背光驱动最后一次实际写入为熄屏时，工具改查系统运行时间与 SpringBoard／backboardd 的 Metal 心跳。仅打印、未写入的亮度请求不改变判断。唤醒后的停帧计时从亮屏重新开始。宿主用例覆盖熄屏时钟停止、唤醒后停帧、过期的静帧日志和无关进程的输出。

K90 第二次现场验证锁屏 32.021 秒，9 个熄屏样本的帧号均为 5430，心跳时间前进 32.105 秒。唤醒后桌面可翻页，从开始到结束的 14 个样本均未误报。系统休眠和整机耗电仍按第 8 节的范围验收。[工具用法](../../tools/k90auto/README.md) · [真机采样](../../out/frame-watch-lock.mPbKMfAn/live/observe.jsonl)
