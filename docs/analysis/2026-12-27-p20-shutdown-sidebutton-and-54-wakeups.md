# P20 关机与侧键链路、#54 熄屏唤醒收敛及 P9 第二阶段设计

适用 XNU 12377.121.6、iOS 26.6.2（23G90）与 REDMI K90（`annibale`），2026-12-27 源码审查与 Wave 3 第一批独立模块实现记录。

## 1. 结论

针对 `#40-8` / `#40-9`（P20）、`#54`（熄屏后台唤醒）、P9 第二阶段 RTC 定时唤醒及 `#120`（P3 iOS 内一键切回 Android），本批完成了全链路审计，并在 Wave 2 冻结期间以独立头文件与 ASan+UBSan 宿主测试先行落地核心协议与状态机，未改动任何 Wave 2 冻结文件。

- **P20 关机与侧键**：定位两处关机缺陷（用户态 `inject_sb26.c` 走 `kern.annibale.halt` 绕过 `reboot(RB_HALT)` 与 `vfs_unmountall()`；loader `LOADER_INTENT_POWEROFF` 在 `PSCI_SYSTEM_OFF` 失败后误落入 `reboot()` 且未配置 PMK8550 `pon_hlos` `PS_HOLD`），新增 [annibale_pon_poweroff.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pon_poweroff.h) 实现 Gen3 `PS_HOLD` 安全配置与关机策略选择。
- **#54 熄屏唤醒**：定位 [annibale_rest.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rest.c) 固定 250 ms 节拍向上取整导致的 4 倍唤醒与节拍持续后移，新增 [annibale_rest_hud.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rest_hud.h) 实现 1000/500/250 ms 分级锁相节拍器，并同步完成 23G90 LaunchDaemons 后台活动清点。
- **P9 第二阶段与 HUD 接口**：在 [annibale_pmk_rtc.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pmk_rtc.h) 实现 PMK8550 `rtc@6100` / `alarm@6200` 闹钟唤醒编程与零写归属门控；在 [annibale_rest_hud.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rest_hud.h) 落地与 `@hud-overlay` 约定的 32 字节无锁 seqlock 睡眠统计及 SS3 回退计时器。
- **#120 P3 一键切回 Android**：在 [annibale_pon_poweroff.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pon_poweroff.h) 实现独立于 `ANNFAST1` 的 `darwin_nvram` 第 5 块（`0x5000`）64 字节 CRC32 一次性启动目标编解码，避免在 iOS 中直接改写 GPT。

## 2. 侧键、硬件截屏与干净关机链路审计（#40-3、#40-8、#40-9、P20）

### 2.1 侧键与硬件截屏链路（#40-3、#40-9）

`v0.3.4` 起默认开启 `buttons=1`。[annibale_buttons.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_buttons.c) 读取 PMK8550 `pon_hlos`（`ppid 0x013`，通道 581，EE 0）与 PM8550 GPIO6（`ppid 0x18d`，通道 610，EE 0），由 `input26_service.c` 注册 `Annibale buttons`（Consumer Page `0x0c/0x01`，`Built-In=true`）并上报电源键 `0x30`、音量加 `0xe9`、音量减 `0xea`。`backboardd` 的 `BKButtonHIDEventProcessor` 按 `(SenderID, usagePage << 16 | usage)` 独立追踪每个按键状态。

23G90 `SpringBoard.framework`（`V57AP`，`home-button-type = 2`）按键分工已反汇编确认：单按侧边键由 `SBLockHardwareButton` 锁屏与亮屏；单键长按路由到 `SBSiriHardwareButtonInteraction`（关闭 Siri 时原生不弹关机滑块）；双击路由到 Wallet；同时按住侧边键与音量加/减触发 `SBSOSClawGestureObserver -> SOSManager -> sosd -> InCallService.app`（`telsos:`）显示滑动关机与紧急呼叫；同时短按侧边键与音量加（`SBClickGestureRecognizer` `maximumClickDownDuration = 0.35 s`）触发 `SSMainScreenSnapshotter -> __UIRenderDisplay -> _CARenderServerSnapshot -> ScreenshotServicesService.app`。

Wave 5 在 [annibale_buttons_irq.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_buttons_irq.inc) 中补齐两处边界防护：新增 `key_all_usable_armed()`，避免 `pon` 中断初始化失败而 `pin` 成功时 `key_wait()` 退化为 1000 ms 轮询；在外部干扰中断冷却结束后先清 `REG_INT_LATCHED` 再取消屏蔽 `KEY_INTID`，防止屏蔽期残留释放边沿在下次唤醒时误报短按。同步在 [anntouch.c](../../hackios-xnu-userland/userland/src/apps/anntouch.c) 增加 `chord NAME1 NAME2 [MS]` 组合键指令，便于真机自动验证 `lock + volup` 截屏与长按关机界面。

