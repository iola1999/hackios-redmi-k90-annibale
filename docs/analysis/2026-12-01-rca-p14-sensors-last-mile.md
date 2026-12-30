# P14 GPS 与运动/环境传感器根因排查（2026-12-01）

跟进：docs/backlog/platform.md P14。日期：2026-12-01。适用版本：分支 k90-port 当前工作树。分析范围：静态源码与既有真机记录复核。详细出处见 `out/rca-2026-12-01/g28/notes.md` P14 节。

## 1. 结论

input26 为前置接近传感器发布 HID 用途 `0xff00/8` 和数值型 `Placement=1`。前者用于匹配服务，后者用于 backboardd 创建顶部接近传感器的控制对象。trio3 中，backboardd 已创建接近传感器控制对象，设置检测模式并收到了远离事件。实际通话时遮挡息屏仍待现场验证。

内核诊断现已能读取真实加速度与陀螺仪样本。静置结果和已知单位见第 14、17 节。原生应用的运动事件交付仍待验证。

## 2. 现象与已有记录

- ADSP sensors PD 已走到 attach、register、init2 成功，s2s 轮加速度计样本进内核并合成约 9.79 m/s²。
- 当时 input26 发布的 proximity usage 为 5，backboardd 的通话息屏匹配字典指定 8。方向与自动亮度还需验证各自的输入。
- registry 写回因 `frename ext 33` 返回 ENOSYS 而不能落盘。
- GPS 部分受无卫星、无插卡环境限制，本轮不扩展到卫星与插卡环境验收。

## 3. 根因与证据链（已确认）

- 内核 SSC 只查找 ambient_light、proximity、registry、accel；accel 样本换算成 milli-m/s² 后只存 `ssc_accel_milli[3]` 静态变量，未进公开样本结构（`annibale_sensors_ssc.inc:1-17`、`55-64`）。
- input26 `annibale_sensor_sample` 只有 ALS 与 proximity 字段；服务注册只有触摸、按键、proximity、ALS，没有 accel/gyro（`input26_service.c:101-124`、`534-624`、`626-686`）。
- iOS 匹配链要求 accel 的 DeviceUsagePairs 含 `{0xff00,3}` 且 Built-In=true，gyro 为 `{0xff00,9}`；系统只查 DeviceUsagePairs，不查 PrimaryUsage。
- accel 事件 type 13 的字段 `0xd0000/1/2` 为 XYZ、`0xd0003` 非 shake 为 0；gyro 为 type 20 字段 `0x140000/1/2`；均为 16.16 定点。
- 修订前 input26 的 prox 注册值为 `0xff00/5`。backboardd 的 `_proximityServiceWrapper` 与 iPhone18,3 设备树均要求 `0xff00/8`。当前注册值见第 9 节。
- ALS `0xff00/4` 主路径正确。
- 原生内核 ALS copyEvent 显式写 `0xC000B`，`0xC000A` 是另一浮点派生量；旧 input26 将照度写入 `0xC000A` 并另调 IOHIDEventCreateAmbientLightSensorEvent。字段修复见第 18 节，系统自动亮度响应待验。
- registry 写回卡在 apps_std `frename`（method 31/ext 33）ENOSYS；内核当前只支持 ext 31 与 36（`annibale_adsp_apps_std.inc:57-60`、`779-786`）。

## 4. 推测

主根因在最后一跳：样本虽到内核，但未通过 input26 虚拟 HID 进入 CoreMotion、backboardd 与 CoreBrightness，方向与自动亮度因此无输入。高通 SSC 输出可能已在 ADSP 内部分校准并完成坐标变换，也可能仍需 orient 组在 AP 侧转换；先核对原版设备静止时的三轴输出单位，再用 K90 的多个已知物理姿态验证轴映射。当前 SSC 加速度订阅为 5 Hz，样本时间戳在主核接收后获取。23G90 的 CoreMotion 入口读取 type 13 的 XYZ 和事件时间，并排除 shake；该入口未做单位换算。不能从 16.16 字段格式推断单位，也未确认 5 Hz 足以驱动方向更新。

## 5. 已排除的原因

