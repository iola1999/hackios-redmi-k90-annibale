# 运动传感器 HID 接入与方向服务隔离（2026-12-21）

## 1. 本轮结果

内核仍使用已登记的 `12377-p14env2`，SHA-256 为 `57dcbffc8c5e9e23faf925fa0b73c8869468f75f1df84e7e19a9083606810beb`。用户态在本轮最终构建为 `cc50ada759fc6c57873715a9e6ec4acede587f88c8efecaff6ae601ddc2ff6e0`。真机连续执行 `motion3`、`motion4` 和 `motion5`，启动参数都保留 `sensors_accel_diag=1 sensors_gyro_diag=1`。

`motion3` 首次验证移除独立方向服务后的原始链路：accel 和 gyro 服务都被事件系统打开，两路样本持续到达，SpringBoard 与 backboardd 全程保持单 PID，未再出现 `AOP service doesn't exist`。`motion4` 和 `motion5` 继续验证属性写入与事件字段，健康检查仍为 `observed`，没有进程重启、内核 panic 或 GPU 停转记录。三轮的 `summary.py` 均报告 `panic=0`、`crashes=0`。

`motion5` 的首条派发日志为：

```text
input26: motion accel seq=2 xyz=8455,95,4926 sent=1
input26: motion gyro seq=2 xyz=59,-212,138 sent=1
```

`motion6` 和 `motion7` 安装了公开 API 测试应用 `MotionCheck`。应用界面显示加速度 `available=1 active=1 samples=33 invalid=0 outOfOrder=0`，陀螺仪 `available=1 active=1 samples=32 invalid=0 outOfOrder=0`，首样本读取为：

```text
Accelerometer (g): -0.8685 -0.0121 -0.4911
Gyroscope (rad/s): -0.0000 -0.0000 0.0000
```

同一应用增加 `startDeviceMotionUpdatesUsingReferenceFrame:CMAttitudeReferenceFrameXArbitraryZVertical` 后，界面显示 `Device motion available=1 active=1 samples=0`，gravity、userAcceleration 和 attitude 均未收到样本。该结果将原始 accel/gyro 消费与 `CMDeviceMotion` 融合消费分开：前者已经打通，后者仍受融合服务和配置链路限制。

对应界面记录在 `docs/progress/evidence/k90auto/kernel-12377-p14env2-motion6/run/shot-00663.raw` 和 `kernel-12377-p14env2-motion7/run/shot-00552.raw`；前者是原始 accel/gyro 页面，后者包含 deviceMotion 的零样本状态。

静态复核 CoreMotion 的 `CMMotionManager` deviceMotion 入口 `0x19c81d96c`：该函数读取 `[CMMotionManager+0x128]` 的 mode，mode 为 0 时走 `0x19c81dc50`，记录 `CMDeviceMotion not active or unknown, mode, %u` 并返回。`deviceMotionAvailable` 和 `deviceMotionActive` 不能替代这个 mode，因此加速度/陀螺仪服务存在并不等于融合服务已经启动。

`motion8` 使用已经安装的 deviceMotion 版本重复一次，未重新安装应用，结果仍为加速度 31 个、陀螺仪 34 个有效样本，deviceMotion 0 个样本；`gravity`、`userAcceleration` 和 `attitude` 全为零。界面证据为 `docs/progress/evidence/k90auto/kernel-12377-p14env2-motion8/run/shot-00570.raw`。这次结果排除了应用版本、安装顺序和启动参考系切换造成的假失败。

`motion9` 先确认 input26 已注册 accel/gyro 服务，再重启 `locationd`，随后打开同一个应用。重启后的应用仍显示加速度 35 个、陀螺仪 36 个有效样本，deviceMotion 0 个样本，说明融合服务不是单纯在 input26 注册前完成初始化后不重试。界面证据为 `docs/progress/evidence/k90auto/kernel-12377-p14env2-motion9/run/shot-00819.raw`。

`motion10` 在用户态增加 accel/gyro 的 `copyEvent` 缓存后做短回归。accel `seq=1` 为 `9503,115,5419`，gyro `seq=1` 为 `43,-230,162`，两路均 `sent=1`；SpringBoard/backboardd 保持单 PID。`copyEvent` 没有改变主动派发路径。

## 2. 失败轮与隔离

