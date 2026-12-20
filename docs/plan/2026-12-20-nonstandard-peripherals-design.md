# K90 非苹果标准外设接入方案与详细设计（2026-12-20）

跟进：`P8`、`M3`、`M21` 与[外设待办](../backlog/platform.md)、[多媒体待办](../backlog/multimedia.md)。适用版本：XNU 12377（`k90-port`）+ 原版 iOS 26.6.2（`23G90`，iPhone18,3／V57AP，arm64e）。文档性质：纯静态分析与详细架构设计，未改动内核或用户态代码。

## 1. 结论与范围

本方案覆盖[硬件图谱 §8](../analysis/annibale-hw-map.md)中不属于苹果标准外设的 I2C／SPI 器件：红外发射器、NFC 控制器、USB Type-C SBU 开关、充电泵与电量计、无线充电接收器、音频功放。触摸、摄像头、调试 UART、Wi-Fi／蓝牙已有专门文档，本文不重复其实现。

结论按可执行性分档。

| 器件 | 当前状态 | 可行性 | 建议 |
|---|---|---|---|
| 红外发射器（`ir-spi`，SPI SE15） | 🔍 未驱动 | 高 | 作为第一个落地项。现有触摸驱动的 GENI SPI 寄存器序列可复用，内核只增加 SPI 发送与设备节点，用户态实现协议编码 |
| NFC 控制器（`qcom,sn-nci`，I2C SE0） | 🔍 未驱动；`nfcd` 在 `mkjobs.py` 的 `DENY` 中 | 中 | 先做独立 NCI 守护进程与 TrollStore 应用，支持标签读写；原版 `nfcd`／CoreNFC 需要额外的 `NFDriver*` 替换层，单独立项 |
| USB Type-C SBU 开关（FSA4480，I2C SE3） | 🔍 未驱动；USB-C 模拟音频在声卡中关闭 | 中低 | 只有明确需要 USB-C 有线耳机时再做；需要同时改音频路由与声卡能力 |
| 充电泵 SC8585 与电量计 BQ27Z561（I2C SE5） | ⚠️ BQ27Z561 已读；SC8585 未 probe | 已由既有设计覆盖 | 按[有线充电、快充与电池管理详细设计](2026-12-20-charging-design.md)执行；本文不重复寄存器与分阶段矩阵 |
| 无线充电接收器 HL7603／SC96281／NU1652（I2C SE6） | ❌ 未驱动；MCA 无线策略全部 disabled | 外部约束 | 现有证据判定本机没有可用无线充电链路；`HL7603` 节点与共享 FOD 表只作硬件记录，不排期 |
| 音频功放 TFA9865／TFA9866 与 SIA9197x（hub I2C0） | ✅ 已实现，驱动会探测实际器件 | 已完成 | 仅做实际器件与声道复核，不安排新实现 |

本文的详细设计以红外与 NFC 为主；充电类器件引用既有充电设计，无线充电按现有证据不排期。

## 2. 硬件清单与 DTS 事实

以下参数来自 `docs/analysis/data/annibale.dts.gz` 与[硬件图谱](../analysis/annibale-hw-map.md)。中断号写作 `GPIO` 时直接给 TLMM 编号；`INTID` 仅用于需要 GIC 的路径。

| 器件 | 总线与基址 | 地址 | 引脚 | 中断／复位 | 供电与备注 |
|---|---|---|---|---|---|
| 红外发射器 | SPI `qupv3_se15_spi`，`0x0089c000`，`0x4000` | CS0 | MISO GPIO28、MOSI GPIO29、CLK GPIO30、CS GPIO31，功能 `qup2_se7_l0..l3` | 无中断 | 子节点 `compatible = "ir-spi"`，`spi-max-frequency = 19200000`；无 `irda_regulator`、无 `led-active-low`、无 `duty-cycle` |
| NFC 控制器 | I2C `qupv3_se0_i2c`，`0x00a80000`，`0x4000` | `0x28` | SDA GPIO32、SCL GPIO33，功能 `qup1_se0_l0/l1`，外部上拉 | VEN GPIO34、CLKREQ GPIO35、IRQ GPIO75（下拉，高有效待实测） | `compatible = "qcom,sn-nci"`，`qcom,clk-freq-out = 1000000`；无 `firmware-name`、无电源属性 |
| USB Type-C SBU 开关 | I2C `qupv3_se3_i2c`，`0x00a8c000` | FSA4480 `0x42`；WCD939x `0x0e` 为 `disabled` | SDA GPIO44、SCL GPIO45 | 无 | `compatible = "qcom,fsa4480-i2c"`；声卡 `qcom,msm-mbhc-usbc-audio-supported = <0>` |
| 充电泵 | I2C `qupv3_se5_i2c`，`0x00a94000` | SC8585 `0x6e`；BQ27Z561 `0x55` | SDA GPIO52、SCL GPIO53 | CP_INT GPIO68（上拉输入）、CP_NLPM GPIO110 | `compatible = "sc8585_master"`；OVP／OCP 阈值见 DTS；`support_reverse_quick_charge` |
| 无线充电接收器 | I2C `qupv3_se6_i2c`，`0x00a98000` | HL7603 `0x77` | SDA GPIO56、SCL GPIO57 | 无 | `compatible = "hl7603"`，`vout_threshold = 0xd7a`（3450 mV）；根节点另有 `mca_sc96281_fod_data` 与 `mca_nu1652_fod_data` 两套 FOD 参数；MCA 无线策略全部 disabled，节点存在不等同于能力 |
| 音频功放 | I2C hub `qupv3_hub_i2c0`，`0x00980000` | TFA `0x36`／`0x34`；SIA `0x6c`／`0x6e` | SDA GPIO64、SCL GPIO65 | 复位 GPIO108／107，IRQ GPIO66／84，扬声器切换 GPIO67 | 1.8 V 由 RPMh `ldob15` 提供；现有 `annibale_audio_amp.c` 已探测 TFA9865／9866 |

