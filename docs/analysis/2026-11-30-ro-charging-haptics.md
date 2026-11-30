# 充电触感与苹果马达模型只读分析

适用版本：iOS 26.6.2（23G90）、iPhone18,3／V57AP。分析日期：2026-11-30。范围：powerd、SpringBoard、PowerUI、UIKitCore、audiomxd、AudioToolbox、VirtualAudio、CoreHaptics、libAudioDSP、AHAP/CAF/AID8023 调音文件、launchd plist 与 V57AP 设备树；不修改代码，不触碰设备。

## 1. 核对

分析会话的主 agent 抽查了四条「已确认」结论，结果一致：

1. SpringBoard `sub_2243FC7D4`：决策与门包含 `chargingChimeEnabled`、启动转换状态和 `_powerSourceWantsToPlayChime`，日志为 `Should chime: %{BOOL}u, charging enabled: %{BOOL}u, _powerSourceWantsToPlayChime: %{BOOL}u`；条件成立时经 `soundWithFeedbackEventType:` 与 `playSoundWithDefaultEnvironment:` 播放。
2. powerd `sub_10000A584`：`Show Charging UI` 与 `Play Charging Chime` 属于电源描述字典的写入逻辑。
3. AudioToolbox `sub_1BC41B010`：`result+80` 与 `result+81` 两个标志都为 1 时才执行 `result+112` 对象 vtable+48 的闭包。
4. `com.apple.audio.hapticd` cfstring（0x1f30a9c28）的唯一 xref 在 AudioToolbox `sub_1BC3E6EA4`（0x1bc3e7378）。

主会话审阅时另核对两处：

1. SpringBoard `sub_2243FC7D4` 反汇编：0x2243fc940 `MOV W2, #0x3EB` 后调用 `soundWithFeedbackEventType:`；0x2243fc954 读 `self+0x61` 并 `TST W8, #0xC`，非零时经 `SBLogAccessory` 打 `Play chime for internal charging accessory`，再在 0x2243fc9ac 以 `MOV W2, #0x3FC` 重新取声音。事件 1003 与 1020 两个常量都已确认。
2. rootfs `Library/Audio/Tunings/Generic/Haptics/SystemSounds/Library/systemsoundhapticpatterns.plist` 把 `1106` 映射到 `SystemSounds/Patterns/ConnectedToPower.ahap`；该 AHAP 为 0 s 起 0.4 s `HapticContinuous`，Intensity 1、Sharpness 0.422601，包络 0.06 s 到 0.53、0.111 s 到 1。与第 2 节 2.5 一致。

## 2. 充电触感触发链与资源参数


分析对象：iOS 26.6.2（23G90，iPhone18,3 dyld_shared_cache 与 rootfs）。地址除注明外均为**共享缓存地址**（抽出的 powerd 用其自身 vmaddr 0x100000000 基址，单独注明）。

### 1. 触发链总结论

**已确认**：插上充电线时的触感/提示音由 **SpringBoard**（`SpringBoard.framework` 装入 SpringBoard 进程）触发，链路为：

1. powerd 在每个电源的电源描述字典里发布布尔键 `Play Charging Chime` / `Show Charging UI`（IOPS 电源信息）。
2. SpringBoard 的充电控制器（init 实现于共享缓存 `0x2243f9d9c`）通过 `_enumeratePowerSourcesWithBlock:` 枚举 IOPS 电源，对每个电源的 `Play Charging Chime` 做 **NO→YES 边沿检测**。
3. 边沿命中后，经无线/有线判断，调用 `playChargingChimeIfAppropriate`（实现于共享缓存 `0x2243fc7d4`）。
4. 该实现做三重与门：`chargingChimeEnabled`（设置项）& 启动转换状态位 & `_powerSourceWantsToPlayChime` 边沿标志，然后用 `+[SBUISound soundWithFeedbackEventType:]` 取反馈事件 **1003（0x3eb，默认）或 1020（0x3fc，特定机型位）**，再交 `-[SBSoundController playSoundWithDefaultEnvironment:]` 播放。
5. 事件到资源的映射在 UIKitCore `_UICustomDiscreteFeedback` 内：事件 1003 间接落到**系统声音 ID 1106（0x452）**；事件 1020 落到 `Single_0ms_S10_charge_500ms-D52-D53-D54.ahap` 加两段 WAV 的组合模式。

powerd、PowerUI 均不播放：powerd 只发布状态键；PowerUI 框架全是智能充电（ML）逻辑，无触感/提示音触发代码。

### 2. 已确认（有反编译或数据出处）

#### 2.1 powerd 只发布状态键，`Play Charging Chime` / `Show Charging UI` 是电源描述字典的 CFDictionary 键

二进制：`rootfs/System/Library/CoreServices/powerd.bundle/powerd`（抽出库地址空间，基址 0x100000000）。

- 两字符串在 `__cfstring`（0x10009fae8 / 0x10009fb08），各仅一处引用，都在 `sub_10000A584`（电源描述字典构造函数）内：

```
0x10000abac  ADRL X1, cfstr_ShowChargingUi   ; key
0x10000abb4  MOV X0, X19                      ; theDict
0x10000abb8  BL  _CFDictionarySetValue
...
0x10000abe4  ADRL X1, cfstr_PlayChargingCh   ; key
0x10000abf0  BL  _CFDictionarySetValue
```

取值由电源状态半字（X21+0x10）的比特现场重算：`Show Charging UI` 由 bit1（AppleRawExternalConnected）等条件置位，`Play Charging Chime` 由 bit0（ExternalConnected）等条件置位，写为 CFBoolean。结论：这两个字符串是 **IOPSCopyPowerSourcesInfo 风格电源描述字典的键**，由消费方读取，未用作 XPC 方法键或日志串；
  - 也不能按残留处理，因为存在实际写入逻辑。`adapterDetails`（cfstr 0x10009d008）在 `sub_100009BF4` 中从 IORegistry 电源属性读出并传入 `sub_10000BCC8`；后者在适配器详情变化时投递通知 **`com.apple.system.powermanagement.poweradapter`**（字符串在 powerd 0x10007c95b，调用 `sub_100063210(..., "com.apple.system.powermanagement.poweradapter")` 于 0x10000bdc0）。

