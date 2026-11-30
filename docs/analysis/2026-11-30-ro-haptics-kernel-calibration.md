# 触觉驱动对校准数据的使用只读分析（题 11）

跟进：`docs/analysis/2026-11-30-ro-charging-haptics.md` 第 164、274、365 行一带的 kernelcache 缺口。适用版本：iOS 26.6.2（23G90）kernelcache；地址为 kernelcache 地址。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-11/notes.md`（198 行 15 节，含 decomp/ 25 个反编译存档），主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话独立复核两条：

1. `identity_v57.h` 行 164-172：/product/haptics 三键与值 1/1/2 逐字一致。复核成立。
2. kernelcache 流式扫描：`com.apple.ahs.userclientaccess`、`AHSFirmwareReadyNotifier`、`AppleHapticsSupportLEAP`、`tcal-cal` 四个字符串全部命中。复核成立。
3. 入库前主会话按地址复核（上面两条只核了源码与字符串）：`AHSCal::copySystemCalData`（kc 0xfffffe0008cae898）依次读 pscl、tcal、clcl、ccal 的 `-cal` 属性，回退条件见第 3 节；`attemptFirmwareSetup`（kc 0xfffffe0008cb2484）在 AKCI 固件装配请求成功且参数 bit0 为 1 时创建 notifier 并存入对象 +296，创建失败打 `failed to find FW ready nub` 并返回 0xE00002BC。复核成立。

## 2. 类与 user client（已确认）

6 个相关 kext：AppleHapticsSupportLEAP（主驱动，IOUserClientClass `AppleHapticsSupportUserClient`，entitlement `com.apple.ahs.userclientaccess`；另有 AHSPowerInterface/AHSPowerInterfaceUserClient，entitlement `com.apple.ahs.poweruserclientaccess`）、AppleHapticsSupportNVM（AppleHapticsSupportArcEEPROM，V57 无匹配节点、不实例化）、IOPHaptics（IOPHaptics+IOPHapticDebug，V57 实际路径）、AppleAOPHaptics（V57 设备树无 aop-audio-haptic 节点、不实例化）、IOPAudio(LEAP/HapticsLEAP)ControlDevice（驻车信息）。

## 3. TCal/PSCl/CLCL 读取链（已确认）

内核不解析 `syscfg/Xxx` 路径——真机上由 iBoot 把 DT 字符串占位符替换成二进制校准数据（kernelcache 全量扫描内核无 syscfg 解析器；项目 mkidentity.py 佐证）。AppleHapticsSupportLEAP 的 `AHSCal::copySystemCalData`/`getSysconfigBlob` 直接读 provider 上已成 OSData 的 `tcal-cal`/`pscl-cal`/`clcl-cal`/`ccal-cal` 属性。某项缺失时，只有它在调用方传入的掩码里（pscl 0x22、tcal 0x11、clcl 0x4、ccal 0x8）才改读对应的 `-cal-mi`，两者都缺时该函数只打日志并把该项置空。

validateCal 校验版本/长度/u16 校验和后拆成 float 字段，三种用法：按实测谐振 f0 选固件系数仓（f0_min/f0_max 区间匹配，发布 `MatchingCoeffBinIndex`）；`createCalDerivedCoeffs` 用 2πf0 与 1/48000 采样周期推导闭环控制器系数；经 `HapticsBootActions` 五类动作把系数补丁打进固件再经 AKCI 通道下载到执行器。校准内容另发布 `PSClVersion`/`TCalVersion`/`ModuleSerial`/`ModuleF0` 服务属性。另：AppleEmbeddedAudio 把 `actuator-calibration`/`codec-calibration` 打包成 {TCal, CCal} 字典发布为 `actCal` 属性（kc 0xfffffe00088512fc）。

## 4. AHSFirmwareReadyNotifier 发布条件（已确认）

类在 AppleHapticsSupportLEAP 内（实例 136 字节、最小 IOService 子类，与项目重实现同构）。固件 XML 载荷经 AKCI 回调到达→校验→系数修补→`attemptFirmwareSetup` 发送 AKCI 固件装配请求成功后才实例化 notifier；attach/start 的 provider 是驱动本体（项目挂 IOResources，IOServiceFirstMatch 语义等价）。另发布 `FirmwareReadyTimestamp` 毫秒时间戳（项目未实现，不影响匹配）。装配失败打 `failed to find FW ready nub` 不发布。

## 5. /product/haptics 键（已确认否定性）

`closed-loop`/`power-control-features`/`supports-3rd-party-haptics`/`controller-coeff-cal` 在全 kernelcache 零命中——内核不消费。`closed-loop` 的消费方是用户态 MobileGestalt（libMobileGestalt.dylib 含 `ClosedLoopHaptics` 字符串）。项目 loader 拷贝 closed-loop=1/supports-3rd-party-haptics=1/power-control-features=2 三键（identity_v57.h 行 165-172）。

## 6. 电压/电流/功率限制（已确认主体）

内核无波形电压/电流钳制逻辑——电压类字符串全部是固件遥测符号名，仅会话末读出做分析。功率链：DT `/product/audio` 的 actuator-cpms-bgd 系列与 `peak-power-range`/`thermal-budget-range` → IOPHaptics 读取 → LEAP 经 ARM 函数收动态预算 → 转发执行器固件；AHSPowerInterface 发布 Minimum/MaximumSupportedBatteryBudget 属性；power user client 选择器 1/2 供特权用户态写 peak/average 预算。限制执行者在固件，内核只转发；项目 `annibale_haptic.c` 的 `vmax_ios_mv` 是自建等价物（boot-arg `haptic_vmax_mv` 可调）。

## 7. 缺口与统计

缺口 6 条：sub_FFFFFE000ADB107C 确切身份、4 个去混淆 base64 键名原文、校准 blob 完整字段布局、power-control-features/controller-coeff-cal 确切消费方、AKCI 载荷方向与 FUD 路径主次（需真机日志）等。统计：已确认 22、推测 5、缺口 6。IDA：kernelcache 会话 82f637c8 只读，由主会话处置。