补充事实：

- 红外 SPI 的 `spi-max-frequency` 是控制器上限。Linux `ir-spi` 驱动实际把每次传输的 SPI 时钟设为 `carrier_hz × 16`；38 kHz 对应 608 kHz，19.2 MHz 只是控制器上限。
- `ir-spi` 子节点没有 `led-active-low`，默认高有效；没有 `duty-cycle`，默认 50%；没有 `irda_regulator`，驱动按无调节器处理。首轮上机前需确认红外 LED 的供电轨是否常开。
- 主线 `ir-spi` 驱动的 OF 匹配字符串是 `ir-spi-led`，K90 DTS 写的是 `ir-spi`；自研驱动同时匹配两者，避免因字符串差异漏匹配。
- NFC 的 I2C 总线为 1 MHz，但 `qcom,sn-nci` 的 VEN／CLKREQ 时序与固件加载由厂商驱动或 HAL 负责；DTS 没有给出固件文件名。
- `wcd939x_i2c@e` 为 `disabled`，实际活动的 Type-C 开关是 FSA4480。FSA4480 只切换 SBU／模拟音频，不承担 USB 数据角色或 PD 协商。
- 无线充电的 `hl7603` 与根节点的 SC96281／NU1652 FOD 参数同时存在，说明存在多供应商或不同硬件批次；实际器型必须在只读阶段通过 I2C 芯片 ID 确认。

## 3. iOS 26.6.2 原生边界

### 3.1 红外

23G90 系统卷没有红外框架、守护进程或 HID 消费者。`/System/Library/LaunchDaemons` 中没有与红外对应的 job，`IOKit` 也没有可复用的红外服务。红外只能通过自建内核设备节点与用户态工具提供，无法接入系统级“遥控器”设置。

该结论来自对 23G90 系统卷 LaunchDaemons 与 IOKit 导出的静态扫描；若后续镜像变更或发现 `AppleIR` 相关组件，再重新评估复用路径。

### 3.2 NFC 与 `nfcd`

`com.apple.nfcd.plist` 以 `mobile` 用户运行 `/usr/libexec/nfcd`，声明 `com.apple.nfcd.hwmanager`、`com.apple.nfcacd.hwmanager`、`com.apple.nfcd.service.corenfc` 与钱包展示服务。它的 `LaunchEvents` 匹配 `AppleStockholmSPMINotification`（`fury.spmi.activity`），这是苹果自家 Stockholm NFC 控制器的 SPMI 活动通知。

`nfcd` 的依赖与证据：

- 链接 `libPN548_API.dylib`、`libnfshared.dylib`、`NearFieldPrivateServices.framework`、`libAppleSSE.dylib` 与 `libFDR.dylib`。
- `libPN548_API.dylib` 导出 115 个 `NFDriver*` 函数，包括 `NFDriverOpen`、`NFDriverLoadStack`、`NFDriverConfigureSPMIIRQ`、`NFDriverSecureElement*`、`NFDriverRemoteDev*`。
- `NFDriverOpen` 引用 `stockholm-spmi`、`com.apple.uart.stockholm`、`com.apple.stockholm.driverQueue.primary/secondary` 与 `com.apple.stockholm.callbackQueue.primary/secondary`。
- `nfcd` 的 entitlements 包含 `com.apple.private.stockholm.allow`、`com.apple.stockholm.kext.entitlement`、`com.apple.hammerfest.kext.entitlement`、`com.apple.private.applesse.allow`。
- `hackios-xnu-userland/userland/mkjobs.py` 当前把 `nfcd` 放在 `DENY` 中。

K90 的 NFC 是 I2C 上的 `qcom,sn-nci`（NXP SN 系列 NCI 控制器），与苹果 `stockholm-spmi` 属于不同传输。原版 `nfcd` 直接启动会在查找 `stockholm-spmi` 时失败（待 N1 验收时用日志确认），日志会出现 `Could not find service`、`Failed to open a driver session` 或 `NFCC is not working`。因此有三条路径：

1. 独立 NCI 守护进程，直接打开 `/dev/annibale-nfc`，不依赖 `nfcd`。可支持标签读写，不能接入 CoreNFC。
2. 实现 `NFDriver*` 兼容库并注入 `nfcd`，让原版 `nfcd` 通过我们的库访问 K90 的 NCI 控制器。可保留 CoreNFC 标签读取，但需要匹配 115 个导出函数与回调语义，工作量大。
3. 在核心里发布 `stockholm-spmi` 服务并模拟苹果 SPMI 协议，让原版 `libPN548_API` 直接工作。需要还原苹果私有的 SPMI 命令与共享内存布局，风险最高，暂不采用。

Apple Pay、Wallet 卡片模拟与安全元件依赖 `libAppleSSE` 与苹果 SE 硬件，K90 没有对应硬件，三条路径都无法提供。

## 4. 红外发射器详细设计

### 4.1 内核驱动文件与职责

