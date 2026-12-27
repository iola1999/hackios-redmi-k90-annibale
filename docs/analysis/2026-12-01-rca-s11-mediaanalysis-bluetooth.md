# S11 照片分析任务与后台服务

适用 iOS 26.6.2（23G90）、REDMI K90。2026-12-02 复核，覆盖 s11a1、x4f3-s11、s11b、s11a2、cloudn1、xpcn2、netn3。蓝牙传输与配对的独立复核见 [P5](2026-12-01-rca-p5-bluetooth-transport.md)。

## 1. 结论

照片快速分析所需的四项后台任务现已进入作业缓存。两份修复后作业的条件与 23G90 原厂对应条目逐字段一致。生成前后对照见第 9 节。

部分定因。mediaanalysisd 能登记照片快速分析任务；设备报告支持所检查的 GM 能力键。netn3 向 cloudphotod 的 Mach 服务发送消息后，后续四份进程快照均可见 cloudphotod。七轮打包输入都缺少原厂四个 fastpass 活动及其依赖。x4f3-s11 中同一服务的普通 deferred 任务仍能提交并完成。日志尚未确认初始下载完成、维护任务得到调度或有场景、人脸分析结果。

## 2. 现象与已有记录

s11a1 拍照触发了 assetsd 的后续作业，记录中可见 QuickFaceIdentification。读数覆盖摄入入口；后台快速分析还有单独的触发条件。s11a2 实际导入一张图像并拍摄一张照片，未在该轮观察窗捕获到快速分析的直接请求。

## 3. 已确认的事实

- s11a2 的 `tour-xmg0.log` 和 `tour-xmg1.log` 均记录 `DeviceSupportsGenerativeModelSystems bool=1`，两次复制查询也返回 true。两次程序最终均退出 134，因此只能采信已输出的键值。
- 三个快速任务为 maintenance、scene、face。netn3 的 `run/cmd-1.log` 记录了 mediaanalysisd 发出的注册日志，包括 `Registering fast-pass background processing task`。此处是调用方日志。
- cloudn1 的进程快照未捕获 cloudphotod。xpcn2 的 `tour-xprobe.log` 只记录连接。netn3 的 `tour-xprobe.log` 记录向 daemon 和 syncstakeholder 两个服务发送 ping，并收到一个 daemon 事件。此探针没有解码事件类型。
- netn3 的 `tour-xps0.log` 未列 cloudphotod；`tour-xps1.log`、`tour-xps2.log`、`tour-xps3.log` 和 `tour-xpsf.log` 均列出 PID 267、PPID 1。发送动作与进程出现的顺序支持服务可按需启动。该进程的存在并未给出任务完成标记。
- 原生 BGST 依赖声明中，maintenance 要求 cloudphotod 的 initialdownload.fastpass 完成，scene 和 face 又依赖 maintenance。直接 XPC 请求另有入口。两条路径的静态分析及方法地址见 `out/rca-2026-12-01/s11-fastpass-contract.md`。
- s11b 中内核表面采样只读取了局部字节。xf20 在解锁时有非零数据，用户态日志也记录其两个平面被导入。writeout 组合纹理请求的 usage 为 0x7，超过当前组合纹理实现支持范围。管线编译、表面采样与最终图片内容分别观察；已有数据不足以量化对降噪质量的影响。
- s11a2 确认新增一份相机文件。查看器验证的是已拍摄照片，见当轮交接中的拍摄时间。该记录没有把此次新增文件与全屏预览逐一对应。

### netn3 实际装载的 launchd 作业

按该轮 manifest 的 ramdisk 字节数和 SHA-256 校验 root.apfs，随后从 APFS 读取 `/xpc/launchd.plist` 和两份 `/LaunchDaemons/com.apple.*.plist`。23G90 原厂缓存有 691 项作业，netn3 缓存有 556 项。两处缓存中，两项目标作业均各有一个按 Label 和完整路径匹配的条目。

原厂独立 plist 与原厂缓存的四项 fastpass 声明逐字段一致。活动名按作业前缀缩写如下。

| 原厂活动 | FeatureCodes | 原厂完成依赖 |
|---|---|---|
| cloudphotod.initialdownload.fastpass | 100、200 | 无；声明要求网络连接并发布 initialdownload.finished 等三个结果标识 |
| mediaanalysisd.photos.maintenance.fastpass | 106 | cloudphotod.initialdownload.fastpass |
| mediaanalysisd.photos.scene.fastpass | 100 | mediaanalysisd.photos.maintenance.fastpass |
| mediaanalysisd.photos.face.fastpass | 200 | mediaanalysisd.photos.maintenance.fastpass |

netn3 的两个缓存条目与该根盘上的独立作业 plist 分别一致。两项均保留 Mach 服务，但均未携带 LaunchEvents；其余缓存条目也未代为声明这四项。manifest 记录 REST 开启。构建器处理这类按需作业时只保留 com.apple.xpc.activity，原厂 com.apple.bg.system.task 因此未进入本轮缓存。

