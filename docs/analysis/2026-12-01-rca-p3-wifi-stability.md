# P3 Wi-Fi 长稳根因排查（2026-12-01）

跟进 [P3](../backlog/platform.md)。2026-12-01 的静态分析和真机记录复核见 `out/rca-2026-12-01/p3/notes.md`（已确认 16、推测 4、缺口 4）。后续各轮注明了宿主与真机的验证范围。

## 1. 结论（部分定因：短路径已闭合，长稳残余风险集中在底层 station 能力简化）

Wi-Fi 图标灰与显式离开后自动重连已通过真机验收。W8-3 验证了扫描期间关开，W12 在宿主复现并修正了关联期间切换网络时丢失回连目标的问题，详见 §18.5～§18.6。高干扰断链和跨 AP 漫游仍需真机验证。噪声和信噪比已接入信道调查结果，发送速率取自关联对端的固件统计。

## 2. 现象与已有记录

- 控制中心关开 Wi-Fi 图标灰（`tgl33`）以及 `cwjoin`/`sets 22 leave` 后自动重连（`b5r73`）均已验证通过。
- 图标灰的根因已定为内核代办 standing join 与 wifid 枚举时机错位；修复是在 power-on 且 standing join 会排队时延迟 POWER(1) 事件。
- `b5r73` 中 `cwjoin` 退出 0、无 `-3905`、无 `kev_post_msg` 错误；显式 leave 后约 6 秒由 wifid 以 `lastJoinReason:Auto` 自动扫描并重连。
- 扫描队列容量为 8，扫描请求按 FIFO 逐个执行；既有 `tgl14` 记录说明修复后 type-1 与 type-2 扫描都能真实执行。

## 3. 根因与证据链（已确认）

- 上电成功且需要自动回连时，站点线程通过 `power_report_pending` 延迟上报 `POWER(1)`。有效关联完成时先补发 `POWER(1)`，再发 `JOIN_DONE`，仅在成功时发 `LINK(1)`。关闭 Wi-Fi 会取消延迟上报，显式离开会补发，手选网络接替自动回连时由新请求完成上报。
- POWER 与 LINK 事件不再是空载荷；LINK up 填 SSID、BSSID、RSSI、SNR、noise，LINK down 留空 SSID/BSSID。`sets 564` 在已经关联时也补发 SSID、BSSID、LINK 与 LQM。
- `EVENT_ASSOC_DONE` 带 `join_result` 与 `flags=1`；`join_result` 初始为 `0xffff`，set-join 时复位并记录请求时刻。
- 内核事件补丁已进入 series，`kev_post_msg()` 对超过 MLEN 的消息改用 `m_getcl`；批 23 已把原静默丢包定位到 500 B `EVENT_ASSOC_DONE` 与 512 B LQM 的 `EMSGSIZE`。
- 显式离开时 `boundary_leave()` 断开当前网络并清零 `last_error`，站点线程发送 `LINK(0)`。后续恢复由 `wifid` 扫描并自动关联。
- AP deauthenticate/disassociate 时驱动清 joined、下调链路并以 `ECONNRESET` 调 `lx_os_station_lost()`；事件层把非 0/1 状态编码为 involuntary、reason 4，并清空 SSID/BSSID。
- `annibale_sta_lost()` 本身只上报事件，不排 standing join，也不直接重试；standing join 只在启动装载、power-on、驱动重新 attach 与 join 失败 fallback 四条路径自动排队。
- [驱动](../../hackios-xnu-kernel/wifi/lx/src/lx_80211.c)在已关联时记录丢失信标。若当前接入点恢复发送有效信标，驱动清除标记。如果收到 `connection_loss` 时标记仍在，驱动清除 `joined` 并上报 `ECONNRESET`。`ieee80211_restart_hw()` 仍为空。
- join 前从已听到结果中选信号最强者，必要时定向扫三次；关联后没有看到按信号劣化重新选择同 SSID 另一 BSSID 的路径，文件头也列出 roaming 未实现。
- 已关联 RATE 的修复和验证见第 13 节。RSSI 来自驱动状态，缺失时的部分接口回报 −55。噪声和信噪比现使用同信道的固件读数，见第 12 节。
- 原实现扫描队列满时丢弃最早的排队请求。现行实现向新请求返回 `EBUSY`，保留队列及结果读取位置。
- 关联重试与离开、关开和改选网络共用站点锁，等待期间可被新请求唤醒。实现与回归见 §11 和 §18.6。

## 4. 推测

- 长稳主要残余风险集中在底层 station 能力简化；POWER/ASSOC_DONE 事件修复缺失已排除。真机判据是受控非自愿断链后是否出现 involuntary LINK down 与 wifid auto-join。
- 高干扰下即使 wifid 能 auto-join，固件噪声和派生信噪比已可查询。这些指标与弱信号下漫游决策的关系尚未验证。
- 扫描队列满时，23G90 的 wifid 在收到 `EBUSY` 后有延时重试分支。宿主回归填满八个槽并发出第九个请求，旧实现先完成第 2 项，修复后第九项返回忙。腾出一格后重试，共完成 9 项。真机已启动该版本，队列满载仍需按实际使用观测。
- `annibale_sta_lost()` 不自动重排 standing join 符合避免内核代办关联的方向，但前提是 wifid 已正确学习关联状态并能处理 involuntary LINK down；该前提未在 AP 主动踢线场景验证。

## 5. 已排除的原因

- POWER(1) 与 standing join 的枚举时序错位：已作为图标灰根因修复，`tgl33` 通过。
- POWER、ASSOC_DONE、LINK 关键事件空载荷或 mbuf 长度导致的静默丢包：已修复并验收。
- 显式 leave 后不能自动重连：`b5r73` 已由 wifid auto-join 实测恢复。

## 6. 修复方向

在信标丢失并确认断链后，核对 `wifid` 是否收到非自愿断链通知并自动重连。漫游应按实际链路质量选择 BSSID，队列满载和等待期间改变连接状态仍需真机记录。

## 7. 缺口与所需条件

- p22r0 与 p22r1 的观察窗约为 58、65 分钟，覆盖同一环境内维持连接的场景。缺少高干扰、跨 AP 漫游与日常多日运行的样本。
- 没有 AP 主动 deauthenticate/disassociate、AP 重启、弱信号或同 SSID 多 AP 场景下的自动重连证据。
- 发送速率已按当前关联发布，高干扰和漫游判据仍待验。
- 扫描队列溢出、join 重试并发读、驱动重新 attach 后 standing join 三条低概率路径没有真机覆盖。

## 8. 扫描超时与取消

宿主复现了两处独立问题：定时工作在转入运行队列期间可漏掉同步取消；ath12k 持 `wiphy` 同步取消时，旧超时回调又等待同一把锁。队列修复使转移和取消使用同一锁；驱动补丁让定时回调只投递 `wiphy_work`，实际扫描终止由持 `wiphy` 的工作执行。两份改动需一并使用。通用同步取消及失联回调的语义不变。

隔离 A/B 使用同一内核构建配置和根卷，链接时只换 WLAN 对象。真机两臂的扫描请求均成功，分别返回 18 和 16 项，且命令后观测到驱动报告 `completed type=2 reason=0`。未触发取消或超时；两臂均未执行主动离开网络，重新关联未验收。候选保持运行，未见 GPU 停提或 SpringBoard 更替。