新增 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ir.c`（约 350 行）与 `annibale_ir_private.h`（约 220 行），并在 `xnu/files/bsd/sys/annibale_ir.h` 定义用户态共享 ABI。驱动职责：

- 映射 TLMM、GCC 与 SE15 寄存器，配置 GPIO28–31 与 SE15 时钟。
- 把用户态提交的脉冲／间隔时长编码为 `ir-spi` 需要的 16 位载波字，经 GENI SPI 以 600 kHz 发送。
- 暴露 `/dev/annibale-ir` 字符设备与只读 `kern.annibale.ir_status`。
- 不解析红外协议，不保存按键码，不做学习功能；K90 只有发射器，没有接收器。
- 不直接 include `annibale_touch_bus_private.h`：该头文件带触摸专用的 `tlmm`／`gcc`／`se` 静态全局。把 `geni_spi_init` 与 `geni_transfer` 的寄存器序列复制为 `ir_geni_spi_init`／`ir_geni_transfer`，只保留 IR 需要的 FIFO 循环、错误恢复与可调 deadline。

### 4.2 引脚、时钟与 SPI 初始化

| 项目 | 值 |
|---|---|
| TLMM 基址 | `0x0f100000` |
| GPIO 配置寄存器 | `tlmm + 0x1000 * pin`，`GPIO_IO = +4` |
| 红外引脚 | GPIO28 MISO（`qup2_se7_l0`）、GPIO29 MOSI（`l1`）、GPIO30 CLK（`l2`）、GPIO31 CS（`l3`） |
| 引脚配置 | function 1，无上拉，6 mA，输入方向由 SPI 外设控制 |
| GCC 基址 | `0x00100000`，映射至少 `0x53000` |
| QUP2 wrapper 投票 | `GCC_QUP_VOTE = 0x52010`；置位 bit0（core）、bit1（s_ahb）、bit2（m_ahb）、bit3（core_2x）、bit11（s7）。bit11 按 s6 的 bit10 同一布局推导，首轮读回确认 |
| QUP2 总线时钟 | `M_AHB_CBCR = 0x23298`、`S_AHB_CBCR = 0x2329c`、`CORE_CBCR = 0x232a0`，bit31 为 1 表示关闭 |
| SE15 分支 | `CBCR = 0x1e8a8`，`RCG = 0x1e8b8`；偏移来自 `annibale_sensors_scan.inc` 的 `scan_halt_wrap2[7]` 与 `annibale_bt_uart.c` 的 s6 布局 |
| RCG 父时钟 | `{19.2 MHz, 600 MHz, 0, 0, 0, 0, 300 MHz, 0}`，与 `annibale_bt_uart.c` 的 `s6_parent_hz` 相同 |
| 目标 SPI 时钟 | 600 kHz（19.2 MHz ÷ 32），对应 16 bit／周期的 37.5 kHz 载波；首版 `carrier_hz` 固定 37500，保证包络时序与 SPI 时钟一致 |
| SE15 基址 | `0x0089c000`，大小 `0x4000` |

时钟初始化顺序：

1. 映射 GCC、TLMM、SE15；读回 `GCC_QUP2_*_CBCR`，确认 wrapper 2 总线时钟可访问。
2. 写 `GCC_QUP_VOTE |= (1 << 0) | (1 << 1) | (1 << 2) | (1 << 3) | (1 << 11)`，等待 core／s_ahb／m_ahb 的 bit31 清零。
3. 配置 SE15 的 RCG：写 `M = 0`、`NOT(N-M) = 0xffff`、`NOT(D) = 0xffff`、`CFG = (old & (1 << 20)) | 1 | (0 << 8) | (0 << 12)`，再写 `CMD |= 1`，等待 `CMD` bit0 清零。读回 `CFG`，确认源为 0、divider 为 0。
4. 写 `GENI_CLK_SEL = 0`；写 `GENI_SER_M_CLK_CFG = (32 << 4) | 1`；等待 `GCC_QUP2_S7_CBCR` 的 bit31 清零。
5. 用触摸驱动的 `geni_spi_init` 序列初始化 SE15：清中断、关 DMA、FIFO 模式、mode 0、8 bit、MSB first、CS0、`SPI_WORD_LEN = 4`、TX／RX packing 与 watermark 与触摸驱动一致。

空闲功耗处理：每次发送前置位 wrapper 投票与 s7 分支，发送完成后清除 bit11 与 s7 分支并等待 bit31 置位。不要关闭 wrapper 2 的 core／s_ahb／m_ahb，这三个时钟与 SE14 蓝牙 UART 共用。

### 4.3 `ir-spi` 帧编码

Linux `drivers/media/rc/ir-spi.c` 的契约已经核对：

- 默认载波 38 kHz，`IR_SPI_BITS_PER_PULSE = 16`。
- 每个脉冲或间隔先换算成载波周期数：`periods = round(duration_us * carrier_hz / 1000000)`。
- 脉冲周期写 `pulse`，间隔周期写 `space`；默认 50% 占空比时 `pulse = GENMASK(7, 0) = 0x00ff`，`space = 0x0000`。
- 传输缓冲是 `u16` 数组，按小端字节序写入 SPI FIFO；每 16 个 SPI 位对应一个载波周期。
- SPI 传输时钟为 `carrier_hz * 16`；38 kHz 对应 608 kHz。K90 的 GENI 分频器按整数向上取整，19.2 MHz ÷ 32 = 600 kHz，实际载波为 37.5 kHz；因此首版把 `carrier_hz` 设为 37500，避免 38 kHz 请求带来的 1.3% 包络拉长。

内核编码规则：

- 用户态传入 `uint16_t durations_us[]`，最长 512 项，总载波周期不超过 16384（约 32 KiB 字节流）；`count` 为 0 或超过 512 返回 `EINVAL`。
- 奇数项为脉冲，偶数项为间隔；首项必须是脉冲。
- 每项周期数至少为 1；超过 65535 的单项直接返回 `EINVAL`。
- 默认 `carrier_hz = 37500`、`duty_percent = 50`；首版不支持 `led-active-low`，因为 K90 DTS 没有该属性。协议编码器仍按 38 kHz 标准生成包络时长；37.5 kHz 与 38 kHz 标称值偏差 1.3%，首轮用已知接收头验证兼容性，不兼容时再评估 608 kHz 分数分频或换接收头。
- 首版只接受 `carrier_hz == 37500` 或 0；其他值返回 `EINVAL`，避免用户按 38 kHz 编码却被 600 kHz SPI 拉长。
- 生成 `uint8_t tx[]`：每个周期追加 `pulse` 或 `space` 的低字节、高字节；用 `geni_transfer(tx, rx_dummy, periods * 2)` 发送，RX 数据丢弃。
- 现有 `geni_transfer` 的 deadline 固定 200 ms，32 KiB 满帧在 600 kHz 下需要约 437 ms；IR 路径复用同一 FIFO 循环，把 deadline 改为 `max(200 ms, length × 8 / 600 kHz + 50 ms)`，上限 1 s，避免满帧被提前取消。
- 发送完成后清 `GENI_M_IRQ_CLEAR` 与 s7 时钟，返回实际发送的周期数。

### 4.4 设备节点与 ioctl

```c
#define ANNIBALE_IR_ABI_VERSION  1u
#define ANNIBALE_IR_MAX_EDGES    512u
#define ANNIBALE_IR_MAX_PERIODS  16384u

