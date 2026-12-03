# G34 MiniIOSurface 未实现 selector 17 根因排查（2026-12-01）

适用版本：内核 12377-sdp1 系，iOS 26.6.2（23G90）。本题静态证据链已逐项证实，不需真机定因。详细逐函数反编译记录见 `out/rca-2026-12-01/g34/notes.md`，本文只留结论与指针。

## 1. 结论（已定因）

MiniIOSurface 未实现 selector 17/18（IOSurfaceNotifierCreate/Release 的内核侧）是未实现功能，内核契约与客户端影响链已完整还原。已确认 RenderBox 在通知缺席时走定时回收分支。目前缺少回收延迟和实际内存开销的对照；另一个消费者 ARKitCore 受运行条件限制，尚未上机。

## 2. 现象与已有记录

- 真机实测（s2b 轮 `run/cmd-1.log`）：`MiniIOSurface: selector 17 not implemented (scalars 0 in, 0 out; structure 24 in, 0 out)` 紧接 `IOSurfaceClientSetSurfaceNotify failed e00002c7`，形状与契约逐字段一致。
- 注意同日志中 `MiniIOMobileFramebuffer: selector 17` 是 framebuffer 服务的另一 selector，与本题无关。

## 3. 根因与证据链（已确认）

内核契约（kernelcache 反编译，本轮补齐核心缺口）：

- 通知触发点：surface 两个 use count 类别（packed u64 两半区）合计递减到零的边沿，每次归零只发一轮；两级计数（每 client 在引用 +0x40、surface 总计在共享页 +0x18）。函数 `sub_FFFFFE0009ECC6A4`。
- 投递门控：登记全局唯一（管理对象 +0x198 链表），但只有仍持有该 surface 有效引用的 client 才会收到通知（按 client+0x108 表与 token 核对），`sub_FFFFFE0009EE5DC0`。
- payload 恰好 2 个 u64 = `[0, surface_id]`，第一个恒 0（唯一调用点硬编码），b3-6 文档的悬案关闭。
- 用户态边沿语义：increment 只在 0→1、decrement 只在 1→0 时 trap 进内核（IOConnectTrap 0/1），MiniIOSurface 继承同一边沿语义，实现时触发点放 `useCountCommon` 递减后两类别合计为零处。

项目现状：

- 枚举从 `kSurfaceMethodInit = 13` 直接跳 `kSurfaceMethodLog = 19`（`MiniIOSurface.cpp` 45～52 行），`externalMethod` 无 case 17/18，默认分支返回 kIOReturnUnsupported。

客户端影响链：

- RenderBox SurfacePool：构造时 notifier 为 NULL 则不设 dispatch queue，池正常工作；回收例程本就是时间驱动，且苹果在 `RenderBox.flat 0x196b74338` 显式写了 notifier 缺失时的降级（新建不满 1 秒的条目收集唤醒收紧到 0.1 秒）。影响：surface 存活更久、内存占用偏高、少量额外唤醒；池有约 64 MiB 字节上限兜底。
- ARKitCore：`ARBufferPopulationMonitor` 对 `IOSurfaceNotifierCreate` 返回值不做 NULL 检查（`0x1c53cb704`），传 NULL 必崩；受 ARKitUserDefaults 门控且本设备无 AR 场景，风险 latent。
- 共享缓存内直接导入 `_IOSurfaceNotifierCreate` 的只有 RenderBox 与 ARKitCore；RenderBox 直接上层 16 个镜像（SwiftUI、UIKitCore、WidgetRenderer 等）。

## 4. 推测

无

## 5. 已排除的原因

- b3-6 头号嫌疑 `sub_FFFFFE0009EC85D4` 经反编译排除（surface 分配路径）。
- 天气小组件 `noWeatherData` 与本题无因果（批 29 已归因 FairPlay -42184 外部边界结案）。

## 6. 修复方向

实现要点（供后续批次，非本题范围）：

- selector 17 登记、18 移除；异步输出必须恰好 2 个标量（IOKit 按个数切回调原型，3 个取不到 surface ID），不能照搬 MiniIOSurfaceSharedEvent 的 3 参数用法。
- 投递前按登记 client 是否仍持有该 surface 引用过滤。
- 验收不需专用轮次：除错误日志外，需观测持有引用客户端在使用计数归零时收到一次通知，并验证释放登记后不再投递。

## 7. 缺口与所需条件

### 关闭批次的合入条件（task-53 静态复核）

- 关闭连接会在一次 `gSurfaceLock` 持有期间移除全部引用，并为每次归零时符合条件的每个登记分配一个临时投递对象。批次节点数是各归零 surface 的合格登记数之和。旧宿主用例的 256 个登记、两份 surface 对应 512 个节点；这个数是单个用例的峰值。
- [MiniIOSurface 的全局表](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOSurface.cpp#L91)有 16,384 个槽，槽 0 保留。待发送项持有 surface，因此可用槽数只约束同批涉及的不同 surface 数。每连接的[引用数组](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOSurface.cpp#L1114)按需扩容；旧候选只检查同连接的重复 refcon，未设逐连接或全局登记配额。现有配额无法推出关闭批次的临时对象数或内存上限。
- task-53 将登记节点移到锁外分配；关闭期间的投递节点仍在锁内分配。XNU 12377.121.6 的 `IOMallocTypeImpl` 使用 `Z_WAITOK | Z_ZERO`，常规小对象路径还加 `Z_NOFAIL`，所以不能把返回空指针当作生产内存压力下的处理保证。若分配返回空，候选停止收集当前归零事件的剩余登记，已记录项保留，关闭仍继续处理后续引用。该分支不会回滚计数或重试遗漏的通知。Mach 队列满时的可丢弃发送只约束发送阶段，发生在这批节点分配之后。

暂缓合入。现有 23G90 复核未确定原版的登记配额、关闭时临时资源上限，以及内存不足时是否允许漏发。候选需要给出可验证的批次资源上限和分配失败行为，同时保留归零瞬间的收件范围、surface 引用持有和注销顺序。按 surface 提前解锁发送会允许其他连接在后续归零前改变 use count 或登记范围，不能直接采用。

真实 23G90 用户态的回调与关闭行为尚未验收。RenderBox 仍需以相同负载对比空闲 surface 的保留时间和内存高水位。

## 8. 轮次与产物

本轮纯静态反编译；详细逐函数反编译记录见 `out/rca-2026-12-01/g34/notes.md`，真机证据为 s2b 轮 `run/cmd-1.log` 两行原文。复核记录：

- s2b 轮 `run/cmd-1.log` 两行原文逐字核对（含 24 字节 structIn 形状与 e00002c7），一致。
- `MiniIOSurface.cpp` 45～52 行枚举跳号（13→19 无 17/18）逐字核对，一致。

## 9. 同一快照中的客户端返回值

s2b 的 `kernel-12377-s2b-s2b/run/cmd-1.log` 有一条内核 selector 17 未实现提示，客户端 `IOSurfaceClientSetSurfaceNotify failed e00002c7` 出现三次，其中一次带 `WidgetRenderer_Default` 的进程前缀。内核未知 selector 的日志对同一 selector 限一次，所以不能据此把请求次数定为一次。另外两行没有进程前缀。三次失败没有空闲 surface 的实际驻留时长，RenderBox 回收定时器的性能影响仍未量化。
