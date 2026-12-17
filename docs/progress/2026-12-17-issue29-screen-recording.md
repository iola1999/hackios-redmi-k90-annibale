# issue 29 屏幕录制编码失败排查记录（2026-12-17）

## 1. 结论

控制中心录屏失败有两层原因。第一层是 v0.3.3 的 `libannibale-vt.dylib` 注入清单缺少 `replayd` 与 `mediaplaybackd`；这两个进程任一查询不到 HEVC 编码器，首个视频样本都会失败为 `AVFoundationErrorDomain -11834`，底层错误为 `NSOSStatusErrorDomain -12908`。该问题已在第一阶段修复。

第二层是全分辨率 HEVC 编码无法跟上实时录屏。ReplayKit 请求 1206×2622 HEVC，K90 没有可用的 HEVC 硬件编码器，实际使用 VCPHEVC 软件编码。停止录制时 writer 输入通常只有 16 个视频样本，覆盖约 1.9～2.7 秒；同一文件的音频覆盖约 5 秒。收尾阶段需要 8～9.5 秒排空积压，可能写出稀疏视频，也可能以 `AVFoundationErrorDomain -11847` 失败并留下缺少 `moov` 的临时 MP4。

最终修复包含两部分：继续按第一阶段在 `replayd` 与 `mediaplaybackd` 注册编码器；`libannibale-vt.dylib` 在 `replayd` 内安装 ReplayKit 兼容钩子，超出 Iris 编码尺寸的 SDR 录屏改用 Iris H.264 硬件编码，并把输出尺寸缩放到 Iris 支持范围内。882×1920 H.264 成片已在真机连续多轮保存到相册，未使用事务探针，也没有遗留未封装的临时文件。

## 2. 原始现象与第一阶段失败链

GitHub [issue 29](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/29) 报告 v0.3.3 上控制中心录屏可以开始，停止后提示「录屏保存失败，因为：无法处理第一个样本缓冲而导致失败」。本机 23G90 运行态按同一路径复现了同一提示。

`replayd` 的 `RPMovieWriter` 日志给出完整视频参数：编码 `hvc1`，宽 1206，高 2622，码率 15 Mbps，ExpectedFrameRate 60，MaxKeyFrameInterval 60，ProfileLevel `HEVC_Main_AutoLevel`。首条音频样本和首条视频样本都进入了 writer，随后首个视频样本触发 `-11834`，失败原因是「找不到此媒体所需的编码器」。日志原文在 `scratch/issue29-replay/kernel-vtprobe-rec9-live.log` 11970～12068 行。

第一阶段修复是把 `libannibale-vt.dylib` 加进 `mediaplaybackd` 与 `replayd` 的注入清单。`tools/k90auto/package.py` 与 `hackios-xnu-userland/userland/build.sh` 已按这个条件更新。

## 3. 编码器注册与客户端检查

`libannibale-vt.dylib` 通过 `VTRegisterVideoEncoderWithInfo` 注册 `com.apple.videotoolbox.videoencoder.hevc.vcp`。注册结果只对运行该构造函数的进程可见；注入 `videocodecd` 后，未注入的 `vtclient_stock` 仍然查询不到该编码器。

向 `replayd` 注入后，同一进程的 `VTCopyVideoEncoderList` 返回 8 个编码器。第 5 项为 `hvc1/com.apple.videotoolbox.videoencoder.hevc.vcp`，SupportedSelectionProperties 含 `HEVC_Main_AutoLevel` 与 `HEVC_Main10_AutoLevel`；第 3 项为 `avc1/org.hackios.avc.iris`。原始记录见 `scratch/issue29-replay/kernel-vtprobe-requirehw.log` 11646～11658 行。

AVFCore 的 `encoderIsAvailableOnCurrentSystemReturningError:` 在调用方进程执行编码器可用性检查。该方法创建查询字典、调用 `VTCopyVideoEncoderList`，再逐项比较返回条目里的 codec type。查不到目标 codec type 时，它构造 `AVFoundationErrorDomain -11834` 并返回失败。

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

## 6. 第一阶段验收与稀疏视频

只给 `mediaplaybackd` 注入、不给 `replayd` 注入时，控制中心录屏停止后仍出现第一阶段错误。`/private/var/mobile/Library/ReplayKit/` 留下多份 0 字节 `ScreenRecording_*.mp4` 碎片，DCIM 没有新增成片。

同时给 `mediaplaybackd` 与 `replayd` 注入后，控制中心录屏可以越过首样本错误并产出 MP4。早期报告中的 `IMG_0351.MP4` 容器时长约 33 秒，但视频流只有 15 帧、视频流时长 2.93 秒；音频覆盖了完整录制过程。这个结果说明第一阶段只打通了编码器查询，没有解决实时编码吞吐。

