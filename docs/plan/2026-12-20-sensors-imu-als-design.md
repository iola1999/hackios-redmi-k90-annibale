# P14 传感器实现规格：IMU 与环境光／接近（2026-12-20）

跟进：`P14`（[外设待办](../backlog/platform.md)）。适用版本：XNU 12377（`k90-port`）+ 原版 iOS 26.6.2（`23G90`，iPhone18,3／V57AP，arm64e）。文档性质：只读静态分析与实现规格，未改动内核或用户态代码。范围：加速度计、陀螺仪、磁力计、设备方向、计步、抬起手势、前置环境光、后置环境光、接近传感器。

## 1. 结论与执行边界

- ✅ 运动数据链路已通到内核：`accel` 与 `gyro` 在诊断开关下各读到 12/12 个不同序号，SSC 发送失败恢复已过 246 项宿主检查。❌ 公开数据面、磁力计、计步、抬起手势、方向服务与三个运动 HID 服务均未实现。
- ✅ 前置环境光与接近的服务注册、`Placement=1`、HID 照度字段已按 23G90 修正，`backboardd` 已接受顶部接近服务。🔍 自动亮度闭环、真实遮挡与通话息屏、后置光感未验收。
- ❌ `apps_std` 缺 `frename`（ext 33），SSC 校准与 registry 无法落盘。
- 本规格给出可直接照改的文件、结构体、ioctl、SSC 报文字段、事件字段、构建与测试清单。阶段 0 已确认 23G90 的方向消费方与指南针消费方（§5.5、§11）；`CLStepCountEntry` 布局仍需在 IDA 中定位后再上机。

## 2. 现有基线（代码事实）

| 项 | 位置 | 现状 |
|---|---|---|
| SSC 传感器表 | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors_ssc.inc:70` | 只有 `ambient_light`、`proximity`、`registry`、`accel`、`gyro` 五项 |
| 运动速率 | `annibale_sensors_ssc.inc:45` | 固定 `0x40a00000`（5 Hz） |
| 陀螺仪门控 | `annibale_sensors_ssc.inc:824` | 只有 `sensors_gyro_diag=1` 才查询与订阅 |
| 运动快照 ioctl | `annibale_sensors.c:608` 起 | `suser()` 加 `accel_diag_enabled`／`gyro_diag_enabled` 双重门控，只取最新一条 |
| 公开样本 | `xnu/files/bsd/sys/annibale_sensors.h:39` | 只有环境光与接近字段 |
| 前置光感占位 | `annibale_sensors.c:149` | `als_lux=150`、`back_als_lux=120`、`clear_raw=600`，`SRC_DEFAULT` 不发布 |
| 后置光感 I2C | `annibale_sensors.c:364` | `sensors_hw_i2c=1` 时读 STK6A2x，比例 678/1000，真机未验证 |
| `apps_std` 扩展 | `annibale_adsp_apps_std.inc:58` | 只服务 ext 31（stat）与 ext 36（fopen env fd），其余 `ENOSYS` |
| `input26` 服务 | `input26_service.c:665`、`:788` | ALS 与接近；触摸、按键；无运动与方向服务 |
| `input26` 轮询 | `input26_service.c:715` | 250 ms |
| 接近模式 | `input26_service.c:262` | 读 `DetectionMode`，只用于强制重发，不回写内核 |
| 运行身份 | `userland/com.annibale.input26.plist` | `UserName=root`，可使用 root ioctl |

## 3. 目标数据流

```text
ADSP SSC (QMI 400)
  lookup 512 / stream 513 / on-change 514 / disable 10
  sample 1025 / proximity 769 / config 768
        |
        v
annibale_sensors_ssc.inc  (transport, envelope, routing)
  +-- annibale_sensors_motion.inc  (accel/gyro/mag/steps/pickup + ring)
  +-- annibale_sensors_env.inc     (ALS/prox/back ALS)
        |
        v
/dev/annibale-sensors
  GET_MOTION_RING_V1 / SET_MOTION_CONFIG / GET_ENVIRONMENT_V2 / GET_STEPS_V1
        |
        v
input26-service (root)
  input26_hid.c    服务创建与属性回调
  input26_motion.c 加速度/陀螺仪/指南针/方向/ReportInterval
  input26_env.c    光感/后置光感/接近/DetectionMode
        |
        v
backboardd / locationd / CoreMotion / CoreBrightness
```

## 4. 内核设计

### 4.1 公开 ABI（改 `xnu/files/bsd/sys/annibale_sensors.h`）

在现有 `ANNIBALE_SENSORS_GET_ENVIRONMENT_V1` 之后追加，现有结构体不改布局。

```c
#define ANNIBALE_SENSOR_ACCEL          0u
#define ANNIBALE_SENSOR_GYRO           1u
#define ANNIBALE_SENSOR_MAG            2u
#define ANNIBALE_SENSOR_ALS            3u
#define ANNIBALE_SENSOR_PROX           4u
#define ANNIBALE_SENSOR_PEDOMETER      5u
#define ANNIBALE_SENSOR_PICKUP         6u
#define ANNIBALE_SENSOR_ALS_BACK       7u
#define ANNIBALE_SENSOR_FLICKER        8u
#define ANNIBALE_SENSOR_COUNT          9u
#define ANNIBALE_MOTION_STREAMS        3u
#define ANNIBALE_MOTION_RING           32u

struct annibale_motion_sample_v3 {
	uint64_t received_at;      /* mach_absolute_time() */
	uint64_t hub_ticks;        /* SSC 时间戳；flags bit0 为 1 时有效 */
	uint32_t sequence;         /* 自驱动加载起单调递增的样本序号 */
	uint32_t flags;            /* ANNIBALE_MOTION_HAS_HUB_TICKS */
	int32_t  xyz_milli[3];     /* accel: mm/s²；gyro: mrad/s；mag: 0.001 µT */
	int32_t  accuracy;         /* SSC accuracy，0..3；缺失填 -1 */
	uint32_t reserved;
};
_Static_assert(sizeof(struct annibale_motion_sample_v3) == 48, "motion sample ABI");

