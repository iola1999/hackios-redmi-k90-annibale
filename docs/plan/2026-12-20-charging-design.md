# K90 有线充电、快充与电池管理详细设计（2026-12-20）

适用范围为 REDMI K90 国行 annibale、XNU 12377 和 iOS 26.6.2（23G90）。跟进 [P8](../backlog/platform.md) 与[硬件图谱 §8](../analysis/annibale-hw-map.md)。原厂模块取自 OS3.0.303.0.WPKCNXM。版本与复核方法见 §13。

## 1. 目标与范围

**先修正 Buck 控制的状态确认、失效保护和功率报告。当前资料可用于实现和离线验证这些改动。真机升压、启用电荷泵（CP）和提高浮充电压仍有前置条件，见 §7.4 和 §10。**

| 决策 | 实现边界 | 依据 |
|---|---|---|
| 有线输入 | 先维持已确认的低压工作点。适配器能力、选中的供电合同、实测输入功率和电池净功率分别记录 | 数据来源和单位见 §4、§5、§9 |
| 充电器类型 | 保留 5 V 下 HVDCP 按 DCP 限流的逻辑。确认进入 9 V 档后才评估对应表项 | 小米 Buck 选择函数见 §7.3 |
| 电荷泵 | 识别实装芯片，再按驱动分支核对保护与故障退出 | 原厂驱动支持多个芯片，见 §3.2。`div_max_curr` 中的 `17600` 表示电池侧电流上限 17600 mA，不能据此请求 17.6 V |
| 高功率 | 对每种线缆、适配器、温度和 SOC 分别报告实测区间 | `max_power=100000` 是策略配置，`support_pps_100w=3` 在 Buck 节点。没有可用于承诺峰值或持续功率的实测 |
| 电池健康与充电上限 | 保持电量计容量来源。确认 `powerd` 向硬件下发限制的路径后再接入原生策略 | §4.5 已定位用户态调用点，§8 区分显示与物理状态 |
| 其他供电路径 | 旁路需独立核对 `smart_bypass_support` 的实际调用。OTG、反向快充和无线充电分别评估 | USB 角色见 [S8](2026-12-20-native-usb-design.md)。SE6 器件归属见 §3.6 |

## 2. 当前实现与实测边界

### 2.1 已实现

