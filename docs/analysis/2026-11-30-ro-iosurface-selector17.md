# IOSurface selector 17 通知契约只读分析

适用版本：iOS 26.6.2（23G90）、iPhone18,3 共享缓存；项目内核源码按当前工作树。分析日期：2026-11-30。范围：IOSurface.framework selector 17／18、上层调用方、MiniIOSurface 现状与最小内核契约。地址除特别说明外均为共享缓存虚拟地址。

## 1. 核对

1. 主会话直接读 `MiniIOSurface.cpp` 30～70 行：selector 枚举从 `kSurfaceMethodInit = 13` 直接跳到 `kSurfaceMethodLog = 19`，没有 17 与 18。与 notes 一致。
2. 主会话直接读 `MiniIOSurfaceUserClient.inc`：无 `case 17`／`case 18`，存在 `selector %u not implemented` 默认分支；`MiniIOSurfaceSharedEvent.inc` 存在 `asyncWakePort` 保存与 `sendAsyncResult64` 发送路径。与 notes 一致。
3. 主会话在 `IOSurface.flat` 原始字节中核对：`IOSurfaceClientSetSurfaceNotify failed` 与 notifier 格式字符串均存在。与 notes 一致。
4. 主会话审阅时补做 IDA 复核：`_IOSurfaceClientSetSurfaceNotify` 的 selector、异步调用与 24 字节结构输入，转发 thunk `sub_1B229E0F8`，以及 RenderBox `sub_196B734DC` 按条目 +0x2c（`IOSurfaceGetID` 写入）匹配，均一致。ARKitCore 回调链未重新展开。

复核原文见 `out/ida/ro-2026-11-30/b2-4/review-main.md`。

## 2. 总结

selector 17 是 IOSurface 的 surface use count 归零通知登记接口，配套的 selector 18 是移除登记。IOSurface.framework 通过 `IOConnectCallAsyncMethod` 调用 selector 17：同步部分只有 24 字节结构输入，异步结果按两个 64 位标量返回，第二个标量是 IOSurface ID，第一个标量没有被现有客户端使用。

上层公开入口是私有 CF 类型 API `IOSurfaceNotifierCreate`／`IOSurfaceNotifierSetDispatchQueue`／`IOSurfaceNotifierInvalidate`。在 23G90 共享缓存中，直接导入这组 API 的框架只有 RenderBox 与 ARKitCore。天气小组件自身不直接导入 IOSurface，但它直接链接 SwiftUI，SwiftUI 直接链接 RenderBox，符合天气小组件经 UI 渲染栈间接触发的路径。

## 3. selector 17 参数表

| 项目 | 观察到的值 | 证据 |
|---|---|---|
| 调用方式 | `IOConnectCallAsyncMethod` | `_IOSurfaceClientSetSurfaceNotify`（`IOSurface.flat` 0x1b2297378）在 0x1b22973dc 将 W1 置为 0x11，0x1b22973f0 调用解码到 `_IOConnectCallAsyncMethod` 的 trampoline |
| wake port | 原始第 1 个参数 | 0x1b229738c 保存 x0，0x1b22973e0 放回 X2 |
| async reference | 3 个 u64：`[0, callback, refcon]` | 0x1b22973a8～0x1b22973e4 |
| 同步标量输入 | 0 个 | X5、W6 清零 |
| 同步结构输入 | 24 字节 | `inputStructCnt` 置为 0x18 |
| 结构输入 +0x00／+0x08／+0x10 | callback／refcon／0 | 0x1b22973ac～0x1b22973b0 |
| 同步输出 | 无 | 调用前输出区域全部清零 |
| 异步输出 | 2 个 u64，第 2 个是 surface ID | 见第 5 节 |

## 4. 调用链

`IOSurfaceNotifierCreate`（`IOSurface.flat` 0x1b229e008）创建 CFRuntime 对象，创建 `IONotificationPortRef`，取其中 Mach port 登记 selector 17。实际登记三元组是 `(wake_port, sub_1B229E0F8, notifier_object)`。

转发 thunk `sub_1B229E0F8` 执行 `(*(object + 24))(*(object + 40), a4, 0, 0)`：丢弃异步结果状态与第一个输出标量，把第二个输出标量作为用户 callback 的第二参。

`IOSurfaceNotifierInvalidate`（0x1b229e110）与 CFRuntime finalize 都调用 `_IOSurfaceClientRemoveSurfaceNotify`。后者用 `IOConnectCallMethod` 调 selector 18，24 字节结构输入，+0x08 为移除 key（调用方传入 notifier 对象指针）。

## 5. 功能判断与 payload

功能名称由 ARKitCore 符号确认：`ARSurfaceUseCountIsZeroCallback`（`ARKitCore.flat` 0x1c53cb51c）。`ARBufferPopulationMonitor` 初始化时执行 `IOSurfaceNotifierCreate(ARSurfaceUseCountIsZeroCallback, 0, weak_reference)`（0x1c53cb6d4），绑定到 `com.apple.arkit.bufferPopulationMonitor.surfaceNotifierCallbackQueue`。

RenderBox 确认第二个异步输出是 surface ID：`sub_196B734DC`（`RenderBox.flat` 0x196b734dc）把回调第二参与 SurfacePool 条目 +0x2c 的 32 位值比较，该字段由 `IOSurfaceGetID` 写入。匹配时记录日志并调用 SurfacePool 收集例程。