宿主复现了扫描处于 `RUNNING`、固件报告 `CANCELLED` 或 `TIMEDOUT` 却被上报为成功完成的问题。ath12k 保留这两种状态后，宿主回归通过；ARM64 XNU 整核链接也已通过，详细链接日志和最终强符号均确认使用了新驱动对象。

真机验收需在同一笔扫描中对应固件的 `CANCELLED` 或 `TIMEDOUT`、驱动仅一次 `aborted` 上报，以及回到 `IDLE`。随后核对下一笔扫描独立成功。此前普通扫描的 A/B 未覆盖这些条件。

## 9. 轮次与产物

P3 只适合观察型轮次：第 1 轮保持当前网络长时间连接并周期记录 link state、RSSI、lastJoinReason、deauth/disassociate、扫描次数、DHCP/默认路由与重连；第 2 轮只制造一次受控非自愿断链；第 3 轮只改变弱信号/高干扰射频环境。AP 重启或环境改动需用户同意。产物为 `out/rca-2026-12-01/p3/notes.md` P3 节与本文档。复核记录：`lx_80211.c:445-455` 两个回调仅打印逐字核对一致，路径位于 `hackios-xnu-kernel/wifi/`。队列满载现已向新请求返回 `EBUSY`，见第 4 节。

## 10. P13 静默载荷的 Wi-Fi 连通性

12 月 4 日，旧 P13 静默载荷启用 `pcie=10`。MHI 和 WLAN 固件就绪，内核创建 `en0`。载荷缺少设备出厂 Wi-Fi 地址，驱动拒绝创建 station。日志同时记录 `firmware-2.bin` 返回 `ENOENT` 和固件就绪。

对照保持内核、辅助盘、启动卷和其他启动参数相同，只在启动参数中补入设备的出厂 Wi-Fi 地址。恢复轮完成扫描和关联，`en0` 为 active，经 DHCP 获取 IPv4 地址，默认路由走 `en0`。

同一开机以 `modem=0` 运行。随包 `net_test` 在 12 秒限时内解析 `example.com`，HTTPS 返回 HTTP 200，退出码为 0。默认路由与 Reachability 结果确认流量走 Wi-Fi。

## 11. 关联重试的等待与设置扫描

同一开机中两次打开 Wi-Fi 设置、返回主屏。与操作前的日志相比，固件新增四次扫描开始和四次正常完成，完成原因为 0。退回主屏后仍有扫描正常完成，再次打开设置也能完成扫描。整个窗口内 en0 保持连接，默认路由仍走 Wi-Fi。设置退出未产生固件取消回执。

旧站点线程在等待 350 ms 前读取离开和电源请求，等待结束后直接再次关联。内核 `32b72083` 改为持站点锁检查请求，与提交请求的一侧使用同一事件唤醒。等待期内收到离开、电源变更或驱动卸载时跳过重试。普通唤醒沿用原截止时间，连续失败最多重试两次。[站点线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sta.c)

当轮宿主回归覆盖首次成功、一次重试成功、连续失败、开始等待前收到离开请求，以及等待期间的离开、电源变更、卸载和普通唤醒，八项全部通过。扫描 FIFO、ath12k 超时与取消的既有检查也已通过。W12 增加等待期间切换网络的场景，见 §18.6。物理设备在关联失败后的 350 ms 内收到请求、固件取消及高干扰漫游仍待验收。[重试回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-join-retry.py)

修复内核用相同启动配置在 K90 正常开机，系统自动关联已保存的网络并取得 IPv4，默认路由走 en0。HTTPS 返回 200，1.36 秒读取 577 字节。随后锁屏和唤醒，Wi-Fi 仍保持连接。此次开机覆盖正常关联与联网，关联失败期间的取消仍按上节条件跟踪。

## 12. Apple80211 的信道噪声和信噪比

K90 固件在扫描时报告每个信道的噪声底。旧内核的 Apple80211 NOISE 与当前网络查询均固定返回 −95 dBm，链路通知还使用固定信噪比。`d85bb54a` 按频率读取 ath12k 已缓存的信道调查结果，再用同一记录中的 RSSI 和噪声计算信噪比。查询不向固件发起新的调查。缺少有效调查时，扫描结果的噪声有效标志为 0，单独读取 NOISE 返回 `ENXIO`。

| K90 同一关联信道 | RSSI | NOISE／当前网络噪声 | 当前网络 SNR |
|---|---:|---:|---:|
| 原内核 | −27 dBm | −95／−95 dBm | 68 dB |
| 修复后 | −27 dBm | −96／−96 dBm | 69 dB |

修复轮同频固件事件的噪声底为 −96 dBm，状态为成功。Wi-Fi 默认路由上的 HTTPS 请求返回 200，接收 577 字节。宿主回归核对链路事件的测量值、未知输入和断开事件，真机对照覆盖已关联状态的两条查询。高干扰和多 AP 漫游继续单列验收。

## 13. 已关联对端的发送速率

旧内核对 Apple80211 RATE 的每次查询都返回 54 Mbit/s。内核 `d85bb54a` 在查询时读取当前关联对端的 ath12k 发送速率，在数据路径锁内复制固件统计，随后换算为接口所用的整数 Mbit/s。转换覆盖目前协商的 legacy、HT 和 VHT 编码。没有对端记录或无法解释编码时，RATE 返回 `ENXIO`。

K90 旧载荷在一次 HTTPS 请求前后均返回 54 Mbit/s。只更换内核后，三次 HTTPS 请求前后的六次查询均返回 867 Mbit/s，三次 HTTP 状态均为 200。该数值为对端的物理层发送速率，本轮未测应用吞吐量。宿主回归覆盖 15 种编码和四种查询不可用的情况。[速率读取与换算](../../hackios-xnu-kernel/wifi/lx/ath12k/lx_mac80211.c) · [宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-rate.py)

## 14. 12 月 6 日复用载荷缺少出厂地址

蜂窝诊断载荷带 `pcie=10` 和 `wifi_station=1`，无线固件也报告就绪。驱动随后记录 `none was given (wifi_mac)`，`en0` 保持断开。保留内核、辅助盘和启动卷，只补地址后，K90 自动关联已保存的网络，取得 IPv4，IPv4 默认路由经 `en0`。

改用 `cycle.py --reuse --require-wifi` 复测。开机解锁后第 6.79 秒读到链路已连接且有 IPv4，第 12.62 秒读到默认路由也已切到 `en0`。脚本随后取得桌面截图并保留 iOS 运行，18 份快照未见 SpringBoard 重启或 GPU 停止标记。Wi-Fi 检查只读接口和路由。该轮 WDS 保持关闭。

用共享桌面配置新打包后再跑 `reuse-cmcc-desktop-sop`。开机解锁后第 16.26 秒，`en0` 的链路、IPv4 和默认路由三项都通过。设备再次保留在 iOS 桌面。

