# P11 双簇拓扑与线程组调度设计（K90，2026-12-20）

适用基线为 v0.3.4、内核 `9ff16cf3`、XNU 12377.121.6、BCM2837 DEVELOPMENT。本文只讨论 P11 的线程放置。SCMI、功耗和限频执行见[温控设计](2026-12-20-thermal-clpc-design.md)。下文项目路径相对 `hackios-xnu-kernel/`，苹果源文件相对应用补丁后的 XNU 根目录。

## 1. 实施选择

先测单簇下的实际线程位置，再构建独立双簇内核。首轮双簇只启用 Clutch 的 Edge 扩展，保留默认矩阵。下一轮只让选定普通应用线程组的后台与实用任务优先使用中核。分别评估双簇和偏好策略的收益。

| 决策 | 选择 | 理由与边界 |
|---|---|---|
| 簇分类 | 物理核 0～5 归 E，6～7 归 P，每类一个 pset | E 是中核在本实验中的相对调度类别。缺一类时跳过偏好实验 |
| 拓扑来源 | 保持 loader 的 CPU 顺序与物理标识，在 K90 双簇候选内核中按物理表分类 | 老载荷仍能使用同一 loader。给旧单簇内核直接增加 P 类型可能使物理簇下标越界 |
| 频率和电源 | 继续使用现行 SCMI、PSCI 和热策略 | 同一轮只改变调度变量，调度器不直接投票频率 |
| 回退 | 保留单簇内核及匹配载荷，候选采用独立源码和对象目录 | pset 数影响结构布局。退出策略只能回到双簇默认行为，恢复单簇需要换内核 |

## 2. 实际内核与静态对照

1. `xnu26/build-macos.sh:173` 默认选择 BCM2837，补丁 33 定义 `ARM64_BOARD_CONFIG_BCM2837`。`xnu26/patches/71-pexpert%pexpert%arm64%board_config.h.patch:14` 给出 `MAX_CPU_CLUSTERS=1`。
2. `pexpert/pexpert/arm64/board_config.h:338` 在单簇条件下取消 `__ARM_AMP__`。`osfmk/arm/smp.h` 以它定义 `__AMP__`。`osfmk/arm64/proc_reg.h:101` 令 `MAX_PSETS=MAX_CPU_CLUSTERS`。
3. `osfmk/kern/sched.h:195` 在 arm64、`CONFIG_CLUTCH` 且没有 `CONFIG_SCHED_EDGE_OPT_OUT` 时启用 Clutch，再按 `__AMP__` 决定 Edge。`osfmk/kern/thread_group.c:1465` 是有效实现，1555 行附近有同名空函数。
4. 本地 `build/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837` 中，`_sched_perfcontrol_thread_group_preferred_psets_set` 在 `0xfffffff0073d0578` 只有 `d65f03c0 ret`，后四字节已经是下一函数。该地址仅适用于这份产物。

在内核仓库核对目标产物。每次重新定位符号，检查函数体、Edge 分支以及运行时调度器选择。

```sh
kernel=build/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837
nm -n "$kernel" | rg -F --max-count 12 -e _sched_perfcontrol_thread_group_preferred_psets_set -e _sched_edge_tg_preferred_pset_change -e _sched_edge_dispatch -e _sched_clutch_dispatch
xcrun llvm-objdump -d --disassemble-symbols=_sched_perfcontrol_thread_group_preferred_psets_set "$kernel" | head -60
```

### 2.1 两组语法检查

本轮从 `build/DEVELOPMENT_ARM64_BCM2837/osfmk/DEVELOPMENT/` 下各单元的 `.o.json` 取工作目录、源文件、宏、目标、包含路径和 SDK 参数，使用 Clang 预处理和语法检查，未生成目标文件。

| 对照 | 预处理结果 | 语法检查 |
|---|---|---|
| 现行配置 | `CONFIG_CLUTCH=1`、`CONFIG_SCHED_CLUTCH=1`，没有 `CONFIG_SCHED_EDGE` | 16/16 成功 |
| 宏模拟 | 通过标准输入先包含 `pexpert/arm64/board_config.h`，再覆盖 `MAX_CPU_CLUSTERS=2` 并定义 `__ARM_AMP__=1`。四个抽查单元均出现 `CONFIG_SCHED_EDGE=1`，`sched_clutch.c` 展开迁移函数体 | 16/16 成功 |

