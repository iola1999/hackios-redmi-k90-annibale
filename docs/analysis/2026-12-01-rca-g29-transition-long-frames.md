# G29 SpringBoard 转场长间隔根因排查（2026-12-01）

适用版本：分支 k90-port 当前工作树（批 18+23 锁解耦与 nircache 均在载荷内）。详细出处见 `out/rca-2026-12-01/g29/notes.md`。

## 1. 结论（已定因：uni4 统一轮完成 xfm×fence 同轮对齐，残余长帧双机制分解落地）

编译锁根因链已定案并有对策落地（批 17/18/23），s2j 载荷经 sha256 比对坐实含全部解耦；但残余转场长帧在解耦生效下仍然存在。fence2 逐帧对齐二遍分析（fence-align）完成残余长帧因果归因：fence2 的 1,000 个跨至少两拍窗口中，按时间线规则归入拷贝、待提交和 GPU 三类的窗口数约占 65%、24%、11%；GPU 完成→ready 真实延迟 p50 200～300 µs，旧「tail 11.8 ms 完成路径占 59%」归因作废。生产黑洞集中在反向快翻（105 pt 跳变手势类型）/资源库重进/mt-scrub，本题记录的 172～201 ms 无内容段全部为黑洞表型。

uni4 统一轮（`xfm_log=1 gpu_tl=1 touch_lat=1` 三参同开首轮）完成 xfm 滞后与 fence 耗时同轮对齐，xfm 滞后尖峰的直接来源是生产黑洞：黑洞窗含 ≥30pt 尖峰 41%（7/17），拷贝窗 8%（6/72），尖峰样本黑洞窗富集 8 倍，拷贝窗与基线持平。拷贝路径的用户可见贡献在交付层：copy 交付帧面板可见步长 p50 11pt/p90 47pt/max 119pt，12 例 ≥40pt 跳变中 8 例属 copy，机制是 40fps 交付节拍的时间欠采样把快速运动期每帧可见步长放大约 3 倍，xfm 探针对这一层失明。

fence-align 的「拷贝逐拍累积」推断被本轮否定，修正后的形态二分：拷贝=交付层时间欠采样，黑洞=生产冻结（36% 交付帧零运动）+恢复跳变（单间隔 90～94pt）。xcc2 段内连续四个约 100ms 黑洞窗（合计约 400ms，控制中心关闭）与本题 172～201ms 无内容段同类互证，全部为生产黑洞表型。启动死区 61～121ms（xlibo 出库 328ms），黑洞窗 tl:t 栈命中 QuartzCore memmove、IconServices mmap、dyld，归因分支的 CPU 合成方向按预设判据坐实。长帧归因跨轮复现：uni4 copy 67%/blackout 30%/gpu 3%。编译锁是否仍是贡献者 uni4 未分离，仍待判决。

## 2. 现象与已有记录

残余转场长帧（s2j 轮，解耦生效下）：

- seq37 上滑回桌面 1.44 s 无新内容（swap id 只 +1 而面板空刷 174 次）。
- 控制中心下拉开端 99～123 ms 死区、关闭前后 172～201 ms 无内容段。
- 采样热点：SpringBoard 主线程 `_vImageConvolve_Planar8`/`_CABackingStoreCollect`/`_compression_encode_buffer`、内核 `gpuWait`/`waitTimedFence`/workq 锁/pmap refmod、驱动侧 `__mesa_hash_table_next_entry`。

前置条件与收益已有记录：

- nircache：批 16 实现持久化磁盘缓存（`/private/var/db/annibale-nircache`，tag v3），b5r51 跨重启复用验收；实机收益已量化（Turn 峰值 712/417 ms→59/49 ms，fps_mv 81.2→90.8）。
- G9 两档触摸：`GOODIX_ACTIVE_POLL_US 2000`/`GOODIX_IDLE_POLL_US 8000`（`annibale_goodix.c:494-495`）b5r50 实机锁定 1999..2002 us。注意：cycle.py 固定参数 `touch_poll_us=4000` 在两档时代两个 clamp 分支都不触发，已是空操作，其注释已过时。