struct annibale_ir_frame {
	uint32_t version;        /* 1 */
	uint32_t carrier_hz;     /* 0 表示默认 37500 */
	uint32_t duty_percent;   /* 0 表示默认 50，范围 1..99 */
	uint32_t count;          /* durations_us 的有效项数 */
	uint16_t durations_us[ANNIBALE_IR_MAX_EDGES];
};

struct annibale_ir_status {
	uint32_t abi_version;
	uint32_t frames;
	uint32_t periods;
	uint32_t last_us;
	uint32_t errors;
	int32_t  last_error;
};

#define ANNIBALE_IR_IOC_SEND        _IOW('i', 1, struct annibale_ir_frame)
#define ANNIBALE_IR_IOC_GET_STATUS  _IOR('i', 2, struct annibale_ir_status)
```

`/dev/annibale-ir` 权限为 `0666`，任何本机进程都能发送；驱动做 50 ms 的最小帧间隔限制，忙时返回 `EAGAIN`。`kern.annibale.ir_status` 输出 `frames=… periods=… last_us=… errors=… last_error=…`，不记录按键码或协议名。

### 4.5 用户态工具与协议编码

新增 `hackios-xnu-userland/userland/src/services/irtool.c`（约 280 行），安装为 `/annibale/bin/irtool`。命令：

```text
irtool send nec:0x20DF10EF
irtool send sony:0x1A00
irtool send rc5:0x0C
irtool send rc6:0x0C
irtool send samsung:0xE0E040BF
irtool send raw:9000,4500,560,560,560,1690,...
irtool status
```

首版协议编码器覆盖 NEC（含扩展地址与重复帧）、Sony SIRC 12／15／20 位、RC5、RC6 Mode 0、Samsung 32 位与原始时序。编码器只生成 `durations_us[]`，不直接写寄存器。所有协议按 38 kHz 标准生成包络时长；K90 实际载波为 37.5 kHz（19.2 MHz ÷ 32 ÷ 16），占空比 50%。

### 4.6 红外验收

| 层级 | 动作 | 通过标准 |
|---|---|---|
| 宿主 | `test-annibale-ir.py` 覆盖 NEC／Sony／RC5／RC6 编码、周期取整、50% 占空比、最大帧与错误输入 | 全部单测成功；NEC 帧总时长与标准值误差小于 1% |
| 真机波形 | `irtool send nec:0x20DF10EF`，用手机相机观察红外 LED，或用逻辑分析仪抓 GPIO29 | 相机可见闪烁；GPIO29 上出现 9 ms 脉冲、4.5 ms 间隔与 560／1690 µs 编码；SPI 状态无错误 |
| 真机接收 | 用已知 NEC 红外接收头或另一台手机接收 | 收到正确的地址与命令码；重复帧可识别 |
| 回归 | 发送红外的同时使用触摸、蓝牙与 Wi-Fi | 触摸无丢点，蓝牙无 CTS 卡死，Wi-Fi 无断链；SE15 与 SE2／SE14 互不影响 |
| 功耗 | 连续发送 100 帧后静置 10 秒 | `kern.annibale.ir_status` 无残留忙状态；s7 分支 bit31 为 1；整机电流回到发送前水平 |

## 5. NFC 详细设计

### 5.1 方案选择

推荐先做独立 NCI 守护进程。它不依赖 `nfcd`，不修改系统二进制，能覆盖标签读取、NDEF 解析与写入。原版 CoreNFC 集成作为第二阶段，通过 `NFDriver*` 兼容库实现；苹果 SPMI 仿真不排期。

| 阶段 | 交付物 | 能力 | 依赖 |
|---|---|---|---|
| N1 | 内核 `/dev/annibale-nfc` + `annibale-nfcd` + `nfctool` | NCI 传输与 `CORE_RESET`／`CORE_INIT`；固件就绪后读取标签 UID、NFC-A／B／F／V 轮询与 NDEF | I2C、VEN／CLKREQ／IRQ、NCI 固件 |
| N2 | NDEF 写入与 TrollStore 应用 | 写入文本／URI 记录，显示标签类型与容量 | N1 |
| N3 | `libannibale-nfcdriver.dylib` 注入 `nfcd` | 原版 CoreNFC 标签读取 | N1、115 个 `NFDriver*` 兼容函数 |

### 5.2 内核 NCI 传输驱动

新增 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_nfc.c`（约 400 行）与 `annibale_nfc_private.h`（约 180 行），ABI 头为 `xnu/files/bsd/sys/annibale_nfc.h`。

引脚与总线：

| 项目 | 值 |
|---|---|
| I2C 基址 | `0x00a80000`，1 MHz |
| SDA／SCL | GPIO32／GPIO33，function `qup1_se0_l0/l1`，外部上拉 |
| 从地址 | `0x28`（7 位） |
| VEN | GPIO34，输出，低有效复位、高有效使能（按厂商驱动时序） |
| CLKREQ | GPIO35，输出，高有效 |
| IRQ | GPIO75，输入，下拉，当前按高有效处理 |

首版用软件 I2C（开漏位翻转）跑 100 kHz，复用 `annibale_audio_amp.c` 的 `annibale_i2c_xfer` 写法；NCI 帧最大 258 字节，100 kHz 下一帧约 25 ms，足够标签读写。若后续吞吐不足，再实现 GENI I2C（SE0 的 GENI 固件协议号为 3）。

