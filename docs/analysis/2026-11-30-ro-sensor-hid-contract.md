# 传感器 HID 接入契约只读分析

适用版本：iOS 26.6.2（23G90）、iPhone18,3／V57AP。分析日期：2026-11-30。范围：backboardd、locationd、CoreMotion、CoreBrightness、HID 插件、IOKit/IOHIDLib 与 V57AP 设备树；不修改代码，不触碰设备。

## 1. 核对

分析会话的主 agent 对三个子题各抽查了关键「已确认」结论，结果一致：

1. backboardd `sub_10000B884`：服务对象 ivar（`a1+128`）为空时打 `missing accel HID service plugin (setUpdateInterval:%g)`，非空时把秒乘 `1000000.0` 后写 `ReportInterval`。
2. backboardd `-[BKOrientationManager _initWithDeviceOrientationManager:]`：0x10009acb8 的 `initWithUsagePage:usage:builtIn:dataProvider:` 参数为 `65280, 3, 1`；初始化时先调用两个 missing 打印函数，再 `startObserving`。
3. CoreMotion `sub_19C615CF8`：检查事件 type 13；字段 0xd0003 为 1 时丢弃（shake），否则读 0xd0000/1/2 为 X/Y/Z。
4. CoreMotion `sub_19C84CC7C`：经 IOService 匹配取服务并读 CF 属性，调用者为 `CLMagnetometerCoexistenceLocal::copyCompassCalibrationData()`。helper 参数 `"compass"`、`"compass-calibration"` 的精确传入来自子 agent 的指令级分析，IDA 反编译未直接展开。

主会话审阅时另核对两处：

1. backboardd `+[BKHIDUISensorConfiguratorFactory _proximityServiceWrapper]`（0x10006B790）：匹配字典键为 `DeviceUsagePage`、`DeviceUsage`，两个 NSNumber 常量（0x10010FA88、0x10010FAA0）的 +16 处整数分别为 0xff00 与 8。与第 4 节第 8 条一致。
2. `hackios-xnu-userland/userland/src/services/input26_service.c`：`HID_USAGE_APPLE_PROXIMITY` 定义为 0x0005，`make_service_ext(..., HID_PAGE_APPLE_VENDOR, HID_USAGE_APPLE_PROXIMITY, ...)` 注册接近传感器服务。与第 4 节第 19 条一致，本项目接近传感器的 usage 与 backboardd、设备树的 8 不符。

## 2. 服务发现与匹配

### 1. HID 事件系统架构与服务创建契约

#### 已确认

1. **服务插件目录结构**：`/System/Library/HIDPlugins/` 分 `ServicePlugins/`（服务创建插件）与 `ServiceFilters/`（服务过滤/转换插件），另有一层放 `ColourSensorFilterPlugin`、`IOHIDEventProcessorFilter` 等。每个插件 Info.plist 带 `Matching` 字典（IOKit 风格匹配键：`DeviceUsagePairs`、`Transport`、`VendorID`、`HIDServiceSupport` 等）决定插件接管哪些 HID 服务。
2. **通用服务创建者是 IOHIDEventServicePlugin**：`ServicePlugins/IOHIDEventServicePlugin.plugin/Info.plist` 的 Matching 只有一条 `HIDServiceSupport = true`，`NSPrincipalClass = IOHIDEventServicePlugin`。
  - 二进制内有 `initWithService:`、`matchService:options:score:`、`IOServiceOpen`/`IOServiceClose`、日志 `0x%llx: IOServiceOpen failed: 0x%x`、`kIOHIDEventServiceUserClientCopyEvent:0x%x type:%d event:%@`。
  - 即：内核只要在 IOService 平面发布带 `HIDServiceSupport = true` 属性的服务对象，通用插件就会 `IOServiceOpen` 它并用 `IOHIDEventServiceUserClient` 命令拷贝/投递事件，在 HID 事件系统里生成对应 service。**ServicePlugins 目录里没有任何加速度计/陀螺仪专用插件**（只有手柄、触控类），运动传感器服务全部由这个通用插件创建。
3. **backboardd 的"missing accel HID service plugin"含义**：backboardd 的加速度计客户端对象在 +0x80（十进制 128）偏移持有 HID 服务对象；该指针为 nil 时打印 `missing accel HID service plugin (setUpdateInterval:%g)`（bb sub_10000B884，字符串 bb 0x1000f765f）和 `missing accel HID service plugin (setInterruptEventThresholds:%g)`（bb sub_10000BA8C，字符串 bb 0x1000f7608）。本项目的 input26 用户态虚拟服务只注册了接近传感器与环境光服务，事件系统里没有加速度计服务，所以该指针为 nil，错误对应的是加速度计服务缺失，与插件缺失无关。
4. **传感器过滤插件按 usage pair 认领服务**（全部来自 plist Matching 字典，`DeviceUsagePairs` 每项为 `{DeviceUsagePage, DeviceUsage}`）：
   - 接近传感器：`AppleProxServiceFilter` 匹配 page 65280 (0xFF00) usage 8，`Transport = SPU`，`VendorID = 1452`（Apple）。
   - 指南针：`AppleSPUAccCompassPlugin`/`AppleSPUDispCompassPlugin` 匹配 page 0xFF00 usage 10，`Transport = SPU`，另带 `compass-acc-compensation`/`compass-disp-coex` 键。
   - 亮度（自动亮度相关）：`EXBrightHIDPlugin` 匹配 page 0xFF00 usage 98，`NSPrincipalClass = EXBrightHIDPlugin`。
   - 电源统计：`IOHIDSensorPowerLoggingFilter` 匹配一组传感器 usage pair：page 0xFF00 usage 3、9、10、27、30、86、90；page 32 (0x20，HID 传感器标准页) usage 49；page 65292 (0xFF0C) usage 1、4、5、7、8。
5. **SPU 是传感器传输通道**：上述插件的 `Transport = SPU` 与 CoreMotion 内的 `IOProviderClass`/`AppleSPUHIDDevice` 字符串（CM 0x19ca0101c/0x19ca0102c 及对应 CFString）互相印证——真机上传感器由 AppleSPU 协处理器驱动以 `AppleSPUHIDDevice` 类对象发布，`Transport` 属性为 `SPU`。

#### 推测

1. 内核侧要补的对象应当是 IOHIDEventService 族（IOHIDFamily 内核类）实例，属性至少包括：`HIDServiceSupport = true`、`DeviceUsagePairs`（或 `PrimaryUsage`/`PrimaryUsagePage`）、`Transport = SPU`（若要走 SPU 过滤插件路径）、`VendorID = 1452`、`Built-In = true`。通用插件不检查 usage，理论上只要 `HIDServiceSupport = true` 就能建服务；usage pair 决定是否被各 ServiceFilter 加工以及是否被 CoreMotion/backboardd 认领。

### 2. CoreMotion 的服务发现与匹配

#### 已确认

