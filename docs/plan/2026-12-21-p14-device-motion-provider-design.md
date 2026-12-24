# P14 deviceMotion SPU provider 详细设计（2026-12-21）

## 1. 目标与当前结果

本设计覆盖 REDMI K90 annibale、XNU 12377、iOS 26.6.2 23G90 的 `CMDeviceMotion`、系统自动旋转和 Safari 横屏。`CMMotionManager` 的加速度、陀螺仪、磁力计以及 HID 触摸路径继续使用 input26 的虚拟服务。

截至 `12377-p14spu36`，以下链路已在真机通过：

- 普通应用不写入任何 `CMMotionManager` 私有字段，`fDeviceMotionMode` 自动为 3，`isDeviceMotionActiveNoSim=1`。
- `startDeviceMotionUpdatesUsingReferenceFrame:CMAttitudeReferenceFrameXArbitraryZVertical` 的 handler 在 10 秒内收到 63 个有效样本，`deviceMotion` 轮询接口收到 10 个有效快照。
- 静止时 `gravity` 与原始加速度一致，`userAcceleration` 模长小于 `0.004 g`，姿态四元数模长为 1。
- 设备处于横屏姿态且系统未锁定方向时，MotionCheck 与 Safari 页面均按横屏渲染。
- 同轮 accel、gyro、mag 回调继续增长，三路 `bad=0`，系统进程没有重启。

本次不包含计步、抬手唤醒、磁力计硬铁／软铁校准、ALS 自动亮度、主动通话接近模式，以及已知方向的正负 90° 陀螺仪标定。

## 2. 最终数据路径

```text
SSC accel / gyro
  -> annibale_sensors V2 snapshot（received_at 为 AP Mach ticks）
  -> input26 dispatch queue（50 ms 轮询最新样本）
  -> input26_motion_fusion 6-DoF 融合
  -> 0xff0c/0x0005 虚拟 HID 服务上的 52 字节 type-3 vendor-defined 事件
  -> IOHIDVirtualServiceClientDispatchEvent
  -> CoreMotion CLSensorFusionServiceSPU::populateDeviceMotion
  -> CLDeviceMotion dispatcher
  -> CMMotionManager / 应用进程
```

自动旋转使用同轮的原始加速度和陀螺仪服务，`CLOrientationNotifier` 通过 `onAccelerometerData`、`onGyroData` 进入姿态路径，SpringBoard 保留控制中心的方向锁定策略。23G90 不需要依赖 `0x20/0x8a` 独立方向服务来产生设备方向。

SPU provider 还提供 `AppleSPUHIDDevice`、`AppleSPUHIDDriver`、`AppleSPUHIDService` 和 `AppleSPUHIDDeviceUserClient`，让 CoreMotion 的 `CLSPUHIDDriverInterface` 能按 registry ID 找到对象并完成 FastPath open。当前 23G90 的样本实际由虚拟 HID 服务事件回调送入 CoreMotion；FastPath selector 2 在整轮日志中没有出现，不能把 selector 2 作为样本链路的前置条件。

线程边界如下：

- `start_motion_poller` 在专用 dispatch queue 上创建 50 ms 定时器，accel、gyro、mag 轮询和 SPU 派发在该队列串行执行。
- `spu6_fusion`、`spu6_fusion_report`、`spu6_fusion_report_timestamp` 只由该队列读写。
- CoreMotion 属性回调只原子更新 `spu6_report_interval_us`，并向日志报告 usage 5 的 `ReportInterval`。
- 事件时间使用传感器样本的 `received_at`，不能使用轮询触发时刻。

## 3. 23G90 报文契约

`CLSensorFusionServiceSPU::populateDeviceMotion` 的 type-3 报文体固定为 52 字节。偏移和含义如下：

