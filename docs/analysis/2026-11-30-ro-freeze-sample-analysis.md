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

## 6. 12 月 2 日从文件打开 IPA

两次打开 IPA 使用 23G90 和 `btearc1`。两次记录里 TrollStore 都是同一个进程，第二次已运行过。用户两次都报告操作后画面长时间卡住。第一次最终出现安装确认框，第二次约 22:26:38 恢复，事后截图显示主屏。

| 操作 | TrollStore 进入前台 | 最长无新画面区间 | 同期间系统活动 |
|---|---:|---:|---|
| 第一次 | 22:19:22.882 | 22:19:23.349 至 22:19:37.742，14.393 秒 | 面板帧计数增加 1734。随后另有 2.183 秒没有新画面 |
| 第二次 | 22:26:13.822 | 22:26:15.609 至 22:26:29.682，14.073 秒 | 面板帧计数增加 1696，37 次触摸送达。随后另有 1.550 秒没有新画面 |

两段间隔均来自相邻的面板切换记录。第一次已经为下一帧分配编号，随后约 14.375 秒才看到 backboardd 的首笔 GPU 提交。第二次主要耗时发生在下一帧分配编号之前。第一次 TrollStore 的图形初始化日志晚于第一段停顿。两个窗口均缺确认框出现时刻和文件读取的分段耗时。