日常载荷默认启用 Wi-Fi。打包会检查出厂地址和固件，已有载荷缺少地址时由 `cycle.py --reuse` 重新生成。具体用法见[真机调试手册 §4](../plan/device-test-playbook.md#4-启动测试轮)。

## 15. P27 首次搜索与已保存网络重连

跟踪：[GitHub #15](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/15)。

2026-12-14 复核 [#10 的 v0.2.8 反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10#issuecomment-7608078041)。用户首次搜索并加入网络约等了两分钟，之后约 10 秒能看到列表。两份附件来自不同开机，无法用第二份的扫描耗时解释第一轮的等待。

| 附件 | 能确认的阶段 |
|---|---|
| [首次搜索日志](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10#issuecomment-7580825628) | 第 8020 行 `wifid` 请求被动扫描 3 个信道，每个 110 ms，网络名长度为 0。第 8072 至 8076 行固件开始扫描，同时启动 802.11d。日志结束前未见完成事件。 |
| [连接成功日志](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10#issuecomment-7583762588) | 第 3058 行 `loaded standing network`，第 3080 行按名称扫描 98 个信道，第 4636 行报告 12,407 ms。第 4862 行关联完成，随后一次单信道扫描才在第 4913 至 4914 行报告 `a scan for the kernel` 和 `a scan is over`。 |

[站点线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sta.c)读到已保存网络后可主动发起关联。[关联代码](../../hackios-xnu-kernel/wifi/lx/src/lx_join.c)在缓存里找不到目标时会按名称扫描。设置页的 `SCAN_REQ` 经 `boundary_scan` 执行，完成后由站点线程发布结果和 `ANNIBALE_STA_SCAN_DONE`。802.11d 与两轮扫描同时开始，额外耗时还需单独测量。

宿主复现了另一处漏报：先接受扫描 A，再收到关联请求，随后接受扫描 B。`annibale_sta_ask_join` 清空尚未执行的队列，只有 B 得到完成事件。v0.2.8 和 v0.3.1 均有这处清空操作。首份日志中的三信道扫描已经开始，不能由这次清空直接解释。

内核 `840f0631` 保留队列，仍优先处理关联。[队列回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-scan-queue.py)在修改前失败，修改后 A、B 按序完成。满队列重试、关联重试与取消、Apple80211 事件回归均成功。真机验收条件见[外设待办 P27](../backlog/platform.md#1-已有实现的验收与连接问题)。

### 15.1 K90 重连对照（2026-12-14）

`v0.3.2` 发布内核仍会在关联时清空排队扫描。发布验收的 `first.log` 显示，驱动按名称先扫 98 个信道（12,390 ms），再扫 26 个信道（6,550 ms），随后连接成功。两次扫描都来自关联流程。[关联代码](../../hackios-xnu-kernel/wifi/lx/src/lx_join.c)在缓存中找不到目标时最多扫描三次。

临时内核 `12377-p27q1` 保留排队请求。两轮复用同一份载荷，仅第二轮增加 `wifi_rejoin=0`。下表的请求数和完成数取自运行器采样期间合并的日志，两轮均无采样缺口。

| 轮次 | 关联过程 | `wifid` 的 `SCAN_REQ` / 成功完成 |
|---|---|---|
| `p27-saved` | 内核主动重连，按名称扫 98、26 个信道，分别耗时 12,393 和 6,546 ms。其间收到的单信道请求在关联后执行，耗时 56 ms。 | 5 / 5 |
| `reuse-p27-scan` | `wifid` 先请求单信道扫描。固件同时启动 802.11d，5,738 ms 后驱动报告 9 个接入点。随后 `wifid` 请求关联，解锁前已连上。 | 9 / 9 |

两轮 `en0` 均获得 IPv4 地址和默认路由，设置页显示了附近网络。关闭驱动主动重连后，iOS 仍会使用保存的网络。两轮都未覆盖无已保存网络时的首次加入，也未观察到宿主测试中扫描排队后又收到关联请求的顺序。两分钟延迟的原因仍待查。

### 15.2 2026-12-27 6 GHz 信道泄漏与初始国家码等待修复

复核 `lx_80211.c`、`lx_join.c` 与 `annibale_apple80211.c` 确认两处导致首次扫描退化为 98 信道（约 12.4 秒）并污染信道表的根因。第一，在默认 `"US"` 监管域或漫游至含 6 GHz 监管域时，`boundary_channels()` 与 `lx_scan()` 遍历全部 `NUM_NL80211_BANDS` 并带入 60 个无法关联的 6 GHz 信道（6 GHz 需 WPA3-SAE/OWE 且 `channel_frequency()` 拒绝 `0x2000`）。`annibale_apple80211.c` 的 `channel_fill()` 将这些频率误算为 `CHANNEL_5GHZ` 187～423，`case 207` 强转 `uint8_t` 回绕；`get 27` 上报 98 信道（大于 64）后 `set_scan()` 退化为全频段扫描。第二，`lx_pci.c` 在注册后固定等待 1000 ms，未检查异步下发的 `ANNIBALE_STA_COUNTRY` 监管域是否生效。

本轮在 `lx_80211.h` 增加 `lx_band_supported()`，在 `lx_scan()` 与 `boundary_channels()` 仅保留 2.4 GHz 与 5 GHz（保留 `regd_apply()` 全频段监管行为以保持 `test-lx-country.py` 一致）；`annibale_apple80211.c` 增加 `channel_supported_freq()` 在 `case 27`/`254`/`207` 过滤 `>= 5925 MHz`；`lx_join.c` 导出 `lx_country_applied()`，由 `lx_pci.c` 以 1500 ms 为上限等待初始国家码生效后立即继续。宿主 ASan+UBSan 回归见 [TKIP 与扫描过滤回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-tkip-scan.py)。

## 16. P28 输入密码后提示无法加入网络

[社区反馈](https://www.bilibili.com/video/BV1RnCbzYETU)记录了 v0.2.8 和 v0.3.1 的同一现象：驱动拿到了出厂 Wi-Fi 地址，能扫描到接入点，输入密码后提示无法加入网络。反馈者未在日志中找到 `set 20 (ASSOCIATE)`。目前缺少故障机的原始记录和接入点的安全配置。

### 16.1 23G90 的请求名与成功对照

`IO80211` 的 `_convertApple80211IOCTLToString`（`0x25d4958ac`）按请求号读取 `0x279fe6b68` 开始的指针表。表内有空项，不能按字符串出现的顺序编号。下表取 `reuse-p27-scan` 停机时的 `apple80211: in this run:` 汇总，计数范围为主接口。

| 请求 | `APPLE80211_IOC_` 后的名称 | 调用 / 成功 | 观察 |
|---|---|---|---|
| get 12 | `CARD_CAPABILITIES` | 13 / 13 | 每次请求 21 字节。 |
| get 115 | `POWER_DEBUG_INFO` | 24 / 0 | 电源调试信息，缓冲区 2152 字节。关联前已出现拒绝。 |
| get 423 | `COUNTRY_BAND_SUPPORT` | 4 / 0 | 国家或地区的频段支持情况。内核记录的数据区长度为 0，关联前已出现拒绝。 |
| set 20 | `ASSOCIATE` | 1 / 1 | `wifid` 提交 908 字节，随后驱动报告 `a join is over, 0`。 |
| set 482 | `INTERFACE_SETTING` | 2 / 0 | 接口设置，数据区 1 字节。两次均在连接成功后出现，具体设置项待查。 |

[驱动能力位](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_apple80211.c)在 v0.2.8 和 v0.3.1 都包含 2、3、6、9、10、14、17、19。v0.3.1 将缓冲区从 13 字节扩到 21 字节，有 AWDL 地址时另设第 32 位。对照轮使用 `wifi_rejoin=0`，这组能力位足以让 `wifid` 为已保存的 WPA2 网络发出关联请求。手动首次加入的失败原因待查。

### 16.2 故障机需要核对的记录

- v0.2.8 和 v0.3.1 的[逐条日志](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_apple80211.c)只打印前 800 次请求。[站点线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sta.c)在挂接时打印的 `asked_join` 只描述当时是否有待处理的关联。
- 优先查[退出到 loader](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c)时的 `apple80211: in this run:` 汇总。旧版最多记录 96 种请求与方向组合。缺少汇总或已达到上限时，无法据此判断是否提交了 `set 20`。`reuse-p27-scan` 记录了 71 种。
- 若完整汇总中未见 `set 20` 且未达到上限，核对点击加入前后 `wifid` 的候选网络选择与错误码。若请求被拒绝，核对请求长度和返回值。若已受理，继续找 `a join is over` 及[站点安全参数检查](../../hackios-xnu-kernel/wifi/lx/src/lx_join.c)的 `IT CANNOT BE JOINED`、接入点应答和握手结果。
- 当前实现要求 WPA2-PSK、组播和单播均可用 CCMP，且接入点未强制要求保护管理帧。记录频段、信道、安全模式、是否隐藏网络和 PMF 设置即可，无需提供网络名、地址或密码。
- 同一反馈中的蓝牙启动提示见[固件下载与地址回读](2026-12-01-rca-p5-bluetooth-transport.md#24-固件分片与地址回读)。

### 16.3 关联计数的宿主复现

先提交 1,000 种不同的查询，再提交两次 `set 20`，一次返回 `EINVAL`，一次成功。旧版汇总保留前 96 种查询，遗漏两次关联。修改后单独预留主接口的 `set 20` 计数，原有 96 种查询仍在。宿主复测显示两次请求、一次受理、最后一次拒绝为 `EINVAL`。未提交关联的对照显示零次。计数覆盖整次运行，受理后仍需核对关联完成结果。

### 16.4 2026-12-27 23G90 `_buildRSNIE` TKIP 组播拒绝根因与修复

反汇编 23G90 `IO80211.framework` 定位到日志中缺少 `set 20 (ASSOCIATE)` 的直接原因。`_performAssociation`（`0x25d47d7c0`）在发起 `ioctl set 20`（`0x25d47d7d4`）之前调用 `_buildRSNIE`（`0x25d4836fc`）校验接入点 RSN 组播套件 `IE_KEY_RSN_MCIPHER`。家用路由器常见的 WPA/WPA2 混合模式使用 TKIP 组播（`2`）配 CCMP 单播（`4`），`_buildRSNIE` 在 `0x25d483930` 检查 `CARD_CAPABILITIES` 第 0 字节第 1 位（`APPLE80211_CAP_TKIP`）。此前 `annibale_apple80211.c` 未置该位，导致 `_buildRSNIE` 直接返回 `-0xf3f`（`-3903`）并在下发 `set 20` 前中止关联；下游 `lx_join.c` 的 `protection()` 与 `key_set()` 同样仅接受 CCMP 组播。

对照确认 `IO80211` 在 `0x25d4839c4` 仍按数值高优先选择单播加密（CCMP `4` 高于 TKIP `2`），`key_cipher=10`（8～63 字节口令）、`key_cipher=6`（32 字节 PMK，`0x25d4998a8`）及 WPA2/WPA3 过渡模式（`0x25d47e144` 在 SAE 位 75 为 0 时回选 AKM 2）均与内核契约一致。上游 `ath12k` 已原生支持 `WLAN_CIPHER_SUITE_TKIP` 硬件加解密与 `HAL_PN_TYPE_WPA`（`mac.c:5945`、`dp_rx.c:911`、`wifi7/dp_rx.c:376, 1014`），`lx_wpa.c` 已能解出 32 字节 GTK，`request_elements()` 已按 `group_cipher` 填写 RSN IE。

本轮完成以下改动并通过宿主回归（真机 WPA/WPA2 混合路由器关联待后续实测验收）：

- `annibale_apple80211.c` `case 12` 补齐能力位 1（`APPLE80211_CAP_TKIP`）。
- `lx_join.c` 放行 `*group_cipher == 2`（仍要求 CCMP 单播、AKM 2 且不强制 PMF），扩展 `key_set()`、`key_drop()` 与 `group_rekey()` 按 32 字节 `WLAN_CIPHER_SUITE_TKIP`（`iv_len=8`、`icv_len=4`）安装与擦除组播密钥，并交换 EAPOL GTK 的 `16..23` 与 `24..31` 字节以匹配 `NL80211_TKIP_DATA_OFFSET_TX_MIC_KEY`（`16`）与 `RX_MIC_KEY`（`24`）。
- `lx_80211.c` 的 `linuxkpi_ieee80211_rx()` 同步丢弃带 `RX_FLAG_FAILED_FCS_CRC` 或 `RX_FLAG_MMIC_ERROR` 的数据帧。
- WPA3-Only SAE、纯 WPA1、强制 PMF（`MFPR=1`）与 802.1X 企业网仍按不支持干净拒绝。

## 17. WCN7850 收包与重连

2026-12-21 按 [#40 的 Ace 6 反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40#issuecomment-7890342332)核对 K90 的 Linux 7.0.14 ath12k 与 LinuxKPI。参考 iidamie 的[接收和断线处理](https://github.com/iidamie/hackios-xnu-kernel/commit/5f0a777bac2a607c0ecc219eae012e3c0ffa1f8f)及[带宽协商](https://github.com/iidamie/hackios-xnu-kernel/commit/a86a01b79eaea4727b1554b633015bed2275de6e)。[对方的传输与重连记录](https://github.com/iidamie/hakios-oneplus-ace6/commit/be8e6960d460d4c5ee1a5087f0d4fb15435c5620)只覆盖 Ace 6。

| K90 代码中的问题 | 本轮改动与宿主验证 |
|---|---|
| `dp_peer.c` 在查表前拒绝 Peer ID 0 | 允许查找已映射的 0 号对端。空槽和越界编号仍返回空指针 |
| WCN7850 的 `host2rxdma` 中断掩码为空，接收缓冲区分配失败后，原来的补充函数未记录缺口 | 在环锁内记录未补数量。每次处理完收发完成事件后最多补 64 个，覆盖内存耗尽、部分补充和恢复后停止重试 |
| 普通发送可耗尽共用 DMA 池。关链时发送线程仍可能持有旧帧 | 给接收和控制流量留出两个处理批次共 128 个槽位。断链会唤醒等待的发送线程，等当前帧返回后丢弃旧队列。宿主覆盖等待期间断链、重复丢失通知和队列计数回绕 |
| 旧版只按信道宽度字段识别 160 MHz，未检查全部子信道 | 两种连续 160 MHz 编码都要核对主信道和 8 个子信道。宿主验证禁用子信道或带宽受限时按条件降至 80、40 或 20 MHz |

关联请求与固件对端配置共用监听间隔。SMPS 声明与两条接收链保持一致。内核默认启用 Block Ack，可用 `wifi_ba=0` 单独对照。

K90 待测场景包括获取地址后的 DNS 查询与公网访问、持续双向局域网传输、关闭再打开 Wi-Fi，以及接入点断开后的重新关联。对照两种带宽时记录主信道、实际宽度与 Block Ack 会话数。首次关联失败仍按第 16 节单独排查。

## 18. 2026-12-27 Wi-Fi 开关重扫、数据路径吞吐与蓝牙关闭核查

按 GH `#40` 第 5、7 项反馈（原报告对应 v0.3.4），核查当前 `k90-port` 中的 Wi-Fi 开关重扫、数据路径吞吐限制以及蓝牙关闭链路，并与 23G90 `IO80211.framework`、`wifid` 和 `bluetoothd` 反汇编逐项对照。

### 18.1 Wi-Fi 关闭再打开后无法扫描（GH `#40-7`）

反汇编 23G90 `IO80211.framework` 与 `wifid` 定位到三处契约缺口：

- `IO80211` 的 `_Apple80211ScanAsync`（`0x25d473934..0x25d473a24`）在 `SIOCSA80211 SCAN_REQ` 返回 `0` 后立即置位 `handle->scan_in_progress`（`[x19, #0xe8] = 1`），并将定时器设为 10 年（`315360000.0 s`）。`_eventRead`（`0x25d45d2a0..0x25d45d4cc`）转发 `EVENT_POWER_CHANGED`（`1`）时不会清零 `[x19, #0xe8]`；`wifid` 在 `0x100064310` 清空自身命令队列时同样不复位 `IO80211` 句柄。
- 只有 `_dispatchAsyncScanEvent`（`0x25d477ef0..0x25d4782d8`）收到 `EVENT_SCAN_DONE`（`10`）并拉取 `SCAN_RESULT` 至 `EIO`（`5`，`0x25d478110`）或重发 `SCAN_REQ` 返回 `ENETDOWN`（`0x25d4781d0 -> 0x25d47825c`）时，才会清零 `[x19, #0xe8]`。此前 [annibale_sta.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sta.c) 的 `annibale_sta_ask_power(false)` 直接将 `asked_scans_count` 清零且不发 `ANNIBALE_STA_SCAN_DONE`，导致设置页在扫描期间关闭 Wi-Fi 后 `scan_in_progress` 卡在 `1`，重开后后续扫描失效。
- `sta_runs()` 在 `ops->power()` 返回非零错误时只发出 `!power_on` 事件，未把 `sta_on` 回滚为 `!power_on`，导致 `annibale_sta_powered()` 与硬件状态脱节，期间继续受理的扫描请求无对应硬件接口。
- [lx_80211.c](../../hackios-xnu-kernel/wifi/lx/src/lx_80211.c) 的 `lx_station_up()` 在 `ops->start()` 成功但 `ops->add_interface()` 失败时未调用 `ops->stop()`、未清零 `radio->started` 且未释放 `radio->vif_memory`，下次重开重复调用 `ops->start()` 会触发 `ath12k_mac_op_start()` 的重复启动拒绝（`-EINVAL`）。

本轮按上述原生契约修复三处：`annibale_sta_ask_power(false)` 将已受理的排队扫描转入 `cancelled_scans` 并清空 `heard_count`，由 `sta_runs()` 在 `ops->power(false)` 之前逐个发出 `ANNIBALE_STA_SCAN_DONE(ECANCELED)`；`ops->power()` 失败且无更新电源请求时同步回滚 `sta_on` 并排空竞态排队的扫描；`lx_station_up()` 在 `add_interface()` 失败时立即回滚 `ops->stop()`、`radio->started = false` 并释放 `vif_memory`。

### 18.2 Wi-Fi 数据路径吞吐核查与优化（GH `#40-5`）

v0.3.4 之后，`ec1eecce` 与 `d85bb54a` 已默认开启 Block Ack（`wifi_ba=1`）、修正 HT SMPS（2x2 接收链）与 VHT 160 MHz 子信道校验，并在 K90 实测达到 867 Mbps VHT80 2x2 SGI 物理速率。本轮继续排查数据路径源码，确认并修复五处剩余热路径瓶颈：

| 模块 | 根因 | 修复内容 |
|---|---|---|
| [lx_80211.h](../../hackios-xnu-kernel/wifi/lx/src/lx_80211.h) / [lx_80211.c](../../hackios-xnu-kernel/wifi/lx/src/lx_80211.c) | WCN7850 要求 `iova_mask = 127`（128 字节对齐）。原生 802.11 QoS 发送在 `ath12k_dp_tx_encap_nwifi()` 调用 `skb_pull(skb, 2)`，使 `skb->data & 127 == 2`，导致每个 QoS 发送包都在非缓存 DMA 池上触发 `ath12k_dp_tx_align_payload()` 整包 `memmove()` | 新增 `lx_tx_reserve()` 与 `lx_frame_new_aligned()`，按 `pull_bytes = 2` 预偏移发送缓冲，使剥离 QoS 字段后 `skb->data & 127 == 0`，跳过非缓存 `memmove()` |
| [lx_80211.c](../../hackios-xnu-kernel/wifi/lx/src/lx_80211.c) / [lx_pci.c](../../hackios-xnu-kernel/wifi/lx/ath12k/lx_pci.c) | `lx_ethernet_send()` 每发一包都调用 `lx_pci_wake_rings()`，在 `wifi_lpi=3` 已可信时仍频繁争抢全局 `lx_lock` 并唤醒 `wifi-rings` | 新增 `lx_pci_wake_rings_tx()`，在 `bus.lpi == LPI_DRIVE && view.trusted && bus.data` 时无锁跳过冗余唤醒，非可信或轮询模式保留原路径 |
| [lx_pci.c](../../hackios-xnu-kernel/wifi/lx/ath12k/lx_pci.c) | `bus_looks()` 每次数据中断都持全局 `lx_lock` 遍历全部 9 个 Copy Engine 与全部 11 个 `ext_irq_grp`（WCN7850 组 `7..10` 为空） | 启动时按 `ab->hw_params->ring_mask` 预计算有效组位图；在可信 `wifi_lpi=3` 的纯 `RING_IRQ` 中按 `ring_service_ce()` 跳过控制面 CE 轮询，按 `ring_dp_group_mask()` 仅处理触发向量对应的数据组（`dp.c:230` 映射 `8 + (i % 8)`），超时、信号与超额续轮仍全量扫描 |
| [annibale_lx.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_lx.c) | `lx_queue_runs()` 每发一包加解锁两次，`lx_link_transmit()` 在工作线程已运行时仍逐包 `thread_wakeup()` | `lx_queue_runs()` 外层持锁减少一半锁开销，`lx_link_transmit()` 仅在 `lx_queue_sleeping` 为真时唤醒 |
| [lx_join.c](../../hackios-xnu-kernel/wifi/lx/src/lx_join.c) / [annibale_net.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_net.c) | `station_abilities()` 仅从 HT `rx_mask[1]` 推导 `rx_nss`；`en0` 固定上报 `100 Mbps` 接口带宽 | 在 VHT 能力解析时同步按 `rx_mcs_map` 推导 2 流 `rx_nss`；无线 `en0` 上报 `1 Gbps` 链路速率 |

802.11ax（HE）站端关联协商与 XNU `IFNET_CSUM_*` 硬件校验和卸载需配合真机 Wi-Fi 6 路由器抓包与兼容性回归，保留至后续真机批次单独推进。

### 18.3 蓝牙开关关闭链路核查（GH `#40-5`）

反汇编 23G90 `bluetoothd` 运行期关闭路径（`0x100581818`）确认：状态切至 `2` 后调用 `StackManager` 关栈（`0x1005aa020`），发出标准 `HCI_Reset`（`0x0c03`，超时 15 s）并关闭 `com.apple.uart.sk.bluetooth` 与 Skywalk 通道，随后调用芯片下电（`0x100401ff8`）向 `com.apple.BlueTool` 发送 `"deepsleep"`（`0x100400268`）并将状态置 `0` 通知设置页。

对照 `c6528e3`（`package_bluetooth.py` 修复启动 `0x581208`/`0x581210` 默认关闭回弹与 `KeepAlive=False`）、`1c76ff28`（单控制通道与会话排空）、`5c932a39`（`annibale_bt_session_handoff.h` 覆盖 `close(kctl_fd)` 到 `os_channel_destroy()` 的 2000 ms 有界切换窗口）以及 `bluetool.c`（`bt_ready=1` 时立即返回 `result=0`），当前 `k90-port` 蓝牙开关关闭与快速重开路径未发现残留缺陷。

### 18.4 宿主验证与真机待测项

- **宿主回归**：[扫描队列回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-scan-queue.py)（覆盖电源关闭排空、快速开关、上电失败回滚与变异检查）、[LPI 分发回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-lpi.py)与[发送对齐与回滚回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-tx-align.py)（2/2 编译变异拦截）均通过 ASan+UBSan，全部 27 项 Wi-Fi、`ath12k`、`lx` 及蓝牙宿主测试通过。
- **语法检查**：XNU 12377 `arm64`（`annibale_sta.c`、`annibale_lx.c`、`annibale_net.c`）与 `arm64-apple-ios16.5`（`lx_80211.c`、`lx_join.c`、`lx_pci.c`）语法检查均为 `rc=0`。
- **真机构建与验收注意**：本次修改包含 `wifi/lx/` 源码，真机打包前需先运行 `hackios-xnu-kernel/tools/mk-ath12k.sh` 重建 `ath12k.o`，再构建内核。真机重点复测设置页扫描期间反复关闭/打开 Wi-Fi、对比 `kern.annibale.wifi_rings` 的 `signal` 与 `irq` 计数及双向 TCP 吞吐，并抽测蓝牙开关连续关闭/重开。

### 18.5 扫描与上电期间的关开竞态（#40-7）

内核 `dd7886cf` 已包含 §18.1 的排队扫描修复。宿主复测发现，扫描出队后关闭 Wi-Fi，扫描回调仍可能写回旧结果。上电期间收到关闭或离开请求，旧回调仍可能安排自动关联。上电失败时，已排队的关联还可能再次启动无线接口。

内核 `408b8332` 在站点锁内使正在执行的扫描失效，逐项复制时也会检查扫描是否仍然有效。上电或读取已保存网络后，站点线程按最新请求决定是否自动关联。上电失败时撤销尚未开始的关联，按原错误码报告失败。[扫描队列回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-scan-queue.py)用模拟回调执行生产调度分支，验证旧扫描各取消一次、重开后只返回新扫描的结果、正常自动关联仍在完成后上报电源开启。当轮 ASan、UBSan 和四项变异检查均成功。

[v0.3.6 发布实测](../progress/2026-12-27-release-v0.3.6.md)确认 K90 接入 5 GHz、80 MHz 信道。W8-3 在装有本次站点线程改动的 K90 上，从系统设置页发起一次关开操作。扫描开始后点按关闭，固件在重新开启前报告正常完成（耗时 1,396 ms）。两次点按相隔约 3.146 秒。

重新开启后自动关联到原接入点，DHCP 租约更新，IPv4、默认路由和 DNS 正常，公网 HTTPS 请求返回 200。重开后记录的 8 次扫描全部完成，固件原因码均为 0。原始脱敏记录见本地 `docs/analysis/local/w8-wifi/switch.json` 和 `wifi.json`。此轮覆盖扫描期间关开和自动回连。固件主动取消、上电失败与双向吞吐另行验证。

### 18.6 关联期间切换网络或关闭 Wi-Fi（W12，#40-7）

W12 在宿主复现了关联请求交叠时丢失回连目标的问题。用 A 表示原网络，B、C 表示先后选择的网络。夹具运行[站点线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sta.c)的调度与重试逻辑，模拟无线接口、保存操作和时钟。表中的等待只计算每次 350 ms 的重试间隔，不含固件执行时间。

| 请求顺序 | 修订前 | W12 宿主结果 |
|---|---|---|
| 只选 B，B 超时 | B 尝试 3 次，等待 700 ms，再关联 A 一次 | 原有重试上限保留 |
| B 尚未返回时改选 C，二者均超时 | B、C 各尝试 3 次，共等待 1,400 ms。B 结束时清掉备用网络，C 失败后没有重连 A | B 只尝试 1 次，C 尝试 3 次，共等待 700 ms，再关联 A 一次 |
| B 执行期间关闭 Wi-Fi 或离开，随后 B 返回成功 | 旧回调保存 B，先发关联成功与 `LINK(1)`，再处理关闭或离开 | B 只完成一次，状态为 `ECANCELED`。保存目标仍为 A，未上报 B 的连接成功 |

站点线程在锁内确认已出队的请求是否仍有效。关闭 Wi-Fi、离开或改选网络会使旧请求失效，旧回调停止重试。改选网络时，新请求沿用备用网络和延迟上报的上电事件。尚未出队的关联仍只保留最后一笔。

若关闭和重开合并为一次上电，线程先断开已失效但实际关联成功的连接，防止上电时再次报告该连接。

[扫描与关联回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-scan-queue.py)在 ASan 和 UBSan 下成功，六项变异均被检出。自动回连期间手选其他网络时，旧请求取消，新请求成功后只上报一次 `POWER(1)`，只保存手选网络。[重试回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-join-retry.py)九项成功。用修订前的站点源码运行这两份新夹具，分别在自动回连被接替和等待期间改选网络时触发断言。

W8-3 的真机数据只覆盖 §18.5。W12 仍需在设置中复测自动回连期间手选网络、关联中离开、关闭和快速重开。逐次核对关联完成、链路与电源通知、设置页状态、实际关联目标和联网结果。[Apple80211 事件](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_apple80211.c)不带关联事务号，宿主只能核对站点侧通知。原反馈中重开后搜不到网络的原因仍待现场确认。

### 18.7 排队关联取消、扫描中途硬件中止与息屏唤醒收敛（W13，#40-7 / #54）

在 W12 复核基础上，W13 离线排查确认了两处仍会阻塞设置页 Wi-Fi 关开与关联收敛的缺口，以及三处息屏待机期间未对齐 1000 ms 长节拍的内核定时唤醒：

- **排队中的手动关联被取消时缺少完成事件**：[站点线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sta.c)的 `sta_cancel_join_locked()` 原先清空 `asked_join` 时不通知 Apple80211 侧。手动发起的 `set 20 (ASSOCIATE)` 尚未出队即遭遇关闭 Wi-Fi、离开网络或被下一笔手动关联顶替时，`join_result` 保持 `0xffff`，阻塞 `IO80211._performAssociation`。本次区分手动请求（`asked_join_user`）与内部自动回连，在锁内累计 `cancelled_joins`，由 `sta_runs()` 统一上报 `ANNIBALE_STA_JOIN_DONE(ECANCELED)`；自动回连被取消时不发送多余事件，上电失败沿用原错误码上报。
- **扫描中途关闭 Wi-Fi 需等待固件自然结束**：§18.5 实测扫描中关闭 Wi-Fi 后固件耗时 1,396 ms 才返回，期间 [mac80211 兼容层](../../hackios-xnu-kernel/wifi/lx/src/lx_80211.c)的 `lx_scan()` 在 100 ms 轮询循环内一直阻塞 `sta_runs()`。本次在 `annibale_sta.c` 新增无锁原子取消标志 `lx_os_scan_cancelled()`（由 `annibale_sta_ask_power(false)` 置位、出队新扫描时清零），`lx_scan()` 仅对站端扫描（`what != NULL`）在 100 ms 内提前跳出循环，在 `hw->wiphy->mtx` 下调用既有 `cancel_hw_scan()` 中止固件扫描，跳过 `lx_country_follow()` 并返回 `ECANCELED`，不影响内部关联扫描（`what == NULL`）。
- **息屏待机定时唤醒收敛（#54）**：将三处静默息屏下的内核定时等待并入 1000 ms 长节拍，合计减少约 7,200 次/小时未对齐唤醒：
  - [Wi-Fi 收发桥接](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_lx.c)的 `lx_os_irq_sleep()` 在息屏且等待不低于 1 秒时改用 `annibale_rest_deadline()`，对齐 1 s LPI 监控。
  - [MHI IPCR 线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/mhi/mhi_pcie_fw.c)将 `IPCR_OFF_MS` 由 500 ms 调至 1000 ms，活跃期仍保持 200 次 × 10 ms 快速探测以承接约 100 ms 的 `M0->M1->M2` 转换。
  - [网络链路层](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_net.c)的 `net_thread` 60 s 等待改用 `annibale_rest_deadline(60000, 60000)`。

宿主回归在 ASan 与 UBSan 下全部成功，包括[扫描与关联回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-scan-queue.py)（8 项变异）、[LPI 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-lpi.py)和[发送对齐与扫描中止回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-tx-align.py)（3 项变异），连同其余 28 项无线、MHI 与蓝牙测试合计 31 项。涉及的 4 个 XNU 12377 `arm64` 编译单元与 `lx_80211.c`（`arm64-apple-ios16.5`）语法检查均为 `rc=0`。

因改动涉及 `wifi/lx/src/lx_80211.c` 与 `annibale_lx.h`，真机打包前须先运行 `hackios-xnu-kernel/tools/mk-ath12k.sh` 重建 `ath12k.o`。真机验收需在设置页覆盖扫描中关开与关联中切网，并在息屏静置期间复核唤醒计数。

### 18.8 P27 首次关联、扫描游标与认证门户核查（W13）

复核 23G90 `CaptiveNetworkSupport`（`0x29ff5c040..0x29ff5c194`）确认设备完成向导判断（`0x29ff621f0`，对应 `init.c` 预建的 `purplebuddy.sentinel`）返回真时直接返回 `0`（`0x29ff5c0d8`），不进入后续激活检查（`0x29ff5c108`）。`IO80211` `Apple80211CopyCurrentNetwork`（`0x25d4603f8`）与 `_dispatchAsyncScanEvent`（`0x25d478044`）均以 `elements_length = 0x800` 调用内核，与 `annibale_apple80211.c` 的 1024 字节上限兼容。

代码审计在 [Apple80211 边界](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_apple80211.c) 与 [站点线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sta.c) 定位四处问题并完成修复（不改动 `wifi/lx/` 与 `ath12k.o` 接口）：

- `set_scan()` 原先在请求刚入队时就在 `apple80211_lock` 内清零 `result_readers[]`，会打断正在读取上一轮 `SCAN_RESULT (11)` 的 `wifid` 游标并形成 `apple80211_lock -> sta_lock` 锁嵌套。现移除入队清零与外层加锁，仅在 `ANNIBALE_STA_SCAN_DONE` 替换缓存或 `SCANCACHE_CLEAR (90)` 时重置游标。
- `SCAN_RESULT (11)` 到达末尾返回 `EIO` 时，原代码直接清零 `result_readers[r]`，未复核该槽位是否已被并发读端复用。现加锁后核对 `result_readers[r].data == request->req_data` 再清零。
- 23G90 `IO80211` `0x25d474284..0x25d474378` 对单目标 `SCAN_SSID_LIST` 定向扫描把名称写入 `names[0]`（`+4` 长度、`+8` 名称）且 `ssid_length == 0`。`set_scan()` 现补充提取单条目 `names[0]`，并补齐 `SCANCACHE_CLEAR (90)` 清空 `heard_count`（`annibale_sta_clear_heard()`）与读游标；将日志名称表拆分至 [annibale_apple80211_names.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_apple80211_names.inc) 以保持单文件低于 1200 行。
- `sta_runs()` 原先对 `ops->join()` 返回的所有非零错误重试两次，导致输错密码（`EAUTH`，`boundary_join()` 内部已对握手超时重试一次）或遇到不支持加密（`ENOTSUP`）时重复等待最多 3 轮。现对 `EAUTH`、`ENOTSUP`、`EINVAL` 直接结束并上报，保留 `ETIMEDOUT`、`ENOENT` 等瞬态错误重试。

宿主验证通过新增 [扫描游标与缓存回归](../../hackios-xnu-kernel/tools/tests/test-annibale-apple80211-scan.py)（4 项编译变异）及扩展 [关联重试回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-join-retry.py)（3 项编译变异），ASan 与 UBSan 均通过，涉及的 XNU 12377 `arm64` 编译单元语法检查均为 `rc=0`。真机仍待在无已保存网络和认证门户热点环境实测首次手动加入与 WebSheet 弹出。

## 19. WCN7850 休眠期间的 MHI 门铃访问（2026-12-29）

[Issue #92](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/92) 的诊断报告在 v0.3.11 导出，保存的 panic 发生在 2026-12-28 17:11 UTC，调用栈与 v0.3.9 发布内核一致。基带关闭 QRTR 客户端时，路由器向各节点发送 `QRTR_DEL_CLIENT`。Wi-Fi 端的 `ipcr_send()` 读到 `CHDBOFF=0xffffffff`，加上通道 20 的偏移 `0xa0` 后，32 位结果为 `0x9f`。写门铃高半字时访问 `BAR0+0xa3`，触发非对齐异常。

现场缺少同一时刻的 MHI 状态和根端口链路状态。后续 K90 复测区分了休眠、软件拒绝读寄存器和受控重启，仍缺故障机掉链时刻的数据。

### 19.1 原厂对照与驱动处理

- Linux 7.0.14 的 `drivers/bus/mhi/host/init.c` 在 `mhi_init_mmio()` 中校验通道和事件门铃偏移，给各环设置地址。`main.c` 根据电源状态和访问掩码决定是否通知设备，`pm.c` 在返回 M0 时检查未完成的环。
- K90 原厂 `OS3.0.303.0.WPKCNXM` 的 `mhi.ko` BTF 将 `m2_no_db` 定义在控制器配置偏移 `0x29`。`cnss2.ko` 的四份配置均为 1，`mhi.ko` 的 `parse_config()` 将门铃访问掩码设为 `0x4`，仅允许 M0。`cnss_mhi_read_reg()` 读回全 1 时检查链路，确认异常后返回 `-EIO`。原厂镜像及校验记录在本地 `out/p13-ipa-vendor-dlkm/`。
- [门铃布局](../../hackios-xnu-kernel/xnu/files/bsd/dev/mhi/mhi_pcie_db.inc)随固件上下文初始化，检查对齐、映射范围和区域重叠。[休眠处理](../../hackios-xnu-kernel/xnu/files/bsd/dev/mhi/mhi_pcie_sleep.inc)在 M2 保留每个环最新的写指针，唤醒后确认 M0 再通知设备。仅确认休眠事件时，网卡保持休眠。
- [故障恢复](../../hackios-xnu-kernel/xnu/files/bsd/dev/mhi/mhi_pcie_recovery.inc)先核对根端口、设备 ID 和通道上下文地址。原上下文仍有效且已恢复 M0 时继续提交。设备报告 SYS_ERR 或未能在等待期内恢复时，日常载荷撤下 Wi-Fi 路由，停止 DMA，重新训练链路并启动无线驱动。重启时保留蓝牙使能状态和用户的 Wi-Fi 开关选择。

### 19.2 离线验证

以内核仓库 `ca6fb971` 加本次改动单独构建。23 个宿主脚本成功，覆盖[实际 IPCR 发送与完成处理](../../hackios-xnu-kernel/tools/tests/test-mhi-card-sleep.py)、[链路与设备识别](../../hackios-xnu-kernel/tools/tests/test-mhi-pcie-bt-lifecycle.py)、[多节点 QRTR 路由](../../hackios-xnu-kernel/tools/tests/test-qrtr-node5-publish.py)及 Wi-Fi、休眠相关回归。宿主模型模拟寄存器和设备复位，真机验收条件见 [P3](../backlog/platform.md)。

XNU 12377 ARM64 DEVELOPMENT 从空构建目录编译链接成功。内核 SHA-256 为 `f366dff6c4b61a45b6703a83a2630cc64583f3c6a28791ebe68ac8faa5ba4ee3`。构建日志、测试输出与 `ipcr_send()` 反汇编保存在本地 `out/mhi92.SFre7rpy/`。

### 19.3 空闲时的时钟读数

以双路缩放内核 `efb690c3` 和 v0.3.13 辅助盘为基准，固定 `cpufreq_mhz=1800`。首轮在开启 L1.2 后三次报 `MHI status 0xffffffff, link active 0`。前两次重启成功，环缓冲区的分配末端每次前进 8 MiB。第三次分配 4 KiB 时空间不足。

第二轮记录了返回全 1 之前的检查。两个电源域均开启，`cfg_ahb`、`slv_axi` 和 `aux` 正常，只有 `mstr_axi` 读到 `0x88000000`。GCC 投票寄存器 `0x52008` 读到 `0x4b3c027f`，位 1 仍然有效。软件据停钟位提前返回全 1，尚未读取设备的 MHI 状态。原始 #92 没有这组读数。

[Linux gcc-sm8750.c](https://github.com/torvalds/linux/blob/master/drivers/clk/qcom/gcc-sm8750.c) 的 `gcc_pcie_0_mstr_axi_clk` 用该位投票，并设置 `BRANCH_HALT_SKIP`。[运行态检查](../../hackios-xnu-kernel/xnu/files/bsd/dev/mhi/mhi_pcie.c)只允许这条已投票的时钟处于空闲。冷启动仍检查全部必要时钟，运行时保留电源域、其他时钟、全 1 和链路活动判据。

### 19.4 休眠、扫描与受控恢复

修正时钟判据后，K90 运行 405.8 秒。141 份快照共 5,044 个显示帧号，未见 IPCR 暂停、网卡重启或内核异常。网卡计数为两次休眠、一次唤醒、三次推迟通知，`failed=0 faults=0`。三次锁屏唤醒后网络可用，无卡基带服务和蓝牙继续运行。

20 次扫描中 19 次正常结束，另一次在约 754 ms 时由关闭 Wi-Fi 中断。固件上报 `completed [cancelled]`、`reason 1`，上层收到一次 `a scan is over, 89`，随后收到断电事件。重新打开后恢复自动关联、IPv4 地址和默认路由。该轮没有固件 `TIMEDOUT` 样本。

复位前先停止新提交，拉低 WLAN 的 PERST，排空在途收发和工作队列。释放驱动持有的环缓冲时保留独立的包缓冲区。仅在设备复位后复用固件区，保留先前分配的 MSI 接收区与驱动 DMA 池。编译进独立测试内核的触发器请求四次恢复，每次释放前记录的环区均为 33,177,664 字节、128 项，未归还的包为 0。四次均重新关联，首次确认时分别经过 6.648、6.745、6.373、6.535 秒。诊断触发器仅用于该轮。

### 19.5 恢复期间的请求与中断

- [扫描与关联回放](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-scan-queue.py)覆盖两次扫描和一次用户关联排队时撤下网卡。原实现丢失三条完成事件，先关电再重挂还会重复报告关电。撤下时现由工作线程结束在途请求，其余请求在解锁后各发一次 `ECANCELED`。重新挂载仍按用户最后的开关状态工作。
- [中断回放](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-lpi.py)复现了跨重启沿用旧判断。上一轮中断正常时，新映射还没收到中断就等 1 秒。上一轮发生漏报时，新映射即使收到 CE 和 DP 中断也每 5 ms 检查一次。现在每次重新映射都从未确认状态开始，数据通路开启前每 20 ms 检查，收到本次中断后再启用 1 秒看门狗。
- [MHI 回放](../../hackios-xnu-kernel/tools/tests/test-mhi-card-sleep.py)覆盖已有客户端保持唤醒时模拟掉链。后续寄存器访问仍需核对链路，已有唤醒请求保留到对应方释放。

28 个无线、蓝牙与休眠宿主脚本成功。前三轮的自然重连、受控重启和本节的宿主测试各有独立条件，尚需在故障机上复验原始场景。工作线程在启动注册前遇到复位、真实物理掉链和重训失败后的长期功耗还缺真机样本。

本地 `docs/progress/evidence/k90auto/audit-1230/` 下，`reuse-db30-dual-mhi-1800/wlan-sanitized.log` 记录初版失败，`reuse-db30-dual-link-observation-1800/wlan-sanitized.log` 记录时钟读数。正常轮见 `reuse-db30-dual-link2-1800/scan-steps.log` 与 `wlan-live.json`。受控轮见 `reuse-db30-dual-restart-probe-1800/assess/restart4-stages.log` 与 `restart1.json` 至 `restart4.json`。宿主日志见 `wifi/`。

### 19.6 最终内核复测

内核 `179f6d77` 与停机修复 `904df85c` 一起构建，SHA-256 为 `9e4a5c0f85d62d5e35093a1f8ce1e1b692d647ba266f94ce088b19a959a02c8d`。整机退出时，基带可能在停核前再次发送 QRTR 消息。网卡收到停机请求后停止发起恢复，重训期间发生停机时也不再启动驱动。30 个宿主脚本成功。

K90 运行 439 秒，156 份快照无合并缺口。全程 44 次正常结束和 1 次固件取消。在设置页接受的 42 次请求均能逐项匹配扫描开始、固件完成和上层完成事件。上层收到 40 次成功和 2 次取消，两次关停的顺序不同。

| 日志 | 固件与关停顺序 | 上层事件 |
| --- | --- | --- |
| `run/s067.log` | 系统先要求关电，固件在扫描第 1,529 ms 正常完成 | 一次 `SCAN_DONE=89`，随后报告关电 |
| `run/s108.log` | 第 746 ms 请求取消，固件报告 `completed [cancelled]` | 一次 `SCAN_DONE=89`，随后报告关电 |

两次重新打开后，链路、地址与默认路由均自动恢复。三次锁屏唤醒分别间隔 6.389、25.864 和 6.451 秒，最后一次双击唤醒。蓝牙就绪，基带状态 4。网卡的睡眠、唤醒与推迟通知计数从首次桌面采样起保持 2、1、3，未观察到新的休眠周期。无 IPCR 暂停、LPI 漏报、GPU 拒绝或 panic。原始记录在同批 `reuse-db30-dual-wlan-shutdown-1800/`，逐次结果见 `assess/final-network.json`。