#define ANNIBALE_MOTION_HAS_HUB_TICKS  (1u << 0)

struct annibale_motion_ring_v1 {
	uint32_t version;          /* 1 */
	uint32_t count[ANNIBALE_MOTION_STREAMS];
	struct annibale_motion_sample_v3 sample[ANNIBALE_MOTION_STREAMS][ANNIBALE_MOTION_RING];
};
_Static_assert(sizeof(struct annibale_motion_ring_v1) == 4624, "motion ring ABI");

struct annibale_motion_config_v1 {
	uint32_t version;          /* 1 */
	uint32_t wanted;           /* bit n = ANNIBALE_SENSOR_*，见 §4.3 */
	uint32_t rate_milli_hz[ANNIBALE_MOTION_STREAMS];
	uint32_t reserved[2];      /* 必须为 0，保留 */
};
_Static_assert(sizeof(struct annibale_motion_config_v1) == 28, "motion config ABI");

struct annibale_environment_snapshot_v2 {
	struct annibale_environment_snapshot_v1 front;
	uint32_t back_als_lux;
	uint32_t back_valid;
	uint64_t back_received_at;
};
_Static_assert(sizeof(struct annibale_environment_snapshot_v2) == 64, "environment v2 ABI");

struct annibale_steps_snapshot_v1 {
	uint64_t received_at;      /* 最近一次 pedometer 或 pickup 样本的 Mach 时间 */
	uint64_t hub_ticks;        /* SSC 时间戳；flags bit0 为 1 时有效 */
	uint64_t last_step_at;     /* 最近一步的 Mach 时间；无数据为 0 */
	uint32_t steps;            /* 累计步数 */
	uint32_t cadence;          /* 步／分钟；SSC 未提供时为 0 */
	uint32_t flags;            /* ANNIBALE_STEPS_* */
	uint32_t pickup_count;     /* 累计抬手事件数 */
	uint64_t pickup_at;        /* 最近一次抬手的 Mach 时间 */
};
_Static_assert(sizeof(struct annibale_steps_snapshot_v1) == 48, "steps snapshot ABI");

#define ANNIBALE_STEPS_HAS_HUB_TICKS  (1u << 0)
#define ANNIBALE_STEPS_HAS_STEPS      (1u << 1)
#define ANNIBALE_STEPS_HAS_PICKUP     (1u << 2)

#define ANNIBALE_SENSORS_GET_MOTION_RING_V1  _IOR('S', 7, struct annibale_motion_ring_v1)
#define ANNIBALE_SENSORS_SET_MOTION_CONFIG   _IOW('S', 8, struct annibale_motion_config_v1)
#define ANNIBALE_SENSORS_GET_ENVIRONMENT_V2  _IOR('S', 9, struct annibale_environment_snapshot_v2)
#define ANNIBALE_SENSORS_GET_STEPS_V1        _IOR('S', 10, struct annibale_steps_snapshot_v1)
```

`count[]` 与 `sample[]` 的下标固定为 0 accel、1 gyro、2 mag，与 `rate_milli_hz[]` 一致；`rate_milli_hz[]` 的单位是 mHz，10 Hz 写 `10000`。

ioctl 权限与语义：

| ioctl | 权限 | 语义 | 错误 |
|---|---|---|---|
| `GET_MOTION_RING_V1` | root | 拷贝三个传感器环形缓冲与计数 | SSC 未上线返回 `ENODEV`；`version != 1` 返回 `EINVAL` |
| `SET_MOTION_CONFIG` | root | 设定 wanted、速率与环境光通道 | 速率不在白名单返回 `ERANGE`；`wanted` 超出 `ANNIBALE_SENSOR_COUNT`、`reserved` 非 0 或 `version != 1` 返回 `EINVAL` |
| `GET_ENVIRONMENT_V2` | 任意 | 前置与后置快照 | 无 |
| `GET_STEPS_V1` | root | 累计步数、步频与抬手计数 | SSC 未上线返回 `ENODEV`；无样本时 `flags=0` |

旧 ioctl 保留：`GET_ACCEL_V1/V2`、`GET_GYRO_V1/V2` 继续受诊断启动参数门控，仅作兼容；新链路不再使用。

### 4.2 SSC 协议常量与编码

在 `annibale_sensors_ssc.inc` 常量区补齐：

```c
#define SNS_STD_SENSOR_MSGID_ATTRIBUTES   1u
#define SNS_STD_SENSOR_MSGID_DISABLE      10u
#define SNS_SUID_MSGID_REQ                512u
#define SNS_STD_SENSOR_MSGID_CONFIG       513u
#define SNS_STD_SENSOR_MSGID_ON_CHANGE    514u
#define SNS_SUID_MSGID_EVENT              768u
#define SNS_STD_SENSOR_MSGID_PHYS_CFG     768u
#define SNS_PROXIMITY_MSGID_EVENT         769u
#define SNS_STD_SENSOR_MSGID_EVENT        1025u
```

速率白名单与 float 位型：

| 逻辑速率 | bits | 用途 |
|---:|---|---|
| 0 | 0 | 停流，改为发 `DISABLE 10` |
| 10 Hz | `0x41200000` | 方向与省电默认 |
| 20 Hz | `0x41a00000` | 低功耗客户端 |
| 25 Hz | `0x41c80000` | 兼容档 |
| 50 Hz | `0x42480000` | 上游默认 |
| 100 Hz | `0x42c80000` | CoreMotion 上限 |
| 200 Hz | `0x43480000` | 诊断 |
| 500 Hz | `0x43fa0000` | 诊断上限 |

请求封装沿用 `ssc_encode_client_req` 的现有布局：字段 1 为 SUID（固定 64 位 low／high），字段 2 为 msg id，字段 3 为 suspend `{1 processor=APSS(1), 2 delivery=wakeup(0)}`，字段 4 为 std 请求 `{2 payload}`。新增函数：

```c
static int ssc_send_disable(uint32_t node, uint32_t port, const struct ssc_suid *suid)
{
	return ssc_send_pb(node, port, suid->low, suid->high,
	    SNS_STD_SENSOR_MSGID_DISABLE, NULL, 0);
}

