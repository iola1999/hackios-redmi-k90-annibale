# P14 传感器实现规格：IMU 与环境光／接近（2026-12-20）

适用范围为 REDMI K90 annibale、XNU 12377.121.6、iOS 26.6.2 23G90（iPhone18,3、arm64e）。本次只读复核以 [内核](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors.c) `9ff16cf3` 和 [用户态](../../hackios-xnu-userland/userland/src/services/input26_service.c) `9bbdfc0` 为准。下文的新增接口、策略、日志和测试都是实施要求。历史实测见 [P14 RCA](../analysis/2026-12-01-rca-p14-sensors-last-mile.md) 第 12～20 节，任务状态见[外设待办](../backlog/platform.md)。

## 1. 先做什么，如何判定完成

| 用户场景 | 当前能确认的范围 | 实施决策与退出条件 |
|---|---|---|
| 游戏体感、重力方向 | ✅ 诊断接口分别读到 12 个不同序号的加速度和角速度。内核性能浮层已读加速度 | 先交付三轴连续采样、双时钟和独立 HID 服务。用公开 API 分别验收原始加速度、陀螺仪和融合的 `gravity`、`userAcceleration`、`attitude` |
| 自动旋转 | 🔍 原始 accel、gyro 服务已在真机打开并派发首样本；`CMMotionManager` 的加速度和陀螺仪回调已收到 33/32 个有效样本，但 `CMDeviceMotion` 仍为 `samples=0`。23G90 的 `locationd` 未找到直接 `0x20/0x8a` 常量匹配；独立方向虚拟服务会触发 AOP 接口失败 | 先定位 `CMDeviceMotion` 融合服务为何不回调，再验证自动旋转。独立方向服务必须等 IOService provider、驱动接口和同步查询可用后再启用 |
| 指南针 | ✅ 固件和配置有磁力计，两个消费端均有 type 21 回调 | 先查 SUID、轴向和校准，再分别验收磁场、磁航向、融合航向。真北另依赖有效位置 |
| 自动亮度 | ✅ 前置服务、首次 0 lux 和宿主非零字段已验证 | 保留原生曲线。按前置照度、HID、CoreBrightness、背光请求与面板发送值逐层核对 |
| 通话贴耳与口袋 | ✅ 顶部服务及被动模式远态已接受。现有近态仅覆盖部分位 | 优先改近态掩码、模式重发、边沿保留。先验收真实遮挡，再启用反向停流 |
| 计步、抬起唤醒 | ✅ 已定位 23G90 原生 HID 接收路径和长度检查。🔍 K90 数据语义、供电与原生控制通道待确认 | 各自独立实验。计步走 SPU 报告，抬手走手势服务。原生数据缺项时停在采集层，不生成健康记录或唤醒事件 |
| 后置光感、防频闪、校准 | 🔍 配置存在，后置通道、频闪消息和写回结果未实测 | 单独验证后置选择、频闪单位、registry 原子替换。独立回退，不阻塞前置与 IMU |

**首批范围**为前置光感与接近修正、加速度与陀螺仪，以及供磁力计复用的流接口。独立方向服务作为后续受控实验，先保留系统软件解算路径。先保留现有环境光与接近的启动行为。未验收功能只随实验载荷启用，稳定后按项目约定更新日常和发布缺省值。优先读 §4 和 §5 决定接口，再按 §10 的顺序实施。

## 2. 静态复核依据

### 2.1 当前源码与硬件

下文内核文件相对 `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/`，用户态文件相对 `hackios-xnu-userland/userland/src/services/`。苹果源码行号以 `hackios-xnu-kernel/xnu-src/xnu-12377.121.6/bsd/` 为基准。二进制地址均为 23G90 未加 slide 的虚拟地址。

| 对象 | 核查位置 | 对实施的约束 |
|---|---|---|
| SSC | [annibale_sensors_ssc.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors_ssc.inc) 第 45、63～100、475、822～839 行 | 五项包括 lookup 专用的 registry。默认查询并订阅 accel 5 Hz。gyro 在上线和接收 SUID 两处受诊断参数控制。accel 的诊断参数仅控制读取 |
| 旧 ABI | [annibale_sensors.h](../../hackios-xnu-kernel/xnu/files/bsd/sys/annibale_sensors.h)、`annibale_sensors.c:605` | accel 和 gyro 分别复用编号 4、5，V1 为 32 B、V2 为 48 B，靠命令中的尺寸区分。环境 V1 编号 6、48 B。节点权限 0666，运动仍需内核鉴权 |
| 其他消费者 | `annibale_sensors.c:396`、[MiniFramebufferOverlay.inc](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferOverlay.inc) 第 61、93 行 | `annibale_sensors_accel_xyz` 直接取 SSC 坐标，超过 3 秒保留旧方向。关闭 HID 客户端时保留内核 5 Hz 基线 |
| 环境来源 | `annibale_sensors.c:122`、`:139`、`:345`、`:741` | 启动占位含前 150、后 120 lux 和 clear 600。`record_environment_locked` 分别记时间和 SSC 所有权。扫描、探测、硬件 I2C 模式会改变或排除 SSC 初始化 |
| 服务生命周期 | `input26_service.c:106`、`:220`、`:365`、`:589`、`:647`、`:760` | 本地镜像 ABI、属性和事件回调、首份有效 ALS 延迟注册、接近预注册、250 ms 轮询已存在。HID 与传感器分队列是 S31 修复的一部分 |

[硬件清单](../analysis/2026-11-30-ro-k90-sensor-inventory.md)第 2～5 节提供芯片与校准组。定点复核 `out/fw-sensors/android-1129/odm-etc-sensors/config/` 下的 `sm8750_lsm6dsv_0.json`（ODR 20～500、安装 `-x,-y,+z`）、`sm8750_qmc6308_0.json`（`+x,+y,+z`）、`sm8750_gls6151.json`、`sm8750_stk6a2x_back.json` 和 `sns_pedometer.json`。后者只有算法参数，无法据此推导事件格式。

在 `hackios-xnu-userland/fw-adsp/` 下做双侧 NUL 边界检查，以下为文件内首个精确命中的字节偏移。实际可用性按本次开机的 SUID 和样本判定。

| 词项 | `adsp.b25` | `adsp.b34` |
|---|---|---|
| `mag`、`mag_cal` | `0x236fe0`、`0x208250` | `0x6e28a`、`0x6aea2` |
| `pedometer`、`pickup` | `0x207436`、`0x236f98` | 两项均未精确命中 |
| `ambient_light_back` | `0x23231b` | `0x6aebc` |
| `ambient_light_back_strm`、`flicker` | `0x23177b`、`0x231773` | 两项均未精确命中 |

### 2.2 上游可复用范围

