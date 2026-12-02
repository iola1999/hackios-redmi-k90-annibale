# P11 mini-CLPC 复刻度根因排查（2026-12-01）

跟进：docs/backlog/platform.md P11。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/p11/notes.md`（已确认 13/推测 3/缺口 4）。

## 1. 结论（已定因：复刻停在能用的调速器，缺一半输入维度）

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
