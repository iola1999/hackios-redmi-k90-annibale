# CoreBrightness 能力字典生成路径只读分析（题 3）

跟进：`docs/analysis/2026-11-30-ro-brightness-edr-hbm.md` 缺口 1、2。适用版本：iOS 26.6.2（23G90）、iPhone18,3 共享缓存；K90 侧为本项目内核当前工作树。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-3/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话用 idalib 字节级复核两条（`out/ida/ro-2026-11-30/b2-11a/BrightnessControl.flat.i64`）：

1. `caps["MaxNitsEDR"]` 写入：指令序列解码 ADRL X3 目标 0x2839d7078 为 cfstring 对象，cstring 内容逐字节为「MaxNitsEDR」。复核成立。
2. headroom 缺省常量对象：unk_2839DA780 值字节 `00 00 00 40`（float 2.0）、unk_2839DA770 全 0（float 0.0），isa 一致。复核成立。

## 2. 生成路径（已确认）

`BCAppleBacklightBrtControl initWithService:`（BC 0x2294ce8e0，1367 条指令）一次性组装 `_capabilities` 字典：

- 无条件写入：`MaxNits`、`MaxNitsPanel`（均为 BrightnessMilliNits.max/1000）、`MinNits`、`RegistryID`、`NitsToUserBrightnessTable`（marketing 表存在走驱动表，缺失走人工映射兜底）。
- **`MaxNitsEDR` 也无条件写入**：有 `edr-max-nits` 属性时解析 16.16 定点，没有时回退为 millinits 上限（BC 0x2294cfb60-cfc04）。
- `user-accessible-max-nits` 存在时改写 self+48 并以 "MaxNits" 键覆盖（BC 0x2294cfc78-cfc94）；`MaxNitsPanel` 保留 millinits 上限。即用户可访问上限经改写 MaxNits 生效，字典里没有独立 user-accessible 键。
- headroom 键缺失时写入常量：非 DFR 显示上 `EDRPotentialHeadroom` 缺失时写常量 2.0、`EDRReferenceHeadroom` 写 0.0（BC 0x2294cf964-cf99c；reference 属性读取嵌在 potential 存在分支内，缺时同样落 0.0 并打日志）。
- ramp 四键缺失时不写，CoreBrightness 侧用 0.5/0.75 缺省；`EDRExitSecondsPerStop` 在 default 存在时继承其值。
- 条件键：DCP、DFR、ThermalMitigation、PCCTable、LmaxProduct、Aurora 系列等，属性存在才写。

## 3. CoreBrightness 侧消费（已确认）

`initialiseEDR`（CB 0x1e2674694）：字典为 nil 走缺省 potential 16.0、reference 10.0、maxNitsEDR 1600.0；字典非 nil 时 `EDRPotentialHeadroom` 与 `MaxNitsEDR` 无 nil 检查直接 floatValue（缺键得 0.0），`EDRReferenceHeadroom` 与 ramp 键有键才覆盖。

关键推论：因为生成侧永远写 `MaxNitsEDR` 与两个 headroom 键，「字典存在但缺键得 0」的路径实际走不到；nil 字典缺省（1600/16/10）只在 BC 对象不存在时触发。

## 4. 本项目落在哪条路径（缺口 2 的答案）

本项目内核只发布 `IODisplayParameters`（millinits 5000..400000）、`backlight-calibration-parameters`、`backlight-marketing-table` 与若干 use-* 零 data 键，git grep 确认无 `edr-max-nits`、`EDR*Headroom`、`user-accessible-max-nits`、`MaxNitsEDR`（`MiniAppleARMBacklight.cpp` 及补丁、xnuloader 范围）。

若成功匹配该背光服务并沿默认配置取值，生成侧预期为：MaxNits=MaxNitsPanel=MaxNitsEDR=400.0、MinNits=5.0、EDRPotentialHeadroom=2.0、EDRReferenceHeadroom=0.0、ramp 缺省 0.5/0.75。EDR 峰值被钳在 SDR 上限 400 内，满滑块余量恒 1.0。

## 5. 最少键（回答题目）

- 开 EDR：只需发布 `edr-max-nits`（须高于 millinits 上限）。若 millinits 上限本身被抬到 HBM 峰值，才必须加 `user-accessible-max-nits` 压回 SDR 上限。
- 关 EDR：维持现状即可，一个键都不用发。

## 6. 亮度能力字典进入 QuartzCore 的路径（12 月 2 日复核）

23G90 的 QuartzCore 从显示对象取已有亮度能力。首次查询时，QuartzCore 经 IOMobileFramebuffer 调回用户态 BrightnessControl 的 `capabilities` 方法，读取此前由背光属性生成的字典。核对位置如下。

| 位置 | 观察到的行为 |
|---|---|
| CAWindowServerDisplay 的 getter 0x1841a9cec 和 setter 0x1841a9cb4 | 分别调用后端对象虚表偏移 344 和 352 的方法。 |
| QuartzCore 0x1841ff09c 与 0x18420a674 | 两处传入空的字典参数并调用 0x184200d00。目标函数检查显示状态及已缓存字典；在需要重新读取时，0x184200d84 经共享缓存跳板 0x186bea010 调用 0x2294b9b04。 |
| IOMobileFramebufferGetBrightnessControlCapabilities，0x2294b9b04 | 检查后端和显示关联对象，通过槽 0x27d1a38c8 调用。任一必要条件缺失时返回空。初始化时 0x2294b965c 从 BrightnessControl 动态绑定 BCBrtControlGetCapabilities，0x2294b9668 将结果写入同一槽。 |
| BCBrtControlGetCapabilities，0x2294db4ec | 跳到 0x2294e6640 的 Objective-C 消息桩，selector 为 capabilities。 |
| QuartzCore 0x184200d00 | 无覆盖参数时取查询结果；传入有效字典时使用覆盖值。在锁内更新对象偏移 27488 的缓存。特殊显示模式还有单独的 HDR10 模拟字典分支。 |

项目的 `MiniIOMobileFramebuffer.cpp` 第 367 行描述属性 19 的亮度设置转发。此设置入口接受的是调整亮度的输入；上述能力查询由原生用户态库分派到 BrightnessControl。项目侧应核对背光服务的匹配、IODisplayParameters 和可选 EDR 属性是否可读，详见第 2、4 节。

## 7. 推测与缺口

23G90 原生后端的字典来源已可沿查询路径复核。K90 本轮是否取得背光对象、是否返回空字典、是否触发模式覆盖仍需同轮日志。`use-AAB-architecture`、RTPLC 的消费点和 reference headroom 对 CBEDR 的影响也仍未验证。

## 8. 统计与产物

已确认 40 条、推测 4 条、缺口 4 条。IDA 库：`out/ida/ro-2026-11-30/b2-11a/CoreBrightness.flat.i64`、`BrightnessControl.flat.i64`、`out/ida/ro-2026-11-30/t4/QuartzCore.flat.i64`；主会话复核用 BrightnessControl.flat.i64。