- [HakiOS common 的 SSC](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996adea7dabcc63fe323a8170e1e8b9dd3/drivers/board/ssc.c)提供属性 16、单次手势重新订阅、消息 10 和按需订阅。`follow_wanted` 在请求后直接改 active。K90 保留现有发送失败重试，另记录 QMI 回应与首样本。
- [主用户态运动实现](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996adea7dabcc63fe323a8170e1e8b9dd3/userland/userland/src/inject.c)提供 32 槽、单位、方向子事件和接近位。它的服务运行在 backboardd 内。K90 沿用独立 `input26-service`，注册、权限和回调都要以该进程验收。
- [上游计步](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996adea7dabcc63fe323a8170e1e8b9dd3/components/location/inject_locationd_gnss.c)描述 iOS 27 进程内记录。23G90 的步长与手势长度见 §6。上游代码和机型说明只能确认对应实现，缺少同版同设备验收记录的项目均保留待验状态。
- [UniXNU ShengHidInput](https://github.com/UniXNU/ShengHidInput/tree/57ad33add7ec79c129c0c657307e009c2f09ff3a)公开范围是触摸和实体键。本次另核对 [sm8550-common](https://github.com/UniXNU/UniXNU-sm8550-common/tree/507be685956d29a7e0f256f44547b732618c5375) 文件清单，未定位可复用的 SSC 或运动桥。结论限这两个版本。

## 3. 模块职责与数据流

| 层 | 输入与输出 | 唯一写入者 |
|---|---|---|
| ADSP → 内核 | GLINK／QRTR → SNS_CLIENT 400 → 按端点、SUID、msg_id 解码 → 快照或环形缓冲 | RX 在 `sensors_lck` 下提交完整事件。回调只标记待发送动作 |
| 内核 → ADSP | 有效需求与已发请求的差异 → lookup、属性、配置、停流 | `sensors_thread` 中的 `sensors_ssc_tick`。禁止持传感器锁发送或在 QRTR 回调里重入发送 |
| 系统 → input26 | HID 属性 → 类型校验、保存请求 → 异步通知工作队列 | 现有 `annibale.input.hid` 处理属性。`annibale.input.sensors` 串行合并所有通道并写一份完整配置 |
| input26 → 系统 | 内核批次 → 校时、变换、抽样 → HID 事件 → 系统消费者 | 传感器队列派发，HID 回调从加锁的值快照构造 `copyEvent`。按钮、触摸继续走原路径 |

内核提供受权限保护的原始数据。`input26` 内的方向算法只依赖加速度，系统软件解算分支另见 §5.5。磁力计请求单独计速。计步和手势验证前仅使用受限诊断记录，应用继续通过系统 API 申请权限。

## 4. 内核设计

### 4.1 公开 ABI 与兼容性

在 `bsd/sys/annibale_sensors.h` 的 `GET_GYRO_V2` 后、`#ifdef KERNEL` 前追加。使用 arm64 小端自然对齐，不带地址或位域。用户态把现有镜像声明集中到 `input26_sensors.h`，两侧分别断言 `sizeof` 和关键 `offsetof`，宿主测试比较完整命令值。保持所有旧命令、结构、权限和诊断行为。

| 新命令（设计值） | 方向、编号、arm64 命令值 | 内容和调用规则 |
|---|---|---|
| `ANNIBALE_SENSORS_GET_MOTION_RING_V1` | `_IOR('S',7,…)`，`0x52205307` | 4640 B，root，只读非消耗快照。在线但未收到样本时对应 count 为零。SSC 暂时离线返回 `EAGAIN` |
| `ANNIBALE_SENSORS_SET_MOTION_CONFIG` | `_IOW('S',8,…)`，`0x801c5308` | 28 B，root，全量替换。成功表示内核接收需求，设备接受与否由后续读数判断。允许 SSC 上线前提交 |
| `ANNIBALE_SENSORS_GET_ENVIRONMENT_V2` | `_IOR('S',9,…)`，`0x40905309` | 144 B，延续 V1 读取权限，返回前置、后置、接近边沿。离线时仍能读到非 SSC 来源，失效时间为零 |

每条命令由 `sensors_ioctl` 按完整 `cmd` 分派。`sys/ioccom.h:74` 的长度掩码为 `0x1fff`。`kern/sys_generic.c:874`、`:901`、`:1008`、`:1014` 负责准备 `datap`、清零纯输出、调用驱动、成功后复制给用户。驱动直接填充 `data`，不分配第二份大缓冲，不自行 `copyout`。`_IOR` 的版本只输出，版本校验仅对写入生效。

**运动批次**按以下字节偏移定义 `annibale_motion_ring_v1`。通道索引 0、1、2 固定对应 accel、gyro、mag。首部和槽位均须全量初始化。

| 偏移 | 字段 | 约束 |
|---:|---|---|
| 0 | `uint32_t version` | 输出 1 |
| 4 | `uint32_t count[3]` | 各流有效条数 0～32 |
| 16 | `uint64_t generation` | 复用 `ssc_service_generation`，服务被替换、下线或重新上线时改变 |
| 24 | `uint32_t found` | 当前有可选 SUID 的通道位，按 §4.2 |
| 28 | `uint32_t reporting` | 当前配置下已经收到合法数据的位。停流、换源或新速率提交后清相应位 |
| 32 | `struct annibale_motion_snapshot_v2 sample[3][32]` | 直接沿用每条 48 B，按各流从旧到新紧排。尾部空槽清零 |

V2 槽内 `+0` 是 AP Mach ticks，`+8` 是原始 64 位 `ssc_status`，`+16` 是 32 位 sequence，`+20` 是 3 个有符号 32 位千分值，`+32` 是 SSC ticks，`+40` 是 64 位 flags。沿用 `ANNIBALE_MOTION_HAS_SSC_TICKS`，新增 bit 1 表示 status 字段实际出现，bit 2 标识每次开始、恢复或换源后的首样本。缺失 status 保留旧值 0 的约定，两个新增位仅供新批次读取，旧 V2 仍只输出 bit 0。

**全量配置** `annibale_motion_config_v1` 顺序为 `uint32_t version`（0）、`wanted`（4）、`rate_milli_hz[3]`（8）、`reserved[2]`（20）。`version=1`、保留字为零、未知位为零。连续流置位必须给非零速率，未置位速率必须为零。先在局部变量校验全部字段，再持锁一次替换。

- 权限沿用 `suser(kauth_cred_get(), NULL)`，失败返回 `EPERM`。版本、保留位或开关和速率矛盾返回 `EINVAL`，未定义的速率返回 `ERANGE`，已定义但当前实验未开放的位返回 `ENOTSUP`。失败保留旧请求。
- 驱动未启用扩展、旧内核未知命令走 `ENOTTY`。新客户端按命令独立降级，环境使用 V1，运动停止创建。`EAGAIN` 仅清失效数据，保留重连能力。`ENXIO`、`EBADF` 关闭旧 fd、清缓存并重开。`EPERM`、`EINVAL`、`ERANGE` 记录失败并修正打包或配置，不切换成 sysctl 样本。
- 复用现有 `O_RDONLY | O_NONBLOCK` fd，SET 由 root 单独授权，驱动不另要求 `FWRITE`。节点共用 `.d_close=sensors_open`，其他读者退出不得清空全局请求。`input26` 是唯一配置写者。实验工具只读，候选通道由同一进程按实验配置启用。
- 为处理进程异常退出，建议有配置需求时每 2 秒重送同值、6 秒无续期恢复 §4.2 基线。使用单调时钟和 worker 检查，数值为首轮设计参数。相同内容只刷新期限，不增加配置代次。测试暂停进程、恢复、KeepAlive 重启和休眠恢复，若系统休眠导致唤醒通道中断，保留常开接近，暂停手势发布。

**环境 V2** `annibale_environment_snapshot_v2` 的 `+0` 内嵌 48 B V1，`+48` 为 `uint64_t generation`，`+56` 为 `uint64_t back_received_at`，`+64` 为 `uint32_t back_als_lux`，`+68` 为 `uint32_t back_raw`，`+72` 为 `uint32_t valid`，`+76` 为 `uint32_t edge_count`，`+80` 为 4 条各 16 B 的接近边沿。`valid` 位 0、1、2 分别表示前 clear、前 IR、后 raw 实测有效。各通道只按自己的时间判定有效，时间为零时数据和对应有效位都清零。

边沿项为 `uint64_t received_at`、`uint32_t sequence`、`uint32_t near`。首份合法值和每次翻转各入队一次。同态报告可更新快照时间，无需产生边沿。四槽是针对两次轮询间快速遮挡再移开的设计容量，超出时报告丢失并直接恢复到最新有效状态。V1 继续提供当前快照。编号 10 留给 §6 的实验活动读取，首批不开放。

### 4.2 位序、速率与初始状态

公共位图与内核既有 `enum ssc_sensor_id` 分离。在 `ssc_sensors` 每条显式存 `public_bit`、`stream_index`、名称、SUID 指针和订阅类型。内部待办仍按内核枚举编号移位。`SSC_REGISTRY` 的指针为 NULL，只参与 lookup。用静态断言约束两个枚举都能放进 32 位，并测试每项映射。

| bit | lookup 名称 | 订阅 | 启动或租期失效 |
|---:|---|---|---|
| 0 | `accel` | 513 | 5 Hz，保留浮层和诊断。客户端只能提高需求 |
| 1 | `gyro` | 513 | `sensors_gyro_diag=1` 时保底 5 Hz，否则关闭 |
| 2 | `mag` | 513 | 关闭，按磁力计需求开启 |
| 3 | `ambient_light` | 514 | 开启 |
| 4 | `proximity` | 514 | 开启，显式模式 0 生效后可关 |
| 5、6 | `pedometer`、`pickup` | 先读属性 | 仅实验，默认关闭 |
| 7、8 | `ambient_light_back`、`flicker` | 先读属性 | 仅实验，默认关闭。`ambient_light_back_strm` 单独对照，不能与后置 on-change 混用一个 SUID |

启动基线为 `0x19`，陀螺诊断为 `0x1b`。收到有效配置后，按位取用户需求与内核保底的并集，速率取各自最大值。前置 ALS 在日常配置常开。`sensors_scan`、`sensors_probe`、`sensors_hw_i2c` 排除 SSC 时拒绝 SSC 配置并保持原诊断行为。`sensors_accel_diag` 与 `sensors_gyro_diag` 继续控制旧 ioctl 的访问，先检查开关、再检查 root。

| 请求 Hz | 5 | 10 | 20 | 25 | 50 | 100 |
|---|---|---|---|---|---|---|
| mHz | 5000 | 10000 | 20000 | 25000 | 50000 | 100000 |
| binary32 位型 | `40a00000` | `41200000` | `41a00000` | `41c80000` | `42480000` | `42c80000` |

这是首轮请求表。5 Hz 是旧请求值，50 Hz 来自上游，其他档用于验证不同客户端。实际物理配置、送达率、应用回调率分列。仅允许已验证档进入日常选择，0 单独表示停流。不同传感器分别选择，不由 gyro 的 100 Hz 自动抬高 mag 或 accel。

### 4.3 报文与解析

1. 沿用 `sensors_ssc_init` 打开 QRTR 端口并查找服务 400、v1、实例 0。端点取服务回调。`ssc_encode_qmi_req` 发 7 B 小端头，类型 0、txn16、消息 `0x20`、body 长度。TLV 1 含 uint16 protobuf 长度和正文，TLV `0x10` 单字节 0。保留 192 B PB、256 B QMI 实际容量检查。
2. `ssc_encode_client_req` 的字段 1 为两个 fixed64 的 SUID，2 为 fixed32 消息号，3 为 suspend（APSS 1、wakeup 0），4 为标准请求。非空内层正文放进标准请求字段 2。514 与 10 仍编码空的字段 4。APSS wakeup 配置沿用现状，锁屏功耗单独验收。
3. `ssc_send_suid_lookup` 对两半均为 `0xabababababababab` 的 lookup SUID 发 512，字段 1 放不含 NUL 的名称，字段 2 写 1 持续更新。收到空列表保留监听。按完整名称长度比较，拒绝截断前缀与内含 NUL 的名称。
4. 新设备优先发 1 请求属性，内层 `10 00`。按上游 `ask_attributes` 和属性事件 128，重复字段 1 包含 id 1、values 2。流类型属性 id 16 从 values 的字段 1 内取字段 4 fixed64，0 连续、1 on-change、2 single-shot。属性未返回时保持既有四路行为，未知扩展只记录。多 SUID 先以名称、类型和独立刺激区分，现行首项策略仅保留在已验收路径，未能区分的新通道暂不发布。
5. 513 内层为 `0d` 加小端 binary32，50 Hz 为 `0d 00 00 48 42`。514 订阅变化，10 请求停流。`ssc_send_config` 接收锁内取得的速率副本，检查 writer 溢出。不同消息共用同一 txn 分配点。
6. `ssc_qrtr_rx` 对 type 2、`0x20` 解析 TLV 2 的 result/error 和可选 `0x11` 的 sns_err。type 4 的 `0x21/0x22` 只在外层长度、TLV 2 长度和内层 uint16 长度都完整时解包。若大包超出传输容量，记录长度与丢弃，不解析前缀。
7. `ssc_decode_event_msg` 先确认整个消息的字段 1 SUID，再逐条处理字段 2。子事件字段 1 为 fixed32 或 varint 消息号，字段 2 为可选 fixed64 时间，字段 3 为 payload。768 只在 lookup SUID 上解析成列表，在物理 SUID 上解析成配置。错误、属性、未知消息均不得产生手势或样本。

**复核向量**只表示内层 payload。`0a 0c 00 00 00 00 00 00 00 00 00 00 20 41 10 03` 应得三轴 `(0,0,10000)`、status 3。改长度为 11、截掉最后一字节或把第三个 float 改成 `00 00 c0 7f` 均拒绝整条。`08 01 10 80 08 18 03` 在已选 prox SUID 的 769 下为 near、raw 1024、status 3，改第 2 字节为 0 应立即变 far，删除末两字节拒绝。

### 4.4 订阅与恢复

在 `ssc_qrtr_server`、`ssc_handle_suid_event`、`ssc_run_request`、`sensors_ssc_tick` 内修改原状态机。每个通道只保留一份目标、已发送配置、在途请求和已观察样本状态。`found`、`reporting` 从这些状态生成。不要增加另一套并行订阅循环。

| 触发点 | 持锁修改 | 锁外动作与完成条件 |
|---|---|---|
| 新端点 | 递增 generation，取消旧在途，清本代 SUID 和缓存，加入 registry 与有效需求 lookup | 沿用 `annibale_qrtr_fresh`。重复到达同一端点、旧端点迟到的撤销都忽略 |
| 运行中首次请求某流 | 没有 SUID 且尚未注册更新时加入 lookup。已有 SUID 重新对比目标 | 同时替换原 `:475` 和 `:823` 的纯 gyro 诊断判断。只改上线掩码会漏掉开机后的 gyro 请求 |
| 列表更新 | 当前 SUID 仍在列表则保持。被撤销或更换时清该流历史、待办与配置，更新通道代次 | 已注册更新且列表为空时等待后续更新。新 SUID 按需配置，未请求时仅缓存 |
| 启动、改速或停止 | 再读需求，取端点、generation、SUID、目标版本、操作、速率、txn。发送前登记在途 | 释放锁后发 513、514 或 10。允许发送期间同步进入 RX。返回后仅结算相同的在途项，已被响应消费的项不复写 |
| 本地发送失败 | `EAGAIN/ENOMEM/ENOTCONN/EIO` 保留待办，其他错误记入当前目标版本 | 下一 tick 重试可恢复错误。永久错误只在目标变更或换源时重试，防止每次 tick 再建同一失败请求 |
| 响应、首样本 | 按端点、代次和 txn 匹配。缺 result、非零 result 或非零 sns_err 不能确认成功。记录物理配置与首数据各自时间 | 样本先到可确认数据已送达，迟到失败要标记冲突、清该请求并重新核对。on-change 等待首值时不按连续流超时报错 |
| 在途时目标变化 | 不覆盖已发操作。收到完成后先记录设备已接受的旧操作，再按最新目标算差异 | 例如开启刚发即关闭，仍要在开启成功后发 10。旧响应不能清除新需求。16 位 txn 回绕跳过仍在用的值 |
| 停止与恢复 | 关闭需求时立即停止对外派发并清对应来源有效性。收到停流成功后清已发状态 | 停流失败保留设备可能仍运行的标记。重开要求新订阅及新样本，不能复用关闭前快照 |

建议首轮在途请求超过 4 个现有 250 ms worker 周期仍无回应时记录超时，重新核对端点与实际数据。有确认的配置或样本时保留可用流，缺少确认时补发一次最新目标，仍无回应则暂停该版本并报告。停流未确认必须列为功耗验收失败。周期与次数为实验策略，按真实响应时间修订。SET 或新 SUID 到达时可通过唤醒 worker 提前执行，保留原定时检查作为兜底。

`ssc_qrtr_rx` 入口只查 node、port 仍不足以保护解码期间发生的换代。把入口 generation 传到提交点，持锁复查 generation、SUID 和目标。SUID 不含本地配置版本，同一端点、同一 SUID 迟到包无法只靠 AP 接收时刻区分。恢复时优先以已确认停流、重开响应和更新的 SSC ticks 划界。缺少时钟时标注不确定并专测旧包晚到。

### 4.5 环形缓冲、时间和解码

- 保留 `ssc_motion_stream` 中 `suid`、`sample`、`ssc_ticks`、`has_ssc_ticks`，增加 `mag` 和每流 32 槽。`ssc_handle_motion_sample` 一次取 AP 时间，持锁更新旧快照并写同一序号的 V2。首样本 sequence 为 1，按 uint32 回绕。`write` 指向下一个槽，写后 `write=(write+1)%32`，`count=min(count+1,32)`，最旧槽 `(write+32-count)%32`。GET 在锁内分两段拷贝直接到输出。
- 端点换代清所有 SSC 历史，保留旧诊断从启动累计的 sequence。单流换源时清该流环和时间，更新内部通道代次，保持端点 generation 和序号。用户态观察到 reporting 位清零即清该路派发缓存。换源与新样本都发生在同一次读取间隔内时，通过 §4.1 的 bit 2 首样本标记识别。若读者落后超过 32 槽，先清滤波与时间锚，再从保留区恢复。相同代内 `delta=(uint32_t)(seq-last)`，0 重复，`1…0x7fffffff` 向前，余者过旧。仅在首次接入或重开时取最新有效项建立起点。运行中缺失数量按最旧新项与上次已读项之差减 1 统计。
- `ssc_handle_std_sensor_event` 用临时变量完整解析再提交。字段 1 支持 wire 5 和 packed 2，长度须为 4 的倍数。字段 2 为 varint status。三轴必须齐全且有限，禁止内核浮点。复用 `ssc_f32_bits_to_milli`，超量程先拒绝并计数。首版单位为 mm/s²、mrad/s、0.001 µT，mag 的输入单位待实测。缺时间和有效零时间分别用 flags 表示。
- 接近 769 沿用 `ssc_handle_prox_event` 的三个必填 varint，type 仅 0 或 1，ADC 须在 uint32 范围。状态原值保留供诊断。不要借用上游另一板型的 1025 双 float 近态，也不要对 SSC 已判定的 near 重新套 I2C 阈值。
- ALS 1025 的第一个 float 为现行 lux 输入。`ssc_f32_bits_to_u32` 对负数、NaN 会返回零，故先排除非法输入，保留真零。前置第二通道缺失时 V1 兼容原逻辑，V2 用有效位排除合成 clear 和遗留 IR。换代只清 `ssc_channels` 标记的通道，保留后来的独立写入。统一在 `record_environment_locked` 或其调用点维护来源及边沿，覆盖 SSC、I2C、启动参数、sysctl、write 和 SET_STATE，避免旁路更新遗漏。

**采样时间**先以 `received_at` 作为可追溯的 HID 时间，记录同报文批量与延迟。批内到达时间不能用于推算物理速率或积分精度。对每个端点、每条流分别采集多组 `Δssc_ticks` 和 `Δmach`，把后者乘 `numer/denom` 换成 ns。用跨多个报告的正差比中位数估算 ns/tick，在不同档位和恢复后检查一致性。有效 tick=0 可作起点。

校时通过后，以同一代内最近批末样本为锚，按 tick 差还原批内各时刻。转换用有符号宽整数和 Mach timebase，丢弃未来、早于启动、倒退和重复时间，记录原因。实时实现保留已验收的比例，跨批使用统一偏移，按接收时刻给偏移上界。遇回绕、重启、缺 ticks 或休眠前后时基变化就重建锚点。跨传感器融合须另测同时转动的时差。`AP` 降级时允许单样本观察，批量积分、融合和高频验收保持待确认。

## 5. `input26` 与系统消费者

### 5.1 服务创建顺序与线程

1. 保留 `input_run` 的触摸、按键、接近启动顺序及 `IOHIDEventSystemClientScheduleWithDispatchQueue`。`annibale.input.hid` 继续用 `QOS_CLASS_USER_INTERACTIVE`。先初始化各通道状态再注册服务，回调可能在注册函数返回前到达。
2. 保留 `struct service`、`make_service_ext`、通用属性和通知回调在 `input26_service.c`。给结构增加只读 `kind`，区分前后 ALS、prox、accel、gyro、mag、orientation。创建函数接收 kind，在调用 `IOHIDVirtualServiceClientCreateWithCallbacks` 前完成属性字典和缓存关联。保留旧函数供现有调用和宿主桩使用，内部转到同一创建逻辑。
3. 把环境轮询与配置统一到 `input26_env.c`，把姿态算法、时间换算和事件生成放 `input26_motion.c`。`input26_sensors.h` 只声明共享 ABI、按 kind 更新需求、从值快照创建事件、启动工作队列的入口。显式传入 `client` 和 `sensor_queue`，一个上下文拥有 fd、配置、各通道游标与定时器。无需第二个配置写者。
4. 首次 SET 在新增运动服务创建前提交，沿用已创建的接近服务的最新模式。候选载荷对本批已启用的 gyro、mag 分别请求一次 5 Hz 探测，连同 ALS、prox 需求一起写入。收到首份合法样本即结束该路探测。若 5 Hz 明确被拒绝，按属性报告的可用档位单独重测。首轮探测预算从 SET 成功起算，SSC 配置响应超时另从实际发包起算。
5. 等待 SUID 期间，保持已注册的 lookup，用环境周期读 `found`。探测需求在一个配置超时窗口后撤回。晚到的 SUID 允许本代额外启动一次探测。观察到合法数据并确认格式后才创建对应服务，方向在 §5.5 的驱动前提通过后随加速度首次有效判定创建。撤回探测时保留真实客户端需求。首样本前及停流失效后 `copyEvent` 返回 NULL。
6. 环境服务保留现有非必需打开策略。传感器动态注册改成异步等 `DeviceOpenedByEventSystem`，`opened=false` 只缓存最新值。打开后通知工作队列立即派发。触摸和按键原必需等待策略保持。接近和 ALS 不能被新服务串行等待多次 500 ms 阻塞。
7. `service_set_property` 校验已知键后再修改字典。`service_copy_property` 按原实现返回 retained 值。`service_copy_event` 按 kind 和 type 双重匹配，锁内只拷值，解锁后创建新事件。不能消费 ring、推进游标或等待 ioctl。跨队列只传标量和受保护的快照，不跨队列直接读取可变字典。
8. 每次构造检查 NULL，派发后按创建规则释放。只在派发成功后更新已发送值。派发失败保留最近待发值并累计失败次数，下个周期先比较新鲜度。删除时停止投递、移除服务、在回调队列外排空回调后释放上下文。`service_notification(type=5)` 继续直接退出，由 plist 的 `KeepAlive` 重启，不在重置回调中移除或重建。

### 5.2 匹配与事件字段

继续发布 `PrimaryUsagePage/PrimaryUsage`、`DeviceUsagePage/DeviceUsage`、`DeviceUsagePairs=[{DeviceUsagePage,DeviceUsage}]`，三处一致，`Built-In=kCFBooleanTrue`。保留现有服务的 `Transport`、`Manufacturer`、`VendorID`、`ProductID`，各新增服务使用可区分的 Product。`locationd` 在 `0x1009e9234` 读取对象的 usage 和 page，`0x1009e923c` 调 `IOHIDServiceClientConformsTo`，通过后在 `0x1009e9264` 转属性比较。`DeviceOpenedByEventSystem` 只能确认事件系统已打开服务。

| 服务 | page/usage | type 与字段 | 23G90 核查位置 |
|---|---|---|---|
| 加速度 | `0xff00/3` | 13，`0xd0000…2`，`0xd0003=0` | CoreMotion `0x19c61a394`、`0x19c615cf8`，locationd `0x1001d5d60` |
| 陀螺仪 | `0xff00/9` | 20，`0x140000…2` | CoreMotion `0x19c621880`、`0x19c63e93c`，locationd `0x1009c3cd0` |
| 磁力计 | `0xff00/10`（10 为十进制） | 21，`0x150000…2` | CoreMotion `0x19c862040`、`0x19c862560`，locationd `0x10018fc50`、`0x1001641dc` |
| 方向 | `0x20/0x8a` | 10，`0xa0003=1`、`0xa0004=0x64+N` | 实验性；§5.5 先验证 provider 与驱动接口 |
| 前后照度 | `0xff00/4` | 12，浮点 `0xc000b` | 前置维持当前属性，后置单独加数值 `Placement=2` |
| 顶部接近 | `0xff00/8` | 14，整数 `0xe0000` | 数值 `Placement=1`，模式、位过滤见 §5.7 |

**位置属性**按 [匹配规则](../analysis/2026-11-30-ro-hid-matching-rules.md)区分 `com.apple.CoreMotion` 与 `com.apple.locationd` 的有效偏好，包括 mobile 与受管配置。accel、gyro 查 `IMULocationID`，磁力计查 `MagLocationID`。检查两域是否成功读出 uint32，成功且为零也要保留。均缺失则省略 `LocationID`，只有一值或相同值则以同值 CFNumber 发布。两域冲突或访问受限时分别报告，禁止强写偏好、伪造重复设备或假设 root 的当前用户域覆盖 mobile。

- `CLMagnetometer` 在 `0x19c862040` 用 `ldr d0` 载入 `0x19c9adf10` 的 8 字节 pair，在 `0x19c8620b4` 查 `MagLocationID`，`0x19c862240` 提交字典，`0x19c86224c` 注册 `0x19c862560`。`0x19c8625c4` 检查 type 21 后读取 XYZ 及时间。`CLCompass` 的航向仍需下游计算。
- `locationd` 的 `0x10018fc90` 取字典 `0x1024a2380`，键指向 `Built-In`，值槽 `0x1024a0928` 绑定 `kCFBooleanTrue`。`0x10018fcb4` 读取 `MagLocationID`，`0x10018fcf8` 使用 `LocationID`，`0x10018fd98` 注册回调。`0x100164204` 检查 type 21 后读三轴。
- CoreMotion `0x19c61b030` 返回的可用位在 `0x19c61a380`、`0x19c621874`、`0x19c86202c` 分别检查 bit 2、1、0。`locationd` 对应 `0x10018b6dc` 及 `0x1001d5d4c`、`0x1009c3cc4`、`0x10018fc3c`。若服务属性正确但始终无请求，分别观察能力、系统设置和回调注册。方向另用 §5.5 的能力字。

### 5.3 `ReportInterval` 和采样调度

| 请求 | 保存与回读 | 采集和派发 |
|---|---|---|
| 从未设置 | 属性不存在，内部用 unset | 禁止因注册本身启动高频。短时探测、浮层和方向需求独立计算 |
| 负值或至少 `0xffffffff` | 保留实际数值，按未配置处理 | 清该流客户端速率需求。上游不同版本的缺省策略有差异，首轮记录实际写入 |
| 0 | 返回 0 | 停止该服务主动派发，清派发时限，不撤销其他使用者需求 |
| 正整数微秒 | 返回请求原值 | 连续流按 `ceil(1000000 / interval_us)` 向上选已验收档。超过上限时记录限速和实际率 |
| 非数值、非整数、转换失败 | 返回 false，保留原值 | 不变更目标 |

真机 `motion4` 和 `motion5` 已收到 CoreMotion 的 `PreserveTimestamp`、`LogLevel`、`MotionEventRestricted`、`DeviceOpenedByEventSystem`、`Shake`、`BatchInterval`、`GyroProperties`、`ReportInterval` 和 `GyroExtLevelTriggerSync`。`ReportInterval` 实测值为 accel `20000` µs，gyro `1000000` µs 后切到 `5000` µs，配置切换时出现 `0`。服务已按这些值节流并记录首条派发成功。

CoreMotion 仍会记录 `CLIoHidInterface: Could not set all properties after too many retries`。该日志发生在 `Shake` 后的配置阶段；`motion3`、`motion4` 和 `motion5` 的服务打开、属性回读、首条 accel/gyro 事件与系统稳定性未受影响。后续先查具体属性回读和 `setOutputEvent`，不可仅凭这条日志判断传感器不可用。

`input26` 已缓存最近一份 accel/gyro 快照；HID 的 `copyEvent` 按服务类型和时间构造同类型事件，首样本前返回 NULL。`motion10` 验证主动派发 `sent=1`，说明该同步查询与主动派发可以并行存在。

方向服务的 `ReportInterval=1` 表示启用变化报告。`locationd:0x10040bfe8` 设 1、`0x10040be90` 设 0，经 `0x10018de58` 写 `ReportInterval`。CoreMotion `0x19c6438e4` 也传 1。方向开启提出独立 accel 需求，首轮建议 50 Hz 与上游比较。原始 accel 服务关停仍能供方向解算，gyro 只响应自身或诊断需求。

**配置示例**以 bit 0 开启扩展、无诊断保底为例。下表列出用户态写入值，内核始终另保留 5 Hz accel。每一行都在上一行基础上只改一个输入。期望 50 Hz 和 100 Hz 仅适用于两档均已在实验中通过的设备。

| 触发 | wanted | rate_milli_hz 三项 | 实际动作 |
|---|---|---|---|
| 探测结束、无运动请求 | `0x18` | `[0,0,0]` | 保留前置 ALS、prox 和内核 accel |
| 方向设 1 | `0x19` | `[50000,0,0]` | accel 改速，只有方向变化才发 type 10 |
| gyro 设 10000 | `0x1b` | `[50000,100000,0]` | 加入 gyro，原始 accel 仍未开启派发 |
| 方向设 0 | `0x1a` | `[0,100000,0]` | accel 降至基线，gyro 不变 |
| gyro 设 0 | `0x18` | `[0,0,0]` | 停 gyro 和高频读表，读取环境不受影响 |

- 需求变动在传感器串行队列的同一次调度内合并，按内容比较发 SET。`accel = max(5, rawAccel, orientation)`，`gyro = max(rawGyro, diagFloor)`，mag 独立。内核负责保底，用户态只提交客户端和方向需求。若日志显示有打开并请求 copy 但从未写间隔，先核实该消费者的取样方式，再决定按需读取策略。
- 运动定时器建议 `max_hz>0` 时取 `clamp(floor(500/max_hz),5,50)` ms，100 Hz 对应 5 ms，10 Hz 对应 50 ms。无派发需求时停高频定时器，初始发现、续期和环境轮询仍运行。按读入序号推进消费游标，按样本时间分开维护派发时限。首次有效立即派发，后续到期选首个新样本，并把期限按整数个请求周期推进到未来。速率变化重设期限，不重复上一样本。
- `ReportInterval=16667` 请求约 60 Hz，首轮选 100 Hz 后以 16667 µs 截取。若实际物理流只有 50 Hz，只发真实样本并计数缺口。独立统计 `received`、`lost`、`decimated`、`dispatch_failed`、`delivered`，避免将主动降采样归为丢包。

### 5.4 三轴变换与原生事件

IOKit 的 `IOHIDEventCreateAccelerometerEvent`（`0x197f07ef0`）、`IOHIDEventCreateGyroEvent`（`0x197f46424`）、`IOHIDEventCreateCompassEvent`（`0x197f46448`）均按 `allocator, uint64_t time, double x, double y, double z, options` 调用，options 传 0。`0x197f4639c` 用 16.16 定点存储，创建时直接传物理量。事件统一写整数字段 `0x4=1`。加速度 `0xd0003=1` 会被 shake 分支丢弃。

以屏幕朝人、顶部向上为设备姿态，X 向右，Y 向顶边，Z 朝屏幕外。每颗芯片独立记录轴置换矩阵 M，首轮用单位矩阵，安装组只作核对。历史静置向量已接近原厂，再应用 LSM 安装组的 Y 反向会扩大差异。换算候选如下，`v` 为 V2 的三个千分值。

| 输出 | 运算 | 确认方法 |
|---|---|---|
| 加速度 g | `-M_accel × v / 9806.65` | 六面静置。右边框、顶边、屏幕分别朝上时，期望对应 X、Y、Z 为负，反面为正。用同轴两面均值之差判定主轴和符号，均值之和核查偏置 |
| 角速度 rad/s | `M_gyro × v / 1000` | 右手正转和反转各一次。先测静止偏置，按采样时间做梯形积分，比较符号和已知转角。掉样或仅批内 AP 时间时不下精度结论 |
| 磁场 µT | `M_mag × v / 1000` | 同地点与原厂磁场读数交叉核对。水平转和翻面分开测，观察模长、偏置、磁场方向、校准状态。`mag_cal` 的偏置方向未确认前保持原值 |

宿主逐轴用 `9807`、`1000`、负值和零校验浮点换算，写入后通过字段读回，允许一次 16.16 量化误差。六面复测后只固化可重复的轴置换，方向算法和 HID 共用同一份变换结果。CoreMotion 的重力、线性加速度与姿态融合都要另验，保持物理加速度事件包含重力响应。

### 5.5 方向与软件解算

**23G90 首批实现不发布独立方向服务。** 现有 `locationd` 常规代码段未找到 `0x20/0x8a` 立即数匹配点，方向入口不能仅凭旧复核中的常量位置作为发布前提。CoreMotion 的 `CLOrientationNotifier` 在 `0x19c64dd20` 查询 registry 对象，`0x19c64df58` 未命中后走到 `0x19c64e21c` 的 `AOP service doesn't exist`，正常返回到 `0x19c64ded4`，不执行成功路径 `0x19c64ebb4` 的接口赋值。

服务变化回调 `0x19c919fa8` 可以直接进入配置发送。`0x19c64ef5c` 取对象 `+0x180`，`0x19c64ef60` 没有判空就读 `[x0]`，再从接口槽 `+0xa0` 取发送入口。`motion2` 在首条加速度后动态注册方向服务，随后依次出现 AOP 日志、服务打开记录和 SpringBoard 退出；移除该服务后 `motion3` 稳定。日志缺少异常 PC 和栈，空指针仍是高可信推断，不能当作已证实的崩溃原因。

| 路径 | 入口和条件 | 工程处理 |
|---|---|---|
| 软件解算 | bit 7 清零后进入 `0x10040c2a4`，`0x10040c54c` 查频率，`0x10040c550` 查 accel，`0x10040c558` 的 accel-only 条件可跳过 gyro，否则 `0x10040c55c` 查 gyro | 只发布 accel、gyro 原始服务，按 `ReportInterval` 供数。先验证 `CMMotionManager` 与 `deviceMotion`，再测自动旋转 |
| 方向事件 | `locationd:0x10040bee4` 调 `0x100028254`，bit 7 置位进入 `0x10040bf08`；`0x10040bf20` 注册 `0x10040c1e4` | 仅在 IOService provider、两级父节点、插件和 `+0x180` 接口均可用时启用。先忽略方向服务能力位，保留软件路径 |
| 驱动控制与同步查询 | `0x10040cfd0` 取 registry ID，沿 IOService 连取两级父节点，`0x10040d434` 创建插件；`0x10040d764` 保存插件和接口；`0x10040d9d0` 发送配置；`0x10040ee70` 同步读方向也检查接口 | 缺少接口时不注册方向服务。记录 `IoHidDevice is not ready!`、`AOP service doesn't exist`、`No reply for LastOrientation` 和服务重建顺序 |

真机公开 API 验证结果为：`CMMotionManager` 加速度与陀螺仪均 `available=1 active=1`，5 秒分别收到 33/32 个有效样本；使用 `CMAttitudeReferenceFrameXArbitraryZVertical` 和 10 ms 间隔重复后，`CMDeviceMotion` 仍为 `available=1 active=1 samples=0`，未交付 gravity、userAcceleration 或 attitude。原始 IMU 事件路径已经打通，融合路径仍需单独定因，不能把自动旋转标记为完成。

CoreMotion 的 `CMMotionManager` deviceMotion 入口在 `0x19c81d96c` 读取 `[CMMotionManager+0x128]` 的 mode。mode 为 0 时走 `0x19c81dc50`，记录 `CMDeviceMotion not active or unknown, mode, %u` 并返回；`deviceMotionAvailable`/`deviceMotionActive` 不能替代这个 mode。当前 K90 的融合 mode 仍为零，下一步先查 `CLDeviceMotion`/`CLDeviceMotionControl` 的启动条件，不能只重复注册 accel/gyro。

`motion9` 在 accel/gyro 服务注册后重启 `locationd`，再启动应用，deviceMotion 仍为零样本；重启时序不能解释该问题。后续应查 `CLDeviceMotionControl::configure()` 的 provider 和 AOP/SPU 依赖，而不是继续增加 sensor HID 注册。

`locationd` 的 `CLSPUHIDDriverInterface` 发送路径在 `0x101141970`，接口对象 `+0x18` 为空时记录 `hidDriverInterface NULL, unable to send command`。`CLDeviceMotionControl::configure()` 经 `0x100757c8c` 进入该驱动族，当前 input26 没有 `AppleSPUHIDDevice` provider，也没有 `Transport=SPU` 的 IOService 父节点。补齐该 provider 是启用 deviceMotion 的前置条件；原始 accel/gyro 虚拟服务可以继续作为独立验收项。

DroidVM 的 `DroidVMMotionHid.inc` 提供了 `AppleSPUHIDDevice`/`AppleSPUHIDDeviceUserClient` 的参考实现和 report descriptor；本仓当前内核构建跳过 kext 符号集并明确不加载 kext，且 input26 没有 IOHIDFamily IOService。采用该参考前先补 kext 预链接与加载边界，不能直接把 provider 代码放进用户态输入服务。

**发布前先检查驱动控制路径。** `locationd:0x10040bf3c` 登记服务变化回调，`0x1009ea8e4` 保存到设备对象 `+0x48`。设备到达后 `0x1009e94d8` 先检查 registry ID，`0x1009e9510` 起按刷新条件安排回调。`0x10040c1ec` 调配置函数时，驱动接口必须已建立。分别验证先启动服务再打开消费者、消费者在先、服务重建三种顺序。

- `0x10040d938` 构造 3 字节配置，首字节 4，后两字节来自对象 `+0x20/+0x22`。`0x10040d9d0` 经接口槽 `+0xa0` 提交。`0x10040e3bc` 准备首字节 2 的同步查询，`0x10040ee70` 检查接口，`0x10040ee98` 用 1 字节请求和同一槽取结果。接口未建立时日志可见 `fHidDeviceInterface NULL`。HID 的 `copyEvent` 与这条同步查询分别验收。
- 若该分支依赖插件，先用原生 IOService 树、两级父节点和插件命令往返验证，再启用方向服务。缺少可用接口时，保留三轴和系统已选择的软件路径，暂停独立方向发布。`0x19c91bf84` 的 CoreMotion 回调与 `locationd` 一样会丢弃非递增子时间。

**转换算法**取自 [orientation_core.h](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996adea7dabcc63fe323a8170e1e8b9dd3/drivers/board/orientation_core.h)。用 §5.4 的 g 乘 1000 后取最近整数，每个新 accel 样本只处理一次。采样率变化会改变滤波时间，需在目标速率下测响应。

1. 各分量绝对值先限至 1500 以内，越界丢弃。用 64 位计算平方和，超出 `[500²,1500²]` 保留原状态。首个有效向量直接初始化，随后每轴按 `g += (sample-g) >> 3` 做有符号算术右移。
2. 取 `hx=abs(gx)`、`hy=abs(gy)`。未知、已平放、已在边缘姿态的阈值分别为 574、634、514。两者都严格小于当前阈值时 `gz<0` 取 5 faceUp，否则 6 faceDown。
3. 其余情况下 `hx>hy+180` 时 `gx<0` 取 3 landscapeLeft，否则 4 landscapeRight。`hy>hx+180` 时 `gy<0` 取 1 portrait，否则 2 portraitUpsideDown。对角线保持上次方向。0 仅表示尚无判定。
4. 方向算法只作为受控实验保留。启动前统一使用 §5.4 的带符号 g 变换，方向算法和 accel 事件的符号不能相反。首次有效、方向变化、重新订阅或服务重建后首个新样本派发。`copyEvent` 返回有效当前值。若存在 late join 无重订阅的消费者，先测最新状态是否可取，再决定是否增加同态更新。端点失效清滤波器和缓存。

**事件装配**使用 `IOHIDEventCreateDeviceOrientationEventWithUsage(NULL, time, 0x64+N, 0)`，`IOHIDEventCreateVendorDefinedEvent(NULL, time, 0xff15, 2, 0, data, 8, 0)`。`data` 是同一有效样本的 64 位小端 Mach 时间。用 `IOHIDEventAppendEvent` 把它放成第一个且唯一的子事件。创建失败或追加后读回不符时丢弃整条，释放两份引用，下个有效样本重试。

`0x10040eacc` 验 type 10，`0x10040eae0` 读 `0xa0004`，接受 `0x65…0x6a`。`0x1012fa0fc` 取首子项，检查 `0x10000/1` 页与 usage、`0x10004` 数据和 `0x10003` 长度 8。`0x10040ec48` 传入子时间，`0x10040eccc` 对小于或等于上次的时间走 `Skipping stale orientation`。父时间另取，必须和子时间一起检查。`0x19c919ed4` 和 `0x19c919ee0` 也分别取子时间和父时间。

### 5.6 环境光与后置光感

后置 STK6A2X 的平台配置写有 `dri_irq_num=35`，环境光和接近两个配置均为 `is_dri=0`。现有 `ANNIBALE_STK6A2X_IRQ_GPIO` 用于诊断读数。后置照度的有效性只取自 SSC 报告，不从 GPIO35 电平推断。保持该脚的复用与方向，和 NFC 一起验收，见[外设设计 §5](2026-12-20-nonstandard-peripherals-design.md#5-nfc-资源与传输)。

- `read_environment` 先 V2，只有 `ENOTTY` 降到 V1。旧版 `pread` 和 sysctl 兼容读取单列来源，不能用于本轮 SSC 验收。`als_received_at=0` 使缓存无效，重置去重状态。有效 0 lux 正常注册并发出。近态单独写入不能使 ALS 有效。
- `create_als_event` 传实测时间和整数 level，`IOHIDEventSetFloatValue` 直接写 lux 到 `0xc000b`。`0xc0001/2` 分别写有效 clear、IR，未测通道在事件中留零。`0xc0005=0`，`0xc000a` 留给原生派生量。派发和 copy 共用函数，按首值、有效字段变化或重新打开派发。`als_scale_milli`、`678/1000` 只属于现有 I2C 路径。
- 用外部照度计在相同位置和光源下分别测暗、中、亮再返回暗。固定显示内容和面板亮度先核对 `SSC lux → V2 → HID`，记录 raw、状态、测点和照度计值。再启用自动亮度，固定方向和温度，对照 `BLControl`、`ALS service for internal display ready`、`kern.annibale.display_activity` 的 `brightness_requested` 和 `brightness_sent`。自动亮度关闭时仍应有正确 lux。参照[显示设计](2026-12-20-display-vsync-brightness-design.md)区分策略限幅、背光下发和面板结果。
- 仅当多测点重复出现同向偏差时核查 `glsx_platform.als` 的 dark、ch_fac、lux_coef 及屏幕漏光。保留原始数值和原厂同条件读数，先查是否已校准，再决定系数应用位置。禁止用固定倍数纠正未标定的 SSC 值。
- 23G90 内置模块在 `CoreBrightness:0x1e264c8a8` 匹配 `0xff00/4`。后置模块 `0x1e26aeff8` 匹配同一 pair，`0x1e26af034` 再比较 placement 与 2。`SensorLocation` 和 `Placement` 分别取值，不应用同一键代替。
- 后置先只读候选 `ambient_light_back` 的属性与样本。前后分别遮挡并固定另一侧照度，确认哪个字段是 lux、哪个是 raw。流类型不符时另测 `ambient_light_back_strm`。后置有效时间非零、独立刺激通过，才在实验载荷创建第二个 `0xff00/4`。先注册前置，再注册后置，分别检查 `Found rear ALS sensor` 与内置显示仍跟随前置。重复测试相反到达顺序。若内置显示选错，撤下后置服务只保留诊断。
- `flicker` 单独查属性和消息号，比较无频闪光源与已知频率光源，核对单位、置信度和曝光端消费者。格式未确定前仅记录长度与受限样本，不写入 lux。内置和后置选择路径见 [CoreBrightness 分析](../analysis/2026-11-30-ro-sensor-hid-followup.md)。

### 5.7 接近与 `DetectionMode`

**近态改用 `0x440`，远态为 0。** `input26_service.c:102` 当前为 `0x41`。23G90 `backboardd` 的 `BKHIDProximityEventProcessor` 在 `0x1000214b8` 读 `0xe0000`，`0x1000214c4…0x1000214d8` 根据 `+0x1a` 选择 `0x440` 或 `0x400` 与输入按位与。主动时 `0x100021534` 另取 bit 6 更新贴近状态。因此原近态在被动路径滤成 0，在主动路径只剩 `0x40`。保持 `IOHIDEventCreateProximtyEvent` 的原拼写，派发和 copy 统一修改。

| 原始模式 | `applyUIMode:` 下发 | 处理 |
|---|---|---|
| `estimatedProximityMode` 为真 | 3 | 记录实际属性序列。保持订阅，不合成贴近 |
| `proximityDetectionMode` 为 1、2、3、6、12、13 | 依次为 1、4、2、2、4、5 | 均保留订阅。原始 3 和 6 设置处理器 active 标志 |
| 其他常规项及无模式对象 | 常规映射为 0 | 先停止主动派发，验证停流条件后才发 10 |
| 请求当前掩码 | 可能在常规写入前额外写 3 | 按顺序保留变化并重发有效当前状态 |

依据为 `0x1000510d8` 的 estimated 分支、`0x1000c67c4` 的 13 项表 `[1,4,2,0,0,2,0,0,0,0,0,4,5]`、`0x10005111c` 的 `postEventWithCurrentDetectionMask`、`0x1000511a4` 和 `0x10005129c` 的属性调用。`sensorModeDidChange:` 在 `0x10001b524` 读原始模式，`0x10001b5d4` 起写 active。input26 收到的是映射后的值，不可用 3 和 6 直接判断通话。

1. `prox_detection_mode` 增加未收到值状态，和显式 0 区分。回调按序异步交付模式与请求序号，单个原子 int 只作快照，不能丢掉同一周期内的 `0→1`、`1→2` 和临时 3。非零到非零也重发有效状态，重复同一模式不重配 SSC。
2. 首批只修掩码、边沿和重发，保持 514 常订阅。有效样本前 `copyEvent` 返回 NULL。显式 0 后取消主动派发、失效对外缓存。非零恢复时物理流未停则重读最新快照，已停则先等新样本。未知正值保守保持流并记录，错误类型不改上次设置。
3. 第二批才启用停流。建议显式 0 跨过一个 250 ms 环境周期仍未变化时清 bit 4。定时回调比对请求序号。非零立即取消延迟、恢复 bit 4 并通知 worker。清掉停流前边沿和同态去重值。若 SSC 恢复不送初值，或恢复时仍有旧包，保留持续订阅并只按系统模式派发。
4. 建议有非零请求时将环境读取缩到 20 ms，空闲恢复 250 ms。按序派发边沿，首值和模式重发共用去重状态。重发时使用最近有效样本时间，不修改接收时间。记录 `SSC→GET→dispatch→backboardd→显示` 各段延迟。短遮挡先查边沿计数，区分传感器未报、队列覆盖和用户态漏发。轮询周期为实验起点，按功耗和延迟调整。
5. 真实来源先按 `proximity` 选中 SUID 和单独遮挡确认。`hals.conf` 还加载其他 proximity HAL，未能取得区分读数前不认定物理芯片。近远转换使用 SSC 事件字段 1。原厂 ADC 阈值只用于独立核对。

## 6. 计步与抬起唤醒

### 6.1 SSC 采集和对外边界

这两项使用 vendor-defined HID 报告，不访问另一个进程的内存。先在实验载荷验证系统是否打开并订阅对应服务，确认原生策略允许。`input26` 只看到本次会话的设备数据，历史统计交给系统。先做只读样本判别和宿主回放，字段与控制前提满足后才接入。

- `pedometer` 先查属性，若为 on-change 则发 514。上游按 1025 的字段 1 float 读数，K90 先比对静止、单步、一段连续步行、再次静止、重新订阅和端点重建。每组记录 SUID、msg_id、字段号、wire、整数或 float 两种候选解释、时间和人工计数。核实为累计、增量还是事件计数。浮点累计需核对整数精度，出现小数、负数、非有限值或数值回退均暂停发布并重新建立基线。
- `pickup` 先比较静置、拿起、放下、翻面、口袋行走和单次订阅后的第二次拿起。只有已确认的消息号和正文才能计数。属性 16 为 2 时，在接受有效单次事件后清已发状态，仍有需求才由 worker 重新订阅。上游排除 768、128、1022 后宽泛计数的策略仅供查找候选。
- 建议扩展实验阶段的只读 `GET_ACTIVITY_V1`，`_IOR('S',10,…)`、root。定义为 16 B 头 `uint64_t generation, uint32_t count, uint32_t reserved` 加 8 个按到达顺序排列的 48 B 槽，合计 400 B，命令 `0x4190530a`。槽前 16 B 为 `received_at, ssc_ticks` 两个 uint64，后八个 uint32 为 `sequence, kind, flags, msg_id, value, aux0, aux1, aux2`。kind 用 bit 编号 5 或 6，flags bit 0 表示 ticks 存在，bit 1 表示 value 已核定。其余位和 aux 初始为零。只读诊断阶段未核定值仅记录脱敏字段形状。该命令不进入 §4.1 首批 ABI。
- 序号按本队列计，同一槽只承载一种事件。`value` 可分别表示已核实的累计步数或手势枚举。若真实 SSC 提供步频、时长或手势时间，先给 aux 指定类型、单位和有效位并更新两侧断言。8 槽不够或需要精确多组时间时升版本，不复用含义。没有使用者时关闭。进程重启按最新项建立起点，不补发历史手势。队列覆盖后丢弃手势积压，步数重新对齐，禁止把重连后首值计为新增。

### 6.2 23G90 计步的原生输入

`locationd` 在 `0x1005d7d28` 检查 `0x100028254` 返回值 bit 1，`0x1005d7d98` 从 `0x101ba8ce0` 加载 `0xff0c/1`。对象保存在 `+0x790`，`0x1005d7e08` 注册 `0x10001350c`，随后设置 `HistoricalBufferDefersQueueStart` 并尝试打开设备接口。相邻 `+0x7a0` 是 usage 7，回调不同。实验只新建一次 usage 1，先检查同用途服务，已有匹配时停止重复注册。

1. `0x10001353c` 调 `IOHIDEventGetVendorDefinedData`，非空后取事件时间并转秒。`0x100013658` 保存到对象 `+0x160`，随后交给 `0x100013868` 的 `CMMotionCoprocessorReply::visit`。报告是小端原始字节，直接作为 `IOHIDEventCreateVendorDefinedEvent` 的 data 参数，page `0xff0c`、usage 1、版本 0 作为首轮候选，父时间用本次测量时刻。
2. 首字节减 1 后索引 `0x1000147b4` 的有符号 32 位跳转表。第 4 项以 `0x10001389c` 为基址指向 `0x100014158`，要求 payload 长度恰为 `0x40`。`0x100014170` 取 visitor 槽 `+0x28`，两个次级虚表的槽地址为 `0x1023ad268`、`0x10240cd98`，均指向 `0x100098708`，该处调整对象并进入 `0x100097ba8`。`0x1000986bc` 引用完整函数名 `visitStepCountUpdate`。
3. 解析成功后 `0x1000136e8` 受 `+0x28c` 缓冲状态影响，立即通知路径在 `0x100013728` 调 `0x100014a74`。`+0x35b` 的 bit 0 清零路径会清空步数向量。记录是否存在订阅、是否实际收到通知，不能仅以成功派发验收。

**StepCountUpdate 报告布局**以 `0x100097bdc` 保存的 payload 指针为基准。按字节写入固定偏移，用小端读回检查，避免依赖 C 编译器填充。仅列出这条路径可见的字段。`0x1021cab85` 的日志次序用于交叉核对。

| 偏移 | 读取类型 | 含义与来源要求 |
|---|---|---|
| `00` | u8 | 4，报告子类型。与 HID 的事件 type 分开 |
| `01` | u8 | stride，常规路径除以 100 后存 `rawDistance`。需真实步幅或已验证的无效表示 |
| `02/03` | u8 / i8 | 手臂受限状态、flight state。第二项由日志读取 |
| `04` | u32 | 常规路径的步数。用首值、第二次增长和历史查询确认累计语义 |
| `08/0c` | u32 各一 | 上楼与下楼层数，受能力 bit 28 控制 |
| `10/14` | u32 各一 | 上升和下降量，另会触发高度分支。缺测时先核对无效编码 |
| `18…1b` | 未确认 | 宿主向量置零，未确认前不赋予业务含义 |
| `1c/20` | float32 | currentPace、activeTime。静态路径转换成 double，具体单位要与系统同源记录校验 |
| `24/25/26` | u8 各一 | 楼层状态、假步检测位、抑制状态。`27` 未确认 |
| `28` | float32 | currentCadence，按系统每秒步数核对。多步合并时单用报告间隔无法得到该值 |
| `2c/30` | i32 各一 | 首步和末步相对事件的微秒差。首步为 0 进入特殊分支。常规末步时刻为 `eventSeconds - lastDelta/10⁶`，首步非零时同式计算 |
| `34/36` | u16 / i16 | 楼层诊断位及温度候选，按 `0x100097ffc` 和 `0x100098288` 的读取宽度保留 |
| `38/3c` | float32 各一 | 压力相关读数，需对应硬件来源 |

`0x10027ed5c` 更新 Mach 到墙钟偏移，`0x100097dac` 和 `0x100097dd4` 在消费者内换算。报告时间使用 Mach 时基。不得再加墙钟偏移。生成前检查相对差有符号范围、首末步顺序和有效时间。以真实传感器样本为准，禁止固定步幅、计步回退后做无符号差或把收到整批数据的时刻用作每一步时间。

### 6.3 计步内部记录的独立校验

`locationd` 的 `__objc_methtype` 在 `0x1022f8ac9` 给出了带字段名的 `CLStepCountEntry`，`0x10230a95d` 的方法编码从偏移 16 传入该结构，下个参数在 200。两者之差为 184。`0x100097e0c…0x100097e80` 的写入和 `0x100014c5c` 的遍历均使用 `0xb8` 步长。前者的输入长度是 64 B。CoreMotion 的 Objective-C 描述字符串不能用来恢复此结构。

| 内部偏移（十六进制） | 内容 |
|---|---|
| `00/08/10/18` | double timestamp、startTime、firstStepTime，uint32 count |
| `20/28/30/38/40` | double distance、rawDistance、distanceMobility、distanceFused、distanceGPSUncertainty95 |
| `48/4c/50/58/60` | uint32 floorsAscended、floorsDescended，double currentPace、currentCadence、activeTime |
| `68/70/78/79` | int32 recordId、CFString 指针 sourceId、两个布尔值 isOdometerDistance、isOdometerPace |
| `80/88/90` | accelerometerPace 的三个 double，calibrated、lowerBound、upperBound |
| `98/9c/a0/a4/a8` | uint32 pushCount、workoutType，uint8 pedometerArmConstrainedState，uint32 elevationAscended、elevationDescended |
| `ac/ad/ae/b0` | 一字节 falseStepDetectorState、falseStepsSuppressed、distanceSource，int32 paceSource，尾部对齐至 `b8` |

`0x101c3eb98` 的常量对为 0、26，写入 `98/9c`。`0x100014b2c` 读向量，`0x100014d3c` 分配的 48 B 是共享所有权对象，`0x100014d94` 转给 `0x1000988a0`，后者检查 `+0x4e8` 的回调。以上偏移只用于只读复核和宿主解析断言。用户态不构造 C++ 对象，不调用守护进程内部地址。

**验收顺序**先在宿主解析 64 B 的合成字节向量，检查类型、长度和偏移。随后只在隔离测试数据上用真实步行试验。先确认 SPU 服务订阅、设备接口和历史缓冲命令，再用获准访问运动数据的应用对照 `CMPedometer` 的 live 与 query。比较同一时间窗、首值、静止、重新订阅、应用重启和系统重启。时间未校准、缺少可接受的无效字段编码或插件未打开时暂停系统派发。跨开机历史由系统查询验证，固件计数是否跨重启保留需单独记录。

### 6.4 23G90 抬手报告

`CoreMotion:0x19c984704` 加载 `0x19c9b0be0` 的 `0xff0c/3`，`0x19c984758` 注册 `CLGestureService` 回调 `0x19c64a070`。`0x19c64a1fc` 按首字节查长度，`0x19c64a204` 要求完全相等。`0x19c64a69c` 查表 `0x19c9af908`，类型 1～9 对应 `[5,16,10,4,4,24,2,2,28]` 字节。类型 6 只收 24 B，直接复用上游 26 B 会走无效消息分支。 `0x19c64a384` 将非法长度标为 `0xff`。合法报告在 `0x19c64a538` 向订阅者分发，`0x19c64a580` 的两字读取位于后续跟踪路径。

`0x19c64b468` 取 visitor 的 `+0x38` 槽，`0x19c64b534` 拷贝 16+8 B 至对象 `+8`。`0x19c64a89c…0x19c64a8b0` 读取对象 `+9…+14`。与 `0x19c9b9cd8` 日志、`stringForNotification:`、`stringForStartPose:`、`stringForViewPose:`、`stringForMode:` 对照后得到如下布局。

| payload 偏移 | 契约 | 实施条件 |
|---|---|---|
| 0、1 | 子类型 6、notification | 1 为 detected 的候选，2 为 dismissed 的候选。`0x19c64a578` 单独判断 1。用系统状态日志核对枚举 |
| 2、3、4 | Start、End、Mode | 依据手势前后姿态和系统请求，分别核对枚举，禁止直接复制 UIDeviceOrientation |
| 5、6 | HostAwake、Inferred | 使用真实主机状态和经确认的推断值。字段 6 的日志标签为 Inferred |
| 7 | 未核定 | 保留，宿主测试清零 |
| 8、16 | 两个小端 64 位字 | `0x19c64a580` 按此位置读取并用于跟踪。时间单位、先后语义仍需同版参考报告核对 |

- 先核实 `CMWakeGestureManager` 可用性、系统抬起唤醒开关、服务打开与命令往返。`0x19c64ab08…0x19c64ab20` 对相同状态且相隔不超过 1 秒的更新去重。观察 `Skipping redundant gesture update`、`No valid delegate found.` 和 `Unable to start wake gesture updates, service does not exist`。
- 建立未启用、等待抬手、已检测、已解除四种状态。只在有有效订阅、锁屏、无遮挡、姿态符合且本次会话有新手势时进入已检测。触发一次后保持至真实解除或系统取消。屏幕点亮、用户已交互、误翻面和服务重建逐项测试。只让系统决定显示与解锁行为。
- 屏灭期间测 ADSP 是否继续送达、系统是否唤醒 AP、应用队列是否运行。若只能亮屏收样本，验收停在手势检测。没有可靠解除语义时，禁止用固定延时熄屏。独立核对正常抬手、抬起后立即放回、口袋、翻面、边充电边抬手和关闭功能的负例。

## 7. registry 持久化（ext 33）

### 7.1 参数与返回值

[历史记录](../analysis/2026-11-30-ro-k90-sensor-inventory.md)第 5 节出现 `method 31 (ext 33) in=3 out=0`。当前 [apps_std](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_adsp_apps_std.inc) 的扩展分派仅识别 31 和 36。受影响的是依赖临时文件替换的写回，已有普通文件创建、缓冲写和 flush 路径仍在。当前三轴能出样本，不能据 ext 33 失败认定所有校准失效。

按 [Qualcomm apps_std_skel.c](https://github.com/qualcomm/fastrpc/blob/cee3789f0dad7238908acf3c6fded7d17a71ba6a/src/apps_std_skel.c#L571) 的 `_skel_method_3` 与 case 33 实施。

1. `annibale_adsp_fastrpc_rpc.inc:544` 已检查句柄数为零。`adsp_fastrpc_handle_apps_std` 在 `APPS_STD_OP_EXT` 中增加命名常量 33，要求 `nin=3`、`nout=0`、`pra[0].len>=12`。前三个 uint32 为 33、含 NUL 的旧名长度、含 NUL 的新名长度。方法 31 的其他扩展分支不动。
2. 分别调用 `adsp_sbuf_str(pra,1,1)`、`adsp_sbuf_str(pra,2,2)`。旧助手只检查最后一字节和长度上界，追加拒绝空名和声明区间内提前结束的 NUL。参数不符返回 `EINVAL`，映射后含 NUL 超 256 B 返回 `ENAMETOOLONG`。
3. 在现有 FastRPC 服务线程内用 `adsp_apps_std_map` 两次，结果分存 `adsp_apps_std_buf.local` 和 `.cand`。两次都会重用 `.abs`，不得把它保留为结果。读写标志分别保存。任一只读或越界返回 `EACCES`，未知树沿用 `ENOENT`。
4. 首批仅允许映射后位于 `/private/var/annibale/persist/sensors/registry/registry/` 同目录的文件替换。严格核对完整目录和两个非空 basename，拒绝路径分隔符、点目录和目录目标。实际固件若使用其他位置，先记录脱敏的树类别和路径形状再复核范围。源或目标仍有可写 slot 时返回 `EBUSY`，防止延迟 flush 把旧名重新创建。

### 7.2 XNU 实施路径

- `bsd/vfs/vfs_syscalls.c:9522` 的 `renameat_internal` 为 static，内部处理两次 namei、授权、重试、挂载与 vnode 清理，`:10025` 才调用 `vn_rename`。新增同文件内的内核路径入口，按 `xnu26/patches/` 当前顺序加入针对 `bsd%vfs%vfs_syscalls.c` 的补丁与 `series`。调用点仅对服务端内部可见，不新增用户系统调用。
- 入口以 `vfs_context_kernel()`、两端 `AT_FDCWD`、`CAST_USER_ADDR_T` 的已映射路径、`UIO_SYSSPACE` 和 `RENAME_NOFOLLOW_ANY` 调内部函数。源和目标查找后校验普通文件及同父目录，沿用现有统一清理分支，限定检查只作用于新增入口。保留同卷原子覆盖，不设 EXCL、SWAP。源缺失透传 `ENOENT`，跨卷 `EXDEV`，其他错误原样返回。
- 在 `annibale_adsp_apps_std.inc` 的宿主分支提供对应假文件系统入口。写路径按照现有 `fwrite → fflush/fsync/fclose → frename`，只有内容写完并关闭后才能替换。原子改名与断电后可恢复性分别验收。现有 `FSYNC` 分支调用 `adsp_apps_std_flush`，还需核对底层同步保证，禁止直接宣称断电安全。
- 只在隔离的 Data 副本核查。记录替换前后目标解析结果、临时文件数量和重启读回，原始校准值留本地。失败时保留旧目标及临时文件供核查。回退先恢复同批 Data 基线并检查 `json.lst` 只有单份，再用旧载荷复验。和重复清单造成无样本的问题分开处理。

## 8. 文件、构建与部署

### 8.1 文件边界

| 仓库和文件 | 本批改动与同时检查的调用点 |
|---|---|
| 内核 `xnu/files/bsd/sys/annibale_sensors.h`、`annibale_sensors.c` | 公共枚举、结构断言、配置和读取分派、worker 唤醒与退出策略、每个环境来源的有效性。保留 `annibale_sensors_accel_xyz` |
| `annibale_sensors_ssc.inc` | 保留 PB、QMI、SUID、RX 与服务世代。抽出 `annibale_sensors_stream.inc` 管理待办与发送，`annibale_sensors_samples.inc` 管理解码与环。先声明共享结构，再包含实现，检查宿主 include 路径 |
| `annibale_adsp_apps_std.inc`、`xnu26/patches/series` 和对应 VFS 补丁 | 独立实现 §7。`ADSP_FASTRPC_HOST_TEST` 下提供 VFS 桩。不要将苹果源码整份复制到覆盖目录 |
| 用户态 `input26_service.c`、`input26_sensors.h`、`input26_motion.c`、`input26_env.c` | 原服务生命周期留在主文件，新增两个编译单元。跨文件入口传上下文、kind、值和时间，`struct service` 细节留在创建侧。拆分后每个源码文件控制在 1200 行内 |
| `userland/compile_targets.py:43`、`userland/build.sh:192` | `input26-service.sources` 加 `src/services/input26_motion.c` 和 `src/services/input26_env.c`。保留 arm64e、26.0、`-Werror`、CoreFoundation、IOKit、`check_hid`、原 entitlements 和 plist，产物仍为 `/annibale/bin/input26-service` |

首轮使用受控候选载荷，建议新增一个内核参数 `sensors_ext`，缺省 0。位 0 开启新 ABI 与基本通道，位 1 允许按模式停接近，位 2 允许后置光感，位 3 允许活动诊断，位 4 允许频闪诊断。高位依赖位 0。后面三项只允许实验配置显式请求。参数只由内核解析，`input26` 通过命令返回和实验构建的需求表工作。位 1 关闭时内核保底接近，仍允许用户态停止派发。旧用户态不发 SET 时保持基线。

- 实验值 1 先验基本路径，3 加入接近停流，5 单测后置，9 单测活动，17 单测频闪。各实验位只授予能力，仍需写入对应需求。以 `ENOTSUP` 拒绝不允许的扩展位，用户态回到上一份基础需求。紧急回退使用已知正常的整套内核和用户态，参数 0 只能关扩展接口，不能撤销新用户态掩码或 registry 写入。
- 稳定功能按批次转为日常缺省，去掉已失去用途的实验位。同步核对内核缺省、启动参数来源、发布、本地合成、日常测试和最终 cmdline。参数名为本设计提案，当前载荷没有这些控制语义。

### 8.2 实施后构建顺序

以下命令供后续实现阶段使用。本轮没有编译、打包或访问真机。先执行 §9.1，再按[开发指南](../development.md)第 5～7 节核查工具链、依赖和磁盘。

1. `xnu26/patches/04-bsd%conf%files.patch` 已纳入 `annibale_sensors.c`，新增 include 不另加编译目标。`build-macos.sh` 会复制两个 files 覆盖层。涉及 VFS 时先确认补丁应用到目标 `XNU26_SRC`。`apply.sh` 对已有目录直接退出，应在批次专属的新源码树验证完整 series，并让构建使用同一目录。 打包前检查输入根目录是否混入离线分析产生的 IDA 数据库文件。`locationd` 的同名 `.id0/.id1/.id2/.nam/.til` 文件不属于系统载荷。
2. 核查 `ath12k.o` 已由 `tools/mk-ath12k.sh` 生成。按开发指南准备环境并构建，构建日志全量写文件。核对目标树中的 ABI、各 include、VFS 入口与链接结果。新旧内核和 input26 各保留可回退产物。
3. 用户态在 `hackios-xnu-userland/userland/` 执行 `IOS=../ios26 COMPILE_ONLY=1 bash build.sh`。确认 `obj/input26-service` 与 `root/bin/input26-service` 一致，核查架构、签名、HID 权限、私有创建函数的链接可用性。导出存在但 SDK 桩缺符号时，仅对扩展函数使用按名解析，缺少符号时隔离对应服务并报告。
4. 按开发指南登记内核、合成候选并核实产物清单。先验证新内核配旧 input26，再验证新 input26 配旧内核，最后同版本组合。单独验证纯环境 V1、无控制扩展、没有 ADSP、重启时首次零值四种情况。

## 9. 测试计划

### 9.1 宿主入口与判据

在工作区根目录运行以下现有测试。新增的 `test-input26-motion.py` 和 `test-input26-activity.py` 分别随运动和活动实现加入。Darwin IOKit 测试若退出 77 须登记跳过。测试桩与内核模拟不能代替系统消费者验收。

```sh
python3 hackios-xnu-kernel/tools/tests/test-adsp-ipcrtr-sensors.py
python3 hackios-xnu-kernel/tools/tests/test-framebuffer-overlay.py
python3 hackios-xnu-kernel/tools/tests/test-adsp-fastrpc-probe.py
python3 hackios-xnu-userland/tools/tests/test-input26-als-fields.py
python3 hackios-xnu-userland/tools/tests/test-input26-environment.py
python3 hackios-xnu-userland/tools/tests/test-input26-hid-queue.py
python3 hackios-xnu-userland/tools/tests/test-input26-motion.py
python3 hackios-xnu-userland/tools/tests/test-input26-proximity.py
```

- `test-adsp-ipcrtr-sensors.py:727` 把 SSC 文本嵌入临时 C 文件，并按源码标记提取 ioctl、环境更新和 ABI。新 include 必须加真实源目录到编译搜索路径或由现有生成器展开。保留 mock 的 `suser`、`ssc_qrtr_server`、`annibale_qrtr.send` 和时钟控制。覆盖旧诊断开关、浮层、多个 pending 同时存在、发送时同步 RX、旧端点迟到、txn 回绕与 ACK 缺字段。
- 四个 input26 测试直接包含 `input26_service.c`。拆分时让现有 `open/ioctl/pread/sysctlbyname` 桩仍作用于环境实现，主文件只包含一次。对新源文件用同一测试编译单元或带等价桩的独立目标，避免测试仍走旧副本。计时测试用可控时钟，HID 队列测试保留真实异步顺序。

| 场景 | 输入和预期 |
|---|---|
| ioctl | 对两端分别检查 V1/V2 32、48，环境 V1 48，§4.1 三个新尺寸和完整命令值。纯输出预填非零，未使用区必须为零。非 root 访问运动返回 EPERM，错误 SET 保持原配置 |
| 发现与恢复 | 在服务上线后开启 gyro，先空列表再有效，恰好一次有效订阅。相同 SUID 更新不重复订阅。更换 SUID 后旧样本失效。关闭与响应交错时最后状态跟随最新需求 |
| 环 | 写 1…33，读到 2…33，重复读取不消耗。游标 `0xfffffffe` 后的 `ffffffff,0,1` 消费三条。三轴交错、单流换源、同一 QMI 内多事件、截断、NaN、缺 tick 与 tick=0 分开测 |
| 速率 | unset、0、1、10000、16667、20000、100000、`0xffffffff` 分别测原始流与方向。gyro 关时 mag 改速不能打开 gyro。相同 SET 不重置滤波。锁屏无高频请求后只剩基线 |
| 姿态 | 逐面输入并验证符号。对滤波后向量测 513/514、633/634、轴差 180/181、模长 499/500、1500/1501。读回 type、usage、首子项长度和时间。等时、逆序、错误页或缺子项不能通过 |
| 环境 | 前置无值、真 0、1、123、100000 lux。只写 prox 时 ALS 未就绪。先近再远同一轮询窗口内两条均可见。V2 失效后 copy 为空。后置独变不改前置值或时间 |
| 模式 | 未设置、1→2、2→0→2、临时 3、延迟中取消、停流后同态恢复。断言 `0x440 & 0x400 = 0x400`，主动路径取 bit 6 为 1，远态两个结果均 0。覆盖服务重置时没有同步回调互等 |
| 计步 | 宿主构造全零缓冲后填 tag 4、长度 64、count 123、首末差 3000000/250000 µs。设事件秒 100，在常规分支得到末步 99.75、首步 97 加相同墙钟偏移。错长度 63、65 拒绝。记录模拟不得进入系统历史 |
| 手势 | 宿主核对 tag 6 长度 24，长度 26、空包和非白名单类型拒绝。验证 single-shot 重订阅、抬手首值去重、翻面负例和进程重启不重放 |
| 文件服务 | 在 `test-adsp-fastrpc-probe.py` 的 `rv` 上组 3 入 0 出，验证成功覆盖、旧目标不变的失败路径、未关闭写者、短主参数、缺终止符、提前 NUL、目录越界、符号链接、只读树、并发串行顺序和同目录重读 |

### 9.2 真机记录格式与故障定位

仅在后续设备阶段按[真机手册](device-test-playbook.md)执行。复用已验证单份 Data 配置，先记录 `json.lst` 来源、开关、版本、启动时间、服务端点和输入服务注册顺序。每批最多三轮，每轮只改一个变量。原始传感器数据和健康记录留在本地忽略目录，文档只记脱敏统计。

现有 [ssc-accel-snapshot.c](../../hackios-xnu-kernel/tools/ssc-accel-snapshot.c) 支持 `ssc-motion-snapshot --timing 12` 和 `ssc-motion-snapshot --gyro --timing 12`，分别要求对应诊断参数和 root。每次读最新样本，间隔 50 ms，最多 300 次尝试。它适合确认 V2 的两个时钟，不能测 50 或 100 Hz 的完整送达率。高频测试应扩展同一工具读取 ring 并按序号导出。

| 层 | 记录字段 | 失败时先查 |
|---|---|---|
| SSC | generation、dtype、SUID 数量与本地索引、txn、动作、请求率、响应三元组、物理配置、消息号、首末 ticks | 先查 registry 单份及 ADSP 上线。只有 `count=0` 查后续更新。`err=0` 仍需查响应及样本 |
| 驱动 | 每流序号、AP 时间、有效位、去重和溢出、配置代次、最后有效样本 | 若原始数据存在但输出空，查诊断开关、权限、端点有效性、来源和首样本条件 |
| HID | kind、page/usage、实际模式、间隔、回调顺序、父子事件时间、派发结果、copy 类型 | 服务未打开查队列和属性，打开无数据查目标位、事件字段和有效期。记录 `10004003`、HID reset 和守护进程重启 |
| 消费者 | 应用可用标记、权限、回调样本及时间、模式和实际界面行为 | 按两域属性、能力位、驱动插件、系统策略顺序排查。独立观察器 copy 为空时另核实系统异步事件 |

### 9.3 原场景验收

1. 六面静置并在三个轴分别做已知正负 90° 转动。记录原始值、转换值、回调值和转角积分，结果必须能解释符号及量纲。分开记录 `CMMotionManager` 三路可用性和 `deviceMotion`，后者检查静止重力、线性加速度近零和旋转时姿态连续。每档报告样本率、最大批量、丢样、分位延迟及原厂同条件偏差。
2. 在支持双向横屏的应用内关闭旋转锁，按竖、左横、竖、右横、平放、翻面操作，再打开旋转锁重复。传感器事件应继续变化，界面遵从应用支持方向及锁定状态。不要要求应用支持倒立或平放界面。检查冷启动、应用切换、重启 input26 后首次方向及系统浮层。
3. 在无明显磁干扰处比较同地点原厂和 K90 磁场三轴、静止均值、水平旋转一圈、倾斜后航向与回到起点的差。分别记录 `CMMagnetometerData`、`CMDeviceMotion.magneticField`、`CLHeading.magneticHeading` 与精度标记。权限不足和未校准各自单列。
4. 按 §5.6 做明暗往返和前后独立遮挡。要求非零 lux 可读、自动开关行为正确，面板响应方向和恢复符合原厂策略。若只有亮度请求变化，转显示专题跟踪发送链路。
5. 接近先测桌面被动遮挡，再测系统听筒通话贴耳、移开、切免提、回听筒及结束通话。记录每次检测模式、掩码、背光和触摸。要求贴耳抑制触摸、移开恢复、结束后不残留近态。免提行为按系统策略和实际模式判读。重订阅时分别从近、远两态开始。
6. 计步以手工计数的连续步行段、静止、间歇和重复时间窗查询对照。抬手按 §6.4 的正负例记录，另测系统开关关闭及长时间锁屏。单独比较基线和各候选的唤醒次数、活动流、耗电与恢复，防止后台高频持续运行。
7. 未有测量依据的绝对角度误差、反应时限与步数精度先报告原厂对照分布，再制定量产阈值。任一项只有日志、没有对应用户行为时保留待确认。发现整屏反复亮暗、GPU 拒绝提交或系统进程反复重启，按真机手册立即收尾。

## 10. 分阶段任务与退出条件

| 批次 | 文件与动作 | 退出条件与回退 |
|---|---|---|
| A 环境基线 | 先只改近态位、重发、环境 V2 及边沿，仍常订阅 | 先过前置字段和队列回归，再测主动与被动。失败回退 input26，保留 V1 |
| B SSC 批次 | 先加只读 ring 和时间工具，再接全量配置、动态 lookup、重连 | 诊断和浮层继续可用。测出批次时钟、序号缺口及改速响应。失败关扩展回基线 |
| C 运动和旋转 | 先交付原始 accel、gyro，方向服务单独实验 | 原始服务打开、连续样本、`ReportInterval` 和 `CMMotionManager` accel/gyro 回调已通过。`CMDeviceMotion`、自动旋转和方向服务仍待验证；接口失败时隔离方向，保留原始流 |
| D 磁力计及接近停流 | 磁场、停流和后置选择分轮，各自只开一个实验项 | 单项按 §9.3 验收。停流无新样本回常订阅，后置抢占前置则撤后置 |
| E 校准写回 | 隔离 Data 副本应用 §7，记录临时文件到目标的完整结果 | 重启后读回、无重复清单、已有 SSC 数据不退化。失败恢复 Data 和补丁前载荷 |
| F 计步与抬手 | 先加实验读取和离线解析，再独立验证两个 vendor 服务 | 报告格式、原生控制、权限、锁屏供电与用户结果均通过后逐项开放。失败保留采集记录并关闭对应服务 |

## 11. 可复核的静态检查

从工作区根目录运行。`dsc.py` 使用 23G90 的分片缓存。先核对镜像和命令目标，跨版本重新做字符串、常量、调用点和字段验证。独立 Mach-O 只读取指定段。无需启动目标程序。 核对发行二进制 UUID，`locationd` 为 `2F14E160-8804-3EA2-AE9B-EA79A22ACBFE`，`backboardd` 为 `324BEBF7-3BC3-3EDC-9899-0289730145CE`。

本次用独立的字节布局计算复核了四个命令值、六档 binary32 和 184 B 记录步长。另从实际二进制读取六组 HID pair、计步跳转表与两个 visitor 槽、13 项接近模式表。复核范围止于静态布局与控制流。尚待构建的代码需按 §9.1 再做双端编译断言。

```sh
kernel=hackios-xnu-kernel
rootfs=hackios-xnu-userland/ios26/rootfs
dsc=$kernel/tools/dsc/dsc.py
python3 "$dsc" info
python3 "$dsc" refs CoreMotion 0x19c9addd8 0x19c9addf8 0x19c9adf10 0x19c9b02a8 0x19c9b0be0
python3 "$dsc" disasm 0x19c862028 --count 44
python3 "$dsc" disasm 0x19c8625bc --count 23
python3 "$dsc" disasm 0x19c6436fc --count 18
python3 "$dsc" disasm 0x19c987c40 --count 48
python3 "$dsc" read 0x19c9af908 72
python3 "$dsc" disasm 0x19c64b534 --count 5
python3 "$dsc" disasm 0x1e26aeff8 --count 17
dyld_info -uuid "$rootfs/usr/libexec/locationd" "$rootfs/usr/libexec/backboardd"
objdump -d --start-address=0x10040bde0 --stop-address=0x10040be34 "$rootfs/usr/libexec/locationd"
objdump -d --start-address=0x100014158 --stop-address=0x100014180 "$rootfs/usr/libexec/locationd"
objdump -d --start-address=0x100097dfc --stop-address=0x100097e84 "$rootfs/usr/libexec/locationd"
objdump -d --start-address=0x1000214b4 --stop-address=0x100021544 "$rootfs/usr/libexec/backboardd"
dyld_info -fixups "$rootfs/usr/libexec/locationd" | rg -F --max-count 2 -e '0x1024A0350 ' -e '0x1024A0928 '
```

- `locationd` 的 `__TEXT` 首址 `0x100000000`，文件偏移 0。按 `LC_SEGMENT_64` 的 `fileoff + VA - vmaddr` 映射。读计步字段用带引号的 `{CLStepCountEntry="timestamp"`，核对方法编码和写入指令。读跳转表第 4 项用 `0x147b4 + 3×4`，按有符号小端整数相加。`__auth_stubs` 每项 16 B，按 `adrp+add` 求绑定槽，再与 `objdump --macho --bind` 核对。
- `backboardd` 的 `BKHIDUIDiscreteProximityServiceWrapper` 方法表在 `0x1000c20d8`，`BKHIDProximityEventProcessor` 在 `0x1000c1cb8`。读取相对方法条目时以每个 int32 字段自己的地址为基址。核对 selector、实现地址、常量表和实际按位与。用 `objdump -d --start-address=0x1000214b4 --stop-address=0x100021544` 加上对应文件路径复查。
- 当前版本可直接做字段和分支静态判定。运行时能力值、系统偏好、固件实际选择、时钟比例、传感器轴向、真实压力或姿态来源、插件成功及用户场景仍需对应实测。

## 12. 实施补丁清单

下列条目按依赖排序。相邻接口、调用者和测试一起交付，每一批结束时核对真实产物与 §10 的退出条件。

1. 保存旧 ioctl 值、环境首样本、诊断读取、浮层及 S31 回归基线。核对 Data 清单和固件目录。建立 §9.2 的计数与时刻记录。
2. `create_prox_event` 修改掩码。`service_set_property` 保存模式序列。`poll_environment` 和 `service_copy_event` 统一有效性与重发。先保留 514 常开。
3. 两端同步新增环境 V2、边沿缓存和读取降级。用单独通道时间覆盖所有更新入口。验证前后端任意一端为旧版时仍能收到前置和接近。
4. 扩展现有 `ssc_motion_stream`，保留 V2 快照和原始状态，新增批次读取。完成同包多样本、端点切换、序号回绕和时基统计。
5. 加统一配置、属性查询、在途响应和停流恢复。检查 `sensors_ssc_tick`、`ssc_run_request`、SUID 回调、gyro 两处门控和 `ssc_qrtr_rx` 的提交代次。
6. 拆分用户态传感器编译单元和内核 include，同步调整构建清单、依赖、宿主桩。确保旧触摸、按键和 reset 顺序没有变化。
7. 接入三轴服务、位置属性和间隔，先验证 accel/gyro 的消费者路径。方向服务按 §5.5 单独验证 provider、控制查询和子事件。输出六面表与转角积分，再决定轴变换。
8. 单独开启磁力计、接近反向停流、后置及防频闪候选，分别记录降级条件。未通过的实验保持隔离。
9. 独立交付 ext 33 和 VFS 补丁。完成同目录替换与冷启动读回后再评估校准收益。
10. 计步与抬手各自产出 SSC 字段表、宿主报告回放、系统请求、实际行为与功耗记录。按 §6 的停止条件控制发布范围。
11. 复核版本组合、日常开关与测试配置，更新 P14 验收记录。仅在实际场景与旧功能回归均通过后更新完成状态。
