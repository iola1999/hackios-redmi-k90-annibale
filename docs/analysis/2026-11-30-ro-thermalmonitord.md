# thermalmonitord 输入、档位与动作只读分析

适用版本：iOS 26.6.2（23G90）、iPhone18,3／V57AP；K90 对照来源为 `docs/analysis/data/annibale.dts.gz` 与当前项目源码。分析日期：2026-11-30。范围：thermalmonitord、`V57AP-Info.plist`、K90 tsens／vadc 设备树和本项目热管理现状。本文是只读分析，未修改代码，未触碰设备。

## 1. 核对

1. 主会话用 idalib 复核 `-[HidSensors createHIDEventSystemObject]`（thermalmonitord 抽出库地址 `0x100010d7c`）：依次构造 `(65280,5)`、`(65288,1)`、`(32,49)` 三组匹配项，并调用 `IOHIDEventSystemClientSetMatchingMultiple`。与 notes 一致。
2. 主会话直接解析 `V57AP-Info.plist`：`generalProductConfig` 含 SMC exchange、ACSK、相机传感器、contextual clamp 与 power zone telemetry；`Sensors` 前两项为 `Tarc/zETM[1]`、`NAND CH0 temp/TN0n/zETM[26]`。与 notes 一致。
3. 主会话审阅时补做 IDA 复核：`thermalMonitor_init` 的 plist 路径拼接、`createNewProduct:` 比较 `0x49395` 后选 `tm419884bb6ddcc8e81d56fee1c3529b9c`、`getHIDSensorDict` 的 SMC 优先与 IOHID 回退、压力档位发布顺序，均一致。
4. 主会话用 gzip 流式读取 `annibale.dts.gz` 抽查：`tsens0@c228000` 在 26052 行，`vadc@9000` 在 12937 行，`pm8550_flash_therm` 在 13119 行。与 notes 一致。

复核原文见 `out/ida/ro-2026-11-30/b2-2/review-main.md`。

## 2. 产品配置选择

`thermalMonitor_init`（thermalmonitord 抽出库地址 `0x10002ff80`）读取 `hw.model`，拼接 `/System/Library/ThermalMonitor/<型号>-Info.plist`。rootfs 中 iPhone18,3 对应 `System/Library/ThermalMonitor/V57AP-Info.plist`。

同函数把型号字符串生成 productName。`V57AP` 得到 `0x49395`；`-[ThermalManager createNewProduct:]` 在 `0x100014e44` 比较该值，命中后选择类 `tm419884bb6ddcc8e81d56fee1c3529b9c`。该类只有空的 `updateAllThermalLoad:`，主要沿用 `CommonProduct` 的表驱动逻辑。

`V57AP-Info.plist` 的关键配置：`usesSMCSensorExchange=1`、`usesACSK=1`、`monitorsCameraSensors=1`、`needsContextualClamp=1`、`needsPowerZoneTelemetry=1`。`hotspots` 只有 `DieTempHS`，目标 90，PI 参数 `kp=-0.97`、`ki=-0.15`、`ts=5`。package 决策树 `maxLIs` 为 `[101,99,0]`，backlight 控制为 `{up=101,down=97,level=100}`。

## 3. 温度输入表

| 配置 matchName／4CC | 类型与通道 | 语义 |
|---|---|---|
| `Tarc`／`Tarc` | 非 synth，`zETM[1]`，`filterParams=30` | 主热输入候选；先查 `AppleSMCSensorDispatcher`，失败后回退 IOHID |
| `NAND CH0 temp`／`TN0n` | 非 synth，`zETM[26]`，`infoOnly=1` | 只记录信息 |
| `FrontCameraDie`／`TK0F` | synth，`zECm[1]` | 前置相机合成温度 |
| `FrontIRCameraDie`／`TK1F` | synth，`zECm[2]` | 前置红外相机合成温度 |
| `FrontRomeoNTC`／`TK2F` | synth，`zECm[5]` | 前置 Romeo NTC 合成温度 |
| `FrontRigelDie`／`TK3F` | synth，`zECm[6]` | 前置 Rigel die 合成温度 |
| `RearCameraDie`／`TK0C` | synth，`zECm[0]` | 后置相机合成温度 |
| `RearCameraTeleDie`／`TK1C` | synth，`zECm[10]` | 后置长焦合成温度 |
| `RearCameraSuperWideDie`／`TK2C` | synth，`zECm[3]` | 后置超广角合成温度 |
| `RearCameraJasperDie`／`TK3C` | synth，`zECm[4]` | 后置 Jasper 合成温度 |

出处是 `V57AP-Info.plist` 的 `Sensors` 数组。`-[HidSensors loadProductTemperatureParameters:]`（`0x10000f978`）逐项读取 `4CharCode`、`matchName`、`filterParams`、`synthSensor`、`infoOnly`、`staleDefault`、`smcExchangeGroupKey`、`smcExchangeIndex`，并注册到 `SensorExchangeHelper`。