static int ssc_send_rate(uint32_t node, uint32_t port, const struct ssc_suid *suid, uint32_t rate_bits)
{
	uint8_t cfg[8];
	struct pb_writer w = { cfg, sizeof(cfg), 0, false };
	pb_put_fixed32(&w, 1u, rate_bits);
	return ssc_send_pb(node, port, suid->low, suid->high,
	    SNS_STD_SENSOR_MSGID_CONFIG, cfg, w.pos);
}
```

### 4.3 传感器表与状态机

传感器表扩展为九项，顺序固定，ioctl 的位序与之一致：

| 位 | 名称 | on-change | 默认 wanted | 默认速率 |
|---:|---|---|---|---|
| 0 | `accel` | 否 | 是 | 10 Hz |
| 1 | `gyro` | 否 | 否 | 0 |
| 2 | `mag` | 否 | 否 | 0 |
| 3 | `ambient_light` | 是 | 是 | — |
| 4 | `proximity` | 是 | 是 | — |
| 5 | `pedometer` | 是 | 是 | — |
| 6 | `pickup` | 是 | 是 | — |
| 7 | `ambient_light_back` | 是 | 否 | — |
| 8 | `flicker` | 待定 | 否 | — |

位序就是 `annibale_motion_config_v1.wanted` 的位序。`rate_milli_hz[3]` 只覆盖前三个连续传感器（accel、gyro、mag），其余六项忽略速率字段；代码只在 `bit < ANNIBALE_MOTION_STREAMS` 时读 `rate_milli_hz[bit]`。

内核枚举顺序同步调整为 `SSC_ACCEL, SSC_GYRO, SSC_MAG, SSC_ALS, SSC_PROX, SSC_PEDOMETER, SSC_PICKUP, SSC_ALS_BACK, SSC_FLICKER, SSC_REGISTRY, SSC_SENSOR_COUNT`。公共位图只覆盖前九项；`SSC_REGISTRY` 保留在第 10 位，不参与 `wanted`，lookup 广播仍包含它，避免破坏现有 registry 查询。

驱动加载时 `ssc_wanted` 默认置位 accel、ambient_light、proximity、pedometer、pickup，其余五项清零；`input26` 启动后按 §5.3 追加 gyro 位。

新增状态：

```c
static uint32_t ssc_wanted;              /* 与 config.wanted 对应 */
static uint32_t ssc_active;              /* ADSP 上已订阅的位 */
static uint32_t ssc_pending_lookups;
static uint32_t ssc_pending_configs;
static uint32_t ssc_pending_disable;
static uint32_t ssc_rate_bits[SSC_SENSOR_COUNT];
```

`sensors_ssc_tick()` 每 250 ms 执行一次 `ssc_follow_wanted()`：

1. 对前九项循环（跳过 `SSC_REGISTRY`，它的 `suid` 为 NULL），计算 `should = (ssc_wanted & (1u << bit)) && suid.valid`。
2. `should && !active`：连续传感器发 513（rate payload），on-change 传感器发 514（空 payload）；成功后置 `active` 位。
3. `!should && active`：发 `DISABLE 10`，成功后清 `active` 位。
4. `should && active && rate 改变 && 连续传感器`：发新的 513（rate payload），保持 `active`。
5. 发送返回 `EAGAIN`／`ENOMEM`／`ENOTCONN`／`EIO` 时不改状态，下个 tick 重试；返回其他错误时记录一次日志并清待办，避免死循环。
6. `ssc_qrtr_server` 在服务上线时把 `SSC_REGISTRY` 与 `ssc_wanted` 中已置位的传感器重新加入 lookup，`ssc_active` 清零；服务下线时清 SUID、ring、active 与 count，保留 `ssc_wanted` 与 `next_sequence`。

现有 SUID 发现回调只置 `ssc_pending_configs` 位；`ssc_run_request()` 在发送 513／514 前重新检查 `should`，未 `wanted` 的传感器不因 SUID 发现而自动订阅。

所有共享状态由 `sensors_lck` 保护；QRTR 回调内只记录 SUID 与待办位，实际发送在 `sensors_ssc_tick()` 的线程上下文执行，沿用现有避免自锁的约束。

### 4.4 环形缓冲

```c
struct ssc_motion_stream {
	struct ssc_suid suid;
	struct annibale_motion_sample_v3 ring[ANNIBALE_MOTION_RING];
	uint32_t write;
	uint32_t count;
	uint32_t generation;
	uint32_t next_sequence;
};
static struct ssc_motion_stream ssc_motion[ANNIBALE_MOTION_STREAMS];
```

样本写入：`slot = write++ % 32`，填 `received_at`、`hub_ticks`、`flags`、`xyz_milli`、`accuracy`、`sequence = next_sequence++`。`next_sequence` 自驱动加载起单调递增，ADSP 重连与 ring 清空都不清零，用户态只按它去重。读取 `GET_MOTION_RING_V1` 时在锁内按 `count` 与 `write` 重排为时间顺序，`count` 上限 32。

ioctl 先用 `kalloc(4624)` 分配临时缓冲，在锁内把重排结果拷入，释放 `sensors_lck` 后再 `copyout`，最后 `kfree`；分配失败返回 `ENOMEM`。不在持锁期间访问用户地址。

### 4.5 解码器

| 数据 | 消息 | 字段 | 处理 |
|---|---|---|---|
| accel／gyro／mag | 1025 | 字段 1 为 float（wire 5 或 packed 2），字段 2 为 accuracy | 至少 3 个有限值；`accel` 存 mm/s²，`gyro` 存 mrad/s，`mag` 存 0.001 µT |
| `pedometer` | 1025 | 字段 1 至少 1 个 float | 转 uint32 累计步数，存 `ssc_steps`、`ssc_last_step_at` 与时间；不进入 ring，由 `GET_STEPS_V1` 读取 |
| `pickup` | 非 768／128／1022 的任意消息 | 正文忽略 | `ssc_pickup_count++`，记录消息号与时间；由 `GET_STEPS_V1` 读取 |
| `ambient_light` | 1025 | 字段 1 `[lux, raw]` | 写前置 `sensor_state`，`ENV_ALS` 时间 |
| `ambient_light_back` | 1025 | 字段 1 `[lux, raw]` | 写 `back_als_lux` 与 `back_received_at`，`back_valid=1` |
| `proximity` | 769 | 字段 1 near/far，字段 2 raw，字段 3 status | 沿用现有 `ssc_handle_prox_event` |
| `flicker` | 1025 或厂商消息 | 未定 | 只记录前 4 条原始 hex，供阶段 3 分析 |

`pickup` 的消息号不固定，这一点与上游一致；实现时按 SUID 判定，不按消息号白名单。

`hub_ticks` 取事件信封字段 2（fixed64），现有 `ssc_handle_std_sensor_event` 已按此解析；样本 payload 的字段 1 是重复 float，字段 2 是 varint `accuracy`。

### 4.6 内核文件拆分

`annibale_sensors_ssc.inc` 现为 926 行，继续堆叠会超过 1200 行上限。拆为：

| 文件 | 职责 | 预估行数 |
|---|---|---|
| `annibale_sensors_ssc.inc` | QRTR 端口、QMI 封装、SUID、事件路由、tick | 700 |
| `annibale_sensors_motion.inc` | 运动表、ring、速率、accel/gyro/mag/steps/pickup 解码 | 350 |
| `annibale_sensors_env.inc` | ALS／后置 ALS／prox／flicker 解码与快照 | 220 |

`annibale_sensors_ssc.inc` 在 `ssc_handle_std_sensor_event` 之前 `#include` 两个新文件；`annibale_sensors.c` 的 include 顺序不变。