`motion2` 在首条加速度样本后约 300 ms 进入 backboardd 与 SpringBoard 重启链。失败轮的顺序如下：

1. `update_orientation` 在首条加速度后动态创建第三个运动服务，page/usage 为 `0x20/0x8a`。
2. CoreMotion 日志出现 `[Orientation] AOP service doesn't exist`。
3. 随后出现新的服务打开记录，SpringBoard 退出，backboardd 与后续 SpringBoard PID 持续递增。
4. `input26` 在每次 HID reset 后退出，launchd 重启进程，形成重复注册和 ALS 重试。

`motion3` 只移除 `0x20/0x8a` 动态方向服务，保留 accel、gyro、触摸、按键和接近路径，重启链消失。因此本轮的首要变量是独立方向服务，原始加速度和陀螺仪注册本身没有复现该故障。

## 3. 23G90 方向契约

23G90 的 `locationd` 常规代码段没有找到 `0x20/0x8a` 立即数匹配点。CoreMotion 的 `CLOrientationNotifier` 通过 `onAccelerometerData` 和 `onGyroData` 进入姿态路径。`locationd` 的 `CLIoHidInterface::Device::updateServiceRef` 在 `0x19c627438` 附近关闭旧接口，在 `0x19c64dd20` 的 `openHidDriverInterface` 中查询 registry 对象。对象不存在时，`0x19c64e21c` 记录 `AOP service doesn't exist`，并在 `0x19c64ded4` 返回，跳过 `0x19c64ebb4` 的接口赋值。

服务变化回调 `0x19c919fa8` 可直接进入配置发送路径。该路径在 `0x19c64ef5c` 取对象 `+0x180`，在 `0x19c64ef60` 没有空指针检查就读 `[x0]`，再从接口槽 `+0xa0` 取配置发送入口。方向虚拟服务到达时，接口尚未建立，这条路径与 `motion2` 的画面和日志时序一致。日志没有提供崩溃 PC、信号或异常栈，空指针仍是高可信推断，尚未由异常栈直接证明。

`locationd` 的软件解算分支可以在 bit 7 清零时使用加速度服务，按需要再查 gyro。当前实现保留这两条原始服务，不发布独立方向服务。后续若要走方向服务，必须先提供可用的 IOService provider、两级父节点和驱动接口，并用 `Transport`、registry ID、插件和同步查询逐项验证；仅注册虚拟 `0x20/0x8a` 服务不足以通过该控制契约。

## 4. CoreMotion 属性请求

`motion4` 和 `motion5` 记录到 CoreMotion 对运动服务实际写入的键值：

| 属性 | 类型 | 观测值或作用 |
|---|---|---|
| `PreserveTimestamp` | CFBoolean | 打开和配置阶段重复写入 |
| `LogLevel` | CFNumber | 服务日志级别 |
| `MotionEventRestricted` | CFBoolean | 事件限制 |
| `DeviceOpenedByEventSystem` | CFBoolean | 真实打开事件，input26 用它完成等待 |
| `Shake` | CFDictionary | 加速度阈值配置 |
| `BatchInterval` | CFNumber | 批量间隔 |
| `GyroProperties` | CFDictionary | 陀螺仪配置 |
| `ReportInterval` | CFNumber，单位微秒 | accel 请求 `20000`；gyro 先请求 `1000000`，随后 `5000`，配置切换时出现 `0` |
| `GyroExtLevelTriggerSync` | CFNumber | 陀螺仪外部触发同步 |

`input26` 已按 `ReportInterval` 实现按微秒节流，显式 0 停止主动派发。日志仍出现 `CLIoHidInterface: Could not set all properties after too many retries`，发生在 `Shake` 写入后的配置阶段。这个重试没有阻止服务打开、属性回读和首条事件派发成功，是否影响 CoreMotion 高层融合仍待验证。不能仅凭该日志判断方向已可用。

## 5. 当前实现边界