### 2.2 关机路径两处缺陷与修复（#40-8、P20）

| 位置 | 现状与缺陷 | Wave 5 根因修复 |
| --- | --- | --- |
| [inject_sb26.c](../../hackios-xnu-userland/userland/src/inject/inject_sb26.c) | 旧 `install_powerdown_hooks()` 拦截 SpringBoard 与 FrontBoard 关机选择器，经 `kern.annibale.halt` 直接 `halt_all_cpus(FALSE)`，跳过 `launchd` 服务退出与 `vfs_unmountall()` | 反汇编确认 23G90 `FBSystemService shutdownWithOptions:origin:` 三个异步关机任务均有界超时（`NotifyNearField` 1 s、CoreBluetooth 查询 1 s / 任务 10 s、NearbyInteraction 5 s，`waitForTasks` 取最大值）并调用 `_reboot3(RB_HALT)` 经 `launchd` 执行 `reboot(RB_HALT)` 与完整卸载；已移除 `inject_sb26.c` 关机钩子 |
| [loader_06_usb_entry.inc](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc) 与 [loader_poweroff_private.h](../../hackios-xnu-kernel/xnuloader/loader_poweroff_private.h) | `LOADER_INTENT_POWEROFF` 未配置 PMK8550 `pon_hlos` `PS_HOLD`（开机默认 `type 0, disabled`），且 `PSCI_SYSTEM_OFF` 返回错误后落入 `if (!usb_connected) reboot()`，把关机变成重启 | 接入 [annibale_pon_poweroff.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pon_poweroff.h)：插 USB 主机时停留在 Fastboot（`poweroff-usb`）；拔线时先验证 EE 0 与 `0x01/0x09` 并将 `PS_HOLD` 配成 `SHUTDOWN (4)` 并使能，再执行 `PSCI_SYSTEM_OFF` 或 `TZ_POWER_SPMI_DISABLE_BUS_SMC64`（`0xC2000902`，`param_id = 1`），失败时停机而不回退 `reboot()` |

独立模块 [annibale_pon_poweroff.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pon_poweroff.h) 按 Qualcomm Gen3 `qpnp-power-on` 时序实现 `annibale_pon_configure_ps_hold()`：强制要求 `owner == EE 0` 与 `type=0x01, subtype=0x09`（不满足时零写入），顺序执行 `CTL2[7]=0 -> 延时 100 us（>= 3 个 32.768 kHz 睡眠时钟周期）-> RMW CTL[3:0] 保留高 4 位 -> CTL2[7]=1 -> 双寄存器回读校验`，并由 `annibale_poweroff_plan()` 提供策略选择。

## 3. 熄屏后台唤醒审计与节拍收敛（#54）

### 3.1 内核熄屏节拍缺陷与分级锁相修复

[annibale_rest.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rest.c) 当前用固定 `BEAT_MS = 250u` 计算 `(now + rest + beat - 1) / beat * beat`，产生两项问题：

- 9 个周期 `>= 1000 ms` 的熄屏轮询循环（`adsp`、`buttons`、`cpufreq`、`mic`、`sensors`、`ufshc`、`annibale_threads` 2000 ms、`battery` 30000 ms）以及 500 ms 的 `modem`/`mhi_pcie` 循环错开启动后，仅对齐到 250 ms 网格，最坏每秒把整片芯片唤醒 4 次。
- 定时器晚醒哪怕 0.5 ms，`ceil_250(now + 1000 ms)` 会多跳 1 个 `250 ms` 槽位（`1000 -> 2250 -> 3500 -> 4750 ms`），使原本同相位的循环持续后移并拆散合并窗口。

[annibale_rest_hud.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rest_hud.h) 新增 `annibale_rest_beat_ms_for()` 与 `annibale_rest_grid_deadline()`：`off_ms >= 1000` 锁定 1000 ms 整秒网格，`500..999` 锁定 500 ms 网格（偶拍与整秒重合），`< 500` 保留 250 ms 网格；对 `rest >= beat` 锚定 `(now / beat) * beat + ceil_grid(rest, beat)`，仅当剩余等待小于 `rest - beat / 2` 时顺延一拍。100 拍含 0.5 ms 抖动的宿主模拟确认零相位偏移且全部 `>= 1000 ms` 循环严格收敛至整秒。

### 3.2 iOS 23G90 用户态后台活动清点

核查 [mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py) 与 23G90 `System/Library/LaunchDaemons/*.plist` 后结果如下：

