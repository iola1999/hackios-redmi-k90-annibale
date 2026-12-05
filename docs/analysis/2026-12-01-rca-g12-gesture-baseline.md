# G12 手势基线与翻页卡顿根因排查（2026-12-01）

跟进：docs/backlog/graphics.md G12。适用版本：分支 k90-port 当前工作树。分析范围：静态+uni1/uni2/fence2/uni4 实测。逐条出处见 `out/rca-2026-12-01/g10/notes.md` G12 节（已确认 12/推测 4/缺口 6）。

## 1. 结论（已定因：拷贝路径主导长帧，uni4 统一轮完成卡顿双机制分解）

1206×2622 固定手势基线已进入可分析状态，nircache 冷热与残存翻页卡顿无强相关（uni1/uni2 xfm 证据）。fence2 逐帧对齐二遍分析（fence-align）完成长帧因果归因：fence2 的 1,000 个跨至少两拍窗口中，按时间线规则归入拷贝、待提交和 GPU 三类的窗口数约占 65%、24%、11%，翻页/资源库类手势 67% 拷贝主导。GPU 完成→ready 真实延迟 p50 200～300 µs，旧「tail 11.8 ms 完成路径占 59%」归因作废，证据链见第 3 节。

uni4 统一轮（`xfm_log=1 gpu_tl=1 touch_lat=1` 三参同开首轮）完成 xfm 滞后与 fence 耗时同轮对齐。xfm 滞后尖峰的直接来源是生产黑洞：黑洞窗含 ≥30pt 尖峰比例 41%（7/17），拷贝窗 8%（6/72），尖峰样本落黑洞窗的富集度为基线 8 倍，拷贝窗与基线持平（1.0 倍）。拷贝主导相位的 xfm 滞后维持一拍尾随量级，settle 段单调收敛，fence-align 的「拷贝逐拍累积」推断被本轮否定。

拷贝路径的用户可见贡献在 xfm 维度之外，面板可见运动重建首次量化：copy 交付帧可见步长 p50 11pt/p90 47pt/max 119pt，smooth 窗 p50 3pt/p90 10pt，12 例 ≥40pt 跳变中 8 例由 copy 窗交付。机制是交付节拍锁 24～25ms（40fps）的时间欠采样，把快速运动期每帧可见步长放大约 3 倍，xfm 探针测量 CA 层状态对此失明。修正后的形态二分：拷贝=交付层时间欠采样，黑洞=生产冻结（36% 交付帧零运动）+恢复跳变。xfl2 首次进资源库 maxlag 105pt 在本轮复现，归属为启动黑洞+追踪速度伪影的合成，持续 presentation 断供不成立（endlag 0.3pt）。长帧归因跨轮复现一致：uni4 copy 67%/blackout 30%/gpu 3%，与 fence2 的 65%/24%/11% 同格局。

## 2. 现象与已有记录

`out/rca-2026-12-01/uni-analysis/findings.md:11-16`、`:31-37` 实测摘要；首个手势约 105px 单次跳变为待分解现象。

## 3. 根因与证据链（已确认）

xfm 探针两轮数据、frame-split 长帧组成分解均已落盘。fence2 配对测量完成逐客户端 GPU 拆分（8326 对，见 findings.md fence2 节；按提交统计）：backboardd 6020 次/10.6s 主导，Mercury 128 次但单次 7ms 且集中前 20s，SpringBoard 量大但单次 0.23ms。逐拍超载率 2.9%。

fence2 逐帧对齐二遍分析（fence-align，3878 窗全量；产物 out/rca-2026-12-01/fence-align.json，报告 fence-align-report.md）推翻一遍 frame-align 的 tail 归因：

