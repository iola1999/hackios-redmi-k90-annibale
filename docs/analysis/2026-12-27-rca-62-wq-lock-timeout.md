# #62 265 秒 workqueue 锁超时根因分析与加固方案

适用 XNU 12377.121.6、iOS 26.6.2（23G90）与 REDMI K90（`annibale`），2026-12-27 基于实机 panic 日志与内核源码核对整理。

## 1. 结论

`p33-live-1226/preboot-panic.log` 中的 265 秒 `wq_lock` 超时来自早先的 Touch ID 试验轮次 `touchid1-fp-stage1`（内核 `60ccfc0990`），与 P33 拔线 246 秒无 panic 复位属于两次独立事件。

核拓扑与中断路由核对排除了 `e6958d70` 集群 0 SPI 路由直接打到持锁核 CPU 1 的猜想。`e6958d70` 将全部 SPI 与 Wi-Fi LPI 路由至 `CPU 0`（集群 0，`0x500`），而 `wq_lock` 持有者位于 `CPU 1`（集群 1 大核，`0x10000`）。

事故前 1.2 秒内集中发生四项事件：MPSS 致命崩溃、约 600 毫秒内 431 条 `annibale-bb` 刷屏日志、`tl: park 0x3a` 停泊 `CPU 0` 与 `CPU 2`，以及集群 1 升频至 4320 MHz。`workq_lock_spin()` 使用允许中断且超时仅 125 毫秒（`LockTimeOut >> 1`）的 `lck_ticket_lock`，叠加 `console_write()` 逐字节关中断抢占 `loader_log_lock`，构成了高竞争放大条件。

## 2. 日志出处与故障现场

`kernel-12377-p33b-live1/RESULTS.md` 与 `kernel-12377-touchid1-fp-stage1/manifest.json` 确认，`p33-live-1226/preboot-panic.log` 保留的是 `touchid1-fp-stage1` 写入 `darwin_nvram` 的 panic 记录。

| 字段 | 实测值 |
| --- | --- |
| 来源轮次与内核 | `touchid1-fp-stage1`，构建 `60ccfc0990`（`v0.3.0-51-gf7cbf2d8-dirty`） |
| 启动参数 | `debug=0x10e bootcpu=5 cpumask=0x3f touch_lat=1` |
| 触发时刻与核 | 开机 `265.028 s`，等待核 `CPU 4`（集群 0，`0x300`） |
| 计时器差值 | `start=6357675920`，`now=6360676440`，差 `3,000,520` ticks（`125.02 ms`） |
| 票号与持有者 | `cticket=0x33`，`nticket=0x35`，等待票号 `0x34`，持有者线程位于 `CPU 1` |

`CPU 4` 的 8 帧调用栈如下：`thread_call_thread -> thread_call_invoke -> filt_timerexpire -> kqueue_threadreq_initiate -> workq_kern_threadreq_initiate -> lck_ticket_contended -> hw_lck_ticket_contended -> hw_spin_should_keep_spinning -> lck_ticket_timeout_panic`。

## 3. 核拓扑与 e6958d70 中断路由核对

结合 `p33-live-1226/initial.log` 与 `preboot-panic.log` 中的 `tl: park 0x3a` 掩码（开启 `{1, 3, 4, 5}`），`bootcpu=5 cpumask=0x3f` 下的逻辑核映射如下：

| 逻辑核 | MPIDR | 集群角色 | 事故时状态 |
| --- | --- | --- | --- |
| CPU 0 | `0x500` | 集群 0（中核，默认 SPI 与 Wi-Fi LPI 目标核） | `263.95 s` 被 `tl: park 0x3a` 停泊 |
| CPU 1 | `0x10000` | 集群 1（大核） | 持有 `wq_lock` 超过 125.02 ms |
| CPU 2 | `0x400` | 集群 0（中核） | `263.95 s` 被 `tl: park 0x3a` 停泊 |
| CPU 3 | `0x10100` | 集群 1（大核） | 保持在线 |
| CPU 4 | `0x300` | 集群 0（中核） | 等待 `wq_lock` 触发 panic |
| CPU 5 | `0x200` | 集群 0（启动核） | 保持在线 |

