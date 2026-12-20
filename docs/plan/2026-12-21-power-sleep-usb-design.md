# K90 电源、系统休眠与 USB 热插拔详细设计（P9／P23／P25）

适用版本：XNU 12377（`k90-port`）+ 原版 iOS 26.6.2（`23G90`，iPhone18,3／V57AP）。文档性质：只读静态分析与可执行设计，本轮未修改代码、未操作设备。关联待办：[P9、P23、P25](../backlog/platform.md)。

## 1. 目标、范围与关键决策

本轮把三件事放进同一份设计：P9 的系统休眠与显示电源、P23 的息屏功耗测量与优化、P25 的开机后 USB 热插拔。三项共享显示电源、loader 核心和唤醒路径，分开实现会互相踩踏，因此按同一批次设计、分阶段验收。

以下决策直接影响实现位置和风险，建议先确认。

| 决策项 | 采用方案 | 备选方案 | 依据 |
|---|---|---|---|
| 系统休眠入口 | 在 `GenericARMCPU::quiesceCPU()` 的 boot CPU 分支执行 SCM 下电；该函数由 `cpu_sleep()` → `PE_cpu_machine_quiesce()` 调用，调度器状态机已由 `processor_offline()`／`machine_processor_shutdown()` 维护 | 1）在 `IOCPUSleepKernel()` 直接调用平台睡眠；2）改写 `IOPlatformExpert::sleepKernel()` 为独立 suspend 路径 | 从 `quiesceCPU()` 接入保留 `processor_doshutdown()` 到 `cpu_sleep()` 的全部状态转移；SCM 只负责 CPU 下电，唤醒经 warm boot entry 回到 `load_context()` |
| SCM 睡眠参数 | `SVC_BOOT (0x01) / TERMINATE_PC (0x02)`，FID `0x42000102`，`x1 = arginfo 1`，`x2 = flags 3`（L1+L2 flush） | flags 1（只 L2）、flags 2（只 L1） | MiCode `drivers/firmware/qcom_scm.c` 的 `qcom_scm_cpu_power_down()` 使用该调用；`flags & 0x3`；SM8750 的 SCM 参数布局见 `qcom_scm-smc.c` 的 `__scm_smc_call()` |
| 唤醒策略 | 阶段 A 以电源键为主，`syssleep_timer_ms=5000` 的虚拟定时器为辅；阶段 B 移植 PDC 后依赖电源键、触摸、充电、基带、Wi-Fi 等外部中断 | 阶段 A 只用定时器 | 没有 PDC 驱动时定时器 PPI 不一定是唤醒源；电源键由 ABL 配好，是阶段 A 唯一可依赖的唤醒源 |
| loader 核心 | 新增 `XNULIVE7` 共享字段 `sleep_state`；内核睡眠前置 1，loader 停止 USB/UFS/charger 轮询并用 200 ms `wfi` 等待；内核唤醒后置 2 并 `sev` | loader 核心也执行 SCM 下电 | loader 核心是故障恢复的唯一通道，不能把它一起下电；`sleep_state=1` 不设超时，避免与长睡眠冲突 |
| 显示关屏 | selector 12 收到 0 后发送面板 off 序列 `51 00 00`、`28`、30 ms、`10`、120 ms，再按 `fb_idle_probe` 决定停刷 | 只停刷，不发送面板 DCS | 23G90 用户态确实以 selector 12 下发电源状态；面板 off 序列来自同机 DTS，30/120 ms 是面板要求的等待 |
| 显示亮屏 | selector 12 收到 1 后发送 `11`、120 ms、`29`、20 ms，恢复自动刷新并等待首帧 | 重放完整 on-command | on-command 共 35 条，33 条是上电初始化；从 sleep-in 唤醒只需 `11`/`29`，失败时再用 boot-arg 切完整重放 |
| P25 变量读取 | loader 启动时预读 `UsbCCLaneOverride`、`UsbfnForceComplianceMode`、`UsbfnMaxSpeed`，运行时用 `gRT->GetVariable` 包装器从缓存回答 | 每次热插拔时直接读 UEFI 变量 | 内核运行期间 loader 不应访问存储；预读发生在内核启动前，缓存回答不触碰 UFS |
| P25 触发方式 | 在 `usb_poll_command` / `usb_wait` 前由 loader 调 `BS->signal_event`，触发 `UsbConfigDxe` 的 100 ms 定时事件 | 自己直接读 PMIC 的 Type-C 状态 | 复用固件已有的插线检测与初始化流程，改动面最小 |

## 2. 结论摘要

### 2.1 P9 系统休眠

系统休眠当前被 `gSleepDisabledFlag = 1` 拒绝，根因在平台侧：`IOCPUSleepKernel()` 对 boot CPU 调用 `processor_sleep()`，后者经过 `processor_doshutdown()`、`processor_offline()`、`cpu_sleep()`，最终落到 `PE_cpu_machine_quiesce()` → `GenericARMCPU::quiesceCPU()`；boot CPU 在这个函数里直接返回，`processor_offline_intstack()` 随即 `panic("zombie processor")`。次要 CPU 的 `CPU_OFF` 路径在返回 loader 流程中已经验证，boot CPU 的 SCM 下电与 warm reset 恢复按第 4.1～4.4 节实现。

### 2.2 P9 显示电源

23G90 的 `IOMobileFramebufferRequestPowerChange` 在关屏时先做一次 `TritiumVSHCompensation` 检查，再对对象发 selector `0x11`（标量 3），最后对用户连接发 selector 12（原始电源标量）。内核只看到 selector 12；项目当前只把该标量用于触摸降速和可选的停刷，没有执行面板 off 序列。面板 off 序列在同机 DTS 中完整存在：`51 00 00`、`28`（等待 30 ms）、`10`（等待 120 ms）。

### 2.3 P23 功耗

现有读数已经确认：同机无卡、Wi-Fi 联网、USB 满电停充时，原厂 Android 锁屏约 0.182 W，HackiOS 日常参数约 1.415～1.448 W；关闭无线后仍高约 874 mW。差距的主要候选是显示仍以 120 Hz 刷新、boot CPU 不进入系统睡眠、loader 核心每约 1.71 ms 轮询一次、Wi-Fi 省电请求未落到固件。P23 的验收需要把这几项拆开，用同一内核、同一场景逐项测量。

### 2.4 P25 USB 热插拔

只有 loader 启动时已经插着的数据线能枚举。`UsbConfigDxe` 靠 100 ms 定时事件调用 `UsbPwrCtrl` 的 `GetTypeCPortStatus` 更新端口状态；内核启动后 loader 屏蔽本核中断，定时事件不再推进，缓存停在“未连接”。修复点是在 loader 自己的轮询里主动 `signal_event`。该回调在未插入路径只读端口状态和全局变量；插入后才会走 `InitCommon`/`InitDevice`，后者读取三个 USB 调优变量，需要用预读缓存避免内核运行期间访问 UEFI 变量存储。

## 3. 静态分析依据

### 3.1 23G90 显示电源调用链

`IOMobileFramebuffer.framework` 的 `IOMobileFramebufferRequestPowerChange`（共享缓存 `0x229498c1c`）反汇编如下。

