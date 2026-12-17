# issue 29 屏幕录制编码失败排查记录（2026-12-17）

## 1. 结论

控制中心录屏失败已定位，并通过真机对照确认修复条件。v0.3.3 的 `libannibale-vt.dylib` 注入清单覆盖 `videocodecd` 等进程，缺少 `replayd` 与 `mediaplaybackd`。23G90 的 `AVAssetWriter` 会在调用方进程查询 VideoToolbox 编码器列表，默认远程写入宿主是 `mediaplaybackd`。这两个进程任一查询不到 HEVC 编码器，首个视频样本都会失败为 `AVFoundationErrorDomain -11834`，底层错误为 `NSOSStatusErrorDomain -12908`。

修复是把 `libannibale-vt.dylib` 加进 `mediaplaybackd` 与 `replayd` 的注入清单。`tools/k90auto/package.py` 与 `hackios-xnu-userland/userland/build.sh` 已按这个条件更新。该修复覆盖系统 ReplayKit 录屏链路；普通应用进程里的 `AVAssetWriter` 注册分发范围仍按 M10 继续跟踪。

## 2. 原始现象与失败链

GitHub [issue 29](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/29) 报告 v0.3.3 上控制中心录屏可以开始，停止后提示「录屏保存失败，因为：无法处理第一个样本缓冲而导致失败」。本机 23G90 运行态按同一路径复现了同一提示。

`replayd` 的 `RPMovieWriter` 日志给出完整视频参数：编码 `hvc1`，宽 1206，高 2622，码率 15 Mbps，ExpectedFrameRate 60，MaxKeyFrameInterval 60，ProfileLevel `HEVC_Main_AutoLevel`。首条音频样本和首条视频样本都进入了 writer，`asset writer started with status 1` 与 `asset writer appended first sample` 均已打印。随后首个视频样本触发 `-11834`，失败原因是「找不到此媒体所需的编码器」。日志原文在 `scratch/issue29-replay/kernel-vtprobe-rec9-live.log` 11970～12068 行。

`FigVirtualDisplayProcessor` 在同一个 `replayd` 进程里为 1206×2622 创建了像素格式 `420f` 的编码输入池。输入尺寸、像素格式和首样本到达 writer 这三项均已有实测记录。

## 3. 编码器注册与客户端检查

`libannibale-vt.dylib` 通过 `VTRegisterVideoEncoderWithInfo` 注册 `com.apple.videotoolbox.videoencoder.hevc.vcp`。注册结果只对运行该构造函数的进程可见；注入 `videocodecd` 后，未注入的 `vtclient_stock` 仍然查询不到该编码器。

向 `replayd` 注入后，同一进程的 `VTCopyVideoEncoderList` 返回 8 个编码器。第 5 项为 `hvc1/com.apple.videotoolbox.videoencoder.hevc.vcp`，SupportedSelectionProperties 含 `HEVC_Main_AutoLevel` 与 `HEVC_Main10_AutoLevel`；第 3 项为 `avc1/org.hackios.avc.iris`。原始记录见 `scratch/issue29-replay/kernel-vtprobe-requirehw.log` 11646～11658 行。

AVFCore 的 `encoderIsAvailableOnCurrentSystemReturningError:` 解释了为什么调用方进程也要能查到编码器。该方法的静态实现地址是 `0x196ef414c`，本轮测试系统上的运行地址是 `0x1a702414c`；反编译显示它创建查询字典、调用 `VTCopyVideoEncoderList`，再逐项比较返回条目里的 codec type。查不到目标 codec type 时，它构造 `AVFoundationErrorDomain -11834` 并返回失败。

跨库直接跳转先落到共享缓存 branch island `0x19ac32740`，最终目标静态地址是 `0x1903d5508`。真机读取的运行地址 `0x1a0505508` 与 `dlsym` 取得的 `VTCopyVideoEncoderList` 完全一致，见 `scratch/issue29-replay/memprobe.out`、`vtaddr.out` 与 `methodaddr.out`。

## 4. 远程写入宿主

23G90 的 AVFCore 含 `assetwriter_use_remote_figassetwriter` 开关与 `_figAssetWriterIsRemote` 状态。`mediaplaybackd` 的 launchd plist 暴露 `com.apple.coremedia.mediaplaybackd.remaker.xpc`，plist 摘录保存在 `scratch/issue29-replay/com.apple.mediaplaybackd.plist`。

对照测试确认默认远程写入会经过 `mediaplaybackd`。关闭 `assetwriter_use_remote_figassetwriter` 后，只要调用方进程已注册 HEVC 编码器，160×96 样本即可写入成功；这对应 `scratch/issue29-replay/avwrite-smalllocal.out` 的 `smalllocal420f` 用例。

## 5. 进程注入对照矩阵

以下矩阵都保留 v0.3.3 原有的 `videocodecd` 注入，只改变 `vtclient_stock` 调用方与 `mediaplaybackd` 两侧。测试用例为 160×96、`420f`、HEVC、Realtime 开启的 `small420f`。