在 [gic_v3_irq.c](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/gic_v3_irq.c) 中，`e6958d70` 的 `gic_spi_default_route()` 将 `gic_v3_spi_attach()` 注册的所有 SPI 路由至首个在线集群 0 核（`CPU 0`），`annibale_lx.c` 也将 Wi-Fi ITS LPI 路由至 `CPU 0`。因此集群 0 SPI 路由不会直接落到 `CPU 1`。需要留意的副作用是 `tl: park 0x3a` 在基带崩溃后停泊了唯一的 SPI/LPI 承载核 `CPU 0`，外设中断与内核日志输出随即集中挤占在线核。

## 4. 事发时间线与放大机制

`preboot-panic.log` 在崩溃前 1.44 秒记录了完整事件序列：

| 时刻（秒） | 事件 |
| --- | --- |
| `263.59` | 执行 `annsh 16 start /annibale/bin/fptool status` |
| `263.80` | MPSS 触发致命崩溃：`sys_m_smsm_mpss.c:284:err fatal notification received from TZ` |
| `263.80..264.76` | `qrtr` 输出 60 条下线记录，`annibale-bb` 输出 130 条 `before the stop:` 及 431 条 `ctl ch 1 msg 0x22 ... slot -1`（约 600 ms 内） |
| `263.95` | `tl: park 0x3a` 唤醒集群 1（`CPU 1`、`CPU 3`）并停泊 `CPU 0`、`CPU 2` |
| `264.461` | 集群 1 升频至 OPP 15（`4320 MHz`） |
| `264.903` | `CPU 1` 取得 `wq->wq_lock` 并在随后 125.02 ms 内未释放 |
| `265.028` | `CPU 4` 在 `lck_ticket_timeout_panic` 触发内核 panic |

源码核对确认了三处放大机制：

- **锁类型与超时窗口减半**：`pthread_workqueue.c` 中 `workq_lock_spin()` 调用 `lck_ticket_lock(&wq->wq_lock)`，仅关闭抢占而保持中断开启，且 `TLockTimeOut = 3,000,000` ticks（`125 ms`，为 250 ms `LockTimeOut` 的一半）。持锁期间若在集群 1 上遭遇外层中断、跨核 `SIGPxcall`、内层自旋锁（`thread_lock`/`pset_lock`/`thread_call_lock`）等待或 TZ/QHEE 停顿超过 125 ms，都会先于 250 ms 内层锁超时触发 `wq_lock` panic。
- **控制台逐字节关中断锁竞争**：`48-osfmk%console%serial_console.c.patch` 在 `console_write()` 中对字符串逐字节调用 [loader_return.c](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c) 的 `loader_log_putc()`，每次写入均执行 `DAIFSet IRQF|FIQF` 与 `loader_log_lock` 原子自旋。上述 600 ms 内 431 条 `annibale-bb` 日志（约 60 字节/条）产生约 25,000 次关中断锁周期。
- **基带崩溃后无节流日志风暴**：[AnnibaleBaseband.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp) 在 `bb_trace_lines < BB_TRACE_BUDGET` 范围内为每条被拒控制包调用 `IOLog("annibale-bb: ctl ch %u msg 0x%x ...")`，MPSS 异常后宿主侧重传瞬间放大内核日志写入压力。

