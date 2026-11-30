# 熄屏、系统休眠与唤醒流程只读分析

适用版本：iOS 26.6.2（23G90）、iPhone18,3／V57AP；项目源码为 `hackios-xnu-kernel` 当前工作树。分析日期：2026-11-30。范围：powerd、SpringBoard、BacklightServicesHost、CoreBrightness、IOMobileFramebuffer、backboardd、xnu 电源管理源码与本项目 MiniIOMobileFramebuffer／MiniAppleARMBacklight。本文是只读分析，未修改代码，未触碰设备。

## 1. 核对

1. 主会话核对 `IOPMLibDefs.h` 第 31～53 行，rootDomain user client selector 编号与 notes 一致：`kPMSleepSystem=2`、`kPMAllowPowerChange=3`、`kPMCancelPowerChange=4`、`kPMSleepSystemOptions=7`、`kPMSetUserAssertionLevels=9`、`kPMActivityTickle=10`、`kPMRequestIdleSleepRevert=17`。
2. 主会话核对 `IOPMrootDomain.cpp` `tellChangeDown` 第 3788～3822 行与 `tellChangeUp` 第 3990～4030 行，WillSleep 使用 `tellClientsWithResponse` 等待确认，唤醒方向先发 WillPowerOn、再发 HasPoweredOn。与 notes 一致。
3. 主会话审阅时补做 IDA 复核：powerd `sub_100019FA8` 的 Idle Sleep 否决与 capability 通知、`sub_10001CC78` 收到 WillSleep 直接 `IOAllowPowerChange`、BLSH `0x225228144` 调 `transitionToDisplayState:withCompletion:`，均一致。
4. 主会话用 idalib 打开 `out/ida/ro-2026-11-30/b2-1b/IOMobileFramebuffer.flat`，核对 `sub_229498C1C`：`0x229498c88` 起取连接、置 selector `0xc`、标量计数 1 并调用连接调用桩。输入为零时在 `0x229498c4c` 先走额外路径，并以 selector `0x11` 做对象内调用。与 notes 一致。
5. 主会话核对 `MiniFramebufferUserClient.inc` 第 245～260 行与 `MiniAppleARMBacklight.cpp` 的 `setProperties`／`MiniAppleARMBacklightFramebufferProperties`：本项目电源 selector 直接返回成功，背光属性只覆盖亮度键。与 notes 一致。
6. 主会话核对 rootDomain 现状：IOPMrootDomain 随 XNU 编入，项目补丁默认拒绝系统休眠。notes 认为内核缺少 rootDomain 实现，与源码不符，第 6、7 节已按源码写。

复核原文见 `out/ida/ro-2026-11-30/b2-1a/review-main.md` 与 `out/ida/ro-2026-11-30/b2-1b/review-main.md`。

## 2. 熄屏到休眠时序表

