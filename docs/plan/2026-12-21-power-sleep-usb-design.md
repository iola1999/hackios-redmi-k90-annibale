# K90 电源、系统休眠与 USB 热插拔详细设计（P9／P23／P25）

适用 REDMI K90（annibale、SM8750）、XNU 12377.121.6、iOS 26.6.2（23G90）。本次静态复核以顶层 `09b967f`、内核 `9ff16cf3`、用户态 `9bbdfc0`、Mu-Silicium `90721af`、Mu_Basecore `3c9c7b2` 为基准。下文用 K、X、L、M 分别指 `hackios-xnu-kernel`、`K/xnu-src/xnu-12377.121.6`、`K/xnuloader`、`K/Mu-Silicium`。行号只用于定位该版本。

## 1. 实施顺序与决策

**先查联网时的功耗，再分开验证显示、CPU 和 loader。保持系统休眠默认关闭。** 目前有三个能直接定位到代码的问题。次要 CPU 没有写入 XNU 等待的休眠标记，退出路径会屏蔽全局设备中断，最后一个 CPU 的平台回调还会返回。任一个都足以破坏休眠恢复。

| 工作项 | 第一份改动 | 开始下一步的条件 | 保留的回退 |
|---|---|---|---|
| P23 联网 | 记录 STA 请求、关联代次、实际 WMI 返回和 MHI 唤醒请求 | 能区分未请求、请求丢失、下发失败、已下发但整机无改善 | 保持原网络和温控策略 |
| P9 显示 | 复用现有 500 ms 停刷回调，先验证命令打包和 DSI 内存取数 | 有可复用的 DMA 映射，已验证已知亮度包、无副作用回读和唤醒序列 | `fb_idle_probe=3`，保留停刷 |
| P9 系统 | 修正次要核下线，先让主核立即进入原生恢复流程 | CPU、时钟、中断、存储和用户态通知恢复。另有已验证的独立唤醒源后才试低功耗 | `syssleep=0` |
| P25 | 先验证固件正常中断下的首次插线和事件身份，再测中断屏蔽下的受控分派 | 通过 §7 的所有权检查后才允许 XNU 运行期间尝试 | 插线开机，保留现有端点处理 |

[平台待办](../backlog/platform.md)中 P25 此前暂缓。本设计给出后续实现条件，未改变排期。P25 只覆盖 loader 持有 DWC3 时的首次接入。原生 USB 的所有权交接按[原生 USB 设计](2026-12-20-native-usb-design.md)执行。

## 2. 复核结论与适用范围

