# CoreBrightness ALS 与 CoreMotion IMU 匹配条件跟进只读分析

本文是 `docs/analysis/2026-11-30-ro-sensor-hid-contract.md` 第 8 节缺口 4 与缺口 7 的跟进：CoreBrightness 匹配环境光服务的条件，CoreMotion 匹配加速度计与陀螺仪服务的完整字典。适用版本：iOS 26.6.2（23G90）、iPhone18,3。分析日期：2026-11-30。范围：CoreBrightness、CoreMotion 与 input26 现状。地址为共享缓存地址。

## 1. 核对

1. 主会话直接读 `input26_service.c`：第 79 行 `HID_USAGE_APPLE_ALS 0x0004`；306～315 行发布的属性集与 notes 一致；590～591 行以 `0xFF00/4` 注册 ALS；注册的服务仅有触摸屏、按键、接近传感器、ALS，无加速度计与陀螺仪注册点。
2. 主会话直接读设备树导出：accel 节点 `device-usage-page = 0xff00`、`device-usage = 3`；gyro 节点 `device-usage-page = 0xff00`、`device-usage = 9`。与 notes 一致。
3. 主会话用 IDA 复核 CoreMotion 两个 `openHidDevice` 的 usage 常量、`{Built-In: kCFBooleanTrue}` 字典与 `LocationID` 追加、`serviceMatchesProperties` 的 `CFEqual` 比较，以及 CoreBrightness 键盘背光容器（`VendorID == 1452`）与后置 ALS 模块（`placement == 2`）的入口条件，均与正文一致。

复核原文见 `out/ida/ro-2026-11-30/b2-6b/review-main.md`。

## 2. CoreBrightness 环境光服务匹配

### 2.1 系统级匹配集

`-[BLControl startHIDSystemClient]`（CoreBrightness `0x1e27085d0`）把两类 ALS usage pair 放进服务匹配集合：Apple 厂商页 `0xFF00/4` 与标准传感器页 `0x20/0x41`。`newDevicePariMatchingDictionaryWithPage:andUsage:`（`0x1e2708370`）构造嵌套的 `DeviceUsagePairs` 匹配字典：内层是 `DeviceUsagePage` 与 `DeviceUsage` 键，外层把单元素数组放到 `DeviceUsagePairs` 键下。系统级到达回调只按 usage pair 过滤，Built-In、VendorID、位置不在这一层。

### 2.2 键盘背光容器

`ALS service %p: builtIn=%u location=%lu` 所在函数是 `-[CBKeyboardBacklightContainer addHIDServiceClient:]`（`0x1e26b9968`）。命中 `0xFF00/4` 时直接接受，不读取 Built-In、VendorID 或 SensorLocation。对标准 HID 传感器页 `0x20/0x41`，它读取三个服务属性：`VendorID`、`Built-In`、`SensorLocation`；接受条件是 `Built-In` 为真且 `VendorID == 1452`，`SensorLocation` 只进日志。

被接受后容器执行 `keyboardBacklightInitialization`，再把服务转给子对象。该条件首先是键盘背光容器的服务入口条件，不能外推成所有 ALS 消费者的统一条件。

### 2.3 内置显示与后置 ALS

内置显示自动亮度 `-[CBABModuleiOS addHIDServiceClient:]`（`0x1e264c85c`）只检查 `0xFF00/4`；初始化完成并创建 AABC 后打印 `ALS service for internal display ready`。

后置 ALS 模块 `-[CBRearALSModule addHIDServiceClient:]`（`0x1e26aefc4`）也只检查 `0xFF00/4`，随后要求 `placement == 2` 才保存为后置 ALS 并打印 `Found rear ALS sensor %@.`。`CBColorModuleShared hasRearALS`（`0x1e26105cc`）把 `placement == 2` 或 `location == 258` 判为后置 ALS；258 的枚举名或位含义未确认。

外接显示模块 `-[CBABModuleExternal addHIDServiceClient:]`（`0x1e26df184`）同时接受 `0x20/65` 或 `0xFF00/4`，另按 `containerID` 与 `Built-In` 判断；这是外接显示策略，不覆盖内置显示结论。

### 2.4 服务层属性

`CBALSService initWithHIDALSServiceClient:`（`0x1e279cbdc`）把 `SensorLocation` 存入 +96、`Placement` 存入 +104、`Built-In` 存入 +40，并从 `ColorSupport` 或 `crgb` 读入 +56。服务层确实区分 `SensorLocation` 与 `Placement` 两个键。

## 3. CoreMotion 加速度计与陀螺仪匹配

### 3.1 usage pair

`CLAccelerometer::openHidDevice`（CoreMotion `0x19c61a340`）传入 packed 常量 `0x30000FF00`：usage page `0xFF00`、usage `3`。`CLGyro::openHidDevice`（`0x19c621834`）传入 `0x90000FF00`：usage page `0xFF00`、usage `9`。设备对象 +0x10 是 usage，+0x14 是 usagePage。匹配时先调 `IOHIDServiceClientConformsTo(service, usagePage, usage)`，成功后再比较属性字典。

