# P17 AirDrop 与投屏根因排查（2026-12-01）

跟进：[平台待办 P17](../backlog/platform.md)。12 月 1 日静态核查，12 月 13 日补查 K90 的 iOS 26.6.2（23G90）真机日志。两个场景分别是相册分享时看不到当前 Mac，以及控制中心的屏幕镜像列表为空。

## 1. 结论

12 月 14 日，K90 在 `wifi_awdl=1` 诊断载荷上完成原版隔空投送配对。Mac 发来的测试 PNG 已存入图库，从相册回传到 Mac 下载目录后，三份文件逐字节一致，详见第 13 节。屏幕镜像已通过 Iris 硬件编码向 macOS 原版接收器发送桌面画面，详见第 16 节。

转换本地服务记录后，Mac 的 AWDL 解析错误消失。改用 XNU 发送队列并调整每次驻留的发送量后，`p17fq4` 连续三次从图库回传成功。1,144,689 字节的 PNG 经 `awdl0` 上传耗时 77.071 秒，仍有丢包。首次配对成功率、接收超时和 Wi-Fi 信号波动仍待复测，详见第 14 节。当前源码生成的桌面和独立启动载荷默认启用 AWDL，默认配置的验收见第 15 节。

## 2. 12 月 13 日真机日志

时间为当晚本地时间。按手机统一日志中的进程、浏览请求及 XPC 连接关联，另用 USB 内核日志和接口列表核对。

| 时间 | 进程 | 观测 |
| --- | --- | --- |
| 23:33:59.654 | `wifid` | `WiFiDeviceScheduleWithQueue: AWDL is not supported`。同一时刻 `launchd` 查找 `com.apple.wifip2pd` 失败。 |
| 23:44:36.249 | `sharingd` | 分享面板初次加载时记录 `no AirDrop nodes discovered`。 |
| 23:44:37.969 | `AirDrop` | 相册启动 `Sharing.framework` 内的 `AirDrop.appex`。 |
| 23:44:38.122 | `AirDrop` | `Starting browser`。 |
| 23:44:38.124 | `sharingd` | 创建 `_airdrop._tcp` 的 Bonjour 浏览请求，浏览器状态从 `invalid` 变为 `ready`。 |
| 23:44:38.124 | `mDNSResponder` | 收到 `sharingd` 的 `DNSServiceBrowse`，选择 AWDL 和 NAN 插件。连接 `com.apple.wifip2pd` 时，`launchd` 返回 `3: No such process`，XPC 连接初始化失败。 |
| 23:44:38.167～38.171 | `bluetoothd` | `AirDrop advertise WP start`，间隔 30 ms，随后 `Started advertising successfully status=0`。 |

截至 23:46:40，归档中未见这次浏览返回对端。同期 `wifid` 反复报告 `Failed to match cached interface (role=awdl parent=(null))`，相邻的接口查询来自 `airplayd`。AirDrop 的直接失败记录是上表中 `mDNSResponder` 的服务查找错误。

手机运行 `/annibale/bin/net_test show`，`en0` 已启用且有 IPv4、IPv6 地址，接口列表没有 `awdl0`。Mac 上 `awdl0` 为 `active`，有链路本地 IPv6 地址，接收偏好为 `Everyone`。Mac 蓝牙日志有 `SharingAirDrop scan`，尚未确认收到这台手机的广播。

## 3. 12 月 13 日的服务和驱动缺口

核对源码：内核 `1f184a6d`，用户态 `bd79f16`。真机状态单独读取。

- 原版系统卷有 `com.apple.wifip2pd.plist`，声明了同名 Mach 服务。真机 `/annibale/LaunchDaemons` 中有 `wifid`、`sharingd`，缺 `com.apple.wifip2pd.plist`。[启动作业生成器](../../hackios-xnu-userland/userland/mkjobs.py)按标签子串 `wifi` 排除按需作业。[基础作业](../../hackios-xnu-userland/userland/build.sh)单列了 `wifid`，[打包器](../../tools/k90auto/package.py)默认没有恢复 `wifip2pd`。
- [Apple80211](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_apple80211.c) 只处理 `en0`。能力列表未设置第 32 位；`VIRTUAL_IF_CREATE` 和 `VIRTUAL_IF_DELETE` 只有请求名称，设置请求落到 `EOPNOTSUPP`。本次日志未见发出这两个请求。
- [无线接口](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleWLAN.cpp)只发布 `Infrastructure` 角色。[lx 无线适配](../../hackios-xnu-kernel/wifi/lx/src/lx_80211.c)的 `lx_station_up` 只创建一个 STA，`management_received` 要求来帧源地址匹配目标接入点。当前缺少对等设备管理帧收发、信道分时与同步、`awdl0` 数据收发及 IPv6 邻居通知。

## 4. 激活、名称和界面

- `rapportd` 在 23:33:58 和 23:34:06 读取激活记录，收到 `MobileActivation.ErrorDomain Code=-8`、`Device is not activated: Unactivated`。随后仍有原版浏览和 BLE 广播。未激活对后续身份匹配、配对和传输的影响待实测。
- 23:44:38.070，AirDrop 读取电脑名称失败后使用设备名，随后开始浏览。名称保存依赖 `lockdownd`，详见 [P7](2026-12-01-rca-p7-bluetooth-name-scan.md)。
- [界面适配](../../hackios-xnu-userland/userland/src/inject/inject_sb26.c)仅在 SpringBoard 和设置中安装 [AirDrop 发现控制器钩子](../../hackios-xnu-userland/userland/src/inject/inject_sb26_airdrop.inc)。缺 `awdl0` 时跳过原始初始化，可用性固定返回真，接收模式另存本地。相册的 AirDrop 扩展已实际发起浏览，系统接收模式仍需单独验证。

## 5. 上游对照（12 月 13 日）

