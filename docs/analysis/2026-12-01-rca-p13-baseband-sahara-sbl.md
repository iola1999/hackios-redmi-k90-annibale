# P13 基带第二阶段无应答与移动数据链路

适用 REDMI K90（SM8750）和 iOS 26.6.2（23G90）。2026-12-02 复核现行源码、原版系统组件和批 14、批 29 的留存日志。

## 1. 结论

K90 的 MPSS 已用本机固件启动，并通过 SMEM GLINK 接入 QRTR。当前原版 CommCenter 在 V57 蜂窝配置下选择 MAV25 的 PCIe 启动流程。第二阶段的 Sahara Hello 应由进入 SBL 执行环境的 MAV25 端点发出。现有基带桥没有接到这个端点，打开 sahara 后收不到设备帧。[批 14 实测](../progress/2026-11-27-batch14-results.md#6-b5r46flipwd25-mpss-node-0-与双槽-uim-验收p13)、[原厂 PCI 用户态接口](2026-11-30-ro-baseband-pci-kernel.md)

## 2. 本机 MPSS 启动过程

- `modem=3` 时加载本机固件和 DTB，经 Qualcomm PAS 验证和启动。`s2q` 记录固件 PAS 返回 0，MPSS 在 700 ms 发出 READY，随后打开 GLINK 的 IPCRTR 通道并在 QRTR 使用节点 0。[MPSS 启动源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_boot.inc)、[MPSS 工作线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- `b5r46` 记录 WDS、DMS、NAS、UIM 等 QMI 服务上线，DMS 进入 ONLINE，UIM 解析出两个空槽。该轮未插入 SIM，未验证入网、通话或数据会话。[批 14 实测](../progress/2026-11-27-batch14-results.md#6-b5r46flipwd25-mpss-node-0-与双槽-uim-验收p13)
- 已核对 K90 的 PCIe/MHI 实现连接 WCN7850 Wi-Fi 功能。MPSS 的工作线程只把 GLINK 的 `IPCRTR` 通道交给 QRTR。在 `s2q` 记录中可见另外三个 MPSS GLINK 通道，未见 sahara。[PCIe/MHI 源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/mhi/mhi_pcie.c)、[MPSS GLINK 源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)

## 3. 原版 CommCenter 选择的接口

- 直接读取两份 23G90 作业 plist，确认两者使用同一 CommCenter 程序和 `_wireless` 用户。蜂窝版通过 `_LimitLoadToDeviceTree=baseband` 选中，非蜂窝版使用 `_LimitLoadFromDeviceTree=baseband`。项目的 `bb=1` 诊断配置在启动首个用户进程前发布节点和所需服务。[作业打包源码](../../hackios-xnu-userland/userland/mkjobs.py)、[基带服务发布](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)
- MobileGestalt 报告 `HasBaseband` 后，原版 `libTelephonyUtil` 按机型表解析 V57，得到射频枚举 18、厂商 1。23G90 的 `BasebandTransport::create` 为该厂商选择 `BasebandTransportMAV`。ABM 和 BBUpdater 均导入 `TelephonyBasebandPCITransportCreate`。已核对的调用路径未发现可连接 K90 QRTR 的平台通用入口。[V57 射频枚举](2026-11-30-ro-bbupdater-outer-loop.md#31-电台枚举的来源2026-12-02-补-e)、[基带管理接口](2026-11-29-baseband-commcenter.md)
- 原厂在初始阶段通过 `pbl` 读 BHI 寄存器并提交镜像。设备进入 SBL 后，原厂 MHI provider 才发布 `sahara` 通道。`BBUpdater` 打开通道后先读，最多等待 40,000 ms。设备端的 Hello 是开始第二阶段的条件。[MHI 通道建立](2026-11-30-ro-baseband-pci-kernel.md#5-sahara-通道建立已确认)、[BBUpdater 接收调用](2026-11-30-ro-baseband-sahara.md)

### 3.1 设置中的蜂窝网络入口

- `modemfinal1` 和 `simboot1` 的 `manifest.json` 均记录 `modem=3`，省略了 `bb`。内核启动 K90 的 MPSS 和独立 QMI 路径。`simboot1` 已读到插卡状态，设置仍缺少「蜂窝网络」入口。[内核初始化](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- 23G90 的原版 Preferences 在 `0x10006f2c8` 查询 MobileGestalt 的 `cellular-data` 能力。`libMobileGestalt` 在 `0x1b22c79b4` 将该查询转给 `HasBaseband`，后者在 `0x1b22b2ffc` 按设备树节点名 `baseband` 查找。`bb=1` 在 launchd 启动前发布该节点，launchd 随即选择蜂窝版 CommCenter。[MobileGestalt 设备树判据](2026-11-29-baseband-commcenter.md#26-设备树-baseband-节点)、[基带服务发布](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)
- `s2q` 使用 `modem=3 bb=1`。内核日志确认 22 个 IOKit 服务和 `/baseband` 节点均已发布，`run/png/shot-00466.png` 同屏显示「蜂窝网络」入口和「蜂窝网络问题」通知。日常 SIM 与入网诊断继续使用 `modem=3`，由独立 QMI 路径读取状态。[批 29 记录](../progress/2026-11-29-batch29-results.md#126-基带)

复核设置入口时沿用同一内核、启动卷和辅助盘。用 `cycle.py cellular-settings-diag` 单轮追加 `--boot-args 'modem=3 bb=1'`，核对 `boot_cmdline` 中的 `bb=1` 和 `device tree node /baseband made` 日志，再查看设置首页截图。后续轮次使用 `modem=3` 恢复独立 QMI 配置。[诊断轮参数](../../tools/k90auto/README.md#8-渲染问题的无人值守检查)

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

## 6. APN 与移动数据

- 内核的独立 WDS 路径等待 NAS 注册，随后用 IPv4 标志启动数据会话。请求没有显式指定 APN。WDS 的 Start Network 返回成功和数据会话句柄后，内核才请求当前网络参数。匹配的成功响应须带四字节、非零的 IPv4 地址，内核才发布 `DATA_CONNECTED` 并调用 `annibale_ipa_configure_v4`。这只记录本地 IPv4 配置阶段，实际双向流量仍需单独验证。当前没有取得运行参数或指定 APN 生效的真机记录。[内核 WDS 请求](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc)、[WDS 响应与 IPA 配置](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)、[libqmi WDS 接口](https://freedesktop.org/software/libqmi/libqmi-glib/latest/qmi-wds.html)
- WDS 响应按 MPSS 节点、端口、事务号、消息号和结果匹配。等待超过 45 秒时记录一次。查询运行参数超时或收到不可用的 IPv4 参数后，可显式重查。参数不可用时仍保留会话句柄，可直接发出 Stop。启动或停止超时后仍等待原请求的响应或服务重置。Stop Network 成功后清除会话句柄和本地 IP 状态，SSR 清除待完成请求。[WDS 宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)、[SSR 宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)
- WDS 端点撤销或换到另一个端口后，内核清除旧句柄、待处理请求和本地 IPv4 配置，并撤销 `pdp_ip0` 的链路状态。同一端点重复公告会保留现有配置。新端点须重新 Start，旧会话在远端是否结束仍未知。宿主测试覆盖了迟到的旧应答；未验证跨线程的接口发布顺序。
- `bb=1` 把 WDS 会话交给 CommCenter 侧，内核轮询分支跳过自己的 WDS 启动。基带桥的 AppleIPAppender 仍对方法返回不支持。`s2q` 和 `b5r46` 均记录 `pdp_ip0` 已附着，所核日志没有运行参数配置行。现行源码中 IPA 的 QMAP 收包入口和发送回调注册没有调用方，数据面还需接入真实 IPA/GSI 传输。[AppleIPAppender](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)、[IPA 源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c)
- `pdp_ip0` 按每批接收开始时的 MUX ID 筛选 QMAP 数据帧。宿主回归用合法 IPv4/UDP 包核对发帧、解帧和混合 MUX 批次，测试止于内存中的发送回调和 `ifnet_input` 桩。该路径尚未接入 IPA/GSI 硬件。[QMAP 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-qmap.py)
- `ipa_output` 在发送回调返回后立即释放 QMAP 缓冲，回调返回 `0` 只计为本地发送提交成功。异步 GSI 发送须在返回前复制到传输层持有的缓冲。注销只清除回调指针；停机须禁止新提交，等待旧回调退出，并确认 DMA 已完成或停止后再释放资源。RX 输入由传输层持有，须等整批解帧返回后才能复用；协议栈收到独立的 `mbuf`。完成判据和停机权限待确认通道归属。[IPA 收发源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c)
- 项目已定义 GSI 寄存器窗口和保留内存，现行代码没有用这两处常量初始化 GSI。Linux 的 SM8750 设备树可核对固件与 GSI 保留区，IPA 的上游驱动说明了 GSI 通道、IPA 双向端点和 QMI 握手的初始化顺序。[SM8750 设备树](https://github.com/torvalds/linux/blob/master/arch/arm64/boot/dts/qcom/sm8750.dtsi)、[Linux IPA 驱动](https://github.com/torvalds/linux/blob/master/drivers/net/ipa/ipa_main.c)
- 两份留存的 K90 设备树在 `/soc/qcom,ipa@3e00000` 下均声明 AP 侧 `qcom,ee = <0>`，GSI 寄存器窗口基址为 `0x03e04000`，长度为 `0xfc000`。`ipa-irq` 对应 SPI `0x28f`（GIC INTID 687），`gsi-irq` 对应 SPI `0x1b0`（GIC INTID 464）。[Annibale 设备树](data/annibale.fdt) · [原厂分区合并设备树来源与 GIC 编号规则](annibale-hw-map.md)
- 两树的 IPA AP、WLAN 和 uC 上下文均引用 `apps_smmu`，StreamID 分别为 `0x4a0`、`0x4a1` 和 `0x4a2`。`qcom,mhi-event-ring-id-limits = <9 0xb>` 声明 MHI 事件环范围。[设备树反编译](data/annibale.dts.gz)
- 已核对的固件和日志未提供原厂默认 rmnet 数据通路的逐向分配及完成记录。启用前需在 K90 原厂正常运行态，对同一 rmnet 数据通路分别记录收发两向的 IPA 端点、GSI EE、通道编号和绑定的事件环。每个方向还需核对完成事件触发的 IRQ 及其中断处理方。[IPA 启用前检查](#8-验证与剩余事项)
- 独立 `modem=3`、`bb` 未启用时，内核缓存 WDS 返回的 IPv4 参数并更新 MTU 和链路标志，尚未给 `pdp_ip0` 安装 BSD 地址或路由。`SIOCSIFADDR` 回调只更新接口标志，数据呼叫 ioctl 只控制 WDS 请求。[WDS 参数处理](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c#L374) · [接口回调](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c#L325) · [数据呼叫 ioctl](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c#L1130)
- 用户态蜂窝状态注入读取内核状态，现有 DHCP 示例配置 `en0`。所查生产入口尚无负责安装和撤销 `pdp_ip0` 地址及路由的调用方。[蜂窝状态读取](../../hackios-xnu-userland/userland/src/inject/inject_cellular.inc#L35) · [DHCP 示例](../../hackios-xnu-userland/userland/jobs/rc.jobs.net#L5)
- BSD 配置设计尚未实现。只允许独立模式下获专门授权的控制面修改配置，并将每次变更关联到实际的 `pdp_ip0` 接口实例、当前 WDS 端点和 Start 会话。配置只服务于指定测试目的地址，不设置默认路由或全局 DNS。安装地址可能附带创建直连路由，须核对并记录实际新增的条目。
- 同一会话更新参数时，只替换该会话实际创建的地址和路由。成功 Stop 或端点失效后，只撤销该会话实际创建的条目，保留 Wi-Fi 路由、既有条目和新会话创建的同值条目。拒绝来自失效会话的迟到配置。
- 数据路径可用、同一 MPSS 会话内确认 USIM `READY` 和 NAS 已注册，并取得移动数据业务授权后，再验收 WDS Start、当前网络参数、双向收发及 Stop 清理。双向流量须用 `pdp_ip0` 的接口捕获与受控对端记录核对同一测试流的请求和应答。接口计数和目的地址的路由查询只作旁证。[同会话注册判据](#9-插卡状态nas-解析与后续验收)

## 7. 语音和短信

- `b5r46` 确认 MPSS 公告 VOICE 和 WMS。项目设备接口可提交拨号、接听、挂断及短信发送，内核记录来电状态与短信事件。仍缺真实 SIM 下的呼叫和短信验收。[批 14 实测](../progress/2026-11-27-batch14-results.md#6-b5r46flipwd25-mpss-node-0-与双槽-uim-验收p13)、[设备接口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- 拨号、接听和挂断只提交请求，响应记录 QMI Result。`call_state` 取所选 MPSS 端点发来的 All Call Status 指示。有多个呼叫时取第一个有效的未结束状态，全部结束后清零。[语音与短信响应](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_svc.inc)、[libqmi VOICE 消息定义](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-voice.json)
- WMS Raw Send 只在 MPSS 返回成功 Result 时增加本地发送计数。发送的 TLV 值长度覆盖一字节格式、两字节 PDU 长度和 PDU 本体。发送应答仍待按 QMI 事务与单笔请求关联，真实对端交付需单独验收。[设备接口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- 宿主回归运行旧处理器时，仅含 ETWS 的 WMS Event Report 增加了短信接收计数。修复后，宿主回归确认仅含 ETWS 的报告、3GPP 广播和畸形帧均不计入。[VOICE/WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- 现行代码要求消息来自当前在线 WMS 端点，且 QMI 帧长度与声明的 TLV 长度吻合。报告带有 transfer 时，只有结构有效的点对点 transfer 才计入。报告省略 transfer 时，须有有效的 MT 短信存储记录，存储类型为 UIM 或 NV。[WMS 接收处理](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_wms.inc) · [libqmi WMS 消息定义](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-wms.json)
- 短信接收仍需真机核对。待读取单条短信正文，按 transfer 的应答标志发送所需 ACK，并验收消息交付给系统「信息」应用的路径。
- 现有用户态注入代码读取内核状态以供部分 CoreTelephony 和 SystemStatus 调用。它没有接替 CommCenter 的基带启动、呼叫或短信会话。独立 QMI 接口可以验证 MPSS 的能力，原版拨号和短信应用仍依赖 CommCenter 的兼容传输。[蜂窝状态注入](../../hackios-xnu-userland/userland/src/inject/inject_cellular.inc)

- `task-257` 首个宿主阶段覆盖选定 VOICE 端点撤销或更换时清除 `call_state`，以及 VOICE 和 WMS 接收只接受当前在线端点。短信计数仍累计。顶层 `5bc08a5` 记录当时的宿主回归及含 WLAN 的隔离 ARM64 整核链接。同址重用、重复应答、真实通话及短信交付仍待验证。[VOICE/WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)

- 独立模式的 [VOICE/QMI](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c#L909-L931)负责呼叫控制。[AudioReach 播放](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_reach.c#L1-L10)将主机 PCM 送到扬声器，[麦克风采集](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_mic.c#L1-L15)将本机 PCM 送回主机。首个缺项是将实际呼叫会话绑定到电话语音路由：当前生产路径未建立下行语音到本机输出、以及麦克风到上行语音端点的连接，两向音频均待验收。

## 8. 验证与剩余事项

- 默认 NAS 注册日志保留注册状态和制式，省去运营商名称、MCC 和 MNC。IPA 运行参数日志保留配置状态、MTU 和链路状态，省去网络地址。状态接口与无线行为保持不变。九项宿主回归及包含 WLAN 的隔离 ARM64 整核链接通过，尚未上机验证。

- ✅ 已完成 QRTR 节点选择、WDS 请求时序、SSR 清理、VOICE 状态和 WMS 发送修复。QRTR、QMI、基带桥、modem 与固件目录共十项宿主检查成功。[VOICE 和 WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- ✅ 完整内核构建成功。modemfinal1 的正式硬解版加 `modem=3` 后，真机在 700 毫秒进入 MPSS READY，经 GLINK 接入节点 0 并发现七项 QMI 服务。两读均为 DMS ONLINE、无 SIM。VOICE/WMS 修复晚于该真机轮，已通过宿主与内核构建。
- ✅ WMS 接收计数修复通过七项基带宿主回归及含 WLAN 的隔离 ARM64 整核链接，尚未上机。[WMS 接收与剩余验收](#7-语音和短信)
- IPA PAS 15 的搬移目标取自 K90 原厂活动设备节点：`ipa_gsi_region` 基址 `0x9b090000`、区域大小 `0xa000`。原厂 MDT 三个可加载段止于 `0x8568`，按 4 KiB 向上取整后，`PAS_MEM_SETUP` 长度为 `0x9000`。[同代厂商加载规则](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/oneplus/sm8750_b_16.0.0_oneplus_13/drivers/soc/qcom/mdt_loader.c#L272-L305)
- 宿主以原厂 MDT 与三段固件内容核对搬移，未写相邻 GPU 区。生产路径尚未启动 IPA PAS 15。启用前还需从正常运行态核对 CMD_DB 的 `IP0`、互连投票与 SMMU 流归属。原版 CommCenter 传输入口、实卡注册、通话、短信和数据收发仍待验收。

## 9. 插卡状态、NAS 解析与后续验收

- `simboot1` 与 `modemfinal1` 使用同一登记内核，均为独立 `modem=3`。`simboot1` 读到实体 SIM，DMS 在线，卡应用为 `DETECTED`，NAS 为 `searching`。接手时在设备运行态读到相同状态。卡应用 `READY`、实际注册和运营商业务仍待验收。
- `silent-ro1` 使用修正后的物理槽解析，读到两个活动物理槽，逻辑槽编号分别为 1 和 2。卡应用仍为 `DETECTED`，NAS 仍为 `searching`。该轮日志只给出卡级 `upin=0`，缺少判断是否要求验证所需的预配应用索引及该应用的有效 PIN1 状态。该轮未发送改变卡状态的请求。
- `silent-diag1` 只读解析主、辅 GW 预配索引及有效 PIN 状态。两个索引都未分配；唯一 USIM 应用仍为 `DETECTED`，PIN1 未初始化。旧 Qualcomm QCRIL 在应用已出现、仍为 `DETECTED` 且预配索引未分配时允许选择订阅会话。该轮遗留待核项为 UIM 应答和通知中的卡状态有效性、扩展状态字段及忙状态。该轮未发送改变卡状态的请求。[诊断回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-uim.py)
- `silent-aux1` 的自然 `0x002f` 应答和 `0x0032` 通知都有 51 字节旧版状态，未带扩展状态。其中一份应答报告槽 0 有效、槽 1 未知，且两槽均不忙；另一些消息省略有效性字段。双 GW 仍未分配，槽 0 USIM 仍为 `DETECTED`，有效 PIN 未知，NAS 仍在搜索。未发送改变卡状态的请求。
- G27 四线程轮复用独立 `modem=3`。较早快照有 7 条 QMI 服务公告，后期累计日志没有保留这些公告。首份有效且不忙的槽 0 卡状态仍为 USIM `DETECTED`、双 GW 未分配；随后同会话的应答与通知均未出现 `READY`。NAS 在未就绪阶段仍为搜索，缺少 `READY` 后读数。该轮不需再采同类状态。
- 只读映射候选在另一次静默开机中确认 UIM、NAS 端点和唯一 USIM 的物理槽对应关系。相关应答报告槽空闲，未上报有效性；两 GW 仍未分配，USIM 停在 `DETECTED`。没有 `READY`，追加查询未触发。候选未改变卡状态。
- 同内核静默对照只切换是否请求扩展 `GET_CARD_STATUS`。普通请求返回 51 字节 legacy 卡状态；扩展请求返回 53 字节 extended 状态，不带 legacy 或有效性字段。两组缓存均确认槽映射、卡空闲、双 GW 未分配和有效 PIN 未知。没有 `READY`，未发送预配或 PIN 请求。扩展格式已在真机验证，但未补齐预配判据。
- 扩展 UIM 诊断现在先校验 `0x0032` 和 `0x0048` 通知，再撤销在途 `GET_CARD_STATUS` 事务。宿主负对照复现了截断通知使后续有效应答被丢弃的问题；修复后应答仍可关联，合法槽位通知仍触发原有只读重查。UIM、NAS、SSR 宿主回归通过。改动仅涉及诊断接收顺序，不改变默认查询或卡状态；不为此单独安排真机复测。
- 同版 [OS3.0.303.0.WPKCNXM OTA](https://bn.d.miui.com/OS3.0.303.0.WPKCNXM/annibale-ota_full-OS3.0.303.0.WPKCNXM-user-16.0-33073f2249.zip) 的 `vendor`、`modem` 与 `modemfirmware` 均与 OTA metadata 的分区 SHA-256 一致。本次仅定向提取所需数据，未验证整包签名。
- 三轮 TFTP 记录均缺少 `rf_static_940_00_00.mbn`，同版原厂分区也未在该路径提供此文件。目录中的 `rf_config_0940_0_0.mbn` 不作替代。
- `silent-ro1` 用 `annibale_speaker=0 hv_haptic=0` 启动。设备日志确认跳过扬声器初始化，设备节点检查未发现马达。扬声器参数同时停用内置麦克风依赖的 AudioReach 传输，不控制蓝牙或外接音频。默认值保持原行为。
- 旧 NAS Serving System 解析器将 RAT 数组的计数和首元素分别读晚一个字节。合法的单 LTE 响应可被显示为 `None`。已修正计数、数组起始偏移与长度校验，QMI／QRTR 宿主检查 91 项成功。该修复只验证读数解析，入网需另测。[NAS 读取源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_qmi.c) · [宿主回归](../../hackios-xnu-kernel/tools/qmi-test/test_encode.c)
- NAS 注册查询仅接受来自当前在线端点、匹配待收事务的成功应答。有效通知到达后撤销旧事务；迟到应答不更新注册状态。Home Network 不进入 Serving System 解析。11 项宿主测试通过，尚未验证实卡入网。[接收回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py)
- 选定 NAS 端点撤销或更换后，立即清除并发布注册、运营商、制式及信号缓存。宿主对照复现了新端点省略可选字段时继续显示旧运营商和制式的问题。有效的非注册状态会退出 `REGISTERED`；此改动不终止已连接的数据会话。SSR 同时清除运营商代码。NAS、SSR、UIM 和 WDS 宿主回归通过，未重复采集真机状态。
- 所选 UIM 端点撤销或更换时清除只读快照中的旧 SIM 状态。接收路径拒绝来自离线端点的迟到应答和通知。同端点重复公告保留 SIM 状态，查询行为不变。宿主桩复现并验证了上述时序，尚未上机验证。[UIM 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-uim.py)
- 独立 MPSS 注册诊断可在启动前显式设置 `modem=3 modem_no_wds=1`，不传 `bb=1`。该选项禁止独立 WDS 客户端发出启动、停止或运行参数请求，保留原有 NAS 查询。未设置时，WDS 默认行为和通用 `poll` 语义不变。宿主对照确认启用后通用 `poll` 仍查询 NAS，但不发送 WDS；原始 QRTR 客户端、原版基带桥及固件内动作不受此选项约束。该选项尚未上机验证。
- 独立模式的 SystemStatus 服务显示不再把 QMI 服务上线当作有服务。它复用两秒刷新窗口内的只读快照；取不到有效快照，或快照报告归属无法确认的 `OFF`，则调用系统原方法。宿主回归覆盖缓存过期后收到网络拒绝或 SSR 后状态的情况。该显示只用于界面，不用于验收同会话注册。[用户态回归](../../hackios-xnu-userland/tools/tests/test-cellular-service-state.py)
- 基带桥限制当前打开者提交读请求，关闭或中止时同锁取消旧读。已取出帧的回调继续完成，队列中残留的帧仍可交给新打开者。与原版 close、abort 和 flush 的对照待做。宿主回归通过，尚未在真机验证 BBUpdater 或 CommCenter 接管。[读取生命周期回归](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-read.py)
- C4 开启轮和 C4 关闭的 P14 诊断轮均提前返回启动菜单，末次快照都记录 MPSS `dlw_open failed`。P14 轮的第九次 PAS_SHUTDOWN 成功，第二次 DTB 和 modem PAS 成功，之后未见新的 FATAL 上升沿、READY 或 GLINK 重新接入。两轮都缺本次复位原因。先在已验证的静默基线观察自然事件，再决定是否需要单独关闭 modem 做对照。
- 原版接管的阶段判据：先在 `sahara` 的 selector 3 路径看到真实端点交付 Hello，再确认主机响应、BBUpdater 结束、QMUX 客户端创建和节点 0 QMI 往返。旧记录里的 0 B 无法验收该链路。静默 A/B 仅切换 `bb=1` 后，候选观察到 16 次成功打开后关闭，探针未收到 selector 3；受理、拒绝、完成及通知均未覆盖。两臂 MPSS 和 GLINK 均上线，未观测到 `execenv=1` 或 BBUpdater 启动。

23G90 的 `libPCITransport` 在打开通道后还需初始化两个方向，处理 selector 7 的异步完成，并创建通知任务。初始化失败会关闭已打开的通道，首读不会到达。第二次静默 A/B 在候选中记录到 16 次打开。每次都有方向 0 和 1 的 selector 7 到达，异步通知共 32 次，内核投递均返回 `0x0`。16 次均经 selector 1 显式关闭，未见 `clientClose` 或 selector 3。候选观察 120.41 秒；对照观察 120.58 秒，无 Sahara 事件。两组只记录到 `execenv=0`，候选也未见 BBUpdater 启动或 `Waiting for Hello`。下一步需核对用户态是否处理回调、通知任务是否创建以及传输构造的返回值。

23G90 原版 selector 7 复制异步引用，完成后发送零参数结果，再释放 wake port 的发送引用。此前的桥代码在请求内发送，遗漏了这次释放。旧记录无法确定引用泄漏与 16 次通道关闭的关系。

共享工作树已修正 selector 7：尝试发送后释放一次引用，发送失败也释放。完成时机和通道匹配保持原状。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-bridge.py)覆盖同步调用、异步发送成功及失败，只验证引用生命周期。K90 上的用户态回调、通知任务创建、selector 3 读请求和真实对端发出的 Sahara Hello 仍待分别验证。

macOS 宿主用原生 Mach 队列和 IOKit 分发验证三个用例。完成类型 `149` 与 `150` 都能入队和出队，只有 `150` 执行零参数回调；成功和撤销结果均按原 refcon 交付。该对照未连接设备服务。原真机记录的 32 次内核返回成功仍只覆盖发送端。

1. 使用经授权的测试 SIM 和受控对端。在同一 MPSS 会话内先核对有效、空闲卡槽到 GW 预配应用的映射，再确认所选应用 `READY`。确认就绪后才采信最新 NAS 注册读数。明确需要 PIN 验证则停止本轮，由卡所有者在原厂支持的界面处理。只保留状态和错误分类，不记录卡标识或号码。
   - 有效且空闲但持续未分配时，先对照同型号原厂系统的预配事件顺序。旧 QCRIL 的非 DSDA2 路径由上层请求触发，经 [NAS 映射订阅](https://github.com/AnClark/android_vendor_qcom_proprietary-1/blob/c6dd6f2a54c5e8c078271e0a221c4b622d2079bb/qcril/qcril_qmi/qcril_qmi_nas.c#L26378) 后交 [UIM 选择 GW 会话](https://github.com/AnClark/android_vendor_qcom_proprietary-1/blob/c6dd6f2a54c5e8c078271e0a221c4b622d2079bb/qcril/common/uim/qcril_uim_card.c#L373)。`DETECTED` 通知允许选择，并无自动激活动作。
   - Android 15 仍有 [Radio HAL 订阅入口](https://android.googlesource.com/platform/frameworks/opt/telephony/+/refs/tags/android-15.0.0_r1/src/java/com/android/internal/telephony/RadioSimProxy.java#671)。同版 K90 原厂 `vendor` 另有内部预配路径：`prov_check_sim_provisioning` 等待 Flex Mapping 完成，随后可排队内部预配事件，由处理器核对当前订阅、应用和请求模式，再交 UIM。UIM 检查槽与应用索引、操作、模式和应用类型后才发送请求。原厂通用启动优化分支与此分开。
   - Flex Mapping 缓存初始为零，成功或失败结束后也清零。零只能说明当前没有映射操作；不能确认预配所需的映射已生效。原厂切换接口的映射数组由上层提供，`0x0063` 只读当前物理槽映射。已确认测试卡与当前物理槽匹配，但没有原厂为该卡选择主 GW 的记录。
   - 订阅启用偏好来自原厂 `qcrilNr.db` 的 `qcril_manual_prov_table.USER_PREF`，按卡匹配。查无偏好时，原厂新卡分支才写入默认启用。选应用时优先第一个 USIM，没有 USIM 才选第一个 SIM。现有 UIM 报告可确认卡槽拓扑和应用索引，但不携带启用偏好。移植侧需从可信电话控制面取得与当前卡槽会话绑定的启用决定，再进入预配。现有 `/dev/annibale-modem` 节点权限为 `0666`，不能直接承载这份授权。宿主已验证一次性授权、状态变化撤销及拒绝后不重试；尚未接入实际发送。日常诊断和正式独立载荷组装入口均拒绝 `modem_enroll` 参数，包括值为 `0` 的写法；日常诊断仍可用只读扩展状态。参数检查之外，发布前需独立核对内核构建来源及摘要。
   - 设备节点的权限设计（`task-176`）：保留状态 `read()`、`GET_STATUS` 和状态 sysctl，维持 SystemStatus 的只读访问。`POLL` 和其他有副作用的控制操作须依据本次调用者的凭据授权；ioctl 与文本写入入口均须在改变状态或提交请求前完成检查。专用控制方及其授权来源尚未确定。
   - 原厂预配归因（`task-176`）：等待获准留存的同机同卡脱敏时间线。记录必须早于首次 UIM 预配决定开始，完整覆盖首次 GW 绑定及所选应用达到 `READY`，并保留订阅启用决定、所选 GW 角色及 AP 预配请求的结果分类。
   - 原厂时间线中，AP 发起的预配请求及其结果先于首次绑定，可用于核对 AP 发起路径。若完整记录显示在任何 AP 预配请求前，modem 已报告恢复的 GW 绑定，则记为已恢复绑定；只有绑定状态时，最多确认绑定已存在，恢复来源仍未知。若没有可见的 AP 动作，但启动早段或事务记录缺失，来源也记为未知。
   - 原厂时间线用于判断 GW 绑定来源及预配策略。HackiOS 注册另在目标 MPSS 会话内验收，只采信所选 GW 应用持续有效的同一 `READY` 区间内，向当前 NAS 端点成功提交的查询及其匹配应答，或该区间内收到的当前端点有效主动指示。`READY` 前提交的查询即使随后收到应答，诊断也不采信。`READY` 失效后，从重新确认 `READY` 起计，诊断不采信前一区间的事务或缓存。
   - 同会话 NAS 验收（`task-176`）可在独立模式用 `modem_nas_trace=1` 记录既有事件。默认关闭。`modem_uim_extended=1` 用于 UIM 扩展读取，`modem_no_wds=1` 用于抑制独立 WDS 请求。被动观测使用独立启动参数。[启动参数目录](boot-args.md)
   - 记录字段为 `seq`、`ticks`、`ready`、`event`、`port`、`txn` 和 `value`。事件在 `modem_lock` 内排序。`ready` 是最近有效 READY 区间的起始序号，未建立区间时为 0。`ready` 事件的 `value` 为 GW 角色，NAS 应答或指示的 `value` 为注册状态枚举。端点端口和事务号用于关联请求。同一次内核启动按序号核对记录连续性，并以 SSR 标记结束当前 MPSS 会话。
   - 建立 READY 区间须有确认的物理槽映射，以及当前 UIM 应答中的单一 GW 绑定、USIM `READY`、有效性和非忙状态。卡状态变为未知、物理映射失效、选定 UIM 或 NAS 端点撤销或更换、MPSS SSR 都结束区间。卡状态通知缺少忙状态，从下一份合格应答重新确认区间。卡状态应答若先于物理槽映射完成，须等映射确认后的下一份合格卡状态应答才能建立区间。保存区间起点及后续连续记录。匹配应答必须和 `nas-send` 使用相同非零 `ready`、端口及事务号。主动指示按该有效区间内的当前端点记录采信。缺段时记为未知。
   - 七项基带宿主检查通过。NAS 回归执行生产收发和失效路径，覆盖默认关闭、原版桥模式关闭、READY 前请求、端点与事务匹配、主动指示、GW 变化、槽映射和 SSR。记录只有上述诊断字段。[NAS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-nas.py)
   - 隔离 ARM64 整核编译和最终链接通过，使用 XNU `12377.121.6`、Xcode 27.1 和 iPhoneOS 27.1 定制 SDK，复用 P3 已验 WLAN 对象。产物含启动参数及诊断格式，SHA-256 为 `50f32cfcfac357679b0b4bafb4d5a4e227a37bf99cfa3188520d276c5286d225`。
   - 两份静默诊断模板已离线组装并读回。每份为 44,123,624 字节，逐字节比较只有 `modem_nas_trace` 的取值 `0` 与 `1` 相差一字节。读回核对了上列内核摘要，以及两份模板装入的相同辅助盘和启动卷。两份模板均使用独立 MPSS 模式，停用 WDS 请求、扬声器和触觉，原版基带桥未启用。
   - 真机记录完整性、同会话 `READY` 和入网，以及实际业务仍待验收。独立蜂窝服务显示的发布包复核见 §9.1。
2. 经同意后验证一通普通电话及双向音频。分别记录拨号或接听的 QMI Result、All Call Status 的通话与结束状态，以及两端实测音频。短信同样分开发送 Result、接收事件和对端交付。
3. 取得移动数据业务授权、同会话注册通过且数据路径可用后，验证运营商默认数据配置。依次核对 WDS Start、当前网络参数、经 `pdp_ip0` 的实际双向收发及 Stop 清理。双向收发按 [§6 的接口与对端记录](#6-apn-与移动数据)验收。需要指定 APN 时先确认运营商配置和对应测试入口。[真机调试手册](../plan/device-test-playbook.md)

### 9.1 SystemStatus 发布合成

12 月 3 日用本地试验版本 `v0.0.0` 运行现行发布脚本。输入为顶层 `fa99688`、内核 `8d8f8707`、用户态 `01028a4`、TrollStore `0aa937c`，以及 iOS 26.6.2（23G90）提取卷。标准 `SHARE=1` 用户态阶段重建根目录，随后通过打包、loader 构建、根盘重建、参考引导镜像比对及发布包隐私检查。

- 从发布归档与辅助盘 `root.apfs` 读回 `libannibale-app.dylib`、`inject.conf`，两份产物与对应清单一致。库为 arm64e，88,000 字节，ad hoc 签名核验通过，与此前由 `01028a4` 构建的隔离库字节一致。
- `inject.conf` 包含一条将该库注入 `systemstatusd` 的规则。辅助盘内的 launchd 缓存有该作业。`task-255` 仍须在同一次合格的 P13 真机轮验证库加载和实际界面显示。
- 本批包内核早于 WMS 短信接收计数候选。WMS 候选已有独立宿主和构建结果，真机收发与正文交付仍待验。见 §7。
