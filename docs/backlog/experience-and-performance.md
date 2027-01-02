# 体验与性能问题清单

本清单按仓库问题编号跟踪用户可见的功能、稳定性和性能问题。各行附有专题或原始反馈链接。确认同一根因后，在同一问题下分别记录各场景的来源和验收条件。修复、原场景和回归验证按[关闭标准](../plan/2026-12-03-issue-fix-sweep.md#11-问题清单与关闭标准)核对。

「待复核归档」仅安排查阅既有修复、分支沿革与验收记录。核对完成前不安排开发或真机复测。已有记录覆盖原场景的直接归档；同一问题仍有残余时，只给未解决的范围保留待办。

## 1. 图形、显示与触控

| 编号 | 问题 | 状态 |
| --- | --- | --- |
| [G58](graphics.md#1-渲染与资源契约) | iGhostVT 1.7.7（480）启动退出。K90 通过背景绘制和应用启动复测，原栈的触发输入待确认 | 待验收 |
| [G59](graphics.md#2-显示完成与性能) | [#100](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/100) 抖音滑动与评论区掉帧。双 BGRA 合成已改为单次行写入；2027-01-02（`095790bf`／`3906ff2`／`aceebc2`）离线补齐 Iris 异步 B 帧显示序（`DECODE_ORDER_OUTPUT=0`）、AV1 分隔符顺序、Metal 三平面 I420／`A8Unorm` 绑定与 Mesa `0052` `FD_CACHE_FLUSH_TS` 序号回收 | 待验收 |
| [G37](graphics.md) | 王者荣耀对局地面缺失、顶点缓冲泄漏（8192 句柄耗尽闪退）与灵动岛回读掉帧已修复（`g37g` 全图 120 fps），并补齐 PVRTC 解码；Wave 4（`7fcca1fb`／`a462381`）合入上传与拷贝同步修复，Wave 5 Track I2（`297dcecc`／`7284154`）补齐驱动契约，余对局静态场景实屏回归 | 待验收 |
| [G38](graphics.md) | 多任务界面横屏应用卡片四角半透明遮罩：Wave 4（`63478223`）修复旋转纹理视图，待 K90 多任务切换回归 | 待验收 |
| [G41](graphics.md#3-已解决归档) | 从相册选照片设为墙纸：完整流程与 Wave 23 K90 墙纸自定义全彩渲染均通过，与 G43 一并归档 | 已归档 |
| [G43](graphics.md#3-已解决归档) | 照片内容分析触发 GPU SMMU 权限故障：Wave 4（`7fcca1fb`）修复防护 TLB 与队列排空，Wave 23 K90 墙纸自定义零 `gpu SMMU fault 0x8`，与 G41 一并归档 | 已归档 |
| [G44](graphics.md#3-已解决归档) | 原神进入场景后白屏：绑定语义已按原生修复，G45 验证轮错误清零，已归档 | 已归档 |
| [G45](graphics.md#3-已解决归档) | 原神 ir3 `uclz` 中止：后端补丁真机验证通过，原神进入可操作场景，已归档 | 已归档 |
| [G46](graphics.md#3-已解决归档) | 原神 3D 场景残余渲染缺陷：varying linkage 错位根因已修复，g51linkfix 轮真机画面全部正确，已归档 | 已归档 |
| [G47](graphics.md#1-渲染与资源契约) | 原神开启兼容模式后画面冻结：compare 采样根因已修并真机验证；对话框确认按钮合成触摸不生效，开启后回归未做 | 修复中 |
| [G48](graphics.md#1-渲染与资源契约) | OpenGL ES 颜色输出丢失 `yInvert`，导致星露谷、植物大战僵尸横屏画面与网易云自绘歌词层上下镜像；`g48t7` 轮网易云播放页与 GLES 无深度/带深度探针通过，星露谷与植物大战僵尸因未安装待验收 | 待验收 |
| [G49](graphics.md#1-渲染与资源契约) | 8／16 位整数顶点格式：Wave 22 K90 `metal_drv_test --draw-attrib` `0 of 64 words differ` 且天气前后台正常，余按需核对 Apple 地图路线 | 待验收 |
| [G50](graphics.md#1-渲染与资源契约) | 跨线程等待未提交的命令缓冲会丢弃其工作和完成回调，已改为原生的阻塞语义并通过宿主测试；K90 触发场景未核实 | 待验收 |
| [G51](graphics.md#3-已解决归档) | [#70](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/70) 半屏视频白闪。抖音半屏与全屏复测通过，原反馈者在 v0.3.8-bb.1 复测抖音和红果半小时未再闪屏 | 已归档 |
| [G52](graphics.md#3-已解决归档) | [#71](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/71) 顶层 `c0b5d8b` 将 `PosterBoard` 迁至 `LaunchAngels` 消除重复黑色视图，合入 `0ab1744a`/`58e9c59`/`2461816` 视图别名与单面深度／模板掩码；Wave 15 `metal-contracts-probe` 8/8 通过，Wave 21 K90 锁屏编辑器全彩渲染正常（108/120 FPS、零 GPU 故障），GH `#71` 已关闭 | 已归档 |
| [G53](graphics.md#3-已解决归档) | [#76](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/76) 半屏视频遮挡评论标题。两层 BGRA 组合已在 K90 展开、滚动、收起评论复验 | 已归档 |
| [G54](graphics.md#1-渲染与资源契约) | [#78](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/78)、[#84](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/84) 中央竖缝。整幅缩放引入[横带和上下不同步](../analysis/2026-12-01-rca-s7-dpu-scale-vsync.md#1012-主屏横滑时出现横带上下部分移动不同步2026-12-30)，主干已恢复双路缩放 | 暂停，待现场观察 |
| [G55](graphics.md#2-显示完成与性能) | 双 BGRA 硬件合成已验证图层更新和锁存，待实拍缩放边缘及核对静态功耗 | 待验收 |
| [G56](graphics.md#2-显示完成与性能) | 桌面空闲时相机服务反复建管线（[#103](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/103)），[单次回收后进程能在降档后存活，自动回收仍受预热时序影响](../analysis/2026-12-27-idroid-reference-review.md#106-重复启动的相机服务)；[#111](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/111) 预热缓存并发清理竞态已修复（`095790bf`）并通过 ASan／TSan 宿主验证 | 排查中 |
| [G57](graphics.md#2-显示完成与性能) | [#104](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/104) 预热文件重复写入与绘制统计开销已降低；2027-01-02（`095790bf`／`3906ff2`）离线合入 `8 MiB` 栈异步 PSO 线程池与 Mesa `0052`/`0055` 编译与围栏回收修复，控制中心首次下拉合成前主线程耗时待真机拆分 | 待验收 |
| [G42](graphics.md#3-已解决归档) | 从桌面打开设置或 PiliPlus 后画面变白、上滑手势时变暗：已关闭 EDR 余量修复，`reuse-edroff` 轮桌面与应用帧亮度一致；恢复 EDR 的逐帧同步亮度契约见 P19 | 已归档 |
| [G40](graphics.md#3-已解决归档) | PiliPlus 播放入口 ES3 context 失败与 media_kit 强解包闪退已修复；`g40p6` 播放、音频计数、暂停恢复和退出通过，无新增 `Runner` 崩溃 | 已归档 |
| [G39](graphics.md#3-已解决归档) | [PiliPlus 文字与图标空白](../analysis/2026-12-14-rca-g39-impeller-binning.md)已在默认硬件分箱下修复。 | 已归档 |
| [G36](graphics.md#3-已解决归档) | M2Scaler 将接近白色的像素或不透明 Alpha 转为 0。K90 双平面和单平面回归已通过 | 已归档 |
| [G2](graphics.md) | 大画布双附件、4× MSAA、格式 94 玻璃材质及单级线性采样修复已验收；Wave 5 Track I2（`297dcecc`／`7284154`）补齐 `DontCare` 与 `fbfetch` 契约，整数附件按实际消费者验收 | 条件待办 |
| [G3](graphics.md) | Mesa `0018` 修复两类误编译；宿主 16/16，两轮 A830 像素匹配 | 已归档 |
| [G7](graphics.md) | 已覆盖的 tile 样本有宿主结果。余 13 个 Apple4+ 模块待 Tile RenderPipeline 与实际消费者可用 | 条件待办 |
| [G18](graphics.md) | 后摄预览恢复，返回后打开设置的 104 个连续交换帧中未见横带。冷开及相机返回后的实屏瞬态待验。通知中心盖板场景另在 `b5r59` 通过 | 待验收 |
| [G28](graphics.md) | 采集线程实时策略与独立实时预览辅助线程池（`c5342adc`/`c9cdf16`）落地；Wave 22 K90 `PREVIEW_TRACE_TRIGGER` 118 帧 `render_ms` `p50=4.44 / max=5.92`，余照片分析与高热长连拍复核 | 待验收 |
| [G31](graphics.md) | Safari 八标签概览实测 10 张 BGRA 全图 Alpha 为 255；Wave 5 Track I2（`52c9c03`）新增 `surface-cache.html` 回归用例，历史格栅待同帧实屏复核 | 待验收 |
| [G33](graphics.md) | `8b7953f6` 的等待后回收已过宿主。普通负载下 40 MiB GPU 写入回读通过。`s2d` 高占用场景仍待验 | 待验收 |
| [G34](graphics.md) | 23G90 已通过归零、父子计数与注销回归。小组件已采进程和全局读数，RenderBox 池内回收时间待测 | 待验收 |
| [S7](graphics.md) | 合成节拍已对齐面板，零拷贝扫描输出已启用，翻页常规段 119.5～120.0 fps；Wave 27A～32（`4c88e4f6`/`44df1c2`）实测原彩／夜览驱动 `266` 次 DPU `DSPP_{0,1}` 硬件 PCC 写入（`pcc=0x1,0x1`）并将 `fb_pcc` 默认开启（纯默认启动 `mode=1 ready=1 dspp=0x3`），余 HBM 与硬件 DCS 渐变验收 | 待验收 |
| [G10](graphics.md) | 1216×1536 的 Clear／Load 已取得独立 pass 时间，整图像素符合预期。原页面的长帧归属待验 | 待验收 |
| [G11](graphics.md) | GPU 挂起判据（真机自然挂起观察） | 待验收 |
| [G12](graphics.md) | 当前画布同龄对照已完成，可选画布待目标尺寸；资源库掉帧见 G27 | 条件待办 |
| [G27](graphics.md) | 四线程未减少资源库三拍，融合缩放在宿主更慢。保留行绘制定时用于下一候选对照 | 待验收 |
| [G29](graphics.md) | Wave 24（`53f78beb`）使开机 `max_queue_us` 降至 `3.4～4.3 ms`；Wave 32（`74e53185`）修复 `annibale_thread_launch_place()` `bound_processor` 竞态（`sched_prim.c:3053`），K90 默认 `launch_boost=1` + `cpufreq_park=1` 零 panic；Wave 26A～27 排除全部软件路径，将活跃射频 `1.280 s` `CH0_HELD_OFF_WR_ALL` 停顿收口为 SM8750 MPSS 硬件共存边界（仅余实卡 `nas_reg=1` 人工复核） | 待验收 |
| [G35](graphics.md) | 键盘拖动最长交帧间隔为 233.8 ms，输入继续到达。工作队列锁与单帧的因果关系待核对 | 待验收 |
| [G6](graphics.md) | 可清除纹理状态、清空重建和像素读回已通过 | 已归档 |
| [G14](graphics.md) | 地图四模式缩略图恢复，`SnapshotService` 无绘制失败 | 已归档 |
| [G32](graphics.md) | 天气详情页、10 日温标条与 `N3Oc3mtc4nlnlnl` 全黑；批 27 真机通过 | 已归档 |
| [S6](graphics.md) | 格式 94 三条原生路径通过；其他 XR 布局按需另验 | 已归档 |
| [G8](graphics.md) | IOMFB selector 74／18／78／88 已验收；其余色彩接口按消费者另立 | 已归档 |
| [G9](graphics.md) | Goodix 活跃采样已恢复；仅余端到端长帧与触摸至实屏延迟 | 待验收 |
| [G15](graphics.md) | NIR 缓存跨重启复用与真机耗时通过；剩余锁和预热竞争归 G29 | 已归档 |
| [G30](graphics.md) | 优先级与基础恢复已验；Wave 22 K90 `gpu_recover=1 --hang-test` 触发 strike 1/2 后完整恢复，新客户端 7/7 通过并干净退回 loader，余多客户端并发隔离复核 | 待验收 |
| [G5](graphics.md) | 自动解锁的图标遮挡竞态已修；仅余手动上滑与冷缓存恢复时长 | 待验收 |
| [G25](graphics.md) | 「照片」图库网格缩略图，真机 82/82 正常显示 | 已归档 |
| [G26](graphics.md) | 原城市级缩放抽查的 11 处建筑足迹均为非黑，前台约 6 分钟无停转或闪退 | 已归档 |
| [G13](graphics.md) | `setScissorRects:count:` 已修复，原局部重绘场景无残留 | 已归档 |
| [G21](graphics.md) | 已核实物理输出 `1156×2510` 和逻辑画布 `1206×2622` | 已归档 |
| [G4](graphics.md) | 布尔 shuffle 已修并通过宿主；其余仅有新着色器、超大 SSBO 或 Mesa 升级时核对 | 条件待办 |
| [G16](graphics.md) | 23G90 Metal 桌面未见 `is_ready` / `GLESContext` / `EAGLServer` 消费者；版本变化后按需检查 | 已归档 |
| [S7（阶段 2）](graphics.md) | 真机 15,840 帧全部满高，已完成该负载下的按高度局部更新评估。硬件 vsync 仍待验收 | 阶段已归档 |
| [S7（显示像素格式切换）](graphics.md) | 真机七步通过双向格式切换、同格式重复和双缓冲局部更新 | 已验收 |
| [G11（代码与宿主验证）](graphics.md) | GPU 挂起诊断与 GX 掉电守卫已合入，宿主及日常真机回归通过。自然挂起的首因仍待核实 | 阶段已归档 |

## 2. 媒体、音频与相机

| 编号 | 问题 | 状态 |
| --- | --- | --- |
| [M1](multimedia.md) | 应用播放兼容与硬解会话恢复 | 待验收 |
| [M2](multimedia.md) | 持续流、DMA 和后摄亮度循环已有验收。仅余前摄有效照度阶跃及停流复验 | 待验收 |
| [M26](multimedia.md#1-当前验证) | [#101](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/101) 微信视频通话画面倒置与扫码取景不稳。锁焦与重复纹理置信度已在宿主验证，2027-01-02 离线修正 `MiniM2Scaler` `FlipV`/`FlipH` 位序（`095790bf`）并对齐 `CPUFAMILY_ARM_COLL`（`13865b09`） | 待验收 |
| [M27](multimedia.md#1-当前验证) | [#95](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/95)、[#117](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/117) 通话上行、微信语音输出与听筒最低音量。2027-01-02（`13865b09`／`aceebc2`）离线补齐 `OBJECT_RECEIVER` `HAC_ELEMENT=5`、VPIO 参考环回、双输出流 `500 ms` 持锁仲裁与听筒 `+12 dB` 数字衰减（ASan／TSan 宿主通过） | 待验收 |
| [M24](multimedia.md#1-当前验证) | 抖音扫一扫取景黑屏。2027-01-02（`13865b09`／`aceebc2`）离线剥离 `V57` 相机 `MultiCamSupported` 并对齐非 SME `CPUFAMILY_ARM_COLL` | 待验收 |
| [M25](multimedia.md#1-当前验证) | [#88](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/88) 抖音登录刷脸闪退。2027-01-02（`13865b09`／`aceebc2`）离线对齐 `CPUFAMILY_ARM_COLL`、`MultiCamSupported` 剥离与 `FaceDetectionEnabled`／`kFigFaceDetectionMetadataArray` | 待验收 |
| [M22](multimedia.md#1-当前验证) | [#72](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/72) 用户态 `58e9c59` 修复 Bayer 边界色度与内存不足回退，GH `#72` 已关闭；余系统相机前后摄切换与音画同步复核 | 待验收 |
| [M23](multimedia.md#3-已解决归档) | [#77](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/77) 用户态 `fc3c675` 补齐 `iris_sps_geometry_ok()` 前置准入与多数组 `hvcC` 解析，Wave 14 K90 `FormatSwitch` 18/18 `W12SW` 通过 `check.py`（`verified=96`），GH `#77` 已关闭 | 已归档 |
| [M18](multimedia.md) | 切换前摄后桌面与相机进程重启 | 待验收 |
| [M18（相机停止计数）](../analysis/2026-12-01-rca-m2-camera-ae-convergence.md#9-切换前摄后的用户态重启) | 工作线程退出后读取计数，双向切换与重复停止记录均通过 | 已验收 |
| [M20](multimedia.md#3-已解决归档) | 王者荣耀大厅声音停止、开局卡死。插件 Codec 改为 4 声道后，大厅声音与训练营开局通过 | 已验收 |
| [M19](multimedia.md#3-已解决归档) | 奇数尺寸的 10 位相机缓冲区漏写色度边缘。三个格式均已在 K90 按完整色度平面验证 | 已归档 |
| [M3](multimedia.md) | 扬声器出声与音量控制：[#64](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/64)／[#9](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9)／[#10](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10) 与 [#41](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/41) 已修复关闭；内核 `21740be0` 与用户态 `f392282` 补齐即时静音唤醒与 HAL 静音控制（Wave 14 K90 `level 0 tone 3` 通过），余人工听辨声道方向与归零静音 | 待验收 |
| [M21](multimedia.md) | 冷启动进入桌面后音量条偶尔延迟出现 | 待排查 |
| [M16](multimedia.md) | `s2d` 已验切入、切换无咔嗒。仅余近远点按对焦听感与 OIS 来源 | 待验收 |
| [M6](multimedia.md) | 相机画质调校（人像模式属外部边界） | 待验收 |
| [M7](multimedia.md) | 板级核对、条纹及 TFE2 单帧 RAW 已有记录。ISP 持续输出待重建旧诊断输入后验收 | 条件待办 |
| [M10](multimedia.md#3-已解决归档) | 系统相机 1080p30 录像（[#34](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/34)）与实况照片（[#121](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/121)，`35835d26`/`c6f9206f`/`ad868bd` 默认 `apple_jpeg=1` + `1920x1440` Iris 硬件 AVC，Wave 23～25 K90 成对 `.HEIC`+`2.03 MB .MOV`、`enc_ok=210`、`dec_ok=31` 零错误）均已验收归档；多摄／HDR／AON 另作可选扩展 | 已归档 |
| [M11](multimedia.md) | 当前 SLM 建管线冷／暖耗时已实测，实际派发及历史长等待的归属待验 | 待验收 |
| [M12](multimedia.md#3-已解决归档) | Wave 26A K90 实测全通：VP9／AV1 硬解 3/3、`AVPlayer` 3/3、Safari `h264.mp4`/`vp9.webm`/`av1.mp4`/`av1.webm` 4/4（120 FPS）及 `canPlayType` 5/5 `"probably"`；渐进式 `vp9.mp4` 报 `err=4` 确认为原版 iOS 26.6.2 `V57/MediaValidator.plist` 行为 | 已归档 |
| [M4（Safari 音视频播放）](multimedia.md) | Safari 网页彩色视频和 PCM 音频在 b5r86 通过 | 已归档 |
| [M8](multimedia.md) | 默认麦克风（DMIC0）真机录音保存和环回通过 | 已归档 |
| [M13](multimedia.md) | 同一命令缓冲中不同 usage 的两个 wrapper 通过 A830 写后读、保护区和漏写对照 | 已验收 |
| [M9](multimedia.md) | 现行 loader 保留 UEFI 供 `oem stop`；旧启动契约已核，实际 USB 恢复、GPU 隔离及 Iris 运行期问题分别跟踪 | 已归档 |
| [M5](multimedia.md) | 奇数尺寸 NV12/P010 在 A830 与 Mac 均通过，写入表满时的真机行为待验 | 待验收 |
| [M14](multimedia.md) | 点按对焦框和 `FocusNow` 已修复；b5r4 三次操作通过 | 已归档 |
| [M15](multimedia.md) | 锁屏进入系统相机已验证格式 16 的预览和退出，原格式 5 仍待真机验收 | 待验收 |
| [M1](multimedia.md) | Iris 硬解出帧已验；运行换尺寸后拒绝、停止和新会话恢复有合成样本结果。原应用与同会话换尺寸仍待实测 | 阶段已归档 |
| [M6（前摄 `-16808`）](multimedia.md) | b5r61 前摄预览及保存通过，未出现 `-16808`/`-31710` | 已归档 |
| [M4（后摄连拍与 PDAF）](multimedia.md) | 后摄三槽连拍、`AE` 阻尼和 `OVX8000 Mode 24 VC1` PDAF 真机通过 | 已归档 |

## 3. 外设、连接与电源

| 编号 | 问题 | 状态 |
| --- | --- | --- |
| [S3](platform.md) | 超过 35 °C 的 BQ、sysctl 与 IOKit 温度均已核对，powerd 温度分桶待验 | 待验收 |
| [P2](platform.md) | 触觉反馈与手电档位 | 待验收 |
| [P3](platform.md) | [#92](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/92) 修正无线门铃与网卡重启；2027-01-02（`3f93fefc`）离线修复 [#116](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/116) `1447` B 出站尾字节与 4 项 `NATIVE_WIFI` A-MSDU 收包缺陷、设 `dynamic_ps_timeout=200` 与关联扫描 `idle_time=25`（[#119](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/119)）并核清 [#112](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/112) 多 VIF `ap1` SoftAP 边界；继续复核 [#40](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40#issuecomment-7890342332) 弱信号及漫游 | 待验收 |
| [P27](platform.md) | 首次搜索并加入 Wi-Fi：排队扫描、无密码开放热点（`a3147b27`，[#28](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/28) 已关闭）、国家码等待与 6 GHz 过滤（`f7f9f1ce`）及 `purplebuddy.sentinel`（`0272424`）已合入，K90 实测 26 个中国信道、0 个 6 GHz 信道；余无保存网络首连耗时与认证门户复核 | 待验收 |
| [P28](platform.md) | 输入密码无法加入 Wi-Fi：开放热点（`a3147b27`）与 TKIP／6 GHz／国家码等待（`f7f9f1ce`）已合入，余特定路由器 WPA3／PMF 故障汇总核对 | 待验收 |
| [P13 应用联网](../analysis/2026-12-29-i4tools-verification-data-gaps.md#6-机型字段修正与序列号自定义) | [#108](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/108) 保留原机数据升级后，核对 `RegionInfo=LL/A` 和新装应用首次联网提示。关闭 WLAN 后复测哔哩哔哩能否收到验证码，接入 WLAN 后复测网易云音乐能否联网。两项均需切换网络对照，并记录应用原有的联网权限。 | 待验收 |
| [P13 无卡待机](platform.md) | [#5](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/5) 基带鉴权安全世界等待队列已修复，待反馈者在新版本复核 | 待验收 |
| [P13 RPMB](platform.md) | [#20](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/20) `v0.3.4` 修正 UFS RPMB 帧数限制，偶发无服务待原机冷启动日志复核 | 待验收 |
| [P13 单卡升级](../analysis/2026-12-27-wave3-cellular-p66-ipa-audit.md#713-83-首次连接与重启复测2026-12-28) | [#83 原机复测](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/83#issuecomment-8138895033)通过。`v0.3.8-bb.1` 首次启动、重启与跨系统切换均正常 | 已归档 |
| [P13 双卡](platform.md) | [#18](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/18)／[#20](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/20#issuecomment-7904150476) Wave 4 `856dac6a` 修复 UIM 槽位预配 TLV、热插拔状态清理与 `nas_sub >= 2` 隔离，待实卡双卡并发及换槽验收 | 待验收 |
| [P5](platform.md) | 3 Mbaud 蓝牙耳机配对与 10 分钟 A2DP 播放、LE bit 40 裁剪、HFP／SCO 重写与 Wave 3 会话交接（`5c932a39`）已落地；余重启自动重连与实卡通话 HFP | 待验收 |
| [P7](platform.md) | 内核 `db28d4af` 暴露零隐私 P7 HCI 计数（Wave 14 K90 实测通过），余双路径外设可见性对照 | 待验收 |
| [P8](platform.md) | SDP 2500／3000 mA、Stage 2 SC8585、`'CHLS'`、`#31` OTG 守卫、可选 Stage 3A 9 V PD（`0ab1744a`，默认 `chg_hv=0`）与 SPMI v7 重试（`df79f460`，Wave 14 `pmic_adc5=2` 通过）已合入；余 [#97](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/97) 低电量亮屏净电流、全程充电及 9 V 适配器验收 | 待验收 |
| [S8](platform.md) | 原生 USB 设备模式：Wave 15～25 在 K90 通过 D0／R1／D1／D2-Full（`bd24e0ef` `rc=0`）与 Stage D4 `AnnibaleControl` USB 页冷启开关可用（`145bc8e`，120/120 FPS），合入 Stage D3 持久可选模式（`01547d23`），维持默认 `annibale_usb=0`。[启动保护](../analysis/2026-10-25-usb-recovery-lessons.md#42-持久模式启动保护)待真机验证正常枚举、拔线取消及超时退回 | 待验收 |
| [P9](platform.md) | 面板休眠、整片睡眠与 `syssleep=1`（`d1e68d09`，K90 Round 2B `sys_sleep_arm=1` 零 panic）已落地；余拔线物理按键唤醒与系统休眠长测 | 待验收 |
| [P10](platform.md) | PMIC ADC5 板温（`2aff30d1`/`df79f460`）、`THERMALMONITORD=1` 与 UFS `TN0n` 存储温度（`0ab1744a`/`58e9c59`，Wave 14 K90 `ufs_temp` `52.0 C` 与 `"NAND CH0 temp"` 注册通过）已落地；余高温原生限频动作验收 | 待验收 |
| [P11](platform.md) | Wave 24（`53f78beb`）修复 `park_heavy_set()` 6 核不驱逐突发并默认开启 4 项 `P-PERF` 开关（开机 `max_queue_us` 降至 `3.4～4.3 ms`，`-92%`）；Wave 32（`74e53185`）修复 `sched_prim.c:3053` 在途线程绑定竞态，K90 连续启应用滑动零 panic、空闲恢复 `0x35` | 待验收 |
| [P12](platform.md) | TSENS 逐路缓存保护与 Wave 3 T5 GPU ACD／诊断埋点（`c27e664f`）已合入，待交互压力下 ACD 与缺样协同验收 | 待验收 |
| [P13](platform.md) | 实体 SIM 驻网、数据、VoNR、短信及 Wave 14 带 `ipa_data=1` 完整 MPSS SSR（`0ab1744a`/`d3539463`：Q6 9 通道停机、`HYP_UNASSIGN`、800 ms 重启并自动将 `DMS=5` 恢复至 `ONLINE (0)`、`modem_state=4`、APFS 5,916 次提交零失败）均已通过；2027-01-02（`13865b09`／`aceebc2`）离线补齐 `MINISANDBOX_EXTENSION_TYPE_MACH`、`callservicesd` `LaunchEvents` 与振铃 `Speaker` 持锁仲裁，待实卡复测 [#91](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/91)／[#66](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/66) 亮屏、锁屏与连续来电及双卡并发 | 待验收 |
| [P14](platform.md) | SPU 6 轴、室外 GNSS、`cct_front` 色温、ADSP `mag_cal` 与计步器均已落地；Wave 27A～32（`4c88e4f6`/`44df1c2`）K90 实测「原彩显示」与「夜览」驱动 `266` 次 DPU `DSPP_{0,1}` 硬件 PCC 写入（`pcc=0x1,0x1`）并将 `fb_pcc` 默认开启；2027-01-02（`13865b09`／`aceebc2`）离线补齐 [#114](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/114) `assemble.py sensors` 首启落盘与 100 字节 `type=2` 九轴 SPU 指南针，余真机航向、通话贴耳灭屏与动态采样率功耗验收 | 待验收 |
| [P16](platform.md) | 内核 `d2411558` 完成 `AnnibaleGPUStop()`／`AnnibaleGPURestart()` 全链路停机重启（Wave 14 K90 Round 1/2 退回引导器均干净停机），余系统休眠唤醒循环复测 | 待验收 |
| [P17](platform.md) | 隔空投送默认启用并验收与 Mac 双向传图，Iris 镜像至 Mac／电视通过，无服务 AWDL 离信道 ROC 清零；余首次超时、大文件直连速度与投屏延迟 | 待验收 |
| [P18](platform.md) | USB 当次 UTC 与越界年份拦截已验；余无 USB 独立上电、联网 NTP 校时及跨重启保持 | 待验收 |
| [P19](platform.md) | 背光板温采样（`289163f7`）与 DPU 12.0 硬件 PCC 矩阵（`92b04761`）已落地；Wave 27A～32（`4c88e4f6`/`44df1c2`）K90 实测 `266` 次 `DSPP_{0,1}` 写入零闪烁并将 `fb_pcc` 默认开启；余 HBM 温控限幅、原生 DCS 渐变与逐帧 EDR 契约 | 待验收 |
| [P20](platform.md) | 系统请求重启时在停核前归还基带内存。USB 复位后已重新挂载 Data 和两个 Cryptex | 待独立启动验收 |
| [P22](platform.md) | 翻页功耗降至 3.1～3.3 W，Wave 3 合入 TSENS／P22 诊断（`c27e664f`）；余当前日常载荷固定起始温度基线复测 | 待验收 |
| [P23](platform.md) | 息屏整片睡眠平均 0.29 W，[#37](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/37) 已关闭；Wave 4 `29f6504e` 合入 DDR LDO 休眠（K90 验证 `ddr_sleep_mode=12`）与空闲唤醒收敛，Track I6 `32ac7bdc` 降低麦克风唤醒；余 Wi-Fi 下 DDR 休眠长测与后台唤醒继续收敛 | 待验收 |
| [P4](platform.md) | 单台 K90 跨两轮地址、关联和路由已验；余两台同网对照 | 条件待办 |
| [P6](platform.md) | 内核 `db28d4af`/`c5342adc` 补齐转储跳过超时、满环 IBS 解析、pin 唤醒竞态与 `mhi_pcie` 早退清理，用户态 `fe5d140` 将 `bluetool` 等待封顶 25 s（Wave 14 K90 零异常）；余真实转储恢复与长时 IBS 时序 | 待验收 |
| [P15](platform.md) | [预留固件内存](../analysis/2026-12-25-touchid-feasibility.md#1016-开机预留指纹固件内存)后，取消录入可正常断电，机主已完成首枚指纹录入。锁屏防误触、熄屏按压解锁与四款指纹样式（`4092f6e`）已通过真机复测；Wave 3 合入 `bkdm1` 目录重载／回滚（`3a2e900`）与 `MiniACM`／`MiniAKSRefKey` 生物认证 ACL（`5c932a39`）；余拔线深睡功耗、取消追加验证与应用内生物认证。[#87 锁屏匹配](../analysis/2026-12-25-touchid-feasibility.md#12-aks-v2-锁屏与指纹匹配回归)宿主回归成功，待实机核对重复锁屏和宽限期内首次匹配 | 待验收 |
| [P24](platform.md#3-已解决归档) | 自动锁定与空闲定时器；真机空闲熄屏及连续交互通过 | 已归档 |
| [P21](platform.md#3-已解决归档) | Wi-Fi 主动关联成功，断开后约 6 秒自动重连 | 已归档 |
| [P33](platform.md) | 亮屏黑屏与拔线复位：[#63](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/63) 已关闭，Wave 3 合入暗拍控制台合并（`5711ac76`）与 CTL 限流（`34c85ad7`），三次唤醒与 USB 休眠通过，余拔线 30 分钟长测与 `#62` 锁超时核对 | 待验收 |
| [P34](platform.md#3-已解决归档) | 红外遥控默认启用（`817bbefa`），配套 `AnnibaleRemote` 与 `irtool` 已实机控制小米电视与移动机顶盒 | 已归档 |
| [P35](platform.md) | `/dev/annibale-nfc`、`nfctool` 与 `ce-stop` 后 `IO_ERROR` 修复已落地；Wave 22 K90 无卡回归 `ce-start -> ce-stop -> read` 零 `IO_ERROR` 通过，余实体门禁刷卡 | 待验收 |
| [P25](platform.md) | Wave 26B／32 K90 Phase 2A（`exthidtool userdevice-smoke`）持续通过（`38～39 ms`，`dropped=0`）；Wave 27～31（`c1b769c`/`44df1c2`/`0386a80`）补齐 23G90 `GameController` 虚拟属性与 `gamepad-smoke`（`bid=com.annibale.exthidtool`、`hid_svcs=1`、`gamecontrollerd` `_GCDefaultPhysicalDevice` 匹配通过，无 UIKit 命令行 `gc_sess=-1`），余 UIKit 应用／Phase 2B 接入与不插线热插拔 | 待验收 |
| [P26](platform.md) | CarPlay 无线车辆搜索与 Wave 5 Track I3 原生 `H264H7.videoencoder`／`ftvc`（`1a5a106`）已合入，待独立接收端验证配对、iAP2 与交互 | 待验收 |

## 4. 系统、存储与应用

| 编号 | 问题 | 状态 |
| --- | --- | --- |
| [S42](system.md#3-已解决归档) | [#102](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/102) 设置服务启动时受低优先级 I/O 限速。已复测无探针启动与控制请求 | 已归档 |
| [S40](system.md#1-当前批次) | [关闭密码时连续输入两次](../analysis/2026-12-19-s33-passcode-ratchet.md#123-关闭密码时连续输入两次)。已在同一设置页复现，首次授权的触发条件待核对 | 🔍 未验证/待确认 |
| [S39](system.md#1-当前批次) | [#90](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/90) 第三方 VPN 新建配置失败。仅设密码时，[测试应用](../analysis/2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#67-补齐容量统计后的真机回归)已通过新建、删除重建和本机隧道启停。已录指纹时通过密码确认保存，取消后列表不变。[未设密码时](../analysis/2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#69-移动用户读取设备状态)允许后直接保存，拒绝后列表不变。反馈应用待验 | 🔍 未验证/待确认 |
| [S38](../analysis/annibale-uefi-build.md#7-poco-f8-pro-的启动镜像与槽位识别2026-12-28) | [#80](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/80#issuecomment-8158445770) 全球版 POCO F8 Pro 在 `v0.3.9` 通过 `loader-shell-v3` 临时引导与 `--header-version 3` 驻留刷入验收（菜单正确显示 `iOS Slot B` / `Android Slot A` 且 `Boot Android` 直接返回 Android）；K90 v1 驻留刷入已随 `v0.3.10` 验证通过 | 已归档 |
| [S32](system.md#3-已解决归档) | [#16](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/16) 还原所有设置后进度条停滞：FrontBoard 重启路径、`com.apple.seld` 屏蔽与还原后引导偏好已修复（`b5b64c4`／`4274585`），K90 验证 `com.apple.seld` 零残留 | 已归档 |
| [S35](system.md#3-已解决归档) | [#60](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/60) APFS 共享 extent 写时复制克隆（`175179f7`／`e5fbea9`），Wave 3／4 三轮真机累计 15,535 次提交零失败零 EIO，2053 MiB 克隆 23.7 ms | 已归档 |
| [S36](system.md#3-已解决归档) | [#61](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/61) `mobileassetd` 与 `cryptexd` 在 `libimage4` 初始化时崩溃已修复（`a3147b27`／`f24139c`） | 已归档 |
| [S37](system.md#2-可选择的后续事项) | Wave 22／25 K90 验证 `LIST_JB_DAEMONS`、`SET_SAFEMODE`、`RESPRING` 与 USB／本地 IPA 预检页；Wave 27（`c1b769c`）合入 4 项无根插件注入修复，Wave 29～32（`44df1c2`）K90 完成 `settings.plist` `v1 -> v2` 稀疏迁移（`1,945 B -> 335 B`）；2027-01-02（`1ec6044`）离线修复 [#110](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/110)／[#118](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/118) `syncIrisinApp` 容器镜像与 `5.3.x` 升级校验、受限 `launchctl`/`icli` `MachServices`（`ighostvtd` 等）及双架构 `libannibale-tweaks.dylib`；余空白前缀在线安装 Sileo、动态注入与安全启动真机复核 | 待验收 |
| [S34](system.md) | 后台写入、重新锁屏后读写和[密码验证后读取受保护钥匙串项目](../analysis/2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#67-补齐容量统计后的真机回归)已通过。生物识别保护项的指纹认证和跨重启读取待验 | 🔍 未验证/待确认 |
| [S33](system.md#3-已解决归档) | K90 已通过锁屏密码设置、改密与电源键再次锁屏验收，保护范围见 [S33 分析](../analysis/2026-12-19-s33-passcode-ratchet.md) | 已归档 |
| [S31](system.md#3-已解决归档) | 确认与 P14 接近服务属性 RPC 超时同源；用户态 `707e95f` 拆分 HID 回调队列与传感器轮询队列后，K90 全轮零 `10004003` 超时且桌面和显示服务无重启 | 已归档 |
| [S1](system.md) | 普通退出刷新已验收；Wave 29（`4c88e4f6`）补齐 `apfs_warm()` 重试重臂、`apfs_wtx_poison()` 全量回滚、`MNT_RDONLY` 传播与 `test-apfs-fault-injection.py`（Wave 30／32 K90 零 APFS 错误）；真实测试卷仍需分开验证 drain 超时与 checkpoint 介质错误 | 待验收 |
| [S2](system.md) | 常规刷写已回归，专项验证 FUA 与写回超时。任意原位更新的掉电原子性按需求触发 | 待验收 |
| [S5](system.md) | 设置图标切回已验，原第三方应用因签名加载失败还没有可复用进程 | 待验收 |
| [S9](system.md) | Wave 29（`4c88e4f6`）修复 2 槽 IP 位图环堆越界与 `apfs_wresize()` 尾清零回滚并补齐 `test-apfs-fault-injection.py`（Wave 30／32 K90 零 APFS 错误）；可控测试卷仍需验证同步 CPU、实际 `ENOSPC` 与事务开销 | 待验收 |
| [S11](system.md) | 后台服务剩余尾项：Wave 5 Track I6 合入无 SEP 守护进程屏蔽、非 iOS 变体过滤与 `com.apple.jetsamproperties.V57.plist`（`511afbd`／`611c3e4`／`81862b1`），余 `mediaanalysisd` 与 `bluetoothd` 观察 | 待验收 |
| [S12](system.md#3-已解决归档) | `input26-service` 属性并发修复加 `libannibale-mescal.dylib` 20 字节 `SHA-1` 摘要转发内置 `sapd`（默认开启），K90 桌面天气小组件冷启动显示与主程序搜新城市即时返回均验收通过，见 [S12 设计](../plan/2026-12-20-s12-mescal-forwarding-design.md#11-天气签名本机化方案已定进程内就地改写) | 已归档 |
| [S17](system.md) | 已核对 JIT 相关内核行为，等明确需验收的 LiveContainer 版本与应用 | 条件待办 |
| [S18](system.md) | `/private/var` 已由 APFS 接管；Wave 14 K90 写入代数 27/27 与 Mac 一致，Wave 25 K90（`70be1659` `O(N)` `readdir` + `VNODE_READDIR_EXTENDED`）`S18_READDIR_PROBE: PASS`（`566`/`409`/`88`/`80` `seekdir_ok=1`、零 APFS 错误）；余 E5RT 原位缓存约定与断电抽检 | 待验收 |
| [S19](system.md) | [#8](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/8) 已关闭：Wave 3 合入 `PL0VCTEN`（`b5e6e17c`）与 `el0_timer` ABI 探针（`de66740`），保留 24 MHz 换算契约 | 条件待办 |
| [S21](system.md) | 应用商店式安装入口 | 待验收 |
| [S11（`batteryintelligenced`）](system.md) | `TimeAtHighSoc` 崩溃已修。`b5r85` 跨原崩溃窗口，`b5r86` 回归稳定 | 已归档 |
| [S11（`locationd`）](system.md) | 关抢占时写路径 `EFAULT` 已修，宿主和六轮真机回归通过 | 已归档 |
| [S20](system.md) | UFS 异步错误处理已修，宿主错误注入与真机持续读取分别通过 | 已归档 |
| [S13](system.md) | 裁剪系统卷引起的 Spotlight 崩溃已归档；仅余 ScreenContinuity 功能验证 | 待验收 |
| [S15](system.md) | 键盘选择、Wi-Fi 重连及八个图标位置跨重启通过，实际通知投递与显示待验 | 待验收 |
| [S16](system.md) | 中文界面、原六语种字体与日历通知权限已验收 | 已归档 |
| [S16（首选语言）](../analysis/rootfs-strategy.md#62-英文首选语言在-springboard-启动时被改写2026-12-28) | [#80](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/80#issuecomment-8158445770) 全球版 POCO F8 Pro 升级 `v0.3.9` 后切换英文并重启 iOS，英文系统界面与语言偏好保留，修复完成 | 已归档 |
| [S4](system.md) | 原生应用卸载和重装已验收 | 已归档 |
| [S14](system.md) | TrollStore 卸载重装已验；只保留真实多个应用共用容器的验收 | 待验收 |
| [S10](system.md) | 五条 System/Data/Preboot 路径文件身份往返通过 | 已归档 |

## 5. 工程记录中的用户可见问题与性能

| 编号 | 问题 | 状态 |
| --- | --- | --- |
| [ENG-28](engineering.md#1-构建发布与测试环境) | 16 GB K90 已通过 13 GiB 窗口的 USB 与独立启动、多应用交互和有界内存压力测试。12 GB 真机待验收 | 待验收 |
| [ENG-27](engineering.md#6-已解决归档) | 已修复迁移源码目录后内核代码段不同，四种构建结果一致，真机通过桌面和设置检查 | 已归档 |
| [ENG-26](engineering.md#6-已解决归档) | 截图解码失败时保留原图和行距，已有同名旧图及修复输入后的重试均通过回归 | 已归档 |
| [ENG-21](engineering.md) | 运行期 SSH 已验；余打包与跨重启 | 条件待办 |
| [ENG-13](engineering.md) | 扩容规划宿主通过；目标镜像超出 16 GiB 后才验证实际迁移 | 条件待办 |
| [ENG-14](engineering.md#6-已解决归档) | 正式版菜单与同轮查询均为 `v0.2.6`。修复后临时启动的菜单显示 `iOS 26.6.2 (23G90)`，与真机系统卷一致 | 已归档 |
| [ENG-15](engineering.md) | 六应用各约 20 秒，两分钟内 244 个滑动；压缩、换页均为零，六应用 PID 稳定 | 已归档 |
| [ENG-16](engineering.md) | 默认改为 4 个中核加 2 个平时停用的大核；余后台安装期间的对照 | 待验收 |

## 6. 历史反馈与独立专题

| 编号 | 问题与下一项验收 | 来源 | 状态 |
| --- | --- | --- | --- |
| [#79](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/79) | 6 子项均已合入并经 Wave 14 K90 验证：`0ab1744a`/`c5342adc`/`d3539463`（6 核 `cpu0_evicted=0`、`tl: L >=5 ms = 0`）、`TrollStore@f7579cc`/`0dc765e` 启动正常、`db28d4af`/`dbeeae4b` 指纹空库容错与冷启预载、`0ab1744a` DMS 恢复、`fe5d140`/`0f4d211` `iconservicesagent` 256 MB 零杀进程与 Siri 服务端边界说明；待下版发布复核 | [反馈补充](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/79#issuecomment-8126352931) | 待验收 |
| X1 | 充电振动手感，按 P2 保留机械振幅、谐振与用户听感验收 | [RCA 复核](../analysis/2026-12-02-rca-review.md) | 待验收 |
| NET-APP | Safari 实际测试页初开及两次刷新均返回 HTTP 200 并渲染，原网络故障判断已排除 | [批 N](../progress/2026-12-02-batch-n-results.md#1-safari-实际刷新的页面) | 已归档 |
| X2 | 小文件归档提速、200 MiB 分段计时、ARM64 硬件 CRC-32 与 Data 卷重启持久化已验；用户态 `707e95f` 与 `rsh.py` 自适应轮询将 `pull` 由 7.230 降至 4.636 s、有效吞吐升至 15.606～15.849 MB/s。`xnuloader` 现运行在 USB 2.0 高速（单 `push` 31.24 MB/s），端到端达 30 MB/s 需 USB 3.0 链路或 `S8` | [批 29 小文件](../progress/2026-11-29-batch29-results.md#128-推送工具与关机原因) · [突发轮询与 USB 2.0 边界](../analysis/2026-12-01-rca-x2-push-throughput.md#10-突发轮询提速与-usb-20-链路边界) | 待验收 |
| X3 | Wave 23B 三组 `launchd -> Dismiss` `26.90 / 32.53 / 23.25 s`；Wave 25 常规态 `addOverlay -> Dismiss 24.59 s`（`boot_epoch -> Dismiss 30.35 s`），待继续剖析撤屏前等待 | [启动分段](../analysis/2026-12-01-rca-x3-backboardd-boot-wait.md) | 待验收 |
| X4 | GPU 抢占异常，首个失败条件与安全恢复 | [来源](../analysis/2026-12-01-rca-x4-preempt-gpu-crash.md) | 待验收 |
| U1 | 缺少启动图标或上滑无响应，复核冷缓存和独立启动物理上滑 | [来源](../progress/2026-11-21-user-test-issues.md) | 待验收 |
| U4 | 相机返回后两次打开设置的 10 fps 录屏未见横黑带。保留原动作顺序，用能捕获短时黑带的采样复验并与 G18 对照 | [原反馈与录屏](../progress/2026-11-21-user-test-issues.md#4-开发分支上的复现结果) | 待验收 |
| U5 | 冷开设置及滚动后截图的状态栏与搜索框已正常。滚动中短时偏深仍待按浅色模式连续观察 | [原反馈与复测](../progress/2026-11-21-user-test-issues.md#4-开发分支上的复现结果) | 待验收 |
| U11 | 内核 `7e5a3cee` 修复 `444f` 转换后，清缓存并重启，TrollStore 桌面图标显示正常 | [原场景与验收](../progress/2026-11-21-user-test-issues.md#81-trollstore-图标u11) | 已归档 |
| U12 | 所检红果安装包缺少声明的 iPhone 图标资源；按该包的输入约束归档 | [原包核查](../progress/2026-11-21-user-test-issues.md#82-红果短剧图标u12) | 已归档 |
| UX-01 | 拖动主屏图标跨页时断触，观察连续触点和最终落点 | [来源](../analysis/2026-11-08-issue-reassessment.md) | 待验收 |
| [UX-02](multimedia.md#3-已解决归档) | Spotify 冷启播音、常规外放与开启 Siri 音频路由：[#64](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/64)／[#9](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9)（`ac4c595`／`a3147b27`）与 [#41](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/41)（`dc35de99` `supports-barge-in`，Wave 5B K90 `mic_voice_recognition` + `1 output Speaker` 通过）均已修复关闭 | [原反馈](../analysis/2026-11-08-issue-reassessment.md) · [#9 与 #41 分析](../analysis/2026-12-12-ux02-speaker-playback.md) | 已验收关闭 |
| UX-03 | Wave 22 K90 `cow_test files` 7/7 零错页、32 MiB `clonefile` 98.39 ms（4 KiB 写时复制 0.25 ms）；余 Safari 下载 185/685 MB 大文件交付停顿采样 | [下载时序](../analysis/2026-11-09-safari-download-fileprovider.md#11-12-月-26-日-safari-下载-ipa-时的停顿ux-03) | 待验收 |
| UX-04 | USB 引导苹果标志后转圈并重复充电提示，采集同一窗口的进程退出、充电状态和复位来源 | [来源](../progress/2026-12-02-device-fixes.md) | 待验收 |
| UX-05 | 备忘录与股票组件占位按用户原决定暂缓 | [搁置记录](../plan/2026-11-16-followup.md#1-当前基线与搁置边界) | 暂缓 |
| UX-06 | 已见的「始终允许」符合原版两阶段。若完成授权、正常重启后同活动仍询问，再排查 | [来源](../plan/2026-12-03-issue-fix-sweep.md) | 条件待办 |
| UX-07 | Resident Evil 4 实际运行与画面兼容，先区分历史着色器记录和现行版本上的可复现故障 | [来源](../../hackios-xnu-userland/docs/air.md) | 待验收 |
| UX-08 播放 | 红果在当前日常载荷的推荐流中通过播放、暂停和继续播放；此前竖屏正片和清屏也已通过。片源帧率、实际出声及音画同步待查；实际面板是否出现横向接缝待复查 | [当前载荷复测](../analysis/2026-12-01-rca-m12-software-decode.md#日常载荷下的画面与音频复测) | 已完成竖屏复测 |
| UX-08 全屏 | 红果竖屏清屏模式已验证进入、持续播放和退出。本次安装包仅在 iPad 声明横屏，横向输出需用支持横屏的 iPhone 应用验收 | [横向分配记录](../analysis/2026-12-01-rca-m12-software-decode.md#12-红果全屏与横向-framebuffer-分配) | 待验收 |
| UX-09 | 原地打开已合入，`TrollStore@0dc765e` 改为两遍 ZIP 索引降低大 IPA 预览冷开耗时；待 K90 以 `HACKIOS_IPA_OPEN_TIMING=1` 复核 185 MB 确认框延迟 | [分享面板](../progress/2026-12-02-device-fixes.md#3-当晚新增问题) · [接收副本](../analysis/2026-11-30-ro-freeze-sample-analysis.md#71-打开到确认框ux-09) | 待验收 |
| UX-10 | 知乎单次白屏未伴随崩溃，原轮 Safari 回归通过。等相同导航的新记录再排查 | [原轮记录](../progress/2026-11-27-batch7-user-visible.md#2-b5r18-四判决11-27-下午pre-0024-基线稳定轮-41-分钟) | 条件待办 |
| U3/U9 | 后摄实际方向与预览延迟、照片缩放前后方向分别验收 | [来源](../progress/2026-11-21-user-test-issues.md) | 待验收 |
| U18/U20 | 相机暗光、户外、变焦及双向曝光补偿分别按原场景回归 | [来源](../progress/2026-11-21-user-test-issues.md) | 待验收 |
| G23/G24 | G23 主屏和 Files 长按异常已归档。普通 G24 转场也已通过，仅保留高驻留压力下的半屏分配条件 | [原场景与验收](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | G23 已归档，G24 条件待办 |
| S14 | 第三方共享组有多个持有者时，验证卸载后其余持有者仍能使用容器 | [现行验收](system.md#2-可选择的后续事项) · [普通卸载回归](system.md#3-已解决归档) | 待验收 |
| S15 | 键盘选择、Wi-Fi 重连及第一页八个图标的位置已通过同载荷重启对照，通知投递与显示待验 | [现行验收](system.md#2-可选择的后续事项) · [已验文件](system.md#3-已解决归档) | 待验收 |
| UX-11 | 外置 Rootless `com.annibale.appleauth` `v0.7.0-k90.4`（`aadff5d`）已交付 Apple 账户登录与导入本人授权后的 App Store 下载明文转换（[#6](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/6)、[#46](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/46)、[#115](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/115) 已关闭）；原生 SEP `FairPlayIOKit` 维持硬件边界 | [Apple 账户指南](../apple-account-guide.md) · [可行性调研](../analysis/2026-11-27-fairplay-appstore-feasibility.md) | 已交付外置方案 |
| UX-12 | Wave 22 K90 静默冷启动语音备忘录正常返回主屏（零崩溃／零 GPU 故障）；2027-01-02（`aceebc2`）离线在 `avfcapture_caps.inc` 将 `V57` `AVGQX3DWIDHL6QYY3OCER3G5UEM2QU` 设为 `false`（[#117](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/117)），待真机复测连续录音保存与重开 | [旧故障](../analysis/2026-11-05-app-exits-root-cause-and-fixes.md#5-语音备忘录voicememosapp退出根因与暂缓说明) · [M8](multimedia.md#3-已解决归档) | 待验收 |
| MISC-9 | 用户态 `fe5d140` 屏蔽缺失 Stockholm eSE 的 `com.apple.seserviced`/`com.apple.softposreaderd` 并将 `bluetool` 等待封顶 25 s（低于 `bluetoothd` 31 s 看门狗）；待 K90 锁屏重进隐私页与控制中心蓝牙恢复回归 | [现场与 H4 修复](../progress/2026-11-18-ui-freeze-bluetoothd.md) | 待验收 |
| UX-13 | 灵动岛物理遮罩与开孔位置：Wave 3 `b65577fb` 合入运行时 `fb_island` 与 `fb_island_rect` 调节并通过 K90 `reuse-w34-r1` 验收；余展开／缩放转场细查 | [批 29](../progress/2026-11-29-batch29-results.md) · [K90 控制应用设计](../plan/2026-12-27-ios-control-app-design.md) | 待验收 |
| UX-14 | Wave 22 K90 计算器、备忘录与提醒事项静默冷启正常返回（零 GPU 故障）；余读写持久化与基本运算回归 | [历史退出记录](../analysis/2026-11-05-app-exits-root-cause-and-fixes.md) · [进度表](../plan/2026-10-23-tracking.md) | 待验收 |
| UX-15 | TrollStore 等待确认后安装返回 166：`e5fbea9`（`3a20766`）启用原地打开并通过 K90 立即／取消／等待 125 s 三组回归（零 166 报错），Wave 5 Track I7 补充 `ipa-preflight.py` 与诊断导出 | [原地打开与确认期间的文件访问](../analysis/2026-11-30-ro-freeze-sample-analysis.md#73-原地打开与确认期间的文件访问) | 已归档 |
| P19（SDR 调光） | 设置转场短暗与低亮度滑块异常按历史修复记录和用户确认归档。HBM 与面板硬件渐变继续按 P19 跟踪 | [根因与修复](../plan/2026-11-06-issues-and-followup.md#14-进入设置子页面时背光短暂变暗再恢复与低亮度滑块线性区间) · [滑块回归](../progress/2026-11-10-arch-review-execution.md#4-屏幕高亮度与控制中心滑块低位不同步的根因与修复方案) | 已归档 |
| P1（解锁亮度） | 历史解锁亮度重置已修；40.513 nits 跨两次重启和解锁保留 | [原场景与验收](../plan/2026-11-16-followup.md) | 已归档 |
| P1（POCO F8 Pro） | [#80](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/80#issuecomment-8158445770) 升级 `v0.3.9` 后，屏幕亮度与语言偏好在重启 iOS 后均保留，此前 `v0.3.6` 每次重启重置亮度的问题已消除 | [背光保存](../analysis/2026-11-16-persistent-nvram.md#5-背光) · [启动时的亮度设置](../../hackios-xnu-userland/userland/src/inject/inject_sb26_loc.inc) | 已归档 |
| P19（开机抖动） | 已修复并通过开机与交互真机验收；现行内核含 `c89bca38`，DCS 读回 8/8 匹配 | [真机验收](../progress/2026-11-27-batch8-opening.md#5-b5r24-判决11-27-凌晨flipwd13-组合轮) | 已归档 |
| G33（已修复场景） | Safari 新建标签页整屏闪烁、长按菜单收起黑块和后摄预览黑白闪已在 s2d 逐项确认消失。G33 继续跟踪残余大块分配失败 | [批 29 真机结果](../progress/2026-11-29-batch29-results.md#4-gpu-地址空间耗尽后摄预览闪烁长按菜单黑块safari-闪烁) | 已归档 |
| P5/P17（开关与发现） | 核对设置和控制中心的蓝牙状态在冷启动及多次关开后是否一致；单独验证 AirDrop「所有人」的状态变化和真实 iPhone 发现 | [历史复核](../analysis/2026-11-08-issue-reassessment.md) · [开关实测](../progress/2026-11-05-bluetooth-persistence-brightness.md) | 待验收 |
| U2/U15 | 桌面左右翻页持续掉帧；G12、G29 复核低复杂度两页主屏的起手和连续横滑，G27 单独跟踪资源库 | [原反馈](../progress/2026-11-21-user-test-issues.md) · [横滑验收计划](../plan/2026-12-14-p23-power-and-frame-pacing.md#7-wp3-交互验收两页普通主屏横滑) | 待验收 |
| U6 | 地图冷启动退出已通过 8 次冷启、分级缩放和 10 分钟稳定性验收。建筑纯黑和四模式缩略图也已归档；通用 GPU 恢复独立跟踪 | [批 7 真机验收](../progress/2026-11-27-batch7-user-visible.md#2-b5r18-四判决11-27-下午pre-0024-基线稳定轮-41-分钟) | 已归档 |
| U10 | iOS 关机后 loader 状态异常；归 P20，保留独立启动关机和 USB 测试轮两个场景 | [原反馈](../progress/2026-11-21-user-test-issues.md) | 待验收 |
| U13 | 多个应用打开时长时间黑窗闪烁；归 G18，核对冷启动和相机返回两种触发 | [原反馈](../progress/2026-11-21-user-test-issues.md) | 待验收 |
| U16/U17/U19/U21 | 后摄亮度循环、点按对焦、前摄正常拍照和后摄三槽连拍已有验收；前摄照度变化按 M2、画质按 M6、对焦听感按 M16、出片后的卡顿按 G28 跟踪 | [原反馈](../progress/2026-11-21-user-test-issues.md) · [多媒体范围](multimedia.md) | 待验收 |
| G22 | 已关闭：纹理通道修复后，桌面相机与 App Store 图标清缓存并跨重启均正确；宿主回归通过 | [修复](../analysis/2026-11-17-transient-render-and-icon-fixes.md#2-桌面相机与-app-store-图标偏色misc-6g22) | 已归档 |
| G20 | 钱包启动黑屏已修，原应用约 2 秒内出图 | [修复与真机验收](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | 已归档 |
| G1/G19 | 负一屏地图快照已恢复，542 宿主像素对照无差异 | [修复与真机验收](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | 已归档 |
| U7 | 已关闭：Cryptex 嫁接及首次迁移修复 WebKit 扩展被清除。原场景跨重启和多页回归通过，其他 Safari 问题单独跟踪 | [复测](../progress/2026-11-21-user-test-issues.md#64-验证) | 已归档 |
| U8 | 照片网格全空白已修复，与 G25 一并归档 | [原反馈](../progress/2026-11-21-user-test-issues.md) | 已归档 |
| U14 | 拍照后释放表满导致整屏闪烁已修复；原场景及超过旧等待限的四次受控回归均通过 | [原场景与验收](../progress/2026-11-21-user-test-issues.md) | 已归档 |

## 7. 近期研究的归属与验收范围

下表按仓库编号列出阶段结论、对应提交和剩余验收条件。

| 仓库问题 | 已核对的结论及后续范围 |
| --- | --- |
| P13 基带接管 | [P13 接管](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收)已有内核投递与宿主生命周期记录；Sahara 设备端已实现并通过宿主与整核链接（内核 SHA `78f5a6b7…`）。单变量真机验收使用 `bb=1 modem=3`，核对 Sahara 收发、engage 自动运行、约 44 客户端创建与节点 0 往返、getSIMStatus 注册表填充，K90 Apple 用户态回调同轮核对。[接管进展与共享通道复测](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#910-12-月-5-日离线恢复) |
| S8 原生 USB | [S8](../analysis/2026-12-01-rca-s8-native-usb.md)已知首次喂狗成功，驻留查询仅覆盖当前 Fastboot 实例。loader 的限时复位可用于首轮接管试验，控制器停止后的复位仍须证明新实例、复位来源和有界耗时，见[可行性与门槛](../analysis/2026-12-25-native-usb-feasibility.md)。 |
| G22、G25、U7、U14 | [G22、G25](graphics.md#3-已解决归档)与[U7、U14](../progress/2026-11-21-user-test-issues.md#64-验证)按原故障归档。U14 超过旧等待限的四次对照使用缩小后的释放表。 |
| G27 资源库翻页 | [G27](../analysis/2026-12-01-rca-g27-app-library-paging.md)已合入行绘制定时。四线程未缩短资源库三拍，融合缩放在宿主更慢。保留有明确变更的候选对照。 |
| P14 传感器 | [P14](../analysis/2026-12-01-rca-p14-sensors-last-mile.md)已用真机 A/B 确认正式 Data 清单重复会阻止采样，恢复单份后取得样本。待验实际光照、遮挡、运动和原生客户端。 |
| P13 原厂预配 | [P13 原厂预配归因](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收)。订阅选择及预配候选仍隔离。只读槽位映射已确认，原厂订阅启用决定及首次 GW 绑定仍缺同机同卡的获准时间线。 |
| P13 注册与附着 | [卡 1 单次预配](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#一次性主-gw-预配)：USIM 就绪，两次报告 5G 注册；冷启动后主订阅绑定未保留。待核对开机订阅启用决定、持续注册及附着，WDS 保持关闭。 |
| M1 硬解恢复 | [M1 硬解恢复](../analysis/2026-12-01-rca-m12-software-decode.md)中，受控拒绝后可停流、关闭并新开会话。原应用及同会话换尺寸仍待验收。 |
| M18 相机停止计数 | [M18 停止计数](../analysis/2026-12-01-rca-m2-camera-ae-convergence.md#9-切换前摄后的用户态重启)。用户态 `fb18bbd` 修复停止日志中的诊断帧计数，宿主通过，现行离线发布包已包含修复。真机双向切换与重复停止记录已通过，历史进程重启的首因仍待查。 |
| UX-08 全屏 | [红果横屏](../analysis/2026-12-01-rca-m12-software-decode.md#12-红果全屏与横向-framebuffer-分配)。旧隔离候选四角读回通过，留机检查失败。内核 `43716cde` 修复 resolve 生命周期并补宿主回归。现行候选与对照均通过静默冷启动，原应用横屏交互仍待验收。 |
| P19 开机亮度 | [P19 开机亮度抖动](../progress/2026-11-27-batch8-opening.md#5-b5r24-判决11-27-凌晨flipwd13-组合轮)按 `b5r24` 原场景及交互验收关闭，现行内核保留修复。硬件渐变与 HBM 按 P19 跟踪。 |

### 7.1 清单行数沿革

- `42e1eaa` 和 `63bbc47` 的六节问题表均为 144 行。
- `3c1363f` 增至 149 行。相机停止计数、解锁亮度、开机亮度抖动及 G33 已验场景各增加一行，UX-08 拆分播放与全屏后增加一行。S4／S14 和 S15／S16 的历史交叉引用各保留仍待验的子项，行数相同。
- 后续提交增加显示像素格式、P13 界面和 P13 WDS 三行，达到 152 行。各节依次为 33、21、27、19、5、47 行。

## 8. 后续登记

| 仓库问题 | 已核对的范围 |
| --- | --- |
| S7 显示像素格式 | 显示像素格式切换。七步真机对照与返回桌面已通过，见 §1。 |
| P13 蜂窝与移动数据 | 5G SA／LTE 驻网、IPv4／IPv6 双栈移动数据、VoNR 双向通话、原生短信、QTEE／RPMB `qteels`、[#7](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/7) 4G 切换与 IPA 5.5 Q6 EE 停机（K90 Round 2B `9/9` 通道停机 `PAS_SHUTDOWN (0,0)`）均已验证通过；现行待验项（带 IPA 重启后的射频与数据恢复、[#66 连续来电](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#928-连续来电与麦克风关闭2026-12-26)与双卡并发）见 §3 与[外设待办 P13](platform.md)。 |
