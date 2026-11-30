# 录像硬件编码用户态契约只读分析（可选题 11c）

适用版本：iOS 26.6.2（23G90）、iPhone18,3 共享缓存与 rootfs。分析日期：2026-11-30。只读分析，未操作设备。子题 notes 在 `out/ida/ro-2026-11-30/b2-11c/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 硬件编码插件（已确认）

H.264／HEVC 硬件编码插件是 `/System/Library/Video/Plug-Ins/AppleVideoEncoder.bundle`。`Info.plist` 注册 `com.apple.videotoolbox.videoencoder.ave.hevc`（工厂 `AVE_Plugin_HEVC_CreateInstance`、`VTCodecType=hvc1`）与 `com.apple.videotoolbox.videoencoder.ave.avc`（`AVE_Plugin_AVC_CreateInstance`、`avc1`），均硬件加速、`VTRating=400`、支持 multipass；HEVC 质量评级 90。

VideoToolbox 内存在这两个 AVE implementation ID，导出 `_VTSelectAndCreateVideoEncoderInstance`、`_VTRegisterVideoEncoder`、`_VTCopyVideoEncoderList`。硬件编码选择键：`EnableHardwareAcceleratedVideoEncoder`、`RequireHardwareAcceleratedVideoEncoder`。

## 2. IOKit 契约（已确认主体）

AppleVideoEncoder 打开的 IOKit 服务是 `AppleAVE2Driver`（`AVE_UC_Create`，`sub_15B8A0`）。`IOServiceOpen` 的 type 由调用方传入：H.264 与 HEVC 都是 1，其余用途 OF 为 2、GGM 为 4、DMV 为 5。

user client selector 表：

| selector | 用途 | input 大小 | output 大小 |
|---|---|---|---|
| 1 | Open | 0x920 | 40 |
| 2 | Close | 0x28 | 32 |
| 3 | Config（async） | 0x38 | 32 |
| 4 | Prepare | 0x1a0a0 | 32 |
| 5 | Start | 0x1a0b0 | 336 |
| 6/7/8/10 | Stop/Process/Complete/Reset | 0x30 | 32 |

IDA 抽查复核：selector 1（`sub_15C1A8`，input 0x920、output 40）、selector 3（`sub_15CC2C`，`IOConnectCallAsyncMethod`、input 0x38、output 32）、selector 4（`sub_15D1E4`，input 0x1a0a0、output 32）与 selector 5（`sub_15D734`，input 0x1a0b0、output 336）一致；其余 selector 采用前序反编译结论。

## 3. 录像压缩入口（已确认）

CMCapture 的录像压缩入口是 `BWVideoCompressorNode`，链路为 `VTCompressionSessionCreate` → `VTSessionCopySupportedPropertyDictionary` → 按 encoder 支持表合并 compression settings → 逐项 `VTSessionSetProperty` → `VTCompressionSessionPrepareToEncodeFrames`。trampoline 目标经直接读取共享缓存确认。

## 4. 编码基线配置（已确认数据）

iPhone18,3/V57 `AVCaptureSession.plist`：`HEVCPreferred=true`；HEVC 含 `AllowBFramesForHighCTUCount`、`RelaxAverageBitRateTarget`、`TurboModeVersion=1`；MultiStream Common 为 `avc1`、24～30 fps、`MaxKeyFrameIntervalDuration=1`；Low 128 kbit/s、Medium 700 kbit/s（均 H264 Baseline 3.0）；iFrame1280x720 为 H264 Baseline 4.1、40 Mbit/s、4 slices。通用 plist：1080p H264 High AutoLevel 17 Mbit/s；4K 30 Mbit/s；Common preset 对 QuickTime movie 用 `hvc1` 而 V57 override 写 `avc1`——最终默认 codec 取决于配置合并与客户端设置，属推测项。

## 5. 项目现状与缺口

已确认：`hackios-xnu-kernel` 当前没有 `AppleAVE2Driver`、AVE user client 或任何视频编码器服务实现（主会话独立 grep 复核一致）。

缺口：内核侧 selector ABI、结构体字段、IOSurface/共享内存映射与 completion 语义需要 iPhone18,3 kernelcache 或含 `AppleAVE2Driver` 的 kext；VideoToolbox 属性到 0x1a0a0 Prepare 输入结构的映射需继续反编译 Prepare/Start/Process 上游；各录像模式（普通、慢动作、空间视频、ProRes、cinematic）的最终参数需分析配置合并逻辑；未做真机验证。

## 6. 统计与产物

notes 含逐条出处；IDA 库：`out/ida/ro-2026-11-30/b2-11c/AppleVideoEncoder.i64`、`VideoToolbox.flat.i64`、`CMCapture.flat.i64`。主会话复核：项目无 AVE 实现一项独立核对一致；反编译细节引用 notes 出处。
