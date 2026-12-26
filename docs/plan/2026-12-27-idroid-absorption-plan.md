# iDroid 参考项吸收计划与 120 Hz 流畅度专项（2026-12-27）

本文是 [iDroid 参考对照](../analysis/2026-12-27-idroid-reference-review.md) 的总执行跟踪计划，统一登记 Wave 5 十二条吸收主线（`I1`～`I12`）与 120 Hz 桌面滑动掉帧专项（`P-PERF`）的归属、目标落点、当前状态、验收门禁以及明确排除项。参考源为上游 [tiann/iDroid](https://github.com/tiann/iDroid)（`main` `1a7bdada`，iOS 27.2.1 `24B156`），本地对照克隆目录只以环境变量 `IDROID_DIR` 指代，不写入任何本机绝对路径。

## 1. 目标与边界

本计划只吸收对 REDMI K90（SM8750，iOS 26.6.2 / `23G90`）有直接价值的工程机制、苹果原生框架契约与测试工具，所有实现严格遵守以下红线：

- **净室编写与许可合规**：只参考 `tiann/iDroid` 文档、协议契约与测试矩阵，全部代码、脚本与文档按本项目许可证独立重写，不将 GPLv3 源码直接并入 MIT 或内核子模块文件。
- **遵循原生对齐约束**：所有系统与图形问题在 XNU 内核、驱动、Mesa AIR/ir3 或构建层补齐底层能力，遵守 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守)，不引入表象绕过。
- **隐私与体量红线**：单代码文件控制在 1200 行以内（[AGENTS.md §2](../../AGENTS.md#2-代码行数约定必须遵守)），文档与脚本零本机路径与敏感设备值（[AGENTS.md §3](../../AGENTS.md#3-隐私信息提交约束必须遵守)），全仓检索遵守 [AGENTS.md §8](../../AGENTS.md#8-检索与大目录访问禁令必须遵守)。

## 2. 状态定义

- `✅ 已完成`：改动已合入工作树、通过独立审阅与全部离线／宿主校验（需要真机验收的项单独注明真机状态）。
- `🔍 待验证/进行中`：已启动调研或实现，或已合入代码待真机实测收敛。
- `⚠️ 有风险/需注意`：存在跨仓共享文件协调、平台硬件限制或待确认的边界条件。
- `❌ 跳过/排除`：经评估与 K90 架构或仓库规则冲突，明确不采用。

## 3. 吸收主线总表（I1–I12）

各主线对应的详细背景与源码对照见 [iDroid 参考对照](../analysis/2026-12-27-idroid-reference-review.md)，下表按主线跟踪执行进度与验收门禁。

| 主线 | 参考章节 | 关联问题 | 目标与主要落点 | 状态 | 提交与验收门禁 |
|---|---|---|---|---|---|
| I1 | 对照 §2.1 | G15、G29 | `annibalemetal_prewarm.inc` 增加 `current`/`quarantine` 崩溃隔离、内容寻址 `blobs/` 去重与 128/96 MiB LRU 裁剪、前台编译队列避让、窄化着色器缓存失效键 | 🔍 待验证/进行中 | 宿主 ASan/UBSan 测试通过；真机连续重启预热零重复崩溃 |
| I2 | 对照 §2.2、§2.3 | G2、G27、G31、G37、G38、G48、U5 | `air_entry.inc`/`air_metal_compute.inc` 增加 compute `threadgroup` 并行清零与 barrier；核查 `MTLLoadActionDontCare` 首次自读返回 0、scissor 并集收窄 GMEM `renderArea`、GLES 边角与 `CA_VIBRANT_CLAMP_LIMIT=1`；补齐 Metal 像素自检矩阵与 `G31` `surface-cache.html` | 🔍 待验证/进行中 | 宿主编译与像素回归通过；真机验证 `G31`/`G37`/`G38` 回归与帧耗时变化 |
| I3 | 对照 §3.1、§3.3 | M10、P17、P26、G28、#34 | 原生 `/System/Library/VideoEncoders/H264H7.videoencoder` 封装 Iris H.264 编码器；补齐接收端 4 项编码契约；录像建会话期捕获池扩容（6→18/32 帧）、预览迟到帧跳过与 60 fps `AverageNonDroppableFrameRate` 协商；记录无线 CarPlay iAP2 握手契约 | 🔍 待验证/进行中 | 宿主测试与编译通过；真机验证相机录像、AirPlay 镜像与 `avconferenced` 按需加载 |
| I4 | 对照 §3.2 | P14、P19、G8 | 显示侧接入 `IOMobileFramebufferSetMatrix`（selector 55）到 SM8750 DPU 12.0 硬件 PCC；传感器侧接入前置色温传感器（`xiaomi.sensor.front_cct*`）与 Planckian/日光 xy→XYZ 转换及 `ALSSensorType = 9` 上报 | 🔍 待验证/进行中 | 双端宿主与 ASan/UBSan 测试通过；真机验证原彩显示与夜览硬件矩阵切换 |
| I5 | 对照 §3.4 | S7、ENG-16、P22、P23、G29 | 实现自适应帧相位 `FramePhase`（32 帧窗、倒数第 2 慢加 p90-p10 余量、每 8 帧限幅 `period/12` 调整，通过可选 `sysctl` 控开关）与有界冷启动大核提速 `launch_boost`（上限 1500 ms，到期／挂起清除且 `fork`/`pthread_create` 不继承） | 🔍 待验证/进行中 | ASan/UBSan 宿主测试通过；真机验证与 `cpufreq_park=1` 共存且待机功耗不回退 |
| I6 | 对照 §3.5 | S11、P23、X3、ENG-28 | 对照 `mkjobs.py` 核查无 SEP 崩溃循环守护进程（`lskdd`、`fairplayd.*` 残留 `MachServices`、`fileindexerd`、`accessibility.heard`）；审计 `memorystatus_control` 与 `kIdleExit` 后台 `.appex` 回收策略（并与麦克风空闲唤醒修复衔接） | 🔍 待验证/进行中 | 宿主测试通过；真机核对熄屏唤醒源、开机等待时间与后台重启计数 |
| I7 | 对照 §4.2 | UX-15 | `annibale-settingsd` 与 `AnnibaleControl.app` 增加一键导出脱敏诊断包（自动剔除序列号、IMEI、SSID、MAC、内网地址与本机路径）；实现 `tools/ipa-preflight.py` 并接入安装流程，拦截路径穿越、符号链接逃逸与加密 IPA | 🔍 待验证/进行中 | 宿主隐私脱敏与 IPA 样本测试全过；真机验证一键导出包内容与脱敏结果 |
| I8 | 对照 §5 | P22、G27、ENG-19 | 新增主机工程工具集与单测：`tools/k90auto/triage-log.py`（日志单屏聚类）、`tools/k90auto/bench-compare.py`（`BASE HEAD HEAD BASE` 抗温控交替对比）、`tools/k90auto/frame-gaps.py`（≥50 ms/≥100 ms/P95 长帧分析）与 `tools/release/source-terms.py`（第三方许可扫描） | ✅ 已完成 | 提交 `dc56b5a`；6/6 宿主测试通过，文档与隐私检查零问题 |
| I9 | 对照 §5 | S1、S2、S9、S18、S35、G48–G50 | 建立 `tools/abi/` Mac 原生 XNU 对照回归框架（`@ key: value` 输出与双向 `deviations.txt` 校验），首批覆盖 APFS 写路径与 `AnnibaleMetal`；建立 `docs/contracts/numbers.toml` 与 `tools/check-contracts.py` 集中登记 `kern.annibale.*`、自定义 IOKit selector、`notifyd` 通道与 NVRAM 键 | 🔍 待验证/进行中 | 宿主校验器与首批探针回归通过；双向偏差校验可检出新增回归与过期登记 |
| I10 | 对照 §4.1、§4.2 | ENG-01 | 净室纯 Go 零外部依赖制备工具 `tools/k90prep/`（HTTP Range 续传、校验、IPSW/AEA 与固件合成，与 `assemble.py` 并行共存）；轻量无 Gradle 的 Android root 双系统伴侣骨架 `tools/android-companion/` 及双系统共享交换／`NSFileProviderExtension` 设计稿 | 🔍 待验证/进行中 | `go test ./...` 与离线合成校验通过；不破坏既有 `tools/release/assemble.py` 流程 |
| I11 | 对照 §3.6 | S8、P5、P25 | 整理外接键盘、鼠标、游戏手柄与手写笔的 `IOHID` 契约头、宿主测试与设计文档（对齐 S8 原生 USB 与 P5 蓝牙）；并完成 `P25` `loader_06d_usb_hotplug.inc` 在 `xnuloader` 的接入 | 🔍 待验证/进行中 | 宿主契约测试与 `xnuloader` 编译通过；真机验证开机后插线枚举 |
| I12 | 对照 §4.2、§5 | ENG-12、ENG-17 | 维护本总计划、[已知问题清单](../../KNOWN-ISSUES.md)、只读 CI 提示词模板（[Issue 分诊](../../.github/prompts/issue-triage.md)、[PR 审查](../../.github/prompts/pr-review.md)）、双语发布页构建器（`tools/build-site.py`、`site/`、`tools/tests/test-build-site.py`）与 [iOS 27 前瞻记录](../analysis/2026-12-27-ios27-forward-notes.md) | ✅ 已完成 | `tools/check-docs.py`、`tools/unwrap_md.py --check` 与 `tools/run-host-tests.py build-site` 全部通过，待提交入库 |

## 4. 120 Hz 桌面滑动掉帧专项（P-PERF）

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

采集命令统一使用 `ui-fps.py --scenes desktop,settings --swipe-rounds 3`，同轮采集 `fb_overlay=2`（`P99` 与 `J<n>`）、`kern.annibale.thermal_sources`、`kern.annibale.cpufreq` 及逐帧 `SwapBegin -> GPU submit -> GPU done -> DPU flush -> TE latch` 日志，供三路逐帧归因。

| 轮次与配置 | 场景 | `moving fps` | `p50 (ms)` | `p95 (ms)` | `p99 (ms)` | `over_16ms` | `over_50ms` | `touch_to_latch_p50 (ms)` | 状态 |
|---|---|---|---|---|---|---|---|---|---|
| 基线默认（`adreno8_governor=0`, `fb_relbuf=0`） | desktop / settings | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 🔍 待真机实测 |
| A/B 组（`adreno8_governor=1`, `fb_relbuf=1`） | desktop / settings | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 🔍 待真机实测 |
| P-PERF 修复后复测 | desktop / settings | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 待填 | 🔍 待真机实测 |

## 5. 明确排除项与原因

与 [iDroid 参考对照 §6](../analysis/2026-12-27-idroid-reference-review.md#6-不建议照搬的部分) 保持一致，以下四类机制在本波与后续批次均明确排除，不得合入任何子模块。

| 排除类别 | `tiann/iDroid` 来源位置 | 不采用的原因 |
|---|---|---|
| 高通闭源 Vulkan 编译器与驱动绕过 | `docs/gpu/adreno-*.md`、FlexRender 双 subpass 绕过 | K90 使用开源 Mesa `ir3` 后端，不依赖 Android 闭源 Vulkan 驱动，相关编译器缺陷路径不存在 |
| `dyld_shared_cache` 大规模机器码补丁 | `tools/fwprep/cache.go` | 本项目持有真 XNU 内核与硬件驱动，且 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守) 禁止掩盖框架缺陷；只参考其注释揭示的苹果底层行为，不移植机器码补丁 |
| Objective-C UI／状态栏／传感器方法交换 | `guest/panel/StatusBar.m`、`guest/panel/Motion.m` | 违反 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守) 的禁用条款；K90 已通过原生内核 HID、SPU 与帧缓冲路径实现对应能力 |
| 蜂窝假状态栏、模拟定位与音频替身桥 | Android 侧蜂窝覆盖、定位桥接与音频替身插件 | K90 已运行原生 5G 基带（`P13`）、卫星定位（`P14`）与硬件音频／触觉驱动，无需桥接替身 |

## 6. 批次交付与验收门禁

1. **分批小步审阅**：每条主线完成可独立验证的阶段产出后，提交独立审阅核对净室合规性、代码行数（≤1200 行）、隐私零泄露与边界条件，禁止跨主线无协调修改同一共享文件。
2. **强制离线与宿主校验**：顶层文档改动提交前必须通过 `python3 tools/unwrap_md.py --check` 与全量 `python3 tools/check-docs.py`；新增 Python／C／Go 工具或驱动改动必须附带宿主回归测试并通过 `python3 tools/run-host-tests.py`（或对应编译／ASan+UBSan 测试）。
3. **真机回归与问题同步**：涉及内核、图形、多媒体与外设的改动合入后，须在 K90 真机核对运行态稳定性巡检三项（核心进程无重启循环、GPU 未停转、无整屏闪烁），并将验证结果同步回本文、[体验与性能问题清单](../backlog/experience-and-performance.md)与对应 GitHub Issue。
