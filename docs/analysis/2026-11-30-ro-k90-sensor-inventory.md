# K90 原厂传感器清单与订阅参数只读分析

适用对象：REDMI K90（SM8750，annibale）原厂 Android 传感器配置、persist 快照、ADSP 固件字符串与项目内核 SSC 实现。分析日期：2026-11-30。范围：`out/fw-sensors/android-1129/`、`hackios-xnu-userland/fw-adsp/`、`annibale_sensors_ssc.inc`、`annibale_adsp_apps_std.inc`、`input26_service.c` 与既有真机日志。本文不抄校准数值，只写组名、字段类别和文件位置。只读分析，未触碰设备。

## 1. 核对

1. 主会话直接读 `annibale_sensors_ssc.inc` 773～792 行：SUID 查找列表只有 `ambient_light`、`proximity`、`registry`、`accel`；光感与接近用 msg 514 空 payload 订阅，accel 用 msg 513 只编码 sample rate。与 notes 一致。
2. 主会话直接读 `annibale_adsp_apps_std.inc`：扩展方法表只有 `APPS_STD_EXT_STAT=31` 与 `APPS_STD_EXT_FOPEN_ENV_FD=36`，其余 ext 落入默认分支。与 notes 一致。
3. 主会话在 `fw-adsp/adsp.b25` 原始字节中核对：`fstempfile`、`glsx_write_calibration_to_registry`、`sns_accel_cal_persist_s%u` 字符串均存在，偏移与 notes 一致。

复核原文见 `out/ida/ro-2026-11-30/b2-7/review-main.md`。

## 2. 原厂传感器清单

K90 的实际主传感器组：LSM6DSV 加速度计／陀螺仪、QMC630x 磁力计、前置 Goodix GLS6151 光感／接近、后置 Sensortek STK6A2x 光感、GT978x OIS 陀螺仪，另有 SX937x SAR 配置。MMC56x3x 磁力计和 PD9702 OIS 陀螺仪有完整配置，但原厂 Android HAL 清单只列出 QMC630x 与 GT978x，按备选配置处理。

| 传感器 | SSC 数据类型 | 驱动 | 总线与中断 | 唤醒属性 | 出处 |
|---|---|---|---|---|---|
| LSM6DSV 主 IMU | `accel`、`gyro`、`sensor_temperature`、`motion_detect` | `lsm6dsv` | I3C bus 3、DRI IRQ 54、ODR 20–500 | accel／gyro `is_dri=1`，Non-wakeup | `out/fw-sensors/android-1129/odm-etc-sensors/config/sm8750_lsm6dsv_0.json` |
| QMC630x 磁力计 | `mag`，算法层还有 `mag_cal` | `qmc630x` | I2C bus 1、IRQ 210、400 kHz | `is_dri=0`，Non-wakeup | `qmc6308_0.json`、`sm8750_qmc6308_0.json` |
| 前置 GLS6151 | `ambient_light`、`ambient_light_cal_strm`、`ambient_light_raw`、`cct`、`proximity`、`proximity_cal_strm` | `sns_glsx` | I2C bus 13、地址 0x31、IRQ 163，两路电源 rail | ALS `is_dri=1`；proximity 为 Wakeup | `sm8750_gls6151.json`、`persist/sensors/fullSensorList.txt` |
| 后置 STK6A2x | `ambient_light_back`、`ambient_light_back_strm`、`flicker` | `sns_stk6a2x_back` | I2C bus 11、地址 0x47、IRQ 35 | `is_dri=0`，Non-wakeup | `sm8750_stk6a2x_back.json` |
| GT978x OIS 陀螺仪 | OEM 条目 | `gt978x` | 见原厂配置 | Non-wakeup | `persist/sensors/fullSensorList.txt` |
| SX937x SAR | SAR 配置组 | `sx937x` | 见原厂配置 | — | registry 文件清单 |

原厂 `fullSensorList.txt` 只给出 Android 唤醒属性：前置接近是 Wakeup，其余主要条目都是 Non-wakeup。配置里没有名为 always-on 的直接键，严格 always-on 语义仍缺高通枚举定义与运行时电源状态。