## 3. 根因与证据链（已确认）

原始根因链已定案并有对策落地：

- 编译锁链：prewarm 与 `ir3_get_shader` 持 `rwa_lock` 的编译锁，采样峰值 245～247.6 ms。
- 对策：nircache 热命中消灭编译采样（批 17）、渲染管线锁拆分+纹理延迟释放（批 18）、计算管线三段拆解+prewarm 让出（批 23）。
- 经 sha256 逐一比对坐实：s2j 载荷已包含批 18+23 全部解耦（air/驱动库与现构建逐字节一致）。

fence2 配对测量轮 `kernel-12377-sdp1-sdp1-fence2`（gpu_tl=1，8326 对 100% 配对）给出 GPU 侧定量答案（按提交统计，非每帧）：

- backboardd 每次提交执行中位 1.59 ms，尾部偶尔膨胀至 p99 6.8 ms/max 28.6 ms。
- MercuryPosterExtension 壁纸提交均值 7 ms 但仅限 tour 前 20 s。

逐帧对齐二遍分析（fence-align，3878 窗全量；产物 out/rca-2026-12-01/fence-align.json，报告 fence-align-report.md）推翻一遍 frame-align 的 tail 归因：

- 长帧判据改用 latch slots≥2（面板至少一个刷新周期重复旧内容），样本 1000 窗。窗口时间归属：GPU 执行 p50 28%、排队≈0（p50 2 µs）、非 GPU 剩余 72%；按窗分类非 GPU 主导 89.8%、GPU 主导 10.2%、排队主导 0。
- fence2 按混合判据给 1,000 个跨至少两拍的窗口分类，约 65% 归入拷贝、24% 归入待提交、11% 归入 GPU。比例按窗口数计算，单个长窗可包含多个阶段。
- 拷贝是结构性成本：fb CPU 拷贝约 9～10 µs/脏行（fb_threads=2），全屏脏更新 2622 行 ≈24 ms 永远超一拍预算，管线低速率自锁在 40 fps 档；该路径为移植专有，原生 iOS 无 CPU 拷贝路径。
- ready 语义再修正：tl:v 的 ready 是内核拷贝线程拿到 swap 并等完 GPU 的时刻（MiniIOMobileFramebuffer.cpp:898，GPU-wait 结束之后、beat 等待之前），此前「swap 到达内核开始处理」的说法不准确。
- GPU 完成→ready 真实延迟 p50 200～300 µs（ready 模型残差 p50 200 µs、p90 324 µs，n=3878；backboardd fence 慢等待 eop→ioctl 返回 p50 282 µs）。旧 tail_gap 11.8 ms 占 span 59% 是拷贝串行化+生产管线的误归因，完成中断送达、retirement 批处理、backboardd 唤醒优先级方向的修复假设随之判否。
- 旧 span 判据（首次提交→ready 超一拍）漏判 238/1000（24%）真实长帧，其中 204 个是生产黑洞表型（提交晚、span 短被系统性漏掉），另混入 116 个 slots=1 流畅帧；旧样本的 GPU 侧归因被系统性高估。
- 旧「20～40 s 桶 tail 只有 300 µs」的状态依赖实为拷贝时长的状态依赖：该时段每帧位移小、脏行少、拷贝 1.5～2.8 ms 不构成约束，与客户端/合成链路冷唤醒无关。
- 生产黑洞手势分布：集中在 mt-scrub、资源库重进（lib-re1..4）、反向快翻（pg-fast-r1/r2，即 105 pt 跳变手势类型）；翻页/资源库类长帧 32% 为黑洞表型。≥90 ms 严重窗内落在手势区间的 49 个全部为黑洞表型（blackout 份额 p50 0.98）——本题记录的 172～201 ms 无内容段即此类。
- 黑洞不是 fence 等待：237 个黑洞窗内 backboardd fence-wait 覆盖份额 p50 仅 0.14；黑洞期 backboardd 在做什么内核日志不可见，需用户态探针。
- cc 类转场是唯一 GPU 主导的手势类型（gpu-chain 47%、copy 44%），重模糊负载的 GPU 优化收益集中于此。