- `input26_service.c` 创建 accel `0xff00/3`、gyro `0xff00/9` 和 mag `0xff00/0x0a` 三个运动服务，不再创建 `0x20/0x8a` 服务。
- 磁力计事件使用 type 21，XYZ 以 `received_at` 为时间，服务在 `input26_mag.c` 中实现。默认启动，显式 `sensors_mag_diag=0` 可关闭；SSC 默认速率是 10 Hz。
- 磁力计的 `ReportInterval` 已接入：CoreMotion 请求 `100000` 后按 100 ms 派发，请求 0 停止主动派发，`copyEvent` 仍可取最近样本。
- 加速度事件使用 type 13，`0xd0000…2` 写 g，`0xd0003=0`；代码按原始 SSC 轴的负方向换算，待六面静置确认符号。
- 陀螺仪事件使用 type 20，`0x140000…2` 写 rad/s，时间使用内核 AP 接收时刻。
- `ReportInterval` 和 `Shake` 由 HID 回调保存；`DeviceOpenedByEventSystem` 只作为服务打开信号。
- accel、gyro、mag 都有 `copyEvent` 缓存。独立方向事件仍未实现，融合姿态和自动旋转仍未验收。
- 本轮不发布独立方向服务，避免重新进入 `AOP service doesn't exist` 的失败链。

## 6. 宿主与构建验证

以下检查在本轮通过：

```sh
python3 tools/tests/test-input26-environment.py
python3 tools/tests/test-input26-hid-queue.py
python3 tools/tests/test-input26-motion.py
python3 tools/tests/test-input26-als-fields.py
python3 tools/tests/test-input26-proximity.py
bash userland/build.sh
```

构建日志为 `hackios-xnu-userland/out/p14-motion5-userland.log`。`input26-service` 的编译目标、arm64e 架构和权限签名沿用现有构建链。

## 7. 下一轮验收

1. 保持 `motion5` 的两路原始服务，先确认 `CMMotionManager` 的 accelerometer、gyro 回调能收到数据，再检查 `deviceMotion` 的 `gravity`、`userAcceleration` 和 `attitude`。
2. 用六面静置和正负 90° 转动确认三轴符号、单位和时间戳；这项需要人工摆放设备。
3. 单独观察 `Shake` 配置后的重试，先确认它是否影响 CoreMotion 客户端；不要在未定位前重新打开方向服务。
4. 方向服务另立实验，先证明 IOService provider、`Transport=SPU`、插件和 `+0x180` 接口可用，再测试 `locationd` 的实际分支。

本批连续三轮已达到上限，下一批更换变量前先复盘本轮属性日志和用户态回调。

## 8. 应用层验证记录

验证应用源码为 `out/p14-public-motion.C98avEGp/MotionCheck.m`，使用 iPhoneOS 27.3 SDK 编译 arm64e，生成 `MotionCheck.app` 后由 `tools/k90auto/install-ipa.py` 通过 TrollStore 安装到正在运行的轮次。应用只使用公开的 `CMMotionManager`，不依赖 input26 私有接口：

- `accelerometerUpdateInterval=0.1`，`gyroUpdateInterval=0.1`，运行 5 秒后打印有效样本数、首末时间和最后一组三轴读数。
- 第二轮增加 `deviceMotionUpdateInterval=0.01`，使用 `CMAttitudeReferenceFrameXArbitraryZVertical`，同时打印 gravity、userAcceleration 和 attitude。
- 应用输出保存为系统日志，界面截图保留在对应轮次的 `run/shot-*.raw`。`motion6` 的首轮截图显示 accel/gyro 成功；`motion7` 的截图显示 deviceMotion 仍为零样本。

本轮应用侧观测值：

```text
Accelerometer (g) available=1 active=1
samples=33 invalid=0 outOfOrder=0
xyz=-0.8685 -0.0121 -0.4911

Gyroscope (rad/s) available=1 active=1
samples=32 invalid=0 outOfOrder=0
xyz=-0.0000 -0.0000 0.0000

Device motion available=1 active=1
samples=0
```

应用层没有出现 `CMErrorMotionActivityNotAuthorized`、`CMErrorDeviceRequiresMovement` 或其他 `NSError`；界面 `error=none`。因此零样本不能归因于应用处理函数的空指针或输入格式错误。下一步需要从 `CLDeviceMotion` 的模式和 provider 选择入手，而不是继续增加 `CMMotionManager` 的调用次数。

## 9. 下一步排障顺序