- 长帧判据改用 latch slots≥2（面板至少一个刷新周期重复旧内容），样本 1000 窗。窗口时间归属：GPU 执行 p50 28%、排队≈0（p50 2 µs）、非 GPU 剩余 72%。
- fence2 按混合判据给 1,000 个跨至少两拍的窗口分类，约 65% 归入拷贝、24% 归入待提交、11% 归入 GPU。比例按窗口数计算，单个长窗可包含多个阶段。
- 翻页/资源库类手势（pg-fast/pg-slow/lib，362 长帧）：拷贝路径 67%、生产黑洞 32%、GPU 链仅 2%。
- 拷贝是结构性成本：fb CPU 拷贝约 9～10 µs/脏行（fb_threads=2），全屏脏更新 2622 行 ≈24 ms 永远超一拍预算，管线低速率自锁在 40 fps 档；该路径为移植专有，原生 iOS 无 CPU 拷贝路径。
- ready 语义再修正：ready 是内核拷贝线程拿到 swap 并等完 GPU 的时刻（MiniIOMobileFramebuffer.cpp:898，GPU-wait 结束之后、beat 等待之前），此前「swap 到达内核开始处理」的说法不准确。
- GPU 完成→ready 真实延迟 p50 200～300 µs（ready 模型残差 p50 200 µs，n=3878；backboardd fence 慢等待 eop→ioctl 返回 p50 282 µs）。旧 tail_gap 11.8 ms 占 span 59% 是 fb CPU 拷贝串行化+生产管线的误归因，不存在毫秒级完成信号送达延迟。
- 旧 span 判据（首次提交→ready 超一拍）漏判 238/1000（24%）真实长帧，其中 204 个是生产黑洞表型（提交晚、span 短被系统性漏掉），另混入 116 个 slots=1 流畅帧；旧样本的 GPU 侧归因被系统性高估。
- 旧「20～40 s 桶 tail 只有 300 µs」的状态依赖实为拷贝时长的状态依赖：该时段每帧位移小、脏行少、拷贝 1.5～2.8 ms 不构成约束，与客户端/合成链路冷唤醒无关。
- 对手势延迟的含义：输入到显示的延迟大头在内核拷贝路径与 backboardd 生产停滞，缩短 GPU 执行（降分辨率/降负载）对端到端手势延迟的收益受限。
- 生产黑洞的内部构成内核日志不可见：backboardd 在黑洞期既不提交 GPU 也不等 fence，需用户态探针。

uni4 统一轮对齐分析（kernel-12377-sdp1-uni4，xfm×fence 同轮首轮；逐窗数据 `out/rca-2026-12-01/uni4-align.json`，报告 `uni4-align-report.md`）补上用户可见卡顿的直接证据：

- 滞后尖峰归属：黑洞窗含 ≥30pt 尖峰 41%（7/17）、拷贝窗 8%（6/72）、gpu 窗 0/3；尖峰样本黑洞窗富集 8.0 倍、拷贝窗 1.0 倍（等于基线）。拷贝主导相位 xfm 滞后为一拍尾随量级：settle 段 d 样本 lag 41→0pt 单调收敛，追踪段锯齿幅度随速度不随拍数，「拷贝逐拍累积」形态不成立。
- 面板可见运动重建（帧 swap 时刻对 xfm presentation 序列插值，591 个帧边界）：copy 交付可见步长 p50 11.0pt/p90 47.4pt/max 119pt，smooth 窗 p50 3pt/p90 10pt；≥40pt 跳变 12 例中 copy 8、blackout 2、smooth 2。copy 交付节拍锁 24.2～25.0ms（40fps），同手势 smooth 段 8.0～8.9ms（120fps），时间欠采样把相同速度的运动放大为约 3 倍逐帧步长，视觉上是内容正确但不连续的跳移。
- 黑洞形态相反：36% 交付帧完全无运动（冻结），恢复时单帧跨 90～94pt，呈冻结+跳变。
- 归因由内容与相位决定：拷贝锁 40fps 集中在资源库边界 crossing（xfl2/xfr1/xlib2 运动期全部 24～25ms 节拍）与全屏转场（cc/mt）；主屏页滚动拷贝成本为连续谱，xfl1/xfr2 运动期 5～9ms 可装进一拍（120fps），xlib1 settle 段 15～18ms 落 60fps，何时超一拍不可按手势类型预判。
- mt-scrub 长帧 36/36 全黑洞归因，是 fence 侧最强黑洞表型；xfm 探针只钩 SBIconScrollView，多任务滚动视图无覆盖，其用户可见形态本轮未验证。
- 启动死区 61～121ms，xlibo 出库 328ms 为本轮最差；黑洞窗 tl:t 栈命中 QuartzCore memmove（backing store CPU 工作）、IconServices `__mmap`（图标加载）、dyld（延迟绑定）、libannibaleair `fd_resource_allocate_and_resolve`（驱动资源分配），为 CPU 合成与资源加载形态。
- fence 侧归因复算 copy 360（67%）、blackout 164（30%）、gpu 16（3%），拷贝主导独立于 fence2 复现；cc 类在 uni4 转为 copy 主导（63/71），与 fence2 的 gpu-chain 47% 形态不同，作轮间差异记录。

## 4. 推测

- 拷贝行成本 9～10 µs/行的内部构成（缩放计算、wcomb 显存写入特性、CPU 频率/抢占）何者主导，现有日志不可分解。
- 生产黑洞期 backboardd 停滞在 CPU 合成/锁/CA IPC 中哪一类仍未定：uni4 的 tl:t 证据只覆盖 SpringBoard 主线程（黑洞窗内命中 backing store memmove、IconServices mmap、dyld、驱动资源分配），SpringBoard 停滞可解释黑洞供给中断，backboardd 自身停滞的可能性仍无探针覆盖，需 prof_pid 采 backboardd 或 CA commit hook 验证。

## 5. 已排除的原因

