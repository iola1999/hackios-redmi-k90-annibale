# K90 有线充电、快充与电池管理详细设计（2026-12-20）

跟进：`P8`（[外设待办](../backlog/platform.md)）。适用版本：XNU 12377（`k90-port`）+ 原版 iOS 26.6.2（`23G90`，iPhone18,3／V57AP）。文档性质：静态分析与可执行设计，未改动内核、用户态或设备。

硬件图谱 §8 的 I2C／SPI 总线表列出 SE5 的充电泵／电量计与 SE6 的无线充电 RX，具体型号以 DTS 为准；器件节点事实与[非苹果标准外设设计](2026-12-20-nonstandard-peripherals-design.md) 有交叉，本文聚焦充电策略、MCA 协议与 iOS 电源契约。

## 1. 目标与范围

本设计把 K90 的充电链路从当前的 buck 基础充电扩展到完整的 5V／9V／PPS 快充、热限流、连接器防烧、电池健康与 iOS 原生充电 UI，覆盖 `SC8585` 电荷泵、`BQ27Z561` 电量计、PMIH010X 充电器与 ADSP `charger_pd` 的 MCA 协议。

目标按优先级排列：

1. **G1 基础正确性**：插拔 1 秒内更新 iOS 电源状态，`ExternalConnected`、`IsCharging`、`FullyCharged`、`CurrentCapacity`、`MaxCapacity`、`AdapterDetails` 与真实硬件一致。
2. **G2 快充能力**：支持 PD 固定 9V、QC3/QC3+、PPS 与 `SC8585` 高压电荷泵，目标峰值 100W（20V／5A 输入；电池侧电流由 CP 比率、效率与热限流决定，Phase 0 用遥测确认，不预设固定值）。
3. **G3 安全与热**：按小米 JEITA、`mca_charger_thermal`、连接器防烧与 VBAT OVP 分级限流，任何保护都不被软件绕过。
4. **G4 电池健康**：向 iOS 发布真实设计容量、学习容量、循环次数、温度与 `BatteryData`／`ChargerData`，让「电池健康与充电」页面显示正确。
5. **G5 iOS 体验**：慢充提示、充电提示音／触感、充电时间估计与「充电暂停」状态沿用原版逻辑；80% 充电上限作为独立阶段处理。

非目标：

- 无线充电。当前 `annibale` 的 MCA 无线策略全部 disabled，硬件不支持无线充电；`HL7603` 节点保留但不在本设计范围内。
- 无线反向充电、USB OTG 主机模式与有线 CarPlay。它们依赖 `S8` 原生 USB 与 DWC3 归属，另行设计。
- 通过改写 `charger` 分区或伪造认证结果绕过小米充电器认证。

以下决策会影响架构和工作量，建议在进入编码前先确认：

| 决策 | 推荐方案 | 备选方案 | 影响 |
|---|---|---|---|
| 快充目标 | 先完成 G1／G3／G4，再按 Phase 2 接入 SC8585 与 PPS | 只做 buck 5V／9V，不做电荷泵 | 只做 buck 时峰值约 27W，100W 充电器无法发挥 |
| PD／PPS 归属 | 先做 Phase 0 实验确认 ADSP 固件是否自行协商高压；AP 只做限流与 CP 使能 | 在 AP 侧完整移植 `protocol_pd`／`protocol_qc` | 若 ADSP 已协商，AP 侧移植是重复工作；若未协商，必须移植 |
| 热限流来源 | 解析 `mca_charger_thermal` 与 `connector_antiburn` 表，按 DTS 执行 | 只保留 JEITA，连接器防烧后置 | 只保留 JEITA 时连接器与板面温度不受控 |
| 80% 充电上限 | Phase 4 在确认 `powerd`／`BCDC` 原生契约后实现 | 暂不支持，保持 100% 满充 | 不确认契约时不做假开关，避免 UI 显示与行为不一致 |
| 充电器认证 | 依赖 ADSP `mca_strategy_pd_auth` 与只读 `charger` 分区 | AP 侧实现认证状态机 | AP 侧认证缺少协议资料，风险高 |
| 电池健康字段 | `DesignCapacity` 用设计容量，`NominalChargeCapacity` 用新电池标称容量，`AppleRawMaxCapacity` 用学习容量 | 维持当前 `NominalChargeCapacity = 学习容量` | 影响「最大容量」百分比的分母 |

## 2. 现状与证据

### 2.1 已实现