TrollStore 接收文件后，在后台读取应用信息、权限、大小和图标，结果返回后在主线程创建确认框。每次查询特定归档文件都会重新打开 IPA 并遍历条目，大小统计也遍历整包。准备阶段耗时与前台画面停顿需要同时测量才能判断关系。Safari 大文件下载后也记录到面板重复显示旧画面。[TrollStore 预览入口](../../TrollStore/TrollStore/TSInstallationController.m) · [IPA 信息读取](../../TrollStore/TrollStore/TSAppInfo.m) · [Safari 现场](2026-11-09-safari-download-fileprovider.md#10-12-月-2-日大文件下载后画面停顿)

TrollStore 的 K90 构建可用 `HACKIOS_IPA_OPEN_TIMING=1` 打开计时。探针按请求编号记录接收 URL、访问权限调用、预览各阶段、进入主线程和 UIKit 确认框转场结束。日志不写文件路径或应用信息。启用版和默认版均已在隔离目录构建成功。载荷回读了 746 个文件系统条目，只有 TrollStore 主程序内容及其压缩属性改变。复测时用给定 IPA 打开确认框后取消，并以 `framewatch --every 3 --count 5 TrollStore backboardd SpringBoard fileproviderd` 采样线程，和面板切换记录对齐。

真机以 20,800 字节的 PhotoImport.ipa 走「文件」分享给 TrollStore。初版使用 `NSLog`，确认框出现但可读串口中没有计时。改用项目的 `kern.annibale.say` 后，12 个阶段均已读回。从收到 URL 到请求弹框用时 41.558 毫秒，到 UIKit 转场结束用时 569.038 毫秒。后台预览用时 40.041 毫秒，其中图标阶段用时 31.630 毫秒。确认框出现后取消，未安装。这个小样本未复现两次长时间停顿。

独立复测用同一份原 IPA，设备侧只读采集。面板在看到分享服务后连续 12.242 秒未换新画面，硬件计数增加 1475。期间没有下一帧分配或 GPU 提交。显示更新恢复 1.543 秒后，TrollStore 才收到文件 URL。收到后 867.695 毫秒发起确认框，1.967 秒完成转场。脚本在另一次复测点击了用户已进入的分享界面，那次的输入归属无法分辨。独立复测使用设备单调时钟计算间隔，主机快照约 23:14，设备墙钟仍显示 11 月 10 日。

分享面板等待的调用仍缺线程栈。下次复测时在打开分享面板前启动固定时长的线程采样，覆盖 Files、SharingUIService、SpringBoard、backboardd 和 fileproviderd。确认框前的 IPA 预览阶段已有计时，可直接与线程栈和面板更新对齐。

## 7. 12 月 26 日从文件打开 IPA

23G90 的 `fp-b9r2` 轮次中，用户三次打开[刚下载的 IPA](2026-11-09-safari-download-fileprovider.md#11-12-月-26-日-safari-下载-ipa-时的停顿ux-03)。第一次启动 TrollStore，后两次复用同一进程和场景。统一日志中主程序和安装助手的 UUID 均与本地构建匹配。原始日志与进程读写计数保存在本地 `docs/analysis/local/20261226-184035-safari/`。

### 7.1 打开到确认框（UX-09）

下表按文件协调请求编号配对。起点取场景收到 `UIOpenURLAction`，读写开始取客户端 `invoked`，结束取服务端 `was revoked`。确认框取 UIKit 的 `_willShowAlertController`，时间均为 UTC+8。

| 收到打开请求 | 开始协调读写 | 协调结束 | 确认框开始显示 | 从请求到确认框 |
|---|---|---|---|---:|
| 18:45:01.026 | 18:45:01.415 | 18:45:10.462 | 18:45:12.749 | 11.724 秒 |
| 18:50:33.665 | 18:50:33.702 | 18:50:42.676 | 18:50:44.877 | 11.211 秒 |
| 18:51:51.916 | 18:51:51.939 | 缺少服务端结束记录，18:52:01.303 回到前台 | 18:52:02.915 | 10.999 秒 |

- 前两次从申请到获准分别用了 42 和 34 毫秒。获准后的读写分别持续 9.047 和 8.974 秒，结束后再过 2.287 和 2.200 秒开始显示确认框。
- 首次启动时系统报告主线程卡顿 9.12 秒。当时主机也在读取日志，第二次打开时主机未取日志，仍有同样的长间隔。
- 第三次从获准读写到回到前台相隔 9.364 秒。确认框开始显示 1.003 秒后收到关闭请求，安装助手运行了 37.828 秒。
- 首次预览后、确认安装前，TrollStore 累计写入 184,774,656 字节，恰好是 HTTP 正文按 4 KiB 向上取整的大小。三次打开后同一进程累计写入 554,323,968 字节。计数覆盖整个进程，未按文件拆分。
- [已安装应用的列表](../../TrollStore/TrollStore/TSAppTableViewController.m)初始化时读取基本信息，单元格图标在后台获取。用户第二次看到图标很快出现，协调读写仍占约 9 秒。[新 IPA 预览](../../TrollStore/TrollStore/TSAppInfo.m)另在后台读取基本信息、权限、大小和图标。本轮没有各项预览计时。

23G90 的 UIKitCore 在 `0x18a72a1e8` 取得接收目录，`0x18a72a298` 发起复制。`0x18a0a0d34` 协调源文件读取和目标写入，回调在 `0x18a0a0fc0` 调用 `copyItemAtURL:toURL:error:`。这段复制占了打开时的大部分等待。

该轮内核在卷写锁内复制全部数据。[S35 的线程快照](2026-11-16-apfs-write-path.md#51-克隆大文件时其他进程的等待)中，TrollStore 和「文件」曾长时间执行 `clonefileat`。本轮缺少内核栈，尚未确认具体系统调用及持锁时间。

### 7.2 等待确认后返回 166（UX-15）

该轮 TrollStore（`4e6559f`）的 Info.plist 将 `LSSupportsOpeningDocumentsInPlace` 设为 `false`。系统把接收目录里的副本交给应用。安装确认框可以继续显示，副本的清理按 UIKit 自己的计时执行。

| 确认框开始显示 | 首个协调删除请求 | 安装助手开始 | 助手返回 |
|---|---|---|---|
| 18:45:12.749 | 18:46:13.478 | 18:48:14.462 | 18:48:14.462 返回 166 |
| 18:50:44.877 | 18:51:44.268 | 18:51:45.770 | 18:51:45.771 返回 166 |
| 18:52:02.915 | 确认前未见 | 18:52:04.365 | 18:52:42.193 返回 0 |

- 23G90 的 UIKitCore 在复制回调 `0x18a72a478` 交付目标 URL，随后在 `0x18a72a4c8` 调用 `ui_scheduleForCleanup`。该方法在 `0x18a0f25ac` 至 `0x18a0f2630` 传入 60,000,000,000 纳秒并调用 `dispatch_after`。起算点是交付回调，用户看到确认框的时刻会稍有差异。
- 清理回调先检查文件存在，再以 `NSFileCoordinatorWritingForDeleting`（值 1）申请写入，最后在 `0x18a0f2878` 调用 `removeItemAtURL:error:`。两次失败前同一进程均有 `Write options: 1` 和获准记录。系统隐去了 URL，无法从日志逐条核对删除路径和返回值。
- [TSSceneDelegate](../../TrollStore/TrollStore/TSSceneDelegate.m) 把 `url.path` 交给[安装控制器](../../TrollStore/TrollStore/TSInstallationController.m)。用户确认后，[TSApplicationsManager](../../TrollStore/TrollStore/TSApplicationsManager.m) 将原路径传给安装助手。[RootHelper](../../TrollStore/RootHelper/main.m) 的 `installIpa` 在 `fileExistsAtPath:isDirectory:` 失败时直接返回 166，此时尚未解压。TrollStore 自己的清理在完成回调里执行。

两次延迟确认都晚于系统清理请求。第三次重新打开后立即确认，安装成功。

### 7.3 原地打开与确认期间的文件访问

[Info.plist](../../TrollStore/TrollStore/Resources/Info.plist) 已启用 `LSSupportsOpeningDocumentsInPlace`。[场景入口](../../TrollStore/TrollStore/TSSceneDelegate.m)读取系统实际交付方式，应用内选取器也请求原地打开。启动时用于更新巨魔的文件摘要包括 Info.plist。

- 原地打开时，[TSIPAFile](../../TrollStore/TrollStore/TSIPAFile.m)保留所选 URL 的访问权限。预览和安装各申请一次协调读取，等用户确认时释放读请求。安装或重试前核对设备、inode、大小及修改和状态变更时间，原件变动时要求重新确认。
- 系统交付临时副本时，只接管应用自身两个接收目录里的普通文件。文件移到独立临时路径，结束后只清理该路径。其他路径下的同名文件和原地打开的原件均保留。
- [宿主测试](../../TrollStore/tests/test-ipa-file.sh)等待 65 秒后仍可读取原件和接管的副本。替换原件后未进入读取回调。结束后原件和重新送到原接收路径的文件都保留。该测试使用 macOS Foundation，未运行 iOS 文件提供器。
- 从生成的启动卷读回 Info.plist、应用主程序和两处安装助手，均与构建产物逐字节一致。真机仍需核对原地交付标志、确认框延迟、等待两分钟后安装、取消及原件保留情况。大文件克隆的内核改动见 [S35](2026-11-16-apfs-write-path.md#52-共享-extent-和写时复制2026-12-26)。

## 8. 2026-12-28 分享面板与预览链路静态审计（UX-09）

在 `e5fbea9`（内核 S35 写时复制克隆 `175179f7` 与 TrollStore 原地打开 `3a20766`）合入后，本轮对 23G90 的 `ShareSheet.framework`、`SharingUI.framework`、`Sharing.framework`、`PeopleSuggester.framework`、`/Applications/SharingUIService.app/SharingUIService` 与 `/usr/libexec/sharingd` 完成静态审计。

- **12.2 s／9.0 s 主停顿归因确认**：`ShareSheet` 仅在目标应用 `LSSupportsOpeningDocumentsInPlace = false` 时走 `RemoteOpenInApplication-ByCopy`（`OpenInByCopyPerformedInShareUI`），在分享服务或 `UIKitCore` `0x18a0a0fc0` 内触发整包 `copyItemAtURL:toURL:error:`。在 S35 写时复制与原地打开合入后，该 185 MB 同步整包拷贝路径已消除。
- **分享联系人建议链路核查**：反汇编 `/usr/libexec/sharingd`（`0x1001361c0..0x100136380`）与 `PeopleSuggester.framework` 确认，分享面板联系人建议经 `com.apple.coreduetd.people` 访问 `com.apple.coreduetd`（已由 `mkjobs.py` 打包），已屏蔽的 `com.apple.duetexpertd` 负责桌面与小组件建议（`HomeScreenSuggestion`／`FaceSuggestions`），不承载分享面板联系人服务；日常载荷已默认开启 `wifi_awdl=1`，`sharingd` 的 `awdl0` 发现通道在位。
- **残余约 2.2 s 确认框延迟定位**：第 7.1 节记录的协调结束后至 `_willShowAlertController` 约 2.200～2.287 s 间隔来自 `TrollStore/TrollStore/TSAppInfo.m` 的 `enumerateArchive:` 与 `archiveEntryForSubpath:`——每次查询 `Payload/*.app`、`Info.plist`、可执行文件权限、体积统计及各分辨率图标均重新 `openArchive` 并线性遍历整个 185 MB ZIP 归档。后续可在不冲突的 `TrollStore` 批次中合并为单遍扫描索引，并在 K90 上用 `HACKIOS_IPA_OPEN_TIMING=1` 复测原地打开端到端确认框耗时。