语法检查覆盖 `arm_init`、`model_dep`、`cpu`、`machine_routines`、`machine_routines_common`、`psci_smp`、`processor`、`thread_group`、`thread`、`sched_prim`、`sched_common`、`sched_average`、`sched_amp`、`sched_clutch`、`sched_dualq`、`sched_rt`。预处理抽查 `thread_group`、`sched_clutch`、`machine_routines` 和 `sched_prim`。

`osfmk/kern/sched_prim.h:879` 在编译时选择分发表。本次复核 `sched_prim.c` 的 `SCHED(pset_init)`，基线展开为 `sched_clutch_dispatch.pset_init`，宏模拟展开为 `sched_edge_dispatch.pset_init`。候选启动时输出实际 `SCHED(sched_name)` 与 pset 拓扑作为核对，单靠符号存在无法判断当前选择。

复核时只取原记录的 `-I`、`-D`、`-U`、`-include`、`-isysroot`、`-isystem`、`-iquote`、`-F`、`-target` 和最低系统版本及其参数，保留顺序。共同参数为 `-arch arm64 -nostdlibinc -mkernel -O2 -fno-modules -fno-builtin`。用 `-E -dD` 查宏，`-fsyntax-only -Wno-everything` 查语法，模拟组通过 `-include /dev/stdin` 传入上述条件。不要重放对象、依赖和构建记录输出选项。

🔍 未验证/待确认　预处理提示本地 macOS SDK 与 iOS 目标的 sysroot 不匹配。语法检查关闭了警告。正式头文件顺序、汇编布局、外部对象、整核链接和启动仍需验证。

## 3. 从 MPIDR 到 pset

### 3.1 先过滤 CPU，再分簇

`xnuloader/platform_private.h:51` 定义 K90 物理表及 `small_cores=0x3f`。`xnuloader/loader_05_layout_run_kernel.inc:917` 把启动核排第一，按距离由近到远枚举，同距离先试较大编号。跳过驻留核，只交出 PSCI 报 OFF 或不支持查询的候选。节点含 `reg`、`cpu-id`、`state` 和可选 `small-core`，当前没有 `cluster-type`。

| 物理核 | reg | SCMI 域 | 调度类别 | 簇内物理编号 |
|---|---|---:|---|---|
| 0～5 | `0,0x100,0x200,0x300,0x400,0x500` | 0 | `CLUSTER_TYPE_E` | Aff1，0～5 |
| 6～7 | `0x10000,0x10100` | 1 | `CLUSTER_TYPE_P` | Aff1，0～1 |

`osfmk/arm64/machine_routines.c:1185` 按 DT 顺序逐位应用 `cpumask` 或用 `cpus` 截取，再压紧逻辑 CPU 编号。两参数互斥，必须包含启动核。调频仍用 `(phys_id >> 16) & 0xff`。调度按实际逻辑簇和 pset 选择。

下表假定核 0 驻留、`bootcpu=7`、其余核均可交出。掩码按 XNU 逻辑 CPU 编号计算。有缺核时从本轮 loader 清单重算。 本轮已按 `platform_private.h` 的八个 MPIDR 和 loader 顺序离线重算五组掩码。

| 参数 | 保留的物理核顺序 | P 掩码 | E 掩码 | 验证目的 |
|---|---|---:|---:|---|
| `cpus=1` | 7 | 0x01 | 0 | 单 P，跳过偏好 |
| `cpus=2` | 7、6 | 0x03 | 0 | 单 P，跳过偏好 |
| `cpus=4` | 7、6、5、4 | 0x03 | 0x0c | 日常四核对照 |
| `cpus=7` | 7、6、5、4、3、2、1 | 0x03 | 0x7c | 双簇，五个中核 |
| `cpumask=0x15` | 7、5、3 | 0x01 | 0x06 | 非连续 DT 位 |

### 3.2 候选补丁和初始化顺序

