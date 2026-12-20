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

### 3.1 `openHIDDriverInterface` 的实际调用顺序

`locationd` 的 `CLSPUHIDDriverInterface::openHIDDriverInterface` 在 `0x101141290` 起依次执行：

1. `0x101141310` 读取 `CLSPUHIDDriverInterface` 的 `IOHIDServiceClient`，空对象走 `IoHidDevice is not ready`。
2. `0x10114132c` 调 `IOHIDServiceClientGetRegistryID`，要求返回一个 registry ID。
3. `0x10114134c` 调 `IORegistryEntryIDMatching`，以该 ID 构造匹配字典。
4. `0x101141358` 调 `IOServiceGetMatchingService`；没有 IOService 时走 `Service doesn't exist`。
5. `0x10114140c` 调 `IOCreatePlugInInterfaceForService`，使用固定的 plugin/interface UUID 取得 CFPlugInInterface。
6. 插件接口依次调用查询、打开和配置方法；任一返回错误都会记录 `Unable to set up query interface` 或 `Unable to open hid driver interface`。
7. 只有这些调用成功，`+0x180` 才会获得可发送命令的接口，`sendCommand` 才可能返回成功。

因此，虚拟 HID 服务必须同时具备可解析的 registry ID 和对应的 IOService 插件对象。单独设置 `DeviceUsagePage/DeviceUsage` 或增加 `0x20/0x8a` 事件服务不会生成这两个对象。

### 3.2 provider 实施清单

若选择路径 B，最小实现至少包含以下工作项：

| 工作项 | 需要确认的内容 |
|---|---|
| IOService 类 | 注册 `AppleSPUHIDDevice` 或等价类，保证 registry ID 可被 `IORegistryEntryIDMatching` 命中 |
| 父节点 | 建立两级可查找的父节点，确保插件能够取得设备与驱动对象 |
| 属性 | 发布 `HIDServiceSupport=true`、`Transport=SPU`、usage pair 和 built-in 属性 |
| 插件 | 实现 `IOCreatePlugInInterfaceForService` 所需的 plugin/interface UUID 查询与打开 |
| 命令接口 | 实现 `CLSPUHIDDriverInterface` 使用的查询、发送和回复槽 |
| 生命周期 | 覆盖服务启动、关闭、重建、睡眠和异常回收 |
| 时序 | 在 `CLDeviceMotionControl::configure()` 之前完成服务发布，或提供重试机制 |
| 验证 | 用 `CLDeviceMotionControl` 的 mode、`sendCommand` 返回值和 `CMMotionManager` 样本数逐层验收 |

这些工作项属于内核 IOService 与用户态插件契约，不应继续放在 `input26_service.c` 的 HID 事件回调里。

## 4. 上游可复用参考

DroidVM 的 `package/DroidVMMotionHid.inc` 提供了一个可直接对照的 `AppleSPUHIDDevice` 实现：

- 类继承 `IOHIDDevice`，属性包含 `HIDDefaultBehavior=true`、`Built-In=true`、`Transport=SPU`，并以 `IOCFPlugInTypes` 注册 `7ACF5332-1A35-4893-87CB-BA64E1887FAE` 和 `AppleSPU.kext/PlugIns/AppleSPULib.plugin`。
- 方向设备使用 `IOUserClientClass=AppleSPUHIDDeviceUserClient`，用户客户端处理 `Open`、`Close`、`SendCommand` 等 0～6 selector；`DroidVMSensorProcessor.cpp` 提供空实现的命令通道。
- 加速度、陀螺仪和方向分别使用 HID report descriptor；方向报告使用 `0x20/0x8a` 的 7 个方向位和 `0xff15/2` 时间子字段，和本项目的方向事件契约一致。
- 该实现依赖 IOHIDFamily kext 和 kernel collection 加载；DroidVM 的 `DroidVMInput.json` 明确声明 `com.apple.iokit.IOHIDFamily` 2.0.0。

K90 当前自编内核的 `xnu26/build-macos.sh` 跳过 `KEXT_CREATE_SYMBOL_SET`，构建约束写明不加载 kext；现有 input26 走用户态虚拟 HID，不提供 IOService provider。直接复制 DroidVM 代码不能解决当前问题，必须先补 kext 预链接/加载和 IOHIDFamily 依赖，或在现有内核树中引入等价 provider。该参考可作为下一阶段的实现蓝本，但不能绕过加载与签名边界。

