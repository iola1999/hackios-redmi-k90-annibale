# 文档入口

项目概况见[仓库 README](../README.md)，维护规则见 [AGENTS.md](../AGENTS.md)。本文按用途和主题索引项目文档；专题中的版本、日期与验证范围决定其适用条件，设备操作以当前手册为准。

## 1. 当前进展、任务与决策

- [开放 Issue 核查与真机回归（2026-12-30）](progress/2026-12-30-issue-audit.md)记录首查 23 个问题的原始场景、版本、实测范围和关闭情况。
- [iDroid 参考项吸收计划与 120 Hz 流畅度专项（2026-12-27）](plan/2026-12-27-idroid-absorption-plan.md)：汇总 Wave 5 十二条参考项吸收主线（`I1`～`I12`）、120 Hz 桌面滑动掉帧专项（`P-PERF`）、验收门禁与明确排除项。
- [P33 黑屏与复位、P13 来电复测交接（2026-12-26）](progress/2026-12-26-p33-p13-handoff.md)
- [S35 与巨魔打开 IPA 交接（2026-12-26）](progress/2026-12-26-s35-ipa-handoff.md) 记录共享块的回退风险、离线验证结果和真机验收顺序。
- [发布说明](plan/release-next.md) · [更新日志与升级说明](../CHANGELOG.md)
- [v0.3.16 预发布记录（2027-01-02）](progress/2027-01-02-release-v0.3.16.md)。三仓标签、公开附件摘要、macOS／Linux 解包合成结果与未做真机实测的待验范围。
- [v0.3.15 发布记录（2026-12-31）](progress/2026-12-31-release-v0.3.15.md)。三仓标签、附件摘要、独立合成结果及真机验证范围。
- [v0.3.14 撤回记录（2026-12-30）](progress/2026-12-30-release-v0.3.14.md)。主屏横滑时出现横带和上下不同步，主干恢复双路缩放。
- [v0.3.13 发布记录（2026-12-30）](progress/2026-12-30-release-v0.3.13.md)。修复 Apple Auth 后台续签循环并处理 `fmflocatord`；K90 控制改为运行时读取最新 iAuth Release 清单，不再固定兼容包版本；记录构建、宿主校验与未做真机复验的范围。
- [v0.3.12 发布记录（2026-12-30）](progress/2026-12-30-release-v0.3.12.md)。Rootless Apple 账户、iCloud 与 App Store（兼容包 `0.7.0-k90.2`）、早期守护进程注入与启动等待、设备信息/自定义序列号/容量显示；记录使用说明、离线合成校验与升级范围。
- [接近传感器近态掩码与模式处理（2026-12-21）](progress/2026-12-21-sensors-proximity-mask.md)：`0x440` 在 passive HID 路径的 near/far 真机结果，模式变化与剩余验收。
- [UniXNU 参考项吸收进展（2026-12-25）](progress/2026-12-25-unixnu-absorption.md)：图形、无线、相机、亮度、内核与基带共 11 项改动的实现状态、离线验证与真机验收步骤，均未上机。
- [一加平板 2 Pro macOS 参考项吸收与验证进展（2026-12-25）](progress/2026-12-25-erhai-macos-absorption.md)：参考对照候选项的吸收、跳过与真机验证状态。
- [v0.3.11 发布记录（2026-12-29）](progress/2026-12-29-release-v0.3.11.md)。Irisin RootHide 原生 `.jbroot` 契约适配与 OwnGoal 实测跑通、内核 `MiniAMFI` 支持、「K90 控制」1.4（5）中英文双语与原生 USB 守卫策略更新。
- [v0.3.10 发布记录（2026-12-29）](progress/2026-12-29-release-v0.3.10.md)。#90 第三方 VPN 认证修复、Sileo 安装与「彻底清除」修复、「K90 控制」1.3 与 Irisin 入口、图形合成优化及真机刷入验收。
- [v0.3.9 发布记录（2026-12-28）](progress/2026-12-28-release-v0.3.9.md)。蜂窝、指纹和原生 USB 保护的验收范围，三种引导格式与公开附件校验。
- [v0.3.8-bb.1 蜂窝网络预发布记录（2026-12-28）](progress/2026-12-28-release-v0.3.8-bb.1.md)。#83 首次连接时序、诊断和原机复测范围。
- [v0.3.8 发布记录（2026-12-28）](progress/2026-12-28-release-v0.3.8.md)：原生 USB（`usbmux`）零待机功耗运维侧通道、本机沙盒隔离、`K90Remote` 与 `k90auto` 自动双通道及持久原生 USB 闪存启动实机验收。
- [v0.3.7 发布记录（2026-12-28）](progress/2026-12-28-release-v0.3.7.md)：钥匙串类密钥 TrustZone 硬件绑定加密、默认实况照片与原彩／夜览硬件 PCC、VP9／AV1 120 FPS、锁屏编辑器与显示修复、120 Hz 默认加速、蓝牙外接 HID 与原生 USB 合成支持，发布包校验与真机验收。
- [v0.3.6 发布记录（2026-12-27）](progress/2026-12-27-release-v0.3.6.md)：系统相机 1080p 录像、Siri 音频路由、APFS 写时复制克隆、内置 K90 控制应用、一机一码标识、屏下指纹与 120 Hz 流畅度，发布包校验与真机验收。
- [v0.3.5 发布记录（2026-12-25）](progress/2026-12-25-release-v0.3.5.md)：待机功耗、桌面流畅度、传感器与定位、蓝牙耳机，发布包校验与唤醒回归。
- [v0.3.4 发布记录（2026-12-20）](progress/2026-12-20-release-v0.3.4.md)：锁屏密码、蓝牙、基带、录屏与游戏渲染的验证范围，发布包构建和合成校验。
- [v0.3.3 发布记录（2026-12-16）](progress/2026-12-16-release-v0.3.3.md)：亮度跳变、PiliPlus 播放和照片墙纸修复，发布包校验与 120 Hz 手势复测。
- [内核性能悬浮窗（2026-12-19）](progress/2026-12-19-framebuffer-performance-overlay.md)：内核合成性能监控、横竖屏旋转、运行时开关与真机验收。
- [issue 29 控制中心录屏修复（2026-12-17）](progress/2026-12-17-issue29-screen-recording.md)：`AVAssetWriter` 调用方与 `mediaplaybackd` 的双边编码器注册，真机录屏验收。
- [v0.3.2 发布记录（2026-12-14）](progress/2026-12-14-release-v0.3.2.md)：Iris 硬件编码、Mac 原版接收器投屏和发布包校验。
- [v0.3.1 发布记录（2026-12-14）](progress/2026-12-14-release-v0.3.1.md)：构建与下载校验、隔空投送发现、PiliPlus 显示、镜像列表和基带重启复测。
- [体验与性能问题清单](backlog/experience-and-performance.md)汇总原场景验收、剩余条件、关闭记录与仓库问题编号。阶段验收范围与清单行数见[清单 §7](backlog/experience-and-performance.md#7-近期研究的归属与验收范围)。
- [K90 已知问题修复与验收计划](plan/2026-12-03-issue-fix-sweep.md)：现行优先级、分工和真机验收安排。
- [进度表](plan/2026-10-23-tracking.md)：项目状态与已完成阶段。
- [P13 蜂窝数据接手记录（2026-12-13）](progress/2026-12-13-task9-start-handover.md)：WDS Start 拒绝、档案读写复核、IPA 初始化差异及验收范围。
- [蜂窝网络与天气的遗留问题和后续方向（2026-12-08）](plan/2026-12-08-cellular-weather-followup.md)：当前基带接入方式、注册停顿、短信、信号格、4G 选项、移动数据、sapd 与 Mescal 转发的现状和候选方向。
- [S12 天气预报加载与桌面组件刷新技术设计（2026-12-21）](plan/2026-12-20-s12-mescal-forwarding-design.md)涵盖离线复核、请求竞速、旧缓存查询、作业回读与首帧验收；§11 记录 12-25 天气签名本机化立项（例外条文草案待确认，不实现）。
- [S12 天气查询延迟与桌面组件异常：根因与解决方案分析（2026-12-21）](analysis/2026-12-21-s12-weather-root-cause-options.md)：汇总 4 秒竞速配置、组件签名与缓存完整性、SAPd 职责以及各解决路径的边界。
- [S12 天气系统真机基线（2026-12-21）](progress/2026-12-21-s12-weather-device-baseline.md)：现有载荷的主程序 CloudKit 回退、组件 CoreLocation 等待与 chronod watchdog 记录。
- [待办与候选](backlog/README.md)：按系统、图形、多媒体、外设、工程查找技术细节和候选。
- [12 月 2 日真机复测](progress/2026-12-02-device-fixes.md)：接近传感器、手电温控、照片后台任务，以及 USB 启动期间的桌面重启。
- [11-29 批 29 用户可感知问题](progress/2026-11-29-batch29-results.md)：触觉 FIFO 流式播放、后摄对焦马达双向驱动、GPU 地址空间回收、开机管线预热的优先级反转、充电判据与浮充电压、传感器 listener 与基带设备树节点（s1a～s2d）。
- 历史交接：[11 月 30 日](progress/2026-11-30-handoff.md)、[11 月 29 日](progress/2026-11-29-handoff.md)、[11 月 24 日](progress/2026-11-24-handoff.md)。保留当时的构建、实测和待办，执行顺序以现行计划为准。
- [v0.2.0 后续执行批次与待办汇总（2026-11-16）](plan/2026-11-16-followup.md)：相机、性能、工具链、存储与背光的原分工和验收记录。
- [系统后续事项](plan/2026-11-12-system-followup.md)：早期系统批次的执行安排。
- [性能与原生硬件对齐改造方案（2026-11-14）](plan/2026-11-14-performance-and-native-alignment-plan.md)：全仓 18 项过渡方案与性能瓶颈的具体架构设计和分批切分。
- [架构总览](plan/architecture.md)：代码分层、接口与职责。
- [路线图](plan/2026-10-26-roadmap.md)：系统与图形路线选择、约束和验收目标。
- [11-05 用户确认的方向](plan/2026-11-05-next-work.md)：原始要求与后续结果入口。
- [相机设计与硬件资源](plan/camera-plan.md)：早期设计依据，当前结果与待办由文内链接维护。

## 2. 使用、开发与设备操作

- [体验说明](user-guide.md)：Release 合成、安装与日常使用。
- [K90 控制使用指南](k90-control.md)介绍电源、性能、悬浮窗、指纹、无根环境和 Apple 账户与 App Store 入口的用法。
- [Apple 账户、iCloud 与 App Store 使用指南（K90）](apple-account-guide.md)：仅支持 Rootless（不支持 RootHide）；安装 Apple Auth 兼容包、开启插件注入、登录 Apple 账户、从 App Store 下载应用和导入 FairPlay 授权的步骤与限制。
- [开发指南](development.md)：源码构建、打包与发布。
- [Release 执行清单](plan/release-checklist.md)：每次发版的步骤、检查点和历次发版遇到的问题。
- [容器环境](../docker/README.md)：容器承担的构建步骤和环境要求。
- [k90auto 工具说明](../tools/k90auto/README.md)：主机工具的参数、产物与运行方法。
- [K90Remote 远控小窗](../tools/k90remote/README.md)：macOS 远控应用的构建、操作、自检与横竖屏检测原理（orientprobe 部署与 MIG 方向查询）。
- [分区备份与恢复](backup/README.md)。
- [双系统分区与持久化部署](plan/dual-boot-setup.md)。
- [引导目标切换 SOP](plan/device-boot-target-sop.md)。
- [真机调试手册](plan/device-test-playbook.md)。
- [真机轮运行规则](plan/k90auto-run-protocol.md)。
- [排查与协作手册](plan/debugging-and-collaboration.md)。
- [性能、画面与基本功能故障排查 SOP](plan/debugging-sop.md)。从用户动作选指标、核对运行产物、设计对照和判断何时撤回候选。
- [经验整理 Prompt](plan/experience-review-prompt.md)。
- [只读反编译分析 Prompt](plan/readonly-analysis-prompt.md)。交给只做只读工作的模型，用本地 iOS 文件、设备树和 idalib 提前查清待办需要的苹果原生契约，含并行拆分与主会话审阅步骤。
- [12 月根因复核与逐项结论](analysis/2026-12-02-rca-review.md)，包含本轮实测边界和待核条件。
- [全量问题根因排查 Prompt](plan/root-cause-sweep-prompt.md)。交给可以操作真机、整夜无人值守运行的 agent，逐个查清待办里全部未结问题的根因，只做实验与记录、不修复，含任务队列、探针隔离与主会话审阅步骤。
- 只读 CI 提示词模板：[Issue 分诊](../.github/prompts/issue-triage.md)、[PR 审查](../.github/prompts/pr-review.md)（严格只读信任边界、隐私与原生对齐红线核查）。

## 3. 构建、版本与工程维护

- [仓库公开与隐私检查记录](analysis/2026-10-23-open-source-readiness.md)。
- [iOS 26.6.2／27.0.1 与 XNU 的内核接口差异（静态分析，2026-10-26）](analysis/2026-10-26-ios26-27-kernel-abi.md)。
- [iOS 27 升级前瞻笔记：内核 ABI 与用户态契约变化（ENG-12 / ENG-17，2026-12-27）](analysis/2026-12-27-ios27-forward-notes.md)：汇总 26/27 内核接口差异与 `24B156` 用户态系统服务变化，明确维持 iOS 26.6.2 主线与未来原生适配原则。
- [26 线 arm64e 用户态产物的宿主构建路径（2026-10-28）](analysis/2026-10-28-arm64e-userland-build-path.md)。
- [方案架构审查与全面建议（2026-11-08）](analysis/2026-11-08-architecture-review.md)。
- [用户态与驱动隐式状态机收敛及超长文件拆分（2026-11-09）](analysis/2026-11-09-implicit-state-machines.md)。
- [全工作区早期过渡方案与性能瓶颈源码审计（2026-11-14）](analysis/2026-11-14-temporary-architecture-audit.md)。
- [多轮代码、提交与真机回归审查记录（2026-11-15）](analysis/2026-11-15-code-and-commit-review.md)。
- [annibale UEFI 与 loader 镜像构建](analysis/annibale-uefi-build.md)。
- [内核启动参数目录](analysis/boot-args.md)。
- [跨层契约登记表与 Mac 原生 ABI 回归框架](contracts/README.md)：集中校验 `kern.annibale.*` sysctl、自定义 IOKit selector、`notifyd` 通道与 NVRAM 白名单，并提供 Mac XNU 与 HackiOS 双向 ABI 回归入口。
- [单文件固件制备工具 `k90prep`、Android 伴侣 App 与双系统文件交换设计（2026-12-27）](plan/2026-12-27-k90prep-companion-and-dualboot-share.md)：纯 Go 零依赖 `k90prep`、无 Gradle 的 Android root 双系统伴侣与双系统共享交换方案。
- [xnu-8796 内核的 Linux 容器构建](analysis/kernel-build-linux.md)。
- [Mesa 26.2.5 移植层（rebase-26）](analysis/mesa-rebase-2026-10.md)。

相关轮次记录：

- [26 线 userland 的架构要求与容器构建的限制（2026-10-28）](progress/2026-10-28-userland-container-build-fix.md)。

## 4. 存储、引导与恢复

- [Android 系统界面异常与编译缓存修复（2026-10-23）](analysis/2026-10-23-android-systemui-recovery.md)。
- [USB 恢复与减少人工按键的调试经验](analysis/2026-10-25-usb-recovery-lessons.md)。
- [无人值守收尾：从 oem stop 到 idle loader 的实测与人工边界](analysis/2026-10-28-unattended-teardown.md)。
- [跨开机保留数据的可行性与实测（2026-11-05）](analysis/2026-11-05-persistence-feasibility.md)。
- [根文件系统：从 UFS 挂载系统卷](analysis/rootfs-strategy.md)。
- [K90 物理内存与 XNU 启动窗口（2026-12-10）](analysis/2026-12-10-k90-memory-window.md)。
- [可写 APFS：事务引擎与 VFS 接入（2026-11-16）](analysis/2026-11-16-apfs-write-path.md)：提交时机、数据写入顺序、与 ramfs 对齐的接口、主机验证和切换 `/private/var` 前的剩余事项。
- [持久化 NVRAM 与 `darwin_nvram` 分区（2026-11-16）](analysis/2026-11-16-persistent-nvram.md)：分区布局、loader 读 bank、`IONVRAMController` 写回、背光变量、改写 GPT 与 AVB 页脚的记录和真机验证。
- [纯 Android（解锁 + Root）从零刷入 K90 HackiOS 的可行性评估（2026-12-27）](analysis/2026-12-27-android-on-device-install-feasibility.md)：逐环节核查基于 Release 预构建包脱离电脑安装的技术链路、原生依赖、五项单机硬边界、工程约束与自动回滚预检演进方向。

## 5. 图形、显示与性能

- [双 BGRA 合成单次面板写入（2026-12-30）](analysis/2026-12-30-framebuffer-bgra-single-write.md)：两个 BGRA 层的软件合成合并为单次行写入，记录宿主像素对照、K90 离屏计时与短视频场景待验收边界。
- [G58 图形着色器提前返回与跨阶段数据类型](analysis/2026-12-30-air-graphics-exits.md)记录 iGhostVT 的异常栈、Ghostty 的 9 个着色器、宿主编译和 K90 启动复测。
- [内核帧缓冲性能悬浮窗（2026-12-19）](analysis/2026-12-19-framebuffer-performance-overlay.md)：面板锁存 FPS 口径、方向链路、合成开销和真机验收。
- [Wave 5 Track I1：Metal 管线预热加固与收窄 NIR 缓存失效键（2026-12-27）](analysis/2026-12-27-wave5-i1-pipeline-prewarm-hardening.md)：内容寻址 blob 去重、两级崩溃隔离、`flock` 分阶段 LRU 清理、前台让出与按编译器哈希收窄缓存键。
- [Wave 5 Track I2：Metal、AIR 与 OpenGL ES 底层契约对齐与 120 Hz 显示链路静态审计（2026-12-27）](analysis/2026-12-27-wave5-metal-air-gles-contracts.md)：`threadgroup` 共享内存并行归零、`DontCare` 帧缓冲自读归零与 `0039` 兼容、分离深度/模板同步、延迟 MSAA 跨格式解析、VFX 不透明指针反射、`CA_VIBRANT_CLAMP_LIMIT` 静态核实与 A830 GMEM 局部重绘审计。
- [刷新时钟对齐与滚动功率（2026-12-22）](analysis/2026-12-22-display-clock-and-scroll-power.md)：QuartzCore 显示时钟、零拷贝扫描输出、面板与 Wi-Fi 芯片休眠、GPU 帧间断电、大核停用，以及与原厂 Android 的电量计对照。
- [息屏待机功耗与芯片级睡眠（2026-12-23）](analysis/2026-12-23-soc-sleep-standby.md)：晶振与内存在普通空闲中停下的条件、各模块的阻止原因与修复、唤醒引脚、蓝牙带内睡眠，以及与原厂的电池供电对照。
- [P23 第二阶段研究计划（2026-12-14，待评审）](plan/2026-12-14-p23-power-and-frame-pacing.md)：同机息屏与亮屏静置功耗、后摄附近温升、两页主屏横滑的帧间隔和跟手延迟。
- [A830 GPU 启动参考](analysis/2026-10-24-a830-command-startup.md)。
- [IOMobileFramebuffer 的 selector 名字与 iOS 26.6 完整表](analysis/2026-10-28-iomfb-selector-names.md)。
- [iOS 26 QuartzCore 静态分析：窗口服务器虚表、槽位与刷新周期（2026-10-29）](analysis/2026-10-29-quartzcore-vtable-26.md)。
- [键盘区域拖动卡顿只读分析（2026-11-30）](analysis/2026-11-30-ro-keyboard-drag-backdrop.md)：键盘背板捕获组 `UIKBBackdropGroupName`、Glass 与 legacy 模糊参数、键盘手势族和 QuartzCore backdrop 捕获路径，列出 G35 的候选原因。
- [IOSurface selector 17 通知契约只读分析（2026-11-30）](analysis/2026-11-30-ro-iosurface-selector17.md)：selector 17／18 是 use count 归零通知的登记与移除，异步结果第二个标量为 surface ID，直接调用方只有 RenderBox 与 ARKitCore，列出 MiniIOSurface 的最小契约。
- [IOSurface selector 17／18 内核契约只读分析（2026-11-30）](analysis/2026-11-30-ro-iosurface-kernel-selectors.md)：kernelcache 中 IOSurfaceRootUserClient 的两张 60 项 selector 表、selector 17 登记的全局链表与重复登记返回值、两个 use count 类别各自从 1 变为 0 时由用户态 trap 进内核，以及项目缺少的 28 个 selector。
- [冻结样本与卡顿根因只读分析（2026-11-30）](analysis/2026-11-30-ro-freeze-sample-analysis.md)：键盘拖动冻结时 backboardd 全部空闲；控制中心与回桌面长帧没有线程样本的原因；开机约 8.4 s 落在 backboardd 主线程等待 SpringBoard 的窗口，Accessibility 加载只用 0.36 s。
- [性能采集方案只读分析（2026-11-30）](analysis/2026-11-30-ro-perf-capture-plan.md)：G12、G27、G29、G10、G35、P22、ENG-15、ENG-16、M11 的真机采集步骤、判据与三批轮次编排。
- [性能采集前置条件只读分析（2026-11-30）](analysis/2026-11-30-ro-perf-capture-feasibility.md)：纯触摸进入设置搜索页的步骤、QuartzCore `CA_DUMP_BACKDROPS` 的读取与 PNG 落盘机制，以及 `ANNIBALE_PASS_LOG` 的实现已不在可考历史中、需要重写。
- [backboardd 合成路径的处理器开销（2026-10-31）](analysis/2026-10-31-compositor-cpu-path.md)。
- [每次开机都是首次开机（2026-10-31）](analysis/2026-10-31-every-boot-is-first-boot.md)。
- [锁屏壁纸：MercuryPosterExtension 的渲染链路（2026-10-31）](analysis/2026-10-31-mercury-wallpaper.md)。
- [120 Hz 手势帧率的耗时瓶颈（rt2 离线分析，2026-11-01）](analysis/2026-11-01-120hz-gesture-bottleneck.md)。
- [GPU 升频之后的长帧（2026-11-02）](analysis/2026-11-02-120hz-after-gpu-clock.md)。
- [状态栏时间与电池的横向位置](analysis/2026-11-02-status-bar-layout.md)。
- [ir3 磁盘缓存跨开机实测与根因修复](analysis/2026-11-09-ir3-disk-cache.md)。
- [性能日志核查：持久化、缓存、显示计时与调频（2026-11-13）](analysis/2026-11-13-performance-log-review.md)。
- [瞬态渲染回归、桌面图标与服务阻塞定位修复（2026-11-17）](analysis/2026-11-17-transient-render-and-icon-fixes.md)。
- [G37：王者荣耀对局的地面缺失、闪退与渲染异常（2026-12-08）](analysis/2026-12-08-rca-g37-honor-of-kings-rendering.md)：32 位 GPU 地址与 KVA 限制、AIR 顶点缓冲引用计数泄漏、灵动岛遮罩写合并回读掉帧与 PVRTC 纹理支持。
- [G39：PiliPlus 文字与图标空白（2026-12-14）](analysis/2026-12-14-rca-g39-impeller-binning.md)：Flutter Impeller 字形绘制、Adreno 分箱阶段的位置寄存器查找与像素回归。
- [G40：OpenGL ES 注册表属性缺失导致 PiliPlus 播放闪退（2026-12-14，12-15 归档）](analysis/2026-12-14-rca-g40-opengles-registry.md)：GL renderer 发现属性、GLVM shader 流、OpenGL 私有渲染状态与 PiliPlus 原路径验收。
- [G44：原神进入场景后白屏（2026-12-17）](analysis/2026-12-17-rca-g44-genshin-texture-type.md)：Metal 纹理维度绑定契约、49 项原生对照矩阵与命令缓冲全失败因果链。
- [G45：原神在 ir3 编译 `uclz` 时退出（2026-12-18）](analysis/2026-12-18-rca-g45-genshin-ir3-uclz.md)：五份崩溃报告、直接启动复现、`Unhandled ALU op: uclz`、`0037` 后端补丁与 varying/uniform 宿主回归。
- [G46：原神进入 3D 场景后的残余渲染异常（2026-12-18）](analysis/2026-12-18-rca-g46-genshin-residual-rendering.md)：压缩纹理 usage、cube 渲染附件、Stencil8 创建与纹理 copy 格式四条待核契约。
- [G47：原神兼容模式画面冻结（2026-12-18）](analysis/2026-12-18-rca-g47-genshin-compat-shadow.md)：颜色纹理比较采样的原生 texel 语义、command buffer 冻结因果链与运行时校验修复。
- [K90 图形性能基准（2026-12-28）](analysis/2026-12-27-idroid-reference-review.md#10-k90-真机对照2026-12-28)区分常规手势、10 位半屏视频、双 BGRA 实验和管线预热。早期版本对照见[四场景手势基线与 v0.3.3 复测](analysis/2026-12-09-ui-gestures-120hz-baseline.md)。
- [温控策略对齐与 Geekbench 7／120 Hz 手势实测（2026-12-15）](analysis/2026-12-15-thermal-policy-and-geekbench7.md)：四核与七核温控对照、120 Hz 手势及 [12 月 30 日六核跑分和跑后温度](analysis/2026-12-15-thermal-policy-and-geekbench7.md#21-12-月-30-日六核日常配置)。

相关轮次记录：

- [A830 GPU 加速桌面（iOS 16.5，2026-10-25～26）](progress/2026-10-26-gpu-desktop-acceleration.md)。
- [iOS 26 可用桌面：解锁、着色器编译、GPU 挂起与图标渲染（2026-10-29 夜～10-30）](progress/2026-10-30-ios26-usable-desktop.md)。
- [iOS 26 开机次序、处理器占用与滑动性能（2026-10-31）](progress/2026-10-31-boot-order-and-performance.md)。
- [120 Hz 与上游做法的真机轮次（2026-11-01）](progress/2026-11-01-120hz-rounds.md)。
- [120 Hz 手势帧率的无人值守轮次（2026-11-02）](progress/2026-11-02-120hz-gpu-clock-rounds.md)。
- [2026-11-08 framebuffer-fetch 探针与设备恢复状态](progress/2026-11-08-fbfetch-validation.md)。
- [2026-11-08 下午性能回退 A/B](progress/2026-11-08-performance-regression.md)。
- [2026-11-08 组件特化 AIR 采集与 draw 关联](progress/2026-11-08-widget-air-dump.md)。
- [2026-11-08 组件解锁转场密集采集与目标 AIR 候选](progress/2026-11-08-widget-dense-transition.md)。
- [2026-11-08 组件 sync draw 与首次黑化关联](progress/2026-11-08-widget-sync-log.md)。
- [锁屏与静置发热治理及显示图形管线优化跟踪（2026-11-09）](progress/2026-11-09-thermal-and-pipeline-optimization.md)。

## 6. 启动服务、应用与系统契约

- [mobileactivationd 全局激活态伪装：上游对照与 K90 实现（2026-12-29）](analysis/2026-12-29-mobileactivationd-activation-spoof.md)：HakiOS、NX789J、iDroid、UniXNU 的做法对照，K90 激活态查询链与 `mobileactivationd` 注入实现。
- [爱思助手验机报告的环境缺口分析（2026-12-29）](analysis/2026-12-29-i4tools-verification-data-gaps.md)：`mobile_diagnostics_relay` 的 `MobileGestaltKeys`／`IORegistry` 数据路径、K90 缺失的电池/相机/屏幕/存储/面容数据与补齐边界。
- [S32 还原所有设置后进度条停滞（2026-12-14）](analysis/2026-12-14-s32-reset-settings.md)。
- [无 SEP 守护进程与 `memorystatus`／`jetsamproperties` 核查（2026-12-27）](analysis/2026-12-27-wave5-no-sep-daemons-and-memorystatus-audit.md)：无 SEP 崩溃循环清理、非标准 iOS 变体遮蔽修复，以及 `bindfs` 隐藏 `com.apple.jetsamproperties.V57.plist` 的定位与分阶段落地。
- [S33 锁屏密码设置入口无界面（2026-12-19）](analysis/2026-12-19-s33-passcode-ratchet.md)：iOS 26 密码修改授权链、`DimpleKey_PassChange` ratchet 分支、`AppleCredentialManager` 缺失与上游 keybag 对照。
- [第三批存储、生物识别 ACL、EL0 时钟与蓝牙会话修复分析（2026-12-27）](analysis/2026-12-27-wave3-sys-apfs-touchid-s19-bt.md)：Touch ID 23G90 DER ACL 与 `ModuleACM` 契约、EL0 `CNTVCT_EL0` 策略、蓝牙会话释放等待及 Android 17 `IBootControl` 核对。
- [K90 原生 iOS 系统控制与持久化设置 App 技术设计（2026-12-27）](plan/2026-12-27-ios-control-app-design.md)：`AnnibaleControl.app` 与 `annibale-settingsd` 权限边界、设置目录、原子 plist 持久化、灵动岛与指纹样式配置。
- [「K90 控制」可选无根越狱、插件注入与设置扩展设计（v0.3.6 后规划，2026-12-27）](plan/2026-12-27-control-app-rootless-and-settings-expansion.md)：基于 `darwin_var` 可写 APFS 的 Irisin 布局选择和原有 Sileo 环境管理、独立 `插件注入`（`ElleKit` + `libannibale-tweaks.dylib`）、崩溃循环自动安全模式、单次 NVRAM 安全模式与设置项全量对照审计。
- [K90 的 iAuth 方案移植与 Apple 账户、App Store 接入设计（2026-12-29）](plan/2026-12-29-iauth-k90-port-design.md)：采用 iAuth 用户态路线，独立 GPL-3.0-or-later 包通过 GitHub Release 分发、K90 控制校验安装；记录 Rootless/ElleKit 用户流程、组件适配、验收与 APNs 排除范围。
- [开机早期文件操作延迟与 App Store 安装排查（2026-12-30）](analysis/2026-12-30-early-boot-io-latency.md)记录 #102 的低优先级 I/O 限速、UFS 介质与进程类别对照、K90 无探针启动，以及安装与启动失败的分段计时。
- [#62 265 秒 workqueue 锁超时根因分析与加固方案（2026-12-27）](analysis/2026-12-27-rca-62-wq-lock-timeout.md)：`touchid1-fp-stage1` 溯源、MPSS 崩溃日志风暴放大机制与 `console_write()` 单锁批量写入加固。
- [钥匙串类密钥真实加密设计（2026-12-25）](plan/2026-12-25-keychain-class-key-design.md)：AES-256 密钥包装、TrustZone HWKM 与设备密码派生、keybag 迁移不变量与分阶段验收（S23）；HWKM 可用性等待真机核实，本批不实现。
- [桌面只有 2 个图标：启动参数丢了 launchd 缓存（2026-10-28）](analysis/2026-10-28-ios26-icon-model-and-launchd-cache.md)。
- [iOS 26 镜像里「job 在、程序不在」的全量对照](analysis/2026-10-28-launchd-programs-audit.md)。
- [inheritance port 失败的来源：16.5 launchd 与 26 内核的线上格式错配（2026-10-29）](analysis/2026-10-29-inheritance-port-16v26.md)。
- [开机后的处理器占用与 launchd 任务集（2026-10-31）](analysis/2026-10-31-launchd-jobs-and-boot-cpu.md)。
- [Spotlight 崩溃循环与系统镜像里缺的模型（2026-10-31）](analysis/2026-10-31-spotlight-crash-loop.md)。
- [历次反馈与验收状态复核](analysis/2026-11-08-issue-reassessment.md)。
- [用户态崩溃报告](analysis/2026-11-09-crash-reports.md)。
- [注入钩子清单](analysis/2026-11-09-injection-hooks.md)。
- [应用安装的签名](analysis/2026-11-09-ipa-codesign.md)。
- [Safari 下载与「我的 iPhone」：FileProvider 对文件系统的要求](analysis/2026-11-09-safari-download-fileprovider.md)。
- [持久化、温度与应用管理核查（2026-11-12）](analysis/2026-11-12-system-contracts.md)。
- [FairPlay 与 App Store 可行性及第三方仓库调研（2026-11-27）](analysis/2026-11-27-fairplay-appstore-feasibility.md)：含 11-29 补充的爱思助手、AltStore、SideStore 与 TrollApps 评估。
- [K90 自定义应用商店备选方案（2026-12-11）](analysis/2026-12-11-appstore-alternative.md)：APP、iPadn 与 NX789J Wave 43 的适用范围，以及全程在 K90 完成的授权缺口。
- [NX789J APNs 方案与 K90 移植边界（2026-12-11）](analysis/2026-12-11-nx789j-apns.md)：设备侧 `apsd` 身份路径、一次性外部 macOS 初始化、NX789J 已记录的验证范围及 K90 尚缺条件。
- [APNs 推送本机化设计（2026-12-25）](plan/2026-12-25-apns-design.md)：第三方应用远程推送的身份签发路线、设备侧 `apsd` 接入、进程内替换的例外条文草案与可行性卡点（S22）。

## 7. 硬件、网络与多媒体

- [音频停用流与相机对焦的宿主修复（2026-12-30）](analysis/2026-12-30-audio-camera-host-fixes.md)：记录 #95 停用流旧回调与重复写入、#101 锁焦和重复纹理置信度的宿主验证与待验收边界。
- [iOS 26 CommCenter 与基带桥接设计（2026-11-29）](analysis/2026-11-29-baseband-commcenter.md)：ABM 查找的 IOKit 服务与通道、QMUX 与 QRTR 的转发、设备树 `baseband` 节点判据、固件目录与分轮验证方案。
- [K90 电源、系统休眠与 USB 热插拔详细设计（2026-12-21）](plan/2026-12-21-power-sleep-usb-design.md)覆盖 P9 多核下线与唤醒、P11 面板命令和 DSI 传输、P23 联网功耗对照，以及 P25 固件事件与资源归属。
- [P20 关机与侧键链路、#54 熄屏唤醒收敛及 P9 第二阶段设计（2026-12-27）](analysis/2026-12-27-p20-shutdown-sidebutton-and-54-wakeups.md)：熄屏分层节拍、锁外休眠 HUD、`PMK8550` RTC 唤醒、`pon_hlos` 关机链路与 `ANNBNXT1` 启动切换编解码。
- [K90 指纹（Touch ID）能力可行性与详细设计（2026-12-20）](plan/2026-12-20-touchid-fingerprint-design.md)整理了小米 `mi_fp.ko` 与板级资源、23G90 平台判定和服务端调用链，列出真实录入、应用认证与锁屏各自的前提及验收步骤。
- [当前刷入 iOS 启用 Touch ID 的可行性与门槛（2026-12-25）](analysis/2026-12-25-touchid-feasibility.md)用同版 OTA 的厂商 HAL 与 TA 定因：采集与模板在 TrustZone 内，`mesa` 设备树节点是平台判定的单一开关，给出硬件 bring-up、`BiometricKit` 直连、应用认证与锁屏解锁的门槛分级和所需改造。
- [P15 指纹录入排查流程复核（2026-12-26）](analysis/2026-12-26-p15-enrollment-review.md)核对真机轮次和阶段提交，列出第二阶段无响应的复测条件与留机检查项。
- [Wave 3 P15 第二指录入与应用生物识别认证审计（2026-12-27）](analysis/2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md)记录 23G90 `BKDevice` 扩展锁定状态、`LACBiometryHelper` Apple Pay 用途过滤、`BiometricKitXPCServer` 目录重装与录入提交回滚契约。
- [P13 蜂窝尾项技术设计：IPA Q6 GSI 停机、MPSS SSR 与剩余验收（2026-12-20）](plan/2026-12-20-cellular-p13-remainder-design.md)：IPA 5.5 Q6 EE1 通道表、`gsi_halt_channel_ee` 寄存器序列、SSR 重启判定、弱信号／无卡／RPMB／界面验收矩阵与回退顺序。
- [Wave 3 蜂窝基带 `#66` 协查与 IPA GSI RX 缓冲回收分析（2026-12-27）](analysis/2026-12-27-wave3-cellular-p66-ipa-audit.md)：`MobilePhone`/`TelephonyUtilities`/`callservicesd`/`CommCenter` 边界、SM8750 SS3 唤醒核对、IPA RX 错误完成缓冲泄漏修复、`#62` 控制日志节流与 R2 `modem_ssr_force` 硬复位复盘。
- [Wave 4 专题分析：`#10` 澎湃 OS 4 固件兼容性核查与双卡基带链路审计（2026-12-27）](analysis/2026-12-27-wave4-hyperos4-and-dualsim-audit.md)：澎湃 OS 4 分区长度钳制与 FAT16 边界加固、四大中文运营商包与广电 VoNR 约束核查，以及 UIM `0x0032`/`0x002F` 扩展 TLV、热插拔 IMSI 清理与 `sub >= 2` NAS 隔离修复。
- [Wave 4 专题分析：#28 开放 Wi-Fi Captive Portal 全链路审计与 P27/P28 修复（2026-12-27）](analysis/2026-12-27-wave4-wifi-captive-portal-audit.md)：23G90 Captive Portal 链路核对与 `init.c` `purplebuddy.sentinel` 预创建，以及 P27 6 GHz 扫描泄漏过滤、初始国家码等待和 P28 `_buildRSNIE` TKIP 组播修复。
- [P14 传感器两条主线：IMU 与环境光／接近的详细分析与设计（2026-12-20）](plan/2026-12-20-sensors-imu-als-design.md)：SSC 现有订阅与公开数据面、CoreMotion／CoreBrightness／backboardd 消费契约、上游 HakiOS 对照、运动环形缓冲与采样率策略、后置光感与 registry 持久化设计。
- [Wave 5 Track I4：K90 前置 CCT 传感器与 CIE 1931 彩色环境光适配（2026-12-27）](analysis/2026-12-27-wave5-truetone-color-als.md)：ADSP SSC `cct_front` 订阅、V3 环境快照与 `CoreBrightness` `ALSSensorType=9` 彩色环境光契约。
- [运动传感器 HID 接入与方向服务隔离（2026-12-21）](progress/2026-12-21-sensors-motion-hid.md)：accel/gyro/mag 虚拟服务、CoreMotion 属性请求、公开 `CMMotionManager` 与 `CMMagnetometerData` 回调、SPU 6-axis provider、`CMDeviceMotion` 与 Safari 横屏最终真机结果，以及独立方向服务隔离记录。
- [P14 deviceMotion 与 SPU 驱动接口分析（2026-12-21）](analysis/2026-12-21-p14-device-motion-spu.md)：23G90 的 52 字节 type-3 报文、`IOHIDEventServiceFastPathClass` 接口、虚拟 HID 事件回调与 FastPath 的关系，以及旧零样本报文的静态对照。
- [P14 deviceMotion SPU provider 详细设计（2026-12-21）](plan/2026-12-21-p14-device-motion-provider-design.md)：已落地的 provider 结构、type-3 字段布局、6-DoF 互补融合参数、线程边界、构建命令、真机读数和故障定位表。
- [K90 硬件 GPS／GNSS 接入设计](plan/2026-12-20-gps-gnss-design.md)与 [P14 静态复核（2026-12-21）](analysis/2026-12-21-p14-gnss-contract.md)说明 V57 的 Eureka 选择、PDS 客户端分配、LOC 位置与测量转换、星历和真机验收条件。
- [K90 有线充电、快充与电池管理详细设计（2026-12-20）](plan/2026-12-20-charging-design.md) 记录原厂 SC／SY 电荷泵识别分支、Buck 限流、双 NTC 防烧、MCA 事务与 PD 协商、iOS 充电上限及各阶段验收条件。
- [K90 充电 Wave 3 分析：Stage 4 原生 `CHLS` 充电上限、小米原装头掉电根因与 Stage 2 只读探针（2026-12-27）](analysis/2026-12-27-wave3-charging-chls-and-probes.md)：23G90 `PowerUI`／`supports-lotx` 核对、SC／SY 电荷泵 ADC 标度与双 NTC 防烧阈值。
- [K90 温控、调频与热保护详细设计（P10／P11／P12，2026-12-20）](plan/2026-12-20-thermal-clpc-design.md) 涵盖 Tarc 输入、IORegistry 与 CLPC／CPMS 功率请求、SCMI 故障恢复、PMIC LITE、ADC 和 Gen8 ACD。
- [Wave 3 温控、PMIC ADC5 与双簇调度预研及实现准备（2026-12-27）](analysis/2026-12-27-wave3-thermal-pmic-dual-cluster.md)：PMIC ADC5 SPMI 通道映射、硬件转换参数与双簇调度前置约束。
- [P11 双簇拓扑与线程组调度设计（2026-12-20）](plan/2026-12-20-cpu-cluster-scheduling-design.md) 说明现行单簇限制、MPIDR 到 pset 的映射、Edge 默认矩阵、线程组生命周期与对照验收。
- [K90 原生 USB 的可行性与门槛（2026-12-25）](analysis/2026-12-25-native-usb-feasibility.md)：能实现哪些 USB 功能、门槛分级、五项已定决策、苹果组件的命名与接入核对、内核空间余量与扩充办法、同 SoC 参考实现、`lockdownd` 连接来源检查和分阶段顺序。
- [K90 原生 USB 设备模式技术设计（2026-12-20）](plan/2026-12-20-native-usb-design.md)：苹果组件的提取与填入、内核预留段与驻留线、类注册顺序、固件交接与复位、恒等映射、USB2 设备模式及 P26 验收顺序。镜像引用、板级参数和用户态调用见 [S8 静态分析](analysis/2026-12-01-rca-s8-native-usb.md)。
- [原生 USB（usbmux）零待机功耗运维侧通道设计（2026-12-28）](plan/2026-12-28-usbmux-sidechannel-design.md)：持久 `annibale_usb=1` 下的 `AppleUSBDeviceMux` 内核来源核验、瞬时扫描输出截屏、`ANNFAST1` 单次退回 Fastboot、`launchd` `Sockets` 按需守护进程 `annibale-remoted` 与 `K90M` v1 二进制协议。
- [Wave 3 专题分析：P25 热插拔轮询、S8 D0／R0 只读硬件契约与 #31 Type-C 耳机路径（2026-12-26）](analysis/2026-12-26-usbc-headset-and-s8-d0-r0.md)：`loader` 热插拔轮询、DWC3／xDCI 硬件与虚表契约及 Type-C 模拟开关路径。
- [Wave 5 Track I11：外置 HID 外设契约预研与接口设计（2026-12-27）](plan/2026-12-27-external-hid-peripherals-design.md)：键盘、指针、手柄与触控笔的 22 槽位 ABI、防粘键合成、输出反馈去重与 S8／P5 接入路线。
- [K90 蓝牙 HCI、配对与 A2DP 接入方案与详细设计（2026-12-20）](plan/2026-12-20-bluetooth-design.md) 记录 23G90 的 H4 字节流、Skywalk 选项、配对存储和音频等待判据，附 115200 与 3 Mbaud 同载荷对照、故障定位和回退命令。
- [K90 显示：硬件 VSync 与 HBM／EDR 亮度详细设计（2026-12-20）](plan/2026-12-20-display-vsync-brightness-design.md)：`TEAR_COUNT` 高低 16 位语义、硬件刷新通知的传递路径、HBM 命令对与正常档分界、`edr-max-nits`／headroom 发布、温控限幅与逐帧亮度契约，含文件落点、开关与分轮验收判据。
- [iOS 模拟门禁卡的可行性评估与实施方案（2026-12-25）](analysis/2026-12-25-nfc-access-card-feasibility.md)：评估原生 Apple Wallet 路径、独立 iOS 卡片管理（备选）与 SN220U 上电初始化及 eSE 静默刷卡（当前主线），给出 QTEE N0 归属查询、开漏 I2C、最小 NCI 2.x 监听序列与分步验证顺序。
- [K90 非苹果标准外设接入方案与详细设计（2026-12-20）](plan/2026-12-20-nonstandard-peripherals-design.md) 给出红外 HAL 波形与 SE15 发送、NFC 资源归属和标签读取、23G90 原生服务依赖、Type-C 模拟开关、HL7603 升压旁路与功放分型的实施和验收步骤。
- [K90 红外遥控：编码来源、App 与内核接口（2026-12-25）](plan/2026-12-25-ir-remote-app-design.md)：小米电视协议与按键码、移动机顶盒 4 套候选码、试码未命中时的获取方法、驱动与 App 的代码位置、对原内核设计的调整，以及真机验证步骤。
- [BBUpdater 第二阶段与 Sahara 通道只读分析（2026-11-30）](analysis/2026-11-30-ro-baseband-sahara.md)：Sahara 包格式、第二阶段时序与超时、libPCITransport 通道参数，以及在桥里模拟 SBL 的最小路径和边界。
- [传感器 HID 接入契约只读分析（2026-11-30）](analysis/2026-11-30-ro-sensor-hid-contract.md)：backboardd 与 CoreMotion 的传感器匹配条件、加速度计与陀螺仪事件字段、`ReportInterval` 单位、V57AP 传感器节点，以及接近传感器 usage 偏差。
- [充电触感与苹果马达模型只读分析（2026-11-30）](analysis/2026-11-30-ro-charging-haptics.md)：SpringBoard 充电提示的触发条件与 AHAP 参数、`AUHapticsProtection` 马达模型参数来源、`com.apple.audio.hapticd` 的初始化条件。
- [熄屏、系统休眠与唤醒流程只读分析（2026-11-30）](analysis/2026-11-30-ro-sleep-wake.md)：powerd 与 IOPMrootDomain 的睡眠消息顺序、SpringBoard／BacklightServicesHost 亮屏状态机、IOMobileFramebuffer selector 12，以及项目默认拒绝休眠后还缺的平台能力。
- [thermalmonitord 输入、档位与动作只读分析（2026-11-30）](analysis/2026-11-30-ro-thermalmonitord.md)：V57AP 温度输入表、SMC dispatcher 与 IOHID 两条输入路径、热压力档位与动作链，以及 K90 tsens／vadc 的对应关系。
- [AppleSMC 温度分发只读分析（2026-11-30）](analysis/2026-11-30-ro-smc-sensor-dispatcher.md)：AppleSMCSensorDispatcher 的 selector 0～3 结构与 V57 设备树键表、温度值按键透传的编码、`Tarc` 在 V57 走 IOHID 回退，以及项目 AnnibaleSMC 的现状。
- [触感合成锐度、强度映射与 K90 马达参数只读分析（2026-11-30）](analysis/2026-11-30-ro-haptic-synthesis.md)：CoreHaptics 的 sharpness 量化、V57 45 档频率表与增益、K90 hv-haptics 参数和马达 Q 值测量方案。
- [触感事件 ID 数组只读分析（2026-11-30）](analysis/2026-11-30-ro-haptic-event-ids.md)：queryCapabilities 三个事件 ID 数组的生成位置与编码 `LayerTypeID | ZoneTypeID << 8`，充电、键盘、开关的 zone 估算，以及仍缺的 plist 原始值。
- [触觉驱动校准数据只读分析（2026-11-30）](analysis/2026-11-30-ro-haptics-kernel-calibration.md)：AppleHapticsSupportLEAP 读取 TCal、PSCl、CLCL 的方式与回退条件、`AHSFirmwareReadyNotifier` 的发布条件、`/product/haptics` 的消费方，以及功率限制由执行器固件执行。
- [BBUpdater 镜像清单与 Hello mode 跟进只读分析（2026-11-30）](analysis/2026-11-30-ro-baseband-itemlist-followup.md)：38 种 item type 到 Sahara 镜像 id 的映射、提取顺序、由 Done Response 决定是否续传，以及 Maverick 分支。
- [BBUpdater 外层循环只读分析（2026-11-30）](analysis/2026-11-30-ro-bbupdater-outer-loop.md)：回环赋值 256 会被设备 Hello mode 覆盖、`MEMORY[0x2118087F0]` 是 `mav25Plus()`，以及对桥模拟的影响。
- [AppleBasebandPCI 用户态接口只读分析（2026-11-30）](analysis/2026-11-30-ro-baseband-pci-kernel.md)：13 项 selector 表、内核侧不设超时、一次 write 一帧的帧语义、Sahara 通道在内核的建立方式，以及模拟 SBL 时内核侧要满足的行为。
- [ALS 与 IMU 服务匹配条件跟进只读分析（2026-11-30）](analysis/2026-11-30-ro-sensor-hid-followup.md)：CoreBrightness 各模块的环境光入口条件，CoreMotion 加速度计与陀螺仪的 usage 与 `Built-In`／`LocationID` 匹配。
- [HID 服务匹配规则只读分析（2026-11-30）](analysis/2026-11-30-ro-hid-matching-rules.md)：usage 匹配只认 `DeviceUsagePairs`、`IMULocationID` 的来源，以及加速度计、陀螺仪、接近、环境光四类服务必须发布的属性与 input26 现状对照。
- [传感器内核驱动服务只读分析（2026-11-30）](analysis/2026-11-30-ro-sensor-kernel-services.md)：kernelcache 中各传感器驱动与 personality 属性、ALS 与接近事件的内核侧处理、`ReportInterval` 原样转发给 AOP 固件，以及坐标系由固件决定。
- [K90 原厂传感器清单与订阅参数只读分析（2026-11-30）](analysis/2026-11-30-ro-k90-sensor-inventory.md)：原厂传感器与 SSC 数据类型、内核订阅现状、陀螺仪缺口，以及 registry 写回卡在 apps_std `frename`。
- [开发轮拔线复位线索只读分析（2026-11-30）](analysis/2026-11-30-ro-unplug-reset.md)：候选复位路径的排除与保留、s2b 复位时间窗，以及下次真机对照的四组判据。
- [开机后插线无法连接 xnuloader（2026-12-11）](analysis/2026-12-11-usb-hotplug-after-boot.md)：只有开机时已插着的线能枚举，固件插线检测靠定时事件，loader 屏蔽中断后停走；loader 侧方案与待核风险。
- [亮度上限与 EDR／HBM 只读分析（2026-11-30）](analysis/2026-11-30-ro-brightness-edr-hbm.md)：亮度上限的三层来源、EDR 余量公式、V57AP 背光节点数值、K90 正常与 HBM 的 DBV 分界，以及项目需要补发的 EDR 属性。
- [CoreBrightness 能力字典只读分析（2026-11-30）](analysis/2026-11-30-ro-brightness-capabilities.md)：BrightnessControl 组装能力字典的路径、`MaxNitsEDR` 与 headroom 缺键时写入的值、本项目运行时的字典内容，以及开关 EDR 的最少键。
- [亮度属性内核侧只读分析（2026-11-30）](analysis/2026-11-30-ro-backlight-kernel.md)：AppleARMBacklight 发布 IODisplayParameters、`brightness-nits-cap` 两级钳制、V57 背光服务不直接写硬件，以及项目未实现的键。
- [bluetoothd 配对与初始化契约只读分析（2026-11-30）](analysis/2026-11-30-ro-bluetooth-pairing.md)：初始化命令序列、`0x0c5b` 与 Apple ACI 厂商命令、配对用的 HCI 命令，以及 A2DP 的 UART 吞吐风险。
- [M10 录像与多摄根因排查](analysis/2026-12-01-rca-m10-video-encode.md)：Iris 硬件编码、`AVAssetWriter` 远程写入链与剩余相机录像范围。
- [Wave 3 相机录像（#34）与实况照片（Live Photo）23G90 根因分析](analysis/2026-12-27-wave3-camera-video-and-live-photo-audit.md)：`AVGestalt` V57 10-bit 阻塞、`FigCaptureSourceBacking` `HEVC`/`HEIF` 对齐、`BWVideoCompressorNode` `avc1` 属性契约及实况照片 `AppleJPEGDriver` 硬件 JPEG 阻塞分析。
- [录像硬件编码用户态契约只读分析（2026-11-30）](analysis/2026-11-30-ro-video-encode-contract.md)：AVE 插件注册、`AppleAVE2Driver` user client selector 表与 V57 录像编码基线配置。
- [AppleAVE2 内核接口只读分析（2026-11-30）](analysis/2026-11-30-ro-appleave2-kernel.md)：selector 1～10 的结构尺寸、Prepare 0x1a0a0 输入结构的分区，以及 Open 的版本串校验。
- [mediaanalysisd 人脸模型与 ANE 回退只读分析（2026-11-30）](analysis/2026-11-30-ro-mediaanalysis-ane.md)：E5RT 编译期 ANE+CPU 宽限、Espresso 的 `hasANE`／`hv_vmm_present` 平台判断、模型资产状态与人脸链收尾步骤。
- [ANE 内核接口只读分析（2026-11-30）](analysis/2026-11-30-ro-ane-kernel-interface.md)：AppleH16ANEInterface 的两张 selector 表、推理请求只能走直连客户端、ProgramCreate 与 SendRequest 的输入结构和同步方式。
- [annibale（REDMI K90 / SM8750「sun」）真机设备树硬件资源图谱](analysis/annibale-hw-map.md)。
- [annibale 触摸、按键、电量与 CPU 拓扑的硬件读取方法](analysis/2026-10-24-interactive-runtime.md)。
- [MiCode K90 官方内核源码调研（2026-10-24）](analysis/2026-10-25-micode-annibale-reference.md)。
- [K90 Wi-Fi：Android cnss2 的上电与 WLFW 顺序（2026-11-01 实测）](analysis/2026-11-01-android-cnss2-wlan-bringup.md)。
- [K90 音量与声音输出调研（2026-11-02）](analysis/2026-11-02-audio-and-volume.md)。
- [UX-02 与 M3：v0.2.8 播放无声、音量停在最高档与澎湃 OS 4 固件对照（2026-12-12）](analysis/2026-12-12-ux02-speaker-playback.md)。
- [Wave 3 专题分析：#66 通话音频回收与卡死、UX-12 语音备忘录与 #31 Type-C 路由恢复（2026-12-27）](analysis/2026-12-27-wave3-audio-call-teardown-ux12-usbc.md)：通话释放音频会话、语音备忘录采集及 Type-C 耳机路由恢复链路分析。
- [K90 蓝牙接入调研（2026-11-02）](analysis/2026-11-02-bluetooth-bringup.md)。
- [P26：K90 的 CarPlay 可行性与无车验证（2026-12-14）](analysis/2026-12-14-p26-carplay.md)：配件服务、蓝牙与车机热点、USB 角色切换、视频编码和桌面接收端。
- [K90 屏幕亮度调节调研（2026-11-02）](analysis/2026-11-02-brightness-control.md)。
- [蓝牙 3 Mbaud 切换与内置应用退出根因及修复](analysis/2026-11-05-app-exits-root-cause-and-fixes.md)。
- [视频解码调研：H.264／HEVC／VP9 在 iOS 26 移植上的播放与 SM8750 硬件解码](analysis/2026-11-05-video-decode.md)。
- [音频播放、相机适配与视频硬解根因定位及架构设计（2026-11-11）](analysis/2026-11-11-multimedia-root-causes-and-design.md)。
- [多媒体验证结果与剩余问题（2026-11-11）](analysis/2026-11-11-multimedia-validation.md)。
- [相机预览、前摄连续流与拍照处理链修复（2026-11-17）](analysis/2026-11-17-camera-pipeline-and-isp-fixes.md)。

相关轮次记录：

- [K90 手电与震动驱动实测（2026-10-26）](progress/2026-10-26-torch-and-haptics.md)。
- [K90 Wi-Fi：PCIe 根复合体 0 勘察与上电（2026-10-26）](progress/2026-10-26-wifi-pcie-survey.md)。
- [K90 Wi-Fi：WCN7850 固件启动（2026-10-31）](progress/2026-10-31-wifi-firmware-boot.md)。
- [K90 Wi-Fi：ath12k 驱动接入（2026-11-01）](progress/2026-11-01-wifi-ath12k-driver.md)。
- [蓝牙、跨开机保留数据与面板调光（2026-11-05）](progress/2026-11-05-bluetooth-persistence-brightness.md)。
- [默认开机参数、充电状态与安装应用（2026-11-05）](progress/2026-11-05-defaults-and-charging.md)。
- [2026-11-08 音频与组件冷启动诊断](progress/2026-11-08-audio-widget-diagnostics.md)。
- [2026-11-08 候选真机验证与音频服务崩溃定位](progress/2026-11-08-candidate-validation.md)。
- [2026-11-08 Wi-Fi 状态栏灰标与 LQM 事件](progress/2026-11-08-wifi-lqm39.md)。
- [音频播放、相机适配与视频硬解进展记录（2026-11-11）](progress/2026-11-11-multimedia-bringup.md)。

## 8. 上游与同类项目对照

- [小米 15 iOS 26 参考仓库对照（2026-10-31）](analysis/2026-10-31-dada-reference-comparison.md)。
- [hakios 上游 10-27～11-01 的可借用做法](analysis/2026-11-01-hakios-upstream-lessons.md)。
- [上游与同类项目 11-01～11-05 的可借用做法](analysis/2026-11-05-upstream-lessons.md)。
- [上游 HakiOS 2.3.4 更新对比与移植分析（2026-11-06）](analysis/2026-11-06-upstream-2-3-4-analysis.md)。
- [上游与同类项目近期更新对照（2026-11-12）](analysis/2026-11-12-upstream-review.md)。
- [上游 HakiOS 与 UniXNU 专题与工程对照（2026-12-01）](analysis/2026-12-01-upstream-review.md)：拆解 HakiOS `tools/sapd`，对照 APNs、App Store、FairPlay 天气签名与原生 USB 的三方现状及边界，并梳理两家上游的工具链与工程实践。
- [上游 hackios uefi 0.8.0 与 darwin 分支对照（2026-12-18）](analysis/2026-12-18-upstream-uefi-0.8-review.md)：`fb_calm_hz` 空闲限帧、热限频联动背光与 scanout 生命周期为可借鉴项，零拷贝 scanout 与固件分区直读需适配，`rdtail`、metallib 镜像修复、装机链路等无需跟进；候选均未排期。
- [一加平板 2 Pro macOS 移植（v0.6～v0.15.0）与 TurnipMetal 对 K90 iOS 26 的参考对照（2026-12-24）](analysis/2026-12-24-erhai-macos-reference.md)：分层评估 TurnipMetal 在 iOS 26 上的参考价值（Mesa `ir3` 补丁、内核 GPU 单一所有权与 512 GiB VA、`A830Governor`、`MTLCompilerService` 边界），并汇总蓝牙、Iris 视频、Wi-Fi／AWDL、ARM64 微架构、调度与 `s2idle` 休眠的可借鉴项及 12-25 吸收结果。
- [UniXNU NativeMetal 核查与对 K90 的参考价值（2026-12-25）](analysis/2026-12-25-unixnu-nativemetal.md)：NativeMetal 的构成、支持范围、A830 与 iOS 26 移植现状和第三方实测，建议保留现有驱动并按项吸收；含 G49、G50 两处行为差异和 UniXNU 本地仓库的路径约定。
- [UniXNU 近期更新与 K90 对照（2026-12-25）](analysis/2026-12-25-unixnu-changelog-review.md)：逐项核对 12 条更新日志，并补查 11-29～12-25 的显示、内核、多媒体、无线、基带与账号服务改动，列出已吸收项、立项与约束例外和仍待核查的候选。
- [iDroid 参考对照与对 K90 的借鉴建议（2026-12-27）](analysis/2026-12-27-idroid-reference-review.md) 涵盖图形、原生框架、固件制备和测试。[12 月 28 日的 v0.13.0 对照](analysis/2026-12-27-idroid-reference-review.md#8-idroid-v0130-显示与渲染性能2026-12-28)核对 AHB 直出与硬件合成。[离线实现](analysis/2026-12-27-idroid-reference-review.md#9-k90-离线实现与验收范围2026-12-28)与[八轮真机对照](analysis/2026-12-27-idroid-reference-review.md#10-k90-真机对照2026-12-28)记录视频合成、片上渲染、临时纹理和着色器复用的测量方法及结果。
- [NX789J 零虚拟机 Apple 服务、APNs 与原厂运行环境对齐方案分析（2026-12-27）](analysis/2026-12-27-nx789j-zero-vm-apple-services-review.md)：拆解 `GIT-LINCC/nx789j-hakios-ios26`（`ddd2fa2`）机内 FairPlay 凭证自生成（`appleseum`）、端侧 arm64 `redwood_nacd`、零虚拟机独立 APNs 自动签发、`/dev/hakios_fp` 按页透明解密与 Wave 57 银行应用运行环境对齐的实现机制、许可与风险边界，并给出对 K90 的分层参考路径。
- [上游与同类生态全量核查及分级吸收对照（2027-01-02）](analysis/2027-01-02-upstream-peer-review.md)：覆盖 `nx789j-hakios-ios26`（Wave 60～99）与 `iDroid` `v0.15.2`／`iauth` `v0.9.0`，同时核查 `UniXNU` 组件仓与 `TurnipMetal` `1.3.0`，以及 HakiOS 重组五仓、Mesa A830 `26.2.7`～`26.3.x` 和 `23G90` `fileproviderd`／APFS VFS 契约，区分本批离线吸收项（Tier 1）、真机遥测门控项（Tier 2）和架构／许可证排除项（Tier 3）。

## 9. 跨主题问题与阶段交接

- [11-22 晚：照片发黑、对焦马达异响与自动锁定](progress/2026-11-22-photo-motor-autolock.md)：照片在拍摄处理里变黑的两处原因（非整除网格派发、Deep Fusion 核被拒）、马达分步移动、自动锁定计时器的记录。
- [待机发热与流畅度：与原厂 Android 的对照（2026-11-22）](analysis/2026-11-22-idle-heat-vs-android.md)：同一台机器上两个系统的待机读数、差距的组成（扫描循环、待机抬频、核不断电、loader 轮询、静止出帧、GPU 常开）与优化方向。
- [接手后的全局现状分析与修复建议（2026-11-22）](analysis/2026-11-22-global-review.md)：Wi-Fi 连续扫描、帧率统计口径、转场卡顿与温度限频的实测，相机、图形和工具链的原因判断与建议顺序。
- [11-27 v0.2.3 发布记录](progress/2026-11-27-release-v0.2.3.md)：相机、硬解、图形性能复用与本机 Wi-Fi 地址导入的发布、新克隆构建校验、刷机验证与发版问题。
- [11-22 v0.2.2 发布记录](progress/2026-11-22-release-v0.2.2.md)：相机、地图 GPU 停转与 Safari 修复的发布、构建校验、刷机验证与发版中发现的问题。
- [UFS 块请求对齐与韩语词典读取修复](analysis/2026-11-24-sysdic-ufs-dma-corruption.md)。跨 extent 读取压缩片会产生未对齐的目标地址。修正驱动后，真机读出完整词典，SHA-256 与主机参考文件一致。
- [11-18 v0.2.1 发布记录](progress/2026-11-18-release-v0.2.1.md)：蓝牙拉起修复的发布、构建校验、刷机验证与发版中发现的问题。
- [11-16 v0.2.0 发布记录](progress/2026-11-16-release-v0.2.0.md)：数据盘迁移与 NVRAM 分区的发布、构建校验、刷机验证与发版中发现的问题。
- [11-16 v0.1.4 发布记录](progress/2026-11-16-release.md)：发布内容、构建校验、刷机验证与构建中发现的复现问题。
- [11-13 v0.1.3 发布记录](progress/2026-11-13-release.md)：版本选择、当前限制与发布校验。

下列文档保留对应阶段的观察、产物和验证边界。后续任务从待办目录选择，旧轮次的设备状态需要重新读取。

- [11-06 至 11-08 问题与修复记录](plan/2026-11-06-issues-and-followup.md)。
- [HackiOS 遗留问题交接](progress/2026-11-08-handoff.md)。
- [11-09 交接](progress/2026-11-09-handoff.md)。
- [架构审查跟进、亮度同步、相机与触觉反馈推进记录（2026-11-10）](progress/2026-11-10-arch-review-execution.md)。
- [11-15 Wave 1 真机验收、应用闪退修复与提交](progress/2026-11-15-handoff.md)。
- [多专题并行研究与真机复现（2026-11-15～16）](analysis/2026-11-16-multi-topic-research.md)：IPA 安装入口、组件渲染、蜂窝、工具链、待办整理、相机、硬解与音频、性能的结论与跟踪。
- [设置与控制中心卡死：bluetoothd 中止与内核 BT 拉起修复（2026-11-18）](progress/2026-11-18-ui-freeze-bluetoothd.md)：bluetoothd watchdog 中止机制、HCI 事件解析错帧的根因、修复与真机验证。
- [11-18 接手：会话审查、蓝牙修复、v0.2.1 与相机／GPU 停转线索](progress/2026-11-18-handoff.md)：凌晨会话产出的取舍、本批提交与真机轮次、未完成事项。
- [相机编码链观测与定位授权弹窗整屏闪烁（2026-11-18）](progress/2026-11-18-camera-trace-and-perm-flicker.md)：Espresso ANE 上下文、快门后驱动拒绝的纹理、GPU 停转后的崩溃循环与留机检查。
- [阶段五进展：GPU 故障取证、Mesa 状态修复与蓝牙就绪门控（2026-11-19）](progress/2026-11-19-stage5-s21-misc9.md)：`adreno8` IB/BO 故障转储、`SP_*_PVT_MEM` 修复、蓝牙就绪门控与测试结果。
- [阶段六进展：性能优化、图形 CCHE 修复、基带 QMI 上线与相机／麦克风推进（2026-11-19）](progress/2026-11-19-stage6-modem-camera-graphics.md)：`PERF-1/2/3/5` 验证、`fd6_barrier.cc` CCHE 与 `adreno8_speed_tick` 修复、`MPSS` QMI 与 `QMI_LOC` 实测、`CAM-3`／`MiniM2Scaler` 与 `M8` 进展。
- [11-19 阶段六与 Batch 6 交接](progress/2026-11-19-handoff.md)：阶段五／六及 `s6h-r2` 已验证结果、空闲 `xnuloader` 停放状态、未完成事项与下次恢复步骤。
- [相机预览停帧、照片落盘与开机图标空白的修复（2026-11-20）](progress/2026-11-20-camera-photo-icons.md)：CAMNOC 静态 QoS 调用、IOSurface 扩展像素字段顺序与 10 位平面格式、解锁与布局回调的先后，以及快门期间 GPU 停转和麦克风全零两项未解决问题。
- [基带离开 OFFLINE 与定位注册（2026-11-20）](progress/2026-11-20-modem-tftp.md)：MPSS 经 TFTP 读写文件的定位、服务端实现与 GLINK intent 续传，`DMS` 进入 ONLINE；`QMI_LOC` 注册补上客户端标识后成功并收到位置上报；`UIM` 报告卡不存在。
- [手势帧率现状、亮度缓降、宿主测试修复与手动解锁（2026-11-20）](progress/2026-11-20-perf-and-leftovers.md)：三类手势与应用启闭的帧率读数和长帧归因、开机后亮度单向缓降的核对、四个宿主测试的桩修复、关闭自动解锁后的主屏。
- [11-20 交接：相机、基带、图标与性能一批的状态](progress/2026-11-20-handoff.md)：七项的结果与依据、设备与仓库状态、未解决事项和需要人在场的验证。
- [11-21 用户实测问题对照与处理](progress/2026-11-21-user-test-issues.md)：U1~U21 逐项对照、根因分布与验收状态。
- [11-24 批 1 三轮测量](progress/2026-11-24-batch1-measurement.md)：手势帧时间、转场停顿与功能回归的第一批定量基线。
- [11-25 批 2 flip 停顿修复](progress/2026-11-25-batch2-flip-stall.md)：U21 F1 修复验机与 flip 看门狗内核回归。
- [11-25 批 3 相机输入](progress/2026-11-25-batch3-camera-input.md)：相机输入链路的定位与修复记录。
- [11-25 批 4 身份修正与 MPS](progress/2026-11-25-batch4-identity.md)：V57AP 身份修正验收与 `mediaanalysisd` 分析链逐层闭环记录。
- [11-25 批 5 ANE 回退](progress/2026-11-25-batch5-ane-fallback.md)：E5RT 权重部署、APFS getattrlist 契约修复与图库分析链验证。
- [11-26 批 6 停顿判决](progress/2026-11-26-batch6-stall-verdict.md)：出片后停顿终局归因、蜂群治理验证、air 0024 风暴审计与相机线封存。
- [11-27 批 7 用户可感知问题](progress/2026-11-27-batch7-user-visible.md)：ring 双重销毁诊断链、ALS 修复与 USB 回归、亮度抖动机制、翻页与 Safari 多标签性能测量。
- [11-27 批 8 性能归因](progress/2026-11-27-batch8-opening.md)：xfm 运动真值穷尽分类、ioctl 放大器修复、背光去重验证、黑窗机制判别、sensors bitbang 扫描终结。
- [11-27 批 9 收官与批 10 开局](progress/2026-11-27-batch9-opening.md)：keep 池扩容、Mesa `0030` 导出位与 `reap` 锁外释放、`MiniFramebuffer` 10 Hz 内联优化、Reminders 黑闪与 `G18` 定案、ADSP `IPCRTR` 发现 `QMI SNS_CLIENT`（`0x190`）及 Mesa `0031` 首轮实测。
- [11-27 批 14 与批 15a 真机实测记录](progress/2026-11-27-batch14-results.md)：`b5r42`（`BT_EN` `20 ms` 硬复位通过、FastRPC GLINK 建立）、`b5r43`（`modem=3` 映射定因）、`b5r44`（`psci_idle=1 + adreno8_ifpc=1` 联合省电验收）、`b5r45`（`flipwd25` `adreno8_preempt=1` 阶段 1 验收）与 `b5r46`（`flipwd25` `modem=3` `MPSS node 0` + 双槽 `QMI_UIM` 验收）。
- [11-27 批 16 真机实测、代码储备与只读定案记录](progress/2026-11-27-batch16-results.md)：`b5r48`（`S16` 验收）、`b5r49b`（`S15` 字节一致与 `M1`/`S14` 阻断定位）、`b5r50`（`flipwd26` 验收 `S4`/`S14`、`G8`、`G9`、`G15` 建全 `256` 桶）及 `S13`/`M9`/`P15`/`P24` 闭环定案。
- [11-27 批 17 阶段实测、根因定位与修复记录](progress/2026-11-27-batch17-results.md)：`b5r51`（`G30` 阶段 2 + `nircache` 跨重启验证）、`G15` 量化（`air_to_nir` 采样 `6/7 -> 0`、峰值 `712/417 ms -> 59/49 ms`）、`b5r52`（`S6` `'l10r'` 24/24 全过、`ENG-09`/`G3` 16/18 通过、2 项材质差异及 `S7`/`G31` 采样）、`b5r53` `apps_smmu` panic 修复（`flipwd28` `#650`/`#651`）与 `b5r54`（`P14` `compute-cb@2` 零 panic 推至 `adsp_mem_heap`、`M1` `dsz == 2*bsz` 诊断、`P21` `cwjoin`）。
- [11-28 批 18～批 19 真机实测与代码合流总结（b5r55～b5r60）](progress/2026-11-28-batch18-results.md)：`b5r55`～`b5r57` 验收前后摄切换与默认 `front_cam_rotation_isp = 0` 正立、`ENG-09` `18/18 PASS`；`b5r58`～`b5r59` 验收 `inject_sb26.c` 修复通知中心全黑（`near_black=0.00%`、`backlight-off=0`）及天气 4/4 城市卡片深靛蓝夜空（`errors=0`、`encode max 1.03–1.75 ms`）；`b5r60` 验收 `M16` `ldob8` 按需单次供电与 VCM 软着陆零报错，并确认天气全屏 `905×1967` 输出不透明夜空渐变（黑屏属 `#767` 分支 B 视图/合成待修）。
- [v0.2.4 发布记录（2026-11-28）](progress/2026-11-28-release-v0.2.4.md)：批 12～批 19 发布归档，包含四仓提交基线、四平台构建校验、macOS/Linux 跨平台合成与真机刷写 `boot_a` 验收。
- [11-28 批 20 真机实测、代码交付与下批方案（b5r61～b5r63）](progress/2026-11-28-batch20-results.md)：`b5r61` 验收 `M6` 前摄 `-16808`/`-31710` 归零、`M4` 3 槽连拍、`S7` 阶段 2 结案（`528` 窗全满高转 DPU）、`S12` `BiomeStorageError=0`、`S11` `copyio_abort=0` 与 `ENG-07`；`b5r62` 验收 `M1` HEVC P010 `15/15 PASS` 与 `G32` 根因；`b5r63` 打通 `P14` `{0x16,0x25} perm=7`、重定因 `P21` `wifid INVALIDATED` 并采 `M3` 调音与 `backboardd.harvest`。
- [11-28 批 21 真机实测、代码交付与定因汇总（b5r64～b5r66）](progress/2026-11-28-batch21-results.md)：合入 `G30` 阶段 3 切片 1～2、`G7` `split` 上限修复、`S7` `fb_dpu_scale=1`、`P23` `psci_cl5=1`、`G32` 渐变探针、`M4` AE/播放器诊断与 `P21` `CFStringRef` 修复；`b5r64` 验收 `G30` 零拒绝、`324>256` 清零、`P21` 越过 `4097`（止步 `-3905`）、`M3` `0.457`/`0.45` 一致与 `G32` 已传 `colors=5`；`b5r65` 实测 DPU 缩放跑通 `59 fps`（截屏条纹源于 `oem screenshot` 固定读 `1156x2510`）；`b5r66` 录得 `OSI -3` 回退与 `c4` 待机唤醒正常；同步完成 `P14` 与 `M4` PDAF 只读定因。
- [11-28 批 22 真机实测、PDAF 验收与调研定因（b5r67～b5r69）](progress/2026-11-28-batch22-results.md)：双端合入 `OVX8000 Mode 24 VC1` PDAF 全链路、`P23` `0x8400000Fu` / `(int32_t)` 修复及 `ANNIBALE_G32_PROBE=1`；经 `b5r67` BE16 端序与 `b5r68` 极性修正后，`b5r69` 实机验收 PDAF 零回退 CDAF（冷启 `2 moves / 201 ms`、点按 `100–101 ms`、`focus: searched = 0`）；`b5r68` 实测 Weather 输出 `0` 条非 `Line` `VfxLln*`/`Tcma*Lln*`；同步完成 `P14` `QRTR 0x1000 instance=2`/`SSCRPCD` 与 `P21` `-3905` 只读定因。
- [11-28 批 23 真机实测、代码交付与根因定位（b5r70～b5r72）](progress/2026-11-28-batch23-results.md)：合入 `P21`/`P14` 驱动扩展、`G32` 扩展探针、`G29` 计算管线解耦、`S7` 阶段 B（`KERNEL_LIVE_MAGIC6`/`fb_threads`/`shotraw.py`）、`av-test-4s.mp4`、`vol_ls fsid` 与 `render-health.py` 侧车；`b5r70` 验收 `P23` `OSI ret=0` 与 `cpu 0/1 cl5=3`；`b5r71` 验收 `M4` `av-test-4s.mp4`、`S10` `vol_ls fsid`（归档）与 `M3` 低音量连续曲线并定因 `G32`/`P21`/`S11`；`b5r72` 验收 `fb_threads=2` 均值 `2.69 ms`。
- [11-28 批 24 真机实测、P21/S11 修复与发版前检查（b5r73～b5r75）](progress/2026-11-28-batch24-results.md)：合入 `kev_post_msg` `m_getcl`、`bcopy_phys_internal` 开抢占中转、`newvers.pl` `KERNEL_BUILDER`、`INIT_ATTACH` `pidA=1`、`G32` `fbuf4`/过滤探针与 `cycle.py` `cam=5`；`b5r73` 验收 `P21` `cwjoin` + `leave` 自动重连（归档）、`S11` `locationd` `EFAULT 14` 清零与 `INIT_ATTACH(root)=0`；`b5r74` 排除 `buffer_texture_alias` 与 `metal_profile=4`；`b5r75` 恢复首屏「相机」图标并捕获 `N3Oc3mtc4nlnlnl` 现场。
- [11-28 批 25 真机实测、VFX 参数缓冲反射与天气卡片渲染（b5r76～b5r82）](progress/2026-11-28-batch25-results.md)：保持 `cam=5` 相机图标正常；双端合入 `-constantDataAtIndex:` 偏移与 UAF 修复、完整 `MTLRenderPipelineReflection`（`607/607` 语料）、`newArgumentEncoderWithBufferBinding:`、稀疏 `id > 63`、`unused`/`nullable` 裁剪与 `annibale-nircache-v3` 同步；`b5r82` 达成 `draw-failed=0` 与 `Weather` `410 completed, 0 errors`，城市卡片首次渲染蓝天渐变与日光晕光斑（详情页 `905×1967` 黑底留作下一目标）。
- [11-28 批 27 天气详情渲染修复、BO 缓存复用与搜城延迟定位（b5r83）](progress/2026-11-28-batch27-weather-air-bo-cache.md)：修复 `air_metal_render_create.inc` 误删 `nir_var_function_temp` 写入（补齐 `nir_var_shader_out` 检查），`b5r83` 彻底恢复天气详情页全屏背景与 10 日温标条；合入 Mesa `0032`（`128 MiB`/`3s`/跳过忙条目/统计）与内核 `AnnibaleGPUMemory.inc`（`256 MiB` + `class 3` 保护），详情页滚动帧率升至 `97.1–109.4 fps`。天气加载计时和首帧口径见 [S12 复核](analysis/2026-12-01-rca-s12-weather-fairplay.md#21-历史计时的精度)。
- [11-28 批 28 多线验收、帧缓存 YUV 合成与驱动修复（b5r83 活机 + b5r84～b5r86）](progress/2026-11-28-batch28-results.md)：`b5r83` 活机验收 `G6` 可清除纹理全过与 `G14` 地图四模式全彩渲染；`b5r84` 合入 `0x7c` `host_bytes` 直用使 `backboardd` `0xf1` 清零（`107.1 fps`）；`b5r85` 修复 `AnnibaleBattery` `TimeAtHighSoc` 过 `432.50 s` 零崩溃并打通 `ADSP` `ROOT_PD` 延迟续发；`b5r86` 解析 `Actuator HAL ID 51` 并通过 `MiniFramebufferYuv.inc` 实现 Safari `'420v'` 带音频彩条播放。
- [v0.2.5 发布记录（2026-11-28）](progress/2026-11-28-release-v0.2.5.md)：批 20～批 28 与提交历史规范整理后的里程碑发布归档，包含四仓基线提交、干净克隆八阶段全量构建校验、macOS 合成实刷 `boot_a` 上机验证与新发现差异说明。
- [v0.2.6 发布记录（2026-11-30）](progress/2026-11-30-release-v0.2.6.md)：批 29 触觉、充电、显示、相机与传感器进展的发布归档，包含新克隆构建、内核比对、macOS 合成与刷入 `boot_a` 后的启动确认。
- [v0.2.7 发布记录（2026-12-09）](progress/2026-12-09-release-v0.2.7.md)：GPU 12 GiB 地址窗口与灵动岛行缓冲（120 fps）、AIR 引用泄漏与 PVRTC 解码、真实基带单 NAS 端口与原生信号格、USB-A 2.5 A 限流、后摄实时调度、音频 M3/M20 及远控/帧率工具的发布归档，包含干净克隆八步构建、四平台校验与真机刷写 `boot_a` 开机确认。
- [v0.2.8 发布记录（2026-12-09）](progress/2026-12-09-release-v0.2.8.md)：针对 Issue #4 的 `kmem_alloc` 开机崩溃修复发布归档，将 `modem.mdt` 与 `adsp` UFS 固件改为 4 MiB 流式映射并将 MHI `lowdma` 改为常驻 `io_map`，包含干净克隆八阶段构建、内核宿主回归、`assemble.py` 复核与真机刷写 `boot_a` 开机确认。
- [v0.3.0 发布记录（2026-12-13）](progress/2026-12-13-release-v0.3.0.md)：5G SA/LTE 双栈移动数据、VoNR 双向通话、原生短信收发、QTEE/RPMB `qteels` 许可校验、128 MiB 启动容器与纯 Python `CommCenter` 发布配方的里程碑发布归档，包含干净克隆八阶段构建、macOS 与 Linux 双平台 `assemble.py` 验证及真机刷写 `boot_a` 冷启动验收。

## 10. 代码仓库中的说明

与实现一起维护的说明留在所属仓库。子模块的上游资料、第三方声明和生成报告沿用各自格式；当前 K90 流程以本工作区的开发指南与专题为准。

- 内核：[仓库 README](../hackios-xnu-kernel/README.md)、[移植接口参考](../hackios-xnu-kernel/docs/PORTING.md)、[宿主检查参考](../hackios-xnu-kernel/docs/checks.md)。
- UEFI：[覆盖文件说明](../hackios-xnu-kernel/uefi/README.md)、[annibale 目标](../hackios-xnu-kernel/uefi/annibale/README.md)。
- 用户态：[仓库 README](../hackios-xnu-userland/README.md)、[AIR 参考](../hackios-xnu-userland/docs/air.md)、[AIR 生成报告](../hackios-xnu-userland/docs/air-report.md)。
- Mesa：[rebase-26 补丁说明](../hackios-xnu-userland/tools/mesa/rebase-26/README.md)。
- 第三方内容：[内核声明](../hackios-xnu-kernel/NOTICES.md)、[Adreno 830 固件说明](../hackios-xnu-userland/firmware-gen8/README.md)。

## 11. 放置与检查

| 内容 | 维护位置 |
|---|---|
| 未完成事项、候选方向与验收条件 | [backlog/](backlog/README.md) |
| 已选批次安排、架构决策与常设操作手册 | `plan/` |
| 原理、根因、调研与实测数据 | `analysis/` |
| 一轮一事的结果与专题链接 | `progress/` |
| 备份范围与恢复说明 | [backup/](backup/README.md) |
| 工具参数、输入与产物 | 对应工具目录的 README |
| 当前公开构建与安装流程 | [开发指南](development.md)、[体验说明](user-guide.md) |

同一事实在所属文档展开，其余位置引用。现有跨用途文档保留路径并注明范围；新文档按上表放置，新增、移动或改名后同步更新本文和所有引用。维护要求详见 [AGENTS.md §1](../AGENTS.md#1-文档写作约定)。

在顶层运行 `python3 tools/check-docs.py`，检查三个仓库中 Git 跟踪的 Markdown。检查 Markdown 内联链接、引用式链接的本地目标和标题锚点，以及从顶层 README 到各文档的可达性；顶层另检查二级标题编号、硬换行和超过 500 字符的段落或列表项。链接解析支持普通路径、尖括号包裹路径和一层括号路径；HTML 链接及更复杂的 Markdown 写法需人工核对。外部 URL、命令是否适用于当前版本以及技术结论由阅读源码和实测记录确认。

新文档可用 `python3 tools/check-docs.py docs/路径.md` 单独检查。启动参数目录由 `tools/bootargs.py` 生成，变更参数来源后运行 `python3 tools/bootargs.py --check`；AIR 报告由用户态仓库的 `tools/air/check.sh` 生成。原始日志、截图、转储和构建产物按现有忽略规则保存在本地。
