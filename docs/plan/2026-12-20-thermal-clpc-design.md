# K90 温控、调频与热保护详细设计（P10／P11／P12，2026-12-20）

跟进：`P10`、`P11`、`P12`（[外设与电源待办](../backlog/platform.md)）。适用版本：REDMI K90（SM8750，`annibale`），XNU 12377（`k90-port`），原版 iOS 26.6.2（`23G90`，iPhone18,3／V57AP，arm64e）。文档性质：静态分析与实现设计，未修改内核或用户态代码。

## 1. 目标、边界与结论

### 1.1 目标

本设计把三件事分开实现，避免把温度输入、热压力状态和频率执行混在一条路径里。

- **P10 输入**：让原版 `thermalmonitord` 在 K90 上收到真实温度，按 V57AP 配置计算热压力，并发布原生热通知。
- **P10 动作**：把 `thermalmonitord` 的 CPU／GPU／package 功耗上限接到现有 SCMI 与 GPU HFI 执行器，先提供可验证的通知桥，再补原版 `AppleCLPC` 用户客户端。
- **P11 调频**：把负载请求、热上限、实际下发三量分开记录，补运行期频率回读、线程组放置和 GPU 实际档位回读。
- **P12 热保护**：核对 TSENS 硬件 critical、LMh、PMIC 关断和 GPU ACD，先把只读读数与阈值取全，再决定是否启用更高温动作。

### 1.2 设计原则

1. **执行器唯一**：SCMI `PERF_LEVEL_SET` 和 GPU HFI speed vote 只由内核发出；`thermalmonitord`、通知桥和未来的 `AppleCLPC` 只提供上限，不直接写时钟寄存器。
2. **上限只能降低**：外部热上限与本地 TSENS、电池温度、启动参数上限取最小值；外部上限不能抬高本地保护。
3. **输入用真实硬件**：`Tarc` 由 TSENS 组最大值合成，`TN0n` 取 PMIC ADC 的 `pm8550_flash_therm`；没有有效读数时停止上报，不填固定值。
4. **原生契约优先**：输入走 `thermalmonitord` 已声明的 IOHID 服务；动作先走热压力通知桥，再补 `AppleCLPC` 策略客户端，避免长期停留在用户态改写。
5. **每步可观测**：新增上限来源、运行期回读、传感器有效性、ACD 表和硬件 critical 读数都进入 30 秒窗口或独立 trace，单次异常可从日志定位。

### 1.3 结论摘要

| 项目 | 当前状态 | 本设计的目标状态 | 主要依据 |
|---|---|---|---|
| P10 输入 | `thermalmonitord` 在 `mkjobs.py` 的 `DENY` 中；无 `Tarc`／`TN0n` 服务 | input26 注册 `(0xff00,5)` 温度服务，`thermalmonitord` 收到 type 15 事件并发布压力 0／10／20／30／40／50 | V57AP plist、`-[HidSensors createHIDEventSystemObject]`、`sub_1000109A0` |
| P10 动作 | 只有本地 TSENS／电池限频；无 `AppleCLPC`、`ApplePPM` | 阶段 A 由热压力通知桥写内核上限；阶段 B 实现 `AppleCLPC` 策略子集，承接 `setPowerTarget:toTargetWatts:withReasonCode:error:` | `MitigationController` 方法表、`CLPCPolicyInterface` 导出、thermalmonitord entitlement |
| P11 调频 | `VERSION_7` 只接 `work_interval_notify` 与 `state_update`；`PERF_LEVEL_GET` 只在开机调用 | `VERSION_8` 接入线程组与 work interval 控制；每 500 ms 回读 SCMI 档位；三量分离 | `machine_routines.h`、`annibale_cpufreq.c` |
| P12 热保护 | 只用 TSENS 状态字做 90／82／95 °C 软限频；GPU 未发 ACD 表 | 只读核对 TSENS critical、LMh、PMIC、ACD；ACD 按 bin 0xe8 表下发 | `annibale.dts.gz`、Linux `tsens.h`、Linux `a6xx_hfi.h` |

状态说明：`✅ 通过/已完成`、`❌ 失败/不可行`、`⚠️ 有风险/需注意`、`🔍 未验证/待确认`。

## 2. 现有实现与实测基线

### 2.1 代码位置

