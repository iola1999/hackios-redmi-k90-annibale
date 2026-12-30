# K90 充电 Wave 3 分析：Stage 4 原生 `CHLS` 充电上限、小米原装头掉电根因与 Stage 2 只读探针（2026-12-27）

适用范围为 REDMI K90 国行 annibale、XNU 12377.121.6 和 iOS 26.6.2（23G90）。承接[充电详细设计](../plan/2026-12-20-charging-design.md)的 Stage 1 实现，记录 Wave 3 在冻结文件之外完成的 Stage 4 `AppleSMC` 契约实现、GH `#40-4b` 与 B 站反馈的原装充电器净放电根因分析，以及 Stage 2 只读硬件探针与跨模块 SPMI/ADC5 协作边界。

## 1. Stage 4 原生充电上限（23G90 `powerd` `'CHLS'` 与 `AnnibaleSMC.cpp`）

对 23G90 `System/Library/CoreServices/powerd.bundle/powerd` 和 `usr/libexec/batteryintelligenced` 反汇编，确认系统充电上限经 `AppleSMC` 的 `0x50` 字节结构与 `'CHLS'`（`0x43484c53`）键下发，不依赖 `'#KEY'` 枚举。

### 1.1 23G90 `powerd` 完整调用链

| 位置（未滑移地址） | 行为与参数 | 对 `AnnibaleSMC.cpp` 的要求 |
|---|---|---|
| `0x100017ca4..0x100017cf8` | 启动时以 `0x50` 字节结构调用 `0x100062dec('CHLS', &buf, &len=2, swap=1)`，先 `cmd=9`（`kSMCGetKeyInfo`）再 `cmd=5`（`kSMCReadKey`）；返回值 `!= kIOReturnNotFound`（`0xe00002f0`，由 SMC 状态 `0x84` 转换）时将全局能力位 `0x1000acc38` 置 1 | 必须同时对 `'CHLS'` 响应 `cmd=9` 和 `cmd=5` 并返回 `0x00`，否则 `0x100032ea0` 会在 XPC 入口直接返回不支持 |
| `0x100033a50..0x100033bc4` | 构造 2 字节载荷：`byte[0]=soc`、`byte[1]=(noChargeToFull ? 2 : 0) \| drain`，关闭或缓解暂停时写 `{0, 0}`；调用 `0x100062688('CHLS', buf, 2)`（先 `cmd=9` 取 `dataSize`，再 `cmd=6` 原样 `memcpy` 写入 `in+0x30`） | `cmd=9` 返回 `dataSize=2`、`dataType='hex_'`、`dataAttributes=0xC0`（读+写）；`cmd=6` 校验 `dataSize==2` 并校验参数范围 |
| `0x1000627c4` 与 `0x100062a5c` | `0x1000627c4` 用 `0x50` 字节 `SMCKeyData_t`（`bytes[32]`），`0x100062a5c` 与 `libSMC.dylib` / `batteryintelligenced` 用 `0xA8` 字节 `SMCParamStruct`（`bytes[120]`）；两者的头部偏移 `0x00..0x2F` 完全一致 | selector `2` 同时接受 `0x50` 和 `0xA8` 两种长度，按匹配长度回填 `structureOutputSize` |
| `powerd` 权限与 `thermalmonitord` 兼容 | `powerd` 以 root（UID 0）运行并持有 `com.apple.private.applesmc.user-access`；`batteryintelligenced` 与 `PowerlogLiteOperators` 通过 `'#KEY'` + `cmd=8` 枚举键表；`thermalmonitord` 在缺失 `AppleSMCSensorDispatcher` 时直接回落 `Tarc` HID | 保持 `'#KEY'=0`、`cmd=8` 返回 `0xB8`、未知键返回 `0x84`；`AppleSMCUserClient::initWithTask` 用 `clientHasPrivilege(securityID, kIOClientPrivilegeAdministrator)` 限制写权限，非 root 写 `'CHLS'` 返回 `0x85` |

### 1.2 23G90 用户态开关链核验与 Wave 2 解冻后接入

对 23G90 根文件系统与共享缓存（`PowerUIAgent`、`PowerUI.framework`、`libMobileGestalt.dylib`、`PowerUI.plist`）和引导身份（`xnuloader/identity_v57.h`）静态核验后，原生「充电上限」用户态链路已完整满足前置条件，无需修改 `mkjobs.py` 或用户态注入库：