1. 修改补丁 71 的 BCM2837 分支，用候选构建专属宏隔离双簇布局。候选定义 `MAX_CPU_CLUSTERS=2`、`__ARM_AMP__=1`。核对 `MAX_CPU_CLUSTER_PHY_ID=1`、`MAX_PSETS=2` 和 `CONFIG_SCHED_EDGE=1`。保留 `GENERIC_PSCI_SMP`。同一配置必须传到 C、C++、汇编、genassym 和导出头消费者。
2. 在补丁 42 的 `ml_parse_cpu_topology()` 中，读完 `reg` 和类型后校验物理表成员、重复 ID 及可选类型。只在 annibale 候选中按上表分类。遇到未知 MPIDR、类型冲突或启动核缺失时终止候选启动并记录原因，用基线恢复。不能将未知核归入域 0。
3. 以 Aff2 得物理簇，Aff1 得 `cluster_core_id`，物理簇得 `die_cluster_id`，保持单 die。当前未启用 `HAS_CLUSTER`，XNU 对应分支按 `cluster_type == CLUSTER_TYPE_P` 得 0 或 1，可直接使用并校验与 Aff2 一致。显式覆盖 1325 行附近两个默认值。本构建 `MPIDR_CLUSTER_ID` 提取 Aff1，会把中核 5 错分到簇 5。
4. 保留补丁 45 的 PSCI 次核查找及补丁 42 的三段亲和域掩码。核对 `ml_get_cpu_number()`、`ml_get_cluster_number()` 和 GIC IPI 使用原始物理标识。不打开 Apple ACC、CPM 或集群掉电寄存器初始化。`machine_routines.c:1738` 在现有配置下只有启动核是 cluster master，任何依赖每簇 master 的新增路径必须单独核查。
5. 沿用 `cluster_phys_to_logical` 按首次出现分配连续簇号。`processor.c:296` 按簇内类型分组，优先以逻辑簇号分配 pset。上表四核条件下预期 P 为逻辑簇 0，E 为逻辑簇 1。不得按 SCMI 域号索引 pset。
6. `processor_bootstrap()` 先建启动簇，`sched_prim.c:469` 处理其余簇和 pset node。`ml_bootstrap_processors()` 按 CPU 查 pset 并填 `cpu_pset_id`。`xnu/files/iokit/Kernel/GenericARMPE.cpp:73` 按 reg 查逻辑 CPU，向 `ml_processor_register()` 传物理号、逻辑簇和类型。检查每个次核的 `cpu_tpidr_el0` 与实际逻辑编号一致。
7. 确认每个已登记 CPU 恰好属于一个 pset，各 pset 掩码互斥，并集等于已登记集合。校验类型、簇、节点、`cpu_pset_id` 与 `cluster_id_to_pset_id`。分别记录 present、online、recommended，未上线的核不计入可用容量。单类时检查 `sched_common.c:142` 和 `sched_clutch.c:6570` 的回退，禁用偏好实验。

## 4. 默认策略与放置实验

### 4.1 先跑原生 Edge

`sched_clutch.c:1404` 将各 bucket 初始偏好设为启动 pset。6353 行附近的矩阵允许同类迁移和窃取，权重 0。P→E 允许迁移和窃取，权重 64。E→P 默认关闭两者。先核对实际矩阵和运行时调度器。E 启动时需要特别观察大核利用率。

保持现有 `VERSION_7`。记录每簇 online、runnable、idle、切换数、同线程跨簇次数、各 QoS 在核时间。应用对照只统计能可靠关联的线程。单核跑分时两簇都有高频驻留，尚不能据此判断测试线程在两个簇之间迁移。

### 4.2 第一批偏好

仅在 P 启动、两类 pset 在线且默认 Edge 通过验收后，对试验负载中可确认身份的普通应用线程组设置下表偏好。由诊断工具标记观测区间，在进程生命周期内关联 TG ID。跳过系统组、跨任务共享或身份不清的组。按组生效，不能声称只改变某个线程。

| `sched_bucket_to_perfcontrol_class` | override |
|---|---|
| FIXPRI → ABOVEUI | 继承启动 pset |
| SHARE_FG → UI、SHARE_IN → USER_INITIATED | 继承启动 pset |
| SHARE_DF → NONUI | 继承启动 pset，保留原生向 E 分配的路径 |
| SHARE_UT → UTILITY、SHARE_BG → BACKGROUND | 优先 E，重点测 E→P 默认关闭时的队列等待 |

`thread_group.c:1295` 只映射这六个 bucket。`tg_preferred_pset` 取有效的 `sched_boot_pset->pset_id`，十个 override 先填 `SCHED_PERFCONTROL_PREFERRED_PSET_OVERRIDE_NONE`，再写两个 E 项。`options=0` 先观察后续入队，再单独评估 `MIGRATE_RUNNABLE`。不请求运行中迁移或硬绑核。

### 4.3 引用、锁和生命周期