设备节点 `/dev/annibale-nfc`：

```c
#define ANNIBALE_NFC_ABI_VERSION  1u
#define ANNIBALE_NFC_MAX_PACKET   258u

struct annibale_nfc_info {
	uint32_t abi_version;
	uint32_t chip_model;     /* 0 未知、1 SN100、2 SN220 */
	uint32_t fw_version;
	uint32_t irq_count;
	int32_t  last_error;
};

#define ANNIBALE_NFC_IOC_RESET       _IO('n', 1)
#define ANNIBALE_NFC_IOC_GET_INFO    _IOR('n', 2, struct annibale_nfc_info)
#define ANNIBALE_NFC_IOC_SET_TIMEOUT _IOW('n', 3, uint32_t)
```

- `write(fd, packet, len)`：`packet` 为完整的 NCI 包，前 2 字节为小端长度，`len == 2 + payload_len`，最大 258 字节；驱动校验后一次 I2C 写发出。
- `read(fd, packet, len)`：可中断地阻塞等待 IRQ，超时由 ioctl 设置；读到 2 字节长度后按长度读 payload，返回 2 字节长度头加 payload；进程收到信号时返回 `EINTR`。
- `poll()`／`select()`：IRQ 到达或超时后可读。
- `ioctl(ANNIBALE_NFC_IOC_RESET)`：CLKREQ 高、VEN 低 10 ms、VEN 高、等待 10 ms，再等待 IRQ；超时返回 `ETIMEDOUT`。
- `ioctl(ANNIBALE_NFC_IOC_GET_INFO)`：返回 `struct annibale_nfc_info`。
- `ioctl(ANNIBALE_NFC_IOC_SET_TIMEOUT)`：设置读超时，默认 500 ms。

驱动不解析 NCI，不加载固件，不做 RF 配置；这些全部放在用户态，便于替换固件与协议版本。

### 5.3 用户态 NCI 守护进程

新增 `hackios-xnu-userland/userland/src/services/annibale_nfcd.c`（约 600 行），安装为 `/annibale/bin/annibale-nfcd`，以 `root` 运行，日志写 `/private/var/log/annibale-nfc.log`。

启动流程：

1. 打开 `/dev/annibale-nfc`，执行 `NFC_IOC_RESET`。
2. 发送 `CORE_RESET_CMD`（`20 00`），等待 `CORE_RESET_RSP` 与 `CORE_RESET_NTF`，读取芯片型号与厂商信息。
3. 发送 `CORE_INIT_CMD`（`20 01`），解析支持的 RF 接口与最大帧长。
4. 若芯片处于下载模式或 `CORE_RESET_NTF` 报告固件不完整，读取 `/private/var/annibale/nfc/` 下的固件文件并按 NXP 厂商命令下载；首版允许跳过下载，直接尝试 ROM 固件。
5. 配置 `RF_DISCOVER_MAP`、`RF_DISCOVER`（NFC-A／B／F／V 轮询）与 `RF_COMMUNICATION` 参数。
6. 启动轮询循环；检测到标签后读取 UID、协议与 NDEF，写入 `/private/var/db/annibale-nfc/last-tag.json`（脱敏，不含用户数据）并通知 socket 客户端。

NCI 常用命令与顺序：

下表代码列是 NCI 命令头；参数按 NCI 规范补齐，长度头按实际 payload 计算。例如 `CORE_RESET_CMD` 的完整写入是 `02 00 20 00`，`CORE_INIT_CMD` 首版写入 `03 00 20 01 00`。

| 命令 | 代码 | 说明 |
|---|---|---|
| `CORE_RESET_CMD` | `20 00` | 复位 NCI，读取 `CORE_RESET_NTF` 的芯片与固件信息 |
| `CORE_INIT_CMD` | `20 01` | 初始化，读取支持的 RF 接口、最大逻辑连接数与帧长 |
| `RF_DISCOVER_MAP_CMD` | `21 00` | 把 NFC-A／B／F／V 映射到 RF 接口 |
| `RF_DISCOVER_CMD` | `21 03` | 启动轮询与监听 |
| `RF_INTF_ACTIVATED_NTF` | `61 05` | 标签激活通知，含 RF 技术、UID 与参数 |
| `RF_DEACTIVATE_CMD` | `21 06` | 释放标签 |

具体 NCI 2.0 扩展命令与厂商命令在编码前用原厂 `libNFC_HAL.dylib` 与 NCI 规范逐条核对，不在本文硬编码未验证的 opcode。

NDEF 解析首版覆盖 NFC Forum Type 2（NTAG／Mifare Ultralight）与 Type 4（ISO-DEP）两种最常见标签；Type 1／3／5 在 N2 补充。写入只支持 Type 2 的 NDEF 消息，写入前读取容量与锁位，失败返回具体 NCI／NDEF 错误。

### 5.4 固件与器件识别

K90 的 NFC 固件文件名没有写进 DTS。编码前从用户自己的 K90 Android 分区提取，只读步骤：

1. 在 Android 侧用 root 读取 `/vendor/firmware/` 下与 `nfc`／`sn100`／`sn220` 相关的文件，记录文件名、大小与 SHA-256。
2. 同时读取 `/vendor/etc/libnfc-nxp.conf`（或厂商实际使用的 `libnfc-*.conf`），确认 HAL 使用的固件路径、NCI 配置与 RF 参数。
3. 把文件放到 K90 的 `/private/var/annibale/nfc/`，不提交到仓库；构建与发布流程只携带脚本与哈希，固件由用户从自己的设备导入。
4. 若 `/vendor/firmware` 没有固件，说明固件在 `super` 分区的 vendor 子分区或 HAL 内置；用 `lpunpack` 从用户自己的 `super` 镜像提取，仍然不提交。