该轮 returned.log 既有 stage0 初次绑定失败，也有 flash_root 完成后的两行 `[ ok ] /flash/System/Library/LaunchDaemons` 和 `[ ok ] /flash/System/Library/xpc`。后者对应 init_mount.inc 把根盘中的两个目录挂到系统卷，launchd 随后报告使用 `/System/Library/xpc/launchd.plist`。这条启动记录支持按上述根盘内容解释实际作业来源。

daemon 能主动注册 handler，Mach 请求能唤起进程。原厂 feature 条件及依赖由 launchd 作业声明提供。该轮没有直接查询 dasd 的持久任务清单、feature 报告或完成标记，尚不能确定声明缺失对运行时调度的全部影响。

### 七轮作业内容对照

逐轮比较 manifest 中 `pack.changes` 记录的打包后 SHA-256。x4f3-s11、s11b、s11a2、cloudn1、xpcn2 与 netn3 的 launchd 缓存及两份作业 plist 三项分别相同，故 netn3 已核实的声明缺失也适用于这六轮的打包输入。

s11a1 单独配置了 `com.apple.mediaanalysisd.plist:OS_ACTIVITY_DT_MODE=YES`。给上述已校验的 mediaanalysisd 作业及其缓存条目加入这一个环境变量，再以二进制 plist 序列化，作业和整个缓存的哈希分别以 `3bb8539c21d2ba8b`、`0903b630422097bd` 开头，完整哈希与 s11a1 manifest 一致。cloudphotod 作业的哈希也与 netn3 一致。因而 s11a1 同样缺少四项活动。这是对作业输入的核对，七轮均未提供恢复完整声明后的调度对照。

### 同一服务中成功调度的任务

`kernel-12377-x4f3-s11/run/` 提供了同一开机内的对照。先按任务标识区分照片分析的两条路径，再按进程区分提交方和执行方。

| 任务 | 日志及观察 |
|---|---|
| maintenance、scene、face fastpass | `s013.log.gz` 第 7244～7246 行分别记录 mediaanalysisd 注册这三个处理函数。 |
| photos.deferred 提交 | `s075.log.gz` 第 9653～9655 行记录 dasd 收到并提交这项 BGSystemTask，随后报告该标识已存在。 |
| photos.deferred 执行 | `s132.log.gz` 第 11239 行记录 PID 257 的 mediaanalysisd 调用 launch handler。`s133.log.gz` 第 11338～11340 行依次记录任务完成码 0、标记完成和处理任务退出。 |

`s075.log.gz`、`s076.log.gz`、`s077.log.gz` 中的 FaceAnalyzer 失败早于上述 deferred 处理函数启动。按资源标识去重后涉及 20 项。失败记录缺少将它们关联至本次新照片或具体 fastpass 的任务标识。现有对照排除了 x4f3-s11 内 mediaanalysisd 所有后台任务都无法调度的解释，仍需区分 fastpass 专有的声明、feature 报告与前置任务完成条件。

## 4. 仍待区分的原因

打包器裁剪 launchd 的部分 LaunchEvents，可能改变触发或依赖。程序内注册仍然可见；尚缺 dasd 对该任务的登记、依赖完成和调度结果之间的对应记录。Syndication 图库的迁移警告涉及常规分析调度，单凭这条警告无法定位快速分析的停顿位置。

## 5. 已排除的原因

s11a2 两次键值读数排除了该设备 GM 键为假的解释。netn3 的四份快照排除了本轮 cloudphotod 无法运行的解释。s11b 用户态的平面导入记录也排除了这条相机路径完全没有导入 xf20 的解释。

## 6. 修复与后续观测

原厂任务声明的打包修复见第 9 节。先把目标任务的生产者报告或直接 XPC 请求与目标 daemon 的响应对齐，再按实际失败的位置评估修改。组合纹理支持可作为单独的 Metal 能力缺口评估。

## 7. 观测缺口

在已核对的 netn3 首段、刺激后快照和返回日志中，未找到 initialdownload.fastpass 完成或 `Received requestFastPass` 的可归属记录。该轮没有查询调度器的持久完成状态。下次需要能分辨“尚未报告 feature”“前置任务未完成”和“已调度但处理器未执行”的至少一对上下游记录。另需把独立图片标识与解码、分析输出对应，才能判断同一张照片在哪一段失败。

## 8. 轮次与产物

原始日志在 `docs/progress/evidence/k90auto/` 下的 `kernel-12377-sdp1-s11a2/run/`、`kernel-12377-sdp1-xpcn2/run/`、`kernel-12377-sdp1-netn3/run/`。netn3 复核文件为 `cmd-1.log`、`cmd-3.log`、`cmd-11.log`、`s142.log`、`returned.log` 及第 3 节点名的进程快照。相机段依据 `kernel-12377-s11p1-s11b` 轮与 `out/rca-2026-12-01/s11/s11-camera-pipeline-static.md` 的源代码核对。

## 9. 照片快速分析任务的打包修复