```text
0x229498c4c  cbnz w1, 0x229498c88        ; 电源非零：跳过附加路径
0x229498c50  adrp x2, "com.apple.TritiumVSHCompensation.CumulativeOnTime"
0x229498c5c  mov  w1, #3
0x229498c60  bl   0x229494c70            ; 对象内检查/关闭 Tritium 计时
0x229498c64  cbz  w0, 0x229498c88        ; 返回 0：跳过 selector 0x11
0x229498c68  mov  w8, #3
0x229498c6c  str  x8, [sp, #8]           ; 标量 3
0x229498c70  ldr  x8, [x19, #0xb98]      ; 对象方法
0x229498c7c  mov  w1, #0x11              ; selector 0x11
0x229498c80  mov  w2, #1
0x229498c84  blraaz x8                   ; 调用对象方法
0x229498c88  ldr  w0, [x19, #0x14]       ; 用户连接
0x229498c90  mov  w1, #0xc               ; selector 12
0x229498c94  mov  w3, #1                 ; 一个标量
0x229498ca0  bl   IOConnectCallScalarMethod
```

selector `0x11` 与 Tritium 检查都在用户态框架内部，内核只接收 selector 12。内核实现面板电源时不需要模拟 `0x11`。

### 3.2 面板 off/on 序列

同机 DTS 面板节点 `qcom,mdss_dsi_p11_42_0d_0a_p10_dsc_cmd` 的 off-command 原始字节为 `39 00 00 40 00 00 03 51 00 00 05 00 00 00 1e 00 01 28 05 00 00 00 78 00 01 10`。按项目 `tools/dts2panelxml.py` 的 7 字节头格式解析：

| 顺序 | type | 数据 | 等待 |
|---:|---|---|---:|
| 1 | `0x39` 长包 | `51 00 00`（亮度 0） | 0 ms |
| 2 | `0x05` 短包 | `28`（Display Off） | 30 ms |
| 3 | `0x05` 短包 | `10`（Sleep In） | 120 ms |

on-command 尾部为 `05 ... 78 00 01 11`（Sleep Out，等待 120 ms）与 `05 ... 14 00 01 29`（Display On，等待 20 ms）。完整 on-command 共 35 条，前 33 条是上电初始化；从 sleep-in 唤醒只需要最后两条。

### 3.3 powerd 与 IOPMrootDomain

XNU 的 `IOPMrootDomain`、`RootDomainUserClient`、capability interest 和睡眠确认状态机都已编入项目内核。`IOPMrootDomain::checkSystemSleepAllowed()`（`IOPMrootDomain.cpp:7828`）在 `gSleepDisabledFlag` 非零时返回 `kPMConfigPreventSystemSleep`；项目补丁把它默认置 1，`syssleep=1` 恢复 0。

放行后，`IOPMrootDomain::sleepSystem()` 在完成 WillSleep 确认后调用 `getPlatform()->sleepKernel()`（`IOPMrootDomain.cpp:3233`），后者调用 `IOCPUSleepKernel()`。这就是系统休眠的唯一入口。

### 3.4 UsbConfigDxe 插线检测与变量读取

`UsbConfigDxe.efi` 的定时回调在镜像相对地址 `0x4740`，每 100 ms 由 `0x4378`～`0x43d0` 的定时事件触发。回调经 `0x79f4` 与 `0x75ac` 读取端口连接状态；未插入时只读全局变量和 PMIC/PwrCtrl 状态。插入后走 `InitCommon`/`InitDevice`。

三个 USB 调优变量在 `UsbConfigDxe.efi` 内为 UTF-16 字符串，读取调用点分别位于 `0x35c8`、`0x3f04`、`0x50fc`，都通过 `[gRT + 0x48]`（`GetVariable`）读取，GUID 为 `882f8c2b-9646-435f-8de5-f208ff80c1bd`。变量名与大小：

| 变量 | 用途 | 读取点 |
|---|---|---|
| `UsbCCLaneOverride` | Type-C lane 覆盖 | `0x50fc` |
| `UsbfnForceComplianceMode` | 强制 compliance 模式 | `0x35c8` |
| `UsbfnMaxSpeed` | 限制设备模式速率 | `0x3f04` |

## 4. P9 系统休眠设计

### 4.1 调用链与挂接点

系统休眠的入口只有一条：`IOPMrootDomain::sleepSystem()` → `IOPlatformExpert::sleepKernel()` → `IOCPUSleepKernel()`。`IOCPUSleepKernel()` 停完次要 CPU 后执行 `bootCPU->haltCPU(); processor_sleep(bootCPU->getMachProcessor());`。

`processor_sleep()` 的实际路径是 `processor_exit_reason(processor, REASON_SYSTEM, true)` → `processor_doshutdown(processor, is_final_system_sleep)` → `thread_run()` 切到 idle thread → `processor_offline()` → `machine_processor_shutdown()` → `Shutdown_context()` → `cpu_doshutdown()` → `processor_offline_intstack()` → `cpu_sleep()` → `PE_cpu_machine_quiesce()` → `GenericARMCPU::quiesceCPU()`。boot CPU 的 `is_final_system_sleep` 为 true，次要 CPU 为 false。

平台睡眠的唯一挂接点是 `GenericARMCPU::quiesceCPU()` 的 boot CPU 分支（`hackios-xnu-kernel/xnu/files/iokit/Kernel/GenericARMPE.cpp`）。进入该函数时 XNU 已完成 `processor_inshutdown = true`、`processor_offline_state = PROCESSOR_OFFLINE_FINAL_SYSTEM_SLEEP`、`sched_mark_processor_offline()`、`pcs_online_cores = 0`、`processor_avail_count = 1`、`ml_cpu_down()`、`PMAP_DEACTIVATE_KERNEL()`、`cpu_sleep()` 的 `SleepState` 与 `cpu_reset_handler` 设置、`CleanPoC_Dcache()`。

不选在 `IOCPUSleepKernel()` 里直接调用平台睡眠：会跳过 `processor_doshutdown()` 与 `processor_offline()` 的状态机，唤醒后 `processor_online`、`processor_offline_state`、`processor_avail_count` 与调度器认知不一致。不选重写 `IOPlatformExpert::sleepKernel()`：需要自己停止和恢复全部 CPU，回归面比改 `quiesceCPU()` 大。

`quiesceCPU()` 的 boot 分支不能返回。MiCode `qcom_scm_cpu_power_down()` 的注释写明：只有存在待处理中断时 SCM 返回；否则 CPU 跳到该 CPU 的 warm boot entry。现有 `processor_offline_intstack()` 在 `cpu_sleep()` 返回后直接 `panic("zombie processor")`，就地返回没有恢复路径。

### 4.2 唤醒路径与 warm boot 入口

warm boot entry 取 `ml_static_vtop((vm_offset_t)&LowResetVectorBase)`，与 `psci_smp_start_cpu()` 给 PSCI `CPU_ON` 的入口相同。入口代码按 MPIDR 找到 cpu data，打开 MMU，进入 `arm_init_cpu()`；`arm_init_cpu()` 的注释写明它同时用于 S2R resume（所有 CPU）和 SMP boot（非 boot CPU）。

唤醒后的固定路径：`arm_init_cpu()` → `secondary_cpu_main(NULL)` → `load_context()` 恢复 `Shutdown_context()` 保存的上下文，`processor_up()` 把 `processor_online` 置 true，返回 `THREAD_NULL` → `processor_offline()` 继续执行。`processor_offline()` 的 `old_thread == THREAD_NULL`、`processor_online == true`、`idle_thread == current_thread()` 三个断言因此成立。