#### 2.2 SpringBoard 对 `Play Charging Chime` 做逐电源边沿检测

共享缓存 `SpringBoard.framework/SpringBoard`（基址 0x2241af000）：

- 键 cfstring：`Power Source ID` @0x28331bb28（字符串 0x224e07261）、`Play Charging Chime` @0x28331bb48（字符串 0x224e07271）。
- 块函数 `0x2243fc5a0`（被 `_enumeratePowerSourcesWithBlock:` 枚举块 0x2243fc718 等使用）反汇编：

```
0x2243fc5f0  add x2, x2, #0xb48   ; "Play Charging Chime"
0x2243fc5f8  bl  objectForKeyedSubscript:
0x2243fc608  bl  boolValue          -> w21 (新值)
0x2243fc61c  bl  objectForKeyedSubscript:  ; 在状态字典里查同一电源旧值
0x2243fc630  bl  boolValue          -> w22 (旧值)
0x2243fc63c  cbz  w21, ...
0x2243fc640  tbnz w22, #0, ...      ; 新=YES 且旧≠YES 时:
0x2243fc650  strb w9, [x8, #0x18]   ; 置捕获标志字节 = 1
0x2243fc66c  ...setObject:forKeyedSubscript: ; 新值写回状态字典
```

即按 `Power Source ID` 记录上次的布尔，只有 NO→YES 跳变才置位播放标志。状态字典在 init（0x2243f9d9c）中创建于 self+0xc0，初始为空。

- init（0x2243f9d9c）同时：`setBatteryMonitoringEnabled:1`、`addBatteryDeviceObserver:queue:`（经 UIKit UIDevice 电池监控链路接收电源变化），并注册 `com.apple.system.powersources.timeremaining` 通知块。UIKitCore 侧 UIDevice 电池链（共享缓存 0x189449410 起）读取 `ExternalConnected`/`IsCharging`/`MaxCapacity` 并广播 `batteryStatusDidChange:`，与 SpringBoard 的 observer 注册对应。触发输入通道 = **IOPS 电源信息（notify + 枚举）**，未见 XPC 专用消息。

#### 2.3 播放决策与播放调用（核心证据）

`playChargingChimeIfAppropriate` 的实现（共享缓存 0x2243fc7d4；该函数在 `__objc_methlist` 中有方法表项 @0x224d6b23c，与 init 的表项 @0x224d6b170 同属一个类的方法表邻区；选择器归属依行为与调用图推断）关键片段：

```
0x2243fc810  bl  restartManager
0x2243fc820  bl  startupTransition
0x2243fc830  bl  context
0x2243fc84c  bl  overlay            ; 有 overlay -> w24=0
0x2243fc874  bl  isDark             ; w24 = !isDark（无 overlay 时）
0x2243fc884  bl  _powerSourceWantsToPlayChime   -> w23（边沿标志）
0x2243fc890  bl  chargingChimeEnabled           -> w0（设置项）
             w22 = chargingChimeEnabled & w24 & w23
0x2243fc920  mov w0, #0x402c ; movk w0, #0x2b84, lsl#16  ; 0x2b84402c 事件埋点
0x2243fc934  cbz w22, 退出
0x2243fc940  mov w2, #0x3eb          ; 反馈事件 1003
0x2243fc944  bl  soundWithFeedbackEventType:    ; 接收对象类 = SBUISound
0x2243fc954  ldrb w8, [x21, #0x61] ; tst w8, #0xc
             ; 若 self+0x61 的 0xc 位非零:
0x2243fc9ac  mov w2, #0x3fc          ; 改取反馈事件 1020
0x2243fc9b0  bl  soundWithFeedbackEventType:
0x2243fc9d0  bl  sharedInstance      ; 类 = SBSoundController
0x2243fc9e4  bl  playSoundWithDefaultEnvironment:
```

接收方类名已从缓存类元数据读出：`0x278430f78` → `SBUISound`，`0x278afd218` → `SBSoundController`。同一类簇中还有 `_playAccessoryChimeIfAppropriateForAccessory:attaching:withDelay:`（0x2243fe3f8 等处调用，配件 chime）、`chimeOnDetach`/`_dismissAccessory:playChime:`（拔出配件时也按配件属性播 chime，0x2243ff644）。

决策的另一入口：块 0x2243fa1f0 先做 `_isConnectedToWirelessCharging`，非无线（有线）路径调 `playChargingChimeIfAppropriate`，无线路径走 `_resetWirelessChargingState`（无线充电另有处理）。0x2243fe594 中 `w20 = !isWindowed accessory 时 eor 自 _isConnectedToWirelessCharging` 也印证无线充电与有线充电分开处理。

#### 2.4 UIKitCore 内事件→资源映射；AHAP 文件名确有代码引用

共享缓存 `UIKitCore`（基址 0x189128000）。`_UICustomDiscreteFeedback` 类的模式工厂函数 `0x1895e2818`：输入数组的元素（NSNumber 事件 id）经 intValue 后按 1001..1026 跳表（跳表在 0x1895e3c00，索引=id-1001）：

- 索引 2（事件 **1003**）→ 0x1895e30e0：

```
mov x2, #0 ; mov w3, #0x452
bl objc_msgSend "customDiscreteFeedbackWithEventType:systemSoundID:"
```

即事件 1003 复用事件类型 0 的反馈，但系统声音强制为 **1106（0x452）**。系统声音 ID 1106 因而确实在播放路径上被使用（经事件 1003 的间接）。旁证：索引 0/1/8/9 分别把事件 1001/1002/1008/1009 映射到声音 1102/1100/1360/1361。

- 索引 19（事件 **1020**）→ 0x1895e36c4 起，构造三件套组合模式：

