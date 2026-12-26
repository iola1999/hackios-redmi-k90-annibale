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

## 7. 2026-12-26 根因定案与用户态 HAL 修复（#64、#41、#9、#36）

[#64](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/64) 在 v0.3.5 上复现了 `sound_test route` 返回 `0 outputs, volume 0.50` 与 `0 devices`，但直接写 `/dev/annibale-audio` 正常发声。[#41](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/41) 第三条评论定位到明确触发条件：在设置中开启 Siri 后立即出现外放无声、音量条置灰和语音备忘录约 1 秒自动停止，关闭 Siri 后无需清空数据卷即恢复。

反编译 iOS 26.6.2（`23G90`）的 `VirtualAudio.plugin` 并核对 [audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 后，先针对 `OBJECT_RECEIVER` 元素过滤与 `Codec` 16/24/48 kHz 采样率切换合入了两处 HAL 修复。Wave 2 真机轮（`kernel-12377-w2a-w2-r1`）确认关闭 Siri 的外放回归（`#64`）已解决，同时实测出开启 Siri 时的 `0 outputs / 0 devices`（`#41`）发生在 `Codec` 切至 `16000 Hz` 之前，排除了单一采样率拒绝假设。

### 7.1 开启 Siri 触发全局无声与音量条失效（#41、#9、#36）

- 持久化路径：开启 Siri 后状态写入数据卷 `darwin_var` 的 `/private/var/mobile/Library/Preferences/com.apple.assistant.support.plist`，解释了 [#9](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/9) 与 `#36` 重建数据卷后恢复的原因。
- 16 kHz 采样率链路（`23G90`）：Siri 启用后，`AVVoiceTriggerServer` 向 `VirtualAudioPlugIn` 写入 `{'spde', 'glob', 0} = 1`（解除 `mDisabledAltVADs` 中的 `altID` 6 与 7），`VirtualAudio` 在无共享硬件时可经 `sub_152B7C`（`0x1545d0` → `0xdb5b8` → `0x1fa260`）向 `"Codec"` 下发 `16000.0 Hz`。
- 16/24/48 kHz 支持（已实现）：已在 [audio_plugin_codec.inc](../../hackios-xnu-userland/userland/src/services/audio_plugin_codec.inc) 与 [audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 为 `"Codec"` 补齐 `16000 / 24000 / 48000 Hz` 离散采样率、时钟步进换算与 48 kHz 到 16/24 kHz 的盒式均值降采样。
- Wave 2 真机实测（`kernel-12377-w2a-w2-r1`）：在关闭 Siri 播放通过后，写入 `Assistant Enabled = True` 并重启 `audiomxd` / `corespeechd`，`sound_test route` 立即变为 `0 outputs, volume 0.50` 与 `0 devices`；`sound_test activate` 在 `36.9 ms` 内返回 `category=1 error=0` 与 `active=1 error=0`，但随后 48,000 帧写入 `Null_Device`，日志全程零条 `codec sample rate is 16000 Hz` 且零条 `annibale: audio: playing`；将 `Assistant Enabled` 改回 `False` 后立即恢复 `1 output Speaker`。
- 23G90 静态排障已排除项：反汇编 `AudioToolbox`（`AVVoiceTriggerServer.mm` `0x1bc32f614`）、`VirtualAudio.plugin` 与 `libAudioDSP.dylib` 确认，K90 上 `kern.exclaves_status == 0` 不会创建安全音频会话；`Device_Codec_Aspen::GetVolumeControl`（`0x14ef2c`）返回全局 `NullVolumeControl` 单例；`DeviceSpecificProperties`（`0x1195e0`）在缺少 `'fird'` 属性时直接跳过；`AUFIRFilter` 已存在于 `libAudioDSP.dylib`；`SubPortPolicy::SetActiveSubPorts`（`0x40151c`）仅在 4 声道降为 1 声道时等待 2 秒，与 `36.9 ms` 立即回落 `Null_Device` 的实测耗时不符。
- 可观测性缺口：Wave 2 实机日志中 `audio_plugin.c` 的 `UNKNOWN_TOLD = 64` 在 `OBJECT_RECEIVER 'aerE'` 处达到上限，掩盖了后续对 `OBJECT_CODEC` 的缺失属性探测，且该轮未采集 `audiomxd` 的 `os_log`。
- 下轮采样方案：已将 `UNKNOWN_TOLD` 扩至 `256`，并在 [audio_plugin_codec.inc](../../hackios-xnu-userland/userland/src/services/audio_plugin_codec.inc) 增加 `SetPropertyData` 拒绝记录、无效采样率打印与 `'ssrc'` 数据源变更日志；下一真机轮开启 `OSLOG="com.apple.audiomxd"` 即可直接定位 `VirtualAudio` / `MediaExperience` 丢弃 `Speaker` 路由的具体语句。

### 7.2 听筒设备忽略 `mElement` 引发重复无控件扬声器端口（#64）

- 故障机理：v0.3.5 引入的 `02a5323` 新增了 `OBJECT_RECEIVER`（`UID = "Receiver"`），原 `property()` 未校验 `AudioObjectPropertyAddress.mElement`。`Device_Receiver_Aspen::CreatePorts`（`0x4c31c8`）探测 `{'mute', 'outp', mElement = 1, 2, 3, 4, 5}` 时全部得到 `true`。
- 错误副作用：`0x4c4000`（`Device_Receiver_Aspen.cpp:1125`）在 `OBJECT_RECEIVER` 上误创建无静音和音量控件的第二个 `'pspk'`（`"Built-In Speaker"`）端口；`0x4c36b4`～`0x4c4880` 误建 `'phac'`（`mElement = 5`）并写入静音，把全局 `receiver_muted` 误置为 `1`。该无控件 `'pspk'` 端口位于 `PortManager` 优先链表尾部时，`Broadcast` 与 `Playback` 路由在查找 `'pspk'` 控件处抛异常并退回 `Null_Device`（`0 outputs, volume 0.50`）。
- 修复：在 [audio_plugin.c](../../hackios-xnu-userland/userland/src/services/audio_plugin.c) 的 `property()` 入口收紧 `mElement` 校验，仅允许 `OBJECT_RECEIVER` 在输出／全局作用域的音量与静音属性（`'volm'`、`'vmvc'`、`'vold'`、`'vdb#'`、`'mute'`）同时响应 `mElement == 0` 和 `mElement == 3`（`RECEIVER_ELEMENT`），其余全部对象与属性仅响应 `mElement == 0`。
- 通知与日志配套：修改 `OBJECT_RECEIVER` 音量或静音时同步向元素 `0` 和 `3` 发送 `PropertiesChanged` 通知；`unknown()` 去重键纳入 `mElement`。

### 7.3 离线校验、Wave 2 真机结果与下轮验收范围

- ✅ 宿主测试：`python3 tools/run-host-tests.py audio-plugin`（[test-audio-plugin.py](../../hackios-xnu-userland/tools/tests/test-audio-plugin.py) 全部 17 项 ASan/UBSan 用例，含 `element_boundaries`、`codec_siri_16k_rate_switch` 与 `diagnostic_visibility`）成功。
- ✅ 交叉语法检查：`xcrun --sdk iphoneos clang -arch arm64e -mios-version-min=17.0 -O1 -Wall -Wextra -Werror -fsyntax-only` 通过。
- ✅ Wave 2 真机验收（`#64` 关闭 Siri 场景，`kernel-12377-w2a-w2-r1`）：`sound_test route` 返回 `Speaker`，`sound_test activate route level 0.05 tone 1` 正常发声并排空，无重复 `'pspk'` 端口故障。
- ❌ Wave 2 真机复测（`#41` 开启 Siri 场景，`kernel-12377-w2a-w2-r1`）：设置 `Assistant Enabled = True` 后仍落回 `0 outputs / 0 devices` 与 `Null_Device`，且未触发 `16000 Hz` 切率日志；改回 `False` 即恢复 `Speaker`。
- 🔍 下轮真机采集与验收：打包带 `UNKNOWN_TOLD=256` 与 `SetPropertyData` 拒绝日志的 `AnnibaleAudio.driver`，在开启 `OSLOG="com.apple.audiomxd"`（匹配 `EXCEPTION|Route change|vspd|Borealis|SpeechDetection|Aggregate|failed|error|Codec`）的真机轮中切换 `Assistant Enabled = True` 采集完整错误行以定因 `#41`；同时复核关闭 Siri 下的语音备忘录超过 10 秒连续录音与蜂窝通话听筒／免提回归。
