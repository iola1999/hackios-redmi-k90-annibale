# Wave 3 相机录像（#34）与实况照片（Live Photo）23G90 根因分析

本文基于 iOS 26.6.2（23G90，`iPhone18,3`／`V57`）dyld 共享缓存反汇编与当前工作区代码，记录相机录像不可用（GH `#34`）的三段叠加根因与修复实现，以及实况照片（Live Photo）在 23G90 `CMCapture`／`CMPhoto` 路径上的硬件 JPEG 阻塞分析。适用基线为 `hackios-xnu-userland` `k90-port` 与顶层仓 `main`（2026-12-27），相关编码契约背景见[视频编码契约](2026-11-30-ro-video-encode-contract.md)与[M10 视频编码分析](2026-12-01-rca-m10-video-encode.md)。

## 1. 结论摘要

- **相机录像（GH `#34`）**：Wave 2 实机录得的 `IMG_0385.MOV` 以 `4032x3024` `hvc1` 落入 CPU `VCPHEVC`（约 `0.03 fps`），导致 `293` 块表面积压（`3402 MB`）并触发 `MiniIOSurface: no memory`。该现象由三个独立环节叠加造成：`AVFCapture` `AVGestalt` 静态 V57 表声明 HDR 10-bit 录像使格式匹配落空而滞留 `12MP`、`CMCapture` 在无硬件 HEVC 编码器时仍对视频源声明 `HEVC=YES`、以及 `BWVideoCompressorNode` 对 `avc1` 私有／扩展压缩属性返回 `-12900` 即直接中止会话。三处根因均已按原生能力对齐方式完成实现与宿主／`arm64e` 验证，待 K90 `darwin_var` 恢复并构建 Wave 3 镜像后执行 5 秒真机录像验收。
- **实况照片（Live Photo）**：23G90 `CMCapture` 的视频轨编码与运动裁剪逻辑本身可在 `avc1` 与空运动采样条件下通过，但中转缓存管线 `FigCaptureMovieFileSinkHeadPipeline` 无条件启用 `BWIntermediateJPEGCompressor` 并向 `CMPhoto` 传入 `kCMPhotoCompressionOption_RequireHardwareCodec = @YES`。由于当前内核与用户态均未实现 `AppleJPEGDriver` IOKit 服务或 `VTParavirtualizedJPEGSession`，`CMPhotoUnifiedJPEGEncoder` 对每帧返回 `-16994`（`-0x4262`），导致实况缓存队列为空且静态拍照快门停滞。需在原生驱动层补齐硬件／准虚拟化 JPEG 会话后再开启实况照片。

## 2. 相机录像（#34）23G90 根因链

### 2.1 AVGestalt V57 静态能力导致录像滞留在 4032x3024

23G90 `AVFCapture` 的 `AVGestalt`（初始化位于 `0x1aaf79458` -> `0x1aaf79e58`）在运行时直接按机型代号 `V57` 查找编译期能力表（`0x1e6d3e010` 第 18 项，结构体位于 `0x1e6d40230`），无视实际相机管线与 VideoToolbox 编码器列表，直接写入 `AVGQHEVCEncodingCapability = 1`（`+0x58`）、`AVGQCameraHDR10BitVideoCaptureMaxFPS = 60`（`+0xd0`）以及后置／前置／广角 4K 60 fps 能力（`+0x128`、`+0x170`、`+0x1b0`）。`AVFCapture` 镜像本身不含任何静态构造器（`__mod_init_func`／`__init_offsets` 计数为 `0`）。

在该静态表驱动下，原生相机应用在切换到视频模式时沿以下链路丢失 `1080p30` 格式切换：

1. `-[CAMCaptureCapabilities initWithHostProcess:]`（`0x1a51cd8c8..0x1a51cd90c`）在 `AVGQCameraHDR10BitVideoCaptureMaxFPS > 0` 且 `_HEVCEncodingSupported` 为真时，将 `_HDR10BitVideoSupported`（`+0x24`）置为 `YES`。
2. `CAMUserPreferences`（`0x1a50e5efc..0x1a50e5f7c`）在用户未显式关闭 HDR 录像时默认开启 `HDR10BitVideoEnabled = YES`，使 `colorSpaceForMode:1`（`0x1a50e7c3c`）返回 `2`（`HLG_BT2020`）。
3. `-[AVCaptureDevice(CAMDebugging) cameraVideoFormat:orPreset:]`（`0x1a5161f0c`）调用 `cam_supportsFrameRate:width:1920 height:1080 colorSpace:2`（`0x1a5262170`，格式表 `"v024v024024x224x"`），要求 10-bit `'x420'` 像素格式。由于 K90 相机管线仅输出 8-bit SDR（Wave 2 已在 `mkcameraresources.py` 移除 `'x420'` 10-bit `Variants` 以解决 `#39` 的 `MTLPixelFormat 546` 崩溃），匹配结果为 `0`，返回 `(nil, nil)`。
4. `CAMModeAndDeviceCommand`（`0x1a503c554..0x1a503c5ec`）收到空格式后仅将 session preset 切为 `AVCaptureSessionPresetInputPriority`，未调用 `setActiveFormat:`，使设备停留在拍照模式的 `4032x3024`（`12MP`）。

即使保留 `'x420'`，`+[AVCaptureOutput availableVideoCodecTypesForSourceDevice:...]`（`0x1aafad654`）也会对 10-bit 格式禁用 `'avc1'`。将 `AVGQCameraHDR10BitVideoCaptureMaxFPS` 对齐为 `0` 后，`colorSpaceForMode:1` 返回 `1`（`P3_D65`），`cameraVideoFormat:orPreset:` 选出 `AVCaptureSessionPresetHigh`（`1920x1080` `'420v'` `30 fps`）。同时在仅存在 1080p 上限的 Iris AVC 硬件编码器时将三项 4K MaxFPS 对齐为 `0`（`0x1a51cc808..0x1a51cc864`），可隐藏超出硬件编码分辨率的 4K 选项并保留 `1080p60` 与 `720p60`。

### 2.2 CMCapture 视频源无硬件 HEVC 时仍广播 HEVC=YES

在 `4032x3024 @ 30 fps` 下，`availableVideoCodecTypesForSourceDevice:`（`0x1aafad690..0x1aafad6c8`）因像素吞吐超限（`1,428,840 > 1,000,000`）主动剔除 `'avc1'`。即使回到 `1920x1080`，`mkcameraresources.py` 写入的 `HEVCPreferred = False` 仅将 `'hvc1'` 排到 `availableCodecs` 第 2 位（`['avc1', 'hvc1']`）；`+[CAMCaptureEncodingUtilities selectVideoCodecFromAvailableCodecs:withBehavior:]`（`0x1a50b4bc4`）在检测到列表中含 `'hvc1'` 时仍优先选用 `'hvc1'`，仅在列表不含 `'hvc1'` 时于 `0x1a50b4c38` 退回 `availableCodecs[0]`（`'avc1'`）。

反汇编确认视频编码能力与静态照片 HEIF 能力在 `AVFCapture` 中使用两个独立属性键：

- `-[AVCaptureFigVideoDevice isHEVCSupported]`（`0x1aafad90c`，仅由 `availableVideoCodecTypesForSourceDevice:` 调用）检查 `AVGQ` 与源属性 `attributes[@"HEVC"]`。
- `-[AVCaptureFigVideoDevice isHEIFSupported]`（`0x1aafb47fc`，供 `AVCapturePhotoOutput` 使用）检查独立键 `attributes[@"HEIF"]`。
- `CMCapture` `FigCaptureSourceBackingsProvider`（`0x1aeb877c8..0x1aeb877f8`）在 `chipID >= 3` 时默认把 `"HEVC"` 和 `"HEIF"` 一并设为 `@YES`，并传入 `-[FigCaptureSourceBacking initWithMediaType:attributes:cachedProperties:formats:missingFormatNames:synchronizedStreamUniqueIDs:unsynchronizedStreamUniqueIDs:]`（`0x1aeb84580`，保留 `attributes` 于偏移 `+0x10`）。

因此在 `VideoToolbox` 无硬件 `'hvc1'` 编码器时将 `attributes[@"HEVC"]` 对齐为 `kCFBooleanFalse` 并保留 `attributes[@"HEIF"] = kCFBooleanTrue`，即可让系统相机与第三方应用在视频路径统一选择硬件 `'avc1'`，同时保持 HEIC 静态照片不受影响；若后续补齐 Iris 硬件 HEVC 编码器，该检测自动放行。

### 2.3 BWVideoCompressorNode 对 avc1 属性的严格校验

`BWVideoCompressorNode`（`0x1aee1be40..0x1aee1bef0`）创建压缩会话后会逐项遍历 `AVVideoCompressionPropertiesKey` 字典并调用 `VTSessionSetProperty`：除 `kVTCompressionPropertyKey_InputPixelFormat` 外，任意键返回 `-12900`（`kVTPropertyNotSupportedErr`）均立即中止会话并返回失败。

23G90 `AVFCapture`（`0x1aaff0500..0x1aaff1224`）与 `BWVideoCompressorNode`（`0x1aee1b500..0x1aee1bdfc`）对 `avc1` 录像写入以下公开与私有 VideoToolbox 属性键，其中多项在 `VideoToolbox` 本体中的直接引用计数为 `0`、由框架原样转发给编码器插件：