- `xnuloader/identity_v57.h` 已在 `IODeviceTree:/product` 导出 `supports-lotx = <uint32 1>`（偏移 475，4 字节）。`libMobileGestalt.dylib` 的 `DeviceSupports80ChargeLimit`（混淆键 `37NVydb//GP/GrhuTN+exg`，处理入口 `0x1b22d0408` -> `0x1b22b1904` -> `0x1b22abebc`）直接读取该属性并返回真。
- `System/Library/FeatureFlags/Domain/PowerUI.plist` 中 `augury` 标记为 `FeatureComplete`，使 `PowerUI.framework`（`0x2208e5c24`）判定手动充电上限（MCL）受支持。`com.apple.PowerUIAgent` 未被 `mkjobs.py` 屏蔽，保留 `com.apple.powerui.smartChargeManager` Mach 服务与 `com.apple.poweruiagent.runOnBoot` 活动，启动后进入 `CFRunLoopRun` 常驻并将用户选择的 80% 至 100% 上限经 `IOPSLimitBatteryLevel`（`chargeSocLimit`）发送给 `powerd`。
- `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_smc.h` 与 `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleSMC.cpp` 已实现双尺寸 `0x50`/`0xA8` 解析、root 写校验、`'CHLS'` 载荷校验（拒绝 `soc > 100`、未知标志位 `flags & ~0x03` 以及 `soc == 0 && flags != 0`）、单字 64 位原子无锁读取接口 `annibale_smc_get_charge_limit()` 与锁外唤醒回调 `annibale_smc_set_chls_callback()`。
- 纯策略判定器 `charger_chls_evaluate()` 已在 `annibale_charger_probe.h` 实现并测试：仅在 `battery_only=0` 且 `chls` 有效（`1..99%`）且 `shown_soc >= chls.soc` 时停充（`ENABLE_CHARGING=0`）并保持 `INPUT_SUSPEND=0` 外部直供，不覆盖任何 JEITA／OVP／故障／防烧门控。
- Wave 2 提交解冻 `annibale_battery.c` 后，在 `annibale_battery_init()` 注册唤醒回调、在 `sample()` 传入 `charger_chls_evaluate()` 结果并在 `kern.annibale.charger_state` 展示当前 `chls` 状态即可完成接入。注意 `AnnibaleSMC.cpp` 与 `test-annibale-smc.py` 属于 Wave 3 改动，Wave 2 提交时须排除在外。

## 2. 小米原装充电器净放电根因（GH `#40-4b` 与 B 站反馈）

对 K90 原厂 `mca_strategy_buckchg.ko` 与参考源码 `out/charge-drain-1130/mca-src/mca_strategy_buckchg.c`（1845 至 1882 行）以及 K90 DTS `mca_strategy_buckchg_class` 核对后，确认小米原装头在 v0.3.4 亮屏负载下净放电的机制如下。

- K90 DTS 设定 `in_pd = 1600 mA`（`0x640`）、`chg_pd = 3000 mA`（`0xbb8`）、`in_dcp = 1500 mA`、`in_hvdcp3 = 1600 mA`、`chg_hvdcp3 = 3600 mA`。原厂 Buck 模块的 `stategy_buckchg_is_pdo_9v`（`0x5b7c`）扫描 7 组 PDO 寻找 `9000 mV` 固定档，随后 `strategy_buck_update_req_volt`（`0x5d60`）与 `strategy_buckchg_set_charge_volt`（`0x4830`）对 PD 请求 9 V（`FIXED_PD_VOLT = 9000`）、对 HVDCP 请求 9 V（`QC_VOLT = 9000`），使 Buck 在 9 V × 1.6 A = 14.4 W 下向电池提供 3000 至 3600 mA；PPS 充电器则进一步转交电荷泵快充。
- 当前 HackiOS 处于 Stage 1 低压安全基线，AP 不发出 9 V 或 PPS 调压请求，VBUS 停在 5 V。此时按小米 9 V Buck 表的 `1600 mA`（PD/PPS）或 `1500 mA`（HVDCP）限流，输入仅 7.5 至 8.0 W（折算 Buck 效率后约 6.5 至 7.0 W 到 `VSYS`），低于 K90 亮屏高负载功耗，甚至低于 Mac USB-A SDP 策略的 2500 mA（实测 10.55 W），因此出现插着原装 67 W／100 W 充电器仍掉电的现象。
- 解决路径分两步推进：首先在 Wave 2 真机轮采集 `kern.annibale.charger_state` 的完整 7 槽 `pdos`、`vbus_mv` 与 `ibus_ma`，核实 ADSP 在原装充电器下实际维持的电压档；随后在 Stage 2 完成双 NTC 与热区只读确认后，启用 Stage 3A 纯 Buck 固定 9 V 档（`charger_fixed_9v_evaluate()` 已在 `annibale_charger_probe.h` 实现并测试，要求精确 `9000/9000 mV` 固定 PDO、无故障、温度在 `-9..48 °C`、防烧正常，且须实测 VBUS 落在 `8200..9800 mV` 才确认 9 V 合同，不依赖电荷泵）。

## 3. Stage 2 只读硬件探针与共享 SPMI/ADC5 边界