`processor_offline()` 随后调用 `processor_cpu_reinit(NULL, true, is_final_system_sleep = true)`，即 `machine_cpu_reinit()` → `cpu_machine_init()` → `PE_cpu_machine_init(cpu, false)` → `GenericARMCPU::initCPU(false)`。`PE_cpu_machine_init()` 对 boot CPU 的 resume 分支断言 `ml_is_quiescing()`；此时中断是关闭的，`ml_cpu_up()` 由 `processor_cpu_reinit()` 后面的步骤完成。`is_final_system_sleep` 放宽 `processor_cpu_reinit()` 里的 `processor_instartup` 断言。

最后 `thread_block(idle_thread)`，调度器恢复休眠线程；`processor_doshutdown()` 在 `thread_run()` 后的分支清掉 `processor_inshutdown`、把状态改回 `PROCESSOR_OFFLINE_RUNNING`，`IOCPUSleepKernel()` 继续执行 `start_watchdog_timer()`、`console_resume()` 和次要 CPU 唤醒。

这条路径不需要改 `processor_offline_intstack()`、`processor_offline()` 或 `machine.c`。它与次要 CPU 的 `CPU_OFF`/`CPU_ON` 恢复共用同一个 `load_context()` 入口，差别只在 boot CPU 的 `is_final_system_sleep` 断言和 `PE_cpu_machine_init()` 的 boot CPU 分支。

### 4.3 SCM 协议与实现

新增 `psci_smp.c` 内的 SCM helper。SM8750 的 SCM 使用 SMCCC 布局：`x0 = FID`，`x1 = arginfo`，`x2..x5 = args[0..3]`，`x6/x7 = args[4..5]`（见 MiCode `qcom_scm-smc.c` 的 `__scm_smc_call()`）。`QCOM_SCM_ARGS(n)` 的低 4 位是参数个数。

这些函数放在 `psci_smp.c` 的 `#if defined(GENERIC_PSCI_SMP)` 内；非该配置在 `psci_smp.h` 提供 `annibale_system_sleep_init()` 返回 -1、`annibale_system_sleep_enabled()` 返回 false 的 stub，`GenericARMPE.cpp` 的调用点不需要条件编译。

```c
#define QCOM_SCM_SVC_BOOT              0x01
#define QCOM_SCM_BOOT_SET_ADDR         0x01
#define QCOM_SCM_BOOT_TERMINATE_PC     0x02
#define QCOM_SCM_BOOT_SET_ADDR_MC      0x11
#define QCOM_SCM_FID(svc, cmd)         (0x02000000u | 0x40000000u | (((svc) & 0xff) << 8) | ((cmd) & 0xff))

static int64_t annibale_scm_call(uint64_t fid, uint64_t arginfo, const uint64_t args[6]);
int  annibale_system_sleep_init(void);
bool annibale_system_sleep_enabled(void);
bool annibale_system_sleep_active(void);
void annibale_sleep_enter_boot_cpu(void) __dead2;
void annibale_scm_cpu_power_down(void) __dead2;
```

`annibale_scm_call()` 用 `smc #0`，返回 `(int32_t)x0`：0 成功，1 是 `QCOM_SCM_INTERRUPTED`（立即重试，最多 8 次），-12 是 `QCOM_SCM_V2_EBUSY`（按 MiCode 的 30 ms 间隔用 `delay(30)` 重试 20 次），其余负数为错误。SCM 路径在中断关闭的睡眠上下文里执行，重试不能用 `IOSleep()`。若第一次返回 `SMCCC_RET_NOT_SUPPORTED`（-1），在同一函数内改用 `hvc #0` 重试一次并锁存 `g_scm_hvc`；Gunyah 下 SCM 可能走 HVC。

启动时设置 warm boot 地址。`annibale_system_sleep_init()` 解析 `syssleep`，为 0 时直接返回。非 0 时计算 `entry = ml_static_vtop((vm_offset_t)&LowResetVectorBase)`，先调用 legacy `SET_ADDR`：

- FID `0x42000101`，arginfo 2，`args[0] = 0x56`，`args[1] = entry`。`0x56` 是 MiCode `qcom_scm_cpu_warm_bits[]` 对 4 个 CPU 的 warm boot 位（CPU0 0x04、CPU1 0x02、CPU2 0x10、CPU3 0x40）。
- legacy 返回错误时再试 `SET_ADDR_MC`：FID `0x42000111`，arginfo 6，`args = { entry, ~0ULL, ~0ULL, ~0ULL, ~0ULL, 0x4 }`。6 参数形式在厂商代码里经过 `ARM_SMCCC_QUIRK_QCOM_A6`，只有确认该 quirk 不需要时才使用。

两者都失败时 `g_warm_addr_ok = false`，`syssleep` 保持关闭，并打印 `annibale: warm boot addr failed`。成功时打印 `annibale: syssleep=%u warm=0x%lx mode=%s`。

进入睡眠前，`quiesceCPU()` 调用 `annibale_scm_cpu_power_down()`：

```c
void
annibale_scm_cpu_power_down(void)
{
	uint64_t args[6] = { g_sys_sleep_flags & 0x3, 0, 0, 0, 0, 0 };
	int64_t ret = annibale_scm_call(0x42000102, 1, args);

	if (ret == 0) {
		annibale_sleep_log_pending_irqs();
		if (g_sys_sleep_clear_pending) {
			annibale_sleep_clear_pending_nonwake();
			ret = annibale_scm_call(0x42000102, 1, args);
		}
	}
	panic("SCM TERMINATE_PC returned %lld, flags 0x%llx", ret, (unsigned long long)args[0]);
}
```

`TERMINATE_PC` 只在有 pending interrupt 时返回；返回意味着 CPU 没有下电。此时调度器状态已经提交，不能回退，panic 是刻意选择。`g_sys_sleep_flags` 默认 3（L1+L2 flush），0x1 只 flush L2，0x2 只 flush L1。

`annibale_sleep_log_pending_irqs()` 读 `ICC_HPPIR0_EL1` 与 `GICD_ISPENDR0..n` 记录最高 pending IRQ。`syssleep_clear_pending=1` 时 `annibale_sleep_clear_pending_nonwake()` 只对非唤醒源写 `GICD_ICPENDR`，不改 `ISENABLER`，避免唤醒后还要恢复屏蔽状态；默认不开启，先靠日志定位具体设备。第二次 SCM 仍返回时保留 IRQ 号 panic，下一次 boot 用该号码继续排查。

时间基准在 SCM 前冻结：`wake_abstime = ml_get_timebase(); ml_set_reset_time(UINT64_MAX);`。唤醒时 `arm_init_cpu()` 调用 `cpu_timebase_init(FALSE)`，在 BootCpuData 且 `ml_is_quiescing()` 为真时用 `wake_abstime - ml_get_hwclock()` 设置 `rtclock_base_abstime`，`mach_absolute_time()` 不把睡眠时长算进去。这段与 `ml_arm_sleep()` 的做法一致。

`loader_live_set_sleep_state(1)` 在 SCM 前最后执行，内部写字段、`CleanPoC_DcacheRegion()`、`dsb sy`、`sev`。唤醒后 `GenericARMCPU::initCPU(false)` 在 `!boot && getCPUNumber() == master_cpu && ml_is_quiescing()` 时调用 `loader_live_set_sleep_state(2)`。

### 4.4 quiesceCPU 改动

`GenericARMCPU::quiesceCPU()` 改成：

