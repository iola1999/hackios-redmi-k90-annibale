# 待办与候选

这里集中项目尚未完成的实现、验证和研究事项，供后续选择任务。2026-11-12 首次整理，2026-11-27 同步批 1～批 10 实测更新；原分析、实测和已完成结果继续保留在来源文档。项目概况见[进度表](../plan/2026-10-23-tracking.md)，文档分类见[文档入口](../README.md)。

先查[体验与性能问题清单](experience-and-performance.md)中的现行状态、原场景验收和关闭结论，再按[当前修复与验收计划](../plan/2026-12-03-issue-fix-sweep.md)选择任务。[12 月原根因复核](../analysis/2026-12-02-rca-review.md)保留当时的技术结论与实测范围。

## 1. 按主题选择

| 主题 | 内容 |
|---|---|
| [系统与持久化](system.md) | 刷新与异常恢复、应用卸载和前台切换、系统服务、数据保留 |
| [图形与显示](graphics.md) | 组件画面、AIR／Mesa、像素格式、显示完成、长帧与触摸 |
| [多媒体](multimedia.md) | Iris 解码、真实相机流、扬声器、麦克风、视频纹理与播放 |
| [外设与电源](platform.md) | 亮度、触觉、Wi-Fi、蓝牙、USB、休眠、温控与其他硬件 |
| [工程、构建与系统版本](engineering.md) | 干净构建、测试输入、补丁维护、着色器覆盖、版本评估与分发 |

每项列出当前边界、下一步与验收条件、来源。先按主题和依赖选择，再读来源中的实现与实测；编号用于引用，编号大小不表示优先级。S1～S8 沿用早期系统批次的编号。跨主题任务统一从[体验与性能问题清单](experience-and-performance.md)进入。

## 2. 当前排期与历史批次

| 批次 | 安排与结果 |
|---|---|
| 当前修复与验收 | [12 月修复与验收计划](../plan/2026-12-03-issue-fix-sweep.md)：分工与当前优先事项；问题状态和关闭结论见[体验与性能问题清单](experience-and-performance.md) |
| 批 28 图形、内存、电源与音视频（`b5r83`～`b5r86`） | [批 28 记录](../progress/2026-11-28-batch28-results.md)：`G6` 可清除纹理、`G14` 地图模式缩略图、`M4` Safari `'420v'` 带音频彩条播放与 `S11` `batteryintelligenced` 长期运行均已验收归档；`backboardd` `0xf1` 取消映射清零（`107.1 fps`）；`P2` 已解析 `HAL ID 51` 待跟进 `hapticd`，`P14` 待核查 `adsp.b25`/`SSCRPCD`，`G31` 保留同轮抓 trace |
| 天气渲染、BO 缓存与搜城延迟（批 27） | [批 27 记录](../progress/2026-11-28-batch27-weather-air-bo-cache.md)：`b5r83` 修复 `air_metal_render_create.inc` 误删 `path_conditional*` 并解决天气详情页与 10 日温标条全黑；合入 `0032` + `AnnibaleGPUMemory` 后详情滚动由 `25 fps` 提至 `97.1–109.4 fps`（余 `fb_dpu_scale=1`、`adreno8_inflight`、`0xf1` unmap 候选）。点选城市后的预报加载与组件无数据见 [S12 复核](../analysis/2026-12-01-rca-s12-weather-fairplay.md) |
| 性能、图形与传感器主线（批 7～批 10） | [批 7 用户可感知问题](../progress/2026-11-27-batch7-user-visible.md)、[批 8 性能归因](../progress/2026-11-27-batch8-opening.md)、[批 9 收官与批 10 开局](../progress/2026-11-27-batch9-opening.md) |
| 相机与多媒体（批 2～批 6 延续） | [多媒体设计](../analysis/2026-11-11-multimedia-root-causes-and-design.md)、[多媒体验证](../analysis/2026-11-11-multimedia-validation.md)、[批 6 进展](../progress/2026-11-26-batch6-stall-verdict.md) |
| 早期系统与硬件对齐方案（历史批次与设计蓝图） | [系统后续事项](../plan/2026-11-12-system-followup.md)、[性能与原生硬件对齐改造方案](../plan/2026-11-14-performance-and-native-alignment-plan.md)、[v0.2.0 后续批次](../plan/2026-11-16-followup.md) |
| 上游参考 | [12-27 iDroid 参考对照](../analysis/2026-12-27-idroid-reference-review.md)；[12-25 UniXNU 更新对照](../analysis/2026-12-25-unixnu-changelog-review.md)与 [NativeMetal 核查](../analysis/2026-12-25-unixnu-nativemetal.md)；[11-12 上游与同类项目对照](../analysis/2026-11-12-upstream-review.md)，包含 HakiOS、UniXNU、Pagani、Mesa 与 Mu-Silicium |

历史批次用于查找原始结果和回归条件。接续任务前核对现行状态、专题中的最新结果、运行载荷和修改范围。尚无本机结果的上游修复保持候选状态。

多媒体批次持续负责相机、视频硬解和音频，三项分别维护当前负责人、最近结果、阻塞与下一步。通用桌面、组件、多任务和显示性能由系统／图形批次负责；多媒体保留自身修复的截图回归，以及直接阻塞相机或视频的渲染契约工作。设备操作继续由唯一 device 成员串行执行，各项分析由所属批次推进。

## 3. 状态与维护

- 「进行中」：已有执行批次，接续前确认当前分工。
- 「实现完成、待验证」：代码或宿主检查已有结果，仍需完成条目所列验收。
- 「待研究／未实现」：还有契约、依赖或实现工作。
- 「候选／条件项」：先确认当前需求、是否复现或前置条件；需要用户选择的具体取舍写在条目中。
- 新的未完成事项按主题写入本目录。体验或性能问题使用所属专题的编号，在[问题清单](experience-and-performance.md)登记状态和验收范围；主题表与来源记录继续维护分析和验收结果。
- 选定任务后，复杂批次可在 `docs/plan/` 记录执行安排，并从这里链接过去。按[关闭标准](../plan/2026-12-03-issue-fix-sweep.md#11-问题清单与关闭标准)核验后才能移入归档。结果写入专题，重要进展更新进度表。
- 每次维护核对较新的源码与实测。旧镜像的缺失、旧审批和已完成步骤只保留必要结果与出处。

## 4. 本次整理范围

2026-11-27 复核了顶层 `docs/` 跟踪的 66 份 analysis、59 份 progress、20 份 plan 与 6 份 backlog 文档（连同开发指南、体验说明与备份说明共 155 份顶层 Markdown），结合批 1～批 10 的最新真机结果更新各专题表与已解决归档。操作手册中的常设检查步骤继续留在手册，历史观察仅在仍有明确复核价值时保留。
