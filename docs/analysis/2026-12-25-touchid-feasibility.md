# 当前刷入 iOS 启用 Touch ID 的可行性、门槛与实现进展（2026-12-25）

[P15 外设待办](../backlog/platform.md) · [Touch ID 分阶段设计](../plan/2026-12-20-touchid-fingerprint-design.md) · [S33 软件锁屏密码](2026-12-19-s33-passcode-ratchet.md) · [NFC 可行性（共用 QTEE 通道）](2026-12-25-nfc-access-card-feasibility.md)

本文第 1～9 节在 [2026-12-20 设计](../plan/2026-12-20-touchid-fingerprint-design.md) 只读分析的基础上，补齐同版原厂分区、高通 `devcfg`/`keymaster64`/TA 与 iOS 26.6.2 锁屏解锁及 `BiometricSupport` 的反编译核对。第 10 节记录 2026-12-25 至 12-26 的真机结果。

## 1. 结论

K90 的屏下指纹是高通超声波方案，采集、特征提取、比对与模板加密存储均在高通 TrustZone 的 TA（`fingerpr_ann`）内完成，且采集 SPI（`QUPv3_1 SE4`）在启动后由 TrustZone 静态独占，HLOS 无需让出或收回总线。iOS 26.6.2 保留了完整的 Touch ID 客户端、服务端基类 `BiometricKitXPCServer` 以及面向无 Home 键机型的原生一触解锁触发器 `SBAccessibilityMesaUnlockTrigger`。两侧底层契约已静态打通，门槛集中在外部 MBN TA 加载与持久化 SFS 域、`keymaster64` Gatekeeper 令牌链、自研 `libBKDM1` 桥接，以及匹配结果到 `MiniAppleKeyStore`/`MiniAppleCredentialManager` 的受控通道。

