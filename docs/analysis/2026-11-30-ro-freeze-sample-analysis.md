# 冻结样本与卡顿根因只读分析（题 9 合并：9a 线程转储、9b 无样本场景帧间隔、9c 开机 backboardd 窗口）

适用版本：iOS 26.6.2（23G90）、iPhone18,3；真机轮次 kernel-12377-s2j、kernel-12377-s2b、s2d、b28r3（2026-11-29）。分析日期：2026-11-30。范围：只读分析已有日志与二进制，未触碰设备。子题 notes 分别在 `out/ida/ro-2026-11-30/b2-9a/`、`b2-9b/`、`b2-9c/`，主会话复核记录在各目录 `review-main.md`。

## 1. 9a：键盘区域拖动的冻结线程转储

场景对应：键盘区域 700 ms 拖动 seq24～27 共 5 个 stall 型转储；150 ms 快拖没有样本。第一批 8 个 quiet-stall 全部落在手动键盘拖动阶段。

核心结论（已确认）：

- 冻结瞬间 backboardd 19 个线程全部空闲：主线程和 QuartzCore 高优先级线程在 mach_msg 空等，mesa/util 队列在条件变量空等；没有捕获组维护、backdrop 拷贝、Metal 编码、软件光栅化或 memmove 热点。
- tid 441 的 `dispatch_group_wait` 链在全部 13 个转储（含非键盘场景）完全一致，是常驻停放线程，与键盘卡顿无关。
- 200/500 ms 帧空洞期间没有新 swap；GPU 完成、内核 flip 消费和 encode 都很快。结论偏向内容生产端节律性断供，不能归因于 backboardd CPU 或 GPU/显示路径。
- 键盘场景存在约 5 帧 33～41 ms 突发加 200/500 ms 空洞的节拍；无键盘对照满帧 120 fps。

统计：已确认 12、推测 8、缺口 5。用过的 IDA 库：`out/ida/ro-2026-11-30/t1a/backboardd`、`out/ida/ro-2026-11-30/t4/QuartzCore.flat`；精确内核符号用 `b2-9a/xnu12377-s2j.bin`（从 handoff-12377-s2j 载荷恢复），不能用邻近构建。

## 2. 9b：控制中心、回桌面等无样本场景

样本覆盖（已确认）：控制中心、App 上滑回桌面两类手势两轮都没有 freeze 线程样本。s2j 的 quiet-stall 8 次预算早在手动键盘阶段耗尽；stall-touch 要求手指仍在屏上，回家 fling 结构性覆盖不到；flow-gap 未武装。b28r3 全轮 0 样本但确实带检测器。

没有样本不等于没有长帧（已确认）：

- s2j seq37 上滑回桌面实测 1.44 s 无新内容，swap id 只 +1 而面板空刷 174 次。
- 控制中心下拉开端 99～123 ms 死区、关闭起步前后 172～201 ms 无内容段两轮都有。

中断采样热点（已确认数据，符号部分近似）：

- 内核侧：`gpuWait`/`waitTimedFence`、workq 锁竞争、`_arm_force_fast_fault`/pmap refmod。
- SpringBoard 用户态：`_vImageConvolve_Planar8`、`_CABackingStoreCollect`、`_compression_encode_buffer`。
- 驱动内：`__mesa_hash_table_next_entry`。

其他：s2j 设置拖动段有相位锁定周期停帧（每秒 .137～.637 约 500 ms 与 .787～.987 约 200 ms 两段），b28r3 同手势没有；来源未定位，是缺口。9b 未用 IDA；backboardd 用 capstone 局部反汇编，驱动用户态符号因构建差异只能近似。

推测与缺口要点：长帧根源偏向 GPU 完成等待与内核内存管理/锁路径（profiling 为全手势混合，无法分到单类手势）；freeze_dump 只覆盖 backboardd/SpringBoard/input26-service，Preferences 进程状态需扩名单或补 dump；相位锁定停帧来源需要内核侧逐模块排查。

## 3. 9c：开机 backboardd「加载 Accessibility bundle 约 8.4 s」

批 29 文档写「另有一部分时间在 backboardd 加载 Accessibility bundle（约 8.4 s），待查」。本轮复算结论：

已确认：

