# 音频停用流与相机对焦的宿主修复（2026-12-30）

## 1. 范围

本轮在用户态工作树核对并整理了 [#95](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/95) 与 [#101](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/101) 的修复，分别对应提交 `59b8e9c` 与 `25b6d6f`，以及 [M27、M26](../backlog/multimedia.md#1-当前验证)。两者都只有宿主回放与离线编译证据，尚未上机、未打包，验收条件见[多媒体验证](2026-11-11-multimedia-validation.md)与对应 Issue。

## 2. 音频停用流

[audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 把流的停用标志改为原子变量，`do_io_operation()` 在入口检查停用状态，直接返回并对输入缓冲填零。停用前已经排队的旧回调因此不能切换路由或消耗麦克风样本。音量、静音与音源设置只在确认路由匹配且值发生变化时下发，重复设置不再产生属性通知或 ioctl；一次音量写入失败会在下一次相同值设置时重试。

[音频测试](../../hackios-xnu-userland/tools/tests/test-audio-plugin.py)的 23 个 HAL 场景在 ASan／UBSan 下通过，包含新增的停用流、重复设置与失败重试路径。把新测试放到修复前的 HEAD 源码上，三个场景按预期失败。`AnnibaleAudio` 的 iOS arm64e 目标离线编译通过。

两个活动输出流同时工作时，路由 ioctl 与 PCM 写入仍可能交错。这个缺口在 HEAD 已存在，本次没有改动，需要另行决定按次写携带路由、拆分设备节点或单路输出策略；#95 保持开放。流停用后立即重新启用时，已经排队的旧回调仍可能在启用后执行一次，属于低概率边角，本次不处理。

## 3. 相机对焦

[camera_device.c](../../hackios-xnu-userland/userland/src/services/camera_device.c) 收到 `FocusNow` 时按顶层 `LockAfterFocus` 维持或清除对焦锁，[camera_device_worker.inc](../../hackios-xnu-userland/userland/src/services/camera_device_worker.inc) 在锁定且处于 `AF_WATCH` 时不再测锐度、发相位触发或启动对比搜索，并把 `focus_cmdid` 的读取放进同一把锁。[camera_device_stream.inc](../../hackios-xnu-userland/userland/src/services/camera_device_stream.inc) 在停流后复位对焦锁、待处理命令与命令编号。

宿主回放中，`LockAfterFocus=1` 的旧实现在光照变化后再次移动镜头 14 次，新实现为 0 次；`LockAfterFocus=0` 两版都移动 14 次，保持原有搜索行为。[camera_pdaf.inc](../../hackios-xnu-userland/userland/src/services/camera_pdaf.inc) 把置信度参考从全体 SAD 均值改为排除最优峰及相邻样本后的最小其它局部极小值，重复纹理的 16 组条纹中有 14 组由接受变为拒绝，周期 18 的 2 组仍可测；96 组普通目标的新旧输出逐行一致，0.5 像素子像素拟合通过。

相机相关 21 项宿主测试通过，新增断言在修复前源码上失败；`libannibale-media.dylib` 的 iOS arm64e 目标离线编译通过。旧的 `qr.log` 记录 72 组二维码解码成功，它使用未改动的 ISP 渲染路径和 macOS CoreImage 解码，不能作为本次对焦修复或设备验收的证据。

## 4. 待验收

`FocusNow` 的 `LockTimeout` 没有解析，锁定会保持到下一次焦点命令或停流；HAL 是否依赖超时自动恢复连续对焦需在设备上核对。跟踪测试未断言 `AFLocked`、`AFStable` 与 `FocusNowCommandID` 元数据，低照度或强噪声下退回对比度搜索的耗时也需实测。

真机验收先用系统相机完成后摄预览与拍照，再切换前摄并来回切换两次，确认每次只有新流工作且无黑屏、无进程重启；随后对固定普通纹理目标执行点击对焦，记录焦点日志和元数据，并用固定二维码目标核对扫码与镜头停点。`userland/build.sh` 与正式打包也要补做，#95 与 #101 在验收前保持开放。

隔离副本已用 `tools/k90auto/package.py` 成功重建用户态候选根盘，780 个路径中只有 `AnnibaleAudio` 与 `libannibale-media.dylib` 两个二进制发生变化，其余 778 项与既有正式组合基线一致。候选尚待上机，完整 `userland/build.sh` 的全量静态目标重建仍未执行。

12 月 30 日 09:54～10:00 在 K90 上用该候选根盘与内核 `bcafc273…` 运行一轮，启动参数加 `cpufreq_mhz=1800`。首次未限频启动在 31 秒时 domain 1 峰温 100.0 °C，按温控急停，记为无效轮；限频轮结束峰温 52.3／45.7 °C，无 panic、GPU 拒绝或进程重启。

系统相机后摄预览正常，按快门后图库日志记录 `the photograph is given (1 so far)`、`StillImage 2352x1764 … made`，DCIM 文件数增加。后摄→前摄→后摄→前摄→后摄共两次往返，前后摄截图均有画面；SpringBoard 30、backboardd 39、cameracaptured 109、Camera 340 全程不变。168.809 秒出现一次 `transient capture error (1/3) … error 6 (Device not configured)`，随后自动恢复，没有黑屏或进程退出。

两次点击对焦触发 `stream: focus: LockAFNow`，CommandID 3 与 4、`LockAfterFocus=1`，后摄分别移动 8 次／1565 毫秒（锐度 0.047）与 9 次／1745 毫秒（锐度 0.478）。没有验证锁定后的光照变化重搜、低照度、`AFStatus/AFLocked/AFStable/FocusNowCommandID` 元数据，也没有固定二维码目标，扫码与微信场景未验收。`#95` 的注入音量键未计入硬件按键计数，只有开机时的 volume 与 speaker 路由日志，静默调档、路由切换、最低音量与串音都未取得结果。两项 Issue 保持开放。