后续相册中的 HEVC 成片呈同一特征。`IMG_0355.MP4`、`IMG_0356.MP4` 与 `IMG_0358.MP4` 都只有 16 个视频帧，视频流时长 2.41～2.73 秒，音频流时长 3.78～4.97 秒。主机侧尺寸仍为 1206×2622。

## 7. 停止后的失败链实测

诊断库 `scratch/issue29-replay/rpmintrace.m` 挂接了 `AVAssetWriter`、`AVAssetWriterInput`、`RPMovieWriter` 与 `RPPhotosUtility` 的关键方法。一次可保存但稀疏的记录显示，`finishWritingAndSaveToCameraRoll` 后约 8 秒才进入 `finishWritingWithCompletionHandler` 的异步收尾；视频输入 16 个样本、时间跨度 1.926 秒，音频输入 211 个样本、时间跨度 4.876 秒，append 失败数为 0。收尾完成后 status 为 2，Photos 导出成功，对应 `IMG_0358.MP4`。

另一次记录复现了用户看到的「资源写入器无法保存而导致失败」。`finishWritingWithCompletionHandler` 完成时 writer status 为 3，底层错误为 `AVFoundationErrorDomain -11847`「操作已中断」，外层错误为 `com.apple.ReplayKit.RPRecordingErrorDomain -5823`。这一轮没有进入 Photos 导出。

失败轮次留下的 `ScreenRecording_*.mp4` 包含 `ftyp` 与 `mdat`，缺少 `moov`，`ffprobe` 无法解析。早期对 NAL 单元的扫描没有区分 size-0 与大长度 `mdat`，可确认的结构问题是缺少 `moov`。

`replayd` 的 launchd plist 设置 `EnablePressuredExit=true` 与 `EnableTransactions=true`。诊断探针曾用显式 `xpc_transaction_begin/end` 包住收尾和 Photos 导出，但这只延长了观测窗口；最终生产修复未包含事务钩子。去除事务探针后，H.264 路径仍能完成保存，因此本轮没有把 replayd 生命周期列为必要修复条件。

## 8. H.264 可行性与 ProfileLevel 缺口

M10 的编码对照显示，VCPHEVC 软件编码 1280×720 时，10 秒输入消耗约 25.19 个 CPU 秒。1206×2622 的像素量约为 1280×720 的 3.4 倍。Iris H.264 在 884×1920 上的 120 帧测试回调中位数为 4.95 毫秒，P95 为 8.26 毫秒。

Iris AVC 编码器接受的最大边长为 1920，最大像素数为 1920×1080。1206×2622 的原生屏幕尺寸超出两项限制中的边长限制，直接用 H.264 编码会返回参数错误；缩放到约 882×1920 后落在支持范围内。

改用 H.264 还暴露出插件元数据缺口。ReplayKit 为 H.264 写入 `AVVideoProfileLevelH264HighAutoLevel`，AVAssetWriter 因插件未声明 `kVTCompressionPropertyKey_ProfileLevel` 而抛出「Compression property ProfileLevel is not supported for video codec type avc1」。修复后的插件在 supported-property 字典中声明 ProfileLevel，在 get/set 中接受 Iris 的 High AutoLevel，并在注册信息中声明 H.264 `profile_idc` 100；OpenH264 对照构建声明 Baseline 对应的 `profile_idc` 66。

修复后重启 `videocodecd` 与 `mediaplaybackd`，独立 `VTSession` 查询可读出 `ProfileLevel = H264_High_AutoLevel`，`VTSessionSetProperty` 返回 0。带相同 ProfileLevel 的 `AVAssetWriter` 测试可以把 1206×2622 输入缩放封装为 H.264 MP4。

## 9. 生产修复实现

`hackios-xnu-userland/userland/src/inject/videotoolbox_replaykit.mm` 加入 `libannibale-vt.dylib`。该文件只在进程名为 `replayd` 时生效，挂钩 `RPMovieWriter` 的 `initWithWindowSize:outputPath:videoCodecType:audioCodecType:assetWriterSetting:`；短初始化方法在 23G90 内部直接转发到这个方法。

钩子只在以下条件同时成立时改变格式：`assetWriterSetting` 为 0（SDR 默认路径）、原编码为 HEVC 或 H.264、`replayd` 进程内能查到 `org.hackios.avc.iris`、输出尺寸超出 Iris 的边长或像素数限制。满足条件时编码改为 H.264，尺寸按比例缩小到偶数宽高校正后的 Iris 支持范围。HDR 路径和尺寸已落在支持范围内的路径保持原样。

`tools/k90auto/package_video.py` 已把该源文件加入生产 VideoToolbox 库；编解码类型使用 AVFoundation 固定的 `avc1`/`hvc1` 字符串，没有给注入库新增 AVFoundation 链接依赖。`videotoolbox_avc.mm` 同时包含 ProfileLevel 元数据修复。