| 模块 | 当前实现 | 证据 |
|---|---|---|
| 电量计 | `BQ27Z561` 在 QUP1 SE5 的 GPIO52／GPIO53 上以 bit-bang I2C 读取 SOC、电压、电流、温度、剩余容量、满充容量、设计容量、循环次数 | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_battery.c:500` |
| 充电控制 | 通过 ADSP `pmic_glink`（owner `0x800a`）写 MCA `CHG_ENABLE`、`INPUT_CURR`、`ICHG`、`VTERM`、`ITERM`、`INPUT_SUSPEND` | `annibale_battery.c:717` |
| JEITA | 硬编码 CN 电池的 `mca_buckchg_jeita` 普通表，按电池温度选电流、浮充电压与终止电流 | `annibale_battery.c:564` |
| 输入限流 | 硬编码 `mca_strategy_buckchg_class` 的按充电器类型表，SDP 单独改为 2500／3000 mA | `annibale_battery.c:618` |
| 事件驱动 | ADSP 通知或 PMIH010X CHGR 状态变化时立即采样，插拔在 1 秒内更新 | `annibale_battery.c:1120` |
| iOS 电源 | `AnnibaleBattery` 继承 `IOPMPowerSource`，发布 `BatteryInstalled`、`ExternalConnected`、`IsCharging`、`FullyCharged`、容量、电压、电流、温度、`BatteryData`、`ChargerData`、`AdapterDetails` | `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBattery.cpp:192` |
| 实测 | Mac USB-A 口输入 2.29A（VBUS 4.6V，AICL 2300mA），电池 +1.6～1.9A；SDP 在小米 500mA 表下会边充边放，已改为 2500／3000mA | `docs/backlog/platform.md` P8 |

### 2.2 未实现或未闭环

| 缺口 | 当前状态 | 影响 |
|---|---|---|
| `SC8585` 电荷泵 | 设备树节点 `status="ok"`，内核未 probe、未使能、未读中断 | 无法进入高压电荷泵快充，100W 充电器只能按 buck 充电 |
| PD／PPS 电压请求 | 只读 `USB_REAL_TYPE` 与首个 PDO 电流，未请求 9V／17.6V，未发送 PPS | 高压协商不完整，快充功率受限 |
| PD 认证 | `mca_strategy_pd_auth` 节点 `status="ok"`，`charger` 分区未读取；AP 侧未实现 | 原装 100W 充电器可能只给默认 5V／9V |
| `mca_charger_thermal` | 15×10 表未解析，内核只用电池 JEITA | 连接器、板面与充电器 die 温度不参与限流 |
| 连接器防烧 | `connector_antiburn` 节点阈值完整，但 `conn_therm`／`conn_therm2` 依赖 P10 的 ADC 与热区 | 大电流下连接器温升不受控 |
| 旁路充电 | `smart_charge` 节点 `smart_bypass_support=1`，内核未实现 | 边玩边充时电池仍承受全部充电电流 |
| 80% 上限／优化充电 | iOS `PowerUIAgent` 与 `batteryintelligenced` 有相关字段，内核无充电上限接口 | 设置项无法真正限制充电 |
| 电池健康字段 | `BatteryData`／`ChargerData` 只有最小骨架，`NominalChargeCapacity` 语义待核 | 「最大容量」可能偏差或显示不完整 |
| 适配器详情 | `Watts` 由硬编码的 5V／2A 估算，PD／PPS 下不准确 | 慢充提示与充电时间估计可能错误 |
| 无线充电 | MCA 无线策略全部 disabled，`support_wireless=0`，`support-wls=0` | 本机没有无线充电，不纳入实现 |
| 反向充电 | `mca_strategy_wireless_revchg` disabled；OTG 路径依赖 `S8` | 不纳入本设计 |

## 3. 硬件与设备树事实

### 3.1 充电器拓扑

K90 的充电器由 PMIH010X 的 CHGR 块、ADSP `charger_pd` 固件与 AP 侧 MCA 协议共同组成。设备树把 `qcom,battery_charger` 标为 `disabled`，把 `mca,adsp_glink` 标为 `ok`，说明充电策略由小米 MCA 接管，ADSP 负责充电器固件与 MCA 传输。

| 项 | 值 | 证据 |
|---|---|---|
| PMIH010X | SPMI slave 7，`qcom,pmih010x@7` | 合并 DTS `qcom,pmih010x@7` |
| CHGR 块 | SPMI PPID `0x726`，`BATTERY_CHARGER_STATUS_1` 寄存器 `0x06`，状态位 `2:0` | `annibale_battery.c:60`、`smb5-reg.h:30` |
| pmic_glink | 通道 `PMIC_RTR_ADSP_APPS`，保护域 `msm/adsp/charger_pd` | 合并 DTS `qcom,pmic_glink` |
| MCA owner | `0x800a`（32778），请求类型 1，通知类型 2 | `annibale_battery.c:96` |
| `qcom,battery_charger` | `status="disabled"`，`qcom,wireless-fw-name="idt9418.bin"` | 合并 DTS `qcom,battery_charger` |
| `mca,adsp_glink` | `status="ok"` | 合并 DTS `mca,adsp_glink` |

### 3.2 SC8585 电荷泵

| 项 | 值 |
|---|---|
| 节点 | `sc8585_master@6e`，`compatible="sc8585_master"` |
| 总线 | QUP1 SE5 `i2c@a94000`，与 BQ27Z561 共用 SDA／SCL（GPIO52／GPIO53） |
| 地址 | `0x6e` |
| 中断 | `cp-int = <&tlmm 0x44 0>`，GPIO68 |
| NLPM | `cp-nlpm-gpio = <&tlmm 0x6e 0>`，GPIO110 |
| 电池 OVP（SC8585 硬件） | `bat-ovp-threshold = 0x128e`（4750mV），`bat-ovp-alarm-threshold = 0x122a`（4650mV） |
| 总线 OVP | `bus-ovp-threshold = <0x5208 0x2af8 0x1770>`（21000／11000／6000mV） |
| USB OVP | `usb-ovp-threshold = <0x5208 0x36b0 0x1964>`（21000／14000／6500mV） |
| 总线 OCP | `bus-ocp-threshold = <0x13ec 0x16da 0x1388>`（5100／5850／5000mA） |
| WPC OVP | `wpc-ovp-threshold = 0x5208`（21000mV） |
| 输出 OVP | `out-ovp-threshold = 0x1388`（5000mV） |
| PMID2 UVP／OVP | `0x64`（100mV）／`0x258`（600mV） |
| 反向快充 | `support_reverse_quick_charge` |

`mca_platform_cp` 节点为 `status="ok"`，`cp-dir-list="cp_master"`，`cp-num=1`；`mca_platform_loadsw`、`mca_platform_wireless` 均为 `disabled`。这确认 AP 侧 MCA 预期控制 1 路电荷泵。

DTS 的最高 bus OVP 为 21V，`mca_strategy_quick_charge` 又请求 17.6V；对 4.48V 单节电池，这对应 4:1 工作模式。SC8585 的比率档位（4:1／2:1）与 K90 实际使用哪一档，要在 Phase 0 从驱动或寄存器确认；在确认前，设计和验收不依赖固定比率。

### 3.3 BQ27Z561 电量计

| 项 | 值 |
|---|---|
| 节点 | `bq27z561_standlone@55`，`compatible="ti,bq27z561_master"` |
| 地址 | `0x55` |
| 总线 | QUP1 SE5 `i2c@a94000`，GPIO52（SDA）／GPIO53（SCL） |
| 设计容量 | `bq,charge-full-design = 0x1b80`（7040mAh，BQ 配置值）；`strategy_fg` 的 `charge-full-design = 0x1bbc`（7100mAh）是产品标称值，iOS `DesignCapacity` 采用 7100mAh |
| 备用 QBG | PMIC SPMI PPID `0x24c`，寄存器 `0xa0/0xa1` 电压、`0xa4/0xa5` 电流、`0xb0` SOC |
| 当前读取 | `0x2c` SOC、`0x08` 电压、`0x0c` 电流、`0x06` 温度、`0x10` 剩余容量、`0x12` 满充容量、`0x3c` 设计容量、`0x2a` 循环次数 |

### 3.4 `charger` 分区

在原厂 Android 备份中，`charger` 分区对应 UFS LUN 0 的 `/dev/block/sda22`，大小 1,048,576 字节。备份 `annibale-backup/20261022-2355/charger.img.gz` 解压后只有 9 个非零字节：

| 偏移 | 值 | 解释 |
|---|---|---|
| `0x00` | `25 07 24 20` | magic `0x20240725` |
| `0x04` | `02 00 00 00` | 版本 2 |
| `0x08` | `01` | 标志 1 |
| `0x0c` | `01` | 标志 2 |
| `0x1000` | `01` | 标志 3 |
| `0x1004` | `01` | 标志 4 |

按分区名与 MCA 认证流程，推测该分区保存充电认证／校准状态；实际用途待 Phase 0 只读比对确认。当前内容接近空白。实现只读访问，任何情况下不得写入；备份中已有完整镜像，可随时恢复。

### 3.5 连接器防烧

| 项 | 值 |
|---|---|
| 节点 | `connector_antiburn`，`compatible="xiaomi,connector_antiburn"` |
| 热区 | `thermal-zone-name="conn_therm"`，`thermal-zone-name2="conn_therm2"` |
| 双 NTC | `use_double_ntc=1` |
| 硬件防烧 | `support_hw_antiburn=1`，`support_soft_antiburn=1` |
| MOS 控制 | `mos-ctrl-gpio = <&pm8550_gpios 9 0>` |
| 触发温度 | `trigger_temp = 0x41`（65°C） |
| 恢复温度 | `recharge_temp = 0x37`（55°C） |
| 板面上限 | `max_thermal_board_temp = 0x32`（50°C） |
| 组合传感器板触发 | `comb_sensorboard_con_trigger_temp = 0x3c`（60°C） |
| 组合速率触发温度 | `comb_rate_conn_trigger_temp = 0x23`（35°C） |
| 最大温升速率 | `max_temp_increase_rate = 4`（4°C／采样） |
| 监控周期 | `monitor_interval = 1000`（1s） |

### 3.6 无线充电

SE6 `i2c@a98000` 上的 `hl7603@77` 是无线充电接收器节点，`vout_threshold=0xd7a`（3450mV），但以下 MCA 节点全部为 `disabled` 或支持位为 0：

| 节点／属性 | 值 |
|---|---|
| `mca_platform_wireless` | `status="disabled"` |
| `mca_strategy_quick_wireless_class` | `status="disabled"` |
| `mca_strategy_basic_wireless_class` | `status="disabled"` |
| `mca_strategy_wireless_revchg_class` | `status="disabled"` |
| `mca_business_charger` | `support-wls=0` |
| `mca_charger_thermal` | `support_wireless=0` |

结论：本机没有可用的无线充电链路，`HL7603` 只保留节点。文档不设计无线充电，避免把共享 FOD 表当成实际能力。

### 3.7 热区与 ADC

充电相关热区包括 `pmk8550_charger_therm0`、`charger_therm0`、`conn_therm`、`conn_therm2`、`pa_therm2`、`quiet_therm`。`pmk8550@0` 的 `vadc@9000` 与 `pm8550@1` 的 ADC 通道提供 NTC 读数，但项目尚未实现 `spmi-adc5-gen3` 驱动，`thermalmonitord` 也在用户态禁止列表。连接器防烧与 `mca_charger_thermal` 的完整实现依赖 P10 的热区输入。

## 4. iOS 26.6.2 原生契约

### 4.1 `IOPMPowerSource` 准入与状态

powerd 枚举所有 `IOPMPowerSource`，以 `BatteryInstalled`、`CurrentCapacity`、`MaxCapacity` 三项做准入；缺任一键时只跳过当次读取，后续 `BatteryStatusHasChanged` 到达会重新读取。`AnnibaleBattery` 当前已满足该准入。

关键键与语义：

| 键 | 类型 | powerd 用途 |
|---|---|---|
| `BatteryInstalled` | bool | 准入；必须为 true |
| `CurrentCapacity` | number | 准入；当前显示的百分比 |
| `MaxCapacity` | number | 准入；当前固定 100 |
| `ExternalConnected` | bool | 电源接入、`Show Charging UI`、`Play Charging Chime` |
| `AppleRawExternalConnected` | bool | `Show Charging UI` 的另一路 |
| `IsCharging` | bool | 充电状态、时间估计、锁屏「正在充电」 |
| `FullyCharged` | bool | 满充状态、`Is Charged` |
| `ExternalChargeCapable` | bool | 外部电源可充电 |
| `Voltage`、`Amperage`、`InstantAmperage` | number | 电压、电流、功率估计 |
| `Temperature` | number | 电池温度，0.01°C |
| `CycleCount` | number | 电池健康 |
| `DesignCapacity`、`NominalChargeCapacity`、`AppleRawMaxCapacity`、`AppleRawCurrentCapacity` | number | 电池健康与容量 |
| `BatteryData`、`ChargerData` | dict | `batteryintelligenced`、BatteryAlgorithms、电源日志 |
| `AdapterDetails` | dict | 适配器瓦数、类型、慢充判定 |

### 4.2 `AdapterDetails` 与慢充

`batteryintelligenced` 从 `IOPMPSAdapterDetails` 读取 `Watts`、`AdapterVoltage`、`AdapterCurrent`、`FamilyCode`、`IsWireless` 与可选的 `AdapterPowerTier`，据此计算估计瓦数并设置 `slowAdapterDetected`。当前 `AnnibaleBattery` 的 `Watts` 由 `usb_voltage_uv/1000 × usb_current_ua/1000` 估算，而 `usb_current_ua` 在 SDP 固定 500mA、其他 2000mA、USB 电压超过 8V 固定 3A，PD／PPS 下明显偏低。

本设计把适配器详情改为从真实 PD／PPS／QC 合同生成：

| 字段 | 来源 |
|---|---|
| `Watts`（`kIOPMPSAdapterDetailsWattsKey`） | `VBUS × IBUS` 的实测功率，或 `PDO` 的 `max_voltage × max_current` |
| `AdapterVoltage`（`kIOPMPSAdapterDetailsVoltage`） | `SUBPMIC_PROP_BUS_VOLT` 或当前 PDO 电压 |
| `AdapterCurrent`（`kIOPMPSAdapterDetailsAmperageKey`） | `SUBPMIC_PROP_BUS_CURR` 或当前 PDO 电流 |
| `FamilyCode`（`kIOPMPSAdapterDetailsFamilyKey`） | `XM_CHARGER_TYPE` 映射到 `kIOPSFamilyCode*` |
| `IsWireless` | 固定 `false`；本机无无线充电 |
| `AdapterPowerTier` | 仅在确认语义后发布；否则省略，让 `batteryintelligenced` 用瓦数计算 |

慢充验收以系统行为为准：5W 适配器应出现「慢充」提示，20W 以上不应误报，100W 原装充电器应显示高功率充电。

### 4.3 电池健康

`powerd` 的 `BatteryDataCollectionManager` 读取 `AppleRawMaxCapacity`、`MaxCapacity`、`MaxCapacityPercent`、`CycleCount`，并把结果写入 powerlog 的 battery health 状态。`batteryintelligenced` 读取 `BatteryData`、`ChargerData`、`LifetimeData`、`TimeAtHighSoc`、`VacVoltageLimit` 等字段做电池分析。

当前 `AnnibaleBattery::dicts()` 只填 `CycleCount`、`TotalOperatingTime=0`、`CycleCountLastQmax`、`TimeAtHighSoc` 四字节零、`VacVoltageLimit=4400`。本设计补充：

| 字段 | 值 |
|---|---|
| `DesignCapacity` | 电池设计容量，CN 7100mAh，GL 6210mAh |
| `NominalChargeCapacity` | 新电池标称容量；设计目标先与 `DesignCapacity` 一致，当前代码仍等于学习满充容量，Phase 1 修改 |
| `AppleRawMaxCapacity` | 电量计学习到的满充容量 |
| `AppleRawCurrentCapacity` | 电量计剩余容量 |
| `CycleCount` | 电量计循环次数 |
| `LifetimeData.TimeAtHighSoc` | 电量计不提供时保留 4 字节零，不伪造 |
| `ChargerData.VacVoltageLimit` | `OnDeviceACAM` 要求 4335～4505mV；当前实现 4400mV，设计取当前浮充电压并夹到该范围 |
| `BatteryData.BatterySerialNumber` | 不发布真实序列号，隐私约束优先；如 iOS 需要稳定标识，使用不可逆的本地占位值并记录影响 |

### 4.4 充电提示音与充电 UI

插线提示音由 SpringBoard 读取 powerd 发布的 `Play Charging Chime` 边沿触发，`Show Charging UI` 控制锁屏充电界面。触发输入是 `ExternalConnected` 与 `AppleRawExternalConnected` 的 0→1 边沿；内核只需在插线后 1 秒内发布真实状态。提示音音量与触感强度属于 `P2` 触觉链路，不在本设计内重复。

### 4.5 80% 上限与「充电暂停」

iOS 26 的 `PowerUIAgent` 含 `DeviceSupports80ChargeLimit`，`powerd` 含 `ChargeLimit`、`Charging On Hold`、`chargeLimitEndSoc`、`chargeLimitOnHoldReasons`、`chncOnHoldReasons`，`batteryintelligenced` 含 `chargeLimit`、`getCurrentSystemChargeLimit`、`setUpWithNewChargeLimit`。当前内核没有对应的充电上限接口，因此设置项无法真正限制充电。

本设计把 80% 上限放到 Phase 4：先反汇编 `powerd` 与 `batteryintelligenced`，确认它们通过 `BCDC`、`IOPMPowerSource` 属性还是 IOKit 用户客户端下发目标 SOC；确认后再实现原生接口。Phase 4 之前不添加假开关或仅修改 UI 的补丁。

「充电暂停」在 `powerd` 侧由 `Charging On Hold` 与 hold reason 表达。内核在热保护或连接器防烧触发时发布 `ExternalConnected=true`、`IsCharging=false`、`FullyCharged=false`，并记录 `NotChargingReason`；powerd 会把它显示为暂停充电。验收时以锁屏与设置页的实际文案为准。

## 5. MCA 协议与属性表

### 5.1 帧格式

| 方向 | 字段 | 说明 |
|---|---|---|
| AP → ADSP | `owner=0x800a` | MCA 固定 owner |
| AP → ADSP | `type=1` | 请求 |
| AP → ADSP | `opcode` | `1=BAT_INFO` 读，`2=CHG_CTRL` 写 |
| AP → ADSP | `property` | 属性 ID |
| AP → ADSP | `seq` | 递增事务号 |
| AP → ADSP | `data[256]` | 写入值；读请求为空 |
| ADSP → AP | `owner=0x800a` | 固定 |
| ADSP → AP | `type=1` | 响应 |
| ADSP → AP | `opcode` | 与请求一致 |
| ADSP → AP | `property` | 与请求一致 |
| ADSP → AP | `result` | 0 成功，非 0 为 QMI／MCA 错误 |
| ADSP → AP | `seq` | 与请求一致 |
| ADSP → AP | `value[256]` | 读值或写回状态 |

请求总长 276 字节（5 个 32 位头字段 + 256 字节 `data`）；响应总长 280 字节（6 个 32 位头字段，含 `result`，+ 256 字节 `value`）。`result=0` 表示成功，非 0 时 `value` 不参与状态更新。

### 5.2 属性表

除 `0x21011` 外，以下 ID 来自本地 MCA 源码 `out/charge-drain-1130/mca-src/mca_qcom_subpmic_proxy.c:34`，对应 MiCode `Xiaomi_Kernel_OpenSource` 提交 `f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea` 的 `drivers/power/supply/mca`；`0x21011` 来自 `annibale_battery.c` 的实测定义，Phase 0 核对 ADSP 返回长度。

| ID | 名称 | 方向／大小 | 用途 |
|---|---|---|---|
| `0x0005` | `SHIP_MODE` | W／1B | 船运模式 |
| `0x0006` | `SHUTDOWN` | W／1B | 关机 |
| `0x0007` | `TOO_HOT_LIMIT` | W／4B | 过温限流 |
| `0x1003` | `WLS_INPUT_CURR_LIMIT` | W／4B | 无线输入限流 |
| `0x1004` | `WLS_INPUT_SUSPEND` | W／1B | 无线输入挂起 |
| `0x1007` | `WLS_CURR` | R／4B | 无线电流 |
| `0x100c` | `WLS_VDD_FLAG` | W／1B | 无线 VDD 标志 |
| `0x2001` | `CHG_STATUS` | R／4B | `chgr_state`：0 inhibit、1 trickle、2 precharge、3 fullon、4 taper、5 terminate、6 pause、7 disable |
| `0x2002` | `CHG_TYPE` | R／4B | 充电器类型（DSP 枚举） |
| `0x2003` | `ENABLE_CHARGING` | W／1B | 充电使能 |
| `0x2004` | `BUCK_FSW` | W／4B | buck 开关频率 |
| `0x2005` | `CHARGE_CURRENT` | W／4B | 电池充电电流上限，mA |
| `0x2006` | `TERM_CURRENT` | W／4B | 终止电流，mA |
| `0x2007` | `TERM_VOLT` | W／4B | 浮充电压，mV |
| `0x2008` | `INPUT_CURR_LIMIT` | W／4B | USB 输入限流，mA |
| `0x2009` | `INPUT_VOLT_LIMIT` | W／4B | 输入电压上限，mV |
| `0x200a` | `PRECHG_CURRENT` | W／4B | 预充电流 |
| `0x200b` | `PRECHG_VOLT` | W／4B | 预充电压 |
| `0x200c` | `VSYS_VOLT` | R／4B | 系统电压 |
| `0x200d` | `OTG_BOOST_EN_STATUS` | R／4B | OTG 升压状态 |
| `0x200e` | `OTG_GATE_EN_STATUS` | R／4B | OTG 门控状态 |
| `0x200f` | `BOOST_ENABLE` | W／1B | 升压使能 |
| `0x2010` | `BOOST_VOLTAGE` | W／4B | 升压电压 |
| `0x2011` | `QC_VOLT` | W／4B | QC 电压请求 |
| `0x2012` | `AICL_ENABLE` | W／1B | AICL 使能 |
| `0x2013` | `RERUN_AICL` | W／1B | 重跑 AICL |
| `0x2014` | `RESTART_AICL` | W／1B | 重启 AICL |
| `0x2015` | `USB_AICL_CONT_THD` | W／4B | AICL 连续门限，mV |
| `0x2016` | `OPT_FWS` | W／4B | 可选固件选择 |
| `0x2017` | `USB_ADAP_OVERRIDE` | W／4B | USB 适配器覆盖 |
| `0x2018` | `QC3_VOLT` | W／4B | QC3 电压 |
| `0x2019` | `INPUT_SUSPEND` | W／1B | 输入挂起 |
| `0x201a` | `OTG_CFG` | W／结构 | OTG 配置 |
| `0x201b` | `CID_CFG` | W／4B | CID GPIO 配置 |
| `0x201c` | `CP_STATE` | W／1B | 电荷泵在位状态 |
| `0x201d` | `QC_VOLT_CMD` | W／4B | QC 电压命令 |
| `0x201e` | `LPD_SBU1` | R／4B | 液体检测 SBU1 |
| `0x201f` | `LPD_SBU2` | R／4B | 液体检测 SBU2 |
| `0x2020` | `LPD_CC1` | R／4B | 液体检测 CC1 |
| `0x2021` | `LPD_CC2` | R／4B | 液体检测 CC2 |
| `0x2022` | `LPD_DP` | R／4B | 液体检测 DP |
| `0x2023` | `LPD_DM` | R／4B | 液体检测 DM |
| `0x2024` | `LPD_CONTROL` | W／4B | 液体检测控制 |
| `0x2025` | `LPD_UART_CONTROL` | W／4B | 液体检测 UART 控制 |
| `0x2026` | `PACK_VBAT` | R／4B | 电池包电压，mV |
| `0x2027` | `PACK_IBAT` | R／4B | 电池包电流，mA |
| `0x2028` | `EU_MODEL` | W／4B | 欧盟型号标志 |
| `0x2029` | `AICL_STATUS` | R／4B | AICL 状态 |
| `0x202a` | `PACK_TBAT` | R／4B | 电池包温度 |
| `0x20001` | `USB_ONLINE` | R／4B | USB 在线 |
| `0x20002` | `BUS_VOLT` | R／4B | VBUS，µV |
| `0x20003` | `USB_SNS_VOLT` | R／4B | USB 检测电压 |
| `0x20004` | `BUS_CURR` | R／4B | IBUS，µA |
| `0x20009` | `LPD_ENABLE` | W／4B | 液体检测使能 |
| `0x2000a` | `LPD_STATUS` | R／4B | 液体检测状态 |
| `0x2000c` | `USB_REAL_TYPE` | R／4B | `xm_charger_type` |
| `0x21011` | `PDOS` | R／可变 | PD 源 PDO 列表，每项 3×4B：min mV、max mV、max mA；不在 `mca_qcom_subpmic_proxy.c` 枚举内，Phase 0 核对长度 |

### 5.3 通知

| 值 | 名称 | 用途 |
|---|---|---|
| 0 | `USB_TYPE` | 插拔或类型变化 |
| 2 | `CHARGE_TYPE` | 充电类型变化 |
| 3 | `ENABLE_BOOST` | 升压／OTG 状态 |
| 4 | `LPD_STATUS` | 液体检测 |
| 5 | `PLATE_SHOCK` | 接口异物／短路 |
| 6 | `CC_SHORT_VBUS` | CC 短路到 VBUS |
| 7 | `PPS_PTF` | PPS 过温保护 |
| 8 | `SINK_PWR_SUSPEND` | 受电挂起 |
| 9 | `CP_REVERT` | 电荷泵回退 |
| 10 | `OTG_CP_CONFIG` | OTG 电荷泵配置 |
| 11 | `SBU_LPD` | SBU 液体检测 |

### 5.4 当前内核已用属性与新增属性

| 类别 | 当前已用 | 本设计新增 |
|---|---|---|
| 充电控制 | `0x2003`、`0x2005`、`0x2006`、`0x2007`、`0x2008`、`0x2019` | `0x2009`、`0x2011`、`0x2018`、`0x201d` |
| 状态 | `0x2001`、`0x2002`、`0x2000c`、`0x20001`、`0x20002`、`0x20004` | `0x200c`、`0x2029`、`0x20003` |
| 电池 | `0x2026`、`0x2027`、`0x202a` | 无 |
| CP | 无 | `0x201c` |
| 无线 | 无 | 本机不实现 |
| OTG | 无 | 本设计不实现，另见 `S8` |

### 5.5 PDO 解码

当前内核把 `0x21011` 的响应只取第一个 PDO 的电流，无法判断 9V／12V／17.6V 能力。实现改为解析最多 8 个 PDO，每项三个 32 位字：

| 字 | 字段 | 单位 |
|---|---|---|
| 0 | `min_voltage` | mV |
| 1 | `max_voltage` | mV |
| 2 | `max_current` | mA |

固定 PDO 的 `min_voltage == max_voltage`；PPS PDO 的 `min_voltage < max_voltage`。策略按 `max_current` 与 `max_voltage` 选择 9V 固定、12V 固定、17.6V 固定或 PPS 档位。

## 6. 架构与模块拆分

```text
┌──────────────────────────────┐
│ iOS: powerd / batteryintelligenced / SpringBoard │
└──────────────┬───────────────┘
               │ IOPMPowerSource / IOPS
