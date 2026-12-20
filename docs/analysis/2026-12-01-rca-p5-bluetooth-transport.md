# P5 蓝牙配对与音频根因排查（2026-12-01）

跟进：docs/backlog/platform.md P5。日期：2026-12-01。适用版本：分支 k90-port 当前工作树。分析范围：只读静态源码与既有真机记录复核。逐条出处见 `out/rca-2026-12-01/p3/notes.md`（P5 已确认 25、推测 3、缺口 6）。

后续更新（2026-12-20）：本文第 3 节的 16 KiB 接收环与 `bt_rx_lost` 是 2026-12-01 工作树的状态；当前源码已改为 128 KiB 环，运行时计数为 `kern.annibale.bt_uart_rx_overruns`。当前设计见 [K90 蓝牙 HCI、配对与 A2DP 接入方案与详细设计](../plan/2026-12-20-bluetooth-design.md)。

## 1. 结论（部分定因）

启动握手（P6）与运行期 H4 异常分别跟踪。`b5r42` 通过旧 BT_EN/CTS 场景；首发等待 100 ms 的 16 次启动中仍有一次 ROM 握手失败，见第 14 节。12 月 20 日现场确认控制器在 ROM 查询超时期间持续输出转储，独立复位后恢复，见[第 26 节](#26-p6-低速握手失败后的蓝牙服务重启)。运行期改为 H4 整帧发布（`59b10d6b`），宿主通过分包、队列续读和下标回绕。`btearc1` 已建立 A2DP 流，实际音频仍断续，3 Mbaud 切换超时，见第 15、16 节。

## 2. 现象与已有记录

- `b5r42` 只验证蓝牙硬复位、固件下载、向 bluetoothd 上报 LE 广播和 locationd 扫描，且零 CTS 卡死；该轮没有 pairing、ACL/L2CAP/SMP、A2DP 或 HFP 验收。
- 配对协议主体在 bluetoothd 用户态，内核职责是无损转发 HCI 命令、事件与 ACL；Classic pairing、LE SMP、A2DP、HFP/SCO 在 11-30 仍全部没有真机验收结论。
- 11 月 24 日前后 30 个 `12377-s21-*` 轮次中，25 轮完成补丁/NVM 下载并移交 bluetoothd，5 轮在读取 ROM 版本前收到超预期厂商事件流并 TX 超时。
- 这批轮次没有 3 Mbaud 协商记录，配对密钥持久化、重连与音频路由仍缺复测。

## 3. 12 月 1 日基线与旧传输路径

- `AnnibaleBTGetAddress()` 统一从 `/chosen/mac-address-bluetooth0` 取 6 字节地址，缺失时才用编译期 fallback；IOKit bluetooth 服务发布三个地址键，Ready 后用芯片读回地址更新服务。
- NVM tag 2 在下载前改写为该地址，并按 TLV 线序倒序填入 6 字节；宿主测试逐项断言一致。
- Skywalk 会话隔离按 channel 判断，旧 channel 的延迟销毁不会清掉新会话；宿主测试已覆盖。
- H4 ACL 接收边界使用完整 16-bit 长度，4096 字节 ACL payload 的嵌入 IBS 字节不被误过滤、接收长度完整；SCO 与 event 也有边界解析。
- `bt_answer_vendor()` 只在 `packet[0]==0x01` 且 `n==4+packet[3]` 时本地应答，不满足则透传，避免 512 字节块被误吞。
- `0xFC48` 特殊路径先真实下发芯片并等待 Command Complete，再切主机 UART；写失败或无确认时合成错误事件并返回 true，避免二次下发。
- `bt=4` 启动序列在固件/NVM 下载、HCI Reset、读地址与版本后，只有 boot-arg `bt_baud=3000000` 才主动切 3 Mbaud；cycle.py 默认参数不含该项。
- bluetoothd 初始化契约包含 HCI Reset、版本/支持命令/特性/地址读取、事件掩码、Simple Pairing、LE Host、缓冲区、流控与 `Write Default Erroneous Data Reporting`；`0x0c5b` 是关键硬契约。
- 内核已补 supported commands octet 18 的 bit 2/3；`0x0c5a/0x0c5b/0x204a` 本地应答存在，`0x204a` 的拦截动机是避免 WCN7850 切到 Extended Advertising 后拒绝 legacy scan。
- `com.apple.bluetoothd.plist` 打包时指向 `/annibale/bin/bluetoothd`，设置 KeepAlive、`BT_HCI_TRANSPORT=H4:POSIX` 与 `BT_CHIP=ACI BT`。
- `BTAudioHALPlugin.driver` 在系统盘存在；自定义 `AnnibaleAudio.driver` 只 bind 同名子目录，不会覆盖整个 HAL 父目录或 sibling 插件。
- A2DP 的 AVDTP/L2CAP/ACL 在 bluetoothd 内，CoreAudio 侧经 `BTAudioHALPlugin` 与对应 XPC 配合；`bluetoothaudiod` 主要覆盖 LE Audio。
- 接收环容量 16 KiB，写满时 `bt_ring_put_byte()` 丢弃新字节并递增 `bt_rx_lost`；该计数没有运行时 sysctl 或日志输出。
- `bt_ring_fill()` 即使在 ring 满导致字节被丢弃时仍按 UART 输入推进 H4 包边界状态，但输出给 bluetoothd 的字节流没有补偿、整包丢弃或错误标记，HCI 帧边界因此错位。
- 接收泵线程等待中断或 20 ms 保底轮询；UART 是 FIFO 轮询、无 DMA，RX 依赖 IRQ/轮询与 RTS/CTS 背压。
- UART 写路径在持 `bt_ring_lock` 时同步等待最长约 1 秒并轮询 RX；大 ACL 写入期间接收路径不能在 ring 层并发消费，只能先堆积在 UART 私有 4096 字节缓冲。
- Skywalk TX 只取每个 packet 的第一个 buflet 写入 UART；是否会产生多 buflet HCI/ACL packet 没有契约证据。
- `bluetool` 等待 `kern.annibale.bt_ready` 最多 40 秒，但无论 ready 是 0 还是 1，都在 XPC 回复写 `result=0`。
- `0xFC48` 在芯片确认后若主机切频失败，只回滚主机 UART 并返回 true；没有向芯片发回退命令，也没有合成明确错误事件，可能留下双方波特率不一致。

## 4. 推测

- A2DP 最高风险仍是 UART/ring 传输层：115200 baud 无法承担常规立体声媒体流；3 Mbaud 下也必须证明 HCI 信用、ACL 分片与 ring 消费跟得上。
- 配对本身在低到中等 HCI 流量下可能已能工作，因为初始化、地址、事件和 ACL 边界修复都在；更可能先暴露的是经典 pairing 后持续 L2CAP/A2DP 流量。
- 默认不启用 `bt_baud=3000000` 是最明确的配置级缺口；iOS bluetoothd 的 Apple ACI 初始化不会主动发 Qualcomm `0xFC48`，不能指望 bluetoothd 自行提速。

## 5. 已排除的原因

- BD_ADDR 来源不统一、ACL 16-bit 长度截断、vendor 本地应答误吞长包、`0xFC48` 失败重发：四项均已修复并有宿主测试，不能再作为当前未知失败的首要解释。
- `BTAudioHALPlugin.driver` 缺失或被 `AnnibaleAudio.driver` 遮蔽：已排除，插件存在且 bind 不覆盖 sibling。
- bluetoothd 未按项目打包放行：已排除，plist 指向 `/annibale/bin/bluetoothd` 且带所需环境变量。

## 6. 修复方向

`59b10d6b` 已将发布粒度改为完整 H4 帧，并记录串口速率和接收 FIFO 溢出指示。下一步确认切速后两端实际波特率，再验收配对密钥及重连、持续播放和停止。真实高负载下的满环行为与 HFP/SCO 单独验证。

## 7. 缺口与所需条件

- 没有 Classic pairing 的 ACL 建链、Link Key、IO Capability、User Confirmation/Passkey、Authentication、Encryption 与 Pairing complete 真机日志。
- 没有 LE SMP 配对、密钥分发、重连加密恢复与地址解析真机日志。
- 修订后的宿主回归覆盖队列满后的续读及回绕；真机高流量满环行为未验证。
- 真实耳机已建立 ACL、协商 SBC 并报告 AVDTP START/SUSPEND；连续播放、重连、断连率和 HFP/SCO 路由仍缺验收。
- `BTAudioHALPlugin` 与 bluetoothd 的 XPC 建链、AudioPipe/Skywalk 媒体通路运行时语义未验证。
- Skywalk packet 是否可能跨多个 buflet、`btsk_bufsz` 是否恒大于最大 HCI 帧、kernel pipe packet 边界契约均未证明。

## 8. 轮次与产物

先静默核对切速命令、应答与两端速率。切速通过后，使用同一耳机验收配对、重连和持续传输；实际听辨前征得用户同意并从低音量开始。HFP/SCO 单独验证。已有真机结果见第 11 至 16 节。

## 9. btvr1/p22r2 取证：两种死亡病型（2026-12-01 深夜）

批 4 与 btvr1 验证轮揭示 bluetoothd 死亡存在两种机制完全不同的病型，完整取证在 `out/rca-2026-12-01/btvr1-analysis.md`。

**病型一（p22r2 型，boot 握手失败）**：boot 阶段蓝牙芯片握手失败（内核日志 `bt: uart tx deadline`、`bring-up ended without the chip ... answer ENXIO`），transport 从未建立。bluetoothd 每次死亡均为 transport-init ENXIO 触发的 `[CBCrash] Bluetooth fatal error - crashing { reason=1201 }`，由 bluetool 脚本 40 秒 bt_ready 超时双节拍驱动，间隔严格 86.08 秒，与负载无关；launchd 多次后递增节流（重生间隔 160/320/640 秒）。

**病型二（btvr1 型，传输层完成事件错乱）**：boot 握手成功、transport 正常工作。死亡前 3.8 秒三条不同类型 HCI 命令（WRITE_SCAN_ENABLE/VENDOR 0xFDB2/INQUIRY）同一微秒内全部报 `HCI expected event ... STATUS 129` 且扫描启动 `Failed to start scanning with result 627`——RX 流同期存活（inquiry 结果事件仍到达），失败集中在命令完成事件配对上，指向传输层完成事件批量丢失/错乱（H4 帧错位候选，与本文件第 7 节 ring 溢出不可观测缺口吻合）。随后扫描重启 `STATUS 718` 失败，bluetoothd 打 `Bluetooth error - restarting { reason=718 }` **主动自重启**（非 crash、非 jetsam），39ms 后重生、1.1 秒恢复扫描。触发相位：设置蓝牙页退出驱动的扫描重配（全轮约 400 次同类操作仅失败 1 次）。

**cpus=7 因果推翻**：38 轮 boot 握手失败签名审计（boot 初期 15 快照内 `uart tx deadline`/`bring-up ended without the chip`）命中 9 轮（23.7%）：s2s/eng16r1/g35a/m2r6/m2r7/p22r2/s1aa/p23r0/uni2——cpus=4 轮次占多数，cpus=7 三轮仅 p22r2 命中。批 4 中观察到的「cpus=7 特异性崩溃」是小样本巧合，真实因果链是握手失败概率病→crash 循环，与 CPU 配置无关。注意 m2r6/m2r7 虽有失败签名但后续相机蓝牙功能正常——部分失败为暂时性可恢复，p22r2 的特殊性在 transport 永久未建立。

**方法学修正**：`bt: the chip refuses command 0x35b7` 行经内核源码核对为字节流裸扫错位误读（苹果广播制造商数据字节 `04 0F 05 90 00 B7 35` 恰好匹配扫描模式），非真实芯片拒绝，既往引用该行作证据的记录应复查。

**下一步**：（1）`bt_rx_lost`/UART 缓冲溢出/shim 注入三项可观测性落地后重跑；（2）反编译 bluetoothd 定位 STATUS 129/718 与 result 627 语义；（3）boot 握手失败的 baud/时序/kernel uart 配置审计——23.7% 发生率本身是最高优先级的传输层缺陷。


## 10. 传输层病型机制闭环：H4 帧边界错乱与内核丢字节路径（2026-12-02）

bluetoothd 反编译完成，传输层病型（btvr1 型）三个关键数字语义落定：

- STATUS 129=`OI_STATUS_RESET_IN_PROGRESS`：传输层判定设备复位后 HCI 层统一清空待完成命令——批量报错由 `DeviceHasBeenReset` 先行触发，三条命令均未收到线上 `0x81`。
- result 627=`OI_HCI_DEVICE_NOT_INITIALIZED`：复位后控制器尚未重新就绪，扫描命令在本地被拒（`(status=65535)` 表示无控制器状态字节）。
- STATUS 718=`OI_HCIERR_INVALID_PARAMETERS`（700+HCI `0x12`）：扫描重启失败参数错；`(status=65535)` 不能单独证明 `0x12` 确由芯片线上返回，需 PacketLogger 确认。
- 自重启链受控：`Scan stopped improperly`→`restarting reason=718`→关闭 PacketLogger/XPC 退出、launchd 重生；无 SIGABRT 现场。

**帧边界错乱直接证据**：复位前 0.506s 出现 `Stack.TRANSPORT unknown packet type received 0`——controller→host 的合法 H4 类型只有 2/3/4，收到 type 0 说明 bluetoothd 读到的字节流已发生帧边界错乱。与 UART/H4 字节丢失或错位假设高度吻合。

**内核侧丢字节路径**（`annibale_bt_ios.c:73-79/143-153`）：内核丢弃非法边界字节，且在 16KiB `bt_ring` 满时丢弃已解析字节；丢字节位置未定——UART 线、SE14 RX、ring 溢出、Skywalk 交付四级均可能。

**修复方向排序**：（1）消除 TX 最长 1s 同步等待造成的 RX 饥饿（优先，TX 等待期间 RX 无服务）；（2）扩大或双缓冲 RX ring；（3）可观测性落地——`bt_rx_lost`、UART RX overflow、TX 等待期 RX 积压、ring 丢弃偏移、逐 H4 type/length 统计；（4）PacketLogger 抓包验证 `0x12` 线上性。boot 握手失败型（23.7% 跨配置概率）与传输层型同源于 UART/GENI 链路的字节级可靠性，修复 UART RX 路径对两病型均有收益。

## 11. x4p5r1 验证轮判决：机制层修复成立，统计层证据不足（2026-12-02）

x4p5r1 轮（kernel-12377-x4p5rx1，2026-12-02 凌晨真机，bt=4、cpus=4、全程 115200 baud、455 秒 96 快照）完整验证分析在 `out/rca-2026-12-01/p5-uart-validation.md`，本节计数与行号出处以该报告为准。

**判决一：机制层修复成立，传输层修复与可观测性本体可收口。**

- 字节级闭合：`rx_bytes` 减 boot 基线与 h4 event 字节在三个独立采样点完全相等（diff 全零）——bluetoothd 驱动芯片期间进入 RX FIFO 的每个字节都是合法 H4 event 包的组成，无线上噪音、无 IBS 混入、无截断包。
- boundary/ring/retract/rxbuf 反压/TX 超时五项计数在全部 107 组状态中全程为零；bluetoothd 自报扫描 dropped pkts 108 行全零，应用层与内核层两个独立计数口径互证。
- TX 等待期 RX 服务激活：`rx served in tx` 从零单调增至 134 B、共六段增量，修复针对的 TX/RX 并发窗口真实发生至少六次。
- 流量真实性四重印证：百余次扫描重配（btvr1 死亡链的直接触发操作类别）全部平稳通过、真实环境广播高峰、版本读取与握手完整、事件流全程匀速增长。
- 加固证据：GPU fault 停转引发系统级动荡（SpringBoard 崩溃循环 8 个 pid、bluetoothd 的 XPC 客户端成批断开重连 17 次）的窗口内蓝牙传输零异常，bluetoothd pid 46 全轮唯一、`Stack did start` 仅 1 次。

**判决二：统计层证据不足，单轮零死亡不能作为发病率下降的统计证据。**

- 对照轮 p22r0/p22r1（老内核 cpus=4）在完整触发器压力下（97/105 次经典 inquiry、93/103 次设置页手势、65 分钟）同样全程零死亡——「cpus=4 单轮 bluetoothd 不死」在对照组先验中本就常见。
- 本轮时长仅 7.6 分钟且 inquiry 零次、设置页手势零次，btvr1 完整触发器（经典 inquiry+设置页扫描重配并发）只命中弱化版（纯 LE 扫描重配百余次）。
- boot 握手成功单样本对 23.7% 概率病没有判决力；RX hook 在 bring-up 完成后才注册，修复对 boot 型的收益本轮无法体现。

**判决三：TX 慢写分布系 boot 固件下载线速物理必然，不构成缺陷。** 1173 次慢写全部来自 boot 期 1133 片固件+40 片 NVM 下载——平均每片约 243 字节、115200 baud 线上时间约 21 ms，超 5 ms 慢写阈值是线速物理必然；运行期 writes +375 中 slow 仅 +3（0.8%），唯一有个体行的一发 245 字节实测 22.4 ms 基本即线速时间，无 CTS 异常卡死迹象。

**残余风险与收口边界**：

- acl 0 字节、sco 0 字节、配对零发生——高带宽与配对场景完全未覆盖，ring 水位（采样峰值 16/65536 字节）、retract 机制、3 Mbaud 均未受真实压力；backlog P5 的配对与音频验收不能收口。
- retract 路径在任何环境都无证据：本轮零触发，且宿主测试 `tools/tests/test-bt-hci-event.py` 的 mock `bt_ring_put_byte` 是不含 `bt_pkt_cut` 逻辑的简化版，只覆盖 4096 字节 ACL 长度解析——「ring 满时整包丢弃可恢复」的设计承诺未验证。
- boot 握手失败型（23.7% 发生率）的修复收益未验证：RX hook 在 boot 路径不生效；该病型靠每轮真机测试累积 boot 握手成败一行记录即可，不需专门轮次。

**下一步**：第二轮专项验证一轮两阶段——第一阶段默认 115200 baud 做真机经典配对，设置页手势驱动 inquiry+LE 扫描重配并发（btvr1 触发器完整版），完成配对、断开、重连并抓 ACL/L2CAP/SMP 包计数与 btstat 水位；第二阶段同轮 `bt_baud=3000000` 重启后做 A2DP 短播放，压高带宽 ACL 流量考验 ring 水位与 retract。播放出声必须先征得用户同意并从低音量开始。

## 12. ms(100) boot 握手对照修复与累积统计（2026-12-02）

**修复内容**：bt boot 握手轮询间隔 ms(100) 对照改动（上游 Pixel 移植补丁同源），随 x4f4 起进入内核累积统计——每轮真机 boot 自动累积一行握手成败样本，不占专门轮次。早期「TX-DEADLINE-PRESENT」记录为 grep/gzip 误报已修正。

**累积样本（ms100 修复后）**：g35g/g35h/g28v1/s11b/g28v2 五轮 boot 握手全部成功（5/5）。对照修复前 38 轮审计 23.7% 失败率，5/5 方向正面但统计未显著（p≈0.26，二项检验），继续自动累积。判定标准：若修复无效，失败率 23.7% 下连中 5 次的概率约 26%——样本量不足以区分「修复有效」与「运气」，累积到 10+ 轮后重估。

**搭车判决修正**：g28v2 轮蓝牙行审计中发现 `getCrashAnalyticsSamplingRate` 等正常行易被关键词误命中——统计只认 `uart tx deadline`/`bring-up ended without the chip` 两签名行，手工复核确认。

## 13. 原 sdp1 载荷的相邻两次启动

review1202 与 reviewg27 的 manifest 中，内核、启动载荷、ramdisk 的 SHA-256 和启动参数相同。两轮在同一设备上都进入了 iOS 桌面，蓝牙 ROM 握手结果不同。

- review1202 在第一条 ROM 命令前记录 185 字节已进入接收缓冲，随后多次发出 `bt: uart tx deadline`。第 8 份周期快照已有 `bt: stop: rom: no version answer at oversampling 16 or 32` 和 `bt: end after step 2`。
- 12 月 14 日 [P23 锁屏对照](2026-12-01-rca-p23-idle-power-gap.md#1125-gpu-与无线芯片的锁屏对照12-月-14-日)的 `radio0` 轮再次出现 ROM 版本查询无应答，发生在下载固件之前。`normal`、`ifpc` 和 `restore` 轮均完成复位并交给 `bluetoothd`。尚未确定此次超时原因。
- reviewg27 的同序号快照记录 115200 baud、16 倍采样，随后收到 `bt: version from ROM` 并开始传输固件。两份日志来自各轮的 `run/s008.log`。

这组对照再次显示同一载荷可以出现两种结果，配置差异不能解释这两次启动的分叉。首条命令前的接收字节与后续超时同现，尚缺蓝牙芯片启动状态和流控引脚的同时读数来确定因果方向。两次读数只用于握手分析。

## 14. 100 ms 首发等待的后续启动记录

核对 8 个实验内核 `x4f4、x4f5、s11p1、p20sp、apfsp、gfrag、devp、vfsp` 的实际 Mach-O 和各轮 manifest 中的 SHA-256。反汇编的 `_bt_thread` 在首次 UART 配置成功后以 100 和 1,000,000 为参数调用 `delay_for_interval`，随后轮询接收缓冲。在与上述内核一致的 16 次启动中，15 次有 `bt: version from ROM`，1 次进入失败分支。

成功轮为 g35g、g35h、g28v1、g28v2、s11b、g33v2、g33v3，以及 p20r1、p20r2、p20r4～p20r9。失败轮 p20r3 的 `kernel-12377-apfsp-p20r3/run/s004.log` 有 `uart tx deadline`、`no version answer at oversampling 16 or 32` 和 `end after step 2`。延长到 100 ms 后同一类失败仍然发生。该组还改变了其他实验输入，未与 50 ms 随机交替；从这组启动无法单独估计延时对失败率的影响。

## 15. 12 月 2 日实际耳机连接与播放

21:13:00.046，bluetoothd 报告 H4 包类型无效，约三秒后系统启动了新的 bluetoothd 进程。21:26:25 至 21:29:35 再次测试时，系统日志记录了八次相同类型的传输错误，多次更换蓝牙服务进程。

21:28:19.183，耳机建立了 ACL 连接，约 1.52 秒后断开。21:29 的多次连接中，AVDTP 音频流从 STREAMING 退到 OPEN。随后一次连接协商了 44.1 kHz 的 SBC。用户听到间断的声音，最后回到蓝牙设置时显示未连接。

旧驱动会在控制器的 H4 帧仍未收全时向系统提供已到达的前缀。若其间产生本机命令应答，应答与剩余帧可能交错。宿主使用普通 ACL 分两次到达的对照，在旧源上确认了提前可读。候选内核 `12377-bth4fix1` 改为整帧收齐后发布，并记录串口配置速率与接收 FIFO 溢出指示。宿主回归验证了分包、队列满后的续读以及下标回绕。此次真机日志没有保留每个错误字节在串口和系统两端的对应位置。

## 16. 候选内核试听与串口速率

`btearc1` 轮运行 `12377-bth4fix1`。22:23:28.024，耳机确认 AVDTP START。22:23:37.893，手机音频层通知停止。约 275 毫秒后耳机确认 AVDTP SUSPEND。用户仍听到断续，并在手机停止后短暂听到耳机余音。现有记录可测协议暂停时间，无法用它计算余音时长。

停止摘要记录 159 次 `AudioSkywalkReadLoop overwait`，截至停止后的日志还有 3 次，最长 224 毫秒。试听前后蓝牙和音频服务的 PID 一致，接收 FIFO 溢出计数为零。22:23:33 和 22:24:04 的串口速率均为 115200。

本轮 SBC 每 14.51 毫秒产生 595 字节，码率约 327 kbps。115200 baud 按 8N1 折算的理论上限为 92.16 kbps，约为该音频负载的 28%。仅发送一包 SBC 数据就至少需要 51.65 毫秒，尚未计入 H4、ACL、L2CAP 和 RTP 开销。候选内核仍无法持续送出这次协商的码率。下一轮可沿用同一镜像，仅切换已有的 `bt_baud=3000000` 参数，核对实际速率、重连、连续播放和停止。[串口切换入口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_hci.c)

保持相同内核与用户态单独追加 `bt_baud=3000000` 真机试验。固件仍在 115200 下加载并报告版本。驱动发出 `0xFC48` 后等待旧速率应答，匹配完成事件超时，主机读数仍为 115200。控制器当时的实际速率未知。22:36 已临时启动原 btearc1 载荷，控制器完成复位并重新交接给 bluetoothd。

小米公开的 WCN7850 实现先读 SoC 版本，再在固件下载前请求工作速率。它等待发送完成和控制器处理，然后切换主机速率。现在的 K90 路径在固件下载后发命令，等待旧速率的 Command Complete。独立探针可在固件下载前切速，在新速率读回同一 ROM 版本后结束。[小米 WCN7850 驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/annibale-w-oss/drivers/bluetooth/hci_qca.c#L1771-L1827)

## 17. P6 ROM 首条命令超时的宿主复核

P6 宿主测试从内核 `7088fb0b` 提取生产 UART 写入、停止、轮询与 HCI 命令函数。宿主模型替换 MMIO 和单调时钟。失败用例按[旧真机记录](../progress/2026-11-18-ui-freeze-bluetoothd.md#8-11-月-24-日启动对照)设置：首条 `0xfc00` 已写入 TX FIFO，`M_ACTIVE` 为 1，未收到 `CMD_DONE`，RX 软件缓冲填满 4096 字节。

| 模拟条件 | 等待结果 |
|---|---|
| `CANCEL` 生效 | 1,000 ms 发出 `CANCEL` 并返回失败 |
| 仅 `ABORT` 生效 | 1,000 ms 发出 `CANCEL`，随后发出 `ABORT`，于 1,001 ms 返回失败 |
| `CANCEL` 和 `ABORT` 均未清除活动位 | 两次停止尝试后于 1,002 ms 返回失败，`M_ACTIVE` 仍为 1 |
| 正常发送 | 收到 `CMD_DONE` 和匹配的 `0xfc00` Command Complete，未执行停止 |

四例均通过 ASan 和 UBSan。三个失败用例均未进入 HCI 应答等待。两种停止均失败后 `M_ACTIVE` 仍高只在模型中观察；旧真机未记录停止后的寄存器状态。现有结果未确认原故障的软件契约违反，当时未修改驱动。

启动故障的后续复现与恢复见[第 26 节](#26-p6-低速握手失败后的蓝牙服务重启)。会话拆除与 IBS 唤醒仍按[平台待办 P6](../backlog/platform.md#1-已有实现的验收与连接问题)跟踪。

12 月 5 日的环境传感器回归又遇到一次 115200 baud 启动失败。16 倍采样在发送 ROM 查询前已收到 185 字节，TX 超时时软件缓冲占用 4093 字节。32 倍采样再次超时，缓冲达到 4096 字节。在两次放弃 ROM 查询后的快照中，GENI 状态均为 `0x41000`，TX FIFO 为零，RX FIFO 状态为 `0x9000002f`。上一轮在 16 倍采样即收到版本，随后完成 Reset 和系统交接。两轮载荷有传感器改动，未取得 CTS 边沿与 TX 的先后顺序。本轮失败发生在读取 ROM 版本阶段，尚未开始下载或切高速。[脱敏启动对照](../../out/p14-env-device.ryfzyaf_/p6-handshake-comparison.txt) · [留机状态](../../out/p14-env-device.ryfzyaf_/health-late.json)

宿主复现了 TX 超时恢复中的两个独立问题。TX 取消期间，RX 完成和溢出标志可能已置位，旧代码会一并清除，导致后续 RX 轮询错过完成通知。现在取消只清对应收发方向的中断状态。FIFO 最后一个字仅有 1 至 3 字节有效时，驱动按实际长度检查软件缓冲余量。上述真机失败时还有 47 个字，缓冲余量不足以容纳下一个满字。这两项修复均有宿主回归，尚未确认能恢复该次 ROM 握手。[修复前断言](../../out/p6-rom-uart.PiSlTHrb/before.log) · [定向回归](../../out/p6-rom-uart.PiSlTHrb/host.log)

首次 ROM 命令的发送路径新增三个只读采样点，分别位于发送前、首次遇到 RX 空间不足以及 TX 超时处，记录单调时间、CTS 和 FIFO 状态。发送结束后再输出已记录的采样。数据可用于判断在这些时刻控制器是否允许发送。第 23 节记录了 K90 失败轮的三个采样点。[串口实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_uart.c) · [超时模型四例](../../out/p6-rom-uart.PiSlTHrb/section17/results.txt) · [248 项宿主回归](../../out/p6-p11-host.bobphur2/host-full.log)

发送成功后的应答读取另有一个可复现的问题。宿主在匹配的 21 字节 ROM 版本应答前放入 16 个合法厂商事件，旧驱动返回超时，21 字节仍在接收队列。改为在一次应答时限内持续匹配命令后，两个事件长度的用例均完整读回应答，后续无关包仍在队列。事件体为构造的数据，长度取自历史记录。真机首次发送失败时尚未进入这段代码。现存的三个头字节也不足以鉴定厂商事件内容。[修复对照](../../out/p6-rom-events.ml2hrj2u/RESULTS.md)

## 18. 12 月 5 日的 3 Mbaud 切换与 NVM 应答

内核 `8533cb23` 在读取 ROM 版本后发送 `0xfc48`。串口发送结束后切换主机速率，再读取 ROM 版本核对 SoC 和 ROM 身份，随后才开始下载。NVM tag 17 使用当前传输速率。次序参照[小米 WCN7850 初始化](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/annibale-w-oss/drivers/bluetooth/hci_qca.c)。原厂 Android 的已有跟踪只保留了一次 115200 baud 配置。该条记录不能确定原厂进入运行态后的速率。[原厂采集](../../out/p5-p14-android.pao1bj5m/RESULTS.md)

| 真机轮次 | 确认结果 |
|---|---|
| 首次切速 | 115200 和 3000000 baud 的 ROM 身份一致。控制器确认 275,208 字节补丁的最后一片，合计 1,133 片。板号查询超过 500 ms，首个 NVM 分片随后收到板号应答。驱动退出，蓝牙传输端返回 `ENXIO`。[记录](../../out/p5-baud-device.82qqobxr/RESULTS.md) |
| EDL 子命令匹配 | 将板号等待延至 10 秒，并检查应答中的 EDL 子命令。迟到的板号回复被正确区分，NVM 应答仍超时。设备 shell 可响应，运行期间存在 bluetoothd 进程。[记录](../../out/p5-board-device.dqj29tkv/RESULTS.md) |
| UART 接收诊断 | 超时前，软件缓冲区里有板号应答的前 8 字节，全帧应为 11 字节。首个 NVM 请求后才收到余下 3 字节。随后 NVM 应答又停在 5/8 字节。两次超时时的 TX、RX FIFO 状态均为 0。[诊断读数](../../out/p5-rxdiag-device.npv1sw3_/rxdiag.txt) |

这三轮均未进入持续音频验收。接下来的判据是先收到完整 NVM 和 Reset 应答，再核对控制器交接、实际耳机重连与低音量播放。

## 19. 运行速率和低速恢复对照

一字节 RX packing 候选在宿主能独立交付 11 字节应答，但真机在最初 115200 baud 即发生 TX 超时，软件接收缓冲达到 4,096 字节。此候选未入库。恢复四字节 packing 后，独立打开 M/S 两组 RX FIFO 状态源，实机仍停在相同的板号与 NVM 应答位置。[单字节候选](../../out/p5-rxfix-device.i538m5xt/RESULTS.md) · [状态源对照](../../out/p5-rx-sources-device.a55p343p/RESULTS.md)

另一轮先在 115200 下完成整个补丁、40 个 NVM 分片与 Reset，再切至 3 Mbaud。HCI `Read Page Scan Activity` 返回的 11 字节应答只独立交付 9 字节，2 秒等待结束后仍缺末 2 字节。故障在固件复位后依然存在。此次实验未完成高速交接。[固件后切速记录](../../out/p5-runtime-device.67jjl4i5/bt-trace.txt)

正常 115200 载荷在真机完成板号、补丁、NVM、Reset 和系统服务交接。查询记录为 `bt_ready=1`、`bt_piece=40`、接收 FIFO 溢出 0。高速音频、耳机重连和 HFP 均保留独立验收。[低速运行读数](../../out/p14-repaired-device.v5hczgf6/bt-status.json)


## 20. 原厂 SE DMA 接收与缓冲映射

原厂 Android 蓝牙开启时，QTI HAL 持有 `/dev/ttyHS0`。其设备属性 `xfer_mode` 返回七个字节 `SE_DMA\n`（末字节为换行）。`msm_geni_serial` 的这个属性直接读取驱动当前的传输模式。该轮没有采集实时线速。[原厂运行态结果](../../out/p5-stock-xfer.hqf5ya_t/RESULTS.md) · [设备属性实现][geni-source-1]

- **缓冲归属。** SE14 的父设备为 QUPv3 wrapper 2。驱动用这个父设备分配 2048 字节 coherent RX 缓冲，并保存分配器返回的 DMA 地址。完成中断读取 `SE_DMA_RX_LEN_IN`，按实际字节数向 TTY 提交，随后重新提交接收缓冲。[设备选择与分配][geni-source-2] · [coherent 分配器][geni-source-3] · [完成长度][geni-source-4]
- **运行时 IOMMU 组。** 原厂该次开机中，UART 子设备没有独立的 `iommu_group` 链接。父设备 QUP wrapper 2 属于组 2，`type` 读回 `unmanaged`。组成员列表只有 wrapper 这个平台设备。该组还报告三条保留区，类型依次为 `reserved`、`msi`、`reserved`。此次导出仅记录了类别和条数，未保存起止地址。[原厂 wrapper 与组记录](../../out/p5-stock-wrapper.hxk_361h/stock.json)
- **配置的地址范围。** 运行设备树报告 `fastmap`，`iommus` 和 `qcom,iommu-geometry` 属性分别长 12、8 字节。本机留存的设备树给出了具体数值。`iommus=<0x7c 0x423 0>` 指向 apps SMMU，SID 为 `0x423`，IOVA 配置窗为 `[0x40000000, 0x50000000)`。OF 平台设备以 32 位 coherent DMA mask 初始化，再按总线范围收紧，实机最终 mask 仍缺读数。[设备树](data/annibale.dts.gz) · [OF 平台默认掩码][geni-source-5] · [总线限制][geni-source-6]
- **时钟和帧尾。** 本板 BSP 的 UART 在 SE DMA 路径使用四字节 packing，stale 取 160 位时间。GCC 的 SE6 时钟表列有 48 MHz、300 MHz 父时钟、M/N=4/25。此前 HackiOS 切速轮用的正是这一项。原厂恢复 RX 时还设置 `RFR_OPEN` 和跳过帧错误、break 字符的标志。固件后切速时，切速完成事件先交付 4 字节；页扫描请求发出后补齐该事件，随后交付 9 字节页扫描应答。两个事件合计 16 字节，页扫描应答仍缺 2 字节。已有读数尚未确定尾字节停在 GENI 的哪个内部阶段。[BSP 启动 RX][geni-source-7] · [原厂时钟表][geni-source-8]
- **HackiOS 接入条件。** 共享 apps SMMU 接口目前提供路由互斥锁。现有 IPA 实现按自己的 SID 安装 bypass 路由。SE14 还需要一个归属 QUP wrapper 2 的受限分配器，用它预留 IOVA、仅映射接收缓冲页，并在 DMA 停止且转换失效完成后回收。组类型与配置窗已核对。现有记录仍缺上下文 bank 的占用与归属、页表的管理者和 IOVA 分配状态。仅凭组内只有一个平台设备，无法确认 HackiOS 有权复用该页表。[apps SMMU 接口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_apps_smmu_private.h) · [当前 IPA 映射方式](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_smmu.inc)
- **TX 和 RX 的模式选择。** `geni_se_select_mode` 向 `SE_GENI_DMA_MODE_EN` 写入整台串行引擎的模式。原厂驱动以同一模式选择 TX 入口，IRQ 也用这个模式分别调用成对的 TX/RX 处理函数。下一步需核对硬件是否能同时使用 FIFO TX 和 DMA RX；原厂已实现的双向 SE DMA 则需要两个方向各自的受限缓冲和停止处理。[模式选择][geni-source-11] · [TX 入口][geni-source-12] · [中断分派][geni-source-13]
- **宿主覆盖。** 独立模型使用一个 2048 字节缓冲，按完成长度交付 11／8 字节应答，遍历 0 至 2048 的所有长度、部分读取、越界长度、I/O 错误和停止时仍有数据的情况。消费完之前不能重用，停止超时不能释放。ASan/UBSan 检查成功，尚未接入真实 DMA 或验证蓝牙音频吞吐。[模型](../../out/platform-recovery.61EgCN7d/uart-se-dma-rx.h) · [宿主结果](../../out/platform-recovery.61EgCN7d/uart-se-dma-rx-test.log)

原厂 FIFO 停止处理遇到 cancel/abort 时会丢弃这次接收。若要验证取消操作是否能给出尾字节，应只在启动线程独占接收时先用 RFR 阻止新输入，留出在途字符时间，再记录取消完成、FIFO 的 LAST 标志与有效字节数。此前已有的软件前缀和随后同批到达的完整 H4 帧均须保留。没有 LAST、长度不符、额外数据覆盖或停止超时都应判此次实验失败。运行期还会同时收到 ACL、事件与睡眠指示，现有对照不能证明该办法可无损用于正常接收。[原厂停止流程][geni-source-9] · [FIFO 取消时丢弃数据][geni-source-10]

## 21. 初始化失败后的设备状态

蓝牙驱动每次开机只创建一个启动线程。旧实现遇到线程创建失败时未标记启动结束，控制连接和设备打开各自会等满 40 秒才返回 `ENXIO`。ROM 已经失败时，连接虽然立即返回 `ENXIO`，却还会设置控制通道已连接的标志。修复后两类失败均立即通知调用方，仅在控制器就绪时记录连接成功。宿主通过生产入口并发发起 32 次启动，分别验证线程创建失败、ROM 失败和正常启动。[启动状态回归](../../hackios-xnu-kernel/tools/tests/test-bt-startup-state.py) · [修复前后对照](../../out/p6-recovery.lbebr3_g/RESULTS.md)

在串口模型中，发送单元可能在取消和中止后仍处于活动状态。此时再次发 Reset 会覆盖正在执行的发送命令。现在驱动会检查前次停止结果，活动位清除后才允许下一次发送。首次配置和重试更换过采样设置之前也检查收发两侧是否已停止。这一条件在宿主复现，真机失败记录没有覆盖每次取消后的瞬时状态。[串口回归](../../hackios-xnu-kernel/tools/tests/test-bt-uart-fifo.py)

原厂初始化重试会关闭蓝牙电源、关闭串口，再重新打开。K90 现有记录只覆盖 WLAN 启动前的 BT_EN 脉冲。成功轮在补丁加载前后都能读回相同的 SoC 和 ROM 版本，只是补丁版本不同。失败轮既没有版本应答，也没有 Reset 确认。Wi-Fi 已运行时的独立蓝牙电源操作和控制器状态仍待确定。[原厂代码与现场对照](../../out/p6-recovery.lbebr3_g/RESULTS.md)

115200 和 3 Mbaud 的切速入口也会检查收发单元已停，再写时钟和分频配置。缺少可用预设时在停串口前返回。若已提交时钟更新却未收到确认，驱动保留上次确认的配置值，实际频率仍需测量。控制器已回应而主机切速失败时，写入返回 `EIO`。40 组宿主用例覆盖这两档速率、16／32 倍采样、预设与直接编程时钟，以及停止和更新失败。原实现有 36 组失败，修复后 40 组成功。[切速对照](../../out/p6-baud-stop.3j82290_/RESULTS.md) · [ARM64 构建](../../out/p14-hid-delivery.5af7xo1w/bt-final-build.json)

原厂 packing 函数的宿主对照表明，8 位字符时单独把 RX 改为每字一个字符，TX 四字符和共享的 BYTE_GRAN 均保持原配置。原厂 console 使用相反的非对称配置，蓝牙使用 TX4/RX4 和 SE DMA。此前的单字符试验在 115200 baud 的 ROM 握手即失败，没有验证只在 3 Mbaud 使用该配置时的末字节交付。[配置对照](../../out/p5-offline-pack.3dzeqwuw/test.log)

## 22. iOS 运行期间的切速应答

iOS 发送 `0xFC48` 后，旧驱动逐字节检查尚未被上层读取的数据。旧应答和 ACL 载荷中的相同字节都可能触发切速。如果读线程先取走本次应答，发送线程又会超时。

驱动现在在 H4 帧收齐时记录本次请求的应答状态。芯片拒绝时，上层收到原始状态码。发送超时后，再次切速要等迟到的应答被识别。本次启动始终未收到应答时，后续切速请求返回 `EBUSY`。

宿主用例分别交付发送前的完整帧、跨越发送时刻的旧帧和包含应答字节的 ACL 数据，三者均未被识别为本次应答。读线程取走本次成功事件后，发送线程仍完成了切速。另一个发送者在切速请求尚未结束时提交 HCI Reset，交接版仍会向串口发送。修复后该调用返回 `EBUSY`，串口写入次数保持原值。[宿主测试](../../hackios-xnu-kernel/tools/tests/test-bt-hci-event.py)

WCN7850 的原厂驱动在切速命令发完后换主机时钟，随后恢复流控。宿主模型限制完成事件只能在新速率读取时，交接版停在旧速率。运行期入口现沿用下载入口的 5 ms 等待，切换成功后恢复流控并等待完整事件。该用例通过了 115200 → 3000000 baud 切换，还核对了反向切换和主机时钟设置失败时的返回值。[原厂切速实现](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/annibale-w-oss/drivers/bluetooth/hci_qca.c#L1463-L1530) · [K90 固件后切速记录](#19-运行速率和低速恢复对照)

两次正常启动在 115200 baud 完成固件下载、HCI Reset 和系统交接。第一轮读回 `bt_ready=1`、`bt_ended=0`、`bt_piece=40`，RX 溢出为零。两轮分别记录到 74 和 68 条内容不同的 iOS 发包日志，其中未见 `0xFC48`。[两轮启动记录](../../out/bt-tsens-device.0c4pkbqx/RESULTS.md)

另用临时诊断内核在固件 Reset 后、系统接管前调用同一个运行期入口。这样可以直接核对芯片返回的帧。两轮使用同一启动卷和参数，分别以 115200 和 3000000 baud 为首次请求目标。

| 请求 | K90 上的结果 |
| --- | --- |
| 保持 115200 baud | 当次收到完整的 7 字节 Command Complete，芯片返回状态 `0x01`。[同速读数](../../out/bt-tsens-device.0c4pkbqx/fc48/probe.json) |
| 从 115200 切到 3000000 baud | 主机换速后等满 200 ms，只读到 4/7 字节。随后在 3 Mbaud 发出 Read Local Version，前一帧补齐为 `04 0e 04 01 48 fc 01`，下一帧收到 13/15 字节。芯片的切速命令状态和版本查询状态分别为 `0x01`、`0x00`。[高速读数](../../out/bt-tsens-device.0c4pkbqx/fc48-high/probe.json) |

## 23. 3 Mbaud 的短应答和系统交接

在同一探针中，只把 3 Mbaud 的接收格式从每个 FIFO 字四个字符改成一个字符。7 字节的切速应答在原来的 200 ms 期限内收齐，状态为 `0x01`。随后版本查询独立收齐 15 字节，状态为零。两次读取均无未完成帧。115200 baud 仍使用每字四个字符，发送方向在两种速率下都使用每字四个字符。[单字符接收对照](../../out/bt-tsens-device.0c4pkbqx/fc48-high-rx1/probe.json)

去掉探针后，正常内核通过现有启动参数 `bt_baud=3000000` 在 ROM 阶段换速。K90 在高速读回 ROM 身份，收齐 1,133 个补丁分片与 40 个 NVM 分片的结束应答，完成 HCI Reset 并向 `bluetoothd` 交接。运行期间读到 `bt_ready=1`，接收溢出为零，Wi-Fi 的 IPv4 和默认路由正常。耳机配对、重连和持续音频仍待验收。[上机记录](../../out/bt-tsens-device.0c4pkbqx/RESULTS.md) · [高速运行读数](../../out/bt-tsens-device.0c4pkbqx/rx1-bringup/health.json)

相同高速启动参数的另一次开机在首次 115200 baud 的 ROM 查询阶段失败。16 倍和 32 倍过采样在发送前、接收缓冲首次无空间和发送超时时均读到 `cts=0`，超时处的软件缓冲占用分别为 4,093 和 4,096 字节。该轮未执行切速，随后仍能进入设置并滚动。CTS 为何在复位后保持此状态仍待定位。[本轮记录](../../out/bt-tsens-device.0c4pkbqx/RESULTS.md) · [同轮设置滚动](2026-12-01-rca-p22-interactive-thermal.md#11-设置列表滚动时的温度与帧间隔)

12 月 6 日在后摄候选载荷和回退到上一日常载荷时各观察到一次同类故障，两份内核相同。两次均在打开相机前查询 ROM 版本失败。16 倍和 32 倍采样下，发送前、接收缓冲首次无空间、发送超时三个采样点均为 `cts=0`。两次启动均未进入固件下载。复位后 CTS 的边沿和完整厂商事件仍待观测。[候选启动记录](../../out/g28-focus-daily/device/bt-startup-summary.json) · [回退启动记录](../../out/g28-focus-daily/device/baseline-restore/bt-startup-summary.json)

此前一次成功启动后，设备端按 32 位无符号整数读回串口速率 3,000,000 baud，RX 溢出计数为零。蓝牙设置的其他设备列表显示了附近的一台设备。[速率与溢出读数](../../out/bt-tsens-device.0c4pkbqx/final-held/uart-report.txt)

12 月 6 日对照一次正常启动和一次失败启动，两次供电配置与 BT_EN 拉高后的状态读数相同。成功轮在首个 ROM 查询前 CTS 为 1，接收缓冲为空。失败轮此时 CTS 为 0，已有 185 字节。两轮 S6 时钟进入配置前分别为关闭与开启，随后都配到 7.3728 MHz。[成功启动](../../out/eng27-origin-results/clean/device/bluetooth-startup.log) · [失败启动](../../out/eng27-origin-results/clean/restore/bluetooth-startup.log)

后摄帧时钟实拍及该轮恢复日常内核时又出现相同的 ROM 查询失败。随后完成测光对照，再次恢复同一日常载荷，蓝牙已就绪。启动失败的触发原因待查。[帧时钟测试后](../../out/g28-csid-timing/device/restore/final-health.json) · [测光测试后](../../out/g28-meter-work/after/restore/final-health.json)

## 24. 固件分片与地址回读

[P28 的反馈](2026-12-01-rca-p3-wifi-stability.md#16-p28-输入密码后提示无法加入网络)提到 `hmtbtfw20.tlv` 分 1138 片、`unanswered`，以及 `marconi-bt: Not a valid MAC address (all 00s)`。[下载函数](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_hci.c)在发送第一片之前读取补丁头 `data[14]`，据此打印下载模式。`unanswered` 表示发送时不逐片等应答。NVM 分片仍逐一检查应答。

12 月 14 日 `reuse-p27-scan` 使用的补丁分 1133 片。下载期间也出现过全零地址提示，随后记录了 `bt: reset: done`，`Read_BD_ADDR` 读回非零地址，控制器交给 `bluetoothd`。[系统交接函数](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_ios.c)只在地址非零时更新地址属性。故障机需分别核对 `bt: stop:`、复位结果、地址是否非零及串口开始服务的记录。分享日志时隐去地址原值。

下载模式日志已改为 `no per-piece reply expected` 或 `waiting for a reply per piece`，分别说明发送前的应答预期。实际发送和应答检查沿用原逻辑。

## 25. ROM 超时后设置卡死

12 月 15 日晚的一次开机里，蓝牙 ROM 查询超时，同一次开机中打开设置后卡死。

- 过采样 16 与 32 两次 ROM 查询都以 `bt: ROM TX tx-deadline` 结束，发送前后均为 `cts=0`，与第 23 节的失败形态一致，控制器没有交给 `bluetoothd`。
- `kern.annibale.thread_dump` 显示 `Preferences`（pid 305）共 7 个线程。主线程停在内核等待，调用方依次为 libdispatch 和连续多帧 CoreBluetooth `__text`，即设置在主线程上同步等待蓝牙服务应答。
- 12 月 16 日 `reuse-edroff` 开机同样两次 ROM 超时，内核报告 `bring-up ended without the chip`，设置主页仍能打开和滚动。ROM 超时之后设置不一定卡死，触发条件未查明，暂随 P6 跟踪，不另立问题编号。原始日志与线程转储在本地批次目录，未入库。

## 26. P6 低速握手失败后的蓝牙服务重启

12 月 20 日，`reuse-s34-ref2-quiet` 在发送第一条 ROM 版本查询时超时。控制器没有完成初始化，原版 `bluetoothd` 打开 H4 传输失败，主动报告致命错误 `reason=1201`。启动线程每次开机只运行一次，服务重启后没有新的控制器初始化。本轮与第 9 节的 `p22r2` 相同。

### 26.1 同一次开机的时间线

本地材料：`docs/analysis/local/s34-keychain/ref2/idle/idle.logarchive`、同目录的 `held.log` 和 `docs/analysis/local/p6-ref2/live/`。

- 11:07:59 至 11:12:17，统一日志依次记录 PID 47、362、373、378 的 `Stack.TRANSPORT` 错误和 `CBCrash`。四次调用点均为 23G90 原版 `bluetoothd` 的镜像偏移 `0x812aac` 和 `0xd31a0`。串口日志中 PID 373、378 均明确报告原因码 1201。
- 11:23:46.841831 和 11:25:13.002253，PID 438、443 再次报告 1201，相隔 86.160422 秒。11:26 的只读查询显示 `bt_ready=0`、`bt_ended=1`、`bt_piece=0`、`bt_uart_baud=115200`、`bt_uart_rx_overruns=0`。此时 `bluetoothd` 的 PID 为 444。
- 前一轮 `ref1` 在首发时读到 `cts=1`，接收缓冲为空。HCI Reset 完成后，BlueTool 的 `boot` 和 `init` 请求都在 `bt_ready=1` 时返回，控制 socket 连接成功。

### 26.2 重启间隔

[BlueTool](../../hackios-xnu-userland/userland/src/services/bluetool.c) 启动时和处理每个 XPC 请求时均只轮询 `bt_ready`。每次等待最多执行 800 次 50 ms 休眠，日志累计请求的休眠时长，实际耗时还包括调度和查询。启动后进程持续服务，每个新 `bluetoothd` 再请求两次脚本。PID 443 的实测如下。

| 设备时间 | 事件 |
|---|---|
| 11:23:46.952293 → 11:24:29.943909 | `boot` 用时 42.992 秒，`bt_ready=0` |
| 11:24:29.946461 → 11:25:12.993284 | `init` 用时 43.047 秒，`bt_ready=0` |
| 11:25:12.997909 | `connect(com.apple.uart.sk.bluetooth)` 返回 `ENXIO` |
| 11:25:13.002253 | POSIX 和 H4 初始化失败后报告 1201 |
| 11:25:13.108994 | PID 444 请求 BlueTool |

BlueTool 超时后仍回复 `result=0`。原版程序在 `0x100400854` 读取 `result`，在 `0x1004008c0` 至 `0x1004008ec` 把 0、10 或 13、其余非零值分别映射为内部状态 0、2、1。控制器未就绪时，[内核连接入口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_ios.c) 已能识别 `bt_ended` 并立即返回错误。[打包入口](../../tools/k90auto/package.py) 设置了 `KeepAlive=true`，原版作业的 `SuccessfulExit=false` 也允许异常退出后重启。仅缩短等待可能让服务更频繁地退出，须先验证非零脚本结果的后续处理。

### 26.3 首次发送前的 CTS 变化

`ref2` 的 16 倍采样在首次写入前已经收到 185 字节，保留全部字节等待 H4 重组。此时 `cts=0`，主中断状态 `0x0cc00000` 同时置位第 22 和 23 位。按[小米 GENI 位定义](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/include/linux/soc/qcom/geni-se.h#L181-L186)和[串口处理逻辑](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/tty/serial/msm_geni_serial.c#L3542)，两位记录 CTS 变化。两位同时置位无法给出准确次序和次数。

[发送函数](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_uart.c) 在启动 TX 前清除主中断状态。缓冲达到 4093 字节和发送超时时读数分别为 `0x04000000` 和 `0x0c000000`，两次均未再记录 CTS 变化，`M_ACTIVE` 仍置位。32 倍采样重试也超时。该轮尚未下载补丁或切换到 3 Mbaud。第 23 节中 12 月 6 日的失败样本同样在首发前读到 `0x0cc00000`。

按[小米公开驱动的事件分发](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/bluetooth/hci_qca.c#L1191-L1225)，厂商事件还要匹配转储标识 `04 ff <len> 01 08`。旧日志只记录了包头和长度，无法据此认定每次故障都有转储。

### 26.4 转储期间的实机恢复

本地材料在 `docs/analysis/local/p6-ref2/` 下，各轮子目录与下文同名。前三轮 `rom1`、`rom1b`、`rom1c` 首次查询前均为 `cts=1 buffered=0`，首次握手成功。

`forced` 原计划发送版本命令后故意不读回包。实际发送前已有 185 字节，发送函数超时返回 `sent=0`，故障在舍弃应答的测试步骤之前就已发生。

- 从 RX 启动到 TX 停止，六处采样均为 `cts=0`。超时后主发送活动位清零，软件缓冲保留 4093 字节。按 H4 包长解析出 16 个完整厂商事件，其中 15 个匹配转储标识，序号 0 至 14，末尾另有 4 字节。控制器进入转储的触发原因仍需确认。
- 停止两个 GENI 收发单元，切回 GPIO。BT_EN 低、高电平对应的 PMIC 配置均读回一致。清空 RX FIFO 中的 47 个字和软件缓冲，再以相同的 115200 baud、16 倍采样启动，读到 `cts=1 buffered=0`、SoC `0x40170200`、ROM `0x200`、补丁 `0x43fb`。
- 46 秒时 `bt_ready=1`、`bt_ended=0`、`bt_piece=40`，UART 溢出为零。原版服务报告 `managerState:5`。129 秒时 `bluetoothd` 仍为 PID 47，Wi-Fi 已取得 IPv4 和默认路由。

[小米公开驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/bluetooth/hci_qca.c#L1961-L1975)在失败时关闭蓝牙电源、重开串口，再重新初始化。[UniXNU 的板级实现](https://github.com/UniXNU/UniXNU-sheng/blob/bdf1634c1dd5a153/package/BluetoothProbe.cpp#L367-L401)在复位期间将引脚设为 GPIO，BT_EN 保持低电平 100 ms，拉高 60 ms 后切换串口。K90 原厂 Android 使用 QTI HAL 和 `/dev/btpower`，见[原厂采集](../../out/p5-p14-android.pao1bj5m/RESULTS.md)。公开驱动的时序只作参考。

K90 在全局复位和 MHI 复位后、WLAN 固件开始装载前同步查询蓝牙 ROM。首次失败才独立复位 BT_EN，最多复位两次，采样倍率依次为 16、16、32。若停止失败、读回不符或 FIFO 仍有数据，结束初始化。补丁下载仍由独立线程执行。PCIe 调查结束时的备用入口只允许串口重配，不能切换在线 WLAN 的电源或复位脚。

### 26.5 重试耗尽与原版服务行为

[UniXNU BlueTool](https://github.com/UniXNU/QcaBluetooth/blob/2e10ce0cb3282d24ba511dc3ac11b9d108ec2073/userland/BlueTool.c)在启动失败时返回 1。23G90 的 `bluetoothd` 在 `0x100581f64` 区分状态 2，记录平台或芯片不匹配并走退出分支。状态 1 在 `0x100582024` 或 `0x10058209c` 跳回启动入口。修改 launchd 的重启条件无法控制同进程内的循环。

| 轮次 | 唯一观测目标 | 结果 |
|---|---|---|
| `exhaust` | 三次查询均不读取应答，BlueTool 立即返回 1 | 两次复位各清空 6 个 RX 字。PID 47 连续记录 `Init failed, still in high power result=1`，在毫秒级重复请求启动，已退回 loader |
| `paced` | 同一故障内核，失败回复异步延后 5 秒 | `bt_ready=0 bt_ended=1`。126 秒内记录 22 次错误，间隔 5.267 至 5.335 秒，PID 47 未变，无 1201。此时蓝牙不可用，服务仍会周期性请求启动 |
| `recover` | 去掉故障注入 | 首次握手、1133 片补丁、40 片 NVM、HCI Reset 和控制通道连接成功。BlueTool 对 boot 和 init 累计请求的休眠分别为 21500 ms 和 0 ms。56 秒时蓝牙已就绪、UART 溢出为零，Wi-Fi 已取得 IPv4 和默认路由。采集脚本在解锁标记出现后提前结束，运行态数据由只读查询补录 |

两个辅助盘分别与 `ref2` 逐项比较，只有 `/bin/bluetool` 变化。服务启动时直接注册 XPC，处理请求时检查内核就绪和失败状态，仅在就绪时回复成功并提供固件信息。失败时只对 boot 和 init 延后发送错误，原版程序和 launchd 配置保持原样。

### 26.6 上电引脚与复测

K90 [设备树](data/annibale.dts.gz)解压后第 25598 至 25615 行将 SE14 的默认和关闭状态指向同一组 GPIO，第 2090 至 2213 行给出 GPIO24 至 27 的上下拉。旧版在第一次切换 UART 前读到四个引脚都配置为下拉，正常轮和转储轮均如此。原厂要求 GPIO26（主机 TX）在蓝牙上电时上拉。寄存器能确认偏置配置，实际线电平和控制器内部断言原因仍未知。

| 阶段 | CTS | RFR | TX | RX |
|---|---|---|---|---|
| BT_EN 拉高前及重试复位期间 | GPIO 无偏置 | GPIO 下拉 | GPIO 上拉 | GPIO 下拉 |
| UART 工作时 | 功能 1 无偏置 | 功能 1 下拉 | 功能 1 上拉 | 功能 1 无偏置 |

`pins` 与 `pinsb` 均使用 `12377-p6-pins` 和相同辅助盘。先读回 `0/1/3/1`，切换 UART 后读回 `4/5/7/4`。两轮均首次握手成功，完成 HCI Reset 和控制通道连接。46 秒时 `bt_ready=1`、`bt_ended=0`，接收溢出为零，Wi-Fi 均取得 IPv4 和默认路由。两轮没有触发恢复分支。

`pinsb` 在开机第 46 秒和第 225 秒采集状态，相隔 179.09 秒，覆盖此前两个重启周期。两次 `bluetoothd` 均为 PID 47，BlueTool 均为 PID 161。两份日志均未见 1201、UART 发送超时或 GPU 停转。晚期六条查询都成功，蓝牙仍就绪，Wi-Fi 默认路由仍在。辅助盘与打包记录保存在本地 `docs/analysis/local/p6-ref2/bt2/`，后续可用同版源码重新打包后清理。

宿主执行 `python3 tools/run-host-tests.py test-bt-`，六组检查成功。覆盖分片和转储识别、收发单元停止失败、残留 FIFO、复位失败与预算耗尽、并发启动、下载速率和 BlueTool 回应。留机复查使用 [ios-state.py](../../tools/k90auto/ios-state.py) 的 `--bluetooth` 选项。

[geni-source-1]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/tty/serial/msm_geni_serial.c#L4344-L4357

[geni-source-2]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/tty/serial/msm_geni_serial.c#L3875-L3913

[geni-source-3]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/include/linux/qcom-geni-se-common.h#L324-L349

[geni-source-4]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/tty/serial/msm_geni_serial.c#L3152-L3190

[geni-source-5]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/of/platform.c#L205-L220

[geni-source-6]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/of/device.c#L149-L178

[geni-source-7]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/tty/serial/msm_geni_serial.c#L2600-L2657

[geni-source-8]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/clk/qcom/gcc-sun.c#L1300-L1313

[geni-source-9]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/tty/serial/msm_geni_serial.c#L2749-L2808

[geni-source-10]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/tty/serial/msm_geni_serial.c#L3349-L3366

[geni-source-11]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/soc/qcom/qcom-geni-se.c#L300-L320

[geni-source-12]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/tty/serial/msm_geni_serial.c#L2423-L2460

[geni-source-13]: https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/tty/serial/msm_geni_serial.c#L3553-L3578
