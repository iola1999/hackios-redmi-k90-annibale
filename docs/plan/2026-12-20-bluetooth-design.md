# K90 蓝牙 HCI、配对与 A2DP 接入方案与详细设计（2026-12-20）

跟进：`P5`、`P6`、`P7`（[外设与电源待办](../backlog/platform.md)）。适用版本：XNU 12377（`k90-port`）+ 原版 iOS 26.6.2（`23G90`）。分析方式：本仓源码、设备树、系统盘二进制与既有真机记录的静态复核，未修改代码，未操作设备。

结论：WCN7850 的启动、固件下载、H4 交接与 LE 扫描已经在本仓真机记录中通过；经典配对、重启重连、A2DP 与 HFP 仍未验收。历史轮次建立过一次 A2DP SBC 44.1 kHz 流，音频仍断续。下一步优先修 H4 帧边界、3 Mbaud 默认、密钥持久化，A2DP 继续沿用原版 `bluetoothd` 和 `BTAudioHALPlugin`。

## 1. 目标、边界与核心决策

### 1.1 目标

本方案把 WCN7850 的蓝牙部分从当前“能启动、能扫描、能向 `locationd` 上报 LE 广播”推进到可日常使用的状态，覆盖经典蓝牙配对、重启后重连、A2DP 媒体播放和 HFP/SCO 通话；同时保留 BLE HID、Apple Continuity 广播和 Wi-Fi 共存能力。

本方案不把蓝牙音频解码放进内核。A2DP、HFP 与 LE Audio 的协议状态机继续由原版 `bluetoothd`、`bluetoothaudiod` 和 CoreAudio HAL 插件承担，内核只负责无损传递 HCI 命令、事件、ACL、SCO 与 ISO 数据。

### 1.2 核心决策

以下决策会影响接口、验证顺序或用户可见行为，建议在编码前确认。

| 决策 | 推荐方案 | 备选方案 | 理由与边界 |
|---|---|---|---|
| iOS 传输入口 | 保留当前 `BT_HCI_TRANSPORT=H4:POSIX`，继续使用 `com.apple.uart.sk.bluetooth` 控制 socket 与 Skywalk 通道 | 切换为 `H4BC`，或在 `gpsd` 式注入层伪造传输 | 当前路径已完成 LE 扫描和 `bluetoothd` 初始化；切换传输会同时改变服务属性、设备节点与调试路径，先用现有路径完成配对和 A2DP 验收 |
| 运行速率 | `bt=4` 默认在固件加载后切到 `3000000` baud，保留 `bt_baud=115200` 作为显式回退 | 全程保持 115200 | 115200 无法承载常规 A2DP 立体声；3 Mbaud 已在本仓部分轮次完成固件下载、Reset 与系统交接，需把成功条件变成默认路径并保留失败回退 |
| 收发队列 | 从单一字节环改为“字节存储 + H4 帧描述符 + 会话代次”的包队列 | 继续使用现有字节环，只扩大容量 | 当前 `btsk_sync_rx()` 按最多 1024 字节取数据，不能保证一次交付一个完整 H4 帧；A2DP 的 ACL、HFP 的 SCO 与 LE Audio 的 ISO 都需要帧边界 |
| 会话边界 | `bluetoothd` 新建 channel 或重新连接控制 socket 时清空 H4 解析器、队列和旧代次的帧 | 依赖 `bluetoothd` 自己发送 HCI Reset | `bt_ring_fill()` 的 `h4_type`、`h4_hdr_pos`、`h4_rem` 是静态状态，旧会话中断在半帧后，新会话会让后续字节按旧帧正文解析 |
| 3 Mbaud 失败处理 | 切速失败时回到 115200，记录 `baud_cap=115200`，继续提供控制与 BLE；A2DP 路由按状态显式不可用 | 直接停止蓝牙启动，或反复重试切速 | 保持可用的控制面比让整个蓝牙不可用更有价值；音频能力必须由真实状态上报，不能假装已切速 |
| HCI 厂商应答 | 用“命令号 → 应答长度与填充字段”的表替代通用 16 字节应答 | 维持当前 `bt_answer_vendor()` 的统一 16 字节回复 | `23G90` 的 `bluetoothd` 会按厂商命令读取固定字段；统一长度只能覆盖初始化，后续扫描、音频和设备管理命令需要精确契约 |
| A2DP 音频路径 | 保持 `bluetoothd` + `BTAudioHALPlugin` + `audiomxd` 的原生用户态链路，不新增内核音频设备 | 自研用户态音频转发或内核 A2DP 解码 | `BTAudioHALPlugin` 已提供 `A2DPAudioDevice`、`AudioPipe` 与 `AudioSkywalkPipe` 相关路径；问题应落在插件加载、XPC 建链和 HCI 吞吐，不落在重写 A2DP 协议 |

## 2. 现状核实

### 2.1 本仓当前实现

- **启动与固件**：`hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_hci.c` 负责 `bt=N` 启动，SE14 打开、ROM 查询、`hmtbtfw<rom>.tlv` 与 NVM 下载、SoC 日志关闭、HCI Reset 和地址／版本来回；`bt=4` 在 `annibale_bt_hci.c:668-673` 调用 `annibale_bt_ios_serve()` 交给 `bluetoothd`。
- **UART**：`annibale_bt_uart.c` 使用 `0x898000` 的 SE14、GPIO24～27、FIFO 模式，115200 时每 FIFO 字四字符，3 Mbaud 时在 `annibale_bt_uart.c:548` 按单字符处理；没有使用原厂 SE DMA。
- **iOS 桥接**：`annibale_bt_ios.c` 在 `annibale_bt_ios.c:523-536` 注册 Skywalk kernel-pipe nexus，在 `annibale_bt_ios.c:647-666` 注册 `com.apple.uart.sk.bluetooth` 控制 socket，并创建 `/dev/uart.bluetooth`、`/dev/cu.bluetooth` 与 `/dev/bt_h4`；`bt=4` 的 H4 流由这条路径交给 `bluetoothd`。
- **IOKit 服务**：`AnnibaleBT.cpp:71-74` 发布 `local-mac-address`、`bluetooth-mac`、`Local-BD-ADDR`，`AnnibaleBT.cpp:137-140` 发布字符串 `transport=uart`、`BluetoothTransport=uart`，`AnnibaleBT.cpp:150-155` 发布 `bluetooth-active=true`、`DevicePowerState=1` 与 `PowerState=1`；没有发布数值 `transport-encoding`／`transport-speed`，当前靠 `BT_HCI_TRANSPORT=H4:POSIX` 选定传输。地址优先来自 `/chosen/mac-address-bluetooth0`。
- **打包**：`tools/k90auto/package.py:327-334` 在 `BLUETOOTH=1` 时编译 `/annibale/bin/bluetool`、复制 `bluetoothd` 到 `/annibale/bin/bluetoothd`、放行 `mkjobs.py` 的 `bluetooth` 任务；`package.py:652-660` 给 `com.apple.bluetoothd` 写入 `BT_HCI_TRANSPORT=H4:POSIX`、`BT_CHIP=ACI BT`、`KeepAlive=true`。
- **当前源码与历史文档的差异**：当前 `annibale_bt_ios.c:42` 的 `BT_RING` 是 `128 << 10`，历史 RCA 中的 16 KiB 环属于当时工作树；当前只发布 `kern.annibale.bt_uart_rx_overruns` 与 `bt_uart_baud`，没有历史文档提到的 `bt_rx_lost`；当前 `bt_baud` 仍是可选启动参数，`select_download_rate()` 只在参数明确为 `3000000` 时执行。

### 2.2 23G90 用户态契约