iPhone18,3 设备树与上述 usage pair 完全一致：accel `device-usage-page = 0xff00, device-usage = 3`；gyro `device-usage-page = 0xff00, device-usage = 9`。

### 3.2 属性匹配字典

两个 openHidDevice 的属性字典都从同一个静态单键字典复制：`{Built-In: kCFBooleanTrue}`。若配置项 `IMULocationID` 能按 uint32 读出，再插入 `LocationID = NSNumber(unsignedInt:)`。

`serviceMatchesProperties`（`0x19c6268b4`）逐键枚举属性字典，用 `IOHIDServiceClientCopyProperty` 取服务值做对象相等比较；任一键缺失或不等即失败。模板值是 `kCFBooleanTrue` 本体，`Built-In` 应按布尔对象发布。

完整有效匹配条件：

- 加速度计：`IOHIDServiceClientConformsTo(service, 0xFF00, 3)` 为真，且 `Built-In` 等于 CFBoolean true；若配置存在 `IMULocationID`，`LocationID` 还必须等于该值。
- 陀螺仪：`IOHIDServiceClientConformsTo(service, 0xFF00, 9)` 为真，其余条件相同。

该路径没有把 `Transport`、`DeviceUsagePairs`、`PrimaryUsagePage`、`PrimaryUsage` 插入匹配字典。`refreshDeviceServiceRefs` 读取 `PrimaryUsage*` 与 `LocationID` 只用于日志诊断。

## 4. 对本项目实现的直接影响

### 已确认

1. ALS：input26 的 `0xFF00/4 + Built-In=true` 已满足 CoreBrightness 键盘容器、内置显示模块和后置模块的入口 usage 条件。当前 `VendorID=0` 不影响 `0xFF00/4` 路径，但会影响标准 `0x20/0x41` 路径。
2. 加速度计：应注册 `usagePage 0xFF00, usage 3`，发布 `Built-In = kCFBooleanTrue`；若系统配置存在 `IMULocationID`，还必须发布相同整数的 `LocationID`。input26 当前没有该服务。
3. 陀螺仪：应注册 `usagePage 0xFF00, usage 9`，其余服务属性条件与加速度计一致。input26 当前没有该服务。

### 推测

1. `0xFF00/4` 是 Apple 内置 ALS 的厂商页 usage，`0x20/0x41` 是标准 HID 传感器页 ALS 的兼容入口。依据是 BLControl 同时匹配两者、各模块的差异处理；usage 名称仍待 Apple 头文件证实。
2. `placement == 2` 很可能表示后置 ALS，`SensorLocation == 258` 是另一种位置编码。依据仅为比较结果，枚举定义未确认。
3. 若要让后置 ALS 或颜色 ALS 被正确选择，还需要内核服务发布 `Placement`／`SensorLocation`／`ALSSensorType`／`ColorSupport` 等属性；具体值需要真机内核驱动材料。

## 5. 缺口

1. `SensorLocation` 与 `Placement` 的枚举表未找到，需要 IOHIDFamily 传感器头文件。kernelcache 显示内核不发布 `SensorLocation`，接近服务的 `Placement`=1 来自 personality，见[传感器内核服务](2026-11-30-ro-sensor-kernel-services.md)第 2 节。
2. 真机 ALS 服务最终发布的完整属性集合仍需真机 IORegistry；kernelcache 能确认的部分见[传感器内核服务](2026-11-30-ro-sensor-kernel-services.md)第 2 节。
3. 已回答：`IOHIDServiceClientConformsTo` 只遍历服务的 `DeviceUsagePairs`，不查 `PrimaryUsage*`，见 [HID 服务匹配规则](2026-11-30-ro-hid-matching-rules.md)第 2 节。
4. 部分回答：`IMULocationID` 是 `com.apple.CoreMotion` 偏好域（locationd 用 `com.apple.locationd`）的键，键存在时才加入匹配字典，见 [HID 服务匹配规则](2026-11-30-ro-hid-matching-rules.md)第 3 节；量产 iPhone 上没有该键属推测。
5. `CBABModuleiOS` 用 registry id 反查 IOService 的类型处理存在反编译歧义，未作为结论。
6. 已回答：加速度计与陀螺仪的坐标系和单位由 AOP 固件决定，内核只透传，见[传感器内核服务](2026-11-30-ro-sensor-kernel-services.md)第 5 节。

## 6. 统计与产物

- 已确认 27 项、推测 5 项、缺口 6 项；notes 在 `out/ida/ro-2026-11-30/b2-6b/notes.md`。
- 主要 IDA 输入：`out/ida/ro-2026-11-30/b2-6b/CoreBrightness.i64`、`out/ida/ro-2026-11-30/b2-6b/CoreMotion.i64`。
- 辅助产物：`CoreBrightness.flat`、`CoreMotion.flat`、方法表与 stub 表。
