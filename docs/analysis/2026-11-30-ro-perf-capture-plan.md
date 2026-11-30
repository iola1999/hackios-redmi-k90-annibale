# 性能采集方案只读分析（G12、G27、G29、G10、G35、P22、ENG-15、ENG-16、M11）

适用版本：iOS 26.6.2（23G90）、iPhone18,3／V57AP；K90 侧以当前 `k90-port` 工作树与 `tools/k90auto` 为准。分析日期：2026-11-30。范围：只读整理现有工具、源码与既有实测，给出可直接执行的真机采集方案。本文未触碰设备，未执行构建或测试；真机轮次由主会话按 AGENTS.md §5 安排。

## 1. 核对

1. 主会话直接读 `tools/k90auto/cycle.py` 49～67 行：`FIXED_ARGS` 与 notes 一致。
2. 主会话直接读 `tools/k90auto/README.md` 119、213～215 行：`ANNIBALE_PASS_TIMES`／`FD_GPU_TRACEPOINT` 经 `JOB_ENV` 注入、`CYCLE_FIXED_ARGS` 整串替换的用法均存在。与 notes 一致。
3. `probe-results.jsonl` 未能在 evidence 浅层独立定位，slm_calc／slm_calc_eyes 两个耗时数字以 notes 引用为准。

复核原文见 `out/ida/ro-2026-11-30/b2-10/review-main.md`。

## 2. 共用采集底座

`cycle.py` 默认固定 `gpu_log=1 metal=1 cpufreq=1 fb_threads=2 touch_lat=1 gpu_coherent=1 autounlock=1`、120 Hz 参数、`touch_poll_us=4000`、Wi-Fi、`GPU_SPEED=14`、`cpus=4 bootcpu=7`、画布 `1206×2622`。单变量替换用 `CYCLE_FIXED_ARGS`／`CYCLE_CPU_ARGS` 整串替换，因为重复键内核取第一个。

判读工具：`summary.py` 输出 fps_mv、帧间隔分布、温度、swap 队列；`hitch.py` 统计手指移动期间硬件 latch 间隔并拆 P／G／C 段；`frame-split.py` 拆 backboardd、GPU、节拍等待、拷屏四段；`prof.py` 解析中断采样；`tdsym.py` 符号化线程样本。

可复用开关：`ANNIBALE_PASS_TIMES=1` 与 `FD_GPU_TRACEPOINT` 经 `JOB_ENV` 写给 `com.apple.backboardd.plist`，日志每 5 秒按 pass 类型输出次数与时长；`ANNIBALE_DAMAGE_PROBE`、tracepoint、`battery_trace`、`kern.annibale_memory`、`kern.annibale.prof` 均已存在。

## 3. G12：性能对照与可选画布

目标：建立 1206×2622、nircache 热命中、G9 两档触摸之后的固定手势基准。保留 1206×2622 基线，不测 828×1792。

执行：通用手势序列跑一轮记 cold，不换载荷直接重启第二轮记 warm，区分 nircache 冷建库与热命中。读数：summary、hitch、frame-split、pass times、damage probe、battery_trace。判据：两轮日志完整、`summary --verify` 无 wrong/extra、无 GPU 停转；warm 相对 cold 的管线创建采样与 Turn 峰值应下降，否则 nircache 已不是主要瓶颈。退化判据：同动作 1 拍占比下降超 5 个百分点、25 ms+ 频率变为基线 2 倍以上，或 Turn 峰值回升到 b5r51 后水平（49～59 ms）的 2 倍以上。

## 4. G27：桌面翻到 App 资源库掉帧

目标：在同一轮内取得首次进入与再次进入 App 资源库的掉拍分布。执行：`lib-in1..4` 首次连续向左翻页、`lib-out` 退出、`lib-reenter` 再次进入，截图确认停在 App 资源库。读数：hitch 分段、pass times 5 秒窗口、prof 采样。判据：首次与再次进入均 95% 以上单拍、无 50 ms+ 间隔为通过；首次掉拍而再次干净按首次编译／缓存问题处理，两次都掉按持续合成成本处理。

## 5. G29：SpringBoard 转场长间隔

目标：验证批 18～23 的 `rwa_cso_create_lock` 解耦、计算管线解耦与纹理／缓冲延迟释放是否消除转场长间隔。既有根因是 prewarm 与 `ir3_get_shader` 持 `rwa_lock`，采样峰值 245～247.6 ms。

