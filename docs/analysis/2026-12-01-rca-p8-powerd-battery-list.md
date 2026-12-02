# P8 powerd 电源名单与充电限流根因排查（2026-12-01）

跟进：docs/backlog/platform.md P8。日期：2026-12-01。适用版本：分支 k90-port 当前工作树。分析范围：静态源码与既有记录复核。逐条出处见 `out/rca-2026-12-01/p8/notes.md`（统计口径覆盖 P8/P9/P10：已确认 14、推测 6、缺口 8）。

## 1. 结论（已定因：powerd 无永久排除机制，当前 build 名单链端到端工作）

iOS 26 powerd 二进制判决：每次 `BatteryStatusHasChanged` 通知都完整重读并接受迟到属性，「首次发现即永久排除」机制不存在。真机实测（eng15r1 开机直测）：IOPS 电源名单含 `InternalBattery-0`，注册表 `BatteryInstalled=yes`、容量键齐备——名单链端到端工作。原始「名单为空」症状在当前 build 不可复现；其可能的早期形态是首读数/消息时序窗口，已随事件驱动充电（f4b54ce5）等演进消失。充电限流实现已在源码层确认，实测缺口独立存在。

## 2. 现象与已有记录

- 既有现象是 IORegistry 持续 `ExternalConnected=yes` 与 powerd/IOPS 电源名单为空并存。
- 充电控制已按小米 JEITA 温度档、充电器类型电流上限、PD 首 PDO 输入限流、热停充与 VBAT OVP 锁存写入 ADSP MCA；低电量充电电流、float 功率与热档限流仍缺真机实测。
- 静态预期为 float 输入/充电上限 1000 mA、SDP 2500/3000 mA、PD 受首 PDO 限。
- 开发轮拔线复位没有 loader 源码直接复位动作；既往复位窗口覆盖拔线后第一次电池采样，MCA 写路径与专有 USB/平台路径均未排除。

## 3. 根因与证据链（已确认）

- `IOServiceMatching("IOPMPowerSource")` 经 metaCast 检查继承关系，AnnibaleBattery 作为 IOPMPowerSource 子类匹配应成立（`IOService.cpp:6922-6930`、`7844-7857`）。
- `setPSProperty()` 只在值变化或新键时更新内部 properties 字典，本身不写 IORegistry（`IOPMPowerSource.cpp:225-253`）。
- `IOPMPowerSource::updateStatus()` 把内部 properties 逐项复制进 IORegistry，然后发送 `kIOPMMessageBatteryStatusHasChanged`（`IOPMPowerSource.cpp:176-215`）。
- `AnnibaleBatteryStart()` 在内核启动早期创建服务，且早于 `battery=` 参数判断；禁用采集时服务仍注册（`annibale_battery.c:1184-1190`）。
- `make_service()` 顺序为 placeholders、attach、start、registerService，中间没有 `updateStatus()`（`AnnibaleBattery.cpp:275-297`）；`placeholders()` 注释自称「the dictionaries are there before anybody finds the service」，在注册表层面不成立。
- 首个真实读数到达后，`report()` 发布 BatteryInstalled、ExternalConnected、ExternalChargeCapable、IsCharging、FullyCharged、AppleRawExternalConnected、CurrentCapacity、MaxCapacity=100 与 Voltage。
- 同次还发布 Amperage、InstantAmperage、Temperature、原始 mAh、BatteryData、ChargerData 与 AdapterDetails（`AnnibaleBattery.cpp:192-272`）。
- 文件头记录的 powerd 契约是枚举 IOPMPowerSource、监听 BatteryStatusHasChanged、再读属性；缺 CurrentCapacity 与 MaxCapacity 任一项时放弃该电池（`AnnibaleBattery.cpp:4-10`）。
- `battery_test publish` 通过 IOPSCreatePowerSource/IOPSSetPowerSourceDetails 发布 type 2 UPS 探针，可走 powerd 用户发布电源链二分定位断裂（`battery_test.c:194-201`、`221-283`）。
- 充电控制实现覆盖小米 JEITA 温度档、充电器类型电流上限、PD 首 PDO 输入限流、热停充与 VBAT OVP 锁存，写 VTERM、ITERM、INPUT_SUSPEND、INPUT_CURR、ICHG、CHG_ENABLE 入 ADSP MCA（`annibale_battery.c:548-574`、`591-628`、`672-708`、`714-727`）。
- 拔线复位在 loader 源码中无直接复位动作；复位窗口曾收敛到拔线后第一次电池采样附近，MCA 写路径与专有 USB/平台路径均未排除（`2026-11-30-ro-unplug-reset.md:15-22`、`48-63`）。