## 5. 已落地的诊断与后续加固

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| Wave 2 补丁 `114-osfmk%kern%lock_ticket.c.patch` | ✅ 通过/已完成 | 在 `lck_ticket_timeout_panic` 中调用 `annibale_stuck_cpu_dump("lck_ticket_timeout", 1u << lsti->owner_cpu, true)`，复现时打印持锁核 PC/LR/CPSR、上下文、`poke` IRQ 增量及线程信息 |
| `console_write()` 改为单次持锁 `loader_log_write()` | ✅ 通过/已完成 | `5711ac76` 已合入 `loader_return.c` 与 `48-osfmk%console%serial_console.c.patch`；W13 补充 TTAS 退避与 `loader_log_line_sync()` 清缓存前恢复 `DAIF` |
| `lck_ticket_timeout` 与 `hw_spin_timeout` 启用 `poke=true` | ✅ 通过/已完成 | W13 更新 `114-osfmk%kern%lock_ticket.c.patch` 并新增 `115-osfmk%kern%locks.c.patch`，同步在 `psci_smp.c` 记录 `poke=%d` 增量 |
| 基带异常后 `slot -1` 日志节流 | ✅ 通过/已完成 | `34c85ad7` 已在 [AnnibaleBaseband.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp) 为单次异常的 `slot < 0` 回复设置 16 条上限并累计抑制计数 |

## 6. v0.3.6 的 PMIC 复位历史与日志保留

