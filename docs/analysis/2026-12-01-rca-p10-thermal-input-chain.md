# P10 电池温度、PMIC ADC 与热管理输入链根因排查（2026-12-01）

执行级设计与静态复核见[K90 温控、调频与热保护详细设计](../plan/2026-12-20-thermal-clpc-design.md)。

跟进：docs/backlog/platform.md P10。日期：2026-12-01。适用版本：分支 k90-port 当前工作树。分析范围：静态源码与既有记录复核。详细出处见 `out/rca-2026-12-01/p8/notes.md` P10 节与 `docs/analysis/2026-11-30-ro-thermalmonitord.md`。

## 1. 结论（已定因：thermalmonitord 可匹配的输入服务层缺失）

K90 有 tsens 与 vadc 热源，但内核没有提供 thermalmonitord 可匹配的 IOHID 温度服务或 AppleSMCSensorDispatcher；thermalmonitord 又被禁止启动，CPU/GPU/package ceiling、背光上限与充电限流等动作承接层也未齐。只补输入不能形成完整热限制。

## 2. 现象与已有记录

- 待办记录的缺口是缺少 `spmi-adc5-gen3` 驱动与面向 thermalmonitord 的 `IOHIDEventService`。
- 项目当前只在 cpufreq 内直接读取 tsens0/1/2。
- thermalmonitord 仍在用户态启动禁止列表中，动作侧承接层也未实现。

## 3. 根因与证据链（已确认）

- thermalmonitord 的 IOHID 温度服务匹配契约已确定为 `(0xff00,5)`、`(0xff08,1)`、`(0x20,49)` 三组 usage pair；事件类型 15 使用字段 `0x000f0000`（`2026-11-30-ro-thermalmonitord.md:39-52`）。
- K90 设备树有 tsens0/1/2/3 与 `vadc@9000` 通道，硬件热源存在。
- 项目只在内核 cpufreq 中读取 tsens0/1/2，未实现 IOHID 温度服务、AppleSMCSensorDispatcher 或 `spmi-adc5-gen3`（`annibale_cpufreq.c:100-108`、`261-340`）。
- thermalmonitord 仍在用户态启动禁止列表（`mkjobs.py:159-168`）。
- 动作承接层的 CPU/GPU/package ceiling、背光上限与充电限流未实现，输入链补齐后仍缺完整控制链。

## 4. 推测

Tarc 可由 tsens0/1/2 热点合成，TN0n 可先映射 pm8550_flash_therm；这是可实现方案，但未验证 thermalmonitord 是否要求更多传感器同时有效。真机判据是放行后 thermalmonitord 能匹配服务、收到 type 15 温度事件，并进入后续控制路径。

## 5. 已排除的原因

- 板级温度硬件不存在：已排除，tsens0/1/2/3 与 `vadc@9000` 均在设备树中存在。
- thermalmonitord 输入匹配契约未知：已排除，三组 usage pair 与事件字段已有静态确证。

## 6. 修复方向

先按原生 HID 契约实现 IOHID 温度服务或 AppleSMCSensorDispatcher，并补 `spmi-adc5-gen3` 通道换算；随后再放行 thermalmonitord。动作侧需按原生热管理语义补 CPU/GPU/package ceiling、背光上限与充电限流承接层，不能用写死显示状态或禁用服务代替温控链路。

## 7. 缺口与所需条件

- thermalmonitord 是否要求更多传感器同时有效未确认。
- Tarc、TN0n 等传感器映射尚未实现与验收。
- CPU/GPU/package ceiling、背光上限与充电限流承接层未实现。
- 本题与 P19 的 HBM 温控限幅互为前置；HBM 开启前需要明确温控限幅落点。

## 8. 轮次与产物

当前不建议直接开真机轮；应先实现 IOHID 温度服务或 dispatcher，再放行 thermalmonitord 做首轮验收。产物为 `out/rca-2026-12-01/p8/notes.md` P10 节与本文档。复核记录：`mkjobs.py` 禁用列表中的 thermalmonitord 逐字核对一致。