```c
void
GenericARMCPU::quiesceCPU(void)
{
	if (getCPUNumber() == (UInt32)master_cpu) {
		if (annibale_system_sleep_active()) {
			annibale_sleep_enter_boot_cpu();
		}
		panic("boot CPU quiesce outside system sleep");
	}
	setCPUState(kIOCPUStateStopped);
	psci_smp_cpu_off();
}
```

`annibale_system_sleep_active()` 要求 `syssleep != 0`、`g_warm_addr_ok`、`ml_is_quiescing()` 三者同时为真。`annibale_sleep_enter_boot_cpu()` 的执行顺序：

1. 校验 `current_processor() == master_processor`、`processor_avail_count == 1`、`pcs_online_cores == 0`、`processor->processor_offline_state == PROCESSOR_OFFLINE_FINAL_SYSTEM_SLEEP`；任一不符就 panic 并打印四个值。
2. `wake_abstime = ml_get_timebase(); ml_set_reset_time(UINT64_MAX);`。
3. 若 `syssleep_timer_ms != 0`，写 `CNTV_CVAL_EL0 = CNTVCT_EL0 + syssleep_timer_ms * CNTFRQ_EL0 / 1000`，再写 `CNTV_CTL_EL0 = 1`。
4. `loader_live_set_sleep_state(1)`。
5. 执行一次 `CleanPoC_Dcache()`，把 `wake_abstime` 和 loader 状态写到 PoC。
6. 调 `annibale_scm_cpu_power_down()`，不返回。

阶段 A 不调用 `serial_go_to_sleep()`，保证 SCM 返回导致的 panic 能输出到串口。阶段 B 验证通过后再加串口睡眠。

### 4.5 次要 CPU 停止与恢复

次要 CPU 的停止仍由 `IOCPUSleepKernel()` 的 `target->haltCPU(); processor_sleep(target);` 完成。`processor_sleep()` 走 `processor_doshutdown()` → `processor_offline()` → `cpu_sleep()` → `PE_cpu_machine_quiesce()` → `GenericARMCPU::quiesceCPU()` → `setCPUState(kIOCPUStateStopped)` → `psci_smp_cpu_off()`，执行 PSCI `CPU_OFF`。这条路径已在 `psci_smp_stop_others()` 的返回 loader 流程中验证。

唤醒时 `IOCPUSleepKernel()` 对 `getCPUState() == kIOCPUStateStopped` 的 CPU 调 `processor_wake()`。已核对调用链：`processor_wake()`（`processor.c:1366`）→ `processor_start_reason()` → `processor_dostartup()`（`processor.c:1101`）→ `cpu_start()`（`processor.c:1152`）→ `GenericARMCPU::startCPU()` → `psci_smp_start_cpu()`，从 `LowResetVectorBase` 启动。不需要新增覆盖。

新增只读诊断 `syssleep_diag=1`：在 `processor_sleep()` 前后打印每个次要 CPU 的 `psci_smp_cpu_stage`、`PSCI_AFFINITY_INFO` 返回值和耗时；`processor_wake()` 之后再次打印 `psci_smp_cpu_stage`。诊断只读，不改变睡眠流程。

阶段 A 的验收看三点：次要 CPU 全部到达 `PSCI_SMP_CPU_OFF`、SCM 睡眠时长、唤醒后次要 CPU 全部恢复。任何一项失败，保留 `syssleep=0`，系统休眠退回默认拒绝。

### 4.6 唤醒源、定时器与 PDC

阶段 A 的默认唤醒源是电源键，`syssleep_timer_ms` 默认 5000，虚拟定时器作为辅助。定时器只有在它的 PPI 经 PDC/RPMh 映射为唤醒源时才能把 AP 从 power collapse 拉起；当前内核没有 PDC 驱动，阶段 A 不能假定定时器一定唤醒。

阶段 A 的测试步骤：进入睡眠前记录 `CNTVCT_EL0`；等待 5 s；若系统自己醒来，记 `timer_wake=1`；若没有醒来，按一次电源键，记 `timer_wake=0`。两种结果都能验证 SCM 下电和 reset vector 恢复；`timer_wake=0` 时把 `syssleep_timer_ms` 设为 0，改用电源键，直到阶段 B 接好 PDC。阶段 A 不允许在无人看管的情况下长时间留在睡眠里。

电源键的硬件路径是 PMIC PON → SPMI → PDC。ABL 通常会把 PON 配成唤醒源，阶段 0 需要读 PON/PDC 配置确认；内核侧保证 GIC 里对应的 SPI 未被屏蔽。GIC distributor 在睡眠中是否掉电、PDC 是否在唤醒后重放该中断，同样留到阶段 0 用寄存器读取确认。触摸（TLMM GPIO 162）、充电插入、MPSS SMP2P、WLAN MHI 的唤醒能力留在阶段 B 验证。

阶段 B 需要移植主线的 `drivers/irqchip/qcom-pdc.c`。DTS 的 `pdc` 节点 ranges 为 `<0 0x2e9 0x33 0x33 0x20f 0x2f 0x62 0x261 0x20 0x82 0x2cd 0x0c 0x8e 0xfb 0x05 0x93 0x31c 0x10>`，每三项是一组 `(GIC SPI, PDC pin, trigger)`。移植时保留主线的 `set_wake`/`irq_enable` 回调和 `qcom_pdc_translate()` 的映射逻辑，不自行推算寄存器偏移；MiCode 归档只含 `drivers/{clk,firmware,iommu}`，PDC 源码需从 MiCode 主仓或 QTI 源码补取。拿到源码前，阶段 B 不开始。

缓存方面，`cpu_sleep()` 已在 `PE_cpu_machine_quiesce()` 之前执行 `CleanPoC_Dcache()`；`loader_live_set_sleep_state(1)` 自己再清一次所在 cache line。SCM 的 flags 3 让 secure monitor 再 flush L1/L2，三层保证 loader 能看到 `sleep_state=1`。

GIC CPU 接口目前没有在 `quiesceCPU()` 里调用 `gic_v3_irq_quiesce()`。阶段 A 先保持现状；如果 SCM 不进入下电或唤醒后丢中断，再在 SCM 前调用它，并在 `initCPU(false)` 里恢复。`TERMINATE_PC` 只下电 CPU，APSS 电源域和 RPMh sleep set 是否跟着进入低功耗取决于 RPMh 投票；阶段 A 只验证 CPU 睡眠与恢复，功耗收益按第 6 节单独测量。

唤醒后还要记录唤醒源：`IOPMrootDomain` 的 wake reason、PDC status 和 `kern.annibale.sys_sleep` 的 `wake_src` 三者对照。P9 待办里出现过实体基带关闭后 CommCenter 蜂窝故障提示点亮屏幕的情况；阶段 B 验收时，非用户触发的唤醒只恢复系统，不点亮屏幕，屏幕点亮只由电源键、触摸或用户可见通知触发。

### 4.7 loader 核心静默协议

`struct loader_live`（`xnu/files/osfmk/arm64/loader_return.c`）与 `struct kernel_live`（`xnuloader/loader_02_platform_cpu_ufs_survey.inc`）是镜像结构，新增一段：

```c
uint64_t magic7;               /* "XNULIVE7" = 0x374556494c554e58 */
volatile uint32_t sleep_state; /* 0 running, 1 kernel suspending, 2 kernel woke */
uint32_t sleep_reserved;
```

