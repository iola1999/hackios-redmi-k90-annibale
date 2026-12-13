# task-9 蜂窝 START 阻塞交接（2026-12-13）

## 1. 背景与目标

K90 的原版 CommCenter 已通过桥与 MPSS 通信。WDS Start 仍未取得有效句柄，IPA 实际收发也未通过验收。协议字段、历史提交及原始帧复核见 [P13 §6.1](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#61-12-月-13-日复核-wds-start-与-ipa-初始化)。

## 2. 接手时的实现与验证范围

- `BB_PATCH_COMM_CENTER` 默认开启。`task8-final-check` 使用修改了两处检查的 CommCenter 副本，观察期间进程 PID 保持不变。
- `AnnibaleBasebandClients.inc` 已分发 AppleIPAppender 的 21 个选择子。选择子 16 的掩码、选择子 20 的异步保存等行为参考 NX789J。
- `pdp_ip0..3`（mux 1..4）已创建。接口注册、取得 IP 参数、DMA 完成和业务双向收发分别验收。
- loader 载荷容器上限从 55 MiB 调至 128 MiB（`PAYLOAD_BASE 0xEB700000`，DTB 边界 `0xF3800000`）。新独立镜像已刷 `boot_a` 并冷启验证，原镜像备份在 `out/boot_a-before-limit.img`。
- IPsec 3DES（源自 NX789J 的 `mc_des.inc`，含 MPL-2.0 声明）及 ESP 空指针检查已随内核构建。IMS 注册和实际业务待验。
- `final-check2` 运行 `libannibale-bb.dylib` 的六个钩子、RTP 别名与条件检查，保留原标量值。CommCenter PID 未变，IMS 补丁触发 160 次。`BB_INJECT` 默认关闭。
- 同一 QRTR 客户端先执行 DPM Open，再执行 WDA GET、SET 和 GET 复查。MPSS 接受了去掉 QoS 字段的 WDA SET。桥在仅含 mux 的 Bind 请求中加入端点 `4:1`，旧交接记录 50 次成功应答。
- 桥在本地应答 `DeleteAllProfiles` 和 `ResetAndModifyProfileSettings`。这两项的成功应答来自桥，尚未在真机确认拦截。`SET_IP_FAMILY` 和 `GET_SETTINGS` 的应答处理由宿主回放验证，实际地址仍待从有效会话读回。

## 3. 停用保留项

此前五轮测试在尝试写入 `supportedPDPContextCount=4` 和 `getPacketFilteringVersion=0` 时观察到 CommCenter 崩溃。共享缓存页的写保护行为仍待核对。`BB_LAND_MASK` 默认值为 0，两个原值分别是 10 和 3。

## 4. Start 拒绝与排查偏差

12 月 12 日 21:46 至 13 日 00:07，主会话发起 26 次 `cycle.py` 调用，13 次主动停止后台任务。40 条命令以 `sleep` 开头，设定时长合计 51 分 20 秒，其中部分与后台工作重叠。调用次数只统计启动尝试，完整验收须另查轮次结果。

- 21:47 起，请求改写依赖一个未经真机验证的历史成功假设。原始记录及提交日期见 [P13 §6.1](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#61-12-月-13-日复核-wds-start-与-ipa-初始化)。
- 23:16 的独立 WDS 复测也返回 70。桥、自测、独立轮询三条路径的请求来源和绑定顺序不同，须分别记录首个请求、匹配应答和会话状态。
- 旧自测会改变当轮档案。重启后的列表须在首次修改前读取，已登记的 `p09` 系列只用于对照旧结果。
- 同一张 SIM 在原厂 Android 下可上网。HackiOS 的注册、PS 附着和数据收发须分别核对。

## 5. 接手后的修订

接手时三个仓库都有未提交改动。内核工作树基于 `f29b7683`，`432c7a29` 为较早的基带桥提交。`p09a-instance-check` 只确认 WDS 公告的实例和版本。

- WDS 桥保留 CommCenter 的 Start 字段，独立客户端默认只请求主 PDP。`bb_wds_selftest=1` 只记录请求与应答摘要。旧自测曾创建、修改档案，本轮未执行这些操作。
- DPM、WDA 首读、设置和复查各用独立事务号。复查要求 RAW IP 和上下行 QMAP v1。桥不再用第一次失败的错误码应答后续合法重试。失败来源与验证方法见 [P13 §6.1](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#61-12-月-13-日复核-wds-start-与-ipa-初始化)。
- 基带工作线程在 QRTR 分发后分步推进 IPA 初始化，并在数据路径就绪时处理收发完成事件。宿主回放已复现并修复缓冲区复用后旧事件重复交付或提前释放、撤销发送回调后其他 PDP 仍显示在线的问题。
- 上电代码在互连请求完成后单独申请 IP0 核心时钟。任一请求未确认即停止初始化。启动上电流程后，直到硬件停止可确认前，返回 loader 时保留相关内存。

## 6. 本批真机结果与下一步

本批通过 RAM 载荷验证，均关闭 WDS 拨号和 IPA 数据路径。轮次原始材料保存在 `docs/progress/evidence/k90auto/kernel-12377-<轮次>/`。`manifest.json` 用于核对登记内核，实载摘要取 `run/attempts.json`。

| 轮次 | 内核 / 实载 SHA-256 前缀 | 实测范围 |
|---|---|---|
| `p13-obs1-p13-nasobs` | `062b2ea22069` / `8e4cdf488457` | [独立只读模式](../plan/device-test-playbook.md#4-启动测试轮)下卡 1 为 `DETECTED`，主、辅 GW 均未分配。只查到全局待机偏好和默认数据订阅，未进入逐订阅查询。 |
| `p13-obs2-p13-native` | `1e7c2b9076e4` / `0a3daf68f1bb` | 原版桥发布 22 项服务，5G 注册、PS 附着。观察中出现重新搜网，随后恢复。留机复查 `tick=7200 restarts=0`，默认路由走 `en0`。 |
| `p13-obs3-p13-clockobs` | `3abc68f4b8a0` / `d7ec17da7339` | 同一桥配置复核 IP0 与 DRV2。先观察到 5G 注册和 PS 附着，末次截图处于呼叫界面，已暂停设备操作。呼叫过程见 [P13 §7](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#7-语音和短信)。 |

ARM64 整核构建成功。基带桥、独立客户端、IPA、QRTR、RPMh 和共用 SMMU 回收等 31 项宿主测试均成功。另执行 `test-annibale-bb-mux.py --mutations`，17 处故意改错的版本均触发失败。三轮未发起 WDS Start，修订后的 Start 请求仍待真机复测。

用户在 `p13-obs3-p13-clockobs` 轮中手动拨号，呼叫未接通。待机时通知栏信号格为空，拨号时短暂出现一格。基带对信号查询返回成功；实际信号值、呼叫状态和信号格的对应时机待核对。日志位置和历史对照见 [P13 §7](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#7-语音和短信)。

本轮没有进入移动数据验收：载荷包含 `modem_no_wds=1`，未包含 `ipa_data`，实测也没有 WDS Start、运行参数或 IPA 收发事件。当前数据流量不可用属于测试参数和数据通路尚未开启的直接结果，不能据此判断真实 WDS 会话已经失败。

- [平台待办 P13 WDS](../backlog/platform.md)列出硬件预检和业务验收条件。优先确认 AP 的 DMA 映射、GSI 资源及安全停机方式，随后核对 IPA 共享内存、初始化握手和 WAN 端点。未确认前保持现有上电限制。
- 移动数据须同时确认会话句柄、有效运行参数、接口路由、双向流量及断开清理。通话和短信按[各自的业务结果](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#7-语音和短信)验收。

## 7. 信号与呼叫诊断候选

ARM64 内核 `xnu12377-p13-radio-diag.bin` 构建成功，SHA-256 前缀为 `82a2ac053b60`。8 组宿主测试成功，包括桥、异步读取、NAS、VOICE/WMS、WDS、IPA 初始化与端点检查。桥回归拒绝了 17 处故意改错的版本。新增日志覆盖默认关闭、格式错误、信号读数和呼叫字段，测试中未输出主叫或被叫号码。

候选未上机。下一轮仅启用 `bb_radio_diag=1`，保留 `modem_no_wds=1` 和现行 IPA 上电限制。对照同一轮的待机、呼叫及呼叫结束时间，查看通知栏、NAS 服务与信号读数；如用户在设备上拨号，再核对 VOICE 状态。移动数据单列验收，前提见 [P13 §6.1](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#61-12-月-13-日复核-wds-start-与-ipa-初始化)。

## 8. 移动数据与 IMS 注册验收（2026-12-13）

本轮接手后陆续定位并修复了 WDS 档案初始化、IPA 5.5 端点停滞、`pdp_ip` 链路层模型与 Skywalk 委托、SIM 激活及 Apple 私有 `WDS 0x5561` IPv6 DAD 通知五处根因，最终以清理版内核 `12377-p13-ipa19`（SHA-256 前缀 `0ed0e03efc1e`）通过纯默认参数验收。详细根因与契约见 [P13 分析文档](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#12-月-13-日移动数据与-ims-注册根因收尾)。

- WDS 档案清理与端口绑定：`annibale_bb_qmux.h` 对 `DeleteAllProfiles (0x00cd)` 返回 `BBQ_ERR_NOT_SUPPORTED`，放行 `ResetAndModifyProfileSettings (0x00c7)` 到 MPSS，且在 `BBQ_WDS_STOP_NETWORK` 应答时保留 `wds_mux_id` 直到客户端释放。
- IPA 5.5 硬件端点与原始 IP 接口：`annibale_ipa_ep.inc` 修正 `IPA_EP_SEQ(2)=0x4`、`IPA_EP_STATUS(2)=0x22d`、`IPA_EP_PROD_CFG(24)=0x1`；`annibale_ipa.c` 与 `annibale_ipa_data.inc` 将 `pdp_ip0..3` 改为原生 `IFNET_FAMILY_CELLULAR` / `IFT_CELLULAR` / `DLT_RAW` 零字节 L2 头，并切换至 `IFEF_TXSTART`（`ipa_start` + `ifnet_dequeue`）且移除 `IFNET_INIT_NX_NOAUTO`，使 XNU 自动挂载 Skywalk compat netif 与 flowswitch，打通 `rd0`（`CoreTelephonyHOVI`）向 `pdp_ip1/2` 的双向转发。已删除无引用的 `annibale_ipa_arp.inc`。
- IPv6 DAD 完成通知：`annibale_ipa.c` 在发出非链路本地 ICMPv6 DAD NS 时调用 `AnnibaleBasebandWds.inc` 的 `annibale_bb_notify_ipv6_dad`，向对应 IPv6 WDS 客户端发送 Apple 私有指示 `WDS 0x5561`（TLV `0x01`，17 字节为 16 字节 IPv6 地址加 1 字节前缀长度），解除 `CommCenter` 10 秒 `kDADMissing` 拆链。
- 默认开关更新：`tools/k90auto/make-payload.py` 与 `hackios-xnu-kernel/xnuloader/mkstandalone.py` 默认启用 `modem=3 bb=1 ipa_data=1 modem_no_wds=0 bb_sim_activation=1 modem_nas_usage=2`，`tools/k90auto/package.py` 默认启用 `BB_INJECT=1`（对应 `userland/build.sh`）。
- `12377-p13-ipa20` 至 `12377-p13-ipa24` 稳定性与 IMS 修复：`annibale_qrtr.c` 增加 `QRTR_RESUME_TX` 队列与优先补发消除共用 NAS 端口阻塞；`annibale_net.c` 与 `wifi/lx/src/lx_join.c` 用 `net_tx_lock` 同步链路下线顺序修复控制中心 Wi-Fi 关/开竞态；`AnnibaleBasebandWds.inc` 在 `WDS 0x20` 返回 3GPP/MobileIP 详细错误时补发 `WDS 0x22` 断连指示，解除 `pdp_ip1` 在 `qmiOnline: pend` 的死锁；`annibale_modem_ssr.inc` 在 `!annibale_ipa_return_safe()` 时停机留离线，避免 IPA 活动期间二次拉起 MPSS 触发整机 `HARD_RESET`。

| 轮次 | 内核 / 实载 SHA-256 前缀 | 实测结果 |
|---|---|---|
| `p13-ipa18-ims1` | `e5e59f8244f8` / `ba91d2d1446a` | `pdp_ip0` 双栈数据、`pdp_ip1` `rd0` 委托与 `ipsec2/ipsec3` 打通，ESP 收 14 包、发 23 包全部鉴权通过，CommCenter 进入 `ImsRegistrationState: kRegistered (Voice+Sms)` 并上报 `isVoLTECallingAvailable=1`，小区重选后自动重注册（ESP 增至 20/36）。 |
| `p13-ipa18-stab1` | `e5e59f8244f8` / `12377-p13-ipa18` | 跨过 250 秒运行检查（`tx=853/txc=853`，`rx=1146`，`rxe=1147/0`），`pdp_ip2`（`mux=3`）同样完成 `IMS registered for SMS: true` 注册，零 MPSS 断言与零 RX 错误。 |
| `p13-ipa19-final` | `0ed0e03efc1e` / `3a7fd0d74e4a` | 纯默认参数完成 5G `kNR` 与 `kLTE` 双制式 `IMS Voice+Sms` 注册（`IMS registered for SMS: true`）、ESP 7 收 / 13 发零错误、`pdp_ip0` 收发 1.16 MB 零 RX 错误（`tx=953/txc=953`，`rxe=1441/0`）、`en0` 共存，桌面原生显示信号格、`5G` 与运营商名。 |
| `p13-ipa21-live` | `12377-p13-ipa21`（`modem_nas_usage=2`） | 连续运行 13 分钟以上零 MPSS 崩溃，共用 NAS 端口 `in flight 0, dropped 0`；控制中心关闭 Wi-Fi 切至 `pdp_ip0` 5G（`tx=1160/rx=1652`，零 RX 错误）再重新开启 Wi-Fi，完成双栈回连零卡死。 |
| `p13-ipa24-final` | `7cc5e284139b`（纯默认 `modem_nas_usage=2`） | `WDS 0x22 fail ind sent cid=8 mux=2 ip_ver=4 vcer=6:51` 放行 `pdp_ip1` IPv6、`rd0` 与 `ipsec2/ipsec3`（SIM 刷新后自动重建），控制中心 Wi-Fi 关/开与双栈回连通过；纯蜂窝上行发包后第 217 秒仍触发 `rtsar_framework.c:3546` Smart Transmit 许可断言，SSR 保护仅下电基带（`left off: IPA active`），整机未复位、iOS 与 Wi-Fi 全程正常。 |
| `p13-vonr-qos1` | `3984447b0726`（`12377-p13-ipa25`，纯默认 `modem_nas_usage=2`） | `userland/mkjobs.py` 放行 `avconferenced`、`annibale_bb_qmux.h` 为 `QMI QOS 0x04/0x002b` 补齐 `TLV 0x10`（4 个客户端均答 `err=0x0`）、`AnnibaleBaseband.cpp` 应答 `0xe1/0x0038` 成功。实测拨打 `10086` 收到 5QI=1 `QMI_QOS_GLOBAL_QOS_FLOW_IND (0x0031)` 并 `SIP/2.0 200 OK` 接通 8 秒，`avconferenced` `AudioIO 479/479` 双向 RTP 正常（`pdp_ip1` 401/410、`rd0` 397/397 零错误），正常 `SIP BYE` 挂断。 |
| `p13-vonr-sms1` / `p13-vonr-sms2` | `977eac55ea78`（`12377-p13-ipa26`，纯默认 `modem_nas_usage=2`） | `kern_minimac.c` 实现 `SANDBOX_SYSCALL_CHECK (2)` 沙盒状态查询后，`MessagesBlastDoorService` 常驻零崩溃（`minisandbox: request 2: answered`），`imagent` 解除同步 XPC 阻塞，`MobileSMS` 首次打开正常渲染并进入 `10086` 对话页；`p13-vonr-sms2` 同开机联合复测拨打 `10086` 5G SA VoNR 接通 4 秒（`pdp_ip1` 282/285、`rd0` 278/274 零错误）并经用户外线实测来电振铃与接通正常，随后在开机约 217 秒处触发 `rtsar_framework.c:3546` 断言下电基带（`modem_state=0`、`mpss_stops=1`）。 |
| `p13-qtee3` | `db3e75b5e92b`（`12377-p13-qtee3`，纯默认参数） | 新增 UFS RPMB W-LUN `0xC4`（`annibale_ufshc_rpmb.inc`）、QTEE ShmBridge/SMCInvoke 与 RPMB/FS/TIME 监听器（`annibale_qtee.c`、`annibale_qtee_fs.inc`，含 `0x72000202` 注销 UEFI 残留 RPMB 监听器）及 QRTR `qteels_v01`（`0x423`，`annibale_modem_qteels.inc`）。实测 `persist` ext4 载入 23 个文件、UFS 4.0 RPMB 与 `CPFM (UID 119)` 完成 7/7 次加密许可校验（`qtee_pfm_err=0`、`rpmb_ops=23`、`fs_ops=279`）；连续运行 16 分钟以上零 `rtsar_framework.c:3546` 崩溃，`modem_state=4`、`nas_reg=1`、`nas_radio=12`（5G SA）、`mpss_stops=0`。关闭 Wi-Fi 后实测纯蜂窝 `pdp_ip0` IPv4/IPv6 双栈默认路由、双栈 DNS 与公网 HTTP/HTTPS 收发全部通过，且用户实测原生短信收发正常。 |

- 宿主回归：`test-annibale-qtee.py`、`test-annibale-modem-loader.py`、`test-annibale-modem-voice-wms.py`、`test-ufs-handback.py`、内核 MiniSandbox 与基带桥变异测试、`tools/bootargs.py --check` 与 `tools/check-docs.py` 均成功。
- 剩余待办：补齐 IPA 5.5 Q6 EE GSI 通道停机（`gsi_halt_channel_ee`）以支持带 IPA 活动时的 MPSS 完整 SSR 重启。