- 系统盘 `/usr/sbin/bluetoothd` 是 12,151,072 字节的 `arm64e` Mach-O；字符串包含 `BT_HCI_TRANSPORT`、`H4`、`H4DS`、`H4BC`、`H5`、`USB`、`APPLEBT`、`PCIE Skywalk`、`APPLE PCIE` 与 `virtual`，说明 23G90 可按环境变量选择传输。当前 K90 使用 `H4:POSIX`，该选择由真机初始化与 LE 扫描行为验证，解析分支尚未逐条反汇编。
- `bluetoothd` 包含 `/dev/uart.bluetooth`、`/dev/cu.bluetooth`、`com.apple.uart.sk.bluetooth`、`POSIX` 与 `transport-encoding` 字符串；K90 的 `AnnibaleBT` 服务和字符设备命名与这条路径一致。
- `com.apple.bluetoothd.plist` 暴露 `com.apple.bluetooth.xpc`、`com.apple.server.bluetooth.classic.xpc`、`com.apple.server.bluetooth.le.att.xpc`、`com.apple.BTAudioHALPlugin.xpc` 等 Mach 服务，并以 `mobile` 用户运行；打包脚本将程序路径改为 `/annibale/bin/bluetoothd`。
- `BlueTool` 以 `com.apple.BlueTool` Mach 服务提供 `boot`、`init` 与 `deepsleep` 脚本；本项目用 `userland/src/services/bluetool.c` 等待 `kern.annibale.bt_ready`，再回复 `result=0`、`manufacturer=15` 与固件说明。BlueTool 的回复会影响 `bluetoothd` 对厂商命令集合的判断。
- `BTAudioHALPlugin` 位于 `/System/Library/Audio/Plug-Ins/HAL/BTAudioHALPlugin.driver/BTAudioHALPlugin`，Info.plist 声明 `CFBundleIdentifier=com.apple.audio.BTAudioHALPlugin`，并列出 `com.apple.BTAudioHALPlugin.xpc`、`com.apple.BTAudioHALPluginAccessories`、`com.apple.AudioAccessoryCommunication.xpc`、`com.apple.BTLEAudioController.xpc`、`com.apple.BTServer` 与 `com.apple.BTServer.le`。插件字符串包含 `A2DPAudioDevice`、`AudioPipe`、`AudioSkywalkPipe`、`SCO`、`LC3` 与 `LEA`。
- `bluetoothaudiod` 是独立的 `arm64e` 程序，主要负责 LE Audio；A2DP 与 HFP 的经典蓝牙协议状态机留在 `bluetoothd` 的 AVDTP、AVCTP、L2CAP 与 SCO 路径中。
- `bluetoothd` 的链接密钥存储字符串包含 `/Library/Preferences/Bluetooth/%02X-%02X-%02X-%02X-%02X-%02X.key`；K90 的可写 `/private/var` 必须保留该目录及文件，重启后才能恢复配对。
- `bluetoothd` 的 HCI 初始化包含 HCI Reset、事件掩码、Simple Pairing、LE Host、缓冲区、流控和 `Write Default Erroneous Data Reporting (0x0c5b)`；`Read Local Supported Commands` 的应答需要补上相关位。`0x204a`（LE Read Periodic Advertiser List Size）会被 WCN7850 视为扩展广播入口，收到后可能拒绝传统 LE 扫描命令 `0x2007/0x200b`，因此当前内核在本地应答该命令。

### 2.3 上游对照

| 项目 | 已验证范围 | 可复用做法 | K90 的差异与结论 |
|---|---|---|---|
| UniXNU `QcaBluetooth` | README 声明 WCN7850 的配对、重启持久化、A2DP、BLE Continuity 与 2.4 GHz Wi-Fi/AWDL 扫描共存；`native-ios27.md` 记录原生 24A446 `bluetoothd` 的适配 | `qbt_transport.c` 使用 8 KiB TX/RX FIFO、默认 `{2048,16,16}` channel spec、显式 Skywalk pbufpool；`qbt_geni.c` 使用 SE DMA、4 个 RX 缓冲、IRQ mask 与 RFR；`qbt_core.c` 有完整 H4/IBS 状态机和 LE 扫描共存限流；`BlueTool.c` 通过 `kern.qbt_power_on` 与 `kern.qbt_boot` 控制启动 | 与 K90 同为 WCN7850，最接近的目标参考；它面向 iOS 27 的 `bluetoothd`，不能直接照搬 23G90 的 native 补丁；K90 当前已有 H4:POSIX 与本地应答层，应先补齐包边界和音频链路，不重写整套协议 |
| HakiOS `common` | 通用桥文档记录 WCN6750 可扫描、键盘与游戏控制器可配对，并把更高速率与音频列为未完成；WCN6750 专用段落记录 `H4BC`、`transport-encoding=3` 与 3.2 Mbit/s 路径 | `bt_host.c` 把主机写入放在 16 KiB line、控制器数据放在 32 KiB packet ring，包不在队列中拆散；会话开始会丢弃上一会话的数据；`bt_uart.c` 对 PMIC、时钟、引脚和 E0 版本有完整检查；`bt_hci.h` 按命令维护 Broadcom/Apple 厂商应答长度 | 芯片不同，传输与速率也不同：K90 WCN7850 使用 `H4:POSIX` 与 3,000,000，HakiOS WCN6750 使用 `H4BC` 与 3.2 Mbit/s；适合借鉴队列、会话边界、权限和错误恢复设计，不适合直接复制厂商命令表或速率策略 |

## 3. 总体架构与数据流

```text
Settings / CoreBluetooth / Media Apps
        |  CoreBluetooth / XPC / AVAudioSession
        v
   /usr/sbin/bluetoothd  (原版 23G90，ACL/SCO/AVDTP/L2CAP/配对)
        |  HCI/SCO over com.apple.uart.sk.bluetooth + Skywalk
        |  com.apple.BTAudioHALPlugin.xpc  <->  BTAudioHALPlugin
        v
   /annibale/bin/bluetoothd  (同一二进制，打包路径)
        |
        |  /dev/uart.bluetooth, com.apple.uart.sk.bluetooth
        v
   XNU: annibale_bt_ios.c  (控制 socket、Skywalk、H4 包队列、会话代次)
        |
        |  H4 command/event/ACL/SCO(/ISO)
        v
   XNU: annibale_bt_uart.c  (SE14 FIFO，115200 / 3000000，RTS/CTS)
        |
        v
   WCN7850 Bluetooth (hmtbtfw20.tlv + hmtnv20.bin)
```

用户态音频链路的起点是 `BTAudioHALPlugin`。A2DP 媒体样本不经过内核音频字符设备。A2DP 设备由 `bluetoothd` 的 AVDTP 建立，`BTAudioHALPlugin` 向 `audiomxd` 发布 CoreAudio 设备，媒体样本经 `com.apple.bluetooth.AudioPipe` 与 `AudioSkywalkPipe` 进入 `bluetoothd`，再由 ACL 发往 WCN7850。HFP 的 SCO 数据走同一 H4 传输但使用 SCO 边界；LE Audio 另走 ISO 与 `bluetoothaudiod`。

## 4. 内核传输设计

### 4.1 SE14 与速率

- 保留当前 FIFO 模式作为第一阶段实现；A2DP 的媒体码率低于 3 Mbaud 链路容量，先用帧队列和流控解决丢帧，SE DMA 作为有数据依据的后续优化。
- `bt=4` 默认在 ROM 查询完成、固件和 NVM 下载前切换到 3000000 baud；切换步骤沿用 `select_download_rate()`，失败时回到 115200 并把 `baud_cap` 写入状态。切换过程中保持 RFR 关闭，避免两端在速率变化时互发残帧。
- 3 Mbaud 使用每 FIFO 字一个字符的接收格式，115200 使用四字符；发送方向保持四字符 packing。`0xfc48` 的应答可能在新速率到达，`bt_change_baud()` 必须在 200 ms 窗口内按 H4 帧识别命令完成或命令状态，不能按字节位置猜测。
- `bt_uart_baud`、`bt_uart_rx_overruns`、`bt_uart_tx_deadline` 和 `bt_uart_tx_bytes` 汇总到新的 `kern.annibale.btstat` 文本接口；日志只保留速率、计数与状态，不输出 BD_ADDR 原值。
- 2.4 GHz Wi-Fi 或 AWDL 活跃时，LE 扫描窗口和占空比需要限制；UniXNU 在 `qbt_coex_clamp_le_scan_cmd` 中按共存状态缩短扫描。K90 当前没有这项策略，先测量扫描丢包和 Wi-Fi 吞吐，再决定是否加入，不在 A2DP 轮次同时改变扫描参数。

### 4.2 H4 包队列

当前实现使用 `bt_ring` 的字节读写指针，`bt_ring_fill()` 只负责把完整帧的边界从 `bt_ring_staged` 推进到 `bt_ring_in`。`btsk_sync_rx()` 仍按最多 1024 字节取数据，`btsk_sync_tx()` 只取 packet 的第一个 buflet。设计改为固定容量的帧描述符队列，字节区与描述符区分离，内核不在中断上下文分配内存。

```c
struct bt_frame_ref {
	uint32_t offset;       /* 在字节区中的起点 */
	uint16_t length;       /* 完整 H4 帧长度 */
	uint8_t  type;         /* 1 command, 2 ACL, 3 SCO, 4 event, 5 ISO */
	uint8_t  flags;        /* 本地应答、待重试、诊断用途 */
	uint32_t generation;   /* bluetoothd 会话代次 */
};
```