- ADSP 加速度样本未进入内核：已排除，s2s 轮已有约 9.79 m/s² 样本。
- ALS usage 主路径错误：已排除，`0xff00/4` 主路径正确。
- 修订前可以注册 proximity 虚拟服务，但注册的用途值与消费者所查值不同。

## 6. 修复方向

接近服务的用途和顶部位置已有实现，见第 9 节。运动传感器仍需公开内核样本并注册对应的 input26 HID 服务，按原生契约核对事件字段、16.16 定点、ReportInterval 与批量语义。ALS 需先确定系统读取的 lux 字段。registry 的重命名和重启持久化单独验收，现行内核的文件写入修复见第 11 节。

## 7. 缺口与所需条件

- gyro 的 SUID、订阅、解码、样本结构与 HID 服务全缺。
- accel 公开队列、时间戳、批量事件语义与陀螺同步缺失。
- ALS lux 最终消费字段与编码未确定。
- SUID 归属（GLS6151、vl53l8、ultrasound prox 区分）未确认。
- `frename` 实现后的原子性未验证。

## 8. 轮次与产物

实现后一轮真机验收：内核实现 frename 与公开 accel 样本，input26 注册 `0xff00/3` accel（接受 ReportInterval/Shake）、prox 改 usage 8；判据包括 missing accel HID service plugin 清零、type 13 到达、ReportInterval 写入可达、静止水平/竖直核对重力轴向、registry `ext 33 ENOSYS` 清零与 persist 文件出现。ALS 字段修正后另测自动亮度；不出声不振动。产物为 `out/rca-2026-12-01/g28/notes.md` P14 节与本文档。复核记录：`input26_service.c:684` prox_service 注册行与 `HID_PAGE_APPLE_VENDOR 0xff00` 常量核对一致；`annibale_adsp_apps_std.inc:779-786` ext 分支仅覆盖有限集核对一致。

## 9. 接近传感器注册修复（12 月 2 日）

23G90 的 backboardd 中，`_proximityServiceWrapper` 使用的两个 NSNumber 位于 `0x10010fa88` 和 `0x10010faa0`。从实际 Mach-O 读出两个对象的数据分别为 65280 和 8。此匹配使用 DeviceUsagePage 与 DeviceUsage。[iOS HID 服务契约](2026-11-30-ro-sensor-hid-contract.md)

用宿主进程调用 input26 的生产注册入口，在传给 HID 服务创建函数时读取 CoreFoundation 字典。两次构建的 DeviceUsagePairs 分别为 `{65280,5}` 和 `{65280,8}`，PrimaryUsage 同步由 5 改为 8。新程序已通过 arm64e 编译与服务签名检查。内核 SSC 宿主测试覆盖近、远两种输入，执行成功。

在修订前的 sdp1 桌面，三个 EventSystem 客户端用 `IOHIDServiceClientConformsTo` 查询 Annibale proximity sensor，均只匹配用途 5。原始记录为 `out/fix-1202-device/before/hidcheck.txt`。

接近样本继续来自 `/dev/annibale-sensors`，输入服务派发 type 14 事件，near 时检测掩码为 `0x41`，far 时为 0。物理遮挡事件和实际通话息屏需要有对应的传感器输入及通话场景。

### 用途匹配之后的顶部位置检查

p14fix1 只改 usage 时，backboardd 发现接近服务后先打印 `ignoring discrete prox service … not top placement`，接着向 NSNull 发送 `applyUIMode:` 并退出，造成界面重启。两条日志出自同一线程，相隔约 0.30 ms。原始记录在 `kernel-12377-sdp1-p14fix1/run/s005.log`。

23G90 的 backboardd 在 `0x10006b89c` 取名为 Placement 的服务属性，`0x10006b8b4` 在缺少属性时进入上述忽略分支，`0x10006b8c0` 要求数值等于 1。满足条件后程序打印 `discrete prox service … top placement` 并按 NeedsHostState 选择控制对象。V57 的接近驱动发布相同的顶部位置值。[原生接近服务属性](2026-11-30-ro-sensor-kernel-services.md)

input26 在创建该服务时增加数值型 Placement=1。新增的[服务注册测试](../../hackios-xnu-userland/tools/tests/test-input26-proximity.py)使用生产注册入口核对用途和位置。缺少任一条件都会使测试失败。

### 修订后的真机结果

