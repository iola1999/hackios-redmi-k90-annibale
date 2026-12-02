# S3 真实温度上报根因排查（2026-12-01）

跟进：docs/backlog/system.md S3。适用版本：分支 k90-port 当前工作树。分析范围：静态+powerd 反汇编核对。逐条出处见 `out/rca-2026-12-01/s3/notes.md`。

## 1. 结论（已定因：温度链同源正确；新发现手电超温重进入缺陷）

温度链同源：BQ27Z561 0.1 K 原始值转 0.01 °C 进共享状态，sysctl 发布四舍五入整数 °C，IOKit 发布原始 0.01 °C（`annibale_battery.c:999-1000`、`annibale_battery_state.c:63-87`、`AnnibaleBattery.cpp:192-218`）。无效值处理明确：只接受约 -40.05..85.05 °C，越界保留旧值（`annibale_battery.c:962-991`）。powerd 对 Temperature 的直接用途收窄为 KioskMode 统计按 2500/3500/4000 分桶，未见直接触发降亮度或限功率。**新发现明确缺陷：手电服务循环超温只置 shown=0，只要 wanted 非零下轮会重新进入 light_locked() 随后又被 guard 关掉，点亮前也无温度预检**（`annibale_torch.c:872-915`，行 905-915 循环结构经主会话逐字核对）。

## 2. 现象与已有记录

手电用整数 °C、未知温度为 -273、失败后陈旧值无时间戳或新鲜度判断（`annibale_battery_state.c:13-22`）。

## 3. 根因与证据链（已确认）

powerd 二进制位置 `out/ida/ro-2026-11-30/t2a/powerd`，`sub_100030960`，`0x1000312fc-0x1000315c4` 分桶逻辑；遥测键表引用位于 BatteryDataCollectionManager init，完整落库频率与后续用途未追完（缺口）。

## 4. 推测

PowerUI/SpringBoard/backboardd 温度链未展开，亮度或锁屏温度警告是否间接受电池温度影响待确认（推测方向见 notes）。

## 5. 已排除的原因

「powerd 直接热动作」——分桶统计用途排除直接触发。

## 6. 修复方向

手电超温重进入为正确性缺口，建议单独最小修复+宿主测试扩展（只描述不实现）。

## 7. 缺口与所需条件

遥测字段后续用途、PowerUI/SpringBoard/backboardd 温度链——缺口见 notes。

## 8. 轮次与产物

真机一轮高温观测：固定高负载把电池推过 35 °C，同时记录 sysctl、IOKit、powerd IOPS 与内核 BQ 日志；不主动点手电不追求 45 °C。notes：`out/rca-2026-12-01/s3/notes.md`。