```
bl "bundleForClass:"
adrp/add x2 -> cfstr "Single_0ms_S10_charge_500ms-D52-D53-D54" ; x3 -> "ahap"
bl "URLForResource:withExtension:"
bl "feedbackPatternFromFile:"
bl "addFeedback:atTime:"        ; t=0.0，加入 AHAP 触感
adrp/add x2 -> cfstr "200312_ch_FPO-D52-D53-D54" ; x3 -> "wav"
bl "feedbackPatternFromFile:" ; bl "addFeedback:atTime:"   ; t=0.0
adrp/add x2 -> cfstr "connect_power-D52-D53-D54" ; x3 -> "wav"
bl "feedbackPatternFromFile:" ; ldr d0,[0x18ae58ba8](=0.624) ; bl "addFeedback:atTime:"  ; t=0.624 s
```

`Single_0ms_S10_charge_500ms-D52-D53-D54` 的 cfstring 在 `__AUTH_CONST,__cfstring` 0x1ef2ef808，唯一代码引用为 adrp@0x1895e3708/add@0x1895e370c（用 dsc_xref.py 扫描确认）——**该 AHAP 文件名确有活代码引用**，资源经 `bundleForClass:` 取自 UIKitCore 自身 bundle。

- 工厂产物写入静态字典（`setObject:forKey:` 按事件 id NSNumber 缓存），由两个块（0x1895e1c94/0x18a1753c4）经 `setFeedbacks:` 装配；块 0x1895e1c94 依据 `includePrivateEvents` 选择公开/含私有事件表。

#### 2.5 模式与参数（数据文件直接读取，rootfs 相对路径）

- `System/Library/PrivateFrameworks/UIKitCore.framework/Single_0ms_S10_charge_500ms-D52-D53-D54.ahap`（事件 1020 用）：Metadata.Project = "Attach and Charge"。0 s 一个 HapticTransient（Intensity 1、Sharpness 0.1）；0.5 s 起一段 0.4 s HapticContinuous（Intensity 1、Sharpness 0.2）；0.5 s 起 HapticIntensityControl 包络（0→0.1→0.6→0.8→0.8→0.4→0.5→0.25→0.1→0，终点 0.4 s）。总时长约 0.9 s。
- `Library/Audio/Tunings/Generic/Haptics/Patterns/ConnectedToPower.ahap`：0 s 起 0.4 s HapticContinuous（Intensity 1.0、Sharpness 0.422601）加 HapticIntensityControl 包络（峰值 1.0），并含 AudioCustom 事件引用 `/Library/Audio/Tunings/Generic/Haptics/AudioResources/ConnectedToPower.caf`（2 ch、44100 Hz、Int16、约 0.903 s）。Configuration 为 LowPriority/LowPower。
- `Library/Audio/Tunings/Generic/Haptics/SystemSounds/Patterns/ConnectedToPower.ahap`：0.4 s HapticContinuous（Intensity 1、Sharpness 0.422601），包络略不同（峰值 1.0 平台 0.111-0.13 s），无音频事件。`SystemSounds/Library/systemsoundhapticpatterns.plist` 把系统声音 ID **1106** 映射到这份 AHAP——即事件 1003（→声音 1106）路径播放时，声音 1106 自带的配对触感就是这份 0.4 s Continuous 模式（配对机制本身属 AudioToolbox/CoreHaptics 侧，见缺口 6.4）。

三条路径的触感参数不同：默认（1003→1106）是 0.4 s 连续震动（Sharpness 0.4226），事件 1020 是 transient+continuous 两段式约 0.9 s（Sharpness 0.1/0.2）并带两段 WAV 音频。事件 1020 仅在 self+0x61 的 0xc 位非零时启用；这一分支先打日志 `Play chime for internal charging accessory`（主会话核对），说明它对应「内部充电配件」这类电源，普通插线走事件 1003。

#### 2.6 无线充电区分

`playChargingChimeIfAppropriate` 只在非无线（有线）路径调用（块 0x2243fa1f0：`_isConnectedToWirelessCharging` 为真时走 `_resetWirelessChargingState`）——**插线（有线）触发确认**；无线充电的提示另有路径（本次未展开）。

### 3. 推测（有间接依据，未完全闭环）

- **开机时已插线是否播放：倾向不播放或依赖时序，结论为推测。** 依据：(a) 播放需要 `Play Charging Chime` 的 NO→YES 边沿，而状态字典在 SpringBoard init 时为空，开机后首次枚举若电源已接通便会产生 nil(视同 NO)→YES 边沿并置位；(b) 但决策与门含启动转换状态：代码在 `startupTransition.context` 存在 overlay 或 `isDark` 时令 w24=0 禁播。若 SpringBoard 初始化早于启动转换结束，边沿标志在禁播窗口内被置位；`_powerSourceWantsToPlayChime` 读取后是否清除标志未核实（见缺口），若读取即清除则开机插线不会补播。综合判断：苹果有意用启动转换状态抑制开机期间的 chime，已插线开机**大概率不振**，但不能从现有证据完全闭环。
- `self+0x61` 的 0xc 位决定改用事件 1020。分支日志为 `Play chime for internal charging accessory`，该位应表示当前电源是内部充电配件；具体是哪类配件、由谁写入该位未定位。`D52/D53/D54` 是资源文件名内的机型代号段。
- `chargingChimeEnabled` 推测对应设置 App 的充电提示音开关（未见实现，仅见其三次读取）。
- 埋点常量 0x2b84402c 在决策处上报（w1=最终是否播放、w2=chargingChimeEnabled、x3=边沿标志），推测属 CoreAnalytics 事件，未核实。

### 4. 缺口（需要额外材料）