- 保留一个注册点。`VERSION_7` 已覆盖 csw、线程组生命周期、flags、WI 和 state_update。只有确需阻塞关系才升级 8。版本 10 直接赋值 timer 回调，未提供实现时保留现有版本。每线程私有区大小仍传 0。
- 注册会执行 `thread_group_resync(TRUE)`。`thread_group.c:240` 重同步持有 flags 更新锁和 `tg_lock`，新组也在锁内调用 init。禁止在 init、flags、deinit、csw 或 quantum 回调内调用放置接口、阻塞、打印或分配。即使 options 为 0，偏好变化后 `sched_edge_tg_preferred_pset_change()` 仍会遍历并锁定 pset。
- `thread_group_size` 是 machine data 字节数。初版统计只写预分配的每 CPU 计数。逐线程诊断记录时间、线程 ID、TG ID、class、CPU、事件、序号和丢弃次数。禁止跨回调保存 machine_data 或线程指针。
- 诊断环先保留槽位、写载荷、最后 release 发布序号，消费者 acquire 校验后释放。嵌套写入或槽位未释放时丢弃并计数。缺口中断驻留和迁移推断。
- 启动完成后由独立可睡眠工作上下文处理候选 ID。去重后调用 `thread_group_find_by_id_and_retain()`，找不到就丢弃。持有引用期间复核组身份、策略代次与 pset，取 `thread_group_get_machine_data(tg)` 调用 `sched_perfcontrol_thread_group_preferred_psets_set()`，所有出口调用 `thread_group_release()`。不得持有自有队列锁、GPU 锁或调度锁进入该接口。
- 同一组只允许一个策略写入者。退出时停止收新请求，排空在途操作，对仍在的已改组恢复启动 pset 和全继承数组。不能确认原偏好或存在其他写入者时跳过该组。重启到基线作为最终回退。

### 4.4 统计与工作间隔

在同一 CPU 上按 csw 切入至切出累计在核时间。以线程生命周期和 ID 配对相邻有效运行段，前后 pset 不同才算迁移。窗口边界拆分区间，空闲、丢样和身份不明另列。只在切入方使用 `scheduling_latency_at_same_basepri`，按 class 汇总分位数，字段无效时标记缺失。

`xnu26/patches/14-bsd%kern%sys_work_interval.c.patch:56` 对 op 6～8 已直接调用 `annibale_perfctl_work_interval()`。保留此入口与现有 notify。新增 ctl 回调前按来源统计同一 WI、instance 和事件，证明无重复再改变 boost。不能让第二条路径重复延长同一帧的提升期。

## 5. 实施与验收

| 批次 | 操作 | 放行和回退 |
|---|---|---|
| D0 | 单簇基线补最小观测，固定四核、启动核和热策略 | 同核短链、idle 差分、线程级切换和时钟对齐。观察开销改变结果时先关逐事件记录 |
| D1 | 独立目录构建双簇默认 Edge。宿主回放第 3 节全部排列，另加 E 启动、缺核、重复、无效 reg 和空掩码 | 检查数组边界、簇号压紧和单类回退。C、汇编和 IOKit 的宏与偏移一致，整核链接并检查有效函数体 |
| D2 | 仅切换双簇内核，先四核再单独验证七核 | CPU 注册、IPI、计时器、PSCI 唤醒、锁屏恢复、触摸与 GPU 正常。次核超时、软锁死、调度断言或重复重启立即退回基线 |
| D3 | 同一构建仅切换第 4 节的偏好 | 前后台混合负载、120 Hz 手势、短链、音视频和相机。比较后台积压、实时超期、帧间隔尾部、功耗、限频时间和峰值。收益无法重复时撤销偏好 |

构建按[开发指南](../development.md)执行。`xnu26/apply.sh` 拒绝已有目录，`build-macos.sh` 只自动同步两份 files 树。修改 patches 后从序列生成独立源码树，核对补丁 42、71 和导出头，禁止复用单簇生成的 assym、旧对象或预编译布局。完整构建日志重定向至批次目录。候选不覆盖日常打包输出。

现有回归为 `python3 tools/tests/test-annibale-cpufreq.py` 和 `python3 tools/tests/test-psci-idle.py`，在内核仓库运行。新增拓扑测试应调用生产分类逻辑，覆盖同 Aff1 不同 Aff2 的核 1 与核 7。另测组创建后退出、重复通知、恢复时组消失、非 Edge 构建和无有效 P／E 的情形。