1. backboardd 启动序列的 Accessibility 步骤是 `dispatch_once` 加载 `System/Library/AccessibilityBundles/BackBoard.axbundle` 并 initialize 其 principalClass（backboardd `start` 0x10002FE48 → 步骤块 sub_100030AFC → once 块 sub_100083B5C）。两轮实测 0.33～0.36 s 完成，backboardd 整体启动 1.1～1.2 s 即 `startup complete`。「加载 axbundle 花 8.4 s」与日志直接矛盾。日志原文（backboardd `[Common]` 类别）：
   - s2b（`kernel-12377-s2b-s2b/run/cmd-1.log`）：17:28:37.997508 `start Accessibility...`；17:28:38.357829 `Accessibility ready in 0.360319s. overall 1.0938s`；17:28:38.360872 `startup complete. 1.09685s elapsed`。
   - s2d（`kernel-12377-s2d-s2d/run/s005.log`）：19:20:57.170852 `start Accessibility...`；19:20:57.501264 `Accessibility ready in 0.330409s. overall 1.20294s`；19:20:57.503442 `startup complete. 1.20512s elapsed`。
2. 与 8.4 s 吻合的真实现象：backboardd 主线程在打出一行 `[AXSupportCommon] Request for application info error -10814` 后进入长静默。s2b 17:28:42.101→51.343 静默 9.24 s，其中到 boot logo 撤下正好 8.41 s；s2d 静默 11.2 s。恢复后第一行都是 `PUIProgressWindow setVisible: 0 finished`。
3. 静默期内采集正常，backboardd 非主线程持续工作；boot logo 由 SpringBoard 成为 screen owner 触发、由非主线程在静默期内撤下。
4. 错误格式串 `Request for application info error: %@` 在 libAccessibility.dylib（缓存地址 0x1869354C4），由日志 helper `sub_1869288F0` 输出，`AXSupportCommon` 是日志 category；-10814 是 LaunchServices 的 kLSApplicationNotFoundErr；两轮各出现一次、无重试。
5. 唯一可用的线程样本是 SpringBoard 主线程 stall_watch：长 turn 内容是图标/小组件/海报文件 IO、图像解码、一次约 430 ms 的 dispatch kevent 同步等待（BaseBoardUI 栈形）与 QuartzCore 拷贝，全部样本无任何 Accessibility 帧。

推测：主线程最可能在 runloop 里事件驱动地空等 SpringBoard 完成开机准备——axbundle 加载早已结束；静默恰好终止于遮罩收尾；恢复后立刻转入正常亮度事件处理。

缺口：主线程是阻塞在同步调用还是 runloop 空闲无法区分（两轮均无 backboardd 线程样本，stall_watch 只注入了 SpringBoard，freeze 转储需触摸触发）；AXSupport 查询的应用对象与失败行为需继续反编译 libAccessibility；超过 2000 ms 的 turn 尾部无采样；SpringBoard 无 oslog 行是采集盲区。

主会话另用 IDA 核对 backboardd 调用链：`start` 经 `sub_10002F578` 同步执行 `Accessibility` 步骤块 `sub_100030AFC`，后者 `dispatch_once` 到 `sub_100083B5C` 加载 `BackBoard.axbundle` 并 initialize principalClass，与上文一致。

9c 统计：已确认 5、推测 3、缺口 5。用过的 IDA 库：`out/ida/ro-2026-11-30/b2-9c/backboardd.i64`、`libs/libAccessibility.i64`。

## 4. 跨子题合并结论

1. 键盘拖动卡顿：冻结瞬间 backboardd 全部空闲，帧空洞期间 GPU/显示路径都快，根因偏向内容生产端（SpringBoard/键盘所属进程侧）的节律性断供；G35 真机方案见 `docs/analysis/2026-11-30-ro-perf-capture-plan.md`。
2. 控制中心与回家手势的长帧真实存在但没有线程样本，是检测器覆盖的结构性盲区；扩 freeze_dump 名单或对 backboardd 注入 stall_watch 是下一步采集改进。
3. 开机 8.4 s 不属于 Accessibility bundle 加载；它是 backboardd 主线程等待 SpringBoard 完成开机准备的窗口，加速方向在 SpringBoard 的图标/海报 IO 与首轮渲染管线构建，不在 backboardd。

## 5. 统计

按子题 notes 计数、未去重：9a 已确认 12、推测 8、缺口 5；9b 以条目计（notes 未给总数）；9c 已确认 5、推测 3、缺口 5。主会话复核：9c 三条日志行逐字核对一致；9a/9b 的抽查记录见各自 review-main.md。
