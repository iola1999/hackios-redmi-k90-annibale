# 原生 CommCenter 对接 SoC 内置基带：iOS 26 契约、桥接设计与里程碑（草稿，2026-11-29）

适用范围：REDMI K90（SM8750）上的 XNU 12377 与未修改的 iOS 26.6.2（23G90，iPhone18,3，基带型号 MAV25）。本文结论来自 23G90 共享缓存与系统卷的静态分析，以及 [UniXNU/QcomBaseband](https://github.com/UniXNU/QcomBaseband)（`dd0199cf`，iPadOS 17 + SC7180）的方案对照。前两轮上机结果见第 7 节；第 2.7 节的固件目录、选择子 15 与 `mkbbfw.py` 尚未上机。基带侧已验收的能力见[批 14 实测 §6](../progress/2026-11-27-batch14-results.md#6-b5r46flipwd25-mpss-node-0-与双槽-uim-验收p13)，待办条目是 [P13](../backlog/platform.md)。

## 1. 结论

- CommCenter 进程内的基带管理（ABM，`libBasebandManager`）按 MAV25 的 PCIe 方式工作：经 `libIOABP` 找 `AppleBasebandPCIInterface`（每个通道一个服务）、`AppleBasebandPCIControl` 和 `AppleBaseband` 三类 IOKit 服务，再由 BBUpdater（`libBBUpdaterDynamic`，`BBUEUR25Loader`）读 BHI 寄存器、推送固件、走 Sahara，之后在 `qmux1`／`qmux2` 两个通道上收发 QMUX 封装的 QMI。
- 23G90 的通道表、user client 方法号与 iOS 17（21H461）一致，参考实现的接口划分可以沿用。MAV25 的差异集中在 BBUpdater：PK hash 为 48 字节，比较对象是 48 字节全零；MSM HW ID 读 24 字节。
- 我们的 MPSS 由 `annibale_modem.c` 在 iOS 之前启动，QMI 服务已在 QRTR 上。桥接层的分工是：板级上电、复位、BHI 推送和 Sahara 固件传输由内核直接答复「已完成」；QMUX 上的 QMI 请求逐条转发到 QRTR；CTL 由桥接层自己应答；Apple 私有服务（`0xe1`～`0xea`）由桥接层实现或答复不支持。
- iOS 按设备树里有没有名为 `baseband` 的节点判断本机是否带基带：MobileGestalt 的 `HasBaseband`、CommCenter 的基带模式和 launchd 对 CommCenter 两份任务的选择都看这个节点。节点必须在 1 号进程启动前存在，见第 2.6 节。
- 第一部分代码已接入构建并上机两轮：第二轮 CommCenter 已按 `baseband` 节点走蜂窝版并开始启动基带，但 ABM 在找固件目录时失败（`Baseband Firmware Path Not Found`），没有打开任何 PCIe 通道。固件目录的判据见第 2.7 节，修复是把 MAV25 固件目录放进启动卷。

## 2. iOS 26 侧契约

### 2.1 进程与任务

| 项 | 现状 | 来源 |
|---|---|---|
| CommCenter | 系统卷 `CoreTelephony.framework/Support/CommCenter`（35 MB，独立二进制），`_wireless` 身份运行；ABM 以库的形式在进程内 | `com.apple.CommCenter.plist`、`com.apple.CommCenter-noncellular.plist` |
| 任务变体 | 两份 plist 的 `Label` 都是 `com.apple.CommCenter`。蜂窝版要求设备树有 `baseband` 节点（`_LimitLoadToDeviceTree`），非蜂窝版要求没有（`_LimitLoadFromDeviceTree`）。两者程序与身份相同，蜂窝版多出 `com.apple.CellularPlanDaemon.xpc`、`com.apple.commcenter.carrierspace.xpc`、`com.apple.aps.CommCenter.webpush` 三个服务名。mkjobs 的 rest 路径两份都打包，保留这两个键，去掉 `KeepAlive` | 两份 plist；[mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py) 文件头注释 |
| abm-helper | `com.apple.abm.helper.wireless`，按需启动，mkjobs 的 rest 路径已生成 | `com.apple.abm-helper.plist` |
| 已有尝试 | `/product/baseband-chipset` 已是 `mav25`，非蜂窝版 CommCenter 曾因缺 `AppleIPAppender` 与 `AppleBasebandPCI` 每 15 秒崩溃重启，说明它已在走 ABM 启动 | [identity_v57.h](../../hackios-xnu-kernel/xnuloader/identity_v57.h)；mkjobs.py 文件头注释 |

### 2.2 IOKit 服务与方法号

`libIOABP` 的 `IOABPClass::start_nl` 用 `IOServiceMatching("AppleBasebandPCIInterface")` 加键 `ABPInterfaceProtocol = <通道名>` 匹配，`IOServiceOpen` 类型为 0。匹配字典里的这个键要由服务自己比较（`matchPropertyTable`），IOService 默认不比较未知键。

| 服务 | 方法（选择子：参数） | 来源（23G90 地址） |
|---|---|---|
| `AppleBasebandPCIInterface` | 0 open（1 标量）；1 close；2 write（同步：2 个标量加结构体输入；异步：地址、长度）；3 read（同步：结构体输出；异步：地址、长度）；4 sendImage（地址、长度，异步回 2 个参数）；5 readRegister（寄存器号，结构体输出）；6 abort、7 start（异步，方向）；8 timeSync（3）；9 mapMemory（3）；10 unmapMemory；11、12 时间事件 | `libIOABP` 各 `IOConnectCall*` 调用点，如 readAsync `0x2a2f9f7bc`、write `0x2a2fa1ca8` |
| `AppleBasebandPCIControl` | 0 open（1）；1 close；2 readLogs（异步，3）；3 loggerTune（4）；另读属性 `bootstage`、`logSnapshotBufferSize` | `IOABPControlClass`，属性名 CFString `0x2b2acfe98`、`0x2b2acfeb8` |
| `AppleBaseband` | 标量调用：0 reset、1 power、2 mux、3 get reset、6 powercycle、8 VBUS、11 PMU EXTON、15 自报名称（64 字节结构体输入）、18 reset request、19 coredump GPIO、20 PMU trace、22/23 manager state、26/27 baseband state、28/29 property、32 清频点表、35 SPMI reset、42 coredump ready、43 SPMI 崩溃、49/50 CPMS 预算；31 为 0x30 字节结构体的调试命令 | `_TelephonyBasebandControllerCallMethod` `0x2a382e9a0` 的调用点 |
| `AppleBasebandPCIPDPManagerBase` 系列、`AppleIPAppender` | PDP 监听匹配基类，`ApplePDPHelper` 按叶子类 `AppleBasebandPCIMAVPDPManager` 选变体；`AppleIPAppender` 由数据面打开 | `libPCITransport`、`ApplePDPHelper` 字符串 |
| `AppleBasebandPCITraceBackendRaw` | iOS 26 新增的跟踪后端（`IOABPTraceClass`），给 BasebandTraceHelper 用 | `libIOABP` 字符串 |

### 2.3 通道

`libPCITransport` 的通道表（`0x2ae7119c8`）：`0 pbl`、`1 sahara`、`2 diag`、`3 refs`、`4 qmux1`、`5 qmux2`、`6 rom`、`7 boot`、`8 ari`、`9 trace`、`10 at`、`11 dpl`、`12 mediactl`、`13 vcom`、`14 gnss`、`15 qdss`、`17 virtual_timesync`、`20 boot_logger`。每次 write 是一帧，read 返回一帧。

### 2.4 BBUpdater 启动

`BBUEUR25Loader`（虚表 `0x28237c568`）的读芯片信息流程（`0x20e0af9ec`）：

1. readRegister(4) 读 0x60 字节 OEM PK hash，与对象 +0x45 处 48 字节比较；构造函数（`0x20e12b348`）把这 48 字节清零。相等时记 `Detect as unfused BB`，未熔丝的基带允许加载未个性化镜像（`Attempting to load an unpersonalized image on a fused radio` 只对熔丝的报错）。
2. readRegister(3) 读 0x18 字节 MSM HW ID，readRegister(0) 读 4 字节序列号，然后记一行 `CHIPID=0x%x SNUM=0x%s, PKHASH=0x%s CERTID=0x%x`。
3. `Mav25.Release.bbfw`（系统卷 `/usr/standalone/update/`）的 Info.plist 写明芯片 ID `0x001F30E1`，包内是标准高通 SDX 镜像（`xbl_sc.elf`、`tz.mbn`、`qdsp6sw.mbn` 等）。

参考实现在 iOS 17 上的流程：pbl 上 sendImage 推 SBL，随后打开 sahara 等待设备端 HELLO，设备端按需请求镜像，最后 DONE。MAV25 的 Sahara 镜像编号与 BBUpdater 的固件路径查找本轮没有查清，见第 9 节。

### 2.5 QMUX 与 CTL

- 帧格式为标准 QMUX：I/F 类型 1，16 位长度，控制标志（主机 0x00，基带 0x80），服务号，客户端号，其后是 SDU。非 CTL 服务的 SDU 头与 QRTR 上的 QMI 头相同，转发时去掉或加上 6 字节即可。
- `libQMIParserDynamic` 认识的 CTL 消息：GetClientId、ReleaseClientId、RevokeClientId（指示）、SetDataFormat、Sync、SetPowerSaveMode、ConfigPowerSaveMode(Ext)。GetVersionInfo 不在其中。
- 私有服务号（同一库的服务名表，`0x2a3669e40` 起的字符串到编号映射）：AUDIO `0xe1`、BSP `0xe2`、CIQ `0xe3`、AWD `0xe4`、VINYL `0xe5`、MAVIMS `0xe6`、ELQM `0xe7`、P2P `0xe8`、APPS `0xe9`、`0xea`。标准服务中 ABM 还会用 COEX `0x22`、DSD `0x2a`、MFSE `0x2c`、PDC `0x24`、MS `0x52`、WDA `0x1a`、SSCTL `0x2b`、DFS `0x30`。

### 2.6 设备树 `baseband` 节点

三处读取都只看节点名，不看属性：

| 读取方 | 方式 | 时刻与缓存 | 来源（23G90） |
|---|---|---|---|
| MobileGestalt `HasBaseband` | `IORegistryCreateIterator` 递归遍历 IODeviceTree 平面，用 `IORegistryEntryGetName` 与 `baseband` 精确比较 | 首次查询时计算，答案可能进入缓存文件 `com.apple.MobileGestalt.plist`；init 每次开机在 `mount_writable()` 中删除该文件，早于启动 launchd | `libMobileGestalt` `0x1b22b2ffc`，`-[MGIOKitHelper deviceTreeNodeIsPresent:withExactName:withNodeClass:]` `0x1b22b34a8`；[init_mount.inc](../../hackios-xnu-userland/userland/src/boot/init_mount.inc) |
| libTelephonyUtil | 先读 `HasBaseband`；为假且不是 iPad、Watch 时记 `Detected an unsupported non-baseband device`，CommCenter 的 BasebandModeManager 进入 `kNoBaseband`，不打开 PCIe 服务 | CommCenter 启动时 | `0x1aaf130c4` |
| launchd | 加载任务时对 `_LimitLoadToDeviceTree`／`_LimitLoadFromDeviceTree` 中的每个名字发 `io_device_tree_entry_exists_with_name`（IOKit MIG 2887）；内核侧 `is_io_device_tree_entry_exists_with_name` 用 `IODTFindMatchingEntries` 递归按名字匹配 | 只在加载任务时查询。launchd 不链接 IOKit，没有设备树变化通知，被过滤的任务本次开机不再加载 | `/sbin/launchd` 过滤函数 `0x1000036f4`（设备树判断在 `0x100003c9c`），查询函数 `0x100045310` |

结论：节点必须在 1 号进程（init，随后 exec launchd）启动前存在；之后再建，launchd 已按「无节点」选定非蜂窝版，本次开机不会改选。

### 2.7 基带固件目录

ABM 启动基带前先检查固件目录是否存在，目录不存在时以 `modem boot up failure [Baseband Firmware Path Not Found]` 结束启动，不进入 BBUpdater。路径由下表各环节拼成，本机结果为 `/private/preboot/616E6E6962616C65`（后接 80 个 `0`）`/usr/local/standalone/firmware/Baseband/Mav25`。

| 环节 | 行为 | 来源（23G90） |
|---|---|---|
| 检查 | `BootControllerLegacy::prepare` 对 `capabilities::radio::personalizedFirmwarePath()` 调 `stat`，失败时报上述原因；通过后 `bootModem` 经 `BBUpdaterExtreme` 启动基带 | `libBasebandManager` `0x2a25dd5b4`、`0x2a25dd710` |
| 拼路径 | `lookupPathForPersonalizedData(厂商不为 3、4 时取 1)`，厂商为 3 或 4 时再加 `/Baseband`，最后加 `firmwarePathSuffix()` | `libTelephonyCapabilities` `0x1cde36d20` |
| 型号 | `TelephonyRadiosGetRadio()` 按硬件型号查表，V57 得射频 18、厂商 1；射频 18 的后缀是 `/Mav25` | `libTelephonyUtil` `0x1aaf0d3a0`（V57 分支 `0x1aaf10de8`）、`libTelephonyCapabilities` `0x1cde35894` |
| 数据类型 1 | `/usr/local/standalone/firmware/Baseband`，挂在个性化根目录下 | `MSUDataAccessor` 表 `0x278fca068` |
| 个性化根目录 | `/private/preboot/` 加 `/chosen/asmb/lp-nsih` 或 `/chosen/boot-manifest-hash` 的逐字节 `%02X`；没有 `/mnt1` 时用基类，基类的 Preboot 挂载点写死为 `/private/preboot` | `MSUDataAccessor` `0x234a04154`、`0x234a047f4`、`0x234a04cd8` |

- 本机 `/chosen/boot-manifest-hash` 由 loader 写入，是 `annibale` 后补零到 48 字节（`xnuloader/loader_05_layout_run_kernel.inc`）。
- 从 iOS 卷启动时，init 把内存里的启动卷移到 `/private/preboot`（`init_mount.inc` 的 `kern.annibale_switch_root`），所以目录要放进启动卷镜像。
- iPhone 上这个目录由恢复流程从 `Mav25.Release.bbfw` 解出（`BBUEUR25UpdateSource::saveImages`）。BBUpdater 引导前要求 23 个镜像全部就位（见下一条），合计约 204 MB，放不进常驻内存的启动卷。
- 镜像检查：`bootupInternal`（`libBBUpdaterDynamic` `0x20e037410`）先问 `BBUEUR25UpdateSource`（`0x20e067068`）各镜像是否已加载，缺任何一个就以 `Miss images for bootupInternal` 失败；此时引导阶段还没开始，结束阶段时触发 `Assertion failure ( fPhases.size() )`，ABM 收到的是这条断言。镜像由 `0x20e069adc` 从目录逐个 `fopen`（跟随符号链接，`0x20e07f0a8`）。EFS 镜像与 `mdmddr.mbn` 缺失时由 BBUpdater 自己生成。
- 存放：`mkbbfw.py` 在启动卷目录里放 `Info.plist`、`Options.plist` 两个文件和 23 个指向 `/private/var/annibale/baseband/Mav25/` 的符号链接（约 4 KiB），镜像本体放在数据卷上。ABM 的目录检查用 `stat`，BBUpdater 用 `fopen`，都跟随链接。数据卷上的镜像由 init 在启动 launchd 前从系统卷的同一个 zip 解出，新装和升级的数据卷都不需要另外写入，见第 7.7 节。
- 日志里的 `Creating models with personality kMav20` 是信号强度模型按厂商 1 选的族名（`capabilities::ct::getSignalStrengthPersonalityForVendor`），与射频型号 MAV25 不矛盾。

## 3. 桥接设计

### 3.1 直接报告完成的部分

| 步骤 | 处理 | 理由 |
|---|---|---|
| 上电、复位、mux、VBUS、coredump GPIO | 记录并返回成功，读回线报告「已上电、未复位」 | MPSS 由 `annibale_modem.c` 管理，没有对应的板级线 |
| manager／baseband state、property、CPMS 预算 | 保存并原样读回 | 这些值由 ABM 自己写入再读回 |
| BHI 寄存器 | PK hash 全零（未熔丝），MSM HW ID 第二个字写芯片 ID，序列号用固定常量 | 让 BBUpdater 走未熔丝路径；不向用户态泄露本机标识 |
| sendImage | 接收并丢弃 | 基带已经运行自己的固件 |
| Sahara | 第二轮日志之后实现设备端：请求镜像、丢弃数据、报告完成 | 镜像编号待第二轮日志确认 |
| SPMI、PMU trace、调试命令、timeSync、mapMemory | 返回不支持并记日志 | 没有对应硬件 |

### 3.2 转发到 QRTR 的部分

- 每个 QMUX 客户端占一个本地 QRTR 端口；QMI 服务按 (node, port) 区分客户端。
- GetClientId 时查询服务所在的 (node, port) 并记入客户端；之后该客户端的请求原样发往这个地址，回包与指示按端口找回客户端，加 QMUX 头后进入对应通道的队列。
- ReleaseClientId 或 Sync 释放客户端，worker 线程关闭端口，路由发出 DEL_CLIENT，服务端随之清理该客户端状态。
- 服务消失（DEL_SERVER、BYE）时向其客户端发 RevokeClientId 指示；MPSS 重启时两条通道各发一条 CTL Sync 指示。

### 3.3 线程与队列

- 用户线程（ABM）只拷贝数据并入队：答复进通道帧队列（每通道 1024 帧），发往基带的请求进发送队列（128 条）。
- `annibale_modem.c` 的 worker 线程拥有 QRTR：每个周期调用 `annibale_bb_poll()` 打开或关闭端口并发送；GLINK 暂无接收 intent 时请求留在队首，下个周期重发，最多 40 个周期。
- 异步读由 thread call 完成，同步读最长等待 30 秒。
- 日志只记 QMI 头字段（服务、类型、消息号、事务号、长度、错误码），不记 TLV 内容。

### 3.4 设备树节点

- 属性取自 V57AP 设备树（23G90）`/baseband` 中不引用其他节点的五项：`name`、`device_type`（均为 `baseband`）、`compatible`（`baseband,n41`）、`class`（3）、`imeisv`（10）。GPIO、SPMI、中断与 phandle 相关属性不带，`supports-cpms-via-spmi` 也不带，因为这颗基带没有 SPMI 通路。
- 建法与 `IODeviceTreeAlloc` 一致：`IOService` 对象，属性为 OSData，`setName` 取 `name` 的值，`attachToParent(设备树根, gIODTPlane)` 后释放本地引用，由注册表持有。`IORegistryEntryFromPath("IODeviceTree:/baseband")`、MobileGestalt 的遍历和 launchd 的查询都按 IOName 比较，三者都能找到它。
- 时机：`annibale_modem_init()` 在 `modem≠0` 且 `bb=1` 时同步调用 `annibale_bb_start()`。调用链 `bsd_init` → `annibale_audio_init` → `annibale_battery_init` → `annibale_modem_init` 位于 `devfs_kernel_mount` 之后、`bsd_utaskbootstrap()` 创建 1 号进程之前，所以节点和服务都早于 launchd 与 CommCenter。
- 节点在 22 个服务全部发布后才建；服务不全时不建，日志记 `services missing; no device tree node /baseband`，CommCenter 保持非蜂窝版。
- 不带 `bb=1` 时内核不建节点、不发布服务，launchd 过滤掉蜂窝版，非蜂窝版照旧运行，IOKit 与设备树都与接入基带桥之前相同。

## 4. 里程碑

| 里程碑 | 内容 | 内核改动 | 用户态改动 | 工作量与轮次 | 风险 |
|---|---|---|---|---|---|
| M1a | ABM 走完启动：服务发布、BHI、sendImage、Sahara 完成，QMUX 客户端建立 | 本次新增文件；`annibale_qrtr.c` 加端口与查询接口；`annibale_modem.c` 接入；`/baseband` 设备树节点；Sahara 设备端（约 300 行） | mkjobs 打包两份 CommCenter 任务 | 2～3 轮 | ⚠️ 固件路径与 Sahara 镜像编号未知 |
| M1b | 无卡时报告无卡；插卡后读到 ICCID、IMSI 与运营商；状态栏信号来自 NAS | BSP 私有消息：激活注册与指示、运营商包文件确认（PRI/GRI 收下丢弃，按 2026-11-15 决策）、芯片信息、SetConfig；UIM 激活标识 TLV（约 400 行） | 停用 `inject_cellular.inc` 的方法交换与可写 sysctl | 2～3 轮，需插卡 | ⚠️ iOS 26 的 BSP 消息号未复核 |
| M2 | 短信、通话信令 | WMS、VOICE 透传无需新代码；IMS 相关私有服务（MAVIMS）按日志补 | 无 | 短信 1～2 轮；通话音频另立项 | ❌ 通话音频走 ADSP 语音图，与 BasebandVoice 驱动的对接尚未分析 |
| M3 | 移动数据拿到 IP | `pdp_ip0..3` 网络接口、`AppleIPAppender` 方法实现、WDS/QOS 数据端口绑定的端点改写、复用 [annibale_ipa.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa.c) 的 IPA v5.5 数据通路（约 1500 行） | 无 | 5 轮以上，需有流量的卡 | ⚠️ IPA GSI 收发尚未在内核验证 |

插卡时间点：M1a 通过、QMUX 客户端稳定建立并报告「无卡」之后（预计第 3 轮）。M3 需要开通数据业务的卡。

## 5. 已实现部分

| 文件 | 内容 | 行数 |
|---|---|---|
| [annibale_bb_qmux.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_qmux.h) | QMUX 帧校验与拆装、CTL 应答、客户端号分配（每通道每服务 1～254 轮转）、释放与撤销、重启 Sync、私有服务答复构造；不依赖内核头文件 | 516 |
| [annibale_bb_board.h](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_board.h) | 通道表、三类服务的选择子、BHI 寄存器答复、`AppleBaseband` 板级状态、`/baseband` 节点属性表、选择子 15 与不支持选择子的位图 | 286 |
| [AnnibaleBaseband.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp) | 帧队列、发送队列、QRTR 端口管理、异步完成、`annibale_bb_poll/pending/modem_reset/report` | 637 |
| [AnnibaleBasebandClients.inc](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandClients.inc) | 18 个通道服务与 user client、Control、AppleBaseband、PDP 管理器类链、`AppleIPAppender`（方法全部返回不支持并记录调用形状）、`annibale_bb_start()`（启动参数 `bb=1` 才发布）、`/baseband` 设备树节点 | 589 |
| [test-annibale-bb-bridge.py](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-bridge.py) | 宿主测试，C11 与 C++17 各编一次，开 ASan/UBSan；另查节点属性与创建位置 | 327 |
| [mkbbfw.py](../../hackios-xnu-userland/userland/mkbbfw.py)、[test_mkbbfw.py](../../hackios-xnu-userland/userland/test_mkbbfw.py) | 从系统卷的 `Mav25.Release.bbfw` 取文件，放到启动卷的 `<boot-manifest-hash>/usr/local/standalone/firmware/Baseband/Mav25`；测试检查目录名与 loader 的哈希一致、默认文件、`all` 与芯片 ID 校验 | 72 |
| [bbfw_extract.c](../../hackios-xnu-userland/userland/src/boot/bbfw_extract.c)、[test_bbfw_extract.py](../../hackios-xnu-userland/userland/test_bbfw_extract.py) | init 每次开机在 launchd 之前运行，把数据卷缺失或大小不符的镜像从 `Mav25.Release.bbfw` 解出；测试在宿主编译同一份源码，检查只补写缺失项、CRC-32 不符时不留文件，以及 init 与 `mkbbfw.py` 的路径一致 | 334 |
| [mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py)、[test_mkjobs.py](../../hackios-xnu-userland/userland/test_mkjobs.py) | rest 路径打包两份 CommCenter 任务；测试检查两份都在、各自保留设备树条件、`OSLOG` 按文件名生效 | — |

验证：

- ✅ 宿主测试成功：分配、转发、回包校验、畸形帧丢弃、释放与端口关闭顺序、Sync 范围、SetDataFormat 回显、撤销与重启、64 个客户端上限、缓冲不足不截断；BHI 答复与板级状态；`/baseband` 属性字节；`annibale_bb_start()` 只在 `annibale_modem_init()` 中、`modem=0` 返回之后与工作线程启动之前调用，节点在全部服务发布之后创建。
- ✅ 用内核构建记录中的编译参数对 `AnnibaleBaseband.cpp` 与 `annibale_modem.c` 做 `-fsyntax-only`，无错误，本轮改动没有新增警告。
- 🔍 本轮改动后内核与用户态都未重新构建，未上机。

## 6. 接入状态

- ✅ 已接入：构建清单 `30-iokit%conf%files.patch`；`annibale_qrtr.c` 的 96 个端口与 `annibale_qrtr_server_find()`；`annibale_modem.c` 的 `annibale_bb_poll/pending/report/modem_reset` 调用；`bb=1` 时内核自己的 QMI 客户端只保留 LOC（[annibale_modem_poll.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_poll.inc)）。
- ✅ `annibale_bb_start()` 的调用点在 `annibale_modem_init()`，`bsd_init` 线程上同步执行。第一轮载荷中它在 modem 工作线程里，与 `bsd_init` 并行，没有早于 1 号进程的保证。
- ✅ mkjobs 不再跳过 `com.apple.CommCenter.plist`。
- ✅ 启动卷构建已在 `build.sh` 两处 `FLASHBOOT` 段调用 `mkbbfw.py`。
- ✅ 数据卷的 `/private/var/annibale/baseband/Mav25/` 由 init 在启动 launchd 前补齐（`bbfw_extract`，第 7.7 节）。

## 7. 真机验证

### 7.1 第一轮结果

轮次 `kernel-12377-s1e-s1e`（`modem=3 bb=1`）：内核记 `annibale-bb: 22 of 22 services published`，之后一直是 `0 clients`；CommCenter 记 `Detected an unsupported non-baseband device`，进入 `kNoBaseband`。原因见第 2.6 节。记录见[交接 §3.6](../progress/2026-11-29-handoff.md#36-基带p13)。

### 7.2 第二轮结果

轮次 `kernel-12377-s2d-s2d`（`modem=3 bb=1`，`OSLOG=com.apple.CommCenter`）：

- ✅ `22 of 22 services published` 与 `device tree node /baseband made` 都在 1 号进程之前；CommCenter 由蜂窝版任务启动，状态栏显示「无服务」。
- ❌ ABM 进入 `kInit` 后等待基带启动，随即以 `modem boot up failure [Baseband Firmware Path Not Found]` 失败，`basebandProvisionedState` 变为 `kUnavailable`。原因见第 2.7 节。
- ⚠️ `AppleBaseband selector 15 (0 in, 0 out) -> 0xe00002c7`：选择子 15 是客户端自报名称，失败只记日志；报告为 `board calls 16 (9 unsupported, last 15)`，日志窗口里只看到 15，其余未支持的选择子要靠本轮新增的位图确认。
- 没有任何通道打开（无 `opened`、`pbl`、`sahara`）。

### 7.3 第三轮结果

轮次 `kernel-12377-s2d-s2e`（启动卷放入 3 个文件）：`Firmware Path Not Found` 消失；BBUpdater 在打开任何通道前失败，报 `Assertion failure ( fPhases.size() ) kBBUReturnBadArgument@BBUConsoleFeedback.cpp:93`，实际原因是镜像不全（第 2.7 节）。ABM 约每 10 秒重试一次，日志窗口里看到第 13 次。ABM 的上限是 15 次（`BootModule` 构造时写入，`handleBootFailed_sync` 超过后记 `Baseband is declared dead; no more boot attempts` 并停止）。

### 7.4 第四轮方案

- 载荷：内核按当前工作树重建（含选择子 15 与位图）；启动卷用新的 `mkbbfw.py` 重建；数据卷写入 23 个镜像；启动参数 `modem=3 bb=1`，`OSLOG=com.apple.CommCenter`。
- 可选：在 ABM 偏好域 `com.apple.AppleBasebandManager` 写 `boot::debugArguments` 为 `-l 0xffffffff -v 6 -B oslog`，放宽 BBUpdater 的日志级别（`parseDebugArgs` 在发布版接受 `-B`、`-l`、`-v`、`-x`）。`-l`、`-v` 只控制 BBUpdater 自己的行，这些行写标准输出或已注册的全局接收端；`-B oslog` 只把调制解调器的引导日志转到 os_log。

| 顺序 | 期望 | 判读 |
|---|---|---|
| 1 | 不再出现 `fPhases.size()` 与 `Miss images` | 镜像齐全 |
| 2 | `AppleBaseband client "CommCenter: TelephonyBaseband"` | 选择子 15 已接受 |
| 3 | `annibale-bb: pbl opened`，随后 `register 4/3/0 read`、`pbl sendImage 1060952 bytes` | BBUpdater 开始引导 |
| 4 | `sahara opened` 与 `sahara write`；报告行 `selectors 0x…` | 下一步实现 Sahara 设备端 |

- 通过标准：第 1～3 项出现，内核无 panic。
- 中止条件同前。插卡仍在 Sahara 设备端完成、QMUX 客户端建立之后。
- 开发期间 `bb=1` 只用于测试轮：基带桥不能完成引导时，ABM 按原生策略重试 15 次后宣告基带失效并停止，期间会弹出蜂窝诊断通知；发布与日常参数保持 `bb=0`，此时没有 `baseband` 节点，CommCenter 走非蜂窝版，不会尝试引导。

### 7.5 第四轮结果

轮次 `kernel-12377-s2h-s2h`：23 个镜像已写入数据卷，重启 CommCenter 后出现 `AppleBaseband client "CommCenter: TelephonyBaseband"`，引导仍以 `fPhases.size()` 断言失败，15 次后 `Baseband is declared dead; no more boot attempts`，没有 `pbl opened`。

静态核对结果：

- BBUpdater 在 CommCenter 进程内运行：`BootControllerLegacy::bootModem` 依次调用 `BBUpdaterExtremeCreate`、`BBUpdaterSetOptions`、`BBUpdaterExecCommand("performBootup")`；abm-helper 不链接 BBUpdater。
- 本机沙盒是内核的替代策略（minisandbox），本轮日志没有针对该路径的拒绝记录。
- 镜像目录取 `personalizedFirmwarePath()`（`0x20e032d14`，并记 `Baseband fw path that is used`）；存在检查是 `ctu::fs::file_exists`，即 `stat`；打开用 `fopen`。两者都跟随符号链接，没有 `realpath`、`O_NOFOLLOW` 或前缀校验。
- 同一条断言既可能来自镜像不全，也可能来自更新源创建失败（`Fail to get update source for bootup`）。两者在 ABM 日志里无法区分，需要 BBUpdater 自己的日志。

### 7.6 第五轮方案

- 启动卷：`mkbbfw.py` 现在把包内除两份 plist 外的全部 25 个文件做成链接（按恢复流程的目录内容，新增 `restorexbl_sc.elf`、`pt.mbn`）；数据卷补推这两个文件到 `/private/var/annibale/baseband/Mav25/`。
- BBUpdater 日志：ABM 以 CurrentUser 加 CurrentHost 读取偏好（libBasebandManager `0x2a25dd710`），实际路径是 `/private/var/wireless/Library/Preferences/ByHost/com.apple.AppleBasebandManager..plist`（iOS 主机标识为空，故两个点），放在 `Preferences/` 下不会被读。`build.sh` 调 `mkbbfw.py --prefs root/etc` 生成文件，`var.skel.extra` 由 init 以 25:25、600 拷贝到上述路径，只在目标不存在时拷贝。BBUpdater 的行要靠 `libannibale-oslog.dylib` 在 CommCenter 里注册 `BBUpdaterRegisterGlobalLogSink` 才能进内核日志，OSLOG 须写可执行文件名 `CommCenter`。
- 判读：控制台出现 `Baseband fw path that is used:`、`File not present:`、`Loaded …` 或 `… image missing` 行，据此确定缺失的文件或失败的步骤；通过标准仍是 `pbl opened` 与 `register 4/3/0 read`。

### 7.7 开机时解出镜像（Issue #10）

发布版安装流程不写数据卷上的镜像，用户的数据卷没有 `/private/var/annibale/baseband/Mav25/`。BBUpdater 因此以 `Miss images for bootupInternal` 失败，「关于本机」的调制解调器固件为空，`annibale-bb` 报告 `images 0`、`ctl accepted 0`。2026-12-10 在 v0.2.8 上把数据卷的 `Mav25` 改名后复现。

修复改由 init 补齐镜像，新装与升级的用户都不需要额外步骤：

- 时机：init 在 `test_dynamic` 之后、执行 launchd 之前运行 `/annibale/bin/bbfw_extract`，参数是系统卷的 `/usr/standalone/update/Mav25.Release.bbfw` 和 `/private/var/annibale/baseband/Mav25`。只在 iOS 卷作根且数据卷为 APFS 时运行，因为只有这种启动卷里有指向数据卷的链接。
- 实现：init 是不链接 libSystem 的静态程序（libmini），没有 zlib；zip 的 27 个条目中只有空的 `Options.plist` 不压缩，其余都是 deflate。`bbfw_extract` 是动态程序，用共享缓存的 `libz.1.dylib` 解压。
- 判据：镜像名是普通文件且大小等于 zip 中央目录记录的解压大小，即视为就位。镜像齐全时每次开机只做 25 次 `lstat`。
- 写入：缺失或大小不符的镜像先写入同目录的 `.名字.partial`，与 zip 记录的大小和 CRC-32 比对，`F_FULLFSYNC` 后再改名。断电最多留下一个 `.partial`，下次开机覆盖重写；正式文件名下不会出现残缺镜像。
- 空间：数据卷可用空间小于缺失镜像总大小加 256 MiB 时不写入，init 的检查项记为失败，下次开机重试。256 MiB 余量是本次选定的值。
- 属主与权限：文件 0644、目录 0755，属主 root，与此前 `push-tree.py` 写入的结果相同。
- UFS：`darwin_var` 的写入只受分区边界限制（`annibale_ufs_rw.inc` 的 `ufs_write_allowed`），没有单次写入量的限制。

真机结果（内核 `12377-island1`，loader v0.2.8，启动参数 `modem=3 bb=1`）：

| 轮次 | 开机前的数据卷 | init 输出 | 基带 |
|---|---|---|---|
| `mav25init1` | `Mav25` 改名为 `Mav25.hidden` | 25 个镜像全部写入，206,355,055 字节，用时 3069 ms | `pbl opened`、`AMSS entered`，`images 1`、`ctl accepted 2` |
| `mav25init2` | 第一轮解出的目录 | 25 个已就位，未写入，用时 4 ms；文件清单与时间戳同第一轮 | `pbl opened`、`AMSS entered`，`images 1`、`ctl accepted 2`，留机后读到 `nas_reg=1` |

- 第一轮解出的 25 个文件与 `Mav25.hidden` 的文件名、大小逐项相同，`qdsp6sw.mbn` 和 `bbcfg.mbn` 两边的 FNV-1a 哈希一致，目录里没有遗留的 `.partial`。
- 「关于本机」的调制解调器固件显示 `MPSS.DE.7.0.c5-00042-PAKALA_GEN_PACK-1.119719.40`，运营商一栏为「中国移动 70.0」。
- 首次开机在 launchd 之前多用约 3 s，之后每次开机的检查用时 4 ms。
- 宿主测试 [test_bbfw_extract.py](../../hackios-xnu-userland/userland/test_bbfw_extract.py) 编译同一份源码，覆盖首次写入、重复运行不写、只补缺失与被截短的镜像、CRC-32 不符时不留文件，以及 init 与 `mkbbfw.py` 的路径一致。

## 8. 与参考实现的关系

方案借鉴 UniXNU/QcomBaseband：IOKit 服务划分、每客户端一个 QRTR 端口、Sahara 设备端、未熔丝 BHI 答复、BSP 私有消息与运营商包确认。代码独立编写，未合入。iOS 26 与参考目标的已核对差异：

- 通道表、Interface 与 Control 的方法号相同。
- `AppleBaseband` 新增 31（调试命令）、43、49、50。
- 新增 `AppleBasebandPCITraceBackendRaw`。
- MAV25 的 PK hash 为 48 字节全零比较，MSM HW ID 为 24 字节。

## 9. 未确认事项

1. 🔍 BBUpdater 引导时实际读取固件目录里的哪些文件。ABM 的目录判据已查清（第 2.7 节），目录内容按 iPhone 恢复流程应是整包解开的镜像；本机默认只放三个文件，第三轮的 abm 日志会给出是否缺文件。
2. 🔍 MAV25 Sahara 设备端应请求的镜像编号。BBUpdater 记录 `request image ID %u` 与 `item not found in item list`，第二轮后确定。
3. 🔍 MSM HW ID 中芯片 ID 的字位置（目前按 Mav16 的第二个字）。
4. 🔍 iOS 26 BSP 私有消息号（激活注册、文件传输、芯片信息、SetConfig）与 TLV，CommCenter 里有 `bsp::tlv::*` 类型，需按日志逐条确认。
5. 🔍 user client 类名是否受沙盒 `iokit-user-client-class` 规则约束。本机的 MAC 策略（[kern_minimac.c](../../hackios-xnu-kernel/xnu/files/bsd/kern/kern_minimac.c)）没有 IOKit 打开检查，类名沿用参考实现；与原生沙盒对齐时需要复核。
6. ⚠️ `AppleBaseband` 的 get reset（3）在复位流程中被轮询，当前恒报未复位；若 ABM 等待先拉低再释放，需按日志调整。
7. 🔍 `libMobileGestalt` 里还有旧缓存路径 `/var/mobile/Library/Caches/com.apple.MobileGestalt.plist`，init 只删除系统组容器里的缓存文件。旧路径是否仍被读取未查；第二轮若 `HasBaseband` 仍为假，先在设备上看该文件是否存在。
