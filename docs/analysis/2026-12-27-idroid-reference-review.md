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

C、D 两组临时诊断包随后完成离线构建。C 在 B2 的同一显式事务内归还首次快照时已经闲置且无额外引用的 GEM；D 沿用 C 内核，只在 C 通过后测量两个 Mesa 堆的完整空闲 4 MiB 块。两组内核、根盘摘要、宿主回放与检查入口见 `out/audit-1230/camera/g56-contract/{kept,heap}/README.md`（本地忽略目录）。

12 月 30 日 09:12～09:33 在 K90 上尝试 C 三轮。C1 与 C3 为完整轮次，C2 在预热阶段中断，只作未完成记录。C1 采集 167 组外读／内读对、8 个 PID 进入门控，C3 采集 143 组、2 个 PID 进入门控。两轮均未发送 `notify com.annibale.g56.trim.<PID>`，日志无 `g56 trim begin_us=` 或 `g56 kept begin_us=` 行，C 终态与 D 前置均未取得，D 未运行。

门控要求预热完成、同一 PID 在最近一次 purge 后 4.7 秒内取得连续两份一致的内部快照并完成最终外读。宿主每份外读／内读约耗时 0.9～1.1 秒，而预热完成记录在 purge 后约 2.1 秒才可见；C3 的 PID 614 与 645 进入尝试后都未能同时满足稳定采样与 4.7 秒窗口。C1 的 8 个 PID 也全部门控失败。两轮完整轮次无 panic、GPU 拒绝、提交中止或整屏闪烁，峰温分别为 48.8／48.0 °C 与 50.0／51.2 °C；临时探针已移除并留桌面。C/D 没有实测收益数字，G56 仍未解决。后续若继续，需要先缩短外读／内读取样或重新评估 4.7 秒窗口与探针开销，不扩大同类重试。

### 10.7 管线清理与首次构建

[构建计时](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_device.inc)从查找管线之前开始，到记录预热输入之后结束。原实现每成功记录 64 个不同的键，就在返回前调用一次[目录清理](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm_policy.h)。D 的 `SpringBoard` 第 64 次构建耗时 13,247,029 µs，清理占 13,187,706 µs。2,876 次 `lstat` 用去 10,559,396 µs，1,531 次条目读取用去 2,357,333 µs。清理前后均为 12,119,556 字节，没有删除文件。E 同一时段由 `iconservicesagent` 执行一次 13,913,401 µs 的清理，说明长等待也会出现在其他进程。

F 相对 D 仅替换 Metal 驱动。第 64 条仍是同一对顶点与片元函数，构建耗时 63,159 µs，其中提交清理任务 2 µs。这是单次构建调用的耗时，其他线程在此期间仍可送帧。实际扫描使用系统后台队列，同一进程合并重复请求，跨进程沿用非阻塞文件锁。若没有超过 7 天的着色器文件且总量不超过 128 MiB，完成文件属性统计后即可返回。有需要时才加载条目、核对引用并按原先的三阶段策略清理。遍历不完整时放弃这次删除。

F 的 `SpringBoard` 后台任务记录了 24.73 秒墙钟时间，`readdir`、`lstat` 和读取次数均为 0。按返回值和文件锁分支，该次与其他清理任务争用。该时间含调度等待，不能据此推算遍历耗时。见 `d/early3.log`、`e/initial.log`、`f/initial.log` 和 `f/overlay-zero-after.log`。

D、F 各一次控制中心开合仅有 27、21 个移动间隔。帧率为 58.9 → 42.7 fps，最长间隔由 116.67 增至 216.67 ms。各自最长间隔内，`backboardd` 都记录了 4 次新管线构建，合计 91.97 / 173.27 ms，均未触发目录清理。这些数据只支持清理移出调用线程的结论，首次切换仍有长帧。见 `{d,f}/cc1/cc/run/s000.log`。

H 在 F 基础上，先校验预热条目的元数据和隔离名单，再查同一设备是否已有该键。内存命中时省去字节码读取和重建。只对需要回放的条目加载全部内容，校验文件摘要和重新计算的管线键，编译前再查一次内存，防止读取期间前台已完成构建。已命中的条目若磁盘文件损坏，待实际需要加载时才能发现。

H 的 `SpringBoard` 第 64 条同一管线构建用时 33,771 µs，入队 2 µs。同样位置未优化时，G 的构建与清理分别为 5,003,698 / 4,912,283 µs。H 控制中心短样本为 60.9 fps，最长 100 ms，仍有两次至少 50 ms 的间隔。见 `g/early1.log`、`h/initial.log` 和 `h/cc1.json`。

