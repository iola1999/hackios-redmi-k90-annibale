# S3 真实温度上报根因排查（2026-12-01）

跟进：docs/backlog/system.md S3。适用版本：分支 k90-port 当前工作树。分析范围：静态+powerd 反汇编核对。逐条出处见 `out/rca-2026-12-01/s3/notes.md`。

## 1. 结论

温度链同源：BQ27Z561 0.1 K 原始值转 0.01 °C 进共享状态，sysctl 发布四舍五入整数 °C，IOKit 发布原始 0.01 °C（`annibale_battery.c:999-1000`、`annibale_battery_state.c:63-87`、`AnnibaleBattery.cpp:192-218`）。无效值处理明确：只接受约 -40.05..85.05 °C，越界保留旧值（`annibale_battery.c:962-991`）。powerd 对 Temperature 的直接用途收窄为 KioskMode 统计按 2500/3500/4000 分桶，未见直接触发降亮度或限功率。修订后的手电驱动在使能前读取电池温度，超过 45 °C 时拒绝点亮。已点亮时若触发超温或 PMIC 故障保护，服务要求先收到关闭请求，再接受下一次点亮。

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

真机一轮高温观测：固定高负载把电池推过 35 °C，同时记录 sysctl、IOKit、powerd IOPS 与内核 BQ 日志；不主动点手电不追求 45 °C。notes：`out/rca-2026-12-01/s3/notes.md`。