注意 `vendor-etc-sensors/hals.conf:1-5` 还加载 `vl53l8.hal@2.0.so` 与 `sensors.ultrasoundproximity.so`，因此 generic proximity 不能直接归因于 GLS6151；wakeup proximity 的真实来源需要运行时 SUID 属性确认。

## 3. 订阅与事件参数

12 月 5 日，HackiOS 从正式 Data 清单取得陀螺仪标识和角速度样本。早期核对记录中的缺口按当时版本理解。[陀螺仪实测](2026-12-01-rca-p14-sensors-last-mile.md#14-陀螺仪订阅与静置读数)

| 数据类型 | 高通侧可见参数 | 内核当前发送 | 校准／配置来源 |
|---|---|---|---|
| `accel` | sample rate、report rate、max batch、FIFO/flush 都进入驱动决策；平台 ODR 20–500 | msg 513，只编码 field 1 `sample_rate=5.0 Hz` | 工厂组 `lsm6dsv_0_platform.accel.fac_cal`；`sns_accel_cal_config`、`sns_accel_cal_persist_s%u` |
| `gyro` | 与 accel 共用平台和决策路径；`sns_gyro_cal_config` 有校准周期、样本数、阈值；动态校准有温度多项式 | 12 月 5 日起，可用 `sensors_gyro_diag=1` 查询 gyro 并请求 5 Hz 数据 | 工厂组 `lsm6dsv_0_platform.gyro.fac_cal`；`sns_gyro_cal_config`、`sns_gyro_cal_dynamic_config.poly_para` |
| `ambient_light` | GLS 驱动有 dark/channel factory/lux/cct coefficient、寄存器 patch；STK 后置另有 channel factory 与 flicker 配置 | msg 514，内层 payload 为空 | `glsx_platform.als.dark_cal`、`ch_fac_cal`、`lux_coef`、`cct_coef`；后置 `stk6a2x_back_0_platform.als.ch_fac_cal` |
| `proximity` | GLS 有 factory calibration、default config、温度补偿系数、register patch | msg 514，内层 payload 为空 | `glsx_platform.prox.fac_cal`、`def_config`、`temp_cali_coef`、`sensor_reg_patch.patches` |

高通事件格式在内核已有最小解码：`SNS_STD_SENSOR_EVENT`（1025）按 field 1 取 float32 数组、field 2 取状态；`SNS_PROXIMITY_EVENT`（769）按 field 1 取事件类型、field 2 取 raw ADC。`SNS_STD_SENSOR_PHYSICAL_CONFIG_EVENT`（768）目前只读 sample rate 并打印，其余字段全部跳过。QMI 客户端把 processor 写为 APSS、delivery 写为 wakeup 枚举值 0；接收端同时接受 report indication 0x21 与 jumbo indication 0x22。

## 4. 内核当前实现程度

1. SUID 查找：依次查找 `ambient_light`、`proximity`、`registry`、`accel`，`register_updates=true`，见 `annibale_sensors_ssc.inc:350-364`、`:773-778`。
2. 光感订阅：msg 514，事件把第一个 float 当 lux、第二个 float 当 raw，见 `:779-782`、`:532-548`。
3. 接近订阅：msg 514，事件类型 1 映射为 near，其他映射为 far，距离合成 0/50 mm，见 `:783-786`、`:551-589`。
4. 加速度计订阅：msg 513 只写 5 Hz sample rate；样本换算成 milli-m/s² 后只保存在 `ssc_accel_milli[3]` 静态变量，没有进入公开样本结构，见 `:787-792`、`:478-496`。
5. 11 月 30 日核对时，SUID 状态只有 als/prox/accel（`:60`），查找列表与事件分发都没有 gyro（`:773-778`、`:630-644`）；`input26_service.c` 也没有 gyroscope HID 服务。
6. 用户态桥接：`input26-service` 每 250 ms 读 `/dev/annibale-sensors`，只有样本 source flags 含真实硬件位时才注册 ALS HID service；proximity HID service 启动时直接注册。

## 5. registry 加载与 persist 写回

registry 输入配置为 `version=1`、`input=json.lst`、输出 `/mnt/vendor/persist/sensors/registry/registry`。`json.lst` 共 85 行，物理驱动配置按 LSM6DSV、QMC630x/MMC56x3x、STK、GLS、SX937x、GT978x、PD9702 顺序进入。persist 后的文件命名是 `<json>.<group>.<item>`，单文件内容是 JSON 文本。

写回方向有三类字符串证据：`glsx_write_calibration_to_registry`、`glsx_write_misc_info_to_registry`（`adsp.b25` 偏移 `0x23370c`／`0x233a59`）；`sns_accel_cal_config` 与 `sns_accel_cal_persist_s%u`（`0x206d64`／`0x206d79`）；SAR 的 `sx937x_write_calibration_to_registry`（`0x2a7374` 周边）。

persist 写回使用高通文件服务的安全写模型：先写 `fstempfile` 临时文件，再用 apps_std 扩展方法 33 重命名到目标 registry 文件。上游 fastrpc 生成代码把 method 31 的扩展 id 33 分派到 `apps_std_frename(oldname,newname)`。真机日志显示该调用以 `method 31 (ext 33) in=3 out=0` 形状反复到达并返回 `ENOSYS`。

内核 apps_std 当前只支持 ext 31（stat）与 ext 36（fopen_with_env_fd），ext 33 全部返回 `ENOSYS`，所以 persist 写回在重命名步骤失败。普通方法里有 `APPS_STD_OP_FREMOVE=24`（unlink），语义上不能完成临时文件到目标文件的重命名。写语义方面：fopen 写模式先创建或截断，fwrite 只进内存缓冲，fflush/fsync/fclose 才把缓冲以 append 方式写入数据卷；`/mnt/vendor/persist/` 可写，`/vendor/` 与 `/odm/` 只读，`..` 被拒绝。

## 6. 真机日志中已确认的运行状态

1. s2s 轮（`kernel-12377-s2s-s2s/run/s012.log`，串口行不带时间戳）：先出现 `sensors-ssc: SNS_CLIENT online at node 5 port 18`；内核随后对 `ambient_light`、`proximity`、`registry`、`accel` 依次发出 SUID lookup，均为 `err=0`；首轮四个 `SUID event "<名称>" count=0` 按同样顺序到达。
2. 同一轮 registry 的可写性探测以写模式打开 `/mnt/vendor/persist/sensors/registry/registry/DIR`（`apps_std open #3 ... w size=0`），随后以读模式打开 `sns_reg_version` 与 `parsed_file_list.csv`（`#4`、`#5`）。
3. s2s 轮加速度计出过样本，订阅方式与样本读数见[批 29 记录](../progress/2026-11-29-batch29-results.md)的 s2s 结论；当时的串口快照里未检索到 `subscribed ambient_light`、`subscribed proximity` 或 lux 日志。该快照已按 AGENTS.md 第 7 节清理，覆盖范围没有留存，这条阴性结果只作缺口线索。
4. `input26` 有 `dispatched proximity near=0` 日志，但没有对应 SSC proximity 事件日志；该值可能来自默认远态或 fallback，不能当作 ADSP 接近数据已经到达的证明。

## 7. 推测

1. 默认 `ambient_light` SUID 更可能指向前置 GLS6151，后置 STK 通过 `ambient_light_back` 区分；SUID 实际归属需要运行时属性确认。
2. Android 的 wakeup proximity 有可能来自前置 GLS6151，依据是 GLS 配置包含完整 prox 组；但 hals.conf 还加载 vl53l8 与 ultrasound proximity HAL，归属不能定论。
3. 空 payload 的 msg 514 可能依赖 protobuf 默认零值，语法上可解码，但不等于高通驱动会按期望的采样率、报告率或无批处理运行。
4. accel 样本计数增长但缺少订阅日志，可能是串口快照拼接或环形日志覆盖，也可能是 SSC 流在 ADSP 重启后状态残留。

## 8. 缺口清单

### 接光感

1. 运行态确认：需要完整日志确认非零 SUID event、订阅响应、`ambient_light lux` 是否到达。
2. SUID 归属：需要解析 SUID 属性的 vendor/name/hw instance，确认默认 `ambient_light` 是前置 GLS。
3. 采样参数：需要反编译 `sns_std_on_change_config` 字段定义，确认空 payload 的语义。
4. 校准语义：需要确认返回的是最终 lux 还是应订阅 `ambient_light_cal_strm` 后在 AP 侧换算。
5. 后置分离：`ambient_light_back_strm` 与 flicker 对相机防频闪有独立用途，SSC 客户端没有订阅。

### 接接近

1. 运行态确认：同光感。
2. 唤醒策略：Android 把 proximity 标为 wakeup，但内核常订阅，不看 input26 的 DetectionMode，没有反向控制 ADSP 订阅。
3. 事件语义：需要高通 `sns_proximity.proto` 枚举定义，避免把 unknown/error 状态误判为 far。
4. 校准来源：需要确认订阅的是已校准的 `proximity` 还是应观察 `proximity_cal_strm`。
5. SUID 归属：需要运行时属性确认唯一 wakeup proximity 的来源（候选含 GLS6151、vl53l8、ultrasound proximity）。

### 接陀螺仪

1. 内核 SSC：增加 `gyro` SUID 状态、lookup、订阅、msg 513 配置、事件解码和重启清理。
2. 订阅参数：选择 gyro 的 sample rate/report rate/max batch/flush period；校准算法的 sample rate 配置不能等同于姿态用途流率。
3. 单位和坐标：LSM6DSV orient 组定义坐标变换；需要确认 SSC 输出是否已在 ADSP 内完成 orient/calibration。
4. 校准：确认订阅 `gyro` 是否已含 bias/温度补偿，还是需要 `gyro_cal`。
5. 用户态：input26 没有 gyroscope HID service；内核公开样本结构也没有 gyro 字段（`bsd/sys/annibale_sensors.h:39-60`）。
6. accel 贯通：accel 样本也只保存在静态变量，接 gyro 时应一起设计 IMU 样本队列、时间戳和批量事件。

### registry 写回与 apps_std

1. `frename`：内核需要实现 method 31/ext 33，语义是原子 rename，套用与 fopen 相同的路径映射与只读树拒绝。
2. 写回完成性：ext 33 失败导致 `fstempfile` 可创建但不能提升为目标文件，影响 glsx misc/calibration、accel_cal persist、SAR calibration 持久化。
3. ext 33 参数日志：应临时记录 oldname/newname 的脱敏 basename，确认目标文件命名。
4. `fopen_with_env_fd`（ext 36）对已存在文件仍返回 `ENOSYS`，缺少 FASTRPC_MAP_FD 映射。
5. gyro/mag 校准 persist 组名没有与 accel 同等的直接字符串证据。

### always-on 与批处理

1. default sensor 的 attr id 16/19 没有本地枚举名，需要高通 SEE headers 或反编译。
2. wakeup/non-wakeup 是 Android 报告模式，不能单独证明硬件在 AP 休眠时持续采样。
3. 内核不编码 `max_batch`、`flush_period`，也不发送显式 flush；支持低功耗或高率 gyro 需要批量事件计数、flush 请求响应、时间戳换算和 jumbo indication 边界测试。
4. 原厂运行时实际请求的 rate 与 batch 需要 `sensors.qsh` 反编译或 QMI 抓包。

## 9. 统计与产物

- 已确认 48 项、推测 6 项、缺口 27 项；notes 在 `out/ida/ro-2026-11-30/b2-7/notes.md`；主会话复核记录在 `out/ida/ro-2026-11-30/b2-7/review-main.md`。
- 本题主要用配置、固件字符串、源码与日志对照，未使用 IDA。
