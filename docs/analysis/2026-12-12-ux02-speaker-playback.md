# UX-02 与 M3：v0.2.8 扬声器无声与音量停在最高档（2026-12-12）

[GitHub #9](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9) 的两份 Spotify 无声日志都记录了播放状态，随后未见扬声器 HAL 启动或 AudioReach 周期计数继续增长。优先在原数据卷复测媒体会话和输出路由。音量减键失效由另一位用户报告，两种现象是否同源待确认。

## 1. 故障机和有声对照

- 原作者回退到澎湃 OS `OS4.0.6.0.XPKCNXM` 后确认两个 `modem` 分区一致。ADSP 在 460 ms 就绪，播放图启动，双路 TFA9866 上电，HAL 打开设备。原作者按音量减键时看到动画，音量停在最高档。[分区读数](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9#issuecomment-7582918920) · [启动记录](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9#issuecomment-7583063822) · [音量反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9#issuecomment-7594435241)
- 另一台 `OS4.0.7.0.XPKCNXM` 设备连续重启两次仍无声。反馈者重建 `darwin_var` 后听到了声音。下表行号来自[这台设备的三份附件](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9#issuecomment-7628816583)，时间为设备本地时间。

| 附件后缀 | 前台及播放状态 | 扬声器与 PCM |
|---|---|---|
| `silent-playback.log` | 3885 行 Spotify 进入前台，5000 行出现 `MediaPlaying` | 00:39:04 至 00:40:02 未见 `audio: playing`、后续功放上电或 `PCM periods` |
| `silent-after-reboot.log` | 3991 行 Spotify 进入前台，4382 行出现 `MediaPlaying` | 00:50:25 至 00:50:59 同样缺少上述记录 |
| `working.log` | 10292 行「设置」进入前台，12287 行出现 `mediaplaybackd` | 12290 行 `audio: playing`，12312 行功放上电，12472 行写入 2.45 秒、峰值 80%，12607 行 `sent 678 done 678`，无排空错误 |

三份附件各 1,316,691 字节。扣除 5,971 字节的 loader 日志与分隔符，恰好占满开头 256 KiB 和最近 1 MiB 的内核日志缓冲。首尾之间有缺口，两次 Spotify 进入前台都在保留的尾段内。有声日志缺少同一首歌的复播记录，无法据此确定数据卷中的故障文件。缓冲实现见 [loader_return.c](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c) 和 [compose_live_log](../../hackios-xnu-kernel/xnuloader/loader_02_platform_cpu_ufs_survey.inc)。

## 2. 如何解读播放和音量记录

- [音频插件](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 初始化时把默认值 `1.0` 下发给内核。三份日志开机都有 `0.000 dB under the loudest`。两份无声附件记录了音量加键，仍缺原作者按减键时的实际音量读数。
- `start_io` 在扬声器首个客户端启动时打印 `playing`，`stop_io` 在最后一个客户端停止时打印 `stopped after`。[内核写入统计](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio.c)等到至少 500 ms 没有新写入才汇总。判断播放中的数据流还要看 [AudioReach](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_reach.c) 的完成计数，首次完成和此后每 50 个周期各记一次，每周期 20 ms。
- XNU 12377.121.6 的 `bsd/sys/priv.h` 将 `1002` 定义为 `PRIV_GLOBAL_PROC_INFO`，用于查询其他用户的进程信息。[minisandbox](../../hackios-xnu-kernel/xnu/files/bsd/kern/kern_minimac.c) 按权限编号记录首次拒绝。`silent-playback.log` 第 3233 行和 `working.log` 第 3345 行均记录了 `audiomxd` 的这项拒绝。
- 用 `dsc.py` 核对 iOS 26.6.2（23G90）的 `MediaExperience`。`0x1b3be1810` 和 `0x1b3be1ee8` 经 `0x1b935fa20` 调用 `CFPreferencesCopyValue`，读取当前用户、任意主机的 `com.apple.mediaexperience` 域中的 `volumes` 和 `endpointTypeInfo`。这两个键可用于对照，故障机的实际值待采集。

## 3. 澎湃 OS 4 的固件与驱动

从 [4.0.6](https://miuiver.com/annibale-v4-0-6/) 和 [4.0.7](https://miuiver.com/annibale-v4-0-7/) 的完整卡刷包按范围读取 `payload.bin`。按 OTA 清单校验每个所取数据块的 SHA-256，完整还原并校验 `modem` 和 `vendor_dlkm`。`odm` 只取定位和读取功放配置所需的块。

| 检查项 | 结果 |
|---|---|
| `modem` | 4.0.6 镜像长 208,400,384 字节，按 FAT 声明的 211,812,352 字节补零后，SHA-256 与 [#9 两槽](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9#issuecomment-7582918920)及 [#10 的 A 槽](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10#issuecomment-7578607629)相同。[#10 曾报告音量归零仍出声](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10)。 |
| `adsp.mdt` 与分段 | 按 [fw_load_mdt](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_adsp_fw.inc) 的规则核对，两版各有 55 个加载段，占用范围均为 `0x4580000`。53 个带文件数据的段中有 30 个内容不同，段长和内存边界检查均通过。 |
| `adsp_dtb` | 两版各 1 个加载段，范围 `0x27000`，`adsp_dtb.b01` 内容一致，MDT 头不同。 |
| `tfa98xx.cnt` | 两版与项目留存的原厂配置逐字节一致，均为 1,400 字节，SHA-256 为 `52cf0e5c5b31d6eae1c05959f4b4a51eebdca3bb2d286acedbbf54b6bd4115db`。 |
| Android 内核模块 | 两版的 `tfa98xx_dlkm.ko`、`q6_dlkm.ko`、`audio_pkt_dlkm.ko` 和 `machine_dlkm.ko` 逐字节一致。`spf_core_dlkm.ko` 的差异限于构建标识、字符串表和符号表。 |

v0.2.8 的[发布清单](../../tools/release/build-release.py)和[合成脚本](../../tools/release/assemble.py)从 `--modem` 提取 Wi-Fi 文件。该发布包的 ADSP 固件由内核通过 [UFS FAT16](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ufs_rw.inc) 读取，功放使用 [XNU 驱动内的配置表](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_amp.c)。

同一份 4.0.6 `modem` 固件在两台设备上的出声结果不同。4.0.7 的反馈只提供了启动镜像摘要，实机 `modem` 内容仍待核对。

## 4. 在原数据卷上复测

[#10 的另一条反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10#issuecomment-7608078041)提到，用户尝试「还原所有设置」后，手机在开机进度条停留超过 20 分钟。复测时保留原数据卷和当前设置。

先复现原曲，暂停后等 2 秒，在 iOS 运行中取 `oem log` 和 `get_staged`。同次开机用固定的本地媒体复测，在播放中按一次音量减键，记录按键前后的音量和所选输出设备。每段单独保存日志，减少环形缓冲覆盖。

在仓库根目录用[命令通道](../../tools/k90auto/rsh.py)检查原路由，再运行[零幅播放测试](../../hackios-xnu-userland/userland/src/tests/sound_test.c)。`activate` 会主动申请播放会话，安排在原场景取完日志之后。

```sh
python3 tools/k90auto/rsh.py - '/annibale/bin/sound_test --deadline 15 route'
python3 tools/k90auto/rsh.py - '/annibale/bin/sound_test --deadline 25 activate route level 0 tone 3'
```

只有发布包时可在电脑上直接使用 Fastboot。插线开机，进入 iOS 后执行第一条命令。记录返回的序号，等待 30 秒，再执行后两条。在 `audio-test.log` 中按序号查 `annsh` 的输出和退出码。测试前暂停其他播放。

```sh
fastboot -s xnuloader oem "sh /annibale/bin/sound_test --deadline 25 route activate route level 0 tone 3"
fastboot -s xnuloader oem log
fastboot -s xnuloader get_staged audio-test.log
```

对照[已有冷启动结果](2026-11-11-multimedia-validation.md#32-冷启动音频的阶段与排空诊断)，检查 `Speaker`、`accepted=144000 wanted=144000`、停止与释放结果，以及内核 `sent` 和 `done` 是否相等。零幅测试只验证会话和数据传输，实际出声仍以原曲和本地媒体为准。

会话激活失败或输出设备异常时，查 `audiomxd` 的路由选择和偏好读取。若只有 Spotify 失败，查该次播放的输出目标和解码进度。若已持续写入非静音 PCM，再查 DSP 完成计数与双路功放状态。验收条件见[多媒体待办](../backlog/multimedia.md)。

## 5. 本机复现结果（2026-12-12，repro2–9）

设备为长期运行的 `v0.2.8-i10c`（`f7fa332e`），原数据卷保留。先静默后带声，`level 0.05` 短音的内核峰值基线为 3%。全部轮次未复现 #9 的无声模式，证据在 `docs/progress/evidence/2026-12-12-ux02-repro2/` 至 `repro9/`。

| 轮次 | 动作 | 结果 |
|---|---|---|
| repro2 | 零幅 activate 与静音视频 | HAL 启动，PCM `sent 651→1151`，route 与偏好不变 |
| repro3 | 带声 2 秒短音，空闲单按往返 | writes 记录声音段峰值 3%，双路功放上电，往返后偏好精确恢复 |
| repro4 | tone 播放中减键 | 偏好 −0.0625，内核无新音量行，对照短音峰值由 3% 降为 1% |
| repro5 | 空闲约 9 分钟后连按加键 9 次 | 事件抵达 SpringBoard，媒体音量与偏好全文不变，门槛停机 |
| repro6 | 播放中、停后 1 秒、静置 109 秒后加键 | 前两类各 +0.0625，静置后增量为 0，恢复后逐值回到基线 |
| repro7 | `cc.bili` 冷启动到列表页 | 无音频流，退出后回归短音峰值仍为 3% |
| repro8 | `cc.bili` 应用内播放 | HAL 启动，PCM 推进至 `sent 12801`，home 后冻结，播放中减键 −0.0625 |
| repro9 | 整机重启冷启动 | 就绪后约 8 秒短音完整，`cc.bili` 冷启动播放完整，偏好跨重启保持并精确恢复 |

音量键的作用对象取决于最近的音频会话。播放中与停止后 32 秒内按键改变媒体音量，偏好每按变化 ±0.0625 且小数残差不变。静置 109 秒与约 9 分钟后加键不改变媒体音量，偏好全文逐键一致。这与 #9 原作者的症状同向：会话未激活时按键动画存在，媒体音量停在原值。本机按键经 `/dev/annibale-touch` 注入，与物理按键共用下游输入记录，物理 GPIO 路径未单独对照。

分贝控制的两种模式仍未确定触发条件。12 月各轮中，VirtualAudio 只在会话激活时把 HAL 音量控制设为满档，内核下发值恒为 `0.000 dB`，档位变化出现在软件缩放上。11 月 `b5r63` 与 `b5r64` 在新建轮次数据卷上观察到播放中按键使内核值从 `1.000` 降到 `0.457`。插件头注释已按两次观察的适用条件更新，内核增益在 12 月轮次中恒为控制值再加 3 dB 的软件衰减。

仍未测的段落是 Spotify 本体（主机没有可用的 IPA）与故障机数据卷上的偏好实测值。下一步在故障机保留原数据卷，用 `tools/k90auto/fetch.py` 取 `/private/var/mobile/Library/Preferences/com.apple.mediaexperience.plist`，与 §2 的两份附件和本机快照逐键对照，再用同一播放应用复测。

## 6. 音量归零仍出声与音量条延迟

2026-12-14 在 [#9](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9#issuecomment-7689488056) 关联 [#10](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10) 的两项反馈：音量归零仍出声、[进入桌面约 10 秒后才显示音量条](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10#issuecomment-7608078041)。两项都缺少发生时的音频会话记录。

- 媒体播放中先确认输出为扬声器，记录控制中心媒体音量、实际路由音量和听到的声音类型。区分媒体声、铃声和通知声。
- [音频插件](../../hackios-xnu-userland/userland/src/services/audio_plugin.c)在收到显式静音或音量小于等于零时下发静音标记。[AudioReach](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_reach.c) 的 `fill_period_slot` 在静音时将左右声道样本写零。若走 §5 的软件缩放路径，还需看进入驱动的 PCM 峰值。
- 音量条单独计时，分别记录桌面可交互、首次按键事件、首次出现音量条和首个播放会话的时刻。原设备已经重建数据卷，现有记录无法还原当时的偏好值。

## 7. 2026-12-26 至 2026-12-27 根因定案与修复（#64、#41、#9、#36）

[#64](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/64) 在 v0.3.5 上复现了 `sound_test route` 返回 `0 outputs, volume 0.50` 与 `0 devices`，但直接写 `/dev/annibale-audio` 正常发声。[#41](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/41) 第三条评论定位到明确触发条件：在设置中开启 Siri 后立即出现外放无声、音量条置灰和语音备忘录约 1 秒自动停止，关闭 Siri 后无需清空数据卷即恢复。

经反编译 iOS 26.6.2（`23G90`）的 `VirtualAudio.plugin`、`libMobileGestalt.dylib` 与实机 `audiomxd` 日志，两类故障已全部定因：关闭 Siri 场景的无声（`#64`）源于 [audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 中 `OBJECT_RECEIVER` 忽略 `mElement` 产生重复无控件 `'pspk'` 端口；开启 Siri 场景的全局无声（`#41`、`#9`、`#36`）源于设备树 `/product/audio` 缺少 `supports-barge-in = <u32 1>`，导致 `VirtualAudio` 选用缺少 `'fiid'` 属性声明的 `beam_mic_voice_recognition.dspg` 并中止整条 MultiRoute。

### 7.1 开启 Siri 触发全局无声与音量条失效（#41、#9、#36）

- 持久化路径：开启 Siri 后状态写入数据卷 `darwin_var` 的 `/private/var/mobile/Library/Preferences/com.apple.assistant.support.plist`，解释了 [#9](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9) 与 `#36` 重建数据卷后恢复的原因。
- 16 kHz 采样率配套（已实现）：已在 [audio_plugin_codec.inc](../../hackios-xnu-userland/userland/src/services/audio_plugin_codec.inc) 与 [audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 为 `"Codec"` 补齐 `16000 / 24000 / 48000 Hz` 离散采样率、时钟步进换算与 48 kHz 到 16/24 kHz 的盒式均值降采样，并将 `UNKNOWN_TOLD` 扩至 `256` 同时记录 `SetPropertyData` 拒绝项。
- Wave 5 真机 `audiomxd` 日志定因（`OSLOG="com.apple.audiomxd"`）：开启 Siri 时 `AnnibaleAudio.driver` 零条 `set rejected`，全部 13 个 `VirtualAudio_Ports`（含 `pspk`、`pstp`、`pmbi`、`prec`）与关闭 Siri 场景完全一致。但在 MultiRoute 包含 `crec/vrom`（`vspd` 语音检测）时，`RoutingHandler_Record_N51.cpp:117` 在 `Codec`（`pmbi`）上实例化了 `beam_mic_voice_recognition`。
- 异常抛出链路：`AID8023/VAD/graph_configurations.plist` 为 `beamformed_mic_voice_recognition` 声明了 `ddpr: [('pmbi', 'fiid')]`，`RouteUtilities.cpp:366` 据此向 DSP 图写入属性 `'fiid'`，但 `AID8023/VAD/beam_mic_voice_recognition.dspg` 并未声明 `property fiid`。
- 路由中止后果：`AUDSPGraph`（`Graph.cpp:2511`）抛出 `Code=1702388592 ('excp') "graph property 'fiid' does not exist"`，`DSPChain.mm:865` 抛 `std::logic_error`，`RoutingManager.cpp:3520` 捕获后中止整个 MultiRoute（含 `vdef -> Speaker`）并回退至 `Null_Device`（仅保留 `vdef`/`vzzz`/`vhaw`/`vlqd` 4 个 VAD，`0 outputs, volume 0.50`）。
- 开关对照解释：关闭 Siri 时，`AVVoiceTriggerServer` 在约 40 ms 后发送移除禁用策略命令将 `crec/vrom` 移出 MultiRoute，剩余 7 个 VAD 与 `Speaker` 正常建链；开启 Siri 时每次路由重配都保留 `crec/vrom`，反复在同一异常处中止并停留在 `Null_Device`。
- 原生契约差异（V57AP / `AID8023`）：反汇编 `VirtualAudio`（`0x474b80`、`0x48eda4`、`0x493760`、`0x47e110`）确认其查询 `MGGetBoolAnswer("DeviceSupportsSiriBargeIn")`。该键为真时，`VirtualAudio` 跳过加载 `beamformed_mic_voice_recognition`，`crec/vrom` 改用 `siri_barge_in`（`mic_voice_recognition.dspg`，4 声道 `pmbi` + 2 声道 `pstp`，无 `'fiid'` 属性），非 barge-in 的 `'beam'` 路径改映射 `beamformed_mic_voice_messages`（`beam_mic_voice_messages.dspg` 已声明 `property fiid` 并连至 `built_in_mic_hardware` 的 `ftrd`）。
- 设备树来源：`libMobileGestalt.dylib`（`0x1b22c5a88` → `0x1b22abebc`）从 `IODeviceTree:/product/audio/supports-barge-in` 读取 4 字节小端 `CFData`（`<01 00 00 00>`）。V57AP 原厂 `DeviceTree.v57ap.bin` 在 `/product/audio` 下同时包含 `acoustic-id = 8023` 与 `supports-barge-in = 1`，而此前 [mkidentity.py](../../hackios-xnu-kernel/xnuloader/mkidentity.py) 仅复制了 `acoustic-id`。继续省略 `supports-concurrent-hp-lp-mics` 可保持 `VirtualAudio` `0x2fcc84` 返回假，不要求不存在的 `AOP Audio-1` 设备。
- Loader 设备树修复：更新 [mkidentity.py](../../hackios-xnu-kernel/xnuloader/mkidentity.py) 与 [identity_v57.h](../../hackios-xnu-kernel/xnuloader/identity_v57.h)，在 `--audio` 下同步提取并携带 4 字节 `supports-barge-in`。
- 内核兼容修复：在 [GenericARMPE.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/GenericARMPE.cpp) 的 `GenericARMPE::start()` 中新增 `publishAudioProperties()`（沿用 `publishImage4Properties()` 模式），当 `/product/audio` 存在且 `acoustic-id == 8023` 且缺失 `supports-barge-in` 时补齐 4 字节 `OSData(<u32 1>)`。该逻辑使未重刷驻留 loader 的现有设备立即生效，且 `init_mount.inc` 每次开机都会清理 `com.apple.MobileGestalt.plist` 缓存。
- 副作用核查：核对 23G90 DSC 与根文件系统确认，`mic_voice_recognition.dspg` 与 `beam_mic_voice_messages.dspg` 引用的全部 AudioUnit 4CC（`nbeq`、`sdly`、`ecso`、`drev`、`dnos`、`nnrs`、`nnsp`、`spro`、`bmfd`、`clsl`、`bem2`、`agc2`、`sfcl`、`fxgn`、`firf`）均存在于 `libAudioDSP.dylib`／`libEmbeddedSystemAUs.dylib`。全部 `AID8023/AU/*.plist` 与 `VAD/*` 调音文件齐全，[audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 已提供 4 声道 `Codec` 与 2 声道 `Speaker` `pstp` 静默输入读取。

### 7.2 听筒设备忽略 `mElement` 引发重复无控件扬声器端口（#64）

- 故障机理：v0.3.5 引入的 `02a5323` 新增了 `OBJECT_RECEIVER`（`UID = "Receiver"`），原 `property()` 未校验 `AudioObjectPropertyAddress.mElement`。`Device_Receiver_Aspen::CreatePorts`（`0x4c31c8`）探测 `{'mute', 'outp', mElement = 1, 2, 3, 4, 5}` 时全部得到 `true`。
- 错误副作用：`0x4c4000`（`Device_Receiver_Aspen.cpp:1125`）在 `OBJECT_RECEIVER` 上误创建无静音和音量控件的第二个 `'pspk'`（`"Built-In Speaker"`）端口；`0x4c36b4`～`0x4c4880` 误建 `'phac'`（`mElement = 5`）并写入静音，把全局 `receiver_muted` 误置为 `1`。该无控件 `'pspk'` 端口位于 `PortManager` 优先链表尾部时，`Broadcast` 与 `Playback` 路由在查找 `'pspk'` 控件处抛异常并退回 `Null_Device`（`0 outputs, volume 0.50`）。
- 修复：在 [audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 的 `property()` 入口收紧 `mElement` 校验，仅允许 `OBJECT_RECEIVER` 在输出／全局作用域的音量与静音属性（`'volm'`、`'vmvc'`、`'vold'`、`'vdb#'`、`'mute'`）同时响应 `mElement == 0` 和 `mElement == 3`（`RECEIVER_ELEMENT`），其余全部对象与属性仅响应 `mElement == 0`。
- 通知与日志配套：修改 `OBJECT_RECEIVER` 音量或静音时同步向元素 `0` 和 `3` 发送 `PropertiesChanged` 通知；`unknown()` 去重键纳入 `mElement`。

### 7.3 离线校验与真机验证状态

- ✅ 宿主测试（HAL）：`python3 tools/run-host-tests.py audio-plugin`（[test-audio-plugin.py](../../hackios-xnu-userland/tools/tests/test-audio-plugin.py) 全部 17 项 ASan/UBSan 用例）成功。
- ✅ 宿主测试（设备树音频身份）：`python3 tools/run-host-tests.py loader-identity-audio`（[test-loader-identity-audio.py](../../hackios-xnu-kernel/tools/tests/test-loader-identity-audio.py) 覆盖 `mkidentity.py`、`identity_v57.h` 固件还原、loader DT 生成与 `GenericARMPE::publishAudioProperties()` ASan/UBSan 用例）成功。
- ✅ 交叉编译检查：XNU 12377 `arm64` `GenericARMPE.cpp` 语法检查、iPhoneOS `arm64e` `audio_plugin.c` 语法检查与 UEFI loader AArch64 构建校验通过。
- ✅ 真机验收（`#64` 关闭 Siri 场景）：Wave 2（`kernel-12377-w2a-w2-r1`）与 Wave 5 均确认关闭 Siri 下 `sound_test route` 返回 `1 output Speaker` 且无重复 `'pspk'` 故障。
- 🔍 待真机复核（`#41` 开启 Siri 静默验证）：刷入含 `publishAudioProperties()` 的 Wave 5B 内核后，开启 `Assistant Enabled = true` 并重启 `audiomxd`，静默执行 `sound_test --deadline 15 route` 与 `OSLOG="com.apple.audiomxd"` 采集，确认返回 `1 output Speaker`、`1 device` 且无 `beam_mic_voice_recognition` `'fiid'` 异常。

## 8. 2026-12-28 M3（归零）与 M21（冷启动音量条延迟）静态审计与契约补齐

复核 [#10](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10) 历史反馈与 23G90 原厂音频／SpringBoard 二进制：[#10 原报告者已在 v0.3.3](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10#issuecomment-7840417496) 确认冷启动后可直接显示音量条且音量为零时无声。逐层审计 `AID8023`、`VirtualAudio.plugin`、`CoreAudio.framework`、`SpringBoard.framework`、`AnnibaleAudio.driver` 与 `AudioReach` 内核通路后，确认并修复三处静音／边界缺口。

### 8.1 M3（归零）：软件音量曲线与 HAL／内核静音缺口

- **`AID8023` `AUVolumeTaper` 曲线核对**：解码 23G90 `AID8023/VAD/speaker_*.austrip` 中 `robbievolt_8_20_25` 预设确认，`AUVolumeTaper` 将 `AutoMuteThreshold`（参数 `6`）设为 `-83.040001 dB`，滑块归零点（参数 `0x400`）设为 `-83.040459 dB`（低于自动静音阈值），在软件音量模式下输出数字零；`speaker_general.dspg` 未声明静音参数，因此 `SoftwareVolumeCommand_VolumeTaper_Graph::SetMute()`（`VirtualAudio` `0x264cf4`）为空操作，静音完全依赖 `AUVolumeTaper` 自动静音与物理 HAL 静音控件。
- **`CoreAudio` `HALS_PlugInControl` 静音控件缺口（已修复）**：反汇编 23G90 `CoreAudio.framework` 确认 `HALS_PlugInControl::GetPropertyData/SetPropertyData`（`0x1e21ca16c`／`0x1e21c92ac`）通过 `kAudioObjectPropertyControlList` 中的 `kAudioMuteControlClassID`（`'mute'`、基类 `'togl'`、属性 `'bcvl'`）管理插件静音控件。原 [audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 仅在设备对象上响应 `'mute'`，未导出 `OBJECT_SPEAKER_MUTE` 与 `OBJECT_RECEIVER_MUTE`。
- **静音控件实现与 `#64` 边界保持**：本次拆分 [audio_plugin_controls.inc](../../hackios-xnu-userland/userland/src/services/audio_plugin_controls.inc)，为扬声器与听筒同时导出音量与静音子控件并保持与设备 `'mute'` 及 `RECEIVER_ELEMENT=3` 双向同步，同时维持 `OBJECT_RECEIVER` 元素 `1/2/4/5` 的 `#64` 隔离不变。
- **非有限浮点拦截（已修复）**：原 `audio_plugin.c` 的 `scalar_to_db`、`db_to_scalar` 与 `set_property_data_inner()` 未拦截 `NaN`，`NaN` 写入会被当成未静音的 `0 dB` 满音量下发；现对 `NaN` 写入返回 `kAudioHardwareIllegalOperationError`，转换查询失败静默。
- **内核静音立即唤醒（已修复）**：内核 [annibale_audio.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio.c) 与 [annibale_audio_reach.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_audio_reach.c) 新增无锁 `annibale_audio_reach_wake()`，`ANNIBALE_AUDIO_SET_VOLUME` 到达后立即唤醒休眠或播放中的 `reach_feeder_thread()` 应用 `ANNIBALE_GUARD_SILENT` 与功放 `AMPE=0`，无需等待下一拍或新 PCM。

### 8.2 M21：冷启动音量条延迟的门控链路定位

- **`SpringBoard` 与 `audiomxd` 启动门控**：反汇编 23G90 `SpringBoard.framework` 确认 `SBVolumeControl`（`0x224c4848c`、`0x22446d868`）在 `SBLockScreenManager` 初始化完成且 `SBAVSystemControllerCache`（`0x22431cc40`）从按需拉起的 `audiomxd` 获取 `activeCategoryName` 之前会拒绝音量增量请求；同时 `input26` 需完成 `"Annibale buttons"` HID 服务注册。
- **K90 冷启动实测时间轴**：核对两轮真实冷启动日志确认，`s010.log` 中 `input26` 在早启动后 `+3.17 s` 注册按键服务、`audiomxd` 在 `+3.91 s` 打开 `AnnibaleAudio.driver` 并在 `+4.76 s` 完成初始化；`s034.log` 中 `audiomxd` 在 `sb26: unlock boot` 前 `3.8 s` 已完成 HAL 初始化，而 `FBSystemShell` 交互就绪（`sb26: boot overlay idle hold ended`）位于解锁后 `+11.7 s`（属于 `X3` 开机遮罩收起时序，与音频 HAL 初始化无关）。[AnnibaleAudio.driver](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 初始化本身无阻塞，且本次补齐 `StartIO` 延迟重开 `/dev/annibale-audio` 的恢复路径。
- **验证与待测范围**：宿主测试 `test-audio-plugin.py`（21 项 ASan/UBSan 用例）、`test-audio-drain.py`（含 `mute-wakeup` ASan/UBSan 用例）与 `test-audioreach-routing.py` 全部通过，真实 XNU 12377 `arm64` 与 iPhoneOS `arm64e` 语法检查零报错。后续真机静默验证确认 `sound_test route`、`'ctrl'`/`'bcvl'` 静音读写与冷启动后按键到音量条时间。