## 4. 输入路径

### 4.1 IOHID 温度服务

`-[HidSensors createHIDEventSystemObject]`（`0x100010d7c`）创建 `IOHIDEventSystemClient`，匹配三组 `(PrimaryUsagePage, PrimaryUsage)`：`(0xff00,5)`、`(0xff08,1)`、`(0x20,49)`。

`sub_1000109A0` 读取服务的 `Product` 与 `LocationID`。`Product` 等于配置 `matchName` 时命中；或 4 字节 `matchName` 转成四字符码后等于 `LocationID` 时命中。命中后写入 `_serviceToName`，可按 `callbackInterval` 设置 `ReportInterval`。

### 4.2 SMC dispatcher 优先，IOHID 回退

每 5 秒的主循环 `sub_100001908` 先调用 `-[SensorDispatcherHelper readKeysFromSensorDispatcher]`，再调用 `-[HidSensors getHIDSensorDict]`。后者先用 `_callbackTemperatures` 里的缓存值，没有缓存再调 `-[SensorDispatcherHelper getTemperatureFromSMCForKey:]`；返回 -1 才回退到 `IOHIDServiceClientCopyEvent`，返回 -12800 时记错误并丢弃该值，不回退。

普通温度事件类型为 15，字段 `0x000f0000`，浮点值乘 100 变 centi-°C；电源传感器事件类型为 25，字段 `0x00190000`。`SensorDispatcherHelper` 匹配 IOKit 服务 `AppleSMCSensorDispatcher`：selector 0 读数量，selector 1 读 15 个 4CC，selector 2 读 15 个温度值，selector 3 写最多 10 组键。

### 4.3 相机与基带

相机输入有独立路径。`CameraTS` 注册前、后、长焦、超广角、Jasper、IR、Romeo、Rigel 通知，相关字符串包括 `com.apple.isp.backsensortemperature`、`com.apple.isp.frontsensortemperature`、`com.apple.isp.backtelesensortemperature`、`com.apple.isp.backsuperwidetemperature`。

`RadioTS` 存在基带热输入框架，字符串含 `TB0R/TB1R/TB2R` 一类键；V57AP 的 `Sensors` 数组未列这些键。

## 5. 热压力档位与动作

`-[CommonProduct evaluteMitigationMaxLoadingIndex]`（`0x1000053d4`）先取 `getHighestSkinTemp`；返回 1 时热等级 12，返回 2 时等级 16。否则等级取 `componentThermalStatusLevel` 与 11 的较小值，再允许强制覆盖。随后更新热压力并写入 powerlog。

`-[NotificationManager updateThermalPressureLevelNotification:shouldForceThermalPressure:]`（`0x100017abc`）把热等级映射到压力 0／10／20／30／40／50，并使用上一档滞回。发布时先 `notify_set_state(thermalPressureLevelToken, level)`，再 `notify_post(kOSThermalNotificationPressureLevelName)`。

`NotificationManager` 注册的通知包括 `kOSThermalNotificationPressureLevelName`、`kOSThermalNotificationName`、`com.apple.system.maxthermalsensorvalue`、逐传感器温度通知、`com.apple.system.thermalmitigation`、`com.apple.system.earlythermalnotification`、`com.apple.thermal.timeToMitigate`、`com.apple.thermal.mitigationReasonCode`、`com.apple.cltm.radioNotification`。

动作链由 `-[CommonProduct tryTakeAction]`（`0x100005ef0`）遍历组件控制对象。主要执行点如下。

- `MitigationController setCPUPowerCeiling:fromDecisionSource:`（`0x1000030bc`）
- `MitigationController setGPUPowerCeiling:fromDecisionSource:`（`0x100003170`）
- `MitigationController setPackagePowerCeiling:fromDecisionSource:`（`0x100032aa4`）
- `PowerSourceCC defaultAction`（`0x10004726c`）
- `BackLightCCSingle`
- `RadioPowerCC defaultAction`（`0x10003d070`）
- `SpeakerCC defaultAction`（`0x100048b7c`）

日志原文含 `CPUCC Set CPU power to %d`、`GPUCC Set GPU power to %d`、`New Package power target: %d`、`set Backlight: %d`、`Setting chargeLimit to %d`。

## 6. K90 可对应的输入

`annibale.dts.gz` 中 `tsens0@c228000` 有 15 路，`tsens1@c229000` 有 7 路，`tsens2@c22a000` 有 16 路，`tsens3@c22b000` 有 9 路，集中在 26052～26089 行。热区引用显示 CPU 小／中核使用 `tsens0`，CPU 大核使用 `tsens1`，GPU 使用 `tsens2`，DDR 使用 `tsens3`。

