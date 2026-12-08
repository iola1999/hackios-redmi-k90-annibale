# M20：播放加录音路由缺输入设备，游戏声音停止并在开局卡死

适用版本：iOS 26.6.2（23G90），loader 身份 V57（`acoustic-id` 8023），王者荣耀 `com.tencent.smoba` 12.1.1.1。日期 2026-12-08。

## 1. 现象

- 进入游戏大厅约 10 秒后声音停止，之后不再恢复。用户记录的三次时刻为 21:30:34、21:33:34、21:37:15，其中两次没有任何操作。
- 进入训练营对局时，画面动一下后立即卡死。

## 2. 卡死与声音停止的关系

本批在卡死进程上读取线程栈（地址为 UnityFramework 内偏移）：

- 主线程在 `+0xad48cd0` 向全局 `+0x132c16a8` 处的音频服务提交类型 1 的请求，随后在 `+0xadd49a4` 等信号量。
- 结果回调 `+0xad47898` 负责保存结果并发信号，一直没有执行。
- 游戏音频引擎（Wwise 系，符号带 `ak_rpmalloc_*`）的音频线程停在 `+0xad90060` 等待自己的信号量；`AURemoteIO::IOThread` 空闲。

音频输出停止后，音频引擎不再推进，开局时的同步音频调用等不到结果，主线程随之卡死。插件日志为 `stopped after 49.94 s (0 frames not taken)`，插件和内核都没有拒绝写入。

## 3. 根因

21:37:15 的 audiomxd 日志显示，游戏把会话切到播放加录音（`PlayAndRecord_NoBluetooth_DefaultToSpeaker`），路由在激活输入时失败：

```text
VirtualAudio_PlugIn.mm:4270  Parsed RouteConfiguration: [ [ Category: 'cpar'; Mode: 'imdf' ]; Disallowed Port Types: { 'phpb', 'pmbt', 'prec' }; ... ]
RoutingHandler_PlaybackAndRecord_GenericConfig1.cpp:202   EXCEPTION (kAudioHardwareUnspecifiedError): "could not get input device"
RoutingManager.cpp:3524  Routing is not supported: attempt to activate the routes failed.
```

VirtualAudio 的判定（`/Library/Audio/Plug-Ins/HAL/VirtualAudio.plugin/VirtualAudio` 反汇编）：

- 播放加录音处理函数 `sub_E92C0` 找到名为 `Codec` 的设备，解析输入子端口对应的数据源列表，再拿 Codec 的最大输入声道数（设备对象 `+0x39C`）比较。声道数小于列表长度时在 `0xeb850` 抛出上面的异常。
- 最大输入声道数在构造函数 `0x2ac40c` 处默认写为 2。设备初始化在 `0x2a3ad0`–`0x2a3b74` 读取 `'MCCs'`（`glob`，element 0）返回的字典，用其中的 `MaxInputChannelCount` 覆盖默认值。
- `acoustic-id` 8023 选中的换能器库把每个内置麦克风子端口展开为 4 个数据源 `'imic'`、`'smic'`、`'fmic'`、`'lmic'`（列表在 `0x50ac30`）。
- 插件的 Codec 原先只有 1 个输入声道，也没有 `'MCCs'`，按默认值 2 比较，小于 4，路由失败。

11-24 的 M8 录音验收在 `acoustic-id` 补进设备树之前进行。补上之前 VirtualAudio 把产品判成 Unknown（见 [11-29 交接](../progress/2026-11-29-handoff.md)），使用的是另一套换能器库。内核 `cae66523` 补上 8023 之后，同一播放加录音路由开始失败。`record_test` 在本批修复前的同一开机内同样取不到输入。

## 4. 修复

用户态 `e9f7c2e`，新文件 `userland/src/services/audio_plugin_codec.inc`（从 `audio_plugin.c` 拆出 Codec 部分）：

- Codec 输入流改为 4 声道，数据源依次为 `'imic'`、`'smic'`、`'fmic'`、`'lmic'`，`'emic'` 保持原样可选。
- 新增 `'MCCs'`，返回 `{MaxInputChannelCount: 4}`，并在 `'cust'` 里声明为属性列表（`'plst'`）。
- `'ssrc'` 接受 1 至 4 个数据源，原样回读，并发出属性变更通知。
- 内核目前只采集主麦克风（DMIC0，`/dev/annibale-mic`），它的样本写入全部 4 个声道。其余麦克风接入前，4 个声道内容相同。

## 5. 验证

- 宿主：`hackios-xnu-userland/tools/tests/test-audio-plugin.py` 新增 `codec_four_mics`，覆盖 4 声道格式、`'MCCs'`、`'cust'`、`'ssrc'` 读写与通知，以及单声道样本铺满 4 个声道。13 项全部成功。
- 真机 `kernel-12377-vol1208-codec4`：`record_test 3 speaker`（与游戏相同的默认扬声器选项）的路由输入为 1 个内置麦克风，录满 3.00 s；`record_test 3` 同样录满。audiomxd 日志没有路由异常。
- 用户实测：大厅声音没有再停；训练营对局不再卡死，帧率约 40 fps，有渲染异常待截图。

## 6. 遗留

- 开机后第一次打开 `/dev/annibale-mic` 被拒（`dmic: mic open refused: pid 65 (audiomxd) err 0`），插件退回读取 `/dev/annibale-audio`，仍拿到 3.78 s 样本。第二次打开正常。首开失败的原因未查。
- 录音文件电平为 -15 至 -19 dBFS RMS，峰值约 29000；同次内核侧峰值约 2000–2460。中间的增益来自 VirtualAudio 输入处理链还是 4 声道叠加，未核对。
- `sub_440EB8` 另有一处 "could not get input device"，未核对是否属于录音（Record）处理函数。语音备忘录（UX-12）若走同一检查，本修复同样适用，待原场景验收。
- `'emic'` 在 VirtualAudio 中对应有线麦克风端口，K90 没有耳机孔，保留与否待核。
- `audio_plugin.c` 文件头仍按 iPhone X（D22）的路由表与调音链描述，当前身份为 V57／AID8023，待核对后更新。
