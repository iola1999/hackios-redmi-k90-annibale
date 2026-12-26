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

当前阶段先保持 `mkcameraresources.py` 与既有配置不强行开启实况照片，待 `#34` 1080p30 硬件 `avc1` 录像真机验收通过，并由项目负责人确定方案 A 或方案 B 后再立项实施。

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
