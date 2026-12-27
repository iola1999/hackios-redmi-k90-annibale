# Wave 3 专题分析：P25 热插拔轮询、S8 D0／R0 只读硬件契约与 #31 Type-C 耳机路径（2026-12-26）

适用于 REDMI K90（`annibale`、SM8750）、XNU 12377 与 iOS 26.6.2（23G90、V57AP）。本文汇总三项 USB 与 Type-C 后续能力的宿主实现契约、只读实测边界与后续真机接入条件，不修改 Wave 2 冻结文件。

## 1. 结论与状态

| 专题 | 宿主交付 | 真机前置条件 |
|---|---|---|
| P25 `xnuloader` 首次插线热插拔 | `loader_06d_usb_hotplug.inc` + `test-loader-usb-hotplug.py`（ASan/UBSan + AArch64 freestanding 编译通过） | Wave 2 合入后接入 `loader_06_usb_entry.inc`／`loader_03_ufs_block_watch.inc`，先在无 XNU 独立固件诊断中核对 `SignalEvent` 中断状态与耗时 |
| S8 原生 USB 设备模式（D0／R1／D1／D2-Full／D3） | `AnnibaleUsbDwc3Hw.h` + `AnnibaleUsbXdciVtable.h` + `AnnibaleUsbDwc3Platform.h` + `AnnibaleUsbSmmuNub.h` + `AnnibaleUsbUcsi.h` + `AnnibaleUsbTakeover.h` + `AnnibaleUsbNub.inc` + `AnnibaleUsbRuntime.inc` + `AnnibaleUsbInit.cpp` + `s8-usb-d2-verify.py` + Wave 22 D3 持久化交接与 `loader_return`/`battery`/`input`/`rest` 静默隔离 | Wave 15～21 已在 K90 真机端到端通过 D0（`c63f0c02`）、R1（`b5a209f3`，`s8-usb-stop-report.py` `rc=0`）、D1（`6ff465d1`，`480 Mbps`、`ProductID=0x12a8`）与 D2-Full（`bd24e0ef`，`s8-usb-d2-verify.py` `rc=0`：`Pair`、`TLSv1.2`、`AFC` 元数据、`DiagnosticsRelay` `4096 B` ZLP TX / `65537 B` 批量 TX / `202,102 B` `IOService` 批量 RX、`Unpair` 与自动回落 `xnuloader idle`）；Wave 22 完成 D3 安全持久化可选启用实现与宿主测试，继续保持默认 `annibale_usb=0`，待真机完成 D3 稳定性与功耗回归 |
| GH `#31` Type-C 有线耳机与外放无声审计（`fsa4480@42` + OTG 保护 + UAC 路线） | `annibale_usbc_switch.h` + `annibale_usbc_diag.h` + `annibale_usbc_switch_sysctl.inc` + OTG 5 V 升压保护（`annibale_charger_mca.inc`／`annibale_battery.c`）+ 3 套宿主测试 + 23G90 `AppleUSBAudio` 依赖闭合实测 | Wave 3/4 K90 实测已确认 `usbc_state` 为 `otg src=0 ucsi rx=0`、`usbc_switch_probe` 为 `err=4 probed=0 sda_cfg=0x00002007 scl_cfg=0x00002007`（`0x42` NACK、零写入、引脚保持完好）；按 `nonstandard-peripherals-design.md §8.1` 停止任何 `0x42` 模拟切换写入，后续待实体耳机与 Android B 槽只读确认 `0x42` 是否实装，数字耳机依赖 S8 之后的 USB Host（xHCI）与音频类传输 |

## 2. P25 `UsbConfigDxe` 首次插线轮询