| 原设计中影响执行的判断 | 复核结果 | 对实现的影响 |
|---|---|---|
| 用 SCM 设置四核或全机的恢复地址 | MiCode 的通用 helper 有不同的调用约定。K90 已有 PSCI 1.1 实测，另有一颗物理核运行 loader | 保留 PSCI。禁止在恢复能力探测中改写全机复位入口 |
| 只需补主核下电 | `cpu_exit_wait()` 等待独立标记。现有 `CPU_OFF` 路径还会关掉共享 SPI | 先处理 §4.2。返回 loader 的成功记录只覆盖终止路径 |
| 电源键和虚拟定时器一定能唤醒 | 现有按键和触摸靠线程轮询。定时器只确认了运行态 PPI | 先在全核在线时验证中断和按键事件，再逐级验证等待和恢复 |
| 面板关屏只发三条，亮屏只发两条 | 当前两份 P11 参考表都含厂商命令和批次边界。Mu 的亮屏表有 339 条 | 按 §5 生成并比较整表，先解决 DSI 传输和恢复 |
| 屏幕锁定后持续 120 Hz | [P9 既有验收](../analysis/2026-12-01-rca-p9-sleep-wake-chain.md#107-随系统关屏请求自动停刷)已覆盖自动停刷、三次唤醒和停刷时交还 | 每个测量窗口看实际帧增量，单列通知点亮的区间 |
| P25 需要新建 UEFI 变量缓存 | 本地固件构建采用内存变量服务。旧稿引用的一个调用是写操作 | 保留原变量服务。优先查 TPL、资源归属和调用耗时 |

✅ 已完成源码、设备树、23G90 共享缓存、固件样本和历史读数的静态交叉检查。核对了 K 下 `xnu/files` 与 X 对应的 GenericARMPE、PSCI、GIC、loader_return、Framebuffer DCS／Flip／UserClient 和 STA 文件，逐字节一致。

🔍 未验证当前手机实际加载的固件、寄存器与供电状态。文中新增模式、计数器、握手、时限和测试均为设计，历史读数各自注明来源。X 用于检查展开结果，后续改动落在 K 的跟踪文件或 `xnu26/patches`。

## 3. 电源请求、通知与取消

### 3.1 原版 iOS 的显示请求

用 `python3 -B hackios-xnu-kernel/tools/dsc/dsc.py` 加下表子命令可复核 23G90。地址为未滑动的共享缓存虚拟地址。

| 子命令 | 观察结果 |
|---|---|
| `exports IOMobileFramebuffer --filter Power` | `RequestPowerChange` 导出入口为 `0x229498c00`，经过对象 `+0xa50`。Enable／DisablePowerNotifications 在 `0x2294b8c50` 和 `0x2294b8c78` |
| `disasm 0x2294981dc --count 4` 和 `disasm 0x22949843c --count 4` | 该后端将 `0x229498c1c` 和 `0x229496474` 分别写入 `+0xa50` 和 `+0xb98` |
| `disasm 0x229498c1c --count 34` | 保存原标量。值为零且 `0x229494c70` 检查成功时先经 `+0xb98` 传入 `(0x11,1,&3)`。最终在 `0x229498ca0` 发 selector 12，输入为一个原始标量 |
| `disasm 0x2294964ec --count 13` | 上一步可先进入 selector `0x44`（68），一个标量 `0x11`、8 字节结构输入，值为 3。记录调用条件、返回和后续 12，先保留未识别属性的既有处理 |
| `disasm 0x2294bb218 --count 54` | 内核连接后端以 selector 72 注册 `[框架回调, framebuffer 对象, type, 0]`，注销时只保留 type。Power 包装函数传 type 1 |
| `read 0x2839d5e20 64` 和 `disasm 0x229498d4c --count 31` | 表基址加 8 的原始指针在本版解码至 `0x229498d4c`。桥函数保留 x2、x3，检查对象 `+0x660`，再按条件转发至 `+0x690`，附带 `+0x658` 的上下文 |

`MiniFramebufferUserClient.inc:69,118,285` 分开管理端口和回调。VSync 用 type 5、六个参数、允许丢弃。Power 的回调入口能定位，载荷含义和调用时机还需核对。后续记录 type 1 的端口注册、72 注册与取消、12 的返回、BLS 完成和 client close 的顺序。只记代次和时间，不输出用户指针。

确认消费端之前保留原通知行为。若后续需要异步通知，按请求代次匹配已完成的硬件动作，在 client 锁下取得有效端口引用，锁外发送并释放。取消、关闭、被新请求取代、硬件失败均不得发送旧请求成功。背光属性同样要有对应硬件动作和失败返回，亮度、HBM 和渐变的归属见[显示专题](2026-12-20-display-vsync-brightness-design.md)。

### 3.2 系统请求与提交边界

以 X 的 `iokit/Kernel/IOPMrootDomain.cpp` 为准。区分用户主动请求、空闲策略和状态转换完成后的平台动作。

1. `sleepSystem():3002` 委托 `sleepSystemOptions()`，3045 检查 `checkSystemSleepEnabled()`。空闲路径在 8447 等处检查资格。powerd 的断言和 WillSleep 应答见[原版消息链](../analysis/2026-11-30-ro-sleep-wake.md)。
2. `checkSystemSleepAllowed():7820` 先查全局禁用、用户禁用、启动或关机。options 为 0 时跳过后续深度检查。现有补丁 `23-iokit%Kernel%IOPMrootDomain.cpp.patch` 对任何非零 `syssleep` 都会清除默认禁用位。当前值 2 没有独立的深睡语义。
3. 新实现只解析一次配置。默认和未知值都拒绝，诊断模式必须有匹配的平台能力。将静态资格放在上述公共检查前段，动态阻塞放到 `checkSystemCanSleep()` 和可取消的电源转换中。`askChangeDownDone():3884` 对 dark→sleep 可置 `*cancel=true`。另查 9363、9367 的准入分支，覆盖不同起因。
4. 驱动在仍可调度时停止接单、排空或声明阻塞，按 IOKit 消息完成确认。最终检查只读已发布状态。取消时按相反顺序释放本代持有的资源，保留新到达的唤醒请求。任何没有可取消路径的场景保持禁用。
5. `powerChangeDone():3233` 调 `getPlatform()->sleepKernel()`，下一步更新 `gIOLastWakeAbsTime`。此时直接返回会进入唤醒处理。遇到迟到的 IRQ 或撤销，记录本次未驻留并走配对恢复，不能靠提前返回模拟取消。

屏幕亮度、面板 sleep-in、系统休眠和应用通知各有独立的完成条件。实体基带关闭时已有 `Cellular_Issue_Detected` 点亮记录。复测按基带健康事件、CommCenter 本地化键、SpringBoard 请求、selector 12、首帧排序。保留系统通知策略，核对通知来源和休眠退出原因是否一致。

## 4. P9 系统休眠与恢复

### 4.1 首批只验证原生状态转换

| 位置 | 执行与检查 |
|---|---|
| `X/iokit/Kernel/IOCPU.cpp:257` | `IOCPUSleepKernel` 持有调度器的 `cluster_powerdown_lock`，执行 PreSleep、临时提优、标记 quiescing，逆序处理次要核，最后停控制台和 rootDomain 看门狗。记录本代预期 CPU 位图、逻辑号、MPIDR 和 boot CPU |
| `X/config/Unsupported.exports:161`、`osfmk/kern/processor.c:1205,1213` | `haltCPU` 中的 `processor_exit` 映射到返回失败的兼容入口。实际下线由后面的 `processor_sleep` 驱动，不能再调用一次下线 |
| `processor.c:1175`、`osfmk/kern/machine.c:234,332,394` | `processor_exit_reason` 仅给 master 传最终睡眠标志。切换至 idle thread，执行 `smr_cpu_down`、`ml_cpu_down` 和 `sched_mark_processor_offline` |
| `osfmk/kern/sched_prim.c:8699,8816` | 主核下线前断言可用数为 1。清 PCM_ONLINE 后普通计数路径会递减至 0，最终状态检查在线位图为零。禁止在平台回调再次断言计数为 1 或手改调度器私有位图 |
| `osfmk/arm64/cswitch.s:395`、`machine.c:492` | `Shutdown_context` 存寄存器和原栈，换中断栈并跳到 `cpu_doshutdown`。`processor_offline_intstack` 声明为 `__dead2`，完成 SMR、PMAP 操作后调 `cpu_sleep`，下一条为 `panic("zombie processor")` |
| `osfmk/arm64/cpu.c:318`、`GenericARMPE.cpp:145` | 已写 active thread、reset handler、SleepState 并清缓存。平台在 `GenericARMCPU::quiesceCPU` 分流。当前 master 直接返回。走到此处会触发上述 panic，早期卡住轮次最后到达的位置仍待测 |

保持 `IOCPUSleepKernel`、`processor_offline_intstack` 和 `machine.c` 的原控制流。临界段禁止分配、用可睡眠锁、访问文件、发送用户态消息或等待另一条已停线程。每核预分配固定诊断槽，在有调度能力时导出。串口默认关闭，不能依赖晚期 printf。

### 4.2 次要 CPU 的下线与重新启动

**首个可复现的静态缺口是 token。** `cpu_init` 在 `cpu.c:764` 备份后清零 `cpu_sleep_token`。在通用 ARM 分支，`cpu_sleep` 直接进 `PE_cpu_machine_quiesce`，再进 `psci_smp_cpu_off`。这段没有写 `ARM_CPU_ON_SLEEP_PATH`。另一核在 `machine.c:359` 附近调用 `osfmk/arm/cpu_common.c:cpu_exit_wait`，等到 10 秒仍未看到 token 就 panic。该等待在 `USE_APPLEARMSMP` 条件块外。

**第二个缺口是共享中断。** `psci_smp_cpu_off` 调 `gic_v3_irq_cpu_shutdown`，后者先调 `gic_v3_irq_quiesce`。`gic_v3_irq.c:802` 遍历所有已注册的 SPI 并写 GICD_ICENABLER。重新初始化本核只恢复本地 SGI、PPI 和 CPU 接口。存储、GPU、蓝牙等共享 IRQ 可能在第一个次要核退出时就被屏蔽。

按下列顺序实现，文件在 `K/xnu/files/osfmk/arm64` 和 `K/xnu/files/iokit/Kernel`。

1. 在 `GenericARMPE.cpp` 中以 `ml_is_quiescing()`、目标 CPU 和本次 PM 转换区分 S2R 与终止。S2R 才走新增的可恢复下线入口。保留 `psci_smp_stop_others`、panic、loader 交还原有的全局静默语义。
2. 在 `gic_v3_irq.c` 分离仅本核的处理。先核对在途 IAR、SGI 和 timer，拒绝未完成的中断。记录本核 GICR 状态，停本核虚拟定时器，屏蔽已接管的本地源，完成屏障。保留 GICD 共享使能、路由和其他核的 GICR。LPI 表、ITS collection 或设备 IRQ 仍指向该核时，先在可调度阶段迁走并同步，做不到就阻止入睡。
3. 在 `psci_smp.c` 记录本代 OFF 请求，设置 IOCPU 为 Stopped。完成最后的 CPU data、token 和诊断槽发布，写 `ARM_CPU_ON_SLEEP_PATH` 并按缓存属性清至 PoC，`dsb sy` 后立即发 PSCI `CPU_OFF`。发布前不再接受新任务。token 只表明进入下线路径。
4. 等待方保留 XNU 原等待，并在每个 `processor_sleep` 返回后用目标 `cpu_phys_id`、最低亲和级查询 `AFFINITY_INFO`。要求本代标记、token 和固件 OFF（1）同时成立。现有 `psci_smp_others_stopped` 允许软件 OFF 或固件 OFF 任一成立，只适用于终止流程。当前 stage 4 在固件调用前写入，且 `CPU_OFF` 被拒会停在 WFI。
5. 诊断版给固件确认设置上限，沿用 `PSCI_SMP_STOP_SECONDS` 的 3 秒预算，独立于 XNU token 超时。拒绝、超时或状态不明时记录失败 CPU、返回值和在线位图。禁止跳过该 CPU 继续下主核，禁止向状态未知的核发第二次启动。调度器已提交且无法证明恢复安全时进入既有故障保留与受控复位流程。
6. 恢复沿 `processor_wake → processor_start_reason → processor_dostartup → cpu_start → PE_cpu_start_internal → startCPU → psci_smp_start_cpu`。`IOCPU.cpp:101` 未传播 `startCPU` 的返回值，须在平台层记录并处理失败。启动前重置本代 stage，按 `psci_smp_start_cpu:398` 清内核段和各 cpu data。明确等待本代 RUNNING（3），数值比较 `>=3` 会误收 OFF（4）。
7. 校验每核 `cpu_sleep_token_last`、已清零的 token、对应自 IPI、`SIGPdisabled`、调度器在线数和首个 timer。用已注册 SPI 的使能、路由、计数及完成请求检查共享中断。按原序执行 PostResume 和 `sched_restore_available_cores_after_sleep`。 当前平台等待 CPU_ON 的上限为 5 秒。若多个核依次失败，应在第一次失败处停止并保留错误，不能逐核用尽整个监视预算。

### 4.3 主核先做零驻留恢复

首轮诊断建议仅接纳 `syssleep=1` 的单次原生往返，默认关闭。实现前当前版本的非零值只会放开旧路径，不能作为测试命令。仅当平台初始化、CPU 位图、设备确认和退出恢复均就绪才放行。主核进入后消耗一次许可，防止 powerd 再次请求形成循环。单核配置先拒绝，`GenericARMCPU::initCPU` 和 GIC 的 SGI 设置都以 `ml_get_cpu_count()>1` 为条件，恢复端还会等待自 IPI。

1. 在主核 `quiesceCPU` 调用 XNU 的 `ml_arm_sleep()`。对照 `cpu.c:1034` 的次要核 token 等待、`wake_abstime`、`ml_set_reset_time`、本核 token、串口与性能计数处理。先检查本版 `WITH_CLASSIC_S2R`、`HIBERNATION` 和平台条件，任何依赖 iBoot 睡眠签名或休眠镜像的配置都要在准入前排除。
2. 在 `K/xnu26/patches/41-osfmk%arm64%cpu.c.patch` 中给 K90 主核增加专用分支，位置在上述公共准备之后、Apple 专用 `arm64_prepare_for_sleep` 前。对照 `cpu.c:1130` 的 VM 测试路径，诊断模式直接转 `arm_init_cpu(cpu_data_ptr,0)`。此处保持关中断且不返回。零驻留只测软件恢复，计为 `dry_resume`。 本地镜像的主核分支确认会执行 `serial_go_to_sleep`。应在该调用前后放置内存标记，首次往返也要检查 `serial_init` 之后的输出能否恢复。
3. `osfmk/arm/arm_init.c:730` 清 SleepState、恢复当前线程、初始化 CPU 和时基，经 `PE_init_cpu`、FIQ 和 timer 初始化，调用 `secondary_cpu_main(NULL)`。`cpu_timebase_init(FALSE)` 在主核且 quiescing 时按 `wake_abstime - ml_get_hwclock()` 重建绝对时钟。分别校验绝对、连续和日历时间，跨睡眠耗时用独立计时对照。
4. `osfmk/kern/startup.c:972` 将 NULL 放入 idle thread 的 parameter，`load_context` 恢复 PMAP，调用 `processor_up`、recount 和 `smr_cpu_join`，最后由汇编恢复原栈。`machine.c:446` 应得到 `THREAD_NULL`，此时 CPU 在线、当前线程为 idle、IRQ 关闭。
5. `processor_cpu_reinit` 调 `machine_cpu_reinit` 和 `GenericARMCPU::initCPU(false)`，短暂开中断等待自 IPI，再调 `ml_cpu_up`。`thread_block(idle_thread)` 让原 PM 线程继续，检查 `STARTED_NOT_WAITED → RUNNING`、`processor_inshutdown` 清除和次要核恢复。禁止平台重复调用 `ml_cpu_down/up` 或自行开中断。

### 4.4 固件选择与拒绝处理

[批 23](../progress/2026-11-28-batch23-results.md)记录了 `method=smc version=1.1 cpu_suspend=0x3` 和 OSI 切换成功。DTS 770 行、`L/platform_private.h`、`L/loader_05_layout_run_kernel.inc:777` 及 `psci_smp_init` 相符。K90 使用 SMC，QEMU 的 HVC 配置单独保留。每轮还应读实际 `bootcpu`、`cpumask`、DT 和 MPIDR。`0..0x500` 按 0x100 递增，另有 `0x10000/0x10100`，逻辑 0 与物理 0 要分开记录。

| 路径 | 输入或来源 | 允许执行的条件 |
|---|---|---|
| 能力查询 | 在 `psci_smp_init` 用 `PSCI_FEATURES(0x8400000a)` 分别查询 `CPU_SUSPEND64(0xc4000001)`、`SYSTEM_SUSPEND64(0xc400000e)`，保存原始返回值 | 查询失败或不支持时停止该分支。查询期间不发实际睡眠请求，不切换现有 OSI 策略 |
| 保留上下文 | DTS 的 C4 `0x04`、簇级 `0x01000054`、APSS `apps-pc=0x0200c354`。APSS entry/exit/min 为 2800/4400/10150 µs，父域 phandle `0x1c` 引用 `0x1f` | 扩展格式 StateType 位 30 为 0。先在已有 C4 路径测保留返回，再验证父域协调、计时和唤醒。不能仅凭 DTS 名称请求 APSS |
| 系统下电 | 参考 [PSCI 驱动](https://github.com/torvalds/linux/blob/v6.14/drivers/firmware/psci/psci.c)和[函数号](https://github.com/torvalds/linux/blob/v6.14/include/uapi/linux/psci.h)。x1 为 `LowResetVectorBase` 的物理地址，x2 为 context ID 0，x3 为 0 | 需要固件支持且调用者是系统最后可运行的 PE。当前 loader 常驻另一核，WFE 期间仍在线。常规双核分工下不发此调用。只有平台能证明满足要求并能恢复 loader 时再启用 |

保留返回、被 IRQ 打断或固件拒绝时，主核若已经下线，应先撤销本次临时计时和中断配置再走 §4.3 的恢复入口。记录 `retained`、`pending` 或 `denied`。真正丢失上下文时从 `start.s:104` 开始，按 MPIDR 匹配 `CpuDataEntries`，由 `cpu_reset_handler=start_cpu_paddr` 进入 `start_cpu`。在复位入口和普通返回各记录独立标记。禁止清空所有 pending IRQ、重试未知固件调用或以返回 0 判定下电成功。

**SCM 复核。** 本地参考为 `out/eng02-adreno.O9c7Javf/micode/drivers/firmware/`。以下只用于核对通用库 ABI，未找到 K90 需要由 XNU 编程全局 warm boot 地址的依据。

- `qcom_scm.c:379,408,438` 先尝试 `SET_ADDR_MC`，旧接口只覆盖四核。MC 使用物理入口、四个全域掩码和 warm 标志，旧版四核掩码也包含 loader。两种写入都不能用来探测支持性。
- `qcom_scm-smc.c:213` 中 atomic 选择 FAST。按 SMCCC64 推导 `TERMINATE_PC` 为 `0xc2000102`，旧 `SET_ADDR` 为 `0xc2000101`，普通 `SET_ADDR_MC` 为 `0x42000111`。`flags & 3` 只能确认位掩码，无法推出 L1、L2 的组合值。
- 六参数调用将前三项放 x2 至 x4，x5 指向从 args[3] 开始的 DMA 扩展区。x6 参与 A6 quirk。返回 1 要按 interrupted 续调，`-12` 的延迟重试位于普通调用路径。atomic 提前返回，不运行该重试循环。

### 4.5 生成内核的交叉检查

本地 `K/BUILD/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837` 的 SHA-256 为 `9dc4dad9892e8715dd8c7d9c1321b657b8bac39b4f1855b69d5ea408a8ad48a8`。用 `nm -n` 定位符号，在 Mach-O 的 LC_SEGMENT_64 中按 `fileoff + VA - vmaddr` 取对应字节，再用 Capstone ARM64 检查。以下均为相对函数入口的偏移。该文件只证明本地构建结果。

| 符号 | 可复核的指令或目标 |
|---|---|
| `_processor_exit` | 与 `_processor_exit_from_kext` 同址，`all-alias.exp:80` 也指向同一别名 |
| `__Z16IOCPUSleepKernelv` | `+0x128`、`+0x170` 均调 `_processor_sleep`，`+0x22c` 调 `_processor_wake` |
| `_cpu_exit_wait` | `+0x90` 读 `[x21,#0x1dc]`，`+0xd0` 调 panic。偏移只用于复核，源码用字段名 |
| `_cpu_sleep`、`__ZN13GenericARMCPU10quiesceCPUEv` | 前者 `+0x54` 转 PE，后者主核 `+0x38` 返回，次要核 `+0x50` 调 `_psci_smp_cpu_off` |
| `_processor_offline_intstack` | `+0x40` 调 `_cpu_sleep`，返回后 `+0x5c` 调 panic |
| `_ml_arm_sleep` | 主核 `+0x50` 设 reset time，`+0x74` 进入串口睡眠，`+0x7c` 转专用睡眠。当前构建在此路径没有写休眠镜像的调用 |
| `_arm_init_cpu` | `+0x60` 初始化 CPU，`+0x68` 初始化时基，`+0x9c` 调 `PE_init_cpu`，`+0xb4` 重算 deadline |

`ml_arm_sleep` 还会遍历所有非空的次要核 cpu data 等 token，原循环没有超时。用 §4.2 的本代位图逐核核对后再交给主核。为 K90 增加有界诊断和失败记录，处理没有注册进本轮但仍有 cpu data 的核，禁止给缺席 CPU 代填 token。`gic_v3_irq_cpu_init` 的 WAKER 和 GICD RWP 自旋也须记录超时位置，不能在硬件未就绪时继续发送自 IPI。

### 4.6 唤醒源与中断路由

按 [Linux qcom-pdc.c](https://github.com/torvalds/linux/blob/master/drivers/irqchip/qcom-pdc.c) 的 `pdc_pin_region`、`pin_to_hwirq` 和版本选择复核。DTS 的 `qcom,pdc-ranges` 三元组为起始 pin、父 SPI 起点、数量。先算 `SPI = parent_base + pin - pin_base`，再算 `INTID = SPI + 32`。触发类型来自中断描述。下表采用十进制。

| PDC pin 区间 | 父 SPI 起点 | 数量 |
|---|---:|---:|
| 0～50 | 745 | 51 |
| 51～97 | 527 | 47 |
| 98～129 | 609 | 32 |
| 130～141 | 717 | 12 |
| 142～146 | 251 | 5 |
| 147～162 | 796 | 16 |

1. 从 DTS 872 行取首段 `0x0b220000 + 0x10000`，第二段 `0x164400f0` 单独处理。只在确认客体可访问后读首段 `+0x1000` 的版本和 `+0x100c` 的参数。`IRQ_CFG = +0x110 + 4×pin`，类型占低 3 位，低电平、下降沿、高电平、上升沿、双沿编码分别为 0、2、4、6、7。
2. 对照参考驱动，v2.7、v3.0 的使能在 `+0x10 + 4×(pin/32)`，位号 `pin%32`。v3.2 用 CFG bit 3。GPIO secondary 模式的 mask/status 与版本相关。先确认版本、模式、路由和所有权，未知版本只记录。不要在已启动的系统上执行参考驱动初始化时的整表禁用。
3. 在 XNU 主核上注册唤醒 SPI，`gic_v3_spi_attach` 根据调用核的 MPIDR 写路由。检查 INTID 是否重复、GICD 使能、IROUTER、触发类型和返回码。Group 1 的非破坏性观察用 `ICC_HPPIR1_EL1`，本地 SGI/PPI 查 GICR，SPI 查 GICD，LPI 查 ITS。不要为诊断提前读 IAR 或清 pending。 现有 attach 在编程前写 ICPENDR 和 ICACTIVER，末尾直接 unmask。只在来源已静默时首次注册并回读设备锁存，睡眠切换不能反复 attach。需要迁移时单独保存旧路由，先屏蔽和排空再改 IROUTER，按原使能状态恢复。
4. 首先在运行态验证输入。进入低功耗前快照设备锁存、父控制器和 GIC，执行屏障后复查。若已有唤醒事件则撤销等待。恢复时在清源之前保留第一条 IRQ 及原始状态，汇总并发来源。单独记录是否投递 HID、是否产生屏幕请求。

**电源键。** DTS 12706 行是 PMK8550，12863 行的 PON HLOS 子节点使用 `qcom,pmk8350-pwrkey` 兼容串，slave 0、外设 `0x13`、bit 7、双沿。SPMI0 的 `periph_irq=<0x26 1 4>` 指向 PDC pin 1、高电平，即 SPI 746、INTID 778。PDC CFG 为 `+0x114`。这是多外设共享的父中断，不能仅凭 778 判断电源键。

- `annibale_buttons.c` 当前读取 `0x1310 & 0x80`。按 `APID_MAP` 的 PPID、bit 24 中断归属和 `APID_OWNER` 验证实际 APID 与 EE。DTS 的 chnls 窗口有 4 MiB，现有映射仅 64 KiB。先做偏移加访问宽度的边界检查。
- 对照 [SPMI v7](https://github.com/torvalds/linux/blob/master/drivers/spmi/spmi-pmic-arb.c) 的 `pmic_arb_*_v7` 和 [Gen3 按键](https://github.com/torvalds/linux/blob/master/drivers/input/misc/pm8941-pwrkey.c)。通道基址为 `0x0c500000 + 0x1000×APID`，ACC_ENABLE、IRQ_STATUS、IRQ_CLEAR 在 `+0x100/104/108`。先读 PON 偏移 `0x11/12/13/15/18/19` 和路由，保存原设置。确认受支持的写路径后才配置 bit 7，其他位保持原状。
- 共享 ISR 先屏蔽父级并记录来源，在可保护 SPMI 事务的上下文中按 APID 分派。读取实时和锁存值后，仅对已处理位按 arbiter IRQ_CLEAR、PON LATCHED_CLR（`+0x14`）顺序确认。重读所有待处理来源，确认已解除才解屏蔽。未知共享源需要相应驱动处理，否则撤销该实验。验证按下、释放、快速点按与长按，不能重复投递轮询和中断事件。

**触摸。** `annibale_touch_bus_private.h` 定义 GPIO 162，`annibale_goodix.c:487,646` 使用 TLMM 下降沿锁存与线程轮询。按 [SM8750 wakeirq_map](https://github.com/torvalds/linux/blob/v6.16/drivers/pinctrl/qcom/pinctrl-sm8750.c) 候选是 pin 109、SPI 620、INTID 652，CFG 为 `+0x2c4`。先确认本机 TLMM 路由、PDC 模式及 Goodix 睡眠手势配置。恢复总线后读有效报告再清锁存。单靠定时轮询无法唤醒已停的 CPU。

**其余事件。** 定时器是 INTID 27，先在保留状态验证 CNTV 计数、比较值、使能和到期中断，单次超时按原系统最早截止时间与试验截止时间的较早者设置，退出后恢复原计时职责。充电、基带和 WLAN 分别验证 PMIC／GLINK、IPCC 和 PCIe 唤醒信号，记录实际 IRQ 及恢复后的首个有效事件。运行时能收消息无法证明电源域关闭时也能唤醒。

### 4.7 RPMh 和设备准备

DTS 8056 行的 apps_rsc DRV2 基址 `0x16520000`，TCS 偏移 `0xd00`、间距 `0x2a0`。`channel@0` 为 `(2,3),(0,2),(1,2),(3,0),(4,1)`。按 [TCS 定义](https://github.com/torvalds/linux/blob/v6.14/include/dt-bindings/soc/qcom,rpmh-rsc.h)和 [RSC 分配顺序](https://github.com/torvalds/linux/blob/v6.14/drivers/soc/qcom/rpmh-rsc.c)推得候选布局。上游四类定义未覆盖厂商类型 4，不能直接移植解析器。

| 类型 | 槽及相对基址 | 执行要求 |
|---|---|---|
| ACTIVE | 0～2，`0xd00/0xfa0/0x1240` | `annibale_rpmh.c` 当前枚举三槽，每次最多 8 条。保留外部占用检查和原有完成处理 |
| SLEEP | 3～4，`0x14e0/0x1780` | 先读取固件已有配置，确认资源所有者、容量、使能、等待位及地址与值 |
| WAKE | 5～6，`0x1a20/0x1cc0` | 对每个计划降低的资源取得对应恢复值。缺恢复值时不降低 |
| 其他 | CONTROL 数量 0，类型 4 数量 1 | 保留，禁用通用写入和全表清空 |

在可调度阶段按资源地址汇总各客户端的 active/sleep/wake 值，分别核对 CMD_DB、投票单位和依赖顺序。参照 [rpmh_flush](https://github.com/torvalds/linux/blob/v6.16/drivers/soc/qcom/rpmh.c) 在最后一次 active 完成后提交已核准的睡眠与唤醒集合。若有新投票、foreign slot、超时、未知 solver 模式或分配冲突则取消。本阶段保留现有投票，先完成只读快照和冲突判定。

| 所有者 | 准备与拒绝条件 | 唤醒与回归 |
|---|---|---|
| UFS／APFS | 先完成文件系统同步，再阻止新提交，等传输和任务门铃、软件在途及完成队列全部归零。保留 DMA 映射和 XNU 控制器所有权 | 先恢复时钟、映射、控制器与 INTID 297，再开放提交。读已知文件、检查完成和写回。独立覆盖 Hibern8 进出 |
| GPU／显示 | 等已提交 fence、flip 和 DSI DMA。相机、录制、持续显示或无法停止的 DMA 直接阻塞 | 恢复依赖和 IRQ 后再接收新工作，验首帧、合成、截图及交还 |
| WLAN／蓝牙／基带 | 验证 MSI/LPI 目标、MHI、IPA、GLINK 和唤醒能力。需要持续服务且无唤醒实现时拒绝深睡 | 恢复队列和中断后核对收包、重连及电话业务，不能通过重启固件掩盖恢复失败 |
| 音频／传感器／充电 | 保留活跃播放、采集和系统断言。确认温控和充电保护能独立运行 | 恢复订阅、温度和电池更新，检查时间戳及无重复事件 |

### 4.8 loader、心跳和看门狗

**首批零驻留不扩展共享结构。** `L/loader_03_ufs_block_watch.inc:lc_watch_round` 先判返回、未到达和失联，再处理喂狗、充电、块请求与 USB。`loader_return.c` 每 10 秒递增心跳，`SILENCE_SECONDS=50`。`loader_04_fault_payload_nvram.inc` 的常规 bite 为 30 秒，`loader_05_layout_run_kernel.inc:1018` 在内核启动前请求 60 秒。实际以固件应答为准。rootDomain 停自己的 watchdog 不会停这些机制。

1. 保留 `other_cpu_done`、故障保留、host silence、运行预算和喂狗规则。`charger_poll` 仅在启用且 `hc_list_is_uefis()` 时按 5 秒条件执行。`block_enabled`、USB 活跃、IRQ 屏蔽分别记录。常驻核继续执行原监视循环。
2. 只有需要跨过心跳失联阈值时再引入握手。`loader_live` 与 `kernel_live` 现有末字段为 `scanout_format`，镜像中符号跨度 `0x138`。建议在尾部 `0x138` 追加 magic7，使用 `0x374556494c554e58`。仅靠内核 magic 无法让新内核确认旧 loader 支持握手，loader 还需在 /chosen 发布协议版本和上限。
3. 本地镜像中 `_loader_live` 地址末尾为 `0x1360`，未按 64 字节对齐。新增协议时给结构实例显式加 64 字节对齐，同时检查物理地址、两端缓存行大小及链接后符号地址。若硬件需要更大隔离，拒绝此版本。`0x140` 开始的一行归内核，含 64 位序号、阶段、请求时限和原因。`0x180` 开始的一行归 loader，含应答序号、状态、接受截止时间。按该布局总长 `0x1c0`。两边用静态断言核对偏移、对齐、长度，扫描 magic 时先验映像剩余长度。旧版本、缺字段或对齐不符均只用原协议。
4. 在 CPU 下线前发 PREPARE。每次请求和阶段变化都更新单调序号，先发布奇数序号标记更新中，填完数据后 release 发布偶数序号，按映射做缓存维护和屏障，再 SEV。读端 acquire，取快照后复读序号，只接受前后一致的偶数。loader 保留原监视与退出入口，仅暂停新 P25 分派，等在途结束。存在未完块请求、端点、故障或预算不足时回复 BUSY。过期或旧代 ACK 无效。
5. 内核收到 PREPARE 的同代 READY 后发 COMMIT。loader 重新检查故障、在途请求和预算，写入本次 COMMIT 的 ACK。内核在下线前必须观察到该 ACK。loader 以自身持续计数器计算绝对截止时间，保留能自动退出的等待，持续检查真实返回、故障和 stop。只有同代有效租期内才可暂缓普通心跳超时。RESUME 或 CANCEL 需应答，恢复原监视，要求实际新心跳。没有可靠时钟、看门狗余量、强制唤醒或超时处置时拒绝长睡。
6. 超期时按原资源保留路径停止危险服务，保留诊断。不得假设 XNU 已释放 UFS 或已停止 DMA。禁止无限期喂狗、直接回收内存、直接回菜单。SEV 配对 WFE，不能用它保证 WFI 退出。完成可独立恢复的验证前不安排无人值守长睡。

握手的请求行建议固定为 `seq:u64, generation:u64, phase:u32, reason:u32, duration_ms:u64`，应答行固定为 `seq:u64, generation:u64, request_seq:u64, status:u32, reserved:u32, deadline_ticks:u64`。剩余字节清零。`seq` 各端独立递增，`generation` 每次睡眠加一。`deadline_ticks` 属于 loader 时钟域，内核按自己的单调时钟计算更早的退出时刻，不跨核直接比较绝对值。

每一步都设截止时间。`wdt_set_ms` 当前没有向调用者返回设置结果，`wdt_pet` 还受主机静默与明示驻留条件影响。后续先把实际成功设置、最后成功喂狗、有效运行预算和唤醒恢复耗时分别记入监视状态。任一项未知就拒绝 COMMIT。租期上限取剩余运行预算、可确认的看门狗余量和独立唤醒上限的最小值，再扣除已验证的恢复余量。睡眠期间的新 stop 请求优先触发已验证的唤醒，待恢复完成后走原退出流程。

## 5. P9 面板休眠与唤醒

### 5.1 先选对命令表

**两份参考各有用途。** [合并 DTS](../analysis/data/annibale.dts.gz) 的 chosen 选择 `qcom,mdss_dsi_p11_42_0d_0a_dsc_cmd`。当前 Mu 初始化使用 `M/Platforms/Xiaomi/annibalePkg/RawFiles/Panel_xiaomi_p11_42_0d_0a_dsc_cmd.xml`。将 XML 的 DSIInitSequence 去掉行首空白，按 type、payload 和十进制延时逐条比较，339 条全部匹配 DTS 的 `..._p10_dsc_cmd` 60 Hz 表。第 294 条 `39 6C 01` 在 120、90 Hz 表中分别为 `39 6C 00`、`39 6C 02`。

| 表 | DTS 行号（120／90／60 Hz） | 原始字节／命令数 | 亮屏命令序号，从 1 开始 |
|---|---|---|---|
| 普通 P11 on | 40015／40099／40183 | 1057／97 | 48、49 为 `53 20`、`51 00 00`，61、62 为 `11`、`29` |
| P10 on | 40954／41038／41122 | 5802／339 | 290、291 为 `53 20`、`51 00 00`，303、304 为 `11`、`29`，其后还有 35 条 |
| 两节点 off | 40074／40158／40242、41013／41097／41181 | 180／19 | 前 17 条长包，最后两条短包。六份原始数据相同 |

复核用 `gzip -dc docs/analysis/data/annibale.dts.gz | sed -n '40953,40956p;41012,41013p;41121,41124p;41180,41181p'`。这些行包含整条属性。实现时按节点、timing 和属性名提取，以行号复核。原始数据 SHA-256 前 16 位为 P10 on 120／90／60 Hz 的 `0427d30f39fa995e`、`49ba924696e2dab5`、`8a8c1e8bb4d64155`，共同 off 为 `d9b9d65d76b9cf31`。

Mu 的 `DSIRefreshRate=0x3c0000` 属于启动配置。运行期按实际面板标识、固件版本、模式寄存器和帧计数选择恢复表。仅凭 XML、逻辑显示尺寸或 DPU 帧率无法确认 DDIC 当前模式。`..._p00_dsc_cmd` 的部分 off 表只有 26 字节，不能用于当前配置。

### 5.2 从 DTS 到控制器命令

按 [MiCode 显示驱动 4a58683](https://github.com/MiCode/vendor_opensource_display-drivers/tree/4a586833e811c8ec53e6924116505b5724a90c2d/msm/dsi) 的 `dsi_panel.c:2878`、`dsi_ctrl.c:1289,1670`、`dsi_ctrl_hw_cmn.c:941,1013` 实现。`tools/dts2panelxml.py` 用于生成 UEFI XML，不能覆盖下列原始属性和分组语义。

1. `[ ... ]` 按字节读，`< ... >` 每个 cell 补齐 32 位并以大端展开，保留前导零。每包先验剩余长度至少 7，取 byte 0 类型、2 通道、3 flags、4 后等待毫秒、5～6 大端长度。逐包检查边界、支持的类型、通道和 flags，末包必须恰好耗尽属性且已结束批次。
2. 当前表按 flags 的 `0x40` 合并后继包，直至未置位的包才结束本批。等待从对应批次完成后开始。off 使用 HS，on 使用 LP。先对照同版 `dsi_panel_create_cmd_packets` 和控制器 `LAST_COMMAND`，不得按 XML 每行独立触发。 厂商 FIFO 上限见 `dsi_ctrl.h:67`。
3. 长包头为 `[len低,len高,数据标识,控制字]`，控制字 bit 6 标识长包，只有批末置 bit 7。payload 按 4 字节补 `ff`。短包把命令字放入首字节，单命令批次只有 4 字节。FIFO 额外的配对填充字不计入长度。
4. 关屏首批按次序放入下列 payload，前 16 条头部都保留批次，最后 `51 00 00` 结束。首包头小端字为 `0x40390003`，末包为 `0xc0390003 0xff000051`。随后两批分别为 `0x80050028`、等待 30 ms、`0x80050010`、等待 120 ms。

```text
F0 AA 1E   65 20   CA 01 E8   65 40   CA 01 D4
65 20      CE 01 FC   65 40   CE 01 E8
65 20      D2 01 E8   65 40   D2 01 D4
C9 00 00   CD 00 00   D1 00 00   51 00 00
```

5. 校验 off 的打包长度为 `136,4,4`。P10 on 各批长度为 `584,588,768,636,564,544,340,464,584,8,48,76,88,76,32`，总计 5400 字节。普通 P11 on 为 `584,8,48,76,88,76,32`。两表 `11` 和 `29` 都使用 `0x39` 长包，`11` 后等 120 ms，`29` 后等待为 0。完整 on 是初始化参考，保电唤醒需要另验，尤其要核对厂商页、DSC、刷新率、亮度和后续命令。

### 5.3 DSI 实现与失败边界

现有 `MiniFramebufferDCS.inc:dcs_send` 只验证了一至两个字的 TPG FIFO 操作，固定清 LP 位。`dcs_write` 还会把亮度 0 限制到 `DCS_PANEL_MIN=5`。MiCode 的 `DSI_CTRL_MAX_CMD_FIFO_STORE_SIZE` 为 64，关屏首批 136 字节和亮屏最长批 768 字节均超出这个软件限制。优先实现单控制器 embedded memory fetch。保持普通亮度原路径。

| 步骤 | 细节与通过条件 |
|---|---|
| 分配 | 在正常线程预分配并固定一页，复用同一块缓冲串行提交，容量至少覆盖 768 字节和对齐。DTS 的 MDSS 有 `qti,smmu-proxy-cb-id=1`，DSI 控制器节点未直接给出独立映射。核实 DSI 主设备的 SMMU 上下文、读权限、IOVA 宽度及缓存属性。`DMA_CMD_OFFSET` 是 32 位，检查整个区间可寻址。没有有效映射就停在 D0 |
| 先验 | `0x0ae94000` 的 DSI0，复用 `dcs_test` 的 2.9、CMD_MODE、SW trigger、TPG 空闲检查。先在亮屏用内存通道发送当前已确认的亮度值，在支持读回的面板上比较原 FIFO、`0x52` 回读和错误寄存器。单包成功后再试分组 |
| 保存 | 保存 `+0x03c`、`+0x390`、`+0x050`、`+0x048`、`+0x04c`、`+0x1cc` 和中断使能。保存前核对无在途 DMA 和控制器所有者，避免回写 W1C 状态 |
| 编程 | 按 `dsi_ctrl_reg.h`，`+0x03c` 清 bit 31、30、29、24，置 28，26 按 LP 选择。`+0x390` 清 bit 1，`+0x050` 置 bit 20、16，`+0x048` 写 IOVA，`+0x04c` 写打包长度低 24 位。2.9 按厂商路径核对 `+0x1cc` 低三位优先级 |
| 提交 | 数据先同步至设备，按现有使能清旧 DMA_DONE，屏障后 `+0x090` 触发。沿用现有发送前 20 ms、发送后约 50 ms 检查，转换等待与硬件超时分开计。确认本次 DONE、无 busy 和 `dcs_problem` 无新增错误才可重用或还原 |
| 失败 | 未触发可取消并恢复原设置。已触发后超时就冻结该通道，保留页、映射、现场和最后已确认批号。无法确认 DMA 结束时不写回地址、不重发、不释放，进入资源保留恢复。DONE 只确认传输，另验面板状态 |

### 5.4 锁、取消与亮屏竞态

在 `MiniIOMobileFramebuffer.cpp` 复用 `fPowerOffRequested`、`fScreenOffDeadline`、`fScreenOffCall`。现有 `gFBIdleProbe==3` 才分配回调。`MiniFramebufferFlip.inc` 声明默认 0，`xnu/files/pexpert/gen/annibale_boot_defaults.h:29` 给 K90 加入 3，启动参数可覆盖。新增候选 `panel_power=1` 只在诊断载荷明确启用，日常维持 0。

| 状态 | 输入与处理 | 完成条件 |
|---|---|---|
| On → 等待 | selector 12 收到合法单标量 0 后照常通知触摸、更新请求代次、延后 500 ms。重复 0 不重置同代截止时间 | 只确认已接收请求，最后一帧和延迟回读可先完成 |
| 等待 → D0 | 回调按 `fLock → dcs.lock` 加锁并重查代次、`fLayersShown==0`、DCS_READY、无 pending、CTL_FLUSH、DMA_BUSY。保留 `dcs.sent==5` 与目标亮度判断，执行 `flip_probe_autorefresh(0,true)` | 读回停刷，再确认无 MDP 传输。在停刷下先验命令能完成，否则只保留 D0 |
| D0 → 关屏中 | 取得面板命令独占权，冻结普通写和回读，按 §5.2 发送 HS。不得先改 `dcs.sent`，否则会破坏 D0 条件。厂商 `dsi_panel_disable` 在 MI 分支还先设置亮度 0，若复现此步骤使用专用原始包并记录独立结果 | 逐批记录 DMA、等待起止和请求代次。首批已发后必须按实际完成位置恢复 |
| 关屏中 → SleepIn | `10` 已发送则先完成规定等待。中途收到亮屏时记最新意图，不能并发发送反向命令 | 全部完成才发布 SleepIn。未确认时记 Fault，阻塞系统睡眠 |
| SleepIn → 唤醒中 | selector 12 为 1、有效 swap、需要恢复的亮度或 loader 交还请求统一唤醒。先恢复必要时钟和链路，再按已核准的 LP 批次恢复 | 核对模式、解除停刷、重发最新非零目标亮度并等新帧锁存。只有发送成功才更新 `dcs.sent/sentAt` |
| 唤醒中 → On | 工作线程确认帧计数恢复、无未确认 flush，再放开正常 DCS、回读和 swap | 若已有更新的关屏请求，按新代次重新调度。重复亮屏请求合并 |

- `fLock` 保护请求、代次与图层，`dcs.lock` 保护硬件所有权和亮度命令。跨命令等待释放两锁，以独占状态阻止普通路径插入。重入时先检查代次，已提交的包仍归原工作线程完成。禁止持锁等待需要这些锁的首帧或同步取消回调。
- `dcs.call`、`dcs.check`、swap、手动停刷、超时和交还都能经 `flip_resume_probe_locked` 恢复刷新。统一在写寄存器前检查面板状态。睡眠中普通回读直接延期，亮度只更新 want。swap 先请求恢复，释放锁后等到可提交，首帧完成再由锁存回调确认，防止双方互等。
- loader 交还前在可调度阶段完成亮屏、恢复原扫描缓冲和 DSI 控制器，再走原 quiesce。紧急退出若已处于不可睡眠上下文只检查已完成状态，失败保留资源。不能在 late quiesce 里等待面板的百毫秒延时。
- 熄屏验收同时查看控制器、面板与外部功耗。P11 是 OLED。截图只反映扫描缓冲。若已确认支持 DCS `0x0a`，可在独立实验按面板规范读电源模式，避免在静置窗口中发命令。恢复延迟从请求到首个正确可见帧实测，禁止从历史首帧时间直接扣除等待时间。

### 5.5 D2～D4 的硬件顺序

D1 只改面板和自动刷新。之后每个层级独立验收。设备树 41256 行附近为 DSI PHY v7.2、PLL 3 nm，PHY0 基址 `0x0ae95000`、PLL `0x0ae95500`。按 MiCode `dsi_catalog.c:286` 选 `dsi_phy_hw_v7_2.c`。下列寄存器步骤以已确认控制权、模式和读回为前提。

1. D2 先验证 ULPS，不关供电。`wait_for_lane_idle` 每 10 µs 查 `LANE_STATUS1(+0x14c)`，上限 100 µs。四数据线加时钟且无 split 时停止位掩码为 `0x1f`。`LANE_CTRL1(+0xa4)` 请求 ULPS，等 100～110 µs 后关闭 LPRX/CDRX，`LANE_STATUS0(+0x148) & lanes` 为 0 才算进入。force-HS 和 split 配置按厂商分支处理。
2. D2 退出先打开 LPRX/CDRX，向 `CTRL2(+0xa8)` 发退出请求，等 1000～1010 µs，清 CTRL1、CTRL2，CTRL3（`+0xac`）写掩码再清零，等 100～110 µs。恢复 force-HS 配置并核验每条 lane 退出且达到 stop，之后才能发 LP 命令。
3. D3 确认无共享 PLL 客户端，保存当前分频、SSC、timing、lane 和电源请求。`dsi_pll_3nm.c:1563` 先关 global clock、清 PLL_CNTRL，再执行 disable_sub。`dsi_phy_hw_v7_2_disable` 关闭 LPRX/CDRX，撤 REFGEN，屏障后等 2 µs，清 CTRL_0 的 `0x9f`、LANE_CTRL0，最后关闭 PHY。恢复走对应 enable、PLL 配置、启动和 lock 检查，成功才开 global clock。
4. D4 最后处理 DISPCC。`0x0af00000` 下 `+0x80b0/+0x8010` 为 AHB/MDP CBCR，`+0x9000/+0xb000` 对应 MDSS／INT2 GDSC。[SM8750 时钟驱动](https://github.com/torvalds/linux/blob/v6.16/drivers/clk/qcom/dispcc-sm8750.c) 标明 HW_CTRL 和 RETAIN_FF。先查电源域及 reset、时钟、互连、SMMU 依赖，不能靠单写 GDSCR 断电。恢复先域和总线，再 PHY、PLL、DSI、DSC、DPU，最后面板和首帧。每一步以读回为准。

## 6. P23 待机功耗与联网省电

### 6.1 复用现有基线

[12 月 14 日同机对照](../analysis/2026-12-01-rca-p23-idle-power-gap.md#1124-同机-android-与-ios-锁屏对照12-月-14-日)的条件是无卡、Wi-Fi 联网、USB 满电停充。Android 开机约 10 分钟后平均输入 0.182 W，HackiOS 日常参数为 1.415～1.448 W。Android 只有一次启动，驱动读数来源不同。[分阶段功耗目标](2026-12-14-p23-power-and-frame-pacing.md)继续作为评审目标。

[无线对照](../analysis/2026-12-01-rca-p23-idle-power-gap.md#1125-gpu-与无线芯片的锁屏对照12-月-14-日)保留 `pcie=10 bt=4 modem=3` 与 lowdma，只切 `pcie_power`。`power0` 后段 1.056 W，`restore` 后段 1.448 W。两段各 24 个有效样本，屏幕帧数都未增加。392 mW 包含 PCIe、无线芯片、共享供电和联网活动，每个配置只有一轮。与联网 Android 的 874 mW 剩余差值跨越网络条件，不能分配给 CPU、面板或 loader。

### 6.2 测量步骤与计算口径

以下为后续真机轮的命令。`ROUND` 取本轮已有的 k90auto 目录。P25 未验收前插线开机。锁屏后先确认显示状态、供电协商、停充、温度、运行时长和有效启动配置，再开始安静窗口。

```sh
python3 tools/k90auto/rsh.py "$ROUND" 'sysctl kern.annibale.display_activity'
python3 tools/k90auto/rsh.py "$ROUND" 'sysctl kern.annibale.apss_sleep_stats'
python3 tools/k90auto/idle-sample.py "$ROUND" --seconds 120 --power --wifi-rings --ufs --process-io
python3 tools/k90auto/rsh.py "$ROUND" 'sysctl kern.annibale.apss_sleep_stats'
python3 tools/k90auto/rsh.py "$ROUND" 'sysctl kern.annibale.display_activity'
```

1. 先验证该载荷提供全部选用的 sysctl 和 `ps io`。缺少可选项就移除相同对照组的对应参数并注明。`idle-sample.py` 通过 `battery_power_capture` 控制内存记录，要求采样和 `battery_trace` 起始均为 0，结束在 finally 关闭。中断后复核状态。窗口内不另发日志、截图、网络探测。
2. 读 `run/idle-sample-*.json` 的 `power`。当前轮询约 5 秒。`full_usb_window` 要求全段 `ext=1`、`status=4`、USB 电压与电流及电池电压为正，样本数大于 1 且小于容量，uptime 严格递增，最大缺口 ≤7000 ms，跨度 ≥请求时长减 14000 ms。120 秒窗口至少覆盖 106 秒。检查补电、热状态、帧数、后台 I/O 和进程重启。
3. 现有脚本对逐样本 `µV × µA / 10^12` 求算术均值，分别输出 `usb_w`、`battery_w` 和二者之差 `estimated_load_w`。保留符号并核对电池吸收方向。另算时间加权时，以相邻功率均值乘间隔秒数求和得焦耳，除实际跨度得瓦，单列算法、样本和缺口。无效窗口保留原始读数，禁止用部分停充样本补齐。
4. 真睡眠会停掉内核采样。使用独立带时间戳的功率仪覆盖入睡、驻留、退出和恢复，核对相同供电档位。拔线另用已校准累计电荷与电压，或外部电池测量。热成像固定镜头旁后盖和对照测点，记录环境与起始温度。不同采样来源分表。
5. 每批最多三轮，按 A／B／A 只改一个条件，另一批换顺序。记录原始区间与两次 A 的差异，收益小于重复波动或仪表误差时保留待确认。安静窗口结束后再测联网收包、延迟、首帧和首次横滑。

### 6.3 CPU、APSS 和 loader 统计

`annibale_apss_sleep_stats.inc` 从全局 SMEM item 631 读取两个 32 位字段和三个 64 位字段。比较最多三对快照。解析 `type=… count=… entered=… exited=… accumulated=…`。`ENXIO` 表示初始化时未映射，`unavailable` 表示没找到条目，`EIO` 表示大小或读取异常，`EAGAIN` 表示快照不一致。以上结果都不能补零。

- 同一启动、相同 type、无复位且计数连续才作差。记录 `entered > exited` 的未结算区间。[Linux qcom_stats](https://github.com/torvalds/linux/blob/v6.14/drivers/soc/qcom/qcom_stats.c) 会为仍在睡眠的条目另加架构计数差，项目接口原样输出。优先取完全清醒边界，只有验证计数频率与时钟域一致后才换算秒数。不能用整段窗口长度拟合频率。
- `kern.annibale.cpus` 的 C4、CL5 和 `c4_call_us` 描述软件调用。历史 `STAT_RESIDENCY/STAT_COUNT` 能力查询均为 -1，SMEM 631 有全零记录。分列 PM 请求、软件恢复、实际复位入口、固件累计变化和外部功率。一次唤醒不能确定是哪种电源状态。
- `lc_watch_round` 只有走到空闲分支才 WFE。`CNTKCTL_EL1` 配置 EVNTEN、EVNTI=14、EVNTDIR=0。在 19.2 MHz 且事件位未扩展时，周期为 `2^15 / 19.2 MHz ≈ 1.707 ms`。SEV、已有事件和活跃分支都会改变实际间隔。固定 5 或 10 ms 无法直接用这个值表达。
- 先计每个分支次数、WFE 前后 ticks、提前返回、最长服务间隔、块请求和 USB 延迟。下一批只对比 EVNTI=14 与 15，后者同条件约 3.413 ms。保持原 `saved_cntkctl` 恢复、watchdog、块轮询、USB 活跃窗口和超时优先级。检查事件扩展位和读回，未经测量不改默认。

### 6.4 STA 请求到 WMI

| 检查位置 | 现有行为 | 新增诊断或修正条件 |
|---|---|---|
| `annibale_apple80211.c:394,837`、`annibale_sta.c:580` | set 5 先写 `sta_powersave_enabled` 再查 ops。无回调时可返回 0。get 5 读该布尔值 | 保留请求语义，另记请求是否出现、目标值、序号、ops 是否就绪和返回值 |
| `K/wifi/lx/src/lx_join.c:1049,366` | 缺 radio/vif 时返回 ENXIO。正常时设置 `vif->cfg.ps`。分离回调路径把 BSS_CHANGED_PS 送给 `link_info_changed` | 记录关联代次、link、vdev、实际回调和 `cfg.ps`。现有宿主测试覆盖分派，未覆盖无线固件 |
| `lx_join.c:732` | 关联通知包含 ASSOC、BEACON_INT、ERP、QOS，未主动重放 PS | 首次关联、断联重连、先 set 后创建 vif 各测一遍。只在发现请求未应用时补重放 |
| `K/xnu-deps/build/ath12k/src/ath12k/wifi7/hw.c:428,495` 和 `mac.c:5080` | WCN7850 HW2.0 声明 `supports_sta_ps=true`。处理 BSS_CHANGED_PS 时复制至 `ahvif->ps`，调用 `ath12k_mac_vif_setup_ps` | 核对运行时硬件版本、STA 类型、link 和 vdev 状态。修改通过跟踪的 ath12k 补丁进入构建 |
| `mac.c:4484,10485` | vdev 建立路径显式关闭 PS。启用路径先设 inactivity，dynamic_ps_timeout 为零时按 beacon_int 换算。参数失败会提前返回，模式下发失败只告警 | 分别记录 `ath12k_wmi_set_sta_ps_param` 和 `ath12k_wmi_pdev_set_ps_mode` 的调用、值、返回、最后一次明确关闭与时间。成功下发仍需验证实际收包 |

修正时把请求留在拥有 STA 生命周期的层，区分从未请求与明确关闭。关联完成、vdev 重建或目标改变后在现有串行工作上下文读取最新请求，按关联代次和请求序号去重。释放 `sta_lock` 后调用，沿用 ops 引用保护。`bss_changed` 自己取得 wiphy mutex，禁止外层再次持有。断联使本代完成状态失效，迟到回调不能覆盖新代。失败保留原错误，下一次有效关联或请求再试。

实施位置按 `K/xnu26/build-macos.sh:63` 核对。`tools/mk-ath12k.sh` 生成 `xnu-deps/build/ath12k/out/ath12k.o`，先确认补丁已应用到 `src/ath12k/mac.c`，再核对最终链接对象。`tools/tests/test-annibale-wifi-powersave.py` 目前只提取 `bss_changed` 和 `boundary_powersave`。新增用例需覆盖无 ops、无 vif、关联重建、明确关闭和参数下发失败。

### 6.5 PCIe 与 MHI

1. `mhi_pcie_fw.c:363` 的 `card_link_setup` 在下载前关闭端点 ASPM。`mhi_pcie.c:1015` 调 `mhi_pcie_wake`，向通道 127 门铃写 1 并保持。先在既有访问点记录根端口和端点 Link Capabilities／Control／Status、L1SS Control、CLKREQ、MHI 状态和门铃写入。禁止为了统计在静置期间追加周期性 BAR 读取。
2. `wifi/lx/ath12k/lx_pci.c:bus_looks` 分开统计 timeout、signal、IRQ 和 other。`mhi_pcie_fw.c:ipcr_thread` 有独立的 2／10 ms 等待。记录控制消息、CE 和 DP 实际工作以及 BAR 访问，空数据环无法排除控制面仍忙。
3. 先做 LPI 与轮询对照。`lx_pci.c:400` 的 `wifi_idle_poll_ms` 仅在值为 10 时采用 10 ms，其余取 5 ms。用 `kern.annibale.gic_lpi` 和 `kern.annibale.wifi_rings` 记录实际投递。延时实验固定中断策略，单独配对。保留电源和硬件状态的同轮温返回要检查 ITS/LPI 表与目标、旧映射、第二次关联、收包和 UFS 交还。两次启动间经过 PSCI 复位不能覆盖此项。
4. 再逐项验证 ASPM 和按需 wake。将超过前 4 KiB 的寄存器访问、窗口切换、门铃和恢复操作纳入同一访问计数。首个使用者请求 wake 并确认可访问，最后一个完成且无在途 DMA、队列或恢复事务后才允许释放。新请求并发到达时取消释放。IRQ 不能等待固件的路径转到工作线程。任何未覆盖访问、超时或错包都恢复常驻 wake，禁止直接删除门铃写入。
5. 同一 AP、信号条件、Beacon 和 DTIM 下复测锁屏下行、通知、丢包、延迟分布、吞吐、重连、蓝牙与蜂窝共存。只在联网功能保持且重复测量有收益时采用。`pcie_power=0` 只做归因对照，另核对硬件实际未上电。

## 7. P25 首次插线与 loader 恢复

### 7.1 固件与入口

[原始复现](../analysis/2026-12-11-usb-hotplug-after-boot.md)适用于 v0.2.8。插线开机可以枚举，晚插线在 iOS 中及返回 loader 后未枚举。曾经拔线后 `usb_connected` 仍为 1。因此不能仅靠这个标志判断物理端口，也没有足够数据承诺重复插拔。

将 `out/usb-hotplug-re/` 的三个 PE 与 `M/Binaries/annibale/QcomPkg/Drivers/` 下各同名模块逐文件计算 SHA-256，结果相同。下表用摘要前 16 位，所有偏移均为本版 RVA。复核时按 PE 节表转换文件偏移，这三个样本 .text 的 RVA 和文件偏移均为 `0x1000`。部署还要比对实际打包的 FV。

| 模块 | SHA-256 前缀 | 复核位置 |
|---|---|---|
| `UsbConfigDxe.patched.efi` | `2525db2fc1cd135e` | 与同目录未补丁样本的差异位于 `0x4bb0` 那条分支。以 patched 版本为准 |
| `UsbPwrCtrlDxe.efi` | `ab28667f6f3eee66` | 协议表 `0x80e8`，版本 `0x10003`，`+0x30` 指向 `0x1620` |
| `UsbfnDwc3Dxe.efi` | `c1977e23c78721c4` | 连接检测 `0x6368`，缓存变化后 `0x642c` 调 `0x6174` |

1. `L/loader_06_usb_entry.inc:usb_start` 使用 `QCOM_USB_INIT_EVENT_GUID` 建立设备实例。`start_attempted` 和 USB 指针已限制重复初始化。P25 沿用该实例和端点，不能周期性重新 start。
2. `UsbConfigDxe` 在 `0x4378～0x439c` 创建 `0x80000200` 事件，TPL 为 8，回调 `0x4740`，上下文为 NULL，句柄保存于 `+0x147c0`。`0x43b4` 主动 SignalEvent 一次，`0x43d0` 用 TimerPeriodic 和 `0xf4240` 个 100 ns 单位设置 100 ms 周期。
3. 回调在 `0x47b4` 调 `0x79f4`。对合法端口 0，该函数写两个固定输出。后续 `0x47e4 → 0x75ac` 才处理端口变化。`0x76d8` 用 GUID `e07df17e-e79e-4150-9378-50623a14994a` 查电源协议，`0x76f0` 经 `+0x30` 调用。`0x494c` 与 `0x497c` 可进入 lane 和 compliance 分支。
4. `UsbPwrCtrlDxe:0x1620` 检查就绪再转 `0x4708`。端口配置步长 `0xc8`，先看 `+0x30`、失败后可查 `+0x34`。类型 2 经 `0x5274` 调下层接口 `+0x140/+0x138`，类型 6 经 `0x55b0` 读取内存状态。实际类型和后备选择要记录，不能假定每轮都只查缓存或只读 PMIC。
5. `UsbfnDwc3Dxe:0x638c` 在适用分支调用接口 `+0x30`。`UsbConfigDxe:0x159c → 0x546c` 对参数 5 经 `0x78e8` 读取 `[*(base+0x142d8)+0x10]`，值 1、2 对应连接。若端口缓存未更新，持续调用 handle_event 也无法生成该变化。
6. `L/loader_03_ufs_block_watch.inc:938` 在 K90 启动另一核前执行 `held_irq_mask`，保存 DAIF 和 ICC_IGRPEN1_EL1，屏蔽异常并关 Group 1。正常返回和保留资源返回的恢复条件不同。应区分固件定时器未调度、端口状态未更新、充电类型未确定、DWC3 未运行和端点未排队五类故障。

### 7.2 变量服务的实际行为

`M/Platforms/Xiaomi/annibalePkg/Include/DXE.inc` 选择 `VariableRuntimeDxe`。`annibale.dsc` 经 PakalaPkg、QcomPkg 包含 `SiliciumPkg.dsc.inc:83`。本地 `M/Build/annibalePkg/RELEASE_CLANGPDB/AARCH64/MdeModulePkg/Universal/Variable/RuntimeDxe/VariableRuntimeDxe/DEBUG/AutoGen.h:189` 中 `PcdEmuVariableNvModeEnable=1U`。

- 在 `M/Mu_Basecore/MdeModulePkg/Universal/Variable/RuntimeDxe`，`VariableNonVolatile.c:304` 选择模拟 NV，`VariableDxe.c:664` 安装读取函数。`Variable.c:926,2527` 依次搜索 volatile、HOB 和 `mNvVariableCache`。这个构建的普通查找路径已经使用内存。保留固件的变量锁、状态码、长度协商与属性处理。
- `UsbConfigDxe` 的 RT 指针槽为 `+0x14750`，GUID 位于 `+0x13098`，值为 `882f8c2b-9646-435f-8de5-f208ff80c1bd`。按最终间接调用指令和表槽区分读写，不能只看字符串引用。

| 变量 | blr RVA | 表槽与参数 | 已确认范围 |
|---|---|---|---|
| `UsbfnForceComplianceMode` | `0x35f4` | `+0x48 GetVariable`，容量 1 | `0x497c → 0x3598` 的条件分支 |
| `UsbCCLaneOverride` | `0x5128` | `+0x48 GetVariable`，容量 1 | `0x494c → 0x5094` 的后备分支 |
| `UsbfnMaxSpeed` | `0x3f30` | `+0x58 SetVariable`，属性 3，长度 1 | 入口初始化分支，未确认插线回调会执行该写入 |
| `EnableSLTLoopback` | `0x3f8c` | `+0x58 SetVariable`，属性 3，长度 1 | 同属初始化代码 |
| `EnableHighSpeedOnlyForPri`、`UsbConfigPrimaryPort`、`UsbfnEnableQcFnHLOS`、`UsbDeviceSecPort` | `0x3e38/0x41c0/0x4408/0x4f74` | `+0x48 GetVariable` | 单独调用点，不能全部归给定时回调 |

跨驱动继续追踪可见另两种读取方式。`UsbConfigDxe:0x1884` 可按索引查 `0x13238 + index × 0x88` 的变量表，索引 5、6、9 分别指向 `UsbfnMaxSpeed`、`ForceUsbDeviceModeCompliance`、`UsbCCLaneOverride`。`EnableSLTLoopback` 在 `0x3d14` 还有直接读取点。

`UsbfnDwc3Dxe` 在 `0x61c0` 调用 `0x3870` 初始化路径，其中 `0x3c60` 通过本模块 RT 表 `+0x48` 读取 `UsbfnMaxSpeed`，容量 1，失败时选值 4。`0x18dc` 读取 `HighSpeedOnlyForPrimary`，`0x468c/0x689c` 读取 `ForceUsbDeviceModeCompliance`。GUID 与 UsbConfig 相同。后面三个位置只确认了调用点，是否经过取决于路径。

首版不改 Runtime Services 表。其他 DXE 的回调、变量通知、NPA 或协议提供者仍可能访问共享资源。固件换版必须重新检查 FV、变量后端与调用图。若实机采用另一套变量服务且无法确认安全，关闭运行期间分派。

### 7.3 分派方式与事件有效期

优先在可维护的 Mu 端提供受限的轮询入口，由固件管理事件寿命。若只改 loader，使用下列版本限定的诊断方案。外部模块只接收允许或拒绝结果，不保存任意回调地址。生产启用前需要固定并核对实际固件构建身份。

1. 在 handoff 前用 `LocateProtocol(e722b03f-b250-42ce-8ebd-5bd51812d037)` 取得 UsbConfig 接口。核对首字段 `0x20001`。`0x14118` 的模板经 `0x3df4/0x3ea0` 复制，`+0x30` 指向 `0x159c`。以函数指针减 RVA 得候选基址。校验已加载镜像的范围、机器类型、节边界及接口位于 `+0x14408` 或 `+0x142e0`，拒绝算术溢出和不可读指针。
2. 将 `+0x147c0` 作为句柄槽。`0x4b2c/0x4c1c` 可执行 CloseEvent，随后清槽。优先由 Mu 在创建与关闭时记录代次和有效性。loader 诊断只在同核、已知 TPL、排除并发 close 且能验证内存寿命时读取，句柄变化或未知就停止，不能沿用旧句柄。
3. `M/Mu_Basecore/MdeModulePkg/Core/Dxe/Event/Event.h:37` 的 AArch64 IEVENT 含 `+0x00` 签名 evnt、`+0x08` 类型、`+0x0c` SignalCount、`+0x20` NotifyTpl、`+0x28` NotifyFunction、`+0x30` NotifyContext。检查与 §7.1 完全相符。签名单独无法证明对象仍有效。
4. `Event.c:531` 在 SignalCount 为零时排队。`Tpl.c:95` 降 TPL 时能执行其他待处理通知，并可调用 `CoreSetInterruptState(TRUE)`。单次 SignalEvent 成功仅说明请求被接受。先在不运行 XNU 的独立诊断中记录进入、分派、回调结束、退出 TPL、DAIF 和 Group 1。外层事后恢复不能保护回调期间的临界区。
5. 若普通 SignalEvent 会开放中断或分派未审查的通知，运行期间停用此方案。Mu 受限入口须在事件仍归本驱动、未排队且无嵌套时执行一次同等端口检查，保持 TPL 与硬件中断约束，退出恢复原状态。禁止直接跳到固件内部地址。不能证明所调下层也满足条件时只保留开机前方案。

建议的 Mu 接口只暴露当前控制器的 `PollPortOnce`。在板级 DXE 初始化时绑定 UsbConfig 实例和固件版本，事件创建与关闭由 Mu 端登记。若无法把调用限定到该实例和当前代次，就不发布接口。loader 在 handoff 前完成协议查找，运行时不重新枚举全部驱动。

| 参数或结果 | 契约 |
|---|---|
| 输入 | 协议版本、控制器号、预期事件代次、可用微秒预算。禁止接收调用方指定的事件地址或函数指针 |
| 同步输出 | 固件状态、是否实际分派、端口变更、端口角色、当前代次、耗时。结果为 unknown 时不改变连接标志 |
| `EFI_NOT_READY` | 事件正在执行、等待通知、调用上下文不合格或预算不足。本次不调用，返回主循环 |
| `EFI_UNSUPPORTED` 或代次不符 | 关闭当前候选。版本与绑定只允许在确认资源归还后重新建立 |
| `EFI_SUCCESS` | 只消费明确的端口观察结果。连接状态仍由 `USB->handle_event` 更新，回调不能直接排队 OUT |

若保留原定时事件，必须保证同一时段只有一个来源触发端口处理。进入人工分派前核对原定时器没有待分派回调，正常归还时先关人工入口再恢复原定时器。发生故障或资源保留时不主动恢复固件中断。

### 7.4 状态与调用位置

| 状态 | 进入或退出条件 | 允许动作 |
|---|---|---|
| Disabled | 无 USB、固件未知、故障、端点隔离、原生 USB 正在或已经接管 | 只保留现有流程，不调用新入口 |
| Armed | 本次冷启动从未收到 Connected，初始化成功且有可验证的分派入口 | 在合格空闲点按 100 ms 最小间隔检查，使用 CNTFRQ 换算，按上次结束时刻限频 |
| Dispatching | 已取得排他权限且检查未过期 | 记录开始 tick，拒绝重入，至多分派一次。同步返回后立即重查 ownership 和返回／超时条件 |
| AwaitDevice | 观察到物理 attach 或控制器已开始初始化 | 继续原 handle_event。记录端口类型、连接及首个 OUT。未判明物理状态时不得重复初始化 |
| ConnectedOnce | 两处合法 DeviceStateChange 的任一处报告 Connected | 标记本启动已成功，保持至冷启动。断开后保留原端点状态机，重复插拔另测 |

- `usb_poll_command` 同时被启动菜单和监视循环调用。挂点限定 `lc_watch_round` 中已完成本轮退出、预算、看门狗和块请求检查之后。已收到命令、USB 近期活跃、持有 IN／OUT、存在 queued/invalid/lost 或待 abort 时跳过。保留 `USB->handle_event` 原有的连接和传输完成分支。
- `usb_wait` 还承担实际传输。只有 `usb_command_loop` 的无连接等待可考虑分派。`usb_rx` 在请求未释放时也会调 `usb_wait(0xff,0)`，故仅检查 endpoint 不够。给最外层等待传入明确来源，避免在回复、数据传输、boot menu 和故障服务中嵌套。
- `active_watch` 表示正常监视阶段，不能单凭它判定 UFS 可用。`kernel_resources_held`、`firmware_fault` 或状态未知时保持原隔离。若需要在 returned-held 中恢复连接，单独证明受限入口完全不碰被保留资源并经生命周期测试后再开放。普通返回且中断已恢复时用原固件定时器。
- 将充电器和电脑端口分开。DCP、浮空或未知类型保持供电策略，等待可靠 detach 后才允许重新识别，禁止强制改判数据口。若无法在不初始化控制器的条件下检测 detach，首版保持停用直至冷启动。

### 7.5 时间与资源约束

`UsbfnDwc3Dxe:0x6258` 初始化计数为 `0x65`。结果为 8 时 `0x628c` 经 Boot Services `+0xf8` 执行 Stall(10000 µs)，然后递减。连续 101 次等待的请求总时长为 1.01 秒。耗尽后 `0x62fc → 0x61ac` 还会继续初始化。这个等待位于 Usbfn 电缆状态处理，不能把它算作 UsbConfig 定时回调的固定上限。

- 分别计 `signal_ticks`、`callback_ticks`、`handle_ticks`、`last_block_gap` 和 `last_pet_gap`，计时覆盖成功、超时和错误。`usb_wait` 在 running、held、fault 下预算为 3 秒，普通等待为 10 秒。同步固件调用不能被外层计时抢占。若无法给出最坏耗时或剩余预算不够，拒绝调用。运行期间如需拆分长等待，必须先有固件支持的分步接口。
- `hc_list_is_uefis()` 在 `!hc_known` 时也返回真。涉及存储的调用必须确认 `hc_known`、UEFI 列表基址、运行位、两类 doorbell 及所有权在整个调用期间都成立。XNU 持有 UFS 时只允许已验证无存储访问的分支。不能临时换表，也不能暂停块邮箱来等待插线。
- `spmi_hv_lock` 仅保护 XNU，`annibale_rpmh_lock` 也不覆盖固件。先记录两条 PwrCtrl 后端及其后备路径对 APID、GLINK 通道和 TCS 的使用。若共享，须在双方正常线程中停止新请求、排空并明确授权，再做单次分派。禁止持有内核自旋锁调用 DXE，不能靠错开 charger_poll 时间解决跨核并发。
- `loader_03` 判定超时后本轮立即结束。禁止在超时决定后继续 USB、块、充电或补喂狗。回调异常、耗时越界、资源变化或接口失效时锁存首个失败，关闭本次启动的新分派并保留端点所有权。只有原控制器完成事件才能释放已有请求。

## 8. 实现文件和接口

| 文件或目录 | 交付内容 | 首个能识别错误的检查 |
|---|---|---|
| `K/xnu26/patches/23-iokit%Kernel%IOPMrootDomain.cpp.patch`、`41-osfmk%arm64%cpu.c.patch` | 单次休眠许可、可取消阶段检查、主核公共准备后的恢复分支 | 默认拒绝，未知值拒绝，取消后可以继续调度且不增加驻留 |
| `K/xnu/files/iokit/Kernel/GenericARMPE.cpp`、`osfmk/arm64/psci_smp.c` 与头文件、`gic_v3_irq.c` | 分开可恢复和终止路径，token、固件确认、每代启动和自 IPI | 次要核退出期间共享 SPI 使能与路由不变，OFF 无法满足 RUNNING |
| `K/xnu/files/bsd/dev/annibale/` 的 `annibale_buttons.c`、`annibale_goodix.c`、`annibale_rpmh.c` | 唤醒来源、只读路由和资源快照，先验证运行态 IRQ 再改 PM | 未知 APID、共享未处理源、未归属 TCS 均阻止进入 |
| `K/xnu/files/iokit/Kernel/` 的 `MiniFramebufferUserClient.inc`、`MiniIOMobileFramebuffer.cpp`、`MiniFramebufferDCS.inc`、`MiniFramebufferFlip.inc`、`MiniFramebufferSysctls.inc` | 请求代次、命令传输、恢复顺序、状态读回。新增命令表单独生成并保留来源摘要 | off 三批共 144 字节，亮屏表和实际模式匹配，DMA 未完成时映射仍有效 |
| `annibale_sta.c`、`K/wifi/lx/src/lx_join.c`、`K/wifi/lx/ath12k/patches/`、`lx_pci.c`、`bsd/dev/mhi/` | 请求与实际下发的时间线、按需重放、访问计数 | 创建 vdev 后明确关闭 PS 可被观察，旧代完成不影响新代 |
| `L/loader_02_platform_cpu_ufs_survey.inc`、`loader_03_ufs_block_watch.inc`、`loader_05_layout_run_kernel.inc`、`loader_06_usb_entry.inc`、`efi.h` | 监视计数、P25 单次分派、两处连接状态更新。长睡阶段再与 `loader_return.c` 同步协议 | 普通等待、运行中、故障、held 和返回后各自走正确分支 |

诊断读数采用现有 `kern.annibale` 输出风格。新增项应在已有 sysctl 所属层注册，只在正常上下文格式化快照。禁止导出原始地址、固件指针、设备身份和网络标识。

| 拟新增读数 | 字段和写入方 |
|---|---|
| `sys_sleep` | PM 线程写 `seq,requested,blocked,reason`。每核存 `phase,token,affinity,ret,ipi,ticks`。恢复线程汇总 `dry_resume,retained,reset_resume,aborted,wake_intid,source,elapsed_valid`。未知时长标无效 |
| `display_activity` 扩展 | 面板工作线程写 `generation,target,phase,batch,dma_done,error,first_frame_us`。保留旧字段和顺序，区分已接收、已停刷、已传输、面板已确认 |
| STA 与总线 | 分列 `assoc_gen,request_seq,requested,callback,ps_param_rc,ps_mode_rc,applied_gen`、BAR 访问和 wake 持有时间。未执行的返回值标 unknown |
| loader 内存摘要 | 最后一次合法阶段、拒绝原因、事件代次、PwrCtrl 分支、累计耗时和最大间隔。复用内存日志，退出后读取，禁用固件磁盘日志 |

## 9. 执行批次与前置条件

先按[开发指南](../development.md)同步跟踪源码和展开树，核对构建输入、固件哈希、实际 cmdline 与内核默认参数。下列命令供后续实现后使用。本次没有构建、打包或发送设备命令。

```sh
python3 tools/run-host-tests.py test-annibale-wifi-powersave
python3 tools/run-host-tests.py test-annibale-battery-power
python3 tools/run-host-tests.py test-psci-idle
python3 tools/run-host-tests.py test-gic-v3-irq
python3 tools/run-host-tests.py test-fb-flip-rows test_challenger_m6_backlight
python3 tools/run-host-tests.py test-annibale-rpmh-completion
python3 tools/run-host-tests.py test-loader
python3 tools/bootargs.py --check
python3 tools/check-docs.py
```

1. **测量与网络**。先在原日常配置取基线，增加只读计数后复测开销。依次查 STA、数据环、MHI、ASPM、loader。每次只改变一个条件。完成一项再按 §6 更新有效窗口和功能回归。
2. **显示**。宿主解析 DTS 和 XML，测试截断、越界、批次未结束及 LP/HS。先做亮屏单包、分组、停刷后发包，再做 D1。D2～D4 各自单独验收，真实模式、DMA 地址或独立恢复条件缺失时留在 D0。
3. **系统**。先在宿主验证次要核状态和 GIC 写集合，真机先跑正常态中断，再做一次无等待恢复。下一批测试定时唤醒和单一外设唤醒。最后才考虑跨心跳的长睡。常驻 loader 与最后 PE 条件冲突时保留已有 PSCI idle，不发 SYSTEM_SUSPEND。
4. **P25**。先检查原版无 XNU 时能否首次插线，再在独立固件诊断环境核对分派和中断。运行态和 returned-held 分开验收。无法保证原恢复通道时不发起无连接真机轮。

按[真机轮运行规则](k90auto-run-protocol.md)和[设备手册](device-test-playbook.md)执行。每批最多三轮，保留启动前后版本、首个失败、日志和回退结果。运行后检查系统进程、GPU、亮暗交替和资源保留。没有可靠退出路径的实验不能交给无人值守流程。

## 10. 回归矩阵

| 场景 | 必须验证 | 停止条件 |
|---|---|---|
| CPU 往返 | 每代所有预期核各完成一次下线和上线，主核先恢复，自 IPI、timer、时钟与 PM 通知配对 | token 缺失、固件拒绝、旧 stage、CPU 数变化、时钟倒退或重复通知 |
| 中断和 DMA | UFS 读与受控写回、GPU 新提交、Wi-Fi 收包、蓝牙、触摸与键盘事件逐项恢复 | 共享 SPI 被意外屏蔽、LPI 丢失、门铃未排空、设备仍在访问释放的页 |
| 快速锁亮 | 500 ms 内撤销、首批后亮屏、Sleep In 等待期唤醒、重复 0/1、回读与 swap 并发 | 旧 worker 覆盖新请求、黑屏、花屏、反复闪烁、漏帧或等待互锁 |
| 显示交还 | 分别从 D0、D1、唤醒中请求退出。先在宿主模拟 DMA 超时，再独立验真机正常交还 | 扫描缓冲或刷新未恢复，超时后重用地址 |
| 息屏联网 | 完整供电窗口、无意外亮屏，核对网络与温度。另测通知触发和无卡场景 | 截短窗口、热状态变化、无线掉线、重复重启或功耗差低于可分辨范围 |
| P25 首次插线 | 记录物理插入、回调、端口变化、USB Connected、首次 OUT 和主机应答时刻。约 2 秒是历史建议目标 | IRQ 状态变化、晚到终端释放错误、UFS 或看门狗异常、不可恢复 |
| P25 反例 | 插线开机、充电头、未识别端口、已连接后拔插、错误固件、句柄关闭、在途端点、超时后保留、原生 USB 接管 | 误入设备模式、重复初始化、继续调用已关闭句柄或接管后执行固件 USB 操作 |

P25 先在主机枚举，确认序列号完整且为 `xnuloader` 后才串行执行下列只读检查。运行期间 `result` 记录 `last_result`，不要求为 idle。返回后按本轮期望区分正常返回与资源保留。只有已确认连接才验证五指退回。

```sh
fastboot devices
fastboot -s xnuloader getvar product
fastboot -s xnuloader getvar build-id
fastboot -s xnuloader getvar result
```

宿主测试应执行真实生产函数，分别替换固件、计数器、GIC、DSI 和完成事件。至少让缺失 token、OFF 误判为 RUNNING、错误的短包长度、迟到终端、跨代消息、未释放 DMA 和无效功率窗口各触发一次预期失败。现有测试只能覆盖已有行为。

## 11. 验收边界

- ✅ 已完成静态复核。可先实现的是 P23 计数和关联重放测试、P9 的下线与零驻留测试、面板命令打包和 P25 固件身份检查。四项互相独立。
- ⚠️ 有风险。主核直接返回、退出路径复用全局中断屏蔽、全域设置 warm boot、无期限停止 loader、单包 FIFO 发送整表、资源保留期间分派未知 DXE 都可能造成设备失联。失败时保留首个异常和资源所有权，回到已验收配置。
- 🔍 未验证。实际固件能力与 PDC 版本、PON 写权限、设备唤醒与 APSS 驻留、DDIC 当前模式与保电恢复、DSI DMA 映射、PwrCtrl 后端、固件调用最坏耗时和联网功耗变化需要相应真机读数。按 §9 分批取得，任何一项缺失只阻止依赖它的阶段。

## 12. 2026-12-26 核对与阶段一实现

对照 2026-12-26 主干（`9c4ad31d`），本文原设计中已有四项落地：Wi-Fi STA 省电默认开启（`lx_join.c`）、PCIe L1.2 与 MHI 按需唤醒（`mhi_pcie_sleep.inc`、`annibale_wake_pin.c`）、loader 核 0 休眠（`loader_03a_core_sleep.inc`）以及 RPMh SLEEP/WAKE TCS 与面板链路休眠（`annibale_rpmh_sleep.inc`、`MiniFramebufferPanelSleep.inc`、`MiniFramebufferLinkSleep.inc`）。P25 的 `xnuloader` USB 热插拔轮询由 USB 专题承接。

本轮在保持默认行为不变的前提下完成三项内核实现，全部通过 ASan/UBSan 宿主单测与 arm64 XNU 头文件 `-fsyntax-only` 检查：

- **P9 原生系统休眠阶段一（`syssleep=1`）**：在 `GenericARMPE.cpp`、`psci_smp.c`、`psci_smp_sleep.inc`、`gic_v3_irq.c` 与补丁 `23`/`41` 中修复五处缺陷：主核 `quiesceCPU()` 进入 `ml_arm_sleep()` 不再触发 `zombie processor`，次核退出前写入 `ARM_CPU_ON_SLEEP_PATH` 并只停用本核 redistributor 保留共享 SPI，`gic_v3_irq_cpu_init()` 在休眠恢复时重新初始化 GICR/ICC，`psci_smp_start_cpu()` 改为精确匹配 `PSCI_SMP_CPU_RUNNING (3)`。
- **P9 单次门控与诊断**：默认 `syssleep=0` 保持关闭，拒绝未知参数与单核启动。`syssleep=1` 初始只发放 1 次休眠许可并在主核进入休眠时消耗，防止 `powerd` 反复触发休眠，后续可通过 `kern.annibale.sys_sleep_arm=1` 重新装填，状态与 `PSCI_FEATURES(PSCI_SYSTEM_SUSPEND)` 探测结果经 `kern.annibale.sys_sleep` 导出。
- **按键唤醒中断与锁超时取证（`#37`、`#41-4b`、`#62`）**：修复 `annibale_buttons_irq.inc` 在共享 SPMI0 EE0 外来中断达到 `KEY_STRAYS` 后永久屏蔽 `KEY_INTID (778)` 并回退 16 ms 轮询的问题，改为退避冷却（200 ms 至 5000 ms）与息屏 250 ms 齐拍等待并自动恢复中断；在清 `REG_INT_LATCHED_CLR` 前先读 `REG_INT_LATCHED`，保留唤醒期内的短按动作（同时以 100 ms 释放保护窗过滤正常松手后的尾沿）。在 `osfmk/kern/lock_ticket.c` 的 `lck_ticket_timeout_panic()` 触发 `panic()` 前对锁持有核调用无锁 `annibale_stuck_cpu_dump()`，用于捕获 `#62` 类 125 ms 锁超时现场。
- **P23 §10.14 DDR 休眠诊断开关（`#37`）**：默认 `kern.annibale.ddr_sleep_mode=0` 维持 `MC0`/`SH0` 保持唤醒（`0x60004001`）的安全配置；提供显式诊断位图 `1`（按原厂表在 SLEEP TCS 放下 `MC0`/`SH0` 且 `SH0` WAKE 不等待）与 `2`（按原厂表在 SLEEP/WAKE TCS 纳入 `ldof1`/`ldog3` 降 LPM/关断与唤醒恢复），供真机按单变量排查 `PMU_ERR`/`TO_INT 0x14c`。

真机待验证项：

- 🔍 `syssleep=1` 单次往返验证：核对 `kern.annibale.sys_sleep` 中 `cycles=1/1`、`secondary_timeouts=0`、`wake_failures=0`、`non_master_spis=0`，以及 UFS/GPU/Wi-Fi/触摸/按键恢复正常且 `powerd` 不重复触发休眠。
- 🔍 按键唤醒与 `#41-4b` 验证：核对息屏短按电源键不丢事件，以及 `say_summary` 中 `irq_masks`/`irq_rearms`/`latched_taps` 计数；显示链路侧与 `MiniFramebufferLinkSleep.inc` 联合核查。
- 🔍 `#37` DDR 休眠排查：在 Wi-Fi 在线待机下依次比对 `kern.annibale.ddr_sleep_mode=0`、`1`、`3` 的 `kern.annibale.rpmh_sleep_tcs`、`soc_sleep`、`ddr_stats` 与无 `PMU_ERR` 稳定性。
- 🔍 `#66` 息屏来电唤醒：已核对 `annibale.dts.gz`，`ipcc_mproc`（SPI `229`）与 `ipa@3e00000`（SPI `432`/`655`）不在 `qcom,pdc-ranges` 内，待 SIM 卡在线轮实测息屏 SS3 下基带呼叫唤醒路径。
