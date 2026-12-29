# 开机早期文件操作延迟与 App Store 安装排查（2026-12-30）

## 1. 结论

内核 `750a52cc` 和用户态 `653df0e` 已修正设置服务启动时的长时间等待。K90 使用无计时探针的内核和新服务，从主机启动命令到监听为 2.45～3.66 秒，核对条件见第 10 节。

早期两次启动中，`annibale-settingsd` 的相邻文件操作标记间隔达 15～29 秒。用户启用的 `idroid-anisetted`、`idroid-nacd`、`idroid-fairplayd` 直到开机约 85–100 秒才就绪。早期认证守护进程在本地 Anisette 端口监听起来前发送请求，`accountsd` 的 `renewCredentials` 被拒绝，随后 iCloud 要求重新登录。

在同版本 K90 的单线程追踪中，就绪前 97.03% 的已完成区间耗在 XNU 低优先级 I/O 限速等待。一次 `readlinkat` 在完成文件查询后仍阻塞 21.30 秒。见第 8 节及 [#102](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/102)。

已部署的缓解是 `AuthCompat 0.7.0-k90.2` 在开机窗口内等待本地服务就绪；自然重启后 `anisette HTTP ... failed` 计数为 0，设置服务启动延迟的实测见第 9 节。

## 2. 启动计时

诊断轮 `kernel-12377-g54abc2-diagboot2` 使用临时 `root.apfs` `a052f3ea…` 和 `CLOCK_MONOTONIC` 探针，记录开机毫秒数如下：

- 主入口 4414，进入设置加载 5906；`settings.plist` 读完 12699，`kern.bootargs` 读完 18354。
- 进入 `ann_jb_reconcile_boot` 33446；readlink 一步结束于 48865，`jb_store_status` 一步结束于 77434，函数返回 79596。
- `ann_jbd_boot_start` 前 84211，完成后 91624；`ann_settingsd_apply_all` 到 91644；绑定完成 93265。
- 同一轮 `idroid-anisetted` 到 00:50:07 才 START、00:50:09 READY；早期认证与商店守护进程此前已加载 AuthCompat。

这些探针覆盖的是 `readlink`、`fstatat`、`openat` 等普通文件调用及少量状态读取，`apply_all` 本身只耗时约 20 ms。把 `ann_jbd_boot_start` 提前到 `apply_all` 之前没有改变守护进程的实际就绪时间。

## 3. 早期计数器的范围

- UFS 原生路径：`kern.annibale.ufs_native_requests=1,083,079`、`ufs_native_errors=0`、`ufs_native_bytes=18,036,723,712`、`ufs_native_wait_us=6,625,438`（累计 6.6 秒）、`ufs_native_fallbacks=0`，与单次 15–29 秒的等待不符。
- APFS 写提交：`kern.apfs_wstats` 显示 13,375 次提交、0 failed、0 slow drains，最长 commit 231 ms、最长数据写等待 44 ms、持锁数据写等待最长 22 ms。
- root APFS 卷锁：`kern.apfs_stats` 显示 651,363 次锁获取累计等待 274 ms，最长等待 18 ms，最长持有约 3.5 ms；该统计选取 rootvnode 所在 APFS 卷，不能代表 `/private/var` 可写数据卷的锁等待。

## 4. AuthCompat 启动等待

`AuthCompat 0.7.0-k90.2` 对已启用的 `anisetted`/`nacd` 在开机 240 秒内遇到连接被拒时每 250 ms 重试，最长等待 150 秒；该等待只作用于本地服务端口，避免早期认证请求在服务启动前直接失败。`idroid-fairplayd` 资产转换期间按请求队列状态等待，不走该连接重试。

自然重启验证中，`akd`、`storekitd`、`itunesstored`、`appstored`、`identityservicesd` 等记录了 `local port 6969 not ready, waiting`；`anisetted` 就绪后请求继续完成，`anisette HTTP ... failed` 计数为 0。`accountsd` 在 01:20 之后的续签结果为 `res=0`。

## 5. App Store 下载与豆包启动失败

豆包 `com.bot.doubao` 在 00:06:29 通过 Configurator fallback 购买，00:06:35 开始 `AppInstallDownloadTask`，记录为 `dp=0 sinf=0 bytes=951155806`。`fairplayd.log` 对同一 item 只有 `QUEUE`，没有 `DL`/`READY`/`FAIL`，00:10:06 进程随重启重新启动，说明该次 FairPlay 明文转换没有完成。

豆包在 01:01:59 和 01:16:34 两次启动时，launchd 都在 `posix_spawn` 阶段失败：`Program specified by service is malformed`，`Grace.app/Grace` 返回 `0x55 - Bad executable (or shared library)`（errno 85）。`CrashReporter` 中没有豆包崩溃报告，应用代码没有执行；结合缺失的 FairPlay 完成记录，判断是未完成明文转换的包被安装，系统无法加载其中的 FairPlay 加密可执行文件。豆包随后已卸载，无法再检查安装包二进制。

QQ `com.tencent.mqq` 的下载对比验证了正常链路：01:21:25 开始 `AppInstallDownloadTask`（`dp=0 sinf=0 bytes=726891217`）；`fairplayd.log` 依次记录 01:21:26 `QUEUE`、01:22:45 `DL`、01:22:59 `READY ... bytes=402801467 plaintext_verified=1 passthrough=0 verified_hashes=24 ms=93494`；`installd` 在 01:23:10 记录 `FairPlay verified fallback name=QQ.app ...`。安装完成后 QQ 可正常打开。

App Store 界面在 QQ 下载期间长时间停在 loading，因为 FairPlay 后台准备 726 MB 原包耗时约 94 秒，界面没有对应进度；`READY` 之后应用才开始本地安装。该阶段不是下载失败。

抖音 `com.ss.iphone.ugc.Aweme` 再次确认了同一链路：01:32:10 开始购买，01:32:24 开始 `AppInstallDownloadTask`（`dp=0 sinf=0 bytes=1211472570`）；`fairplayd.log` 记录 01:32:24 `QUEUE`、01:33:41 `DL`、01:34:08 `READY ... bytes=719613885 plaintext_verified=1 passthrough=0 verified_hashes=30 ms=99153`；01:34:16 `installd` 验证 `Aweme.app`，随后完成安装并可正常打开。转圈约 2 分钟对应 FairPlay 下载 1.21 GB 原包与明文转换（99 秒），界面没有进度；转换完成后安装很快，所以显示可直接打开。QQ、抖音均在 FairPlay `READY` 后安装并可打开，进一步支持豆包失败与转换未完成时留下加密包有关。

## 6. 密码弹窗与 `[?]`

豆包在 01:19:09 的购买请求触发了 `authentication`，01:19:39 的 `auth.itunes.apple.com/auth/v1/native/fast` 返回 HTTP 429，随后 `FailPurchaseTask` 以 `AMSErrorDomain:100 Authentication Failed` 结束；这是短时重复认证触发的限流，和更早的 429 同类。

01:20:01 设置中 Apple 账户登录成功，01:20:23 App Store 发起 QQ 下载并在 01:20:24 弹出密码框；该弹窗显示 `输入 [?] 的密码。`。App Store 进程（PID 526）在本次开机启动时已存在，早于 01:20:01 的登录；判断是进程内账号显示名缓存为空，弹窗无法显示邮箱。密码输入后 01:21:18 记录 `AMSAuthenticateTask OK res=1`，随后购买、FairPlay 和安装均继续完成，`[?]` 未阻断认证。

## 7. 原始记录

原始计时、APFS/UFS 计数、FairPlay 与 App Store 日志摘录保存在本地 Git 忽略目录 `docs/progress/evidence/k90auto/early-boot-io-20261230/`；其中 `boot-trace-diagboot2.log` 是启动计时探针输出，`apfs-root-stats-0124.txt`、`apfs-ufs-counters-0124.txt` 是 01:24 左右读取的计数器，`fairplayd-doubao-qq.log`、`auth-compat-appstore.log`、`launchd-doubao.txt` 是下载与启动失败摘录。

## 8. 设置服务在系统调用返回前等待（2026-12-30）

K90 的内核基于 `efb690c3`，启动卷和辅助盘取自 v0.3.13，使用 `cpufreq_mhz=1800`。先看链接查询的调用体，再单独测量进入和退出 I/O 限速等待的时刻。两次临时诊断均只记录时间、编号和计数。每轮的单调时钟起点不同，用同一轮首次选中线程的时刻计算经过时间。

### 8.1 链接查询和卷锁

第一轮从进入 `sy_call` 量到返回，52 次 `readlink` 和 `readlinkat` 中最长一次 83.444 ms，含可写卷读写锁等待 56.170 ms 和互斥锁等待 27.228 ms。这 52 次包含监听后的其他线程。前 21 份快照中服务仅有一个线程，均处于不可中断等待，已完成 7 次链接查询，合计小于 584.115 ms。该轮数据卷 617,885 次取互斥锁，最长等待 602.144 ms。

### 8.2 限速位置与时间统计

XNU 12377 的 `bsd/dev/arm/systemcalls.c` 在 `sy_call` 退出并清除 `syscall_code` 后检查 `uu_lowpri_window`。`osfmk/vm/vm_fault.c` 在读入页面后还会独立请求限速。第二轮在 `bsd/miscfs/specfs/spec_vnops.c` 的 `throttle_lowpri_io` 内，按来源在 `thread_block` 前后采样。已完成区间互斥，阻塞时间取墙钟减可运行时间，排队时间取可运行时间减实际运行时间。宿主的 240 组原函数对照均保持原有返回值和休眠行为。

选择 `annibale-settingsd` 的首个匹配线程。42 份快照中没有丢失发布。第 39 份位于 `boot-apply` 和 `listening` 之前，已完成区间共 108.626551 秒，仍在等待的 171.651 ms 未计入。第 40 份已进入 `poll`，后续的空闲等待与启动分开计时。

| 第 39 份快照的区间 | 段数 | 总时长（ms） | 阻塞（ms） | 排队（ms） |
| --- | ---: | ---: | ---: | ---: |
| 调用之间 | 2,007 | 136.156 | 0.450 | 91.103 |
| 其他系统调用体 | 2,047 | 2,675.570 | 2,596.027 | 32.376 |
| 链接查询本体 | 9 | 100.125 | 99.164 | 0.551 |
| 系统调用返回前限速 | 49 | 104,010.036 | 103,699.080 | 310.539 |
| 缺页限速 | 1 | 1,704.664 | 1,704.644 | 0.010 |

系统调用返回和缺页合计阻塞 105.403724 秒。`readlinkat(473)` 一次返回前等待 21.295135 秒，已包含在表中。`getdirentries64(344)` 也出现了秒级等待。线程进入后台 I/O 第 2 档，实测限速周期为 85 ms。

[UFS 驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ufs_rw.inc)在该轮未处理 `DKIOCISSOLIDSTATE`。系统卷和数据卷的 `spec_open` 都记录 `isssd is (0)`。XNU 的 `throttle_init_throttle_period` 按介质类型选择周期，第 2 档对普通盘和固态盘分别为 85 ms 和 15 ms。限速队列中存在多个请求，单次线程等待可以跨越多个周期。

本地 `docs/progress/evidence/k90auto/audit-1230/` 中，第一轮为 `reuse-db30-dual-bootio-1800/assess/bootio.jsonl`，第二轮为 `reuse-db30-dual-bootwait-1800/assess/bootwait-complete.log` 和 `run/s053.log`。两份观测差异保存在 `io/readlink.patch` 与 `io/candidate.patch`。

## 9. 介质类型与进程类别的对照

上一轮观测内核增加 `DKIOCISSOLIDSTATE` 查询后，内存盘 `md0`、`md1` 仍报告 0，UFS 的系统卷和数据卷均报告 1。保留设置服务的 `Background` 类别，实测第 2 档周期由 85 降至 15 ms。随后固定同一内核，分别省略 `ProcessType` 和设为 `Interactive`。辅助盘 780 项中只改变该作业及启动缓存，565 个作业中只改一个键。

| 介质与类别 | 首次观测线程到监听（秒） | 主线程优先级 | 取样时限速阻塞（秒） | 返回前最长一次阻塞（秒） |
| --- | ---: | ---: | ---: | ---: |
| 未报告固态盘，Background | 110.029～110.129 | 4 | 105.404 | 21.295 |
| 固态盘，Background | 102.732～102.832 | 4 | 96.418 | 2.410 |
| 固态盘，省略 ProcessType | 103.574～103.674 | 4 | 97.775 | 2.357 |
| 固态盘，Interactive | ≤1.321 | 31 | 0 | 0 |

前三行的限速时间取监听前最后一份完整快照。第一轮的前 65 秒采样较疏，后三轮每 1.8 秒采样。固态盘 `Background` 的已完成返回等待从 49 次增至 186 次。各次启动工作量不同，单次等待缩短后总耗时仍受排队次数影响。

`Interactive` 轮的 `boot-apply`、`listening` 和内置应用检查均在首个调试命令之前完成。首次读数时主线程已进入 `poll(230)`，从选中该线程至这次 `poll` 开始经过 1.320723 秒，故给出上界。三个样本均未进入限速分支，表中 0 表示没有等待。开屏标记出现在本轮脚本启动约 55 秒时。136 秒观察期间设置服务进程号不变，Wi-Fi、无卡基带和蓝牙正常。

设置服务在开机阶段应用用户配置，随后由本地 UNIX 套接字接收控制应用请求。`launchd.plist(5)` 的 `Adaptive` 随 XPC 活动调整类别，现有套接字不提供这种活动。XNU `osfmk/kern/task_policy.c` 会将 `Background` 服务直接列入 `DARWIN_BG`，标准守护进程也有最低 I/O 限速档位。保留 XNU 的全局限速规则。

原始记录在第 8 节相同目录下的 `device-batch-05.json`。三轮分别见 `reuse-db30-dual-bootwait-ssd-1800/run/s053.log`、`reuse-db30-dual-settingsdefault-1800/run/s051.log`、`reuse-db30-dual-settingsinteractive-1800/run/s003.log` 和相应 `assess/bootwait-complete.log`。

## 10. 正式实现和复测

[UFS 设备查询](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ufs_rw.inc)报告内置固态盘。所有分区和 APFS 别名共享 `disk0` 的队列，掩码为 1。原先 `vfs_init_io_attributes` 查询最大写入块数时收到 `ENOTTY`，无法继续设置挂载属性。现从传输描述符取每段 256 KiB、每表 64 项的限制，按当前块大小换算块数，使用原生队列实际槽位数，经过 loader 邮箱时深度为 1。普通分区的只读限制保持不变。

[宿主回归](../../hackios-xnu-kernel/tools/tests/test-ufs-io-attributes.py)编译 XNU 的 `spec_init_bsdunit`、`throttle_init_throttle_period` 和 `vfs_init_io_attributes`，使用驱动实际的 `ufs_ioctl`。旧版在选择固态限速档位时失败。修订后 UFS 与 APFS 的 17 个脚本成功，真机两个内存盘仍为 `mask=0 isssd=0`，系统卷与数据卷均为 `mask=1 isssd=1`。

[启动任务](../../hackios-xnu-userland/userland/com.annibale.settingsd.plist)使用 `Interactive`。控制应用通过本地套接字等待服务应答，分类只作用于这个启动任务。内核全局 I/O 限速、其他系统任务和挂载锁均未调整。[等待循环](../../hackios-xnu-userland/userland/src/apps/annibale_settingsd_wait.inc)在没有待管任务时只等待套接字、`SIGTERM` 和 `SIGINT`，有待管任务或后台安装动作时保留原有的 250 ms 检查周期。

### 10.1 无探针启动

下列三轮固定双路缩放、亮度读数 844、`cpufreq_mhz=1800` 和 v0.3.13 启动卷，内核 SHA-256 均为 `f81072c435da6fbc09ead43ceed87b2ab16f537a33927e3ff116a65d6c82a0ec`。第一、二轮只改作业类别，第二、三轮只换设置服务二进制。计时取主机发出 `oem run` 后分次取回日志的前后界限，和第 9 节按服务线程首次事件计时的起点不同。

| 设置服务 | 监听开始（秒） | 开屏标记（秒） | APFS 提交 | 原生 I/O 错误及回退 |
| --- | ---: | ---: | ---: | ---: |
| Background，原循环 | 110.695～114.293 | 48.927～50.166 | 7,452 | 0 |
| Interactive，原循环 | 3.744～5.786 | 51.860～53.094 | 6,555 | 0 |
| Interactive，按需等待 | 2.452～3.656 | 50.551～51.765 | 7,351 | 0 |

三轮各有四项配置生效，均未跳过或报错。服务监听时间提前，开屏标记没有同步提前。各轮有不同的相机后台活动，控制中心手势开始时刻也有差异，帧率不能据此归因于等待循环。该组没有登录、购买或下载操作。

### 10.2 本地应答与唤醒

新旧等待循环均通过两次 `PING`。取相邻两个 15 秒窗口，原循环 CPU 时间 16.148 ms，新循环 11.359 ms。两轮都发生 119 次上下文切换、119 次中断唤醒和 833 次系统调用，未确认真机空载省电。宿主以同一入口、套接字和 2.125 秒窗口分别回放，无待管任务时定时到期由 8 次降至 0 次，有待管任务时均为 8 次。套接字请求和无客户端时的退出信号已通过[宿主测试](../../hackios-xnu-userland/tools/tests/test-annibale-settings.py)。

使用[辅助盘工具](../../tools/k90auto/package.py)和发布参数 `AX=''` 重建，读回 780 项，和 v0.3.13 相比仅有设置服务、其启动任务、启动缓存及 [G58 图形库](2026-12-30-air-graphics-exits.md)四项变化。缓存和独立作业均为 `Interactive`，设置服务与图形库均通过盘内提取验签。该盘 SHA-256 为 `d984f717d2424f6c504a65468a1af7ce54fdbb851b79269062070732bf5e7ea7`。

三轮记录在本地 `docs/progress/evidence/k90auto/audit-1230/` 下的 `reuse-db30-dual-wlan-ufs-1800/`、`reuse-db30-dual-wlan-interactive-1800/` 和 `reuse-db30-dual-wlan-wait-1800/`。统计见 `batch06-ufs-ui.json`、`batch07-wait-ui.json` 和 `batch07-ping.json`，宿主回放见 `io/idle.log`。