| 模块 | 现有入口 | 当前职责 | 本设计是否修改 |
|---|---|---|---|
| CPU 调频与温控 | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_cpufreq.c` | SCMI 域 0／1 选档、触摸提升、work interval 提升、TSENS 步进限制、电池 42／45 °C 限制、30 秒统计 | 修改 |
| GPU 调频与温控 | `hackios-xnu-kernel/xnu/files/bsd/dev/adreno8/adreno8_hfi.c` | HFI speed vote、GPU 负载、触摸与 work interval、GPU TSENS 90／85／95 °C、电池限制 | 修改 |
| GPU 时钟与 GMU | `adreno8_clock.c`、`adreno8_cx.c`、`adreno8_gmu.c` | GMU／HUB 时钟、CX 电源、GMU 启动与状态 | 只读核对 |
| SMC 桩 | `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleSMC.cpp` | 只回答 AppleSMC 键不存在；没有 `AppleSMCSensorDispatcher` | 可选扩展 |
| HID 服务 | `hackios-xnu-userland/userland/src/services/input26_service.c` | 触摸、按键、ALS、接近；`IOHIDVirtualServiceClientCreateWithCallbacks` | 增加温度服务 |
| 作业过滤 | `hackios-xnu-userland/userland/mkjobs.py` | `thermalmonitord` 在 `DENY` | 放行并加断言 |
| 系统配置 | `hackios-xnu-userland/ios26/rootfs/System/Library/ThermalMonitor/V57AP-Info.plist` | 传感器表、热压力表、背光与 package 参数 | 只读 |

### 2.2 2026-12-15 实测基线

| 配置 | 单核 | 多核 | 功耗均值／峰值 | 大核最高温／限频次数 | 中核最高温／限频次数 |
|---|---:|---:|---:|---:|---:|
| 旧策略 `cpus=4`、`70/65/75 °C`、3072 MHz | 912 | 2243 | 4.62 W／10.10 W | 78.3 °C／37 | 69.4 °C／0 |
| 新策略 `cpus=4`、`90/82/95 °C`、4320／3532 MHz | 1042 | 2505 | 6.33 W／9.00 W | 103.1 °C／63 | 95.0 °C／9 |
| 新策略 `cpus=7`、`90/82/95 °C`、4320／3532 MHz | 1029 | 3236 | 6.21 W／10.86 W | 103.5 °C／103 | 96.5 °C／32 |

实测同时确认：SCMI 满频档可用，`SCMI refused` 为 0；95 °C 硬切后回到 4320 MHz 约需 3 秒；单核任务在大核与中核之间迁移；GPU 在 95 °C 硬切至速度 1。以上数据作为本设计的回归基线。

### 2.3 当前缺口

| 缺口 | 影响 | 本设计中的处理 |
|---|---|---|
| `thermalmonitord` 无温度服务 | 系统收不到热压力，界面与后台无法按热状态降级 | 第 3 节增加 `Tarc`／`TN0n` HID 服务并放行作业 |
| 无 `AppleCLPC` 策略接口 | `thermalmonitord` 的 CPU／GPU／package 上限全部落空 | 第 4 节先做通知桥，再实现 `AppleCLPC` 子集 |
| 无运行期 SCMI 回读 | 只能看到请求档位，无法判断固件是否限频 | 第 5 节每 500 ms 回读并记录差异 |
| 无线程组放置 | 单核任务跨簇迁移，UI 线程可能落在中核 | 第 5 节接 `VERSION_8` 线程组回调与 `preferred_psets_set` |
| GPU 未发 ACD 表 | 389 MHz 以上档位没有自适应时钟分布 | 第 6 节按 bin 0xe8 生成 ACD 表 |
| 硬件 critical 未核对 | 105 °C 以上行为未知 | 第 6 节先做只读探针，再决定动作 |

## 3. P10 输入层设计

### 3.1 `thermalmonitord` 的 23G90 契约

V57AP 配置路径为 `/System/Library/ThermalMonitor/V57AP-Info.plist`。`thermalMonitor_init` 读取 `hw.model` 拼接该路径，`createNewProduct:` 以 `0x49395` 命中 `tm419884bb6ddcc8e81d56fee1c3529b9c`，主要沿用 `CommonProduct` 的表驱动逻辑。

关键配置值：

- `usesSMCSensorExchange=1`、`usesACSK=1`、`monitorsCameraSensors=1`、`needsContextualClamp=1`、`needsPowerZoneTelemetry=1`。
- `hotspots` 只有 `DieTempHS`，目标 90，PI 参数 `kp=-0.97`、`ki=-0.15`、`ts=5`。
- package 决策树 `maxLIs=[101,99,0]`。
- backlight 控制 `{up=101, down=97, level=100}`。

温度输入表的前两项：

| 配置 matchName | 4CC | 类型 | 语义 | K90 对应 |
|---|---|---|---|---|
| `Tarc` | `Tarc` | 非 synth，`zETM[1]`，`filterParams=30` | 主热输入 | TSENS 组最大值 |
| `NAND CH0 temp` | `TN0n` | 非 synth，`zETM[26]`，`infoOnly=1` | 只记录 | `pm8550_flash_therm` |

`-[HidSensors createHIDEventSystemObject]` 在 `0x100010d7c` 创建 `IOHIDEventSystemClient`，匹配三组 `(PrimaryUsagePage, PrimaryUsage)`：`(0xff00,5)`、`(0xff08,1)`、`(0x20,49)`。`sub_1000109A0` 读取服务的 `Product` 与 `LocationID`：`Product` 等于 `matchName`，或 4 字节 `matchName` 转成四字符码后等于 `LocationID`，即命中。命中后可按 `callbackInterval` 设置 `ReportInterval`。

普通温度事件类型为 15，字段 `0x000f0000`，浮点值乘 100 变 centi-°C。`getHIDSensorDict` 先查 `SensorDispatcherHelper` 的 SMC 值；SMC 返回 -1 时回退到 `IOHIDServiceClientCopyEvent`，返回 -12800 时记录错误并丢弃，不回退。

`SensorDispatcherHelper` 匹配 IOKit 服务 `AppleSMCSensorDispatcher`：selector 0 读数量，selector 1 读 15 个 4CC，selector 2 读 15 个温度值，selector 3 写最多 5 组键。V57 的 dispatcher 键表只有 `mTPL`／`mTLL`／`mETW`，不含 `Tarc`，因此 `Tarc` 必须走 IOHID 回退。

### 3.2 K90 温度源映射

`Tarc` 采用三个 TSENS 组的最大值，不引入新的采样线程。`annibale_cpufreq.c` 的 governor 每 50 ms 读取；`kern.annibale.thermal_input` 的读取处理也调用同一个函数按需取当前值：

| 组 | TSENS 基址 | 传感器编号 | 用途 |
|---|---|---|---|
| cluster 0 | `0x0c228000` | 1～14 | 6 个中核与簇缓存 |
| cluster 1 | `0x0c229000` | 1～6 | 2 个大核与簇缓存 |
| GPU | `0x0c22a000` | 1～8 | GPU 与相关热点 |

每个传感器的状态字地址为 `0xa0 + 4*n`，bit 21 为 `VALID`，低 12 位为带符号的 0.1 °C。读数超过 `TSENS_STALE_MS=200` 未更新时不再参与最大值；该策略沿用现有实现。

`TN0n` 取 PMIC ADC 的 `pm8550_flash_therm`，DTS 通道 `reg=<0x145>`，`qcom,ratiometric`，`qcom,hw-settle-time=<0xc8>`，`qcom,pre-scaling=<1 1>`，`qcom,adc-tm-type=<1>`。如果第一版不实现 SPMI ADC，可先只注册 `Tarc`，把 `TN0n` 留空。V57 配置还列了 8 个 `synthSensor=true` 的相机 die 传感器，它们是否参与控制循环、缺失时是否阻断尚未验证；首版只提供 `Tarc`／`TN0n`，放行后按日志确认。

可复用的板级 ADC 通道如下，单位换算按 `spmi-adc5-gen3` 的 ratiometric 公式执行，实现前先用原厂 Android 同通道读数对照：

| 通道 | reg | 标签 | 建议用途 |
|---|---:|---|---|
| `pmk8550_xo_therm` | `0x44` | xo-therm | 板级参考，对应 `xo-therm` 温区 |
| `pm8550_cpu_therm` | `0x144` | CPU 附近 | CPU 板温 |
| `pm8550_flash_therm` | `0x145` | 闪光灯附近 | `TN0n` |
| `pm8550_wifi_therm` | `0x146` | Wi-Fi 附近 | Wi-Fi 热状态 |
| `pm8550_display_therm` | `0x147` | 显示附近 | 背光与面板热状态 |
| `pm8550_pa_therm1` | `0x148` | PA1 | 射频热状态 |
| `pm8550_conn_therm2` | `0x149` | 连接器 | 充电与接口热状态 |
| `pmih010x_quiet_therm` | 见 DTS | 电池附近 | 电池与壳温参考 |
| `pmih010x_pa_therm2` | 见 DTS | PA2 | 射频热状态 |
| `pmk8550_charger_therm0` | 见 DTS | 充电器 | 充电热状态 |

K90 的相机 die 温度在 TSENS／vadc 中没有直接等价来源。相机 `synth` 项保持缺失，不用主板温度代替。

### 3.3 input26 温度服务实现

在 `input26_service.c` 增加一个温度服务状态，复用现有 `struct service` 与虚拟服务回调。服务注册参数如下：

| 属性 | 值 |
|---|---|
| `PrimaryUsagePage` | `0xff00` |
| `PrimaryUsage` | `5` |
| `DeviceUsagePage` / `DeviceUsage` | `0xff00` / `5` |
| `DeviceUsagePairs` | 一组 `{0xff00,5}` |
| `Built-In` | `true` |
| `Product` | `Tarc` |
| `Transport` | `SPI`，与现有 ALS／接近服务一致 |
| `Manufacturer` | `annibale` |

`TN0n` 使用同一 page／usage，`Product` 填 `NAND CH0 temp`。`thermalmonitord` 可以按 `Product` 命中，不要求 `LocationID`。两个服务都用 `make_service_ext(..., display=false, require_open=false)` 注册；`thermalmonitord` 启动晚于 input26 时，服务仍在，`DeviceOpenedByEventSystem` 到达后再派发。

事件构造方式：

1. 增加私有声明 `IOHIDEventRef IOHIDEventCreate(CFAllocatorRef, uint64_t, uint32_t, uint32_t)`。
2. `create_temperature_event()` 用 `IOHIDEventCreate(NULL, timestamp, 15, 0)` 创建 type 15 事件。
3. 用 `IOHIDEventSetFloatValue(event, FIELD_TEMPERATURE, celsius)` 写入摄氏温度，`FIELD_TEMPERATURE` 定义为 `0x000f0000`。
4. 用 `IOHIDEventSetIntegerValue(event, FIELD_IS_BUILT_IN, 1)` 标记内置传感器。
5. 通过 `IOHIDVirtualServiceClientDispatchEvent(service, event)` 派发；派发后 `CFRelease(event)`。

扩展 `struct service`，每个温度服务保存自己的缓存：

```c
_Atomic int32_t temperature_centi;
_Atomic uint64_t temperature_at;
_Atomic uint32_t interval_ms;          /* 0: use the 1000 ms default */
```

模块级只保留两个服务引用：

```c
static IOHIDServiceClientRef tarc_service, tn0n_service;
```

`make_service_ext()` 在 `page==0xff00 && usage==5` 时把 `sensor_event_type` 设为 `HID_EVENT_TYPE_TEMPERATURE`（新增定义 15），`interval_ms` 初始为 1000。`service_set_property()` 遇到 `ReportInterval` 时用 `CFNumberGetValue` 读出整数，限制到 250～5000 ms 后写入 `interval_ms`；`DeviceOpenedByEventSystem` 的现有 `opened` 原子变量继续作为派发开关。`service_copy_event()` 增加 type 15 分支：

```c
if (type == HID_EVENT_TYPE_TEMPERATURE && srv->sensor_event_type == HID_EVENT_TYPE_TEMPERATURE) {
    uint64_t at = atomic_load(&srv->temperature_at);
    int32_t centi = atomic_load(&srv->temperature_centi);
    return at != 0 ? create_temperature_event(at, centi / 100.0) : NULL;
}
```

温度来源使用新的只读 sysctl `kern.annibale.thermal_input`，结构为：

```c
struct annibale_thermal_input_v1 {
    uint64_t tarc_at;
    uint64_t tn0n_at;
    int32_t tarc_centi;
    int32_t tn0n_centi;
    uint32_t valid_mask;                /* bit 0: Tarc, bit 1: TN0n */
    uint32_t reserved;
};
```

读取时由 `annibale_thermal.c` 调用导出的 `annibale_cpufreq_thermal_input(struct annibale_thermal_input_v1 *out)` 取得 TSENS 组最大值（内部对 cluster 0／1／GPU 各调用一次 `tsens_hottest`），并调用 `annibale_pmic_temperature()` 取得 `pm8550_flash_therm`。`cpufreq` 未初始化时 `valid_mask` 为 0，input26 记录 `thermal input unavailable` 并且不注册 `Tarc`。日常载荷默认包含 `cpufreq=1`，该依赖已在启动参数中满足。

派发规则：

- 每 100 ms 用 `sysctlbyname("kern.annibale.thermal_input", ...)` 读取一次；`Tarc` 变化达到 0.25 °C 或距上次派发满 `interval_ms` 时发送一次。采样周期小于 TSENS 的 200 ms 缓存窗口，避免状态字翻转时误判 stale。
- `TN0n` 按自己的 `interval_ms`（默认 1000 ms）发送，值不变也发送，满足 `infoOnly` 记录。
- 每次采样先更新 `srv->temperature_centi` 与 `srv->temperature_at`，再派发事件；`copyEvent` 与推事件看到同一份值。
- 读数无效时，`Tarc` 继续使用最近 500 ms 内的缓存值；超过 500 ms 没有有效值则把 `temperature_at` 清零并停止派发，只在进入 stale 时输出一行 `input26: Tarc stale, no event`。
- 服务在 `DeviceOpenedByEventSystem` 为真后才开始派发；`thermalmonitord` 未打开时只缓存，不发送。
- `ReportInterval` 属性继续写入 `srv->properties`，`copyProperty` 原样返回；实际派发间隔取 `clamp(ReportInterval, 250, 5000)`。
- 注册顺序为 `Tarc` 先、`TN0n` 后；任一服务注册失败只记录并继续，不退出整个 input26。

温度服务不参与触摸、ALS、接近的队列；在 `sensor_queue` 上增加一个 250 ms 的 `dispatch_source_t` 定时器，避免与 HID 回调队列互相阻塞。该队列已经由 `707e95f` 拆分，温度采样直接复用。`HID_EVENT_TYPE_TEMPERATURE` 与 `FIELD_TEMPERATURE`（`0x000f0000`）加在现有常量区。

### 3.4 `AppleSMCSensorDispatcher` 可选实现

第一版不实现 dispatcher 也能让 `thermalmonitord` 通过 IOHID 回退取得 `Tarc`。如果后续需要原生 SMC 交换，按以下契约补：

- 新 IOKit 服务类 `AppleSMCSensorDispatcher`，匹配设备树 `smc-tempsensor` 节点。
- user client 类 `AppleSMCSensorDispatcherUserClient`，打开需要 entitlement `com.apple.private.smcsensor.user-access`。
- selector 0：返回 scalar 数量，最多 15。
- selector 1：输出 60 字节键表，每 4 字节一个大端 4CC。
- selector 2：输出 60 字节值表，读失败写 sentinel `-12700`。
- selector 3：输入 88 字节，`count<=5`，每组 `{u32 key, 4 字节保留, 8 字节数据}`；只写属性位 `0x40` 的可写键。
- 先发布 `mTPL`、`mTLL`、`mETW` 三个键；`Tarc` 仍走 IOHID。

### 3.5 启动、权限与作业过滤

`thermalmonitord` 的 LaunchDaemon 为 `com.apple.thermalmonitord.plist`，没有 `UserName`，以 root 运行，`KeepAlive.SuccessfulExit=false`，带 `temporary-sandbox` 与 `platform-application`。entitlements 已包含：

- `com.apple.private.clpc.policy`、`com.apple.private.clpc.seeding`
- `com.apple.private.ppm.superclient`
- `com.apple.private.smcsensor.user-access`
- `com.apple.private.applesmc.user-access`
- `com.apple.private.hid.client.event-monitor`
- IOKit 用户客户端 `AppleCLPCUserClient`、`ApplePPMUserClient`、`AppleSMCSensorDispatcherUserClient`、`ApplePMPThermalUserClient`

因此动作层可以直接走原版服务，不需要给 `thermalmonitord` 增加权限。

`mkjobs.py` 的 `DENY` 当前包含 `thermalmonitord`。第一版把它移出 `DENY`，并在现有 `DENY` 断言块（`ALLOW` 过滤之前）增加：

```python
assert 'thermalmonitord' not in DENY, "thermalmonitord must not be in DENY"
```

同时确认 input26 的作业在 `thermalmonitord` 之前或按需启动；如果 `thermalmonitord` 首次扫描时 input26 尚未注册，`thermalmonitord` 会按 `callbackInterval` 重试，日志中应看到后续匹配成功。

### 3.6 输入层验收

宿主检查：

- `python3 hackios-xnu-userland/tools/tests/test-input26-temperature.py`：用生产服务属性构造 `Tarc`／`TN0n`，核对 usage pair、Product、`copyEvent` 的 type 15 与字段 `0x000f0000`、浮点值、`ReportInterval` 上限与失效停止派发。
- 现有 `test-input26-proximity.py` 与 ALS 回归继续通过。

真机检查：

- 启动后运行 `launchctl print system/com.apple.thermalmonitord`，确认进程存在且没有 crash loop。
- 内核日志与 `thermalmonitord` 日志应出现 `(0xff00,5)` 匹配成功，以及 `Tarc` 的 type 15 温度事件；另外两组 usage 没有服务时不应阻断。
- `notifyutil -g com.apple.system.thermalpressurelevel` 读取压力值；镜像没有 `notifyutil` 时读 `sysctl kern.annibale.thermal_pressure_level`。在相机或 Geekbench 负载下应看到压力从 0 升到 10／20／30，停止负载后回落。
- 连续运行 10 分钟，`thermalmonitord` 不重启，`input26` 不出现 HID reset。

## 4. P10 动作层设计

### 4.1 原生动作链

`MitigationController` 的 `setCPUPowerCeiling:fromDecisionSource:`（`0x1000030bc`）、`setGPUPowerCeiling:fromDecisionSource:`（`0x100003170`）和 `setPackagePowerCeiling:fromDecisionSource:`（`0x100032aa4`）只把整数写入对象内的数组，实际执行在后续 `tryTakeAction`。

`thermalmonitord` 链接 `PerformanceControlKit`，导入 `CLPCPolicyInterface`。该类的关键方法：

- `+ createClient:` 创建策略客户端。
- `- setPowerTarget:toTargetWatts:withReasonCode:error:` 设置 CPU／GPU／package 目标，单位瓦特。
- `- setWorkloadPowerBudget:options:error:` 设置带细节的工作负载预算。
- `- setLowPowerMode:options:error:`、`- setDockMode:options:error:`、`- setGameMode:options:error:` 等策略开关。

以上方法名来自 `PerformanceControlKit` 的导出符号与 `thermalmonitord` 日志；`+ createClient:` 与 `getSeedingInfo` 的具体签名在阶段 0 用 `nm` 和反汇编复核。

`thermalmonitord` 的日志字符串确认了动作链：`Could not find CLPC service`、`Failed to connect to AppleCLPC service. This is likely due to this device running Legacy CLPC.`、`clpc service not present when setting max power target!`、`CPUCC Set CPU power to %d`、`GPUCC Set GPU power to %d`、`New Package power target: %d`。

`PerformanceControlKit` 打开的服务名是 `AppleCLPC`；另一个相关服务是 `ApplePPM`，对应 `libPPM.dylib` 的 `PPMClient`，用于 CPMS 与 package power zone。第一版只做 `AppleCLPC` 的 CPU／GPU 上限，`ApplePPM` 与 CPMS 留到后续。

### 4.2 阶段 A：热压力通知桥

阶段 A 不实现 `AppleCLPC`，只消费 `thermalmonitord` 已发布的热压力通知。这样可以在不破解 PCK 私有 ABI 的情况下先让系统热状态影响频率。

通知名：

- `com.apple.system.thermalpressurelevel`：0／10／20／30／40／50。
- `com.apple.system.thermalmitigation`：动作位图。
- `com.apple.thermal.mitigationReasonCode`：原因码。
- `com.apple.thermal.timeToMitigate`：预计动作时间。

新增守护进程 `annibale-thermalbridge`，源码 `hackios-xnu-userland/userland/src/services/thermalbridge.c`，安装到 `/annibale/bin/annibale-thermalbridge`，LaunchDaemon 为 `com.annibale.thermalbridge.plist`，root 运行，`RunAtLoad=true`，`KeepAlive=true`。

处理流程：

1. `notify_register_check` 取得 `com.apple.system.thermalpressurelevel` 的 token。
2. 使用 `notify_register_dispatch` 或 1 秒定时器读取 `notify_get_state`。
3. 先写 `kern.annibale.thermal_pressure_time`（`mach_absolute_time()`），再写 `kern.annibale.thermal_pressure_level`；两步之间的一个内核 tick 可能看到旧 level，按 2 秒确认窗口吸收。
4. 两个 sysctl 都是 root 可写、所有人可读；内核先读 level 再读 time，time 超过 10 秒未更新时清零外部上限。
5. 日志只记录 `pressure old -> new`，不写传感器原始值。

内核在 `annibale_cpufreq.c` 与 `adreno8_hfi.c` 读取该压力值，按下表得到外部上限。该表由项目制定，苹果没有对应的公开映射，首版先保守，后续按实测调整：

| 压力 | CPU 域 0 上限 | CPU 域 1 上限 | GPU 速度上限 |
|---:|---:|---:|---:|
| 0 | 无 | 无 | 无 |
| 10 | 3072 MHz | 3072 MHz | 10（832 MHz） |
| 20 | 2438 MHz | 2438 MHz | 8（660 MHz） |
| 30 | 1996 MHz | 1996 MHz | 5（443 MHz） |
| 40 | 1017 MHz | 1017 MHz | 3（342 MHz） |
| 50 | 1017 MHz | 1017 MHz | 1（160 MHz） |

CPU 的 MHz 上限按每域 `khz[]` 表取不超过上限的最大索引；表中没有精确值时取较低档，不能向上取整。GPU 上限直接使用速度索引，取不超过该索引的档位。

压力值只在 0／10／20／30／40／50 之间跳变；内核按 1 级滞回和 2 秒确认，避免抖动。`kern.annibale.thermal_pressure_time` 超过 10 秒未更新时，外部上限清零并记录 `thermalbridge timeout`。

### 4.3 阶段 B：`AppleCLPC` 策略子集

阶段 B 实现原版 `AppleCLPC` 服务，让 `PerformanceControlKit` 的调用直接落到内核上限接口。实现分两步：先捕获 `IOConnectCallMethod` 的 selector 与结构，再实现服务。

#### 4.3.1 契约捕获

在 `thermalmonitord` 内注入一个只记录参数的 dylib，拦截 `IOConnectCallMethod`：

1. 记录 `connect`、`selector`、`scalarInputCount`、`scalarInput[]`、`structInputSize`、`structInput` 前 128 字节的十六进制。
2. 过滤空调用与 `IOServiceOpen`，只保留 `AppleCLPC` 连接的 selector。
3. 触发一次 CPU 上限：用测试程序向 `com.apple.system.thermalpressurelevel` 写入 50，或临时让 `Tarc` 超过 95 °C；`thermalmonitord` 会调用 `setCPUPowerCeiling`。
4. 保存 `setPowerTarget` 与 `setWorkloadPowerBudget` 两次调用的 selector、scalar 与 struct，形成 `docs/analysis/local/thermal-clpc-abi.md` 的原始记录。
5. 捕获完成后移除注入，不把测试 dylib 留在发布载荷。

捕获的判据：同一次 CPU 上限调用应出现 `selector`、目标类型（CPU／GPU／package）、瓦特值、reason code 四个字段；`setWorkloadPowerBudget` 应出现预算值与 options。若捕获不到，阶段 A 继续保留，阶段 B 暂停。

#### 4.3.2 内核服务

新增 `AppleCLPC` IOService 与 `AppleCLPCUserClient`，匹配名 `AppleCLPC`，放在 `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleCLPC.cpp`。服务职责只有策略接收，不执行时钟切换。

接口：

- `open`：只允许 root，且要求 entitlement `com.apple.private.clpc.policy`；校验失败返回 `kIOReturnNotPrivileged`。
- `setPowerTarget`：输入目标类型、瓦特、reason code；转换为 `struct annibale_thermal_cap` 写入 `annibale_thermal_set_external()`。
- `setWorkloadPowerBudget`：保存到 `struct annibale_thermal_state` 的 `workload_budget_w`，第一版只记录，不参与 cap 仲裁。
- `getSeedingInfo`：若 PCK 发出该调用，返回当前上限与版本；未发出时不实现。
- 其他 selector：返回 `kIOReturnUnsupported`，并记录一次 `clpc unsupported selector`。

目标类型映射：

| CLPC 目标 | 内核 cap 类型 | 执行位置 |
|---|---|---|
| CPU | `ANNIBALE_THERMAL_CPU` | `annibale_cpufreq.c` 的 `external_limit` |
| GPU | `ANNIBALE_THERMAL_GPU` | `adreno8_hfi.c` 的 `external_speed_limit` |
| Package | `ANNIBALE_THERMAL_PACKAGE` | 按功率模型同时降低 CPU 与 GPU；首版用保守表 |

瓦特到频率的转换不能凭空估算。首版用实测锚点建立分段表：

| CPU 功耗上限 | 域 0 上限 | 域 1 上限 |
|---:|---:|---:|
| `<=3.0 W` | 1017 MHz | 1017 MHz |
| `3.0～4.0 W` | 1996 MHz | 1996 MHz |
| `4.0～4.62 W` | 2438 MHz | 2438 MHz |
| `4.62～6.33 W` | 3072 MHz 到域 0 最高档线性 | 3072 MHz 到域 1 最高档线性 |
| `>=6.33 W` | 域 0 最高档 | 域 1 最高档 |

- GPU：用 Geekbench 与游戏负载的 GPU 功耗读数补表；未取得读数前，package cap 只降低 CPU，GPU 保持本地热限制。
- 表放在 `annibale_thermal.c` 的 `const struct thermal_power_map`，启动参数 `thermal_pkg_map=0` 可关闭 package 映射。

### 4.4 上限仲裁

新增 `annibale_thermal.c` 与 `annibale_thermal.h`，集中管理外部上限、超时和 trace。每个域保存：

```c
struct annibale_thermal_domain {
    uint32_t external_limit;     /* CPU MHz or GPU speed index; 0: no external cap */
    uint32_t external_source;    /* NONE, CLPC, PRESSURE */
    uint64_t external_at;
    uint32_t local_tsens_limit;  /* index */
    uint32_t battery_limit;
    uint32_t final_limit;
};