| 目标 | 判断 | 门槛所在 |
|---|---|---|
| 沿用 Apple 原生 Mesa 传感器与 SEP | ❌ 不可行 | K90 无 Apple Mesa 传感器、无 SEP、无 Apple 签名指纹固件 |
| 超声波硬件 bring-up（上电、IRQ/IPC、屏下提示区） | ✅ 真机已验证 | `ldob16`（3300 mV）+ GPIO164（1.8 V）+ GPIO85 下降沿 IPC + Goodix `0xd2`（`GOODIX_CMD_FOD_ATTN`）驱动 `TIC`/`INTR2` 引脚；`fpapp` 读回 `chip_id = 0x2400100`，`fingerpr_ann` 握手 `QFP Sensor:100x110` 正常 |
| `BiometricKit` 识别设备、录入、比对（Level 1A） | ✅ 已完成两阶段录入，设置页可识别 | 已落地 `loadFromRegion` 分段 MBN 加载、`lid 0x0a` + `lid 0x7000` APFS 持久化、`PANEL_ID="P11"` 分阶段初始化、裸玻璃 20 基向量 BGE 自动校准、`libBKDM1.dylib` 与 `/arm-io/mesa` 节点 |
| 设置页录入 + 应用 `LAContext` 生物识别（Level 1B） | 🔍 设置录入成功，应用认证待验 | `keymaster64` 两步共享 HMAC 协商 + QCBOR `uid = 501` Gatekeeper 80 字节 `verify_auth_token` 已在真机通过 `fingerpr_ann` 验签；`MiniACM` 生物识别凭据校验已通过宿主单测 |
| 锁屏指纹解锁（Level 2，已定目标） | ✅ 首次密码解锁后连续 4 次首触解锁成功 | 记录见[锁屏复测](#106-fp-b9r2-首触解锁复测)。首次密码要求依然生效 |
| 钥匙串生物识别 ACL（Level 2 后续） | 🔍 待在应用中实测访问控制 | `MiniACM` `VerifyAclConstraint*` 已按 `biometryCurrentSet`/`biometryAny` 与集合哈希校验，宿主单测成功 |

**2026-12-25 已定目标：做到锁屏指纹解锁。** 用户确认不追求绝对安全，接受本机无法实现 Apple SEP、解锁凭据由软件信任产生、安全等级低于原生 iPhone 的前提。Apple Pay、硬件证明与 SEP 绑定密钥不在范围，钥匙串生物识别 ACL 作为 Level 2 的后续部分。落地路径与软件信任边界见第 9 节。

启用 Touch ID 客户端路径的单一开关是在 loader 生成的设备树 `/arm-io` 下发布一个带 `name` 属性的 `mesa` 节点，同时保留不发布 `pearl-sep` 且不添加 `mesaType = 2`。在发布该节点前，当前刷入的 iOS 判定本机既无 Touch ID 也无 Face ID。

## 2. 适用版本与取证范围

- Apple 侧为 iOS 26.6.2（23G90、V57AP、iPhone18,3、arm64e）。框架地址均为共享缓存未加运行时偏移的虚拟地址，主程序与插件地址来自 rootfs 的 `/usr/libexec/biometrickitd`、`MechTouchId.bundle` 与 `ModuleACM.bundle`。
- K90 侧为内核工作树（`annibale_qtee.c`、`MiniAppleKeyStore.cpp`、`MiniAppleCredentialManagerCore.h`、`apfs_vfsops.c` 等）与用户态工作树（`init_mount.inc`、`init_weights.inc`、`mkjobs.py`、`mkcommcenter.py`）。
- 原厂分区材料来自同版 `OS3.0.303.0.WPKCNXM` OTA 的 `odm`、`vendor`、`modem`、`devcfg`（SHA-256 前 16 位 `4c83737abdc7dfa6`）、`keymaster`（SHA-256 前 16 位 `ea1af0428791efa5`，按 OTA `manifest.pb` 校验一致），并对照本地备份 `devcfg_a.img`（`OS3.0.24.0`）、`tz_a.img`、`modem_a.img.gz` 与 `persist.img`。
- 本轮全部为静态解包、反汇编与反编译核对，未连接或操作真机，未加载 TA 或读写传感器寄存器。

## 3. K90 指纹硬件与原厂软件栈

### 3.1 板级节点、供电轨选型与控制面驱动

[板级设备树](data/annibale.dts.gz) 的 `/soc/xiaomi_fingerprint`（compatible `xiaomi,xiaomi-fp`、`xiaomi,vendor_names="P11_n2_431_132"`）描述一颗屏下超声波指纹，识别区 `sensor-loc=<0x1ef 0x716 0x294 0x7cb>` 对应屏幕坐标 (495, 1814)–(660, 1995)。两路供电与中断归属已全部确定：

- **3.3 V 主供电唯一选中 `ldob16`**：`annibale.dts.gz` 启动参数给出 `hwid.project=11`（`0xb`）、`hwid.hwid_value=589824`（`0x90000`）。`mi_fp.ko` 的 `fp_parse_dts`（`0x6608`）按 `(id & 0xf) + 10 * ((id >> 16) & 0xf)` 计算板型编号得 `90 != 1`，跳过 `fp_3v1_vreg`（L9B），唯一选中 `fp_3v3_vreg` = `ldob16`（`L16B`，`pm_humu_l16`，`qcom,init-voltage = 0x325aa0` 即 3300 mV，`qcom,init-mode = 4` HPM）。核查全树确认 `ldob16` 无其他硬件消费者，且本内核已具备 `annibale_rpmh_regulator("ldob16", 3300u, true, ANNIBALE_RPMH_MODE_HPM)`。
- **1.8 V 辅助供电与上电时序**：`fp_1v8_vreg` 由 TLMM GPIO 164（`0xa4`，高有效）使能。`libqc_hal.so` 与 `mi_fp.ko` 的上电顺序为：开启 `vreg3v3`（`ldob16`）→ 等待 1 ms（`_const_udelay(4295000)`）→ 拉高 `vreg1v8`（GPIO 164）→ 等待 1 ms；下电顺序相反。
- **复位与 SPI 时钟在 HLOS 侧为空操作**：`annibale.dts.gz` 未定义 `reset-pin-enable`，`mi_fp.ko` 跳过 HLOS 侧 GPIO 111 复位；`FP_IOC_ENABLE_SPI_CLK` 与 `FP_IOC_DISABLE_SPI_CLK` 在 `mi_fp.ko` 中仅打印日志无寄存器动作，复位（GPIO 111）与 SPI 时钟均由 TrustZone 内驱动。
- **IRQ/IPC 与触摸协同**：`xiaomi,gpio_irq` 与 `xiaomi,gpio_ipc` 均指向 TLMM GPIO 85（`0x55`），`setup_ipc_irq`（`0x6720`）申请下降沿线程化中断（`IRQF_ONESHOT | IRQF_TRIGGER_FALLING = 0x2002`）。`intr2-side-config = "TIC"` 配合 Goodix 触控固件 `brl_fod_attn`（命令 `0xd2`）上报按压区触摸状态。

本地两份 `mi_fp.ko`（`vendor_dlkm` 的 `87fd4260937d1e11` 与备份 ramdisk 的 `fe0561260c03356a`）`.text`、`.rodata` 与符号表一致。驱动创建 `/dev/xiaomi-fp`、`/dev/mifp_id` 和 `qbt_ipc`，经 `FP_IOC_*`（基址 `0x6700`）仅承担电源、GPIO 85 中断与亮熄屏状态转发。

### 3.2 安全 SPI 总线由 TrustZone 静态独占

本地设备 `persist.img` 的 `/fingerprint/` 目录包含 `QFPtest.txt`（内容 `SUCCESS`）、`persist_storage.bin`（`PRST` v2，1856 B）、`bge_counters.bin`（72 B）、`sub_plut.bin`（36 B）以及 `meta/bge_00000{0,1,2,3}00.dat`（4 × 152 KB），确认本机搭载高通超声波传感器（`fingerpr_ann` 路径，`libqc_hal.so`），Goodix 路径（`gfanni`）为同机型备选。

解析备份 `devcfg_a.img` 与同版 OTA `devcfg.img`（两者指纹相关配置完全一致），安全 SPI 总线配置已完全确定：

| `devcfg` 配置项 | 实测值 | 工程含义 |
|---|---|---|
| `fingerprint` StringDevice | `fingerprint_qsee_spidev_id = 4`、`fingerprint_qsee_spidev_speed = 25000000`、`fingerprint_oem_config_enable = 0` | TA 以 25 MHz 打开高通 SPI 逻辑 ID 4 |
| `/dev/spi` Core 1（`seg2+0x8490`） | `qup = 0xa00000`、`se_off = 0x90000`、`gcc_qupv3_wrap1_s4_clk` + wrap1 公共时钟 | 对应 **`QUPv3_1 SE4`**（物理基址 `0x00a90000`，外设编号 `0x0d`） |
| `/tlmm/configs` | `qup1_se4_l0..l3` = GPIO 48、49、50、51（`func = 1`）；`fingerprint_cs` = GPIO 51；`fingerprint_rst` = GPIO 111 | 与触摸、NFC、eSE 引脚完全不重叠 |
| `/dev/buses/qupac`（默认表） | `periph = 0x0d`（SE4）：`proto = 1`（SPI）、`mode = 2`（GSI）、**`owner = 1`（`AC_TZ`）**、`flags = 0x00010100`（`bLoad=1, bModExcl=1`） | SE4 在启动时即静态归属 TrustZone 且排他访问，在 `annibale.dts.gz` 中为 `disabled` |

据此修正此前文档中「需 HLOS 让出与收回安全 SPI」的判断：`QUPv3_1 SE4` 全程归 `AC_TZ` 独占，HLOS 无需操作该引擎，也不存在让出/收回切换。它与本内核已接管的 Goodix 触摸（`QUP1 SE2`，`0x00a88000`，GPIO 40–43）、eSE（`QUP1 SE1`，`0x00a84000`，GPIO 36–39）及 NFC（`QUP1 SE0`，`0x00a80000`）分属四条独立串行引擎，硬件完全隔离。真机阶段仅需确认 `gcc_qupv3_wrap1` 公共时钟由 TZ 自主投票还是依赖 HLOS 保持。

### 3.3 TA 加载、SFS 隔离与 `keymaster64` Gatekeeper 令牌链

从 `modem_a.img.gz` 拼装出两枚分段 MBN 镜像：`fingerpr_ann.elf`（11,939,928 B，Mink 元数据 `n=fingerprint`）与 `fpapp.elf`（90,200 B，`n=fpapp`）。结合 `tz_a.img`、OTA `devcfg.img` 与 OTA `keymaster.img`（`keymaster64`，458 KB）反编译结果，修正并核实三项关键契约：

- **`fingerpr_ann` 仅使用 SFS，不直接调用 RPMB**：`fingerpr_ann.elf` 未导入任何 `qsee_stor_*` 或 `qsee_rpmb_*` 符号，全部模板与状态存储均调用 `qsee_sfs_*`（经 `tz_a.img` 的 `FSStorage` 路由至 FS 监听器 `lid 0x0a`），另调用 `qsee_spi_*`、`qsee_tlmm_*` 与 `qsee_decapsulate_inter_app_message`。此前文档关于指纹 TA 经 RPMB 做防回滚的描述与实测不符，此处更正；真正写 RPMB 的是下文 `keymaster64` 中的 Gatekeeper 模块。
- **存储隔离方案**：在 FS 监听器中，将 UFS `persist` 分区的 `/fingerprint/*` 只读映射到 `/mnt/vendor/persist/fingerprint/`，写操作经写时复制重定向至 `/private/var/annibale/fingerprint/persist_overlay/`，严禁修改原厂 `persist` 标定区；调用 `QFP_SetActiveStoragePath` 传入 iOS 专用路径并映射至 `/private/var/annibale/fingerprint/sfs/`。当前 `annibale_qtee_fs.inc` 为纯内存文件系统（上限 96 节点 / 2 MiB），须升级为 APFS 持久化后端并放宽容量。
- **外部 TA 经 `loadFromRegion` 加载**：`devcfg` 第一段 `clientenv` 允许列表包含 `0x03`（`CAppLoader_UID`）、`0x1D`（`CAppClient_UID`）、`0x57`（`CRegisterListenerCBO_UID`）与 `0x7A`（`CQSEEComCompatAppLoader_UID`），高通安全应用加载区配置 `OEM_pil_secure_app_load_region_size = 0x8a00000`（138 MiB）。由于 `fingerpr_ann.elf`（11.94 MB）大于 `qtee_in_shm`（64 KB），须通过 `IMemRegion` 回调对象（复用 `annibale_qtee.c` 现有 `QTEE_MEM_RGN_SRVR_ID` 与 ShmBridge 映射约 12 MiB 连续内存）经 `loadFromRegion` 加载。
- **`keymaster64` 内置 Gatekeeper 与录入令牌链**：OTA `keymaster.img` 反编译确认 Gatekeeper 与 Keymaster 同驻于 `keymaster64`。录入前获取硬件签名 69 字节 `hw_auth_token_t` 须严格执行三步：
  1. **两步共享 HMAC 协商**：在调用 `GET_AUTH_TOKEN_KEY` 或 `GK_VERIFY` 前，必须先调用 `GET_HMAC_SHARING_PARAMS`（`cmd 526 = 0x20e`）与 `COMPUTE_SHARING_HMAC`（`cmd 527 = 0x20f`），否则 `sub_86F8(4, ...)` 返回 `-10020`（`Shared secret negotiation is not done`）。在无 StrongBox 场景下，`sub_7DF8` 在 `qsee_open_singleton(136)` 失败后自动回退到硬件 SHK 默认派生（`sub_80FC` + `sub_8574`）并锁存共享密钥 `unk_674B8[32]`。
  2. **跨 TA 封装分发密钥**：调用 `GET_AUTH_TOKEN_KEY`（`cmd 517 = 0x205`，`auth_type = 2`），`sub_1D2FC` 读取 `devcfg` 属性 `fpta_name = "fingerprint"`，调用 `qsee_encapsulate_inter_app_message("fingerprint", key_32B, ...)` 生成密文封装块；内核再将其传给 `fingerpr_ann` 的 `QFP_SetEncapsulatedKey`。
  3. **独立 UID 签发录入令牌**：`keymaster64` 的 Gatekeeper 在 RPMB 中维护一张 12,288 字节表（47 个 × 256 字节槽位，按 32 位 `uid` 索引，`OEM_keystore_enable_rpmb = 1`）。iOS 侧使用专用非零 `uid`（如 `501` 或 `0x494f5301`）执行 `GK_ENROLL`（`0x1001`）与 `GK_VERIFY`（`0x1002`），仅占用单个独立槽位，不触碰 Android 的 `uid = 0`；注销时只调用 `GK_DELETE_USER`（`0x1003`）清零该槽位，严禁调用 `GK_DELETE_ALL_USERS`（`0x1004`）。日常指纹比对与锁屏解锁不调用 `keymaster64`，也不写 RPMB。

`fingerpr_ann` 的命令集覆盖 `generate_challenge`、`enroll_begin/capture/commit/cancel/update`、`identify_capture`、`verify_auth_token`、`enum_enrollments`、`delete_enrollee`/`delete_all`、`set_active_storage_path`、`lockout_get/verify` 与 `get_authenticator_id`，与 iOS 服务端所需原语直接对应。

## 4. iOS 侧如何选择 Touch ID

### 4.1 平台判定的单一开关与 `mesaType` 选择

`BiometricKit` 同时导出 `BKDeviceTouchID` 与 `BKDevicePearl`，两者判定互相独立。Touch ID 经 `_isTouchIDPlatform` → `MGGetBoolAnswer("touch-id")`（`0x1cb062b14`）转查 `HasMesa`，后者处理函数（`0x1b22c9088`）在 `IODeviceTree:/arm-io` 下查找名为 `mesa` 且具备 `name` 属性的节点，命中即返回真；Face ID 经 `_isFaceIDPlatform` 查找 `IODeviceTree:/arm-io/pearl-sep`。

- 当前 loader 既未发布 `mesa` 也未发布 `pearl-sep`，故刷入的 iOS 判定两种生物识别均不可用。
- `init_mount.inc` 第 365 行已在每次冷启动时删除 `com.apple.MobileGestalt.plist`，因此在 loader 发布 `/arm-io/mesa` 后无需手动清理缓存即可在冷启动生效，也无需改机型身份或注入框架。
- **禁止发布 `mesaType = 2`**：`DeviceMesaType` 查询 `/arm-io/mesa` 的数值属性 `mesaType`，缺省且 `HasMesa` 为真时返回 `0`。`SBUIBiometricResource::initWithBiometricKitInterface:`（`0x1ab95825c`）仅在 `DeviceMesaType == 2` 时置位 `hasPoseidonSupport`，该标志会令锁屏从一触即解切换为带 0.375 秒按住计时器的 `SBZionUnlockTrigger`（详见第 9.1 节）。因此 loader 仅发布带 `name` 属性的 `/arm-io/mesa` 节点，省略 `mesaType`。

### 4.2 服务端装载、基类复用与只读根卷部署

反编译 `/usr/libexec/biometrickitd`、`BiometricSupport.framework`、`BiometricKit.framework` 与 `libBKDM2.dylib` 确认了完整的插件与部署契约：

- **插件装载与导出入口**：`biometrickitd` 默认按数组 `[1, 2, 3]` 依次 `dlopen("/usr/lib/libBKDM%lu.dylib", RTLD_LAZY)`，解析 `BKDMInitialize` 与 `BKDMTerminate` 并调用 `int BKDMInitialize(void)`；返回 `0` 计为就绪，返回 `19`（`ENODEV`）则 `dlclose` 跳过，至少一个模块成功时发出 `com.apple.BiometricKit.serverStarted` 并进入 `NSRunLoop`。命令行传 `-module 1` 可指定只加载 `/usr/lib/libBKDM1.dylib`。
- **完整复用 `BiometricKitXPCServer` 基类**：`libBKDM2` 的 `BKDMInitialize`（`0x2a2239b50`）仅实例化一个 `BiometricKitXPCServer` 子类，在目标 Mach 服务名上创建 `NSXPCListener`，设其为 delegate 后调用 `resume`。
  - 基类 `BiometricKitXPCServer`（`init` `0x229504620`、`serviceConnect` `0x229519e08` 为返回 `0` 的虚方法）已内置 `NSXPCListenerDelegate`、权限校验（`0x229505068`）、`NSXPCInterface` 类白名单、`Catacomb` 归档（`master.cat` 与用户 `.cat`）、显示与 keybag 监听及操作队列，无需重写私有 XPC 协议。
- **Touch ID Mach 服务名与 LaunchDaemon**：`BiometricKitXPCClientConnection` 对 `deviceType == 1` 连接 **`com.apple.biometrickitd`**，对 `deviceType == 2` 连接 `com.apple.pearld`。
  - 23G90 根卷只自带 `com.apple.biometrickitd.pearl.plist`（被 `mkjobs.py` 第 159 行过滤）。须保留 `pearl` 过滤，由 `mkjobs.py` 新增 `com.apple.biometrickitd.mesa.plist`，声明 `MachServices: { com.apple.biometrickitd: true }` 与 `ProgramArguments: ["/usr/libexec/biometrickitd", "-module", "1"]`。
- **需覆写的核心接口与二进制格式**：自研 `libBKDM1.dylib` 链接 `BiometricSupport.framework`，继承 `BiometricKitXPCServer` 并覆写约 15 个核心 `perform*Command` 与回调方法，关键线格式如下：
  - `performGetIdentitiesListCommand:outBuffer:`：`syncTemplateListForUser:`（`0x22950cc64`）解析 20 字节定长记录数组 `{ uint32_t userID; uint8_t uuid[16]; }`。
  - `matchResult:details:`：`BKMatchResultInfo::initWithServerIdentity:details:device:`（`0x1cb087e7c`）读取四个字典键：`BKMatchDetailLockoutState`、`BKMatchDetailUnlocked`、`BKMatchDetailCredentialAdded`、`BKMatchDetailResultIgnored`。
  - 录入进度与 `pullAlignmentData`：`BKEnrollTouchIDOperation::statusMessage:client:`（`0x1cb08a350`）在收到状态码 `100..355` 时回调 `pullAlignmentData`，由 `nodevis.c`（`sub_1CB07A5CC`）解析 3060 字节结构体（`uint16_t size = 3060`、`uint16_t version = 3`、`num_nodes`/`new_node_idx`/`removed_node_idx`、偏移 `46` 非零 `scale`、偏移 `48` 起每项 10 字节节点）。
  - 捕获错误码 `78/85/86/87/88/98` 经 `sub_1CB08A750` 映射至客户端错误回调；`libBKDM1` 按 QFP 录入进度步进合成合法的 3060 字节节点序列，供原生 `BKUIFingerprintEnrollViewController` 推进动画。
- **只读根卷免改动部署路径**：根卷 `/usr/lib` 为真实目录且不含 `libBKDM1.dylib`，内核已具备 `kern.apfs_synthetic`（[`apfs_vfsops.c:685`](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops.c#L685)）与单文件 `bindfs`（`15-bsd%miscfs%bindfs%bind_vfsops.c.patch`、`82-bsd%vfs%vfs_lookup.c.patch`，已在 `init_weights.inc` 投产）。
  - `miniamfi`（`miniamfi.c`、[`mkcommcenter.py`](../../hackios-xnu-userland/userland/mkcommcenter.py)）直接接受 ad-hoc 签名且不校验 TrustCache；在 `init_mount.inc` 执行 `synthetic_dir("/flash/usr/lib/libBKDM1.dylib")` 与 `bind_dir(in_image("/lib/libBKDM1.dylib"), "/flash/usr/lib/libBKDM1.dylib")`，即可在不改动只读根卷的前提下把 `/annibale/lib/libBKDM1.dylib` 暴露给 `biometrickitd`。

## 5. LocalAuthentication、ACM 与软件 keybag 的信任缺口

设置页（`PABSBiometrics`、`BKUIFingerprintEnrollViewController`）与第三方应用通过 `LocalAuthentication` 接入 Touch ID。反编译 `MechTouchId.bundle` 确认：

- `-[MechanismTouchId _startMatching]`（`0x33ac`）将当前 `LAContext` 的 `externalizedContext` 通过 `setCredentialSet:` 传给 `BKMatchTouchIDOperation`，按 `LACPolicyOptionMatchForUnlock` 设置 `purpose`（`4` 为解锁，`3` 为应用认证）。
- `-[MechanismTouchId _matchOperation:matchedWithResult:]`（`0x18b4`）在收到带 `identity` 且 `resultIgnored == NO` 的匹配后，读取 `result.credentialAdded`、`result.unlocked` 与 `biometryDatabaseHashForUser:error:`，再汇总 `LACResultPassedBiometry` 完成认证。可用性判定要求本用户已设密码（`LACPasscodeHelper`）。
- ACM 层的缺口：真机上匹配成功后由 SEP 向对应 ACM 上下文注入生物识别凭据；K90 上 [`MiniAppleCredentialManagerCore.h`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleCredentialManagerCore.h#L515-L548) 的 `mini_acm_handle_verify_policy` 对 `DeviceOwnerAuthenticationWithBiometrics` 当前固定返回 `satisfied = 0`（221 字节 `kACMReqBiometryMatched` 要求节点）。
- Level 1B 补齐方式：由内核在验证匹配后向 `acmContext` 句柄对应的 `MiniACMContext` 写入生物识别凭据，`libBKDM1` 回传 `BKMatchDetailCredentialAdded = YES`，`mini_acm_handle_verify_policy` 核验该凭据后放行。

[S33](2026-12-19-s33-passcode-ratchet.md) 已跑通软件密码设置、改密与锁屏验证，作为首次解锁与生物识别授权的前置基座。

## 6. 本项目已具备的基础件

- **QTEE 传输与监听器**：[`annibale_qtee.c`](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_qtee.c) 已具备 ShmBridge、`QTEE_MEM_RGN_SRVR_ID` 内存回调对象、SMCInvoke、RPMB（`0x2000`）、FS（`0x0a`）与 TIME（`0x0b`）监听器，基带 `CPFM` 许可校验已在其上验收通过。指纹服务复用同一传输层，但须独立维护会话、状态机与错误恢复，严禁持共享 `qtee_lock` 等待用户按压手指。
- **供电与只读根卷注入设施**：`annibale_rpmh_regulator` 已支持 `ldob16`；`kern.apfs_synthetic` + 单文件 `bindfs`（`init_mount.inc`、`init_weights.inc`）+ `miniamfi` ad-hoc 签名放行已就位；`init_mount.inc` 启动期自动清除 MobileGestalt 缓存。
- **密码与认证内核服务**：`MiniAppleKeyStore`（[`MiniAppleKeyStore.cpp`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleKeyStore.cpp)）、`MiniAppleCredentialManager`（[`MiniAppleCredentialManager.cpp`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleCredentialManager.cpp)）与 S33 密码链均在位，可直接扩展 `BioUnlocked`（`sls = 7`）状态与 ACM 生物识别凭据。

尚需新增的基础能力有三项：FS 监听器的 APFS 持久化可写目录后端（替换当前 96 节点 / 2 MiB 纯内存表）、`loadFromRegion` 外部大 MBN TA 加载路径，以及 `keymaster64` 会话客户端（仅初始化协商、密钥封装与录入期 Gatekeeper 调用）。

## 7. 启用门槛分级与所需改造

| 等级 | 目标 | 新增改造 | 验收前置 |
|---|---|---|---|
| 1A | 内核驱动指纹硬件，`BiometricKit` 枚举设备、完成录入与比对 | 内核：指纹控制面驱动（`ldob16` + GPIO 164 + GPIO 85 下降沿 IPC + 亮熄屏）+ `loadFromRegion` 外部 MBN TA 加载 + APFS 持久化 SFS 隔离域；用户态：继承 `BiometricKitXPCServer` 的 `libBKDM1.dylib` + `init_mount.inc` 单文件 `bindfs` + `mkjobs.py` `com.apple.biometrickitd.mesa` 任务；loader：发布 `/arm-io/mesa`（省略 `mesaType`） | 确认 `fingerpr_ann` 可加载且 SE4 通信正常、iOS 模板域与 Android 完全隔离；真机诊断轮须先经用户确认 |
| 1B | 设置页录入入口、应用 `LAContext` 纯生物识别 | 接入 `keymaster64` 两步共享 HMAC 协商 + `QFP_SetEncapsulatedKey` + 独立非零 UID Gatekeeper 录入令牌；`MiniACM` 支持按 `acmContext` 句柄注入并校验生物识别凭据 | S33 密码流程通过；录入令牌被 `fingerpr_ann` 验签通过；`LAContext` 纯生物识别与密码回退均通过 |
| 2 | 锁屏指纹解锁（主目标）、钥匙串生物识别 ACL（后续） | `MiniAppleKeyStore` 新增受控指纹会话入口支持 `sls = 7`（`BioUnlocked`）及一次性空口令 `kAKSUnlockDevice(0, NULL, 0)` 消费；`libBKDM1` 仅在 `forUnlock` 匹配成功时触发；后续在 `MiniACM` 补齐 `biometryCurrentSet`/`biometryAny` ACL | 首次解锁仍只接受密码；失败次数与退避跨重启保持；改录入集合后旧凭据失效；锁屏一触即解无需 Home 键 |

阶段 0（静态定因与契约核对）已完成。阶段 1 先做宿主单元测试（`MiniAppleKeyStore` `BioUnlocked` 状态机与策略边界、`MiniACM` 生物识别分支、`libBKDM1` 协议与 3060 字节对齐数据生成、SFS 持久化映射层），全部在离线宿主完成编译与回归后，再按第 8 节清单向用户申请真机诊断轮。

## 8. 剩余需真机确认的最小清单

静态阶段已消除供电轨选型、SPI 总线归属、`fingerpr_ann` 存储协议、Gatekeeper 令牌链、`lockState == 7` 语义、无 Home 键触发器及只读卷部署路径等全部设计不确定项。余下仅四项硬件与固件运行时行为须在真机按序验证（每步执行前先征得用户确认）：

1. **`loadFromRegion` 加载外部 MBN TA**：确认 `fingerpr_ann.elf`（11.94 MB）与 `keymaster64`（`keymaster` 分区）经 `QTEE_MEM_RGN_SRVR_ID` ShmBridge 区域在当前 `tz_a` 下能通过小米签名校验并完成初始化。
2. **`QUPv3_1 SE4` 时钟与传感器握手**：按 `ldob16`（3300 mV）→ 1 ms → GPIO 164（1.8 V）→ 1 ms 上电后，确认 TZ 内 `qsee_spi_open` 在不改动 HLOS SE4 寄存器条件下能否正常读取传感器 ID，并确认 `gcc_qupv3_wrap1` 公共时钟是否需 HLOS 保持投票。
3. **`keymaster64` 独立 UID 令牌实测**：验证两步共享 HMAC 协商、`QFP_SetEncapsulatedKey` 与独立非零 UID（如 `501`）下 `GK_ENROLL`/`GK_VERIFY` 产出的 `hw_auth_token_t` 能被 `fingerpr_ann` 验签接受，且切回 Android 后原 `uid = 0` 锁屏密码与指纹零受影响。
4. **独立 SFS 域与删除语义**：验证 `QFP_SetActiveStoragePath` 指向 iOS 专用路径且 `persist` 写操作落入 `persist_overlay` 后，录入、重启恢复与删除均不修改原厂 `persist` 分区，也不影响 Android 模板。

## 9. 锁屏指纹解锁的落地路径与软件信任边界

本节汇总 2026-12-25 深入反编译确认的 iOS 26.6.2 完整锁屏指纹解锁链路与软件信任策略，地址均基于 23G90 共享缓存。

### 9.1 SpringBoard 解锁状态机与无 Home 键一触触发器

整条锁屏状态机由 keybag 状态变化驱动，客户端匹配回调不直接触发解锁：

1. **客户端匹配事件（event 3）**：`BiometricKit` 回调 `-[_SBUIBiometricKitInterface matchOperation:matchedWithResult:]`（块 `sub_1AB9074F8`）在 `result.identity != nil` 时将跟踪器置为已匹配，向 `SBUIBiometricResource` 发送事件 `3`（`Identity match`）；未命中时映射 `lockoutState` 并发送事件 `10`（失败）或 `11`（进入生物锁定）。`SBUIBiometricResource::biometricKitInterface:handleEvent:`（`0x1ab9593e8`）会忽略来自客户端的事件 `4`。
2. **keybag 切入 `BioUnlocked` 触发事件 4**：`MiniAppleKeyStore` 将系统 bag 切入 `sls = 7` 并广播 `kMiniAKSLockStateEvent`（`0xe3ffd00d`）后，`SBFMobileKeyBag` 触发 `SBUIBiometricResource::_reallySetAuthenticated:keybagState:`（`0x1ab8ee4c8`）。该函数检查 `[keybagState lockState] == 7`（日志 `Identity match reported by the keybag - BioUnlocked`），直接调用 `-[SBUIBiometricResource _updateHandlersForEvent:4]`（`0x1ab8ee660`）。
3. **无 Home 键机型原生选择 `SBAccessibilityMesaUnlockTrigger`**：`SBDashBoardMesaUnlockBehaviorConfiguration::_expectedTriggerClassIncludingAccessibility:`（`0x2245cd588`）在 `hasPearlSupport == NO` 时检查 `_AXSHomeButtonRestingUnlock()`（`0x186916c40`）。`libAccessibility` 的 `_AXSHomeButtonRestingUnlockPreferredForDevice`（`0x186916c00`）查混淆键 `JwLB44/jEB8aFDpXQ16Tuw`（`HomeButtonType`）与 `HV7WDiidgMf7lwAu++Lk5w`（`HasMesa`），`HomeButtonType == 2 && HasMesa == YES` 时默认返回 `1`。
   - K90（`iPhone18,3`，`HomeButtonType == 2`）发布 `/arm-io/mesa` 且省略 `mesaType`（`DeviceMesaType == 0`，`hasPoseidonSupport == NO`）时，无需修改辅助功能 plist，系统自动选中 **`SBAccessibilityMesaUnlockTrigger`**（`0x2243e9ae4`）。
4. **即时解锁意图（`intent = 3`）**：`SBDashBoardMesaUnlockBehavior::handleBiometricEvent:`（`0x224969e74`）收到事件 `4` 后调用 `[trigger bioUnlock]`。`SBAccessibilityMesaUnlockTrigger::bioUnlock` 在锁屏显示主页面时返回 `1`，驱动块 `sub_22496A26C` 构造 `source = 23`（`0x17`，Mesa）、`intent = 3`（解锁并收起锁屏；`bioUnlock` 返回 `0` 则为 `intent = 2` 就地认证）的请求。若误设 `mesaType = 2`，系统改选 `SBZionUnlockTrigger`（`0x22493f1d8`），启动 0.375 秒按住计时器并在抬指时取消。

### 9.2 两段式 keybag 握手（`sls = 7` + 空口令 `kAKSUnlockDevice`）

反编译 `SpringBoardFoundation`、`MobileKeyBag` 与 `AppleKeyStore.flat` 确认了精确的 keybag 状态编码与解锁调用，修正此前对 `MKBUnlockDeviceWithACM` 的推测：

- **精确状态映射**：`SBFMobileKeyBagState::lockState`（`0x1c16b052c`）将 `aks_get_extended_device_state`（DER 键 `"sls"`）经查表 `qword_1C176E5D0[0..7] = {0, 2, 1, 3, 4, 5, 6, 7}` 映射，**`sls == 7`（`kMiniAKSLockBioUnlocked = 7`）直接对应 `lockState == 7`**；`isEffectivelyLocked`（`0x1c16b0498`，`(v0 < 7) & (0x46 >> v0)`）对 `7` 返回 `0`。`AppleKeyStore.flat` 同时在 `ss` 位掩码中定义了 `AKSIdentity.State.State.mesaToken = 0x0010`（bit 4）。
- **两段式解锁流程**：
  1. **阶段一（指纹会话置 `BioUnlocked`）**：`biometrickitd`/`libBKDM1` 完成一次 `forUnlock` 真实指纹匹配后，经受控内核通道通知 `MiniAppleKeyStore` 将处于「首次解锁后再锁屏」状态的系统 bag 转入 `sls = 7`、`ss |= 0x10`，保存本次一次性生物解锁令牌及过期时间，并调用 `aksPublishState` 广播 `kMiniAKSLockStateEvent`。
  2. **阶段二（SpringBoard 空口令消费）**：SpringBoard 收到事件 `4` 后进入 `SBFUserAuthenticationController::_evaluateBiometricAttempt:`（`0x1c170ca98`），先校验 `_isInBioUnlockState`（`lockState == 7`），再经 `_performNilPasscodeCheck`（`0x1c170c984`）→ `SBFMobileKeyBag::unlockWithOptions:error:`（`sub_1C16EB58C`）→ **`MKBUnlockDevice(NULL, opts)`** → **`aks_unlock_device(handle = 0, secret = NULL, len = 0)`**（`kAKSUnlockDevice` selector `0x09`，`secLen = 0`、`isACM = 0`）。
  3. **内核完成态切换**：`MiniAppleKeyStore` 一次性消费有效的 `sls = 7` 状态，将系统 bag 从 `sls = 7` 切回 `sls = 0`（已解锁）并清除 `ss` 中的 `0x10` 位。无有效 `BioUnlocked` 状态时，空口令 `kAKSUnlockDevice(0, NULL, 0)` 继续返回 `kMiniAKSReturnBadPassword`。

### 9.3 软件信任的策略边界

软件信任必须保持完整策略封套，遵循[原生对齐约定](../../AGENTS.md#6-根因定位与原生对齐约定)，不得退化为任意进程可写的裸布尔放行。落地约束如下：

- **会话绑定与调用者鉴权**：只有持有内核指纹控制面独占会话且具备 `com.apple.private.applemesa.allow` 权限的 `biometrickitd` 进程，在内核确认本次来自 `fingerpr_ann` TA 的真实匹配命中已录入身份且用途为解锁（`forUnlock`）后，才能触发内核态 `MiniAppleKeyStore` 转入 `sls = 7`（优先由内核驱动在验证 TA 匹配结果后直接调用 `MiniAppleKeyStore` 内部接口，不向用户态暴露单独的「置 `sls = 7`」ioctl）。
- **一次性消费与超时收回**：`BioUnlocked`（`sls = 7`）状态带短时有效期（并响应 `performDropUnlockTokenCommand`、锁屏事件与关屏事件），消费一次即清零，过期自动回退至 `sls = 1`（已锁定）。
- **保留全部原有安全约束**：`MiniAppleKeyStore` 继续强制首次开机解锁只接受密码（`unlocked_since_boot == false` 时拒绝转入 `sls = 7`）；失败次数（`failed_attempts`）、退避窗口（`backoff_until`）与最大尝试次数（`max_unlock_attempts`）跨进程与重启保持；新增、删除指纹或修改密码后立即吊销在途 `BioUnlocked` 状态并更新 `biometryDatabaseHash`。

### 9.4 在 Level 1A/1B 之上，锁屏解锁另需

- 内核 `MiniAppleKeyStore` 增加 `kMiniAKSLockBioUnlocked = 7` 与 `kMiniAKSStateMesaToken = 0x10` 状态迁移、内核内部受控授信入口，以及 `kAKSUnlockDevice(0, NULL, 0)` 对有效 `BioUnlocked` 状态的一次性消费逻辑。
- 内核指纹驱动在 `fingerpr_ann` 返回 `forUnlock` 匹配命中且通过身份/锁态检查后直接通知 `MiniAppleKeyStore` 置 `sls = 7`，并将结果交付 `libBKDM1` 发出 `matchResult:details:`（`BKMatchDetailUnlocked = YES`）。
- `loader` 发布 `/arm-io/mesa`（省略 `mesaType`），`init_mount.inc` 单文件 `bindfs` 暴露 `/usr/lib/libBKDM1.dylib`，`mkjobs.py` 注册 `com.apple.biometrickitd.mesa` 任务，[S33](2026-12-19-s33-passcode-ratchet.md) 软件密码继续承担首次解锁与改密。
- 钥匙串生物识别 ACL（`biometryCurrentSet`/`biometryAny`）在后续阶段通过扩展 `MiniAppleCredentialManagerCore.h` 的 `mini_acm_handle_verify_acl` 完成。

### 9.5 推进顺序与真机边界

离线阶段可先完成全部宿主测试与编译验证：`MiniAppleKeyStore` `BioUnlocked`（`sls = 7`）两段式握手及异常边界宿主测试、`MiniACM` 生物识别凭据分支宿主测试、`libBKDM1` 骨架与 3060 字节对齐数据生成测试，以及 APFS 持久化 SFS 映射与 `loadFromRegion` 编译检查。涉及真机的四项验证（第 8 节清单）及后续录入/解锁实测，执行前均先向用户确认。

## 10. 2026-12-25 至 12-26 实现与真机分批验证

获得真机验证授权后，按第 7～9 节架构在内核、用户态与打包脚本落地完整 Touch ID 软件栈（默认 `mesa=1`），经 6 组宿主单测（`test-annibale-fp.py`、`test-annibale-qtee.py`、`test-mini-aks.py`、`test-mini-acm.py`、`test-annibale-chip-sleep.py`、`test-bkdm1-align.py`）与五批真机轮次（`fp-stage1..3`、`fp-b2r1..3`、`fp-b3r1..3`、`fp-b4r1..3`、`fp-b5r1..3`）逐步打通并修正五项实测协议契约：

- **双监听器存储与 64 KiB 分块 APFS 落盘**：
  - `fingerpr_ann` 同时访问 `lid 0x0a`（`FSStorage`，读写 `/persist/fingerprint/*`）与 `lid 0x7000`（`GPFILE_SERVICE`，`cmnlib` 的 `qsee_sfs_*` 将加密模板写入 `app_fp_ios/`）。
  - `annibale_qtee_fs.inc` 与 `annibale_qtee_persist.inc` 同时承接两路监听器，按 64 KiB 分块同步写入 `/private/var/annibale/fingerprint/sfs_{a,b}.bin` 与 `persist_{a,b}.bin`，原厂 UFS `persist` 分区全程保持只读。
  - 内存 VFS 拒绝创建 `/data/vendor/fpdump*` 调试目录以保持 `bge_cal_directory` 指向 `/persist/fingerprint`，且对 `/persist/fingerprint/meta/bge_00000*` 的删除操作不写跨重启墓碑记录。
- **`keymaster64` 加载顺序与 QCBOR `uid = 501` 80 字节令牌链**：
  - `GET_AUTH_TOKEN_KEY`（`0x205`）要求 `fingerpr_ann`（Mink 应用名 `fingerprint`）先通过页对齐 `loadFromRegion` 驻留于 QTEE，随后执行两步共享 HMAC 协商（`0x20e`、`0x20f`）与跨 TA 密钥封装。
  - `keymaster64` 的 `GK_ENROLL`（`0x21001`）采用不定长 QCBOR map（`0xbf ... 0xff`），产出句柄持久化于 `/private/var/annibale/fingerprint/gk_ios_501.bin`（112 字节）。
  - `fingerpr_ann` 的 `exec_verify_auth_token`（`cmd 312`）请求体为 80 字节（偏移 `+4` 为 1 字节版本 `1`、偏移 `+8` 为 69 字节 `hw_auth_token_t`、偏移 `+76` 为长度 `69`），已在真机通过验签。
- **Goodix `0xd2` FOD 按压联动与 `nodevis.c` v3 单调节点契约**：QFS4008 配置 `intr2-side-config = "TIC"`，手指落入 `TEAV` 超声波采样窗 `(479, 1817)–(675, 1999)` 时，`annibale_goodix.c` 下发 `0xd2`（`GOODIX_CMD_FOD_ATTN`）拉动硬件 `TIC`/`INTR2` 线并保留真实触点坐标，`fp-b4r1` 实测首次完成超声波特征入库并触发设置页录入震动（`cap = 2, pct = 6%, rem = 14/16`）。随后定位设置闪退来自 `BiometricKit` 的 `nodevis.c`（`sub_1CB07A5CC`）要求每次 `pullAlignmentData` 的 `num_nodes` 严格单调递增 `+1`（`new_node_idx == num_nodes - 1`），`bkdm1_alignment.h` 改为逐次递增 1 个节点后闪退消除。
- **出厂 13 基向量 BGE 矩阵被删根因**：`fp-b5r2` 追踪确认连续报 `cap = -2`（「完全覆盖主屏幕按钮」）的原因是出厂 UFS `persist` 分区的 4 份超声波背景回波减除矩阵 `bge_00000{0,1,2,3}00.dat`（各 `152,392` 字节，`OS3.0.24.0` 产线标定）采用 13 基向量，而 `OS3.0.303.0` 版 `fingerpr_ann.elf` 将小米策略 `0x23b`（`SCAN_POLICY_BGE_CALIB_NUM_BASIS_VECTORS`）固定为 20，在 `load_bge_bins`（`cmd 384`）校验 `13 != 20` 时将 4 份旧文件全部删除，导致内存无裸玻璃背景减除矩阵。
- **`fp-b5r3` 分阶段 `PANEL_ID="P11"` 与裸玻璃校准实测闭环**：
  - `annibale_fp_km.inc` 改用分阶段 `open_framework_ver`（`cmd 379` v2），在 Stage 1 初始化配置表后、Stage 2 `Ontario_Initialize` 读取面板参数前经 `set_config_value_ver`（`cmd 303` v1）写入 `PANEL_ID="P11"`。`fp-b5r3` 初始化诊断返回 `bytes=0 pkts=0`，该轮无法据此判断固件内部报错是否消失。
  - 检测到 `bge_00000{0,1,2,3}00.dat` 缺失且无手指按压（`fod_down == 0`）时，驱动自动调用 `exec_calib_and_test_ver`（`cmd 335` v1，`test_id = 0` 与 `test_id = 16` `bge_engine_calibration`，`buf_ver = 11`，长度 268 字节）。
  - `fp-b5r3` 真机首次 `fptool probe` 经 16 轮裸玻璃采样生成 4 份 20 基向量 BGE 矩阵（单文件 `234,376` 字节，`persist_a.bin` 共 `939,757` 字节落盘 APFS）并以 `iters=4` 载入内存；第二次 `fptool probe` 耗时 `938 ms`，直接以 `load_bge_bins st=0 prog=1000 iters=4 has_bins=1` 载入全部矩阵且零 `unlink`，探针结束后传感器断电回归 `powered=0`。
- **`fp-b6r1..3` 屏下定位指示器与按压引导**
  - `fp-b6r2` 首次接入屏下指纹标，启动报告结束后出现 SpringBoard 重启。`fp-b6r3` 在第一阶段实测图层中心为 `(201, 664) pt`。`inject_sb26_fod.c` 使用 `CALayer` 绘制，由 `com.annibale.fp.hud` 通知控制隐藏、待按压和按压高亮。
  - 预置 `com.apple.biometrickitui.plist` 的 `hideEnrollTapScreenMessage = true`，关闭无实体 Home 键机型误触非感应区时的 `TOUCH_AND_COVER` 弹窗。
- **`fp-b7r1..3` 第一阶段采集与第二阶段无响应**
  - 扩展 QTEE 消息缓冲区至 `131072` B，打通 `cmd 367` v3（`max_pay = 65300`）与 `debug_lite` `0x05` CSI 帧解析（`kern.annibale.fp_log`）以及 `cmds 362..365`、`cmd 358` 抬指钩子。
  - `fp-b7r1` 第一阶段完成时记录 `pct=100 rem=0/16 done=1`，随后查到 1 个身份。该轮在进入第二阶段后无图标，切回 iOS 时身份数已变为 0，删除发生的时刻和调用方待确认。
  - `aline_mlut_write_persist_buff` 写入 `/data/vendor/fpdump/qfs4008/aline_mlut/aline_bin.dat` 时被目录规则拦截并报 `0x90003`。`annibale_qtee_fs.inc` 将该子路径映射到 `/persist/fingerprint/aline_mlut`，纳入 `persist_{a,b}.bin`。`fp-b7r2` 已完成第一阶段，日志中可按时间戳去重的 12 次成功采样质量值为 `303323..568805`。
  - 从 `BiometricKit`（`0x1cb08aa90`、`0x1cb08ade8`）、`BiometricSupport`（`0x229506b6c`、`0x22950755c`、`0x2294f4b10`）与 `BiometricKitUI`（`0x248a630f4`、`0x248a63374`、`0x248a63b8c`）可定位扩展录入和失败处理分支。`fp-b7r1` 缺少服务端实测，无法确认是否因 `currentAccountUserID` 返回 `0` 而以 `0x105` 中止。
  - `initMatchOperation:filter:options:client:` 含客户端权限检查（`0x229506f84`）。`selectedIdentitiesBlob`（`0x229506c70`）前 4 字节是 `uint32_t count`，后接每项 20 字节的身份数组。`fp-b7r2` 未取得设置发起的扩展请求返回码。
  - `fp-b7r3` 已修正身份数组偏移并调整扩展录入参数。第一阶段完成时记录 `pct=100 rem=0/15 done=1`。随后查询时 `identities=1 active_op=0 powered=0`。独立探针运行时身份列表已空，无法复现此前设置发起请求时的条件。
- `fp-b8r2` 已完成设置页录入，`fp-b9r1` 和 `fp-b9r2` 已验证跨重启保持。锁屏复测见第 10.6 节。应用认证和双系统隔离待验。

### 10.1 第二阶段录入诊断

`fp-b7r1..3` 均缺少服务端收到扩展录入请求后的返回记录。23G90 的 `enrollOperation:finishedWithIdentity:` 在显示教程后检查 `bkDevice` 并尝试启动扩展录入。采集记录需覆盖第一阶段结束到教程出现的时段。点击「继续」时能看到录入页，仍需确认扩展请求是否送达服务端。

`fp-b8r1` 复用 `12377-touchid19` 和 `fp-b7r3` 的启动参数，仅在打包时指定 `TOUCHID_TRACE=1`。两份辅助盘的 776 个条目中只有 `/lib/libBKDM1.dylib` 不同。关闭诊断后编译的插件与 `fp-b7r3` 的 SHA-256 相同。

- 按 `bkdm1.log` 的进程号、开机时间和操作序号，对照录入完成回调、请求返回、队列、身份计数、预热、图标通知及取消顺序。若记录中缺少 `server.ready`，先确认诊断插件已载入及日志可读。
- 若只见入队，核对前一操作结束后的队列切换。若进入 `match.command`，区分 `match.list` 查询失败、空列表、预热失败与操作取消。`match.hud.ready` 只记录通知结果，图标显示另由用户确认。
- 轮次记录在 `docs/progress/evidence/k90auto/kernel-12377-touchid19-fp-b8r1/`。界面取消后的自然断电单独复核，手工收尾前先读传感器状态。
- 两次启动都记录了 `server.ready identities=0`，见 `bkdm1-startup.log`。第二次启动留在首次密码锁屏，传感器待机时 `powered=0 fw_open=0`。

### 10.2 fp-b8r1 真人录入与第二阶段失败

2026-12-26，用户多次尝试后完成第一阶段，第二阶段无图标，按压无响应。以下时间均为开机后的毫秒数。原始记录在本轮 `phase2/`。

| 时刻 | 现场记录 | 结论 |
|---|---|---|
| 352433～352436 | `fp-log.txt` 的 `done=1` 和 `bkdm1.log` 第 18 行的 `committed=1` | 驱动已提交第一阶段结果 |
| 352436 | `enroll.catalog properties=0x105 save=0 identities=0` | 更新身份属性失败。保存调用返回成功，完成后服务端身份数仍为 0 |
| 352437 | `enroll.callback.sent`、`queue.switched running=0 queued=0`、`cancel.reply rc=0` | 已向客户端发送结果，第一阶段退出，传感器断电 |
| 352461 | `match.init.result rc=0`、`match.start identities=0`、`match.started rc=0x101`、`match.reply rc=0x101` | 扩展录入请求已到达并通过初始化，在进入驱动前退出。未进入等待触摸或发送图标通知的步骤 |

`status.json` 中驱动仍有 1 条身份，`powered=0 fw_open=0 active_op=0`。本次失败时队列为空，取消请求已在扩展请求到达前结束。无需在该页面继续按压。

- **第一次错误**。23G90 的 `updatePropertiesOfIdentities` 在身份数为零时直接成功。内置传感器分支查找配件失败返回 `0x105`。该轮插件从内核同步身份前未调用基类的 `cacheAccessories`。
- **保存后计数归零**。`saveCatacomb` 会重读用户组件状态。`readCatacombState` 清除没有对应组件的内存身份。该轮插件依赖已有文件名包含十进制用户编号，原生文件名用 `user_%08x.cat`。`catalog-check.json` 显示采样时目录尚未建立。首条身份保存前依赖已有文件会遗漏该用户。
- **第二阶段**。`startMatchOperation:` 的身份检查早于 `performMatchCommand:`。`0x101` 与零身份相符。仅凭 `save=0` 无法确认保存了该用户的记录。
- **第一阶段**。环形日志保留的最后 21 条 `enroll_step` 中有 20 条返回负值，14 条的 `sub=-25`。`fp-b7r3` 可见的 17 条中有 4 条返回负值，没有 `-25`。本次从图标就绪到提交约 97.6 秒，前段采样已被覆盖。
- **同次按住时的重采**。`fp-rejects.txt` 中共有 48 条 `sub=-25`，其中 38 条发生在重采。驱动把大部分负值交给同一条重采逻辑，用户态按覆盖不足显示这类提示。`-25` 的含义仍需核对，无法据此确定是覆盖不足或图像质量问题。
- **退出后的记录**。`phase2/bkdm1-after.log` 中，熄屏后收到 `remove.request`，驱动返回 `errno=0`，服务端返回 `rc=0`，身份计数归零。此前的身份数差异出现在这次删除请求之前。

### 10.3 fp-b8r2 身份登记与首条记录保存

23G90 的 `saveCatacombForIdentity:` 为指定身份选择用户组件。`getCatacombSaveListForComponents:list:` 对显式组件追加主组件，对未指定组件的保存先调用 `readCatacombState`。`catacombFileNameForComponent:` 为两者生成 `user_%08x.cat` 和 `master.cat`。

- 启动先调用 `cacheAccessories`，再从驱动同步身份。同步只更新内存，查询错误返回调用方。录入时先更新属性，再按身份保存，核实两个文件及对应身份可读后才发出完成通知。
- 扩展录入要求请求携带指定身份和扩展标志。锁屏与应用认证沿用系统的失败计数策略。新增 `enroll.step` 日志按上层采集请求记录返回值和剩余步数，便于对照驱动环形日志。
- 对照 `fp-b8r1`，内核、启动参数和启动卷一致。辅助盘 776 个条目中只改变 `libBKDM1.dylib`。7 组宿主测试成功，含 [Catacomb 元数据回归](../../hackios-xnu-userland/tools/tests/test-bkdm1-catalog.py)。宿主桩只验证插件调用与错误处理，原生归档和真实录入仍需上机验证。
- 轮次目录为 `docs/progress/evidence/k90auto/kernel-12377-touchid19-fp-b8r2/`。检查 `catalog.accessories`、`enroll.properties` 和 `enroll.save` 的返回值，确认 `enroll.catalog` 与 `match.start` 的身份数一致。进入 `match.command` 后，继续核对传感器预热、图标通知和实际按压。
- 启动后 `catalog.accessories rc=0`、`server.ready identities=0`，与上一轮退出后的驱动计数一致。启动检查时传感器断电，SpringBoard、cameracaptured 和 biometrickitd 的进程号稳定。
- 真人复测时，`phase2/bkdm1-delta.log` 记录第一阶段 36 次采集返回，其中 `cap=-25` 21 次。从首次图标就绪到提交用时约 80 秒。用户在第二阶段看到中心区域已填满，能继续按压。
- 属性更新和保存均返回 0，`phase2/catalog-check.json` 确认主组件和用户组件均已写入。扩展录入开始时身份数保持 1，`match.command extend=1`、`match.warm errno=0` 和 `match.hud.ready rc=0` 均已记录。
- `phase2/bkdm1-delta-window.log` 显示扩展录入已收尾，传感器在 305473 ms 断电。设置页保留并能识别该指纹。此次已验证设置端的阶段切换，锁屏认证单独验收。

### 10.4 设置可识别，锁屏仍提示输入密码

用户输入密码后再次锁屏，按压指纹仍提示需要密码。`fp-b8r2/lock-observation/` 中的 `lock-windows.json` 按操作起止时间区分了 7 个锁屏请求。每次都查到 1 条身份且预热成功。驱动在这些窗口内没有匹配结果和采集诊断记录，无法由请求数推算按压次数。

同一段 `fp-ring.json` 在设置页普通匹配期间记录 3 次命中、1 次未命中。系统日志中的 `BeforeFirstUnlock` 来自蓝牙进程，不能用来判定锁屏要求密码的原因。

改密后再次出现密码提示和震动。`lock-observation/after-change/` 中，上一次普通匹配命中在 516241 ms，后续两次锁屏请求分别起于 524728、526224 ms。两次均预热成功并发出图标通知，随后被取消。驱动在这两个时段内均未记录匹配结果。

`system-event-meaning.json` 中的 `touchIDs` 是 `backboardd` 触控统计。触觉相关日志来自 [boost_enable](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_haptic.c) 的电源操作，无法确认触发震动的具体事件。

第 8 批包含 `fp-b8r1` 的两次启动和 `fp-b8r2` 的一次启动。第 9 批复用相同的内核、认证策略和采集参数，仅增加等待触摸结束、操作取消、驱动返回及锁定状态的脱敏诊断。关闭诊断时插件与上一轮常规构建逐字节相同。

- `match.contact` 代表驱动报告手指到位，`match.fingerOn` 是发送给客户端的触摸通知。二者均发生在最终结果回调之前。
- 按同一进程和操作序号核对 `match.submit` 与 `match.return`。若操作已取消，需对照返回与取消顺序。若驱动返回错误，先核实该错误的来源。
- `match.callback` 记录交付给客户端的结果类别。锁屏实际状态单独验收，冷启动首次解锁始终由用户输入密码。

### 10.5 fp-b9r1 首次触摸弹出密码页

`docs/progress/evidence/k90auto/kernel-12377-touchid19-fp-b9r1/lock-observation/` 保存本轮操作序号、锁屏事件和时钟换算。`clock-anchors.json` 用 17 个驱动事件与系统时间对齐。18:22:29 之前部分系统日志缺失，操作顺序按 `bkdm1-latest.log` 和 `fp-events-latest.json` 核对。

- 重启后服务与驱动都保留了 1 条身份。用户首次用密码解锁后，系统已报告本次启动成功解锁过，失败次数未达上限。首次重新点亮后约 1.89 秒，服务才发出指纹图标通知。用户没有看到该次图标，图层是否实际显示待核对。
- 从设置返回后的首次触摸约在 18:22:05.91。服务先上报手指到位，10 ms 后收到取消，驱动返回 `ECANCELED`。后续请求约在 18:22:12.27 收到按压，18:22:13.79 匹配成功，18:22:13.93 系统报告已解锁。分开统计接触后取消和命中后收尾。
- 对照 23G90 的 `BKDevice` 状态转换、`_SBUIBiometricKitInterface` 的接触事件处理和 `SBDashBoardMesaUnlockBehavior` 的反馈分支，旧插件在满足生物识别条件时返回了空的设备状态。客户端把它解释为生物识别会话过期，在指纹结果返回前要求密码。
- `fp-b9r2` 只修正服务端状态转换。读取系统密码状态和剩余等待期，分别处理首次密码解锁前、失败锁定、等待期、配置关闭和查询失败。真实匹配和解锁仍由原有驱动与系统验证。复测结果见第 10.6 节。

### 10.6 fp-b9r2 首触解锁复测

`fp-b9r2` 与 `fp-b9r1` 的内核、启动卷和启动参数一致，辅助盘只有 `libBKDM1.dylib` 不同。7 组宿主测试成功，覆盖首次密码解锁前、锁定、等待期、功能关闭和状态查询失败。

- 重启后，驱动和服务端都保留 1 条身份。首次输入密码前，传感器匹配成功，系统仍保持锁定，未发放解锁或应用凭据。
- 首次输入密码后，连续 4 次锁屏的第一次触摸均匹配成功，系统均转为已解锁。4 次取消都在驱动命中之后，未再出现首次触摸后 6～10 ms 即取消的现象。
- `docs/progress/evidence/k90auto/kernel-12377-touchid19-fp-b9r2/lock-observation/windows.json` 按操作序号记录时刻。图标通知耗时从 `display on=1` 算起，解锁耗时从驱动报告手指到位算起。图标实际可见时刻和键盘是否出现仍需界面观察。

| 操作序号 | 亮屏至发出图标通知 | 手指到位至服务首次读到已解锁 |
|---|---:|---:|
| 5 | 1569 ms | 1595 ms |
| 8 | 1264 ms | 2027 ms |
| 11 | 1145 ms | 1047 ms |
| 14 | 803 ms | 836 ms |

### 10.7 取消录入后应用认证未启动

`fp-b9r2` 的 `app-auth-observation/` 记录一次录入被取消后的请求时序。`clock-anchors.json` 以 104 个设备时钟样本对齐本地时间，以下时刻为估算值。系统日志从 18:54:16 起连续，服务端记录覆盖此前的录入退出。

| 本地时间 | `bkdm1.log` 与系统记录 | 判读 |
|---|---|---|
| 18:41:17 | 取消录入，`queue.switched running=1 queued=0`，随后普通匹配入队未启动 | 驱动已断电，服务仍将录入列作当前操作 |
| 18:54:52、18:55:03 | 匹配初始化返回 0，`status=3 started=0 queued=2`，分别在 2、13 ms 后收到取消 | 两次均未进入 `match.command` |
| 18:56:18 附近 | 有锁定状态查询和系统认证界面活动，未见新的匹配请求 | 应用报告指纹异常的直接原因未记录 |
| 18:57:18、18:57:36 | 重新开启指纹支付时有状态查询，后续匹配入队 6 ms 后收到取消 | 仍被同一录入操作阻塞。系统记录未包含应用内部取消原因 |

`BiometricSupport` 在 `startBioOperation:` 中先把新操作追加到活动列表，再调用插件。`switchToNextBioOperation:` 每次取出最早的活动操作，列表清空后才释放当前操作。旧插件更新操作序号后，旧任务停止回调，但未逐次完成交接。`bkdm1.log` 中从首次开机至本次取消共有 24 次启动和 15 次切换，差额用于复核交接，实际列表长度待新日志确认。

### 10.8 第十批延迟与录入反馈对照

`fp-b10r1` 复用 `fp-b9r2` 辅助盘和启动参数。内核只在指纹服务初始化和采集期间向原调频器提交临时请求，结束即撤回，最长 2 秒。调频器仍执行电池和温度限制。用 `work op` 结束频率、上电到 `TEAV`、背景矩阵加载和匹配结果分别核验。

- `fp-b10r1` 两次只亮屏的对照中，发出图标通知分别用时 868、834 ms。正常首次密码解锁后前两次锁屏中，通知耗时 681、746 ms。计入未命中和重试，第一次接触到解锁分别用时 3707、3021 ms，单看最后一次接触会低估耗时。
- 操作 21 的预热开始后收到取消，传感器在取消后的第 11 ms 上电，直到屏幕熄灭才断电，多余通电 22482 ms。`fp-b10r2` 将服务端操作替换与驱动预热取消作为同一项生命周期修复，登记 `activeBioOpsQueue` 长度，在释放硬件操作前复核取消序号。
- `fp-b10r2` 的 `cancel-test/bkdm1.log` 中，397033 ms 收到取消录入，397034 ms 活动、运行和等待操作均归零，397044 ms 开始普通匹配。402706 ms 成功命中并回调，用户确认设置页已高亮原指纹。该轮验证了取消录入后恢复普通匹配。第三方应用认证仍待单独复测。

### 10.9 录入重采和定位标时序

同版 OTA 的 `/lib64/libqc_hal.so`（odm 分区）将 `-3` 标作 LowCoverage，`-5` 标作 LowQuality，`-16` 标作 HoldFingerOnSensor。该状态表没有 `-25` 的独立名称。现有驱动没有可调的图像质量或指纹匹配门槛，成功和提交均取决于固件的实际返回。

- 驱动控制的是接触稳定时间和同一次按住的重采。录入等待接触满 140 ms 且相邻采样间触点变化不超过 8 像素，等待上限 240 ms。匹配用 125 ms 和 220 ms。录入每次按住最多尝试 4 次，重采前等待 40 ms。420 ms 只用于短按错误分类。
- `fp-b8r1` 和 `fp-b8r2` 分别保留 34 和 37 次紧接 `-25` 的同次按住重采，全部仍为 `-25`。前者额外耗时合计 2291 ms，后者 2511 ms。仅统计日志中可配对的相邻记录。
- 离线候选 `fp-b10r3` 遇到该返回值就保留本次结果并等待重新放置手指。覆盖不足和图像质量低仍可在按住期间重采。单独的剩余步数或质量读数不能决定录入成功。该候选未上机。

### 10.10 fp-b10r2 第二枚指纹进入扩展录入时读到空目录

`fp-b10r2/second-finger/bkdm1-delta.log` 覆盖从第一阶段提交到用户退出后的删除。用户观察到第二阶段中圈没有填红、定位标缺失，返回列表仍有 `Finger 1`。本次故障点与第 10.2 节不同。

| 开机后毫秒 | 服务端与驱动记录 | 判读 |
|---|---|---|
| 692354～709111 | 初始 1 条，`enroll.done committed=1`，属性更新、保存、目录回读均成功，身份共 2 条 | 第一阶段采集已完成，队列正常清空 |
| 709132～709135 | 用户目录查询先返回 2，`match.init.result rc=0`，`match.start identities=0`，启动返回 `0x101`，随后又查到 2 条 | 扩展录入在驱动调用前退出。`fp-events.json` 显示 709089 ms 关闭的传感器直至删除时才重新上电。未取得界面绘制记录 |
| 764368～765106 | 收到删除请求，驱动返回成功，`remove.reply rc=0 identities=1` | `status.json` 中驱动也只剩 1 条。记录不含指纹身份，无法从显示名称确认保留的是哪一枚 |
| 765108 起 | 同一进程多次查询得到 1、2、1，普通匹配从驱动读到 1 条 | 需要区分系统归档和驱动实际计数。服务日志在 786673 ms 达到容量上限 |

23G90 的 `checkCatacombForUser:` 在用户组件存在但尚未装载时重新读取归档。`loadCatacombForComponent:` 会先清空该用户的内存列表。旧插件始终只报告文件存在，未传达已载入与删除后待保存的状态。`getCatacombSaveListForComponents:list:` 在常规删除后的保存中依赖待保存标志。反复装载旧归档可以解释计数波动，原轮未直接记录各次装载的起止。

`fp-b10r3-catalog` 是未上机的离线候选，复用 `fp-b10r2` 内核，仅更新辅助盘中的 `libBKDM1.dylib`。该版用系统目录锁保护读取，按加载、移除与保存结果更新用户组件状态。诊断日志达到容量上限后保留上一份并继续写入。出现下述计数归零后暂停切换。

### 10.11 追加指纹后原指纹消失

用户确认 `Finger 1` 是未完成第二阶段的新指纹。第一次重进时这枚新指纹消失。再次添加时中圈仍未填红，退出后只见新指纹，再次进入列表为空。以下读数都来自 `fp-b10r2`，期间没有换载荷。

| 时间或记录 | 已确认的事实 | 尚缺的信息 |
|---|---|---|
| 开机后 689581 ms | 追加前设置页匹配成功，服务回调含身份 | 只确认当时原指纹可识别 |
| 764368～765106 ms | `remove.request`、`catalog.check rc=0`、`remove.command`、`remove.driver errno=0`、`remove.reply rc=0 identities=1` 依次出现 | 这次由客户端删除入口发起。日志没有记录目标，无法确认涉及哪一枚。系统界面取消录入也可能发出请求 |
| 19:48:51 左右 | `second-finger/late/fp-events.json` 中另一轮采集达到 `pct=100 rem=0/15 done=1`，约 3.8 秒后传感器再次上电，759 ms 后断电 | §10.10 的服务日志已满。没有本次的目录保存、删除和固件枚举返回值，不能靠通电时长判定操作类型 |
| 19:49、19:51:07 | 驱动报告 0 条。后一次 `powered=0 fw_open=0 active_op=0`。状态查询只读内存计数 | 未重新打开固件。身份索引、两份 SFS 和两个系统归档文件均存在，只查了文件大小，无法判断原模板是否仍在 |

23G90 的 `syncTemplateListForUser:`（`0x22950cc64`）会要求驱动删除系统目录里找不到的身份，也会移除驱动列表里缺失的系统身份。这个分支直接调用 `performRemoveIdentityCommand:`。第 10.10 节有记录的删除发生在 `catalog.check` 返回后，不能据此认定自动同步执行了删除。

上机版 `fp_sync_ta_enrollee` 在固件枚举返回非零状态时会清空并保存驱动索引。列表不完整时也会删除缺项，并为未关联的槽位分配新 UUID。`fp_ioctl_delete` 仅按 UUID 选择记录，未核对所属用户，固件报错后仍会移除索引。上述行为都能造成两端记录不一致。现有日志无法确定哪条路径导致本次归零。

该轮已保留现场。后续测试从重新录入首枚开始。复测时须核对第二枚录入前后首枚仍可识别，取消第二枚后退出重进、重启均只保留首枚，完成两阶段后两枚可分别识别。目录与固件不一致时停止操作，保留原始数据。

### 10.12 指纹索引保护与离线对照

从内核 `bcc35904` 提取旧版 `fp_sync_ta_enrollee`，使用两条模拟身份和相同的固件回复，与工作树中的 `fp_verify_enrollee` 对照。结果保存在 `fp-b10r2/second-finger/offline/compare-ids.log`。实验只验证索引处理，未访问手机。

| 模拟的枚举结果 | 旧版返回值、剩余记录、保存次数 | 修改后返回值、剩余记录、保存次数 |
|---|---|---|
| 固件状态为 -1 | 0、0 条、1 次 | `EIO`、2 条、0 次 |
| 枚举成功但为空 | 0、0 条、1 次 | `ESTALE`、2 条、0 次 |
| 仅返回第二个槽位 | 0、1 条、1 次 | `ESTALE`、2 条、0 次 |

这三项实验能复现驱动索引丢失。真机最后一轮缺少枚举返回值，原模板的去向仍未确认。

- [驱动索引](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_fp_ids.inc)在读取时检查校验值、用户、槽位和 UUID。列举只返回已提交的索引。启动采集前比对完整槽位集合，缺项、多项、重复项或无效响应均返回错误。
- 按 UUID 删除时同时核对用户。录入和删除在固件确认、SFS 写回和预期槽位集合核对成功后才保存新索引。固件已变更但索引写入失败时，仍需处理两端差异，不能承诺跨存储原子提交。
- [指纹服务](../../hackios-xnu-userland/userland/src/services/bkdm1_catacomb.inc)通过原生目录锁保护加载、读取和发布。启动时读取系统归档，再逐项核对驱动记录。数量或身份不一致时停止同步和采集。发布失败时保留既有数据，停止自动删除。未完成发布的固件记录可能需要另行处理。
- 诊断版只记录删除目标是否为本次服务启动后最近发布的身份。诊断日志达到上限后保留前一份。常规构建关闭这些记录。

8 组宿主测试成功。[驱动测试](../../hackios-xnu-kernel/tools/tests/test-annibale-fp.py)覆盖枚举报错、槽位缺失、跨用户请求、删除失败、写入失败和重载。[服务测试](../../hackios-xnu-userland/tools/tests/test-bkdm1-catalog.py)覆盖第二枚取消后保留原身份、同数量不同身份、重载时并发读取、归档保存失败与重试。

隔离编译的内核沿用 `fp-b10r2` 的采集重试参数。常规和诊断插件均编译成功。独立打包时另外三个程序重新编译，逐项核对后复用本轮基线程序，重新生成辅助盘。776 个条目中只剩 `/lib/libBKDM1.dylib` 有差异。构建摘要见 `second-finger/offline/offline-ids.json`。本次未上机，未恢复或清除任何真实指纹。

`second-finger/offline/` 保留本轮辅助盘和采集参数、索引保护候选内核及辅助盘，用于复核单项差异。`guide.patch` 单独保留提前显示定位标的试验改动。完成追加录入与取消回归、确认可复现后可清理这些本地输入。

### 10.13 第十一批指纹目录启动验证

`fp-b11r1` 使用第 10.12 节的候选内核，正常打包后核对辅助盘，776 个条目的内容与元数据均和离线候选一致。该轮指纹服务初始化失败，20:23:54 至 20:26:02 产生 13 份崩溃报告。已退回空闲 loader，启动卷常驻区为空。

- 抽查两份报告，均为 `EXC_BREAKPOINT / SIGTRAP`，调用栈为 `biometrickitd+0x16e0` 和 `+0x1378`。23G90 的 `+0x16d8` 加载 `Failed to initialize biometrickitd`，随后调用 `__os_crash`。该分支在没有模块初始化成功时触发。
- 插件初始化遇到目录错误时返回空对象，唯一模块随之退出。异步日志只写入 `catalog.accessories rc=0`，本轮具体的目录返回值未留存。旧日志已正常轮转至 `bkdm1.log.1`。
- `fp-b11r2` 只更新指纹插件的启动处理。仅在服务初始列表为空、系统解档出身份且驱动成功返回空索引时，调用 23G90 的 `clearTemplateListForUser:`（`0x22950c05c`）释放刚载入的内存对象。该方法只操作服务内存，不写归档或删除固件模板。新录入前驱动仍会核对固件槽位集合。
- 索引读取失败或非空身份不匹配时，服务保留具体错误，拒绝使用未核对的身份并保留监听进程。8 组宿主测试成功。诊断记录只保留状态、计数和返回值。

`fp-b11r2/bkdm1-startup.log` 首次记录到 `catalog.unbound archived=1 driver=0`。系统归档仍有一条记录，驱动索引为空。单靠这条记录无法确定原指纹的归属或固件中还有多少模板。

| 设备毫秒时间戳 | 服务端状态 |
|---|---|
| 278217 | 加载、同步和目录检查均返回 0，`server.ready identities=0` |
| 299547 | 首次出现 `locked=0 firstUnlockDone=1` |
| 299579、299639、305336 | 重载带回一条旧记录，三次均为 `catalog.verify rc=0x46 local=1 driver=0`。`0x46` 对应 `ESTALE` |

23G90 的 `loadCatacomb`（`0x229511770`）按组件存在标志调用 `loadCatacombForUser:`。即使之前已设置加载标志，首次解锁仍可触发完整重载。第 2 轮只处理了服务启动时加载旧归档的情形。20:31:46 至 20:32:10 的三次采样中，指纹服务及系统进程均保持运行。

`fp-b11r3` 改在每次加载时核对加载前的内存列表与驱动读取结果。两者均为空时才释放刚从旧归档解出的对象。已有活动身份时先核对驱动，结果不符就停止重载。首次解锁重载的宿主用例在前版失败，修改后成功。

`fp-b11r3/bkdm1-startup.log` 中，25659 ms 启动时记录 `server.ready identities=0`。48656 ms 首次解锁后，48683 ms 再次读到 `archived=1 driver=0`，随后 `catalog.load rc=0 flags=0x2 count=0` 和 `catalog.sync rc=0`。48729 ms 两次查询均为 0 条。20:35:42 至 20:36:07 的三次采样中，指纹服务、SpringBoard、backboardd 和 cameracaptured 的进程号不变，未见 GPU 停转。

111654 ms 再次检查目录时 `catalog.check rc=0`，见 `fp-b11r3/enrollment/bkdm1.log`。后续人工试用反馈未再报告异常。现有采样未覆盖第二枚完整录入和取消后的逐枚识别，两种情形仍需分别验收。

### 10.14 从旧版升级首次开机录入失败（`v0.3.5 -> v0.3.6`，GH `#79-3`）

`6e070a27` 用 `fp_verify_enrollee()` 替换 `fp_sync_ta_enrollee()` 后，[指纹索引校验](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_fp_ids.inc)对 `QFP_CMD_RETRIEVE_ENROLLEE_VER`（`cmd 325`）返回的任意非零状态一律报 `EIO`。开发机在 `fp-b11r3` 时已有既有 `sfs_a.bin` 与 `persist_a.bin`，未覆盖首次空库路径。

用户从 `v0.3.5` 升级至 `v0.3.6` 并保留旧 `darwin_var` 时，`/private/var/annibale/fingerprint` 内尚无任何 `sfs_{a,b}.bin`、`persist_{a,b}.bin` 或 `identities.bin`（`fp_ids.count == 0`）。首次进入设置录入指纹时，`QFP_CMD_SET_STORAGE_PATH_VER`（`cmd 340`）允许高通空库状态 `[-307..-300]`（`fp_ta_db_status_ok()`），但随后的 `fp_verify_enrollee()` 拒绝同一区间状态并立即以 `EIO` 中止 `ENROLL_BEGIN`，界面在约 0.5 秒后弹出「失败，无法完成触控 ID 设置」；失败断电顺带把新生成的 `persist_a.bin` 与 SFS 快照落盘，因此重启一次后恢复正常。

本次修复两处根因并补齐打包清单与宿主单测：

- [指纹索引校验](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_fp_ids.inc)在 `fp_verify_enrollee()` 中，仅当本地索引为空（`expected == 0`）且固件传输成功、返回高通非致命空库区间 `[-307..-300]`（`fp_ta_db_status_ok(st)`）时，将其视为 0 条已录入模板并清零 `fp_authenticator_id`；只要已有已录入身份（`expected != 0`）或状态落在区间之外（如 `-1`），仍严格返回 `EIO` 且保持原索引不变。
- [指纹驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_fp.c)在 `fp_ensure_session_ready()` 首次完成 20 基向量裸玻璃 BGE 校准后立即调用 `annibale_qtee_vfs_flush_apfs()` 落盘 `persist_a.bin`，不等待后续断电才写入。
- [Touch ID 打包配置](../../tools/k90auto/package_touchid.py)补全 `HEADERS` 中遗漏的 `userland/src/services/bkdm1_policy.h`，确保增量构建正确追踪策略头变更。
- [内核宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-fp.py)新增空索引下 `-304/-307/-300` 放行、`-1/-308/-299` 拒绝以及非空索引下 `-304` 拒绝并保留原索引的 ASan+UBSan 用例。

### 10.15 首次录入在采集前因连续内存不足失败

2026-12-28，K90 在 [S39 本机认证回归](2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#64-未设置密码时仍出现密码输入框)的同一次开机中设置了密码。此时 `has_pin=1`，尚未录入指纹。机主点「添加指纹」后，设置在按压前提示「无法完成触控 ID 设置」。本轮内核为 `d1fdf6e6`，用户态为 `31f21d6`。

设置在 22:04:52.511、22:04:54.921、22:05:07.318 和 22:05:36.013 成功创建录入操作。四次请求分别在 85、95、76、68 毫秒后由 `biometrickitd` 报告 `BKDM1: ENROLL_BEGIN failed errno=12 ta=0`，即 `ENOMEM`。设置随即收到 `0xc`，未进入采集。

最后一次请求的内核日志显示，传感器上电后，`vm_page_find_contiguous(num=729,low=0)` 两次扫描均未找到所需连续页，随后出现 `work op=1` 和传感器断电记录。[录入初始化](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_fp.c#L229)首次打开 `fingerpr_ann` 时，[固件加载器](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_qtee_compat.inc#L261)按镜像长度[申请物理连续内存](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_qtee.c#L402)。镜像长 11,939,928 字节，按本轮 16 KiB 页对齐恰为 729 页。已装入的同名镜像在后续会话复用。

原始记录见本地 `docs/analysis/local/2026-12-28-issue90/s39-fp-2206/` 的 `aks.json`、`failure.log` 第 4407～4414 行及 `enroll.ndjson`。两份旧 `bkdm1.log` 均未匹配本轮指纹服务进程，本次依据系统统一日志和内核日志判定。

### 10.16 开机预留指纹固件内存

启用指纹且设备节点创建成功后，[指纹驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_fp.c#L1123)在开机阶段读取固件头，按分段镜像长度申请连续页。此时不启动传感器。首次录入或匹配时，[固件加载器](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_qtee_compat.inc#L275)重新核对镜像长度，将分段内容写入预留区。写入成功后才向 ShmBridge 注册，后续会话复用已装入的镜像。

只有 `fingerpr_ann` 可以使用这块预留区。分段读取失败时保留内存以供重试。若页对齐后的镜像大小发生变化，先释放尚未注册的旧预留区，再按新尺寸分配。开机时预留失败会记录错误码，首次使用时仍可尝试分配。

[宿主回归](../../hackios-xnu-kernel/tools/tests/test-annibale-fp.py)模拟开机后连续内存分配失败，验证预留区隔离、分段读取中断后的重试及重复加载。18 项专项测试成功。测试内核以 `d1fdf6e6` 为基线，沿用第 10.15 节的辅助盘、启动卷和启动参数。构建与测试记录见本地 `docs/analysis/local/2026-12-28-issue90/s39-fp-2206/` 下的 `xnu.log`、`fp-tests.log` 和 `kernel-12377-s39-fpres-local/manifest.json`。

同日第二轮 `reuse-s39-fpres1` 在 K90 上从内存启动。开机时记录 `image=11939928 bytes=11943936 err=0`。进入设置并点「添加指纹」后，固件加载记录为 `reserved=1`，驱动随后报告 `enroll_begin`，设置显示等待按压页面。取消后传感器断电。第三轮中，机主完成首枚指纹录入，[应用预检](2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#68-录入指纹后的真机回归)确认指纹认证已可用。原始记录见同一批次 `reuse-s39-fpres1/run/` 下的 `s39fp-monitor.log` 和 `s39fp-start.png`。

## 11. 锁屏误触与熄屏按压唤醒

2026-12-26，核对内核 `6e070a27`、用户态 `ea58f63a` 和 K90 原厂触控模块。第 12 批先验证锁屏触点分流，再验证熄屏唤醒。

### 11.1 锁屏指纹区的滑动

修改前，锁屏指纹图标出现后，按住传感器附近移动手指会触发上下滑动。[指纹图层](../../hackios-xnu-userland/userland/src/inject/inject_sb26_fod.c)只负责绘制。[触摸队列](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_input.c)原先在 `touch_post` 中先将触点写入普通队列，再把同一触点送给指纹驱动。两条路径都能收到这次按压。

用 [input26 唤醒测试](../../hackios-xnu-userland/tools/tests/test-input26-wake-tap.py)的宿主桩模拟从指纹区中心上移约 60 像素再抬起，普通 HID 事件依次为按下、移动、抬起。单独送入移动事件也会开始一次触摸，因为 [send_touch](../../hackios-xnu-userland/userland/src/services/input26_touch.inc) 会为尚未按下的触点补发按下事件。

`fp-b12r1` 在锁屏解锁请求有效、定位标可见且密码键盘未显示时，按落点决定每根手指的用途。判定范围沿用[驱动感应区](../../hackios-xnu-kernel/xnu/files/bsd/sys/annibale_fp.h)，已在采集窗四周各留 20 像素。区域内起按的手指保留真实采集事件，直到抬起都不向普通手势发送这根手指的事件。区域外开始的滑动跨过图标时继续原手势。密码键盘、其他手指与解锁后新按下的触点照常使用。

SpringBoard 通过 `SBLockScreenManager` 核对 `isUILocked`、`isLockScreenVisible` 和 `isPasscodeEntryVisible`。内核只接受 SpringBoard 的可见性更新，并要求指纹服务已发起锁屏匹配。图标每 2 秒刷新一次，连续 5 秒未收到更新时新触点恢复正常投递。现有触点的去向保持到抬起。

用户实测确认锁屏滑动误触消失。以下读数来自 `fp-b12r1/target-user.json` 和 `bkdm1-user-delta.log`。

- SpringBoard 有 4 组定位标显隐切换，返回值均正常。内核 5 次记录 `lock target=1`。
- 187345 ms 亮屏，188846 ms 通知显示图标，188848 ms 内核启用分流。192442 ms 锁屏状态已解除，192464 ms 传感器断电。
- 宿主测试还覆盖两根手指同时反向穿过感应区、解锁后抬手、显示超时与按住时熄屏。

### 11.2 熄屏时识别指纹区按压

原厂 `OS3.0.303.0.WPKCNXM` 的 `vendor_dlkm.img` 中，`lib/modules/goodix_core.ko` 的 SHA-256 前 16 位为 `988ed278285674a5`。本地复核输入为 `out/p13-ipa-vendor-dlkm/vendor_dlkm.img`。下表地址为模块 `.text` 偏移。

| 原厂函数 | 行为 |
|---|---|
| `brl_gesture`（`0xb3b0`）、`gsx_gesture_before_suspend`（`0x1722c`） | 单击与指纹按压有各自的手势开关。进入手势待机后允许触控中断唤醒系统 |
| `goodix_gesture_ist`（`0x16b0c`） | 读取 18 字节，区分单击 `0x4c`、指纹区按下 `0x46` 和抬起 `0x55`。按下分支可取得坐标、触点编号与覆盖信息 |
| `gsx_gesture_before_resume`（`0x17308`） | 退出手势待机时根据按压状态重新设置指纹传感器的触摸信号 |

修改前，[Goodix 驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_goodix.c)的 `goodix_rest` 只启用单击。`goodix_tapped` 读取 8 字节，只检查手势标志。用[待机测试](../../hackios-xnu-kernel/tools/tests/test-goodix-rest.py)的宿主桩分别送入三种带手势标志的报告头，均得到一次屏幕中心按下和抬起。恢复坐标模式还会复位触控芯片并释放指纹触摸信号。

[指纹驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_fp.c)在熄屏时取消采集并断电。`fp-b12r2` 在 iOS 允许轻点唤醒且有已登记指纹时，向触控芯片同时请求单击和指纹按压手势。组合手势未获确认时保留单击唤醒。冷启动首次密码、失败锁定和等待期沿用系统规则。

现有[待机实测](2026-12-23-soc-sleep-standby.md#107-触控芯片)中，正常扫描两次平均电流为 75、82 mA，单击手势待机为 60、66 mA。启用指纹手势后的电流尚未测量。优先验证拔线进入整片睡眠后能否被同一次按压唤醒、复位后能否确认持续接触、松手能否及时取消，以及非指纹区轻点、口袋误唤醒和待机电流是否受影响。

### 11.3 熄屏按压的验证条件与真机结果

- 手势报告只请求唤醒。输入服务仅在轻点唤醒模式下发送一次带唤醒标志的按下和抬起。若屏幕已亮，直接丢弃这条请求。
- 按压后 2 秒内恢复坐标模式，且恢复后 250 ms 内的首帧确认手指仍在感应区，才对本次触点沿用指纹分流。两项时限只约束唤醒后的触点处理。收到提前抬起事件时终止本次接续。
- 匹配仍依赖恢复后的真实坐标、锁屏发起的请求和固件采集。普通触摸、待机手势和指纹比对结果分别记录。14 组宿主测试成功。

`fp-b12r2` 已在 K90 启动，指纹服务正常加载 1 条身份。触控模式切到 `0xfe` 后记录 `goodix: fod wake armed pdc=1`，指纹传感器断电，触控芯片等待手势。

用户确认熄屏时按住已录入的手指可以直接解锁。`fp-b12r2/wake-final.json` 记录到两段指纹唤醒。每段都只出现一次 `goodix: fod wake down`，恢复坐标上报后均有 `contact=1 attn=1`，随后驱动命中并断电。

| 设备时间（ms） | 第一段的服务与驱动记录 |
|---|---|
| 700477、700588 | 屏幕关闭，系统已锁定，本次开机已完成首次密码解锁 |
| 701643、701653 | 锁屏发起匹配，传感器上电 |
| 701734 | 服务收到亮屏通知 |
| 702554 | 预热结束，检测到手指，操作 83 仅提交一次匹配 |
| 703657、703665 | 驱动命中，系统报告已解锁 |
| 703702 | 传感器断电 |

第二段驱动在 707513 ms 上电，709081 ms 命中，709117 ms 断电。两段从传感器上电到命中分别为 2004 ms 和 1568 ms。这个区间不含触控芯片检测手指和唤醒处理器的时间。

第一段有完整的服务端锁定状态变化，第二段按控制台和驱动记录核对。日志可以统计唤醒和匹配次数，手指是否全程按住以真人操作反馈为准。拔线进入整片睡眠后的唤醒与新增待机电流仍待实测。

## 12. AKS v2 锁屏与指纹匹配回归

2026-12-28，[#87](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/87) 报告在 `v0.3.8-bb.1` 上将「需要密码」设为「立即」后，指纹命中但锁屏仍要求输入密码。`v0.3.8` 与该测试版的相关内核代码相同。报告中的 `ak_st=2` 采自解锁状态，锁屏后的密钥状态由宿主测试复现。

[S33 真机记录](2026-12-19-s33-passcode-ratchet.md#12-改密与再次锁屏)和本次报告都出现了连续两次 `0x08` 请求，依次返回 `changed=1` 和 `changed=0`。旧版 AKS v2 首次锁屏时保留类密钥，第二次却将其清除。另一个失败场景发生在密码宽限期内。首次匹配使系统 keybag 提前锁定，密钥库仍处于解锁状态，因而拒绝本次匹配。

内核 `6127d6a8` 按[类密钥状态表](../plan/2026-12-25-keychain-class-key-design.md#7-与-p15-指纹解锁的接口)修复了两处状态转换。内核与宿主测试共用 `MiniAKSV2Runtime.h` 中的锁屏和匹配逻辑。下表记录 `test-mini-aks-v2-mirrors.py` 与 `test-mini-aks-v2-runtime.py` 的 ASan、UBSan 回归结果。

| 宿主场景 | 结果 |
| --- | --- |
| 立即锁定，连续两次 `0x08` | 类密钥保持 `Retained`，首次匹配进入 `sls = 7` |
| 宽限期 30 秒，第 5 秒或第 30 秒首次匹配 | 两种情况下 keybag 与密钥库均已锁定，授权期限一致。系统使用本次授权完成解锁后，受保护的类密钥才恢复可用 |
| 匹配后再次强制锁屏，或授权超时 | 旧授权失效，单凭空口令无法解锁 |
| 开机后尚未输入密码、撤销指纹授权或录入状态失效 | 拒绝指纹解锁，重复锁屏不能恢复已清除的密钥 |

本轮离线完成 XNU 12377 增量构建。真机复测需先用密码完成开机后的首次解锁，再分别核对立即锁定和非零宽限期下的首次按压，确认指纹命中后能进入桌面，重新锁屏后上一次授权失效。
