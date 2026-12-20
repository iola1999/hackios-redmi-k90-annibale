# P14 deviceMotion 与 SPU 驱动接口分析（2026-12-21）

适用范围为 REDMI K90 annibale、XNU 12377、iOS 26.6.2 23G90。本文只整理 `CMMotionManager` 原始 IMU 与 `CMDeviceMotion` 的差异，不修改输入服务。原始 accel/gyro 的 HID 事件路径已经通过 `input26` 和公开 API 验证；本文关注融合服务未启动的原因。

## 1. 已确认结果

`motion6`、`motion7`、`motion8` 和 `motion9` 使用同一个 `input26-service` 和 `12377-p14env2` 内核。`MotionCheck` 调用公开 `CMMotionManager`：

| 项目 | 结果 |
|---|---|
| 加速度 | `available=1 active=1`，5 秒内 31～35 个有效样本 |
| 陀螺仪 | `available=1 active=1`，5 秒内 32～36 个有效样本 |
| `deviceMotion` | `available=1 active=1`，5 秒内 0 个样本 |
| gravity、userAcceleration、attitude | 全为零 |

设备静止时加速度约为 `(-0.87, -0.01, -0.49) g`，陀螺仪约为 `(0, 0, 0) rad/s`；原始样本没有时间倒退或非有限值。`motion9` 在 input26 注册 accel/gyro 后重启 `locationd`，再启动应用，`deviceMotion` 仍为零。应用第一次使用默认参考系，第二次使用 `CMAttitudeReferenceFrameXArbitraryZVertical` 和 10 ms 更新间隔，结果相同。

## 2. CoreMotion 调用链

`CMMotionManager` 的 deviceMotion 入口位于 CoreMotion `0x19c81d96c`。该函数先读取对象 `+0x128` 的 mode；mode 为 0 时走到 `0x19c81dc50`，记录 `CMDeviceMotion not active or unknown, mode, %u`，然后返回。`deviceMotionAvailable` 和 `deviceMotionActive` 只表示客户端侧能力与启动标志，不能替代该 mode。

`locationd` 的 `CLDeviceMotionControl::configure()` 在 `0x10075791c` 调用 `0x100757c8c`。该 helper 通过对象 `+0x18` 取得驱动接口，再进入 `0x101141970` 的 `CLSPUHIDDriverInterface` 发送路径。接口对象为空时，`CLSPUHIDDriverInterface` 会记录：

```text
[CLSPUHIDDriverInterface] hidDriverInterface NULL, unable to send command
```

这条路径说明 deviceMotion 使用 SPU HID driver 接口，而不是直接消费 accel/gyro 的虚拟 HID 服务。`locationd` 还会记录 `[CLSPUHIDDriverInterface] Service doesn't exist` 或 `IoHidDevice is not ready`，具体取决于服务发现和设备打开的阶段。

## 3. 当前缺口

| 契约 | 当前状态 | 影响 |
|---|---|---|
| `AppleSPUHIDDevice` 服务 | 没有 K90 用户态或内核实例 | `IOServiceGetMatchingService` 不能建立驱动对象 |
| `Transport=SPU`、`HIDServiceSupport=true` | input26 虚拟服务使用 SPI，未发布 SPU 属性 | 事件系统匹配与 CoreMotion 驱动接口路径不成立 |
| registry ID、两级父节点 | 虚拟服务没有对应的 IORegistry 树 | `CLSPUHIDDriverInterface` 无法取得 plugin 和接口 |
| 驱动命令发送/回复 | 没有实现 | `configure()` 不能完成 SPU 配置 |
| mode 非零 | 未观察到 | `CMDeviceMotion` 不派发融合样本 |

继续创建 `0x20/0x8a` 虚拟服务不会提供上述 provider。`motion2` 的 AOP 报错和 SpringBoard 重启链已经说明，只注册方向服务会把 CoreMotion 带入缺少接口的路径；这条路径不能作为修复方案。

## 4. 可选实现路径

### 路径 A：原始 IMU 保持交付

保留 accel/gyro、`ReportInterval`、`Shake` 和公开 `CMMotionManager` 单路回调。`deviceMotion`、姿态融合和自动旋转保持未完成状态，应用可通过三轴原始数据自行计算简单方向。该路径改动最少，已经有三轮真机证据，适合先形成可回退的传感器里程碑。

### 路径 B：补齐 SPU provider

在核心里提供满足 `AppleSPUHIDDevice` 契约的 IOService，至少需要注册 registry ID、两级父节点、HID plugin、`Transport=SPU` 和命令收发。然后让 `CLSPUHIDDriverInterface` 的 `openHIDDriverInterface` 通过插件接口建立 `+0x178/+0x180`，再由 `CLDeviceMotionControl::configure()` 进入 mode 非零状态。

这条路径不能由一个额外的 input26 虚拟服务完成。它需要新增内核设备类、服务生命周期、插件匹配和用户态驱动协议，且必须先在静态二进制中核对 23G90 的接口槽和属性族。当前没有足够的同版接口证据，不能直接进入编码。

### 路径 C：改系统融合策略

尝试让 `locationd` 走普通 IMU 融合或绕过 SPU 接口。现有静态代码没有显示可用的公开开关；修改系统二进制或注入 `locationd` 也不符合当前仓库的传感器实现边界。该路径留在研究中，不作为首批交付。

## 5. 验收判据

原始 IMU 路径的验收保持在 `MotionCheck`：加速度和陀螺仪的 `available`、`active`、有效样本数、时间顺序和三轴值。融合路径另立验收：

1. `CMMotionManager` 的 `deviceMotion` mode 非零。
2. 5 秒内 gravity、userAcceleration、attitude 均有连续样本。
3. 静止时 gravity 模长接近 1，userAcceleration 接近零。
4. 已知转动下 attitude 连续，自动旋转只在应用支持方向和系统未锁定旋转时发生。
5. 关闭/重启 input26、locationd 和 SpringBoard 后没有 AOP 空接口重启链。

在这些条件满足前，P14 只能报告原始 accel/gyro 已完成，不能报告 deviceMotion、方向或自动旋转完成。
