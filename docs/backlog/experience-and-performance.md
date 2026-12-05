# 体验与性能问题任务清单

本清单逐项跟踪用户可见的功能、稳定性和性能问题。每个独立问题在 Teamwork 有一条任务；同根因的不同场景共用任务号。主题任务只负责协调，子任务、构建和单轮验收完成后仍按[关闭标准](../plan/2026-12-03-issue-fix-sweep.md#11-问题清单与关闭标准)判断所属问题。

「待复核归档」仅安排查阅既有修复、分支沿革与验收记录。核对完成前不安排开发或真机复测。已有记录覆盖原场景的直接归档；同一问题仍有残余时，只给未解决的范围保留待办。

## 1. 图形、显示与触控

| 编号 | 问题 | 状态 | Teamwork |
|---|---|---|---|
| [G2](graphics.md) | sRGB 与 2048×1536 双附件跨分块读回通过。4× MSAA 逐样本读回通过。格式 94 线性过滤的原始输入有 13/256 个像素超差，半精度输入对照仍有 9/256 个 | 待验收 | `task-97` |
| [G3](graphics.md) | Mesa `0018` 修复两类误编译；宿主 16/16，两轮 A830 像素匹配 | 已归档 | `task-104` 已关闭 |
| [G7](graphics.md) | 已覆盖的 tile 样本有宿主结果。余 13 个 Apple4+ 模块待 Tile RenderPipeline 与实际消费者可用 | 条件待办 | `task-105` |
| [G18](graphics.md) | 后摄预览恢复，返回后打开设置的 104 个连续交换帧中未见横带。冷开及相机返回后的实屏瞬态待验。通知中心盖板场景另在 `b5r59` 通过 | 待验收 | `task-106` |
| [G28](graphics.md) | 已复现拍照后 73～76 ms 显示间隔，三段间隔均未与已配对的相机 GPU 执行重叠。预览交付与照片分析待查 | 待验收 | `task-107` |
| [G31](graphics.md) | Safari 八标签概览实测 10 张 BGRA 全图 Alpha 为 255。历史格栅仍缺同帧绘制与实屏对照 | 待验收 | `task-108` |
| [G33](graphics.md) | `8b7953f6` 的等待后回收已过宿主。普通负载下 40 MiB GPU 写入回读通过。`s2d` 高占用场景仍待验 | 待验收 | `task-109` |
| [G34](graphics.md) | 23G90 已通过归零、父子计数与注销回归。小组件已采进程和全局读数，RenderBox 池内回收时间待测 | 待验收 | `task-110` |
| [S7](graphics.md) | DPU 按变化行复制已过真机，主屏 73/77 个间隔为一拍。硬件 vsync 待验 | 待验收 | `task-113` |
| [G10](graphics.md) | 1216×1536 的 Clear／Load 已取得独立 pass 时间，整图像素符合预期。原页面的长帧归属待验 | 待验收 | `task-114` |
| [G11](graphics.md) | GPU 挂起判据（真机自然挂起观察） | 待验收 | `task-115` |
| [G12](graphics.md) | 当前画布同龄对照已完成，可选画布待目标尺寸；资源库掉帧见 G27 | 条件待办 | `task-116` |
| [G27](graphics.md) | 四线程未减少资源库三拍，融合缩放在宿主更慢。保留行绘制定时用于下一候选对照 | 待验收 | `task-117` |
| [G29](graphics.md) | SpringBoard 转场的长间隔 | 待验收 | `task-118` |
| [G35](graphics.md) | 键盘拖动最长交帧间隔为 233.8 ms，输入继续到达。工作队列锁与单帧的因果关系待核对 | 待验收 | `task-119` |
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
| [G26](graphics.md) | 原城市级缩放抽查的 11 处建筑足迹均为非黑，前台约 6 分钟无停转或闪退 | 已归档 | `task-154` 已关闭 |
| [G13](graphics.md) | `setScissorRects:count:` 已修复，原局部重绘场景无残留 | 已归档 | `task-155` 已关闭 |
| [G21](graphics.md) | 已核实物理输出 `1156×2510` 和逻辑画布 `1206×2622` | 已归档 | `task-156` 已关闭 |
| [G4](graphics.md) | 布尔 shuffle 已修并通过宿主；其余仅有新着色器、超大 SSBO 或 Mesa 升级时核对 | 条件待办 | `task-157` |
| [G16](graphics.md) | 23G90 Metal 桌面未见 `is_ready` / `GLESContext` / `EAGLServer` 消费者；版本变化后按需检查 | 已归档 | `task-158` 已关闭 |
| [S7（阶段 2）](graphics.md) | 真机 15,840 帧全部满高，已完成该负载下的按高度局部更新评估 | 阶段已归档 | `task-113` 主任务保留 |
| [显示像素格式切换](graphics.md) | 真机七步通过双向格式切换、同格式重复和双缓冲局部更新 | 已验收 | `task-254` |
| [G11（代码与宿主验证）](graphics.md) | GPU 挂起诊断与 GX 掉电守卫已合入，宿主及日常真机回归通过 | 阶段已归档 | `task-115` 仅余自然挂起首因 |

## 2. 媒体、音频与相机

| 编号 | 问题 | 状态 | Teamwork |
|---|---|---|---|
| [M1](multimedia.md) | 应用播放兼容与硬解会话恢复 | 待验收 | `task-96` |
| [M2](multimedia.md) | 持续流、DMA 和后摄亮度循环已有验收。仅余前摄有效照度阶跃及停流复验 | 待验收 | `task-98` |
| [M18](multimedia.md) | 切换前摄后桌面与相机进程重启 | 待验收 | `task-111` |
| [相机停止计数](../analysis/2026-12-01-rca-m2-camera-ae-convergence.md#9-切换前摄后的用户态重启) | 工作线程退出后读取计数，双向切换与重复停止记录均通过 | 已验收 | `task-247` |
| [M3](multimedia.md) | 扬声器实际出声与音量控制 | 待验收 | `task-112` |
| [M16](multimedia.md) | `s2d` 已验切入、切换无咔嗒。仅余近远点按对焦听感与 OIS 来源 | 待验收 | `task-120` |
| [M6](multimedia.md) | 相机画质调校（人像模式属外部边界） | 待验收 | `task-131` |
| [M7](multimedia.md) | 板级核对、条纹及 TFE2 单帧 RAW 已有记录。ISP 持续输出待重建旧诊断输入后验收 | 条件待办 | `task-132` |
| [M10](multimedia.md) | 系统相机尚无新 MOV。默认 AVC／HEVC 编码会话均接受 12 帧，首个回调错误为 `-12908` | 待验收 | `task-141` |
| [M11](multimedia.md) | 当前 SLM 建管线冷／暖耗时已实测，实际派发及历史长等待的归属待验 | 待验收 | `task-145` |
| [M12](multimedia.md) | 同构建 H.264 短片已核对像素和客户端 CPU，持续播放与系统服务开销待验 | 待验收 | `task-160` |
| [M4（Safari 音视频播放）](multimedia.md) | Safari 网页彩色视频和 PCM 音频在 b5r86 通过 | 已归档 | `task-161` 已关闭 |
| [M8](multimedia.md) | 默认麦克风（DMIC0）真机录音保存和环回通过 | 已归档 | `task-163` 已关闭 |
| [M13](multimedia.md) | 同一命令缓冲中不同 usage 的两个 wrapper 通过 A830 写后读、保护区和漏写对照 | 已验收 | `task-190` |
| [M9](multimedia.md) | 现行 loader 保留 UEFI 供 `oem stop`；旧启动契约已核，实际 USB 恢复、GPU 隔离及 Iris 运行期问题分别跟踪 | 已归档 | `task-191` 已关闭 |
| [M5](multimedia.md) | 奇数尺寸 NV12/P010 在 A830 与 Mac 均通过，写入表满时的真机行为待验 | 待验收 | `task-192` |
| [M14](multimedia.md) | 点按对焦框和 `FocusNow` 已修复；b5r4 三次操作通过 | 已归档 | `task-193` 已关闭 |
| [M15](multimedia.md) | 锁屏进入系统相机已验证格式 16 的预览和退出，原格式 5 仍待真机验收 | 待验收 | `task-195` |
| [M1](multimedia.md) | Iris 硬解出帧已验；运行换尺寸后拒绝、停止和新会话恢复有合成样本结果 | 阶段已归档 | `task-96` 仅留未验的原应用及会话场景 |
| [M6（前摄 `-16808`）](multimedia.md) | b5r61 前摄预览及保存通过，未出现 `-16808`/`-31710` | 已归档 | `task-197` 已关闭 |
| [M4（后摄连拍与 PDAF）](multimedia.md) | 后摄三槽连拍、`AE` 阻尼和 `OVX8000 Mode 24 VC1` PDAF 真机通过 | 已归档 | `task-198` 已关闭 |

## 3. 外设、连接与电源

| 编号 | 问题 | 状态 | Teamwork |
|---|---|---|---|
| [S3](platform.md) | 超过 35 °C 的 BQ、sysctl 与 IOKit 温度均已核对，powerd 温度分桶待验 | 待验收 | `task-165` |
| [P2](platform.md) | 触觉反馈与手电档位 | 待验收 | `task-166` |
| [P3](platform.md) | 四次设置扫描正常完成，关联重试等待已通过宿主回归。固件取消、超时及高干扰漫游待验 | 待验收 | `task-167` |
| [P5](platform.md) | K90 已在 3 Mbaud 收齐短应答，完成固件下载、Reset 和系统交接。耳机配对、重连与持续音频待验 | 待验收 | `task-168` |
| [P7](platform.md) | 蓝牙名称与扫描条件 | 待验收 | `task-169` |
| [P8](platform.md) | 充电状态与功率 | 待验收 | `task-170` |
| [S8](platform.md) | 已知驻留 Fastboot 查询可用。待验独立有界复位的新实例、复位来源、用时及 DWC3/DMA 归属 | 待验收 | `task-171` |
| [P9](platform.md) | 锁屏、唤醒、桌面翻页与联网通过，面板断电和系统休眠待验 | 待验收 | `task-172` |
| [P10](platform.md) | 原生温控服务与传感器 | 待验收 | `task-173` |
| [P11](platform.md) | CLPC 与动态调频 | 待验收 | `task-174` |
| [P12](platform.md) | 两次开机已读到 TSENS 缓存命中与仅由缓存提供的峰值。固件温度保护与 ACD 待验 | 待验收 | `task-175` |
| [P13](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#94-12-月-4-日的实体卡与注册读数) | 基带、电话、短信与移动数据 | USIM 停滞根因已确认：`a41e9586` 将非 GSI `PAS_MEM_SETUP` 窗口从整段 carveout 收缩到 ELF image span，映射顺序补丁与 RMTFS `b31ddd52` 已排除；修复 `2352ea53` 非 GSI 恢复整段、GSI 保持 span。12 月 5 日单变量复测轮（载荷 `c6f09c2d…`，内核 `80c52c5d…`）`app_st=2`、主 GW 分配、PIN 一次 accepted，同一 MPSS 会话 READY 区间 18、NAS 注册+PS 附着（5G），930.97 秒无命令空闲注册保持、无复位/SSR，Wi-Fi 回归通过，SIM／注册阶段已验收。[复测回执](../../out/p13-usim-pas-retest.TGgz4GbM/RESULTS.md) · [USIM 定因](../../out/p13-usim-fix.UuNzbuoe/ANALYSIS.md) 原厂首次 GW 绑定来源仍待确认；更长时间运行、重启后恢复、短信/通话/数据业务与原版接管仍待验，业务实测缺获准受控对端。 | `task-176` |
| [P13 界面子项](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#91-systemstatus-发布合成) | 独立基带的 SystemStatus 服务显示 | 已验证 `01028a4` 和 `c8f0b97` 发布库的真机载入。既往独立基带开机的状态栏裁剪仅见 Wi-Fi 和电量，设置主列表无「蜂窝网络」。界面状态与实卡注册仍待同轮核对，原版接管及业务仍待验收。[同开机观察](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#94-12-月-4-日的实体卡与注册读数) | `task-255` |
| [P13 WDS 子项](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#6-apn-与移动数据) | 移动数据会话与实际双向收发 | WDS 在 UIM 失效后须重新确认 `READY` 和 NAS 注册。有效 NAS 指示撤销在途恢复查询后，既有轮询会重发并等待新的匹配应答。宿主及隔离链接通过。IPA/GSI 接收候选已建完 bringup 序列、事件环 RP 寄存器路径、RX poll 与 QMAP v5 接 `pdp_ip0`、DPM Open Port 客户端（宿主 20/20，内核 `b875c77f…`）。第二里程碑已实现发送 TRE 提交路径、IPA 端点 init 寄存器机制层（IPA_HW_v5_5、configure-then-enable、配置值经 ops 注入、hdr_len 8/4 随协商）与 AP SID 0x4a0 SMMU 映射就绪层，宿主 24/24、隔离链接通过（内核 `4de570d7…`）。apps_smmu 候选 apply 干净、9 项宿主通过；§8 两处 loader 回收条件已实现（osfmk/arm64 `psci_smp_others_stopped()` 门控 iris/cam 无锁回收、相机 bank 未配置 CBAR 时跳过），宿主 52 成功含新增 psci-smmu-reclaim/camera-bank-reclaim 及敏感性反证、隔离链接通过（内核 `855de4b4…`）。候选集成与 IPA ops 注册胶水（`annibale_ipa_smmu_register`→`annibale_ipa_smmu_set_ops`，映射失败 ops 留 NULL）已入库，宿主 54 成功含 apps-smmu/ipa-smmu-ops 及 bank_retained=NULL/门控翻真双敏感性反证，apply.sh 全新制备整核链接通过（内核 `895a59c3…`，新文件经 patch04 注册 conf/files 可复现）。`smmu_sid_owned` 仍 false：待真机只读确认 AP SID 0x4a0 的 SMR/S2CR/CBAR 映射与保留区间；`gsi_ee_confirmed` 独立门控按 gsi-ee-checklist 另行观测，门控仍停 `IPA_STOP_SMMU_SID`。filter/routing 与 modem IPA-QMI 握手未实现，数据面真机收发待验；依赖顺序为先真机确认 IPA 寄存器基址与 RX 格式、再确认 DPM vs IPA-QMI 控制路径、再取 `ipa_qmi_service_v01.h` 与 MHI 契约。[候选记录](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#6-apn-与移动数据) · [第二里程碑](../../out/p13-ipa-endpoint-tx.b00a155f/RESULTS.md) 数据路径可用、同会话确认 USIM `READY` 和 NAS 注册并取得移动数据业务授权后，再验收参数、双向流量与 Stop 清理 | `task-256` |
| [P14](platform.md) | 加速度和陀螺仪静置各读到 12/12 个样本。开机首份光感和接近事件已在真机核对，非零照度字段已过宿主回归。待验轴向、原生客户端和光照或遮挡变化 | 待验收 | `task-177` |
| [P16](platform.md) | 原场景 Iris VPU 停机已通过，仍待 GPU 正常释放、再启动及故障复位 | 待验收 | `task-178` |
| [P17](platform.md) | AirDrop 与投屏实际传输 | 待验收 | `task-179` |
| [P18](platform.md) | USB 当次 UTC 已验，RTC 失败及越界处理已有宿主检查。旧日期、独立上电、联网校时及跨重启保持待验 | 待验收 | `task-180` |
| [P19](platform.md) | DCS 渐变与 HBM | 待验收 | `task-181` |
| [P20](platform.md) | iOS 关机与重启后 loader 的处理 | 待验收 | `task-182` |
| [P22](platform.md) | 设置滚动实测 48.97 帧/秒，两个完整窗口均触及温度上限。限频对帧率的影响待对照 | 待验收 | `task-183` |
| [P23](platform.md) | 待机功耗与原厂 Android 的差距 | 待验收 | `task-184` |
| [P4](platform.md) | 单台 K90 跨两轮地址、关联和路由已验；仅余两台同网对照 | 条件待办 | `task-185` |
| [P6](platform.md) | 已修复启动线程创建失败后的等待及控制连接状态。真机首条 ROM 发送超时、会话拆除与 IBS 唤醒待验 | 待验收 | `task-186` |
| [P15](platform.md) | K90 指纹与 23G90 原生生物识别的硬件信任契约不兼容 | 外部约束 | `task-187` 已关闭 |
| [P24](platform.md) | 自动锁定与空闲定时器；真机空闲熄屏及连续交互通过 | 已归档 | `task-188` 已关闭 |
| [P21](platform.md) | Wi-Fi 主动关联成功，断开后约 6 秒自动重连 | 已归档 | `task-189` 已关闭 |

## 4. 系统、存储与应用

| 编号 | 问题 | 状态 | Teamwork |
|---|---|---|---|
| [S1](system.md) | 普通退出刷新已验收。测试卷仍需分开验证 drain 超时、checkpoint 错误及最终提交失败 | 待验收 | `task-121` |
| [S2](system.md) | 常规刷写已回归，专项验证 FUA 与写回超时。任意原位更新的掉电原子性按需求触发 | 待验收 | `task-122` |
| [S5](system.md) | 设置图标切回已验，原第三方应用因签名加载失败还没有可复用进程 | 待验收 | `task-123` |
| [S9](system.md) | 可写 APFS 的同步 CPU、实际 `ENOSPC` 及事务回滚 | 待验收 | `task-124` |
| [S11](system.md) | 后台服务剩余尾项（`mediaanalysisd` / `bluetoothd`） | 待验收 | `task-125` |
| [S12](system.md) | 天气小组件 `chronod` 与搜城延迟边界 | 待验收 | `task-126` |
| [S17](system.md) | 已核对 JIT 相关内核行为，等明确需验收的 LiveContainer 版本与应用 | 条件待办 | `task-127` |
| [S18](system.md) | `/private/var` 已由 APFS 接管。待核原生 APFS 目录续读与写代数、E5RT 缓存以及 K90 孤儿文件行为 | 待验收 | `task-128` |
| [S19](system.md) | 保留 24 MHz 换算，先明确 23G90 音频时间契约和可比性能样本 | 条件待办 | `task-129` |
| [S21](system.md) | 应用商店式安装入口 | 待验收 | `task-130` |
| [S11（`batteryintelligenced`）](system.md) | `TimeAtHighSoc` 崩溃已修。`b5r85` 跨原崩溃窗口，`b5r86` 回归稳定 | 已归档 | `task-142` 已关闭 |
| [S11（`locationd`）](system.md) | 关抢占时写路径 `EFAULT` 已修，宿主和六轮真机回归通过 | 已归档 | `task-143` 已关闭 |
| [S20](system.md) | UFS 异步错误处理已修，宿主错误注入与真机持续读取分别通过 | 已归档 | `task-144` 已关闭 |
| [S13](system.md) | 裁剪系统卷引起的 Spotlight 崩溃已归档；仅余 ScreenContinuity 功能验证 | 待验收 | `task-146` |
| [S15](system.md) | 三份偏好与通知文件跨开机一致；仅余输入法、Wi-Fi、桌面位置和其余通知行为 | 待验收 | `task-147` |
| [S16](system.md) | 中文界面、原六语种字体与日历通知权限已验收 | 已归档 | `task-148` 已关闭 |
| [S4](system.md) | 原生应用卸载和重装已验收 | 已归档 | `task-149` 已关闭 |
| [S14](system.md) | TrollStore 卸载重装已验；只保留真实多个应用共用容器的验收 | 待验收 | `task-150` |
| [S10](system.md) | 五条 System/Data/Preboot 路径文件身份往返通过 | 已归档 | `task-151` 已关闭 |

## 5. 工程记录中的用户可见问题与性能

| 编号 | 问题 | 状态 | Teamwork |
|---|---|---|---|
| [ENG-21](engineering.md) | 运行期 SSH 已验；余打包与跨重启 | 条件待办 | `task-103` |
| [ENG-13](engineering.md) | 扩容规划宿主通过；目标镜像超出 16 GiB 后才验证实际迁移 | 条件待办 | `task-99` |
| [ENG-14](engineering.md) | 开发版菜单及发布版查询已验；余正式版菜单与真实系统版本 | 待验收 | `task-100` |
| [ENG-15](engineering.md) | 已测短时负载无压缩或换页；余完整两分钟及峰值采样 | 待验收 | `task-101` |
| [ENG-16](engineering.md) | 保留默认四核；余后台安装期间的有效四核与七核对照 | 待验收 | `task-102` |

## 6. 历史反馈与独立专题

| 编号 | 问题与下一项验收 | 来源 | Teamwork |
|---|---|---|---|
| X1 | 充电振动手感，按 P2 任务保留机械振幅、谐振与用户听感验收 | [RCA 复核](../analysis/2026-12-02-rca-review.md) | `task-166` |
| NET-APP | Safari 实际测试页初开及两次刷新均返回 HTTP 200 并渲染，原网络故障判断已排除 | [批 N](../progress/2026-12-02-batch-n-results.md#1-safari-实际刷新的页面) | `task-159` 已关闭 |
| X2 | 小文件归档提速已验。大文件仍须分别验证传输、校验以及同步到持久存储后的有效吞吐 | [批 29 小文件](../progress/2026-11-29-batch29-results.md#128-推送工具与关机原因) · [大文件分段计时](../analysis/2026-12-01-rca-x2-push-throughput.md) | `task-162` |
| X3 | 已定位 SpringBoard 发出撤下启动画面请求。仍需查请求前的等待与首次可交互时刻 | [启动分段](../analysis/2026-12-01-rca-x3-backboardd-boot-wait.md) | `task-164` |
| X4 | GPU 抢占异常，首个失败条件与安全恢复 | [来源](../analysis/2026-12-01-rca-x4-preempt-gpu-crash.md) | `task-194` |
| U1 | 缺少启动图标或上滑无响应，复核冷缓存和独立启动物理上滑 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-152` |
| U4 | 相机返回后两次打开设置的 10 fps 录屏未见横黑带。保留原动作顺序，用能捕获短时黑带的采样复验并与 G18 对照 | [原反馈与录屏](../progress/2026-11-21-user-test-issues.md#4-开发分支上的复现结果) | `task-196` |
| U5 | 冷开设置及滚动后截图的状态栏与搜索框已正常。滚动中短时偏深仍待按浅色模式连续观察 | [原反馈与复测](../progress/2026-11-21-user-test-issues.md#4-开发分支上的复现结果) | `task-199` |
| U11 | 内核 `7e5a3cee` 修复 `444f` 转换后，清缓存并重启，TrollStore 桌面图标显示正常 | [原场景与验收](../progress/2026-11-21-user-test-issues.md#81-trollstore-图标u11) | `task-200` 已关闭 |
| U12 | 所检红果安装包缺少声明的 iPhone 图标资源；按该包的输入约束归档 | [原包核查](../progress/2026-11-21-user-test-issues.md#82-红果短剧图标u12) | `task-201` 已关闭 |
| UX-01 | 拖动主屏图标跨页时断触，观察连续触点和最终落点 | [来源](../analysis/2026-11-08-issue-reassessment.md) | `task-202` |
| UX-02 | Spotify 冷启显示播放但无声，记录系统音频路由与交付 | [来源](../analysis/2026-11-08-issue-reassessment.md) | `task-203` |
| UX-03 | 小文件交付失败已修复；仅跟踪约 685 MB 下载末写后的 9.529 秒停帧 | [原修复与大文件记录](../analysis/2026-11-09-safari-download-fileprovider.md) | `task-204` |
| UX-04 | USB 引导苹果标志后转圈并重复充电提示，采集同一窗口的进程退出、充电状态和复位来源 | [来源](../progress/2026-12-02-device-fixes.md) | `task-205` |
| UX-05 | 备忘录与股票组件占位按用户原决定暂缓 | [搁置记录](../plan/2026-11-16-followup.md#1-当前基线与搁置边界) | `task-206`, `task-224` 暂缓 |
| UX-06 | 已见的「始终允许」符合原版两阶段。若完成授权、正常重启后同活动仍询问，再排查 | [来源](../plan/2026-12-03-issue-fix-sweep.md) | `task-207` 条件待办 |
| UX-07 | Resident Evil 4 实际运行与画面兼容，先区分历史着色器记录和现行版本上的可复现故障 | [来源](../../hackios-xnu-userland/docs/air.md) | `task-208` |
| UX-08 播放 | 红果仍已安装，原片缺可定位且可复播的样本。片源确认后验收解码器创建、竖屏首帧与连续播放 | [片源与复测条件](../analysis/2026-12-01-rca-m12-software-decode.md#12-红果全屏与横向-framebuffer-分配) | `task-96` |
| UX-08 全屏 | 早期候选四角读回通过。现行候选与对照均通过静默冷启动，原应用进入、退出全屏与返回仍待验收 | [横向分配记录](../analysis/2026-12-01-rca-m12-software-decode.md#12-红果全屏与横向-framebuffer-分配) | `task-248` |
| UX-09 | 空分享面板已验收。仅跟踪 TrollStore 收到大 IPA 的 URL 前 12.242 秒的停帧。确认原 IPA 位置，在既有健康轮次复用原场景，同一次停帧采集 Files 和 `SharingUIService` 的等待栈 | [大文件记录](../progress/2026-12-02-device-fixes.md#3-当晚新增问题) | `task-209` |
| UX-10 | 知乎单次白屏未伴随崩溃，原轮 Safari 回归通过。等相同导航的新记录再排查 | [原轮记录](../progress/2026-11-27-batch7-user-visible.md#2-b5r18-四判决11-27-下午pre-0024-基线稳定轮-41-分钟) | `task-210` 条件待办 |
| U3/U9 | 后摄实际方向与预览延迟、照片缩放前后方向分别验收 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-216` |
| U18/U20 | 相机暗光、户外、变焦及双向曝光补偿分别按原场景回归 | [来源](../progress/2026-11-21-user-test-issues.md) | `task-221` |
| G23/G24 | G23 主屏和 Files 长按异常已归档。普通 G24 转场也已通过，仅保留高驻留压力下的半屏分配条件 | [原场景与验收](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | `task-218` 已关闭；`task-223` 条件待办 |
| S14 | 第三方共享组有多个持有者时，验证卸载后其余持有者仍能使用容器 | [现行验收](system.md#2-可选择的后续事项) · [普通卸载回归](system.md#3-已解决归档) | `task-150` |
| S15 | 分开验证输入法、Wi-Fi、桌面位置及其余通知授权的跨重启一致性 | [现行验收](system.md#2-可选择的后续事项) · [已验文件](system.md#3-已解决归档) | `task-147` |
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

本次核对从顶层 `5b44255`、内核 `38d41e93`、用户态 `01028a4` 的工作树开始。§1–§6 按 Markdown 表格数据行计数，共 152 行。一个问题可以有多个场景，同一行也可能引用多个任务号。下表覆盖 `226–250` 共 25 个阶段任务，原审计阶段对应顶层 `63bbc47`、内核 `d6ad68b5`、用户态 `fb18bbd`。阶段归属根据仓库交接记录及三个仓库的提交对照。逐张任务卡原件及实时状态尚未取得。阶段结果按所属问题的验收条件判断。

| 近期任务 | 已核对的结论及后续范围 |
|---|---|
| 226 | [P13 接管](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收)已有内核投递与宿主生命周期记录；Sahara 设备端已实现并通过宿主与整核链接（内核 SHA `78f5a6b7…`）。下一步 bb=1 modem=3 单变量轮，按[验证清单](../../out/cellular-ui-review.RnLLd9/impl-verify/VERIFICATION.md) §4 核对 Sahara 收发、engage 自动运行、约 44 客户端创建与节点 0 往返、getSIMStatus 注册表填充，K90 Apple 用户态回调同轮核对。 |
| 227 | [S8](../analysis/2026-12-01-rca-s8-native-usb.md)已知首次喂狗成功，驻留查询仅覆盖当前 Fastboot 实例。独立复位须证明新实例、复位来源和有界耗时。 |
| 228 | [G22、G25](graphics.md#3-已解决归档)与[U7、U14](../progress/2026-11-21-user-test-issues.md#64-验证)按原故障归档。U14 超过旧等待限的四次对照使用缩小后的释放表。 |
| 229、231、234、235、237 | [G27](../analysis/2026-12-01-rca-g27-app-library-paging.md)已合入行绘制定时。四线程未缩短资源库三拍，融合缩放在宿主更慢。保留有明确变更的候选对照。 |
| 230、232、233、236 | [P14](../analysis/2026-12-01-rca-p14-sensors-last-mile.md)已用真机 A/B 确认正式 Data 清单重复会阻止采样，恢复单份后取得样本。待验实际光照、遮挡、运动和原生客户端。 |
| 238、239、243、244 | [P13 原厂预配归因](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收)。订阅选择及预配候选仍隔离。只读槽位映射已确认，原厂订阅启用决定及首次 GW 绑定仍缺同机同卡的获准时间线。 |
| 241、245、246 | [P13 同会话验收](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9-插卡状态nas-解析与后续验收)。早期真机对照已验证扩展读取格式，当轮实卡为 `DETECTED`，`task-241` 隔离候选的额外 NAS 查询未触发。默认关闭的被动记录已过宿主，用于同一 READY 区间内关联 NAS 请求、应答与失效边界。[12 月 4 日实卡复测](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#94-12-月-4-日的实体卡与注册读数) |
| 240、242 | [M1 硬解恢复](../analysis/2026-12-01-rca-m12-software-decode.md)中，受控拒绝后可停流、关闭并新开会话。原应用及同会话换尺寸仍待验收。 |
| 247 | [M18 停止计数](../analysis/2026-12-01-rca-m2-camera-ae-convergence.md#9-切换前摄后的用户态重启)。用户态 `fb18bbd` 修复停止日志中的诊断帧计数，宿主通过，现行离线发布包已包含修复。留机载荷仍用旧库，原切换场景与进程重启首因仍待验。 |
| 248 | [红果全屏](../analysis/2026-12-01-rca-m12-software-decode.md#12-红果全屏与横向-framebuffer-分配)。旧隔离候选四角读回通过，留机检查失败。内核 `43716cde` 修复 resolve 生命周期并补宿主回归。现行候选与对照均通过静默冷启动，原应用全屏交互仍待验收。 |
| 249 | [P19 开机亮度抖动](../progress/2026-11-27-batch8-opening.md#5-b5r24-判决11-27-凌晨flipwd13-组合轮)按 `b5r24` 原场景及交互验收关闭，现行内核保留修复。硬件渐变与 HBM 由 `task-181` 跟踪。 |
| 250 | 历史问题和近期任务的逐项复核归入本表。计划与交接的同步对应 `task-251`。 |

### 7.1 清单行数沿革

- `42e1eaa` 和 `63bbc47` 的六节问题表均为 144 行。
- `3c1363f` 增至 149 行。相机停止计数、解锁亮度、开机亮度抖动及 G33 已验场景各增加一行，UX-08 拆分播放与全屏后增加一行。S4／S14 和 S15／S16 的历史交叉引用各保留仍待验的子项，行数相同。
- 后续提交增加显示像素格式、P13 界面和 P13 WDS 三行，达到 152 行。各节依次为 33、21、27、19、5、47 行。

## 8. 后续登记

| 任务 | 已核对的范围 |
|---|---|
| 251 | 同步现行计划、进度和文档入口。旧交接保留当期实测并指向现行状态。 |
| 254 | 显示像素格式切换。列入 §1，独占显示与恢复验证是上机前置条件。 |
| 255 | [P13 SystemStatus 界面显示](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#91-systemstatus-发布合成)。两版发布库均与真机映射库读回一致，现行待验见 §3。 |
| 256 | P13 WDS 移动数据。`f7ef97f6` 的注册重查及后续 NAS 恢复查询补发均已过宿主和隔离链接。真机恢复与数据路径待验，见 §3。 |
| 257 | 顶层 `5bc08a5` 记录端点生命周期回归和隔离构建。WMS 接收计数分类与 Raw Send 事务匹配已通过宿主回归及隔离 ARM64 链接。WMS 事件注册已通过宿主回归，单变量真机收到匹配的成功应答。候选及回退基线均因 `Placement` 故障中止，正常留机仍待验收。实际短信收发及正文交付待获准后使用受控对端验收。独立双向音频和原版应用端到端操作仍待验收。[P13 语音与短信](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#7-语音和短信) |