1. **中心管理类 CLIoHidInterface**：枚举/持有 IOHIDServiceClient，日志 `[CLIoHidInterface] New IOHIDServiceClientRef for usage pair {%{public}d, %{public}d} just became available.`；`serviceMatchesProperties`（CM 0x19c6268b4）逐条比对服务属性与匹配字典；Device 对象在 +0x10 存 usage、+0x14 存 usagePage，用 `IOHIDServiceClientConformsTo(service, usagePage, usage)` 过滤（封装点 CM 0x19c626ecc）。
2. **匹配字典的构建**（`CLAccelerometer::openHidDevice` CM 0x19c61a340，`CLGyro::openHidDevice` CM 0x19c621834）：创建 NSMutableDictionary，查询 `IMULocationID` 配置键，非零时把 LocationID 以 NSNumber 插入匹配字典（CM 0x19c61a404–0x19c61a454）；函数引用 `PrimaryUsagePage`/`PrimaryUsage`/`LocationID`/`Built-In`/`Transport`/`DeviceUsagePairs` CFString 键。随后把字典交给设备对象（CM 0x19c61a594 调 0x19c63c1a4），并用 `paciza` 签名注册事件回调（加速度计回调 CM 0x19c615cf8，陀螺回调 CM 0x19c63e93c，注册函数 CM 0x19c624874）。
3. **键盘运动流匹配的静态字典**（CM __const 区，地址见汇总）：`{PrimaryUsagePage: 0x20, PrimaryUsage: 0x73, ProductID: 0x450}` 与 `{PrimaryUsagePage: 1, PrimaryUsage: 6, ProductID: 0x450}`——`EnableKeyboardMotionAccelStream` 路径，证明 CoreMotion 用标准 HID 传感器页 0x20 usage 0x73（Accelerometer 3D）匹配加速度计类设备。
4. **合盖角度传感器匹配**：静态字典 `{IOProviderClass: AppleSPUHIDDevice, PrimaryUsage: 0x8a, PrimaryUsagePage: 0x20}`——证明 AppleSPUHIDDevice 设备的 PrimaryUsage 用标准传感器页 0x20（0x8a 不在标准表的高位段，属 Apple 扩展 usage）。
5. **SPU 基础设施**：`CLSensorFusionServiceSPU/3AxisSPU/6AxisSPU/9AxisSPU/6AxisAlwaysOnSPU`、`CLSPUHIDDriverInterface`（FastPath open/close 日志含 usagePage/usage）、`populateDeviceMotion(IOHIDEventRef,…)`。DeviceMotion 走 SPU 自定义二进制载荷（vendor-defined data），不逐字段读取。

6. **传感器 usage pair 已由设备树坐实（决定性证据）**：`out/ida/ro-2026-11-30/devicetree.txt` 中 `/arm-io/aop/iop-aop-nub/` 的传感器子节点直接携带 `device-usage-page`/`device-usage` 属性：
   - `accel`：page 65280 (0xFF00)，**usage 3**；`gyro`：page 0xFF00，**usage 9**；`prox`：page 0xFF00，usage 8；`compass`/`compass_1`：page 0xFF00，usage 10；`hgaccel`（高 g 加速度计）：page 0xFF00，usage 30；`pressure`：usage page 值 20 (0x14)。
   - 与 HID 插件层完全自洽：`IOHIDSensorPowerLoggingFilter` 匹配的 0xFF00/3、9、10、30 正是 accel/gyro/compass/hgaccel；usage 27、86、90 为其余传感器（未细分）。
   - 这些 nub 属性就是内核驱动（AppleSPUHIDDriver 族）填充 HID 设备 `PrimaryUsagePage`/`PrimaryUsage`（或 DeviceUsagePairs）的来源，CoreMotion 的 `IOHIDServiceClientConformsTo` 按此匹配。
7. **坐标系契约是校准数据驱动的**：accel/gyro/compass 节点各带 `accel-orientation`（syscfg 键 `ARot`）、`gyro-orientation`（`GRot`）、`compass-orientation`（`CRot`，原始十六进制含旋转矩阵）；另有灵敏度/量程/温补校准键 `ASCl`、`ARSC`、`ARXC`、`ARNC`、`GSCl`、`GRSC`、`GYTT` 等。即传感器原始轴由内核/驱动按 syscfg 校准矩阵旋转到设备坐标系，用户态不再做量纲或轴向换算。
8. **传感器在设备树中的位置**：全部挂在 `/arm-io/aop/iop-aop-nub/`（AOP 常开处理器 IOP nub）下，节点名即 `accel`、`gyro`、`als`、`prox`、`compass`、`pressure`、`hgaccel`；`prox` 节点 `compatible = iop,secure-rtbuddy-proxy`。als 节点无 device-usage 属性，但带 `supports-float-lux = 1`、`als-types = 9`。

#### 推测

1. CoreMotion 键盘运动流（非 SPU 设备）才走标准传感器页匹配：静态字典 {PrimaryUsagePage: 0x20, PrimaryUsage: 0x73, ProductID: 0x450}；内置加速度计/陀螺仪按设备树证据走厂商页 0xFF00 usage 3/9。合盖角度的 {IOProviderClass: AppleSPUHIDDevice, PrimaryUsagePage: 0x20, PrimaryUsage: 0x8a} 是另一类混合用法，不影响主路径结论。

## 3. 事件格式与上报频率

### 3. IOHIDEvent 样本格式契约

#### 已确认

1. **字段编码规则**：`field = (eventType << 16) | index`，float 字段经 `IOHIDEventGetFloatValue` 读取，整数字段经 integer getter，时间戳经 `IOHIDEventGetTimeStamp` 读取。
2. **加速度计（type 13 = 0x0D）**：`CLAccelerometer::onAccelerometerIohidEvent`（CM 0x19c615cf8）先查 `IOHIDEventGetType()==0xd`；读整数字段 0xd0003，值为 1 时记 `Received shake data, discarding` 并丢弃；float 字段 0xd0000/0xd0001/0xd0002 = X/Y/Z；日志 `[Accelerometer] x,%20.20f,y,%20.20f,z,%20.20f,timestamp,%20.20f`。
3. **陀螺仪（type 20 = 0x14）**：回调 CM 0x19c63e93c 查 type==0x14；float 字段 0x140000/0x140001/0x140002 = X/Y/Z；整数字段 0x140003；用时间戳。
4. **接近传感器（type 14 = 0x0E）**：`AppleProxServiceFilter` 二进制 0x28a0 处 `mov w1, #0xe0000`——读取 type 14 field 0（整数）；0x28bc–0x28e4 读取 field 0xe0003（`mov w1, #3; movk w1, #0xe, lsl #16`），随后 `ucvtf d0, w0, #0x10`——**按 16.16 定点数转浮点**（缩放 2^-16），值为 INT_MIN (0x80000000) 时替换为 NaN (0x7fc00000)。即 IOHIDEvent 传感器字段按 16.16 定点存储，INT_MIN 表示无效值；filter 按 page 0xFF00 usage 8 + SPU transport 认领服务后加工事件。该定点编码惯例大概率同样适用于加速度计/陀螺仪的 float 字段（内核写 16.16 定点，`IOHIDEventGetFloatValue` 读取时转换）。
5. **环境光（type 12 = 0x0C）**：`EXBrightHIDPlugin` 二进制多处出现 type 12 常量——`mov w5, #0xc`（事件类型比较/日志上下文）与 `mov w0, #0xc; mov x1, #-1`（以 type 12 创建新事件，0x1ef4/0x21f0/0x2310 三处）。即亮度服务滤镜消费并再产生 type 12 事件，下游（CoreBrightness）收到的事件类型也是 12。同二进制也出现 0xe(type 14) 常量，兼处理接近事件。

#### 推测

1. **加速度计量纲**：m/s²。间接依据：内核现有样本约 9.8（重力加速度），CoreMotion 直接用 float 值未做量纲换算（反汇编中 X/Y/Z 读取后直接进入滤波/推送路径，未见乘法常量归一化）。
2. **陀螺仪量纲**：rad/s（HID 传感器页标准单位，CoreMotion 未做换算）。
3. **ALS lux 字段**：type 12 field 0（0xc0000）应为 lux 或 raw measurement，但 `EXBrightHIDPlugin` 全文未出现 0xc000x 字段常量——滤镜可能经 data payload 或属性通道传 lux，或字段由下游 CoreBrightness 读取。存疑，列缺口。

### 4. 上报频率/间隔契约

#### 已确认

