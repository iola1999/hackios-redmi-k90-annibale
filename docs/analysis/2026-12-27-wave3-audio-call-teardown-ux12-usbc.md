# Wave 3 专题分析：#66 通话音频回收与卡死、UX-12 语音备忘录与 #31 Type-C 路由恢复（2026-12-27）

适用于 REDMI K90（`annibale`、SM8750）、XNU 12377 与 iOS 26.6.2（23G90、V57AP、`acoustic-id` 8023）。本文汇总三项 Wave 3 音频与通话专题的 23G90 静态反汇编核查结果、根因结论与后续改造契约，不改动 Wave 2 冻结文件。

## 1. 结论与分工总览

| 专题 | 静态核查结论 | 后续动作（待 Wave 2 合入解冻或带卡真机条件） |
|---|---|---|
| `#66` 通话挂断后二通无响应与电话 App 卡死 | 定位 `callservicesd` 全部 4 处无超时 `DispatchSemaphore.wait()`（均在音频／铃声／路由路径）及 `AudioSessionServer`／`VirtualAudio` 退出边界；排除 `VirtualAudio` 停止超时死锁（上限 500 ms）与 `CSDDeviceLockStateObserver` `LaunchEvents` 缺失 | 联合基带侧按第 2.4 节采一次实机线程栈与日志，在 `CommCenter`、`callservicesd` 音频信号量与 `audiomxd` 之间定因 |
| `UX-12` 语音备忘录在 v0.3.5 失效及首开竞态 | v0.3.5 关闭 Siri 外放问题（`#64`）已在 Wave 2 实测解决，开启 Siri（`#41`）仍待 `audiomxd` `OSLOG` 定因；另定位并修复了 [M20 §6](2026-12-08-rca-m20-play-and-record-route.md#6-遗留) 首次打开 `/dev/annibale-mic` 报 `err 0` 的内核启动竞态（`map_handle == 0`） | 已在 `annibale_audio_reach.c` 与 `annibale_mic.c` 合入延迟建图修复及 ASan/UBSan 回归测试，待下一真机轮核验开机零 `mic open refused ... err 0` 与语音备忘录 10 秒以上录音 |
| `#31` Type-C 耳机拔出后音频路由恢复 | 查明 `VirtualAudio.plugin` `Device_USB_Aspen` 与 `usbaudiodxpc.driver` 的拔出回收契约，以及模拟附件经 `Device_Codec_Aspen` `'jack'` 属性触发路由切换的条件 | 与 USB 侧按第 4.2 节对齐数字 UAC 与模拟 `fsa4480@42` 两条路线的 HAL 通知契约，无需在拔出时引入绕过补丁 |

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

### 2.4 带卡实机单次定因采样清单

待取得带卡受控对端测试窗口时，在复现“第一通挂断后打开 `MobilePhone.app` 卡死”或“锁屏首通无响应”的同一现场，一次采集以下只读数据即可闭环定因：

- 内核与基带状态：采集 `kern.annibale` 基带／modem 状态（`modem_state`、`mpss_stops`、`nas_reg`）、IMS 注册日志以及 `/dev/annibale-mic` 与 ADSP 启停日志。
- 四进程现场与栈帧：确认 `CommCenter`、`callservicesd`、`InCallService`、`audiomxd` 的 PID 是否变化及当前线程等待栈，核对是否命中 `0x10006b2b4`、`0x100390bd0`、`0x1003153b4`、`0x10043e844` 或 `CommCenter` 侧 `stop_media`／`CallsChanged`。
- 关键日志关键字：筛选 `Requested to end playback, stopping alert`、`Playback finished with completion type`、`Starting audio session`、`Did not deactivate audio successfully`、`Error adding running client on a sibling session`、`--->FromCSD(didDeactivateAudioSession)`、`Num of pending transactions`。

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

GH `#31` 反馈接入并拔出 Type-C 有线耳机后设备无法识别耳机且系统音频失效直至重启。历史日志（v0.3.3）显示内核 AudioReach 正常排空（`completion_error 0`，写入缓冲为静音），无内核或功放卡死。结合 [Wave 3 USB 与 Type-C 硬件路径分析 §4](2026-12-26-usbc-headset-and-s8-d0-r0.md#4-gh-31-type-c-有线耳机路径与外放无声根因审计)，补齐 iOS 音频栈与 HAL 侧的拔出路由恢复契约。

### 4.1 23G90 `VirtualAudio.plugin` 与 `usbaudiodxpc.driver` 拔出回收链

- **数字 USB 音频路径**：`usbaudiodxpc.driver`（`AUAXPCPlugin`）监听 `AppleUSBAudioControlNub` 的 IOKit 终止事件（`terminatedNotification`，`usbaudioxpc terminated a service`），与系统守护进程 `com.apple.usbaudiod` 协同向 CoreAudio HAL 上报设备列表变更（注：当前 `mkjobs.py` 的 `DENY` 因包含 `'usb'` 与 `'audio'` 子串屏蔽了 `com.apple.usbaudiod`，待 S8 USB Host 启用数字耳机时需按需放行）。
- **`VirtualAudio.plugin` 端口销毁与路由回退**：`Device_USB_Aspen.cpp` 在 USB 设备移除或端口失效时依次执行输出参考端口销毁（`0x32222c`）、输出设备的输入端口销毁（`0x32229c`）、输入端口销毁（`0x3224f4`）、端口过期标记（`0x329634`）与输出端口销毁（`0x3297cc`），并经 `ADASManagerInterface.mm`（`0x1dceec`）更新连接状态为断开。所有 USB 端口注销后，`RoutingManager` 自动将默认输出切回内建 `Speaker`（`'ispk'`）并恢复扬声器音量控制，无需在内核或用户态做强制重写。
- **模拟有线耳机路径**：`Device_Codec_Aspen::CreatePorts`（`0x2a4558`）依据 `OBJECT_CODEC` 是否声明 `kAudioDevicePropertyJackIsConnected`（`'jack'`，输入／输出作用域）创建有线耳机与有线麦克风端口。当前 K90 `AnnibaleAudio.driver` 未声明 `'jack'`，避免在无模拟通路时产生虚假有线端口。

### 4.2 后续接入两条 `#31` 硬件路线时的 HAL 契约

1. **数字 UAC 耳机路线（S8 USB Host 之后）**：若采用原生 xHCI + UAC 暴露至 `AnnibaleAudio.driver`，拔出时须先停止对应 USB 设备的输入输出 I/O，再从 `kAudioPlugInPropertyDeviceList` 移除该 `kAudioDeviceTransportTypeUSB` 对象并发出 `PropertiesChanged`，由 `VirtualAudio` 自动将路由与音量恢复至 `OBJECT_SPEAKER`；若采用苹果原版 `AppleUSBAudio` + `usbaudiodxpc.driver`，需在 `mkjobs.py` 放行 `com.apple.usbaudiod` 并确认无 `Device_USB_Aspen` 端口残留。
2. **被动模拟附件路线（`fsa4480@42` SE3 只读探测验证通过之后）**：在 `OBJECT_CODEC` 增加受真实 UCSI `AudioAccessory (6)` 与开关状态驱动的 `'jack'` 属性（拔出置 `0`、插入置 `1`）并发出 `PropertiesChanged`，同时确保内核在拔出时恢复功放与 I2S 路由至扬声器。两条路线均不引入任何定时轮询或强制改写应用会话的绕过逻辑。
