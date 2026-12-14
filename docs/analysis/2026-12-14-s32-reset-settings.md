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