| `vtclient_stock` 注入 | `mediaplaybackd` 注入 | 远程写入 | 结果 | 原始输出 |
| --- | --- | --- | --- | --- |
| 是 | 否 | 默认 | `startWriting` 失败，`-11834/-12908` | `scratch/issue29-replay/avwrite-small-after-msd.out` |
| 否 | 是 | 默认 | `startWriting` 失败，`-11834/-12908` | `scratch/issue29-replay/avwrite-small-cleanmpd.out` |
| 是 | 是 | 默认 | `finishWriting` 成功，文件 838 字节 | `scratch/issue29-replay/avwrite-small-clientmpd.out` |
| 是 | 否 | 关闭 | `finishWriting` 成功，文件 838 字节 | `scratch/issue29-replay/avwrite-smalllocal.out` |

成功轮次的最终配置只给 `vtclient_stock` 与 `mediaplaybackd` 注入 `libannibale-vt.dylib`，未加载 `avtrace`、`vttrace` 或 `forcevcp` 诊断逻辑。配置切换记录见 `scratch/issue29-replay/sysctl-clean-mpd.out` 与 `sysctl-client-mpd.out`，因此 838 字节结果归因于双边注册。

主机侧已验证取回的 838 字节文件：`ffprobe` 识别为 HEVC、160×96、`yuvj420p`、时长 0.066667 秒，`ffmpeg` 解码返回 0。结果保存在 `scratch/issue29-replay/avwrite-small420f.ffprobe.txt`，文件副本为 `scratch/issue29-replay/avwrite-small420f-device.mp4`。

## 6. 控制中心录屏真机验收

只给 `mediaplaybackd` 注入、不给 `replayd` 注入时，控制中心录屏停止后仍出现同一失败提示。`/private/var/mobile/Library/ReplayKit/` 留下多份 0 字节 `ScreenRecording_*.mp4` 碎片，DCIM 没有新增成片；对应截图和目录记录保存在 `scratch/issue29-replay/record-stop-mpdonly-3s.png` 与 `dcim-after-mpdonly.txt`。

同时给 `mediaplaybackd` 与 `replayd` 注入后，控制中心录制约 33 秒并停止，未出现失败提示。`/private/var/mobile/Media/DCIM/100APPLE/IMG_0351.MP4` 落盘，大小 324202 字节，主机副本为 `scratch/issue29-replay/IMG_0351-replayfix.MP4`。

主机侧 `ffprobe` 结果：视频为 HEVC、1206×2622、`yuvj420p`，音频为 AAC，容器时长 33.181973 秒。`ffmpeg` 解码返回 0；日志有非单调 DTS 警告，静止画面下容器只有 15 个视频帧。首帧图片 `scratch/issue29-replay/IMG_0351-firstframe.png` 显示录制中的控制中心画面。

## 7. 已排除的候选

直接调用 VideoToolbox 的同一进程对照已通过：`hvc1`、1206×2622、`420f` 输入、不指定 EncoderID 时创建成功，实际选中 `hevc.vcp`，3 帧提交、排空和回调均无错误。小尺寸 160×96 用例也通过。结果见 `scratch/issue29-replay/vtold-compare.out` 与 `vttrace-5521.remote.log`。

以下因素均已单独排除：录屏首样本未进入 writer、`420f` 不被 VCP 接受、旧版 `VTCompressionSessionCreate` 本身触发 `-12908`、Realtime 开关、完整录屏码率与色彩参数、160×96 或 1206×2622 尺寸差异。早期 `forcevcp` 只用于观察 AVFCore 参数流向，最终成功矩阵未加载该诊断路径。

## 8. 剩余范围

本轮关闭的是控制中心 ReplayKit 录屏的保存失败。普通应用调用 `AVAssetWriter` 时，调用方进程仍需要一种能覆盖任意应用的编码器注册分发方式；该问题与系统相机录像落盘 MOV、实际负载帧率和功耗一起留在 M10。录屏文件的非单调 DTS 警告也留待后续媒体封装检查，当前不影响判断保存链路已经打通。

## 9. 本轮操作记录

- 19:38～20:45 完成 `420f`、服务端编码、完整尺寸、RequireHardware、AVAssetWriter 参数和旧版 VT API 对照，排除输入契约与创建 API 候选。
- 22:30～23:40 给 AVFCore 与 MediaToolbox 挂接参数探针，确认 `videoEncoderSpecification` 默认为 nil，track attach 与首帧入队可成功，关闭远程写入后客户端注册即可产出 838 字节文件。
- 00:00～00:20 完成 `mediaplaybackd` 与调用方进程的四格注入矩阵，随后用控制中心录屏做真机验收。
- 00:50 取回并验证 838 字节小文件，确认它是可解码的 HEVC MP4。

原始内核日志、探针源码、配置快照、截图和 MP4 样本保留在未跟踪目录 `scratch/issue29-replay/`。诊断库和测试程序只放在 `/private/var/tmp/issue29/`，没有修改系统卷。