| 属性键 | 23G90 VideoToolbox 本体引用数 | 值类型 | 来源与说明 |
| --- | ---: | --- | --- |
| `H264EntropyMode` | 4 | `CFString`（`CABAC`／`CAVLC`） | `AVFCapture` 按 `AVH264Settings` 写入，Iris 默认 `CABAC`，OpenH264 仅接受 `CAVLC` |
| `QuantizationScalingMatrixPreset` | 0 | `CFNumber`（`0..1000`） | `AVFCapture` 在 `UsesQuantizationScalingMatrix_H264_Steep_16_48` 开启时写入 `3` |
| `Priority` | 0 | `CFNumber`（`0..1000`） | `AVFCapture` `0x1aaff11cc` 写入实时录制优先级（如 `80`） |
| `FrameRateTargetForAverageBitrate` | 0 | `CFNumber`（`> 0`） | `AVFCapture` `0x1aaff0f5c` 写入目标码率帧率 |
| `AverageNonDroppableFrameRate` | 0 | `CFNumber`（`>= 0`） | `AVFCapture` 分层帧率属性 |
| `BaseLayerFrameRate` | 5 | `CFNumber`（`>= 0`） | `AVFCapture` `0x1aaff0c0c` 写入基础层帧率 |
| `PerceptualQualityOptimization` | 0 | `CFBoolean` | `AVFCapture` 感知质量优化开关 |
| `MinimizeMemoryUsage` | 0 | `CFBoolean` | `AVFCapture` `0x1aaff0b10` 内存占用控制开关 |
| `PrepareEncodedSampleBuffersForPaddedWrites` | 5 | `CFBoolean` | `AVFCapture` `0x1aaff1190` 对齐写入缓冲开关 |
| `AllowOpenGOP` | 5 | `CFBoolean` | `AVFCapture` `0x1aaff0af0` 开放 GOP 开关 |
| `PrioritizeEncodingSpeedOverQuality` | 4 | `CFBoolean` | `AVFCapture` `0x1aaff0f80` 速度优先开关 |
| `MaximizePowerEfficiency` | 9 | `CFBoolean` | 低功耗编码开关 |
| `RelaxAverageBitRateTarget` | 2 | `CFBoolean` | `AVFCapture` `0x1aaff1000` 放宽平均码率上限 |
| `EnableMCTF` | 0 | `CFBoolean` | `AVFCapture` `0x1aaff0b90`（`TemporalNoiseReduction`） |
| `MinAllowedFrameQP`／`MaxAllowedFrameQP` | 0／0 | `CFNumber`（`0..100`） | `AVFCapture` `0x1aaff0bac`／`0x1aaff0bc8` 帧量化参数上下限 |
| `FigThreadPriority` | 4 | `CFNumber`（`0..100`） | `BWVideoCompressorNode` `0x1aee1bd84` 写入 `@(14)` |
| `MaxFrameDelayCount`／`DataRateLimits` | 公开键 | `CFNumber`（`-1..1000`）／偶数长正数 `CFArray` | 常用帧延迟与码率限制属性 |

此外，V57 `AVH264Settings` 默认启用 `UsesQuantizationScalingMatrix_H264_Steep_16_48`，该预设面向 Apple AVE2 专用量化矩阵，SM8750 Iris 硬件编码器不具备此预设，应在相机资源生成阶段显式关闭。

## 3. 相机录像（#34）实现改动与验证

### 3.1 代码改动清单

- `hackios-xnu-userland/userland/mkcameraresources.py` 与 `hackios-xnu-userland/tools/tests/test-mkcameraresources.py`：在 `ISP_FEATURES` 增加 `UsesQuantizationScalingMatrix_H264_Steep_16_48`（置为 `False`），并在单测中校验合成样本与 V57 资源。
- `hackios-xnu-userland/userland/src/inject/videotoolbox_avc.mm` 与 `hackios-xnu-userland/tools/tests/test-videotoolbox-avc.py`：在 `supported()`、`get()`、`set()`、`create()`、`finalize()` 补齐 §2.3 全部 23G90 `avc1` 公开与私有属性校验与存储，并新增对应属性回放、边界拒绝、`DataRateLimits` 空指针重置及 ASan 释放校验单测。
- `hackios-xnu-userland/userland/src/inject/media_video_caps.inc` 与 `hackios-xnu-userland/userland/src/inject/inject_media.c`：在 `cameracaptured` 初始化 `FigCaptureSourceBacking` 时通过 `VTCopyVideoEncoderList` 查询是否存在硬件 `'hvc1'` 编码器；无硬件 HEVC 时仅将 `"HEVC"` 对齐为 `kCFBooleanFalse` 并保留 `"HEIF"`，针对 `__NSDictionaryM` 原地更新，对其余字典类使用可释放可变副本以规避不可变 `__NSCFDictionary` 异常。
- `hackios-xnu-userland/userland/src/inject/avfcapture_caps.inc` 与 `hackios-xnu-userland/userland/src/inject/videotoolbox_iris.c`：在已加载 `AVFCapture` 且无硬件 HEVC 编码器的进程内，先调用 `AVGestaltGetIntegerAnswer` 完成原生 `dispatch_once`，再严格校验 `AVGestaltGetIntegerAnswer` 的 4 条 ARM64 指令序列（任一操作码不匹配即保持原状）解码 `gAVGQIntDict` 槽位，确认可变字典类（拒绝 `Frozen` 与不可变类）且键存在后，将 `AVGQCameraHDR10BitVideoCaptureMaxFPS` 归零，并在仅注册 1080p 上限 `org.hackios.avc.iris` 时将 3 项 4K MaxFPS 键归零，保持 `1080p60` 与 `720p60` 完整。
- `hackios-xnu-userland/tools/tests/test-camera-video-caps.py`：以 C11 ASan+UBSan 验证 23G90 `AVGestaltGetIntegerAnswer` 14 条指令精确解码（`-> 0x1ed0b34d0`）、负向 `adrp` 偏移、5 类操作码突变拒绝对齐、`__NSFrozenDictionaryM` 拒绝、硬件 HEVC 存在时无操作、以及 `FigCaptureSourceBacking` 可变／不可变字典对齐与 `HEIF` 保留。
- `hackios-xnu-userland/userland/build.sh`、`tools/k90auto/package.py`、`tools/k90auto/package_video.py`、`tools/k90auto/tests/test-ui.py`：将 `Camera` 加入 `libannibale-vt.dylib` 注入列表，并在构建与打包清单纳入 `avfcapture_caps.inc` 与 `media_video_caps.inc`。

### 3.2 本地与交叉编译验证

- 宿主单测：`python3 tools/run-host-tests.py mkcameraresources videotoolbox-avc camera-video-caps videotoolbox-replaykit camera-multi-output vcphevc-register test-ui package-control package-bluetooth package-native-containers make-payload` 13 项全部通过（ASan+UBSan，0 跳过，0 失败）；`tools/k90auto/tests/test-package-weatherd-urlsession.py` 通过。
- 真机目标编译：使用 `xcrun -sdk iphoneos clang -arch arm64e -miphoneos-version-min=26.0 -Wall -Wextra -Werror` 完成 `libannibale-vt.dylib`（含 `videotoolbox_avc.mm` 与 `videotoolbox_replaykit.mm` 的完整打包配置、以及 `compile_targets.py` 独立纯 C 配置）与 `libannibale-media.dylib` 三组构建，全部 `rc=0` 且无警告。
- 脚本校验：`bash -n hackios-xnu-userland/userland/build.sh` 与 `python3 -m py_compile tools/k90auto/package.py tools/k90auto/package_video.py` 通过。

### 3.3 待真机验收项（受限测试）

待 K90 `darwin_var` 恢复并刷入含 Wave 3 改动的镜像后，执行一次短时有界录像测试（录完即停并退出相机）：

1. 启动 `Camera`，核对日志含 `iris_vt: aligned AVGestalt video caps (updated=4 hdr10=60->0 iris_avc=1)`，确认 `cameracaptured` 日志含 `aligned FigCaptureSourceBacking HEVC=0`。
2. 切至视频模式并录制约 5 秒后停止，检查新生成的 `IMG_*.MOV` 元数据：视频轨编码为 `avc1`、分辨率 `1920x1080`、平均帧率接近 `30 fps`、可正常播放。
3. 核对系统日志无 `-12900` 压缩会话失败、无 `MiniIOSurface: no memory`、无 `cameracaptured` 或 `SpringBoard` 重启。

## 4. 实况照片（Live Photo）23G90 可行性与阻塞分析

针对实况照片需求，对 23G90 `CMCapture` 与 `CMPhoto` 完整链路完成静态反汇编，明确排除非阻塞项并定位唯一硬阻塞点。

### 4.1 已排除的非阻塞项

- **Iris 支持标志与 ZSL／VIS 独立**：`isIrisSupported` 不依赖零快门延迟或视频防抖。
- **运动裁剪器允许空运动队列**：`FigIrisAutoTrimmer`（`0x1aecb520c`、`0x1aecb5590`）在 `_motionSamples` 为空时直接返回 `Emit`（`4`），不会因无陀螺仪运动样本丢弃实况视频。
- **时钟与原始时间戳已具备**：`camera_device.c` 已统一使用 `CMClockGetHostTimeClock()` 并写入 `OriginalPresentationTimeStamp`。
- **实况视频轨兼容 H.264**：`AVCapturePhotoOutput` 支持使用 `'avc1'` 或 `'hvc1'` 作为实况照片伴随视频轨编码。

### 4.2 硬阻塞点：中转 JPEG 压缩强制要求硬件编码器

`FigCaptureMovieFileSinkHeadPipeline`（`0x1aeb02cb8..0x1aeb02d04`）在构建实况照片中转缓存管线时，无条件计算 `intermediateJPEGCompressionRate = (outputWidth >= 1441) ? 4.0f : 3.0f`（配置项 `livePhotoJPEGIntermediateCompressionRatioDefaultOverride` 仅在值严格大于 `0.0f` 时覆盖，无法通过设为 `0` 关闭）。

由此触发以下不可绕过的硬件 JPEG 校验链路：

1. `BWIrisStagingNode` 因压缩率大于 `0` 始终将 `_doingJPEGCompression` 设为 `TRUE`，将每帧原始图像送入 `BWIntermediateJPEGCompressor`。
2. `BWIntermediateJPEGCompressor`（`0x1aed221e4..0x1aed22278`）创建 `CMPhoto` 压缩选项字典时，无条件写入 `kCMPhotoCompressionOption_RequireHardwareCodec = @YES`（`0x1e5d4a538`）。
3. `CMPhotoUnifiedJPEGEncoder`（`0x1a73e2714..0x1a73e3f5c`）调用 `isHWJPEGAvailable`（`0x1a7367964`），仅认可两种底层实现：
   - IOKit 服务 `AppleJPEGDriver`（`0x1a73679d4` 通过 `IOServiceGetMatchingService("AppleJPEGDriver")` 查找，编码走单入口 `IOConnectCallStructMethod(conn, selector=1, inBuf, 0x58, outBuf, &outSize)`，位于 `0x1a73d58a8`）。
   - `VTParavirtualizedJPEGSessionCreate`（`0x19066bc38`）。
4. K90 当前 XNU 内核与用户态均无上述两项实现，`CMPhotoUnifiedJPEGEncoder` 对每一帧返回 `-16994`（`-0x4262`）。实况缓存队列始终为空，按下快门触发实况抓拍时因等不到中转帧而停滞。

此外，V57 相机资源当前保留 `livePhotoVitalityScoringSupported = True`；后续若正式启用实况照片，需同步核查该项是否拉起缺失的 ANE／CoreML 模型。

## 5. 实况照片后续原生方案选项

按原生契约对齐原则，不在 `CMPhoto`／`CMCapture` 中用方法替换强行剥离 `RequireHardwareCodec`，后续实现实况照片存在两条清晰的原生路径供决策：