| 阶段 | 进程或内核对象 | 调用与消息 | 内核需要的行为 | 出处 |
|---|---|---|---|---|
| 配置空闲超时 | powerd | 写入 `kPMMinutesToSleep`、`kPMMinutesToDim` 一类电源超时配置 | 保存超时配置并参与 idle sleep 判定 | powerd `sub_10006338C` 一带；notes 1.4 |
| 空闲判定 | IOPMrootDomain | 统计用户活动、assertion 与超时 | 维持用户活动时间、assertion 位流和 idle sleep timer | `IOPMrootDomain.cpp`；notes 1.4 |
| 睡眠询问 | IOPMrootDomain → powerd／客户端 | `tellClientsWithResponse(kIOMessageCanSystemSleep)` | 给注册客户端发送 CanSystemSleep 并等待答复 | `IOPMrootDomain.cpp:3832-3843` |
| powerd 否决或允许 | powerd | 检查 async assertions、`SystemIsActive`、近期 wake request；调用 `IOAllowPowerChange` 或 `IOCancelPowerChange` | rootDomain user client 实现 selector 3／4 与通知引用 | powerd `sub_10001CC78`、`sub_100019FA8` |
| 进入睡眠前通知 | IOPMrootDomain | `OSKextSystemSleepOrWake(kIOMessageSystemWillSleep)`、`updateConsoleUsers(...)`、`tellClientsWithResponse(kIOMessageSystemWillSleep)` | 消息顺序、优先级客户端和确认等待都要存在 | `IOPMrootDomain.cpp:3788-3822` |
| capability 降低 | IOPMrootDomain → powerd | `kIOMessageSystemCapabilityChange`，CPU／Graphics／Audio／Network 位降低时等待 pre-change 回复 | 发布 `System Capabilities`、capability interest 通知和 `notifyRef` 完成机制 | `IOPM.h:959-983`、`IOPMrootDomain.cpp:4113-4149` |
| powerd 记录睡眠 | powerd | CPU capability 从 1 变 0 且 will-change 时 `notify_post("com.apple.powermanagement.systempowerstate")`，随后 `IOAllowPowerChange` | powerd 能读取 capability 参数并确认 | powerd `sub_100019FA8` |
| 睡眠取消 | IOPMrootDomain | `systemDidNotSleep()` 后广播 `kIOMessageSystemWillNotSleep` | 重启 idle sleep timer，必要时补发 capability did-change | `IOPMrootDomain.cpp:3914-3978` |

## 3. 唤醒到亮屏时序表

| 阶段 | 进程或内核对象 | 调用与消息 | 内核需要的行为 | 出处 |
|---|---|---|---|---|
| 唤醒事件进入内核 | IOPMrootDomain／电源驱动 | 按唤醒源更新 `Wake Type`、`Wake Reason`，发布新的 `SleepWakeUUID` | rootDomain 属性可读，唤醒原因在睡眠前清理、唤醒后重新发布 | `IOPMrootDomain.cpp:11398-11435` |
| 系统恢复通知 | IOPMrootDomain | ON_STATE 路径先 `tellClients(kIOMessageSystemWillPowerOn)`，再 `tellClients(kIOMessageSystemHasPoweredOn)` | 保证消息顺序与客户端掩码 | `IOPMrootDomain.cpp:3990-4030` |
| capability 恢复 | IOPMrootDomain → powerd | capability 升高时等待 post-change 回复，最后写回 `System Capabilities` | capability interest 通知和确认机制继续可用 | `IOPMrootDomain.cpp:7005-7010` |
| powerd 状态刷新 | powerd | 收 HasPoweredOn、capability 恢复；读取 `kern.sleeptime` 并刷新时间状态 | 提供 `kern.sleeptime` 与 rootDomain 属性 | powerd `sub_10001A930` |
| 用户活动状态 | IOPMrootDomain | 写 `IOPMUserIsActive` 并发送 `kIOPMMessageUserIsActiveChanged` | 属性与消息需要存在 | `IOPMrootDomain.cpp:9165-9182` |
| 亮屏请求 | SpringBoard `SBBacklightController` | 电源键、通知、抬起唤醒、充电等事件源进入 `setBacklightState:source:animated:completion:`，创建 `BLSBacklightChangeRequest` | 事件源本身先到达对应用户态服务；该路径没有统一读取 `kern.wakereason` 的证据 | SpringBoard `0x22437412c` |
| BLS 状态机 | BacklightServicesHost | `performChangeRequest:`，按 AOD／flipbook／目标模式决定 CA 与 CoreBrightness 顺序 | CA display state 与 CoreBrightness display mode 都要能完成回调 | BLSH `0x225228144` 一带 |
| 面板与背光 | CA／CoreBrightness → IOMFB／backlight | CA `transitionToDisplayState:withCompletion:`；CB `transitionToDisplayMode:withDuration:error:`；IOMFB selector 12 改电源，背光属性改亮度 | selector 12 保存并执行电源状态变化，背光服务实现亮度属性与完成通知 | IOMFB `sub_229498C1C`；CoreBrightness 字符串与方法表 |

