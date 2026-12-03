# 体验与性能问题任务清单

本清单逐项跟踪用户可见的功能、稳定性和性能问题。每个独立问题在 Teamwork 有一条任务；同根因的不同场景共用任务号。主题任务只负责协调，子任务、构建和单轮验收完成后仍按[关闭标准](../plan/2026-12-03-issue-fix-sweep.md#11-问题清单与关闭标准)判断所属问题。

「待复核归档」保留历史结论与出处，待核对原始场景、回归或无法修复的依据后再定状态。身份相同但验收范围不同的历史记录保留独立子项；不同问题沿用各自的标题。

## 1. 图形、显示与触控

| 编号 | 问题 | 状态  Teamwork |
|---|---|---|---|
| [G2](graphics.md) | framebuffer fetch 与多附件 | 待验收 | `task-97` |
| [G3](graphics.md) | Mesa alias.rt 与 fsat | 待验收 | `task-104` |
| [G7](graphics.md) | AIR 未覆盖指令与验证语料 | 待验收 | `task-105` |
| [G18](graphics.md) | 应用打开黑闪、转场空窗与通知中心亮屏 | 待验收 | `task-106` |
| [G28](graphics.md) | 相机拍照处理的 GPU 派发尾项 | 待验收 | `task-107` |
| [G31](graphics.md) | Safari 标签概览 `96×96` 间歇性 Alpha 格栅伪影 | 待验收 | `task-108` |
| [G33](graphics.md) | GPU 地址空间耗尽与碎片 | 待验收 | `task-109` |
| [G34](graphics.md) | MiniIOSurface 未实现 selector 17（`IOSurfaceNotifierCreate`） | 待验收 | `task-110` |
| [S7](graphics.md) | DPU 硬件缩放与 vsync | 待验收 | `task-113` |
| [G10](graphics.md) | 大 attachment 与实际绘制面积 | 待验收 | `task-114` |
| [G11](graphics.md) | GPU 挂起判据（真机自然挂起观察） | 待验收 | `task-115` |
| [G12](graphics.md) | 性能对照与可选画布 | 待验收 | `task-116` |
| [G27](graphics.md) | 桌面翻到 App 资源库时掉帧 | 待验收 | `task-117` |
| [G29](graphics.md) | SpringBoard 转场的长间隔 | 待验收 | `task-118` |
| [G35](graphics.md) | 键盘区域拖动时 backboardd 卡顿 | 待验收 | `task-119` |
| [G6](graphics.md) | 可清除纹理与内存回收 | 待复核归档 | `task-133` |
| [G14](graphics.md) | 地图四模式缩略图与 `SnapshotService` 渲染 | 待复核归档 | `task-134` |
| [G32](graphics.md) | 天气详情页、10 日温标条与 `N3Oc3mtc4nlnlnl` 全黑 | 待复核归档 | `task-135` |
| [S6](graphics.md) | XR 与格式 94 精度 | 待复核归档 | `task-136` |
| [G8](graphics.md) | IOMFB selector 契约 | 待复核归档 | `task-137` |
| [G9](graphics.md) | 长帧与真实触摸延迟 | 待复核归档 | `task-138` |
| [G15](graphics.md) | GPU 提交、压缩与编译开销 | 待复核归档 | `task-139` |
| [G30](graphics.md) | GPU 出错后的复位重启与上下文优先级 | 待复核归档 | `task-140` |
| [G5](graphics.md) | 启动图标与持续交互 | 待复核归档 | `task-152` |
| [G25](graphics.md) | 「照片」图库网格缩略图 | 待复核归档 | `task-153` |
| [G26](graphics.md) | 「地图」建筑物纯黑 | 待复核归档 | `task-154` |
| [G13](graphics.md) | 局部重绘 `setScissorRects:count:` 归属修正 | 待复核归档 | `task-155` |
| [G21](graphics.md) | 面板物理尺寸与逻辑画布核对 | 待复核归档 | `task-156` |
| [G4](graphics.md) | 其他 ir3／A8xx 正确性 | 待复核归档 | `task-157` |
| [G16](graphics.md) | QuartzCore `is_ready` / `GLESContext` / `EAGLServer` | 待复核归档 | `task-158` |
| [S7（阶段 2）](graphics.md) | 单帧脏区探测与部分更新评估 | 待复核归档 | `task-113` |
| [G11（代码与宿主验证）](graphics.md) | GPU 挂起诊断与 GX 掉电守卫实现及宿主测试 | 待复核归档 | `task-115` |

## 2. 媒体、音频与相机

| 编号 | 问题 | 状态  Teamwork |
|---|---|---|---|
| [M1](multimedia.md) | 应用播放兼容与硬解会话恢复 | 待验收 | `task-96` |
| [M2](multimedia.md) | 真实相机流与 DMA | 待验收 | `task-98` |
| [M18](multimedia.md) | 切换前摄后桌面与相机进程重启 | 待验收 | `task-111` |
| [M3](multimedia.md) | 扬声器实际出声与音量控制 | 待验收 | `task-112` |
| [M16](multimedia.md) | 后摄切入／对焦／离开时 VCM 对焦马达与 OIS 咔嗒碰撞声 | 待验收 | `task-120` |
| [M6](multimedia.md) | 相机画质调校（人像模式属外部边界） | 待验收 | `task-131` |
| [M7](multimedia.md) | 相机硬件资料核对 | 待验收 | `task-132` |
| [M10](multimedia.md) | 录像与多摄功能 | 待验收 | `task-141` |
| [M11](multimedia.md) | SLM 管线探针耗时 | 待验收 | `task-145` |
| [M12](multimedia.md) | 软件解码覆盖与线程开销 | 待验收 | `task-160` |
| [M4（Safari 音视频播放）](multimedia.md) | Safari 网页内带音频彩色视频播放 | 待复核归档 | `task-161` |
| [M8](multimedia.md) | 默认麦克风录音（DMIC0） | 待复核归档 | `task-163` |
| [M13](multimedia.md) | IOSurface copy wrapper 别名读写 | 待复核归档 | `task-190` |
| [M9](multimedia.md) | UEFI `ExitBootServices` 与固件异步失败恢复 | 待复核归档 | `task-191` |
| [M5](multimedia.md) | 视频纹理生命周期与边界尺寸 | 待复核归档 | `task-192` |
| [M14](multimedia.md) | 相机对焦框闪烁与 `FocusNow` | 待复核归档 | `task-193` |
| [M15](multimedia.md) | `format 5` 构图触发 `cameracaptured` 崩溃 | 待复核归档 | `task-195` |
| [M1](multimedia.md) | Iris 硬件解码出帧 | 待复核归档 | `task-96` |
| [M6（前摄 `-16808`）](multimedia.md) | 前摄拍照 `-16808`/`-31710` 报错与正常预览拍照 | 待复核归档 | `task-197` |
| [M4（后摄连拍与 PDAF）](multimedia.md) | 后摄三槽连拍缓冲、`AE` 阻尼与 `OVX8000 Mode 24 VC1` PDAF 对焦 | 待复核归档 | `task-198` |

## 3. 外设、连接与电源

| 编号 | 问题 | 状态  Teamwork |
|---|---|---|---|
| [S3](platform.md) | 真实温度上报 | 待验收 | `task-165` |
| [P2](platform.md) | 触觉反馈与手电档位 | 待验收 | `task-166` |
| [P3](platform.md) | Wi-Fi 图标与长稳观测 | 待验收 | `task-167` |
| [P5](platform.md) | 蓝牙配对、重连与音频 | 待验收 | `task-168` |
| [P7](platform.md) | 蓝牙名称与扫描条件 | 待验收 | `task-169` |
| [P8](platform.md) | 充电状态与功率 | 待验收 | `task-170` |
| [S8](platform.md) | 原生 USB 设备模式 | 待验收 | `task-171` |
| [P9](platform.md) | 关屏、系统休眠与唤醒 | 待验收 | `task-172` |
| [P10](platform.md) | 原生温控服务与传感器 | 待验收 | `task-173` |
| [P11](platform.md) | CLPC 与动态调频 | 待验收 | `task-174` |
| [P12](platform.md) | 固件温度保护与 ACD | 待验收 | `task-175` |
| [P13](platform.md) | 基带、电话、短信与移动数据 | 待验收 | `task-176` |
| [P14](platform.md) | GPS 与运动／环境传感器 | 待验收 | `task-177` |
| [P16](platform.md) | GPU／VPU 停止与资源释放 | 待验收 | `task-178` |
| [P17](platform.md) | AirDrop 与投屏实际传输 | 待验收 | `task-179` |
| [P18](platform.md) | 网络校时与跨重启时钟 | 待验收 | `task-180` |
| [P19](platform.md) | DCS 渐变与 HBM | 待验收 | `task-181` |
| [P20](platform.md) | iOS 关机与重启后 loader 的处理 | 待验收 | `task-182` |
| [P22](platform.md) | 交互期间的温度限频 | 待验收 | `task-183` |
| [P23](platform.md) | 待机功耗与原厂 Android 的差距 | 待验收 | `task-184` |
| [P4](platform.md) | 每设备 Wi-Fi MAC | 待复核归档 | `task-185` |
| [P6](platform.md) | 蓝牙会话与 IBS 时序 | 待复核归档 | `task-186` |
| [P15](platform.md) | 指纹与安全硬件契约 | 待复核归档 | `task-187` |
| [P24](platform.md) | 自动锁定与空闲定时器 | 待复核归档 | `task-188` |
| [P21](platform.md) | Wi-Fi 主动关联与断开重连 | 待复核归档 | `task-189` |

## 4. 系统、存储与应用

| 编号 | 问题 | 状态  Teamwork |
|---|---|---|---|
| [S1](system.md) | 退出前全量刷新 | 待验收 | `task-121` |
| [S2](system.md) | 异常复位与写缓存一致性 | 待验收 | `task-122` |
| [S5](system.md) | 后台应用切回前台 | 待验收 | `task-123` |
| [S9](system.md) | 持久化同步的 CPU 开销 | 待验收 | `task-124` |
| [S11](system.md) | 后台服务剩余尾项（`mediaanalysisd` / `bluetoothd`） | 待验收 | `task-125` |
| [S12](system.md) | 天气小组件 `chronod` 与搜城延迟边界 | 待验收 | `task-126` |
| [S17](system.md) | LiveContainer 兼容性 | 待验收 | `task-127` |
| [S18](system.md) | 可写 APFS 接管 `/private/var` | 待验收 | `task-128` |
| [S19](system.md) | `24 MHz` Mach 时钟用户态快路径评估 | 待验收 | `task-129` |
| [S21](system.md) | 应用商店式安装入口 | 待验收 | `task-130` |
| [S11（`batteryintelligenced`）](system.md) | `batteryintelligenced` `userabort` 与 `TimeAtHighSoc` 崩溃 | 待复核归档 | `task-142` |
| [S11（`locationd`）](system.md) | `locationd` `apfs: write ... failed: 14`（`EFAULT`） | 待复核归档 | `task-143` |
| [S20](system.md) | UFS 异步完成偶发错误 | 待复核归档 | `task-144` |
| [S13](system.md) | Spotlight 与 ScreenContinuity 复核 | 待复核归档 | `task-146` |
| [S15](system.md) | 偏好与跨开机数据覆盖 | 待复核归档 | `task-147` |
| [S16](system.md) | 中文、字体与通知权限复测 | 待复核归档 | `task-148` |
| [S4](system.md) | 原生应用卸载 | 待复核归档 | `task-149` |
| [S14](system.md) | TrollStore 卸载与共享容器归属 | 待复核归档 | `task-150` |
| [S10](system.md) | 文件身份往返 | 待复核归档 | `task-151` |

## 5. 工程记录中的用户可见问题与性能

| 编号 | 问题 | 状态  Teamwork |
|---|---|---|---|
| [ENG-21](engineering.md) | Wi-Fi 下的 SSH 调试 | 待验收 | `task-103` |
| [ENG-13](engineering.md) | 后续系统镜像容量与 `darwin` 扩容流程 | 待验收 | `task-99` |
| [ENG-14](engineering.md) | loader 菜单显示自身与系统版本 | 待验收 | `task-100` |
| [ENG-15](engineering.md) | 多任务下的压缩与换页行为 | 待验收 | `task-101` |
| [ENG-16](engineering.md) | 多进程场景的 `cpus=4` 与 `cpus=7` 对照 | 待验收 | `task-102` |

## 6. 历史反馈与独立专题

| 编号 | 问题与下一项验收 | 来源  Teamwork |
|---|---|---|---|
| X1 | 充电振动手感，按 P2 任务保留机械振幅、谐振与用户听感验收 | [RCA 复核](../analysis/2026-12-02-rca-review.md) | `task-166` |
| NET-APP | Safari 测试页刷新，核对原请求端口和界面结果 | [批 N](../progress/2026-12-02-batch-n-results.md) | `task-159` |
| X2 | USB 下发吞吐与交互等待，分开测传输、校验和设备写入 | [来源](../analysis/2026-12-01-rca-x2-push-throughput.md) | `task-162` |
| X3 | 开机等待 backboardd 或首屏迟到，分开测服务启动和首次显示 | [来源](../analysis/2026-12-01-rca-x3-backboardd-boot-wait.md) | `task-164` |
| X4 | GPU 抢占异常，首个失败条件与安全恢复 | [来源](../analysis/2026-12-01-rca-x4-preempt-gpu-crash.md) | `task-194` |
| U1 | 缺少启动图标或上滑无响应，复核冷缓存和独立启动物理上滑 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-152` |
| U4 | 相机返回后再开设置偶发横黑带，按原序列复测并与 G18 对照 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-196` |
| U5 | 设置底部搜索框及状态栏配色，核对浅色模式冷开与滚动 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-199` |
| U11 | TrollStore 桌面图标，复核普通图标和重启后结果 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-200` |
| U12 | 红果桌面图标，核对原包资源与同版合法完整包对照 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-201` |
| UX-01 | 拖动主屏图标跨页时断触，观察连续触点和最终落点 | [来源](../analysis/2026-11-08-issue-reassessment.md) | `task-202` |
| UX-02 | Spotify 冷启显示播放但无声，记录系统音频路由与交付 | [来源](../analysis/2026-11-08-issue-reassessment.md) | `task-203` |
| UX-03 | Safari 下载显示未完成或文件交付迟缓，关联同一下载的末次写入、回调、面板与可见文件 | [来源](../analysis/2026-11-09-safari-download-fileprovider.md) | `task-204` |
| UX-04 | USB 引导苹果标志后转圈并重复充电提示，采集同一窗口的进程退出、充电状态和复位来源 | [来源](../progress/2026-12-02-device-fixes.md) | `task-205` |
| UX-05 | 备忘录与股票组件停在骨架，各自验证本地内容或联网请求和时间线交付 | [后续事项](../plan/2026-11-16-followup.md) | `task-206`, `task-224` |
| UX-06 | 红果实时活动重复弹授权待确认，按明确选择始终允许、正常重启、同活动的顺序验证 | [来源](../plan/2026-12-03-issue-fix-sweep.md) | `task-207` |
| UX-07 | Resident Evil 4 实际运行与画面兼容，先区分历史着色器记录和现行版本上的可复现故障 | [来源](../../hackios-xnu-userland/docs/air.md) | `task-208` |
| UX-08 | 红果原片与全屏切换，分开验收建解码器、竖屏首帧、全屏、退出及返回 | [来源](../analysis/2026-12-01-rca-m12-software-decode.md) | `task-96` |
| UX-09 | Files 分享到 TrollStore 的界面和交付等待，区分分享面板、URL 接收和确认框 | [来源](../progress/2026-12-02-device-fixes.md) | `task-209` |
| UX-10 | 知乎单次点击白屏，保留原触发条件，先确认是否可稳定复现 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-210` |
| U3/U9 | 后摄实际方向与预览延迟、照片缩放前后方向分别验收 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-216` |
| U18/U20 | 相机暗光、户外、变焦及双向曝光补偿分别按原场景回归 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-221` |
| G23/G24 | 同一历史负载复核 G23/G24，旧单轮结果不足以关闭相关问题 | [来源](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | `task-218`, `task-223` |
| S4/S14 | 第三方共享组有多个持有者时，验证卸载后仍由其余持有者使用 | [来源](system.md#3-已解决归档) | `task-149`, `task-150` |
| S15/S16 | 分开验证输入法、Wi-Fi、桌面位置及通知授权跨重启一致性 | [来源](system.md#3-已解决归档) | `task-147`, `task-148` |
| UX-11 | App Store 浏览、账户登录与原生加密包安装分开跟踪 | [来源](../analysis/2026-11-27-fairplay-appstore-feasibility.md) | `task-211` |
| UX-12 | 语音备忘录启动黑屏退出。M8 已验证麦克风输入，应用仍需冷启动、建立录音会话、保存并重开验证。在隔离环境使用测试内容，播放前征得同意 | [旧故障](../analysis/2026-11-05-app-exits-root-cause-and-fixes.md#5-语音备忘录voicememosapp退出根因与暂缓说明) · [M8](multimedia.md#3-已解决归档) | `task-87` |
| MISC-9 | 锁屏后重进设置隐私页卡住；另验控制中心蓝牙在服务超时或重启后是否恢复。两条触发分别取主线程栈 | [现场与 H4 修复](../progress/2026-11-18-ui-freeze-bluetoothd.md) | `task-212`, `task-225` |
| UX-13 | 灵动岛物理遮罩和开孔位置，随 G21 验证；检查实屏几何、静态到展开、缩放及转场 | [批 29](../progress/2026-11-29-batch29-results.md) | `task-213` |
| UX-14 | 提醒事项、备忘录、计算器的原应用回归。用测试数据新增提醒和本地备忘录，退出重开并读回；计算器冷启动后验证一次基本运算。旧镜像的临时容器做法不沿用 | [历史退出记录](../analysis/2026-11-05-app-exits-root-cause-and-fixes.md) · [进度表](../plan/2026-10-23-tracking.md) | `task-88` |
| P19（SDR 调光） | 固定滑块位置，验收首次进入设置及进入子页时是否短暗；测量滑块全范围实屏亮度，核对历史约 140 nits 平台 | [原现象](../plan/2026-11-06-issues-and-followup.md) · [调光复核](../analysis/2026-12-01-rca-p19-hbm-edr.md) | `task-181` |
| P5/P17（开关与发现） | 核对设置和控制中心的蓝牙状态在冷启动及多次关开后是否一致；单独验证 AirDrop「所有人」的状态变化和真实 iPhone 发现 | [历史复核](../analysis/2026-11-08-issue-reassessment.md) · [开关实测](../progress/2026-11-05-bluetooth-persistence-brightness.md) | `task-168`, `task-179` |
| U2/U15 | 桌面左右翻页持续掉帧；归 G12、G27、G29，保留普通主屏与资源库两个触发场景 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-116`, `task-117`, `task-118` |
| U6 | 地图深色块、闪退及 GPU 停转；纯黑建筑物归 G26，退出和 GPU 恢复另按 G11/G30 验收 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-222` |
| U10 | iOS 关机后 loader 状态异常；归 P20，保留独立启动关机和 USB 测试轮两个场景 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-182` |
| U13 | 多个应用打开时长时间黑窗闪烁；归 G18，核对冷启动和相机返回两种触发 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-106` |
| U16/U17/U19/U21 | 相机预览亮度循环、点按对焦无效、前摄方向与帧率、快门黑屏和黑照片；按 M2、M6、M14、M16、G28 分开保留原验收 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-98`, `task-131`, `task-193`, `task-120`, `task-107`, `task-197`, `task-198` |
| G22 | 桌面相机与 App Store 图标偏色，复核清缓存与跨重启回归 | [修复](../analysis/2026-11-17-transient-render-and-icon-fixes.md#2-桌面相机与-app-store-图标偏色misc-6g22) | `task-217` |
| G20 | 钱包启动黑屏，复核冷启动和等待时长 | [修复](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | `task-219` |
| G1/G19 | 负一屏地图快照与 542 渲染，复核原组件和像素回归 | [修复](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | `task-220` |
| U7 | Safari 冷开白屏与 WebKit 进程组缺失，复核原场景修复 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-214` |
| U8 | 照片网格缩略图全空白，随 G25 复核 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-153` |
| U14 | 拍照后 GPU 释放表满并整屏闪烁，复核原场景修复 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-215` |