1. `_powerSourceWantsToPlayChime` 的实现体未定位（方法表 sel 偏移的相对基准未完全解出，无法按选择器名反查 imp；但 imp 扫描证实 0x2243fc7d4 与 init 0x2243f9d9c 均在同一类的方法表中）；需要它确认标志读取后是否清除——这直接决定开机插线的行为。可用真机日志（插线开机 vs 热插对比）或修好 objc 小方法表解析后确认。
2. `soundWithFeedbackEventType:`（SBUISound）与 `playSoundWithDefaultEnvironment:`（SBSoundController）内部如何落到 AudioServices/CoreHaptics 未展开；播放进程内实际发声/致动应在 SpringBoard 进程发起、经 mediaserverd/coreaudiod 与 haptic 引擎执行（该段属 t2b 范围，需 AudioToolbox/CoreHaptics/audiomxd 侧证据）。
3. 系统声音 1106 与其配对触感（`systemsoundhapticpatterns.plist`）的加载与执行在 mediaserverd/CoreHaptics 侧，需对照 t2b 结论闭环。
4. `Show Charging UI` 键的消费方未找全（充电大图标/动画 UI 由谁读此键未确认；SpringBoard 内 `showsLargeBatteryChargingAnimation`、`SBLockScreenBatteryChargingViewController` 是候选）。
5. 开机早期（SpringBoard 启动前）是否另有更早的播放路径（如 kernel/cache 层或 backboardd 按键/充电提示），需要真机日志或 kernelcache 侧材料才能排除；本地无苹果 kernelcache。
6. powerd 中 `Show Charging UI`/`Play Charging Chime` 比特的具体计算输入（var_BC、w20 等）未完全追完；不影响主结论。

### 5. 统计与审计信息

- 已确认 6 条（2.1-2.6），推测 4 条，缺口 6 条。
- 打开过的 IDA 输入文件（idalib）：
  - `out/ida/ro-2026-11-30/t2a/powerd`（会话已关闭）
  - `out/ida/ro-2026-11-30/t2a/PowerUI`（仅验证其为智能充电逻辑、无触发代码后未再深入）
  - `out/ida/ro-2026-11-30/t2a/SpringBoard`（用 dsc.py extract 从共享缓存抽出）
- 其余分析用自写只读脚本直接读共享缓存完成：`dsc_xref.py`（主 agent 提供）、`cfstr_scan.py`、`selref_scan.py`、`objc_scan.py`、`refdb.py`（adrp+add/bl 全镜像引用库，UIKitCore/SpringBoard 两库已建于本目录 refsdb/）、`ann_disasm.py`/`fn_disasm.py`/`fn_sels.py`/`stub_sel.py`（带选择器注释的反汇编）。中间产物：`uikit-ahap-fn-full.txt`、`charge-case.txt`、`sb-init-cluster.txt`、`chime-impl.txt`、`playchime-fn.txt`、`cluster-sels.txt`、`refsdb/`。
- PowerUI 确认无关的证据：find_regex 全库仅一条 `setSound:` 匹配（属通知声音设置），无 chime/haptic/feedback/ConnectedToPower 字符串；全部 charging 字符串均为 smartcharging/ML 领域。

## 3. 马达模型参数来源与 hapticd 初始化


分析对象：iOS 26.6.2（23G90, iPhone18,3）用户态。除注明外，地址写法：
- libAudioDSP.dylib、AudioToolbox、CoreHaptics：dyld 共享缓存内地址（抽出库的 imagebase 与缓存加载地址一致）。
- VirtualAudio：抽出库内偏移（该库 imagebase 为 0，地址即库内偏移）。
- audiomxd：可执行文件地址（imagebase 0x100000000）。
- 材料根目录 `out/ida/ro-2026-11-30/t2b/`，下文二进制只写文件名。

### 1. 马达模型参数来源

#### 1.1 AUHapticsProtection 的实现在 libAudioDSP.dylib【已确认】

`aufx/happ/appl`（AUHapticsProtection）与 `aufx/voli/appl`（dspg 里叫 AUVolumeForHaptics）都不在 libEmbeddedSystemAUs.dylib，而在共享缓存的 `/System/Library/Frameworks/AudioToolbox.framework/libAudioDSP.dylib`：

- 字符串 `Apple: AUHapticsProtection`（缓存地址 0x1e1e5e467）、`AUHapticsProtection.cpp`（0x1e1e7c71c）、调试落盘路径 `/tmp/%d%02d%02d.%02d%02d%02d.happ_in.caf`／`happ_out.caf`（0x1e1e7c74e/0x1e1e7c777，仅 `happ_file_saving` 调试开关使用）。
- 注册表函数 `RegisterAudioUnits_Internal` → sub_1E1A5729C（libAudioDSP 缓存地址）逐条注册 AU。fourcc 按小端字节序倒排写入：`xfuappahlppa` 即 aufx/happ/appl，在 0x1e1a587d0 处注册，名称结构 stru_1F52D8460 指向 `Apple: AUHapticsProtection`，工厂 sub_1E1A31084，标志 0x20000；`xfuailovlppa` 即 aufx/voli/appl，在 0x1e1a574e8 处注册，名称结构 stru_1F52D7A20 指向 `Apple: AUVolume`（注意：注册名是 AUVolume ；未使用 AUVolumeForHaptics），工厂 sub_1E1A56C48，标志 67072。
- libEmbeddedSystemAUs.dylib 内只有 AUHapticSynth（合成器），无任何 happ/voli 引用【已确认，对该库做字节串扫描为 0】。

#### 1.2 参数 id、个数与编译期默认值【已确认】

AUHapticsProtection 构造函数 sub_1E1A31120（libAudioDSP 缓存地址）：

```c
for ( i = 0; i != 47; ++i )
{
    v5 = sub_1E192D428(a1 + 32, 0);
    ...
    sub_1E192D49C(v5, (unsigned int)(i + 4096), flt_1E1E03C4C[i]);
}
```

即注册 47 个参数，id 0x1000～0x102e，默认值取自编译进库的浮点表 flt_1E1E03C4c（缓存数据地址 0x1e1e03c4c）。该表读出（libAudioDSP 缓存地址，片段）：

