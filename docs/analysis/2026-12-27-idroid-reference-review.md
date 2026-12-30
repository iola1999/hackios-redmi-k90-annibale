# iDroid 参考对照与对 K90 的借鉴建议（2026-12-27）

本文对照 [tiann/iDroid](https://github.com/tiann/iDroid) 的整体架构与图形补丁，同时梳理其 iOS 用户态适配、固件制备工具和测试工程体系，结合 REDMI K90（SM8750，iOS 26.6.2 / 23G90）的当前源码与[体验与性能问题清单](../backlog/experience-and-performance.md)，列出可借鉴项、对应的问题编号以及明确不采用的部分。

§1～7 记录 12 月 27 日的初次对照，实施结果见[吸收计划](../plan/2026-12-27-idroid-absorption-plan.md)。[§8](#8-idroid-v0130-显示与渲染性能2026-12-28) 对照正式版的 AHB 直出与硬件合成，并复算 K90 已有真机记录。[§9](#9-k90-离线实现与验收范围2026-12-28) 记录 K90 离线实现与验收条件。[§10](#10-k90-真机对照2026-12-28) 对比真机上的界面帧间隔、视频合成、片上渲染与管线预热。

## 1. 核对基准与路线差异

本轮对照的仓库提交如下。跟踪文档不记录本机绝对路径，用环境变量 `IDROID_DIR` 指代本地 `iDroid` 克隆，实际路径保存在未跟踪的 `docs/analysis/local/reference-repos.md`。

| 仓库 | 分支与提交 | 日期 | 说明 |
| --- | --- | --- | --- |
| [tiann/iDroid](https://github.com/tiann/iDroid) | `main` `1a7bdada` | 2026-12-26 | 当前推进至 iOS 27.2.1（`24B156`），兼支持 iPadOS、macOS、watchOS、tvOS 与 HomeView |
| 顶层仓库 | `main` `7498c26` | 2026-12-27 | 文档、脚本与问题清单 |
| `hackios-xnu-kernel` | `k90-port` `f7f9f1ce` | 2026-12-27 | XNU 12377、loader、`AnnibaleMetal` 用户态驱动与各硬件驱动 |
| `hackios-xnu-userland` | `k90-port` `4274585` | 2026-12-27 | 用户态服务、AIR/Mesa 编译器与工具 |

两个项目的底层架构属于不同路线。`iDroid` 运行在未 root 的 Android 应用沙箱内，以 `seccomp` 和用户态 `ikernel` 模拟 XNU，将 Metal 经 `reims-vgpu` 和 `metal2vulkan` 转译到 Android Vulkan，外设全部桥接 Android API。本项目在 K90 裸机运行真 XNU 12377 内核与硬件驱动，图形栈走 `AIR -> NIR -> ir3` 直接编译。

双方运行同一代未修改的苹果 iOS 用户态，面对相同的 CoreAnimation、Metal 与 OpenGL ES 图形接口，以及 VideoToolbox、CoreBrightness、CarPlay、launchd 系统服务契约和 Adreno 8xx 硬件特性。可借鉴的重点落在上述共有契约、工具链与工程测试方法。

## 2. 图形、Metal 与渲染性能

### 2.1 管线预热增加崩溃隔离、内容去重与编译队列避让（G15、G29）

核对 [annibalemetal_prewarm.inc](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm.inc) 可知，本项目已实现 `harvest + prewarm` 与 `commit_in_flight` 短暂退让（最多等待 4 次、每次 2 ms），记录上限为 512 条。现有实现尚未做崩溃隔离和模块字节去重，也未感知前台管线编译池是否忙碌。

`iDroid` 的 `docs/gpu/pipeline-precompile.md` 提供了三项可直接吸收的加固设计。

- **崩溃隔离（crash quarantine）**：预热每条管线前先将条目名和 library key 写入 `current` 标记文件，编译完成后删除。下次启动若发现残留 `current`，将对应管线条目写入 `quarantine` 永久跳过；同一个 library 连续两次在预热期触发异常中止则隔离整库。该机制可以防止单条异常着色器在每次重启预热时触发连续崩溃。
- **内容寻址去重与容量封顶**：将 metallib 字节按 content key 独立存入 `blobs/<key>`，管线条目只记录 key。单写线程维护 128 MiB 上限并在超限时按 LRU 裁剪至 96 MiB，优先删除无引用 blob。
- **低优先级避让与窄化缓存键**：预热线程以低优先级（`nice 10`）运行，每次开始编译前检查 `CompilePool::busy`，前台编译池忙碌时按 50 ms 步长等待。缓存失效哈希只纳入 GPU 编译器与驱动二进制，升级内核其他模块时不清空着色器缓存。

### 2.2 Compute 共享内存清零与 Metal 语义核查（G37、G2、G38、G48、U5、G31）

核对 [air_entry.inc](../../hackios-xnu-userland/tools/mesa/air/air_entry.inc) 与 [air_metal_compute.inc](../../hackios-xnu-userland/tools/mesa/air/air_metal_compute.inc) 后确认，本项目在 AIR 转 NIR 阶段将 `shared_size` 直接交给 `ir3`，未在 compute kernel 入口生成 `threadgroup` 共享内存清零循环。

- **Compute `threadgroup` 内存清零**：`iDroid` 的 `gpu/patches/metal2vulkan/A-kernel-s-threads-zero-its-threadgroup-memory.patch` 指出，Apple Metal 语义要求 `threadgroup` 内存读出前隐式为零。其做法是在 kernel 入口由工作组全部线程并行清零并加一次 barrier；在 Mali-G925 上，该改动消除了 11 项跨 SIMD 组脏读失败，两个模糊核中位耗时分别由 571 µs 降至 43 µs、106 µs 降至 25 µs，单次动画派发总耗时由 3991 ms 降至 363 ms。本项目排查 `G37`（王者荣耀静态场景损坏、发白发粉）及其他 compute 管线时，应先核查 `threadgroup` 内存清零缺失的影响。
- **`MTLLoadActionDontCare` 首次自读返回 0**：`iDroid` 的 `docs/gpu/in-place-attachment-reads.md` 实测确认，CoreAnimation 的 scratch 附件带 `DontCare` 并在首个 draw 中通过 `[[color(n)]]` 读取，Apple GPU 返回 0，而 Adreno 返回旧 GMEM 或内存内容。可对照核查本项目 `G2` 与 `G38`（横屏多任务卡片四角遮罩）在 `DontCare` 与帧缓冲自读组合下的行为。
- **按 scissor 并集收窄 GMEM 渲染区域**：`gpu/patches/metal2vulkan/Narrow-render-pass-renderArea-from-optional-scissor-.patch` 在所有颜色附件为 Load、无 resolve 等语义严格等价条件下，用 pass 内所有 draw 的 scissor 并集收窄渲染区域（向外对齐至 64×32 瓦片），减少局部更新时的整屏 GMEM 读写。可评估在 `libannibaleair` 与 freedreno 路径下引入同类收窄，对照 `P23` 滚动功耗和 `G27` 资源库帧率。
- **OpenGL ES 边角核查（G48）**：核查 `tools/userland-driver/annibalemetal_renderencoder_spi.inc` 可知，本项目已实现 `setAlphaTestReferenceValue:` 与 `setPrimitiveRestartEnabled:`，也已补齐颜色输出 `yInvert` 和 reflection 的 `MTLDataTypeNone`。对照 `iDroid` 的 `gpu/patches/reims-vgpu/series`，仍可核对 `TRIANGLE_FAN` 展开与 clip/window 深度保留，同时检查独立 `Depth32Float` 与 `Stencil8` 附件合并、MSAA drawable 延迟 resolve 以及 `VFX.framework` 嵌套 argument buffer 绑定记录。
- **8-bit 帧缓冲 Vibrancy 限幅（U5、G42）**：`iDroid` 在 `gpu/README.md` 记录了环境变量 `CA_VIBRANT_CLAMP_LIMIT=1`，用于在 8-bit 帧缓冲截断前限制 vibrancy 混合上限，防止按钮按下高亮把前景与底色同时冲白。可对照排查关闭 EDR 后浅色界面的短时偏白问题。
- **Safari 瓦片对齐与跨队列顺序（G31）**：`iDroid` 的 `docs/gpu/surface-cache-alignment.md` 附带最小复现页面 `gpu/tests/fixtures/surface-cache.html`，可直接用于排查和回归 `G31` Safari 多标签概览及重绘黑块。

### 2.3 像素级 Metal 合成自检探针矩阵

`iDroid` 在 `tests/guest/` 积累了一组覆盖 iOS 原生高频路径的短小 Metal 像素校验程序，包括 `metalfetch.m`（覆盖 `NOSEED`、`READ0+TILES`、`THREE`、`SMALL`、`OVERLAP`、`BLEND` 组合）、`metalrecord.m`（双平面 `420v`、`420f`、`x420`、`xf20` YCbCr 渲染与回读）、`metalroute.m`（4× MSAA 字节顶点与帧缓冲自读）、`metalpvrtc.m`、`metalxr.m` 与 `metalblur.m`。本项目可参考这套场景矩阵扩充宿主与真机 Metal 回归测试，只复用测试场景设计，不引入 GPLv3 代码。

## 3. iOS 原生框架契约与硬件功能

### 3.1 VideoToolbox 编码插件原生加载与 AirPlay／CarPlay 契约（M10、P17、P26）

`iDroid` 的 `guest/airplay/README.md` 与 `guest/carplay/README.md` 记录了一组经实测确认的 VideoToolbox 与接收端契约，可供本项目推进 `M10`（普通应用硬件编码分发、系统相机录像 MOV）、`P17`（AirPlay 屏幕镜像）和 `P26`（无线 CarPlay）时直接对照。

- **原生插件搜索路径**：`/System/Library/VideoEncoders/H264H7.videoencoder` 位于苹果 VideoToolbox 内置搜索列表内，系统镜像本身不带该文件。将硬件编码器按该名称放置即可由 `airplayd`（请求 `ftvc`）、`avconferenced`（请求 HEVC）与普通应用按需加载，无需 `DYLD_INSERT_LIBRARIES` 注入。
- **四项接收端编码契约**：`avconferenced` 要求收到首个 `DependsOnOthers == false` 样本后才开始发包；接收端丢包后通过帧选项 `EncoderFirstMbInRecvSlices` 请求刷新，编码器必须立刻输出关键帧，否则接收端花屏卡顿 15 秒；协商 `NegotiationDetails` 后接收端会剥离最后 slice 的尾字节作标志位，编码器须补 1 个零字节，否则画面黑屏；`ftvc` 编码器需把全范围 `420f` 转为视频范围 `420v`，并在渐进式 AVC 的 SPS VUI 缺时钟时补写标称可变帧率时钟（见 `guest/carplay/avc_timing.h`）。
- **CarPlay 无线握手形态**：`docs/architecture.md` 总结了原厂车机的两类 iAP2 握手，一类是带 IPv4 与端口的 `0x4301`，另一类是仅下发 WPA2/WPA3 凭据的 `0x5701` 或 `0x5703`（关联后经 DHCP 或网关发现对端），以及缺少信道提示会拖慢扫描发现。后续 `P26` 接入实车或桌面接收屏时可直接按此核对。

### 3.2 原生原彩显示（True Tone）与夜览（Night Shift）（P14、P19、G8）

核对 `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferSysctls.inc` 可知，本项目已有 DPU PCC 硬件只读探针 `fb_pcc_probe_read_only`，但 `MiniFramebuffer` 尚未实现 `IOMobileFramebufferSetMatrix`（selector 55）。

`iDroid` 在 `docs/architecture.md` 给出了完整协议链：环境光 HID 服务声明为 `ALSSensorType = 9`（彩色光感），读取小米机型前置色温传感器（`xiaomi.sensor.front_cct_strm` 或 `xiaomi.sensor.front_cct`），4000 K 以下走黑体轨迹、以上走日光轨迹转为 xy 再换算为 XYZ（color space 1）上报 CoreBrightness，随后 CoreBrightness 通过 selector 55 下发色彩矩阵。K90 具备前置色温传感器与高通 DPU 硬件 PCC，打通两端即可在硬件层零 GPU 带宽开销下支持原彩显示与夜览。

### 3.3 相机录像缓冲池与高帧率预设（M10、G28）

`iDroid` 在 `guest/camera/README.md` 与 `tools/fwprep/cache.go` 记录了三处相机录像细节。

- **建会话期动态扩容捕获池**：启动录像触发硬件编码器首次初始化与探测时，将捕获缓冲池由 6 帧临时扩充至 18 帧（30 fps）或 32 帧（60 fps），吸收约 400–500 ms 的同步探测延迟，防止首段丢帧。
- **录像与预览分流丢帧**：在预览 sink（录像分支下游）主动跳过堆积的迟到帧，保证取景低延迟且不丢失录像帧。
- **60 fps 预设属性兼容**：`AVIOKitOutputSettingsAssistantVideoEncoderCapabilities` 假定默认 H.264 编码器支持 `AverageNonDroppableFrameRate`，若编码器拒绝该键，`AVAssetWriterInput` 会直接抛异常。`M10` 接入 Iris H.264 录像时需要处理该属性协商。

### 3.4 帧节拍自适应相位与冷启动大核提速（S7、ENG-16、P22、P23、G29）

- **自适应帧相位（`FramePhase`）**：`kernel/frame_phase.h` 仅 76 行，用 32 帧滑动窗取倒数第 2 慢样本叠加 p90-p10 抖动余量，每 8 帧平滑调整一次 CoreAnimation 的截止提前量 `lead`，单次步进限制在 `period/12` 以内，避免相位跳变引发掉帧。可在 `S7` 硬件 vsync 与 `fb_frameinfo` 验收中作为对照算法评估。
- **有界冷启动大核提速（`launch_boost.h`）**：提交 `c6ad1462` 在用户前台 `.app` 执行 `exec` 进入 `dyld` 时，将主线程短暂放上性能核（上限 1500 ms，到期或挂起自动恢复；`fork` 与 `pthread_create` 期间临时还原，防止子线程继承）。本项目默认 4 中核加 2 个平时停用的大核（`ENG-16`、`cpufreq_park=1`），在保持待机功耗不变的前提下，可参考该策略加速前景应用冷启动。

### 3.5 无 SEP 环境下守护进程卡死与唤醒对照（S11、P23、X3）

`iDroid` 的 `tools/fwprep/launchd.go` 记录了多个在无 SEP 或无 Apple Intelligence 环境下引发阻塞和反复崩溃的守护进程，可对照核查本项目 `S11`、`P23` 熄屏唤醒与 `X3` 启动等待。

| 守护进程 | `iDroid` 记录的异常行为 | 对 K90 的核查点 |
| --- | --- | --- |
| `com.apple.lskdd` | 缺 SEP 时每秒以状态 92 崩溃循环，导致 `mediaplaybackd` 在 HLS 起播时阻塞至 100 秒 XPC watchdog 超时 | 核查 `M12` / Safari 播放超时与后台重启日志 |
| `com.apple.fairplayd.*` | 进程不可用而 `MachServices` 残留时，`locationd` 同步请求永久挂起 | 确认 `mkjobs.py` 未残留失效的 FairPlay Mach 服务端口 |
| `com.apple.fileindexerd` | 反复探测不支持的 EndpointSecurity 与卷 fsctl，开机阶段崩溃超过 20 次 | 核查 `P23` 待机唤醒源与 `X3` 启动 CPU 占用 |
| `com.apple.accessibility.heard` | 依赖服务缺失时持续重连，占用 `launchd` 与 CPU | 核查空闲唤醒与 `launchd` 日志 |

`iDroid` 近期提交 `97674881` 与 `1a7bdada` 补齐了 `memorystatus_control` 与空闲退出（`kIdleExit`）回收策略，后续针对 `ENG-28`（12 GB 机型内存压力）评估 `.appex` 扩展与后台应用保活上限时可作对照。

### 3.6 外设 HID 契约前瞻（S8、P5）

`iDroid` 已梳理外接键盘（8 槽与电源切换）、外接鼠标（8 槽多键与双轴滚轮）、游戏手柄（4 槽含陀螺仪与 `guest/gamepad/Output.m` 反馈插件）及手写笔的 IOHID 服务契约。本项目后续在 `S8` 原生 USB 主机模式或 `P5` 蓝牙 HID 外设扩展时，可直接参考其 IOHID 属性与队列生命周期处理。

## 4. 安装分发与双系统体验

### 4.1 固件制备单二进制化与 Android 端向导 App

本项目当前安装流程要求在电脑端配置 Python 3.10+、`cryptography`、7-Zip 23+、`adb` 与 `fastboot`，再通过 [assemble.py](../../tools/release/assemble.py) 分步提取固件并合成镜像。`iDroid` 的 `tools/fwprep/` 用纯 Go 实现了单一制备工具，内置 HTTP Range 断点续传按需拉取 IPSW 成员、AEA 解密与并行 APFS 处理，同时产出桌面 CLI 和 Android 端 `libfwprep.so`，配合无 Gradle 的轻量 Java App 在手机端约 2 分钟完成准备。

K90 本身保留已 root 的原厂 Android 双系统，具备两条渐进路线。

- **短期**：优化桌面端合成工具的依赖分发，补齐 IPSW 成员按需断点续传与 CRC 校验，减少环境配置步骤。
- **中长期**：在 Android 侧提供轻量配套向导 App，自动完成设备容量检查、原厂 `boot` 与 GPT 备份、本机 `modem`/`bluetooth`/`zap`/`camera` 固件与 Wi-Fi MAC 读取、IPSW 下载解密和 `boot-ios.img` 合成更新。

### 4.2 一键导出脱敏诊断包与 IPA 静态预检

- **一键脱敏诊断包**：`iDroid` 通过应用内「Share logs」菜单一键打包脱敏诊断 ZIP，并要求 bug 报告必须附带日志。本项目正在推进 [AnnibaleControl.app 设计](../plan/2026-12-27-ios-control-app-design.md)，建议在应用内增加同类入口，汇总版本哈希、`annibale-settingsd` 配置、内核 `dmesg`/panic 摘要与关键 `sysctl` 读数，并按[隐私提交约束](../../AGENTS.md#3-隐私信息提交约束)自动剔除序列号、IMEI、Wi-Fi 名称与内网地址。
- **IPA 静态预检**：`iDroid` 的 `scripts/ipa-preflight.py` 在安装前静态检查 ZIP 成员名 NUL 注入、符号链接逃逸、Mach-O arm64 切片与 `LC_ENCRYPTION_INFO(_64)` 加密标志。将该检查逻辑引入本项目安装工具或辅助排障流程，可提前拦截加密包与损坏包，减少 `UX-15` 等无效排障。
- **双系统文件互通**：`iDroid` 的 `guest/share/Folder.m` 通过 `NSFileProviderExtension` 将共享目录原生接入 iOS「文件」App，后续若在 K90 双系统间增加 UFS 共享交换区或只读挂载 Android 媒体目录，可采用相同前端形态。

## 5. 工程化、测试体系与开源协作

这一部分不依赖 `iDroid` 的底层架构，改造成本低，可以直接引入本项目。

- **Mac XNU 基线对照与 `deviations.txt` 双向锁定**：`tests/abi/README.md` 规定测试程序只按 `@ key: value` 记录内核回答、不写死主观断言，同一程序在真实 Mac（XNU）和目标环境运行并由 `scripts/abi-compare.py` 逐行比对；允许存在的差异登记在 `deviations.txt` 并由 CI 双向校验（防未授权回归，也防已修复差异残留过期登记）。本项目在排查 `G48`、`G49`、`G50` 时已多次手工运行 Mac 原生 Metal 对照程序，建议将可写 APFS 写路径（`S1`、`S2`、`S9`、`S18`、`S35`）与 `AnnibaleMetal` 对照测试固化为该范式。
- **抗温控波动的交替性能对比与帧间隔分析**：`scripts/bench-compare.py` 按 `BASE HEAD HEAD BASE` 交替运行 N 轮，要求中位数和最快轮同时退化超过阈值才判回归并生成 Markdown 摘要，可消除 SM8750 温控限频造成的单轮误差（对应 `P22`、`G27`）。`gpu/perf/present.py` 与 `gpu/perf/gaps.py` 对 ≥ 50 ms 与 ≥ 100 ms 长帧、中位数和 P95 间隔的分析方法可并入 [round-stats.py](../../tools/round-stats.py) 或 `tools/k90auto/`。
- **单命令日志自动分诊**：`scripts/triage-log.sh` 将长运行日志汇总为一屏统计表，按进程崩溃（信号与 PC 聚类）、`abort_with_payload` 及异常文本分组，并单独统计外部 `SIGKILL`、GPU 降级、Jetsam 回收和重启原因。在 `tools/k90auto/` 中编写面向 XNU 与 `oem log` 的等价分诊脚本，可缩短多轮测试后的日志人工排查时间。
- **契约文档分级与统一编号注册表**：`docs/layers.md` 将契约严格区分为 `Today`（绑定现行代码）与 `Planned`（未实现规划），并通过 `docs/contracts/numbers.toml` 集中分配协议魔数与通道编号供 CI 校验；`AGENTS.md` 控制在 168 行，通过路由表按需引导阅读专题文档。本项目可借鉴单一注册表机制集中登记 `kern.annibale.*` sysctl、自定义 IOKit selector、notify 通道与 `darwin_nvram` 分区偏移，避免多仓或并行改动产生编号冲突。
- **AI 辅助开源 Issue 分诊、PR 审查与许可扫描**：`.github/prompts/codex-issue-triage.md` 与 `.github/prompts/codex-pr-review.md` 采用只读分析加 workflow 结构化发帖的信任隔离，自动提醒补齐日志与归类重复问题；`scripts/source-terms.py` 可自动扫描源码树提取未标 SPDX 的版权与许可声明生成 `NOTICES`，适合本项目发版前核查 Mesa、ath12k 等第三方组件合规。
- **iOS 27 升级前瞻（ENG-12、ENG-17）**：本项目当前专注 iOS 26.6.2，见 [ENG-12 评估](2026-12-01-rca-eng12-ios27-abi.md)。后续启动 iOS 27 升级时，`iDroid` 已在 `24B156` 上跑通的 `bluetoothd` Skywalk user pipe A2DP、新版 `launchd` 服务集与 PosterBoard／Camera SPI 变更可直接作为对照基线。

## 6. 不建议照搬的部分

以下内容因底层路径不同或与本项目约束冲突，明确不采用。

- **GPU 转译路径与高通闭源 Vulkan 编译器绕过**：`iDroid` 针对高通闭源 Vulkan 编译器与驱动编写的绕过（`adreno-narrow-unsigned-to-float.md`、`adreno-negative-int64-product.md`、`adreno-integer-words.md` 与 FlexRender 双 subpass 绕过）不适用于本项目的 Mesa `ir3` 后端。
- **`dyld_shared_cache` 大规模机器码补丁与用户态方法交换**：`iDroid` 在 `tools/fwprep/cache.go` 中对共享缓存打入多处机器码补丁，并在 `guest/panel/StatusBar.m`、`guest/panel/Motion.m` 中以 ObjC 方法交换适配状态栏与传感器。本项目持有真 XNU 内核与硬件控制权，且 [AGENTS.md](../../AGENTS.md#6-根因定位与原生对齐约定) 严禁表象绕过，只吸收其注释中揭示的苹果框架底层行为，不采用其绕过手段。
- **蜂窝状态栏假覆盖、模拟定位与音频插件替身**：本项目的 5G 真基带（`P13`）、卫星定位（`P14`）与硬件音频／触觉驱动已走原生硬件路径，能力超过 `iDroid` 的桥接替身，无需参考其替代实现。

## 7. 建议落地顺序

按投入产出与当前主线相关性，建议分三档推进，具体排期由用户确认后展开。

1. **近期（紧扣当前未结主线）**：在 `annibalemetal_prewarm.inc` 补充 `current`/`quarantine` 崩溃隔离与编译队列避让；核查 `air_entry.inc` compute `threadgroup` 内存清零及 `DontCare` 附件语义（对应 `G29`、`G37`、`G38`）；对照 `H264H7.videoencoder` 原生路径与四项编码契约推进 `M10`、`P17`、`P26`；补充本仓的日志分诊脚本与交替基准对比脚本。
2. **中期（体验与回归体系完善）**：打通前置色温传感器、selector 55 与硬件 PCC 实现原生原彩显示与夜览；在 `AnnibaleControl.app` 纳入一键导出脱敏诊断包与 IPA 静态预检；将 APFS 写路径与 `AnnibaleMetal` 的 Mac 对照测试固化为类 `tests/abi/` 回归集，并评估冷启动大核提速与 `FramePhase` 自适应相位。
3. **中长期（生态与维护降本）**：优化固件制备工具的分发形态并评估 Android 侧双系统安装／升级向导 App；引入自动 Issue 分诊与第三方许可扫描脚本。

## 8. iDroid v0.13.0 显示与渲染性能（2026-12-28）

建议 K90 优先测量两处开销。半屏视频叠加界面时，处理器仍要合成整幅画面。桌面和应用切换时，驱动可能在创建临时渲染纹理时多清零一次。前者有逐帧记录，后者已核对调用路径，实际触发频率未知。

本轮对照 [v0.13.0](https://github.com/tiann/iDroid/releases/tag/v0.13.0)（`4303b0f1`），比 §1 的 `1a7bdada` 多 54 个提交。本地 `main`（`9f9c4308`）另有 60 个提交，`gpu/patches`、`gpu/host` 和 `app/jni/display.c` 与标签一致。K90 源码基准为顶层 `59eb323`、内核 `2e41e149` 与用户态 `760a3f5`。本节分别注明上游自测和 K90 历史样本。

### 8.1 小米 17 上哪些场景变快了

上游在小米 17（SM8850、Adreno 840、Android 16）上以 3×、120 Hz 测试。各 PR 的基线和温控条件不同，增幅不能相加。

| 上游改动 | 测量范围 | 改动前 → 改动后 |
| --- | --- | --- |
| [#5233](https://github.com/tiann/iDroid/pull/5233) 与 [#5301](https://github.com/tiann/iDroid/pull/5301) 异步释放、共享内存通信和显示表面复用 | 热启动应用并打断动画 | 88.0 → 105.3～109.1 fps。发布说明中的这组数据测到 #5301，早于 AHB 直出 |
| [#5328](https://github.com/tiann/iDroid/pull/5328) AHB 直出 | 10 秒内送显调用累计耗时、重负载滑动 | 1567.3 → 49.7～59.7 ms，单次最大 38.8 → 0.7 ms。重负载滑动 101.8 → 107.3 fps，显示缓冲约 134 → 97 MiB |
| [#5483](https://github.com/tiann/iDroid/pull/5483) 保留 HWC 硬件合成并优化送显绘制 | 开启原彩，GPU 上限 726 MHz，热启动应用并打断动画 | 第一轮 78.4 → 88.7 fps，第二轮 69.4 → 100.2 fps。第二轮超过 25 ms 的帧从 28 降到 7，送显绘制平均 1.393 → 0.657 ms |
| 同一组 #5483 测试 | 桌面滑动 | 113.1 → 113.2 fps，最长帧 49.9 → 33.3 ms |

**AHB 直出。** 旧路径已把 Android 硬件缓冲交给 SurfaceFlinger，但 Vulkan 先经过 `AImageReader` 的 BufferQueue，渲染线程会在送显时等待前一帧的 GPU 栅栏。[新路径](https://github.com/tiann/iDroid/blob/v0.13.0/gpu/host/display_out.hpp#L73-L87)把一组 AHardwareBuffer（AHB）直接用作 Vulkan 输出图像。提交时通过 `SYNC_FD` 把写入完成栅栏交给合成器，复用时将释放栅栏导回 GPU。来宾画面到 AHB 仍有一次显示绘制。

**硬件合成。** 开启原彩或夜览后，旧版为使色彩矩阵生效，给画面加上 1 像素圆角，迫使 SurfaceFlinger 用 GPU 重新合成。新版把矩阵放进已有的送显绘制，Android 端保持中性，最终画面可由 HWC 直接叠加。屏幕静止且 50 ms 没有新帧时，系统才对变化的色彩做相对校正。该优化针对 [Android 最终输出层](https://github.com/tiann/iDroid/blob/v0.13.0/docs/architecture.md#L395-L409)。来宾内部的 [Composer::shown()](https://github.com/tiann/iDroid/blob/v0.13.0/kernel/iokit.cpp#L3126-L3185) 遇到 YCbCr 图层仍先由 CPU 合成一张 RGB 图。

**Mali 取决于驱动。** [#5429](https://github.com/tiann/iDroid/pull/5429) 在一台使用自编 PanVK 的 Mali-G610 手机上测得，桌面滑动启用直出后从约 49 降至 27 fps。代码显示原先由读图线程承担的栅栏等待转到了渲染线程。改回读图路径后测得 49.3～51.2 fps。[发布版默认选择](https://github.com/tiann/iDroid/blob/v0.13.0/gpu/host/display_out.hpp#L193-L204)按 PanVK 驱动区分。该样本未覆盖其他 Mali 驱动，#5483 只在 Adreno 上验过。

### 8.2 K90 直出覆盖范围与双层合成

K90 已默认启用 [IOSurface 直出](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDirect.inc)。[showDirect()](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferPacing.inc) 要求槽 0 单层、完整源图覆盖全屏，接受 BGRA 或 `l10r`。DPU 直接读取映射后的像素页并缩放。

灵动岛与[性能浮层](2026-12-19-framebuffer-performance-overlay.md#21-fb_direct1-下的-dpu-120-dma0-硬件叠加层)可独立叠加。[原彩和夜览](../backlog/graphics.md)默认由 [DPU PCC](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferPCC.inc) 调色。单层稳定翻页已有 [119.5～120.0 fps](2026-12-22-display-clock-and-scroll-power.md#6-零拷贝扫描输出) 的记录。

复算 [W10-2 半屏与 10 位视频](2026-10-28-iomfb-selector-names.md#108-视频遮挡评论头76w10)。在本地 `docs/analysis/local/w10-mix/` 下，按各场景 `geometry.json` 留存的交换号和时间戳匹配 `tl.log` 的 [`tl: rec`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferRecord.inc) 与 `tl: l`，核对锁存计数后按 `direct` 分组。

| 场景 | 留存且锁存 | 直出 | 软件合成 | 只更新界面 |
| --- | ---: | ---: | ---: | ---: |
| 展开评论 `comments` | 471 | 104 | 367 | 120 |
| 半屏滚动 `scroll` | 419 | 0 | 419 | 122 |
| 收起后 `closed` | 744 | 744 | 0 | 0 |
| 10 位视频 `main10` | 153 | 0 | 153 | 24 |

半屏滚动的 122 帧沿用槽 0 的 BGRA 视频，仅更新槽 1 的预乘透明界面，仍记录为 `band 0..2510 all 1`。10 位视频由槽 2 的 `x420` 与槽 1 的界面叠加。[showLayers()](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferYuv.inc) 根据保留后的图层组合重新绘制。驱动的 `fbd.fallbacks` 只在离开直出时累加一次，无法据此计算软件合成帧数。上述记录可确认路径，未测出各层占用的 CPU 时间和实际内存流量。

建议优先在这两种组合上测量合成耗时、访存量和功耗，再判断 DPU 能否同时扫描视频与界面。主画面和灵动岛已使用 `VIG0～3`，性能浮层所在的 `DMA0` 没有缩放器。需核对可用通道、裁剪与缩放、预乘透明度和 YUV 色彩转换。仅更新界面、显式移除视频及切回单层时，逐帧核对遮挡、旧缓冲释放、截图与录屏。双层直出是 K90 的候选方案，尚无真机收益数据。

### 8.3 桌面与应用切换的 GPU 开销

**优先查临时纹理创建时的清零。** [#5478](https://github.com/tiann/iDroid/pull/5478) 对池内 `Memoryless` 附件省去创建时的整面清零，小米 17 桌面滑动 10 秒内的清零指令覆盖量由 27,094 MB 降至 5 MB。K90 [已省去第二附件的逐帧读回和写回](2026-12-22-display-clock-and-scroll-power.md#132-整屏通道的第二附件)。创建时是否清零由另一段代码决定。

[Metal 设备](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_device.inc)先调用 `mesa.texture_create`，[创建参数](../../hackios-xnu-userland/tools/mesa/air/air_metal.h)未传存储模式，随后才在[纹理对象](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_texture.inc)中记录 `_memoryless`。[texture_start_zeroed()](../../hackios-xnu-userland/tools/mesa/air/air_metal_resource_private.h) 会对支持清零的单采样渲染和深度目标逐级清零。Mesa 26.2.5 的 `fd6_clear_texture()` 在满足硬件清零条件时单独分配并提交一个批次。

先统计临时颜色附件的创建次数、清零字节数、额外批次和 GPU 时间。只在首用覆盖或通道内清零有保证时评估省略创建期清零。普通纹理曾读到旧图标阴影，还需保留显式 `Clear` 和 [`DontCare` 附件首次自读清零](../../hackios-xnu-userland/tools/mesa/air/air_metal_clear.inc)，验证分批绘制、非分块绘制与局部覆盖。

**单独评估主附件带宽。** #5483 只对由宿主控制且覆盖全部像素的送显绘制保留 `DontCare`，并查询驱动支持的 AHB 用途，在小米 17 上得到 UBWC 压缩布局。K90 的[主附件](2026-12-22-display-clock-and-scroll-power.md#134-尚未实现)声明 `Load`，历史读回时间约占该通道的 15%。需要证明首次读取前已经覆盖全部像素才能省去读回。评估 UBWC 时须一起核对 GPU 写入、DPU 读取以及截图和软件合成对线性像素的依赖。

**按需核对管线首次使用。** [#5382](https://github.com/tiann/iDroid/pull/5382) 与 [#5402](https://github.com/tiann/iDroid/pull/5402) 在进程内保留已解码的翻译结果并提前加载常用记录。K90 已有[整条管线预热](2026-12-27-wave5-i1-pipeline-prewarm-hardening.md)，新管线仍可能从[磁盘缓存](../../hackios-xnu-userland/tools/mesa/air/air_metal_nircache.inc)重复读取同一着色器并反序列化 NIR。先按缓存键统计重复次数与阻塞时间。若复用解码结果，[链接阶段](../../hackios-xnu-userland/tools/mesa/air/air_metal_render_create.inc)仍需独立副本来改写输入输出位置。

### 8.4 送显等待与共享纹理刷新

复算 [W6C](2026-12-22-display-clock-and-scroll-power.md#185-2026-12-27-活跃基带下的-gpu-执行时间54) 旧载荷 `9519c0dd` / `c52e6a6` 的桌面、资源库、通知中心和控制中心记录。本地数据位于 `docs/analysis/local/w6c-drx/` 的 A、B 两组。本轮有温控，统计仅用于区分耗时来源。

**等待与锁存。** K90 在 [GPU 提交](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleGPUSubmit.inc)时登记写入栅栏。[送显线程](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOMobileFramebuffer.cpp)等画面完成，再由 [flip_target()](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferFlip.inc) 确认上一帧锁存，按 `SwapWait` 语义归还旧缓冲。这里没有 Android 等待前一帧的 EGL 队列，K90 的 `present()` 只在送显队列已满时等空位。

按 [gpu-stalls.py](../../tools/k90auto/gpu-stalls.py) 的配对窗口，通知中心取最后 7 次按下，其余从首次新触摸开始。6,924 次栅栏等待中有 25 次达到 13 ms，8 次涉及当前长批次，15 次涉及前序长批次，2 次由较短批次累积。这 25 次从 GPU 完成到等待返回最长 434 µs。[后续分组实测](../plan/2026-12-27-idroid-absorption-plan.md#46-wave-2732-基带ipa-共存边界收口与-launch_boost-p0-竞态修复)将 1.28 秒周期停顿定位到活跃射频下的总线写保持，需与送显排队分开统计。

同一窗口内，各场景 `raw.log` 按交换号去重后有 6,864 条从 `ready` 到 `done` 都落在窗口内的 `tl: v`。以 `done - shown` 计，671 条达到 1 ms，其中 658 条在这段时间内观测到前一交换的 `CTL_FLUSH` 锁存。这 658 条从前帧锁存观测到本帧 `done` 的中位时间为 20 µs，前后两帧的面板计数均只差 1 拍。该区间包含等上一帧锁存的时间，统计复制开销需另计实际绘制区间。

**共享纹理刷新。** [#5338](https://github.com/tiann/iDroid/pull/5338) 让来宾映射 GPU 共享缓冲，[#5405](https://github.com/tiann/iDroid/pull/5405) 记录 CPU 改写的页，减少无法原位绑定的纹理重复上传。K90 已能[导入 IOSurface 像素页](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleGPUMemory.inc)。[纹理刷新](../../hackios-xnu-userland/tools/mesa/air/air_metal_texture.inc)在无法共享时仍会遍历复制纹理，等待写入完成并计算整段哈希，内容相同则跳过上传。

每个场景只取 `raw.log` 中晚于对应 `pre.log` 最后一条的 `backboardd` [`tl: mt` 汇总](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_timing.inc)，按时间戳去重。99 个区间共 8,419 次提交，`refresh` 累计 113,595 µs，占含刷新在内的 [`encode`](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_commandbuffer_submit.inc) 累计 18,107,501 µs 的 0.63%，刷新单次最高 2,966 µs。汇总区间包含手势以外的活动，未覆盖其他进程。若当前载荷出现刷新尖峰，先分开统计扫描字节、实际上传字节和等待时间，再评估缩小扫描范围。

## 9. K90 离线实现与验收范围（2026-12-28）

本节以 §8 的 K90 源码为基准，改动见[内核 `193d91cc`](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/commit/193d91cce8bbb1292b27706e7419da8512258f88)和[用户态 `31f21d6`](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/commit/31f21d65779b594074e979ad06081838db340167)。已编译 XNU、用户态和 arm64e 图形库，并用宿主回放核对行为。下列性能数字只描述宿主上的操作次数或查询时间。真机结果见 §10。

### 9.1 单层送显与片上渲染

[W6C](2026-12-22-display-clock-and-scroll-power.md#185-2026-12-27-活跃基带下的-gpu-执行时间54) 的 `A/desktop/raw.log` 中，`backboardd` 导入 1206×2622 的 BGRA 纹理，行距 4864 字节，从偏移 0 开始。此前 [0049](../../hackios-xnu-userland/tools/mesa/rebase-26/0049-fd-linear-import-unpadded-sysmem.patch) 对高度未对齐到 4 行的线性纹理统一使用系统内存渲染，以免 GMEM 读写多触及末尾的行。该限制晚于 12 月 22 日的整屏通道测试。

[Metal 导入](../../hackios-xnu-kernel/tools/userland-driver/annibaledrawable.m)现核对实际描述符、IOSurface 逻辑长度和内核分配。仅当整幅单平面 BGRA 或 `l10r` 的逻辑末端恰好是像素末端，且页尾能容纳按 4 行补齐的布局时，才调用 [`rwa_texture_from_padded_surface`](../../hackios-xnu-userland/tools/mesa/air/air_metal_allocation.inc)。Mesa 仍校验实际布局与缓冲大小。行距和用户可见的宽高保持原值。旧库继续使用原导入入口。

[实际 A830 布局函数的宿主回归](../../hackios-xnu-userland/tools/mesa/tests/fd6-a830-fixes.cc)得到以下结果。像素占 12,753,408 字节，对齐到 2624 行后为 12,763,136 字节。真机导入时的逻辑分配长度和通道选择见 §10.3。

| 条件 | 布局或缓冲大小 | 结果 |
| --- | ---: | --- |
| 明确可用页尾的线性表面 | 12,763,136 B | 允许 GMEM，最终渲染模式由驱动选择 |
| 同样大小，无页尾授权或绑定为缓冲别名 | 12,763,136 B | 仅系统内存渲染 |
| 已授权但缓冲不足 | 12,754,944 B | 仅系统内存渲染 |
| 直接将线性缓冲按 UBWC 导入 | 12,763,136 B | 导入失败 |
| 为 UBWC 元数据另留 86,016 B | 12,849,152 B | 宿主接受布局，未验证压缩像素和显示扫描 |

共享 IOSurface 仍采用线性格式。[持久映射](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOSurface.cpp)、[截图](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferSnapshot.inc)和软件合成都按行访问像素。端到端 UBWC 还需要向 CPU 读者提供正确像素，并让显示管线识别元数据与像素地址。Mesa 继续为支持压缩的 GPU 私有资源选择布局。

### 9.2 视频与界面叠加

**双 BGRA 硬件合成。** [双层扫描](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferPlanes.inc)由 `fb_direct=1 fb_planes=1` 启用。`fb_planes` 默认值为 0。槽 0 是跨面板中缝的 BGRA 底图，槽 1 是全屏预乘透明界面。`VIG0/1` 扫描界面，`VIG2/3` 负责底图裁剪与缩放，灵动岛使用空闲的 `DMA1/2`，`DMA0` 仍供性能浮层使用。遇到资源占用、布局不符、GPU 未完成或寄存器校验失败时不提交这组双层直出。

只更新界面时沿用视频扫描地址。只更换视频时，`SwapWait` 继续保护仍在扫描的界面缓冲。切回单层或软件合成时，保留上一帧的映射直到新画面锁存。[宿主回放](../../hackios-xnu-kernel/tools/tests/test-fb-planes.py)覆盖 W10 的两层几何、图层独立更新、硬件资源冲突、寄存器读回和退出。截图、录屏及交回引导程序时按逻辑坐标采样合成，缩放边缘与 DPU 双线性采样的差异待真机核对。

**YUV 与界面一次合成。** [软件路径](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferYuv.inc)在槽 2 为双平面视频、槽 1 为完整 BGRA 界面时，先判断界面透明度。不透明处直接输出界面，其他位置按需转换视频后混合。每个目标像素只写一次。局部界面和其他组合保留原路径。

[96 组逐像素对照](../../hackios-xnu-kernel/tools/tests/test-framebuffer-p010.py)覆盖 `420v`、`420f`、`x420`、`xf20` 及不同色彩矩阵，面板、浮层镜像、录屏和更新序号一致。在 48×30 的带边距混合透明度用例中，视频转换从 1,050 次降到 701 次，合成阶段的面板读取从 720 次降到 0，含清空的像素写入从 3,690 次降到 1,440 次。计数不含截图和录屏。

### 9.3 临时纹理、全屏绘制与着色器复用

- [临时颜色附件](../../hackios-xnu-userland/tools/mesa/air/air_metal_clear.inc)仅对符合条件的单采样、单层、单级 2D `Memoryless` 目标延迟初始化。显式 `Clear` 或首次使用时的通道清零可以完成初始化。无读写的附件继续等待。读回、视图或局部覆盖等需要初值的操作会先独立清零。普通纹理沿用原行为。
- [全屏免读回](../../hackios-xnu-userland/tools/mesa/air/air_metal_coverage.inc)只识别顶点编号生成的固定全屏三角形，要求全视口、全裁剪范围、完整写入且无混合、自读、丢弃或深度测试。对声明 `Load` 的导入主附件，[0040](../../hackios-xnu-userland/tools/mesa/rebase-26/0040-fd-cbufs-undefined.patch) 在程序可用并发出绘制后才取消本批次的读回，且只处理没有先前绘制或清屏的批次。反向输出只在显式清屏时省去拷入。见[真实 Metal 着色器对照](../../hackios-xnu-userland/tools/mesa/tests/test-air-coverage.py)。
- [NIR 复用](../../hackios-xnu-userland/tools/mesa/air/air_metal_nircache.inc)沿用管线预热线程。每个设备最多保留 16 条记录，按序列化输入计总量 256 KiB、单条 64 KiB。命中时核对文件状态，克隆 NIR 并重建反射数据，链接时各自改写。此预算限制输入规模，解码后的常驻内存需另测。

[宿主着色器对照](../../hackios-xnu-userland/tools/mesa/tests/test-air-nircache.py)每种模式、每个阶段各查 1,024 次，磁盘与内存命中的 NIR 反序列化次数分别为 1,024 和 0。一次运行中计算、顶点和片元阶段的平均查询时间分别从 39.25、36.62、38.86 µs 降至 15.97、12.73、13.26 µs。测试还覆盖并发替换、缓存损坏、设备重建和链接结果一致性。原始结果保存在本地 `out/graphics-013/nircache.log`。

### 9.4 后续真机对照方法

- 维持温度、基带和刷新率条件一致。分别采集桌面翻页、应用启动打断、半屏评论与 10 位视频。记录单拍比例、P95/P99 帧间隔、合成 CPU 时间和功耗。基带周期长等待沿用 §8.4 的方法另计。
- 双层实验只改变 `fb_planes`。核对 `planes:` 的 `single`、`paired`、`copied`、`skipped`，`retained_video` 是双层帧子集。另测评论展开与收起、半透明边缘、暂停视频时连续滚动、截图和退出，检查 SMMU 故障计数。
- 对 1206×2622 画面，先从导入日志的 `padded` 标记确认页尾可用，再用 `ANNIBALE_PASS_TIMES` 核对实际采用 GMEM 的通道占比和耗时。对照原路径逐像素检查画面底边，尤其是最后两行，核对有无缺行、错色或残留。
- 按 [JOB_ENV](../../tools/k90auto/README.md) 对 `com.apple.backboardd.plist` 设置 `RWA_MEMORYLESS_TRACE=1`，用 `eager` 对照创建时清零。`defer`、`pass`、`fallback` 和 `eager` 记录逻辑字节数。

### 9.5 离线验证记录

- [宿主测试入口](../../tools/run-host-tests.py)运行 86 个图形和显示相关脚本，全部成功。另用固定版本 Mesa 26.2.5 归档运行 [ir3 与 A830 专项](../../hackios-xnu-userland/tools/mesa/tests/test-ir3-a830-fixes.py)，复现原有 11 个基线问题，补丁后 12 项检查均成功。原始记录见本地 `out/graphics-013/` 的 `host.log`、`ir3-after.log`、`ubwc.log` 和 `yuv.log`。
- [AIR 检查](../../hackios-xnu-userland/tools/air/check.sh)的首轮失败来自[采样器测试](../../hackios-xnu-userland/tools/air/sampcheck.py)。旧断言要求拒绝在深度采样器下绑定颜色纹理，与用户态 `5135c76` 及[原生对照](../../hackios-xnu-userland/docs/air.md)冲突。改用 `Depth32Float` 核对全部 16 个深度输入和每组 16 个 RGBA 输出，41 组深度比较均匹配，41 组颜色绑定均完成绘制及读回。两条路径都校验 `compare_func::none` 的拒绝原因。
- `tools/air/check.sh -q` 最终退出码为 0。456 个模块的读取结果与 `llvm-dis` 一致，321 个可翻译。Mesa 26.x 已移除原离线 `ir3_cmdline`，本轮跳过这 321 个模块的独立 ir3 编译。内建函数统计中有 46 份库无法读取。没有真机计算日志可比对。见本地 `out/graphics-013/check-air-final.log`。
- XNU、用户态及 arm64e 图形库编译成功。两个新增 AIR 入口均已导出，驱动和库通过签名校验。已离线生成默认载荷 `12377-idr013-offline`，核对内核、根盘与载荷的 SHA-256。构建记录见本地 `out/graphics-013/` 下的 `xnu.log`、`userland.log`、`air.log`、`package.log` 及 `docs/progress/evidence/k90auto/kernel-12377-idr013-offline/manifest.json`。

## 10. K90 真机对照（2026-12-28）

**图形性能基准。** 本轮在一台 REDMI K90 上运行 iOS 26.6.2（23G90），使用 120 Hz 面板时钟，关闭基带。A～H 八轮分别改变渲染库、合成路径或预热策略。各组比较的是同一场景下的单项变化，不能把几组降幅相加，或据此推算整机提速和续航。

| 向用户说明的场景 | 对照与适用范围 | 引用数据 |
|---|---|---|
| 日常界面滑动 | A / B 只换 AIR。分场景报告手指移动期间的帧间隔，桌面翻页基本持平 | [桌面、资源库和两个下拉面板](#101-air-与界面帧间隔) |
| 10 位视频与列表 | C / D 对照分步合成与一次写出。报告滚动时的呈现耗时中位数，计时范围含送显等待 | [Main10 半屏滚动](#104-10-位半屏视频) |
| 双 BGRA 图层 | D / E 只改变默认关闭的 `fb_planes`。报告界面锁存速率和单拍占比，底图更新频率单列 | [双层硬件扫描](#105-双-bgra-硬件扫描) |
| 缩放与预热 | H 在同一进程中对照 D、G 的缩放函数。D / F 的缓存清理对照取同一条管线的构建时间。二者都不能推算整个应用的帧率 | [缩放函数](#104-10-位半屏视频) · [管线清理](#107-管线清理与首次构建) |

本节的单拍指相邻两次画面锁存只相隔一次面板刷新，120 Hz 下约为 8.33 ms。按面板拍数计算的帧率为有效间隔数乘以 120 再除以总拍数。按时间戳计算的速率另行标明。后续复测应保持片源、图层布局、录制方式和温控状态一致，并分别记录首次使用和预热后的结果。

[主仓图形改动](https://github.com/iola1999/hackios-redmi-k90-annibale/commit/ddca75bf4d4a04c84bd8c89c834fa9dad6f0de9d)包含 C / D、D / E 对照中的视频合成与硬件扫描功能。F 的后台清理、G 的列坐标计算和 H 的预热回放分别使用单项测试构建。[内核 `d1150aaf`](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/commit/d1150aaf8713325f1edd843ca12243d4b26262b1) 收录这三项改动和 H 之后的预热临时文件修复。单项测试和合并后的验证范围见[复验和交付范围](#109-复验和交付范围)。

### 10.1 AIR 与界面帧间隔

两轮均使用内核 `193d91cc`、同一 Metal 驱动、120 Hz、亮度 1495、`modem=0`、驻留调试通道。A 用改动前 AIR，B 用 `31f21d6`。根盘 778 项中仅 `/lib/libannibaleair.dylib` 不同，SHA-256 前 16 位分别为 `2df0660385b3d436` 和 `0ba7919e907ff3dc`。各轮跑两遍 [ui-fps](../../tools/k90auto/ui-fps.py)，按 [hitch](../../tools/k90auto/hitch.py) 的移动段合并每场景 12 次手势。每格按 A → B 排列。以下本地记录均相对 `out/graphics-013/live/`。

| 场景 | 帧间隔样本 | 帧率（fps） | 单拍占比（%） | P95 / P99（ms） | 最长（ms） | 第二遍帧率（fps） |
|---|---|---|---|---|---|---|
| 桌面 | 562 → 574 | 119.36 → 119.38 | 99.82 → 99.83 | 8.33 / 8.33 → 8.33 / 8.33 | 33.33 → 33.33 | 120.00 → 120.00 |
| 资源库 | 617 → 613 | 113.73 → 113.34 | 95.79 → 94.94 | 8.33 / 16.67 → 16.67 / 16.67 | 58.33 → 58.33 | 114.48 → 112.98 |
| 通知中心 | 486 → 455 | 115.26 → 113.51 | 97.12 → 95.16 | 8.33 / 16.67 → 8.33 / 16.67 | 50.00 → 25.00 | 119.06 → 110.57 |
| 控制中心 | 354 → 361 | 83.46 → 89.14 | 69.77 → 69.81 | 16.67 / 25.00 → 16.67 / 25.00 | 233.33 → 58.33 | 90.71 → 87.75 |

四个场景内结束的 GPU 提交耗时都低于 13 ms。A 控制中心最长一帧间有 15 条管线相关日志，另一次 125 ms 间隔包含第 128 条管线的 89.5 ms 构建。两版第一遍手势间记录的 `backboardd` 管线构建数分别为桌面 17 / 2、控制中心 28 / 35。第二遍这两个场景都未记录新构建。B 开机后等待更久，预热进度与温度不同，通知中心的卡片状态也不同。单次顺序测试无法确认 AIR 改动带来普遍的帧率提升。原始记录见 `{a,b}/ui{1,2}/<场景>/run/s000.log`。

设置首次打开和关闭的首秒帧率分别为 101 → 111 和 100 → 112 fps，随后两次打开和关闭分别为 116 → 114.5 和 109 → 114 fps。连续三次打断的 1.3 秒窗口为 115.9 → 115.4 fps。取操作后首个锁存对应的帧作为窗口起点，仅反映动画帧率。见 `{a,b}/settings-summary.json`。

### 10.2 电池功率与画面

临时暂停充电，以约 500 ms 间隔记录电池电流、电压，按相邻时间点的梯形积分除以窗口长度。静止桌面 22.24 / 21.18 秒为 2.86 → 2.33 W，往返滑动 14.31 / 14.84 秒为 4.89 → 4.46 W。电池全程放电，USB 采样最高 3 mA。去掉首尾和连续重复电流后，静止中位数为 2.00 → 2.02 W，滑动为 4.51 → 4.42 W。两轮电池温度约 37.6 / 38.9 °C，静止时仍每秒锁存约 120 次，`cameracaptured` 各有 295 / 273 次提交记录。短窗口和后台负载限制了功耗归因。见 `{a,b}/power500-{idle,scroll}.battery_power_report.log` 和同名场景的 `-post.log`。

两次桌面初始截图最后两行的最大通道差为 2/255。B 唤醒时曾取到一张 1156×2510 的全黑截图，随后恢复为 1206×2622 的桌面，未纳入比较。录屏中图标进出引起的交替变化经逐帧复核未见整屏闪烁。截图来自调试镜像，实体屏接缝仍需实拍确认。见 `home-tail.json`。

### 10.3 线性表面与临时颜色附件

C 使用 `2e41e149`，D 使用 `193d91cc`。两份内核都从本地同一份 XNU 构建树生成。C、D 复用同一诊断根盘，启用 `gpu_log=1 gpu_tl=1 fb_src_tl=1`，给 `backboardd` 开启通道耗时、临时纹理计数，并给它与 `SpringBoard` 启用 NIR 同键抽样。诊断根盘与 A、B 的日志开销不同。`fb_overlay=0` 是启动参数，C 唤醒后读取 `kern.annibale.fb_overlay` 为 1。

C、D 的三张 1206×2622、行距 4864 的主屏表面，底层分配都是 12,763,136 字节。只有一张的逻辑长度恰好是 12,753,408 字节，另两张为 12,754,944 字节。[子表面](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOSurface.cpp)可在父分配的逻辑范围内引用这多出的 1,536 字节。当前导入条件只接受第一种。C 的 `swipe-before.log` 到 `swipe-end.log` 连续窗口中，整屏绘制 3,033 次，841 次走 GMEM（27.73%），其余 2,192 次走系统内存。计数包含触摸前后的通道，工作量不同。

D 用自制 Metal 3.0 程序依次创建精确长度、向上对齐到 4 KiB、同样对齐但由测试程序独占尾部的三张表面。第三张仅在诊断驱动中按测试进程和表面 ID 授权。每组交替顺序各 24 次，分别核对局部、全屏及末次绘制。CPU 逐像素读取，GPU 另读四角，最后两行、每行填充和尾部哨兵均无错误。下表按这三张表面的顺序列出从发起绘制到等待完成的中位数，含分配和提交开销。

| D 的测试 | 三张表面的中位数（µs） | 观察 |
|---|---|---|
| 单附件，要求优先使用 GMEM | 2,237 / 1,457 / 2,230 | 两张获准表面 GPU 时间中位数均为 1,409 µs，另一张为 623 µs |
| 双附件，延迟清零且关闭通道计时 | 2,841 / 2,707 / 2,742 | 颜色与边界检查成功 |
| 双附件，延迟清零并开启通道计时 | 2,827 / 2,764 / 2,795 | 两张获准表面使用 GMEM，另一张使用系统内存 |
| 双附件，创建时清零并开启通道计时 | 2,926 / 2,869 / 2,924 | 三组各比延迟清零多 152 个命令字 |

单附件只画一个全屏三角形。该负载强制分块会增加耗时。双附件还写入并读取临时 RGBA16Float 颜色附件，前 64 次延迟初始化全部由通道处理，对应逻辑大小 1,619,011,584 字节。逻辑量不能换算成总线流量。见 `d/probe-{gmem,memoryless,dual-trace,dual-eager}.txt` 和对应的 `-after.log`。首版程序的 Metal 4.1 库被设备拒绝，排除该次结果。

E 反向复验先用创建时清零，再改为延迟清零。三组中位数分别从 2,945 / 2,879 / 2,891 降到 2,785 / 2,734 / 2,782 µs。按同一提交的 GPU 开始和结束计时，分别从 1,997 / 1,948 / 1,997 降到 1,923 / 1,878 / 1,923 µs。E 的单附件默认策略将 78 次整屏绘制全部送到系统内存，GPU 通道平均 594 µs。保留驱动选择与现有页尾条件。见 `e/probe-{dual-eager,dual-trace,natural}.txt` 和 `v2-joined.log`。

### 10.4 10 位半屏视频

自制无声 30 fps Main10 视频触发 `layers=0x6`，槽 2 为 1080×1920 的 `x420`，裁剪 `(0,373,1080,1174)` 到 `(0,0,1206,1311)`。槽 1 是全屏 BGRA 界面。C、D 均走软件合成。取首个双层呈现开始后的第 2～8 秒，只统计整个 `tl: src` 区间及锁存都在窗口内的帧。另取约 5 秒录屏核对列表滚动。滚动与未录屏窗口分开比较。

| 内核与场景 | 帧数 | 呈现 P50 / P95（ms） | 实际刷新间隔 |
|---|---:|---:|---|
| C 分步转换、混合，列表静止 | 161 | 29.858 / 33.762 | 87 个四拍，73 个五拍 |
| D 一次写出，列表静止 | 179 | 26.042 / 30.279 | 178 个四拍 |
| C 列表滚动 | 137 | 30.121 / 34.454 | 录制 4.989 秒 |
| D 列表滚动 | 151 | 26.755 / 30.837 | 150 个四拍 |

按相邻锁存时间计算，静止列表的送显速率从 27.03 到 30.12 fps。D 滚动中有 22 帧只更新界面，视频和列表标记仍可见。滚动呈现耗时中位数降低 11.2%。[录屏分析工具](../../tools/k90auto/fb_filmstrip.py)根据交换号和完成时间配对 `tl: rec`、`tl: v` 和 `tl: src`，按图层及送显路径汇总。计时范围包含合成、浮层和送显等待，不含此前等上一帧锁存的时间。见 `c/preflight-main10/plane-main10-end.log`、`d/plane-main10-initial.log` 和 `{c,d}/plane-main10-half/`。

**减少逐像素除法。** G 以 D 为基准，只换 [YUV 合成代码](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferYuv.inc)。目标宽度不超过 65,536 时，使用向上取整的 32.32 步长计算源列。每列累计误差小于 1 / 目标宽度，向下取整与原有除法一致。视频矩形以外且无需浮层镜像的整行直接写界面像素。横向跨度更大的矩形保留原除法。宿主按实际半屏几何交替执行 24 组，混合透明度下原版和优化版的中位数为 5.427 / 4.605 ms。另一次只比较界面行优化和叠加定点计算的结果为 4.983 / 4.744 ms。三个输入各 11,606,240 字节的输出逐字节相同，另核对 24 组裁剪与超宽几何。

G 在相同的第 2～8 秒取得 300 个完整呈现样本，P50 / P95 为 13.348 / 29.318 ms。按锁存时间算每秒 50.14 次界面更新，视频源仍为 30 fps。首帧还在入场动画中，未录屏窗口没有逐帧几何。随后滚动样本的 4 条叠层记录均与 D 的源、目标矩形相同，121 帧均为五拍，P50 / P95 为 34.428 / 35.225 ms。G 电池温度由 41 升至 42 °C，出现 `thermal cap state 1`，滚动前最后一次 CPU 域 0 频率记录为 1,363 MHz，D 为 3,532 MHz。滚动时延增加，缺少相同温度和频率的完整滚动复测。见 `g/plane-main10-initial.log` 和 `g/plane-main10-half/loader.log`。

H 在电池温度降至 40 °C 后，用同一用户进程在普通内存中对比 D、G 的合成函数。按上述半屏几何生成混合透明度输入，交替执行 ABBA 和 BAAB，每组取各实现两次的均值。6 组中 G 均较快，中位数从 33.809 降到 27.942 ms，降低 17.35%。输出的 11,606,240 字节全相同。该对照在同一次开机内完成，未覆盖显示缓冲写入、刷新等待和滚动负载。见 `h/yuv.txt`。

### 10.5 双 BGRA 硬件扫描

D、E 用同一内核、根盘和调试通道，E 仅多 `fb_planes=1`。首个 `AVSampleBufferDisplayLayer` 测试程序的 1,206 帧全是 `0x1`，已由系统合并成单层。改用自制 `CAMetalLayer` 动态底图和独立滚动界面后，两轮均出现 `0x3`。槽 0 的 490×872 BGRA 表面行距 2048，显示在 `(358,81,490,872)`，槽 1 为 1206×2622 全屏 BGRA，交集的 448 个采样点均透明。底图每秒提交约 30 次，下表的帧率按界面锁存的面板拍数计算。

| 场景（D → E） | 已锁存帧 | 单拍间隔 / 全部间隔 | `tl: src` P50（µs） | P95（µs） |
|---|---|---|---:|---:|
| 列表静止，底图播放 | 131 → 241 | 20/130 → 240/240 | 7,687 → 12 | 10,759 → 197 |
| 列表滚动，底图播放 | 356 → 602 | 109/355 → 600/601 | 7,855 → 11 | 11,902 → 203 |
| 列表滚动，底图暂停 | 349 → 603 | 95/348 → 602/602 | 7,853 → 11 | 12,246 → 198 |

滚动时界面由 70.88 升到 119.80 fps，呈现间隔 P95、P99 均从 16.67 降到 8.33 ms。D 的 356 帧全部软件合成，E 的 602 帧全部硬件扫描。仅更新界面且有前帧可比的样本，D 有 206 次、E 有 450 次。底图表面 ID 和像素均未变化。E 暂停后 603 帧沿用底图，602 对相邻画面中底图变化 0 次，列表变化 601 次。见 `{d,e}/plane-split-{metal,half,paused}/`。

E 启动时灵动岛改用 DMA 双混合器，刷新掩码 `0x10210c0`，性能浮层使用 DMA0。两个连续统计窗口分别为 603、602 次双层直出，保留底图 453、451 次，复制和跳过均为 0。切换到单层时，第 22931 次交换清除槽 1、2，保留 `direct=1`。回桌面再取 6 秒，仍有 723 次锁存。见 `e/reuse-idr013-e/run/s005.log`、`e/plane-split-initial.log` 和 `e/plane-split-ca/loader.log`。

D、E 首个双层应用实际绘出了动态清屏色，未画出原设计的三色条。E 在此基础上叠加半透明白条，241 帧的三个采样点与预期最大相差 2/255。另用显式加载 Metal 3.0 库的程序复测三色条，242 帧全部双层直出，每帧取六个 3×3 区域，共 13,068 个像素的 RGB 值全部匹配。见 `e/plane-split-alpha/` 和 `e/plane-rgb-color/`。双层时[录屏和截图](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferPlanes.inc)由内核根据两张表面重建，物理面板的中缝、双线性缩放及混合仍需实拍。当前保留显式启用。

### 10.6 重复启动的相机服务

图形测试期间未打开相机。A、B 的日志分别出现至少 12、11 个 `cameracaptured` 进程越过 152 MB 内存门槛。A 使用加入 NIR 复用之前的 AIR。30 次完整预热回放各有 205 条记录，其中 6,103 条已在内存，回放新建 47 条。D 的 `locked.log` 中有一次新建 0、内存命中 205，最后一次 GPU 等待约 9.38 秒后仍有内存告警。

E 用只读测试程序每 250 ms 采样一次，16 秒内同一进程由活跃转为非活跃，限额从 4,312 MiB 降到 152 MiB，后者带有终止标志。转档前后实际内存占用约 584 MiB，峰值 602.48 MiB，最后一次仍超额约 432 MiB。65 个采样点的进程号相同。该段能确认降档时已超额，缺少退出原因与各类分配明细。不能据此把全部占用归给图形驱动。见 `e/camstat.txt`。

#### 12 月 30 日按进程核对内存

未打开相机，K90 桌面使用双路缩放、`cpufreq_mhz=1800` 和 `gpu_speed=14`。本地记录在 `docs/progress/evidence/k90auto/audit-1230/g56-compare/`。以下三组各自的目录为 `kernel-12377-g56-组名-p1800/`。按同一进程号、同一限额核对内存明细和总额，排除采样期间变化的记录。

| 组名 | 改动 | 结果 |
|---|---|---|
| `control` | 双路发布版内容，进程外只读采样 | 进程 375 在 8.142 秒内消耗 4.447 秒 CPU 时间，随后 2.58 秒只用 8.99 毫秒。`assess/camera/ledger-015.txt` 总占用 611,905,792 B，图形 368,607,232 B，其余 243,298,560 B 已超过限额 |
| `a2` | 加入 GPU 内存与管线观测 | 进程 621 在预热结束后仍有 205 条闲置渲染管线、959 条闲置计算管线。`run/s122.log` 记录 321 次提交均完成，图形占用 369,393,664 B |
| `b2` | 沿用 `a2` 内核，辅助盘只替换两个 Metal 库和 AIR，增加单次释放入口 | 进程 647 释放闲置管线后，实际占用减少 213,286,912 B。图形占用未变，仍有 130 条计算管线被引用。转为非活跃后再次触发 `EXC_RESOURCE` |

`b2` 的 `run/s120.log` 第 19654～19655 行记录一次原生清理和预热完成，共重建 1 条、命中 204 条。确认进程连续两次无提交、无编译、无回调，最后再从外部核对仍处于 4,312 MiB 档，才向该进程发一次通知。通知前已有一部分图形缓冲区从使用中转入保留池，以下只采用释放函数直接包围的两组采样。

`run/s122.log` 第 20033～20067 行记录释放 205 条渲染管线、959 条计算管线和 11 个顶点着色器对象，耗时 289.924 ms。内存分配器报告的在用容量从 657,395,312 B 降到 67,556,448 B，系统计入限额的总额从 621,064,512 B 降到 407,777,600 B。两者计量范围不同。`assess/camera/comparison.json` 第 124、125 次外部采样仍为 407,744,832 B，`run/s123.log` 第 20291 行记录同一进程超过 152 MiB。

释放前后图形账目均由 29 个使用中的缓冲区（142,983,168 B）和 265 个保留项（226,410,496 B）组成。即使后者全部归还，总额仍会高出 152 MiB 约 21 MiB。这是按同一时刻账目计算的差值。Mesa 的普通堆和命令环堆共 22 块，每块 4 MiB，已计入图形内存，待释放的子分配也在其中。下一组需实测归还量、耗时、后续首帧及桌面上服务的连续存活时间。

#### 12 月 30 日归还驱动保留的缓冲区（G56，#103）

C 组在 B2 释放闲置管线的同一次操作中，继续归还初始快照里已闲置且只有驱动持有的缓冲区。前几轮未能在 4.7 秒内完成核对。沿用同一份载荷和六核 1800 MHz 上限，只把采样期间占用变化后的等待从 450 ms 缩到 50 ms。进程 687 的第 130 份样本仍在变化，第 131、132 份内部快照一致。第 133 份外读距原生清理 3.458 秒，仍在亮屏和 4,312 MiB 活跃档，随后向该进程发出一次释放通知。

| 采样点 | 进程总占用（B） | 其中图形占用（B） |
|---|---:|---:|
| 释放前 | 620,786,048 | 368,934,912 |
| 释放 205 条渲染管线、959 条计算管线和 11 个顶点着色器对象后 | 406,204,800 | 368,934,912 |
| 归还 264 个缓冲区后 | 180,253,056 | 142,983,168 |
| 降到 152 MiB 限额后连续两次外读 | 180,236,672 | 142,983,168 |

整次释放耗时 320.530 ms，其中驱动分 17 批归还 225,951,744 B，用时 24.919 ms，单批持锁最长 1.600 ms。图形账目减少的字节数与归还量相同。前后 321 次提交均已完成，保留池清空，仍在用的 29 个缓冲区没有变化。降档后进程仍超出 20,853,120 B，日志出现同一进程的 `EXC_RESOURCE`，第 136 份采样已换成进程 716。仅回收管线和保留池无法维持服务存活。

本地原始记录在 `docs/progress/evidence/k90auto/perf-1230/g56-compare/kernel-12377-g56-c-relay1/`。`run/s129.log` 第 16884～16910、18383 行记录释放与超限，`assess/camera/measurements.jsonl` 和 `triggered.json` 记录外读与通知。复算见 `perf-1230/host/c687.json`。末次外读后手机自然熄屏，结束截图未通过亮屏检查，两个临时采样程序均已移除。

首个长驻进程结束后，取亮屏期间接续的 7 个相机进程。C 组进程 454 至 589 的首末采样跨 130.514 秒，各进程 CPU 时间增量合计 32.992 秒，占单核 25.28%。D 组前 7 个同类进程跨 139.246 秒，共 31.010 秒，占单核 22.27%。这些进程只做外部读数，CPU 时间按各自首末采样计算，未计入采样前后开销。原始统计见各轮 `assess/camera/measurements.jsonl`。[熄屏对照](2026-12-23-soc-sleep-standby.md#1016-预热重复写入与静置功率p23g562026-12-30)另按提交者核对 GPU 工作。

#### 12 月 30 日检查 Mesa 的完整空块

D 组沿用 C 内核。第一次在最终外读时屏幕熄灭，第二次在进程优先级从 140 降至 10 时占用变化 16 KiB，两次均未发出释放通知。第三次把五次内部采样及一次最终外读放在同一条脚本中。每个阶段核对进程身份、亮屏、活跃限额和时间窗，最近两份内部采样各有十行且读数一致。进程 577 的最终外读距原生清理 3.234 秒。通知只发了一次。

进程 577 的 321 次提交已全部完成。释放管线和 265 个保留缓冲区后，进程占用 180,482,496 B，图形占用 142,983,168 B。随后调用 Mesa 现有的清理函数，只归还已完成的子分配。两个堆的清理及检查共用 414 µs。

| 堆 | 底层块数 | 已清理的子分配 | 子分配字节数 | 清理后使用量（B） | 完整空块 |
|---|---:|---:|---:|---:|---:|
| 普通堆 | 20 | 402 | 43,967,552 | 1,222,208 | 18 |
| 命令环堆 | 2 | 60 | 215,296 | 585,728 | 0 |

普通堆第 1～18 块各有 4 MiB，只有堆自身持有引用，虚拟地址范围全空，所有栅栏已完成。清理释放了子分配，底层块仍归堆持有，图形占用没有下降。此时总占用 180,466,112 B，距 152 MiB 限额差 21,082,560 B，至少需实际归还 6 块。两次降档后外读均为 180,269,504 B，下一次观测已换成进程 620。

原始记录见本地 `docs/progress/evidence/k90auto/perf-1230/g56-compare/kernel-12377-g56-d-relay3/` 下的 `run/cmd-207.log`、`run/cmd-211.log` 及 `assess/camera/group-raw/groups.json`。逐块核对见 `perf-1230/host/d577-slots.json`。两轮归还保留池的最大持锁时间分别为 1.600 和 1.292 ms，均有独立清理结果。

#### Mesa 子分配失败时未归还地址

检查空块时发现另一条会影响分配的路径。[原有的分配顺序](../../hackios-xnu-userland/tools/mesa/rebase-26/0050-fd-heap-rollback.patch)先划虚拟地址，再创建描述符和底层 BO。如果描述符、BO 创建或映射失败，区间仍记为已分配。在 1 GiB 堆上分别连续注入 8 次故障，发布配置下每组少 33,552,384 B 可用虚拟地址，下一次分配跳过第 0 块。调试版在给创建失败的 BO 设置名称时还会解引用空指针。

修正后先分配描述符，BO 创建或映射失败时持堆锁退回地址。调试版和发布配置的 3 组重放均无地址损失，后续映射复用第 0 块。[宿主回归](../../hackios-xnu-userland/tools/mesa/tests/test-fd-bo-cache-reuse.py)覆盖这 3 个分支。该测试衡量虚拟地址分配，未测得这些故障在相机启动中的发生率，图形物理占用仍按各次真机账目计算。

#### 归还普通堆的完整空块后，另一批缓冲区仍在 Mesa

E 组沿用 D 组内核。在原有释放步骤之前，先从普通堆中选出虚拟地址范围全空、没有待退子分配、只有堆自身持有且所有栅栏都已完成的底层块。逐块核对句柄和映射，直接关闭，随后重新统计驱动保留池。进程 638 的 18 个空块中，第 1～8 块共 32 MiB 进入保留池，用时 5.814 ms。这一步只转移所有权，进程的图形占用仍为 368,607,232 B。

| 采样点 | 有句柄的缓冲区（项／B） | 驱动保留池（项／B） |
|---|---:|---:|
| 归还空块前 | 173／288,325,632 | 119／80,281,600 |
| 归还空块后 | 165／254,771,200 | 127／113,836,032 |
| 归还闲置管线和保留池后 | 165／254,771,200 | 0／0 |

三步均返回成功。首次降到 152 MiB 时外读总占用 292,237,504 B，含这次在内的 17 次同进程外读的图形占用保持 254,771,200 B。第 141 份采样已换成进程 726，距通知 31.77 秒。日志有进程 638 超限的 `EXC_RESOURCE`。收尾时屏幕自然熄灭，亮屏检查失败，三个临时工具均已移除。

C 和 D 组释放管线时，Mesa 的普通缓冲池都只剩 1 项 65,536 B。E 组还有 145 项，其中 144 项合计 143,310,848 B 已超过 3 秒的保留窗口。Mesa 在下一次放回缓冲区时检查过期项，分配失败也可触发清理。进程安静下来后，过期项可能一直占用句柄。驱动的 [`gemNew`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleGPUMemory.inc) 会对小分配向上取整，也可能复用更大的缓冲区，实际归还量需按图形账目复测。

本地记录见 `docs/progress/evidence/k90auto/perf-1230/g56-compare/kernel-12377-g56-e-relay1/` 下的 `run/cmd-256.log` 第 21116～21155 行、`run/cmd-290.log` 第 23083 行和 `assess/camera/measurements.jsonl` 第 124～141 次采样。复算见 `perf-1230/host/e638-kept.json` 和 `e638.json`。

#### 保留最近使用的缓冲区，归还已过期的缓冲区

F 组在 E 组归还空块后、重新统计驱动保留池前，追加一次过期检查。只取普通缓冲池中超过 3 秒保留期、引用为零、未导出且栅栏已完成的项，先核对映射与句柄。每批最多 8 项，按每批前后的图形账目核对实际大小。仍使用同一内核、同一次预热和单次通知。进程 628 在原生清理后 4.333 秒进入本次操作。

| 阶段 | 有句柄的缓冲区（项／B） | 驱动保留池（项／B） | 总占用（B） |
|---|---:|---:|---:|
| 操作前，末次外读 | 173／288,260,096 | 121／81,133,568 | 620,097,920 |
| 归还 8 个空块和 144 项过期缓冲区后 | 21／109,428,736 | 273／259,964,928 | 620,064,960 |
| 释放闲置管线后 | 21／109,428,736 | 273／259,964,928 | 406,761,664 |
| 归还保留池后 | 21／109,428,736 | 0／0 | 146,796,736 |

空块和过期项移交共用 16.406 ms，其中 19 批过期检查和归还用时 10.489 ms。过期项的 Mesa 容量为 143,310,848 B，驱动实际转入保留池 145,276,928 B，差 1,966,080 B。普通池还剩 1 项 65,536 B。随后释放 205 条渲染管线、959 条计算管线和 11 个顶点对象，保留池分 18 批归还，耗时 14.579 ms，单批持锁最长 1.300 ms。释放管线和保留池合计用时 261.946 ms。前后 321 次 GPU 提交均已完成，仍在用的 130 条计算管线没有变化。

第 120 次采样首次降至 152 MiB，总占用 146,567,360 B。通知后 24 次外读中有 19 次在该档，另 5 次为 4,312 MiB。屏幕随后自然熄灭。距首次降档 104.105 秒时，进程号和启动时刻均未变，限额 152 MiB，总占用 145,289,408 B，图形占用 109,428,736 B。按 24 MHz 的用户态和内核态计数合计，这段时间共用 59.83 ms CPU。期间亮屏和供电条件与 C、D 不完全相同。这次只验证了单次通知后的存活时间。

本地数据在 `docs/progress/evidence/k90auto/perf-1230/g56-compare/kernel-12377-g56-f-relay1/`。见 `run/cmd-249.log` 第 18661、19966～20007 行、`assess/camera/measurements.jsonl` 第 118～142 次采样、`assess/reuse/before-limit/reading.txt` 和 `assess/reuse/check-io.txt`。复算见 `perf-1230/host/f628-kept.json` 和 `f628-heap.json`。

#### 同一进程重开后摄预览

F 组首次降档后 339.549 秒，仍是进程 628，启动时刻计数未变，总占用 145,273,024 B。系统相机只开一次 OVX8000 后摄预览，从流启动到第一帧原始数据为 587 ms。流停止时累计 159 帧、87 次交付。日志在第 676.156 秒记录一次 `PrimaryScaler` 无可用缓冲区。[取缓冲区的函数](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc)首次失败记录一行，之后每 300 次才再记录，无法据此确定失败总数。此次没有采集预览画面或拍照，首帧时刻来自流日志。

回到桌面后，进程 628 收到另一次 `_purgeDevice`。F 组只允许一次手动触发，本次只取只读快照。334 次提交全部完成，仍有 130 条在用计算管线，另有 14 条渲染和 140 条计算管线闲置。驱动有 21 个带句柄的缓冲区（109,428,736 B）和 10 个已过期的保留项（3,620,864 B）。快照期间总占用增加 16,384 B，图形占用保持 113,049,600 B。

流停止后至末次读取共 288.313 秒。63 次外读的限额都是 4,312 MiB。末次总占用 164,770,560 B，高于非活跃限额 5,387,008 B。复用后能否再次降到 152 MiB 并保持存活仍需验证。同轮 `assess/reuse/` 内的 `preview/memory-before.txt`、`preview/background-03.log`、`tail-limit/passive.log`、`tail-limit-run.log` 和 `summary.json` 记录了上述操作。

#### 由原生设备清理回调触发

G 组只替换 F 组的两份 Metal 库，首次收到 `_purgeDevice` 后，用串行队列安排两次活动和占用核对。两次都满足预热完成、无新提交、未降档、仍亮屏和占用稳定等条件，才调用 F 组原有操作。全程未发送外部通知。该组和 F 组都使用临时诊断接口，日常盘未启用这项回收。

第一轮共 9 个进程进入回调，首次检查距原生清理 3.966～4.337 秒。前 8 个进程仍未观察到完整预热结束，均返回 `-52`，随后越过内存限额。进程 403 在 3.966 和 4.155 秒处的两次检查均通过。移交空块与过期缓冲区用了 9.383 ms，清理管线和保留池又用了 235.377 ms。

检查时两次总占用均为 615,723,392 B。随后第一次分项快照内总占用由 615,674,048 增至 615,723,200 B，复算报告了 49,152 B 变化。因此只用驱动前后的独立读数核对这一阶段。图形占用由 369,393,664 降到 109,428,736 B，与 273 个保留项的总量相符。清理后总占用 146,157,760 B。

进程 403 在 152 MiB 档的 6 次外读跨 138.256 秒，末两次为自然熄屏，总占用末值 145,453,248 B，期间累计 CPU 时间 81.68 ms。原始记录在同批 `g56-compare/kernel-12377-g56-g-relay1/` 下的 `run/s093.log` 第 14118～14230 行、`assess/camera/age-brackets.json` 和 `assess/camera/measurements.jsonl`。复算见 `perf-1230/host/g403-kept.json`、`g403-heap.json`。

#### 预热回放在首次检查前进行到哪一步

H 组沿用 G 的触发条件和历史内核，只为已有的预热线程增加分段计时。共取得 9 个进程的 68 个阶段记录。首次检查返回 `-52` 的 8 个进程里，4 个尚未列完目录，1 个刚发布开始状态，2 个在处理条目，1 个已进入清理。其中 5 次首次检查距回调已超过 4.3 秒，它们都先因预热未结束被拒绝。放宽时间限制无法让这 5 次通过预热检查。

有 7 个进程完成目录列举，中位耗时 6.482 秒。预热线程逐项读取目录、查询文件属性，再按秒级修改时间和键排序。4 个进程完成了全部 205 项的处理。每完成 16 项更新一次进度，这 12 次进度写入在循环内耗时占比的中位数为 56.0%。下表为墙钟时间，包含后台线程等待和调度。

| 进程 | 回放循环（ms） | 等待前台及检查停止（ms） | 读取条目（ms） | 循环内写进度（ms） | 末尾目录清理（ms） |
|---|---:|---:|---:|---:|---:|
| 391 | 5,150.824 | 328.978 | 2,308.019 | 2,505.696 | 9.266 |
| 397 | 4,927.092 | 176.603 | 1,888.325 | 2,857.307 | 未记录结束 |
| 401 | 3,519.718 | 333.274 | 1,066.854 | 2,113.583 | 1,691.520 |
| 406 | 3,126.909 | 243.747 | 1,188.493 | 1,690.686 | 33.438 |

进程 391 的 205 条管线全部命中，仍用了 12.728 秒，预热结束晚于首次检查约 1.34 秒。进程 406 的预热用时 8.623 秒，结束早于检查 1.289 秒。此次普通缓冲池只剩 1 个近期条目，驱动已持有 265 个保留项，另归还 8 个空块后，实际清空 273 项。两次检查的总占用一致。其后第一次分项快照内总占用增加 49,152 B，第二轮堆检查时减少 16,384 B，图形账目两次都保持不变。5 次降档外读跨 123.557 秒，进程未变，CPU 时间增加 32.94 ms，末次熄屏占用 146,223,232 B。

原始记录见同批 `g56-compare/kernel-12377-g56-h-relay1/` 下的 `run/s083.log`、`run/s099.log` 和 `assess/camera/` 中的 `first-gate.csv`、`warm-stage.csv` 与 `measurements.jsonl`。这个历史内核沿用旧的 UFS 介质报告，当前实现已提供[固态介质声明](2026-12-30-early-boot-io-latency.md#9-介质类型与进程类别的对照)。

#### 固态介质声明、文件替换与预热线程的等待

I 组只把现有 UFS 代码中的 `DKIOCISSOLIDSTATE` 分支加回 H。系统卷与数据卷的 `spec_open` 日志均由 0 变为 1，两个内存盘仍为 0，`throttle_mask` 均为 0。J 组只在 I 上增加[回收已删除文件的修正](2026-11-16-apfs-write-path.md#88-已销毁旧文件的回收与提交)。三轮使用相同的辅助盘，均保留完整回放、每 16 项更新进度和原来的后台优先级。

| 约 400 秒主观察段 | H | I | J |
|---|---:|---:|---:|
| 观察到的进程 / 越线进程 | 9 / 8 | 4 / 3 | 19 / 18 |
| 首进程到首次检查仍没列完目录，已过时间（s） | 29.44 | 92.02 | 77.54 |
| 完成目录列举的进程数 / 耗时中位（ms） | 7 / 6,482 | 3 / 5,257 | 17 / 49 |
| 完成回放循环的进程数 / 耗时中位（ms） | 4 / 4,223 | 2 / 4,142 | 15 / 1,837 |
| 循环内定期写入进度的耗时中位（ms） | 2,310 | 1,794 | 81 |
| 完成预热的进程数 / 总耗时中位（ms） | 3 / 11,047 | 1 / 8,507 | 14 / 1,972 |

首进程的下限从恢复检查结束算到首次自动检查，包含调度等待。各项中位数只计有起止记录的进程。H、I 组分别在第 9、4 个进程完成自动清理后保持存活。J 组则在开机活动减弱后反复启动，多次读相同的目录和文件。各组的开机时刻分布与启动次数不同，上表无法单独估计任一代码修改节省的时间。

K 组只为 J 组的预热线程增加 XNU `throttle_lowpri_io` 计时。共匹配 163 组阶段、限速与周期记录，623 次调用实际进入等待，631 次休眠，均观测到第 2 档和 15 ms 周期。XNU 12377.121.6 的 `bsd/miscfs/specfs/spec_vnops.c` 在限速窗口内按层级选队头唤醒。单次等待可跨多个周期。

进程 352 在 8,993.158 ms 内列出 205 项。其中 43 次限速等待，限速函数内共用 7,082.386 ms，按线程计时拆成阻塞 7,077.665 ms、可运行后等待 CPU 4.097 ms、执行 0.624 ms。14 段完整目录列举的 19,641.850 ms 中，有 15,743.343 ms（80.2%）在限速函数中阻塞。13 段完整回放循环中对应比例为 45.5%。首进程在首次检查时仍未列完目录，已过约 76.59 秒，未计入完整区间。

两次在自动观察结束后，按逐项、批量、批量、逐项的顺序只读比较预热目录。I、J 各有 205 个文件，按键和秒级修改时间排序的结果逐项相同。I 用时依次为 12.747、10.381、2.913、3.709 ms，J 为 1.586、6.973、0.815、1.042 ms。两次均处于自然熄屏，首次批量读取的耗时变化较大，仍需在预热线程实际受限时对照。

记录见本批 `g56-compare/hij-observation.json` 和 `kernel-12377-g56-{i,j,k}-relay1/`。介质类型见各轮 `run/s003.log`，预热与等待见 `assess/camera/` 中的 `first-gate.csv`、`warm-stage.csv`、K 轮 `io-deltas.csv` 和 `io-summary.json`。两次目录对比见 I、J 的 `assess/bulk/result.json`。

#### 保留池接近容量上限时的剩余占用

J 组有 4 个进程完成回收，随后都越过 152 MiB 限额。在回收过程中，临时测试代码先用各连接的保留总量估算余量。合计接近 256 MiB 时，测试代码停止移交空块和过期项。驱动的 [`keep`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleGPUMemory.inc) 对每个连接单独计量，达到上限会先淘汰旧项。

| 进程 | 初始驱动保留量（B） | 移交的完整空块 / 过期缓冲区 | Mesa 中仍过期的容量（B） | 最后一次分项总占用（B） | 超额（B） |
|---|---:|---:|---:|---:|---:|
| 376 | 246,267,904 | 5 / 0 | 0 | 160,625,024 | 1,241,472 |
| 398 | 90,193,920 | 8 / 174 | 12,582,912 | 161,476,864 | 2,093,312 |
| 412 | 244,891,648 | 5 / 0 | 0 | 160,608,576 | 1,225,024 |
| 450 | 19,267,584 | 8 / 268 | 23,068,672 | 170,897,536 | 11,513,984 |

K 组 15 个进程中有 14 个越线。进程 409 在第 24 批核账时返回 `-40`，未继续清理。此时累计请求容量已计本批，驱动的累计值只到上一批，不能直接相减。进程 454 归还 5 块，末次分项占用 159,379,776 B，仅低于限额 3,776 B。降档后 3 次外读跨 40.869 秒，末次 158,806,336 B。两轮各有独立的 `assess/camera/pool-capacity.json` 和 `release-report.json`。

从 C 到 I 共核对 14 个进程的 55 份完整分项报告。每个进程的首份报告内总占用都增加 49,152 B，后续 41 份报告内不变，55 份的图形账目均未变。变化与首次采样同时出现，尚未定位具体分配点。该统计只含主观察段，见 I 轮 `assess/camera/first-snapshots.json`。

#### 同一初始占用下的回收与预热计时

L2 去掉诊断代码按合计容量提前停止移交的判断。每个连接仍由驱动执行 256 MiB、512 槽的限制。K、L2、M2、N1 都有进程在同一状态开始回收，活动缓冲区 29 项、142,983,168 B，驱动保留 293 项、246,267,904 B，Mesa 内 18 个空块，过期项为 0。

K 的 3 个同状态进程都只移交 5 块，图形占用下降 267,239,424 B。L2、M2、N1 各有 1 个进程移交 8 块。驱动腾出 38 项、11,862,016 B，随后释放 263 项、267,960,320 B，图形占用共下降 279,822,336 B，多释放 12 MiB。3 轮清理结束时图形占用均为 109,428,736 B。各组比对见 `perf-1230/g56-compare/matched-releases.json`。

| 组别 | 唯一改动 | 首个进程列举耗时（秒） | 首次清理成功的进程序号 | 降至 152 MiB 后的观察时长（秒） | 末次总占用（B） | 进程 CPU 时间增量（毫秒） |
|---|---|---:|---:|---:|---:|---:|
| L2 | 由驱动逐连接淘汰 | ≥74.231，仍在列举 | 4 | 249.124 | 146,878,720 | 49.97 |
| M2 | 批量读取目录属性 | 4.717 | 5 | 235.035 | 145,862,848 | 96.71 |
| N1 | 首次检查延迟从 3950 调至 3900 毫秒 | 4.447 | 3 | 264.682 | 146,780,288 | 53.75 |

每组独立开机一次。表末三列取相同 PID、限额降档后的 7 次外部读数，均从亮屏跨到熄屏。M2、N1 合计 8 个进程都通过 `getattrlistbulk` 列出 205 条记录。两次首进程列举各进入限速等待 2 次，其余 6 个进程各 1 次。读取记录和回放仍会等待 I/O。常规驱动沿用原来的排序和预热范围，批量读取失败时重新打开目录逐项取属性。

M2 的 5 次首次回调中有 3 次晚于 4300 毫秒，N1 的 3 次都在该界限以内。两组都没有因时间窗检查返回 `-61`。早期进程先因预热未完成返回 `-52`，这几次启动的数据不足以判断提前 50 毫秒的效果。原始阶段计时和外读统计见同目录的 `l2-m2-n1.csv`、`timing-gates.json`、`low-idle-mn.json`。自动清理仍限于诊断盘。

#### 自动清理对功率和重启次数的影响

两组使用相同内核、根盘作业清单和自动检查条件。对照 O 组通过两次检查后只记录时点，N 组执行清理。两组均保留原生相机服务、预热、内存限额和保护检查。按 O、N、N、O 顺序各独立开机，六核、1800 MHz 上限、GPU 14 档，亮度 862。以首次日志为基准，第 200 秒开始采亮屏，第 400 秒开始采熄屏。另一次 O 组在验收桌面时超时，未暂停输入或采电流，未纳入比较。

| 轮次 | 亮屏平均功率（W） | 亮屏越线 | 熄屏平均功率（W） | 熄屏越线 | 亮屏 UFS 写入（MB） |
|---|---:|---:|---:|---:|---:|
| O3 | 1.783 | 5 | 0.710 | 0 | 183.73 |
| N1 | 1.542 | 0 | 0.743 | 0 | 145.05 |
| N2 | 1.528 | 0 | 0.760 | 0 | 138.52 |
| O2 | 1.762 | 4 | 1.078 | 5 | 193.92 |

亮屏每窗 155 个电池点，采样时间约 81.5 秒。按实际时间间隔对放电电流与电压乘积做梯形积分。两对亮屏分别低 240.54、233.92 mW，按开机等权平均从 1.772 降至 1.535 W，下降 13.39%。两组平均显示帧数为 826、825.5，平均 APFS 提交为 471.5、353.5。把每窗按时间等分为四段，每次去掉同一段重新计算，平均差仍为低 152～308 mW。独立开机次数仍是 4。

熄屏每窗 164 个电池点。O3 的进程 435 进入熄屏后没有重启或新增磁盘读写，N1 比 O3 高 33.21 mW。O2 在熄屏期间发生 5 次越线，N2 比 O2 低 318.28 mW。熄屏结果依赖基线的重启状态。四轮均连接 USB 且暂停输入，整片未进入睡眠，尚不能外推拔线续航。N2 和 O2 的容量读数在窗口首尾相同，只有电流和电压积分可用于估算这两轮电量。

N1 的进程 383 和 N2 的进程 386 在亮屏采样开始前分别约 43.72 和 34.00 秒完成清理。两次的首末快照、压力日志和任务启动标记均与原进程留存相符。但此前两轮各有 4 个进程越线，功率窗口未计入开机阶段等待和回收本身的成本。

N2 的进程 381 在移交第 7 块后返回 `-40`。此时活动和归属均为 22 项、113,623,040 B，另有 1 项 4,194,304 B 在 [`fLeft`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleGPUMemory.inc)。驱动会在 GPU 完成情况未确认时推迟解除映射，再由 `reap` 核对相关栅栏。诊断代码拒绝继续清理。该快照未记栅栏来源，尚不能确定是哪次提交造成推迟。正式实现仍需处理预热和原生清理并发、未完成提交及再次使用后的回收。

本地原始记录见 `docs/progress/evidence/k90auto/perf-1230/g56-compare/` 的 `kernel-12377-g56-rx-{o-power3,n-power1,n-power2,o-power2}/assess/`，各窗保留 `battery_power_report.txt` 和 `power-events.json`。核账中止见 N2 的 `run/s066.log`。模板、积分和分段复核见 `windows-rx.json`、`power-verified-through-o2.json` 和 `power-abba-segments.json`。

#### 12 月 30 日常规盘的后摄预览

常规盘使用批量读取目录、APFS 旧文件回收与 GLINK 修正，保留完整预热，不带上面的诊断回收。六核、1800 MHz 上限、亮度 862。亮屏与熄屏暂停输入的两次采样中，分别记录 157、164 个电池读数，跨 81.508 和 81.500 秒，平均功率为 1.762 和 0.976 W。每段各有 5 次相机服务越线。恢复供电后在桌面往返翻页，两段帧数分别增加 194、205，图像核对成功。

同一次开机两次打开后摄预览，过程只记录状态与计数。第一次发出打开命令后，日志随即记录进程 543 越过 152 MiB 限额。首次活动检查已换成进程 549，未取得首帧即退回桌面。第二次在进程 674 自然启动并完成 205 条预热后打开。OVX8000 开流后 561 ms 首次交付，3.449 秒内共记录 46 帧、34 次交付。停流后 24 秒复查仍为同一进程。该观测期未覆盖下一次降档。

第二次预览有一次 PrimaryScaler 缓冲区不足的日志。[预览输出](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc)在首次取不到缓冲区时记录，之后每 300 次拒绝才再次记录。日志条数无法确定实际未交付帧数。两次打开时服务所处阶段不同，仍需解决降档与打开重叠的问题。

本地目录为 `docs/progress/evidence/k90auto/perf-1230/daily/` 下 `wakeup-perf1230-bulk.json` 指向的目录。见 `assess/acceptance.json`、`assess/camera/after-10s.log` 第 12732～12741 行和 `assess/camera-fresh/{result.json,after-24s.log}`。两次供电恢复的计时见[电池与充电](2026-12-27-wave3-charging-chls-and-probes.md)。

### 10.7 管线清理与首次构建

[构建计时](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_device.inc)从查找管线之前开始，到记录预热输入之后结束。原实现每成功记录 64 个不同的键，就在返回前调用一次[目录清理](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm_policy.h)。D 的 `SpringBoard` 第 64 次构建耗时 13,247,029 µs，清理占 13,187,706 µs。2,876 次 `lstat` 用去 10,559,396 µs，1,531 次条目读取用去 2,357,333 µs。清理前后均为 12,119,556 字节，没有删除文件。E 同一时段由 `iconservicesagent` 执行一次 13,913,401 µs 的清理，说明长等待也会出现在其他进程。

F 相对 D 仅替换 Metal 驱动。第 64 条仍是同一对顶点与片元函数，构建耗时 63,159 µs，其中提交清理任务 2 µs。这是单次构建调用的耗时，其他线程在此期间仍可送帧。实际扫描使用系统后台队列，同一进程合并重复请求，跨进程沿用非阻塞文件锁。若没有超过 7 天的着色器文件且总量不超过 128 MiB，完成文件属性统计后即可返回。有需要时才加载条目、核对引用并按原先的三阶段策略清理。遍历不完整时放弃这次删除。

F 的 `SpringBoard` 后台任务记录了 24.73 秒墙钟时间，`readdir`、`lstat` 和读取次数均为 0。按返回值和文件锁分支，该次与其他清理任务争用。该时间含调度等待，不能据此推算遍历耗时。见 `d/early3.log`、`e/initial.log`、`f/initial.log` 和 `f/overlay-zero-after.log`。

D、F 各一次控制中心开合仅有 27、21 个移动间隔。帧率为 58.9 → 42.7 fps，最长间隔由 116.67 增至 216.67 ms。各自最长间隔内，`backboardd` 都记录了 4 次新管线构建，合计 91.97 / 173.27 ms，均未触发目录清理。这些数据只支持清理移出调用线程的结论，首次切换仍有长帧。见 `{d,f}/cc1/cc/run/s000.log`。

H 在 F 基础上，先校验预热条目的元数据和隔离名单，再查同一设备是否已有该键。内存命中时省去字节码读取和重建。只对需要回放的条目加载全部内容，校验文件摘要和重新计算的管线键，编译前再查一次内存，防止读取期间前台已完成构建。已命中的条目若磁盘文件损坏，待实际需要加载时才能发现。

H 的 `SpringBoard` 第 64 条同一管线构建用时 33,771 µs，入队 2 µs。同样位置未优化时，G 的构建与清理分别为 5,003,698 / 4,912,283 µs。H 控制中心短样本为 60.9 fps，最长 100 ms，仍有两次至少 50 ms 的间隔。见 `g/early1.log`、`h/initial.log` 和 `h/cc1.json`。

H 的 `backboardd` 完成了两次后台扫描，墙钟耗时分别为 103.64 和 1.51 秒，均查询 2,988 次文件属性、读取 0 次条目内容，清理前后均为 12,701,671 字节。第一次文件属性查询累计 63.50 秒。后台任务包含等待调度的时间。移出前台后仍有目录访问开销。H 的 `cameracaptured` 跳过全部 205 条记录的字节码读取，`SpringBoard` 跳过 108 条、尝试加载 13 条，`backboardd` 跳过 129 条、尝试加载 73 条。见 `h/late{07,09,10}.log`。

**预热提前停止。** H 的 `SpringBoard`、`backboardd` 和 `WidgetRenderer_Default` 都在写入崩溃标记前创建临时文件时返回 `EEXIST`（17）。[原子写入](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm_store.h)原来用进程号和进程内序号拼接临时文件名。上一次中断的写入若留下同名文件，后续复用该进程号和序号时就会冲突。宿主预先放置相同文件，原实现写入失败。改用 `mkostemp` 在同一目录独占创建后，写入成功且旧文件不变。保留同步、改名及失败停止机制。见 `stale-before.log`、`stale-after.log`。该修正在最后一轮之后完成，未在真机复验。

#### 12 月 30 日预热记录重复写入

新进程前台先建好管线时，`rw_harvest_record` 会记录输入。旧版即使上次启动已写入相同记录，也要创建临时文件、写入后改名并覆盖旧文件。C 组进程 687 在预热回放前记录了至少 128 条管线，回放的 205 条随后全部在内存命中。进程内去重无法消除下个进程启动时的写入。

[预热存储](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm_store.h)沿用原有键、格式和清理规则。写入前先校验旧条目为单链接普通文件、权限和长度符合预期，再分块比较完整内容。内容相同时按清理策略使用的秒级时间更新最后使用时间，同一秒内省去重复更新。无法确认一致或更新时间失败时仍走原子替换。字节码文件的存在检查和预热回放时的摘要校验均保留。[回归测试](../../hackios-xnu-kernel/tools/tests/test-metal-prewarm-store.py)覆盖同内容复用、同长度损坏时重建及旧读者在替换期间仍可读原文件。

K90 独立临时目录回放使用本机系统着色器和从相机记录恢复的 204 次渲染输入。管线键与 1,096 字节的形状描述按序号构造，未执行图像算法。首次填充目录后，三种实现交替运行，各 7 组。下表取每组的中位数。磁盘列是进程在函数执行前后的读写计数差，系统稍后异步提交的元数据可能不计入该列。

| 实现 | 墙钟（ms） | CPU（ms） | 文件改名次数 | 进程磁盘读 / 写（B） |
|---|---:|---:|---:|---:|
| 原版 | 2,338.307 | 968.636 | 204 | 85,377,024 / 34,816,000 |
| 只复用逐字节相同的记录 | 65.526 | 53.915 | 0 | 753,664 / 0 |
| 再省去同一秒内的重复时间戳更新 | 27.134 | 27.137 | 0 | 0 / 0 |

四场景手势结束后，亮度 862，满电、USB 接入，两轮均保持桌面静置 120 秒且中间不发主机请求。本轮只换两个 Metal 二进制，AIR、内核和启动参数一致。[上一组绘制计时](2026-12-22-display-clock-and-scroll-power.md#195-绘制结束时的重复统计g572026-12-30)中的第二轮为此处对照。

| 整机计数 | 对照 125.225 s | 修改后 125.031 s | 按秒折算的变化 |
|---|---:|---:|---:|
| APFS 事务提交 | 1,502 | 299 | −80.06% |
| APFS 提交累计耗时（ms） | 6,761 | 1,393 | −79.36% |
| UFS 读（B） | 1,031,258,112 | 304,558,080 | −70.42% |
| UFS 写（B） | 327,856,128 | 79,859,712 | −75.60% |
| UFS 中断 | 137,367 | 34,677 | −74.72% |
| 显示帧计数增量 | 1,260 | 1,345 | +6.91% |

两轮都未记录 APFS 提交失败。`kern.apfs_wstats` 中的 `full/barrier fsync` 由 `apfs_wflush` 计数，普通 `fsync` 在仍有脏数据时也会调用该函数。两轮日志环只连续覆盖末尾约 67 和 63 秒，都有相机服务越线重启。文件写入减少后，控制中心两轮移动段均约 57.3 fps，最长帧均为 225 ms。这组数据只量化文件访问和中断，功率需用电量计单独测量。

本地记录在 `docs/progress/evidence/k90auto/perf-1230/cc/`。独立回放见 `reuse-perf1230-detail-1800/assess/prewarm-ab/stdout.txt`，桌面静置见 `reuse-perf1230-noidle-1800`、`reuse-perf1230-harvest-1800` 下的 `assess/idle-apfs/`，按秒比较见 `noidle-harvest-io.json`。

#### 预热记录的读取时点

只取前述 O3、N1、N2、O2 启动和亮屏期间保存的快照。23 个有完整预热汇总的进程共处理 4,715 条，4,635 条命中内存。首次清理检查返回 `-52` 且随后记录完整汇总的 4 个进程，每个都命中全部 205 条。预热用时 8.096～8.222 秒，其中读取条目用时中位数为 3.861 秒。该时间包含线程调度与 I/O 限速等待。上述 4 个进程均已越过非活跃限额，缺少完整汇总的进程未纳入命中率统计。

临时 P 组在检查停止和前台忙碌状态后，先用目录名中的管线键查询同一设备的驻留记录。有隔离条目或隔离库时仍逐项检查。未命中的记录继续读取元数据、验证载荷和重算管线键。已有驻留结果时不读取对应文件，当前回放也无法发现这部分文件的内容损坏。该项差异仅在诊断盘验证。

宿主用 205 个条目和实际的管线查询、条目读取代码，进度发布只记调用次数。9 次全命中的循环耗时中位数为 2,445 和 28 µs，打开条目从 205 次降至 0 次。只有 123 条驻留时，P 组仍打开并加载其余 82 条。另一设备持有全部管线时，P 组仍加载 205 条。单项隔离、整库隔离和中途停止均符合原行为。耗时不含管线编译、进度落盘和目录清理。汇总和原始日志位置见同批 `resident-cost.json`、`resident-host/`。

#### 驻留命中与进度写入（2026-12-30）

第 19 批按 P1、N、P2 启动。第 20 批沿用 P2，再启动 Q1、Q2、P3。N 逐项读取，P 增加上面的目录名查询。Q 沿用 P，每处理 16 个需要继续检查的条目再发布一次运行进度，目录名命中不计入这 16 个。最终进度仍包含全部条目。三组都用诊断库和相同的内核，六核 1,800 MHz、GPU 14 档、亮度 862，保持常规供电。每轮只观察桌面和后台进程。

下表的越线次数覆盖本轮各次启动的相机服务。其余各列取成功完成清理的那次，清理时间从首份日志算起。六轮到第 305 秒末检仍为表中进程，清理后图形记账均为 109,428,736 B。进度耗时只统计预热循环内的发布。

| 轮次 | 越线次数 | 进程号 | 清理完成（s） | 读条目（ms） | 写进度（ms） | 清理后 footprint（B） |
|---|---:|---:|---:|---:|---:|---:|
| P1 | 2 | 370 | 125.49～126.00 | 0 | 4,352.593 | 148,336,960 |
| N | 4 | 385 | 159.99～160.47 | 1,460.144 | 1,271.834 | 147,402,944 |
| P2 | 2 | 368 | 125.43～125.85 | 0.038 | 2,547.897 | 149,107,008 |
| Q1 | 1 | 352 | 106.21～106.67 | 0.028 | 0 | 146,190,592 |
| Q2 | 0 | 114 | 94.61～95.06 | 12,379.717 | 0 | 146,829,632 |
| P3 | 1 | 351 | 108.92～109.39 | 0 | 4,117.907 | 146,370,688 |

P2 与 Q1 都有 204 条命中、1 条回放。取第 64 项处理完到第 205 项处理完之间的 141 次目录名命中，两轮都没有再读条目。耗时分别为 2,069,098 和 720 µs，其中进度发布 1,658,085 和 0 µs，前台忙碌等等待 410,694 和 477 µs，扣除两者后余下 319 和 243 µs。Q2 和 P3 同段用时分别为 32,470 和 3,180,855 µs。阻塞时间会与这些分项重叠。

Q1 首个进程已完成预热，首次清理检查返回 `-53` 后越线。这个返回值同时覆盖内存记账读取不全和限额与预期不符，无法据此确定已降档。Q2 首个进程完成清理，预热共用 75.622 秒，含 3 条回放。P3 仍写进度，也只发生一次越线。循环耗时缩短可以复现，首次进程能否存活还受其他条件影响。P、Q 都未用于日常根盘。

#### 后台写入与采样完整性

P1、N、P2 在第 230～270 秒之间，`amsengagementd` 逻辑写入依次为 39,269,774、39,208,310、39,814,718 B。同期整机 UFS 写入 116,219,904、120,938,496、120,315,904 B，APFS 分别提交 272、286、283 次，其中 `fsync` 分类为 231、243、234 次。Q2 到第 180 秒时该进程已累计逻辑写入 40,863,020 B，接下来 110 秒没有新增，整机 UFS 仍写入 51,142,656 B。相机服务在这些时间窗内均未更换进程。逻辑写入与设备写入分属不同计数，无法按两者之差推算单个进程的物理写入量。

Q1 在第 230 秒读到 4,684 次已完成提交和 4,685 次分类计数。APFS 在调用 `apfs_wtx_commit` 前增加分类计数，成功提交后才增加 `apfs_wtx_stats` 返回的总量。取样时可能还有一次提交未完成。该轮缺第 240～290 秒的逐次读数，P3 缺第 260～290 秒的读数。两轮保留原中止记录和独立末检。

复查 72 份命令日志，Q1、Q2、P3 各有一份在复制环形日志时先出现结束行、再出现开始行。P3 第 250 秒的调用方只收到 49 行。主机工具改成下载完再替换文件，遇到同一序号乱序时继续读取后续快照。离线回放分别取回 363、363、354 行，与独立快照逐字一致，三条命令均只发送一次。其余 69 份输出及返回码不变。上表与累计读数只使用实际留下的记录。

本地原始文件在 `docs/progress/evidence/k90auto/perf-1230/g56-compare/`。按轮汇总见 `index-device-19.json`、`progress-device-20.json`，逐进程和逐次写入的独立复算见 `lead-index-progress.json`。

#### 并发构建的登记与崩溃标记（2026-12-30）

[管线缓存](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_pipecache.inc)按设备和键记录在建管线。原来后台分配登记节点失败时仍返回成功。随后前台可以登记同一个键，后台退出时按键查找，恰好会摘除前台的新记录。另一个重复构建的时机在查缓存与登记之间，已有线程可以在此时完成构建。

现在由本次调用保管登记节点，按地址释放，正常退出和异常退出都执行清理。取得构建资格后再次查缓存。前台遇到正在构建的同键管线时仍可自行编译，后台遇到已有构建时等待其完成。宿主注入同键重入、不同设备、交错完成、前台异常、预热停止、标记写失败和构建拒绝，核对登记与引用。七次各 50,000 笔登记和释放，中位数由 1,161 降到 602 µs，额外堆分配从 50,000 次降到 0 次。仅计登记成本。

[隔离名单](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm_policy.h)的三种摘要列表在扩容失败时会丢项。旧版恢复包含 17 项的崩溃标记时，首次分配或扩容失败均只保存了 16 项，随后清除了原标记。修正后中止本次读取，保留标记，下一次恢复完整的 17 项。宿主使用实际函数注入失败，真机未主动制造内存耗尽。

两份 arm64e Metal 库的 41 个输入只改了上述所有权与失败处理涉及的 4 份，导出各 239 个，签名与动态依赖通过检查。宿主记录见本地 `perf-1230/review-materials/agent-prewarm/log/` 下的 `claims-01.log`、`mem-old.log`、`mem-guard.log`、`arm-02.log`。

#### 全局清理的并发边界

宿主两个线程复现了一次误删。全局清理枚举旧的孤立字节码后，前台保存了引用它的新条目并更新修改时间。清理仍按旧清单删除了这份字节码，新条目随后无法加载。直接批量读取属性还会遇到另一种缺项，XNU 的 `readdirattr` 在单项名称解析失败时可能跳过这一项。逐个读取回放目录属性的失败处理允许本次少回放一个键，全局删除则要求拿到完整引用清单。

在 2,988 个文件的宿主目录上，批量读取配合独立遍历核对名称和 inode，可以将无需删除时的逐文件查询改成 32 次批量调用。存在删除需求时，原版与各个局部方案都能复现并发误删。覆盖扫描全程的文件锁会让前台等待后台 I/O。此次保留现有全局清理，写入与实际删除之间的同步方式仍待确定。反例见同目录 `variants-v1.log`、`variants-v2.log`。

### 10.8 静态刷新与全屏覆盖

F 同一次开机，在桌面将性能浮层由 1 临时改成 0，再恢复并读回 1。各 6 秒内分别锁存 722 / 709 次，GPU 提交完成 808 / 1,065 次。后一个窗口有相机服务活动。关闭浮层后仍持续刷新，需按提交进程和图层内容变化区分来源。USB 仍在供电，该组只比较提交和锁存。见 `f/overlay-{default,zero}-after.log`。

C 至 H 的 `backboardd` 覆盖统计各自至少记录 950,272、1,261,568、753,664、131,072、606,208、327,680 次导入目标绘制，固定全屏三角形匹配数均为 0。原判据在这些场景没有免去读回。NIR 同键抽样先走内存的 12 次中，后续磁盘路径均更快。先走磁盘的 5 次中，后续内存路径有 4 次更快。内存命中仍会校验文件状态，且不同顺序采到的键不同。当前数据无法确认 NIR 复用改善了真机首次编译延迟。

#### 等待 GPU 锁时归还的缓冲区

同一连接的两个线程可同时进入 IOKit 外部方法，随后才获取 GPU 锁。[申请缓冲区](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleGPUMemory.inc)先记录请求时间。另一个线程抢先完成关闭并把缓冲区归还池中时，归还时间可能晚于请求。原代码用请求时间减去归还时间，无符号差会超过 60 秒。现改为先算过期时间界限，仅淘汰早于该时刻的条目。每次最多处理 16 项，保留池容量和栅栏检查不变。

[生命周期测试](../../hackios-xnu-kernel/tools/tests/test-annibale-gpu-lifetime.py)在取得锁前插入同一连接的关闭操作。4 KiB 和 16 KiB 页、两种复用模式与 64 KiB、1 MiB、4 MiB 三种缓冲区共 12 组。原版各多解除一次映射并分配一个新缓冲区。修正后均复用原地址和内存。两种页大小各 47 个场景均成功，另检出 27 组变异。

改动前另查 `turns1800`、`turns2400`、`energy2400a` 和 `energy2400b` 前 56.07～58.36 秒的 21 条缓冲区汇总。共报告 3,460 次新建、819 次复用和 0 次过期，未能从这组数据估计实机收益。见 `docs/progress/evidence/k90auto/perf-1230/turns/` 下的 `gpu-expiration.log`、`gpu-lifecycle.log`、`early-expiration.json`。

### 10.9 复验和交付范围

- 本地 `measurement-sources.tar.gz` 保存本轮测试源码及分析脚本。从工作区根目录恢复其相对路径后，以 `.venv/bin/python3 -B scratch/idr-live/ab.py a b` 复算界面与功耗，以 `sh scratch/idr-live/planes/replay.sh g` 复算 G 的半屏记录。C、D 替换末尾轮次字母。D、E 的双层录制使用 `sh scratch/idr-live/planes/replay.sh e split`。各程序仅读取对应的本地日志。
- [宿主回归](../../tools/run-host-tests.py)复测 27 项，全部成功，含低水位免读内容、并发清理、退出、崩溃隔离、临时文件冲突、128 / 96 MiB 高低水位、定点列坐标、透明行、图层切换和录屏时间配对。见 `host-verified.log`。提交前将回归扩至 Metal 与 IOSurface，共 50 项成功，0 项跳过，见 `host-commit.log`。完整启动时的 CPU 温度峰值曾超过 90 °C，G 发生电池温控限频。所有轮次均关闭基带，活跃射频的周期等待沿用 §8.4 的独立记录。
- G 使用隔离的 XNU 构建目录。先按本地构建树对齐 `IOService.cpp` 的空行、`iokit/conf/files` 的顺序及两份锁诊断源码，再校验改动前的内核逐字节等于 D。之后只替换 `MiniFramebufferYuv.inc`。见 `isolate-match.log`、`isolate-yuv.log` 和 `g-yuv.patch`。
- 最终去掉测试程序和诊断插桩，重新编译并验签 arm64e 驱动，与 B 的根盘逐项比较，778 项中仅两个 Metal 驱动文件不同。离线合成的 `12377-idr-yuv-checked` 调试载荷，内核、根盘与载荷的 SHA-256 前 16 位依次为 `8a0682c4906bd0ea`、`cf49d7854e388d23`、`bbf3e52ca5615c49`。见 `shipping2-delta.log` 和 `checked-payload.log`。合并后的载荷未上机，硬件双层合成仍需显式启用。