- **接收**：`bt_ring_fill()` 只提交完整帧的 `bt_frame_ref`，不允许把一个 ACL/SCO/ISO 帧拆成多个描述符。`btsk_sync_rx()` 每个 Skywalk slot 只取一个 `bt_frame_ref`；若帧长度超过当前 slot 缓冲，按控制器协商的 ACL MTU 拆分 Skywalk packet，保持 H4 字节连续，但每个 slot 不插入下一帧的字节。
- **发送**：`btsk_sync_tx()` 遍历 packet 的全部 buflet，按 H4 长度合并成一个描述符；一个 packet 没有完整长度时保留在原 slot，不推进，直到下一次 doorbell／sync。`bt_kctl_send()` 的 1100 字节栈缓冲改为按 `bt_acl_mtu` 分配的固定池，避免大 ACL 包被 `EMSGSIZE` 丢弃。
- **会话**：`btsk_connected()`、`bt_kctl_connect()` 和字符设备首次打开分别递增 `bt_session_generation`；新会话连接时丢弃旧代次描述符，清空 `h4_type/h4_hdr_pos/h4_rem`，重新同步 H4 边界。控制器本身不因 `bluetoothd` 重启而复位，是否补发 HCI Reset 由 `bluetoothd` 的初始化流程决定。
- **类型**：第一阶段支持 `0x04`、`0x02`、`0x03`；LE Audio 阶段再增加 `0x05` ISO。当前 `bt_ring_fill()` 只识别前三种，ISO 字节会在包边界被当作非法字节丢弃。
- **背压**：RX 队列满时保留最老的完整帧，停止从 UART 取新字节并让 RFR 保持关闭；TX 队列满时把 packet 留在 Skywalk slot，返回可重试状态，不能丢命令或 ACL 后继续推进。所有丢弃都计入 `rx_dropped`、`tx_dropped` 与 `bad_h4`，并提供高位水位。

### 4.3 HCI 应答表

`bt_answer_vendor()` 当前的统一 16 字节应答适合让初始化跨过厂商命令，不能覆盖后续所有设备管理命令。设计把应答拆成表项：

```c
struct bt_hci_quirk {
	uint16_t opcode;
	uint8_t  policy;       /* local, local_then_forward, force_short, drop */
	uint8_t  reply_len;    /* 完整 H4 event 的长度 */
	uint8_t  reply[32];    /* 固定字段，其余补零 */
};
```

- 保留已知必需项：`0x0c5a`、`0x0c5b`、`0x204a`、`0xfc48`。`0x0c5b` 应答至少覆盖状态字节与一个参数位；`0x204a` 使用 8 字节短应答，避免 WCN7850 进入扩展广播锁定。
- `Read Local Supported Commands` 的 octet 18 位补齐继续保留；新增 `Read Local Supported Features`、`LE Read Buffer Size`、`Read Buffer Size` 的固定状态，全部从 23G90 的 `bluetoothd` 命令表与真实 WCN7850 应答对照，不再用统一长度猜。
- 厂商命令按 `bt_short`、`bt_fake` 的调试白名单保留为诊断开关；生产路径以表项为准，未登记的命令透传或返回明确的 `Command Disallowed`，不回复伪成功。
- `BlueTool` 的 `manufacturer=15` 会引导 `bluetoothd` 走 Broadcom/Apple 兼容分支；应答表必须与这条分支一致。若将 `manufacturer` 改为 Qualcomm 值，应作为独立实验，不能和队列改造同轮改变。

| 命令 | 当前处理 | 目标处理 |
|---|---|---|
| `0x0c5b` / `0x0c5a` | 本地短应答，`0x0c5b` 带一个参数位 | 保留，按 23G90 初始化序列核对返回长度 |
| `0x204a` | 本地 8 字节应答 | 保留，确保后续 `0x2007/0x200b/0x200c` 仍按传统 LE 命令序列处理 |
| `0xfc48` | 下发芯片并切换 UART 速率 | 保留特殊路径，失败时合成错误事件并回退 115200 |
| `0xfc06` Write_BD_ADDR | 当前按厂商命令本地成功应答 | 转发芯片或读回芯片地址后应答，保证 `local-mac-address` 与控制器地址一致 |
| `0xfe44` Set Random Seed | 当前按厂商命令本地成功应答 | 转发芯片；不接受伪造随机数，避免 LE 隐私地址与密钥派生异常 |
| `0xff0b` Init Done | 当前按厂商命令本地成功应答 | 若 23G90 只需要完成状态，可保留本地应答；增加长度与错误码核对 |
| 其他 `0xfcxx` | 统一 16 字节伪成功 | 未登记的厂商命令透传或返回 `Command Disallowed`，不默认伪成功 |

### 4.4 控制 socket、Skywalk 与会话

- `AnnibaleBT` 继续发布 `bluetooth` IOKit 服务；`transport=uart` 与 `H4:POSIX` 是当前已验证组合。若后续改测 `H4BC`，应新增 `transport-encoding` 与对应 UART 服务属性，并单独验收，不在本轮混入。
- `com.apple.uart.sk.bluetooth` 的 getsockopt `0x5412` 返回 nexus UUID；保留 `0x5413`/`0x5414` 的 channel spec 语义，按 `btsk_bufsz` 和 HCI MTU 协商 TX/RX slot 数。当前 provider 没有显式设置 `NEXUS_ATTR_SLOT_BUF_SIZE`，设计把 slot 大小、TX/RX 数量和 pbufpool 生命周期定义为固定契约。
- `btsk_sync_tx()` 遇到 `EIO`、`ETIMEDOUT`、`EINVAL` 时推进当前 slot 并记录残帧；其他错误保留 slot，避免 `bluetoothd` 永久等待 HCI 信用。`btsk_sync_rx()` 只在完整 H4 帧提交后推进 slot，禁止提交半帧。
- `bt_kctl_connect()` 的 40 秒等待只适用于启动阶段。`bt_ended=1` 时立即返回 `ENXIO`；`bluetoothd` 重启后的新连接直接进入新会话，不等待旧的 bring-up 线程。
- 字符设备与 Skywalk 通道共用同一个接收队列时，增加 `bt_consumer` 互斥状态；同一会话只允许一个消费者，另一条路径返回 `EBUSY`。这避免 `bluetoothd` 与 `/dev/bt_h4` 同时读取时把 H4 流切成两半。
- HakiOS 文档记录 `bluetoothd` 会打开 `/dev/btwake`、`/dev/btreset`、`/dev/btpoweroff`，当前 K90 只创建 `/dev/uart.bluetooth`、`/dev/cu.bluetooth` 与 `/dev/bt_h4`。23G90 是否实际访问这三个节点尚未单独核对；若会访问，先提供只记录写入内容的受限节点，再把关机、低功耗与复位操作接到 `AnnibaleBT` 的电源状态机，避免把节点写入当作 HCI 命令。

### 4.5 可观测性与权限

- 新增只读 `sysctl kern.annibale.btstat`，字段包括 `ready`、`ended`、`baud`、`session_gen`、`tx_frames`、`rx_frames`、`tx_dropped`、`rx_dropped`、`bad_h4`、`ring_high_water`、`uart_rx_overruns`、`acl_in/out`、`sco_in/out`、`vendor_answered`、`last_hci_error`。不输出 BD_ADDR、链路密钥或 ACL 原文。
- 现有 `/dev/uart.bluetooth`、`/dev/cu.bluetooth`、`/dev/bt_h4` 的 `0666` 权限需要收紧为 `mobile` 可读写、其他用户不可写；`com.apple.uart.sk.bluetooth` 控制 socket 只允许 `bluetoothd` 所在会话，或增加 `CTL_FLAG_PRIVILEGED` 的替代验证。权限调整前先核对 `bluetoothd` 的 `mobile` 身份和 launchd 的 socket 激活路径。
- 所有异常路径记录状态和计数，不把 HCI 命令参数或 ACL 载荷写入系统日志。`bt_answer_vendor()` 的调试输出只保留操作码和前 16 字节，并限制条数。

## 5. 用户态与音频链路

### 5.1 BlueTool 与初始化

