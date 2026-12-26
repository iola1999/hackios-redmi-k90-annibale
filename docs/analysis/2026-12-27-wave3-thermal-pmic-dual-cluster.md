# Wave 3 温控、PMIC ADC5 与双簇调度预研及实现准备（2026-12-27）

本分析承接 [温控与 CLPC 设计](../plan/2026-12-20-thermal-clpc-design.md) 及 [双簇调度设计](../plan/2026-12-20-cpu-cluster-scheduling-design.md)，覆盖 Wave 3 三项主线：T2b 原版 `com.apple.thermalmonitord` 静态安全核查、T3 PMIC `TEMP_ALARM_LITE` 与 SPMI ADC5 Gen3/Gen4 引擎实现，以及 D1b/D2 `ANNIBALE_DUAL_CLUSTER=1` 隔离构建准备。所有检查均基于 23G90 原版二进制、K90 合并 DTS（`docs/analysis/data/annibale.dts.gz`）、SM8750 上游 Linux 内核 `6028f47f` 及本地 XNU 12377 源码树实测。

## 1. T2b `com.apple.thermalmonitord` 静态安全核查

### 1.1 `Tarc` HID 回退与 `AnnibaleSMC` 契约

反汇编 23G90 `usr/libexec/thermalmonitord`（163 个类、1167 个方法，所有地址均为未滑移虚拟地址）确认以下调用链：

- `-[SensorDispatcherHelper init]`（`0x10004de24`）匹配 `"AppleSMCSensorDispatcher"`。K90 未发布该服务时，在 `0x10004dedc` 记录 `<Notice> AppleSMCSensorDispatcher not enabled on this device`，保持 `_connect = 0`、`_keyDict = NULL` 正常返回。
- `-[SensorDispatcherHelper readKeysFromSensorDispatcher]`（`0x100001f58`）检测 `_connect == 0` 直接返回；`-[SensorDispatcherHelper getValueFromSMCForKey:]`（`0x10000320c`）与 `getTemperatureFromSMCForKey:`（`0x100002a60`）在 `_keyDict == NULL` 时返回 `-1`。
- `-[HidSensors getHIDSensorDict]`（`0x1000022e8..0x100002370`）收到 `-1` 后进入 HID 分支，调用 `IOHIDServiceClientCopyEvent(service, 15, 0, 0)` 并读取 `IOHIDEventGetFloatValue(event, 0x000f0000)`，直接消费 Wave 2 `input26_thermal.inc` 注册的 `Tarc` 服务，无需改动 `AnnibaleSMC.cpp`。
- `-[SensorExchangeHelper writeSMCExchangeDataForGroup:withData:]`（`0x1000082a0..0x1000084b0`）向 `AppleSMC` 发送 `0xA8` 字节 `SMCParamStruct`（selector 2、`cmd=6`）。现有 `AnnibaleSMC.cpp` 返回 `kIOReturnSuccess` 与状态码 `0x84`（`kSMCKeyNotFound`），调用方记录日志、清状态位并正常返回，无崩溃或重试死循环。

### 1.2 退出、休眠、背光与充电副作用边界

对 `thermalmonitord` 全部导入桩及 `V57AP-Info.plist` 做全量交叉引用核查：

| 检查项 | 静态定位 | K90（V57AP 配置）实际行为 |
|---|---|---|
| `_exit` 调用点 | 全二进制仅 1 处：`main()` 末尾 `0x100030ca4`（`exit(0)`） | 缺失 `AppleCLPC`/`ApplePPM`/`AppleSMCSensorDispatcher`/`AppleARMBacklight` 时均不退出，不会触发 `KeepAlive.SuccessfulExit=false` 重启循环 |
| `_IOPMSleepSystem` 调用点 | 全二进制仅 1 处：`0x100034134`，仅由 `0x1000059f0` 在命中 `sleepTarget` 时调用 | `V57AP-Info.plist` 未定义 `sleepTarget` 与 `trapTarget`，无意外睡眠或 thermal trap 触发路径 |
| 背光限制 | `-[BackLightCCSingle findBacklightServices]`（`0x10003cd2c`）匹配 `"AppleARMBacklight"`；`-[BackLightCC setBrightnessKey:value:]`（`0x10003bea8`）经 `BrightnessSystemClient` 写属性 | `V57AP-Info.plist` 的 `backlightComponentControl.BacklightBrightness` 仅含单条 `{down: 97, level: 100, up: 101}`，常温下不压暗背光 |
| 充电限制 | `PowerSourceCC`（`0x100046f78`）按 `ChargeLimitTable` / `dtCharger` 决策 | `V57AP-Info.plist` 不含 `ChargeLimitTable` 与 `dtCharger`，不干扰充电策略 |
| 压力通知 | `-[NotificationManager updateThermalPressureLevelNotification:shouldForceThermalPressure:]`（`0x100017bfc`）发布 `com.apple.system.thermalpressurelevel` | 基于 `DieTempHS`（目标 90 °C，`kp=-0.97`，`ki=-0.15`，`ts=5`）按 `Tarc` 真实温度输出 0/10/20/30/40/50 压力等级 |