1. **ReportInterval 单位是微秒**：backboardd sub_10000B884 反编译——`setUpdateInterval:%g` 传入秒（double），存储在对象 +0x28，然后 `v7 = interval * 1000000.0`，包成 NSNumber double，对 HID 服务对象调 `setProperty:forKey:` 键 `ReportInterval`（bb 0x10000b934–0x10000b964，CFString `cfstr_Reportinterval` bb 0x100106aa0）。
2. **同一对象还有 `setInterruptEventThresholds:%g`**（bb sub_10000BA8C）——加速度计事件阈值也走服务对象属性。
3. CoreMotion 侧日志 `Setting accelerometer update interval to %{public}f`、`Setting batch interval to %{public}f`（CM 0x19c9c086d 等），batch interval 以秒为单位的 float 传入，写入路径含 `CLAccessoryDeviceMotion::updateReportInterval` 等虚函数（对应 accessory 设备，字符串 CM 0x19ca061ef）。
4. IOHIDLib 导出符号 `__IOHIDServiceContainsReportInterval`、`__IOHIDServiceGetReportInterval`、`__IOHIDServiceSetReportIntervalForClient`——**ReportInterval 是 IOHIDService 层标准属性，支持 per-client 设置**。

#### 推测

1. 内核服务对象收到 `ReportInterval`（微秒）属性后应据此节流事件投递；backboardd/CoreMotion 假定服务遵守该间隔但不强制。
2. 默认加速度计频率：未找到硬编码默认值的直接证据；真机常见 100Hz（即 ReportInterval 10000µs），但本分析未取得出处，按缺口对待。

## 4. backboardd 侧契约细节

#### A. `missing accel HID service plugin` 的出处

1. 字符串在 backboardd 中仅有两条:`missing accel HID service plugin (setUpdateInterval:%g)`(bb:0x1000F765F)与 `missing accel HID service plugin (setInterruptEventThresholds:%g)`(bb:0x1000F7608)。
2. 打印点分别在两个 C 帮助函数里:bb:0x10000B884(对应 setUpdateInterval)与 bb:0x10000BA8C(对应 setInterruptEventThresholds)。两者逻辑相同:先更新 ivar,再读 `*(qword*)(self+128)`(offset 0x80),非空则正常下发,为空则用 `_os_log_error_impl` 以 `BKLogOrientationDevice()` 日志通道打出 missing 行。关键片段(bb:0x10000B884 反编译):
   ```
   v4 = *(_QWORD *)(a1 + 128);
   if ( v4 ) { ... objc_msgSend(*(id *)(a1 + 128), "setProperty:forKey:", v6, CFSTR("ReportInterval")); }
   else if ( os_log_type_enabled(v5, OS_LOG_TYPE_ERROR) ) {
     _os_log_error_impl(..., "missing accel HID service plugin (setUpdateInterval:%g)", ...);
   }
   ```
3. 这两个函数操作的对象是 `BKOrientationManager`。bb:0x10009AAF8 `-[BKOrientationManager _initWithDeviceOrientationManager:]` 在初始化里直接调用了它们(0.0 阈值),此时 offset 128 的 ivar 必然还是 nil(它只在后面的 matcher 回调里赋值),所以**每次开机初始化时这两行错误都会打一遍,真机 iPhone 上也是如此**;真正反映故障的是之后客户端请求加速度计时(_updateSettings 路径)仍在打。
4. offset 128 的 ivar 是 `_queue_HIDService`(一个 BKIOHIDService 对象),由 bb:0x10009A9E8 `-[BKOrientationManager matcher:servicesDidMatch:]` 在匹配成功时写入(`firstObject`)。服务消失走 `serviceDidDisappear:`(bb:0x10009A96C)。
5. `_updateSettings`(bb:0x10000B2FC)汇总各加速计客户端要求的最小采样间隔与阈值后,在 orientationManager 队列上异步调用同一对函数;因此加速度计服务一直不匹配时,客户端每次注册/变更都会再打 missing 行。

#### B. backboardd 的传感器匹配条件

匹配统一通过 `BKIOHIDServiceMatcher initWithUsagePage:usage:builtIn:dataProvider:`(实现在 BackBoardHIDEventFoundation,fdn:0x229472900,签名 `@36@0:8i16i20B24@28`)。backboardd 里 `objc_msgSend$initWithUsagePage:usage:builtIn:dataProvider:` 共 6 个调用点:

| 调用点 | usagePage | usage | builtIn | 用途 |
|---|---|---|---|---|
| bb:0x10009ACB8 `BKOrientationManager _initWithDeviceOrientationManager:` | 65280 (0xFF00) | 3 | 1 | 加速度计 |
| bb:0x10002D724 `BKHIDStudyLogEventProcessor initWithContext:` | 0xFF00 | 9 | 1 | 陀螺仪(仅 study log 日志,ivar 名为 `_gyroMatcher`) |
| bb:0x10000D038 `BKHIDTouchSensitiveButtonScanningController initWithContext:` | 0xFF00 | 102 (0x66) | 1 | 触摸敏感按钮 |
| bb:0x100057240 `BKHumanPresenceHIDEventProcessor init` | 32 (0x20) | 17 (0x11) | 0 | 人体存在检测(`_presenceServiceMatcher`) |
| bb:0x100057274 同上 | 0x20 | 18 (0x12) | 0 | 人体接近(厘米级,`_proximityServiceMatcher`) |
| bb:0x10008CB84 `BKSmartCoverHIDEventProcessor initWithContext:` | — | — | — | 保护盖(与传感器主题无关,未细看) |

6. init 构造的匹配字典(fdn:0x229472900 反汇编,键为 cfstring):总是含 `DeviceUsagePage`=NSNumber(usagePage)、`DeviceUsage`=NSNumber(usage) 两项;**仅当 builtIn=1 时再加 `Built-In`=<常量真值对象>一项**(计数从 2 变 3,fdn:0x229472944 `cbz w4` 分支;三键版在 fdn:0x2294729C0 `mov w4,#3`,两键版在 fdn:0x229472A28 `mov w4,#2`)。键名使用 `DeviceUsagePage`/`DeviceUsage`；未见 `PrimaryUsagePage`/`PrimaryUsage`。随后链到内部初始化(fdn:0x229490720)并把 dataProvider 一并传入。
7. 匹配的实际执行:BKHIDSystem 的 `registerIOHIDServicesCallback:matchingDictionary:target:refCon:`(fdn:0x22947B954,签名 `v48@0:8^?16@24^v32^v40`)取出 `_HIDEventSystem` ivar 后以 (hidEventSystem, matching, callback, target, refCon) 尾调用跨库函数;
  - IOKit.framework 导出表里存在 `IOHIDEventSystemClientRegisterDeviceMatchingCallback`(iokit:0x197F0FF28)等同形 API,判定走的就是这条用户态 IOHIDEventSystemClient 通道(具体 stub 目标未逐一解析,见缺口 5)。服务本体是用户态 IOHIDService 对象:BKIOHIDService 有 `init…^{__IOHIDService}` 方法(fdn:0x229461370,签名 `@24@0:8^{__IOHIDService=}16`)。
8. **经典接近传感器(通话息屏用)使用另一条路径**:`BKHIDUISensorConfiguratorFactory _proximityServiceWrapper`(bb:0x10006B790)直接构造匹配字典 `{DeviceUsagePage: 0xFF00, DeviceUsage: 8}`,**无 Built-In 键**(两个 NSNumber 常量对象在 bb:0x10010FA88=0xFF00、bb:0x10010FAA0=8,对象 +16 处为整数值)。
  - 该 wrapper 只在 `BSPlatform deviceClass == 0` 时与 digitizer wrapper 一起注册(bb:0x10006BB24)。对照:同一工厂的 `_digitizerServiceWrapper`(bb:0x10006B6AC)匹配 `{DeviceUsagePage: 13, Built-In: true, DisplayIntegrated: true}`(常量 bb:0x10010FAB8=13),无 DeviceUsage 键——这与 input26 触摸屏服务(0x0d/4 + Built-In + DisplayIntegrated)已在真机工作一致。
