# P14 deviceMotion provider 详细设计（2026-12-21）

## 1. 目标与边界

本设计只处理 `CMMotionManager` 的 `CMDeviceMotion` 融合路径。适用范围为 REDMI K90 annibale、XNU 12377、iOS 26.6.2 23G90。原始 accel/gyro 虚拟 HID、`ReportInterval`、`Shake` 和 `copyEvent` 已由 input26 实现并通过真机验证；本文不重复修改这些路径。

当前已验证事实：

- `CMMotionManager` 加速度和陀螺仪都能收到样本，5 秒约 31～36 个，无非法时间或非有限值。
- `deviceMotionAvailable=1`、`deviceMotionActive=1`，但 `deviceMotion` 始终 `samples=0`。
- `motion8` 使用固定参考系和 10 ms 间隔仍为零；`motion9` 在 accel/gyro 注册后重启 `locationd` 仍为零。
- `locationd` 的 `CLSPUHIDDriverInterface::openHIDDriverInterface` 先取 HID service 的 registry ID，再走 `IORegistryEntryIDMatching`、`IOServiceGetMatchingService`、`IOCreatePlugInInterfaceForService`，最后通过插件接口打开 SPU driver。
- input26 的虚拟 HID service 没有对应 IOService、父节点或 plugin，因此无法满足这条调用链。

本设计的退出条件是：`CMDeviceMotion` mode 非零，5 秒内生成 gravity、userAcceleration 和 attitude；原始 accel/gyro 回归不退化；不能以修改 `locationd` 或重复注册 `0x20/0x8a` 虚拟服务代替 provider。

## 2. 方案选择

| 方案 | 描述 | 结论 |
|---|---|---|
| A. 保持原始 IMU | 只交付 accel/gyro，应用自行做简单姿态 | 可立即作为稳定基线；不满足 deviceMotion/自动旋转 |
| B. 自编 MLB kext | 构建 `AppleSPUHIDDevice` kext，放入 kernel collection，由 IOHIDFamily 匹配 | 与 DroidVM 参考最接近；需要先解决 kext 预链接、PAC、依赖和启动顺序 |
| C. 编入 XNU 镜像 | 将 provider 作为内核内建类，避免单独 kext 加载 | 需要 IOHIDDevice/IOHIDFamily 头文件和符号；当前源码树没有这些头，构建风险高 |
| D. 修改 locationd | 绕过 SPU 接口或注入融合逻辑 | 违反当前模块边界，缺少公开契约，不采用 |

推荐先完成 B 的静态和构建可行性验证，再决定是否进入 C。A 保持为可回退基线。

## 3. provider 契约

DroidVM 的 `package/DroidVMMotionHid.inc` 和 `package/DroidVMSensorProcessor.cpp` 提供了可对照的实现。K90 版本需要保持以下契约：

| 项目 | 取值或行为 |
|---|---|
| 类名 | `AppleSPUHIDDevice`，继承 `IOHIDDevice` |
| transport | `Transport=SPU` |
| 基础属性 | `HIDDefaultBehavior=true`、`Built-In=true` |
| plugin | `IOCFPlugInTypes[7ACF5332-1A35-4893-87CB-BA64E1887FAE] = AppleSPU.kext/PlugIns/AppleSPULib.plugin` |
| 方向用户客户端 | `IOUserClientClass=AppleSPUHIDDeviceUserClient`，处理 selector 0～6 |
| 加速度描述符 | HID sensor page，usage `0x20/0x73`，三个 signed 32-bit 字段 |
| 陀螺仪描述符 | HID sensor page，usage `0x20/0x76`，三个 signed 32-bit 字段 |
| 方向描述符 | `0x20/0x8a`，七个方向位和 `0xff15/2` 8 字节时间字段 |
| 输入报告 | 加速度/陀螺仪各 12 B；方向为方向位加 8 B 时间 |
| 报告节奏 | 10 ms 定时读取最新 SSC 样本，不重复发送相同 sequence |

方向报告的语义必须与现有设计一致：方向位使用 `0x64 + UIDeviceOrientation`，父事件 type 10，子事件 `0xff15/2` 携带递增时间。backboardd 和 SpringBoard 不能同时打开同一个用户客户端；provider 要按源进程和 QoS 处理 open/close。

