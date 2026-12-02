# P14 GPS 与运动/环境传感器根因排查（2026-12-01）

跟进：docs/backlog/platform.md P14。日期：2026-12-01。适用版本：分支 k90-port 当前工作树。分析范围：静态源码与既有真机记录复核。详细出处见 `out/rca-2026-12-01/g28/notes.md` P14 节。

## 1. 结论（已定因：样本已到内核，input26 到 iOS 的最后一跳未接通）

ADSP 加速度样本已进入内核，但内核样本结构、input26 accel/gyro HID 服务与 proximity usage 均未对齐 iOS 契约；registry 校准持久化又因 apps_std `frename ext 33` 未实现而失败。实现后需真机验收；GPS 部分受无卫星、无插卡环境限制。

## 2. 现象与已有记录

- ADSP sensors PD 已走到 attach、register、init2 成功，s2s 轮加速度计样本进内核并合成约 9.79 m/s²。
- 方向与自动亮度没有有效输入；proximity 服务按现状不能被 backboardd 的通话息屏路径认领。
- registry 写回因 `frename ext 33` 返回 ENOSYS 而不能落盘。
- GPS 部分受无卫星、无插卡环境限制，本轮不扩展到卫星与插卡环境验收。

## 3. 根因与证据链（已确认）

- 内核 SSC 只查找 ambient_light、proximity、registry、accel；accel 样本换算成 milli-m/s² 后只存 `ssc_accel_milli[3]` 静态变量，未进公开样本结构（`annibale_sensors_ssc.inc:1-17`、`55-64`）。
- input26 `annibale_sensor_sample` 只有 ALS 与 proximity 字段；服务注册只有触摸、按键、proximity、ALS，没有 accel/gyro（`input26_service.c:101-124`、`534-624`、`626-686`）。
- iOS 匹配链要求 accel 的 DeviceUsagePairs 含 `{0xff00,3}` 且 Built-In=true，gyro 为 `{0xff00,9}`；系统只查 DeviceUsagePairs，不查 PrimaryUsage。
- accel 事件 type 13 的字段 `0xd0000/1/2` 为 XYZ、`0xd0003` 非 shake 为 0；gyro 为 type 20 字段 `0x140000/1/2`；均为 16.16 定点。
- input26 prox 注册为 `0xff00/5`，而 backboardd 通话息屏与 iPhone18,3 设备树均为 `0xff00/8`，精确 usage 不匹配，`_proximityServiceWrapper` 无法认领。
- ALS `0xff00/4` 主路径正确。
- 原生内核 ALS copyEvent 显式写 `0xC000B`，`0xC000A` 是另一浮点派生量；input26 写 `FIELD_ALS_ILLUMINANCE=0xc000a` 并另调 IOHIDEventCreateAmbientLightSensorEvent，最终消费哪个字段未确定。
- registry 写回卡在 apps_std `frename`（method 31/ext 33）ENOSYS；内核当前只支持 ext 31 与 36（`annibale_adsp_apps_std.inc:57-60`、`779-786`）。

## 4. 推测

主根因在最后一跳：样本虽到内核，但未通过 input26 虚拟 HID 进入 CoreMotion、backboardd 与 CoreBrightness，方向与自动亮度因此无输入。高通 SSC 输出可能已在 ADSP 内部分校准并完成坐标变换，也可能仍需 orient 组在 AP 侧转换；接入 HID 后可用静止重力方向判定。

## 5. 已排除的原因

- ADSP 加速度样本未进入内核：已排除，s2s 轮已有约 9.79 m/s² 样本。
- ALS usage 主路径错误：已排除，`0xff00/4` 主路径正确。
- proximity 服务未注册：已排除，服务已注册但 usage `0xff00/5` 与 iOS 契约要求的 `0xff00/8` 不匹配。

## 6. 修复方向

按 iOS HID 契约补齐最后一跳：内核实现 `frename ext 33` 并公开 accel 样本结构；input26 注册符合 DeviceUsagePairs 的 accel/gyro 服务，prox 改为 `0xff00/8`，事件字段、16.16 定点、ReportInterval 与批量语义对齐原生服务。ALS 需先确定 lux 最终消费字段再修正，不能用伪造方向或无来源校准值替代真实传感器链。

## 7. 缺口与所需条件

- gyro 的 SUID、订阅、解码、样本结构与 HID 服务全缺。
- accel 公开队列、时间戳、批量事件语义与陀螺同步缺失。
- ALS lux 最终消费字段与编码未确定。
- SUID 归属（GLS6151、vl53l8、ultrasound prox 区分）未确认。
- `frename` 实现后的原子性未验证。

## 8. 轮次与产物

实现后一轮真机验收：内核实现 frename 与公开 accel 样本，input26 注册 `0xff00/3` accel（接受 ReportInterval/Shake）、prox 改 usage 8；判据包括 missing accel HID service plugin 清零、type 13 到达、ReportInterval 写入可达、prox 匹配、静止水平/竖直核对重力轴向、registry `ext 33 ENOSYS` 清零与 persist 文件出现。ALS 字段修正后另测自动亮度；不出声不振动。产物为 `out/rca-2026-12-01/g28/notes.md` P14 节与本文档。复核记录：`input26_service.c:684` prox_service 注册行与 `HID_PAGE_APPLE_VENDOR 0xff00` 常量核对一致；`annibale_adsp_apps_std.inc:779-786` ext 分支仅覆盖有限集核对一致。
