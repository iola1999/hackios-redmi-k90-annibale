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

## 6. 模拟 SBL 时内核侧要满足的行为（notes §7.3，8 条）

项目桥帧语义已对齐：一次 write 一帧、read 按帧完成、read 悬挂合法。缺口：sahara 通道无应答；ring/doorbell 层不需要模拟（host 内核自管、用户态不可见）；帧缓冲注意 host→device 单段可达 1 MiB（write 方向项目无限制，read 方向模拟端只发小帧，现状够用）。完整清单见 notes §7.3。

## 7. 缺口与统计

缺口 7 条（notes §9）：writeGated/readGated 逐指令反编译（sub-descriptor 粒度、ring full 行为）、direction 1/2 方向语义、execenv 状态机触发条件等。执行注意：write/read/sendImage 十个虚函数被编译器合并进一个 0x23f4 字节多入口函数，各入口归属未逐一核对；trace 字符串走数据驱动 probe 注册无代码 xref。统计：已确认约 10 组、推测 8、缺口 7。IDA：kernelcache 会话 82f637c8 保持打开；`idahttp.py`/`kchelper10.py` 与 dataconst 转储可复用。