`magic7`、`sleep_state` 和 `sleep_reserved` 追加在现有 `magic6` 之后，`magic6` 及其之前字段的偏移不变。按当前字段布局，`magic7` 在 `0x138`、`sleep_state` 在 `0x140`、`sleep_reserved` 在 `0x144`，结构体大小为 `0x148`。两边的结构体各加 `_Static_assert(offsetof(struct loader_live, magic7) == 0x138)`、`_Static_assert(offsetof(struct loader_live, sleep_state) == 0x140)` 和 `_Static_assert(sizeof(struct loader_live) == 0x148)`；loader 只有在 `magic6` 与 `magic7` 都匹配时才读取 `sleep_state`。

内核在 SCM 前写 1，唤醒后写 2，每次都执行 `dsb sy` 与 `sev`。loader 在主循环里检查 `sleep_state`：

- `0`：保持现有 1.71 ms 轮询。
- `1`：停止 USB 命令处理、UFS 邮箱轮询和 `charger_poll()`，保存 `CNTV_CTL_EL0` / `CNTV_CVAL_EL0`，设置 200 ms 的虚拟定时器，循环执行 `wfi`；每次醒来只检查 `sleep_state`。
- `2`：恢复之前的定时器状态，回到 `0` 的轮询。

`sleep_state=1` 不设超时。真实系统睡眠可能持续几分钟到几小时，固定超时会与内核的睡眠窗口冲突。写 1 是 SCM 前的最后一步，写 1 到 SCM 之间的窗口只有几条指令；如果内核在这段窗口里崩溃，设备停在 `wfi`，用长按电源键复位，下一次启动 loader 看到 `sleep_state=0`，恢复正常轮询。

`wfi` 在 PSTATE.I 置位时仍会被挂起的物理中断唤醒，只是不进入中断处理；这满足“等待内核、不碰硬件”的要求。loader 必须保存并恢复 `CNTV_CTL_EL0` / `CNTV_CVAL_EL0`，因为 UEFI 定时器驱动可能仍持有它们。`charger_poll()` 也要停，SPMI 访问会在睡眠期间产生额外的 PMIC 事务。

### 4.8 失败路径、看门狗与降级

| 失败 | 检测 | 处理 |
|---|---|---|
| warm boot 地址设置失败 | `SET_ADDR` 与 `SET_ADDR_MC` 都返回非 0 | `g_warm_addr_ok=false`，`syssleep` 强制为 0，打印状态 |
| SCM `TERMINATE_PC` 返回 | `annibale_scm_cpu_power_down()` 返回 | panic，打印返回值和 flags；状态已提交，不能回退 |
| SCM 因 pending IRQ 立即返回 | panic 前读 `ICC_HPPIR0_EL1` 与 `GICD_ISPENDR`，记录最高 pending IRQ | 阶段 A 先把非唤醒源在 GICD 里 disable 并清 pending，再重试一次；仍返回则保留 IRQ 号并 panic |
| 定时器没有唤醒 | 5 s 后仍睡眠，按电源键才醒 | 记 `timer_wake=0`，把 `syssleep_timer_ms` 置 0，等阶段 B 的 PDC |
| 唤醒后次要 CPU 未恢复 | `processor_wake()` 后 `psci_smp_cpu_stage` 未到 Running | 记录 `sys_sleep_cpu_fail`；下一次 boot 默认关闭系统休眠 |
| 显示未关 | `MiniIOMobileFramebufferIsPanelOff()` 返回 false | `IOCPUSleepKernel()` 入口直接返回，记录 `sys_sleep_skipped_display`，不进入 CPU 下线 |
| 内核在写 `sleep_state=1` 后崩溃 | loader 停在 `wfi` | 长按电源键复位；下次启动 `sleep_state=0`，正常轮询 |

`IOCPUSleepKernel()` 的最前面先检查 `annibale_system_sleep_enabled()`；`syssleep` 已请求但 warm boot 地址设置失败时直接返回，避免走到 `quiesceCPU()` 的 panic。随后检查显示，早于 `sched_override_available_cores_for_sleep()`、`IOPlatformActionsPreSleep()` 和 `stop_watchdog_timer()`。这样跳过睡眠时没有已提交的状态需要恢复。

新增只读 sysctl `kern.annibale.sys_sleep`，输出 `state=... attempts=... slept_ms=... timer_wake=... scm_ret=... warm=0x... mode=legacy|mc|none`。`slept_ms` 用睡眠前后的 `CNTVCT_EL0` 差值计算；虚拟定时器如果跨睡眠复位，差值无效时输出 0 并置 `timer_lost=1`。该 sysctl 只含计数、地址和毫秒数。

### 4.9 启动参数与默认值

| 参数 | 默认 | 含义 |
|---|---|---|
| `syssleep` | `0` | `0` 关闭系统休眠（现状）；`1` 阶段 A，电源键为主、定时器为辅；`2` 阶段 B，PDC 唤醒 |
| `syssleep_flags` | `3` | SCM flush 标志：1 只 L2，2 只 L1，3 两者都 flush |
| `syssleep_timer_ms` | `5000` | 阶段 A 的虚拟定时器；0 表示不设定时器；`syssleep=2` 时默认按 0 处理 |
| `syssleep_loader` | `1` | 是否启用 `XNULIVE7` loader 静默协议 |
| `syssleep_diag` | `0` | 打印次要 CPU 阶段与 SCM 前后时间 |
| `syssleep_clear_pending` | `0` | SCM 因 pending IRQ 返回时，清除非唤醒源的 pending 后重试一次 |

发布默认值在阶段 A/B 验证通过前保持 `syssleep=0`。验证通过后把 `gSleepDisabledFlag` 的默认值改为 0，并保留 `syssleep=0` 作为回退。

`syssleep_loader=0` 只用于不让 loader 进入静默循环的诊断；此时 loader 仍会轮询 UFS/USB，不能与 SCM 睡眠同时使用，`annibale_system_sleep_init()` 在 `syssleep_loader=0` 时把 `syssleep` 强制为 0。


## 5. P9 显示电源设计

### 5.1 selector 12 状态机

`MiniFramebufferUserClient.inc` 的 `kFBMethodRequestPowerChange` 当前只做触摸降速和 `fb_idle_probe` 记录。设计改为显式状态机：

| 当前状态 | 输入 | 动作 | 新状态 |
|---|---|---|---|
| `On` | 0 | 等待 `flip.pending == 0`、DSI 命令 DMA 空闲；发送面板 off 序列；按 `fb_idle_probe>=3` 启动停刷 | `Off` |
| `Off` | 0 | 幂等，不重复发送面板命令 | `Off` |
| `Off` | 1 | 恢复时钟（阶段 2）；发送面板 on 序列；恢复自动刷新；等待首帧锁存 | `On` |
| `On` | 1 | 幂等，只恢复停刷 | `On` |

状态字段放在 `IOMobileFramebuffer` 内，受 `fLock` 保护。`annibale_touch_display_power()` 在状态切换后调用，保持现有触摸降速逻辑。

### 5.2 面板关屏序列

在 `MiniFramebufferDCS.inc` 增加通用发送函数 `dcs_send_cmd(uint8_t type, const uint8_t *data, uint8_t len, uint32_t delay_ms)`，复用现有的 `dcs_send()` FIFO 通道：