| 项目 | 核对范围与结果 |
| --- | --- |
| [HakiOS `common`，`f6255b6`](https://github.com/oosexgang/hakios-xnu-kernel/tree/f6255b626910bede2f147b91f763af359119fd9f) | `kernel/lx/src/lx_80211.c` 创建 STA，`drivers/iokit/BoardWLAN.cpp` 发布基础设施接口。检索到 AWDL 权限声明，未找到 AWDL 协议实现或 AirDrop 互传记录。 |
| [NX789J，`2399474`](https://github.com/GIT-LINCC/nx789j-hakios-ios26/tree/2399474bf91ca7bde0b535b628e609440dfd3cf6) | [分享服务清单](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/2399474bf91ca7bde0b535b628e609440dfd3cf6/scripts/pack/sysopt_rootfs_patch.py#L74-L87)保留 AirDrop 服务名，[打包脚本](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/2399474bf91ca7bde0b535b628e609440dfd3cf6/scripts/pack/pack_t155_full_platform.py#L314-L333)把 `wifip2pd` 列入立即拒绝的服务。未找到 AWDL 实现或互传记录。 |
| UniXNU | [Ath12kWifi #18](https://github.com/UniXNU/Ath12kWifi/pull/18) 和 [sheng #178](https://github.com/UniXNU/UniXNU-sheng/pull/178) 已合入。作者报告在小米平板 6S Pro、macOS 27.3、WCN7850 上联合测试，同一 Apple 账户的 MacBook 与平板在 `en0` 联网时双向传输成功。各 PR 重整后未独立上机。 |

UniXNU 的[协议核心](https://github.com/UniXNU/Ath12kWifi/blob/1846d2db2bc0adba9ce5a3de7283a958544ef94c/include/nw_awdl_proto.h)用纯 C 处理选举、时钟同步、信道序列和帧封装。K90 复用这部分代码。[无线桥接](https://github.com/UniXNU/Ath12kWifi/blob/1846d2db2bc0adba9ce5a3de7283a958544ef94c/src/nw_awdl_bridge.c)依赖 cfg80211 和 mac80211，K90 在 lx 层单独适配。

- [板级构建](https://github.com/UniXNU/UniXNU-sheng/blob/639d6a008625ea9c47c5f1f59cc43bbc1641c5fb/scripts/build-gop-legacy-display-27.py#L529-L534)仅在 macOS 编译 `WifiAwdl`。[接口实现](https://github.com/UniXNU/UniXNU-sheng/blob/639d6a008625ea9c47c5f1f59cc43bbc1641c5fb/package/ShengEthernet.cpp#L365-L390)在启用 AWDL 后设置能力位 32，处理虚拟接口请求。iOS 26 的数据结构和事件接口需另核对。
- `sheng` 的 `639d6a0` 仍引用 [Ath12kWifi `61c3fac`，早于 AWDL 实现](https://github.com/UniXNU/Ath12kWifi/compare/61c3fac122ccfdc54c4adc70eae93c545918928c...1846d2db2bc0adba9ce5a3de7283a958544ef94c)。涉及 `wifip2pd` 和配对的 [UniXNU #354](https://github.com/UniXNU/UniXNU/pull/354) 核查时尚未合入。

## 6. 12 月 14 日原版服务复测

`WIFID` 启用时，[基础作业](../../hackios-xnu-userland/userland/build.sh)同时装入 `com.apple.wifip2pd`。核对启动缓存中同名 Mach 服务和系统卷的 `/usr/libexec/wifip2pd`。与 [P7 改名轮](2026-12-01-rca-p7-bluetooth-name-scan.md#7-12-月-14-日设置改名与重启复读)相比，增加一份作业，`/xpc/launchd.plist` 随之更新。

- `p17-peer1`：`wifip2pd` 已识别 `en0`，角色为 `Infrastructure`。蓝牙 ROM 查询时 CTS 为低，AirDrop 提示蓝牙关闭。此轮未通过蓝牙前置检查。
- `reuse-p17-peer2`：同一份载荷再次启动，`bt_ready=1`。00:17:50.511，`sharingd` 浏览 `_airdrop._tcp`，`mDNSResponder` 请求 R91 选择 AWDL 和 NAN，未再出现原有服务查找错误。00:17:50.569，蓝牙报告 `Started advertising successfully status=0`。00:18:11.537，`sharingd` 报告 `no AirDrop nodes discovered`。截图 `dropok.png` 是搜索中，`dropwait.png` 显示未找到用户，未传输文件。
- 归档 `second.logarchive` 初始的 `EndTimeRef` 只到 00:17:34。按拉取的 `tracev3` 文件时间延长本地归档索引范围后，才读到本次分享。原始事件时间未改。

23G90 `wifid` 在 `0x10006197c` 传入请求号 12，`0x100061984` 调用 `Apple80211CopyValue`。`0x1000619f0` 把对象偏移 `0x1c` 作为位图起点传给 `CFArrayApplyFunction`。回调 `0x100061c3c` 将 0 到 167 的能力编号按字节和位写入。`0x100062814` 读取偏移 `0x20`，`0x100062818` 检查最低位，对应 `(0x20 - 0x1c) × 8 = 32`。该位为零时记录 `AWDL is not supported`。

真机 `wifip2pd` 的请求 12 缓冲区为 21 字节。驱动按此长度返回位图，兼容较短的请求。当前保留实际支持的能力位。请求 97 查询虚拟接口的父接口，不能对 `en0` 返回自身。389 为用户态 P2P 选项，566 为电池状态通知。现阶段只标注日志名称，未观察到这些请求阻断能力位的判断。

## 7. WCN7850 分时接收

[构建脚本](../../hackios-xnu-kernel/tools/mk-ath12k.sh)校验 UniXNU/Ath12kWifi `1846d2d` 的四份源码和头文件。`nw_p2p_awdl` 和 `nw_awdl_proto` 直接链接进 `ath12k.o`。同一批源文件使用 ASan、UBSan 运行上游宿主测试，协议 1000 项检查和 P2P 744 项断言均成功。另通过 K90 的扫描队列、加入重试和 ath12k 扫描超时测试。

[站点线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sta.c)串行处理扫描、加入和分时接收。`kern.annibale.wifi_awdl_listen` 只接受 2437、5220、5745 MHz，写入成功表示请求已排队，结果看内核的 `lx: AWDL` 或 `wifi: AWDL listen`。写入 2412 MHz 返回 `EINVAL`。默认不运行。每次请求动态分配接收环，窗口结束后释放。协议状态从 `p17rx13` 起保留到退出当前 Wi-Fi 连接。

| 内核与轮次 | 变量和结果 |
| --- | --- |
| `p17rx1` / `p17-dwell1` | 临时 P2P 接口通过 ath12k 的 `remain_on_channel` 等待固件确认换台。三个信道各完成 5 次驻留，普通管理帧入口没有收到 Action。此轮蓝牙 CTS 为低。 |
| `p17rx2` / `p17-dwell2` | 开启 P2P 被动扫描的 `scan_f_promisc_mode`。蓝牙就绪，从相册打开 AirDrop，三个信道各测 5 次，Action 计数仍为零。 |
| `p17rx3` / `p17-dwell3` | 在 RXDMA 和监视状态环订阅 Action 与 Action No Ack。蓝牙就绪，相册搜索期间三个信道各测 5 次，监视入口和同步帧计数均为零。 |

上述三轮的启动卷与 `p17-peer1` 的 753 个条目逐项一致，驻留前后 `en0` 均有 IPv4 地址和默认路由。`p17-dwell2` 和 `p17-dwell3` 的相册都显示未找到用户。仅凭短窗口内计数为零，无法判断 Mac 是否在相同信道同时发出了同步帧。

### 7.1 监视接口的启动时序

[接收窗口](../../hackios-xnu-kernel/wifi/lx/src/lx_awdl.c)使用临时 P2P 接口换台，另建固件监视接口接收其他 BSSID 的管理帧。两者仅在驱动内使用。普通 Wi-Fi 占用的主信道返回 `EBUSY`，以免监视接口分走站点流量。驻留请求为 56 ms，其中预留 16 ms 停止监视。

| 内核与轮次 | 观测 |
| --- | --- |
| `p17rx4` / `p17-mon1` | 换台后创建并启动监视接口。2437、5745 MHz 分别等待约 50、126 ms，均超过 40 ms，返回 `ETIMEDOUT`（60）。 |
| `p17rx5` / `p17-mon2` | 提前创建接口，仍在换台后发送 `VDEV_START`。准备耗时 43、124、38 ms。5220 MHz 为当时的主信道，返回 `EBUSY`（16）。 |
| `p17rx6` / `p17-mon3` | 在主信道完成 `VDEV_START`，固件报告换台后才发送 `VDEV_UP`。三次记录的启用命令提交耗时均小于 1 ms。5745 MHz 收到普通信标。蓝牙 ROM 查询两次均为 `cts=0`，未用于相册验收。 |

`p17-mon3` 的三次 `scan event started` 到 `foreign channel` 分别耗时 1014、1137、1007 ms。换台等待期间站点线程仍在处理该请求。此时序只适合单次诊断，连续同步还需解决换台等待和普通扫描争用。

### 7.2 普通信标对照

`p17rx7` / `p17-beacon1` 在管理帧和监视环分别计数信标，蓝牙已就绪。

- 相册搜索期间，Mac 同时用 `dns-sd -includeAWDL -B _airdrop._tcp local.` 浏览 24 秒，未见新增服务。相册截图 `d7end.png` 显示未找到用户。
- 手机在 2437 和 5745 MHz 分别完成三次驻留。每个频率的普通管理帧入口各收到一个同频信标，监视入口均为零，未见 PSF 或 MIF。
- 六次监视接口均有启动、停止和删除记录。测试后 HTTPS 请求返回 200。

同轮 `wifip2pd` 查询能力后提交 56 字节的请求 450，驱动拒绝。[上游定义](https://github.com/UniXNU/UniXNU-sheng/blob/639d6a008625ea9c47c5f1f59cc43bbc1641c5fb/package/WifiAwdlCore.h#L181)将其标为 `GATEWAY_ADDRESS`。未观察到请求 94、95，尚无依据将 450 的失败认定为发现中断的原因。

### 7.3 监视状态缓冲区

`p17rx8` / `p17-beacon2` 在 `VDEV_UP` 之后设置过滤器。5745 MHz 时两个状态环各轮询 11 次，各回收 2 项。2437 MHz 时各轮询 34 次，分别回收 4 和 2 项。两次完整物理层接收记录（PPDU）均为零。

`p17rx9` / `p17-status1` 检查解析器入口。2437 MHz 依次读到 `HAL_RX_STATUS_BUFFER_DONE`（294）、`HAL_RX_PPDU_START`（192）、`HAL_RX_PPDU_START_USER_INFO`（310），返回 `HAL_RX_MON_STATUS_PPDU_NOT_DONE`。单个缓冲区完成和整条 PPDU 完成是两个条件。

Linux 7.0.14 的 `dp.h` 从 2048 字节中扣除两项各 128 字节的预留和对齐空间，再扣除对齐后的 `skb_shared_info`。FreeBSD LinuxKPI 的 `skb_shared_info` 含 64 项 `frags`，对齐后占 1664 字节。反汇编 `ath12k_dp_mon_status_bufs_replenish` 确认分配参数只剩 128 字节。

[K90 分配器](../../hackios-xnu-kernel/wifi/lx/src/lx_base.c)把管理结构放在 DMA 缓冲区外，并另加 `NET_SKB_PAD`。[状态缓冲区补丁](../../hackios-xnu-kernel/wifi/lx/ath12k/patches/0007-monitor-status-size.patch)使用完整的 2048 字节。`p17rx11` / `p17-status2` 核对分配、HTT 配置和 `ath12k_dp_pkt_set_pktlen` 三处参数均为 `0x800`。2437 MHz 首次出现 `ppdu 1`，同次 `mpdu 0`，驻留后 HTTPS 请求返回 200。

### 7.4 对端与选举

`p17rx12` / `p17-status3` 的 `dwell-42.log` 记录了相册搜索期间的四次 2437 MHz 驻留。其中三次各收到一个 PSF。每次接收后均为 `peers 1 sync 1`，因为窗口结束就释放了协议对象。相册仍显示未找到用户。

`p17rx13` / `p17-peer1` 将协议对象交给站点线程，接收回调只访问当前窗口。Mac 在 `awdl0` 浏览 `_airdrop._tcp`，K90 在 2437 MHz 驻留九次，停顿 5.5 秒后再驻留一次。结果见 `peer-25.log`。

- 1 个 MIF 和 3 个 PSF 的源地址校验值均与 Mac 的 `awdl0` 链路本地 IPv6 地址按 EUI-64 还原的地址匹配。`llw0` 还原出相同地址。直接用 `ifconfig` 输出的 `ether` 字段比对，四次均未匹配。临时校验代码已移除。
- 连续三次收到 PSF 时，`sync` 从 2 增到 4，`peers` 保持 1，`master 0 aligned 1` 表示本机跟随对端。最后一次驻留时记录 `expired 1 master 1 aligned 0`，符合上游的 5 秒超时。过期检查在处理窗口时执行。
- 10 次驻留各有监视接口的启动、停止和删除记录。测试后 `en0` 保留 IPv4 和默认路由，HTTPS 返回 200。

## 8. 同步发送与原生接口

`p17tx1` / `p17-sync1` 在收到对端同步帧后的有效期内尝试发送 PSF。发送工作和驻留操作共用 `wiphy` 锁。驱动在驻留中主动执行待处理的 WMI 发送工作，防止它等到接口删除后才运行。

`peer-25.log` 记录了九次驻留，接收 1 个 MIF 和 4 个 PSF。固件对 6 个 273 字节的广播都返回成功。广播没有对端 ACK，Mac 端未确认接收。驻留后 HTTPS 返回 200。

### 8.1 原生接口与数据包

`p17if1` 在 `wifi_awdl=1` 且站点接口可用时创建 [BSD 接口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_net.c)，同时发布 `IO80211P2PInterface`。驱动只在接口存在时返回能力位 32。`wifid` 通过请求 96、97 读到角色 6 和父接口 `en0`。`wifip2pd` 记录 `Found new interface awdl0 with role AWDL`，随后更新了链路状态和 IPv6 地址。

- `reuse-p17-native1`：接口已启用 `LOCALNET_PRIVATE`、`ND6ALT`、`RESTRICTED_RECV`、`AWDL` 和 `NOACKPRI`。链路本地 IPv6 地址按接口地址生成，符合 EUI-64。此轮及 `reuse-p17-native2` 的蓝牙 ROM 查询均超时。
- `reuse-p17-native3`：蓝牙就绪。相册搜索期间手动请求 8 次驻留，收到 1 个 MIF 和 3 个 PSF。`awdl0` 接受了 9 个出站包，共 1086 字节。固件报告 6 个同步帧和 3 个数据帧发送成功。接口入站计数为零，`ifend.png` 显示未找到用户。普通 Wi-Fi 的 HTTPS 请求返回 200。

接口出站计数在进入发送队列时增加。驱动另行统计固件完成回执。两处计数均不能确认对端收到了数据。

### 8.2 原版服务初始化

| 载荷与轮次 | 原版服务与驱动记录 |
| --- | --- |
| `p17if1` / `reuse-p17-native3` | `s007.log` 中请求 117（查询同步状态）和 120（清理服务）均被拒。`wifip2pd` 报告 `Failed to clear all AWDL services` 和 `initialization error: <Apple80211Error Invalid Parameters>`。 |
| `p17if2` / `p17-service1` | 两项请求均成功，清理错误消失。`Invalid Parameters` 仍出现 3 次。 |
| `p17if3` / `p17-event1` | `s009.log` 中出现 `awdl0 event listener registered`。`wifip2pd` 创建一次 `AWDLInterface`，未再报告初始化错误。创建低延迟伴随接口的请求 293 仍失败。此轮蓝牙未就绪。 |

23G90 的 `Apple80211RawP2PEventMonitoringInit` 调用 `0x25d47fa8c`。该函数在 `0x25d47fb50` 读取连接句柄，句柄为空时返回 `-0xf3c`。`Apple80211BindToInterfaceWithService` 先经选择器 0 查询请求 43，再用选择器 1、7 确定请求通道和驱动类型。

[事件客户端](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleWLAN.cpp)只挂在点对点接口，要求调用方持有 `com.apple.wifi_awdl.event_monitor`。控制请求仍用套接字。选择器 5 声明事件通道，3 准备事件环，映射 1 为只读记录区，映射 2 为读写位置，2 注册异步通知，4 结束监听。事件 48 传递接收到的 AWDL Action 帧。布局参考 [UniXNU-sheng](https://github.com/UniXNU/UniXNU-sheng/blob/639d6a008625ea9c47c5f1f59cc43bbc1641c5fb/package/WifiAwdlIoucRing.h)。

### 8.3 相册触发的原生浏览

`reuse-p17-event2` 蓝牙就绪，未写入驻留诊断项。01:30:58.841，`wifip2pd` 记录 `AWDLBrowse` 启动，服务类型为 `_airdrop._tcp`。01:31:32.658 结束浏览，01:31:32.796 `sharingd` 记录 `no AirDrop nodes discovered`。这段记录位于原始 `tracev3` 中，读取时将临时归档的 `EndTimeRef` 延长 70 秒。

- `check-20.log` 中有 5 次自动驻留，固件对 3 个同步帧和 3 个数据帧都返回成功。`awdl0` 出站 8 包、948 字节，入站为零。`evend.png` 显示未找到用户。`en0` 保留 IPv4 和默认路由，HTTPS 返回 200。
- Mac 同期浏览到一条服务记录，未确认来源。手机的 `kern.hostname` 首个标签与系统设置的 `LocalHostName`、`HostName` 相同，和 `ComputerName` 不同。MIF 使用本机 DNS 标签，界面显示名另见 [P7](2026-12-01-rca-p7-bluetooth-name-scan.md)。
- `p17roc1` / `p17-timing1` 将固件驻留时长从驱动默认的 10000 ms 改为 56 ms，并把两项休息时间设为零。8 次从扫描开始到换台仍需 1016～1042 ms。固件对 8 个同步帧和 1 个数据帧报告成功。`awdl0` 入站为零，普通 Wi-Fi 的 HTTPS 请求返回 200。

## 9. 同步事件与 IPv6 邻居

### 9.1 换台与对端确认

`p17roc2` / `p17-timing2` 启动时，SpringBoard 因 `NSConcreteHashTable` 在枚举期间被修改而退出。`s005.log` 中的调用地址扣除共享缓存偏移后落在 `SystemStatusServer` 的 `0x277a20f74`。当时尚未注册 AWDL 事件监听。工具检测到第二个 SpringBoard 进程后退回空闲 loader。复用同一载荷的 `reuse-p17-timing3` 轮蓝牙就绪，SpringBoard 进程号保持不变。

| 轮次 | 观测 |
| --- | --- |
| `reuse-p17-timing3` | 站点线程可在同一窗口内读入同步帧并发送数据。`check-18.log` 中 8 次换台等待 1007～1039 ms，固件对 8 个同步帧和 5 个数据帧返回成功。 |
| `p17roc3` / `p17-up1` | 将 `VDEV_UP` 提前到驻留请求前，`live-28.log` 仍记录 1013～1046 ms 的换台等待。Mac 在浏览开始前没有 K90 的邻居表项，浏览期间出现了与 K90 `awdl0` 链路本地 IPv6 地址匹配的已解析表项。反向查询未找到 Mac 的主机路由。3 次定向 IPv6 回显请求均无回复。 |

提高扫描优先级和提前执行 `VDEV_UP` 都未消除约 1 秒的等待。当前代码沿用原扫描优先级，换台后再执行 `VDEV_UP`。`p17-up1` 中手机事件环的读位置依次为 0、456、912、2356、3800，每次都与上次写位置相同，说明用户态已读走前一条事件。

### 9.2 原版服务发布对端

`p17sync1` / `p17-role1` 通过事件 46 通知 `wifip2pd` 同步状态：0 为停止，1 为跟随，2 为本机主节点。角色取自驱动的选举结果。请求 117 读取同一状态，最后一项服务撤销或普通 Wi-Fi 断开时清除。相册搜索时，手机路由表出现了 Mac 的 `UHLSI` 主机路由。

- 01:50:50.276，原版服务开始浏览 `_airdrop._tcp`。01:50:52.931，`wifip2pd` 提供了 PTR 和 TXT 记录，报告 SRV 已缓存。同一时刻出现 `Failed to set the peer presence`，`check-29.log` 记录请求 415 被拒。退出浏览后，`sharingd` 仍报告没有设备。
- 23G90 `wifip2pd` 在 `0x1001199b4` 和 `0x10012478c` 传入请求号 `0x19f`。第二处传入的缓冲区为 12 字节，版本 1，地址从偏移 4 开始。[上游对照](https://github.com/UniXNU/UniXNU-sheng/blob/639d6a008625ea9c47c5f1f59cc43bbc1641c5fb/package/WifiAwdlCore.h#L1390)将该请求标为 `POST_PRESENCE_DONE`。
- [网络接口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_net.c)只接受驱动近期收到过同步帧的对端。请求确认后异步调用 `ifnet_notice_node_presence`。`IFEF_IPV6_ND6ALT` 下 XNU 将邻居设为可达且不自动过期，驱动在对端超时、服务结束或链路断开时调用 `ifnet_notice_node_absence`。

`p17node1` / `p17-notice1` 最初 8 次自动驻留未收到同步帧。浏览保持打开，手动追加驻留后，`peer-38.log` 记录了 2437 和 5745 MHz 上的 MIF，请求 415 得到应答，邻居出现和离开通知均返回 0。01:56:32.012 原版服务提供了 AirDrop 的 PTR 和 TXT 记录。相册仍显示未找到用户，退出后 `en0` 保留 IPv4 和默认路由，HTTPS 返回 200。

## 10. 驻留调度与入站数据

`p17sched1` / `p17-auto1` 在服务注册期间自动轮换 2437 和 5745 MHz。Mac 邻居表和手机路由表同时出现对端。手机 `awdl0` 从 1 个入站包增加到 3 个，累计 266 字节。内核记录前两个包在 2437 MHz 解封装，第三个在 5745 MHz。`wifip2pd` 在 02:00:05 提供 AirDrop 的 PTR 和 TXT，02:00:44 `sharingd` 仍报告没有设备。

### 10.1 接口复用

对照轮每组三次驻留，结束每次驻留时恢复普通 Wi-Fi 过滤器。下表为调用 `remain_on_channel` 到返回的耗时中位数，包含创建扫描接口和提交固件命令的时间。每组后两次从固件报告扫描开始到进入目标信道通常只需约 6 ms。

| 轮次 | 样本 | 第一次 | 第二次 | 第三次 |
| --- | --- | --- | --- | --- |
| `p17sched2` / `p17-burst1`，复用监视接口 | `live-27.log`，20 组 | 1055.5 ms | 71 ms | 73 ms |
| `p17sched3` / `p17-burst2`，同时复用扫描接口 | `live-27.log`，25 组 | 1055 ms | 35 ms | 38 ms |

两轮 `awdl0` 分别累计收到 6 个包（580 字节）和 2 个包（539 字节）。每轮从 Mac 向手机 `awdl0` 发起 3 次 IPv6 回显请求，都没有回复。搜索期间和回到桌面后，手机通过 `en0` 访问 HTTPS 均返回 200。

### 10.2 按同步时隙驻留

`p17slot1` 按同步时钟和信道序列选择驻留时隙。等待期间如有普通 Wi-Fi 扫描、连接或关机请求，驱动交还站点线程。首次启动 `p17-align1` 蓝牙未就绪。复用同一载荷的 `reuse-p17-align2` 蓝牙就绪，98 次驻留的等待中位数为 36 ms，只有一次超过 900 ms。

02:13:04，相册隔空投送页面显示当前 Mac，见 `alignend2.png`。Mac 发往手机 `awdl0` 的 3 次 IPv6 回显均收到回复，手机入站累计 33 包、6205 字节。搜索期间和返回桌面后，`en0` 的 HTTPS 请求均返回 200。

## 11. 双向发现和配对

`p17slot1` / `p17-native1` 保留接口创建前的启动保护，让原版服务管理接收范围。[SpringBoard 适配](../../hackios-xnu-userland/userland/src/inject/inject_sb26_airdrop.inc)此前只把选择保存到本地，控制中心显示所有人时 Mac 仍看不到手机。此次启动卷与对照卷的 753 个条目中，仅 `/lib/libannibale-sb26.dylib` 不同。

### 11.1 Mac 发往 K90

控制中心初始显示接收关闭。选择所有人（10 分钟）后，02:18:51 `wifip2pd` 启动 AirDrop 服务广播。Mac 在 `awdl0` 浏览到与手机广播相同的服务实例，重新打开系统分享窗口后显示 K90。

02:21:03，Mac 用生成的测试 PNG 发起发送。`sharingd` 记录 `Pin Pairing START`，`rapportd` 解析出手机的 IPv6 地址和配对端口，发出 TCP SYN。两秒后记录 `flow stall timeout`。手机有对应的监听端口，桌面未显示接收提示。02:23:39，Mac 记录用户取消。

### 11.2 K90 发往 Mac

用户从相册发起反向投送。02:25:32 的 `reverse-next.png` 显示目标下方为等待中，隔空投送代码弹窗显示进度指示器。以下为本地时间，连接编号来自 Mac 的 `rapportd` 日志。

| 时间 | 观测 |
| --- | --- |
| 02:23:56.546 | Mac 的 `sharingd` 显示配对隐私提示。 |
| 02:24:00.268 | Mac 在用户接受提示后记录 `Showing PIN pair prompt`。 |
| 02:24:05.766 | 手机 `wifip2pd` 记录 `AWDLDatapathInitiator` 已建立数据通道。 |
| 02:24:09.248 | Mac 的 `C76` 记录 `Transport protocol connected (tcp)`，使用 `awdl0`。 |
| 02:24:09.642 | Mac 的 SwiftTLS 记录 `server got client hello`。 |
| 02:24:09.913 | Mac 依次记录 `sending server hello`、`sending server EE` 和 `sending server finished`。 |
| 02:24:11.131 | Mac 记录 `flow:connect_stalled @2.000s`。 |

02:27:16，按两端地址和端口对照手机 `netstat -anv -f inet6` 和 Mac `nettop`。新连接仍为 `ESTABLISHED`，手机发送 397 字节，接收 0 字节。Mac 收到 1588 字节，其中重复 1191 字节，去重后为 397 字节。另一条连接在手机上已接收 3962 字节，发送 1917 字节。

本次停在配对握手阶段。Mac 日志记录到服务端提交响应，尚未确认响应是否发上无线信道、是否在 K90 的接收窗口内到达。手机部分统一日志显示 `<compose failure [shared UUID]>`。现有记录未见代码校验失败或激活状态拒绝配对。

### 11.3 配对停滞期间的独立 TCP 测试

手机绑定 `awdl0`，每次新建 IPv6 TCP 连接并发送 397 字节合成数据。Mac 在同一接口监听，收到完整请求后发回指定长度的测试数据。手机逐字节校验。时间从手机开始连接算起。

| Mac 延迟回复 | 回传字节数 | 收到首批数据 | 校验完成 |
| --- | ---: | ---: | ---: |
| 无 | 512 | 0.188 s | 0.188 s |
| 无 | 8192 | 0.386 s | 0.386 s |
| 270 ms | 512 | 1.096 s | 1.096 s |
| 270 ms | 8192 | 2.518 s | 2.518 s |
| 270 ms | 32768 | 1.502 s | 3.035 s |

5 次校验均成功，原配对连接在 02:31:00 仍为发送 397 字节、接收 0 字节。同期 Mac 用 56、256、800、1432 字节载荷分别做 4 次 IPv6 回显测试，依次收到 2、3、2、3 次回复。这组结果排除了所有 TCP 回程数据都无法送达的解释。Mac 的 `connect_stalled` 是一次进度报告，后续连接仍可处于 `ESTABLISHED`。

## 12. 驻留内交付和服务广播

`p17reply1` / `p17-reply1` 将入站数据交付提前到当前驻留窗口。接收回调只追加数据并唤醒站点线程，站点线程按已发布的数量向 XNU 交付，退出窗口后再处理余下的帧。每次驻留仍最多发两个数据帧。

启动后蓝牙就绪，HTTPS 请求返回 200。控制中心操作期间 `en0` 曾断开，重新关联后只有链路本地地址。请求 DHCP 后，02:36:05 已有默认路由，02:36:18 和 02:42:02 的 HTTPS 请求均返回 200。

内核已记录 `AWDL early input`。Mac 通过 Bonjour 解析出手机的 AirDrop 服务和匹配的 IPv6 地址，邻居表中却没有手机。Mac 发起 4 次回显均报无路由，手机发起的 3 次独立 TCP 测试均在连接阶段超时。此时未能对比提前交付前后的回包时延。

Mac 的 `wifip2pd` 持续记录 `Failed to parse event[48]`。失败事件中，最短的有 1007 字节，包含 7 条服务响应；最长的有 1262 字节，包含 10 条响应和 3 条请求。按 TLV 长度遍历可到达事件末尾。

### 12.1 缩短广播帧的对照

`p17mif1` 首轮蓝牙未就绪。复用相同载荷的 `reuse-p17-mif2` 恢复了双向 IPv6 邻居记录。限制 MIF 大小后，Mac 仍拒绝每帧含 5 条服务响应的广播，失败事件长度为 737 和 775 字节。02:48:04 至 02:49:04，Mac 的 `received` 和 `dropped` 同时增加 205。已撤销长度限制。

Mac 主动向手机发送 397 字节测试数据并校验手机的应答。BSD socket 两次用时 0.727、1.401 秒，Network.framework 两次用时 0.488、0.204 秒。手机发起连接时，Mac 延迟 270 毫秒回复 512、8192、32768 字节，手机三次都校验成功，首批数据分别耗时 3.025、2.275、1.160 秒。02:47:35 发起的原版配对仍停在 `SYN_SENT`。

### 12.2 将 iOS 服务记录转换为 AWDL 格式

`wifip2pd` 的请求 120 使用 D2D 字典。K90 原先直接广播了本地记录。实测 `_airdrop._tcp` 的名称以 `c0 0c 00` 结束，后面是记录类型和版本。D2D 的 `c0 0c` 表示 `_tcp.local`，在 AWDL 中指 `local`。两个字典对 PTR 和 SRV 目标的编码也不同。

`annibale_net.c` 保留原始记录用于精确删除。服务集合变化时，`annibale_awdl_services.h` 生成服务位图和更新序号，将反向 IPv6 PTR 转为 ARPA，按 PTR、SRV、TXT 顺序编码支持的服务。浏览请求留在本地。无线侧只读取完整转换成功的结果。

宿主机用 ASan 和 UBSan 运行 `tools/tests/test-annibale-awdl-services.c`，检查广播顺序、名称编码、位图、截断和清空。再从 Mac 拒收的历史事件还原 9 组本地记录，固定相同更新序号，与 [UniXNU-sheng 的 WifiAwdlCore.h](https://github.com/UniXNU/UniXNU-sheng/blob/639d6a008625ea9c47c5f1f59cc43bbc1641c5fb/package/WifiAwdlCore.h#L807-L1125) 逐字节对照。9 组输出全部一致。

### 12.3 红米显示原版接收提示

`kernel-12377-p17wire1-p17-wire1` 使用 `wifi_awdl=1`，蓝牙就绪。02:54:04 至 02:57:04，Mac 的 `wifip2pd` 累计收到 475 个新事件，`dropped` 保持 4579，`postSucceeded` 从 583 增至 584。这段时间内没有 `Failed to parse event[48]`。

| 时间 | 实测结果 |
| --- | --- |
| 02:54 | 红米已显示获取代码提示。此时尚未从 Mac 的新窗口选中设备，关闭提示后另测 |
| 02:55:50 | Mac 选中红米，待发内容为生成的测试 PNG，`sharingd` 记录 `Pin Pairing START` |
| 02:55:52 | Mac 报告 `flow stall timeout` |
| 02:56:09 至 02:56:22 | 红米的 IPv6 邻居记录已撤回，控制中心显示接收关闭 |
| 02:56:45 | 重新选择所有人后，两端邻居记录恢复，红米再次显示「获取隔空投送代码」 |
| 02:57:26 | 普通 Wi-Fi 的 HTTPS 请求返回 200，耗时 0.76 秒 |

Mac 先显示输入框，红米在重新开启接收后才显示获取代码提示。两张截图只能确认两个窗口都在屏幕上。

## 13. 原版配对和 PNG 双向传输

### 13.1 配对卡住的三种情况

以下均使用 `p17wire1`。连接编号来自 Mac 的 `rapportd`，同一时间的其他连接可能有独立的 `PairVerify` 错误。

| 时间和方向 | 连接进度 | 结果 |
| --- | --- | --- |
| 02:59:32 Mac → K90 | `C109` 发出 SYN，2 秒后报告停滞，03:02 仍为 `SYN_SENT` | Mac 在 02:59:35 收到输入，02:59:43 返回 `no endpoints returned` |
| 03:03:26 Mac → K90 | 手机先启用接收，在 Mac 选中设备后弹出提示。输入代码后的 `C112` 于 03:03:34 完成 TLS，手机收发分别为 854、262 字节 | 03:04:15 仍返回 `no endpoints returned` |
| 03:04:41 K90 → Mac | Mac 显示代码。`C116` 读到 397 字节，向 TLS 连接写入 262 字节，03:04:49 报告停滞 | 03:05:29 手机对应 TCP 连接仍为发送 397 字节、接收 0 字节 |

保持手机原载荷和 Wi-Fi 连接，用 Network.framework 在 Mac 的 `awdl0` 上接收 397 字节合成数据，延迟 143 ms 后回传 262 字节。手机从连接到收到应答分别用了 3.060、1.096、0.772、2.466、1.339 秒，五次内容校验都成功。

03:08，Mac 的 `rapportd` 仍有 3 条 `SynSent` 连接各发送 84 字节，另有多条旧连接处于 `FinWait1`。向当前用户的 `rapportd` 发送 `SIGTERM` 后，原进程以 0 退出，系统重新启动服务。新连接出现 TCP 重传，随后完成传输。尚未查明旧连接长期保留的原因。未将重启 Mac 服务加入手机或日常操作流程。

### 13.2 收件位置和文件校验

Mac 通过系统 `NSSharingService` 发送生成的 `K90-P17-LINK-01.png`，大小为 640 × 480。03:09:33 选中 K90，03:10:33 输入手机显示的代码，03:10:34 客户端完成 TLS。03:10:45，Mac 的 `sharingd` 记录 `Pin Pairing resolve with PIN succeeded` 和 `Pin Pairing END`。

03:10:49，手机照片库记录 `com.apple.sharingd` 导入这张 PNG，`ZCOMPLETE=1`，未隐藏、未移入废纸篓。接收提示的「查看」打开「最近保存」，当时只显示两张旧图。切换到「图库」后，最后一张就是测试图，能打开并从系统分享页回传。

03:16 的首次回传到达 Mac 接收通知。打开「接受」菜单后尚未选择保存位置，03:17:31 Mac 收到 `STOP_SENDING`，随后记录 `User did not accept request`。该次未收件。

再次回传时，Mac 于 03:18:36 确认接收，03:18:39 记录解压完成并发送上传响应，两个 HTTP/3 POST 均返回 200。03:18:47 接收端结束 `PostAccept`。Mac 下载目录中的文件、手机 `DCIM` 中的文件与原图均为 11,685 字节，逐字节比较一致。

测试图 SHA-256：`e019a1708fbe4ab7c457aa52cf435f537d5c06ed1c0b6f11df6574ea9ea4c18b`。

### 13.3 发送状态和普通 Wi-Fi

03:14:42，手机相册的隔空投送页显示两个同名 Mac。分别选中过两项，03:16:47 两项均显示等待中。03:19:06 和 03:19:46 页面只剩一项，仍显示等待中。手机的 `AirDropUI` 在本机时间 03:18:37 已记录 `End session for transfer identifier`，但传输标识在日志中被隐藏，无法从这条记录判断留下的是哪一项。

Mac 发往手机后，普通 Wi-Fi 的 HTTPS 请求返回 200，默认路由仍在 `en0`。`wifid` 在信道 44 上记录的 RSSI 从 03:10:48 的 −27 dBm 降到 03:11:25 的 −93 dBm，03:11:57 回到 −29 dBm。截图中 Wi-Fi 图标相应从满格变为一格，又自行恢复。驱动直接更新关联接入点最近一帧的信号值，这段记录没有逐帧的接收信道和信噪比，仍需区分真实弱信号与个别异常采样。

## 14. 回传时的发送队列

### 14.1 重试期间的计数

03:21 的手动回传完成了 TLS 握手，随后手机 `sharingd` 的 QUIC 发送反复失败。iOS 26.6.2 的 `libquic.dylib` 在共享缓存偏移 `332643212` 处记录 `unable to send frames`。03:21:25 至 03:22:44 保存的统一日志中，该调用点出现 2,227,546 次。

| 时间 | 手机 `awdl0` 出站包数 | 出站错误 | 全机 UDP 输出 |
| --- | ---: | ---: | ---: |
| 03:22:13 | 1597 | 379187 | 398640 |
| 03:22:26 | 1711 | 1563454 | 1583996 |
| 03:23:16 | 2149 | 4946423 | 4979005 |
| 03:23:54 退出分享 | 2437 | 7974909 | 未采样 |
| 03:25:52 | 2442 | 7974909 | 未采样 |

`p17wire1` 使用 `IFNET_INIT_LEGACY`，在 `awdl_output` 里复制帧。16 个位置用完后，驱动直接返回 `ENOBUFS` 并释放包。此时 XNU 看不到队列积压，无法根据无线窗口的消耗速度调度各条流。

### 14.2 由 XNU 持有待发包

`p17fq1` 仅更改 [awdl0 的发送路径](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_net.c)。启动卷 753 项与 `p17wire1` 一致。保留 `en0` 的原发送方式和每次驻留最多两包的限制。

- `awdl_enqueue` 把包交给 `ifnet_enqueue`，保留 XNU 的排队和流量反馈。`awdl_start` 只唤醒站点线程。
- 站点线程到达可用时隙后调用 `ifnet_dequeue`。XNU 在出队时清除调度时间戳，因此另用 mbuf 标签保留入队时刻。超过 2 秒的包丢弃，链路断开时调用 `ifnet_purge`。
- 旧版在提交时统计发送，新版在出队时统计。为检查重试频率，同时读取全机 UDP 输出和 `sharingd` 的 QUIC 日志。

### 14.3 已配对设备的回归

手机重新启动后，图库里的测试图仍能打开。三次从相册发起的投送均只显示一个 Mac，无需再次输入代码，手机最终均显示「已发送」。本轮没有重启 Mac 的 `rapportd`。

| 时间 | 方向和测试图 | 结果 |
| --- | --- | --- |
| 03:29:11 | K90 → Mac，11,685 字节 | 03:29:30 Mac 记录 `FileTransferSucceeded`，文件逐字节一致 |
| 03:30:18 | 退出分享页后再发同一张 | 03:30:32 文件逐字节一致，投送期间普通 Wi-Fi 的 HTTPS 请求返回 200 |
| 03:31:46 | Mac → K90，160,663 字节 | 03:32:09 三次 POST 均返回 200，手机显示完成，`DCIM` 中的文件逐字节一致。Mac 日志显示本次走 `en0` |
| 03:34:43 | K90 → Mac，回传 160,663 字节 | 使用 `awdl0`。Mac 于 03:35:07 接受，03:35:24 完成上传，文件逐字节一致。上传请求耗时 16.791 秒 |

大图 SHA-256：`d3a73eef28c3d4a621591ff1e082e62b3c78b32a84204110012469248140a43b`。这次回传期间，`awdl0` 的发送错误由 6 增至 25，全机 UDP 输出由 805 增至 1142。03:27:28 至 03:35:46 留存的手机日志中，`unable to send frames` 的调用点出现 8 次。尚不能从汇总计数区分过期包和其他丢包。

### 14.4 驻留窗口内的发送量

`p17fq2` 在[站点线程](../../hackios-xnu-kernel/wifi/lx/src/lx_awdl.c)中将每轮发送上限改为 6 包。WMI 待处理数达到 6 时停止取包。保留原有的 30 ms 提交截止时间、40 ms 监听窗口和普通 Wi-Fi 扫描优先级。首次启动蓝牙 ROM 两次超时，复用同一份载荷后 `bt_ready=1`。

以下各轮均从图库回传同一张 160,663 字节的测试图。Mac 下载目录中的新文件均与原图逐字节一致，手机均显示「已发送」。表中耗时取 Mac `sharingd` 的上传 POST 记录，未计入发现、握手和等待用户接受的时间。系统会自行选择网络路径。

| 轮次与发起时间 | Mac 接口日志 | 上传请求耗时 | K90 `awdl0` 发送错误 |
| --- | --- | ---: | --- |
| `reuse-p17-fq2bt` 03:41:25 | `awdl0` | 10.630 秒 | 5 → 5 |
| `reuse-p17-fq2bt` 03:42:31 | `awdl0` 和 `en0`，不用于直连测速 | 0.057 秒 | 5 → 5 |
| `p17fq3` 03:45:55 | `awdl0` | 5.358 秒 | 4 → 4 |
| `reuse-p17-fq4bt` 03:51:14 | `awdl0` 和 `en0`，不用于直连测速 | 0.051 秒 | 4 → 4 |
| `reuse-p17-fq4bt` 03:52:07 | `awdl0` | 6.384 秒 | 4 → 4 |

`p17fq3` 还处理了断链与入队并发的情况。清空队列后才入队的旧包，出队时按新链路建立时间过滤。[宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-awdl-queue.py)覆盖超过 16 包的突发入队、`EQFULL` 和 `ENOBUFS` 的返回与释放、2 秒过期边界、断链清空和跨链路延迟入队。测试用替身模拟 ifnet，实际流量控制由真机投送检验。

03:52:07 的直连回传期间，`awdl0` 发送错误保持 4，手机 `sharingd` 仍记录了 7 次 `unable to send frames`。`awdl_enqueue` 直接返回 `ifnet_enqueue` 的结果，驱动只在入队前拒收或出队校验失败时自行增加错误计数。排查重试时要同时检查接口计数、UDP 输出和 QUIC 日志。

本轮归档中有些日志显示 `<compose failure [shared UUID]>`。核对归档 UUID 与 23G90 共享缓存后，从 `traceID` 高 32 位取得格式串偏移 `0x13d591ed`，读回的格式串以 `unable to send frames` 结尾。`reuse-p17-fq4bt` 的 41 条相关记录均匹配该格式串和第 14.1 节的调用点，其中 7 条来自本节的直连回传，34 条来自第 14.6 节。格式串没有给出每次失败的具体错误码。

### 14.5 普通 Wi-Fi 的信号读数

`p17fq1` 的 39 条 `wifid` 记录均指向信道 44，其中 32 条为 −30 或 −31 dBm，7 条为 −93 或 −94 dBm。`p17fq3` 在驱动中对照当前接入点的信标、接收频率和驻留状态。`live-38.log` 里低于 −80 dBm 的 19 次采样都标为 5220 MHz，其中 17 次发生在 AWDL 接收窗口内。只比较频率仍会把这些样本用于 `en0`。

`p17fq4` 从请求换台到取消驻留返回期间，暂停用收到的管理帧更新当前接入点的信号。回到主信道后，[站点接收路径](../../hackios-xnu-kernel/wifi/lx/src/lx_80211.c)只采纳频率匹配、信号有效且帧校验通过的读数。原始扫描结果仍单独记录。

本次启动也遇到蓝牙 ROM 超时，复用同一载荷后蓝牙就绪。03:49:48 至 03:59:48 的 34 条信号记录中，33 条在 −26 至 −28 dBm 之间，03:51:31 仍出现一次 −91 dBm。两轮采样间隔和传输负载不同，尚不能判定信号问题已解决。

### 14.6 约 1.1 MiB 图片的双向实测

`reuse-p17-fq4bt` 使用新生成的 1600 × 1200 PNG，文件大小 1,144,689 字节。原图、手机 `DCIM` 文件和 Mac 下载目录中的回传文件逐字节一致。SHA-256 为 `69dfa2afd17afd3aa6965abe998df0a42317000b29f01142f4da9753995652e7`。

| 时间 | 操作与结果 |
| --- | --- |
| 03:53:37 | Mac 首次发起。手机截图片段中未见邀请，采样有间隔，无法排除漏看。03:54:23 Mac 记录 `timeout` 和 `Declined`，两个 POST 的状态为 0，未执行拒绝操作。 |
| 03:55:31 | Mac 重试。03:55:34 手机收到并接受邀请，Mac 三个 POST 均返回 200，接口为 `en0`。手机打开「最近保存」后未立即显示新图，随后在图库末尾找到并打开。 |
| 03:57:51 | 手机从图库回传。Mac 于 03:58:04 接受，03:59:22 两个 POST 均返回 200，上传请求耗时 77.071 秒。接口日志只出现 `awdl0`。手机从「正在发送」更新到「已发送」。 |
| 04:00:25 | 手机已回到桌面，接收范围恢复为「接收关闭」。两端的对端路由已撤销。普通 Wi-Fi 默认路由仍为 `en0`，HTTPS 返回 200。 |

回传前后，`awdl0` 出站包数由 936 增至 2194，出站错误由 11 增至 133，全机 UDP 输出由 1685 增至 3095。该次投送的手机日志中，QUIC 发送失败调用点出现 34 次，任一自然秒最多 2 次。退出分享后出站错误仍为 133。原来的高频重试未复现，长时间直连仍需区分排队过期、调度丢包和无线发送失败。

04:02 复核：改用 XNU 队列后，Mac 下载目录新增 9 份测试图，分别为 11,685 字节 2 份、160,663 字节 6 份、1,144,689 字节 1 份。逐份与对应原图比较，内容全部一致。此时手机 `awdl0` 出站错误仍为 133，普通 Wi-Fi 的 HTTPS 请求返回 200。

本地复测输入保留在 `scratch/p7-p17-1214/`。`storm/`、`fqstats/` 和 `fq4end/` 用于对照重试和信号读数，`manual-live.log` 与 `fq4logs/` 用于追查接收超时，`fq-before.apfs` 用于核对启动卷，生成的 PNG 与测试脚本用于复测。待完成超时和长传输排查并保存结论后清理。

## 15. 默认配置验收

[日常桌面配置](../../tools/k90auto/boot_profile.py)和[独立启动镜像](../../hackios-xnu-kernel/xnuloader/mkstandalone.py)都开启 `wifi_station=1 wifi_awdl=1`；12 月 16 日起 `wifi_station=1` 改由[内核默认值](../../hackios-xnu-kernel/xnu/files/pexpert/gen/annibale_boot_defaults.h)提供。本地构建和发布包的合成脚本共用独立启动入口。接收范围仍由系统设置决定。诊断时传 `wifi_awdl=0` 可单独关闭 AWDL。最小配置仍需显式选择无线功能。

`p17-normal` 使用 `12377-p17fq4`，未传 `--boot-args`。日常和独立启动载荷的 `cmdline` 各含一项 `wifi_awdl=1`。独立启动载荷仅在宿主上完成打包和参数核对。真机运行日常载荷，辅助盘 753 个条目与基线一致，`kern.bootargs` 包含两项无线参数，`bt_ready=1`。

04:08:51 从图库选择已配对的 Mac。04:09:09 Mac 下载目录中的 PNG 与 160,663 字节的原图逐字节一致，手机显示「已发送」。Mac 的 `sharingd` 接口记录只有 `awdl0`，两个 POST 均返回 200，上传请求用时 6.477 秒。手机的 `awdl0` 出站错误保持 3，投送期间及退出后普通 Wi-Fi 的 HTTPS 请求均返回 200，默认路由仍为 `en0`。

## 16. 控制中心屏幕镜像

### 16.1 发现与连接

手机在 `en0` 浏览到两个 `_airplay._tcp` 服务，`AVRouteDetector.multipleRoutesDetected=1`。原有 SpringBoard 注入代码给 `AVOutputDeviceDiscoverySession` 和 `MRUMirroringController` 的 `availableOutputDevices` 固定返回空数组，还忽略了 `setDiscoveryMode:`。移除这两处拦截后，`p17-cast` 在控制中心显示小米电视。关闭面板再打开，1 秒后和随后 4 秒的截图中均有电视。`awdl0` 缺失时的 AirDrop 离线处理保留。

点电视后，`airplayd` 两次采样都在 `APEndpointStreamScreenCreate` → `FigVirtualDisplaySessionCreateWithComponents` → `FigXPCRemoteClientCreate` 等待回复。23G90 的 MediaToolbox 在 `0x1976d0418` 选用 `com.apple.backboardd.virtualframebuffer`。启动缓存已列出该服务，`backboardd` 却读到了旧版预置的 `wirelessdisplay_max_count=0`。`p17-vfb` 记录的虚拟屏数量上限为 0，本地调用 `FVDUtilsCopyFramebufDescriptions` 也在 6 秒后超时。

`init` 只在文件缺失时复制初始偏好。新安装沿用系统默认值；旧数据卷由 `backboardd` 在首次打开显示设备前清除 `com.apple.coremedia` 中数值为 0 的旧键，保留其他键和非零值。`p17-vfbon` 读到系统默认上限 5，原版服务启动，本地探针拿到回复并在 45 毫秒内退出。再次启动后探针用时 37 毫秒。

### 16.2 画面发送

`p17-vfbon` 点小米电视后 2 秒，控制中心显示勾选和「停止镜像」。`airplayd` 建立屏幕数据流并收到首帧，在本进程内为 `498×1080` 画面请求 `ftvc` 编码。原版 H.264 编码器报告 `-8969`、`-8972`，`fvdp_sendEncodedFrame` 返回 `-12782`，发送统计为 0 字节。点停止后 `backboardd` 记录 `unplug`。

23G90 的 VideoProcessing 根据用途选择 `ftvc` 的后端。AirPlay 的用途值为 20，进入 `VCP_H264_Legacy`。`videocodecd` 中注册的 `avc1` 编码器只在该进程内可见。单独把用途改为 `standard` 后，系统请求原版 `avc1` 编码器，仍返回 `-12908`。

打包脚本让 `airplayd` 加载视频插件。插件在该进程只注册 AVC，成功后通过 `registerDefaults:` 为 `com.apple.coremedia` 提供 `wirelessdisplay_encoder_codec_type=avc1`。已有显式偏好优先。退出进程后默认值失效，手机偏好文件中未留下编码配置。

`p17-mode` 先用跨进程编码和指定的 `420v` 验证出帧，再依次撤掉像素格式和跨进程设置。原版进程内会话按编码器声明提供 `420v`，无需更改用途。`p17-video` 从手机编码器取出连续 300 帧，Mac 用 FFmpeg 解出控制中心和两页桌面。连接初期出现过 `SinkODrops`，翻页时连续 6 秒共编码 169 帧，含 29 个空闲帧，编码队列丢 2 帧。

### 16.3 接收端结果

手机与接收端接入同一局域网。以下画面测试使用本地 AVC 实验包，`v0.3.1` 发布包只验证到发现设备。[接收端复测方法](../../tools/k90auto/README.md#屏幕镜像检查)按发现、连接、实际画面和重连分开检查。

| 接收端 | 实测结果 |
|---|---|
| Mac 上的 UxPlay | ✅ 通过/已完成：接收窗口显示桌面，左右翻页后与手机一致。接收端保存的 H.264 为 498×1080，FFmpeg 解出 908 帧。停止后关闭采样，再次连接能看到桌面。 |
| macOS 27.0 原版隔空播放接收器 | ✅ 通过/已完成：Mac 允许同一网络中的设备连接。改用系统的 TCP 镜像后，Mac 全屏显示桌面，左右翻页与手机一致，接收统计见下节。 |
| 小米电视 | ✅ 通过/已完成：可见手机竖屏画面，收起控制中心时画面随之变化。Iris 版的发送与断开记录见 §16.5。 |

Mac 上的 UxPlay 1.73.7 原版能显示首帧，静止一段时间再滑动时画面停住。两次接收记录分别在 235 和 187 帧后失去有效视频。该版本处理短包时会提前耗尽上一段保留的数据。本机测试版按实际收到的字节数更新余量，保留未消费部分；相同显示设置下完成了上表的翻页和重连。该改动仅在 Mac 测试程序中，未随手机载荷分发。

本轮未验证声音、横屏、受保护内容和长时间功耗。重连后手机 HTTPS 返回 200，`bt_ready=1`，`SpringBoard`、`backboardd`、`airplayd`、`cameracaptured` 和 `audiomxd` 的进程号保持不变。

### 16.4 macOS 原版接收器黑屏（2026-12-14）

`p17-mac1` 在 macOS 27.0（26A428）复现黑屏。Mac 接受请求后，手机的 `APEndpointStreamScreenUDP` 和 Mac 的 `APReceiverScreenSessionUDP` 都启动了 `AVCVideoStream`。手机请求 `1920×1080`、60 fps。Mac 全屏截图全黑，手机日志没有 §16.2 中的 `fvdp_statsReport`，接收日志也没有首帧入队记录。另一次请求在 Mac 上等了 15 秒无人接受，返回 `-6776 kAccessErr`，当时尚未创建视频会话。

23G90 的 `AirPlaySender` 在 `0x227837dc8` 检查激活选项 `ForceTCPScreenMirroring`。未指定时，`0x227837de8` 调用 `AirPlaySupport` 的 `APSSettingsIsFeatureEnabled`，查询 `AVConferenceBasedScreenMirroring`，随后检查发送端和接收端的 UDP 能力。`AirPlaySupport` 在 `0x22799d694` 先读取设置值，再决定是否使用系统功能开关。独立进程实测：原始查询为开启，向 `com.apple.airplay` 注册进程内默认值 `NO` 后为关闭，另起进程查询仍为开启。

`p17-mac2` 只在 `airplayd` 注册 OpenH264 成功后增加这项默认值。两个辅助盘各有 756 项，逐项比较只改变了 `libannibale-vt.dylib`。原版 `AirPlaySender` 改用 TCP 屏幕流，`airplayd` 在本进程选择 `avc1`。Mac 的 `APReceiverScreenSession` 收到 `884×1920` 视频，硬件 H.264 解码器输出首帧，控制中心记录 `Did enqueue first frame`。Mac 接收窗口依次显示桌面第一页、第二页和回到第一页。手机点「停止镜像」后退出全屏。

Mac 共收到 265 帧，四段解码统计合计 265 帧，丢弃 0 帧，全部标为延迟输出。手机 17 条每秒统计合计编码 258 帧，其中空闲帧 131，`EncQDrops=216`、`SinkODrops=79`。两端统计时间范围不同。手机端队列丢帧和延迟仍需优化。此次验证覆盖 TCP 镜像，UDP 会话内部在哪一步停止出帧还有待定位。

`p17-mac3` 移除日志插件及其注入配置，视频插件与上一轮逐字节一致。重启后从控制中心再次选择同一台 Mac，接收端收到 276 帧，桌面左右翻页和停止镜像均成功。两次成功会话都通过同一局域网传输。当时手机的蓝牙 ROM 握手超时，`bt_ready=0`，未测试点对点投屏。

### 16.5 Iris 编码与画面转换

换用 [Iris 硬件编码](2026-12-01-rca-m10-video-encode.md#12-iris-硬件编码2026-12-14) 后，Mac 初测每秒仍只收到约 16 帧。每 30 帧统计一次，编码调用平均用时 3.2～3.4 毫秒，交回样本后平均等 56～74 毫秒才收到下一帧。14 次 `airplayd` 线程采样都在 VideoToolbox 到 `IOSurfaceAccelerator` 的转换路径上看到运行中的线程。

启用 `m2_log=1` 后，日志显示 `backboardd` 先把 1206×2622 的 BGRA 桌面缩成 884×1920 的 `420f`，`airplayd` 再把它转换为同尺寸的 `420v`。[MiniM2Scaler](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniM2Scaler.cpp) 原先在第二步逐像素转为 RGB 再转回 YUV。现在直接换算亮度与色度范围，第一步也只在每个 2×2 像素块的左上角计算色度，沿用原来的采样位置。两步转换仍由 CPU 执行。

| 对照 | macOS 原版接收器 | 手机端 |
|---|---|---|
| 原有转换 | 首帧入队至停止约 15 秒，收到 247 帧 | `EncQDrops=189` |
| 仅改范围转换 | 同样约 15 秒，收到 541 帧 | `EncQDrops=3`，每秒统计中有 385 个空闲编码帧 |
| 再改桌面缩放 | 连续左右翻页期间，12.020 秒显示 680 帧 | 保留下来的 10 条连续统计每秒提交 49～59 帧，`EncQDrops=0` |

`m10-clean` 关闭临时计时和日志探针后复测，桌面第一页、第二页和返回第一页都与手机一致。Mac 全程收到并解码 1,664 帧，解码丢帧为 0。显示队列在首尾两个统计区间分别丢弃 28 和 20 帧。连续翻页期间完整的两个统计区间共 12.019 秒，显示 681 帧（56.7 fps），丢弃 0 帧，`>16ms late` 为 0。显示计数可能包含重复帧，端到端触控延迟还需另测。

同一载荷连接小米电视约 40 秒。Iris 以 498×1080 出帧，左右翻页期间 `en0` 出站增加 290,612 字节，接口发送错误为 0。停止镜像后，驱动确认编码会话关闭，`backboardd` 报告无线显示已断开。该轮只核对了手机端状态，接口字节数包含同期其他网络流量。

## 17. W13 AWDL 边界审计与队列清理（2026-12-28）

复核 XNU 12377 `osfmk/device/device.defs`（第 631 行 `wake_port : mach_port_make_send_t`）与 [AnnibaleWLAN.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleWLAN.cpp)，确认 `AnnibaleAwdlClient` 注册事件监听与 `halt()` 的异步端口引用计数平衡，`eventLock -> net_tx_lock` 锁序无逆序。

静态排查在 AWDL 会话切换与事件上报路径确认两处边界缺陷并完成修复（不改动 `wifi/lx/` 与 `ath12k.o`）：

- **会话起停未清理旧包**：[annibale_net.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_net.c) 的 `annibale_awdl_services()` 在服务数降为 0 时未调用 `ifnet_purge(awdl_ifp)`，在服务数从 0 增至非 0 时也未推进 `awdl_link_since`。取消隔空投送后 2 秒内重试，或空载期间排队的 IPv6 多播包，会占满首轮驻留的 6 包发送额度。现于 `0 <-> 非 0` 切换时在锁外清理 `awdl0` 队列，并在会话开启时刷新 `awdl_link_since` 时间戳，活跃会话内追加服务不触发清队。
- **非 2437 MHz 信道换算下溢**：`AnnibaleWLAN.cpp` 的 `lx_os_awdl_action()` 原使用 `frequency == 2437 ? 6 : (frequency - 5000) / 5`，传入其他 2.4 GHz 或非法频率时会触发无符号整数下溢。现改为按 2.4 GHz（2412～2484 MHz）与 5 GHz（5000～5924 MHz）分段换算，越界频率归零。

[AWDL 队列回归](../../hackios-xnu-kernel/tools/tests/test-annibale-awdl-queue.py)（含 2 项编译变异）与 [Apple80211 扫描与信道回归](../../hackios-xnu-kernel/tools/tests/test-annibale-apple80211-scan.py) 在 ASan 与 UBSan 下通过，`annibale_net.c` 与 `AnnibaleWLAN.cpp` 的 XNU 12377 `arm64` 语法检查均为 `rc=0`。真机仍待复测首次配对超时、取消后连续重试及大文件直传速度。