| 偏移 | 类型 | 字段 | 约束 |
|---|---|---|---|
| `0x00` | `uint8_t` | report type | 固定为 3 |
| `0x01` | `uint16_t` | status | 固定为 `0x0100`，bit 8 表示已初始化 |
| `0x03` | `uint8_t` | reserved | 0 |
| `0x04` | `uint64_t` | client ID | 每产生一条融合样本递增，首值为 1 |
| `0x0c` | 4 × `float` | quaternion x, y, z, w | 单位四元数，w 在最后 |
| `0x1c` | 3 × `float` | rotationRate x, y, z | rad/s，已扣除估计偏置 |
| `0x28` | 3 × `float` | userAcceleration x, y, z | g，等于实测加速度向量减姿态预测重力 |

四元数到设备坐标系重力的换算固定为：

```text
gx =  2 * (qy * qw - qx * qz)
gy = -2 * (qx * qw + qy * qz)
gz =  2 * (qx * qx + qy * qy) - 1
```

事件通过 `IOHIDEventCreateVendorDefinedEvent(allocator, timestamp, 0xff0c, 5, 0, payload, 52, 0)` 创建，并调用 `IOHIDEventSetIntegerValue(event, 0x0004, 1)` 标记为内建事件。

两类失败报文已经有真机对照：

- 旧实现写入 `type=4`、全零 `status` 和 `clientID=0`，CoreMotion 日志显示 `variant,2,mode,1,status,0x00`，`CMDeviceMotion` handler 始终为零。type 4 走另一个 52 字节变体，不提供本路径需要的 userAcceleration。
- type 3、`status=0x0100`、非零 `clientID` 后，同一服务日志显示 `variant,3,mode,1,status,0x100`，`clientID` 连续递增，handler 和 pull 接口都产生样本。

## 4. 6-DoF 融合实现

`input26_motion_fusion.c` 使用设备坐标系上的重力向量和角速度：

1. 输入加速度 `annibale_motion_snapshot_v2.sample.xyz_milli` 是 milli-m/s^2，转换为 CoreMotion 重力向量 `g_meas = -xyz_milli / 1000 / 9.80665`。
2. 输入陀螺仪 `xyz_milli` 是 milli-rad/s，转换为 rad/s；`received_at` 经 `mach_timebase_info` 转换为纳秒，相邻样本差限制在 `1 ms` 到 `250 ms`。
3. 首个合法加速度用于初始化无航向参考的姿态。`g_meas` 归一化后取 `w = 1 - uz`、`qx = -uy`、`qy = ux`、`qz = 0`，随后归一化。合法范围使用 `|g_meas|^2 in [0.25, 4.0]`。
4. 陀螺仪与预测重力之间使用互补反馈：仅当 `| |g_meas| - 1 | < 0.15` 时计算 `e = g_meas x g_predicted`，比例系数为 1.0，偏置积分系数为 0.02，偏置限制在 `±0.1 rad/s`。
5. 使用 `q' = q * (0, omega)` 的右乘更新，半角步长为 `0.5 * dt`，每步归一化四元数。
6. 输出 `userAcceleration = g_meas - g_predicted`；静止时两者接近，线性运动时产生对应分量。
7. 首个陀螺仪样本只建立时间戳，不进行积分；首个合法融合输出前不会派发事件。`start_motion_poller` 每次启动都会重置融合状态。

融合状态由 `input26_motion_fusion` 保存，输出结构 `input26_spu_motion_report` 在头文件中固定为 52 字节，并在编译期用 `_Static_assert` 校验。模块不依赖 CoreFoundation 或 IOKit，宿主测试可以直接编译执行。

## 5. 内核与用户态实现

| 文件 | 职责 |
|---|---|
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleSPU.cpp` | 内建 `AppleSPUHIDDevice` 家族、SPU 属性、插件表、虚拟 IOService 两级父节点和 `AppleSPUHIDDeviceUserClient` |
| `hackios-xnu-kernel/xnu/files/bsd/sys/annibale_sensors.h` | `ANNIBALE_SENSORS_SET_SPU_ID` 与 `ANNIBALE_SENSORS_SPU_EVENT` 内核／用户态 ABI |
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors.c` | 把虚拟 service registry ID 绑定到 provider，以及接收序列化 SPU 事件 |
| `hackios-xnu-userland/userland/src/services/input26_motion_fusion.c` | 6-DoF 融合、四元数积分、偏置反馈和 52 字节报文 |
| `hackios-xnu-userland/userland/src/services/input26_service.c` | 虚拟 `0xff0c/5` 服务、ReportInterval、事件创建与派发 |
| `hackios-xnu-userland/userland/compile_targets.py` | 把融合模块加入 `input26-service` 目标 |
| `hackios-xnu-userland/tools/tests/test-input26-motion.py` | ReportInterval、报文布局、静止重力和 90° 积分方向测试 |

