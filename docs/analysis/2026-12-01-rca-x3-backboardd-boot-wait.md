# X3 backboardd 开机约 8.4 秒静默根因排查（2026-12-01）

跟进：第五组（11-30 handoff 遗留「s1a A/B 实验」）。适用版本：分支 k90-port 当前工作树（12377-sdp1）。出处：`docs/analysis/2026-11-30-ro-freeze-sample-analysis.md` §3、`out/rca-2026-12-01/x3-research.md`、s1aa 轮。

## 1. 结论

三轮开机都记录了 SpringBoard 保持启动画面、请求撤下和接管屏幕的先后顺序。从保持到请求撤下的时间为 4.862～8.875 s，撤下请求到主线程打印完成另用 0.755～0.829 s。尚缺 SpringBoard 侧的读数来解释发出请求之前的时长。backboardd 主线程在采样时回到了事件循环，旧报告的两行输出之间还出现过其他主线程活动。

## 2. 现象与已有记录

s2b 曾记录辅助功能初始化耗时 0.360319 s。此前选取一行辅助功能日志和一行启动画面日志作为起止，得到 9.24 s。要分析用户能看见启动画面的时间，应采用显示服务自己的保持、撤下和动画完成事件。

## 3. 三轮启动画面时间

下表各列均取该轮设备日志内的同一时钟。完成时间取主线程首条 `PUIProgressWindow setVisible: 0 finished`，不计同一轮后续重复输出。

| 轮次 | 保持画面，PID 29 | 请求撤下，PID 29 | 主线程完成 | 保持至请求 | 请求至完成 |
|---|---|---|---|---:|---:|
| s2b | 17:28:41.638461 | 17:28:50.513679 | 17:28:51.342851 | 8.875 s | 0.829 s |
| s2d | 19:21:05.315206 | 19:21:10.177574 | 19:21:10.932773 | 4.862 s | 0.755 s |
| s1aa | 00:27:20.048350 | 00:27:25.904404 | 00:27:26.661188 | 5.856 s | 0.757 s |

三轮的撤下日志均带 PID 29，随后同一线程记录 `screen owner is now pid:29 (com.apple.springboard)`。s2d 和 s1aa 明确指定动画时长 0.750 s。保持日志单独只说明此时仍在显示启动画面，无法给出首次显示的时刻。

## 4. 二进制调用关系

23G90 的 backboardd 中，保持和撤下两条日志的字符串引用分别位于 `-[BKBootUIPresenter sustainOverlayForReason:]`（入口 `0x1000a5170`）和 `-[BKBootUIPresenter dismissOverlayWithAnimationSettings:requstedByPID:]`（入口 `0x1000a5368`）。后一个选择器的拼写照原二进制。记录屏幕所有者的是 `-[BKBootUIPresenter _queue_setScreenOwnerPID:]`（入口 `0x1000a48f4`）。可据此把请求 PID 与同一轮日志的进程名相连。SpringBoard 内部触发撤下的回调仍未识别。

## 5. 主线程等待

s1aa 的主线程 TID 290 在 00:27:16.812460 记录辅助功能错误，00:27:17.177615 和 00:27:17.177647 又处理过鼠标指针的显示更新。00:27:26.661188 出现启动画面完成日志。写成主线程连续静默 9.85 s 会漏掉中间两条输出。

轮内 15 次采样在主线程上读到通过 CoreFoundation 进入 `mach_msg` 的接收栈。可执行文件返回地址 `0x100030788` 前一条指令（`0x100030784`）调用导入桩 `0x1000ae9b4`。Mach-O 间接符号表确认该桩为 `CFRunLoopRunInMode`，第三参数为 0。采样可说明线程在这些时刻等候事件，无法识别每两次采样之间处理过的消息。

## 6. 排查范围

backboardd 的辅助功能初始化及标志撤下动画均有独立时间。三轮中变化较大的是 SpringBoard 保持画面到请求撤下之间的时间。下一步需要同轮 SpringBoard 侧装载、第一帧就绪与发起撤下的时刻，才能分清窗口内的实际工作和等待。没有依据改动事件循环或缩短动画。

## 7. 轮次与产物

- s2b 的保持、撤下和主线程完成日志位于 `docs/progress/evidence/k90auto/kernel-12377-s2b-s2b/run/cmd-1.log` 第 3817、6351～6354、7068 行。
- s2d 为 `out/ida/ro-2026-11-30/b2-9c/s2d-boot-merged.log`。撤下请求及动画参数在第 28725～28728 行。
- s1aa 使用 `docs/progress/evidence/k90auto/kernel-12377-sdp1-s1aa/run/` 的命令快照。主线程完成和屏幕所有者见 `cmd-18.log`，采样发起记录见 `out/rca-2026-12-01/x3-watcher-run.log`。
- 静态复核使用 `out/ida/ro-2026-11-30/b2-9c/backboardd` 的 Objective-C 方法表、指令和 Mach-O 间接符号表。此前的采样背景见[冻结样本分析](2026-11-30-ro-freeze-sample-analysis.md)。