`vadc@9000` 是 `qcom,spmi-adc5-gen3`，起始于 12937 行。可对应板级温度的通道包括 `pmk8550_xo_therm`、`pm8550_cpu_therm`、`pm8550_flash_therm`、`pm8550_wifi_therm`、`pm8550_display_therm`、`pm8550_pa_therm1`、`pm8550_conn_therm2`、`pmih010x_quiet_therm`、`pmih010x_pa_therm2`、`pmk8550_charger_therm0` 和各 PMIC die temp。

建议对应关系：`Tarc` 用 tsens0／1／2 的热点合成 SoC die hotspot；`TN0n` 最接近 `pm8550_flash_therm`；皮肤、显示、充电、Wi‑Fi、PA、连接器温度用对应 vadc 通道。相机 die 温度在 K90 tsens／vadc 热区中没有直接等价来源。

本项目当前只在 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_cpufreq.c` 直接读三组 tsens：cluster0 用 `0x0c228000` sensor 1～14，cluster1 用 `0x0c229000` sensor 1～6，GPU 用 `0x0c22a000` sensor 1～8；`tsens_hottest` 逐路读状态并取热点。限定目录 `git grep` 未发现 `AppleSMCSensorDispatcher`、面向 thermalmonitord 的 `IOHIDEventService` 或 `spmi-adc5-gen3` 实现。

thermalmonitord 目前在 `hackios-xnu-userland/userland/mkjobs.py` 的禁止启动列表里，补齐温度输入后还要把它放行；放行前先核对 V57AP 配置是否要求全部传感器都有读数才运行控制循环（D22 配置有此要求，见[路线图](../plan/2026-10-26-roadmap.md)）。

## 7. 本项目需要补的契约

1. 提供 IOHID 温度服务：主温度服务使用 `PrimaryUsagePage=0xff00, PrimaryUsage=5`；服务属性含 `Product`（如 `Tarc`）或 `LocationID`（四字符码整数）；事件类型 15 的字段 `0x000f0000` 返回摄氏浮点值。
2. 如需 power sensor，按 `(0xff08,1)` 或 `(0x20,49)` 的匹配关系与事件类型 25 另补契约；具体用途仍未完全确认。
3. 可实现 `AppleSMCSensorDispatcher` selector 0／1／2／3，至少发布 `Tarc`、`TN0n` 和必要 4CC；若只实现 IOHID，thermalmonitord 会在 SMC 查询失败后回退 IOHID。
4. 把 tsens0／1／2 的热点合成为 `Tarc`，把 `pm8550_flash_therm` 映射为 `TN0n` 候选；单位要按所选通道转换。
5. 动作侧需要承接 CPU／GPU／package power ceiling、背光上限和充电限流。压力通知即使发出，缺少这些承接层时热限制仍只停在 thermalmonitord 内部状态。

## 8. 推测

1. `Tarc` 是主 SoC hotspot 输入。依据是它的配置排在首位、非 `infoOnly`、目标 hotspot 只有 `DieTempHS`，且 SMC exchange 索引为 1。
2. 相机 synth 输入由 ISP 通知与 `CameraTS` 合成后写入 SMC exchange，供其他热管理组件共享。依据是 `monitorsCameraSensors=1`、相机通知字符串和 `zECm` 映射同时存在。
3. 充电限流表可能由通用 `PowerSourceCC` 或产品外配置提供。依据是 `PowerSourceCC` 含 `chargeLimitTable` ivar 和 `Setting chargeLimit to %d` 日志，但 V57AP plist 未出现该表。

## 9. 缺口

1. `componentThermalStatusLevel` 的完整生成过程与决策树到 `maxLI` 的细节仍需继续反编译。
2. 各动作对象实际打开的 IOKit 服务、selector、单位和完成语义未完全确认。
3. 已回答：selector 0～3 的结构、值槽按键透传与 selector 3 直写 SMC 可写键的语义见 [AppleSMC 温度分发](2026-11-30-ro-smc-sensor-dispatcher.md)；V57 的 dispatcher 键表不含 `Tarc`，`Tarc` 走 IOHID 回退。
4. K90 相机 die 温度和 UFS／NAND 温度的真实来源需要高通驱动或 Android 侧温度服务对照。
5. `usesACSK`、power zone telemetry 和 contextual clamp 的完整数据流未展开。

## 10. 统计与产物

- 已确认 25 条、推测 3 条、缺口 5 条；notes 在 `out/ida/ro-2026-11-30/b2-2/notes.md`。
- 主会话复核记录在 `out/ida/ro-2026-11-30/b2-2/review-main.md`。
- 主要 IDA 输入：`out/ida/ro-2026-11-30/b2-2/thermalmonitord.i64`。
