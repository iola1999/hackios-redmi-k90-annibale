# IOSurface.kext selector 17／18 内核契约只读分析（题 6）

跟进：`docs/analysis/2026-11-30-ro-iosurface-selector17.md` 第 8 节。适用版本：iOS 26.6.2（23G90）kernelcache（fileset Mach-O，298 个内核扩展）；地址为 kernelcache 地址。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-6/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话用 idalib 复核两条（只读 kernelcache）：

1. 表 B sel17/18 表项 80 字节逐字节核对：fn、scalarIn=0、structIn=24、scalarOut=0、structOut=0、async 位 1/0 全部一致。复核成立。
2. decompile sel17 handler 0xfffffe0009ee05ac：asyncRef+16 非空时调登记函数、为空返回 0xE00002C2 kIOReturnBadArgument，与 notes 一致。复核成立。

## 2. selector 表（已确认）

存在两张 60 项 `IOExternalMethodDispatch2022` 表：表 B（0xfffffe00081dec80）全实现；表 A（0xfffffe00081df5e0）为受限表，sel17/18 换成只返回 kIOReturnNotPermitted 的 stub。externalMethod（0xfffffe0009ee55ac）按 client+0x127 bit0 选表。

表 B 中 sel17 handler 0xfffffe0009ee05ac，形状 scalarIn=0/structIn=24/scalarOut=0/structOut=0/allowAsync=1；sel18 handler 0xfffffe0009ee05d4，同形状但 allowAsync=0。

## 3. 登记保存与语义（已确认）

- 全局双向链表挂在管理对象（client+0xE8）+0x198，锁在 +0x148。登记项类 `IOSurfaceNotifyRequest`：+0x10 wake port 引用、+0x18 callback、+0x20 refcon（去重 key）、+0x50 structInput[2]（用户态恒 0，语义不明）、+0x58 client。登记不绑任何 surface，是全局监视。
- 同 client 同 refcon 重复登记返回 kIOReturnInternalError（0xE00002C9）；不同 client 可登记同 refcon；selector 18 移除不存在的 key 返回 kIOReturnBadArgument（0xE00002C2）；asyncReference 为空同样 BadArgument。
- 客户端退出时按 client 指针清理全部登记（0xfffffe0009edd4d8），之后不再发通知。

## 4. 触发判据（已确认，用户态+内核结构互证）

use count 增减是用户态共享内存 CAS（client+8 的 packed u64，低 32=cat0、高 32=cat1），不进内核。递减时两个类别各自判断，只有被减的类别自身从 1 变为 0，用户态才以 IOConnectTrap index 1（=kSurfaceTrapDecrementUseCount，与 `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOSurface.cpp` 74-86 行互证）调内核，参数为 client+0x88 的 u32（疑 surface id/句柄）和 category。任何进程执行最后一次递减都会自己 trap，登记表全局，跨进程递减全覆盖。

## 5. MiniIOSurface 对照（已确认）

内核表 B 的 0-59 全部有实现；项目缺失其中 28 个 selector：1,2,3,8,14,15,16,17,18,23,25,26,28,29,30,31,37,42,45,49,50,51,52,53,55,56,57,59。每个的原生形状（输入输出标量/结构尺寸）见 notes §8 与 `out/ida/ro-2026-11-30/b3-6/tables-parsed.txt`。git 检索确认项目无任何 17/18 相关实现。

## 6. 缺口

1. 12 月 1 日 G34 已追到通知发送。列表分发的调用方传入 0，单条发送函数在客户仍持有该 surface 时发出两个 64 位标量 `[0, surface_id]`。12 月 2 日在独立 kernelcache 数据库副本复核了调用点 0xfffffe0009ecc7b4 和发送函数 0xfffffe0009ee5dc0。完整调用链和收件条件见[后续 G34 记录](2026-12-01-rca-g34-iosurface-selector17.md)。
2. client+0x127 选表 bit 的设置条件。
3. 管理对象类身份（疑 IOCoreSurfaceRoot）。
4. 登记项 +0x50 记录第三个输入字段。上述发送路径未读取它，登记端的用途待查。
5. 受限客户端的替代创建路径。

## 7. 统计与产物

统计见 notes 分节；产物含 tables-parsed.txt（两表 120 项完整解析）、userland-usecount-disasm.txt（触发机制证据）与扫描器源码。用户态 IOSurface.framework 反汇编证据由子 agent 在 userspace 侧完成。
