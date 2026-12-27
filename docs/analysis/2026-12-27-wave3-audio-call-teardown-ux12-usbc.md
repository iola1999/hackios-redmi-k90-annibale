# Wave 3 专题分析：#66 通话音频回收与卡死、UX-12 语音备忘录与 #31 Type-C 路由恢复（2026-12-27）

适用于 REDMI K90（`annibale`、SM8750）、XNU 12377 与 iOS 26.6.2（23G90、V57AP、`acoustic-id` 8023）。本文记录 23G90 的音频会话和路由行为，区分静态分析、宿主回归与故障现场的观测。

## 1. 结论与分工总览

| 专题 | 核查结果 | 剩余验证 |
|---|---|---|
| `#66` 通话挂断后再次来电无响应，电话 App 卡死 | `callservicesd` 的音频、铃声与路由路径中有 4 处无超时的 Swift 信号量等待。`VirtualAudio` 轮询停止完成的上限为 500 ms。麦克风关闭与资源应答已有修复，见 §2.5 | 按 §2.4 同时核对基带状态及通话相关进程的线程栈 |
| `UX-12` 语音备忘录在 v0.3.5 失效及首开竞态 | v0.3.5 关闭 Siri 外放问题（`#64`）已在 Wave 2 实测解决，开启 Siri（`#41`）仍待 `audiomxd` `OSLOG` 定因；另定位并修复了 [M20 §6](2026-12-08-rca-m20-play-and-record-route.md#6-遗留) 首次打开 `/dev/annibale-mic` 报 `err 0` 的内核启动竞态（`map_handle == 0`） | 已在 `annibale_audio_reach.c` 与 `annibale_mic.c` 合入延迟建图修复及 ASan/UBSan 回归测试，待下一真机轮核验开机零 `mic open refused ... err 0` 与语音备忘录 10 秒以上录音 |
| `#31` Type-C 耳机拔出后音频失效 | 核对了 USB 端口销毁和模拟附件通知条件。另在内建听筒、扬声器切换时复现了功放故障后无法恢复原路由的问题，见 §4.3 | 核实两副耳机的接口类型、插拔时的路由变化和外放恢复情况 |

## 2. #66 通话挂断后二通无响应与电话 App 卡死

[#66](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/66) 在 v0.3.4（无 SS3）与 v0.3.5 均能稳定复现：亮屏接听并挂断第一通来电后，立刻打开 `MobilePhone.app` 即界面卡死直至重启，且第二通来电 iOS 无任何反应；锁屏期间首次来电同样无反应。Wave 1 已修复 `/dev/annibale-mic` 3 秒重启竞态与 Q6PRM 释放应答校验，Wave 2 补齐了 `ml_io_map` 虚拟地址缓存、`TX_MACRO` 复配与部分准备回滚，详见 [P13 §9.28](2026-12-01-rca-p13-baseband-sahara-sbl.md#928-连续来电与麦克风关闭2026-12-26)。

### 2.1 `callservicesd` 队列拓扑与全部无超时阻塞点

23G90 `callservicesd` 将呼叫状态、音频控制与本地路由分别挂在三条串行队列上：`com.apple.telephonyutilities.callservicesd.calls`（初始化于 `0x10011fcdc`）、`com.apple.telephonyutilities.callservicesd.audiocontroller`（`0x1003790b8`）和 `com.apple.telephonyutilities.callservicesd.localroutecontroller`（`0x1004098c8`）。

`MobilePhone.app` 启动时经 `TelephonyUtilities` 同步 XPC 调用 `requestInitialState:`（`0x10000e698` → `currentCallsForClient:` `0x10000e750` → `_dispatch_sync` 于 `com.apple.telephonyutilities.callservicesd.calls`），`CommCenter` 也经 CallKit `CXProvider`（`com.apple.callkit.callsourcehost`）向同一进程上报新来电与音频会话事件。

对 `callservicesd` 全部 `__auth_stubs` 做全量调用点扫描后，确认进程内仅存在 5 处 C 接口 `_dispatch_semaphore_wait`（3 处为 `uniqueProxyIdentifierToCallTableSemaphore` 内部表锁 `0x100030394`/`0x100035d0c`/`0x10005a0b8`，1 处为 CarPlay DND 限时等待 `0x10017dc00`，1 处为 IDS 打开应用的 20 秒限时等待 `0x10020c75c`），以及 2 处带超时的 Swift `DispatchSemaphore.wait(timeout:)`（`0x1003cb994`/`0x1003cc260`）。全二进制仅有 4 处无超时的 Swift `DispatchSemaphore.wait()`（`_$sSo21OS_dispatch_semaphoreC8DispatchE4waityyF`），且全部位于音频与铃声路径：

| 地址 | 所属类与上下文 | 等待的回调与触发时机 | 阻塞风险说明 |
|---|---|---|---|
| `0x10006b2b4` | `RingtoneProvider`（`Requested to end playback, stopping alert: %s`） | 等待 `TLAlert` 停止后的 `Playback finished with completion type` 回调发信号（`0x100390f34`） | 来电接听或挂断需停止铃声；若 `ToneLibrary`（`TLAlertSystemSoundController` / `TLAlertQueuePlayerController`）停播回调丢失，线程永久挂起 |
| `0x100390bd0` | `RingtoneProvider`（`Alert configuration has changed, playing alert %s`） | 等待 `alertDidBeginPlaying:`（`0x100390e34`）或结束回调（`0x100390f2c`）发信号 | 首次或再次振铃启动 `TLAlert`；若铃声／触觉通路未回执起播或失败回调，线程永久挂起 |
| `0x1003153b4` | `AVAudioClientInterruptionProvider`（`Starting audio session`） | 调用 `startAudioSessionWithCompletionHandler:`（`0x10031539c`）并等待完成块发信号（`0x100315884`） | 仅当选中 `AVAudioClient` 通话打断提供者时触发；若 `avconferenced`／`AVAudioClient` 回调缺失则永久阻塞 |
| `0x10043e844` | `LocalAudioRouteProvider`（靠近 `Updating audio information using call`） | 先在 `0x10043e73c` 断言当前已在串行队列上，随后经协议派发等待异步路由结果发信号（`0x10043eb9c`） | 直接占用串行队列等待；若 `audiomxd`／`AVSystemController` 路由回调未返回，同队列请求全部积压 |

### 2.2 `AVAudioSessionInterruptionProvider`、`AudioSessionServer` 与 `VirtualAudio` 核查

- **`callservicesd` 停用容错（`0x100320ec0`–`0x100321258`）**：`AVAudioSessionInterruptionProvider` 调用 `setActive:NO` 收到 `AVAudioSessionErrorCodeSessionNotActive`（`'!act'`，`0x21616374`）时记录 `Did not deactivate audio successfully, but error code was %d so assuming success` 并视作成功；收到其他错误码时记录日志并返回错误，本身不含无限等待。
- **`AudioSessionServer` 与 `MediaExperience`**：`deactivate_and_set_priority`（`0x248630220`）经 `MediaExperience` 调用 `_VAEndpoint_DeactivateWithCompletionCallback`（`0x1b3c849b0`）；若前一通通话的 `AVAudioSessionCategoryPhoneCall` 会话未完成停用，`AudioSessionServer` 会在 `0x248667f8e` 拒绝同级会话客户端（`Error adding running client on a sibling session with PhoneCall / TTY category or PhoneCall player type`）。
- **`VirtualAudio.plugin` 边界**：`VirtualAudio_Device.cpp` 的 `Timeout waiting for Stop to finish.`（`0x4df08`–`0x4dfcc`）循环上限为 `0x64`（100 次）乘 `0x1388`（5000 µs），总计 500 ms 有界退出，不会造成永久卡死。`CoreTelephonyInterface::confirmVocoderSampleRate`（`0x2854f0`）在代码段无直接 `BL` 调用，仅由基带音频设备虚表路径使用；K90 经 `libannibale-bb.dylib` 启用 AP 媒体栈后不经过该同步信号量。
- **锁屏与 `mkjobs.py` 裁剪核查**：`com.apple.telephonyutilities.callservicesd.plist` 含 `com.apple.mobile.keybagd.first_unlock` 与 `com.apple.CTTelephonyCenter` 的 `LaunchEvents`，`mkjobs.py` 会移除这些 `LaunchEvents` 条目。反汇编 `CSDDeviceLockStateObserver`（`0x100205658`–`0x100205f58`）确认其在运行期直接通过 `hasBeenUnlockedSinceBootBlock` 主动查询解锁状态并注册 `notifyd` 监听，不依赖 `LaunchEvents` 维持锁屏状态；锁屏首次来电无响应需优先排查基带／PDC 唤醒与 `CommCenter` 来电上报链。

### 2.3 `CommCenter` CallKit 桥接与 `audiomxd` 联动关系

23G90 `CommCenter` 在 `0x100180000`–`0x100182200` 经 CallKit `CXProvider` 与 `callservicesd` 交互：收到基带来电后调用 `reportNewIncomingCallWithUUID:`，收到 `provider:didActivateAudioSession:`（`0x100181980`）触发 `/cc/requests/start_media`，收到 `provider:didDeactivateAudioSession:`（`0x100181b60`）触发 `/cc/requests/stop_media`，收到 `providerDidReset:`（`0x1001820e8`）强制挂断全部通话。由此存在两条独立路径均可同时导致“第二通来电无反应 + `MobilePhone.app` 启动卡死”：

1. **音频／呼叫守护进程卡死**：`callservicesd` 停留在第 2.1 节 4 处无超时信号量之一（或 `audiomxd` `PhoneCall` 停用挂起），导致 `CommCenter` 的 `reportNewIncomingCallWithUUID:` 与 `MobilePhone.app` 的 `callstatecontroller` 同步 XPC 同时阻塞。
2. **`CommCenter` 事务／媒体停机阻塞**：`CommCenter` 在第一通通话挂断的 `/cc/requests/stop_media`、QMI VOICE 或 `RTPManager` 回收期间卡死主线程或积压 `pending transactions`，导致第二通来电无法上报，且 `MobilePhone.app` 启动时的 `CoreTelephony` XPC 同步查询挂起。

### 2.4 连续来电的现场核对

经授权使用带卡设备和受控对端复现。分别记录亮屏时接听、挂断后打开 `MobilePhone.app`、再次来电和锁屏首次来电的结果。发生卡死时，在同一时间段核对以下只读信息。

- 读取 `kern.annibale.modem_state` 和 `kern.annibale.bb_sahara` 中的 `mpss_stops`、`nas_reg`，对照 IMS 注册、`/dev/annibale-mic` 与 ADSP 启停日志。
- 确认 `CommCenter`、`callservicesd`、`InCallService`、`audiomxd` 的 PID 是否变化及当前线程等待栈，核对是否命中 `0x10006b2b4`、`0x100390bd0`、`0x1003153b4`、`0x10043e844` 或 `CommCenter` 侧 `stop_media`／`CallsChanged`。
- 在日志中筛选 `Requested to end playback, stopping alert`、`Playback finished with completion type`、`Starting audio session`、`Did not deactivate audio successfully`、`Error adding running client on a sibling session`、`--->FromCSD(didDeactivateAudioSession)`、`Num of pending transactions`。

### 2.5 麦克风回收与当前验证范围

[连续来电与麦克风关闭](2026-12-01-rca-p13-baseband-sahara-sbl.md#928-连续来电与麦克风关闭2026-12-26)记录了两轮对照。最后一个麦克风客户端关闭后，独立麦克风节点的读取不再延长采集。内核 `440e8caa` 按专用应答校验 Q6PRM 资源释放。`p33c-cap3` 两次读取各 48000 个样本，共 10 个释放应答均通过，关闭后超过 4 秒未重新启动采集。

本轮复查 `test-annibale-mic.py`、`test-annibale-mic-transport.py`、`test-annibale-audio-transport.py` 和 `test-audio-drain.py`，宿主回归成功，24 项变异均触发预期失败。现有反馈缺少卡死时的等待栈，尚未确认是哪条路径阻塞了第二通来电。§4.3 的功放切换失败也需以同一时段的实际日志核对。

## 3. UX-12 语音备忘录失效分析与内核首开竞态

### 3.1 23G90 `VoiceMemos.app` 与 `VirtualAudio.plugin` 契约审计

反汇编 23G90 `VoiceMemos.framework`、`VoiceMemos.app` 与 `VirtualAudio.plugin` 确认了语音备忘录在 `iPhone18,3`（`acoustic-id` 8023）上的完整录音路径：

- **会话配置（`RCGetAudioConfiguration` `0x29b0b1a78`）**：录音态固定选用 `AVAudioSessionCategoryPlayAndRecord`，选项为 `0xc`（`DefaultToSpeaker | AllowBluetooth`），按条件附加 `0x80000`（`AirPodsStudioVoiceMic`）与 `0x20000`（过录 `preferDecoupledIO`）；空间音频开关 `RCSpatialAudioCaptureAvailable`（`0x29b0b714c`）同时校验特性标志 `VoiceMemos/SpatialAudioCapture` 与 MobileGestalt 键 `AVGQX3DWIDHL6QYY3OCER3G5UEM2QU`，启用且非过录时请求 `AVAudioSessionModeSpatialCapture`，否则使用 `AVAudioSessionModeDefault`。
- **立体声与空间回退安全**：`RCStereoRecordingIsAvailable`（`0x29b0b6fc8`）查询 `DeviceSupportsStereoAudioRecording`。`VMAudioService _enableStereo:`（`0x10008ffb0`）遍历内置麦克风 `dataSources` 查找支持 `AVAudioSessionPolarPatternStereo` 的数据源；若未命中则返回 `Built in mic does not support stereo`，其调用方 `_configureAudioSessionStereoInput:`（`0x10008fb7c`）仅记录错误并继续执行，不会中止录音。`VirtualAudio_Utilities.cpp`（`0x430e8`）在空间录音受限时自动转换（`Converting SpatialRecording to StereoCapture`）。
- **录音输入音量控制非缺失**：`RoutingHandler_Record_N51.cpp`（`0x4427b8`–`0x442d84`）调用 `Device_Codec_Aspen::vtable[+0x100]`（`PhysicalDevice::GetVolumeControl` `0x14ef2c`），在无硬件输入音量控件时，`GetVolumeControl` 对输入方向返回全局 `NullVolumeControl` 单例（`0x14f0fc`–`0x14f138`、`0x14f430`），不会返回空指针，因此不会触发 `Unable to locate input volume control.` 异常。
- **录音引擎格式门控（`_newRecordingEngine` 内层块 `0x1000925f4`）**：获取 `AVAudioEngine` `inputNode` 的 bus 0 格式后校验 `sampleRate > 0.0` 与 `channelCount != 0`（`0x100092694`–`0x1000926a8`），任一不满足即返回 `VMAudioServiceErrorDomain` 错误码 `5`。

### 3.2 v0.3.5 失效原因与 M20 §6 首次打开麦克风竞态

1. **v0.3.5 录音约 1 秒自动停止与外放无声的根因**：[UX-02 §7](2026-12-12-ux02-speaker-playback.md#7-2026-12-26-至-2026-12-27-根因定案与修复6441936) 记录了 `OBJECT_RECEIVER` `mElement` 越界（`#64`）与开启 Siri 触发 `0 outputs / 0 devices`（`#41`）两类路径。Wave 2 真机轮（`kernel-12377-w2a-w2-r1`）确认关闭 Siri 的 `Speaker` 外放已恢复，开启 Siri 仍在 `16000 Hz` 切率前落回 `Null_Device`，已扩展 HAL 诊断上限并安排 `OSLOG="com.apple.audiomxd"` 单轮定因，同时待实机复核语音备忘录超过 10 秒录音。
2. **内核首次打开 `/dev/annibale-mic` 被拒（`M20 §6` `err 0`）的根因**：核查 `annibale_mic.c:944-966`、`annibale_mic_hw.inc:402-415` 与 `annibale_audio_reach.c:410-425,525,808-817` 确认，`map_handle` 由后台线程 `reach_feeder_thread()` 在等待 ADSP GPR 就绪并完成 `OP_MEM_MAP_DONE` 后写入。当 `audiomxd` 在开机早期（如 Siri `vspd` 或开机即开语音备忘录）早于 `OP_MEM_MAP_DONE` 调用 `open("/dev/annibale-mic")` 时，`mic_hw_prepare()` 读到 `map_handle == 0` 返回 `false`。
3. **首开竞态的副作用**：上述情况下 `mic_cdev_open()` 在 `mic_capture_error == 0` 时打印 `mic open refused: pid 65 (audiomxd) err 0` 并返回 `EIO`。随后 `audio_plugin_codec.inc` 退回只读打开 `/dev/annibale-audio`，虽然读取稍后成功，但整段采集失去 `/dev/annibale-mic` 的关闭即停语义，额外保持 ADSP 活跃 3 秒。
4. **AudioReach 初始化状态导出（已实现）**：在 [annibale_audio_reach.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_reach.c) 新增原子状态 `reach_init_pending` 与导出接口 `annibale_audio_reach_init_pending()`，启动 `reach_feeder_thread()` 前置 `true`，在 `OP_MEM_MAP_DONE` 释放写入 `map_handle` 或初始化失败退出时清为 `false`。
5. **麦克风延迟建图与回归校验（已实现，待真机验证）**：在 [annibale_mic.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_mic.c) 新增 `mic_reach_waiting()`；AudioReach 初始化期间 `mic_cdev_open()` 递增 `mic_open_clients` 并唤醒 `mic_capture_thread()` 返回 `0`，非阻塞读返回 `EAGAIN`，待 `map_handle` 就绪后自动建图启动；初始化永久失败时拒绝新开并对延迟客户端锁存 `mic_capture_error = EIO`。[test-annibale-mic.py](../../hackios-xnu-kernel/tools/tests/test-annibale-mic.py) 新增 ASan+UBSan 回归与变异测试，10 项宿主测试与 XNU 12377 `arm64` `-Wshadow` 语法检查通过。

## 4. #31 Type-C 耳机拔出后的音频路由恢复契约

`#31` 反馈在 v0.3.3 接入两副 Type-C 耳机后，第一副无反应且扬声器继续外放，第二副接入后耳机和扬声器均无声，重启后恢复。现有 0.09 秒音频记录只覆盖一次短播放，AudioReach 正常排空，功放状态和实际输出路由未知。内核 `60381094` 已合入 OTG 供电保护，硬件前提见 [Type-C 路径分析 §4](2026-12-26-usbc-headset-and-s8-d0-r0.md#4-gh-31-type-c-有线耳机路径与外放无声根因审计)。

### 4.1 23G90 `VirtualAudio.plugin` 与 `usbaudiodxpc.driver` 拔出回收链

- **数字 USB 音频路径**：`usbaudiodxpc.driver`（`AUAXPCPlugin`）监听 `AppleUSBAudioControlNub` 的 IOKit 终止事件（`terminatedNotification`，`usbaudioxpc terminated a service`），与系统守护进程 `com.apple.usbaudiod` 协同向 CoreAudio HAL 上报设备列表变更（注：当前 `mkjobs.py` 的 `DENY` 因包含 `'usb'` 与 `'audio'` 子串屏蔽了 `com.apple.usbaudiod`，待 S8 USB Host 启用数字耳机时需按需放行）。
- **`VirtualAudio.plugin` 端口销毁与路由回退**：`Device_USB_Aspen.cpp` 在 USB 设备移除或端口失效时依次执行输出参考端口销毁（`0x32222c`）、输出设备的输入端口销毁（`0x32229c`）、输入端口销毁（`0x3224f4`）、端口过期标记（`0x329634`）与输出端口销毁（`0x3297cc`），并经 `ADASManagerInterface.mm`（`0x1dceec`）更新连接状态为断开。所有 USB 端口注销后，`RoutingManager` 自动将默认输出切回内建 `Speaker`（`'ispk'`）并恢复扬声器音量控制，无需在内核或用户态做强制重写。
- **模拟有线耳机路径**：`Device_Codec_Aspen::CreatePorts`（`0x2a4558`）依据 `OBJECT_CODEC` 是否声明 `kAudioDevicePropertyJackIsConnected`（`'jack'`，输入／输出作用域）创建有线耳机与有线麦克风端口。当前 K90 `AnnibaleAudio.driver` 未声明 `'jack'`，避免在无模拟通路时产生虚假有线端口。

### 4.2 后续接入两条 `#31` 硬件路线时的 HAL 契约

1. **数字 UAC 耳机路线（S8 USB Host 之后）**：若采用原生 xHCI + UAC 暴露至 `AnnibaleAudio.driver`，拔出时须先停止对应 USB 设备的输入输出 I/O，再从 `kAudioPlugInPropertyDeviceList` 移除该 `kAudioDeviceTransportTypeUSB` 对象并发出 `PropertiesChanged`，由 `VirtualAudio` 自动将路由与音量恢复至 `OBJECT_SPEAKER`；若采用苹果原版 `AppleUSBAudio` + `usbaudiodxpc.driver`，需在 `mkjobs.py` 放行 `com.apple.usbaudiod` 并确认无 `Device_USB_Aspen` 端口残留。
2. **被动模拟附件路线（`fsa4480@42` SE3 只读探测验证通过之后）**：在 `OBJECT_CODEC` 增加受真实 UCSI `AudioAccessory (6)` 与开关状态驱动的 `'jack'` 属性（拔出置 `0`、插入置 `1`）并发出 `PropertiesChanged`，同时确保内核在拔出时恢复功放与 I2S 路由至扬声器。两条路线均不引入任何定时轮询或强制改写应用会话的绕过逻辑。

### 4.3 内建听筒与扬声器切换失败后的恢复

[功放驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_amp.c)在播放中切换路由时，先更新 `amp_route`，再关闭并重新开启功放。若重新上电失败，驱动保留目标和 `amp_route_repower`，`ANNIBALE_AUDIO_SET_ROUTE` 返回 `EIO`。旧 HAL 仍记着上一次成功的路由，还会向未确认的输出写入 PCM。此时若系统切回原输出，HAL 会跳过重新设路，这次恢复请求无法到达内核，功放可能继续处于关闭状态。

[AnnibaleAudio.driver](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 在切换前撤销旧路由确认。切换失败的缓冲区按写入失败计数并向 HAL 返回 `kAudioHardwareUnspecifiedError`，实时线程不重试。下次写入按当前流重新设置输出，成功后应用对应的音量和静音状态。连续写入同一已确认路由仍走原路径。

[宿主回放](../../hackios-xnu-userland/tools/tests/test-audio-plugin.py) 让扬声器正常播放，切听筒时模拟内核更新目标后返回 `EIO`，再停止听筒、设置扬声器静音并切回外放。`receiver_route_failure` 在旧版复现错误，修改后 18 个 HAL 场景均通过 ASan 和 UBSan，iOS arm64e 编译检查成功。此次回放只覆盖内建输出。`#31`、`#66` 的原始记录均未显示同一时段的切路失败，仍需分别复测。

### 4.4 HAL 静音控件、列表截断与延迟打开设备恢复

在 `§4.3` 路由失效回退基础上，核查 [audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 与 [audio_plugin_controls.inc](../../hackios-xnu-userland/userland/src/services/audio_plugin_controls.inc) 补齐三项 HAL 侧恢复与契约一致性细节：

- **静音控件同步**：为 `OBJECT_SPEAKER` 与 `OBJECT_RECEIVER` 导出 `kAudioMuteControlClassID`（`'mute'`）子控件（`OBJECT_SPEAKER_MUTE`、`OBJECT_RECEIVER_MUTE`），支持通过 `'bcvl'` 与设备 `'mute'` 双向修改并同时发出属性变更通知，路由失效期间的静音变更在下次恢复至扬声器或听筒时随 `output_route_to_kernel()` 一并下发内核。
- **`kAudioObjectPropertyControlList` 部分读保护**：`get_property_data()` 补齐对 `kAudioObjectPropertyControlList` 按 `UInt32` 边界截断（缓冲小于 4 字节返回 `kAudioHardwareBadPropertySizeError`），避免多控件列表下部分读取失败。
- **控制线程延迟打开 `/dev/annibale-audio`**：若 `Initialize()` 阶段设备节点尚未就绪导致 `sink < 0`，`StartIO()` 在非实时控制线程重试打开并同步路由与静音／音量状态，实时 `DoIOOperation()` 线程不执行 `open()`。宿主 [test-audio-plugin.py](../../hackios-xnu-userland/tools/tests/test-audio-plugin.py) 新增 `mute_controls_and_partial_list`、`volume_nan_and_inf_bounds` 与 `late_sink_and_route_mute_recovery` 覆盖上述链路。
