# K90 非苹果标准外设接入方案与详细设计（2026-12-20）

适用范围为 REDMI K90（annibale、SM8750）、XNU 12377 和 iOS 26.6.2（23G90、V57AP）。本次只做静态分析。下文新增的文件、命令、设备节点、超时和测试标准均为实施规格。原厂行为标有出处。尚未在 K90 上运行这些新接口。

## 1. 实施顺序与用户可见功能

先做红外遥控的单次发射。NFC 可以同时做离线协议测试，控制器归属确认后再做普通标签读取。两个工具均由用户主动运行，退出后释放硬件。首批用命令行验证，不需要常驻服务或应用安装器。

| 范围 | 首批交付 | 继续或停止的条件 |
|---|---|---|
| IR | `irtool encode` 离线生成波形，`irtool send` 发送 NEC 或原始时序 | SE15 空闲、SPI 固件和 FIFO 可用、空闲电平已确认。用接收头解码验收 |
| NFC | `nfctool status`、`nfctool check-owner`、`nfctool init`、`nfctool read --ndef` | 先取得正常访问权。先读 NFC-A Type 2，再做 Type 4。写标签与原生 CoreNFC 独立验收 |
| Type-C | 核对 SE3 的器件 ID、路由与附件类型 | 保持 USB 数据通路。确认模拟通路后才允许切换，数字耳机另需 USB Host 和音频类驱动 |
| SE6 | 核对 HL7603 上电状态与供电负载 | 当前板型没有启用 HBM 阈值切换。静态结果不要求新增调压动作 |
| 已有驱动 | SE5 继续按[充电设计](2026-12-20-charging-design.md)执行，hub0 按[多媒体待办 M3](../backlog/multimedia.md)回归 | 复用已有的总线和状态管理。功放区分实际应答、默认型号及播放验收 |