## 5. `input26` 设计

### 5.1 文件拆分与构建

`input26_service.c` 现为 855 行，加入运动服务会超过 1200 行。拆为四个文件，全部加入 `userland/compile_targets.py` 的 `input26-service.sources`：

| 文件 | 职责 |
|---|---|
| `src/services/input26_service.c` | `main`、触摸、按键、启动顺序 |
| `src/services/input26_hid.c` | `input26_say`、`struct input26_service`、`input26_make_service`、属性回调、事件回调分发 |
| `src/services/input26_motion.c` | 加速度、陀螺仪、指南针、方向、`ReportInterval` |
| `src/services/input26_env.c` | 前置光感、后置光感、接近、`DetectionMode` |

新增 `src/services/input26_hid.h` 暴露：

```c
void input26_say(const char *fmt, ...);
struct input26_service *input26_make_service(IOHIDEventSystemClientRef client,
    const char *product, int page, int usage, bool display, bool require_open,
    int event_type);
void input26_motion_set_report_interval(int service_kind, int64_t micros);
void input26_env_set_prox_mode(int mode);
void input26_motion_start(void);
void input26_env_start(void);
```

构建侧只改 `compile_targets.py` 的 sources 列表；`build.sh` 不需要新增安装项，`input26-service` 路径不变。`-Werror` 保持开启。

`input26_service.c` 在 HID 客户端与基础服务创建完成后调用两个 `start` 函数，由它们创建定时器并按当前 `wanted` 发首次 `SET_MOTION_CONFIG`。

### 5.2 服务属性

三个运动服务与可选的设备方向服务都调用统一创建函数，发布的键与值：

| 键 | 值 |
|---|---|
| `PrimaryUsagePage`／`DeviceUsagePage` | 页 |
| `PrimaryUsage`／`DeviceUsage` | usage |
| `DeviceUsagePairs` | `[{DeviceUsagePage, DeviceUsage}]` |
| `Built-In` | `kCFBooleanTrue` |
| `Transport` | `"SPI"` |
| `Manufacturer` | `"annibale"` |
| `Product` | 服务名 |
| `VendorID`／`ProductID` | `0` |
| `LocationID` | `com.apple.CoreMotion` 的 `IMULocationID`（uint32，存在时发布同值） |

| 服务 | 页／usage | 事件类型 |
|---|---|---|
| 加速度计 | `0xFF00/0x03` | 13 |
| 陀螺仪 | `0xFF00/0x09` | 20 |
| 指南针 | `0xFF00/0x0A` | 21 |
| 设备方向 | `0x20/0x8A` | 10 |

设备方向服务默认不创建，表中属性只用于 §5.5 的兼容开关。

加速度与陀螺仪的匹配条件是 `IOHIDServiceClientConformsTo(service, 0xFF00, 3／9)` 为真且 `Built-In` 为真；用 `CFPreferencesCopyAppValue(CFSTR("IMULocationID"), CFSTR("com.apple.CoreMotion"))` 读取到 uint32 时，`LocationID` 还必须等于该值，否则 `locationd` 不打开服务。

