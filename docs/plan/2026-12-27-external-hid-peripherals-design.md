# K90 外接 HID 外设（键盘／鼠标／手柄／手写笔）契约设计（2026-12-27）

适用于 REDMI K90（annibale、SM8750）、XNU 12377.121.6 与 iOS 26.6.2（23G90）。本文为 [iDroid 参考对照 §3.6](../analysis/2026-12-27-idroid-reference-review.md#36-外设-hid-契约前瞻s8p5) 的前置契约设计与宿主验证记录，对接后续 [S8 原生 USB](2026-12-20-native-usb-design.md) 主机模式与 [P5 蓝牙](2026-12-20-bluetooth-design.md) HID 外设扩展。

> 状态：`✅ 通过/已完成` Phase 0（23G90 契约与共享 ABI）、Phase 1（`/dev/annibale-ext-hid` 与 `input26_ext_hid.c`）、Phase 2A（内核 `MiniIOHIDResource.cpp`、无堆 HID 1.11 解析器 `annibale_hid_parser.h`、`exthidtool` 及 K90 端到端通过）与 Phase 2B 虚拟手柄属性／`gamecontrollerd` 发现验证；`🔍 未验证/待确认` UIKit 应用内 `GCController.controllers()` 枚举、Phase 2B 反向反馈 XPC 与 S8 USB HID 接入。

## 1. 架构目标与边界

HackiOS 当前的 `/dev/annibale-touch`（`annibale_input.h`）仅承载内建触摸屏与机身实体按键。引入 USB 主机外设与蓝牙外设时，键盘、鼠标、游戏手柄和手写笔需要各自独立的热插拔生命周期、事件队列隔离、拥塞合并及反向输出通路。

- **单一生命周期语义**：内核侧 USB HID 或蓝牙 HID 驱动与用户态 `input26_service` 共用同一份独立头文件（`bsd/sys/annibale_ext_hid.h` 与用户态镜像），避免传输层与 `IOHIDVirtualServiceClient` 各自维护一套状态机。
- **零侵入现有启动链路**：`/dev/annibale-ext-hid` 与 `input26_ext_hid.c` 在无外接外设时完全阻塞等待（零定时器、零轮询、零硬件 MMIO），不改动现行 `input26_service.c` 的触摸、按键与传感器服务注册顺序及 SPU Registry ID 预测，保证现有桌面与睡眠回归零波动。
- **严禁表象绕过**：所有外设按苹果原生 `IOHIDEventService` 属性与 `IOHIDEvent` 结构投递，不将鼠标或手柄伪装成触屏触摸，不采用方法交换修改系统框架状态。

## 2. 23G90 原生 HID 与 GameControllerIO 实测契约

以下符号与布局由本地 23G90 dyld 共享缓存经 `hackios-xnu-kernel/tools/dsc/dsc.py` 复核确认，地址为共享缓存未滑移地址。

| 组件与符号 | 23G90 地址 | 实测结论 |
| --- | --- | --- |
| `IOKit` `_IOHIDEventCreateButtonEvent` | `0x197f07a50` | 事件类型 `2`，数据体长度 `0x20` 字节，作为相对指针事件的子事件携带按键变化 |
| `IOKit` `_IOHIDEventCreateKeyboardEvent` | `0x197f079e0` | 事件类型 `3`，数据体长度 `0x20` 字节，覆盖标准键（页 `0x07`）、消费键（页 `0x0c`）与 Globe 键（页 `0xff00`） |
| `IOKit` `_IOHIDEventCreateScrollEvent` | `0x197f46378` | 事件类型 `6`，用于鼠标垂直与水平滚轮 |
| `IOKit` `_IOHIDEventCreateDigitizerStylusEvent` | `0x197f07fc4` | 委托 `IOHIDEventCreateDigitizerEvent`（`0x197eb5098`），事件类型 `11`，支持悬停、压感、倾角与橡皮擦 |
| `IOKit` `_IOHIDEventCreateRelativePointerEvent` | `0x197f07b48` | 事件类型 `17`（`0x11`），数据体长度 `0x30` 字节，偏移 `+0x10/+0x18` 存放 `double` 位移 |
| `IOKit` `_IOHIDEventCreateGameControllerEvent` | `0x197f087a0` | 事件类型 `35`（`0x23`），数据体长度 `0x70` 字节，按 16.16 定点存放十字键、四面键、双摇杆与双扳机 |
| `IOHIDKeyboardFilter` 属性字符串 | `0x2a89d0334` 等 | 消费 `HIDKeyboardSupportedModifiers`、`KeyboardUsageMap`、`KeyboardModifierMappingPairs` |
| `IOHIDPointerScrollFilter` 属性字符串 | `0x2a89dc4ef` 等 | 消费 `PointerAcceleration`、`PointerAccelerationType`、`PointerReportRate` |
| `GameControllerIO` 驱动 XPC | `0x2aad098b8`／`0x2aad09c10`／`0x2aad0b741` | 导出 `_GCDriverClientInterface` 与 `_GCDriverServerInterface`，连接 Mach 服务 `com.apple.GameController.gamecontrollerd.driver` |
| `GameController` `_GCGamepadEventHID` | `0x1d5fe17ea` | 解码类型 `35` 手柄事件及附带厂商扩展子事件（页 `0xff00`、用法 `0x3b` 体感、`0x43` 触控板／背键） |
| `IOKit` `_IOHIDUserDeviceCreateWithOptions` | `0x197f4b240` | 匹配 `IOHIDResource`（`IOHIDResourceDeviceUserClient`，type `0`），选择子 `0` 创建（`options` + 序列化属性字典）、`1` 终止、`2` 投递原始报告、`3` 回传报告结果、`4` 延迟启动（`options & 1`）、`5` 释放 OOB 缓冲 |
| `IOKit` `IOHIDUserDeviceQueueCallback` | `0x197f16550` | 从内存类型 `0`（`IOSharedDataQueue`）出队 24 字节头（`direction`/`type`/`(reportID<<8)\|oob`/`length`/`token`）加内联载荷，驱动 `bluetoothd`（`mobile` 用户，持 `com.apple.hid.manager.user-access-device` 权限）收发键盘 LED 与特征报告 |

结合 [HID 服务匹配规则只读分析](../analysis/2026-11-30-ro-hid-matching-rules.md)，`IOHIDServiceClientConformsTo` 与 `_IOHIDServiceConformsTo` 仅检查 `DeviceUsagePairs` 数组且无 `PrimaryUsage*` 回退。因此每类外接服务必须同步发布 `PrimaryUsagePage`/`PrimaryUsage` 与完整 `DeviceUsagePairs`，且显式设置 `Built-In = false` 与真实 `Transport`（`USB` 或 `Bluetooth`）。

## 3. 槽位预算、代次隔离与队列生命周期

`annibale_ext_hid.h` 将外设划分为 4 类共 22 个固定槽位，避免动态内存分配进入内核中断或轮询热路径。

| 外设类型 | 槽位上限 | 主 Usage Pair | 附加 Usage Pair | 关键服务属性 |
| --- | --- | --- | --- | --- |
| 键盘（`KEYBOARD`） | 8 | `{0x01, 0x06}` | `{0x0c, 0x01}`（具备媒体／功能键时） | `KeyboardEnabled`、`SupportsGlobeKey`、`HIDKeyboardSupportedModifiers` |
| 鼠标／指针（`POINTER`） | 8 | `{0x01, 0x02}` | 无 | `HIDPointerButtonCount`、`RelativePointer.Elements`、`Scroll.Elements` |
| 游戏手柄（`GAMEPAD`） | 4 | `{0x01, 0x05}` | `{0x0c, 0x01}`（Menu／Options／Home／Share） | `GameControllerCategory`、`BatteryLevel`、`JoyConControllerType` |
| 手写笔（`STYLUS`） | 2 | `{0x0d, 0x02}` | 无 | `DisplayIntegrated = false`（外接数位板／笔模式） |

每条槽位生命周期严格遵守四项不变量：

1. **单调 64 位代次隔离**：每次物理插入或槽位替换都会递增全局 64 位 `generation`。用户态服务打开确认（`DeviceOpenedByEventSystem`）以及所有反向输出（键盘 LED、手柄马达、玩家灯、RGB 灯条、体感开关）都必须携带 `generation`；代次不符的延迟写入一律拒绝，防止旧连接关闭或迟到反馈污染新接入设备。
2. **发现窗口前置缓冲**：设备上报 `OP_ATTACH` 后、`backboardd` 完成打开前到达的按键、点击、滚动或手柄输入先进入槽位 64 项环形队列，服务就绪后按严格单调时间戳顺序排空，不丢失首击或首帧。
3. **无损拥塞合并**：当槽位队列达到 75% 水位或满载时，连续同按键状态的纯相对指针移动与滚轮增量按饱和 32 位 16.16 定点累加合并，连续同按键状态的手柄纯摇杆采样覆盖最新值；按键沿、鼠标按键变化、系统键与拔线事件绝不合并或丢弃，保证拖拽总位移与最终抬起沿完整送达。
4. **拔线与替换零卡键**：外设拔出、传输断开或同槽位直接替换时，内核侧在发出旧代次 `OP_DETACH` 之前按序合成所有仍处于按下状态的释放事件：键盘释放全部页 `0x07` 位图按键及扩展页按键并发送 `0x07/0x66`（Keyboard Power）抬起让 iOS 恢复屏幕键盘；指针释放所有按下按键；手柄输出归零状态并释放消费键、清空马达状态；手写笔合成离屏抬起。

## 4. 反向输出与 GameControllerIO 反馈契约

反向输出统一经定长 32 字节 `struct annibale_ext_hid_output` 下发，经 `annibale_ext_hid_apply_output()` 校验代次、能力位和稳态去重后再交给 USB／蓝牙传输层。

- **键盘指示灯（`ANNIBALE_EXT_HID_OUT_KBD_LED`）**：仅在设备声明 `ANNIBALE_EXT_HID_CAP_KBD_LEDS` 时生效，位 0～2 对应 Num Lock、Caps Lock 与 Scroll Lock，状态未变化时跳过重复传输。
- **手柄震动与触觉（`ANNIBALE_EXT_HID_OUT_PAD_MOTOR`）**：23G90 `GameControllerIO` 对 Xbox／PlayStation 控制器以 `(intensity, 0)` 调用 `setHapticMotor:frequency:amplitude:`，对 Switch 线性马达以 `(sharpness, intensity)` 调用且 `amplitude == 0` 表示停止；`annibale_ext_hid_encode_motor_intensity()` 统一按 `gamepad_profile` 抽取有效强度。连续稳态强度去重，瞬态脉冲（`ANNIBALE_EXT_HID_OUT_FLAG_PULSE`）与全停指令（`channel = 0xff`）始终透传。
- **手柄灯条、玩家灯与体感门控**：`ANNIBALE_EXT_HID_OUT_PAD_RGB` 仅在具备 `ANNIBALE_EXT_HID_CAP_PAD_RGB_LIGHT` 时生效；`ANNIBALE_EXT_HID_OUT_PAD_MOTION_EN` 控制 `annibale_ext_hid_submit_gamepad_imu()` 闸门，关闭时直接丢弃未请求的 IMU 采样，同时在入口拦截 `INT32_MIN` 与超过 `±128` 物理极限的异常值。

## 5. 与 S8 USB 主机和 P5 蓝牙的分阶段对接

| 阶段 | 责任模块 | 交付与验收边界 |
| --- | --- | --- |
| Phase 0（已完成） | `bsd/sys/annibale_ext_hid.h`、`bsd/dev/annibale/annibale_ext_hid_state.h`、`userland/src/services/annibale_ext_hid_ios.h` 及双仓宿主单测 | 固定 192／64／32 字节 ABI、22 槽生命周期引擎、CoreFoundation 属性字典构造器、C11／C++17 ASan+UBSan 与 `iphoneos` 语法验证 |
| Phase 1（已通过 K90 真机验证） | `/dev/annibale-ext-hid` 字符设备（`annibale_ext_hid_dev.inc`）+ `input26-service` 外设事件转送线程（`input26_ext_hid.c`） | 根权限隔离、按时间有序多槽排空、仅限 `VIRTUAL` 的诊断注入、动态注册／更新／注销 `IOHIDVirtualServiceClient`、发现窗口缓冲与重启同步、23G90 原生事件构建及 `setOutputEvent`／`SensorsActive` 反向通道 |
| Phase 2A（已通过 K90 真机验证） | `iokit/Kernel/MiniIOHIDResource.cpp` + `bsd/dev/annibale/annibale_hid_parser.h` + `userland/src/apps/exthidtool.c` | 原生 `IOHIDResource` 桥接 23G90 `bluetoothd`（HOGP／经典蓝牙 HID）至 `/dev/annibale-ext-hid`，支持无堆无浮点 HID 1.11 报告描述符解析、四类外设输入解码、多 Report ID 隔离、键盘 LED 反向 `IOSharedDataQueue` 投递与 `exthidtool` 真机自检 |
| Phase 2B（进行中） | `GameController` 虚拟属性、反向反馈 XPC 插件与 S8 USB HID 传输接入 | 已落地 23G90 `GameControllerSupportedHIDDevice`、`ProductCategory`、`GameControllerPointer`/`Keyboard` 属性与 `exthidtool gamepad-smoke`（`c1b769c`/`44df1c2`/`0386a80`），K90 确认 `hid_svcs=1` 与 `gamecontrollerd` `_GCDefaultPhysicalDevice` 匹配；后续在 UIKit 应用或 `com.apple.GameController.gamecontrollerd.driver` XPC 通道完成 `GCController` 客户端交付、震动／灯条／体感反馈与 S8 USB HID 接入 |

## 6. 宿主验证矩阵

- **内核契约单测**：`python3 tools/run-host-tests.py test-annibale-ext-hid`，在 C11 与 C++17 下启用 AddressSanitizer 与 UndefinedBehaviorSanitizer，覆盖 4 类外设的发现缓冲、重复按下与孤立抬起过滤、同槽替换与代次隔离、2000 次指针拖拽拥塞合并与总位移守恒、手柄系统键拆分、Switch／Xbox 马达编码、IMU 异常值拦截与拔线释放，并执行 `iphoneos -arch arm64 -mkernel -Weverything -Werror` 编译校验。
- **内核字符设备单测**：`python3 tools/run-host-tests.py test-annibale-ext-hid-dev`，在 ASan+UBSan 下验证 `/dev/annibale-ext-hid` 多槽时间戳有序排空、`O_NONBLOCK`、根权限与 `VIRTUAL` 隔离、`GET_SLOT`/`MARK_OPENED`/`GET_STATS`/`SEND_OUTPUT`、`close()` 重置打开态、传输层批量拔出合成释放、反向回调在锁外执行，并执行真实 XNU 12377 `arm64` `annibale_input.c` 编译校验。
- **用户态属性与动态注册单测**：`python3 tools/run-host-tests.py test-annibale-ext-hid-ios test-input26-ext-hid test-exthidtool`，校验内核与用户态 `annibale_ext_hid.h` 逐字节一致，在 macOS CoreFoundation + ASan/UBSan 下核对 4 类外设属性、启动同步、创建期并发打开、发现窗口缓冲与排空、指针 8 参按键状态跟踪、手柄 19 字段与 IMU、手写笔、键盘 LED `setOutputEvent` 与 `SensorsActive` 反向通道及热拔出零泄漏，并执行 `iphoneos -arch arm64e -Wall -Wextra -Werror` 编译链接校验。
- **HID 解析与 `MiniIOHIDResource` 单测**：`python3 tools/run-host-tests.py test-annibale-hid-parser test-mini-iohid-resource`，在 C11 与 C++17 ASan+UBSan 下覆盖复合 Boot／NKRO 键盘（含 Consumer 键、Apple Fn/Globe、ErrorRollOver 防抖、多 Report ID 隔离与 LED 输出编码）、12 位五键双轴滚轮鼠标、Xbox／PS5 手柄、压感倾角手写笔、畸形描述符容错、延迟启动、槽位耗尽复用及 24 字节 `IOSharedDataQueue` 包头布局，并执行真实 XNU 12377 `arm64` `-Wshadow` 编译校验。

## 7. 真机验证记录（Wave 22～32）

- **Wave 22 K90 Phase 1（`/dev/annibale-ext-hid`）**：根权限 `SET_DEVICE VIRTUAL` 键盘接入槽 0（`gen=1`）、注入按键按下／抬起（`down_rc=0 up_rc=0`、`in=4 drop=0`）与拆除（`detach rc=0`、`post mask=0x0 in=6 drop=0`）全部通过，触控与侧键无干扰。
- **Wave 26B／32 K90 Phase 2A（`MiniIOHIDResource` + `exthidtool`）**：`/annibale/bin/exthidtool userdevice-smoke` 在 `38～39 ms` 内返回 `0`，输出 `PASS kbd_slot=0(batt=85,din=5) mouse_slot=0(btn=3,scr=1,din=4)`；内核确认两条真实 23G90 `IOHIDUserDeviceCreateWithOptions` 会话（延迟启动键盘 `0x05ac/0x0267` 与立即启动鼠标 `0x046d/0xb023`），退出后 `exthidtool status` 为 `attached_mask=0x0 events_in=10 events_out=11 coalesced=0 dropped=0`。
- **Wave 27 23G90 `bluetoothd` 契约复核**：实查 `/usr/sbin/bluetoothd` `IOHID*` 导入，确认所有已配对蓝牙键盘、鼠标与手写笔仅依赖已实现的 `IOHIDUserDevice*` 入口，无契约缺口；键盘 LED 反向 `IOSharedDataQueue` 通道亦已就绪。
- **Wave 27～31 Phase 2B 属性与工具补齐**：用户态 `c1b769c`、`44df1c2` 与 `0386a80` 为 `GAMEPAD` 虚拟服务补齐 `GameControllerSupportedHIDDevice`、`ProductCategory`、`Authenticated`、`GameControllerFormFitting`、`GameControllerType`、`SerialNumber`、`GameControllerPointer`（18 项）与 `Keyboard`（4 项），并为 `exthidtool` 嵌入 `__TEXT,__info_plist`（`CFBundleIdentifier=com.annibale.exthidtool`、`_GCBypassUIKit=true`）、entitlements 与被动 HID `BundleID` 属性。
- **Wave 30／32 K90 Phase 2B（`exthidtool gamepad-smoke`）**：确认 `MiniIOHIDResource` 接入 Xbox 手柄（`0x045e/0x0b13`，`prof=1 opened=1 det=1 din=3`）、`bid=com.annibale.exthidtool`、`hid_svcs=1` 与 `gamecontrollerd` 拉起并触发 `_GCDefaultPhysicalDevice` 匹配；无 UIKit 命令行读回 `gc_sess=-1`、`gc_count=0`（`_GCLegacyDeviceSession` 未在 headless CLI 激活），留待 UIKit 应用进程实测与 Phase 2B `gamecontrollerd.driver` 反馈接入跟进。
