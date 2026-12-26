# 体验与性能问题清单

本清单按仓库问题编号跟踪用户可见的功能、稳定性和性能问题。各行附有专题或原始反馈链接。确认同一根因后，在同一问题下分别记录各场景的来源和验收条件。修复、原场景和回归验证按[关闭标准](../plan/2026-12-03-issue-fix-sweep.md#11-问题清单与关闭标准)核对。

「待复核归档」仅安排查阅既有修复、分支沿革与验收记录。核对完成前不安排开发或真机复测。已有记录覆盖原场景的直接归档；同一问题仍有残余时，只给未解决的范围保留待办。

## 1. 图形、显示与触控

| 编号 | 问题 | 状态 |
| --- | --- | --- |
| [G37](graphics.md) | 王者荣耀对局地面缺失、顶点缓冲泄漏（8192 句柄耗尽闪退）与灵动岛回读掉帧已修复（`g37g` 全图 120 fps），并补齐 PVRTC 解码；仍余每局随机的静态场景损坏（岩壁纯黑、龙发白发粉、地面偶发露天空）与升级时偶发闪黑待查 | 修复中 |
| [G38](graphics.md) | 多任务界面里横屏应用卡片四角有半透明遮罩，竖屏正常 | 待排查 |
| [G41](graphics.md#1-渲染与资源契约) | 从相册选照片设为墙纸：完整流程已通过，主屏显示所选照片，待 G43 收口后归档 | 修复中 |
| [G43](graphics.md#1-渲染与资源契约) | 照片内容分析在 GPU 上触发 SMMU 权限故障，GPU 停转、SpringBoard 反复重启 | 排查中 |
| [G44](graphics.md#3-已解决归档) | 原神进入场景后白屏：绑定语义已按原生修复，G45 验证轮错误清零，已归档 | 已归档 |
| [G45](graphics.md#3-已解决归档) | 原神 ir3 `uclz` 中止：后端补丁真机验证通过，原神进入可操作场景，已归档 | 已归档 |
| [G46](graphics.md#3-已解决归档) | 原神 3D 场景残余渲染缺陷：varying linkage 错位根因已修复，g51linkfix 轮真机画面全部正确，已归档 | 已归档 |
| [G47](graphics.md#1-渲染与资源契约) | 原神开启兼容模式后画面冻结：compare 采样根因已修并真机验证；对话框确认按钮合成触摸不生效，开启后回归未做 | 修复中 |
| [G48](graphics.md#1-渲染与资源契约) | OpenGL ES 颜色输出丢失 `yInvert`，导致星露谷、植物大战僵尸横屏画面与网易云自绘歌词层上下镜像；`g48t7` 轮网易云播放页与 GLES 无深度/带深度探针通过，星露谷与植物大战僵尸因未安装待验收 | 待验收 |
| [G49](graphics.md#1-渲染与资源契约) | 8／16 位整数顶点格式绑定到浮点输入时拒绝创建管线，已按原生 Metal 实测规则修复并通过宿主绘制对照；K90 触发场景未核实 | 待验收 |
| [G50](graphics.md#1-渲染与资源契约) | 跨线程等待未提交的命令缓冲会丢弃其工作和完成回调，已改为原生的阻塞语义并通过宿主测试；K90 触发场景未核实 | 待验收 |
| [G42](graphics.md#3-已解决归档) | 从桌面打开设置或 PiliPlus 后画面变白、上滑手势时变暗：已关闭 EDR 余量修复，`reuse-edroff` 轮桌面与应用帧亮度一致；恢复 EDR 的逐帧同步亮度契约见 P19 | 已归档 |
| [G40](graphics.md#3-已解决归档) | PiliPlus 播放入口 ES3 context 失败与 media_kit 强解包闪退已修复；`g40p6` 播放、音频计数、暂停恢复和退出通过，无新增 `Runner` 崩溃 | 已归档 |
| [G39](graphics.md#3-已解决归档) | [PiliPlus 文字与图标空白](../analysis/2026-12-14-rca-g39-impeller-binning.md)已在默认硬件分箱下修复。 | 已归档 |
| [G36](graphics.md#3-已解决归档) | M2Scaler 将接近白色的像素或不透明 Alpha 转为 0。K90 双平面和单平面回归已通过 | 已归档 |
| [G2](graphics.md) | 大画布双附件与 4× MSAA 已验收。日常驱动的格式 94 玻璃材质及寻址回归通过。CoreAnimation 已使用 memoryless 附件，整数附件按实际消费者验收。[采样修复](../analysis/2026-12-01-rca-g2-fbfetch.md#14-日常驱动的单级线性采样修复) | 条件待办 |
| [G3](graphics.md) | Mesa `0018` 修复两类误编译；宿主 16/16，两轮 A830 像素匹配 | 已归档 |
| [G7](graphics.md) | 已覆盖的 tile 样本有宿主结果。余 13 个 Apple4+ 模块待 Tile RenderPipeline 与实际消费者可用 | 条件待办 |
| [G18](graphics.md) | 后摄预览恢复，返回后打开设置的 104 个连续交换帧中未见横带。冷开及相机返回后的实屏瞬态待验。通知中心盖板场景另在 `b5r59` 通过 | 待验收 |
| [G28](graphics.md) | 全核 KDEBUG 采样确认拍照后 `VCPHEVC` 四线程占满四核（93.79%）抢占采集线程。用户态 `707e95f` 为 `annibale-camera` 启用 `THREAD_TIME_CONSTRAINT_POLICY`（`curpri=97`）后，K90 亮场三张实拍的测光与对焦抢占归零，105 对快门后预览零超过 50 ms，最长预览间隔由 54.7～157.3 ms 降至 43.66～48.18 ms，最长软件锁存为 34.73～41.69 ms，两张 4032×3024 HEIC 完整解码。残余 43～48 ms 预览切片竞争与照片分析待续。[实时调度实测](../analysis/2026-12-01-rca-g28-camera-gpu-tail.md#24-四核归属采样与采集线程实时调度) | 待验收 |
| [G31](graphics.md) | Safari 八标签概览实测 10 张 BGRA 全图 Alpha 为 255。历史格栅仍缺同帧绘制与实屏对照 | 待验收 |
| [G33](graphics.md) | `8b7953f6` 的等待后回收已过宿主。普通负载下 40 MiB GPU 写入回读通过。`s2d` 高占用场景仍待验 | 待验收 |
| [G34](graphics.md) | 23G90 已通过归零、父子计数与注销回归。小组件已采进程和全局读数，RenderBox 池内回收时间待测 | 待验收 |
| [S7](graphics.md) | 合成节拍已对齐面板，零拷贝扫描输出已启用，翻页稳定段 119.5～120.0 fps。日常使用待验收 | 待验收 |
| [G10](graphics.md) | 1216×1536 的 Clear／Load 已取得独立 pass 时间，整图像素符合预期。原页面的长帧归属待验 | 待验收 |
| [G11](graphics.md) | GPU 挂起判据（真机自然挂起观察） | 待验收 |
| [G12](graphics.md) | 当前画布同龄对照已完成，可选画布待目标尺寸；资源库掉帧见 G27 | 条件待办 |
| [G27](graphics.md) | 四线程未减少资源库三拍，融合缩放在宿主更慢。保留行绘制定时用于下一候选对照 | 待验收 |
| [G29](graphics.md) | SpringBoard 转场的长间隔 | 待验收 |
| [G35](graphics.md) | 键盘拖动最长交帧间隔为 233.8 ms，输入继续到达。工作队列锁与单帧的因果关系待核对 | 待验收 |
| [G6](graphics.md) | 可清除纹理状态、清空重建和像素读回已通过 | 已归档 |
| [G14](graphics.md) | 地图四模式缩略图恢复，`SnapshotService` 无绘制失败 | 已归档 |
| [G32](graphics.md) | 天气详情页、10 日温标条与 `N3Oc3mtc4nlnlnl` 全黑；批 27 真机通过 | 已归档 |
| [S6](graphics.md) | 格式 94 三条原生路径通过；其他 XR 布局按需另验 | 已归档 |
| [G8](graphics.md) | IOMFB selector 74／18／78／88 已验收；其余色彩接口按消费者另立 | 已归档 |
| [G9](graphics.md) | Goodix 活跃采样已恢复；仅余端到端长帧与触摸至实屏延迟 | 待验收 |
| [G15](graphics.md) | NIR 缓存跨重启复用与真机耗时通过；剩余锁和预热竞争归 G29 | 已归档 |
| [G30](graphics.md) | 优先级与基础恢复已验；仅余故障单槽隔离和其他客户端继续提交 | 待验收 |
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
| [M18](multimedia.md) | 切换前摄后桌面与相机进程重启 | 待验收 |
| [M18（相机停止计数）](../analysis/2026-12-01-rca-m2-camera-ae-convergence.md#9-切换前摄后的用户态重启) | 工作线程退出后读取计数，双向切换与重复停止记录均通过 | 已验收 |
| [M20](multimedia.md#3-已解决归档) | 王者荣耀大厅声音停止、开局卡死。插件 Codec 改为 4 声道后，大厅声音与训练营开局通过 | 已验收 |
| [M19](multimedia.md#3-已解决归档) | 奇数尺寸的 10 位相机缓冲区漏写色度边缘。三个格式均已在 K90 按完整色度平面验证 | 已归档 |
| [M3](multimedia.md) | 扬声器实际出声与音量控制。已核对按键作用对象与两种音量调节路径。[#9 音量停在最高档和 #10 音量归零仍出声](../analysis/2026-12-12-ux02-speaker-playback.md)分别验收 | 待验收 |
| [M21](multimedia.md) | 冷启动进入桌面后音量条偶尔延迟出现 | 待排查 |
| [M16](multimedia.md) | `s2d` 已验切入、切换无咔嗒。仅余近远点按对焦听感与 OIS 来源 | 待验收 |
| [M6](multimedia.md) | 相机画质调校（人像模式属外部边界） | 待验收 |
| [M7](multimedia.md) | 板级核对、条纹及 TFE2 单帧 RAW 已有记录。ISP 持续输出待重建旧诊断输入后验收 | 条件待办 |
| [M10](multimedia.md) | 默认 HEVC 与实验 H.264 均通过跨进程编码和 [Mac 解码校验](../analysis/2026-12-01-rca-m10-video-encode.md#11-12-月-14-日跨进程-avc-实验)。控制中心录屏的 `AVAssetWriter` 链已修复；普通应用注册分发、系统相机录像 MOV 与持续负载待续。 | 待验收 |
| [M11](multimedia.md) | 当前 SLM 建管线冷／暖耗时已实测，实际派发及历史长等待的归属待验 | 待验收 |
| [M12](multimedia.md) | H.264 短片像素与客户端 CPU 已核对，Safari 播放 VP9 返回错误 4，零帧 | 待验收 |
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
| [P3](platform.md) | 四次设置扫描正常完成，噪声与固件一致，已关联发送速率实测 867 Mbit/s。[#40](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40#issuecomment-7890342332) 收包与重连修复待实测，固件取消、超时及高干扰漫游待验 | 待验收 |
| [P27](platform.md) | 首次搜索并加入 Wi-Fi 等待约两分钟。已在宿主复现关联时丢弃排队扫描，原场景的耗时分布待查 | 待排查 |
| [P28](platform.md) | 能扫描到 Wi-Fi，输入密码后提示无法加入网络。待核对故障机的关联请求汇总 | 待排查 |
| [P13 无卡待机](platform.md) | [#5](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/5) 已定因一种触发：[基带鉴权遇争用后被放弃](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#926-安全世界的等待队列)，内核已修复，待反馈者用新版本复核 | 待验收 |
| [P13 RPMB](platform.md) | [#20](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/20) 联通单卡开机后无服务，待原机复测基带许可校验与持续注册 | 待验收 |
| [P13 双卡](platform.md) | [#18](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/18) 电信与广电双卡时运营商显示和业务异常，待同机单卡对照 | 待排查 |
| [P13 双卡](platform.md) | [#20 后续反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/20#issuecomment-7904150476) 移动与联通双卡时卡 2 业务异常，已修改预置值，待真机对照 | 待验收 |
| [P5](platform.md) | K90 已在 3 Mbaud 收齐短应答，完成固件下载、Reset 和系统交接。耳机配对、重连与持续音频待验 | 待验收 |
| [P7](platform.md) | 蓝牙名称与扫描条件 | 待验收 |
| [P8](platform.md) | 充电状态与功率 | 待验收 |
| [S8](platform.md) | 已知驻留 Fastboot 查询可用。待验独立有界复位的新实例、复位来源、用时及 DWC3/DMA 归属 | 待验收 |
| [P9](platform.md) | 锁屏、唤醒、桌面翻页、联网、面板休眠与整片睡眠通过，iOS 自身的系统休眠未接入 | 待验收 |
| [P10](platform.md) | 原生温控服务与传感器 | 待验收 |
| [P11](platform.md) | 只读 SCMI 档位已与四个逻辑 CPU 的短链读数对照，调速请求和 GPU 时钟仍待验 | 待验收 |
| [P12](platform.md) | 两次开机已读到 TSENS 缓存命中与仅由缓存提供的峰值。固件温度保护与 ACD 待验 | 待验收 |
| [P13](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#94-12-月-4-日的实体卡与注册读数) | 基带、电话、短信与移动数据 | USIM 停滞根因已确认：`a41e9586` 将非 GSI `PAS_MEM_SETUP` 窗口从整段 carveout 收缩到 ELF image span，映射顺序补丁与 RMTFS `b31ddd52` 已排除；修复 `2352ea53` 非 GSI 恢复整段、GSI 保持 span。12 月 5 日单变量复测轮（载荷 `c6f09c2d…`，内核 `80c52c5d…`）`app_st=2`、主 GW 分配、PIN 一次 accepted，同一 MPSS 会话 READY 区间 18、NAS 注册+PS 附着（5G），930.97 秒无命令空闲注册保持、无复位/SSR，Wi-Fi 回归通过，SIM／注册阶段已验收。[USIM 定因与真机复测](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#94-12-月-4-日的实体卡与注册读数) 原厂首次 GW 绑定来源仍待确认；更长时间运行、重启后恢复、短信/通话/数据业务与原版接管仍待验，[#66 连续来电](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#928-连续来电与麦克风关闭2026-12-26) 需获准的受控对端。 |
| [P13 界面子项](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#91-systemstatus-发布合成) | 独立基带的 SystemStatus 服务显示 | 已验证 `01028a4` 和 `c8f0b97` 发布库的真机载入。既往独立基带开机的状态栏裁剪仅见 Wi-Fi 和电量，设置主列表无「蜂窝网络」。界面状态与实卡注册仍待同轮核对，原版接管及业务仍待验收。[同开机观察](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#94-12-月-4-日的实体卡与注册读数) |
| [P13 WDS 子项](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#6-apn-与移动数据) | 移动数据会话与实际双向收发 | WDS 在 UIM 失效后须重新确认 `READY` 和 NAS 注册。有效 NAS 指示撤销在途恢复查询后，既有轮询会重发并等待新的匹配应答。宿主及隔离链接通过。IPA/GSI 接收候选已建完 bringup 序列、事件环 RP 寄存器路径、RX poll 与 QMAP v5 接 `pdp_ip0`、DPM Open Port 客户端（宿主 20/20，内核 `b875c77f…`）。第二里程碑已实现发送 TRE 提交路径、IPA 端点 init 寄存器机制层（IPA_HW_v5_5、configure-then-enable、配置值经 ops 注入、hdr_len 8/4 随协商）与 AP SID 0x4a0 SMMU 映射就绪层，宿主 24/24、隔离链接通过（内核 `4de570d7…`）。apps_smmu 候选 apply 干净、9 项宿主通过；§8 两处 loader 回收条件已实现（osfmk/arm64 `psci_smp_others_stopped()` 门控 iris/cam 无锁回收、相机 bank 未配置 CBAR 时跳过），宿主 52 成功含新增 psci-smmu-reclaim/camera-bank-reclaim 及敏感性反证、隔离链接通过（内核 `855de4b4…`）。候选集成与 IPA ops 注册胶水（`annibale_ipa_smmu_register`→`annibale_ipa_smmu_set_ops`，映射失败 ops 留 NULL）已入库，宿主 54 成功含 apps-smmu/ipa-smmu-ops 及 bank_retained=NULL/门控翻真双敏感性反证，apply.sh 全新制备整核链接通过（内核 `895a59c3…`，新文件经 patch04 注册 conf/files 可复现）。`smmu_sid_owned` 仍 false：待真机只读确认 AP SID 0x4a0 的 SMR/S2CR/CBAR 映射与保留区间；`gsi_ee_confirmed` 独立门控按 gsi-ee-checklist 另行观测，门控仍停 `IPA_STOP_SMMU_SID`。filter/routing 与 modem IPA-QMI 握手未实现，数据面真机收发待验；依赖顺序为先真机确认 IPA 寄存器基址与 RX 格式、再确认 DPM vs IPA-QMI 控制路径、再取 `ipa_qmi_service_v01.h` 与 MHI 契约。[候选实现与宿主验证](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#6-apn-与移动数据) 数据路径可用、同会话确认 USIM `READY` 和 NAS 注册并取得移动数据业务授权后，再验收参数、双向流量与 Stop 清理 |
| [P14](platform.md) | 加速度和陀螺仪静置各读到 12/12 个样本。开机首份光感和接近事件已在真机核对，非零照度字段已过宿主回归。用户态 `707e95f` 已修复 HID 回调队列自锁导致的 `0x10004003` 超时与接近服务启动拒收，见[S31 与 P14 定因修复](../analysis/2026-12-01-rca-p14-sensors-last-mile.md#20-s31-与接近服务启动超时的根因和修复)。轴向、原生客户端和光照或遮挡变化待验 | 待验收 |
| [P16](platform.md) | 原场景 Iris VPU 停机已通过，仍待 GPU 正常释放、再启动及故障复位 | 待验收 |
| [P17](platform.md) | AirDrop 与投屏实际传输 | [隔空投送默认启用，真机回传成功](../analysis/2026-12-01-rca-p17-airdrop-awdl.md#15-默认配置验收)。待查首次接收超时、取消重试后重复目标、大文件直连速度和 Wi-Fi 信号波动。蓝牙启动超时跟进 P6。[Iris 屏幕镜像](../analysis/2026-12-01-rca-p17-airdrop-awdl.md#165-iris-编码与画面转换)已在 Mac 原版接收器上验证翻页，待测端到端延迟、横屏和音画同步。 |
| [P18](platform.md) | USB 当次 UTC 已验，RTC 失败及越界处理已有宿主检查。旧日期、独立上电、联网校时及跨重启保持待验 | 待验收 |
| [P19](platform.md) | DCS 渐变与 HBM | 待验收 |
| [P20](platform.md) | iOS 关机与重启后 loader 的处理 | 待验收 |
| [P22](platform.md) | 设置滚动实测 48.97 帧/秒，两个完整窗口均触及温度上限。限频对帧率的影响待对照 | 待验收 |
| [P23](platform.md) | 息屏正常待机 15 分钟平均 0.26～0.35 W，合计 0.29 W，静置约 1.1 W，翻页约 3.1～3.3 W，均高于原厂；见[息屏待机](../analysis/2026-12-23-soc-sleep-standby.md)与[滚动功率](../analysis/2026-12-22-display-clock-and-scroll-power.md)。后摄附近温升待复测 | 待验收 |
| [P4](platform.md) | 单台 K90 跨两轮地址、关联和路由已验；仅余两台同网对照 | 条件待办 |
| [P6](platform.md) | 已修复启动线程创建失败后的等待及控制连接状态。两份载荷均在首次查询 ROM 版本时发送超时，三个采样点均读到 CTS=0。复位后的 CTS 变化、会话拆除与 IBS 唤醒待查 | 待验收 |
| [P15](platform.md) | 锁屏指纹区防误触和熄屏按住解锁已通过用户复测，拔线深睡唤醒和待机电流待验。追加第二枚后曾丢失已有指纹，目录重载已修复。待验证取消追加后仍能识别首枚，再复核图标时延、录入重试与应用认证。 | [锁屏误触与熄屏按压唤醒](../analysis/2026-12-25-touchid-feasibility.md#11-锁屏误触与熄屏按压唤醒)、[追加指纹故障](../analysis/2026-12-25-touchid-feasibility.md#1011-追加指纹后原指纹消失)、[锁屏复测](../analysis/2026-12-25-touchid-feasibility.md#106-fp-b9r2-首触解锁复测) |
| [P24](platform.md) | 自动锁定与空闲定时器；真机空闲熄屏及连续交互通过 | 已归档 |
| [P21](platform.md) | Wi-Fi 主动关联成功，断开后约 6 秒自动重连 | 已归档 |
| [P33](platform.md) | 亮屏黑屏、拔线后复位。两个场景分别验收 | 三次唤醒和 USB 休眠通过，待[拔线复测](../progress/2026-12-26-p33-p13-handoff.md) |
| [P34](platform.md) | 红外遥控小米电视与移动机顶盒，用户确认可用；机顶盒编码方案与电源键重复测试待登记 | 待验收 |
| [P35](platform.md) | NFC 与门禁卡静默刷卡（方向三为主线，方向二为备选）；[可行性与方案](../analysis/2026-12-25-nfc-access-card-feasibility.md) | 待实现 |
| [P25](platform.md) | 开机后插入的数据线无法连接 loader，取日志需插线开机 | 待研究，暂缓 |
| [P26](platform.md) | CarPlay 连接与交互 | [无线车辆搜索和合成画面编码已实测](../analysis/2026-12-14-p26-carplay.md)，待接收端验证配对、iAP2 和交互，有线另验 |

## 4. 系统、存储与应用

| 编号 | 问题 | 状态 |
| --- | --- | --- |
| [S32](system.md) | 还原所有设置后进度条停滞。待区分还原任务、重启和数据卷挂载阶段 | 待排查 |
| [S35](system.md) | 安装或复制大文件时全系统写入停顿十几秒，蓝牙服务可能重启 | 共享 extent 与写时复制已通过宿主检查，待真机验收 |
| [S36](system.md) | `mobileassetd` 与 `cryptexd` 在 `libimage4` 初始化时崩溃 | 待排查 |
| [S34](system.md) | 闲置时后台服务反复要求验证设备密码，认证成功后钥匙串写入失败 | 后台写入与重新锁屏后读写通过，待验证受保护项目 |
| [S33](system.md#3-已解决归档) | K90 已通过锁屏密码设置、改密与电源键再次锁屏验收，保护范围见 [S33 分析](../analysis/2026-12-19-s33-passcode-ratchet.md) | 已归档 |
| [S31](system.md#3-已解决归档) | 确认与 P14 接近服务属性 RPC 超时同源；用户态 `707e95f` 拆分 HID 回调队列与传感器轮询队列后，K90 全轮零 `10004003` 超时且桌面和显示服务无重启 | 已归档 |
| [S1](system.md) | 普通退出刷新已验收。测试卷仍需分开验证 drain 超时、checkpoint 错误及最终提交失败 | 待验收 |
| [S2](system.md) | 常规刷写已回归，专项验证 FUA 与写回超时。任意原位更新的掉电原子性按需求触发 | 待验收 |
| [S5](system.md) | 设置图标切回已验，原第三方应用因签名加载失败还没有可复用进程 | 待验收 |
| [S9](system.md) | 可写 APFS 的同步 CPU、实际 `ENOSPC` 及事务回滚 | 待验收 |
| [S11](system.md) | 后台服务剩余尾项（`mediaanalysisd` / `bluetoothd`） | 待验收 |
| [S12](system.md#3-已解决归档) | `input26-service` 属性并发修复加 `libannibale-mescal.dylib` 20 字节 `SHA-1` 摘要转发内置 `sapd`（默认开启），K90 桌面天气小组件冷启动显示与主程序搜新城市即时返回均验收通过，见 [S12 设计](../plan/2026-12-20-s12-mescal-forwarding-design.md#11-天气签名本机化方案已定进程内就地改写) | 已归档 |
| [S17](system.md) | 已核对 JIT 相关内核行为，等明确需验收的 LiveContainer 版本与应用 | 条件待办 |
| [S18](system.md) | `/private/var` 已由 APFS 接管。K90 已核对普通删除和替换后的文件内容与链接数；K90 写代数实测全为 0，原生参照、E5RT 缓存及回收待核 | 待验收 |
| [S19](system.md) | 保留 24 MHz 换算，先明确 23G90 音频时间契约和可比性能样本 | 条件待办 |
| [S21](system.md) | 应用商店式安装入口 | 待验收 |
| [S11（`batteryintelligenced`）](system.md) | `TimeAtHighSoc` 崩溃已修。`b5r85` 跨原崩溃窗口，`b5r86` 回归稳定 | 已归档 |
| [S11（`locationd`）](system.md) | 关抢占时写路径 `EFAULT` 已修，宿主和六轮真机回归通过 | 已归档 |
| [S20](system.md) | UFS 异步错误处理已修，宿主错误注入与真机持续读取分别通过 | 已归档 |
| [S13](system.md) | 裁剪系统卷引起的 Spotlight 崩溃已归档；仅余 ScreenContinuity 功能验证 | 待验收 |
| [S15](system.md) | 键盘选择、Wi-Fi 重连及八个图标位置跨重启通过，实际通知投递与显示待验 | 待验收 |
| [S16](system.md) | 中文界面、原六语种字体与日历通知权限已验收 | 已归档 |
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
| X1 | 充电振动手感，按 P2 保留机械振幅、谐振与用户听感验收 | [RCA 复核](../analysis/2026-12-02-rca-review.md) | 待验收 |
| NET-APP | Safari 实际测试页初开及两次刷新均返回 HTTP 200 并渲染，原网络故障判断已排除 | [批 N](../progress/2026-12-02-batch-n-results.md#1-safari-实际刷新的页面) | 已归档 |
| X2 | 小文件归档提速、200 MiB 分段计时、ARM64 硬件 CRC-32 与 Data 卷重启持久化已验；用户态 `707e95f` 与 `rsh.py` 自适应轮询将 `pull` 由 7.230 降至 4.636 s、有效吞吐升至 15.606～15.849 MB/s。`xnuloader` 现运行在 USB 2.0 高速（单 `push` 31.24 MB/s），端到端达 30 MB/s 需 USB 3.0 链路或 `S8` | [批 29 小文件](../progress/2026-11-29-batch29-results.md#128-推送工具与关机原因) · [突发轮询与 USB 2.0 边界](../analysis/2026-12-01-rca-x2-push-throughput.md#10-突发轮询提速与-usb-20-链路边界) | 待验收 |
| X3 | 已定位 SpringBoard 发出撤下启动画面请求。仍需查请求前的等待与首次可交互时刻 | [启动分段](../analysis/2026-12-01-rca-x3-backboardd-boot-wait.md) | 待验收 |
| X4 | GPU 抢占异常，首个失败条件与安全恢复 | [来源](../analysis/2026-12-01-rca-x4-preempt-gpu-crash.md) | 待验收 |
| U1 | 缺少启动图标或上滑无响应，复核冷缓存和独立启动物理上滑 | [来源](../progress/2026-11-21-user-test-issues.md) | 待验收 |
| U4 | 相机返回后两次打开设置的 10 fps 录屏未见横黑带。保留原动作顺序，用能捕获短时黑带的采样复验并与 G18 对照 | [原反馈与录屏](../progress/2026-11-21-user-test-issues.md#4-开发分支上的复现结果) | 待验收 |
| U5 | 冷开设置及滚动后截图的状态栏与搜索框已正常。滚动中短时偏深仍待按浅色模式连续观察 | [原反馈与复测](../progress/2026-11-21-user-test-issues.md#4-开发分支上的复现结果) | 待验收 |
| U11 | 内核 `7e5a3cee` 修复 `444f` 转换后，清缓存并重启，TrollStore 桌面图标显示正常 | [原场景与验收](../progress/2026-11-21-user-test-issues.md#81-trollstore-图标u11) | 已归档 |
| U12 | 所检红果安装包缺少声明的 iPhone 图标资源；按该包的输入约束归档 | [原包核查](../progress/2026-11-21-user-test-issues.md#82-红果短剧图标u12) | 已归档 |
| UX-01 | 拖动主屏图标跨页时断触，观察连续触点和最终落点 | [来源](../analysis/2026-11-08-issue-reassessment.md) | 待验收 |
| [UX-02](multimedia.md) | Spotify 冷启显示播放但无声，重启后仍可复现 | [原反馈](../analysis/2026-11-08-issue-reassessment.md) · [#9 日志与固件对照](../analysis/2026-12-12-ux02-speaker-playback.md) | 待排查 |
| UX-03 | Safari 下载大文件，收完响应后界面停顿。采集交付最终 URL 前的线程栈和卷锁等待，复测约 185 MB 和 685 MB 文件 | [下载时序](../analysis/2026-11-09-safari-download-fileprovider.md#11-12-月-26-日-safari-下载-ipa-时的停顿ux-03) | 待验收 |
| UX-04 | USB 引导苹果标志后转圈并重复充电提示，采集同一窗口的进程退出、充电状态和复位来源 | [来源](../progress/2026-12-02-device-fixes.md) | 待验收 |
| UX-05 | 备忘录与股票组件占位按用户原决定暂缓 | [搁置记录](../plan/2026-11-16-followup.md#1-当前基线与搁置边界) | 暂缓 |
| UX-06 | 已见的「始终允许」符合原版两阶段。若完成授权、正常重启后同活动仍询问，再排查 | [来源](../plan/2026-12-03-issue-fix-sweep.md) | 条件待办 |
| UX-07 | Resident Evil 4 实际运行与画面兼容，先区分历史着色器记录和现行版本上的可复现故障 | [来源](../../hackios-xnu-userland/docs/air.md) | 待验收 |
| UX-08 播放 | 红果在当前日常载荷的推荐流中通过播放、暂停和继续播放；此前竖屏正片和清屏也已通过。片源帧率、实际出声及音画同步待查；实际面板是否出现横向接缝待复查 | [当前载荷复测](../analysis/2026-12-01-rca-m12-software-decode.md#日常载荷下的画面与音频复测) | 已完成竖屏复测 |
| UX-08 全屏 | 红果竖屏清屏模式已验证进入、持续播放和退出。本次安装包仅在 iPad 声明横屏，横向输出需用支持横屏的 iPhone 应用验收 | [横向分配记录](../analysis/2026-12-01-rca-m12-software-decode.md#12-红果全屏与横向-framebuffer-分配) | 待验收 |
| UX-09 | 空分享面板已验收。已启用原地打开。复测分享服务交付前的停顿、实际交付方式和确认框延迟，核对大 IPA 是否重复写入 | [分享面板](../progress/2026-12-02-device-fixes.md#3-当晚新增问题) · [接收副本](../analysis/2026-11-30-ro-freeze-sample-analysis.md#71-打开到确认框ux-09) | 待验收 |
| UX-10 | 知乎单次白屏未伴随崩溃，原轮 Safari 回归通过。等相同导航的新记录再排查 | [原轮记录](../progress/2026-11-27-batch7-user-visible.md#2-b5r18-四判决11-27-下午pre-0024-基线稳定轮-41-分钟) | 条件待办 |
| U3/U9 | 后摄实际方向与预览延迟、照片缩放前后方向分别验收 | [来源](../progress/2026-11-21-user-test-issues.md) | 待验收 |
| U18/U20 | 相机暗光、户外、变焦及双向曝光补偿分别按原场景回归 | [来源](../progress/2026-11-21-user-test-issues.md) | 待验收 |
| G23/G24 | G23 主屏和 Files 长按异常已归档。普通 G24 转场也已通过，仅保留高驻留压力下的半屏分配条件 | [原场景与验收](../analysis/2026-11-17-transient-render-and-icon-fixes.md) | G23 已归档，G24 条件待办 |
| S14 | 第三方共享组有多个持有者时，验证卸载后其余持有者仍能使用容器 | [现行验收](system.md#2-可选择的后续事项) · [普通卸载回归](system.md#3-已解决归档) | 待验收 |
| S15 | 键盘选择、Wi-Fi 重连及第一页八个图标的位置已通过同载荷重启对照，通知投递与显示待验 | [现行验收](system.md#2-可选择的后续事项) · [已验文件](system.md#3-已解决归档) | 待验收 |
| UX-11 | App Store 浏览、账户登录与原生加密包安装分开跟踪 | [来源](../analysis/2026-11-27-fairplay-appstore-feasibility.md) | 待验收 |
| UX-12 | 语音备忘录启动黑屏退出。M8 已验证麦克风输入，应用仍需冷启动、建立录音会话、保存并重开验证。在隔离环境使用测试内容，播放前征得同意 | [旧故障](../analysis/2026-11-05-app-exits-root-cause-and-fixes.md#5-语音备忘录voicememosapp退出根因与暂缓说明) · [M8](multimedia.md#3-已解决归档) | 待验收 |
| MISC-9 | 锁屏后重进设置隐私页卡住；另验控制中心蓝牙在服务超时或重启后是否恢复。两条触发分别取主线程栈 | [现场与 H4 修复](../progress/2026-11-18-ui-freeze-bluetoothd.md) | 待验收 |
| UX-13 | 灵动岛物理遮罩和开孔位置，随 G21 验证；检查实屏几何、静态到展开、缩放及转场 | [批 29](../progress/2026-11-29-batch29-results.md) | 待验收 |
| UX-14 | 提醒事项、备忘录、计算器的原应用回归。用测试数据新增提醒和本地备忘录，退出重开并读回；计算器冷启动后验证一次基本运算。旧镜像的临时容器做法不沿用 | [历史退出记录](../analysis/2026-11-05-app-exits-root-cause-and-fixes.md) · [进度表](../plan/2026-10-23-tracking.md) | 待验收 |
| UX-15 | TrollStore 等待确认后安装返回 166。原地打开和临时文件管理已通过宿主检查，真机复测立即确认、等两分钟后确认和取消，核对原件与临时文件 | [清理时序和安装结果](../analysis/2026-11-30-ro-freeze-sample-analysis.md#72-等待确认后返回-166ux-15) · [实现](../analysis/2026-11-30-ro-freeze-sample-analysis.md#73-原地打开与确认期间的文件访问) | 待验收 |
| P19（SDR 调光） | 设置转场短暗与低亮度滑块异常按历史修复记录和用户确认归档。HBM 与面板硬件渐变继续按 P19 跟踪 | [根因与修复](../plan/2026-11-06-issues-and-followup.md#14-进入设置子页面时背光短暂变暗再恢复与低亮度滑块线性区间) · [滑块回归](../progress/2026-11-10-arch-review-execution.md#4-屏幕高亮度与控制中心滑块低位不同步的根因与修复方案) | 已归档 |
| P1（解锁亮度） | 历史解锁亮度重置已修；40.513 nits 跨两次重启和解锁保留 | [原场景与验收](../plan/2026-11-16-followup.md) | 已归档 |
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
| P13 界面显示 | [P13 SystemStatus 界面显示](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#91-systemstatus-发布合成)。两版发布库均与真机映射库读回一致，现行待验见 §3。 |
| P13 移动数据 | P13 WDS 移动数据。`f7ef97f6` 的注册重查及后续 NAS 恢复查询补发均已过宿主和隔离链接。真机恢复与数据路径待验，见 §3。 |
| P13 语音与短信 | 顶层 `5bc08a5` 记录端点生命周期回归和隔离构建。WMS 接收计数分类与 Raw Send 事务匹配已通过宿主回归及隔离 ARM64 链接。WMS 事件注册已通过宿主回归，单变量真机收到匹配的成功应答。候选及回退基线均因 `Placement` 故障中止，正常留机仍待验收。实际短信收发及正文交付待获准后使用受控对端验收。独立双向音频和原版应用端到端操作仍待验收。12 月 8 日原版 CommCenter 注册后，「信息」发往 10086 的短信在 5G 与 LTE（CS 已附着）下均显示「尚未送达」；来电立即挂断。默认参数下 CommCenter 因 `bb activated: false` 不发送；加 `bb_sim_activation=1` 后发出 WMS Raw Send，5G 仅分组域注册时模块答 `QMI_ERR_NETWORK_NOT_READY`，还需 LTE 的 CS 附着或 IMS。[P13 语音与短信](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#7-语音和短信) · [12 月 8 日轮次](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9225-复位后不再恢复与-commcenter-的复位来源) |
