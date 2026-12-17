# M10 录像与多摄根因排查（2026-12-01）

跟进：docs/backlog/multimedia.md M10。适用版本：分支 k90-port，iOS 26.6.2（23G90）。早期静态分析见 `out/rca-2026-12-01/m10/notes.md` M10 节，硬件编码实测见第 12 节。

## 1. 结论（部分定因）

23G90 的 AppleVideoEncoder AVC/HEVC 硬件插件需要 AppleAVE2Driver。K90 现在通过 VideoToolbox 使用高通 Iris 编码 H.264，已验证跨进程合成视频和屏幕镜像。HEVC 仍使用 VCPHEVC。`AVAssetWriter` 的远程写入链已在 12 月 18 日定因：调用方进程与 `mediaplaybackd` 都必须能查询到编码器。同日的 ReplayKit 复测进一步确认，1206×2622 软件 HEVC 达不到连续录屏要求；控制中心录屏现缩放到 Iris 支持范围并使用 H.264 硬件编码，已多轮保存到相册。系统相机选择的编码器、MOV 文件和持续帧率还需单独验证。

## 2. 现象与已有记录

VideoToolbox 编码器加载序列在 0x1904e5728 起为无分支直线代码，iPhone18,3 实际仅加载缓存中 7 个编码器。编码在 cameracaptured 进程内完成（iOS 26 无 videoencodecd），注入通道一行配置即可覆盖。

## 3. 已核查的接口

AppleVideoEncoder 的 AVC 与 HEVC 工厂通过 IOKit 打开 AppleAVE2Driver。用户态子模块 `userland/src/inject/inject_media.c` 的 `register_hevc_encoder()` 会动态查找 VCPHEVC 工厂并记录注册状态。符号查找、注册成功、实际编码出帧是三个分别需要核对的步骤。[编码契约](2026-11-30-ro-video-encode-contract.md)

g28v2 的 `kernel-12377-x4f5-g28v2/run/s026.log` 记录 `VCPHEVC.videocodec registered for 'hvc1' (0)`。检查 `register_hevc_encoder()` 的实际分支可知，打印这一行之前已经取得创建函数，并向 VideoToolbox 提交了该工厂。日志中的进程前缀是函数内固定文案，不能据此确认录像客户端在哪个进程选择了它。该轮的主要操作是拍照，缺少录像压缩会话的选择属性及编码样本。

## 4. 推测

编码会话工作量大头在 iris 命令流与码流装配（推测，依据为解码侧对称结构）。

## 5. 现有覆盖

现有资料能定位硬件编码器的依赖。录像输入格式、音视频封装、可持续帧率和多摄切换均缺目标链路实测。

## 6. 修复方向

自写 VT 编码插件+iris 编码会话（只描述不实现）；是否立项需用户决定（已列 needs-user）。

## 7. 缺口与所需条件

缺口 10 条见 notes（含 iris 编码命令流细节）；tele/ultra bin 提取为可选设备只读操作。

## 8. 轮次与产物

立项决策不需真机；notes：`out/rca-2026-12-01/m10/notes.md`。复核记录：`videotoolbox_iris.c` 位于 inject/、`inject_media.c:781` 的 `VTRegisterVideoEncoderWithInfo` dlsym 存在性检查经主会话核对（该行语境以 notes 为准）。

## 9. 12 月 5 日系统相机和编码对照

K90 系统相机从格式 16 切至 15。在预期录像按钮位置先后点按，间隔约 3 秒。相册目录前后没有新增文件，持久日志也没有取得录像开始回执。当前无法确认相机接受了开始操作或选择了哪个编码器。退出后相机管线断电，系统进程与 GPU 正常。

在独立测试进程中，用 12 帧 160×96 合成画面排查编码和文件写入。每个测试均在 macOS 上取得 12 个有效样本。K90 的结果如下。