- `0x39` 长包：`words[0] = 0xc0390000 | len`，后续字按 `payload` 拼装；`51 00 00` 用小端字 `0xff000000 | 0x00 << 16 | 0x00 << 8 | 0x51`，与现有 `dcs_write()` 的编码一致。
- `0x05` 短包：`words[0] = 0x80050001`，`words[1] = data[0]`。
- 发送在 `dcs.lock` 内完成；释放锁之后再按 `delay_ms` 调用 `IOSleep()`，避免阻塞亮度线程。

关屏顺序：

1. `dcs_send_cmd(0x39, {0x51, 0x00, 0x00}, 3, 0)`。
2. `dcs_send_cmd(0x05, {0x28}, 1, 30)`。
3. `dcs_send_cmd(0x05, {0x10}, 1, 120)`。
4. 把 `dcs.sent` 置 0，表示面板已灭；后续亮度请求只记录、不发送，直到亮屏。

发送前检查 `dcs.state == DCS_READY`，并把 `dcs.panel_off_pending` 置 true；`dcs_write()` 在 pending 或 `panel_off` 为 true 时只记录请求，不写 `0x51`，避免亮度写入插到 `51` 和 `28` 之间。序列完成后 `panel_off_pending` 清零、`panel_off` 置 true；亮屏序列完成后清除 `panel_off`。`fb_dcs=0` 时 `dcs.lock` 为空，此时只停刷并调用 `dim_poweroff()`，不发送面板命令。

### 5.3 面板亮屏序列

亮屏顺序：

1. 恢复 DSI/DPU 时钟（阶段 2 才有，阶段 1 为空）。
2. `dcs_send_cmd(0x05, {0x11}, 1, 120)`。
3. `dcs_send_cmd(0x05, {0x29}, 1, 20)`。
4. 恢复 `dcs.sent` 为当前亮度值，重新允许亮度写入。
5. 调用 `flip_restore_autorefresh()`，并等待下一帧锁存。

23G90 实测亮屏后首帧锁存在 251.6～356.8 ms；本序列约 140 ms，早于首帧，不会推迟显示。

### 5.4 与合成器、停刷、背光的顺序

关屏时必须先让最后一帧完成，再发面板命令。selector 12 到达前 `backboardd` 已经提交清空图层的 swap；实测最后一帧在请求后 25～26 ms 锁存。设计把面板命令放在 `flip.pending == 0` 之后，若 100 ms 内仍未锁存则放弃本次面板 off，只停刷并记录 `panel_off_busy`。

停刷仍由 `flip_probe_autorefresh(0, true)` 完成，保留 `fb_idle_probe=3` 的 500 ms 延迟；面板 off 在停刷之前执行，因为 `0x28`/`0x10` 需要 DSI 命令通道。

背光服务的 `DisplayPowerOff`、`DisplayMode`、`DisplayModeChangeComplete` 在阶段 1 只记录日志并返回成功；阶段 2 再按 CoreBrightness 的实际调用补齐。现有 `MiniAppleARMBacklight` 的亮度键保持不变。

面板 `0x28`/`0x10` 只让面板进入 sleep-in，背光 LED 是否跟着关断取决于背光服务。阶段 1 验收时同时读背光状态和电流；如果背光仍亮，D1 的功耗收益会明显缩水，此时把 `DisplayPowerOff` 的背光关断从阶段 2 提前到阶段 1。

### 5.5 分层功耗状态

| 层级 | 动作 | 预期收益 | 风险 |
|---|---|---|---|
| D0 | 当前：锁屏后 DPU 自动刷新暂停，面板保持点亮 | 已验收 | 面板仍在耗电 |
| D1 | D0 + 面板 `28`/`10`（本设计阶段 1） | 面板进入 sleep-in，省掉面板与背光的主要功耗 | DCS 时序错误会导致唤醒花屏 |
| D2 | D1 + DSI 控制器 AHB/MDP 时钟门控 | 省掉 DSI 控制器动态功耗 | 需要保存/恢复 DSI 寄存器 |
| D3 | D2 + DSI PHY/PLL 关闭 | 省掉 PHY 功耗 | 需要厂商 PHY 序列，风险最高 |
| D4 | D3 + DPU/显示 GDSC 关闭 | 省掉 DPU 静态功耗 | 恢复顺序复杂，留给后续批次 |

阶段 1 只做 D1；D2 需要先把 DSI 控制器的 save/restore 做出来；D3/D4 需要 MiCode 显示驱动的 PHY/GDSC 序列，单独评审。

新增启动参数 `panel_power`（默认 `1`）：`0` 关闭面板 off/on 序列，只保留现有停刷；`1` 启用第 5.2／5.3 节的序列。新增 `panel_on_full`（默认 `0`）：`1` 在亮屏时重放完整 on-command，用于验证最小序列失败的面板。

### 5.6 电源通知与完成语义

`IOMobileFramebufferEnablePowerNotifications` / `DisablePowerNotifications` 的 selector 为 72（`kFBMethodNotifications`）。当前实现只注册端口，没有电源完成事件。设计在 selector 12 的处理完成后，向 `kFBNotifyTypes` 中的对应端口发送一个标量事件（事件值等于新的电源状态），使 BLS/CoreBrightness 能等待完成。事件格式先用 `IOUserClient::sendAsyncResult64` 的单标量形式，与现有 VSync 通知一致；若 23G90 的 BLS 不消费，则退回“selector 12 同步完成”的语义，并在日志中记录 `power_notify_unused`。

## 6. P23 功耗测量与优化设计

### 6.1 测量口径

沿用[P23 第二阶段计划](2026-12-14-p23-power-and-frame-pacing.md)的 WP0 口径：同一主机端口、同一线材、USB 满电停充，记录 USB 电压/电流、电池端电压/电流、充电状态与温度。每轮采样 60 s，采样间隔 1 s，窗口内不抓日志、不截图、不发 ping。功耗按真实时间积分，报告中位数、均值、峰值、有效样本数与最大缺口。

### 6.2 APSS 睡眠统计

`kern.annibale.apss_sleep_stats` 读取 SMEM global item 631，格式为 `type count entered exited accumulated`。使用时：

1. 在窗口开始时读一次，窗口结束时再读一次，计算 `count` 与 `accumulated` 的差值。
2. `accumulated` 的单位先用已知 60 s 窗口校准：如果差值约等于 `60 * 19.2e6`，单位是 19.2 MHz 计数；如果约等于 `60 * 32768`，单位是 32 kHz。
3. 与 `kern.annibale.cpus` 的 C4/CL5 计数对照，区分“CPU idle 进入 C4”和“整机系统睡眠”。

阶段 A 的系统睡眠会写 `kern.annibale.sys_sleep`；每轮同时记录该 sysctl 的 `attempts` 与 `slept_ms`，确认 SCM 进入了实际睡眠，排除立即返回的情况。

### 6.3 loader 核心

loader 的轮询周期约 1.71 ms，是锁屏功耗的固定项。设计在 `XNULIVE7` 静默之外，增加一个诊断模式 `loader_quiet=1`：

- 不改变 USB/UFS 服务，只把空闲分支的 `wfe` 周期从 1.71 ms 放宽到 10 ms，记录 `idle_loops` 与 `wfe_entries`。
- 在同一内核、同一场景下对照 1.71 ms 与 10 ms 的锁屏功耗，确认 loader 轮询的实际占比。
- 如果 10 ms 有明显收益且 USB 响应仍可接受，再把默认值改为 5 ms；否则保留 1.71 ms。