在允许任何电荷泵使能、FFC 切表或防烧 MOS 操作前，Stage 2 仅执行只读识别与遥测。以下寄存器与编码均已对照 K90 原厂 `vendor_dlkm.img` 模块复核，纯逻辑解码器实现于 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_charger_probe.h`。

### 3.1 BQ27Z561 电芯供应商与型号识别（ATL 与 LWN 区分）

- `bq27z561.ko` 在 `bq_fg_probe`（`0x9ce8..0x9df8`）和 `fg_get_device_name`（`0x3688`）中，通过 `AltManufacturerAccess`（`0x3e`）执行标准只读块查询 `__fg_mac_read_block`（`0x7554`，不解封、不写 Data Flash）：先向 `0x3e` 写入 2 字节小端子命令（`0x004b` 查电芯供应商，`0x004a` 查型号），等待 4 ms，再从 `0x3e` 连续读 36 字节（`0..1` 回显子命令、`2..33` 载荷、`34` 校验和 `~(sum(raw[0..len-3])) & 0xff`、`35` 总长度 `4..36`）。
- 对 `0x004b` 载荷的 `data[1]` 按 `.rodata+0x118` 跳转表映射 `'A'..'L'`：`A=samsung`、`B=sony`、`C=sanyo`、`D=lg`、`E=panasonic`、`F=atl`、`G=byd`、`H=tws`、`I=lishen`、`J=coslight`、`K=default`、`L=lwn`。其余字符按 `unknown` 处理，保持普通 Buck 表，禁止混用 ATL 与 LWN 的 FFC／快充参数。

### 3.2 SC8585／SY6541 电荷泵零写只读探针与 ADC／状态解码

- `sc8581_sy6541.ko` 的 `sc8581_probe`（`0x72c..0xd00`）与 `is_sy6541_cp`（`0x6a34`）显示：默认 7 位地址为 QUP1 SE5（GPIO52/53，与 BQ27Z561 共总线）上的 `0x6e`，仅当 `hwid[0]==3 && hwid[7]==0x10004` 时改用 `0x6f`；原厂驱动会拉高 `cp-nlpm-gpio`（TLMM GPIO110）并等待 400 ms 后读寄存器 `0x6e`（`0x46=SY6541`、`0x61=SC8561` 对应 `chip_vendor=1`、`0x81=SC8581` 对应 `2`、`0x85=SC8585` 对应 `3`）。
- 零写探针先读取 TLMM GPIO110（`cp-nlpm-gpio`）和 GPIO68（`cp-int`）状态，并在 `battery_thread` 中复用 SE5 I2C 只读 `0x6e` 寄存器 `0x6e`：若 ACK 且 ID 匹配，继续只读使能位（SC 族读 `0x0b[7]`，SY6541 读 `0x0a[1]`）、模式位（`0x0e[2:0]`）、故障位（`ops_cp_get_errorhl_stat` `0x534c`/`0x5424` 读 `0x0a[4:3]`，位 4 高故障优先于位 3 低故障）和中断状态位（`ops_cp_get_int_stat` `0x50ec`/`0x521c` 读 `0x10[5:0]`，其中位 0 为 USB 在位）；若 NACK 且 GPIO110 为低电平，记录为 `lpm_gpio110_low` 并保持零写。
- 9 路 16 位大端 ADC 寄存器（`0x17 + 2 * chan`）按 `cp_get_adc_data`（`0x2808` SC / `0x2a84` SY，`.rodata+0x0`/`+0x9` 跳转表）提取并实现于 `cp_adc_decode_bytes()`，均通过宿主全通道测试。
- SC 族换算：SC8585 `IBUS` 为 `raw * 1875 / 1000` mA（SC8581/8561 为 `15625 / 10000` mA），`VBUS/VUSB/VWPC` 为 `625 / 100` mV，`VOUT/VBAT` 为 `125 / 100` mV，`IBAT` 为 `3125 / 1000` mA，`TBAT` 为 `9766 / 100000`，`TDIE` 为 `raw >> 1` °C。
- SY6541 换算：`IBUS` 为 `732 / 1000` mA，`VBUS/VUSB/VWPC` 为 `11718 / 10000` mV，`VOUT/VBAT` 为 `22 / 100` mV，`TDIE` 为 `raw * 495 / 1000 - 40` °C（`IBAT`/`TBAT` 通道不适用并拒绝解码）。

### 3.3 共享 SPMI v7／ADC5 与双 NTC 连接器防烧状态机

- `mca_charger_thermal.ko` 通过 Linux `thermal_cooling_device` 接收用户态写入的 `wired_ctrl_limit`（0 至 15 档），不来自 ADSP 寄存器，因此 iOS 侧有线热档与连接器双 NTC 防烧由内核共享 ADC5 通道提供。
- 温控侧已完成共享运行时 `hackios-xnu-kernel/xnu/files/bsd/sys/annibale_spmi_adc5.h` 与 `annibale_spmi_adc5.c`（复用 `annibale_pmic_adc5.h` 的 13 路 K90 DTS 通道，含充电所需的 `0x747` `pmih010x_usb_therm` Gen4、`0x14b` `pm8550_conn_therm2` Gen3、`0x046` `pmk8550_charger_therm0` Gen3、`0x74a` `pmih010x_quiet_therm` Gen4 及 `0x710` `pmih010x_chg_temp` Gen4）。
- 共享 ADC5 先以 `pmic_adc5=1` 只读核验 `0x090`/`0x091` SDAM owner、`0x70c` PMIC LITE 及 `0x190` PM8550 GPIO9（`mos-ctrl-gpio`）状态，确认 `owner == 0` 后再在 `pmic_adc5=2` 启用带 `completed_at` 完成时间戳的串行采样。
- 双 NTC 连接器防烧状态机 `charger_antiburn_step()` 已在 `annibale_charger_probe.h` 实现并通过 ASan+UBSan 宿主测试，严格对齐 K90 DTS `connector_antiburn` 阈值（触发 `65 °C`、复充 `< 55 °C`、板温组合 `>= 60 °C && B <= 50 °C`、速率组合 `>= 35 °C && R >= 4 °C/s`、基准下限 `25 °C`）：单路失效时仍允许另一路高温触发保护，任一传感器缺失或采样超时均阻断高压与自动解除，恢复后重置双路速率基准。
- `annibale_battery.c` 已在 `pmic_glink_lock` 锁外接入只观察模式的 `stage2_adc5_observe_unlocked()`，经 `annibale_adc5_read()` 读取 `0x747`/`0x14b`/`0x74a`/`0x046`/`0x710` 五路温度与前两路原始码，并以影子模式运行 `charger_antiburn_step()` 输出至 `kern.annibale.charger_state`；`pmic_adc5=0/1` 时首路即返回零 MMIO，且在实机标定比对通过前绝不锁存 `CHG_FAULT_ANTIBURN` 或操作 GPIO9。

## 4. Wave 3/4 真机实测回读、GH `#40-4` 功率上限审计与 Wave 5 矩阵

### 4.1 Wave 3/4 K90 真机实测结果