### 1.3 T2b 启用方案与低电量模式流畅度核对

- **T2b 打包入口（已集成，缺省关闭）**：按 [温控设计 §3.4](../plan/2026-12-20-thermal-clpc-design.md#34-作业与打包) 在 `tools/k90auto/package.py` 与 `hackios-xnu-userland/userland/build.sh` 新增 `THERMALMONITORD=0` 开关。设为 `1` 时，两条入口显式向 `mkjobs.py --rest` 传入 `com.apple.thermalmonitord`，保留原版 `KeepAlive.SuccessfulExit=false`、`LaunchEvents` 与两个 Mach 服务，不改动 `DENY`；已由 `userland/test_mkjobs.py` 覆盖默认阻断与显式保留两类行为。
- **低电量模式与常规模式流畅度对比**：社区反馈（`BV1RnCbzYETU`）指出开启低电量模式比常规模式更跟手。Wave 2 之前的常规模式在 120 Hz 下因 `RUSH_TICK_MS=4` 导致大核 30 s 内反复触发 13 次 95～102.4 °C 强切与 240 ms 急升回弹，而低电量模式将刷新率降至 60 Hz 避开了热切墙。Wave 2 热保护修复上机后，需在同负载下对比常规模式与低电量模式的 `thermal-domain` 限频时长与帧间隔尾部。

## 2. T3 PMIC `TEMP_ALARM_LITE` 与 SPMI ADC5 Gen3/Gen4

### 2.1 K90 DTS 通道表与共享 SPMI 锁边界

核对 K90 合并 DTS `vadc@9000`（L12937–13179）、`pmih010x-temp-alarm-lite@c00`（L12438–12446）与 `spmi@c42d000`（L11661–11675），确认全部 13 路热传感器通道、SDAM0/SDAM1 基址（`PPID 0x090`/`0x091`）及 PMIC LITE 基址（`PPID 0x70c`）：

- **PMIC LITE（`0x70c`，只读）**：校验 `TYPE=0x09`、`SUBTYPE=0xC0`，解码 `+0x10 bit0` 告警中断、`+0x46 bit7` `FORCE_ENABLE`、`+0x50[3:2]` 告警阈值（115/125/135/145 °C）与 `+0x51[3:2]` 关断阈值（135/145/160/175 °C）。
- **ADC5 Gen3/Gen4 通道与跨方向消费者**：显示背光板温保护（`pm8550_display_therm`，`0x149`，Gen3）、充电双 NTC 与充电芯片结温（`pmih010x_usb_therm` `0x747` Gen4、`pm8550_conn_therm2` `0x14b` Gen3、`pmk8550_charger_therm0` `0x46` Gen3、`pmih010x_quiet_therm` `0x74a` Gen4、`pmih010x_chg_temp` `0x710` Gen4）、PMIC 结温（`pmih010x_lite_die_temp`，`0x718`，Gen4 绝对校准）及 XO/CPU/Flash/Wi-Fi/PA 板温共 13 路。
- **共享 SPMI v7 仲裁锁契约**：现有 `annibale_spmi_lock()`（`annibale_buttons.c` 导出、被电池/闪光灯/马达/相机/UFS/PCIe 共用）为自旋锁，仅保护单次 1～7 字节 SPMI 总线传输。ADC5 转换线程在跨传输握手、100 µs HS 轮询与 50 ms EOC 等待期间必须持独立可睡眠互斥锁，严禁持自旋锁睡眠。

### 2.2 已交付的独立内核头与宿主测试

- `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_pmic_adc5.h`：纯 C11 头文件，包含 PMIC LITE 只读解码器、13 路 K90 通道表、上游 SM8750 `6028f47f` 精确 `adcmap7_100k`（168 点，保留 1024/°C 原始表值待实机同通道核对）、`adcmap7_die_temp`（12 点）与 `pm7_chg_temp`（`0x710`）换算函数（越界、零分母、Gen3 `0x8000` 及 `> 0x7fff` 均拒收），以及 SDAM0 通道 0 即时转换状态机（写前强制核验 `sdam_owner == 0`，检测残留外部 EOC/故障即隔离槽位且不清除他人状态，7 字节读改写保留未用位，清理失败或超时自动隔离，返回单调 `completed_at` 且失败清零）。
- `hackios-xnu-kernel/xnu/files/bsd/sys/annibale_spmi_adc5.h` 与 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_spmi_adc5.c`：共享运行时驱动与公共头文件（`pmic_adc5=0` 缺省零 MMIO；`pmic_adc5=1` 纯只读探测 `0x70c` PMIC LITE、`0x090`/`0x091` SDAM0/1 与 `0x190` PM8550 GPIO9 `STATUS1`/`MODE_CTL`/`EN_CTL` 并缓存至只读 `kern.annibale.pmic_adc5_probe`；`pmic_adc5=2` 仅在 `owner == 0` 时映射写窗口并由可睡眠互斥锁 `adc5_sdam_mtx` 串行化 `annibale_adc5_read()`，每笔传输内短持 `annibale_spmi_lock()`）。
- `hackios-xnu-kernel/tools/tests/test-annibale-pmic-adc5.py`：ASan+UBSan 宿主回归，覆盖全部 4×4 PMIC LITE 阈值与错 subtype、Gen3/Gen4 同原码换算、`0x2000 → 100000 Ω → 25600`、`629300 µV → 40000 m°C`、负温、端点越界、非 AP 所有者零写入拒收、残留 EOC 不覆盖与隔离、转换故障/超时/清理失败隔离，以及 `annibale_spmi_adc5.c` 完整 SPMI v7 仲裁器回放（含自旋锁绝不跨睡眠持有与 `0x190` GPIO9 只读探测）。
- **内核集成与上机顺序（已集成，缺省关闭）**：`annibale_spmi_adc5.c` 已加入 `xnu26/patches/04-bsd%conf%files.patch` 并在 `annibale_cpufreq_init()` 入口调用 `annibale_spmi_adc5_init()`。缺省 `pmic_adc5=0` 零 MMIO；上机先以 `pmic_adc5=1` 只读核查 `0x70c`、`0x090`/`0x091` `owner == 0` 与 `0x190` GPIO9，仅在确认独占后启用 `pmic_adc5=2` 主动转换并与 Android 原厂读数比对缩放。

## 3. D1b/D2 `ANNIBALE_DUAL_CLUSTER=1` 隔离构建验证

- **全量真实 XNU 12377 语法检查**：在 `MAX_CPU_CLUSTERS=2`、`__ARM_AMP__=1` 下对 `osfmk/` 与 `iokit/` 共 17 个核心编译单元（`arm_init`、`model_dep`、`cpu`、`machine_routines`、`machine_routines_common`、`psci_smp`、`processor`、`thread_group`、`thread`、`sched_prim`、`sched_common`、`sched_average`、`sched_amp`、`sched_clutch`、`sched_dualq`、`sched_rt`、`GenericARMPE`）执行真实 Clang 语法检查（保留原生告警），结果 **17/17 `rc=0`**、0 条 AMP/Edge 新增告警。
- **补丁与隔离构建集成（已集成，缺省关闭）**：已将 `#ifdef ANNIBALE_DUAL_CLUSTER` 条件块合入 `xnu26/patches/{71,42,106}` 及对应 `xnu-src/` 文件，并在 `xnu26/build-macos.sh` 支持 `ANNIBALE_DUAL_CLUSTER=1` 自动隔离至 `BUILD/obj-dual`，保持缺省单簇路径不变。
- **真实 XNU 12377 集成校验**：`hackios-xnu-kernel/tools/tests/test-annibale-dual-cluster-prep.py` 验证 `xnu26/patches/{04,71,42,106}` 可干净应用于基线，直接编译真实 `machine_routines.c` 与 `sched_clutch.c`（单簇默认与 `-DANNIBALE_DUAL_CLUSTER=1` 均 `rc=0`、零新增告警），并核对双簇宏展开（`MAX_CPU_CLUSTERS=2`、`__ARM_AMP__=1`、`MAX_PSETS=MAX_CPU_CLUSTERS`、`CONFIG_SCHED_EDGE=1`）；后续按 [双簇调度设计 §5](../plan/2026-12-20-cpu-cluster-scheduling-design.md#5-实施与验收) 分批开展真机 D2/D3 对照。

## 4. Wave 2 真机实测数据（`12377-w2a`）与后续修正

- **热控与 `Tarc`**：`12377-w2a` 真机确认 `input26: Tarc service registered (89.9 C)`、`unmet_ms=0`、`set_fail=0`、`hottest` 无截断（高压 4K 软编窗 28 仅 2/708 tick / 102 ms 触及 102.7 °C）。
- **P12 TSENS TM 只读快照**：`kern.annibale.tsens_diag` 读回 `seq=4 g0/g1/g2(trdy=0 en=0 cs=0 cm=0xffff us=0 um=0xffffffff crit=204.7..204.7C)`，确认 3 组共 28 路 HLOS TSENS TM 均处于复位默认态，未由固件预置 HLOS 临界阈值或使能中断。
- **D0 调度分布**：`kern.annibale.sched_stats` 读回 `cpus=6 rec=0x3a c0(csw=1733992 ui=33081ms bg=18217ms) c1(csw=1275228 ui=20186ms bg=6234ms)`，显示单簇停泊模式下大核仍承担 42.4% 上下文切换与 23.6% 后台/工具时长（占全系统 BG/UT 的 25.5%），构成 D1b/D2 隔离试验的实测依据。
- **域 1 停泊期 SCMI GET 修正**：真机显示域 1 停泊断电时 CPUCP 对 `PERF_LEVEL_GET` 返回 `SCMI_FW_INVALID_PARAM (-2)`（窗 4 `get=0/44 rb=99/0 err=-2`），同时 `PERF_LEVEL_SET` 全部成功。Wave 3 在 `annibale_cpufreq.c` Pass 3 中对 `park_parked(d) && !pending_protective` 跳过常规观测 GET（保留 `!accepted_valid` 校验 GET），消除停泊期无意义 CPUCP 唤醒与误报失败计数，并已在 `test-annibale-cpufreq.py` 增加回归验证。