1. 在 `locationd` 的 `CLDeviceMotionControl::configure()` 处记录返回值、`enableAlwaysOn`、`useGyroController` 和 provider 类型；配置失败的返回点比应用侧 `CMMotionManager` 的日志更靠近根因。
2. 检查 `CLDeviceMotion` 是否只接受 `CLDeviceMotionLiteService` 或 AOP 提供的融合数据；若它绕过 accel/gyro 虚拟服务，单独补 HID 服务不会改变 mode 0。
3. 只有第 2 项确认需要虚拟方向/融合 provider 时，再按 §5.5 的 registry、两级父节点和 `+0x180` 接口要求验证，不在当前链路上重复注册 `0x20/0x8a`。
4. 方向服务重新启用前，先让 `CMMotionManager` 的 `deviceMotion` 在静止和已知转动下产生连续样本；没有这一步，自动旋转和姿态验收都不能成立。
5. 每轮记录 `deviceMotion` 的 mode、provider、首样本时间和 `NSError`，不要只记录 `available` 与 `active`；这两个布尔值已经把本次问题掩盖成“服务已启动”。
6. 应用侧结果和串口日志使用同一轮时间戳对齐，避免把安装后的主屏截图误判成应用启动失败。
7. 融合 mode 仍为零时，自动旋转、姿态和航向都保持未完成状态，不能由 accel/gyro 单路回调替代验收。

## 10. 轮次矩阵

| 轮次 | 变量 | accel/gyro 结果 | deviceMotion | 健康状态 |
|---|---|---|---|---|
| `motion2` | 动态方向服务 | 首样本后 SpringBoard 退出 | 未验证 | ❌ 重启链，已收尾 |
| `motion3` | 移除方向服务 | 服务打开，首样本派发 | 未验证 | ✅ 单 PID |
| `motion4` | 增加属性日志 | 服务打开，`ReportInterval` 到达 | 未验证 | ✅ 单 PID |
| `motion5` | 全属性日志 | accel/gyro 首样本 `sent=1` | 未验证 | ✅ 单 PID |
| `motion6` | 安装公开 API 应用 | `CMMotionManager` 33/32 样本 | `samples=0` | ✅ 应用仍在前台 |
| `motion7` | deviceMotion 参考系 | 33/32 样本 | `samples=0` | ✅ 单 PID |
| `motion8` | 重复 deviceMotion | 31/34 样本 | `samples=0` | ✅ 单 PID |
| `motion9` | 服务后重启 locationd | 35/36 样本 | `samples=0` | ✅ 单 PID |
| `p14mag5` | 磁力计诊断与最小化 profile | SSC mag 8 个首样本，用户态派发 1 个 | 未验证 | ⚠️ 1125×2436 画布，Wi‑Fi 未就绪 |
| `p14mag7` | 显式补回显示参数 | mag 300 个，`CMMagnetometerData` 32 个 | `samples=0` | ✅ 灵动岛恢复，Wi‑Fi 仍待查 |
| `p14mag8` | 应用 `92` 补丁后的稳定启动 | 只开 mag，`CMMagnetometerData` 32 个 | `samples=0` | ✅ 默认画布、Wi‑Fi 与灵动岛恢复 |
| `p14mag9` | 无传感器参数，验证默认表 | accel 31、gyro 31、mag 24 个公开样本 | `samples=0` | ✅ `en0` IPv4、默认路由与灵动岛通过 |

## 11. deviceMotion 与 SPU provider 结果

最终工作版本为内核 `12377-p14spu36`、轮次 `kernel-12377-p14spu36-p14spu50`。内核 `AnnibaleSPU.cpp` 提供 `AppleSPUHIDDevice`、`AppleSPUHIDDriver`、`AppleSPUHIDService` 和 `AppleSPUHIDDeviceUserClient`；input26 发布 `0xff0c/5` 虚拟服务，并把 accel、gyro 的最新样本送入 `input26_motion_fusion.c`。

CoreMotion 的 `CLSensorFusionServiceSPU::populateDeviceMotion` 接收 52 字节 type-3 vendor 报文：

- `status=0x0100`、`clientID` 连续递增，四元数按 `x,y,z,w` 排列。
- `rotationRate` 位于 `0x1c`，单位 rad/s；`userAcceleration` 位于 `0x28`，单位 g。
- 事件时间使用样本 `received_at`，事件字段 4 标记为内建。

最终轮公开 API 读数如下：