struct annibale_thermal_state {
    struct annibale_thermal_domain cpu;
    struct annibale_thermal_domain gpu;
    uint32_t workload_budget_w;
    uint32_t pressure_level;
    uint64_t pressure_at;
};
```

CPU 最终上限取以下最小值：

1. 本地 TSENS 硬切：任一传感器 `>=95 °C` 或无有效读数，降到最低档。
2. 电池 45 °C：降到最低档；42 °C：降到 boost 档。
3. 外部 CPU 上限：`thermalmonitord` 压力桥或 `AppleCLPC`。
4. 本地 TSENS 步进上限。
5. 启动参数 `cpufreq_mhz`。

GPU 最终速度取以下最小值：

1. 本地 GPU TSENS 硬切：`>=95 °C` 或无读数，速度 1。
2. 电池 45 °C：速度 1；42 °C：`step_floor`。
3. 外部 GPU 上限。
4. 本地 GPU 步进上限。
5. `adreno8_speed` 与 `adreno8_floor`。

外部上限只降低，不能抬高本地保护。外部来源 10 秒没有更新时清零，并记录 `external cap timeout`。

### 4.5 背光、充电、射频与扬声器

这些动作放在阶段 C，接口如下：

- 背光：在 `MiniAppleARMBacklight` 增加 `thermal-nits-cap` 属性，`bl_take()` 取用户目标与热上限的较小值；不直接写 DCS 寄存器。
- 充电：在 `annibale_battery.c` 内把 `Setting chargeLimit` 作为 `charge_limits_for()` 的额外上限；电池 45 °C 时走现有 `hot_stop` 路径。
- 射频：当前没有可靠的基带温度输入与发射功率接口，阶段 C 只记录 `RadioPowerCC` 动作，不改发射功率。
- 扬声器：复用 `annibale_audio_reach.c` 的 `annibale_guard_attenuation()`，把 `SpeakerCC` 目标转成额外衰减上限；第一版只记录目标值。

阶段 C 的验收必须包含原场景：背光可调、充电电流可回读、基带不断网、扬声器无破音。

## 5. P11 调频设计

### 5.1 当前控制路径

`annibale_cpufreq.c` 通过 SCMI performance 协议 0x13 控制两个域：域 0 为 6 个中核，域 1 为 2 个大核。每个域保存 `key[]`、`khz[]`、`boot`、`ceiling`、`boost`、`now`、`limit`。`PERF_LEVEL_SET` 使用索引或值，取决于 `PERF_LEVEL_INDEXING`。`PERF_LEVEL_GET` 只在 `perf_describe()` 调用一次，运行期没有回读。

当前 governor 每 50 ms：

- 取同域最忙核心的 busy，按 80% 目标选档。
- 触摸后 300 ms 内不低于 2438 MHz。
- work interval 在 4～25 ms 且连续帧间隔小于 50 ms 时提升。
- TSENS 90 °C 每 tick 降一档，82 °C 以下每 4 tick 升一档，95 °C 或无读数到最低档。
- 电池 42 °C 限到 boost，45 °C 限到最低档。

### 5.2 请求、上限、下发与回读

每个域把三个量分开保存与打印：

```c
uint32_t request_level;   /* load, touch, work interval */
uint32_t cap_level;       /* min(tsens, battery, external, boot arg) */
uint32_t applied_level;   /* last PERF_LEVEL_SET accepted */
uint32_t readback_level;  /* PERF_LEVEL_GET result */
```

`request_level` 由负载与提升计算；`cap_level` 由第 4.4 节仲裁；`applied_level` 只在 `PERF_LEVEL_SET` 返回 0 后更新；`readback_level` 由运行期查询更新。最终发送 `MIN(request_level, cap_level)`，发送成功后写 `applied_level`。

每次变化输出一行：

```text
tl: cf <domain> req=<i> cap=<i> applied=<i> read=<i> mhz=<n> src=<tsens|batt|ext|boot|load> t=<us>
```

30 秒窗口继续保留现有 histogram，并增加 `readback_mismatch`、`set_refused`、`get_timeout` 三个计数。

### 5.3 运行期回读

每 10 个 tick（500 ms）对每个 `ours && known` 的域调用 `PERF_LEVEL_GET`。处理规则：

- 返回 0 且 key 在表内：写 `readback_level`，与 `applied_level` 比较；不一致时 `readback_mismatch++`，并记录 `tl: cf readback domain=<d> applied=<i> read=<i>`。
- 返回未知 key：该域标记 `unmanaged`，停止发送 `PERF_LEVEL_SET`，记录 `unknown firmware level key`，直到下一次成功查询到表内 key。
- 超时或 `SCMI_BUSY`：连续 3 次后标记 `fault`，保持当前档位，停止提升；恢复一次成功查询后清除。
- 域没有 CPU：跳过。

回读不改变 governor 的负载计算；它只用于发现固件自降频、SSR 后档位变化和 `SET` 未生效。

### 5.4 `sched_perfcontrol` 回调

`hackios-xnu-kernel/xnu-src/xnu-12377.121.6/osfmk/arm/machine_routines.h` 定义了 `SCHED_PERFCONTROL_CALLBACKS_VERSION_10`。`sched_perfcontrol_register_callbacks()` 对 version 10 的 `running_timer_expire` 直接赋值，没有 NULL 保护；注册 version 10 时必须提供非空回调。第一版选择 **VERSION_8**，覆盖线程组、work interval 控制、阻塞关系，避开 per-core timer。

版本与字段对应：

| 版本 | 新增字段 |
|---:|---|
| 7 | `work_interval_ctl` |
| 8 | `thread_group_blocked`、`thread_group_unblocked` |
| 9 | 资源竞争标志 |
| 10 | `running_timer_expire` |

建议的回调实现：

| 回调 | 用途 | 约束 |
|---|---|---|
| `thread_group_init` | 校验 `thread_group_machine_data_size() >= 8`，记录 `thread_group_id`、`thread_group_size`、`flags`；`thread_group_size > 0` 时调用一次静态 pset 映射 | 不分配内存、不取锁 |
| `thread_group_deinit` | 只增加退出计数；线程组正在销毁，不调用 pset 接口 | 不分配内存、不取锁 |
| `thread_group_flags_update` | 按第 5.5 节的静态 class 映射设置 preferred pset | 不分配内存、不取锁 |
| `work_interval_ctl` | 记录 `WORK_INTERVAL_START/UPDATE/FINISH`、`complexity`、`deadline`，更新现有全局 `wi_boost_until` | 只写原子变量，不调用 pset 接口 |
| `thread_group_blocked` | 只增加阻塞计数，供窗口日志使用 | 不取调度锁 |
| `thread_group_unblocked` | 只增加解除计数，供窗口日志使用 | 不取调度锁 |
| `state_update` | 保留现有 quantum expiry 计数 | 只用原子操作 |

`thread_group_data` 的关键字段为 `thread_group_id`、`thread_group_data`、`thread_group_size`、`thread_group_flags`。`thread_group_data.thread_group_data` 由 `thread_group_get_machine_data()` 填充，指向 `struct thread_group` 的 `tg_machine_data`，可直接作为 `preferred_psets_set()` 的 `machine_data` 参数；该区域默认 8 字节，第一版只用于校验，不写入策略状态。`perfcontrol_thread_data` 提供 `perfctl_class`、`thread_group_id`、`thread_group_data`、`scheduling_latency_at_same_basepri`。所有回调在中断关闭、可能持有调度锁的上下文中执行，不能睡眠、不能分配内存、不能获取互斥锁。

注册时保持 `size_of_state=0`：`sched_perfcontrol_register_callbacks(&annibale_perfctl_cbs, 0)`。第一版不需要 per-thread `perfcontrol_state`；需要按线程保存 deadline 时，再定义 `struct annibale_perfctl_state` 并作为第二个参数传入。

### 5.5 线程组放置

使用 `sched_perfcontrol_thread_group_preferred_psets_set()`，接口位于同一头文件：

```c
void sched_perfcontrol_thread_group_preferred_psets_set(
    void *machine_data, pset_id_t tg_preferred_pset,
    pset_id_t overrides[PERFCONTROL_CLASS_MAX],
    sched_perfcontrol_preferred_pset_options_t options);
