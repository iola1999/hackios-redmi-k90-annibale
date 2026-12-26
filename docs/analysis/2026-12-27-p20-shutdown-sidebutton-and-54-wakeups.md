# P20 关机与侧键链路、#54 熄屏唤醒收敛及 P9 第二阶段设计

适用 XNU 12377.121.6、iOS 26.6.2（23G90）与 REDMI K90（`annibale`），2026-12-27 源码审查与 Wave 3 第一批独立模块实现记录。

## 1. 结论

针对 `#40-8` / `#40-9`（P20）、`#54`（熄屏后台唤醒）、P9 第二阶段 RTC 定时唤醒及 `#120`（P3 iOS 内一键切回 Android），本批完成了全链路审计，并在 Wave 2 冻结期间以独立头文件与 ASan+UBSan 宿主测试先行落地核心协议与状态机，未改动任何 Wave 2 冻结文件。

- **P20 关机与侧键**：定位两处关机缺陷（用户态 `inject_sb26.c` 走 `kern.annibale.halt` 绕过 `reboot(RB_HALT)` 与 `vfs_unmountall()`；loader `LOADER_INTENT_POWEROFF` 在 `PSCI_SYSTEM_OFF` 失败后误落入 `reboot()` 且未配置 PMK8550 `pon_hlos` `PS_HOLD`），新增 [annibale_pon_poweroff.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pon_poweroff.h) 实现 Gen3 `PS_HOLD` 安全配置与关机策略选择。
- **#54 熄屏唤醒**：定位 [annibale_rest.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rest.c) 固定 250 ms 节拍向上取整导致的 4 倍唤醒与节拍持续后移，新增 [annibale_rest_hud.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rest_hud.h) 实现 1000/500/250 ms 分级锁相节拍器，并同步完成 23G90 LaunchDaemons 后台活动清点。
- **P9 第二阶段与 HUD 接口**：在 [annibale_pmk_rtc.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pmk_rtc.h) 实现 PMK8550 `rtc@6100` / `alarm@6200` 闹钟唤醒编程与零写归属门控；在 [annibale_rest_hud.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rest_hud.h) 落地与 `@hud-overlay` 约定的 32 字节无锁 seqlock 睡眠统计及 SS3 回退计时器。
- **#120 P3 一键切回 Android**：在 [annibale_pon_poweroff.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pon_poweroff.h) 实现独立于 `ANNFAST1` 的 `darwin_nvram` 第 5 块（`0x5000`）64 字节 CRC32 一次性启动目标编解码，避免在 iOS 中直接改写 GPT。

## 2. 侧键与干净关机链路审计（#40-8、#40-9、P20）

### 2.1 侧键链路（#40-9）

`v0.3.4` 起默认开启 `buttons=1`。[annibale_buttons.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_buttons.c) 读取 PMK8550 `pon_hlos`（`ppid 0x013`）与 PM8550 GPIO6（`ppid 0x18d`），由 `input26_service.c` 注册 `Annibale buttons`（Consumer Page `0x0c/0x01`，`Built-In=true`）并上报电源键 `0x30`、音量加 `0xe9`、音量减 `0xea`。

此前 `c6f00d46` 引入 SPMI 中断迁移后，64 次外部 SPMI0 EE0 中断会永久拉低 `key_trusted` 导致按键失灵（`#41-4b`），该缺陷已在 Wave 2 `annibale_buttons_irq.inc` 中修复。另外，Face ID 机型（`V57`）默认长按单侧键唤起 Siri，滑动关机界面对应「电源键 + 音量加」组合键，驱动当前已支持独立多键状态上报。

### 2.2 关机路径两处缺陷（#40-8、P20）

| 位置 | 现状与缺陷 | 根因修正方向 |
| --- | --- | --- |
| [inject_sb26.c](../../hackios-xnu-userland/userland/src/inject/inject_sb26.c) 与 `annibale_threads.c` | `sb26_trigger_poweroff` 拦截 SpringBoard 关机后调用 `sysctl("kern.annibale.halt")`，内核直接执行 `halt_all_cpus(FALSE)`，跳过了 `launchd` 服务退出与 `vfs_unmountall()`（仅调用 `apfs_data_flush()`）。该绕行写于 11 月 6 日，早于 `840f0631` 修复 `/dev` 卸载卡死（见 [P20 根因分析](2026-12-01-rca-p20-shutdown-restart.md)） | Wave 2 解冻后验证 `launchd` 对 `reboot(RB_HALT)` 的完整关闭路径，通过后收敛至原生 `RB_HALT` 卸载流程 |
| [loader_06_usb_entry.inc](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc) | `LOADER_INTENT_POWEROFF` 仅尝试 `PSCI_SYSTEM_OFF`（`0x84000008`），失败时直接落入 `if (!usb_connected) reboot()`，导致关机变成重启。K90 实机开机日志显示 `pon_hlos`（`type 0x01, subtype 0x09`）启动时 `PS_HOLD` 为 `type 0 (UNKNOWN), disabled`，而 `PSCI_SYSTEM_RESET` 触发 `PS_HOLD@RESET type HARD_RESET` | 先用 `PSCI_FEATURES(PSCI_SYSTEM_OFF)` 探测固件支持度；不接 USB 时按 `PSCI_SYSTEM_OFF -> 已验证 PON SHUTDOWN + TZ_POWER_SPMI_DISABLE_BUS (0x02000902) -> 停机不重启` 执行，接 USB 时保持 Fastboot 空闲态 |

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
- 🔍 未验证/待确认：在 `psci_smp.c` / `loader_06_usb_entry.inc` 增加 `PSCI_FEATURES(PSCI_SYSTEM_OFF)` 只读探测，真机核实 K90 固件对 `PSCI_SYSTEM_OFF` 与 `pon_hlos` EE 0 写权限的实测值；真机关机验收留待用户在场执行。
- 🔍 未验证/待确认：将 `annibale_pmk_rtc.h` 的只读探测接入开机诊断并验证 K90 `0x062` 的 SPMI EE 归属与 `PERPH_TYPE`，确认后再接通 P9 Stage 2a 定时唤醒。
- 🔍 未验证/待确认：将 `ANNIBALE_BOOT_NEXT_AT` 消费逻辑接入 loader，并提供受控 sysctl/helper 供 `@settings-app` 触发一键切回 Android；同步将本批两篇文档链接补充进 `docs/README.md`。