## 5. 可选实现路径

### 路径 A：原始 IMU 保持交付

保留 accel/gyro、`ReportInterval`、`Shake` 和公开 `CMMotionManager` 单路回调。`deviceMotion`、姿态融合和自动旋转保持未完成状态，应用可通过三轴原始数据自行计算简单方向。该路径改动最少，已经有三轮真机证据，适合先形成可回退的传感器里程碑。

### 路径 B：补齐 SPU provider

在核心里提供满足 `AppleSPUHIDDevice` 契约的 IOService，至少需要注册 registry ID、两级父节点、HID plugin、`Transport=SPU` 和命令收发。然后让 `CLSPUHIDDriverInterface` 的 `openHIDDriverInterface` 通过插件接口建立 `+0x178/+0x180`，再由 `CLDeviceMotionControl::configure()` 进入 mode 非零状态。

这条路径不能由一个额外的 input26 虚拟服务完成。它需要新增内核设备类、服务生命周期、插件匹配和用户态驱动协议，且必须先在静态二进制中核对 23G90 的接口槽和属性族。当前没有足够的同版接口证据，不能直接进入编码。

### 路径 C：改系统融合策略

尝试让 `locationd` 走普通 IMU 融合或绕过 SPU 接口。现有静态代码没有显示可用的公开开关；修改系统二进制或注入 `locationd` 也不符合当前仓库的传感器实现边界。该路径留在研究中，不作为首批交付。

## 6. 验收判据

原始 IMU 路径的验收保持在 `MotionCheck`：加速度和陀螺仪的 `available`、`active`、有效样本数、时间顺序和三轴值。融合路径另立验收：

1. `CMMotionManager` 的 `deviceMotion` mode 非零。
2. 5 秒内 gravity、userAcceleration、attitude 均有连续样本。
3. 静止时 gravity 模长接近 1，userAcceleration 接近零。
4. 已知转动下 attitude 连续，自动旋转只在应用支持方向和系统未锁定旋转时发生。
5. 关闭/重启 input26、locationd 和 SpringBoard 后没有 AOP 空接口重启链。

在这些条件满足前，P14 只能报告原始 accel/gyro 已完成，不能报告 deviceMotion、方向或自动旋转完成。

## 7. 复现与证据

下面的命令只使用仓库内路径。前四条用于静态复核，后三条用于真机轮次记录。

```sh
# CoreMotion deviceMotion mode 和入口
python3 hackios-xnu-kernel/tools/dsc/dsc.py disasm 0x19c81d96c --count 180
python3 hackios-xnu-kernel/tools/dsc/dsc.py findstr CoreMotion 'CMDeviceMotion not active or unknown'

# locationd 的 SPU 驱动发送路径
otool -tvV hackios-xnu-userland/ios26/rootfs/usr/libexec/locationd | rg -F 'CLSPUHIDDriverInterface'
otool -tvV hackios-xnu-userland/ios26/rootfs/usr/libexec/locationd | rg -F 'openHIDDriverInterface'

# 应用侧结果
python3 tools/k90auto/shot-now.py docs/progress/evidence/k90auto/kernel-12377-p14env2-motion8
python3 tools/k90auto/ui-health.py docs/progress/evidence/k90auto/kernel-12377-p14env2-motion8/run/s*.log
python3 tools/k90auto/summary.py docs/progress/evidence/k90auto/kernel-12377-p14env2-motion8
```

原始截图分别为 `motion6/run/shot-00663.raw`、`motion7/run/shot-00552.raw`、`motion8/run/shot-00570.raw`、`motion9/run/shot-00819.raw` 和 `motion10/run/shot-*.raw`。应用输出中的 accel/gyro 样本数为 31～36，deviceMotion 始终为 0；健康检查的 SpringBoard/backboardd PID 保持单值。

本分析没有证明任何可用的 SPU provider 地址、UUID 替换方式或插件实现细节。不能根据日志中的报错直接改 `locationd` 二进制，也不能把虚拟方向服务重新注册到当前 input26。

下一步如果进入实现，先做一个只创建 IOService 和 registry ID 的空 provider，单独验证 `IOServiceGetMatchingService` 与 `IOCreatePlugInInterfaceForService` 的返回值，再接入真实数据。这样可以在没有运动样本时区分“服务不存在”和“插件接口不匹配”。

空 provider 通过后再补命令和回复；每层失败都保留原 provider 版本回退。