uni4 统一轮对齐分析（kernel-12377-sdp1-uni4，xfm×fence 同轮首轮；逐窗数据 `out/rca-2026-12-01/uni4-align.json`，报告 `uni4-align-report.md`）补上同轮 xfm×fence 证据：

- 滞后尖峰归属：黑洞窗含 ≥30pt 尖峰 41%（7/17）、拷贝窗 8%（6/72）、gpu 窗 0/3；尖峰样本黑洞窗富集 8.0 倍、拷贝窗 1.0 倍等于基线。拷贝主导相位 xfm 滞后为一拍尾随量级，settle 段单调收敛，逐拍累积形态不成立。
- 面板可见运动重建：copy 交付帧可见步长 p50 11.0pt/p90 47.4pt/max 119pt；≥40pt 跳变 12 例中 copy 占 8 例。copy 交付节拍锁 24.2～25.0ms（40fps），smooth 段 8.0～8.9ms（120fps），欠采样放大可见步长约 3 倍；黑洞 36% 交付帧零运动，恢复单帧跨 90～94pt，呈冻结+跳变。
- 转场死区互证：xcc2 控制中心关闭段连续 n344～n347 四个约 100ms 黑洞窗合计约 400ms，全部为生产黑洞表型，与本题 172～201ms 无内容段同类；按下到首个可见运动帧死区 61～121ms（xlibo 328ms），与本题 99～123ms 死区量级一致。
- 黑洞窗 tl:t 栈：QuartzCore memmove（backing store CPU 工作，xfl1 启动黑洞）、IconServices `__mmap`（图标首次加载，xlib2）、dyld 与 UIKitCore（xlibo 出库）、IconFoundation 图标渲染+libannibaleair `fd_resource_allocate_and_resolve`+Foundation `__open`（xmt）——CPU 合成/资源加载/IO 类形态，按第 6 节预设判据坐实 CPU 合成方向；`__psynch_mutexwait` ← libannibaleair 驱动锁等待一条为少数派。
- 归因形态：拷贝锁 40fps 集中资源库 crossing（xfl2/xfr1/xlib2）与全屏转场（cc/mt），主屏页滚动拷贝成本为连续谱（5～9ms 可装一拍至 15～18ms 落 60fps）；mt-scrub 长帧 36/36 全黑洞归因，fence 侧最强黑洞表型再复现，但 xfm 探针不覆盖多任务滚动视图，用户可见形态未验证。
- fence 侧归因复算 copy 67%/blackout 30%/gpu 3%，拷贝主导跨轮复现；cc 类在 uni4 转为 copy 主导（63/71），与 fence2 的 gpu-chain 47% 形态不同——两轮 cc 转场 GPU/拷贝平衡点不同，作轮间差异记录，「cc 类唯一 GPU 主导」的表述仅限 fence2。

## 4. 推测

fence-align 判决后剩余假设链（uni4 判决后修订）：

- (a) 生产黑洞机制：uni4 已落地 SpringBoard 侧直接证据——黑洞窗内主线程停滞于 backing store memmove、IconServices mmap、dyld、驱动资源分配，CPU 合成/资源加载方向坐实；SpringBoard 停滞可解释黑洞供给中断，backboardd 自身停滞的可能性仍无探针覆盖，两者未分离，需 prof_pid 采 backboardd 或 CA commit hook。
- (b) 拷贝行成本构成：9～10 µs/行中缩放计算、wcomb 显存写入特性、CPU 频率/抢占何者主导未知。
- (c) 编译锁是否仍是贡献者：uni4 分析未覆盖该分支，黑洞窗栈未见编译路径但不构成排除证据，仍待分离。