H 的 `backboardd` 完成了两次后台扫描，墙钟耗时分别为 103.64 和 1.51 秒，均查询 2,988 次文件属性、读取 0 次条目内容，清理前后均为 12,701,671 字节。第一次文件属性查询累计 63.50 秒。后台任务包含等待调度的时间。移出前台后仍有目录访问开销。H 的 `cameracaptured` 跳过全部 205 条记录的字节码读取，`SpringBoard` 跳过 108 条、尝试加载 13 条，`backboardd` 跳过 129 条、尝试加载 73 条。见 `h/late{07,09,10}.log`。

**预热提前停止。** H 的 `SpringBoard`、`backboardd` 和 `WidgetRenderer_Default` 都在写入崩溃标记前创建临时文件时返回 `EEXIST`（17）。[原子写入](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm_store.h)原来用进程号和进程内序号拼接临时文件名。上一次中断的写入若留下同名文件，后续复用该进程号和序号时就会冲突。宿主预先放置相同文件，原实现写入失败。改用 `mkostemp` 在同一目录独占创建后，写入成功且旧文件不变。保留同步、改名及失败停止机制。见 `stale-before.log`、`stale-after.log`。该修正在最后一轮之后完成，未在真机复验。

### 10.8 静态刷新与全屏覆盖

F 同一次开机，在桌面将性能浮层由 1 临时改成 0，再恢复并读回 1。各 6 秒内分别锁存 722 / 709 次，GPU 提交完成 808 / 1,065 次。后一个窗口有相机服务活动。关闭浮层后仍持续刷新，需按提交进程和图层内容变化区分来源。USB 仍在供电，该组只比较提交和锁存。见 `f/overlay-{default,zero}-after.log`。

C 至 H 的 `backboardd` 覆盖统计各自至少记录 950,272、1,261,568、753,664、131,072、606,208、327,680 次导入目标绘制，固定全屏三角形匹配数均为 0。原判据在这些场景没有免去读回。NIR 同键抽样先走内存的 12 次中，后续磁盘路径均更快。先走磁盘的 5 次中，后续内存路径有 4 次更快。内存命中仍会校验文件状态，且不同顺序采到的键不同。当前数据无法确认 NIR 复用改善了真机首次编译延迟。

### 10.9 复验和交付范围

- 本地 `measurement-sources.tar.gz` 保存本轮测试源码及分析脚本。从工作区根目录恢复其相对路径后，以 `.venv/bin/python3 -B scratch/idr-live/ab.py a b` 复算界面与功耗，以 `sh scratch/idr-live/planes/replay.sh g` 复算 G 的半屏记录。C、D 替换末尾轮次字母。D、E 的双层录制使用 `sh scratch/idr-live/planes/replay.sh e split`。各程序仅读取对应的本地日志。
- [宿主回归](../../tools/run-host-tests.py)复测 27 项，全部成功，含低水位免读内容、并发清理、退出、崩溃隔离、临时文件冲突、128 / 96 MiB 高低水位、定点列坐标、透明行、图层切换和录屏时间配对。见 `host-verified.log`。提交前将回归扩至 Metal 与 IOSurface，共 50 项成功，0 项跳过，见 `host-commit.log`。完整启动时的 CPU 温度峰值曾超过 90 °C，G 发生电池温控限频。所有轮次均关闭基带，活跃射频的周期等待沿用 §8.4 的独立记录。
- G 使用隔离的 XNU 构建目录。先按本地构建树对齐 `IOService.cpp` 的空行、`iokit/conf/files` 的顺序及两份锁诊断源码，再校验改动前的内核逐字节等于 D。之后只替换 `MiniFramebufferYuv.inc`。见 `isolate-match.log`、`isolate-yuv.log` 和 `g-yuv.patch`。
- 最终去掉测试程序和诊断插桩，重新编译并验签 arm64e 驱动，与 B 的根盘逐项比较，778 项中仅两个 Metal 驱动文件不同。离线合成的 `12377-idr-yuv-checked` 调试载荷，内核、根盘与载荷的 SHA-256 前 16 位依次为 `8a0682c4906bd0ea`、`cf49d7854e388d23`、`bbf3e52ca5615c49`。见 `shipping2-delta.log` 和 `checked-payload.log`。合并后的载荷未上机，硬件双层合成仍需显式启用。
