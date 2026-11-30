# 传感器内核驱动发布的服务只读分析（题 7）

跟进：`docs/analysis/2026-11-30-ro-sensor-hid-contract.md` 第 8 节缺口 1、`docs/analysis/2026-11-30-ro-sensor-hid-followup.md` 缺口 1、2。适用版本：iOS 26.6.2（23G90）kernelcache（fileset Mach-O）；地址为 kernelcache 地址。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-7/notes.md`（12 节，含各函数反编译存档与同目录字符串/prelink 提取文件），主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话用 idalib 复核两条（共享会话 82f637c8，只读未关闭）：

1. ALS type 12 事件：`AppleSPUALSColorDriver::copyEvent`（0xfffffe0008403170）逐条核对——type 12 分支、lux 写入 0xC000B（浮点）、派生量写入 0xC000A、0xC0006-0xC0009 清零、5 个 float 进事件数据区。复核成立。
2. accel type 13 字段：IOHIDFamily `sub_FFFFFE0009CE0D94` 写字段 0xD0000/0xD0001/0xD0002、派发类型 13。复核成立。
3. 入库前主会话另行复核：prox 属性分发函数 `sub_FFFFFE00090F10B4` 从 `DispatchProxEvent` 字典取 `DetectionMask` 后调 vtable+1824；陀螺仪加工函数 `sub_FFFFFE0009CE10EC` 写字段 0x140000～0x140002（type 20）。复核成立。第 2、5 节由主会话按 notes 第 1、3、4 节补写。

## 2. 内核扩展与各类服务的属性（已确认）

出处：kernelcache `__PRELINK_INFO` 的 IOKitPersonalities（导出为 notes 目录的 `prelink-info.xml`），以及 AppleSPUHIDDriver 的 usage 分发函数 `sub_FFFFFE00092ADE90`（com.apple.driver.AppleSPU）。

| 服务 | 内核驱动（扩展） | personality 带入的属性 | 驱动另写的属性 |
|---|---|---|---|
| 加速度计 0xFF00/3 | AppleSPUHIDDriver（AppleSPU），通用驱动，没有按 usage 匹配的 personality | Transport=SPU | `dispatchAccel`=1；0xFF00/30 高 g 加速度计走同一分支 |
| 陀螺仪 0xFF00/9 | 同上 | Transport=SPU | `dispatchGyro`=1，另读 provider 的 `use-aop-force_pwm` |
| 接近 0xFF00/8 | AppleProxHIDEventDriver、AppleAtlantisProxHIDEventDriver、AppleSphinxProxHIDEventDriver（AppleProxDriver） | DeviceUsagePairs [{0xFF00,8}]、Built-In=true、Placement=1、Transport=SPU；后两者另带 VendorID 1452、ProductID 1361／1362、NeedsHostState、SuggestedLPAScreenOffHysteresisMs 2000／0 | 无 |
| 环境光 0xFF00/4 | AppleSPUALSSealionDriver 等（AppleSPU）、AppleSPUCT7xx／VD62xx（AppleALSColorSensor）、AppleSPUCT836（AppleEmbeddedLightSensor） | DeviceUsagePairs [{0xFF00,4}]、Transport=SPU | `UseAABPlugin`=1、`AutoRateControl`=1 |

- 所有 personality 都不按 0xFF00/3、0xFF00/9、0xFF00/10、0xFF00/30 匹配，加速度计、陀螺仪与磁力计只由通用的 AppleSPUHIDDriver 接管。
- AppleSPU 的 `sub_FFFFFE00092A1910` 给所有 SPU 传感器服务写 `Built-In`=1。
- AppleHIDALSService 的 personality 按 PrimaryUsagePage 0x20、PrimaryUsage 0x41 匹配，是外接 USB 环境光传感器的驱动，内置环境光不走这条路径。
- `SensorLocation` 在全部内核扩展字符串中零命中，iPhone 内核不发布该属性。
- AppleSPURose 与 AppleSPUSphere 是 AOP 协处理器通道驱动，personality 不按 HID usage 匹配，不发布 HID 服务。

## 3. ALS 事件内核生产侧（已确认）

`AppleSPUALSColorDriver::copyEvent`（kc 0xfffffe0008403170）对 type 12 构造事件：lux 显式写入字段 0xC000B（浮点 setter），0xC000A 写另一浮点派生量，0xC0006-0xC0009 清零；构造路径另将 5 个 float 位型字（lux+4 通道，对象偏移 +632/+640/+644/+648/+652）原样写入事件数据区（创建函数 kc 0xfffffe0009ca99c0，`data[1]=12`）。内核留有 lux 强制覆盖调试口（reportEvent 中 +441 标志→+444 覆盖，kc 0xfffffe0008407860）。

## 4. prox 用户态注入入口（已确认）

`sub_FFFFFE00090F10B4`（kc 0xfffffe00090f10b4，AppleProxDriver）：写服务属性 `DispatchProxEvent={"DetectionMask":<n>}` 即触发 vtable+1824 合成事件派发；`DetectionMode`/`DisableUIUsage`/`HostStateNotification`（含 ProxDetectionMode/DisplayState/ChangeSource）逐键语义已记录于 notes。prox 服务的 Built-In/Placement=1/Transport 全部来自 personality 合并，驱动自身不发布。

## 5. ReportInterval 处理与坐标系（已确认）

AppleSPUHIDDriver 的服务属性分发函数 `sub_FFFFFE00092D2CE4`（kc，AppleSPU）按服务能力位分区处理加速度计、陀螺仪、磁力计与气压计的键：

- `ReportInterval`：取 OSNumber 原样存入对象 +248，不做单位换算；之前没有 BatchInterval 时填入缺省 10000。随后打包成 `ap-report` 命令连同 BatchInterval 发给 AOP 固件。
- `ReportInterval` 为 0 时同时清零 BatchInterval 与 RawInterval。
- `BatchInterval` 打包成 `ap-batch` 命令，`RawInterval` 发 AOP 命令 92，同样原样转发。
- `Shake` 字典（`ThresholdX`、`ThresholdPeriod` 等）打包成 AOP 命令 9 下发，摇动检测在固件内完成。

采样节流在 AOP 固件里执行，内核只转发数值。

坐标系与单位：`accel-orientation`、`gyro-orientation`、`ARot`、`GRot` 在内核扩展字符串中零命中，内核不读加速度计、陀螺仪的安装方位矩阵；旋转、校准与缩放都在固件内完成，内核透传固件给出的数值。加速度计与陀螺仪的轴向和量纲因此没有内核侧契约，input26 注入时按 CoreMotion 与 backboardd 的预期取值，用静止时的重力读数校正。

## 6. accel／gyro 事件字段三方一致（已确认）

IOHIDFamily `sub_FFFFFE0009CE0D94` 写字段 0xD0000/1/2、涉及 type 13（accel）；`sub_FFFFFE0009CE10EC` 同构 type 20（gyro）。内核侧与用户态 contract 完全一致。

## 7. 其他闭环（已确认）

- 出厂校准装载器 `sub_FFFFFE00092AF898` 按能力标志构建逐传感器校准表（accel 8/gyro 7/compass 10/pressure 4 条目）。
- `sysconfig-location-id-override` 语义确认为多实例传感器校准寻址，与 HID LocationID 无关。
- `IOHIDOrientationType`/`IOHIDPlacementType` 从 provider 读取，AOP 与 kext orientation 不一致则放弃启动。
- fast path 为 IOHIDFamily 通用机制（entitlement `com.apple.hid.system.fast-path-motion-event-privileged` 等）。
- `HIDServiceSupport` 由 IOHIDProviderPropertyMerger 自动合并（contract 缺口 8 闭环）。

## 8. 缺口

1. ALS lux 最终消费字段与编码：copyEvent 的显式字段写与数据区位型字两条路径编码可能不同（IEEE 位型或定点），需真机事件对照。该项决定 input26 注入 ALS 事件时写哪个字段。
2. prox 事件（type 14、字段 0xE000x）的内核生产函数未定位，用户态 contract 的 type 14 与 mask 语义不受影响。
3. SPU 数据包到加速度计、陀螺仪事件的最初生产函数未定位；IOHIDFamily 侧 type 13／20 加工函数是构造、克隆还是归零，未逐指令确认。
4. 服务属性 `Orientation`／`Placement` 的直接发布点未在反编译中看到，只有 `IOHIDOrientationType` 读取侧与 IOHIDFamily 键名两端的依据。
5. 各 ALS 芯片变体的 `ALSSensorType` 枚举值未提取。

## 9. 统计与产物

已确认标注 14 处、缺口 5 项。产物：notes.md、`prelink-info.xml`（全量 IOKitPersonalities）、8 个 kext 字符串提取、反编译存档若干。方法学注意：AppleSPURose/Sphere 字符串未通读，已凭 personality 判定其与 HID 服务无关。
