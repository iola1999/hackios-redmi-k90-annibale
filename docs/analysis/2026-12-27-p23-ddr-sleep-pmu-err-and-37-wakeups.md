# P23 DDR 低功耗复位取证与 `#37` 息屏待机唤醒排查

本文记录 2026-12-27 对两项电源与待机问题的离线分析与内核改动：P23（[息屏待机功耗与芯片级睡眠 §10.14](2026-12-23-soc-sleep-standby.md#1014-内存进入低功耗超时引起的复位)）开启内存低功耗后触发的 AOP 复位，以及 GitHub `#37` 息屏待机期间的后台与内核定时唤醒源。所有结论均来自 SM8750 AOP 固件反汇编、本地转储解码、设备树与 23G90 共享缓存反汇编；真机复测安排在下一轮 Wave 3/4 镜像刷机后执行。

## 1. 结论摘要

- **P23 DDR 低功耗复位（`PMU_ERR` / `TO_INT 0x14c`）**：`aop_map.elf` 反汇编确认 `0x08400000` 为 SM8750 的 11 单元 `mi_pmu`（NoC Q-Channel 静默控制器）。Wi-Fi 链路开启后，非致命 `PMU_ERR` 持续累积，且每次致命超时的 `md_DATARAM` 均固定落在 3 个单元（`u0` bit 4 / bit 22、`u7` 故障源 `0x8c` bit 0、`u8` bit 17）。先前排除项中的 `diag_pcie` 轮实际死于 `HIST3` 期间的看门狗总线挂死（`ddr=0`），与 `TO_INT 0x14c` 属于不同故障，未排除 WCN7850 在 `HIST5` 期间退出 L1.2 发起内存访问的竞争窗口。
- **P23 安全默认值与单变量二分开关**：内核默认 `kern.annibale.ddr_sleep_mode=0`（`MC0`/`SH0` 保持工作，整片休眠稳定无复位）维持不变。本次修正 `ANNIBALE_DDR_SLEEP_PHY_LDO` 的 VRM 写入顺序以对齐原厂（先 `MODE +8` 后 `ENABLE +4`），并新增两个显式单变量开关位 `ANNIBALE_DDR_SLEEP_KEEP_SN4`（位 2）与 `ANNIBALE_DDR_SLEEP_CLKREF_GATE`（位 3），用于在真机隔离 `SN4` 撤票与 `TCSR_PCIE_0_CLKREF_EN` 门控。
- **`#37` 23G90 `dasd` selector `0x8e` 与 `SpringBoard` `0x87`**：共享缓存反汇编确认 `dasd` 通过 `_AKSIdentityGetSessionTimeWindows` 调用 `_aks_get_internal_state(-3)`（selector `0x8e`）解码 13 个 DER 键，提取 `lt` 与 `cxw` 两个会话时间窗口。长测日志确认 `0x8e` 仅在开机阶段触发 2 次、`0x87` 触发 1 次，不存在息屏轮询风暴。
- **`#37` 内核零工作息屏定时唤醒**：确认并消除了两处息屏期间持续空转的内核定时唤醒：ADSP FastRPC 服务线程在稳态下未对齐节拍的每秒唤醒（`annibale_adsp_fastrpc.inc`，约 3,600 次/小时）与 UFS 看门狗线程在零在途请求时的每秒唤醒（`annibale_ufshc_intr.inc` / `annibale_ufshc_rw.inc`，约 3,600 次/小时），均改为带内存序保障的事件驱动休眠。`annibale_mic.c` 的空闲唤醒改写留待音频批次合入后再跟进。

## 2. P23 AOP `mi_pmu` 硬件机制与 12 份转储复核

### 2.1 `aop_map.elf` 中的 `mi_pmu` 结构与超时链

对 SM8750 AOP RISC-V 固件 `aop_map.elf` 的静态反汇编确认了 `PMU_ERR` 与 `TO_INT 0x14c` 的精确硬件路径：

- **控制基址与 11 单元拓扑**：`mi_pmu` 物理基址为 `0x08400000`（AOP 映射 `0x68400000`），运行时表位于 `0x084029f0`，包含 11 个步长 `0x70` 的单元描述符（`0x08402a18` 起），与设备树 `annibale.dts.gz` 中 11 个 `interconnect@` NoC 节点一一对应。其中 `u0`（`0x68400400`，根单元 `gem_noc`）依赖其余 10 个单元（位掩码 `0x7fe`）；`u1` 依赖 `[0, 2, 3]`；`u7`（`0x68402000`）依赖 `[0, 8, 9]`（`0x301`），`u8`/`u9` 依赖 `[0, 7]`（`0x81`）；`u4`/`u5`/`u6`/`u10` 仅依赖 `u0`。
- **超时门限与序列器握手**：全局超时寄存器 `0x68400028` 初始化为 `0x3a98`（15,000 个周期，100 MHz 下约 150 微秒）。每次 DDR 低功耗入口（`HIST5`）由 `ddraux` 序列器置位输出 `0x24` 请求 `mi_pmu` 静默 NoC 端口，随后在 PC `0x14A` 等待输入 `0x27` 置 1。若下游端口拒绝应答，`mi_pmu` 触发 IRQ 11（`PMU_ERR`，计数位于 `MSGRAM7 + 0x3e4`）；约 5 毫秒后 `ddraux` 触发 `TO_INT 0x14c`、`MAINSEQ 054c02f8`、`PATHSEQ 00540000` 与 `AOPABORT`。
- **ARC 表中的 `ldog3` 依赖**：AOP 的 `arc` 初始化表（`0x81c040dc`、`0x81c0410c`、`0x81c0435c`、`0x81c0438c`）在 4 处记录了 `ldog3`（PCIe0 PHY 1.2 V LDO）与 `ldoi3` 到 ARC 序列块 `0x007fb7c5..0x007fb7d1` 的直接绑定（唤醒态写 `7` HPM，低功耗态写 `4` LPM），表明 AOP 期望 PCIe0 PHY LDO 在系统休眠期间退出 HPM。

### 2.2 12 份崩溃转储的横向解码结果

对本地归档的 12 份 `rawdump` 转储（去重后 7 份独立崩溃现场）进行统一解析，核心读数如下（原始文件保留在 Git 忽略目录）：

| 转储编号 | `aosd` 次数与时长 | `ddr` 次数与时长 | `PMU_ERR` 总次数 | 终止原因 | `md_DATARAM` 活跃异常单元 |
| --- | --- | --- | ---: | --- | --- |
| `rawd` | 22,913 / 1178 s | 23,006 / 1206 s | 671 | `TO_INT 0x14c` | `u0` `0x10`、`u7` `0x1`、`u8` `0x20000` |
| `rawd2` | 9,353 / 79 s | 9,423 / 90 s | 58 | `TO_INT 0x14c` | `u0` 请求 `0x0fff0000` 仅 bit 22 (`0x00400000`) 未应答；`u7` `reg+0x2c=0x8c`；`u8` `0x20000` |
| `rawd3` | 0 / 0 s (`cxsd=0`) | 53,999 / 25.7 s | 37 | `TO_INT 0x14c` | `u0` `0x10`、`u7` `0x1`、`u8` `0x20000` |
| `rawd9` | 11,235 / 2.2 s | 12,509 / 17 s | 37 | `TO_INT 0x14c` | 无 `md_DATARAM` |
| `rawda` | 0 / 0 s | 401 / 0.085 s | 5 | `TO_INT 0x14c` | 无 `md_DATARAM` |
| `rawd6` | 93 | 123 | 4 | `WDOGBITE` | 无 `TO_INT` |
| `rawd8` (`diag_pcie`) | 0 / 0 s | 0 / 0 s | 4 | `WDOGBITE` (`HIST3`) | `u1` `0x8c`、`u0` `0x02470010`（含 bit 4 与 bit 22） |

解码结果确立了三项关键判断：

1. **非致命 `PMU_ERR` 长期伴随发生**：在 `rawd`/`rawd2`/`rawd3`/`rawd9` 中，`PMU_ERR` 在崩溃前已分别发生 668、56、34、34 次并在 5 毫秒超时前自行恢复；致命一次总是以 `HIST5` 后 `+45..100 us`、`+153.9 us`、`+301.6 us` 三次中断升级至 `5.02 ms` `TO_INT 0x14c`。这说明触发条件为高频瞬态竞争，超时发生时恰好锁死在 5 毫秒门限之外。
2. **故障固定收敛到 `u0` bit 4/22、`u7` bit 0、`u8` bit 17**：三份带 `md_DATARAM` 的 Wi-Fi `TO_INT` 现场中，其余 8 个 `mi_pmu` 单元状态寄存器均为 0。`rawd2` 在首次 `PMU_ERR` 时截获了完整握手：`u0` 向 12 个端口发出静默请求（`0x0fff0000`），11 个端口完成应答（`0x0fbf0000`），唯一拒绝应答的是 bit 22（`0x00400000`），而 `u7` 寄存器 `+0x2c` 置位 `0x8c` 标明故障源。`rawd8` 仅操作 PCIe 时钟也同时点亮了 `u0` bit 4 与 bit 22，证实该端口路径直接关联 PCIe 链路与 `pcie_anoc`。
3. **重新审视 `diag_pcie` 与 `wip-unit.patch` 试验**：`rawd8` 的 `ddr=0` 且在 `HIST3` 调频时发生 `WDOGBITE`，源于未静默链路便直接切断 `pcie_0_*`/`aggre_noc_pcie`/`ddrss_pcie_sf_qtb` 分支时钟导致总线挂死，与 `HIST5` `TO_INT 0x14c` 属于不同失效。此前 21 秒即复位的 `wip-unit.patch` 也存在三处实现偏差：在 `mhi_pcie_link_may_sleep()` 中重设 `PARF_LINK_TIMER` 为 200 微秒导致状态机延迟撤票、`annibale_pcie_unit_rest(false)` 未检查状态机迁移状态即强制写通道唤醒、以及 `LEVEL_LINK_RESTS=1` 与 APPS SLEEP TCS 独立撤除 `SN4` 相互冲突。

## 3. P23 与原厂差异及本次内核二分开关

结合设备树 `qcom,pcie-sm-seq` 25 条指令反汇编与原厂睡眠投票记录（[2026-12-23 分析 §3.3](2026-12-23-soc-sleep-standby.md#33-睡眠投票)），整理出三项未在单变量下验证的硬件差异：

1. **APPS SLEEP TCS 撤除 `SN4` 与保持 PCIe/QTB 时钟并存**：`annibale_rpmh_sleep.inc` 在 APPS SLEEP TCS 中把 `SN4`（`pcie_anoc`）降为 `BCM_GONE`（`0x40000000`），而原厂 APPS SLEEP TCS 不操作 `SN4`（由 `pcie_crm_hw_0` 随状态机管理），同时本移植保持 `gcc_aggre_noc_pcie_axi_clk`、`gcc_ddrss_pcie_sf_qtb_clk` 与 `gcc_cnoc_pcie_sf_axi_clk` 常开。
2. **`ldof1`/`ldog3` 睡眠投票顺序与参考时钟**：原厂 APPS SLEEP/WAKE TCS 对 `ldof1` 与 `ldog3` 均先写 `MODE`（`+8`：`4 -> 7`）再写 `ENABLE`（`+4`：`0 -> 1`）。既有 `ANNIBALE_DDR_SLEEP_PHY_LDO` 先写了 `ENABLE` 后写 `MODE`。此外，在 L1.2 芯片睡眠期间单独门控 `TCSR_PCIE_0_CLKREF_EN`（`0x0f204008` bit 0）而不切断 AXI/NoC 分支时钟尚未验证。
3. **`CESTA_CLKREQ_SEL=0` 的 L1.2 退出竞争**：当前 `mhi_pcie_power.c` 关闭了 `CESTA_CLKREQ_SEL`，在 `mhi_pcie_link_may_sleep()` 读完 `GPIO103 == 1` 到 `ddraux` 执行 `HIST5` 之间，WCN7850 仍可拉低 `CLKREQ#` 立即退出 L1.2 并发起 DMA/MSI。原厂通过 `pcie_sm` 在 L1.2 定时器到期后置位 `out 2` 屏蔽 `CLKREQ#` 直到 `pcie_crm` 完成内存与总线投票恢复。

本次内核改动保持默认 `kern.annibale.ddr_sleep_mode=0` 完全不变，新增并修正以下只在使用者显式设置时生效的接口：

| 开关位 (`kern.annibale.ddr_sleep_mode`) | 宏名 | 作用 | 实现位置 |
| --- | --- | --- | --- |
| `0`（默认） | `0` | 安全基线：`MC0`/`SH0` 保持最低工作档，`SN4` 撤票，`clkref` 常开 | `annibale_rpmh_sleep.inc` |
| `1 << 0` (`1`) | `ANNIBALE_DDR_SLEEP_MC_SH_DROP` | 恢复原厂 `MC0=BCM_GONE`、`SH0=0` 且 `SH0` WAKE 不等待应答 | `annibale_rpmh_sleep.inc` |
| `1 << 1` (`2`) | `ANNIBALE_DDR_SLEEP_PHY_LDO` | 按原厂顺序写入 `ldof1`/`ldog3`（先 `MODE +8` 后 `ENABLE +4`） | `annibale_rpmh_sleep.inc` |
| `1 << 2` (`4`) | `ANNIBALE_DDR_SLEEP_KEEP_SN4` | SLEEP TCS 保持 `SN4` 为活跃投票（默认 `0x60004001`） | `annibale_rpmh_sleep.inc` |
| `1 << 3` (`8`) | `ANNIBALE_DDR_SLEEP_CLKREF_GATE` | 在 `mhi_pcie_link_may_sleep()` 确认 `CLKREQ#` 为高后关断 `TCSR_PCIE_0_CLKREF_EN` 并二次复核 `CLKREQ#`，唤醒与退回时恢复并等待 10 us | `mhi_pcie_power.c`、`mhi_pcie_sleep.inc` |

下一轮真机单变量压测矩阵（每档仅变一个位，目标为连续超过 10 万次 DDR 低功耗且零 `TO_INT`）：`mode=1`（基线复现）-> `mode=5`（单测保持 `SN4`）-> `mode=3`（单测原厂序 `ldof1`/`ldog3`）-> `mode=9`（单测 `CLKREF_GATE`）-> `mode=11` / `15`（组合验证）。若均仍复现 `PMU_ERR`，再实施修复上述 3 处缺陷后的完整 `CESTA_CLKREQ_SEL=1` + `pcie_crm` 状态机路径。

## 4. `#37` 息屏待机唤醒源审计与修复

### 4.1 23G90 `dasd` selector `0x8e` 与 `SpringBoard` `0x87` 反汇编结论

多轮待机日志（`reuse-idle1224k1`、`reuse-idle1224l1`、`reuse-ef14`、`reuse-pwr2`）均记录了两行 `MiniAppleKeyStore` 未实现日志。对 23G90 共享缓存与 `/usr/libexec/dasd` 导入表的反汇编确认如下：

- **`dasd` selector `0x8e`**：`dasd` 导入 `_AKSIdentityGetSessionTimeWindows`（`AppleKeyStore` `0x1e4af5504`），该函数尾调用 `0x1e4af544c(handle=-3, ...)` 并调用 `_aks_get_internal_state`（`0x1e4b397e8`），经 `IOConnectCallMethod` 发送 selector `0x8e`（输入 1 个标量 `handle`，输出 4096 字节结构缓冲）。随后 `0x1e4ae35b8` 解析 DER 字典中的 13 个键（`ss`、`sls`、`sb`、`sfa`、`sgs`、`sas`、`sgpe`、`srcd`、`sms`、`bh`、`uuuid`、`lt`、`cxw`），并将 `lt`（锁屏时刻）与 `cxw`（Class C 窗口）写入调用方输出指针（栈偏移 `+0x44` 与 `+0x4c`）。
- **`SpringBoard` selector `0x87`**：在 `reuse-idle1224k1`/`l1` 与 `reuse-ef14`/`pwr2` 中仅于开机后调用 1 次，`0x8e` 仅在开机后调用 2 次，两者均未在息屏待机期间循环重试，对夜间功耗无直接贡献。上述 `0x8e` 的 DER 契约可交由 `MiniAppleKeyStore` 维护方按需补齐。

### 4.2 已修复的内核息屏定时唤醒

逐项核对 `bsd/dev/` 中全部内核线程等待循环（`assert_wait_timeout`、`assert_wait_deadline`、`annibale_rest`、`lck_mtx_sleep_deadline`）后，分两批消除了息屏稳态下的空转与未对齐定时唤醒：

1. **ADSP FastRPC 服务线程（`annibale_adsp_fastrpc.inc`）**：原 `adsp_fastrpc_thread_main()` 在稳态（`adsp_fastrpc_timed() == false`，即 `root` 与 `sns` 均阻塞在 `FASTRPC_STAGE_WAIT_LISTENER_NEXT2` 或 `FASTRPC_STAGE_FAILED`）仍调用未对齐节拍的 `assert_wait_timeout(..., 1000 ms)`，每小时产生约 3,600 次空转唤醒。
   - **修复方案**：新增单调原子代号 `adsp_fastrpc_kick_gen`（在 `adsp_fastrpc_kick()` 递增，覆盖收包、通道就绪、远端 intent、sensors PD 上线与 SSR 复位），持锁计算 `timed`，`timed == true` 保持 10 ms 重试，`timed == false` 改用无超时 `assert_wait()` 事件驱动休眠，并在 `thread_block()` 前复核 `kick_gen` 与收包环。
2. **UFS 原生看门狗线程（`annibale_ufshc.c`、`annibale_ufshc_intr.inc`、`annibale_ufshc_rw.inc`）**：原 `hc_watchdog()` 即使 `hc_active_slots == 0` 也按 1 秒息屏节拍持续唤醒（约 3,600 次/小时）。本次加入一拍空闲滞回：连续空闲后置位 `hc_watchdog_parked` 并执行 `seq_cst` 栅栏再进入无超时 `assert_wait()`；活跃 I/O 期间 `hc_watchdog_parked == 0`，提交路径不额外触发 `thread_wakeup()`；仅在空闲停泊后的下一次异步提交时经 `os_atomic_cmpxchg(1 -> 0)` 唤醒一次。同时在 `hc_off()` 与 `ufshc_intr_quiesce()` 补齐 `&hc_watchdog_event` 唤醒，确保停机退出不阻塞。
3. **W13 无线与 MHI 息屏节拍对齐（`#54`）**：`annibale_lx.c` 的 `lx_os_irq_sleep()` 在息屏且等待不低于 1 秒时改用 `annibale_rest_deadline()`，将 1 秒 LPI 监控并入整秒节拍；`mhi_pcie_fw.c` 保留活跃期 200 次 × 10 ms 快速探测以承接约 100 ms 的 `M0->M1->M2` 转换，同时将息屏静默周期 `IPCR_OFF_MS` 由 500 ms 调至 1000 ms；`annibale_net.c` 的 `net_thread` 60 秒等待改用 `annibale_rest_deadline(60000, 60000)`。三处改动合计在静默息屏期间减少约 7,200 次/小时未对齐唤醒，详见 [Wi-Fi 稳定性排查 §18.7](2026-12-01-rca-p3-wifi-stability.md#187-排队关联取消扫描中途硬件中止与息屏唤醒收敛w1340-7--54)。
4. **其余线程核查**：`annibale_mic.c:820` 已在 Wave 5 Track I6 改造为空闲低唤醒；`annibale_sensors.c:883` 在息屏时轮询面板与接近开关状态，已对齐 1 秒节拍；`annibale_bt_sleep.inc` 在 `ibs_resting == true` 时返回 `next = 0`，息屏无周期定时唤醒。

## 5. 验证结果与后续项

- ✅ **主机测试（ASan + UBSan）**：扩展 `test-annibale-chip-sleep.py`（覆盖 `KEEP_SN4`、`CLKREF_GATE` 与原厂 `MODE -> ENABLE` 顺序）和 `test-mhi-card-sleep.py`（覆盖 `CLKREF_GATE` 门控、门控后 `CLKREQ#` 跌落回滚与 `sleep_end()` 恢复）。
- ✅ **空闲唤醒专项测试**：新增 `test-annibale-idle-wakeups.py`（提取并验证生产 `hc_watchdog`/`hc_ring_for_link_state`/`ufshc_intr_quiesce` 与 `adsp_fastrpc_thread_main`/`adsp_fastrpc_timed` 的零周期停泊、竞态拦截与停机退出），并复跑 `test-adsp-fastrpc-probe.py`、`test-annibale-rest-hud.py`、`test-ufshc-async-errors.py` 与 `test-annibale-ufshc-power.py`。
- ✅ **真实 XNU 12377 `arm64` 语法检查**：对修改涉及的全部内核编译单元（`annibale_rpmh.c`、`annibale_ddr.c`、`mhi_pcie_power.c`、`mhi_pcie_fw.c`、`annibale_adsp.c`、`annibale_ufshc.c`）执行 `clang -fsyntax-only` 验证。
- ✅ **W13 `#54` 息屏唤醒对齐测试**：更新 `test-annibale-wifi-lpi.py`（断言 `lx_os_irq_sleep` 息屏对齐 `annibale_rest_deadline`）与 `test-annibale-wifi-tx-align.py`（断言 `IPCR_OFF_MS == 1000` 与 `net_thread` 60 秒对齐），连同无线、MHI、休眠与蓝牙共 31 项宿主测试全部通过，涉及的 4 个 XNU 12377 `arm64` 编译单元与 `lx_80211.c` 语法检查均为 `rc=0`。
- 🔍 **真机验证（待 Wave 3/4 镜像刷机后由设备轮次执行）**：
  1. 确认默认 `kern.annibale.ddr_sleep_mode=0` 下日常待机与休眠计数无回归，观察 `annibale-fastrpc` 与 UFS 看门狗息屏唤醒次数降至 0。
  2. 按第 3 节矩阵依次执行 `ddr_sleep_mode=1 / 5 / 3 / 9 / 11 / 15` 单变量压测，读取 `kern.annibale.rpmh_sleep_tcs` 与 `kern.annibale.wifi_card`（`clkref_gates`）确认行为，并统计 `PMU_ERR` 与 `TO_INT 0x14c` 是否消失。