## 4. powerd 与内核 IOPM 契约

### 4.1 powerd 持有的两条 rootDomain 通道

powerd plist 启动 `/System/Library/CoreServices/powerd.bundle/powerd`，公布 `com.apple.PowerManagement.control`、`com.apple.iokit.powerdxpc` 等 Mach 服务。初始化函数 `sub_10006338C` 先登记服务，再经 `IORegistryEntryFromPath(kIOMainPortDefault, "IOPower:/IOPowerConnection/IOPMrootDomain")` 取 rootDomain。

`sub_10004D9D0` 使用 type 0 user client 打开 rootDomain，注册 `IOPMSystemCapabilityInterest`，读取 `System Capabilities`。`IORegisterForSystemPower` 建立另一条系统电源连接，回调为 `sub_10001CC78`。两条通道都会使用 `IOAllowPowerChange`／`IOCancelPowerChange`，职责不同。

### 4.2 休眠发起方式

rootDomain user client selector 定义来自 `hackios-xnu-kernel/xnu-src/xnu-12377.121.6/iokit/IOKit/pwr_mgt/IOPMLibDefs.h` 第 31～53 行。`RootDomainUserClient.cpp` 第 104～119 行要求本地用户或管理员权限，并把请求者 pid 写入 `SleepRequestedByPID`。

powerd 二进制本轮未见直接调用 rootDomain `kPMSleepSystem`／`kPMSleepSystemOptions` 的调用点；该否定结论受 xref 覆盖完整性限制。已确认的空闲休眠路径是 powerd 配置超时与 assertion，内核 IOPMrootDomain 根据用户空闲和 assertion 状态发起迁移。

### 4.3 powerd 对睡眠消息的处理

`IORegisterForSystemPower` 回调 `sub_10001CC78` 收到 `kIOMessageCanSystemSleep` 后检查 async assertion 客户端，收齐答复再允许或取消；收到 `kIOMessageSystemWillSleep` 后在本体路径直接 `IOAllowPowerChange`；收到 WillNotSleep／WillPowerOn／HasPoweredOn 后刷新内部状态。

capability 回调 `sub_100019FA8`（经 `IOServiceAddInterestNotification("IOPMSystemCapabilityInterest")` 注册）也处理 CanSystemSleep。`Last Sleep Reason` 为 `Idle Sleep` 时，powerd 检查 `SystemIsActive` assertion 与 8 秒内的 wake request（暗唤醒态跳过后者），存在任一项即取消；CPU capability 关闭的 will-change 先发 `com.apple.powermanagement.systempowerstate` 通知，没有登记的客户端要通知时立即确认，否则等客户端应答后再确认。

## 5. 显示、背光与唤醒来源契约

### 5.1 SpringBoard 与 BacklightServicesHost

`-[SpringBoard _prepareBacklightServices]`（SpringBoard 共享缓存地址 `0x22447b9a4`）创建 `SBBacklightPlatformProvider`，启动 BacklightServicesHost，再完成初始化。`BLSBacklight` 在宿主进程使用 `BLSPendingBacklightProxy`，非宿主进程使用 `BLSXPCBacklightProxy`。

`-[SBBacklightController setBacklightState:source:animated:completion:]`（`0x22437412c`）是统一入口。它更新状态与 backlight factor、通知 observer、创建 `BLSBacklightChangeRequest`，随后 `_performBacklightChangeRequest:completion:` 交给 BLS。

### 5.2 CA 与 CoreBrightness 的顺序

`BLSHBacklightOSInterfaceProvider` 初始化时从 `CADisplay mainDisplay` 取 `stateControl`，同时创建并 activate CoreBrightness 的 `CBDisplayStateClient`。`transitionToCADisplayState:`（BLSH `0x225228144`）最终调用 `transitionToDisplayState:withCompletion:`。

