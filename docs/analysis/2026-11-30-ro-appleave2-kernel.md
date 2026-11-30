# AppleAVE2 user client 接口只读分析（题 12a，可选）

跟进：`docs/analysis/2026-11-30-ro-video-encode-contract.md` 第 5 节（M10）。适用版本：iOS 26.6.2（23G90）kernelcache；地址为 kernelcache 地址。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-12a/notes.md`（281 行，含 decomp/ 28 份反编译存档），主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话独立复核两条：

1. selector 表前 5 项逐字节核对：Open 0x920/40、Close 0x28/32、Config 0x38/32、Prepare 0x1a0a0/32，sel0 空项。复核成立。
2. 版本串 `905.40.1` 在 kernelcache 命中两处，与 Open 输入 +0x28 版本校验结论一致。复核成立。
3. 入库前主会话按地址复核：dispatch `sub_FFFFFE00086A256C` 先取 this+344 的锁，`(sel-1) > 9` 时返回 0xE00002C7，表项步长 24 字节；表项 5 的结构尺寸为 0x1a0b0／0x150，表项 6～10 均为 0x30／0x20。复核成立。

## 2. selector 表（已确认）

表在 kc 0xfffffe0007e2bcc8，旧式 `IOExternalMethodDispatch`（0x18 字节/项）。dispatch `sub_FFFFFE00086A256C` 用 `(sel-1) > 9` 限界，有效 selector 仅 1～10：Open 0x920/40、Close 0x28/32、Config 0x38/32 async、Prepare 0x1a0a0/32、Start 0x1a0b0/336、Stop/Process/Complete/Flush/Reset 0x30/32。sel 9 = Flush（用户态无包装函数）。全部 10 个 handler 身份经 IO_* 字符串 xref 逐一核对。表项 11～15 是被范围检查禁用的内部命令（IO_Print/PowerOn/PowerOff/StartUp/ShutDown）。所有调用经 this+344 锁串行化。

## 3. Prepare 输入结构（0x1a0a0，已确认）

- 公共头 0x28 字节：eUCCmd 在 +0x04、iDataCnt +0x10、sTimeOut +0x18/+0x20。
- label 字符串 +0x28 起 512 字节。
- surfaceID 集 +0x228 起 272 字节（u32 IOSurface ID 槽、stride 136/68/4）。
- pInfo 信息体 +0x338 起：会话配置 768B（priority/frameRate/eRCMode/GOP/Ref 字段带字节级偏移）、codec 公共参数、VideoParams 9312B（宽高在头部、sSliceMap.iNum、iLayerNum/iNumViews）、VideoParamsDriver 1248B（eEncType：1=H264/2=HEVC，经 AVE_HEVC/AVC_CheckInfo 证实；usageMode、userDPBnumFrames、DLB 配置）、HEVC 五区 E-I 约 95KB 或 H264 三区。分区边界经 memcpy 链完整还原且末块终点等于输入结尾。
- 输入可走 IOMemoryDescriptor 映射；输出 32 字节 = 输入头 24 字节回拷 + u32 状态。

## 4. 附带结论（已确认）

- Open 输入 +0x28 版本串必须逐字节等于 `905.40.1`；+0x918 eEncType（合法 1～3，多出的 3 未确认）。
- Config 输入 = 头 + 回调令牌对（+0x28 回调/+0x30 DAL 对象，用户态汇编交叉吻合；纠正了第二批 notes 偏移一格的表述）。
- Start 经 iUCInfoSID 绑定 UC info IOSurface（共享内存通道），后续小命令只传 iUCInfoIdx——sel 5-10 共享内存协议核心线索。

## 5. 缺口与统计

推测 6 条、缺口 10 条（notes 第 5/6 节，含所需材料）。统计：已确认主体约 40 条、推测 6、缺口 10。产物：notes.md、strings-AppleAVE2.txt（9332 条）、dataconst-AppleAVE2.bin、decomp/ 28 份。IDA：kernelcache 会话 82f637c8 未关闭留给 12b。