真机按[运行规则](k90auto-run-protocol.md)分批执行。保留构建身份、实际 cmdline、loader 枚举、过滤后拓扑、每核 pset、online 记录和同窗 P11／P12 统计。固定供电、屏幕、起始温度、核数和工作量。分别报告双簇启动、偏好生效、实际体验收益。单次分数或注册成功均不足以关闭 P11。

## 6. 2026-12-26 进展与 E 启动约束

2026-12-22 起日常默认启动拓扑已切换为 `cpumask=0x3f bootcpu=5`（E 启动，4 中核 + 2 大核，配合 `annibale_cpufreq_park.inc` 动态停泊大核）。核对 XNU 12377 `osfmk/kern/sched_clutch.c` 1404 行与 6364 行，Edge 会把各线程组初始偏好设为 `sched_boot_pset`，且 `edge_config_defaults[PSET_AMP_E][PSET_AMP_P]` 默认禁止迁移与窃取。因此 E 启动启用 Edge 时，必须为非后台 bucket 显式打开 `E→P` 加权溢出，同时保持 `UT/BG` 的 `E→P` 关闭，否则大核会被困在零利用率。

| 批次 | 状态 | 实测改动与边界 |
|---|---|---|
| D0 · 单簇基线观测 | ✅ 真机通过 | `xnu/files/bsd/dev/annibale/annibale_cpufreq_frames.inc` 在保持 `SCHED_PERFCONTROL_CALLBACKS_VERSION_7` 的前提下实现无锁、无指针持久化的 `perfctl_csw()`，经只读 `kern.annibale.sched_stats` 输出分簇统计；`12377-w2a` 真机读回 `cpus=6 rec=0x3a c0(csw=1733992 ui=33081ms bg=18217ms) c1(csw=1275228 ui=20186ms bg=6234ms)`，证实单簇停泊下仍有 23.6% 后台/工具时长落在大核 |
| D1 · 拓扑分类与 Edge 规划 | ✅ 宿主通过 | 纯 C11 头文件 `xnu/files/osfmk/arm64/annibale_cpu_topology.h`（337 行）与 ASan/UBSan 回归 `tools/tests/test-annibale-cpu-topology.py`（170 行），覆盖第 3 节全部 5 组 P 启动排列、`cpumask=0x3f bootcpu=5` E 启动排列、同 Aff1 不同 Aff2（`0x100` 与 `0x10100`）消歧、异常拒绝，以及 E/P 启动各自的 Edge 矩阵与偏好回滚计划 |
| D1b/D1c · 隔离双簇补丁与 D3 策略引擎 | ✅ 宿主与 10 单元 XNU 编译通过 / 🔍 待真机 D2/D3 对照 | `xnu26/patches/{71,42,106}` 与 `xnu26/build-macos.sh` 已支持缺省关闭的 `ANNIBALE_DUAL_CLUSTER=1` 隔离构建（独立 `BUILD/obj-dual`）。新增 `xnu/files/osfmk/arm64/annibale_sched_policy.h` 与 `test-annibale-sched-policy.py`，实现第 4 节单写入者线程组偏好向量（仅将普通应用 `UT`/`BG` 覆盖至 E 簇）、退出回滚、无锁 SPSC 诊断环与缺口中断迁移归因，并与 XNU 12377 `kern_types.h`/`thread_group.h`/`machine_routines.h` 做静态断言对齐；`test-annibale-dual-cluster-prep.py` 扩展覆盖 10 个核心 `osfmk` 单元双簇编译及 `sched_edge_dispatch` / `sched_edge_tg_preferred_pset_change` 宏展开校验 |
| I5 · 前台 `.app` 冷启动有界大核提速 | ✅ 宿主与单/双簇 XNU 编译通过 / 🔍 待真机 A/B | `xnu/files/bsd/dev/annibale/annibale_launch_boost.h` 与 `annibale_cpufreq_launch.inc` 联动 `annibale_cpufreq_park.inc` 与补丁 `09`/`57`，在 `launch_boost=1` 时于前台 `.app` 冷启动 `exec` 立即唤醒大核并将主线程单线程放置至大核（单簇模式受控绑核、双簇 `__AMP__` 模式走 `thread_soft_bind_pset_id`），上限 1500 ms，子线程与 `fork` 原生不继承，到期、挂起、退出或热限前先解绑再停泊 |

## 7. 桌面 120 Hz 滚动掉帧的处理器与调度侧排查（P-PERF）

