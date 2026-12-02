# P23 待机功耗与原厂 Android 差距根因排查（2026-12-01）

跟进：docs/backlog/platform.md P23。日期：2026-12-01。适用版本：iOS 26.6.2（23G90）、XNU 12377、分支 k90-port 当前工作树。分析范围：静态源码与既有真机记录复核。详细出处见 `out/rca-2026-12-01/p19/notes.md` P23 节。

## 1. 结论（部分定因）

p23r0 的 51 分钟窗口中电池温度为 31～32°C。此前 Android 样本为 29.7°C，环境及负载未在同一窗口对齐。cpu0 的 CL5 累计进入 39 次、拒绝 1 次，cpu1 累计进入 14 次。三个计数均未在窗口内增加。中断频繁可能缩短簇的连续空闲区间，现有总计数无法给出每次决定不进入 CL5 的原因。

## 2. 现象与已有记录

- `b5r44` 联合省电验收中，静置超过 15 秒 domain0 由 61.6 降至 41.8°C，电池 32.25°C。
- Android 基线最热 31.0～33.3°C、电池 29.7°C，性能核 95% 在 556 MHz，核断电驻留 66～99%，中断约 1025 次/秒，GPU 222 MHz 且占用 0%。
- 当前静止桌面每秒约 10 帧（时钟秒针），四核每秒约 3000 次中断，来源包括触摸 4 ms 轮询、Wi-Fi、ADSP、蓝牙与电量计常驻轮询。
- `psci_idle`、`psci_cl5`、`adreno8_ifpc` 三项省电能力均为可选 boot-arg，cycle.py FIXED_ARGS 不含任何一项。

## 3. 根因与证据链（已确认）

R0 长静置实测（`kernel-12377-sdp1-sdp1-p23r0`，psci_idle=1 psci_cl5=1 adreno8_ifpc=1，采样分析 `out/rca-2026-12-01/p23r0-samples.txt` 与 `p23r0-analyze.py` 输出）：

- 电池轨迹：03:20 起充满停充（current 455→0 mA），温度 32→31°C 缓降，电压 4446～4451 mV 稳定。
- 中断率：cpu0 irq 1077/s、cpu1 1003/s、cpu2 468/s、cpu3 274/s，合计 2822/s；timer 占大头（cpu0 751/s、cpu1 699/s、cpu2 230/s、cpu3 149/s）。
- c4 进入频繁（cpu0 约 36k 次/分，平均驻留约 1.6 ms）但 CL5 窗口内零新增（cpu0 累计 cl5 39/cl5_denied 1、cpu1 累计 cl5 14，均为开机早期计入），cl5_err=0。
- 唤醒源静态盘点（`out/rca-2026-12-01/p23w/notes.md`）：内核可枚举轮询源合计约 800 Hz（静默）～1600 Hz（流量活跃），占实测 45～90%；最大三项为 Wi-Fi 数据环 1/5 ms 轮询（200～1000 Hz，MSI 已通可改中断等待）、120 Hz vsync 常开计时器、触摸 125 Hz 空闲轮询。重要修正：`touch_poll_us=4000` 在两档调度（2000/8000 µs）下是死参数，实际空闲轮询为 125 Hz；cycle.py 注释的 250 Hz 与实测不符。
- 方法论 caveat：USB 连接伴随充电（03:20 前 current 455 mA 为充电电流非负载），电池电流不可读作系统功耗；rsh 采样本身每样本约 5 次往返唤醒设备；与 Android 基线同方法论（同为 USB 连接下测量）比较有效。

静态证据链（第一遍）：

- `psci_idle=1` 的 C4 retention idle `0x00000004` 已接入 cpu_idle，并按驻留门槛 560/686 µs 决定 CPU_SUSPEND 或 WFI（`41-cpu.c.patch:33-34`、`psci_smp.c:242-351`）。
- `psci_cl5=1` 的 OSI 模式已打通 SET_SUSPEND_MODE，实测 feat=0、ret=0；cluster1 双核协调 CL5 `0x01000054`，门槛 9144 µs。
- `b5r70` 实测 c4 计数数十万、c4_err=0、cl5_denied=0，电池 33°C，触控唤醒正常。
- `adreno8_ifpc=1` 的 IFPC 帧间 GX collapse 已在 `b5r44` 生效。
- 三项能力均属于可选配置，因此默认启动没有这些省电效果。
- EVNTEN+WFE 已随 v0.2.5/cae66523 刷入 boot_a，但长静置能耗对比从未测。
- 剩余差距项包括引导遗留时钟、电源轨、总线票无人降，基带功耗未核对，UFS 自动休眠与 PCIe 链路省电未核对。
- CL5 协调只覆盖 cluster1（phys_id&0x10000）；cluster0 六核簇是 XNU 主用核所在，无簇级断电协调。

## 4. 推测

- `psci_cl5` 默认化的技术障碍不大，但样本只有一轮，需更多回归数据。
- cluster0 无 CL5 是结构性缺口，差距大头可能在这里。
- GPU 与 Android 的差距主要在 IFPC 默认化与帧间空闲降档。

## 5. 已排除的原因

- Wi-Fi 扫描循环与待机抬频这两个大软件热源：已修复。
- C4 retention 完全不可用：已排除，`b5r70` 有大量 c4 计数且 c4_err=0。
- IFPC 完全未实现：已排除，`adreno8_ifpc=1` 在帧间 GX collapse 已有实测。

## 6. 修复方向

先用多轮长静置与交互回归评估三项省电能力是否默认化；随后补 cluster0 簇级断电协调，清理引导遗留时钟、电源轨与总线票，并收口 GPU 断电、触摸与各常驻轮询中断。基带、UFS 与 PCIe 低功耗应按各自硬件契约逐项核对，不能用压低温度读数或牺牲唤醒正确性的方式制造省电表象。

## 7. 缺口与所需条件

- 三项省电默认化评估数据不足，需要多轮长静置与交互回归。
- EVNTEN+WFE 长静置对比未测。
- 引导遗留时钟读数缺失，需要 Android debugfs 对照。
- 基带、UFS、PCIe 低功耗未核对；基带功耗还依赖 P13 进度。
- cluster0 簇断电可行性未确认。
- `psci_cl5` 是否合入默认参数需等数据出来后由用户拍板。

## 8. 轮次与产物

R0 使用 `psci_idle=1 psci_cl5=1 adreno8_ifpc=1` 长静置 30～60 分钟并以 `--hold` 留机，每 5 分钟读电池温度、电流、档位占比、c4/cl5 计数，回答「全开还差多少」。R1 用同参加交互混排，验证 cl5_denied 不爆、唤醒无回归，回答「可否默认化」。Android debugfs 需切 B 槽，成本高可后排。产物为 `out/rca-2026-12-01/p19/notes.md` P23 节与本文档。复核记录：cycle.py FIXED_ARGS 段对 `psci_idle`、`psci_cl5`、`adreno8_ifpc` 零命中核对一致，默认配置无省电参数成立。
