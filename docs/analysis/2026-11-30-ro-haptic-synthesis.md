# 触感合成锐度、强度映射与 K90 马达参数只读分析

适用版本：iOS 26.6.2（23G90）、iPhone18,3／V57AP；K90 对照来源为 `docs/analysis/data/annibale.dts.gz` 与当前项目源码。分析日期：2026-11-30。范围：CoreHaptics、AudioToolbox、libEmbeddedSystemAUs、V57 触感配置、AID8023 执行器调音、K90 hv-haptics 节点与 `annibale_haptic.c`。本文是只读分析，未修改代码，未触碰设备。

## 1. 核对

1. 主会话直接解析 `hackios-xnu-userland/ios26/rootfs/Library/Audio/Tunings/V57/Haptics/hapticengineconfig.plist`：顶层为 `Events`，Default continuous 层 `LayerTypeID=95`、Default transient 层 `LayerTypeID=96`，zone 0～44 覆盖 80～230 Hz。抽查 zone 14 为 111.948998 Hz、zone 19 为 126.222899 Hz、zone 22 为 135.646600 Hz。与 notes 一致。
2. 主会话用 idalib 复核 CoreHaptics `sub_21A24A460`：`0x21a24a4dc` 计算 `sharpness * (count - 1) + 0.5` 后转整数并索引数组，即 nearest-int 量化。与 notes 一致。
3. 主会话审阅时补做 IDA 复核：continuous 版 `0x21a25e61c` 同样按 nearest-int 取数组，sustained 取 `hapticContinuousSustainedIDs`、nonsustained 取 `hapticContinuousNonsustainedIDs`；transient 在 gain 不为 1 时写参数 2000，continuous 把 attack／decay／release 写成 2010／2011／2012，均一致。
4. 服务端事件类型数组未还原，主会话没有把任一 sharpness→zone 的最终映射升格为已确认。

复核原文见 `out/ida/ro-2026-11-30/b2-3/review-main.md`。

## 2. 配置加载链与 AID8023 的关系

iPhone18,3 的触感合成配置来自 `/Library/Audio/Tunings/V57/Haptics/hapticengineconfig.plist`。该文件给出 80～230 Hz 的 45 档正弦频率表、按 Locality 分开的增益补偿表，以及 Concave 自定义强度曲线系数。

AID8023 的 `actuator_general.austrip` 属于合成之后的 AUHapticsProtection／AUVolumeForHaptics 链。它约束输出到执行器的波形和电平，会间接影响马达实际响应；现有证据未显示它修改 V57 的 sharpness→frequency 表。

## 3. 客户端 sharpness 与 intensity 换算

### 3.1 sharpness 量化

CoreHaptics `-[HapticCommandConverter transientHapticEventTypeFromSharpness:]`（共享缓存地址 `0x21a24a460`）关键反编译：

```c
v4 = *(_QWORD *)(v7 + 8LL * (int)((float)(a1 * (float)(unsigned __int64)(((v8 - v7) >> 3) - 1)) + 0.5));
```

`continuousHapticEventTypeFromSharpness:sustained:`（`0x21a25e61c`）有同形式计算；sustained 与 nonsustained 先取不同数组。已确认的客户端规则是 `index = nearest_int(sharpness * (count - 1))`，再取事件类型数组元素。

### 3.2 intensity 传递

`-[HapticCommandConverter eventForTransientHapticAtTime:params:duration:]`（`0x21a249a3c`）在 gain 不等于 1 时写入事件参数 2000。continuous 版本（`0x21a25e768`）同样把 intensity 存入 gain，并把 attack、decay、release 分别写成参数 2010、2011、2012。

服务端 `queryCapabilities` 返回 `HapticTransientEventIDs`、`HapticContinuousSustainedEventIDs`、`HapticContinuousNonsustainedEventIDs`。这些数组的元素值、排列和数量尚未还原，所以 index 到最终 zone 的严格映射仍是缺口。

## 4. V57 频率表与目标参数

### 4.1 已确认的配置表

V57 默认事件包含以下与本题相关的层。

| 层 | Locality | LayerTypeID | 用途推断 | 强度曲线 |
|---|---:|---:|---|---|
| Default Sine Lookup | Default | 95 | continuous | Concave A=0.72，B=0 |
| Default Sine Transient | Default | 96 | transient | Concave A=0.7，B=0 |
| FullGamut Sine Lookup | FullGamut | 100 | continuous | Concave A=0.72，B=0 |
| FullGamut Sine Transient | FullGamut | 101 | transient | Concave A=0.7，B=0 |
| DefaultWithFullStrength Sine Lookup | DefaultWithFullStrength | 93 | continuous | Concave A=0.72，B=0 |
| DefaultWithFullStrength Sine Transient | DefaultWithFullStrength | 94 | transient | Concave A=0.7，B=0 |