BLSH 日志同时包含 `shouldTransitionCBBeforeCA`、`core animation completed transition to display state`、`core brightness completed switch to flipbook state` 等字段。结论是 CA 与 CoreBrightness 的先后由显示状态机按 AOD、flipbook 与目标模式动态决定，没有固定单向顺序。

### 5.3 IOMobileFramebuffer 与背光

`IOMobileFramebufferRequestPowerChange` 的本地实现从 IOMobileFramebuffer 共享缓存地址 `0x229498c1c` 开始。关键反汇编：

```text
0x229498c4c  CBNZ W1, 0x229498c88      ; 输入非零跳过额外路径
0x229498c7c  MOV  W1, #0x11            ; 输入为零时的对象内 selector
0x229498c88  LDR  W0, [X19,#0x14]      ; user client 连接
0x229498c90  MOV  W1, #0xC             ; selector 12
0x229498c94  MOV  W3, #1               ; 一个标量输入
```

`IOMobileFramebuffer.framework` 还导出 `IOMobileFramebufferEnablePowerNotifications` 与 `DisablePowerNotifications`。BLS／CA 是否依赖该通知完成状态机仍未确认。

CoreBrightness 字符串包含 `DisplayPowerOff`、`DisplayMode`、`DisplayModeChangeComplete`、`DisplayBrightness`、`IOMFBBrightnessLevel`、`brightness`、`brightness-nits`、`IODisplayParameters`。BrightnessControl 的 `BCAppleBacklightBrtControl` 有 `setProperty:value:error:`、`setNits:error:`、`getNitsWithError:` 等方法。

### 5.4 唤醒来源识别

电源键、通知、抬起唤醒和充电插入分别由对应事件源进入 SpringBoard 的统一亮屏路径。notes 已核对的入口包括 `SBBacklightController setBacklightState:source:animated:completion:` 及 BLS request 的 source 字段。现有证据没有显示这些路径统一读取 `kern.wakereason`；`kern.wakereason` 仍可作为内核侧诊断信息，不能替代事件分发。

## 6. 本项目现状与差异

1. `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOMobileFramebuffer.cpp:55-64` 已把 `kFBMethodRequestPowerChange` 定义为 12，与原生 selector 一致。
2. `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferUserClient.inc:253-255` 把 `kFBMethodSwapSignal`、`SwapCancel`、`SwapCancelAll`、`RequestPowerChange`、`ChangeFrameInfo` 合并处理并直接返回 `kIOReturnSuccess`。
3. `MiniAppleARMBacklight.cpp` 的 `AppleARMBacklight::setProperties` 处理 `brightness`、`brightness-nits`、`DisplayBrightness` 与 NVRAM seed；`MiniAppleARMBacklightFramebufferProperties` 只接受含 `IOMFBBrightnessLevel` 的字典。
4. 对上述两个显示与背光文件用限定目录 `git grep` 查 `setPowerState`、`requestPowerChange`、`kIOMessage`，未发现电源管理回调实现。
5. IOPMrootDomain、rootDomain user client、capability interest、睡眠确认状态机，以及 `System Capabilities`、`Wake Type`、`Wake Reason`、`SleepWakeUUID`、`IOPMUserIsActive` 属性都随 XNU 源码（`iokit/Kernel/IOPMrootDomain.cpp`、`RootDomainUserClient.cpp`）编入本项目内核，powerd 依赖的 rootDomain 契约已经存在。
6. 项目补丁 `hackios-xnu-kernel/xnu26/patches/23-iokit%Kernel%IOPMrootDomain.cpp.patch` 把 `gSleepDisabledFlag` 默认置 1，系统休眠请求一律被拒绝，熄屏后系统保持运行，侧键或轻点唤醒屏幕；启动参数 `syssleep=1` 恢复原行为。补丁注释记录的原因：锁屏后 powerd 数秒内请求休眠，请求进入 `IOCPUSleepKernel()`，单核时立即返回并反复进出睡眠，多核时停在等待其他处理器下线。待办见 P9。