| 接口与条件 | K90 结果 |
|---|---|
| AVAssetWriter，H.264／HEVC | 在进程的临时目录成功新建、写入和删除普通文件。两个编码都在 `startWriting` 返回 `AVFoundationErrorDomain/-11834`。 |
| VideoToolbox 默认选择，H.264／HEVC | 会话分别选中 `com.apple.videotoolbox.videoencoder.h264.rtvc` 和 `com.apple.videotoolbox.videoencoder.hevc.rtvc`。创建和准备成功，12 次提交均获接受。两组首个回调错误均为 `-12908`，每组有 12 次回调错误、零输出。排空会话返回 `-12782`。硬件属性查询返回 `-12900`。 |
| VideoToolbox 显式指定 VCP HEVC | 直接指定工厂与先调用项目现行注册函数再指定工厂，两者创建会话均返回 `-12908`。后者的注册调用返回 0。 |

注册前，独立进程的编码器列表中没有 H.264 或 HEVC 项。注册后列表新增一个匿名 HEVC 工厂。直接使用同一进程枚举出的 ID，创建仍返回 `-12908`。下一步核对 RTVC 服务端的编码器发现与选择。内存回归可用 `video_encode_test avc1` 和 `video_encode_test hvc1` 重跑。[编码测试程序](../../hackios-xnu-userland/userland/src/tests/video_encode_test.m)

相机应用的录像按钮状态、压缩会话及首个可读的 MOV 仍需在同一轮对齐。