trio3 的 `run/s005.log` 中，backboardd 报告 `discrete prox service … top placement`，随后实例化 `BKHIDUIDiscreteProximityServiceWrapper`，向服务设置 passive 模式。input26 收到 DetectionMode=1，发送 near=0，backboardd 记录同一发送者的 `Proximity [-]`。

复用修订前的同一查询程序，三个 EventSystem 客户端均由“匹配 5”变为“匹配 8”。独立查询进程调用 copyEvent 返回空；本轮的事件消费依据是 backboardd 收到的异步事件。前后查询在 `out/fix-1202-device/before/hidcheck.txt` 和 `out/fix-1202-device/trio3/hid.txt`。本轮没有拨打电话、遮挡传感器或注入接近样本。

## 10. 静默旋转候选中的启动异常

静默对照与旋转候选使用同一份 input26。对照的 backboardd 接受顶部接近服务。候选首次启动时，backboardd 先报 `not top placement`，同一线程在 0.372 ms 后因向 NSNull 发送 `applyUIMode:` 退出。第二个 backboardd 进程接受顶部服务。首次异常早于离屏探针执行；服务属性在异常启动首次读取时的值和类型仍待采集。

后续诊断只替换 input26，记录发布前和首次复制均为 `CFNumber(1)`，backboardd 也接受顶部位置。该轮随后提前返回启动菜单，未捕获 `not top placement`、`applyUIMode:` 或双 PID。末次快照有 MPSS `dlw_open failed`，与 C4 开启组相同；本轮没有开启 C4。两次提前回菜单的直接复位原因尚未确定，未执行离屏或横竖屏检查。

12 月 6 日在 v0.2.6 菜单核验后恢复日常内核时，首个 backboardd 拒绝了接近服务的顶部位置。同一线程在 0.326 ms 后因 `-[NSNull applyUIMode:]` 异常退出。随后 backboardd 与 SpringBoard 均换了进程。SpringBoard 原进程在 backboardd 异常后仍有绘制记录，本轮未取得其独立退出原因。保护程序退出到 loader，再用相同载荷启动后回到桌面。该故障发生在菜单修复候选上机前。本轮没有记录异常时消费者首次读到的 Placement 值或类型。

## 11. SSC 三轴只读短测

候选用已通过宿主权限和 ABI 测试的诊断接口，以 root 在固定姿态读取。短测窗口取得 0/12 个样本。内核的 accel SUID 查询返回成功，但收到的 SUID 列表为空；该窗口未见后续有效更新。ADSP 传感器进程的 attach、listener 注册和 `init2` 均成功，随后读到 LSM6DSV 配置。开机后约 73 秒的快照未见有效 SUID、订阅或样本；历史 s2s 轮收到过后续更新。候选读取的 `parsed_file_list.csv` 为 253,877 字节，历史留存文件为 19,529 字节。后续在 G27 开机中只读统计了同名文件：253,877 字节，4,745 行，其中 365 行各不相同；13 个等长块的 SHA-256 均与历史文件一致，无余字节。原短测轮缺少可比的 Data 卷标识，无法回溯其文件内容。文件重复与 SUID 缺失的因果仍待隔离对照。样本序号、时间与单位未获真机验收。本轮未执行六面采样或发布 HID。

内核 `8e5f0cbd` 修复了[文件代理](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_adsp_apps_std.inc)对 `w` 句柄按文件末尾写入的问题。宿主经生产 RPC 分派交错打开两个 `w` 句柄，各从偏移 0 写入 4 字节。旧实现留下 8 字节，改按句柄位置写入后留下 4 字节。追加模式及 `w` 的短写重试也通过宿主检查。

设备端仍缺 CSV 的打开模式、写入序列及当轮 Data 卷身份。13 份重复内容的生成过程和 SSC 返回空 SUID 的原因尚未确定。

## 12. 12 月 5 日的原厂样本与 HackiOS registry 对照

原厂 Android 锁屏期间，SensorService 的两次快照均记录到 LSM6DSV 加速度和陀螺仪事件。加速度缓存 50 个样本，事件间隔中位数 102.537 ms。陀螺仪缓存 10 个样本，间隔中位数 205.074 ms。两个接近传感器句柄均未被订阅。[原厂读数](../../out/p5-p14-android.pao1bj5m/RESULTS.md)

