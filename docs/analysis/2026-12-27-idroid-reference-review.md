# iDroid 参考对照与对 K90 的借鉴建议（2026-12-27）

本文对照 [tiann/iDroid](https://github.com/tiann/iDroid) 的整体架构与图形补丁，同时梳理其 iOS 用户态适配、固件制备工具和测试工程体系，结合 REDMI K90（SM8750，iOS 26.6.2 / 23G90）的当前源码与[体验与性能问题清单](../backlog/experience-and-performance.md)，列出可借鉴项、对应的问题编号以及明确不采用的部分。

核对方式为静态阅读双方源码、提交说明与工程文档，未运行 `iDroid` 脚本，也没有改动 K90 代码。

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

- **一键脱敏诊断包**：`iDroid` 通过应用内「Share logs」菜单一键打包脱敏诊断 ZIP，并要求 bug 报告必须附带日志。本项目正在推进 [AnnibaleControl.app 设计](../plan/2026-12-27-ios-control-app-design.md)，建议在应用内增加同类入口，汇总版本哈希、`annibale-settingsd` 配置、内核 `dmesg`/panic 摘要与关键 `sysctl` 读数，并按[隐私提交约束](../../AGENTS.md#3-隐私信息提交约束必须遵守)自动剔除序列号、IMEI、Wi-Fi 名称与内网地址。
- **IPA 静态预检**：`iDroid` 的 `scripts/ipa-preflight.py` 在安装前静态检查 ZIP 成员名 NUL 注入、符号链接逃逸、Mach-O arm64 切片与 `LC_ENCRYPTION_INFO(_64)` 加密标志。将该检查逻辑引入本项目安装工具或辅助排障流程，可提前拦截加密包与损坏包，减少 `UX-15` 等无效排障。
- **双系统文件互通与官网自动化**：`iDroid` 的 `guest/share/Folder.m` 通过 `NSFileProviderExtension` 将共享目录原生接入 iOS「文件」App，后续若在 K90 双系统间增加 UFS 共享交换区或只读挂载 Android 媒体目录，可采用相同前端形态。其 `site/` 与 `scripts/build-site.py` 从 GitHub Releases 自动生成双语主页与更新说明的做法也可供后续参考。

## 5. 工程化、测试体系与开源协作

这一部分不依赖 `iDroid` 的底层架构，改造成本低，可以直接引入本项目。

- **Mac XNU 基线对照与 `deviations.txt` 双向锁定**：`tests/abi/README.md` 规定测试程序只按 `@ key: value` 记录内核回答、不写死主观断言，同一程序在真实 Mac（XNU）和目标环境运行并由 `scripts/abi-compare.py` 逐行比对；允许存在的差异登记在 `deviations.txt` 并由 CI 双向校验（防未授权回归，也防已修复差异残留过期登记）。本项目在排查 `G48`、`G49`、`G50` 时已多次手工运行 Mac 原生 Metal 对照程序，建议将可写 APFS 写路径（`S1`、`S2`、`S9`、`S18`、`S35`）与 `AnnibaleMetal` 对照测试固化为该范式。
- **抗温控波动的交替性能对比与帧间隔分析**：`scripts/bench-compare.py` 按 `BASE HEAD HEAD BASE` 交替运行 N 轮，要求中位数和最快轮同时退化超过阈值才判回归并生成 Markdown 摘要，可消除 SM8750 温控限频造成的单轮误差（对应 `P22`、`G27`）。`gpu/perf/present.py` 与 `gpu/perf/gaps.py` 对 ≥ 50 ms 与 ≥ 100 ms 长帧、中位数和 P95 间隔的分析方法可并入 [round-stats.py](../../tools/round-stats.py) 或 `tools/k90auto/`。
- **单命令日志自动分诊**：`scripts/triage-log.sh` 将长运行日志汇总为一屏统计表，按进程崩溃（信号与 PC 聚类）、`abort_with_payload` 及异常文本分组，并单独统计外部 `SIGKILL`、GPU 降级、Jetsam 回收和重启原因。在 `tools/k90auto/` 中编写面向 XNU 与 `oem log` 的等价分诊脚本，可缩短多轮测试后的日志人工排查时间。
- **契约文档分级与统一编号注册表**：`docs/layers.md` 将契约严格区分为 `Today`（绑定现行代码）与 `Planned`（未实现规划），并通过 `docs/contracts/numbers.toml` 集中分配协议魔数与通道编号供 CI 校验；`AGENTS.md` 控制在 168 行，通过路由表按需引导阅读专题文档。本项目可借鉴单一注册表机制集中登记 `kern.annibale.*` sysctl、自定义 IOKit selector、notify 通道与 `darwin_nvram` 分区偏移，避免多仓或并行改动产生编号冲突。
- **AI 辅助开源 Issue 分诊、PR 审查与许可扫描**：`.github/prompts/codex-issue-triage.md` 与 `.github/prompts/codex-pr-review.md` 采用只读分析加 workflow 结构化发帖的信任隔离，并配合 `KNOWN-ISSUES.md` 自动提醒补齐日志与归类重复问题；`scripts/source-terms.py` 可自动扫描源码树提取未标 SPDX 的版权与许可声明生成 `NOTICES`，适合本项目发版前核查 Mesa、ath12k 等第三方组件合规。
- **iOS 27 升级前瞻（ENG-12、ENG-17）**：本项目当前专注 iOS 26.6.2，见 [ENG-12 评估](2026-12-01-rca-eng12-ios27-abi.md)。后续启动 iOS 27 升级时，`iDroid` 已在 `24B156` 上跑通的 `bluetoothd` Skywalk user pipe A2DP、新版 `launchd` 服务集与 PosterBoard／Camera SPI 变更可直接作为对照基线。

## 6. 不建议照搬的部分

以下内容因底层路径不同或与本项目约束冲突，明确不采用。

- **GPU 转译路径与高通闭源 Vulkan 编译器绕过**：`iDroid` 针对高通闭源 Vulkan 编译器与驱动编写的绕过（`adreno-narrow-unsigned-to-float.md`、`adreno-negative-int64-product.md`、`adreno-integer-words.md` 与 FlexRender 双 subpass 绕过）不适用于本项目的 Mesa `ir3` 后端。
- **`dyld_shared_cache` 大规模机器码补丁与用户态方法交换**：`iDroid` 在 `tools/fwprep/cache.go` 中对共享缓存打入多处机器码补丁，并在 `guest/panel/StatusBar.m`、`guest/panel/Motion.m` 中以 ObjC 方法交换适配状态栏与传感器。本项目持有真 XNU 内核与硬件控制权，且 [AGENTS.md](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守) 严禁表象绕过，只吸收其注释中揭示的苹果框架底层行为，不采用其绕过手段。
- **蜂窝状态栏假覆盖、模拟定位与音频插件替身**：本项目的 5G 真基带（`P13`）、卫星定位（`P14`）与硬件音频／触觉驱动已走原生硬件路径，能力超过 `iDroid` 的桥接替身，无需参考其替代实现。

## 7. 建议落地顺序

按投入产出与当前主线相关性，建议分三档推进，具体排期由用户确认后展开。

1. **近期（紧扣当前未结主线）**：在 `annibalemetal_prewarm.inc` 补充 `current`/`quarantine` 崩溃隔离与编译队列避让；核查 `air_entry.inc` compute `threadgroup` 内存清零及 `DontCare` 附件语义（对应 `G29`、`G37`、`G38`）；对照 `H264H7.videoencoder` 原生路径与四项编码契约推进 `M10`、`P17`、`P26`；补充本仓的日志分诊脚本与交替基准对比脚本。
2. **中期（体验与回归体系完善）**：打通前置色温传感器、selector 55 与硬件 PCC 实现原生原彩显示与夜览；在 `AnnibaleControl.app` 纳入一键导出脱敏诊断包与 IPA 静态预检；将 APFS 写路径与 `AnnibaleMetal` 的 Mac 对照测试固化为类 `tests/abi/` 回归集，并评估冷启动大核提速与 `FramePhase` 自适应相位。
3. **中长期（生态与维护降本）**：优化固件制备工具的分发形态并评估 Android 侧双系统安装／升级向导 App；引入基于 `KNOWN-ISSUES.md` 的自动 Issue 分诊与第三方许可扫描脚本。