结合 [刷新时钟对齐与滚动功率](../analysis/2026-12-22-display-clock-and-scroll-power.md) 与 Wave 3/4 K90 真机四场景对照日志（`reuse-w34-r1` `gov=0, relbuf=0` 与 `reuse-w34-r2a` `gov=1, relbuf=1`），处理器、调频与展示链路上的实测归因如下。

- **热限频未触发**：两轮手势期间最高温分别为 `50.8 °C` 与 `67.4 °C`，`hot_ticks = 0`、`cap_ms = 0`、`set_fail = 0`；四场景 120 Hz 掉拍与热保护无关。
- **测量混杂项（`fb_overlay=1` 禁用 `fb_direct=1`）**：`reuse-w34-r1` 启动参数带 `fb_overlay=1`，`reuse-w34-r2a` 在跑 `ui-fps.py` 前开启了 `kern.annibale.fb_overlay=1`。`MiniFramebufferPacing.inc` 在叠层开启时回退 `showLayers()` 处理器行拷贝，两轮被测帧 `fb_direct` 均为 0。
- **行拷贝耗时压垮 8.33 ms 节拍**：`tl: v` 拷贝耗时（`done - shown`）中位数在桌面为 `3.22–4.15 ms`、App 资源库为 `4.92–5.24 ms`（`p95 = 11.1–11.9 ms`，`max = 27.8–28.2 ms`）、通知栏为 `4.99–5.77 ms`、控制中心为 `3.01–3.21 ms`。App 资源库在 4 ms GPU 与 5 ms 拷贝叠加后超过 8.33 ms，解释了跟手帧率由 2026-12-22 `fb_overlay=0` 的 `109.6–112.1 fps` 降至 `72.4–73.6 fps`；Wave 5 P-PERF 对照须在 `fb_overlay=0` 下采集。
- **调频赶工标志污染（已修复）**：此前 `perf_want()` 无条件执行 `pd->rushed |= rush`，即使负载或超期已把中核抬至高于 `rush_mhz` 的 `3072 MHz`（控制中心 `sw=3789`）也会被标成赶工。随后 `op=8` 清除 `wi_rush_until` 后，Pass 2 在 4.5 ms 下一拍即绕过 `DOWN_MS` 降频，并在 `overrun_boost` 仍有效时把中核从 `3072 -> 2227 MHz` 或 `2400 -> 1785 MHz` 拉低。
- **零保持赶工降频锯齿（已修复）**：真机 `tl: cf` 在 App 资源库与通知栏记录到 `147–177` 次 `< 25 ms` 的 `2400 -> 1363 -> 2400 MHz` 锯齿；桌面 `sw=2045` 掉拍中出现 `+11.2 ms` 降至 `1363 MHz` 后 4 ms 再升回 `2400 MHz`；App 资源库减速尾帧 `sw=2928` 在 `tl: s` 后 `3.86 ms` 降至 `556 MHz`，令随后到达的 `showLayers()` 拷贝拉长至 `18.44 ms`。
- **Wave 5 `annibale_cpufreq.c` 修复方案**：仅在赶工抬高需求（`want > before_rush`）时置位 `pd->rushed` 并记录 `rushed_at`，非赶工需求达到或超过当前档位时清除 `pd->rushed`；赶工降频须满足 `!overrun_boost` 且距上次赶工满 `RUSH_HOLD_MS = 20 ms`（约 2.4 拍，为 `DOWN_MS = 200 ms` 的十分之一），保持期内将单次唤醒收窄至剩余时间，结束后恢复 `50 ms`／息屏 `1000 ms` 节拍；Pass 1 热保护与电池限温路径保持零延迟优先。
- **控制中心与桌面起手归因**：`reuse-w34-r2a` 控制中心 `sw=3789`（7 拍 `58.5 ms`）中 `backboardd` 在 `tl: b -> tl: s` 耗时 `52.94 ms`（8 次 GPU 提交共 `56,513` words、18 次管线查询与首次编译、2 次同步栅栏等待），此时中核与大核均在 `3072 MHz` 且 `gpuWait = 0.9 ms`；桌面 `sw=1697`/`2045` 的 `12 ms` 准备前等待与 `SpringBoard`/`WidgetRenderer_Default` 并发提交相关，Wave 5 在 `fb_overlay=0` 基线上可进一步对比 `kern.annibale.cpufreq_boost=1600`（档位 6 `1555 MHz`，相对默认 `1500` 取整至档位 5 `1363 MHz`）、`fb_framephase=1` 与 `launch_boost=1`。