执行：用重编后的 `libannibaleair.dylib` 跑通用序列，转场覆盖控制中心、设置冷开、回桌面、App 资源库、多任务 scrub。动作结束后执行 `dump SpringBoard`、`dump backboardd`、`sysctl kern.annibale.prof`。读数：Turn 峰值、`tl: t` 采样中的锁路径、hitch 25 ms+ 归因。判据：重复转场无 50 ms+ 间隔、Turn 峰值维持 49～59 ms 量级或更低、采样中不再有 100 ms 级 `rwa_lock` 等待为通过；GPU 段超一拍而 P 段正常时 G29 不能解释，转回 G10／G12。

## 6. G10：大 attachment 与实际绘制面积

目标：量清整屏 attachment 在 GMEM binning 与 sysmem 路径下的耗时与 Clear/Load 分布。执行：第一轮默认 GMEM/autotune 同时开 pass times 与 damage probe；sysmem 对照必须独立一轮只加 `FD_MESA_DEBUG=sysmem`。判据：GMEM/binning 均值显著低于 sysmem 且 tile load/store 占比仍高时，收窄清屏才有收益；差值小于长帧 P 段或拷贝段时停止在清屏方向投入。

## 7. G35：键盘区域拖动时 backboardd 卡顿

目标：复现「设置搜索页键盘区域拖动，backboardd 每帧 150～500 ms、GPU 约 1 ms」，判定键盘材质捕获、trackpad 文本交互、滑动输入或按键高亮哪条路径占主导。

前置条件：设置搜索页可以纯触摸进入，步骤见[性能采集前置条件](2026-11-30-ro-perf-capture-feasibility.md)第 2 节；开机首开是否落在根列表、键盘的精确几何，需在第一轮截图核对。

建议三臂对照：键盘区域普通划过（zigzag）、长按空格 trackpad 拖动、收起键盘后的普通滚动。采样编排：先 `ps` 找 backboardd pid，写 `prof_pid`，分段开 `prof_on`，每段结束取 `prof` 并清零重采，最后 `dump backboardd`。

判读：hitch 比较三段 1 拍、25 ms+ 与 P/G/C；frame-split 验证是否仍是 P 段 150～500 ms、G 约 1 ms；采样栈落在 QuartzCore backdrop capture/copy 或软件表面路径支持材质捕获，落在文本选择、trackpad、键盘高亮支持交互路径。只有滑动划过出现而 trackpad 不出现，优先按键高亮／滑动输入；trackpad 更明显则优先文本更新诱发重捕获。根因结论必须同时有帧归因和采样栈；`CA_DUMP_BACKDROPS` 开关可用性未确认前不得作为必要判据。

## 8. P22：交互期间的温度限频

目标：固定起始温度下分离 loader 轮询、GPU 档位上限、`cpus=7` 三个变量，核对 tsens 跳变是否已被 `TSENS_STALE_MS=200` 桥接。温控阈值不放宽：70 °C 降频、75 °C 最低档、65 °C 以下回升。

执行：开机前在 loader 停到电池 35 °C 以下。R0 基线默认；R1 只改 `GPU_SPEED=7`；R2 只改 `CYCLE_CPU_ARGS` 为 cpus=7；R3 待 loader 等待开关确认存在后测。每轮开 `battery_trace=1`，开头记录电池温度、SOC、电流，不满足起始温度就停止本轮。

判据：`sensor sets changed` 很少且 `largest step` 低于 5 °C 仍触限时，限频由持续高温驱动；传感器集合频繁变化、最大单步仍接近 16.7 °C 量级时先修读数。R1／R2 只有在起始温度、负载覆盖和电流口径都与 R0 对齐时才能比较。

## 9. ENG-15：多任务下的压缩与换页行为

目标：形成固定多任务负载下的内存占用、压缩与换页、前台响应读数。执行：依次打开设置、Safari、天气、地图、照片、相机各停留 20 秒并回主屏，再多任务 scrub 2 分钟；baseline、负载峰值、恢复后各采一组 `kern.annibale_memory`、`vm_stat`、`ps`、`process PID`。

判据：compressor/holding 持续增长、available 接近阈值且前台 P 段变长，才说明内存压力参与卡顿；compressor 稳定、available 充裕而 P/G 段仍长则排除内存路径。发生前台进程被杀时按失败并优先保留现场。

## 10. ENG-16：cpus=4 与 cpus=7 对照

目标：多进程场景比较核数，不复用被温度污染的旧结论。执行：两轮单变量，只改 `CYCLE_CPU_ARGS`；其余启动参数、载荷、手势、IPA、起始温度完全一致。每轮三段：固定多任务手势；冷开 3 个系统应用计时；后台安装同一 IPA 时前台做手势。