器件型号通过 `CORE_RESET_NTF` 的厂商信息与 `libnfc-nxp.conf` 交叉确认；只有确认 SN100 或 SN220 后才选择对应的下载命令与 RF 配置。

只读提取命令示例（在用户自己的 Android 环境执行）：

```text
adb shell su -c 'ls -l /vendor/firmware'
adb pull /vendor/etc/libnfc-nxp.conf
adb pull /vendor/firmware/<nfc-firmware-file>
```

若设备没有可直接读取的 vendor 分区，使用用户自己持有的 `super` 镜像：

```text
lpunpack --partition=vendor super.img vendor/
find vendor -maxdepth 3 -iname '*nfc*' -o -iname 'sn100*' -o -iname 'sn220*'
```

固件下载命令集从原厂 `libnfc-nxp` HAL 或厂商内核驱动提取；在拿到完整命令序列前，N1 只验证 ROM 模式下的 `CORE_RESET`／`CORE_INIT` 与轮询，不承诺标签读写。

### 5.5 用户态工具与 TrollStore 应用

`annibale-nfcd` 监听 `/private/var/run/annibale-nfcd.sock`，由 root 创建后 `chown root:mobile`、`chmod 0660`；TrollStore 应用以 `mobile` 身份连接，`nfctool` 以 root 运行时也能连接。协议为一行 JSON，请求字段 `cmd`，响应字段 `ok`、`tag`、`ndef`、`error`。

`nfctool`（`hackios-xnu-userland/userland/src/services/nfctool.c`，约 220 行）安装为 `/annibale/bin/nfctool`，通过该 Unix socket 连接 `annibale-nfcd`：

```text
nfctool status
nfctool poll --timeout 10
nfctool read --ndef
nfctool write --text "hello"
nfctool write --uri "https://example.com"
```

TrollStore 应用 `AnnibaleNFC.app` 使用同一 socket，显示标签类型、UID、NDEF 记录与写入结果。应用只面向本机，不请求网络权限；所有标签内容留在设备本地。

### 5.6 `NFDriver*` 兼容层（N3）

若需要原版 CoreNFC，新增 `libannibale-nfcdriver.dylib`，导出与 `libPN548_API.dylib` 同名的 `NFDriver*` 函数，内部转发到 `/dev/annibale-nfc`。首版只实现：

- `NFDriverOpen`、`NFDriverClose`、`NFDriverLoadStack`、`NFDriverSetCallback`。
- `NFDriverSetConfiguration`、`NFDriverSetPollingConfig`、`NFDriverRestartDiscovery`。
- `NFDriverRemoteDevConnect`、`NFDriverRemoteDevDisconnect`、`NFDriverRemoteDevSend`、`NFDriverRemoteDevReceive`、`NFDriverRemoteDevCheckNdef`、`NFDriverRemoteDevReadNdef`、`NFDriverRemoteDevWriteNdef`。
- `NFDriverGetControllerInfo`。

安全元件、Express、固件更新与电源管理函数返回 `kNotSupported`。注入方式优先用 `com.apple.nfcd.plist` 的 `EnvironmentVariables` 加 `DYLD_INSERT_LIBRARIES`；不替换系统卷上的 `libPN548_API.dylib`。开始 N3 前必须先完成 N1 的 NCI 稳定性与 N2 的 NDEF 读写，且确认原版 `nfcd` 在没有苹果 SE 时不会提前退出。

### 5.7 NFC 验收

| 层级 | 动作 | 通过标准 |
|---|---|---|
| 宿主 | `test-annibale-nfc.py` 覆盖 NCI 长度头、包边界、超时、IRQ 模拟与 NDEF T2T／T4T 解析 | 全部单测成功；非法长度与截断包被拒绝 |
| 真机 N1 | 放一张已知 NTAG213 与一张 ISO-DEP 卡，运行 `nfctool poll` 与 `nfctool read --ndef` | 读到正确 UID、协议与 NDEF；连续 50 次轮询无丢包；`annibale-nfcd` 单进程存活 |
| 真机 N2 | `nfctool write --text` 后换一台手机读取 | 写入内容可读、容量与锁位正确；失败时返回具体错误 |
| 回归 | NFC 轮询时使用 Wi-Fi、蓝牙、触摸与相机 | 无 Wi-Fi 断链、蓝牙 CTS 卡死、触摸丢点或相机停流 |
| 边界 | 启动原版 `nfcd`（先加入 `ALLOW`） | 记录 `stockholm-spmi` 查找失败日志；不修改系统二进制；确认 CoreNFC 仍不可用 |

## 6. USB Type-C SBU 开关与 USB-C 音频

FSA4480 位于 I2C SE3（`0xa8c000`，SDA GPIO44、SCL GPIO45，地址 `0x42`），用于 SBU1／SBU2 与模拟音频切换。`wcd939x_i2c@e` 为 `disabled`，声卡 `qcom,msm-mbhc-usbc-audio-supported = <0>`，当前 USB-C 模拟音频没有启用。USB 数据角色、DWC3 归属与 PD 不在本节范围，按[原生 USB 设备模式技术设计](2026-12-20-native-usb-design.md)执行。

原生 USB 设计记录 `qcom,wcd_usbss = <&wcd939x>`，而该节点在合并 DTS 中为 `disabled`；实际活动的 SBU 开关是 FSA4480。开始原生 USB 接入前需把这一差异列入前置检查，避免按未启用的 WCD939x 路径配置。

若后续要做 USB-C 有线耳机，最小步骤：

1. 只读确认 FSA4480 的芯片 ID 与当前开关状态，记录在 `kern.annibale.usbmux`。
2. 按 FSA4480 寄存器表实现 SBU 切换与检测；不碰 USB 数据角色与 PD，PD 仍由 PMIC／充电器负责。
3. 在 `annibale_audio.c` 与 `audio_plugin.c` 中启用 USB-C 音频路由，声卡 DTS／合成参数把 `qcom,msm-mbhc-usbc-audio-supported` 改为 1。
4. 用 USB-C 耳机验证左右声道、麦克风、线控与拔出恢复；回归 3.5 mm／蓝牙／扬声器。

