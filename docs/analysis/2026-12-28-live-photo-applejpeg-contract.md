# Live Photo（M10）23G90 AppleJPEGDriver 契约与架构设计（2026-12-28）

本文记录 iOS 26.6.2（23G90，`V57`）`CMPhoto.framework`、`VideoToolbox.framework`、`JPEGH1.videoencoder`、`JPEGH1.videodecoder` 与 `AppleJPEG.framework` 的共享缓存反汇编结论，并给出实况照片（Live Photo）中转 JPEG 编码的原生实现契约。背景阻塞链见 [Wave 3 相机录像与实况审计 §4–§5](2026-12-27-wave3-camera-video-and-live-photo-audit.md#4-实况照片live-photo23g90-可行性与阻塞分析)。

## 1. 两条原生路径对比与选型结论

反汇编确认 `CMPhoto` `isHWJPEGAvailable`（`0x1a7367964`）依次探测 `AppleJPEGDriver` IOKit 服务与 `VTParavirtualizedJPEGSessionCreate`（`0x19066bc38`）：

- **排除 `VTParavirtualizedJPEGSessionCreate`**：`0x19066bc38` 向虚拟化宿主发送 `'jcap'`（`0x6a636170`）XPC 消息，仅适用于 Apple Virtualization.framework 虚拟机客户机。
- **选定 `AppleJPEGDriver` IOKit 服务 + `/dev/annibale-jpeg` 用户态桥接**：`CMPhoto`（`0x1a73679d4`）、`JPEGH1.videoencoder`（`0x2a0cc49bc`）、`JPEGH1.videodecoder`（`0x2a05efb98`）与 `ImageIO` 均通过 `IOServiceGetMatchingService("AppleJPEGDriver")` 探测硬件 JPEG。内核层仅保留纯 IOKit 队列与 `IOSurfaceID` 传递（不放编解码器、不解析外部 JPEG 码流），通过 `ANNIBALE_BOOT_DEFAULTS` 默认开启 `apple_jpeg=1`，命令行传入 `apple_jpeg=0` 或 `boot_defaults=0` 可关闭。
- **双工安全边界（解码同源承接）**：一旦全局注册 `AppleJPEGDriver`，系统解码链路也会调用 `selector 1`；若 `selector 1` 仅返回 `kIOReturnUnsupported`，`JPEGH1.videodecoder` 接管 `'jpeg'` 会话后会出现首帧失败风险。因此由 root 用户态服务同时承接编码（`selector 3`／`4`）与解码（`selector 1`，直接调用 23G90 共享缓存自带的 `AppleJPEG.framework` `applejpeg_decode_*`）。

## 2. 23G90 AppleJPEGDriver IOKit 契约

### 2.1 服务发现与属性（`0x1a73679d4`）

`CMPhoto` 打开 `AppleJPEGDriver` 时读取整型属性 `AppleJPEGNumCores`（`>= 2` 时建信号量，`< 2` 时串行互斥），并按需查询布尔属性 `AppleJPEGSupportsAppleInterchangeFormats`、`AppleJPEGSupportsMissingEOI`、`AppleJPEGSupportsRSTLogging`、`AppleJPEGSupports12BitsFormat` 与多瓦片标志（均置 `false` 可避免触发专有格式与多瓦片分支）。

### 2.2 外部方法选择器与结构体布局

`CMPhoto` 全库共 5 处 `IOConnectCallStructMethod` 调用：

| 选择器 | 输入／输出字节 | 用途 | 调用点 |
|---|---:|---|---|
| `1` | `0x58` / `0x58` | 标准 JPEG 解码 | `0x1a73d58c0` <- `0x1a73c3280` |
| `3` | `0x58` / `0x58` | 标准 JPEG 编码 | `0x1a73d5b78` <- `0x1a73d5934` <- `0x1a73e76f8` |
| `4` | `0x1000` / `0x1000` | 自定义 8 位量化表／多瓦片编码 | `0x1a73d5b30` <- `0x1a73d5934` <- `0x1a73e76f8` |
| `6` | `0xda0` / `0xda0` | 23G90 主路径 16 位量化表编码（`SpringBoard`／`CMPhoto`） | `0x1a73d5c80` <- `0x1a73e3244` / `0x1a7456d88` |
| `7` | `0xda0` / `0xda0` | 扩展解码（支持同步裁剪；偏移 `+0x30` 异步条带回调非零时回退） | `0x1a7371864` <- `0x1a73717fc` / `0x1a7370fe0` |

编码输入与输出结构体 `struct applejpeg_params`（`0x58` 字节）及 `struct applejpeg_encode_ext`（`0x1000` 字节）定义于 [annibale_jpeg.h](../../hackios-xnu-kernel/xnu/files/bsd/sys/annibale_jpeg.h)，经 `_Static_assert` 锁定精确偏移：

| 偏移 | 类型 | 字段 | 23G90 `CMPhoto` 语义 |
|---|---|---|---|
| `+0x00` / `+0x04` | `uint32_t` | `src_surface_id` / `src_alloc_size` | `IOSurfaceGetID(src)` / `IOSurfaceGetAllocSize(src)`（支持 `'420f'`、`'420v'`、`'BGRA'`、`'L008'`） |
| `+0x08` / `+0x0c` | `uint32_t` | `dst_surface_id` / `dst_alloc_size` | 目标 JPEG 输出表面 ID 与容量 |
| `+0x10` | `uint32_t` | `encoded_size` | 编码输出字节数；`0x1a73e77a8` 仅从此偏移读回码流长度 |
| `+0x14` / `+0x18` | `uint32_t` | `width` / `height` | 有效宽高（像素） |
| `+0x1c` | `uint32_t` | `quality` | 0..6 档位，低 16 位为 9 时高 16 位为实际档位（`0x1a73e7414`） |
| `+0x20` | `uint32_t` | `flags` | `0x08` 表示 selector 4 携带自定义量化表（`0x1a73d5b04`） |
| `+0x24` / `+0x28` | `uint32_t` | `crop_x` / `crop_y` | 可选裁剪原点（来自 `CGRect.origin`，`0x1a73e6cb4`） |
| `+0x2c` | `uint32_t` | `subsampling` | `0` = 4:2:0、`1` = 4:2:2、`2` = 4:4:4、`4` = 4:0:0 |
| `+0x54` | `uint32_t` | `version` | 编码固定为 `1`（`0x1a73e76a4`） |
| `+0x58`（sel 4） | `uint32_t` | `multi_tile` | 多瓦片标记（`0x1a73d5b0c`） |
| `+0x5c` / `+0x9c`（sel 4） | `uint8_t[64]` | `luma_qtable` / `chroma_qtable` | 8×8 自然行优先顺序 8 位量化矩阵（实测 `0x1a74cf394` 确认非之字形） |
| `+0x5c` / `+0xdc`（sel 6） | `uint16_t[64]` | `luma_qtable16` / `chroma_qtable16` | 8×8 自然行优先顺序 16 位量化矩阵（`0x1a7456e58` 零扩展；8 位基线仅接受 `1..255`） |
| `+0x5c` / `+0x60..+0x6c`（sel 7） | `uint32_t` | `crop_enabled` / `crop_{x,y,w,h}` | 可选解码裁剪矩形（`0x1a73717c8`）；偏移 `+0x30` 异步条带非零返回 `UNSUPPORTED` |

输出缓冲不足时返回 `kIOReturnNoSpace`（`0xe00002e8`），`CMPhoto`（`0x1a73e7734..0x1a73e7768`）自动逐档降低质量重试。

## 3. 已落地组件与上机验收步骤

- **内核 ABI 与字符桥**：[annibale_jpeg.h](../../hackios-xnu-kernel/xnu/files/bsd/sys/annibale_jpeg.h) 定义 `0x58`/`0x1000`/`0xda0` 结构体与校验函数；[annibale_jpeg_dev.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_jpeg_dev.inc) 在 `apple_jpeg=1` 时注册 root `0600` 设备 `/dev/annibale-jpeg`（`ANNIBALE_BOOT_DEFAULTS` 默认启用，`apple_jpeg=0` 关闭）。
- **IOKit 驱动发布**：[MiniAppleJPEG.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleJPEG.cpp) 随 `apple_jpeg=1` 发布 `AppleJPEGDriver`，持有 `MiniIOSurface` 引用并完成 `Drawn` 同步与 `seed` 递增。
- **用户态守护与按需退出**：[annibale_jpegd.c](../../hackios-xnu-userland/userland/src/services/annibale_jpegd.c) 与 [com.annibale.jpegd.plist](../../hackios-xnu-userland/userland/com.annibale.jpegd.plist) 在 `apple_jpeg=0` 遇 `ENOENT` 时立即返回 `0` 退出；在 `apple_jpeg=1` 下阻塞等待作业并经 `IOSurfaceLookup` 映射表面。
- **双工编解码模块**：编码走 [annibale_jpeg_codec.inc](../../hackios-xnu-userland/userland/src/services/annibale_jpeg_codec.inc)（纯整数 Q13 8×8 DCT + ITU-T T.81 Annex K），解码走 [annibale_jpeg_decode.inc](../../hackios-xnu-userland/userland/src/services/annibale_jpeg_decode.inc)（调用 23G90 共享缓存 `AppleJPEG.framework`）。
- **宿主回归**：[test-annibale-jpeg-dev.py](../../hackios-xnu-kernel/tools/tests/test-annibale-jpeg-dev.py) 验证权限、单工 `EBUSY`、只读统计、超时与断连唤醒；[test-applejpeg-contract.py](../../hackios-xnu-userland/tools/tests/test-applejpeg-contract.py) 校验双仓头文件一致性、入参拒绝与 1080p 编码，并经 `ImageIO` 与 `AppleJPEG.framework` 解码回环核对 PSNR。
- **Wave 19–21 真机实测**：Wave 19 实测 `apple_jpeg=0` 默认零常驻进程、`apple_jpeg=1` 桥接上线零崩溃并捕获 `SpringBoard[30]` 调用 `selector 6`（`0xda0`）；Wave 20 合入 `selector 6`/`7` 后零 `unsupported` 报错，相机拍摄 `4032x3024` 时 `annibale-jpegd[38]` 触及默认 6 MB 高水位被终止；Wave 21 在 `package_jetsam.py` 与 `build.sh` 将 `com.annibale.jpegd` 写入 `Version4.Daemon.Override`（`256 MB`、`JetsamPriority=140`，匹配 23G90 `/sbin/launchd` `0x10000df54..0x10000dfd4` 覆盖优先级），实测开机后 `enc_ok=2`、两张 `4032x3024` 拍照后升至 `enc_ok=12`、`worker=1`、零错误、零超时、零 Jetsam 终止。

## 4. Wave 22 实况照片全链路审计与真机验收

核查 Wave 21 诊断日志确认相机仅启用了 `VideoOutputsEnabled = { PrimaryScaler = 1; StillImage = 1; }`，`enc_ok=2 -> 12` 属于常规静态拍照的缩略图与预览编码，实况管线尚未激活，原因及 23G90 `CMCapture` 完整闭环如下：

- **V57 `IrisSupported` 恢复**：`mkcameraresources.py` 原先静态禁用 `IrisSupported`，使 `AVCapturePhotoOutput.isLivePhotoCaptureSupported` 返回 `NO`；现已在 V57 恢复 `IrisSupported = True`，同时继续关闭 `ZeroShutterLagSupported` 与 `IrisVideoStabilizationSupported`。
- **禁用 `livePhotoVitalityScoringSupported`**：V57 `AVCaptureDeviceCommonSettings` 默认启用该项，会在 `FigCaptureMovieFileSinkTailPipeline`（`0x1aed3f860..0x1aed3f8a4`）拉起 `motionAnalysisInferenceNode`（`BWVideoProcessingInferenceAdapter` `0x1aea06150` -> `MediaAnalysis.framework` `VCPCaptureAnalysisSession`）；已在 `mkcameraresources.py` 将其置为 `False`。
- **按 `AppleJPEGDriver` 运行时门控**：为保证默认 `apple_jpeg=0` 下不触发 `BWIntermediateJPEGCompressor` `-16994` 导致静态快门停滞，[media_video_caps.inc](../../hackios-xnu-userland/userland/src/inject/media_video_caps.inc) 在 `FigCaptureSourceBacking` 初始化时探测 `AppleJPEGDriver`；缺失时将各 `FigCaptureSourceFormat`（含嵌套子格式）的 `_formatDictionary[@"IrisSupported"]` 对齐为 `False`，存在时原生放行。
- **中转解码与选择器 7 尺寸回填**：反汇编确认实况中转解码节点 `BWPhotoDecompressor`（`0x1aed3b23c..0x1aed3b8d0`）以 `AccelerationMode = 2`（硬件）调用 `AppleJPEGDriver` 解码，且 `CMPhoto`（`0x1a737180c`/`0x1a737181c`）从输出 `+0x14`/`+0x18` 读回解码宽高。[annibale_jpegd.c](../../hackios-xnu-userland/userland/src/services/annibale_jpegd.c) 已补齐宽高回填，[test-applejpeg-contract.py](../../hackios-xnu-userland/tools/tests/test-applejpeg-contract.py) 增补了 `1440x1080` `'420f'` 实况中转编解码回环测试。

### 4.1 后续真机实况拍照与相册回放验收命令

在 K90 使用含本批用户态改动的载荷并以 `apple_jpeg=1` 启动后，执行单轮有界验收（拍完即退出相机，禁止空载长开传感器）：

```sh
# 1) 确认 AppleJPEGDriver 与守护进程在线
/annibale/bin/annibale-jpegd --stats

# 2) 打开系统相机（照片模式，确认右上角实况图标开启），等待 3s 缓冲后快门拍摄 1 张，立即回桌面
python3 tools/k90auto/ui.py launch com.apple.camera
sleep 4
python3 tools/k90auto/ui.py tap 585 2150
sleep 3
python3 tools/k90auto/ui.py home

# 3) 检查相册最新资产是否同时生成 HEIC 与伴随 .MOV（avc1 轨），并核对编解码计数
/annibale/bin/annibale-jpegd --stats
# 预期: apple_jpeg=1 worker=1 enc_ok>2 dec_ok>0 enc_err=0 dec_err=0 timeouts=0
# 检查 /var/mobile/Media/DCIM/100APPLE/ 下最新一组同编号 .HEIC + .MOV（非零视频轨）
# 随后在 Photos.app 打开该实况照片长按回放，确认伴随视频平滑播放且无进程重启。
```

## 5. Wave 23 真机实况验证与 1920x1440 硬件编码收口

Wave 23 Round 1 在 K90 上以 `apple_jpeg=1` 拍摄两张实况照片，完整编解码与落盘链路全部通过：

- **双工编解码与零错误**：拍照后 `annibale-jpegd --stats` 为 `apple_jpeg=1 worker=1 enc_ok=210 enc_nospace=38 enc_err=0 dec_ok=31 dec_err=0 timeouts=0`，零 Jetsam 终止，`/private/var/mobile/Media/DCIM/100APPLE/` 生成两组配对实况资产 `IMG_0402.HEIC`（`528,965 B`）+ `IMG_0402D.MOV`（`173,576 B`）与 `IMG_0403.HEIC`（`530,146 B`）+ `IMG_0403D.MOV`（`240,752 B`），`Photos.app` 流畅打开（`87/120 FPS`）。
- **`enc_nospace=38` 原因确认**：`BWIntermediateJPEGCompressor`（`0x1aed22170..0x1aed22278`）以 `QualityControllerType = 10`（`ByteBudget`）与 4 倍压缩率约束输出表面尺寸；当高细节帧首轮量化超出字节预算时返回 `kIOReturnNoSpace`（`0xe00002e8`），`CMPhoto`（`0x1a73e3290` / `0x1a73e7734`）自动提高量化步长重试并全部成功（`enc_err=0`），属于正常码率控制行为。
- **4:3 实况伴随视频 `1920x1440` 硬件 AVC 放行**：Wave 23 日志捕获 `annibale-avc: start failed codec=avc1 size=1920x1440 err=-12902 detail=iris-dims`，源于 `IRIS_AVC_MAX_PIXELS`（`1920 * 1080`）与 `annibale_iris_budget.inc` 宏块上限（`8,160`）低于 `1920x1440`（`2,764,800` 像素、`10,800` 宏块）。
- **Iris DMA 预算核验**：`iris_encoder_sizes()` 在 `1920x1440` 与竖屏 `1440x1920` 下内部 DMA 总占用约 `42.8 MB`（远低于 `IRIS_IOVA_SESSION_STRIDE` `96 MB`）、输入 RAW 约 `4.25 MB`（低于 `48 MB`），现已将 `IRIS_AVC_MAX_PIXELS` 提升至 `1920 * 1440`、编码器 `max_mbpf` 提升至 `10,800`，同时继续拒绝 `1920x1920` 与 4K。
- **默认开启 `apple_jpeg=1`**：`annibale-jpegd` 仅链接 `CoreFoundation`/`IOSurface`（`AppleJPEG.framework` 按需 `dlopen`），空闲阻塞在 `msleep` 无 CPU 唤醒与持久帧缓冲，已在 `annibale_boot_defaults.h` 加入 `apple_jpeg=1` 实现常规 K90 启动默认开启实况照片；`boot_defaults=0` 与命令行 `apple_jpeg=0` 仍可完整关闭。

## 6. Wave 24～25 默认启动与 1920x1440 硬编验收

- **Wave 24 K90 默认实况验收（`35835d26`/`ad868bd`）**：以默认 `apple_jpeg=1` 启动后拍摄实况照片，零 `annibale-avc: start failed ... detail=iris-dims` 拒绝，生成成对 `.HEIC` 与 `2.03 MB` `1920x1440` 硬件 Iris AVC 伴随 `.MOV`，`enc_err=0`、`dec_err=0`、`timeouts=0`。
- **Wave 25 K90 C 默认值复核（`c6f9206f`/`145bc8e`）**：无显式 `apple_jpeg=` 启动参数下常规开机，`annibale-jpegd --stats` 自动报告 `apple_jpeg=1 worker=1 enc_ok=2 enc_nospace=0 enc_err=0 dec_ok=0 dec_err=0 timeouts=0`，`M10 (#121)` 实况照片主线已归档至[多媒体待办 §3](../backlog/multimedia.md#3-已解决归档)。