判据：两轮起始温差不超过 2 °C、同温段样本都存在才有效。cpus=7 在后台安装期间前台 25 ms+ 更少且温度／电流代价不升高则偏向 cpus=7；前台收益小于 5 个百分点但 hot ticks、电流或温度明显增加则保持 cpus=4。

## 11. M11：SLM 管线探针耗时

目标：拆分 `slm_calc_eyes` 47705 ms 的总耗时（`slm_calc` 为 3141 ms，出处为 notes 引用的 probe-results.jsonl:5-6）。当前 `metal_reflection_test` 顺序为加载驱动、初始化 device、读 metallib、newLibrary、newFunction、newComputePipelineStateWithReflection、检查反射、释放，没有分阶段计时。

首选方案：先加只读计时输出再采集，最小拆分点为 dlopen/init device、读文件、newLibraryWithData、newFunctionWithName、newComputePipelineStateWithFunction、反射遍历、release。无代码变更的临时方案：同一轮分别运行两个函数各 5 次，冷热命中分开，用 prof 归因大头；此方案不能替代分阶段计时。

判据：`newComputePipelineState` 占绝大多数且 `ir3q job cpu` 接近运行时长则瓶颈是编译；queued 长而 cpu 短则是编译队列调度；库读取或反射遍历占比高分别按 I/O 与元数据路径处理。dispatch 不属于本探针，不能把管线创建耗时外推为 dispatch 耗时。

## 12. 建议轮次编排

一批最多三轮，按单变量排列；每个批次结束后先读完数再决定下一批。

| 批次 | 轮次 | 内容 | 退出判据 |
|---|---|---|---|
| 批 A 第 1 轮 | G12/G27/G29/G10 基线 | 默认参数、通用手势、pass times、damage probe、battery trace | 日志覆盖不完整、GPU 停转、SpringBoard 重启 |
| 批 A 第 2 轮 | G35 专轮 | 键盘三臂对照、backboardd 采样与线程 dump | 无法稳定进入搜索页；P 段不复现 |
| 批 A 第 3 轮 | ENG-15 内存负载 | 多应用遍历、后台安装、scrub，三组内存读数 | available 触阈值或前台进程被杀时先取证 |
| 批 B 第 1 轮 | P22 R0 温度基线 | 固定起始温度、默认参数 | 起始温度不达标或 cpufreq 窗口缺失 |
| 批 B 第 2 轮 | ENG-16 cpus=4 | 同负载多任务、应用启动、后台安装 | 与 R0 起始温差超 2 °C 只作参考 |
| 批 B 第 3 轮 | ENG-16 cpus=7／P22 cpus=7 | 只改 `CYCLE_CPU_ARGS` | 温度提前介入无同温段时判样本不足 |
| 批 C 第 1 轮 | P22 GPU 上限 | 只改 `GPU_SPEED=7` | 与 R0 起始温度或负载不一致 |
| 批 C 第 2 轮 | M11 计时探针 | 补上分阶段计时后各跑 5 次 | 未带分阶段计时只能写临时归因 |
| 批 C 第 3 轮 | 候选：sysmem 对照或 loader 等待 | 二选一，不合并两个变量 | 开关不存在或样本不足 |

cpus=7 本身同时是 ENG-16 的变量和 P22 的一个授权变量，必须保持其余条件完全一致；G10 的 sysmem 对照、loader 等待对照也不能同轮叠加。

## 13. 需主会话确认的缺口

1. `ANNIBALE_PASS_LOG` 的实现不在任何可考历史中，需按 120 Hz 文档的语义重写，见[性能采集前置条件](2026-11-30-ro-perf-capture-feasibility.md)第 4 节。
2. QuartzCore 读取 `CA_DUMP_BACKDROPS`（浮点，剩余帧数）并把 backdrop 表面写成 PNG，见[性能采集前置条件](2026-11-30-ro-perf-capture-feasibility.md)第 3 节；移植系统上能否落盘仍未实测。
3. loader 等待是否已有独立可调开关未确认；M11 分阶段计时需要小量代码改动。
4. `ir3-compile-queue-probe.patch` 已在构建内：`hackios-xnu-userland/tools/mk-mesa.sh` 对 `tools/mesa/*.patch` 全部打补丁，探针无开关，`ir3q job` 行每次编译都输出（主会话核对）。

## 14. 统计与产物

- notes 在 `out/ida/ro-2026-11-30/b2-10/notes.md`（237 行）；主会话复核记录在 `out/ida/ro-2026-11-30/b2-10/review-main.md`。
- 本题未使用 IDA。