原假设链中「GPU 完成等待拉长 P 段」已被 fence-align 排除（完成→ready p50 200～300 µs，见第 5 节）。「内核内存管理插手」未获独立验证；若其作用真实存在，只会体现为拷贝行成本或黑洞时长的一部分，不再单列。

## 5. 已排除的原因

- GPU 执行中位数瓶颈：fence2 配对测量 backboardd 每次提交执行中位 1.59 ms（按提交统计，非每帧）远低于拍预算，稳态长帧瓶颈不在 GPU 执行中位数。
- RB0 单队列排队挤占作为主因：fence-align 实测长帧窗内「提交未执行且 GPU 空闲」时间 p50 2 µs、排队主导窗口 0/1000；queue-wait p99 6.6 ms 的尾部挤占真实存在但不构成主因。
- GPU 完成信号送达路径（完成中断送达/retirement/客户端唤醒链）：完成→ready 真实延迟 p50 200～300 µs，凑不出毫秒级尾巴；完成中断送达、retirement 批处理、backboardd 唤醒优先级方向的修复假设判否。

## 6. 修复方向

按 fence-align 归因排序，uni4 判决后细化：

- 第一方向 fb CPU 拷贝路径（长帧占 65～67%）：目标具体化为消除 40fps 交付自锁——降低 fb CPU 拷贝成本（行成本内部构成分解后对症）或优化交付路径；拷贝锁集中在资源库 crossing 与全屏转场，主屏滚动成本为连续谱。消除全屏脏更新、拷贝硬件化（DPU scaling 或绕开 CPU 拷贝）、wcomb 写合并优化三个子方向不变。
- 第二方向 backboardd 生产机制（占 24～30%）：uni4 统一轮归因分支判决落地——黑洞窗 `tl: t` 栈命中 backing store（QuartzCore memmove）且与黑洞窗重合，按预设判据坐实 CPU 合成/资源加载方向（vImage/compression 字面未命中）；首批修复候选为 IconServices mmap 与 dyld 冷路径预热（图标加载/延迟绑定）、backing store memmove 启动死区消解（61～121ms，xlibo 328ms），backboardd 自身行为仍需 prof_pid 或 CA commit hook 定位。
- cc 类重模糊转场：fence2 gpu-chain 占 47%，uni4 同手势转为 copy 主导（63/71），GPU 侧优化（材质/模糊半径审查）收益评估需按轮间差异复核。
- 编译锁贡献者问题 uni4 未分离（黑洞窗栈未见编译路径但不构成排除），留待后续轮次判决。

## 7. 缺口与所需条件

缺口：

- 编译锁是否仍是贡献者：uni4 统一轮未覆盖该分支，黑洞窗栈未见编译路径但不构成排除证据，仍待分离判决。
- 已闭合：xfm 与 fence 时间线同轮对齐——uni4 三参同开首轮完成（见第 8 节），判决要点见第 1、3 节。
- 生产黑洞内容：SpringBoard 侧已由 uni4 tl:t 栈落地（backing store memmove/IconServices mmap/dyld/驱动资源分配），backboardd 黑洞期行为仍无直接探针，需 prof_pid 采 backboardd 或 CA commit hook，两者不能互替。
- mt-scrub/cc/mt 类手势无 xfm 覆盖：探针只钩 SBIconScrollView，mt-scrub 为 fence 侧黑洞表型最强类型（36/36），验证其用户可见形态需把 xfm 探针扩展到多任务滚动视图（或在 SBAppSwitcher 容器对应类加同类钩子）。
- tl:t 行无时间戳：stall-watch 栈只能按日志流相邻行 bracket 对齐，时间为下界精度；探针加时间戳字段成本极低，属待修缺陷。
- 拷贝行成本内部结构（缩放计算/wcomb 显存写入/CPU 频率的分解）：需在 drawRows 前后加行数+耗时行，或一次性 prof 采拷贝线程。
- fence2 尾部膨胀的分解（频率档位 vs 层级损伤量 vs 编译）为后续缺口，收益范围限于 cc 类转场。
- G27：`slide-to-library` 的 xfm 活跃时序从未专采。
- G12：至今没有「nircache 热+G9 两档+全手势集」基准时序；b5r45 的默认 TOUR 不含翻页/资源库/scrub。