HackiOS 本次 `/private/var` 挂载在 `/dev/disk1s2`。Data 卷上的 `parsed_file_list.csv` 共 253,877 字节、4,745 行。按原厂文件长度 19,529 字节分割后，13 个块各自与原厂 365 行文件逐字节一致。原厂完整文件的 SHA-256 为 `7995a9925eabcc3d156b9ae87d458569201b782eec736407b0792f91224d66a9`。[Data 卷对照](../../out/p5-board-device.dqj29tkv/persist-csv.json)

SSC 读取配置时，能同时辨认打开序号及组名的 140 条记录，全部与原厂清单循环顺序相符。短测快照已经进入第 5 遍。同期 `ambient_light`、`proximity`、`registry` 和 `accel` 均返回空 SUID。需要在同一输入下观察加载结束后的 SUID，才能判定重复读取对样本交付的影响。[读取顺序](../../out/p14-registry-audit.aQap5pvA/registry-order.json)

内核 `55e49efb` 只接收当前 SNS_CLIENT 端点的事件，接近数据还需匹配本次订阅的 SUID。开启 `sensors_accel_diag=1` 后，特权读取工具可以查看当前服务接受的三轴读数、样本序号及 AP 接收时间。服务离线或替换后，首次新样本到来前返回 `EAGAIN`。宿主已验证错端点、错 SUID、服务切换和权限条件，ARM64 整核链接成功。[读取工具](../../hackios-xnu-kernel/tools/ssc-accel-snapshot.c)

## 13. 重复清单的隔离对照与正常启动复验

A/B 使用同一诊断内核、同一份 ramdisk，在同一 Data 卷读取两份隔离样本。两个启动参数只差文件选择。驱动在打开时分别报告加载 253,877 和 19,529 字节；两个有效对照均从成功打开样本开始计入。早先放在临时目录的一组在重启后没有打开文件，未纳入对照。[对照摘要](../../out/p14-ab-persistent.d8lmqnpk/arms.json)

| 启动输入 | 45 秒窗口 | 140 秒窗口 | 300 秒窗口 |
|---|---:|---:|---:|
| A：13 份重复清单 | 0/12 | 0/12 | 0/12 |
| B：单份原厂清单 | 12/12 | 12/12 | 12/12 |

单元格按不同序号的三轴样本数计。B 还收到了 `registry`、`accel`、`ambient_light` 和 `proximity` 的非空 SUID。重复清单导致本机在所测五分钟内拿不到加速度样本。[A 组末次读取](../../out/p14-persistent-1.zfypsqwb/sample-300.txt) · [B 组末次读取](../../out/p14-persistent-2.7212rolf/sample-300.txt)

在 B 组运行期间核对正式文件仍由 13 个原厂块组成，再以同卷原子交换恢复为单份。原文件保存在同目录 `parsed_file_list.csv.p14-restore-1205`，保留原 inode、权限与内容。随后使用原始诊断内核重新启动，按正式路径读到 19,529 字节，取得 12 个不同序号的样本。ALS 和接近都收到状态为 3 的事件，静置读数分别为 0 lux 和远离。姿态映射、光照和遮挡变化、原生应用消费仍待验证。[正式路径读数](../../out/p14-repaired-device.v5hczgf6/samples.txt) · [服务状态](../../out/p14-repaired-device.v5hczgf6/summary-signals.json)

在修复后的普通启动中，另用只读客户端尝试枚举加速度服务。该进程读取两个 mobile 用户偏好域均未观察到 `IMULocationID`，服务列表返回不可用，监听事件前就以状态 3 退出。此结果尚不能判定原版 CoreMotion 的服务匹配或 type 13 事件交付。12 个真实样本来自同一未知姿态，轴向与符号仍需要已标记姿态的对照。[客户端读数](../../out/p14-motion-device.xwtcw4xg/motion.log)

## 14. 陀螺仪订阅与静置读数