┌──────────────▼───────────────┐
│ AnnibaleBattery (IOPMPowerSource) │
└──────────────┬───────────────┘
               │ state
┌──────────────▼───────────────┐
│ annibale_charger.c (policy)   │
│  - JEITA / thermal / state    │
│  - adapter details            │
└───────┬──────────────┬───────┘
        │              │
┌───────▼──────┐ ┌─────▼────────┐
│ MCA transport │ │ SC8585 CP    │
│ pmic_glink    │ │ I2C 0x6e     │
└───────┬──────┘ └─────┬────────┘
        │              │
┌───────▼──────────────▼───────┐
│ PMIH010X CHGR + ADSP charger_pd │
└──────────────────────────────┘
```

模块职责：

| 文件 | 职责 | 行数预算 |
|---|---|---|
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_battery.c` | BQ27Z561 采样、电源状态汇总、`AnnibaleBatteryReport` 调用 | 现有 1218 行，拆分后 ≤ 900 行 |
| `annibale_charger_mca.inc` | MCA 帧编解码、属性读写、通知分发 | ≤ 450 行 |
| `annibale_charger_policy.inc` | JEITA、输入限流、状态机、适配器详情 | ≤ 550 行 |
| `annibale_charger_thermal.inc` | 连接器防烧、`mca_charger_thermal`、热限流 | ≤ 350 行 |
| `annibale_charger_cp.c` | SC8585 probe、IRQ、使能、OVP／OCP、遥测 | ≤ 450 行 |
| `annibale_charger_trace.inc` | 内存环形 trace、只读 sysctl | ≤ 250 行 |
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBattery.cpp` | IOPMPowerSource 键、AdapterDetails、BatteryData | 现有 344 行，≤ 450 行 |
| `hackios-xnu-kernel/tools/gen-charger-tables.py` | 从 DTS 生成 C 表 | ≤ 250 行 |
| `hackios-xnu-kernel/tools/tests/test-annibale-charger-*.py` | 宿主回归 | 每个 ≤ 300 行 |

数据流：

1. 电池线程每 5 秒采样 BQ27Z561；收到 MCA 通知或 CHGR 状态变化时 1 秒内补采。
2. 采样得到 SOC、VBAT、IBAT、温度、剩余／满充／设计容量、循环次数。
3. `annibale_charger_policy` 结合 VBUS、IBUS、`USB_REAL_TYPE`、PDO、板温、连接器温度计算限流。
4. `annibale_charger_mca` 把 `VTERM`、`ITERM`、`ICHG`、`ICL`、`CHG_ENABLE` 写入 ADSP。
5. `AnnibaleBattery` 发布 `IOPMPowerSource` 属性；powerd 生成 IOPS 列表、慢充提示、充电时间估计。
6. `batteryintelligenced`／BatteryAlgorithms 读取 `BatteryData`、`ChargerData`、`AdapterDetails`，生成电池健康与充电分析。

## 7. 充电策略

### 7.1 输入

| 输入 | 来源 | 用途 |
|---|---|---|
| `VBUS` | MCA `0x20002` | 判断插拔、输入电压、适配器瓦数 |
| `IBUS` | MCA `0x20004` | 输入电流、适配器瓦数、AICL |
| `USB_REAL_TYPE` | MCA `0x2000c` | 选择输入限流表 |
| `PDO` | MCA `0x21011` | 选择 PD／PPS 电压与电流 |
| `CHG_STATUS` | MCA `0x2001` | 充电阶段、满充、暂停 |
| `PACK_VBAT`／`PACK_IBAT`／`PACK_TBAT` | MCA `0x2026`／`0x2027`／`0x202a` | 交叉校验电量计 |
| BQ SOC／VBAT／IBAT／TBAT | 电量计 | JEITA、满充、健康 |
| 连接器温度 | `conn_therm`／`conn_therm2` | 防烧限流 |
| 板面／充电器温度 | `charger_therm0`／`mca_charger_thermal` | 热限流 |
| CP 状态 | `SC8585` 中断与寄存器 | 快充使能、故障 |

### 7.2 状态机

| 状态 | 进入条件 | 退出条件 | 主要动作 |
|---|---|---|---|
| `DISCONNECTED` | `VBUS < 4.0V` 且无充电电流 | 检测到 VBUS 或 `USB_ONLINE=1` | 关闭 CP、关闭充电、发布未接电源 |
| `BUCK_5V` | 非 PD／PPS，或 PD 无高压 PDO | 类型变化、VBUS 变化、故障 | 按类型表设置 ICL／ICHG，VTERM 按 JEITA |
| `BUCK_9V` | QC3 或 PD 固定 9V 可用 | 类型变化、CP 可进入、故障 | 请求 9V，设置 9V 档 ICL／ICHG |
| `CP_HV` | PPS／PD 高压可用、CP 在位、温度与 SOC 允许 | CP 回退、PPS PTF、温度超限、 taper | 请求 17.6V，使能 CP，按 FFC 表设置 ICHG |
| `TAPER` | VBAT 达到浮充电压附近，电流低于阈值 | 充满或 VBAT 回落 | 逐步降低 ICHG，保持 VTERM |
| `FULL` | 电流低于终止电流并持续一段时间 | VBAT 低于复充阈值 | 关闭充电，发布 `FullyCharged` |
| `THERMAL_HOLD` | 电池／连接器／板面温度超限 | 温度回到恢复阈值 | 停充或降流，发布 `IsCharging=false`、`ExternalConnected=true` |
| `FAULT` | OVP、OCP、CC 短路、CP 故障、PPS PTF | 故障清除并延时 | 关闭 CP 与充电，记录原因 |
| `SHIP_MODE` | 用户触发 | 下次上电 | 进入船运模式 |

### 7.3 Buck 路径

Buck 路径继续使用 `mca_buckchg_jeita` 普通表。以下为 CN 表；`mca_buckchg_jeita_gbl_para` 用于全球版本，当前 K90 CN 机型不采用。设备树值与本设计采用的运行时表：

| 温度区间 °C | 电流 mA | 浮充 mV | 终止 mA |
|---|---:|---:|---:|
| < -9 | 0 | 4500 | 344 |
| -9..3 | 688 | 4500 | 344 |
| 3..8 | 1376 | 4500 | 344 |
| 8..13 | 2064 | 4500 | 344 |
| 13..18 | 8256 | 4500 | 344 |
| 18..23 | 12400 | 4480 | 344 |
| 23..35 | 17600 | 4480 | 344 |
| 35..40 | 17600 | 4470 | 344 |
| 40..48 | 17600 | 4460 | 344 |
| 48..55 | 3440 | 4070 | 344 |
| ≥55 | 0 | 4070 | 344 |

快速充电到满（FFC）时使用 `jeita_para_ffc`：

| 温度区间 °C | 电流 mA | 浮充 mV | 终止 mA |
|---|---:|---:|---:|
| 18..23 | 12400 | 4543 | 1445 |
| 23..35 | 17600 | 4543 | 2339 |
| 35..40 | 17600 | 4543 | 2890 |
| 40..48 | 17600 | 4543 | 3371 |
| 48..55 | 3440 | 4070 | 344 |
| ≥55 | 0 | 4070 | 344 |

输入限流表来自 `mca_strategy_buckchg_class`：

| 类型（`xm_charger_type`） | ICL mA | ICHG mA |
|---|---:|---:|
| unknown (0) | 100 | 100 |
| SDP (1) | 500（本机策略覆盖为 2500） | 500（本机策略覆盖为 3000） |
| CDP (2) | 900 | 900 |
| DCP (3) | 1500 | 2000 |
| float (4) | 1000 | 1000 |
| HVDCP2 (5) | 1200 | 2600 |
| HVDCP3 (6) | 1600 | 3600 |
| HVDCP3_B (7) | 1600 | 3600 |
| HVDCP3P5 (8) | 1600 | 3600 |
| Type-C (9) | 1500 | 2000 |
| PD (10) | 1600 | 3000 |
| PD_VERIFY (11) | 1600 | 3000 |
| PPS (12) | 1600 | 3000 |
| 默认 (13) | 500 | 500 |
| ACA (14) | 500 | 500 |
| OCP (15) | 1000 | 1000 |

当前内核的 HVDCP 项统一为 1500／2000，与设备树不一致；Phase 1 改为从生成的表读取，SDP 覆盖单独保留并标注理由。

QC 固定档上限来自 `mca_strategy_quick_charge`：

| 路径 | VBUS 上限 | IBUS 上限 | IBAT 上限 |
|---|---:|---:|---:|
| QC3 | 9500mV（`qc3_max_vbus_limit`） | 2500mA（`qc3_max_ibus_limit`） | 5000mA（`qc3_ibat_max_limit`） |
| QC3+（`qc3p5`） | 10000mV（`qc3p5_max_vbus_limit`） | 2200mA（`qc3p5_max_ibus_limit`） | 4400mA（`qc3p5_ibat_max_limit`） |

QC 路径还受 `qc_normal_charge_fv=4510mV`、`qc_taper_fcc_thr=2400mA`、`qc_taper_soc_thr=100%` 约束；进入 taper 后转回 buck 的浮充表。

### 7.4 CP 快充路径

CP 使能前置条件：

1. `USB_REAL_TYPE` 为 PD、PPS 或 PD_VERIFY，且 PDO 支持 9V 以上。
2. `mca_platform_cp` 在位，`CP_STATE` 已向 ADSP 写入 `1`。
3. 电池温度 13～48°C；FFC 只在 20～48°C 启用（`mca_strategy_buckchg_class` 的 `ffc_temp_low=20`、`ffc_temp_high=48`）；低于 13°C 或高于 48°C 不进入 CP，13～20°C 只允许普通 CP 档。
4. SOC 低于 `allow_start_ffc_batt_soc_thr`（95%）。
5. 无 `CP_REVERT`、`PPS_PTF`、`CC_SHORT_VBUS`、VBAT OVP、连接器防烧。
6. 适配器功率足够；第三方 PPS 上限按 `non_mi_pps_max_curr`（4500／11000／17600mA）与 `gl_third_pps_*` 限制。

CP 启动序列：

1. 写 `CHG_ENABLE=0`，暂停 buck 充电。
2. 写 `VTERM`、`ITERM`，取 FFC 表。
3. 通过 PD／PPS 请求 17.6V（按 4:1 CP 对应约 4.4V 电池侧；`mca_strategy_quick_charge` 的 `max_vbat=4480mV`）。Phase 0 若确认为 2:1，目标 VBUS 改为 2×VBAT 加余量，不固定 17.6V。
4. 设置 `ICHG` 为 FFC 表值，设置 `ICL` 为适配器允许值。
5. 使能 SC8585，设置 bus OVP／OCP、bat OVP。
6. 写 `CP_STATE=1`，打开 `CHG_ENABLE=1`。
7. 监控 `VBUS`、`IBUS`、`VBAT`、`IBAT`、CP die 温度与 CHGR 状态。

CP 退出条件：

- `CP_REVERT` 通知、`PPS_PTF` 通知、`CC_SHORT_VBUS` 通知。
- VBAT 超过 `max_vbat=4480mV` 或 OVP。
- 电池温度低于 13°C 或超过 48°C，或连接器／板面温度超过阈值。
- SOC 达到 taper 点，转回 buck taper。
- 充电器拔出、CP I2C 错误、CP 中断持续。

`mca_strategy_quick_charge` 还给出 `max_power=100000mW`、`support_pps_100w=3`、`support_cp_vfc=1`、`support_curr_monitor=1`，说明固件侧有 100W PPS 与 CP VFC 路径；这些是能力声明，实际功率仍受 CP 比率、电池与热限流约束。

CP 快速充电 JEITA 表来自 `mca_strategy_quick_charge` 的 CN `batt_para_lwn`（`mca_quick_charge_batt_para`）；`_gbl` 表只用于全球版本。普通档：

| 温度区间 °C | 电流 mA | 浮充 mV |
|---|---:|---:|
| <13 | 0 | 4100 |
| 13..18 | 8256 | 4500 |
| 18..23 | 12400 | 4480 |
| 23..35 | 17600 | 4480 |
| 35..40 | 17600 | 4470 |
| 40..48 | 17600 | 4460 |
| 48..55 | 0 | 4070 |
| ≥55 | 0 | 4070 |

FFC 由 `ffc_para_lwn_*` 分段表控制，原始数组（CN 表）：

- `ffc_para_lwn_18_23 = "4250", "12400", "10320", "4500", "10320", "8256", "4543", "8256", "1445"`
- `ffc_para_lwn_23_35 = "4190", "17600", "12400", "4290", "12400", "10320", "4500", "10320", "8256", "4543", "8256", "2339"`
- `ffc_para_lwn_35_40 = "4190", "17600", "12400", "4290", "12400", "10320", "4500", "10320", "8256", "4543", "8256", "2890"`
- `ffc_para_lwn_40_48 = "4190", "17600", "12400", "4290", "12400", "10320", "4500", "10320", "8256", "4543", "8256", "3771"`

这些数组按 `vbat, ichg_max, ichg_min` 三元组分组逐段降流，最后一组的第三项为终止电流；18..23 为 3 组，23..35 以上为 4 组。13～20°C 没有 FFC 表，按普通档。字段分组的准确顺序在 Phase 0 用 `mca_strategy_quick_charge.c` 核对，确认前不把 FFC 电流写成单一常量。

运行时按电量计读到的电池 ID 选择 `batt_para_atl` 或 `batt_para_lwn`；两表普通档相同，FFC 终止电流不同。本文数组以 `lwn` 为例，Phase 0 用真机电池 ID 确认实际表。

### 7.5 热限流

热限流按优先级从高到低执行：

1. **连接器防烧**：`conn_therm`／`conn_therm2` 任一超过 65°C 立即停充并关闭 CP；低于 55°C 才允许恢复。板面超过 50°C、组合传感器板超过 60°C 或温升速率超过 4°C／采样时降流。
2. **电池 JEITA**：按 7.3／7.4 的表选电流与浮充电压；Buck 在 48～55°C 降到 3440mA，55°C 以上停充；CP 在 48°C 以上停充。
3. **充电器 die／适配器温度**：`mca_strategy_quick_charge` 的 `die_temp_max=125°C`、`adp_temp_max=125°C`，超过时降流或退出 CP。
4. **`mca_charger_thermal`**：15×10 的 `wired_thermal` 表按行选择热档，限制 ICL／ICHG。该表的列语义需从 `mca_charger_thermal.c` 确认；Phase 0 完成前先用 JEITA 与连接器防烧，Phase 2 再接入完整表。

任何热限流都只降低限值，不提高 DTS 中的 OVP、OCP 与温度阈值。

### 7.6 满充、复充与终止

| 参数 | 值 | 来源 |
|---|---:|---|
| `max_vbat` | 4480mV | `mca_strategy_quick_charge` |
| `recharge_vbat` | 4350mV | `mca_strategy_quick_charge` |
| `min_vbat` | 3000mV | `mca_strategy_quick_charge` |
| 终止电流（普通） | 344mA | `mca_buckchg_jeita` |
| 终止电流（FFC） | 1445～3371mA | `jeita_para_ffc` |
| 满充显示 | 电量计 `report-full-rsoc=9700`，`soc-proportion=97` | `strategy_fg` |
| 复充 | VBAT 低于 4350mV 且 SOC 低于 99% | 本设计 |
| 满充后 | 关闭充电，保持 `ExternalConnected=true`、`IsCharging=false`、`FullyCharged=true` | 本设计 |

### 7.7 异常与恢复

| 事件 | 动作 | 恢复 |
|---|---|---|
| `CC_SHORT_VBUS` | 立即关闭输入与 CP，记录故障 | 重新插拔后清故障 |
| `PPS_PTF` | 退出 CP，回到 buck 5V／9V | 温度恢复后重试 |
| `CP_REVERT` | 关闭 CP，回到 buck | 重新协商后重试 |
| VBAT OVP（软件） | 关闭充电，等待 VBAT 低于软件 OVP 4530－50mV | 自动恢复 |
| CP I2C 错误 | 关闭 CP，回到 buck，记录错误 | 下一次插拔重试 |
| MPSS／ADSP SSR | 清空 MCA 缓存，重新注册通知 | glink 恢复后重新查询 |
| 充电器拔出 | 关闭 CP 与充电，发布未接电源 | 下一次插拔 |

## 8. 电池健康与 iOS 数据

### 8.1 电量计字段

| 字段 | 来源 | 用途 |
|---|---|---|
| SOC | `0x2c` | 显示百分比、taper、满充 |
| VBAT | `0x08` | JEITA、OVP、复充 |
| IBAT | `0x0c` | 充电方向、满充、健康 |
| TBAT | `0x06` | JEITA、热保护 |
| 剩余容量 | `0x10` | `AppleRawCurrentCapacity` |
| 满充容量 | `0x12` | `AppleRawMaxCapacity` |
| 设计容量 | `0x3c` | `DesignCapacity` |
| 循环次数 | `0x2a` | `CycleCount` |

### 8.2 健康百分比

「最大容量」优先使用 `AppleRawMaxCapacity / NominalChargeCapacity`，分母用新电池标称容量，分子用学习容量；`NominalChargeCapacity` 缺失时回退 `DesignCapacity`。`NominalChargeCapacity` 当前代码仍等于学习满充容量，Phase 1 先改为与 `DesignCapacity` 一致，再用真机 UI 核对是否改为独立的标称容量。不在没有证据时修改字段语义。

### 8.3 `BatteryData` 与 `ChargerData`

`BatteryData` 至少包含 `CycleCount` 与 `LifetimeData`；`LifetimeData` 包含 `TotalOperatingTime`、`CycleCountLastQmax`、`TimeAtHighSoc`（四字节 `OSData`，电量计不提供时保持 0）。`DesignCapacity`、`NominalChargeCapacity`、`AppleRawMaxCapacity`、`AppleRawCurrentCapacity` 作为 `IOPMPowerSource` 顶层键发布，除非 `batteryintelligenced` 的读取路径要求，不重复放进 `BatteryData`。`ChargerData` 至少包含 `VacVoltageLimit`，取当前浮充电压并夹到 4335～4505mV，当前 4400mV。

`VacVoltageLimit` 只影响 iOS 电池分析，不参与实际 `VTERM` 写入；FFC 的 4543mV 仍按 JEITA 表写入充电器。

真实电池序列号不发布。若 iOS 因缺少序列号显示「未知部件」，记录为外部边界，不通过伪造序列号绕过。

## 9. 诊断与隐私

### 9.1 只读诊断

| 接口 | 内容 |
|---|---|
| `kern.annibale.battery_soc`、`battery_voltage_mv`、`battery_current_ma`、`battery_temperature_c` | 现有电量计读数 |
| `kern.annibale.charger_state` | 新增：状态机状态、`chgr_state`、`usb_type`、`cp_state`、热档、故障码 |
| `kern.annibale.charger_telemetry` | 新增：VBUS／IBUS／VBAT／IBAT、PDO、温度、适配器瓦数 |
| `kern.annibale.battery_trace` | 现有：采样与 MCA 属性 trace，写入 `/private/var/root/battery-trace.log` |
| `battery_test` | 现有：IOPS 电源列表、适配器详情、powerlog |

`charger_telemetry` 不输出经纬度、NMEA、IMEI、IMSI、ICCID、序列号或 MAC。`AdapterDetails` 不发布真实序列号。

### 9.2 `charger` 分区

`charger` 分区只读。诊断工具最多读取前 16 字节与 `0x1000`／`0x1004` 两个标志，不写回、不格式化、不重建。任何需要写入的认证流程先由用户授权并单独设计。

## 10. 分阶段实现

### Phase 0：静态收口与设备实验

| 任务 | 产出 | 通过标准 |
|---|---|---|
| 解析 `mca_charger_thermal` 15×10 表 | 列语义、热档索引、限流字段 | 与 `mca_charger_thermal.c` 源码逐项对齐 |
| 确认 PD／PPS 归属 | ADSP 是否自行协商高压；AP 是否需要 `protocol_class_pd_set_fixed_volt`／`set_pps_volt` | 100W 充电器实测 VBUS／PDO／CP 状态能回答问题 |
| 确认 SC8585 寄存器与中断 | 比率档位（4:1／2:1）、最大输出电流、使能、OVP／OCP、状态、die 温度、NLPM | 与公开 `sc8585` 驱动或厂商源码逐项对齐 |
| 确认电池 ID 与参数表 | 电量计 ID 到 `batt_para_atl`／`batt_para_lwn` 的映射 | 真机读到稳定 ID，选表与 DTS 一致 |
| 确认 `batt_para_lwn` 字段顺序 | 普通档与 FFC 分段表 | 与 `mca_strategy_quick_charge.c` 逐项对齐 |
| 确认 `charger` 分区用途 | 认证／校准／标志 | 只读读取成功，不写入 |
| 确认 80% 上限契约 | `powerd` 的 `ChargeLimit`／`Charging On Hold`／`chargeLimitEndSoc`／`chargeLimitOnHoldReasons`／`BCDC`，`batteryintelligenced` 的 `chargeLimit`／`getCurrentSystemChargeLimit`／`setUpWithNewChargeLimit`，`PowerUIAgent` 的 `DeviceSupports80ChargeLimit`；确认下发路径是 IOPMPowerSource 属性、BCDC 用户客户端还是 IOKit 服务 | 能指出具体属性、服务或 IOKit 用户客户端，并用 `dsc.py`／`idalib-mcp` 给出符号与调用点 |
| 确认电池健康字段语义 | 「最大容量」的分子与分母 | 真机 UI 与 `BatteryData` 对照一致 |

Phase 0 的设备实验使用只读命令：插拔 5W、20W PD、65W PPS、100W 原装充电器，读取 `battery_test`、`charger_telemetry` 与 `battery_trace`；不加热设备、不短接、不写 `charger` 分区。

### Phase 1：Buck 基础与 iOS 数据

- 新增 `hackios-xnu-kernel/tools/gen-charger-tables.py`，从 DTS 生成 `annibale_charger_tables.h`，替换硬编码 JEITA 与输入表。
- 拆分 `annibale_battery.c`，抽出 MCA、策略、遥测与 trace。
- 修正 HVDCP 输入表、SDP 覆盖策略与适配器详情。
- 补充 `BatteryData`／`ChargerData` 字段，核对电池健康 UI。
- 新增 `charger_telemetry` 与 `test-annibale-charger-*` 宿主测试。
- 连接器防烧在 P10 ADC 可用后接入；不可用时保持 JEITA 与现有热保护。

### Phase 2：SC8585 与固定高压快充

- 新增 `annibale_charger_cp.c`，完成 SC8585 probe、IRQ、使能、OVP／OCP、die 温度与故障恢复。
- MCA 写 `CP_STATE=1`，实现 CP 启动／退出序列。
- 支持 PD 固定 9V 与 17.6V；PPS 暂不启用。
- 接入 `mca_strategy_quick_charge` 的 FFC 表与 `mca_charger_thermal` 热限流。
- 目标：原装 100W 充电器在 23～35°C、SOC 20～50% 时达到 60W 以上输入；第三方 65W PPS 充电器安全运行。

### Phase 3：PPS、认证与旁路

- 接入 PPS 电压／电流请求、`PPS_PTF`、`CP_REVERT`。
- 验证 `mca_strategy_pd_auth` 与 `charger` 分区的认证行为；必要时只读诊断，不写分区。
- 评估 `smart_charge` 旁路充电；只有在明确用户场景与原生消费方后实现。
- 热表、连接器防烧与 CP 联合回归。

### Phase 4：80% 上限与充电暂停

- 按 Phase 0 的反汇编结论实现原生充电上限接口。
- 在目标 SOC 附近保持充电暂停，回差 2%；充满前按用户设定恢复。
- 把热停充与连接器防烧映射到 `Charging On Hold`，验证锁屏与设置页文案。

### Phase 5：验收与发布

- 完成第 11 节的真机矩阵与回归。
- 更新 `docs/backlog/platform.md` P8、`docs/analysis/2026-12-01-rca-p8-powerd-battery-list.md` 的后续链接与 `docs/plan/2026-10-23-tracking.md`。
- 按仓库提交规范合并，附宿主测试、真机读数与 `tools/check-docs.py` 结果。

## 11. 验收标准

### 11.1 宿主测试

| 测试 | 覆盖 | 通过标准 |
|---|---|---|
| `test-annibale-charger-mca.py` | 全部属性编解码、PDO、通知、错误码 | 每个属性往返一致；错误注入返回预期 |
| `test-annibale-charger-policy.py` | JEITA、FFC、输入表、状态机、OVP、复充 | 所有边界与回差场景成功 |
| `test-annibale-charger-cp.py` | SC8585 初始化、使能、OVP／OCP、故障恢复 | 寄存器序列与故障注入成功 |
| `test-annibale-charger-dt.py` | DTS 表与生成 C 表逐项比对 | 0 差异 |
| `test-annibale-battery-power.py` | 现有电源窗口扩展 CP／PD 字段 | 成功 |

### 11.2 真机矩阵

| 维度 | 取值 |
|---|---|
| 充电器 | Apple 5W、Apple 20W PD、Mac USB-A、Xiaomi 100W、第三方 65W PPS、QC3 充电器、车充 |
| 线缆 | e-marker 5A、3A、USB-A 转 C |
| 电量 | 5%、30%、50%、80%、95%、100% |
| 温度 | 20～25°C、35～40°C、45～48°C、>48°C |
| 场景 | 插拔、亮屏／熄屏、相机／游戏负载、休眠唤醒、SSR、重启 |

高温项用环境升温或受控负载，不短接、不直接加热电池；48°C 以上只验证降流与停充，单次不超过 10 分钟；连接器 65°C 项用模拟 NTC 或台架，不在真机上强行加热。

### 11.3 通过判据

1. 插拔后 1 秒内 `ExternalConnected`、`IsCharging`、`AdapterDetails` 更新；充电提示音在 1 秒内触发。
2. 5W 适配器出现慢充提示；20W 以上不误报；100W 原装充电器输入功率达到阶段目标（Phase 2 ≥60W，最终 100W）。
3. PPS／PD 高压时 VBUS、IBUS、VBAT、IBAT 与 `AdapterDetails` 一致；CP 使能后输入功率明显高于 buck。
4. 48°C 以上停充或降流，65°C 连接器触发停充；恢复后自动复充，无 OVP／OCP 复发。
5. 电池健康页面显示稳定的最大容量与循环次数；重启后不跳变。
6. 休眠、SSR、重启后充电状态恢复；`charger` 分区内容不变。
7. 全轮无 `apfs-write`、`userabort`、GPU 停转或 `pmic-pon` 异常复位。

## 12. 风险与待确认

| 风险 | 影响 | 核查 | 兜底 |
|---|---|---|---|
| SC8585 寄存器资料不足 | CP 无法安全使能 | Phase 0 获取公开驱动或厂商源码 | 只做 buck，保留 CP 节点不使能 |
| CP 比率判断错误 | 17.6V 请求可能超过 2:1 CP 的输入范围 | Phase 0 读驱动／寄存器，用 VBUS／VBAT 遥测核对 | 按 2×VBAT 重算目标 VBUS，退出 CP 回 buck |
| PD／PPS 归属判断错误 | 高压请求重复或缺失 | Phase 0 100W 充电器实测 | 回退 buck 9V |
| `charger` 分区包含认证状态 | 写入会破坏原厂认证 | 只读备份与 header 对照 | 不写入，认证失败按外部边界处理 |
| `mca_charger_thermal` 列语义错误 | 热限流过度或不足 | 与驱动源码逐项对齐 | 只用 JEITA 与连接器防烧 |
| P10 ADC 未实现 | 连接器温度不可读 | 先完成 `spmi-adc5-gen3` | 保持硬件防烧与软件降额 |
| 80% 上限契约不明 | UI 与行为不一致 | Phase 0 反汇编 `powerd`／`batteryintelligenced` | 不支持该设置，不伪造 |
| 电池健康字段语义错误 | 最大容量显示偏差 | 真机 UI 与 `BatteryData` 对照 | 保留现有字段，逐步修正 |
| 高功率热失控 | 设备损坏或安全风险 | 严格执行 DTS OVP／OCP／温度阈值 | 停充并退回 buck，必要时关机 |

## 13. 参考

- `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_battery.c`
- `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_battery_power.inc`
- `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_battery_trace.inc`
- `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBattery.cpp`
- `hackios-xnu-userland/userland/src/tests/battery_test.c`
- `docs/analysis/2026-12-01-rca-p8-powerd-battery-list.md`
- `docs/analysis/2026-11-30-ro-charging-haptics.md`
- `docs/analysis/annibale-hw-map.md`
- `docs/analysis/data/annibale.dts.gz`
- `docs/plan/2026-12-20-nonstandard-peripherals-design.md`
- `hackios-xnu-kernel/Mu-Silicium/Platforms/Xiaomi/annibalePkg/FdtBlob/sm8750-xiaomi-annibale.dtb`
- `annibale-backup/20261022-2355/charger.img.gz`
- `out/charge-drain-1130/mca-src/mca_qcom_subpmic_proxy.c`
- `out/charge-drain-1130/mca-src/mca_strategy_buckchg.c`
- `out/charge-drain-1130/mca-src/smb5-reg.h`
- MiCode `Xiaomi_Kernel_OpenSource` 提交 `f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea` 的 `drivers/power/supply/mca`
- `hackios-xnu-userland/ios26/rootfs/System/Library/CoreServices/powerd.bundle/powerd`
- `hackios-xnu-userland/ios26/rootfs/usr/libexec/batteryintelligenced`
- `hackios-xnu-userland/ios26/rootfs/usr/libexec/PowerUIAgent`