### 6.4 Wi-Fi 与 PCIe

沿用 P23 计划的 WP2：

1. 关联后读 `wifid` 的 `set 5`、`lx_join` 的回调和 WMI 配置结果，确认省电请求到达固件。
2. 读 PCIe 根端口与端点的 ASPM 能力、实际配置、CLKREQ 和 L1 子状态。
3. 读 MHI 的寄存器访问、控制消息与事件环，确认空闲时是否持续保持唤醒。
4. 用 `pcie=10` + `pcie_power=0` 保留基带、只关闭 Wi-Fi 供电，测差值；再用 `pcie=0` 对照，注意 `lowdma` 预留变化。

### 6.5 显示与 GPU

显示按第 5 节的 D0～D4 逐级测量；GPU 用现有 `adreno8` 空闲降频与 `psci_idle` 统计，锁屏后读 `kern.annibale.cpus` 与 GPU 频率，确认 GPU 没有在空闲时保持高档。后摄附近温升用外部测温或热像仪，测点固定在镜头模组旁后盖，记录室温、表面温度、电池温度与 SoC 温度。

### 6.6 验收目标

| 场景 | 目标 | 条件 |
|---|---|---|
| 息屏联网 | 从当前 1.4 W 降到 1.0 W 以下，再评估 0.6/0.35 W | Wi-Fi 可收包，通知可唤醒，蓝牙/蜂窝按场景启用 |
| 息屏 + 面板 D1 | 比 D0 下降至少 200 mW | 同亮度、同画面、同充电状态 |
| 息屏 + 系统睡眠阶段 A | `sys_sleep.attempts > 0` 且 `slept_ms` 与设定的定时器或手动唤醒间隔同量级 | 电源键为主、5 s 定时器为辅；只验证机制，不作为功耗目标 |
| 息屏 + 系统睡眠阶段 B | 60 s 窗口内 `count` 增量不超过 10 次 | 外部唤醒源已配置 |
| 亮屏静态 | 比原厂高不超过 10% | 同画面、同实测亮度 |
| 正常桌面 | 比原厂高不超过 15% | 保留时钟、小组件、壁纸与动效 |

## 7. P25 USB 热插拔设计

### 7.1 触发机制

在 `xnuloader/loader_06_usb_entry.inc` 的 `usb_poll_command()` 与 `usb_wait()` 入口，于调用 `handle_event()` 之前执行：

1. 读取 `usb_config_event` 句柄；为空则跳过。
2. 检查 `usb_connected == 0`、本次 boot 从未连接、距离上次触发至少 1000 ms。
3. 调用 `BS->signal_event(usb_config_event)`。
4. 记录 `signal_event` 的进入/返回时间与结果。

`signal_event` 在 TPL_APPLICATION 调用时，由于事件的 `NotifyTpl` 为 `TPL_CALLBACK`，`CoreDispatchEventNotifies` 会立即执行回调，效果与一次定时器到期相同。触发频率上限 1 Hz；单次回调最长约 1 s（充电口类型查询最多 100 次、每次 10 ms），期间 loader 不处理 `block_poll`，也不喂看门狗；因此触发前后检查看门狗余量，余量不足 2 s 时跳过本次。

### 7.2 事件句柄发现与校验

在 loader 初始化时执行一次：

1. `LocateProtocol(UsbConfigProtocolGuid = e722b03f-b250-42ce-8ebd-5bd51812d037)`。
2. 取接口 `+0x30` 的函数指针，减去 `0x159C` 得到 `UsbConfigDxe` 基址。
3. 读取基址 `+0x147C0` 的事件句柄。
4. 校验接口首字为 `0x20001`；接口相对基址的偏移为 `0x14408` 或 `0x142E0`；事件对象首字为 `evnt` 签名。
5. 任一项不符则把句柄置空，P25 退回“插线开机”的现状，并记录 `usb_config_event=none`。

### 7.3 UEFI 变量预读缓存

在 loader 启动、内核 handoff 之前执行 `usb_var_cache_init()`：

1. 用 `RT->GetVariable` 读取 `UsbCCLaneOverride`、`UsbfnForceComplianceMode`、`UsbfnMaxSpeed`，GUID `882f8c2b-9646-435f-8de5-f208ff80c1bd`。
2. 每项保存 `data`、`size`、`attributes` 和 `status`（存在/不存在）。
3. 保存原 `gRT->GetVariable` 指针，替换为 `annibale_get_variable()`；替换前确认 `gRT` 指向的 RuntimeServices 表可写，不可写时把表复制到 loader 的常驻内存并更新 `gRT`。
4. 包装器按 `VariableName` 与 `VendorGuid` 匹配这三项：命中时按 UEFI 语义回答，`*DataSize` 不足返回 `EFI_BUFFER_TOO_SMALL` 并写入所需大小，足够则拷贝并写 `Attributes`；`Data`/`DataSize` 为 NULL 时返回 `EFI_INVALID_PARAMETER`；未命中则转发原函数。
5. 包装器只记录前 8 次命中的变量名与调用者返回地址，之后静默。

缓存结构固定为：

```c
struct usb_var {
	uint32_t size;      /* bytes used in data */
	uint32_t status;    /* EFI_STATUS from the pre-read */
	uint32_t attributes;
	uint32_t reserved;
	uint8_t  data[256];
};

struct usb_var_cache {
	uint64_t magic;     /* "USBVAR01" */
	struct usb_var item[3]; /* CCLane, ForceCompliance, MaxSpeed */
};
```

这样 `UsbConfigDxe` 在热插拔插入路径上的三次 `GetVariable` 全部命中缓存，不访问 UFS 变量存储。若预读时变量不存在，缓存记录 `EFI_NOT_FOUND`，包装器返回同样的错误，`UsbConfigDxe` 会使用默认值，与当前行为一致。

### 7.4 SPMI 与 PMIC 并发

回调未插入路径经 `UsbPwrCtrl` 读取 Type-C 端口状态，底层可能访问 PMIC/SPMI。loader 已经每 5 s 执行 `charger_poll()` 读取 PMIC，且该路径与运行中的内核共存，因此新增的 PwrCtrl 查询属于同一类访问，不引入新的并发类别。仍然需要：

1. 触发前后记录 `charger_poll` 的时间戳，确认没有与 PwrCtrl 查询重叠。
2. 单次 `signal_event` 耗时超过 50 ms 时记录告警；超过 1 s 时停止后续触发。
3. 插入后 `InitCommon`/`InitDevice` 会初始化 DWC3；此路径与“插线开机”完全相同，作为已验证路径对待。

### 7.5 触发条件与预算

| 条件 | 值 |
|---|---|
| 触发间隔 | >= 1000 ms |
| 单次回调预算 | <= 1000 ms |
| 连续失败 | 3 次后停止触发并记录 |
| 看门狗余量 | 触发前 >= 2 s |
| 触发上限 | 每 10 s 最多 10 次 |

### 7.6 验证步骤

1. 不插线开机进入 iOS，在桌面插上 Mac，等待 2 s，主机执行 `fastboot devices`，确认 `xnuloader` 出现。
2. 执行 `getvar product`、`getvar build-id`、`getvar result`，确认全部应答。
3. 读 loader 日志中的 `usb_config_event`、`signal_event` 次数、单次耗时与 `usb_connected`。
4. iOS 中插上充电头，确认不卡死、不误触发设备模式。
5. iOS 中插上 Mac 后五指退回，确认 Fastboot 可用。
6. 插线开机对照，确认原有路径不受影响。