9. **ALS(环境光)在 backboardd 内没有发现任何 initWithUsagePage 匹配调用**。ALS 支持判定走 `BKDisplayBrightnessController isALSSupported` → `BrightnessSystem isAlsSupported`(bb:0x10009A15C),BrightnessSystem 是外部分框类。ALS 事件大概率经 HID 事件管道(type 12)进入亮度系统,服务匹配(如果有)在 BrightnessSystem 框架内部或不需要,见缺口 4。
10. iPhone18,3 设备树(`out/ida/ro-2026-11-30/devicetree.txt`)`/arm-io/aop/iop-aop-nub/` 下传感器节点的 device-usage-page/device-usage,与 backboardd 侧匹配值一致:

    | 节点 | device-usage-page | device-usage | 备注 |
    |---|---|---|---|
    | accel | 0xFF00 | 3 | 含 accel-orientation 等 syscfg 校准引用(ARot/AROC/ARSC/ASCl/AICl/ARXN/ARNC) |
    | hgaccel | 0xFF00 | 30 (0x1E) | 高 g 加速度计 |
    | gyro | 0xFF00 | 9 | gyro-orientation 引用 syscfg/GRot |
    | compass | 0xFF00 | 10 (0xA) | 磁力计 |
    | pressure | 20 (0x14) | 49 | 气压计(device-usage 字节 `31 00 00 00` 即 ASCII '1') |
    | prox | 0xFF00 | 8 | 与 UI prox 匹配值一致;有 function-saca 属性 |
    | als | (无 usage 键) | — | ALS 节点无 device-usage-page/device-usage,只有 supports-float-lux、ce-model、hotspot 等 |

    真机上这些节点由 AOP(常开协处理器)侧驱动发布成 HID 服务;K90 没有这套内核驱动,需要用户态虚拟服务顶替。

#### C. 事件类型、字段与上报频率

11. 加速度计事件:`-[BKAccelerometerInterface processEvent:sender:dispatcher:]`(bb:0x1000030BC)读取:
    ```
    x    = IOHIDEventGetFloatValue(ev, 851968)   // 0xD0000
    y    = IOHIDEventGetFloatValue(ev, 851969)   // 0xD0001
    z    = IOHIDEventGetFloatValue(ev, 851970)   // 0xD0002
    type = IOHIDEventGetIntegerValue(ev, 851971) // 0xD0003,日志格式 "Acc (type %d): %f %f %f"
    ```
    时间戳用 `IOHIDEventGetTimeStamp` 后按 mach 时间换算,然后逐客户端转发 `handleAccelerometerEventWithTimestamp:x:y:z:samplingInterval:`。
12. 事件类型编号来自 IOKit.framework 创建函数的反汇编:`IOHIDEventCreateAccelerometerEvent`(iokit:0x197F07EF0)硬编码 `mov w2,#0xd` → **accel 事件类型 = 13**;`IOHIDEventCreateGyroEvent`(iokit:0x197F46424)硬编码 `mov w2,#0x14` → **gyro 事件类型 = 20**;相邻函数还有 type 0x15(21,疑为磁力计)。字段基址 = 类型值 << 16,与 ALS 侧(input26 注释 type 12,字段 0xC000x)一致。
13. gyro 字段:`sub_10002D308`(backboardd,study log 序列化)读 0x140000/0x140001/0x140003 为 x/y/type(z 位置又读了一遍 0x140000,疑似苹果侧笔误,仅影响日志),键名 "gyro"/"x"/"y"/"z"/"type"。
14. 数值编码:accel/gyro 共用构造函数(iokit:0x197F4639C)把 x/y/z 三个 double 以 `fcvtzs w8, d10, #0x10` 转成 **16.16 定点**直接存进事件数据(NaN 时存 0x80000000),**没有任何单位换算**——即 IOHIDEventGetFloatValue 读到的就是生产端写入的原值,单位完全由生产端(内核驱动)契约决定。
15. 上报频率设置:bb:0x10000B884 把客户端要求的间隔(秒)**乘以 1e6 转成微秒**,以 NSNumber 写入服务对象的 `ReportInterval` 属性(`setProperty:forKey:`);聚合逻辑在 `_updateSettings`(bb:0x10000B2FC):取所有客户端 accelerometerUpdateInterval 的最小正值,特定比例(1.25~1.75)下减半。shake 检测参数经另一属性:bb:0x10000BA8C 写入键 `Shake`,值为字典 `{ThresholdX/Y/Z: float(阈值), ThresholdPeriod: 20000}`,阈值取客户端 x/y/zThreshold 的最小正值。
16. 人体存在/接近事件(BKHumanPresenceHIDEventProcessor processEvent,bb:0x1000567D8):读 0x1D0000(整型子类型)与 0x1D0001(浮点值)。子类型 0 = 接近,浮点值单位为**厘米**(`_setProximityInCentimeters:forDisplayUUID:`,日志 `human proximity event %g`);子类型 3 = 存在,浮点值 > 0 视为有人(`human presence event %g`)。
17. 虚拟服务注册契约(项目已有实现,hackios-xnu-userland/userland/src/services/input26_service.c,真机触摸链路已工作):`IOHIDVirtualServiceClientCreateWithCallbacks` 注册时设 `PrimaryUsagePage`/`PrimaryUsage`/`DeviceUsagePage`/`DeviceUsage`/`DeviceUsagePairs`(数组,元素为 `{DeviceUsagePage, DeviceUsage}` 字典)/`Built-In`=true/`Transport`="SPI";
  - 注册后等 `DeviceOpenedByEventSystem`=true;经 `IOHIDVirtualServiceClientDispatchEvent` 注入事件;HID 系统侧通过 callbacks v2 的 `setProperty` 回调下发服务属性(input26 已观察到 `TouchDetectionMode`、`DetectionMode` 下发)。
  - **这证明内核无需 IOHID 驱动即可满足 BKIOHIDServiceMatcher 匹配**,加速度计可以用同一机制补齐。