所需条件——统一手势基线轮（G29+G27+G12+G35 合并），boot-args 同开 `xfm_log=1 gpu_tl=1 touch_lat=1`，两 boot 收口。uni4 已执行三参同开单 boot 手势矩阵部分并收口 xfm×fence 对齐（2026-12-02）；R2 cold 重放、G35 键盘臂与编译锁分离未覆盖，以下设计剩余部分不变：

- R1 warm 跑统一手势序列（转场→翻页/资源库首次与再次→多任务 scrub），末段接 G35 键盘三臂（键盘测量要求缓存热避免编译污染 P 段归因，且它最易出重型卡顿放最后保基线数据），收尾 `mv` 挪走 nircache 目录造冷态；R2 cold 逐字重放同一序列。
- 冷态构造关键：缓存按 dylib LC_UUID 分目录，现库已被 s2j～s2s 跑热，不挪目录没有真冷态。
- 判据（对照性能采集方案 §5）：重复转场无 50 ms+ 且 Turn 峰值维持 49～59 ms 则批 18+23 收官 G29；归因分支的处置方向按第 6 节。
- G27 同轮收口要点：`say20-ubo17` 向左翻页 118.6 fps 零 25 ms+ 已干净，统一轮拿首次/再次进入的 model/presentation 分离证据正式收口（很大概率已实际修复）。
- G12 同轮收口要点：cold/warm 两轮量化 nircache 端到端收益并确立退化判据。
- 风险与约束：cycle 轮 `K90_FREEZE_OFF=1` 写死，本设计轮无 freeze 转储，控制中心/回家 fling 长帧只有 prof 中断采样与 stall_watch 覆盖（扩名单需代码改动，建议单独立项）。
- 键盘臂可能出按键音，执行前确认静音或征得用户同意（已列 needs-user）。
- 首轮允许一次测法修正，批内两轮加一轮余量在 3 轮上限内。

## 8. 轮次与产物

- 本轮为静态分析与复核，详细出处 `out/rca-2026-12-01/g29/notes.md`。
- s2j 轮：解耦生效下残余长帧观测（第 2 节读数）；载荷含批 18+23 解耦的 sha256 比对过程与结论在 notes §2.5。
- `kernel-12377-sdp1-sdp1-fence2` 轮：fence2 配对测量，细节 `out/rca-2026-12-01/uni-analysis/findings.md` fence2 节，原始数据在 `fence-pairs.json`。
- 逐帧对齐二遍分析：脚本 `out/rca-2026-12-01/fence-align.py`、逐窗数据 `fence-align.json`、报告 `fence-align-report.md`（2026-12-01，推翻一遍 frame-align 归因的改正记录见其第 7 节）。
- `kernel-12377-sdp1-uni4` 轮：`xfm_log=1 gpu_tl=1 touch_lat=1` 三参同开首轮，uni 手势矩阵 14 步 16 个触摸手势；原始数据 `docs/progress/evidence/k90auto/kernel-12377-sdp1-uni4/run/`，分析脚本 `out/rca-2026-12-01/uni4-align.py`、逐窗数据 `uni4-align.json`、报告 `uni4-align-report.md`（2026-12-02，xfm×fence 同轮对齐判决）。
- 复核记录：`air_metal_nircache.inc` 存在（29512 字节）、`annibale_goodix.c:494-495` 两档常量逐字核对，一致。
- 复核记录：s2j 载荷 sha256 比对主会话未独立重算，引用自子 agent 实测记录。
