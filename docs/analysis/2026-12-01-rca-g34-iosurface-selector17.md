# G34 MiniIOSurface 未实现 selector 17 根因排查（2026-12-01）

适用于 iOS 26.6.2（23G90）。第 2 至 5 节记载 12 月 1 日的原版接口分析，第 6 至 9 节记录 12 月 5 日的修复和实测。

## 1. 结论（已定因）

MiniIOSurface 已实现通知登记与注销。K90 上原版 IOSurface.framework 在使用计数归零时收到回调，父子 surface 各收到一次，注销后再次使用父 surface 未收到回调。RenderBox 在小组件页的池内回收延迟仍待实测。

## 2. 现象与已有记录

- 真机实测（s2b 轮 `run/cmd-1.log`）：`MiniIOSurface: selector 17 not implemented (scalars 0 in, 0 out; structure 24 in, 0 out)` 紧接 `IOSurfaceClientSetSurfaceNotify failed e00002c7`，形状与契约逐字段一致。
- 注意同日志中 `MiniIOMobileFramebuffer: selector 17` 是 framebuffer 服务的另一 selector，与本题无关。

## 3. 根因与证据链（已确认）

内核契约（kernelcache 反编译，本轮补齐核心缺口）：

- 通知触发点：surface 两个 use count 类别（packed u64 两半区）合计递减到零的边沿，每次归零只发一轮；两级计数（每 client 在引用 +0x40、surface 总计在共享页 +0x18）。函数 `sub_FFFFFE0009ECC6A4`。
- 投递门控：登记全局唯一（管理对象 +0x198 链表），但只有仍持有该 surface 有效引用的 client 才会收到通知（按 client+0x108 表与 token 核对），`sub_FFFFFE0009EE5DC0`。
- payload 恰好 2 个 u64 = `[0, surface_id]`，第一个恒 0（唯一调用点硬编码），b3-6 文档的悬案关闭。
- 用户态边沿语义：increment 只在 0→1、decrement 只在 1→0 时 trap 进内核（IOConnectTrap 0/1），MiniIOSurface 继承同一边沿语义，实现时触发点放 `useCountCommon` 递减后两类别合计为零处。

12 月 1 日的内核实现：

- 枚举从 `kSurfaceMethodInit = 13` 直接跳 `kSurfaceMethodLog = 19`（`MiniIOSurface.cpp` 45～52 行），`externalMethod` 无 case 17/18，默认分支返回 kIOReturnUnsupported。

客户端影响链：

- RenderBox SurfacePool：构造时 notifier 为 NULL 则不设 dispatch queue，池正常工作；回收例程本就是时间驱动，且苹果在 `RenderBox.flat 0x196b74338` 显式写了 notifier 缺失时的降级（新建不满 1 秒的条目收集唤醒收紧到 0.1 秒）。该分支改变下次收集的时刻，实际驻留时长及内存变化需在池内测量。该例程还检查约 64 MiB 的字节阈值。
- ARKitCore：`ARBufferPopulationMonitor` 对 `IOSurfaceNotifierCreate` 返回值不做 NULL 检查（`0x1c53cb704`），传 NULL 必崩；受 ARKitUserDefaults 门控且本设备无 AR 场景，风险 latent。
- 共享缓存内直接导入 `_IOSurfaceNotifierCreate` 的只有 RenderBox 与 ARKitCore；RenderBox 直接上层 16 个镜像（SwiftUI、UIKitCore、WidgetRenderer 等）。

## 4. 推测

无

## 5. 已排除的原因

- b3-6 头号嫌疑 `sub_FFFFFE0009EC85D4` 经反编译排除（surface 分配路径）。
- 天气小组件 `noWeatherData` 与本题无因果（批 29 已归因 FairPlay -42184 外部边界结案）。

## 6. 使用计数与通知

selector 17 保存当前连接的回调端口、函数与 refcon，selector 18 按连接和 refcon 注销。客户端引用在一个类别的首次使用和最后一次释放时更新总计数。子 surface 持有父对象，同时更新父级计数。两个类别都归零时，内核向仍持有该 surface 有效引用的登记发送两个标量 `[0, surface_id]`。

每个登记在注册时分配一个节点。连接关闭时先移除自己的登记，再释放引用。每个归零的 surface 只占用对象内的一个链表指针，由表中一个槽位持有到投递完毕。表内最多有 16,383 个 surface，生成通知期间无需按收件人数分配临时节点。发送期间暂缓修改登记、使用计数和客户端引用，Mach 消息在 surface 锁外发送。接收队列已满时使用 IOKit 可丢弃发送。实现与宿主测试见 [MiniIOSurfaceNotifier.inc](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOSurfaceNotifier.inc) 和 [连接关闭回归](../../hackios-xnu-kernel/tools/tests/iosurface-notifier.cpp)。

## 7. 缺口与所需条件

RenderBox 的待验指标是同一个池内 surface 从空闲到回收的时间，以及同负载的池内存高水位。系统 surface 总数和 WidgetRenderer 的进程 RSS 均包含其他分配。ARKitCore 的 buffer monitor 还需要能运行该组件的场景。

## 8. 系统框架和小组件实测

12 月 5 日，改前 K90 的系统框架在登记时返回空对象，日志为 `IOSurfaceClientSetSurfaceNotify failed e00002c7`。改后在同一部设备上两项测试均成功。单 surface 嵌套使用期间未收到提前通知，最终归零收到一次，注销后的再次归零未收到通知。子 surface 使用期间，父子两者均报告在用，归零后各收到一次。相同的父子用例在原生 macOS 通过。[系统接口用例](../../hackios-xnu-kernel/tools/tests/iosurface-notifier-native.m)

两次在主屏右滑打开小组件页，再返回主屏。各轮的 WidgetRenderer_Default 进程从头到尾保持同一 PID。按手势后 0、3、7 秒采样，回到桌面后另采 15、30 秒。RSS 使用十进制 MB，系统 surface 内存按内核返回的 MiB 记。

| 采样点 | 改前 WidgetRenderer RSS | 改后 WidgetRenderer RSS | 改前系统 surface 数量／内存 | 改后系统 surface 数量／内存 |
|---|---:|---:|---:|---:|
| 主屏 7 秒 | 123.2 MB | 77.2 MB | 30／113 MiB | 30／69 MiB |
| 小组件页 3 秒 | 162.0 MB | 152.4 MB | 36／127 MiB | 35／84 MiB |
| 返回 30 秒 | 156.1 MB | 152.0 MB | 33／115 MiB | 25／66 MiB |

两轮的开机时长、初始工作集不同，采样间隔内的峰值未知。这组读数保留为场景回归，尚不能量化通知带来的内存节省。

## 9. 同一快照中的客户端返回值

s2b 的 `kernel-12377-s2b-s2b/run/cmd-1.log` 有一条内核 selector 17 未实现提示，客户端 `IOSurfaceClientSetSurfaceNotify failed e00002c7` 出现三次，其中一次带 `WidgetRenderer_Default` 的进程前缀。内核未知 selector 的日志对同一 selector 限一次，所以不能据此把请求次数定为一次。另外两行没有进程前缀。三次失败没有空闲 surface 的实际驻留时长，RenderBox 回收定时器的性能影响仍未量化。
