# 触感服务端事件 ID 数组只读分析（题 2）

跟进：`docs/analysis/2026-11-30-ro-haptic-synthesis.md` 缺口 1、2。适用版本：iOS 26.6.2（23G90）、iPhone18,3/V57AP dyld_shared_cache 抽出的 AudioToolbox.flat 与 libEmbeddedSystemAUs.flat。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-2/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话用 idalib 复核两条已确认结论（`out/ida/ro-2026-11-30/b2-3/AudioToolbox.flat.i64`）：

1. 事件 ID 编码：get_bytes 读 0x1bc3a3744 起 40 字节逐条手解，`ORR W8, W21, W28,LSL#8` 及后续 `LDRB [X27,#0x1C]`、`MOV #0x68/#0x50`、`CSEL` 序列与 notes 逐字节一致。复核成立。
2. capability 对象 vector 偏移：lookup_funcs 确认函数归属，decompile sub_1BC3A55EC 显示 dst+0x38/+0x50/+0x68 三个 vector 区域，与 notes 一致；逐 key 对应仍按 notes 分层属推测。复核成立。

## 2. 数组生成位置与编码（已确认）

三个事件 ID 数组在 AudioToolbox 的触感合成解析器（源文件名 `HapticSynth_Parser.mm`）中生成，核心函数 `walkLayerList`／`walkZoneList`，flat 地址 `sub_1BC39FE14`。`queryCapabilities` 本体是 `-[AVHapticServerInstance queryCapabilities:reply:]`（`sub_1BC3D7868`），reply block `sub_1BC3D8470`。

编码与顺序：

- `eventID = LayerTypeID | (ZoneTypeID << 8)`，`ZoneTypeID < 0x80` 才接受。
- 每解析一个 zone 追加一次，循环按 plist `Zones` 数组下标递增，数组顺序就是 plist zone 顺序，不按数值重排。
- locality capability 值对象 0x80 字节：`+0x00` locality 字符串、`+0x18` LayerTypeID、`+0x1c/+0x1d` 层类别与 sustained 布尔、`+0x20` locality gain、`+0x24/+0x28` transient/continuous default sharpness、`+0x2c/+0x30` default intensity、`+0x38/+0x50/+0x68` 三个 uint32 event-ID vector。

## 3. V57 的事件编号（12 月 2 日复核）

23G90 完整系统文件目录 rootfs.slt 包含 `Library/Audio/Tunings/V57/Haptics/hapticengineconfig.plist`。裁剪用的 system.files 仅列出 Generic/Haptics/Config 中的同名文件。提取后的 rootfs 中两份均在，分别为 23,508 和 1,694 字节。Generic 和 V57 内容不同。

23G90 的 -[AVHapticServer loadSynthPreset] 从 /Library/Audio/Tunings 开始，0x1bc3e5618 用产品名、Haptics、hapticengineconfig 三部分构造候选项。对已解析的候选，0x1bc3e563c 检查闭环触觉能力；走通用配置的分支在 0x1bc3e5774 传入 Generic、Haptics、Config、hapticengineconfig 四部分。选择分支的实际执行情况没有同一 K90 轮次的音频进程记录。

按原始 V57 二进制 plist 遍历六个 45 项正弦层，所有层的第 n 项（下标从零开始）均为 `ZoneTypeID=n+1`，取值从 1 到 45。Default、FullGamut、DefaultWithFullStrength 的 continuous/transient LayerTypeID 分别为 95/96、100/101、93/94。每个层的事件编号为 `LayerTypeID | ((n+1)<<8)`。

## 4. 三项静态计算

按相应 locality 直接使用其 45 项层且客户端选择 `nearest_int(sharpness * (count-1))` 时：

| 输入 | sharpness | 下标 | ZoneTypeID | RootFreq | 事件 ID |
|---|---:|---:|---:|---:|---:|
| 充电 continuous Default | 0.422601 | 19 | 20 | 126.222899 Hz | 0x145f |
| 键盘 transient FullGamut | 0.31 | 14 | 15 | 111.948998 Hz | 0x0f65 |
| 开关 transient DefaultWithFullStrength | 0.4 | 18 | 19 | 123.229465 Hz | 0x135e |

K90 的充电段历史读数约 134 Hz，来自端侧波形。上表按 V57 层的 RootFreq 计算。仅修正 ZoneTypeID 只改变事件 ID 高字节，频率仍为 126.222899 Hz。没有同一激励下的最终能力回复、运行时选中事件与输出波形，无法将这项差值分配到查表、合成或输出处理。

## 5. 三个 vector 与 capability key 的对应

在 AudioToolbox 的 `sub_1BC3D8470` 中，每个分支将独立的 CFString 传入 X2 作比较。命中后用 LDP 读取对应 vector 的起止指针。

| CFString 和 ADRL 地址 | LDP 地址 | vector |
|---|---:|---:|
| HapticTransientEventIDs，0x1bc3d8864 | 0x1bc3d888c | +0x38 |
| HapticContinuousSustainedEventIDs，0x1bc3d88d4 | 0x1bc3d88fc | +0x50 |
| HapticContinuousNonsustainedEventIDs，0x1bc3d8944 | 0x1bc3d896c | +0x68 |

地址依据为原始逐指令摘录 `out/ida/ro-2026-11-30/b3-2/disasm-query-block.txt`，三组都可从比较继续追到数组建立调用。

## 6. Concave 曲线（部分确认）

parser 确认读取 `CustomGainCurve`、`GainMode`、`Concave`、`CurveCoefficientA`、`CurveCoefficientB`，系数经 `sub_1BC454D5C` 按 transient/sustained/non-sustained/custom 四个分支写入合成单元；libEmbeddedSystemAUs 中 `AUHapticSynth::SetProperty` 把 layer-item scope 属性转发给 layer element。但把 intensity 与 A/B 结合的最终浮点运算函数未找到，`gain = intensity^A` 无二进制证据，数学式仍属缺口。

## 7. 缺口

- 设备实际调用的 locality、sustained 类型、返回数组大小及被选 ID，尚缺同次请求记录。
- 本机拥有两个配置文件，V57 对应文件可以解析。移植构建最终加载的产品配置需核对音频进程运行记录。
- Concave A/B 数学式、充电约 134 Hz 与静态查表值的差异仍待查。

## 8. 统计与产物

已确认 11 项、推测 5 项、缺口 2+2 项（按 notes 分节口径）。IDA 库：`out/ida/ro-2026-11-30/b2-3/AudioToolbox.flat.i64`、`out/ida/ro-2026-11-30/b2-3/libEmbeddedSystemAUs.flat.i64`；主会话复核用 AudioToolbox.flat.i64。