下文内核 C 文件均相对 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/`。

| 环节 | 当前行为 | 核对位置 |
|---|---|---|
| 电量计 | GPIO 模拟 I2C 依次读 8 个字。传输后恢复引脚。读到 `0xffff` 时再读一次，随后按字段范围校验 | `annibale_battery.c` 的 `gauge_word`、`sample` |
| 采样与通知 | 常规间隔 5000 ms，变化后 1000 ms 补采，CHGR 检查周期 500 ms，采样最小间隔 250 ms | `annibale_battery.c:948` 附近及 `battery_wait` |
| 供电与充电 | 依赖 ADSP 的 VBUS、类型和 CHGR 状态，并参考电池电流和 USB 链路。Buck 控制按温区、VBAT 和充电器类型计算 | `external_power`、`charge_status`、`charge_limits_for` |
| iOS | `annibale_battery_report` 发布 sysctl，`AnnibaleBattery::report` 更新 `IOPMPowerSource` | `annibale_battery_state.c` 与 `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBattery.cpp` |

历史结果见[批 29](../progress/2026-11-29-batch29-results.md)、[电源名单复测](../analysis/2026-12-01-rca-p8-powerd-battery-list.md)与[拔线复位分析](../analysis/2026-11-30-ro-unplug-reset.md)。`s2k` 插拔电脑和氮化镓 PD 充电器时，充电状态在 1 秒内更新。这个时延尚未覆盖漏通知、缺温或 GLINK 离线。

| 本地历史记录 `out/charge-drain-1130/trace-sdp1.log` | 同一行读数 | 能确认的行为 |
|---|---|---|
| 较早会话 `t=518.785` | 类型 11、首 PDO 3000 mA、VBUS 4871 mV、IBUS 241 mA、BQ −1056 mA | 类型与首 PDO 均无法确认升压，电池当时仍在放电 |
| 末次会话 `t=106.160` | SOC 16%、VBUS 4612 mV、IBUS 2287 mA、AICL 2300 mA、VBAT 3617 mV、BQ +1883 mA | 输入约 10.55 W，电池净充入约 6.81 W。只适用于当时的 Mac USB-A 口与 A 转 C 线 |
| 同一末次样本 | `w2006=374/0`、`2006=0/0/27`、`w2007=4470/0`、`2007=5340/0/30` | 写应答成功，读值与写入值不同。须另看电量计和实际浮充平台 |

日志按 `battery-trace start` 分会话。`20002` 等读项为值／结果码／年龄，`w2007` 等写项为请求值／结果码。末次样本的 `2027=-1958` 与 BQ 电流方向相反，交叉校验前要确定各自的符号和采样时刻。

### 2.2 实现缺口与优先级

1. **优先处理保护失效。** 采样缺温时可能沿用上次限流，发送前就更新 `applied`，响应没有匹配 `seq`。改法见 §5.4、§6。
2. **复核电脑口限流。** 现行 SDP 上限高于小米表。P8 已记录该线被 PMIC 判为不合规。新策略需独立验证端口和线缆可用电流，见 §7.3。
3. **补齐实测数据。** 当前内核只保留首 PDO 的电流，常规采样也没有 IBUS。适配器电流由电压和主机链路估算，见 §4.2。
4. **高压与电荷泵待验证。** 当前电池路径未驱动 SC／SY、未主动发出固定 PD 或 PPS 请求，也没有完整热等级和双 NTC 保护。ADSP 在各类适配器下能自行完成哪些协商，仍需协议记录。

## 3. 硬件与设备树事实

### 3.1 充电器拓扑

当前 AP 通过 ADSP 的 `PMIC_RTR_ADSP_APPS` 通道收发 MCA 消息，通过 SPMI 观察 CHGR 状态。`charger_pd` 是 DTS 中的保护域。板级配置和协议记录尚未给出所有适配器的协商归属。

| 项 | 值 | 来源 |
|---|---|---|
| PMIH010X | SPMI slave 7，`qcom,pmih010x@7` | 合并 DTS `qcom,pmih010x@7` |
| CHGR 块 | SPMI PPID `0x726`，`BATTERY_CHARGER_STATUS_1` 寄存器 `0x06`，状态位 `2:0` | `annibale_battery.c:81` |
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

`mca_platform_cp` 节点为 `status="ok"`，`cp-dir-list="cp_master"`，`cp-num=1`。`mca_platform_loadsw`、`mca_platform_wireless` 均为 `disabled`。这确认 AP 侧 MCA 预期控制 1 路电荷泵。

#### 原厂驱动的识别分支

`modules.alias` 把 `sc8585_master` 匹配到 `sc8581_sy6541.ko`。以下地址是该模块的 `.text` 偏移。板上芯片 ID 尚无本机读数。设备树中的 7 位从地址与芯片 ID 寄存器地址恰好都写作 `0x6e`，两者分属 I2C 的地址阶段和命令字节。

| 位置 | 反汇编结果 | 对实现的约束 |
|---|---|---|
| `sc8581_probe` 的 `0x72c` 起 | 部分 HWID 组合会把 client 地址改为 `0x6f`。`0xa7c` 准备 GPIO 高电平，`0xaa8` 起等待 400 ms 后进入识别 | 先核对本机 HWID、GPIO 和供电。原厂 probe 有写操作，不能作为只读查询执行 |
| `is_sy6541_cp` 的 `0x6a50`、`0x6a58`，probe 的 `0xab4` | SMBus Read Byte Data 读寄存器 `0x6e`，值 `0x46` 进入 `sy6541_probe`。负返回走错误分支 | 读取失败应报告未知，保持低压 |
| `0xb00`、`0xca4` 至 `0xd00` | SC 路径再次读 `0x6e`，`0x61`、`0x81`、`0x85` 分别选内部类型 1、2、3 | 不同 ID 分开验证保护、模式和遥测 |
| `0xd90`、`0xd98` | SC 路径将 `0x2002` 传给 `request_threaded_irq`，按 Linux 标志为下降沿与 ONESHOT | XNU 须核对 GPIO68 空闲电平、故障锁存和清除方式。IRQ 只唤醒工作线程 |
| `sc8581_chg_ops` 与 `sy6541_chg_ops` | 数据段偏移分别为 `0x170`、`0x370`。使能查询分别在 `0x4044` 读 `0x0b[7]` 和 `0x40e4` 读 `0x0a[1]`。模式查询 `0x49bc`、`0x4a78` 均取 `0x0e[2:0]` | 查询值要与 ADC 电流、故障状态一起判断。模式码需按芯片映射 |
| `0x3fd0`、`0x3fd4` | SC 的回调调用 `sc8581_enable_charge` 后把返回寄存器清零 | 复用协议时保留底层错误，单凭上层成功返回无法确认开关状态 |

`ops_cp_set_mode` 分别调用 `0x2d48` 和 `0x7664`。SC 分支配置多组保护寄存器。上表中总线阈值按 DTS 原序列列出，尚不能跨芯片套用数组下标。实际可用输入必须低于相应保护边界，并满足端口合同和线缆限制。

### 3.3 BQ27Z561 电量计

| 项 | 值 |
|---|---|
| 节点 | `bq27z561_standlone@55`，`compatible="ti,bq27z561_master"` |
| 地址 | `0x55` |
| 总线 | QUP1 SE5 `i2c@a94000`，GPIO52（SDA）／GPIO53（SCL） |
| 设计容量 | `bq,charge-full-design=0x1b80` 为 7040 mAh，`strategy-fg` 国行值 `0x1bbc` 为 7100 mAh。发布值取电量计 `0x3c`，见 §8 |
| 备用 QBG | SPMI PPID `0x24c`，`0xa0/0xa1` 电压、`0xa4/0xa5` 电流、`0xb0` SOC，缺少温度 |

### 3.4 `charger` 分区

本机备份 `annibale-backup/20261022-2355/charger.img.gz` 解压为 1,048,576 字节，共 9 个非零字节。下表按小端 32 位读取。字段名称按参考头文件 `charger_partition_class.h` 和 `charger_partition.c` 的块地址算法解释，`PART_BLOCK_SIZE=0x1000`。

| 偏移 | 备份值 | 对应字段 |
|---|---:|---|
| `0x00` | `0x20240725` | `magic` |
| `0x04` | 2 | `version` |
| `0x08` | 1 | `initialized` |
| `0x0c` | 1 | `avaliable`，沿用源码拼写 |
| `0x1000` | 2 | `INFO_1.power_off_mode` |
| `0x1004` | 2 | `INFO_1.zero_speed_mode` |

`charger_partition.ko` 可见上述两个模式名。值 2 的具体业务含义待核。没有依据将该分区列为 PD 认证前提。参考驱动的 `charger_partition_alloc` 会改写可用标志，复查仅解析已有备份，运行时无需访问该分区。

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
| 最大温升速率 | `max_temp_increase_rate = 4`（°C/s），计算与组合条件见 §7.5 |
| 初始周期 | `monitor_interval = 1000` ms，参考驱动在线或 OTG 时取 1000 ms，离线取 5000 ms |

### 3.6 SE6 升压旁路与无线充电

SE6 `i2c@a98000` 上的 `hl7603@77` 配置 `vout_threshold=0xd7a`（3450 mV）。原厂 `modules.alias` 指向升压旁路驱动 `hl7603.ko`。公开参考驱动 `boost_ic/hl7603/hl7603.c` 支持按面板通知切换阈值。K90 两份树均未设置 `support_hbm`，原厂模块在这个条件下跳过 HBM 切换。实际负载待核。寄存器换算、模块分支与验收见[外设设计 §9](2026-12-20-nonstandard-peripherals-design.md#9-供电与音频功放)。

两份树中 `mca_platform_wireless`、`mca_strategy_quick_wireless_class`、`mca_strategy_basic_wireless_class`、`mca_strategy_wireless_revchg_class` 都是 `disabled`。`support-wls` 和 `support_wireless` 均为 0。当前板级配置未启用无线充电。SC96281／NU1652 的 FOD 参数只说明树中包含异物检测配置，无法确认实装器件或批次。

### 3.7 热区与 ADC

按 `annibale.dts.gz` 解压后的 `thermal-sensors` 解析。两个热区都引用 `vadc@9000`（phandle `0x655`，`qcom,spmi-adc5-gen3`）。合并树应重新解析 phandle。

| 热区 | 通道 | 不可省略的配置 |
|---|---|---|
| `conn_therm` | `0x747`，`pmih010x_usb_therm` | `qcom,adc5-gen4`、`qcom,hw-settle-time=0xc8`、ratiometric、1:1 预分频 |
| `conn_therm2` | `0x14b`，`pm8550_conn_therm2` | ratiometric、1:1 预分频，单独校验转换表 |

[温控设计](2026-12-20-thermal-clpc-design.md)的系统温度服务与充电保护共享有效传感器输入。板温来源、两路 NTC 转换和时效均需核对。充电保护在内核执行，不依赖用户态 `thermalmonitord` 是否运行。

## 4. iOS 26.6.2 原生契约

### 4.1 `IOPMPowerSource` 准入与状态

[P8 静态分析与实测](../analysis/2026-12-01-rca-p8-powerd-battery-list.md)确认，`powerd` 的 `0x100009bf4` 检查 `BatteryInstalled` 为真及两个容量键存在。`0x100009b64` 收到 `BatteryStatusHasChanged` 后会重读。首个有效样本到达之前存在缺键窗口，后续可以恢复。

| 键 | 类型 | powerd 用途 |
|---|---|---|
| `BatteryInstalled` | bool | 准入条件，必须为 true |
| `CurrentCapacity` | number | 准入条件，当前显示的百分比 |
| `MaxCapacity` | number | 准入条件，当前固定 100 |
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

现行 `annibale_battery.c:1068` 在 `VBUS ≥ 8 V` 时估 3000 mA，其余情况下仅在主机链路有效且电池电流 ≤50 mA 时估 500 mA，否则估 2000 mA。没有有效 VBUS 时还会代入 5 V。`AnnibaleBattery.cpp:236` 将 mV 和 mA 相乘后按 `(mV × mA + 500000) / 1000000` 取整为 W。估算可能偏高或偏低。

| 键与 23G90 调用点 | 设计约定 |
|---|---|
| `AdapterVoltage`、`Current`、`Watts`。`batteryintelligenced` 分别在 `0x100023af4`、`0x100023b30`、`0x100023b6c` 引用 | `IOPM.h:649`、`653`、`656` 定义实际键名。协议明确且当前档位已确认时发布同一档的 mV、mA 和整数 W。乘法用 64 位。字段缺失时先验证原版消费者对缺键的行为 |
| `AdapterDetails`、`AdapterPowerTier` | `0x100021a14` 取详情和档位。`0x1000107d0` 调用该函数，比较返回对象的数值与 1，再进入 `0x100010818` 的慢充日志分支。还有前置条件，不能仅用瓦数预测慢充 UI |
| `FamilyCode`、`IsWireless` | 复用 `family_code` 的输入枚举，先转换 `xm_charger_type`，不直接传原始编号。有线为 false |

`0x1000240d0` 附近另有电压、电流估算瓦数的日志。缺少档位时系统能否自动归类仍需验证。重新协商期间清除旧合同，保留真实插线状态。新合同未知时省略未经确认的功率和档位，单测断言不会沿用上次值。瞬时功率仅进诊断，避免满电后因电流降低而改变电源标称能力。

### 4.3 电池健康

`batteryintelligenced` 在 `0x10001a174`、`0x10002136c`、`0x100023848` 引用 `NominalChargeCapacity`。`powerd` 也在 `0x10000fe28` 等位置引用。仅凭读取点无法确定设置页最大容量的公式，沿用 §8 的字段来源。

### 4.4 充电提示音与界面

`powerd` 的 `0x10000a584` 生成电源描述。SpringBoard 还要检查 `shouldPlayChime` 等条件，见[充电触感分析](../analysis/2026-11-30-ro-charging-haptics.md)。分别记录电源列表、锁屏和提示反馈。合同变更、热停充和恢复都要检查有无重复插线事件。

### 4.5 充电上限与暂停

以 23G90 未加运行时偏移的地址复核。可执行文件用 `otool -tvV` 跟踪调用，`__cfstring` 的数据指针与 `__cstring` 交叉核对。缓存内的 IOKit 用 `dsc.py` 查导出、反汇编和字符串引用。

| 组件 | 已确认的调用或字段 | 能判断的范围 |
|---|---|---|
| `PowerUIAgent` | `0x100000e84` 引用 `DeviceSupports80ChargeLimit` | 存在能力判断，当前设备返回值待核 |
| `batteryintelligenced` | `0x100022628` 调用 `IOPSCopyBatteryLevelLimits`，`0x100037584` 起有字典类型、Owner 和上限检查失败日志 | 消费限制列表 |
| IOKit | `IOPSLimitBatteryLevelRegister` 在 `0x197ef935c`，`Cancel` 在 `0x197ef95e0`，`IOPSLimitBatteryLevel` 在 `0x197ef9854`，`IOPSCopyBatteryLevelLimits` 在 `0x197ef9bb0` | 四条路径引用 `com.apple.iokit.powerdxpc` 和 `chargeSocLimit`。写入与查询分别见 `0x197ef9a78`、`0x197ef9cb8` |
| `powerd` | `0x100005d08`、`0x100032ec0`、`0x10003460c` 引用 `chargeSocLimit`。`0x100012c68` 引用 `Charging On Hold`。`0x100044d34` 调用 `IOPSLimitBatteryLevel`，附近日志属于 Wombat | 用户态存在多种策略。尚未证实设置页动作走 Wombat 路径 |

2026-12-26 通过 `otool -tvV` 已确认 `powerd` 对 `chargeSocLimit` 的硬件下发路径（`0x100033a50` 至 `0x100033bc4` 调用 `0x100062688` 与 `0x1000627c4`）：

- 打开 `AppleSMC`（`type=1`），经 selector 0、2、1 发送 `0x50` 字节 `SMCKeyData_t`，启动探测（`0x100017ca4`）先查键 `'CHLS'`（`0x43484c53`）的 `cmd=9` 与 `cmd=5`，下发限制时再执行 `cmd=6`（`kSMCWriteKey`）写入 2 字节载荷。
- 启用限制时 `byte[0]` 为目标 SOC、`byte[1]` 为 `(noChargeToFull ? 2 : 0) | drain`，关闭或触发缓解时写 `{0, 0}`。`AnnibaleSMC.cpp` 现已兼容 `0x50` 与 `0xA8` 双尺寸并实现 root 写校验与 `'CHLS'` 锁外唤醒回调，经 `annibale_battery.c` 接入策略限制（达上限时停充并保持 `INPUT_SUSPEND=0` 外部直供）；23G90 用户态 `supports-lotx`／`PowerUI` 开关链核验见 [Wave 3 充电分析](../analysis/2026-12-27-wave3-charging-chls-and-probes.md)。`0x10001bf48` 的 `ChargeInhibit` 与 `BCDC` 路径仍待单独核对。

确认前保留原版决策。实现时上限只能收紧允许充电的条件，取消后必须重新计算所有保护。不要自行指定 SOC 回差，也不要用 `NotChargingReason` 推断锁屏文案。

## 5. MCA 协议与属性表

### 5.1 帧格式

| 方向 | 字段 | 说明 |
|---|---|---|
| AP → ADSP | `owner=0x800a` | MCA 固定 owner |
| AP → ADSP | `type=1` | 请求 |
| AP → ADSP | `opcode` | `1=BAT_INFO` 读，`2=CHG_CTRL` 写 |
| AP → ADSP | `property` | 属性 ID |
| AP → ADSP | `seq` | 递增事务号 |
| AP → ADSP | `data[256]` | 写入值。读请求全零 |
| ADSP → AP | `owner=0x800a` | 固定 |
| ADSP → AP | `type=1` | 响应 |
| ADSP → AP | `opcode` | 与请求一致 |
| ADSP → AP | `property` | 与请求一致 |
| ADSP → AP | `result` | 0 成功，非 0 保留原始错误值 |
| ADSP → AP | `seq` | 与请求匹配 |
| ADSP → AP | `value[256]` | 成功读响应的有效载荷 |

请求长 276 B，响应长 280 B。头字段按小端 u32 排列，读请求的 256 B 数据区清零。原厂 `mca_adsp_glink.ko` 的 `0xd08` 至 `0xd3c` 校验长度、返回码和偏移 `0x14` 的序号，再从 `0x18` 复制 256 B。现行 XNU 收到至少 36 B 的应答时只复制前 9 个字，按属性更新缓存，没有校验序号。

### 5.2 充电相关属性

下表只列本设计用到的字段。R 为读，W 为写。宽度指载荷内的有效字节数。原厂路径与当前 XNU 用途分开列出，后者见 `annibale_battery.c:106` 至 `:156`。

| ID | 属性 | 方向与宽度 | 语义与限制 |
|---|---|---|---|
| `0x2001` | `CHG_STATUS` | R4 | 0 inhibit、1 trickle、2 precharge、3 fullon、4 taper、5 terminate、6 pause、7 disable |
| `0x2002` | `CHG_TYPE` | R4 | 只记录 DSP 原值，选表用 `0x2000c` |
| `0x2003` | `ENABLE_CHARGING` | W1 | Buck 充电使能，0 关闭、1 开启 |
| `0x2005`、`0x2006` | `CHARGE_CURRENT`、`TERM_CURRENT` | W4 | 电池侧 ICHG 和补偿后 ITERM，mA |
| `0x2007`、`0x2008` | `TERM_VOLT`、`INPUT_CURR_LIMIT` | W4 | 浮充 mV、输入 ICL mA。前四项可见历史诊断读值，读写差异见 §2 |
| `0x2019` | `INPUT_SUSPEND` | W1 | 1 挂起输入。与停止给电池充电分开处理 |
| `0x2015`、`0x2029` | `USB_AICL_CONT_THD`、`AICL_STATUS` | R4 | 现有 trace 包含两项。AICL 反映输入限流，不提供线缆额定能力 |
| `0x2026`、`0x2027`、`0x202a` | `PACK_VBAT`、`PACK_IBAT`、`PACK_TBAT` | R4 | 诊断用。温度比例和电流方向待按本机校准 |
| `0x20001` | `USB_ONLINE` | R4 | 仅诊断，不能单独改变插拔状态 |
| `0x20002`、`0x20004` | `BUS_VOLT`、`BUS_CURR` | R4 | µV、µA，实际输入功率见 §9 |
| `0x2000c` | `USB_REAL_TYPE` | R4 | `xm_charger_type`，§7.3 按枚举选表 |
| `0x201c` | `CP_STATE` | W1 | 原厂 `mca_qcom_subpmic_proxy.ko:0xa94` 查询 `platform_class_cp_get_present`，`0xabc` 至 `0xac4` 写在位布尔值。使能另走芯片驱动 |
| `0x21011` | `PDOS` | R84 | 最多 7 项，每项 12 B，见 §5.5 |
| `0x21017`、`0x21018` | `SELECT_PPS_PDO`、`FIXED_PD_VOLT` | W4 | 原厂协议编码见 §5.5，XNU 当前未发出 |
| `0x2011` | `QC_VOLT` | W4 | 参考 `qcom_subpmic_set_qc_volt` 的 QC 路径。PD 调压另有接口 |

### 5.3 通知

| 值 | 名称 | 用途 |
|---|---|---|
| 0 | `USB_TYPE` | 插拔或类型变化 |
| 2 | `CHARGE_TYPE` | 充电类型变化 |
| 3 | `ENABLE_BOOST` | 升压／OTG 状态 |
| 4 | `LPD_STATUS` | 液体检测 |
| 5 | `PLATE_SHOCK` | 参考驱动的 PLATE_SHOCK 事件，具体故障含义待核 |
| 6 | `CC_SHORT_VBUS` | CC 短路到 VBUS |
| 7 | `PPS_PTF` | PPS 过温保护 |
| 8 | `SINK_PWR_SUSPEND` | 受电挂起 |
| 9 | `CP_REVERT` | 电荷泵回退 |
| 10 | `OTG_CP_CONFIG` | OTG 电荷泵配置 |
| 11 | `SBU_LPD` | SBU 液体检测 |

通知编号取自 `mca_qcom_subpmic_proxy.c:93`，本机各事件的具体载荷尚待验证。原厂通知为 `type=2`，属性位于偏移 12，数据从偏移 16 开始。XNU 也接受 16 B 的短通知。短通知只触发重采，缺失的值不能解释成解除保护。`PPS_PTF`、`CP_REVERT` 等必须同时检查通知值与协议状态。`annibale_pmic_glink_rx` 当前只保留最后一项，连续通知可能覆盖事件。

### 5.4 请求确认与会话边界

- 常规采样只读 VBUS、CHGR、真实类型和 PDO。内存功率采样再读 IBUS，trace 才遍历 `MCA_KEPT`。`mca_recent` 的窗口为 12 秒。`sample` 先按上轮类型和首 PDO 计算限流，再发本轮查询。
- `annibale_adsp.c:616` 的 `adsp_pmic_glink_tx` 入队后执行 10 次 200 µs 等待并轮询 RX。返回 0 只能确认发送路径成功。`pmic_glink_poll_and_control` 在发送前更新 `applied`，同值每三次采样再发一次，对失败写没有逐项确认。
- 拟在发包前登记当前连接代次、属性、操作、序号与截止时间。应答要求 owner、类型、长度、操作、属性、序号都匹配，`result=0` 才更新成功值和时间。非零结果、短帧、迟到和重复分别计数。失效时不刷新旧值时间。
- 连接代次属于本地状态，不在协议上发送。拔出、通道重建或角色变化时使 pending、旧合同、写确认和 PDO 同时失效。序号跨重连继续递增，防止迟到包命中新请求。热保护独立保存，重插后也须满足恢复条件。
- `annibale_pmic_glink_set_tx` 当前会清空 MCA 缓存和 `applied_set`。需要验证掉线时是否有回调，缺失时由超时判离线。参考 `mca_adsp_glink.c` 的 250 ms 仅用于初始宿主超时测试，真实时限需测量响应分布和保护要求。

### 5.5 PD 能力与请求

`qcom_adsp_pd_protocol.ko:0xa2c` 至 `0xa48` 计算 `count × 12`。`mca_protocol_pd_class.ko` 的 `0x19c4` 和 `0x1ce0` 传入 7。参考 `protocol_pd_class.h` 的 `struct pd_pdo` 依次为三个 32 位整数 `min_volt`、`max_volt`、`max_current`，单位 mV、mV、mA。

1. 完整响应从 `0x18` 起取 84 B。按原始序号保存，不把空槽压紧后当作 PD 对象位置。全零跳过，电流非正、电压非正或上下限颠倒时拒绝用于协商。
2. 参考 `mca_protocol_pd_class.c:681`、`:813` 将非零等压项作为固定档，变压项作为 PPS 候选。还需确认协议、线缆能力、当前角色和保护状态。首 PDO 的电流仅供低压规则使用。
3. 原厂 `qcom_adsp_pd_protocol.ko` 的 `0x84` 至 `0xb8` 对应 PPS 载荷 `(mA / 50) | ((mV / 20) << 16)`，采用整数除法。`0x188` 至 `0x198` 对应固定档 mV。编码前按协议步进检查上下界，不能靠截断进入范围。
4. 请求、应答和供电合同分别记录。须有选档确认及同会话 VBUS 观测，才能使用新档的限值。`verify_process` 期间参考驱动可能跳过固定档写入并返回成功。没有可验证的协商结果时不升压。

## 6. 架构与模块拆分

保留一个电池线程、一个 MCA 发送者和现有发布入口。复用 `annibale_battery_power.inc` 与 `annibale_battery_trace.inc`，免去第二套采样与诊断工具。`annibale_battery.c` 已超过仓库新文件行数上限，先分离有明确边界的策略与传输，保留原函数名以兼容现有宿主测试。

| 责任与建议位置 | 输入与输出 | 约束 |
|---|---|---|
| `annibale_battery.c` 的 `sample`、`battery_wait` | 同次 BQ、QBG、CHGR、VBUS、IBUS、类型和时间戳，各字段带有效标志 | BQ 与 CP 共用 SE5，同一线程串行访问，退出路径恢复 GPIO。不要在 IRQ 或 GLINK 收包锁内访问 I2C |
| `annibale_charger_mca.inc` | 复用 `pmic_glink_state`，新增待确认事务及失效原因 | 锁内只登记、匹配和复制。先登记再解锁发送，发送可能同步进入 RX。等待期间须有 RX 进展，超时允许保护动作抢先 |
| `annibale_charger_policy.inc` | 输入有效样本、上一温区与保护锁存、已确认合同，输出目标限值、允许动作和限制原因 | 纯计算，毫安与微安只在边界转换。保护状态不得被普通定时重写覆盖 |
| `annibale_charger_cp.c` | 仅在确认芯片后加入，返回识别结果、模式、开关状态、故障和 ADC 样本 | 每项操作返回错误及有效性。断开、退出、睡眠或故障时验证关断与母线恢复 |
| `annibale_battery_state.c` 与 `AnnibaleBattery.cpp` | 对同一份已观测状态生成 sysctl 和 IOKit 属性 | 变更跨 C／C++ 传递的 `annibale_battery_state` 时核对两端声明、`size` 和偏移。目标值与实际值分开 |

**写入事务。** 既有限值下发顺序为可选暂停、VTERM、ITERM、解除输入挂起、ICL、允许时 ICHG、最终使能。拟调整为以下步骤。

1. 计算目标前处理断开、过温、过压和失效输入。需要停充时先撤销待执行的启用动作。只在输入故障要求隔离时才挂起输入，普通 SOC 暂停保留外部供电。
2. 首次配置、FV 或 ITERM 变化时先确认暂停。降低电流上限优先于放宽。任一步拒发、超时或结果非零时中止后续放宽操作，记录失败的属性和序号。
3. 同一代次的所有必要写入成功后，再检查温度、故障、供电角色和目标版本。满足条件才解除允许解除的挂起、最后使能。收到最后应答才更新已确认目标。定期刷新也走同一规则。
4. 用下一次 CHGR、电流和电压验证物理效果。若连停充命令也未确认，记录保护未确认，禁止重新使能或切换路径。高功率运行需先证明 AP 或 ADSP 失效时仍能独立切断。

## 7. 充电策略

### 7.1 供电与充电判断

保持现有判定顺序并加会话隔离。`external_power` 先查同轮类型 0 且 CHGR 7 的拔线组合，除非同轮 VBUS 大于 4,000,000 µV，否则判掉线。接着依次检查电池电流 ≥50,000 µA、同轮或近期 VBUS、DWC3 主机链路。单独的状态 7 也可能发生在调整 FV 时。

`charge_status` 在外接电源存在时优先采用 CHGR 1 至 4，状态未知时用电池正向电流判断。电源弱于系统负载时可同时观察到充电器工作和电池净放电。CP 路径开启后需要额外使用本机对应的开关状态、故障位和有效电流，防止 Buck 暂停导致误报。

### 7.2 拟议状态机

保护优先于普通调节。拔线立即作废旧合同，锁存故障仍按独立条件解除。`TAPER` 和 `FULL` 由实际充电阶段派生，不重复维护一套充电开关。

| 状态 | 进入与动作 | 离开条件 |
|---|---|---|
| `DETACHED` | 确认拔线，撤销未完成的升压与使能，失效旧输入和供电详情 | 新供电会话进入 `QUALIFY` |
| `QUALIFY` | 重新采样，校验角色、温度、类型、输入和芯片状态。缺条件不放宽限值 | 确认低压与保护有效后进 `BUCK` |
| `BUCK` | 运行 §7.3，电流限值按输入侧和电池侧分别取最小值 | 只有 §7.4 条件全部满足才可申请 `NEGOTIATING` |
| `NEGOTIATING` | 冻结普通刷新，核对协商者和选档结果。实际母线与确认合同必须一致 | 固定档通过后回对应 Buck 档。可调档通过且 CP 条件成立才进 `CP_ACTIVE` |
| `CP_ACTIVE` | 逐次核对电压、电流、温度、模式、故障和协议保活 | 正常降档经 `EXIT`，保护触发则立即进入 `HOLD` 或 `FAULT` |
| `EXIT` | 依芯片流程降流、关断并验证，恢复低压合同和有效 VBUS | 全部确认后回 `QUALIFY`，无法确认则 `FAULT` |
| `HOLD` | SOC 上限、热停充或缺温时停止充电，按供电实况发布 | 所有停充原因均解除才回 `QUALIFY` |
| `FAULT` | 短路、硬件保护、关断未知、关键链路失效时撤销使能和升压，记录原因 | 原因清除且重新确认关断和安全母线后才能重新识别 |

### 7.3 Buck 路径

下表为国行 `mca_buckchg_jeita.jeita_para` 的初始上限，温区左闭右开。当前 `charge_band_for` 仅在往较宽松的中间温区移动时保留回差。保留上一次温区作为输入，切入更严格的温区立即生效。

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

- 低温四档在 VBAT >4200 mV 后，电池侧上限依次改为 535、1032、1376、6880 mA。同档要降至 <4150 mV 才切回。换档时按当前电压重选。
- 普通档 ITERM 加 `pmic_iterm_compensation=30`，当前实际发送 374 mA。ICHG 取温区与类型上限的较小值。ICL 单独受输入规则约束。
- 48 至 55°C 档的 3440 mA 只是上限。FV 为 4070 mV，VBAT ≥4050 mV 锁存热停充。同档仅在 VBAT <3920 mV 解除。温度回落到 46°C 仍可能留在热档，低于 46°C 才离开。低于 −9°C 或达到 55°C 时停充。
- 现行软件 OVP 在 VBAT >4545 mV 锁存，在 ≤4480 mV 解除，所有温区生效。禁止用 CP 硬件 OVP 代替软件保护。

以下是 Buck `jeita_para_ffc` 原值，仅用于审核 FFC。现行 XNU 走普通表。

| 温度区间 °C | 电流 mA | 浮充 mV | 终止 mA |
|---|---:|---:|---:|
| 18..23 | 12400 | 4543 | 1445 |
| 23..35 | 17600 | 4543 | 2339 |
| 35..40 | 17600 | 4543 | 2890 |
| 40..48 | 17600 | 4543 | 3371 |
| 48..55 | 3440 | 4070 | 344 |
| ≥55 | 0 | 4070 | 344 |

下表列出小米类型配置和 XNU 的 SDP 例外。**HVDCP 四行只在 9 V 档适用。** 原厂 `mca_strategy_buckchg.ko` 在 `0x1490` 至 `0x14b4` 比较类型范围与 `0x2328`（9000 mV）。类型 5 至 8 且电压档位非 9000 时，`csel` 选择类型 3（DCP）。与参考 `mca_strategy_buckchg.c:1763` 附近的分支一致。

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

- `charge_inputs` 中四个 HVDCP 项的 1500／2000 mA 符合 5 V 分支。测试应分别输入同类型的 5 V、9 V 和未确认电压。类型变化本身不能切到 9 V 限流。
- 小米 SDP 表为 500／500 mA。内核 `d86250f9` 为解决特定 Mac 口净放电改为 2500／3000 mA。拟改为按已验证端口预算、线缆能力和设备上限取小。缺少独立供电许可时不提高标准 SDP 预算，枚举前与挂起时另受 USB 状态约束。低功率口净放电应如实报告，AICL 与 CC 声明不能单独作为增流许可。
- 当前 PD 类 ICL 取 `min(1600, 首 PDO 电流)`，无正值用 500 mA。后续按本会话已确认档位限流。来源未知时按 `XM_UNKNOWN` 处理，先清除旧的高电流预算。

QC 上限来自 `mca_strategy_quick_charge`，只作协议检查。

| 路径 | VBUS 上限 | IBUS 上限 | IBAT 上限 |
|---|---:|---:|---:|
| QC3 | 9500mV（`qc3_max_vbus_limit`） | 2500mA（`qc3_max_ibus_limit`） | 5000mA（`qc3_ibat_max_limit`） |
| QC3+（`qc3p5`） | 10000mV（`qc3p5_max_vbus_limit`） | 2200mA（`qc3p5_max_ibus_limit`） | 4400mA（`qc3p5_ibat_max_limit`） |

### 7.4 CP 快充路径

**以下是原厂行为和宿主验证顺序。实机写入需先完成 §10 的保护与型号核验。**

1. 核对实际芯片 ID、驱动分支、每个模式对应的保护数组下标、ADC 比例、独立关断能力和 IRQ 清除语义。单独记录在位、使能、实际电流。`CP_STATE` 只同步在位。
2. 检查当前角色、电池型号、温区、母线范围、协商能力和热预算。`mca_strategy_quickchg.c:1357` 的 `min_vbat=3000`、`max_vbat=4480` 是电压准入检查。`en_buck_parallel_chg=1` 还要求核对两条充电路径的总电流预算。
3. 原厂 `mca_strategy_quickchg.ko` 的 `mca_quick_charge_open_path` 从 `0x937c` 开始。`0x93c8` 至 `0x93f0` 配置 ADC 和模式，`0x945c` 从 CP 读取电池电压。`0x94c8` 使用乘加计算目标，`0x94d8` 调用适配器接口。`0x9514` 才调用 CP 使能，`0x9598` 至 `0x95d8` 复查母线电流、电池电压、母线电压和使能状态。
4. 参考实现初始计算为 `VBAT_mV × ratio + delta_volt_mV`。按 DIV1、DIV2、DIV4 顺序，`div_delta_volt` 为 300、300、600 mV，`div_max_curr` 为 5000、12000、17600 mA。参考函数 `mca_quick_charge_select_cur_work_mode` 结合适配器能力选择模式。候选值超出已确认协议、电池或器件范围时拒绝该模式，不尝试固定高压代替调节。
5. 拟在启用前确认本型号保护已生效，协商结果和 VBUS 均满足条件。进入运行态后检查电流调整、死区、过温、掉线和硬件故障。任一步失败都停止升压。缺少可靠关断读数时停在 `FAULT`，不能直接切回 Buck。

国行 `mca_strategy_quick_charge.batt_para_atl` 和 `batt_para_lwn` 的温区主表普通档如下。禁充区电流为 0。`mca_quick_charge_batt_para_gbl` 独立存放全球版。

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

以下保留国行 LWN 的 `ffc_para_lwn_*` 原始数组，供离线核对。

- `ffc_para_lwn_18_23 = "4250", "12400", "10320", "4500", "10320", "8256", "4543", "8256", "1445"`
- `ffc_para_lwn_23_35 = "4190", "17600", "12400", "4290", "12400", "10320", "4500", "10320", "8256", "4543", "8256", "2339"`
- `ffc_para_lwn_35_40 = "4190", "17600", "12400", "4290", "12400", "10320", "4500", "10320", "8256", "4543", "8256", "2890"`
- `ffc_para_lwn_40_48 = "4190", "17600", "12400", "4290", "12400", "10320", "4500", "10320", "8256", "4543", "8256", "3771"`

`mca_strategy_quickchg.ko:0x41e8` 传入每组 3 项，`0x4238` 处步长 12 B。参考 `mca_quick_charger.h:170` 至 `:210` 和 `mca_strategy_quickchg.c:3834` 将三元组解释为电压、最大电流、最小电流。末组最小电流、Buck 的 ITERM 和 CP 退出条件分别处理。

- 参考 `mca_strategy_quickchg.c:4084` 通过 `platform_fg_ops_get_batt_cell_info` 取得电芯名称再选表。XNU 当前八字采样未提供该名称。未知电芯保持普通 Buck。
- 23 至 35°C 的普通档第一个电压点，ATL 为 4250 mV，LWN 为 4190 mV。FFC 第二点分别为 4350 和 4290 mV。40 至 48°C 的末组第三项分别为 3302 和 3771 mA，同温区 Buck FFC 表为 3371 mA。禁止混用。
- 参考 `mca_strategy_buckchg.c:2268` 的 FFC 开启检查包括 PPS、SOC <95%、未处于 fastcharge、温度 20 至 48°C 和 `batt_auth`。该函数另用 `allow_start_ffc_batt_soc_thr` 检查退出。温区表从 18°C 有 FFC 数据，CP 在 48°C 对应电流为 0，必须同时满足各路径条件。
- DTS 还配置循环次数降额、`drop_fv_cycle`、`drop_fcc_para`、`enable_cp_para` 和 `vstep_para`。在确认电芯与老化策略、并充、终止和 OVP 联动前，FFC 表只用于宿主数据比对。

### 7.5 热限流

#### 双 NTC 防烧

参考 `mca_connector_antiburn.c:162`、`:260` 与原厂 `mca_connector_antiburn.ko` 的 `connector_antiburn_monitor_workfunc`。`0xcec`、`0xd5c` 按时间差做有符号除法，`0xdc0` 至 `0xddc` 选较热一路对应的速率，比较温度下限为 25°C。`0xe38` 至 `0xe8c` 是触发分支，`0xe90` 至 `0xebc` 为恢复分支。

1. 每路独立保存上次温度与单调时间。参考实现把毫摄氏度转为整数 °C，速率为 `Δ°C × 1000 / Δms`。首采、断采、恢复后和时间差无效时重新建立基准，不用零速率解除保护。两路等温按参考逻辑取第一路。
2. 设 `T` 为较热接头温度，`R` 为同一路速率，`B` 为板温。保护已启用且未锁存时，先确认 `CID` 和 `USB_ONLINE` 至少一项为真。此时下表前三项任一成立即触发保护。原厂触发后涉及输入隔离和 MOS 控制，电平与恢复路径需在本机独立验证。

| 条件 | 动作 |
|---|---|
| `T ≥ 65°C` | 进入防烧保护 |
| `T ≥ 60°C` 且 `B ≤ 50°C` | 进入防烧保护，板温比较方向见 `0xe54` 的 `b.le` |
| `T ≥ 35°C` 且 `R ≥ 4°C/s` | 进入防烧保护 |
| 已触发、`T < 55°C`、`R < 4°C/s`、无 OTG、无 CID | 原厂允许解除锁存。拟先回 `QUALIFY`，重新校验所有保护 |

缺任一路 NTC、板温、角色或速率可信度时，禁止进入高功率和自动解除防烧。保护动作必须抢先于 Buck 的 `INPUT_SUSPEND=0` 刷新。只有能验证隔离效果和恢复路径后才允许控制 PM8550 GPIO9。

#### 有线热表

`mca_charger_thermal.ko:0x1538` 至 `0x1544` 使用 `(level − 1) × 40` 字节定位一行，`0x1934` 起按 `0x1980` 掩码处理类型 7、8、11、12。`0x19d4` 起单独处理零档与输入两列。列名按 `mca_charger_thermal.h:34` 和 `mca_charger_thermal.c:714`，以下单位 mA。

- 列 0、1 为 Buck 5 V、9 V 输入上限。列 2、3 为相应电池充电上限。列 4 至 9 依次为 DIV1 单／多、DIV2 单／多、DIV4 单／多。当前每行后六列相同，表中合并展示，解析仍按十列。
- 档位 1 至 15 对应行 0 至 14。零档取消该表的输入限制，充电侧使用独立的 `chg_curr`。存在表值和外部电流约束时取两者有效值的较小者。类型 7、8、11、12 撤销本表的输入限流请求，其他输入约束继续生效。
- 参考驱动通过 `wired_ctrl_limit` 接收热档。还需确认 K90 等级来源及更新时效。等级未知、过期、越界与显式零档分开处理，不能按温度直接索引或缺省放宽。`die_temp_max` 和 `adp_temp_max` 的原值均为 125，不能用作接头或电池允许温度。

| 档位 | 5 V ICL | 9 V ICL | 5 V ICHG | 9 V ICHG | CP 六列各自的值 |
|---:|---:|---:|---:|---:|---:|
| 1 | 1800 | 1500 | 1800 | 3000 | 13500 |
| 2 | 1800 | 1500 | 1800 | 3000 | 11000 |
| 3 | 1800 | 1500 | 1800 | 3000 | 9000 |
| 4 | 1800 | 1500 | 1800 | 3000 | 8000 |
| 5 | 1800 | 1500 | 1800 | 3000 | 7000 |
| 6 | 1800 | 1400 | 1800 | 2800 | 6000 |
| 7 | 1800 | 1300 | 1800 | 2600 | 5000 |
| 8 | 1800 | 1150 | 1800 | 2310 | 4000 |
| 9 | 1700 | 1100 | 1700 | 2200 | 3500 |
| 10 | 1600 | 1000 | 1600 | 2000 | 3000 |
| 11 | 1400 | 900 | 1400 | 1800 | 2500 |
| 12 | 1200 | 850 | 1200 | 1600 | 2000 |
| 13 | 1100 | 750 | 1100 | 1500 | 1500 |
| 14 | 1100 | 650 | 1000 | 1000 | 1000 |
| 15 | 1100 | 600 | 500 | 500 | 500 |

### 7.6 满充、复充与终止

当前 `shown_percent` 优先取 `floor(RM × 10000 / FCC)`，FCC 为零时取原始 RSOC × 100。结果 ≥9700 显示 100%，其余向上除以 97 并封顶 99%。现行 `charge_status` 在接电、未充电且显示 100% 时返回 FULL。显示到顶不能作为停充命令。

拟将物理终止与显示状态分开。记录本次终止原因、CHGR、电池电压和电流。热停充、策略暂停或来源未知时不新增满充判定。`recharge_vbat=4350` 出自快充策略，参考 `mca_strategy_quickchg.c:2052` 区分单电芯和多电芯。普通 Buck 沿用充电器终止与复充，待实测确认平台与恢复行为。

### 7.7 异常与恢复

| 故障 | 拟议处置 | 重新允许充电的条件 |
|---|---|---|
| BQ 读失败、非法值或缺温 | 停止放宽，撤销充电使能。电压或温度不足时不以 QBG 单独授权充电 | 重新取得有效温度、电压、供电与无故障状态 |
| 短路、液体或防烧触发 | 锁存原因，阻止普通刷新，执行已核验的隔离途径并确认 VBUS | 解除相应保护且硬件读回正常 |
| CP 总线错误、故障 IRQ 或协议超时 | 取消调压，尝试经验证的关断路径。无法确认关断时不允许 Buck 并入 | 关断、母线安全与新合同分别确认 |
| ADSP 重启、GLINK 丢失、睡眠或重启 | 作废在途操作。休眠前退出高功率，非预期失联须靠独立硬件保护 | 通道恢复后重查角色、类型、温度和开关，不重放上次高压请求 |
| 开发轮拔线复位 | 保留首个失联前后的样本、启动方式和 PON 原因，复用 P8-C 对照 | 独立启动与开发轮分别验收，单次未复现不关闭问题 |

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

### 8.2 容量与样本有效性

- 返回电量计读数时，`AppleRawCurrentCapacity`、`AppleRawMaxCapacity` 和 `DesignCapacity` 分别取 `0x10`、`0x12`、`0x3c`。内核状态使用 µAh，IOKit 顶层键用 mAh。`NominalChargeCapacity` 当前与学习满充容量同源。在确认消费者公式前保留该映射，禁止用产品标称值覆盖有效读数。
- [S3 实测](../analysis/2026-12-01-rca-s3-battery-temperature.md)有 7100 mAh 设计容量和 86 次循环的样本。设置页最大容量尚未与同轮原始值配对验证。低电量、满电和重启后分别核对，不由两个同源字段相除推断健康度。
- `sample` 中 `count > 3` 才有 BQ 温度。部分读失败后 QBG 成功会替换前三个字，保留已完成的 BQ 字。若缺温，`pmic_glink_poll_and_control(NULL)` 仅查询，未重写限值，也未发布新状态。若 QBG 同样失败或样本越界，还可能直接返回。所有失败出口都需通知保护逻辑。
- 温度原值单位 0.1 K，`temperature_hundredths = raw × 10 − 27315`。`battery_temperature_c` 是取整后的显示值。温区计算使用未取整值。循环数为零、容量缺失和有效值要区分，现有 `>0` 更新规则会保留部分旧值。

### 8.3 `BatteryData` 与 `ChargerData`

`AnnibaleBattery::dicts` 生成非空 `BatteryData.LifetimeData` 和 `ChargerData`。`TimeAtHighSoc` 是四字节 `OSData` 零占位，`TotalOperatingTime` 也是占位。没有可靠历史输入前不据此推断使用寿命。序列号不进入诊断和提交材料。

`VacVoltageLimit` 当前固定 4400 mV。代码注释记录 OnDeviceACAM 接受 4335 至 4505 mV。它与充电器 VTERM 分开处理。没有核实字段来源前维持兼容值，不能将分析字段反向写入充电器。

## 9. 诊断与隐私

### 9.1 当前已有的读取接口

| 入口 | 可读内容 | 限制 |
|---|---|---|
| `/annibale/bin/battery_test` 无参数 | IOPS、供电来源、IORegistry 电池属性 | 只取相关字段并脱敏。`publish` 会创建测试电源，`open` 会启动应用 |
| `kern.annibale.battery_soc`、`battery_voltage_mv`、`battery_current_ma`、`battery_temperature_c` | 显示百分比、mV、带符号 mA、取整 °C | 后三项沿用同一前缀。分次读取可能跨样本 |
| `kern.annibale.battery_charge_uah` | 电量计的当前电量，单位 µAh，分辨率 1 mAh | `0` 表示未知。长时间待机用首尾两次读数计算，中间不采样 |
| `kern.annibale.battery_charger_present`、`battery_charging`、`battery_charger_action` | 外电、充电与状态枚举 | 最后一项是 `b->status`，取值 1 充电、2 放电、3 未充电、4 满充 |
| `kern.annibale.battery_power_report` | 已存在的内存窗口，最多 512 行，包含单调时间、USB 和电池 µV／µA、温度、原始与显示 SOC、外电、状态和整片睡眠的累计毫秒数 | `rows=0` 表示没有样本。USB 两项任一无效时都填零，不能解释成测得 0 W |
| `kern.annibale.battery_trace` | 读取返回跟踪开关，已有样本在 `/private/var/root/battery-trace.log` | 开启会额外读寄存器、请求全部属性并写 Data 卷。`battery_power_capture` 写入也会改变采样行为。两者的开启不属于只读步骤 |

功率计算先转有符号 64 位。`P_input_W = usb_uV × usb_uA / 10^12`，`P_batt_W = battery_uV × battery_uA / 10^12`。只比较同会话同轮有效样本。电池正值为净充入，负值为净放电。输入与电池功率之差还包含系统负载，不能直接计算 CP 转换效率。接入 CP 后需先用外部功率计核对 IBUS 的测点是否覆盖两路输入。

### 9.2 诊断字段与只读状态接口

已新增只读 `kern.annibale.charger_state`（位于 `annibale_charger_mca.inc`），集中输出状态机名称、`glink_gen`/`supply_gen`、供电类型、已确认合同与来源、温度有效位、目标与已确认限值、故障锁存位、通知掩码、MCA 事务计数与最近失败属性/序号/原因、CP 状态以及已解析的 7 槽 PDO 摘要。该接口只读内存状态，不写寄存器，也不持久化适配器标识或认证材料。

## 10. 分阶段实现

| 阶段 | 工作顺序 | 完成条件与停止条件 |
|---|---|---|
| 0 静态复查 | 按 §13 核对版本与两份 DTS，按 §2 回放已有记录，用 §3 的符号和重定位区分 SC 与 SY | 能复现芯片分支、热表、PDO、上限调用点。不能由这些内容认定实机型号或功率 |
| 1 低压控制 | 保留低压表，先加失败样本处理与会话失效，再按 §5.4 匹配响应，最后调整写入顺序和遥测。2026-12-26 已完成代码拆分（`annibale_charger_policy.inc`、`annibale_charger_mca.inc`）、失败样本停充、280 B 序号与代次匹配、确认后提交 `applied`、`AdapterDetails` 合同过滤及 `kern.annibale.charger_state`，宿主测试全部通过，待真机回归 | §11 宿主边界与低压回归成功，拔线和重连无旧值重放。停充失败不得继续升压 |
| 2 保护与硬件识别 | 从原厂运行记录核对 HWID、实装 ID、电芯、NTC 温标、热档来源，再校验关断、故障清除、ADC、IRQ 与休眠路径 | 每种型号各有读回记录。失联时独立保护、板温和双 NTC 有一项未确认则保持低压 |
| 3 协商与快充 | 先用协议分析仪确认 ADSP 自主行为及 AP 请求归属。分开验证固定 PD、QC、PPS，再评估可调供电下的 CP。FFC 需另验电芯、老化、过压和终止 | 每次只变一项。每步先证明能安全退出，未识别或未获准的组合不得升档。认证状态取原厂流程实际结果 |
| 4 原生体验 | 按 §4.5 跟踪限制写入、取消和重启，确认实际硬件消费者，再验证限制和热保护同时生效时的行为 | 设置、有效限制列表、CHGR、净电流、暂停原因互相吻合。旁路另查实际供电路径 |
| 5 发布 | 汇总成功组合、故障与未覆盖项，核对日常载荷和发布载荷，更新 P8 | 仅已完成且通过原场景验收的功能进入日常路径 |

## 11. 验收标准

### 11.1 宿主测试设计

复用 `hackios-xnu-kernel/tools/tests/test-battery-temperature.py`、`test-annibale-battery-power.py`，并新增 `test-annibale-charger-policy.py`（ASan + UBSan）覆盖下表全部 10 项边界与状态机验收输入。2026-12-26 三套宿主测试均已通过，真机仍保持低压 Buck 路径。

| 输入 | 预期 |
|---|---|
| 5°C、DCP，电压依次为 4200、4201、4150、4149 mV | ICHG 依次为 1376、1032、1032、1376 mA。ITERM 为 374 mA |
| 50°C、DCP，电压依次为 4049、4050、3920、3919 mV | 从无锁存开始，允许、停止、停止、允许。第一项受类型限制为 2000 mA |
| 25°C，电压依次为 4545、4546、4481、4480 mV | OVP 锁存依次为否、是、是、否 |
| HVDCP3，先 5 V 再确认 9 V | 低压类型上限为 1500／2000 mA，9 V 候选为 1600／3600 mA，仍取其他有效约束的较小值 |
| 热档 0、1、8、15、16 | 0 走独立请求，档 8 对应 1800／1150／1800／2310，CP 六列均为 4000。1 和 15 取首尾，16 无效且不得放宽 |
| 接头 60°C、板温 50 与 51°C，稳定温度且 USB 在线 | 前者触发组合保护，后者单凭此项不触发。另测接头 65°C 与 35°C 时升温 4°C/s |
| 接头 54°C、速率 3°C/s，已锁存 | CID 或 OTG 仍在时保持保护。两者均无且其他条件满足才回到重新识别 |
| 响应 36 B、序号错、旧连接迟到、发送拒绝、写失败、短通知跟随故障通知 | 丢弃无效值，不执行过期使能，保留故障锁存。失败后下一笔有效事务可完成 |
| BQ 第四字失败、QBG 成功或失败、IBUS 缺样 | 不伪造温度，禁止继续放宽。失去温度触发停充处理，功率标记无效 |
| CP 在位但未启用、模式错误、关断读回失败 | 不发布快充。未知关断状态保持故障，禁止并入 Buck |

### 11.2 后续真机验证

1. 先取独立启动与开发启动两组低压基线，固定线缆、负载和 SOC 区间。记录外部仪表、电池报告、IOPS 和首个状态变化时刻。拔线复位按 P8-C 复测。
2. 依次单独检查合规电脑口、普通 5 V、固定 PD、QC、第三方 PPS、原装适配器。每轮只换一个变量，记录适配器声明、选档、线缆、实际 VBUS 和电池净功率。协议分析仪与 AP 请求时间线对齐后判断谁发起升压。
3. 相同供电条件下分别观察低电量、恒压末段、策略暂停和满电。补测熄屏、唤醒、重启和重插。低电量电流与浮充平台分开验收。
4. 高温、短路、失联和错误模式用宿主模拟或受保护台架验证。真机自然出现异常温升、保护告警、无法确认关断或非预期复位时终止该轮。遵守[真机操作手册](device-test-playbook.md)的设备恢复与批次限制。

### 11.3 判定与回退

- 复现 `s2k` 原场景，分别测量插入与拔出至 `ExternalConnected` 更新的时延，以 1 秒为回归目标。慢充文案、声音与触感单列观察，按原生触发条件判读。
- 任一实际输入超过已确认供电和热预算，或保护后发生意外重启充电，立即判该组合失败。先确认安全关断与低压母线，再恢复最后通过验证的低压方案。
- 发版记录列明每种适配器的样本区间、SOC、温度、仪表读数、是否经过 CP 和退出原因。缺失有效样本时标为未验证。

## 12. 风险与待确认

| 未决项 | 需要补齐的事实 | 影响 |
|---|---|---|
| 实装 CP 和电芯 | 本机 HWID、芯片 ID、电芯名称、模式与阈值编码、ADC 标定、故障清除顺序、关断读回（一次性只读 Stage 2 探针已接入 `annibale_battery.c` 与 `charger_state`，待真机读回） | 真机读回确认前不开放 CP 写序列 |
| 热控制 | 双 NTC、板温来源、档位更新者、温度过期策略、独立硬件保护（共享 `annibale_spmi_adc5` 与 `annibale_battery.c` 只观察影子防烧已通过宿主验证，待 `pmic_adc5=1/2` 实机核对标定） | 不开放高功率，不写 GPIO9 |
| 协商与功率 | 固件自主协商范围、线缆与适配器许可、当前合同、实际电流测点 | 不承诺 PD／PPS 功率 |
| iOS 消费者 | `AppleSMC` `'CHLS'` 与 `annibale_battery.c` 限充路径已接入并通过宿主回归，待真机实测；健康度计算、`ChargeInhibit` 与 `AdapterPowerTier` 来源仍待确认 | 保留现有容量映射，上限和慢充界面待真机验收 |
| 开发轮拔线 | 同版本对照 PON 和最后一次 MCA 写入、USB 事件的先后关系 | P8 保持开放 |

## 13. 参考与复核方法

### 13.1 本地输入

- 内核 `9ff16cf3`，用户态 `9bbdfc0`。电池状态结构分别见 `hackios-xnu-kernel/xnu/files/bsd/sys/annibale_input.h:71` 和 `AnnibaleBattery.cpp:42`。诊断命令见 `hackios-xnu-userland/userland/src/tests/battery_test.c:379`。
- 两份树分别是 `docs/analysis/data/annibale.dts.gz` 和 `hackios-xnu-kernel/Mu-Silicium/Platforms/Xiaomi/annibalePkg/FdtBlob/sm8750-xiaomi-annibale.dtb`。按节点和属性名比较，`mca_buckchg_jeita`、`mca_strategy_buckchg_class`、`mca_strategy_quick_charge`、`mca_charger_thermal` 的非 phandle 属性一致。`connector_antiburn` 的 MOS 引用需按树分别解析为 PM8550 GPIO9。
- 原厂镜像来源见 [P13 分析](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md)。镜像 SHA-256 为 `b958f4d977b78da9717bbb2efe8003569e062eedeb988ca6a5fe457c9d6cb1b7`。`sc8581_sy6541.ko` 为 170176 B，SHA-256 为 `70e62acd6c85c9e05b15d96695f0e74b8726311c3faba4ea91a021f1c3bae0c2`。换版本须重查符号偏移。

以下命令只读取本地文件。需安装 `dump.erofs` 并将 LLVM 的 `bin` 目录加入 `PATH`，输出直接送到终端。对同名回调用 `llvm-nm` 和 `llvm-readelf -r` 核对操作表，不能只按函数名区分芯片。

```sh
vendor=out/p13-ipa-vendor-dlkm/vendor_dlkm.img
ls -lh "$vendor"
shasum -a 256 "$vendor"
dump.erofs --cat --path=/lib/modules/modules.alias "$vendor" | rg -F --max-count 12 -e sc8585_master -e hl7603
module=/lib/modules/sc8581_sy6541.ko
dump.erofs --path="$module" "$vendor"
dump.erofs --cat --path="$module" "$vendor" | shasum -a 256
dump.erofs --cat --path="$module" "$vendor" | llvm-nm -n - | rg -F --max-count 12 -e chg_ops -e ops_cp_get_charge_enable -e ops_cp_get_mode
dump.erofs --cat --path="$module" "$vendor" | llvm-readelf -r - | rg -F --max-count 12 -e '.text + 4044' -e '.text + 40e4'
dump.erofs --cat --path="$module" "$vendor" | llvm-objdump -dr --section=.text --start-address=0xa74 --stop-address=0xb10 -
```

### 13.2 原厂模块与公开参考的适用范围

公开参考取 [xiaomi-onyx-dev 的 SM8735 MCA](https://github.com/xiaomi-onyx-dev/android_kernel_xiaomi_sm8735/tree/09a5a2714470988d6a84f4b3677754af1479b037/drivers/power/supply/mca)。`out/charge-drain-1130/mca-src/` 中 `mca_qcom_subpmic_proxy.c` 和 `mca_strategy_buckchg.c` 的 Git blob 分别为 `c00468c05e3cae2dda91618f0c42c90073c3479b`、`87a492b5c31ab25e26891e1e6519c502201dea1b`，与该版本一致。跨机型语义以本机模块、DTS 和实测逐项复核。

- `mca_strategy/strategy_charger/` 下的 `mca_strategy_buckchg.c`、`mca_strategy_quickchg.c`、`mca_charger_thermal.c` 及 `inc/` 头文件用于解释选表、单位与控制条件。
- `mca_hardware_monitor/mca_connector_antiburn.c`、`mca_hardware_ic/boost_ic/hl7603/hl7603.c` 分别用于核对双 NTC 与 SE6 器件。
- `mca_protocol/protocol_pd/` 下的 `qcom_tcpc/qcom_adsp_pd_protocol.c` 和 `mca_protocol_pd_class.c` 对应 PD 传输与能力分类。`mca_common/mca_adsp_glink.c` 对应帧布局。
- `mca_shared_memory/charger_partition.c`、`mca_shared_memory/inc/charger_partition.h` 与 `include/mca/shared_memory/charger_partition_class.h` 对应备份布局。

### 13.3 iOS 复核

`hackios-xnu-userland/ios26/rootfs/System/Library/CoreServices/SystemVersion.plist` 确认为 23G90。`powerd` 位于同目录 `powerd.bundle/`，另两项在 `usr/libexec/`。以下命令从工作区根目录执行。

```sh
dsc=hackios-xnu-kernel/tools/dsc/dsc.py
python3 -B "$dsc" exports IOKit.framework/Versions/A/IOKit --filter BatteryLevel --limit 15
python3 -B "$dsc" disasm 197ef9a04 --count 86 | rg -F --max-count 2 chargeSocLimit
rootfs=hackios-xnu-userland/ios26/rootfs
otool -tvV "$rootfs/usr/libexec/batteryintelligenced" | rg -F --max-count 4 _IOPSCopyBatteryLevelLimits
otool -tvV "$rootfs/System/Library/CoreServices/powerd.bundle/powerd" | rg -F --max-count 12 -e chargeSocLimit -e _IOPSLimitBatteryLevel
```
