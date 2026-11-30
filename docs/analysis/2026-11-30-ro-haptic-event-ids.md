# 触感服务端事件 ID 数组只读分析（题 2）

跟进：`docs/analysis/2026-11-30-ro-haptic-synthesis.md` 缺口 1、2。适用版本：iOS 26.6.2（23G90）、iPhone18,3/V57AP dyld_shared_cache 抽出的 AudioToolbox.flat 与 libEmbeddedSystemAUs.flat。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-2/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话用 idalib 复核两条已确认结论（session f06ab476，库 `out/ida/ro-2026-11-30/b2-3/AudioToolbox.flat.i64`）：

1. 事件 ID 编码：get_bytes 读 0x1bc3a3744 起 40 字节逐条手解，`ORR W8, W21, W28,LSL#8` 及后续 `LDRB [X27,#0x1C]`、`MOV #0x68/#0x50`、`CSEL` 序列与 notes 逐字节一致。复核成立。
2. capability 对象 vector 偏移：lookup_funcs 确认函数归属，decompile sub_1BC3A55EC 显示 dst+0x38/+0x50/+0x68 三个 vector 区域，与 notes 一致；逐 key 对应仍按 notes 分层属推测。复核成立。

## 2. 数组生成位置与编码（已确认）

三个事件 ID 数组在 AudioToolbox 的触感合成解析器（源文件名 `HapticSynth_Parser.mm`）中生成，核心函数 `walkLayerList`／`walkZoneList`，flat 地址 `sub_1BC39FE14`。`queryCapabilities` 本体是 `-[AVHapticServerInstance queryCapabilities:reply:]`（`sub_1BC3D7868`），reply block `sub_1BC3D8470`。

编码与顺序：

- `eventID = LayerTypeID | (ZoneTypeID << 8)`，`ZoneTypeID < 0x80` 才接受。
- 每解析一个 zone 追加一次，循环按 plist `Zones` 数组下标递增，数组顺序就是 plist zone 顺序，不按数值重排。
- locality capability 值对象 0x80 字节：`+0x00` locality 字符串、`+0x18` LayerTypeID、`+0x1c/+0x1d` 层类别与 sustained 布尔、`+0x20` locality gain、`+0x24/+0x28` transient/continuous default sharpness、`+0x2c/+0x30` default intensity、`+0x38/+0x50/+0x68` 三个 uint32 event-ID vector。

## 3. 事件 ID 序列（已确认编码 + 条件性数值）

若 plist 的 `ZoneTypeID` 等于数组下标 z=0..44（现有证据支持的解释，原始值缺失见缺口 1），各 locality 的事件 ID 序列为 `层ID + (z << 8)`、每层 45 项：

| locality／层 | LayerTypeID | 序列 |
|---|---|---|
| Default continuous | 95（0x5f） | `0x5f + (z<<8)` |
| Default transient | 96（0x60） | `0x60 + (z<<8)` |
| DefaultWithFullStrength continuous | 93（0x5d） | `0x5d + (z<<8)` |
| DefaultWithFullStrength transient | 94（0x5e） | `0x5e + (z<<8)` |
| FullGamut continuous | 100（0x64） | `0x64 + (z<<8)` |
| FullGamut transient | 101（0x65） | `0x65 + (z<<8)` |

完整 45 项数组在 notes 第 1.4 节。即使 ZoneTypeID 实际是 1..45，数组顺序与频率 index 不变，仅高字节统一加 0x100。

## 4. zone 与频率计算（推测）

沿用已确认客户端公式 `index = nearest_int(sharpness * (count - 1))`、count=45：

| 输入 | sharpness | index | zone 频率 | 事件 ID 候选 |
|---|---:|---:|---:|---|
| 充电 continuous Default | 0.422601 | 19 | 126.222899 Hz | 0x135f |
| 键盘 transient FullGamut | 0.31 | 14 | 111.948998 Hz | 0x0e65 |
| 开关 transient DefaultWithFullStrength | 0.4 | 18 | 123.229465 Hz | 0x125e |

该结果仍与既有约 134 Hz 现场观测冲突。已确认的追加顺序不受影响，候选原因有三：sustained/nonsustained 数组的元素数量、ZoneTypeID 原始值、客户端 fallback。

## 5. 三个 vector 与 key 的对应（推测）

value `+0x38` 高度可能是 `HapticTransientEventIDs`（追加逻辑在层类别布尔为零时直接用 +0x38）；`+0x50/+0x68` 按 sustained 布尔选择，高度可能分别是 `HapticContinuousSustainedEventIDs`／`HapticContinuousNonsustainedEventIDs`。query block 按 key 分发的逐条对应尚未确认（Hex-Rays 丢失 `isEqualToString:` 第二参数）。

## 6. Concave 曲线（部分确认）

parser 确认读取 `CustomGainCurve`、`GainMode`、`Concave`、`CurveCoefficientA`、`CurveCoefficientB`，系数经 `sub_1BC454D5C` 按 transient/sustained/non-sustained/custom 四个分支写入合成单元；libEmbeddedSystemAUs 中 `AUHapticSynth::SetProperty` 把 layer-item scope 属性转发给 layer element。但把 intensity 与 A/B 结合的最终浮点运算函数未找到，`gain = intensity^A` 无二进制证据，数学式仍属缺口。

## 7. 缺口

1. V57 原始 plist 每个 zone 的 `ZoneTypeID` 数值缺失：本地 `t2b/hapticengineconfig.plist` 不是含 45 档正弦层的 V57 文件。需要从系统卷或 cryptex 取原始 `/Library/Audio/Tunings/V57/Haptics/hapticengineconfig.plist`。
2. sustained/nonsustained 数组归属未确认（见第 5 节）。
3. Concave A/B 数学式未还原。
4. 充电约 134 Hz 现场观测未解释，依赖缺口 1、2 补齐后重算。

## 8. 统计与产物

已确认 11 项、推测 5 项、缺口 2+2 项（按 notes 分节口径）。IDA 库：`out/ida/ro-2026-11-30/b2-3/AudioToolbox.flat.i64`、`out/ida/ro-2026-11-30/b2-3/libEmbeddedSystemAUs.flat.i64`（子 agent session 均已关闭）；主会话复核用 AudioToolbox.flat.i64 session f06ab476。
