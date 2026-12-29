# mobileactivationd 全局激活态伪装：上游对照与 K90 实现（2026-12-29）

本文回答爱思助手（i4Tools）显示设备未激活时能否伪装的问题，并核对 HakiOS、NX789J、iDroid 与 UniXNU 四家上游的做法，给出 K90（REDMI K90，iOS 26.6.2 / 23G90）选用的实现。结论来自 i4Tools 9.16.003 客户端二进制、23G90 `lockdownd`／`MobileActivation.framework`／`mobileactivationd` 反汇编、K90 loader 设备树源码与真机只读拉取；本轮未上机验证注入后的行为。

## 1. 结论

✅ 可以伪装，且实现点落在设备本地 `mobileactivationd` 返回的 `ActivationState`，不涉及 Apple 服务器。K90 选用与 NX789J、HakiOS 相同的进程注入路线：向 `mobileactivationd` 注入新库 `libannibale-mad.dylib`，替换 `-[DeviceType should_hactivate]` 与 `-[MobileActivationDaemon getActivationStateWithCompletionBlock:]`，使 `MobileActivation.framework` 的所有本地调用方收到 `Activated`。宿主构建与检查已通过，真机行为待验证。

## 2. 上游做法对照

| 项目与版本 | 做法 | 适用范围与判断 |
|---|---|---|
| [HakiOS `af2c289`](https://github.com/oosexgang/hakios-xnu-kernel/tree/af2c28996adea7dabcc63fe323a8170e1e8b9dd3) | `components/apple-id/src/inject_mad.c` 编译为 `libhakios-mad.dylib`，经 `root26-darwin.sh` 的 `/hakios/lib/libhakios-mad.dylib mobileactivationd` 注入。`__DATA,__interpose` 改写 `MGCopyAnswer` 的四个熔断键为开发融合值；iOS 27 键名被混淆后该路径失效，改用方法替换强制 `-[DeviceType should_hactivate]` 返回 YES；同时包装 `getActivationStateWithCompletionBlock:` 强制回传 `Activated`。 | 只影响 `mobileactivationd`。代码注释记录 iOS 27 下返回字符串曾让守护进程退出，改回字典后 SpringBoard 停在 Hello；当前 23G90 的原生返回已经是字典，直接返回同形字典即可。 |
| [NX789J `64426ec`](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/64426ec1a394995c97f447dc77f98b1e6725e902/userland/inject_store26.m) | `userland/inject_store26.m` PART 3B，只在 `mobileactivationd` 进程（`g_is_mad`）安装两个钩子：`-[DeviceType should_hactivate]` 返回 YES；包装 `-[MobileActivationDaemon getActivationStateWithCompletionBlock:]`，把字典的 `ActivationState` 改写为 `Activated`，字符串与空值另有兜底。 | 与 HakiOS 最终形态同路。注入库本体是一个覆盖多进程的 GPL 文件，K90 不复用其代码，只按行为重写独立小库。 |
| [iDroid `df841ae`](https://github.com/tiann/iDroid/tree/df841aed8d5eea3200906956355d4ab2bc97b94c) | `guest/daemon/Daemon/GuestAPI+SetupAssistant.swift` 写入 `com.apple.purplebuddy` 的 `SetupDone`、`SetupFinishedAllSteps`、`SetupVersion` 后重启 SpringBoard；`GuestServiceProfile.swift` 把 `mobileactivationd` 列入 never-disable。仓库未检索到 `ActivationState`、`mobileactivation` 或 `ShouldHactivate` 的处理。 | 只跳过设置助理，未改激活状态，无法让爱思助手显示已激活，不适用于本目标。 |
| [UniXNU `71222d6`](https://github.com/UniXNU/UniXNU/tree/71222d64edd2abc26488368adf49898a08c5b0ed) | `docs/guide/skip-setup.md` 与 `docs/guide/mobilegestalt.md`：OS profile 在设备树 `/chosen` 提供 `certificate-production-status=0`、`effective-production-status-ap=0`、`certificate-security-mode=1`、`effective-security-mode-sep=1`，让 `mobileactivationd` 走原生开发融合短路，不生成激活记录。 | 不注入代码，但要改 loader／设备树，并把开发融合身份暴露给所有读取 MobileGestalt 的进程，影响面大于只在 `mobileactivationd` 内的钩子。 |

## 3. K90 侧事实

### 3.1 爱思助手从哪里读到激活状态

本机 i4Tools 9.16.003 的设备信息键列表含 `ActivationState`，字符串表把 `Activated` 映射为已激活、`FactoryActivated` 映射为工厂激活，其余值显示未激活。其 `libimobiledevice.dylib` 同时包含 `mobileactivation_get_activation_state` 与 `GetActivationStateRequest`，指向 `com.apple.mobileactivationd`。两条查询都通向同一个守护进程。

23G90 的 `lockdownd` 处理 `GetValue("ActivationState")` 时进入 `sub_10002AC80`，函数体直接调用 `MAEGetActivationStateWithError(0)`。`MobileActivation.framework` 通过 XPC 连接 `com.apple.mobileactivationd`，读取守护进程 `-[MobileActivationDaemon getActivationStateWithCompletionBlock:]`（`0x100001d0c`）回传的字典。

### 3.2 当前为什么返回未激活

该 getter 从 DataArk 读取 `ActivationState` 键，值不是字符串时回退为 `Unactivated`。2026-12-29 真机只读拉取确认 `/private/var/mobile/Library/mad/data_ark.plist` 不存在（`K90M op=0x0005 status=2`）。因此守护进程此前一直给出 `Unactivated`，与爱思助手截图一致。

`mobileactivationd` 启动时经 `performMigration` 进入 `dealwith_activation`。它根据 `-[DeviceType should_hactivate]` 是否返回 YES 决定分支：

- 为 YES 时走 `Hactivation is enabled, short circuiting activation state to Activated`，把 `ActivationState` 设为 `Activated`、`BrickState` 设为 false，并跳过激活记录校验。
- 为 NO 时校验激活记录；K90 无 SEP，校验失败后进入 `handle_deactivate`，写入 `ActivationState = Unactivated`、`BrickState = true`（此前日志里的 `Failed to bump UIK: 0xe00002c7` 位于该路径）。因此单独预置 `data_ark.plist` 会被守护进程启动流程覆盖。

`-[DeviceType init]`（`0x1002bffa4`）读取设备树 `/chosen` 的四个整数：`certificate-production-status`、`effective-production-status-ap`、`certificate-security-mode`、`effective-security-mode-sep`。比较结果为 `(1,0,1,1)`（prod-fused demoted）或 `(0,0,1,1)`（dev-fused undemoted）时才会把 `should_hactivate` 置真。

K90 loader 的 `loader_05_layout_run_kernel.inc` 当前写入 `certificate-production-status=1`、`certificate-security-mode=1`、`effective-production-status-ap=1`、`effective-security-mode-ap=1`，没有 `effective-security-mode-sep`，两组条件都不满足，所以 `should_hactivate` 为假。

## 4. K90 选型与实现

选择 `mobileactivationd` 注入，不改 loader 设备树也不写入 DataArk。理由：HakiOS 与 NX789J 已在同一代 `mobileactivationd` 上验证这条路径；注入通过 K90 现有的 `kern.exec_inject`（`/etc/inject.conf`）完成，无需重建内核或 loader；设备融合状态的改动只发生在 `mobileactivationd` 内，其他进程的 MobileGestalt 回答保持原样。UniXNU 的设备树方案会改变全系统读取到的生产状态回答并需要改 loader，本轮不采用；DataArk 预置方案会被 `handle_deactivate` 覆盖，也不采用。

新增 `hackios-xnu-userland/userland/src/inject/inject_mad26.m`，由 `compile_targets.py` 的 `libannibale-mad.dylib` 目标编译并安装到 `/annibale/lib/libannibale-mad.dylib`。构造函数先检查 `getprogname()` 为 `mobileactivationd`，再替换两个方法：

- `-[DeviceType should_hactivate]` 直接返回 YES，让 `dealwith_activation` 走短路分支并维护 `ActivationState = Activated`、`BrickState = false`。
- `-[MobileActivationDaemon getActivationStateWithCompletionBlock:]` 直接以原方法同形的字典 `@{@"ActivationState": @"Activated"}` 调用 completion，使所有 `MobileActivation.framework` 调用方得到一致答案，不依赖 `dealwith_activation` 的调用时序。方法或类缺失时保留原实现并在 stderr 记录，不强行替换。

`userland/build.sh` 的默认 `INJECT` 增加 `/annibale/lib/libannibale-mad.dylib mobileactivationd`，并把 `libannibale-mad.dylib` 加入安装复制列表。`tools/k90auto/package.py` 同步增加 `MAD` 开关（默认 1）、`libannibale-mad.dylib` 编译目标、注入行和复制步骤，包 manifest 记录 `mad` 与 `mad_dylib_sha256`。新增 `hackios-xnu-userland/tools/tests/test-annibale-mad-injection.py`，经 `compile_targets.py` 实际编译目标并检查 arm64e 架构、Foundation 与 libobjc 链接、钩子类名／选择器／返回字符串，以及 `build.sh` 与 `package.py` 的注入和复制配置。

生效范围是所有通过 `MobileActivation.framework` 读取激活态的本地调用方：`lockdownd` 的 `ActivationState`、i4Tools 的激活状态、`libafc.dylib` 的 AFC 写入门控等都会放行。它不生成激活记录、设备证书或 Apple 账户身份，App Store 下载授权、iCloud、APNs、查找等依赖 Apple 服务器与真实身份的功能仍不可用。部分系统守护进程会因激活态变为 `Activated` 进入需要激活记录的路径，可能产生新的报错或重试，需真机回归确认。

## 5. 验证与待办

- ✅ 宿主构建：`python3 tools/tests/test-annibale-mad-injection.py` 通过；`compile_targets.py --target libannibale-mad.dylib` 产出 thin arm64e 的 ad-hoc 签名 dylib，链接 Foundation 与 libobjc，包含两处钩子选择器与 `ActivationState`／`Activated` 字符串。
- ✅ 注入与打包：2026-12-29 的 `cycle.py` 轮次 `kernel-12377-madact1-usb-madusb1` 日志确认插入清单含 `libannibale-mad.dylib mobileactivationd`，且 `mobileactivationd` 输出 `annibale-mad: hooked -[DeviceType should_hactivate]`、`hooked -[MobileActivationDaemon getActivationStateWithCompletionBlock:]` 与 `hooks=2/2`（`run/s007.log`、`run/s033.log`）。该轮经 `oem run` 上传，loader 因 `usb_run_requested=1` 跳过 standalone 原生 USB handoff，主机仍看到 `xnuloader` Fastboot。
- ✅ 原生 USB：同一份 `root.apfs` 与已注入 USB kext 的内核打包为 standalone 镜像后，经 LK `fastboot boot` 临时引导（未刷写 `boot_a`），76.2 秒时 Mac 端 `usbmux` 出现 `ProductID=0x12a8`，K90M sidechannel 返回 `board=annibale`、`osversion=23G90`、`annibale_usb=1`；约 205 秒时仍在线，`SpringBoard` PID 30 与 `mobileactivationd` PID 146 存活，无 `panic`、`submissions closed` 或 `AnnibaleGPU client refused`。设备留在 iOS 桌面运行态。
- 🔍 激活结果待用户通过 i4Tools 确认：启动后的最近 256 KiB 日志窗口未覆盖开机期，未在日志中读到 `ActivationState = Activated` 文本；`lockdownd` 的 `GetValue ActivationState` 返回值和 i4Tools 激活状态显示尚未独立取回，AFC 写入门控放行与相关 Apple 守护进程的回归也待后续验证。
