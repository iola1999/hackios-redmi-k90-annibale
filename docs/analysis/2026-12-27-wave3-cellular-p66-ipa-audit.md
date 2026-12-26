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
