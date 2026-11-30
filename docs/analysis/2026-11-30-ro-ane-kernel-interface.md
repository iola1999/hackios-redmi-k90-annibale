# AppleH16ANEInterface user client 接口概要素描（题 12b，可选）

跟进：`docs/analysis/2026-11-30-ro-mediaanalysis-ane.md` 第 7 节（S11）。适用版本：iOS 26.6.2（23G90）kernelcache；地址为 kernelcache 地址。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-12b/notes.md`（210 行 9 节，含 decomp/ 约 35 份反编译存档），主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话独立复核两条：

1. 两张表 kc 0xfffffe0007eeff60／0xfffffe0007ef0208 首两项逐字节核对：sel0 DeviceOpen structIn/Out=0x68、sel1 DeviceClose 全零，两表首项共享 handler。复核成立。
2. entitlement `com.apple.ane.iokit-user-access` 在 kernelcache 命中。复核成立。
3. 入库前主会话按地址复核：直连表 sel2 为 scalarIn 1、structIn 0x948、structOut 0x28、allowAsync 1，sel5 为 scalarIn 1、structIn 0x820、scalarOut 1；全权限表 sel2 用同一个 handler，allowAsync 为 0。复核成立。

## 2. 类与匹配（已确认）

kext `com.apple.driver.AppleH16ANEInterface`（9.512.0）；伴随的 AppleT8150ANEHAL 只是电源调谐 HAL、无 user client。6 个 personality，iPhone18,3 命中 `t8132exclave`（H11ANEIn + exclave proxy）。

类继承链：`ANEClientInterface → H11ANEInUserClient/H11ANEInDirectPathClient → H1xANELoadBalancerClient/H1xANELoadBalancerDirectPathClient`（均 224 字节）；另有卫星客户端 ANEPrivilegedVMAccessUserClient、ANEClientHintsUserClient。两个 LoadBalancer 子类经全 kernelcache xref 过滤确认无自有分派表、继承父类。

## 3. selector 表（已确认）

两张 IOExternalMethodDispatch2022 表：全权限客户端 17 项（kc 0xfffffe0007eeff60）、直连客户端 9 项（kc 0xfffffe0007ef0208）。selector 语义全部由 handler 内日志名逐一核实：DeviceOpen/Close、ProgramCreate/SendRequest/Prepare/CreateInstance/ChainingPrepare、MemoryMap/UnMap、SessionHint、GetVersion、DebugWorkProcessor 系列等；sel16 LoadFirmware 已废。逐项形状见 notes。

## 4. 关键契约（已确认）

- 推理请求只能走直连客户端：全权限客户端 SendRequest 被双重禁用（clientInfo+12==2 直接拒，且全权限表 sel2 allowAsync=0 与 handler 强制 asyncWakePort 矛盾）。
- ProgramCreate/CreateInstance 的 32 字节 ioctl 输入只是信封：{用户态输入指针, 长度（必须为 3464 或 220696）, 用户态输出指针, 长度（必须为 706360）}，真实数据经用户内存描述符传递。
- SendRequest 输入 0x948 字节：+0x10 为 priority（SoC 上限 5），+0x930 可选共享事件缓冲指针（6152 字节，最多 64 项 wait/signal 事件）。
- ANEMemoryMapParams 0x820 字节，映射令牌写回 +2072 并经 scalarOutput 返回。
- 同步机制三路并行：IOKit 标准 async 完成（wakePort+asyncReference 64 字节）、共享事件（FWSharedEventDoorbellRing/sharedEventNotification_gated）、IOFence。
- 权限模型 IOUserClient2022 规范：全权限客户端 init 强制 `com.apple.ane.iokit-user-access`，open 时记录 allow-system-reserved-priorities/realtime-priority-client/allow-dataChaining-access 三项能力。

## 5. 缺口与统计

推测 6 条（notes 第 7 节）、缺口 10 条（第 8 节）：ANEClientHints/ANEPrivilegedVMAccess 卫星客户端 selector 表（vtable 入口已记录）、exclave 通道细节等。方法注意：vtable 指针指向 TEXT_EXEC 紧凑跳转区（arm64e 布局），selector 证据不依赖 vtable 故未解 PAC。统计：已确认约 40 条、推测 6、缺口 10。IDA：kernelcache 会话 82f637c8 由主会话关闭。