## 4. 数据源与线程

provider 不直接访问 ADSP，也不从用户态 input26 读取。数据路径固定为：

```text
SSC -> annibale_sensors kernel ring -> provider report -> IOHIDEventDriver
     -> CoreMotion/locationd -> CMMotionManager/backboardd
```

内核需要向 provider 暴露最近 accel/gyro/方向快照和序号。第一版可以复用 `annibale_sensors` 的 V2 快照，但 provider 必须有自己的消费游标；不能把 input26 的 `copyEvent` 缓存当作内核时间源。provider 的 report 时间使用 `received_at` 或核对后的 SSC tick，不能使用 10 ms 定时器时刻冒充样本时间。

工作线程建议：

1. `IOWorkLoop` 拥有定时器和 report 发送，所有 `IOHIDDevice` 调用在 work loop 上执行。
2. 采样读取只拷贝固定大小快照，持锁时间不覆盖 `handleReport`。
3. 方向变化单独维护上一次发送值和递增子时间；同态重发按现有 backboardd 的 late-join 需求处理。
4. provider 停止时取消定时器、清空序号和方向状态；重新启动时先发首样本。

## 5. kext 集成与回退

当前 `xnu26/build-macos.sh` 明确跳过 `KEXT_CREATE_SYMBOL_SET`，并注明不加载 kext；因此不能把 DroidVM 源码复制到本仓后直接依赖运行时加载。实施顺序如下：

1. 先建立隔离的 23G90 ARM64E kext 构建记录，核对 `IOHIDFamily` 版本、导出的 `IOHIDDevice` 虚表槽、PAC discriminator 和 `AppleSPU.kext` 插件 UUID。
2. 用 DroidVM 的空 provider 版本验证 `IOServiceGetMatchingService` 和 `IOCreatePlugInInterfaceForService`，不接 SSC 数据。
3. 空 provider 成功后接入 accel/gyro 报告，最后再接方向报告和用户客户端。
4. 内核启动参数控制 provider 是否注册；默认保持关闭，实验载荷显式开启。
5. 失败时撤下 provider，保留原始 input26 accel/gyro 和 `CMMotionManager` 单路回调。

每一步都必须保留旧内核、旧 ramdisk 和旧 input26 的可回退产物。不能把 provider 与 input26 的 HID reset 逻辑混在同一提交中。

## 6. 验收矩阵

| 层级 | 判据 |
|---|---|
| IOService | `IOServiceGetMatchingService` 返回对象，`IOCreatePlugInInterfaceForService` 返回成功 |
| 插件 | `AppleSPULib` 的 query/open/sendCommand 成功，命令计数递增 |
| deviceMotion | mode 非零，5 秒 samples > 0 |
| gravity | 静止时模长约 1 g，翻面符号正确 |
| userAcceleration | 静止接近零，直线运动有非零响应 |
| attitude | 已知正负转动连续，无时间倒退 |
| 自动旋转 | 应用支持横屏且系统未锁定时转动界面；锁定后界面不转 |
| 回归 | 原始 accel/gyro、ALS、prox、触摸和 SpringBoard/backboardd PID 不退化 |

真机每轮只改变一个变量；先做空 provider，再做单一 accel 报告，再做 accel+gyro，最后做方向。发现整屏闪烁、GPU 停转或进程重启时立即退回 loader。

## 7. 风险

- IOHIDFamily 与 23G90 的 ARM64E 虚表/PAC 契约可能和 DroidVM 的 24A446 不同，必须逐槽核对。
- `AppleSPULib` 插件和 `AppleSPUHIDDeviceUserClient` 的 selector 可能与 K90 的 sandbox entitlement 不匹配；先只做只读 open，不发送真实配置。
- provider 定时器和 input26 轮询会竞争 SSC 读取；首版应只保留一个内核消费者，避免重复读取。
- 方向服务重新出现后可能回到 `AOP service doesn't exist` 路径；只有 provider 的 registry/plugin 和 `+0x180` 接口都通过后，才允许注册方向服务。

## 8. 当前决策

原始 accel/gyro 继续作为已完成能力保留；deviceMotion、融合姿态和自动旋转标记为未完成。DroidVM provider 仅作为下一阶段实现参考，不在本阶段直接复制进内核，也不重新开启独立方向虚拟服务。