```
0x1000 2.08333e-05   0x1001 96     0x1002 596    0x1003 6.5e-4   0x1004 5.3
0x1005 8.75          0x1006 0.2    0x1007 0.35   0x1008 0.1      0x1009 0.1
0x100a 1e-5          0x100b 300
0x100c-0x1010  0.0022516/0.0045032/0.0022516/-1.86136/0.870367   （双二阶系数）
0x1011-0x1015  同上
0x1016-0x101a  0/0.0024383/0.0024383/-1.87993/0.884802
0x101b-0x101f  同上
0x1020-0x1024  131 / 7.1 / 0.0025 / 1.01412 / 8.75      plantTap 组
0x1025-0x1029  116 / 7.1 / 0.0025 / 0.971425 / 8.75     plantLow 组
0x102a-0x102e  145 / 7.1 / 0.0025 / 0.971425 / 8.75     plantHigh 组
```

#### 1.3 参数名【已确认（名字存在）；id↔名字逐项对应为推测】

libAudioDSP cstring 区紧跟 `AUHapticsProtection.cpp` 之后的字符串序列（文件偏移 0x5e87d5 起，对应缓存地址 0x1e1e7c7d5 起）：

```
attackBufferLength slidingWindowMaxWidth xlim plim rcoil
vlimDerateVibe xlimDerateVibe vlimDerateTap xlimDerateTap
activityDetectorThreshold activityDetectorCount
inputLPFTap_b0 b1 b2 a1 a2    inputLPFVibe_b0..a2
compressorLPF1_b0..a2         compressorLPF2_b0..a2
plantTap_f0 plantTap_Q plantTap_m plantTap_Km plantTap_Rcoil
plantLow_f0 plantLow_Q plantLow_m plantLow_Km plantLow_Rcoil
plantHigh_f0 plantHigh_Q plantHigh_m plantHigh_Km plantHigh_Rcoil
```

共 46 个名字，参数有 47 个，差一个；且抽出库的压缩指针使这些字符串没有任何 xref，无法从反编译直接核实 id 顺序。按顺序对齐的推测：0x1020 起三组五元组分别对应 plantTap/plantLow/plantHigh 的 `f0, Q, m, Km, Rcoil`【推测，但每组 5 个参数与 5 个名字的数量、量级（130/114/145 Hz 谐振频率、9 欧姆级线圈电阻）均自洽】。前三组双二阶系数（0x100c～0x101f 共 20 个）与 inputLPFTap/inputLPFVibe/compressorLPF1/compressorLPF2 四组各 5 系数的结构吻合【推测，依据同样是数量与量级】。名字之前有 `Minimal`/`Default`/`Invalid` 三个枚举值样字符串，可能属于某个模式参数的取值名，对应关系未核实【缺口，见 §7】。

#### 1.4 设备侧调音：AID8023 的 actuator_general 覆盖默认值【已确认】

- 设备树 `/product/audio` 的 `acoustic-id = 8023`（out/ida/ro-2026-11-30/devicetree.txt 行 5303 起）。
- rootfs 存在 `Library/Audio/Tunings/AID8023/VAD/actuator_general.dspg` 与 `actuator_general.austrip`（hackios-xnu-userland/ios26/rootfs/ 下，system.files 清单未收录该目录但实际文件在）。
- dspg 文本（actuator_general.dspg）：48000 Hz、双声道输入单声道输出，链为 `AUHapticsProtection (aufx happ appl)` → `AUVolumeForHaptics (aufx voli appl)`；graph 属性 `nclt = 1`（注释原文 "default value of 1 for non-thermal haptics volume management"，映射到 AUVolumeForHaptics 属性 64002）、`acst` → 属性 64003、`hprt` → AUHapticsProtection 属性 88000；graph 参数 `vugd` → AUVolumeForHaptics 参数 1601402742 = fourcc `_swv`。
- austrip 解出的 47 条 AUHapticsProtection 参数（actuator_general.decoded.txt）与库里默认值结构一致但数值不同，是机型调音覆盖：

```
0x1020-0x1024  130 / 7.23363352 / 0.003369 / 1.2298 / 9.2     plantTap
0x1025-0x1029  114 / 7.5        / 0.003369 / 1.287  / 9.2     plantLow
0x102a-0x102e  145 / 7.5        / 0.003369 / 1.3156 / 9.2     plantHigh
```

即该机型（iPhone18,3）马达模型：标称谐振 130 Hz（低/高界 114/145 Hz），Q≈7.2（低高界 7.5），质量 m=0.003369（量级为克级，单位未在二进制中确认），Km≈1.23，线圈电阻 Rcoil=9.2（量级为欧姆）【数值本身已确认来自 austrip；单位与物理含义为推测，依据是参数名与量级】。AUVolumeForHaptics 的 7 条参数 id 是 fourcc：`_swv`/`ceil`/`clip`/`mode`/`pcgn` 均为 0，`volt`=3、`volv`=3【已确认数值；含义与单位是缺口，见 §7】。
- 加载者：VirtualAudio 的 `Device_Actuator_Aspen.cpp` 设备对象。VirtualAudio 库内偏移 0x308b70/0x308b90（sub_304E5C 内）两处 ADRL 引用字符串 `actuator_general`，拼接图名/调音名后加载【已确认】。

#### 1.5 参数来源结论

马达模型参数 = libAudioDSP.dylib 编译期默认值 + `/Library/Audio/Tunings/AID<acoustic-id>/VAD/actuator_general.austrip` 机型 aupreset 覆盖【已确认】。未发现任何用户态路径从 syscfg（TCal/PSCl/CLCL）或设备树直接读取马达参数的代码【已确认，见 §3】；也不存在框架常量以外的第三来源【推测：依据是 47 个参数全部有编译默认值且 austrip 全覆盖一遍，加载链 closed】。

### 2. AUHapticsProtection / AUVolumeForHaptics 实现位置与参数含义

