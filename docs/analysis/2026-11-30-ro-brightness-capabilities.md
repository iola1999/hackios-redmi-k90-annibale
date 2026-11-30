# CoreBrightness 能力字典生成路径只读分析（题 3）

跟进：`docs/analysis/2026-11-30-ro-brightness-edr-hbm.md` 缺口 1、2。适用版本：iOS 26.6.2（23G90）、iPhone18,3 共享缓存；K90 侧为本项目内核当前工作树。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-3/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话用 idalib 字节级复核两条（session 5be171c6，库 `out/ida/ro-2026-11-30/b2-11a/BrightnessControl.flat.i64`）：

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

因此运行时的实际字典可完整推出：MaxNits=MaxNitsPanel=MaxNitsEDR=400.0、MinNits=5.0、EDRPotentialHeadroom=2.0、EDRReferenceHeadroom=0.0、ramp 缺省 0.5/0.75。EDR 峰值被钳在 SDR 上限 400 内，满滑块余量恒 1.0。

## 5. 最少键（回答题目）

- 开 EDR：只需发布 `edr-max-nits`（须高于 millinits 上限）。若 millinits 上限本身被抬到 HBM 峰值，才必须加 `user-accessible-max-nits` 压回 SDR 上限。
- 关 EDR：维持现状即可，一个键都不用发。

## 6. 内核侧与转发链

kernelcache 明文扫描确认 `MaxNitsEDR`、`EDR*Headroom`、`edr-max-nits`、`MaxNitsPanel` 在 AP 内核出现次数为 0：键名组装只在用户态 BrightnessControl。CB→CAWindowServerDisplay 转发链已确认（CBBrightnessProxyCA→`brightnessCapabilities`，QC preset 路径回写同一套五键），但 BC 字典如何首次进入 CA 显示对象未闭合；QuartzCore 内有 `_IOMobileFramebufferGetBrightnessControlCapabilities` 导入串，可能存在经 IOMFB/DCP 的另一条路径，列入缺口。

## 7. 推测与缺口

推测：`_capabilities` 很可能就是 CAWindowServerDisplay `brightnessCapabilities` 的内容来源或两者同源（键名完全一致、内核无明文、全缓存只有 BC 组装）；reference 0.0 缺省的位模式解读有旁证但无独立权威证据；reference 0.0 对 CBEDR 运行行为的影响未知。

缺口：BC→CA 传递链未闭合；`use-AAB-architecture`、RTPLC 设备树键的消费点未覆盖；reference headroom 语义需 CBEDR 全量反编译或真机 `EDR copyStatusInfo` 验证；运行时实际字典内容需真机 `capabilities = %{public}@` 日志确认。

## 8. 统计与产物

已确认 40 条、推测 4 条、缺口 4 条。IDA 库：`out/ida/ro-2026-11-30/b2-11a/CoreBrightness.flat.i64`、`BrightnessControl.flat.i64`、`out/ida/ro-2026-11-30/t4/QuartzCore.flat.i64`（子 agent 均已关闭）；主会话复核用 BrightnessControl.flat.i64 session 5be171c6。