这些层的 zone 0～44 覆盖 80～230 Hz，频率近似等比。与本题有关的档位如下。

| zone | RootFreq Hz | Default 层 Gain | FullGamut／DefaultWithFullStrength 层 Gain |
|---:|---:|---:|---:|
| 14 | 111.948998 | -3.098039 dB | 0 dB |
| 17 | 120.307021 | -3.098039 dB | 0 dB |
| 18 | 123.229465 | -3.098039 dB | 0 dB |
| 19 | 126.222899 | -3.098039 dB | 0 dB |
| 21 | 132.429678 | -3.098039 dB | 0 dB |
| 22 | 135.646600 | -3.098039 dB | 0 dB |

这里的 zone 编号按 plist 数组下标从 0 起写。notes 早前使用 1 起编号时对应 zone 15、18、19、20、22、23，两者指向同一批频率。

### 4.2 输入事件

- 充电：`HapticContinuous`，duration 0.4 s，intensity 1，sharpness 0.422601，Locality Default。出处 `Library/Audio/Tunings/Generic/Haptics/SystemSounds/Patterns/ConnectedToPower.ahap`。
- 键盘文字：`HapticTransient`，intensity 0.51，sharpness 0.31，Locality FullGamut。出处 `KeyboardInputText.ahap`。
- 开关：`HapticTransient`，intensity 1，sharpness 0.4，Locality DefaultWithFullStrength。出处 `HardwareButtonGenericToggle.ahap`。

### 4.3 两组候选频率

直接套用已确认的客户端量化公式，并额外假设服务端数组就是 45 个 zone 顺序排列，会得到：充电 zone 19／126.222899 Hz，键盘 zone 14／111.948998 Hz，开关 zone 18／123.229465 Hz。该额外假设未证实，且充电结果与既有约 134 Hz 观测冲突。

另一组更贴近现场迹象的推断是：0.422601 是 V57 层中的 DefaultSharpness，应映射到默认谐振附近的 zone 22／135.646600 Hz。若数组相对默认点平移，则键盘可能落在 120.307021 Hz 附近，开关可能落在 132.429678 Hz 附近。该偏移量没有反编译证据，仍属推测。

### 4.4 幅度候选

- 充电 intensity 静态值与动态曲线峰值均为 1。Default locality 相关频率档补偿为 -3.098039 dB，线性约 0.7；若 gain 按 dB 相加，峰值目标约为满幅的 0.7，再进入 AID8023 保护链。该叠加语义未确认。
- 键盘 intensity 为 0.51。若 Concave A=0.7 是简单幂曲线 `gain_linear = intensity^0.7`，线性约 0.6242（-4.094 dB）；该幂曲线只是候选式。
- 开关 intensity 为 1。DefaultWithFullStrength 的相关频率档补偿为 0 dB，端点可按满幅候选处理；端点语义未反编译确认。

## 5. K90 hv-haptics 参数

设备树节点是 `/soc/qcom,spmi@c42d000/qcom,pmih010x@7/qcom,hv-haptics@f000`（`annibale.dts.gz` 行 12499～12520）。

| 参数 | 原始值 | 换算／含义 | 当前驱动使用情况 |
|---|---:|---|---|
| `qcom,lra-period-us` | 0x1652 | 5714 µs，约 175.0 Hz | 已用，写 TLRA，步进 5 µs |
| `qcom,vmax-mv` | 0x514 | 1300 mV | 已用，长振共振保持上限 |
| `qcom,wf-vmax-mv` | 0xe10 | 3600 mV | 已用，iOS 流满幅默认电压 |
| `qcom,custom_vmax_mv` | 0x206c | 8300 mV | 已用作上限 |
| `qcom,lra-f0-min/default/max` | 0xa0／0xaa／0xb9 | 160／170／185 Hz | min 已作为载波切换下界，default/max 未用 |
| `qcom,lra-f0-cal-count` | 0x23a | 570 | 未用 |
| `qcom,brake-mode` | 1 | 闭环刹车 | 已用 |
| `qcom,brake-pattern` | `ff 3f 1f` | 8 步刹车样本，后补 0 | 已用 |
| `qcom,drv-sig-shape`／`qcom,brake-sig-shape` | 1／1 | 正弦驱动／正弦刹车 | 已用 |
| `qcom,rt-imp-detect` | 存在 | 实时阻抗检测能力 | 只读阻抗并记录，未闭环 |

预设 `effect_0`～`effect_5` 与 `primitive_1`～`primitive_8` 多数是 3600 mV 短波形。它们没有进入当前驱动播放路径；当前驱动只借用最长 effect 为 6 个 LRA 周期这一事实确定 transient 全压窗口。

## 6. 当前内核驱动已用的换算

