# 体验与性能问题任务清单

本清单逐项跟踪用户可见的功能、稳定性和性能问题。每个独立问题在 Teamwork 有一条任务；同根因的不同场景共用任务号。主题任务只负责协调，子任务、构建和单轮验收完成后仍按[关闭标准](../plan/2026-12-03-issue-fix-sweep.md#11-问题清单与关闭标准)判断所属问题。

「待复核归档」仅安排查阅既有修复、分支沿革与验收记录。核对完成前不安排开发或真机复测。已有记录覆盖原场景的直接归档；同一问题仍有残余时，只给未解决的范围保留待办。

## 1. 图形、显示与触控

| 编号 | 问题 | 状态  Teamwork |
|---|---|---|---|
| [G2](graphics.md) | framebuffer fetch 与多附件 | 待验收 | `task-97` |
| [G3](graphics.md) | Mesa `0018` 修复两类误编译；宿主 16/16，两轮 A830 像素匹配 | 已归档 | `task-104` 已关闭 |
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
| [显示像素格式切换](graphics.md#2-显示完成与性能) | 共享内存的 BGRA／`l10r` 在切换后可能沿用旧颜色；单独验收显示正确性 | 宿主通过，待确认独占显示与恢复入口 | `task-254` |
| [G29](graphics.md) | SpringBoard 转场的长间隔 | 待验收 | `task-118` |
| [G35](graphics.md) | 键盘区域拖动时 backboardd 卡顿 | 待验收 | `task-119` |
| [G6](graphics.md) | 可清除纹理状态、清空重建和像素读回已通过 | 已归档 | `task-133` 已关闭 |
| [G14](graphics.md) | 地图四模式缩略图恢复，`SnapshotService` 无绘制失败 | 已归档 | `task-134` 已关闭 |
| [G32](graphics.md) | 天气详情页、10 日温标条与 `N3Oc3mtc4nlnlnl` 全黑；批 27 真机通过 | 已归档 | `task-135` 已关闭 |
| [S6](graphics.md) | 格式 94 三条原生路径通过；其他 XR 布局按需另验 | 已归档 | `task-136` 已关闭 |
| [G8](graphics.md) | IOMFB selector 74／18／78／88 已验收；其余色彩接口按消费者另立 | 已归档 | `task-137` 已关闭 |
| [G9](graphics.md) | Goodix 活跃采样已恢复；仅余端到端长帧与触摸至实屏延迟 | 待验收 | `task-138` |
| [G15](graphics.md) | NIR 缓存跨重启复用与真机耗时通过；剩余锁和预热竞争归 G29 | 已归档 | `task-139` 已关闭 |
| [G30](graphics.md) | 优先级与基础恢复已验；仅余故障单槽隔离和其他客户端继续提交 | 待验收 | `task-140` |
| [G5](graphics.md) | 自动解锁的图标遮挡竞态已修；仅余手动上滑与冷缓存恢复时长 | 待验收 | `task-152` |
| [G25](graphics.md) | 「照片」图库网格缩略图，真机 82/82 正常显示 | 已归档 | `task-153` 已关闭 |
| [G26](graphics.md) | 「地图」建筑物纯黑；已通过 8 次冷启和分级缩放 | 已归档 | `task-154` 已关闭 |
| [G13](graphics.md) | `setScissorRects:count:` 已修复，原局部重绘场景无残留 | 已归档 | `task-155` 已关闭 |
| [G21](graphics.md) | 已核实物理输出 `1156×2510` 和逻辑画布 `1206×2622` | 已归档 | `task-156` 已关闭 |
| [G4](graphics.md) | 布尔 shuffle 已修并通过宿主；其余仅有新着色器、超大 SSBO 或 Mesa 升级时核对 | 条件待办 | `task-157` |
| [G16](graphics.md) | 23G90 Metal 桌面未见 `is_ready` / `GLESContext` / `EAGLServer` 消费者；版本变化后按需检查 | 已归档 | `task-158` 已关闭 |
| [S7（阶段 2）](graphics.md) | 真机 15,840 帧全部满高，已完成该负载下的按高度局部更新评估 | 阶段已归档 | `task-113` 主任务保留 |
| [G11（代码与宿主验证）](graphics.md) | GPU 挂起诊断与 GX 掉电守卫已合入，宿主及日常真机回归通过 | 阶段已归档 | `task-115` 仅余自然挂起首因 |

## 2. 媒体、音频与相机

| 编号 | 问题 | 状态  Teamwork |
|---|---|---|---|
| [M1](multimedia.md) | 应用播放兼容与硬解会话恢复 | 待验收 | `task-96` |
| [M2](multimedia.md) | 真实相机流与 DMA | 待验收 | `task-98` |
| [M18](multimedia.md) | 切换前摄后桌面与相机进程重启 | 待验收 | `task-111` |
| [相机停止计数](../analysis/2026-12-01-rca-m2-camera-ae-convergence.md#9-切换前摄后的用户态重启) | 相机停止时并发读取帧计数 | 宿主通过，真机待验 | `task-247` |
| [M3](multimedia.md) | 扬声器实际出声与音量控制 | 待验收 | `task-112` |
| [M16](multimedia.md) | 后摄切入／对焦／离开时 VCM 对焦马达与 OIS 咔嗒碰撞声 | 待验收 | `task-120` |
| [M6](multimedia.md) | 相机画质调校（人像模式属外部边界） | 待验收 | `task-131` |
| [M7](multimedia.md) | 相机硬件资料核对 | 待验收 | `task-132` |
| [M10](multimedia.md) | 录像与多摄功能 | 待验收 | `task-141` |
| [M11](multimedia.md) | SLM 管线探针耗时 | 待验收 | `task-145` |
| [M12](multimedia.md) | 软件解码覆盖与线程开销 | 待验收 | `task-160` |
| [M4（Safari 音视频播放）](multimedia.md) | Safari 网页彩色视频和 PCM 音频在 b5r86 通过 | 已归档 | `task-161` 已关闭 |
| [M8](multimedia.md) | 默认麦克风（DMIC0）真机录音保存和环回通过 | 已归档 | `task-163` 已关闭 |
| [M13](multimedia.md) | 别名同步已实现并通过宿主测试；仅余同一命令缓冲中两个 wrapper 的真机写后读 | 待验收 | `task-190` |
| [M9](multimedia.md) | 现行 loader 保留 UEFI 供 `oem stop`；旧启动契约已核，实际 USB 恢复、GPU 隔离及 Iris 运行期问题分别跟踪 | 已归档 | `task-191` 已关闭 |
| [M5](multimedia.md) | 视频纹理生命周期及尺寸检查已实现；仅余奇数尺寸和满槽条件的专项真机验收 | 待验收 | `task-192` |
| [M14](multimedia.md) | 点按对焦框和 `FocusNow` 已修复；b5r4 三次操作通过 | 已归档 | `task-193` 已关闭 |
| [M15](multimedia.md) | `format 5` 崩溃修复已过宿主；仅余锁屏右滑进入原拍摄格式的真机验收 | 待验收 | `task-195` |
| [M1](multimedia.md) | Iris 硬解出帧已验；运行换尺寸后拒绝、停止和新会话恢复有合成样本结果 | 阶段已归档 | `task-96` 仅留未验的原应用及会话场景 |
| [M6（前摄 `-16808`）](multimedia.md) | b5r61 前摄预览及保存通过，未出现 `-16808`/`-31710` | 已归档 | `task-197` 已关闭 |
| [M4（后摄连拍与 PDAF）](multimedia.md) | 后摄三槽连拍、`AE` 阻尼和 `OVX8000 Mode 24 VC1` PDAF 真机通过 | 已归档 | `task-198` 已关闭 |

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
| [P13](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收) | 基带、电话、短信与移动数据 | 已检卡，USIM 仍为 `DETECTED`，主辅 GW 未分配。等待获准留存的同机同卡原厂脱敏时间线；HackiOS 的 USIM `READY`、同会话 NAS 注册与实际业务待验 | `task-176` |
| [P13 界面子项](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收) | 独立基带的 SystemStatus 服务显示 | 宿主回归与发布相关宿主校验通过；未验实际发布合成。真机须在 P13 同一合格轮核对 `systemstatusd` 加载和界面显示，无需单独重启 | `task-255` |
| [P13 WDS 子项](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#6-apn-与移动数据) | 移动数据会话与实际双向收发 | WDS 和 QMAP 宿主回归通过。生产 IPA/GSI 收发尚未接入；待核对收发通道及完成中断归属，并明确 BSD 地址与路由的配置归属。数据路径可用、同会话确认 USIM `READY` 和 NAS 注册并取得移动数据业务授权后，再验收参数、双向流量与 Stop 清理 | `task-256` |
| [P14](platform.md) | GPS 与运动／环境传感器 | 待验收 | `task-177` |
| [P16](platform.md) | GPU／VPU 停止与资源释放 | 待验收 | `task-178` |
| [P17](platform.md) | AirDrop 与投屏实际传输 | 待验收 | `task-179` |
| [P18](platform.md) | 网络校时与跨重启时钟 | 待验收 | `task-180` |
| [P19](platform.md) | DCS 渐变与 HBM | 待验收 | `task-181` |
| [P20](platform.md) | iOS 关机与重启后 loader 的处理 | 待验收 | `task-182` |
| [P22](platform.md) | 交互期间的温度限频 | 待验收 | `task-183` |
| [P23](platform.md) | 待机功耗与原厂 Android 的差距 | 待验收 | `task-184` |
| [P4](platform.md) | 单台 K90 跨两轮地址、关联和路由已验；仅余两台同网对照 | 条件待办 | `task-185` |
| [P6](platform.md) | 已验旧 BT_EN/CTS 启动场景；保留仍发生的 ROM 握手失败、会话拆除与 IBS 唤醒 | 待验收 | `task-186` |
| [P15](platform.md) | K90 指纹与 23G90 原生生物识别的硬件信任契约不兼容 | 外部约束 | `task-187` 已关闭 |
| [P24](platform.md) | 自动锁定与空闲定时器；真机空闲熄屏及连续交互通过 | 已归档 | `task-188` 已关闭 |
| [P21](platform.md) | Wi-Fi 主动关联成功，断开后约 6 秒自动重连 | 已归档 | `task-189` 已关闭 |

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
| [S11（`batteryintelligenced`）](system.md) | `TimeAtHighSoc` 崩溃已修，两轮跨原崩溃窗口 | 已归档 | `task-142` 已关闭 |
| [S11（`locationd`）](system.md) | 关抢占时写路径 `EFAULT` 已修，宿主和六轮真机回归通过 | 已归档 | `task-143` 已关闭 |
| [S20](system.md) | UFS 异步错误处理已修，宿主错误注入与真机持续读取分别通过 | 已归档 | `task-144` 已关闭 |
| [S13](system.md) | 裁剪系统卷引起的 Spotlight 崩溃已归档；仅余 ScreenContinuity 功能验证 | 待验收 | `task-146` |
| [S15](system.md) | 三份偏好与通知文件跨开机一致；仅余输入法、Wi-Fi、桌面位置和其余通知行为 | 待验收 | `task-147` |
| [S16](system.md) | 中文界面、原六语种字体与日历通知权限已验收 | 已归档 | `task-148` 已关闭 |
| [S4](system.md) | 原生应用卸载和重装已验收 | 已归档 | `task-149` 已关闭 |
| [S14](system.md) | TrollStore 卸载重装已验；只保留真实多个应用共用容器的验收 | 待验收 | `task-150` |
| [S10](system.md) | 五条 System/Data/Preboot 路径文件身份往返通过 | 已归档 | `task-151` 已关闭 |

## 5. 工程记录中的用户可见问题与性能

| 编号 | 问题 | 状态  Teamwork |
|---|---|---|---|
| [ENG-21](engineering.md) | 运行期 SSH 已验；余打包与跨重启 | 条件待办 | `task-103` |
| [ENG-13](engineering.md) | 扩容规划宿主通过；目标镜像超出 16 GiB 后才验证实际迁移 | 条件待办 | `task-99` |
| [ENG-14](engineering.md) | 开发版菜单及发布版查询已验；余正式版菜单与真实系统版本 | 待验收 | `task-100` |
| [ENG-15](engineering.md) | 已测短时负载无压缩或换页；余完整两分钟及峰值采样 | 待验收 | `task-101` |
| [ENG-16](engineering.md) | 保留默认四核；余后台安装期间的有效四核与七核对照 | 待验收 | `task-102` |

## 6. 历史反馈与独立专题

| 编号 | 问题与下一项验收 | 来源  Teamwork |
|---|---|---|---|
| X1 | 充电振动手感，按 P2 任务保留机械振幅、谐振与用户听感验收 | [RCA 复核](../analysis/2026-12-02-rca-review.md) | `task-166` |
| NET-APP | Safari 实际测试页初开及两次刷新均返回 HTTP 200 并渲染，原网络故障判断已排除 | [批 N](../progress/2026-12-02-batch-n-results.md#1-safari-实际刷新的页面) | `task-159` 已关闭 |
| X2 | USB 下发吞吐与交互等待，分开测传输、校验和设备写入 | [来源](../analysis/2026-12-01-rca-x2-push-throughput.md) | `task-162` |
| X3 | 开机等待 backboardd 或首屏迟到，分开测服务启动和首次显示 | [来源](../analysis/2026-12-01-rca-x3-backboardd-boot-wait.md) | `task-164` |
| X4 | GPU 抢占异常，首个失败条件与安全恢复 | [来源](../analysis/2026-12-01-rca-x4-preempt-gpu-crash.md) | `task-194` |
| U1 | 缺少启动图标或上滑无响应，复核冷缓存和独立启动物理上滑 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-152` |
| U4 | 相机返回后再开设置偶发横黑带，按原序列复测并与 G18 对照 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-196` |
| U5 | 设置底部搜索框及状态栏配色，核对浅色模式冷开与滚动 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-199` |
| U11 | TrollStore 桌面图标灰条已修复，清缓存并重启后显示正常 | [原场景与验收](../progress/2026-11-21-user-test-issues.md) | `task-200` 已关闭 |
| U12 | 所检红果安装包缺少声明的 iPhone 图标资源；按该包的输入约束归档 | [原包核查](../progress/2026-11-21-user-test-issues.md#82-红果短剧图标u12) | `task-201` 已关闭 |
| UX-01 | 拖动主屏图标跨页时断触，观察连续触点和最终落点 | [来源](../analysis/2026-11-08-issue-reassessment.md) | `task-202` |
| UX-02 | Spotify 冷启显示播放但无声，记录系统音频路由与交付 | [来源](../analysis/2026-11-08-issue-reassessment.md) | `task-203` |
| UX-03 | 小文件交付失败已修复；仅跟踪约 685 MB 下载末写后的 9.529 秒停帧 | [原修复与大文件记录](../analysis/2026-11-09-safari-download-fileprovider.md) | `task-204` |
| UX-04 | USB 引导苹果标志后转圈并重复充电提示，采集同一窗口的进程退出、充电状态和复位来源 | [来源](../progress/2026-12-02-device-fixes.md) | `task-205` |
| UX-05 | 备忘录与股票组件占位按用户原决定暂缓 | [搁置记录](../plan/2026-11-16-followup.md#1-当前基线与搁置边界) | `task-206`, `task-224` 暂缓 |
| UX-06 | 已见的「始终允许」符合原版两阶段。若完成授权、正常重启后同活动仍询问，再排查 | [来源](../plan/2026-12-03-issue-fix-sweep.md) | `task-207` 条件待办 |
| UX-07 | Resident Evil 4 实际运行与画面兼容，先区分历史着色器记录和现行版本上的可复现故障 | [来源](../../hackios-xnu-userland/docs/air.md) | `task-208` |
| UX-08 播放 | 红果原片无法正常播放，验收创建解码器、竖屏首帧与连续播放 | [来源](../analysis/2026-12-01-rca-m12-software-decode.md) | `task-96` |
| UX-08 全屏 | 竖向 IOSurface 导入横向 framebuffer 失败，验收全屏、退出及返回 | [横向分配记录](../analysis/2026-12-01-rca-m12-software-decode.md#12-红果全屏与横向-framebuffer-分配) | `task-248` |
| UX-09 | 空分享面板已修复；仅跟踪大 IPA 送达 TrollStore 前的 12.242 秒停帧 | [大文件记录](../progress/2026-12-02-device-fixes.md) | `task-209` |
| UX-10 | 知乎单次白屏未伴随崩溃，原轮 Safari 回归通过。等相同导航的新记录再排查 | [原轮记录](../progress/2026-11-27-batch7-user-visible.md#2-b5r18-四判决11-27-下午pre-0024-基线稳定轮-41-分钟) | `task-210` 条件待办 |
| U3/U9 | 后摄实际方向与预览延迟、照片缩放前后方向分别验收 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-216` |
| U18/U20 | 相机暗光、户外、变焦及双向曝光补偿分别按原场景回归 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-221` |
| G23/G24 | G23 主屏和 Files 长按异常已归档。普通 G24 转场也已通过，仅保留高驻留压力下的半屏分配条件 | [原场景与验收](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | `task-218` 已关闭；`task-223` 条件待办 |
| S14 | 第三方共享组有多个持有者时，验证卸载后仍由其余持有者使用 | [来源](system.md#3-已解决归档) | `task-150` |
| S15 | 分开验证输入法、Wi-Fi、桌面位置及其余通知授权的跨重启一致性 | [来源](system.md#3-已解决归档) | `task-147` |
| UX-11 | App Store 浏览、账户登录与原生加密包安装分开跟踪 | [来源](../analysis/2026-11-27-fairplay-appstore-feasibility.md) | `task-211` |
| UX-12 | 语音备忘录启动黑屏退出。M8 已验证麦克风输入，应用仍需冷启动、建立录音会话、保存并重开验证。在隔离环境使用测试内容，播放前征得同意 | [旧故障](../analysis/2026-11-05-app-exits-root-cause-and-fixes.md#5-语音备忘录voicememosapp退出根因与暂缓说明) · [M8](multimedia.md#3-已解决归档) | `task-87` |
| MISC-9 | 锁屏后重进设置隐私页卡住；另验控制中心蓝牙在服务超时或重启后是否恢复。两条触发分别取主线程栈 | [现场与 H4 修复](../progress/2026-11-18-ui-freeze-bluetoothd.md) | `task-212`, `task-225` |
| UX-13 | 灵动岛物理遮罩和开孔位置，随 G21 验证；检查实屏几何、静态到展开、缩放及转场 | [批 29](../progress/2026-11-29-batch29-results.md) | `task-213` |
| UX-14 | 提醒事项、备忘录、计算器的原应用回归。用测试数据新增提醒和本地备忘录，退出重开并读回；计算器冷启动后验证一次基本运算。旧镜像的临时容器做法不沿用 | [历史退出记录](../analysis/2026-11-05-app-exits-root-cause-and-fixes.md) · [进度表](../plan/2026-10-23-tracking.md) | `task-88` |
| P19（SDR 调光） | 设置转场短暗与低亮度滑块异常按历史修复记录和用户确认归档。HBM 与面板硬件渐变继续由 `task-181` 跟踪 | [根因与修复](../plan/2026-11-06-issues-and-followup.md#14-进入设置子页面时背光短暂变暗再恢复与低亮度滑块线性区间) · [滑块回归](../progress/2026-11-10-arch-review-execution.md#4-屏幕高亮度与控制中心滑块低位不同步的根因与修复方案) | 已归档 |
| P1（解锁亮度） | 历史解锁亮度重置已修；40.513 nits 跨两次重启和解锁保留 | [原场景与验收](../plan/2026-11-16-followup.md) | 已归档 |
| P19（开机抖动） | 已修复并通过开机与交互真机验收；现行内核含 `c89bca38`，DCS 读回 8/8 匹配 | [真机验收](../progress/2026-11-27-batch8-opening.md#5-b5r24-判决11-27-凌晨flipwd13-组合轮) | `task-249` 已关闭 |
| G33（已修复场景） | Safari 新建标签页整屏闪烁、长按菜单收起黑块和后摄预览黑白闪已在 s2d 逐项确认消失。`task-109` 只跟踪残余大块分配失败 | [批 29 真机结果](../progress/2026-11-29-batch29-results.md#4-gpu-地址空间耗尽后摄预览闪烁长按菜单黑块safari-闪烁) | 已归档 |
| P5/P17（开关与发现） | 核对设置和控制中心的蓝牙状态在冷启动及多次关开后是否一致；单独验证 AirDrop「所有人」的状态变化和真实 iPhone 发现 | [历史复核](../analysis/2026-11-08-issue-reassessment.md) · [开关实测](../progress/2026-11-05-bluetooth-persistence-brightness.md) | `task-168`, `task-179` |
| U2/U15 | 桌面左右翻页持续掉帧；归 G12、G27、G29，保留普通主屏与资源库两个触发场景 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-116`, `task-117`, `task-118` |
| U6 | 地图冷启动退出已通过 8 次冷启、分级缩放和 10 分钟稳定性验收。建筑纯黑和四模式缩略图也已归档；通用 GPU 恢复独立跟踪 | [批 7 真机验收](../progress/2026-11-27-batch7-user-visible.md#2-b5r18-四判决11-27-下午pre-0024-基线稳定轮-41-分钟) | `task-222` 已关闭 |
| U10 | iOS 关机后 loader 状态异常；归 P20，保留独立启动关机和 USB 测试轮两个场景 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-182` |
| U13 | 多个应用打开时长时间黑窗闪烁；归 G18，核对冷启动和相机返回两种触发 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-106` |
| U16/U17/U19/U21 | 后摄亮度循环、点按对焦、前摄正常拍照和后摄三槽连拍已有验收；仅保留各专题中的前摄照度变化、画质、对焦听感和出片尾项 | [原反馈](../progress/2026-11-21-user-test-issues.md) · [多媒体范围](multimedia.md) | `task-98`, `task-131`, `task-120`, `task-107` |
| G22 | 已关闭：纹理通道修复后，桌面相机与 App Store 图标清缓存并跨重启均正确；宿主回归通过 | [修复](../analysis/2026-11-17-transient-render-and-icon-fixes.md#2-桌面相机与-app-store-图标偏色misc-6g22) | `task-217` |
| G20 | 钱包启动黑屏已修，原应用约 2 秒内出图 | [修复与真机验收](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | `task-219` 已关闭 |
| G1/G19 | 负一屏地图快照已恢复，542 宿主像素对照无差异 | [修复与真机验收](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | `task-220` 已关闭 |
| U7 | 已关闭：Cryptex 嫁接及首次迁移修复 WebKit 扩展被清除。原场景跨重启和多页回归通过，其他 Safari 问题单独跟踪 | [复测](../progress/2026-11-21-user-test-issues.md#64-验证) | `task-214` |
| U8 | 照片网格全空白已修复，与 G25 一并归档 | [原反馈](../progress/2026-11-21-user-test-issues.md) | `task-153` 已关闭 |
| U14 | 拍照后释放表满导致整屏闪烁已修复；原场景及超过旧等待限的四次受控回归均通过 | [原场景与验收](../progress/2026-11-21-user-test-issues.md) | `task-215` 已关闭 |

## 7. 近期研究的归属与验收范围

审计基线：顶层 `63bbc47`、内核 `d6ad68b5`、用户态 `fb18bbd`。上面六节为问题状态，下面只列近期阶段与原问题的对应关系。阶段结论不改变原问题的关闭条件。

| 近期任务 | 已核对的结论及后续范围 |
|---|---|
| 226 | [P13](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md)：内核投递有记录，Apple 用户态回调与 Sahara Hello 未确认；不重复原投递对照。 |
| 227 | [S8](../analysis/2026-12-01-rca-s8-native-usb.md)：已知首次喂狗成功，独立有界恢复仍待验；不重复旧 Stop。 |
| 228 | G22、U7、G25 与 U14 按原故障归档；U14 超过旧等待限的结果来自缩小释放表的受控试验。 |
| 229、231、234、235、237 | [G27](../analysis/2026-12-01-rca-g27-app-library-paging.md)：行绘制定时已合入；四线程未缩短资源库三拍间隔，融合缩放变慢。暂停独立计时载荷。 |
| 230、232、233、236 | [P14](../analysis/2026-12-01-rca-p14-sensors-last-mile.md)：已确认空 SUID 和重复文件内容；保留真实卷身份及写入时序的缺口，不重复原样采集。 |
| 238、239、243、244 | [P13 原厂预配归因](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收)：订阅选择及预配候选仍隔离；只读槽位映射无法确认订阅启用决定。 |
| 241、245、246 | [P13 同会话验收](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收)：扩展读取格式已通过真机对照；NAS 应答匹配与顺序已有宿主回归。实卡仍为 `DETECTED`，未触发 `task-241` 隔离候选的额外 NAS 查询；该候选未进入现行内核。现行日志缺少 NAS 提交、匹配应答与会话失效的关联记录，被动观测尚未实现。同会话注册和实际业务仍待验收。 |
| 240、242 | [M1](../analysis/2026-12-01-rca-m12-software-decode.md)：受控拒绝后可停流、关闭并新开会话；不为拒绝标记单独启动。原应用与同会话换尺寸保留。 |
| 247 | [M18](../analysis/2026-12-01-rca-m2-camera-ae-convergence.md)：停止计数已实现并过宿主，随相机切换专项验收；历史进程重启首因仍缺。 |
| 248 | [红果全屏](../analysis/2026-12-01-rca-m12-software-decode.md)：隔离候选四角读回通过，原应用及候选开机稳定性尚未验。 |
| 249 | P19 开机亮度抖动已验收并关闭，无须重复启动。 |
| 250 | 本次审计；状态归入上面对应问题及 Teamwork 卡。 |
