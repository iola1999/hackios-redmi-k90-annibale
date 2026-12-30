# P13 基带第二阶段无应答与移动数据链路

适用 REDMI K90（SM8750）和 iOS 26.6.2（23G90）。2026-12-02 复核现行源码、原版系统组件和批 14、批 29 的留存日志。

## 1. 结论

K90 的 MPSS 已用本机固件启动，并通过 SMEM GLINK 接入 QRTR。当前原版 CommCenter 在 V57 蜂窝配置下选择 MAV25 的 PCIe 启动流程。第二阶段的 Sahara Hello 应由进入 SBL 执行环境的 MAV25 端点发出。K90 基带桥已实现 Sahara 设备端并通过宿主与整核链接，BBUpdater 是否完成第二阶段待 bb=1 modem=3 轮验证。[批 14 实测](../progress/2026-11-27-batch14-results.md#6-b5r46flipwd25-mpss-node-0-与双槽-uim-验收p13)、[原厂 PCI 用户态接口](2026-11-30-ro-baseband-pci-kernel.md)、[实现与验证记录](../../out/cellular-ui-review.RnLLd9/impl-verify/VERIFICATION.md)

12 月 4 日，独立基带真机通过实体 USIM 的 PIN 验证及卡状态重查。候选 `p13-nas-system-info` 在同一 MPSS 会话的连续 `READY` 区间内收到 5G 已注册通知。后续 MPSS 诊断在无主动 USB 命令的窗口内记录到复位，触发源仍未知。更长时间运行和重启后恢复仍待验收。[同会话注册记录](#94-12-月-4-日的实体卡与注册读数) · [MPSS 与复位对照](#95-mpss-服务公告与复位对照)

## 2. 本机 MPSS 启动过程

- `modem=3` 时加载本机固件和 DTB，经 Qualcomm PAS 验证和启动。`s2q` 记录固件 PAS 返回 0，MPSS 在 700 ms 发出 READY，随后打开 GLINK 的 IPCRTR 通道并在 QRTR 使用节点 0。[MPSS 启动源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_boot.inc)、[MPSS 工作线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- `b5r46` 记录 WDS、DMS、NAS、UIM 等 QMI 服务上线，DMS 进入 ONLINE，UIM 解析出两个空槽。该轮未插入 SIM，未验证入网、通话或数据会话。[批 14 实测](../progress/2026-11-27-batch14-results.md#6-b5r46flipwd25-mpss-node-0-与双槽-uim-验收p13)
- 已核对 K90 的 PCIe/MHI 实现连接 WCN7850 Wi-Fi 功能。MPSS 的工作线程只把 GLINK 的 `IPCRTR` 通道交给 QRTR。在 `s2q` 记录中可见另外三个 MPSS GLINK 通道，未见 sahara。[PCIe/MHI 源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/mhi/mhi_pcie.c)、[MPSS GLINK 源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)

## 3. 原版 CommCenter 选择的接口

- 直接读取两份 23G90 作业 plist，确认两者使用同一 CommCenter 程序和 `_wireless` 用户。蜂窝版通过 `_LimitLoadToDeviceTree=baseband` 选中，非蜂窝版使用 `_LimitLoadFromDeviceTree=baseband`。项目的 `bb=1` 诊断配置在启动首个用户进程前发布节点和所需服务。[作业打包源码](../../hackios-xnu-userland/userland/mkjobs.py)、[基带服务发布](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)
- 恢复轮的实载摘要以 `81b50553` 开头。与该载荷匹配的本地发布辅助盘中，`--rest` 生成的 launchd 缓存与两份作业 plist 一致，保留蜂窝版与非蜂窝版相反的 `baseband` 设备树条件。该轮启动参数省略 `bb`，按作业条件选择非蜂窝版。同次开机确认了独立侧的主 USIM 状态，原版 SIM 状态回调和接管入口仍未观察到。[恢复轮设置复核](#31-设置中的蜂窝网络入口) · [作业缓存来源](../../hackios-xnu-userland/userland/mkjobs.py)
- MobileGestalt 报告 `HasBaseband` 后，原版 `libTelephonyUtil` 按机型表解析 V57，得到射频枚举 18、厂商 1。23G90 的 `BasebandTransport::create` 为该厂商选择 `BasebandTransportMAV`，V57 的冷启动经 `BootControllerLegacy` 调用 BBUpdater。ABM 和 BBUpdater 均导入 `TelephonyBasebandPCITransportCreate`。[V57 射频枚举](2026-11-30-ro-bbupdater-outer-loop.md#31-电台枚举的来源2026-12-02-补-e) · [基带管理接口](2026-11-29-baseband-commcenter.md)
- 原版冷启动先通过 `pbl` 读 BHI 寄存器并提交镜像。实际 MAV25 进入 SBL（`execenv=1`）后，原版 MHI provider 才在通道 2 和 3 发布 `sahara`。`BBUpdater` 打开通道后先读，最多等待 40,000 ms。收到设备端 Hello 后才开始第二阶段。[MHI 通道建立](2026-11-30-ro-baseband-pci-kernel.md#5-sahara-通道建立已确认) · [BBUpdater 接收调用](2026-11-30-ro-baseband-sahara.md)
- K90 基带桥已实现 Sahara 设备端：通道打开即复位状态机并排队 Hello，主机首次投递读取得 Hello；`bb_host_write()` 的 BBB_SAHARA 分支按命令推进，设备帧经 `bb_push()` 进通道读队列。最小路径为单段 4096 字节（ReadData id21），未知命令失败闭合。宿主检查（C11／C++17，ASan/UBSan）与隔离 ARM64 整核链接通过，内核 SHA256 `78f5a6b7…`，较链接基线增量 16584 字节。单段 End 是否被 BBUpdater 接受、sahara 提前发布是否导致提前打开为两个真机未证项，回退设计按实际镜像长度分段请求。[Sahara 设备端头](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_sahara.h) · [实现与验证记录](../../out/cellular-ui-review.RnLLd9/impl-verify/VERIFICATION.md)

### 3.1 设置中的蜂窝网络入口

- `modemfinal1` 和 `simboot1` 的 `manifest.json` 均记录 `modem=3`，省略了 `bb`。内核启动 K90 的 MPSS 和独立 QMI 路径。`simboot1` 已读到插卡状态，设置仍缺少「蜂窝网络」入口。[内核初始化](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- 23G90 的原版 Preferences 在 `0x10006f2c8` 查询 MobileGestalt 的 `cellular-data` 能力。`libMobileGestalt` 在 `0x1b22c79b4` 将该查询转给 `HasBaseband`，后者在 `0x1b22b2ffc` 按设备树节点名 `baseband` 查找。`bb=1` 在 launchd 启动前发布该节点，launchd 随即选择蜂窝版 CommCenter。[MobileGestalt 设备树判据](2026-11-29-baseband-commcenter.md#26-设备树-baseband-节点)、[基带服务发布](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)
- `s2q` 使用 `modem=3 bb=1`。内核日志确认 22 个 IOKit 服务和 `/baseband` 节点均已发布，`run/png/shot-00466.png` 同屏显示「蜂窝网络」入口和「蜂窝网络问题」通知。日常 SIM 与入网诊断继续使用 `modem=3`，由独立 QMI 路径读取状态。[批 29 记录](../progress/2026-11-29-batch29-results.md#126-基带)
- 12 月 4 日复用独立配置的同一次开机进入原版设置，主列表仍无「蜂窝网络」入口。同轮 NAS 后续收到 5G 注册通知。原版接管仍待验收。[同开机设置与 NAS 记录](#94-12-月-4-日的实体卡与注册读数)
- 12 月 5 日，恢复轮实载 `81b50553…` 的同一次开机已只读确认主 GW 选中目标 USIM，PIN1 剩余 3 次。目视确认原版「设置」标题和首页。可见的连接分组依次为飞行模式、Wi-Fi、蓝牙，下一项为电池，连接分组内未见「蜂窝网络」。观察期间未出现 SIM PIN 提示，未输入凭据，随后目视确认已返回桌面。原生 PIN 输入路径仍待确认。[恢复轮卡状态](#97-dms-上线后的-uim-重查)
- 原版 PIN 界面首项待验是同一次开机中，23G90 的 `getSIMStatus:completion:` 经 `SubscriberSimInterface` 为已确认的实体 USIM 返回 `PINLocked`。这一步只读，无需输入 PIN。K90 独立模式的 USIM 与 NAS 快照来自特权观察接口。[字符设备读回](#92-字符设备控制权限真机验收)

- 23G90 的 Settings 菜单先按 `cellular-data` 能力决定是否列出「蜂窝网络」。正常的 SIM PIN 路径从这项进入，双卡时先选择订阅。`SettingsCellular` 引用 `SIMPasscodeTelephonySettings`，后者只纳入未被 `isSimHidden` 隐藏、且 `shouldAllowSimLockFor:` 允许的原版订阅上下文。能力缺失时，这条 Settings 菜单路径在首页即中断。[Apple 的 SIM 卡 PIN 码入口](https://support.apple.com/zh-cn/118228)
- SIM PIN 页的 `TPSSIMPasscodeListController` 显示时读取 `TPSSubscriberTelephonyController` 的 SIM 状态。该控制器初始化时经 `CoreTelephonyClient.getSIMStatus:error:` 查询对应订阅。页面原状态为空时，收到 `kCTSIMSupportSIMStatusPINLocked` 才调用 `presentSIMPasscodeAlert`，由 `CoreTelephonyClient.promptForSIMUnlock:completion:` 向 CommCenter 发起单独的显示请求。CommCenter 的处理器按订阅查找 `SubscriberUserAlertManagerInterface`，找不到时返回错误。
- 系统远程提醒的 `TSSIMUnlockViewController` 属于 `SIMSetupUIService`。激活时先请求原版订阅列表，逐个跳过隐藏的订阅，再经 `getSIMStatus:error:` 读取可见订阅。服务按返回状态选择显示动作，目标订阅为 `PINLocked` 才进入该订阅的 PIN 输入界面。状态查询本身只返回 SIM 状态。
- 07:34 的只读快照已确认独立 QMI 路径上的目标 USIM 需要 PIN1。原版菜单入口之后，首个待确认的是 CommCenter 能提供同一实体卡的可见订阅上下文，并经 `SubscriberSimInterface` 返回 `PINLocked`。此前的 `selector 7` 发送修复仍按传输判据验收。[07:34 留机快照](#6-apn-与移动数据)

旧 `cellular-settings-diag` 步骤核对实际启动参数中的 `bb=1`、`device tree node /baseband made` 日志和设置首页截图。现行日常启动配置及验收见第 9.18 节。

## 4. 批 29 中两个启动过程的读数

| 环节 | `s2q` 留存日志与现行实现 |
|---|---|
| MPSS 启动 | 本机固件 PAS 返回 0，SMP2P READY，GLINK IPCRTR 上线 |
| 服务发布 | 基带桥发布 22/22 个 IOKit 服务，并同时发布了 `pbl` 与 `sahara` |
| 第一阶段 | 周期统计显示 `pbl` 累计打开 16 次，`images=16`。项目 `sendImage` 直接完成请求，镜像未交给 MPSS |
| 第二阶段 | `sahara` 累计打开 16 次，收发均为 0 B，QMUX 客户端为 0。统计中的 `reads=0` 是当次采样的待完成异步读数 |

`AnnibaleBaseband.cpp` 所有入队帧都发给 `qmux1` 或 `qmux2`。`s2q` 留存输出没有 BBUpdater 的 Hello 等待起止，40 秒上限来自对应系统二进制。`done = 0` 的阶段记录见批 29。[基带桥源码](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp)、[批 29 记录](../progress/2026-11-29-batch29-results.md#126-基带)

## 5. QMUX 服务归属修复

`s2q` 中 ADSP 节点 5 先公告 SSCTL（服务 `0x2b`，instance 20），随后 MPSS 节点 0 公告同一服务（instance 18）。旧查找优先选节点 0，但它离线或尚未公告时会返回 ADSP。QMUX 桥的查询现在只返回 MPSS 节点的服务，节点内仍选择最低 instance。宿主回归用生产 QRTR 注册表复现公告与撤销，旧实现会在只有 ADSP 时返回成功。[QRTR 查找源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_qrtr.c)、[宿主回归](../../hackios-xnu-kernel/tools/tests/test-qrtr-node5-publish.py)

modem worker 在 SSR 和正常退出路径中先关闭 GLINK IPCRTR，再撤销 MPSS 的 QRTR 公告并分离传输，随后向 QMUX 发送 `CTL Sync`。宿主回放复现了旧顺序下向已停止端点分配客户端的问题。修订后，撤销期间的 `Get Client ID` 返回 `INVALID_SERVICE_TYPE`，端点重新公告后可分配新的客户端 ID。真机的 SSR、正常退出和原版 QMUX 重连仍待验证。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)

K90 的 SMEM GLINK 为已运行的 MPSS 提供 `IPCRTR` 通道。原版须先成功创建 QMUX 客户端，由桥建立该客户端到 MPSS 节点 0 的映射，后续 QMI 消息才能转发。原版启动后的客户端建立及往返仍待真机验收。[MPSS GLINK](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c) · [QMUX 桥实现](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp)

23G90 原版的 `RouterIPCController::recover()` 要求控制器已持有 `RouterDelegate` 且处于 `kOffline`。恢复成功后，控制器进入 `kDisengaged`，随后由 `engage_sync()` 建立传输。

在当前正常启动路径中，尚未找到把已运行的 MPSS 会话交给原版 MAV 路由器的入口。

宿主回放生产 QRTR 和 QMUX 代码时，只有 MPSS 节点 0 公告 UIM（`0x0b`），桥才为 `Get Client ID` 分配客户端。无公告或仅有 ADSP 公告时返回 `INVALID_SERVICE_TYPE`。桥将 `GET_CARD_STATUS` 请求原样送至该端点，并原样回传匹配应答。已有 `bb=1` 真机留存仍未观察到原版启动建立 QMUX 客户端。CTL `0x0021` 在回放中返回成功，缺少服务版本列表。原版启动留存未见该请求，使用情况待确认。[QMUX 实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_qmux.h) · [CTL 消息定义](https://raw.githubusercontent.com/linux-mobile-broadband/libqmi/main/data/qmi-service-ctl.json)

宿主复现了普通诊断 `kern.annibale.modem_loc_status` 在 UIM 端点撤销或更换、以及 MPSS SSR 后仍显示旧卡状态。修订在这些失效路径恢复 `uim_card=255 uim_err=255`，之后的有效应答重新发布当前状态。同端点重复公告保留当前读数，签名探针读取的观察缓存独立。真机尚待核对端点失效后的诊断读回。[NAS 与 UIM 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py) · [签名观察接口](#92-字符设备控制权限真机验收)

## 6. APN 与移动数据

- 内核的独立 WDS 路径等待 NAS 注册，随后用 IPv4 标志启动数据会话。请求没有显式指定 APN。WDS 的 Start Network 返回成功和数据会话句柄后，内核才请求当前网络参数。匹配的成功响应须带四字节、非零的 IPv4 地址，内核才发布 `DATA_CONNECTED` 并调用 `annibale_ipa_configure_v4`。这只记录本地 IPv4 配置阶段，实际双向流量仍需单独验证。当前没有取得运行参数或指定 APN 生效的真机记录。[内核 WDS 请求](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc)、[WDS 响应与 IPA 配置](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)、[libqmi WDS 接口](https://freedesktop.org/software/libqmi/libqmi-glib/latest/qmi-wds.html)
- 宿主复现了 UIM 端点撤销或更换，以及当前端点从 `READY` 明确变为无卡后，旧 NAS 注册仍能触发 WDS Start，迟到的运行参数应答也能被采用。
- 内核 `f7ef97f6` 在上述条件出现后暂停独立 WDS Start 和参数请求。恢复须先收到当前 UIM 端点的匹配 `READY` 应答，再以之后提交并匹配的 MPSS NAS 应答确认注册。转换时撤销旧参数事务。仍由当前在线 WDS 端点持有的真实会话句柄继续用于 Stop。七项基带宿主检查及含 WLAN 的隔离 ARM64 整核链接通过，真机恢复与数据收发仍待验。[请求与重查路径](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc) · [宿主 WDS 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- 已发布本地 IPv4 时，宿主通过生产 QRTR 回调复现了 UIM 端点撤销后仍保留旧 IPv4 的问题。候选在端点撤销或当前 UIM 端点返回匹配的无卡应答时，撤销本地 IPv4 和 IPA 配置，轮询随后移除受控路由。两种宿主用例均确认原 WDS 端点仍可提交 Stop，迟到的运行参数应答无法恢复旧配置。真机数据会话及 DMA 停止待验。[WDS 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- 宿主复现了 WDS 恢复阶段的另一条时序。当前 MPSS NAS 端点发来的有效指示可以撤销在途恢复查询，旧逻辑留下已查询标志，后续轮询未重查，WDS 持续等待匹配应答。
- 修复在当前 MPSS 端点以有效指示撤销在途恢复查询时清除已查询标志。下一次既有轮询重发 NAS 查询，迟到的旧应答被丢弃，WDS 仍须收到新事务的匹配应答才能恢复。七项基带宿主检查及含 WLAN 的隔离 ARM64 整核链接通过。该构建用于后续真机恢复验收。[NAS 接收路径](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_nas.inc) · [WDS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- WDS 响应按 MPSS 节点、端口、事务号、消息号和结果匹配。等待超过 45 秒时记录一次。查询运行参数超时或收到不可用的 IPv4 参数后，可显式重查。参数不可用时仍保留会话句柄，可直接发出 Stop。启动或停止超时后仍等待原请求的响应或服务重置。Stop Network 成功后清除会话句柄和本地 IP 状态，SSR 清除待完成请求。[WDS 宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)、[SSR 宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)
- WDS 端点撤销或换到另一个端口后，内核清除旧句柄、待处理请求和本地 IPv4 配置，并撤销 `pdp_ip0` 的链路状态。同一端点重复公告会保留现有配置。新端点须重新 Start，旧会话在远端是否结束仍未知。宿主测试覆盖了迟到的旧应答；未验证跨线程的接口发布顺序。
- 独立驱动收到已选 WDS 端点的重复公告时，旧逻辑仍清除查询标志，轮询随即再发一次 `Get Runtime Settings`。修订保留原查询状态。宿主回放确认重复公告不增加请求，换端口和撤回后重用端口仍能开始新会话，旧应答被丢弃。候选内核 `0c7f64ca101c` 通过 K90 桌面启动和 Wi-Fi 检查；实体基带关闭，未在设备上触发 WDS 路径。
- `bb=1` 把 WDS 会话交给 CommCenter，独立驱动不再启动 WDS。基带桥的 AppleIPAppender 仍对方法返回不支持。`s2q` 和 `b5r46` 均已附着 `pdp_ip0`，所核日志没有运行参数配置行。[AppleIPAppender 源码](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)
- IPA/GSI 的事件轮询已调用 QMAP 收包入口。数据路径达到 `READY` 后才注册发送回调；`ipa_data` 默认关闭，显式选择后仍受 SMMU 归属与 GSI 资源预检限制。WAN 端点配置及 IPA-QMI 握手待实现，真机尚无双向收发记录。[IPA/GSI 入口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_data.inc)
- 23G90 的 `CommCenter` 链接 `ApplePDPHelper`，`libPCITransport` 的 PDP 监听器匹配 `AppleBasebandPCIPDPManagerBase`。项目的 Apple PDP 入口尚无传输配置实现，独立 WDS 只发送 IPv4 请求并保存匹配的会话句柄。实际 IPA 发送实现仍需在同一会话关联 IP 地址族、WDS 句柄、MUX 和帧格式。[PDP 管理器](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc) · [WDS 请求](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc)
- `ApplePDPHelperInterface::init` 在 `0x247c5abc4` 匹配 `AppleIPAppender`，打开类型为 `0` 的连接并注册 `IOGeneralInterest`。`probeVariant` 单独检查 PDP 管理器服务。原版表含 `AppleBasebandPCIMAVPDPManager`；PDP 管理器出现只满足变体选择条件。
- 原版派生实现的 `ipcInterfaceConfig`（`0x247c557d0`）按接口索引形成 `pdp_ip%u`。启用分支在 `0x247c55ad0` 等待对应接口出现，然后进入接口管理和参数生成。基类的 `ipcInterfaceConfig`（`0x247c5bd24`）仅维护进程内描述。验证真机数据面时需分别检查接口出现、原版 helper 返回，以及 IPA 收发；未获数据授权前只核对调用契约。
- `locked-autorefresh` 在实体基带关闭时观察到 `pdp_ip0` 挂载和 AppleIPAppender 的四个请求。原版 `ApplePDPHelper` 用 selector 4 设置休眠间隔（8 字节输入），用 selector 6 读取睡眠时间修正（8 字节输出），用 selector 9 重启休眠检查（无参数）。四个请求均返回不支持，未启动移动数据会话。
- selector 20 来自 23G90 的 `ApplePDPHelperInterface::registerFilterRuleCallBack`。`0x247c5ba8c` 传入 `0x14`，调用 `callAsyncScalarMethod` 注册过滤规则回调：两个输入标量，另带异步通知端口和回调引用。原版接管须验证回调注册、通知投递和关闭连接后的回收；目前未实现该方法。
- `pdp_ip0` 按每批接收开始时的 MUX ID 筛选 QMAP 数据帧。宿主回归用合法 IPv4/UDP 包核对发帧、解帧和混合 MUX 批次，测试止于内存中的发送回调和 `ifnet_input` 桩。该路径尚未接入 IPA/GSI 硬件。[QMAP 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-qmap.py)
- IPA 的 DPM 服务撤回后，旧实现保留在途 `Open Port` 事务。同端口重新上线时，迟到应答可被接收。修订在撤回时结束旧事务，QRTR 回调与等待线程用同一把锁读取请求状态。宿主回放确认重复公告保留在途事务，撤回后则只接收新事务的应答。IPA 数据面未在真机启用。[DPM 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-dpm.py)
- 独立 WDS 收到有效的 IPv4 参数后即调用 IPA 配置，受控路由由工作线程随后按请求安装。基线 `5c82a954` 的宿主回放中，发送回调为空时仍出现 `IFF_RUNNING`、媒体活动和 Link On。隔离候选保留 IPv4 配置设置 `IFF_UP` 的行为。媒体活动和 Link On 要求同时具备 IPv4 参数及发送回调，`IFF_RUNNING` 还要求管理态为 `IFF_UP`。九组宿主检查和 ARM64 整核链接通过。实际回调注册、AP EE、DMA 和双向收发仍待真机核对。[IPA 源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c) · [QMAP 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-qmap.py)
- `ipa_output` 在发送回调返回后立即释放 QMAP 缓冲，回调返回 `0` 只计为本地发送提交成功。异步 GSI 发送须在返回前复制到传输层持有的缓冲。停机须禁止新提交，等待旧回调退出，并确认 DMA 已完成或停止后再释放资源。RX 输入由传输层持有，须等整批解帧返回后才能复用，协议栈收到独立的 `mbuf`。[IPA 收发源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c)
- 等待 TX 回调退出、剥离 RX 状态头和管理 GSI 事件环归属已有隔离候选，验证范围限于宿主检查或整核候选。生产调用和设备上的 DMA 完成仍待确认。
- IPA 初始化按互连请求、SMMU 映射、PAS、GSI 和 DPM 顺序推进。预检中的 AP SID 归属与 AP EE 资源尚未确认，当前两项均为假，初始化在任何硬件写入前停止。[初始化入口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_data.inc) · [Linux IPA 驱动](https://github.com/torvalds/linux/blob/master/drivers/net/ipa/ipa_main.c)
- 两份留存的 K90 设备树在 `/soc/qcom,ipa@3e00000` 下均声明 AP 侧 `qcom,ee = <0>`，GSI 寄存器窗口基址为 `0x03e04000`，长度为 `0xfc000`。`ipa-irq` 对应 SPI `0x28f`（GIC INTID 687），`gsi-irq` 对应 SPI `0x1b0`（GIC INTID 464）。[Annibale 设备树](data/annibale.fdt) · [原厂分区合并设备树来源与 GIC 编号规则](annibale-hw-map.md)
- 两树的 IPA AP、WLAN 和 uC 上下文均引用 `apps_smmu`，StreamID 分别为 `0x4a0`、`0x4a1` 和 `0x4a2`。`qcom,mhi-event-ring-id-limits = <9 0xb>` 声明 MHI 事件环范围。[设备树反编译](data/annibale.dts.gz)
- 原厂 B 槽通过 sysfs 的 `of_node` 确认时钟控制器身份，`driver` 链接显示已绑定 RPMh 时钟驱动。该轮只读了 sysfs。
- 同轮按 `of_node` 确认 IPA AP、WLAN 和 uC 子设备。三者的 `iommu` 链接均指向设备树中的 `/soc/apps-smmu@15000000`，各属不同 IOMMU 组。`type` 读取默认域类型，三组均为 `dma`。活动 context bank 和 IOVA 映射仍待核对。采样后已软件恢复至空闲 loader。[IOMMU 提供者链接](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/iommu/iommu-sysfs.c#L93-L112)
- HackiOS 的 `ipa-ap-smr` 轮沿用正常 PCIe 启动时的 SMR 读取。该轮 AP 可见的 127 个 SMR 均可读，SID 为 15 位，未发现 SID `0x4a0` 的精确或掩码匹配。读数限于本次 PCIe 启动时的 AP 可见范围，IPA AP 域归属和 DMA 映射仍待验收。
- 在 A 槽空闲 loader 的一次内存图读回中，低端 Type 7（`EfiConventionalMemory`）描述符内有 11 处候选，避开了已核对的 47 个板级保留区、`lowdma` 和 loader 载荷保留区。其中至少一处可提供按 16 KiB 对齐的 64 KiB 槽。现有内存图输出只列至少 1 MiB 的描述符，动态保留区仍待核实。[内存图输出](../../hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc#L63) · [EFI 类型](../../hackios-xnu-kernel/xnuloader/efi.h)
- 现有 `lowdma` 供 PCIe WLAN、AudioReach、FastRPC 和基带路径使用。此前实测的 `lowdma` 位置与 loader 默认配置不同，并与这次输出中的 Type 7 区域重叠。IPA 的 64 KiB 候选已排除这两个窗口。[loader 分配规则](../../hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc) · [PAS 元数据缓冲](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c)
- 12 月 14 日 P23 离线对照发现，loader 只在 `pcie=7`～`10` 时为 `lowdma` 预留 128 MiB。`pcie=0 bt=0 modem=3` 下，`ipa_ensure_tz_hdr_pages()` 在 4 GiB 以下分配失败后改用不限地址的连续内存。基带设备树的元数据首地址为 `0x8cc16c000`，`PAS_INIT_IMAGE(modem_dtb, pas=38)` 返回 `-3145797`，`modem_state` 停在 `BOOTING`。
- 同一内核保留 `pcie=10`，只设 `pcie_power=0`。PCIe 根端口未上电或未开时钟，驱动跳过网卡启动。`lowdma` 内的元数据首地址为 `0xcf6f2000`，PAS 初始化成功，MPSS 在 700 ms 后报告 `READY`，基带进入 `QMI_READY`。后续应按低地址内存的实际使用者决定预留条件，并在提交元数据前检查整段地址范围。
- HackiOS 在 `ipa-ip0-combined` 冷启动后读到 CMD_DB 中存在 `IP0`，辅助数据长 8 字节。`ipa-ip0-qualification` 在独立冷启动中确认该条目属于 BCM，量化单位非零，120 MHz 可按该单位量化。两轮均在各自同一次开机内完成读回和健康检查。
- K90 设备树的 `qcom,ipa-hw-ver = <0x18>` 对应厂商枚举 `IPA_HW_v5_5`。[版本枚举](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/include/uapi/linux/msm_ipa.h#L1060)

`ipa-bcm-vcd` 轮在 HackiOS 只读核对了七个 IPA 互连 BCM 的 CMD_DB 辅助数据。该诊断未提交新的 IPA 互连投票，投票生效与数据收发仍待验收。

| BCM | `unit` | `width` | `vcd` |
| --- | --- | --- | --- |
| `SN3`、`SN0` | 530000 | 16 | 3 |
| `SH0`、`SH1` | 4800000 | 64 | 1 |
| `MC0` | 4800000 | 16 | 0 |
| `ACV` | 1 | 0 | 13 |
| `CN0` | 140000 | 4 | 5 |

`ACV` 的 `width=0` 投票按原厂 `PERF_MODE` 掩码生成。七个 BCM 的 VCD 分组和组尾 `COMMIT` 的验证限于宿主。

隔离的 SVS2 活动态候选依据现行 UFS 已有的 BCM 映射，要求 `MC0`、`SH0`、`SH1`、`SN0`、`CN0` 在提交前已有本地受管请求。`MC0` 增加峰值带宽，`SN0` 和 `SH0` 按数值票保活，`SH1` 和 `CN0` 使用掩码票。`SN3` 和 `ACV` 的 IPA 增量为零，只在已有本地请求时随批提交聚合票。[现行 UFS 映射](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ufshc_power.inc#L55) · [原厂 BCM 类型](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/interconnect/qcom/sun.c#L2567-L2730)

宿主回放覆盖一次触发提交五项或七项、每个 VCD 只在末命令设置 `COMMIT` 和等待位，以及撤销 IPA 后保留 UFS、MPSS 和相机请求。触发前失败保留原请求，触发后超时保留已提交的请求意图，等待后续完成。该候选只覆盖活动态。原厂在 WAKE 与 SLEEP 聚合值不同时分别提交两组请求，现行公共执行器没有这两组的保存和恢复流程。[原厂分组规则](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/interconnect/qcom/bcm-voter.c#L161-L200) · [电源状态切换](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/interconnect/qcom/bcm-voter.c#L367-L405)

`IP0` 由 APPS DRV2 的 RPMh 时钟驱动单独提交。K90 原厂设备树的 IPA `core_clk` 和 `aggre2_noc` 引用同一个 `RPMH_IPA_CLK`，后者在配置 QoS 时持有临时时钟引用。厂商另为 PCIe CRM HW0 定义同名 BCM。[K90 设备树](data/annibale.dts.gz) · [NoC QoS 引用](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/interconnect/qcom/icc-rpmh.c#L278-L353) · [PCIe CRM BCM](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/interconnect/qcom/sun.c#L2899-L2905)

Annibale UEFI 的 `ClockDxe` 和 `ICBDxe` 分别有两处和一处 PE 重定位引用 `IP0`。失败冷启动的 TCS0 保留七条命令，与内核的遗留 DDR 命令表逐条对应。正常冷启动采样时 TCS0 为空。留存缺少同次开机的命令地址匹配，未确认实际生效的 `IP0` 请求及其归属。[UEFI 构建来源](annibale-uefi-build.md) · [DRV2 冷启动读回](#95-mpss-服务公告与复位对照)

12 月 13 日的内核候选在互连投票完成后单独申请 `IP0`，使用活动态 BCM 请求，`X=0`，`Y` 为 `120000` 除以 CMD_DB 的 kHz 单位后取整。零值和超出 14 位的结果均阻止上电。[原厂时钟提交](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/clk/qcom/clk-rpmh.c#L288-L369) · [单位换算](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/clk/qcom/clk-rpmh.c#L947)

首次真机提交前仍须确认启动遗留的 DRV2 请求归属。供电验收须确认新请求完成，并在持有有效 IPA 时钟和互连引用时验证 AP EE 的 GSI 状态。[启动遗留 DRV2 请求识别](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_rpmh.c#L247)

`ipa-bcm-vcd` 轮记录到 MPSS 在 700 毫秒进入 `READY`，PCIe 链路已建立，MHI 和 ath12k 已启动。出现第二个 SpringBoard 后，健康检查于 14.6 秒停止本轮，停止前未观察到 Wi-Fi 扫描完成。软件恢复后读到 `product=xnuloader`、`result=idle`、`ramdisk-state=idle 0 0 0`。

诊断轮和撤回七次 BCM 只读查询的原验收载荷均记录到 `Placement` 接收超时，随后 `backboardd` 中止。原验收载荷对照在 13.9 秒停止，已软件恢复至空闲 loader。两轮均中断了蜂窝验收的留机观察。

第三轮 `p14-placement-trace` 在同次开机留机观察 99.5 秒，只有一个 SpringBoard，未复现超时或中止。`Placement` 复制回调耗时约 6 微秒，`backboardd` 在服务发布任务入队后 32.066 毫秒认可接近服务。Wi-Fi 扫描完成，`en0` 为 active、有 IPv4 地址，IPv4 默认路由走 `en0`。前两轮超时的原因仍待确认。

原厂 `ipam.ko` 与两份公开驱动表的 IPA 5.5 静态映射一致。[CodeLinaro 映射表](https://github.com/CodeLinaro-mirror/la_platform_vendor_opensource_dataipa/blob/LA.VENDOR.15.4.0.r1-15000-pakala.0/drivers/platform/msm/ipa/ipa_v3/ipa_utils.c#L5420-L5538) · [OnePlusOSS 映射表](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/ipa_utils.c#L5420-L5538)

| AP 方向 | IPA client | IPA 端点 | GSI 通道 | EE |
| --- | --- | --- | --- | --- |
| 普通发送 | `APPS_WAN_PROD` | 2 | 11 | 0 |
| 普通接收 | `APPS_WAN_CONS` | 24 | 1 | 0 |
| 聚合接收 | `APPS_WAN_COAL_CONS` | 23 | 4 | 0 |

- `ipa_get_ep_mapping()` 按硬件版本和 client 查端点。`ipa_gsi_setup_transfer_ring()` 从同一张表取 `ch_id`。[通道初始化](https://github.com/CodeLinaro-mirror/la_platform_vendor_opensource_dataipa/blob/LA.VENDOR.15.4.0.r1-15000-pakala.0/drivers/platform/msm/ipa/ipa_v3/ipa_dp.c#L6974-L6985)
- 厂商 rmnet 驱动按硬件 GRO 配置选择普通或聚合接收。V2 入口还读取运行时 ingress 类型，按其 checksum 配置选择 4 或 8 字节头，并从该配置取聚合限额。[接收路径选择](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/rmnet_ipa.c#L2022-L2090)
- 聚合端点有效时，普通接收可复用聚合接收的事件环。[事件环复用](https://github.com/CodeLinaro-mirror/la_platform_vendor_opensource_dataipa/blob/LA.VENDOR.15.4.0.r1-15000-pakala.0/drivers/platform/msm/ipa/ipa_v3/ipa_dp.c#L7081-L7094)
- 普通 WAN 事件环在运行时申请。调用方省略固定编号时，`gsi_alloc_evt_ring()` 从占用位图取第一个空位。新建 AP 所有的事件环可在已核实的 AP EE 容量与可用范围内动态分配。[GSI 事件环分配](https://github.com/CodeLinaro-mirror/la_platform_vendor_opensource_dataipa/blob/LA.VENDOR.15.4.0.r1-15000-pakala.0/drivers/platform/msm/gsi/gsi.c#L2251-L2265)
- 从 `OS3.0.303.0.WPKCNXM` OTA 分段提取的 `vendor_dlkm` 为 47,824,896 字节，SHA-256 `b958f4d977b78da9717bbb2efe8003569e062eedeb988ca6a5fe457c9d6cb1b7`，与 OTA 元数据一致。模块 `ipam.ko` 和 `gsim.ko` 位于该分区的 `lib/modules/`。[同版 OTA 来源](#9-插卡状态nas-解析与后续验收)
- `ipam.ko` 的 `ipa3_get_hw_type_index()` 将硬件值 `0x18` 映射至 `ipa3_ep_mapping` 的第 22 行（从 0 起计）。按 `ipa_clients_strings` 的 ELF 重定位读回三个 WAN client 的索引，再从各表项读取端点、通道和 EE，得到上表结果。
- 启用前须核实当前 AP EE 的容量、保留范围及资源归属，并确认实际生效的 RX 格式。验收须将 DMA 完成记录关联到本次分配的通道和事件环，核对中断来源与后续轮询。K90 设备树声明 `qcom,tx-poll`，厂商发送完成回调可由 IRQ 转入 NAPI 轮询。[发送完成回调](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/ipa_dp.c#L6484-L6510) · [IPA 启用前检查](#8-验证与剩余事项)
- 原厂 `debugfs/ipa/stats` 为 `0444`，读取端点有效位和 `tx_compl`、`wan_rx` 汇总计数。`con_clnt_bmap` 可核对接收端点 23 和 24。原厂代码用 32 位移位生成位图，端点 34 有效时也会置位 bit 2，发送端点 2 须另行确认。[IPA 统计回调](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/ipa_debugfs.c#L1520-L1545)
- 原厂 `gsi` IPC 日志记录 `gsi_alloc_evt_ring()` 分配的环编号。`debugfs/ipc_logging/gsi/log` 为 `0444`，读取现存记录会推进共享读游标。分配日志只记录分配时的编号，仍需直接关联当前通道及其绑定的环。[GSI 分配日志](https://github.com/CodeLinaro-mirror/la_platform_vendor_opensource_dataipa/blob/LA.VENDOR.15.4.0.r1-15000-pakala.0/drivers/platform/msm/gsi/gsi.c#L2251-L2269) · [IPC 日志入口](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/kernel/trace/ipc_logging_debug.c#L173-L185)
- 同版 `gsim.ko` 的 IEOB 处理使用组 0。普通 IEOB 跟踪事件记录中断位和掩码，缺少位图组号及通道号。MSI 跟踪事件缺少通道号。[GSI tracepoint](https://github.com/CodeLinaro-mirror/la_platform_vendor_opensource_dataipa/blob/LA.VENDOR.15.4.0.r1-15000-pakala.0/drivers/platform/msm/gsi/gsi_trace.h#L16-L45)
- 同版 `ipam.ko` 的 `ipa:ipa3_napi_rx_poll_num` 记录 client 和每轮处理的聚合包数，`ipa:ipa3_tx_done` 记录发送完成的 client。两者均缺少关联到 GSI 事件环的标识。取用这些事件的事后快照仍需其他记录才能确认完整绑定。[IPA tracepoint](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/ipa_trace.h#L158-L306)
- 启用 `pause-on-trace` 时，打开活动 `trace` 会暂停记录。`trace_pipe` 会消费记录，读取已有 `snapshot` 会保留活动流。本轮未读取原厂活动 trace。
- 原厂 B 槽只读复核时，`tracefs` 已挂载，`debugfs` 未挂载。GICv3 的 GSI 硬件中断 464 累计 272 次，IPA 硬件中断 687 累计 2 次。端点、通道及事件环的运行态绑定仍待核对。
- 同轮 `rmnet_ipa0` 的链路状态为 `unknown`，自然累计 RX 8 包、TX 11 包。该轮未运行流量测试，采样后已软件恢复到空闲 loader。
- 原厂在 IPA 初始化完成后注册 `rmnet_ipa0`。[接口注册](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/rmnet_ipa.c#L3530-L3555)
- 同版原厂 B 槽通过按类型过滤的 `RTM_GETLINK` 读到七个绑定至 `rmnet_ipa0` 的 RMNET 接口，MUX 为 `1`、`2`、`3` 和 `18–21`。七条记录的父接口共享本机格式位图 `0xbc000071`，均带默认上行聚合参数属性。此次只保留属性存在性，未采参数值。[RMNET 格式读取](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/datarmnet/core/rmnet_config.c#L503-L539)
- 位图启用了本机接收去聚合和 QMAP v5 coalesce，并设置了收发 v5 校验和、接收 DL marker v2、发送优先级与软件聚合位。位 26 和 27 分别对应省电通知和省电处理。同版模块的格式分支与厂商定义一致。此次未采集实际帧，MUX 的业务用途与 DPM Open 结果仍待核对。[厂商格式位](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/datarmnet/core/rmnet_private.h#L24-L41)
- 普通 MAP v5 校验和帧在基础头后带一个 4 字节扩展头。`pkt_len` 包含尾部填充，排除基础头和扩展头。HackiOS 接收修订保留基础帧，支持连续缓冲中仅带一个校验和扩展头的普通帧。未知类型、后续头或截断使解析停在当前帧。校验和由 BSD 验证。[原厂普通接收处理](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/datarmnet/core/rmnet_map_data.c#L1204-L1253)
- 宿主以完整的普通 v5 单包在 `3f5a8fd7` 复现未交付。该修订与 UIM 诊断修订合并后，通过九组宿主检查和 ARM64 整核链接。接收 coalesce 仍待接入。实际 IPA 接收 pipe 须与头长、校验和 offload、status、聚合参数及事件环关联，双向收发仍待真机验证。[QMAP 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-qmap.py)
- 同版 QMAP v5 普通单包发送的 `pkt_len` 只计 IP 数据，排除两段 4 字节头，末尾无填充。对已完成软件校验和的包，`csum_valid_required=0` 表示无需硬件计算，IP 包内的校验和原样保留。宿主用合成包核对了两种封装的长度和校验和。HackiOS 发送仍使用基础头，需由实际 IPA 发送实现确认同一会话的 TX 格式和 MUX 后才能选择 v5。[原厂封装与校验和](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/datarmnet/core/rmnet_map_data.c#L298-L568)
- 原厂 RMNET 采样后，软件恢复至空闲 A 槽 loader，确认常驻区为空，再用原模板启动 iOS。实载 `40e8eefb` 观察 91.86 秒，系统进程和 GPU 检查通过，基带为 `QMI_READY`，Wi-Fi `en0` 的 IPv4 地址和默认路由均正常。
- 07:34，原厂 RMNET 采样后的同一次 iOS 开机已运行 228.13 秒。签名探针只读一次缓存，主 GW 已选中目标 USIM，需验证 PIN1，剩余 3 次。NAS 最新通知为搜索（`reg=2`），`ready_interval=0`，MPSS 会话计数为 0。本轮 PIN 验证 0 次，探针清理后设备继续运行。
- RX 累计值确认该接口此前进入过接收回调，TX 在 IPA 接受提交后计数。[收发计数](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/rmnet_ipa.c#L1533-L1673)
- 同版原厂 B 槽使用一次性探针对 `rmnet_ipa0` 执行只读查询。`GET_EPID` 返回 1。`GET_EP_PAIR` 查询普通 WAN 的驱动映射表，返回 consumer pipe 2（AP 发送）和 producer pipe 24（AP 接收）。探针已清理，软件恢复后 A 槽 loader 的 `product` 为 `xnuloader`，`result` 为 `idle`，常驻区为空。[GET_EP_PAIR 实现](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/rmnet_ipa.c#L2781-L2799)
- 同版原厂 NICM 用这两项查询的返回值填入 DPM `0x0020` Open Port。ModemManager 按基带方向填写硬件端口字段，AP 发送 pipe 对应 DPM RX，AP 接收 pipe 对应 DPM TX。真机须在同次会话核对实际端口绑定与匹配的 Open Port 成功应答。接收分支和事件环仍待确认。[ModemManager DPM 实现](https://chromium.googlesource.com/chromiumos/third_party/modemmanager-next/+/c393a917c1095ec07b6da1d9e8460501059544c0/src/mm-port-qmi.c#1755)
- 三次 HackiOS 开机均收到 MPSS 节点 0 的 DPM（`0x2f`）公告，版本 1、实例 0。指定端点的 WDA 查询轮、默认范围查询轮和 WDS Start 被拒轮的 DPM 端口分别为 90、92 和 88。端口须按当前开机的公告选择。现有原厂留存缺少同次会话的 Open Port 请求及匹配成功应答，端口关闭后的归属也待核对。[QRTR 公告接收](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_qrtr.c)
- 原厂 B 槽在启动后 16.31–16.56 秒成功读取 `dmesg`。留存中仅有三条 netmgr RX buffer 配置提示，缺少 pipe、status、帧头、checksum 和聚合参数，实际 RX 格式仍待确认。
- 同版原厂模块的静态检查确认 IPA 状态头为 32 字节，并确认有聚合接收分支。现场仍须将实际生效的 RX 配置和事件环与 `rmnet_ipa0` 的接收 pipe 24 关联。
- 原厂 `debugfs/gsi/ev_dump`、`ch_dump` 和 `stats` 均为 `0220` 写专用。其他原厂入口的挂载和读取权限仍待核对。[GSI 文件注册](https://github.com/CodeLinaro-mirror/la_platform_vendor_opensource_dataipa/blob/LA.VENDOR.15.4.0.r1-15000-pakala.0/drivers/platform/msm/gsi/gsi_dbg.c#L722-L752)
- 厂商 `gsi_register_device()` 在硬件 `enabled` 为假时仍可完成注册。[GSI 注册](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/gsi/gsi.c#L1738-L1764)
- 已验证的只读入口仍缺当前 AP EE 启用状态及通道与事件环的关联。`gsi_status_enabled()` 直接读取硬件。验收仍需把同次启动的 AP EE、实际通道和对应事件环关联到完成通知。[GSI 状态读取](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/gsi/gsi.c#L3200-L3213)
- 独立 `modem=3`、`bb` 未启用时，内核缓存 WDS 返回的 IPv4 参数并更新 MTU 和链路标志，尚未给 `pdp_ip0` 安装 BSD 地址或路由。`SIOCSIFADDR` 回调只更新接口标志，`ANNIBALE_MODEM_IOC_DATA_CALL` 只控制 WDS 请求。[WDS 参数处理](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c#L374) · [接口回调](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c#L325) · [数据呼叫 ioctl](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- 用户态蜂窝状态注入读取内核状态，现有 DHCP 示例配置 `en0`。所查生产入口尚无负责安装和撤销 `pdp_ip0` 地址及路由的调用方。[蜂窝状态读取](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/blob/ba09261/userland/src/inject/inject_cellular.inc#L35) · [DHCP 示例](../../hackios-xnu-userland/userland/jobs/rc.jobs.net#L5)
- 受控 IPv4 生命周期终版候选已通过宿主检查。接口作用域路由只覆盖指定目的地址的 `/32`，归属以实际安装的 `pdp_ip0` 地址对象为准，源地址选择优先使用常规 IPv4 地址。测试路由限独立模式下获专门授权的控制面使用，默认路由及全局 DNS 仍由常规网络配置管理。
- 宿主检查覆盖 Stop、WDS 端点丢失和 MPSS SSR 后撤销该会话创建的对象，也覆盖参数变化和会话失效后拒绝迟到配置。真机仍须核对实际新增和撤销的蜂窝侧路由及受控对端双向收发。
- 数据路径可用、同一 MPSS 会话内确认 USIM `READY` 和 NAS 已注册，并取得移动数据业务授权后，再验收 WDS Start、当前网络参数、双向收发及 Stop 清理。双向流量须用 `pdp_ip0` 的接口捕获与受控对端记录核对同一测试流的请求和应答。接口计数和目的地址的路由查询只作旁证。[同会话注册判据](#9-插卡状态nas-解析与后续验收)
- 手动 WDS 候选冷启动后，首份 UIM 卡状态显示唯一实体 USIM 所在槽有效且空闲。主、辅 GW 均未分配，应用为 `DETECTED`，PIN 未知。NAS 报告 `reg=2`，仍在搜索。该轮在 GW 绑定之前停止业务验收，未提交 PIN，也未发送 WDS Start 或 Stop。
- 该 WDS 候选的较早试验未见目标 QRTR 公告，且在 DMS 阶段前中断。后续 MPSS 诊断轮保留了目标公告和 DMS 记录，较早轮次的中断原因仍未知。[MPSS 实测](#95-mpss-服务公告与复位对照)
- 同模板后续轮已在同一 USIM `READY` 区间内注册到 5G。进入 WDS 验收前，当前 NAS 端点报告退出注册，四分钟观察窗口内未重新注册。该轮未发送 WDS Start 或 Stop。[注册与退网记录](#95-mpss-服务公告与复位对照)
- 此前标准 IPv4 候选的 `modem=0` 真机回归确认 Wi-Fi 关联、DHCP 配置与已有记录、`en0` 的 IPv4 地址及默认路由。该轮未留存 DHCP ACK 或租期字段。
- 同一标准候选的实体 SIM 轮在主 USIM 的 `READY` 区间 18 内收到当前 NAS 端口 79 的事务 6 匹配应答，`reg=1`。Start ioctl 返回 0，节点 0、端口 96 的 WDS 对事务 1、消息 `0x0020` 返回错误 70（`INVALID_OPERATION`），未取得会话句柄或 IPv4 参数。
- Stop ioctl 返回 0，撤回本地请求。当前没有会话句柄，该次未发送 `0x0021`。设备随后重启，已软件恢复到空闲 loader。Start 被拒绝前缺少的条件仍待核对。
- 错误 70 的现场留存缺少可选失败原因。被动解析候选只对既有、匹配的 Start 失败应答记录可选 TLV `0x10` 和 `0x11`。字段合法时记录原因码或详细原因类型与值，缺失或格式错误时记录对应分类。宿主检查及 ARM64 构建通过，解析候选尚未上机。[WDS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- 宿主回放生产 WDS 接收路径，复现了外层含尾随字节的应答推进 Start 或 Stop 事务。修复在诊断和生产处理之前统一校验帧长，要求实际长度等于 QMI 头部与声明的 TLV 长度之和。10 组相关宿主检查及 ARM64 整核链接通过，真机冷启动的有效 WDS 只读应答见 §9.9。[WDS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- 宿主回放复现了两处状态误更新。运行参数应答同时报告成功和非零错误时，旧代码仍能发布 IPv4。Stop 应答含互相冲突的 `Result` 时，旧代码提前丢弃会话句柄。修订后，当前 WDS 端点的匹配应答须包含唯一、完整且自洽的 `Result`。匹配的成功运行参数应答通过 IPv4 解析后才发布地址。当前端点仍持有会话时，无效或缺失的 Stop 应答保留事务和句柄，收到匹配的完整成功应答后才清除句柄。
- 本次 `Result` 修订通过十组宿主测试及隔离 ARM64 整核链接。现场 WDS Start 错误 70 的具体原因、蜂窝侧 IPv4 发布与实际收发，以及 Stop 真机清理仍待验收。[WDS 接收实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc) · [WDS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- 宿主回放中，手动 WDS Start 收到匹配的拒绝应答后，同一端点重复公告曾触发重发。修订后须重新显式请求。宿主覆盖在途重复 Start、Stop、同地址端点重用后的迟到应答和自动模式。与 VOICE 候选合并后，七组基带宿主检查及隔离 ARM64 整核链接通过。真机重发与错误 70 的原因仍待验证。[WDS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- 终版候选另用 `modem=0` 通过真机 Wi-Fi 回归。configd 读到 DHCP 配置和已有 DHCP 记录，`en0` 为主 IPv4 接口，链路可用且持有 IPv4 地址，IPv4 默认路由走 `en0`。设备保持在健康的 iOS 桌面。
- 较早候选只在注册后发出 WDS 只读查询，当轮未满足触发条件。双阶段诊断候选的载荷模板 SHA-256 前缀为 `d928fcb0`。该轮 DMS 从 `5` 切到 `0`，主、辅 GW 未分配，NAS 为 `reg=2`，记录为 `ready=0`。
- 双阶段候选收到注册前的两条匹配应答，均来自 WDS 节点 0、端口 95。消息 `0x00b0` 的事务 1 成功，错误码为 0。四字节枚举超出当前可解码的 `0..3`，记录为 `unknown`。消息 `0x0049` 的事务 2 成功，错误码为 0，仅记录 `present`，索引未留存。
- 该轮未达到注册后查询的触发条件，未发送 PIN、WDS Start 或 Bind，设备保持在健康的 iOS 桌面。WDS Start 返回错误 70 的原因仍待确认。

同版原厂 `libdsutils` 查询 `rmnet_ipa0`，得到 Embedded 端点类型 4、接口号 1。

| 请求 | 匹配应答 |
|---|---|
| 指定 Embedded 4/1 的 `0x0021` | 节点 0、端口 101 的事务 1 返回错误 48（`INVALID_ARGUMENT`）。链路协议、UL 和 DL 聚合字段均缺失。 |
| 复测 `0x001f` 查询 `0x0021` 的字段支持 | 节点 0、端口 97 的事务 1 返回错误 71。未取得有效掩码，字段支持情况仍未知。 |
| 复测不指定端点的 `0x0021` | 同一 WDA 端点的事务 2 返回错误 48，链路协议、UL 和 DL 聚合字段均缺失。 |

- 这两轮 WDS 注册前的 `0x00b0` 均记录 `dont-care`，`0x0049` 均记录 `present`。
- 指定端点轮同次开机提交一次 PIN，结果为 `accepted`。18 秒内 USB 枚举变化，设备复位，未留存注册后应答。已软件恢复至空闲 loader。默认范围轮结束后设备保持在健康的 iOS 桌面。
- WDA 格式字段及 DPM 端口状态仍待分别确认。WDS Start 返回错误 70 的原因仍未知。
- 使用 `modem_uim_config=3` 检查临时 WDS Bind 时，从原厂 B 槽的 `LOADED`、`HOME NR` 状态返回 HackiOS，主、辅 GW 仍未分配，NAS 保持 `reg=2`。该轮未提交 PIN，临时 Bind 及对应的恢复步骤均未触发。设备保持在健康的 iOS 桌面。
- 后续模式 3 轮在 PIN 验证前完成临时 WDS Bind 和显式回写。主 GW 指向槽 0、应用 0 的唯一 USIM，要求验证 PIN 且报告 `not-busy`。DMS 从 `5` 切到 `0`。
- WDS 节点 0、端口 99 的事务 1 至 8 均收到匹配的成功应答。目标客户端先读到 `DONT_CARE`，经 `0x00af` Bind 后用 `0x00b0` 读回 `PRIMARY`，显式回写后读回 `DONT_CARE`。独立对照客户端的三次读数均为 `DONT_CARE`。
- 该轮未提交 PIN 或发送 WDS Start，设备保持在健康的 iOS 桌面。业务轮须先确认实际数据端口就绪，并在同一 MPSS 会话的 `READY` 区间收到匹配的 NAS `reg=1` 应答。同一临时 WDS 客户端须收到订阅绑定及 `0x00a2` Bind Mux Data Port 的匹配成功应答，再发 Start 并核对匹配应答。Bind Mux Data Port 使用实际端点和 MUX ID。[ModemManager WDS 客户端](https://chromium.googlesource.com/chromiumos/third_party/modemmanager-next/+/c393a917c1095ec07b6da1d9e8460501059544c0/src/mm-bearer-qmi.c#2084)
- 提交版内核 `7a93bda2` 在 DMS 进入 ONLINE 后取得 WDS 注册前应答。节点 0、端口 97 的 `0x00b0` 事务 1 返回 `dont-care`，`0x0049` 事务 2 返回 `present`，错误码均为 0。
- 同次开机提交一次 PIN，结果为 `accepted`。提交后 11.81 秒的首次读回已无法观测原启动会话，未取得匹配的 NAS 注册应答或 WDS 注册后应答。重新枚举后、软件恢复前，loader 为 `idle`，启动菜单为 `active`。本轮未取得 PON 或 panic 记录，原会话结束的时刻和原因仍未知。设备已软件恢复至空闲 loader。
- 同一内核的即时采样候选冷启动后，主、辅 GW 均未分配。该轮未提交 PIN，未进入 PIN 后即时采样，设备保持在健康的 iOS 桌面。
- 在该健康开机中，对既有 `/private/var/db/panic.log` 只取元数据。文件为 262,057 字节，修改时间为 2026-11-10 09:40:46 +0800，早于 12 月 4 日的复位，无法关联到该次复位。读取前后开机会话连续，临时探针已清理。
- 首次 SSR 阶段候选同次开机在 `READY` 区间 18 通过 NAS 事务 6 确认 `reg=1`，其后序号 28 报告 LTE、`reg=2`。当轮留存段未能确定两条只读查询是否已发出。
- 宿主复现了注册窗口短于轮询间隔时丢失 WDS 注册后查询。诊断发送现于收到匹配的 NAS `reg=1` 应答后立即执行。[WDS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- 真机在 `READY` 区间 18 收到 NAS 端口 81 的事务 6 匹配应答，报告 5G、`reg=1`。紧接着发出 WDS 节点 0、端口 98 的 `0x00b0` 事务 3 和 `0x0049` 事务 4，两笔匹配应答均成功，分别为 `dont-care` 和 `present`，与本轮注册前的分类一致。
- 设备保持在健康的 iOS 桌面，采集窗口内未见 SSR 或 FATAL。前一轮早期 FATAL 的触发源仍未知，SSR 阶段候选的 FATAL 后恢复仍待真机验收。WDS Start 和数据收发仍按本节验收条件执行。
- 早期 IPA/GSI 候选 `b875c77f…` 在宿主验证了接收环和 DPM `0x2f` 客户端，20 项回归及 ARM64 链接通过。预检停在 `IPA_STOP_SMMU_SID`。当前初始化时序及真机范围见 [§6.1](#61-12-月-13-日复核-wds-start-与-ipa-初始化)。[早期验证记录](../../out/p13-ipa-gsi-transport.al3hLxyA/RESULTS.md)
- IPA/GSI 第二里程碑（基线 `760a2e41`）已实现发送 TRE 提交、端点 init 寄存器机制与 AP SID SMMU 映射就绪三层；宿主 24/24、隔离 ARM64 链接通过（内核 `4de570d7…`，21374808 字节）。[第二里程碑验证](../../out/p13-ipa-endpoint-tx.b00a155f/RESULTS.md)
- 发送 TRE 提交路径（`annibale_ipa_tx.inc`）：QMAP 帧复制进传输层持有的 DMA 缓冲，post data TRE（EOT|EOB，re_type=XFER）＋doorbell，完成按 xfer_ptr 槽回收，停机禁止新提交并返回在途 DMA 数；共享事件环经 `ipa_gsi_evt_poll` 按 chid 分派 TX 完成回收与 RX 交付。
- IPA 端点 init 寄存器机制层（`annibale_ipa_ep.inc`）：IPA_HW_v5_5 端点偏移 base `0x1000` stride `0x80`，CTRL/MODE/HDR/HDR_METADATA/AGGR 字段打包，`ipa_ep_apply` configure-then-enable；配置值由调用方经 ops 注入，WAN `hdr_len` 8/4 取决于协商 DL checksum 长度，不硬编码。
- AP SID `0x4a0` SMMU 映射就绪层（`annibale_ipa_smmu.inc` `ipa_smmu_map_sid`）：ops 注入路由锁＋bank_retained＋rd/wr，锁内写 SMR/S2CR/CBAR/CBA2R、跳过相机保留 bank；`annibale_ipa_smmu_set_ops` 为 apps_smmu 候选集成入口。
- 内核 `617b9de9` 已接入 apps_smmu 路由锁及相机保留 bank 查询。IPA AP 域及 GSI 资源的真机归属仍待确认。loader 回收检查见 [§8](#8-验证与剩余事项)。
- 同版 `ipam.ko` 的 `get_ipa_dts_configuration` 读取 `ipa-base` 和 `qcom,ipa-cfg-offset`。`ipa3_pre_init` 在启用 IPA 时钟后，用两者之和映射寄存器。两份原厂设备树都给出 `0x03e00000 + 0x140000 = 0x03f40000`，映射长度为 `0x84000`。GSI 单独使用 `0x03e04000`。[设备树](data/annibale.dts.gz)
- `ipahal_reg_objs` 的 `0x18` 行给出 `IPA_VERSION` 偏移 `0x44`。端点寄存器步长为 `0x80`。XNU 在放开端点前写入 `HDR_EXT`（`0x1014 + 0x80 × n`）。宿主回放核对了普通 WAN 下行的包长、填充和高位字段。实际收发格式仍须按协商结果配置，真机访问 IPA 寄存器前仍须确认供电、时钟和访问权限。[厂商寄存器表](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/ipahal/ipahal_reg.c#L5117-L5122) · [宿主回放](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-ep.py)
- 预检要求存在已启用的 WAN TX/RX 配置，缺项时不提交电源。DPM Open 成功后还须完成端点配置，才能公布 `READY` 或注册发送回调。宿主回放覆盖两个门槛及失败状态保留；ARM64 整核链接成功，尚未开启真机数据面。[就绪顺序](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_bringup.inc)
- DPM Open Port 应答须包含完整的 TLV 序列及唯一、自洽的 Operation Result。旧解析器在首个结果正确时接受重复或截断的后续字段。宿主回放确认修订后待处理事务仍可接收后续合法应答。ARM64 整核构建成功，未向真机发送请求。[DPM 宿主回放](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-dpm.py)
- DPM 客户端只接受 MPSS 节点 0 的服务公告。宿主回放先公告其他节点的同名服务，再验证 MPSS 可正常建立请求。服务撤回并重用端口后，旧事务应答不能完成新请求；重复公告仍保留进行中的事务。[DPM 宿主回放](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-dpm.py)
- 原厂 `ipam.ko` 的 `ipa3_qmi_service_init_worker` 注册 QRTR QMI 服务 `0x31`（版本 1、AP 实例 1），查找同服务的 modem 实例 2；`ipa3_q6_clnt_svc_arrive` 使用该客户端发送 `INIT_MODEM_DRIVER`（`0x0021`）。[原厂运行日志](#910-12-月-5-日离线恢复)也记录了该请求和应答。当前 DPM 客户端处理的是独立的 `0x2f` 服务；尚缺同一会话内的 DPM Open 成功记录。
- 原厂 `INIT_MODEM_DRIVER` 请求包含 IPA 共享内存中的路由表、过滤表偏移和调制解调器内存范围。AP 处理 modem 的通知注册；收到初始化成功应答并完成通知注册后，再发 `MASTER_DRIVER_INIT_COMPLETE`。这些步骤不能从 DPM 服务公告得出。实现前需核对 K90 的 IPA 内存布局、保留区大小和通知顺序。[原厂请求与应答处理](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/ipa_qmi_service.c#L595-L799)
- 同版公开驱动的 `ipa_5_5_mem_part` 将普通 IPv4／IPv6 路由表放在 `0x1528`／`0x1668`，过滤表放在 `0x1308`／`0x1408`，modem 区为 `0x3938 + 0xd48` 字节。发给 modem 的这些偏移还要加上硬件保留区的字节数。[IPA 5.5 分区表](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/ipa_utils.c#L6698-L6795)
- IPA 5.5 的 `IPA_SHARED_MEM_SIZE` 在寄存器基址 `+0x5c`，高 16 位给出保留区，低 16 位给出总大小，单位都是 8 字节。K90 当前引导环境尚未读到这两个值；在确认时钟和访问权限后再验证可用 SRAM 能容纳到 `0x4fd8` 的分区。[寄存器表](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/ipahal/ipahal_reg.c#L4938-L4940)
- 早期初始化在 modem 工作线程启动前同步等待 DPM，无法处理当次启动的应答。现行候选见 [§6.1](#61-12-月-13-日复核-wds-start-与-ipa-初始化)。[GSI EE 清单](../../out/p13-ipa-endpoint-tx.b00a155f/gsi-ee-checklist.md)
- 聚合字节数和包数超过 6 位字段时，旧实现只保留低位。例如字节数 `64` 写成 `0`，包数 `65` 写成 `1`。打包时改为取上限 `63`，宿主回放通过。[聚合寄存器定义](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/ipa/ipa_v3/ipahal/ipahal_reg.c#L2470-L2507)
- SMMU 宿主回放复现三处问题：另一驱动可在写入前占用选中的槽，64 KiB 页布局仍写到 4 KiB 布局的 GR1 地址，CBAR 读回失败时新 SMR 已生效。修订后在共享锁内按页大小选址，保留已有配置，核对 context bank 后再发布 SMR。回放还覆盖 Gunyah 分配 VMID 后的读回及现有路由冲突。[SMMU 宿主回放](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-smmu.py)
- 整核构建 `f1f97c6b1357` 通过。设备预检仍未放行 SMMU 和 GSI，本轮未修改真机映射或启动移动数据。

### 6.1 12 月 13 日复核 WDS Start 与 IPA 初始化

12 月 12 日至 13 日的 K90 工作树已完成 DPM Open、WDA 格式协商和 Bind Mux Data Port 的成功应答验证。Start 仍未取得有效句柄。下面的结论只覆盖所列轮次，原始快照按 `docs/progress/evidence/k90auto/kernel-12377-<轮次>/run/` 定位。

| 轮次 | 直接观测 | 判断范围 |
|---|---|---|
| `p09e-final-check6` | `s012.log` 的 WDA GET 复读上下行聚合均为 5。CommCenter 首两帧 Start 含 `31 01 00 06`、`35 01 00 01` 和 `0x3e` | 请求选择 3GPP 档案 6。档案索引和数据端口的 mux ID 分别由不同请求指定。 |
| `p09t-baseline-bb0` | `s014.log` 先报 `reg=2`，随后两次 `reg=1 rat=5G`。WDS 事务 1 至 4 均返回 70，`call_end` 和 `verbose` 缺失 | 关闭桥后仍能复现。该快照未给出每次发送时的 PS 附着值，注册行数无法判定驻网时长。 |
| `p09z-final-check29` | `s014.log` 第 6168 行 `registration 1, CS 2, PS 1, radio 12`，第 6177 行发出首个 Start，事务 3，第 6201 行错误 70、句柄 0 | 桥已收到注册和分组域附着指示。仍须关联 WDS 客户端所选订阅和数据端口。 |
| `p09x-final-check27`、`p09y-final-check28`、`p09z-final-check29` | 三份 `s014.log` 都先收到 `0x27` 返回的类型 0、索引 6。`0x2a` 原始列表有 8 项；再次创建后返回索引 7，复查列表增至 9 项。修改档案 1 后 `apn_cmnet=1` | 当轮档案发生变化。`p09z` 的 `modemst1/2` 写入走 RMTFS 内存副本，UFS 保持只读。跨启动持久化未验证。 |

历史基线：顶层 `2cb3adb` 于 12 月 3 日加入独立 WDS 成功后取参数的代码说明，原文注明缺少真机运行参数。`51f5717` 于 12 月 4 日记下手动 Start 返回 70。内核 `7b818f0a` 的验证范围是宿主回归和 MPSS 服务枚举。现有记录不足以认定该提交引入回归。

[libqmi 的 WDS 定义](https://github.com/linux-mobile-broadband/libqmi/blob/main/data/qmi-service-wds.json)按消息和方向区分 TLV。旧桥和诊断程序的以下偏差影响排除结论：

- Start 请求的 IP Family、Technology Preference、3GPP Profile Index、Call Type 分别为 `0x19`、`0x30`、`0x31`、`0x35`，各占 1 字节。`0x10` 是首选 DNS 地址。Start 成功应答的 `0x01` 携带 32 位句柄。
- 旧桥用 mux 推导档案并写成 `0x01`。旧自测还把技术偏好写成四字节 `0x10`，宿主期望值沿用了相同编码。上述试验无法排除档案和技术偏好问题。仅含 `0x19` 的请求也曾失败，仍需检查共同前置条件。
- WDS `0x27` 创建档案，`0x28` 修改档案，`0x2a` 查询列表，`0x2b` 查询指定档案。旧自测把第一次创建标成列表查询，列表解析上限为 4，且用档案名查找 APN。判断创建结果应核对返回索引和完整列表，APN 需按索引读设置。

[NX789J `4e53ad2` 的独立测试](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/4e53ad2/patches/xnu-12377/added/bsd/dev/hakios_nx789j_modem.c#L12993-L13035)先等待 IPA `DATA_READY`、DPM 已打开和 WDA/WDS 在线，再检查网络。正常分支允许 PS 已附着或 NAS 已注册，另有 DMS 在线时的超时分支。[IPA 就绪条件](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/4e53ad2/patches/xnu-12377/added/bsd/dev/hakios_ipa_v55.c#L3058-L3108)包括基带确认初始化和 WAN 通道启动。

K90 的 `baseline-bb0` 和 `final-check29` 均未开启 `ipa_data`。四个接口已创建，实际发送还依赖 [IPA 预检与发送回调](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_data.inc)。IPA 初始化缺口会阻止双向收发；其与错误 70 的因果关系须在同一会话对照验证。

#### 同一错误码的两个来源

前述独立请求收到了基带的错误 70。旧桥另外维护 `wds_failed`：同一客户端首次 Bind 或 Start 失败后，后续 Start、Bind Mux 及 `0x0089` 在本地直接返回 `0x46`。直到 Stop 或客户端更换，基带都收不到这些重试。统计失败时须按客户端和事务号核对发送、基带应答及 `answered locally`，单看 CommCenter 错误数会多算基带拒绝次数。

- [QMUX 桥](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_qmux.h)保留 Start 原始字段。Bind 在独立缓冲区补足端点，按请求和应答匹配 mux。有效的同客户端重试继续转发；已有会话的重复 Start 被拒绝时保留原句柄。超出已支持接口范围的 mux 仍会在本地拒绝。
- [格式协商](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandWds.inc)用同一端口的不同事务号匹配 DPM、WDA GET、SET 和复查。迟到的首次 GET、重复 Result、截断 TLV、单向聚合和错误链路格式均不能通过复查。协商失败时向等待中的 Bind 返回本地 `INTERNAL`，释放队列。主机 WDA SET 的单独应答不再提前结束协商。
- [独立客户端](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc)默认只启动主 PDP。独立模式尚未实现按真实数据端口在同一客户端先绑定再启动的完整顺序，不能据此验证原版桥。

#### 初始化时序和本批实测

`annibale_ipa_init` 先注册接口。GLINK 打开后，modem 工作线程在 `annibale_qrtr_fresh()` 之后调用 `annibale_ipa_modem_step()`。DPM 等待公告和应答时把执行权交还工作线程。收发事件由同一线程处理；传输环槽位回收后立即失效，避免旧完成事件命中已复用的缓冲区。开始上电后若无法确认 DMA 已停，loader 保留内存。完整硬件停机仍待实现。

| 轮次及文件 | 读数 | 适用范围 |
|---|---|---|
| `p13-obs1-p13-nasobs/run/s016.log` | MPSS 节点 0 公告 IPA `0x31` 版本 1 实例 2、DPM `0x2f`、WDA `0x1a` 和 WDS `0x01`。NAS `single_active=0 default_data=0 active_mask=0x1`，DSD `subscription=1`。 | NAS 从 0、DSD 从 1 编号，两者均指向主订阅。`sim_ready=0`，无法确认 WDS 客户端绑定。 |
| 同轮 `run/dpa-probe.log` | `SMRs=127 SID_0x4a0 matches=0` | 仅覆盖 PCIe 启动缓存。未取样 GSI 或 IPA 寄存器。 |
| `p13-obs2-p13-native/run/s013.log`、`run/wifi-route.log` | 首次和留机复查均出现 `registration 1, CS 2, PS 1, radio 12`。中间回到搜索后重新注册。`modem_no_wds=1` 下 `0xa2`、`0xaf` 在桥内应答。 | 确认原版桥获得 5G 分组域附着，未验证 WDS 绑定和数据拨号。 |
| `p13-obs3-p13-clockobs/run/s014.log` | 第 238 行 `IP0 addr=0x5003c aux_len=8 vote_120mhz=3000`，第 402 至 437 行 DRV2 的 TCS0 至 TCS7 均为 `enable=0`。 | `0x5003c` 与已知的七项遗留 DDR 地址均不同。该次采样未见启用的槽；未提交时钟请求，无法据此确认时钟正在运行。 |

宿主回放覆盖[生产队列及迟到应答](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-mux.py)、[上电与等待顺序](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-bringup.py)、[接收](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-rx-poll.py)和[发送](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-tx.py)。三项真机前提仍未满足：AP SID 的 DMA 映射、GSI EE 的可用资源、WAN 端点配置。`sid_owned=0` 和 `ee_confirmed=0` 是软件预检值，实际硬件归属须另行核实。轮次和验收范围见[接手记录](../progress/2026-12-13-task9-start-handover.md#6-本批真机结果与下一步)。

现行 `ipa_data_preflight()` 将 `smmu_sid_owned` 和 `gsi_ee_confirmed` 固定为 `false`。`annibale_ipa_ep_set_ops()` 目前仅由宿主测试调用，真机也缺少注册 WAN 端点配置的调用方。单独开启 `ipa_data=1` 会在上电前退出。后续须先确认 AP SMMU 映射、GSI 资源归属与 DMA 停止条件，再按 IPA 握手阶段提供 WAN 端点配置。[IPA 生产路径](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_data.inc) · [端点宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-ep.py)

## 7. 语音和短信

12 月 13 日 `p13-obs3-p13-clockobs` 轮的 `run/s025.log` 第 15855、15878、15927 行记录原版桥收到并转发 VOICE `0x0020`，客户端 1、事务 3 的基带应答为 `err=0x0`。第 15882、15928 行记录同客户端的 `0x002e` 指示。`run/tour.json` 的命令为空，`run/commands.jsonl` 未记录拨号或触摸命令；用户确认该次拨号由本人在设备上发起，目标为 10086，呼叫未接通。末次截图为正在呼叫，`run/s027.log` 第 11178 行为 `registration 2, CS 2, PS 1, radio 8`。当前只确认 QMI 拨号请求被基带接受，尚未确认 CS 或 IMS 已进入可通话状态，也没有确认双向音频和结束状态。

同一轮的 NAS `0x004f` 信号查询在 `run/s027.log` 第 11222、11223、11227、11228、11286、11289 行发出，在第 11277、11278、11307、11308、11331、11332 行返回，响应均为 `err=0x0`。通知栏空信号格和拨号时短暂出现一格均来自用户观察。历史 `k36c` 轮的 CommCenter 日志曾记录只有数据域附着时报告零格。本轮留存没有信号值、呼叫状态字段，也没有将截图与对应的 NAS、VOICE 通知逐一对齐。一格信号的触发条件待确认。

`bb_radio_diag=1` 旁路记录原版桥收到的 NAS `0x004f` 成功应答和 VOICE `0x002e` 指示。前者列出 LTE、NR 的 RSRP 字段是否存在及读数，后者列出呼叫标识、状态、类型、方向和制式。每次开机最多打印 32 条信号记录和 64 条呼叫记录。诊断不发新请求，不记录电话号码或原始 TLV。呼叫结束原因暂未解码。[诊断实现](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandRadio.inc) · [宿主回放](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-mux.py)

本轮载荷使用 `modem_no_wds=1` 且没有 `ipa_data`，没有发起 WDS Start，也没有建立 IPA 数据通路。因此本轮的移动数据不可用已由测试参数确定，WDS 会话、运行参数、接口路由和双向流量仍待单独验收。

- `b5r46` 确认 MPSS 公告 VOICE 和 WMS。项目设备接口可提交拨号、接听、挂断及短信发送，内核记录来电状态与短信事件。仍缺真实 SIM 下的呼叫和短信验收。[批 14 实测](../progress/2026-11-27-batch14-results.md#6-b5r46flipwd25-mpss-node-0-与双槽-uim-验收p13)、[设备接口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- 拨号、接听和挂断只提交请求，响应记录 QMI Result。`call_state` 取所选 MPSS 端点发来的 All Call Status 指示。有多个呼叫时取第一个有效的未结束状态，全部结束后清零。[VOICE 状态与动作](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_voice.inc) · [libqmi VOICE 消息定义](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-voice.json)
- 宿主回放复现了旧 VOICE 接收路径处理多出一个尾随字节的 All Call Status 结束指示，导致 `call_state` 清零。修复后，接收路径要求 QMI 帧的实际长度与声明长度一致，长度吻合的结束指示仍清零。七项宿主回归和 ARM64 整核链接通过，真机时序仍待验证。[VOICE 接收分发](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c) · [VOICE/WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- 文本 `answer` 和 `hangup` 从有效的 All Call Status 指示取唯一未结束呼叫的 `CALL ID`。接听只接受 `INCOMING` 或 `WAITING`。宿主验证了离线时返回 `ENOTCONN`、无可用目标时返回 `ENOENT`，以及设备写入口返回发送错误 `EIO`。[文本与 ioctl 入口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_dev.inc)
- GLINK 无可用发送 intent 时，文本入口把 `EAGAIN` 转为 `EBUSY`。宿主回放应用 XNU 的部分写规则，确认两条命令均向调用方返回 `EBUSY`。显式 ioctl 保留 `EAGAIN`、调用方提供的 ID 和零值回退。[VOICE 命令实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_voice.inc) · [VOICE/WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- 宿主回放还核对了列表数量和长度、实际发送的 ID、并发呼叫时的拒绝，以及端点更换、撤销和 SSR 后清除旧目标。七项基带宿主检查及隔离 ARM64 整核链接通过。端点同址重用后，迟到的 All Call Status 指示缺少可区分的新旧标识。获准受控对端上的接听、挂断仍待真机验证。[VOICE/WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- WMS Raw Send 的发送 TLV 值长度覆盖一字节格式、两字节 PDU 长度和 PDU 本体。旧处理器会将未提交 Raw Send 的成功应答计入发送计数，宿主回归已复现该问题。[设备接口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- 现行发送计数只采信当前 WMS 端点对已成功提交的 Raw Send 所回的匹配事务。并发应答可乱序到达，每笔事务在收到成功或失败结果后只结束一次，只有成功增加计数。所选端点撤销、更换或发生 SSR 时清除待处理事务。真实对端交付须单独验收。[VOICE/WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- Raw Send 的匹配应答须在完整 TLV 序列中包含一份自洽的 Result，事务才结束。宿主复现了成功结果带非零错误、重复 Result 和截断附加字段的误完成。修复后，这些应答保留待处理事务，后续合法应答仍可完成。合法成功应答可以带消息 ID，发送计数只增一次。[Raw Send 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- 宿主回归运行旧处理器时，仅含 ETWS 的 WMS Event Report 增加了短信接收计数。修复后，宿主回归确认仅含 ETWS 的报告、3GPP 广播和畸形帧均不计入。[VOICE/WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- 现行代码要求消息来自当前在线 WMS 端点，且 QMI 帧长度与声明的 TLV 长度吻合。报告带有 transfer 时，只有结构有效的点对点 transfer 才计入。报告省略 transfer 时，须有有效的 MT 短信存储记录，存储类型为 UIM 或 NV。[WMS 接收处理](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_wms.inc) · [libqmi WMS 消息定义](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-wms.json)
- 宿主回放发现，旧代码在 `SET_EVENT_REPORT` 成功发出后即停止注册，基带拒绝或未应答时也会停在该状态。候选只采信当前 WMS 端点、当前事务、期限内的成功应答。遇到临时错误或应答超时可重试，每次选定端点后最多尝试三次。重复公告保留在途事务，更换端点和 SSR 会清除注册状态。宿主覆盖迟到应答以及与 Raw Send 并发。[注册实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_wms.inc) · [宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- 只更换 WMS 注册实现的冷启动收到节点 0 当前 WMS 端点对 `SET_EVENT_REPORT` 的匹配应答，`res=0 err=0`。主、辅 GW 均未分配。
- 首个 SpringBoard 启动 1.914 秒后记录 `Placement` 错误 `10004003`，随后 `backboardd` 与 SpringBoard 重启。健康检查于开机后 14.0 秒停止本轮，软件恢复为空闲 loader。Wi-Fi 活态检查未开始。现有记录无法确定 `Placement` 错误的触发源。
- 回退至已通过 Wi-Fi 活态检查的 GLINK 基线后，再次记录 `Placement` 错误 `10004003`，出现在首个 SpringBoard 启动后 1.711 秒。该轮主 GW 已选中槽 0 的 USIM，应用为 `PIN_REQUIRED`，辅 GW 未分配，NAS 保持搜索。健康检查于开机后 14.7 秒停止，Wi-Fi 活态检查未开始，软件恢复后 A 槽 loader 空闲且常驻区为空。此前该基线的 Wi-Fi 验收仍有效。
- 宿主已将 WMS 通知经 QMUX 送至 `AppleBasebandPCIUserClient::read`，并在 IOKit 测试桩观察到带长度参数的异步读完成。夹具只含通知元数据。原版 CommCenter 接管后，仍须用获准的受控对端在真机验收正文到达原版进程及系统「信息」。[PCI 读实现](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)
- QMUX 的普通异步读在结束时释放唤醒端口引用，入队前返回错误的请求由 MIG 清理。正常完成、取消、关闭、完成发送失败和重入已通过宿主回归及 ARM64 链接。WMS 真机目前只验了独立客户端的注册应答，QMUX 宿主夹具只交付过通知元数据。原版短信先核对原版客户端取得当前 WMS CID、收到匹配的 `SET_EVENT_REPORT` 成功应答，再确认同一通道读到 `0x0001` 通知。正文、按 transfer 标志所需的 ACK 和系统「信息」交付仍待验收。[异步读回归](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-read.py) · [完成处理](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp#L481)
- Raw Read 和按 transfer 应答标志发送所需 ACK 都缺获授权的生产消费者。现设备节点也供只读状态消费者使用。待确定授权消费者后，验收单条短信正文读取和所需 ACK。
- iOS 26.6.2（23G90）的 `SMSServiceSession` 按 `CTMessage` ID 调用 `acknowledgeIncomingMessageWithId:`，确认 CoreTelephony 交付。WMS `Send Ack`（`0x0037`）使用 transfer 的事务 ID，由当前 WMS 客户端按通知要求向基带确认。验收同一条获准的测试短信时，核对当前 CID 的通知和正文来源（transfer PDU 或匹配的 `Raw Read` 应答）。若通知要求 ACK，核对匹配应答，再确认「信息」显示正文。记录只留脱敏结果。[QMI WMS 消息定义](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-wms.json)
- 现有用户态注入代码读取内核状态以供部分 CoreTelephony 和 SystemStatus 调用。它没有接替 CommCenter 的基带启动、呼叫或短信会话。独立 QMI 接口可以验证 MPSS 的能力，原版拨号和短信应用仍依赖 CommCenter 的兼容传输。[蜂窝状态注入](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/blob/ba09261/userland/src/inject/inject_cellular.inc)

- P13 语音与短信的首个宿主阶段覆盖选定 VOICE 端点撤销或更换时清除 `call_state`，以及 VOICE 和 WMS 接收只接受当前在线端点。短信计数仍累计。顶层 `5bc08a5` 记录当时的宿主回归及含 WLAN 的隔离 ARM64 整核链接。后续 Raw Send 宿主回归覆盖重复应答，也确认 WMS 端点撤销并以同一地址重新公告后，迟到的旧应答不计数。K90 上的端点同址重用、真实通话和短信交付仍待验收。[VOICE/WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)

- 同版 K90 原厂的请求序号独立于 `CALL ID`。`libqcrilNr.so` 的 `QcrilAudioSAidlService::onSetParameters` 通过 AIDL 回调交付语音会话标识 `vsid`，同时传递 `call_state` 和 `call_type`。原厂 `libar-pal.so` 的 `SessionAlsaVoice` 有设置 VSID、查找 TX/RX 设备及连接会话设备的入口。PAL 分别为 TX 和 RX 生成 VSID 参数。普通听筒通话实际选中的 VSID 和上下行 DSP 图仍待受控现场核对。[原厂 OTA 版本与分区校验](#9-插卡状态nas-解析与后续验收)
- K90 设备树声明声卡 `sun-mtp-snd-card`。同版 `vendor` 的 `resourcemanager_sun_mtp.xml` 将听筒模式和免提模式的麦克风端点配置为 `CODEC_DMA-LPAIF_RXTX-TX-3`，将听筒与扬声器配置为 `TDM-LPAIF-RX-SECONDARY`。`config_voice` 的候选 VSID `0x11C05000`、`0x11DC5000`、`0x12006000` 和 `0x121C6000` 均映射到 `0xB3000001`。这些值来自静态配置，实际加载的配置与通话图需在原厂运行态核对。[K90 设备树](data/annibale.dts.gz)
- 同版原厂 `sun_mtp` 的 ACDB 按图键向量查到 3 套普通听筒下行图和 9 套听筒麦克风上行图。下行图分别使用默认处理、RVE 或 Fluence NN NS，上行按麦克风处理和侧音配置区分。`0xB3000001` 是这些图共用的选择值。普通电话实际使用的 VSID、处理配置及 TX/RX 图仍待同一通话读回。[图键查找](https://github.com/LineageOS/android_vendor_qcom_opensource_audioreach-graphservices/blob/62591b81ddb14cb1ddecf2a8e7162f2082456793/acdb/src/acdb_data_proc.c#L2233-L2447)
- HackiOS 的 AudioReach 播放将主机 PCM 送到扬声器，DMIC0 采集经 RXTX TX3 将 PCM 送回主机。5 秒录音和 1 kHz 声学环回验证了这两段本机音频。独立 VOICE/QMI 的呼叫状态尚未绑定到通话音频会话，下行语音到本机输出和麦克风到上行语音端点都待实现。[AudioReach 播放](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_reach.c#L549) · [本机 PCM 真机验证](../progress/2026-11-24-mic-m8-resolved.md#3-真机录音结果)
- 普通 PCM 播放的 AudioReach 回收候选通过配置或启动失败后的图回收回放、五项宿主检查和隔离 ARM64 整核链接。该候选尚未上机。普通听筒通话仍须用获准的受控对端核对 PAL 的 TX、RX 会话各自实际使用的 VSID 和 DSP 图。[普通播放路由回归](../../hackios-xnu-kernel/tools/tests/test-audioreach-routing.py)
- 原厂运行态对照须在同版 K90 Android 上使用获准的测试 SIM 和受控对端，完成一通普通听筒电话。接通前开始采集，挂断后确认上下行关闭。用同一通话的脱敏记录关联 QCRIL 的 VSID 和呼叫状态、实际加载的音频配置、PAL/AGM 启动的 TX/RX 前端与后端，以及 DSP 图或会话标识。[引导切换 SOP](../plan/device-boot-target-sop.md)
- 同版原厂普通通话缺少已确认的只读入口来核对实际 VSID 和双向 DSP 图。`ipc_agm_dump` 和 `agm_dump` 都只返回成功。QCRIL 的 VSID 状态日志来自 `queryParametersResponse`，受日志后端选择限制。PAL 的 VSID 和 AGM 的图别名只在相应调试日志开启时输出。[原厂 OTA 版本与分区校验](#9-插卡状态nas-解析与后续验收)
- `f2122546` 的宿主回放分别确认两处状态误更新。可选 TLV 截断时，旧处理器把通话状态清零。重复 Call Information 时，旧处理器把 `CONVERSATION` 改为 `INCOMING`，文本挂断的目标从 CALL ID 37 变为 13。隔离候选要求 TLV 序列完整且 Call Information 唯一，带完整可选 TLV 的合法指示仍可更新状态。七项基带宿主检查和 ARM64 整核链接通过，真机仍须在同一通话中核对接通及结束指示、VSID、TX/RX 启停和两端实测音频。[VOICE 接收实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_voice.inc)

## 8. 验证与剩余事项

- 默认 NAS 注册日志保留注册状态和制式，省去运营商名称、MCC 和 MNC。IPA 运行参数日志保留配置状态、MTU 和链路状态，省去网络地址。状态接口与无线行为保持不变。九项宿主回归及包含 WLAN 的隔离 ARM64 整核链接通过，尚未上机验证。

- ✅ 已完成 QRTR 节点选择、WDS 请求时序、SSR 清理、VOICE 状态和 WMS 发送修复。QRTR、QMI、基带桥、modem 与固件目录共十项宿主检查成功。[VOICE 和 WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- ✅ 完整内核构建成功。modemfinal1 的正式硬解版加 `modem=3` 后，真机在 700 毫秒进入 MPSS READY，经 GLINK 接入节点 0 并发现七项 QMI 服务。两读均为 DMS ONLINE、无 SIM。VOICE/WMS 修复晚于该真机轮，已通过宿主与内核构建。
- ✅ WMS 接收计数分类及 Raw Send 事务匹配各通过七项基带宿主回归及含 WLAN 的隔离 ARM64 整核链接。真实短信收发、对端交付及正文读取仍待真机验收。[WMS 验证范围](#7-语音和短信)
- ✅ 基带字符设备的控制权限检查通过七项基带宿主回归及含 WLAN 的隔离 ARM64 整核链接。宿主覆盖状态访问、控制请求的权限检查和成功路径。随后在 K90 上通过 `POLL` ioctl、文本 `poll` 及状态读取的权限验收。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py) · [真机验收](#92-字符设备控制权限真机验收)
- IPA PAS 15 的搬移目标取自 K90 原厂活动设备节点：`ipa_gsi_region` 基址 `0x9b090000`、区域大小 `0xa000`。原厂 MDT 三个可加载段止于 `0x8568`，按 4 KiB 向上取整后，`PAS_MEM_SETUP` 长度为 `0x9000`。[同代厂商加载规则](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/oneplus/sm8750_b_16.0.0_oneplus_13/drivers/soc/qcom/mdt_loader.c#L272-L305)
- 宿主 EDK2 测试通过 EFI 分配取得低于 4 GiB、按 16 KiB 对齐的 64 KiB 槽。该槽在释放前保持独占。K90 真机目前已读回内存图，实际 EFI 分配及独占归属仍待验证。温返回时须核对确认停机后的释放，以及停机结果不明时的资源保留。[loader 回收条件](../../hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc#L301)
- 宿主以原厂 MDT 与三段固件内容核对搬移，未写相邻 GPU 区。IPA 上电及 PAS 15 尚未在生产路径验证。启用前仍需核对 IPA 互连投票，以及 AP SID 的 SMMU 域归属及 DMA 映射。原版 CommCenter 传输入口、持续注册及重启后恢复、通话、短信和数据收发仍待验收。
- 固件 FAT 探测长度与实际读取长度不同时，缓冲按分配容量释放。宿主覆盖读取超出容量而失败，以及读取较小文件成功后释放两种情况。[FAT 与固件搬移回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-map.py)
- MPSS 的 `INIT_IMAGE`、`MEM_SETUP`、`AUTH_AND_RESET` 和 `SHUTDOWN` 共用结果确认和资源归属检查。明确拒绝 INIT 后才可尝试已配置的备用 PAS。鉴权成功后由活动 PAS 状态记录归属。宿主故障注入覆盖初始化、内存准备、鉴权及关闭。组合候选真机冷启动通过，清洁温返回和成功 SSR 恢复仍待验收。[PAS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-loader.py) · [温返回与 SSR 实测](#95-mpss-服务公告与复位对照)
- 可重定位 MDT 的 `MEM_SETUP` 长度按绝对段末地址向上对齐到 4 KiB，再减去最低段地址。宿主用同版两份原厂 MDT 核对传给 PAS 的长度，并验证超出预留区时在 `INIT_IMAGE` 前退出。最低段地址未对齐时，拷贝、尾部填零及诊断读取均在 `MEM_SETUP` 范围内。非重定位镜像和 IPA PAS 15 的长度回归也通过。[FAT 与固件搬移回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-map.py) · [同版原厂加载器](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/soc/qcom/mdt_loader.c#L235-L268)
- 本轮首次用现行 SCM 封装判为已结束的 `rc=-4` 和 `rc=0`、`res1=0x1`，分别回放 PAS 4 和 PAS 38 的明确失败。旧代码在 PAS 4 明确失败后仍调用 PAS 38，SSR 还会撤票并解除 MPSS 持有的 SMEM 锁。修复后，停机和 SSR 先确认 PAS 4 关闭，再关闭仍有归属的 PAS 38，两项均关闭后才继续回收。明确失败保留尚有归属的资源及原有重试入口。WAITQ 未收尾仍按 `HELD` 规则拦截下一笔 SCM。十项宿主检查及 ARM64 整核链接通过，真机 SSR 和温返回仍待验收。[停机与 SSR 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)
- FAT 读取修复、MPSS PAS 生命周期修复和 VOICE 帧长校验使用同一候选。七项 IPA 与基带宿主测试及 ARM64 整核链接通过。VOICE 的真实通话验收见 §7。[语音验收范围](#7-语音和短信)
- `goodix-rpmh-cold`、`pcie-rpmh-cold` 和 `rpmh-bcm-cold` 各通过一轮正常启动路径的冷启动回归。终版 `rpmh-bcm-cold` 同次验证了 Goodix 供电及触控就绪，UFS 的 CX/MX 投票、MPSS 的 PAS 和 READY，以及 `IP0` 元数据。Wi-Fi 同轮通过 `en0` 活动链路、IPv4 和经 `en0` 的 IPv4 默认路由检查。
- 投票失败和调用方竞争由宿主测试覆盖。三轮真机回归均使用正常启动，运行态竞争和抢占仍待实测。Adreno 显式诊断继续经原有直接 TCS1 事务路径。
- APPS SMMU 路由串行候选通过九组宿主检查和 ARM64 整核链接，真机复测暂缓。
- 内核 `8e89af7f` 已在 loader 回收相机和 Iris 资源前检查其他 CPU 是否停下，并跳过 CBAR 与 CBA2R 均为零的相机 bank。该检查只覆盖已实现的回收路径。IPA 仍需在确认 DMA 停止后核对并释放自己持有的映射。[停核处理](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/psci_smp.c) · [loader 回收](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c) · [相机回收](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_camera.c)
- Sahara 设备端状态机通过宿主检查与隔离 ARM64 整核链接：完整 Hello→ReadData(id21)→分段 payload→End→Done→DoneResponse(Complete) 链路、Maverick／CommandMode 负对照、短帧与状态错序边界均失败闭合；内核 SHA256 `78f5a6b7…`，无新增未定义外部符号。bb=1 modem=3 单变量载荷已按批 29 s2q 基线准备，真机按验证清单核对。[验证记录](../../out/cellular-ui-review.RnLLd9/impl-verify/VERIFICATION.md) · [载荷核验](../../out/cellular-ui-bb1-sahara.gzg66lfo/REVIEW.md)

## 9. 插卡状态、NAS 解析与后续验收

12 月 14 日无卡实测见 [P23 §11.22](2026-12-01-rca-p23-idle-power-gap.md#1122-无-sim-卡时的状态栏和锁屏功耗)，包括 CommCenter 接管时的查询范围、状态栏和锁屏期间的 NAS 消息。

以下按较早轮次记录各次实测。12 月 4 日已有同一 `READY` 区间内的 NAS 查询、应答及注册通知。[§9.4 的当日读数](#94-12-月-4-日的实体卡与注册读数)

- `simboot1` 与 `modemfinal1` 使用同一登记内核，均为独立 `modem=3`。`simboot1` 读到实体 SIM，DMS 在线，卡应用为 `DETECTED`，NAS 为 `searching`。接手时在设备运行态读到相同状态。卡应用 `READY`、实际注册和运营商业务仍待验收。
- `silent-ro1` 使用修正后的物理槽解析，读到两个活动物理槽，逻辑槽编号分别为 1 和 2。卡应用仍为 `DETECTED`，NAS 仍为 `searching`。该轮日志只给出卡级 `upin=0`，缺少判断是否要求验证所需的预配应用索引及该应用的有效 PIN1 状态。该轮未发送改变卡状态的请求。
- `silent-diag1` 只读解析主、辅 GW 预配索引及有效 PIN 状态。两个索引都未分配；唯一 USIM 应用仍为 `DETECTED`，PIN1 未初始化。旧 Qualcomm QCRIL 在应用已出现、仍为 `DETECTED` 且预配索引未分配时允许选择订阅会话。该轮遗留待核项为 UIM 应答和通知中的卡状态有效性、扩展状态字段及忙状态。该轮未发送改变卡状态的请求。[诊断回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-uim.py)
- `silent-aux1` 的自然 `0x002f` 应答和 `0x0032` 通知都有 51 字节旧版状态，未带扩展状态。其中一份应答报告槽 0 有效、槽 1 未知，且两槽均不忙；另一些消息省略有效性字段。双 GW 仍未分配，槽 0 USIM 仍为 `DETECTED`，有效 PIN 未知，NAS 仍在搜索。未发送改变卡状态的请求。
- G27 四线程轮复用独立 `modem=3`。较早快照有 7 条 QMI 服务公告，后期累计日志没有保留这些公告。首份有效且不忙的槽 0 卡状态仍为 USIM `DETECTED`、双 GW 未分配；随后同会话的应答与通知均未出现 `READY`。NAS 在未就绪阶段仍为搜索，缺少 `READY` 后读数。该轮不需再采同类状态。
- 只读映射候选在另一次静默开机中确认 UIM、NAS 端点和唯一 USIM 的物理槽对应关系。相关应答报告槽空闲，未上报有效性；两 GW 仍未分配，USIM 停在 `DETECTED`。没有 `READY`，追加查询未触发。候选未改变卡状态。
- 同内核静默对照只切换是否请求扩展 `GET_CARD_STATUS`。普通请求返回 51 字节 legacy 卡状态；扩展请求返回 53 字节 extended 状态，不带 legacy 或有效性字段。两组缓存均确认槽映射、卡空闲、双 GW 未分配和有效 PIN 未知。没有 `READY`，未发送预配或 PIN 请求。扩展格式已在真机验证，但未补齐预配判据。
- 复核 P13 普通和扩展注册查询两轮及 `silent-aux1` 的首批留存记录，三轮均先记录物理槽映射，再记录首个 `0x002f` 应答。旧映射行未记录消息号，来源是应答还是通知仍未知。
- 普通首应答为 51 字节，包含槽 0 有效且空闲。扩展首应答为 53 字节，缺有效性字段。后续通知和应答的留存有缺段。三轮均只观察到 USIM `DETECTED`，主辅 GW 均未分配。
- 扩展 UIM 诊断现在先校验 `0x0032` 和 `0x0048` 通知，再撤销在途 `GET_CARD_STATUS` 事务。宿主负对照复现了截断通知使后续有效应答被丢弃的问题；修复后应答仍可关联，合法槽位通知仍触发原有只读重查。UIM、NAS、SSR 宿主回归通过。改动仅涉及诊断接收顺序，不改变默认查询或卡状态；不为此单独安排真机复测。
- 同版 [OS3.0.303.0.WPKCNXM OTA](https://bn.d.miui.com/OS3.0.303.0.WPKCNXM/annibale-ota_full-OS3.0.303.0.WPKCNXM-user-16.0-33073f2249.zip) 的 `vendor`、`modem` 与 `modemfirmware` 均与 OTA metadata 的分区 SHA-256 一致。本次仅定向提取所需数据，未验证整包签名。
- 三轮 TFTP 记录均缺少 `rf_static_940_00_00.mbn`，同版原厂分区也未在该路径提供此文件。目录中的 `rf_config_0940_0_0.mbn` 不作替代。
- `silent-ro1` 用 `annibale_speaker=0 hv_haptic=0` 启动。设备日志确认跳过扬声器初始化，设备节点检查未发现马达。扬声器参数同时停用内置麦克风依赖的 AudioReach 传输，不控制蓝牙或外接音频。默认值保持原行为。
- 旧 NAS Serving System 解析器将 RAT 数组的计数和首元素分别读晚一个字节。合法的单 LTE 响应可被显示为 `None`。已修正计数、数组起始偏移与长度校验，QMI／QRTR 宿主检查 91 项成功。该修复只验证读数解析，入网需另测。[NAS 读取源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_qmi.c) · [宿主回归](../../hackios-xnu-kernel/tools/qmi-test/test_encode.c)
- NAS 注册查询仅接受来自当前在线端点、匹配待收事务的成功应答。有效通知到达后撤销旧事务；迟到应答不更新注册状态。Home Network 不进入 Serving System 解析。11 项宿主测试通过，尚未验证实卡入网。[接收回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py)
- 选定 NAS 端点撤销或更换后，立即清除并发布注册、运营商、制式及信号缓存。宿主对照复现了新端点省略可选字段时继续显示旧运营商和制式的问题。有效的非注册状态会退出 `REGISTERED`；此改动不终止已连接的数据会话。SSR 同时清除运营商代码。NAS、SSR、UIM 和 WDS 宿主回归通过，未重复采集真机状态。
- 所选 UIM 端点撤销或更换时清除只读快照中的旧 SIM 状态。接收路径拒绝来自离线端点的迟到应答和通知。同端点重复公告保留 SIM 状态及在途查询，端点变化和 SSR 后的查询见 §9.7。[UIM 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-uim.py) · [UIM 查询时序](#97-dms-上线后的-uim-重查)
- 独立 MPSS 注册诊断可在启动前显式设置 `modem=3 modem_no_wds=1`，不传 `bb=1`。该选项禁止独立 WDS 客户端发出启动、停止或运行参数请求，保留原有 NAS 查询。未设置时，WDS 默认行为和通用 `poll` 语义不变。宿主对照确认启用后通用 `poll` 仍查询 NAS，但不发送 WDS；原始 QRTR 客户端、原版基带桥及固件内动作不受此选项约束。12 月 4 日的 `p13-pin-verify` 已使用该诊断选项启动。[候选真机记录](#94-12-月-4-日的实体卡与注册读数)
- 独立模式的 SystemStatus 服务显示不再把 QMI 服务上线当作有服务。它复用两秒刷新窗口内的只读快照；取不到有效快照，或快照报告归属无法确认的 `OFF`，则调用系统原方法。宿主回归覆盖缓存过期后收到网络拒绝或 SSR 后状态的情况。该显示只用于界面，不用于验收同会话注册。[用户态回归](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/blob/ba09261/tools/tests/test-cellular-service-state.py)
- 基带桥限制当前打开者提交读请求，关闭或中止时同锁取消旧读。已取出帧的回调继续完成，队列中残留的帧仍可交给新打开者。与原版 close、abort 和 flush 的对照待做。宿主回归通过，尚未在真机验证 BBUpdater 或 CommCenter 接管。[读取生命周期回归](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-read.py)
- C4 开启轮和 C4 关闭的 P14 诊断轮均提前返回启动菜单，末次快照都记录 MPSS `dlw_open failed`。P14 轮的第九次 PAS_SHUTDOWN 成功，第二次 DTB 和 modem PAS 成功，之后未见新的 FATAL 上升沿、READY 或 GLINK 重新接入。两轮都缺本次复位原因。先在已验证的静默基线观察自然事件，再决定是否需要单独关闭 modem 做对照。
- 原版接管的阶段判据：先在 `sahara` 的 selector 3 路径看到真实端点交付 Hello，再确认主机响应、BBUpdater 结束、QMUX 客户端创建和节点 0 QMI 往返。旧记录里的 0 B 无法验收该链路。静默 A/B 仅切换 `bb=1` 后，候选观察到 16 次成功打开后关闭，探针未收到 selector 3；受理、拒绝、完成及通知均未覆盖。两臂 MPSS 和 GLINK 均上线，未观测到 `execenv=1` 或 BBUpdater 启动。基带桥设备端实现后，Hello 由桥在通道打开时投递，链路改按 bb=1 modem=3 轮验证清单核对。

23G90 的 `libPCITransport` 在打开通道后还需初始化两个方向，处理 selector 7 的异步完成，并创建通知任务。初始化失败会关闭已打开的通道，首读不会到达。第二次静默 A/B 在候选中记录到 16 次打开。每次都有方向 0 和 1 的 selector 7 到达，异步通知共 32 次，内核投递均返回 `0x0`。16 次均经 selector 1 显式关闭，未见 `clientClose` 或 selector 3。候选观察 120.41 秒；对照观察 120.58 秒，无 Sahara 事件。两组只记录到 `execenv=0`，候选也未见 BBUpdater 启动或 `Waiting for Hello`。

iOS 26.6.2（23G90）中，`IOABPClass::startChannelAsync` 通过 `IONotificationPortGetMachPort` 取得通知端口，提交一个方向标量和三槽异步引用。索引 1、2 保存回调和上下文，桥复制引用后发送零参数完成。`libPCITransport` 在同一次 Sahara 通道打开后的两个方向共用回调 `0x2a357bc08`，各带自己的任务上下文。它用 `dispatch_group_wait` 等待两个方向完成，检查两份 `IOReturn` 均成功后才建立用户态 `notify` 任务。[引用复制](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp#L456) · [启动通道实现](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc#L273)

反汇编入口为 `libIOABP` 的 `0x2a2fa2320`、`0x2a2fa2360`，以及 `libPCITransport` 的 `0x2a357baa0`、`0x2a3580d74`、`0x2a3580dd4`。K90 已确认同次打开时两个方向的回调都执行成功，随后创建 `notify` 任务。selector 3 仍未到达。[真机记录](#921-分开核对-sahara-的打开与首读)

23G90 原版 selector 7 复制异步引用，完成后发送零参数结果，再释放 wake port 的发送引用。此前的桥代码在请求内发送，遗漏了这次释放。旧记录无法确定引用泄漏与 16 次通道关闭的关系。

selector 7 先发送零参数异步完成。发送成功后由桥释放请求的 wake port 发送引用。发送失败时，入口返回实际 `IOReturn`，原请求引用由 IOKit 的 MIG 错误路径回收。旧路径在发送失败时仍返回成功，宿主回放已复现。修订后的基带桥和读生命周期宿主检查、隔离 ARM64 整核链接均通过。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-bridge.py) · [读取生命周期回归](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-read.py)

macOS 宿主用原生 Mach 队列和 IOKit 分发验证三个用例。完成类型 `149` 与 `150` 都能入队和出队，只有 `150` 执行零参数回调；成功和撤销结果均按原 refcon 交付。该对照未连接设备服务。原真机记录的 32 次内核返回成功仍只覆盖发送端。

基带桥的 Sahara 设备端已实现并通过宿主与整核链接，通道打开即向主机投递 Hello。bb=1 modem=3 单变量载荷沿用批 29 s2q 的 cmdline 与其余输入，仅换内核为 `78f5a6b7…`。真机按验证清单核对 Sahara 收发与过 Hello 等待、engage 是否自动运行、约 44 客户端创建与节点 0 往返、getSIMStatus 注册表填充；单段 End 接受性与 sahara 提前发布两项未证。[验证清单 §4](../../out/cellular-ui-review.RnLLd9/impl-verify/VERIFICATION.md) · [载荷核验](../../out/cellular-ui-bb1-sahara.gzg66lfo/REVIEW.md)

1. 使用经授权的测试 SIM 和受控对端。在同一 MPSS 会话内先核对有效、空闲卡槽到 GW 预配应用的映射，再确认所选应用 `READY`。无人值守验证 PIN 须有现行授权，由基带的当前状态确认目标为主 GW USIM、明确要求验证且剩余次数充足，单轮提交一次。状态未知、验证失败或超时即停止该步骤。记录只保留状态和错误分类。
   - 有效且空闲但持续未分配时，先对照同型号原厂系统的预配事件顺序。旧 QCRIL 的非 DSDA2 路径由上层请求触发，经 [NAS 映射订阅](https://github.com/AnClark/android_vendor_qcom_proprietary-1/blob/c6dd6f2a54c5e8c078271e0a221c4b622d2079bb/qcril/qcril_qmi/qcril_qmi_nas.c#L26378) 后交 [UIM 选择 GW 会话](https://github.com/AnClark/android_vendor_qcom_proprietary-1/blob/c6dd6f2a54c5e8c078271e0a221c4b622d2079bb/qcril/common/uim/qcril_uim_card.c#L373)。`DETECTED` 通知允许选择，并无自动激活动作。
   - Android 15 的 Radio HAL 声明了 `setUiccSubscription`。同版 K90 原厂 `vendor` 的内部预配路径可在 `prov_check_sim_provisioning` 等待 Flex Mapping 完成后排队。处理器核对当前订阅、应用和请求模式，再交 UIM 检查槽与应用索引、操作、模式及应用类型。原厂通用启动优化走独立路径。[Android 15 Radio HAL](https://android.googlesource.com/platform/frameworks/opt/telephony/+/refs/tags/android-15.0.0_r1/src/java/com/android/internal/telephony/RadioSimProxy.java#671) · [原厂触发入口的判据](#93-原厂预配记录的采集条件)
   - Flex Mapping 缓存初始为零，成功或失败结束后也清零。零只能说明当前没有映射操作；不能确认预配所需的映射已生效。原厂切换接口的映射数组由上层提供，`0x0063` 只读当前物理槽映射。已确认测试卡与当前物理槽匹配，但没有原厂为该卡选择主 GW 的记录。
   - 原厂按卡从 `qcrilNr.db` 的 `qcril_manual_prov_table.USER_PREF` 读取订阅启用偏好；查无偏好时走新卡默认启用分支。UIM 卡状态不含启用偏好。HackiOS 的[一次性主 GW 预配](#一次性主-gw-预配)由掌握启用偏好的管理员对当前观察编号发起，日常只读流程继续使用原状态查询。
   - `/dev/annibale-modem` 保持 `0666`，状态 `read()`、`GET_STATUS` 和状态 sysctl 继续供 SystemStatus 等只读消费者使用。`POLL`、`DATA_CALL`、`VOICE_CMD`、`SMS_SEND` ioctl 和非空文本写入均调用 `suser(kauth_cred_get(), NULL)`，要求当前线程的有效 UID 为 0。未授权的 ioctl 在获取 `modem_lock` 前返回，未授权的文本写入在 `uiomove` 前返回，两条路径均在状态变更和提交请求前完成检查。[设备节点实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
   - 上述检查覆盖现有控制操作。SIM 预配及短信 Raw Read／ACK 的专用生产消费者和授权来源仍待确认。
   - 原厂预配归因需要能覆盖启动早段的采集来源。按获准范围留存同机同卡的脱敏时间线，从首次 UIM 预配决定之前开始，覆盖首次 GW 绑定及所选应用达到 `READY`。保留进入共用处理器前的触发入口、订阅启用决定、所选 GW 角色及 AP 预配请求的结果分类。[原厂记录的采集条件](#93-原厂预配记录的采集条件)
   - 原厂时间线中，AP 发起的预配请求及其结果先于首次绑定，可用于核对 AP 发起路径。若完整记录显示在任何 AP 预配请求前，modem 已报告恢复的 GW 绑定，则记为已恢复绑定；只有绑定状态时，最多确认绑定已存在，恢复来源仍未知。若没有可见的 AP 动作，但启动早段或事务记录缺失，来源也记为未知。
   - 原厂时间线用于判断 GW 绑定来源及预配策略。HackiOS 注册另在目标 MPSS 会话内验收，只采信所选 GW 应用持续有效的同一 `READY` 区间内，向当前 NAS 端点成功提交的查询及其匹配应答，或该区间内收到的当前端点有效主动指示。`READY` 前提交的查询即使随后收到应答，诊断也不采信。`READY` 失效后，从重新确认 `READY` 起计，诊断不采信前一区间的事务或缓存。
   - 同会话 NAS 验收可在独立模式用 `modem_nas_trace=1` 记录既有事件。默认关闭。`modem_uim_extended=1` 用于 UIM 扩展读取，`modem_no_wds=1` 用于抑制独立 WDS 请求。被动观测使用独立启动参数。[启动参数目录](boot-args.md)
   - 记录字段为 `seq`、`ticks`、`ready`、`event`、`port`、`txn` 和 `value`。事件在 `modem_lock` 内排序。`ready` 是最近有效 READY 区间的起始序号，未建立区间时为 0。`ready` 事件的 `value` 为 GW 角色，NAS 应答或指示的 `value` 为注册状态枚举。端点端口和事务号用于关联请求。同一次内核启动按序号核对记录连续性，并以 SSR 标记结束当前 MPSS 会话。
   - 建立 READY 区间须有确认的物理槽映射，以及当前 UIM 应答中的单一 GW 绑定、USIM `READY`、有效性和非忙状态。卡状态变为未知、物理映射失效、选定 UIM 或 NAS 端点撤销或更换、MPSS SSR 都结束区间。卡状态通知缺少忙状态，从下一份合格应答重新确认区间。卡状态应答若先于物理槽映射完成，须等映射确认后的下一份合格卡状态应答才能建立区间。保存区间起点及后续连续记录。匹配应答必须和 `nas-send` 使用相同非零 `ready`、端口及事务号。主动指示按该有效区间内的当前端点记录采信。缺段时记为未知。
   - 七项基带宿主检查通过。NAS 回归执行生产收发和失效路径，覆盖默认关闭、原版桥模式关闭、READY 前请求、端点与事务匹配、主动指示、GW 变化、槽映射和 SSR。记录只有上述诊断字段。[NAS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py)
   - 隔离 ARM64 整核编译和最终链接通过，使用 XNU `12377.121.6`、Xcode 27.1 和 iPhoneOS 27.1 定制 SDK，复用 P3 已验 WLAN 对象。产物含启动参数及诊断格式，SHA-256 为 `50f32cfcfac357679b0b4bafb4d5a4e227a37bf99cfa3188520d276c5286d225`。
   - `8d8f8707` 对应构建的早期两份静默诊断模板已离线组装并读回。每份为 44,123,624 字节，逐字节比较只有 `modem_nas_trace` 的取值 `0` 与 `1` 相差一字节。读回核对了上列内核摘要，以及两份模板装入的相同辅助盘和启动卷。两份模板均使用独立 MPSS 模式，停用 WDS 请求、扬声器和触觉，原版基带桥未启用。
   - 前一组离线对照使用 `7c947233` 对应构建、`01028a4` 发布辅助盘及匹配启动卷。两份各 43,697,656 字节，仅 `modem_nas_trace` 的取值相差一字节，保留作历史基线。
   - 随后的离线对照采用 `f7ef97f6` 对应构建、`c8f0b97` 发布辅助盘及同一已验启动卷。两份模板各 43,697,768 字节，逐字节核对只有 `modem_nas_trace` 的取值 `0` 与 `1` 相差一字节。两份均使用普通 UIM 请求，停用独立 WDS 请求、扬声器和触觉，作为后续候选的历史对照。[SystemStatus 发布包复核](#91-systemstatus-发布合成)
2. 经同意后验证一通普通电话及双向音频。分别记录拨号或接听的 QMI Result、All Call Status 的通话与结束状态，以及两端实测音频。短信同样分开发送 Result、接收事件和对端交付。
3. 取得移动数据业务授权、同会话注册通过且数据路径可用后，验证运营商默认数据配置。依次核对 WDS Start、当前网络参数、经 `pdp_ip0` 的实际双向收发及 Stop 清理。双向收发按 [§6 的接口与对端记录](#6-apn-与移动数据)验收。需要指定 APN 时先确认运营商配置和对应测试入口。[真机调试手册](../plan/device-test-playbook.md)

### 9.1 SystemStatus 发布合成

12 月 3 日用本地试验版本 `v0.0.0` 运行现行发布脚本。输入为顶层 `fa99688`、内核 `8d8f8707`、用户态 `01028a4`、TrollStore `0aa937c`，以及 iOS 26.6.2（23G90）提取卷。标准 `SHARE=1` 用户态阶段重建根目录，随后通过打包、loader 构建、根盘重建、参考引导镜像比对及发布包隐私检查。

- 从发布归档与辅助盘 `root.apfs` 读回 `libannibale-app.dylib`、`inject.conf`，两份产物与对应清单一致。库为 arm64e，88,000 字节，ad hoc 签名核验通过，与此前由 `01028a4` 构建的隔离库字节一致。
- `inject.conf` 包含一条将该库注入 `systemstatusd` 的规则。辅助盘内的 launchd 缓存有该作业。
- K90 真机载入轮采用 `7c947233` 对应构建，在 MPSS 关闭的静默条件下运行。读回辅助盘 747 个条目，只有目标库的内容及压缩属性变化，原注入配置一致。
- 真机上唯一的 `systemstatusd` 进程映射了 `/annibale/lib/libannibale-app.dylib`。从映射指向的路径读回 88,000 字节，SHA-256 为 `d55f6bd226f78ab69deb665d9d4d4159b1b8ef4de3fa489c05c9f13583fa5a1a`，与 `01028a4` 的发布库逐字节一致，ad hoc 签名核验通过。设备保持健康桌面。
- 后续宿主复现了运营商缓存问题。sysctl 读取失败或先读到旧值时，旧实现忽略有效二进制快照中的空 `operator_name`，继续显示上一运营商。修复后空字段也更新缓存，`CTCarrier.carrierName` 回退到系统原方法。宿主回归和隔离 arm64e 链接通过。[运营商缓存回归](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/blob/ba09261/tools/tests/test-cellular-service-state.py)
- 两秒缓存到期后，宿主复现了设备与 sysctl 读取失败时仍显示旧信号格的问题。候选每次刷新只使用本轮读到的值，缺失字段回退到系统原方法。宿主覆盖两秒内复用、有效 sysctl 降级和信号格为零，标准 arm64e 构建通过。显示恢复仍待真机验证。[显示回退回归](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/blob/ba09261/tools/tests/test-cellular-service-state.py)
- 真机使用 `aee5369` 辅助盘留机 99.7 秒。唯一 `systemstatusd` 进程映射候选库，读回摘要一致，严格签名检查通过。同次 Wi-Fi 扫描、`en0` IPv4 和默认路由均通过。主 GW 已选、USIM 为 `PIN_REQUIRED`，PIN1 剩余 3 次。NAS 仍在搜索，未建立 `READY` 区间。过期刷新读失败后的显示回退由宿主验证。
- 同一开机检查原生 PIN 界面时，第一种办法在返回主屏并唤醒后超时，未完成唤醒后的截图采样。第二种办法未确认原版设置图标的位置，也未取得设置进入前台的记录。后续恢复轮的设置前台复核见 [§3.1](#31-设置中的蜂窝网络入口)。
- 用 `SHARE=1` 离线合成 `c8f0b97` 的本地试验发布版本 `v0.0.0`。发布归档与辅助盘读回的 arm64e 库均为 88,000 字节，SHA-256 为 `f542a7bf72c3c51b5a6f9f7da29747df20190a3fe52d8d2d6bc09d60f699677e`。两份读回与隔离构建逐字节一致，ad hoc 签名、`systemstatusd` 作业和注入规则均已核对。
- 12 月 4 日的 `p13-pin-verify` 中，唯一的 `systemstatusd` 进程映射了 `c8f0b97` 的发布库。设备读回 88,000 字节，与上一条发布库摘要一致。P13 界面显示仍须在同一次合格真机轮核对实卡注册与界面服务状态。
- 前述试验发布包的内核早于 WMS 短信接收计数候选。WMS 候选已有独立宿主和构建结果，真机收发与正文交付仍待验。见 §7。

### 9.2 字符设备控制权限真机验收

K90 使用内核 `7c947233` 对应构建。与已验静默基线使用相同辅助盘、启动卷和参数，只更换内核。该轮以 `modem=0` 启动，MPSS 关闭。

| 探针 | 真机结果 |
|---|---|
| `O_RDONLY` 描述符 | root 打开后执行 `POLL` 成功。同一进程降至非 root 后沿用原描述符，`read()` 和 `GET_STATUS` 成功，`POLL` 返回 `EPERM`。 |
| `O_WRONLY` 描述符 | 同轮另一进程用 root 打开后写入文本 `poll` 成功。降权后沿用原描述符，写入返回 `EPERM`，读取状态 sysctl 成功。 |

两个探针首次执行均退出 `0`，清理临时文件均成功。留机巡检确认 SpringBoard shell PID 未变化，GPU 仍提交，设备保持健康桌面。本轮验收范围为 MPSS 关闭时的字符设备权限。实卡就绪、入网、业务及 SystemStatus 界面仍按各自条件验收。

后续内核 `d2129252` 的 `ANNIBALE_MODEM_IOC_OBSERVATION` 在读取前检查调用者当前权限。顶层 `5204947` 记录 MPSS 运行时由该接口读回主 USIM 与 NAS 的真机验收。原版 `SubscriberSimInterface` 状态回调仍待验。[观察接口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_dev.inc) · [实卡快照](#94-12-月-4-日的实体卡与注册读数)

### 9.3 原厂预配记录的采集条件

同版原厂 `libqcrilNr.so` 在 radio 进程启动时读取 `persist.vendor.radio.adb_log_on`，缺省值为 `0`，此时先选择 DIAG。属性原本为 `1`，或 DIAG 后端未能选中时，程序选择 Android radio 缓冲区。DIAG 后端选中后若初始化失败，日志会被丢弃。[原厂 OTA 与分区核对](#9-插卡状态nas-解析与后续验收)

同版厂商 init 配置将 `diag_mdlog_bootup` 声明为 `disabled` 和 `oneshot`。`early-boot` 事件与 `persist.logd.diag.bootup`、`persist.logd.diag.modemlog` 的属性条件须同时匹配。后续属性读数无法复原该事件派发时的取值。[Android 16 的事件条件](https://android.googlesource.com/platform/system/core/+/refs/tags/android-16.0.0_r1/init/action.cpp#211)

同版原厂的首次卡状态处理可从 `prov_check_sim_provisioning` 进入预配，显式启用可通过 `enableUiccApplications` 进入。两条路径都排队 `QCRIL_EVT_RIL_REQUEST_MANUAL_PROVISIONING`。该事件名只能定位共用处理器，触发入口须从入队前的记录确认。同版 `setUiccSubscription` 路径返回 `REQUEST_NOT_SUPPORTED`。[原厂 OTA 与分区核对](#9-插卡状态nas-解析与后续验收)

获准采集后，先只读核对设备当前使用的日志路径与留存起点。Android radio 路径须覆盖 `QCRIL_UIM_CARD` 的 DEBUG 日志。留存前按下表筛选，只保留时间、触发入口分类、槽位、GW 角色、应用类型、状态及结果分类。ICCID 和 AID 行在写入记录前丢弃。

| 环节 | 保留的事件和判据 |
|---|---|
| 触发入口 | 在共用 `MANUAL_PROVISIONING` 事件入队前记录内部卡状态处理或显式 `enableUiccApplications`，再关联订阅决定及 AP 请求结果。只留共用事件时，入口记为未知。 |
| 订阅启用决定 | `RILQ` 的 `user preference from db` 记录选择值，`0` 表示停用，`1` 表示启用。若为 `-1`，还须看到 `New card inserted... set user preference to activate` 才能确认走了默认启用分支。 |
| AP 请求及结果 | `QCRIL_UIM_CARD` 的 `qcril_uim_process_change_subscription` 记录槽位、订阅角色和操作。`UIM_MODEM_QCCI` 的 `Token value for change_provisioning` 早于 QMI `0x0038` 发送，只能确认尝试。按会话匹配 `Session_type in response` 与 `qcril_uim_change_prov_session_callback` 的结果。 |
| 首次 GW 绑定与 READY | 同一份卡状态中的 `Index of GW primary prov`、`Index of GW secondary prov` 或 `Index of GW tertiary prov` 给出所选应用的槽位和索引。按该索引核对 `app_type=2` 和 `app_state=7`，确认 USIM 达到 `READY`。 |

首次预配决定之前的窗口缺失，或 AP 请求与应答无法关联时，GW 绑定来源记为未知。此时可按留存记录确认已经观察到的绑定和应用状态。

- 原厂 B 槽同次开机的 `dumpsys isub` 显示该实体 USIM 的订阅为 `uiccApplicationsEnabled=true`。实体卡仍是 `PIN_REQUIRED`，另一槽为 `ABSENT`。
- 原厂 B 槽的 radio 留存覆盖启动后 12.964–75.837 秒。框架在 13.509 秒已记录选中的 3GPP 应用，13.627 秒再次报告同一索引 0 的 USIM 处于 `APPSTATE_PIN`。该窗口未见 QCRIL 标签，首次绑定之前的触发入口、预配决定和 `0x0038` 事务仍缺记录。
- 该轮未提交 PIN。软件恢复后确认 `product: xnuloader`、`result: idle` 且常驻区为空。

- 后续原厂只读复核在启动后 7.90 秒和 14.78 秒读取服务状态与属性。两次读到的 `init.svc.diag_mdlog_bootup`、两个 `persist.logd.diag` 开关及 `persist.vendor.radio.adb_log_on` 均为空，分类为未设置或不可见。
- 早一轮后段因宿主 UTF-8 解码失败而缺记录。改用按字节处理的采集器后，原厂 B 槽同一次冷启动的早、晚两份采样均成功。两份 `ro.boottime.*` 均读到 `vendor.qcrild` 在 5.519358 秒、`vendor.qcrild2` 在 5.521037 秒首次启动。
- 后一份 radio 留存覆盖 5.904058–14.621780 秒，共 5345 条带时间戳记录。最早记录比主 QCRILD 启动晚 0.384700 秒。QCRIL 相关记录共 11 条，框架在 12.355993 秒首次记录已选 3GPP 应用索引 0，USIM 为 `APPSTATE_PIN`。
- 主 QCRILD 首次启动到首条 radio 留存之间缺少记录。后续窗口也未见首次预配的触发入口、订阅启用偏好或匹配的 QMI `0x0038` 请求与应答。首份框架记录前的主 GW 选择来源仍未知。
- 普通 shell 读到 `/data/vendor/modem/diag_logs` 的目录元数据，`bootup` 的读回类型未能分类。随后在 UID 0 下定点读取 `/data/vendor/modem/diag_logs/bootup` 的元数据，结果为 `other`、0 字节，修改时间早于该次开机。该读回无法确认 `bootup` 是目录，也未确认同次开机有覆盖首次预配的 DIAG 数据。
- 主机仅执行读取。软件恢复后确认 A 槽 loader 空闲，常驻区为空。

12 月 5 日另一次原厂开机改用 `TelephonyDebugService` 和 `isub` 的本地记录。启动后 9.06–9.17 秒的首次采样尚未读到目标服务和本地记录。系统启动完成后，两项读取在 14.52–14.88 秒内完成。

- `UiccController` 本地记录保留了 8 条相关事件。`phone 0` 和 `phone 1` 均先报告 `RADIO_UNAVAILABLE`，随后报告 `RADIO_AVAILABLE`。`phone 0` 从 `RADIO_AVAILABLE` 到首份卡状态相隔 156.895 毫秒，首份状态已选中应用索引 0 的 USIM，应用处于 `APPSTATE_PIN`。`phone 1` 的 3GPP 应用索引为 `-1`。
- `mUiccApplicationsEnabled` 在 `phone 0` 为 `true`，在 `phone 1` 为 `null`。同版 QCRIL 的查询回调读取各 RIL 槽的预配缓存。`isub` 的 `Local log` 保留段未见显式 `setUiccApplicationsEnabled` 调用。[Android 16 框架缓存](https://android.googlesource.com/platform/frameworks/opt/telephony/+/refs/tags/android-16.0.0_r1/src/java/com/android/internal/telephony/GsmCdmaPhone.java#3641)

该轮确认框架首次报告卡状态时已选 3GPP USIM。该状态之前的触发入口、绑定请求与匹配结果仍缺记录，首次绑定来源未知。此次只读采样后软件恢复至空闲 A 槽 loader。

- 12 月 5 日另一次原厂 B 槽开机，首次获准 ADB 读取的 radio 留存范围为启动后 6.255511–7.943420 秒，开机完成后复读为 6.255511–14.933231 秒。两份留存的起点均比主 `vendor.qcrild` 首次启动（5.459228 秒）晚 0.796283 秒。
- 后一份留存在 12.327027 秒首次记到已选 3GPP USIM，索引为 0，应用状态为 `APPSTATE_PIN`。随后才出现两笔 `GET_UICC_APPLICATIONS_ENABLEMENT`。`phone 0` 的请求和应答为 12.338140、12.342325 秒，成功返回 `true`。`phone 1` 的请求和应答为 12.362763、12.365282 秒，应答为错误。
- 两份留存均未见 RILJ `ENABLE_UICC_APPLICATIONS` 请求，也未见 QMI `0x0038` 请求或应答。主 QCRILD 首次启动到首条 radio 记录之间缺少留存，首次 GW 绑定的触发入口仍未知。

采样后经软件恢复至空闲 A 槽 loader，再用同一已验模板启动 iOS，实载 `0e9158b6`。留机观察 91.88 秒，系统进程和 GPU 检查通过，Wi-Fi `en0` 的 IPv4 地址和默认路由均正常。该次开机的早期日志显示主、辅 GW 均未分配，NAS 为搜索状态（`reg=2`、`ready=0`）。

07:20，实载 `0e9158b6` 的同一次开机已运行 277.90 秒。签名探针只读一次缓存，确认主 GW 仍未分配。目标卡未确认，USIM 应用状态、PIN1 状态和剩余次数均未知。NAS 最新通知为搜索（`reg=2`），`ready_interval=0`，MPSS 会话计数为 0。UIM 缓存时间比启动日志中事务 7 的卡状态应答晚 140 ticks。

本次 PIN 验证次数为 0，探针清理后设备继续运行。

`0e9158b6` 的早期 `0x003a` 应答在首份主 GW 未分配的卡状态之后返回 `automatic=0`、`halt=0`。历史已选主 GW 的 `p13-uim-config-observe` 轮也读到 `0/0`。两字段只报告查询时的自动选择配置及是否暂停发布订阅，无法区分这两种主 GW 状态或追溯其来源。[历史配置读数](#94-12-月-4-日的实体卡与注册读数) · [UIM 字段](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-uim.json#858)

Android 16 框架在卡存在且已取得应用启用缓存后，比较该订阅记录的预期值与缓存值。无匹配记录时预期值为启用，两值不一致才发起框架重应用。现有已启用查询晚于首条已选 USIM 记录，缺少首次绑定前的比较结果。[框架重应用条件](https://android.googlesource.com/platform/frameworks/opt/telephony/+/refs/tags/android-16.0.0_r1/src/java/com/android/internal/telephony/GsmCdmaPhone.java#5199)

### 9.4 12 月 4 日的实体卡与注册读数

HackiOS 首轮 `p13-pin-verify` 启动时禁用独立 WDS 请求（`modem_no_wds=1`）。

| 环节 | 结果 |
|---|---|
| 原厂 Android | 同机从 B 槽启动。解锁前实体 USIM 为 `PIN_REQUIRED`，语音和数据均为 `OUT_OF_SERVICE`，制式未知。经授权在原厂界面验证一次 PIN 后，实体卡变为 `LOADED`，另一槽仍为 `ABSENT`。WWAN 的 CS 与 PS 均注册到 `HOME NR`，语音和数据均为 `IN_SERVICE`。 |
| 原厂 GW 归因 | 留存的 radio 摘要缺少订阅启用决定、首次 GW 绑定、预配事务及 UIM 应用 `READY`。GW 绑定来源仍未知。[原厂采集条件](#93-原厂预配记录的采集条件) |
| HackiOS 实体卡 | 切回 HackiOS 后，主 GW 已选中 USIM，基带明确要求验证 PIN。独立基带候选在同一次开机完成一次受控提交，结果为 `accepted`，脱敏卡状态记下主 USIM 的 `app_st=7` 及 PIN 已验证。 |
| HackiOS 注册读数 | 当前 NAS 端点的 `0x0024` 主动通知在序号 25、26 报告 5G、`reg=1`。实时读到 `modem_state=5`（`REGISTERED`）、`cellular_sim_state=2`（`READY`）和 `cellular_rat=5G`。同端点随后在序号 27 报告 LTE、`reg=2`，实时读数随之转为 `modem_state=4`（`QMI_READY`）和 LTE，SIM 仍为 `READY`。留存段未见 DMS 或 MPSS 复位。 |
| HackiOS 同会话验收 | 三条注册相关通知的 `ready` 均为 `0`，留存记录没有连续的 `READY` 区间。首次进入 `READY` 与 NAS 注册的顺序仍待按 §9 的判据复核。 |

宿主复现了一处 UIM 时序缺陷。PIN 成功应答后，早到的卡状态通知可先清除在途查询，使后续匹配应答被丢弃。首轮留存事件不足以确认这处缺陷导致当轮缺少 `READY` 区间。修复候选 `p13-pin-ready-order` 通过七项基带宿主检查与 XNU 链接。相对首轮仅更换内核。[UIM 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-uim.py)

| 修复候选轮次 | 结果 |
|---|---|
| 首次启动 | 宿主在启动后 4.262 秒和 13.974 秒的快照中分别看到两个不同的 SpringBoard shell。设备按健康规则软件恢复到空闲 loader，常驻区为空。留存记录未给出重启原因。72.1 °C 温峰采于第二个 shell 出现之后。该轮未提交 PIN。 |
| 冷却后复测 | 在空闲 loader 等待约 225 秒后启动同一候选，初始 CPU 温度为 38.7 °C。观察到单一 SpringBoard shell，GPU 持续提交，DMS 模式由 `5` 切到 `0`。 |
| 冷却后 UIM 与 NAS | 唯一实体卡在物理槽 0、逻辑槽 1，首份 legacy `0x002f` 应答报告槽 0 有效且空闲。留存至 111.49 秒，主、辅 GW 均未分配，唯一 USIM 为 `app_st=1`（`DETECTED`），PIN 未知。NAS 始终为 `reg=2`。该轮未提交 PIN，设备保持在 iOS 桌面。 |

上述两次候选开机均未进入 PIN 成功应答后的重查路径。

后续 `p13-uim-config-observe` 候选在同一次开机先观察 UIM 配置，再验证 PIN 和 NAS 查询。

| 环节 | 结果 |
|---|---|
| UIM 配置与 GW 绑定 | 只读 `0x003a` 返回 `automatic=0`、`halt=0`。首份卡状态中主 GW 已绑定槽 0 的应用 0，USIM 为 `app_st=2`，PIN1 为未验证，辅 GW 未分配。两个布尔值只描述查询时的配置，首次绑定来源仍未知。 |
| PIN 验证与重查 | 设备冷却至约 41 °C 后，在同一会话内提交一次 PIN，结果为 `accepted`。`0x0032` 通知报告 USIM `READY`，随后匹配的 `0x002f` 应答仍报告 `READY`，确认槽位空闲。记录从序号 18 建立 `READY` 区间 18。 |
| 同区间 NAS | 序号 19 发送 NAS 查询，事务号为 3。序号 20 的匹配应答报告 `reg=2`，序号 21 的有效通知同为 `reg=2`，制式为 5G。三条记录均在区间 18 内。PIN 后重查和 NAS 关联已通过真机，持续注册待验。 |
| 会话结束与恢复 | 35 秒观察窗口内，试验会话中断，设备回到 `boot_a`。软件恢复后确认 `product: xnuloader`、`result: idle` 且常驻区为空。 |
| 该轮 PON FIFO 对照 | 试验期日志与主机发起恢复前的独立启动日志有 32 条首尾重叠记录。新增条目依次为三次 `PS_HOLD WARM_RESET` 和独立 `boot_a` 的 `this boot` 所记 `PS_HOLD HARD_RESET`，四次均无 PMIC fault。主机恢复操作发生在这些复位之后。PON 记录缺少时间标记，触发源仍未知。 |

`p13-nas-system-info` 轮保留了所选主 USIM 的 `READY` 区间 18，以下 NAS 记录均来自端口 81。

| 环节 | 结果 |
|---|---|
| NAS 查询 | `0x0024` 的事务 3 由序号 19 发出，序号 20 的匹配应答报告 `reg=2`。随后序号 21 发送 `0x004d`，序号 22 收到事务 4 的匹配应答。 |
| 系统信息 | LTE 的 `service=0`、`true_service=0`，`domain` 和拒绝字段缺省。NR 的 `service=1`、`true_service=0`、`domain=0`，拒绝字段缺省。 |
| 注册 | 同一 `READY` 区间的有效 `0x0024` 通知在序号 24、25 报告 5G、`reg=1`，通过该次同会话注册验收。最后一次有效采样在提交 PIN 后 20.24 秒。留存窗口内未见退网或 MPSS SSR。 |
| 会话结束与恢复 | PIN 提交后 26 秒的计划采样遇到 USB 失败，恢复枚举后设备已在 loader 启动菜单。本轮未采到新的 PON FIFO 条目，退出原因未知。软件恢复并锁定 loader 后，确认 `product: xnuloader`、`result: idle` 且常驻区为空。 |

无主动 USB 命令的对照使用相同诊断载荷。在 90.01 秒内，宿主仅通过 IORegistry 读取 USB 枚举，319 次读取均为同一个 `xnuloader` 对象，期间主动 USB 命令为零。

窗口结束后在同一 `boot_epoch` 读到 SIM `READY`、5G `REGISTERED`，留存窗口未见退网或 MPSS SSR。最近 CPU 峰值 40.9 °C，单一 SpringBoard shell，GPU 仍在提交。

同次开机通过静默按压唤醒屏幕，留存的状态栏裁剪仅显示 Wi-Fi 和电量。随后静默打开原版设置，主列表连续显示「飞行模式」「Wi-Fi」「蓝牙」和「电池」，中间无「蜂窝网络」入口。

打开设置前实时读到 `modem_state=4`（`QMI_READY`），之后读到 `modem_state=5`（`REGISTERED`）和 `cellular_sim_state=2`（`READY`）。留存序号 27 为同一 `READY` 区间 18、NAS 端口 81 的有效主动指示，报告 `reg=1`、5G。留存段未见 MPSS SSR 或 NAS 端点更换。此前退出注册的原始事件缺失，时刻、制式及来源未知。

原版接管及界面显示与基带服务状态的对应关系仍待验收。

`p14-placement-trace` 的同次健康开机也有被动蜂窝读数。较早的 legacy `0x002f` 报告物理槽 0 有效，后续一份省略有效性字段，报告两个槽均空闲。唯一 USIM 在物理槽 0、逻辑槽 1，应用索引为 0，状态为 `DETECTED`。主、辅 GW 均未分配，PIN 状态未知。

该开机留存的 NAS 事务 1 应答及随后四条通知均报告 `reg=2`，各事件的 `ready` 均为 0。后两份快照仍记录同次开机、MPSS 重启计数为 0，以及 UIM、DMS、NAS 的服务公告，但缺少可关联的卡状态和 NAS 事件。

随后通过正式只读接口取得同次开机的缓存状态。SIM 为 `PRESENT`，基带为 `QMI_READY`，NAS 为 `reg=2`，缓存制式为 5G。DMS 缓存为 `ONLINE`（`mode=0`）。这次读回缺少新的 GW、PIN 和 SSR 计数，后段卡应用状态的变化仍待关联。设备保持在健康的 iOS 桌面。

较早的 `p13-modem-observation` 轮中，`backboardd` 的连接日志记录了无 `0x` 前缀的 `10004003`。该日志未给出异常来源。

后续 `p14-placement-timer` 轮观察 99.7 秒，只有一个 SpringBoard，GPU 继续提交。Wi-Fi 扫描成功，同次开机确认 `en0` 活动、取得 IPv4，IPv4 默认路由走 `en0`。只读探针清理后设备保持健康运行。

该轮只读快照确认主 GW 指向所选 USIM，应用状态为 `app_st=2`，基带要求验证 PIN1，剩余 3 次。NAS 仍在搜索（`reg=2`），诊断尚未建立 `READY` 区间。已具备继续核对获授权的原生 PIN 输入路径的卡状态条件，该轮尚未提交 PIN。

本次快照由 `ANNIBALE_MODEM_IOC_OBSERVATION` 在真机读回，探针退出为 0。宿主的 arm64e 探针通过严格签名检查，设备读回的 SHA-256 与宿主产物一致。临时文件清理通过，设备在同一次开机继续运行。[只读 ABI](../../hackios-xnu-kernel/xnu/files/bsd/sys/annibale_modem_observation.h)

当前独立模式的原版设置与桌面留存未观察到原生 SIM PIN 输入入口。CoreTelephony 和 SystemStatus 注入路径读取状态，原版 CommCenter 接管仍待验收。现有 `anntouch` 通过命令行参数接收动作。原生 PIN 验证仍待确认对应界面及私密输入路径。[蜂窝状态读取](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/blob/ba09261/userland/src/inject/inject_cellular.inc) · [触摸命令入口](../../hackios-xnu-userland/userland/src/apps/anntouch.c)

后续 `ipa-ap-smr` 轮在 700 毫秒记录 MPSS `READY`。日志先记录 `10004003`，随后 `backboardd` 中止。第二个 SpringBoard 出现后，健康检查在 14.2 秒结束本轮，软件恢复后读到 `xnuloader`、`idle` 及空常驻区。本轮未取得运行态 Wi-Fi 读数。

原版 `Placement` 请求的 Mach 接收窗口为 32 毫秒。失败轮以服务发布任务入队为起点，超时记录在 105.139 毫秒，首次定时器任务进入在 372.349 毫秒。该轮留存仍缺同一笔请求的属性回调与 Mach 回应关联，回应缺失的原因待确认。

`p13-placement-ipc-r2` 同次开机健康运行 100.5 秒，留存只有一个 SpringBoard，GPU 继续提交。Wi-Fi 扫描成功，`en0` 链路活动并获得 IPv4 地址，IPv4 默认路由走 `en0`。只读快照再次确认主 GW 已选中 USIM，应用要求验证 PIN1，剩余 3 次。本轮未提交 PIN，NAS 仍在搜索（`reg=2`）。探针清理后设备保持健康运行。

该轮用户态 `Placement` 回调正常返回。实际载荷含内核诊断，留存中的内核追踪事件为 0 条。后续复核确认，该版检查服务进程名时误用了日志前缀。

`p13-placement-ipc-r3` 同次开机健康运行 100.4 秒，只有一个 SpringBoard。Wi-Fi 扫描通过，`en0` 链路活动，取得 IPv4 地址并承载 IPv4 默认路由。主 GW 仍绑定 USIM，应用要求验证 PIN1，剩余 3 次。本轮未提交 PIN，NAS 仍在搜索（`reg=2`）。

该轮内核分类记录 16 次尝试，均停在键筛选，`tracked=0`。用户态 `Placement` 回调正常返回，仍缺同一笔请求与 Mach 回应的真机关联。宿主回放复现了 16 个非目标请求耗尽分类额度，真机留存尚无法确定占用额度的是哪些请求。

`p13-placement-ipc-r4` 先记录 16 次非目标键筛选，随后精确匹配一笔 `Placement` 请求。同一序号下七个内核阶段均成功，时间以请求开始发送为起点。

| 阶段 | 相对发送起点（毫秒） |
| --- | ---: |
| 开始发送请求 | 0.000 |
| 请求发送完成 | 0.007 |
| 服务端收到请求 | 21.865 |
| 开始发送回复 | 21.955 |
| 回复发送完成 | 21.957 |
| 客户端收到回复 | 47.252 |
| 客户端接收完成 | 47.260 |

原版 32 毫秒接收窗口从客户端开始等待接收计时。这次关联覆盖一笔成功请求。失败请求的同序号时序见本节的 `physical-uim-mapping-plus-pas` 记录。该轮未复现接收超时或 `backboardd` 中止。设备健康运行 100.1 秒，只有一个 SpringBoard，Wi-Fi 扫描、`en0` IPv4 和默认路由均通过。

`p13-placement-wait` 在同一笔 `Placement` 请求中记录了客户端进入等待、接收期限和返回。实际等待 9.998 毫秒，接收期限为 32.0 毫秒，提前 22.002 毫秒返回。该轮观察 99.6 秒，只有一个 SpringBoard，Wi-Fi 扫描、`en0` 活动链路、IPv4 与默认路由均通过。

此轮的只读快照显示主 GW 已选中 USIM，应用为 `PIN_REQUIRED`，PIN1 剩余 3 次。NAS 仍在搜索（`reg=2`），`ready_interval=0`。探针清理后设备留在健康 iOS。本次成功覆盖一笔请求，前两轮 `Placement 10004003` 的失败请求仍缺同一笔收发时间线。[WMS 候选及 GLINK 回退记录](#7-语音和短信)

`physical-uim-mapping-plus-pas` 关联到同一笔失败的 `Placement` 请求。服务端收到请求后 34.101 毫秒才开始发送回复，超过客户端 32 毫秒接收期限 24.595 毫秒。客户端返回 `0x10004003`。服务端在这段时间执行了哪些工作、是否因调度等待，仍待确认。首笔观测到的 PAS 4 关闭由收尾触发，在客户端超时返回 15.727 秒后记录结果 `-3145800`。

23G90 的 IOKit 处理 `0x124fe` 时先调用 `copyProperty`，再经 `__IOHIDSerialize` 生成二进制属性列表并调用 `vm_read` 准备 Mach 回复数据。随后由 libdispatch 发送回复。这段处理的真机时间戳只有服务端收到请求和开始发送回复两处。用户态 `copy_return` 的编号未与内核请求关联，现有记录无法区分序列化、虚拟内存操作和调度等待各自耗时。

完成原厂采样后，设备使用同一 `p13-placement-wait` 模板重新进入 iOS。新开机观察 100.0 秒，只有一个 SpringBoard，Wi-Fi 扫描成功，`en0` 活动并取得 IPv4，IPv4 默认路由走 `en0`。

该次恢复开机的主、辅 GW 均未分配，槽 0 的 USIM 为 `DETECTED`，PIN 状态未知。NAS 仍在搜索（`reg=2`），`ready_interval=0`。

原厂采样后恢复的 Placement 载荷在同一次 iOS 开机观察至 692 秒。实载摘要与恢复开机时一致，桌面保持正常，`en0` IPv4 与默认路由仍有效。补读确认 MPSS 会话计数为 0，主 GW 未分配，PIN 状态和剩余次数未知，NAS 仍在搜索（`reg=2`），`ready_interval=0`。较早读到主 GW 已选及 PIN1 剩余 3 次的快照属于另一开机。

12 月 5 日注册复跑轮 `p13-reg-rerun-28abbda2` 使用单变量载荷（SHA-256 `6bb4e432…`，43717352 字节），仅内核换为 `28abbda2`（`9f8ab739…`），cmdline、辅助盘与启动卷与基线 `p13-nas-system-info` 轮逐字节一致，基线内核源提交 `7c947233`。MPSS 700 ms READY，`mpss_session=0`，观察期内无 SSR 或复位。[轮回执](../../out/p13-reg-rerun-28abbda2.NBsjIsKs/RESULTS.md)

本次开机 USIM 应用自 ~45 秒初始卡状态至 ~468 秒强制重查始终停在 `DETECTED`（`app_st=1`），主、辅 GW 均未预配，PIN1 从未被请求，凭据提交 0 次。POLL ioctl（`poll_rc=0`）后 `uim_ticks` 推进到 11228716046，有新卡状态应答，但调制解调器侧仍报 `app_st=1`、GW 未分配：停滞在调制解调器侧 USIM 应用初始化／GW 预配，非驱动缓存陈旧。UIM 端点存活（`uim_card=1 uim_err=0`），未撤销。NAS 在 POLL 前搜索（`reg=2`），POLL 重置缓存后实时 `modem_state=4` 未注册。基线轮旧内核 228 秒内达 `app_st=2`、GW 已分配、PIN1 剩余 3 次，本轮 ~468 秒仍 DETECTED 明显异常。[轮回执](../../out/p13-reg-rerun-28abbda2.NBsjIsKs/RESULTS.md)

Wi-Fi 回归通过（`en0` 活动、取得 IPv4、默认路由经 `en0`），预检三项复验（物理槽 0／逻辑槽 1、UIM config `automatic=0 halt=0` 打印、辅 GW 未分配）。设备留机健康，单一 SpringBoard，GPU 持续提交，电池温度 34 ℃。定因进行中：两类复位分离与候选触发源见 [离线分析](../../out/p13-mpss-reset-rca.CK4NTsDP/ANALYSIS.md)，本轮证据在 [回执目录](../../out/p13-reg-rerun-28abbda2.NBsjIsKs/RESULTS.md)。

USIM 停滞根因已确认：三开机自然实验显示 `app_st` 只随 modem/DTB 的 `PAS_MEM_SETUP` 窗口尺寸变化，根因为 `a41e9586`（baseband: size PAS setup from relocated MDT segments）把非 GSI reloc 镜像的 PAS 窗口从整段 carveout 收缩到 ELF image span，固件运行期尾部内存不再被覆盖。映射顺序补丁与 RMTFS `b31ddd52` 已按证据排除。修复 `2352ea53` 非 GSI 恢复整段 carveout、GSI 保持 image span，12 月 5 日单变量复测轮确认因果。[USIM 定因离线分析](../../out/p13-usim-fix.UuNzbuoe/ANALYSIS.md)

| 开机 | 内核源提交 | PAS_MEM_SETUP(modem) | 映射补丁 | app_st |
|---|---|---|---|---|
| 基线 nas-system-info | `7c947233` | `0xf600000` 整段 | 无 | 2 |
| 恢复轮 | `4a049b8b` | `0xf600000` 整段 | 有 | 2 |
| 复跑轮 reg-rerun | `28abbda2` | `0xe400000` 收缩 | 无 | 1 |

- 实测窗口（s005／s004 日志）：modem PAS4 基线 `sz=0xf600000 span=0xe400000`→复跑 `sz=0xe400000`；modem_dtb PAS38 基线 `sz=0x80000 span=0x1c000`→复跑 `sz=0x1c000`。收缩后加载镜像之外的固件运行期内存（modem 尾部 `0x1200000`、DTB 尾部 `0x64000`）不再被 `PAS_MEM_SETUP` 覆盖。
- 映射顺序排除：`refresh_card_after_mapping` 触发要求 `primary_gw==ASSIGNED`，复跑轮 `primary_gw=UNASSIGNED` 条件为假，且补发的是只读 `GET_CARD_STATUS`，无法推进调制解调器侧 `app_st`；恢复轮 `4a049b8b` 实为整段 PAS 且 cmdline 不同，三变量混合不能证明映射补丁修复。
- RMTFS 排除：`b31ddd52` 的部分加载拒绝未阻断 EFS，复跑轮 RMTFS OPEN/ALLOC_BUFF/RD(ufs)/WR(ram) 全 OK。
- 修复 `2352ea53`：非 GSI reloc 恢复整段 carveout 窗口（`setup_size=region_size`），GSI 保持 image span，尾部清零边界不变。宿主 10/10 成功、隔离 ARM64 整核链接 0 error，内核 `9f8ab739…`→`80c52c5d2dac2bdd51750c7a3f8ec7064667c8a4be60a66b3af0c71ec1a23395`（21356248 字节）。
- `PAS_MEM_SETUP` 的 TZ 语义（清零或 VMID 赋值）静态仍未完全确证，因果已由单变量复测轮真机确认：仅换内核 `80c52c5d`、cmdline 与基线 nas-system-info 逐字节一致，`app_st` 达 2 且 PIN／READY／注册全链路恢复。[修复与验证记录](../../out/p13-usim-fix.UuNzbuoe/ANALYSIS.md)

12 月 5 日 PAS 修复单变量复测轮 `p13-usim-pas-retest` 确认根因并完成 SIM／注册阶段验收。载荷 SHA-256 `c6f09c2d…`（43717352 字节，内核 `80c52c5d…`），cmdline、辅助盘与启动卷与停滞轮及基线轮逐字节一致。[复测回执](../../out/p13-usim-pas-retest.TGgz4GbM/RESULTS.md)

- 判据达成：`app_st=2`、主 GW assigned、PIN1 被请求剩余 3 次；PIN 经 Goal 绑定 adapter 一次提交 accepted，无 PUK／锁定风险。
- 同一 MPSS 会话：`app_state=7` READY、`ready_interval=18`、NAS `reg=1 ps_attach=1`、`rat=5G`、`mpss_session=0` 无 SSR，`uim_card=1 uim_err=0` 端点存活。
- 空闲保持：930.97 秒无主动 USB 命令窗口内附着 ID 跳变 0 次，注册保持约 983 秒且为同一 READY 区间；窗口内一次瞬时 `reg=2` 后恢复 `reg=1`，PS 附着未断。
- Wi-Fi 回归通过（`en0` IPv4 与默认路由保持）；留机巡检单一 SpringBoard、GPU 持续提交、34 ℃，设备留在已注册 iOS 运行态。
- 复位对照：本轮长时间无命令空闲未出现复位或 SSR；整机复位候选与探针设计另见 [复位离线分析](../../out/p13-mpss-reset-rca.CK4NTsDP/ANALYSIS.md)。

原版显示与接管、WMS／VOICE 业务和 WDS／IPA 数据收发按各自判据验收。通话、短信和移动数据实测仍缺少获准的受控对端。静默载荷恢复 Wi-Fi 的结果另见 [P3 连通性记录](2026-12-01-rca-p3-wifi-stability.md#10-p13-静默载荷的-wi-fi-连通性)。

### 9.5 MPSS 服务公告与复位对照

最初三轮切槽对照使用同一份启用 MPSS 只读诊断的载荷模板，SHA-256 前缀为 `0c58062c`。

| 环节 | 结果 |
|---|---|
| 首轮 UIM 与 NAS | 唯一实体 USIM 所在槽有效且空闲。主、辅 GW 均未分配，NAS 报告 `reg=2`。该轮未提交 PIN 或 WDS 请求。 |
| 首轮 GLINK 与 QRTR | GLINK 接收帧数由 217 增至 2299。节点 0 的服务 `0x29`、UIM、DMS 和 NAS 各公告一次，其他服务公告计数为 55。 |
| 首轮 RMTFS | UFS 实读计数为 8192，预读为 32768，零填充为 0。 |
| 改变原厂起点 | 同机从 B 槽启动原厂 Android，验证一次 PIN 后实体卡为 `LOADED`，WWAN 的 CS 和 PS 均为 `HOME NR`。返回同一 HackiOS 载荷后，首份卡状态显示主 GW 已选中该 USIM。新会话独立提交一次 PIN1，结果为 `accepted`。 |
| 被动观察窗口 | 90.205 秒内无主动 USB 命令，线缆保持原样。宿主读取枚举时观察到设备枚举变化。返回后为 `boot_a` 的新启动，PON 记 `PS_HOLD HARD_RESET`，PMIC fault 为 `none`。 |
| 验收范围与恢复 | 复位前的 USIM `READY` 与 NAS 注册均未确认，WDS Start 和 Stop 均未发送。软件回收后确认 `product: xnuloader`、`result: idle` 且常驻区为空。 |

上述被动观察轮在无主动 USB 命令的时段发生复位。历次复位的触发源仍待定位。

RMTFS 对照来自两轮启动。较早的一轮主 GW 已选，USIM 仍需 PIN。GLINK 接收稳定的一轮读到主 GW 未分配。两轮均打开 `modemst1` 和 `modemst2`，在首份 UIM 卡状态应答前完成三笔单向量读取和三笔 RAM 写入。两轮均记录 UFS 实读 8192 扇区、预读 32768 扇区，零填充、预读缺失和从 RAM 副本读回的计数均为 0。两轮旧日志均缺少逐笔区间和响应发送结果。

宿主在第二块预读注入 `EIO`。旧代码启用不完整的 RAM 副本，导致 UFS 恢复后仍从副本读到零。候选让当次写入返回失败，后续读取仍使用 UFS。再次提交写入后完整预读，并核对写入扇区和相邻未写扇区的读回结果。该故障由宿主用例复现。[RMTFS 实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_rmtfs.inc) · [宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-loader.py)

RMTFS v2 沿用 `mpss_diag=1`。与对照 `81b50553` 相比，载荷只更换内核，重链时只替换包含分类诊断的 `annibale_modem.o`。宿主回放覆盖匹配成功的 `0x002f` 应答、先到的有效 `0x0032` 通知、错误应答与 SSR。worker 在锁外输出收口时已分类的记录。[UIM 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-uim.py) · [RMTFS 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-loader.py)

- 对照 `81b50553` 的最后一次只读观察距同轮启动约 4009 秒，主 USIM 已选，仍为 `PIN_REQUIRED`，PIN1 剩余 3 次，NAS 搜索。结束这次开机后另启 RMTFS v2。新一轮观察 91.57 秒，桌面、GPU 和 `en0` IPv4 及默认路由检查通过。
- 新开机首份成功 `0x002f` 已选主 GW USIM，PIN1 未验证，辅 GW 未分配。该卡状态早于 DMS 上线。12 月 5 日 04:48，同次开机用经签名核验的只读探针复核。主 GW 仍指向目标 USIM，PIN1 剩余 3 次，NAS 为 `reg=2`，未建立 SIM `READY` 区间。
- 截至首份卡状态，分类累计 8 笔请求和 6 个向量，未达到采集上限。两笔打开及六笔读写的 QMI Result 与 QRTR 本地发送均成功。三笔 UFS 读取依次为 1、1、8190 扇区，三笔 RAM 写入各为 8192 扇区。
- `modemst2` 的两次写入命中同一区间，均与该分区先前的读取部分相交。`modemst1` 的写入与该分区两笔读取部分相交。记录只保留区段类别和区间关系。
- 新一轮的读顺序为 `modemst1/2/1`，写顺序为 `modemst2/1/2`。两轮历史启动分别得到主 GW 已选和未分配，读写顺序均为 `modemst1/2/2`、`modemst1/2/1`。请求顺序不足以区分这两种 GW 状态。历史日志缺少逐笔区间和发送结果，首次绑定来源仍待确认。
- 05:30 复核实载 `161f0ae6`，确认仍是同一次开机。按宿主时钟，距启动约 47 分 20 秒，距 04:48 的只读快照约 42 分 17 秒。运行日志保留一个系统 shell 连接、四条 GPU 帧记录和一条 MPSS SMP2P `READY` 记录，未见 SSR、FATAL、GPU 停收或内核 panic。早期 RMTFS 记录和 MPSS 重启计数已超出这份日志的覆盖范围，窗口外的复位情况仍未知。

后续从原厂实体卡 `LOADED`、CS 和 PS 均为 `HOME NR` 的状态返回同模板载荷。HackiOS 提交一次 PIN，结果为 `accepted`。

| 环节 | 结果 |
|---|---|
| 低频 loader 观察 | 约每 18 秒读取一次 `getvar result`，五次均为 `running`。约 90 秒后仍为同一开机，USB 枚举未变。该轮未捕获 `hung-held` 或 `firmware-fault`。 |
| 同区间注册 | 主 USIM 建立 `READY` 区间 18。NAS 端口 78 先应答 `reg=2`，序号 24、25 的主动指示报告 `reg=1`，随后事务 6 的匹配应答确认 `reg=1`、5G。 |
| 退网与跟进 | 同一 `READY` 区间内，端口 78 的序号 28 主动指示报告 `reg=2`。此后四分钟观察窗口内六次低频读取均为 `modem_state=4`（`QMI_READY`），未见重新注册。WDS 未启动，设备保持在健康的 iOS 桌面。 |

按 MPSS 重新鉴权后的首份 UIM 记录复核同模板三轮。原厂以 `PIN_REQUIRED` 结束的一轮，返回后主、辅 GW 均未分配。原厂完成 `LOADED`、`HOME NR` 的两轮，返回后首份记录均显示主 GW 已选中。

另两轮分别使用 `modem_nas_system_info=2` 和 `modem_uim_config=3`，原厂起点也为 `LOADED`、`HOME NR`，返回后仍是主、辅 GW 均未分配。现有切槽对照仅确认各轮观察到的状态，首次绑定的触发条件和因果关系仍待确认。[退网查询候选](#96-退网查询候选的真机验收范围) · [临时 WDS Bind](#6-apn-与移动数据) · [原厂采集判据](#93-原厂预配记录的采集条件)

`p13-mpss-r4-carrier` 组合候选通过真机冷启动。PAS 38 和 PAS 4 的鉴权均返回 `rc=0`、`res1=0`，MPSS 在 700 毫秒进入 `READY`。同次开机通过 Wi-Fi 链路、`en0` IPv4 和默认路由检查。末次 UIM 记录显示主、辅 GW 未分配，NAS 仍在搜索（`reg=2`）。

正常软件温返回时，PAS 4 的 `SHUTDOWN` 返回 `rc=4291821496`（`0xffcfffb8`）、`res1=0`，留存未见 PAS 38 关闭结果。Loader 记录 `reason=3`、`device=4`，进入 `returned-held`，清洁温返回未通过。软件复位后读到 `xnuloader`、`idle` 及空常驻区。该组合的真机 SSR 尚未验证。

本次组合候选的 PAS 4 返回值先出现在运行日志，又随附加的内核消息缓冲区收录，两行对应同一次调用。较早的 `ipa-ap-smr` 和 `ipa-bcm-vcd` 轮也留下相同的 PAS 4 返回值，两轮随后都记录 PAS 38 关闭成功。

`p13-mpss-stop-trace` 在宿主发出 `oem stop` 前观察到自然 SSR。SMP2P `slave-kernel` 从 tick 264 的 `0x106` 变为 tick 408 的 `0x107`，FATAL 置位，两次头部 `flags` 均为零。SMEM 421 记录 `dmm_load_module_v() - dlw_open failed`，失败模块和 `crypto_ddr` 是否相关仍待确认。

SSR 的 PAS 4 关闭只调用一次，返回 `-3145800`（`0xffcfffb8`）、`res1=0`，内核将事务标为 `MODEM_PAS_HELD`。PAS 38 未调用，MPSS 未重启。随后 `oem stop` 读到 `HELD` 并跳过正常停机，最终回收也未取得 PAS 所有权。Loader 返回 `reason=3`、`device=4`，软件复位后为 `xnuloader`、`idle` 且常驻区为空。

历史留存缺少 WAITQ 睡眠、唤醒及恢复调用的记录。`-3145800`（`0xffcfffb8`）的来源和是否属于 WAITQ 仍待定位。[Linux WAITQ 处理](https://github.com/torvalds/linux/blob/v6.14/drivers/firmware/qcom/qcom_scm-smc.c?plain=1#L93-L117)

PAS 4 关闭的 `rc` 和 `res1` 取自 SMC 的 `x0` 和 `x1`。`0xffcfffb8` 的有符号值为 `-3145800`，项目仅将 `0`、`-1` 至 `-5` 判为已结束。MiCode 以 `x0=2/3` 识别 WAITQ 睡眠和唤醒。通用错误映射将未知原码归为 `-EINVAL`，普通 errno 丢失原码。[WAITQ 路径](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/firmware/qcom_scm-smc.c?plain=1#L139-L165) · [状态与错误映射](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/firmware/qcom_scm.h?plain=1#L232-L259)

K90 原厂设备树在 modem remoteproc 节点声明 `crypto_ddr`，SCM 节点没有独立的 `interconnects` 属性。`qcom_q6v5_init` 取得该路径，由 `qcom_q6v5_pas_set_bw` 提交带宽请求。[K90 设备树](data/annibale.dts.gz) · [带宽路径](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/remoteproc/qcom_q6v5.c?plain=1#L706-L713) · [带宽请求](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/remoteproc/qcom_q6v5.h?plain=1#L54-L65)

`adsp_stop` 在关闭 PAS 4 前投票，两项 PAS 都关闭后撤票。[原厂关闭函数](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/remoteproc/qcom_q6v5_pas.c?plain=1#L1060-L1089)

未发布的 `p13-mpss-crypto-stop-device` 候选以 `modem=3` 冷启动，PAS 38 和 PAS 4 鉴权均返回零，MPSS 在 700 毫秒进入 READY 并建立 GLINK。设备健康运行 99.5 秒后，宿主通过 `oem stop` 发起正常停机，收到匹配的 SMP2P ACK 并读回 STOP 已清除（`ack=1 cleared=1`）。

软件确认 `crypto_ddr` 申请完成后进入 PAS 4，返回 `-3145800`（`0xffcfffb8`）、`res1=0`。带宽申请只确认通过软件门槛，硬件状态仍缺独立读回。本轮未进入 PAS 38 关闭或撤票。Loader 以 `reason=3`、`device=4` 保留资源，软件复位后为 `xnuloader`、`idle` 且常驻区为空。清洁温返回和自然 SSR 恢复仍待验收。

后续未发布的 `p13-mpss-ssctl-stop-device` 冷启动正常，MPSS 在 700 毫秒进入 READY，Wi-Fi 同次通过。宿主通过 `oem stop` 发起停机，匹配的 SSCTL 应答及就绪条件均通过（`outcome=3`）。本轮留存无法区分就绪来自 QMI READY 通知还是 SMP2P bit 7。宿主已覆盖应答匹配、SMP2P fallback、SSR 取消和 PAS 前的代际复查。

同轮通过 `crypto_ddr` 软件门槛后，PAS 4 仍返回 `-3145800`、`res1=0`。流程未进入 PAS 38 或撤票，loader 以 `reason=3`、`device=4` 保留资源，软件复位后回到 idle。清洁温返回仍待验收。

`p13-mpss-mdt-span-device` 的单变量候选在真机按同版 MDT 长度完成 `MEM_SETUP`。PAS 38 的 `modem_dtb` 为 `0x1c000`，PAS 4 的 `modem` 为 `0xe400000`。两项鉴权均返回 `rc=0`、`res1=0`。MPSS 在 700 毫秒进入 `READY`，同次 Wi-Fi 通过链路、`en0` IPv4 和默认路由检查。

同轮 `oem stop` 收到匹配的 SSCTL 应答并确认就绪（`outcome=3`）。PAS 4 关闭仍返回 `-3145800`、`res1=0`，未进入 PAS 38 关闭或撤票。Loader 保留资源（`reason=3`、`device=4`），软件恢复后读到 `xnuloader`、`idle` 及空常驻区。

12 月 5 日的候选实载 `08e61f32` 以 `0a0cd286` 为基线，只更换包含 `5c82a954` 的内核。辅助盘、启动卷与启动参数模板均沿用基线。

基线按计划正常停机。候选在 Placement 报错 `10004003` 并启动第二个 SpringBoard 后触发安全停机。两轮终态均为 `returned-held`，日志记录 PAS 4 返回 `-3145800`、`res1=0`，未见 PAS 38 关闭记录。候选的正常停机及自然 SSR 仍待真机验收。

两轮均先保存原始终态与串行日志，再分别软件复位。重新枚举后均确认 `product=xnuloader`、`result=idle`、常驻区为空且 A 槽重试预算充足。回退实载 `f6d829d9` 观察 91.83 秒，Wi-Fi `en0` 的 IPv4 地址和默认路由检查均通过，设备留在 iOS。

候选实载 `08e61f32` 和回退实载 `f6d829d9` 的实际命令行各为 859 字节。移除由运行器写入的 UTC `boot_epoch` 后，命令行逐字节一致。两轮 MPSS 均在 700 毫秒报告 `READY`。

| 观察点 | 候选 `08e61f32` | 回退 `f6d829d9` |
| --- | --- | --- |
| 首份匹配的 UIM `0x002f` 应答（事务 3） | 主 GW 已选中槽 0 的 USIM 应用 0，`app_st=2`，PIN1 未验证。辅 GW 未分配 | 主、辅 GW 均未分配。槽 0 的 USIM 应用 0 仍为 `app_st=1`（`DETECTED`） |
| DMS 上线后的匹配应答（UIM 事务 7） | 主 GW、应用状态与事务 3 一致 | 主、辅 GW 及应用状态与事务 3 一致 |
| 首份 NAS 应答 | `reg=2`，`READY=0` | `reg=2`，`READY=0` |

两轮均先处理 DMS `mode=5`，之后收到 UIM 事务 3，再收到 DMS SET 成功应答。DMS 的接收回调在打印 `mode=5` 后提交 SET，SET 应答通过当前端点和在途事务匹配。日志约束 AP 提交与应答次序，MPSS 何时执行上线请求仍未知。之后 DMS GET 报告 `mode=0`，两轮都重查卡状态并收到 UIM 事务 7。[DMS 调用与应答路径](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)

两轮的 RMTFS 记录均在首份有效 `0x002f` 应答处截止，累计 8 笔请求和 6 个向量。先打开 `modemst1` 和 `modemst2`。UFS 依次从 `modemst1/2/1` 读 1、1、8190 扇区，RAM 副本依次向 `modemst2/1/2` 写 8192 扇区。两轮逐笔的区段分类、重复与交叠标志及 QMI Result、QRTR 本地发送结果相同。诊断未采集逐笔耗时或介质内容。[RMTFS 采集范围](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_rmtfs.inc)

以本轮首笔 NAS 查询发出为起点，候选和回退分别在 607212 和 605181 ticks 后记录 UIM 事务 3 的应答。

回退的 07:02 签名只读快照属于 `f6d829d9` 的同一 MPSS 会话。缓存仍显示主 GW 未分配，NAS 最新通知为搜索，`READY=0`，PIN1 剩余次数未知。缓存的 UIM 时间比事务 7 的日志时间晚 114 ticks，符合该事务更新快照的顺序。§9.7.1 的 06:20 签名只读快照属于基线开机 `0a0cd286`。

两轮首次 GW 差异在 UIM 事务 3 的应答中已经存在。所见 DMS 顺序和 RMTFS 分类均无法决定选卡来源。下一次须在首次预配决定前取得现有原厂 QCRIL 或 DIAG 留存，覆盖触发入口及订阅启用决定，再将 AP 的 `0x0038` 请求与匹配结果关联至首份已绑定 UIM 应答。[原厂日志与接口判据](#93-原厂预配记录的采集条件)

`p13-tftp-ce0` 在真机只读 CMD_DB，确认 `CE0` 的 `unit=7935`、`width=8`、`VCD=6`。同次开机的 PAS 38 `AUTH_AND_RESET` 返回 `rc=2`，`res1` 非零，未见 MPSS READY 或 GLINK 上线。软件回收经过 `returned-held`，复位后读到 `xnuloader`、`idle` 及空常驻区。该返回码的含义见[§9.26](#926-安全世界的等待队列)。

`p13-scm-irq-observation` 冷启动时，PAS 38 和 PAS 4 的鉴权均返回 `rc=0`、`res1=0`。MPSS 在 700 毫秒进入 READY，随后建立 GLINK。同次开机通过 Wi-Fi 扫描、`en0` IPv4 及默认路由检查，设备健康运行 99.7 秒并留在 iOS。本轮未触发 WAITQ 观测条件，`INTID 994` 的中断投递仍待确认。

同次开机的只读快照确认主 GW 已绑定，USIM 仍需验证 PIN1，剩余 3 次。NAS 处于搜索状态（`reg=2`），尚未建立 SIM `READY` 区间。

`p13-drv2-scm-device` 冷启动时，Goodix 未确认供电，UFS 的 CX/MX 投票返回 `0/0`，带宽请求失败。PCIe 首笔 `ldof1` 投票未确认，系统进入桌面时没有 `en0` 或 IPv4 默认路由。同轮 PAS 38 和 PAS 4 鉴权均返回零，MPSS 在 800 毫秒进入 READY 并建立 GLINK。软件复位后 loader 回到 idle。

失败轮启动快照 `s001` 的第 290–291 行确认 DRV2 3.8 有 8 个 TCS，每槽物理容量 `NCPT=16`。第 298 行的 TCS0 空闲，仍保留 UEFI 的触发位和 7 条 DDR 命令。宿主回放复现了旧候选在提交前拒绝该状态。继承槽接手及在途请求保留通过宿主回归和 ARM64 链接。

恢复 `p13-scm-irq-observation` 基线后，PCIe 进入 L0，MHI 和 ath12k 启动，Wi-Fi 扫描、`en0` IPv4 和默认路由均通过。观察 100.3 秒后设备留在 iOS。

`p13-drv2-wifi-restore-device` 的留机回查与此前确认 PIN1 的快照分属两次开机。基带已发生一次自然 SSR，PAS 4 关闭返回 `-3145800`、`res1=0`。基带随后保持关闭。只读快照返回 `ready_interval=0`，当前主 GW、SIM READY 和 NAS 注册均记为未知。

第三轮 `p13-drv2-irq-clear-device` 使用 IRQ 清除修订版，通过正常冷启动。Goodix 确认 1.8 V 供电并就绪。UFS 的 CX/MX 投票均成功，系统从原 UFS 根卷启动。PCIe 确认首笔 `ldof1` 投票并进入 L0，随后 MHI 和 ath12k 就绪。

同轮 ADSP 在 460 毫秒进入 READY。MPSS 的 PAS 38 和 PAS 4 鉴权均返回零，MPSS 在 700 毫秒进入 READY 并建立 GLINK。Wi-Fi 扫描、`en0` IPv4 和默认路由通过。设备健康运行 100.1 秒，末次 CPU 温度读数为 42.6 °C 和 43.8 °C，留在 iOS。本轮未观察到实际 TCS 超时或竞争，仍待真机验证。

第三轮 RFFE 模块 TFTP 对照记录五笔读取请求，均命中文件且 `OACK` 成功。四笔收到末块 `ACK`，一笔在 `OACK` 后由客户端以结果 `9` 结束。第四笔发送第 2 块返回过一次 `35`，随后同一块发送成功，客户端最终确认第 6 块。

对照轮健康运行 99.9 秒，未观察到自然 FATAL 或 SSR。留存时间对应宿主首次采到该记录的快照，逐事件固件时间仍缺。当前无法将这些读取与失败轮的 `dlw_open` 关联。

忽略来源端口编号，Wi-Fi 恢复轮、`p13-mpss-stop-trace` 和上述健康对照的前 18 笔 TFTP RRQ 一致。Wi-Fi 恢复轮最后一笔请求 `rffe_pid0x83a_1_02.mbn`，`rsize=76356`、`seek=126976`，命中只读文件。留存缺少这笔读取的完成信息。另两轮随后都记录了第三个文件 `rffe_pid0x839_40.mbn` 的首笔请求。

两轮发生自然 SSR 的留存均记录 `rx_nomem=1`。Wi-Fi 恢复轮的计数记录晚于 FATAL，`p13-mpss-stop-trace` 轮早于 FATAL。健康对照读到 `rx_nomem=0`。旧路径的宿主故障注入确认分配失败会让 GLINK 消耗该帧并归还 intent，QRTR 未收到该帧。真机缺少丢帧的类型、端口和发生时点，`dlw_open` 的触发原因仍待确认。

GLINK 接收修订版让 QRTR 在同步回调期间直接读取 worker 的重组缓冲。宿主回放通过单次和持续的接收分配故障注入、分片重组、两种 intent 回收及回调内同步回发。[GLINK 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-loader.py)

`p13-drv2-glink-rx` 真机轮在 700 毫秒进入 MPSS `READY`，随后建立 GLINK。同次开机通过 Wi-Fi 扫描、`en0` IPv4 和默认路由检查。99.8 秒观察期内，八次 GLINK 采样的 `rx_nomem` 均为 0，未见 FATAL 或 SSR。

该轮五笔自然 TFTP 请求均命中文件，`OACK` 均发送成功。四笔收到末块 `ACK`，一笔在 `OACK` 后由客户端以结果 `9` 结束。第四笔发送第 2 块返回 `35`，同一块随后重传成功。

同次开机的只读快照显示主 GW 未分配，未建立 SIM `READY` 区间，NAS 仍在搜索（`reg=2`）。设备留在健康的 iOS 桌面。

### 9.6 退网查询候选的真机验收范围

- 新增独立参数会使启动命令行超过 861 字节限制。候选沿用 `modem_nas_system_info`，用值 `2` 选择退网查询。标准启动入口生成的命令行为 859 字节，真机实际命令行确认了 `modem_nas_system_info=2`。
- 本轮从原厂 B 槽的 `LOADED`、`HOME NR` 状态切回 HackiOS。当前 MPSS 上的 UIM、DMS、NAS、WDS 均已发现，物理槽 0 有效且空闲。
- 同次开机的观察窗口和回收前读数中，主、辅 GW 均未分配，唯一 USIM 为 `DETECTED`，NAS 保持 `reg=2`。该轮未提交 PIN 或 WDS 请求，退网查询未达到触发条件。
- 软件回收后确认 `product: xnuloader`、`result: idle` 且常驻区为空。

已通过的同会话 5G 注册见 §9.4 和 §9.5。退网查询仍需在同一 MPSS 会话内先确认 USIM `READY` 和 NAS 已注册，再在该 `READY` 区间捕获自然退网、触发查询及匹配的应答。

### 9.7 DMS 上线后的 UIM 重查

宿主运行生产接收路径时，复现了 DMS 失败应答误触发 UIM 重查。旧路径把失败后的初值 `mode=0` 用作上线判据，提前消耗该会话的重查机会。修复后，独立模式仅在当前 MPSS DMS 端点对待处理 GET 的消息和事务返回匹配的成功 `mode=0` 时，安排 UIM 重查。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py)

宿主也验证了 DMS 或 UIM 端点变化及 MPSS SSR 后重置重查状态。后续匹配的上线应答可再次安排重查，迟到的旧应答被丢弃。SSR 恢复目前由宿主用例覆盖。

实体 SIM 冷启动时，首次 UIM `EVENT_REG` 记录为 `res=0 err=0`。主 GW 随后显示已指向所选 USIM，早于当前 DMS 端点匹配的 `mode=0` 应答。同一开机随后记录到同掩码 UIM 重注册的 `res=1 err=26`（`NO_EFFECT`），符合重复注册的表现。之后是物理槽状态和 `0x002f` 卡状态。

两轮健康 Placement 开机的首次事件注册均成功，随后均收到卡状态通知。主 GW 已选和双 GW 未分配的差异仍需追查首次选择来源。

宿主通过生产 QRTR 回调复现了首次 `EVENT_REG` 返回临时错误后停止注册。候选独立管理注册和卡状态事务。成功应答省略掩码时沿用原格式，有掩码时须涵盖卡状态和物理槽位两类通知才算完整。重试成功后安排一轮只读刷新，先等已在途的状态应答。临时发送失败最多尝试三次，已提交的槽位查询继续等待原应答。首次正常注册成功沿用原启动查询次数。[UIM 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py)

随后从已验证的 `aee5369` 辅助盘载荷出发，仅替换含注册修复的内核。冷启动后当前 UIM 端点的首个 `EVENT_REG`（`0x002e`）应答匹配，`res=0 err=0`，随后收到 `0x002f` 卡状态应答和 `0x0032` 通知。同次开机桌面和 Wi-Fi 保持正常 93.08 秒，`en0` 有 IPv4 地址和默认路由。

本轮主辅 GW 均未分配，NAS 仍在搜索（`reg=2`），未建立 `READY` 区间。注册拒绝、重试和恢复后的状态刷新仍由宿主验证。

普通 UIM 日志省略事务号，槽位记录未区分查询应答与主动通知。真机验收覆盖这次冷启动的事件顺序，首次 GW 绑定来源仍未知。

- `aee5369` 辅助盘的 UIM v3 单变量轮继续留在同一次开机。按主机时钟，从本轮载荷更新 `boot_epoch` 到保存后续读数约 17 分 15 秒。只读观察仍显示主 GW 未分配、NAS 搜索和 `READY=0`，同次 `en0` IPv4 和默认路由正常，留存日志未见 SSR。
- 随后完成 §9.3 的原厂只读采样，再用 UIM v3 模板重新启动 iOS。新开机健康观察 91.98 秒，系统 shell 保持一个，GPU 有提交，`en0` 的 IPv4 和默认路由均通过。设备留在 iOS。
- 同次恢复开机以 `O_RDONLY` 读回蜂窝状态，实载摘要以 `81b50553` 开头。主 GW 已自然选中并确认目标 USIM（`target_confirmed=1`），状态为 `PIN_REQUIRED`，PIN1 剩余 3 次。NAS 仍在搜索（`reg=2`），未建立 `READY` 区间。探针读回匹配，临时文件清理通过。同次开机另做了[设置首屏复核](#31-设置中的蜂窝网络入口)。
- 同一载荷开机约 61 分 49 秒后再次只读检查，主 GW 仍指向已确认的 USIM，状态仍为 `PIN_REQUIRED`，PIN1 剩余 3 次。MPSS 会话计数和 UIM、NAS 状态时间戳均与前次快照一致。末次读数仍为 `ready_interval=0`、NAS 搜索（`reg=2`）。
- 本次留存的健康日志片段记录了一次系统 shell 连接和五条 GPU 帧记录。该片段未见 panic、MPSS FATAL 或 SSR。探针清理后 loader 仍报告 iOS 在运行。

原 v3 留机轮与恢复轮分属两次开机。首次主 GW 选择的触发条件仍待确认。

`p13-scm-irq-observation` 和 `p13-drv2-glink-rx` 分属两次开机，首份 UIM `0x002f` 均早于当轮 DMS `mode=0`。前一轮的主 GW 已指向槽 0 的 USIM 应用 0，应用要求验证 PIN1。GLINK 接收修订轮的主、辅 GW 均未分配，USIM 为 `DETECTED`。两轮在 DMS 上线后的 `0x002f` 重查均保留各自的主 GW 状态。

宿主回放复现了 UIM 同端点重复公告清除在途 `GET_CARD_STATUS` 事务，工作线程随后重发查询并覆盖原事务。修复后，已选节点和端口再次公告时按 NAS 的处理直接返回，原应答仍可匹配。实际端点替换及 SSR 恢复继续触发查询，SSR 前的迟到应答仍会丢弃。[接收路径](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c) · [公告与轮询回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py)

六项宿主回归及 ARM64 整核链接通过。该时序仍待真机验证，冷启动时主、辅 GW 未分配的原因仍未知。

#### 9.7.1 槽映射与 READY 补查

- 宿主回放复现了两种漏查。卡状态应答先于物理槽位应答时，旧路径在确认映射后没有再查卡状态。内核确认主 USIM 为 `READY` 后，收到同槽同应用的状态通知即撤销旧观察，普通独立 trace 和受控手动 WDS 的工作线程都未发起补查。
- 槽映射晚到且卡状态查询已结束时，工作线程补发一笔 `0x002f`。DMS 已安排的新卡状态查询可用于确认。有效卡状态通知撤销旧观察后，现有轮询重查槽位和卡状态。通知后发出的卡状态查询须收到匹配应答，确认主 USIM 仍为 `READY`、槽位有效且空闲，才建立新区间并重新查询 NAS。[UIM 与 NAS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py)
- 七组基带宿主测试和隔离 ARM64 整核链接通过。回放覆盖卡状态先到、在途查询复用、重复通知、端点更换及 SSR。两种补查模式的 PIN 和 WDS 请求计数均未增加。[观察与补查用例](../../hackios-xnu-kernel/tools/tests/annibale-modem-nas-observation.fixture.c)
- 以 RMTFS v2 实载 `161f0ae6` 为基线，试验载荷 `0a0cd286` 只更换包含槽映射补查和分类日志的内核。冷启动健康留机 91.62 秒，Wi-Fi `en0` 的 IPv4 地址及默认路由均通过。
- 首条物理槽位记录早于同一 UIM 端口 93 的两笔卡状态应答，事务号分别为 3 和 7。留存未见槽映射晚到或补查标记，第二笔应答的请求来源仍待确认。
- 当轮启动日志显示主 GW 已选中 USIM，仍需验证 PIN1。12 月 5 日 06:20，同一实载用签名核验通过的只读探针确认目标 USIM，PIN1 剩余 3 次，NAS 为 `reg=2`，`READY=0`，MPSS 会话计数为 0。探针清理后系统继续运行。整合的 `READY` 通知补查仍由宿主和 ARM64 构建覆盖。
- 12 月 5 日 06:45，核对 `boot_epoch` 与实载参数，确认 `0a0cd286` 仍在同一次开机，已运行 29 分 21 秒。基带为 `QMI_READY`（`modem_state=4`），电池 33 °C，日志中最近一组 CPU 域最高温度为 41.1 °C。单份滚动日志留有一次系统 shell 连接和 265 条 GPU 帧记录，未见 SSR、内核 panic 或 GPU 停收。日志未保留 MPSS 重启计数或 UIM/NAS 分类记录，窗口外的复位情况未确认。
- 真机须在同一 MPSS 会话核对物理槽映射、补发的卡状态查询及其匹配应答，再确认新的 `READY` 区间及匹配的 `0x0024` 应答。普通 UIM 日志省略事务号。查询与应答无法关联时，该段补查时序记为未确认。
- `0x0024` 分别报告注册状态和 PS Attach。历史 `reg=1` 记录未保留 PS Attach，较早的 `0x004d` `domain=0` 属于搜索时段。`0x004d` 仍为每次开机最多一次。PS 附着须在当前有效 `READY` 区间用匹配的 `0x0024` 应答核对。[Serving System 字段](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-nas.json#738) · [历史注册记录](#94-12-月-4-日的实体卡与注册读数)
- 独立诊断仅在确认主 GW `READY` 的区间内，从当前 MPSS 的匹配 `0x0024` 应答或有效通知记录 `ps_attach`。宿主回放核对了 `0`（未知）、`1`（已附着）和 `2`（未附着），以及异端点、过期事务和无效字段的处理。真机尚待在同一 `READY` 区间取得匹配应答中的 PS Attach 读数。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py)

### 9.8 NAS 制式与 CoreTelephony 显示

- 旧内核会把未知制式映射为 LTE，Signal Info 也能覆盖 Serving System 的制式。修复后，内核仅从通过校验的 Serving System 应答或通知发布制式，分别记录 `Unknown` 和 `None`。信号消息继续独立更新测量值和格数。[NAS 接收路径](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_nas.inc)
- 旧 CoreTelephony 路径在基带仍搜索时即可返回 NR。仅当同一内核快照确认 USIM 为 `READY`、网络已注册且制式可映射时，适配才提供项目制式值。[用户态回归](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/blob/ba09261/tools/tests/test-cellular-service-state.py)
  - `currentRadioAccessTechnology` 优先采用快照中的合格制式，取不到时调用系统原方法。
  - `serviceCurrentRadioAccessTechnology` 优先返回系统原方法的非 `nil` 字典。原值为 `nil` 时才尝试用合格快照生成字典。
- `CTCarrier.allowsVOIP` 描述运营商是否允许在其网络使用 VoIP，用户态修订保留系统原 getter。主 USIM 已选、等待 PIN1、QMI 就绪且 NAS 搜索的宿主回放确认原方法的 `false` 和 `true` 均可读回。宿主回归及隔离 arm64e 库构建和严格签名检查通过。真机尚待只更换该库复核载入和 getter 返回。普通电话仍按 §7 的 QMI、受控对端和双向音频判据验收。[用户态实现](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/blob/ba09261/userland/src/inject/inject_cellular.inc) · [宿主回归](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/blob/ba09261/tools/tests/test-cellular-service-state.py)
- 10 项宿主检查、91 项 QMI 检查和 ARM64 整核链接均通过。用户态候选为 arm64e，ad hoc 签名通过。以 `c8f0b97` 发布辅助盘为基线，比对除卷根目录外的 738 个条目，只有 `libannibale-app.dylib` 被替换。
- `189d036` 的真机载入轮只更换辅助盘。同次开机的唯一 `systemstatusd` 进程已映射该库。读回映射路径指向的文件，其 SHA-256 与候选一致，严格签名检查通过。
- 该载入轮早期读到主、辅 GW 均未分配，NAS 为 `reg=2`。实机 CoreTelephony 方法返回值仍待验证，设备保持在健康的 iOS 桌面。
- 新内核真机轮的 NAS 保持 `reg=2`，Serving System 先后报告 `None`、LTE、5G。最后的 Serving System 制式与同一开机的实时 5G 读数一致，信号为 0 格。该轮尚未取得已注册状态下的制式读数。
- 同次开机验证 PIN 后，主 USIM 进入 `READY` 区间 18。NAS 事务 3 的匹配应答和后续指示均为 `reg=2`、5G。序号 24、25 依次记录 NAS 和 UIM 端点失效，序号 26 记录 MPSS SSR。随后设备复位，已软件恢复至空闲 loader。

### 9.9 连续 MPSS SSR 的 FATAL 识别

- 宿主回放生产 SSR 路径，复现了连续两次 FATAL 的漏报。MPSS 重启过程已观察到新的 `READY` 且 `FATAL=0`，worker 未采到这段低电平，旧缓存仍保留第一次的 FATAL，后续 FATAL 上升沿无法识别。
- 修复仅在本次重启确认新的 `READY` 且 FATAL 已清除后，重置 worker 缓存的 FATAL 位。6 组 SSR 宿主检查及 ARM64 整核链接通过。[SSR 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)
- 真机冷启动在 700 毫秒观察到 MPSS `READY`。同次启动完成初次 UIM 事件注册和槽位读取，并收到注册前 WDS `0x00b0`、`0x0049` 的匹配应答。主、辅 GW 均未分配。
- 观察到第二个 SpringBoard shell 后按健康规则软件回收。该轮未出现 SSR，连续 SSR 仍待真机验证。先前 FATAL 的触发源与整机复位原因仍未知。

### 9.10 12 月 5 日离线恢复

第二轮真机记录中，Sahara 通道打开 16 次，队列积累 16 帧，收到的字节数为零。工作树中的基带桥允许两个连接共享同一通道。宿主用例跑通了首次打开、另一连接读取 Hello、写入 HelloResponse 和读取 ReadData。最后一个连接关闭后重新打开 Sahara 时，桥会清理上次传输积存的帧，再发送新 Hello。[第二轮真机读数](../../out/cellular-ui-bb1-fix-run-q1qj8dd2/RESULTS.md)

旧报告的 54 项成功、5 项失败来自内核的一批定向测试。在干净的内核提交 `e74ec482` 上单独复跑这 5 项，只有 `test-annibale-bb-read.py` 成功。叠加交接补丁后，这项测试在编译 C++ 测试桩时失败，运行期断言尚未执行。[基线对照](../../out/p13-host-recovery.yDKoZPlP/committed-baseline.log)

| 上轮失败项 | 复核结果 |
|---|---|
| `test-annibale-bb-read.py` | 测试桩缺少 `fOpen`，仍引用通道的 `owner`。按共享打开语义更新用例后，还需修正连接取消与读操作交错的情况。 |
| `test-annibale-cpufreq.py` | 干净提交的测试桩就缺少串口日志状态和函数声明，包括 `disable_serial_output` 和 `loader_log_line`。 |
| `test-annibale-audio-intents.py` | 干净提交导出的接收函数引用了测试桩未声明的 `adsp_ipcrtr_request_open` 等符号。 |
| `test-annibale-mic.py`、`test-annibale-mic-transport.py` | 两个测试在干净提交上均因测试桩缺少 `mic_v41` 和 `mic_swr_master_on` 等依赖而编译失败。 |

每个连接在取消或关闭时更新自己的读序号。最后一个打开者关闭时，通道同时更新通道读序号。同步读被唤醒、异步读准备完用户内存后都核对这两个序号。宿主测试分别移除两处序号更新，两个变异版本都在断言处失败。QMI/QRTR 宿主入口补入 MPSS 服务发现计数接口，92 项检查全部成功。

顶层 `tools/run-host-tests.py` 在修改前后运行了相同的 245 项。修复后 220 项成功、14 项跳过、11 项失败。逐项比对结果，`test-annibale-bb-read.py` 和 `tools/qmi-test/run.sh` 从失败变为成功，其他 243 项结果相同。5 项定向检查覆盖共享读、Sahara、SMMU 路由、数据面探针和 QMI。上轮派发真机前只核对了定向成功数，遗漏了 `bb-read`。下轮派发前须核对整套退出码、失败名称和关联日志。[修改前](../../out/p13-host-recovery.yDKoZPlP/before.log) · [最终全套](../../out/p13-host-recovery.yDKoZPlP/final-suite.log) · [定向结果](../../out/p13-host-recovery.yDKoZPlP/final-targets.log)

12 月 5 日重新启动原厂 Android 后，系统报告 `PUK_REQUIRED,ABSENT`，锁屏显示还可尝试 10 次。已授权的 ADB 在锁屏状态下完成了原厂资料采集。该采集流程直接使用 ADB。恢复实卡后，先在同一基带会话中重新确认 USIM 就绪和注册，再按各项授权验收短信、语音和数据。[原厂观测与复位记录](../../out/p13-dpa-observe-q3gwqxe6/RESULTS.md)

事故日志记录了一次 `android_unlock.py` 调用。该版本唤醒和划屏后按固定延时向前台输入密码、发送回车，提交前未核对 SIM 与输入框状态。脚本随后读到 `deviceLocked=1`，因屏幕已唤醒仍以 0 退出。观测轮报告将锁卡归因于设备密码误入 SIM PIN 控件。现存命令记录无法逐次还原三次 PIN 尝试。

解锁工具现检查各卡槽状态、当前用户和设备 PIN 输入框，提交后核实设备已解锁。卡槽处于 PIN、PUK 或未知状态时，脚本在发送凭据前退出。9 组模拟 ADB 回归成功。ADB 按送达时的前台焦点分发输入，控件检查与事件送达之间仍可能切换界面。此版本尚未经真机验证。[解锁工具](../../tools/k90auto/android_unlock.py) · [模拟 ADB 回归](../../tools/k90auto/tests/test-android-unlock.py)

上轮读取 `kern.annibale.dpa_probe` 后设备重启。PMIC 留下 `HARD_RESET`，复位前日志缺少探针读数。旧采集函数先映射 GSI 并直接读取偏移 0，检查 `0xffffffff` 发生在读取返回之后。现有日志无法确定发生复位的指令，也无法判定当时的供电状态。

当前探针使用 PCIe 启动时已读出的 SMR。启用 `dpa_probe=1` 时，驱动缓存该次扫描中匹配 AP SID `0x4a0` 的数量及首个匹配项。读取 sysctl 只报告缓存。未启用返回 `EACCES`，尚无样本返回 `EAGAIN`，采样中出现全 1 的 SMR 返回 `EIO`。宿主运行实际 PCIe 扫描函数，核对启用前后的映射和读取次数，并连续查询两次。GSI/IPA 原始寄存器、SMMU 上下文归属和当前实时路由仍缺实测。原厂日志已确认 `INIT_MODEM_DRIVER` 请求和应答，后续数据面验收需包含这一步。

ARM64 整核链接成功。隔离构建使用当前工作树覆盖层，最终内核 SHA-256 为 `6294b917aed2873d3515a5e678b89096b6d171e54210f60fa55c720ebfaf50f8`。原版 BBUpdater 消费 Hello、后续 QMUX 客户端建立、原生 SIM 状态回调及探针的真机行为待验证。[构建日志](../../out/p13-host-recovery.yDKoZPlP/kernel-final.log)

后续音频、调频、图形、背光和用户态测试夹具修复后，完整宿主套件 232 项成功、14 项跳过、0 项失败。该次运行新增蓝牙下载速率用例。[完整复跑](../../out/platform-recovery.61EgCN7d/host-repaired.log)

### 9.11 12 月 6 日更换 SIM 后的只读检查

- 原版接管轮开启 `bb=1 modem=3`，未启用 IPA 数据。MPSS 到 QRTR 的通道建立，Sahara 累计打开 16 次，积存 16 帧 Hello。已投递读请求为 0，读和入站字节均为 0，基带桥 QMUX 客户端为 0。后续先核对两次 `startChannel` 与首个异步读之间的等待条件。
- 独立轮使用 `modem=3 modem_no_wds=1`，不启用原版接管。UIM 报告辅 GW 的 USIM 应用就绪，PIN1 禁用，主 GW 仍未分配。`cellular_sim_state=2`，IPv4 为 `0.0.0.0`。
- 同载荷复测在 DMS 报告在线后通过 `POLL` 重查。NAS 事务 3 收到匹配应答，仍为 `reg=0 rat=None`。同轮槽 1 的 USIM 保持就绪，辅 GW 已分配，主 GW 未分配。QRTR 只看到一个 NAS 实例；当前查询未选择订阅，尚无辅 GW 的独立注册读数。
- 同版 Android 的 `libqmiservices.so` 包含 NAS `0x0045`、`0x007c` 和 `0x0024`。`0x0045` 用 1 字节枚举绑定当前客户端；`0x007c` 读取活动及默认数据状态。`modem_nas_subscription=1` 只在独立基带且 `modem_no_wds=1` 时启用，使用单独的 QRTR 端口依次读取两个订阅。结束后释放诊断端口，常规 NAS 客户端仍使用原绑定。[NAS 订阅契约](https://github.com/AnClark/android_vendor_qcom_proprietary-1/blob/c6dd6f2a54c5e8c078271e0a221c4b622d2079bb/qmi/services/network_access_service_v01.h#L7601-L7612)

`cmcc-subscriptions` 轮中，DMS 在线，UIM 报告辅 GW 的 USIM 为 `READY`、PIN1 禁用，主 GW 未分配。两次绑定和四次查询均收到匹配的成功应答：

| 订阅 | 优先 | 活动 | 默认数据 | NAS 注册 | RAT | PS 附着 |
|---|---|---|---|---|---|---|
| 主 | 是 | 否 | 是 | `0`（未注册） | `None` | `2`（未附着） |
| 辅 | 否 | 是 | 否 | `0`（未注册） | `None` | `2`（未附着） |

两边都未注册，单靠改查辅订阅无法得到已注册结果。默认数据仍指向未活动的主订阅，原因待查。所有新卡诊断轮均保持 WDS 关闭，未发起移动数据会话或业务流量。

用最终构建的 ARM64 内核和 `cycle.py --nas-read-only --require-wifi` 复测，主、辅订阅读数与表格一致。18 份快照未见 `WDS Start`、`WDS Stop`、MPSS 崩溃或 SpringBoard 重启，系统结束后留在桌面。宿主回归另覆盖重复结果 TLV、过期事务和错误源端口。

### 9.12 按订阅读取 LTE／NR 系统信息

`12377-cmcc-nas-info-registration` 轮在 DMS 在线且 SIM 就绪后，用同一个诊断客户端分别绑定两项订阅。每项读完 Serving System 后再读一次 NAS `0x004d`；两次系统信息查询均返回成功。普通 NAS 客户端的绑定保持原样。

| 订阅 | RAT | `service` | `true_service` | `domain` | 拒绝域／原因 |
|---|---|---:|---:|---:|---|
| 主（未活动） | LTE | 4 | 0 | 缺省 | 缺省 |
| 主（未活动） | NR | 4 | 0 | 缺省 | 缺省 |
| 辅（活动） | LTE | 0 | 0 | 缺省 | 缺省 |
| 辅（活动） | NR | 2 | 0 | 2 | 缺省 |

两项 Serving System 仍为 `reg=0`、`ps_attach=2`，默认数据仍指向主订阅。辅订阅的 NR 汇总字段有值，`true_service` 仍为 0。此次采样没有收到拒绝原因，无法判断是驻网条件不足还是其他配置问题。

18 份快照未见 WDS 启停或查询运行参数的日志。`en0` 获得 IPv4 和默认路由，SpringBoard 进程未重启，测试结束后保留 iOS 桌面。载荷记录的内核 SHA-256 前缀为 `1e077041`，与登记的隔离构建产物一致。

### 9.13 主、辅订阅的选网设置

真机 `12377-cmcc-select-selection` 轮在同一诊断客户端上对两项订阅分别执行 NAS `0x0034`。两笔响应成功，返回的选网设置相同：

| 设置 | 读数 |
|---|---|
| 选网方式 | `network=0`，自动 |
| 无线制式 | `mode_mask=92`（`0x5c`），含 LTE 与 NR；`disabled_mask=0` |
| 业务域偏好 | `domain=2`，电路交换与分组交换 |
| 注册限制 | `restriction=0`，正常注册流程；`emergency=0` |

辅订阅保持活动，默认数据仍指向未活动的主订阅。两项均未注册或附着。[NAS 选网字段](https://github.com/linux-mobile-broadband/libqmi/blob/1.34.0/data/qmi-service-nas.json)

- 本轮 `run/s016.log` 包含两项选网查询和结果。载荷内核的 SHA-256 为 `89b2018f0c9710c514339038e5448155db13695eb693b1bc9b9c49dbcad98e25`，与登记产物一致。
- 21 份快照未见 WDS 启停或运行参数查询。Wi-Fi 获得 IPv4 默认路由，验收后保留 iOS 桌面。

本轮 MPSS 公告了 `0x24` PDC 服务。选网读数未显示禁止注册的设置。默认数据订阅保持原值。

### 9.14 主、辅订阅的运营商软件配置

`12377-cmcc-pdc-selected` 轮通过 `--nas-read-only` 读取 PDC `Get Selected Config`（`0x0022`，配置类型为 modem SW）。客户端按事务关联应答，按请求携带的令牌关联完成通知。只比较配置 ID，不记录其原值。[PDC 消息定义](https://github.com/AnClark/android_vendor_qcom_proprietary-1/blob/c6dd6f2a54c5e8c078271e0a221c4b622d2079bb/qmi/services/persistent_device_configuration_v01.c)

| 订阅 | PDC 查询 | 活动配置 | 待切换配置 | NAS 注册／附着 |
|---|---|---|---|---|
| 主（默认数据） | 成功 | 有 | 无 | 未注册／未附着 |
| 辅（活动） | 成功 | 有，ID 与主订阅不同 | 无 | 未注册／未附着 |

- `run/s008.log` 和 `run/s009.log` 分别首次采到两项 PDC 结果。轮次 manifest 的内核 SHA-256 前缀为 `ad29ffb7e715`，与登记产物一致。
- 20 份快照未见 WDS 启停或运行参数查询。未改动默认数据订阅及运营商配置。Wi-Fi 获得 IPv4 默认路由，桌面留机检查通过。
- 此轮确认两项订阅读到不同的活动配置。运营商判读见下一节。

### 9.15 中国移动配置与注册状态

`12377-cmcc-pdc-info-carrier` 轮用同一个只读客户端，将已确认的活动配置 ID 交给 PDC `Get Config Info`（`0x0028`）。日志只记录配置版本，以及说明中是否有 `CMCC` 或 `China Mobile` 标识。两项请求均成功。

| 订阅 | 配置版本 | 说明含中国移动标识 | NAS 注册／附着 |
|---|---|---|---|
| 主（默认数据，未活动） | `0x0a0113e1` | 无 | 未注册／未附着 |
| 辅（活动） | `0x0a012012` | 有 | 未注册／未附着 |

- PDC 结果首次出现在 `run/s009.log`。实载内核 SHA-256 前缀为 `8b070134652d`，与登记产物一致。
- 两项订阅仍为自动选网，允许 LTE／NR。辅订阅显示 `rat=None`，未返回注册拒绝原因。20 份快照未见 WDS 启停，未改默认数据订阅或活动配置。
- Wi-Fi 检查通过。该轮的首个 `backboardd` 因 `-[NSNull applyUIMode:]` 退出，SpringBoard 也以新 PID 连接。自动化按留机检查退回空闲 loader。PDC 应答和两项 NAS 查询结果均已采集。

已确认活动辅订阅使用带中国移动标识的软件配置。小区查询见下一节。默认数据的订阅选择仍需单独调查。

### 9.16 中国移动小区与注册复查

`12377-cmcc-cell-cmcc-registration` 轮在绑定订阅的诊断客户端上查询 NAS `Get Cell Location Info`（`0x0043`）。辅订阅首次收到小区应答后等待 20 秒，再读 Serving System、System Info 和小区信息。查询不触发选网，日志只记录小区字段的有效性。[NAS 小区字段](https://github.com/linux-mobile-broadband/libqmi/blob/1.34.0/data/qmi-service-nas.json#L1806)

| 订阅／采样 | 小区应答 | 注册／附着 | LTE／NR 服务和拒绝原因 |
|---|---|---|---|
| 主（默认数据，未活动） | 错误 `13`（`NoNetworkFound`） | `reg=0`，`rat=None`，`ps_attach=2` | 两项 `true_service=0`，无拒绝原因 |
| 辅（活动），首次 | NR PCI 在协议范围内，缺省 LTE 同频小区字段 | `reg=0`，`rat=None`，`ps_attach=2` | 两项 `true_service=0`，无拒绝原因 |
| 辅（活动），复查 | 同首次 | 同首次 | 同首次 |

仅检查 PCI 范围及服务状态还无法确认驻留。射频与小区信道的对照见第 9.17 节。默认数据仍指向主订阅，未修改。

- 小区应答首次见 `run/s010.log`、`run/s013.log` 和 `run/s019.log`。两次辅订阅查询之间记录了中国移动 VoLTE 配置文件的读取请求，注册读数未变。
- 核对生产覆盖层与展开树一致。载荷内核 SHA-256 前缀为 `1fb58dc10a31`，与登记产物一致。
- 本轮 `modem_no_wds=1`，26 份快照未见 WDS 启停或查询运行参数。轮次结束后退回空闲 loader。
- 首次恢复日常载荷时，`backboardd` 再现 `-[NSNull applyUIMode:]` 崩溃。自动化退回 loader，随后复用同一载荷成功留在桌面。Wi-Fi 默认路由复查通过，基带关闭，扬声器驱动已初始化。

### 9.17 中国移动辅订阅的 n41 与注册状态

`12377-cmcc-rf-cmcc-rf` 轮增加了绑定订阅后的 `Get RF Band Information`（`0x0031`）和 `Get Signal Info`（`0x004f`），与小区读数在同一采样内对照。[应答字段定义](https://github.com/linux-mobile-broadband/libqmi/blob/1.34.0/data/qmi-service-nas.json)

| 辅订阅（活动） | 工作频段和信道 | 小区 RSRP／RSRQ／SNR | 独立信号查询 RSRP |
|---|---|---|---|
| 首次 | n41（`band_class=259`），与小区 ARFCN 相同 | −97.7 dBm／−11.1 dB／8.0 dB | −98 dBm |
| 约 20 秒后 | n41，与小区 ARFCN 相同 | −96.8 dBm／−11.9 dB／6.5 dB | −98 dBm |

辅订阅两次都报告了有效的 NR 工作信道，以及该信道上的小区标识和测量值。这说明基带已找到并测量 n41 小区。同期 NAS 仍报告未注册、未附着（`reg=0`、`ps_attach=2`）。NR 的 `service=2` 与 `true_service=0` 同时出现，未报告拒绝原因，正常驻留及注册失败原因仍待确认。

主订阅的频段和信号查询均返回 `74`（`InformationUnavailable`），默认数据仍指向该未活动订阅。下一步查原厂状态中活动订阅与默认数据订阅的来源，以及辅订阅注册触发条件。

- 读数见 `run/s015.log` 和 `run/s021.log`。登记的 ARM64 内核 SHA-256 前缀为 `e73f4f8a7ee8`，与本轮 manifest 一致。
- 启动参数为 `modem=3 modem_no_wds=1 modem_nas_subscription=1`。27 份快照未见 WDS 启停或运行参数查询；本轮未改 SIM、订阅或运营商配置。
- 诊断结束后复用日常载荷恢复桌面。留机后 Wi-Fi 默认路由复查通过，基带关闭，扬声器由音频 HAL 打开。

### 9.18 默认显示蜂窝设置入口

`default-cellular` 轮使用日常配置冷启动，未额外传入蜂窝参数。内核在 `modem=0` 提前返回之前发布 `/baseband`。通过原版设置进入「蜂窝网络」后，页面显示系统简介，无 SIM 列表及移动数据开关。实体 MPSS 未启动，Wi-Fi 默认路由复查通过。

- 对照：旧日常载荷的设置首页无该入口。`cellular-ui-survey` 用 `modem=1 bb=1` 可打开同一入口，页面显示「蜂窝网络问题」。
- 日常打包默认使用 `modem=0 bb=1 modem_no_wds=1`。独立注册诊断使用 `bb=0`；原版服务接管、SIM 回调和移动数据仍待验收。
- 冷启动内核 SHA-256 前缀 `64e703b02878`。真机截图见 `run/cellular-settings-default.png`，宿主验证覆盖发布载荷、复用切换和无实体基带的初始化。

### 9.19 全局待机模式与默认数据订阅

`12377-cmcc-standby` 轮在辅订阅第二次射频采样后，沿用同一个独立 NAS 客户端发送 `Get Dual Standby Preference`（`0x005c`）。固件返回成功。该命令读取全局偏好，不改变订阅选择。[NAS 应答字段](https://github.com/amersons/vendor_iuni_u3/blob/8e8a1d7b/qcom/proprietary/qmi/services/network_access_service_v01.c)

| 字段 | 读数 |
|---|---|
| 待机模式 | `1`，单待机 |
| 单待机活动订阅 | `1`，辅订阅 |
| 活动订阅掩码 | `0x2`，仅辅订阅 |
| 默认数据订阅 | `0`，主订阅 |

全局读数与主、辅订阅各自返回的状态一致：唯一活动的订阅没有被选为默认数据订阅。辅订阅第二次查询仍未注册、未附着。该轮未修改待机模式、默认数据订阅或运营商配置，不能确定默认数据选择是否影响注册。

- UIM 报告物理槽 1 有卡、映射到逻辑槽 2；辅 GW 的 USIM 已就绪，PIN1 禁用。物理槽 0 无卡，主 GW 未分配。
- 待机模式应答见 `run/s022.log`。内核 SHA-256 前缀为 `ce161415b5b3`，登记内核与 ARM64 构建产物逐字节一致。30 份快照未见 WDS 启停或运行参数查询。
- 诊断结束后恢复日常桌面。留机后复查实体基带关闭，IPv4 默认路由走 Wi-Fi。

### 9.20 原厂首选数据槽与卡 2 对照

Android 16 的 `PhoneSwitcher` 在 RadioConfig 支持首选数据基带命令时，调用 `setPreferredDataModem()` 传入首选逻辑槽。同版 K90 原厂 `vendor` 中的 AIDL 实现把请求交给 DataModule。数据模块在 DSD 服务（`0x2a`）查询当前 DDS，切换时用独立命令。[Android 16 PhoneSwitcher](https://android.googlesource.com/platform/frameworks/opt/telephony/+/refs/tags/android-16.0.0_r1/src/java/com/android/internal/telephony/data/PhoneSwitcher.java)

| 同版原厂位置 | 行为 |
|---|---|
| `qcrilNr_aidl_IRadioConfig.so:0x11000` | `IRadioConfigImpl::setPreferredDataModem`；`0x112a4` 分发请求。 |
| `libqcrilDataModule.so:0xd8794`、`0x10369c` | DataModule 接收首选数据请求；状态机调用 `triggerDDSSwitch`。 |
| `libqcrilDataModule.so:0x115b74`、`0x115f6c` | 向 DSD 发送 `Get Current DDS`（`0x004f`）或 `Switch DDS`（`0x004e`）。 |
| `libqmiservices.so:0x961f` | `Get Current DDS` 应答 `0x10` 为四字节订阅枚举，`0x11` 为四字节切换类型。DSD 订阅编号从 1 开始，NAS 待机查询从 0 开始。 |

`12377-cmcc-dsd` 轮保持中国移动 SIM 在卡 2，在 NAS 读数后跟进原厂使用的 DSD 查询。`run/s022.log` 记录成功应答：`subscription=1 switch_type=0`，当前数据订阅也是主订阅。相同区间的 NAS 显示仅辅订阅活动，辅订阅仍未注册、未附着。

卡 2 的 USIM 已被识别并启用。换到卡 1 可验证默认数据订阅与实卡对齐时能否注册，同一对照仍须关闭 WDS。原厂切换流程还处理旧订阅的数据呼叫；`modem_no_wds=1` 只约束 HackiOS 独立 WDS 客户端。本轮只读，不发送 `Switch DDS`。

- 本轮内核 SHA-256 前缀 `e60513e25b4b`。30 份快照未见 WDS 启停；日常桌面恢复后确认基带关闭，默认路由走 Wi-Fi。
- 日常载荷有 `/baseband`，所以系统启动蜂窝版 CommCenter。此前原版接管轮在 Sahara 阶段入队了 Hello，但没有收到读请求，也没有建立 QMUX 客户端。系统提示「检测到蜂窝网络问题」与这条接管失败路径一致；当前没有匹配到该提示的具体发布事件。换槽对照验证独立基带注册，原版接管仍需单独修复。[CommCenter 引导失败](2026-11-29-baseband-commcenter.md#72-第二轮结果)

### 9.21 分开核对 Sahara 的打开与首读

23G90 的 `libPCITransport` 用 `pci_client` 和 `pci_bh` 命名两条 dispatch 队列。两处创建调用均落到 `dispatch_queue_create_with_target`（共享缓存槽 `0x2b206d328`）。实际 IOKit 打开由 `bh::init_block_invoke` 发起。队列名称不能用来推定存在两个 IOKit 连接。`a589c809` 的共享打开和按连接取消仍有宿主回归覆盖。

`sahara-counters` 轮用 `modem=0 bb=1 modem_no_wds=1` 启动，从 `kern.annibale.bb_sahara` 读取内核计数。两次采样相隔约 30 秒，均停在 SBL，等待 HelloResponse。实体基带状态为 `0`，未建立移动数据会话。

| 计数 | 第一次 | 第二次 |
|---|---:|---:|
| 累计打开 | 7 | 16 |
| 同时打开峰值 | 1 | 1 |
| selector 7 启动请求／发送错误 | 14／0 | 32／0 |
| 同步读取／已提交异步读取／完成 | 0／0／0 | 0／0／0 |
| 主机写入字节 | 0 | 0 |

每次打开均有两次启动请求。内核发送完成消息未报错。末次累计入队 16 个 Hello，只剩 1 个待取；重新打开会清除上次遗留的帧。原版桥与实体基带独立验收，`modem_no_wds=1` 仅约束独立客户端。

- 同内核 `sahara-commcenter` 轮末次计数一致。系统日志保留隐私遮蔽，记录到 `boot failed due to output did not return done` 和 `Booting -> Boot Error`。这确认失败已上报给 CommCenter 的启动模块。日志未记录 selector 7 回调，也未捕获向系统界面发布蜂窝警告的通知。
- 宿主回归补测了最后一个 Done 请求。写入路径离开 `bb_lock` 后再切到 AMSS，避免完成阶段重复取得同一把锁。真机未到达该路径。
- 内核 SHA-256 前缀 `a115e88c5fa9`。两次读数保存在 `run/sahara-first.txt` 和 `run/sahara-second.txt`。
- `sahara-desktop` 重新打包去掉日志探针，真机回到日常桌面，Wi-Fi IPv4 和默认路由复查通过。旧轮引用的辅助盘被重新打包后，`--reuse` 已按哈希校验拒绝该输入。

`sahara-ipc-category` 复用同一内核，开启 `com.apple.telephony.ipc:PCI` 的 DEBUG 日志，保留隐私遮蔽。日志达到行数上限前完整记录了两次接口 `1`（Sahara）的初始化。每次都有两条 `open pipe complete 0x0, size 0, cookie 0`，随后创建 `notify` 任务。未见该接口的 `th::…::read`。末次内核读数仍为 16 次打开、32 次启动、0 次读取、0 次读取拒绝，实体基带为 `0`。

- `notify` 在 `libPCITransport` 的 `0x2a3581db8` 交给 `0x2a357b808` 保存，供接口状态变化时使用。创建任务这一步不提交 selector 3。真机日志中的 `notify` 完成状态 `0xe00002d9` 出现在销毁阶段。
- `BootControllerLegacy::bootModem` 调用 `BBUpdaterExecCommand` 后检查输出字典里的完成标志。两次完整日志都在通知任务创建后报 `output did not return done`。BBUpdater 返回的具体错误见第 9.22 节。
- `HealthModule::sendUserNotificationForCellularDiagnostics`（`0x2a26ab2e8`）使用 `CellularIssue` 和 `Cellular_Issue_Detected` 调用 `support::ui::showNotification`。本轮未捕获实际发布事件。
- `sahara-ipc-desktop` 用同一内核重新打包，去掉日志探针。K90 已留在日常桌面，Wi-Fi IPv4 与默认路由复查通过，实体基带仍关闭。

### 9.22 BBUpdater 在首读前打开 APTicket 失败

`sahara-bbu-result` 用相同内核和启动参数，采集 `com.apple.telephony.abm:bbu` 和 `com.apple.telephony:boot.ctrl`。五次完整记录走到同一处：

1. PBL 接收 1,404,956 字节镜像。桥进入 SBL 后，`TelephonyBasebandPCITransportCreate` 返回成功，控制器记录 `Finish preparing at second`。
2. BBUpdater 进入 FDR 配置，从 Preboot 打开 APTicket 文件。`BBUFileDataSource` 记录 `Failed to open file`。`pushImagesInternal` 返回 `110`（`kBBUReturnAPTicketFileInitFailed`）。
3. `performBootup` 返回的字典中 `done = 0`，CommCenter 报 `output did not return done`。五次均未记录 `Waiting for Hello`。

23G90 的 `libBBUpdaterDynamic` 在 `0x20e1331a8` 调用 `MSUDataAccessor` 的 `lookupPathForPersonalizedData(2, ...)`。它取得 `/private/preboot/<boot-manifest-hash>/System/Library/Caches/apticket.der` 后，在 `0x20e133580` 调用 `BBUFileDataSource`。该次日志明确报打开失败，发生在读取内容和 FDR 验证之前。`BBUEUR25UpdateSource` 同轮还报过 `loading failed`，但随后仍运行到 FDR 配置；修复当前阻塞后仍需独立验收固件和第二阶段握手。

恢复桌面后只读复核：Preboot 是只读 APFS，当前清单目录存在。对该目录下的 `System` 和 `System/Library/Caches/apticket.der` 分别执行 `ls -ld`，均返回 `ENOENT`。

[`mkbbfw.py`](../../hackios-xnu-userland/userland/mkbbfw.py) 只从 `Mav25.Release.bbfw` 提取配置和固件。完整及 `FLASHBOOT_ONLY` 两条[打包路径](../../hackios-xnu-userland/userland/build.sh)均未接受 APTicket 输入；[发布工具](../../tools/release/assemble.py)直接收录生成的 `flashboot.apfs`。当前项目缺少与设备和恢复上下文匹配的授权输入。原版接管与卡 2 的独立注册分开验证。

- [驻留 loader](../../hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc)为移植环境写入固定的 `boot-manifest-hash` 和模拟 AP 身份字段。当前 Preboot 路径由这组字段派生。仅将其他设备的票据放入该目录不能确认 BBUpdater 的 FDR 校验可通过；找到合法匹配的输入前，保持已验证的首读边界。
- 内核 SHA-256 前缀 `a115e88c5fa9`，诊断载荷模板 `9109ef039f31`。450 行额度覆盖前五次退出，后 11 次只有内核计数。末次记录 16 次打开、32 次启动、0 次读写请求、1 个待取 Hello，实体基带状态为 `0`。
- 退出记录见 `run/s013.log`、`s021.log`、`s023.log`，末次计数见 `run/sahara-final.txt`。原始日志仅存本机；诊断时未改 ABM 偏好。
- `sahara-bbu-desktop` 使用相同内核，去掉探针后恢复日常桌面。Wi-Fi 默认路由复查通过，四个系统进程在两次采样中 PID 未变，实体基带仍关闭。本轮未修改卡槽或建立移动数据会话。

#### 9.22.1 APTicket 的两个来源

用户 12 月 7 日同意按 Coachz 的做法推进原版路径。23G90 `libBBUpdaterDynamic` 的 FDR 配置函数先记录 `FDR factory data directory`，再经 `MSUDataAccessor` 取得 APTicket 路径。

- `0x20e13348c` 检查更新选项是否带有 APTicket 数据。带有时记录 `Using the APTicket that is passed in as an option` 和 `Is performManFlow?`，不读取文件。
- 未带时记录 `Using the APTicket in the FS to create the FDR option`，在 `0x20e133580` 初始化 `BBUFileDataSource`。初始化失败即记录 `APTicket FileDataSource class init failed`，返回 `0x6e`（110），与 9.22 的真机记录一致。
- 同一库引用 `bbcl`、`bbpv`、`bbpc` 三类 FDR 数据，并分别创建 CAL、PROV、PAC 的 FDR 字典。K90 没有 Apple 的出厂 FDR 数据；票据的签名检查和缺少 FDR 数据时的处理仍待逐段分析，再决定由 CommCenter 选项传入票据，还是在检查处改写。

#### 9.22.2 放入 APTicket 后进入 AMSS

[`mkbbfw.py`](../../hackios-xnu-userland/userland/mkbbfw.py) 现在在启动卷的同一清单目录写入 `System/Library/Caches/apticket.der`。内容是不带签名的 IM4M，只列出 loader 的模拟身份（芯片 `0x8150`、主板 `0x08` 和 ECID）。

`bbu-apticket`（内核 `1e9e658859bd`，启动卷 `02eb9dc0a9ae`，`modem=0 bb=1 modem_no_wds=1`，实体基带关闭）的结果：

- PBL 接收 1,404,956 字节镜像后进入 SBL。Sahara 依次完成 Hello、4096 字节镜像读取和结束指令，桥随后报告 `AMSS entered (bootstage 2)`。9.22 记录的 110 退出没有再出现。
- CommCenter 打开 `qmux1`、`qmux2` 和 `refs`，为 NAS、DMS、VOICE、WDS、UIM、DSD、PDC 等标准服务及 `0xe1`、`0xe2`、`0xe4`、`0xe5`、`0xe7`～`0xea` 私有服务申请客户端。桥对私有服务的请求一律回复不支持，例如 `0xe2` 的 `0xb001`、`0xb00c`、`0xe000`。
- CommCenter 进程未更换 PID，但随后再次执行 PBL、Sahara 和 AMSS 流程，说明它在反复重启基带。主屏状态栏出现一格蜂窝信号，Wi-Fi 图标不再显示，没有运营商名。
- 下一步参照 Coachz：开启实体基带，标准服务转发到 MPSS，并为 BSP 等私有服务给出最小应答，让 CommCenter 停止重启基带。恢复的日常载荷 `7add2b410ed0` 通过 Wi-Fi 默认路由检查，实体基带为 `0`。

#### 9.22.3 BSP 最小应答与实体基带接入

桥按 Coachz 的做法应答 BSP（服务 `0xe2`）的芯片信息 `0xb001`、激活登记 `0xb00c`（附激活指示）、配置下发 `0xe00d` 和运营商文件分段 `0xa000`。三版内核均用 `modem_no_wds=1`，桥拒绝 CommCenter 的 WDS 客户端。

| 内核 | 启动参数 | 结果 |
| --- | --- | --- |
| `12377-k8-bsp-count` | `modem=0 bb=1` | 开机 panic：`string operation caused an overflow`。激活指示的五个 TLV 共 20 字节，超出 16 字节的状态缓冲区。 |
| `12377-k9-bsp-fix`（`52dbf760f4e8`，缓冲区 32 字节） | `modem=0 bb=1` | 8 次基带启动周期内，`0xb001` 应答 16 次，`0xb00c` 应答并发出指示 8 次。另有 9 类私有请求每周期各回复一次不支持，CommCenter 仍反复重启基带。 |
| 同一内核，`cellular-native/mpss-bridge` 轮 | `modem=3 bb=1` | 约 8 分钟内只完成一次 Sahara 和 AMSS 启动，ABM 记录 `Baseband bootup succeeded`（总启动 299 ms）。CommCenter 未再重启基带。 |

`modem=0` 时 MPSS 未运行，CommCenter 的标准 QMI 请求得不到应答，这是此前反复重启基带的主要来源。实体基带接入后的状态：

- 设置的「蜂窝网络」页出现「中国移动」分组，含本机号码和 SIM 卡 PIN 码入口；状态栏只有空信号点，没有运营商名。
- CommCenter 记录卡 1 为 `kSimStateInactive`、卡 2 为 `kSimStateNoSim`，射频模式为 `kOffline`。它发出的 UIM 请求有 `0x20`、`0x21`、`0x24`、`0x2a`、`0x2e`、`0x2f`、`0x5559`、`0x555f`，没有发送 `0x38`（Change Provisioning Session）。卡 1 的主 GW 会话因此仍未分配，`0x24` 返回 `NOT_PROVISIONED`。
- 高通基带拒绝 Apple 扩展的 NAS（`0x5556`、`0x5557`、`0x5562` 等）、UIM（`0x5559`、`0x555f`，`INVALID_QMI_COMMAND`）和 DMS（`0x555c`）请求。标准 NAS `0x03`、`0x45`、`0x4f`、`0x6c` 也返回错误码 `0x05`，原因待查。
- 新出现的私有请求：`0xe1/0x3a`，`0xe2` 的 `0xe00f`、`0xe018`、`0xe029`、`0xe02a`，`0xe4/0x1000`，`0xe7` 的 `0x1`、`0x4`，以及 `0xea/0x2202`。

同一内核的 `radio-why` 轮把 CommCenter 日志限定在 SIM、射频和注册相关类别，记录到完整的接管过程：

- CommCenter 记录 `Radio (kOnline), SIMs are settled` 和 `Baseband booted in online mode`。基带自行建立了 USIM 会话，UIM `0x32` 指示随之到达，CommCenter 没有发送 `0x38`。
- 卡 1 依次经过 `kSimStateInactive`、`kSimStateDetected`，最后进入 `kSimStateReady`（`kUSim`）。CommCenter 随后记录 `RegisteredNetworkInfo [kRatLTE, kLTE, kRegisteredHome]`，并发出 `kRegistrationDisplayStatusNotification`。
- 状态栏仍只有空信号点。原因在用户态：`libannibale-app.dylib` 在 `systemstatusd` 等进程内交换了 `STTelephonyStatusDomainSIMInfo` 的 `signalStrengthBars`、`serviceState` 及 `CTCarrier`、`CTTelephonyNetworkInfo` 的方法，按内核独立客户端的快照返回值。`bb=1` 时独立客户端不注册网络，快照有效但不在服务区，交换后的方法因此一直返回「无服务」。

这段方法交换已从用户态删除（`inject_cellular.inc` 及其宿主回归）。内核的 `kern.annibale.modem_state` 和 `cellular_*` 改为只读，用户态写回信号格的路径一并删除。`native-bars` 轮用同一内核和参数复测：状态栏显示 3 格信号，控制中心显示「中国移动」和信号格，设置的「蜂窝网络」页显示中国移动分组。

剩余事项：

- `mobileactivationd` 报 `Unbrick failed`，CommCenter 的数据设置记录 `kDataNotSupported{ActivationStatus failed in DataSettings}`，移动数据先被激活状态拦下。
- 桥用 `modem_no_wds=1` 拒绝 CommCenter 的 WDS 客户端，IPA 数据通路也未接入。
- 本机 MPSS 的 NAS 服务最多同时接受 10 个客户端。CommCenter 开了 19 个 NAS 客户端，桥给每个客户端单独分配一个 QRTR 端口。`native-bars` 轮中 cid 1～10 的请求全部成功，cid 11～19 全部返回 `0x05`（`QMI_ERR_CLIENT_IDS_EXHAUSTED`）；同一份请求字节在低 cid 上成功，原因在客户端上限，与 TLV 无关。
- 上限按同时打开的客户端计算。`daily-default` 轮（内核 `42ca4b33f5de`，日常默认参数）中 cid 11～16 全部返回 `0x05`，部分客户端关闭后创建的 cid 17～19 正常应答。
- 该轮请求最多的 cid 16 有 10 次请求失败，状态栏只显示空信号点；`native-bars` 轮的信号驱动落在 cid 7，显示 3 格。信号能否显示取决于开机时序，修复前不能稳定显示。
- 修复与复测见 [9.22.4](#9224-nas-共用端口与基带的承载切换崩溃)。
- 此前看到的 Apple 扩展 NAS 请求（`0x5556`、`0x5557` 等，属小区监控）返回 `0x05`，原因同样是客户端上限；`0x5569`、`0x5578`、`0x557c` 返回 `0x5e`，基带确实不支持，只影响诊断信息。这些请求都不影响注册和信号显示，桥不需要合成应答。

#### 9.22.4 NAS 共用端口与基带的承载切换崩溃

桥把 CommCenter 的全部 NAS 客户端（两个通道合计约 18 个）放到同一个 QRTR 端口上。请求离开时换成桥自己的事务号，应答按事务号还给发起的客户端，指示按各自的 cid 复制给每个 NAS 客户端。WDS 和 QOS 仍是一个客户端一个端口。四轮均用 `modem=3 bb=1 modem_no_wds=1`，CommCenter 的 os_log 经 `OSLOG` 转进内核日志。

| 轮次（内核） | 改动 | 结果 |
| --- | --- | --- |
| `mux`（`12377-cc-k11-mux`） | NAS 共用端口 | NAS 应答不再出现 `0x05`。桥的客户端表只有 64 格，CommCenter 共申请 82 个客户端，18 个在 CTL 分配时被拒。NAS 的服务状态 `0x24`、系统信息 `0x4e`、信号 `0x51` 指示全部消失，状态栏一格，CommCenter 记录 `Not CS attached, reporting one bar`。 |
| `cap`（`12377-cc-k12-cap`） | 客户端表 128 格，QRTR 端口表 160 格 | 82 个客户端全部分配。崩溃前 CommCenter 记录 `Signal bars: 3`，随后 CS 附着由真变假。 |
| `ind`（`12377-cc-k14-ind`） | 共用端口上的 NAS Register Indications 不关闭任何指示 | `0x24`、`0x4e`、`0x51` 指示恢复，CommCenter 记录 `CS attached is changing from false to true`。 |

- 指示消失的原因：模块端为共用端口只保存一份指示订阅，CommCenter 的部分 NAS 客户端在 Register Indications（`0x0003`）里关掉了其他客户端需要的指示，最后一次请求对所有客户端生效。`ind` 轮起，桥把共用端口上这条请求的每个单字节开关改为 1，8 个客户端的请求被改写。代价是 CommCenter 关掉的指示在模块端保持打开，锁屏时的指示数量未测量。
- `cap` 与 `ind` 两轮及更早的 `daily-default` 轮都在开机后约 1～1.5 分钟出现 MPSS 崩溃，SMEM 421 记录 `lte_rrc_llc.c:8583:Assert 0 failed: DS_3GPP_BEARER_SWITCH_COMPLETE_IND not rcvd from DS in 2600ms`。`radio-why`、`native-bars`、`mux` 三轮在观察窗口内未崩溃。
- 崩溃后的重启没有完成：内核记录 `PAS_SHUTDOWN modem=(4291821496,0)`、`left off: PAS transaction not settled (restart 0 of 3)`，QRTR 上的模块服务全部撤回，CommCenter 此后的客户端申请都得到 `QMI_ERR_INVALID_SERVICE_TYPE`，直到下次开机。PAS 4 关闭返回 `0xffcfffb8` 与第 9 节前文的停机记录相同。
- 崩溃与来电无关：`pdc` 轮没有拨入，同样在注册后约 1.5 分钟崩溃。独立驱动的 `cmcc-auto-diag` 轮记录过同一时刻：基带按语音优先工作，取不到 IMS 语音时约 90 秒后离开 5G（见[开机自动激活](#开机自动激活)）。推测这次制式切换要迁移数据承载，AP 侧 IPA 未初始化，DS 无法完成，断言在 2.6 秒后触发。桥的对应改动与复测见 [9.22.5](#9225-复位后不再恢复与-commcenter-的复位来源)。

#### 9.22.5 复位后不再恢复与 CommCenter 的复位来源

12 月 8 日的 k17～k36 轮均用 `modem=3 bb=1 modem_no_wds=1`，CommCenter 的 os_log 经 `OSLOG` 转进内核日志。k17 起连续几轮开机后状态栏一直在搜索，定位到的原因是 CommCenter 复位基带后模块不再回到在线。

- 复位后不恢复：CommCenter 用 DMS Set Operating Mode `4` 复位基带，模块应答后不再响应 NAS 请求，直到下次开机。iPhone 的基带会自行重启，本机的 MPSS 重启尚未打通（见 9.22.4）。因此本次开机内任何一次复位都会让蜂窝网络失效。
- 复位来源一，ATCS 超时：COEX（`0x22`）的 Apple 扩展消息 `0x55` 偶尔得不到模块应答，CommCenter 等 25 秒后硬复位，日志为 `ATCS_TIMEOUT on message for svc=34 client=1 (txid=9 msgid=0x55)`。
- 复位来源二，附着 APN 下发失败：CommCenter 匹配中国移动运营商包后，AttachAPN 用 WDS `0x00c8` 下发 3GPP 附着 APN。`modem_no_wds=1` 时桥回 `NOT_SUPPORTED`，CommCenter 记录 `settings push failed!`，随后以 `Resetting baseband after Failure to Push` 软复位。运营商包的匹配结果在开机间保留，k15 首次匹配后每次开机都会走到这一步。
- COEX 的另外四条 Apple 扩展 `0x4b`、`0x4d`、`0x4e`、`0x58` 模块同样答 `NOT_SUPPORTED`，CommCenter 的 coex 模块记录错误。`k23` 轮这些错误消失后软复位仍然发生，日志中复位前的推送失败来自附着 APN。

桥的对应改动：

- 20 秒内模块没有应答的请求由桥代答 `NOT_SUPPORTED`，迟到的应答丢弃（`AnnibaleBasebandPolicy.inc`）。
- 五条 COEX Apple 扩展由桥应答成功，不再发给模块（`bb_coex_local`）。它们配置 Apple 基带与 Apple Wi-Fi、蓝牙芯片的共存，本机不适用。
- WDS `0x00c8` 在 `modem_no_wds=1` 时由桥应答成功，不下发，模块沿用自带的运营商配置（11 月 15 日的决定）。
- 每次 NAS 服务状态（`0x24`）变化记一行日志；`modem_nas_usage=2` 时，每次注册后由桥发出数据优先的选网设置，持续到基带下次上电，与独立驱动相同。
- MPSS 停止时打印最近 128 条 QMI 消息的方向、服务、消息号和距停止的毫秒数，用于判断断言前的请求。
- 共用 NAS 端口上，CommCenter 绑定到卡 2 的 Bind Subscription（`0x45`）以及这些客户端的选网设置（`0x33`）由桥应答，不下发，模块侧的共用客户端始终留在卡 1。
- 只带 Apple 扩展 TLV（类型 `0xa0` 及以上）的选网设置（`0x33`）由桥应答成功，不下发（`k36` 起）。本机模块不识别这些 TLV，下发后不改变任何设置，却要等模块的呼叫管理器处理完才应答。

`k27`～`k30` 时而注册、时而不注册，原因在共用端口。CommCenter 的每个 NAS 客户端各自绑定订阅（`0x45`，TLV `0x01`：`0` 卡 1，`1` 卡 2），在共用端口上它们是模块的同一个客户端，最后一条绑定决定这个客户端属于哪张卡。卡 2 的绑定最后到达时，卡 1 收不到服务状态指示，也不注册；卡刷新后 CommCenter 重新绑定，同样可能落到卡 2，这就是 `k26`、`k29` 刷新后不再恢复的原因。

| 轮次 | 内核 | 改动 | 结果 |
| --- | --- | --- | --- |
| `nodata` | `12377-cc-k17-nodata` | 拒绝 WDA 与 DSD 客户端 | CommCenter 停在启动早期，没有发出 ActivationRegister，未注册。已撤回。 |
| `k18c` | `12377-cc-k18` | 23G90 激活附加项改为 `bb_sim_activation=1` 时才发送 | 每 20～30 秒一次 ATCS 超时硬复位，未注册。 |
| `k19` | `12377-cc-k19` | 未应答请求由桥代答 | ATCS 复位消失；仍拒绝 WDA 与 DSD，未注册。 |
| `k20` | `12377-cc-k20` | 撤回 WDA 与 DSD 拒绝 | 开机约 1 分钟时附着 APN 下发失败并软复位，此后 NAS 无应答。 |
| `k22` | `12377-cc-k22`，`modem_nas_usage=2` | 服务状态日志、数据优先 | 同 `k20`，复位前没有收到服务状态指示。 |
| `k23` | `12377-cc-k23`，`modem_nas_usage=2` | COEX 扩展由桥应答 | COEX 错误消失，附着 APN 下发失败仍触发软复位。 |
| `k24` | `12377-cc-k24`，`modem_nas_usage=2` | 附着 APN 由桥应答 | 不再软复位。注册到 5G（无线接口 `12`，仅分组域），状态栏出现信号格。桥在共用端口上发出数据优先设置并得到成功应答；随后模块不再应答 CommCenter 的 NAS 请求，第一条未应答的是 CommCenter 的 `0x33`，约 3 分钟后状态栏回到搜索。未崩溃。 |
| `k25` | `12377-cc-k25` | 不发数据优先设置，记录 CommCenter 的 `0x33` 内容 | 先搜索 5G，随后注册到 LTE（无线接口 `8`，CS 与 PS 均附着）。注册后约 78 秒 MPSS 以同一断言崩溃。停止前 53 秒内的 QMI 往来只有信号指示、COEX、一条短信到达指示及其确认，最后 7 秒没有消息。 |
| `k26` | `12377-cc-k26`，`modem_nas_usage=2` | 数据优先设置改从桥自己的 QRTR 端口发出 | 注册到 LTE（CS 与 PS 均附着）后立即设为数据优先，应答成功。之后 10 分钟没有崩溃，CommCenter 的 NAS 请求都有应答。注册约 117 秒时 UIM 报告卡状态由就绪变为检测到、未知、再检测到，5 秒后注销，此后只有紧急服务，卡没有回到就绪。 |
| `k27`、`k28` | `12377-cc-k27`、`k28`，`bb_uim_provisioning=1`（`cycle.py` 只取最后一个 `--boot-args`，`modem_nas_usage=2` 未生效） | 放行 CommCenter 的 UIM Change Provisioning Session | 卡就绪后没有任何 NAS 服务状态指示，始终未注册。`k27` 的卡刷新后 5 秒回到就绪，仍未注册。原因见下文共用端口一节，该开关已删除。 |
| `k29` | `12377-cc-k28`，`modem_nas_usage=2` | 与 `k26` 相同的参数 | 复现 `k26`：卡就绪 2 秒后注册 LTE，116 秒后卡刷新，此后只有紧急服务。 |
| `k30` | `12377-cc-k30`，`modem_nas_usage=2` | 卡刷新后由桥重新激活主 GW 会话 | 卡就绪后没有服务状态指示，未注册；重新激活没有触发。`k31` 起卡刷新后模块自行恢复，这段代码已删除。 |
| `k31` | `12377-cc-k31`，`modem_nas_usage=2` | 共用端口上绑定卡 2 的请求由桥应答 | 卡就绪 1 秒后注册到 5G（仅分组域）。约 2 分钟时卡刷新，6 秒后注销，随后重新注册到 5G，CommCenter 回到 `kRegisteredHome`，没有崩溃，模块应答正常。发往 10086 的短信显示「尚未送达」，同期没有看到 WMS 发送请求。 |
| `k33` | `12377-cc-k33`，`bb_no_nr=1`（未带 `modem_nas_usage=2`） | 注册后由桥把选网模式限制为 LTE | 先注册到 5G（仅分组域），转到 LTE 后只有紧急服务，随后注销，未再注册。 |
| `k34` | `12377-cc-k33`，`bb_no_nr=1 modem_nas_usage=2` | 同 `k33`，加数据优先 | 注册到 5G 后设为数据优先，转到 LTE，CS 与 PS 均附着。发往 10086 的短信仍显示「尚未送达」。随后注销，回到 LTE 后只有紧急服务，没有恢复。`bb_no_nr` 已删除。 |
| `k35` | `12377-cc-k35`，默认参数（含 `modem_nas_usage=2`） | 提交版本 | 卡就绪后，模块对共用端口的 NAS 请求逐渐不再应答，第一条无应答的是 CommCenter 卡 1 客户端的 `0x33`（带 Apple 扩展 TLV `0xa5`、`0xa4`、`0xa6`），此后连 Register Indications 也无应答，未注册。DMS 等其他服务的请求都有应答。`k34` 中同一条请求有应答。留机时结束 CommCenter 进程，桥随之关闭共用端口并开新端口：新端口先应答约 60 条请求，CommCenter 卡 1 客户端再次发出同样的 `0x33` 后，又不再应答。 |
| `k36` | `12377-cc-k36`，默认参数 | 只带 Apple 扩展 TLV 的 `0x33` 由桥应答 | 桥应答了卡 1 客户端的三条此类请求（首个 TLV 分别为 `0xa8`、`0xa5`、`0xa7`），卡就绪后注册到 5G（仅分组域），数据优先设置应答成功。开机后 8 分钟内保持注册，模块应答正常，没有崩溃。发往 10086 的短信仍显示「尚未送达」，这次桥上没有出现任何 WMS 发送请求。 |
| `k36b` | `12377-cc-k36`，默认参数 | 同 `k36` 再开机一次 | 同样由桥应答三条只带 Apple 扩展 TLV 的 `0x33`，注册到 5G（仅分组域），数据优先设置应答成功。与 `k36` 相同，状态栏信号格为灰色空格。 |
| `k36c` | `12377-cc-k36`，默认参数，CommCenter 的 os_log 经 `OSLOG` 转进内核日志 | 只加日志 | 注册到 5G（仅分组域）。CommCenter 记录 `Data-only attached, reporting zero bars`：只有分组域附着、没有 CS 也没有 IMS 时信号格固定为 0。短信控制器读到服务中心地址，WMS 报 `k3GPPReady`，同时记录 `baseband activated: false`；点发送后记录 `Cannot compose SMS [ready: false, ecbm for text: false, bb activated: false]` 和 `Sending SMS not allowed`，请求没有发往基带。 |
| `k36d` | `12377-cc-k36`，默认参数加 `bb_sim_activation=1`，CommCenter 日志 | 激活指示带 23G90 附加项与卡的 ICCID、IMSI | 注册到 5G（仅分组域），没有出现 9.22.4 记录的注册丢失。CommCenter 记录 `Activation state changing from kNotProvisioned to kActivated`，短信控制器的 `baseband activated` 为真。点发送后 CommCenter 发出 WMS Raw Send（`0x20`）三次，模块均答错误 `0x35`（`QMI_ERR_NETWORK_NOT_READY`）：只有 5G 分组域注册、没有 CS 与 IMS 时网络不承载短信。 |
| `k36e` | `12377-cc-k36`，`bb_sim_activation=1` | 在设置的「语音与数据」中选 `4G` | CommCenter 只发出只带 Apple 扩展 TLV 的 `0x33`，`0xa5` 由开机时的 `1` 变为 `0`（`0xa4`、`0xa6` 同时变化），桥按 `k36` 规则代答。模块短暂注销后重新注册到 5G。 |
| `k37` | `12377-cc-k37`，`bb_sim_activation=1` | 把 `0xa5` 转成模块的模式偏好（TLV `0x11`，`0xa5=0` 时去掉 NR5G 位） | CommCenter 在 BSP 激活应答后停住，没有设置工作模式，也没有 NAS 请求；结束 CommCenter 进程后仍停在同一步，未注册。`k36d` 用同样的参数注册正常，这一轮停住的原因未查。 |
| `k37b`、`k38` | `12377-cc-k37`、`k38`，默认参数 | `k38` 在发送遇到 `EAGAIN` 时下一周期重发 | 设置保持 `4G` 时 CommCenter 开机即发 `0xa5=0`。`k37b` 的模式偏好发送得到 `EAGAIN`；`k38` 发出后模块答成功，仍注册到 5G。改回「自动 5G」后桥发出带 NR5G 的模式偏好，模块答成功。改动未达到切到 4G 的目的，已撤回，补丁留在本地证据目录。 |
| `daily-k36b` | `12377-cc-k36`，默认参数 | 收尾前的日常开机 | 只带 Apple 扩展 TLV 的三条 `0x33` 由桥应答，卡 1 客户端随后发出的 `0x33`（标准 TLV `0x31` 加 Apple TLV `0xa0`）没有应答，此后共用端口上的 NAS 请求都无应答，未注册。 |
| `daily-k36c` | `12377-cc-k36`，默认参数 | 收尾时留机 | 注册到 5G（仅分组域），设备留在 iOS。 |

12 月 8 日结束时的状态：

- 默认参数为 `modem=3 bb=1 modem_no_wds=1 modem_nas_usage=2`（`tools/k90auto/make-payload.py` 与 `xnuloader/mkstandalone.py`）。`k26`、`k29`、`k31`、`k34`、`k35`、`k36` 均未再出现承载切换断言。
- 注册：`k35` 一开始就因 NAS 无应答而未注册，`k24` 的无应答与之相同，两次都从同一条只带 Apple 扩展 TLV 的 `0x33` 开始。`k36` 起这类请求由桥应答。带这条规则、进入 NAS 阶段的 9 次开机中，`k36`～`k36e`、`k37b`、`k38`、`daily-k36c` 共 8 次注册到 5G（`k37` 停在激活之后，不计入）；`daily-k36b` 的无应答从一条同时带标准 TLV 与 Apple TLV 的 `0x33` 开始，说明只代答纯 Apple TLV 的请求不能消除停顿。下一步可试：转发 `0x33` 前去掉 Apple TLV，或在共用端口 NAS 无应答时重开端口并重放卡 1 的绑定与指示订阅。`k31` 卡刷新后自行恢复到 5G，`k36` 起的卡刷新恢复尚未观察到。
- 短信：`k31`、`k36`（5G）与 `k34`（LTE，CS 已附着）发往 10086 均显示「尚未送达」，桥上没有出现 WMS 发送请求。`k36c` 的 CommCenter 日志显示发送在组包前被拒，条件为 `ready: false` 与 `bb activated: false`。`k36d` 加 `bb_sim_activation=1` 后 CommCenter 发出 WMS Raw Send，模块答 `QMI_ERR_NETWORK_NOT_READY`。短信还需要 LTE 下的 CS 附着或 IMS 注册；`bb_sim_activation=1` 在 `k36d` 注册正常，在 `k37` 停在激活之后，暂不改为默认。
- 设置里的「4G」选项没有效果：Apple 用 `0x33` 的扩展 TLV `0xa5` 表示 5G 开关，本机模块不识别；按模式偏好转发后模块仍留在 5G（`k38`）。设备的设置已改回「自动 5G」。
- 状态栏在 LTE 下显示 `LTE`，按 iPhone 国行习惯应显示 `4G`；`k36`、`k36b` 注册 5G（仅分组域）时信号格为灰色空格，没有制式文字；`k36c` 的 CommCenter 日志说明原因是只有数据附着（`Data-only attached, reporting zero bars`），要显示信号格须有 CS 附着或 IMS 注册。来电在 12 月 8 日凌晨的手动测试中立即挂断，之后未再测。两项都未处理。

### 9.23 卡 2 的服务状态与网络拒绝通知

第 9.4 节的 5G 注册发生于换卡前，使用物理卡 1 的主订阅。当前中国移动 SIM 在物理卡 2，辅订阅是唯一活动的订阅。两次试验的 SIM 和槽位均不同，不能据此归因到单一因素。

`cmcc-notices` 轮沿用 `--nas-read-only`。客户端绑定辅订阅后，发送 NAS `0x0003`，订阅 Serving System `0x0024` 和 Network Reject `0x0068` 通知。它只记录当前 NAS 端点的通知，不打印 PLMN 或小区标识，也不更新日常状态缓存。[libqmi 消息定义](https://github.com/linux-mobile-broadband/libqmi/blob/1.34.0/data/qmi-service-nas.json)

| 验收项 | 真机结果 |
|---|---|
| 辅订阅绑定与通知请求 | 两条请求均成功，`result=0 error=0`。 |
| 两次服务查询 | 辅订阅均为 `reg=0 rat=None ps_attach=2`。NR 系统信息均为 `service=2 true_service=0 domain=2`，无拒绝字段。 |
| 约 20 秒观察窗口 | 接收且解析成功的服务状态与拒绝通知均为 0。窗口内未观察到注册变化，也未取得运营商拒绝原因。 |
| 默认数据 | NAS 仍报告主订阅为默认数据；DSD `subscription=1` 给出同一结果。 |

- 内核 SHA-256 前缀 `bbb0d0ec2456`，实际载荷 `0fe3a7a435b9`。首个通知应答及末次计数分别见 `run/s019.log` 和 `run/s020.log`。
- 宿主回归检查绑定后才订阅、拒绝畸形与错误端口的通知，以及通知和查询应答交错。该客户端不会发起 WDS 数据会话。ARM64 构建成功，已核对本轮登记内核与构建产物。
- 27 份快照未见 WDS Start。诊断结束后复用上一份日常载荷恢复桌面；留机后复查实体基带关闭，Wi-Fi 的 IPv4 默认路由走 `en0`。
- 下一组有区分力的对照是同一张无 PIN 锁的 SIM 在卡 1 与卡 2 的表现。保留同一载荷和 WDS 关闭配置，分别核对活动订阅、注册和默认数据。

### 9.24 同卡换槽的卡 2 基线

原诊断只复查辅订阅。`cmcc-slot-baseline` 的内核改为按 NAS `Get Subscription Info` 的 `active=1` 选择复查对象，主、辅订阅使用同一组查询及约 20 秒间隔。通知订阅仅用于诊断客户端；主订阅复查后关闭该客户端，再为辅订阅打开新客户端。WDS 保持关闭，未发出切换默认数据请求。

| 项目 | 卡 2 真机结果 |
|---|---|
| 物理槽及活动订阅 | 物理卡 2 有卡、映射到逻辑槽 2；只有辅订阅 `active=1`。 |
| 射频启用 | 诊断启动流程将 DMS 模式从 `5` 切到 `0`（在线），随后查询未发现硬件限制。 |
| 两次服务查询 | 辅订阅均为 `reg=0 rat=None ps_attach=2`，NR 系统信息未返回拒绝字段。 |
| 两次射频查询 | 均测得 n41，工作信道与 NR 小区信道匹配；NR RSRP 均为 −99 dBm。 |
| 复查窗口 | 两类已解析通知均为 0。 |
| 默认数据 | NAS 单待机报告默认数据为主订阅；DSD `subscription=1` 一致。 |

- 内核 SHA-256 前缀 `b7c8ac49936f`，实际载荷 `1c4c97030d13`。两次读数见 `run/s018.log` 和 `run/s020.log`。
- 宿主回归覆盖主、辅订阅的两次服务查询、通知计数及默认数据查询；ARM64 构建成功。主订阅的真机复查需把当前 SIM 换到卡 1，再复用本轮载荷。注册成功与移动数据可用分别验收。
- `cmcc-slot-baseline-restored` 恢复原日常桌面，Wi-Fi IPv4 及默认路由复查通过，实体基带状态为 `0`。两次进程采样的 SpringBoard 与 backboardd PID 一致。

### 9.25 同一张中国移动 SIM 换到卡 1

用户将同一张 SIM 移到卡 1。两轮均复用卡 2 的内核、辅助盘及启动卷。首轮 `cmcc-slot-one` 在 14.5 秒因宿主命令过滤干扰 Wi-Fi 检查而退出。复测 `cmcc-slot-one-observe` 取消该过滤，并将注册观察与 Wi-Fi 检查分开，采样至启动后 114.6 秒。

| 项目 | 卡 1 复测 |
|---|---|
| 物理槽与应用 | 物理卡 1 有卡并映射到逻辑槽 1，卡 2 无卡。已识别 USIM；当次卡状态报告主、辅 GW 均未分配，应用为 `DETECTED`，有效 PIN 状态未知。 |
| 射频启用 | DMS 从模式 `5` 进入 `0`（在线），查询未发现硬件限制。 |
| 注册 | 约 12 秒取得最后一组基础 NAS 读数，从 `reg=2 rat=None` 变为 `reg=2 rat=LTE`，仍在搜索。之后未采到新的基础 NAS 状态。 |
| 逐订阅复查及默认数据 | 约 10 秒取得最后一组 UIM 读数，USIM 仍为 `DETECTED`。至收尾未见 `READY` 或逐订阅 NAS 及 DSD 启动，本轮未取得附着状态、拒绝通知计数或 DDS 读数。 |

- 复测内核 SHA-256 前缀 `b7c8ac49936f`，实载 `9734bdbfd204`。首组 UIM、上线后 UIM 和最后的基础 NAS 分别见 `run/s005.log`、`run/s008.log` 和 `run/s010.log`。34 份周期快照及 2 份终态日志未见 WDS 事务，没有请求切换 DDS。
- 卡 2 的 USIM 已就绪，卡 1 的观测停在应用绑定之前。两轮未取得同一就绪条件下的注册结果，现阶段先查卡 1 的 USIM 预配流程，再复测注册。
- `cmcc-slot-one-observe-restore` 已恢复日常载荷。Wi-Fi IPv4 默认路由复查成功，实体基带状态为 `0`，SpringBoard 和 backboardd 两次采样的 PID 一致。

#### 上线后重新读取卡状态

`cmcc-slot-one-late` 沿用卡 2 基线的只读载荷。在启动约 45 秒和 92 秒时，通过现有 `poll` 命令再次查询 UIM、NAS 和 DMS。两次均收到新应答：DMS 在线，物理卡 1 仍映射到逻辑槽 1；主、辅 GW 均未分配，USIM 仍为 `DETECTED`，基础 NAS 均在搜索 LTE。两组读数见 `run/cmd-1.log` 和 `run/cmd-2.log`。

[HakiOS 第 37 轮](2026-11-12-upstream-review.md#8-12-月-7-日补查蜂窝网络)也记录了逻辑槽 1 的 USIM 为 `DETECTED`、主 GW 未分配。K90 当前的独立路径缺少主 GW 预配请求。下一步对照原厂的启用决定和应用选择条件；保持槽映射及默认数据订阅不变。

WDS 全程关闭，未取得逐订阅 NAS 或 DSD 读数。`cmcc-slot-one-late-restore` 恢复了日常桌面。`en0` IPv4 及默认路由复查成功，实体基带关闭，SpringBoard、backboardd 和 cameracaptured 两次采样的 PID 均未变。

#### 预配前的核对

卡 1 和卡 2 的启动日志都显示 `PAS_MEM_SETUP` 为 modem `0xf600000`、modem_dtb `0x80000`，都使用完整窗口。此前窗口收缩的故障见 [§9.4](#94-12-月-4-日的实体卡与注册读数)。卡 1 的延迟应答报告 USIM 空闲；首次卡状态标记该槽有效，延迟应答未再次携带可选的有效性字段。

| 阶段 | 下一次验收条件 |
|---|---|
| 选择应用 | 在当前 MPSS 会话读回卡槽映射和卡状态。物理卡 1 映射到逻辑槽 1，只有目标 USIM，当前无 GW 绑定。按原厂顺序区分订阅启用决定和应用选择。 |
| 预配 | 在满足[启用条件](#93-原厂预配记录的采集条件)后，只对当前目标应用发一次请求。将结果与当前 UIM 端点和该笔请求关联，随后重读卡状态。请求成功与 USIM 进入 `READY` 分别记录。 |
| 注册 | 仅在同一次 `READY` 区间比较 NAS 注册和附着；DDS 只读，继续关闭 WDS。 |

只读预检沿用 `modem_nas_trace=1`，仅在独立基带且 WDS 关闭时检查主 GW 候选。它读取基带上线后发出且与当前 UIM 端点匹配的卡状态应答，要求单张实体卡在逻辑槽 1、卡空闲且没有 GW 绑定。预检选择该槽的首个 USIM；应用处于 `DETECTED` 或 `READY` 且带应用标识时，只记录槽位、应用索引、状态和应答事务号。订阅启用仍须单独决定。

宿主回放确认，预检选择首个 USIM，兼容省略可选有效性字段的应答。上线前请求、错误端点或事务号、卡忙、已有辅 GW、缺少忙状态以及 WDS 未关闭时不输出候选。UIM、NAS、SSR、WDS 宿主测试和 ARM64 整核链接成功。

真机 `cmcc-gw-preflight-batch` 在 DMS 上线后的自动重查中记录到 `primary GW preflight txn=6 physical=1 logical=1 app=0 state=1`。卡 1 空闲，应用 0 是 `DETECTED` 的 USIM，主、辅 GW 未分配。基础 NAS 仍在搜索 LTE。全程关闭 WDS，未发送预配、PIN 或默认数据切换请求。日常载荷已恢复，Wi-Fi 默认路由正常，实体基带关闭。

- 卡状态应答先到时，预检等待槽位应答；此前槽位应答到达后没有重试。修订补读一次卡状态。宿主回放覆盖首次取得映射和重读同一映射，均只在补读后产生一次预检。ARM64 整核构建成功。
- 真机 `cmcc-slot-read-order` 使用修订内核 `9324628675fe`。DMS 上线后，槽位应答先到，卡 1 维持物理槽 1 到逻辑槽 1 的映射。预检选中应用 0，状态仍为 `DETECTED`，主、辅 GW 未分配，有效 PIN 状态未知。基础 NAS 搜索 LTE。此次应答顺序未触发补读分支，该分支已由宿主回放验证。
- 复测全程关闭 WDS，未提交 PIN、预配或默认数据切换请求。恢复日常桌面后，Wi-Fi 的 IPv4 默认路由复查成功，实体基带状态读回为 `0`，两次采样的桌面进程 PID 一致。
- 当前 USIM 的订阅启用偏好尚未核实。卡 2 的就绪读数确认了当时的辅 GW 绑定。原厂 `uiccApplicationsEnabled=true` 则来自先前测试过的另一张卡。独立基带的 UIM 卡状态不含订阅启用偏好。
- 备份未包含承载 `qcrilNr.db` 的 `userdata` 分区，无法离线查当前值。此前的原厂订阅读数在开机后取得。本轮原厂移动数据开关状态未知，未启动原厂系统读取该值。

#### 一次性主 GW 预配

- [libqmi IDL](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-uim.json#791) 定义 `0x0038`。请求指定主 GW、启用、槽 1 和刚读出的 USIM 应用标识。驱动不回显应用标识。
- `modem_enroll=1` 仅适用于独立基带诊断（`modem=3 bb=0`），还要求开启 NAS 跟踪并关闭 WDS、PIN 验证和手动数据路径。掌握该卡启用偏好的管理员通过 sysctl 写回当前观察编号，授权一笔请求。已知 PIN 锁定状态阻止提交；`DETECTED` 时应用可能尚未报告 PIN 状态，此时可按上游的预配协议选中应用。请求不携带或验证 PIN。日常诊断、复用及发布载荷入口仍拒绝该启动参数。
- 应用、槽位或基带服务变化，以及观察超时，都会撤销旧编号。预配请求只发一次。同端点同事务返回成功后，驱动最多等待 10 秒，通过只读查询确认同一应用进入 `READY` 且卡状态空闲。仅在绑定目标仍匹配且卡仍在初始化或忙时继续查询。
- 预配确认后，后续卡状态读取仍须匹配原应用标识。收到卡状态通知或 DMS 离线时，结束本次注册观察。宿主回放确认同一应用重读可继续观察；标识变化、卡状态通知或 DMS 服务撤回会使确认失效，并且不会重新发送预配请求。
- `cmcc-primary-observe`（内核 `87c742cbbe08`，实载 `7241a82bcb1c`）在物理槽 1、逻辑槽 1 的预检通过后发送一次 `0x0038`，事务 7 返回 `res=0 err=0`。主 GW 随即绑定。USIM 从 `DETECTED` 经 `CHECK_PERSONALIZATION` 进入 `READY`，就绪时 PIN1 为禁用。
- 同轮 NAS 两次报告 5G 注册，中间回到 LTE 搜索和未注册。首次复读早于 `READY`，旧诊断在此结束确认，因此没有取得与就绪区间关联的分组域附着读数。WDS 全程关闭，未发送 PIN 或默认数据切换请求；RMTFS 向内存副本写入，UFS 基带分区保持只读。
- `12377-cmcc-ready-window` 对匹配的初始化状态继续做有时限的只读复查。宿主回放覆盖首次读到 `DETECTED` 后进入 `READY`、到时未就绪、应用变化和服务撤回；未重发预配。ARM64 构建成功。
- `cmcc-primary-readonly`（内核 `e7c948a014bd`，实载 `9734fbf7a632`）只读复测确认，主 GW 绑定未跨冷启动保留。主、辅 GW 都未分配，USIM 仍为 `DETECTED`，NAS 报告搜索中。该轮未启用预配；有时限的复查路径仍待真机验证。日常载荷已恢复，Wi-Fi 默认路由通过，实体基带为 `0`。
- 宿主回放复现了卡状态查询的竞争：较晚的 UIM 事件订阅恢复会发出普通查询，覆盖确认 `READY` 时正在跟踪的事务。修订将普通查询推迟到确认结束，预配仍只提交一次。NAS、WDS、UIM、SSR 回归和 ARM64 构建成功。
- NAS 服务在 UIM 复查期间下线时，旧逻辑会清除仍在线的 UIM 请求，导致确认超时。修订保留该请求，只清除 NAS 查询状态；UIM 或 DMS 变化仍会终止确认。宿主回放覆盖 NAS 同端口重新上线及随后同一应用进入 `READY`，四组基带回归和 ARM64 构建成功。真机未重发预配。
- DMS 重复公告同一服务时，宿主回放复现了新查询抢占待处理的模式切换应答。修订保留同端点的待处理事务；收到非在线状态后清除 UIM 已复查标记，使后续回到在线时重新查询卡状态。NAS、UIM、WDS、SSR 回归和 ARM64 构建成功。卡状态复查不提交预配或 PIN。
- 真机 `dms-mode-lifecycle`（内核 `c4283f39576a`，实载 `f8f59adce690`）先读到模式 `5`，收到模式切换成功应答，再读到在线模式 `0`。随后复查确认物理槽 1 对应逻辑槽 1，USIM 为 `DETECTED`，主、辅 GW 均未分配。NAS 先后搜索 LTE 和 5G，没有注册。重复公告场景仍由宿主回放覆盖。全程关闭 WDS，未提交预配或 PIN。日常载荷已恢复，Wi-Fi 默认路由正常，实体基带为 `0`。
- UIM 服务重新上线会清除卡状态。旧实现同时清除了 DMS 在线判据；如果 DMS 端点未变，驱动不会再查询其模式，因而无法确认新 UIM 端点返回的卡状态属于在线期间。修订保留已有的 DMS 模式读数，仅在 DMS 端点变化、MPSS 重启或读到非在线模式时失效。宿主回放验证新 UIM 端点的首次查询沿用当前 DMS 状态，ARM64 整核构建成功。
- `cmcc-uim-rebind`（内核 `99fd3066ee03`，实载 `9fe986792d38`）在 DMS 切到在线后重新查询卡 1，随后读取全局待机模式和默认数据订阅。主订阅仍是活动及默认数据订阅，USIM 仍为 `DETECTED`，LTE 和 5G 均未注册。UIM 端点替换本轮未在真机复现。未发送预配或启动数据会话；复位后 loader 身份正确、状态为空闲且常驻区为空。日常桌面与 Wi-Fi 默认路由已恢复，实体基带为 `0`。

关闭 WDS 或启用原版基带接管时，独立基带驱动拒绝启动数据会话，返回 `ENOTSUP`。宿主回放确认手动和普通模式都不改变数据请求状态，也不发送 WDS 消息。

原版 CommCenter 的请求走另一条 QMUX 转发路径。最初的修订拦截了 WDS Start Network `0x0020`，但其他写请求仍可转发，包括 Set Autoconnect Settings `0x0051` 和 Set LTE Attach PDN List `0x0093`。[libqmi 消息定义](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-wds.json)

- `modem_no_wds=1` 时，原版桥仅转发 WDS 的 Stop Network、Get Packet Service Status、Get Current Settings 和 Get Autoconnect Settings。其余 WDS 请求在原通道按原事务号返回 `NOT_SUPPORTED`。宿主回放覆盖开关两态和四个允许转发的请求，ARM64 整核链接成功。
- `modem_no_wds=1` 同时拒绝三种原版 QMUX 请求：UIM Change Provisioning Session、UIM Switch Slot 和 DSD Switch DDS。宿主回放确认卡状态和默认数据订阅查询仍可转发，拒绝应答保留原事务号。此限制仅覆盖列出的消息，实体基带尚未验证。
- 原版 QMUX 客户端创建时记录 QRTR 服务公告的代次。服务撤回后即使沿用同一端口，旧客户端也会拒收消息并丢弃待发送请求，随后向 CommCenter 发送 `RevokeClientId`。宿主回放确认重复公告保留原代次，同端口重新上线产生新代次，撤销旧客户端不影响新客户端。ARM64 整核构建成功，实体基带尚未验证。
- `qmux-generation-desktop` 只替换内核（`ca4b292711c0`，实载 `517a17506753`）。K90 正常启动，基带桥发布 22/22 个 IOKit 服务。候选和恢复轮的 Wi-Fi 默认路由均通过，CommCenter 与四个桌面进程在两次复查中 PID 未变。实体基带全程关闭，真机未触发客户端撤销。
- 服务公告可保持不变，而 QMUX 客户端编号在 254 次释放和重分配后回到旧值。队列现在同时校验客户端分配代次与当前服务公告。宿主回放确认旧请求失效，旧应答被跳过且不消耗待处理的异步读取，新应答仍可完成读取。
- `qmux-lifetime-screen-check`（内核 `ab2da2d04282`，实载 `e0e594f463cd`）通过 ARM64 构建、桌面启动和 Wi-Fi 默认路由检查。启动日志确认发布 22/22 个服务。此轮实体基带关闭，队列行为仍由宿主回放验证。恢复日常载荷后 Wi-Fi 正常，五个系统进程的 PID 在留机复查中未变。
- `policy-desktop` 使用修订内核 `08186b25e3d1` 冷启动。随后只替换辅助盘里的 `annsh`，核对设备上的二进制与打包记录一致。两轮均通过桌面和 `en0` 默认路由检查，CommCenter 与桌面进程的 PID 在留机复查时未变。实体基带全程关闭。
- 原版接管停在 [BBUpdater 打开 APTicket 失败](#922-bbupdater-在首读前打开-apticket-失败)，此时还未建立 QMUX。拿到匹配的授权输入后，依次验证 Sahara 首读及 Hello 往返、BBUpdater 完成、QMUX 客户端创建、节点 0 的 QMI 往返，以及原版 SIM 回调和设置状态。
- `CoreRepairKit` 的本地化资源将 `CELLULAR_FOLLOWUP_TITLE` 译为「检测到蜂窝网络问题」。`mobilerepaird` 的 `MRBasebandComponentHandler` 使用该标题。23G90 的 `CRBasebandStatus` 用 `Baseband` 加 `Failed` 组成状态键，经 `_checkForComponentFailureInDefaults:` 查询已保存的失败状态。原版 framework 从 `com.apple.mobilerepaird.systemhealth` 偏好域或 `/var/mobile/Library/Preferences/com.apple.mobilerepaird.systemhealth.plist` 读取此键。健康状态事件也可经 `postComponentStatusEventFor:status:withReply:` 交给组件处理。
- `idle-io-late` 在实体基带关闭时只读确认，系统健康文件的 `BasebandFailed` 为 `true`。此轮没有改变该状态。何时写入、哪一次组件检查触发了状态变更，以及原版接管成功后是否清除警告，仍待验证。
- [锁屏探针](2026-12-01-rca-p9-sleep-wake-chain.md#107-随系统关屏请求自动停刷)在实体基带关闭时捕获到 `CommCenter` 为该通知包查询 `Cellular_Issue_Detected`，随后 SpringBoard 收到亮屏请求。23G90 的 `libBasebandManager.dylib` 在 `HealthModule::sendUserNotificationForCellularDiagnostics` 使用这个键。尚未确认触发该分支的健康事件与 `mobilerepaird` 保存的 `BasebandFailed` 是否由同一次检查产生。
- 静态核对 23G90 的 `libBasebandManager.dylib`，`KeyBasebandBootState=BasebandBootStateDead` 会经过 `0x2a26ac940` 分支调用 `sendUserNotificationForCellularDiagnostics`。同一个本地化键还有其他调用位置；当前运行日志没有单独记录 `KeyBasebandBootState`，无法从本地化键确认实际进入了该分支。

#### 开机自动激活

用户 12 月 7 日授权每次开机自动激活卡 1，并允许打通数据通路后用几个测试包验证。Android 由 QCRIL 在开机时发出同一预配请求，HackiOS 的独立基带此前只能逐次授权。

- `modem_enroll=2` 沿用 `modem_enroll=1` 的全部前提：独立基带、NAS 跟踪、关闭 WDS 与 PIN 验证、物理槽 1 对应逻辑槽 1，已知 PIN 锁定时不提交。工作线程拿到当前观察编号后自动提交，每次开机最多一次。宿主回放确认只发送一次请求。
- `cmcc-auto-activate`（内核 `d074743bffed`，实载 `07966447c137`）冷启动后，预检通过即发出请求，事务 7 返回 `res=0 err=0`。USIM 经 `CHECK_PERSONALIZATION` 进入 `READY`，PIN1 为禁用。约 0.5 秒后 NAS 报告 5G 注册，分组域附着值为 `1`。
- 注册约 90 秒后回到 LTE 搜索。约 110 秒时收到卡状态通知，就绪区间结束；随后短暂未注册，约 116 秒重新注册，约 206 秒再次搜索。全程未启动 WDS。
- 轮次结束时内核以 `returned-held` 返回，run-auto 复位后 loader 回到空闲，与此前的独立基带轮次相同。随后恢复的日常载荷 `551929d191d0` 通过 Wi-Fi 默认路由检查，实体基带为 `0`。
- `cmcc-auto-diag`（内核 `76a8d24fc5b3`，实载 `c5312423d700`）用 `modem_nas_system_info=2` 在每次注册变化时读取系统信息、选网设置和信号。注册时 NR 为完整服务、仅分组域，RSRP 为 −94 dBm（3 格）。约 90 秒后 NR 无服务，LTE 为有限区域服务；未收到网络拒绝指示，禁用制式为 0。选网设置的使用方式为 `1`（语音优先），语音域为 `3`（PS 优先）。
- 语音优先的终端取得不到 IMS 语音时会离开 5G 或 LTE。HackiOS 尚未完成 IMS 注册，与约 90 秒后离开 5G 的现象一致，下面的对照支持这一判断。
- `modem_nas_usage=2` 通过 `0x0033` 把使用方式设为数据优先，持续到基带下次上电，不写永久配置。数据优先只影响语音能力，HackiOS 的通话功能尚未验收。`cmcc-auto-usage`（内核 `57ef33d6565d`，实载 `dc4d6718d5f8`）在激活前发送，设置成功；订阅激活后读回又是 `1`，约 90 秒后仍掉线，提前结束。
- 修订后，驱动在每次 SIM 进入 `READY` 后发送。`cmcc-auto-ready-usage`（内核 `1e9e658859bd`，实载 `9daa6a6917ce`）注册 5G 后读回 `2`，约 90 秒处没有掉线。约 110 秒收到卡状态通知，读回变回 `1`；驱动重新发送后恢复为 `2`，约 6 秒后重新注册 5G。此后直到约 340 秒轮次结束，注册状态没有变化，四次采样均为已注册。
- 三轮都在 `READY` 后约 110 秒出现一次卡状态变化，期间约 6 秒无服务，原因待查。
- `daily-modem`（内核 `1e9e658859bd`，实载 `8e60003758ae`）在日常参数上开启自动激活和数据优先，WDS 关闭。注册后的主屏截图中，状态栏只有 Wi-Fi 和电量，没有蜂窝信号或运营商名；锁屏后仍为已注册，Wi-Fi 默认路由正常。状态栏显示尚未接通，暂不纳入日常载荷，手机已恢复关闭实体基带的日常载荷 `b5ed8d3c6a3e`。

#### 独立诊断的请求范围

- `--nas-read-only` 仅使用独立基带驱动。需要扫描和注册时，DMS 可将本次运行的射频切为在线；RMTFS 写入由内存副本接收，UFS 基带分区只读。
- 订阅读数使用专用 QRTR 客户端。NAS `Bind Subscription` 只设置该客户端的订阅上下文，事件注册也只用于该客户端。
- DMS 在线并读回当前卡状态后，USIM 尚未就绪时只读取 NAS 全局待机偏好和 DSD 当前默认数据订阅。达到 `READY` 后仍可启动逐订阅查询。宿主回放核对了两笔全局请求，以及就绪后发出的首笔 `Bind Subscription`。NAS、UIM、WDS、SSR 回归和 ARM64 构建成功。
- 卡 1 真机轮 `cmcc-standby-before-ready` 读到单待机模式 `1`，活动订阅掩码 `0x1`，NAS 的活动与默认数据订阅均为 `0`，DSD 对应编号为 `1`。三项均指主订阅。物理槽 1 仍映射到逻辑槽 1，USIM 为 `DETECTED`，主、辅 GW 均未分配。此次停滞时，活动订阅和默认数据订阅已一致；仍需确认本卡的启用偏好和 GW 预配条件。
- 内核 `0be6807e8954`，实载 `3cc624119acb`。只读轮未绑定 NAS 客户端订阅，未发送预配请求，WDS 关闭。恢复日常实载 `29218262e417` 后，Wi-Fi 默认路由正常，实体基带为 `0`。
- 同一 UIM 端点可以在换卡或更换应用后继续报告 `READY`。独立 NAS 客户端收到当前端点的卡状态或槽位通知时结束本次采样；已有采样时，匹配的卡状态重读也结束该采样。宿主回放确认旧 NAS 应答不再被接收，客户端随后关闭，不再发送请求。
- 逐订阅客户端现在记录已确认的 USIM 就绪区间，并在注册和附着日志中输出同一 `ready` 编号。宿主回放确认，仅有 SIM 缓存报 `READY` 时仍只读全局状态；区间变化后丢弃旧应答。DMS 离线会结束当前就绪区间。
- `cmcc-ready-interval`（内核 `083a03d8a33f`，实载 `f531bd619230`）确认卡 1 仍为 `DETECTED`，只执行全局读取。主订阅是活动及默认数据订阅，LTE 和 5G 仍在搜索。未发送预配或启动数据会话；日常载荷恢复后 Wi-Fi 正常，实体基带关闭。
- 宿主回放复现了另一个问题：第一次就绪区间中断后，后续就绪区间不会再启动逐订阅查询。修订在旧客户端关闭后才允许新编号启动查询，同一编号不重复启动。新客户端不接收旧客户端的应答。
- NAS 服务下线后可用相同 QRTR 端口重新上线。宿主回放中，两次服务通知都发生在下一次轮询前，旧的 `Bind Subscription` 应答仍可推进原查询。修订在选中的 NAS、DMS 或 UIM 服务撤回或更换时结束查询。回放确认原 NAS 端口重用时旧应答被拒绝，重复宣布和其他端点的撤回不影响查询。真机尚未复现端口重用。
- 专用客户端也订阅 DSD 的服务变化。已选 DSD 端点撤回或更换时结束查询，避免同端口重新上线后接受旧的 `Get Current DDS` 应答。宿主回放覆盖同端口重用、重复公告和撤回非选中端点。实现只增加本地 QRTR 服务监听，不发送 `Switch DDS`。
- QRTR 宿主回放发现，原服务没有显式撤回时，同一端口换成其他服务也会覆盖旧记录，但订户收不到撤回通知。修订在通知新服务前先通知订户原服务已经撤回；同一服务的重复公告不触发撤回。回放复现了修订前的漏报，修订后通过，ARM64 整核构建成功。
- PDC 使用专用客户端监听选中的服务。收到初始公告后才发查询。服务撤回、更换、基带重启或 UIM 状态更新时终止查询。宿主回放确认同端口重新上线后拒收旧应答和指示；真机尚未复现端口重用。
- PDC 等待初始公告的时限为 5 秒。宿主回放分别覆盖公告缺失和公告超时，两种情况都关闭专用客户端，未发送配置查询。
- PDC 查询的是基带已选中的运营商配置。修订后，DMS 在线且当前 UIM 卡查询已经结束时，可以在卡存在但 USIM 尚未就绪的情况下查询。逐订阅 NAS 查询仍要求 `READY`。宿主回放覆盖无卡、卡查询未结束、卡存在但尚未就绪三种情况，并核对两项 PDC 请求和响应匹配。
- `cmcc-pdc-before-ready` 真机确认物理槽 1 对应逻辑槽 1，USIM 应用 0 为 `DETECTED`，主、辅 GW 均未绑定。NAS 搜索 LTE 和 5G，均未注册。此轮未发卡预配、切换默认数据或 WDS 启动请求。
- PDC 报告主订阅没有活动配置，但有待生效项；辅订阅有活动配置。修订后的 `Get Config Info` 优先使用活动项 ID，仅有待生效项时才使用该项 ID。两条路径均由宿主回放验证。
- `cmcc-pdc-pending-profile` 复测中，主订阅待生效配置与辅订阅活动配置都带中国移动标记，版本均为 `0x0a012012`。两项只比较版本和运营商标记，未比较完整配置 ID。USIM 仍为 `DETECTED`，主、辅 GW 均未绑定，NAS 仍在搜索。待生效配置没有激活，未确认分组域附着。
- 首轮内核 SHA-256：`bc4450647e318a04e5d2de8347746aad1d7c559b31a4492a924656121522d08f`，实载：`2830c2dd250874de2091cc851de9da06a833d21c661804dca15a762f4bd38543`。
- 复测内核 SHA-256：`a6c44604f186703d5ad7d2ab8cb1d934af63198107c6a60cfd1493e12b326117`，实载：`8399dbe60c6738ea48b329e0365d01353531e9b6c926a07adbc62b2acfde9f9b`。
- 两轮均关闭 WDS，未再次预配。复测结束后恢复日常实载 `7c30f0151a71e3939164f1d5679a1567022089530b66bde89867163f31318bf6`，Wi-Fi 默认路由正常，实体基带关闭。
- `cmcc-card-notice-short` 使用内核 `31cf3418c5fe`、实载 `45c9ad5a0b28`。卡 1 仍映射到逻辑槽 1，USIM 为 `DETECTED`，主、辅 GW 均未绑定。NAS 搜索期间先报告 LTE，后报告 5G；注册状态保持 `2`（搜索中）。真机未进入逐订阅查询，终止旧查询的分支由宿主回放验证。
- 同轮启动日志确认 modem 和 modem_dtb 的 `PAS_MEM_SETUP` 都使用整段 carveout（`0xf600000`、`0x80000`）。第 9.4 节记录的窗口收缩未复现；卡 1 的订阅启用条件仍需单独核对。
- `nas-endpoint-card-one` 使用内核 `9edade096a58`、实载 `f74ecb6f3b40`。DMS 上线后，物理槽 1 仍映射逻辑槽 1，USIM 应用 0 为 `DETECTED`，主、辅 GW 均未分配。两次留机读数都是 LTE，NAS 日志报告搜索中。未进入逐订阅或 DDS 查询，服务替换分支仍只由宿主回放覆盖。
- 此轮 `UIM Get Configuration` 返回 `automatic=0 halt=0`。这两个字段属于基带配置，不能据此确认当前卡的原厂订阅启用偏好。未发送预配、PIN、DDS 切换或 WDS 启动请求。
- 卡 1 的[单次预配](#一次性主-gw-预配)已观察到 `READY` 和间歇性 5G 注册，主订阅绑定未跨冷启动保留。后续需要确定启动时订阅启用的来源，再验收分组域附着。切换默认数据订阅、启动数据会话和实际流量验收另行授权。

#### 自动定位探针

`cmcc-slot-read-order` 虽关闭了 WDS，内核仍在 LOC 事件注册成功后自动启动了 15 秒的定位探针。修订将自动启动改为 `modem_loc_probe=1` 显式启用，保留 LOC 能力查询、事件注册和手动定位入口。宿主测试覆盖默认不发送定位启动请求，以及显式启用后只发送一次并安排限时停止。

`cmcc-loc-opt-in-check` 使用修订内核 `80f448349e60`，复用上一轮的辅助盘和启动卷。DMS 上线，卡 1 的主 GW 预检仍能选出 USIM。LOC 事件注册成功，启动快照和桌面后的复读均未记录定位启动、停止或位置报告。

#### 12 月 13 日移动数据与 IMS 注册根因收尾

12 月 13 日在 `12377-p13-ipa10` 至 `12377-p13-ipa19` 连续定位并解决了阻碍移动数据与 IMS 注册的五处底层契约问题，未引入任何 UI 注入或纯色兜底：

- WDS 档案初始化与端口绑定生命周期：`annibale_bb_qmux.h` 改为对 `BBQ_WDS_DELETE_ALL_PROFILES (0x00cd)` 返回 `BBQ_ERR_NOT_SUPPORTED` 并放行 `BBQ_WDS_RESET_MODIFY_PROFILE (0x00c7)` 到 MPSS，解除 `WDS 0x20` 被拒；同时删除 `BBQ_WDS_STOP_NETWORK` 应答里清空 `c->wds_mux_id` 的语句，对齐高通 QMI 规范中 `WDS_BIND_MUX_DATA_PORT (0x00a2)` 随 WDS 客户端生命周期保持的语义，修复断连重拨后 `mux` 退回默认值 `1` 的问题。
- IPA 5.5 硬件端点寄存器：`annibale_ipa_ep.inc` 修正 `IPA_EP_SEQ(2)=0x4`、`IPA_EP_STATUS(2)=0x22d` 与 `IPA_EP_PROD_CFG(24)=0x1`，解除 WAN 上下行管道停滞。
- 原生蜂窝接口与 Skywalk 转发：`annibale_ipa.c` 与 `annibale_ipa_data.inc` 将 `pdp_ip0..3` 改为 `IFNET_FAMILY_CELLULAR`、`IFT_CELLULAR`、`IFF_POINTOPOINT | IFF_MULTICAST | IFF_SIMPLEX`、`DLT_RAW` 零字节 L2 头并移除 `annibale_ipa_arp.inc`。
- `rd0` 委托打通：`pdp_ip0..3` 从 legacy `output` 改为 `IFEF_TXSTART`（`ipa_start` + `ifnet_dequeue`）并去掉 `IFNET_INIT_NX_NOAUTO`，让 XNU 自动挂载 Skywalk compat netif 与 flowswitch。此前 `NA(pdp_ip1) == NULL` 导致 `if_redirect.c` 静默丢弃 `rd0`（`CoreTelephonyHOVI`）发往 P-CSCF 的 TCP SYN；挂载后 `rd0` 与 `ipsec2/ipsec3` 双向转发立即可用。
- SIM 激活与 `Personality`：`bb_sim_activation=1` 启用后，`ActivationCarrierBundleHandler` 完成 `Personality` 激活并解锁 VoLTE/VoNR。
- Apple 私有 `WDS 0x5561` IPv6 DAD 通知：反汇编 23G90 `libCommCenterMCommandDrivers.dylib` 确认 `DATA.QMIContext` 在 `fIPv6ConfigTimer` 期间等待 WDS 指示 `0x5561`（TLV `0x01`，17 字节：16 字节 IPv6 加 1 字节前缀长度）；标准 SM8750 MPSS 不发送该指示，导致 `pdp_ip1` 在 10 秒后以 `kDADMissing` 拆链。`annibale_ipa.c` 在 `ipa_send_mbuf` 检测到非链路本地 ICMPv6 DAD NS（源地址 `::`，类型 135）时调用 `annibale_bb_notify_ipv6_dad` 合成 `0x5561`，`CommCenter` 随即完成校验并启动 IPsec ESP 与 SIP REGISTER。
- 默认参数对照与后续收尾（`12377-p13-ipa20` 至 `12377-p13-ipa24`）：
  - `WDS 0x22` 失败指示根因：反编译 23G90 `libCommCenterMCommandDrivers.dylib` 的 `QMIDataContextIPBase::handleActivateResponse` 与 `QMIDataContextIPAggregator::qmiOnline` 确认，`WDS_START_NETWORK (0x20)` 返回失败且 `TLV 0x11` 详细原因类型为 `6`（3GPP，如中国移动 5G SA 对 IMS APN IPv4 返回原因码 `51` 仅允许 IPv6）或 `1`（MobileIP）时，CommCenter 推迟清理失败族并等待 `WDS_PKT_SRVC_STATUS_IND (0x22)`；标准 SM8750 MPSS 不对失败的 `0x20` 发送 `0x22`，导致双栈激活中 IPv6 停留在 `qmiOnline: pend`。
  - `WDS 0x22` 失败指示补发：`AnnibaleBasebandWds.inc` 在 `BBQ_WDS_EVT_START_FAIL` 路径上由 `bb_wds_notify_start_failure()` 复制原 `TLV 0x10/0x11` 并附加 `TLV 0x01/0x12` 合成 `WDS 0x22`，使 `modem_nas_usage=2` 下 `pdp_ip1` IPv6、`rd0` 委托与 `ipsec2/ipsec3` 均可稳定拉起。
  - 共用 NAS 端口与控制中心 Wi-Fi 切换稳定性：`annibale_qrtr.c` 对 GLINK `EAGAIN` 的 `QRTR_RESUME_TX` 入队并在后续发送与 `qrtr_fresh()` 优先补发，消除共用 NAS 端口阻塞；`annibale_net.c` 用 `net_tx_lock` 同步 `net_link_up` 读写，`wifi/lx/src/lx_join.c` 的 `station_leave()` 在去认证与拆除对端/密钥前先下线链路并等待 50 ms，消除控制中心关/开 Wi-Fi 时的并发竞态。
  - IPA 活动态 SSR 保护：反汇编原厂 K90 `ipam.ko`（`ipa3_lcl_mdm_ssr_notifier_cb`、`ipa3_q6_post_shutdown_cleanup`、`ipa3_halt_q6_gsi_channels`）和 `gsim.ko`（`gsi_halt_channel_ee`）并经 `p13-ipa21-ssr1` 实测确认，`PAS_SHUTDOWN(4/38)`、AOSS `load_state off` 与代理投票释放均可安全完成，而未停 Q6 EE GSI 通道即执行二次 `modem_bringup_sequence()` 会触发整机 `PS_HOLD@RESET type HARD_RESET`。`annibale_modem_ssr.inc` 在 `!annibale_ipa_return_safe()` 时停机留离线，不再触发整机硬复位。
  - 默认参数更新：`tools/k90auto/make-payload.py` 与 `xnuloader/mkstandalone.py` 默认改为 `modem=3 bb=1 ipa_data=1 modem_no_wds=0 bb_sim_activation=1 modem_nas_usage=2`，`tools/k90auto/package.py` 默认启用 `BB_INJECT=1`。
- 真机验收（`p13-ipa19-final` 与 `p13-ipa21-live`）：`p13-ipa19-final`（内核 `0ed0e03efc1e`，实载 `3a7fd0d74e4a`）完成 5G `kNR` 与 `kLTE` 双制式 `IMS Voice+Sms` 注册（`IMS registered for SMS: true`）、ESP 7 收 / 13 发零错误、`pdp_ip0` 双栈收发 1.16 MB（`tx=953/txc=953`，`rxe=1441/0`）。`p13-ipa21-live`（`modem_nas_usage=2`）连续运行 13 分钟以上零 MPSS 崩溃，并完成控制中心 Wi-Fi 关/开切换与 5G 接管验证。
- 真机验收（`p13-ipa24-final` 与剩余边界）：`p13-ipa24-final`（内核 `7cc5e284139b`，纯默认 `modem_nas_usage=2`）由 `WDS 0x22 fail ind sent cid=8 mux=2 ip_ver=4 vcer=6:51` 立即放行 `pdp_ip1` IPv6、`rd0` 与 `ipsec2/ipsec3`（SIM 刷新后自动重建），并通过控制中心 Wi-Fi 关闭与双栈回连；纯蜂窝上行发包（`tx=972`）后第 217 秒仍触发高通 Smart Transmit 许可断言 `rtsar_framework.c:3546:Smart Transmit License Check Failure Code (1, 1, 1)`，SSR 保护仅下电基带（`left off: IPA active`），iOS 桌面与 Wi-Fi 全程正常未复位。
- 5G SA VoNR 通话与短信白屏修复（`12377-p13-ipa25` 至 `12377-p13-ipa26`）：
  - `avconferenced` 媒体服务放行：`userland/mkjobs.py` 从 `DENY` 移除 `avconferenced`，解除 `AVCAudioStream` `xpc_error=[3: No such process]` 导致的 `MediaError` 与 `SIP CANCEL`。
  - `QMI QOS BIND_DATA_PORT (0x04/0x002b)` 端点补全：反编译 `libCommCenterMCommandDrivers.dylib` 的 `QMIQOSClientIP::bindDataPort_sync` 确认 Apple 仅发送 `TLV 0x11`（`mux_id`，11 字节），省略了高通 SM8750 要求的 `TLV 0x10`（`ep_id = {4, 1}`），导致 MPSS 对 4 个 QOS 客户端全部返回 `err=0x30` 且不下发 5QI=1 语音专用承载指示 `0x0031`，触发 `LocalQualityOfServiceTimeout`。`annibale_bb_qmux.h` 复用 `bbq_wds_rebuild_bind` 为 `0x04/0x002b` 补齐 `TLV 0x10` 后，4 个客户端均返回 `err=0x0`，拨打 `10086` 随即收到 `QMI_QOS_GLOBAL_QOS_FLOW_IND (0x0031)` 并完成 `SIP/2.0 200 OK` 接通。
  - Apple 私有 `AUDIO (0xe1) NotifyIpVersion (0x0038)` 应答：反编译 `libIPTelephony.dylib` 的 `AVCRTPStackController::handleNotifyIpVersionResp_block_invoke` 确认该调用仅检查 QMI 结果为 `0`；`AnnibaleBaseband.cpp` 的 `bb_private()` 改为返回成功，消除 `RTPManager::stackError [error=Bambi: Unknown Error]`。
  - 短信白屏根因：`MobileSMS` 白屏时发送 `SIGABRT` 采集 `imagent` 堆栈，确认 `imagent` 主线程阻塞于 `-[IMMessagesBlastDoorInterface defuseSMSDictionary:error:]` 对 `MessagesBlastDoorService` 的同步 XPC 等待。`MessagesBlastDoorService` 在 `BlastDoor.Sandbox.initialize` 中调用 `sandbox_check(getpid(), NULL, SANDBOX_FILTER_NONE)` 读到 `0` 后反复触发 `BlastDoor cannot run unsandboxed.` 崩溃。
  - 沙盒状态契约修复：`miniamfi_entitlements.cpp` 新增 `miniamfi_entitlement_present()`，`kern_minimac.c` 实现 `SANDBOX_SYSCALL_CHECK (2)` 在 `operation == 0` 时按容器标签或 `com.apple.private.sandbox.profile:embedded`、`com.apple.private.sandbox.profile`、`seatbelt-profiles` 权限返回 `1`；具体操作检查保持返回 `0` 放行。
  - 真机验证：`p13-vonr-qos1`（`12377-p13-ipa25`）在默认 `modem_nas_usage=2` 下拨打 `10086` 完成 5G SA VoNR 接通（通话 `00:08`，`avconferenced` `AudioIO micProcsCalled=479/479, packetsSent=479, speakerProcsCalled=479`，`pdp_ip1` 401 收 / 410 发零错误，`rd0` 397 收 / 397 发零错误，正常 `SIP BYE` 挂断）；`p13-vonr-sms1` 与 `p13-vonr-sms2`（`12377-p13-ipa26`）验证 `MessagesBlastDoorService` 常驻零崩溃、`MobileSMS` 首次打开正常进入会话列表及 `10086` 对话页、同开机拨打 `10086` 接通 4 秒（`pdp_ip1` 282/285、`rd0` 278/274 零错误），并经用户外线实测在基带在线窗口内来电振铃与接通正常。
  - 来电与时长边界：挂断后至开机约 217 秒处，基带因缺少 AP 侧 QWES/Smart Transmit 许可供给触发 `rtsar_framework.c:3546` 断言并由 SSR 保护安全下电（`modem_state=0`、`mpss_stops=1`、`nas_reg=-1`），状态栏随之变为无服务且后续外线呼叫提示「已关机」。
- Smart Transmit 许可供给根因修复（`12377-p13-qtee3`，2026-12-13）：
  - 根因与协议：反编译同平台 SM8750 `ssgtzd`、`qseecomd`、`librpmb.so`、`libdrmfs.so` 与 `libdrmtime.so` 确认，MPSS 通过 QRTR 向 APPS 的 `qteels_v01` 服务（服务号 `1059 / 0x423`，v1，实例 0）发送 `0x0020/0x0021` 加密许可校验请求（Smart Transmit `FID 1118`），APPS 须经 QTEE SMCInvoke 调用 `qwes` TA 的 `CPFM` 对象（`UID 119`，`op=4 CheckSecured` / `op=7 CheckFeatureIds`）并将加密应答以 QMI 指示 `0x0020` 回传给 MPSS。此前 HackiOS 未发布 `0x423` 服务，MPSS 在约 217 秒超时断言。
  - 原生 UFS RPMB 与描述符查询：`annibale_ufshc_rpmb.inc` 实现 W-LUN `0xC4` 的 SCSI `SECURITY PROTOCOL OUT (0xB5)`、`SECURITY PROTOCOL IN (0xA2)`、`REQUEST SENSE (0x03)` 以及只读 UFS `QUERY REQUEST (0x16)` `READ DESCRIPTOR (0x01)`（仅允许读取 Device `0x00`、Geometry `0x07` 与 RPMB Unit `0x02/0xC4`）。`annibale_ufshc_rw.inc` 的白名单继续拒绝 `0xC4` 上的 `READ(10)` 与普通写操作。
  - QTEE ShmBridge、SMCInvoke 与三个 QSEE 监听器：`annibale_qtee.c` 与 `annibale_qtee_fs.inc` 实现 ShmBridge 启用与注册（支持 Gunyah 自有者与 HLOS VMID 两种格式）、SMCInvoke 同步 `INBOUND_REQ_NEEDED (3)` 回调循环，以及 RPMB（`0x2000`）、FS（`0x0a`，只读解析本机 UFS `persist` ext4 的 `/data/pfm` 载入内存 VFS，不回写 `persist` 分区）和 TIME（`0x0b`）三个监听器。
  - UEFI 残留监听器注销与 RPMB 块长对齐：`xnuloader` 保持 UEFI Boot Services 未调用 `ExitBootServices`，UEFI `QseeComDxe` 注册的旧 `0x2000` 监听器留在 QTEE 导致 `IRegisterListenerCBO_register` 返回 `-99`（`OBJECT_ERROR_BUSY`）；收到 `-99` 时调用 `TZ_OS_DEREGISTER_LISTENER (0x72000202)` 注销后重注册成功。`qtee_listener_dispatch_rpmb` 入口按需读取 UFS Geometry 描述符 `bRPMB_ReadWriteSize`，避免 QTEE 跳过 `RPMB_INIT` 直接发起多块 `RPMB_READ` 时触发 UFSHCI `OCS=3`。
  - QRTR `qteels_v01` 服务端：`annibale_modem_qteels.inc` 在 `modem_start_local_services()` 中发布 `0x423` 服务，收到请求后即时回复 QMI 应答（`TLV 0x02` + `TLV 0x10`），由独立内核工作线程调用 `annibale_qtee_pfm_check()` 并回发 `0x0020` 指示。
  - 真机验证：`p13-qtee3`（内核 `12377-p13-qtee3`，SHA-256 前缀 `db3e75b5e92b`，纯默认参数）实测 `persist` 载入 23 个文件、`QSEOS deregister lid=0x2000 -> sr=0 r1=0`、三个监听器与 `CPFM (UID 119)` 全部就绪、UFS 4.0 RPMB 读出 `spec=4.16 size_mult=28672 rel_wr_sec_c=64`、`qtee_pfm_ok=7/7`（`qtee_pfm_err=0`、`qtee_rpmb_ops=23`、`qtee_fs_ops=279`）。
  - 长稳、纯蜂窝双栈与短信验证：同轮连续运行 16 分钟以上 `modem_state=4`、`nas_reg=1`、`nas_radio=12`（5G SA）、`mpss_stops=0`，零 `rtsar_framework.c:3546` 断言，`SpringBoard`/`CommCenter`/`MessagesBlastDoorService` 进程 PID 稳定；关闭 Wi-Fi 后实测 `State:/Network/Global/IPv4` 与 `IPv6` 主接口均为 `pdp_ip0`（双栈 DNS 就绪），纯 IPv4 TCP/HTTP/HTTPS、纯 IPv6 HTTP/HTTPS 与双栈 HTTPS 均返回 200；用户同步实测原生短信发送与接收均正常。宿主单测 `test-annibale-qtee.py`、`test-annibale-modem-loader.py`、`test-annibale-modem-voice-wms.py`、`test-ufs-handback.py` 全部成功。

#### 12 月 16 日联通单卡开机后无服务

[#20](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/20) 使用顶层 `6356a5a`、内核 `80ace49`。该机 UFS 报告 `bRPMB_ReadWriteSize=248`，驱动却将所有设备的单次传输限制为 64 帧。宿主已复现这处读取失败。

- 第 40 秒：QTEE 请求读取 82 帧（41,984 字节）。响应能放入 65,536 字节的监听器缓冲区，但 `ufshc_rpmb_xfer()` 在提交 `SECURITY PROTOCOL IN` 前返回 `EINVAL`。日志为 `e=22 num_blks=82 cnt=82 spi_blks=82 req_type=0x04 rel_wr=248`。
- 第 40 至 43 秒：`CPFM op=4` 共四次返回 `res=20`。首笔 `qteels` 记录为 `status=6 resp=0B send_err=0`，即成功发出了校验失败的应答。
- 第 48 至 49 秒：MPSS 报 `rtsar_framework.c:3546:Smart Transmit License Check Failure`，随后下电。IPA 仍在运行，基带未自动重启。

`annibale_ufshc_rpmb.inc` 的传输入口和命令白名单改用同一项长度检查，按设备描述符和 UFS 槽位缓冲区容量限制传输。QTEE 可以跳过 `RPMB_INIT` 直接读取，驱动保留它提供的请求帧。

`test-annibale-qtee.py` 使用实际监听器、RPMB 传输和命令检查代码，模拟控制器。旧代码复现了相同的 `e=22`。修复后，248 帧配置一次读回 82 帧，64 帧配置按两份请求分别读回 64 和 18 帧。超出设备或槽位容量的请求仍被拒绝。

`v0.3.4` 的内核 `9ff16cf3` 已包含修复 `c8102945`。[12 月 18 日原机反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/20#issuecomment-7840928978)显示，测试内核下联通单卡大多数时候能持续驻留 5G。偶发无信号时未采到日志，原因待查。

#### 12 月 21 日双卡激活指示复核

[#20 后续反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/20#issuecomment-7904150476)涉及移动与联通双卡。内核 `42c4e94f` 已按槽位分别保存 SIM 身份，拔卡时清理未完成的读取，并按订阅分开 NAS 端口。

内核 `42c4e94f` 的 `annibale_bb_activation.h` 将卡预置 TLV `0x50/0x51` 设为 `2`，与 23G90 的逐卡解析结果有冲突。按本地系统镜像中的指令和字符串表计算，两槽结果相同。

| TLV 原值 | 命令驱动写入的值 | CommCenter 的 `CardProvisionedState` | 日志名称 |
|---|---|---|---|
| 2 | 1 | 3 | `kCardProvisionedStateProvisioningFailed` |
| 3 | 2 | 1 | `kCardProvisionedStateProvisioned` |

- `libCommCenterMCommandDrivers.dylib` 在 `0x23e29c320` 和 `0x23e29c694` 分别读取 `0x50` 和 `0x51`。回调 `0x23e29db14` 和 `0x23e29dcac` 从常量 `0x402010300` 中按原值选一个字节，分别写入偏移 8 和 9。
- `CommCenter` 在 `0x1012e3010` 对 `getCardProvisioningStatusVersion() == 1` 另行处理。逐卡分支在 `0x1012e3110` 选取对应槽位的字节，减一后查 `0x10198f00c` 的表 `{3, 1, 2}`。该表的输入已经过命令驱动转换。
- `libCommCenterBase.dylib` 的 `subscriber::asString(CardProvisionedState)` 位于 `0x23defa360`，名称表起于 `0x2791b1420`。以上结论仅适用于卡预置字段，服务预置字段 `0x4f` 单独解析。

[外部测试记录](https://github.com/K90Hackios-Dev/hackios-redmi-k90-annibale/blob/3a3e6a83e21ff2e273539086424e2fb8b1648326/docs/analysis/2026-12-21-k90-dualsim-nx789j.md)报告卡 2 数据、VoLTE 和 IMS 短信可用。该轮同时调整了激活时机，启用 `bb_wds_attach=2`。[外部内核](https://github.com/K90Hackios-Dev/hackios-xnu-kernel/commit/bf264d01d774fddf911d538a5d41b2125deb68b9)还指定了联通 APN `3gnet`，向客户端合成 WDS 连接指示。单改预置值的效果和原机实际执行的分支仍待真机确认。

本轮只将两个卡预置字段的值改为 `3`，保留 `0x4f=2` 和原有发送时机。更新后的 `test-annibale-bb-activation.py` 在旧实现上失败，修改后单卡、双卡和仅卡 2 的报文检查均成功。`test-annibale-qtee.py` 及桥接、复用和读取测试也成功。宿主测试未运行原版 CommCenter。

### 9.26 安全世界的等待队列

适用版本：2026-12-22 起的 XNU 12377 内核，`modem=3`。

`PAS_AUTH_AND_RESET(modem_dtb, pas=38)` 偶发返回 `rc=2`、`res1=0x80000000`，随后记录 `stage failed (dtb_ok=1 fw_ok=0)`，本次开机基带不再启动。`p13-tftp-ce0`、[v0.3.1 首次启动](../progress/2026-12-14-release-v0.3.1.md#31-首次启动)和 12 月 22 日的 `perf1222dd` 都是这一返回码。

`2` 表示安全世界让这次调用睡眠，鉴权尚未结束。原厂内核的 [scm_smc_do_quirk()](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/firmware/qcom_scm-smc.c) 这样处理：

| 应答 `x0` | 其他寄存器 | 调用方的动作 |
|---|---|---|
| 2（SLEEP） | `x1` 队列号，`x2` 调用上下文 | 等该队列被唤醒，再以上下文调用 `RESUME`（服务 `0x24` 命令 2） |
| 3（WAKE） | `x1` 队列号，`x2` 上下文，`x3` 标志 | 唤醒该队列，以上下文调用 `ACK`（命令 1） |

`res1` 的 `0x80000000` 就是队列号。修改前四处封装的处理不同：PAS 调用直接返回，QTEE 按错误返回，ADSP 与 GPU 重发原调用。重发时原调用仍留在队列里。

现在四处共用 [annibale_scm_waitq.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_scm_waitq.inc)。内核每毫秒用快速调用 `GET_WQ_CTX`（命令 3）询问一次，最多等 5 秒，超时后仍按原规则保留 PAS 归属。唤醒中断没有启用。`-3145800` 的处理没有改变，它的来源仍待定位。

验证：

- 制造争用：六个线程在 MPSS 鉴权期间各调用 3000 次 `PAS_IS_SUPPORTED`。18000 次调用中 44 次睡眠，队列号都是 `0x80000000`，约 1 ms 后全部恢复，没有失败，MPSS 在 700 ms 进入 READY。测试代码已移除。
- 自然争用：最终内核的 `perf1222dk` 开机日志在 PAS 38 鉴权前记录一次 4 ms 的睡眠，随后 PAS 38 与 PAS 4 均返回 0，MPSS 在 700 ms 进入 READY。
- 宿主测试 `test-annibale-modem-ssr.py` 覆盖恢复、中断后续传、他人队列的唤醒、`WAKE` 应答、超时与固件不支持，`test-annibale-modem-loader.py` 保留未唤醒时的归属检查，均成功。

### 9.27 CommCenter 注入库的运行时替换项

`libannibale-bb.dylib` 由内核的 `exec_inject` 列表载入 CommCenter，随 `BB_INJECT=1` 默认启用。12 月 25 日用户授权把必需的部分写入[基带接管例外](../../AGENTS.md#6-根因定位与原生对齐约定)，允许范围以下表为准。源码为 [inject_bb.c](../../hackios-xnu-userland/userland/src/inject/inject_bb.c) 与 [inject_bb_cxx.cpp](../../hackios-xnu-userland/userland/src/inject/inject_bb_cxx.cpp)。

**为什么需要。** iPhone 的蜂窝语音默认由基带处理音频，CommCenter 通过 QMI 服务与基带绑定媒体会话。K90 的 MPSS 不应答这类绑定请求，VoNR 的 RTP 由应用处理器上的 `avconferenced` 收发。

**为什么不能用二进制副本。** 判断函数和配置合并函数都在 dyld 共享缓存的 `libCommCenterBase.dylib`、`libIPTelephony.dylib` 与 `CarrierBundleUtilities.dylib` 中，没有可单独替换的文件。直接修改运营商包会使其签名校验失败。

| 替换点 | 原行为 | 替换后 | 理由 |
|---|---|---|---|
| `sd::IMSSubscriberConfigInterface::shouldUseAPMediaStack`（23G90 地址 `0x23dead87c`） | 电路域返回假。其余情况取 Wi-Fi、仅 AP 模式和机型能力三者之或 | 非电路域一律返回真 | 蜂窝语音选用应用处理器的媒体栈 |
| `IMSConfig` 中的 `Media/VoiceOnAP/EnableAPOnlyMode`、`Internal/UseAPMediaStack`、`Internal/AllowRTPStackHandover` | 按运营商包取值 | 真、真、假 | 与上一项一致，并禁止通话中切回基带媒体栈 |
| `RTPManager` 的基带控制器表项 | 指向基带媒体栈控制器 | 指向 `AVCRTPStackController` | LTE 空闲时仍会请求基带控制器，触发 K90 基带不应答的 QMI MS（`0x52`）绑定 |

配置项经 `CFPropertyListCreateWithData`、`CFPropertyListCreateWithStream` 和 `dictAfterMergingPlistsAtPath` 三个入口改写。`VerifyCarrierBundleSignature` 的两个入口只做计数，保证签名校验读到原值，不改变返回结果。`RTPManager` 一项依赖函数序言解码，字节与预期不符时自动停用。

`supportedPDPContextCount` 和 `getPacketFilteringVersion` 的取值覆盖由 `BB_LAND_MASK` 控制，默认关闭，不在允许范围内。

- ✅ VoNR 主被叫、IMS 注册和短信均在启用注入库的配置下通过。
- ✅ 2026-12-26 反汇编 23G90 `CommCenter`（`0x10126fe34`）并扫描全部通信相关共享缓存动态库确认：`CommCenter` 只读取 `SMSSettings/TransportFallback`（缺省为真），没有任何代码读取 `IMSConfig/SMS/TransportFallback`。已从 [inject_bb.c](../../hackios-xnu-userland/userland/src/inject/inject_bb.c) 移除该无效补丁项，宿主测试通过；带卡真机短信收发待复核（🔍）。

### 9.28 连续来电与麦克风关闭（2026-12-26）

[#66](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/66) 反馈来电时 iOS 无响应，随后打不开电话 App，重启后恢复。反馈者使用广电和电信，单卡、双卡均能复现。接通过一次电话后和锁屏期间尤其容易发生。反馈中的版本为 v3.5，实际载荷未核实。

[VirtualAudio](../../hackios-xnu-userland/userland/src/services/audio_plugin_codec.inc) 优先打开 `/dev/annibale-mic`，失败时改读 `/dev/annibale-audio`。后者没有独立的麦克风打开计数，[驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_mic.c)用最近 3 秒内的读取判断是否需要继续采集。v0.3.4 和 v0.3.5 的两条读取路径都会更新时间戳。

- [宿主回放](../../hackios-xnu-kernel/tools/tests/test-annibale-mic.py)关闭最后一个麦克风客户端，1 ms 后旧代码仍判定有采集需求。此时后台线程能重新启动刚停止的采集图。v0.3.5 还会在停止时释放麦克风硬件资源，重新启动时再申请。
- 修订后只有音频节点的读取更新时间戳。采集线程持锁检查需求并决定是否启动，最后一次关闭与启动按顺序执行。音频节点首次启动采集时会唤醒采集线程。测试已覆盖关闭后保持停止、两个入口同时使用和音频读取超时后停止。

#### 真机复测与资源释放应答

`p33b-live1` 两次执行 `record_test 1 raw`，各读取 48000 个样本。两次各有一次启动和停止，关闭后超过 4 秒未重启采集。每次关闭时，三项时钟和两个硬件核心的释放应答全部被判为失败。

- 十个请求均在 236～708 µs 内收到匹配回复。释放命令为 `0x01001010`，应答为 `0x02001003`。第一字是资源参数号，时钟为 `0x0800102c`，核心为 `0x08001032`。第二字是状态，均为 0。
- [Linux q6prm](https://github.com/torvalds/linux/blob/v6.14/sound/soc/qcom/qdsp6/q6prm.c)分别处理申请与释放的专用应答。[ADSP 传输层](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_adsp.c)原先只识别申请应答，释放走通用应答判定。修订后校验释放应答类型、长度、资源参数号和状态。[宿主回放](../../hackios-xnu-kernel/tools/tests/test-annibale-audio-transport.py)在原版失败，修订后成功。

两轮使用相同的辅助盘、启动卷和参数。各执行两次静默读取，取第二次关闭 4 秒以后的日志，检查采集图是否重新启动。

| 轮次 | 每次样本数 | 采集图启动／停止 | 释放应答判为成功 | 采样结束后的 ADSP |
|---|---:|---:|---:|---|
| `p33b-cap2` | 48000 | 2／2 | 0／10 | 休眠 |
| `p33c-cap3` | 48000 | 2／2 | 10／10 | 休眠 |

两轮电话 App 均能正常进入前台并返回桌面。两轮均读到 `nas_reg=2`、`mpss_stops=0`。结果只确认释放应答误判已修复，原版同样能进入 ADSP 休眠，没有观测到上述误报导致资源泄漏。

🔍 尚未拿到来电失败时的基带状态或线程栈。麦克风重启能解释挂断后的额外采集，无法据此判断来电为何没有响应。内核与载荷见 [P33 诊断记录](2026-12-22-display-clock-and-scroll-power.md#63-p33-诊断载荷与验收)。

使用获准的受控对端，分别核对亮屏和锁屏的首次来电、接听挂断后的再次来电和电话 App 打开情况。失败时先保留 `modem_state`、`mpss_stops`、IMS 注册状态及麦克风启停日志。对照 CommCenter、callservicesd、InCallService 与 audiomxd 的线程状态，区分基带停机、来电未送达和音频服务等待。

### 9.29 4G 开关（NAS `0x0033`）、LTE／4G 状态栏文本与来电链路审计（2026-12-27）

反汇编 iOS 26.6.2（23G90）的 `libCommCenterMCommandDrivers.dylib`、`SystemStatusServer`、`libIPTelephony.dylib` 并核对 [AnnibaleBasebandPolicy.inc](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandPolicy.inc) 与 [annibale_bb_qmux.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_qmux.h)，完成 [#7](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/7) 4G 开关与状态栏文本及 [#66](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/66) 来电路径审查。

#### 4G 开关（QMI NAS `0x0033`／`0x0034`）

- `QMINetworkRegistrationDriver::enable5G`（`0x23e365d28`）只携带 Apple 私有 TLV `0xa5`／`0xa4`／`0xa6`；`enable5GStandalone`（`0x23e366164`）与 `setSystemSelectionPreference`（`0x23e36713c..0x23e367210`）发送 4 字节 `TLV 0x2e`（`NRDisableMode`，序列化长度由 `0x23e192754` 确认为 7 字节），且只取 `{0, 1, 2}`，在清除 `TLV 0x11` bit 6（`ratMask < 0x40`）时省略 `TLV 0x2e`。
- `a3147b27` 存在四处缺陷：`BB_NR_DISABLE_SA_NSA = 3u` 超出标准 Qualcomm `nas_nr5g_disable_mode_type_v01` 枚举范围（`{0=NONE, 1=SA, 2=NSA}`）；`BB_MODE_4G = 0x003f`／`BB_MODE_5G = 0x007f` 混入 K90 MPSS `0x34` 基线（`0x005c`，见 §9.13）未通告的 CDMA／TD-SCDMA 位；开机早于 SIM 激活发出的 `0xa5=0` 在注册后会被订阅默认配置覆盖（与 `k33`／`k34` 对比 `k38` 的差异一致）；设置 `bb_rat[sub].want` 后未调用 `annibale_modem_kick()` 且 `annibale_bb_pending()` 未包含策略待办。
- 已修订 [AnnibaleBasebandPolicy.inc](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandPolicy.inc) 与 [AnnibaleBaseband.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp)：默认掩码改为 `0x005c` 并从成功 `0x34` 应答的 `TLV 0x11` 同步真实支持位；关闭 5G 时发送清 bit 6 的 `TLV 0x11` 与 `TLV 0x17=0` 并省略 `TLV 0x2e`，恢复 5G 时附带 `TLV 0x2e=0`；开机 4G 偏好在 `reg=1` 时补发一次；补齐 `annibale_modem_kick()`、`bb_policy_pending()`、`usage` `EAGAIN` 重试及副卡 `0x45` 失败重绑。
- 宿主回归 [test-annibale-bb-mux.py](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-mux.py) 与 [test-annibale-bb-rat.py](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-rat.py) 及全套变异用例全部通过（ASan+UBSan）；实卡切换效果待带卡真机复核（🔍）。

#### 状态栏 `LTE` 与 `4G` 显示

- `SystemStatusServer`（`STTelephonyStateProvider` `0x277a283dc`）经 `[CoreTelephonyClient copyCarrierBundleValueWithDefault:context key:@"DataIndicatorOverrideForLTE" bundleType:1 error:&err]` 判断该键为 `"4G"` 时置位 `LTEConnectionShows4G`，随后 `0x277a233d8` 将 `modemDataConnectionType` 的 `{7, 8, 9, 10}`（`LTE`～`5GE`）映射为 `6`（`4G`）交由 `SystemStatusUI` 渲染。
- 23G90 内置四家中国大陆运营商包（`CMCC_cn.bundle`、`Unicom_cn.bundle`、`ChinaTelecom_USIM_cn.bundle`、`CBN_cn.bundle`）的 `carrier.plist` 均已声明 `DataIndicatorOverrideForLTE = "4G"`，`overrides_V53_V54_V57.plist` 未覆盖该项；仅 `Unknown.bundle` 缺省。12 月 8 日 `k36` 见到 `LTE` 时 `bb_sim_activation=1` 尚未默认开启，运营商包未激活。无需绕过运营商包签名，待带卡切至 4G 后直接实机核对（🔍）。

#### 来电挂起链路与 `1.280 s` DRX 窗口审查

- 基带桥对 `VOICE (0x09)` 与 `QOS (0x04)` 按客户端分配独立 QRTR 端口并改写 `QOS_BIND_DATA_PORT (0x002b)` 为 `4:1`；`libIPTelephony.dylib` 全部 37 处 `MutableMessageBase` 调用确认 `AVCRTPStackController` 仅发送 `AUDIO (0xe1) NotifyIpVersion (0x0038)`（桥已回成功），`QMIRTPCommandDriver::Audio` 其余消息在启用 AP 媒体栈时跳过。
- `QMISipLogger:MAVIMS (0xe6)` 与 `call.AudioDriver.qmi`/`AudioRoutingCommandDriver.qmi`（`0xe1`）立即返回 `NOT_SUPPORTED`，无 20 秒超时阻塞；`IMSNasClient` 发送的 `NAS 0x00a1`／`0x1007`／`0x1008` 出错回调（`0x20de8a0dc`）不阻塞。`v0.3.4` 与 `v0.3.5` 均早于 `440e8caa`、`a3147b27` 与 `47bef909` 三项麦克风／ADSP 修复，带卡复测时需一并关注 `NAS 0x00a1`/`0x1007`/`0x1008` 20 秒超时日志、锁屏期 `AppleIPAppender blockPDPTraffic` 与 `RTPManager` 重建事件。
- 针对 `1.280000 s` 周期 GPU 停顿窗口：`AnnibaleBaseband` 与 `annibale_modem_worker` 仅持独立 `bb_lock`／`modem_lock`，不触及 GPU 或显示锁，且 `QMI_NAS_SIG_INFO_IND (0x51)` 仅每 `2.56–5.12 s` 出现一次，软件日志与中断处理已排除。该周期对应驻网 MPSS 自主 3GPP 空闲 DRX 寻呼唤醒（`T = 128` 帧）；配合 `modem=0`、`llcc=0`、`adreno8_ifpc=0` 单变量对照，必要时可在 `modem=3` 下切换飞行模式（DMS `LPM`）区分 DRX 射频唤醒与静态基带驻留。

### 9.30 副卡网络偏好的确认顺序（2026-12-30）

[#7](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/7) 还需要带卡核对 4G 选择和状态栏显示。第 9.29 节检查过模式掩码，但副卡专用端口发出 `0x45` 绑定请求时，旧实现随即认定绑定成功。宿主让基带拒绝绑定，回复到达之前已发出两次 `0x33`，分别是使用偏好和制式偏好。

[基带策略](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandPolicy.inc)在同一端口收到来源、事务号及结果都匹配的成功回复后，才发送最新的副卡选择。等待回复期间沿用已有基带线程的唤醒策略。拒绝、超过 20 秒或服务换代时回收旧端口，主卡和副卡在发送前都核对 NAS 服务代次。`EAGAIN` 保留请求，其他发送错误允许再次明确选择相同制式。

[制式测试](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-rat.py)与[共享端口测试](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-mux.py)分别拦截 9 和 30 组变异。独立回放覆盖绑定发送失败、制式发送失败后重选、超时到达的成功回复、副卡旧回复和主卡排队后换代，五项均通过。原先提前发送的两次 `0x33` 现为零。本地记录见 `out/audit-1230/policy-review/baseband-boundary-final.log`、`rat-mut.log` 和 `mux-mut.log`。

这些回放验证请求顺序，无法判断运营商侧是否实际驻留 LTE。带卡复测时分开记录所选订阅、`0x34` 返回的模式、实际驻网和运营商包显示。[#91](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/91) 的首次来电卡住与 [#66](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/66) 的连续来电仍按第 9.28 节核对。

第九批第二轮用加入本改动的临时内核运行 150 秒。无 SIM 卡时 `modem=4`，基带进程、CommCenter、wifid 与蓝牙保持正常，日志未见 NAS 超时或绑定失败。无卡无法触发订阅偏好、4G 选择与实际驻网，带卡验收条件不变。