内核 provider 的属性包括 `Built-In=true`、`Transport=SPU`、`HIDServiceSupport=true`、`UsagePercent=100`、`QueueSize=0x4000`。`IOCFPlugInTypes` 同时提供 AppleSPULib 的 `7ACF5332-1A35-4893-87CB-BA64E1887FAE`、`3BC5CC87-845E-48AB-A9C2-9436001BA68A` 和 IOHIDLib 的 `0B842ADD-C395-4352-95F6-6585EB515623`。

`AppleSPUTimesync` 的 `timesync` 字典必须同时有 `ap`、`ap-cont`、`spu` 和 `calendar` 四个键，单位均为纳秒，每次读取时取当前时钟。本机事件使用 AP 时间，所以 `spu` 与 `ap` 相同。`SBWakeLogger`（SpringBoardFoundation）把取出的值直接交给 `CFNumberGetValue`，不检查空值；AppleSPULib 和 liblog_aop 也读取其中的键。

`AppleSPUHIDDeviceUserClient` 接受 `ashd` 与 FastPath 类型 `2`，内存类型 0 共享 16 KiB 缓冲区，selector 0、1、2 分别处理 open、close 和队列复制。selector 2 的共享布局为 `uint32_t length` 加序列化 `IOHIDEvent`；当前系统构建不调用该 selector，保留它是为了兼容同一 ABI 的 FastPath 客户端。

input26 为每个 SPU usage 绑定连续 registry ID，先按前一个服务推断并调用 `ANNIBALE_SENSORS_SET_SPU_ID`，服务创建后再按实际 `IOHIDServiceClientGetRegistryID` 修正一次。usage 5 的 ReportInterval 写入 `spu6_report_interval_us`，0 停止派发，正值按微秒节流。事件同时调用 `IOHIDVirtualServiceClientDispatchEvent`，并序列化后投递到 `ANNIBALE_SENSORS_SPU_EVENT` 的事件槽。

HID 注册属性与动态属性必须分开保存。2026-12-21 的 WeatherWidget 定位复测发现，CoreMotion 写入 `Shake` 的 CFDictionary 属性后，`CLIoHidInterface::Apply all dirty device properties` 因属性字典被并发改写而反复触发 `locationd` 崩溃。`input26_service.c` 将注册字典保存为只读快照，动态属性写入 `dynamic_properties`，并由 `service_properties_lock` 保护查找、写入和 `CFRetain`。该修改保留既有 usage、ReportInterval 和事件格式；五个 input26 宿主回归及 WeatherWidget 定位真机轮次通过，修正版输入服务 SHA-256 为 `869e83c188373437caedd436ced02c6ed54b72364f3adb5f7c9bf17ebb70efd3`。

## 6. 构建、测试与真机验收

宿主测试：

```sh
python3 hackios-xnu-userland/tools/tests/test-input26-motion.py
```

用户态编译：

```sh
cd hackios-xnu-userland/userland
COMPILE_ONLY=1 bash build.sh > /tmp/userland-build.log 2>&1
```

内核编译：

```sh
cd hackios-xnu-kernel
bash xnu26/build-macos.sh > out/xnu26-build-p14spu36.log 2>&1
python3 ../tools/k90auto/register-kernel.py 12377-p14spu36
```

