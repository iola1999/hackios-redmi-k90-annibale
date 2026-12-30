# K90 温控、调频与热保护详细设计（P10／P11／P12，2026-12-20）

基线为 REDMI K90（annibale，SM8750）、HackiOS v0.3.4、内核 `9ff16cf3`、用户态 `9bbdfc0`、XNU 12377.121.6、iOS 26.6.2（23G90，iPhone18,3／V57AP）。本文记录静态复核和拟实施的接口。真机数据引用已有轮次。本轮没有部署、设备读写或高温试验。

## 1. 实施顺序与验收边界

**先保证温度异常时仍能请求降频，再让 iOS 读取真实热点。** 首批可在当前单簇调度器上实施。双簇、功率标定、硬件保护和 GPU ACD 分别验收，彼此不作为启动前提。

| 批次 | 要交付的结果 | 此时允许影响硬件的路径 |
|---|---|---|
| T1 · P11 | CPU 两域和 GPU 的负载请求、上限、命令结果、回读及受限时长可区分。SCMI 故障可恢复 | 保留本地保护，修复指令失败后停止降频的问题 |
| T2 · P10 | 从现有温度采样取得一致快照，input26 提供 `Tarc`，随后放行原版 `thermalmonitord` | 先单独验证 HID。放行原版服务后可能触发系统已有动作，需监测背光、充电和休眠 |
| T3 · P12 | 复核 TSENS、PMIC 配置和缺样，区分 Linux 热区、固件、内核策略 | 先读已确认可访问的状态。ADC 主动转换另批实施 |
| T4 · P10 | 核对原生请求的生产者、单位、释放条件，再逐项启用已标定上限 | CPU／GPU 仍各自只有一个时钟执行器。外部请求只能收紧本地上限 |
| T5 · P12 | 从 K90 DTS 生成 ACD，按 Gen8 的 QMP 与 HFI 顺序验证 | 隔离启动，默认关闭，失败后冷复位 |
| D0～D3 · P11 | 线程驻留、双簇默认 Edge、后台偏好分开比较 | 详见[双簇调度设计](2026-12-20-cpu-cluster-scheduling-design.md) |

首版直接复用内核 governor、`/dev/annibale-sensors`、input26 和原版通知。热压力仅用于观测。首版不增加常驻通知转发进程、可写压力 sysctl、用户态心跳或第二套频率控制器。没有标定的功耗请求记录为未支持，不能报告已经执行。

### 1.1 现有事实与历史记录