## 8. 文件、补丁与改动清单

| 文件 | 改动 | 预估行数 |
|---|---|---:|
| `xnu/files/iokit/Kernel/GenericARMPE.cpp` | `quiesceCPU()` 增加 boot CPU 的 SCM 分支；`start()` 调用 `annibale_system_sleep_init()` | 40 |
| `xnu26/patches/23a-iokit%Kernel%IOCPU.cpp.patch` | 只在 `IOCPUSleepKernel()` 入口增加显示状态检查与 `syssleep_diag` 打印 | 15 |
| `xnu26/patches/23-iokit%Kernel%IOPMrootDomain.cpp.patch` | 保持 `syssleep` 解析；验证通过后改默认值 | 5 |
| `xnu/files/osfmk/arm64/psci_smp.c` | 新增 SCM 调用、warm boot 地址设置、`quiesce` 睡眠入口、统计与 sysctl | 260 |
| `xnu/files/osfmk/arm64/psci_smp.h` | 声明新函数 | 8 |
| `xnu/files/osfmk/arm64/loader_return.c` | `loader_live` 增加 `magic7`、`sleep_state`；新增 `loader_live_set_sleep_state()` | 20 |
| `xnuloader/loader_02_platform_cpu_ufs_survey.inc` | `kernel_live` 增加 `magic7`、`sleep_state`；变量缓存结构 | 20 |
| `xnuloader/loader_06_usb_entry.inc` | `signal_event` 触发、变量缓存安装、静默循环 | 120 |
| `xnu/files/iokit/Kernel/MiniFramebufferDCS.inc` | `dcs_send_cmd()`、面板 off/on 序列 | 130 |
| `xnu/files/iokit/Kernel/MiniFramebufferUserClient.inc` | selector 12 状态机、电源通知 | 80 |
| `xnu/files/iokit/Kernel/MiniIOMobileFramebuffer.cpp` | 面板电源状态字段、`MiniIOMobileFramebufferIsPanelOff()` | 30 |
| `xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp` | `DisplayPowerOff`/`DisplayMode` 最小处理 | 40 |
| `xnu/files/bsd/dev/annibale/annibale_apss_sleep_stats.inc` | 可选：增加窗口差值输出 | 30 |
| `hackios-xnu-kernel/tools/tests/test-annibale-sys-sleep.py` | 宿主测试：SCM 编码、warm boot 地址掩码、flags、返回值 panic、sysctl 文本 | 200 |
| `hackios-xnu-kernel/tools/tests/test-panel-power-sequence.py` | 宿主测试：off/on 字节、延时、状态机幂等 | 150 |
| `hackios-xnu-kernel/tools/tests/test-loader-usb-hotplug.py` | 宿主测试：事件句柄校验、变量缓存命中、触发预算 | 160 |

## 9. 分阶段实施与门禁

1. **阶段 0（只读）**：从 MiCode 主仓或 QTI 源码补取 `qcom-pdc.c`，核对 PDC 寄存器偏移与 DTS ranges；核对 SCM `SET_ADDR` 在当前 Gunyah 固件上的返回值与 SMC/HVC 约定；核对 DSI PHY/GDSC 序列。产出只读记录，不改代码。
2. **阶段 1（显示 D1 + P25）**：实现面板 off/on 序列、selector 12 状态机、loader 热插拔触发与变量缓存。风险低、可独立验收；不改系统休眠默认值。
3. **阶段 2（系统休眠 A）**：实现 `quiesceCPU()` 的 SCM 分支、warm boot 地址设置、`XNULIVE7` 静默、电源键与 5 s 定时器唤醒。默认 `syssleep=0`，用 `syssleep=1` 真机验证。
4. **阶段 3（系统休眠 B）**：移植 PDC，配置 RPMh 唤醒源，改用外部中断唤醒，验证 60 s 长睡眠与 `timer_wake=1`。通过后把 `gSleepDisabledFlag` 默认改为 0。
5. **阶段 4（P23 收口）**：按第 6 节逐项测量，确认息屏功耗目标，清理诊断探针。

每阶段门禁：宿主测试全部通过；文档更新；真机轮次按[真机轮运行规则](k90auto-run-protocol.md)执行；失败时保留 `syssleep=0` 与 `fb_idle_probe=3` 的回退。

## 10. 测试矩阵与验收标准

| 层级 | 用例 | 通过标准 |
|---|---|---|
| 宿主 | `test-annibale-sys-sleep.py` | SCM FID/arginfo/flags 与 MiCode 一致；warm boot 掩码、返回值 panic、sysctl 文本全部通过 |
| 宿主 | `test-panel-power-sequence.py` | off/on 字节与 DTS 一致；延时 30/120 ms 与 120/20 ms；重复 0/1 幂等；DCS 忙时放弃并记录 |
| 宿主 | `test-loader-usb-hotplug.py` | 句柄校验四种失败；变量缓存命中/未命中/不存在；触发间隔与预算 |
| 真机 | 锁屏 + 电源键唤醒（阶段 A） | `sys_sleep.attempts` 增长；`slept_ms` 与窗口同量级；唤醒后桌面正常；无 panic |
| 真机 | 锁屏 60 s（阶段 B） | `timer_wake=1`；`slept_ms` 与窗口同量级；次要 CPU 全部恢复 |
| 真机 | 面板 D1 | 锁屏截图全黑；面板命令日志完整；唤醒首帧 < 400 ms；无花屏 |
| 真机 | 热插拔 | 不插线开机，桌面插线 2 s 内 `fastboot devices` 可见；`getvar` 全部应答 |
| 真机 | 充电头 | 插充电头不进入设备模式、不卡死 |
| 真机 | 回归 | 5G 数据、VoNR、Wi-Fi 重连、蓝牙启动、五指退回全部保持 |

## 11. 风险与降级方案

| 风险 | 触发条件 | 概率 | 降级 |
|---|---|---|---|
| SCM 睡眠后无法唤醒 | 定时器 PPI 未经 PDC 映射，或 Gunyah 不转发唤醒 | 中 | 阶段 A 以电源键为主；5 s 定时器只作辅助；loader 不超时，长按电源键复位 |
| 唤醒后次要 CPU 未恢复 | PSCI `CPU_ON` 被 Gunyah 拒绝或超时 | 中 | 保留 `syssleep=0`；只保留显示 D1 |
| 面板 off/on 花屏 | DCS 时序或面板状态不符 | 中 | 关闭 `panel_power` 参数，退回只停刷 |
| 热插拔触发导致 UFS 访问 | 变量缓存未覆盖全部读取点 | 低 | 记录 `GetVariable` 包装器命中；未命中时停用触发 |
| PwrCtrl 查询与 SPMI 冲突 | 与 `charger_poll` 重叠 | 低 | 触发前检查时间戳，重叠则跳过本次 |
| 功耗收益不足 | 主要耗电不在已处理项 | 中 | 按第 6 节逐项测量，先处理占比最大项，不调高温控阈值 |

以上设计全部来自当前工作区的源码、23G90 共享缓存与固件反汇编，未在真机执行。阶段 0 的待核项为 PDC 偏移、RPMh sleep TCS、DSI PHY 序列、SCM `SET_ADDR` 与 SMC/HVC 约定；完成后阶段 1 可以直接进入实现。
