# P2 充电振动与手电根因排查（2026-12-01）

跟进：docs/backlog/platform.md P2。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/s8/notes.md` P2 节（已确认 33/推测 8/缺口 7）。

## 1. 结论

充电段测得约 134 Hz，K90 马达的谐振频率约 173.7 Hz。已有数据能确认激励频率偏低，K90 的 Q 值和同条件机械加速度未测，无法给出相对 iPhone 的实测强度。手电驱动有亮度映射、持续时间限制及电池温度 45°C 保护。

## 2. 现象与已有记录

批 29 实测充电段 0.70、134 Hz、384 ms；第六版 2470 mV、175 Hz 后转 129 Hz。handoff 已列 160 Hz 取舍为用户决定项。

## 3. 根因与证据链（已确认）

- 第 7 个周期起低频长段按载波驱动（`annibale_haptic_stream.inc:34-41`、`173-188`、`206-214` 逐字核实）；s2n/s2q/s2s 日志均含 carrier 文案。
- 频率冲突边界：V57 plist continuous 层 45 zones 按 ZoneTypeID 1-45 排列；客户端公式 index 19 对应 ZoneTypeID 20（126.2 Hz），现场观测约 134 Hz 更接近 ZoneTypeID 23（135.6 Hz）；sustained/nonsustained 数组未还原。
- 插线开机触发链确认到 SpringBoard 三重与门 1003→1106→0.4s continuous，但 `_powerSourceWantsToPlayChime` 是否读取后清除未定位；日志中 `Should chime` 为 0 可能因级别过滤，不能判定。
- Q 值测量有现实入口：内核可读 `HAP_CFG_RT_LRA_IMPED`（`annibale_haptic.c:445-472`）但只在初始化/测试后打印。
- 手电内核侧只有线性亮度映射、时限与 45°C 硬断电（`annibale_torch.c:655-685`、`851-918`）；用户态注入层只转发 TorchLevel、supportedProperties 为空（`inject_media.c:366-390`）。

## 4. 推测

把载波提高到 160 Hz 可能改变机械振幅和手感。既有 0.9 倍估计依赖马达模型，尚缺 Q 值和同条件实测。

## 5. 已排除的原因

「iOS 波形未预处理」——Apple 马达模型预处理已确认存在，排除。

## 6. 修复方向

扫频阻抗测 Q 后接入 Apple 马达模型重算驱动参数；手电补分级温控降流与原生热状态发布（只描述不实现）。

## 7. 缺口与所需条件

Q/动子质量/力系数、寄存器单位与测量条件、sustained 数组、chime 读取后清除语义——缺口 7 条见 notes。

## 8. 轮次与产物

真机轮设计（需用户同意出声/振动）：R1 扫频测 Q；R2 134 vs 160 Hz 对照；R3 插线开机与开机后插线 chime 日志对照。复核记录：`annibale_haptic_stream.inc:34-41` 载波驱动注释与 `annibale_torch.c:655-658` 45°C 看护逐字核对一致。
