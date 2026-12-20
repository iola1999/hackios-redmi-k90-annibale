# K90 硬件 GPS／GNSS 接入方案与详细设计（2026-12-20）

跟进：`P14`（[外设待办](../backlog/platform.md)）。适用版本：XNU 12377（`k90-port`）+ 原版 iOS 26.6.2（`23G90`，iPhone18,3／V57AP，arm64e）。文档性质：纯静态分析与详细架构设计，未改动内核或用户态代码。

## 1. 目标、约束与核心决策

本方案的目标是将 REDMI K90（SM8750）高通 MPSS 内部的硬件 GNSS 接收机（QMI LOC 服务 `0x10`）完整接入原生 iOS 定位链路（`gpsd` -> `CoreGPS` -> `locationd` -> `CoreLocation`），在保留现有 Wi-Fi 网络定位的基础上实现独立卫星定位、速度／航向／海拔上报与 XTRA 预测星历冷启动加速。

以下五项架构决策影响整体接口与原生对齐边界，建议在进入编码前优先确认。

| 决策项 | 推荐方案 | 备选方案 | 取舍依据 |
|---|---|---|---|
| `gpsd` 设备接入方式 | 使用 `gpsd` 原生偏好 `ForceGnssDeviceLibraryName` 加载自研 `arm64e` 设备库 `libannibale-gnss.dylib` | 1）协议级模拟 `libolaf.dylib` 经通道 14 与高通固件通信；2）注入 `gpsd` 拦截 `dlopen` 与 `libPCITransport` | `libolaf.dylib` 走苹果专有芯片二进制协议，模拟成本高且无文档；K90 的 `23G90` `gpsd` 原生读取托管偏好 `/private/var/Managed Preferences/mobile/gpsd.plist` 且 K90 已发布原生通道 14，推荐方案可实现 `gpsd` 零注入 |
| `locationd` 对接策略 | 保持 `locationd` 零注入、零二进制补丁，依靠 `CoreGPS.isAvailable()` 默认 `true` 与在 `PVTM` 同时上报真实 `MeasurementReport` 和 `SvInfo` 通过 `#imag` 校验 | 参照 HakiOS 对 `locationd` 注入库并在内存热补丁跳过 `#imag` 多星座校验 | 实测 `23G90` `CoreGPS.isAvailable()` 默认返回 `true`；阶段 0 反汇编确认 `#imag`（`0x1016e6640` 与 `0x10013f630`）从 `MeasurementReport` 提取星座计数和真实 C/N0，优先以高通 `0x25` 实测卫星数据原生填报通过 |
| 通道 14 与 `bb` 开关依赖 | 默认在 `modem=3 bb=1` 路径直接复用 `AnnibaleBaseband.cpp` 已发布的 `AppleBasebandPCIInterface("gnss")`；当 `bb=0` 且 `modem>=3` 时由内核补发最小通道 14 占位服务 | 仅支持 `bb=1`，或向 `gpsd` 注入拦截 `libPCITransport` | 当前发布载荷默认 `modem=3 bb=1`，通道 14 已原生可用；补发 `bb=0` 占位可防止单独关闭蜂窝桥时 `gpsd` 因打开通道 14 失败在 70 秒后触发 `QueueHang` 循环退出 |
| 内核与用户态传输边界 | 沿用 `/dev/annibale-modem` 新增定长只读／控制 ioctl，辅以无坐标隐私的诊断 `sysctl`（`kern.annibale.gnss_status`） | 参照 HakiOS 通过多个 `sysctl` 传递坐标、辅助位置与 XTRA 文件 | `/dev/annibale-modem` 已具备 `suser` 权限校验和现有状态机；在字符设备上区分 `_gpsd`（UID 267）可访问的 GNSS ioctl 与 `root` 专用的蜂窝控制 ioctl，比散落多个可写 `sysctl` 更容易收口权限与生命周期 |
| 隐私与日志脱敏 | 内核日志、`sysctl` 文本摘要与崩溃诊断永远不输出经纬度、海拔或 NMEA 原文，只记录状态码、精度、卫星数与会话状态 | 调试开关下打印坐标 | 遵守仓库[隐私提交约束](../../AGENTS.md#3-隐私信息提交约束必须遵守)和既有 `annibale_modem_svc.inc` 隐私契约 |

## 2. 现状与上游对照

### 2.1 K90 当前基础与缺口

- **已具备能力**：`hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem.c:159`、`annibale_modem_poll.inc:485` 与 `annibale_modem_svc.inc:741` 已打通 MPSS QRTR 上的 `QMI_LOC`（`0x10`）能力查询（`0x1e`／`0x1f`／`0x20`）、事件注册（`0x21`，携带 `clientStrId="gps"` 与 `clientType=1`）、会话启停（`0x22`／`0x23`）和 `0x24`／`0x25`／`0x26`／`0x2b`／`0x2c` 诊断解析；历史真机轮次确认注册返回 `result=0` 并收到 `pos_ind` 与 `fix_session_state=1`。[基带与定位进展](../progress/2026-11-20-modem-tftp.md)
- **已具备系统环境**：`hackios-xnu-userland/userland/mkjobs.py:179` 已放行 `locationd`（并屏蔽阻塞 `SAPInit` 的 `fairplayd.H2`），未屏蔽 `com.apple.gpsd`；`hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_board.h:37` 与 `AnnibaleBasebandClients.inc` 已发布 `AppleBasebandPCIInterface` 通道 `14 ("gnss")`；系统卷 `/etc/passwd` 已定义 `_gpsd`（UID 267，GID 267，家目录 `/var/db/gpsd`）。
- **核心缺口**：内核未实现 `SET_OPERATION_MODE (0x4a)`、粗位置注入（`0x39`）、UTC 时间注入（`0x38`）及 XTRA 星历查询与分片注入（`0x36`／`0x37`／`0x29`／`0xa7`）；内核只把收到的位置与卫星打成诊断计数，未缓存结构化数据供用户态读取；缺少面向 `gpsd` 的 `gnss::Device` 设备库、`/private/var/db/gpsd` 目录初始化、托管偏好文件与 XTRA 获取进程。

### 2.2 上游参考结论（2026-12-20 核查）

| 上游项目 | 当前状态 | 关键实现与可借鉴项 | 与 K90 的关键差异 |
|---|---|---|---|
| HakiOS（`oosexgang/hakios-xnu-kernel` `common`） | 已在 SM7325（`redwood`）实测跑通 GNSS 到 Maps，提交 `cfca0a3472` 已验证 XTRA 注入（64,145 B／63 片／168 h） | `drivers/board/loc.c` 实现完整 QMI LOC 状态机与 XTRA 分片注入（使用 `0xa7` 替代被基带以错误 94 拒绝的 `0x35`）；`components/location/gnss_device.cpp` 实现 `gnss::Device` 虚表；`darwin/userland/xtra_fetch.m` 定时下载星历 | 目标为去 PAC 的 `arm64` + iOS 27（`24B119`）：版本号为 `0xa2b`（`2603`），`gnss::Device` 为 62 槽；依赖注入 `gpsd` 假造 `libPCITransport` 并拦截 `dlopen`，且热补丁修改 `locationd` 内存跳过 `#imag` 与 `CoreGPS.isAvailable()` |
| UniXNU（`UniXNU` 组织全仓） | 尚无真机硬件 GNSS 实现 | `QcomBaseband` 仅在通道表发布空占位通道 `14 ("gnss")`；`UniXNU-sheng` 的 `ShengQrtr.c` 仅登记 `gps/gps_service` 服务定位条目；社区 `dodge.toml` 仅有宿主模型测试（`hardware_tested=false`） | 无可直接复用的真机 GNSS 驱动 |

## 3. iOS 26.6.2（23G90）静态分析依据

以下全部数据来自本工作区 `hackios-xnu-userland/ios26/rootfs/` 中的 `gpsd`、`locationd`、`com.apple.gpsd.plist` 与 `23G90` 共享缓存（`CoreGPS.dylib`、`libolaf.dylib`）的反汇编实测，用于取代跨版本推测。

### 3.1 `gpsd` 权限、偏好加载与设备库选择

- **LaunchDaemon 配置**（`com.apple.gpsd.plist`）：Label 为 `com.apple.gpsd`，以 `_gpsd:_gpsd`（267:267）运行 `/usr/libexec/gpsd`，声明 Mach 服务 `com.apple.gpsd`，`KeepAlive.AfterInitialDemand = true`、`SuccessfulExit = false`。
- **关键 Entitlements**（`codesign -d --entitlements`）：
  - 只读路径放行：`/private/var/Managed Preferences/mobile/gpsd.plist`、`/usr/libexec/`。
  - 读写路径放行：`/private/var/db/gpsd/`、`/dev/cu.gps`、`/private/var/mobile/Library/Logs/CrashReporter/gpsd/`。
  - 沙盒配置：`com.apple.private.sandbox.profile:embedded = temporary-sandbox`；网络访问 `com.apple.security.network.client = true`；IOKit 用户客户端放行 `AppleBasebandUserClient`、`IOAppleConvergedIPCBBUserClient` 等。
- **偏好域与设备库选择**（`GpsdPreferences::GpsdPreferences` `0x10010e54c`、`GpsdGnssDeviceDylib::GpsdGnssDeviceDylib` `0x10004b674`）：
  - `GpsdPreferences` 读取 `standardUserDefaults`，并依次 `addSuiteNamed:@"gpsd"` 与 `addSuiteNamed:@"com.apple.coregps"`。
  - `GpsdGnssDeviceDylib` 先从 `GpsdPlatformInfo::vendorDylibFullPathName()`（`0x100111dc0`）取得默认库路径（支持 `/usr/lib/libolaf.dylib`、`libfire7.dylib`、`libfire6.dylib`、`libfire3.dylib`、`libindus.dylib` 五类），再读取 `ForceGnssDeviceLibraryName`；该字符串非空时直接覆盖路径并调用 `dlopen(path, RTLD_NOW)`。
  - `GpsdDaemonManager::init`（`0x1001149ec`）检查 `UseLegacyLibXpc`（默认 `false`），按默认走 CoreGPS NSXPC 服务端。

### 3.2 `gpsd` PCIe 通道 14 打开契约

- `GnssHal::CommPcie::openInternal`（`0x10004c098`）初始化 `TelephonyBasebandPCITransportInitParameters`，写入通道号 `0xe`（14，对应 `gnss`）、超时 `timeout * 1000 ms`、标志位 `|= 5`，注册读完成与事件回调后调用 `TelephonyBasebandPCITransportCreate`。
- K90 现有 `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc:260` 对通道 14 的 `BBB_IF_OPEN`、`BBB_IF_CLOSE`、`BBB_IF_WRITE`、`BBB_IF_READ`、`BBB_IF_ABORT_CHANNEL`、`BBB_IF_START_CHANNEL`、`BBB_IF_REGISTER_TIME_EVENT`、`BBB_IF_DEREGISTER_TIME_EVENT` 均返回 `kIOReturnSuccess`，对 `BBB_IF_TIME_SYNC` 返回 `kIOReturnUnsupported`。通道打开成功后 `gpsd` 进入 `newGnssDevice()`，不会触发每 5 秒重试和 70 秒 `QueueHang` 强退。

### 3.3 `libolaf.dylib` 导出、版本号与 `arm64e` 虚表 PAC 契约

- **导出符号**（`libolaf.dylib` 基址 `0x2a4a26000`）：`_getGnssDeviceVersion`（`0x2a4a74e68`）、`_getVersionString`（`0x2a4a71d0c`）、`_newGnssDevice`（`0x2a4a74780`）、`_newGnssDeviceTest`（`0x2a4b6db50`）及基类构造符号。
- **版本号强校验**：`_getGnssDeviceVersion()` 返回 **`0x9cb`（十进制 `2507`，即 `25.07`）**。`GnssDeviceCommon::deviceVersionCheck()`（`gpsd` `0x10004fe18`）通过虚表槽 0（`getObjectVersionNumber()`，discriminator `0x363a`）取值并执行 `cmp w0, #0x9cb`，不相等直接调用 `GpsdRuntime::bounceExit`。实现时必须返回 `0x9cb`，不得沿用 iOS 27 的 `0xa2b`。
- **基类虚表规模**：全量扫描 `23G90` `gpsd` 所有 `autda`（`0x9ed2`）+ `blraa` 虚调用点确认，`gnss::Device` 共 **60 个槽位（slot 0～59，`+0x000`～`+0x1d8`）**，比 iOS 27 的 62 槽少 2 槽，缺少 `setAsyncTrackingInsightReport`（原槽 9）与 `setAssistanceInertialOdometry`（原槽 27）。其中 58 个槽位已提取精确 `arm64e` PAC discriminator，仅槽 1（complete destructor `~Device()`）与槽 32（`setConfigNetworkFreqAssistance`）在 `gpsd` 中无直接调用点。
- **`arm64e` 指针认证约束**：
  - `vptr` 校验：`gpsd` 每次调用 `gnss::Device` 虚函数前执行 `autda x16, x17`，其中 `x17 = (0x9ed2ULL << 48) | (uint64_t)this`，与 `libolaf.dylib` 构造函数 `0x2a4a6f8f8` 的 `pacda` 完全一致。
  - 虚表槽调用：`gpsd` 通过 `blraa x8, x16` 跳转，其中 `x16 = (method_disc << 48) | (uint64_t)&vtable[slot]`。在 `arm64e` 平台下，C++ 虚函数参数类型名若与 `gpsd` 声明的 Itanium mangling 存在偏差，编译器生成的 16 位 `method_disc` 会不一致并在运行时触发 PAC 异常。

下表列出从 `23G90` `gpsd` 反汇编实测提取的全部 60 个虚表槽位与 `arm64e` discriminator，供构建期 PAC 校验脚本逐槽比对。

| 槽位 | 偏移 | 方法职责（来自 `gpsd` 调用方符号） | `arm64e` PAC Discriminator |
|---:|---|---|---|
| 0 | `+0x000` | `getObjectVersionNumber()` | `0x363a` |
| 1 | `+0x008` | `~Device()`（complete destructor） | `gpsd` 无直接调用 |
| 2 | `+0x010` | `~Device()`（deleting destructor） | `0xd2aa` |
| 3 | `+0x018` | `reset(Done)` | `0x224a` |
| 4 | `+0x020` | `clear(Done)` | `0xc1c1` |
| 5 | `+0x028` | `deleteGnssData(uint64_t, Done)` | `0xa9e0` |
| 6 | `+0x030` | `start(uint64_t, Done, Done)` | `0xb711` |
| 7 | `+0x038` | `stop(Done, Done)` | `0x9c03` |
| 8 | `+0x040` | `setPVTMReport(bool x6, PvtmReport, Done)` | `0xa1d7` |
| 9 | `+0x048` | `injectAssistanceFile(...)` | `0x0204` |
| 10 | `+0x050` | `injectRtiFile(...)` | `0x099a` |
| 11 | `+0x058` | `injectSphericalHarmonicIonosphereModel(...)` | `0x22c8` |
| 12 | `+0x060` | `injectAssistancePosition(...)` | `0x2afc` |
| 13 | `+0x068` | `injectAssistanceTime(...)` | `0xbacf` |
| 14 | `+0x070` | `setNmeaHandler(...)` | `0xc26f` |
| 15 | `+0x078` | `startTimeTransferSession(...)` | `0x7dff` |
| 16 | `+0x080` | `stopTimeTransferSession(...)` | `0x715f` |
| 17 | `+0x088` | `setAssistanceAccel(...)` | `0x48f9` |
| 18 | `+0x090` | `setAssistanceGyro(...)` | `0xb0b1` |
| 19 | `+0x098` | `setAssistanceDem(...)` | `0x723a` |
| 20 | `+0x0a0` | `setAssistanceMapVector(...)` | `0x234f` |
| 21 | `+0x0a8` | `setAssistanceMotionActivityContext(...)` | `0xa2f1` |
| 22 | `+0x0b0` | `setAssistanceMountState(...)` | `0xbc13` |
| 23 | `+0x0b8` | `setAssistanceSignalEnvironment(...)` | `0xc099` |
| 24 | `+0x0c0` | `setAssistanceSpeedConstraint(...)` | `0x5265` |
| 25 | `+0x0c8` | `setAssistanceAlongTrackVelocity(...)` | `0xa2e0` |
| 26 | `+0x0d0` | `setThermalRiskState(...)` | `0x8e20` |
| 27 | `+0x0d8` | `setPowerReport(...)` | `0x9e0c` |
| 28 | `+0x0e0` | `setConfigSimulatorMode(...)` | `0xa4a8` |
| 29 | `+0x0e8` | `setConfigEnableGnssConstellations(...)` | `0xadff` |
| 30 | `+0x0f0` | `setConfigRfBandEnable(...)` | `0x49eb` |
| 31 | `+0x0f8` | `setConfigDutyCycling(...)` | `0xdffb` |
| 32 | `+0x100` | `setConfigNetworkFreqAssistance(bool, Done)` | `gpsd` 无直接调用 |
| 33 | `+0x108` | `setConfigCoexistence(uint64_t, Done)` | `0x7c1e` |
| 34 | `+0x110` | `startEmergencyPreemptiveSession(uint64_t, Done, Done)` | `0xaf0d` |
| 35 | `+0x118` | `stopEmergencyPreemptiveSession(Done, Done)` | `0x808c` |
| 36 | `+0x120` | `setEmergencyConfig(Emergency::Config const&, Done)` | `0x72d3` |
| 37 | `+0x128` | `setEmergencySessionSummaryReport(..., Done)` | `0xdecb` |
| 38 | `+0x130` | `setEmergencyPositionReport(..., Done)` | `0xdcec` |
| 39 | `+0x138` | `setEmergencyMeasurementReport(..., Done)` | `0xf732` |
| 40 | `+0x140` | `setEmergencyMeasurementWithEstimateReport(..., Done)` | `0x3b30` |
| 41 | `+0x148` | `startEmergencyPositionRequest(PositionRequest const&, Context const&, Done)` | `0xe036` |
| 42 | `+0x150` | `startEmergencyPositionRequest(PositionRequest const&, Done)` | `0x57f9` |
| 43 | `+0x158` | `stopEmergencyPositionRequest(unsigned, Done)` | `0xe7ec` |
| 44 | `+0x160` | `setNwAssistanceNeededReport(..., Done)` | `0xf4f4` |
| 45 | `+0x168` | `setNwAssistanceGpsRefTime(GpsReferenceTime const&, Done)` | `0x9c56` |
| 46 | `+0x170` | `setNwAssistanceRefPosition(ReferenceLocation const&, Done)` | `0x3cca` |
| 47 | `+0x178` | `setNwAssistanceGpsEphemeris(GpsNavigationModel const&, Done)` | `0x3201` |
| 48 | `+0x180` | `setNwAssistanceGpsAcquisition(GpsAcqAssistance const&, Done)` | `0x1eed` |
| 49 | `+0x188` | `setFtAssistanceNeededReport(..., Done)` | `0x1389` |
| 50 | `+0x190` | `injectFTAssistance(CellFTAssistance const&, Done)` | `0x16aa` |
| 51 | `+0x198` | `decodeSuplInit(Bytes const&, Emergency::Supl::Init&)` | `0x2130` |
| 52 | `+0x1a0` | `setSuplInit(Bytes const&, Emergency::Supl::Context const&, Done)` | `0x3943` |
| 53 | `+0x1a8` | `setSuplInit(Bytes const&, Done)` | `0xc2b7` |
| 54 | `+0x1b0` | `setSuplLocationIdNeededReport(..., Done)` | `0x480b` |
| 55 | `+0x1b8` | `setSuplLocationId(Emergency::Supl::LocationId const&, Done)` | `0x2356` |
| 56 | `+0x1c0` | `abortSuplSession(Done)` | `0xe7c8` |
| 57 | `+0x1c8` | `setSuplSessionStatusReport(..., Done)` | `0x64e4` |
| 58 | `+0x1d0` | `setSuplWlanMeasurementNeededReport(..., Done)` | `0x0076` |
| 59 | `+0x1d8` | `setSuplWlanMeasurements(WlanMeasurementList const&, Done)` | `0x5d45` |

### 3.4 `gnss::Fix` 布局实测（`23G90` `ProtobufUtil::fromProtobuf` `0x100075d54`）

| 偏移 | 类型 | 字段 | 校验要求与填充规则 |
|---|---|---|---|
| `+0x00` | `uint64_t` | `gpsNs` | GPS 时间（自 1980-01-06 的纳秒，等于 `(utcMs - 315964800000 + 18000) * 1e6`），不可为 0 |
| `+0x08` | `float` | `gpsUncNs` | 时间不确定度（纳秒），须 `> 0`（如 `100.0f`） |
| `+0x0c` | `uint8_t` | `gpsValid` | 置 `1` |
| `+0x10` | `uint32_t` | `timeField10` | 置 `0` |
| `+0x18` | `uint64_t` | `clockNs` | 接收机单调时钟（使用 `mach_continuous_time()` 换算纳秒），不可为 `0` 或 `~0ULL` |
| `+0x30` | `double` | `latitude` | WGS-84 纬度，须满足 `[-90, 90]` |
| `+0x38` | `double` | `longitude` | WGS-84 经度，须满足 `(-180, 180]` |
| `+0x40` | `double` | `altWgs84` | 椭球海拔（米） |
| `+0x48` | `double` | `undulation` | 大地水准面起伏（米），须在 `[-120, 100]` |
| `+0x50` | `double` | `vertUnc` | 垂直不确定度（米），须 `> 0` |
| `+0x58` | `double` | `semiMajorHorizUnc` | 水平椭圆长半轴不确定度（米），须 `> 0` |
| `+0x60` | `double` | `semiMinorHorizUnc` | 水平椭圆短半轴不确定度（米），须 `> 0` |
| `+0x68` | `double` | `semiMajorAzimuth` | 椭圆方位角，须满足 `[0, 180)` |
| `+0x74` | `uint32_t` | `reliability` | 允许值经位掩码校验为 `10`／`25`／`50`／`75`，有效定位填 `75` |
| `+0x78` | `uint64_t` | `assistanceUsed` | 辅助信息掩码（无特殊辅助填 `0`） |
| `+0x80` | `uint32_t` | `gnssContent` | `locationd` 仅放行 `>= 3` 的定位，填 `3` |
| `+0x88` | `double` | `speed` | 水平速度（m/s），须 `>= 0` |
| `+0x90` | `double` | `speedUnc` | 速度不确定度（m/s），须 `> 0` |
| `+0x98` | `double` | `verticalSpeed` | 垂直速度（m/s），有限值 |
| `+0xa0` | `double` | `verticalSpeedUnc` | 垂直速度不确定度（m/s），须 `> 0` |
| `+0xa8` | `double` | `course` | 航向角 `[0, 360)`，未知填 `-1.0` |
| `+0xb0` | `double` | `courseUnc` | 航向不确定度，须 `> 0` |
| `+0xb8` | `uint64_t` | `fieldB8` | 置 `0` |
| `+0xc0` | `uint32_t` | `estTech` | 估计技术枚举，置 `0` |

### 3.5 `CoreGPS.isAvailable()` 与 `locationd` `#imag` 多星座校验

- **`CoreGPS.isAvailable()`**（`CoreGPS.dylib` `0x2331a8294`）：读取 `NSUserDefaults(suiteName: "com.apple.coregps")`，优先级依次为：`ForceCoreGPSAvailable` 存在则直接返回其布尔值；否则 `UseLegacyLibXpc` 存在则返回 `!UseLegacyLibXpc`；两键均不存在时默认返回 **`true`**（`0x2331a87a0: mov w0, #1`）。
- **`locationd` 传输选择**（`0x101790020`）：读取 `UseLegacyLibXpc` 偏好；未设置时取 `!CoreGPS.isAvailable()`，在 `23G90` 默认值为 `false`，与 `gpsd` 默认的 CoreGPS NSXPC 服务端一致，无需对 `locationd` 注入或改写。
- **`locationd` `#imag` 多星座与 C/N0 校验**（`0x100130e84` -> `0x1002ab230` -> `0x1016e6640` 与 `0x1001399a4` -> `0x10013f630`）：
  - 阶段 0 反汇编确认两条校验均依赖 `gpsd` `PVTM` 回调传递的 `MeasurementReportCallbackContents`（由 `GnssDeviceCommon::pvtmCallback` `0x100018684` 和 `gnss::Convert::toProtobuf` `0x10001f4d4` 序列化）：
    - **多星座计数（`multiConstFake`，`0x1016e6640`）**：遍历 `Fix` 对象 `+0xf8` 的卫星测量表，按系统掩码累加有效信号（`+0x18 > 0.0f` 或 `+0x1c > 0.0f`）的卫星数：`0x1`/`0x10` 计入 GPS+QZSS（`w23`）、`0x2` 计入 GLONASS（`w25`）、`0x4` 计入 Galileo（`w22`）、`0x8` 计入 BeiDou（`w21`）、`0x100` 计入 NavIC（`w24`）；满足 `BeiDou >= 2` **或** `GPS+QZSS >= 2`（经纬度区域检查通过时 `Galileo >= 2` 亦可）即返回 `0`（通过），否则返回 `1`（`multiConstFake,1`）拦截定位并在连续 30 次后标记 `multicon_fail`。
    - **C/N0 方差与过高检查（`measCn0VarFake`/`cn0HighFake`，`0x10013f630`）**：遍历 `MeasurementReport` `+0x70` 处的 `std::vector<gnss::Measurement>`，要求每条 `gnss::Measurement` 的 `+0xad == 1`（有效标志）、`+0xa8 > 0.0f`（实测 `C/N0` dB-Hz）、`+0x08 != 4`（频段枚举）。使用高通 `0x25` 实测每颗卫星的真实不同 `C/N0` 值上报即可自然具备有效方差。
  - **`23G90` `MeasurementReport` 与 `SvInfo` 关键实测偏移**：
    - `gnss::MeasurementReport`（`gpsd` `0x100018780`、`0x1000187c8`）：`+0x20` 接收机时钟信息，`+0x70` `std::vector<gnss::Measurement>`（24 字节至 `+0x88`）。
    - `gnss::Measurement`（`gpsd` `0x100021580`～`0x100021740` 与 `locationd` `0x10013f6b0`）：`+0x00` 星座与 PRN 标识、`+0x08` band（1 对应 L1/B1/E1，须 `!= 4`）、`+0x09..0x12` 状态标志、`+0x18..0x2f` 时间／观测量、`+0x30` double 观测值、`+0x38` float 不确定度、`+0xa8` float `C/N0`（dB-Hz）、`+0xac` 枚举、`+0xad` uint8 有效标志（须置 `1`）。
    - `gnss::SvInfo`（`gpsd` `0x10001fed0`、`0x100020094`、`0x1000200d0`、`0x100020160`）：`+0x00` `uint32_t system`、`+0x04` `uint8_t prn`、`+0x06` `int8_t gloFrequency`，总长 `0x90` 字节。

## 4. 总体系统架构与数据流

整条链路分为四层，内核与用户态边界清晰，无浮点计算进入内核，且保留现有蜂窝与 Wi-Fi 定位不受影响。

```text
iOS Apps (Maps / Weather / 第三方导航)
        |  CoreLocation XPC
        v
   /usr/libexec/locationd  (原版未修改，CoreGPS NSXPC)
        |  com.apple.gpsd (NSXPC / protobuf)
        v
   /usr/libexec/gpsd  (原版未修改，读取 Managed Preferences/mobile/gpsd.plist)
        |-- dlopen("/annibale/lib/libannibale-gnss.dylib") [ForceGnssDeviceLibraryName]
        |-- 通道 14 ("gnss") -> AnnibaleBaseband AppleBasebandPCIInterface (保持在线)
        v
   /annibale/lib/libannibale-gnss.dylib (arm64e, 实现 23G90 60 槽 gnss::Device)
        |  ioctl(/dev/annibale-modem, ANNIBALE_MODEM_IOC_GNSS_*)
        |  1) 会话启停 -> QMI_LOC START / STOP
        |  2) Wi-Fi 粗位置与时间辅助 -> QMI_LOC INJECT_POSITION / INJECT_UTC_TIME
        |  3) 1 Hz 读取最新定位 + 卫星列表 -> 组装 Fix + MeasurementReport + SvInfo -> PVTM 回调
        v
   XNU 内核: annibale_modem_loc.inc (QMI_LOC 0x10 协议引擎，独立模块)
        ^  ioctl(ANNIBALE_MODEM_IOC_GNSS_XTRA_*)
        |
   /annibale/bin/xtra_fetch (开机单次检查任务，下载 50~64 KB Qualcomm XTRA)
        |
        v  SMEM GLINK IPCRTR (QRTR node 0, service 0x10)
   SM8750 MPSS GNSS 引擎 (L1/L5 多星座接收机)
```

## 5. 数据模型与跨层接口定义

内核侧在 `hackios-xnu-kernel/xnu/files/bsd/sys/annibale_gnss.h`（新建共享头，供内核与用户态共用，防止结构定义失同步）声明所有固定宽度二进制结构体。内核完全不做浮点运算，经纬度（`double`）和精度／速度／航向／信噪比（`float`）按 IEEE 754 原始位模式（`uint64_t`／`uint32_t`）透传，由用户态转换与做有限性校验。

### 5.1 定位快照与卫星列表结构

```c
#define ANNIBALE_GNSS_ABI_VERSION       1u
#define ANNIBALE_GNSS_MAX_SVS           64u

#define ANNIBALE_GNSS_HAS_ALT           (1u << 0)
#define ANNIBALE_GNSS_HAS_VACC          (1u << 1)
#define ANNIBALE_GNSS_HAS_SPEED         (1u << 2)
#define ANNIBALE_GNSS_HAS_COURSE        (1u << 3)
#define ANNIBALE_GNSS_HAS_UTC           (1u << 4)
#define ANNIBALE_GNSS_HAS_SPEED_UNC     (1u << 5)
#define ANNIBALE_GNSS_HAS_COURSE_UNC    (1u << 6)

struct annibale_gnss_sv {
	uint8_t  system;        /* QMI LOC system: 1 GPS, 2 GLONASS, 3 SBAS, 4 Compass/BDS, 5 Galileo, 6 QZSS, 7 NavIC */
	uint8_t  status;        /* 1 idle, 2 search, 3 track */
	uint8_t  health;        /* 0 unknown, 1 healthy, 2 unhealthy */
	uint8_t  valid_mask;    /* bit0: snr, bit1: elev, bit2: azim, bit3: used_in_fix */
	uint16_t sv_id;         /* QMI gnssSvId (PRN / slot) */
	uint16_t reserved;
	uint32_t snr_bits;      /* IEEE float, dB-Hz (C/N0) */
	uint32_t elev_bits;     /* IEEE float, degrees */
	uint32_t azim_bits;     /* IEEE float, degrees */
};

struct annibale_gnss_snapshot {
	uint32_t version;           /* ANNIBALE_GNSS_ABI_VERSION */
	uint32_t fix_seq;           /* 每次新有效定位报告递增，用户态据此防重复上报 */
	uint32_t sv_seq;            /* 每次新 SV_INFO 指示递增 */
	uint32_t valid;             /* 1 表示包含合法 lat/lon/hacc */
	uint32_t session_status;    /* QMI sessionStatus: 0 success, 1 in_progress, 2 fail, 3 timeout */
	uint32_t technology;        /* qmiLocPosTechMask: 0x1 sat, 0x2 cell, 0x4 wifi ... */
	uint32_t has;               /* ANNIBALE_GNSS_HAS_* */
	uint32_t satellites_used;   /* 用于解算的卫星数 */
	uint64_t lat_bits;          /* IEEE double, WGS-84 degrees */
	uint64_t lon_bits;          /* IEEE double, WGS-84 degrees */
	uint32_t alt_bits;          /* IEEE float, metres above ellipsoid */
	uint32_t hacc_bits;         /* IEEE float, horizontal circular unc, metres */
	uint32_t vacc_bits;         /* IEEE float, vertical unc, metres */
	uint32_t speed_bits;        /* IEEE float, m/s */
	uint32_t speed_unc_bits;    /* IEEE float, m/s */
	uint32_t course_bits;       /* IEEE float, degrees */
	uint32_t course_unc_bits;   /* IEEE float, degrees */
	int64_t  utc_ms;            /* Unix epoch ms */
	uint64_t fix_mach_ns;       /* 内核收到该帧时的 mach_continuous_time 纳秒 */
	uint32_t sv_count;          /* 0..ANNIBALE_GNSS_MAX_SVS */
	uint32_t engine_state;      /* 0 unknown, 1 on, 2 off */
	struct annibale_gnss_sv svs[ANNIBALE_GNSS_MAX_SVS];
};
```

### 5.2 辅助注入与 XTRA 状态／传输结构

```c
#define ANNIBALE_GNSS_HINT_POSITION     1u
#define ANNIBALE_GNSS_HINT_TIME         2u
#define ANNIBALE_GNSS_SRC_WIFI          3u  /* eQMI_LOC_POSITION_SRC_WIFI */
#define ANNIBALE_GNSS_SRC_OTHER         6u  /* eQMI_LOC_POSITION_SRC_OTHER */

struct annibale_gnss_hint {
	uint32_t version;       /* 1 */
	uint32_t kind;          /* ANNIBALE_GNSS_HINT_* */
	uint64_t lat_bits;      /* double */
	uint64_t lon_bits;      /* double */
	uint32_t hacc_bits;     /* float, metres */
	uint32_t unc_ms;        /* time uncertainty, ms */
	int64_t  utc_ms;        /* UTC ms */
	uint32_t source;        /* ANNIBALE_GNSS_SRC_* */
	uint32_t reserved;
};

#define ANNIBALE_GNSS_XTRA_SERVERS      3u
#define ANNIBALE_GNSS_XTRA_URL_MAX      128u
#define ANNIBALE_GNSS_XTRA_PART_MAX     1024u

struct annibale_gnss_xtra_info {
	uint32_t version;           /* 1 */
	uint32_t loc_online;        /* 1 表示 QMI_LOC 端点在线 */
	int32_t  validity_status;   /* 0 成功，-1 未返回 */
	uint32_t valid_hours;       /* 有效小时数 */
	uint64_t valid_from_sec;    /* Unix 秒 */
	uint32_t max_file_bytes;    /* 基带声明的最大文件字节数 */
	uint32_t max_part_bytes;    /* 基带声明的单片最大字节数 */
	uint32_t server_count;
	char     servers[ANNIBALE_GNSS_XTRA_SERVERS][ANNIBALE_GNSS_XTRA_URL_MAX];
	uint32_t requests;          /* 收到 0x0029 XTRA 请求指示次数 */
	int32_t  last_part_status;  /* 最近一次 0x00a7 指示状态，-1 无 */
	uint32_t last_part_num;
	uint32_t parts_accepted;
	uint32_t parts_refused;
	int32_t  last_refused_err;  /* 最近一次 QMI 错误码 */
};

struct annibale_gnss_xtra_part {
	uint32_t version;           /* 1 */
	uint32_t total_size;        /* 整文件字节数，上限 256 KiB */
	uint16_t total_parts;       /* 总分片数 */
	uint16_t part_num;          /* 1-based 分片编号 */
	uint16_t part_size;         /* 1..1024 */
	uint16_t reserved;
	uint8_t  data[ANNIBALE_GNSS_XTRA_PART_MAX];
};
```

### 5.3 `/dev/annibale-modem` 新增 ioctl 与权限边界

| ioctl 命令 | 方向 | 负载类型 | 允许调用者 | 语义 |
|---|---|---|---|---|
| `ANNIBALE_MODEM_IOC_GNSS_SNAPSHOT` | `_IOR` | `struct annibale_gnss_snapshot` | UID 0 或 UID 267（`_gpsd`） | 拷贝最新定位、引擎状态与可见卫星列表；`QMI_LOC` 未在线时返回 `ENODEV` |
| `ANNIBALE_MODEM_IOC_GNSS_SESSION` | `_IOW` | `uint32_t`（`0` 停／`1` 启） | UID 0 或 UID 267（`_gpsd`） | 启动或停止周期性 1 Hz 高精度 GNSS 会话；重复启停幂等处理 |
| `ANNIBALE_MODEM_IOC_GNSS_HINT` | `_IOW` | `struct annibale_gnss_hint` | UID 0 或 UID 267（`_gpsd`） | 经 QMI LOC 注入粗位置（`0x39`）或 UTC 时间（`0x38`） |
| `ANNIBALE_MODEM_IOC_GNSS_XTRA_INFO` | `_IOR` | `struct annibale_gnss_xtra_info` | UID 0 或 UID 267（`_gpsd`） | 读 XTRA 有效期、服务器列表与分片接收计数；首次调用或超期自动触发一次 `0x36`/`0x37` 查询 |
| `ANNIBALE_MODEM_IOC_GNSS_XTRA_PART` | `_IOW` | `struct annibale_gnss_xtra_part` | 仅 UID 0（`xtra_fetch`） | 发送单分片 XTRA 数据（`0x00a7`）并同步等待应答／指示或返回最新状态 |

- **沙盒与权限核查要点**：`com.apple.gpsd` 以 `_gpsd`（UID 267）运行且带 `temporary-sandbox`。首轮验证时需核对 `/dev/annibale-modem` 在沙盒内的 `open(O_RDWR)` 是否被放行；若 `temporary-sandbox` 仅允许打开 `/dev/cu.gps`（entitlement 明确列出 `/dev/cu.gps` 读写权限），则可在内核同步提供权限检查与 `/dev/annibale-modem` 相同的 GNSS 专属字符节点，或在 `MiniSandbox` 中评估对 `/dev/annibale-modem` 的访问边界。
- **隐私安全诊断 sysctl**：`kern.annibale.gnss_status`（只读字符串），输出格式如 `online=1 run=1 eng=1 sess=1 tech=0x1 fixes=42 used=11 sv_vis=24 sv_trk=14 xtra_h=168 xtra_ok=63 err=0`，不含任何经纬度或 NMEA 原文。

## 6. 各模块详细设计

### 6.1 内核 QMI LOC 引擎（`annibale_modem_loc.inc`）

为遵守单文件 1200 行上限，将现有分散在 `annibale_modem.c`、`annibale_modem_poll.inc` 与 `annibale_modem_svc.inc` 的 `QMI_LOC` 逻辑抽离到独立的 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_loc.inc`（约 450～550 行），由 `annibale_modem.c` 统一调度。

- **QMI LOC 消息集与事件掩码**：
  - 事件注册 `0x0021`：注册掩码 `0x000001a3`（位 0 `POSITION_REPORT`、位 1 `GNSS_SV_INFO`、位 5 `INJECT_PREDICTED_ORBITS_REQ`、位 7 `ENGINE_STATE`、位 8 `FIX_SESSION_STATE`），携带 `TLV 0x10`（`clientStrId = "gps"`）与 `TLV 0x11`（`clientType = 1`）。保留现有 `mask=0x01` 回退逻辑仅在遇到非零错误时触发。
  - 独立操作模式 `0x004a`（`QMI_LOC_SET_OPERATION_MODE`）：`TLV 0x01` 写入 `uint32_t = 4`（`eQMI_LOC_OPER_MODE_STANDALONE_V02`），防止基带在无 SUPL 辅助服务器时长时间停留在 MS-Based 等待。
  - 会话启动 `0x0022`（`QMI_LOC_START`）：`TLV 0x01` `sessionId = 1`、`TLV 0x10` `fixRecurrence = 1`（周期定位）、`TLV 0x11` `horizontalAccuracyLevel = 3`（高精度）、`TLV 0x14` `minInterval = 1000`（1000 ms）。启动前若尚未下发 `SET_OPERATION_MODE`，先串行下发一次 `0x004a`。
  - 会话停止 `0x0023`（`QMI_LOC_STOP`）：`TLV 0x01` `sessionId = 1`。当 `gpsd` 关闭会话、或 `oem stop` 返回 loader 静默基带前必须发 `STOP`，防止接收机长期空耗。
  - 辅助注入：
    - `0x0039`（`QMI_LOC_INJECT_POSITION`）：构造 `TLV 0x10`（`latitude` double）、`TLV 0x11`（`longitude` double）、`TLV 0x12`（`horUncCircular` float）、`TLV 0x13`（`horConfidence = 68`）、`TLV 0x19`（`timestampUtc` uint64 ms）、`TLV 0x1b`（`positionSrc = 3` Wi-Fi）。
    - `0x0038`（`QMI_LOC_INJECT_UTC_TIME`）：`TLV 0x01` `timeUtc`（uint64 ms）、`TLV 0x02` `timeUnc`（uint32 ms）。
  - XTRA 星历查询与分片注入：
    - `0x0036`（`GET_PREDICTED_ORBITS_DATA_SOURCE`）解析最大文件长度、最大分片长度与最多 3 个服务器 URL（长度前缀字符串列表）。
    - `0x0037`（`GET_PREDICTED_ORBITS_DATA_VALIDITY`）解析 `startTimeInUtc` 与 `durationHours`。
    - `0x00a7`（`QMI_LOC_INJECT_XTRA_DATA`）：编码 `totalSize`、`totalParts`、`partNum`（1-based）与分片字节；每片发送后记录 `0x00a7` 响应与指示状态。如遇错误码 `94`（不支持）记录 `last_refused_err` 供 `xtra_fetch` 切换源或中止。
- **解析逻辑要点**：
  - `0x0024`（`POSITION_REPORT_IND`）：校验 `TLV 0x01` `sessionStatus`、`TLV 0x02` `sessionId`，按 TLV 提取纬度（`0x10`）、经度（`0x11`）、水平圆精度（`0x12`）、海拔（`0x15`）、垂直精度（`0x17`）、水平速度（`0x18`）、航向（`0x1a`）、UTC 时间（`0x1b`）、速度／航向精度（`0x21`／`0x22`）、技术掩码（`0x24`）及使用卫星数（`0x27` 数组长度）。**仅当 `tech & 0x1`（含卫星解算）或 `sessionStatus == 0` 且存在有效经纬度与正精度时置 `valid = 1`**，只上报包含卫星解算的定位，防止未收星时的基站粗估位置进入 `locationd`。
  - `0x0025`（`GNSS_SV_INFO_IND`）：解析 `TLV 0x11` 卫星列表（1 字节 count + N × 28 字节 `qmiLocSvInfoStructT_v02`），提取 `system`、`gnssSvId`、`healthStatus`、`svStatus`、`elevation`、`azimuth`、`snr`，写入 `annibale_gnss_snapshot.svs[]` 并递增 `sv_seq`。
- **并发与复位处理**：
  - 所有快照与状态字段由 `modem_lock` 保护，ioctl 读取拷贝至栈／堆临时缓冲后解锁再 `copyout`。
  - MPSS SSR 或 `modem` 离线时清空 `loc_online`、`valid`、`sv_count` 与 `running`，重启上线后若用户态会话仍处于激活状态，自动重新执行 `REG_EVENTS -> SET_OPERATION_MODE -> START` 恢复会话。
  - 当 `bb=0` 且 `modem>=3` 时，`annibale_bb` 若未整体启用，提供一个仅发布 `ABPInterfaceProtocol="gnss"` 的极简只开不转发通道，确保 `gpsd` 在独立模式下也能通过 `CommPcie::openInternal()`。

### 6.2 `gpsd` 设备库（`libannibale-gnss.dylib`）

源码放置于 `hackios-xnu-userland/userland/src/services/gnss_device.cpp`（与 `camera_device.c` 同级）及头文件 `gnss_device_abi.h`，按 `-arch arm64e -std=c++17 -fvisibility=hidden` 编译，安装路径为 `/annibale/lib/libannibale-gnss.dylib`，ad-hoc 签名并纳入 trust cache。

- **导出入口**：
  - `int getGnssDeviceVersion(void)`：返回 **`0x9cb`**（`2507`）。
  - `const char *getVersionString(void)`：返回 `"host,annibale-gnss 1,FW,SM8750 QMI LOC"`。
  - `gnss::Device *newGnssDevice(void *hal, void *supl, const gnss::Done *onEvent)` 与 `newGnssDeviceTest(...)`：创建 `AnnibaleGnssDevice` 实例，保留 `gpsd` 传入的 `hal`/`supl` 所有权由 `gpsd` 自行释放；在独立串行队列延迟 100 ms 调用 `(*onEvent)(gnss::kSuccess)`，解除 `gpsd` 初始化屏障。
- **23G90 60 槽虚表与 `arm64e` PAC 一致性**：
  - `gnss::Device` 基类严格声明 `23G90` 的 60 个虚函数（slot 0～59），命名空间、枚举名、结构体名与参数类型与 `gpsd` 符号表完全一致，使 Apple Clang 自动生成相同的 `vptr` discriminator（`0x9ed2`）与全部 58 个被调用槽的 `method_disc`。
  - 槽 0 `getObjectVersionNumber()` 返回 `0x9cb`；生命周期方法 `start`/`stop`/`reset`/`clear`/`setPVTMReport`/`injectAssistancePosition`/`injectAssistanceTime` 实现完整逻辑；不支持的 E911／SUPL／时间传递接口按 `libolaf` 契约在串行队列异步回复 `kNotSupported`（7）或 `kSuccess`（1），不在 `gpsd` 调用栈内同步回调以防锁重入。
- **1 Hz 上报与卫星映射**：
  - `start()` 调用 `ANNIBALE_MODEM_IOC_GNSS_SESSION(1)` 并启动 1 秒 `dispatch_source_t` 定时器；`stop()` 取消定时器并调用 `ANNIBALE_MODEM_IOC_GNSS_SESSION(0)`。
  - 每次 `tick()` 调用 `ANNIBALE_MODEM_IOC_GNSS_SNAPSHOT`：仅当 `valid == 1` 且 `fix_seq != last_sent_seq` 时组装 `gnss::Fix`（校验经纬度、精度、速度、航向均有限且在合法区间，否则按 `Fix::isValid()` 要求补全默认安全值）。
  - 同步将 `snapshot.svs[]` 映射为 `gnss::MeasurementReport`（填充 `+0x70` 测量向量中每星的星座、PRN、band、真实 `C/N0` 与有效标志 `+0xad=1`）及 `std::vector<gnss::SvInfo>`：
    - 星座映射：QMI `1 (GPS) -> 0x01`、QMI `2 (GLONASS) -> 0x02`、QMI `5 (Galileo) -> 0x04`、QMI `4 (BeiDou/Compass) -> 0x08`、QMI `6 (QZSS) -> 0x10`、QMI `7 (NavIC) -> 0x20`。
    - 仅填充 `snr > 0` 的卫星，使 `locationd` `#imag` 的多星座计数（`0x1016e6640`）与 `cn0Stats` 方差统计（`0x10013f630`）均依据高通实测收星原生通过。
  - 辅助回传：`injectAssistancePosition` 提取 `lat`、`lon`、`semiMajUncM` 后发 `ANNIBALE_MODEM_IOC_GNSS_HINT(POSITION)`；`injectAssistanceTime` 识别 GPS 纳秒、Mach 纳秒与不确定度，折算当前 UTC 毫秒（扣除 18 闰秒）后发 `ANNIBALE_MODEM_IOC_GNSS_HINT(TIME)`。
- **调试桩（显式隔离）**：仅当存在调试文件 `/private/var/db/gpsd/annibale_fix_test`（`root` 创建、普通发布默认不存在）且内核无真实卫星定位时，允许读取测试坐标与测试卫星用于室内端到端管线回归验证；一旦收到内核真实卫星定位或文件不存在，只上报真实硬件数据。

### 6.3 托管偏好与目录准备（零注入集成）

- 在 `hackios-xnu-userland/userland/var.skel.extra` 与 `init_mount.inc` 中补齐：
  - `/private/var/db/gpsd`（权限 `0755`，属主 `267:267`）。
  - `/private/var/Managed Preferences/mobile/gpsd.plist`（只读 `0644`，属主 `0:0`），写入二进制／XML plist：
    - `ForceGnssDeviceLibraryName` = `"/annibale/lib/libannibale-gnss.dylib"`。
    - `UseLegacyLibXpc` = `false`（显式固定，与 `CoreGPS` 默认值一致）。
- 不修改 `mkjobs.py` 对 `gpsd` 的过滤规则（当前已放行），新增断言确认 `com.apple.gpsd` 未被误入 `DENY`。

### 6.4 XTRA 预测星历获取程序（`xtra_fetch`）

源码放置于 `hackios-xnu-userland/userland/src/services/xtra_fetch.m`（约 200 行，Objective-C ARC + `Foundation`），编译为 `/annibale/bin/xtra_fetch`，作为后台开机任务启动（`root` 运行，日志写 `/private/var/log/annibale-xtra.log` 并限制单文件大小）。

- **触发与节流策略**：
  - 开机后等待网络可达（`en0` 或 `pdp_ip0` 就绪）且 `ANNIBALE_MODEM_IOC_GNSS_XTRA_INFO` 返回 `loc_online == 1`。
  - 计算 `remaining = valid_from_sec + valid_hours * 3600 - now`。若 `remaining >= 86400`（剩余有效超过 24 小时），直接退出，不做网络请求。
  - 若不足 24 小时或无数据，先按基带返回的 `servers[]` 顺序尝试 HTTPS/HTTP 下载，失败再回退到 SM8750 原厂 `xtra-daemon` 的公开源列表（需先从 K90 原厂 `/vendor/etc/xtra_root_cert.pem` 或 `xtra-daemon` 配置核实准确 URL 与 XTRA 格式版本，例如 `xtra3Mgrbeji.bin` 等），限制下载体大小 `<= max_file_bytes`（上限 256 KiB）与超时 15 秒。
  - 按 `min(max_part_bytes, 1024)` 字节切片，顺序调用 `ANNIBALE_MODEM_IOC_GNSS_XTRA_PART`；若某片被基带拒绝（如格式不匹配），中止当前文件并尝试下一个候选 URL；全部被接受后重新读取 `XTRA_INFO` 确认 `valid_hours > 0` 并退出。
- **后台能耗约束**：`xtra_fetch` 仅在开机检查一次，完成后立即退出，不常驻轮询；如需再次刷新，可由用户手动执行或依赖重启后的单次检查，符合低待机功耗与不主动打扰用户的约束。

## 7. 关键风险、待核契约与兜底方案

编码前和首轮上机前需重点收敛以下五项风险：

| 风险项 | 现状与影响 | 编码前／首轮核查方式 | 兜底方案 |
|---|---|---|---|
| `arm64e` 虚表 PAC discriminator 偏差 | 任一槽位 C++ 参数类型与 `23G90` `gpsd` 不一致都会在 `blraa` 触发 PAC 崩溃 | 编写 Python 校验脚本，对比 `gpsd` 全部调用点的 `(slot, disc)` 与编译后 `libannibale-gnss.dylib` `__AUTH_CONST` 的 chained fixup diversity，要求 100% 匹配才通过构建 | 对个别无法确定标准 C++ 原型的非核心槽（如 E911 嵌套类型），反汇编 `gpsd` mangled 符号名还原精确类型声明 |
| `MeasurementReport` 子字段完整度 | 阶段 0 已确认 `#imag` 读取 `MeasurementReport`，其内部时间与测量子结构仍可能有未覆盖的校验字段导致 `gpsd` 丢弃或 `locationd` 拦截 | 编码阶段在室内端到端测试桩下开启 `gpsd` 与 `locationd` 的 `os_log`，核对 `#imag` 各子项（`multiConstFake`、`measCn0VarFake`、`stfFake`）全为 0 | 按实测日志逐项补齐 `gnss::MeasurementReport` 剩余字段；保留单点最小调整空间 |
| `gpsd` 沙盒访问 `/dev/annibale-modem` 权限 | `gpsd` 带 `temporary-sandbox`，`open("/dev/annibale-modem")` 可能被沙盒拒绝并返回 `EPERM` | 首轮桌面直接观测 `gpsd` 日志或用 `_gpsd` 身份实测 `open` | 核对 `gpsd` entitlement 已明确放行的 `/dev/cu.gps` 路径或 `MiniSandbox` 策略，采用符合原生权限的设备节点路径 |
| SM8750 MPSS XTRA 格式与 URL 版本 | 本地 `fw-modem/modem.b29` 不含明文 URL（存放于 Android `/vendor/etc/gps.conf` 与 MPSS NV），拉取不匹配格式会被 `0x00a7` 拒绝 | 运行时首选 MPSS `QMI_LOC 0x0036` 返回的 `servers[]` 列表；下次连接原厂 Android 时只读核对 `/vendor/etc/gps.conf` 补齐备用 URL | 保留仅依靠 `INJECT_POSITION` + `INJECT_UTC_TIME` 的冷启动路径，XTRA 失败不影响正常定位 |
| 室外收星射频开关／天线状态 | 早期室内 15 秒探测记录 `sv_info count=0`，尚未确认 SM8750 MPSS 在 HackiOS 下 GNSS RF 供电与时钟是否已由基带自管 | 在室外开阔环境实测 `QMI_LOC_START` 60 秒观察 `sv_info count` 与 `best_snr` | 若室外 60 秒仍 `sv_info count=0`，对照原厂 Android `strace`／`diag` 抓包核查 MPSS 启动前的时钟、电源或 `QMI_LOC` 初始化序列（如 `SET_ENGINE_LOCK`／`SET_SERVER`） |

## 8. 分阶段实现与文件拆分规划

整个实现拆为四个可独立验证的阶段，每个文件严格控制在 600 行以内（远低于 1200 行上限）。

1. **阶段 0：编码前静态收口（只读，无代码改动，2026-12-20 已基本完成）**
   - ✅ 已补全 `23G90` `gpsd` 全部 60 槽（slot 0～59，58 槽有实测 `arm64e` PAC discriminator）与调用方签名，写入 §3.3。
   - ✅ 已反汇编确认 `locationd` `#imag` 读取 `MeasurementReport` 并提取 `gnss::MeasurementReport`、`gnss::Measurement` 与 `gnss::SvInfo` 关键偏移，写入 §3.5。
   - 🔍 K90 本地 `fw-modem/modem.b29` 无明文 XTRA URL，当前手机未连机；`xtra_fetch` 以基带运行时 `0x0036` 返回列表为首选，待设备切回 Android 时只读核对 `/vendor/etc/gps.conf` 补齐备用 URL。
2. **阶段 1：内核 `QMI_LOC` 引擎与宿主回归**
   - 新增 `hackios-xnu-kernel/xnu/files/bsd/sys/annibale_gnss.h`（共享 ABI 头，约 130 行）。
   - 新增 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_loc.inc`（完整 QMI LOC 协议编解码、状态机与 XTRA 分片，约 500 行），精简 `annibale_modem*.{c,inc}` 中旧的零散 LOC 代码。
   - 扩展 `annibale_modem_dev.inc` 接入 5 个 GNSS ioctl、权限检查与 `kern.annibale.gnss_status` sysctl。
   - 补齐 `bb=0` 时通道 14 的最小占位发布。
   - 新增宿主单测 `hackios-xnu-kernel/tools/tests/test-annibale-gnss-loc.py`：覆盖 `0x24` 坐标与精度解析、`0x25` 多星座卫星列表解码、`0x36`/`0x37`/`0x29`/`0xa7` XTRA 状态机、`0x38`/`0x39` 辅助编码、非卫星定位过滤、SSR 状态清空与恢复，以及权限校验（UID 267 放行快照／会话／提示、拒绝 XTRA 写入和蜂窝控制）。
3. **阶段 2：`libannibale-gnss.dylib` 与零注入用户态集成**
   - 新增 `hackios-xnu-userland/userland/src/services/gnss_device_abi.h` 与 `gnss_device.cpp`（约 450 行），接入 `userland/build.sh` 编译为 `arm64e` 动态库并加入 trust cache。
   - 新增宿主 PAC 校验测试 `hackios-xnu-userland/tools/tests/test-gnss-vtable-pac.py`：静态解析编译产物的 `gnss::Device` 虚表指针与全部 58 个已调用槽 diversity（覆盖 60 槽完整布局），与 `23G90` `gpsd` 实测表逐项比对，并校验 `Fix`／`MeasurementReport`／`SvInfo` 的 `offsetof` 静态断言。
   - 在 `var.skel.extra`、`init_mount.inc` 与构建脚本中部署 `/private/var/db/gpsd` 与 `/private/var/Managed Preferences/mobile/gpsd.plist`；验证 `mkjobs.py` 未过滤 `gpsd`。
4. **阶段 3：`xtra_fetch` 与真机分层验收**
   - 新增 `hackios-xnu-userland/userland/src/services/xtra_fetch.m`（约 200 行）并接入启动脚本；编写宿主模拟测试覆盖有效期判断、URL 回退、分片边界与拒绝重试。
   - 执行第 9 节的室内链路验收与室外真机收星验收，确认无回归后再按提交规范整理合入。

## 9. 测试与验收标准

验收按宿主校验、室内纯链路闭环、室外真实收星、功耗与稳定性回归四层推进，全部依据实测读数判定。

| 验收层级 | 环境 | 动作与观测项 | 通过标准 |
|---|---|---|---|
| 1. 宿主与 ABI 门禁 | macOS 宿主 | 运行 `test-annibale-gnss-loc.py`、`test-gnss-vtable-pac.py`、内核与用户态全量编译 | 全部单测成功；`libannibale-gnss.dylib` 60 槽布局（58 个已调用槽 PAC diversity）与 `23G90` `gpsd` 100% 匹配；`getGnssDeviceVersion == 0x9cb`；代码行数在限额内 |
| 2. 室内端到端管线验收 | K90 真机（室内，`modem=3 bb=1`） | 启动桌面，打开地图触发 `locationd -> gpsd`；读取 `gpsd` 日志、内核 `kern.annibale.gnss_status`；写入受控调试桩 `/private/var/db/gpsd/annibale_fix_test` 验证上报链路 | `gpsd` 单 PID 存活无崩溃、无 `QueueHang`、无 `bounceExit`；日志确认加载 `libannibale-gnss.dylib` 并完成 `onNewGnssDevice(1)` 与 `deviceVersionCheck(0x9cb)`；`locationd` 无 `multiConstFake` 拦截且 `CoreLocation` 收到测试定位；移除测试桩后立刻停止模拟上报 |
| 3. 室外真机收星与 XTRA 验收 | K90 真机（室外开阔地，移走测试桩） | 联网跑通 `xtra_fetch`；关闭 Wi-Fi 仅凭硬件 GNSS 打开地图观察定位与蓝点移动 | `xtra_fetch` 注入成功且 `kern.annibale.gnss_status` 显示 `xtra_h > 0`；60 秒内收到真实卫星（`sv_vis >= 4`、`sv_trk >= 4`、`tech` 含 `0x1`）；关闭 Wi-Fi 情况下地图显示精确蓝点、精度圆收敛至 `< 20 m`，移动时坐标与速度实时更新 |
| 4. 会话释放、SSR 与稳定性 | K90 真机 | 退出地图 30 秒后复查会话状态；验证 5G 蜂窝通话／数据共存；执行 `oem stop` 退回空闲 loader | 退出定位应用后 `gpsd` 下发 `stop()`，`kern.annibale.gnss_status` 显示 `run=0`、`eng=2`（接收机关闭，无后台长耗电）；5G 数据与 VoNR 无回归；退回 `xnuloader` 满足 `idle` 硬校验 |
