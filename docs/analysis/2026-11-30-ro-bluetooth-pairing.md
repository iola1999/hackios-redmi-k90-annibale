# bluetoothd 配对与初始化契约只读分析（可选题 11b）

适用版本：iOS 26.6.2（23G90）、iPhone18,3 rootfs bluetoothd；K90 侧为本项目内核当前工作树。分析日期：2026-11-30。只读分析，未操作设备。子题 notes 在 `out/ida/ro-2026-11-30/b2-11b/notes.md`（194 行），主会话复核在同目录 `review-main.md`。

后续更新（2026-12-20）：当前工作树的接收环已是 128 KiB，运行时计数为 `kern.annibale.bt_uart_rx_overruns`；本文第 5 节的 16 KiB 与 `bt_rx_lost` 描述保留为 2026-11-30 的结论。当前设计见 [K90 蓝牙 HCI、配对与 A2DP 接入方案与详细设计](../plan/2026-12-20-bluetooth-design.md)。

## 1. 初始化序列（已确认）

bluetoothd 初始化在条件性 Apple ACI 厂商初始化后，依次执行 HCI Reset、读取版本/支持命令/特性/地址、配置事件掩码（8 字节）、Simple Pairing、LE Host、缓冲区、流控和 `Write Default Erroneous Data Reporting`（0x0c5b）。依据：`bluetoothd:sub_10024F424`～`sub_100250DD4`、命令表 `0x100b3dc88`、汇编摘录 `init-seq-asm.txt`。

`0x0c5b Write Default Erroneous Data Reporting` 是关键硬契约：本项目内核已在 Read Local Supported Commands 应答中补 octet 18 bit 2/3，并对 `0x0c5a/0x0c5b` 本地应答，方向正确。`0x204a` 也本地应答，原因是 WCN7850 收到该 Extended advertising 命令后会以 Command Disallowed 拒绝 Legacy 的 0x2007/0x200b，内核注释与 notes 描述一致。

Apple ACI 厂商命令（已确认）：Write BD ADDR `0xfc06`、Set Random Seed `0xfe44`（24 字节随机数）、Init Done `0xff0b`（16 个 0xff）。

## 2. 配对契约（已确认）

配对使用标准 HCI 命令：Link Key Request Reply `0x040b`／Negative Reply `0x040c`（`bluetoothd:sub_1002FE788` 以命令表索引 10／11 发出，表项见 `0x100b3dc88`，每项 24 字节，+2 为 opcode）、IO Capability、User Confirmation、Passkey、OOB、Authentication、Set Connection Encryption。配对命令表索引 30～37 为 `0x042b/0x042c/0x042d/0x042e/0x042f/0x0430/0x0433/0x0434`。

主机侧状态机在 bluetoothd 内；内核需要做的是无损转发 HCI 与 ACL，不干预配对内容。

## 3. 音频链路（已确认主体 + 推测细节）

A2DP 由 bluetoothd 的 AVDTP/L2CAP/ACL 实现，CoreAudio 侧经 `BTAudioHALPlugin` 和 `com.apple.BTAudioHALPlugin.xpc` 配合；`bluetoothaudiod` 主要覆盖 LE Audio。推测：A2DP 最小用户态链路为 bluetoothd 加 CoreAudio HAL 插件，`AudioPipe`/Skywalk 用于媒体通路；Skywalk pipe 是否完全满足运行时语义需真机播放验证。

## 4. 当前 annibale 实现对照（已确认）

- IOKit 属性 `local-mac-address`／`bluetooth-mac`／`Local-BD-ADDR` 已发布（`AnnibaleBT.cpp:63-74`）。
- 控制 socket 与 40 秒等待、socket option `0x5412`、H4/ACL/SCO 边界解析均已实现（`annibale_bt_ios.c`）。
- octet 18 补丁、`0x0c5a/0x0c5b/0x204a` 本地应答、`0xFC48` 特殊处理、`bt_baud=3000000`、NVM tag 2/17/27 改写都存在。

传输与厂商命令兼容层基本对得上初始化需求；配对、A2DP、HFP/SCO 仍未真机验收。

## 5. 推测

1. 内部状态 628 很可能表示命令被 supported-commands 门控；可选命令容忍该值，核心命令不容忍。
2. UART 吞吐与 16 KiB 接收环是 A2DP 最高风险：115200 baud 难以承载立体声媒体，3 Mbaud 下也需验证 `bt_rx_lost` 和流控行为。
3. Apple ACI 命令全部被本地成功应答是否影响 bluetoothd 后续厂商能力判断，待真机观察。

## 6. 缺口

Classic pairing、LE SMP、A2DP、HFP/SCO 均无真机验收结论；完整 Security Manager 状态机未逐行还原；`bluetoothaudiod` 与 `BTAudioHALPlugin` 只用字符串和 XPC/服务名分析，未建完整反编译工程；音频 Skywalk pipe 运行时语义待验证。

下一步建议：优先做 `bt_baud=3000000` 与默认 115200 的 A2DP 对照，记录 `bt_rx_lost`、ACL 长度分布和 AVDTP 日志；播放测试会出声，按工作区约束需先征得用户同意。

## 7. 统计与产物

按 notes 主题统计：已确认约 12 项、推测约 7 项、缺口约 8 项。IDA 库：`out/ida/ro-2026-11-30/b2-11b/bluetoothd.i64`。主会话复核：内核侧三项（IOKit 属性、octet 18 补丁、本地应答表）逐字核对一致；主会话另用 IDA 抽查命令表（`0x0c5b` 在索引 124，索引 30～37 与第 2 节一致）、Link Key 应答与三条 ACI 厂商命令，均一致。