- AUHapticsProtection 实现：libAudioDSP.dylib，`AUHapticsProtection.cpp`。构造函数 sub_1E1A31120、Initialize sub_1E1CC7278、渲染 sub_1E1CC5400（缓存地址）。Initialize 里校验输入 2 声道、输出 1 声道（`HIDWORD(v34)==2 && HIDWORD(v31)==1`），与 dspg 的格式一致【已确认】。
- AUVolumeForHaptics：注册名为 `Apple: AUVolume` 的 voli 变体，构造函数 sub_1E1A56CE4（vtable unk_1F52C65D8，缓存地址）【已确认】。AUVolume 类在 libAudioDSP 内还有 `Apple: AUCPMSVolumeV1`、`Apple: AUVolumeTaper` 等兄弟注册。dspg 显示名 "AUVolumeForHaptics" 只是图内名字【已确认】。
- 参数单位：二进制里未找到 GetParameterInfo 的单位字符串（AU 参数 id 为 fourcc/数字，名字不靠字符串表暴露单位）。xlim=6.45e-4（米，约 0.65 mm 冲程）、plim=6.3（瓦）、rcoil=9.2（欧姆）、f0=130（Hz）、m=0.003369（千克）均只为量级推测【推测】。
- `volt`/`volv`=3：含义未确认。若按电压理解是 3 V 驱动上限，但无直接证据；与 plim=6.3 W、Rcoil=9.2 Ω 推算的 sqrt(PR)≈7.6 V 并不吻合，也可能是增益/档位值【缺口】。
- AUHapticsProtection 属性 88000（dspg 名 hprt）、AUVolumeForHaptics 属性 64002（nclt）/64003（acst）的语义未反查到命名出处【缺口】。

### 3. TCal/PSCl/CLCL 与 /product/haptics 属性的读取者

- `/arm-io/haptics-support-interface`（devicetree.txt 行 4783-4792）：`compatible='haptics-support,leap'`，`tcal-cal='syscfg/TCal'`、`pscl-cal='syscfg/PSCl'`、`clcl-cal='syscfg/CLCL'`（另有 `-mi` mismatch 变体）。`/product/haptics`（行 5296-5303）：`controller-coeff-cal='syscfg/CLCL'`、`closed-loop=1`、`power-control-features=2`、`supports-3rd-party-haptics=1`。
- 对 VirtualAudio、AudioToolbox、CoreHaptics、audiomxd、libAudioDSP.dylib、libEmbeddedSystemAUs.dylib 六个二进制做字节串扫描：`TCal`/`PSCl`/`CLCL`/`closed-loop`(含义性引用)/`power-control-features`/`supports-3rd-party-haptics`/`controller-coeff-cal` 命中数全部为 0（libAudioDSP 里的两处 `closed-loop` 是扬声器热模型日志 "This instance is ideally closed-loop"，与本题无关）【已确认：这些用户态二进制不直接读上述键】。
- 但 AudioToolbox 服务端确实等待内核触觉驱动的就绪信号：HapticServerManager 用 `IOServiceFirstMatch` 监听名为 `AHSFirmwareReadyNotifier` 的 IOService（见 §5）【已确认】。syscfg 校准（TCal=温度校准？/PSCl/CLCL，名称含义未确认）的读取者最可能是内核侧 `haptics-support,leap` 驱动，校准值经内核/固件消化后再以 AHS 服务属性或驱动行为间接影响用户态【推测：依据是用户态无引用 + 设备树该节点 compatible 是内核驱动匹配字符串】。
- `/product/haptics` 的 closed-loop/power-control-features 读取者在这批二进制中未找到【缺口：需要 kernelcache（含 `haptics-support,leap` 驱动，可能名 AppleHapticsSupport 或并入 audio-control 驱动）核实 syscfg 三键与 /product/haptics 的消费方；也可能被未抽出的用户态库读取，可用 dsc.py findstr 对候选库逐一排查】。

### 4. com.apple.audio.hapticd 服务提供者与客户端

- launchd 注册：`System/Library/LaunchDaemons/com.apple.audiomxd.plist`，MachServices 中 `com.apple.audio.hapticd = true`（布尔型，无 ResetAtClose）；ProgramArguments=`/usr/libexec/audiomxd`【已确认，plist 解析结果】。
- 服务端在 AudioToolbox 框架内（随 audiomxd 进程）：`-[AVHapticServer init]`（AudioToolbox 缓存地址 sub_1BC3E6EA4，AVHapticServer.mm:1738 区域）引用 CFString `com.apple.audio.hapticd`（cfstring 对象 0x1f30a9c28，xref 0x1bc3e7378），紧邻 `MEMORY[0x1E5D23558]`（NSXPCListener 类引用）与 `sub_1BC635760` 调用，结尾日志 "Server ready"（AVHapticServer.mm:1805）【已确认：init 内创建以该 mach 服务名注册的 NSXPCListener】。
- 客户端在 CoreHaptics：`AVHapticClient.mm` 含字符串 `com.apple.audio.hapticd`、`[xpc] Connecting...`、`[xpc] Server connection: %@, PID: %d`；看门狗回调 sub_21A2786B4（CoreHaptics 缓存地址 0x21a2786b4）在首次调用超时后打日志并使连接失效【已确认】：

```
"%25s:%-5d %s: Initial XPC call to server timed out. Invalidating connection to prevent hang"
```

- CoreHaptics 另有 `CHHapticErrorCodeEngineStartTimeout`、`ERROR: Startup timeout`、`Warning: engine start timed out but server side may be running, triggering async stop`【字符串已确认；具体超时时长未核实，缺口】。

### 5. 首次连接超时的原因链

#### 5.1 服务端初始化被两道门闩 defer【已确认】

audiomxd 进程入口 `start`（audiomxd 0x100000e78）在 0x1000013ec 处调用 `_AudioToolboxServerInit`【已确认】。`_AudioToolboxServerInit`（AudioToolbox 缓存地址 0x1bc4ae644）case 0 先打日志 "audiomxd starting"（AudioToolboxServers.mm:270），随后做 HapticServerManager 初始化，关键逻辑（HapticServerManager.mm，内联在 0x1bc4aeea0～0x1bc4af4b0 区间）：