[硬件图谱 §8](../analysis/annibale-hw-map.md#8-i2c--spi-总线总表qup-geni-序列引擎)中的触摸 SE2、控制台 SE7、相机 SE8／9、蓝牙 SE14 已有驱动。本设计只规定共享资源和回归场景。外设验证阶段使用独立诊断载荷，日常载荷的启用条件见 §10。

## 2. 板级资源与访问规则

### 2.1 两份设备树的核对结果

按节点路径解析 `docs/analysis/data/annibale.dts.gz` 和 `hackios-xnu-kernel/Mu-Silicium/Platforms/Xiaomi/annibalePkg/FdtBlob/sm8750-xiaomi-annibale.dtb`。下表地址均为物理地址，I2C 地址均为 7 位。引脚号按 TLMM 计，控制器中断与外设 GPIO 分列。

| 用途 | 控制器与从设备 | 引脚与配置 |
|---|---|---|
| 红外 | QUP2 s7 即 SE15，`0x0089c000+0x4000`，`ir-spi@0`，CS0 | GPIO28/29/30/31 分别为 MISO、MOSI、CLK、CS。SE 中断为 GIC SPI `0x1ce`，电平高，INTID 494。子设备上限 19.2 MHz，父控制器上限 50 MHz |
| NFC | QUP1 s0 即 SE0，`0x00a80000+0x4000`，`nq@28`，`qcom,sn-nci` | SDA32、SCL33，目标 1 MHz。VEN34、CLKREQ35、IRQ75。SE 中断为 GIC SPI `0x161`，INTID 385。GPIO75 另由 TLMM 管理 |
| Type-C | SE3 `0x00a8c000`，`fsa4480@42` 启用，`wcd939x_i2c@e` 禁用 | SDA44、SCL45。数字音频与模拟附件分开测试 |
| 充电与电量 | SE5 `0x00a94000`，泵 `0x6e`，BQ27Z561 `0x55` | SDA52、SCL53，CP_INT68、CP_NLPM110。泵型号按原厂 SC／SY 分支识别 |
| 升压旁路 | SE6 `0x00a98000`，HL7603 `0x77` | SDA56、SCL57。普通阈值 3450 mV |
| 功放 | hub I2C0 `0x00980000`，TFA `0x36/0x34` 或 SIA `0x6c/0x6e` | SDA64、SCL65，复位 108/107，IRQ 66/84，切换 67。hub0 与 SE5 各自有地址 `0x6e` |

### 2.2 所有驱动共用的约束

- 初始化只注册节点和锁。首次需要硬件的操作才映射资源。每个设备单独串行，设备文件属主 `root:wheel`、权限 `0600`。仅允许目标机型。状态查询只返回缓存，不能启动时钟、拉动 GPIO 或打开 RF。
- 访问前检查固件交接、已有主控、总线活动、复用与电源状态。时钟关闭或线路暂时空闲只是一项观测。存在其他主控、外设归属未知或引脚用途冲突时停止。不能通过切换 eGPIO 所有权或重置整个 QUP 试探。
- TLMM 基址 `0x0f100000`，引脚 `p` 的 CFG 偏移 `p × 0x1000`，IO 再加 4。保存驱动将修改的位，切输出前先设安全电平。恢复时只写本驱动负责的位。异常发生后若所有权已变，记录故障并停止写入。
- 对共享 GCC 寄存器 `0x00100000 + 0x52010`，修改前将写入者统一到同一个短锁保护的掩码更新函数。涉及 `annibale_bt_uart.c`、`annibale_camera.c`、`bsd/dev/mhi/mhi_pcie_power.c` 和新增 IR。传感器扫描仅读取该投票字。锁内只做读、改、写和屏障，不等待硬件。
- QUP2 公共时钟 bit0..3 在有使用者时保留。若首次由 IR 开启，记录增量，所有共用者加入引用计数后才能在最后一次释放时清除增量。首批沿用蓝牙公共时钟的生命周期。只撤销本次新增的 s7 投票，原有投票和其他位保持原值。记录空闲功耗差值。

## 3. 红外波形与接口

### 3.1 原厂编码的可复核结果

原厂 `ir-spi.ko` 的 `ir_spi_probe` 在 `.text+0x54..0x74` 设置 32 bit 和 `0x1d4c00`（1,920,000 Hz）。`ir_spi_chardev_write` 校验长度，复制用户缓冲，`+0x290` 调用 `spi_sync`。传入的是波形数据。通用 Linux `ir-spi-led` 的每周期 16 位算法与此板不同。

两份公开 annibale 提取树的 `odm/lib64/hw/consumerir.qcom.so` 字节一致，来源见 §11。下表是该 HAL 的静态结果。仍需用实际波形确认安装版本和光学极性。

| ELF 地址 | 计算或行为 |
|---|---|
| `0x45d0..0x460c`、`.rodata 0x940` | 公布 30、33、36、38、40、56 kHz 六组离散频率。实际发送入口另查频率为正 |
| `0x41a8..0x41dc`、`0x44f8..0x450c` | 按单调时钟的毫秒值比较本次和上次成功请求的起始时刻。正差值 1..349 ms 时拒绝。成功后保存本次起始时刻 |
| `0x4234..0x425c` | 时序以 µs 输入，首段为发光段。累计值从 −5 开始，每段结束值 `E[j] = sum(d[0..j]) − 5`。最终值按无符号数检查 `E < 0x111112` |
| `0x4260..0x42b8` | 样点数 `N = floor(E[last] × 1920 / 1000)`。提交字节数为 `ceil(N / 8192) × 1024`。分配量与传输量不同，写给驱动的是对齐后的字节数 |
| `0x42e0..0x432c` | 周期 `P = floor((1920000 + floor(f / 2)) / f)`，高电平样点数 `H = floor(10 × P / 25)`。`f` 的单位为 Hz |
| `0x4384..0x442c` | 对样点 `i` 取 `t = floor(i × 1000 / 1920)`。取首个 `E[j] >= t`。奇数下标写 0 并清相位，偶数下标在相位小于 H 时写 1，相位按 P 循环。每个 32 位字从 bit31 向 bit0 填充，末尾补零 |
| `0x44a0..0x44d4` | 对 `/dev/ir_spi` 用 Android ioctl `0x40046911` 设置长度，再一次写完并检查返回长度。XNU 使用下文的单次请求接口 |

由上述整数公式得到下表。时钟误差在接收头验收时单列，包络用累计边界核对。

| 请求 Hz | P | H | 按 1.92 MHz 计算的载波 Hz |
|---:|---:|---:|---:|
| 30000 | 64 | 25 | 30000 |
| 33000 | 58 | 23 | 33103.45 |
| 36000 | 53 | 21 | 36226.42 |
| 38000 | 51 | 20 | 37647.06 |
| 40000 | 48 | 19 | 40000 |
| 56000 | 34 | 13 | 56470.59 |

### 3.2 首版 ABI 与命令

首版把协议编码放在 `irtool`，把有界的波形展开放在内核。工具与宿主测试使用同一份纯整数编码函数。设备只接受持续时间，便于限制连续发光和总时长。用户进程不能直接提交全高 SPI 数据。

红外驱动已按本节与 §4 实现，接口、上限和时钟投票的差异见[红外遥控设计 §6.2](2026-12-25-ir-remote-app-design.md#62-对原内核设计的调整)。

| 接口 | 约定 |
|---|---|
| `/dev/annibale-ir` | 独占打开。`ANNIBALE_IR_IOC_SEND` 用 `_IOW('i',1,...)`，按值复制完整帧。完成后返回 0，失败返回 errno。每个请求只发一帧 |
| `annibale_ir_frame_v1` | 依次为四个 `uint32_t` 的 `version=1, carrier_hz, count, flags=0` 和 `uint32_t durations_us[512]`。总长 2064 字节，原生小端，无用户指针。未用项置零 |
| `ANNIBALE_IR_IOC_GET_STATUS` | `_IOR('i',2,...)`。依次为 32 位无符号 `version, state, frames, errors, spi_hz, period, high, samples, bytes, words_queued, irq_status` 和 32 位有符号 `last_errno`。记录最近一次结果，禁止记录按键或波形 |
| `irtool encode --hz 38000 --raw 100,100,100` | 纯离线，打印样点数、首字、有效时长与补零量。`send` 使用同一输入语法并打开设备 |
| `irtool send --nec 20:DF:10:EF` | 四个十六进制字节按书写次序，每字节低位先发。普通 NEC 校验两组反码。扩展地址另用 `--nec-ext`，只查命令反码 |

1. 校验版本、flags、频率表和 `1..512` 项。各项至少 6 µs，累计用 64 位。首批诊断上限选为 100 ms、单个发光段 10 ms，可容纳 NEC 引导段。超过上限返回 `EMSGSIZE`，无效参数返回 `EINVAL`。这些限制用于控制验证范围，LED 电流和热额定值仍需核实。
2. 采用 §3.1 的累计边界和相位规则。单调推进段下标，复杂度为样点数加段数。分配清零的堆缓冲，上述上限最多 24576 字节。最后再检查低电平尾部至少一个完整字，若对齐后不足则在限额内补一个 1024 字节块，超限拒绝。内核栈不放波形。
3. 每次发送前按全设备单调时间检查两次起始至少相隔 350 ms。占用返回 `EBUSY`，过快返回 `EAGAIN`。该选择会限制长按连发，首版只验收独立按键。多帧协议的重复间隔须由后续有界帧序列统一生成。
4. NEC 按 `9000/4500` 开头，每位 `560/560` 或 `560/1690`，最后加 `560`。先验收 NEC 和原始时序。后续 Sony SIRC 使用 40 kHz，RC5／RC6 使用 36 kHz，分别按位长、翻转位和重复规则验证。

### 3.3 可复算的宿主样例

下表是按反汇编公式独立计算的期望值，未运行原厂 HAL。补零计入 SPI 时长。字值按 CPU 读取的 `uint32_t` 表示。

| 输入 | E 末值 µs | 样点 | 高样点 | 传输字节 | 传输时间 |
|---|---:|---:|---:|---:|---:|
| 38 kHz，`100,100,100` | 295 | 566 | 160 | 1024 | 4.2667 ms |
| 38 kHz，普通 NEC `20:DF:10:EF`，67 段 | 67975 | 130512 | 20773 | 16384 | 68.2667 ms |

两例首三字均为 `0xfffff000 0x00001fff 0xfe000000`。总线上先出 20 个高样点再出 31 个低样点。增加边界测试，覆盖零长度、超大整数、补零边界、取消后再次发送，以及四字节次序颠倒。相机只能辅助观察发光，不能判定载波或接收码。

## 4. SE15 时钟、中断与恢复

⚠️ 真机上 SE15 的 FIFO 接口由固件关闭（`+0x064 bit0` 为 1），§4.2 的 FIFO 发送不可用，且 `0x0089e000` 及以后的页不可读写。现行实现改用 SE 自带 DMA，见[红外遥控设计 §6.4](2026-12-25-ir-remote-app-design.md#64-发送通道)。时钟、引脚与恢复要求仍适用。

### 4.1 上电前检查和时钟选择

[小米 gcc-sun.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/clk/qcom/gcc-sun.c#L2899) 明确指定 `BIT(17)`、`BRANCH_HALT_VOTED` 和 `0x1e8a8`。同文件第 1355 行给出 `cmd_rcgr=0x1e8b8`，第 3650 行注册 DFS。蓝牙 s6 使用 bit10，s7 的编号不连续。

1. 从 `off` 进入 `preparing`。只在确认 LED 供电和关闭电平后复用 MOSI。检查 GPIO28..31 初态，按 DTS 使用 `qup2_se7_l0..l3`、6 mA、无上下拉。对照 [SM8750 pinctrl](https://github.com/torvalds/linux/blob/master/drivers/pinctrl/qcom/pinctrl-sm8750.c) 选 function 1，CFG 低十位的候选值为 `0x084`，保留其他位。先配置控制器空闲输出，再接通 MOSI。
2. 按 §2 更新 GCC 投票。检查 `0x23298/0x2329c/0x232a0` 三个公共 CBCR 和 `0x1e8a8` 的 bit31 均清零后才能读 SE。首版每个等待上限设为 10 ms，超时记录最后一次寄存器值并回退。禁止直接改写 halt 寄存器。
3. 读 QUP2 `0x008c0000+4` 的硬件版本，major 为位 31..28，minor 为位 27..16。按小米 SPI 驱动，只有 1.0 使用过采样系数 2，其他版本取 1。读 SE `+0x068[15:8]` 必须为 SPI 协议 1，`+0x064 bit0` 必须为 0，`+0x040` 的主、从操作均空闲。失败返回 `ENODEV`、`ENOTSUP` 或 `EBUSY`，不重装固件。
4. 读 RCG 基址 `R=GCC+0x1e8b8`。`R+0x14 bit0` 置位时读 8 组预设，CFG、M、N 分别在 `R+0x1c/0x5c/0x9c + 4×level`。否则使用当前 `R+4/+8/+0xc`。严格按 `annibale_bt_uart.c` 的 `rcg_hz` 字段解码，源索引 0、1、6 分别对应 XO、GPLL0、GPLL0 even。无效源跳过。
5. 用 64 位有理数算源频率。HID 低 5 位非零时乘 `2/(HID+1)`，双边 M/N 模式再乘 `M/((~Nreg & 0xffff)+M)`。只选可精确整除 `1920000 × 过采样系数` 且商在 `1..4095` 的最低源。若现有源都不匹配，返回 `ENOTSUP` 并记录各档，先核实固件时钟表。首版不改 DFS 或 RCG。
6. 写 SE `GENI_CLK_SEL(+0x07c)` 为所选 DFS 档，非 DFS 用 0。写 `GENI_SER_M_CLK_CFG(+0x048) = (商 << 4) OR 1`。例如 19.2 MHz、系数 1 时商为 10，寄存器值 `0xa1`。校验读回，实测 SCLK 后才能确认输出频率。

两槽现有 `qupfw` 备份各 131072 字节，ELF 内 `0xa838` 的 SEFW 头含协议 1、版本 `0x0b02`，`0x63f0` 含协议 3、版本 `0x0204`。按 [SEFW 头](https://github.com/torvalds/linux/blob/master/drivers/soc/qcom/qcom-geni-se.c#L149) 解析。固件包只能证明具备候选镜像，SE15 运行协议以步骤 3 为准。

### 4.2 SPI 发送

参考 [spi-geni-qcom.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/spi/spi-geni-qcom.c#L850)、[GENI packing](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/soc/qcom/qcom-geni-se.c#L437) 和 [FIFO 字段](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/include/linux/soc/qcom/geni-se.h#L426)。

`annibale_touch_bus_private.h` 可对照 SE 通用复位和错误位。该文件使用触摸专用静态变量、8 位全双工与 RX 完成条件，IR 只需 TX。

| 顺序 | SE 偏移或接口 | 所需动作 |
|---|---|---|
| 1 | `+0xe24` | TX 宽度取位 29..24，要求 32。深度在 major > 3 或 3.10 及以上时取 23..16，旧版取 21..16。小于 4 停止 |
| 2 | `+0xe18/+0x258/+0x614/+0x618` | 在独占且空闲时关 GSI 事件和 DMA 模式，屏蔽主 IRQ，清旧状态。按触摸 `geni_spi_init` 准备 CGC、OUTPUT_CTRL、FORCE_DEFAULT 和 SE_IRQ_EN，保留现场供恢复 |
| 3 | `+0x224/+0x230/+0x22c/+0x250` | CPHA、CPOL、回环、片选均取 0。CS0 低有效、MSB first，单命令全帧，命令结束释放 CS |
| 4 | `+0x254/+0x268` | BYTE_GRAN=2，WORD_LEN=28。32 位协议字对应一个 FIFO 字 |
| 5 | `+0x260/+0x264` | TX packing 用起始位 31、23、15、7，向低位各取 8 bit，最后一项带 STOP。四向量 `3fe/2fe/1fe/0ff` 两两按 10 bit 拼成 `0x000bfbfe/0x0003fdfe` |
| 6 | `gic_v3_spi_attach(494,false,...)` | 先建立上下文、等待事件和序号。该函数返回成功时已解除 GIC 屏蔽。占用或槽位不足则回退，不替换其他 handler |
| 7 | `+0x26c/+0x600/+0x700` | TX_TRANS_LEN 写 `bytes/4`。只发 `SPI_TX_ONLY=1`，单帧操作码 `1<<27`，无分片延续。启动后立即填充 FIFO。按原生 32 位字写入，禁用 RX 完成依赖 |
| 8 | `+0x800/+0x80c/+0x610` | 从 FIFO 深度扣除在队字数后补写。先以半深度水位评估中断余量，按实测调整。主 IRQ 开 DONE、命令错误、TX FIFO 错误和水位 bit30。最后一字入队立即停水位 IRQ |

中断中先读状态，错误优先，按剩余容量补 FIFO，清实际处理过的 W1C 位。状态和代次在同一中断安全锁内更新。仍有数据时水位中断继续生效。最后一字入队后进入 `draining`。只有 DONE、排队数完整且无错误时唤醒成功。禁止在中断里睡眠、分配、访问用户内存或打印长日志。

1.92 MHz 下每个 FIFO 字耗时约 16.67 µs。测量最小剩余字数和最大补写间隔，后者须小于余量。即使 DONE 正常，也要检查接收头波形是否出现段内空隙。若持续缺数，停止扩大帧长，先解决中断服务延迟。DMA 另核映射与停机条件。

### 4.3 退出和异常

- 调用线程按绝对期限睡眠，首版期限设为 `ceil(bytes × 8 × 1000 / 1920000) + 50` ms。信号、超时或硬件错误分别返回 `EINTR`、`ETIMEDOUT`、`EIO`。不自动重发遥控指令。
- 正常收尾先屏蔽 SE 事件，确认命令空闲，断开 MOSI 至验证过的关灯态，再拆除本次 IRQ。恢复 SE 配置、引脚和时钟投票。先停 DMA／FIFO 和中断，再释放缓冲。用代次拒绝迟到的完成事件。
- 异常进入 `canceling`。向 `+0x604` 置 CANCEL bit2，等 `+0x610` bit4。首版 10 ms 超时后发 ABORT bit1，等 bit5 再限 10 ms。若仍活动，保持必要资源并锁定 `fault`，确保 LED 关断，拒绝新发送，交给既有停机失败处理。严禁复位共享 wrapper。
- 休眠和返回 loader 前停止接单。正常路径在仍能调度时排空。最终 `loader_return.c` 阶段可能已停其他 CPU，仅读取预留状态并做有界、无锁的本设备静默，不能等待工作线程或已停 CPU 持有的锁。静默失败进入既有资源保留判定。恢复后重新检测协议和时钟。

## 5. NFC 资源与传输

### 5.1 先判定是否允许接管

两份树的 `nq@28` 均带 `qcom,sn-szone = "enable"`，未列出 `qcom,sn-firm`、固件名或独立供电项。原厂 `modules.load` 同时列有 `nxp-nci.ko` 与 `stm_nfc_i2c.ko`。本节点选用 NXP 分支。两份公开 `vendor/etc/libnfc-nxp.conf` 均配置 `NXP_NFC_DEV_NODE="/dev/nq-nci"`、`NXP_FW_NAME="libsn220u_fw.so"`。优先核对 SN220U 家族，具体硅版本由本机复位通知及厂商版本表确认。

| 原厂 `nxp-nci.ko` 偏移 | 静态事实 | XNU 动作 |
|---|---|---|
| `nfc_parse_dt+0x108` 附近，`.text+0x10c..0x130` | 读取 szone 字符串并保存读取成功标志 | 记录板型安全域要求。必须先能通过平台正常的资源管理接口确认 AP 有权使用 NFC |
| `0x36c4..0x3778` | 先配置 LDO，按标志查询 `nfc_hw_secure_check`。安全侧持有时跳过普通 `nfc_post_init` | 归属未知返回 `EACCES`，已占用返回 `EBUSY`。保留现有电平，禁止发起总线事务。切换请求、挂起或重启使原判定失效 |
| `0xcc4..0xce4`、`0xd04..0xd6c` | VEN 与可选 FIRM 使用输出配置。CLKREQ 单独读属性并传入 `msm_gpio_mpm_wake_set` | 只管理已确认归属的 VEN。GPIO35 保持原复用和方向，不施加电平。无 FIRM 管脚时跳过该项 |
| `0x35b4`、`0x36a0..0x36ac` | GPIO75 转 IRQ，申请 flags=4，即高电平触发 | 先验证空闲和到包电平。GPIO75 不能直接作为 GIC INTID |

原厂 `nfc_hw_secure_check` 经 `get_client_env_object` 查询安全状态。`.text+0x384..0x3bc` 打开服务 UID `0x108`，`0x448..0x490` 使用操作 1，输入是 4 字节设备编号 `0x506`，输出为 1 字节 `nfc_sec_state`。调用成功且该值为 1 时，原厂判定为安全域管理。这个查询仅报告状态，不能取得独占权。

N0 在 `annibale_qtee.c` 内增加只读的 NFC 状态查询，复用现有 `qtee_client_env_open`、`qtee_invoke`、对象释放与 `qtee_lock`。只在现有客户端环境就绪后由线程执行。保持传输错误、对象返回值和输出长度三个独立判据。所有退出路径释放本次打开的对象，不影响基带持有的对象。接口只返回归属枚举及错误，不向用户态开放通用调用。

🔍 只在查询成功、状态为 0、平台正常交接且供电就绪时进入 N1。未知值、服务缺失、失败或短应答都保持 unknown。首次打开、复位、恢复时重新查询，平台撤销通知停止当前会话。若缺少交接与撤销机制，只运行离线测试和缓存状态查询。首次实现不下载固件、不重配 RF 校准、不访问安全元件。

### 5.2 GPIO35 与后置光感

本地 `hackios-xnu-kernel/fw-sensors/sensors/registry/registry/` 下的 `sm8750_stk6a2x_back.json.stk6a2x_back_0_platform.config` 给出 `bus_instance=11`、`slave_config=71`、`dri_irq_num=35`、`irq_is_chip_pin=1`。同前缀的 `ambient_light.config` 和 `proximity.config` 都是 `is_dri=0`。公开 ODM 配置亦如此。

`bsd/sys/annibale_sensors.h:37` 定义 GPIO35。`annibale_sensors.c:322`、`:730` 和 `annibale_sensors_probe.inc` 读取输入和配置做诊断。当前配置没有启用这两路传感器的数据就绪中断。仅凭编号无法确定两颗芯片实际共线。保持 [P14](2026-12-20-sensors-imu-als-design.md) 的 SSC 订阅，禁止以 GPIO35 作为后置照度有效判据。

首轮对照 NFC 未打开、已打开、轮询、关闭后的 GPIO35 CFG 与后置照度序号。按相同遮挡动作记录 SSC 报告，分开统计无样本、数值不变和硬件超时。任何一侧需要修改 GPIO35 时先核对原理图或原厂运行态复用，未确认前停止。

### 5.3 设备接口与 I2C

首版 `nfctool` 独占 `/dev/annibale-nfc`。内核做授权状态检查、供电时序、I2C 和包边界。用户态负责 NCI 会话、版本、标签与 NDEF。命令结束关闭文件，空闲无轮询、无常驻服务。CLI 只提供下文的普通标签操作。

| 接口 | 规则 |
|---|---|
| `ANNIBALE_NFC_IOC_GET_INFO`，`_IOR('n',2,...)` | 依次为 32 位无符号 `version=1, owner, state, generation, timeout_ms, rx_packets, tx_packets, timeouts, short_io` 和有符号 `last_errno`。芯片与固件版本留在用户态会话 |
| `ANNIBALE_NFC_IOC_CHECK_OWNER`，`_IOR('n',4,...)` | `nfctool check-owner` 主动发起 §5.1 的只读平台查询，返回与 GET_INFO 同布局的快照。查询失败先清除旧归属，不能沿用历史许可。此调用不改 GPIO、供电或总线，不能单独授权接管 |
| `ANNIBALE_NFC_IOC_RESET`，`_IO('n',1)` | 重新检查归属，清除旧包并递增代次，按 §6.1 操作 VEN。返回时允许发首条命令，无需先等 IRQ |
| `ANNIBALE_NFC_IOC_SET_TIMEOUT`，`_IOW('n',3,uint32_t)` | 仅影响本次打开的后续阻塞读。首版允许 1..5000 ms，默认 2000 ms。整个包共用一个到期时刻 |
| `write` | 一次只接一个普通 NCI 包，3..258 字节且 `len == 3 + buf[2]`。先完整复制校验，再一次写出。成功返回整包长度，短写使会话失效 |
| `read` | 首版调用方提供至少 258 字节空间，否则在读总线前返回 `EMSGSIZE`。等待 GPIO75 有效，读 3 字节，再按 byte 2 读 0..255 字节。返回实际整包长度。第二段不再次等待新 IRQ |
| `close` | 停止等待、失效旧代次、释放总线。归属仍有效且本次负责上电时按平台约定关电。移除或撤销授权后不再操作引脚 |

1. SE0 目标速率为 1 MHz。先确认正常交接、时钟和复用。首批若可安全切 GPIO，采用专用开漏 I2C，候选 100 kHz，自行测量实际周期。仅拉低或高阻释放，检查 SCL 拉伸、ACK、总线空闲和 STOP。不得调用固定到 GPIO64/65 的 `annibale_i2c_xfer` 操作 NFC。
2. 从地址 `0x28` 的线上写／读地址为 `0x50/0x51`。每次读最后一字节发 NACK。100 kHz 下仅 258 个数据字节和 ACK 就需约 23.22 ms。量出实际延迟再判定是否能用于标签交流。若板级要求硬件 I2C 或时限不满足，转 SE0 GENI I2C 专项，先核协议 3、时钟和传输模式。
3. 首轮在阻塞读期间用线程级有界睡眠检查 GPIO75。空闲不定时扫描。接入 TLMM 电平 IRQ 后，先检查电平、登记等待、再检查一次，防止漏唤醒。ISR 只屏蔽本源并唤醒读线程。读完若线仍高，下一包直接可读。首版不声明 `poll/select` 能力。
4. 到期返回 `ETIMEDOUT`，信号返回 `EINTR`，非阻塞无数据返回 `EAGAIN`。半包、NACK、SCL 超时或中途取消均清理本次事务并置 `desynced`，下次先重新取得归属并复位。只有在未读入任何字节时才允许沿用原会话等待。已发出的写命令不能自动重放。

## 6. NFC 会话与标签操作

### 6.1 初始化报文和状态机

普通 NCI 包头恰为 3 字节。控制包 byte 0 的高 3 位是 MT，bit4 是 PBF，低 4 位是 GID。byte 1 的低 6 位为 OID，byte 2 为后续负载长度。数据包低 4 位为 ConnID。设备文件与 I2C 使用相同字节序列。

参考 [NCI 结构](https://github.com/torvalds/linux/blob/v6.12/include/net/nfc/nci.h#L204)、[NXP I2C 读取](https://android.googlesource.com/platform/hardware/nxp/nfc/+/refs/heads/android16-release/snxxx/halimpl/tml/transport/NfccI2cTransport.cc#164)和 [NXP 初始化命令](https://android.googlesource.com/platform/hardware/nxp/nfc/+/refs/heads/android16-release/snxxx/halimpl/hal/phNxpNciHal.cc#1643)。下载模式的帧格式不同，遇到该模式停止普通会话。

| 状态 | 操作 | 正常转移与异常 |
|---|---|---|
| `owned` | 检查 §5 后执行 `ANNIBALE_NFC_IOC_RESET`。原厂 `nfcc_hw_check` 在 `0x1714/0x1720/0x172c` 请求 VEN 高、低、高 | `gpio_set_ven` 仅在电平改变时等待，高后 10000..10100 µs，低后 20000..20100 µs。复读不符停止。此时不等 IRQ |
| `reset_sent` | 发 `20 00 01 00`，保留配置。原厂在 `0x1734..0x176c` 写 4 字节，发完等约 10 ms 再启用读等待 | 收 `40 00`，状态必须为 0。2.x 候选响应 `40 00 01 00`，接着等待 `60 00`。1.x 响应自身携带版本，按长度分支 |
| `reset_done` | 2.x 解析通知内复位原因、配置状态、NCI 版本、厂商和厂商信息长度 | 原厂 `0x17bc/0x1804` 两次读预期 4 和 13 字节，超时实参 2000。通用实现按包头长度读，厂商字段越界退出。复位原因异常或识别出下载状态时停止 |
| `init_sent` | 2.x 发 `20 01 02 00 00`，1.x 发 `20 01 00` | 收 `40 01`，检查状态，按对应版本读取 RF 接口、最大控制负载及连接限制。未知版本或长度矛盾时返回 `EPROTO` |
| `ready` | `nfctool init` 在这里报告版本、接口和长度并结束。`read` 才继续发现 | 每次打开重新初始化。会话结果保留在进程内，默认只输出协议类型、记录类型和长度 |

控制命令同时只允许一条在途。按 `generation + GID + OID` 匹配 RSP，NTF 独立派发。PBF 置位时按同一类型、路由和操作码重组，最后一段 PBF 清零。首版重组限制 4096 字节，溢出或交错错误终止会话。意外 `CORE_RESET_NTF`、接口错误、移卡和授权撤销须立即使当前标签句柄及数据额度失效。命令超时不跨代次接收迟到响应。

### 6.2 先读 NFC-A Type 2

以下十六进制为协议层测试输入，尚无本机 RF 成功记录。使用已知内容的普通 NDEF 测试标签。初次只开 A 轮询，不进入监听、卡模拟或后台发现。NCI 1.x／2.x PBF 重组、NFC-A Type 2 与 Type 4 只读状态机、NDEF 文本／URI 解码及 `nfctool read [--ndef] [--show-payload] [--timeout MS]` 已实现于 `userland/src/apps/nfc_ndef.h`、`nfc_tag.h`、`nfctool_read.inc` 与 `nfctool.c`，离线协议与 H1 向量由 `tools/tests/test-nfc-tag.py` 验证通过；🔍 真实物理标签读卡仍待持卡实测。

1. 先检查控制器支持的接口。Type 2 使用默认 FRAME 映射。若已支持并要测试 ISO-DEP，先发 `21 00 04 01 04 01 02`，等 `41 00 01 00`。含义是一条 ISO-DEP 协议、Poll、ISO-DEP 接口映射。映射对象是协议，发现参数选择射频技术。
2. 发 `21 03 03 01 00 01`，等待 `41 03 01 00`。允许直接收到 `61 05`。收到 `61 03` 时按通知类型收齐候选，只有单一合适候选才发 `21 04 03 <ID> 02 01` 选择 Type 2，等 `41 04` 成功和 `61 05`。多卡提示移开其他标签并停场。
3. 从 `RF_INTF_ACTIVATED_NTF` 逐段校验 Discovery ID、接口、协议、技术、最大数据负载、初始额度及各变长参数。Type 2 要求 FRAME=1、T2T=2、A Poll。卡号只在本次会话内用于判断换卡。每次发送按连接扣除额度，收到 `60 06` 按 ConnID 补充，特殊值 `0xff` 表示无流控限制。零额度时等待并保持总期限。
4. 静态 RF 连接 ID 0，发 `00 00 02 30 03` 读取第 3 页起的 16 字节。按协商的 FRAME 语义分离尾部 RF 状态，成功后才把 16 字节交给 Type 2 解析。短包、NAK、错误状态和移卡分别报告。不要将状态字节计入 NDEF。
5. 第 3 页的 CC 应以 `E1` 起始，检查映射版本和读权限，数据区从第 4 页起，长度为 CC 第三字节乘 8。后续按每次四页读取并裁到有效范围。遇到跨页 TLV 保留解析进度。处理 NULL、Lock Control、Memory Control、NDEF 和 Terminator，跳过保留区。扩展长度 `ff` 后跟大端两字节。超容量、未知布局或不支持的跨扇区读取须退出。
6. NDEF 逐条检查 MB、ME、SR、IL、TNF 及类型、ID、正文长度，校验所有加法后再取切片。首批仅解释未分块的 Text 和 URI，其他记录报告类型和长度。明确区分空标签、未格式化、拒绝访问和解析失败。URI 只显示，禁止自动打开。
7. 操作结束、取消或发现超时，若仍在受控 RF 状态，发送 `21 06 01 00` 退到 Idle。等待 `41 06`，已激活时再等 `61 06`。控制器已主动停场时按实际状态结束。随后清理缓冲、关电、关闭文件。归属已丢失时只清理本地状态。

### 6.3 Type 4 和写入的独立验收

- Type 4 只在 ISO-DEP 可用时执行。发现选择报文末两字节为 `04 02`。通过协商后的数据连接发 `00 A4 04 00 07 D2 76 00 00 85 01 01 00` 选择 NDEF 应用，再发 `00 A4 00 0C 02 E1 03` 选择 CC 文件。以下为应用层 APDU，发送时另加 NCI 数据头。所有 APDU 必须检查 SW1/SW2，首版只接受 `9000` 成功。
- 用 `00 B0 00 00 02` 读取大端 CCLEN。检查长度后按偏移继续读取映射版本、MLe、MLc 和文件控制 TLV。每次 `READ BINARY` 的 `Le` 同时受剩余长度、MLe、短 APDU 约束。超过已实现地址范围时报告不支持，不能截断偏移。
- 由 CC 取得 NDEF 文件 ID、容量和读权限。选择文件，先读大端 NLEN，再按 MLe、剩余长度和本地限制分段读取。首批支持两字节 NLEN 的标准文件，扩展文件显式报不支持。ISO-DEP 激活成功仍可能没有 NDEF 应用。
- 写入只对专用可写 Type 2 测试标签开放。先在同一会话内校验型号、CC、静态和动态锁位、保留区、长度及待修改页，显示拟写入内容并由操作者确认。仅允许布局已验证的单 NDEF 区。对未知布局、受保护页、OTP、配置区或需改动锁位的情况拒绝。
- 先写空长度，再按完整页保留无关字节写正文和结束符，确认后最后写有效长度。每页检查应答，换卡、掉电或超时立即停止，不盲目重试。重新激活后独立读回逐字节比对。中断时允许出现空记录，不能承诺原内容可恢复。读验收不依赖写功能。

## 7. 23G90 原生服务边界

### 7.1 静态依赖

`com.apple.nfcd.plist` 以 `mobile` 运行 `/usr/libexec/nfcd`，声明 `com.apple.nfcd.service.corenfc` 和两个 hwmanager 服务，另有 `AppleStockholmSPMINotification` 匹配及 XPC activity。`userland/mkjobs.py:159` 的 `DENY` 用于 `--rest` 筛选。显式 labels 在 `:298` 单独处理，`ALLOW` 仅调整过滤词。验收应核对生成的 job 和实际触发源。

23G90 的 `libPN548_API.dylib` 导出 115 个 `NFDriver*` 符号。`nfcd` 直接导入 82 个，反汇编中找到相同数量的不同目标。以下地址为未加 ASLR 的虚拟地址。表中列出静态可达调用点，具体运行分支待核。

| 地址 | 调用与约束 |
|---|---|
| `0x1001ae61c` 所在函数，`0x1001ae9bc` | 唯一 `NFDriverOpen` 调用，传入两个地址，返回句柄保存在对象 `+8`。空句柄跳到 `0x1001aef68` |
| `0x1001aea34..0x1001aedb4` | 29 处 `NFDriverSetCallback`。首处参数为句柄、编号 0、带 arm64e 签名的函数指针和上下文。编号覆盖 0..32 中的离散值，不能按连续下标生成契约 |
| `0x1001af378`、`0x1001af410`、`0x1001afd30` | `LoadStack` 返回值低 32 位为 0 时进入后续取信息路径。`GetControllerInfo` 输出到调用方缓冲。同一函数还有 `Close` 路径 |
| `0x10017dd6c`、`0x10017dddc`、`0x1001b38e4` | `SetPollingConfig`、`SetPollingProfile`、`RestartDiscovery` |
| `0x1001384a8`、`0x100138c3c`、`0x10013a48c` | `RemoteDevConnect`、`RemoteDevCheckNdef`、`RemoteDevReadNdef`。另有异步接收、ISO14443 收发和其他标签类调用 |
| 库内 `0x2a35bb8ec`、`0x2a35bba58` | `NFDriverOpen` 和它引用的 `com.apple.uart.stockholm` |
| 库内 `0x2a35abd3c`、`0x2a35d1404` | `stockholm-spmi` 的两处直接字符串引用。后一处还根据状态选择 `hammerfest-spmi`。不能据此预测唯一启动失败点或错误日志 |

### 7.2 原生接入的判定步骤

1. 基础标签读取成功后，先在没有独立工具占用硬件的情况下观察原版服务的启动与退出。记录触发服务、实际选择的传输、初始化返回和首次必需的硬件能力。不能以预想的报错文本验收。
2. 按启动、轮询、连接、NDEF、失联和关闭分组，逐个确认实际调用的参数布局、返回码、回调线程、对象所有权和关闭后的回调取消。原生接入需要正常的系统权限检查和单一硬件所有者。缺失必须的苹果硬件服务时保持独立工具方案。
3. 原生验收用获得正常权限的 CoreNFC 应用，覆盖用户取消、无标签超时、移卡、重复会话和应用退后台。单独工具读到 NDEF 只验收 §6。本计划不提供 Apple Pay、Wallet 支付或安全元件功能。

## 8. Type-C 模拟开关

两份树的 `qcom,wcd_usbss` 和 `qcom,dp-aux-switch` 均引用 `0x516`，目标 `wcd939x_i2c@e` 禁用。`fsa4480@42` 的 phandle 为 `0x517`，状态为 `ok`。两者是不同的设备。声卡属性 `qcom,msm-mbhc-usbc-audio-supported=0`。WCD939x 音频 Codec、I2C 开关和数字 USB Audio 分别核对。

### 8.1 先核实实装与物理通路

- 从固件保留的 USB 数据模式开始。确认原生 USB、loader、充电器和其他控制器均未占用 SE3 或依赖切换动作后，仅读 `0x42` 的 `0x00/0x04/0x05/0x07`。记录 ID、设置、控制与状态，分别对照无附件、两种插头方向和拔出。地址 NACK 或型号不匹配均停在此步。
- `fsa4480_probe+0xc0` 附近将 ID 与 `0xf6` 比较，匹配后进入 DIO4485 特有初始化。其他 ID 的默认分支不足以确定实际料号。未取得器件资料、上电初值和原厂变体初始化时保持原状。
- 分别确认 Type-C 控制器报告 Audio Adapter、板上左右声道和麦克风真实走线、Codec 模拟输出和输入端点、ADSP 音频路由及电源条件。USB 数字耳机应以 Host 枚举和音频类流为验收对象，不能触发下列模拟切换。

### 8.2 已确认模拟附件后的顺序

| 原厂行为 | 实施条件与处理 |
|---|---|
| `fsa4480_usbc_analog_setup_switches` 的状态 1 | `.text+0x160..0x178` 先选 control=`0x00`、settings=`0x9f`，再通知音频消费者。仅在实际型号、连接状态和通路均已确认时使用 |
| `fsa4480_usbc_update_settings` | 先读 `0x05` 和 `0x04`，若均相同直接返回。否则 `0x04←0x80`，`0x05←control`，等待 50..55 µs，再 `0x04←settings`。每步检查 I2C 结果，最后读回 |
| 状态 0 | `.text+0x180..0x19c` 先通知音频侧撤销路由，再恢复 `0x18/0x98`。该值是原厂该分支的目标，仅限与板级默认态一致的器件 |
| DP AUX | `fsa4480_switch_event` 另读 `0x07` 并比较 `0x1c/0x23`。此分支不作为模拟耳机或 USB2 数据方向的判断依据 |

接入时由 Type-C 状态变化驱动同一个串行工作队列，事件附连接代次。插拔期间先静音，复核代次后才切开关、提交 Codec／ADSP 路由并解除静音。拔出或切回 USB 数据时撤销麦克风与输出端点，再恢复开关。失败时保持静音并恢复已核对的原状态，无法确认时停止继续写入。

回归覆盖无附件、插反、快速拔插、锁屏恢复、充电、USB2 枚举和扬声器切回。模拟耳机只在通路确认后验收左右声道、麦克风和线控。USB 路径按[原生 USB 设计](2026-12-20-native-usb-design.md)执行。

## 9. 供电与音频功放

### 9.1 HL7603 的普通阈值和 HBM 条件

原厂 `hl7603.ko` 负责升压旁路。两份 K90 树都有 `vout_threshold=0xd7a`，均未设置 `support_hbm` 和 `hbm_vout_threshold`。本板的 HBM 切换流程保持 SE6 不变。电荷泵、电量计和无线充电策略分别按[充电设计 §3.6](2026-12-20-charging-design.md#36-se6-升压旁路与无线充电)及其相关章节处理。

| 模块 `.text` 偏移 | 分支与换算 |
|---|---|
| `0x494..0x4e4` | 解析普通阈值，缺省 3400 mV。`of_find_property` 查 `support_hbm`，结果写入对象 `+0x28`。属性存在才解析第二阈值。普通与 HBM 阈值分别在 `+0x2c/+0x30` |
| `0x514..0x51c`、`0x360..0x430` | probe 以普通值调用设阈函数。有效输入 2850..5500 mV，寄存器 `0x02` 编码为 `floor((mV − 2850) / 50)`。3450 对应 `0x0c`。原厂写后读回，计算值尚无本机读数 |
| `0x55c..0x570`、`0x5f4..0x638` | 注册面板通知。回调先比事件 `0x3f`，再读 notifier `+0x18`，即对象 `+0x28`。标志为 0 直接返回。开启时按事件数据选择普通或 HBM 值。模块 BTF 对应 `MCA_EVENT_TYPE_PANEL=7`、`MCA_EVENT_PANEL_HBM_STATE_CHANGE=63` |

1. 后续先确认 SE6 管理方、实装器件和输出实际负载。获准访问总线后仅在原电源状态下读 `0x02`，记录启动、正常亮度、回落后的数值。未确认调压条件时不复制原厂 probe 写动作。
2. 若读数偏离 `0x0c`，先核查启动固件配置、器件版本及其他所有者。禁止由显示驱动直接纠正。若引入配置不同的板型，先核实第二阈值、供电保护和通知时序，再在电源模块单独处理。
3. [显示设计阶段 0](2026-12-20-display-vsync-brightness-design.md#54-nits-标定缺口与阶段-0) 仍需完成亮度标定和温控。无线 FOD 参数不参与上述换算，其他板型按实际接收器、线圈、供电路径和热保护单独评估。

### 9.2 功放探测与回归

`annibale_audio_amp.c` 已实现开漏总线、复位、探测、TFA 冷启动及 SIA 初始化。`sia9197x_init_one` 读取 `0x00`，向 `0x05` 写静音或运行值，再写 `0x06`。现有 SIA 成功条件只覆盖配置事务。TFA 另有管理器完成检查。[M3](../backlog/multimedia.md) 已记录双路 TFA9866 的播放测试。

- 审阅已有 `damp:` 日志时分开记录上下两个地址的应答、ID、校准值和状态。当前分型在任一地址应答时就可进入该供应商分支，探测失败也会配置默认 TFA。单个 ACK 和默认日志都不能验收双声道。
- TFA 批次先复核两边 REV、校准和启动完成，SIA 批次补齐芯片 ID 判据、静音、过温／过流与关闭读回的器件资料。任一路未识别时保持该路静音。通过现有驱动排查，不额外创建 hub0 主控。
- 先静默检查寄存器和路由。实际听辨、测试音按[真机手册](device-test-playbook.md)和工作区声音约束执行。音量条延迟按 M21 查会话与按键时间，独立于功放识别。

## 10. 文件落点与验收顺序

### 10.1 实施文件

下表 K 以 `hackios-xnu-kernel/` 为根，U 以 `hackios-xnu-userland/` 为根。每一批都要检查最终镜像的程序、签名、共享头版本和启动条件。诊断批次只在明确选择时注册设备，缺少设备时工具返回可辨识错误。

| 所属 | 路径 | 动作 |
|---|---|---|
| K | `xnu/files/bsd/sys/annibale_ir.h`、`annibale_nfc.h` | 分别声明固定宽度的设备 ABI。与 U 使用同一份头，校验字段偏移、结构体长度和 ioctl 编码。约定 IR 状态按 off、preparing、sending、draining、canceling、fault 从 0 递增。NFC owner 按 unknown、AP、other 从 0 递增，状态按 off、owned、ready、desynced、fault 从 0 递增，其中 ready 仅指传输就绪 |
| K | `xnu/files/bsd/dev/annibale/annibale_ir.c`、`annibale_nfc.c` | 各自实现 cdev、锁、状态与退出。IR 编码单独放 `annibale_ir_wave.h` 供宿主验证。共享投票按 §2 一并修改现有写入点 |
| K | `xnu/files/bsd/dev/annibale/annibale_qtee.c` | N0 仅增加 §5.1 的内部只读查询。将未知归属、安全域持有、平台未就绪与通信错误分别报告。复核已有基带客户端的初始化与关闭顺序 |
| K | `xnu26/patches/04-bsd%conf%files.patch` | 按已有 `bsd/dev/annibale/annibale_audio_amp.c` 的方式登记新编译单元。检查补丁应用后的 `bsd/conf/files` 和实际内核符号 |
| K | `xnu26/patches/08-bsd%kern%bsd_init.c.patch` | 在 `devfs_kernel_mount` 后同现有初始化组调用。节点创建失败撤销 major。启动时不发射、不拉 VEN，设备失败不得阻止系统启动 |
| K | `xnu/files/osfmk/arm64/gic_v3_irq.c`、`loader_return.c` | 复用前者 attach／mask／detach，按后者的停机条件增加本设备静默结果。核对正常退出、资源保留和异常返回三条路径 |
| U | `userland/src/apps/irtool.c`、`nfctool.c` | 只调用公开设备 ABI。NCI 状态机与 NDEF 解析分别放在可宿主编译的 `nfc_nci.h`、`nfc_tag.h`、`nfc_ndef.h` 与 `nfctool_read.inc`。首批不改原版服务筛选 |
| U | `userland/compile_targets.py`、`userland/build.sh` | 参照 `anntouch` 登记 exe 目标，加入 `obj` 到 `root/bin` 的复制清单。核实 `/annibale/bin/irtool` 和 `/annibale/bin/nfctool` 进入目标载荷。最小启动镜像保持原有依赖 |
| K／U | 各仓 `tools/tests/` | 用已有宿主 fixture 方式编译实际编码和协议函数，模拟 MMIO、I2C、时钟和撤销事件。测试不能只检查源码字符串 |

### 10.2 从宿主到实机

| 批次 | 执行动作 | 完成判据及停止条件 |
|---|---|---|
| H0 | 宿主验证 §3 样例、6 档频率、长度和对齐边界、短写、缺 FIFO、DFS 无整除档、并发投票 | 波形逐字一致，蓝牙 bit10、相机和 PCIe bit20/21 不丢失。任一异常不得残留 IRQ 或释放仍被访问的内存 |
| H1 | 模拟 NCI 1.x／2.x、零长、最大 258 字节、截断、NTF 先到、零额度、掉卡、换代与撤销 | 非法包不出总线，迟到包无法完成新会话。用 `E1 10 12 00` 和 `03 09 D1 01 05 54 02 65 6E 4F 4B FE` 测试 Type 2，得到 144 字节数据区和英文 Text `OK`。把长度改大必须报错 |
| B | 分别编译 K 和 U，复核产物后按[开发指南](../development.md)合成诊断镜像 | 检查两份头的版本、设备初始化符号、工具签名及最终命令行。关闭诊断选择时与原版基线一致 |
| I0 | 首轮读回公共投票、SE15 协议、FIFO、时钟预设和引脚初态，检查实物空闲电平与供电 | 有可用源、明确 LED 关断条件且无其他使用者才能发射。记录挂起、恢复和退出时的投票差异 |
| I1 | `irtool send --hz 38000 --raw 100,100,100`，再单独执行 `irtool send --nec 20:DF:10:EF` | 逻辑分析仪确认每周期 51 点、高 20 点、帧尾低。接收头独立解出四字节。触摸、蓝牙、相机和 Wi-Fi 正常，待机无重复中断 |
| N0 | 先执行 `nfctool status` 检查冷启动缓存，再执行 `nfctool check-owner`，核验交接和 §5 资源记录 | 归属未明时确认没有 GPIO／I2C 写入。资源条件全部满足后方可进入 N1 |
| N1 | `nfctool init` | 记录实际版本、RSP／NTF 长度、RF 接口、错误与结束状态。启动失败先按总线、供电、版本分层排查，不自动下载固件 |
| N2 | `nfctool read --ndef` 对照已知 Type 2 标签，再独立测试 Type 4、空场、两卡、移卡和取消 | 内容与对照一致。失败能停场，重复打开无旧包，GPIO35 配置和后置光感正常。仅在用户显式要求显示时输出标签正文，不写日志或缓存文件 |
| U0／P0 | 分批核实 SE3、SE6、hub0，操作见 §8 和 §9 | 缺乏器件或布线确认时停在已有记录和只读核对。每个设备单独记录前后状态及恢复结果 |

执行时遵守[协作手册](debugging-and-collaboration.md)和[真机手册](device-test-playbook.md)。每批最多三轮，一轮改变一个变量。常规退出回到桌面。发生失控发射、异常升温、路由未恢复或中断持续增长时中止该批次，先静默并按手册恢复。未完成的功能保留诊断选择，原场景、并发回归和退出全部通过后再纳入日常载荷。

## 11. 静态资料与复核方法

### 11.1 版本与适用范围

- 顶层 `09b967f`，K `9ff16cf3`，U `9bbdfc0`。两份树的选择见 §2。原厂 OTA `OS3.0.303.0.WPKCNXM` 的 `vendor_dlkm.img` 与本地核验清单中 SHA-256 一致。`modules.load` 列有四个模块，不能单凭加载清单判定实装。
- 红外 HAL 来自 [SM8750-AB 提取树](https://github.com/SM8750-AB/vendor_xiaomi_annibale/blob/5d498c3ffd6260c6b9817aa417f4c44d639a2376/proprietary/odm/lib64/hw/consumerir.qcom.so)和 [soytony 提取树](https://github.com/soytony/proprietary_vendor_xiaomi_annibale/blob/1e1509837ee796de4fd85719bfc66896f8bb06fc/proprietary/odm/lib64/hw/consumerir.qcom.so)。
- 两份提取树还核对了 [NXP 配置](https://github.com/SM8750-AB/vendor_xiaomi_annibale/blob/5d498c3ffd6260c6b9817aa417f4c44d639a2376/proprietary/vendor/etc/libnfc-nxp.conf)和 [STK6A2X 配置](https://github.com/SM8750-AB/vendor_xiaomi_annibale/blob/5d498c3ffd6260c6b9817aa417f4c44d639a2376/proprietary/odm/etc/sensors/config/sm8750_stk6a2x_back.json)。公开文件与本机安装版本是否相同仍待核，两个提取仓可能共用来源。
- 23G90 的系统卷和同版本 split cache 用于 §7。红外未找到可直接承接消费级遥控波形的原生接口。首批只承诺工具入口，尚无系统遥控器集成结论。

| 输入 | SHA-256 |
|---|---|
| `vendor_dlkm.img` | `b958f4d977b78da9717bbb2efe8003569e062eedeb988ca6a5fe457c9d6cb1b7` |
| `ir-spi.ko` | `372ac803c6671199ff050a1b09ce9672fb0a00ffd6d35fcf3103956752c98c89` |
| `consumerir.qcom.so` | `4f1561acefdc8c514e55c88ff2482f8d914eb5f8886e1da0c386bed837d63507` |
| `nxp-nci.ko` | `4a1a36f9a49e768124f754142b72efade2bd9144498fd2b6af315081c762f293` |
| `hl7603.ko` | `b8764950d66a8d8bcc606a677b56fbb2610d0c8271cff8cf74700260b2be7f86` |
| `fsa4480-i2c.ko` | `be74a6887f095f6768b23a5fc02a562ba9ddbcbb222c2791b098e96907eb01f1` |
| `nfcd` | `ccefd478ec4a3777128118a3c46ffb8a212df98fbf25303c72f272ebb9e5ea62` |

### 11.2 离线复算结果

✅ 本轮核对了四个原厂模块的摘要。按 AArch64 乘法与移位指令复算六个载波档、§3.3 两组输入的样点数、高样点数、首三字和提交长度，结果与表格一致。按 GENI 向量定义分别计算了两项 TX packing。对 0..65535 的整数输入检查 HL7603 分支边界，并逐项核对有效区间的阈值换算。以上均为静态计算，未执行手机上的驱动。

🔍 同版 OTA 的 vendor 分区范围请求没有取得有效数据。红外 HAL 位于公开提取树的 ODM，NXP 配置位于 vendor。后续若有本机分区文件，先比对 HAL 摘要、NXP 配置和实际板型，再决定是否沿用对应参数。

### 11.3 只读复核命令

从工作区根目录执行。准备 `dump.erofs`、`dtc`、LLVM、Xcode 命令行工具和仓库的 DSC 依赖。将 `LLVM_OBJDUMP` 指向支持 AArch64 的 `llvm-objdump`，`IR_HAL` 指向自有的对应 HAL 文件。先核大小和摘要，再比较符号相对偏移。不同版本需重新定位。

```sh
vendor=out/p13-ipa-vendor-dlkm/vendor_dlkm.img
nfcd=hackios-xnu-kernel/ios26/rootfs/usr/libexec/nfcd
dsc=hackios-xnu-kernel/tools/dsc/dsc.py
ls -lh "$vendor" "$nfcd" "$IR_HAL" docs/analysis/data/annibale.dts.gz
shasum -a 256 "$vendor" "$nfcd" "$IR_HAL"
dump.erofs --ls --path=/lib/modules "$vendor" | rg -F --max-count 8 -e ir-spi -e nxp-nci -e hl7603 -e fsa4480
for module in ir-spi nxp-nci hl7603 fsa4480-i2c; do
    dump.erofs --cat --path="/lib/modules/$module.ko" "$vendor" | shasum -a 256
done
dump.erofs --cat --path=/lib/modules/nxp-nci.ko "$vendor" | "$LLVM_OBJDUMP" -dr --disassemble-symbols=gpio_set_ven,nfcc_hw_check -
dump.erofs --cat --path=/lib/modules/hl7603.ko "$vendor" | "$LLVM_OBJDUMP" -dr --disassemble-symbols=hl7603_probe,hl7603_panel_notifier_cb -
"$LLVM_OBJDUMP" -d --start-address=0x4234 --stop-address=0x44d8 "$IR_HAL"
plutil -p hackios-xnu-kernel/ios26/rootfs/System/Library/LaunchDaemons/com.apple.nfcd.plist
nm -um "$nfcd" | awk '/_NFDriver/ && /from libPN548_API/{count++} END{print count}'
otool -tvV "$nfcd" | awk '/symbol stub for: _NFDriverSetCallback/{count++} END{print count}'
python3 -B "$dsc" exports libPN548_API.dylib --filter NFDriver --limit 500
python3 -B "$dsc" refs libPN548_API.dylib 0x2a35d7e6f
```