最终内核 `hackios-xnu-kernel/out/xnu12377-p14spu36.bin` 的 SHA-256 为 `af9e4a2e255c363c686fdab2c2a25d3b24cec202af26bcfed5b09e9a3102e625`。最终轮 `kernel-12377-p14spu36-p14spu50` 的输入服务 SHA-256 为 `9eceedcb6429c06f575de5ddde882ec92778f3416200fee1f5e6b9421ae362a7`。

真机结果使用公开 `CMMotionManager`，测试应用没有写入 `fDeviceMotionMode`：

| 项目 | 最终读数 |
|---|---|
| 模式 | `mode=0x128/3/3`，`noSim=1/1` |
| 运行时间 | 10.0 秒 |
| accel | `n=67 bad=0 xyz=-0.8490 -0.0083 -0.5218` |
| gyro | `n=62 bad=0 xyz=0.0000 0.0000 0.0000` |
| mag | `n=50 bad=0 xyz=254.6 7.4 -300.8` |
| DeviceMotion handler | `active=1 n=63 bad=0` |
| DeviceMotion pull | `active=1 n=10 stamp=115.537` |
| gravity | `-0.8520 -0.0081 -0.5235` |
| userAcceleration | `0.0030 -0.0002 0.0017` |
| attitude | `-1.0198 0.0081 0.0028` |
| quaternion | `0.0042 -0.4881 -0.0007 0.8728` |

MotionCheck PNG 截图位于 `docs/progress/evidence/k90auto/kernel-12377-p14spu36-p14spu50/run/png/shot-00718.png`。Safari 横屏 PNG 截图位于同轮 `run/png/shot-01016.png`。CoreMotion 日志 `run/s034.log` 中存在连续的 `variant,3,mode,1,status,0x100` 记录，且没有 `spu: registry match` 调试输出。

## 7. 故障定位表

| 现象 | 根因 | 核对点 |
|---|---|---|
| `deviceMotionAvailable=1` 但 mode 为 0 | 没有选择 SPU 融合服务 | 读取 `CMMotionManager` 的 mode，确认 provider、usage 5 服务和 registry ID |
| 熄屏后唤醒时 SpringBoard 崩溃，屏幕转菊花 | `timesync` 字典缺 `ap-cont` 和 `calendar`，`-[SBWakeLogger _lock_wakeDidBegin:]` 读到空值；`f0ace833` 引入，内核 `e8fb589b` 补齐键（[GitHub #48](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/48)），`d5fea95d` 改为真实时钟 | 按[真机调试手册 §4.3](device-test-playbook.md#43-锁屏与唤醒回归)核对唤醒前后的进程号 |
| `variant,2,status,0` | 写入了 type 4 或全零状态 | 改为 type 3、`status=0x0100`、非零 `clientID` |
| handler 为零但日志有 SPU 样本 | 事件缺少 initialized 位或字段偏移错误 | 核对 52 字节布局、w 在最后、userAcceleration 在 `0x28` |
| gravity 与原始加速度不一致 | 使用了轮询时间、错误符号或未归一化四元数 | 比较 `g_meas`、预测重力和 `received_at`；检查 `q` 的模长 |
| Safari 仍按竖屏显示 | 系统方向锁定、横屏模型未闭合或传感器事件停止 | 检查控制中心锁定状态、SpringBoard 方向状态和 accel/gyro 回调 |
| 样本率只有约 6 Hz | 当前 SSC 配置固定为低速率，input26 定时器按最新样本派发 | 记录 `stream config`、回调间隔和 `samples/s`，不要把请求的 10 ms 误报为实际 10 ms |

## 8. 剩余边界

当前 SSC accel、gyro 使用固定低速率，真机观察到约 5～6 Hz 的设备运动样本；提高速率需要同时设计按客户端请求切换 SSC 频率、空闲停流和功耗预算，不能直接修改单一常量。

陀螺仪三轴符号和角速度尺度需要人工在三个轴完成已知正负 90° 转动后验收。磁力计校准、计步、抬手唤醒和 ALS／接近的完整行为继续按 [P14 传感器实现规格](2026-12-20-sensors-imu-als-design.md)中的后续条目推进。
