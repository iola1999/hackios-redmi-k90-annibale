# P11 mini-CLPC 复刻度根因排查（2026-12-01）

执行级设计与静态复核见[K90 温控、调频与热保护详细设计](../plan/2026-12-20-thermal-clpc-design.md)。

跟进：docs/backlog/platform.md P11。第 1 至 8 节记录 12 月 1 日的 k90-port 静态核查。后续验证见第 9、10 节。逐条出处见 `out/rca-2026-12-01/p11/notes.md`（已确认 13/推测 3/缺口 4）。

## 1. 结论（软件接口已核，运行期频率待验证）

mini-CLPC 只接了频率控制的一半输入（work interval/触摸）：线程组放置维度全缺（`thread_group_recommend`/`preferred_psets_set` 在 xnu/files 零引用核实）、实际频率零回读（PERF_LEVEL_GET 仅开机调一次）、「负载请求/温控上限/下发档位」三口径未分离。

## 2. 现象与已有记录

backlog 原文与逐项排查见 notes P11 节。现有调速器对交互负载响应正常（P22 实测），但放置与回读维度从未实现。

## 3. 根因与证据链（已确认）

`thread_group_recommend`/`preferred_psets_set` 在 `xnu/files` 零命中（git grep 核实）；`PERF_LEVEL_GET` 唯一定义与调用点在 `annibale_cpufreq.c:68/413`，非运行期回读路径。详见 notes。

## 4. 推测

放置收益与回调优先级的推测见 notes，均标注推测。真机判据：P11-R0 纯观测探针轮（PERF_LEVEL_GET 回读+chain_mhz），可与 P12-R0 合并、可搭 P22 轮便车。

## 5. 已排除的原因

调速器本身响应性——P22 的 s1b/s1c 实测已证明频率控制链路工作。

## 6. 修复方向

按原生契约补线程组放置回调与频率回读三口径分离（只描述不实现）。

## 7. 缺口与所需条件

缺口 4 条见 notes；真机量化前需观测探针轮。

## 8. 轮次与产物

本轮纯静态；notes：`out/rca-2026-12-01/p11/notes.md`。复核记录：`thread_group_recommend` 零命中、PERF_LEVEL_GET 位置逐字核对一致。

## 9. 启动读回与运行期请求

`kernel-12377-sdp1-p22r0/r1/r2` 各自的 `run/s001.log` 都记录了同一物理大核 0x10100 的加法链估计值 1017 MHz。同一启动初始化中，SCMI 的 domain 1 也报告 1017 MHz，domain 0 报告 1996 MHz。这是三次启动阶段两种方法对大核档位的一致读数，未覆盖实际交互。

`chain_mhz` 执行一千万条相依加法并用单调时钟计时，读值来自执行该段代码的核。运行期 `perf_go` 成功调用 PERF_LEVEL_SET 后更新缓存索引 `pd->now` 并打印 `tl: cf`。30 秒的驻留统计按该索引累计时长。调速器的 busy 输入来自每核 idle 时间差，并取同域最大值，这组数据没有线程身份。单靠这些日志无法判定固件是否在交互时进一步限频，也无法确定某一前台线程实际运行在哪个核。[调速器源码](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_cpufreq.c)

## 10. 固件档位匹配和只读模式的窗口采样

启动时，驱动用 SCMI 返回的 key 查找固件档位表。旧实现遇到不在表内的 key，会沿用索引 0，报告最低频率，并以该档位开始调速。宿主向 domain 1 返回未知 key 99 时复现了该问题。[修复前断言](../../out/p11-scmi-read.zF76WTdj/before.log)

驱动现在要求应答成功、带有档位字段，且能匹配表内的 key。任何一项不满足时，该域不参与调速。另一域读回正常时仍能独立工作。在只读报告模式 `cpufreq=2` 下，每个 30 秒窗口末各查询一次有档位表且含本机 CPU 的域。报告给出固件 key 和表中对应的 kHz。该采样无法给出窗口内的驻留比例或 CPU 实际时钟。[驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_cpufreq.c)

宿主覆盖未知 key、短应答、固件错误、另一域继续调速，以及报告窗口之间固件自行换档。正常调速模式仍只在启动时读取该档位。已完成 ARM64 内核链接。K90 只读模式的实际对照见第 11 节。[定向回归](../../out/p11-scmi-read.zF76WTdj/after.log) · [整核构建](../../out/p6-p11-host.bobphur2/build-verification.json)

## 11. K90 只读模式的窗末档位与短加法链

以同一日常载荷作基线，仅将 `cpufreq=1` 改为 `cpufreq=2`。四个连续的 30 秒窗口中，域 0 末次查询都是 key 8、1996800 kHz，域 1 都是 key 0、1017600 kHz。测量结束后恢复日常调速模式。

`cpu_test --clock` 在用户进程中执行 524,288 次依赖加法，报告起止逻辑 CPU 和 Mach 运行时间。44 次测量中，42 次的起止 CPU 相同，另 2 次发生迁移。下表按未观察到迁移的读数计算，包含用户态调度、中断和循环开销。

| SCMI 域 | 逻辑 CPU | 有效样本数 | 短链吞吐折算中位数（MHz） |
|---|---:|---:|---:|
| 0 | 2 | 5 | 1996.03 |
| 0 | 3 | 6 | 1995.71 |
| 1 | 0 | 24 | 1016.64 |
| 1 | 1 | 7 | 1016.47 |

四个逻辑 CPU 的中位数与各自域的固件档位接近。CPU 0 的最慢样本为 826.68 MHz。第 2、3 个窗末由相邻内核日志分别定位在 79.810–79.839 秒和 109.636–109.853 秒。读数只覆盖短链运行时段和窗末查询，窗口内各档驻留比例、前台线程频率及实际 GMU 时钟仍待测量。[逐次读数及逻辑 CPU 映射](../../out/p11-window.iR63J35M/timings.json) · [探针源码](../../hackios-xnu-userland/userland/src/tests/cpu_test.c)