内核 `b60e2560` 在启用 `sensors_gyro_diag=1` 后查询 `gyro` 的 SUID，收到有效标识后请求 5 Hz 三轴数据。快照通过 `ANNIBALE_SENSORS_GET_GYRO_V1` 提供 SSC 坐标系的角速度（mrad/s）、样本序号、SSC 状态和 AP 接收时间。服务撤销或更换后须取得新样本才能读出。加速度诊断保留原 ioctl 编号及结构布局。两类流共用原有 APSS 投递设置，休眠功耗和非唤醒投递仍待验证。[驱动实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors_ssc.inc)

真机使用修复后的正式 Data 清单。`gyro` 首轮标识列表为空，后续更新有一个标识，并收到物理配置和带状态的事件。在手机静置时运行 `ssc-motion-snapshot --gyro 12`，读到 12 个不同序号（81–129），状态均为 3，三轴读数在 −1 至 1 mrad/s 之间。同次启动的加速度回归也读到 12 个不同序号（143–179）。这些读数验证了查找、订阅、解析和读取链路，转动时的轴向、比例和 CoreMotion 交付仍待验收。[陀螺仪读数](../../out/p14-gyro-device.buhd6nr0/gyro.txt) · [加速度读数](../../out/p14-gyro-device.buhd6nr0/accel.txt)

## 15. SSC 查询和订阅的发送恢复

ADSP 尚未提供足够的 GLINK 接收空间时，QRTR 发送可返回 `EAGAIN`。旧驱动在调用发送接口前就清除了待办标记。宿主在陀螺仪的 SUID 查询中返回一次 `EAGAIN` 后恢复传输，旧实现始终缺少该次查询；在配置请求中返回一次 `ENOMEM` 也会丢失订阅机会。

驱动按传感器分别记录待发送的查询与配置，只在传输已接受请求或返回永久错误时结束该项。未发布数据包的临时错误留到下一次传感器线程轮询处理。SNS_CLIENT 重新上线时，即使节点和端口相同，也重新开始查询。上一次服务会话的发送结果不得清除本次待办。[发送与恢复实现](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors_ssc.inc)

宿主回归覆盖缺少接收空间后的单项重试、分配失败后恢复配置、端口复用期间的发送结果和永久错误停止重发。实际 QMI 应答与宿主模拟的本地发送结果分别判读。完整宿主检查 246 项成功，0 项跳过，ARM64 内核链接成功。[失败断言](../../out/p14-ssc-retry.MAzku7uD/old-assert.log) · [定向回归](../../out/p14-ssc-retry.MAzku7uD/after.log) · [完整复跑](../../out/p14-ssc-retry.MAzku7uD/host-full.log)

K90 真机沿用上一轮正式 Data 清单、启动参数和 ramdisk，载荷只替换内核。陀螺仪和加速度计均收到非空 SUID 与流配置，静置读取分别得到 12 个不同序号（155–178 和 205–242）。Wi-Fi 默认路由和 115200 蓝牙交接正常。本轮覆盖正常启动，GLINK 临时发送失败的恢复在宿主验证。[真机记录](../../out/p14-ssc-retry-device._ijo28ep/RESULTS.md)

## 16. 光感与接近传感器的首次事件

旧版 input26 在传感器尚无样本时就派发了远离事件。上轮真机的第 14 份启动快照已有 `near=0`，到第 25 份才看到 SSC 首次报告远离和 0 lux。原有接口共用一个时间戳，使用方无法区分哪个通道已采样。[修复前的事件顺序](../../out/p14-ssc-retry-device._ijo28ep/ambient-proximity-order.json)

内核新增只读快照，为前置环境光和接近读数分别记录 AP 接收时间。SSC 服务撤销或更换时，使来自该服务的读数失效。接近事件收到有效的零 ADC 原始值时也会覆盖旧值。input26 在启动时注册接近服务，收到各通道自己的首份样本后才派发相应事件。客户端通过 `copyEvent` 查询时也使用对应通道的值和时间。旧内核继续沿用原读取接口。[内核接口](../../hackios-xnu-kernel/xnu/files/bsd/sys/annibale_sensors.h) · [输入服务](../../hackios-xnu-userland/userland/src/services/input26_service.c)