背景与固件反汇编基线见[开机后插线无法连接分析](2026-12-11-usb-hotplug-after-boot.md)及[电源、系统休眠与 USB 热插拔设计 §7](../plan/2026-12-21-power-sleep-usb-design.md#7-p25-首次插线与-loader-恢复)。独立实现模块位于 `hackios-xnu-kernel/xnuloader/loader_06d_usb_hotplug.inc`（`HP-BEGIN..HP-END`），对应宿主测试为 `hackios-xnu-kernel/tools/tests/test-loader-usb-hotplug.py`。

### 2.1 分派优先级与固件校验

1. **首选 Mu 受限接口（`ANNIBALE_USB_HOTPLUG_POLL_GUID`）**：由 Mu 侧管理 `UsbConfigDxe` 事件寿命与代次，只暴露 `poll_port_once(controller, expected_gen, budget_us, &result)`，不向 loader 暴露原始事件或回调函数指针。返回 `EFI_NOT_READY` 时保持 `ARMED` 等待下一拍，返回 `EFI_UNSUPPORTED`、错误状态或代次不一致时永久停用。
2. **诊断回退（`QCOM_USB_CONFIG_PROTOCOL_GUID`）**：校验接口版本 `0x20001`、`+0x30` 函数指针减 `0x159c` 所得候选镜像基址 4 KiB 对齐、接口相对偏移为 `+0x14408` 或 `+0x142e0`、PE/COFF 头（`MZ`、`PE\0\0`、`Machine=0xAA64`、`PE32+`、`SizeOfImage` 覆盖 `+0x147c0` 与接口）。每次分派前现读 `+0x147c0` 事件槽（不跨拍缓存），核对 Mu AArch64 `IEVENT` 签名 `"evnt"`、类型 `0x80000200`、`SignalCount==0`、`NotifyTpl==8`、`NotifyFunction==base+0x4740`、`NotifyContext==NULL`。

### 2.2 状态机、中断不变式与 Wave 3 接入点

- 五态状态机：`DISABLED`、`ARMED`、`DISPATCHING`（拒重入）、`AWAIT_DEVICE`、`CONNECTED_ONCE`。首次收到 `Connected` 后永久锁存 `CONNECTED_ONCE` 至冷启动，不重复调用 `usb_start()`。
- 硬门控条件：要求 `annibale` 平台、`USB != NULL`、`!usb_handed_off`（与 S8 K0 单向交接互斥）、`!usb_resting`、`!kernel_resources_held`、`!firmware_fault`、端点未隔离且无在途传输或近期活跃、剩余预算 `>= 50 ms`、距上次结束满 `100 ms`（`CNTFRQ_EL0` 换算）。
- 中断不变式：分派前后采样 `DAIF` 与 `ICC_IGRPEN1_EL1`。若固件回调在要求屏蔽中断期间放开中断，立即重新屏蔽并永久锁存 `USB_HP_ERR_IRQ_UNMASKED_BY_CALLBACK`。单次分派超过 `250 ms` 锁存 `USB_HP_ERR_DISPATCH_OVERRUN`。
- 充电头隔离：检测到 `CHARGER_ONLY`（DCP／浮空）或 `HOST_PARTNER` 后置 `charger_latched`，在观测到可靠 `DETACHED` 前禁止进入 `AWAIT_DEVICE`。
- Wave 3 接入（待 Wave 2 提交解冻后）：在 `loader_06_usb_entry.inc` 的 `usb_start()` 成功后调用 `usb_hp_init()`、在两处 `UsbDeviceStateConnected` 分支调用 `usb_hp_note_connected()`，并在 `loader_03_ufs_block_watch.inc` 的 `lc_watch_round()` 空闲点与 `usb_command_loop()` 最外层空闲等待各接入一处 `usb_hp_poll_once()`。

## 3. S8 Stage D0／R0／R1 只读硬件契约

`hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleUsbDwc3Hw.h` 集中定义 K90（`annibale.dts.gz`）的 DWC3、M31 eUSB2 PHY、PMIH010X eUSB2 中继器、Apps SMMU SID `0x40` 与 PMIC GLINK UCSI（owner `32779`）坐标，并提供零 MMIO 写入的只读解码与审计函数，由 `hackios-xnu-kernel/tools/tests/test-annibale-usb-dwc3.py` 在宿主 C11 与 C++17 下经 ASan／UBSan 验证。

### 3.1 K90 板级坐标与 DWC3 参数推导

| 子模块 | 物理基址与参数 | 只读核验项 |
|---|---|---|
| Wrapper 与 TCSR | `ssusb@a600000`（`0x0a600000 + 0x100000`），`tcsr_dyn_en_dis` `0x01fc6000`，QSCRATCH `+0xf8800`（`HS_PHY_CTRL` `+0x10` bit 20） | `tcsr_dyn == 0x0f`，读取 `UTMI_OTG_VBUS_VALID` 与 EUD（`0x088e2000`／`0x0c278000`） |
| DWC3 核心与中断 | 核心 `0x0a600000 + 0xd93c`，传给 `AppleUSBXDCI` 的 index 0 窗口为 `0x0a60c000 + 0x1000`，SPI 133（INTID 165，电平高） | `GSNPSID` 前缀为 `0x5533`／`0x3331`／`0x3332`，拒绝 `0`／`0xffffffff`；按 `GHWPARAMS0/6/7` 64 位计算 RX FIFO 字节数与 `rx_nump = min(16, (bytes - 40) / 1024)`，不足 40 字节或结果为 0 时拒绝 |
| M31 PHY 与中继器 | `hsphy@88e3000 + 0x29c`；PMIH010X SID 7 `0xfd00`（`qcom,param-override-seq` 12 对 Device 参数） | 只读表项匹配 `annibale.dts.gz:12492`，Stage D0／R0 不写 PHY 或 SPMI |
| R1 停机样本核验 | 1 份运行基线 + 2 份停机后样本 | 单调 `tick`、`GSNPSID` 不变、基线 `RUN_STOP=1 && DEVCTRLHLT=0`、两份停机样本 `RUN_STOP=0 && DEVCTRLHLT=1` 且全部活动事件环已屏蔽并稳定；输出 JSON 经 `tools/s8-usb-stop-report.py` 交叉校验通过 |

### 3.2 Apps SMMU SID `0x40` 只读审计与 UCSI 角色门控

- **SMMU 审计（`annibale_dwc3_smmu_audit_sid40`）**：按[原生 USB 设计 §6.3](../plan/2026-12-20-native-usb-design.md#63-恒等映射)只读扫描 `IDR0/1`、`SMR`、`S2CR`、`CBAR`、`CBA2R`。拒绝 `0xffffffff` 总线错误、宽掩码匹配与多重命中；即使 `SMR` 无效，只要 `S2CR` 为 `TYPE_TRANS` 即标为占用，同时排除摄像头保留 bank 与 LPASS 共享最高号 bank，返回首个可用槽位与干净 S1 bank。
- **UCSI GLINK 解码（`annibale_ucsi_glink_decode`／`annibale_ucsi_parse_connector_status`）**：按 owner `32779` 区分 `READ`（64 B）、`WRITE` 响应（16 B）与 `NOTIFY`（24 B），校验 `ret_code == 0` 与 `CCI` 数据长度。仅当 `connected && usb_partner && partner_type == 1 (DFP)` 时置 `allow_device_mode = true`；`UFP (2/4)`、纯充电、`DebugAccessory (5)` 与 `AudioAccessory (6)` 均禁止进入 Device 模式。

### 3.3 Stage D1 `AppleUSBXDCI` 280 槽运行期克隆虚表桥接

`hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleUsbXdciVtable.h` 解决原版注入类继承在链接期无外部符号的问题：在非 PAC 的 K90 XNU 中（`OSMetaClass.cpp:269` 直接按偏移读取虚表项），注册阶段直接从已由 `usb_inject.py` 重定位的 `usb_const_start + stamp->xdci_vtable_off`（相对 XDCI `__DATA_CONST` 偏移 `0x6f0`）校验并克隆全部 280 槽到静态 282 字表（零堆分配、零全局静态构造器）。

- **校验与覆写**：克隆前核对 7 个纯虚槽（`179, 267, 268, 269, 270, 277, 278`）等于 `__cxa_pure_virtual`、其余 273 槽非空且非纯虚；随后写入 15 处板级覆写、保存父类 `free`／`start`／`stop`／`defaultPowerState`／`controllerReset` 槽指针，并复查零纯虚残留。
- **验证**：`test-annibale-usb-xdci-vtable.py` 已针对真实 23G90 280 槽虚表与 6 项负向变异通过 C11／C++17 ASan／UBSan 测试，并在真实 XNU 12377 `-Weverything -Werror` 下零警告通过。

### 3.4 DWC3 核心引擎与 `AppleUSBXDCI` 15 槽平台胶水

- **`AnnibaleUsbDwc3Core.h`**：实现 16 字节 Synopsys DWC3 TRB 环（含尾端 `LINK_TRB` 回绕、HWO 发布屏障与短包回收）、`GEVNT0` 事件环消费（按实际消费字节回写 `GEVNTCOUNT0`、跨环回绕与溢出计数）、有界 `DEPCMD` 序列化，以及 EP0 二／三阶段控制传输状态机（`USBRST`、`CONNECTDONE`、`GET_DESCRIPTOR`、`SET_ADDRESS`、`SET_CONFIGURATION`、三阶段 OUT、`SETSTALL` 自动恢复与 `DISCONN`）。
- **`AnnibaleUsbDwc3Platform.h`**：实现设计文档 §5.3 单一所有者状态机（`FW_ACTIVE` 至 `RESET_REQUIRED`）、R1／D1 内核停机与 SMMU 切换序列，以及经由克隆虚表分派的全部 15 个 `AppleUSBXDCI` 平台覆写槽（`0, 1, 7, 14, 86, 87, 179, 227, 267, 268, 269, 270, 275, 277, 278`），确保 `+0x430/+0x438` 映射由基类 `free()` 单次释放、非授权角色禁止 `powerOn()`、非零周期带宽请求自动下电并锁存拒绝。
- **验证**：`test-annibale-usb-dwc3-core.py` 在 C11／C++17 ASan／UBSan 下模拟完整 USB 2.0 HS 枚举与真实 23G90 280 槽虚表分派，并在真实 XNU 12377 `-Weverything -Werror` 下零警告通过。

### 3.5 Wave 15～21 K90 真机端到端验收结果（D0／R1／D1／D2-Full）与 Wave 22 D3 实现

2026-12-27 至 2026-12-28 在 REDMI K90 真机连续完成 D0、R1、D1 与 D2-Full 端到端验证，内核默认仍保持 `annibale_usb=0`（默认保留 Fastboot）。

| 阶段 | 内核与模式 | 真机实测结果 | 根因修复与说明 |
|---|---|---|---|
| D0 只读巡检（Wave 15） | `c63f0c02`，普通载荷 + `annibale_usb=1` | `s8 stage=1`、`gsnpsid=0x33313130`、`tcsr=0xf`、`smmu=0/3/5`（`free_cb=5/77`）、`cls=1`，Fastboot 与桌面无回归 | 首轮 D1 探针定位到 SM8750 ADSP（`ver=0x110`）开机已锁存 `CCI=0x08000000` 且 `PPM_RESET` 不发 `0x13` 通知 |
| R1 单向交接与停机（Wave 16） | `b5a209f3`，`--usb-handoff stop-test`（60 s）与 `device-hs` UCSI 验证 | R1：`s8 stage=2 ho=0 own=4 smmu=0/3/81 ucsi=0/0`；缓存 `s8_stop_report` 经 `s8-usb-stop-report.py` 校验 `rc=0`（`firmware-return-success`、`halted-observed`，`dctl=0x90f00000 -> 0x10f00000`，`dsts=0x822e70 -> 0xd25f54 -> 0xd25f5c`，`event_ring0 size=4096 masked=true pending_bytes=0`），`t=83s` 自动经 `ANNFAST1` 回到 `xnuloader idle`。同版 `device-hs` 探针验证 UCSI `ver=0x110`、`allow_dev=1`（`ucsi=0/1`、`cable=1`） | 补齐 `PPM_RESET` 与复位前 `SET_NOTIFICATION_ENABLE(0)` 异步写（仅等 `0x12` 响应）+ 20 ms `READ` CCI 轮询回退、`ucsi_glink_gen` 同步及 `s8_stop_report` 缓存 |
| D1／D2 枚举与 `lockdownd`（Wave 17） | `6ff465d1` + `userland@2461816`，`--usb-handoff device-hs` + `annibale_usb=1 autounlock=0`（120 s） | `t=2s` 释放固件 USB；内核完成高速 `480 Mbps` 枚举（`SET_ADDRESS 12`、`SET_CONFIGURATION 1`、`AppleUSBDeviceMux` 激活）；`t=40s` `s8 stage=3 own=6 cls=1 cable=1 irq=1043`、`s8_dwc3 dcfg=0x600860 dctl=0x80600000 dsts=0x25900 ev=0x800/0 spi=1/1`，`t=80s` `irq=8716`；Mac `usbmuxd` 于 `t=47s` 列出 `ConnectionType=USB`、`ProductID=0x12a8`、`ConnectionSpeed=480000000`；经 `62078` 端口 `lockdownd QueryType` 返回 `com.apple.mobile.lockdown`，`GetValue` 返回 `iPhone`／`iPhone18,3`／`26.6.2`／`23G90`；`t=123s` 预静默断连，`t=141s` 自动回到 `xnuloader idle` | 修复 Wave 16 `irq=1` 与 `Super Speed Plus (10 Gbps)` 失败：`AnnibaleUsbNub` 在 `fIrqLock` 下用 `gic_v3_spi_mask`/`unmask` 处理 `IOFilterInterruptEventSource` 电平源而不碰 `GEVNTSIZ(0)`；`params[3]=2` 显式设 `AppleUSBXDCI` `fMaxSpeed=HS`；补齐 SM8750 eUSB2 `QSCRATCH_HSPHY_CTRL` `BIT(20)|BIT(28)`、`GCTL.DSBLCLKGTNG`、`GUSB2PHYCFG0.ENBLSLPM=0`、`GUSB3PIPECTL0.SUSPHY=0`、`DCFG.LPMCAP=0` |
| D2-Full 配对、TLS、AFC 与 ZLP／批量传输（Wave 18B～21） | `e446743c` + `bd24e0ef`，`s8-usb-d2-verify.py`（`loader_return_after=140`） | 端到端 `rc=0`：`PID=0x12a8`（`480 Mbps`）→ `QueryType`／`GetValue`（`DevicePublicKey=431 B`）→ 人工点击 Trust 完成 `Pair`（`EscrowBag=32 B`）→ `StartSession`（`TLSv1.2`）→ `StartService(com.apple.afc)`（`port=49275`、`Model=iPhone18,3`、`root_entries=13`、`root_ifmt=S_IFDIR`、`afc_rw_mode=ro_unactivated`）→ `StartService(com.apple.mobile.diagnostics_relay)`（`port=49277`、`ssl=True`、`zlp_tx=4096 B`、`zlp_rx=889 B`、`bulk_tx=65537 B`、`ioreg_rx=202,102 B`、`Goodbye`）→ `StopSession` → `Unpair` → 自动静默回到 `xnuloader idle` | Wave 18B 补齐 `AppleUSBXDCIARM` 拔插 PM 切换、`0x13` 轮询与 `state_lock`；Wave 21 反汇编 23G90 `libafc.dylib` 证实 `AFC_OP_FILE_WRITE`（`0x2a39bc1f4` → `0x2a39bd164` → `0x2a39bd02c` → `MAEGetActivationStateWithError`）在未激活设备上返回 `status 1` 属系统激活策略，改经原版 `AllowUnactivatedService=true` 的 `com.apple.mobile.diagnostics_relay` 完成 `4096 B` ZLP 与 `65537 B`／`202,102 B` 双向批量校验 |

Wave 22 已完成 Stage D3 安全持久化可选启用实现与宿主测试，在真机回归全部通过前继续维持 `annibale_usb=0` 默认值：

1. **D3 持久化可选启用（Wave 22 代码与宿主测试已完成）**：扩展 `USB_HANDOFF_FLAG_PERSISTENT`（`1 << 3`、`deadline_ticks=0`），仅在闪存引导且合并命令行显式启用 `annibale_usb=1`（非安全模式、无 `loader_return_after`）时生效；补齐关机前 `annibale_usb_graceful_quiesce` 与无锁 `annibale_usb_return_quiesce`（`held_device=14`）、持久化 `LOADER_INTENT_POWEROFF` 支持、`annibale_battery.c` 单一所有者快照、`annibale_input.c` 五指误触隔离，以及 `annibale_rest.c` 活跃主机防深睡／拔线与纯充电允许深睡契约。
2. **D3 真机回归**：在闪存引导启用 `annibale_usb=1` 验证无 120 s 强制复位、USB-C 正反插与热拔插重连、纯充电（DCP）与拔线深睡功耗、iOS 关机／重启回落，以及启动菜单／安全模式切回 Fastboot。
3. **D4（闪存引导默认启用路径）**：D3 真机回归全部通过后，再评估闪存引导镜像默认启用原生 USB 并保留菜单／参数切回 Fastboot 的日常路径。

## 4. GH `#31` Type-C 有线耳机路径与外放无声根因审计

GH `#31` 反馈在 v0.3.3 上接入两副 Type-C 有线耳机时，第一副无反应且扬声器继续外放，换第二副后耳机与扬声器均无声直至重启。逐层核查 v0.3.3 至当前主干代码、K90 设备树（`annibale.dts.gz`）与 `OS3.0.303.0` 原厂驱动后，按实证事实与待实机取证两层定界。

### 4.1 v0.3.3 实测日志与硬件隔离复核

GH `#31` 附带的 4 行 console 摘录（`annibale: audio: playing` → `stopped after 0.09 s (0 frames not taken by /dev/annibale-audio)` → `daudio: PCM drained: sent 102280 done 102280 backlog 0 inflight 0 completion_error 0` → `annibale-audio: 0.09 s written, 0.00 s of it sound, peak 0% of full scale`）覆盖一次短播放。

- **ADSP AudioReach 与 `/dev/annibale-audio` 未卡死**：`sent == done == 102280`、`backlog 0`、`inflight 0`、`completion_error 0` 说明 ADSP `adsp_apps` GPR 通道及 `SG_PLAY`/`SG_SPEAKER` 排空完好；`annibale_adsp.c` 收到 `PMIC_RTR_ADSP_APPS` 的非电池管理包（UCSI `32779`、Altmode `32782`）后也会立即回复 `GLINK_DONE_REUSE`，不会阻塞 GLINK 接收游标。
- **播放电平**。`annibale_audio.c` 的 `audio_play()` 以峰值大于 8 统计有声写入，日志以 48 kHz 换算时长，向下取整到百分之一秒，峰值按整数百分比输出。`0.00 s of it sound` 表示有声写入少于 480 帧，`peak 0%` 只表明峰值小于满量程的 1%。该日志无法确认每个样本均为零，也缺少功放是否上电的记录。另见[内建输出切换失败后的恢复](2026-12-27-wave3-audio-call-teardown-ux12-usbc.md#43-内建听筒与扬声器切换失败后的恢复)。
- **K90 硬件通路隔离**：`annibale.dts.gz` 中 `wcd939x_i2c@e` 为 `disabled`（第 24831 行），声卡声明 `qcom,wcd-disabled = <0x01>`（第 30870 行）与 `qcom,msm-mbhc-usbc-audio-supported = <0x00>`（第 30883 行）；`fsa4480@42` 位于 `qupv3_se3_i2c`（GPIO44/45），与 `tfa98xx_{1,2}`（`qupv3_hub_i2c0`、GPIO64/65、复位 GPIO108/107、`SPK_SW` GPIO67）无共用总线。
- **供电与按键隔离**：`eusb2-repeater@fd00` 与 `tfa98xx_{1,2}` 共用 `ldob15`（`<0x299>`，1.8 V），但 `annibale_audio_amp.c` 持有 HLOS RPMh VRM HPM 投票，ADSP 无法关断该电源轨；`annibale_buttons.c` 仅读 PMK8550 PON 与 PM8550 GPIO6，无 USB-C 线控引脚连接。
- **耳机类型待查**。v0.3.3 缺少 USB Host 和 UAC 路径，`AnnibaleAudio.driver` 未声明 `jack`，`mkjobs.py` 屏蔽了 `com.apple.usbaudiod`。应核实两副耳机分别属于模拟、数字 UAC 还是仅经 Type-C 取电的蓝牙设备。若有蓝牙连接，再核对 `audiomxd` 和 `bluetoothd` 的路由日志及 v0.3.5 的 `#33` 修复范围。

### 4.2 已证实的内核缺陷：OTG 5 V 升压误判外接充电与 Buck 写冲突

反汇编 K90 `OS3.0.303.0` `vendor_dlkm/mca_qcom_subpmic_proxy.ko` 证实，插入需要供电的数字 Type-C UFP 耳机（CC 脚 `Rd` 5.1 kΩ）时，ADSP `charger_pd` 会开启 5 V OTG 升压供电，经 `PMIC_RTR_ADSP_APPS` 发送 `MCA_NOTIFY_ENABLE_BOOST`（ID `3`，`qcom_subpmic_notify_cb` `0x220c`）与 `MCA_NOTIFY_OTG_CP_CONFIG`（ID `10`，`0x2504`），并由属性 `0x200d`（`0x18d8`）和 `0x200e`（`0x1888`）回报升压与 OTG 门控实时状态。

K90 设备树 `otg_boost_src = <0x00>`（第 33648、34061 行）与 `register_hboost_event_notifier` 同时表明，OTG 升压与 PMIH010X 触觉升压块（`HAP_BOOST` `0x7f2`）存在板级关联，后续 S8 Host 启用 OTG 供电时需与 `annibale_haptic.c` 协同仲裁。

原 `annibale_battery.c` 与 `annibale_charger_mca.inc` 忽略 `MCA_NOTIFY_ENABLE_BOOST` 且未查询 `0x200d`/`0x200e`：当 OTG 升压将 VBUS 拉至约 5 V 时，`external_power()` 仅凭 `vbus_uv > 4000000` 误判 `state.external = 1` 并向 iOS `AnnibaleBattery` 上报 `ExternalConnected = true`，同时 `pmic_glink_poll_and_control()` 在 OTG 反向供电期间向 ADSP 持续写入 `CHG_ENABLE = 1` 与 `INPUT_SUSPEND = 0`。

本轮已在内核补齐根因修复与零写入只读观测（均已通过宿主 ASan／UBSan 与真实 XNU 12377 `arm64` 编译检查）：

- **`annibale_usbc_diag.h` + `annibale_charger_mca.inc` + `annibale_battery.c`**：跟踪完整负载的 `MCA_NOTIFY_ENABLE_BOOST (3)`／`MCA_NOTIFY_OTG_CP_CONFIG (10)`（短 16 B 通知不清除有效 OTG 标志），并在通知到达或命中“VBUS > 4 V + `XM_UNKNOWN` + `CHGR_DISABLE`”开机带耳机特征时按需轮询 `0x200d`/`0x200e`（正常充电与拔线空闲零额外 GLINK 流量）。确认 OTG 反向供电期间跳过 Buck `CHG_ENABLE=1` 写入、清 `applied_set`，并在无正向充电电流时抑制 `state.external` 误报。
- **零写入 Type-C 诊断 sysctl（`annibale_usbc_switch_sysctl.inc`）**：在 `annibale_pmic_glink_rx()` 中被动记录 owner `32779`（UCSI）与 `32782`（Altmode）收包并经只读 `kern.annibale.usbc_state` 导出（零 TX、不触发 `notified` 唤醒）；新增按需只读 `kern.annibale.usbc_switch_probe`，仅在显式读取时经 `annibale_usbc_sw_probe_readonly()` 采集 `fsa4480@42` 五个只读寄存器并按位恢复 `GPIO44/45` 的 `CFG` 与 `IO`。
- **Wave 3/4 K90 实机读数（`12377-w34a`）**：普通插线开机下 `kern.annibale.usbc_state` 返回 `otg src=0 ucsi rx=0`（零误报 OTG、零 GLINK 干扰）；`kern.annibale.usbc_switch_probe` 返回 `err=4 probed=0 sda_cfg=0x00002007 scl_cfg=0x00002007`（UEFI 已将 `GPIO44/45` 设为 `FUNC_SEL=1` + `PULL_UP` + `I2C_PULL`，`0x42` 应答 NACK，零写入且引脚配置完整恢复）。按[外设设计 §8.1](../plan/2026-12-20-nonstandard-peripherals-design.md#81-先核实实装与物理通路)，在未于 Android 槽或带实体耳机复核 `0x42` 实装与供电门控前，不向 `0x42` 执行任何写入。
- **后续真机实耳取证清单**：插入数字与模拟 Type-C 耳机时复读 `sysctl kern.annibale.usbc_state kern.annibale.charger_state`、`sound_test route` 与 `oem log`，核实 UCSI 伙伴类型、`0x200d`/`0x200e` 读数及路由表现。

### 4.3 被动模拟附件：`fsa4480@42`（SE3）只读探测

根据 `annibale.dts.gz:24802-24840`、`2774-2822`、`30883` 与[外设设计 §8](../plan/2026-12-20-nonstandard-peripherals-design.md#8-type-c-模拟开关)：

- `qupv3_se3_i2c`（`i2c@a8c000`，SDA `GPIO44`／SCL `GPIO45`）在当前 XNU 中无任何驱动占用，与 `hub_i2c0`（`GPIO64/65` 音频功放）、`I2S1` 和 `ldob15` 完全独立。
- 总线上 `wcd939x_i2c@e`（phandle `0x516`）为 `disabled`，`fsa4480@42`（phandle `0x517`）为 `ok`；同时声卡节点声明 `qcom,msm-mbhc-usbc-audio-supported = <0x00>`。
- `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_usbc_switch.h` 提供严格的只读 5 寄存器探测函数（仅读 `0x00` ID、`0x04` Enable、`0x05` Select、`0x06` Status0、`0x07` Status1，零 I2C 写入），探测前后无条件保存并按位恢复 `GPIO44/45` 的 TLMM 配置寄存器。识别 `0xf6`（K90 `fsa4480-i2c.ko` 匹配的 `DIO4485`）、`0x09`（`FSA4480`）、`0xf1`（`HL5280`）、`0x12`（`WAS4780`）或未知型号，并把 DP AUX 状态（`0x07 == 0x1c/0x23`）与 USB2／音频路由分开判读。
- 在真机经 `kern.annibale.usbc_switch_probe` 确认 `0x42` 实际料号、上电初值、UCSI `AudioAccessory (6)` 上报以及 WCD939x／ADSP 模拟输入输出通路前，禁止写入 `0x04/0x05` 切换开关。

### 4.4 数字 Type-C 耳机（UAC）：23G90 依赖闭合与两条实现路线

数字 Type-C 耳机或音频转接器内置 USB DAC，在 UCSI 报告 `partner_type == 2 (UFP)` 或 `4 (PoweredCable+UFP)`，绝不能切换 `fsa4480` 至模拟模式。实测本地 23G90 `kernelcache.release.v57.macho` 的 `__PRELINK_INFO` 与 `LC_FILESET_ENTRY` 闭合体积如下：

| 集合 | 条目数（含代码） | 非 `__LINKEDIT` 段总字节 | 说明 |
|---|---:|---:|---|
| USB Host 四根组件自身（`IOUSBHostFamily`、`AppleUSBXHCI`、`AppleUSBHub`、`AppleUSBHostCompositeDevice`） | 4（4） | 1,267,685 B | 仅根组件自身 |
| USB Host 完整 `OSBundleLibraries` 闭合 | 32（31） | 7,208,054 B | 拉入 `AppleARMPlatform`、`AppleSMC`、`IOAccessoryManager`、`IOPortFamily` 等 |
| 叠加 `com.apple.driver.AppleUSBAudio` 完整闭合 | 36（35） | 7,968,265 B | 相对 Host 仅增 4 项：`AppleUSBAudio`（527,655 B）、`IOAudio2Family`（29,643 B）、`AppleAudioClockLibs`（3,039 B）、`IOUSBDeviceFamily`（199,874 B，已含于 S8 Device） |

K0 将驻留线上移至 192 MiB 后（S8 Device 之后余约 67.7 MiB），完整 Host + UAC 闭合（7.60 MiB）在空间上已可容纳。S8 Device（D1–D3）验收通过后，数字耳机有两条清晰路线可选：

1. **原版苹果 Host + `AppleUSBAudio` 路线**：复现 35 个组件的符号绑定与 `AppleUSBXHCI` 子类，直接对接 `IOAudio2Family` 与系统音频策略。优点是原生兼容 UAC1／UAC2、麦克风、音量键 HID 与外设生态；主要工程成本在于 `IOAccessoryManager`／`IOPortFamily`／`AppleSMC` 依赖树的运行期适配。
2. **轻量 K90 原生 xHCI + UAC1／UAC2 路线**：在 K90 内核驱动 DWC3 xHCI 主机模式与等时端点（参考同 SoC `Sm8750UsbHost` 寄存器序列），通过设备节点把外接 USB PCM 音频设备暴露给 `AnnibaleAudio.driver`（`kAudioDeviceTransportTypeUSB`），拔出时显式切换回内建扬声器。优点是零额外苹果 kext 依赖，可独立控制热拔插路由恢复；缺点是需自行维护 UAC 描述符解析与等时调度。

无论采用哪条路线，均须在 S8 Device（K2 → D0 → R0 → R1 → D1）及 UCSI 角色切换链路稳定后单独立项实施。
