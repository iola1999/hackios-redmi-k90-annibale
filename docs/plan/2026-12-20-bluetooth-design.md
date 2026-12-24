# K90 蓝牙 HCI、配对与 A2DP 接入方案与详细设计（2026-12-20）

2026-12-21 复核，适用 REDMI K90（annibale，WCN7850）、XNU 12377.121.6、iPhone18,3 的 iOS 26.6.2（23G90）。对应[平台待办](../backlog/platform.md) P5、P6、P7。本次查阅源码、构建树、打包目录、原版二进制和历史记录，运行宿主测试。真机结果均来自已有轮次。

**第一步用同一套内核、辅助盘和启动卷对照 115200 与 3000000 baud。** 已有驱动支持这项实验，命令见[第 9 节](#9-真机对照与回退)。先保留当前 H4、POSIX、FIFO 和原版音频服务。3 Mbaud 已完成过系统交接，高速下耳机持续播放和重启重连仍缺结果。

## 1. 实施顺序与决策条件

| 顺序 | 执行内容 | 结果决定下一步 |
|---|---|---|
| 1 | 按第 2、8 节检查输入，按第 9 节启动低速基线。确认控制服务、扫描、配对，记录断开再连接 | 首次 ROM 查询失败查 P6。系统交接成功后再分析配对 |
| 2 | 复用相同载荷，仅覆盖 `bt_baud=3000000`。复查原配件加密重连、媒体路由、播放和停止 | 成功则按第 10 节扩大验收。高速失败按第 3、7 节找第一处异常 |
| 3 | 按第 5 节补齐启动失败、重连和中断处理。缺少区分故障的读数时先加第 7 节统计 | 保持速率与配置不变，逐项做故障注入。只在 TX 等待影响 RX 或音频供给时实施第 6 节异步发送 |
| 4 | 以第 10 节的连续播放、重连、待机和共存结果决定是否把 3 Mbaud 加入内核默认表 | 独立验收 HFP、名称与扫描。LE Audio 另需可接收 ISO 的用户态传输 |

### 1.1 已有结果与边界

- [早期启动与扫描](../analysis/2026-11-02-bluetooth-bringup.md#8-实测2026-11-05)记录了 LE 广播、设置开关和扫描列表。接收到附近设备的广播，只验证接收方向。手机自身可发现性、广播和 HID 输入分别验证。
- [耳机实测第 15、16 节](../analysis/2026-12-01-rca-p5-bluetooth-transport.md#16-候选内核试听与串口速率)记录了 ACL 连接、44.1 kHz SBC、AVDTP START 和 SUSPEND。用户听到断续。`btearc1` 停止通知至对端确认约 275 ms，实际余音时长未知。
- [高速实测第 23 节](../analysis/2026-12-01-rca-p5-bluetooth-transport.md#23-3-mbaud-的短应答和系统交接)记录了高速 RX 单字符打包、7 和 15 字节应答、ROM 身份复核、固件下载、Reset、交接与 Wi-Fi 在线。另一轮在低速首发即失败，未进入切速。
- [P6 第 26 节](../analysis/2026-12-01-rca-p5-bluetooth-transport.md#26-p6-低速握手失败后的蓝牙服务重启)的 `forced` 轮识别到 15 个 QCA 转储事件，WLAN 固件加载前复位后恢复。`paced` 轮耗尽重试后服务仍在重试。`pinsb` 两次采样相隔 179.09 秒，服务 PID 一致。转储触发条件、长期稳定性与失败时设置页响应仍待复测。旧轮次混合统计不能用于估算现版失败率。

### 1.2 带宽预算

`btearc1` 每 14.51 ms 产生 595 B SBC，约 41,006 B/s。8N1 每字节占 10 位。下表仅计算单方向串行传输，未计入 H4、ACL、L2CAP、RTP、流控暂停与调度。

| UART | 理论字节率 | 发送 595 B 至少需要 | 结论 |
|---|---:|---:|---|
| 115200 | 11,520 B/s | 51.65 ms | 对该 SBC 配置每秒至少积压约 29.5 kB，扩大队列只会推迟积压出现 |
| 3000000 | 300,000 B/s | 1.98 ms | 理论容量充足。用真实 UART 完成量、ACL 确认和实际试听判断连续性 |

## 2. 可复核的输入与上游差异

### 2.1 本地版本

复核起点为顶层 `4e73d71`、内核 `9ff16cf3`、用户态 `9bbdfc0`。复核期间用户态更新到 `57d771b`，蓝牙服务和 `mkjobs.py` 在这两版之间无差异。`xnu/files/bsd/dev/annibale/` 的 `annibale_bt_hci.c`、`annibale_bt_uart.c`、`annibale_bt_ios.c`、`annibale_bt_private.h` 与当时本地 `xnu-src/xnu-12377.121.6/bsd/dev/annibale/` 同名文件逐字节一致。下文内核文件相对 `hackios-xnu-kernel/`，用户态相对 `hackios-xnu-userland/`。

原版输入在 `hackios-xnu-userland/ios26/rootfs/`。用 `dwarfdump --uuid` 和 `shasum -a 256` 核对。下文 `D+` 和 `H+` 均为十六进制镜像内偏移，分别加未滑移基址 `0x100000000` 与 `0`。这两个独立 Mach-O 的 `__TEXT` 文件偏移均为 0。使用 `otool -l`、`otool -Iv`、函数起点表和 arm64e 指令交叉核对。更换版本后按字符串引用、导入调用和表项重新定位。

| 标记及系统路径 | LC_UUID | SHA-256 |
|---|---|---|
| D `/usr/sbin/bluetoothd` | `DA7ADF00-04FA-3EE0-8782-E336E0982712` | `a2a6065394e66cb91d637d6a480e1e07d8d3ed92f558ebbc4279bf8556517941` |
| H `/System/Library/Audio/Plug-Ins/HAL/BTAudioHALPlugin.driver/BTAudioHALPlugin` | `4CA80B79-7E0C-390B-9E54-723EBE102181` | `bcc154f697dead3d17691b6cb0fc9a2cb0cc52afd32bcfb4dc732b6cd5cb6d6b` |

### 2.2 两份上游实现

| 来源 | 核实内容 | K90 采用范围 |
|---|---|---|
| [UniXNU QcaBluetooth](https://github.com/UniXNU/QcaBluetooth/tree/2e10ce0cb3282d24ba511dc3ac11b9d108ec2073) | README 声明配对、重启持久化、A2DP、Continuity 广播与共存。`native-ios27.md` 目标为 iPadOS 27 24A446，采用修改过的守护进程、扩展扫描和 3.2 Mbaud | 参考 `src/qbt_transport.c` 的通知排空、整槽入队和短时背压。其 `{2048,16,16}` 是初始化值，SET 接受其他合法规格。RX 按字节取数据。`src/qbt_core.c` 的 IBS 帧边界和共存策略可作对照 |
| [HakiOS common](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996adea7dabcc63fe323a8170e1e8b9dd3/Documentation/bluetooth.md) | 通用桥的 115200 说明与 redwood 专节分开。后者为 WCN6750、H4BC、编码 3、3.2 Mbit/s，使用扩展扫描。专节列出尚未完成设置页配对、广播顺序和关机供电验证 | 借鉴按会话丢弃旧数据、核对厂商应答长度。该板的一槽一包、厂商扫描翻译和电源节点均需按 K90 重新判断 |

## 3. 启动、速率与实际打包

### 3.1 启动路径

1. `tools/k90auto/boot_profile.py` 的桌面参数含 `pcie=10`。内核 `xnu/files/pexpert/gen/annibale_boot_defaults.h` 提供 `pcie_power=1 pcie_bt_en=1 bt=4`；`select_download_rate()` 将 `bt=4` 且未显式提供 `bt_baud` 视为 3 Mbaud 请求，显式 `bt_baud=115200` 保留低速对照。`boot_defaults=0` 关闭整张默认表。`bt=3` 是内核自行扫描模式，日常 iOS 验收使用 `bt=4`。
2. `mhi_pcie_init()` 在 PCIe 线程启动前调用 `annibale_bt_ios_early()`，建立字符设备、IOKit 服务、Skywalk 和控制 socket。`mhi_pcie_power.c` 在首次 BT_EN 低电平期间配置引脚，等待 20 ms 再拉高。仅重试使用 `mhi_pcie_reset_bt()` 的低 100 ms、高 60 ms 和读回校验。`mhi_pcie_fw.c:360` 调用 `annibale_bt_start(true)`，`mhi_pcie.c:1135` 的备用入口传 `false`，两者由 `bt_started` 原子交换保证只启动一次。
3. `rom_answers()` 在 115200 下配置 SE14，每次首发前等 50 ms、轮询并跳过已收齐的启动事件。WLAN 固件前按 16、16、32 倍采样尝试，后两次先复位。备用入口按 16、32 尝试，不切换 BT_EN。停止失败、复位读回异常或残留 FIFO 未清空时终止。已在线的 WLAN 运行期间禁止为蓝牙恢复拉低 BT_EN。
4. ROM 查询成功后独立线程运行 `bring_up()`。只有显式请求 `bt_baud=3000000` 才在补丁下载前执行高速切换。随后下载补丁、读取板号、选择 NVM、关闭 SoC 日志、HCI Reset、读地址及版本，最后交给 `annibale_bt_ios_serve()`。地址读取失败当前仍可进入交接，验收另查地址一致性。
5. `AnnibaleBT.cpp` 从 `/chosen/mac-address-bluetooth0` 取 6 字节，缺失时有编译期备用值。NVM tag 2 按逆序写入。`Read_BD_ADDR` 读回后还原顺序，非零时更新 `local-mac-address`、`bluetooth-mac` 和 `Local-BD-ADDR`。拟增加 `addr_source`、`addr_match`，只保留来源类别与一致性。缺失、全零、备用值或跨启动变化先查 loader 和 NVM，不能据此判断密钥丢失。

### 3.2 两条切速路径分开处理

| 入口 | 现有顺序 | 失败处理与约束 |
|---|---|---|
| `annibale_bt_hci.c` 的 `select_download_rate()` | 保存 SoC、ROM，`flow_control(false)`，发 `01 48 fc 01 0e`，TX 完成后等 5 ms，切主机时钟，恢复流控，再以新速率查询 `0xfc00/0x19`，版本查询预算 500 ms | 以同一 SoC 和 ROM 回应确认链路。任一步失败终止本次下载。控制器速率不明时禁止单改主机为 115200 后继续下载。下一轮用低速参数重新启动 |
| `annibale_bt_ios.c:701` 的 `bt_change_baud()` | 运行期精确匹配 `0xfc48`，只接受单字节 `00` 或 `0e`。先处理旧数据，保留 `BAUD_IDLE/WAITING/LATE` 和 `bt_baud_skip_partial`。发后按实际状态决定是否切时钟，等待窗口 200 ms | 匹配 7 B Command Complete 或非零 Command Status。保留真实线上状态。写入或时钟失败返回 `EIO`，无应答返回 `ETIMEDOUT`，未决的迟到应答归原请求。`04 0f 04 00 01 48 fc` 的 status 为零，不能表达失败 |

- 高速探针曾读到 `0xfc48` 状态 `0x01`，随后版本查询成功。记录二者各自的结果。启动路径不增加等待旧速率应答或强制要求 `0xfc48` 状态零的条件。运行期切速也不作为音乐播放的准备步骤。
- SE14 采用 8N1、RTS/CTS，低速 TX4/RX4，高速 TX4/RX1。`annibale_bt_uart_flow_control(false)` 同时令 RFR 无效并忽略 CTS，只用于换速。RX 队列满时保留自动流控。改时钟前必须停止 M/S，失败后 `bt_uart_baud` 可能只反映上次确认的主机配置。
- `nvm_edits()` 按实际主机速率写 tag 17 的第二字节 `00` 或 `0e`。缺 tag 17 时停止。2026-12-23 起 tag 17 第一字节 bit 7 和 tag 27 第一字节 bit 0 置位，启用带内睡眠和深睡，见[息屏待机分析第 10.3 节](../analysis/2026-12-23-soc-sleep-standby.md#103-蓝牙)。`bt_piece` 每个文件重置，按 243 B 分片，最后读到的通常是 NVM 片数。

### 3.3 用户态与打包核对

`tools/k90auto/package.py` 根据固件和 `REST_ALLOW` 选择蓝牙任务。`BT_FW=used BLUETOOTH=1 AUDIO=1` 用于本方案。`REST_ALLOW` 含 `bluetooth` 时可覆盖 `BLUETOOTH=0`。`userland/mkjobs.py --rest` 会移除部分启动触发条件。检查最终缓存与分立 plist，不能只看系统卷原件。

复核时 `hackios-xnu-kernel/out/ios26-resume/bbmetal-device/root/` 的 `xpc/launchd.plist` SHA-256 前缀为 `b58f6f1208091174`。以下四个 Label 各一份，与 `LaunchDaemons/` 同名 plist 内容相同。该目录会被下一次打包覆盖。

| Label | 实际入口与约束 |
|---|---|
| `com.apple.BlueTool` | root，`/annibale/bin/bluetool`。`userland/src/services/bluetool.c` 启动即注册 XPC。每个请求每 50 ms 查 `bt_ready`、`bt_ended`，累计等待上限 40000 ms。就绪回 0、manufacturer 15 和固件描述。失败回 1，boot/init 异步延后 5 秒。保留节流，状态 1 会触发进程内重试 |
| `com.apple.bluetoothd` | mobile，`/annibale/bin/bluetoothd` 来自 D 的 23G90 副本；`package_bluetooth.py` 校验源摘要，跳过默认关闭启动中的 `power_on`/`power_off` 两次调用，原地更新签名的页哈希，entitlements 不变。launchd 使用 `KeepAlive=false`、`RunAtLoad=true`；保留 `BT_HCI_TRANSPORT=H4:POSIX`、`BT_CHIP=ACI BT`，无 `BT_BAUDRATE` |
| `com.apple.audiomxd` | mobile，`/usr/libexec/audiomxd`，签名标识 `com.apple.audiomxd`。自定义插件与系统蓝牙插件分别核对 |
| `com.apple.bluetoothaudiod` | mobile，`/usr/sbin/bluetoothaudiod`，已有按需作业。无需另复制程序或新增 `BT_LE_AUDIO` 开关 |

本次 `manifest.json` 的 `bt_fw` 与 `root/fw/` 三个文件摘要逐个一致。`hmtbtfw20.tlv` 为 275208 B，头部 `data[14]=3`，1133 片，无逐片应答要求。`hmtbtfw20.ver` 为 44 B，`hmtnv20.bin` 为 9592 B，40 片，逐片核对 `0xfc00/0x1e`。其他板号和固件按实际文件计算。

## 4. 23G90 传输契约

### 4.1 H4、POSIX 与实际速率

| 指令位置 | 可复查行为 | 实施决定 |
|---|---|---|
| `D+29798c` 至 `D+297ad0` | `getenv` 取 `BT_HCI_TRANSPORT`，以 `:` 分词。第一段查 `D+ad6028` 的协议表，第二段经 `D+297c84` 查 `D+ad6090` 的传输表，第三段可作为参数 | `H4` 指向 `D+b3d2e8`，`POSIX` 指向 `D+b3d1e8`。`D+22ee8c` 将两项写入全局选择。H4 打开回调 `D+194968` 以模式 0 调 `D+22ed74`，再调 POSIX 表偏移 `+0x20` 的 `D+192ef4` |
| `D+4312e0` | `BT_CHIP` 与 `ACI BT` 比较，相等时以 `0x7d0` 调 `D+3d7474` | 保持现有参数。BlueTool 的厂商回复不能单独确定厂商分支 |
| `D+22fab4`、`D+192f5c` | 优先读 `BT_BAUDRATE`，否则在 `bluetooth` 的 IODeviceTree 查 `transport-speed`，用 `CFDataGetBytes` 取 4 B。属性路径只接受 `(value >> 9) > 0xe0`。返回零时选 `0x249f00`，即 2400000 | 当前未发布该属性，双段环境串也未指定速率。按该路径推导出 termios 请求 2400000，历史日志只打印选项和长度，实际值仍需采样。它与硬件运行速率分别记录 |
| `D+22fbd4`、`D+22fe30`、`D+297a58` | 未设环境变量时另有平台选择路径。编码读取先试 `marconi-bt` 再试 `bluetooth`，同样取 4 B CFData。跳转表 `D+fe264` 的项 1 选 H4 和 POSIX，项 3 选 H4BC | 保留当前显式 H4。需要测试设备树选择时用 4 B 小端 `OSData`，编码 1 为 `01 00 00 00`，禁止用 `OSNumber` 替代 |

拟在 `AnnibaleBT.cpp` 增加 `AnnibaleBTSetTransportSpeed(uint32_t baud)`。只在速率经版本应答确认后发布 `transport-speed`，115200 对应 `00 c2 01 00`，3000000 对应 `c0 c6 2d 00`。在 `bt_ready` 之前完成。若调用方在就绪前已读取默认值，本次打开仍按原兼容策略处理。传输参数调整与吞吐试验分轮进行。

### 4.2 控制 socket 的顺序与返回值

`D+192fcc` 默认使用 `com.apple.uart.sk.bluetooth`。`D+193154` 连接，`D+19316c` 比较名字，相符时走 Skywalk。`docs/analysis/local/p6-ref2/recover/held.log` 记录了下表四个实际选项及通道建立顺序。所有长度为字节，socket level 为 2。

| 顺序与调用 | 23G90 请求 | K90 目标行为 |
|---|---|---|
| 1 · `D+193234` 至 `D+193260` | SET `0x800c5414`，12 B，按小端三个 uint32 依次为 `0x400,0x3f,0x3f` | 记录请求 `{1024,63,63}`。校验长度、三项非零和实际提供能力。保留早建 provider，把本次请求作为最低容量要求。短于要求时返回 `EINVAL` 并记录请求和实值，不能在活跃通道上重建 |
| 2 · `D+19328c` | GET `0x40105412`，16 B | 仅复制非零实例 UUID，设置返回长度 16。未就绪返回 `ENXIO`。前两项调用都检查 `-1` |
| 3 · `D+1932ac` 至 `D+1934a0` | `os_channel_create(uuid,0)`，设置读写 kqueue，读回属性编号 4、3、2 | 核对实值为槽字节数、RX 槽、TX 槽。环形缓冲保留一格，128 槽最多同时占用 127 槽。分配成功后才激活数据通道 |
| 4 · `D+193194` | GET `0x40487413`，72 B | 通道创建后跳回此处。返回初始化过的 termios，速率取当前主机确认值，保留 8N1、RTS/CTS |
| 5 · `D+19319c` 至 `D+1934e4` | `cfmakeraw`、`cfsetspeed`，模式 0 写 `cflag=0x38b00`，SET `0x80487414`，72 B | 校验格式，分别记录请求速率和硬件速率。只接受当前速率或已知默认 2400000 兼容请求，后者计数且保持硬件不变。其他请求返回 `EINVAL`。此处未检查 GET/SET 返回值，失败也需有诊断记录 |

- 已实现完整 32 位选项匹配。SET 长度精确相等，GET 容量至少为要求值，空参数或过短返回 `EINVAL`，未知选项返回 `ENOPROTOOPT`。GET `0x400c5413` 返回实际三元组，SET 校验 `{slot,tx,rx}` 不超过 provider 能力。
- termios 按目标 ABI 校验 `sizeof=72`，四个 64 位 flag 偏移 0、8、16、24，`cc[20]` 在 32，填充 4 B，输入与输出速率在 56、64。优先使用 XNU 现有定义并静态断言布局。检查 `CS8`、`CREAD`、双向硬件流控、无校验、一停止位。禁止通过这个 SET 单独改主机时钟。
- `D+19382c` 先关闭控制 fd，等接收线程退出后 `D+193860` 才销毁 channel。不能在控制 socket 断开回调里等待用户态销毁 channel。`D+192e58` 的 `/dev/btwake` 打开函数有 H4BC 调用点，普通 H4 打开流程未见依赖。当前不添加占位节点。

### 4.3 槽、帧和错误传播

**Skywalk 传递连续字节，H4 负责分帧。** `D+193540` 设 4096 B 发送缓冲。`D+194a04` 组装 H4，过长时 `D+194b28` 可先交付类型字节，`D+1948d0` 继续发送余量。`D+193aa4` 按剩余长度和槽容量的较小值复制，槽不足时 `D+193a44` 可先 sync 再等可写事件。不能在首个槽等后续字节补入该槽。

RX 在 `D+193c74` 初设需求 4096，`D+193ce0` 至 `D+193d34` 分段调用 `D+22ee00`。后者转入协议表 `+0x40`，H4 对应 `D+194cb4`。返回值跨槽保留，`D+195164` 至 `D+195170` 返回剩余需求或 5。当前 `btsk_sync_rx()` 每次最多交付 1024 B，attach 成功后才推进 `bt_ring_out`。保留分段交付和重试。

| XNU 12377 构建树 `bsd/skywalk/` | 对实现的约束 |
|---|---|
| `nexus/kpipe/nx_kernel_pipe.c:59`、`core/skywalk_var.h:263` | 默认 2048 B、TX/RX 各 128 槽，最大 frags 为 1。`pinsb/late.log` 的 provider 日志确认 2048 B。槽数还需从 provider 读回。首 buflet 截断缺少本配置下的触发条件 |
| `channel/channel_kern.c:162`、`channel/channel_ring.c:1605` | TX advance 将 `khead` 移至下一个槽，`ktail` 置为最后已接收槽。`kr_reclaim` 对 TX 为空操作。RX 在 sync 开始时 reclaim，随后按 attach 成功的前缀 advance |
| `channel/channel_syscalls.c:476`、`channel/channel.c:1283` | TX 回调非零时系统调用返回 `EIO`，跳过正常 finalize，轮询路径标记 `POLLERR`。`D+193980`、`D+193a44` 的错误分支可返回 `0x4b5`（1205）。临时满队列必须返回 0 并保留未收槽，恢复空间后通知 TX |
| `nexus/nexus.c:1284`、`nexus/nexus.c:1352` | pre_connect 后才初始化 ring/slot，成功后 connected。拆除为 pre_disconnect、ring/slot fini、disconnected。部分初始化失败时可能没有 pre_disconnect。关联状态必须支持两条清理路径 |

`D+194d94` 只接受类型 1 至 4。`D+194fdc` 对已收头部与正文长度和进行 `0x7f1` 边界检查。普通 ACL 的头部为 4 B，按该检查正常通过的正文上限为 2028 B，实际还受控制器协商限制。宿主 65535 B ACL 用例只测内核计数与回绕，不作为用户态支持范围。

`D+194ef8` 未知类型和 `D+19502c` 异常长度会置接收错误标志，`D+194a28` 在该标志置位时返回 `0x81`（129）。`D+1954e0` 在恢复分支按掩码检查 `04 0e 04 xx 03 0c 00`，匹配后清标志。遇到 129 先找更早的类型、长度或超时异常。该返回值本身无法定位哪一层丢失字节。

## 5. 第一批实现与启动状态

### 5.1 文件边界与必要改动

| 文件 | 变更与验收 |
|---|---|
| `xnu/files/bsd/dev/annibale/annibale_bt_ios.c` | 保留设备入口、控制 socket 和服务生命周期。将现有 `btsk_*` 集中到同目录 `annibale_bt_skywalk.inc`，从原位置包含。同步修改 `test-bt-hci-event.py` 的源函数提取，校验各定义只出现一次 |
| `annibale_bt_private.h`、`annibale_bt_uart.c` | 让 IRQ 注册返回真实结果。统一 INTID 常量，区分注册、启用和工作线程重新开放中断。保留启动期同步 FIFO |
| `annibale_bt_hci.c`、`../mhi/mhi_pcie.c` | 保持 ROM 重试边界。交接返回错误时只记失败。覆盖 PCIe 线程创建失败及提前结束时从未进入 BT 启动的情况 |
| `xnu/files/iokit/Kernel/AnnibaleBT.cpp` | 返回服务发布结果。初始 active 与两个电源属性按未就绪发布，确认地址和速率后更新。该文件也注册磁盘服务，保留 `AnnibaleDiskStart` 的调用与顺序 |
| `userland/src/services/bluetool.c`、`tools/k90auto/package.py` | 本批保留第 3 节的行为，新增打包断言放在顶层 `tools/k90auto/tests/`。只有打包实值不符才改生成逻辑 |

采用已有编译单元和私有 include，无需改 `xnu26/patches/04-bsd%conf%files.patch`。当前 `annibale_bt_ios.c` 1138 行，拆分后每个文件控制在 1200 行内。新增独立编译单元时才同步补丁与实际 `bsd/conf/files`。

### 5.2 就绪与终止

现行 `annibale_bt_ios_early()` 用 `bt_ring != NULL` 判重，分配后字符设备注册仍可能失败。`btsk_start()` 和 `bt_kctl_register()` 只打印错误。`annibale_bt_ios_serve()` 在创建 pump 和安装 IRQ 之前发布 `bt_ready=1`。`bring_up()` 也未检查交接是否成功。以下为目标行为。

1. `annibale_bt_ios_early()` 返回正 errno 或 0。按顺序确认锁、接收环、cdev 和节点、IOKit、provider 实例、非零 UUID、控制 socket。每步成功后登记资源。重复调用复用完成结果，失败保留首个阶段与 errno。早期已发布的入口检查状态，终止时立即拒绝连接。
2. `bt_ready=0,bt_ended=0` 表示等待。`bt=4` 下 PCIe 线程无法创建或退出且两个启动入口均未取得启动权时，由同一原子启动标志认领失败。已移交给下载线程时禁止备用入口提前结束。`bt=1/2/3` 的诊断流程不发布 iOS 就绪。
3. `annibale_bt_ios_serve()` 返回正 errno 或 0。确认前置资源、Reset 和速率，更新 IOKit，启动等待激活的 pump，再注册 IRQ。`gic_v3_spi_attach` 成功返回前已经 unmask，回调所需状态必须提前初始化。成功后 release 发布 `ready=1,ended=0`，主动唤醒一次，最后打印交接成功。
4. 分配、注册或线程启动失败进入 `ready=0,ended=1`。停用本驱动拥有的 IRQ，唤醒等待者退出，阻止新 I/O，按逆序释放尚未对外发布的资源。已经注册且仍有引用的对象保持有效直到回调排空。`bt_dev_open` 和 `bt_kctl_connect` 返回 `ENXIO`。BlueTool 延迟回复沿用现状。失败不在同一启动中重置 `bt_started`。
5. 运行期只关闭客户端时保持控制器就绪。遇到无法确定的半次发送、硬件失步或不可恢复的串口错误，先撤销 ready，再终止服务和唤醒阻塞读者。区分 `phase=runtime` 与启动失败，重新初始化留到下一次安全启动。`AnnibaleBTSetPowerState(false)` 只更新服务属性，物理供电仍由板级代码管理。

### 5.3 会话和通知寿命

- 控制 socket 以 `unit` 关联控制请求。一次有效 `btsk_connected(channel)` 建立一次数据会话，`session` 递增。单纯 open、getopt、控制连接、重复回调都不清队列。相同控制连接重复设置同一规格应成功。另一个控制连接同时占用时返回 `EBUSY`。过期 unit 的 disconnect 不清新连接。
- `pre_connect` 取得 pbufpool 并保存候选上下文。`ring_init` 只登记候选的 TX/RX ring。等 `connected` 才一次发布，失败释放候选。旧 channel 延迟回调按 channel、ring 和会话核对，禁止只凭全局 `btsk_up` 判定归属。保留现有旧连接延迟关闭测试。
- `btsk_kick` 在锁内检查 active、closing、ring 和会话，增加在途计数并复制 ring，锁外 `kern_channel_notify`，回锁减计数并唤醒拆除方。`pre_disconnect` 先停止新通知，再释放锁等待旧通知退出。`ring_fini` 按身份撤销指针，`disconnected` 最后清 pool。控制 socket 先关闭时只阻止该会话接收新提交，不提前销毁 ring。
- 以数据消费权区分 Skywalk 和字符设备。打开字符设备查询属性不占用数据会话。Skywalk 活跃时拒绝并行字符读写，阻塞等待者在会话变更后重查归属。`bt_kctl_send` 当前超过 1100 B 返回 `EMSGSIZE`，正常 Skywalk 不经过这里。字符读写的 512 B 是复制块。两个备用入口须共用帧解析与发送顺序。
- 会话结束后丢弃旧会话已发布数据，单独计数。未收齐的线上帧保留头部进度与剩余长度，按原帧边界排空并丢弃。已经发送前缀的帧须完成或终止传输。不可直接清空解析状态后从正文重新猜类型。新会话只在旧发送结束后接收新 TX，等待主机实际 Reset 完成再放行本会话的业务事件。无法确认边界时停止交接。

## 6. H4、背压与可选异步发送

### 6.1 先保留已验证的接收环

`annibale_bt_ios.c:42` 已分配 128 KiB。`[out,in)` 可读，`[in,staged)` 是尚未完成的一帧。保持 `uint32_t` 无符号差值和环尾分段复制，满足 `in-out ≤ staged-out ≤ 131072`。`bt_finish_wire_frame` 只在收齐后发布。`bt_insert_reply` 可将完整本地事件放在未完成帧前。硬件 `bt_uart_rx_overruns` 只统计 GENI 写溢出指示，不能推断软件队列是否发生丢弃。

| 类型与方向 | 含类型的总长度 | 处理 |
|---|---|---|
| Command 01，主机发 | `4 + p[3]` | 最长 259 B，仅完整命令进入厂商决策 |
| ACL 02，双向 | `5 + le16(p+3)` | 总长用 uint32，内核最大测试值 65540。上层边界见第 4 节。启动期 `hci_event` 按长度跳过调试 ACL。运行期仅在完整头部两个线序字节恰为 `dc 2e` 时单独统计 QCA 日志，核对后再整帧隔离 |
| SCO 03，双向 | `4 + p[3]` | 保持顺序，独立计时。不能插入未完成的 ACL |
| Event 04，控制器发 | `3 + p[2]` | 最长 258 B，完整事件才更新命令状态、完成量与可读指针 |
| ISO 05 | `5 + (le16(p+3) & 0x3fff)` | 23G90 当前 H4 接收分支拒绝 05。若线上意外出现，记录类型并终止异常会话，不向用户态转交或逐字节扫描正文 |

- 固定先读类型，再读足头部，最后按长度取正文。长度为零立即完成。只在控制器帧间识别 `fc/fd/fe`。帧内相同字节原样保留。未知类型记录方向与计数，不能宣称已经找回同步。
- RX 每次取 `min(已发布字节,1024,实际槽容量,buflet 可写容量)`。`kern_channel_reclaim` 后无可读数据直接结束。非阻塞分配，检查地址和容量，置偏移与长度，finalize 后 attach。任一步失败释放未附着 packet，保留出队指针。只提交连续成功前缀。消费者释放空间时唤醒 pump 继续处理 UART 残留。
- 本地事件插入空间不足时保持原帧和请求，待 RX 腾出空间再处理。插入成功后在锁外通知 RX，不能仅唤醒字符设备。首批保留现有环，无需再为两个方向各建一份 65540 B staging 和描述符数组。

### 6.2 TX 分帧和暂时无空间

当前 `btsk_sync_tx` 将每槽直接交给 `bt_ios_put`。`bt_answer_vendor` 只识别恰好一条完整命令，主机分段或合并时可能漏掉本地处理。目标在所有写入口共用一份有序字节流。以下函数名为拟议内部接口，所有 `errno_t` 对外返回正 errno，现有 `bt_answer_vendor` 的负值只在适配处转换一次。

| 接口 | 输入、输出与状态变化 |
|---|---|
| `bt_tx_offer(session, packet)` | 校验活动会话、单 buflet、总长与 buflet 长度相同、`off ≤ limit` 且 `len ≤ limit-off`。锁内整槽复制再提交写指针。返回 0 表示已接收，`ENOBUFS` 仅供内部标记背压，`EPROTO` 表示布局异常 |
| `bt_tx_next(session)` | 从发送环跨尾窥读最多 5 B 头，头或正文未齐时保留字节并等待下一次提交。完整命令复制到最多 259 B 的工作区。ACL/SCO 保留在环中，输出帧起点、总长与已完成偏移。每帧只决策一次 |
| `bt_tx_step()` | 仅 pump 执行。待发、本地应答等待空间、已启动硬件、等待完成、故障五种结果分开。已写 FIFO 字节数只用于续填，收到完成才提交消费。不得重放已发前缀 |
| `bt_rx_commit(session,n)` | 仅由成功附着槽的 RX 回调推进。跨锁保存的快照必须复核会话与 out，失效时不操作新会话 |

1. 若启用异步发送，在启动期一次分配 128 KiB TX 字节环。按最大合成 ACL 65540 B 加一个 2048 B 槽仍能整槽入队，取方便回绕的 2 次幂。RX 原环 128 KiB 和 UART 暂存 4096 B 不变。两环与暂存共 260 KiB，另计状态和 Skywalk 自有池。大缓冲不放在线程栈上。
2. `btsk_sync_tx` 依次收槽。空间不足时记录待收槽长，停止本批，对已收前缀 advance，返回 0。无一槽成功时也返回 0。pump 释放到足够空间后在锁外通知 TX。不能要求用户态修改已经提交的槽。结构错误终止该会话，保留诊断信息，不作为可重试的满队列。
3. 回调不等待 UART。控制 socket 在复制 mbuf 前检查总长，接收或拒绝整个请求。字符设备在 `uiomove` 前预留队列空间，失败撤回预留。一个会话只选一种发送数据源，控制选项仍可与 Skywalk 并存。跨调用保留半包，不能让另一来源补齐它。
4. 发送环一帧的字节只有在本地事件入队成功或 GENI 整帧完成后才释放。`0xfc48` 由同一 pump 独占，保留第 3 节匹配规则。命令已提交后若应答迟到，独立保存完成状态，不依赖 RX 队列内仍有该事件。异步模式下已返回的 sync 无法追报 errno，必须记录故障并停止该会话，唤醒后续读写返回错误。

### 6.3 UART 工作线程和中断

现行 `bt_uart_send_locked` 在接收锁内同步写，`uart_fifo_write` 的单次截止时间是 1 秒。等待 FIFO 或完成时已轮询 RX，但只搬入 4096 B 暂存。`pinsb` 记录 RX FIFO 48 字。高速单字符模式下若连续满速输入，48 B 仅约 160 µs，4096 B 约 13.65 ms。RFR 会改变实际输入，以上只作容量计算。

- `annibale_bt_uart_isr` 和 `annibale_bt_uart_poll` 目前都调用 `annibale_bt_uart_irq_clear`，其中还会重启 S 命令。修改为 ISR 只 mask 本驱动已注册的 INTID 493、原子递增事件序号并唤醒。`bt_pump_thread` 是运行期唯一 GENI 访问者。启动期同步收发结束后再移交。该所有权调整和异步 TX 同批完成，不能提前移除同步写路径的 RX 服务。
- pump 每次先取 S 状态，统计 `S_RX_FIFO_WR_ERR`，按读取值清除，只有接收处于运行态且 S 命令已结束才重启。轮询后读取 `annibale_bt_uart_rx(&have)` 的全部未消费长度。`poll()` 返回的是本次新增字节。只对已处理的前缀调用 `take(consumed)`，满时保留余量，依靠自动 RFR 限流。
- TX 从 `IDLE` 进入 `FILL` 只写一次 `SE_UART_TX_TRANS_LEN` 和 `M_CMD0`，清理前一笔 M 状态后按剩余 FIFO 空间填充。沿用每字最多 4 B，最后部分字节按实际长度。每次续填沿用原偏移和绝对截止时间。填完进入 `DRAIN`，见 `CMD_DONE` 或 M 不活跃且 TX FIFO 空才完成。等待期间交替服务 RX 与 TX，禁止对同一帧重复 START。
- 无进展时保留原 1 秒绝对预算，不按轮询次数判错。TX 未完成时沿用现有短间隔检查，不依赖未开启的 M 中断。超时记录 CTS、M/S 活跃位、两端占用、已提交长度和阶段。沿用 `stop_command` 的 cancel/abort 检查。M 仍活跃时禁止发下一条命令。
- `bt_ring_lock` 保护队列、会话与通知引用。寄存器操作、等待、内存分配、`uiomove` 和通知均在锁外。每轮 RX 后给 TX 一次推进机会。解除屏蔽后先登记等待，再复核事件序号与可执行工作，已变化则取消等待并继续。现有 20 ms 保底等待只供空闲。队列满时等消费者释放空间，禁止反复空转。
- 本项已由 `annibale_bt_sleep.inc` 实现（2026-12-23），下文为当时的设计。IBS 只在帧间插入控制字节。收到 `fd` 安排 `fc`，收到 `fe` 标记对端休眠。现实现发 `fd` 即清除休眠状态。若出现休眠后首包丢失，分开记录发出唤醒、收到 ACK、开始正文的时间。改为待唤醒期间保留正文，收到 `fc` 后再发，超出该笔发送预算时终止并计数。主机主动深睡和时钟门控另行验证。
- 仅在 FIFO 服务与流控修正后仍能复现硬件溢出时评估 SE DMA。先按 [P5 第 20 节](../analysis/2026-12-01-rca-p5-bluetooth-transport.md#20-原厂-se-dma-接收与缓冲映射)确认 stream、上下文 bank、页表归属、缓存同步和停止完成条件。未证明 DMA 停止前保留映射和缓冲。

## 7. 命令、配对与音频诊断

### 7.1 命令表与本地应答

`D+b3dc88` 起每项 24 B，偏移 2 为小端 opcode。当前预设应答按下表回归。厂商兼容逻辑先保持现有字节行为，后续仅对已核实 23G90 解析字段与 WCN7850 等效动作的 opcode 单独改动。

| 索引或范围 | 命令与实际行为 | 约束 |
|---|---|---|
| 123 | `0x0c5a` Read Default Erroneous Data Reporting，参数 0 B，回 `04 0e 05 01 5a 0c 00 00` | 最后一字节是读取值。当前固定为零，不能据此确认硬件报告模式 |
| 124 | `0x0c5b` Write Default Erroneous Data Reporting，参数 1 B，回 `04 0e 04 01 5b 0c 00` | 只含 status。若后续需要读写一致，先查实际请求与控制器支持，再决定能力发布 |
| 144 | `0x1002` Read Local Supported Commands | 仅完整 71 B 且前缀 `04 0e 44 01 02 10 00` 时将偏移 25 的字节按位或上 `0x0c`。禁止修改 ACL 正文中的相同字节 |
| 224 | `0x204a` LE Read Periodic Advertiser List Size，回 `04 0e 05 01 4a 20 00 00` | 保留本地处理。历史透传后 `0x2007/0x200b` 被拒，见[扫描记录](../analysis/2026-11-02-bluetooth-bringup.md#82-第-2-步接入-ios-26-与-0x204a-扩展广播锁定问题st3-r1st4-r1st4-r2) |
| 厂商 OGF `0x3f` | `0xfc00` 至 `0xffff`，包括 `0xfc06/0xfe44/0xff0b`。默认除 `0xfc48` 外本地回 16 B，`04 0e 0d 01 opLo opHi 00` 后为首参数或零、再加 8 个零 | `bt_short` 可改变指定项长度。`bt_vsc=0` 会一并跳过标准本地处理和运行期换速。禁止把未核实的 Apple 命令直接发给 Qualcomm。启动期 EDL 和 `0xfc17` 由内核直接发送 |

`recover/held.log` 中实际有 `0xfdc3`（8 B）、`0xfff0`（3 B）、`0xfd3a`（7 B）、`0xfdd7`（57 B）、`0xfde6`（14 或 28 B）等。按 opcode、参数长度、必要子命令、解析器最少返回长度、状态和实际功能逐项对照。现有本地应答只能证明主机收到完成事件。遇到新的必需命令时先确定调用方及失败分支，缺少等效动作的功能保留待确认状态。标准缓冲大小、控制器特性和配对操作沿用真实应答。

### 7.2 配对、重启与名称

- Classic 观察 `0x03` Connection Complete、`0x17` Link Key Request、`0x18` Link Key Notification、`0x06` Authentication Complete、`0x08` Encryption Change、`0x05` Disconnection Complete。按会话跟踪结果。首次配对允许找不到旧记录。`D+2fe92c`、`D+2fe9f8` 用索引 10/11 发 `0x040b/0x040c`。索引 15/16 才是 `0x0411` Authentication Requested 和 `0x0413` Set Connection Encryption。
- 索引 30 至 37 依次是 `042b` IO Capability Reply、`042c/042d` 用户确认正负回复、`042e/042f` Passkey 正负回复、`0430/0433` Remote OOB 正负回复、`0434` IO Capability Negative Reply。根据配件关联方式选择分支，不能要求所有命令同时出现。LE SMP 单独看 LE 连接完成、加密结果和受保护 GATT 操作，选明确要求绑定的配件。
- `D+1c3b14` 读取 `HOME` 拼出 `$HOME/Library/Preferences/Bluetooth/<地址>.key`，读写函数位于 `D+1c39dc/1c3bbc`。`D+22f464` 注册的 ESE 表 `D+ad4398` 包含这两个回调。但 `D+5b4480` 同样调用 `D+2fb968`，传入 `D+6ebdb0` 返回的另一张表 `D+af55a8`。注册函数成功时在 `D+2fbaa0` 保存当前表。
- `D+2fe8d0` 的查询分支通过表偏移 `+0x20` 调用。第二张表对应 `D+6ec184`，写回调 `+0x28` 对应 `D+6ec3a4`，分别调用 `D+6e9458/6e9558`。另见 `D+3d04fc`、`D+3d0dd8`、`D+3d0f44` 的 Security 数据查询、更新和添加。静态存在多条路径，实际注册顺序与最终持久化仍需重启验证。当前缓存列有 `com.apple.mobile.keybagd`。先查返回状态，缺少 `.key` 文件不能单独判失败。禁止读取或记录密钥内容。
- P7 的 `D+4aa504` 调 `SCDynamicStoreCopyComputerName`，空值分支在 `D+4aa664` 尝试 `SCPreferencesGetHostName`。`D+5b0504` 和 `D+5b4208` 分别调用 `D+24ed94`、`D+24f004`，经索引 64、115 发 `0x0c13` 本机名和 `0x0c52` EIR。按[改名记录](../analysis/2026-12-01-rca-p7-bluetooth-name-scan.md)复测，区分设置保存、服务读值、控制器接受与另一设备看到的名称。

### 7.3 媒体通路

1. `D+43e5e0` 以 listener 标志建立 `com.apple.BTAudioHALPlugin.xpc`。`H+43db4` 以 flags 0 连接，`H+43e74` 将 `kBTAudioMsgMethod` 设为 uint64 13，附 `kBTAudioMsgProcess`，`H+43e9c` 发送。`D+65006c` 读取并比较 13，随后核对调用者身份。`D+6500ec` 比较的 `com.apple.audiomxd` 与系统文件签名标识一致。静态匹配尚需运行期注册确认。
2. `H+a5d90` 的名称表索引 2、5、6、7、8、9、11、13 对应 Publish、StartAudio、AudioAvailable、StopAudio、TransportReady、SelectCodec、SelectScoDataSource、Register。`kBTAudioMsgId` 与注册用的 `kBTAudioMsgMethod` 分开。表中名称可辅助解读日志，不要求每项以原名打印。插件 plist 所列九项服务也不能作为普通 A2DP 的九项强制依赖。
3. `D+5d3038` 与 `H+145e4` 都有 `com.apple.bluetooth.AudioPipe` provider 注册代码，类型 0 为 USER_PIPE。D 侧属性为 2048 B、TX/RX 各 8 槽。`H+14ba0` 有读循环，`H+15164` 有 TX，`D+5d37ac` 有 RX。它和 UART 的 KERNEL_PIPE 是两个不同通道。仅凭函数存在无法确定某次播放的创建端和数据方向。
4. 路由缺失先查插件加载、注册与设备发布。已有路由却无 START，查 AVDTP 信令与 codec 协商。START 后无持续 ACL，查音频供给、`kBTAudioMsgPropertyDSPOffload`、编码状态和 HCI 信用。已有连续 ACL 但声音断续，再看 UART 完成速率、对端确认、暂停与无线共存。保留原版协议栈和音频插件。

### 7.4 如何解释音频等待

`D+5d3544` 将线程命名为 `AudioSkywalkPipeReadLoop`。`D+5d358c` 读取配置间隔，仅在值为零时用 22000 µs。`D+5d3634` 至 `D+5d3650` 将 20000000 ns 换算成 ticks。`D+5d3674` 等待读事件，`D+5d36a0` 比较当前时间与上次读事件时间加配置间隔再加 20 ms。超过时，`D+5d36a8` 至 `D+5d36cc` 把相邻读事件的完整间隔折算为毫秒交给回调。

- `D+632d28` 对 51 及以上的值增加计数并更新最大值。`D+632dac` 另调 `D+8493a0` 打印 `AudioSkywalkReadLoop overwait`。计数条件、打印条件和 SBC 包周期分开核对。
- `btearc1` 停止摘要记 159 次，之后还有 3 次，最长 224 ms，同期 UART 溢出计数为零。224 ms 表示读循环事件间隔。查阅时对齐音频供给、发送等待、ACL 完成和路由切换时间。不能直接推算 UART 丢包数或余音长度。

### 7.5 拟新增的诊断接口

2026-12-22 已增加只读 `kern.annibale.btstat`，`ios-state.py --bluetooth` 会在原有五项后采集它。实现使用 `CTLTYPE_STRING` 和 1024 B 快照，在锁内复制计数，在锁外格式化。字段包括 `session`、`baud_host`、字节与帧计数、`cmd_tx/acl_tx/sco_tx`、`event_rx/acl_rx/sco_rx`、`acl_completed`、坏 H4、旧会话丢弃、附着失败、IRQ 和 pump 次数。

| 字段组 | 更新点与单位 |
|---|---|
| `phase ready ended session first_errno irq_attached addr_source addr_match` | 阶段取 early、rom、download、reset、serve、runtime。失败保留首次失败阶段与正 errno。session 仅在数据会话激活时递增 |
| `baud_requested baud_host baud_verified termios_requested spec_bytes spec_tx spec_rx actual_bytes actual_tx actual_rx` | 分开记录启动请求、主机配置、收到版本确认的速率和 termios 请求。未确认速率填 0。通道容量用 B 和槽数 |
| `irq_count pump_timeout rx_overruns rx_pending_peak rx_ring_peak tx_ring_peak tx_blocked tx_deadline tx_wait_max_us` | IRQ、保底唤醒、溢出、被阻塞的提交和超时按次数统计。队列峰值用 B。等待期用单调时钟，取微秒 |
| `host_tx_bytes wire_tx_bytes wire_rx_bytes host_rx_bytes local_replies bad_h4 stale_bytes rx_attach_fail` | 分别在收槽、GENI 完成、UART 消费、RX attach 时计字节。单独计本地回复次数、非法帧、旧会话清退字节、附着失败。各层包含的流量不同 |
| `acl_tx acl_rx acl_completed sco_tx sco_rx cmd_status last_opcode last_status disconnect_reason` | 以完整 H4 帧计数。`0x13` Number Of Completed Packets 按有效连接求完成包数。只用该事件判断控制器返还信用，不能证明耳机已播放 |

统计从开机开始用 64 位累计，比较同一 session 两次快照差值，跨重启重新取基线。`0x13` 先核对 `plen=1+4×连接数`，再读各项完成数。断连时结清该连接的统计，避免句柄复用。现有 `bt_ios_put`、socket、字符设备和启动日志可能打印参数与地址。新增记录只保留类型、长度、操作码、状态、时间和计数，公开前去除设备标识、载荷与配对材料。

## 8. 宿主验证与构建

### 8.1 已执行的检查

在工作区根目录运行。复核时首条命令 7 组成功，无跳过，其中 5 组内核蓝牙、1 组 BlueTool、1 组 annsh 数值显示。载荷生成 10 项、作业生成 7 项、状态采集 9 项、轮次控制 18 项均成功。`bootargs.py --check` 退出码为 0。测试使用宿主模型，不访问设备。

```sh
python3 -B tools/run-host-tests.py test-bt- test-annsh-sysctl
PYTHONDONTWRITEBYTECODE=1 python3 tools/k90auto/tests/test-make-payload.py
PYTHONDONTWRITEBYTECODE=1 python3 hackios-xnu-userland/userland/test_mkjobs.py
python3 -B tools/k90auto/tests/test-ios-state.py
python3 -B tools/k90auto/tests/test-cycle-state.py
python3 -B tools/bootargs.py --check
```

### 8.2 实现时追加的用例

| 文件与输入 | 必须断言 |
|---|---|
| `test-bt-startup-state.py`，在原 32 路并发、复位预算上加入 PCIe 未启动、cdev、UUID、控制注册、pump、IRQ 逐项失败 | 只启动一次，失败时无成功交接日志，等待者退出，未注册线路不会被 unmask，备用入口不复位 WLAN |
| `test-bt-download-rate.py`，默认表缺省、显式低速、显式高速，换速完成状态 01 后 EDL 身份相同，另测 SoC 或 ROM 变化 | 只有高速请求发 `01 48 fc 01 0e`。以版本确认判定能否下载，tag 17 按实际值写。失败不继续下发补丁 |
| `test-bt-hci-event.py`，`01 5b 0c 01 01` 在所有边界切分，与下一条 `01 4a 20 00` 合并。ACL 正文嵌入 `fc fd fe` 和完整应答字节 | 每条只应答一次，正文不触发代答或换速。保留 65540 B、uint32 回绕、旧 channel 延迟断开、BAUD_LATE 和地址线序用例 |
| 新增内核 `tools/tests/test-bt-skywalk.py`，模拟 `1024/63/63` 请求、`2048/128/128` 实际容量、短 GET、空 UUID、2400000 请求、TX 满、RX attach 失败 | 执行生产回调。首槽只含类型或跨多个槽时保持字节顺序。满时部分 advance 且 sync 返回 0，腾出空间后通知。RX 失败重试字节完全相同 |
| 同一测试用旧控制 fd 先关、候选连接失败、旧 ring 延迟 fini、通知仍在途、无读者期间收到半帧 | 不清新会话、不在持锁时等待通知、不交付旧帧。已收到旧 ACL 头和部分正文后，尾部嵌入 `04 0e` 也不产生新事件 |
| `test-bt-uart-fifo.py`，M 被 CTS 持续阻塞、S 同时完成、暂存只有 1 至 3 B、IRQ 在登记等待前到达 | M/S 状态各处理一次，不重发已写前缀，不覆盖残留数据，不因短时无进展判超时。保持原有双速率和 16/32 倍采样覆盖 |
| `test-bt-bluetool.py` 与顶层打包用例，ready、ended、超时，分别组合 `BLUETOOTH`、`BT_FW`、`REST_ALLOW`、`AUDIO` | 失败只对 boot/init 延后，成功才有厂商字段。核对最终缓存、分立 plist、Mach 服务归属、程序摘要和固件清单。禁止用未定义开关判断作业是否存在 |

### 8.3 修改代码后的构建步骤

第 9 节使用归档输入时跳过本节。需要新镜像时按[开发指南](../development.md#5-构建内核)准备 Xcode、ath12k、用户态依赖和固件，按[构建树约束](debugging-and-collaboration.md#3-沿实际使用的数据追踪源码与产物)核对未提交改动。下面命令仅供后续实施，`BT_BUILD` 使用未登记过的小写名称。

```sh
bash <<'BASH'
set -e
source hackios-xnu-kernel/xnu26/env-macos.sh
BT_BUILD=12377-bt-$(date +%Y%m%d%H%M%S)
export KERNEL_UUID=$(uuidgen)
test -s "$XNU26_ROOT/xnu-deps/build/ath12k/out/ath12k.o"
mkdir -p "$XNU26_ROOT/out"
bash "$XNU26_ROOT/xnu26/build-macos.sh" > "$XNU26_ROOT/out/$BT_BUILD.log" 2>&1
python3 tools/k90auto/register-kernel.py "$BT_BUILD" "$XNU26_SRC"
printf '%s\n' "$BT_BUILD"
BASH
```

- 登记后比对构建树实际源文件、内核 UUID、`kernel.json` 的摘要和新镜像。构建失败立即停止，禁止登记旧产物。构建树已存在时 `xnu26/apply.sh` 不会重新应用补丁。
- 用户态基础输入改变时执行 `(cd hackios-xnu-userland/userland && IOS=../ios26 COMPILE_ONLY=1 bash build.sh)`。仅 BlueTool 源变化时由 `package.py` 重新编译。核对 `flashboot.apfs` 与当前部署匹配。
- 需预检新包时执行 `BT_FW=used BLUETOOTH=1 AUDIO=1 GPU_SPEED=14 JOBS_SOURCE=tools/k90auto/jobs/rc.jobs.interactive python3 tools/k90auto/package.py`，按第 3 节核对 `root/`、`root.apfs` 与 `manifest.json`。后续用同一份包生成基线再复用，避免两轮独立打包引入其他变化。

## 9. 真机对照与回退

### 9.1 已核对的历史输入

`docs/progress/evidence/k90auto/reuse-p6-pinsb-quiet/manifest.json` 记录的内核为 `12377-p6-pins`，登记时工作树有未提交改动。该轮未传 `bt_baud`。内核、启动卷与 handoff 摘要均匹配，旧清单的 ramdisk 路径已失效。`run-auto.py:211` 会拒绝直接复用旧轮次。已找到与旧清单及同目录打包记录均匹配的归档辅助盘，`boot_profile.check_firmware` 对归档清单的检查通过。

`docs/analysis/local/p6-ref2/pinsb/late-bt.json` 中五个查询均成功，读到 `bt_ready=1 bt_ended=0 bt_piece=40 bt_uart_baud=115200 bt_uart_rx_overruns=0`。高速实测使用另一份内核，不能推断 `12377-p6-pins` 已经完成高速验收。

| 输入 | 本次只读复核的 SHA-256 |
|---|---|
| `hackios-xnu-kernel/out/xnu12377-p6-pins.bin` | `8535db95adb20a311da585ddfc4b395d7d840d076fd17155236c9f087cfbae7d` |
| `docs/analysis/local/p6-ref2/bt2/root.apfs` | `4125b26c01883cd454e4692895610e31aade4eb856141ca0303aecfae7ee34cb` |
| `hackios-xnu-kernel/userland/flashboot.apfs` | `02eb9dc0a9ae74c05ee57727bf5965b6d9713a60dce1bd3570f080afd621da6b` |

以上文件属本地归档。缺少任一文件、设备系统已更新或无法确认兼容时，按第 8 节建立新基线，替换下文 `BT_KERNEL`、`BT_ROOT` 与 `BOOT_IMAGE`。已有镜像不包含当前完整默认表字符串，`make-payload.py` 会补上未显式指定的默认值。以新生成的清单为两轮共同基线。

按 `make-payload.py` 的段末地址和 16 KiB 对齐算法，内核后至常驻启动卷前可用 38584320 B，归档辅助盘对齐后占 37093376 B。按下方参数在内存中复算，计入 17 字符地址占位和主机时间后，两档命令行分别为 836 和 837 B。`xnuloader/mkpayload.py` 为 loader 预留 174 B，模板上限 849 B。`run-auto.py` 加时间时按 162 B 预留。两轮均省去历史轮的 `fb_overlay=1`，按较小上限检查，彼此只差 `bt_baud`。未生成新镜像。

### 9.2 生成与对照命令

下列命令供后续验证阶段使用。本轮未执行。先阅读[真机手册](device-test-playbook.md)、[双系统部署](dual-boot-setup.md)与[引导切换 SOP](device-boot-target-sop.md)。由唯一 device 成员执行，确认软件恢复可用、序列号有效且输入与当前设备一致。每批最多三轮，每轮只改一项。使用相同的 Bash 会话，在工作区根目录操作。

**准备阶段**先核对上表摘要和本地 Wi-Fi 地址配置，避免输出地址原值。`make-payload.py` 只生成载荷，保留打印出的轮次目录。

```sh
export K90_EVIDENCE=docs/progress/evidence/k90auto
export BOOT_IMAGE=hackios-xnu-kernel/userland/flashboot.apfs
export CPU_ARGS='cpus=4 bootcpu=7 small_cores_after=0'
export GPU_SPEED=14 MEMSIZE=340000000 IDENTITY=v57
BT_KERNEL=12377-p6-pins
BT_ROOT=docs/analysis/local/p6-ref2/bt2/root.apfs
BT_RUN=bt-$(date +%Y%m%d%H%M%S)
BT_BASE="$K90_EVIDENCE/kernel-$BT_KERNEL-$BT_RUN-base"
BT_LOW="$K90_EVIDENCE/reuse-$BT_RUN-low"
BT_HIGH="$K90_EVIDENCE/reuse-$BT_RUN-high"
python3 tools/k90auto/make-payload.py "$BT_KERNEL" "$BT_RUN-base" "$BT_ROOT" 'touch_lat=0 gpu_log=1 bt=4 bt_baud=115200'
```

**第一轮**使用低速启动，读取状态，做扫描、配对、断开和同次开机重连。专门播放需要另获用户同意，先说明时长和音量。未获同意时停在静默检查。不要将旧试听与不同配件的结果直接比较。

```sh
python3 tools/k90auto/cycle.py "$BT_RUN-low" --reuse "$BT_BASE" --require-wifi --tour 'home@3*2'
python3 tools/k90auto/ios-state.py "$BT_LOW" --bluetooth --output "$BT_LOW/bt-start.json"
```

**第二轮**保留配对关系、配件、媒体源、音量和 Wi-Fi 频段。先看重启后自动重连，再手动点选，分开记录结果。使用第一轮相同的 `BT_BASE`，只变更速率。

```sh
python3 tools/k90auto/cycle.py "$BT_RUN-high" --reuse "$BT_BASE" --boot-args 'bt_baud=3000000' --require-wifi --tour 'home@3*2'
python3 tools/k90auto/ios-state.py "$BT_HIGH" --bluetooth --output "$BT_HIGH/bt-start.json"
```

- 每条命令失败即停。每轮到桌面后先看 `render-report.txt` 的 restart、GPU 与屏幕状态。若未留在 iOS，先按手册排查。`ios-state.py` 的 `complete` 只说明遍历结束，逐项查 `commands[].exit` 和 `stdout`。旧版 annsh 曾把无符号整数显示成字符，非十进制、仅报告字节数或缺失时标为未知。不能用清单要求的速率代替读回。
- 比较两轮 `manifest.json` 中 `kernel`、`ramdisk`、`resident_boot` 的 SHA-256。用 `boot_profile.boot_options` 和 `effective_options` 检查 `pcie=10 pcie_power=1 pcie_bt_en=1 bt=4`，确认无 `bt_probe`、`bt_fake`、`bt_short` 或 `bt_vsc` 覆盖。两轮参数只允许 `bt_baud` 不同。整份 handoff 的摘要会随参数改变。
- 每个场景结束重取 `--bluetooth`，使用不同的 `--output` 文件名。实现 `btstat` 后同一次加 `--sysctl kern.annibale.btstat`。每轮保存实际速率、启动阶段、服务 PID、计数差值、外设类型、协商格式、开始和停止时间。原始报告留在本地，公开摘要去除地址与设备名。
- **第三轮按结果选择一项。** 高速成功时再次用相同高速参数启动，检查同速重启重连。高速异常时用 `python3 tools/k90auto/cycle.py "$BT_RUN-rollback" --reuse "$BT_BASE" --require-wifi --tour 'home@3*2'` 恢复低速。确认 `ready=1 ended=0`、115200、Wi-Fi 与桌面。旧版 `bt=3` 仅作内核扫描诊断。`BLUETOOTH=0` 是打包选项，不能改变已复用的辅助盘。

## 10. 验收矩阵与发布条件

每次连接以实际完成时间为起点，记下配对确认、路由可选、START、首个媒体 ACL、暂停请求、SUSPEND、可听声音结束和断开时刻。没有时间戳的主观反馈单列。发生错误时保留最早异常和紧随的首个状态变化。比较两轮时先确认 codec、帧长、间隔和对端一致，协商格式变化时重算第 1 节的负载。

| 场景 | 动作与通过条件 | 未通过时先检查 |
|---|---|---|
| P6 启动 | 核对 ROM、下载片数、Reset、控制连接、`bt_ready=1 bt_ended=0`、实际速率与 Wi-Fi。复核设置页可打开、滚动、退出 | `bt_piece=0` 时查是否执行 ROM 查询、CTS、QCA 转储和复位阶段。`piece=40` 后仍失败查 Reset、IRQ 和交接 |
| P6 关闭再开启 | 从设置关闭再开，重进蓝牙页。新通道能初始化并扫描，无旧命令完成、重复启动或跨会话数据。再做锁屏唤醒 | 先区分 socket 关闭、channel 销毁、IBS 和蓝牙物理供电。控制中心断开与设置关闭分开记录 |
| P7 名称和发现 | 使用临时非个人名称保存并重启，核对本机名命令成功、对端重新发现后的名称，恢复原名。同一双模设备进入配对模式，分别检查 Classic Inquiry 与 LE 扫描 | `0401` 对应事件 `02/22/2f`，`200b/200c` 对应 `3e/02`，扩展扫描 `2041/2042` 对应 `3e/0d`。区分收到报告、系统过滤和界面显示 |
| P5 持久化 | 经典耳机和需绑定的 BLE HID 各自完成首次配对、断开再连、设备重启、手机重启。无重复确认，加密成功，媒体或 HID 输入恢复 | 对比首次和重连的事件、地址一致性与 ESE 返回。自动连接失败但手动免配对成功时分开跟踪连接策略与持久化 |
| P5 A2DP | 用户同意后低音量播放同一音源，先短试听再延长，记录实际时长、codec、帧间隔、音频路由和断续。暂停、恢复、停止、切回扬声器均成功，无新增溢出、超时或异常断连 | 无路由查第 7 节注册。START 后按媒体供给、ACL 提交、UART 完成、控制器确认的先后顺序定位。协议暂停确认与可听余音分别记录 |
| HFP/SCO | 使用获准的双向语音场景，核对服务连接、codec、同步连接完成事件 `0x2c`、上下行实际收听与挂断释放，随后 A2DP 恢复 | 先核对 SCO 数据源、路由和 offload。仅在协商走 HCI 时要求双向 `03` 流量。无合适对端时保留待验证 |
| Wi-Fi 共存 | 保持媒体与配件不变，分别比较不扫描与扫描、2.4 GHz 与其他可用频段。检查默认路由、吞吐与音频中断时间是否一致 | 只有重复出现相关退化时再单独试验 `qbt_coex_clamp_le_scan_cmd` 的窗口限制，同时验收发现延迟和漏报 |

达到高速启动、扫描、配对持久化、媒体播放、停止和共存条件后，建议在 `annibale_boot_defaults.h` 的 `bt=4` 后增加 `bt_baud=3000000`。保留显式 `bt_baud=115200`，不改 ROM 初始速率及 `BT_BAUD`。更新默认表后重建匹配内核，复核 `boot_profile.py`、`make-payload.py`、`cycle.py` 和 `xnuloader/mkstandalone.py`。同时检查日常与发布载荷中的实际参数及内嵌默认值，再按[发布清单](release-checklist.md)验收。

对 `bt=1/2/3` 诊断载荷，新增默认表会影响进入下载的模式。低速扫描对照应显式指定 `bt=3 bt_baud=115200`。LE Audio 需要先确认支持 ISO 的用户态入口、控制器能力、建链和音频路由，当前 H4 试验不能验收这项能力。

## 11. 2026-12-22 实现与真机进展

- `bt=4` 未显式提供 `bt_baud` 时已选择 3 Mbaud；显式 `bt_baud=115200` 保留低速对照。`annibale_bt_ios_serve()` 在 `bt_ready=1` 前把实际速率写入 IOKit `transport-speed`，并发布小端 4 B 的 `transport-encoding=1`。
- 运行期 ISR 只屏蔽 GIC、递增事件序号并唤醒；`bt_pump_thread` 独占 `annibale_bt_uart_poll()`、S 状态清理和接收重启。等待前先登记等待并复查事件序号，覆盖 unmask 与休眠之间的中断窗口。
- Skywalk 只允许一个数据会话。`pre_connect` 记录候选通道，`connected` 才发布活动通道；`pre_disconnect` 等待在途收发和通知结束，再丢弃旧会话已发布字节。旧 H4 半帧按已有长度状态排空到边界，避免从正文重新寻找类型。
- TX 按 `kern_packet_get_data_length()` 发送完整 packet，要求总长与首 buflet 数据长度一致；多 buflet 或截断布局返回 `EPROTO`。RX 继续按 1024 B 分段，消费者负责跨槽解析。
- 控制 socket 已校验 `{slot,tx,rx}` 请求与实际 provider 能力，并实现 72 B termios 的 GET/SET。K90 实测请求为 `1024/63/63`，实际 provider 为 `2048/128/128`，termios 请求 3 Mbaud 成功。
- 已增加 `kern.annibale.btstat`，并让 `ios-state.py --bluetooth` 采集。字段覆盖会话、主机和线侧字节、命令/ACL/SCO 帧、控制器完成包数、本地回复、坏 H4、旧会话丢弃字节、附着失败、TX 布局错误、IRQ 与 pump 次数。
- 2026-12-22 的 `12377-bt-2026122205` 轮次在持久化蓝牙开启状态下读到 `bt_ready=1 bt_ended=0 bt_uart_baud=3000000`，`bluetoothd` 保持 PID 47、`session=1`，坏 H4、RX 溢出、附着失败和 TX 布局错误均为 0。重启后仍能读取已配对设备 `SN01` 的设置，配对记录跨启动保留。
- 关闭态启动问题已定位到 23G90 `bluetoothd` 的 `sub_100581080`：`defaultPoweredState=off` 分支仍依次调用 `power_on` 和 `power_off`，后台按需拉起时会让 Settings 短暂读到开启状态。`tools/k90auto/package_bluetooth.py` 在核对 23G90 SHA-256 后把偏移 `0x581208`、`0x581210` 两条调用替换为 NOP，再原地更新签名的页哈希，entitlements 不变；发布包不带这个程序，由 `assemble.py` 从用户的 IPSW 生成；打包配置使用 `KeepAlive=False`。
- 真机在持久化关闭状态启动后，`bluetoothd` 常驻、`session=0`、HCI 流量为 0，设置页稳定显示关闭。打开一次后状态变为 `on`、`session=1`；再次关闭、等待、再打开以及快速关开均成功。关闭路径仍会让旧进程退出并由按需启动拉起一次，但新进程停在关闭态，不再产生瞬时开启或设置页卡住。
- A2DP 真机连续播放超过 10 分钟，耳机连接期间累计 `acl_tx=44226`、`acl_completed=44226`，`bluetoothd` PID 391 未变化，`session=3`，坏 H4、RX 溢出、RX 附着失败和 TX 布局错误均为 0。暂停后 ACL 停止增长，恢复后继续增长；断开 SN01 再手动连接成功，PID 与会话保持不变。
- 最终源码在已测 `12377-bt-2026122207` 上补充单控制 socket 所有权和 `ring_init(NULL)` 清理，重新构建为 `12377-bt-2026122208`（SHA-256 `8405362d…3cc1c`）。宿主测试和打包已通过，设备被其他验证占用，最终镜像尚待一次开机与短时音频 smoke。
- 剩余真机门包括：重启后的自动重连、HFP/SCO 双向语音和 Wi-Fi 吞吐对照。A2DP 已有连续 10 分钟协议层数据，听感验收仍需保留人工试听记录。LE Audio 当前没有可用的 ISO 传输：内核仍按 H4 类型 2/3/4 组织音频字节，23G90 的 H4 接收分支也拒绝类型 5，不能借本次 HCI 测试宣称支持。