- Stage 2 只读探针（`reuse-w34-r1`）：`stage2 probed=1 cell=12(lwn) dev=XM89@BM7`，实装电芯确认为 LWN（禁止混用 ATL 参数表）；电荷泵 `cp present=1 en=0 id=0x85 mode=1 shut_ok=0 probe_st=1 nlpm=0 int=0 errhl=0 irq=0xff`，确认为 SC8585（地址 `0x6e`，默认 DIV2 未使能）。
- Stage 4 原生充电上限与电源开关：`chls=1`、`fv=4470..4480`、`battery_only=1` 触发 `chgr=7 ibus_ma=0 susp=1` 并正常恢复，`battery_test` 通过；`xm_type=1`（SDP）下 `icl=2500 ichg=3000` 实测 `vbus_mv=5002 ibus_ma=1937`。
- 共享 SPMI/ADC5 归属核验（`reuse-w34-r2a`，`pmic_adc5=1`）：`lite(apid=640 own=0 v=1 warn=125C shut=145C)`、`sdam0(apid=593 own=0 id=0 hs=0x1 st=0 eoc=0 req=0)`、`sdam1(apid=594 own=0 id=0 hs=0x1)`、`gpio9(apid=611 own=0 st=0x80 mode=0 en=0x80)`，四项均归属 APPS（`own=0`），已满足 Wave 5 开启 `pmic_adc5=2` 的前置条件。

### 4.2 GH `#40-4` 充电功率上限与亮熄屏行为审计

- **5 V PD/PPS 输入电流瓶颈核查（K90 原厂实证）**：复查 K90 原厂 `mca_strategy_buckchg.ko`（`0x18ec..0x1918` 与 `strategy_buckchg_is_support_pps_100w` `0x0004..0x0034`，DTS `support_pps_100w = <0x03>`）确认，本机 Buck 驱动对 `XM_PD_VERIFY` 允许将 5 V 输入电流上限提高至 `min(pdo[0].max_ma, 2500 mA)`（`0x9c4`）、`ichg = 3000 mA`，与本机已实测的 5 V SDP `2500/3000 mA` 一致。此前 `annibale_charger_policy.inc` 在 5 V 下沿用 9 V 档 `in_pd = 1600 mA`（仅 8.0 W），使 67 W／100 W PD／PPS 充电器功率低于电脑 USB-A 口。
- **5 V PD/PPS 故障闭锁修复（零升压）**：现已在 `annibale_charger_policy.inc` 与 `annibale_battery.c` 中，仅在实测 VBUS 处于 `(4000 mV, 6000 mV]` 且首槽 `PDO[0]` 为有效 5 V 固定档时，将 `XM_PD`/`XM_PD_VERIFY`/`XM_PPS` 的 ICL 放宽至 `min(2500, pdo_ma)`（上限 12.5 W，不超适配器声明且低于 USB-C 3 A 线缆基准）。VBUS 未知或超过 6 V 时立即闭锁回 `1600 mA`（`battery_soon` 1 秒复采），并保留全部 JEITA、OVP、`CHLS`、热表与故障锁存优先权；同步更新 `charger_select_contract()` 匹配 9 V 固定 PDO 槽位。
- **DCP／Type-C／CDP 维持保守表**：非 PD 充电器无 PDO 电流契约，`in_dcp=1500`、`in_cdp=900` 保持原厂 DTS 值，不凭 AICL 或 CC 上拉盲目增流。
- **亮屏与熄屏无额外内核限流**：反汇编 K90 `mca_strategy_buckchg.ko`（`0x402c` `strategy_buckchg_panel_notifier_cb`）确认原厂面板回调仅用于反向供电（`support_revchg_screenon`）；当前 HackiOS 未接入亮屏热档降流，且外电供电时 `battery_wait()` 保持 5 s 采样。亮屏充电偏慢主因是 120 Hz 显示与 CPU／GPU 负载叠加 5 V Buck 上限，后续需依赖 Stage 3A（9 V 固定 PD 14.4 W）与 Stage 3B（SC8585 + LWN 电芯 PPS）进一步抬升。
- **两项待跟进底层观测**：其一，SC8585 `reg 0x10` 为实时比较器状态 `INT_STAT`（`sc8581_sy6541.ko` `0x11ac`／`0x4264`／`0x50ec`），在 `nlpm=0` 下读得 `0xff`，Stage 3B 写寄存器前须先只读核对 `0x11` `INT_FLAG` 及 GPIO110 唤醒后的读数；其二，`r1-sweep.txt` 中 `stats ok=633 timeout=4 bad_seq=4 last_fail=0x20004/633/3` 源于 `annibale_adsp.c:649` 仅同步轮询 2 ms 且音频空闲时 `annibale_ipcc_wait` 兜底周期为 1000 ms（大于 500 ms MCA 超时），后续进入 Stage 3A/3B 前需与 ADSP 侧协同缩短在途 MCA 等待期的轮询间隔。

### 4.3 Wave 5 单次开机验证矩阵（`pmic_adc5=2`、`battery_only=1`、`fb_overlay=2`）