| 服务 / 类别 | 现状 | 处理建议 |
| --- | --- | --- |
| `com.apple.spaceattributiond` | `com.apple.bg.system.task` 已由 `mkjobs.py` 剥离，仅剩 Mach IPC 按需拉起 | 无需额外改动，维持现行策略 |
| `com.apple.mobileassetd` | 保留 `com.apple.xpc.activity`（`auto-asset-scheduler` 间隔 14400 s 维护任务且允许电池运行；`health-report` 间隔 86400 s 仅插电）；Wave 2 `#61` 已消除其 `libimage4` 开机崩溃循环 | 待 Wave 2 实测观察其稳态唤醒频次，不盲目整进程禁用 |
| `--rest` 其余非 DENY 服务 | `mkjobs.py` 保留了 246 条重复或短周期 `com.apple.xpc.activity`，其中约 45 条为 `Delay=0` 的安装后/心跳活动，集中在无 Apple ID 或不支持硬件的后台服务（`akd`、`appleaccountd`、`biomesyncd`、`findmylocated`、`searchpartyd`、`ind`、`triald`、`siriknowledged`） | 优先由 `@sys-apfs` 或用户态侧按实机 `dasd` 日志分级收口无根凭据服务的 `xpc.activity` 调度，同时保留基础系统维护任务 |
| `dasd` 与 `MiniAppleKeyStore` | `reuse-pwr2/render-report.txt` 记录 `MiniAppleKeyStore: dasd[44] selector 0x8e not implemented (1 in, 0 out; 0 in, 4096 out)` | 已向 `@sys-apfs` 同步，核查是否影响 `dasd` 锁屏/熄屏策略判定 |

## 4. P9 第二阶段 RTC 唤醒与 HUD 睡眠接口

### 4.1 PSCI 1.1 约束与 Stage 2a / 2b 拆分

ARM PSCI 1.1 规定 `PSCI_SYSTEM_SUSPEND`（`0xC400000E`）要求除发起核之外的全部处理器核心（含 loader 占用的 Core 0 `0x00000`）均处于 `OFF` 状态，处于 `CPU_SUSPEND` 仍会返回 `DENIED`。据此将 P9 第二阶段拆为两步推进：

- **Stage 2a（定时整片休眠，兼容 loader Core 0 驻留）**：沿用已验证的 `PSCI_SS3_STATE_ID` 进入路径，通过 PMK8550 RTC 闹钟（`rtc@6100` `ppid 0x061`、`alarm@6200` `ppid 0x062`，经 SPMI0 共享中断 PDC pin 1 唤醒）设定定时唤醒点，在无需关闭 loader 调试核的前提下验证定时休眠与唤醒闭环。
- **Stage 2b（独立启动下的真 `PSCI_SYSTEM_SUSPEND`）**：仅在独立拔线启动且 loader Core 0 下电后启用，由单个最终核发起 `PSCI_SYSTEM_SUSPEND` 并以同一套 PMK8550 RTC 闹钟与电源键 PDC pin 1 作为唤醒源。

[annibale_pmk_rtc.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pmk_rtc.h) 依据 K90 设备树（`qcom,pmk8350-rtc`）、`annibale_ufs_rw.inc`（`0x061:0x48` 4 字节小端秒数）、`annibale_pon_log.inc`（`0x0621 RTC_ALARM`）及 Linux `drivers/rtc/rtc-pm8xxx.c`（`pmk8350_regs`）实现只读探测、跨秒翻转双读、定时闹钟设置与撤防：永不写 `0x061` 时间寄存器，非 EE 0 归属零写入拒绝，校验 `PERPH_TYPE == 0x06` 与 RTC 启用位，限制 `1..2592000 s` 且防 32 位溢出，并严格执行先禁用、清状态与锁存、写 `0x6240`、回读校验、开 IRQ 1、再启用并回读校验的顺序。

### 4.2 HUD 无锁睡眠统计接口

[annibale_rest_hud.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rest_hud.h) 同步实现与 `@hud-overlay` 锁定的 32 字节 `struct annibale_sleep_hud`（`size`、`sessions`、`last_dark_ms`、`last_slept_ms`、`last_aosd_entries`、`flags`、`total_slept_ms`）和无锁 seqlock 读路径。

