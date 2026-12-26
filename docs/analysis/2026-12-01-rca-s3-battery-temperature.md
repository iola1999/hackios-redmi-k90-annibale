# S3 真实温度上报根因排查（2026-12-01）

跟进：docs/backlog/system.md S3。适用版本：分支 k90-port 当前工作树。分析范围：静态+powerd 反汇编核对。逐条出处见 `out/rca-2026-12-01/s3/notes.md`。

## 1. 结论

温度的三个读数来自同一电量计。BQ27Z561 0.1 K 原始值转 0.01 °C 进共享状态，sysctl 发布四舍五入整数 °C，IOKit 发布原始 0.01 °C（`annibale_battery.c:999-1000`、`annibale_battery_state.c:63-87`、`AnnibaleBattery.cpp:192-218`）。无效值处理明确：只接受约 -40.05..85.05 °C，越界保留旧值（`annibale_battery.c:962-991`）。powerd 对 Temperature 的直接用途收窄为 KioskMode 统计按 2500/3500/4000 分桶，未见直接触发降亮度或限功率。修订后的手电驱动在使能前读取电池温度，超过 45 °C 时拒绝点亮。已点亮时若触发超温或 PMIC 故障保护，服务要求先收到关闭请求，再接受下一次点亮。

## 2. 现象与已有记录

手电用整数 °C、未知温度为 -273、失败后陈旧值无时间戳或新鲜度判断（`annibale_battery_state.c:13-22`）。

## 3. 根因与证据链（已确认）

powerd 二进制位置 `out/ida/ro-2026-11-30/t2a/powerd`，`sub_100030960`，`0x1000312fc-0x1000315c4` 分桶逻辑；遥测键表引用位于 BatteryDataCollectionManager init，完整落库频率与后续用途未追完（缺口）。

## 4. 推测

PowerUI/SpringBoard/backboardd 温度链未展开，亮度或锁屏温度警告是否间接受电池温度影响待确认（推测方向见 notes）。

## 5. 已排除的原因

「powerd 直接热动作」——分桶统计用途排除直接触发。

## 6. 手电保护修复与对照

修订前，iOS 持续请求点亮时，驱动熄灯后会继续处理同一个请求。宿主测试运行实际服务循环，用模拟 PMIC 记录使能操作。在电池温度为 46 °C 的五次检查里，旧版发起五次使能，新版为零。点亮后升温、PMIC 报故障、温度超限同时状态读取失败三组测试也覆盖了熄灯、持续点亮请求和用户主动关开后的恢复。

真机 `trio3` 在正常使用条件下通过设备节点短暂点亮至 50/1000，约 0.4 秒后关闭，随后读回 0。温度越限用宿主测试模拟；该次设备节点测试未验证控制中心或相机调用。实现见[手电驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_torch.c)和[宿主回归](../../hackios-xnu-kernel/tools/tests/test-torch-cutoff.py)。

## 7. 缺口与所需条件

遥测字段后续用途、PowerUI/SpringBoard/backboardd 温度链——缺口见 notes。

## 8. 轮次与产物

12 月 5 日两轮均使用设备自然工作温度。每轮执行三次近同时采样，核对最近的 BQ 日志、内核整数温度、IOKit 电源属性与 IOPS 消费者结果。

| 配置 | BQ27Z561 | sysctl | IOKit Temperature | 电压／电流 |
|---|---:|---:|---:|---|
| 修复前 | 35.25 °C | 35 °C | 3525 | 4441 mV／0 mA |
| 修复后 | 35.35 °C | 35 °C | 3535 | 4457 mV／400、403、395 mA |

修复前电量计报告为 DSP 来源，修复后 `battery_from_dsp=0`。DSP 参与充电器状态查询，BQ 温度由应用处理器通过 I²C 读取。修复后，IOKit 和 IOPS 都显示接入外部电源、100% 且正在充电，IOKit 的 `FullyCharged` 为 no，IOPS 的 `full` 为 1。IOPS 公共列表没有温度字段，本轮未取得 powerd 温度分桶或 thermalmonitord 执行动作的记录。

## 9. 部分电量计读取的容量与循环数

主电量计在温度之后的某个寄存器读取失败时，QBG 可提供电量百分比、电压和电流。原实现此时还会上报固定的满充容量、设计容量和循环数，覆盖已知读数。修复保留本次已读到的 BQ 字段，缺失的字段继续使用已发布的实测值，首次缺少读数时跳过相应属性的更新，启动时创建的字典保留初值。QBG 百分比超出 0 至 100 时拒绝该样本。

旧版本在 40 项宿主检查中有三项未通过，修复版 40 项全部成功。真机正常读数为设计容量 7100 mAh、原始剩余容量 6491 mAh、86 次循环；部分读取路径由宿主模拟验证。[电量计实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_battery.c) · [回归用例](../../hackios-xnu-kernel/tools/tests/test-battery-temperature.py)

## 10. 2026-12-27 23G90 `powerd` 与 `batteryintelligenced` 属性键复核

- 核对 23G90 `powerd`（909 项 `__cfstring`）与 `batteryintelligenced`（392 项 `__cfstring`）：`AnnibaleBattery.cpp` 已覆盖 `powerd` `0x100009bf4` 读取的全部必需 `IOPMPowerSource` 键及 `BatteryData`/`LifetimeData`/`ChargerData["VacVoltageLimit"]`。
- `ThermalLevel`（`powerd 0x1000126a0`）为 `powerd` 写入 `com.apple.system.powermanagement.SystemLoadAdvisory` 的输出键，不从 `IOPMPowerSource` 读取；`ChargeInhibit`（`powerd 0x10001bf48` → `0x10000d638` → `0x1000546bc`）为 IOPMAssertion 类型，向 `IOPMPowerSource` 写入 `ExternalConnected`/`IsCharging` 布尔属性，与 `'CHLS'` 独立。
- `ChargerData["NotChargingReason"]`（`0x10001216c`）、`ChargerData["TimeChargingThermallyLimited"]`（`0x100012d98`）、`ChargingVoltage`（`0x10003b45c`）及 `batteryintelligenced` 的 `AdapterDetails["AdapterPowerTier"]`（`0x100021a44`）在二进制内均带空值保护，在未确认苹果原始枚举定义前不伪造占位值。