## 10. 最终真机验收

最终验收使用 `/private/var/tmp/issue29/libannibale-vt-production.dylib` 热替换注入路径，原因是运行态 `/annibale` 卷按只读挂载，不能直接替换 `/annibale/lib/libannibale-vt.dylib`。注入配置不包含 `rpmintrace`、事务探针或其他 ReplayKit 诊断库；下次打包后同一代码会位于正常 `/annibale` 路径。

连续多轮控制中心录屏均进入相册，`/private/var/mobile/Library/ReplayKit/` 在收尾后为空。代表性结果如下。

| 文件 | 视频 | 视频帧 / 时长 | 音频时长 | 备注 |
| --- | --- | --- | --- | --- |
| `IMG_0360.MP4` | H.264 884×1920 | 81 帧 / 4.897 秒 | 5.070 秒 | 初版生产钩子 |
| `IMG_0361.MP4` | H.264 884×1920 | 153 帧 / 9.547 秒 | 9.679 秒 | 连续滑动长轮 |
| `IMG_0363.MP4` | H.264 882×1920 | 82 帧 / 4.927 秒 | 5.040 秒 | 加入像素上限后的尺寸 |
| `IMG_0367.MP4` | H.264 882×1920 | 83 帧 / 4.988 秒 | 5.100 秒 | 最终二进制复测 |

`IMG_0367.MP4` 大小 363597 字节，视频包时间跨度 4.928 秒，最大帧间隔 0.0850 秒，容器时长 5.138 秒。第 20 帧解码图是正确的桌面画面。最终二进制验收后，`replayd` 没有新增崩溃报告。

04:24 的两份 `replayd` 崩溃报告来自中间实验：当时强制 H.264 但 Iris 插件尚未声明 ProfileLevel，`AVAssetWriterInput` 抛出 NSInvalidArgumentException。该路径已经由 ProfileLevel 元数据修复覆盖；更早的几份空 PC 崩溃报告与当时诊断探针混杂，不能作为生产行为结论。

## 11. 已排除的候选

直接调用 VideoToolbox 的同一进程对照已通过：`hvc1`、1206×2622、`420f` 输入、不指定 EncoderID 时创建成功，实际选中 `hevc.vcp`，3 帧提交、排空和回调均无错误。小尺寸 160×96 用例也通过。结果见 `scratch/issue29-replay/vtold-compare.out` 与 `vttrace-5521.remote.log`。

第一阶段已单独排除以下因素：录屏首样本未进入 writer、`420f` 不被 VCP 接受、旧版 `VTCompressionSessionCreate` 本身触发 `-12908`、Realtime 开关、完整录屏码率与色彩参数、160×96 或 1206×2622 尺寸差异。第二阶段实测还排除了 `appendSampleBuffer` 返回失败：稀疏与失败轮次的 append 失败数均为 0。

## 12. 剩余范围

当前修复把控制中心 ReplayKit 录屏降为 882×1920 H.264。K90 暂时没有 HEVC 硬件编码路径，全分辨率 1206×2622 实时软件 HEVC 达不到连续录屏要求；后续若有 HEVC 硬件编码或更低开销的缩放路径，可以重新评估输出尺寸。

实测帧率约 16～18 fps，最大帧间隔低于 0.1 秒。帧率上限、缩放开销、`mediaplaybackd` CPU 占用和长时间功耗仍需单独验收。

普通应用进程使用 `AVAssetWriter` 时仍需要覆盖任意应用的编码器注册分发设计。系统相机录像落盘 MOV、持续负载帧率与录屏时间戳检查也继续留在 M10。

## 13. 本轮操作记录

- 19:38～20:45 完成 `420f`、服务端编码、完整尺寸、RequireHardware、AVAssetWriter 参数和旧版 VT API 对照，排除输入契约与创建 API 候选。
- 22:30～23:40 给 AVFCore 与 MediaToolbox 挂接参数探针，确认 `videoEncoderSpecification` 默认为 nil，track attach 与首帧入队可成功，关闭远程写入后客户端注册即可产出 838 字节文件。
- 00:00～00:20 完成 `mediaplaybackd` 与调用方进程的四格注入矩阵，随后用控制中心录屏做第一阶段验收。
- 03:40～04:20 挂接 `rpmintrace`，确认稀疏视频、`-11847` 收尾失败和 Photos 导出链；排除把显式 XPC 事务作为生产修复的方案。
- 04:20～04:55 验证 Iris H.264 的尺寸限制与缩放封装，补齐 ProfileLevel 元数据，安装 ReplayKit 兼容钩子并完成多轮相册落盘验收。

原始内核日志、探针源码、配置快照、截图和 MP4 样本保留在未跟踪目录 `scratch/issue29-replay/`。诊断库和测试程序只放在 `/private/var/tmp/issue29/`，没有修改系统卷。
