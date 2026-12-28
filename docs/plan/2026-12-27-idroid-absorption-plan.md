# iDroid 参考项吸收计划与 120 Hz 流畅度专项（2026-12-27）

本文是 [iDroid 参考对照](../analysis/2026-12-27-idroid-reference-review.md) 的总执行跟踪计划，统一登记 Wave 5 十二条吸收主线（`I1`～`I12`）与 120 Hz 桌面滑动掉帧专项（`P-PERF`）的归属、目标落点、当前状态、验收门禁以及明确排除项。参考源为上游 [tiann/iDroid](https://github.com/tiann/iDroid)（`main` `1a7bdada`，iOS 27.2.1 `24B156`），本地对照克隆目录只以环境变量 `IDROID_DIR` 指代，不写入任何本机绝对路径。

## 1. 目标与边界

本计划只吸收对 REDMI K90（SM8750，iOS 26.6.2 / `23G90`）有直接价值的工程机制、苹果原生框架契约与测试工具，所有实现严格遵守以下红线：

- **净室编写与许可合规**：只参考 `tiann/iDroid` 文档、协议契约与测试矩阵，全部代码、脚本与文档按本项目许可证独立重写，不将 GPLv3 源码直接并入 MIT 或内核子模块文件。
- **遵循原生对齐约束**：所有系统与图形问题在 XNU 内核、驱动、Mesa AIR/ir3 或构建层补齐底层能力，遵守 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定)，不引入表象绕过。
- **隐私与体量红线**：单代码文件控制在 1200 行以内（[AGENTS.md §2](../../AGENTS.md#2-代码行数约定)），文档与脚本零本机路径与敏感设备值（[AGENTS.md §3](../../AGENTS.md#3-隐私信息提交约束)），全仓检索遵守 [AGENTS.md §8](../../AGENTS.md#8-检索与大目录访问禁令)。

## 2. 状态定义

- `✅ 已完成`：改动已合入工作树、通过独立审阅与全部离线／宿主校验（需要真机验收的项单独注明真机状态）。
- `🔍 待验证/进行中`：已启动调研或实现，或已合入代码待真机实测收敛。
- `⚠️ 有风险/需注意`：存在跨仓共享文件协调、平台硬件限制或待确认的边界条件。
- `❌ 跳过/排除`：经评估与 K90 架构或仓库规则冲突，明确不采用。

## 3. 吸收主线总表（I1–I12）

各主线对应的详细背景与源码对照见 [iDroid 参考对照](../analysis/2026-12-27-idroid-reference-review.md)，下表按主线跟踪执行进度与验收门禁。

| 主线 | 参考章节 | 关联问题 | 目标与主要落点 | 状态 | 提交与验收门禁 |
|---|---|---|---|---|---|
| I1 | 对照 §2.1 | G15、G29 | `annibalemetal_prewarm.inc` 崩溃隔离（`current`/`quarantine`）、内容寻址 `blobs/` 去重与 128/96 MiB LRU 裁剪、前台编译队列避让、窄化着色器缓存失效键 | ✅ 已完成（宿主） | 内核 `bbc8d244`、用户态 `87e1225`、顶层 `04ff1f8`（8/8 宿主测试通过）；[W6C 已记录回放](../analysis/2026-12-27-wave5-i1-pipeline-prewarm-hardening.md#31-k90-replay-on-2026-12-27)，仍需连续重启复验 |
| I2 | 对照 §2.2、§2.3 | G2、G27、G31、G37、G38、G48、U5 | compute `threadgroup` 并行清零、`MTLLoadActionDontCare` 自读清零、scissor 收窄 GMEM `renderArea`、GLES/VFX 边角修复、`CA_VIBRANT_CLAMP_LIMIT` 审计、Metal 探针与 `G31` `surface-cache.html` | ✅ 已实机验收 | 内核 `297dcecc`/`dc35de99`、用户态 `7284154`、顶层 `52c9c03`/`fef00d3`（21/21 宿主测试通过；Wave 5B K90 `metal-contracts-probe` **6/6 PASS**，含 `tg_len=256 static=0 partial=0 dyn=0`） |
| I3 | 对照 §3.1、§3.3 | M10、P17、P26、G28、#34 | 原生 `/System/Library/VideoEncoders/H264H7.videoencoder`、AirPlay/CarPlay 4 项编码契约、录像建会话捕获池扩容（6→18/32 帧）、预览迟到帧跳过、60 fps 协商、BT.709 色彩矩阵与 `AVGestalt` 单摄对齐 | ✅ 已实机验收 | 用户态 `1a5a106`/`ce76982`/`708e25f`/`677a346`、顶层 `04ff1f8`/`acf9f96`；Wave 5C K90 实录 `IMG_0394.MOV`（`1920x1080` `30 fps` `h264` 152 帧 + `aac` 240 帧 + 4 `mebx`，Iris PAS 9 正常下电），GH `#34` 已关闭 |
| I4 | 对照 §3.2 | P14、P19、G8 | 显示侧 `IOMobileFramebufferSetMatrix`/`GetMatrix`（selector 55/54）接入 SM8750 DPU 12.0 硬件 PCC；传感器侧接入 `cct_front` 与 Planckian/日光 xy→XYZ 及 `ALSSensorType = 9` | ✅ 已实机验收 | 内核 `92b04761`/`dc35de99`、用户态 `c7d3246`、顶层 `04ff1f8`/`fef00d3`；Wave 5/5B K90 验证 `als_cct=2500`、`fb_pcc=1` 启动与运行时 `sysctl 0->1->0` 零异常（`dspp=0x3`） |
| I5 | 对照 §3.4 | S7、ENG-16、P22、P23、G29 | 可选自适应帧相位 `FramePhase`（`fb_framephase=0` 默认关闭）与有界冷启动大核提速 `launch_boost`（`launch_boost=0` 默认关闭，上限 1500 ms，不跨 `fork`/`pthread_create` 继承） | ✅ 已实机验收 | 内核 `dabcf576`、顶层 `04ff1f8`（11/11 宿主测试通过）；Wave 5 K90 验证 `fb_framephase=1`（`eff_lead_us=5000 period_us=8325`）与 `launch_boost=1`（`started=1 expired=1 fail=0`） |
| I6 | 对照 §3.5 | S11、P23、X3、ENG-28 | 无 SEP 守护进程过滤（`lskdd`/`lskdP7d`/`fairplayd.{A2,T2}`/`fileindexerd`）、非 iOS 变体屏蔽、`com.apple.jetsamproperties.V57.plist` 恢复与 `annibale_mic.c` 事件驱动空闲等待 | ✅ 已实机验收 | 内核 `32ac7bdc`、用户态 `511afbd`/`611c3e4`、顶层 `04ff1f8`/`81862b1`；Wave 5 K90 验证 0 `Unable to load jetsam database`、0 `mic open refused`、0 `lskdd` 与 `record_test` 48000 样本通过 |
| I7 | 对照 §4.2 | UX-15 | `annibale-settingsd` 与 `AnnibaleControl.app` 一键导出脱敏诊断报告、AppIcon 与固件内置开机自动安装；净室 `tools/ipa-preflight.py` 接入 `install-ipa.py` 拦截路径穿越、大小写覆盖、符号链接逃逸与加密 IPA | ✅ 已实机验收 | 用户态 `1a5a106`/`bce111f`/`46ae196`、顶层 `04ff1f8`/`eba48b5`；Wave 5 K90 验证开机自装与主屏图标正常、`export-diag` 脱敏 57 处（零标识泄露） |
| I8 | 对照 §5 | P22、G27、ENG-19 | 主机工程工具集：`tools/k90auto/triage-log.py`、`tools/k90auto/bench-compare.py`、`tools/k90auto/frame-gaps.py` 与 `tools/release/source-terms.py` | ✅ 已完成 | 顶层 `dc56b5a`（6/6 宿主测试通过） |
| I9 | 对照 §5 | S1、S2、S9、S18、S35、G48–G50 | `tools/abi/` Mac 原生 XNU 对照回归框架（`apfs_write`/`apfs_clone`/`metal_caps` 共 63 键与双向 `deviations.txt`）及 `docs/contracts/numbers.toml` + `tools/check-contracts.py` | ✅ 已完成 | 顶层 `04ff1f8`（2/2 宿主测试通过，`check-contracts.py --git-head` 校验 185+5 sysctl 与 106 selector 零差异） |
| I10 | 对照 §4.1、§4.2 | ENG-01 | 净室纯 Go 零依赖制备工具 `tools/k90prep/`、无 Gradle Android root 伴侣 `tools/android-companion/` 及[双系统共享设计](2026-12-27-k90prep-companion-and-dualboot-share.md) | ✅ 已完成（宿主） | 顶层 `04ff1f8`（4/4 宿主测试通过，含 `go test -race` 与 `k90-companion.apk` 构建签名）；待 K90 Android 侧实机验证 |
| I11 | 对照 §3.6 | S8、P5、P25 | 外接键盘、鼠标、游戏手柄与手写笔 `IOHID` 契约头（`annibale_ext_hid.h`）与[外设设计](2026-12-27-external-hid-peripherals-design.md)；`P25` `loader_06d_usb_hotplug.inc` 接入 `xnuloader` | ✅ 已实机验收 | 内核 `97519a4c`、用户态 `731ab3b`、顶层 `04ff1f8`；Wave 5 K90 验证 `getvar usb-hotplug: s=4 b=0 e=10 sk=0 n=0 nr=0 max=0` |
| I12 | 对照 §4.2、§5 | ENG-12、ENG-17 | 本总计划、只读 CI 提示词模板（[Issue 分诊](../../.github/prompts/issue-triage.md)、[PR 审查](../../.github/prompts/pr-review.md)）与 [iOS 27 前瞻记录](../analysis/2026-12-27-ios27-forward-notes.md) | ✅ 已完成 | 顶层 `04ff1f8`/`e4de34e`（`check-docs.py` 全仓 0 问题） |

## 4. 120 Hz 桌面滑动掉帧专项（P-PERF）

[2026-12-27 活跃基带对照](../analysis/2026-12-22-display-clock-and-scroll-power.md#185-2026-12-27-活跃基带下的-gpu-执行时间54)显示两档触摸频率下都存在周期性长批次。该轮触发过温控，下一轮先核对 CPU 温度和频率回读。

用户反馈日常基础桌面滑动相比原厂 Android 120 Hz 仍存在肉眼可见的掉帧。本专项与 `I1`、`I2`、`I5` 协同推进，先以真机逐帧实测归因每一处超过 `8.33 ms` 与 `16.67 ms` 的帧间隔，再按实测收益落地修复，并客观核查 `tiann/iDroid` 的流畅度手段在 K90 裸机路径上的适用性。

### 4.1 架构差异核对

`tiann/iDroid` 运行在 Android Vulkan 与 Android 合成器之上，其掉帧主要受跨进程 `reims-vgpu`、Vulkan 管线编译与 Android 侧帧调度影响。K90 裸机运行真 XNU 12377、Mesa `ir3` 与 SM8750 DPU 直出扫描，两者共有苹果 CoreAnimation 提交节拍与 Metal 管线预热契约，但底层显示扫描、GPU 供电与多核调度机制各自独立，所有优化必须以 K90 实测数据为依据。

### 4.2 三路瓶颈核查范围

| 核查维度 | 对应主线 | 重点审计与实验对象 |
|---|---|---|
| 显示、触控相位与 GMEM 收窄 | I2 | `MiniIOMobileFramebuffer`、`MiniFramebufferDirect`、`annibale_goodix.c`、`input26-service`：主屏与液态玻璃／文件夹场景的直出回退拷贝触发条件、触控周期（`2000 µs`）与 TE 节拍（`8333 µs`）拍频、`fb_relbuf=1` 与 `FramePhase` 截止提前量、scissor 并集收窄 GMEM 渲染区域 |
| GPU 提交、锁竞争、IFPC 与预热避让 | I1 | `adreno8` IFPC／GX 帧间休眠唤醒延迟、`rwa_lock` 下 `backboardd` 与 `SpringBoard` 提交串行化、`adreno8_governor` 离手后降频至 160～342 MHz 引发的掉帧、后台管线预热与前台渲染争抢 |
| CPU 调度、频率档位与核簇配置 | I5 | 默认 4 中核单簇（`cpufreq_park=1`）下的后台守护进程抢占、`P22` 交互态温控上限与 SCMI 步进延迟、`FramePhase` 自适应相位与 `ANNIBALE_DUAL_CLUSTER=1` 对照 |

### 4.3 真机采样基线与前后对照表

2026-12-27 在 Wave 3/4 冻结构建（`12377-w34a` 内核 `fb604301fe3f1f62`、`libannibaleair.dylib` `6196b8f7`、`fb_overlay=1`）上完成了四场景对照采样（每场景 `desktop`/`applib` 3 组往返、`nc`/`cc` 2 组拉下与关闭）。下表列出 `moving` 段帧率、1 拍占比、百分位、长帧计数（`>=25 ms` / `>=50 ms`）、首帧跟手延迟（`touch_to_latch p50`）与 3 拍及以上长帧归因：

| 轮次与配置 | 场景 | `moving fps` | `1-beat` | `p50 / p95 / p99 (ms)` | `max (ms)` | `>=25ms / >=50ms` | `touch_to_latch p50 (ms)` | 3 拍以上归因 | 状态 |
|---|---|---|---|---|---|---|---|---|---|
| `reuse-w34-r1` 默认（`gov=0, relbuf=0`） | `desktop` | 107.4 | 91.5% | 8.33 / 16.67 / 25.00 | 58.33 | 4 / 1 | 20.07 | `P+G:2, P:1, G:1` | ✅ 已实测 |
| `reuse-w34-r2a` A/B（`gov=1, relbuf=1`） | `desktop` | 107.8 | 90.0% | 8.33 / 16.67 / 25.00 | 25.00 | 3 / 0 | 12.71 | `P:3`（`G` 归零） | ✅ 已实测 |
| `reuse-w34-r1` 默认（`gov=0, relbuf=0`） | `applib` | 73.6 | 49.0% | 16.67 / 16.67 / 66.67 | 91.67 | 4 / 2 | 73.60 | `P+G:2, P:1, P+G+C:1` | ✅ 已实测 |
| `reuse-w34-r2a` A/B（`gov=1, relbuf=1`） | `applib` | 72.4 | 49.3% | 16.67 / 16.67 / 75.00 | 91.67 | 5 / 3 | 82.87 | `P:3, P+G:2` | ✅ 已实测 |
| `reuse-w34-r1` 默认（`gov=0, relbuf=0`） | `nc` | 91.3 | 72.4% | 8.33 / 16.67 / 16.67 | 50.00 | 1 / 1 | 55.05 | `P:1` | ✅ 已实测 |
| `reuse-w34-r2a` A/B（`gov=1, relbuf=1`） | `nc` | 96.9 | 81.9% | 8.33 / 16.67 / 25.00 | 50.00 | 3 / 1 | 50.51 | `P:2, P+G:1` | ✅ 已实测 |
| `reuse-w34-r1` 默认（`gov=0, relbuf=0`） | `cc` | 83.5 | 60.9% | 8.33 / 16.67 / 41.67 | 41.67 | 2 / 0 | 16.99 | `P+G:1, P+G+C:1` | ✅ 已实测 |
| `reuse-w34-r2a` A/B（`gov=1, relbuf=1`） | `cc` | 80.0 | 60.0% | 8.33 / 16.67 / 58.33 | 58.33 | 4 / 1 | 37.58 | `P+G:3, P+G+C:1` | ✅ 已实测 |
| `reuse-w5-r1b`（`modem=3, ov0`） | `desktop` | 109.4 | 94.9% | 8.33 / 16.67 / 25.00 | 66.67 | 7 / 1 | 9.48 | 含 `1.280 s` DRX GPU 停顿（21 次 `>=13 ms`） | ✅ 已实测 |
| `reuse-w5-r1b`（`modem=3, ov2 DMA0`） | `desktop` | 109.6 | 94.7% | 8.33 / 16.67 / 25.00 | 58.33 | 7 / 1 | 8.31 | 零拷贝 `0` 回退，含 DRX 停顿 | ✅ 已实测 |
| `reuse-w5-r1b`（`modem=3, ov0`） | `applib` | 114.8 | 96.2% | 8.33 / 8.33 / 16.67 | 25.00 | 2 / 0 | 69.16 | 较 W34 `73.6 fps` 大幅提升 | ✅ 已实测 |
| `reuse-w5-r1b`（`modem=3, ov0`） | `nc` | 109.6 | 94.0% | 8.33 / 16.67 / 16.67 | 50.00 | 1 / 1 | 58.92 | 较 W34 `91.3 fps` 提升 | ✅ 已实测 |
| `reuse-w5-r2`（`modem=0, ov0`） | `desktop` | 118.7 | 98.9% | — | — | 0 / 0 | — | `>=13 ms` GPU 停顿归零（`0/5117`） | ✅ 已实测 |
| `reuse-w5-r2`（`modem=0, ov0`） | `nc` | 116.5 | 97.0% | — | — | 0 / 0 | — | `applib` 上滑 `118.5 fps`（`99.4%`） | ✅ 已实测 |

Wave 5 真机复测确认三项收益：`602cd550` 20 ms 交互提频保持将滑动期 CPU 锯齿降频压低 94%～98%；`070863f5` 无锁 GPU DCVS 预排空与 Metal 日志门控配合 `d2255574` DPU `DMA0` 硬件悬浮窗（`fb_overlay=2` 零拷贝回退为 0），将 `applib` 推升至 `114.8 fps`（`96.2%` 1 拍），`desktop` 首帧跟手延迟降至 `8.31～9.48 ms`。

`reuse-w5-r2`（`modem=0`）将 `1.280 s` 周期的 `15–20 ms` GPU 停顿由 `21/21` 归零，主屏滑动达到 `118.7 fps`（`98.9%` 1 拍、`0` 个 `>=25 ms` 长帧）。`reuse-w5b-r2`（`adreno8_ifpc=0 modem=3`，`dc35de99`）表明该停顿在 GX 常开时依然存在（`35` 次 `>=13 ms`），`v0.3.6` 之后按 `llcc=1 modem=3` 与飞行模式（`DMS LPM=1`）继续隔离底层资源竞争，详见[显示时钟与滑动功耗 §18.3](../analysis/2026-12-22-display-clock-and-scroll-power.md)。

### 4.4 Wave 23B～25 6 核突发停核修复与 `gem_noc` QoS 实测

Wave 23B 三组 K90 A/B 实测将开机与滑动队列尖峰定位到 `cpufreq_park=1` 交互突发期驱逐核芯：R1（`park=1`、4 项 `P-PERF` 关闭）开机 `max_queue_us=48.5 ms`、`slow_lines=36`、`launchd -> Dismiss=26.90 s`；R2（`park=0`、4 项开启）`max_queue_us=5.6 ms`、`slow_lines=6`、`launchd -> Dismiss=32.53 s`；R3（`park=1`、4 项开启）`launchd -> Dismiss=23.25 s`、`commits=1718`，但仍残留 `max_queue_us=52.6 ms` 尖峰。

Wave 24 内核 `53f78beb` 修复 `park_heavy_set()` 6 核不驱逐突发逻辑，将 `adreno8_governor=1`、`fb_relbuf=1`、`fb_framephase=1`、`launch_boost=1` 设为默认开启，并校准 `gpu_tl=1` 休眠后 `gx w:` 计数与可选 `gemnoc_qos=1`。Wave 25 K90 两轮实测确认两项结论：

| 轮次（`c6f9206f`，`modem=3`） | `gemnoc_qos` 读数 | 开机 `tl: mt` `max_queue_us` | 滚动 `tl: Rs` `>=13 ms` | GBIF `ram m0/m1` 峰值 | 结论 |
|---|---|---:|---:|---|---|
| Wave 25 R1（默认 `gemnoc_qos=0`） | `ports=13 match=05 diff=08 gpu=0/3` | `4,339 us`（`-91%`） | `9/15`（最大 `16.8 ms`） | `10.6M～16.8M` | 空闲回落 `0x35`，`gx w:` 与目标频率一致 |
| Wave 25 R2（`gemnoc_qos=1`） | `ports=13 match=13 diff=00 gpu=3/3` | `3,411 us`（`-93%`） | `10/14`（最大 `27.3 ms`） | `8.3M～16.4M` | 13/13 静态 QoS 保持但未消除双通道 GBIF 停顿 |

静态 `gem_noc` `MAINCTL_LO` QoS 编程已证伪为独立消停手段，`gemnoc_qos` 维持默认 `0`（按需开启），后续继续针对活跃射频下双通道 GBIF `M0`/`M1` 同步内存停顿定位根因。

### 4.5 Wave 26A～26B DDR 频点、硬件对等参数证伪与 AXI 写保持定位

为进一步区分双通道 GBIF `14～18 ms` 活跃射频停顿来源，Wave 26A 与 Wave 26B（`31d5958a`）完成两组控制变量实测：

| 实验阶段（`modem=3`，30 s 滚动） | 变量配置 | 停顿与计数结果 | 排除／定位结论 |
|---|---|---|---|
| Wave 26A Step A | 固定 DDR `3187`／`4224`／`4761 MHz` | 三档均出现 `11～16` 次 `>=13 ms` 停顿，`soc_sleep` 全为 `0`，`M0/xo` 随 `SH0` 线性缩放（`643`/`814`/`924 cyc/us`） | 排除 DDR RF 共存切频与 DDR LPM |
| Wave 26B Step B R1（基线） | `ddr_acv=0`、`cb0_actlr=0`、`gmu_ab=0` | `tl: Rs 29` 条（`16 >=13 ms`，`26 ram>=1M`）；`ho_rd + ho_wr == M0_STALL` | 多数停顿 `99.6%～99.99%` 为 `CH0_HELD_OFF_WR_ALL` |
| Wave 26B Step B R2（组合） | `ddr_acv=1`、`cb0_actlr=0x32b`、`gmu_ab=1` | 三项均确认生效（`acv=0/62/0`、`0x32b`、`HFI_VALUE_GMU_AB_VOTE=1`），仍出现 `19/25` 次 `>=13 ms` | 排除 `ACV`/`CB0 ACTLR`/`GMU AB` 独立消停，维持默认关闭 |

`ho` 拆分计数精确到单周期证明 `ho_rd + ho_wr == M0_STALL`，其中绝大多数活跃射频停顿（含 `ifpc=0` 场景如 `Rs 8213`：`ram 14,653,645`、`ho 1,169/14,652,476`）几乎全部来自 `CH0_HELD_OFF_WR_ALL`（AXI 写通道保持），其余 `ifpc=0` 批次呈约 55%/45% 读写并存保持。

### 4.6 Wave 27～32 基带／IPA 共存边界收口与 `launch_boost` P0 竞态修复

Wave 27 对 `annibale_modem*`、`annibale_ipa*`、`AnnibaleBaseband.cpp`、`annibale_llcc.c`、`annibale_ddr.c` 与 `w6c-drx`/`w26b` 原始日志的只读审计排除了全部内核基带／IPA／`CommCenter` 软件路径：MPSS 交接后已撤销全部 5 项代理投票（`cx.lvl`/`mss.lvl`/`CE0`/`SH0`/`MC0`），`ipa_data=1` 在 `DMS LPM=1` 下停顿为 `0/5,325` 且运行期无周期轮询，`QMI_NAS_SIG_INFO_IND (0x51)` 仅在 DRX 唤醒起点偶发出现。由此确认该 `1.280 s` 周期 `14～18 ms` AXI 保持属于 SM8750 MPSS 自主射频共存硬件边界，仅保留实卡在网（`nas_reg=1`）对比无卡应急 LTE（`nas_reg=2`）的人工复核。

在默认开启 `launch_boost=1` 与 `cpufreq_park=1` 的 Wave 31 K90 验证中，CPU 2 在 `sched_prim.c:3053`（`thread_invoke`）触发断言 panic：单簇分支的 `annibale_thread_launch_place()` 在 `thread_run_queue_remove()` 返回 `FALSE` 且 `TH_RUN` 置位时仍修改了 `thread->bound_processor`，与远端核芯 `thread_select()`／`handoff` 窗口产生竞态。

Wave 32 内核 `74e53185` 对齐 XNU `sched_vm_group` 语义，仅在 `removed == TRUE` 或严格静止的 `TH_WAIT` 状态下写入 `bound_processor`，并在 `test-annibale-launch-boost.py` 补充 9 组 ASan+UBSan 与 XNU 12377 `arm64` 编译回归；Wave 32 K90 纯默认启动连续启动多应用与滑动复测零 panic、零崩溃、零 GPU／APFS 错误，空闲回落 `cpufreq_parked=0x35`。

### 4.7 iDroid v0.13.0 图形与显示对照

[离线验证](../analysis/2026-12-27-idroid-reference-review.md#9-k90-离线实现与验收范围2026-12-28)和 [K90 对照](../analysis/2026-12-27-idroid-reference-review.md#10-k90-真机对照2026-12-28)覆盖界面滑动、设置启动打断、片上渲染、临时颜色附件、视频合成和管线清理。未对齐纹理继续按逻辑分配和内核页尾判定，符合条件时交给驱动选择渲染模式。双 BGRA 的 `fb_planes=1` 已验证图层独立更新和切回单层，默认策略需结合实屏和静态功耗决定。相机服务的内存超限另查退出原因与资源占用。

[缩放与预热改动](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/commit/d1150aaf8713325f1edd843ca12243d4b26262b1)已合入内核仓，仍需同温度复测滚动，并复验跨开机写入和控制中心首次开合。见 [G55～G57](../backlog/graphics.md#2-显示完成与性能)。

## 5. 明确排除项与原因

与 [iDroid 参考对照 §6](../analysis/2026-12-27-idroid-reference-review.md#6-不建议照搬的部分) 保持一致，以下四类机制在本波与后续批次均明确排除，不得合入任何子模块。

| 排除类别 | `tiann/iDroid` 来源位置 | 不采用的原因 |
|---|---|---|
| 高通闭源 Vulkan 编译器与驱动绕过 | `docs/gpu/adreno-*.md`、FlexRender 双 subpass 绕过 | K90 使用开源 Mesa `ir3` 后端，不依赖 Android 闭源 Vulkan 驱动，相关编译器缺陷路径不存在 |
| `dyld_shared_cache` 大规模机器码补丁 | `tools/fwprep/cache.go` | 本项目持有真 XNU 内核与硬件驱动，且 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定) 禁止掩盖框架缺陷；只参考其注释揭示的苹果底层行为，不移植机器码补丁 |
| Objective-C UI／状态栏／传感器方法交换 | `guest/panel/StatusBar.m`、`guest/panel/Motion.m` | 违反 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定) 的禁用条款；K90 已通过原生内核 HID、SPU 与帧缓冲路径实现对应能力 |
| 蜂窝假状态栏、模拟定位与音频替身桥 | Android 侧蜂窝覆盖、定位桥接与音频替身插件 | K90 已运行原生 5G 基带（`P13`）、卫星定位（`P14`）与硬件音频／触觉驱动，无需桥接替身 |

## 6. 批次交付与验收门禁

1. **分批小步审阅**：每条主线完成可独立验证的阶段产出后，提交独立审阅核对净室合规性、代码行数（≤1200 行）、隐私零泄露与边界条件，禁止跨主线无协调修改同一共享文件。
2. **强制离线与宿主校验**：顶层文档改动提交前必须通过 `python3 tools/unwrap_md.py --check` 与全量 `python3 tools/check-docs.py`；新增 Python／C／Go 工具或驱动改动必须附带宿主回归测试并通过 `python3 tools/run-host-tests.py`（或对应编译／ASan+UBSan 测试）。
3. **真机回归与问题同步**：涉及内核、图形、多媒体与外设的改动合入后，须在 K90 真机核对运行态稳定性巡检三项（核心进程无重启循环、GPU 未停转、无整屏闪烁），并将验证结果同步回本文、[体验与性能问题清单](../backlog/experience-and-performance.md)与对应 GitHub Issue。
