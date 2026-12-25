# 当前刷入 iOS 启用 Touch ID 的可行性、门槛与实现进展（2026-12-25）

[P15 外设待办](../backlog/platform.md) · [Touch ID 分阶段设计](../plan/2026-12-20-touchid-fingerprint-design.md) · [S33 软件锁屏密码](2026-12-19-s33-passcode-ratchet.md) · [NFC 可行性（共用 QTEE 通道）](2026-12-25-nfc-access-card-feasibility.md)

本文第 1～9 节在 [2026-12-20 设计](../plan/2026-12-20-touchid-fingerprint-design.md) 只读分析的基础上，补齐同版原厂分区、高通 `devcfg`/`keymaster64`/TA 与 iOS 26.6.2 锁屏解锁及 `BiometricSupport` 反编译核对；第 10 节记录 2026-12-25 至 12-26 的内核／用户态落地与五批真机实测结果。

## 1. 结论

K90 的屏下指纹是高通超声波方案，采集、特征提取、比对与模板加密存储均在高通 TrustZone 的 TA（`fingerpr_ann`）内完成，且采集 SPI（`QUPv3_1 SE4`）在启动后由 TrustZone 静态独占，HLOS 无需让出或收回总线。iOS 26.6.2 保留了完整的 Touch ID 客户端、服务端基类 `BiometricKitXPCServer` 以及面向无 Home 键机型的原生一触解锁触发器 `SBAccessibilityMesaUnlockTrigger`。两侧底层契约已静态打通，门槛集中在外部 MBN TA 加载与持久化 SFS 域、`keymaster64` Gatekeeper 令牌链、自研 `libBKDM1` 桥接，以及匹配结果到 `MiniAppleKeyStore`/`MiniAppleCredentialManager` 的受控通道。

| 目标 | 判断 | 门槛所在 |
|---|---|---|
| 沿用 Apple 原生 Mesa 传感器与 SEP | ❌ 不可行 | K90 无 Apple Mesa 传感器、无 SEP、无 Apple 签名指纹固件 |
| 超声波硬件 bring-up（上电、IRQ/IPC、屏下提示区） | ✅ 真机已验证 | `ldob16`（3300 mV）+ GPIO164（1.8 V）+ GPIO85 下降沿 IPC + Goodix `0xd2`（`GOODIX_CMD_FOD_ATTN`）驱动 `TIC`/`INTR2` 引脚；`fpapp` 读回 `chip_id = 0x2400100`，`fingerpr_ann` 握手 `QFP Sensor:100x110` 正常 |
| `BiometricKit` 识别设备、录入、比对（Level 1A） | 🔍 栈已落地并完成裸玻璃 BGE 校准，待人工手指完成全流程录入 | 已落地 `loadFromRegion` 分段 MBN 加载、`lid 0x0a` + `lid 0x7000` APFS 持久化、`PANEL_ID="P11"` 分阶段初始化、裸玻璃 20 基向量 BGE 自动校准、`libBKDM1.dylib` 与 `/arm-io/mesa` 节点 |
| 设置页录入 + 应用 `LAContext` 生物识别（Level 1B） | 🔍 令牌链已真机闭环，待人工手指复测录入与鉴权 | `keymaster64` 两步共享 HMAC 协商 + QCBOR `uid = 501` Gatekeeper 80 字节 `verify_auth_token` 已在真机通过 `fingerpr_ann` 验签；`MiniACM` 生物识别凭据校验已通过宿主单测 |
| 锁屏指纹解锁（Level 2，已定目标） | 🔍 内核与服务链路已就绪，待人工手指录入后实测 | `MiniAppleKeyStore` `sls = 7`（`BioUnlocked`）两段式空口令解锁与冷启动 BFU 密码拦截已落地，待录入模板后实测锁屏一触即解 |
| 钥匙串生物识别 ACL（Level 2 后续） | 🔍 内核策略已落地，待随录入模板一并实测 | `MiniACM` `VerifyAclConstraint*` 已按 `biometryCurrentSet`/`biometryAny` 与集合哈希校验，宿主单测成功 |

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

软件信任必须保持完整策略封套，遵循[原生对齐约定](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守)，不得退化为任意进程可写的裸布尔放行。落地约束如下：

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
  - `annibale_fp_km.inc` 改用分阶段 `open_framework_ver`（`cmd 379` v2），在 Stage 1 初始化配置表后、Stage 2 `Ontario_Initialize` 读取面板参数前经 `set_config_value_ver`（`cmd 303` v1）写入 `PANEL_ID="P11"`，消除 `overwrite_apply_emi_workaround` 报错（`ta_diag[init] errs=0`）。
  - 检测到 `bge_00000{0,1,2,3}00.dat` 缺失且无手指按压（`fod_down == 0`）时，驱动自动调用 `exec_calib_and_test_ver`（`cmd 335` v1，`test_id = 0` 与 `test_id = 16` `bge_engine_calibration`，`buf_ver = 11`，长度 268 字节）。
  - `fp-b5r3` 真机首次 `fptool probe` 经 16 轮裸玻璃采样生成 4 份 20 基向量 BGE 矩阵（单文件 `234,376` 字节，`persist_a.bin` 共 `939,757` 字节落盘 APFS）并以 `iters=4` 载入内存；第二次 `fptool probe` 耗时 `938 ms`，直接以 `load_bge_bins st=0 prog=1000 iters=4 has_bins=1` 载入全部矩阵且零 `unlink`，探针结束后传感器断电回归 `powered=0`。
- **剩余人工手指验收项**：设备已留机在 iOS 运行态（已设置 6 位锁屏密码，20 基向量 BGE 矩阵已持久化），待人工手指按压屏下感应区完成设置页 16 步录入与二阶段握姿扩展、锁屏一触指纹解锁（`sls = 7`）、`LAContext` 应用生物识别、重启后模板恢复及切回 B 槽 Android 双系统互不影响实测。