1. iOS 执行器波形按 48 kHz mono 进入 `/dev/annibale-haptic`；驱动每个 LRA 周期取一个强度，写成 HAP `DIRECT_PLAY` 0～255。出处 `annibale_haptic_stream.inc` 行 1～15、`annibale_haptic.c` 行 672～731。
2. 强度用周期内最陡采样步进估计：`strength = step * 48000 / (2πf)`，共振时使用 f0 173.7 Hz，不超过本 burst 峰值。出处 `annibale_haptic_stream.inc` 行 17～32、190～204。
3. 前 6 个周期允许满幅 `haptic_vmax_mv`（默认 3600 mV）；之后共振上限 1300 mV，离共振载波上限 3600 mV。出处 `annibale_haptic_stream.inc` 行 43～51、88～94、148～170。
4. 第 7 个周期起，如果载波低于 160 Hz 且周期不超过 1.5 倍 LRA 周期，驱动期改为实测载波周期；短 tap 不离开共振。出处 `annibale_haptic_stream.inc` 行 34～41、173～188、206～214。
5. 驱动日志中的整数频率是汇报用换算，不能当作合成器目标频率。出处 `annibale_haptic.c` 行 815～820。

## 7. Q 值测量方案

1. 频率扫频加实时阻抗：固定低电压和温度，用 DIRECT_PLAY 以若干频率短促驱动，读取 `HAP_CFG_RT_LRA_IMPED`；以阻抗或导纳峰确定 f0 与半功率带宽，按 `Q=f0/Δf` 计算。寄存器位数、单位和测量条件需要高通 vendor 驱动确认。
2. 自动谐振跟踪：启用 `HAP_CFG_AUTORES_CFG` bit 7，让硬件闭环追踪谐振，再读取状态或周期寄存器。该方案适合测 f0，Q 仍需带宽或衰减数据；当前驱动明确关闭 auto-res，能否在播放中安全切换未验证。
3. 自由衰减：先以共振短促驱动，再停止激励，利用反电动势过零或幅度衰减估算 `Q=πn/ln(x0/xn)`。当前只确认 zero-cross timeout fault bit，尚未发现可直接读出反电动势幅度或过零时间戳的寄存器。
4. 外部观测：用加速度计、激光测振或显微位移视频，在共振和偏离共振各测稳态响应，再配合电压与阻抗计算 Q。该方案不依赖未公开寄存器，但需要外部固定或仪器。
5. 电流电压法：若能测量驱动电流与端电压，可扫频得到机械导纳峰和带宽。当前驱动只有 SPMI 寄存器访问，没有电压电流采样链路。

以上仅是方案，本轮未对设备执行任何测量。

## 8. 推测

1. V57 的 DefaultSharpness 0.422601 很可能对应默认谐振附近档 135.646600 Hz。依据是该值与既有约 134 Hz 观测接近，且该档在配置中处于默认频率区域。
2. `TransposeFactor=1.6956` 可能服务于动态 `HapticSharpnessControl`。依据是配置结构和动态控制语义；静态事件播放是否叠加转调未确认。
3. AID8023 保护链会改变最终马达响应，因为 AUHapticsProtection 使用机型 plant 参数约束输出；具体影响量需要继续还原 AU 参数映射。

## 9. 缺口

1. 部分回答：三个数组在 AudioToolbox 的触感合成解析器中生成，元素为 `LayerTypeID | ZoneTypeID << 8`，按 plist zone 顺序追加，见[触感事件 ID 数组](2026-11-30-ro-haptic-event-ids.md)；V57 实际加载的 plist 与 ZoneTypeID 原始值仍缺。
2. `Concave`、`CurveCoefficientA`、`CurveCoefficientB` 的数学式仍未还原：解析器读取这三个键并分四类写入合成单元，与 intensity 结合的运算函数未找到，见[触感事件 ID 数组](2026-11-30-ro-haptic-event-ids.md)。
3. `TransposeFactor` 是否叠加到静态事件播放。
4. AudioToolbox 层解析和 libEmbeddedSystemAUs gain connection／transform 的完整实现。
5. K90 马达 Q 值与实时阻抗寄存器单位。
6. 高通 hv-haptics 自动谐振、ringdown 和反电动势测量寄存器语义。

## 10. 统计与产物

- 已确认 6 条、推测 5 条、缺口 8 条；notes 在 `out/ida/ro-2026-11-30/b2-3/notes.md`。
- 主会话复核记录在 `out/ida/ro-2026-11-30/b2-3/review-main.md`。
- 主要 IDA 输入：`out/ida/ro-2026-11-30/t2b/CoreHaptics.i64`、`out/ida/ro-2026-11-30/b2-3/AudioToolbox.flat.i64`、`out/ida/ro-2026-11-30/b2-3/libEmbeddedSystemAUs.flat.i64`。