默认 `ddr_sleep_mode=0` 时 AOP `aosd` 恒为 0 ms（见 [SoC 休眠分析 §10.14](2026-12-23-soc-sleep-standby.md#1014-内存进入低功耗超时引起的复位)），因此模块附带 `struct annibale_ss3_tracker` 在 `chip_may_sleep()` 与 `chip_woken()` 之间统计 APSS SS3 时长：亮屏结算优先采用 `aosd > 0`（置 `SRC_AOSD`），否则回退 SS3 时长（置 `SRC_SS3`），并过滤 `< 3000 ms` 短暂亮灭屏。

## 5. iOS 内一键切换回 Android 方案（#120 P3）

在 iOS 内直接改写 UFS LUN 0 / LUN 4 GPT 槽位属性需要处理主备表同步与高通 LK `ValidateSlotGuids` 相位约束，风险高且与 loader 已有切槽代码重复。更安全的方式是由 loader 独占 GPT 修改权，iOS 只写入一次性引导请求：

| `darwin_nvram` 偏移范围 | 用途 | 写入方 |
| --- | --- | --- |
| `[0x0000, 0x4000)` | Apple `IODTNVRAM` 双 8 KiB CHRP bank | XNU `IONVRAMController` |
| `[0x4000, 0x5000)` | loader 一次性 Fastboot 标记（`ANNFAST1`） | loader（S8 USB 移交保护） |
| `[0x5000, 0x6000)` | 一次性 OS 启动目标块（`ANNBNXT1`，64 字节含 IEEE 802.3 CRC32） | iOS 受控工具经内核写盘，loader 消费并清零 |
| `[0x1000000, ...)` | 持久内核日志与 panic 环（`NVRAM_KLOG_AT`） | XNU `loader_return.c` |

端到端流程如下：iOS 侧特权工具经受控内核接口将 `ANNIBALE_BOOT_NEXT_ANDROID` 编码写入块 5 并调用 `annibale_nvram_flush()`，随后发起原生 `reboot(0)`；重启回到 loader 后，在 `ui_boot_menu()` 之前解码块 5，先清零并刷盘（防止任何异常导致切槽死循环），再复用 [loader_06b_android_slot.inc](../../hackios-xnu-kernel/xnuloader/loader_06b_android_slot.inc) 已验证的 `slot_set_active_other()` 与 `reboot()` 切入 B 槽 Android。

## 6. 验证与待办

### 6.1 已完成验证

- ✅ 通过/已完成：`tools/run-host-tests.py rest-hud pmk-rtc pon-poweroff` 3/3 全部成功（[test-annibale-rest-hud.py](../../hackios-xnu-kernel/tools/tests/test-annibale-rest-hud.py)、[test-annibale-pmk-rtc.py](../../hackios-xnu-kernel/tools/tests/test-annibale-pmk-rtc.py)、[test-annibale-pon-poweroff.py](../../hackios-xnu-kernel/tools/tests/test-annibale-pon-poweroff.py)，均覆盖 C11 与 C++17 `-Wall -Wextra -Werror -Wshadow -Wconversion -Wpedantic -fsanitize=address,undefined -fno-sanitize-recover=all`）。
- ✅ 通过/已完成：三份头文件均通过 XNU 12377 arm64 `clang`（C11）与 IOKit `clang++`（`-mkernel`）静态编译检查。

### 6.2 Wave 2 解冻后待办

- 🔍 未验证/待确认：将 `annibale_rest_hud.h` 接入 `annibale_rest.{c,h}` 并更新 `test-annibale-chip-sleep.py`，供 `@hud-overlay` 消费 `annibale_soc_sleep_hud()`。
- ✅ 通过/已完成：Wave 5 已移除 `inject_sb26.c` 关机绕行钩子、将 `loader_poweroff_private.h` 接入 `loader_06_usb_entry.inc`、补齐 `annibale_buttons_irq.inc` 局部中断门控与冷却清锁存，并新增 `anntouch chord`；宿主 ASan+UBSan 测试（`test-loader-residency.py` 含 `--mutations`、`test-annibale-pon-poweroff.py`、`test-annibale-buttons-irq.py`、`test-sb26-shutdown-reboot.py`、`test-sb-native-uninstall.py`、`test-anntouch.py`）与跨目标编译检查全部成功。
- 🔍 未验证/待确认：Wave 5 真机验收 `anntouch chord lock volup 120`（`#40-3` 硬件截屏）、`anntouch chord lock volup 1600`（`#40-9` 组合键关机界面）、USB 环境下设置关机经 `launchd -> reboot(RB_HALT) -> vfs_unmountall() -> poweroff-usb` 以及拔线关机（`PSCI_SYSTEM_OFF` / `TZ_POWER_SPMI_DISABLE_BUS_SMC64`，需用户在场按键恢复）。
- 🔍 未验证/待确认：将 `annibale_pmk_rtc.h` 的只读探测接入开机诊断并验证 K90 `0x062` 的 SPMI EE 归属与 `PERPH_TYPE`，确认后再接通 P9 Stage 2a 定时唤醒。
- 🔍 未验证/待确认：将 `ANNIBALE_BOOT_NEXT_AT` 消费逻辑接入 loader，并提供受控 sysctl/helper 供 `@settings-app` 触发一键切回 Android；同步将本批两篇文档链接补充进 `docs/README.md`。
