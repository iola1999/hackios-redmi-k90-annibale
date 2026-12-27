# Live Photo（M10）23G90 AppleJPEGDriver 契约与架构设计（2026-12-28）

本文记录 iOS 26.6.2（23G90，`V57`）`CMPhoto.framework`、`VideoToolbox.framework`、`JPEGH1.videoencoder`、`JPEGH1.videodecoder` 与 `AppleJPEG.framework` 的共享缓存反汇编结论，并给出实况照片（Live Photo）中转 JPEG 编码的原生实现契约。背景阻塞链见 [Wave 3 相机录像与实况审计 §4–§5](2026-12-27-wave3-camera-video-and-live-photo-audit.md#4-实况照片live-photo23g90-可行性与阻塞分析)。

## 1. 两条原生路径对比与选型结论

反汇编确认 `CMPhoto` `isHWJPEGAvailable`（`0x1a7367964`）依次探测 `AppleJPEGDriver` IOKit 服务与 `VTParavirtualizedJPEGSessionCreate`（`0x19066bc38`）：

- **排除 `VTParavirtualizedJPEGSessionCreate`**：`0x19066bc38` 向虚拟化宿主发送 `'jcap'`（`0x6a636170`）XPC 消息，仅适用于 Apple Virtualization.framework 虚拟机客户机。
- **选定 `AppleJPEGDriver` IOKit 服务 + `/dev/annibale-jpeg` 用户态桥接**：`CMPhoto`（`0x1a73679d4`）、`JPEGH1.videoencoder`（`0x2a0cc49bc`）、`JPEGH1.videodecoder`（`0x2a05efb98`）与 `ImageIO` 均通过 `IOServiceGetMatchingService("AppleJPEGDriver")` 探测硬件 JPEG。内核层仅保留纯 IOKit 队列与 `IOSurfaceID` 传递（不放编解码器、不解析外部 JPEG 码流），并默认以 `apple_jpeg=0` 关闭，验收时按启动参数显式启用。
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
| `4` | `0x1000` / `0x1000` | 自定义量化表／多瓦片编码 | `0x1a73d5b30` <- `0x1a73d5934` <- `0x1a73e76f8` |
| `6` / `7` | `0xda0` / `0xda0` | 扩展解码路径 | `0x1a73d5cac` / `0x1a73718f0` |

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
| `+0x5c` / `+0x9c`（sel 4） | `uint8_t[64]` | `luma_qtable` / `chroma_qtable` | 8×8 自然行优先顺序量化矩阵（实测 `0x1a74cf394` 确认非之字形） |

输出缓冲不足时返回 `kIOReturnNoSpace`（`0xe00002e8`），`CMPhoto`（`0x1a73e7734..0x1a73e7768`）自动逐档降低质量重试。

## 3. 已落地组件与上机验收步骤

- **内核 ABI 与字符桥**：[annibale_jpeg.h](../../hackios-xnu-kernel/xnu/files/bsd/sys/annibale_jpeg.h) 定义 `0x58`/`0x1000` 结构体与校验函数；[annibale_jpeg_dev.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_jpeg_dev.inc) 仅在 `apple_jpeg=1` 时注册 root `0600` 设备 `/dev/annibale-jpeg`（默认 `0` 不建节点、零唤醒）；[MiniAppleJPEG.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleJPEG.cpp) 仅在 `apple_jpeg=1` 时发布 `AppleJPEGDriver`，持有 `MiniIOSurface` 引用并完成 `Drawn` 同步与 `seed` 递增。
- **用户态守护与按需退出**：[annibale_jpegd.c](../../hackios-xnu-userland/userland/src/services/annibale_jpegd.c) 与 [com.annibale.jpegd.plist](../../hackios-xnu-userland/userland/com.annibale.jpegd.plist) 在 `apple_jpeg=0` 遇 `ENOENT` 时立即返回 `0` 退出；在 `apple_jpeg=1` 下阻塞等待作业并经 `IOSurfaceLookup` 映射表面。
- **双工编解码模块**：编码走 [annibale_jpeg_codec.inc](../../hackios-xnu-userland/userland/src/services/annibale_jpeg_codec.inc)（纯整数 Q13 8×8 DCT + ITU-T T.81 Annex K），解码走 [annibale_jpeg_decode.inc](../../hackios-xnu-userland/userland/src/services/annibale_jpeg_decode.inc)（调用 23G90 共享缓存 `AppleJPEG.framework`）。
- **宿主回归**：[test-annibale-jpeg-dev.py](../../hackios-xnu-kernel/tools/tests/test-annibale-jpeg-dev.py) 验证权限、单工 `EBUSY`、只读统计、超时与断连唤醒；[test-applejpeg-contract.py](../../hackios-xnu-userland/tools/tests/test-applejpeg-contract.py) 校验双仓头文件一致性、入参拒绝与 1080p 编码，并经 `ImageIO` 与 `AppleJPEG.framework` 解码回环核对 PSNR。
- **上机验收步骤（`apple_jpeg=1`）**：1. 开机确认 `annibale-jpegd --stats` 显示 `apple_jpeg=1 worker=1`（默认 `apple_jpeg=0` 显示 `apple_jpeg=0` 且无常驻进程）；2. 验证 `Photos`/`ImageIO` 解码正常（`dec_err=0`）；3. 开启实况照片拍摄并核对 `BWIntermediateJPEGCompressor` 无 `-16994`、`enc_ok > 0` 与相册回放正常，同时核查 `livePhotoVitalityScoringSupported` 是否触发缺失 ANE 模型。
