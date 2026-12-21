# P14 deviceMotion SPU 接口分析（2026-12-21）

适用范围为 REDMI K90 annibale、XNU 12377、iOS 26.6.2 23G90。本文记录 `CMDeviceMotion` 融合服务、CoreMotion 报文字段和 FastPath 接口的静态结论，以及 `p14spu36-p14spu50` 的真机结果。

## 1. 已确认结果

原始 accel、gyro、mag 服务继续由 input26 发布为虚拟 HID 服务。设备运动融合通过 `0xff0c/0x0005` 的虚拟服务提供 52 字节 type-3 `vendor-defined` 事件，CoreMotion 的 `CLSensorFusionServiceSPU::populateDeviceMotion` 解析该事件并生成 `CLSensorFusionService::Sample`，最终进入 `CLDeviceMotion` 的 dispatcher。

最终真机轮次 `kernel-12377-p14spu36-p14spu50` 的公开 API 结果如下：

| 项目 | 结果 |
|---|---|
| 模式 | `fDeviceMotionMode` 自动为 3，`mode=0x128/3/3`，`noSim=1/1` |
| handler | 10 秒内 63 个有效样本，`bad=0` |
| pull | 10 个有效快照，`stamp=115.537` |
| gravity | `-0.8520 -0.0081 -0.5235` |
| userAcceleration | `0.0030 -0.0002 0.0017` |
| attitude | `-1.0198 0.0081 0.0028` |
| quaternion | `0.0042 -0.4881 -0.0007 0.8728` |
| 原始传感器 | accel 67、gyro 62、mag 50，三路 `bad=0` |
| 自动旋转 | SpringBoard 与 MotionCheck 进入横屏 |
| Safari | `example.com` 页面按横屏渲染 |

测试应用没有写入 `CMMotionManager` 私有字段。CoreMotion 日志出现连续的 `variant,3,mode,1,status,0x100`，`clientID` 递增。

## 2. CoreMotion 报文解析

`CLSensorFusionServiceSPU::populateDeviceMotion` 位于 23G90 CoreMotion 的 `0x19c614204`。函数把 vendor 数据取到栈上，按首字节选择长度表：

| type | 长度 | 解析结果 |
|---|---|---|
| 1 | 5 字节 | 旧版紧凑报告 |
| 2 | 100 字节 | 独立字段报告 |
| 3 | 52 字节 | 6-axis 融合报告，带 quaternion、rotationRate 和 userAcceleration |
| 4 | 52 字节 | 另一个 52 字节变体，映射到 `variant=2`，不提供 userAcceleration |

旧实现使用 `type=4`、全零 `status` 和 `clientID=0`。CoreMotion 日志对应为 `variant,2,mode,1,status,0x00,clientID,0`，样本没有进入 `CMDeviceMotion` handler。type 3 路径要求：

```text
+0x00  uint8   type = 3
+0x01  uint16  status = 0x0100
+0x03  uint8   reserved = 0
+0x04  uint64  clientID
+0x0c  float4  qx, qy, qz, qw
+0x1c  float3  rotationRate (rad/s)
+0x28  float3  userAcceleration (g)
```

解析函数对四元数做归一化，并在 `CLDeviceMotion` 路径中使用下述重力公式。四元数中 w 在最后，不能按内部 `CMAttitude` 的 w-first 布局直接写事件载荷。

```text
gx =  2 * (qy * qw - qx * qz)
gy = -2 * (qx * qw + qy * qz)
gz =  2 * (qx * qx + qy * qy) - 1
```

## 3. FastPath 与事件回调

CoreMotion 调用 IOKit 导出的 `IOHIDServiceClientFastPathInit` 和 `IOHIDServiceClientFastPathCopyEventWithStatus`。IOHIDLib 插件中的 `IOHIDEventServiceFastPathClass` 通过 selector 0、1、2 分别处理 open、close 和 copyEvent；copyEvent 读取共享内存中的 `uint32_t length` 与随后序列化的事件。

当前 23G90 真机日志中只出现 selector 0、1 对应的 FastPath 打开和关闭，selector 2 没有出现。与此同时，`IOHIDVirtualServiceClientDispatchEvent` 发送的 type-3 vendor 事件已经被 `CLSensorFusionServiceSPU` 解析并送入 `CLDeviceMotion`，说明该版本的设备运动样本链路依赖虚拟 HID 事件回调，不依赖 FastPath copyEvent。内核保留 selector 2 的共享内存协议，作为 FastPath 客户端兼容路径。

`CLSensorFusionServiceSPU` 的 `getSample` 在 FastPath 不可用或没有新事件时回退到对象内缓存；事件回调路径把 `populateDeviceMotion` 的结果写入该缓存并通知 dispatcher。这解释了 provider 打开 FastPath 后，普通 HID 事件仍能产生 `CMDeviceMotion` 样本。

## 4. 方向与自动旋转

23G90 的 `locationd` 常规代码段没有发现对 `0x20/0x8a` 的直接常量使用。`CLOrientationNotifier` 的监听入口是 `onAccelerometerData` 和 `onGyroData`，方向解算继续使用原始加速度服务。K90 不需要重新发布独立方向虚拟服务，避免了此前 `AOP service doesn't exist` 的接口失败链。

Safari 的方向由 SpringBoard 的界面方向管线处理，控制中心锁定仍由系统保存。最终轮中设备处于横屏且未锁定时，Safari 页面和 MotionCheck 都按横屏渲染。

## 5. 失败原因的静态对照

| 旧结果 | 新结果 | 直接原因 |
|---|---|---|
| `deviceMotionAvailable=1`，mode 为 0 | mode 自动为 3 | usage 5 虚拟服务和 SPU provider 已存在，CoreMotion 选择 SPU 融合服务 |
| `variant=2`、`status=0`、`clientID=0` | `variant=3`、`status=0x100`、`clientID` 递增 | 旧报文使用 type 4 和零状态；新报文使用 type 3 和 initialized 位 |
| handler 零样本 | handler 63 样本 | `populateDeviceMotion` 原先把旧包解析为缺少 userAcceleration 的变体，未进入有效样本派发 |
| gravity 与原始加速度无关 | 两者一致 | 旧报文把重力写进 rate 字段；新报文按真实 quaternion 计算重力，并用原始重力向量做互补反馈 |

## 6. 证据与代码

实现位于 `hackios-xnu-userland/userland/src/services/input26_motion_fusion.c`、`input26_service.c` 和 `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleSPU.cpp`。详细接口和融合参数见 [deviceMotion SPU provider 设计](../plan/2026-12-21-p14-device-motion-provider-design.md)。

最终真机 PNG 截图位于 `docs/progress/evidence/k90auto/kernel-12377-p14spu36-p14spu50/run/png/shot-00718.png` 和 `run/png/shot-01016.png`；CoreMotion 日志 `run/s034.log` 包含 `status,0x100` 与递增的 `clientID`。
