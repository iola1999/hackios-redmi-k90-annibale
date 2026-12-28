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

- [#62 日志节流](2026-12-27-rca-62-wq-lock-timeout.md#4-事发时间线与放大机制)。MPSS 崩溃后约 600 ms 内，`bb_host_qmux()` 曾连续输出 431 条 `ctl ch 1 msg 0x22 ... slot -1`。每次基带复位后，最多逐条输出 16 条 CTL 失败应答。超限时 `annibale_bb_report()` 汇总输出累计抑制次数。失败判据与宿主回归见 §7.12。
- **Wave 2 R2 `modem_ssr_force=1` `PS_HOLD@RESET HARD_RESET` 复盘**：`12377-w2a` R2 写入 `sysctl kern.annibale.modem_ssr_force=1` 返回 `0` 后约 0～3 秒触发 `PS_HOLD@RESET type HARD_RESET`，因 `cycle.py` 在 sysctl 前已结束轮询，未采到复位前内核日志。对照 K90 原厂 `ipam.ko`、`annibale.dts.gz` 与 [P13 §9 历史记录](2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收)（P14 在 `ipa_data=0` 条件下二次 `PAS_AUTH_AND_RESET` 亦曾发生提前复位）确认三点改进：
  1. `annibale_modem_ssr.inc` 原受控停机仅盲等 50 ms 未等待 `SMP2P_MPSS_STOP_ACK`（`annibale.dts.gz:13514` `stop-ack` bit 3），现改为按 `qcom_q6v5_request_stop()` 轮询等待 `STOP_ACK`（上限 5000 ms）并输出分阶段日志标记。
  2. 原厂 `ipam.ko` 的 `ipa3_q6_post_shutdown_cleanup`（`0x5eb8` → `0x5d00` → `0x60f8`）在停 Q6 前再次双写 `HOL_BLOCK_EN(18..22) = 1`。K90 的调用时机见 §7.5。
  3. `kern.annibale.modem_ssr_force` 分为仅停机（`1`）和完整重启（`2`），同一硬件配置先验收停机，重新开机后再验证重启。`ipa_q6_halt` 默认值维持 `0`。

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
  - 原厂 `ipam.ko` 的 `ipa3_lcl_mdm_ssr_notifier_cb`（`0xec718`）在 `BEFORE_SHUTDOWN`（`case 2`）先运行 `ipa3_q6_pre_shutdown_cleanup()`（`0x4960`），随后在 `0xecabc..0xecac8` 对 `ipa_hw_type >= 0xe` 的硬件调用 `ipa3_q6_post_shutdown_cleanup()`，早于 `PAS_SHUTDOWN(4)`。K90 的硬件版本为 `0x18`，流控分支见 §7.5。
  - 原厂 `AFTER_SHUTDOWN`（`case 3`，`0xecdcc..0xecdd4`）对 IPA 5.5 跳过 Q6 停机。`9519c0dd` 将 Q6 停机放在 `PAS_SHUTDOWN(4/38)` 之后，缺少清表和 TAG 回执。
- **差异 C（与 IPA 无关：待核查的 18 MiB 堆尾与 PIL／看门狗项，🔍 未验证/待确认）**：`annibale_ipa_mdt.inc:84-90,195` 将 `setup_size = 0xf600000` 传入 `PAS_MEM_SETUP(4)` 而 `span = highest_off = 0xe400000`，二次装载不会清零 Boot 1 写脏的 18 MiB 尾区 `[0x99e00000..0x9b000000)`（Linux `qcom_mdt_load_no_init` 同样只清零各段 `p_memsz - p_filesz`，TZ 或 MPSS 是否容忍脏尾区待单变量验证）。原厂 `qcom_q6v5_pas.ko` 在 `PAS_AUTH_AND_RESET` 后还会调用 `qcom_pil_info_store`（`0x2150`）与 `qcom_scm_pas_metadata_release`（`0x221c`/`0x1afc`）并监听 `modem_pas` `wdog` 中断（SPI 264），本仓尚未接入。

`v0.3.6` 维持 `ipa_q6_halt=0` 默认值不变（`p13-ipa24-final` 与 `r2b` 已验证崩溃停机无整机复位）。发版后按先剥离 IPA、再对齐 IPA 5.5 时序的顺序分步验证。

### 7.4 Wave 6B `r2` 实测验收：差异 A 修复消除无 IPA 二次拉起复位（`9519c0dd`）

`hackios-xnu-kernel@9519c0dd` 补齐了差异 A 与 `SMP2P_FLAG_RESTART_DONE` 清 `smp2p_prev` 修复：`annibale_tz_assign_mem_from()` 支持显式 `src_vmid`，`annibale_tz_unassign_mem()` 在 `PAS_SHUTDOWN(4/38)` 释放后把 `DSM1` 与 `DSM2` 由 `VMID_MSS_MSA (15)` 归还 `VMID_HLOS (3, RW=6)`，每次 `modem_bringup_sequence()` 重新分配；`mpss_smp2p_ssr_epoch` 在回翻 `SMP2P_FLAG_RESTART_ACK` 时清零 `smp2p_prev`。

Wave 6B 真机 `r2`（内核 `12377-w6`，`9519c0dd`，参数 `ipa_data=0 ipa_q6_halt=1`，触发 `sysctl kern.annibale.modem_ssr_force=2`）实测通过：

- **停机与归还**：`SMP2P stop_ack=1 waited=225 ms (val=0x6->0x10e)`、`PAS_SHUTDOWN modem=(0,0) tries=1 dtb=(0,0)`、`HYP_UNASSIGN dsm1=(0,0) dsm2=(0,0) mask=0`、`load_state off=1`、`proxy votes dropped=1`。
- **二次冷启与恢复**：零整机复位，`SMP2P slave-kernel` 按 `val=0x10e flags=0 (0 ms)` → `val=0 flags=0x1 (650 ms)` → `val=0x6 flags=0x1 (700 ms)` 在 `700 ms` 回到 `READY`；随后 GLINK 与 QMI 服务 `0x09`/`0x03`/`0x0b`/`0x05`/`0x01`/`0x02`/`0x10` 全部重新上线，`QMI LOC` 恢复应答，+16 s 读数 `kern.annibale.modem_state = 4`，`apfs_wstats` 为 `2615` 次提交、0 次失败。
- **同步证实 `llcc=1` 规避方案**：Wave 6A `reuse-w6-llcc1`（`modem=3 llcc=1`）写入全部 32 项切片表且保持 `GPU`/`GPUHTW` 关闭，全程 `modem_state = 4` 且 0 次 `servreg` SSR，验证 §7.1 建议有效。
- 差异 B 的 K90 设备树和通道约束见 §7.5。

### 7.5 K90 的 IPA 5.5 停机依赖（2026-12-27）

`docs/analysis/data/annibale.dts.gz` 的 IPA 节点包含 `qcom,ipa-endp-delay-wa-v2`、`qcom,platform-type = <0x01>` 和 `qcom,ipa-hw-ver = <0x18>`。原厂 `ipa_i.h` 将平台 1 定义为 MSM。`ipa.c` 的 `ipa3_q6_pre_shutdown_cleanup()` 在该配置下先打开 Q6 PROD 流控，处理 HOLB，清理过滤与路由表，重设异常包去向，随后关闭流控。直接写 `IPA_ENDP_INIT_CTRL_n = 0x100` 属于其他分支。

`ipam.ko` 的 `0x49d8..0x49f8` 和 `0x54d4..0x5510` 分别对应开启流控、收到 TAG 后解除流控。`ipa_i.h:1576-1577`、`ipa.c:10399-10413` 确认只有平台 2（APQ）才覆盖设备树关闭 v2。以下原厂源码引用均相对于本地 `out/p13-ipa-gsi-transport.al3hLxyA/refs/`。对照模块位于 `out/p13-ipa-vendor-dlkm/`。

| 环节 | 原厂依据与工作树实现 |
|---|---|
| EE0 分配 | `gsi.c:2253` 为普通通道分配首个可用事件环。K90 设备树保留 9～11。`docs/analysis/local/w6c-drx/before.log` 第 3087～3088 行记录 `SRAM sz=0x5000 restr=0`、`max_ch=28 max_ev=27`。工作树仍在每次分配前核实通道 14 与事件环 1 均空闲。 |
| LAN 接收 | `ipa.c:6315-6379`、`ipa_dp.c:5874-5905` 与 `ipa_utils.c:9187-9237` 对应端点 17、2 字节头、按 4 字节对齐、6 KiB 聚合和 500 微秒计时。K90 未设置 `qcom,lan-coal-enable`，使用普通 `APPS_LAN_CONS`。 |
| 流控 | `gsim.ko:0x116bc..0x11784` 对应 `gsi.c:5219-5276`。在通道 0、1、2、8 上依次发主流控命令，开启和关闭的操作码分别为 3 和 4。原厂等待窗口为 625 jiffies，开启时硬件 pending 可额外等待 5 个窗口。工作树只轮询 EE0，采用原厂最长等待上限，避免访问全局 SHRAM。 |
| 过滤和路由 | `ipa.c:4864-5316`、`ipam.ko` 的 `ipa_5_5_mem_part`（`.data+0xc970`）。对 IPv4、IPv6 各自的哈希与非哈希表写入空规则地址。过滤头按位图顺序排列，保留位图及 AP 已配置的 WAN 端点 2。路由表只清索引 0～10，保留 11～18。按 `ipahal_reg.c:5004,5063,5826-5837` 关闭端点 23 的聚合帧并以 `0x11` 刷新过滤和路由缓存。 |
| 异常路径 | `ipa.c:5318-5416` 在 TAG 前关闭 Q6 端点 5、12、13、15 的状态输出。设备树含 `qcom,modem-cfg-emb-pipe-flt`，还需关闭 WAN 端点 2 的状态输出。重新建链后由 `ipa_data_ep_setup()` 恢复 WAN 配置。 |
| 传输完成 | `ipa_utils.c:10747-10944` 在同一命令链末尾依次清空流水线、指定目的端点 17、设置 `IPA_COOKIE` 和发送 8 字节载荷。`ipa_dp.c:4030-4112` 与 `ipahal_i.h:1001-1038` 对应 32 字节状态、`TAG_VALID` 位和 36 位 `tag_info`。工作树用本轮序号比对载荷，收到匹配包后至少再等 1 毫秒。 |

按[停机设计 §5～§6](../plan/2026-12-20-cellular-p13-remainder-design.md#5-q6-停机与后备实现设计)执行。日常 `ipa_q6_halt=0` 时只使用原有 WAN 路径。`ipa_data=1 ipa_q6_halt=1` 时，工作树增加常驻 LAN 接收并将 Q6 停机前移。K90 停机和重建结果见 §7.7，客户端恢复问题见 §7.8。

2026-12-27 运行 `python3 tools/run-host-tests.py test-annibale-modem- test-annibale-bb- test-annibale-idle-wakeups test-annibale-ipa- test-annibale-chip-sleep`，31 项成功，0 项跳过，0 项失败。`test-annibale-ipa-hw-qmi.py` 模拟 EE0 寄存器和 DMA 完成事件，执行实际清表和收包代码。`test-annibale-modem-ssr.py` 验证 IPA 停机在 PAS 之前，并覆盖只收到 FATAL、DSM 归还不全和离线等待。

### 7.6 基带异常停机与离线工作线程（2026-12-27）

运行 `v0.3.6` 的 K90 开机时 MPSS 在 650 ms 后就绪，随后出现 `modem_state=0`、`mpss_stops=1`、`dms_mode=255`、`loc_reg=0`。现场飞行模式关闭，日志未覆盖停机瞬间。W6 内存启动后 MPSS 在 750 ms 就绪，测试期间状态为 4，停机计数为 0。两次开机的原始记录分别见本地 `docs/analysis/local/w6c-drx/before.log`、`before-bb_sahara.txt`、`before-modem_loc_status.txt` 和 `docs/progress/evidence/k90auto/reuse-w6c-drx/run/s040.log`。

前后两次日志快照分别出现 186 组和 187 组重复的 `qmux1` 计数。停机时基带桥登记待关闭端口，GLINK 离线后工作线程跳过处理端口的 `annibale_bb_poll()`，但仍因待处理标志每 2 ms 唤醒。重复输出会挤掉环形日志里的停机现场。

工作树在 `mpss_offline` 时沿用断链的 200 ms 等待，在线与可重连状态保留快速响应。处理 SSR 后丢弃该轮旧 GLINK 状态。`test-annibale-modem-ssr.py` 已覆盖离线等待与重启后旧连接失效，尚需验证实际唤醒和功耗。此改动只处理停机后的行为，首次停机原因仍待确认。

### 7.7 W6D 带 IPA 的停机和重启（2026-12-27）

K90 使用 `modem=3 bb=1 ipa_data=1 ipa_q6_halt=1` 验证，日志根目录为本地 `docs/progress/evidence/k90auto/`。两轮均收到 LAN TAG，4 个 Q6 PROD 完成流控，9 条 Q6 通道返回 `[1,1,1,2,2,2,2,2,1]`、`retries=0`，AP 停机 `rc=0`。PAS 两项均返回 `(0,0)`，DSM1、DSM2 归还后 `mask=0`。

| 轮次 | 结果 | 原始日志及行号 |
|---|---|---|
| A1 `modem_ssr_force=1` | `STOP_ACK` 等待 225 ms，最终 `left off: stop-only diagnostic`，重启计数 0。 | `reuse-w6d-ipa1/run/s010.log` 3158～3159、3558，`s046.log` 21637～21639、21832、22306，`s047.log` 22208～22209。 |
| A2 `modem_ssr_force=2` | `STOP_ACK` 等待 300 ms，700 ms 后再次 READY。事件环 1、WAN、DPM 和中断恢复，`master_ind=1 modem_cmplt=0 ssr=1`，`stage=11`。 | `reuse-w6d-ipa2/run/s037.log` 23442～23445、23635、23711，`s038.log` 23483～23484、23640、23698～23699、23785、24038～24042。 |

A2 的 `s040.log` 第 23846～23853 行记录 5 次 LOC 成功应答。停机后 16、48、217 秒分别读到 `modem_state=4`、`mpss_stops=1`、`ipa_status ready=1` 和 `loc_reg=1`。APFS 提交数为 3339、4098、7054，失败数均为 0。三次读数的 IPA 收发计数均为 0，未验证蜂窝流量。原始记录在本地 `docs/analysis/local/w6d-ipa2/outcome.log`。

### 7.8 重新公告前的 QMUX 注册失败（2026-12-27）

A2 在基带重启前有 71 个客户端，NAS 两条共享端口各有 10、9 个客户端。重启后 217 秒，`nas_reg` 从 2 变为 -1，`nas_radio` 从 12 变为 0。`nas_reg=-1` 表示基带桥当前没有服务系统报告。`pre-bb_sahara.txt` 与 `plus217-bb_sahara.txt` 中 `dms_sets` 均为 1，`nas_changes` 均为 3，期间未观察到新的 DMS SET 或 NAS 状态变化。

1. `reuse-w6d-ipa2/run/s040.log` 第 21264～21296 行显示旧桥撤销端点后立即发送 CTL Sync。CommCenter 随即请求 WMS、DMS、WDS 和 NAS 客户端。此时节点 0 的服务尚未重新公告，`Get Client ID` 返回 `slot -1`。13 个私有客户端分配成功。
2. 同一文件第 21789 行才出现 READY，第 22149～22193 行才收到 Voice、NAS、UIM、WDS、WMS、DMS、LOC 七类公告。第 22366～22379 行仍只有 13 个客户端，NAS 两条共享端口关闭。重启前样本见 `s037.log` 第 22028～22040 行。
3. `modem_loc_status` 的 `dms_mode=5` 来自本轮重新公告后的首次 GET（`s040.log` 第 22251 行）。[libqmi 定义](https://github.com/linux-mobile-broadband/libqmi/blob/main/src/libqmi-glib/qmi-enums-dms.h#L186-L210)中 5 为 `SHUTTING_DOWN`，0 为 `ONLINE`。`bb=1` 时，内核在每次公告后查询一次模式，设置由 CommCenter 发起。`bb_sahara.dms_mode=0` 只记录最后一次 SET 请求，不能据此确认当前射频状态。
4. `bb=1` 时 UIM 客户端由 CommCenter 管理。`uim_card=255` 表示内核没有取得卡状态。`cellular_sim_state=0` 和卡标识未知也不足以判定卡槽中是否有实体 SIM。本轮未验证实卡业务。

工作树将旧客户端失效和 CTL Sync 发送分开，时序见[停机设计 §6](../plan/2026-12-20-cellular-p13-remainder-design.md#6-mpss-ssr-完整时序)。`test-annibale-bb-mux.py` 在旧代码上复现了服务缺失时提前发送 Sync。修改后，前述宿主命令加 `test-qrtr-node5-publish` 共 32 项成功。重连实测见 §7.9。

### 7.9 W6E-1 QMUX 恢复与射频状态（2026-12-27）

本轮沿用 W6D 根盘和 `ipa_data=1 ipa_q6_halt=1`，内核哈希前缀 `3ae47d74d89347b2`。以下日志路径相对于本地 `docs/progress/evidence/k90auto/reuse-w6e-qmux/run/`。

| 阶段 | 原始记录 | 实测 |
|---|---|---|
| MPSS 重启 | `s033.log` 21671、21713、22134～22135、22383 | 基带桥先撤销客户端，`STOP_ACK` 等待 225 ms，DSM 归还后 `mask=0`，两个 PAS 返回 `(0,0)`，700 ms 后 READY。 |
| 重新发出 CTL Sync | `s034.log` 21882、21892、21907、21922、21925、21991、21999、22023 | 节点 0 的 NAS、UIM、DMS 均已公告，端点就绪后才发同步通知。本轮同步后的 71 次 `Get Client ID` 均分配到有效槽位。 |
| QMUX 与 NAS | `s034.log` 22283，`s035.log` 22795、22806～22807 | 共 71 个客户端。NAS 主、副订阅共享端口分别有 10、9 个客户端，`registration=2`，`radio=0`。 |
| DMS | `s034.log` 22105，`s106.log` 18517～18524，`s107.log` 17686 | 重启后首次 GET 返回 5。在 217 秒观察窗口结束后，额外触发一次仅查询模式的 `poll`，MPSS 新应答仍为 `operating_mode=5 offline_reason=0 hw_restr=0`。 |

`docs/analysis/local/w6e-qmux/outcome.log` 中，`nas_changes` 从 3 增至 4，`nas_reg` 为 2，`nas_radio` 从 12 变为 0。`dms_sets` 从重启前到 217 秒后一直为 1。`s034.log` 在 CTL Sync 之后有 5 次 DMS `0x01` 报告注册请求，未见新的 `0x2e` SET。客户端已重建，射频未恢复。

**23G90 原版处理**。`libBasebandCommandDriversQMI.dylib` 的 `radio::QMICommandDriverBase::setupOperatingModeReporting_sync`（`0x2a24a67cc`）构造消息 `0x01` 与 TLV `0x14`。设置模式走 `setOperatingMode_sync`（`0x2a24a8b54`），最终在 `0x2a24a9a48` 构造 `0x2e`。

`0x2a24a6e74` 至 `0x2a24a6e88` 的指示处理先调用 `radio::OpMode::setMode`（`libBasebandCommandDrivers.dylib` 的 `0x2a22e011c`），再把实际模式交给 `radio::CommandDriver::handleOperatingModeChanged_sync`（`0x2a22e2e34`）通知观察者。此处未直接发出 SET。TLV 定义见 [libqmi DMS](https://github.com/linux-mobile-broadband/libqmi/blob/main/data/qmi-service-dms.json#L62-L140)。

`libTelephonyBasebandDynamic.dylib` 在 `0x2a382f464` 注册 `IOGeneralInterest`。`libBasebandManager.dylib` 的 `ResetDetection` 在 `0x2a257e2cc` 区分 `0xe3ff8000`（检测到复位）与 `0xe3ff8001`（基带就绪）。`Baseband Crash Recovery` 回调（`0x2a2606840`）在 `0x2a2606a84` 调用 `BootModule::requestReset`。MPSS 已由内核完成 SSR，此时再发该复位事件有重复重启风险。

另一路 `CPMSKernelClientModule::sKernelEventCallback_sync`（`0x2a27636b8` 至 `0x2a2763720`）只处理 `0xe3ff8014` 至 `0xe3ff8018`，未处理基带离线和上线事件 `0xe3ff8004`、`0xe3ff8005`。

**只读诊断**。`AnnibaleBasebandRadio.inc` 和 `AnnibaleBasebandPolicy.inc` 在 `bb_lock` 下按请求顺序、客户端代次、事务号、消息号和 MPSS 服务代次核对真实应答。`kern.annibale.bb_sahara` 的 `dms_mode` 和 `dms_sets` 记录上层请求的模式和次数。另三项区分请求确认、实际状态和停机前的选择。

| 字段 | 更新条件 |
|---|---|
| `dms_ack` | 最新一笔 SET（`0x2e`）在超时前收到匹配的成功应答。 |
| `dms_seen` | 基带桥收到有效的 GET（`0x2d`）成功应答或 DMS 事件报告（消息 `0x01`、TLV `0x14`）。报告可以先于 SET 应答到达。 |
| `dms_prev` | MPSS 停机时，若同一服务代次的 `dms_ack` 与 `dms_seen` 相同且为 `0`（ONLINE）或 `1`（LOW_POWER），保存该值。其余情况为 `-1`。 |

三项均以 `-1` 表示未确认。停机时清空 `dms_ack` 和 `dms_seen`，下一次 SET 请求会撤销上次确认并清空 `dms_prev`。仅凭 `dms_mode`、`dms_sets` 或 NAS 状态无法确认射频模式。诊断只记录，仍由 CommCenter 管理无线模式。

`test-annibale-bb-mux.py` 使用生产桥代码核对事件先于应答、旧应答晚到、拒绝、成功 GET、低功耗选择和后续模式变化。32 项相关宿主测试成功，24 组变异均触发测试失败。

### 7.10 正常冷启动的 DMS 读数（2026-12-27）

一次正常冷启动后单独读取 `kern.annibale.bb_sahara`，得到 `dms_ack=0 dms_seen=0 dms_prev=-1 mpss_stops=0 dms_sets=1`。该次上层 SET 已获确认，基带桥还观察到 ONLINE。冷启动后 MPSS 未停机，因而没有上轮选择。此记录只覆盖冷启动，SSR 后的射频恢复仍需单独验收。

`kern.annibale.modem_loc_status` 中同名的 `dms_mode` 来自内核独立的 DMS 客户端。`bb=1` 时，`annibale_modem_poll.inc` 在服务公告后发出首次 GET，`annibale_modem_svc.inc` 保存该客户端收到的模式。此后 CommCenter 的 SET 和事件报告由基带桥处理，不会同步刷新该读数。另一次启动留下的较早 GET 无法与本次基带桥的应答配对。

`annibale_modem.c` 的 `bb_sahara` 缓冲区为 768 字节。按现有字段的数值范围估算，含终止符最多 729 字节。宿主用该长度的合成行回放 `tools/k90auto/rsh.py`，末尾三项均完整。现场只需保留上面的五个数字字段，采样摘要缺键时应标记为未采集。

### 7.11 SSR 后 DMS 模式恢复与 #79 审计（2026-12-28）

为解决 §7.9 记录的 MPSS SSR 后射频停留在 `operating_mode=5`（`SHUTTING_DOWN`）问题，`AnnibaleBasebandRadio.inc` 在 `bb_lock` 与工作线程之间增加受控的 SSR 后 DMS 模式恢复状态机，并接入 `AnnibaleBaseband.cpp`（`bb_host_qmux`、`annibale_bb_poll`）与 `AnnibaleBasebandPolicy.inc`（`bb_policy_pending`）：

1. **严格前置条件与冷启动无操作**：仅在 `bb_dms.previous` 为 `0`（`ONLINE`）或 `1`（`LOW_POWER`）时启用恢复，即停机前同一 MPSS 服务代次已确认 `dms_ack == dms_seen`；冷启动或未确认状态 `dms_prev == -1`，完全不武装也不打开独立端口。
2. **订阅触发与 1 秒宽限窗**：在 `CommCenter` 重建客户端并转发 `DMS 0x01`（`SET_EVENT_REPORT`，TLV `0x14=1`）后武装，等待 1 秒再经独立 QRTR 端口 `bb_dms_port` 发送单次 `DMS 0x2e`（`TLV 0x01 = dms_prev`）。宽限期内 `bb_dms_pending()` 返回 `false`，避免工作线程 2 ms 空转；若 `CommCenter` 主动发出 `DMS 0x2e` 或基带已报告目标模式，立即取消恢复并将控制权留给 `CommCenter`。
3. **连续 SSR、飞行模式与失败收敛**：恢复路径保留飞行模式（`dms_prev=1` 仅恢复 `LOW_POWER`），不改写 `dms_sets`；`EAGAIN` 最多重试 8 次，无应答 10 秒超时，收到应答、超时、取消或重置后统一关闭 `bb_dms_port`。成功应答更新 `dms_ack`，待基带 `DMS 0x01` 指示更新 `dms_seen` 后，后续再次 SSR 仍可沿用 `dms_prev`。

**GH #79 静态审计结论（`v0.3.6` `dc35de99`）**：

- [#79 重启后无信号](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/79#issuecomment-8124482519)的两次 `PAS_AUTH_AND_RESET` 均成功，桥报告 `19 clients`、`ctl accepted 2` 和 `ctl fail log suppressed 541`。§7.6 测试机停机后的 `before.log` 第 14070～14071 行分别为 13、8 和 1257，另有 `before2-modem_state.txt` 与 `before2-bb_sahara.txt` 确认离线和停机次数。#79 缺少这两项读数，是否发生同类停机仍待确认。计数含义见 §7.12。
- **Siri 报错「抱歉，出错了，请稍后再试」**：`mkjobs.py` 未禁用 `assistantd` 及相关语音守护进程。反汇编 23G90 `assistantd`（`ADDeviceAuthenticationSessionV1`，`0x1000defa0..0x1000df368`）确认远端会话认证依赖 FairPlay SAP（`FPSAPContextOpaque_`、`FairPlayHWInfo_`），与 App Store、iMessage 处于同一 Apple SEP / `FairPlayIOKit` 硬件边界；具体真机 `assistantd` 日志待实机取证核对是否存在其他本地错误。

本节改动通过 `test-annibale-bb-mux.py --mutations`（ASan+UBSan，含 30 组变异）及全部 `modem`、`bb`、`ipa` 宿主测试。[P13 的 Wave 13～14 真机记录](../backlog/platform.md)显示，显式设置 `ipa_data=1 ipa_q6_halt=1` 后，受控重启 `modem_ssr_force=2` 能将 DMS 从 5 恢复到 0。

### 7.12 #83 单卡升级后无服务（2026-12-28）

[#83](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/83) 在同一台 256 GB K90 上保留数据卷和中国广电单卡，只换 `boot-ios.img`。两次刷入 `v0.3.7` 都出现固件版本空白、读不到 SIM 和持续搜网，中间回刷 `v0.3.6` 恢复。报告中的压缩包 SHA-256 与 [v0.3.7 发布包](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.7) 一致。

[补充反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/83#issuecomment-8137716083)显示，`v0.3.8` 刷入后首次启动有信号，正常重启一次后固件版本又为空，显示无效 SIM 卡但仍可见号码。[两个发布标签之间](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.7...v0.3.8)的内核和用户态改动集中在 USB 运维通道，基带桥、MPSS 驱动和蜂窝启动参数均相同。

[`annibale_modem_init()`](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c) 先发布基带桥，再启动物理基带工作线程。`images 1` 只记录桥收过一次主机镜像请求，`opens 1` 只记录端口打开。`subsystem_sleep` 里的 `+asleep` 取自共享内存中最近的睡眠进出时间。三项都无法判断故障当时 DMS、NAS 和 UIM 能否应答。

两个版本的[独立引导参数](../../hackios-xnu-kernel/xnuloader/mkstandalone.py)均启用 `ipa_data=1`，`ipa_q6_halt` 默认值均为 0。若 IPA 已上电且停机处理走到 [`left off: IPA active`](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_ssr.inc)，内核会让 MPSS 保持离线。§7.11 的射频恢复还要求停机前有已确认的模式，冷启动时 `dms_prev=-1`。原机是否覆盖默认值需查完整启动参数。

用内核 `dc35de99` 和 `f6772ccc` 各自的 [QMUX 宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-mux.py) 模拟节点 0 的服务公告。仅调整模拟路由器和请求顺序，结果见本地 `docs/analysis/local/issue-83/ab.log`。测试覆盖桥的收发行为，未运行原机 CommCenter。

| 场景 | v0.3.6 | v0.3.7 |
|---|---|---|
| 冷启动时 DMS、NAS、UIM 各提前申请 8 次客户端 | 记录 16 次，抑制 8 次，停机 0 次 | 同左 |
| 三项服务上线后轮询 16 次，再由主机重试 | 未主动发 Sync，三项重试均成功，抑制计数仍为 8 | 同左 |
| 模拟重启，依次让三项服务中的一项延迟上线 | 撤销旧客户端时立即向两个端口发 Sync | 缺任一项时均等待，三项齐全后向两个端口发 Sync |
| 停机处理决定保持离线 | 撤销旧客户端时发 Sync | 离线分支直接发 Sync，跳过服务就绪检查 |

`v0.3.6` 和 `v0.3.7` 的 `bb_host_qmux()` 在 CTL 应答的 `slot < 0` 且日志额度用完后累加抑制计数。成功的 Sync 也保留 `slot=-1`。上述离线分支后再发 17 次成功的 Sync 请求，两个版本的计数都从 8 增至 9。仅凭原帖的 `557` 无法确定失败次数或判断 MPSS 是否停机。

`v0.3.9` 的 [`bbq_ctl()`](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_qmux.h) 和 [`bb_host_qmux()`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp) 共用应答错误码 `ctl_error`，只有失败应答消耗错误日志额度。相同的 17 次 Sync 后计数仍为 8，三组延迟公告和保持离线时的 Sync 时序均与 `v0.3.7` 一致，见本地 `docs/analysis/local/issue-83/fixed.log`。[`test-annibale-bb-ctl-log.py`](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-ctl-log.py) 用实际应答验证了 §6 的 431 次失败仍只打印 16 条。

反馈者的两份附件保存在本地 `docs/analysis/local/issue-83/`。`diagnostic-3.7.txt` 第 187～200 行和 `k90-83.log` 第 15826～15839 行分别记录 19 和 20 个客户端。两次故障的 NAS 主、副端口都关闭，客户端、应答和指示计数均为 0。§7.6 测试机在停机后仍保留 68 和 34 次历史应答（`before.log` 第 14082～14083 行）。

| 启动阶段 | v0.3.8 重启后无服务（`k90-83.log`） | NAS 有应答的对照（本地 `docs/progress/evidence/k90auto/reuse-w12-control/run/s033.log`） |
|---|---|---|
| 服务上线 | MPSS 第 3399 行在 650 ms 就绪。NAS、UIM、DMS 分别在第 5510、5559、5633 行上线 | 三项服务在第 3410、3420、3449 行上线 |
| 首次申请客户端 | 第 4056 行打开 QMUX1。第 4065～4068 行申请 NAS 和 DMS 时，服务尚未公告，均返回 `slot -1` | 第 6100 行打开 QMUX1。第 6106、6108 行申请 NAS 和 DMS 时已上线，分别取得槽位 0、2 |
| 后续通信 | 截至第 15839 行，两路 NAS 均未收到应答。日志中未见 `MPSS crash` | 第 11923～11924 行两路 NAS 各有 10、9 个客户端，收到 48、27 次应答 |

故障日志和对照日志都出现过 `svc 0x22` 的 `err 0x2a`，两者首次读取的 `DMS operating_mode` 也都为 5。排查重点是首次客户端申请早于服务公告。两个版本的 `bb_sync_len` 均由 `annibale_bb_modem_reset()` 设置，首次启动时服务上线不会触发这条重连通知。仍需在原机验证服务就绪后重新申请能否恢复读卡和驻网。

`v0.3.7` 的 K90 控制诊断最多保留 24 KiB 内核日志尾部。原机复现后，在重启前按 [#83 采集步骤](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/83#issuecomment-8137358119)保存内核日志，再补采 `kern.annibale.modem_state`、`kern.annibale.bb_sahara` 和 `kern.annibale.ipa_status`。`v0.3.9` 的[诊断导出](../../hackios-xnu-userland/userland/src/apps/annibale_diag_export.c)已在 `[sysctls]` 单列这三项。原始日志留在本地，只分享脱敏结果。

- `mpss_stops=0` 时，按时间核对 `READY`、`GLINK IPCRTR up`、节点 0 的 DMS（`0x02`）、NAS（`0x03`）、UIM（`0x0b`）公告与首次 `Get Client ID`。任一 QMI 服务上线即可令 `modem_state` 升至 4，三项需分别核对。
- `mpss_stops>0` 时，先找首次 `MPSS crash reason` 和 `MPSS crash #` 的处理结果。只有实际重启时，才核对第二次 `READY`、三项公告、`QMUX CTL Sync sent` 和 `dms_prev/dms_ack/dms_seen` 的先后与取值。

### 7.13 #83 首次连接与重启复测（2026-12-28）

[预发布版 v0.3.8-bb.1](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.8-bb.1) 基于 v0.3.8。内核 `6267be2e` 在 `modem=3` 下先创建两个 QMUX 接口并保留引用。节点 0 的 DMS、NAS 和 UIM 都公告后，调制解调器工作线程才在锁外注册这两个接口，各注册一次并释放所持引用。PBL 和 Sahara 保持原来的启动顺序。若在首次注册前发生基带复位，桥继续等待服务上线，不向尚未打开的端口投递 Sync。接口注册后的基带重启仍沿用 §7.9 的通知流程。

[`test-annibale-bb-mux.py`](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-mux.py) 用模拟 IOKit 和 QRTR 运行实际的接口创建、服务查询和客户端申请代码。旧版在服务尚未上线时就注册了 QMUX，延迟公告用例失败。修订后，服务提前上线、三项服务分别晚到、首次注册前复位以及 `modem=0` 四种情形均成功。启用实体基带的三个用例均能申请 NAS、DMS 和 UIM 客户端，NAS 收到一次与原事务匹配的模拟应答。

用户态 `39cace5` 将 §7.12 的三项只读状态加入脱敏报告。[反馈者的原机复测](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/83#issuecomment-8138895033)沿用原分区、同一数据卷和中国广电单卡。刷入后首次启动、在 iOS 中正常重启一次、从 Android 切回 iOS 三种场景下，调制解调器固件版本均可见，SIM 有效，信号和通话正常，关闭 Wi-Fi 后蜂窝数据可用。故障未复现，反馈者未导出本轮诊断报告。

正式版 `v0.3.9` 的内核 `dff3b6a0` 和用户态 `760a3f5` 沿用上述修复。两版的基带桥、诊断导出和相应回归测试文件逐字节一致。