12 月 6 日系统相机拍照后，在 `cameracaptured` 中采到 VCPHEVC 组件实际运行。新增 HEIC 主图可完整解码。该轮只覆盖静帧，录像会话的工厂、持续出帧和 MOV 保存仍待验收。[拍照编码采样](2026-12-01-rca-g28-camera-gpu-tail.md#16-照片交付后的编码与预览采样)

## 10. 23G90 RTVC 与 VCPHEVC 编码器注册契约

反汇编 23G90 `VideoToolbox`（`VTCompressionSessionCreateWithOptions` `0x19035c9b8`、`VTRegisterVideoEncoderWithInfo` `0x1903d4714` 与筛选回调 `0x190659588`）查明两处直接原因。第一，`VTCompressionSessionCreate` 在未传 `kVTCompressionSessionOption_AllowClientProcessEncode` 时默认走跨进程 RTVC（`videocodecd`），而注入 `videocodecd` 的 `libannibale-vt.dylib` 此前仅注册 Iris 解码器、未注册任何 HEVC 编码器，导致默认和显式会话都在 `videocodecd` 返回 `-12908`。

第二，`inject_media.c` 此前传入了列表键 `kVTVideoEncoderList_EncoderID`，而 `VTRegisterVideoEncoderWithInfo` 读取的标识键为 `CMClassImplementationID`，筛选回调读取内部键 `kVTVideoEncoder_IsHardwareAccelerated`、`kVTVideoEncoder_AllowSandboxedEncode`、`kVTVideoEncoder_Rating` 和由 `SInt32` HEVC `profile_idc`（`1=Main`、`2=Main10`、`3=MainStill`）组成的 `kVTVideoEncoderInfo_SupportedProfileArray`。另核对 `H264SW.videocodec`，其 `VCPAVCRegisterEncoder` 为空返回且未导出 H.264 编码器实例创建入口。

用户态 `707e95f` 抽出共享实现 `vcphevc_register.inc`，在 `libannibale-vt.dylib` 与 `libannibale-media.dylib` 中按上述 23G90 键注册 `com.apple.videotoolbox.videoencoder.hevc.vcp`。56 项用户态宿主测试通过，含新增注册字典与缺失回退检查。[注册契约回归](../../hackios-xnu-userland/tools/tests/test-vcphevc-register.py)

K90 单变量验证仅替换日常 ramdisk 中的 `libannibale-vt.dylib` 与 `libannibale-media.dylib`，结果如下。

| 场景 | 修复前 | 修复后（`707e95f`） |
| --- | --- | --- |
| 默认 `video_encode_test hvc1`（跨进程 RTVC） | 12 帧均错，首错 `-12908`，`drain=-12782`，0 帧输出 | `rc=0`，选中 `hevc.vcp`，`accepted=12`，`frames=12`，`errors=0`，`drain=0` |
| `RequiredPropertySupport`（`HEVC_Main_AutoLevel`） | 回退 `hevc.rtvc` 失败 | `create=0`，`prepare=0`，选中 `hevc.vcp` |
| 默认 `video_encode_test avc1` | 首错 `-12908`，0 帧输出 | 仍为 `-12908`（23G90 `H264SW` 无编码器导出） |
| `AVAssetWriter` HEVC 写 `.mov` | `startWriting` 报 `-11834` | 未进程内注册时 `startWriting` 仍报 `-11834`；进程内注册后 `startWriting` 成功，第 1 帧 `append` 报 `-11834`/`-12908` |

同轮健康检查确认 `SpringBoard`、`backboardd`、`input26-service`、`cameracaptured`、`videocodecd`、`bluetoothd` 稳定，全轮零 `10004003` 超时。`AVAssetWriter` 追加帧失败已在 12 月 18 日定因，见第 13 节；系统相机录像落盘 MOV 与 H.264 编码仍按 M10 继续跟踪。[K90 编码验证](../../out/m10-hevc-encode/daily/m10-results.json) · [健康检查](../../out/m10-hevc-encode/daily/final-health.json)

## 11. 12 月 14 日跨进程 AVC 实验

[P26](2026-12-14-p26-carplay.md) 的 `p26-avc` 轮在 K90 上使用 23G90 的 `CMBaseObject` 和 `VTVideoEncoder` v3 接口。`VCPHEVC` 的编码器方法表位于 `0x2b28e6158`，前四个方法依次为开始会话、编码、排空和查询属性。`VTEncoderSessionEmitEncodedFrame` 将输出与输入帧标识关联。[AVC 插件](../../hackios-xnu-userland/userland/src/inject/videotoolbox_avc.mm)依赖该版 arm64e 方法表布局，换系统版本需复核。

实验插件在 `videocodecd` 注册 `org.hackios.avc.openh264`。输入为视频范围的双平面 NV12，编码前分离色度平面，用 OpenH264 2.7.0 编码 Constrained Baseline，默认单线程、目标码率 4 Mbps。插件把 SPS、PPS 写入格式描述，其他 NAL 单元使用四字节长度前缀。客户端调用普通 `VTCompressionSessionCreate`，未指定编码器 ID。

第一次同进程测试收到 90 次成功回调，Mac 只能解出 60 帧。OpenH264 在第二个 IDR 更新了参数集编号，测试程序仅在首帧写出了参数集。插件现用 `CONSTANT_ID`，导出程序在每个同步帧前写入当前参数集。复测覆盖第 30 帧主动请求关键帧和后续周期性 IDR。

扩展测试按 30 fps 提交移动方格，每组 300 帧。首版测试在逐像素循环中查询图像宽度，720p H.264 总耗时 12.09 秒。改为每 48 行计算一次图案、其余行复制后，同一编码插件和尺寸的总耗时为 9.99 秒。下表使用修改后的输入程序。耗时从准备完成后计至排空、关闭文件并统计延迟；延迟从提交前到回调入口。

| 编码与尺寸 | 总耗时（秒） | 延迟中位数 / P95（毫秒） | `videocodecd` CPU 秒 |
| --- | ---: | ---: | ---: |
| H.264 800×480 | 9.987 | 5.75 / 15.23 | 2.23 |
| H.264 1280×720 | 9.990 | 12.20 / 33.06 | 4.33 |
| HEVC 800×480 | 10.087 | 29.93 / 43.23 | 21.97 |
| HEVC 1280×720 | 10.020 | 28.61 / 38.14 | 25.19 |

- 四组均为 `accepted=300 frames=300 errors=0 drain=0`。Mac 的 FFmpeg 独立解出 1,200 帧，287,500 个亮度采样点均正确。H.264 关键帧序号为 0、30、90、150、210、270，HEVC 为 0、30。
- CPU 取同一 PID 两次 `ps` 的用户态与系统态累计时间差，包含组间取回文件的时间。连续五次采样的电池温度均为 26 °C，未测芯片温度。短时方格测试不能确定导航画面长时间运行的帧率和功耗。
- `OPENH264_ARCHIVE` 仅用于本地对照。[构建与复测](../../tools/k90auto/README.md#配件与视频编码检查)

本地 AVC 构建从源码编译并静态链接 OpenH264，已用于 [Mac 原版屏幕镜像](2026-12-01-rca-p17-airdrop-awdl.md#164-macos-原版接收器黑屏2026-12-14)。[Cisco FAQ](https://www.openh264.org/faq) 区分了源码的 BSD 两条款许可和 Cisco 分发的二进制模块适用的 AVC 专利许可安排。自行编译和分发的版本需另行核对适用条件。[发布检查](../../tools/release/build-release.py)会拒绝含实验编码器的打包记录。

## 12. Iris 硬件编码（2026-12-14）

日常打包默认注册 `org.hackios.avc.iris`。`videocodecd` 处理跨进程压缩请求，`airplayd` 在进程内调用同一插件。插件接收双平面 `420v`，通过 [Iris 接口](../../hackios-xnu-kernel/xnu/files/bsd/sys/annibale_iris.h) 逐帧提交给 SM8750 的 VPU，取回 Annex B 数据。它用 SPS 和 PPS 创建格式描述，把图像数据转为带长度前缀的 `CMSampleBuffer`，沿用调用方的时间戳。

[编码会话](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_iris_encode.inc)使用 HFI Gen2 的 AVC 编码类型，关闭 B 帧。每帧等原始图像和码流缓冲区都归还后才复用。固件按 IDR 之间的 P 帧数设置间隔，例如 VideoToolbox 的 60 帧对应固件的 59 帧。

VPU35 对两个编码端口的 `STOP` 都可能回复最后一次 `START` 的包编号。驱动在编码会话内接受这两种编号，仍逐项核对会话、命令、端口和成功标志。只有两个端口都停止且 `CLOSE` 得到确认后才能释放 DMA 映射。五次不同尺寸的测试连续复用同一个槽位，固件会话号依次为 1～5。

`m10-clean` 按每秒 30 帧提交移动方格，客户端查询均返回 `hardware=yes`。以下耗时从提交前算到回调入口。Mac 用 FFmpeg 解出全部 510 帧，197,238 个亮度采样点均正确。

| 尺寸 | 帧数 | 回调中位数 / P95（毫秒） | 关键帧序号 |
|---|---:|---:|---|
| 884×1920 | 120 | 4.95 / 8.26 | 0、30、90 |
| 498×1080 | 90 | 2.80 / 3.96 | 0、30 |
| 1280×720 | 300 | 3.62 / 5.05 | 0、30、90、150、210、270 |

将 720p 输出封装成 MP4 后，K90 强制硬解前 90 帧，回调 90 次，丢帧和像素错误均为 0。原有 HEVC 会话也完成了 12 帧。屏幕镜像的缩放开销和接收端表现见 [P17 §16.5](2026-12-01-rca-p17-airdrop-awdl.md#165-iris-编码与画面转换)。

## 13. 12 月 18 日 AVAssetWriter 远程写入链定因

23G90 的 `AVAssetWriter` 默认使用远程 FigAssetWriter。AVFCore 含有 `assetwriter_use_remote_figassetwriter` 开关与 `_figAssetWriterIsRemote` 状态，`mediaplaybackd` 暴露 `com.apple.coremedia.mediaplaybackd.remaker.xpc`。关闭该开关后，调用方进程内注册 HEVC 编码器即可写入 160×96 测试文件；默认路径还要求远程写入宿主能查询到同一编码器。

AVFCore 的 `encoderIsAvailableOnCurrentSystemReturningError:` 在调用方进程执行编码器可用性检查。该实现创建查询字典并调用 `VTCopyVideoEncoderList`，再逐项比较返回条目的 codec type；查不到目标 codec type 时返回 `AVFoundationErrorDomain -11834`。跨库跳转经共享缓存 branch island 后落在 `VTCopyVideoEncoderList`，静态目标 `0x1903d5508`；本轮测试系统上的运行地址 `0x1a0505508` 与 `dlsym` 结果一致。

`VTRegisterVideoEncoderWithInfo` 的注册结果只对执行注册的进程可见。v0.3.3 把 `libannibale-vt.dylib` 注入 `videocodecd` 等进程，`mediaplaybackd` 和 `replayd` 均未覆盖，所以调用方检查与远程写入宿主都可能查询不到 `com.apple.videotoolbox.videoencoder.hevc.vcp`。进程对照矩阵确认两边缺一不可：只注入调用方或只注入 `mediaplaybackd` 都是 `-11834/-12908`，两边同时注入后 160×96 HEVC MP4 写入成功。[实验矩阵](../progress/2026-12-17-issue29-screen-recording.md#5-进程注入对照矩阵)

第一阶段修复后的控制中心录屏可以越过首样本错误并产出 HEVC+AAC MP4，但视频流只有十几帧，音频仍覆盖完整录制过程。该结果关闭了编码器查询问题，同时暴露出全分辨率软件 HEVC 的吞吐问题；最终 ReplayKit 结果见第 14 节。任意第三方应用进程使用 `AVAssetWriter` 时仍需要更宽的注册分发设计，系统相机录像落盘 MOV、实际负载帧率与功耗继续按 M10 验收。[第一阶段验收](../progress/2026-12-17-issue29-screen-recording.md#6-第一阶段验收与稀疏视频)

## 14. 12 月 18 日 ReplayKit 保存阶段与 H.264 缩放

ReplayKit 停止后的探针记录显示，全分辨率 HEVC 路径的 writer 输入通常只有 16 个视频样本，覆盖约 1.9～2.7 秒；同一文件中的音频覆盖约 5 秒。`appendSampleBuffer` 失败数为 0，停止 8～9.5 秒后才进入异步收尾。部分轮次 Photos 导出成功但视频稀疏，部分轮次以 `AVFoundationErrorDomain -11847` 收尾失败并留下缺少 `moov` 的临时 MP4。

VCPHEVC 软件编码 1280×720 的 10 秒输入已消耗约 25.19 个 CPU 秒，1206×2622 的像素量约为其 3.4 倍。Iris H.264 支持的最大边长为 1920、最大像素数为 1920×1080，因此生产修复把超出 Iris 编码尺寸的 SDR ReplayKit 输出缩放到支持范围并改用 H.264 硬件编码。兼容性逻辑只在 `replayd` 内生效，HDR 路径保持原样。[实现与验收](../progress/2026-12-17-issue29-screen-recording.md#9-生产修复实现)

切换 H.264 前还必须补齐 Iris AVC 插件的 ProfileLevel 元数据。ReplayKit 会写入 `AVVideoProfileLevelH264HighAutoLevel`；插件现在声明该压缩属性、接受对应 get/set，并在注册信息的 `SupportedProfileArray` 中声明 Iris High 的 `profile_idc` 100。OpenH264 对照构建声明 Baseline 的 `profile_idc` 66。

最终二进制连续多轮把控制中心录屏保存到相册。最终复测文件 `IMG_0367.MP4` 为 H.264 882×1920，83 个视频帧覆盖 4.988 秒，音频覆盖 5.100 秒，最大帧间隔 0.0850 秒，收尾后 ReplayKit 临时目录为空。这些轮次未加载事务探针或 ReplayKit 日志探针。输出分辨率降低、实测 16～18 fps 的成因、`mediaplaybackd` CPU 占用与长时间功耗仍按 M10 验收。
