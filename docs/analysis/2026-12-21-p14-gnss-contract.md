# P14 · K90 原生卫星定位的静态复核（2026-12-21）

在 iPhone18,3 的 V57 身份下，23G90 的 `locationd` 选择 `CLEurekaController`。它申请 QMI PDS（服务 6）。K90 已在两次开机中拒绝过该服务的客户端分配。应优先验证 PDS 请求和 LOC（服务 16）之间的转换。实施顺序、接口与验收见[接入设计](../plan/2026-12-20-gps-gnss-design.md)。

## 1. 复核范围

| 输入 | 本次读取的版本或位置 | 能确认的范围 |
|---|---|---|
| 工作区 | 顶层 `60b10a8`、内核 `4224b134`、用户态 `c4b3be1` | 源码及指定的本地打包目录。历史运行结果按各自的轮次引用 |
| iOS 26.6.2，arm64e | `hackios-xnu-userland/ios26/rootfs/usr/libexec/` 下的 `locationd` UUID `2F14E160-8804-3EA2-AE9B-EA79A22ACBFE`，`gpsd` UUID `05CC2AD9-B856-353D-81F7-8A56C6FAEDA3` | 下文地址为未加 ASLR 偏移的虚拟地址。两个进程单独寻址 |
| 共享缓存 | `hackios-xnu-kernel/ios26/23G90__iPhone18,3/`，UUID `46e741b70e753f19a3080464f4140b00` | 以 `dsc.py` 读取映像、指令和虚表，按映像索引分段读取 `.symbols` 的本地符号 |
| 对照 | [高通公开 LOC v02 头文件](https://github.com/os-vector/wire-os/blob/a6e4c3a88da42a08085b084791444f736164b62d/qcom-opensource/location/loc_api/loc_api_v02/location_service_v02.h)、[同版编码表](https://github.com/os-vector/wire-os/blob/a6e4c3a88da42a08085b084791444f736164b62d/qcom-opensource/location/loc_api/loc_api_v02/location_service_v02.c)、[libqmi LOC](https://github.com/linux-mobile-broadband/libqmi/blob/1.34.0/data/qmi-service-loc.json)、[libqmi PDS](https://github.com/linux-mobile-broadband/libqmi/blob/1.34.0/data/qmi-service-pds.json) | 高通公开版 IDL（major 2、minor `0x40`） 与机型样本有差异。PDS 的 Parsed Position 在 libqmi 中被注释掉，布局须以 23G90 读取点核对 |

本次只读文件、历史日志和公开资料。没有执行设备操作、构建或运行上游程序。下文按静态分支、历史观测和待验证条件分别给出结论。

## 2. V57 的定位设备选择

### 2.1 设备树和进程内的机型判定

1. [发布合成](../../tools/release/build-release.py)使用 `--identity v57`。[loader 身份表](../../hackios-xnu-kernel/xnuloader/loader_01_base_log_dt.inc)选择 [V57 数据](../../hackios-xnu-kernel/xnuloader/identity_v57.h)，[设备树生成](../../hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc)调用 `dt_identity(&w, &id->product)`。产品数据偏移 103 起的 20 字节为 `product-id`，偏移 269 的 `gps-capable` 为 1。
2. `libMobileGestalt` 在 `0x1b22aaff8` 读取 `IODeviceTree:/product` 的 `product-id`，检查类型与长度 20。`MGIsDeviceOfType` 在 `0x1b22aab64` 比较 8、8、4 字节。`MGGetProductType` 使用 `0x1b2310f70` 起的 32 字节记录，V57 匹配下标 463。这里的下标、下文的设备枚举及 GNSS 厂商编号分属三张表。
3. `locationd` 的 `0x101b12830` 经导入槽 `0x10238c4b8` 调用 `MGIsDeviceOfType`。`0x10074ac58` 起用 `0x101bb9e7c` 的 16 字节和尾部 4 字节拼出同一个产品 ID，命中后 `0x10074ac80` 返回 `0xf0`。非模拟器分支在 `0x10074b210` 或 `0x10074b23c` 调用该枚举函数并缓存至 `0x1025a8ee0`。

### 2.2 工厂选择与 QMI 客户端

| 23G90 位置 | 代入 `0xf0` 后的分支 |
|---|---|
| `0x10082bafc → 0x10172c238` | `CLGnssDeviceFacade::create` 的调用方与入口 |
| `0x10172c298 → 0x1001c6dd0` | `0x10007579c`、`0x10007584c`、`0x1000729c0` 均为假。后者的四个检查为 `0x100072a78`、`0x100072af4`、`0x100072a08`、`0x10074c1a4`。末项 `0x10074c3c0` 对该型号也为假。`0x10172c2d4` 构造的 `CLGnssDaemonDevice` 分支未选中 |
| `0x10172c2dc → 0x1001d62f8` | `0x10007292c` 的末项 `0x1001c52f8` 检查差值 `0xf0 − 0xb8 = 56`，在 57 项范围内且掩码第 56 位为 1。排除项 `0x100072a08` 为假 |
| `0x10172c318 → 0x10172c640 → 0x10168938c → 0x101687570` | 构造 Eureka，`0x101687b20` 引用 `CLEurekaController created`。两类检查均失败才会走 `CLGnssUnknownDevice` |
| `0x101731208` | 引用 `QMI-PDS` 和 `location`。`0x101731300` 传 6，`0x10172b688` 经 `0x10172b6fc` 调用 `libATCommandStudioDynamic` 的 `qmi::Client::createWithQueue`，`0x101731748` 调用 `Client::start` |

`locationd` 的导入槽 `0x10238c8e0` 绑定不带外部 XPC 连接参数的重载。`libATCommandStudioDynamic` 中该重载的入口为 `0x2a1914868`，创建连接的分支在 `0x2a19148dc` 引用 `com.apple.commcenter.atcs.xpc`。本地打包的启动缓存将此服务登记在两个同名 `com.apple.CommCenter` 作业中。它们分别由 `_LimitLoadToDeviceTree` 和 `_LimitLoadFromDeviceTree` 对 `baseband` 节点的条件选择，程序均指向 `/annibale/lib/CommCenter`。

这些分支以原始 23G90、V57 产品属性及非模拟器为前提。工厂被调用的时机、客户端的实际申请者、订阅实例、运行期是否重试，仍须与同次开机的系统日志关联。服务申请本身不足以判断已发生应用定位请求。

### 2.3 两份 K90 运行记录

本地目录为 `docs/progress/evidence/k90auto/`。以下只摘录状态，不保存原始负载。

| 轮次及文件 | LOC 读取点 | PDS 读取点 |
|---|---|---|
| `kernel-12377-p13-qtee3-p13-qtee3/run/s016.log` | 第 4376～4388 行 | 第 7129 行 |
| `kernel-12377-s33-aks3-s33-aks-p2d/run/s016.log` | 第 4757～4762 行 | 第 9772 行 |

- 两次均收到 `0x001e` 应答。TLV `0x10` 的小端长度为 22 字节，按消息号除以 8 取字节、余数取低位起的位号，`0x36/37/38/39/4a/86/88/a7` 均置位。旧日志的 `w0/w1` 只覆盖前 128 位，复核使用完整 TLV。位图只说明固件声明这些消息。
- 两次 `0x20`、`0x21` 应答成功，注册掩码为 `0x187`。更早的 [g4f-r1](../progress/2026-11-20-modem-tftp.md) 只收到 `tech=0x2`、`sv_used=0`。`fixes` 来自会话计数，`loc_fix` 来自会话状态。两者均不能证明卫星参与解算。
- 两次均出现 `annibale-bb: ctl ch 1 msg 0x22 service 0x6 cid 0 slot -1`。[QMUX 分配](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_qmux.h)中，服务查找失败会返回 `0x001f`，分配失败会返回 `0x0005`。这一行没有结果 TLV，也没有调用进程，需分别记录查找结果、分配结果和响应错误码。[桥接实现](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp)的 `bb_find_server` 目前只查 MPSS。

## 3. 两条定位输入如何汇合

### 3.1 Eureka 路径

- `0x10168f21c` 注册 PDS `0x0001`，经 `0x1016a3f2c` 的回调和 `0x1016a4050` 进入 `0x101696c18`。在 `0x101696ed0` 读取单字节状态，在 `0x101696f48` 读取解析后的位置。`0x101645284` 仅在长度恰为 `0x69` 时调用位置回调 `0x1016982c0`。字段的具体转换见设计 §4。
- `0x10168fa18` 注册 `0x0091`，回调 `0x1016a5a0c` 经 `0x1016a5b80` 校验 ID。`0x1016a5cf4` 转到 `0x101690cd8`，它在 `0x101690d08` 取控制器 `+0xa68` 作为结果表，调用 `0x10171be24 → 0x10171be68`。工作函数在 `0x10171be9c` 将第三参数保存至 `x21`，在 `0x10171e014` 传入该表，`0x10171e018` 调用 `0x10013f19c`。
- 独立模式位置在 `0x101697c78` 进入模式 0 分支。`0x101697ce0` 取控制器 `+0xa68`，目的为包装对象 `+0x128`，扣除事件起点 `+0x30` 后正好是 `+0xf8`。`0x101697d24` 调用 `0x10169ad70`，其中检查会话结果和位置有效性。`0x10169b030` 复制卫星表，`0x10169b068` 向回调交付事件。该表会跨消息保留，必须验证停启与失锁时的新旧数据归属。

### 3.2 gpsd 路径

- `gpsd` 的 `GnssDeviceCommon::pvtmCallback`（`0x10001830c`）分别接收 Fix、MeasurementReport 与 SvInfo。`0x100018430` 调用位置回调。`0x100018670` 另检查缓存的 `EnableMeasurementApi`，初始化见 `0x100018c14` 和 `0x10010fb30`。测量回调位于 `0x100018990`，同一轮同时传入时，位置回调在前。
- `MeasurementReport+0x70` 的向量移入 `MeasurementData+0x98`，`SvInfo` 向量进入 `+0xb0`。`0x10001c29c` 在 `0x10001c3b4` 调用 `0x10001f4d4` 转成 protobuf。`0x10002c934` 和 `0x10002c98c` 分别序列化字段 10（`cn0DbHz`）和 13（`isUsable`）。
- `locationd` 的 `0x10012c9cc → 0x100139a48` 处理指示。`0x10013a580` 调用解码器 `0x10013d6b0`，`0x10013e030` 和 `0x10013e03c` 读取两个 protobuf 字段，`0x10013e070` 追加测量至 `+0x98`。`0x10013a5a0` 调用同一个 `0x10013f19c` 写入控制器 `+0x868`。`0x10013a1b4` 将当时的表复制到事件 `+0xf8`，随后异步交付。测量与位置的时间归属须单独验证。

### 3.3 共同的卫星表与定位检查

| 位置 | 静态行为 |
|---|---|
| `0x10013f19c` | 先清旧信号值，遍历输入 `+0x98` 向量，步长 `0xb0`。使用 `+0xad` 的可用标志，调用 `0x100298888` 处理系统与卫星号。`0x10013f318` 和 `0x10013f344` 将 `+0xa8` 的 C/N0 按频段分入两列。独立的 `SvInfo` 向量没有参与这次遍历 |
| `0x1001399a4 → 0x10013f630` | 读取的是统计对象与测量向量，按频段和有效性计算信号统计。目的对象为控制器 `+0xac0`。它和事件内的卫星表用途不同 |
| `0x100130e84 → 0x10013121c → 0x1002ab230 → 0x1016e6640` | 从事件复制卫星表，按系统和卫星号统计有信号的条目。`0x10083e310` 调用此事件入口，回调实际绑定和时序仍需真机确认。`0x1002a2970` 负责复制。检查还受历史状态与位置条件影响。`multicon_fail` 的计数比较与单次结果是否交付是两个判断 |
| `0x100298888`、`0x10171f38c`、`0x1016e6870` | 内部系统位值依次是 GPS 1、GLONASS 2、BDS 4、Galileo 8、QZSS 16。内部 32 在分组时转成 256。日志顺序是 GPS/QZSS、GLO、GAL、BDS、NIC。不要按寄存器编号或 QMI 原值推算顺序 |

结论是必须传递接收机实际提供的测量和质量信息。仅凭 `SV_INFO` 的信噪比无法确定卫星时间、信号类型、可用性或使用状态。系统是否接受位置，以原版服务实际交付和拒绝原因判定。

## 4. gpsd 设备库的适用条件

### 4.1 启动与装载

1. `gpsd` 的 `0x10011272c` 在自动探测时调用 `0x100110854`。其中 83 个 `MGIsDeviceOfType` 调用对应 `0x100147680` 起连续 83 个 20 字节常量。本次逐个与 MobileGestalt 产品表比较，83 个均可找到对应项，V57 的第 463 项没有命中。全部未命中时返回 0。`0x100111a8c` 对 0 保留未知厂商。
2. `instanceDaemon()` 在 `0x10011567c` 检查 `ForceDisableGpsd`，随后检查厂商值。`0x10011575c` 对不支持的平台跳过创建管理器，`0x1001158ec` 根据管理器指针判断启用状态。仅配置设备库路径无法解决这一前置条件。
3. [构建脚本](../../hackios-xnu-userland/userland/build.sh)第 355 行复制 `ios26/var.skel`，其中已有 `/private/var/db/gpsd`，权限 `0700`、属主 `267:267`。[mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py) 的 `--rest` 移除启动触发器。[package.py](../../tools/k90auto/package.py) 的 `add_rest_jobs` 默认启用。
   - 本次基础目录 `userland/root/xpc/launchd.plist` 有 31 项，最终暂存目录 `hackios-xnu-kernel/out/ios26-resume/bbmetal-device/root/xpc/launchd.plist` 有 563 项，后者保留 `com.apple.gpsd` 的 Mach 服务和 `_gpsd` 身份，但没有原始 plist 的 `KeepAlive`。
4. `0x10010e54c` 使用标准偏好，在模式 0 加入 `gpsd`，还加入 `com.apple.coregps`。`0x10010f820` 取 `ForceGnssDeviceLibraryName`，`0x10004b674` 先取厂商路径，再用非空偏好覆盖。`0x10004b7bc` 的装载参数是 4（Darwin `RTLD_LOCAL`）。偏好文件读取权限、偏好实际生效、库签名、沙盒访问和装载成功要逐项验证。
5. `0x100111dc0` 可选 olaf、fire7、fire6、fire3、indus。`0x10004fbc4` 先调用库版本检查，`0x10004fbec` 构造 HAL，`0x10004fc80` 才调用工厂。`0x1000467ac` 的 PCIe 分支限于 `0xca/0x12d/0x12e`，其他分支还涉及 SPI、UART。PCIe 分支的 `0x10004c16c` 使用通道 14。[现有通道](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc)能发布服务，读仍可能超时或被取消，时间事件注册后没有实际事件。`bb_host_write` 没有 GNSS 协议处理器。
6. `CoreGPS.isAvailable` 在 `0x2331a8294` 先取布尔 `ForceCoreGPSAvailable`，其次取布尔 `UseLegacyLibXpc` 的反值，缺省返回真。`locationd` 在 `0x101790020` 经 `CLCoreGPSShim` 查询该值，本地 `UseLegacyLibXpc` 可覆盖。`gpsd` 的对应默认值为假，`0x10010e5e0` 引用 `0x10016cff0` 的 CFBooleanFalse。两端通信方式只在选中这条设备路径后才有意义。

### 4.2 设备库 ABI 复核方法

- [vtables.py](../../hackios-xnu-kernel/tools/dsc/vtables.py) 的 `slots` 从参数地址加 `0x10` 开始读取。传入虚表符号地址。基类 `0x2b2bfcc10`、派生类 `0x2b2bfce00` 的第一个函数分别位于 `0x2b2bfcc20` 和 `0x2b2bfce10`。基类到下张表间隔 `0x1f0`，扣除 16 字节头正好 60 项。构造函数 `0x2a4a6f8c8` 和工厂 `0x2a4a7484c` 验证两个地址点。
- 对本缓存的已认证函数指针，取原始字的第 34～49 位作为 diversity。逐项核对基类和派生类，另与 `libindus` 的 `0x2b2b9e0a8`、`libfire7` 的 `0x2b2b7bae0` 基类表对照，60 项一致。该位域只适用于本缓存布局。独立 Mach-O 应按其 chained fixups 格式解析。
- `gpsd` 调用点可直接交叉核对 58 项，包含 `0x10011ce70` 的槽 51。槽 1 和 32 来自表项与符号。用 `.symbols` 的 local symbols entry 按映像偏移 `0x2a4a26000 − 0x180000000` 匹配，按地址查 `nlist_64` 并用 `c++filt` 解码。方法名和参数来自符号，普通函数的返回类型没有完整编码。
- `vptr` 的 DA 鉴别常数是 `0x9ed2`，虚函数使用 IA 和槽地址区分。只比较编译器生成的签名元数据。库导出 `getGnssDeviceVersion` 在 `0x2a4a74ea0` 返回 `0x9cb`，槽 0 在 `0x2a4a74eec` 返回同值。`gpsd` 的两处比较为 `0x10010cff0`、`0x10004fe78`。
- `_newGnssDevice` 的包装函数 `0x10004acc8` 移出两个智能指针并复制回调，`0x10004ad48` 传临时对象地址。原库工厂会消费部分所有权。调用者在 `0x100124eb4` 等待完成结果，要求结果 1 且设备存在。若将来启用，须验证所有权、异步完成和销毁次序，按实际初始化结果回复。

### 4.3 60 槽参数表

省略 `gnss::` 及 libc++ 的默认分配器、删除器和命名空间。`U64` 指 `unsigned long long`，`Bytes` 指 `vector<unsigned char>`，`Done` 指 `function<void(Result)>`。`CP`、`SUPL` 分别为 `Emergency::Cplane` 和 `Emergency::Supl`。D1、D0 是同一虚析构函数的两个 ABI 入口。

`PVTM` 为返回 void 的 `function`，顺次接收 `unique_ptr<Fix>`、`unique_ptr<MeasurementReport>`、`vector<SvInfo>&&`、`vector<ReceiverBandCorrections>&&`、`unique_ptr<TimeConversionInfo>` 和 `unique_ptr<KlobucharModelParameters>`。槽 8 的六个布尔参数依次控制 PVT、测量、扩展测量、卫星信息、接收机修正和时间信息。

| 槽 | 偏移 | diversity | 派生表目标 | 方法与参数 |
|---:|---|---|---|---|
| 0 | `0x000` | `0x363a` | `0x2a4a74eb4` | `getObjectVersionNumber()` |
| 1 | `0x008` | `0x9407` | `0x2a4a70668` | `~GnssAdaptDevice() [D1]` |
| 2 | `0x010` | `0xd2aa` | `0x2a4a706c0` | `~GnssAdaptDevice() [D0]` |
| 3 | `0x018` | `0x224a` | `0x2a4a7072c` | `reset(Done)` |
| 4 | `0x020` | `0xc1c1` | `0x2a4a70a58` | `clear(Done)` |
| 5 | `0x028` | `0xa9e0` | `0x2a4a728b8` | `deleteGnssData(U64, Done)` |
| 6 | `0x030` | `0xb711` | `0x2a4a712f0` | `start(U64, Done, Done)` |
| 7 | `0x038` | `0x9c03` | `0x2a4a71e84` | `stop(Done, Done)` |
| 8 | `0x040` | `0xa1d7` | `0x2a4ad738c` | `setPVTMReport(bool × 6, PVTM, Done)` |
| 9 | `0x048` | `0x0204` | `0x2a4c27168` | `injectAssistanceFile(Bytes&&, SvPositionSource, function<void (DecodedExtendedEphemeris&&)>, Done)` |
| 10 | `0x050` | `0x099a` | `0x2a4c27e38` | `injectRtiFile(Bytes&&, function<void (DecodedRti&&)>, Done)` |
| 11 | `0x058` | `0x22c8` | `0x2a4a74f00` | `injectSphericalHarmonicIonosphereModel(unsigned, float, vector<SphericalHarmonicsIonosphereParameters>&&, Done)` |
| 12 | `0x060` | `0x2afc` | `0x2a4c66818` | `injectAssistancePosition(double, double, bool, double, double, double, double, double, Reliability, U64, PositionAssistType, PositionAssistOrigin const&, Done)` |
| 13 | `0x068` | `0xbacf` | `0x2a4c67cf4` | `injectAssistanceTime(U64, U64, U64, Done)` |
| 14 | `0x070` | `0xc26f` | `0x2a4ad81dc` | `setNmeaHandler(U64, function<void (vector<string>&&)>, Done)` |
| 15 | `0x078` | `0x7dff` | `0x2a4c6cd0c` | `startTimeTransferSession(function<void (Result, TimeTransferData)>, Done, Done)` |
| 16 | `0x080` | `0x715f` | `0x2a4c6dc70` | `stopTimeTransferSession(Done)` |
| 17 | `0x088` | `0x48f9` | `0x2a4c07ff8` | `setAssistanceAccel(vector<SensorSample3Axis>&&, Done)` |
| 18 | `0x090` | `0xb0b1` | `0x2a4c08fe4` | `setAssistanceGyro(vector<SensorSample3Axis>&&, Done)` |
| 19 | `0x098` | `0x723a` | `0x2a4c68fcc` | `setAssistanceDem(U64, double, double, Done)` |
| 20 | `0x0a0` | `0x234f` | `0x2a4c69950` | `setAssistanceMapVector(U64, double, double, bool, double, double, double, double, bool, bool, bool, bool, bool, Done)` |
| 21 | `0x0a8` | `0xa2f1` | `0x2a4c6a9ac` | `setAssistanceMotionActivityContext(U64, MotionActivityContext, MovingState, Reliability, Done)` |
| 22 | `0x0b0` | `0xbc13` | `0x2a4c6b4ac` | `setAssistanceMountState(U64, DeviceMountState, Done)` |
| 23 | `0x0b8` | `0xc099` | `0x2a4c6bcc4` | `setAssistanceSignalEnvironment(SignalEnvironmentType, Done)` |
| 24 | `0x0c0` | `0x5265` | `0x2a4c6c40c` | `setAssistanceSpeedConstraint(U64, double, double, double, Done)` |
| 25 | `0x0c8` | `0xa2e0` | `0x2a4c68724` | `setAssistanceAlongTrackVelocity(U64, double, double, Done)` |
| 26 | `0x0d0` | `0x8e20` | `0x2a4ad8f08` | `setThermalRiskState(U64, unsigned, Done)` |
| 27 | `0x0d8` | `0x9e0c` | `0x2a4ad903c` | `setPowerReport(function<void (unique_ptr<PwrMeasurement>)>, Done)` |
| 28 | `0x0e0` | `0xa4a8` | `0x2a4adade4` | `setConfigSimulatorMode(bool, int, bool, Done)` |
| 29 | `0x0e8` | `0xadff` | `0x2a4adb5b0` | `setConfigEnableGnssConstellations(unsigned, Done)` |
| 30 | `0x0f0` | `0x49eb` | `0x2a4adbda0` | `setConfigRfBandEnable(bool, bool, Done)` |
| 31 | `0x0f8` | `0xdffb` | `0x2a4adaa58` | `setConfigDutyCycling(bool, Done)` |
| 32 | `0x100` | `0x0644` | `0x2a4adbf6c` | `setConfigNetworkFreqAssistance(bool, Done)` |
| 33 | `0x108` | `0x7c1e` | `0x2a4ad9d34` | `setConfigCoexistence(U64, Done)` |
| 34 | `0x110` | `0xaf0d` | `0x2a4bd0330` | `startEmergencyPreemptiveSession(U64, Done, Done)` |
| 35 | `0x118` | `0x808c` | `0x2a4bd0ad4` | `stopEmergencyPreemptiveSession(Done, Done)` |
| 36 | `0x120` | `0x72d3` | `0x2a4a74f60` | `setEmergencyConfig(Emergency::Config const&, Done)` |
| 37 | `0x128` | `0xdecb` | `0x2a4bd11d8` | `setEmergencySessionSummaryReport(function<Result (Emergency::SummaryReport const&)>, Done)` |
| 38 | `0x130` | `0xdcec` | `0x2a4bd1884` | `setEmergencyPositionReport(function<Result (CP::PositionReport const&)>, Done)` |
| 39 | `0x138` | `0xf732` | `0x2a4bd1fec` | `setEmergencyMeasurementReport(function<Result (CP::MeasurementReport const&)>, Done)` |
| 40 | `0x140` | `0x3b30` | `0x2a4bd2754` | `setEmergencyMeasurementWithEstimateReport(function<Result (CP::MeasurementReportWithEstimate const&)>, Done)` |
| 41 | `0x148` | `0xe036` | `0x2a4bd2ebc` | `startEmergencyPositionRequest(CP::PositionRequest const&, CP::Context const&, Done)` |
| 42 | `0x150` | `0x57f9` | `0x2a4a74fc0` | `startEmergencyPositionRequest(CP::PositionRequest const&, Done)` |
| 43 | `0x158` | `0xe7ec` | `0x2a4bd7080` | `stopEmergencyPositionRequest(unsigned, Done)` |
| 44 | `0x160` | `0xf4f4` | `0x2a4bd78a4` | `setNwAssistanceNeededReport(function<Result (CP::AssistanceNeededReport const&)>, Done)` |
| 45 | `0x168` | `0x9c56` | `0x2a4bd800c` | `setNwAssistanceGpsRefTime(CP::GpsReferenceTime const&, Done)` |
| 46 | `0x170` | `0x3cca` | `0x2a4bd8e40` | `setNwAssistanceRefPosition(CP::ReferenceLocation const&, Done)` |
| 47 | `0x178` | `0x3201` | `0x2a4bda040` | `setNwAssistanceGpsEphemeris(CP::GpsNavigationModel const&, Done)` |
| 48 | `0x180` | `0x1eed` | `0x2a4be328c` | `setNwAssistanceGpsAcquisition(CP::GpsAcqAssistance const&, Done)` |
| 49 | `0x188` | `0x1389` | `0x2a4be4964` | `setFtAssistanceNeededReport(function<void (CP::CellFTAssistanceRequest const&)>, Done)` |
| 50 | `0x190` | `0x16aa` | `0x2a4be50cc` | `injectFTAssistance(CP::CellFTAssistance const&, Done)` |
| 51 | `0x198` | `0x2130` | `0x2a4a4e5c8` | `decodeSuplInit(Bytes const&, SUPL::Init&)` |
| 52 | `0x1a0` | `0x3943` | `0x2a4a4ff84` | `setSuplInit(Bytes const&, SUPL::Context const&, Done)` |
| 53 | `0x1a8` | `0xc2b7` | `0x2a4a75020` | `setSuplInit(Bytes const&, Done)` |
| 54 | `0x1b0` | `0x480b` | `0x2a4a51d28` | `setSuplLocationIdNeededReport(function<Result ()>, Done)` |
| 55 | `0x1b8` | `0x2356` | `0x2a4a52348` | `setSuplLocationId(SUPL::LocationId const&, Done)` |
| 56 | `0x1c0` | `0xe7c8` | `0x2a4a54898` | `abortSuplSession(Done)` |
| 57 | `0x1c8` | `0x64e4` | `0x2a4a54e2c` | `setSuplSessionStatusReport(function<void (SUPL::SessionStatus const&)>, Done)` |
| 58 | `0x1d0` | `0x0076` | `0x2a4a554d8` | `setSuplWlanMeasurementNeededReport(function<Result (SUPL::WlanMeasurementRequest const&)>, Done)` |
| 59 | `0x1d8` | `0x5d45` | `0x2a4a55af4` | `setSuplWlanMeasurements(SUPL::WlanMeasurementList const&, Done)` |

### 4.4 数据布局与有效性

以 `gpsd` 发送方向的 `0x100018034` 为主，对照 `0x100075d54` 的反向转换。下列偏移是对象内的已读字段。末字段偏移不能确定对象分配大小。

| 对象 | 读取点与约束 |
|---|---|
| `Fix` 时间 | `+0x00` GPS 纳秒、`+0x08` 不确定度、`+0x0c` 时间标志、`+0x10` 时间附加字段、`+0x18` 接收机时钟。`0x10002a0cc` 调用位置与速度检查，`0x1000183dc` 另走接收机时钟转换。AP 接收时刻只能作到达时间 |
| `Position` | 从 `Fix+0x30` 起，依次为纬度、经度、椭球高、起伏、垂直不确定度、长轴、短轴、方位，均为 double。`0x10003250c` 检查纬度绝对值至 90、经度大于 −180 且至 180、高度至少 −500、起伏 −120 到 100、三项不确定度为正、方位在 `[0,180)` |
| 位置元数据 | `+0x70` 来源、`+0x74` 可靠度、`+0x78` 辅助标志、`+0x80` 内容类型。`0x100018270` 对小于 5 的值加一编码，超出范围编码成 0。枚举须按含义映射 |
| `Velocity` | `+0x88/90/98/a0/a8/b0` 分别为水平速度、其不确定度、垂直速度、其不确定度、航向、其不确定度。`0x1000325c8` 要求非负速度、正不确定度和有限垂速。未知航向用 −1，已知需在 `[0,360)` 且不确定度为正。`+0xb8` 另有 64 位字段，`+0xc0` 为估计技术 |
| `Measurement` | `0x100043cb8` 确认步长 `0xb0`。`+0x08` 频段、`+0x30/38` 卫星时间与不确定度、`+0x40/48` 频偏与不确定度、`+0xa0` 扩展指针、`+0xa8` C/N0、`+0xad` 可用标志。`0x10001c1bc` 的 `fillIsUsableFlag` 在部分硬件上按时间或频偏及其不确定度重算可用性 |
| `SvInfo` | `0x10001fed0` 和 `0x100020760` 的迭代步长为 `0x88`，与 `0x100043bd4` 的析构步长一致。`+0x00/04/06` 读系统、卫星号、GLONASS 频号，`+0x18/30/70` 涉及需释放的对象。其内容与原始测量分开传递 |

## 5. Android 与上游对照

### 5.1 同代号 Android 样本

采用公开的 [annibale 国际版系统文件](https://github.com/xiaomi-annibale/poco_annibale_dump/tree/c75a1f27d1fbd9cd3099a7215a8fe5dd128f6f86/vendor)，版本 `OS3.0.8.0.WPKMIXM`。它能提供同代号协议参考。国行 K90 实际安装的 vendor 版本、运行期服务器选择和 MPSS 支持范围仍需独立核对。

| 文件 | 可复核的结果 |
|---|---|
| [gps.conf](https://github.com/xiaomi-annibale/poco_annibale_dump/blob/c75a1f27d1fbd9cd3099a7215a8fe5dd128f6f86/vendor/etc/gps.conf) | 第 7～12 行为校时服务器和 CA 目录，第 202 行启用系统时间辅助。未见生效的 `XTRA_SERVER` 列表 |
| [xtra-daemon](https://github.com/xiaomi-annibale/poco_annibale_dump/blob/c75a1f27d1fbd9cd3099a7215a8fe5dd128f6f86/vendor/bin/xtra-daemon) | 789400 字节，SHA-256 `3a76101f76306f76fe925456e26675dbfcd9c1e64224216ff28662b166f29932`。出现 `https://pathcf.prod.xtracloud.cn/xtra3Mgrbeji.bin`，以及 `path1`、`path2`、`path3` 三个 `xtracloud.net` 子域的 `xtra3Mgrbeji.bin` 与 `xtra3grcej.bin`。仅确认字符串，未请求服务器 |
| [libloc_api_v02.so](https://github.com/xiaomi-annibale/poco_annibale_dump/blob/c75a1f27d1fbd9cd3099a7215a8fe5dd128f6f86/vendor/lib64/libloc_api_v02.so) | 464224 字节，SHA-256 `6312eeebbf4269989213062c556581f0941818a302e7b099307af8a530838b4f`。服务对象 `0x6c1b0` 为服务 16，`0x667ac` 检查 major 2、minor `0xae`、tool 6。`setSvMeasurementConstellation` 在 `0x31e30` 发送 `0x88`。`reportGnssMeasurementData` 在 `0x37218` 起比较主序号与子序号 |

使用 ELF 动态符号 `loc_qmi_idl_service_object_v02` 找到请求表 `0x16d48`、指示表 `0x17450` 和类型表对象 `0x68028`。按每条 6 字节读取消息号、表索引和最大负载。消息描述符表位于 `0x68700`，聚合类型表位于 `0x68050`。数组的线上长度由描述符给出，宿主 C 结构含对齐空隙。

| 消息 | 描述符位置 | 最大 TLV 总字节 | 对设计的影响 |
|---|---|---:|---|
| 注册请求 `0x21` | `0x17e10` | 29 | 含客户标识扩展，公开旧 IDL 仅列掩码 |
| 启动请求 `0x22` | `0x17e20` | 150 | 最小间隔是 TLV `0x13` |
| 位置指示 `0x24` | `0x17e5a` | 7642 | 技术掩码、UTC、已用卫星列表分别在 `0x23/25/2c` |
| 卫星概况 `0x25` | `0x17f79` | 9476 | 基础列表为 `0x10`、类型 8，扩展列表为 `0x11`、类型 9。完整消息可能超过现有 GLINK 接收上限 |
| 测量指示 `0x86` | `0x1896a` | 5438 | `0x1b` 和 `0x2e` 均引用类型 66，分别最多 16 和 8 条。`0x36/37` 为额外的子序号字段 |
| 配置请求 `0x88` | `0x18953` | 34 | 测量星座掩码为 `0x10`、8 字节 |
| XTRA 请求 `0xa7` | `0x18dad` | 1064 | 含附加可选项。设计选用的子集见接入设计 §6 |

### 5.2 可复用的上游经验

- [HakiOS redwood 状态](https://github.com/oosexgang/hakios-sm7325/blob/43e09ef377f4f113d741ca5e029a0354889af34e/device.conf#L25) 标为部分支持，作者报告有卫星可见时 Maps 收到定位。
- [LOC 客户端](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996adea7dabcc63fe323a8170e1e8b9dd3/drivers/board/loc.c)可用于对照字段和来源判断。
- [设备库](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996adea7dabcc63fe323a8170e1e8b9dd3/components/location/gnss_device.cpp)与[系统适配](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996adea7dabcc63fe323a8170e1e8b9dd3/components/location/inject_locationd_gnss.c)使用不同的设备身份和修改过的定位路径。
- 后续 [XTRA 提交](https://github.com/oosexgang/hakios-xnu-kernel/commit/cfca0a3472)报告 64145 字节、63 片、有效 168 小时。该结果只适用于 redwood。
- [UniXNU 的 Coachz 通道表](https://github.com/UniXNU/QcomBaseband/blob/22109ca67af785d751fa671517085ed6903aa885/baseband/coachz_bb_channels.h)列出 GNSS 通道。[Dodge](https://github.com/UniXNU/UniXNU/blob/c0748a38f5d55359f21074988a7ce71975b08cd9/docs/.vitepress/device-records/dodge.toml#L701) 记录宿主模型，[alioth](https://github.com/UniXNU/UniXNU/blob/c0748a38f5d55359f21074988a7ce71975b08cd9/docs/.vitepress/device-records/alioth.toml#L682) 记录待调查项。这些公开材料未给出可复用的 V57 真机 PDS 转换结果。

## 6. 最小复查命令

从工作区根目录执行。先核对文件大小和 UUID。`slots` 参数传表头，`objdump` 按地址区间读取。替换系统版本后须重新定位各调用方。

```sh
locationd=hackios-xnu-userland/ios26/rootfs/usr/libexec/locationd
gpsd=hackios-xnu-userland/ios26/rootfs/usr/libexec/gpsd
dsc=hackios-xnu-kernel/tools/dsc/dsc.py
ls -lh "$locationd" "$gpsd"
xcrun dwarfdump --uuid "$locationd" "$gpsd"
python3 -B "$dsc" info
python3 -B "$dsc" slots 0x2b2bfcc10 --count 60
python3 -B "$dsc" slots 0x2b2bfce00 --count 60
xcrun objdump -d --arch=arm64e --start-address=0x10172c238 --stop-address=0x10172c3b0 "$locationd"
xcrun objdump -d --arch=arm64e --start-address=0x1017312e8 --stop-address=0x101731310 "$locationd"
xcrun objdump -d --arch=arm64e --start-address=0x101645284 --stop-address=0x1016453c0 "$locationd"
xcrun objdump -d --arch=arm64e --start-address=0x10171be68 --stop-address=0x10171c200 "$locationd"
xcrun objdump -d --arch=arm64e --start-address=0x100115674 --stop-address=0x1001157b4 "$gpsd"
```

## 7. 真机链路实测（2026-12-21）

本节记录同一台 K90 在 23G90／iPhone18,3 身份下的控制面和 LOC 链路结果。原始日志、截图和完整 QMI 内容留在被忽略的轮次目录；这里只保留消息号、TLV 类型和长度、结果码与计数，不记录经纬度或轨迹。

- `kernel-12377-gps-pds-loc2-gps-pds-loc2`：PDS 客户端获得服务 6 的 CID 1，并收到 Reset、Get Service State、Force Receiver Off、Set Event Report、LPP、Set Service State、Auto Tracking、Set Default Tracking Session、`0x5557`、`0x5558` 和后续私有消息。打开地图后出现 Set Default Tracking Session 的 `01/10`，值为模式 0、超时 255、周期 1、精度 400；随后出现 Auto Tracking=1。
- 该轮同时收到 `0x37`、`0x8b`、`0xad`、`0x38`、`0x96`、`0x20` 等消息。`0x37` 的最大单个 TLV 长度为 1541 字节，超过 `modem_qmi_send` 的 512 字节缓冲。它们保留为未实现的辅助路径，不改变独立定位的前置链路。
- 代理把 Set Service State=1 视为解除同一客户端此前的 Force Receiver Off。解除后向 LOC 发送 `0x4a` 模式 4，收到 result 0；发送 `0x22` 启动请求，收到 result 0；`loc_eng` 从 `-1` 变为 `1`，`loc_fix` 为 `1`。自动跟踪关闭后代理发送 `0x23`，收到 result 0。
- LOC 在室内只返回技术位 `0x2` 的位置报告，状态为 `1`，已用卫星数为 0；这些报告没有卫星参与，代理不向 PDS 派发。
- `kernel-12377-gps-pds-meas-gps-pds-meas` 用注册掩码 `0x01000187` 和 GPS 测量配置 `0x88` 收到 `0x86` 指示。室内样本的 `seq` 为 3 和 7、`total` 为 10、系统值为 1，TLV `0x1e` 的 8 字节掩码分别为 `0x1` 和 `0x8`。该样本没有卫星测量列表，不能据此确定带卫星列表时的 TLV 和输出字段。
- 同一室内环境切到 Android 16 B 槽，通过临时定位探针连续请求 GPS 超过 50 秒。原版 `GnssStatus` 的状态表列出 65 个条目，但 `signal>0` 为 0、`CN0>=20` 为 0、`used` 为 0、最高 `CN0` 为 0.0；GPS provider 没有位置解算。Android 的 65 是带零信号的星座表条目，不能当作可见卫星。两端的可用卫星证据一致，当前环境没有可供接收机使用的卫星信号，台架室内结果不能用来判断 PDS/LOC 转换是否缺少卫星。

## 8. 室外定位验证（2026-12-22）

本轮使用 `12377-gps-meas2` 内核，在 `AnnibaleGPS` 前台和后台 `gnsslog` 记录开启的条件下完成室外采样。原始日志与观测计数不进入仓库。

- 内核环形日志包含 138 条 `status=0`、`tech=0x1`、同时带经纬度的 LOC 位置报告，卫星使用数为 5～24，平均 17.2。另有 58 条 `status=1` 的无效或降级会话报告；这些报告不进入 PDS 位置转换。
- 138 条有效 LOC 位置报告全部进入 PDS 位置指示。日志出现 `PDS indication seq=120 queued=1 unsubscribed=0 stale=0`，没有客户端代次或订阅导致的丢弃。
- LOC `0x86` 室外采样中，测量条目数与有信号条目数最高均为 35；C/N0 最高 37.7 dB-Hz，前四条平均最高 34.0 dB-Hz。PDS `0x91` 桥接队列达到 256 条，丢弃计数为 0。这里的 35 是测量条目数，不等于参与 PVT 的卫星数。
- CoreLocation 返回了有效位置，地图形成稳定单点；应用显示的 `±7 m` 和 `±14 m` 来自 `CLLocation.horizontalAccuracy`，是系统给出的水平精度半径，不是相对已知坐标测得的定位误差。本轮没有地面真值，不能从日志断言实际距离误差为 7 米或 14 米。
- 离开室外信号后，后续 LOC 报告变为 `status=1`，最后几秒的已用卫星数降到 5，C/N0 最大值约 35 dB-Hz。`locationd` 保留最后一次有效位置，地图单点和应用中的最后定位时间不随后台 GNSS 状态刷新；应用底部每秒更新的内核统计仍持续变化，两者时间源不同。
- `loc_sv` 仍为 0，原因是 LOC `0x25` 的扩展卫星列表 TLV `0x11` 尚未解码；它不影响 LOC `0x24` 的位置解算、LOC `0x86` 的测量计数或 CoreLocation 定位结果。