18. 属性下发方向印证:BKIOHIDServiceMatcher 匹配到的服务对象(BKIOHIDService)接收 `setProperty:forKey:`,经 IOHID 事件系统转发到虚拟服务的 setProperty 回调——`ReportInterval`/`Shake` 会到达生产端,生产端据此控制上报节奏;backboardd 不再轮询。
19. 现有实现的偏差点:input26 接近传感器注册的是 0xFF00/**usage 5**(input26_service.c:80、684 行,注释引 IOHIDFamily 的 kHIDUsage_AppleVendor_ProximitySensor),而 backboardd 通话息屏 UI prox 匹配的是 0xFF00/**usage 8**(见第 8 条,与设备树 prox 节点一致)。若 DeviceUsage 匹配按 usage 精确比对,当前注册的 prox 服务不会被 UI prox wrapper 匹配到。另有 0x20/17、0x20/18 的人体存在/接近匹配(builtIn 键不参与),那是注意力/厘米级接近特性,与通话息屏是两套。

#### D. 补充确认(第二轮)

20. 经典接近事件由 `BKHIDProximityEventProcessor` 消费:`-[BKHIDProximityEventProcessor processEvent:sender:dispatcher:]`(bb:0x100021348)读 `IOHIDEventGetIntegerValue(ev, 917504)`(917504 = 0xE0000,即 type 14 基址 + 0)作为检测掩码,非零 = 物体进入接近(`_locked_setObjectWithinProximity:notify:`),并有合成事件路径(`_lock_postSyntheticEventWithDetectionMaskToClients:`,bb:0x10002560C)。
  - backboardd 全二进制扫描确认:0xE0000 立即数共 4 处,全部在该类的三个函数里;**0xD0000(accel)立即数在 backboardd 仅 1 处**(bb:0x100003118,即 BKAccelerometerInterface processEvent)——backboardd 里没有第二处直接读加速度计原始字段的代码,方向判定不直接在 backboardd 内读 x/y/z。
21. input26 的 prox 事件创建侧佐证:`IOHIDEventCreateProximtyEvent(NULL, ts, near ? 0x41 : 0, 0)`,检测掩码近 = 0x41(input26_service.c:99、196-205 行),与 0xE0000 掩码位语义一致(具体位含义未考)。
22. 单位判定的否定证据:`-[BKAccelerometerClient _passesThresholdForX:y:z:]`(bb:0x100003710)只做 `fabsf(x/y/z) >= 客户端阈值` 比较,无内置常数;IOKit 构造函数(第 14 条)无缩放。backboardd 内不存在能反推单位的换算常数,单位问题在用户态无解,只能靠 kernelcache 生产端或 CoreMotion 消费端旁证。
23. backboardd 字符串表含 `CMDeviceOrientationManager`(CoreMotion 类)与 `_initWithDeviceOrientationManager:` 命名,方向管理器初始化时接收一个外部"device orientation manager"对象;方向判定可能委托 CoreMotion 数据,未坐实,见缺口 6。

## 5. 设备树节点与用户态属性读取者

### 1. 设备树传感器节点清单（均已确认，出处为 devicetree.txt 行号）

所有传感器节点都挂在 `/arm-io/aop/iop-aop-nub`（AOP 的 IOP nub，rtbuddy-v2，firmware-name `v57aop`，行 967-984）之下。整数属性在设备树里按小端存储（dt_export.py 按 `<I` 解码；accel 的 device-usage-page 字节 `00 ff 00 00` 解出 65280=0xff00，与插件匹配值一致，可证解码正确）。

#### accel（行 1008-1022，14 个属性）

- `device-usage-page` len=4 u32=65280 (0xff00)（行 1011）
- `device-usage` len=4 u32=3（行 1015）
- `device_type` string='accel'（行 1013）、`name` 'accel'（行 1021）
- 校准类（值都是 syscfg 引用，非内联数据）：`accel-offset-cal`='syscfg/AROC'（行 1009）、`low-temp-accel-offset`='syscfg/LTAO'（行 1010）、`accel-range-sensitivity-cal`='syscfg/ARSC'（行 1014）、`accel-sensitivity-calibration`='syscfg/ASCl'（行 1016）、`accel-nominal-extr-cal`='syscfg/ARXN,hex/…' len=129（行 1017）、`accel-interrupt-calibration`='syscfg/AICl'（行 1018）、`accel-orientation`='syscfg/ARot'（行 1019）、`accel-range-intr-cal`='syscfg/ARNC,hex/…' len=137（行 1020）、`accel-range-extr-cal`='syscfg/ARXC'（行 1022）

#### hgaccel（行 1023-1030，7 个属性）

- `device-usage-page` 65280、`device-usage` u32=30 (0x1e)（行 1025/1030）
- `accel-nominal-extr-cal`='syscfg/AhXN,hex/…' len=129（行 1026）、`accel-range-intr-cal` len=60 内联 hex（行 1027，注意这个属于内联数据）

#### gyro（行 1031-1044，13 个属性）

- `device-usage-page` 65280、`device-usage` u32=9（行 1033/1037）
- `gyro-interrupt-calibration`='syscfg/GICl'（行 1032）、`gyro-range-extr-cal`='syscfg/GRXC'（行 1036）、`gyro-nominal-extr-cal`='syscfg/GRXN,hex/…' len=129（行 1038）、`gyro-range-intr-cal`='syscfg/GRNC,hex/…' len=137（行 1039）、`gyro-range-sensitivity-cal`='syscfg/GRSC'（行 1040）、`gyro-sensitivity-calibration`='syscfg/GSCl'（行 1041）、`gyro-temp-table`='syscfg/GYTT'（行 1042）、`gyro-orientation`='syscfg/GRot'（行 1043）

#### compass（行 1045-1077，32 个属性）与 compass_1（行 1078-1086，8 个属性）

- `device-usage-page` 65280、`device-usage` u32=10 (0xa)（行 1053/1062；compass_1 行 1081/1086）
- `compass-calibration`='syscfg/CPAS'（行 1074，compass_1 行 1084 同名同值）、`compass-orientation`='syscfg/CRot,hex/…' len=129（行 1050；compass_1 为 'syscfg/JRot,hex/…' 行 1082）
- 其余补偿与共存属性：`compass-apl-compensation-boe/sdc/lgd`（行 1046-1048）、`compass-temp-calibration` len=32 内联 hex（行 1051）、`compass-wallet-compensation` len=40 内联 hex（行 1052）、`compass-hilo-compensation`='syscfg/CDCC'（行 1057）、`compass-mode-offset-comp`='syscfg/CMOC'（行 1070）、`compass-sens-calibration`='syscfg/CSCM'（行 1071）、`compass-vbus-compensation`='syscfg/CVCC,hex/…' len=49（行 1075）、`charger-compensation-vers` u32=2（行 1066）
- coex 系列：`coex0-driver-name`='IOPAudioSpeaker'（行 1076）、`coex1-driver-name`='IOPHaptics'（行 1056）、`enable-coex0`/`enable-coex1` len=0（行 1072/1068）等
- `sysconfig-location-id-override` u32=0（compass 行 1059）/ u32=1（compass_1 行 1079）

#### pressure（行 1087-1096，9 个属性）

- `device-usage-page` len=4 hex=14000000 按小端 u32=20 (0x14)（行 1096）——注意与其他传感器不同，见缺口 §5.4
- `device-usage` len=4 首字节 0x31（导出脚本因可打印显示为 string='1'）（行 1090）
- `pressure-heater-resistance` u32=87000（行 1091）、`pressure-global-offset-cal` u32=1024（行 1092）、`temp-compensation-table`='syscfg/PRTT'（行 1093）、`pressure-offset-calibration`='syscfg/SPPO'（行 1095）

#### prox（行 1105-1112，7 个属性）

- `device-usage-page` 65280、`device-usage` u32=8（行 1112/1107）
- `prox-calibration`='syscfg/PxCl'（行 1109）
- `function-saca` len=12 hex=6901000041434153786f7270（行 1108，前 4 字节为 phandle 风格引用，后接 ASCII 'ACASxor p' 片段）

#### als（行 1171-1180，9 个属性）

- 没有 `device-usage` / `device-usage-page` 属性（与 accel/gyro/compass/prox 不同）
- `supports-float-lux` u32=1（行 1172）、`hotspot-center-y` len=4 hex=66660004（行 1173）、`hotspot-center-x` len=4 hex=0000180f（行 1180）、`ce-model` u32=4（行 1175）、`ce-threshold` len=4 首字节 'f'（行 1176）、`build-phase`='syscfg/CFG#'（行 1177）

#### 其他同层节点（非本题目重点，仅登记）

- `spherecontrol`（行 1097-1104）：`isp-aop-motion-config`/`isp-aop-motion_full_rate-config`/`isp-aop-control-config`/`isp-aop-pearl-config` 各 len=16 内联 hex（ISP 运动控制通道配置）
- `SPUApp`（行 1113-1119）：`spkamp-names` hex=6172630062746d73706b00（ASCII 'arc\0btmspk\0'）、`spkamp-config_arc`/`spkamp-config_btmspk` len=16
- `gnss`（行 1181-1186）：`function-gnss-time-mark` len=16、`ap-time-mark-with-boot-arg` len=0
- `rose`（行 1140-1152）：电源/复位序列与 function-* 描述符
- `jarvis`（行 1153-1170）：phi/theta attach/detach 校准（角度检测类）
- 另：`/backlight` 节点（行 4879 起，100 个属性）里有 `pre-strobe-drop-als-samples` u32=1（行 4886），属显示背光域

#### 2.4 CoreMotion 读 gyro-interrupt-calibration / gyro-temp-table / compass-calibration

出处：共享缓存 `/System/Library/Frameworks/CoreMotion.framework/CoreMotion`（抽出副本 `out/ida/ro-2026-11-30/t1c/bin/CoreMotion`，地址为缓存内地址）。调用目标已用 IOKit 导出表逐一核对（delta 0x0）：分支岛 0x19FF92CB0→IOServiceNameMatching、0x19FF92C80→IOServiceGetMatchingService、0x19FF92C10→IORegistryEntryCreateCFProperty、0x19FF92BF0→IOObjectRelease。

- `CLMagnetometerCoexistenceLocal::copyCompassCalibrationData()`（sub_19C84CD04）调 helper sub_19C84CC7C("compass", "compass-calibration")。helper 指令级流程（0x19c84cc7c 起）：`IOServiceNameMatching("compass")` → `IOServiceGetMatchingService(kIOMasterPortDefault, matching)` → 构造 key CFString → `IORegistryEntryCreateCFProperty(service, key, allocator, 0)` → `IOObjectRelease`。读到的是名为 "compass" 的 IOService 上挂的属性（内核把设备树节点属性合并进 IOService）。
- `CLGyro::getGyroDtScaleFactor(double &)`（sub_19C63109C 内联于 CLGyro 初始化）：先构造匹配字典（CFString 键 'IOPropertyMatch'/'name'、值 'gyro'，cfstring 对象 0x1f06321d0/0x1f0632190/0x1f0631cf0），再 `IOServiceGetMatchingService` + `IORegistryEntryCreateCFProperty(service, CFSTR("gyro-interrupt-calibration"), …, 0)`（0x19c631398-0x19c6313c0，cfstring 对象 0x1f0636450）。
  - 按 CFData 解析版本/dt/rate，日志串 "gyro-interrupt-calibration,dt,%{public}u,rate,%{public}u"（0x19c9c0b60）、"Cannot get gyro-interrupt-calibration property"（0x19c9c0a86）。
- `CLGyroCalibrationUtils::copyGYTTData(NSData **)`（sub_19C939880，含 `bool CLGyroCalibrationUtils::copyGYTTData` 符号串 0x19ca14a9a）：同样的 'gyro' 服务匹配，读 CFSTR("gyro-temp-table")（cfstring 对象 0x1f063d1f0），日志 "Cannot get GYTT property"（0x19c9d2577）、"%zu GYTT points found"。
- 反证：CoreMotion 全二进制没有任何 accel-* 校准属性名字符串，'accel'/'gyro'/'pressure' 裸串存在（如 'gyro' cfstring 用于服务名匹配），但没有 hgaccel。

#### 2.5 locationd 读 compass-calibration 与 temp-compensation-table；另三个是死字符串

出处：`hackios-xnu-userland/ios26/rootfs/usr/libexec/locationd`（40 MB，独立二进制）。因体积未开 IDA，用自写 adrp/add 扫描器（`out/ida/ro-2026-11-30/t1c/adrp_scan.py`）+ capstone 人工核实：

- `compass-calibration`（va 0x101d7fd47）：函数 0x100864508 处 `adrp x1,…; add x1,…`（x1=0x101d6491a 串 "compass"）与 `adrp x2,…; add x2,x2,#0xd47`（x2="compass-calibration"）后 `bl 0x10086447c`（与 CoreMotion 同形态的"服务名+属性名"helper）。确认真实读取。
- `temp-compensation-table`（va 0x101e2c7df）：函数 0x100f904ec 处 x1=0x101da4965 串 "pressure"、x2="temp-compensation-table"、x3=栈缓冲，`bl 0x100f9095c`。确认真实读取（气压计温度补偿表，服务名 "pressure"）。
- `gyro-interrupt-calibration`（0x101d9f75b）、`gyro-temp-table`（0x101d901a6）、`pressure-offset-calibration`（0x101dd40f2）：adrp/add 扫描 0 次引用，全二进制 u64 指针扫描也 0 次（无 cfstring 对象）。结论：这三个字符串在 locationd 里是死字符串（静态链接带入未裁剪），不能作为读取证据。

#### 2.6 CoreBrightness 检查 als 节点存在性并读 ALS 属性

出处：共享缓存 `/System/Library/PrivateFrameworks/CoreBrightness.framework/CoreBrightness`（抽出副本，地址为缓存内地址）。IOKit 目标同样经导出表核对：分支岛 0x1E5CCCEA0→IORegistryEntryFromPath、0x1E5CCCE90→IORegistryEntryCreateIterator、0x1E5CCCD60→IOIteratorNext、0x1E5CCCED0→IORegistryEntrySearchCFProperty、0x1E5CCCE10→IOObjectRelease、**0x1E5CCCCB0→IOHIDServiceClientCopyProperty**（此处为 IOHIDServiceClientCopyProperty）。

- sub_1E26F66C4：`IORegistryEntryFromPath(kIOMasterPortDefault, "IODeviceTree:/arm-io/aop/iop-aop-nub/als")`（字符串 va 0x1e27c1f19），非空则置 `byte_1EC81F2E0=1` 并 IOObjectRelease，日志 "Platform natively supports ALS: %d"。即用设备树 als 节点存在性判定平台 ALS 支持。
- sub_1E26F68E8：`IORegistryEntryFromPath(…, "IODeviceTree:/arm-io/aop/iop-aop-nub")`（0x1e27c1f42），`IORegistryEntryCreateIterator(entry, "IODeviceTree", 0, &iter)` 遍历子节点，对每个子条目用 `IORegistryEntrySearchCFProperty(entry, "IOService", CFSTR("als-supports-color"), allocator, 3)` 递归搜索（cfstring 对象 0x1f5336d80 已按缓存链式指针解码验证指向 cstring 'als-supports-color'，长度 0x12=18 吻合），日志 "Platform natively supports color ALS: %d"。
- sub_1E2651AAC（ALS 属性加载器，355 行）：对对象 +0x40 处保存的服务句柄连续调 `IOHIDServiceClientCopyProperty(service, key)`，key 是一组 CFString 常量。常量表（0x1f5334960 起，步长 0x20，已解码）：'Orientation'、'SensorLocation'、'Placement'、'ALSSensorType'、'ALSFastIntegrationTime'、'ALSSuperFastIntegrationTime'、'ALSSlowIntegrationTime'、'Built-In'、**'ce-model'、'ce-threshold'、'hotspot-center-x'、'hotspot-center-y'、'use-prox-for-occlusion'、'supports-float-lux'**、'AutoBrightnessTouchFilterWindowType'、'digitizer-filter-window-type'、'crgb'。
  - 失败日志依次为 "Failed to load ALS orientation/placement/sensor type/fast integration time/…"。hotspot-center-x/y、use-prox-for-occlusion、supports-float-lux、digitizer-filter-window-type 另在独立小函数（sub_1E2651164/sub_1E2651350/sub_1E2651798/sub_1E265145C）里各有一次引用。
- 即：CoreBrightness 从 ALS 的 **IOHIDService**（内核 HID 服务对象，DT 属性随节点合并进去）读取设备树 als 节点的 `supports-float-lux`/`ce-model`/`ce-threshold`/`hotspot-center-x`/`hotspot-center-y`；同一批读取里的 'Orientation'/'Placement'/'ALSSensorType'/'crgb' 等驼峰名不在设备树里，属内核驱动发布的属性。
- 旁证：CBALSNode 构造函数 sub_1E26518E0（含类名串 'com.apple.CoreBrightness.CBALSNode' 的唯一引用）把外部传入的服务句柄 a3 存入对象 +0x40（`*(_QWORD *)(v19 + 64) = v17` 后 retain），再经 IOHIDServiceClientGetRegistryID 一类调用取 registry id。即服务句柄由上层枚举/匹配逻辑注入，该构造函数本身无直接代码 xref（经函数指针表调用），上层匹配逻辑未追到，见缺口 §5.2。
- `ColourSensorFilterPlugin`（rootfs 插件，已扫描）同样含 'IODeviceTree:/arm-io/aop/iop-aop-nub' 与 'als-supports-color' 字符串（文件偏移 0x1632f/0x16361），还有 'IODeviceTree:/backlight'；它静态嵌入 CoreBrightness 代码片段（字符串布局相同），未单独验证其反编译。

#### 2.7 prox 校准的用户态通路走 FDR，不走设备树属性名

出处：rootfs `System/Library/HIDPlugins/ServiceFilters/AppleProxServiceFilter.plugin/AppleProxServiceFilter`（独立插件二进制，imagebase 0）。

- `-[AppleProxServiceFilter loadCalibration]`（0x67dc）：`queryFDRCalibration:` 取 "PxTC" → 对 HID 服务 `setProperty:forKey:` 写 **"thermal-cal"**；`queryFDRCalibration:subClass:` 取 ("PlCl", "PxCl") → 写 **"ranging-cal"**。日志原文："Skipping setting thermal calibration since PxTC could not be retrieved"（0xf59f）、"Skipping setting ranging calibration since PxCl could not be retrieved"（0xf608）。
- 即：prox 校准数据由用户态从 FDR 按 syscfg 四字键取出后**写入**内核 HID 服务；设备树 `prox-calibration`='syscfg/PxCl' 这个属性名本身没有任何被扫描的用户态二进制读取。
- 同插件字符串还有 'AppleAtlantisProxHIDEventDriver'/'AppleSphinxProxHIDEventDriver'（IOClass 匹配用，0xeda6/0xedc6），说明 prox 内核驱动类名。

#### 2.8 全量扫描矩阵（字节级，精确串 + NUL 结尾）

扫描脚本 `out/ida/ro-2026-11-30/t1c/scan_props.py`，对象：CoreMotion、CoreMotionAlgorithms、CoreBrightness、HID、CoreHID、BackBoardServices、Proximity、AppleSPUAccCompassPlugin、AppleSPUDispCompassPlugin、AppleSPUHIDStatistics、AppleProxServiceFilter、IOHIDSensorPowerLoggingFilter、IOHIDMotionEventSessionFilter、IOHIDRemoteSensorSessionFilter、IOHIDEventServicePlugin、ColourSensorFilterPlugin、backboardd、locationd，另加 sensorkitd/SensorKitALSHelper/accessorysensormgrd/hidd/corebrightnessdiag（原位扫描，未复制）。

- 设备树属性名在用户态有字符串的仅：gyro-interrupt-calibration、gyro-temp-table、compass-calibration（CoreMotion+locationd）；temp-compensation-table、pressure-offset-calibration（仅 locationd）；supports-float-lux、hotspot-center-x、hotspot-center-y、ce-model、ce-threshold（仅 CoreBrightness）。
- 'IODeviceTree' 与 'iop-aop-nub' 字符串只出现在 CoreBrightness 与 ColourSensorFilterPlugin。
- sensorkitd/SensorKitALSHelper/accessorysensormgrd/hidd/corebrightnessdiag 对上述全部属性名零命中。

## 6. 本项目需要提供什么

本节由主会话按项目现状整理，依据为上文已确认项。

1. 发布方式：本项目已有 input26 用户态虚拟服务（`IOHIDVirtualServiceClientCreateWithCallbacks`），触摸、按键、接近传感器与环境光都走这条路，backboardd 的 `BKIOHIDServiceMatcher` 只按 `DeviceUsagePage`、`DeviceUsage`（加 `Built-In`）匹配。加速度计可以沿用同一机制：内核把 ADSP 样本交给 input26，由它注册 0xFF00/3、`Built-In = true` 的服务并派发事件。内核直接发布 IOHIDEventService 需要 IOHIDFamily 的类与虚函数契约，见第 8 节缺口 8。
2. 加速度计事件：type 13，float 字段 0xd0000/1/2 为 X/Y/Z，整数字段 0xd0003 填 0（非 shake）；时间戳用 mach 绝对时间。单位与轴向未确认（缺口 1），只能先按 m/s² 与设备坐标系实现，再用方向切换实测校正。
3. 上报间隔：服务的 setProperty 回调要处理 `ReportInterval`（微秒，NSNumber double）与 `Shake` 字典，至少接受写入并按间隔节流。
4. 陀螺仪：0xFF00/9，type 20，float 字段 0x140000/1/2。backboardd 只在 study log 用到，CoreMotion 侧的匹配条件未完全核实。
5. 接近传感器：input26 现注册 0xFF00/5，backboardd 通话息屏与设备树都是 0xFF00/8，应改为 8。事件为 type 14，整数字段 0xe0000 为检测掩码。
6. 环境光：usage 未确认。input26 现用 0xFF00/4；`EXBrightHIDPlugin` 匹配的 0xFF00/98 是亮度插件的认领条件，不能当作 ALS 服务的 usage。CoreBrightness 的 ALS 服务匹配条件见第 8 节缺口 4。

## 7. 推测

1. 字段基址 = 事件类型 << 16 是 IOHIDFamily 的通用编码(IOHIDEventFieldBase)。依此 ALS type 12 → 0xCxxxx,经典 prox type 14 → 0xExxxx(input26 注释同),人体存在类 0x1D0000 对应 type 29。gyro 0x140000 与类型 20 自洽。accel type 字段(0xD0003)取值含义未考,疑为 normal/shake 之类的子类型枚举。
2. `Transport`/`Manufacturer`/`VendorID` 等属性对匹配没有必需性证据:匹配字典只含 DeviceUsagePage/DeviceUsage(/Built-In),input26 全设成 "SPI" 是模仿真机,未见消费侧校验。
3. 上报频率单位微秒、Shake 的 ThresholdPeriod=20000 疑为微秒级周期(20 ms),与 50 Hz 采样量级相符;未找到直接注释。
4. ALS 服务不出现在匹配调用点里,推测 ALS 事件(type 12)在 HID 事件系统内广播,亮度系统作为事件消费方直接接收,无需 ALS 专用 matcher;ALS 服务只要存在并被事件系统打开,auto-brightness 即有输入。此点未验证。
5. 陀螺仪在 backboardd 内只有 study log 消费,推测 CoreMotion 经自己的 IOHIDEventSystemClient 直接匹配 0xFF00/9 读取陀螺(未分析 CoreMotion);backboardd 方向检测只用加速度计。

6. accel/gyro/compass 的 orientation 与各类 calibration（accel-orientation、accel-nominal-extr-cal、gyro-orientation、gyro-nominal-extr-cal、compass-orientation 等）由内核驱动或 AOP/SPU 固件消费，数据在到达用户态前已完成校准。依据：全部已扫描用户态二进制（含 CoreMotion、locationd、backboardd）均无这些属性名字符串；而 CoreMotion 显然使用加速度计/陀螺仪数据，说明校准不在用户态发生。syscfg 四字键（ARot/GRot/AROC 等）在 CoreMotion/locationd/backboardd/CoreBrightness 里也只有作为标识符子串的假命中（如 'accessoryGyroGYTT'），无真实 syscfg 直读。
7. CoreBrightness 读取 ALS 属性的入口是 ALS 的 IOHIDService（内核对象），属于 IOHIDService 对象。依据：用的是 IOHIDServiceClientCopyProperty（IOKit 导出精确匹配）；未使用 IORegistryEntryCreateCFProperty；且同批读取的 'Orientation'/'ALSSensorType' 等驼峰属性不在设备树里，只能来自内核驱动发布。
8. pressure 的 `device-usage`（首字节 0x31=49）与 IOHIDSensorPowerLoggingFilter 匹配的 (usagePage 32, usage 49) 里的 usage 一致，但设备树 pressure 的 device-usage-page 按小端解出是 20，过滤器使用 32，两处不一致的原因不明（可能内核驱动发布 HID 描述符时改写为标准 sensor page 0x20=32，未验证）。
9. gyro 数据主通路（CoreMotion 拿采样）大概率与 accel 一样依赖内核按 usagePage/usage 发布的 HID 服务，backboardd 的 65280/9 只是 StudyLog 附加通路。依据：CoreMotion 内未见独立的 gyro usage 匹配逻辑（未做全函数审计，此为弱依据）。

## 8. 缺口

1. **加速度计/陀螺样本的单位与坐标系**:用户态构造函数零换算,契约在内核生产端。需要 iPhone kernelcache 里的 AOP/传感器 HID 驱动(候选:AppleSPUHIDDriver 或 AOP HID 传输相关 kext)确认:发布的 x/y/z 是 g 还是 m/s²、轴向如何、是否应用设备树 syscfg/ARot(accel-orientation)旋转矩阵。本地无 kernelcache,无法查证。间接旁证(不足以定论):设备树 accel/gyro 节点都带 orientation 校准引用,说明真机驱动在发布前做了安装方位旋转;backboardd 方向判定逻辑(在 BKOrientationManager 内部,本轮未完全展开)直接消费原始 x/y/z。
2. `DeviceUsagePage`/`DeviceUsage` 匹配键在 IOHIDEventSystemClient 内的精确语义:是只比 PrimaryUsage*,还是遍历 DeviceUsagePairs 数组任一元素。需要进一步逆向 IOKit.framework 的 IOHIDEventSystemClientSetMatching/DeviceMatching 实现(iokit:0x197ED97D0 一带)。工程上 input26 把两键与 pairs 写成同值,规避了该差异。
3. `IOHIDEventTypeGetName` 类型名表(iokit:0x1E68DD710)本轮因 chained fixup 解码偏差未能读出,类型 15~43 的完整命名未确认;如需完整类型表要修正指针解码后重读。
4. ALS 的匹配在 CoreBrightness.framework 内部,但具体 usage 值未落实。
  - 已确认的事实:backboardd 的 ALS 支持判定经 `BrightnessSystem isAlsSupported`。
  - CoreBrightness(共享缓存 /System/Library/PrivateFrameworks/CoreBrightness.framework,副本在 t1a/)内有 `(CBU_ShouldWaitForALS) service arrived in time`、`ALS service %p: builtIn=%u location=%lu`、`ALS service for internal display ready` 等日志。
  - 二进制含 `DeviceUsagePage`/`DeviceUsage`/`DeviceUsagePairs`/`PrimaryUsagePage`/`PrimaryUsage`/`Built-In`/`Transport` 字符串；它确实按 HID 服务属性匹配 ALS,并区分 builtIn 与 location(前后置)。
  - usage 具体值:本轮 refs 扫描未命中 cfstring 引用(间接引用),未继续追。真机 ALS 节点无 device-usage 键,其 HID 服务发布的 usage 值需 kernelcache 的 ALS 驱动证实;input26 现用 0xFF00/4 源自公开 IOHIDFamily 头文件口径,未验证 23G90 是否仍然如此。继续分析时建议:在 CoreBrightness 里定位 `ALS service %p: builtIn=%u location=%lu` 的打印函数,回溯其 service 来源处的匹配字典。
5. BKHIDSystem 尾调用的跨库目标(0x22C859xxx 区段)未逐一归属,registerIOHIDServicesCallback 下游是 `IOHIDEventSystemClientRegisterDeviceMatchingCallback` 的判定依据是函数签名形状与 IOKit 导出表,未做 stub 级确认。
6. BKOrientationManager 的方向判定数学(样本到 portrait/landscape 的阈值与轴向)未展开;如需确认坐标系,可继续逆向 backboardd 内 sub_10009ADC8/sub_10009AF3C 一带,以及 foundation 里 `__BKHandleIOHIDEventFromSender`(fdn:0x229452828)之后的加速度计事件处理路径;`-[BKHIDSystemInterface hidSystem:receivedUpdatedDeviceOrientation:]`(bb:0x1000A7320)表明 BKHIDSystem 自身也参与方向事件上报,两者分工未完全厘清。

7. `IOHIDServiceClientConformsTo` 调用点的立即数未在反汇编中逐条核对；若要完全闭环，可在 `CLAccelerometer::openHidDevice`（CM 0x19c61a340）头部跟踪字典插入的 NSNumber 常量。
8. **内核侧服务创建契约细节**：IOHIDEventService/IOHIDDevice 需要哪些类与虚函数、事件如何入队（`IOHIDEventServiceUserClientCopyEvent` 对应的内核实现）、`HIDServiceSupport` 由谁设置——需 IOHIDFamily.kext 与 AppleSPUHIDDriver.kext 反汇编，kernelcache 本地不可用，待取。
9. **ALS lux 字段编号与缩放**未确认：EXBrightHIDPlugin 未直接读 0xc000x 字段；CoreBrightness 中 type 12 常量太多噪声未筛出读取点。需对 CoreBrightness 的 CBALSHID/CBHID 相关类做定向反编译。
10. hackios 侧 Qualcomm ADSP 样本轴与 Apple 校准矩阵的对应关系需在实现时测定。
11. **接近事件语义**：0xe0000 字段取值含义（0/1 或距离档位）未确认；EXBrightHIDPlugin 也消费 type 14，可能涉及接近时屏幕控制。
12. K90 移植侧需要在自身设备树/驱动里复现 `iop-aop-nub` 风格节点还是改用直接发布 HID 服务，属内核侧设计问题。
13. **IOHIDMotionEventSessionFilter 的角色**：二进制只有 `MotionEventRestricted` 等少量字符串，未深入；它按 session 过滤运动事件，与前台应用运动数据权限有关，对服务创建契约无影响。

14. **内核侧消费链完全未验证**：accel-orientation、accel-nominal-extr-cal、gyro-orientation、compass-orientation、accel/gyro 各 range/sensitivity 校准、prox-calibration（DT 属性本身）、device-usage-page/device-usage 的内核翻译、SPUApp/spherecontrol/gnss 属性。
  - 需要 kernelcache 里的 kext 反汇编确认，候选：AppleSPUHIDDriver（或 AppleSPUHIDDevice）、IOP/RTBuddy 系（AppleS5L89xxIOP/AppleIOPMAU 之类，负责把 nub 子节点属性传给 AOP 固件）、AppleAtlantisProxHIDEventDriver/AppleSphinxProxHIDEventDriver（prox）、ALS 的内核 HID 驱动（类名未确认，可能在 AppleSPUHIDDriver 内）。
  - 本机没有苹果 kernelcache，无法核实。
15. **ALS 服务在内核如何发布未验证**：als 节点没有 device-usage-page/device-usage，内核按什么把 als 发布成 HID 服务、CoreBrightness 又按什么匹配到它（服务名 'als' 还是其他键）未确认。需要 kernelcache 的 ALS 驱动，或对 CoreBrightness 做更深的服务匹配链反汇编（本次只证实了属性读取点）。
16. pressure 节点 device-usage-page=20 与电源日志过滤器期望的 (32,49) 不一致（§3.3）；pressure 服务在 HID 层的实际 usagePage/usage 需要内核驱动或真机 IORegistry 确认。
17. compass 内核服务名："compass"（IOServiceNameMatching 用的是 DT 节点名）。compass_1 节点（第二个地磁）在内核是否也发布、以什么名字发布未验证；用户态未见 'compass_1' 字符串。
18. `function-saca`（prox）、`isp-aop-*`、`spkamp-*` 这类 len=16 的 function/配置描述符的格式与消费方未查，属内核 MFD/function 机制。
19. 未审计 CoreMotion 全量函数（5 MB，只做了字符串驱动分析与定点反编译）；若某些属性通过拼接字符串或运行时构造键读取，本分析会漏。同样未扫共享缓存全部 4315 个 image（只覆盖传感器相关优先级高的）；accel-* 属性名理论上可能藏在某个未扫描的小框架里。

## 9. 分析产物

- 子题 notes：`out/ida/ro-2026-11-30/t1a/notes.md`、`out/ida/ro-2026-11-30/t1b/notes.md`、`out/ida/ro-2026-11-30/t1c/notes.md`。
- IDA 输入：`t1a/backboardd`、`t1a/BackBoardServices`、`t1a/BackBoardHIDEventFoundation`；`t1b/copies/backboardd`、`t1b/copies/CoreMotion`；`t1c/bin/CoreBrightness`、`t1c/bin/backboardd`、`t1c/bin/CoreMotion`、`t1c/bin/AppleProxServiceFilter`。