该功能与 NFC／红外无依赖，优先级低于前两项。没有明确需求时不排期。

## 7. 充电泵与无线充电

充电泵与电量计已由[有线充电、快充与电池管理详细设计](2026-12-20-charging-design.md)覆盖。本文只记录它们在 §2 的硬件清单，不重复寄存器表、安全矩阵与分阶段实现。

### 7.1 SC8585 与 BQ27Z561

- 总线：I2C SE5 `0xa94000`，SDA GPIO52、SCL GPIO53；SC8585 `0x6e`，`CP_INT` GPIO68，`CP_NLPM` GPIO110；BQ27Z561 `0x55`。
- 现有 `annibale_battery.c` 已用 bit-bang I2C 读 BQ27Z561；SC8585 尚未 probe。快充、OVP／OCP、JEITA、连接器防烧与验收矩阵按[充电设计](2026-12-20-charging-design.md)执行。
- 本文不新增 `annibale_charger_probe.c`，避免与既有设计产生两套驱动。

### 7.2 无线充电

- 总线：I2C SE6 `0xa98000`，HL7603 `0x77`，SDA GPIO56、SCL GPIO57，`vout_threshold = 0xd7a`（3450 mV）；根节点有 SC96281／NU1652 两套 FOD 参数。
- 现有证据判定本机没有可用的无线充电链路：`mca_platform_wireless`、`mca_strategy_quick_wireless_class`、`mca_strategy_basic_wireless_class`、`mca_strategy_wireless_revchg_class` 全部 `disabled`，`support-wls=0`，`support_wireless=0`。`HL7603` 节点与 FOD 表只保留为硬件记录。
- 在用户确认存在无线充电硬件变体前，不实现无线充电驱动，也不把共享 FOD 表当作能力证明。

### 7.3 安全边界

- SC8585 的写入按[充电设计](2026-12-20-charging-design.md)的安全矩阵执行；未通过电池、温控与充电器协商验收前，发布载荷不启用写入。
- 无线充电不排期；若后续确认硬件变体，先做只读 ID／遥测，再单独评审 FOD 与温控。

## 8. 音频功放与其他设备

`annibale_audio_amp.c` 已在 hub I2C0 上探测 TFA9865／TFA9866，并保留 SIA9197x 的地址与探测路径。当前音频待办中的 `M3`、`M21` 属于听感与音量路径，器件探测已覆盖。首轮只读核对：

1. 读 `0x36`／`0x34` 的 TFA `REV` 与 `0x6c`／`0x6e` 的 SIA ID，确认实际装配的是哪一组。
2. 对照 `damp:` 启动日志，确认上下扬声器、复位 GPIO108／107、IRQ GPIO66／84 与切换 GPIO67 的角色。
3. 若实际装配 SIA9197x，按现有 `AMP_TYPE_SIA9197X` 路径补寄存器初始化；若是 TFA，保持现状。

摄像头、触摸、调试 UART、Wi-Fi／蓝牙已在各自专题中实现或跟踪，本文不重复。

## 9. 分阶段实现、文件布局与测试

### 9.1 阶段与文件

