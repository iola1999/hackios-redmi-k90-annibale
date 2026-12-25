# K90 指纹（Touch ID）能力可行性与详细设计（2026-12-20）

[P15 外设待办](../backlog/platform.md) · [S33 密码链](../analysis/2026-12-19-s33-passcode-ratchet.md) · [批 16 的硬件边界](../progress/2026-11-27-batch16-results.md#6-批-16-只读定案与归档结论)

> 2026-12-25 补充：已用同版 OTA 的 `odm`/`vendor`/`modem`/`devcfg`/`keymaster` 分区补齐第 7.4 节原缺的厂商 HAL、TA、安全 SPI 归属与 `keymaster64` Gatekeeper 材料，并完成 iOS 26.6.2 锁屏两段式解锁握手、`BiometricKitXPCServer` 复用与只读根卷单文件 `bindfs` 部署核对，最新可行性结论、门槛分级与所需改造见[启用可行性与门槛评估](../analysis/2026-12-25-touchid-feasibility.md)。本文保留原始静态复核步骤与地址清单。

## 1. 能否从 Face ID 切到 Touch ID

**23G90 保留了选择 Touch ID 客户端的路径。K90 目前没有可供它调用的指纹服务。** 当前 loader 生成的设备树没有发布 `pearl-sep`。移植时保留 iPhone18,3 身份，先核对两种设备各自的可用性判定。无需移除相机节点。

| 目标 | 复核结果 | 第一个验收条件 |
|---|---|---|
| 使用 Apple 原生 Mesa 与 SEP | ❌ 不可行。K90 缺少配套的 Apple 传感器和 Secure Enclave（SEP） | 原生硬件信任链沿用批 16 结论 |
| K90 屏下指纹硬件 | 🔍 已找到板级配置和原厂内核模块，尚未确认同版 HAL 调用顺序及安全服务 | 确认实际绑定、供电和中断归属，再确认厂商支持的隔离会话 |
| Level 1A，BiometricKit 直连 | 🔍 客户端、服务名和服务器调用位置已定位。尚未验证模块加载、真实录入或匹配 | 分开记录设备枚举、建立连接、后端就绪和真实操作。枚举成功只通过第一项 |
| Level 1B，设置与应用认证 | 🔍 设置能按指纹描述符构造设备。现有 ACM 对纯生物识别返回未满足 | 密码管理回归通过，录入授权可验证，系统能独立验证本次匹配 |
| Level 2，锁屏与钥匙串 | ✅ 2026-12-25 定目标做到锁屏指纹解锁，接受软件信任等级（无 SEP）。钥匙串 ACL 为后续 | 落地路径与软件信任边界见[可行性评估第 9 节](../analysis/2026-12-25-touchid-feasibility.md#9-锁屏指纹解锁的落地路径与软件信任边界)。仅有普通进程上报的匹配结果时保持关闭 |

建议先做第 7 节的同版材料核对。现阶段可以按本文复查平台判定与驱动调用。还无法给出可直接上机的电源时序、厂商录入协议或系统解锁配置。

### 1.1 版本和结论范围

- Apple 侧为 iOS 26.6.2（23G90，V57AP，arm64e）。下文的框架地址均为共享缓存未加运行时偏移的虚拟地址，主程序地址来自 rootfs 的 `/usr/libexec/biometrickitd`。
- K90 侧为内核 `4aae580f`、用户态 `e01ea0a` 及复核时的工作树。S33 的内核文件、测试和任务列表含未提交改动。已发布镜像、工作树、旧测试轮分开判断。
- Android 侧分三组材料。仓库有板级 FDT 和 DTBO，备份 `vendor_boot_a.img` 的版本字符串为 `OS3.0.24.0.WPKCNXM`，另有 `OS3.0.303.0.WPKCNXM` OTA 的 `vendor_dlkm.img`。跨版本只对照属性和调用关系，不能由这两份镜像拼出一套可运行的驱动与固件。
- 本次只读检查源码、磁盘镜像和已有测试记录。未加载模块，未调用安全服务，未读写设备寄存器或采集指纹。第 6 至 8 节写的是后续方案。

## 2. K90 应该对照哪个驱动

### 2.1 板级节点优先于 SoC 通用节点

[板级设备树](../analysis/data/annibale.fdt) 的 `/soc/xiaomi_fingerprint` 和 [DTBO](../analysis/data/annibale-dtbo.dtb) 的 `/fragment@51/__overlay__/xiaomi_fingerprint` 都有 `xiaomi,xiaomi-fp` 配置。原厂 `modules.alias` 将该 compatible 关联到 `mi_fp`，`modules.load` 包含 `mi_fp.ko`，`modules.dep` 列出 `panel_event_notifier.ko` 依赖。运行时绑定还需同版系统记录确认。

| [DTS](../analysis/data/annibale.dts.gz) 解压行号 | 读到的配置 | 对设计的约束 |
|---|---|---|
| 34310 | `status="ok"`，`xiaomi,vendor_names="P11_n2_431_132"`，`netlink-event=0x19` | 这是厂商配置标识。传感器料号、算法供应商和 TA 名称仍待确认 |
| 34312 | `xiaomi,gpio_irq` 和 `xiaomi,gpio_ipc` 都指向 TLMM 85，`intr2-enable`，`intr2-side-config="TIC"` | 同一根线有两种用途。必须先查 HAL 的模式选择和释放顺序 |
| 6528、34321 | `reset_high/low` 关联 GPIO111，`irq_default` 关联 GPIO85。节点没有 `reset-pin-enable` | pinctrl 定义只能说明具备这种配置。复位分支受独立属性控制 |
| 8484、8615、34317 | `fp_3v1_vreg-supply` 指向 L9B，`fp_3v3_vreg-supply` 指向 L16B。两路均声明 3100000 至 3300000 µV | 先根据板型确认选用哪一路，并核对其他消费者。禁止同时试开或按名字固定电压 |
| 34329 | `fp_1v8_vreg` 指向 `fingerprint_1v8_vdd`，固定 1800000 µV，由 GPIO164 高电平使能 | 独立记录供电所有权及初值。只释放本次持有的资源 |
| 34320、41759 | `sensor-loc=<0x1ef 0x716 0x294 0x7cb>`，`fingerprint-screen` 引用多块候选面板 | 先查坐标单位、方向、活动面板和触控事件来源，再确定屏下提示位置 |
| 31228、34345 | `qcom,qbt_handler` 列出 78、79、99。启用的 `xiaomi_wifi_gpio` 也引用 79，原厂加载表含 `xiaomi_wifi_gpio.ko` | 通用节点缺乏本板实际使用的依据。79 存在资源冲突风险，无法据此断言 K90 的 WLAN 使能脚就是 79 |

备份的 DTB 区共 4112752 字节，按 FDT 头逐项解析得到 8 个 blob。前 4 个含 `qcom,qbt-handler`，8 个均未命中 `xiaomi,xiaomi-fp`。同批 `dtbo_a.img` 中第 0 项长 505848 字节，与仓库 DTBO 逐字节相同。单独反编译首个基础 blob 会遗漏板级覆盖。

### 2.2 原厂 mi_fp.ko 的实际分工

备份的 vendor ramdisk 含 `lib/modules/mi_fp.ko`，SHA-256 前 16 位为 `fe0561260c03356a`。`modules.load.recovery` 第 250 行列出该模块，普通 `modules.load` 未列出。复核时应读取完整目录并同时检查普通与 recovery 加载表。

另一份本地材料为 `out/p13-ipa-vendor-dlkm/vendor_dlkm.img`，已与同目录 `verification.txt` 的分区 SHA-256 核对。模块大小 109720 字节，SHA-256 前 16 位为 `87fd4260937d1e11`。两版模块逐节比较，差异集中在 `.modinfo` 和 `.note.gnu.build-id`，`.text`、`.rodata` 和符号表一致。下表位置是函数内字节偏移，按 ELF 重定位还原引用。

| 入口 | 观察 | 实施含义 |
|---|---|---|
| `fp_probe+0x7c/+0x84` | 依次调用 `fp_power_config`、`fp_parse_dts`。解析失败走错误分支 | 资源描述不完整时停止探测 |
| `fp_parse_dts+0x84/+0x258` | 分别读 `xiaomi,gpio_irq`、`xiaomi,gpio_ipc` 并转换为 IRQ。偏移 `+0x218` 比较 `TIC` | 两个逻辑来源分别保存，按物理线互斥。未查明 TIC 通知路径前不申请另一根 GPIO |
| `fp_parse_dts+0x2dc` | 读取平台和硬件 ID。平台为 `0xb` 且 `10 × ((id >> 16) & 15) + (id & 15) == 1` 时取 `fp_3v1_vreg`，其余取 `fp_3v3_vreg`。随后单独取 `fp_1v8_vreg` | 条件仅适用于该版模块。缺少同版板型输入时不选默认电源 |
| `fp_parse_dts+0x394` | `reset-pin-enable` 缺失时从 `+0x3c0` 跳至 `+0x508`，跳过复位时间和两项状态查找 | 不能直接套用函数中的延时常量。需查同版 DT 和 HAL 是否另行复位 |
| `fp_ioctl+0x4e0`、`fp_power_on+0xac` | 用户态按电源名选择资源。稳压器分支使能并读回电压，在读到 3100000 µV 时另有调至 3300000 µV 的分支 | 单个驱动函数不能给出各路调用次序。先查原厂请求及调压条件，不据此直接改压 |
| `fp_ioctl+0x634`、`setup_ipc_irq+0x9c` | `request_threaded_irq` 的 flags 分别为 `0x2001`、`0x2002`，对应`IRQF_ONESHOT` 加上升沿或下降沿 | 一个时刻只能有一个拥有者。若 HAL 要切换，先屏蔽、排空旧事件、释放，再切换 |
| `fp_probe+0x1e8`、`fp_ultra_dev_register+0x84` | 存在 `xiaomi-fp`、`mifp_id` 和 `qbt_ipc` 设备创建路径 | 查明 HAL 实际打开的节点和操作顺序。保留 QBT IPC 线索 |
| `qbt_irq_report_event+0x48`、`fp_poll+0xb4`、`fp_read+0x2e4` | 事件队列写入值 3，可读掩码为 `0x41`，读取分支向调用方复制 4 字节 | IPC 通知只用于提示后端读取状态。禁止将事件值解释为匹配通过 |
| `fp_register_panel_notifier_work` | 查找 `fingerprint-screen` 和 `panel`，调用 `panel_event_notifier_register`。屏幕回调有 `fp_netlink_send` 路径 | 屏幕状态、触摸抬起和 IPC 分开处理，首轮只覆盖亮屏 |

模块的未定义符号中未见直接的 QSEE、QTEE 或 SPI 传输入口。模块名、IPC 设备名和中断只能定位控制与通知部分。真实采集、模板保护、算法执行位置以及上层服务仍需从匹配版本的用户态核实。

## 3. 23G90 如何选择 Touch ID

### 3.1 实际启动树

`hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc` 第 969 至 1008 行在 `arm-io` 下按条件构造 `isp`、`gic` 和 `uart0`，随后把生成的树交给 `boot_args`。`identity_v57.h` 中的 `pearl-camera` 和 `supports-pearl-motion-detection` 是属性。当前 loader 和内核定制源码未找到发布 `pearl-sep` 的路径。

`BiometricKit` 的 `_isFaceIDPlatform` 在 `0x1cb062ecc` 读取一次性初始化结果。`0x1cb084060` 加载 `IODeviceTree:/arm-io/pearl-sep`，`0x1cb084064` 调用 `IORegistryEntryFromPath`，得到非零句柄才在 `0x1cb084074` 写入真值。因此从当前源码预计结果为假，运行时 IORegistry 仍待核。原版 `DeviceTree.v57ap.bin` 中的同名字符串只描述原版设备。

### 3.2 MobileGestalt 的查询链

| 位置 | 已核实的行为 |
|---|---|
| `BiometricKit` 的 `0x1cb084024`、`0x1cb062b14` | `_isTouchIDPlatform` 进入 `_isTouchIDPlatformWithFailure`。`0x1cb062bc4` 经跳板调用 `MGGetBoolAnswer("touch-id")` 并缓存布尔结果 |
| `libMobileGestalt.dylib` 的 `0x1b22ef78c` | 导出 `MobileGestalt_get_touchIDCapability` 查询同一键。`MGGetBoolAnswer` 位于 `0x1b22a9bb0` |
| `0x1b22a9694`、`0x1b22a9984` | 查询先找直接键，未命中再处理带 `MGCopyAnswer` 前缀的键名。记录步长为 `0xa0`，键指针在起始处，处理函数指针在 `+8`。`0x1b22a9164` 还会查缓存 |
| `touch-id` 表项 `0x1f1e547b8` | 处理函数 `0x1b22c0604` 将 `0x1f1eaf760` 交给内部查询。`MobileGestalt_get_hasMesa` 在 `0x1b22e71e8` 使用同一键 |
| `HasMesa` 表项 `0x1f1e6beb8` | 处理函数 `0x1b22c9088` 使用 `IODeviceTree:/arm-io`，查找名称 `mesa`、属性 `name`。`0x1b22dde64` 在属性读取成功时返回真 |
| `DeviceMesaType` 表项 `0x1f1e5bc98` | `0x1b22c3530` 查找 `mesa` 的数值属性 `mesaType`。读不到且 `HasMesa` 为真时构造数值 0。这是单独的查询，不能据此指定 K90 的传感器类型 |

复核时用共享缓存 slide 信息解析指针。`0x1b22a9714` 到 `0x1b22a977c` 的键名处理为 `Base64(MD5("MGCopyAnswer" + 键名))` 取前 22 个字符。已用上述三个公开键名和 `mesa`、`name` 两个字面值逐项比对。这里仅用于定位系统查询表。

`0x1b22dde64` 虽然接收路径参数，内部在 `0x1b22ddea4` 创建的是 `IODeviceTree` 平面的递归迭代器。`MGIOKitHelper` 在 `0x1b22b2340` 取节点名，在 `0x1b22dc77c` 获取属性键列表，匹配后读取属性。仅凭传入的路径无法证明它只检查某个直接子节点。

**设计选择**　保留现有机型与相机配置。只有当实际后端及系统策略通过相应验证后，才评估在 `arm-io` 发布真实服务的 `mesa` 描述。`xnuloader/loader_01_base_log_dt.inc` 的 `dt_begin` 已写 `name`。先在隔离测试载荷中验证名称、属性可见性、冷启动缓存和服务可达性，不添加猜测的 `mesaType`。首轮驱动测试不改全局能力，不注入 MG 或框架函数。

### 3.3 枚举、连接与设置页是三个检查点

1. `+[BKDeviceManager availableDevicesWithFailure:]`（`0x1cb06264c`）分别检查 Touch ID 和 Pearl。`0x1cb06273c` 与 `0x1cb062780` 分别以类型 1、2 构造 `BKDeviceDescriptor`。两个检查独立执行，均有临时多用户会话限制。此处只能验收描述符。
2. `-[BiometricKitXPCClient init]`（`0x1cb066dcc`）先试 Touch ID，再试 Face ID，两者都不可用时传入类型 0。这个优先顺序只适用于该初始化路径。
3. `-[BiometricKitXPCClientConnection xpcConnection]`（`0x1cb05d460`）在 `0x1cb05d4c8` 读取设备类型。类型 1 取 `0x1f411d198` 即 `com.apple.biometrickitd`，类型 2 取 `0x1f411d1b8` 即 `com.apple.pearld`，随后调用 `initWithMachServiceName:options:`。指纹只登记前一个服务。
4. `-[PABSBiometrics init]`（`0x2688ac1b0`）在 `0x2688ac21c` 调用 `availableDevices`。类型 1 进入 `0x2688ac304`，调用 `deviceWithDescriptor:error:`，写入实例偏移 `+0x10`。`touchIDDevice` 在 `0x2688ad8a4` 读回该字段。类型 2 走偏移 `+8`。
5. `BiometricKitUI` 含 `BKUIFingerprintEnrollViewController`、`BKUIFingerPrintEnrollmentPhaseViewController` 和 `touch_ID_animation.ca`。教程还有 `SCAN_FINGER_HOME` 等按键提示。K90 需实测入口、提示位置、抬指和取消。屏下抬指只结束这次接触，不能生成 Home 键按下事件。

## 4. 服务端必须实现什么

### 4.1 宿主参数与模块边界

- `biometrickitd` 在 `0x100000b70` 附近遍历进程参数。遇到 `-module` 就取下一个参数的 `integerValue`，再查允许列表。默认数组 `0x100004258` 和允许数组 `0x100004270` 都引用 1、2、3。单模块参数是独立的两个参数 `-module` 和 `1`。重复提供该选项可追加索引。缺参或无效索引会清空选择并恢复默认列表。
- `0x100000f14` 打开按 `/usr/lib/libBKDM%lu.dylib` 格式生成的路径。`0x100000f2c`、`0x100000f40` 分别查找 `BKDMInitialize` 和 `BKDMTerminate`。`0x10000118c` 间接调用初始化入口，返回值 0 和 `0x13` 有不同处理，后者经过 `dlclose`。`0x100001604` 由宿主发出 `com.apple.BiometricKit.serverStarted`。该通知不能用作后端就绪判据。
- 对本机 23G90 共享缓存执行 `images --filter BKDM` 只列出 `/usr/lib/libBKDM2.dylib`。rootfs 的 `usr/lib` 未见独立的 `libBKDM1.dylib`，LaunchDaemons 中只见 Pearl 变体。Pearl 的 plist 没有显式模块参数，注册 `com.apple.pearld`，匹配 `ApplePearlSEPDriver`。`BKDMInitialize`（`0x2a2239b50`）在宿主进程内构造 listener、设置代理和队列并恢复监听。
- 选用索引 1 作为候选有加载器依据。客户端类型编号和宿主模块索引属于两套接口。尚未用同版 Touch ID 机型的模块和任务核对二者的原厂配对。独立库能否从只读系统的目标路径加载，也要单独验证。签名摘要、内核缓存字符串和 jetsam 条目都不足以证明加载成功。

### 4.2 原版服务器如何派发操作

`BiometricSupport` 的 `BiometricKitXPCExportedObject` 接收请求，`BiometricKitXPCServer` 管理队列。`startBioOperation:`（`0x2294f93d8`）按操作类型调用服务器方法。表中最后一列是基类的真实返回值，未给数值套用推测的错误名称。

| 操作 | 入口和调用位置 | 服务器应覆盖的方法 | 基类实现 |
|---|---|---|---|
| 录入 | `startEnrollOperation:` 在 `0x229506744` 查用户模板库，`0x229506754` 派发 | `performEnrollCommand:` | `0x229519ce8` 返回 `0x106` |
| 匹配 | `startMatchOperation:` 有身份列表和用户检查，`0x229507680` 查模板库，`0x229507690` 派发 | `performMatchCommand:` | `0x229519cf0` 返回 `0x106` |
| 在场检测 | `startPresenceDetectOperation:` 在 `0x2294f9970` 派发 | `performPresenceDetectCommand:` | `0x229519cf8` 返回 `0x106` |
| 取消 | `startBioOperation:` 的 `0x2294f9538`、`0x2294f9730` | `performCancelCommand` | `0x229519ce0` 返回 `0x106` |
| 继续录入、结束录入 | `enrollContinue:replyBlock:`、`completeEnrollment:replyBlock:` | `enrollContinue`、`completeEnrollmentWithClient:` | `0x22951a7e8` 返回 `0x2d`，`0x22951a840` 直接返回 0，没有持久化动作 |

基类提供工厂，但只替换三个工厂或给操作对象加 `start`、`cancel` 无法接到上述调用。候选模块应优先验证服务器子类。仅在基类状态字段不足时再派生操作类。

- `-[BiometricKitXPCServer init]` 在 `0x22950496c` 调用 `recover`。`checkCatacombForUser:`（`0x2294f3698`）涉及用户模板库加载、用户验证和模板清单同步。恢复失败时只能报告不可用，不能将读取失败解释为空库。
- `performGetIdentitiesListCommand:outBuffer:`、`performGetCatacombStateCommand:`、`performGetSKSLockStateCommand:outState:` 和 `performGetDeviceHardwareStateCommand:` 在基类也返回 `0x106`。先按实际调用次序列出初始化、查询、录入、匹配、删除各自触发的方法，再确定最小覆盖范围。还需核对模板库保存、保护配置、锁定记录和用户切换。
- `listener:shouldAcceptNewConnection:`（`0x229505068`）逐项调用 `valueForEntitlement:`。二进制包含按录入、匹配、身份管理等用途分开的权限。宿主自身权限不能推出客户端授权。保留检查，未授权客户端须被拒绝。
- `BiometricKitXPCExportedClientObject` 的 `enrollUpdate:`、`enrollResult:details:`、`matchResult:details:`、`statusMessage:details:` 是回调入口。Touch ID 对象类型、可选字段和错误语义须与对应客户端的读取分支成对核实。Pearl 的字段不能直接套用。

### 4.3 构建和启动

`hackios-xnu-userland/userland/` 下的构建流程有两条任务来源。`mkjobs.py` 的 `--rest` 分支按文件名去掉扩展名做子串过滤，`biometrickitd` 会同时拦住两个变体。该分支还移除 `KeepAlive` 和原始 `LaunchEvents`，仅恢复选定事件。显式任务分支则会移除 `_LimitLoadToDeviceTree`。单改 `DENY` 无法保留拟议的任务行为。

候选实现按下列顺序验收，每一步都在隔离构建中执行。

1. 用 `compile_targets.py` 的 iOS arm64e 目标核对 ABI、依赖和导出。模块与宿主在同一进程。先验证模块查找和退出路径，再连接硬件。`build.sh` 的 `root/lib` 产物位于 `/annibale/lib`，宿主固定查 `/usr/lib`。没有验证能保留系统库、签名与原卷只读属性的部署方式前，停止在构建验证。
2. 参照 `build.sh` 复制项目专用任务的方式，仅在实验构建把一份任务放到 `root/LaunchDaemons`，保留对原版任务的过滤规则。候选 label 为 `com.apple.biometrickitd.mesa`，程序参数依次为 `/usr/libexec/biometrickitd`、`-module`、`1`。唯一 Mach service 为 `com.apple.biometrickitd`。首轮按请求启动，缺设备时报告不可用，禁止反复重启。
3. 在 `mkcache.py` 执行后核对 `root/xpc/launchd.plist` 的 `LaunchDaemons`，检查 label、程序参数、服务名及重复注册。`src/boot/stage0.c` 会挂载任务目录与 xpc 目录。继续核对最终载荷实际挂载的缓存。原始 plist、旧缓存和当前待构建配置分别记录。
4. 连接后依次检查协议版本、硬件可用性、用户状态与模板库恢复。仅在全部通过后接受真实操作。持久化不可用或用户状态未知时拒绝录入和匹配。退出时先拒绝新请求，再取消活动操作、等待回调排空，最后释放设备和 listener。

## 5. 安全服务、密码与授权边界

### 5.1 Qualcomm 侧

`hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_qtee.c` 的 `annibale_qtee_init` 以 UID 3 打开应用加载器，按名称 `qwes` 请求加载，然后单独打开 CPFM 服务（UID 119）。`annibale_qtee_ready` 表示这条许可校验路径已就绪。指纹服务的名称、接口及可用性均待确认。

- `annibale_qtee.h` 公开的是初始化、就绪查询和 CPFM 检查。已有 SMCInvoke 的兼容调用号只说明传输层存在。需沿厂商 HAL、代理库、服务和内核实际调用确定使用的接口。不能从库名推断必须另建一套加载器。
- `annibale_qtee_fs.inc` 的 FS listener 用内存文件系统，初值来自 persist 中的 `/data/pfm`。它没有为指纹提供跨重启持久化。RPMB listener 则能执行真实存储操作。启动 TA、运行传感器版本查询或枚举模板均不属于本轮静态分析。
- 当前 CPFM 调用共享 `qtee_lock`。将来若确认传输可复用，只共享经过验证的通信部分。对象、就绪状态和错误恢复按服务区分。严禁持有共享锁等待用户按下手指。若厂商接口只能长时间阻塞且无法取消，先暂停集成，保护蜂窝许可流程。
- 要求厂商服务提供可隔离的用户和模板空间。未验证 Android 与 iOS 的存储归属及删除语义前，停止在只读分析。不得试用 Android 现有用户、模板、计数器或校准区作为实验空间。

### 5.2 S33 已有进展与缺口

[S33 第 11 节](../analysis/2026-12-19-s33-passcode-ratchet.md#11-正确密码验证后返回设置首页)记录了设置密码和重启后正确、错误密码的结果。进入密码详情仍有独立故障。早期的 `-5` 属于缺少 ACM 的旧基线。当前工作树 `GenericARMPE.cpp` 已调用 `MiniAppleKeyStoreStart` 和 `MiniAppleCredentialManagerStart`，`publishDefaultsNode` 已设置 `no-effaceable-storage`。本地 `mkjobs.py` 的 `DENY` 已无 `keybagd`。这些变化仍需按具体载荷核对。

| 条目 | 复核结果 | 对指纹的影响 |
|---|---|---|
| `MiniAppleCredentialManagerCore.h` 的 `mini_acm_handle_verify_policy` | `DeviceOwnerAuthenticationWithBiometrics` 分支固定 `satisfied=0`，返回类型 3 的 `BiometryMatched` requirement。响应先清零，然后写入结果和节点头 | 221 字节是策略要求节点的载荷长度。不能据长度推断认证凭证、签名或匹配结果格式 |
| `tools/tests/test-mini-acm.py` 第 256 行起 | 现有断言要求调用成功、长度 `4 + 16 + 221`、满足标志为 0、类型为 3 | 保留此负向用例。传输成功与授权成功必须分别判断 |
| `mini_acm_handle_verify_acl` | 当前实现按长度跳过约束内容，返回密码类要求。没有按生物识别集合执行授权的实现 | 当前不能承诺 `biometryAny`、`biometryCurrentSet` 或锁屏解锁。须先证明调用链能识别和拒绝不满足的约束 |

Level 1B 只要涉及应用授权，就要验证结果来源、调用上下文、用户、用途、有效期、一次性消费和锁定状态。普通进程发来的布尔值、模板编号、IPC 事件或 UI 完成通知都不能授予权限。未找到可信的验证接口时，保留系统的不可用或未满足结果，停止推进该用途。

Level 2 另需验证首次解锁必须使用密码、锁定与退避跨进程重启保持、变更录入集合后旧授权失效、取消及注销后在途结果失效。不得将 K90 实验方案描述为 Apple SEP 级保护。Apple Pay、硬件证明和 SEP 绑定密钥不在设计范围内。

## 6. 后续实现设计

### 6.1 最小组件和数据边界

下列名称是建议的项目内部接口。厂商 ABI 和 iOS 私有 ABI 分开维护。确认厂商调用链之前，不分配正式 ioctl 号，也不声明新的生产设备能力。

| 组件 | 唯一职责 | 边界 |
|---|---|---|
| `xnu/files/bsd/dev/annibale/annibale_fingerprint.c` | 管理板型、供电、IRQ、屏幕状态和会话 | 通过 `xnu26/patches/04-bsd%conf%files.patch` 登记。沿用现有平台设备初始化顺序，探测失败不得阻断开机 |
| `xnu/files/bsd/sys/annibale_fingerprint.h` | 定义一组版本化字符设备请求与事件 | 只采用字符设备，事件通过 `read/poll` 交付 |
| 原厂可信后端 | 执行厂商支持的采集、录入、比对及存储 | 接口、隔离与授权未确认时不进入真机操作。不得向用户态暴露任意 TA 调用或原始生物数据 |
| `userland/src/biometrickitd_mesa/` | 候选宿主模块负责一个 listener、一个服务器实例和一条设备会话 | 复用第 4 节的原版客户端和调度逻辑。模块被 `biometrickitd` 载入，二者之间没有额外 XPC 跳转 |
| 系统授权组件 | 验证调用者权限、凭证和用途 | S33 继续独立维护密码与 keybag。诊断工具不得产生消费者可用的系统授权 |

### 6.2 设备会话草案

建议字符设备为 `/dev/annibale-fingerprint`。打开时同时检查系统授权身份和独占所有权，拒绝无权访问的进程。单靠文件权限或 root 身份不足以保护录入、匹配与删除操作。若现有系统无法执行可信的调用者校验，停止在宿主测试阶段。

| 请求 | 方向 | 输入和结果 |
|---|---|---|
| `GET_INFO` | `_IOR` | 返回 ABI 版本、已确认能力、就绪状态、会话代次。未知容量标为未知 |
| `START` | `_IOWR` | 提交操作类型和经校验的上下文引用，返回本次操作 ID。首轮仅允许已确认无持久化副作用的诊断操作 |
| `CANCEL` | `_IOW` | 指定代次和操作 ID，重复取消同一请求不产生第二个终态。不得取消后续请求 |
| `read/poll` | 只读事件流 | 返回版本、记录长度、代次、操作 ID、序号、单调时间戳（ns）、事件种类和状态。非阻塞空队列返回 `EAGAIN` |
| `COMMIT` | `_IOWR` | 仅在隔离录入与授权均已验证后实现。校验待提交操作并返回不透明引用，重复提交须核对原结果 |

事件分为进度、接触变化、完成、取消、超时、锁定、不可用。匹配未命中与硬件故障分开报告。原始图像、特征、模板、匹配分数和认证材料不进入事件流或日志。模板枚举与删除留在受保护的身份管理路径，不能用任意整数 ID 跨用户操作。

### 6.3 生命周期和失败处理

1. 打开会话时校验版本、板型和资源归属。初态为不可用。后端完成健康检查且状态一致后进入空闲。会话重开或后端重启都会更换代次。
2. 同一会话同时只允许一个操作。开始前检查屏幕、用户、授权及锁定状态。忙时返回 `EBUSY`。在提交给厂商前预留操作 ID，设备确认接受后再向调用者返回，失败则废弃该 ID。中断处理只记录必要状态并唤醒工作线程。
3. 单独的工作线程负责可能阻塞的厂商通信。队列为终态保留位置，只合并同一操作的进度。接触边沿丢失或无法确定事件顺序时结束本次操作并报告失步。旧代次、旧 ID 或终态之后的回调不得更新新操作。
4. 取消、超时、进程退出、关屏或模式切换时，先阻止新请求，屏蔽本会话的事件源，再取消在途工作并等待厂商释放。释放成功后才允许重新使用资源。无法确认释放时保持不可用，禁止立即重试。超时值以厂商接口和实测为准。
5. 录入进入待提交状态后，只有服务端确认授权和所属用户仍有效，才能调用厂商提交。提交结果未知时先从隔离域复核，禁止盲目重试。恢复时对照受保护的模板清单与系统身份元数据，遇到不一致停止使用。删除和重录都要刷新集合状态并撤销旧授权。
6. 回退时停止分发新操作，排空回调，释放本次取得的电源和中断，恢复上一份已验收的载荷与任务缓存。若无法证明测试域可独立撤销，录入测试不得开始。

## 7. 静态复核步骤与未决输入

从工作区根目录执行。使用现有工具和本地镜像，命令只向终端输出。第 7.1、7.2 节可独立运行，第 7.3 节的两组命令分别需要本地 P13 材料和对应备份。

### 7.1 核对设备树与上游

```sh
fdtget -p docs/analysis/data/annibale.fdt /soc/xiaomi_fingerprint
fdtget -t x docs/analysis/data/annibale.fdt /soc/xiaomi_fingerprint xiaomi,gpio_irq
fdtget -t x docs/analysis/data/annibale.fdt /soc/xiaomi_fingerprint xiaomi,gpio_ipc
fdtget -t x docs/analysis/data/annibale.fdt /soc/xiaomi_wifi_gpio gpio
fdtget -p docs/analysis/data/annibale-dtbo.dtb /fragment@51/__overlay__/xiaomi_fingerprint
gzip -dc docs/analysis/data/annibale.dts.gz | sed -n '31228,31234p;34310,34353p'
sed -n '969,1008p' hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc
git -C hackios-xnu-kernel grep -n -F 'biometrickitd' e0a081ab -- userland/userland/mkjobs.py
```

[HakiOS common 的任务生成器](https://github.com/oosexgang/hakios-xnu-kernel/blob/e0a081abc507a8856b09576efbfb901dfc7497de/userland/userland/mkjobs.py#L219)两组过滤表均列出 `biometrickitd` 和 `pearld`。本地该版本的 `drivers`、`userland`、`socs`、`devices`、`configs`、`sysimage` 和 `docs` 定向检索未找到可直接复用的 BKDM 或小米指纹实现。

核对 [UniXNU AppleKeyStoreState 说明](https://github.com/UniXNU/AppleKeyStoreState/blob/main/README.md)及 [sheng 子模块表](https://github.com/UniXNU/UniXNU-sheng/blob/main/.gitmodules)，未找到 Touch ID 实现或真机验收记录。这两份文件的 Git blob 前缀分别为 `4b7afe5fdf`、`e8bce136fd`。结论仅限所查材料。[上游对照](../analysis/2026-11-12-upstream-review.md)中的 `QcaBluetooth/qbt_geni.c` 属于蓝牙。

### 7.2 核对 iOS 镜像

```sh
dsc=hackios-xnu-kernel/tools/dsc/dsc.py
rootfs=hackios-xnu-userland/ios26/rootfs
python3 -B "$dsc" images --filter BKDM
python3 -B "$dsc" disasm 0x1cb062bb4 --count 7
python3 -B "$dsc" disasm 0x1b22c0604 --count 4
python3 -B "$dsc" disasm 0x1b22c9088 --count 9
python3 -B "$dsc" disasm 0x1cb084050 --count 11
python3 -B "$dsc" disasm 0x1cb05d4c8 --count 16
python3 -B "$dsc" disasm 0x2688ac280 --count 6
python3 -B "$dsc" disasm 0x229506740 --count 7
python3 -B "$dsc" disasm 0x22950767c --count 7
python3 -B "$dsc" disasm 0x229519ce0 --count 8
otool -tvV "$rootfs/usr/libexec/biometrickitd" | sed -n '/^0000000100000b44/,/^0000000100000c2c/p;/^0000000100001184/,/^00000001000011ac/p'
xxd -s 0x41e0 -l 176 "$rootfs/usr/libexec/biometrickitd"
plutil -p "$rootfs/System/Library/LaunchDaemons/com.apple.biometrickitd.pearl.plist"
```

换构建时重新定位地址。Objective-C 方法核对使用 `tools/dsc/cache.py` 解码类列表和类只读数据，结合 `libobjc.A.dylib` 的 `__objc_opt_ro` 选择子基址还原相对方法表。逐个比对所属类、方法名、类型编码与实现地址，再核对调用处的选择子。仅凭字符串无法判断方法属于操作对象还是服务器。

### 7.3 核对原厂模块

```sh
vendor_image=out/p13-ipa-vendor-dlkm/vendor_dlkm.img
ls -lh "$vendor_image"
dump.erofs --path=/lib/modules/mi_fp.ko "$vendor_image"
dump.erofs --cat --path=/lib/modules/mi_fp.ko "$vendor_image" | shasum -a 256
for entry in modules.alias modules.load modules.dep
do
    dump.erofs --cat --path="/lib/modules/$entry" "$vendor_image" | rg -F -m 12 -e mi_fp -e xiaomi_wifi_gpio -e qbt_handler
done
```

备份复核仅适用于第 1 节所列旧版镜像。先核对 VNDRBOOT v4、页长 4096、ramdisk 长度 28018033 字节。偏移 `0x844` 处的表项数为 1，首段以 `02 21 4c 18` 开头。任一字段不同就重新读取头部，不能沿用以下偏移。使用支持 CPIO 的 bsdtar 读取单一成员。

```sh
ls -lh "$BACKUP_DIR/vendor_boot_a.img"
dd if="$BACKUP_DIR/vendor_boot_a.img" bs=4096 count=1 2>/dev/null | xxd -l 28
dd if="$BACKUP_DIR/vendor_boot_a.img" bs=4096 count=1 2>/dev/null | xxd -s 2096 -l 32
dd if="$BACKUP_DIR/vendor_boot_a.img" bs=4096 skip=1 count=1 2>/dev/null | xxd -l 4
```

头部一致后读取模块并对照第 2.2 节的摘要。这里先限长、再解压，最后由 tar 读取完整成员。

```sh
dd if="$BACKUP_DIR/vendor_boot_a.img" bs=4096 skip=1 count=6841 2>/dev/null | head -c 28018033 | lz4 -dc | tar -xOf - lib/modules/mi_fp.ko | shasum -a 256
```

对照 ELF 时用节索引与函数符号的 `st_value`、`st_size` 限定反汇编区间。按重定位节的 `sh_info` 找到目标节，调用指令查目标符号，属性字符串还要加上 `r_addend`。两版模块分别比对，不能按日志字符串出现顺序推算上电流程。

### 7.4 尚缺的同版材料

2026-12-25 已用同版 OTA 分区取得下表材料并完成反编译，结论见[可行性评估第 3～5 节](../analysis/2026-12-25-touchid-feasibility.md#3-k90-指纹硬件与原厂软件栈)：本机为高通超声波 `fingerprint.qcom_us.so`（TA `fingerpr_ann`），供电唯一选中 `ldob16`（3300 mV）与 GPIO 164（1.8 V），采集 SPI 为 `QUPv3_1 SE4` 且由 TrustZone（`AC_TZ`）静态独占，模板仅经 SFS 存储（不直接写 RPMB），录入令牌由 `keymaster64` 内置 Gatekeeper 经独立非零 UID 签发。下表作为原始待核清单保留。

| 先查什么 | 交付结果 | 停止条件 |
|---|---|---|
| 同版 OTA 的 vendor、odm 中指纹 VINTF 声明、init 服务及实际可执行文件 | 记录接口版本、实例名、服务程序、依赖库和对应模块版本。按清单选择文件 | 不同版或无法确定真正处理请求的进程时，暂停时序设计 |
| 对照厂商服务打开的设备、请求和等待 | 建立按操作排序的表，记录节点、入参单位、前置状态、成功标志、取消及释放。区分 IRQ、IPC、TIC 和面板通知 | 同一引脚归属、供电顺序、复位来源或等待上限未定时，不操作硬件 |
| 厂商支持的安全服务与存储契约 | 确认受保护匹配、隔离用户、录入授权、失败计数和撤销能力。仅记录接口及状态 | 若依赖 Android 现有凭证、需访问原始指纹或无法隔离模板，停止真实录入 |
| 同版 Touch ID 参考系统的服务清单和客户端读写分支 | 核对模块号、服务生命周期、回调对象、状态码、模板恢复与权限。保留差异表 | 不能验证客户端收到的对象或认证结果来源时，不启用系统授权 |

## 8. 实施顺序与验收

| 阶段 | 进入条件和动作 | 通过判据与失败处理 |
|---|---|---|
| 0 静态复核 | 执行第 7 节。先核同版 HAL，再核厂商服务 | 当前已核对板级配置、控制模块、Apple 客户端和服务器派发。第 7.4 节尚未完成 |
| 1 宿主测试 | 对第 6 节状态机测试取消与完成并发、旧代次回调、队列满、重复提交和断开 | 每笔请求最多一个终态。错误不产生身份或授权。测试后端不进入设备载荷 |
| 2 独立控制面 | 确认同版资源所有权后，按项目真机手册另排诊断轮。首轮不录入、不加载未经确认的 TA | 记录控制器就绪、亮屏接触及抬起、取消、退出后的电源和中断归属。Wi-Fi、蜂窝、触控、显示无退化才继续 |
| 3 服务与枚举 | 先确认受保护后端和可撤销的测试环境。再验证模块加载、单一服务、授权拒绝和设备枚举 | 核对冷启动 MG、IORegistry、描述符、XPC、后端五项。缺服务、无权限、无密码、锁定、恢复失败均不得报告可用。若原生要求密码，等 S33 通过 |
| 4 Level 1A | 隔离域可恢复，且已获得真实录入授权 | 同一测试用户完成录入、正确及错误手指匹配、取消、删除、重启恢复。验证其他用户隔离，日志无生物数据。结果只覆盖测试会话 |
| 5 Level 1B | 密码详情、错误密码、重启和锁定回归通过，且系统可以验证匹配来源 | 设置端分别验收指纹入口、屏下提示、追加、删除。应用分别验证纯生物识别和允许密码回退的策略，覆盖取消、锁定及服务退出。界面显示与认证结果单列 |
| 6 Level 2 | 通过独立的可信授权及存储审查 | 首次解锁只接受密码。分别验证锁屏与两类钥匙串策略的正反例，特别是集合变化、重放、锁定和重启。任一用途缺少可验证的授权路径就保持关闭 |

原始日志留在忽略目录。复核记录只保留构建、阶段、非敏感状态、事件顺序和故障分类。无须保存指纹图像、模板、身份引用、认证材料或实际硬件标识。