| 项目 | 读数 |
|---|---|
| mode | `0x128/3/3`，`noSim=1/1` |
| handler | 10 秒 63 个有效样本 |
| pull | 10 个有效快照，`stamp=115.537` |
| gravity | `-0.8520 -0.0081 -0.5235` |
| userAcceleration | `0.0030 -0.0002 0.0017` |
| attitude | `-1.0198 0.0081 0.0028` |
| quaternion | `0.0042 -0.4881 -0.0007 0.8728` |
| Safari | 未锁定方向时按横屏渲染 |

测试应用没有写入 `fDeviceMotionMode`；CoreMotion 日志出现连续的 `variant,3,mode,1,status,0x100`。FastPath selector 2 没有出现，样本通过虚拟 HID 事件回调进入 CoreMotion。详细接口、报文偏移和融合参数见 [deviceMotion SPU provider 设计](../plan/2026-12-21-p14-device-motion-provider-design.md)，静态调用链见 [SPU 接口分析](../analysis/2026-12-21-p14-device-motion-spu.md)。

## 12. 磁力计、默认参数与最终回归（2026-12-21）

### 12.1 磁力计链路

`annibale_sensors_mag_xyz()`、`ANNIBALE_SENSORS_GET_MAG_V1/V2`、SSC `mag` SUID、10 Hz 流配置和 type 21 HID 服务已经接通。`p14mag5` 的 SSC 日志出现 `mag #1` 到 `mag #8`，状态为 3；`p14mag7` 和 `p14mag8` 的用户态首样本为：

```text
input26: motion mag seq=1 xyz=259481,5558,-304913 sent=1
input26: magnetometer report interval us=100000
```

`MotionCheck` 使用公开 `CMMagnetometerData`，5 秒收到 24 到 32 个有效样本，时间戳递增，`invalid=0`、`outOfOrder=0`。这说明 `0xff00/0x0a` 与 type 21 已被 CoreMotion 接受。当前读数是原始磁场，`mag_cal` 的独立校准与航向仍待验证；该字段不能直接当作已校准真北结果。

测试应用已改为持续刷新版本：三路传感器按 10 Hz 订阅，界面每秒更新一次，进入后台时停止；`p14mag9` 的截图 `kernel-12377-p14mag3-p14mag9/run/default-home.png` 记录到 `elapsed=103.0 s`、加速度 647 个、陀螺仪 672 个、磁力计 551 个样本。`deviceMotion` 仍为零，自动旋转没有恢复。

### 12.2 默认参数与显示回归

`p14mag5` 使用 minimal profile 时没有显示参数，内核按旧画布初始化，出现状态栏安全区缺失和灵动岛不显示。`p14mag7` 显式补回 `fbwidth=1206 fbheight=2622 fbpitch=460 fb_flip=2` 后恢复。根因是当前增量源码树没有应用 `xnu26/patches/92-pexpert%gen%bootargs.c.patch`，`boot_defaults=1` 没有进入内核默认值解析；该补丁加入源码并重建后，`p14mag8` 不再需要这些显示参数。

最终的 `p14mag9` 载荷命令行只有 307 字节，没有传感器、显示或 Wi‑Fi 开关。内核日志确认：

```text
MiniIOMobileFramebuffer: display 1206x2622 on a panel of 1156x2510
MiniIOMobileFramebuffer: resting island black on the panel at 397,40, 362x106
sensors-ssc: mag stream config: 10 Hz
```

`wifi-ready.py` 在 `p14mag9` 报告 `en0` 有 IPv4 和默认路由。SpringBoard、backboardd 保持单 PID，`summary.py` 报告 `panic=0`、`crashes=0`。

### 12.3 默认值落点与仍需验收

`ANNIBALE_BOOT_DEFAULTS` 现在包含 `sensors_accel_diag=1 sensors_gyro_diag=1 sensors_mag_diag=1`，`input26` 的磁力计服务默认启动，显式 `sensors_mag_diag=0` 仍可关闭。默认参数通过内核解析，不再堆在每次载荷的命令行里。

仍需验收：

- 陀螺仪三轴符号和角速度尺度尚未用已知正负 90° 转动标定；当前设备运动样本约 5～6 Hz，动态 SSC 速率和功耗预算尚未接入。
- 磁力计轴向、硬铁偏置、`mag_cal` 与 `CLHeading` 尚未用可控磁场源校准。
- 计步、抬手、后置光感和频闪仍只有静态契约，没有接入公开 API 或完成真机行为验收。
- 接近的主动通话模式、真实遮挡和停流恢复仍待人工操作。