[#62 新评论](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/62#issuecomment-8118235251)报告单卡设备重启后的 7 份日志。按评论列出的顺序，`boot -8` 为 `HARD_RESET`，`warm-count` 为 0。`boot -7` 到 `-5` 及 `-3` 到 `-1` 各有三条 `PS_HOLD WARM_RESET`，计数依次为 1、2、3。`boot -4` 和 `this boot` 均为 `PS_HOLD HARD_RESET`，计数回到 0。所列记录均为 `fault none`。

v0.3.6 的 [PMIC 解码器](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pon_log.inc)按 `PON_SUCCESS` 分段，最近一次成功上电标为 `this boot`，`warm-count` 直接读取 PMIC 事件 `0x08` 的两字节计数。环形历史可能在不同日志中重复，最早一段也可能已被覆盖。`PS_HOLD` 说明复位触发途径，记录缺少发起进程、墙钟时间和对应的崩溃编号，无法推出每次崩溃都自动重启 4 次。`fault none` 仅说明该段未解出故障标志，缺少同时段的温度和供电读数，仍无法排除过热或电压异常。

评论中的 15 条 `slot -1` 来自本次启动。内核 `dc35de99` 的 [基带桥](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp) 对此类控制消息最多输出 16 条明细，基带桥重置时重新计数，另受总日志预算限制。这 15 条不能用于估计上次复位前的失败次数，也无法关联到 §2 的旧锁超时。

复位后若系统已挂载数据卷，先只读核对 `/private/var/db/panic.log` 的报告头、开机时长和 panic 原因。用户态 `677a3464` 的 [`keep_panic_log()`](../../hackios-xnu-userland/userland/src/boot/init_mount.inc) 在读到待归档记录时覆盖该文件，完整写入并 `fsync` 成功后才标记归档。无新记录时，文件可能仍来自更早的启动。

v0.3.6 的[诊断导出](../../hackios-xnu-userland/userland/src/apps/annibale_diag_export.c)的 `[panic_log]` 最多保留文件末尾 12 KiB，截断时可能缺报告头。若尚未归档，且 UFS 已就绪、`darwin_nvram` 可用，可通过 [`kern.annibale.panic_log`](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_nvram.inc) 只读取得通过头部和正文 CRC 校验的文本。此项为 `CTLTYPE_OPAQUE`，[annsh](../../hackios-xnu-userland/userland/src/apps/annsh.c) 的 `sysctl` 对此类型只显示字节数，写入该节点会改变归档状态。

[内核保存路径](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c)只保留一份记录。复位前未完成写入或记录已归档时，读不到新报告也无法排除 panic。对外只摘录脱敏的原因和相对时间。

当前工作树调整了手动导出的 `[panic_log]`。文件不超过 12 KiB 时全文脱敏，超过时仅读开头 4 KiB 和末尾 8 KiB。前段截至最后一个换行符，后段从第一个换行符之后开始，分别脱敏并以 `...(middle omitted)...` 分隔。跨界的行会被舍弃，超长单行里的原因或末尾细节可能缺失。整份报告仍以 128 KiB 为上限，归档文件和内核接口保持原样。

导出内核消息时也按完整行截取。若 24 KiB 窗口从一行中间开始，跳过该行的残段再执行脱敏，防止字段名或 UTF-8 字符被截断。

[宿主回归](../../hackios-xnu-userland/tools/tests/test-annibale-diag-export.py)用 24 KiB 合成日志复现了旧版报告头丢失。调整后保留了原因、开机时长和尾部记录，跨界字段及两段中的敏感值均未出现在报告中。恰好 12 KiB 的合成日志也保留了中间记录和末行。

## 7. W13 全仓锁超时与关中断路径审计及加固

W13 对 `xnu/files/iokit/`、`xnu/files/bsd/dev/` 与 `xnu/files/osfmk/` 中全部 `IOWorkLoop`/`IOCommandGate`/`IOLock`、`lck_spin_lock` 及关中断临界区做了全量核对。K90 自研 IOKit 驱动均未注册自定义 `IOWorkLoop`/`IOCommandGate`，但在共享总线锁、日志关中断路径与锁超时取证中发现并修复四处具体缺陷：

- **SPMI 总线锁改为休眠互斥锁并补齐崩溃绕过**：[按键与 SPMI 驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_buttons.c)原先用 `LCK_SPIN_DECLARE(spmi_hv_lock)` 串行化 9 个子系统的 2～4 ms 总线轮询，竞争时关闭抢占空转，且在 `loader_return()` 调用 `annibale_haptic_quiesce()` 与 `annibale_torch_quiesce()` 时若已停机核持有该锁会永久死锁。核对确认全部调用者均处于线程上下文且未外嵌自旋锁，本次改为 `LCK_MTX_DECLARE`，并在中断关闭、调试器进入或 `loader_return_quiescing()` 时自动绕过。
- **修正 SPMI 超时起点**：将 `spmi_read()` 与 [重启探针](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_reboot_probe.inc)中的 `start = mach_absolute_time()` 移至 `annibale_spmi_lock()` 之后，防止等锁耗时提前吃掉 2 ms 仲裁响应窗口。
- **日志同步清缓存前恢复 `DAIF` 与 TTAS 自旋**：[加载器返回路径](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c)的 `loader_log_line_sync()` 原先在释放 `loader_log_lock` 后仍保持 `DAIFSet IRQF|FIQF` 清理至多 2 MiB 缓存行，本次改为释锁后立即恢复 `DAIF`。同时为 `loader_log_write()` 与 `loader_log_line_sync()` 引入先读后交换（TTAS + `yield`）的 `loader_log_acquire()`，将 `loader_log_puts()`、`loader_log_append_msgbuf()` 与 `psci_smp_note()` 改为批量写入，并将看门狗心跳拆至 [loader_wdt.inc](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_wdt.inc) 以控制单文件行数。
- **补齐 `lck_ticket_timeout` 与 `hw_spin_timeout` 持锁核探测**：更新 `114-osfmk%kern%lock_ticket.c.patch` 为 `poke=true`，新增 `115-osfmk%kern%locks.c.patch` 在 `hw_spin_timeout_panic()` 中调用 `annibale_stuck_cpu_dump("hw_spin_timeout", 1u << lsti->owner_cpu, true)`，并在 [psci_smp.c](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/psci_smp.c) 输出 `poke=%d` 增量以明确区分持锁核是否关中断。

新增[锁与日志加固回归](../../hackios-xnu-kernel/tools/tests/test-annibale-lock-hardening.py)在 ASan 与 UBSan 下成功并拦截 4/4 编译变异，其余 8 项加载器、按键中断、PSCI 休眠及 GIC 宿主测试同步通过，合计 9 项。涉及的 5 个 XNU 12377 `arm64` 编译单元语法检查均为 `rc=0`。拔线亮屏与熄屏各 30 分钟真机验收仍待下一轮真机镜像执行。