```

`pset_id_t` 为 `uint8_t`，`PSET_ID_INVALID=UINT8_MAX`，`PERFCONTROL_CLASS_MAX=10`。K90 两个 pset 对应两个 CPU 域：`pset 0` 为 6 个中核，`pset 1` 为 2 个大核。启动时用 `ml_get_topology_info()` 遍历 `clusters[]`，按 `cluster_type == CLUSTER_TYPE_E`／`CLUSTER_TYPE_P` 找到集群，校验 `cluster->cluster_id < MAX_CPU_CLUSTERS` 后取 `cluster_id_to_pset_id[cluster->cluster_id]`，不能按数组下标写死。`machine_data` 参数使用 `tg->thread_group_data`，它是 `thread_group_get_machine_data()` 返回的 `&tg->tg_machine_data`，不要传自定义指针。

初始策略：

| perfcontrol class | override | 条件 |
|---|---:|---|
| `REALTIME`、`KERNEL`、`IDLE` | `PSET_ID_INVALID` | 继承 `tg_preferred_pset` |
| `UI`、`ABOVEUI`、`USER_INITIATED` | `pset_p` | 大核优先 |
| `NONUI`、`UTILITY`、`BACKGROUND` | `pset_e` | 中核优先 |

`tg_preferred_pset` 取 `sched_boot_pset->pset_id`，`overrides[]` 先全部填 `PSET_ID_INVALID`，再按上表写入 `pset_e`／`pset_p`。这样 `REALTIME`、`KERNEL`、`IDLE` 保持启动 pset，UI 类固定到大核，后台类固定到中核。`pset_e` 与 `pset_p` 必须小于 `sched_num_psets`，且不能是 `PSET_ID_INVALID`；任一条件不满足时只记录 `perfctl: pset map unavailable`，不调用 `preferred_psets_set()`。pset 映射必须在 `sched_perfcontrol_register_callbacks()` 之前算好，因为注册会触发 `thread_group_resync(TRUE)` 并对已有线程组调用 `thread_group_init`。

第一版只做静态 class 映射，不根据 work interval deadline 动态迁移。deadline 提升留到第二阶段：需要 per-TG 状态或固定大小的无锁表，先测量静态映射的迁移次数、Geekbench 单核停留时间和功耗，再决定是否增加。

只设置 preferred pset，不设置 CPU 绑核；`options` 首版使用 `SCHED_PERFCONTROL_PREFERRED_PSET_MIGRATE_RUNNABLE`，不使用 `MIGRATE_RUNNING`，避免运行中线程被强制迁移。`thread_group_flags_update` 可能在同一线程组的多个 bucket 上重复调用；`sched_edge_tg_preferred_pset_change()` 会比较新旧 pset，值相同直接返回，不会触发迁移，调用方不需要额外保存上次值。

### 5.6 GPU 回读与 ACD

`adreno8_speed_state()` 当前返回 `adreno8_gx_hz[adreno8_speed_now]`，这是最近一次 HFI ACK 的投票值，GMU 实际时钟需要单独回读。增加两个回读：

1. `GMU_PWR_CLK_STATUS` 的 `GMU_PWR_GX_UP`：确认 GX 电源与时钟已开。
2. `GMU_RPMH_POWER_STATE`：确认 GMU 电源状态；与 HFI ACK 不一致时记录 `gpu status mismatch`。

GPUCC 的 GX RCG 分频寄存器偏移尚未进入当前 `adreno8_clock.c`。第一版用 HFI ACK 与 GMU 状态作为“已下发档位”，第二版再从 `gpucc-sun.c` 补 `GX_RCG` 读取，计算 `PLL0 / divider` 得到实际时钟。该寄存器偏移在实现前作为阶段 0 的只读核对项。

### 5.7 调频验收

- 宿主：`python3 hackios-xnu-kernel/tools/tests/test-annibale-cpufreq.py` 覆盖三量分离、回读不一致、未知 key、超时恢复、外部上限取最小值。
- 宿主：新增 `test-annibale-perfcontrol-v8.py` 覆盖线程组 init／deinit、阻塞／解除、work interval deadline 记录、静态 pset 映射与重复调用不迁移。
- 真机：`cpufreq=2` 只读模式仍输出窗末 SCMI key 与短链 MHz；`cpufreq=1` 的 30 秒窗口应出现 `readback` 行，`readback_mismatch` 为 0 或可解释。
- 真机：Geekbench 7 单核阶段观察大核线程是否更稳定落在 pset 1，记录迁移次数与分数。

## 6. P12 热保护与 ACD

### 6.1 TSENS 硬件 critical

四组 TSENS 的 DTS 节点：

| 组 | 主寄存器 | 第二寄存器 | 传感器数 | uplow IRQ | critical IRQ |
|---|---|---:|---|---|
| tsens0 | `0xc228000` | `0xc222000` | 15 | SPI 0x303 → INTID 803 | SPI 0x1e4 → INTID 516 |
| tsens1 | `0xc229000` | `0xc223000` | 7 | SPI 0x304 → INTID 804 | SPI 0x1e5 → INTID 517 |
| tsens2 | `0xc22a000` | `0xc224000` | 16 | SPI 0x305 → INTID 805 | SPI 0x1e6 → INTID 518 |
| tsens3 | `0xc22b000` | `0xc225000` | 9 | SPI 0x306 → INTID 806 | SPI 0x1e7 → INTID 519 |

TM 寄存器偏移来自 Linux `drivers/thermal/qcom/tsens.h`：

| 偏移 | 名称 | 用途 |
|---:|---|---|
| `0x0004` | `TM_INT_EN_OFF` | 中断使能 |
| `0x0008` | `TM_UPPER_LOWER_INT_STATUS_OFF` | 上下限状态 |
| `0x000c` | `TM_UPPER_LOWER_INT_CLEAR_OFF` | 清除 |
| `0x0010` | `TM_UPPER_LOWER_INT_MASK_OFF` | 屏蔽 |
| `0x0014` | `TM_CRITICAL_INT_STATUS_OFF` | critical 状态 |
| `0x0018` | `TM_CRITICAL_INT_CLEAR_OFF` | critical 清除 |
| `0x001c` | `TM_CRITICAL_INT_MASK_OFF` | critical 屏蔽 |
| `0x0020 + 4*n` | `TM_Sn_UPPER_LOWER_THRESHOLD_OFF` | 传感器 n 上下限阈值 |
| `0x0060 + 4*n` | `TM_Sn_CRITICAL_THRESHOLD_OFF` | 传感器 n critical 阈值 |
| `0x00a0 + 4*n` | `TM_Sn_STATUS_OFF` | 状态字，低 12 位温度，bit 21 有效 |
| `0x00e4` | `TM_TRDY_OFF` | 温度就绪 |
| `0x013c` | `TM_WDOG_LOG_OFF` | watchdog 日志 |

阶段 0 只读探针新增 `sysctl kern.annibale.thermal_probe`（root 只读，读取时把 4 KiB 文本写入调用方缓冲），每组输出：

- `TM_INT_EN`、`UPPER_LOWER_INT_STATUS`、`CRITICAL_INT_STATUS`、`CRITICAL_INT_MASK`。
- 每个传感器的 `STATUS`、`UPPER_LOWER_THRESHOLD`、`CRITICAL_THRESHOLD`。
- `TRDY`、`WDOG_LOG`。

探针只读，不写 `INT_EN`、不清中断、不改阈值。读数判据：critical 阈值应接近 125 °C 或 120 °C；如果所有传感器 critical 阈值为 0 或 0xffffffff，说明固件未配置，需要另行处理。

### 6.2 LMh

LMh 的 TPDM 节点为：

- `tpdm_mm_lmh`：`0x1084f000`，CoreSight TPDM，MM 域。
- `tpdm_llm_lmh0`：`0x1218f000`，silver 域。
- `tpdm_llm_lmh1`：`0x12190000`，gold 域。

这些节点是 CoreSight 跟踪端点，配置来源尚未确认。阶段 0 只读取每个 TPDM 的 `0xfc8`（`DEVID`）与 `0xfcc`（`DEVTYPE`）以及 `coresight` 状态，确认端点存在；不写 LMh 控制寄存器。

LMh 是否在无 Android 时自主限频，用间接判据：连续 `PERF_LEVEL_SET` 到最高档后，每 500 ms 回读 `PERF_LEVEL_GET`；如果固件返回的档位持续低于请求，且 TSENS 没有达到软件阈值，说明固件没有按请求给出档位。`PERF_LEVEL_GET` 可能只回显请求值，不能单独证明实际时钟被压低；要确认 LMh，需要再用 CPU 周期计数器、功耗或 GPUCC 时钟回读对照。该判据写入 `kern.annibale.cpufreq` 窗口日志。

### 6.3 PMIC 与板级关断

DTS 热区：

| 温区 | trip0 | trip1 | trip2 | 含义 |
|---|---:|---:|---:|---|
| `pmih010x_lite_tz` | 125 °C passive | 135 °C hot | 145 °C critical | PMIC die |
| `xo-therm` | 125 °C passive（active／display-test，0x1e848） | 78／80 °C passive（trip-config0／1，0x130b0／0x13880） | 90 °C hot（shutdown-trip，0x15f90） | 板级参考 |

阶段 0 通过 SPMI ADC 读取 `xo-therm` 与 PMIC die 温度，并与 TSENS 同窗记录。阶段 1 只把 `xo-therm` 纳入日志，不改策略。阶段 2 再决定是否把 `xo-therm` 78／80／90 °C 映射为 CPU／GPU 上限。

PMIC 硬件关断是否生效，用读数与 PON 日志核对：在受控负载下记录 `pmic-pon` 与 `OVERTEMP_STAGE*`，确认是否出现 `HARD_RESET`；没有获得用户授权前不主动触发关断。

### 6.4 GPU ACD

K90 的 speed bin 为 232（0xe8）。该 bin 的 ACD 表：

| 速度索引 | GPU 频率 | ACD level |
|---:|---:|---:|
| 14 | 1100 MHz | `0x88295ffd` |
| 13 | 1050 MHz | `0xa8295ffd` |
| 12 | 967 MHz | `0x882a5ffd` |
| 11 | 900 MHz | `0x882a5ffd` |
| 10 | 832 MHz | `0x882a5ffd` |
| 9 | 734 MHz | `0xa82a5ffd` |
| 8 | 660 MHz | `0x882c5ffd` |
| 7 | 607 MHz | `0xa82e5ffd` |
| 6 | 525 MHz | `0xc02e5ffd` |
| 5 | 443 MHz | `0xc02e5ffd` |
| 4 | 389 MHz | `0xc8285ffd` |

160／222／342 MHz 没有 `qcom,acd-level`，对应速度 1～3 的位不置。当前 `adreno8_boot_speeds` 的 14 个速度与上表一一对应。

Linux `a6xx_hfi.h` 的 ACD 表结构：

```c
struct a6xx_hfi_acd_table {
    u32 header;
    u32 version;
    u32 enable_by_level;
    u32 stride;
    u32 num_levels;
    u32 data[16 * 2];
};
```

Linux `a6xx_gmu_acd_set()` 的构造规则：`version=1`、`stride=1`、`enable_by_level` 按速度索引置位，`num_levels` 等于实际带 ACD 的档位数，`data` 只放带 ACD 的档位并按速度升序紧凑排列。K90 的 14 档中只有速度 4～14 带 ACD，因此 `num_levels=11`、`enable_by_level=0x7ff0`。

payload 的 11 个数据字依次为（实现时从 `adreno8_gx_level[4..14]` 生成，不把字面值写死）：

```text
0xc8285ffd  /* speed 4,  389 MHz */
0xc02e5ffd  /* speed 5,  443 MHz */
0xc02e5ffd  /* speed 6,  525 MHz */
0xa82e5ffd  /* speed 7,  607 MHz */
0x882c5ffd  /* speed 8,  660 MHz */
0xa82a5ffd  /* speed 9,  734 MHz */
0x882a5ffd  /* speed 10, 832 MHz */
0x882a5ffd  /* speed 11, 900 MHz */
0x882a5ffd  /* speed 12, 967 MHz */
0xa8295ffd  /* speed 13, 1050 MHz */
0x88295ffd  /* speed 14, 1100 MHz */
```

发送顺序：

1. `adreno8_step_queues()` 成功，性能表与带宽表已 ACK。
2. 发送 feature control：`HFI_H2F_MSG_FEATURE_CONTROL=11`，payload `{12, 1, 0}`，即 `HFI_FEATURE_ACD=12`、`enable=1`、`data=0`。
3. 发送 `HFI_H2F_MSG_ACD=7`，payload `{1, 0x7ff0, 1, 11, <11 个数据字>}`；HFI 头由 `adreno8_hfi_send()` 生成，不放入 payload。
4. 在第 2、3 步之后，再走 `adreno8_ordinary_start()` 的 `HFI 14`（core firmware）与 `HFI 10`（START）。
5. 发送失败时记录 `acd table refused` 并终止本轮 GPU 启动；`adreno8_hfi_send()` 的超时会走 `adreno8_hfi_failed()`，不能在同一轮继续当无 ACD 使用。需要重新冷启动，或在启动参数中设 `thermal_acd=0` 跳过 ACD。

阶段 0 宿主测试用 DTS 的 11 个值生成表，核对 `enable_by_level=0x7ff0`、`num_levels=11` 与 11 个数据字的升序；真机在 `adreno8_speed=14` 下确认 HFI ACK 与 `GMU_PWR_GX_UP`，并记录是否出现 ACD 相关固件错误。

### 6.5 软件策略与阶段边界

本地 TSENS 软限频继续保留，作为最后一道内核保护：

- CPU：90 °C 每 50 ms 降一档，82 °C 以下每 200 ms 升一档，95 °C 或无读数到最低档。
- GPU：90 °C 每 100 ms 降一档，85 °C 以下每 200 ms 升一档，95 °C 或无读数到速度 1。
- 电池：42 °C 限到 boost／`step_floor`，45 °C 限到最低档，回滞 2 °C。

`thermalmonitord` 的外部上限叠加在这些阈值之上，取最小值。105 °C 以上的动作先不启用；阶段 0 取得 TSENS critical 阈值与 PMIC 关断读数后，再由用户决定是否增加 105 °C 强制最低档、120 °C 受控关机或保持硬件关断。

## 7. 文件与接口变更

| 文件 | 变更 | 预估行数 |
|---|---|---:|
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_thermal.c` | 新增外部上限、压力映射、trace、电源映射表 | 350 |
| `hackios-xnu-kernel/xnu/files/bsd/sys/annibale_thermal.h` | 新增 cap 类型、接口与结构 | 100 |
| `hackios-xnu-kernel/xnu/files/bsd/sys/annibale_input.h` | 声明 `annibale_cpufreq_thermal_input()` | 5 |
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_cpufreq.c` | 接外部上限、运行期回读、三量日志、VERSION_8 回调 | 250 |
| `hackios-xnu-kernel/xnu/files/bsd/dev/adreno8/adreno8_hfi.c` | 接外部 GPU 上限、ACD 表发送、GPU 回读 | 180 |
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleCLPC.cpp` | 新增 `AppleCLPC` 服务与用户客户端 | 300 |
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleSMC.cpp` | 可选 `AppleSMCSensorDispatcher` | 200 |
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp` | 热背光上限 `thermal-nits-cap` | 40 |
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_battery.c` | `Setting chargeLimit` 作为充电上限 | 30 |
| `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_reach.c` | `SpeakerCC` 目标写入侵限器 | 20 |
| `hackios-xnu-userland/userland/src/services/input26_service.c` | 新增 `Tarc`／`TN0n` 温度服务 | 150 |
| `hackios-xnu-userland/userland/src/services/thermalbridge.c` | 新增热压力通知桥 | 200 |
| `hackios-xnu-userland/userland/src/services/annibale_thermal.h` | 用户态温度服务共享常量 | 40 |
| `hackios-xnu-userland/userland/compile_targets.py` | 新增 `annibale-thermalbridge` 构建目标 | 20 |
| `hackios-xnu-userland/userland/build.sh` | 复制 bridge 二进制与 LaunchDaemon | 6 |
| `hackios-xnu-userland/userland/com.annibale.thermalbridge.plist` | 新增 bridge 作业 | 30 |
| `hackios-xnu-userland/userland/var.skel.extra` | `/private/var/log` 与 bridge 运行目录 | 10 |
| `hackios-xnu-userland/userland/mkjobs.py` | 放行 `thermalmonitord` 并加断言 | 5 |
| `hackios-xnu-kernel/tools/tests/test-annibale-cpufreq.py` | 三量、回读、外部上限 | 120 |
| `hackios-xnu-kernel/tools/tests/test-annibale-perfcontrol-v8.py` | VERSION_8 回调、静态 pset 映射 | 100 |
| `hackios-xnu-kernel/tools/tests/test-annibale-thermal.py` | 压力映射与 cap 仲裁 | 150 |
| `hackios-xnu-kernel/tools/tests/test-adreno8-hfi.py` | ACD 表与发送顺序 | 80 |
| `hackios-xnu-userland/tools/tests/test-input26-temperature.py` | HID 温度服务 | 120 |

所有新增文件控制在 600 行以内；`annibale_thermal.c` 超过 600 行时按传感器、cap、trace 拆成 `.inc`。

## 8. 分阶段实施

### 阶段 0：只读契约收口

1. 捕获 `thermalmonitord` 的 `AppleCLPC` selector、scalar 与 struct，保存到本地分析记录。
2. 读 TSENS TM 寄存器：`INT_EN`、critical 状态与掩码、每传感器 critical 阈值、`TRDY`、`WDOG_LOG`。
3. 读 `xo-therm` 与 `pmih010x_lite_tz` 的 ADC／PMIC 温度，确认 PMIC 关断配置。
4. 读 GPUCC GX RCG 偏移与分频，补 GPU 实际时钟回读。
5. 宿主生成 bin 0xe8 ACD 表，核对 11 个值的顺序与 `enable_by_level`。

交付：`docs/analysis/local/thermal-contract-capture.md`、`kern.annibale.thermal_probe` 原始输出、ACD 表 JSON。阶段 0 不改策略，不触发高温动作。

### 阶段 1：输入与热压力

1. input26 增加 `Tarc`／`TN0n` 服务。
2. `mkjobs.py` 放行 `thermalmonitord`。
3. 新增 `annibale-thermalbridge`、`compile_targets.py` 目标、build.sh 复制与 `kern.annibale.thermal_pressure_level`。
4. CPU／GPU governor 读取压力上限，按第 4.2 节表取最小值。

验收：`thermalmonitord` 单进程稳定，压力值随负载变化，Geekbench 与相机场景无重启。

### 阶段 2：调频三量与线程组

1. `annibale_cpufreq.c` 增加 `request`／`cap`／`applied`／`readback` 与 500 ms 回读。
2. 注册 `VERSION_8` 回调，接 `thread_group_init/deinit/flags_update`、`work_interval_ctl`、`blocked/unblocked`。
3. 实现静态 preferred pset 策略；动态 deadline 提升不在本阶段。
4. GPU 增加 `GMU_PWR_CLK_STATUS` 回读与 `gpu status mismatch` 日志。

验收：30 秒窗口出现 `readback` 行，`readback_mismatch` 为 0 或可解释；Geekbench 单核大核停留时间增加；无调度锁死锁。

### 阶段 3：原生 `AppleCLPC` 与扩展动作

1. 按阶段 0 捕获的 ABI 实现 `AppleCLPC` 服务与用户客户端。
2. 接 `setPowerTarget`、`setWorkloadPowerBudget`；`getSeedingInfo` 按捕获结果决定。
3. 背光与充电按第 4.5 节接入；射频与扬声器先记录目标值，每项单独验收。

验收：`thermalmonitord` 日志出现 `CPUCC Set CPU power`、`GPUCC Set GPU power`、`New Package power target`，且与内核 `external cap` 日志一致；拔掉 `AppleCLPC` 服务后压力桥仍可工作。

### 阶段 4：ACD 与硬件热保护

1. 用 `thermal_acd=1` 单轮发送 ACD feature 与表，核对 HFI ACK；通过前保持默认 0。
2. 先轮询 TSENS critical 状态并记录，不写中断使能；确认无副作用后再讨论是否使能中断。
3. 用 LMh 回读判据区分固件限频与软件限频。
4. 由用户决定 105 °C 以上动作，再启用对应策略。

验收：ACD 表被固件接受，GPU 满载无新增 fault；TSENS critical 中断计数可读；105 °C 以上动作有明确授权与回滚路径。

## 9. 风险与待核

| 风险 | 现状 | 处理 | 状态 |
|---|---|---|---|
| `thermalmonitord` 是否要求多传感器同时有效 | V57 配置列了 `Tarc`／`TN0n` 与 8 个 synth 相机 die，缺失时是否阻断控制循环未知 | 首版提供 `Tarc`，`TN0n` 可选；日志确认是否进入控制循环，必要时再补相机通知 | 🔍 未验证 |
| `TN0n` 与真实 NAND 温度的对应 | K90 没有直接 NAND die 通道，首版用 `pm8550_flash_therm` 近似 | 只作 `infoOnly` 记录，不参与控制；取得原厂 NAND 温度后再校准 | ⚠️ 有风险 |
| 压力值与频率上限的对应 | 表由项目制定，苹果没有对应的公开映射 | 首版保守，Geekbench 与相机场景各测一轮后再调 | ⚠️ 有风险 |
| `AppleCLPC` selector 与 struct | PCK 调用 `IOConnectCallMethod`，具体 selector 未静态提取 | 阶段 0 用 interpose 捕获；捕获失败则阶段 A 继续 | 🔍 未验证 |
| `Tarc` 由 TSENS 组最大值合成 | 与 V57 的 SoC hotspot 语义接近，`filterParams=30` 的时间常数未从二进制恢复 | 首版按 250 ms 原始值上报，由 `thermalmonitord` 自己滤波；记录与 PI 目标的偏差 | ⚠️ 有风险 |
| `thread_group_init` 在 `thread_group_resync(TRUE)` 中调用 pset 迁移 | 启动期可能对已有线程组批量迁移，增加抖动 | 首版只对 `thread_group_size > 0` 的组设置；若启动时间明显增加，改为只在 `flags_update` 设置 | 🔍 未验证 |
| UI 类固定到大核 | 可能提高空闲 UI 的功耗与温度，抵消热收益 | 首版只改 UI／ABOVEUI／USER_INITIATED，观察 30 秒窗口功耗与大核温度；收益不足则退回仅下限保护 | ⚠️ 有风险 |
| TSENS critical 阈值 | DTS 有 critical 中断，阈值未读 | 阶段 0 只读探针；不写中断使能 | 🔍 未验证 |
| LMh 固件限频 | 可能已经生效，`PERF_LEVEL_GET` 可能只回显请求值 | 用 `SET`／`GET` 差异、CPU 周期计数器、功耗与 GPUCC 回读交叉判断 | 🔍 未验证 |
| ACD 表格式 | 使用 Linux `a6xx_hfi` 结构，K90 固件版本可能不同 | 阶段 0 宿主生成并核对；发送失败会终止本轮 GPU 启动，因此默认 `thermal_acd=0`，单轮验证后再启用 | ⚠️ 有风险 |
| 105 °C 以上动作 | 当前没有策略 | 阶段 4 由用户决定；默认保持 95 °C 硬切 | ⚠️ 有风险 |
| `thermalmonitord` 以 root 运行 | 原版 plist 没有 `UserName` | 保持原版权限，不增加新 entitlement | ✅ 已确认 |

## 10. 附录

### 10.1 启动参数

| 参数 | 默认 | 用途 |
|---|---|---|
| `cpufreq=1` | 内核缺省关闭；日常载荷为 1 | 启用 CPU governor |
| `cpufreq=2` | 关闭 | 只读报告模式，30 秒窗口输出固件档位与温度 |
| `cpufreq=3` | 关闭 | 保持 ceiling，仍受温度限制 |
| `cpufreq_mhz=N` | 0 | 覆盖 CPU 上限，0 使用完整 SCMI 表 |
| `thermal_pressure=1` | 1 | 启用热压力上限 |
| `thermal_clpc=1` | 0 | 启用 `AppleCLPC` 服务，阶段 B 使用 |
| `thermal_acd=1` | 0 | 发送 GPU ACD 表；阶段 4 验证通过后再改为默认 1 |
| `thermal_probe=1` | 0 | 输出 TSENS／PMIC 只读探针 |

### 10.2 新增 sysctl 与设备节点

| 名称 | 权限 | 用途 |
|---|---|---|
| `kern.annibale.thermal_pressure_level` | root 写，所有人读 | 热压力 0／10／20／30／40／50 |
| `kern.annibale.thermal_pressure_time` | root 写，所有人读 | 最后一次压力更新时间 |
| `kern.annibale.thermal_input` | 所有人读 | `struct annibale_thermal_input_v1`，`Tarc`／`TN0n` 的 centi-°C 与有效位 |
| `kern.annibale.thermal_cap` | 所有人读 | 当前 CPU／GPU 外部上限与来源 |
| `kern.annibale.thermal_probe` | root 读 | TSENS／PMIC 只读探针 |
| `kern.annibale.cpufreq` | 所有人读 | 30 秒窗口、三量、回读、窗口温度 |

### 10.3 日志格式

```text
cpufreq: domain 0 req=12 cap=9 applied=9 read=9 mhz=1996 src=ext
cpufreq: domain 0 readback applied=9 read=8 mismatch=1
thermal: pressure 20 -> 30 source=thermalmonitord
thermal: external CPU cap 1996 MHz source=clpc age=0 ms
thermal: external cap timeout source=clpc
thermal: tarc 41.2 C tsens0=40.1 tsens1=41.2 tsens2=38.9
thermal: acd table bin=0xe8 levels=11 enabled=0x7ff0
input26: Tarc service registered
input26: Tarc dispatched 41.2 C
```

### 10.4 验收命令

```bash
python3 tools/check-docs.py
python3 hackios-xnu-kernel/tools/tests/test-annibale-cpufreq.py
python3 hackios-xnu-kernel/tools/tests/test-annibale-thermal.py
python3 hackios-xnu-kernel/tools/tests/test-adreno8-hfi.py
python3 hackios-xnu-userland/tools/tests/test-input26-temperature.py
```

真机读取：

```bash
sysctl kern.annibale.thermal_pressure_level
sysctl kern.annibale.thermal_cap
sysctl kern.annibale.cpufreq
sysctl kern.annibale.thermal_probe
launchctl print system/com.apple.thermalmonitord
notifyutil -g com.apple.system.thermalpressurelevel
```

以上命令只读；`thermal_probe` 需要 root。真机轮次按[真机轮运行规则](k90auto-run-protocol.md)执行，每轮只改一个变量，连续诊断不超过 3 轮。