`mkjobs.py --rest` 处理按需服务时，现在保留 cloudphotod 和 mediaanalysisd 原厂后台任务字典中带 `NonRepeatingTask.FastPassTask` 的条目。23G90 的四项任务为初始下载、维护、场景分析和人脸分析。每项活动携带原厂的调度条件，维护与分析任务保留完成依赖。备份、定时上传和预热沿用此前的按需配置。

使用同一份 23G90 文件系统和暂存根，分别运行修改前后的作业生成器及 `package.py` 的缓存合并入口。两次均生成 556 个作业。对照发现只有这两个照片服务的 `LaunchEvents` 改变。修复前两份作业都缺少这四个活动，修复后四项内容均与原厂相同，并且独立 plist 与缓存内对应作业逐字段一致。[作业生成器](../../hackios-xnu-userland/userland/mkjobs.py)

回归测试覆盖两个照片服务的完成依赖、网络与设备配置条件、其它后台任务以及其它服务的裁剪。测试在修复前因初始下载声明丢失而失败，修复后作业生成器的 4 项测试全部成功。[生成器测试](../../hackios-xnu-userland/userland/test_mkjobs.py)

## 10. trio3 实机读取

从正在运行的系统路径读回 launchd 缓存，校验值与新根镜像中的文件相同。导入工具在 21:06 写出本次结果，一张测试图导入成功，失败数为零。此时调度器数据库的活动表中，按上述照片快速任务与初始下载任务名查询均为零，组表中有两项 mediaanalysisd 记录。可确认任务声明随镜像生效，尚未取得本次导入触发并完成人脸或场景分析的记录。

## 11. 2026-12-28 快速分析打包补齐、Jetsam 与日历通知核查

- **照片快速分析（`S11`）**：复核 23G90 全部 7 份声明 `NonRepeatingTask.FastPassTask` 的 `LaunchDaemons`。`com.apple.photosface.plist` 在 `V57` 因缺失 `NanoTimeKit/parmesan` 默认禁用；除 `cloudphotod` 与 `mediaanalysisd` 外，`com.apple.assetsd.plist` 另含 `com.apple.assetsd.PhotosSearchIndexing.fastpass`（`FeatureCodes: [105]`，依赖 `cloudphotod.initialdownload.fastpass`），对应 `PLAnalysisCoordinator` 上报的 105 号特性码。
- **快速分析打包修复**：已在 [mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py) 为 `com.apple.assetsd` 保留该 `FastPassTask`（继续裁剪周期性任务与 `RunAtLoad`/`KeepAlive`），并在 [test_mkjobs.py](../../hackios-xnu-userland/userland/test_mkjobs.py) 增加合成与 23G90 原版根盘双校验。
- **`dasd` 门控核查（`S11`）**：反汇编 `SetupAssistant`（`_BYSetupAssistantNeedsToRun` `0x1bacecc50` -> `_BYIsLaunchSentinelSet` `0x1baced3c4`）确认，`dasd` 的 `Requires Buddy Complete Policy` 通过检查信号量 `purplebuddy.sentinel` 判定完成，由 `init.c` 在拉起 `launchd` 前预创建；`tools/k90auto/jobs/com.apple.dasd.plist` 已保留 `PublishesEvents: com.apple.bg.system.task` 与完整 `LaunchEvents`。
- **Jetsam 限额核查（`S11`）**：对照 `com.apple.jetsamproperties.V57.plist` 与 41 项核心、照片及日历守护进程限额：`iconservicesagent` 非活跃硬上限已由 `#79-5` 调优，`mediaanalysisd`（`ActiveSoft=500 MB`、`InactiveHard=60 MB`）、`assetsd`（`400/22 MB`）、`cloudphotod`（`24 MB`）与 `dasd`（`18 MB`）均与原厂一致，待真机核查 `hw.mempath`、`/usr/libexec/jetsam_priority`、`kern.memorystatus.reaper_stats_*` 与照片快速分析完成率。
- **日历通知投递定位（`S15`）**：反汇编 23G90 `CalendarDaemon`（`-[CADServer _registerForNotifications]`，`0x229a69550`）与 `CalendarNotification` 确认，`com.apple.calaccessd` 启用了 `EnablePressuredExit` 且无 `RunAtLoad`，依赖 `LaunchEvents['com.apple.notifyd.matching']` 的 23 项事件拉起 `_EKAlarmEngine` 装填提醒定时器，再经 `UNUserNotificationCenter` 交由 `usernotificationsd` 与 `SpringBoard` 投递。
- **日历通知打包修复**：上述 23 项事件含 `com.apple.springboard.finishedstartup`、`com.apple.mobile.keybagd.first_unlock`、`SignificantTimeChangeNotification`、`com.apple.mobilecal.timezonechanged` 与 `_CalDatabaseChangedNotification`。此前 `mkjobs.py --rest` 裁剪了 `calaccessd` 全部 `notifyd.matching` 触发器，导致重启或空闲退出后无法自动唤醒装填提醒；现已在 `mkjobs.py` 为 `com.apple.calaccessd` 保留原厂 `com.apple.notifyd.matching` 并补齐回归测试。
