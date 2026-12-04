# P13 基带第二阶段无应答与移动数据链路

适用 REDMI K90（SM8750）和 iOS 26.6.2（23G90）。2026-12-02 复核现行源码、原版系统组件和批 14、批 29 的留存日志。

## 1. 结论

K90 的 MPSS 已用本机固件启动，并通过 SMEM GLINK 接入 QRTR。当前原版 CommCenter 在 V57 蜂窝配置下选择 MAV25 的 PCIe 启动流程。第二阶段的 Sahara Hello 应由进入 SBL 执行环境的 MAV25 端点发出。现有基带桥没有接到这个端点，打开 sahara 后收不到设备帧。[批 14 实测](../progress/2026-11-27-batch14-results.md#6-b5r46flipwd25-mpss-node-0-与双槽-uim-验收p13)、[原厂 PCI 用户态接口](2026-11-30-ro-baseband-pci-kernel.md)

12 月 4 日，独立基带真机通过实体 USIM 的 PIN 验证及卡状态重查。候选 `p13-nas-system-info` 在同一 MPSS 会话的连续 `READY` 区间内收到 5G 已注册通知。后续 MPSS 诊断在无主动 USB 命令的窗口内记录到复位，触发源仍未知。更长时间运行和重启后恢复仍待验收。[同会话注册记录](#94-12-月-4-日的实体卡与注册读数) · [MPSS 与复位对照](#95-mpss-服务公告与复位对照)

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
- 12 月 4 日复用独立配置的同一次开机进入原版设置，主列表仍无「蜂窝网络」入口。同轮 NAS 后续收到 5G 注册通知。原版接管仍待验收。[同开机设置与 NAS 记录](#94-12-月-4-日的实体卡与注册读数)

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

modem worker 在 SSR 和正常退出路径中先关闭 GLINK IPCRTR，再撤销 MPSS 的 QRTR 公告并分离传输，随后向 QMUX 发送 `CTL Sync`。宿主回放复现了旧顺序下向已停止端点分配客户端的问题。修订后，撤销期间的 `Get Client ID` 返回 `INVALID_SERVICE_TYPE`，端点重新公告后可分配新的客户端 ID。真机的 SSR、正常退出和原版 QMUX 重连仍待验证。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)

## 6. APN 与移动数据

- 内核的独立 WDS 路径等待 NAS 注册，随后用 IPv4 标志启动数据会话。请求没有显式指定 APN。WDS 的 Start Network 返回成功和数据会话句柄后，内核才请求当前网络参数。匹配的成功响应须带四字节、非零的 IPv4 地址，内核才发布 `DATA_CONNECTED` 并调用 `annibale_ipa_configure_v4`。这只记录本地 IPv4 配置阶段，实际双向流量仍需单独验证。当前没有取得运行参数或指定 APN 生效的真机记录。[内核 WDS 请求](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc)、[WDS 响应与 IPA 配置](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)、[libqmi WDS 接口](https://freedesktop.org/software/libqmi/libqmi-glib/latest/qmi-wds.html)
- 宿主复现了 UIM 端点撤销或更换，以及当前端点从 `READY` 明确变为无卡后，旧 NAS 注册仍能触发 WDS Start，迟到的运行参数应答也能被采用。
- 内核 `f7ef97f6` 在上述条件出现后暂停独立 WDS Start 和参数请求。恢复须先收到当前 UIM 端点的匹配 `READY` 应答，再以之后提交并匹配的 MPSS NAS 应答确认注册。转换时撤销旧参数事务。仍由当前在线 WDS 端点持有的真实会话句柄继续用于 Stop。七项基带宿主检查及含 WLAN 的隔离 ARM64 整核链接通过，真机恢复与数据收发仍待验。[请求与重查路径](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc) · [宿主 WDS 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- 已发布本地 IPv4 时，宿主通过生产 QRTR 回调复现了 UIM 端点撤销后仍保留旧 IPv4 的问题。候选在端点撤销或当前 UIM 端点返回匹配的无卡应答时，撤销本地 IPv4 和 IPA 配置，轮询随后移除受控路由。两种宿主用例均确认原 WDS 端点仍可提交 Stop，迟到的运行参数应答无法恢复旧配置。真机数据会话及 DMA 停止待验。[WDS 回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- 宿主复现了 WDS 恢复阶段的另一条时序。当前 MPSS NAS 端点发来的有效指示可以撤销在途恢复查询，旧逻辑留下已查询标志，后续轮询未重查，WDS 持续等待匹配应答。
- 修复在当前 MPSS 端点以有效指示撤销在途恢复查询时清除已查询标志。下一次既有轮询重发 NAS 查询，迟到的旧应答被丢弃，WDS 仍须收到新事务的匹配应答才能恢复。七项基带宿主检查及含 WLAN 的隔离 ARM64 整核链接通过。该构建用于后续真机恢复验收。[NAS 接收路径](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_nas.inc) · [WDS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)
- WDS 响应按 MPSS 节点、端口、事务号、消息号和结果匹配。等待超过 45 秒时记录一次。查询运行参数超时或收到不可用的 IPv4 参数后，可显式重查。参数不可用时仍保留会话句柄，可直接发出 Stop。启动或停止超时后仍等待原请求的响应或服务重置。Stop Network 成功后清除会话句柄和本地 IP 状态，SSR 清除待完成请求。[WDS 宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-wds.py)、[SSR 宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)
- WDS 端点撤销或换到另一个端口后，内核清除旧句柄、待处理请求和本地 IPv4 配置，并撤销 `pdp_ip0` 的链路状态。同一端点重复公告会保留现有配置。新端点须重新 Start，旧会话在远端是否结束仍未知。宿主测试覆盖了迟到的旧应答；未验证跨线程的接口发布顺序。
- `bb=1` 把 WDS 会话交给 CommCenter 侧，内核轮询分支跳过自己的 WDS 启动。基带桥的 AppleIPAppender 仍对方法返回不支持。`s2q` 和 `b5r46` 均记录 `pdp_ip0` 已附着，所核日志没有运行参数配置行。现行源码中 IPA 的 QMAP 收包入口和发送回调注册没有调用方，数据面还需接入真实 IPA/GSI 传输。[AppleIPAppender](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)、[IPA 源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c)
- `pdp_ip0` 按每批接收开始时的 MUX ID 筛选 QMAP 数据帧。宿主回归用合法 IPv4/UDP 包核对发帧、解帧和混合 MUX 批次，测试止于内存中的发送回调和 `ifnet_input` 桩。该路径尚未接入 IPA/GSI 硬件。[QMAP 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-qmap.py)
- 独立 WDS 收到有效的 IPv4 参数后即调用 IPA 配置，受控路由由工作线程随后按请求安装。基线 `5c82a954` 的宿主回放中，发送回调为空时仍出现 `IFF_RUNNING`、媒体活动和 Link On。隔离候选保留 IPv4 配置设置 `IFF_UP` 的行为。媒体活动和 Link On 要求同时具备 IPv4 参数及发送回调，`IFF_RUNNING` 还要求管理态为 `IFF_UP`。九组宿主检查和 ARM64 整核链接通过。实际回调注册、AP EE、DMA 和双向收发仍待真机核对。[IPA 源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c) · [QMAP 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-qmap.py)
- `ipa_output` 在发送回调返回后立即释放 QMAP 缓冲，回调返回 `0` 只计为本地发送提交成功。异步 GSI 发送须在返回前复制到传输层持有的缓冲。停机须禁止新提交，等待旧回调退出，并确认 DMA 已完成或停止后再释放资源。RX 输入由传输层持有，须等整批解帧返回后才能复用，协议栈收到独立的 `mbuf`。[IPA 收发源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c)
- 等待 TX 回调退出、剥离 RX 状态头和管理 GSI 事件环归属已有隔离候选，验证范围限于宿主检查或整核候选。生产调用和设备上的 DMA 完成仍待确认。
- 项目已定义 GSI 寄存器窗口和保留内存，现行代码没有用这两处常量初始化 GSI。Linux 的 SM8750 设备树可核对固件与 GSI 保留区，IPA 的上游驱动说明了 GSI 通道、IPA 双向端点和 QMI 握手的初始化顺序。[SM8750 设备树](https://github.com/torvalds/linux/blob/master/arch/arm64/boot/dts/qcom/sm8750.dtsi)、[Linux IPA 驱动](https://github.com/torvalds/linux/blob/master/drivers/net/ipa/ipa_main.c)
- 两份留存的 K90 设备树在 `/soc/qcom,ipa@3e00000` 下均声明 AP 侧 `qcom,ee = <0>`，GSI 寄存器窗口基址为 `0x03e04000`，长度为 `0xfc000`。`ipa-irq` 对应 SPI `0x28f`（GIC INTID 687），`gsi-irq` 对应 SPI `0x1b0`（GIC INTID 464）。[Annibale 设备树](data/annibale.fdt) · [原厂分区合并设备树来源与 GIC 编号规则](annibale-hw-map.md)
- 两树的 IPA AP、WLAN 和 uC 上下文均引用 `apps_smmu`，StreamID 分别为 `0x4a0`、`0x4a1` 和 `0x4a2`。`qcom,mhi-event-ring-id-limits = <9 0xb>` 声明 MHI 事件环范围。[设备树反编译](data/annibale.dts.gz)
- 原厂 B 槽通过 sysfs 的 `of_node` 确认时钟控制器身份，`driver` 链接显示已绑定 RPMh 时钟驱动。该轮只读了 sysfs。
- 同轮按 `of_node` 确认 IPA AP、WLAN 和 uC 子设备。三者的 `iommu` 链接指向同一 SMMU 提供者，`iommu_group` 各属不同组，`type` 均归类为 `dma`。实际 context bank 和 IOVA 映射仍待核对。采样后已软件恢复至空闲 loader。
- HackiOS 在 `ipa-ip0-combined` 冷启动后读到 CMD_DB 中存在 `IP0`，辅助数据长 8 字节。`ipa-ip0-qualification` 在独立冷启动中确认该条目属于 BCM，量化单位非零，120 MHz 可按该单位量化。两轮均在各自同一次开机内完成读回和健康检查。
- K90 设备树的 `qcom,ipa-hw-ver = <0x18>` 对应厂商枚举 `IPA_HW_v5_5`。[版本枚举](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/dataipa/drivers/platform/msm/include/uapi/linux/msm_ipa.h#L1060)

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
- 同版原厂 B 槽使用一次性探针对 `rmnet_ipa0` 执行只读查询。`GET_EPID` 返回 1，`GET_EP_PAIR` 返回 consumer pipe 2（AP 发送）和 producer pipe 24（AP 接收）。探针已清理，软件恢复后 A 槽 loader 的 `product` 为 `xnuloader`，`result` 为 `idle`，常驻区为空。
- 同版原厂 NICM 用这两项查询的返回值填入 DPM `0x0020` Open Port。ModemManager 按基带方向填写硬件端口字段，AP 发送 pipe 对应 DPM RX，AP 接收 pipe 对应 DPM TX。真机须在同次会话核对实际端口绑定与匹配的 Open Port 成功应答。接收分支和事件环仍待确认。[ModemManager DPM 实现](https://chromium.googlesource.com/chromiumos/third_party/modemmanager-next/+/c393a917c1095ec07b6da1d9e8460501059544c0/src/mm-port-qmi.c#1755)
- 原厂 B 槽在启动后 16.31–16.56 秒成功读取 `dmesg`。留存中仅有三条 netmgr RX buffer 配置提示，缺少 pipe、status、帧头、checksum 和聚合参数，实际 RX 格式仍待确认。
- 原厂 `debugfs/gsi/ev_dump`、`ch_dump` 和 `stats` 均为 `0220` 写专用。其他原厂入口的挂载和读取权限仍待核对。[GSI 文件注册](https://github.com/CodeLinaro-mirror/la_platform_vendor_opensource_dataipa/blob/LA.VENDOR.15.4.0.r1-15000-pakala.0/drivers/platform/msm/gsi/gsi_dbg.c#L722-L752)
- 独立 `modem=3`、`bb` 未启用时，内核缓存 WDS 返回的 IPv4 参数并更新 MTU 和链路标志，尚未给 `pdp_ip0` 安装 BSD 地址或路由。`SIOCSIFADDR` 回调只更新接口标志，`ANNIBALE_MODEM_IOC_DATA_CALL` 只控制 WDS 请求。[WDS 参数处理](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c#L374) · [接口回调](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c#L325) · [数据呼叫 ioctl](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
- 用户态蜂窝状态注入读取内核状态，现有 DHCP 示例配置 `en0`。所查生产入口尚无负责安装和撤销 `pdp_ip0` 地址及路由的调用方。[蜂窝状态读取](../../hackios-xnu-userland/userland/src/inject/inject_cellular.inc#L35) · [DHCP 示例](../../hackios-xnu-userland/userland/jobs/rc.jobs.net#L5)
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

## 7. 语音和短信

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
- 现有用户态注入代码读取内核状态以供部分 CoreTelephony 和 SystemStatus 调用。它没有接替 CommCenter 的基带启动、呼叫或短信会话。独立 QMI 接口可以验证 MPSS 的能力，原版拨号和短信应用仍依赖 CommCenter 的兼容传输。[蜂窝状态注入](../../hackios-xnu-userland/userland/src/inject/inject_cellular.inc)

- `task-257` 首个宿主阶段覆盖选定 VOICE 端点撤销或更换时清除 `call_state`，以及 VOICE 和 WMS 接收只接受当前在线端点。短信计数仍累计。顶层 `5bc08a5` 记录当时的宿主回归及含 WLAN 的隔离 ARM64 整核链接。后续 Raw Send 宿主回归覆盖重复应答，也确认 WMS 端点撤销并以同一地址重新公告后，迟到的旧应答不计数。K90 上的端点同址重用、真实通话和短信交付仍待验收。[VOICE/WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)

- 同版 K90 原厂的请求序号独立于 `CALL ID`。`libqcrilNr.so` 的 `QcrilAudioSAidlService::onSetParameters` 通过 AIDL 回调交付语音会话标识 `vsid`，同时传递 `call_state` 和 `call_type`。原厂 `libar-pal.so` 的 `SessionAlsaVoice` 有设置 VSID、查找 TX/RX 设备及连接会话设备的入口。PAL 分别为 TX 和 RX 生成 VSID 参数。普通听筒通话实际选中的 VSID 和上下行 DSP 图仍待受控现场核对。[原厂 OTA 版本与分区校验](#9-插卡状态nas-解析与后续验收)
- K90 设备树声明声卡 `sun-mtp-snd-card`。同版 `vendor` 的 `resourcemanager_sun_mtp.xml` 将听筒模式和免提模式的麦克风端点配置为 `CODEC_DMA-LPAIF_RXTX-TX-3`，将听筒与扬声器配置为 `TDM-LPAIF-RX-SECONDARY`。`config_voice` 的候选 VSID `0x11C05000`、`0x11DC5000`、`0x12006000` 和 `0x121C6000` 均映射到 `0xB3000001`。这些值来自静态配置，实际加载的配置与通话图需在原厂运行态核对。[K90 设备树](data/annibale.dts.gz)
- 同版原厂 `sun_mtp` 的 ACDB 按图键向量查到 3 套普通听筒下行图和 9 套听筒麦克风上行图。下行图分别使用默认处理、RVE 或 Fluence NN NS，上行按麦克风处理和侧音配置区分。`0xB3000001` 是这些图共用的选择值。普通电话实际使用的 VSID、处理配置及 TX/RX 图仍待同一通话读回。[图键查找](https://github.com/LineageOS/android_vendor_qcom_opensource_audioreach-graphservices/blob/62591b81ddb14cb1ddecf2a8e7162f2082456793/acdb/src/acdb_data_proc.c#L2233-L2447)
- HackiOS 的 AudioReach 播放将主机 PCM 送到扬声器，DMIC0 采集经 RXTX TX3 将 PCM 送回主机。5 秒录音和 1 kHz 声学环回验证了这两段本机音频。独立 VOICE/QMI 的呼叫状态尚未绑定到通话音频会话，下行语音到本机输出和麦克风到上行语音端点都待实现。[AudioReach 播放](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_reach.c#L549) · [本机 PCM 真机验证](../progress/2026-11-24-mic-m8-resolved.md#3-真机录音结果)
- 原厂运行态对照须在同版 K90 Android 上使用获准的测试 SIM 和受控对端，完成一通普通听筒电话。接通前开始采集，挂断后确认上下行关闭。用同一通话的脱敏记录关联 QCRIL 的 VSID 和呼叫状态、实际加载的音频配置、PAL/AGM 启动的 TX/RX 前端与后端，以及 DSP 图或会话标识。[引导切换 SOP](../plan/device-boot-target-sop.md)
- `f2122546` 的宿主回放分别确认两处状态误更新。可选 TLV 截断时，旧处理器把通话状态清零。重复 Call Information 时，旧处理器把 `CONVERSATION` 改为 `INCOMING`，文本挂断的目标从 CALL ID 37 变为 13。隔离候选要求 TLV 序列完整且 Call Information 唯一，带完整可选 TLV 的合法指示仍可更新状态。七项基带宿主检查和 ARM64 整核链接通过，真机仍须在同一通话中核对接通及结束指示、VSID、TX/RX 启停和两端实测音频。[VOICE 接收实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_voice.inc)

## 8. 验证与剩余事项

- 默认 NAS 注册日志保留注册状态和制式，省去运营商名称、MCC 和 MNC。IPA 运行参数日志保留配置状态、MTU 和链路状态，省去网络地址。状态接口与无线行为保持不变。九项宿主回归及包含 WLAN 的隔离 ARM64 整核链接通过，尚未上机验证。

- ✅ 已完成 QRTR 节点选择、WDS 请求时序、SSR 清理、VOICE 状态和 WMS 发送修复。QRTR、QMI、基带桥、modem 与固件目录共十项宿主检查成功。[VOICE 和 WMS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py)
- ✅ 完整内核构建成功。modemfinal1 的正式硬解版加 `modem=3` 后，真机在 700 毫秒进入 MPSS READY，经 GLINK 接入节点 0 并发现七项 QMI 服务。两读均为 DMS ONLINE、无 SIM。VOICE/WMS 修复晚于该真机轮，已通过宿主与内核构建。
- ✅ WMS 接收计数分类及 Raw Send 事务匹配各通过七项基带宿主回归及含 WLAN 的隔离 ARM64 整核链接。真实短信收发、对端交付及正文读取仍待真机验收。[WMS 验证范围](#7-语音和短信)
- ✅ 基带字符设备的控制权限检查通过七项基带宿主回归及含 WLAN 的隔离 ARM64 整核链接。宿主覆盖状态访问、控制请求的权限检查和成功路径。随后在 K90 上通过 `POLL` ioctl、文本 `poll` 及状态读取的权限验收。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-voice-wms.py) · [真机验收](#92-字符设备控制权限真机验收)
- IPA PAS 15 的搬移目标取自 K90 原厂活动设备节点：`ipa_gsi_region` 基址 `0x9b090000`、区域大小 `0xa000`。原厂 MDT 三个可加载段止于 `0x8568`，按 4 KiB 向上取整后，`PAS_MEM_SETUP` 长度为 `0x9000`。[同代厂商加载规则](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/oneplus/sm8750_b_16.0.0_oneplus_13/drivers/soc/qcom/mdt_loader.c#L272-L305)
- 宿主以原厂 MDT 与三段固件内容核对搬移，未写相邻 GPU 区。IPA 上电及 PAS 15 尚未在生产路径验证。启用前仍需核对 IPA 互连投票，以及 AP SID 的 SMMU 域归属及 DMA 映射。原版 CommCenter 传输入口、持续注册及重启后恢复、通话、短信和数据收发仍待验收。
- 固件 FAT 探测长度与实际读取长度不同时，缓冲按分配容量释放。宿主覆盖读取超出容量而失败，以及读取较小文件成功后释放两种情况。[FAT 与固件搬移回归](../../hackios-xnu-kernel/tools/tests/test-annibale-ipa-map.py)
- MPSS 的 `INIT_IMAGE`、`MEM_SETUP`、`AUTH_AND_RESET` 和 `SHUTDOWN` 共用结果确认和资源归属检查。明确拒绝 INIT 后才可尝试已配置的备用 PAS。鉴权成功后由活动 PAS 状态记录归属。停机或 SSR 遇到未确认结果时保留资源，loader 返还检查不能放行复用。宿主故障注入覆盖初始化、内存准备、鉴权及关闭，正常重启和 SSR 回收仍待真机复核。[PAS 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-loader.py) · [SSR 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)
- 本轮首次用现行 SCM 封装判为已结束的 `rc=-4` 和 `rc=0`、`res1=0x1`，分别回放 PAS 4 和 PAS 38 的明确失败。旧代码在 PAS 4 明确失败后仍调用 PAS 38，SSR 还会撤票并解除 MPSS 持有的 SMEM 锁。修复后，停机和 SSR 先确认 PAS 4 关闭，再关闭仍有归属的 PAS 38，两项均关闭后才继续回收。明确失败保留尚有归属的资源及原有重试入口。WAITQ 未收尾仍按 `HELD` 规则拦截下一笔 SCM。十项宿主检查及 ARM64 整核链接通过，真机 SSR 和温返回仍待验收。[停机与 SSR 宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)
- FAT 读取修复、MPSS PAS 生命周期修复和 VOICE 帧长校验使用同一候选。七项 IPA 与基带宿主测试及 ARM64 整核链接通过。VOICE 的真实通话验收见 §7。[语音验收范围](#7-语音和短信)
- `goodix-rpmh-cold`、`pcie-rpmh-cold` 和 `rpmh-bcm-cold` 各通过一轮正常启动路径的冷启动回归。终版 `rpmh-bcm-cold` 同次验证了 Goodix 供电及触控就绪，UFS 的 CX/MX 投票、MPSS 的 PAS 和 READY，以及 `IP0` 元数据。Wi-Fi 同轮通过 `en0` 活动链路、IPv4 和经 `en0` 的 IPv4 默认路由检查。
- 投票失败和调用方竞争由宿主测试覆盖。三轮真机回归均使用正常启动，运行态竞争和抢占仍待实测。Adreno 显式诊断继续经原有直接 TCS1 事务路径。
- APPS SMMU 路由串行候选通过九组宿主检查和 ARM64 整核链接，真机复测暂缓。
- 源码审查发现两处 IPA 启用前需验证的回收条件。停核超时后 loader 仍进入无锁回收，未停 CPU 可能继续访问 SMMU。相机先记录选中的 context bank，再配置并核对 CBAR，loader 可能在权限确认前访问该 bank。IPA 的回收须确认其他 CPU 已停止相关访问，并核对 context bank 的配置状态和归属。[停核处理](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/psci_smp.c) · [loader 回收](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c) · [相机 SMMU 配置](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_camera_smmu.inc)

## 9. 插卡状态、NAS 解析与后续验收

以下按较早轮次记录各次实测。12 月 4 日已有同一 `READY` 区间内的 NAS 查询、应答及注册通知。[§9.4 的当日读数](#94-12-月-4-日的实体卡与注册读数)

- `simboot1` 与 `modemfinal1` 使用同一登记内核，均为独立 `modem=3`。`simboot1` 读到实体 SIM，DMS 在线，卡应用为 `DETECTED`，NAS 为 `searching`。接手时在设备运行态读到相同状态。卡应用 `READY`、实际注册和运营商业务仍待验收。
- `silent-ro1` 使用修正后的物理槽解析，读到两个活动物理槽，逻辑槽编号分别为 1 和 2。卡应用仍为 `DETECTED`，NAS 仍为 `searching`。该轮日志只给出卡级 `upin=0`，缺少判断是否要求验证所需的预配应用索引及该应用的有效 PIN1 状态。该轮未发送改变卡状态的请求。
- `silent-diag1` 只读解析主、辅 GW 预配索引及有效 PIN 状态。两个索引都未分配；唯一 USIM 应用仍为 `DETECTED`，PIN1 未初始化。旧 Qualcomm QCRIL 在应用已出现、仍为 `DETECTED` 且预配索引未分配时允许选择订阅会话。该轮遗留待核项为 UIM 应答和通知中的卡状态有效性、扩展状态字段及忙状态。该轮未发送改变卡状态的请求。[诊断回归](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-uim.py)
- `silent-aux1` 的自然 `0x002f` 应答和 `0x0032` 通知都有 51 字节旧版状态，未带扩展状态。其中一份应答报告槽 0 有效、槽 1 未知，且两槽均不忙；另一些消息省略有效性字段。双 GW 仍未分配，槽 0 USIM 仍为 `DETECTED`，有效 PIN 未知，NAS 仍在搜索。未发送改变卡状态的请求。
- G27 四线程轮复用独立 `modem=3`。较早快照有 7 条 QMI 服务公告，后期累计日志没有保留这些公告。首份有效且不忙的槽 0 卡状态仍为 USIM `DETECTED`、双 GW 未分配；随后同会话的应答与通知均未出现 `READY`。NAS 在未就绪阶段仍为搜索，缺少 `READY` 后读数。该轮不需再采同类状态。
- 只读映射候选在另一次静默开机中确认 UIM、NAS 端点和唯一 USIM 的物理槽对应关系。相关应答报告槽空闲，未上报有效性；两 GW 仍未分配，USIM 停在 `DETECTED`。没有 `READY`，追加查询未触发。候选未改变卡状态。
- 同内核静默对照只切换是否请求扩展 `GET_CARD_STATUS`。普通请求返回 51 字节 legacy 卡状态；扩展请求返回 53 字节 extended 状态，不带 legacy 或有效性字段。两组缓存均确认槽映射、卡空闲、双 GW 未分配和有效 PIN 未知。没有 `READY`，未发送预配或 PIN 请求。扩展格式已在真机验证，但未补齐预配判据。
- 复核 `task-245/246` 普通和扩展两轮及 `silent-aux1` 的首批留存记录，三轮均先记录物理槽映射，再记录首个 `0x002f` 应答。旧映射行未记录消息号，来源是应答还是通知仍未知。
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
- 独立模式的 SystemStatus 服务显示不再把 QMI 服务上线当作有服务。它复用两秒刷新窗口内的只读快照；取不到有效快照，或快照报告归属无法确认的 `OFF`，则调用系统原方法。宿主回归覆盖缓存过期后收到网络拒绝或 SSR 后状态的情况。该显示只用于界面，不用于验收同会话注册。[用户态回归](../../hackios-xnu-userland/tools/tests/test-cellular-service-state.py)
- 基带桥限制当前打开者提交读请求，关闭或中止时同锁取消旧读。已取出帧的回调继续完成，队列中残留的帧仍可交给新打开者。与原版 close、abort 和 flush 的对照待做。宿主回归通过，尚未在真机验证 BBUpdater 或 CommCenter 接管。[读取生命周期回归](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-read.py)
- C4 开启轮和 C4 关闭的 P14 诊断轮均提前返回启动菜单，末次快照都记录 MPSS `dlw_open failed`。P14 轮的第九次 PAS_SHUTDOWN 成功，第二次 DTB 和 modem PAS 成功，之后未见新的 FATAL 上升沿、READY 或 GLINK 重新接入。两轮都缺本次复位原因。先在已验证的静默基线观察自然事件，再决定是否需要单独关闭 modem 做对照。
- 原版接管的阶段判据：先在 `sahara` 的 selector 3 路径看到真实端点交付 Hello，再确认主机响应、BBUpdater 结束、QMUX 客户端创建和节点 0 QMI 往返。旧记录里的 0 B 无法验收该链路。静默 A/B 仅切换 `bb=1` 后，候选观察到 16 次成功打开后关闭，探针未收到 selector 3；受理、拒绝、完成及通知均未覆盖。两臂 MPSS 和 GLINK 均上线，未观测到 `execenv=1` 或 BBUpdater 启动。

23G90 的 `libPCITransport` 在打开通道后还需初始化两个方向，处理 selector 7 的异步完成，并创建通知任务。初始化失败会关闭已打开的通道，首读不会到达。第二次静默 A/B 在候选中记录到 16 次打开。每次都有方向 0 和 1 的 selector 7 到达，异步通知共 32 次，内核投递均返回 `0x0`。16 次均经 selector 1 显式关闭，未见 `clientClose` 或 selector 3。候选观察 120.41 秒；对照观察 120.58 秒，无 Sahara 事件。两组只记录到 `execenv=0`，候选也未见 BBUpdater 启动或 `Waiting for Hello`。下一步需核对用户态是否处理回调、通知任务是否创建以及传输构造的返回值。

iOS 26.6.2（23G90）中，`IOABPClass::startChannelAsync` 通过 `IONotificationPortGetMachPort` 取得通知端口，提交一个方向标量和三槽异步引用。索引 1、2 保存回调和上下文，桥复制引用后发送零参数完成。`libPCITransport` 在同一次 Sahara 通道打开后的两个方向共用回调 `0x2a357bc08`，各带自己的任务上下文。它用 `dispatch_group_wait` 等待两个方向完成，检查两份 `IOReturn` 均成功后才建立用户态 `notify` 任务。[引用复制](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp#L456) · [启动通道实现](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc#L273)

反汇编入口为 `libIOABP` 的 `0x2a2fa2320`、`0x2a2fa2360`，以及 `libPCITransport` 的 `0x2a357baa0`、`0x2a3580d74`、`0x2a3580dd4`。真机须记录同次打开时两个方向实际执行的回调、各自返回状态及等待结果。两方向均完成且成功后，再核对 `notify` 任务及 selector 3 请求。

23G90 原版 selector 7 复制异步引用，完成后发送零参数结果，再释放 wake port 的发送引用。此前的桥代码在请求内发送，遗漏了这次释放。旧记录无法确定引用泄漏与 16 次通道关闭的关系。

selector 7 先发送零参数异步完成。发送成功后由桥释放请求的 wake port 发送引用。发送失败时，入口返回实际 `IOReturn`，原请求引用由 IOKit 的 MIG 错误路径回收。旧路径在发送失败时仍返回成功，宿主回放已复现。修订后的基带桥和读生命周期宿主检查、隔离 ARM64 整核链接均通过。K90 仍须确认同次打开两个方向的实际用户态回调、通知任务、selector 3 读请求与真实 SBL Hello。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-bridge.py) · [读取生命周期回归](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-read.py)

macOS 宿主用原生 Mach 队列和 IOKit 分发验证三个用例。完成类型 `149` 与 `150` 都能入队和出队，只有 `150` 执行零参数回调；成功和撤销结果均按原 refcon 交付。该对照未连接设备服务。原真机记录的 32 次内核返回成功仍只覆盖发送端。

1. 使用经授权的测试 SIM 和受控对端。在同一 MPSS 会话内先核对有效、空闲卡槽到 GW 预配应用的映射，再确认所选应用 `READY`。无人值守验证 PIN 须有现行授权，由基带的当前状态确认目标为主 GW USIM、明确要求验证且剩余次数充足，单轮提交一次。状态未知、验证失败或超时即停止该步骤。记录只保留状态和错误分类。
   - 有效且空闲但持续未分配时，先对照同型号原厂系统的预配事件顺序。旧 QCRIL 的非 DSDA2 路径由上层请求触发，经 [NAS 映射订阅](https://github.com/AnClark/android_vendor_qcom_proprietary-1/blob/c6dd6f2a54c5e8c078271e0a221c4b622d2079bb/qcril/qcril_qmi/qcril_qmi_nas.c#L26378) 后交 [UIM 选择 GW 会话](https://github.com/AnClark/android_vendor_qcom_proprietary-1/blob/c6dd6f2a54c5e8c078271e0a221c4b622d2079bb/qcril/common/uim/qcril_uim_card.c#L373)。`DETECTED` 通知允许选择，并无自动激活动作。
   - Android 15 仍有 [Radio HAL 订阅入口](https://android.googlesource.com/platform/frameworks/opt/telephony/+/refs/tags/android-15.0.0_r1/src/java/com/android/internal/telephony/RadioSimProxy.java#671)。同版 K90 原厂 `vendor` 另有内部预配路径：`prov_check_sim_provisioning` 等待 Flex Mapping 完成，随后可排队内部预配事件，由处理器核对当前订阅、应用和请求模式，再交 UIM。UIM 检查槽与应用索引、操作、模式和应用类型后才发送请求。原厂通用启动优化分支与此分开。
   - Flex Mapping 缓存初始为零，成功或失败结束后也清零。零只能说明当前没有映射操作；不能确认预配所需的映射已生效。原厂切换接口的映射数组由上层提供，`0x0063` 只读当前物理槽映射。已确认测试卡与当前物理槽匹配，但没有原厂为该卡选择主 GW 的记录。
   - 订阅启用偏好来自原厂 `qcrilNr.db` 的 `qcril_manual_prov_table.USER_PREF`，按卡匹配。查无偏好时，原厂新卡分支才写入默认启用。选应用时优先第一个 USIM，没有 USIM 才选第一个 SIM。现有 UIM 报告可确认卡槽拓扑和应用索引，但不携带启用偏好。移植侧需从可信电话控制面取得与当前卡槽会话绑定的启用决定，再进入预配。现有 `/dev/annibale-modem` 节点权限为 `0666`，不能直接承载这份授权。宿主已验证一次性授权、状态变化撤销及拒绝后不重试；尚未接入实际发送。日常诊断和正式独立载荷组装入口均拒绝 `modem_enroll` 参数，包括值为 `0` 的写法；日常诊断仍可用只读扩展状态。参数检查之外，发布前需独立核对内核构建来源及摘要。
   - `/dev/annibale-modem` 保持 `0666`，状态 `read()`、`GET_STATUS` 和状态 sysctl 继续供 SystemStatus 等只读消费者使用。`POLL`、`DATA_CALL`、`VOICE_CMD`、`SMS_SEND` ioctl 和非空文本写入均调用 `suser(kauth_cred_get(), NULL)`，要求当前线程的有效 UID 为 0。未授权的 ioctl 在获取 `modem_lock` 前返回，未授权的文本写入在 `uiomove` 前返回，两条路径均在状态变更和提交请求前完成检查。[设备节点实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c)
   - 上述检查覆盖现有控制操作。SIM 预配及短信 Raw Read／ACK 的专用生产消费者和授权来源仍待确认。
   - 原厂预配归因（`task-176`）需要能覆盖启动早段的采集来源。按获准范围留存同机同卡的脱敏时间线，从首次 UIM 预配决定之前开始，覆盖首次 GW 绑定及所选应用达到 `READY`，保留订阅启用决定、所选 GW 角色及 AP 预配请求的结果分类。[原厂记录的采集条件](#93-原厂预配记录的采集条件)
   - 原厂时间线中，AP 发起的预配请求及其结果先于首次绑定，可用于核对 AP 发起路径。若完整记录显示在任何 AP 预配请求前，modem 已报告恢复的 GW 绑定，则记为已恢复绑定；只有绑定状态时，最多确认绑定已存在，恢复来源仍未知。若没有可见的 AP 动作，但启动早段或事务记录缺失，来源也记为未知。
   - 原厂时间线用于判断 GW 绑定来源及预配策略。HackiOS 注册另在目标 MPSS 会话内验收，只采信所选 GW 应用持续有效的同一 `READY` 区间内，向当前 NAS 端点成功提交的查询及其匹配应答，或该区间内收到的当前端点有效主动指示。`READY` 前提交的查询即使随后收到应答，诊断也不采信。`READY` 失效后，从重新确认 `READY` 起计，诊断不采信前一区间的事务或缓存。
   - 同会话 NAS 验收（`task-176`）可在独立模式用 `modem_nas_trace=1` 记录既有事件。默认关闭。`modem_uim_extended=1` 用于 UIM 扩展读取，`modem_no_wds=1` 用于抑制独立 WDS 请求。被动观测使用独立启动参数。[启动参数目录](boot-args.md)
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
- 后续宿主复现了运营商缓存问题。sysctl 读取失败或先读到旧值时，旧实现忽略有效二进制快照中的空 `operator_name`，继续显示上一运营商。修复后空字段也更新缓存，`CTCarrier.carrierName` 回退到系统原方法。宿主回归和隔离 arm64e 链接通过。[运营商缓存回归](../../hackios-xnu-userland/tools/tests/test-cellular-service-state.py)
- 两秒缓存到期后，宿主复现了设备与 sysctl 读取失败时仍显示旧信号格的问题。候选每次刷新只使用本轮读到的值，缺失字段回退到系统原方法。宿主覆盖两秒内复用、有效 sysctl 降级和信号格为零，标准 arm64e 构建通过。显示恢复仍待真机验证。[显示回退回归](../../hackios-xnu-userland/tools/tests/test-cellular-service-state.py)
- 真机使用 `aee5369` 辅助盘留机 99.7 秒。唯一 `systemstatusd` 进程映射候选库，读回摘要一致，严格签名检查通过。同次 Wi-Fi 扫描、`en0` IPv4 和默认路由均通过。主 GW 已选、USIM 为 `PIN_REQUIRED`，PIN1 剩余 3 次。NAS 仍在搜索，未建立 `READY` 区间。过期刷新读失败后的显示回退由宿主验证。
- 同一开机检查原生 PIN 界面时，第一种办法在返回主屏并唤醒后超时，未完成唤醒后的截图采样。第二种办法未确认原版设置图标的位置，也未取得设置进入前台的记录。原生 PIN 界面和输入路径仍待确认。
- 用 `SHARE=1` 离线合成 `c8f0b97` 的本地试验发布版本 `v0.0.0`。发布归档与辅助盘读回的 arm64e 库均为 88,000 字节，SHA-256 为 `f542a7bf72c3c51b5a6f9f7da29747df20190a3fe52d8d2d6bc09d60f699677e`。两份读回与隔离构建逐字节一致，ad hoc 签名、`systemstatusd` 作业和注入规则均已核对。
- 12 月 4 日的 `p13-pin-verify` 中，唯一的 `systemstatusd` 进程映射了 `c8f0b97` 的发布库。设备读回 88,000 字节，与上一条发布库摘要一致。`task-255` 仍须在同一次合格真机轮核对实卡注册与界面服务状态。
- 前述试验发布包的内核早于 WMS 短信接收计数候选。WMS 候选已有独立宿主和构建结果，真机收发与正文交付仍待验。见 §7。

### 9.2 字符设备控制权限真机验收

K90 使用内核 `7c947233` 对应构建。与已验静默基线使用相同辅助盘、启动卷和参数，只更换内核。该轮以 `modem=0` 启动，MPSS 关闭。

| 探针 | 真机结果 |
|---|---|
| `O_RDONLY` 描述符 | root 打开后执行 `POLL` 成功。同一进程降至非 root 后沿用原描述符，`read()` 和 `GET_STATUS` 成功，`POLL` 返回 `EPERM`。 |
| `O_WRONLY` 描述符 | 同轮另一进程用 root 打开后写入文本 `poll` 成功。降权后沿用原描述符，写入返回 `EPERM`，读取状态 sysctl 成功。 |

两个探针首次执行均退出 `0`，清理临时文件均成功。留机巡检确认 SpringBoard shell PID 未变化，GPU 仍提交，设备保持健康桌面。本轮验收范围为 MPSS 关闭时的字符设备权限。实卡就绪、入网、业务及 SystemStatus 界面仍按各自条件验收。

### 9.3 原厂预配记录的采集条件

同版原厂 `libqcrilNr.so` 在 radio 进程启动时读取 `persist.vendor.radio.adb_log_on`，缺省值为 `0`，此时先选择 DIAG。属性原本为 `1`，或 DIAG 后端未能选中时，程序选择 Android radio 缓冲区。DIAG 后端选中后若初始化失败，日志会被丢弃。[原厂 OTA 与分区核对](#9-插卡状态nas-解析与后续验收)

同版厂商 init 配置将 `diag_mdlog_bootup` 声明为 `disabled` 和 `oneshot`。其 `early-boot` 启动条件依赖现有属性 `persist.logd.diag.bootup` 与 `persist.logd.diag.modemlog`。

获准采集后，先只读核对设备当前使用的日志路径与留存起点。Android radio 路径须覆盖 `QCRIL_UIM_CARD` 的 DEBUG 日志。留存前按下表筛选并只保留时间、槽位、GW 角色、应用类型、状态及结果分类。ICCID 和 AID 行在写入记录前丢弃。

| 环节 | 保留的事件和判据 |
|---|---|
| 订阅启用决定 | `RILQ` 的 `user preference from db` 记录选择值，`0` 表示停用，`1` 表示启用。若为 `-1`，还须看到 `New card inserted... set user preference to activate` 才能确认走了默认启用分支。 |
| AP 请求及结果 | `QCRIL_UIM_CARD` 的 `qcril_uim_process_change_subscription` 记录槽位、订阅角色和操作。`UIM_MODEM_QCCI` 的 `Token value for change_provisioning` 早于 QMI `0x0038` 发送，只能确认尝试。按会话匹配 `Session_type in response` 与 `qcril_uim_change_prov_session_callback` 的结果。 |
| 首次 GW 绑定与 READY | 同一份卡状态中的 `Index of GW primary prov`、`Index of GW secondary prov` 或 `Index of GW tertiary prov` 给出所选应用的槽位和索引。按该索引核对 `app_type=2` 和 `app_state=7`，确认 USIM 达到 `READY`。 |

首次预配决定之前的窗口缺失，或 AP 请求与应答无法关联时，GW 绑定来源记为未知。此时可按留存记录确认已经观察到的绑定和应用状态。

- 原厂 B 槽同次开机的 `dumpsys isub` 显示该实体 USIM 的订阅为 `uiccApplicationsEnabled=true`。实体卡仍是 `PIN_REQUIRED`，另一槽为 `ABSENT`。
- 原厂 B 槽的 radio 留存覆盖启动后 12.964–75.837 秒。框架在 13.509 秒首次记录已选的 3GPP 应用，13.627 秒再次报告同一索引 0 的 USIM 处于 `APPSTATE_PIN`。该窗口未见 QCRIL 标签，首次预配决定或 `0x0038` 事务仍未取得。
- 该轮未提交 PIN。软件恢复后确认 `product: xnuloader`、`result: idle` 且常驻区为空。

- 后续原厂只读复核在启动后 7.90 秒和 14.78 秒读取服务状态与属性。两次读到的 `init.svc.diag_mdlog_bootup`、两个 `persist.logd.diag` 开关及 `persist.vendor.radio.adb_log_on` 均为空，分类为未设置或不可见。
- 同版 init 配置的两路 radio 服务为 `vendor.qcrild` 和 `vendor.qcrild2`。若当前 shell 可读对应的 `ro.boottime.*`，可将服务首次启动时刻与 radio 留存起点 12.964 秒、框架首条已选应用记录 13.509 秒对照。该属性只提供进程启动时间，触发入口、启用决定和 `0x0038` 应答仍需同次启动日志。属性在现有设备上的可读性尚未验证。
- `adbd` 为 UID 0，可以读取 `bootup` 的元数据。解析结果为类型 `other`、0 字节，修改时间早于本次开机。当前仅有元数据，DIAG 是否保留该次首次绑定仍待确认。
- 主机仅执行读取。软件恢复后确认 A 槽 loader 空闲，常驻区为空。

- 12 月 5 日另一次原厂 B 槽开机，首次获准 ADB 读取的 radio 留存范围为启动后 6.255511–7.943420 秒，开机完成后复读为 6.255511–14.933231 秒。两份留存的起点均比主 `vendor.qcrild` 首次启动（5.459228 秒）晚 0.796283 秒。
- 后一份留存在 12.327027 秒首次记到已选 3GPP USIM，索引为 0，应用状态为 `APPSTATE_PIN`。随后才出现两笔 `GET_UICC_APPLICATIONS_ENABLEMENT`。`phone 0` 的请求和应答为 12.338140、12.342325 秒，成功返回 `true`。`phone 1` 的请求和应答为 12.362763、12.365282 秒，应答为错误。
- 两份留存均未见 RILJ `ENABLE_UICC_APPLICATIONS` 请求，也未见 QMI `0x0038` 请求或应答。主 QCRILD 首次启动到首条 radio 记录之间缺少留存，首次 GW 绑定的触发入口仍未知。

采样后经软件恢复至空闲 A 槽 loader，再用同一已验模板启动 iOS，实载 `0e9158b6`。留机观察 91.88 秒，系统进程和 GPU 检查通过，Wi-Fi `en0` 的 IPv4 地址和默认路由均正常。该次开机的早期日志显示主、辅 GW 均未分配，NAS 为搜索状态（`reg=2`、`ready=0`）。设备继续运行，当前卡状态未另读。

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

原厂采样后恢复的 Placement 载荷在同一次 iOS 开机观察至 692 秒。实载摘要与恢复开机时一致，桌面保持正常，`en0` IPv4 与默认路由仍有效。补读确认 MPSS 会话计数为 0，主 GW 未分配，PIN 状态和剩余次数未知，NAS 仍在搜索（`reg=2`），`ready_interval=0`。较早读到主 GW 已选及 PIN1 剩余 3 次的快照属于另一开机。

原版显示与接管、WMS／VOICE 业务和 WDS／IPA 数据收发按各自判据验收。通话、短信和移动数据实测仍缺少获准的受控对端。静默载荷恢复 Wi-Fi 的结果另见 [P3 连通性记录](2026-12-01-rca-p3-wifi-stability.md#10-p13-静默载荷的-wi-fi-连通性)。

### 9.5 MPSS 服务公告与复位对照

本节使用同一份启用 MPSS 只读诊断的载荷模板，SHA-256 前缀为 `0c58062c`。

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
- 新开机首份成功 `0x002f` 已选主 GW USIM，PIN1 未验证，辅 GW 未分配。该卡状态早于 DMS 上线。同次开机用经签名核验的只读探针复核，主 GW 仍指向目标 USIM，PIN1 剩余 3 次，NAS 为 `reg=2`，未建立 SIM `READY` 区间。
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

`p13-mpss-mdt-span-device` 的单变量候选在真机按同版 MDT 长度完成 `MEM_SETUP`。PAS 38 的 `modem_dtb` 为 `0x1c000`，PAS 4 的 `modem` 为 `0xe400000`。两项鉴权均返回 `rc=0`、`res1=0`。MPSS 在 700 毫秒进入 `READY`，同次 Wi-Fi 通过链路、`en0` IPv4 和默认路由检查。

同轮 `oem stop` 收到匹配的 SSCTL 应答并确认就绪（`outcome=3`）。PAS 4 关闭仍返回 `-3145800`、`res1=0`，未进入 PAS 38 关闭或撤票。Loader 保留资源（`reason=3`、`device=4`），软件恢复后读到 `xnuloader`、`idle` 及空常驻区。

历史留存缺少 WAITQ 睡眠、唤醒及恢复调用的记录。`-3145800`（`0xffcfffb8`）的来源和是否属于 WAITQ 仍待定位。[Linux WAITQ 处理](https://github.com/torvalds/linux/blob/v6.14/drivers/firmware/qcom/qcom_scm-smc.c?plain=1#L93-L117)

K90 原厂设备树在 modem remoteproc 节点声明 `crypto_ddr`，SCM 节点没有独立的 `interconnects` 属性。`qcom_q6v5_init` 取得该路径，由 `qcom_q6v5_pas_set_bw` 提交带宽请求。[K90 设备树](data/annibale.dts.gz) · [带宽路径](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/remoteproc/qcom_q6v5.c?plain=1#L706-L713) · [带宽请求](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/remoteproc/qcom_q6v5.h?plain=1#L54-L65)

`adsp_stop` 在关闭 PAS 4 前投票，两项 PAS 都关闭后撤票。[原厂关闭函数](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/remoteproc/qcom_q6v5_pas.c?plain=1#L1060-L1089)

`p13-drv2-scm-device` 冷启动时，Goodix 未确认供电，UFS 的 CX/MX 投票返回 `0/0`，带宽请求失败。PCIe 首笔 `ldof1` 投票未确认，系统进入桌面时没有 `en0` 或 IPv4 默认路由。同轮 PAS 38 和 PAS 4 鉴权均返回零，MPSS 在 800 毫秒进入 READY 并建立 GLINK。软件复位后 loader 回到 idle。

失败轮启动快照 `s001` 的第 290–291 行确认 DRV2 3.8 有 8 个 TCS，每槽物理容量 `NCPT=16`。第 298 行的 TCS0 空闲，仍保留 UEFI 的触发位和 7 条 DDR 命令。宿主回放复现了旧候选在提交前拒绝该状态。继承槽接手及在途请求保留通过宿主回归和 ARM64 链接。

恢复 `p13-scm-irq-observation` 基线后，PCIe 进入 L0，MHI 和 ath12k 启动，Wi-Fi 扫描、`en0` IPv4 和默认路由均通过。设备健康运行 100.3 秒，留在 iOS。

第三轮 `p13-drv2-irq-clear-device` 使用 IRQ 清除修订版，通过正常冷启动。Goodix 确认 1.8 V 供电并就绪。UFS 的 CX/MX 投票均成功，系统从原 UFS 根卷启动。PCIe 确认首笔 `ldof1` 投票并进入 L0，随后 MHI 和 ath12k 就绪。

同轮 ADSP 在 460 毫秒进入 READY。MPSS 的 PAS 38 和 PAS 4 鉴权均返回零，MPSS 在 700 毫秒进入 READY 并建立 GLINK。Wi-Fi 扫描、`en0` IPv4 和默认路由通过。设备健康运行 100.1 秒，末次 CPU 温度读数为 42.6 °C 和 43.8 °C，留在 iOS。本轮未观察到实际 TCS 超时或竞争，仍待真机验证。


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

普通 UIM 日志省略事务号，槽位记录未区分查询应答与主动通知。真机验收覆盖这次冷启动的事件顺序，首次 GW 绑定来源仍未知。设备保持在健康的 iOS 桌面。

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
- 旧 CoreTelephony 路径在基带仍搜索时即可返回 NR。候选的 `currentRadioAccessTechnology` 和 `serviceCurrentRadioAccessTechnology` 只在同一内核快照确认 USIM `READY`、已注册且制式已知时提供项目制式值，保留系统原方法的结果和回退。[用户态回归](../../hackios-xnu-userland/tools/tests/test-cellular-service-state.py)
- `CTCarrier.allowsVOIP` 描述运营商是否允许在其网络使用 VoIP，用户态修订保留系统原 getter。主 USIM 已选、等待 PIN1、QMI 就绪且 NAS 搜索的宿主回放确认原方法的 `false` 和 `true` 均可读回。宿主回归及隔离 arm64e 库构建和严格签名检查通过。真机尚待只更换该库复核载入和 getter 返回。普通电话仍按 §7 的 QMI、受控对端和双向音频判据验收。[用户态实现](../../hackios-xnu-userland/userland/src/inject/inject_cellular.inc) · [宿主回归](../../hackios-xnu-userland/tools/tests/test-cellular-service-state.py)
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