| 步骤 | 启动参数／命令 | 观测字段与验收标准 |
|---|---|---|
| 1. `pmic_adc5=2` 只观察热采集 | 启动参数加 `pmic_adc5=2`；执行 `sysctl kern.annibale.pmic_adc5_probe`、`sysctl kern.annibale.charger_state`、`sysctl kern.annibale.torch_state` | `pmic_adc5_probe` 显示 `mode=2 active=1 quar=0 flt=0 to=0`；`charger_state` 显示 `adc5 active=1 err=0 mask=0x1f`，5 路温度 `usb`/`conn2`/`quiet`/`chg0`/`pmih` 落在合理室温至机身区间（`15000..60000 mC`）且 `ab=0 hv=1`；`torch_state` 开灯 1 s 时 `flash_valid=1` 且 `flash_c` 合理 |
| 2. 5 V PD／SDP 功率与 HUD 验证 | `sysctl -w kern.annibale.fb_overlay=2`；读 `sysctl kern.annibale.charger_state` 与 `sysctl kern.annibale.battery_current_ma`，截取一次 `oem screenshot` | USB 充电态紧缩 HUD 显示绿色功率与 SOC；SDP 维持 `icl=2500 ichg=3000`；若外接 5 V／3 A PD 充电器，`pdos` 显示有效槽位且 `applied icl=2500`（若 ADSP 自主升至 9 V 则 `icl=1600`） |
| 3. `battery_only=1` 纯电池切换与恢复 | `sysctl -w kern.annibale.battery_only=1`，等 6 s 读 `charger_state` 与 `battery_current_ma` 并截图，再恢复 `sysctl -w kern.annibale.battery_only=0` 等 6 s 复读 `charger_state` | 开启后 `applied en=0 susp=1`、`chgr=7`、`ibus_ma=0`，HUD 切换青色 `NC` 净放电；恢复 `0` 后 `applied en=1 susp=0`、`ibus_ma > 0`，`stop_unconf=0` 且 `faults=0` |
| 4. 清理复原 | `sysctl -w kern.annibale.fb_overlay=0`（或回到目标 HUD 档） | `battery_only=0`，无残留隔离态或异常重启 |

## 5. Wave 13 Stage 3A（默认关闭）、P10 TN0n 存储温度与 P2 充电触感审计

### 5.1 P8 Stage 3A：`chg_hv=0` 默认关闭的 9 V 固定 PD（14.4 W Buck）受控路径

- **线格式核对**：反汇编 K90 原厂 `qcom_adsp_pd_protocol.ko` `adsp_pd_protocol_set_fixed_pd_volt`（`0x11c..0x1cc`）确认，9 V 固定 PD 切换通过 `MCA_PROP_FIXED_PD_VOLT = 0x21018`（`BATTMGR_OP_CHG_CTRL = 2`，4 字节小端 `uint32_t` mV：`9000` 申请 9 V、`5000` 回落 5 V）下发至 ADSP。
- **默认零高压写入**：新增内核启动参数 `chg_hv`（默认 `0`，仅 `chg_hv=1` 启用）。`chg_hv=0` 时 `pmic_glink_hv_precheck_icl_cap()` 与 `pmic_glink_hv_step()` 立即返回，零 `0x21018` 写入，完整保留 5 V PD/SDP 既有逻辑。
- **先降流再升压门控**：纯逻辑评估器 `charger_hv_stage3a_decide()` 位于 `annibale_charger_probe.h`，ADSP 编排位于 `annibale_charger_hv.inc`。`chg_hv=1` 须同时满足 `pmic_adc5=2` 激活、双 NTC 防烧 `hv_allowed && !active`、精确 `9000/9000 mV` 固定 PDO（`>= 1000 mA`）、温度 `[-9, 48) °C`、零故障、`!battery_only`、`!chls_hold`、`!otg_sourcing` 与 `limits.enable`；写入 `9000 mV` 前强制先确认 Buck `ICL <= min(1600, pdo9v.max_ma)` 已落盘，避免 `9 V * 2.5 A` 过冲。
- **退出回落与可观测性**：任一前置条件失效、电表失效、`VBUS > 9800 mV` 或 5 s 内未确认 `8200..9800 mV` 时立即写入 `5000 mV` 回落并触发 1 s 复检，DSP 报错、超时或过压在同一插拔会话内锁闭防振荡；状态通过 `kern.annibale.charger_state` 的 `hv` 行只读导出。
- **K90 Opt-In 验证建议（供真机轮使用）**：先在默认 `chg_hv=0` 确认 `hv en=0 req=0 conf=0 ok=0/0 err=0/0`；接入支持 9 V 固定 PDO 的 PD 充电器并加 `pmic_adc5=2 chg_hv=1` 后，核对 `charger_state` 先将 `applied icl` 降至 `<= 1600` 再发出 `req=9000`，`vbus_mv` 落入 `8200..9800` 且 `conf=9000`、`contract=1 src=4 mv=9000`；随后切 `battery_only=1` 验证 `req=5000 conf=0` 回落并恢复。

### 5.2 P10 `TN0n`：UFS 4.0 只读 `bCaseRoughTemp`（`0x18`）存储温度链

- **硬件来源与零伪造原则**：K90 设备树 `pm8550_flash_therm`（`0x145`）为闪光灯热敏电阻，不能冒充存储温度。本轮在 `annibale_ufshc_rpmb.inc` 严格白名单 `hc_refusal_rpmb_or_query()` 中新增唯一只读 `UPIU_QUERY_OP_READ_ATTR`（`0x03`）放行项，仅允许 `qfunc = 0x01`、`idn = 0x18`（JEDEC UFS 3.1/4.0 `bCaseRoughTemp`）、`index = 0`、`selector = 0`、`dlen = 0`、`UTRD_DD_NONE`。
- **低开销与休眠零唤醒**：`ufshc_read_case_temp()` 使用非阻塞 `hc_take(false)` 避免阻塞 APFS I/O，按 `raw - 80 °C` 解码（`raw == 0` 返回 `ENODATA` 并退避 60 s，越界 `-40..+125 °C` 返回 `ERANGE`），提供 4 s 缓存，且在灭屏或 UFS Hibern8 门控（`ufs_gated`）时绝不唤醒 UFS；同时暴露只读 `kern.annibale.ufs_temp`（已登记 `docs/contracts/numbers.toml`）与 `/dev/annibale-sensors` 的 32 字节定长 ABI `ANNIBALE_SENSORS_GET_STORAGE_THERMAL_V1`（`_IOR('S', 16, ...)`）。
- **原生 `thermalmonitord` 对接**：`input26_thermal.inc` 与 `input26_service.c` 按 `V57AP-Info.plist` 契约仅在收到真实非零有效样本后注册 `(0xff00, 5)`、`Product = "NAND CH0 temp"` 的虚拟 HID 温度服务（`15 s` 鲜度窗口与独立 `ReportInterval`），硬件不支持或超时时保持未注册／返回 `NULL`。