- nircache 冷热——两轮无强相关，排除。
- GPU 排队挤占作为主因：fence-align 实测长帧窗内排队份额 p50≈0（2 µs），排队主导窗口 0/1000，与既有「70/115 长帧无外来 GPU 提交」互证。
- GPU 完成信号送达路径（完成中断送达/retirement/客户端唤醒链）：完成→ready 真实延迟 p50 200～300 µs，凑不出毫秒级尾巴。

## 6. 修复方向

按 fence-align 归因排序，uni4 判决后细化：

- 第一方向 fb CPU 拷贝路径（长帧占 65～67%）：目标具体化为消除 40fps 交付自锁——降低 fb CPU 拷贝成本（行成本 9～10 µs/行的内部构成分解后对症）或优化交付路径；拷贝锁集中在资源库 crossing 与全屏转场，主屏滚动成本为连续谱。消除全屏脏更新、拷贝硬件化（DPU scaling 或绕开 CPU 拷贝）、wcomb 写合并优化三个子方向不变。
- 第二方向 backboardd 生产机制（占 24～30%）：uni4 黑洞窗栈给出首批修复候选——IconServices mmap 与 dyld 冷路径预热（图标加载/延迟绑定）、QuartzCore memmove backing store 启动死区消解（死区 61～121ms，xlibo 出库 328ms）；backboardd 自身黑洞期行为仍需 prof_pid 或 CA commit hook 定位。
- GPU 侧优化收益集中在 cc 类重模糊转场：fence2 该类 gpu-chain 占 47%，uni4 同手势转为 copy 主导（63/71），两轮 GPU/拷贝平衡点不同，收益评估需按轮次分别复核。

## 7. 缺口与所需条件

uni1／uni2 没有 pass 时间记录。Mesa 的 `ANNIBALE_PASS_TIMES` 已在 K90 的独立 Clear／Load 绘制取得硬件时间，真实转场仍需结合提交与场景分段。[G10 测量](2026-12-01-rca-g10-clear-cost.md#10-固定-1616-绘制区域的清屏成本)

fence-align 新增缺口：

- 已闭合：xfm 与 fence 时间线同轮对齐——uni4 三参同开首轮完成（见第 8 节），判决要点见第 1、3 节。
- 拷贝行成本内部结构：需在 drawRows 前后加行数+耗时行，或一次性 prof 采拷贝线程。
- 生产黑洞内容：SpringBoard 侧已由 uni4 tl:t 栈落地（backing store memmove/IconServices mmap/dyld/驱动资源分配），backboardd 黑洞期行为仍无直接探针，需 prof_pid 采 backboardd 或 CA commit hook，两者不能互替。

uni4 新增缺口：

- mt-scrub/cc/mt 类手势无 xfm 覆盖：探针只钩 SBIconScrollView，mt-scrub 是 fence 侧黑洞表型最强类型（36/36），验证其用户可见形态需把 xfm 探针扩展到多任务滚动视图（或在 SBAppSwitcher 容器对应类加同类钩子）。
- tl:t 行无时间戳：stall-watch 栈只能按日志流相邻行 bracket 对齐，时间为下界精度；探针加时间戳字段成本极低，属待修缺陷。

## 8. 轮次与产物

notes：`out/rca-2026-12-01/g10/notes.md`。fence2 轮次 `kernel-12377-sdp1-sdp1-fence2`（gpu_tl=1 唯一变量），配对分析脚本与数据 `out/rca-2026-12-01/fence-pair.py`、`fence-pairs.json`。逐帧对齐二遍分析脚本与数据 `out/rca-2026-12-01/fence-align.py`、`fence-align.json`，报告 `fence-align-report.md`。按 pass 测量时可在对应进程启用现有 Mesa 探针。

uni4 统一轮 `kernel-12377-sdp1-uni4`：`xfm_log=1 gpu_tl=1 touch_lat=1` 三参同开首轮，uni 手势矩阵 14 步 16 个触摸手势。原始数据 `docs/progress/evidence/k90auto/kernel-12377-sdp1-uni4/run/`，分析脚本与逐窗数据 `out/rca-2026-12-01/uni4-align.py`、`uni4-align.json`，报告 `uni4-align-report.md`（2026-12-02，xfm×fence 同轮对齐判决）。

## 9. 12 月 5 日的固定画布复测

三组均在相同的 `1206×2622` 逻辑画布执行八条手势。普通桌面移动期间，用有效间隔数除以这些间隔占用的面板刷新时长，软件缩放为 105.2 fps，DPU 整帧复制为 48.2 fps，按变化行复制为 107.4 fps。资源库进出仍有长帧，首帧延迟和实测范围见 [S7 同龄对照](2026-12-01-rca-s7-dpu-scale-vsync.md#7-主屏与-app-资源库同龄对照)。