| 方案 | 实现位置 | 核心机制 | 优点与约束 |
| --- | --- | --- | --- |
| 方案 A：实现 `AppleJPEGDriver` IOKit 服务 | 内核（`IOService` + `IOUserClient`）或配合 SM8750 硬件 JPEG／用户态代理 | 注册 `AppleJPEGDriver` 服务，按 23G90 `0x1a73d58a8` 契约处理 `selector=1` 的 `0x58` 字节编码请求结构体 | 同时满足 `CMPhoto`、ImageIO 与 `BWIntermediateJPEGCompressor` 的原生硬件 JPEG 探测；需完整逆向 `0x58` 字节输入／输出结构体字段及 IOSurface 映射语义 |
| 方案 B：接入 `VTParavirtualizedJPEGSession` | 用户态 VideoToolbox 插件／服务 | 提供 `VTParavirtualizedJPEGSessionCreate` 对应的准虚拟化 JPEG 编码会话（后端可对接 libjpeg-turbo 或 SM8750 JPEG 引擎） | 无需新增内核 UserClient 结构体逆向；需确认 `CMPhoto` `0x1a7367964` 在 `AppleJPEGDriver` 缺失时启用准虚拟化路径的条件与 sandbox 权限 |

当前阶段先保持 `mkcameraresources.py` 与既有配置不强行开启实况照片，待 `#34` 1080p30 硬件 `avc1` 录像真机验收通过，并由项目负责人确定方案 A 或方案 B 后再立项实施。23G90 共享缓存的 `AppleJPEGDriver` 外部方法完整逆向契约、洁净室基线编码器与双工安全架构详见 [Live Photo 23G90 AppleJPEGDriver 契约与架构设计](2026-12-28-live-photo-applejpeg-contract.md)。

## 6. Wave 5（Track I3）原生 H264H7 插件、AirPlay／CarPlay 契约与相机缓冲池扩展

在 `#34` 修复基础上，参照 `tiann/iDroid` 公开媒体框架契约以洁净室方式补齐以下原生视频编码与相机管线能力：

