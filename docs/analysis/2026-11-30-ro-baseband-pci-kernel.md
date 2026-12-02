# AppleBasebandPCI 用户态接口只读分析（题 10）

跟进：`docs/analysis/2026-11-30-ro-baseband-sahara.md` 末尾缺口。适用版本：iOS 26.6.2（23G90）kernelcache；地址为 kernelcache 地址。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-10/notes.md`（258 行 12 节，含 decomp/ 反编译存档），主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话独立复核两条：

1. selector 表 kc 0xfffffe0007e4fcf8 前四项逐字节核对：open scalarIn=1、close 全 0、write structIn=-1 变长、read structOut=-1 变长。复核成立。
2. 项目对照：git grep 命中 AnnibaleBaseband.cpp:254「Nothing answers the other channels yet」与 annibale_bb_board.h:34 通道表。复核成立。

## 2. selector 表（已确认）

`AppleBasebandPCIUserClient` 用旧式 `IOExternalMethodDispatch`（0x18 字节/项，非 2022 式），表在 kc DATA_CONST 0xfffffe0007e4fcf8 共 13 项：

- sel0 open、sel1 close、sel2 write、sel3 read、sel4 sendImage、sel5 registerRead、sel6 abortChannel。
- sel7 startChannel、sel8 timeSync、sel9 mapSharedMemory、sel10 unmapSharedMemory、sel11/12 register/deregisterTimeEvent。

write/read/sendImage 各有 async（地址+长度+completion，asyncReference 拷入 IOABPUserClientAsyncParamBlock）与 sync 分支。entitlement `com.apple.driver.AppleBasebandPCI.user-access` 只在 initWithTask 检查。

## 3. 读写超时（已确认）

内核侧零超时：write 路径 prepare→submit→finish 三步全凭 completion；超时参数只出现在 libPCITransport 用户态日志格式串里，撤销靠 unblockRead/flushRead。

## 4. 帧与 ring 语义（已确认）

高通 MHI 三环模型；write 被切成 sub-descriptor 进 transfer ring，完成事件带 `(status, size, eot)`，内核区分 Success/End/Partial/Overflow 完成类型。对用户态契约是「一次 write 一帧、read 按帧完成」。

## 5. Sahara 通道建立（已确认）

通道表编译进 MAVControl personality 的 `deviceDescriptorMap`（设备树无 MHI 节点）；mav25 走 default=MHIDeviceRSC，sahara 是 execenv=1(SBL) 的 index 2/3 通道对、ring size 2048。BHI 接口（`ABPInterfaceProtocol=pbl`）先存在并同样以 `IOUserClientClass=AppleBasebandPCIUserClient` 发布——第一/第二阶段共用同一 user client 类。进 SBL 后 host 扫描状态机迁移、为 sahara 通道建 `AppleBasebandPCIMHIInterface` 服务（`ABPInterfaceProtocol=sahara`），与 libPCITransport 的 interface 1=sahara 及项目 bbb_channels 顺序互证。全 PRELINK_TEXT 无 sahara 字样——内核无协议逻辑，协议全在用户态。

## 6. 传输入口与项目桥（2026-12-02 补 B）

以 DATA_CONST 中 `0xfffffe0007e4fbd0` 起的十个已修正函数指针，与 selector 2～5 的虚调用偏移交叉核对，可区分原先反编译成一个函数的十个入口。表中地址省略共同前缀 `0xfffffe000`。

| selector | 虚表字节偏移 | 异步地址请求 | 同步 descriptor | 同步缓冲区 |
|---|---|---|---|---|
| 2 write | 1512 / 1520 / 1528 | 875ee3c | 875f1dc | 875f534 |
| 3 read | 1536 / 1544 / 1552 | 875f8cc | 875fc74 | 875ffe0 |
| 4 sendImage | 1560 / 1568 / 1576 | 8760468 | 8760808 | 8760b40 |
| 5 registerRead | 1584 | 单入口 8760edc | — | — |

MHI provider 的 `prepareMemoryCommand` 实现在 0xfffffe0008786724。需分段时，通过 provider 成员 +216 所指对象的虚表 +1352 取得运行时对齐粒度 A，先取距下一边界的前缀，再取向下对齐至 A 的中段，最后取不足 A 的尾段。三个分段分别对应 trace 的 num=1/2/3，零长度段跳过。中段可以覆盖多个 A。未触发分段条件时直接准备原 descriptor。本项目 `AnnibaleBaseband.cpp` 的 `BB_FRAME_MAX` 限制单次输入为 65536 字节，不能借此推导原厂的最大长度。

write 与 read 分别经 provider 虚表 +1400 和 +1416，到 command gate 的 `writeGated`（0xfffffe0008787654）与 `readGated`（0xfffffe0008787c80）。在有 descriptor 的路径上，提交回调或通道 enqueue 返回非零时，函数释放相应命令并向上返回错误。提交成功时，异步调用返回 0 等待回调，同步调用在 command gate 的 +256 等待完成，再返回完成状态。因此空 read 可以保持待完成；仅在同步路径上调用线程需要等候。

abort 走 +1432 及 `0xfffffe0008788400`，按方向选成员 +248 或 +256 的通道，交给通道虚表 +64 并向上返回提交状态。此返回值与先前请求的完成状态属于两个不同的结果。项目桥实际读写单帧的大小由源码限制。

普通 MHI channel 的 `enqueue`（0xfffffe0008777054，虚表 +24）逐项检查描述符长度。启用校验的分支中，单项超过 0x8000 字节返回 `0xe00002c2`，方向值为 2 且所需项数达到该通道容量时返回 `0xe00002be`。合格请求串先追加到软件待发队列，再触发处理。0xfffffe0008777240 按 16 字节一步推进硬件写指针，下一位置等于读指针时直接返回，已经排入软件队列的请求保留。受理结果、硬件当前是否有空位及请求最终完成须分别判断。

0xfffffe0008778634 在 abort 请求上写入操作号 16，依据通道状态选择立即处理或排队。0xfffffe0008776d88 摘下待处理的控制请求并以 `0xe00002eb` 回调。该列表与数据传输队列分别存放。此结果适用于这里遍历的请求，不能推定每个已提交到硬件的 read/write 都收到同一完成值。

`libPCITransport` 的用户态 `flushRead` 是另一个入口。传输表 +24 指向 `0x2a35736d4`，有效 transport 调用 `0x2a35861f4`，最终返回低一位的成功标志。表 +16 的 unblockRead 则调用 `0x2a35860cc`。因此不能把 flushRead 的布尔结果用作内核中单笔 read 的完成码。

## 7. 待核实的原生行为

用户入口和参数形式已定位。尚缺具体 V57/SBL 通道控制器提供的实际对齐常量、整笔 write 受制的最大分段数，以及 abort/flush 时已提交到硬件的数据请求完成码。现有 ring 配置与错误名只能说明硬件描述符及诊断枚举存在。对项目桥已经实现的行为应按其源码单独记录。中间产物在 `out/ida/ro-2026-11-30/b3x-B/`。
