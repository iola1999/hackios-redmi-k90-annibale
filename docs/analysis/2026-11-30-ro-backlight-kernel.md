# 亮度属性的内核侧发布与消费只读分析（题 9）

跟进：`docs/analysis/2026-11-30-ro-brightness-edr-hbm.md` 缺口 4。适用版本：iOS 26.6.2（23G90）kernelcache；地址为 kernelcache 地址。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-9/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话独立复核两条：

1. decompile `setPropertiesGated`（kc 0xfffffe00084b1ba8）：brightness-nits-max 双槽（+256 活槽/-65536 哨兵回退 +260）、BrightnessMilliNits/MicroAmps/rawBrightness 回写链、millinits 换算式 `(1000*v)>>16`。复核成立。
2. 项目对照：git grep 确认 MiniAppleARMBacklight.cpp 已实现 IODisplayParameters（行 236）与 IOMFBBrightnessLevel 引用；`brightness-nits-cap`、`BLNitsCap` 项目零命中。复核成立。

## 2. 发布者（已确认）

`AppleARMBacklight::start`（kc 0xfffffe00084ab074，属 `com.apple.driver.AppleARMPlatform` 内 personality，无独立 kext）发布 IODisplayParameters：`brightness`/`rawBrightness`/`BrightnessMilliNits`/`BrightnessMicroAmps` 各含 `{min,max,value}` 子字典；辅助函数 `sub_FFFFFE00084AF4D8` 逐步回写 `uncalMilliNits` 等中间值。`BrightnessMilliNits` 字符串在全 kernelcache 仅此一处命中。backlight 服务无 user client（`BacklightUserClient` 零命中），用户态全走注册表属性接口。

## 3. 四个键的消费（已确认）

- VirtualBrightnessLimits：内核零消费者（否定性确认），纯用户态契约，只落注册表属性。
- brightness-nits-cap：`AppleARMBacklight::setPropertiesGated`（kc 0xfffffe00084b1ba8）钳入对象字段 +376，以 +420/+428 为上下界；另有 brightness-nits-max 双槽机制（+256 活槽/+260 持久槽，哨兵 -65536 回退、0 禁用）。注意三个不同的键：DT 键 `brightness-nit-cap`（无 s，仅开机初值）、服务键 `brightness-nits-cap`、`brightness-nits-max`。用户态 CoreBrightness 只写 `brightness-nits-cap`；`brightness-nits-max` 写入方未定位（缺口）。
- IOMFBBrightnessLevel：IOMFB 运行时属性编号 19（IOMobileGraphicsFamily 命名大 switch `sub_FFFFFE0009D37E54` case 19）；键表在 AppleMobileDispH18P-DCP DATA 区（0xfffffe000b3d8430 起连续 11 项）与 IOMobileGraphicsFamily DATA_CONST 两处。管道类 UnifiedPipeline2：`start_hardware_boot`（0xfffffe0008ede2cc）把键表注册进 vtable+1176。

## 4. 用户态改亮度后的内核路径（已确认，关键发现）

换算链：分数→marketing 表插值→校准曲线→两级内核尼特 cap→nits2DAC/mA2DAC→DBV 补偿→反算 CurrentNits 回写 IODisplayParameters。framebuffer 关闭时属性合并进 +264 待决字典，待 `handleMessageGated`（0xfffffe00084b131c）收到恢复消息后重放。

关键发现（已确认+推测）：

- V57 设备树 `/backlight` 节点缺 `function-backlight_update`；ARMfn 解析器（0xfffffe0008476c24）确认只读 backlight 节点自身属性。
- 同步、定时（0xfffffe00084af8e0）、渐变三条硬件写路径全部收敛到 +288 这一个 ARMfn；backlight 服务写入在 V57 必然返回 3758097088，落不了硬件。
- 服务实质承担状态记账、IODisplayParameters 发布、NVRAM 持久化角色。
- 真机面板写入应走 IOMFBBrightnessLevel→IOMFB/AppleCLCD2→DCP 路径（推测，证据较强）。

## 5. EDR 内核侧上限（已确认：有，分层）

内核完全不认识 `edr-max-nits`/`EDR*Headroom`/`MaxNitsEDR`（零命中），EDR 余量计算纯用户态。

内核侧两类钳制执行点：backlight 驱动的 nits-cap/nits-max 两级；显示驱动侧 `BLNitsCap`/`RTPLCBLNitsScaler`/`IOMFBIndicatorNitsCap`。用户态 CoreBrightness 写 `BLNitsCap`；RTPLC 遥测键 `RTPLC_Nits_Cap`/`RTPLC_Bright_Capped` 在 AppleMobileDispH18P-DCP。

`backlight-calibration-parameters`（含 lMaxPanel/lMaxProduct 等 10 键）由 `exportCalibration`（0xfffffe00084aa5a4）发布，经 DCP Expert vtable+1352 命令 67 转发进 DCP 协处理器。AppleCLCD2 侧 `sub_FFFFFE0008EDF9C8` 反向读该字典取 lMaxPanel（回退 lMaxProduct）。

## 6. 项目对照（已确认，git grep 核对）

已实现（`hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp`）：IODisplayParameters 三键（行 233-236）、`DisplayBrightness`{NitsPhysical/Nits}（行 475-494）、`brightness`/`brightness-nits`（行 742）、`IOMFBBrightnessLevel` 转发（行 754-767；`MiniIOMobileFramebuffer.cpp` 行 367）。

未实现：`brightness-nits-cap`、`BLNitsCap`、`AmbientBrightness`、`IOMFBIndicatorBrightnessNits`、`backlight-level` NVRAM、framebuffer 关闭期待决机制、PreStrobe/DPB/MIE factor。用户态写这些键时项目内核无消费者，RTPLC 动态压亮与 EDR 内核钳制不生效；副作用方向是亮度不会被额外压低。

## 7. 缺口与统计

缺口 4 条（notes 第 6 节）：V57 面板 DBV 最终 DCP 写入点与 AFK 命令集；IOMFB 属性 19 的 apply 换算函数；brightness-nits-max 用户态写入方与主用键；BLNitsCap 的 DCP 消息格式。统计：已确认 25、推测 4、缺口 4。IDA：kernelcache 会话 82f637c8 保持打开。注意：AppleMobileDispH18P-DCP 扫描输出中的 AppleMobileFileIntegrityUserClient 是跨 fileset 边界污染，勿引用。
