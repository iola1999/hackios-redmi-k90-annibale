# AppleSMC 温度分发只读分析（题 8）

跟进：`docs/analysis/2026-11-30-ro-thermalmonitord.md` 缺口 3。适用版本：iOS 26.6.2（23G90）kernelcache；地址为 kernelcache 地址。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-8/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话独立复核两条：

1. 方法表 kc 0xfffffe00080192d8 逐字节核对：sel0 scalarOut=1、sel1/sel2 structOut=60、sel3 structIn=88、sel4 scalarOut=1。复核成立。
2. 设备树 `/arm-io/smctempsensor0`（devicetree.txt:4722）：sensor='mTPLmTLLmETW'、timerInterval=1000ms、compatible='smc-tempsensor'。复核成立。
3. 入库前主会话另行复核 sel2 handler（kc 0xfffffe0009244a30）：经 gated 调用（sub_FFFFFE0009265200）把 dispatcher 对象 +236 起的 60 字节值表拷进 structOutput，structOutput 为空时返回 0xE00002BC。复核成立。

## 2. 类与设备树（已确认）

相关内核扩展只有 `com.apple.driver.AppleSMC`。AppleSMCSensorDispatcher 匹配设备树 `smc-tempsensor` 节点（V57 为 `/arm-io/smctempsensor0`，sensor 属性仅 3 键 `mTPL`/`mTLL`/`mETW`，timerInterval=1000ms）。user client 类 AppleSMCSensorDispatcherUserClient，打开需 entitlement `com.apple.private.smcsensor.user-access`。

## 3. selector 0～3 契约（已确认）

方法表在 kc 0xfffffe00080192d8，7 项旧式 IOExternalMethodDispatch：

- sel0：返回 scalar 数量（最多 15），scalarOut=1。
- sel1：拷出 60 字节键表（DT 字节经 bswap32 的大端 4CC），structOut=60。
- sel2：拷出 60 字节值表（SMC 键原始字节透传，读失败写 sentinel -12700），structOut=60。
- sel3：输入 88 字节 = count(≤5) + 最多 5 组 {u32 键 + 4 字节未用 + 8 字节数据}，structIn=88。

## 4. 编码与 selector 3 语义（已确认）

值槽是类型无关 u32 透传，编码按键而定：thermalmonitord 的 `getTemperatureFromSMCForKey` 按 `raw/65535.0*100` 转 centi-°C（16.16 量级定点），`getFloatValueFromSMCForKey` 把同一槽位按 float 位型读。selector 3 是把可写键（属性位 0x40）的值直写进 SMC 协处理器，与 dispatcher 键表无关；thermalmonitord 内该方法无调用点，实际交换写入走直连 AppleSMC 服务 user client（scalar 0/1 + struct 2，0xA8 字节 SMCParamStruct）写 zETM/zECm 组。

## 5. Tarc 来源（已确认+推测）

V57 dispatcher 键表不含 Tarc（kernelcache 全量扫描两种字节序零命中），`getValueFromSMCForKey('Tarc')` 必返回 -1，V57 真机上 Tarc 走 IOHID 回退路径（推测由 AOP/SPU 固件通道经 AppleSPUHIDDriver (0xFF00,5) 发布）。三键消费方：mTPL/mTLL 是热压力/通知等级整数（`handleMCSThermalPressure` 注入系统通知链，生产者疑为基带，依据 `/baseband` 的 `smc-thermal-report-version=2`），mETW 是 early thermal warning 辅助标量。否定性证据：AppleEmbeddedTempSensor 全系 IONameMatch 最高只到 t8030，V57 无匹配节点，die 温度感知已移到 PMP 协处理器。

## 6. 项目现状（已确认，git grep 核对）

无 AppleSMCSensorDispatcher 实现。已有 `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleSMC.cpp` stub（103 行），其契约与苹果官方 AppleSMC user client 契约（scalar 0/1 + struct 2 0xA8）完全同构，交换写入路径能走完但全部键报 not found。

## 7. 缺口与统计

缺口 5 条（notes 第 8 节）：mTPL/mTLL/mETW 固件侧写入点（需 t8150smc 固件）、selector 3 真实调用方（需 rootfs entitlement 扫描）、Tarc/TVRM 的 IOHID 发布者（需真机枚举或 AOP 固件，与题 7 缺口衔接）等。统计：已确认 21、推测 4、缺口 5。IDA：kernelcache 会话 82f637c8 保持打开；thermalmonitord 会话 d30c84c8 由子 agent 自开未关，后续不需要时主会话可关闭。方法学注意：kernelcache DATA_CONST 原始字节是 chained fixup 编码，表类证据以 IDA 修复后内存视图为准。