- [12 月 15 日带功率采样的三轮对照](../analysis/2026-12-15-thermal-policy-and-geekbench7.md)记录的旧四核、新四核、新七核单核／多核分数分别为 912／2243、1042／2505、1029／3236。新策略大核窗口峰值达 103.1／103.5 °C。95 °C 是软件强制请求最低档的触发点，不能保证实测峰值小于 95 °C。
- 旧四核 4.62 W、新四核 6.33 W、新七核 6.21 W 来自电池侧采样。包含其他负载，未测出 CPU 或 GPU 独立功率。两簇的频率驻留无法识别单线程迁移。
- [12 月 30 日六核复测](../analysis/2026-12-15-thermal-policy-and-geekbench7.md#21-12-月-30-日六核日常配置)使用日常调频上限，单核 769、多核 3096。结果页 CPU、GPU、电池分别为 38、38、34 °C。保留的三个调频窗口均在跑分结束后，不能用于判断满载峰温、是否限频或温控保护效果。
- [P11 实测](../analysis/2026-12-01-rca-p11-mini-clpc.md)中 `cpufreq=2` 四个窗末分别为域 0 key 8／1996800 kHz、域 1 key 0／1017600 kHz。44 次短链中 42 次起止同核，结果仅覆盖这些测量区间。
- [P12 实测](../analysis/2026-12-01-rca-p12-thermal-protection.md)已有实读、缓存、过期、未见、仅缓存峰值与整组缺样统计。仍需在原交互负载分传感器测连续缺样时长。原报告中 70／75 °C 是旧内核策略。

### 1.2 文件约定

下文 `A/` 表示 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/`，`G/` 表示同级 `adreno8/`，`IO/` 表示 `hackios-xnu-kernel/xnu/files/iokit/Kernel/`，`U/` 表示 `hackios-xnu-userland/userland/`。工具、测试从各自仓库根目录运行。所有拟新增字段、日志和参数均标为设计内容。

## 2. P11 现行调频与安全约束

### 2.1 当前执行路径

[CPU 驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_cpufreq.c)在 `annibale_cpufreq_init()` 解析 `cpufreq`。未给有效值时不初始化，日常参数由 `xnu/files/pexpert/gen/annibale_boot_defaults.h` 设为 1。域 0 为中核，域 1 为大核。物理域取自 `phys_id` 的 Aff2。当前调度器只有一个 pset。

| 条件 | 当前行为 | 设计必须保留的约束 |
|---|---|---|
| `cpufreq=1` | 同域取最忙核，按 800‰ 目标选档。触摸提升 300 ms，2500 MHz 预算按表落到 2438 MHz 附近。WI 及超期另有提升 | 限频优先于所有提升。自然负载下降沿用 200 ms 延时 |
| `cpufreq=2` | CPU 只报告，有表且有本机 CPU 的域每 30 秒窗末 GET。仍调用 GPU idle 入口 | CPU 不发 SET。不能宣称全机没有硬件动作 |
| `cpufreq=3` | 请求上限档 | 仍受温度、电池和已启用的外部限制。仅作诊断 |
| `cpufreq_mhz` | 0 允许完整表，正值按每域实际 kHz 表向下选档 | 必须校验乘 1000 的范围。最低档高于目标时记录无法满足，不能声称达到目标 |
| CPU 温度 | ≥90 °C 每次评估降一档，低于 82 °C 累计 4 个冷样本升一档。≥95 °C 或整组无可用值时上限索引 0 | 中间温区不增加冷计数，当前代码也不在此区清零。保持原边界 |
| GPU 温度 | ≥90 °C 每次评估降一档，低于 85 °C 累计 2 个冷样本升一档。≥95 °C 或无可用值时上限为速度 1 | 100 ms 为常规判断间隔，触摸低档唤醒有例外。实际投票还受排空与 ACK 约束 |
| 电池 | governor 取整度值。≥42 °C 限 CPU boost／GPU step_floor，≥45 °C 限各自最低档。分别低于 40／43 °C 释放 | 无读数延续已有状态并单列未知。充电另按 JEITA 和电压仲裁 |

`governor_thread()` 的 50 ms 是等待超时。触摸和工作间隔可提前唤醒，SCMI、GPU 工作也可能推迟下一轮。按单调时间计算周期与驻留，禁止用 tick 数乘名义周期估计时长。

### 2.2 每域状态与执行次序（拟改）

CPU 各域独立保存状态，GPU 用自己的速度空间。复用 `pd->now`、`pd->limit` 与 `adreno8_speed_now`，不要再维护第二份可写的当前档位。

| 字段 | 语义和更新条件 |
|---|---|
| `request` | 负载和交互提升产生的请求。另存触摸、WI、超期原因。模式 3 取配置上限 |
| `cap`、`cap_mask` | 本地温度、电池、启动上限、已接受的独立外部上限的最小值。位图保存所有并列来源，另记强切和缺样 |
| `target` | 应发档位。普通降档先过负载延时，最后再取 cap。当前值超出 cap 时下一次可执行机会立即纠正 |
| `accepted`、`accepted_at` | 初值取有效启动 GET，来源标为 boot。其后仅成功 SET／HFI ACK 更新。未知执行结果时保留历史值并清可信标志 |
| `readback`、`read_at` | 独立记录 GET 的原始 key、匹配索引、状态和时间。GPU 实际 MHz 无可靠来源时标为 unavailable |
| `pending`、`fault` | 未满足的限制、首次未满足时刻、失败原因和下次允许恢复时间。一次成功 GET 不清除尚未满足的上限 |

1. 以同一个 `now` 结算上轮状态持续时间。先更新全部域的温度、电池和约束，再处理需要降档的域，最后才处理提升和可选 GET。GPU idle 工作不得在 CPU 紧急动作之前同步等待 HFI。

   `AnnibaleGPUIdleSpeed()` 目前用 `IOLockTryLock` 避免等锁，但取锁成功后仍可能等待排空及 ACK。把 idle 请求交给可睡眠的独立工作项，未完成时合并唤醒，执行前重查最近提交、触摸、设备代次、是否接受提交和 BO 状态。停止与恢复前取消并排空工作项，不持 gGPULock 等待工作项退出。CPU governor 只负责发出请求。
2. CPU 仍用每域 `khz[]` 找满足负载的最低档，按 `key[]` 发命令。上限按实际 kHz 向下找，禁止把打印时截断的 1996 MHz 用作 1996800 kHz 的精确边界。无外部限制用独立 valid 位，索引 0 是有效最低档。
3. 改 `perf_want()` 的返回信息和 `governor_thread()` 约 865 行的立即降档条件。以 `cap < accepted` 判断，不能仅检查 `pd->limit` 和电池状态。限制收紧时清 `low_since`，放宽后按当时请求重算。保留 `pd->limit` 自己的恢复过程。
4. GPU 在 `adreno8_speed_tick()` 先取 `max(load_after_delay, floor)`，再与 `asked`、温度、电池、外部限制取最小值。`floor` 是下限，`step_floor=min(max(floor,3),asked)`。允许保护把速度压到 floor 以下。0 只用于 GMU 空闲表项，最低运行速度为 1。
5. 每个成功、失败、延期结果按实际完成时刻记账。若目标与缓存相同但上一命令超时或更新的 GET 显示超限，禁止由同档快速返回吞掉纠正请求。无合法初值的域仍沿用启动保护，不能用零索引假设接管成功。

### 2.3 SCMI 回读与故障状态机

`scmi_call()` 独占同一个共享内存通道。协议 `0x13`，SET 传域和 key，GET 消息 `0x8` 传域。当前等通道最多 10 ms，发门铃后等回答最多 50 ms。当前 `perf_go()` 一次失败即设 `refused`，后续跳过调速。首批优先修复这一点。

- **调度**　模式 1、3 的候选观测周期取每域 500 ms，两个域错开 250 ms。用绝对截止时间，每轮最多加一笔观测 GET。刚执行紧急 SET、有未完成的命令或上轮已超预算时跳过并计数，不追补。模式 2 保持原窗末查询。只有 governor 线程访问 SCMI，sysctl、ioctl 与回调只读快照。
- **校验**　返回前检查通道状态、完整 header 与 token、协议状态、长度至少含 header 和 status 且字对齐、不超过 `0x200−0x18=0x1e8` 字节（从 header 起算）。GET 还需至少一个 key，不能依赖现有裁剪后字数来验证原长度。保留原始 status，区分本地 `-100/-101/-102/-103` 和固件返回。
- **版本**　把 `perf_read_level()` 的布尔结果扩为结果类别。成功时匹配固件表中的实际 key，按查询时同一命令代次的 accepted 比较。GET 采样不反写历史驻留。没有本机 CPU 的域不查询。

| 事件 | 立即处理 | 恢复条件 |
|---|---|---|
| 启动 GET 未知、短应答、无授权 | 不发布有效 accepted，不允许提升或盲发 SET。另一域照常运行 | 区分表有效、SET 权限、启动值已知。恢复先重新核对域属性、表和当前 key，不能用 `known=false` 同时禁止恢复查询 |
| 正常运行时 GET 失败或 key 未知 | 标记未知，暂停提升，保留已验证表和紧急降档通道。高温或整组缺样且 SET 权限有效时仍请求最低档 | 成功 GET 且 key 在有效表中，并确认不存在未满足的紧急限制 |
| GET 与 accepted 不同 | 分开计数低于请求和高于上限。前者不追升，后者立即安排受限 SET | 复查命令代次、表和返回时刻。差异不能单独归因 LMh |
| 未取得通道 | 没有发出命令，保留 pending。优先重试保护性请求，跳过诊断 GET | 仅在通道可用且满足域 rate limit 时重试。不得重置仍忙的共享槽 |
| 门铃后超时、错答或通道错误 | 结果未知，禁止提升。先等原事务结束并隔离迟到答复，禁止以旧 ACK 确认新请求 | 通道恢复后先处理仍有效的降档，再做 GET 校验。持续失败进入降级并停止负载试验 |
| 固件明确拒绝 | 分开处理短暂忙、无权限、无效 key 和不支持。无效表或权限被拒时停止依赖该表的发送，标记保护不可用 | 重新枚举通过才恢复。无权限时保持告警，不能默认为最低档已生效 |

建议初始重试间隔为一次常规调度周期，重复失败按 50／100／200 ms 退避并受固件 rate limit 约束。首次出现新的更严限制时取消普通退避，仍检查通道和协议最小间隔。一次调度最多执行每域一笔 SET。策略值需由故障回放和实际时延复核。无法完成保护性降档时立即报告，不等待统计窗口或重试耗尽。

### 2.4 GPU 排空、空闲与时钟

[HFI 调速器](../../hackios-xnu-kernel/xnu/files/bsd/dev/adreno8/adreno8_hfi.c)约 848 行先等待上下文排空，现有预算 20000 µs。排空失败时不投票，保留 pending 并累计延迟。成功后消息 30 传阻塞标志、速度索引和 `adreno8_speeds[want-1].bus`。ACK 失败当前会把 `adreno8_speed_asked` 置 1，不能由此推断已降到 160 MHz。保留上次 ACK 与故障状态，按 GPU 失效流程停止本轮，不能在已失败的队列继续投票。

已有空闲路径为 `governor_thread → AnnibaleGPUIdleSpeed → annibale_gpu_speed_idle → adreno8_speed_idle_tick`。检查 GPU 锁尝试、BO 就绪、距触摸和上次评估时间、500 ms 低负载延迟。首次空闲检查可能只启动低负载计时。新增外部 cap 时在该路径和提交路径共用最终限制函数，避免空闲或触摸快速返回长期跳过未完成的保护请求。

| 可观测值 | 报告口径 |
|---|---|
| `adreno8_speed_state()` | 当前启动代次的最近 ACK 投票，显示为 vote MHz |
| `GMU_PWR_CLK_STATUS`、`GMU_RPMH_POWER_STATE` | GX 供电和时钟开关、GMU 电源状态。仅在已有可访问窗口取值 |
| TS_RETIRE、厂商 XO busy | 工作时间。厂商 [gen8_power_stats](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/graphics-kernel/adreno_gen8.c#L2781) 用 19.2 MHz XO 计时，RDPM 另有软件写入的目标值 |
| 实际 GX 频率 | [gpucc-sun.c](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/drivers/clk/qcom/gpucc-sun.c) 未提供本方案需要的 GX 频率推导。仍需独立、已知语义的 GX 周期源与同窗参考时钟 |

后续若找到计数器，先确认时钟域、门控、位宽、复位及读取副作用。只在同一电源代次、持续忙、无投票变化的区间计算 `Δcycles × 10⁹ / Δns`。跨复位、跨门控、参考时长为零或回绕次数未知的样本舍弃。至少对照低、中、高三个稳定档。满足前保留实际时钟待验。

## 3. P10 热点快照与 HID 输入

### 3.1 23G90 消费契约

复核对象为 `hackios-xnu-userland/ios26/rootfs` 下的 `System/Library/ThermalMonitor/V57AP-Info.plist`、`usr/libexec/thermalmonitord` 和 23G90 缓存中的 IOKit。下列地址为未滑移地址。用 `plutil -p` 核对 plist，`otool -tvV` 对照调用，用 `hackios-xnu-kernel/tools/dsc/dsc.py` 的 exports、read 和 disasm 读缓存。方法表与字符串必须和实际调用点配对。

| 配置或地址 | 静态结果 | 实施含义 |
|---|---|---|
| V57AP Sensors | `Tarc` 非合成，`zETM[1]`，`filterParams=30`，`staleDefault=-12700`。`NAND CH0 temp/TN0n` 非合成、infoOnly，`zETM[26]`。其余 8 项为合成相机传感器 | 首版只提供 Tarc。保留原版滤波，不推算 filterParams 的时间单位 |
| `0x10000fbf0`、`0x1000308fc` | requiresWatchDog 为真才给该项置位，初始化读取 getWatchDogMask。十项均显式 false | 此配置没有通过这十项要求全量 watchdog 命中。仍要验证缺少其他输入、SMC 和功率服务时控制循环是否运行 |
| V57AP 热区 | `DieTempHS` 目标 90，kp −0.97、ki −0.15、ts 5，积分限 0～255。`usesPackageControl=true`，dtPackage 的 maxLIs 为 101、99、0，controlEfforts 为 0、1、255 | 原版负责计算压力。这些数字没有给出 K90 的频率或瓦特映射 |
| `0x100010d7c`、`0x1000109a0` | 匹配 (0xff00,5)、(0xff08,1)、(0x20,49)。Product 匹配 matchName，四字符名还可按 LocationID 匹配 | 只需注册第一组温度服务，Product 为 Tarc |
| `0x1000021a0`、`0x1000022f8` | 先查回调缓存，再查 SMC。返回 −1 转 HID，−12800 丢弃。`0x100002a60` 将 SMC 原始失败值 −12700 转成 −12800 | 失效时返回 NULL。不可把这些哨兵作为摄氏温度派发 |
| `0x100002330`、`0x100002358`、`0x100002508` | 普通温度按 type 15 取 `0x000f0000` 浮点值，乘 100 后向零截断。type 25 是另一条电源路径 | 以摄氏度写 HID。回读比对允许浮点量化导致的末位差 |
| `0x10000253c`、`0x100002548` | 读取事件时间戳并与前次比较，相同时间戳有复用旧值的分支 | 同一物理样本保持同一时间戳。禁止在 copyEvent 时刷新旧样本时间 |

[既有 SMC 分析](../analysis/2026-11-30-ro-smc-sensor-dispatcher.md)确认 V57 dispatcher 键为 `mTPL/mTLL/mETW`，不含 Tarc。selector 0 返回一个数量 scalar，1、2 各返回 60 字节，3 收 88 字节且最多五组。值槽编码按键解释。交换组写入另走 AppleSMC。沿用现有缺键语义，先用原生 HID 回退，缺键路径若未返回 −1 则记录实际返回值再定位。

### 3.2 快照 ABI（拟新增）

复用 `/dev/annibale-sensors`。在 `hackios-xnu-kernel/xnu/files/bsd/sys/annibale_sensors.h` 定义 `ANNIBALE_SENSORS_GET_THERMAL_V1`，编码 `_IOR('S', 14, struct annibale_thermal_snapshot_v1)`（2026-12-26 基线中 `'S', 1..13` 均已占用，其中 10～13 依次为 `SET_SPU_ID`、`SPU_EVENT`、`WAIT`、`PROX_MODE`）。两端按下表检查 sizeof 与 offsetof，使用固定宽度、arm64 本机字节序，无指针和位域。

| 偏移 | 类型和名称 | 内容 |
|---:|---|---|
| 0、4 | u32 version、size | 1、88 |
| 8 | u64 sequence | 内核发布序号，读取不递增 |
| 16 | u64 captured_at | 本轮采样完成时的 mach_absolute_time ticks |
| 24 | u64 peak_at[3] | 各组贡献最高值的真实有效采样时刻，顺序为中核、大核、GPU。缺失填 0 |
| 48 | i32 peak_deci_c[3] | 每组最高温，单位 0.1 °C，按有效位判断 |
| 60 | u32 valid_groups | 位 0～2 对应三组，其他位清零 |
| 64 | u32 raw_mask[3] | 当轮硬件 VALID 传感器集合，位号等于物理通道号 |
| 76 | u32 cached_mask[3] | 仍在 200 ms 内且本轮未取得实读的集合，与 raw 互斥 |

本轮用宿主原生定宽类型复算偏移 0、4、8、16、24、48、60、64、76 和总长 88。实施时仍须在内核与用户态分别对生产声明做静态断言。

- `A/annibale_sensors.c` 在 GET_ENVIRONMENT_V1 同一 switch 添加只读分支。检查 root 身份，非授权返回 EPERM，功能未启用或无采样器返回 ENOTTY，启用后尚未发布返回 EAGAIN。部分有效时返回快照，消费者判断缺失。旧版用户态与内核接口保持兼容。
- 在 governor 已有两次 CPU 组扫描中取得来源和峰值时刻。T2 启用时同轮补一次 GPU 组扫描。现有 GPU 调速仍可主动取得更新鲜的值。排除早到的旧写覆盖新缓存，按通道用 CAS 比较采样时刻，较旧样本放弃更新。使 `annibale_gpu_temperature()` 与 governor 共用相同的有效期定义。
- 当前 `tsens_seen` 把毫秒和温度存入同一个 64 位字。缓存命中按原采样毫秒恢复 Mach 时间，向下取整，不用本轮时间。并列最高优先实读，再取最新，最后按较小通道号。时间在未来、转换溢出或超龄均标无效。比较过期时统一在同一时基上处理 200 ms 边界。
- governor 在栈上构造完整副本，持短锁一次替换，再释放。ioctl 只复制快照，不读 MMIO，不触发 `tsens_hottest()`，不改变缓存。初始化锁早于第一次发布，停止或恢复时先使旧快照失效。不得持快照锁进入 SCMI、GPU、SPMI 或用户地址访问。
- 首版 `Tarc` 定义为三组热点中的最大值，属于 K90 兼容映射。只有三个组均有效且三个峰值都在 200 ms 内才发布。取胜通道的实际时间戳用于事件，未改变时间戳时不可换值重复发送。并列或热点切换导致时间倒退时暂缓，等新样本。Tarc 缺失不改变任一域自身的保护规则。

### 3.3 input26 的注册、读取和失效

1. 在 [input26_service.c](../../hackios-xnu-userland/userland/src/services/input26_service.c) 的 `start_sensors_poller()` 旁用同一串行 sensor_queue 创建独立 100 ms 温度定时器。现有环境定时器保持 250 ms。100 ms 是首版调度选择，实际有效期由原始时间决定。环境样本失败不能跳过温度更新。
2. 只读打开设备，首次成功取到完整有效快照后注册。未有数据继续等待，旧内核 ENOTTY 关闭本启动的温度分支，EAGAIN 等下次，设备断开清缓存并按原服务生命周期重新打开。注册失败只影响温度，限制每次开机的尝试，避免重复创建服务。不要在 HID 回调线程等待 opened。
3. `make_service_ext(client,"Tarc",0xff00,5,false,false)` 使用现有内置服务属性。PrimaryUsagePage／PrimaryUsage、DeviceUsagePage／DeviceUsage 和 DeviceUsagePairs 中的两个键保持一致。保留 Built-In、SPI、annibale。设置 `sensor_event_type=15`。通过新增 out 参数或专用包装取得该服务的 refcon，注册之前初始化缓存。`DeviceOpenedByEventSystem` 只说明事件系统打开，不能识别具体客户端。
4. 将 `{sequence, peak_at[3], tarc_at, deci_c, valid}` 作为一份快照在锁内替换。`service_copy_event()` 校验 refcon、请求类型、有效位及三个样本年龄，锁内取副本，锁外构造事件。任何陈旧输入立即返回 NULL，停止派发，不延长缓存。恢复后第一份新样本重新可见。HID reset type 5 沿用现有退出重启流程，不能在 reset 回调中创建、删除或派发服务。
5. 23G90 `IOHIDEventCreate` 位于 `0x197eb5044`，w1 与 0x2b 比较并索引事件大小表，x2 保存在 x19 并写入事件 +8。type 15 表项 `0x197f54f18` 为 0x14。参数依次为 allocator、u32 type、u64 timestamp、u32 options。调用 `IOHIDEventCreate(NULL, 15, tarc_at, 0)`。成功后设置浮点字段 `0x000f0000 = deci_c / 10.0` 以及 `FIELD_IS_BUILT_IN=1`。copy 返回持有的事件，主动派发后调用方释放，不共享可变事件对象。
6. `0x100010b8c` 取 callbackSensorInterval，小于 1 时跳过设置，正值原样交给 ReportInterval。V57AP 的 Tarc 没有该键。先保证按需 copy 工作，只有实际请求正间隔才主动派发。[HID 单位参考](../analysis/2026-11-30-ro-sensor-hid-contract.md)为微秒，温度服务仍需记录首次请求。按正数 µs 校验溢出，换算有效周期为 `max(100 ms, ceil(us/1000) ms)`，按绝对时间判断到期，记录实际周期。零值取消主动派发，非法类型或负数拒绝。不得把客户端值直接解释为毫秒。
7. 同一打开周期首次派发和恢复后只发送新鲜数据。延迟时只送最新一份，不追补旧事件。失效、派发失败和恢复仅记状态变化。核对消费者已有回调缓存何时失效，无法确认时保持按需读取，不允许该路径产生外部上限。

### 3.4 作业与打包

原版 `com.apple.thermalmonitord.plist` 的程序为 `/usr/libexec/thermalmonitord`，无 UserName，含 KeepAlive.SuccessfulExit=false、LaunchEvents 和两个 Mach 服务。保持原程序和权限。`U/mkjobs.py:159` 的 DENY 当前含 thermalmonitord。REST 分支 396 行附近会删除启动触发条件。仅移出 DENY 可能只得到按需作业。

- 第一轮只交付温度服务。第二轮在 `tools/k90auto/package.py:add_rest_jobs()` 调用 `mkjobs.py --rest` 时，紧随源卷和目标目录显式追加 `com.apple.thermalmonitord`。`mkjobs.py:200` 从余下参数生成 labels，显式作业循环保留原版守护进程的启动条件，359 行 REST 循环跳过同 label。只设置 `REST_ALLOW` 无法恢复被删的触发条件。
- 日常打包依赖 `REST=1`。基础镜像若已包含该作业，检查原缓存和 plist，不能重复注册或静默接受旧设置。独立构建用 `U/build.sh` 的 `IOS_JOBS` 显式列表。核对最终 `xpc/launchd.plist` 的 LaunchDaemons 与作业文件，验证 KeepAlive、LaunchEvents、两个 Mach 名称和实际可执行文件。候选仍保留通用 REST 过滤，验收后再将显式作业纳入日常默认。
- 源码构建查 `U/compile_targets.py`、`U/build.sh:192`。日常打包另查 `tools/k90auto/package.py:751`、792、834、1037 处的 input26 编译、输入摘要和覆盖。新增共享头或源文件要覆盖两种编译入口与缓存依赖。检查最终作业缓存中的 label 唯一、Mach 名称无冲突、程序存在且版本正确。
- 验证两种启动顺序和 input26 重启后重匹配。不能假定 callbackInterval 会触发重新枚举。核对进程 PID、匹配、实际 type 15 读取、控制循环、压力通知各自是否发生。原版进程反复启动或系统产生非预期动作时退回仅 HID 的载荷。

## 4. P10 原生功率动作的静态契约

### 4.1 分开跟踪压力和执行

`thermalmonitord` 的 `0x100017abc` 按等级和前一档发布压力 0／10／20／30／40／50。`libsystem_c.dylib` 导出的 `_kOSThermalNotificationPressureLevelName` 在 `0x1e6687148` 指向 `com.apple.system.thermalpressurelevel`。观察端注册成功后立即读一次状态，之后记录通知时间与值。没有变化时既不能推断服务已死，也不能解除任何限制。

`0x1000030bc`、`0x100003170`、`0x100032aa4` 是 CPU／GPU／package 决策入口。`0x100005ef0` 遍历组件。验收必须关联决策、实际 API、接收值、解码、约束变化、SET 或投票以及回读。仅有系统日志、压力上升或 API 返回成功均不足以确认硬件执行。不得写系统通知、伪造温度或主动过热来诱发调用。

### 4.2 IORegistry 属性路径

在 `0x10003197c` 匹配 `IOAcceleratorES` 并存到对象 +0x18，`0x100031994` 匹配 `AppleCLPC` 并存到 +0x1c。匹配助手 `0x100033d04` 调用 IOServiceMatching。反汇编中 CFString 可能显示 bad cfstring ref，按 Mach-O 段表映射 `__cfstring`，对照数据指针、长度和调用点。下表 `0x60` 表示属性字符串开头的一个 ASCII 反引号，实际键必须包含它。

| 目标和属性 | 23G90 写入点 | 数据格式及条件 |
|---|---|---|
| IOAcceleratorES 的 `SetMaxGPUAbsolutePower` 与 `AbsoluteTarget` | `0x100032f30`、`0x100032f5c`，`0x100032fdc` 写字典 | 前者 CFBoolean true，后者 CFNumber 类型 3，传入整数原样写出。`0x100032864` 路径按基数和百分比计算，100 时传 65000。绝对单位和解除含义仍需对照 |
| AppleCLPC 的 `CPUPowerTarget` | `0x100033080` 至 `0x100033114`，legacy 标志非零 | 输入整数除 1000 后乘 65536 并截断，16.16 W。此分支存在，不能假设 V57 默认选用 |
| AppleCLPC 的 `0x60` + `pkg-avg-therm-power-target` 或 `pkg-hip-power-target` | `0x1000327fc`、`0x100032820`、`0x100032848` 传 legacy=0，复用上述字典写入 | 除 1000 后乘 16777216 并截断，8.24 W。`0x100032d34`、`0x100032d60`、`0x100032d80` 也可经单属性助手写入 |
| AppleCLPC 的 `0x60` + `pkg-low-power-target` | `0x100033248` 至 `0x1000332b8` | 除 1000，按 24 位小数转换。另查 `0x1000334f8` 的单属性写入 |

`0x1000335ac` 的 setServiceProperty 助手最终在 `0x100033628` 调用 IORegistryEntrySetCFProperty。记录助手实参里的 scale 标志，已经转换的值禁止再缩放。`0x10003278c` 的 −1 分支直接返回，百分比大于 99 时可用 `0xfde8`。`0x100032d58` 还会发送 `0x41000000`，按 8.24 为 65 W。仅记录这些候选解除值，未确认时不解释为取消或放宽。

实施先在 [现有 IOAcceleratorES](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferUserClient.inc) 的 `setProperties()` 增加独立的温控字典判断。现有逻辑只接受两个插件字符串属性。要求完整键组、类型、范围和受信调用者全部匹配，混入插件键或未知键整笔拒绝，不放宽旧检查。观察阶段记录键、类型和原始整数，维持原返回结果。不得在此持有 GPU 锁或发送 HFI。

AppleCLPC 的属性接收和 UserClient 使用不同入口。先核验服务发布会改变哪些客户端的匹配和初始化，再在隔离载荷启用。保持属性来源、具体键、原始值、单位、更新序号和重置条件。属性写入通常没有连接关闭回调，不能套用 UserClient 的断开释放规则。

### 4.3 CLPC 用户客户端

`PerformanceControlKit` 的 `+[CLPCPolicyInterface createClient:]` 位于 `0x268b88ad0`。方法实现来自 `CLPCUserClient`，按 Objective-C 方法表找到实现，跟到 `0x2690437d0` 跳板，再解析到 IOKit 的 `IOConnectCallMethod`（`0x197eb0630`）。以下 scalar 槽均为 64 位。PCK 两个设置方法没有结构输入或输出。

| 方法与地址 | selector | 实际传输 |
|---|---:|---|
| `setPowerTarget:toTargetWatts:withReasonCode:error:`，`0x268b99780`，调用点 `0x268b997f0` | 8 | scalarIn 3。槽 0 是 float 瓦特乘 1000 后 `fcvtau w8`，槽 1 是目标低 32 位符号扩展，槽 2 是 reason 低 32 位零扩展 |
| `setWorkloadPowerBudget:options:error:`，`0x268b9927c`，调用点 `0x268b993a0` | 2 | 发送分支为 scalarIn 3。槽 0 同上，槽 1 为 options 等于 2 时取 5、其余取 9，槽 2 固定 2。options 为零且提供错误指针时另有前置分支 |
| thermalmonitord 直接匹配 AppleCLPC 并打开 type 0，`0x1000193ac` 至 `0x100019488`，另见 `0x100003fbc` | 6 | 无输入。设置可变长度结构输出，调用方检查实际长度大于 0x6f，使用后释放 |

**selector 6 的 0x70 只是最低长度。** `0x100019508` 起检查输出 +8 的 u64 与实际字节数一致，从 +0x18 取首记录偏移。记录 +0 为 u32 类型，+8 为 u64 步长。类型 13 分支复制 0x28 字节，类型 14 分支按 +0x10 的 0／1 分别复制 0x20 字节。其余字段仍需对照有效生产者和消费逻辑。未来编码器必须证明记录非空、正向推进、完整落在输出范围且每项有真实来源。资料不足时返回不支持，不填占位数据。

`thermalmonitord:0x10004e1a8` 取得的 policy client 存入 `0x1000ab398`。本次跟到的四处使用在 `0x10004ec94`、`0x10004ecfc`、`0x10004ed54`、`0x10004eda0`，均调用 `setDockMode:options:error:`。在该守护进程的选择器引用中未找到上表两个完整的功率设置方法名。不能把 PCK 的可用接口列为 V57 正常限频的必经步骤。

后续仅为确有消费者的接口新增 `IO/AnnibaleCLPC.cpp`，同步补丁 30 的 IOKit 文件清单和服务发布入口。打开时按实际操作校验调用任务、类型和原生权限。区分 `com.apple.private.clpc.policy` 和 `com.apple.private.clpc.seeding`。校验 scalar 数、结构长度、枚举以及整数上界，未知目标、无数据的查询、未支持的动作按 IOKit 语义拒绝。不能只按 UID 或进程名授权。连接关闭和 clientDied 只清该连接持有的约束。

### 4.4 CPMS 与 ApplePPM

`0x100031d90` 清零 MitigationController 的 +0x148，`0x100032a70` 更新该标志。`0x100032acc` 在启用时把带 details 的 package 请求交给组件 13。`0x100032cf8` 的普通分支在启用时入 CPMS 数组，否则可能直接写 AppleCLPC。另有 +0x149 的上下文分支写 HIP。必须逐个观察实际启用条件。

| 位置 | 读取结果 | 验证方法 |
|---|---|---|
| `0x10001b38c`、`0x10001b3bc` | CPMSHelper 匹配 ApplePPM，type 0 打开，连接存在 +8 | 服务缺失、打开失败和未注册 client 分开统计 |
| `0x10001b604`、`0x10001b764` | 组件映射表基址 `0x100085730`，步长 0x18，首字节 0xff 为无效。组件 13 对应 client 2，名称 clpc | 查表后检查 client 状态 +0x118。不能将组件号当作 CLPC selector 或 client ID |
| `0x10001beb0` | selector 0x1d，输入一个 client ID，输出缓冲 0x620。状态 +0x118，minPower +0x124，maxPower +0x130，日志单位 mW | 核对实际返回长度、注册状态、最小和最大功率来源 |
| `0x10001bbcc` | 异步 scalar 方法 0x20，8 个引用槽和 1 个 client ID 输入 | 核对通知端口、回调与断开注销。没有真实消费数据时不得模拟成功 |
| `0x10001b640`、`0x100007468` | selector 0x23，结构输入 0x218，起点为对象 +0x10。每项 16 字节，+0 u8 client、+4 u32 mW、+8 u64 details。相对 +0x210 是条目数 | 容量 33 项，读取前检查完整长度及 count≤33，忽略未用槽和填充。返回后调用方清计数 |

这里恢复的是用户态需求。ApplePPM 还依赖注册、遥测与异步通知。缺少完整状态时保持服务缺失，优先验证现有 IOAcceleratorES 和明确的属性路径。没有服务时也没有可用连接，不能把抓取成功连接上的调用设为实施前置条件。

### 4.5 上限归属和标定方法

1. 按真实来源保存独立约束。索引至少包含接收端、连接或属性键、目标和代次。CPU0、CPU1、GPU 分别计算，package 只有在联合模型有效时才同时产出三个上限。相同来源原子替换，不同来源取最严值。压力通知不参与仲裁。
2. 上层统一用整数 mW，定点输入用 64 位中间值按 `raw × 1000 / 2^fraction_bits` 换算，保留原始位型和量化误差。先识别已证明的特殊值，再换算。禁止把未知的 0、最大整数、65 W 或某个日志整数直接视为无限制。枚举未知、输入越界、会话代次过期时保留其他有效约束并返回错误。
3. 提交前校验整笔请求和目标的标定覆盖。一次发布完整不可分割的上限集合。回调仅更新受保护的状态并通知执行器。执行器复制后释放锁，再访问 SCMI 或 HFI。记录接收、接受预算、硬件确认三个独立时刻。多域只成功一部分时保留已收紧的约束，记录未达目标，禁止为一致性撤销保护。
4. 属性按确认的解除值、同键覆盖或服务重建处理。没有完整解除契约时仅观测。原生调用可能只在值变化时发生，不能以静默 10 秒作为自动解除条件。重置后清失效代次，先恢复本地保护再接收新约束。
5. 标定按 CPU 单域、双域、GPU、CPU+GPU 四类分别取样，固定屏幕、供电、无线状态、在线核数、起始温度和工作量。逐档记录实际负载、有效驻留、GET／投票、温度、采样跨度、独立电源轨和电池侧读数。优先用可核实的独立域能量差除以同窗时间。仅有整机数据时只能比较整机场景，不生成域瓦特表。
6. 排除跨重启、限频切换、充放电切换、传感器过期和无法确认执行的窗口。按活动核数、频率和温区建表，记录重复测量的保守功率上界，随档位取累计最大保持单调。对每个预算选择上界不超过目标的最高可用档。跨域共享预算只选已测联合组合，禁止各域重复使用全部预算。无合法组合时报告不可满足，不能声称已经满足预算。
7. 用留出的不同负载验证实际功率、超限持续时间和性能损失。缺少独立功率、目标枚举、释放语义或验证数据的任一目标保持观察。外部上限的 min 仲裁可先用宿主样本验证。

### 4.6 背光、充电和其他动作

- 背光与[显示设计](2026-12-20-display-vsync-brightness-design.md)统一在 `MiniAppleARMBacklight::bl_take` 所在亮度路径按 millinits 限幅，分存用户目标与实际值。收紧时重算当前输出，解除后按用户最新目标恢复。显示专题的面板阈值需独立核对，不能用 CPU 阈值代替板温。未标定前保持原亮度范围。
- [充电设计](2026-12-20-charging-design.md)负责 JEITA、输入限流和连接器保护。`A/annibale_battery.c:573` 在 40～48 °C 档的浮充为 4460 mV。689 行当浮充高于 4200 mV 时清除 hot_stop，低浮充档再结合电压回差判断。45 °C 是调频保护阈值，无法据此认定停止充电。先区分 chargeLimit 表示 ICL、FCC、比例还是停充，再在 `charge_limits_for()` 同单位取最小值，保留 OVP 和原有锁存。
- 射频、扬声器和相机分别跟踪 RadioPowerCC、SpeakerCC 与 CameraTS。没有实测温度来源、执行单位和恢复协议时不改变发射功率或音频增益。保留 `annibale_guard` 的现有保护。相机合成项只使用对应相机来源。

## 5. P12 芯片温度、板温与固件保护

### 5.1 TSENS 采样与 critical 状态

设备数据来自 [K90 DTS](../analysis/data/annibale.dts.gz) 解压后 26052～26090 行。寄存器位域参考同平台 [tsens-v2.c](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/drivers/thermal/qcom/tsens-v2.c#L11)。SPI 转 INTID 加 32。下表列中断资源，不在只读阶段注册或使能。

| 组 | TM / SROT 物理基址 | 总路数 | 当前热点范围 | uplow / critical INTID |
|---|---|---:|---|---|
| 0 | `0xc228000 / 0xc222000` | 15 | 中核 1～14 | 803 / 516 |
| 1 | `0xc229000 / 0xc223000` | 7 | 大核 1～6 | 804 / 517 |
| 2 | `0xc22a000 / 0xc224000` | 16 | GPU 1～8 | 805 / 518 |
| 3 | `0xc22b000 / 0xc225000` | 9 | AOSS 0、NSP 1～7、DDR 8。当前调速器未映射 | 806 / 519 |

采样用通道号 n 从 0 到路数减一。诊断可见集合与现行 governor 热点集合分开。保留所有原始寄存器值、时间与访问状态。新区域须先确认电源、映射、访问权限和只读副作用。未能确认时跳过，不能依赖异常后继续执行。

| 区域与偏移 | 解码与访问范围 |
|---|---|
| SROT +0x00、+0x04 | VERSION 的 major[31:28]、minor[27:16]、step[15:0]。CTRL bit0 enable、bit1 reset |
| TM +0x04、+0x08、+0x10 | INT_EN 低三位、上下阈值状态和 mask，低 16 位对应 lower，高 16 位对应 upper |
| TM +0x14、+0x1c | critical 状态及 mask，低 16 位按传感器编号，按组通道数截取。v2.3 及以后另核对 bit31 watchdog 和 bit30 CC monitor |
| TM +0x20+4n、+0x60+4n | lower[11:0]、upper[23:12]、critical[11:0]。保留原码，按该版本温度编码换算 |
| TM +0xa0+4n | VALID bit21，低 12 位按二补码符号扩展后是 0.1 °C。bit17／18／19 对应 lower／upper／critical 命中 |
| TM +0xe4、+0x13c | TRDY bit0。版本确认支持时才读 WDOG_LOG 低八位 |

只读清单排除 CLEAR 偏移 0x0c 和 0x18。复用前三组现有映射，不由 sysctl 读请求实时访问寄存器。拟在诊断载荷中一次采样、分组输出，每组一条头记录、每通道一条明细，共 4 个组头和最多 47 条明细。用同一采样序号配对，避免固定 4 KiB 文本截断。不得在中断上下文打印全表。

**判读顺序**

1. 检查版本、enable、reset、TRDY、至少一个可信温度，以及相邻采样的一致性。全零、全一、未映射、读保护和未就绪各自记为未知，不据此断言固件没配置。
2. 对照阈值、mask、使能和实时状态，逐项报告能读到的配置。读到临界阈值只能确认配置。无中断命中不能证明中断路径或关断有效。禁止用升温至关断作为验收手段。
3. 对原交互负载按路记录最后 VALID、连续缺样开始与结束、最大缺样毫秒数、缓存过期次数、仅缓存峰值和整组缺失。跨 30 秒窗口保留未结束的缺样段。整组无值立即请求最低档，恢复首样不与缺样前相减。
4. DTS 的 CPU 95／105／120／125／135 °C 和 GPU 95／105／125／135 °C 分散在 Linux 热区中，不能直接推导 K90 启动后固件的自动关断点。保持 95 °C 强制最低档，未验证前不扩展高温运行范围。

### 5.2 板级 NTC 与 PMIC die

DTS 的 `vadc@9000` 兼容 `qcom,spmi-adc5-gen3`，两个 SDAM 基址为 `0x9000`、`0x9100`，phandle 为 `0x655`。通道号按 `SID << 8 | channel` 解析。单独带 `qcom,adc5-gen4` 的节点要选择 Gen4 数据表。每版合并 DTS 重新核对 phandle、标签、通道与预分频。

| DTS 标签 | 虚拟通道 | 用途 |
|---|---|---|
| `pmk8550_xo_therm`、`pmk8550_charger_therm0` | `0x44`、`0x46` | XO 板温与充电器附近 |
| `pm8550_cpu_therm`、`pm8550_flash_therm`、`pm8550_wifi_therm` | `0x144`、`0x145`、`0x146` | CPU 附近、flash 热区、Wi-Fi。flash 未证实为 NAND，保持 TN0n 缺失 |
| `pm8550_display_therm`、`pm8550_pa_therm1` | `0x149`、`0x14a` | 显示和射频板温 |
| `pmih010x_usb_therm`、`pm8550_conn_therm2` | `0x747`（Gen4）、`0x14b`（Gen3） | DTS 17001、17022 行的两路连接器热区，分别标定 |
| `pmih010x_lite_die_temp` | `0x718`（Gen4） | PMIC die，绝对校准，不走 NTC 曲线 |
| `pmih010x_quiet_therm`、`pmih010x_pa_therm2` | `0x74a`、`0x75e`（Gen4） | 独立板温、第二路 PA |

**主动 ADC 转换会写 SDAM。** 本轮只读了 DTS 与驱动。未来由一个可睡眠的 ADC 工作线程串行处理各通道，供温控和充电共同订阅。每项保存虚拟通道、代次、原码、转换值、单位、转换完成时间和错误码。发布方不使用上次成功时间掩盖新的转换失败。连接器保护的采样时效按充电专题验收。

参考 [ADC5 Gen3 驱动](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/drivers/iio/adc/qcom-spmi-adc5-gen3.c#L433)、[通道定义](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/include/dt-bindings/iio/qcom%2Cspmi-vadc.h#L345)。

另见[默认值](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/include/linux/iio/adc/qcom-vadc-common.h#L26) 和 [VADC 换算](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/drivers/iio/adc/qcom-vadc-common.c#L1083)。下列数值是厂商实现参考，正式启用前需确认控制器所有权和实际板型。

1. 按 `A/annibale_buttons.c` 的 v7 arbiter 机制核对精确 PPID、APID 和 owner。SDAM 的总线目标与被测通道 SID 分开。只有 AP 确认可独占即时转换槽才启用。`annibale_spmi_lock()` 仅保护一次总线传输，等待 HS、EOC 和跨传输互斥不得持自旋锁。无法排除固件或其他客户端竞争则停在观测阶段。
2. 用首个 SDAM 的通道 0 做即时转换。等 +0x45 等于 1 且 +0xe5 为 0。参考驱动检查最多 150 次，相隔 100～110 µs。已有 EOC、故障或忙状态未归属本请求时停止，不能清除别人的请求。
3. 读改写 +0x4f 至 +0x55 的七个字节。依次是 SID 低四位、`0x80`、即时定时器 1、DIG_PARAM、FAST_AVG、通道低字节、settle。DIG_PARAM 的 [5:4] 比率校准为 1、绝对为 2，[3:2] 缺省 Gen3 取 2、Gen4 取 1。FAST_AVG bit7 置位，低三位缺省 0。settle 低四位按表找索引，200 µs 为 2，未给属性取 0。保留其他位。
4. 向 +0xe5 提交 1，按 +0x46 bit7 检查转换故障，等 +0x4a bit0 完成。厂商使用 50 ms 等待加轮询，最多 10 轮。读 +0x5c、+0x5d，小端合并，Gen3 拒绝 `0x8000`。正常收尾依次写 +0x4b=1、+0x50=0、+0xe5=1，确认 HS 返回空闲后交还。超时、故障或清理失败时撤销有效位，隔离该槽，核对所有权和恢复协议后才重用。
5. 100 kΩ 比率通道在 `0 < code < full_scale_raw` 时按 64 位计算 `R=code×100000/(full_scale_raw−code)`。Gen3 满量程 `0x4000`，Gen4 为 `0xffff`。按 `adcmap7_100k` 下降电阻顺序线性插值，越端点单独标记，不发布饱和值为正常读数。Gen3 例子 `0x2000 → 100000 Ω → 表值 25600`。该表以 1024 为步长，厂商函数直接返回表值。保留原始表值，用原厂同通道读数核实缩放后才转成项目 m°C。不能将两套温标混用。
6. `0x718` 用 `ADC5_GEN4_TEMP_ALARM_LITE` 对应的 `SCALE_HW_CALIB_PMIC_THERM_PM7`。1:1 预分频时先计算 `µV=code×1875000/0x70e4`，再对 `adcmap7_die_temp` 插值。表点 629300 µV 对应 40000 m°C。超过 `0x7fff`、表外和失败读数标无效。两类算法分别验证负温、端点、分母为零及断线。

### 5.3 PMIC LITE 与 XO 判据

`pmih010x_lite_tz` 在 DTS 16601 行引用 `0x66b`，对应 12438 行 `pmih010x-temp-alarm-lite@c00`，中断 SID 7、外设 0x0c，温度输入 `0x718`。参考 [qcom-spmi-temp-alarm.c](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/drivers/thermal/qcom/qcom-spmi-temp-alarm.c#L102)。

| 只读位置 | 解码 | DTS 对照 |
|---|---|---|
| +0x04、+0x05 | 先要求 TYPE 0x09、SUBTYPE 0xc0 | 不匹配时停止套用 LITE 布局 |
| +0x10 bit0、+0x46 bit7 | IRQ 状态、FORCE_ENABLE | 保留原码，单个位无法确认整条关断路径 |
| +0x50 [3:2] | 索引 0～3 分别为 115／125／135／145 °C | trip0 为 125 °C passive，若按此配置则索引 1 |
| +0x51 [3:2] | 索引 0～3 分别为 135／145／160／175 °C | trip2 为 145 °C critical，若按此配置则索引 1 |

厂商驱动对 trip1 的 135 °C hot 仅安排软件动作。`xo-therm` 的 trip-config0／1 为 78／80 °C，回差 8／10 °C，shutdown-trip 90 °C 的类型为 hot。另有 active 和 display-test 的 125 °C 配置。它们属于不同温区和传感器，不能复制到 CPU。只在自然发生异常后配对 PON 原因和上次有效温度，单独 HARD_RESET 不足以确认过热关断。

### 5.4 LMh 的可判定范围

DTS 19530 行起的 `tpdm_mm_lmh`、`tpdm_llm_lmh0`、`tpdm_llm_lmh1` 的 reg 为 `0x1084f000`、`0x1218f000`、`0x12190000`。这些节点是依赖时钟的 CoreSight 跟踪端点。首批不访问 TPDM。读取 ID 只能识别端点，不能验证 LMh。

后续把软件 cap、SET ACK、相邻 GET、同核短链、温度与供电状态按时间配对。查询低于请求时先检查竞态、表索引、固件重置和其他投票。GET 相同但吞吐下降时先排除抢占、迁移、空闲和测量开销。只有取得独立 LMh 限制原因或能区分该机制的硬件遥测，才归因 LMh。其余结果记作固件档位差异或吞吐变化。

## 6. P12 Gen8 GPU ACD 实施规格

### 6.1 参考版本与输入表

参照项目已采用的 OnePlus SM8750 graphics-kernel `d50b305`。以下仅确认厂商 Gen8 协议和本机 DTS 数据。K90 GMU 的接受情况、AOP 实际电压计划、性能与稳定性仍待验证。

- [gen8_gmu_acd_probe](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/graphics-kernel/adreno_gen8_gmu.c#L2178) 检查器件特性，从低频到高频遍历，按 `i+1` 置位，只把非零 acd_level 紧凑写入。
- [hfi_acd_table_cmd](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/graphics-kernel/adreno_hfi.h#L583) 使用 [KGSL_MAX_PWRLEVELS=32](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/graphics-kernel/kgsl_pwrctrl.h#L17) 和最大 stride 2。
- 厂商[按完整结构发送](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/graphics-kernel/adreno_gen8_hfi.c#L613)。
- `G/adreno8_cx.c:327` 的 step_outside 从 QFPROM 低九位读 bin。232 使用 14 档，其余只用 10 个共享档。`adreno8_gx_level[]` 保存电压等级。ACD 需单独保存，按精确 Hz 配对。不能从电压等级、DDR 索引或数组顺序猜值。

本轮流式读取 DTS 11074～11215 行，按频率与 `adreno8_boot_speeds` 核对。bin `0xe8` 的速度 0 是 GMU 空闲占位，1、2、3 分别为 160、222、342 MHz，均无 ACD。下表 11 项掩码为 `0x7ff0`。

| speed | MHz | qcom,acd-level | data 下标 |
|---:|---:|---|---:|
| 4 | 389 | `0xc8285ffd` | 0 |
| 5 | 443 | `0xc02e5ffd` | 1 |
| 6 | 525 | `0xc02e5ffd` | 2 |
| 7 | 607 | `0xa82e5ffd` | 3 |
| 8 | 660 | `0x882c5ffd` | 4 |
| 9 | 734 | `0xa82a5ffd` | 5 |
| 10 | 832 | `0x882a5ffd` | 6 |
| 11 | 900 | `0x882a5ffd` | 7 |
| 12 | 967 | `0x882a5ffd` | 8 |
| 13 | 1050 | `0xa8295ffd` | 9 |
| 14 | 1100 | `0x88295ffd` | 10 |

首版只支持以上经过核对的候选表。先校验 GPU 代际、bin、固件身份、表长、全部频率、唯一性、掩码位宽和 popcount。运行档位上限 `adreno8_speed` 不裁剪固件已收到的性能表。校验失败时在任何 QMP 或 HFI ACD 请求前退出候选，不改变现行启动。

### 6.2 报文布局

| 消息 | 线上的 DWORD 下标 | 内容 |
|---|---|---|
| FEATURE_CTRL | 0、1～3 | 自动头，随后 `12,1,0`。调用 `adreno8_hfi_send` 的 id 为 11、count 为 3 |
| ACD_TBL | 0 | id 7。头由现有发送函数生成，长度字段为 69，序号按现有规则递增 |
| ACD_TBL | 1～4 | version 1、enable_by_level 0x7ff0、stride 1、num_levels 11 |
| ACD_TBL | 5～15 | 按表写 11 个 u32，重复数值仍各占一个槽 |
| ACD_TBL | 16～68 | 剩余 53 个 u32 全清零 |

总长 69 DWORD，即 276 字节。传给 `adreno8_hfi_send(7, payload, 68, ...)` 的 payload 为 272 字节，排除头。队列自身对齐填充不计入头长度。`G/adreno8_wire_private.h` 的上限为 255 DWORD。厂商 [send_cmd_wait_inline](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/graphics-kernel/adreno_gen8_hfi.c#L307) 用 size_bytes >> 2 填长度。宿主按小端字节串比对整包，包含尾部零和下一条消息的起点。

本轮按 DTS、内核频率表和本文数据离线组包，14 个频率与 11 个数据字逐项吻合。取 seq=1 时头为 `0x00104507`，从字节 64 开始的 212 字节全零。这里只检查序列化布局。

### 6.3 上电和失败处理

1. 新增诊断参数 `thermal_acd=1`，缺省关闭。只在匹配的完整 HWSCHED 冷启动候选执行。部分阶段、ordinary direct ring、未知固件和未验证的恢复路径保持原样。不要改变既有 stage 编号。
2. 厂商 [first_boot](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/graphics-kernel/adreno_gen8_hwsched.c#L255) 在开启 CX GDSC 与 GMU 时钟前调用 [AOP QMP](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/graphics-kernel/adreno_gen8_gmu.c#L1760)。

   `G/adreno8_cx.c:406` 的 step_gpucc 只读。把 QMP 放在 `adreno8_step_cx_power()` 已读取 CX GDSCR 和 HW_CTRL、确认可以软件开启之后，第一次清 `GDSC_SW_COLLAPSE` 之前。发现 CX 已经开启或硬件接管时，不能证明上电次序，跳过整套候选并记录原因。保留原阶段编号。
3. AOP 消息为 `{class: gpu, res: acd, val: 1}`。文本 30 字节，带 NUL 向上对齐 4 字节为 32。`A/annibale_adsp.c:439` 的 `annibale_aoss_send_msg()` 当前固定写 64 字节并用互斥锁、轮询和 sleep。复用同一锁与邮箱协议，给 GPU 明确传对齐长度，核对邮箱边界和 ACK，保持 ADSP／modem 现有 64 字节行为。不得持 GPU 自旋锁等待。邮箱清零只确认传输完成。
4. `G/adreno8.c` 的顺序是 queues → tables → core_start。性能表 id 15、带宽表 id 3 都 ACK 后，进入 `G/adreno8_hwsched.c` 启动特性循环前，按[厂商 HWSCHED 次序](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/graphics-kernel/adreno_gen8_hwsched_hfi.c#L2245)依次发 11 和 7，再走原有 HWSCHED 特性、core firmware、START 和最低 DCVS。厂商另开事件 44 用于统计，首批不依赖该日志。
5. `adreno8_hfi_pump()` 要求匹配响应队列、序号和回显头，沿用 bit19 记录位处理。id 11 至少四字，按本项目检查 data 和 error 均为零。id 7 至少三字且 status 为零。现有普通 ACK 超时 1 秒，START 为 5 秒。状态机按启动代次依次记录 preflight、QMP、feature、table、START、DCVS，不能跨复位沿用成功状态。
6. QMP 发出后状态不明、特性失败、表失败或 START 失败都终止该轮启动，保留首个失败和已有故障转储。`adreno8_hfi_failed()` 已改变启动状态，禁止同轮忽略错误重试。冷复位并恢复未启用 ACD 的基线，再核对 AOP 状态。若有跨复位残留，按厂商独立冷启动的 val 0 顺序先验证恢复，禁止在运行中单改一侧。
7. 首次只验证握手、最低速度和桌面。再单独验证跨 342／389 MHz、多个有表档、回到空闲、冷启动重复及故障恢复。若未证明 AOP 与 GMU 同步、功耗和稳定性收益，维持关闭。ACD 不能代替温控或关断保护。

## 7. 文件划分、统计和验收

### 7.1 改动顺序

| 批次 | 拟改文件 | 约束 |
|---|---|---|
| T1 | `A/annibale_cpufreq.c`、`G/adreno8_hfi.c`、`IO/AnnibaleGPU.cpp` | CPU 文件已 1121 行，先把报告统计或 SCMI 协议按职责拆出。保留唯一通道所有者。GPU idle 已有 try-lock，不再创建第二个 governor |
| T2 | `A/annibale_sensors.c`、`bsd/sys/annibale_sensors.h`、`U/src/services/input26_service.c`、`U/mkjobs.py`、`tools/k90auto/package.py` | 同步 ABI 和两条构建入口。现有环境、接近和触摸服务不能被温度注册阻塞 |
| T3 | `A/annibale_buttons.c` 的 SPMI 公共传输、拟新增的 ADC 驱动和温度快照 | 首先核对 owner 与锁。与充电共用驱动，禁止两套转换线程分别操作同一槽 |
| T4 | `IO/MiniFramebufferUserClient.inc`、按需新增 `IO/AnnibaleCLPC.cpp`、相应的电源和显示执行器 | 逐项实现实际消费者。保留原生权限检查、未知方法失败语义和已有插件属性类型校验 |
| T5 | `G/adreno8_cx.c`、`G/adreno8_hwsched.c`、`G/adreno8_hfi.c`、`A/annibale_adsp.c` | ACD 表生成可独立成文件，复用已有 HFI 发送和 mailbox 锁 |

新增 BSD 或 IOKit 源文件分别同步 `xnu26/patches/04-bsd%conf%files.patch`、`30-iokit%conf%files.patch`。单文件保持 1200 行以内。按[开发指南](../development.md)核对补丁应用树、实际内核链接和打包输入。新增启动参数后检查 `python3 tools/bootargs.py --check` 以及发布、日常和诊断载荷的最终 cmdline。未验收的实验缺省关闭。

### 7.2 日志和时间口径

- 复用现有 30 秒窗口和 `tl: cf`，保留原有字段顺序与解析器。拟新增独立记录 `thermal-domain`，按启动代次、窗口号、域、单调时间关联。每行遵守 `REPORT_LINE=256`，分行写计数和状态，不能截掉换行。
- 每域记录 request、cap、cap_mask、target、accepted、确认有效位、GET key、GET 年龄、最近错误和 pending。分别统计普通变化、SET 被拒、GET 错答、短应答、未知 key、超时、排空延期和错过的观测。
- 每次状态改变或窗口结束，按上次状态持续的真实区间累加。`cap_active_ns` 为 cap 小于配置上限的时长，`limited_ns` 为 request 大于 cap 的时长，`unmet_ns` 为已知 accepted 高于 cap 的时长。执行结果未知另记 `unknown_ns`。同时命中多个原因时都可计分项，总时长按并集。跨窗拆分，不能重复结算。现有 hot ticks 与热进入次数独立保留。
- HID 日志仅在注册、失效、恢复、首次 copy 或派发失败时输出。每个窗口给出有效快照、过期和丢弃计数。不得从 type 15 派发成功推断原版已读取。不得在调度回调、HFI 持锁区或采样热路径打印逐传感器长日志。

### 7.3 现有检查与应新增的断言

下面是进入实现阶段后可运行的现有宿主入口，从顶层执行。需先加入对应断言。当前脚本不覆盖本文拟新增的行为。

```sh
python3 hackios-xnu-kernel/tools/tests/test-annibale-cpufreq.py
python3 hackios-xnu-kernel/tools/tests/test-psci-idle.py
python3 hackios-xnu-kernel/tools/tests/test-adreno8-hfi.py
python3 hackios-xnu-kernel/tools/tests/test-adreno8-hfi-layout.py
python3 hackios-xnu-kernel/tools/tests/test-adreno8-hwsched.py
python3 hackios-xnu-kernel/tools/tests/test-annibale-gpu-dispatch.py
python3 hackios-xnu-kernel/tools/tests/test-annibale-battery-power.py
python3 hackios-xnu-kernel/tools/tests/test-battery-temperature.py
python3 hackios-xnu-userland/tools/tests/test-input26-hid-queue.py
python3 hackios-xnu-userland/tools/tests/test-input26-als-fields.py
python3 hackios-xnu-userland/tools/tests/test-input26-proximity.py
python3 hackios-xnu-userland/tools/tests/test-input26-environment.py
```

| 边界 | 最小回放 | 必须观察到的结果 |
|---|---|---|
| CPU | 最高档后 GET 未知再遇 95 °C，另测 SET 迟到、拒绝、模式 2、模式 3 | 已知表和可用通道仍能降档。失效通道报警，历史 ACK 不变成新确认。模式 2 无 CPU 写入 |
| 温度 | 低 12 位 `0xff6`，VALID 间断 199／200／201 ms，冷热并列，缓存命中后重复读取 | −1.0 °C，边界 200 ms 可用、201 ms 过期。读取次数不改变结果，整组缺失不沿用上一峰值 |
| 快照 | 88 字节布局、旧内核、单组缺失、交错换值和失效、睡眠恢复 | 无撕裂，错误不会影响 ALS／接近。旧样本不复活 |
| HID | 用实际 IOKit 往返 41.2 °C，核对 type、非零原时间、浮点值、copy 所有权、正间隔和零间隔 | 读回 type 15，原时间不变，过期返回 NULL，reset 后无旧服务引用 |
| 原生动作 | 回放 1 W 的 16.16、8.24 与 PCK 输入，以及缺键、错类型、混合字典、无权限和未标定预算 | 分别收到 0x10000、0x1000000、1000 mW。未知请求不改变现有约束。双域和 GPU 独立限制可正确释放 |
| GPU | floor=1、负载请求 10、温度允许 10。再令 floor=5、强切为 1，另测排空失败 | 首例可达 10，次例可低于 floor。排空失败不改 ACK，记录未满足时长 |
| ACD | bin 232、非 232、缺频、重复、尾部非零、错误序号、失败 ACK、复位重入 | 表源与 DTS 独立对照。69 字整包、QMP 先于 CX、11 先于 7，失败不继续 START |
| PMIC | LITE 两个索引、错误 subtype、Gen3／4 相同原码、旧 EOC、转换超时 | 阈值按各自表解码，错误通道不发布，失败后不能跨请求复用结果 |

### 7.4 真机顺序与停止条件

每批最多三轮，一轮一个执行变量。先按[调试手册](device-test-playbook.md)与[运行规则](k90auto-run-protocol.md)准备可恢复基线。下表描述未来验收。有声、有振动的专项测试和高温动作不属于本轮静态分析。

| 轮次 | 仅改变 | 观察与判定 |
|---|---|---|
| T1a／b／c | 先用日常策略取基线，再加观测，再验证故障恢复改动 | 同起始温度、屏幕和电源条件下对照短链、窗口驻留、指令耗时、GPU idle、原 120 Hz 手势。故障注入只在宿主做 |
| T2a／b／c | 先快照，再 HID，再启用原版作业 | 依次核对读数、独立 HID 客户端、原版消费和控制循环。压力保持 0 可为正常结果。没有自然变化就保留变化与恢复待验 |
| T3a／b／c | TSENS 已映射区、PMIC LITE 状态、获准独占后的单路 ADC | 分开保存访问条件和原码。ADC 与原厂同通道对照。不能用未触发的关断状态关闭 P12 |
| T4 | 每次只增加一条已证明的动作路径 | 先观察原请求及释放，再核对标定模型，最后执行。对照限制前后同域反馈、其他上限和原场景恢复 |
| T5 | 只启用匹配的 ACD 候选 | 按第 6 节采集 QMP、两次 HFI ACK、启动状态与故障信息。首次失败即停止 |

出现整屏闪烁、系统进程重启循环、GPU 停转、保护性降档无法执行、供电异常或关键温度持续无效，立即退出负载并按手册恢复。保留脱敏的构建身份、实际参数、时间线、首错和回退结果。不能用高温持续运行或单次跑分作为保护有效的依据。

**结案范围**　P10 分开验收原生输入、系统压力、每类动作和解除。P11 分开验收 SCMI 回读、真实频率、线程位置和实测收益。P12 分开验收缓存、硬件配置、固件行为与 ACD。缺少可区分的实际观测时保持待验。

## 8. 2026-12-26～27 实施、真机验证与 Wave 3 集成进展

基于 2026-12-26 基线及 `p33c-live2` 实测日志（窗 18 域 1 峰值 102.4 °C，窗 19 峰值 96.5 °C），Wave 2 已合入并完成真机 `12377-w2a` 验收（内核 `3486b47e`、用户态 `b5b64c4`、顶层 `f24139c`），Wave 3 同步完成 PMIC ADC5、T2b 显式开关与 D1b 双簇补丁集成。

| 批次 | 状态 | 实测改动与边界 |
|---|---|---|
| T1 · CPU 热保护与 SCMI | ✅ 真机通过（Wave 3 补齐停泊跳过 GET） | `A/annibale_cpufreq.c` 拆分 `annibale_cpufreq_{tsens,scmi,report}.inc`，单文件均 ≤ 840 行。修复 5 项缺陷：升温恢复按单调时间 `RISE_MS=200 ms`；热降频先钳 `MIN(limit, now)` 再递减；`park_level` 受 `pd->cap` 约束；短暂 SCMI 错误走 `50/100/200 ms` 退避与错峰 GET（`kern.annibale.cpufreq_get_ms`，默认 500 ms）；窗口日志预留尾部防止 `hottest` 截断并输出 2 行 `< 256 B` `thermal-domain`。`12377-w2a` 真机实测 `unmet_ms=0`、`set_fail=0`、`hottest` 无截断（窗 28 高压 4K 软编仅 2/708 tick / 102 ms 达 102.7 °C）。真机同时发现域 1 停泊断电时 CPUCP 对 `PERF_LEVEL_GET` 返回 `-2`（`get=0/44`），Wave 3 已在 `park_parked(d) && !pending_protective` 时跳过常规 GET（保留 `!accepted_valid` 校验 GET） |
| T2a · 快照与 `Tarc` HID | ✅ 真机通过 | `bsd/sys/annibale_sensors.h` 与 `A/annibale_sensors.c` 提供 root 只读 `ANNIBALE_SENSORS_GET_THERMAL_V1`（`_IOR('S', 14)`，88 字节静态断言）。`U/src/services/input26_thermal.inc` 注册 `Tarc`（`0xff00/0x05`，type 15），三组均有效且 ≤ 200 ms 发布、保留原 `peak_at`、`ReportInterval=0` 熄屏零唤醒。`12377-w2a` 真机实测输出 `input26: Tarc service registered (89.9 C)` |
| T2b · 原版 `thermalmonitord` | ✅ 静态安全核查与开关集成 / 🔍 待真机试用 | 23G90 反汇编核查见 [Wave 3 专题分析](../analysis/2026-12-27-wave3-thermal-pmic-dual-cluster.md#1-t2b-comapplethermalmonitord-静态安全核查)。`tools/k90auto/package.py` 与 `U/build.sh` 新增缺省关闭开关 `THERMALMONITORD=0`，设为 `1` 时显式传 `com.apple.thermalmonitord` 给 `mkjobs.py --rest`，保留 `KeepAlive.SuccessfulExit=false`、`LaunchEvents` 与两个 Mach 服务，不修改 `DENY` |
| P12 · 只读 TSENS 诊断 | ✅ 真机通过（Wave 3 补齐看门狗与命中位） | `kern.annibale.tsens_diag` 在 `12377-w2a` 真机读回 `seq=4 g0/g1/g2(trdy=0 en=0 cs=0 cm=0xffff us=0 um=0xffffffff crit=204.7..204.7C)`，证实全部 28 路 HLOS TSENS TM 处于复位默认值（中断全掩蔽、阈值 `0x7ff = 204.7 °C`）。Wave 3 在已映射 TM 页内新增只读 `wdog`/`cc`（`CRIT_STATUS[31:30]`）、`WDOG_LOG`（`+0x13c`）与传感器命中位（`STATUS[19:17]`） |
| P22 · 交互热源按请求源归因 | ✅ 宿主通过 / 🔍 待真机采数 | 在不改动 90/82/95 °C 安全阈值的前提下，`annibale_cpufreq.c` 与 `annibale_cpufreq_report.inc` 按窗口累计 load/touch/WI/overrun/rush 实际抬频时长及热 tick 归属，经只读 `kern.annibale.thermal_sources` 导出 |
| T5 · Gen8 GPU ACD 协议层 | ✅ 宿主与 DTS 交叉核对通过 / 🔍 待真机启用 | 新增纯 C11/C++17 独立头 `G/adreno8_acd.h` 与宿主测试 `test-adreno8-acd.py`：与 K90 合并 DTS bin `0xe8`（14 档频率、11 路 `qcom,acd-level`、掩码 `0x7ff0`）逐项一致，覆盖 276 字节 `ACD_TBL`（`0x00104507` + 212 字节全零尾部）、`FEATURE_CTRL`（`11`/`12,1,0`）、32 字节 AOSS QMP 报文与按启动代次状态机（缺省关闭，待 T5 真机验证） |
| T3 · PMIC LITE 与 SPMI ADC5 | ✅ 宿主与内核集成通过 / 🔍 待真机只读探针 | 新增 `A/annibale_pmic_adc5.h`、`bsd/sys/annibale_spmi_adc5.h`、`A/annibale_spmi_adc5.c` 并挂入 `04-bsd%conf%files.patch` 与 `annibale_cpufreq_init()`；缺省 `pmic_adc5=0` 零 MMIO，供显示（`0x149`）与充电（`0x747`/`0x14b`/`0x046`/`0x74a`/`0x710`）共用。真机先跑 `pmic_adc5=1` 只读核查 `0x70c`、`0x090`/`0x091` `owner == 0` 与 `0x190` GPIO9，确认独占后再验 `pmic_adc5=2` |
| D0/D1b · 调度观测与双簇构建 | ✅ 宿主与补丁校验通过 / 🔍 待真机对照 | `12377-w2a` 真机 `kern.annibale.sched_stats` 测得 `cpus=6 rec=0x3a c0(csw=1733992 ui=33081ms bg=18217ms) c1(csw=1275228 ui=20186ms bg=6234ms)`，证实单簇停泊下仍有 23.6% 后台/工具时长（全系统 BG/UT 的 25.5%）落在大核。`xnu26/patches/{71,42,106}` 与 `xnu26/build-macos.sh` 已集成缺省关闭的 `ANNIBALE_DUAL_CLUSTER=1` 隔离构建（独立目录 `BUILD/obj-dual`，零影响单簇默认镜像） |
| I5 · 自适应 `FramePhase` 与有界 `launch_boost` | ✅ 宿主与真 XNU 12377 编译通过 / 🔍 待真机 A/B | 借鉴 `tiann/iDroid` 思路完成两项原生干净室实现并默认关闭。其一为 `iokit/Kernel/MiniFramebufferFramePhase.h` 与 `MiniFramebufferFrameInfo.inc`（boot-arg `fb_framephase=0`，sysctl `kern.annibale.fb_framephase` / `fb_framephase_state`）：32 帧滑窗取倒数第 2 慢样本叠加 `max(period/5, p90-p10)`，每 8 帧平滑调整心跳提前量且单步不超过 `period/12`，同时扣除 `frameInfoHold` 早到等待时长。其二为 `A/annibale_launch_boost.h`、`A/annibale_cpufreq_launch.inc`、`A/annibale_cpufreq_park.inc` 与补丁 `09`/`57`（boot-arg `launch_boost=0`、`launch_boost_ms=1500`，sysctl `kern.annibale.launch_boost*`）：仅对前台 `.app` 主线程在冷启动 `exec` 时提供 ≤ 1500 ms 的大核唤醒与绑核，严格遵循「先解停大核再绑核、先解绑再停大核」，子线程与 `fork` 原生不继承，遇到期、挂起、退出、重执行或 90/95 °C 与 45 °C 电池热限立即撤销 |

- **剩余待办**：在真机依次验证 `pmic_adc5=1` 只读探针、`THERMALMONITORD=1` 试运行、常规与低电量模式同负载流畅度/热限频对比、`fb_framephase=1` 与 `launch_boost=1` 交替对照，以及 `ANNIBALE_DUAL_CLUSTER=1` 独立构建的 D2/D3 调度对照；T4 功率标定与 T5 GPU ACD 仍待后续批次推进。