这些属性已满足[匹配规则](../analysis/2026-11-30-ro-hid-matching-rules.md)与 [CoreMotion 匹配字典](../analysis/2026-11-30-ro-sensor-hid-followup.md#3-coremotion-加速度计与陀螺仪匹配)的要求。

### 5.3 `ReportInterval` 状态机

`input26_hid.c` 的 `service_set_property` 对三个运动服务的 `ReportInterval`（`CFNumber`，微秒）做处理：

1. 读出 `int64_t`；缺失、负值或 `>= 0xFFFFFFFF` 视为“未配置”，accel 按 10 Hz、gyro 与 mag 按 0 Hz 处理。
2. 0 表示停止该服务的事件派发。
3. 正数换算 `hz = ceil(1000000 / micros)`，向上取白名单档位 `{10,20,25,50,100}`，上限 100 Hz。
4. 加速度与陀螺仪取两者客户端的最大 `hz`；指南针单独取自身 `hz`，不抬高前两者的速率。
5. 任何变化延迟 250 ms 合并，之后调用一次 `SET_MOTION_CONFIG`，把 `hz * 1000` 写入对应的 `rate_milli_hz[]`。
6. 无任何运动客户端时，accel 保持 10 Hz 供方向服务；gyro 在 `onGyroData` 路径确认前也保持 10 Hz，mag 置 0。

`copyProperty` 返回最近一次设置的 `ReportInterval`；未设置时返回 `100000`（10 Hz），与内核默认流一致。

### 5.4 事件构造

事件创建函数在 23G90 已确认签名：

```c
extern IOHIDEventRef IOHIDEventCreateAccelerometerEvent(CFAllocatorRef, uint64_t, double, double, double, uint32_t);
extern IOHIDEventRef IOHIDEventCreateGyroEvent(CFAllocatorRef, uint64_t, double, double, double, uint32_t);
extern IOHIDEventRef IOHIDEventCreateCompassEvent(CFAllocatorRef, uint64_t, double, double, double, uint32_t);
extern IOHIDEventRef IOHIDEventCreateDeviceOrientationEventWithUsage(CFAllocatorRef, uint64_t, uint32_t, uint32_t);
extern IOHIDEventRef IOHIDEventCreateVendorDefinedEvent(CFAllocatorRef, uint64_t, uint32_t, uint32_t, uint32_t, const void *, size_t, uint32_t);
```

指南针用 `IOHIDEventCreateCompassEvent`（IOKit `0x197f46448`，事件 type 21），参数为 x／y／z 与 options；`IOHIDEventCreateCompassEventWithType` 额外接受三个整数字段，暂不使用。按 IOHIDFamily 的字段基址编码，指南针字段为 `0x150000/1/2`，与加速度的 `0xD0000/1/2`、陀螺仪的 `0x140000/1/2` 同构。CoreMotion 的 `CLCompass` 回调在 `0x19c8625c4` 检查事件 type 21，按 `0x150000`／`0x150001`／`0x150002` 读取三轴，再取事件时间戳；创建函数的写入顺序与之一致。

换算在用户态用浮点完成：

```c
double gx = -(double)sample.xyz_milli[0] / 1000.0 / 9.80665;
double gy = -(double)sample.xyz_milli[1] / 1000.0 / 9.80665;
double gz = -(double)sample.xyz_milli[2] / 1000.0 / 9.80665;
double rx = (double)sample.xyz_milli[0] / 1000.0;   /* rad/s */
double ry = (double)sample.xyz_milli[1] / 1000.0;
double rz = (double)sample.xyz_milli[2] / 1000.0;
double mx = (double)sample.xyz_milli[0] / 1000.0;   /* µT */
```

加速度按三轴取反，依据是 SSC 与 Android 报告包含重力的比力（平放朝上 Z 约为 `+9.8`），CoreMotion 在同样姿态给出重力向量（Z 约为 `-1`）。陀螺仪与磁力计按右手坐标直接换算，六面与已知转角实测后再确认。

每个事件在派发前调用 `IOHIDEventSetIntegerValue(ev, 0x4, 1)` 设置 Built-In；加速度事件另写 `IOHIDEventSetIntegerValue(ev, 0xd0003, 0)`，避免被 `locationd` 当作 shake 丢弃。`0xd0000/1/2` 由 `IOHIDEventCreateAccelerometerEvent` 写入，单位为 16.16 定点。

### 5.5 方向服务

23G90 的 `locationd` 在立即数扫描中没有找到 `0x20/0x8A` 设备方向服务的匹配点。`CLOrientationNotifier` 的字符串引用显示它调用 `onAccelerometerData` 与 `onGyroData`。`0x10040cf68` 是关闭路径：它只对 `+0x160`、`+0x178`、`+0x180` 做空值保护，然后释放后两者并清空 `+0x160+8`。

打开路径在 `0x10040cfd0`：用 `IOHIDServiceClientGetRegistryID` 取 `+0x160` 服务的 registry ID，经 `IORegistryEntryIDMatching`／`IOServiceGetMatchingService` 找到 IOService，再用 `IORegistryEntryGetParentEntry` 走到 AOP 父服务；失败日志为 `IoHidDevice is not ready!` 与 `AOP service doesn't exist`。因此 `+0x160` 是方向用的 HID 服务客户端（具体对应加速度还是陀螺仪由 `onAccelerometerData`／`onGyroData` 注册处确认），`+0x178`／`+0x180` 是关闭时释放的辅助对象，三个指针的空值检查不构成启动门槛。陀螺仪回调存在，但陀螺仪服务是否常驻仍由 `onGyroData` 路径单独确认。

K90 的主路径是发布 `0xFF00/3` 加速度服务，由 `locationd` 自行计算方向。下面的方向服务只作为可选兼容，默认不创建，用编译开关启用。

方向算法沿用上游 `orientation_core.h` 的整数阈值，K90 在用户态用浮点输入、整数判定：

| 常量 | 值 | 含义 |
|---|---:|---|
| `ORIENT_LP_SHIFT` | 3 | 低通系数，约 0.2 s 稳定 |
| `ORIENT_FLAT_PULL` | 574 | 平放判定阈值，约 35° |
| `ORIENT_FLAT_HOLD` | 60 | 回差 |
| `ORIENT_G_MIN`／`G_MAX` | 500／1500 | 有效重力模长范围（milli-g） |
| `ORIENT_MARGIN` | 180 | 两轴主导判定余量 |

判定顺序：先用模长 `[500, 1500]` milli-g 过滤非重力样本；未初始化时用首份样本播种；之后 `g += (sample - g) >> 3`。`hx=abs(gx)`、`hy=abs(gy)`；`hx < 574` 且 `hy < 574` 为平放，`gz < 0` 取 faceUp，`gz > 0` 取 faceDown；已处于平放时，只有 `hx` 或 `hy` 超过 `574 + 60` 才退出平放。`hx > hy + 180` 为 landscape，`hy > hx + 180` 为 portrait，其余保持当前方向。

方向值用 `UIDeviceOrientation` 枚举：1 portrait、2 portraitUpsideDown、3 landscapeLeft、4 landscapeRight、5 faceUp、6 faceDown。usage 为 `0x64 + orientation`。

事件构造：

```c
uint64_t when = sample.received_at;
IOHIDEventRef ev = IOHIDEventCreateDeviceOrientationEventWithUsage(NULL, when, 0x64 + orient, 0);
IOHIDEventRef child = IOHIDEventCreateVendorDefinedEvent(NULL, when, 0xff15, 2, 0, &when, sizeof(when), 0);
if (ev && child) IOHIDEventAppendEvent(ev, child, 0);
```

方向只在变化时派发；`orient` 为 0 时不派发。兼容方向服务默认不创建；启用后在首个有效重力样本之后创建，避免开机阶段发出未知方向。

### 5.6 环境光与后置光感

前置光感保持现有事件字段：`0xC000B` 写 lux，`0xC0001`／`0xC0002` 写原始通道，`0xC0005` 写 0。自动亮度闭环验收用 `CoreBrightness` 日志与屏幕亮度读数，不在内核内做曲线映射。

后置光感走 SSC 的 `ambient_light_back`。`input26_env.c` 读取 `GET_ENVIRONMENT_V2`，`back_valid` 为真且 `wanted` 含 `ANNIBALE_SENSOR_ALS_BACK` 位时，注册第二个 `0xFF00/4` 服务并设置 `Placement=2`。两个服务共用事件构造，服务名区分 front／rear。该服务默认关闭，避免与内置显示模块的 ALS 选择冲突；测试时在启动参数加 `sensors_back_als=1`，`input26_env.c` 用 `sysctlbyname("kern.bootargs")` 读到后置位 `ALS_BACK`。

### 5.7 接近与 `DetectionMode`

`service_set_property` 收到接近服务的 `DetectionMode`（`CFNumber`）时调用 `input26_env_set_prox_mode()`：

1. 模式 0：启动 5 s 延时，到期后把 `wanted` 的 `ANNIBALE_SENSOR_PROX` 位清零并调用 `SET_MOTION_CONFIG`。
2. 模式非 0：取消延时，立即置位并调用 `SET_MOTION_CONFIG`。
3. 重新订阅后丢弃旧状态，等新样本到达再派发。

派发逻辑保持现有语义：状态变化时发 type 14，near 写 mask `0x41`，far 写 0；首份样本按实际读数派发。

### 5.8 线程与定时器

`input26` 的 HID 回调队列保持 `QOS_CLASS_USER_INTERACTIVE`，不得在其中做休眠等待。新增两条串行队列：

| 队列 | 周期 | 工作 |
|---|---|---|
| `annibale.input.motion` | 5–50 ms 自适应 | 读取 `GET_MOTION_RING_V1`，按 `sequence` 去重，按各服务 `ReportInterval` 派发事件，更新方向 |
| `annibale.input.sensors` | 250 ms | 读取 `GET_ENVIRONMENT_V2`，处理 ALS、后置光感与接近 |

运动定时器只在有任何运动服务或方向服务存在时运行，周期为 `clamp(500 / max_hz, 5, 50)` ms，`max_hz` 取当前最高客户端速率；默认 10 Hz 对应 50 ms，100 Hz 对应 5 ms。`max_hz=0` 或全部服务关闭时停表。`ReportInterval` 为 0 的服务跳过派发，但仍保留服务注册。兼容方向服务启用时在首个有效重力样本后创建，创建失败只记录日志，不影响加速度服务。

## 6. 计步与抬手

计步数据源为 SSC `pedometer`（已确认存在于 `fw-adsp/adsp.b25` 与 `adsp.b34`）。iOS 没有 HID 计步服务，23G90 的 `CMPedometer` 由 `locationd` 的 `CLMotionCoprocessor` 分发。阶段 0 必须完成两项只读反汇编：

1. 在 `locationd` 中定位 `CLMotionCoprocessor::notifyClientsWithBufferedData` 与 `CLStepCountEntry` 的构造路径，记录结构大小、字段偏移、`std::shared_ptr` 控制块虚表地址与回调地址。
2. 在 `CoreMotion` 中确认 `CMPedometer` 的订阅入口与 `locationd` 的 XPC 字段，确保注入的记录能被消费。

阶段 0 对 `mov w0,#0xc8` 后接 `bl` 的 26 个调用点做了初筛：25 个直接落在 `operator new`，唯一例外 `0x1005516bc → 0x100342f14` 是 protobuf／字段解码例程。这些调用点均未定位到 `CLStepCountEntry` 构造函数。CoreMotion 的描述格式串（文件偏移 `0x3e1322`）给出字段顺序：recordId、startDate、endDate、stepCount、distance、activeTime、elevationAsc、elevationDesc、stepCountGPS、distanceGPS、boutType。下一步用宿主桩按该顺序填值并调用 `description` 对照格式串，确认偏移后再注入。

按该顺序得到的候选布局（0x50 字节，未确认，仅用于宿主桩验证）：

```c
struct cl_step_count_entry_candidate {
	uint64_t record_id;        /* 0x00 */
	void    *start_date;       /* 0x08 CFDateRef */
	void    *end_date;         /* 0x10 CFDateRef */
	uint32_t step_count;       /* 0x18 */
	uint32_t pad0;             /* 0x1c */
	double   distance;         /* 0x20 */
	double   active_time;      /* 0x28 */
	uint32_t elevation_asc;    /* 0x30 */
	uint32_t elevation_desc;   /* 0x34 */
	uint32_t step_count_gps;   /* 0x38 */
	uint32_t pad1;             /* 0x3c */
	double   distance_gps;     /* 0x40 */
	int64_t  bout_type;        /* 0x48 */
};
```

宿主桩按该结构填一组可辨认值，调用 `CLStepCountEntry` 的 `description`，与 `0x3e1322` 的格式串逐字段比对；字段顺序或宽度不符时先修正候选布局，再做注入。

内核通过 `GET_STEPS_V1` 暴露累计步数、步频与抬手计数。`input26_motion.c` 以 1 s 周期读取，只有 `steps` 增长时才构造注入记录；注入函数依赖 §11 的 `CLStepCountEntry` 布局结论，阶段 4 之前不实现。

设计数据与来源：累计步数取 `GET_STEPS_V1.steps`；最后一步时间取 `last_step_at`；步频取 `cadence`，为 0 时用相邻两次步数增长的时间差估算；步行开始时间在 `steps` 由 0 变为正、或距上次增长超过 30 s 后的首次增长时记录；步幅在阶段 4 用固定 0.7 m 占位；活动时长按开始时间累加；workout type 固定 `0x1A`。距离与 floors 暂不提供，对应字段填 0。注入只在 `steps` 增长时发生，频率上限 1 Hz。

抬手计数通过 `GET_STEPS_V1` 可读，Raise to Wake 的消费方尚未确认，阶段 5 评估。

## 7. registry 持久化（ext 33）

`annibale_adsp_apps_std.inc` 的扩展分派增加 `APPS_STD_EXT_FRENAME = 33`：

1. 入参为两个 NUL 结尾路径，长度上限 256 字节，超限返回 `EINVAL`。
2. 两端路径都经过现有 `fopen` 的映射函数；拒绝 `..`、绝对路径越界与只读树目标。
3. 目标存在时原子替换；源不存在返回 `ENOENT`；跨目录只允许在 `/mnt/vendor/persist` 内。
4. 实现调用 XNU 的 `vn_rename` 路径（参照 `vfs_syscalls.c` 的 `renameat_internal`），保持源与目标的 vnode 锁顺序一致。
5. 成功后返回 0；失败返回 errno，原文件保持不变。

宿主测试覆盖：同目录改名、目标存在替换、源缺失、跨目录、`..` 拒绝、只读目标、并发两次改名。

## 8. 构建、部署与开关

- 内核只改 `bsd/sys/annibale_sensors.h` 与三个 `.inc` 文件，`conf/files` 不需要新增条目。
- 用户态改 `compile_targets.py` 的 `input26-service` sources，新增三个 `.c` 与一个 `.h`；`build.sh` 的复制路径不变。
- LaunchDaemon 保持 root，entitlements 不变。
- 新链路不依赖诊断启动参数；`sensors_gyro_diag` 与 `sensors_accel_diag` 继续只控制旧诊断 ioctl。
- 启动参数 `sensors_motion=1` 作为总开关，缺省开启；内核启动时解析，置 0 时四个新 ioctl 返回 `ENODEV`，`input26_motion.c` 探测到后不创建运动服务，`input26_env.c` 回退 `GET_ENVIRONMENT_V1`，现有 ALS／接近行为不变。
- 后置光感单独用 `sensors_back_als=1` 开启，缺省关闭；不改启动参数时行为与当前版本一致。

## 9. 测试计划

### 9.1 内核宿主测试（扩展 `tools/tests/test-adsp-ipcrtr-sensors.py`）

| 用例 | 断言 |
|---|---|
| 速率表 | 8 个白名单值的 float 位型正确；非白名单返回 `ERANGE` |
| 订阅 | `wanted` 置位后发出 513／514；on-change 发 514 空 payload |
| 停流 | `wanted` 清零后发出消息 10，`active` 清零 |
| 速率变更 | 10→100 Hz 只发一次 513，`ssc_rate_bits` 更新 |
| 环形缓冲 | 写入 33 条后 `count=32`，最旧一条被覆盖，顺序正确 |
| 时间戳 | 有／无 hub ticks 两种 flags；缺失时 `hub_ticks=0` |
| 解码 | accel、gyro、mag 三轴与 accuracy；steps 计数；pickup 任意消息号 |
| 步数快照 | steps 增长、cadence 缺失填 0、pickup_count 累加、hub ticks flags 正确 |
| 环境光 | 前置与后置独立更新，`back_valid` 只在后置样本后置 1 |
| 重启 | ADSP 下线清 SUID／ring／active，上线按 `wanted` 重建 |
| ABI | 四个结构体 `sizeof` 与 `_Static_assert` 一致 |

### 9.2 用户态宿主测试

新增 `tools/tests/test-input26-motion.py`：

| 用例 | 断言 |
|---|---|
| 换算 | 9807 mm/s² → -1.000 g；1000 mrad/s → 1.000 rad/s；1000 milli-µT → 1.000 µT |
| 速率 | `ReportInterval` 缺失／0／-1／20000／10000 对应 10／0／10／50／100 Hz |
| 合并 | 加速度与陀螺仪取两者最大速率，指南针单独计算；250 ms 内多次变化只发一次配置 |
| 定时器 | 10 Hz 时 50 ms，100 Hz 时 5 ms；全部服务停流后定时器取消 |
| 方向 | 六个姿态判定正确；对角线保持；非重力样本被忽略 |
| 事件 | Built-In 字段为 1；加速度 `0xd0003=0`；方向 usage 为 `0x64+N`；子事件页／usage 正确 |

扩展现有 `test-input26-environment.py` 与 `test-input26-proximity.py`：`DetectionMode=0` 触发 5 s 后停流，非 0 立即恢复；首份新样本前不派发。

### 9.3 真机验收

| 项 | 操作 | 通过标准 |
|---|---|---|
| 六面 | 手机六个面分别朝上静置 5 s，记录三轴 | 主轴与符号符合 §5.4，模长 1.000 ± 0.02 g |
| 陀螺仪 | 绕三轴各转 90°，记录角速度积分 | 符号正确，积分角度误差 ≤ 10% |
| 指南针 | 打开指南针界面，水平旋转一周 | 航向连续变化，误差 ≤ 10° |
| 方向（自动旋转） | 六个姿态翻转 | 界面方向正确，切换延迟 0.3–0.5 s，无反复翻转 |
| 自动亮度 | 遮住前置光感 2 s 后移开 | 屏幕亮度下降并恢复，`BLControl` 日志有 ALS 读数 |
| 接近 | 手掌遮挡／移开；拨打电话贴耳 | 200 ms 内 near，500 ms 内 far；通话贴耳灭屏、移开亮屏 |
| 计步 | 行走 100 步后查询 `CMPedometer` | 计数误差 ≤ 2 步，重启后累计保持 |
| 功耗 | 锁屏 10 分钟 | 无持续 100 Hz 采样；电流与改动前差异在测量误差内 |
| 恢复 | ADSP 重启、`oem stop` 再启动 | 订阅自动恢复；退回 loader 三项硬校验通过 |

## 10. 分阶段任务与退出条件

| 阶段 | 文件与动作 | 退出条件 |
|---|---|---|
| 0 | 只读反汇编：23G90 方向消费者、`CLStepCountEntry`、指南针事件；确认 `mag`／`pedometer`／`pickup` 名称 | 方向消费者、指南针入口与回调字段已确认（§5.5、§11），ADSP 固件已确认 `mag`／`pedometer`／`pickup`；`CLStepCountEntry` 布局仍未闭环，指南针属性过滤与单位待实测 |
| 1 | `annibale_sensors.h`、`annibale_sensors_ssc.inc`、新增 motion／env `.inc`、ioctl 与 ext 33 | 宿主测试全过，ARM64 链接通过，旧 ALS／接近行为不变 |
| 2 | `input26_hid.c`／`input26_motion.c` 拆分，加速度与 `ReportInterval` | 宿主测试全过；真机自动旋转与 `CMMotionManager` 回调通过 |
| 3 | 陀螺仪与指南针服务、环境光闭环、后置光感、`DetectionMode` 启停 | 陀螺仪、指南针、自动亮度、接近四项真机通过 |
| 4 | 计步注入 | `CMPedometer` 与行走步数一致，重启保持 |
| 5 | 抬手手势评估、方向服务兼容开关、清理与文档收尾 | Raise to Wake 结论明确；方向兼容路径验证或放弃；待办与文档同步 |

## 11. 未决契约

| 项 | 影响 | 处理 |
|---|---|---|
| 23G90 方向消费者 | 立即数扫描未见 `0x20/0x8A` 匹配点，方向由加速度服务驱动 | ✅ 已确认：`CLOrientationNotifier` 使用 `onAccelerometerData`／`onGyroData`；方向服务改为默认关闭的兼容开关 |
| `CLOrientationNotifier` 的 HID 依赖 | `+0x160` 是方向服务客户端，`+0x178`／`+0x180` 为关闭时释放的辅助对象 | ✅ 已确认：`0x10040cf68` 是关闭路径的空值保护；`0x10040cfd0` 用 registry ID 查 AOP 父服务；具体服务由回调注册处确认 |
| 23G90 指南针消费者 | 服务发布后无人使用 | ✅ 已确认：CoreMotion 数据段含 `0xFF00/3`、`/9`、`/0A` 三组 usage 与 `CLCompass`／`CLMagnetometer`；`CLCompass` 回调在 `0x19c8625c4` 检查 type 21 并读 `0x150000/1/2`；剩余属性过滤与单位实测 |
| 23G90 `CLStepCountEntry` 布局 | 计步注入可能破坏 `locationd` | 🔍 描述格式串给出 11 个字段的候选顺序与 0x50 布局；下一步宿主桩按 `description` 校验，确认后再注入 |
| SSC `pedometer` 字段号与类型 | 计步解码可能读错字段 | 🔍 阶段 3 抓取内核 `sensors-ssc` 原始事件 hex 后确认 |
| SSC `ambient_light_back` 字段顺序 | 后置光感可能把 lux 与 raw 读反 | 🔍 阶段 3 同上，确认 `[lux, raw]` 顺序 |
| `flicker` 事件格式 | 防频闪功能无法实现 | 阶段 3 采集原始事件后再定 |
| `pickup` 消费方 | Raise to Wake 无法接入 | 阶段 5 评估 |

## 12. 实施补丁清单

按以下顺序提交或分批落地，每一步都可独立编译与回退：

1. `xnu/files/bsd/sys/annibale_sensors.h`：在 `ANNIBALE_SENSORS_GET_ENVIRONMENT_V1` 之后追加 §4.1 的结构体、`_Static_assert` 与四个 ioctl 宏。
2. `annibale_sensors_ssc.inc`：补齐 §4.2 的消息号与速率表；把 `ssc_send_config` 改为按 `ssc_rate_bits[]` 取值；新增 `ssc_send_disable`。
3. 新建 `annibale_sensors_motion.inc` 与 `annibale_sensors_env.inc`，把现有 accel/gyro/ALS/prox 解码函数移入，保持函数名不变；`annibale_sensors_ssc.inc` 只保留路由。
4. `annibale_sensors_ssc.inc`：把可订阅传感器表扩到九项并保留 `SSC_REGISTRY`，新增 §4.3 的状态变量与 `ssc_follow_wanted()`，在 `sensors_ssc_tick()` 中调用；`ssc_qrtr_server` 的上下线处理同步清 ring 与 active。
5. `annibale_sensors_motion.inc`：加入 `ssc_motion[]` ring、`ssc_handle_motion_sample()`、`ssc_handle_steps()`、`ssc_handle_pickup()`；`ssc_handle_std_sensor_event` 改为按 SUID 分派。
6. `annibale_sensors.c`：在 `sensors_ioctl` 的 `ANNIBALE_SENSORS_GET_ENVIRONMENT_V1` 分支之后加入四个新 case，按 §4.1 做权限与参数校验；初始化默认 `ssc_wanted`。
7. `annibale_adsp_apps_std.inc`：在扩展分派中加入 `APPS_STD_EXT_FRENAME = 33`，实现 §7；补宿主测试。
8. `input26_service.c`：把 `say`、`struct service`、`make_service_ext` 与三个回调移到 `input26_hid.c`，`input26_service.c` 只留 `main`、触摸与按键；同步更新 `compile_targets.py` 的 sources。
9. 新建 `input26_motion.c`：实现 §5.2～5.4 的服务、`ReportInterval`、换算与 5–50 ms 自适应定时器；方向服务按 §5.5 的编译开关在阶段 5 加入；`input26_hid.c` 的 `copyEvent` 按事件类型分派到 motion 或 env。
10. 新建 `input26_env.c`：迁移 ALS 与接近逻辑，加入后置光感、`DetectionMode` 与 250 ms 定时器。
11. 扩展宿主测试：`test-adsp-ipcrtr-sensors.py`、新增 `test-input26-motion.py`、扩展 `test-input26-environment.py` 与 `test-input26-proximity.py`。
12. 真机按 §9.3 分三批验收：加速度与方向、陀螺仪与指南针、环境光与接近；计步单独一批。