- **原生 `/System/Library/VideoEncoders/H264H7.videoencoder` 插件**：新增 `h264h7_plugin.c`（导出 `H264H7EncoderRegister`）与 `init_mount.inc` `/lib/VideoEncoders -> /flash/System/Library/VideoEncoders` 挂载，并纳入 `compile_targets.py`、`build.sh`、`package_video.py` 与 `package.py`。23G90 `VideoToolbox`（`0x1904de340`）原生加载该插件并在所有进程注册 Iris `'avc1'` 与 `'ftvc'` 编码器；`videotoolbox_iris.c` 在检测到该文件存在时自动跳过重复注册。
- **AirPlay／CarPlay 四项编码契约**：在 `annibale_avc_vui.h` 与 `videotoolbox_avc.mm` 实现 `DependsOnOthers` 首帧门控、`EncoderFirstMbInRecvSlices`／`UserFrameType == 3`／`SetDPB` 即时 IDR、`NegotiationDetails` 尾字节 `0x00` 追加，以及 `'ftvc'` `'420f' -> '420v'` 转换与 H.264 SPS VUI 时钟注入（详细协议说明见[P26 CarPlay 分析 §8](2026-12-14-p26-carplay.md#8-无线-iap2-切换契约0x43010x57010x5703与原生-h264h7-ftvc-插件2026-12-27)）。
- **相机录像缓冲池动态扩展**：新增 `camera_pool_policy.h`，在 `camera_device.c`／`camera_device_stream.inc` 接入 `VideoRecordingInProgress` 与 `MaximumAllowedFrameRate`，经 `CVPixelBufferPoolCreatePixelBufferWithAuxAttributes` 将连续预览缓冲上限约束在 `6` 帧、录像期间及停录后 `3` 帧排空期按帧率动态扩展至 `18` 帧（30 fps）或 `32` 帧（60 fps）。
- **预览迟到帧跳过与 60 fps 属性**：在 `media_video_caps.inc` 的 `BWImageQueueSinkNode -renderSampleBuffer:forInput:`（位于录像分叉下游）按 100 ms 延迟阈值与 60 ms（30 fps）／30 ms（60 fps）节拍跳过积压预览帧，不影响录像输出；并在 `test-videotoolbox-avc.py` 校验 `AverageNonDroppableFrameRate` 与 `ExpectedFrameRate = 60` 编码参数。
- **新增验证**：`test-avc-vui-and-pool.py` 与扩展后的 `test-videotoolbox-avc.py`、`test-ui.py` 全量通过 ASan+UBSan，5 组真机 `arm64e` 目标（含 `H264H7.videoencoder` 与 `init.c`）`-Wall -Wextra -Werror` 编译通过且 `nm -gU` 确认导出 `_H264H7EncoderRegister`。

## 7. Wave 3/4 实机复测（reuse-w34-r1）0 视频轨根因与修复（2026-12-27）

Wave 3/4 首轮实机测试（`reuse-w34-r1`，`hackios-xnu-userland` 基线早于 `1a5a106`）验证了上述三项修复中的前序链路：`AVGestalt` 成功将 HDR 10-bit 与 4K 归零（`updated=4 hdr10=60->0 iris_avc=1`），`FigCaptureSourceBacking` 保持 `HEVC=0` 与 `HEIF` 完整，相机视频取景稳定显示 `高清 RES 30 FPS`，`IMG_0387.HEIC`（`4032x3024`）及独立 `/annibale/bin/video_encode_test avc1 1920 1080 30`（`org.hackios.avc.iris` `30/30` 帧，`median 7.97 ms`）均通过，且 `cameracaptured` 无重启、无 `-12900`、无表面内存耗尽。

但该轮录得的 `IMG_0388.MOV`（`140,042 B`，`7.02 s`）包含 `aac` 音轨（`332` 帧）与 4 条 `mebx` 元数据轨（`210` 帧，即完整 `30 fps`），视频轨数为 `0`，`cameracaptured` 全程未打开 `/dev/annibale-iris`。

### 7.1 23G90 DSC 定位出的直接阻塞链

`FigCaptureMovieFileSinkTailPipeline`（`0x1aed3d050..0x1aed3db50`）中 `BWFanOutNode` 同时向元数据节点与 `BWVideoCompressorNode` 分发帧；210 帧元数据已完整落盘，表明丢帧发生在 `BWVideoCompressorNode` 与 `VideoToolbox` 内部，位于 `videotoolbox_avc.mm:encode()` 与 `/dev/annibale-iris` 打开之前。

反汇编 23G90 `VideoToolbox` 证实直接阻塞原因为编码器像素缓冲属性不匹配：

1. `camera_device.c`（`camera_device.c:590-594`）输出的 1080p30 视频帧为全范围 NV12（`'420f'`），行对齐与平面偏移对齐要求均为 `64` 字节；在 `1920x1080` 下 Y 平面大小为 `2,073,600 = 0x1fa400` 字节，UV 平面偏移对 `4096` 取模余 `1024`。
2. `videotoolbox_avc.mm:start()` 对 `'avc1'` 仅声明单一 `'420v'` 格式，并硬性要求 `BytesPerRowAlignment = 128` 与 `PlaneAlignment = 4096`（而 `annibale_iris_encode.inc` 的 `iris_copy_plane` 支持任意 `pitch >= width`）。独立测试 `video_encode_test.m` 直接从 `VTCompressionSessionGetPixelBufferPool` 分配 `'420v'` 缓冲，因此未触发不匹配分支。
3. 在 `VTCompressionSessionEncodeFrameInternal`（`0x190362f74`）中，`CVPixelBufferConformsToAttributes`（`0x1903689a0`）对每一帧相机 `'420f'` 缓冲均返回 `0`，迫使会话进入 `0x190648b1c` 创建 `VTPixelTransferSession`，并在 `preparationQueue`（`0x190368268..0x190368310`）先执行 `VTPixelTransferSessionTransferImage`（`0x19018fe84`）。
4. 在 `vtPixelTransferSession_BuildChain`（`0x190643850..0x190643b20`）中，`MiniM2Scaler.cpp` 未向 `IOSurfaceAcceleratorCapabilitiesDict` 声明 `kSurfaceAcceleratorCapabilitiesColorManager`（`0x1904de700..0x1904de74c` 探测位 `0x1ecf88027` 为 `0`），同时 `cameracaptured` 保留了 `libAnnibaleMetal`。
5. `VTMetalTransferSession` 加载默认着色器库时（`0x190677864..0x190677910`）调用 `-[MTLDevice newDefaultLibraryWithBundle:error:]`，该接口在 `libAnnibaleMetal` 中未实现，像素转换在进入 `encode()` 前失败，`preparationQueue` 经 `0x1903685c4` 向 `BWVideoCompressorNode` 输出回调（`0x1aec3f474`）回传错误与空采样缓冲，视频帧逐帧丢弃而音轨与 `mebx` 轨正常封装。

同步对照 23G90 `H264H9.videoencoder` 属性校验与 `camera_device.c` 输出表，另发现三处契约缺口：

- `videotoolbox_avc.mm` 在 `1a5a106` 中向 `supported()` 与 `set()` 加入了 `ColorPrimaries`、`TransferFunction`、`YCbCrMatrix`、`PixelTransferProperties`，但 `get()` 仍返回 `kVTPropertyNotSupportedErr`。
- 23G90 `H264H9.videoencoder` 对 `Priority`（`0x2a0a5f4c8`）校验有符号区间 `[-100, 200]`，对 `MinAllowedFrameQP`／`MaxAllowedFrameQP`（`0x2a0a62e98`、`0x2a0a626f4`）校验 `[-12, 51]`（`CMCapture` `0x1aebda9c0` 在辅助轨路径传入 `-12`），原实现下限为 `0`。
- `camera_formats_ios26.inc` 已向 `SupportedOutputs` 声明 `IntermediateTap` 且 `V57`（`isp_ver = 12`）的 `BWMultiStreamCameraSourceNode` 会主动配置该输出，但 `camera_device.c` 的 `output_names` 仅有 6 项，缺少 `IntermediateTap`。

### 7.2 修复内容与本地验证

- **`hackios-xnu-userland/userland/src/inject/videotoolbox_avc.mm`**：
  - `start()` 对 `'avc1'` 声明 `@['420v', '420f']`（`'420v'` 排首位以维持 `VTCompressionSessionGetPixelBufferPool` 默认输出 `'420v'` 满足 `video_encode_test.m`，`'ftvc'` 保持 `@['420f', '420v']`），移除内核 `copyin` 不需要的 `BytesPerRowAlignment = 128` 与 `PlaneAlignment = 4096` 约束，使相机 `'420f'` `64/64` 帧与 `camera_device.c` 的 BT.709／BT.601 色彩附件直接通过 `CVPixelBufferConformsToAttributes` 与 `0x190368cc4` 校验，跳过 `VTPixelTransferSession` 与多余表面池分配。
  - `encode()`（Iris 与 OpenH264 两条路径）移除 `e->is_ftvc &&` 条件，所有 `'420f'` 输入帧统一经 `vImage` NEON 查表转成视频范围 NV12 再送入编码器，`'420v'` 保持零拷贝直通。
  - 补齐 `ColorPrimaries`、`TransferFunction`、`YCbCrMatrix` 与 `PixelTransferProperties` 的类型校验、存储、`get()` 返回与 `finalize()` 释放；放宽 `Priority` 下限至 `-100` 及 `MinAllowedFrameQP`／`MaxAllowedFrameQP` 下限至 `-12`；在 `start()`、`prepare()`、`encode()` 及 `set()` 参数错误路径加入限量 `os_log_error` 诊断（最多 16 条，输出编解码器、分辨率、像素格式、错误码与 `errno`）。
- **`hackios-xnu-userland/userland/src/services/camera_device.c`**：将 `OUTPUTS` 扩至 `7`、`PICTURE_OUTPUTS` 扩至 `5`，在 `output_names` 加入 `IntermediateTap`（位于 `SecondaryScaler` 之后、`StillImage` 之前），文件保持 `1198` 行以内。
- **回归单测与交叉编译**：扩展 `test-videotoolbox-avc.py`（校验 `'avc1'` 属性字典与真实 `CVPixelBufferPoolCreate` 默认 `'420v'`、`'avc1'` `'420f'` 转视频范围像素值、4 项色彩／转换属性读写与释放、`-100`/`-12` 边界）与 `test-camera-multi-output.py`（校验 `OUTPUTS == 7`、`PICTURE_OUTPUTS == 5`、`output_index("IntermediateTap") == 2`）；完成全量 ASan+UBSan 宿主单测与 iPhoneOS `arm64e` `-Wall -Wextra -Werror` 交叉编译，待 Wave 5 真机短时录像复测验收。

## 8. Wave 5 实机复测（reuse-w5-r1b）0 视频轨根因与修复（2026-12-27）

Wave 5 实机测试（`reuse-w5-r1b`，`hackios-xnu-userland` `ce76982`）确认 `/System/Library/VideoEncoders/H264H7.videoencoder` 已原生挂载，独立 `/annibale/bin/video_encode_test avc1 1920 1080 30` 稳定通过（`30/30` 帧，`median 4.41 ms`），相机切换至视频模式后取景显示 `高清 RES 30 FPS` 并启动录制计时。但录得的 `IMG_0389.MOV`（`117,474 B`，`5.79 s`）仅含 `aac` 音轨（`274` 采样）与 4 条 `mebx` 元数据轨（`live-photo-info` `174` 采样，即 `30.0 fps`），仍缺少 `vide` 视频轨。

### 8.1 23G90 色彩一致性校验根因链

核对 `reuse-w5-r1b` 日志中 `stream_stop` 输出可见，`s->out[0].delivered`（`PrimaryScaler`）从拍照模式的 `98` 增长到视频模式结束时的 `541`（视频模式共投递 `+443` 帧，无缓冲池枯竭；原代码仅在 `delivered == 0` 时打印首帧规格，隐藏了 `PrimaryScaler` 切入 `1920x1080` 的模式切换）。另核对 `cameracaptured` Mach-O 签名确认其携带 `com.apple.videotoolbox.encode-in-process = true`，编码在进程内直接执行；`emitNodeError` 未触发，因 `BWVideoCompressorNode` 将编码回调错误记入 `BWLimitedGMErrorLogger`（`logErrorNumber:errorString:`，位于 `0x1aec3f5ec`）。

反汇编 23G90 `CMCapture` 与 `VideoToolbox` 定位出每帧被静默丢弃的直接原因：`camera_device.c` 对所有输出硬编码 `kCVImageBufferYCbCrMatrix_ITU_R_601_4`，与高清视频范围输出（`1920x1080` `'420v'`）在编码会话中配置的 `ITU_R_709_2` 冲突：

1. `camera_device.c` 仅声明 `SupportedColorSpaces = @[ @(0) ]`（sRGB），`BWMultiStreamCameraSourceNode::_updateColorSpaceProperties`（`0x1ae9c8024`）调用 `+[BWVideoFormat colorSpacePropertiesForSourceThatSupportsWideColor:NO ...]`（`0x1ae9de240`）返回 `0`，使建图阶段的 `_validateVideoOutputsColorInfo`（`0x1aea1edb8`）跳过校验，视频预览会话得以启动。
2. 进入录像编码配置时，`BWVideoCompressorNode::didSelectFormat:forInput:`（`0x1aec3d784..0x1aec3d7c8`）按 `(w >= 960 && h >= 540) || (w >= 540 && h >= 960)` 将 `1920x1080` 记为 `_sourceIsHDResolution = 1`。
3. 随后 `_configureCompressionSession`（`0x1aee1bd24..0x1aee1bd78`）调用 `FigCapturePixelFormatIsFullRange`（`0x1ae9ab91c`）：对全范围 `'420f'` 或标清输入配置 `ITU_R_601_4`，对高清视频范围 `'420v'` 配置 `kVTCompressionPropertyKey_YCbCrMatrix = ITU_R_709_2`（`0x1e5d1e520`），经 `VTCompressionSessionSetProperty`（`0x190647c10..0x190647ce8`）写入 `[session + 0xc8]`。
4. `VTCompressionSessionEncodeFrameInternal` 在 `0x190362f74` 通过 `CVPixelBufferConformsToAttributes` 后，立即于 `0x190363070` 调用 `vtcs_pixelBufferColorConformsToSession`（`0x190368cc4` -> `0x19061c8bc`），比对输入 `CVPixelBuffer` 的 `CVImageBufferYCbCrMatrix`（`camera_device_stream.inc` 硬编码的 `ITU_R_601_4`）与会话的 `[session + 0xc8]`（`ITU_R_709_2`）。
5. 两者不相等导致返回 `0`，控制流于 `0x190363084` 跳转至 `0x190363714` -> `0x190648b1c` 拉起 `VTPixelTransferSession` 做 BT.601 到 BT.709 转换；`VTMetalTransferSession` 再次因 `-[MTLDevice newDefaultLibraryWithBundle:error:]` 缺失而失败，全部 `174` 帧在到达 `videotoolbox_avc.mm:encode()` 前被丢弃。独立测试 `video_encode_test.m` 未设置会话色彩属性且输入缓冲无色彩附件，因此未触发该分支。

### 8.2 修复内容与验证

- **`hackios-xnu-userland/userland/src/services/camera_pool_policy.h`**：新增纯 C 色彩策略判定 `annibale_cam_pf_is_video_range`（`'420v'`、`'x420'`、`'x422'`）、`annibale_cam_is_hd`（与 `0x1aec3d784` 一致的 `960x540`／`540x960` 阈值）、`annibale_cam_output_uses_bt709` 与 `annibale_cam_color_space_is_wide`（与 `0x1ae9ad05c` 一致的 `1`/`2`/`5`）。
- **`hackios-xnu-userland/userland/src/services/camera_isp.h` 与 `camera_isp.c`**：在 `nv12_pair()` 补齐精确 16 位定点 ITU-R BT.709（`Kr=0.2126, Kg=0.7152, Kb=0.0722`）全范围与视频范围 RGB 转 NV12 系数表，提供 `isp_render_nv12_color` 与 `isp_render_still_nv12_color` 入口，保留既有 `isp_render_nv12`／`isp_render_still_nv12` 兼容封装。
- **`hackios-xnu-userland/userland/src/services/camera_formats_ios26.inc`、`camera_device.c` 与 `camera_device_stream.inc`**：
  - 用 `colour_attachments_for(color_space, pf, width, height)` 替代单一硬编码 BT.601 附件，覆盖 4 种 SDR 组合（`sRGB`／`P3_D65` x `BT.601`／`BT.709`），与 `+[BWVideoFormat pixelBufferAttachmentsForColorSpaceProperties:]`（`0x1aea92ae8`）及 `BWVideoCompressorNode` 一致。
  - `VideoOutputsColorInfo` 按各输出已配置的 `PixelFormat`、`Width`、`Height`（缺省回退至 `BufferPool` 属性）逐路返回对应色彩附件；`stream_set_property`/`stream_copy_property` 持久化 `ColorSpace`（原子存储）。
  - `deliver()` 与 `still_run()` 按输出格式与分辨率设置 `CVPixelBuffer` 色彩附件及 ISP 矩阵（高清 `'420v'` 同步产出 BT.709 像素与 BT.709 附件，`'420f'` 与标清保持 BT.601），并在输出尺寸或像素格式切换时打印 `mode picture given (WxH fourcc bt709|bt601)` 日志。
- **`hackios-xnu-userland/userland/src/inject/videotoolbox_avc.mm`**：在 `avc_log_err()` 同步以 `dprintf(2, ...)` 输出编码失败日志（仍限 16 条），并在每个会话首帧成功回调后输出一次 `annibale-avc: encode ok`（进程内限 4 次），便于串口日志直接判读真机编码状态。
- **宿主单测与真机目标编译**：扩展 `test-avc-vui-and-pool.py`、`test-camera-isp-demosaic.py`（18 像素 NEON + 标量尾部 BT.709／BT.601 原色精度校验）、`test-camera-multi-output.py` 与 `test-camera-device-ios26.py`，同步修复 `test-camera-still-pool.py` 的 `picture_buffer` 桩签名；11 项相机与编码宿主单测（ASan+UBSan）与 iPhoneOS `arm64e` `-Wall -Wextra -Werror` 交叉编译全部通过。

## 9. Wave 5B 实机复测（reuse-w5b-r3b）AVCaptureMultiCamSession 预设拒绝根因与修复（2026-12-27）

Wave 5B 实机复测（`reuse-w5b-r3b`，`hackios-xnu-userland` `708e25f`）中新增的串口诊断日志捕获了 `IMG_0393.MOV`（`104,336 B`，`5.11 s`，仅含 `242` 帧 `aac` 与 4 条 `mebx` 轨）缺少 `vide` 轨的直接报错链：相机进入拍照模式后以 `format 16` 启动（`PrimaryScaler` `1608x1206 420f bt601`），切入视频模式后在 `123.827 s` 切到 `format 5`（`Photo` 全传感器格式），随后 `PrimaryScaler` 投递 `4032x3024 420f bt601`、`SecondaryScaler` 投递 `1608x1206 420f bt601`，`H264H7.videoencoder`（`videotoolbox_avc.mm:start()`）按尺寸上限拒绝 `size=4032x3024` 并返回 `err=-12902 detail=dims`。

### 9.1 23G90 CameraUI 与 AVFCapture 根因链

反汇编 23G90 `CameraUI` 与 `AVFCapture` 定位出视频模式滞留在拍照 `12MP`（`4032x3024`）格式的精确条件链：

1. `CAMCaptureCapabilities::initWithHostProcess:`（`0x1a51cebe0..0x1a51cec20`）读取 `AVGestaltGetBoolAnswer("AVGQ6HD7ZNZD33DG7SG4DOHIPW4SUQ")` 与特性开关 `Camera/FRSV`（Front-Rear Simultaneous Video）。由于 V57（iPhone 18,3）静态布尔表将该键置为 `YES`，相机将 `_useMultiCamSession`（`[x19, #0xa]`）与 `_frontRearSimultaneousVideoSupported`（`[x19, #0x49]`）设为 `1`，在 `CAMCaptureEngine` 初始化时（`0x1a502ff94`）创建 `AVCaptureMultiCamSession` 替代 `AVCaptureSession`。
2. `AVCaptureMultiCamSession::canSetSessionPreset:`（`0x1ab032058`）仅对 `AVCaptureSessionPresetInputPriority` 返回 `YES`，对 `AVCaptureSessionPresetHigh`、`AVCaptureSessionPreset1920x1080` 等预设均返回 `NO`。拍照模式（`_photoBasedModeDeviceFormatWithCaptureSession:`，`0x1a50bc574`）针对 `useMultiCamSession` 显式调用 `[session deviceFormatForSessionPreset:AVCaptureSessionPresetPhoto device:]` 解析出 `12MP`（`4032x3024`）格式并执行 `[device setActiveFormat:]`。
3. 切入视频模式时，`avfcapture_caps.inc` 已将 `AVGQCameraHDR10BitVideoCaptureMaxFPS` 清零以匹配 K90 8-bit SDR 硬件，使 `CAMCaptureCapabilities::isHDR10BitVideoSupported` 返回 `0`。`CAMUserPreferences::colorSpaceForMode:1`（`0x1a50e7dbc`：`orn w8, w22, w26; and x25, x8, #1`）在 `HDR10BitVideoEnabled || !isHDR10BitVideoSupported` 成立时返回 `colorSpace = 1`。
4. `AVCaptureDevice(CAMDebugging)::cameraVideoFormat:orPreset:...`（`0x1a5161f90`：`0xd >> 1 = 0b110`，bit 0 为 `0`）对 `colorSpace = 1` 且 `videoConfiguration = 0` 返回 `format = nil`、`preset = AVCaptureSessionPresetHigh`（映射 `V57/AVCaptureSession.plist` 的 `1080p30`、`Video-FullSensor-FES-30`、`format 15`）。
5. `CAMModeAndDeviceCommand`（`0x1a503c574..0x1a503c5ec`）随后调用 `[session canSetSessionPreset:AVCaptureSessionPresetHigh]`，在 `AVCaptureMultiCamSession` 上返回 `NO`，跳过 `setSessionPreset:` 与 `setActiveFormat:`，使 `activeFormat` 停留在拍照模式的 `12MP`（`4032x3024`）；挂载 `AVCaptureMovieFileOutput` 后，`CMCapture` 以 `format 5` 配置 `PrimaryScaler = 4032x3024` 并触发编码器 `-12902 detail=dims`。

K90 内核驱动 `/dev/annibale-camera` 单次仅允许一路活动传感器打开（并发打开返回 `EBUSY`），硬件不支持前后摄并发 MultiCam，V57 静态布尔表声明 FRSV／MultiCam 与真实硬件不符。

### 9.2 后台 `cameracaptured` 152 MB 水位核查

核对 Wave 5B `reuse-w5b-r1` 与 `reuse-w5b-r2` 串口日志确认：所有后台 `process cameracaptured [PID] crossed memory high watermark (152 MB); EXC_RESOURCE` 均发生在相机会话未启动阶段（日志均为 `stream: stop (0 frames, 0 pictures given)`，`camera_pool_policy.h` 未分配任何相机缓冲池）；越线前 `cameracaptured` 执行后台延迟图像处理与 Metal 着色器预热（`annibaledrawable` 导入 20 张 `1776x1344` `'L00h'` 与 `380x380` `'2C0h'` 纹理、`ir3 cache 320 hits`、`fd bo stats made=364`），前台启动相机运行 `reuse-w5b-r3`／`r3b` 时全程单 PID 稳定运行、无重启。

### 9.3 修复内容与验证

- **`hackios-xnu-userland/userland/src/inject/avfcapture_caps.inc`**：
  - 将 `annibale_avf_decode_int_dict_slot` 泛化为 `annibale_avf_decode_dict_slot`，以相同的 4 条 ARM64 指令序列校验同时解码 `AVGestaltGetIntegerAnswer`（`0x1aaf81c70 -> 0x1ed0b34d0`）与 `AVGestaltGetBoolAnswer`（`0x1aaf7b5a0 -> 0x1ed0b34d8`），不匹配时安全回退。
  - 在整数表对齐中补全全部 6 个 4K 帧率键（追加 `AVGQBravoCameraVideoCapture4kMaxFPS`、`AVGQSuperBravoCameraVideoCapture4kMaxFPS` 与 `AVGQRearFacingCameraHFRVideoCapture4kMaxFPS`），保留 1080p 与 720p 键不变。
  - 新增 `annibale_avf_align_bool_dict()`，在无硬件 HEVC 编码器（同期清零 `AVGQCameraHDR10BitVideoCaptureMaxFPS`）时将 `AVGQ6HD7ZNZD33DG7SG4DOHIPW4SUQ` 与 `AVGQCaptureSessionSupportsMultiCamCapture` 置为 `kCFBooleanFalse`，保留 `AVGQHEVCEncodingCapability`（保护 HEIC 拍照）等其余布尔项，并打印 `int`/`bool`/`hdr10`/`frsv` 对齐计数日志。
- **`hackios-xnu-userland/tools/tests/test-camera-video-caps.py`**：新增 23G90 `AVGestaltGetBoolAnswer` 14 字精确指令解码、指令篡改失败回退、全部 6 个 4K 键清零与布尔表 MultiCam／FRSV 对齐测试（ASan+UBSan）。
- **验证结果**：`test-camera-video-caps.py` 与其余相机／编码宿主单测（ASan+UBSan）及 iPhoneOS `arm64e` `-Wall -Wextra -Werror` 交叉编译全部通过。

### 9.4 第三方应用的多摄能力查询（2026-12-28）

[M24、M25](../backlog/multimedia.md#1-当前验证) 分别跟踪抖音扫一扫取景黑屏和 [#88](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/88) 登录刷脸闪退。后者报告的版本为 `v0.3.8-bb.1`（内核 `6267be2e`，用户态 `39cace5`），缺少崩溃报告。两个场景都缺少抖音的会话类型和取帧记录，尚无法判断是否同因。

23G90 的 `+[AVCaptureMultiCamSession isMultiCamSupported]`（`0x1ab031ec8`）直接查询进程内的 `AVGQCaptureSessionSupportsMultiCamCapture`。用 [dsc.py](../../hackios-xnu-kernel/tools/dsc/dsc.py) 核对 AVFCapture，V57 表项 `0x1e6d3e130` 指向 `0x1e6d40230`，偏移 5 的值为 1。`0x1aaf79f84` 读取该字节，随后以此键写入布尔表。

[打包配置](../../tools/k90auto/package.py#L185) 和本地根盘 `etc/inject.conf` 均只给指定进程加载 `libannibale-vt.dylib`，包含系统相机和相机服务，未列入抖音。[能力修正](../../hackios-xnu-userland/userland/src/inject/avfcapture_caps.inc) 只作用于加载它的进程。若应用据此选择多摄会话，需核对 §9.1 的预设限制。若尝试同时采集前后摄，[启动第二路时会停掉第一路](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc#L963)。仅查询多摄能力或使用单个输入无法证明触发了任一条件。

本地根盘 `lib/CMCaptureResources/V57/` 中的 `AVCaptureSession.plist`、前置虚拟相机和前置超广角相机配置均有 640×480、1280×720 和 1920×1080 预设。两份前摄配置的 `640x480` 条目都声明宽 480、高 640，并通过 `CaptureStreamFormat` 引用低分辨率视频格式。[驱动格式表](../../hackios-xnu-userland/userland/src/services/camera_formats_ios26.inc)列出传感器尺寸、1920×1080 和 1280×720。此处只核对配置，尚未验证应用实际收到的图像尺寸。

复测时按相机服务 PID 和采集时间核对 [G56 的内存告警](2026-12-27-idroid-reference-review.md#106-重复启动的相机服务)。[启动采集](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc#L972) 时 `frames` 归零，同一流对象的 `pictures given` 累计主输出回调次数。复用流时看本次增量，另查应用是否收到图像。服务端回调返回后才[记录首帧](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc#L729)，同一格式重开时可能没有新首帧日志。

## 10. 录像色带、马赛克与细节损失

### 10.1 分开看采样清晰度和编码失真

K90 的合成图复测确认了两个问题。初始码率发往错误端口、早于码率控制模式，导致不同目标值产生相同码流。调整端口和顺序后，首帧大小开始随目标值变化，但编码输入的帧间隔仍只有正常值的千分之一。将微秒改为固件要求的纳秒后，4、17、20 Mb/s 三档的实际码率均恢复到各自目标附近，动态区域过度量化的现象消失。

合成图直接送入 VideoToolbox，Mac 用 FFmpeg 解码，已隔离采集、MOV 封装和相册播放。用户原视频的录制参数未知。以下两点限定了结论范围。

- [Wave 5C](../backlog/multimedia.md) 保存的 MOV 为 242,363 B、5.065 s，[v0.3.6 发布验收](../progress/2026-12-27-release-v0.3.6.md)为 356,369 B、7.87 s。两份均为 1920×1080、30 fps，整文件平均码率约 383 和 362 kb/s，含 AAC、元数据及容器开销。记录中没有视频单轨字节数、目标码率或量化读数，不能据此判定码率控制失效。
- [传感器配置](2026-11-17-camera-pipeline-and-isp-fixes.md)固定使用后摄 mode 24 的 2560×1920 RAW10 和前摄 mode 4 的 2592×1458 RAW10。[视频采样](../../hackios-xnu-userland/userland/src/services/camera_isp.c#L458)每个 2×2 Bayer 单元合成一个 RGB 采样，1 倍变焦、16:9 取景时，后摄取 1280×720、前摄取 1296×729，再由 [render_line](../../hackios-xnu-userland/userland/src/services/camera_isp.c#L627) 双线性插值到 1920×1080。输出尺寸达到 1080p，空间细节受采样网格限制。
- [预览和录像](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc#L128)都用 `isp_render_nv12_color`，按各自缓冲区尺寸从 RAW 渲染。同帧只有像素格式、宽高全部相符才复用图像。插件严格检查帧大小，`420v` 按原行跨度送入 Iris，`420f` 先换算至视频范围。此路径没有从小预览缓冲区复制放大的步骤。两路共有的采样限制无法单独解释保存后新增的色带和大块失真。

Mac 上用实际 `camera_isp.c` 的 `thread_cell_lines` 和 `isp_render_nv12_color` 核对两种采集尺寸。以 `isp_init` 初值、黑电平 64、每个单元四个位置同值的水平 RAW10 渐变（扣黑后 100～700）生成 1080p `420v`。后摄网格起点为 (0, 120)，前摄为 (0, 0)，均进入双线性插值。两路 Y 均覆盖 94～207 的 114 级，相邻像素最大差 1，Cb、Cr 均为 128。这一项只测中性渐变，未模拟传感器噪声和自动曝光。

### 10.2 从相机请求到固件配置

23G90 的 `CMCapture.framework/V57/AVCaptureSession.plist` 在 `AVCaptureDevices[0].MultiStream.AVCaptureSessionPresets` 中将 `AVCaptureSessionPresetHigh` 指向 `AVCaptureSessionPreset1920x1080`，在后者指定 `1080p30`。通用 `iOS/AVCaptureSession.plist` 的 High 只在电影压缩属性中给出 1 秒关键帧间隔，1920×1080 项另给出 `AverageBitRate=17000000` 和 `H264_High_AutoLevel`。§2.3 的属性合并后，`BWVideoCompressorNode` 在 `0x1aee1be80` 逐键调用 `VTSessionSetProperty`，另有条件性调整平均码率的分支（`0x1aee1b870`）。实际请求以当次会话为准。

| 边界 | 核查结果 |
| --- | --- |
| [H264H7 插件](../../hackios-xnu-userland/userland/src/inject/videotoolbox_avc.mm#L929) | `org.hackios.avc.iris` 缺省 4,000,000 b/s、30 fps、关键帧间隔 60 帧。`AverageBitRate` 限于 64,000～50,000,000 b/s，变化后关闭旧会话，下次编码重新准备。`DataRateLimits`、`FrameRateTargetForAverageBitrate`、`RelaxAverageBitRateTarget`、`MinAllowedFrameQP` 和 `MaxAllowedFrameQP` 只校验和保存，未传入固件。 |
| [会话参数](../../hackios-xnu-userland/userland/src/inject/videotoolbox_avc.mm#L430) | `IRIS_IOC_OPEN_ENCODER` 传入编码格式、尺寸、平均码率、帧率及关键帧间隔。[内核](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_iris.c#L192)保存这三个控制量，再启动编码器。 |
| [HFI Gen2](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_iris_encode.inc#L26) | 输入是 NV12，输出的 1920×1088 用底部裁剪 8 行还原 1080 行。帧率用 Q16，`RATE_CONTROL=1` 表示固定帧率的 CBR，关闭 B 帧。`TOTAL_BITRATE` 是以 b/s 为单位的 U32。 |
| [固件回包](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_iris_buffers.inc#L86) | 码流缓冲区归还时的 `data_size` 是当前帧字节数。`AVC sid=… index=… bytes=…` 只记前三帧，附带的 `target_bps` 和 `fps` 取自内核会话。编码器未订阅固件的实际码率或 QP，需另读码流。 |

### 10.3 合成图和独立解码

[video_encode_test](../../hackios-xnu-userland/userland/src/tests/video_encode_test.m#L105) 在原命令的输出路径后增加可选的 `chart_bps`。传 0 保留所选编码器默认值，传 64,000～50,000,000 范围内的整数写入 `AverageBitRate`，省略时保留原方格。使用 8 位 `420v`，上半幅为平缓渐变，下半幅有横向移动的斜边、细格和确定性噪声，色度沿两轴渐变。测试只生成无声的内存图像和 Annex B 码流，输出文件必须尚未存在。

在 Mac 上从工作区根目录复跑。设备使用相同参数和本轮独占的临时文件，按[编码检查说明](../../tools/k90auto/README.md#配件与视频编码检查)取回合成码流。两端共用 [check-encoded-video.py](../../tools/k90auto/check-encoded-video.py) 的 `--chart`，需 NumPy、FFmpeg 和 ffprobe。

```bash
d=$(mktemp -d)
xcrun -sdk macosx clang -O1 -Wall -Wextra -Werror -fobjc-arc \
  -framework Foundation -framework CoreMedia -framework CoreVideo -framework VideoToolbox \
  hackios-xnu-userland/userland/src/tests/video_encode_test.m -o "$d/enc"
for b in 0 4000000 20000000; do
  "$d/enc" avc1 1920 1080 90 "$d/$b.h264" "$b" &&
  python3 tools/k90auto/check-encoded-video.py avc1 1920 1080 90 "$d/$b.h264" --chart
done
```

编码时按 PTS 检查顺序，解码后按移动图案核对帧位置，码率按文件字节数 × 8 × 30 ÷ 90 计算。解码保留 8 位视频范围，按 255 峰值分别计算上、下半幅亮度和两路色度合计的 PSNR。Mac 另用原 C 函数逐帧送入 FFmpeg 的 `psnr` 滤镜，结果与检查脚本一致到 0.01 dB。

| 编码器 | 请求 Mb/s | 实测 Mb/s | 渐变 Y dB | 动态细节 Y dB | 色度 dB | 关键帧序号 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Mac Apple AVE | 默认 | 14.584 | 65.70 | 34.46 | 52.55 | 0、30、60 |
| Mac Apple AVE | 4 | 4.337 | 60.22 | 33.72 | 52.00 | 0、30、60 |
| Mac Apple AVE | 20 | 20.496 | 66.46 | 35.06 | 52.96 | 0、30、60 |
| K90 Iris，修改前 | 默认、4、20 | 0.684 | 42.72 | 21.70 | 41.47 | 0、30 |

K90 本轮记录在 `docs/analysis/local/w6f-chart/{default,4m,20m}.{log,h264}`。三次均选中 `org.hackios.avc.iris`、`hardware=yes`，送入和回调各 90 帧，0 次错误。三份码流均为 256,345 B，SHA-256 均为 `944e1bd30fb5b553968c6a71b19556363593068a07ed1ce0631b3c8e86c6ddb9`。

用 `ffmpeg -i "$stream" -c:v copy -bsf:v trace_headers -f null -` 检查 H.264。SPS 表示 High 4.0、30 fps，PPS 开启 CABAC，90 个切片均启用去块滤波。按 `26 + pic_init_qp_minus26 + slice_qp_delta` 计算，90 个切片有 60 个初始亮度 QP 达到 51（`26 - 6 + 31`）。宏块仍可单独调整 QP。

另用 FFmpeg 的 `AV_FRAME_DATA_VIDEO_ENC_PARAMS` 逐宏块核对亮度 QP，取 `AVVideoEncParams.qp + AVVideoBlockParams.delta_qp`。排除跨图案分界和末行裁剪的宏块，上下半幅各有 356,400 个完整的 16×16 宏块。K90 动态区域有 215,854 个宏块报告 QP 51（60.57%），渐变区为 0。Mac 的 4、20 Mb/s 对照组两区均为 0。

### 10.4 初始码率的端口和顺序

同款 SM8750 的公开驱动将 `BIT_RATE` 列为 [BITRATE_MODE 的子项][sm8750-rc]，在[输出口启动前][sm8750-streamon]下发控制量。[双端口属性][sm8750-select-port]按输出队列状态选择端口。[编码输出口][sm8750-hfi-port]对应 `BITSTREAM`。[vb2 的启动回调结束后][sm8750-vb2]才设置 streaming 标志，运行中动态修改码率会选 `RAW`。

原驱动在输入口启动前就将 `TOTAL_BITRATE` 交给 `RAW`，随后才在输出口设置 `RATE_CONTROL`。W6G-1 只把初始 `TOTAL_BITRATE` 移到 `BITSTREAM` 的 `RATE_CONTROL` 之后，保留属性编号、默认码率、控制模式和 GOP。

[sm8750-rc]: https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/platform/sun/src/msm_vidc_sun.c#L2258-L2264

[sm8750-streamon]: https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/vidc/src/msm_venc.c#L978-L1026

[sm8750-select-port]: https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/platform/common/src/msm_vidc_platform.c#L514-L531

[sm8750-hfi-port]: https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/vidc/src/hfi_packet.c#L34-L43

[sm8750-vb2]: https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/drivers/media/common/videobuf2/videobuf2-core.c#L2138-L2143

`docs/analysis/local/w6g-iris/20m-hfi.log` 记录到两次 `type=0x0300013b port=1`，前三帧的 `target_bps` 分别是 4,000,000 和 20,000,000。默认和 4 Mb/s 的码流与 W6F 相同，20 Mb/s 的首帧由 93,961 B 增至 237,271 B。调高目标值已能影响编码结果，但最后一秒反而只有 34,209 B。

| 请求 Mb/s | 前 30 帧 B | 中间 30 帧 B | 最后 30 帧 B | 实测 Mb/s | 渐变 Y dB | 动态细节 Y dB | 色度 dB | 切片初始 QP 51 | 动态区宏块 QP 51 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 111,342 | 74,936 | 70,067 | 0.684 | 42.72 | 21.70 | 41.47 | 60/90 | 60.57% |
| 20 | 276,899 | 60,595 | 34,209 | 0.991 | 45.17 | 24.04 | 44.60 | 49/90 | 3.08% |

### 10.5 CBR 峰值与时间戳单位

SM8750 的 [CBR 峰值设置](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/platform/common/src/msm_vidc_platform.c#L1786-L1818)在未单设峰值时沿用平均码率。驱动以 U32 将 [TOTAL_PEAK_BITRATE][sm8750-peak] 送往输出口，属性编号为 `0x0300017c`。

W6G-2 只在目标码率后补发同值峰值。`docs/analysis/local/w6g-peak/last-hfi.log` 中两个会话均向端口 1 依次提交 `0x0300013b` 和 `0x0300017c`。`4m.h264` 与 `20m.h264` 分别和 W6G-1 同档码流逐字节相同，单独补发峰值没有改善图像。

[sm8750-peak]: https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/vidc/inc/hfi_property.h#L553

另一个影响帧间码率的输入是原始帧时间戳。SM8750 的 [H.264 配置](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/platform/sun/src/msm_vidc_sun.c#L981-L985)默认开启 `TIME_DELTA_BASED_RC`。核对同一版 Linux 和视频驱动的传值过程如下。

| 路径 | 时间戳单位和处理 |
| --- | --- |
| [V4L2](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/include/media/v4l2-common.h#L550-L558) → [vb2](https://github.com/OnePlusOSS/android_kernel_oneplus_sm8750/blob/6028f47faddaa27700f8dd3a1d83906ea8f27170/include/media/videobuf2-core.h#L244) | 秒乘 10⁹ 加微秒乘 10³，得到纳秒。 |
| [msm_vidc_vb2.c](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/vidc/src/msm_vidc_vb2.c#L672-L686) | 只给自动帧率检测传入除以 1,000 后的微秒值，原缓冲区仍存纳秒。 |
| [vb2_buffer_to_driver](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/vidc/src/msm_vidc_driver.c#L1549-L1570) → [get_hfi_buffer](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/vidc/src/hfi_packet.c#L291-L318) | 两层各自原样赋值，`hfi_buffer.timestamp` 仍为纳秒。 |
| [venus_hfi_queue_buffer](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/vidc/src/venus_hfi.c#L1702-L1719) → [hfi_create_packet](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/video-driver/driver/vidc/src/hfi_packet.c#L340-L373) | 整个 HFI 缓冲区描述符复制进包，未转换单位。批量帧路径的 `update_timestamp` 在累加微秒后也乘回 1,000。 |

原编码队列按 `index × 10⁶ ÷ fps` 填时间戳，30 fps 时第二帧写入 33,333 ns，只有正常间隔的千分之一。修正后只在编码 RAW 包使用 `index × 10⁹ ÷ fps`，首三帧为 0、33,333,333、66,666,666 ns。输出 BITSTREAM 空缓冲仍传 0，解码输入保留调用方的 `in_tag`。[CMSampleBuffer](../../hackios-xnu-userland/userland/src/inject/videotoolbox_avc.mm#L521) 的 PTS 和时长沿用调用方提供的 CMTime。

[宿主夹具](../../hackios-xnu-kernel/tools/tests/iris-hfi-wire.fixture.c#L911)检查实际 HFI 包，要求在输出口启动前依次写入码率控制模式、目标码率和峰值，码率端口为 1，两个 U32 载荷与请求相符。另取连续两帧的 RAW 包检查时间戳，首帧始终为 0，第二帧能区分微秒和纳秒。逐项回放修改前的实现，4 和 20 Mb/s 用例均能检出对应问题。修改后 `test-iris-hfi-wire.py` 的 242 个常规用例和 24 个诊断用例全部成功。

### 10.6 纳秒时间戳实测（W6G-3）

保留 W6G-2 的初始码率和 CBR 峰值，只改编码 RAW 包的时间单位。`docs/analysis/local/w6g-ns/17m-hfi.log` 记录三次会话，每次均向端口 1 下发目标码率和峰值，前三帧的 `timestamp_ns` 与 §10.5 相符。对应的 `{4m,17m,20m}.{log,h264}` 均选择 Iris 硬编。三组 1920×1080 视频均送入、回调和独立解码 90 帧，关键帧在 0 和 30，错误数为 0。

| 请求 Mb/s | 总字节数 | 最后 30 帧 B | 实测 Mb/s | 渐变 Y dB | 动态细节 Y dB | 色度 dB | 切片初始 QP 范围 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 4 | 1,238,484 | 368,023 | 3.303 | 56.35 | 31.93 | 50.08 | 25～37 |
| 17 | 6,477,876 | 2,146,539 | 17.274 | 59.33 | 34.07 | 52.29 | 24～28 |
| 20 | 6,862,746 | 2,235,415 | 18.301 | 59.95 | 34.16 | 53.26 | 22～28 |

按 §10.3 的方法统计，三档共 2,138,400 个完整宏块均未达到 QP 48。用 `ffprobe -show_entries packet=data_hash -show_data_hash sha256` 比较 W6G-2 和 W6G-3，4 和 20 Mb/s 两档都是前三帧完全相同，从序号 3 开始变化。只看驱动打印的前三帧字节数会漏掉这次修复的效果。

上述结果确认了编码器的码率响应和合成图画质改善。17 Mb/s 是参照系统配置手动指定的测试档位。系统相机实际传入的目标值、保存后画面与预览的对照，以及原用户场景中的细节损失仍需单独核对。

### 10.7 MOV 封装与独立回放对照

将 W6G-3 的三份合成 H.264 码流分别按 30 fps 封装成无音轨 MOV。`ffprobe` 均读到单一 1920×1080 视频轨、90 帧、3 秒。FFmpeg 分别解码裸流与 MOV，三档共 270 帧的 YUV 哈希逐帧一致。

另用 macOS `AVAssetReaderTrackOutput` 读取 MOV，按展示时间逐帧核对 NV12 的有效行。各档 279,936,000 个亮度与色度样本均与 FFmpeg 解码原始裸流的结果相同，最大绝对差为 0。复核程序保存在本地 `docs/analysis/local/w6g-checks/read.m`。该对照使用测试视频，未使用手机相册或个人素材。

复测时用 `ffmpeg -r 30 -i "$stream" -map 0:v:0 -an -c:v copy "$work/sample.mov"` 封装，分别对两份输入运行 `ffmpeg -i "$input" -map 0:v:0 -pix_fmt yuv420p -f framehash -`。按帧序比较输出的最后一列，时间戳和文件头单独核对。

## 11. RAW10 到 1080p 的空间细节与处理时间（W7，2026-12-27）

### 11.1 取景范围与采样位置

§10.1 记录的是用户态 `36627b4` 的采样方式。编码前已经丢失的细节无法靠提高码率恢复。用同一幅合成 RAW10 条纹图输入前后摄的处理函数，旧版输出中最强的条纹频率低于输入频率，新版两路都保留了输入的主频。该结果只覆盖软件处理，镜头和传感器的实际解析力需要另测。

| 1 倍变焦、16:9 | RAW10 输入与行跨度 | 有效取景范围，坐标以感光点计 | 旧版 RGB 采样数 |
| --- | --- | --- | --- |
| 后摄 mode 24 | 2560×1920，RGGB，3200 B | 从 (0, 240) 取 2560×1440 | 1280×720 |
| 前摄 mode 4 | 2592×1458，BGGR，3248 B | 从 (0, 0) 取 2592×1458 | 1296×729 |

[视频 ISP](../../hackios-xnu-userland/userland/src/services/camera_isp_video.inc) 将输出像素中心映射到上述取景范围，保留两种位置的绿色采样，在红、蓝位置沿变化较小的方向补绿，再插值 R−G 和 B−G。颜色矩阵与色调曲线作用在重建后的 RGB 上。当裁剪区的 Bayer 单元数在两个方向都足够时，仍可直接按单元取样，例如这两路的 1 倍 1280×720 输出。

[预览和录像](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc#L126)按各自缓冲区的尺寸处理。同一帧只有格式、宽高均相同的动态输出才[复用画面](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc#L673)。[H.264 编码插件](../../hackios-xnu-userland/userland/src/inject/videotoolbox_avc.mm#L587)校验输入尺寸，必要时转换像素范围。验证细节应比较编码前的亮度平面与解码结果，编码尺寸和平均码率分别用于核对格式与码率控制。

§10.2 中的系统相机 High 预设指向 1080p30。[验证应用](../../hackios-xnu-userland/userland/src/tests/camera_movie/Record.m#L105)明确请求后摄广角、1 倍、1920×1080、30 fps 和 H.264，未指定传感器模式、输出池像素格式或码率。两者经 [cameracaptured 设备提供方](../../hackios-xnu-userland/userland/src/inject/inject_media.c#L846)进入同一套渲染函数。只有服务收到相同的取景和输出请求时，才能按同一采样路径比较。以 16:9 后摄为例，1 倍时每个输出像素横竖各跨 4/3 个感光点，2 倍时中心区域只剩 1280×720，需要放大。

非 BGRA 静态照片单独调用[逐像素去马赛克与缩放](../../hackios-xnu-userland/userland/src/services/camera_isp.c#L851)。后摄 4:3 取景可用 2560×1920 个感光点，保存 4032×3024 的主图仍需放大。[历史拍照记录](2026-12-01-rca-g28-camera-gpu-tail.md)还有多种缩放尺寸，仅凭去重后的尺寸日志无法判断哪次转换生成主图。核对保存链路时应按同次拍摄区分主图和缩略图，并分别记录裁剪区域、像素方向及显示变换。

### 11.2 合成 RAW10 分辨率验收

[宿主回归](../../hackios-xnu-userland/tools/tests/test-camera-isp-resolution.py)对每个感光点独立生成 RAW10 值，黑电平取 64，使用 `isp_init` 初值，直接调用 `isp_render_nv12_color`。横向与纵向的灰度正弦均为每 8 个输出像素 3 个周期。720 像素的测量窗口包含 270 个周期，旧版半宽网格的混叠频率分别对应后摄 210 个、前摄 216 个周期。

表中响应为输出亮度在输入频率上的同相分量，混叠为折叠频率处的幅值，两者均除以理想 sRGB 灰度图的基频幅度。每行覆盖水平和垂直、奇偶像素及正向和旋转 180°，共 8 组。测试要求响应至少为 1/3 且大于混叠，绝对相移小于 0.25 个输出像素。该判据用于区分真实条纹与错误条纹被锐化的情况。

| 输出 | 旧版响应 | 旧版混叠 | 新版响应 | 新版混叠 |
| --- | ---: | ---: | ---: | ---: |
| 后摄 420v，BT.709 | 0.180～0.182 | 0.302～0.308 | 0.490 | 0.044 |
| 前摄 420v，BT.709 | 0.197～0.202 | 0.315～0.319 | 0.479 | 0.004 |
| 后摄 420f，BT.601 | 0.181～0.187 | 0.310～0.311 | 0.488 | 0.046 |
| 前摄 420f，BT.601 | 0.197～0.203 | 0.319～0.320 | 0.481 | 0.004 |

旧版 32 组全部失败，新版 32 组全部成功，最大绝对相移为 0.003 像素。另从 NV12 有效行直接计算频谱，新版两路横竖主峰均为 270 个周期。灰阶斜坡中间 928 个像素没有反向跳变，420v 和 420f 分别测得 187 和 218 个亮度码值。相对独立计算的灰阶，亮度最大误差为 1 个码值，中性 Cb、Cr 及红绿蓝色块的最大误差为 0。

另做 64 次独立对照，全部运行同一条视频处理路径。旧版原图和人为锐化后的 16 次测试均失败。锐化将 420v 的正确频率响应提高到 0.486～0.544，混叠也升至 0.681～0.737。新版正常输入的 8 次测试均成功，故意引入的 40 次错误全部检出。

| 新版负面对照 | 420f | 420v |
| --- | ---: | ---: |
| 奇数行或列复制前一行或列，最大绝对相移（像素） | 1.001 | 1.002 |
| 错用 Bayer 排列，原色最大误差（码值） | 214 | 204 |
| 旋转方向与预期相反，原色最大误差（码值） | 157 | 144 |
| 交换 BT.601 与 BT.709，原色最大误差（码值） | 32 | 28 |

实际调用 `render_piece` 对比单段与 24 段并行输出。两颗传感器分别按正向与旋转 180° 运行 1080p 420v、1080p 420f、1.5 倍 1080p BGRA、1608×1206 420f 和 720p 420v。20 组有效区逐字节一致，逐行额外留出的 64 字节均未改写。

另用每 3 个感光点重复一次的中性明暗条纹检查画面边界。部分相位在最外一行或一列出现色度偏差，最大为 15 个码值，内区未测得偏差。该结果只覆盖合成条纹，尚无相同实景的测量。见本地 `docs/analysis/local/w7-isp-checks/bounds.log`。

### 11.3 处理时间与内存

在 30 核 Apple M5 Ultra 上使用 Apple Clang 21 和 `-O2`。基线为用户态 `36627b4`，新版采用 358 行的 `camera_isp_video.inc`（Git 对象 `7af3eb51f879`），用 pthread 析构函数在线程退出时回收工作区。每组独立进程，预热 12 帧后取 60 帧，p50 和 p95 分别取排序后第 30 和第 57 个样本。每帧运行测光、白平衡、调色和曝光，用实际模组配置和调色表把同一幅合成 RAW10 渲染为 1920×1080 的 420v，再复制到两个同规格缓冲区。

下表为生产调度下每帧 24 段的墙钟时间，单位为毫秒，按 p50 / p95 列出。各阶段和总耗时分别统计。

| 测量项 | 后摄旧版 | 后摄新版 | 前摄旧版 | 前摄新版 |
| --- | ---: | ---: | ---: | ---: |
| 测光与白平衡 | 0.754 / 0.869 | 0.678 / 0.717 | 0.573 / 0.664 | 0.559 / 0.583 |
| 渲染 | 0.589 / 0.798 | 0.473 / 0.506 | 0.582 / 0.671 | 0.497 / 0.862 |
| 两次复制 | 0.088 / 0.103 | 0.083 / 0.092 | 0.089 / 0.119 | 0.086 / 0.092 |
| 总耗时 | 1.456 / 1.716 | 1.239 / 1.293 | 1.255 / 1.399 | 1.136 / 1.534 |

新版单段渲染 p50 为后摄 4.488 ms、前摄 4.823 ms。分成 24 段后，测光与白平衡的中位耗时最长，前摄渲染的 p95 仍高于测光与白平衡。保持 24 段但只用 4 个并发任务，总耗时 p95 分别为 2.231 ms 和 2.229 ms。若真机也在测光阶段耗时最长，优先核对 [isp_measure](../../hackios-xnu-userland/userland/src/services/camera_isp.c#L150) 的镜头阴影插值和对数统计。

每个工作线程为后摄申请的临时空间从 69,120 B 增至 96,776 B，前摄从 69,696 B 增至 97,224 B，新版两项均含记录容量用的 8 B。新版 24 段调度时，后摄和前摄进程峰值驻留内存分别为 28,164,096 B 和 26,918,912 B，包含 RAW 输入、三份输出、运行库和线程。与更改回收方式前的 333 行版本（`6853d104ca68`）相比，12 组末帧的亮度及色度有效区摘要全部一致。

故障注入时，后摄 1080p 首次申请 96,776 B 失败，[两个渲染入口](../../hackios-xnu-userland/userland/src/services/camera_isp.c#L724)直接返回，BGRA、Y、UV 均未写入。[交付函数](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc#L683)没有收到失败状态，仍可能交付含旧像素的缓冲区。此项使用宿主强制分配失败，真机触发频率未知。复现输入和结果见本地 `oom.c` 与 `tls-oom.log`。

两版分别测 1、4、8、24 段，另测 24 段限制为 4 或 8 个并发任务。按版本和摄像头分别核对，各组末帧三份输出及不同并发配置的像素摘要一致。1,440 帧均在 30 fps 对应的 33.33 ms 内完成。计时未包括传感器等待、对焦、输出池争用、下游回调和编码，K90 的实际帧间隔需用录像时间戳核对。

### 11.4 短片验收与复测

[录像统计](../../hackios-xnu-userland/userland/src/tests/camera_movie/Report.m)检查一条 H.264 视频轨、零音轨、1920×1080 编码与解码尺寸和 4±0.5 秒时长，允许附属元数据轨。AVAssetReader 请求 420v 解码输出，这一格式只用于读回。统计使用实际解码帧的 PTS，帧率为帧间隔数除以首尾 PTS 之差，平均码率使用视频样本总字节数和视频轨时长。低于 30 fps 或最大间隔超过 50 ms 时提示。相邻像素亮度差只描述画面边缘，空间细节按 §11.2 验收。

[合成短片测试](../../hackios-xnu-userland/tools/tests/test-camera-movie-report.py)覆盖 10 组输入。带 `mebx` 的 4 秒片解出 120 帧，最大间隔 33.33 ms。带 90° 显示变换且去掉一帧的短片解出 119 帧，实测 29.75 fps，最大间隔 66.67 ms。10 fps 片解出 40 帧，最大间隔 100.00 ms。带音轨、720p、全黑、过短、编码不符、空文件和截断样本均给出失败原因。

从工作区根目录运行 `python3 -B hackios-xnu-userland/tools/tests/test-camera-isp-resolution.py` 和 `python3 -B hackios-xnu-userland/tools/tests/test-camera-movie-report.py`。后者需要 macOS、FFmpeg 和 ffprobe。以下命令使用本机忽略目录里的复测程序和模组资料。`old.log`、`new.log`、`new-tls.log` 分别保存基线、333 行版和 358 行版数据。复测命令中的 `new` 读取当前工作树，`--compare` 仅核对各组末帧的像素摘要。

```sh
b=docs/analysis/local/w7-isp-bench
.venv/bin/python3 -B "$b/check-levels.py"
python3 -B "$b/controls.py"
python3 -B "$b/slices.py"
python3 -B "$b/bench.py" old
python3 -B "$b/bench.py" new --compare "$b/new.log"
```

### 11.5 K90 后摄实录对照

两次都用同一台 K90，保持后摄广角 1 倍，运行同一份[前台录像程序](../../hackios-xnu-userland/userland/src/tests/camera_movie/Record.m)。程序只申请相机许可。用 `AVCaptureSessionPreset1920x1080` 和 `AVCaptureMovieFileOutput` 录制 4 秒 H.264 视频，目标 30 fps。录像结束后停止采集，由 `AVAssetReader` 在机内逐帧解码，随后删除临时 MOV。全程没有音轨，也未写入相册。

| 检查项 | A，编码修复后、旧采样 | B，原始相位采样 |
|---|---:|---:|
| 录制尺寸与解码尺寸 | 1920×1080 | 1920×1080 |
| 视频时长 | 4.002 秒 | 4.003 秒 |
| 解码帧数 | 120 | 120 |
| 实测帧率 | 29.97 fps | 29.96 fps |
| 视频轨平均码率 | 14.609 Mb/s | 14.471 Mb/s |
| 最大展示时间间隔 | 41.67 ms | 38.33 ms |
| 亮度均值 | 124.12 | 124.07 |
| 横纵相邻像素的亮度平均绝对差 | 1.16 | 1.31 |

A 使用 W6G-3 内核 `87e1c498fd4b`，B 使用 W7 内核 `173e3f30fc79` 和相机库 `ae09076cdcfd`。两次保留相同的 CPU 频率上限。B 还包含独立的音频和显示诊断改动。原始统计画面见本地 `docs/analysis/local/w7-camera-test/A-report.png` 和 `B-report.png`。

实拍能验证两版均可完成录制、停流和解码。邻像素差也受传感器噪声、对焦和场景变化影响，区分真实高频与混叠以 §11.2 的已知 RAW10 条纹为准。现场使用测试应用，系统相机的音视频同步、前后摄切换及个人相册回放单独验收。

### 11.6 增量编译和发布包校验

用户态 `6f131ca` 修正了 [Clang 依赖文件中的转义空格](../../hackios-xnu-userland/userland/compile_targets.py)。同样的媒体库在含空格的路径中原先只记录 3 个输入，修改 `camera_isp_video.inc` 后仍命中旧缓存。现在普通路径和含空格路径均记录 19 个输入，单独修改该文件会重新编译。命令摘要保留参数边界，旧版缓存首次使用时自动重建。

[打包脚本](../../tools/k90auto/package_video.py)和[发布校验](../../tools/release/build-release.py)共用相机、VideoToolbox 和 H264H7 的输入清单，分别核对三个产物和各自的源码、头文件与内嵌实现。逐项模拟缺失、替换和无效摘要时，150 组异常输入均被拒绝，详见本地 `docs/analysis/local/w7-external-review/verify.log`。

按发布配置另行组装的测试根卷为 38,400,000 B，SHA-256 为 `8452729cb1c9dc3ae5edae172615aeeaebdac2469e7bccbdf9a31d2733b4c539`。已复核登记的 160 份输入和控制应用资源。其相机库与 §11.5 的 B 组相同，整卷未上机。

### 11.7 画面边界色度与低内存回退修复（M22，2026-12-28）

§11.2 记录的 3 像素周期中性条纹在最外一行与最外一列出现最大 15 码值色度偏差，根因为 `video_raw()` 的边界镜像复制使最外侧红蓝格点满足 `mid[-1] == mid[1]`、`mid[w] == mid[w - 2]` 或 `above == below`，水平／垂直一阶同色梯度坍缩为 0，与另一方向打平后强制取横纵均值并产生虚假色差。在 `camera_isp_video.inc` 中，对 `y == 0`／`y == height - 1` 传入同相位内侧绿行（`y = 3` 或 `height - 4`，复用现有 5 行环槽不增加缓存驱逐）计算垂直同色梯度，并对 `x == 0`／`x == width - 1` 的红蓝格点使用最近内侧同色绿对计算水平梯度，保持插值方向与饱和红黑边缘不变。

同步修复 §11.3 记录的低内存静默返回问题：`video_init()` 在 `video_storage()` 分配失败时回退调用 `pipe_init()` 并保持 `v->map == NULL`，由 `render_line()` 零分配 Bayer 单元路径完整渲染当前帧（同时在 `camera_isp.c` 夹紧 `cx < cells_w` 与 `cy < cells_h`），避免交付未写入的旧像素缓冲区。扩展 `test-camera-isp-resolution.py` 覆盖前后摄 12 组 3 像素周期边界条纹、外缘饱和红黑边及强制 `malloc` 失败的 NV12／BGRA 完整写入校验，全部 18 组边界条纹最大色度误差降至 0，9 项相机宿主单测（ASan+UBSan）与 iPhoneOS `arm64e` `-Wall -Wextra -Werror` 编译通过。