| 阶段 | 交付物 | 文件 | 预估行数 |
|---|---|---|---|
| IR-1 | 内核红外驱动与 ABI | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ir.c`、`annibale_ir_private.h`、`xnu/files/bsd/sys/annibale_ir.h` | 350 + 220 + 80 |
| IR-2 | 用户态协议工具 | `hackios-xnu-userland/userland/src/services/irtool.c` | 280 |
| IR-3 | 宿主编码测试 | `hackios-xnu-kernel/tools/tests/test-annibale-ir.py` | 180 |
| NFC-1 | 内核 NCI 传输 | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_nfc.c`、`annibale_nfc_private.h`、`xnu/files/bsd/sys/annibale_nfc.h` | 400 + 180 + 90 |
| NFC-2 | NCI 守护进程与工具 | `hackios-xnu-userland/userland/src/services/annibale_nfcd.c`、`nfctool.c` | 600 + 220 |
| NFC-3 | 宿主协议测试 | `hackios-xnu-kernel/tools/tests/test-annibale-nfc.py`、`hackios-xnu-userland/tools/tests/test-nci-ndef.py` | 220 + 180 |
| NFC-4 | TrollStore 应用 | `hackios-xnu-userland/userland/src/apps/AnnibaleNFC/`（SwiftUI 或 UIKit） | 400 |
| USB-1 | FSA4480 只读探针（可选） | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_usbmux.c` | 180 |

所有新文件遵守单文件 1200 行上限；上述拆分均不超过 600 行。内核文件加入 `xnu/files/bsd/conf/files` 与对应构建配置，用户态文件加入 `userland/build.sh` 与镜像清单。NFC-4 是独立 Xcode／Swift 工程，不加入 C 服务的 `build.sh`；构建 `.app` 后用 TrollStore 安装。

### 9.2 测试矩阵

| 测试 | 环境 | 判据 |
|---|---|---|
| IR 编码 | macOS 宿主 | NEC／Sony／RC5／RC6 时长与标准值误差小于 1%；周期取整与最大帧边界正确 |
| IR 真机 | K90 | 相机可见闪烁；逻辑分析仪或接收头解码正确；触摸／蓝牙／Wi-Fi 无回归；空闲电流回到基线 |
| NFC 传输 | macOS 宿主 + K90 | NCI 长度头、包边界、超时、IRQ 模拟通过；固件就绪后 NTAG213 与 ISO-DEP 卡读取成功 |
| NFC NDEF | K90 | 文本／URI 写入后可被另一台手机读取；容量与锁位检查正确 |
| NFC 边界 | K90 | 原版 `nfcd` 启动只记录 `stockholm-spmi` 缺失；CoreNFC 仍不可用；系统卷不变 |
| 充电 | K90 | SC8585／BQ27Z561 按[充电设计](2026-12-20-charging-design.md)执行；HL7603 仅记录节点，不排期 |
| USB-C 音频 | K90（可选） | 仅在有明确需求时启用；耳机左右声道、麦克风、线控与拔出恢复通过 |

### 9.3 上机顺序与安全约束

1. 先做 IR，单变量验证 SPI 与引脚；不碰 NFC 与充电。
2. IR 稳定后再做 NFC N1：先验证传输与 `CORE_RESET`／`CORE_INIT`，固件就绪后再只读标签，不发写入命令。
3. NFC N2 写入只在测试标签上执行，不使用用户的交通卡或银行卡。
4. 充电回归按[充电设计](2026-12-20-charging-design.md)执行；无线充电不排期；任何充电写入都需要用户明确授权，并在测试卷与受控温度下执行。
5. 每轮结束按[无人值守收尾](../analysis/2026-10-28-unattended-teardown.md)与[真机调试手册](device-test-playbook.md)执行，设备留在 iOS 桌面或按需退回 loader。

## 10. 风险与待核契约

| 风险项 | 影响 | 编码前／首轮核查 | 兜底 |
|---|---|---|---|
| SE15 RCG 写入被 bootloader 的 DFS 预设覆盖 | SPI 时钟偏离 600 kHz，载波偏移 | 上机前读回 `GCC_QUP2_S7_RCG` 的 DFSR、CFG、M、N；必要时先清 DFS 再写 CFG | 改用 DFS 预设中最接近 608 kHz 的一档，按实际频率换算周期 |
| GENI SPI 位序与小端字节流不一致 | 50% 占空比以外波形失真 | 首版固定 50%（`0x00ff`／`0x0000`），两种位序结果相同；若扩展占空比，用逻辑分析仪确认 | 只支持 50% 占空比 |
| 红外 LED 驱动极性未知 | MOSI 波形反相，接收头收不到有效包络 | 用相机或逻辑分析仪确认 MOSI 高电平时 LED 是否点亮；核对原厂 `ir-spi` 节点是否省略 `led-active-low` | 驱动增加极性参数或在 DTS 补 `led-active-low`；首版按高有效 |
| 红外 LED 供电轨未确认 | 发送成功但无红外输出 | 读 DTS／原厂驱动确认供电；用相机观察 LED | 增加 GPIO／regulator 控制，按实际硬件补 |
| NFC 芯片型号与固件未知 | NCI 初始化停在下载模式 | 从用户自己的 Android `/vendor` 提取 `libnfc-nxp.conf` 与固件，记录哈希与型号 | 先跑 ROM 模式；无固件时只做 NCI 探测，不承诺标签读写 |
| NFC VEN／CLKREQ 时序与厂商驱动不一致 | 芯片不进入 NCI 模式，`CORE_RESET` 无响应 | 首轮用示波器抓 VEN、CLKREQ、IRQ；对照原厂 `nfc-nxp` 驱动 | 驱动提供可配置的 VEN／CLKREQ 延时与极性 |
| NFC IRQ 极性／电平与假设不符 | 读超时或丢中断 | 用示波器观察 GPIO75 在复位与轮询时的电平；对照原厂驱动 | 驱动支持高／低有效与边沿／电平可配置 |
| `nfcd` 依赖苹果 SE 与 Stockholm | 原版 CoreNFC 无法直接工作 | 启动 `nfcd` 记录 `stockholm-spmi` 缺失；不修改系统二进制 | 保持独立守护进程；CoreNFC 集成单独立项 |
| SC8585 写入风险 | 电池过充、过热、损坏 | 按[充电设计](2026-12-20-charging-design.md)完成电池、温控与充电器协商矩阵 | 默认不启用写入，保留 PMIC 原生路径 |
| 无线充电能力 | 现有 MCA 策略全部 disabled，节点不能证明能力 | 复核 `mca_platform_wireless`、`support-wls`、`support_wireless` | 不排期；确认硬件变体后再评审 |
| FSA4480 与声卡能力不一致 | 插入 USB-C 耳机无声音或路由错误 | 读 FSA4480 ID 与声卡 `usbc-audio-supported`；确认 WCD939x 为 disabled | 不启用 USB-C 音频，维持现有 3.5 mm／蓝牙／扬声器 |

## 11. 参考

- [K90 硬件资源图谱](../analysis/annibale-hw-map.md)：§8 总线与器件、§11 PMIC／GPIO。
- [K90 有线充电、快充与电池管理详细设计（2026-12-20）](2026-12-20-charging-design.md)：SC8585、BQ27Z561、MCA 快充、热限流与安全矩阵的详细实现。
- [K90 原生 USB 设备模式技术设计（2026-12-20）](2026-12-20-native-usb-design.md)：DWC3 归属、`lockdownd` 与 USB-C 数据角色；本文的 FSA4480 只涉及 SBU／模拟音频。
- [MiCode K90 官方内核源码调研（2026-10-24）](../analysis/2026-10-25-micode-annibale-reference.md)：`sm8750-ir-sensor-common.dtsi`、`annibale-nfc-pinctrl.dtsi` 与 `annibale-charger-common.dtsi` 的未读范围。
- [音频与音量调研](../analysis/2026-11-02-audio-and-volume.md)：TFA／SIA 双供应商与 `hub_i2c0` 引脚。
- [外设与电源待办](../backlog/platform.md)：`P8` 的充电验收条件；[多媒体待办](../backlog/multimedia.md)：`M3`／`M21` 的音频验收条件。
- [真机调试手册](device-test-playbook.md)与[无人值守收尾](../analysis/2026-10-28-unattended-teardown.md)：上机与退回 loader 的约束。