- `BlueTool` 注册 XPC 服务后，收到请求才等待 `kern.annibale.bt_ready`。成功时回复 `result=0`、`manufacturer=15` 和固件说明。
- 内核以 `bt_ended=1` 报告初始化失败，BlueTool 在启动失败或等待超时后返回 1。23G90 的 `bluetoothd` 遇到该错误会立即重试，所以只对失败的 `boot`、`init` 延后 5 秒回复。现场及返回码分析见[蓝牙启动记录](../analysis/2026-12-01-rca-p5-bluetooth-transport.md#265-重试耗尽与原版服务行为)。
- `com.apple.bluetoothd.plist` 的 `KeepAlive=true` 只用于调试；发布前评估改为原始 `SuccessfulExit=false` 加节流，避免 HCI 初始化失败时 `launchd` 以 86 秒节拍反复重启 `bluetoothd` 并拖住设置页。

### 5.2 配对与密钥持久化

- 经典配对使用 HCI `Link Key Request Reply`、IO Capability、User Confirmation、Passkey、Authentication 和 Set Connection Encryption；LE 使用 SMP、LTK/IRK 与地址解析。协议在 `bluetoothd`，内核只转发完整 ACL/事件，不对 Link Key 内容做解释。
- `bluetoothd` 的密钥路径是 `/Library/Preferences/Bluetooth/<BD_ADDR>.key` 形式；K90 的可写 Data 卷必须保留该目录。`init_mount.inc` 只需确保 `/private/var` 可写与 `mobile` 目录存在，不在内核伪造密钥文件。
- `bluetoothd` 的 entitlements 包含 `com.apple.keystore.device`、`com.apple.keystore.sik.access`、`com.apple.private.keychain.sysbound` 与 `keychain-access-groups com.apple.bluetooth`；K90 的 `MiniAppleKeyStore` 仍是极简实现。当前 `mkjobs.py` 的 DENY 列表不含 `keybagd`，S33 分析与当前源码在这里存在差异，keybagd 启动边界需要重新核对。配对密钥若走 keychain 路径，可能在这里失败；验收时同时记录密钥文件、keychain 调用和 `bluetoothd` 的 `Link Key Request` 日志，再决定是否需要补 keychain 服务。
- 验收配对后重启同一耳机、键盘或手柄，检查密钥文件仍存在、`bluetoothd` 自动重连、加密恢复、音频／HID 数据恢复。配对失败时记录 `Pairing completed failed`、`Link Key Request` 与 HCI 状态，不把失败归因于地址格式。

### 5.3 A2DP 与 BTAudioHALPlugin

- `BTAudioHALPlugin` 由 `audiomxd` 加载，向 `bluetoothd` 的 `com.apple.BTAudioHALPlugin.xpc` 服务发起连接；`bluetoothd` 已经声明该 Mach 服务。A2DP 设备出现后，`bluetoothd` 建立 AVDTP 信令与媒体通道，`BTAudioHALPlugin` 发布 CoreAudio 设备。
- `BTAudioHALPlugin` 字符串包含 `com.apple.bluetooth.AudioPipe`、`AudioSkywalkPipe`、`AudioSkywalkServerPipe`、`A2DPAudioDevice`、`SCO` 与 `LC3`。`bluetoothd` 也导入 `os_nexus_controller_register_provider` 与 `os_channel_*`，说明 `AudioPipe` 是 `bluetoothd` 用户态注册的 nexus，不需要新增内核音频 nexus。
- 验收时先确认 `audiomxd` 已加载 `BTAudioHALPlugin`，再确认 `com.apple.BTAudioHALPlugin.xpc` 连接建立，最后检查 `AVDTP_Start`、`A2DPActive` 与 `AudioPipe` 是否出现。若插件未加载，先修 HAL 插件装载与 `audiomxd` 作业，不把问题归到 UART。
- `AnnibaleAudio.driver` 继续服务内置扬声器；`BTAudioHALPlugin` 作为同一 HAL 目录的 sibling 加载。两者同时存在时，A2DP 路由应出现在 CoreAudio 的设备列表，而内置扬声器仍可回退。

### 5.4 HFP/SCO 与 LE Audio

- HFP 的 SCO 数据走 H4 `0x03`，与 ACL 共用 UART。第一阶段保留当前 `bt_ring_fill()` 的 SCO 边界处理，增加 SCO 的 TX/RX 计数与优先级；SCO 帧不能被 ACL 大包长期挡住，否则通话会有断续。
- `bluetoothd` 的 `SCOBufferSizeControl`、`sco init failed`、`SCO write failed` 和 `ScoActive` 是验收日志点。通话测试需要外部对端和用户同意，文档只定义验收步骤。
- LE Audio 使用 H4 `0x05` ISO、`bluetoothaudiod`、`LC3` 与 BTAudioHALPlugin 的 LEA 路径。当前内核不识别 ISO 类型，第一阶段不把 LE Audio 混入 A2DP 验收；后续单独增加 ISO 帧、ISO 会话和 `bluetoothaudiod` 测试。

## 6. 关键风险与待确认

| 风险 | 当前观察 | 影响 | 处理 |
|---|---|---|---|
| 会话重启后 H4 解析器残留 | `annibale_bt_ios.c:164-165` 的 `h4_type`、`h4_hdr_pos`、`h4_rem` 是静态变量，`btsk_connected()` 在 `annibale_bt_ios.c:319-327` 不清空 | 旧会话半帧会让新会话读到错位字节，出现 `unknown packet type received 0` 或 `STATUS 129` | 增加 generation 与 parser reset；新 channel 连接时丢弃旧帧，不依赖 `bluetoothd` 重发 HCI Reset |
| RX 帧边界未保证 | `btsk_sync_rx()` 在 `annibale_bt_ios.c:445` 只按 `MIN(btsk_bufsz, 1024)` 取数据 | 一个 slot 可能带半帧或两帧，`bluetoothd` 的 H4 解析可能批量丢失命令完成事件 | 每个 slot 交付一个完整 H4 帧；大帧按 MTU 拆分并保持连续 |
| TX 只取第一个 buflet | `btsk_sync_tx()` 在 `annibale_bt_ios.c:399` 只读 `kern_packet_get_next_buflet(ph, NULL)` | 多 buflet 的 HCI 命令或 ACL 会丢尾部 | 遍历 packet 的全部 buflet，合并为完整 H4 帧后再写入 |
| TX 持锁时间过长 | `annibale_bt_ios.c` 的 `bt_ios_put()` 在 `bt_ring_lock` 内调用最多 1 秒的 `annibale_bt_uart_write()`；`annibale_bt_uart.c:598` 设置 deadline，`:615` 在等待中轮询 RX | RX 在长写期间不能入队，4 KiB UART 暂存可能被填满 | 把 UART 写入移到独立 TX 队列／pump；写期间继续 drain RX，锁只保护队列索引 |
| IOKit 传输属性不完整 | `AnnibaleBT.cpp` 只发布字符串 `transport=uart`／`BluetoothTransport=uart`，没有数值 `transport-encoding`／`transport-speed`；当前由 `H4:POSIX` 环境变量补足 | 去掉环境变量或改测 `H4BC` 时，`bluetoothd` 可能选不到正确传输 | 保留 `H4:POSIX` 作为当前路径；增补数值属性时按 UniXNU 的 `transport-encoding`／`transport-speed` 语义并单独验收 |
| 115200 默认值 | `annibale_bt_hci.c:589-591` 的 `select_download_rate()` 只有 `bt_baud=3000000` 才切速 | A2DP 无法承载；当前默认轮次只能验证 BLE 与控制面 | 把 3 Mbaud 作为 `bt=4` 默认，保留 115200 回退；状态里记录实际 `baud` |
| 3 Mbaud 切速确认超时 | `btearc1` 轮在 `0xfc48` 后等待旧速率完成事件超时，主机仍读到 115200，控制器实际速率未知 | 切速可能没有完成，A2DP 仍按低速链路运行 | 按 H4 帧长度接收 `0xfc48` 完成事件；记录切换前后 `bt_uart_baud`、CTS 与 RX 计数；失败回退 115200 |
| 厂商应答统一 16 字节 | `bt_answer_vendor()` 在 `annibale_bt_ios.c:770-880` 对 `(packet[2] & 0xfc) == 0xfc` 返回固定长度 | 部分厂商命令的解析器可能读到错的长度或伪造字段 | 按 23G90 命令表建立 `bt_hci_quirk` 表，先覆盖初始化、扫描和设备管理命令 |
| 控制 socket 选项被忽略 | `bt_kctl_setopt()` 在 `annibale_bt_ios.c:615-625` 对所有选项返回 0，不校验 channel spec 或 termios | `bluetoothd` 的 slot 数量、缓冲大小或流控请求可能没有生效，A2DP 时表现为吞吐不足或队列阻塞 | 处理 `0x800c5414` 与 `0x80487414`，校验 8N1、RTS/CTS、速率；不支持的选项返回 `ENOTSUP` |
| 1100 字节 socket 上限 | `bt_kctl_send()` 在 `annibale_bt_ios.c:597` 使用固定 1100 字节栈缓冲 | 协商出更大 ACL MTU 时 `EMSGSIZE` | 按 `bt_acl_mtu` 分配固定池；`Read Buffer Size` 协商后更新上限 |
| `BTAudioHALPlugin` 未建链 | 插件与 Mach 服务都在系统盘，运行期加载与 XPC 连接未验证 | A2DP 流可能停在 AVDTP OPEN，没有音频设备 | 先验证插件装载与 XPC 服务，再验证 A2DP；不先改 HCI |
| 配对密钥持久化未验证 | `bluetoothd` 同时依赖 `/Library/Preferences/Bluetooth` 文件与 keychain entitlement，K90 的 `MiniAppleKeyStore` 仍是极简实现，keybagd 边界也未核对 | 配对可能完成但重启后丢失密钥，或 `Link Key Request` 返回失败 | 同时记录密钥文件、keychain 调用与 `Link Key Request`；先验证文件路径，再决定是否补 keychain 服务 |
| 电源节点缺失 | K90 只创建 UART 相关节点；HakiOS 文档记录 `bluetoothd` 会打开 `/dev/btwake`、`/dev/btreset`、`/dev/btpoweroff` | 蓝牙关闭、低功耗与复位路径可能不完整 | 静态核对 23G90 的 open 路径；缺失时提供受限空实现或接 `AnnibaleBT` 电源状态机 |
| 初始化失败后的重试 | 23G90 在 `result=1` 后继续请求启动 | 控制器不可用时周期性唤醒 | 继续验证失败时设置的响应和长期功耗 |
| 3 Mbaud 短应答 | 历史轮次在切速后出现 7 字节应答缺尾、板号与 NVM 短包 | 切速后初始化或音频传输失败 | 保持单字符 RX packing；按 H4 长度等待完整帧；失败回退 115200 并记录 |
| ROM 握手偶发失败 | 已捕获控制器转储，复位后恢复 | 首次查询超时会延迟启动 | 核对按原厂设备树设置引脚后是否仍有转储 |
| LE Audio ISO 缺失 | `bt_ring_fill()` 只识别 `0x02/0x03/0x04` | LE Audio 无法开始 | 单列 ISO 阶段，先完成 A2DP/HFP |

## 7. 分阶段实现

| 阶段 | 内容 | 文件与边界 | 完成判据 |
|---|---|---|---|
| 0. 契约核对（只读） | 23G90 `bluetoothd` 的 `H4:POSIX` 路径、厂商命令表、A2DP/HAL 服务、配对日志与 3 Mbaud 短应答 | 现有二进制、`annibale_bt_ios.c`、`annibale_bt_uart.c`、`BTAudioHALPlugin` | 形成命令表与日志判据；不改代码 |
| 1. 传输层帧队列 | TX/RX 帧描述符、会话代次、完整 H4 帧、buflet 遍历、1100 上限修正 | `annibale_bt_ios.c` 拆出 `annibale_bt_ring.c`／`.h`；新增宿主测试 | H4 分包、ACL/SCO/ISO 边界、ring 满、会话重启、buflet 组合全部通过 |
| 2. 速率与启动 | 3 Mbaud 默认、115200 回退、`btstat`、ROM 失败记录 | `annibale_bt_uart.c`、`annibale_bt_hci.c`、`package.py`／`cycle.py` 启动参数 | 10 次冷启动有完整 `bt_ready`，切速成功；失败轮回退 115200 且状态可见 |
| 3. 配对与重连 | Classic Link Key、LE SMP、密钥目录、重启重连、设置页配对 | `bluetoothd` 打包、`var.skel.extra`、`mkjobs.py` 断言 | 键盘／耳机配对成功，重启后自动重连并加密 |
| 4. A2DP 与 HFP | AVDTP、BTAudioHALPlugin、AudioPipe、SCO 边界、音频路由 | 用户态 HAL 与 `audiomxd` 作业，不改 A2DP 协议 | A2DP 连续播放与 HFP 通话通过；`btstat` 无丢帧、无 `STATUS 129` |
| 5. LE Audio（可选） | H4 ISO、`bluetoothaudiod`、LC3、LEA 路由 | `annibale_bt_ios.c`、`bluetoothaudiod.plist`、BTAudioHALPlugin | LE Audio 设备可连接、路由与播放；单独归档 |

## 8. 验收标准

### 8.1 宿主与静态检查

- 宿主单测覆盖 H4 命令、事件、ACL、SCO、ISO 的完整帧与分包输入；覆盖 `bt_ring_peek` 跨界、ring 满、重试、会话 generation、buflet 组合与 1100 字节以上 packet。
- `bt_uart` 模型覆盖 115200 与 3000000、16/32 过采样、短应答、RFR、CTS、TX deadline、RX overrun 与切速回滚。
- `bluetoothd`／`BTAudioHALPlugin` 静态检查确认 `BT_HCI_TRANSPORT`、`BT_CHIP`、`com.apple.BTAudioHALPlugin.xpc`、`AudioPipe` 与 `/Library/Preferences/Bluetooth` 路径和 23G90 一致。

### 8.2 真机分层

| 层级 | 观测 | 通过标准 |
|---|---|---|
| 启动 | `kern.annibale.bt_ready`、`btstat`、`bt: uart` 日志 | 控制器完成固件、NVM 与 HCI Reset；`baud` 为 3000000 或经回退明确为 115200；无 `uart tx deadline` |
| 控制面 | `bluetoothd` pid、`Stack initialization complete`、`HCI Transport is set to H4` | 单 pid 存活，无 `QueueHang`、无 `bounceExit`、无设置页同步等待 |
| BLE | LE 广播、`locationd` 扫描、CoreBluetooth 设备 | 扫描持续，`btstat` 的 `bad_h4=0`、`rx_dropped=0`，无 `unknown packet type` |
| 经典配对 | HCI Link Key、IO Capability、Authentication、Encryption、密钥文件 | 配对完成、重启自动重连、加密生效 |
| A2DP | `AVDTP_Register`、`AVDTP_Start`、`A2DPActive`、`BTAudioHALPlugin` XPC、`AudioSkywalkPipe` | 耳机出现在 CoreAudio 路由；连续播放 30 分钟，无断流、无 `btstat` 丢帧、无 `STATUS 129` |
| HFP/SCO | `SCOBufferSizeControl`、`ScoActive`、`SCO write/read` | 通话建立、双向音频、挂断释放；无 `sco init failed` |
| 电源与共存 | Wi-Fi 在线、BT 同时工作、锁屏与唤醒 | 2.4 GHz Wi-Fi 仍可连接；无明显 UART 溢出；蓝牙关闭后不再持续占用 |

音频播放与振动测试按工作区约束在用户明确同意后进行，播放从低音量开始，测试结束清理媒体进程。

## 9. 实施规格（可直接照单执行）

### 9.1 代码基线与宿主测试

- 本节以 `hackios-xnu-kernel` 当前 HEAD `4aae580f` 和 `hackios-xnu-userland` 当前 HEAD `e01ea0a` 为基线；两个子模块工作树里有其他任务的未提交改动，编码前先按文件核对，不把无关改动带入蓝牙提交。
- 现有五个蓝牙宿主脚本在本轮静态复核中全部成功：`test-bt-hci-event.py`、`test-bt-startup-event.py`、`test-bt-uart-fifo.py`、`test-bt-startup-state.py`、`test-bt-download-rate.py`。前两个覆盖 H4 事件重组与 0xfc48；后三个覆盖 GENI FIFO、启动失败状态和下载速率。
- 现有测试不覆盖 `btsk_sync_tx()`、`btsk_sync_rx()` 的真实 Skywalk slot 行为，也不覆盖控制 socket 的 `0x800c5414`、`0x80487414`、`0x400c5413`、`0x40105412`、`0x40487413`。新增测试必须补这五条契约。

### 9.2 文件边界与构建清单

| 文件 | 保留职责 | 目标改动 |
|---|---|---|
| `xnu/files/bsd/dev/annibale/annibale_bt_ring.h` | 新增内部契约 | 声明 `bt_frame_ref`、`bt_frame_ring`、`bt_ring_*`、`bt_h4_*` 和 `bt_host_*` |
| `xnu/files/bsd/dev/annibale/annibale_bt_ring.c` | 新增 | H4 分帧、接收队列、发送队列、厂商应答表、会话代次 |
| `xnu/files/bsd/dev/annibale/annibale_bt_ios.c` | cdev、控制 socket、Skywalk、pump | 只保留传输适配和生命周期，调用 `bt_ring_*`，目标不超过 850 行 |
| `xnu/files/bsd/dev/annibale/annibale_bt_uart.c` | SE14 寄存器与 FIFO | 增加非阻塞 TX chunk、CTS 读取、RX 直接交给 ring parser 的入口 |
| `xnu/files/bsd/dev/annibale/annibale_bt_hci.c` | 上电、固件、HCI Reset | 只增加速率策略和状态导出，不搬入运行期队列 |
| `xnu/files/bsd/dev/annibale/annibale_bt_private.h` | 共享常量与原型 | 增加 `BT_UART_RX_BYTES`、速率状态和 worker 原型 |
| `xnu/files/iokit/Kernel/AnnibaleBT.cpp` | IOKit 服务 | 增加数值传输属性、电源状态入口和地址一致性检查 |
| `tools/k90auto/package.py` | 打包 | 保留原始 `KeepAlive`，按阶段加入 `bluetoothaudiod` 和 HAL 作业断言 |

`annibale_bt_ring.c` 必须加入 `xnu26/patches/04-bsd%conf%files.patch`，位置紧接 `annibale_bt_ios.c` 的现有行：

```text
+bsd/dev/annibale/annibale_bt_ring.c		standard
```

新增 `.c` 文件后，`xnu26/build-macos.sh` 的构建日志必须显示该文件被编译；只改头文件不会进入内核镜像。

`xnu26/build-macos.sh` 不会重新应用 `xnu26/patches`，因此还要在实际使用的 `xnu-src/xnu-12377.121.6/bsd/conf/files` 中加入同一行，或先按 `xnu26/apply.sh` 重建构建树。只改补丁文件而不同步当前构建树，本次构建不会编入 `annibale_bt_ring.c`。

### 9.3 队列与内存契约

```c
#define BT_RX_BYTES       (128u << 10)
#define BT_TX_BYTES       (128u << 10)
#define BT_STAGE_BYTES    (5u + 0xffffu)
#define BT_FRAME_SLOTS    512u
#define BT_UART_RX_BYTES  16384u
#define BT_UART_TX_CHUNK  64u

enum bt_frame_type {
	BT_FRAME_COMMAND = 1,
	BT_FRAME_ACL     = 2,
	BT_FRAME_SCO     = 3,
	BT_FRAME_EVENT   = 4,
	BT_FRAME_ISO     = 5,
};

struct bt_frame_ref {
	uint32_t offset;
	uint32_t length;
	uint8_t  type;
	uint8_t  flags;
	uint16_t reserved;
	uint32_t generation;
};

struct bt_frame_ring {
	uint8_t *bytes;
	uint32_t bytes_in;
	uint32_t bytes_out;
	struct bt_frame_ref slots[BT_FRAME_SLOTS];
	uint32_t head;
	uint32_t tail;
	uint32_t high_water;
	uint32_t dropped;
};

struct bt_h4_parser {
	uint8_t  stage[BT_STAGE_BYTES];
	uint32_t length;
	uint32_t total;
	uint8_t  type;
	uint32_t generation;
};

struct bt_ring_cursor {
	uint32_t frame_offset;
	uint32_t frame_length;
	uint32_t frame_generation;
	bool     active;
};
```

- 接收队列保存完整帧，不保存字节流。`bt_ring_push()` 接收一个完整 H4 帧；队列满时返回 `-ENOBUFS`，调用方保留当前帧并停止从 UART 取新字节。
- `bytes_in`、`bytes_out` 使用单调递增计数，索引用 `% BT_RX_BYTES`；`bt_frame_ref.length` 覆盖跨环尾的帧，读取按两段复制。
- `BT_STAGE_BYTES` 固定为 `5 + 0xffff`，覆盖最大 ACL；ISO 使用 14 位长度，解析上限为 `0x3fff`。不从内核堆为单个包分配内存。
- `BT_UART_RX_BYTES` 从 4096 提升到 16384，3 Mbaud 下给 worker 留出约 43 ms 的排空窗口；如果仍出现 `rx_fifo_overruns`，按 §9.12 的阈值再评估 DMA。
- 接收环和发送环各 128 KiB，共 256 KiB；加 64 KiB staging 和描述符，约 330 KiB。该容量是固定上限，不随连接数增长。
- 所有计数使用原子写或 `bt_ring_lock`；`high_water` 只在入队时更新，读取时不回退。

### 9.4 H4 分帧规则

| H4 类型 | 类型字节后的头 | 完整长度 | 上限 | 处理 |
|---|---|---:|---:|---|
| Command `0x01` | 2 字节 opcode + 1 字节 plen | `4 + plen` | 259 | 完整命令交给本地应答表或 TX 队列 |
| ACL `0x02` | 2 字节 handle/flags + 2 字节 length | `5 + length` | 65540 | handle `0x2edc` 的 SoC log 丢弃，其他交给 RX 队列 |
| SCO `0x03` | 2 字节 handle/flags + 1 字节 length | `4 + length` | 259 | 按完整帧优先处理，不能与 ACL 正文混排 |
| Event `0x04` | 1 字节 event code + 1 字节 plen | `3 + plen` | 258 | `0x0e/0x0f` 用于速率状态，其他直接交给 RX |
| ISO `0x05` | 2 字节 handle/flags + 2 字节 length | `5 + (length & 0x3fff)` | 16388 | 第一阶段不接收，返回 `bad_h4`；LE Audio 阶段启用 |

解析顺序必须固定为“类型 → 头 → 正文 → 完整帧提交”。在类型字节处遇到 `0xfc`、`0xfd`、`0xfe` 时按 IBS 处理；`0xfd` 回写 `0xfc`。其他非 1～5 字节计数 `bad_h4` 并丢弃一个字节，不能把后续字节当作新帧继续解析。

### 9.5 内部接口

```c
errno_t bt_ring_init(void);
void bt_ring_fini(void);
void bt_ring_reset(uint32_t generation);
errno_t bt_ring_push(enum bt_frame_type type, uint8_t flags,
    const uint8_t *data, uint32_t length, uint32_t generation);
bool bt_ring_peek(const struct bt_frame_ref **ref);
errno_t bt_ring_read(struct bt_ring_cursor *cursor, void *dst,
    uint32_t capacity, uint32_t *copied, bool *complete);

errno_t bt_h4_ingest(struct bt_h4_parser *parser, const uint8_t *data,
    uint32_t length, uint32_t generation, uint32_t *consumed);
errno_t bt_host_ingest(const uint8_t *data, uint32_t length,
    uint32_t generation, uint32_t *consumed);

errno_t bt_tx_enqueue(enum bt_frame_type type, const uint8_t *data,
    uint32_t length, uint32_t generation);
bool bt_tx_peek(uint8_t *dst, uint32_t capacity, uint32_t *copied);
void bt_tx_consume(uint32_t length);
void bt_tx_reset(uint32_t generation);

void bt_stats_init(void);
void bt_stats_get(char *buf, size_t size);
```

- `bt_ring_push()` 不解析字节，只校验 `length <= BT_STAGE_BYTES` 和 `type` 合法；写入失败返回 `-ENOBUFS`。
- 所有 `data` 的第一字节必须是 H4 类型，`length` 包含类型字节；`bt_tx_enqueue()` 和 `bt_ring_push()` 都按完整 H4 帧处理。
- `bt_ring_peek()` 只看队首描述符，不复制数据；调用方必须持 `bt_ring_lock` 或在锁内复制描述符；代次不匹配时由调用方丢弃该描述符。
- `bt_ring_read()` 允许一个 Skywalk slot 只取一帧的一部分；只有 `complete=true` 时 `bytes_out` 前进并弹出描述符。
- `bt_h4_ingest()` 接收 UART 字节，返回已消费的字节数；staging 已满且没有完整帧时返回 `-EOVERFLOW`，不消费剩余字节。
- `bt_host_ingest()` 接收 iOS 写入的命令或 ACL 字节流，使用独立的 `bt_h4_parser` 保存半包；完整命令先过本地应答表，完整 ACL 进入 TX 队列。
- `bt_tx_enqueue()` 在 TX 环满时返回 `-ENOBUFS`；`bt_tx_peek()` 允许按 `BT_UART_TX_CHUNK` 取数据，避免一次写 65 KiB。

`bt_stats_get()` 的文本格式固定为空格分隔的 `key=value`，至少包含：

```text
ready=%d ended=%d baud=%u baud_cap=%u baud_error=%d session=%u tx_frames=%u rx_frames=%u tx_dropped=%u rx_dropped=%u bad_h4=%u tx_bad=%u ring_high_water=%u uart_rx_overruns=%u acl_in=%u acl_out=%u sco_in=%u sco_out=%u vendor_answered=%u last_hci_error=%d
```

### 9.6 Worker、锁与收发状态

`bt_ring_lock` 只保护所有队列索引和描述符，`bt_uart_lock` 只保护 GENI 寄存器与 UART 软件状态。两把锁不嵌套：先取 `bt_uart_lock` 完成 UART 访问并释放，再取 `bt_ring_lock` 更新队列；反向路径同样分段。任何持锁路径都不得睡眠，现有 `bt_uart_send_locked()` 的“持 ring 锁等待 1 秒 UART”要删除或改为 worker 队列提交。

```text
bt_worker:
    loop:
        uart_lock
        n = annibale_bt_uart_poll()
        copy UART bytes to local chunk
        uart_unlock
        bt_h4_ingest(chunk, n)
        if parser complete:
            bt_ring_push(...)
        while tx queue has data:
            take <= BT_UART_TX_CHUNK
            uart_lock
            written = annibale_bt_uart_write_some(chunk, deadline)
            uart_unlock
            if written != length: keep remainder and break
        wait_on_irq_or_timeout(high ? 2 ms : 20 ms)
```

- `btsk_sync_tx()` 只做“读完整 packet → `bt_tx_enqueue()` → 推进 slot”；TX 的 UART 等待在 worker 中完成，不从 Skywalk 回调里睡眠。
- `btsk_sync_rx()` 只做“分配 pbuflet → `bt_ring_read()` 到 slot → attach/finalize”；没有可读帧时不分配 pbuflet。
- `annibale_bt_uart_write_some()` 只尝试填当前 FIFO 深度，返回本轮写入的字节数；`annibale_bt_uart_write()` 保留给启动阶段和单字节唤醒。
- `btsk_sync_tx()` 遇到多 buflet 时使用 `kern_packet_get_data_length()` 取得总长度，遍历 `kern_packet_get_next_buflet()`，按 buflet 顺序复制到发送 staging；不能用第一个 buflet 的长度代表整个 packet。
- `bt_tx_peek()` 只返回原始 H4 字节；帧跨 TX 环尾时按两段复制，`bt_tx_consume()` 只在 worker 已完整写出该帧后调用。
- `btsk_sync_tx()` 遇到无效 H4 类型、超过 `BT_STAGE_BYTES` 或 buflet 不连续时，记录 `tx_bad`，推进并丢弃该 slot；TX 队列满时返回 `ENOBUFS` 且不推进 slot，让 Skywalk 保有重试机会。
- `btsk_sync_rx()` 的 `bt_ring_cursor` 存在 channel 会话中，不放在全局静态变量；旧 channel 的 cursor 不影响新 channel。
- `bt_worker` 遇到 UART TX 连续三次没有进展时设置 `bt_fatal=EIO`，清空 TX 队列，标记 `bt_ended`，让 `bluetoothd` 通过 `ENXIO` 重新初始化；不能静默丢掉一条 HCI Command。

### 9.7 速率状态机

`bt=4` 的默认策略改为 3 Mbaud，`bt_baud=115200` 是显式回退。状态只允许以下四条路径：

| 当前状态 | 动作 | 成功条件 | 失败处理 |
|---|---|---|---|
| `115200` | 发送 `01 48 fc 01 0e` | `annibale_bt_uart_write()` 成功 | 保持 115200，继续启动，状态 `baud_cap=115200` |
| `SWITCHING` | 等 5 ms，调用 `annibale_bt_uart_set_baud(3000000)` | S6 时钟与 divider 校验通过 | 回到 115200，状态 `baud_error=-EIO` |
| `3000000` | 等 `0xfc48` Command Complete，最多 2 s | 事件状态 0，且 EDL/版本读回一致 | 回到 115200 再读版本；仍失败则 `bt_ended` |
| `FALLBACK` | 用 115200 继续初始化和 NVM tag 17 | 版本、NVM、HCI Reset 全通过 | 失败则 `bt_ended=1`，A2DP 能力上报为不可用 |

具体顺序：

1. `annibale_bt_uart_flow_control(false)`，保持 RFR 关闭。
2. 在 115200 发送 `0xfc48`，参数为 `QCA_BAUDRATE_3000000 = 0x0e`。
3. 等 5 ms，调用 `annibale_bt_uart_set_baud(3000000)`。
4. 恢复 `flow_control(true)`，按 H4 长度接收 `0xfc48` 的 Command Complete 或 Command Status。
5. 发送 EDL Version 请求，确认 `chip.soc`、`chip.rom` 未变化。
6. 任何一步失败都记录切换前后的 `bt_uart_baud`、CTS 和 RX 计数；回退路径不得再次发送 3 Mbaud 切换命令。

`NVM tag 17` 的第二个字节继续由 `annibale_bt_uart_get_baud()` 决定：115200 写 `0x00`，3000000 写 `0x0e`。`btstat` 至少暴露 `baud`、`baud_cap`、`baud_error`、`switch_count`。

### 9.8 HCI 本地应答表

应答表放在 `annibale_bt_ring.c`，每行明确操作码、动作、返回长度和固定字段。生产表先按以下值实现：

| 操作码 | 动作 | 完整 H4 应答 |
|---|---|---|
| `0x0c5a` Write Erroneous Data Reporting | 本地应答 | `04 0e 05 01 5a 0c 00 00` |
| `0x0c5b` Read Erroneous Data Reporting | 本地应答 | `04 0e 04 01 5b 0c 00` |
| `0x204a` LE Read Periodic Advertiser List Size | 本地应答 | `04 0e 05 01 4a 20 00 00` |
| `0xfc06` Write BD_ADDR | 本地成功 | `04 0e 04 01 06 fc 00`，应答前核对 `AnnibaleBTGetAddress()` |
| `0xfe44` Set Random Seed | 本地成功 | `04 0e 04 01 44 fe 00` |
| `0xff0b` Init Done | 本地成功 | `04 0e 04 01 0b ff 00` |
| `0xfc48` Set Baud Rate | 真实下发并切速 | 按 §9.7 的完成事件返回；失败合成 `04 0f 04 00 01 48 fc` |
| `Read Local Supported Commands` 事件 | 保留芯片原始事件 | 在 octet 18 置 `0x0c`，只在完整事件进入 RX 队列前修改 |
| 其他 `0xfcxx` | 默认透传 | 不构造伪成功；若芯片拒绝，让真实 Command Status 进入 RX |

实现要求：

- `bt_hci_local_reply()` 只接受完整命令帧，`n == 4 + plen`；长度不符返回 0，按普通命令透传。
- `0xfc48` 不经过通用应答表，使用独立函数 `bt_baud_switch_command()`，避免状态机与表项互相覆盖。
- `Read Local Supported Commands` 的补丁必须校验完整前缀 `04 0e 44 01 02 10 00`，偏移为 `7 + 18`，只在长度为 `3 + 0x44` 且字节匹配时执行。
- 所有本地应答进入 RX 队列时带 `BT_FRAME_LOCAL`，不计入 UART RX 字节，也不触发 TX 唤醒。
- `bt_short`、`bt_fake`、`bt_vsc` 保留为诊断参数；生产默认值不依赖这些参数才能完成初始化。

### 9.9 控制 socket、Skywalk 与字符设备

UniXNU 的 `qbt_transport.c` 给出可执行的选项契约，K90 当前只处理了 `0x5412`。目标实现如下：

| 方向 | 选项 | 长度 | 行为 |
|---|---|---:|---|
| getsockopt | `0x40105412` | 16 | 返回 16 字节 nexus UUID；未建 provider 返回 `ENXIO` |
| getsockopt | `0x400c5413` | 12 | 返回 `uint32_t spec[3]`，默认 `{2048,16,16}` |
| getsockopt | `0x40487413` | `sizeof(struct bt_termios64)` | 返回 8N1、RTS/CTS、当前速率 |
| setsockopt | `0x800c5414` | 12 | 校验 `spec[0]` 为 2 的幂且不超过 4096，`spec[1]`、`spec[2]` 为 1～512；重建 provider instance |
| setsockopt | `0x80487414` | `sizeof(struct bt_termios64)` | 校验 8N1、RTS/CTS、速率等于当前 boot rate；不支持返回 `EINVAL` |

`struct bt_termios64` 按 UniXNU 的布局实现：`iflag/oflag/cflag/lflag` 四个 `uint64_t`，20 字节 `cc`，`pad`，`ispeed/ospeed` 两个 `uint64_t`。默认 cflag 使用 `0x300 | 0x800 | 0x8000 | 0x10000 | 0x20000`，对应 8N1、CREAD 与 RTS/CTS。

Skywalk provider 创建时显式设置三项属性，不再依赖默认值：

```c
kern_nexus_attr_set(attr, NEXUS_ATTR_SLOT_BUF_SIZE, 2048);
kern_nexus_attr_set(attr, NEXUS_ATTR_TX_SLOTS, 16);
kern_nexus_attr_set(attr, NEXUS_ATTR_RX_SLOTS, 16);
```

字符设备 `/dev/uart.bluetooth`、`/dev/cu.bluetooth`、`/dev/bt_h4` 的 `bt_dev_ioctl()` 使用同一套 termios 校验，并补 `FIONREAD`、`TIOCMGET`、`TIOCMSET`。`TIOCMGET` 从 `SE_GENI_IOS` 的 CTS 位返回，不能始终返回 0。字符设备和控制 socket 共用接收队列时，`bt_consumer` 只允许一个读者；第二个读者返回 `EBUSY`。

### 9.10 IOKit、launchd 与打包

- `AnnibaleBT.cpp` 增加 32 位数值属性 `transport-encoding=1` 和 `transport-speed=3000000`，保留 `transport=uart` 与 `BluetoothTransport=uart`；`local-mac-address`、`bluetooth-mac`、`Local-BD-ADDR` 保持三份同值。`bt=4` 交接后 `AnnibaleBTSetPowerState(true)`；失败路径设置 false。
- `com.apple.bluetoothd.plist` 不把原始 `KeepAlive` 字典替换成 `true`。打包只改 `ProgramArguments` 和 `EnvironmentVariables`，并设置 `ThrottleInterval=10`；原始字典是 `SuccessfulExit=false`，保留它可避免初始化失败时的短周期重启。
- 环境变量先写 `BT_HCI_TRANSPORT=H4:POSIX`、`BT_CHIP=ACI BT`；`OS_ACTIVITY_DT_MODE=YES` 只用于调试轮次。新增 IOKit 数值属性后先用“去掉 `BT_HCI_TRANSPORT`”的对照轮验证，确认 `bluetoothd` 选择同一 H4/POSIX 路径。
- 通过 `ios-state.py ROUND_DIR --bluetooth` 核对 `bt_ready`、`bt_ended` 和进程状态。验证失败分支时检查 `bluetoothd` 的启动请求间隔和 PID。
- A2DP/HFP 阶段需要 `BLUETOOTH=1` 与 `AUDIO=1`：`bluetooth` 作业放行，`audio` 与 `audiomxd` 保持可用，`/lib/AnnibaleAudio.driver` 只覆盖自己的插件，不替换 `/System/Library/Audio/Plug-Ins/HAL`。
- LE Audio 阶段才加入 `bluetoothaudiod`：复制到 `/annibale/bin/bluetoothaudiod`，把作业指向该路径，并把 `bluetoothaudiod` 加入 `REST_TRIAL`。A2DP/HFP 阶段不启用该作业，避免在没有 ISO 支持时制造额外故障面。

`package.py` 的 `com.apple.bluetoothd.plist` 分支按以下顺序改，删除现有 `job["KeepAlive"] = True`：

```python
job["ProgramArguments"] = ["/annibale/bin/bluetoothd"]
job.pop("Program", None)
job.setdefault("ThrottleInterval", 10)
env = job.setdefault("EnvironmentVariables", {})
env.setdefault("BT_HCI_TRANSPORT", "H4:POSIX")
env.setdefault("BT_CHIP", "ACI BT")
```

### 9.11 配对、密钥与 A2DP 验收点

- 配对状态机仍由 `bluetoothd` 执行。内核验收只检查 HCI 命令、事件和 ACL 的完整性：`0x040b/0x040c` Link Key Request Reply，`0x042b/0x042c` IO Capability，`0x042d/0x042e` User Confirmation，`0x042f/0x0430` Passkey，`0x0433/0x0434` Authentication 与 Set Connection Encryption。
- 配对成功后检查 `/private/var/mobile/Library/Preferences/Bluetooth/*.key`；路径不存在时记录实际 `bluetoothd` 错误，不能把失败归到 UART。重启后检查同一设备的自动重连与加密状态。
- 如果 `bluetoothd` 通过 keychain 保存密钥，检查 `com.apple.keystore.device`、`com.apple.keystore.sik.access`、`com.apple.private.keychain.sysbound` 和 `keychain-access-groups com.apple.bluetooth` 的调用；`MiniAppleKeyStore` 未实现的选择器记录为独立缺口。
- A2DP 的验收点是 `BTAudioHALPlugin` 由 `audiomxd` 加载、`com.apple.BTAudioHALPlugin.xpc` 建链、`BTAudioMsgIdPublish`/`BTAudioMsgIdStartAudio`/`BTAudioMsgIdTransportReady` 出现，以及 `AudioSkywalkPipe` 的读循环运行。
- 插件 Info.plist 的 `AudioServerPlugIn_MachServices` 包含九个服务：`com.apple.BTAudioHALPlugin.xpc`、`com.apple.BTAudioHALPluginAccessories`、`com.apple.AudioAccessoryCommunication.xpc`、`com.apple.BTLEAudioController.xpc`、`com.apple.BTServer`、`com.apple.BTServer.le`、`com.apple.server.bluetooth.le.att.xpc`、`com.apple.awdd`、`com.apple.BluetoothServices`。任一服务未声明都要先修 HAL 加载或系统盘资源，不能改 HCI 参数掩盖。
- A2DP 播放时记录 `AVDTP_Start`、`A2DPActive`、`BTAudioMsgPropertyCodec`、`BTAudioMsgPropertyBitpool`、`BTAudioMsgPropertyFrameLen` 和 `AudioSkywalkPipeReadLoop`；HFP 记录 `SCOBufferSizeControl`、`ScoActive`、`SCO write/read`。

### 9.12 测试、构建与验收门

宿主测试命令如下，新增 `annibale_bt_ring.c` 后这五条仍应成功，并新增 `test-bt-ring.py`、`test-bt-skywalk.py`、`test-bt-quirk.py`、`test-bt-baud-state.py`：

```sh
python3 hackios-xnu-kernel/tools/tests/test-bt-hci-event.py
python3 hackios-xnu-kernel/tools/tests/test-bt-startup-event.py
python3 hackios-xnu-kernel/tools/tests/test-bt-uart-fifo.py
python3 hackios-xnu-kernel/tools/tests/test-bt-startup-state.py
python3 hackios-xnu-kernel/tools/tests/test-bt-download-rate.py
```

新增测试必须覆盖以下输入，不允许只测正常路径：

| 测试 | 必须覆盖的输入 | 通过判据 |
|---|---|---|
| `test-bt-ring.py` | 5 种 H4 类型、跨环尾、最大 ACL 65535、ISO 16383、半帧、非 H4 字节、ring 满、会话代次切换 | 每次只提交完整帧；旧代次帧被清零；`bad_h4` 与 `rx_dropped` 计数符合预期 |
| `test-bt-skywalk.py` | 单 buflet、多 buflet、slot 容量 2048、16 个 slot、TX 队列满、RX 半帧 | `bt_tx_enqueue()` 只接收完整 packet；`bt_ring_read()` 只有 `complete=true` 才推进；`ENOBUFS` 不丢 slot |
| `test-bt-quirk.py` | `0x0c5a/0x0c5b/0x204a/0xfc06/0xfe44/0xff0b/0xfc48`、未知 `0xfcxx`、错误长度 | 已知命令字节精确一致；未知命令透传；长度错误不吞包 |
| `test-bt-baud-state.py` | 115200 默认、3000000 成功、TX 失败、host switch 失败、完成事件超时、版本变化 | 成功路径进入 3000000；失败路径回到 115200 或 `bt_ended`；NVM tag 17 使用实际速率 |
| `test-bt-package.py` | `BLUETOOTH=1/0`、`AUDIO=1/0`、`BT_LE_AUDIO=1/0` | 只改允许项；`KeepAlive` 保留原始字典；A2DP 阶段不误启 `bluetoothaudiod` |

构建与文档检查：

```sh
bash <<'BASH'
source hackios-xnu-kernel/xnu26/env-macos.sh
mkdir -p "$XNU26_ROOT/out"
bash "$XNU26_ROOT/xnu26/build-macos.sh" > "$XNU26_ROOT/out/xnu26-build.log" 2>&1
BASH
(cd hackios-xnu-userland/userland && IOS=../ios26 bash build.sh)
python3 tools/check-docs.py
python3 tools/unwrap_md.py --check docs/plan/2026-12-20-bluetooth-design.md
```

验收顺序固定为：Gate 0 静态契约（本文件）→ Gate 1 宿主测试和内核构建 → Gate 2 BLE 扫描 → Gate 3 经典配对与重启重连 → Gate 4 A2DP 连续播放 → Gate 5 HFP/SCO → Gate 6 LE Audio。每个 Gate 未通过时保留上一版镜像，回退参数为 `bt=3`、`bt_baud=115200` 或 `BLUETOOTH=0`。

### 9.13 失败注入与回滚

- `bt_ready=0`：BlueTool 必须回复失败，`bluetoothd` 不应进入 `QueueHang`；回退到 `bt=3` 的内核 LE 扫描，确认蓝牙服务不再占用 `/dev/uart.bluetooth`。
- `CTS` 卡住：worker 在 3 次无进展后标记 `bt_fatal=EIO`，清空 TX 队列并结束服务；重启后不应留下半帧。
- H4 半帧后重启 `bluetoothd`：新会话 generation 必须丢弃旧解析状态；日志中不得出现旧会话的命令完成事件。
- 3 Mbaud 切换失败：设备继续在 115200 提供 BLE 与控制面，A2DP 路由显式不可用；不得报告“音频已可用”。
- `BTAudioHALPlugin` 未加载：保留 HCI 和 BLE，先修 `audiomxd`/HAL 作业；不得用替换音频管线掩盖插件加载失败。

## 10. 相关文档与实现入口

- 现有启动、H4 与故障轮次记录见 [P5 蓝牙配对与音频根因排查](../analysis/2026-12-01-rca-p5-bluetooth-transport.md)、[蓝牙接入调研](../analysis/2026-11-02-bluetooth-bringup.md) 与 [bluetoothd 配对契约](../analysis/2026-11-30-ro-bluetooth-pairing.md)。
- 当前 UART 与桥接实现见 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_uart.c`、`annibale_bt_hci.c`、`annibale_bt_ios.c` 与 `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBT.cpp`。
- 打包入口见 `tools/k90auto/package.py`、`hackios-xnu-userland/userland/mkjobs.py` 与 `hackios-xnu-userland/userland/src/services/bluetool.c`。
- 上游参考见 [UniXNU QcaBluetooth](https://github.com/UniXNU/QcaBluetooth) 的 `README.md`、`native-ios27.md`、`src/qbt_transport.c`、`src/qbt_geni.c`、`src/qbt_core.c` 与 `userland/BlueTool.c`，以及 [HakiOS Bluetooth 文档](https://github.com/oosexgang/hakios-xnu-kernel/blob/common/Documentation/bluetooth.md)。