K90 真机上，接近服务先收到检测模式 1。第 19 份快照首次记录 SSC 报告 0 lux 和远离，二者状态均为 3。第 20 份记录 input26 注册光感服务并派发这两项读数。只读快照也取得两个独立的非零接收时间和接近原始值 0。该轮覆盖开机静置时的首次派发。光照变化、遮挡与移开后的响应，以及系统客户端接收到的具体读数仍待验收。[真机事件顺序](../../out/p14-env-device.ryfzyaf_/chronology.json) · [传感器快照](../../out/p14-env-device.ryfzyaf_/env-snapshot.txt)

宿主回归覆盖通道独立更新、有效零值、SSC 重启、相同读数重新出现、类型匹配和旧内核读取。247 项成功，0 项跳过。ARM64 内核链接成功，启动用 ramdisk 的文件内容仅更新 input26。[宿主结果](../../out/p14-env.E0OsWIRT/host-full.log) · [内核构建](../../out/p14-env.E0OsWIRT/build-verification.json) · [ramdisk 核对](../../out/input26-ramdisk.7i6y2kcy/verified-i6kesjoz/verification.json)

## 17. LSM6DSV 安装方向与静置读数

原厂 ODM 的 `lsm6dsv_0_platform.orient` 与 persist 中同名组一致，依次为 `-x,-y,+z`。两处 `placement` 的 12 个数也一致，前三个为 0.1，其余全为 0。这些值不足以给出可逆的三轴旋转矩阵。[原厂 ODM 配置](../../out/fw-sensors/android-1129/odm-etc-sensors/config/sm8750_lsm6dsv_0.json) · [配置和数值复核](../../out/p14-public-motion.C98avEGp/units-and-orientation.json)

| 数据来源 | 对照方式 | X、Y、Z（m/s²） | 向量模长（m/s²） |
|---|---|---|---:|
| 原厂 Android | 两次服务缓存的首末值，原记录精度 0.01 | −0.11、8.20、5.38 | 9.8080 |
| HackiOS | 陀螺仪验证轮中 12 份加速度样本的均值 | −0.0993、8.1981、5.3908 | 9.8122 |

两个向量相差约 0.09°。仅对 HackiOS 这组结果再次应用 `-x,-y,+z`，与原厂向量的夹角会增至 113.4°。两次开机缺少共同的物理姿态标签。在姿态相同的前提下，这组数据支持 SSC 数值已经给出与原厂一致的 Y、Z 分量。X 接近零，无法据此校验 X 轴的正负和增益。[原厂缓存](../../out/p5-p14-android.pao1bj5m/observations.json) · [HackiOS 三轴记录](../../out/p14-gyro-device.buhd6nr0/accel.txt)