1. `SetupVADRoutingObservation`：安装 CoreAudio AudioObject 属性监听（block 签名 `v20@?0I8r^{AudioObjectPropertyAddress=III}12`）。若执行时触觉 VAD 尚未路由到执行器，打日志（HapticServerManager.mm:265，xref 0x1bc4af0a0）：

```
Detected actuator routing delay - added property listener to defer Haptic Server initialization until the haptics VAD is routed to the actuator
```

2. `SetupFirmwareReadyObservation`：用 `IOServiceFirstMatch` 监听内核服务 `AHSFirmwareReadyNotifier`（字符串 0x1bc5cd161；HapticServerManager.mm:322 区域有 "ERROR: Failed to add matching notification for AHSFirmwareReadyNotifier"）【已确认】。
3. 就绪判定 sub_1BC41B010（AudioToolbox 缓存地址）：

```c
if ( *(_BYTE *)(result + 80) == 1 && *(_BYTE *)(result + 81) == 1 )
{
    v3 = *(_QWORD *)(result + 112);
    ...
    v4 = *(__int64 (**)(void))(*(_QWORD *)v3 + 48LL);
    return v4();   // 执行被 defer 的闭包
}
```

即两个就绪标志（+80/+81，分别对应固件就绪与 VAD 路由）都置 1 后才执行 `DeferFuncUntilFWReadyAndActuatorVADRouted` 登记的闭包【已确认】。该闭包的内容未逐行核实，但按日志原文其语义就是 Haptic Server 初始化【推测：闭包即 -[AVHapticServer init] 或其包装；依据是日志明文 "defer Haptic Server initialization until ..." 与 init 内创建 hapticd NSXPCListener 的事实】。
4. 执行器是否已路由的判定 sub_1BC41ADA0（AudioToolbox 缓存地址）：枚举音频对象，逐个读 `ptyp`（port type，字节倒排字符串 `pytpbolg` = 'ptyp'+'glob'），与 1885430644（0x70616374）比较【已确认】。

#### 5.2 执行器端口的产生与 8 秒等待【已确认】

VirtualAudio（audiomxd 的 HAL 插件侧）：

- `Device_Actuator_Aspen.cpp:112` "Creating Actuator Port"（库内偏移 0x20ea64 引用，构造函数 sub_20E88C）：创建名为 `Actuator`（与设备树 `/arm-io/iop-audio-controller/audio-haptic` 的 `uid='Actuator'` 一致）的端口对象，并以 `sub_304618(a1, 1, 1885430644, v3)` 设置端口类型为 0x70616374——与 AudioToolbox 侧监听的类型值相同【已确认：两侧通过 port type 0x70616374 对接】。
- `VirtualAudio_PlugIn.mm` 的 Deferred Initialization（库内偏移 sub_38A3E4，行 1949 起）等待执行器端口出现，循环结构（库内偏移 0x38b488～0x38bc18 反汇编）：

```
38b488  MOV X9, #0x1DCD65000     ; 8,000,000,000 ns
38b498  ADD X21, X23, X9         ; deadline = 当前时间 + 8 秒
...
loc_38B5CC:
  BL _mach_absolute_time         ; 转纳秒后 CMP X21, X0
  B.LS loc_38BA68                ; 超过 deadline 退出循环
  STR W28, [SP,#var_544]         ; W28 = 0x70616374，按端口类型查询
  BL sub_1C7E40 / sub_219060     ; 在 PortManager ([X19,#0x80]) 里查端口
  CBNZ W27, loc_38B970           ; 找到 → "Found actuator port!"
  MOV W0, #0x186A0 (100000)
  BL _usleep                     ; 未找到睡 100 ms 再查
  B loc_38B5CC
```

日志分别为 "Beginning loop to wait for actuator port"（VirtualAudio_PlugIn.mm:2008 区域）、"Found actuator port!"、"Could not find actuator port after 8 seconds of waiting"。超时后初始化**继续**走完（随后进入 "Establishing inital route configuration"），不视为致命错误【已确认】。
- 即：执行器端口即便 8 秒等待超时仍未出现，VirtualAudio 照常完成初始化，但端口不存在 → AudioToolbox 的 VAD 路由就绪标志永远置不上 → Haptic Server 初始化永远 defer → hapticd 的 NSXPCListener 永远不创建【推测链，除最后一环闭包内容未逐行核实外，每一环都有上面列出的反编译证据】。
- 执行器端口由什么触发创建：Device_Actuator 构造函数经工厂表（库内偏移 0x6ade50，chained-fixup 编码）间接调用，静态反编译未追到触发点【缺口：需动态日志或继续追工厂表消费者；按架构应为 IOP 音频驱动（`audio-control,audio-iop-haptics`，devicetree.txt 行 3989-4008，`model-name='leap'`）上线后发布】。

#### 5.3 首次连接超时的完整解释【推测，基于上述已确认环节】

1. launchd 层：`com.apple.audio.hapticd` 作为 mach 服务已被 audiomxd 的 plist 注册，客户端能"连上"服务端口，消息进入队列——连接本身不报错。
2. audiomxd 是按需启动（plist 无 RunAtLoad 键【已确认，见 §6】）：首个连接触发冷启动，进程要先跑完 AudioToolboxServerInit 的一长串初始化。
3. 服务端 NSXPCListener 只在 AVHapticServer init 里创建，而 init 被 defer 到"AHS 固件就绪 + 触觉 VAD 路由到执行器"两个条件同时满足之后。
4. VirtualAudio 等执行器端口最多 8 秒；端口取决于内核 IOP 音频/触觉链路。端口不出现（或 AHS 固件不就绪）时，服务端初始化无限期推迟，客户端首个 XPC 调用的应答永远不来。
5. 客户端侧看门狗超时后打 "Initial XPC call to server timed out. Invalidating connection to prevent hang"，使连接失效——表现为"首次连接超时"。