### 5.3 P2 充电触感（`X1`）审计结论

- 复核 `AnnibaleBattery.cpp`（同步发布 `ExternalConnected` 与 `AppleRawExternalConnected` 供 `powerd` 触发 `Play Charging Chime`／`Show Charging UI` 及 SpringBoard 事件 `1003` -> 系统音 `1106` -> `ConnectedToPower.ahap`）、`annibale_haptic.c`（`HAPTIC_MAX_MS = 1000 ms` 覆盖 0.4 s 连续段，启动 `MiniAHSFirmwareReadyNotifierStart()`）与 `annibale_haptic_stream.inc`（前 6 周期谐振驱动，第 7 周期起按 134 Hz 载波限幅 `wf-vmax-mv` 并接闭环刹车），确认软件与契约层无截断、频率或门控缺陷。`134 Hz` 离谐振与 `173.7 Hz` 谐振振感取舍属人工体感项，依 `AGENTS.md §5` 保持现状。

## 6. 充电限值写入和供电采样（2026-12-30）

[#97](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/97) 反馈外接电源时亮屏净掉电。测试机电量 100%，充电上限 80%，`hold=1`。这时无法判断低电量时电池的净充电速度。参照[写入顺序](../plan/2026-12-20-charging-design.md#6-架构与模块拆分)与[反向供电条件](2026-12-26-usbc-headset-and-s8-d0-r0.md#42-已证实的内核缺陷otg-5-v-升压误判外接充电与-buck-写冲突)，宿主回放确认以下独立问题，原反馈与其中哪一项有关仍待确认。

| 条件 | 原行为 | 验证结果 |
|---|---|---|
| 换温区时暂停成功，后续写入失败，温度又回到原区间 | 已确认值仍指向失败前的运行状态，下一轮可能跳过配置 | 下发前撤销已确认标志，最后一次应答通过检查后才更新。七个步骤各注入拒发、应答超时、DSP 报错，21 组都能恢复。停充未确认时先重试停充 |
| 更新电流、恢复输入或使能时收到接口隔离故障或 OTG 通知 | 同步收包可能在原有检查后改变角色或故障状态 | 写入前和最后应答后都重查。隔离故障下补停充和输入挂起，切换至反向供电后不再发使能。`battery_only=1` 同时要求 `en=0 susp=1` |
| 端口类型和电压已更新，供电能力表超过 12 秒 | 限流已回到保守值，IOKit 和诊断仍能引用旧表 | `MCA_PDOS`、电压、电流及状态按相同时间窗读取。模拟 5 V／3 A 供电，IOKit 初始 15 W，供电能力过期后为 0 W，收到 5 V／2 A 的新表后为 10 W。读数指适配器能力，瞬时输入要另测 |

默认 `chg_hv=0`。可选路径的切换测试均在宿主进行。正常且已确认限流的样本只申请一次 9 V。缺少当前目标、反向供电、故障或供电能力过期均阻止申请。模拟 9 V 应答时切入 OTG，下一条命令请求回落到 5 V。未调整充电电压、电流上限或热保护阈值。

[策略测试](../../hackios-xnu-kernel/tools/tests/test-annibale-charger-policy.py)覆盖事务、通知、温区与读数有效期。[电池发布测试](../../hackios-xnu-kernel/tools/tests/test-battery-temperature.py)提供 IOKit 回放环境。本地附加回放在 `out/audit-1230/policy-review/` 的 `partial-recovery.py`、`charger-window.py`、`isolation.py`、`pdo-age.py`、`adapter-telemetry.py` 和 `role-before-hv.py`。

第九批真机用三个只在充电与基带改动上递增的临时内核，均以 `cpufreq_mhz=1800` 经 USB 临时启动。三轮分别运行 150、150 和 239 秒，保留 75、73 和 101 份样本，峰温 52.7、55.0 和 55.0 °C。系统服务在启动请求后 2.46～3.70 秒开始监听，开屏为 48.5～54.6 秒；电池 31～33 °C，电量 100% 且 `CHLS=80 hold=1`，目标与实际 `en=0`、`stop_unconf=0`、`faults=0`，USB 输入读数为 4932～5085 mV、594～962 mA，电池净电流为 0 或 -23～-12 mA。三轮均未记录充电写失败或停充未确认。

八轮累计记录 27 次 MCA 请求超时并各伴随一次迟到应答，可辨属性的 14 个时间窗末次属性全部为 `0x20004` 的 USB 输入电流读取。这 14 个窗口的末次记录中未见写请求失败。三轮的累计次数分别为 1、1 和 4，旧轮在没有充电改动时也出现过 0→1→4。超时窗口内诊断可能保留最多 12 秒的旧读数，这些点不能用于判断瞬时输入功率。八轮中 timeout 与 bad_seq 逐次配对，没有 unmatched。宿主模拟了应答进入共享队列后未被及时读取的过程，得到相同的计数。后续逐笔计时见 §7，超时和读数有效期保持不变。汇总见 `docs/progress/evidence/k90auto/audit-1230/batch09-mca-coverage.json` 与 `batch09-power-points.json`。

本轮设备满电且处于充电上限保持状态，没有覆盖低电量时的实际充电写入、停充保护或升压路径。`chg_hv` 保持默认 0，相关切换只在宿主回放中验证。

## 7. MCA 读超时的事件序（2026-12-30）

第九批八轮的 75 个样本累计 3489 次成功、27 次超时和 27 次 `bad_seq`，两者严格 1:1；`unmatch`、`dup`、`short`、`dsp_err`、`refused` 在全部样本中为零。计数变化的 14 个可辨时间窗末次失败属性都是 `0x20004` 的 USB 输入电流读取与原因 3（超时）。旧轮没有本次内核改动时也出现 0→1→2→4 与 0→2→3→4→11 的增长，最直接排除本次改动引入。

原[发送函数](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_adsp.c)发送前读一次共享队列，发送后每隔 200 微秒读一次，共 10 次。[事务层](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_charger_mca.inc)在发送函数返回后才开始计算 500 毫秒的等待期限。音频空闲且 GPR 通道已打开时，ADSP 后台线程等 IPCC 中断，亮屏时最长等 1000 毫秒。宿主重放可复现旧应答在新请求登记后被记为 `bad_seq` 的情形，见 `out/audit-1230/team/mca-timeout-sim.py`。

### 7.1 共享队列中的迟到应答

常规盘巡检至 674 秒时，超时和 `bad_seq` 均累计 7 次。可见的 4 个末次失败序号分别为 66、1372、1666、1776，均为读取 USB 输入电流，另 3 次已被后续失败覆盖。亮屏电池采样前后计数均为 1。恢复供电后锁屏前检查读到 `applied=0`，此时计数仍为 1。参数变化或定期重写时，驱动会先清除确认标志，直至本批写入全部获确认，单凭这次读取无法定位哪项写入在进行中。

保持同一常规根盘与供电设置，在内核原有收发路径增加计时。两次超时分别涉及终止电流写入和供电能力表读取，范围超出了前几轮能看到的输入电流属性。两次在等待期间都没有新的 GLINK 中断、接收轮询或 ADSP 后台循环，下一笔请求才读出返回码为 0 的旧应答。

| 序号 | 操作 | 发送函数耗时（微秒） | 等待（微秒） | 超时后至读出（微秒） | 队列未读量（B） | 应答距读位置（B） | 读出时机 |
|---|---|---:|---:|---:|---:|---:|---|
| 331 | 写入终止电流 `0x2006` | 7,948 | 501,142 | 876 | 10,048 | 1,048 | 332 号请求发送后 |
| 428 | 读取供电能力表 `0x21011` | 6,642 | 501,132 | 147 | 10,040 | 8 | 429 号请求发送前 |

队列大小 16,384 B。两次超时读取的写位置与后来取出对应应答时的写位置相同，应答均落在原有未读区间内。写入超时后按保护条件结束常规采样，收尾时实际参数与目标一致，`stop_unconf=0`、`faults=0`，电池 26°C。原始记录见 `docs/progress/evidence/k90auto/perf-1230/mca/kernel-12377-mca-probe-passive1/assess/` 的 `sample-05.txt`、`safety-final.txt` 与 `host-timing.json`。

### 7.2 IPCRTR 交付后退出接收循环

第二轮在同一内核上记录每次接收结束时的游标和退出原因。第 261、319、387 号请求均为读取 USB 输入电流，等待超时前最后 3 次退出都发生在交付 IPCRTR 包时。FastRPC 接收环满和无效帧计数均为 0。第 387 号请求在等待期间仍收到 11 次中断，接收线程又运行了 3 次，最后一次停止后仍有 12,032 B 未处理。

| 序号 | 最后一次处理前后读位置 | 写位置 | 余量（B） | 退出至超时（微秒） | 迟到（微秒） |
|---|---|---:|---:|---:|---:|
| 261 | 1,664 → 2,712 | 13,256 | 10,544 | 501,089 | 618 |
| 319 | 1,048 → 2,096 | 12,104 | 10,008 | 501,092 | 137 |
| 387 | 9,896 → 10,944 | 6,592 | 12,032 | 500,284 | 721 |

[GLINK 接收函数](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_adsp.c)与 PMIC、音频、FastRPC 共用接收队列。遇到完整 IPCRTR 包时，先更新读位置再解锁，交付给 QRTR 并释放内存，随后本应继续取包。按 XNU 12377 的实际编译参数展开，`kfree_data(ipcrtr_pkt, ipcrtr_len)` 通过 `os_ptr_load_and_erase` 清空指针。释放后再用这个指针判定本次有无包，循环会提早退出。没有后续中断时，排在同一队列里的电源应答就只能等下次轮询。

修正将退出判断移到释放之前，保留锁外分发、FastRPC 处理线程和原超时限值。[宿主测试](../../hackios-xnu-kernel/tools/tests/test-adsp-ipcrtr-sensors.py)按 XNU 的释放语义执行实际接收函数，向同一队列放入 3 个 IPCRTR 包和 1 个 280 B 电源应答。旧版一次调用未能全部交付，修正后连续存放和跨队列末端两种排列均交付完整，第二次读取没有重复交付。

| 首末采样间隔 | 请求 / 成功 / 超时 | 发送函数累计耗时（毫秒） | 发送线程 CPU（毫秒） | 另等应答（毫秒） |
|---|---:|---:|---:|---:|
| 对照 209.831 秒 | 289 / 286 / 3 | 1,077.211 | 307.527 | 1,517.123 |
| 修正 209.891 秒 | 294 / 294 / 0 | 736.812 | 41.011 | 3.924 |

两轮分别开机，普通供电，各取第 1～8 份读数的差值。修正后延长到第 12 份读数，累计 1,011 笔成功，收尾读到 1,037 笔成功，超时与迟到应答均为 0。原始记录在同批 `mca/kernel-12377-mca-detail-passive2/assess/` 和 `mca/kernel-12377-mca-advance-passive3/assess/`，复算见 `mca/detail-advance-pair.json`。接收循环在交付后继续运行，同期迭代次数从 7,350 增至 116,181。发送线程的 CPU 时间未计入后台线程处理这些消息的开销。

### 7.3 发送后由应答唤醒事务线程

接收循环修正后，原来的发送函数即使已经收到匹配应答，也会做完 10 次延时和轮询。正常供电下先测该版本，再仅去掉这 10 次轮询，保持六核、1800 MHz 上限和同一根盘。[事务层](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_charger_mca.inc)仍在发送前登记请求，发送返回后持锁检查应答，未完成时进入带截止时间的等待。收到匹配应答才可确认写入。发送前取包、申请空闲接收缓冲区和异常处理均保留。

| 屏幕与版本 | 秒 | 请求数 | 每笔发送加等待（微秒） | 每笔发送函数内 CPU（微秒） | 每笔发送函数内切换次数 | 每笔另等应答次数 |
|---|---:|---:|---:|---:|---:|---:|
| 亮屏，原轮询 | 240.013 | 331 | 2,514.27 | 133.84 | 10.31 | 0.018 |
| 亮屏，应答唤醒 | 240.248 | 336 | 1,020.12 | 41.23 | 0.006 | 1 |
| 熄屏，原轮询 | 59.742 | 84 | 2,590.04 | 189.98 | 10.15 | 0 |
| 熄屏，应答唤醒 | 59.996 | 84 | 1,266.07 | 70.32 | 0 | 1 |

两轮各 13 份快照，亮度 862 时取第 1～9 份的差值，跳过变暗中的第 10 份，亮度 5 且显示不活跃时取第 11～13 份。开机累计成功 674、680 笔，均未发现超时、错误序号或 DSP 拒绝。发送加等待按同一时钟取发送函数入口至事务确认的经过时间。CPU 仅计发送函数运行线程，未计随后等应答和接收线程。亮屏时后台接收函数的 CPU 分别占单核时间的 1.41%、1.39%。

原始数据在同批 `mca/kernel-12377-mca-service-sample1/assess/` 和 `mca/kernel-12377-mca-direct-sample2/assess/`。两端增量见 `mca/service-sample1-direct-sample2-paired.json`。[充电策略宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-charger-policy.py)在等待释放互斥锁后交付应答，核对读写成功次数、唤醒与整批参数确认。

### 7.4 停止电池测量后重新采样

测量时先写 `battery_only=1` 暂停 USB 输入，再启用 `battery_power_capture=500`。结束时依次将后者和前者写回 0。在相机回收实验 N2 的熄屏窗口后，两个开关均已归零，旧的输入暂停目标和确认值仍为 1，MCA 成功计数停在 2,551。超过 12 秒后旧的端口读数失效，诊断显示 `type_valid=0`、`vbus_mv=0`，期间外电标志仍为 1，连接和供电代际未变。约 32 秒后重新得到有效读数，随后恢复供电。

[电池线程](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_battery_wait.inc)在两个开关写入之间进入等待时，能同时看到采样结束和 USB 输入暂停。此时熄屏等待上限为 30 秒。原来的整数设置未通知已等待的线程。宿主执行相同的等待函数，在模拟时钟 550 毫秒处写入恢复命令，有无充电状态寄存器轮询两种情况下均在 30 秒处返回。真机没有记录当次等待分支的入口时刻，无法逐指令还原该次交错。

[切换输入暂停或开始定时采样](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_battery_power.inc)现在与 SMC 充电上限更新共用采样请求，先在锁内登记再唤醒。即使设置发生在进入等待之前，下次等待也能读到请求。保留 250 毫秒最小采样间隔和普通熄屏等待周期。显式请求 5 秒采样时仍按 5 秒等待。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-battery-power.py)覆盖等待中恢复、等待前更新、同值重写和定时采样。

日常盘保持相同的设置顺序。从主机发起 `battery_only=0` 到首次完整读回各项状态，时间如下。数字包含 USB 往返与两次检查间的等待，反映主机观察到的上限。

| 屏幕 | 输入暂停目标及确认值均解除，MCA 计数已更新 | USB 输入电流首次为正 | 电池电流回到 0，确认恢复 |
|---|---:|---:|---:|
| 亮屏 | 0.489 秒 | 1.980 秒 | 7.959 秒 |
| 熄屏 | 0.502 秒 | 2.024 秒 | 6.501 秒 |

两次观察均为满电、供电接通、充电上限保持状态。测量结束回到桌面时累计 2,698 次请求全部成功，电池 25°C。原始恢复序列见 `docs/progress/evidence/k90auto/perf-1230/` 下的 `g56-compare/kernel-12377-g56-rx-n-power2/assess/gauge-off.log` 和 `daily/kernel-12377-db30-dual-charger-bb-bgra-vnode-stream-wake-perf1230-bulk/assess/wake-latency.json`。
