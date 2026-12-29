# 开机早期文件操作延迟与 App Store 安装排查（2026-12-30）

## 1. 结论

自然启动后，`annibale-settingsd` 在启动最初约 90 秒内的普通文件操作出现 15–29 秒等待，导致用户启用的 `idroid-anisetted`、`idroid-nacd`、`idroid-fairplayd` 直到开机约 85–100 秒才就绪；早期认证守护进程在本地 Anisette 端口监听起来前发送请求，`accountsd` 的 `renewCredentials` 被拒绝，随后 iCloud 要求重新登录。

计时与计数器排除了 UFS 硬件等待和 APFS 提交慢；可写数据卷锁等待、启动期调度饥饿和 VFS 锁仍未区分。根因与后续采样计划登记在 [issue #102](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/102)。

已部署的缓解是 `AuthCompat 0.7.0-k90.2` 在开机窗口内等待本地服务就绪；自然重启后 `anisette HTTP ... failed` 计数为 0，但守护进程启动仍晚，延迟根因继续由 issue #102 跟踪。

## 2. 启动计时

诊断轮 `kernel-12377-g54abc2-diagboot2` 使用临时 `root.apfs` `a052f3ea…` 和 `CLOCK_MONOTONIC` 探针，记录开机毫秒数如下：

- 主入口 4414，进入设置加载 5906；`settings.plist` 读完 12699，`kern.bootargs` 读完 18354。
- 进入 `ann_jb_reconcile_boot` 33446；readlink 一步结束于 48865，`jb_store_status` 一步结束于 77434，函数返回 79596。
- `ann_jbd_boot_start` 前 84211，完成后 91624；`ann_settingsd_apply_all` 到 91644；绑定完成 93265。
- 同一轮 `idroid-anisetted` 到 00:50:07 才 START、00:50:09 READY；早期认证与商店守护进程此前已加载 AuthCompat。

这些探针覆盖的是 `readlink`、`fstatat`、`openat` 等普通文件调用及少量状态读取，`apply_all` 本身只耗时约 20 ms。把 `ann_jbd_boot_start` 提前到 `apply_all` 之前没有改变守护进程的实际就绪时间。

## 3. 已排除与待验证

- UFS 原生路径：`kern.annibale.ufs_native_requests=1,083,079`、`ufs_native_errors=0`、`ufs_native_bytes=18,036,723,712`、`ufs_native_wait_us=6,625,438`（累计 6.6 秒）、`ufs_native_fallbacks=0`，与单次 15–29 秒的等待不符。
- APFS 写提交：`kern.apfs_wstats` 显示 13,375 次提交、0 failed、0 slow drains，最长 commit 231 ms、最长数据写等待 44 ms、持锁数据写等待最长 22 ms。
- root APFS 卷锁：`kern.apfs_stats` 显示 651,363 次锁获取累计等待 274 ms，最长等待 18 ms，最长持有约 3.5 ms；该统计选取 rootvnode 所在 APFS 卷，不能代表 `/private/var` 可写数据卷的锁等待。

待验证方向是可写数据卷的排他锁或 VFS 锁等待，以及 `annibale-settingsd`（launchd `Background`、单线程）在启动高峰中的 CPU 调度饥饿。下一次诊断启动会在探针处于等待时对 PID 44 做内核线程转储或采样，并补充可写数据卷的锁统计，以确定具体阻塞栈。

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

## 7. 证据位置

原始计时、APFS/UFS 计数、FairPlay 与 App Store 日志摘录保存在本地 Git 忽略目录 `docs/progress/evidence/k90auto/early-boot-io-20261230/`；其中 `boot-trace-diagboot2.log` 是启动计时探针输出，`apfs-root-stats-0124.txt`、`apfs-ufs-counters-0124.txt` 是 01:24 左右读取的计数器，`fairplayd-doubao-qq.log`、`auth-compat-appstore.log`、`launchd-doubao.txt` 是下载与启动失败摘录。