iPhone 竖直且屏幕面向持机人时，设备正 X 向右、正 Y 向顶部、正 Z 朝屏幕外。公开 API 的加速度单位为 g，角速度为 rad/s，正转遵循右手定则。本轮 HackiOS 的静止加速度模长约为 1.0006 g。[Apple 设备坐标图](https://developer.apple.com/documentation/coremotion/cmmotionmanager)

Android 文档给出屏幕朝上平放时约 +9.81 m/s² 的 Z 值。Apple 的历史 `UIAcceleration` 示例在相同放法下约为 −1 g。本机的原生 HID type 13 到 CoreMotion 的转换仍需用带姿态标签的读数验证。[Apple 平放示例](https://developer.apple.com/documentation/uikit/uiacceleration) · [Android 加速度计](https://developer.android.com/develop/sensors-and-location/sensors/sensors_motion)

加速度需将手机的六个面分别朝上，记录每次静止的主轴、符号与模长。陀螺仪这 12 个静止样本各分量介于 −1 至 1 mrad/s，只能核对近零输出。三轴正转方向和角速度尺度需记录已知方向与转角的运动。[陀螺仪样本](../../out/p14-gyro-device.buhd6nr0/gyro.txt)

普通前台测试应用使用公开的 `CMMotionManager` 订阅加速度和陀螺仪，记录可用状态、回调数量、时间和三轴读数。已通过 iPhoneOS SDK 编译和采样统计的宿主检查。当前主机无有效的 iOS 开发签名身份，也未发现可用的 K90 开发设备连接，尚无该应用的真机回调记录。[应用源码](../../out/p14-public-motion.C98avEGp/MotionCheck.m) · [构建与安装条件](../../out/p14-public-motion.C98avEGp/verification.json)

## 18. HID 环境光事件的照度单位

23G90 的 AppleSPUALSColorDriver 将 lux 写入浮点字段 `0xc000b`，字段 `0xc000a` 用于另一项派生量。input26 原先对 lux 左移 16 位，写入了后一个字段。在 macOS 的 IOKit 中用 123 lux 构造事件，旧代码的整数 level 为 123，浮点照度为 0，另一字段则为 8,060,928。上轮 K90 首次采样为 0 lux，无法用它检出该差异。[原生驱动字段](2026-11-30-ro-sensor-kernel-services.md) · [旧实现读回](../../out/p14-hid-delivery.5af7xo1w/als-result.json)

派发和客户端查询共用同一个构造函数。现在该函数将 lux 直接传给 `IOHIDEventSetFloatValue` 的照度字段。宿主使用实际 IOKit 事件读回 0、1、123 和 100,000 lux，同时核对整数 level、两个原始通道、采样时间和相邻字段。三个 input26 检查均成功，iPhoneOS arm64e 链接成功。K90 在明暗变化时的 CoreBrightness 读数与显示响应仍待测量。[字段回归](../../hackios-xnu-userland/tools/tests/test-input26-als-fields.py) · [测试结果](../../out/p14-hid-delivery.5af7xo1w/als-after.log)

## 19. 运动传感器的采样时间

SSC 在运动事件内携带时间戳，旧接口只记录主处理器接收样本的时刻。同一 QMI 消息中可以有多个事件，它们在传感器上的采样时间可能不同。诊断工具现在支持 `--timing`，同时输出原始 SSC ticks 和 AP 接收时间。缺失 SSC 时间戳时该列留空，有效值为零时输出 0。加速度与陀螺仪各自保留最近样本，原有接口和权限继续适用。[接口与读取工具](../../hackios-xnu-kernel/tools/ssc-accel-snapshot.c)

宿主测试覆盖一条 QMI 消息内的多份样本、服务重启、权限和旧格式。三次 K90 开机的留存日志含有效的三轴数据，均未保存可还原 SSC 时间戳的运动事件内容。Android 服务缓存有事件间隔，缺少对应的 SSC 时间。这些历史记录只能用于核对数据来源。[宿主回归](../../out/p14-hid-delivery.5af7xo1w/ssc-final.log) · [历史现场核对](../../out/p14-motion-timing.bXC3H4Jt/historical-data.json)

### 19.1 亮屏实测频率与接收时间（2026-12-30）

两次独立开机均保持六核、1800 MHz 上限和亮度 862。第 1～9 份快照之间均为 240.085 秒。两组均在驱动内统计收到的事件数、携带事件的报告数和成功读取的快照数。下表的读取间隔从最近一次更新内核快照算到成功读出，未计入传感器采样后至送达内核的时间。

| 通道 | 采样频率（Hz） | 常规样本 / 报告 | 批量样本 / 报告 | 每次读取距接收的平均时间，常规 → 批量（毫秒） |
|---|---:|---:|---:|---:|
| 加速度计 | 117.03 | 28,096 / 28,096 | 28,095 / 12,633 | 4.27 → 10.06 |
| 陀螺仪 | 117.03 | 28,096 / 28,096 | 28,095 / 12,536 | 4.26 → 9.97 |
| 磁力计 | 50.00 | 12,004 / 12,004 | 12,004 / 12,004 | 9.94 → 10.00 |

按各通道末次更新的 SSC 时间增量除以对应的接收时间增量，换算结果为 19.19988～19.20000 MHz。以常规配置的加速度计为例，两端相差 4,609,663,109 ticks、240,086,747 微秒。时间差用 64 位计算，约 19.2 ticks 对应 1 微秒。绝对时间的起点仍需独立校准。

[内核请求](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors_ssc.inc)中的加速度计、陀螺仪和磁力计频率分别是 5、5、10 Hz，硬件最后报告的配置为 120、120、50 Hz。[用户态读取线程](../../hackios-xnu-userland/userland/src/services/input26_sensor_reader.inc)每次处理后休眠 50 毫秒。两轮每路分别读到 4,385 和 4,394 份新快照，没有重复读取或时间戳倒序。应用请求的 HID 间隔会变化，系统还会使用加速度读数计算方向。

诊断组在连续采样请求的 [`sns_std_request.batching`](https://github.com/qualcomm/sensinghub/blob/32d44975332769f62cd6ce068a4a3add66f324e3/apis/proto/sns_std.proto#L71-L107) 中设置 20,000 微秒的交付周期，保持 [唤醒方式](https://github.com/qualcomm/sensinghub/blob/32d44975332769f62cd6ce068a4a3add66f324e3/apis/proto/sns_client.proto#L85-L111) 和采样率请求不变。三轴事件一次可合并 2～3 个。加速度计距接收已达 10 毫秒的读取占比从 0.02% 增至 50.89%。实测的样本总量、时间间隔和读取次数不足以保证交互延迟不变，常规盘沿用逐次交付。

原始读数见 `docs/progress/evidence/k90auto/perf-1230/mca/` 的 `kernel-12377-mca-cadence-sample3/assess/` 和 `kernel-12377-mca-batch20-sample1/assess/`。统一窗口复算见同目录的 `matrix-2.json`。

## 20. S31 与接近服务启动超时的根因和修复

反编译 23G90 `backboardd` 并核对两轮历史崩溃日志，确认 S31 与第 10 节的接近服务拒收同源。`x2-transfer/daily/device/run/s005.log` 在崩溃前记录 `HIDVS ID:11dc9dc000003 iohideventsystem_client_dispatch_virtual_service_copy_property:10004003`（`MACH_RCV_TIMED_OUT`），随后同一线程打印 `ignoring discrete prox service 11DC9DC000003 not top placement`。

`-[BKHIDUISensorServiceMatchingWrapper matcher:servicesDidMatch:]`（偏移 `0x19d08`）随后经 `bs_map:` 将 `nil` 转为 `NSNull` 放入包装器列表，调用 `_lock_applyUIMode:toWrappers:`（偏移 `0x19630`）时触发 `-[NSNull applyUIMode:]` 中止，带动 `SpringBoard` 重启。登记为 S31 的 `g28-scaler-results/control/device` 首次 `backboardd[38]` 中止调用栈相邻返回地址差同为 `0x6d8`。

这两轮日志还在每次延迟注册 ALS 服务前都出现持续约 460 ms 的 15 次连续 `10004003` 超时，每 33 ms 一次。根因在 `input26_service.c`：进程将 `IOHIDEventSystemClientScheduleWithDispatchQueue` 和 250 ms 传感器轮询定时器绑在同一条默认 QoS 串行队列上。首次收到环境光样本时，轮询回调在该队列内调用 `make_service_ext` 并循环休眠等待 `DeviceOpenedByEventSystem`，而设置 `opened` 的回调排队在同一串行队列后方，必然空等满 500 ms；开机高负载下，默认 QoS 队列叠加轮询阻塞使 `Placement` 属性查询超出约 33 ms 接收时限。

用户态 `707e95f` 将 HID 回调改为独立的 `QOS_CLASS_USER_INTERACTIVE` 串行队列，传感器轮询与 ALS 注册移至独立串行队列，并改用信号量在收到 `DeviceOpenedByEventSystem` 时立即唤醒 `make_service_ext`。新增宿主回归在修复前复现 `hid_qos=21` 与 512,255 µs 阻塞，修复后降为 `hid_qos=33` 与 40 µs，54 项用户态宿主测试全部通过。[HID 队列回归](../../hackios-xnu-userland/tools/tests/test-input26-hid-queue.py)

K90 单变量验证仅替换日常 ramdisk 中的 `/bin/input26-service`。全轮 29 份快照记录 0 次 `10004003` 超时、0 次 `not top placement`，首个 `backboardd[38]` 接受顶部接近服务，`DeviceOpenedByEventSystem` 在 `ALS service registered` 之前完成。随后执行唤醒、打开设置和返回桌面，`SpringBoard`、`backboardd`、`input26-service`、`bluetoothd`、`cameracaptured` PID 均保持不变，Wi-Fi、3 Mbaud 蓝牙（0 溢出）与 GPU 正常。S31 按原场景归档，P14 仍保留运动轴向、CoreMotion 消费与光照遮挡变化验收。[真机健康检查](../../out/p14-s31-hid-queue/daily/final-health.json)
