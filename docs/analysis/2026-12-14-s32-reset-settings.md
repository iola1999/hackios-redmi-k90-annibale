# S32 还原所有设置后进度条停滞

跟踪：[GitHub #16](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/16)。

[GitHub #10](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10#issuecomment-7608078041) 报告 v0.2.8 在「还原所有设置」后显示苹果标志和进度条超过 20 分钟，重新部署后恢复。原反馈缺少停滞时的日志，无法确认是否已经重启，也无法判断 APFS 数据卷是否损坏。

## 1. 进度条出现在哪个阶段

2026-12-14 使用 `dsc.py`、`otool` 和系统 plist 核对 iOS 26.6.2（23G90）。还原服务可以在请求重启前显示进度条。下次定位先检查是否出现新一轮 loader 和 XNU 启动记录。

| 组件 | 静态检查结果 |
|---|---|
| `GeneralSettingsUI` | `Reset.plist` 将「还原所有设置」标为 `settingsErase`，整机抹除另用 `fullErase`。`PSGResetOrEraseListController` 的 `eraseSettings:` 回调在 `0x22203f830` 传入模式 3，随后调用 `_resetWithMode:andOptions:withSpecifier:`。 |
| `EmbeddedDataReset` | `GeneralSettingsUI` 在 `0x22203edc0` 和 `0x22203ee68` 分别调用 `initWithMode:options:reason:` 和 `resetWithRequest:completion:`。`com.apple.devicedataresetd.plist` 登记了 `com.apple.devicedatareset.DeviceDataResetService`。 |
| `DeviceDataResetXPCServiceWorker` | `0x10000882c` 有 `data reset mode allsettings reset` 日志。可按 `Reset with task: %@` 和 `reset task: %@ finished` 配对检查各任务。 |
| `devicedataresetd` | `0x100001164` 有 `Show progress UI` 日志。完成路径在 `0x100003d10` 比较模式，只有大于 3 才进入 `0x100003d3c` 分支。抹除函数在 `0x100003e10` 起处理模式 4、5、6。成功路径在 `0x10000298c` 记录 `No error, reboot`，随后调用 FrontBoard。 |

## 2. 移植端的启动条件

用本地 23G90 系统目录运行 [mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py) 的 `--rest`，`ALLOW` 取 `com.apple.dmd audio bluetooth`。生成目录中有 `com.apple.devicedataresetd.plist`，没有 `com.apple.mobile.obliteration.plist`。模式 3 的完成分支跳过整机抹除，当前没有依据修改这项过滤规则。故障机的服务启动和任务执行情况仍待确认。

[构建脚本](../../hackios-xnu-userland/userland/build.sh)把初始偏好写入 `var.skel` 清单，其中 [PurpleBuddy 模板](../../hackios-xnu-userland/userland/var/mobile/Library/Preferences/com.apple.purplebuddy.plist) 的 `SetupDone` 为真。[mount_writable](../../hackios-xnu-userland/userland/src/boot/init_mount.inc) 挂载数据卷后会补齐缺失的模板文件，保留已有文件。文件缺失和文件仍在但键值变化要分别检查。

## 3. 如何区分停滞位置

- 仍在原系统：核对还原服务、XPC worker、最后开始和完成的任务、有无错误回调，以及系统是否收到重启请求。默认日志可能缺少进程的 `os_log`，需先确认采集范围。
- 已进入新一轮启动：先看 `mounted the APFS data volume` 或挂载错误，再核对目录初始化、launchd 和 [SpringBoard 撤下启动画面](2026-12-01-rca-x3-backboardd-boot-wait.md)的进度。
- 原设备只收集已有记录。后续复现限于独立测试卷，验收条件见[系统待办 S32](../backlog/system.md#1-当前批次)。

## 4. 重启对照（2026-12-14）

K90 执行普通重启时曾停在卸载 `/dev` 的阶段。修正 APFS 设备引用管理后，[USB 临时载荷复测](2026-12-01-rca-p20-shutdown-restart.md#10-修复后复测2026-12-14)确认 loader 收到重启请求，下一轮能挂载原数据卷。本轮未执行「还原所有设置」，#16 当时是否进入这条重启路径仍待确认。

后续还要区分 FrontBoard 请求与普通 `reboot(0)`。[SpringBoard 注入库](../../hackios-xnu-userland/userland/src/inject/inject_sb26.c)替换了 `FBSystemService` 的两个 `shutdownWithOptions:` 相关方法，处理函数调用 `kern.annibale.halt`。实测记录到六个关机方法完成替换。还原时需核对实际调用的方法、重启参数以及是否出现 `halt requested by pid` 或 launchd 的 `Will be calling reboot(2)`。

## 5. 全链路反汇编定因（2026-12-27）

对 23G90 完整路径执行逐段反汇编与源码对照，范围覆盖 `GeneralSettingsUI`、`EmbeddedDataReset`、`devicedataresetd`、`DeviceDataResetXPCServiceWorker` 全部 35 项模式 3 任务、`FrontBoard`、`SpringBoard`、内核重启与 `xnuloader`，以及次轮启动的 `init_mount.inc` 偏好恢复。除历史上 `v0.2.8` 已存在并已修复的两处重启阻断外，本次新确认一处必然触发的无限 XPC 死锁与一处重启后启动偏好丢失缺口。

### 5.1 历史版本 v0.2.8 的两处已修复阻断

- 内核重启卸载停滞：v0.2.8 执行普通 `reboot(0)` 时，APFS 持有 `/dev/ufs_darwin` 的 `iocount` 导致 `vnode_drain("/dev")` 挂死。该缺陷已在 P20（`840f0631`）修复并通过 K90 复测。
- FrontBoard 重启被改走关机：旧版 `inject_sb26.c` 对 `FBSystemService` 的 `shutdownWithOptions:origin:` 与位掩码重载 `shutdownWithOptions:` 无条件触发 `kern.annibale.halt=1`，把重启请求转成 `halt_all_cpus(FALSE)`（`LOADER_INTENT_POWEROFF`）。Wave 2（`b5b64c4`）已恢复仅替换 `shutdownWithOptions:origin:` 并在 `isReboot` 或 `rebootType != 0` 时转发原实现。
- 原版重启路径核对：23G90 `devicedataresetd` 在模式 3 无错完成后（`0x1000029ac..0x1000029f4`）以 `rebootType=1`、`source=1` 调用 `FBSSystemService::shutdownWithOptions:`。`FrontBoard` 原实现（`0x1aa7aca0c..0x1aa7acf78`）先执行 `_performExitTasksForRelaunch:NO`（`0x1aa7af164`）与有限超时的 `FBAsynchronousShutdownTask::waitForTasks`（`0x1aa7c88b8`），再对重启分支传入 `RB_AUTOBOOT`（`0`）调用 `_reboot3(0)`（`0x1aa7acf68`），经内核 `GenericARMPE::haltRestart(kPERestartCPU)` 与 `LOADER_INTENT_RESTART` 回到 `xnuloader` 自动重启。

### 5.2 主根因：DDRTaskEraseWalletPasses 经 passd 与 seld 死锁

模式 3 必定执行的第 19 项任务 `DDRTaskEraseWalletPasses` 触发了无超时的跨进程同步死锁，导致 `devicedataresetd` 一直停在 `PUIProgressWindow` 进度条界面：

| 调用层级 | 镜像与地址 | 实测指令行为 |
|---|---|---|
| 1. 还原 worker | `DeviceDataResetXPCServiceWorker` `0x1000085d4` | 调用 `[[PKPassLibrary alloc] init] resetApplePayWithDiagnosticReason:@"Device Data Reset"]`，worker 侧无超时保护。 |
| 2. 钱包服务 | `passd` `0x100087558` -> `0x1005ec4e0` -> `0x1005e9608` | 校验 worker 携带的 `com.apple.cards.all-access` 后固定以 `x3=1` 进入清理分支，在 `0x1005e980c` 同步调用 `[[NFRemoteAdminManager sharedRemoteAdminManager] deleteAllWalletAppletsAndCleanupWithTSM]`。同函数后续 `noteAccountDeletionWithCompletion:`、`deleteAllFinHealthDataWithCompletion:`、`performPrimaryRegionRegistrationForce:completion:` 均传 `nil` 异步返回，不阻塞。 |
| 3. NearField 客户端 | `NearField.framework` `0x2254c1994` -> `0x2254c1a34` | 向 `com.apple.seld.tsmmanager` 建立 XPC 连接并发起无超时的 `synchronousRemoteObjectProxyWithErrorHandler:`，调用 `deleteAllWalletAppletsAndCleanupWithTSMWithCompletion:`（`0x2254c1a90`）。 |
| 4. `seld` 监听与排队 | `/usr/libexec/seld` `0x100011fcc`、`0x10001d900`、`0x100017f64` | `mkjobs.py` 已屏蔽 `nfcd` 与 `sepd`，但原先未屏蔽 `com.apple.seld`。缺少 `com.apple.nfcd.hwmanager` 时，`NearField` `NFHWManagerCore`（`0x2254b77b0`）的 XPC 查询走错误回调 `0x2254b8470`，对象偏移 `+0x50` 的 `_hwSupport` 保持初值 `0`（未知，与支持值 `2` 和无硬件值 `4` 均不同）。`seld` 在 `hardwareStateDidChange`（`0x100012024`）见 `getHwSupport != 4` 仍启动 `com.apple.seld.tsmmanager` 监听（`0x100012224`）；收到请求后以 `hardwareSupportCheck=1` 进入 `0x100017f64`，因 `w22 != 4` 且 `_apsInited == 0` 落入 `0x100018158..0x1000181d4`，将请求写入 `_delayedXPCRequests` 且永不回调 completion。 |

该死锁与此前 `fairplayd.H2`（G20）机制同源：依赖缺失专有硬件的守护进程仍持有 launchd Mach 服务接收权，使同步客户端永远等待而不触发连接失效。

### 5.3 模式 3 其余 34 项任务核查

逐项核对 `DeviceDataResetXPCServiceWorker` 的其余 34 项模式 3 任务与 K90 默认配置（`REST_ALLOW = com.apple.dmd audio bluetooth`）：

- 有限超时或纯本地操作：`DDRTaskTerminateAllRunningApplications`、`DDRTaskResetPairingDevices`（5 秒信号量）、`DDRTaskResetWallpaperToDefaults`（5 秒）、`DDRTaskRegenerateRapportSelfIdentity`（5 秒）、`DDRTaskResetNetworkServiceProxy`（`notify_post`）、`DDRTaskResetDeviceMagneticCover`（`SBHasSeenACaseLatchCoverOnce` 为假时直接跳过）、`DDRTaskClearWorldSensingData`（空实现）、`DDRTaskResetInternationalSettings`、各类本地文件删除与证书删除任务均无无限阻塞路径。
- 配置、管理与网络服务任务：`DDRTaskResetMCSettings`（`profiled` `0x100086474`）、`DDRTaskDisableScreenTime`（`ScreenTimeAgent` `0x100088e80` 写本地 CoreData）、`DDRTaskResetLockdownKeys`（`liblockdown` 单次连 `/var/run/lockdown.sock`，`com.apple.mobile.lockdown` 已随构建提供）、`DDRTaskClearPersonalHotspotSettings`（`misd`）、`DDRTaskResetWifiPickerPreference`（`wifid`）、`DDRTaskResetIDSState`（`IDSClearState`）及 `DDRTaskResetSystemConfiguration`（`configd`；次轮由 `com.annibale.wifi` 自动重配 `en0`）均未发现同类无超时死锁。
- 通信、定位、媒体与生物识别任务：`DDRTaskDisconnectPhoneCall`（`TUCallCenter`）、`DDRTaskDisableAirplaneMode`、`DDRTaskTurnOffCellNetworkRegistration`/`ClearCTNetworkSettings`/`ResetCommCenterSettings`（`CommCenter`）、`DDRTaskResetCoreLocationPermission`（`locationd`）、`DDRTaskResetBiometricIdentities`（`BiometricKit`，`TOUCHID=0` 时直接返回空，`TOUCHID=1` 走 `libBKDM1`）、`DDRTaskResetAVVolumeLimits`（`AVSystemController`）与 `DDRTaskRemovePairedAirplayDevices`（`airplayd`/`mediaremoted`）均无同类无限等待路径。

### 5.4 重启后启动偏好存活缺口

`DDRTaskRemoveAllPreferences`（`0x100005c78..0x100005e94`）保留 17 项排除列表中的 `com.apple.purplebuddy.plist`，但会删除 `/private/var/mobile/Library/Preferences/` 下其余所有 `.plist`，包括 `com.apple.coreanimation.plist`（`CAEnableMedina=False`）、`com.apple.frontboard.plist`（`FBLaunchWatchdogScale=20`）、`com.apple.migration.plist`（`LastSystemVersion=23G90`）与 `com.apple.springboard.plist`（`BKNoWatchdogs=true`、`FBLaunchWatchdogScale=20`）。

- `SpringBoard` 与 `cfprefsd` 在删文件之后、`_reboot3(0)` 之前仍在运行，且 `FBSystemService::_performExitTasksForRelaunch:NO`（`0x1aa7af19c`）显式调用 `[[NSUserDefaults standardUserDefaults] synchronize]`，会先将 `com.apple.springboard.plist` 重新写回磁盘且不再包含 `BKNoWatchdogs` 与 `FBLaunchWatchdogScale`。
- 23G90 `FrontBoard` 在 `0x1aa7b7d64`（`CFPreferencesGetAppBooleanValue(CFSTR("BKNoWatchdogs"), kCFPreferencesCurrentApplication)`）与 `0x1aa78e920`（`[[NSUserDefaults standardUserDefaults] doubleForKey:@"FBLaunchWatchdogScale"]`）均直接读取 `SpringBoard` 自身域 `com.apple.springboard`。
- 次轮启动时，旧版 `init_mount.inc` 对 `var.skel` 的全部 `f` 条目仅在 `lstat != 0` 时复制模板；文件若已在关机前被重建或停留于旧构建版本，对应启动偏好便无法恢复。

## 6. 根因修复与宿主验证（2026-12-27）

针对上述两项新确认的根因实施最小化原生对齐修复：

1. **屏蔽 `com.apple.seld`**：在 [mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py) 的 `DENY` 中新增 `'com.apple.seld'`（与已屏蔽的 `nfcd`/`sepd` 一致，全量 23G90 `LaunchDaemons`/`LaunchAngels` 无其他同名项），并补充 `com.apple.devicedataresetd` 与 `com.apple.passd` 禁止误屏蔽断言。去除 `com.apple.seld.tsmmanager` 接收端后，`NearField` 同步代理立即收到连接失效错误并返回，`passd` 与 `DDRTaskEraseWalletPasses` 正常结束。
2. **启动期刷新平台不变偏好**：在 [init_mount.inc](../../hackios-xnu-userland/userland/src/boot/init_mount.inc) 的 `mount_writable()` 中对 4 份不含用户设置项的平台不变偏好（`com.apple.coreanimation.plist`、`com.apple.frontboard.plist`、`com.apple.migration.plist`、`com.apple.purplebuddy.plist`）每次启动从启动镜像刷新，继续保持 `com.apple.springboard.plist`、`com.apple.keyboard.preferences.plist`、`com.apple.assistant.support.plist`、`com.apple.VideoProcessing.plist` 等用户可改文件仅在缺失时补建。
3. **仅按需恢复 `SpringBoard` 看门狗键**：在 [inject_sb26.c](../../hackios-xnu-userland/userland/src/inject/inject_sb26.c) 的 `install_sb26()` 构造阶段新增 `sb26_ensure_watchdog_preferences()`，仅在 `com.apple.springboard` 缺失 `BKNoWatchdogs` 或 `FBLaunchWatchdogScale` 时补写默认值并同步，键已存在时零写入，不触碰任何用户偏好。
4. **宿主测试覆盖**：扩展 [test_mkjobs.py](../../hackios-xnu-userland/userland/test_mkjobs.py) 验证 `com.apple.seld` 在空 `ALLOW` 与 K90 默认 `ALLOW` 下均被过滤而 `devicedataresetd`/`passd` 保留；新增 [test-s32-reset-settings.py](../../hackios-xnu-userland/tools/tests/test-s32-reset-settings.py) 在 ASan+UBSan 下提取生产 `mount_writable()` 与 `sb26_ensure_watchdog_preferences()` 验证全部分支并拒绝 8 项变异。
5. **回归与交叉语法检查**：`test_mkjobs.py`、`test-s32-reset-settings.py` 与 [test-sb26-shutdown-reboot.py](../../hackios-xnu-userland/tools/tests/test-sb26-shutdown-reboot.py) 全部通过，`inject_sb26.c` 与 `init.c` 通过 iPhoneOS `arm64e` `-Wall -Wextra -fsyntax-only` 检查。

## 7. 真机独立测试卷验收清单

真机复测仅在独立测试卷执行，不在日常个人 `darwin_var` 上直接运行：

- 开启 `OSLOG` 覆盖 `com.apple.devicedataresetd` 与 `com.apple.passd`，触发「设置 -> 通用 -> 传输或还原 iPhone -> 还原 -> 还原所有设置」。
- 核对日志确认 `DDRTaskEraseWalletPasses` 快速完成（不再卡死在 `seld`），全部模式 3 任务结束后出现 `No error, reboot` 并经 `FrontBoard` -> `_reboot3(0)` -> `xnuloader` 自动重启，日志中不出现 `halt requested by pid`。
- 核对次轮启动挂载 APFS 数据卷、顺利进入桌面、`com.apple.coreanimation.plist`/`frontboard`/`migration`/`purplebuddy`/`springboard` 关键启动键齐全，系统设置恢复默认，测试文件与已装应用数据保留，且能正常完成再次重启。