- powerd 二进制判决（`out/rca-2026-12-01/p8/powerd-verdict.md`）：匹配回调 `sub_100047EAC` 把电池条目无条件加入全局 CFSet 并注册兴趣通知，整个二进制没有移除条目的路径；通知回调 `sub_100009B64` 只对 `kIOPMMessageBatteryStatusHasChanged`（0xE0024100）单一相等过滤；读取函数 `sub_100009BF4` 两道闸门为 `BatteryInstalled` 必须 true 与 `CurrentCapacity`/`MaxCapacity` 必须存在，bail 路径不写任何粘性状态；发布名单完全由当前属性派生。
- 真机实测（2026-12-01，eng15r1 开机，`/annibale/bin/battery_test`）：`powered by: "AC Power"`，电源名单含 `Name="InternalBattery-0"`（Is Present=yes、Max/Current Capacity=100）；内核电源设备为 AnnibaleBattery，注册表属性含 `BatteryInstalled=yes`、`CurrentCapacity=100`、`MaxCapacity=100`、`ExternalConnected=yes` 全键。
- 内核侧对照：`setPSProperty` 对新键必置 settingsChanged 标志，首个真实读数必然触发 `updateStatus()` 发 `BatteryStatusHasChanged`；按 powerd 重读语义，名单在首个读数到达后自愈。

12 月 2 日 review1202 以原 sdp1 载荷启动后运行 battery_test，IOPS 名单可见 InternalBattery-0、Is Present=yes、Current Capacity=100、Max Capacity=100、AC Power。此时已充满，不能据此验证低电量时的限流曲线。原文见该轮 queries/battery.txt。

## 4. 推测

- 最强候选是开机提前注册的服务在首个读数前注册表无电源属性，powerd 首次发现即永久排除，后续消息到达也不入名单；这可解释 ExternalConnected=yes 与名单为空并存。
- 若 powerd 每次 BatteryStatusHasChanged 都完整重读并接受迟到属性，候选转为消息链或描述写入链；内核 updateStatus 完整，嫌疑低于初始无效服务，但静态不能排除。
- 设置电源页无数据可能同时受 IOPS 名单与 aggregated/powerlog 两链影响，后者未独立核对。
- mediaanalysisd 电源门控很可能消费同一份 powerd 电源状态，这可作为 S11 嫌疑的机理支撑。
- 拔线复位主方向仍是专有 USB device 固件、DWC3、hypervisor 或平台电源逻辑；电池 MCA 写路径次之。

## 5. 已排除的原因

- IOPMPowerSource 类匹配不成立：AnnibaleBattery 的继承关系使类匹配静态成立。
- `updateStatus()` 完全不具备注册表复制或 BatteryStatusHasChanged 通知能力：源码确认两者都存在。
- powerd 首次发现即永久排除缺键电池：二进制判决否定——无移除路径、无粘性状态，每次通知都重读。

## 6. 修复方向

先反编译核对 iOS 26 powerd 的枚举、过滤与重读条件。若确认永久过滤，skeleton 一次发布完整最小键集，并在注册前调一次 `updateStatus()`；容量初值需谨慎，CurrentCapacity=0 可能触发低电量逻辑，固定高电量会在无读数窗口显示错误状态。更完整的方向是把首次读取提前到注册前，或延迟注册到首个有效读数；临时占位 100/100 风险最小，但注释必须写清语义。

## 7. 缺口与所需条件

- powerd 二进制枚举/过滤/重读已反编译确认（第 3 节），此缺口闭合。
- skeleton 仍有时序窗口价值（注册前无注册表键），但已非名单为空的解释；是否补 skeleton 降为可选优化，容量初值决策保留在 needs-user。
- 坏状态下没有新一轮 `battery_test publish` 结果；若探针出现在 type 3 而 InternalBattery 缺失，服务端与传输链可排除。
- aggregated/powerlog 数据链未独立定位。
- 低电量充电电流、float 功率与热档限流实测值需真机。
- 拔线复位需受控 A/B 复测；四组对照设计已在 unplug-reset 文档中，当前轮未执行。

## 8. 轮次与产物

- P8-A 电源名单二分轮：变量为内核是否含完整 skeleton；开机 30/90 秒执行 battery_test、publish、type 0/1/2/3/4 名单与电源设置页截图，插线状态固定。
- P8-B 充电电流测量轮：只改供电类型，SDP、float、PD 分轮；记录 battery_current_ma、MCA USB_REAL_TYPE、IBUS_UA、INPUT_CURR、ICHG、VTERM 与 AICL。
- P8-C 拔线复位复测轮：四组对照为 oem run 与独立启动、电脑 USB 与纯充电器、静置与高频、battery=1 与 0；复位后先取 battery-trace.log。
- 本轮未执行真机；产物为 `out/rca-2026-12-01/p8/notes.md` 与本文档。
- 复核记录：`AnnibaleBattery.cpp:275-297` 调用序与注释原文逐字核对一致；`IOPMPowerSource.cpp` 的 `properties->setObject` 核对一致；`23-iokit%Kernel%IOPMrootDomain.cpp.patch` 的 gSleepDisabledFlag 0→1 核对一致；`mkjobs.py` 禁用列表含 thermalmonitord 核对一致。