## 7. 本项目需要补的契约

1. 系统休眠的平台侧：rootDomain 消息与确认由 XNU 提供，缺的是 `IOCPUSleepKernel()` 让其他处理器下线并恢复的能力，以及能把 SoC 拉回的唤醒源（电源键、触摸、充电插入、基带）。补齐之前保持默认拒绝休眠。
2. IOMobileFramebuffer selector 12：保存电源状态并按输入切换 scanout／面板电源；输入为零时的 selector `0x11` 前置路径语义需先查清。
3. 电源通知：实现 `EnablePowerNotifications`／`DisablePowerNotifications` 对应的最小语义，使 CA／BLS 状态机能等待状态稳定。
4. 背光服务：除亮度键外，确认并实现 `DisplayPowerOff`、`DisplayMode`、`DisplayModeChangeComplete` 的最小行为；AOD／flipbook 语义需继续逆向 CoreBrightness 与 BLSH。
5. 唤醒事件分发：开启系统休眠后，电源键、通知、抬起唤醒、充电插入需要有能到达 SpringBoard 或对应服务的事件链；仅用 rootDomain 的 `Wake Reason` 字符串不能完成用户态分发。

## 8. 推测

1. `BLSBacklightChangeRequest` 的 source 数值中，3 很可能表示电源键，`0xa` 表示通知，`0x14` 表示抬起或运动类唤醒。依据仅是调用点上下文，二进制内未找到符号表。
2. IOMobileFramebuffer 输入为零时的 selector `0x11` 前置路径可能用于释放 scanout 资源或进入低功耗准备。依据是它只在电源输入为零时执行，且涉及 `com.apple.TritiumVSHCompensation.CumulativeOnTime` 字符串。
3. backboardd 在亮灭屏主流程中主要承担亮度、HID 与安全黑屏覆盖层角色，显示电源状态机集中在 SpringBoard／BLSH。依据是 backboardd 未链接 BacklightServicesHost，也未发现直接调用显示电源 selector。

## 9. 缺口

1. 需要继续反编译 IOKit.framework 中 `IOPMSleepSystem`／`IOPMSchedulePowerEvent` 的用户态实现，确认哪些进程和 entitlement 会发起 demand sleep。
2. 需要完整逆向 BLSH 显示状态机，确认 CA 与 CoreBrightness 在 AOD、flipbook、普通熄屏和普通亮屏下的精确顺序。
3. 需要确认 `IOMobileFramebufferEnablePowerNotifications` 的通知类型、交付时机与 selector 12 完成语义。
4. 需要确认输入为零时 selector `0x11` 前置路径的具体对象与参数，当前只能确认调用形状。
5. 本地没有苹果 kernelcache，无法核对 Apple 原生 `IOMobileFramebuffer` 内核驱动、背光驱动和 IOPMrootDomain 平台扩展的实际电源操作。
## 10. 统计与产物

- 子题 1a：已确认 8 组、推测 3 条、缺口 5 条；notes 在 `out/ida/ro-2026-11-30/b2-1a/notes.md`。
- 子题 1b：已确认 24 条、推测 5 条、缺口 6 条；notes 在 `out/ida/ro-2026-11-30/b2-1b/notes.md`。
- 主会话复核记录：`out/ida/ro-2026-11-30/b2-1a/review-main.md`、`out/ida/ro-2026-11-30/b2-1b/review-main.md`。
- 主要 IDA 输入：`out/ida/ro-2026-11-30/t2a/powerd.i64`、`out/ida/ro-2026-11-30/b2-1b/backboardd.i64`、`out/ida/ro-2026-11-30/b2-1b/SpringBoard.flat.i64`、`out/ida/ro-2026-11-30/b2-1b/BacklightServicesHost.flat.i64`、`out/ida/ro-2026-11-30/b2-1b/IOMobileFramebuffer.flat`。