两条链共同表明：通知在 surface use count 归零时发出，payload 第二标量是对应 surface ID，低 32 位有效。通知监视哪些 surface、是否覆盖其他进程递减导致的归零，用户态材料不能确认，属内核契约缺口。

## 6. 调用方清单

共享缓存内扫描覆盖 220 个显式加载 `IOSurface.framework` 的镜像，直接导入 `_IOSurfaceNotifierCreate` 的只有两处。

| 直接调用方 | 用途 |
|---|---|
| `RenderBox.framework`（`sub_196A84734`，0x196a8478c） | `com.apple.RenderBox.SurfacePool` 的 surface 空闲回收，懒初始化单例 |
| `ARKitCore.framework`（`ARBufferPopulationMonitor` 初始化） | 缓冲区人口监控，收到 released surface ID 后更新 registry |

RenderBox 的直接上层包括 SwiftUI、SwiftUICore、UIKitCore、WidgetRenderer、ComplicationDisplay 等 16 个镜像。天气小组件二进制没有直接 IOSurface 导入，直接链接项包括 WeatherUI、SwiftUI、WidgetKit，链路可确认到「WeatherWidget → SwiftUI → RenderBox」。

缺口：未扫描 `dlsym`／`dlopen` 间接获取该符号的镜像，也未逐个扫描 staged app 的符号绑定。

## 7. 本项目现状

以下记录 11 月 30 日的实现。12 月 5 日补齐了通知与父子使用计数，见 [G34 真机回归](2026-12-01-rca-g34-iosurface-selector17.md#8-系统框架和小组件实测)。

`MiniIOSurface.cpp` 38～72 行的 selector 枚举没有 17 与 18，相邻项直接是 `kSurfaceMethodLog = 19`。`MiniIOSurfaceUserClient.inc` 的 `externalMethod` switch 没有这两个 case，默认记录 `selector %u not implemented` 并返回 `kIOReturnUnsupported`。

现有 use count 实现在 `MiniIOSurfaceUserClient.inc` 457～480 行：按 client ref 更新 `ref->use[category]` 与 `s->useCount[category]`，再把两个类别打包进 `s->shared()->useCount`，没有任何 notifier 挂钩。

项目已有可复用的异步通知机制：`MiniIOSurfaceSharedEvent.inc` 289～312 行保存 `OSAsyncReference64`，386～389 与 477～478 行用 `IOUserClient::sendAsyncResult64` 发送异步标量。selector 17 不需要新增 Mach 消息格式代码，重点在登记表与 use count 归零触发点。

## 8. 内核最小契约建议

### 已确认可以确定的契约

1. selector 17 必须按 async external method 处理，登记时需要 `asyncWakePort` 与至少 3 个 `asyncReference`；`asyncReference[1]` 是用户态 callback thunk，`asyncReference[2]` 是 refcon。
2. 同步形状：0 个标量输入、0 个标量输出、24 字节结构输入、无结构输出；结构输入三个 u64 为 `[callback, refcon, 0]`。
3. 同步成功返回后客户端认为登记有效；失败时 `IOSurfaceNotifierCreate` 销毁对象并返回空。
4. 每次通知用保存的 async reference 发送成功结果，参数个数必须恰好为 2：第二个放 surface ID（零扩展），第一个现有客户端不使用，兼容实现可填 0。IOKit 的 `IODispatchCalloutFromCFMessage`（`IOKit.flat` 0x197eb1800）在 2 个参数时按 `func(refcon, result, args[0], args[1])` 回调，3 个及以上改传数组指针，转发 thunk 就取不到 surface ID；`MiniIOSurfaceSharedEvent.inc` 现有通知发 3 个参数，不能照搬。
5. selector 18 必须接受 24 字节结构输入并用 +0x08 的 key 移除登记；该 key 与 selector 17 的 `refcon` 相同，内核可按 `asyncReference[2]` 建索引。
6. 客户端退出、连接关闭或 invalidate 后不得再向 wake port 发消息。

### 内核侧已确认的触发与登记细节

以下由 kernelcache 与用户态反汇编确认，见[IOSurface 内核契约](2026-11-30-ro-iosurface-kernel-selectors.md)：

1. use count 的增减在用户态共享内存里完成；被减的类别自身从 1 变为 0 时，用户态才以 trap 1 进入内核，两个类别各自判断。
2. 登记表是全局的，任何进程做最后一次递减都会触发通知。
3. 同一 client 用同一 refcon 重复登记返回 0xE00002C9，不替换旧登记；selector 18 移除不存在的 key 返回 0xE00002C2。

### 推测的触发细节

1. 登记时已处于零 use count 的存量 surface 是否补发通知，用户态没有线索。

### 缺口

1. 通知消息第一个异步输出 u64 的定义，以及 trap 1 内核 handler 里的发送循环，仍未定位。
2. 只实现「登记成功但永不通知」会让 selector 17 报错消失，但 RenderBox SurfacePool 与 ARKit monitor 拿不到 released surface ID，不满足原生语义。

## 9. 统计与产物

- notes 在 `out/ida/ro-2026-11-30/b2-4/notes.md`；主会话复核记录在 `out/ida/ro-2026-11-30/b2-4/review-main.md`。
- 主要 IDA 输入：`out/ida/ro-2026-11-30/b2-4/IOSurface.flat(.i64)`、`IOKit.flat(.i64)`、`RenderBox.flat(.i64)`、`ARKitCore.flat(.i64)`。
- 辅助产物：`selector17-symbol-refs.txt`、`renderbox-dependents.txt`、`weatherwidget-deps.txt`、`arkitcore.methods.txt`。
