# 亮度上限与 EDR／HBM 只读分析（可选题 11a）

适用版本：iOS 26.6.2（23G90）、iPhone18,3 共享缓存与 rootfs backboardd；K90 对照为 `docs/analysis/data/annibale.dts.gz` 与本项目内核当前工作树。分析日期：2026-11-30。只读分析，未操作设备。子题 notes 在 `out/ida/ro-2026-11-30/b2-11a/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 结论摘要

backboardd 只把 0～1 亮度、最低亮度和提交标志写成 BrightnessSystem 属性，自身不读面板 HBM 参数、不计算 EDR 余量。物理尼特上限、SDR 曲线、EDR 上限和动态 cap 由 CoreBrightness／BrightnessControl 根据背光服务属性、背光校准数据和 EDR 能力字典计算。

EDR 可用余量核心公式（已确认）：`clamp(min(brightnessCap,panelMax) / min(panelMax,sdrBrightness), minHeadroom, maxHeadroom)`，见 CBEDR `sanityCheck`（CB 0x1e2630e64）、`availableHeadroom`（0x1e2631028）、`clampHeadroom:`（0x1e2630eb0）。

## 2. backboardd 的转发边界（已确认）

`-[BKDisplayBrightnessController setBrightnessLevel:reason:options:]`（bb 0x100016f70）只构造 `Brightness` 浮点与 `Commit` 布尔两个键，经 helper（bb 0x100002994）对 BrightnessSystem 对象 `setProperty:forKey:`。外层属性键平时为 `DisplayBrightness`，options 含 8 时为 `DisplayInitialBrightness`；只有 options 含 2 且键或值与上次不同时才写。`setMinimumBrightnessLevel:fadeDuration:`（bb 0x1000027c0）写 `BrightnessMinPhysical[WithFade]`。事务管理器只决定何时提交同一个归一化亮度。backboardd 内没有任何尼特上限、EDR 或 DBV 计算。

## 3. 上限的三层来源（已确认）

1. 运行时属性：`IODisplayParameters` 的 `brightness{min,max}`、`BrightnessMilliNits{min,max}`、`BrightnessMicroAmps`，由 `BCAppleBacklightBrtControl initWithService:`（BC 0x2294ce8e0）读取，millinits 除 1000 得 `_minNits/_maxNits`。
2. 背光节点数据：`backlight-calibration-parameters`、`backlight-marketing-table`（缺失则显示初始化失败退出）、`digital-dimming-min-nits`、`user-accessible-max-nits`、`aot-accessible-min-nits`（CB 0x1e2741c1c 初始化链）。初始化后发布 `VirtualBrightnessLimits` 与 `DisplayPanel/ProductLuminance*` 属性。
3. EDR 能力字典：`initialiseEDR`（CB 0x1e2674694）读 `EDRPotentialHeadroom`、`EDRReferenceHeadroom`、`EDRSecondsPerStopDefault`、`EDRExitSecondsPerStop`、`MaxNitsEDR`。整个字典为 nil 时取缺省值 potential 16.0、reference 10.0、maxNitsEDR 1600.0、两个 seconds-per-stop 0.5 与 0.75；字典存在时 potential 与 `MaxNitsEDR` 直接取 floatValue，缺键得 0，reference 缺键沿用 potential。`updateSDRLimits:` 缺省 maxNits 600、minNits 2；`updatePanelLimit:` 缺省 2175。

动态限制：RTPLC 按 APCE 在 backlightParams 表中插值压低 HDR 目标（CB 0x1e2676c5c）；SBIM 可 cap headroom 请求；Aurora、AOD、EcoMode、Domino、AutoDim 状态会丢弃或冻结 EDR 请求（CB 0x1e2647e44）。

## 4. V57AP `/backlight` 设备树数值（已确认）

定点数按 16.16 解读：`user-accessible-max-nits` 1060.0、`edr-max-nits` 1600.0、`EDRPotentialHeadroom` 8.0、`EDRReferenceHeadroom` 12.0、`EDRSecondsPerStopDefault` 约 0.1 s/stop、`EDRExitSecondsPerStop` 0.75 s/stop、`LmaxProduct`/`max-nit-value` 3000。节点还含 `backlight-marketing-table`、`dcp-brightness-node`、`use-AAB-architecture`、`rtplc-hdr-recovery-curve-nits`。3000 未出现在 EDR 初始化读取路径上，属面板/产品能力元数据。

## 5. K90 面板 DBV 与 HBM 对照（已确认数据 + 推测分界）

Android DTS 数据：DCS 调光范围 0x05～0x3fff；出厂上限 `mi,mdss-fac-brightness-max-level = 0x1a5e`（6750）；HBM on 命令写 DBV `0x34bc`（13500）、HBM off 写 `0x1554`（5460）；doze HBM `0x0261`；`qcom,mdss-dsi-panel-peak-brightness = 0x1e84800` 单位未确认。

正常与 HBM 的 DBV 分界已由设备树确认：面板节点 `qcom,mdss_dsi_p11_42_0d_0a_dsc_cmd` 写明 `mi,max-brightness-normal = <0x1a5e>`，`qcom,mdss-dsi-bl-max-level = <0x3fff>` 为含 HBM 的全量程上限（见待办 P19 与[亮度分析](2026-11-02-brightness-control.md)）。推测：`0x34bc` 是 HBM on 时写入的高亮度 DBV；各 DBV 对应的尼特值仍需 Android 面板驱动映射表。

本项目现状：内核 `kBLValueMax = 0x1a5e`、`kBLMilliNitsMax = 400000`，即发布范围 5～400 nits、DBV 上限 6750；只发布 `backlight-calibration-parameters` 与 `backlight-marketing-table`（5/140/400 nits 猜测曲线）。用窄范围 git grep 确认项目没有发布 `edr-max-nits`、`user-accessible-max-nits`、`EDR*Headroom`、`MaxNitsEDR`，也没有发送 HBM on/off 命令序列。

## 6. 对本项目的直接对照

1. SDR 滑块：当前 5～400 nits 猜测曲线能让 CoreBrightness 工作，但远低于 V57AP 的 1060 nits 用户可访问上限，也大概率低于 K90 正常上限。
2. EDR／HBM：仅实现 `IOMFBBrightnessLevel` 不够。按[能力字典生成路径](2026-11-30-ro-brightness-capabilities.md)，打开 EDR 最少要发布高于 millinits 上限的 `edr-max-nits`，不发布 `EDRPotentialHeadroom` 时余量上限为缺省 2.0；brightnessCap／panelMax 还要能映射到 DBV 6750 以上的 HBM 命令序列。
3. K90 正常／HBM 尼特分界确认前，`MaxNitsEDR` 与用户上限需按 K90 面板数据另定；V57AP 数值只作苹果原生契约示例。

## 7. 缺口

1. 已回答：`BCAppleBacklightBrtControl initWithService:` 一次组装 `_capabilities`，`MaxNitsEDR` 与两个 headroom 键总会写入，见[能力字典生成路径](2026-11-30-ro-brightness-capabilities.md)。
2. 部分回答：本项目拿到的字典存在且不缺键，可推出 MaxNits、MaxNitsPanel、MaxNitsEDR 均为 400，EDRPotentialHeadroom 2.0、EDRReferenceHeadroom 0.0，EDR 余量恒为 1.0，见[能力字典生成路径](2026-11-30-ro-brightness-capabilities.md)；仍需真机 `capabilities` 日志确认。
3. QuartzCore／CA 的 EDR headroom 请求来源与键名编码未分析。
4. 已回答：AppleARMBacklight（AppleARMPlatform）发布 IODisplayParameters 并钳制 `brightness-nits-cap`，内核不消费 `VirtualBrightnessLimits`，见[亮度内核侧](2026-11-30-ro-backlight-kernel.md)。
5. K90 DBV 到 nits 的准确映射缺，不能只用 DBV 比例换算。
6. libEDR 未分析。

## 8. 统计与产物

已确认 36 条、推测 4 条、缺口 6 条（按 notes 第 2～4 节编号条目）。IDA 库：`out/ida/ro-2026-11-30/b2-11a/CoreBrightness.flat.i64`、`BrightnessControl.flat.i64`、`backboardd.i64`。主会话复核：设备树三个定点值与内核常量范围逐字核对一致；IDA 复核 EDR 余量公式、`initialiseEDR` 读键与缺省值、backboardd 亮度属性构造和 `BrightnessMilliNits` 换算，均一致，缺省值的生效条件已补进第 3 节。
