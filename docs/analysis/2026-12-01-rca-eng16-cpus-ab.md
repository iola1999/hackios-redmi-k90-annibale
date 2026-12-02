# ENG-16 多进程场景的 cpus=4 与 cpus=7 对照评估（2026-12-01）

跟进：docs/backlog/engineering.md ENG-16。适用版本：分支 k90-port 当前工作树。完整数据与口径说明 `out/rca-2026-12-01/eng16-analysis.md`。

## 1. 结论（保留默认四核，安装并发未测）

cpus=7 在多进程手势对照里没有前台收益，热读数还略高，维持默认 cpus=4。原设计的后台 IPA 安装臂未执行，完整判据缺一块，但已执行部分的证据方向一致，不改裁决。

## 2. 现象与已有记录

ENG-16 属表征测量项：固定其余参数，分别测量多任务手势、应用启动与后台安装的耗时、长帧和温度，单变量对照后决定核心配置。`eng16r2`（cpus=7）对照 `uni1`/`uni2`（cpus=4 热/冷），其余启动参数一致，uni tour 39 步相同。

## 3. 根因与证据链（已确认）

证据三点：

- 25 ms+ 长帧占比：cpus=7 为 26.8%，cpus=4 热轮 uni1 为 26.1%（+0.7 个百分点），相对冷轮 uni2 少 4.5 个百分点但低于 5 个百分点阈值，且冷热 cache 与 uni2 中断补跑均污染该项。
- 大样本稳定段无一致改善：pg-fast 改善 3.9～4.4 个百分点，pg-slow 反而差 0.7 个百分点，lib-in 与 uni1 完全相同，lib-re 差 1.3～2.3 个百分点。frame-split 的 3+ 拍构成三轮逐项接近，cpus=7 未改变帧时间构成。
- 热成本不更低：cpus=7 前三个 cpufreq 窗口 hot ticks 2237 ms（uni1/uni2 为 1775/2030 ms），峰值 hottest 75.6 °C（两轮 cpus=4 为 74.0/73.6 °C）。

冷开/热开耗时无差异方向：冷开 scene foreground cpus=7 慢 11/44 ms，XPC check-in 快 50/13 ms，绝对差都很小；热开慢 62/130 ms 但样本各一。

从 eng16r1、eng16r2 的 `run/commands.jsonl` 提取 `oem sh`，两轮各 38 条，命令和顺序逐条相同。均未发出设计中的 IPA 安装命令，现有计数无法补回安装与前台手势重叠的性能窗口。

## 4. 推测

同一手势在三轮中的收益随片段变化。冷热缓存与 uni2 补跑也会影响长帧比例，现有数据不足以归因到核心数。

## 5. 已排除的原因

- 小核注册异常：cpu0～6 注册正常，无 sched/idle 异常。
- 启动参数未生效：cmdline 确认 `cpus=7` 生效（`bootcpu=7 small_cores_after=0` 三轮一致）。

## 6. 修复方向

维持内核默认 cpus=4，不切换。已测手势场景沿用现有配置。长帧治理归 G29 管线主案。

## 7. 缺口与所需条件

待办指定的后台 IPA 安装与前台手势并发场景未执行。本轮可据已测负载保留默认 cpus=4。若要评价并发安装，需在相同缓存状态和温度条件下对照两种配置。

## 8. 轮次与产物

- `kernel-12377-sdp1-eng16r2`（cpus=7，`CYCLE_CPU_ARGS` 注入确认生效）：hitch/frame-split/summary 产物在 `out/rca-2026-12-01/`（hitch-eng16r2.txt、fsplit-eng16r2.txt、summary-eng16r2.txt、eng16-metrics.json）。
- 对照轮 `kernel-12377-sdp1-uni1`（热）、`kernel-12377-sdp1-uni2`（冷）。
- eng16r1 的实机 cmdline 按顺序出现 `cpus=4 cpus=7`（两项之间另有参数）。该轮与 eng16r2 的 `run/s010.log` 均登记 CPU 0～6，uni1 同名快照仅登记 CPU 0～3。XNU 12377 的 `pexpert/gen/bootargs.c` 解析数值项后会继续扫描，同名后项可覆盖前值。CPU 注册行不能计量各核实际负载，eng16r1 不适合作四核样本。
- 完整分析 `out/rca-2026-12-01/eng16-analysis.md`。