本项目已补齐这两个条件（主会话按源码核对）：内核在 `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIONetworkStack.cpp` 发布 `AHSFirmwareReadyNotifier`，由 `annibale_haptic.c` 启动；用户态音频插件 `hackios-xnu-userland/userland/src/services/audio_plugin_actuator.inc` 提供 `ptyp` 为 `pact` 的执行器端口。批 29 的系统触觉已经经这条链路工作。若首次连接超时仍出现，应按上面两条日志（`Could not find actuator port after 8 seconds of waiting`、`Detected actuator routing delay`）在真机上确认是哪个条件晚到。

### 6. audiomxd launchd plist 的启动条件与影响

com.apple.audiomxd.plist 解析结果【已确认】：

- 无 `RunAtLoad` 键：按需启动，由 MachServices 里任一服务的首个连接触发。
- `ProcessType = Interactive`。
- `ThrottleInterval = 5`：退出后 5 秒内不重复拉起；若 audiomxd 在首次连接前后崩溃或退出，重连会被额外推迟最多 5 秒量级，叠加在服务未初始化的等待上【推测：对"首次连接超时"是加剧因素；未使用根因】。
- `EnablePressuredExit = false`（注意：bplist 原始字节顺序易误读，解析后确认是 false）：不会因内存压力主动退出。
- `UserName = mobile`、`_Conclave = com.apple.audiomxd.conclave`、`PublishesEvents = [com.apple.audio.piper]`。
- audiomxd 入口 `start`（0x100000e78）调用 `_AudioToolboxServerInit`，服务端初始化从进程启动即开始排队推进【已确认】；不存在"等首个 hapticd 连接进来才开始初始化"的懒加载结构【已确认，依据是 start→AudioToolboxServerInit 的直接调用与 HapticServerManager 初始化在 case 0 内联】。所以"首次连接时服务尚未初始化"的主因是初始化被 §5 的两道门闩卡住，启动晚只是加剧因素【推测性总结】。

### 7. 缺口汇总（需要的材料与下一步）

1. **kernelcache/kext**：`haptics-support,leap` 驱动（名候选 AppleHapticsSupport/并入音频驱动）——核实 TCal/PSCl/CLCL syscfg 校准的消费方、`AHSFirmwareReadyNotifier` 的发布条件、`/product/haptics` 的 closed-loop 与 power-control-features 读取者。本地无苹果 kernelcache。
2. **`AHSFirmwareReadyNotifier` 发布主体**：用户态只见到监听方；发布方在内核（推测为触觉驱动固件就绪后注册同名 IOService）。
3. **参数 id↔名称逐项对应**：libAudioDSP 压缩指针阻断字符串 xref；需要带符号/未压缩材料或动态调试核对，尤其 0x1000～0x100b 前 12 个参数与 attackBufferLength 等名字的对应，以及第 47 个参数名缺失问题。
4. **`volt`/`volv`/`ceil`/`clip`/`mode`/`pcgn`/`_swv` 的含义与单位**：AUVolume(voli) 的 GetParameterInfo 逻辑未反查；需要继续逆向 unk_1F52C65D8 虚表的 GetParameterInfo/SetParameter 或动态查询。
5. **属性 88000(hprt)/64002(nclt)/64003(acst) 语义**：未找到命名出处。
6. **执行器端口创建触发链**：VirtualAudio 工厂表（0x6ade50 区域）的消费者未追到；需确认是 IOService 匹配触发还是路由配置触发。动态验证需要真机日志（"Creating Actuator Port" 是否出现）。
7. **客户端超时时长**：CoreHaptics 回复看门狗的具体毫秒数未核实（reply_watchdog_factory 结构含 mDefaultTimeoutMS 字段，默认值未读出）。
8. **DeferFuncUntilFWReadyAndActuatorVADRouted 闭包内容**：未逐行核实其即 AVHapticServer init；若要钉死可反编译 +112 对象 vtable+48 的目标（需要跟踪 HapticServerManager 对象构造，工作量中等）。

### 8. 统计与输入文件

结论统计：已确认 21 条，推测 9 条，缺口 8 条（按上文各小节标注计数）。

本轮打开过的 IDA 输入文件（均位于 out/ida/ro-2026-11-30/t2b/）：

- libAudioDSP.dylib（会话 aa998c56，已关闭；由 dsc.py 从共享缓存抽出到本目录）
- VirtualAudio（会话 8e0d346c，已关闭）
- AudioToolbox（会话 28520643，已关闭）
- audiomxd（会话 3867eeb9，已关闭）
- CoreHaptics（会话 929da293，已关闭）

中间产物：libAudioDSP.dylib（抽出库）、va_deferred_init.txt、va_actuator_wait_disasm.txt、at_serverinit.txt、各 .i64。未修改仓库中任何已有文件。

## 4. 对本项目调参的含义

本节由主会话按项目现状整理。

- 本项目内核收到的是 VirtualAudio 执行器设备输出的波形。按 `actuator_general.dspg`，这条输出链先经过 `AUHapticsProtection → AUVolumeForHaptics`（48 kHz），按苹果马达模型（plantTap 130 Hz、Q 约 7.23、m 0.003369、Km 1.2298、Rcoil 9.2，低/高界 114/145 Hz）做保护与补偿，波形已经针对苹果马达调整过，我们的马达谐振在 173.7 Hz。
- 普通插线走事件 1003，播放系统声音 1106 配对的 `ConnectedToPower.ahap`：0.4 s 连续振动，Intensity 1、Sharpness 0.422601。只有内部充电配件才走事件 1020（transient 加 0.5 s 起的 0.4 s continuous）。调充电振动时按 0.4 s 连续段对照即可。
- 已插线开机是否播放仍未确认（第 2 节推测与缺口 1）。真机上对比插线开机与开机后插线两种情况的 SpringBoard 日志 `Should chime: ...` 即可判定。
- syscfg `TCal`/`PSCl`/`CLCL` 与 `/product/haptics` 的用户态读取者未找到，消费方很可能在苹果内核触觉驱动；调音文件里的模型参数不能当作马达校准结果。
