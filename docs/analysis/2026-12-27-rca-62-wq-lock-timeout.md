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
| Wave 2 补丁 `114-osfmk%kern%lock_ticket.c.patch` | ✅ 通过/已完成 | 在 `lck_ticket_timeout_panic` 中调用 `annibale_stuck_cpu_dump("lck_ticket_timeout", 1u << lsti->owner_cpu, false)`，复现时直接打印持锁核 PC/LR/CPSR、上下文（`in-irq`/`in-idle`/`in-thread`）与线程 PID/进程名/抢占计数；待 Wave 2 合入并真机观测 |
| `console_write()` 改为单次持锁 `loader_log_write()` | 🔍 未验证/待确认 | Wave 2 解冻后合入 `loader_return.c` 与 `48-osfmk%console%serial_console.c.patch`，将每行 60 次关中断自旋降为 1 次，保持 panic 路径安全 |
| `lck_ticket_timeout` 持锁核探测选项 `poke=true` | 🔍 未验证/待确认 | Wave 2 解冻后评估在 `annibale_stuck_cpu_dump` 中启用 `poke=true`，以便区分持锁核处于关中断自旋还是可响应 IPI 的中断嵌套 |
| 基带异常后 `slot -1` 日志节流 | 🔍 未验证/待确认 | 交由 `@bb-p13-audit` 在 [AnnibaleBaseband.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp) 对连续 `slot -1` 回复做速率限制或汇总计数 |
