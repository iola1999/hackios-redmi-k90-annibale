# Wave 3 蜂窝基带 `#66` 协查与 IPA GSI RX 缓冲回收分析（2026-12-27）

## 1. 背景与范围

[GH `#66`](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/66) 反馈对方拨入时 iOS 无响应，随即打开电话 App 同样无响应，重启后恢复；单卡与双卡、中国广电与中国电信均 100% 复现，在锁屏期间与接听完第一通电话后尤为明显，且在 v0.3.4（不含整片 SS3 睡眠）与 v0.3.5 均已复现。

本分析覆盖基带、QMI、IPA 5.5 GSI、`CommCenter`、`libIPTelephony.dylib`、`TelephonyUtilities`、`callservicesd` 边界及 SM8750 SS3 唤醒路径的静态反汇编与源码审计，用于区分已确认缺陷、已排除路径与待真机复核项。

## 2. `MobilePhone` 无响应与 `CommCenter` / `callservicesd` 边界

对 23G90 共享缓存与用户态二进制的静态反汇编确认了以下调用链：

- `TelephonyUtilities` 中的 `TUCallServicesInterface` 在启动初始化阶段（`0x1963bfdf0`、`0x1963cd1e8`）记录 `Waiting for initial state` 与 `Proxying fetch current calls`，通过 `synchronousServerWithErrorHandler:` 向 `callservicesd`（`com.apple.telephonyutilities.callservicesdaemon.callstatecontroller`，`requestInitialState:` 位于 `0x10000e698`）发起同步 XPC。
- `CommCenter` 在来电时经 CallKit `-[CXProvider reportNewIncomingCallWithUUID:update:completion:]`（`0x100185884`）通知 `callservicesd`，由后者拉起 `InCallService`（`0x1001edc60`、`0x1000e3194`）并协调 `AVAudioSession`。
- 通话媒体就绪与停用分别经 `provider:didActivateAudioSession:`（`0x100181980`，`/cc/requests/start_media` -> `0x100a86124` -> `0x101637068` 派发 `ReportDeviceEvent(kAudioReady=8)`）与 `provider:didDeactivateAudioSession:`（`0x100181b60`，`/cc/requests/stop_media` -> `0x100a86180`）通知 `libIPTelephony.dylib`（`0x20da4584c`）。
- 音频侧联合反汇编进一步确认（见 [Wave 3 音频与通话专题分析 §2.1](2026-12-27-wave3-audio-call-teardown-ux12-usbc.md#21-callservicesd-队列拓扑与全部无超时阻塞点)）：`callservicesd` 的 `requestInitialState:`（`0x10000e698`）经 `currentCallsForClient:`（`0x10000e750`）在串行队列 `com.apple.telephonyutilities.callservicesd.calls` 执行 `_dispatch_sync`，且进程内 4 处无超时 `DispatchSemaphore.wait()` 全部位于铃声与音频路由路径（`0x10006b2b4`、`0x100390bd0`、`0x1003153b4`、`0x10043e844`）。
- 若来电处理或首通挂断阶段阻塞 `callservicesd` 队列或下层 `audiomxd` / `VirtualAudio`，`reportNewIncomingCallWithUUID:` 无法完成振铃展示，同时随后打开 `MobilePhone` 会在 `Waiting for initial state` 同步等待处卡死，与 `#66` 现象吻合。
- `userland/mkjobs.py --rest` 当前移除了 `com.apple.CommCenter.plist` 的 `KeepAlive = True` 与 `com.apple.telephonyutilities.callservicesd.plist` 的 `LaunchEvents`（音频侧已确认 `CSDDeviceLockStateObserver` 在运行期主动查询解锁状态并监听 `notifyd`，不依赖 `LaunchEvents`）；带卡真机复现时按联合采样清单同步采集 `CommCenter`、`callservicesd`、`InCallService`、`audiomxd` 线程栈与基带计数。

## 3. 已排除的基带与 `CommCenter` 路径

以下候选路径经 23G90 反汇编与内核源码逐项核对，确认不存在首通挂断后卡死或二次来电阻断：

- `libCommCenterMCommandDrivers.dylib` 的 `EurekaCallCommandDriver::sendImsCallStatusToBaseband`（`0x23e332b80..0x23e333500`）发送 QMI NAS（`0x03`）消息 `0x00a1`（TLVs `0x01`/`0x10`/`0x11`/`0x0a`/`0x14`）；其应答回调（`0x23e33ff08` -> `0x23e33fd8c`）在错误时仅输出 `BBIMSCallStatus: request failed` 日志并返回，不会终止通话。
- `libIPTelephony.dylib` 中 `RTPManager::RTPManager`（`0x20df032e4`）仅有 `BambiClient`（`0x20deea604` -> `0x20deea930`）一处构造入口，且在 `[bambi+0xd8]` 非空时复用既有实例；配置变化重入 `RTPManager::initialize`（`0x20df03d8c`、`0x20df03f64..0x20df03fa0`）检测到 `m_controllers[Baseband=2]` 已存在后跳过 IBI/QMI 栈创建（`0x20df043ac`），保留 `libannibale-bb.dylib` 设置的 `AVCRTPStackController` 别名。
- `RTPManager::handleMediaSessionTerminated`（`0x20df0d52c`）与 `deinitializeSessions`（`0x20df05c34`）遍历 `m_controllers` 时对同一 `AVCRTPStackController` 调用两次 `cleanup`（`0x20ddb306c`），首次清空 `+0x60`/`+0x78` 映射表，二次进入直接安全返回；`AVCRTPStackController` 的 QMI AUDIO（`0xe1`）客户端仅发 `sendNotifyIpVersionReq`（`0x0038`），内核桥已固定应答成功。
- `AnnibaleBaseband.cpp` 与 `annibale_bb_qmux.h` 保持 WDS（`0x01`）、QOS（`0x04`）、VOICE（`0x09`）按客户端独占端口，仅按订阅复用 NAS（`0x03`），客户端上限 128（23G90 `CommCenter` 约占 82），锁持有期不跨越阻塞等待。

## 4. SM8750 SS3 唤醒路由核对

对照合并设备树 [annibale.dts.gz](data/annibale.dts.gz) 与 [SoC 休眠分析](2026-12-23-soc-sleep-standby.md#106-ipa) 确认：

- `pdc@b220000` 的 `qcom,pdc-ranges` 仅覆盖六段 SPI（`251..255`、`527..573`、`609..640`、`717..728`、`745..795`、`796..811`）。
- `ipcc@406000`（SPI `229`，INTID `261`）与 `ipa@3e00000`（SPI `432`/INTID `464`、SPI `655`/INTID `687`）均直连 GICv3（`interrupt-parent = <0x01>`），不属于 PDC 映射范围。
- 在当前 `SS3`（`0x0200c354`、`CX` 保持电压 `CX_RET`、`ddr_sleep_mode=0`）配置下，GICv3 保持供电，RSC 唤醒组自动恢复 `IP0` 与 IPA ICC 投票；下行数据包经 GSI 中断唤醒芯片已在离线数据场景验证，暗屏进入 SS3 后的实卡来电唤醒仍须在带 SIM 真机轮单独复核（🔍 未验证/待确认）。若后续启用 `CX_OFF`，非 PDC 直连 SPI 须同步评估唤醒路由或活跃保活策略。

## 5. 已确认内核缺陷：IPA GSI RX 错误完成永久泄漏缓冲

核对 K90 原厂 `gsim.ko` 的 `gsi_process_evt_re`（`0xe5cc..0xe82c`）与本仓 [annibale_ipa_rx_poll.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_rx_poll.inc) 发现一处实测可复现的 RX 缓冲泄漏缺陷：

- K90 原厂 `gsim.ko`（`0xe7d8`）收到任意已提交 RX TRE 的完成事件后，无论完成码是否为 `OVERFLOW (0x3)` 或长度为 0／超限，都会先清除 `xfer_user_data[slot].valid` 并经通道回调归还给 `ipam.ko` 回收重投，因为 GSI 硬件已将该 TRE 从传输环退役。
- 原版 `annibale_ipa_rx_poll.inc` 在回收 `slot_buf[slot]` 与 `buf_busy[buf_idx]` 之前，若遇到非 `{SUCCESS, EOT, EOB}` 完成码或 `len == 0`／`len > buf_cap` 即执行 `continue`，永久泄漏对应的 RX 缓冲。
- `WDA SET_DATA_FORMAT`（`annibale_bb_qmux.h:745`）协商 `dl_data_aggregation_protocol = 5`、`dl_data_aggregation_max_datagrams = 32`、`dl_data_aggregation_max_size = 2048`，而 `annibale_ipa_data.inc:24` 将 `IPA_RX_BUF_CAP` 设为 `IPA_FRAME_MAX + IPA_WAN_STATUS_55_LEN = 2080`（对多包 32 字节状态头或尾部 32 字节聚合结束状态无额外余量）。RX 池仅 8 个缓冲槽位（`IPA_RX_BUF_COUNT = 8`），累计 8 次溢出或异常完成即可耗尽全部 RX 缓冲，导致 `pdp_ip0` 与 `pdp_ip1`（IMS）下行永久停摆直至重启。
- Wave 3 已完成全部接入与宿主测试：在 `annibale_ipa_rx_poll.inc` 先校验 `xfer_ptr` 与 `slot_buf[slot]`/`buf_busy[buf_idx]`，对有效已提交 TRE 无论完成码与长度是否合法均回收槽位、递减 `posted`、记录 `err_reclaimed` 并在正常轮询模式下立即重投并敲响 RX 门铃，异常完成经 `on_rx_error` 回调通知解析器丢弃残留分片；停机排空模式（`ipa_gsi_evt_drain`）下异常 RX 完成同样退役计数且不重投。
- 配套接入已写入 `annibale_ipa_data.inc` 与 `annibale_ipa_smem_cmd.inc`：将 `IPA_RX_BUF_CAP` 设为 `IPA_RX_BUF_STRIDE`（`2112`，零额外内存开销，覆盖 2048 字节聚合上限加 64 字节状态余量），并将 `ipa_rx_ring.on_rx_error` 接入 `ipa_data_rx_err()`（调用 `ipa_wan_rx_finish(&ipa_wan_rx)` 并递增 `ipa_rx_err_cnt`）。

## 6. `#62` 日志风暴节流与 Wave 2 R2 `modem_ssr_force` 硬复位复盘

- **`#62` `AnnibaleBaseband.cpp` `slot -1` 日志节流**：对照 [265 秒 workqueue 锁超时根因分析 §4](2026-12-27-rca-62-wq-lock-timeout.md#4-事发时间线与放大机制)，MPSS 崩溃后约 600 ms 内 `bb_host_qmux()` 曾连续输出 431 条 `ctl ch 1 msg 0x22 ... slot -1`。现已将单次基带生命周期内 `r.slot < 0` 控制应答日志上限收紧至 `BB_CTL_FAIL_LOG_BUDGET = 16`，超限计入 `bb_ctl_fail_suppressed` 并在 `annibale_bb_report()` 汇总输出，有效客户端（`r.slot >= 0`）日志与 `annibale_bb_modem_reset()` 后的新一轮 16 条诊断配额保持不变（新增 `test-annibale-bb-ctl-log.py` 宿主回归）。
- **Wave 2 R2 `modem_ssr_force=1` `PS_HOLD@RESET HARD_RESET` 复盘**：`12377-w2a` R2 写入 `sysctl kern.annibale.modem_ssr_force=1` 返回 `0` 后约 0～3 秒触发 `PS_HOLD@RESET type HARD_RESET`，因 `cycle.py` 在 sysctl 前已结束轮询，未采到复位前内核日志。对照 K90 原厂 `ipam.ko`、`annibale.dts.gz` 与 [P13 §9 历史记录](2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收)（P14 在 `ipa_data=0` 条件下二次 `PAS_AUTH_AND_RESET` 亦曾发生提前复位）确认三点改进：
  1. `annibale_modem_ssr.inc` 原受控停机仅盲等 50 ms 未等待 `SMP2P_MPSS_STOP_ACK`（`annibale.dts.gz:13514` `stop-ack` bit 3），现改为按 `qcom_q6v5_request_stop()` 轮询等待 `STOP_ACK`（上限 5000 ms）并输出分阶段日志标记。
  2. `annibale_ipa_q6.inc` 在 `annibale_ipa_q6_halt_all()` 入口补齐停机后二次 `HOL_BLOCK_EN(18..22) = 1` 双写，对齐原厂 `ipam.ko` `ipa3_q6_post_shutdown_cleanup`（`0x5eb8` → `0x5d00` → `0x60f8`）。
  3. 将 `kern.annibale.modem_ssr_force` 拆为两级二分：`1` 仅执行停机、`STOP_ACK`、`PAS_SHUTDOWN(4/38)` 与 Q6 9 通道停机并保持离线（不调用二次 `modem_start()`），用于安全确认 Q6 停机日志；`2` 再执行含二次 `modem_start()` 的完整 SSR（须先更新 `boot_a` 至 S35 并通过 `1` 级验收）。`ipa_q6_halt` 默认值维持 `0`。

## 7. Wave 5 `r3b` 实测复盘：`llcc=0` 断言与二次拉起复位分析

Wave 5 真机对比轮 `r3b`（内核 `12377-w5a`，启动参数含 `modem=3 ipa_data=1 ipa_q6_halt=1 llcc=0`）在开机后约 23 秒触发 MPSS `servreg_monitor.c:537` 断言并进入自动 SSR。停机阶段 `PAS_SHUTDOWN(4/38)` 与 Q6 9 通道停机全部成功，二次 `PAS_AUTH_AND_RESET(38/4)` 也均返回 `(0, 0)`，随后约 1.3 秒触发整机 `PS_HOLD HARD_RESET`。对照同版本 `llcc=2` 对照轮 `r1b`、Wave 3/4 仅停机轮 `r2b` 及 K90 原厂 `qcom_q6v5_pas.ko`、`ipam.ko` 与 `smp2p.ko` 反汇编，本次事件拆分为两个独立问题。

### 7.1 `llcc=0` 触发 `servreg_monitor.c:537` 超时的机制与 `llcc=1` 建议

- **未配置 32 项 LLCC 切片表**：`annibale_llcc_init()`（`annibale_llcc.c:267`）在 `llcc=0` 时跳过 `llcc_configure_locked()`，导致全部 32 项 `sun_data` 切片均未写入。受影响的协处理器切片包含 ADSP 孤岛模式使用的 `ISLAND1`（SCID 12，7936 KB），以及 MPSS 使用的 5 项切片（SCID 24/25/26/27/29，对应 `MDMHPFX`/`MDMHPGRW`/`MODHW`/`MDMPNG`/`MODPE`）。
- **ADSP 孤岛失联机制**：[1.28 s 内存变慢分析 §8.1](2026-12-22-display-clock-and-scroll-power.md#81-现象与原因)已实测确认，在播放图空闲停止机制启用后，`llcc=0` 会使 ADSP 在首次进入孤岛模式时失去响应，表现为 GLINK 读指针停住且 SMP2P 不置致命位。
- **ADSP 订阅 `oem_pd` 与 `servreg` 通知超时**：`r1b` 与 `r3b` 日志均显示，ADSP（`ipcc` client 3）在 MPSS 启动前连续 5 次向 APPS `servreg_loc`（`0x40`）查询 `svc=tms/servreg`，取得包含 `msm/modem/oem_pd`（实例 `180`）在内的全部 7 个服务域（`annibale_modem_svc.inc:231-242`）。高通 TMS 状态 `0x1fffffff` 对应 `SERVREG_SERVICE_STATE_UP`；MPSS 启动完成后，`msm/modem/oem_pd` 转入 `UP` 并经 ADSP 与 MPSS 间直连链路等待监听方回 ACK（`annibale_qrtr.c` 不在节点 0 与节点 5 间转发）。
- **`r1b` 与 `r3b` 时序对照**：同内核 `r1b`（`llcc=2`）在 `STOP SG_PLAY` 与 `STOP SG_SPEAKER` 之后，ADSP 持续上报电量通知，MPSS 稳定运行至 `tick=19097` 且无崩溃。`r3b`（`llcc=0`）中 MPSS 在 `L8482` 应答最后一条 QMI 请求，于 `L8522`（`tick=468`）把 `SMP2P slave-kernel` 由 `0x6` 置为 `0x106`（停机准备位 bit 8），再于 `L9219`（`tick=654`）置 `FATAL` 位（`0x107`）并记录 `SMEM 421: servreg_monitor.c:537:Servreg ack timedout:msm/modem/oem_pd/tms/servreg:State:0x1fffffff`。
- **过滤日志验证边界（🔍 未验证/待确认）**：`r3b` 节选日志未保留 `aadsp:` 与 `battery:` 行，未配置的 MPSS 5 项切片是否同步参与 `oem_pd` 超时仍须由 `annibale_adsp=0 llcc=0` 对照区分。
- **GPU／DRX 对照参数建议**：在同时启用 ADSP 与 MPSS 的测试轮中禁用 `llcc=0`。后续需要关闭 AP／GPU LLCC 切片以排查 1.280 s 窗口时，应改用 `llcc=1`（`annibale_llcc.c:8`），写入全部 32 项切片表以保障 ADSP 与 MPSS 启停，同时不激活 `CPUSS`、`GPU` 与 `GPUHTW` 等主机侧切片。

### 7.2 `SMP2P val=0x107 at 0 ms` 行为核对与 `RESTART_DONE` 缺陷

- **`0 ms` 打印属于旧态快照，未触发误判 `READY`**：`annibale_modem_boot.inc:978-979` 在二次 `PAS_AUTH_AND_RESET(4)` 前先读入 `smp2p_prev = 0x107`，随后在 50 ms 轮询循环中仅凭上升沿 `rose = val & ~smp2p_prev` 判别 `FATAL` 或 `READY`。`L9646` 的 `val=0x107 flags=0 at 0 ms` 仅因首次采样标记未置位而打印初始快照，此时 `rose == 0`，函数仍留在 8000 ms 等待循环内。Boot 1 到达 `READY` 耗时 `650 ms`（`L2835`），USB `oem log` 周期拉取仅捕获了 `0..650 ms` 早期窗口的 `L9646`，后续约 1.3 秒的输出随 `PS_HOLD HARD_RESET` 丢失。
- **已确认的潜在 SMP2P 丢沿缺陷**：对照 K90 原厂 `smp2p.ko`（`qcom_smp2p_intr` `0x7c0..0x7d4`、`0xa84..0xad0`），重启后的 MPSS 先翻转 `SMP2P_FLAG_RESTART_DONE`（`flags` bit 0）并清零条目，再置位 `READY | HANDOVER`（`0x6`）。现有 `smp2p_mpss_read_slave()`（`annibale_modem_boot.inc:560-570`）收到 `RESTART_DONE` 翻转时会回翻 `SMP2P_FLAG_RESTART_ACK`，但未同步清零 `smp2p_prev`。若 MPSS 在单个 50 ms 轮询间隔内完成 `0x107 -> 0x0 -> 0x6`，`rose = 0x6 & ~0x107 = 0` 会漏掉 `READY` 上升沿并引发 8 秒超时，应在后续 SSR 补丁中同步修复。

### 7.3 五轮真机二分与 K90 原厂 `qcom_q6v5_pas.ko`／`ipam.ko` 差异

综合近五轮真机记录，整机 `PS_HOLD HARD_RESET` 仅发生在二次 `PAS_AUTH_AND_RESET(38/4)` 拉起阶段，在仅停机路径与 `llcc=2` 条件下均已排除单因素假说。

| 真机轮次 | 参数组合 | 停机与 Q6 停机 | 二次 `modem_start()` | 结果 |
|---|---|---|---|---|
| `r2b`（Wave 3/4） | `llcc=2 ipa_data=1 ipa_q6_halt=1 modem_ssr_force=1` | `STOP_ACK` 300 ms、`PAS_SHUTDOWN(4/38)=(0,0)`、Q6 9 通道 `[1,1,1,2,2,2,2,2,1]` | 未执行（停机诊断） | ✅ 通过/已完成（无复位，留桌面） |
| `P14`（历史轮） | `ipa_data=0 ipa_q6_halt=0` | `PAS_SHUTDOWN(4/38)=(0,0)`（IPA 未上电） | 已执行 | ❌ 失败/不可行（无 READY，整机 `HARD_RESET`） |
| `p13-ipa21-ssr1` | `ipa_data=1 ipa_q6_halt=0` | `PAS_SHUTDOWN(4/38)=(0,0)` | 已执行 | ❌ 失败/不可行（整机 `HARD_RESET`） |
| `12377-w2a` R2 | `llcc=2 ipa_data=1 ipa_q6_halt=1 modem_ssr_force=1`（旧全重启） | 已触发 | 已执行 | ❌ 失败/不可行（0～3 s `PS_HOLD HARD_RESET`） |
| `r3b`（Wave 5） | `llcc=0 ipa_data=1 ipa_q6_halt=1` | `PAS_SHUTDOWN(4/38)=(0,0)`、Q6 9 通道 `[1,1,1,2,2,2,2,2,1]` | 已执行（`pas=38/4` 均 `(0,0)`） | ❌ 失败/不可行（约 1.3 s `PS_HOLD HARD_RESET`） |

反汇编 K90 原厂 `qcom_q6v5_pas.ko` 与 `ipam.ko`，确认三项与本仓现行 SSR 实现的差异。

- **差异 A（与 IPA 无关：`DSM1`／`DSM2` 停机归还与重启重分配）**
  - 本仓现状：`annibale_modem_boot.inc:944-959` 假设 `qcom_q6v5_pas.c` 仅在 probe 分配一次，二次启动因 `mpss_dsm_assigned` 为真跳过 `HYP_ASSIGN`（`r3b` 启动 1 在 `L2049` 打印 `HYP_ASSIGN(excl) dsm1=(0,0) dsm2=(0,0)`，启动 2 缺失）。`annibale_tz_assign_mem_perms()`（`annibale_ipa.c:1126`）也写死了 `src_vmid = QCOM_VMID_HLOS`。
  - 原厂实现：`qcom_q6v5_pas.ko` 中 `adsp_probe`（`0x924`）不调用 `qcom_scm_assign_mem`。对 `sun_mpss_resource`（`0x5158`，`region_assign_idx=3`、`count=2`、`vmid=0xf`、`shared=0`），`adsp_stop()`（`0x24a8..0x254c`）每次调用 `adsp_unassign_memory_region()`（`0x2d20`）把 `DSM1`（`0x84a00000/0x4900000`）与 `DSM2`（`0x89300000/0xa80000`）由 `VMID_MSS_MSA (15)` 归还 `VMID_HLOS (3, RW=6)`，`adsp_start()`（`0x1bbc..0x1ce8`）每次重启再由 `HLOS` 分配回 `MSA`。
- **差异 B（`ipa_data=1`：原厂 IPA 5.5 在 `PAS_SHUTDOWN(4)` 之前停 Q6 通道并清理过滤／路由表）**
  - 原厂实现：`ipam.ko` 的 `ipa3_lcl_mdm_ssr_notifier_cb`（`0xec718`，跳转表 `.rodata+0x8e808`）在 `BEFORE_SHUTDOWN`（`case 2`，早于 `PAS_SHUTDOWN(4)`）先运行 `ipa3_q6_pre_shutdown_cleanup()`（`0x4960`，含 `gsi_flow_control_ee`、`ipa3_q6_avoid_holb`、Q6 过滤与路由 SRAM 表清理、对 Q6 PROD 端点写 `IPA_ENDP_INIT_CTRL_n = 0x100`），随后在 `0xecabc..0xecac8` 对 `ipa_hw_type >= 0xe`（IPA 5.5 为 `0x18`）于 **`PAS_SHUTDOWN(4)` 之前**直接调用 `ipa3_q6_post_shutdown_cleanup()`（`0x5e68` → `ipa3_halt_q6_gsi_channels(1)`）。
  - 后续阶段与本仓差异：`AFTER_SHUTDOWN`（`case 3`，`0xecdcc..0xecdd4`）对 IPA 5.5 跳过该调用，只按标志位运行 `ipa3_client_prod_post_shutdown_cleanup()`（`0x651c`），`BEFORE_POWERUP`（`case 0`）运行 `ipa3_q6_pre_powerup_cleanup()`（`0x6450`）。本仓 `annibale_modem_ssr.inc` 将 `annibale_ipa_q6_halt_all()` 放在 `PAS_SHUTDOWN(4/38)` 之后，且尚未清理 Q6 过滤／路由表及挂起 Q6 PROD 端点。
- **差异 C（与 IPA 无关：待核查的 18 MiB 堆尾与 PIL／看门狗项，🔍 未验证/待确认）**：`annibale_ipa_mdt.inc:84-90,195` 将 `setup_size = 0xf600000` 传入 `PAS_MEM_SETUP(4)` 而 `span = highest_off = 0xe400000`，二次装载不会清零 Boot 1 写脏的 18 MiB 尾区 `[0x99e00000..0x9b000000)`（Linux `qcom_mdt_load_no_init` 同样只清零各段 `p_memsz - p_filesz`，TZ 或 MPSS 是否容忍脏尾区待单变量验证）。原厂 `qcom_q6v5_pas.ko` 在 `PAS_AUTH_AND_RESET` 后还会调用 `qcom_pil_info_store`（`0x2150`）与 `qcom_scm_pas_metadata_release`（`0x221c`/`0x1afc`）并监听 `modem_pas` `wdog` 中断（SPI 264），本仓尚未接入。

`v0.3.6` 维持 `ipa_q6_halt=0` 默认值不变（`p13-ipa24-final` 与 `r2b` 已验证崩溃停机无整机复位）。发版后按先剥离 IPA、再对齐 IPA 5.5 时序的顺序分步验证。

### 7.4 Wave 6B `r2` 实测验收：差异 A 修复消除无 IPA 二次拉起复位（`9519c0dd`）

`hackios-xnu-kernel@9519c0dd` 补齐了差异 A 与 `SMP2P_FLAG_RESTART_DONE` 清 `smp2p_prev` 修复：`annibale_tz_assign_mem_from()` 支持显式 `src_vmid`，`annibale_tz_unassign_mem()` 在 `PAS_SHUTDOWN(4/38)` 释放后把 `DSM1` 与 `DSM2` 由 `VMID_MSS_MSA (15)` 归还 `VMID_HLOS (3, RW=6)`，每次 `modem_bringup_sequence()` 重新分配；`mpss_smp2p_ssr_epoch` 在回翻 `SMP2P_FLAG_RESTART_ACK` 时清零 `smp2p_prev`。

Wave 6B 真机 `r2`（内核 `12377-w6`，`9519c0dd`，参数 `ipa_data=0 ipa_q6_halt=1`，触发 `sysctl kern.annibale.modem_ssr_force=2`）实测通过：

- **停机与归还**：`SMP2P stop_ack=1 waited=225 ms (val=0x6->0x10e)`、`PAS_SHUTDOWN modem=(0,0) tries=1 dtb=(0,0)`、`HYP_UNASSIGN dsm1=(0,0) dsm2=(0,0) mask=0`、`load_state off=1`、`proxy votes dropped=1`。
- **二次冷启与恢复**：零整机复位，`SMP2P slave-kernel` 按 `val=0x10e flags=0 (0 ms)` → `val=0 flags=0x1 (650 ms)` → `val=0x6 flags=0x1 (700 ms)` 在 `700 ms` 回到 `READY`；随后 GLINK 与 QMI 服务 `0x09`/`0x03`/`0x0b`/`0x05`/`0x01`/`0x02`/`0x10` 全部重新上线，`QMI LOC` 恢复应答，+16 s 读数 `kern.annibale.modem_state = 4`，`apfs_wstats` 为 `2615` 次提交、0 次失败。
- **同步证实 `llcc=1` 规避方案**：Wave 6A `reuse-w6-llcc1`（`modem=3 llcc=1`）写入全部 32 项切片表且保持 `GPU`/`GPUHTW` 关闭，全程 `modem_state = 4` 且 0 次 `servreg` SSR，验证 §7.1 建议有效。
- **下一步（差异 B，`ipa_data=1`）**：在无 IPA 全量 SSR 通过的基础上，按差异 B 将 `annibale_ipa_q6_halt_all()` 前移至 `PAS_SHUTDOWN(4)` 之前并补齐 Q6 过滤／路由表清理与 Q6 PROD 端点挂起，再复测 `ipa_data=1 ipa_q6_halt=1 modem_ssr_force=2`；在此之前 `ipa_q6_halt` 默认值维持 `0`。
