# iOS 模拟门禁卡的可行性评估与实施方案

2026-12-25 的可行性评估、实施方案与首批无卡实机联调记录，适用范围为 REDMI K90（`annibale`、SM8750、NXP SN220U）、XNU 12377 与 iOS 26.6.2（23G90、V57AP）。交通卡与银行卡不在评估范围内。硬件资源总表、归属查询前置规范与普通标签读取设计见[外设设计 §5～§7](../plan/2026-12-20-nonstandard-peripherals-design.md#5-nfc-资源与传输)及[硬件图谱 §8](annibale-hw-map.md#8-i2c--spi-总线总表qup-geni-序列引擎)。

## 1. 结论与决策建议

| 方向与目标 | 判断 | 依据 |
|---|---|---|
| 方向一：双击侧键调起原生 Apple Wallet 展示门禁卡 | ❌ 不可行 | 需同时伪造苹果 `stockholm` 设备树节点、绕过 `PassKitCore` 增强 Passbook 证书校验（或伪造 `passes23.sqlite`）并重写三套私有 `nfcd` NSXPC 服务，与[原生对齐约定](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守)冲突，且无法驱动 SN220U MIFARE Classic eSE（第 2 节） |
| 方向二（路径 A）：独立 iOS App 写入、复制或删除 SN220U eSE 门禁卡 | ❌ 不可行 | SN220U JCOP eSE 的虚拟卡创建、扇区个性化与删除强制要求 SCP03／SEMS／M4M 双向认证，密钥仅存于小米远程 TSM 服务器（第 3.2 节） |
| 方向二（路径 A）：独立 iOS App 查看并切换 Android 已开通的 eSE 卡片 | ⚠️ 部分可能，🔍 未实测 | GlobalPlatform CRS（`A00000015143525300`）列表查询与切卡无需 SCP 认证，但仅返回原始 AID（无钱包名称），且依赖 K90 `eSE2` 通道可达性与小米虚拟卡 CRS 策略（第 3.2 节） |
| 方向二（路径 B）：独立 iOS App 通过 NFCC／DH HCE 管理门禁卡 | ⚠️ 仅限特定卡型 | 纯 UID 卡与无密钥或已知密钥的 ISO-DEP Type 4A 卡支持 ✅ 本地增删改查；未加密（默认密钥 `FF..FF`）与加密 MIFARE Classic 均 ❌ 不可行，监听模式 Crypto1 与加密 9 位奇偶校验无法发往 DH（第 3.3 节） |
| 方向三：iOS 最小化 NFC 上电与 eSE 路由初始化，静默刷 Android 默认门禁卡 | ✅ 推荐基线（当前主线，优先推进） | 刷卡由 SN220U 与内置 eSE 自主应答。步骤 1～3 无卡控制面（QTEE N0、开漏 I2C 与最小 NCI 2.x 监听路由）已在 K90 实机通过，待按第 6 节补测步骤 0 开卡基线与真实门禁刷卡（第 4～6 节） |

125 kHz ID 卡频率不同，本机 13.56 MHz 射频硬件无法模拟；受未知发卡方或 SAM 密钥保护的 CPU／DESFire 卡无法复制。

已确认的执行决策：

- 方向一（原生 Apple Wallet 双击侧键展示）：放弃。
- 方向二（独立 iOS HCE 卡片管理，以及可选的 CRS eSE 切卡管理）：备选，后续按需推进。适用于纯 UID 或无密钥／已知密钥 ISO-DEP 门禁卡，以及未来确认 `eSE2` 与 CRS 可达性后的多卡切换。
- 方向三（SN220U 上电初始化与 eSE 静默刷卡）：当前主线，优先推进。作为首批工程实现目标，目标门禁涉及 MIFARE Classic 扇区认证时直接使用该路径。

## 2. 方向一：原生 Apple Wallet 双击侧键展示（23G90）

本节结论来自 23G90 `dyld_shared_cache`（`23G90__iPhone18,3`）、`rootfs`、`xnuloader` 与 `userland` 的静态反汇编，下文虚拟地址均未加 ASLR。

### 2.1 双击侧键到原生钱包的完整链路

| 顺序与进程 | 关键符号与地址 | 行为与门控 |
|---|---|---|
| 1. `SpringBoard` | `SBWalletPreArmController`（`0x224baaf94`、`_computeTriggerSource` `0x224bab2c0`）；`SBLockHardwareButtonActions`（`0x22444bd80`） | 监听 `com.apple.stockholm.wallet.presentation` 键 `walletDoubleButtonPressedConsumerAvailable`（`0x224bab3e0` -> `isPreArmAvailable` `0x2243024ac`）。仅在 `hasPearlSupport` 或 `walletPreArmForceLockButton` 为真时将触发源设为侧键双击（`2`），否则为 Home 键（`1`）。双击通过 `isPreArmAllowed`（`0x224bab094`）后经 `presentPreArmInterfaceForWalletConsumer`（`0x224bab2b8`）尾调用 `-[NFWalletPresentation present]` |
| 2. `NearField` | `-[NFWalletPresentation present]`（`0x225475660`） | 连接 XPC 服务 `com.apple.nfcd.wallet.presentation`，同步发送附带 `SignpostBeginTime` 的 `presentWithUserInfo:completion:` |
| 3. `nfcd`（`userland/mkjobs.py:159` 已排除） | `NFWalletPresentationEventPublisher`（`0x100044c40`、`0x10000fd7c`）；`NFWalletPresentationService`（`0x100044058`、`0x100045618`） | 汇总 `com.apple.passd.class-d` 的 `pre-arm-available`（`0x1001c7ec4`）与 `com.apple.seserviced.contactlessCredential.settings` 的 `defaultAppIdentifier`、`domain`、`doubleClickEnabled`（`0x1001c71f0`）写入消费方可用标记。收到双击后，PassKit 域向 `com.apple.passd.nf-events` 发送 `com.apple.stockholm.wallet.pre-arm`；第三方默认非接触应用域在 `0x10004588c`／`0x100045aec` 改调 `launchBundleWithIdentifier:launchReason:launchDomain:` |
| 4. `passd` | `PDNFSecureXPCEventStreamManager`；`PDRemoteInterfacePresenter`（`0x100212ba8` -> `0x100603744`） | 监听 `com.apple.passd.nf-events`（见 `com.apple.passd.plist`），收到预热事件后通过 `SBSRemoteAlertHandle` 拉起 `com.apple.PassbookUIService` |
| 5. `PassbookUIService` 与 `PassKitUI` | `PKPaymentRemoteAlertViewController`（`0x1ed02ed10`、`0x1c0abb7a8`）；`PKPassFooterView`（`0x1c0c52838`） | 以 `passTypeMask = -1`、双击过滤器 `0x08`（已认证）或 `0x18`（未认证）加载卡片；经 `+[PKPaymentSession startContactlessInterfaceSessionWithCompletion:]`（`0x1af691e54`）申请 `PKContactlessInterfaceSession` 并展示刷卡界面 |

### 2.2 MobileGestalt 与设备树门控

核查 `PassKitCore` 全部 15 处 `MGGetBoolAnswer` 调用点，核心硬件与功能门控见下表。

| MobileGestalt 键 | 对应含义与底层判定 | 消费点与附加条件 |
|---|---|---|
| `0dnM19zBqLw5ZPhIo4GEkg` | `SecureElement`（`libMobileGestalt` `0x1b231d8d6`），遍历 `IODeviceTree:/` 查找匹配 `RaX3KBmG7H9fUOEtLK/I6w`（`stockholm`）的节点 | `_PKSecureElementIsAvailable`（`0x1af340944`）要求 `NFHardwareManager` 存在、该键为真、非临时多用户；在 `com.apple.passd` 进程内（`0x1af3428dc`）还要求 `[[NFSecureElement embeddedSecureElementSerialNumber] length] > 0`（`0x1af340a4c..0x1af340abc`），无 SEID 则清零 |
| `zxMIgVSILN6S5ee6MZhf+Q` | `NFCRadio`（`0x1b231cce3`），查找 `IODeviceTree:` 中的 `stockholm` 或 `hLzlRnTuKAcQLWtNwCFSfg` | `_PKNearFieldRadioIsAvailable`（`0x1af5d7950`），控制 `passd` 写入 `pre-arm-available`（`0x1002c17e8`）与 `contactlessInterfaceCanBePresentedFromSource:deviceUILocked:`（`0x1af65f8c0`） |
| `DeviceSupportsSecureDoubleClick`、`8olRm6C1xqr7AJGpLRnpSw`、`touch-id`、`shoebox` | 分别对应双击支持（`0x1af345efc`）、`PearlIDCapability`（`0x1af3611cc`）、Touch ID（`0x1af36123c`）与 Wallet 开关（`0x1af3433c4`） | 决定双击触发源、认证方式与 `passd` 守护进程可用性 |

K90 现有启动配置下，`SecureElement` 与 `NFCRadio` 均返回假。

- `hackios-xnu-kernel/xnuloader/identity_v57.h` 仅在 `/product` 下写入了 `nfc-express`（38 行）、`supports-pearl-motion-detection`（87 行）与 `pearl-camera`（184 行），缺少 `stockholm` 节点。
- `hackios-xnu-userland/userland/src/boot/init_mount.inc:369` 每次启动都会删除 `com.apple.MobileGestalt.plist`，查询结果直接由设备树决定。
- `hackios-xnu-userland/userland/src/inject/inject_sb26.c:552-560` 只拦截 `Preferences` 与 `SpringBoard` 的 `MGCopyAnswer`（仅限 `airdrop` 与 `airdrop-p2p`），未覆盖 `MGGetBoolAnswer`，也未注入 `passd` 与 `PassbookUIService`。

### 2.3 passd 与 PassKitCore 的签名校验与会话门控

- 普通条码 `.pkpass` 无法触发双击：`passd`（`0x100403db0` -> `0x1002c1918` -> `0x1002c1758`）按 `(hasActiveSecureElementPasses && hasActiveContactlessSecureElementPasses) || hasAutoSelectedNFCBarcodePass` 计算 `contactless-interface-available`，再与 `PKNearFieldRadioIsAvailable()`、`PKDoubleClickAllowed()` 相与后写入 `pre-arm-available`。不含 `nfc` 字典的条码卡在 `PKPassFooterView` 中只进入状态 `0`（`PKPassBarcodeFooterView`，`0x1c0c529f4`），不出现刷卡提示。
- 含 `nfc` 字典的 Apple VAS `.pkpass` 在入库时被密码学校验拦截：`PassKitCore` 的 `_PKValidatePassWithOptions`（`0x1af38aecc` -> `0x1af38cb3c`）检测到 `pass["nfc"]` 或 `personalization.json` 后置位 `needs_enhanced_cert`，先以硬编码中间证书 `__WWDRCA`（`0x1afc0f068`）和 `__WWDRCA_G4`（`0x1afc0f48e`）验证 CMS 签名链，再在 `0x1af38d038` 调用 `0x1af6e0abc` 要求叶子证书携带苹果私有 X.509 扩展 OID `1.2.840.113635.100.6.1.26`（增强 Passbook NFC 证书）。
- 证书校验影响范围广：普通开发者 Pass Type ID 证书不含 OID `1.2.840.113635.100.6.1.26`，入库直接报错拒绝。`_PKValidatePassWithOptions` 位于只读 `dyld_shared_cache`，同时约束 `passd`、Wallet、Safari 与 QuickLook。
- 磁盘读库与 SQLite 伪造的局限：`PDCardFileManager`（`0x10013e088`）读取已存卡片走 `+[PKPass createWithValidatedFileDataAccessor:]`（`0x1af908498`），常规读取跳过 CMS 重验；后台吊销检查（`0x1af6db5a4`）遇验签失败只打日志并返回 `succeeded = NO`，不置位 `isRevoked`。但直接伪造 `passes23.sqlite` 与 `/private/var/mobile/Library/Passes/Cards/` 会阻断标准 `.pkpass` 导入，且随系统升级易失效。
- `PKSecureElementPass` 与认证门控：Access／HomeKey／UnifiedAccess 凭证无法通过 `.pkpass` 导入，依赖苹果 TSM 下发、`PKSecureElementConsistencyChecker` 对账与 `seserviced`。`+[PKPassPaymentContainerView shouldAutomaticallyAuthorizeForPass:withContext:]`（`0x1c0b5fdcc`）对 `passType == 1` 无条件返回 `NO`，强制经 `PKAuthenticator` 与 `ACM` 认证，而 K90 缺少 `biometrickitd`、`pearld` 与 `sepd`。VAS 卡在 `nfcPayload.requiresAuthentication == NO` 时返回 `YES`，但仍受下文 `nfcd` 会话约束。

### 2.4 原版 nfcd 不可替换及原生钱包所需改动

原版 `nfcd` 不能通过替换 `libPN548_API.dylib` 驱动 SN220U。`libPN548_API.dylib`（`0x2a3591000`，115 个 `NFDriver*` 导出）位于只读 `dyld_shared_cache`，`nfcd` 直接导入其中 82 个函数并经 `NFDriverSetCallback`（`0x1001aea34..0x1001aedb4`）注册 29 个带 arm64e 签名的离散回调。`nfcd` 与 5.98 MB 的 `seserviced` 同时强依赖 K90 缺失的 `AppleStockholmSPMINotification`、`stockholm-spmi`／`hammerfest-spmi`、`AppleSSE`、`ACM`、FDR 密钥、`libimage4.dylib` 与苹果 JCOP SE。

`PKPassFooterView` 的 SE 路径（`0x1c0c53f0c`）与 VAS 路径（`0x1c0c5436c`）均经 `_startContactlessInterfaceSessionWithContext:`（`0x1c0c52b38`）向 `com.apple.nfcd.hwmanager` 申请 `NFLoyaltyAndPaymentSession`。会话启动失败后，两条路径（`0x1c0c542b0`、`0x1c0c54630`）会立刻切到 `_messageForUnavailableState`（`0x1c0c55b24`）并显示 `PAYMENT_DEVICE_UNAVAILABLE_TITLE`。

自研 `nfcd` 必须重写三套未公开 NSXPC 服务：`com.apple.nfcd.wallet.presentation`、`com.apple.passd.nf-events` 与 `com.apple.nfcd.hwmanager`（含 `NFHardwareManagerInterface`、`NFLoyaltyAndPaymentSession` 及全套双向回调）。对照[原生对齐约定](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守)，跑通原生钱包需要叠加以下五项高风险改动。

1. 在 `xnuloader` 伪造苹果 `stockholm` 设备树节点，使 MobileGestalt `SecureElement` 与 `NFCRadio` 翻转为真。
2. 修补 `PassKitCore` OID `1.2.840.113635.100.6.1.26` 校验，或直接伪造 `passes23.sqlite` 与卡片目录。
3. 重写三套私有 `nfcd` NSXPC 服务并向 `passd` 返回合成的 SEID。
4. 满足 `SpringBoard` 侧键双击触发源条件（`hasPearlSupport` 或 `walletPreArmForceLockButton`）。
5. 若使用 `PKSecureElementPass`，另须绕过 `PKAuthenticator`／`ACM`、`PKSecureElementConsistencyChecker` 并模拟 `seserviced` 与 `NFApplet` 状态。

即便完成上述全部改动，Apple Wallet 的 VAS 协议（`setHostCards:`）也无法控制小米 SN220U 的 MIFARE Classic eSE，界面只起展示外壳作用，应直接放弃。

## 3. 方向二：独立 iOS App 管理门禁卡（eSE 与 NFCC／DH HCE）

### 3.1 K90 eSE 双主机接口拓扑

核对本地 `annibale-backup/20261022-2355/`（123 个非 `super` 分区备份，Android `_b` 槽 `init_boot_b` 运行 KernelSU）、`out/p13-ipa-vendor-dlkm/vendor_dlkm.img`、`docs/analysis/data/annibale.dts.gz` 与公开 `annibale` vendor 配置（`SM8750-AB/vendor_xiaomi_annibale@5d498c3f`）后，确认本机没有 `/dev/p73` 或 `ese-spi` 内核驱动，设备树也无 HLOS eSE SPI 节点，`qcom,gpios-reserved` 保留了 GPIO 36～39（`qup1_se1`）、48～51（`qup1_se4`）与 74。

| 终端名 | 物理与协议通路 | 原厂配置依据 | XNU 可达性与待核项 |
|---|---|---|---|
| `eSE1` | SPI 经 QTEE／TrustZone | `android.hardware.secure_element-service.qti` + `libGPQeSE.so`；`libnfc-nxp.conf` 中 `NXP_SPI_SE_TERMINAL_NUM="eSE1"`、`NXP_P61_LS/JCOP_DEFAULT_INTERFACE=0x02` | 无 HLOS `/dev/p73` 节点，走 QTEE 转发，XNU 侧不具备现成接口 |
| `eSE2` | NCI Wired Mode 经 I2C `/dev/nq-nci` | `NXP_NFC_SE_TERMINAL_NUM="eSE2"`、`DEVICE_HOST_ALLOW_LIST={02, 80, 81, C0}`、`OFF_HOST_ESE_PIPE_ID=0x16`、`NXP_GP_AMD_I_SEMS_SUPPORTED=0x01` 与 `A0 EC 01 01`、`A0 ED 01 01` | 实测 `CORE_INIT_RSP` 报 `hci_net=0`，`62 00` 返回 `0x80`（`hci_host_id=0x02`）与 `0xC0`（`hci_host_id=0xC0`、`pwr_supply=0x01`）的协议列表均为空（`protos=[]`、`wired=0`），出厂默认配置未直接向 DH 暴露 NCI Wired Mode／APDU 通道；🔍 方向二 CRS 路径后续需核实是否依赖额外厂商扩展配置或 `eSE1` 通道 |

### 3.2 路径 A：SN220U eSE 卡片查看、切换与写入边界

- 查看与切换已有卡片（⚠️ 部分可能，🔍 未实测）：按 GlobalPlatform Amendment C，选择 CRS 应用（`00 A4 04 00 09 A00000015143525300 00`）后发送 `GET STATUS`（首包 `80 F2 40 00 <Lc> 4F 00 00`，续包 `80 F2 40 01`）与非接触状态 `SET STATUS`（激活 `80 F0 01 01 <Lc> 4F <len> <AID>`，停用 `80 F0 01 00 ...`）均明确无需 SCP 认证。`GET STATUS` 返回 `61` TLV，包含 `4F`（AID）、`9F70`（生命周期与非接触状态：`00` 停用、`01` 激活、`80` 不可激活）、`81`（优先级）与 `A5`（参数）。
- OMAPI 权限边界：AOSP `SecureElementService`（`AccessControlEnforcer.java:236-418`、`AraController.java:65-133`）从 eSE ARA-M（`A00000015141434C00`）读取规则后，在 Android 主机侧校验 APK 证书哈希，eSE 硅片本体不验 APK 签名。XNU 直接经 NCI Wired Mode 发送 APDU 不会经过 Android OMAPI。
- CRS 方案的限制：卡片名称与图标保存在 Android `com.miui.tsmclient` 本地数据库，CRS 只返回原始 AID。目标 AID 若为 `NON_ACTIVATABLE`（`0x80`）、受 CVM 保护或限定由所属安全域激活，CRS 会返回 `6985`；冲突的 MIFARE 虚拟卡切换时也可能需要先停用当前卡再激活新卡。公开 HyperOS 扩展（`hyper-nfc-cycle`）证实小米门卡以 AID 标识且可离线切换，但 🔍 K90 上小米 MIFARE 虚拟卡是否直接暴露在 CRS 中还是收口于 NXP M4M／VC Manager（RID `A000000396`）内，尚待实机验证。
- 写入、复制与删除虚拟卡（❌ 不可行）：在量产 NXP SN220 JCOP 6.2 eSE 上创建 MIFARE 虚拟卡（分配槽位、UID／Block 0、ATQA、SAK 与扇区存储）、内部写入密钥与扇区数据，或删除虚拟卡（`DELETE 80 E4` 或 M4M `DELETE VC`），都属于受保护的卡片内容管理／SEMS（Amendment I）／VC Manager 操作，必须与 ISD（`A000000151000000`）或小米辅助安全域建立 SCP03 双向认证安全通道，未认证一律返回 `6982`。对应密钥仅存于小米远程 TSM 服务器，本地无公开密钥或绕过方法。外部读卡器可在已知密钥时经射频写小米空白卡 1～15 扇区，但无法改写 UID／Block 0，也不能增删虚拟卡。
- Android 解锁 Bootloader 与 KernelSU 影响（⚠️，🔍 步骤 0 确认）：解锁 BL 不会关闭 SN220U 或 eSE 硬件，但 K90 `_b` 槽带有解锁 BL 与 KernelSU，`com.mipay.wallet` 和 `com.miui.tsmclient` 在开卡管理时可能触发 Root 或密钥证明检查，必要时需配合隐藏。即使原厂未解锁 HyperOS，小米钱包也只直接复制未加密 13.56 MHz MIFARE Classic，加密卡需经空白卡配合外部写卡或物业录入。

### 3.3 路径 B：NFCC／DH HCE 本地模拟与物理卡读取

- 纯 UID 门禁卡（✅ 支持完整本地增删改查）：读卡器只核对 ISO-14443-3A UID、ATQA、SAK 且不做扇区认证时，可在 `RFST_IDLE` 下发 `CORE_SET_CONFIG`（`20 02`）：写 `NFCC_CONFIG_CONTROL`（`0x85`）= `0x00`（关闭 NFCC 合并配置，避免覆盖 DH 参数；原厂配置为 `0x01`）、`LA_BIT_FRAME_SDD`（`0x30`）与 `LA_PLATFORM_CONFIG`（`0x31`）（如 `0x04`/`0x00` 组成 ATQA `04 00`）、`LA_SEL_INFO`（`0x32`）和 `LA_NFCID1`（`0x33`，4／7／10 字节 UID），再将 Tech A 路由到 DH（`0x00`）并开启 Listen A（`21 03 03 01 80 01`）。
- 纯 UID 的 SAK 边界：NCI 2.0 中 `LA_SEL_INFO` 仅定义 bit 5（`0x20` ISO-DEP）和 bit 6（`0x40` NFC-DEP），bit 0～4（含 M1 常见 `SAK = 0x08` 的 bit 3）为保留位，且 `annibale` 配置设 `NXP_ISO_DEP_MERGE_SAK=0x01`。🔍 SN220U 固件是否接受 `0x08` 还是报错或掩码为 `0x00`/`0x20` 需实机确认，严查 `SAK == 0x08` 的读卡器可能拒绝 `0x00`/`0x20`。
- 纯 UID 的熄屏与失败边界：NCI 2.0 允许 DH 路由使用功耗掩码 `0x39`（开机、熄屏解锁、亮屏锁屏、熄屏锁屏；不含关机 `0x02` 与无电 `0x04`）。防冲突与 `SELECT` 由 NFCC 硬件直接应答，VEN 保持高电平且 Listen A 开启时，纯 UID 模拟大概率支持熄屏与休眠刷卡（🔍 实机验证）。一旦读卡器在 `SELECT` 后发起 Crypto1 认证 `0x60`/`0x61`，DH 路径会立即失败。
- 未加密与加密 MIFARE Classic（❌ 不可经 NFCC／DH HCE 模拟）：即便使用默认密钥 `FF..FF`，MIFARE Classic 扇区读取仍须完成 Crypto1 双向认证并对数据与 9 位奇偶校验位加密，受微秒级 FDT 约束。核对 AOSP `nci_defs.h` 与 NXP HAL（`phNxpNciHal_ext.cc:219-265,788-808`、`NxpMfcReader.cc`）后确认，NCI `Frame RF`（`0x01`）仅传标准奇偶字节流，NXP 私有 `PROTOCOL_MIFARE`（`0x80`）／`INTERFACE_MIFARE`（`0x80`）仅限轮询模式（mode `0x01`）；监听模式 MIFARE Classic 只能经 `NFCEE Direct RF`（`0x00`）路由至 eSE／UICC，不能交给 DH。
- ISO-DEP Type 4A／CPU 卡（✅ 仅限无密钥或已知密钥卡）：将 `PROTOCOL_ISO_DEP`（`0x04`）或指定 AID 路由到 DH（`0x00`）并设 `LA_SEL_INFO = 0x20`，经静态 RF 连接 `ConnID = 0x00` 收发 ISO-7816-4 APDU 即可本地增删改查。动态 APDU 要求 AP 保持唤醒（内置 `T4T NFCEE 0x10` 仅服务静态 NDEF，不能响应自定义 CPU 卡应用），未知发卡方或 SAM 密钥的 CPU 卡无法复制。
- 轮询读物理卡（SN220U Poll 模式）：`libnfc-nxp.conf` 开启 `MIFARE_READER_ENABLE=0x01`、`LEGACY_MIFARE_READER=0` 与 `NFA_PROPRIETARY_CFG` 协议 `0x80`。Poll 模式可直接经 `61 05` 获取 UID／ATQA／SAK，读取 NFC-A Type 2（`0x30 <page>`）与 ISO-DEP 公开文件，并在已知或默认密钥下映射 `PROTOCOL_MIFARE 0x80` -> `INTERFACE_MIFARE 0x80`，经 `ConnID = 0x00` 发 NXP `TAG_CMD` 认证（`[0x40, sector, byKey, <可选 6B 密钥>]`）与读块（`[0x10, 0x30, block]`）。NFCC 不开放底层奇偶与随机数时序，❌ 无法破解未知 Crypto1 密钥。

### 3.4 门禁卡能力矩阵

| 卡型 | 后端 | 读物理卡（iOS Poll） | 列表（iOS） | 切换默认卡（iOS） | 新建／复制／写入（iOS） | 删除卡片（iOS） | 熄屏／待机静默刷卡 |
|---|---|---|---|---|---|---|---|
| 纯 UID（4／7B UID + ATQA + SAK，无扇区认证） | SN220U eSE（Android 开通） | ✅ UID／ATQA／SAK | ⚠️ 仅 AID，经 CRS `80 F2`（🔍 实测 `eSE2` 与 CRS） | ⚠️ 经 CRS `80 F0 01 01`（🔍 实测 `eSE2` 与 `9F70`） | ❌ 需小米 TSM SCP03 密钥 | ❌ 需小米 TSM SCP03 密钥 | ✅ 支持（`0x3B`，开机／熄屏／关机） |
| 纯 UID（4／7B UID + ATQA + SAK，无扇区认证） | NFCC／DH HCE（iOS 独立） | ✅ UID／ATQA／SAK | ✅ 完整（iOS 本地库） | ✅ 完整（`CORE_SET_CONFIG` `0x85=0x00`、`0x30`～`0x33`） | ✅ 本地可用（⚠️ `SAK=0x08` 🔍 待测） | ✅ 完整（iOS 本地库） | ⚠️ Listen A `0x39` 且 VEN=1 下大概率支持（🔍 实测，不含关机态） |
| 未加密 MIFARE Classic（默认密钥 `FF..FF`，读卡器读扇区） | SN220U eSE（Android 开通） | ✅ 支持（`TAG_CMD` `0x40`/`0x10`） | ⚠️ 仅 AID，经 CRS（🔍 实测） | ⚠️ 经 CRS `80 F0 01 01`（🔍 实测） | ❌ 需小米 TSM SCP03 密钥 | ❌ 需小米 TSM SCP03 密钥 | ✅ 支持（`0x3B`，eSE 硬件 Crypto1） |
| 未加密 MIFARE Classic（默认密钥 `FF..FF`，读卡器读扇区） | NFCC／DH HCE（iOS 独立） | ✅ 支持（`TAG_CMD` `0x40`/`0x10`） | 不适用 | ❌ 无法模拟 | ❌ NFCC 不向 DH 转发监听 Crypto1／9 位奇偶 | 不适用 | ❌ 无法模拟 |
| 加密 MIFARE Classic（自定义 Crypto1 密钥） | SN220U eSE（Android 开通） | ⚠️ 仅 UID（✅ 提供密钥可读扇区；❌ 不能破密） | ⚠️ 仅 AID，经 CRS（🔍 实测） | ⚠️ 经 CRS `80 F0 01 01`（🔍 实测） | ❌ 需小米 TSM SCP03 密钥 | ❌ 需小米 TSM SCP03 密钥 | ✅ 支持（`0x3B`，eSE 硬件 Crypto1） |
| 加密 MIFARE Classic（自定义 Crypto1 密钥） | NFCC／DH HCE（iOS 独立） | ⚠️ 仅 UID（❌ 不能破密） | 不适用 | ❌ 无法模拟 | ❌ NFCC 不向 DH 转发监听 Crypto1／9 位奇偶 | 不适用 | ❌ 无法模拟 |
| ISO-DEP Type 4A／CPU 卡（无密钥或已知密钥） | SN220U eSE（Android 开通） | ✅ 可读公开 AID／文件 | ⚠️ 仅 AID，经 CRS（🔍 实测 `eSE2`） | ⚠️ 经 CRS `80 F0 01 01`（🔍 实测） | ❌ 需小米 TSM SCP03 密钥 | ❌ 需小米 TSM SCP03 密钥 | ✅ 支持（`0x3B`） |
| ISO-DEP Type 4A／CPU 卡（无密钥或已知密钥） | NFCC／DH HCE（iOS 独立） | ✅ 可读公开 AID／文件 | ✅ 完整（iOS 本地库） | ✅ 完整（HCE + `LA_NFCID1`） | ✅ 本地可用（❌ 不能复制未知密钥 CPU 卡） | ✅ 完整（iOS 本地库） | ❌ 动态 APDU 需 AP 唤醒（`T4T NFCEE 0x10` 仅支持静态 NDEF） |

## 4. 方向三：K90 硬件供电、总线、QTEE 与重启状态基线

### 4.1 重启持久化与冷态分析（Android -> xnuloader -> XNU）

Android 正常关机或重启且 NFC 开启时，`phNxpNciHal_configDiscShutdown()`（AOSP `phNxpNciHal.cc:2678-2746`）依次执行 `RF_DEACTIVATE(Idle)`（`21 06 01 00`）、`RF_DISCOVER_MAP`（`21 00 0A 03 04 03 02 03 02 01 80 01 80`）、`phNxpNciHal_ext_send_sram_config_to_flash()` 将 SRAM 配置刷入闪存、下发监听 `RF_DISCOVER`（`21 03 07 03 80 01 81 01 82 01` 或 ULPDet），再调 `phNxpNciHal_close(bShutdown=true)`。在 `bShutdown=true` 路径下，HAL 跳过关闭关机卡模拟（`A0 8E = 0x00`，2436～2449 行）与停服务（`2F 01 01 00`，2548 行），仅发保留配置复位 `20 00 01 00`。

原厂 `nxp-nci.ko` 的 `nfc_dev_close`（`0x1440..0x1510`）保持 VEN 电平不变，`nfc_i2c_dev_remove`（`0x38b0..0x38cc`）拉低 VEN 并等待 10 ms，SoC 复位也会把 GPIO34 恢复为默认输入低电平。核对 `Mu-Silicium` 与 `xnuloader` 源码，两者均未操作 GPIO32、33、34、35、75 或 QUP1 SE0（`0x00a80000`）。

公开 `annibale` `libnfc-nxp.conf` 与 `libnfc-nci.conf` 配置了 `NCI_RESET_TYPE=0x02`（保留配置）、`A0 8E 01 01`（开启关机卡模拟）、`A0 07 01 01`（开启待机）、`DEFAULT_*_ROUTE=0x01`（全部指向 eSE）与 `DEFAULT_*_PWR_STATE=0x3B`（二进制 `0011_1011`：启用开机、关机、熄屏解锁、亮屏锁屏、熄屏锁屏；无电 bit 2 为 0）。Android 正常重启进入 iOS 后，只要 VBAT 在线、VEN 为低且闪存路由完好，SN220U 理论上会进入 Switched-Off CE，由内置 eSE 自主应答。

脱离 iOS 初始化时存在六类失效或退化条件。

1. 耦合距离变短：`vendor/libnfc-nxp_RF.conf` 配置外部 38.4 MHz PLL（`NXP_SYS_CLK_SRC_SEL=0x02`、`NXP_SYS_CLK_FREQ_SEL=0x05`）支持主动负载调制（ALM）；关机态（VEN=0）退回被动负载调制（PLM），在弱场或失谐门禁上容易刷不上。
2. VEN 留高却未启发现：任意复位路径令 VEN 保持高电平且控制器停在 NCI `RFST_IDLE` 时，控制器不响应射频场。
3. 非正常重启或关闭 NFC：`adb reboot bootloader`、异常崩溃或在 Android 关闭 NFC（写入 `A0 8E = 0x00`）会跳过刷闪存或禁用关机刷卡。
4. 无电态位为 0：`0x3B` 的 bit 2（Battery-Off）未置位，控制器若将供电状态判为 Battery-Off 则路由不匹配。
5. 卡片状态依赖：部分卡片或小程序要求 NFCEE 处于开机／熄屏子状态（`NFCEE_MODE_SET(ENABLE)` 与监听 `RF_DISCOVER`）。
6. 安全域锁定：`nq@28` 带 `qcom,sn-szone = "enable"`，安全侧持有设备 `0x506`（`nfc_sec_state == 1`）时 AP 无法操作 VEN 与 SE0。

### 4.2 供电、38.4 MHz 时钟与 TLMM 引脚核查

`annibale.dts.gz`（24594～24607 行）中 `nq@28` 只列出 `reg = <0x28>`、`qcom,sn-irq = <&tlmm 75 0>`、`qcom,sn-ven = <&tlmm 34 0>`、`qcom,sn-clkreq = <&tlmm 35 0>`、`qcom,sn-szone = "enable"` 与 pinctrl `0x69e..0x6a1`，没有 `qcom,sn-vdd-1p8-supply`、`qcom,sn-firm` 和 `clocks` 属性。反汇编 `nxp-nci.ko` 的 `nfc_ldo_config`（`0x1dbc..0x1e48`）证实，缺少 regulator 属性时驱动直接置 `reg = NULL` 并返回 `0`。

SN220U 的 `VBAT` 来自常在电池轨 `VPH_PWR`，1.8 V I/O 来自板级常开或共享轨（DTS 8860 行 `pm_v8f_l3` `L3F` 1800 mV 常开，XNU 也已投票开启 `ldob12` 与 `ldob15`）。实机 N0／N1 已确认无需额外 RPMh 供电投票即可经 GPIO32／33 正常通信。外部 38.4 MHz PLL 由硬件 `CLKREQ` 线（GPIO35）向 PMK8550 申请，`nxp-nci.ko` `nfc_post_init`（`0xd04..0xd98`）仅调用 `msm_gpio_mpm_wake_set(35, 1)`。亮屏、熄屏锁屏与 20 s `usb-rest` 期间零 `0xA4`（`INPUT_CLOCK_LOST`）；`annibale_rpmh_sleep.inc:130` 在深睡时将 `xo.lvl` 设为 `0`，🔍 长待机进入 `SS3` 深度芯片休眠（`slept > 0`）后是否仍零 `0xA4` 待补测。

TLMM 基址 `0x0f100000`（`CFG = pin × 0x1000`，`IO = +4`）。DTS 1251 行 `qcom,gpios-reserved` 为 `<36 37 38 39 74 48 49 50 51>`，不含 NFC 五个引脚；相邻 GPIO74 为 TZ 保留引脚，驱动不映射也不触碰。核对 Linux 主线 `pinctrl-sm8750.c`、`pinctrl-msm.c`（`msm_pinmux_set_mux`）与本机实测冷态（`GPIO32..35 = 0x00000801`、`GPIO75 = 0x00000001`）后确认，bit 11（`0x800`）为只读 `EGPIO_PRESENT` 能力位，bit 12（`0x1000`）为可读写 `EGPIO_ENABLE`（`1` 交由 APSS TLMM，`0` 为冷复位／岛域态），bit 13（`0x2000`）为可读写 `I2C_PULL`（片上 2.2 kΩ 强上拉）。各引脚配置见下表。

| 引脚与信号 | DTS 复用与电气配置 | `egpio` 能力 | XNU 访问约束与实测核查 |
|---|---|---|---|
| GPIO32（SDA）／GPIO33（SCL） | 活动态 `qup1_se0` func 1、2 mA、`bias-pull-up` + `qcom,i2c_pull`；休眠态 func 0 | 支持（bit 11 RO、bit 12 R/W、bit 13 `I2C_PULL`） | 冷态 `0x00000801`（`PULL_DOWN=1`、`EGPIO_ENABLE=0`、`I2C_PULL=0`），故只读 N0 阶段 `io=0` 正常；N0 确认归属后开漏释放高电平写 `0x00003803`（`EGPIO_ENABLE=1`、`I2C_PULL=1`、`PULL_UP=3`），帧间停泊 `0x3803`，停机与无锁 `loader_return` 恢复冷态 `0x00000801` |
| GPIO34（VEN） | func 0、2 mA、无上下拉 | 支持（bit 11 RO、bit 12 R/W） | 冷态 `0x00000801`；N0 确认 AP 归属与 `FUNC==0` 后先切 `EGPIO_ENABLE=1`（输入态）再写 `IO` 与 `OE=1`，校验读回 |
| GPIO35（CLKREQ） | func 0、2 mA、无上下拉 | 支持（bit 11 RO、bit 12 R/W） | 实测全程保持 `0x00000801` 未改写；后置光感 `stk6a2x` 正常，无写入冲突 |
| GPIO75（IRQ） | func 0、2 mA、下拉、高电平触发（`nxp-nci.ko:0x36a0` `flags=4`） | 无（bit 11 == 0） | 实测冷态即 `0x00000001`（与 `nfc_int_active` 一致）；NFC 驱动只读，同引脚 `qupv3_hub_i2c5` 为 `disabled` |

### 4.3 QUP1 SE0 时钟与 I2C 传输选型

核对小米 `gcc-sun.c`、`annibale_sensors_scan.inc:48-51` 与 `annibale_touch_bus_private.h:175-179`，QUP1 SE0（`0x00a80000+0x4000`，GIC SPI `0x161` 即 INTID 385，wrapper `qupv3_1` `0x00ac0000` SMMU SID `0xa3`）的时钟寄存器与共享风险见下。

- 投票寄存器 `GCC + 0x52008`：wrapper 1 总线位为 `BIT(18)`（`core_2x`，halt `0x2315c`）、`BIT(19)`（`core`，halt `0x23148`）、`BIT(20)`（`m_ahb`，halt `0x23140`）、`BIT(21)`（`s_ahb`，halt `0x23144`）；SE0 引擎为 `BIT(22)`。
- SE0 时钟状态与根时钟：halt／CBCR 为 `GCC + 0x18004`（bit 31 = `CLK_OFF`），RCG 为 `GCC + 0x18014`（支持 DFS，`mnd_width=16`、`hid_width=5`，父源 0=XO 19.2 MHz、1=GPLL0 600 MHz、6=GPLL0_EVEN 300 MHz）。
- 共享资源风险：`GCC + 0x52008` 目前被 `mhi_pcie_power.c:510,578,641`（bit 0..6）与 `annibale_touch_bus_private.h:175,220,227`（bit 18..21、24）以无锁 RMW 写入，`annibale_rpmh_sleep.inc:104` 在芯片休眠时还会把 `QUP1` 降为 `BCM_GONE`。参考 SE15 红外实测，GENI 引擎若被固件禁 FIFO 则须改走 SE DMA 与 SMMU 旁路。

首批传输采用专用开漏 GPIO32／33 软件位翻转 I2C（`annibale_nfc_i2c.inc`），避开 `GCC + 0x52008` 锁竞争与 GENI FIFO 风险。切入前由只读 N0 确认 `GCC + 0x18004` bit 31 在 1 s 内持续为 1（本机实测持续为 `0x88004000`）且 GPIO32／33／34 无复用冲突（`FUNC <= 1`、`VEN FUNC == 0`），仅在活跃 I2C／VEN 事务期间持 `annibale_busy(ANNIBALE_BUSY_NFC, true)`。实机 `nfctool init` 仅耗时 107～124 ms，`ce-start` 耗时 154～219 ms，待机 NACK 唤醒重试均一次通过且零短包。驱动内部保留 `nfc_i2c_read/write` 边界，后续若有高吞吐读卡或 HCE 需求，再统一 `GCC + 0x52008` 锁并切换至 GENI SE0。

SN220U 线序核自 `nxp-nci.ko` 的 `i2c_read`（`0x29b0..0x2dd4`）与 `i2c_write`（`0x2ddc..0x30ac`）：7 位从地址 `0x28`（写 `0x50`、读 `0x51`），无寄存器偏移字节；读包分两段，先读 3 字节 NCI 头再连续读 `hdr[2]` 字节负载，第二段不再等 IRQ；写前若 GPIO75 为高则最多等待 5 次 × 3 ms；写遇 NACK 最多重试 5 次 × 3 ms，用于从待机唤醒芯片。

### 4.4 N0 QTEE 归属查询改造（annibale_qtee.c）

当前 `annibale_qtee.c` 在 `annibale_qtee_init()`（由 `annibale_modem_qteels.inc:125` 调用）内将 ShmBridge 与持久 `qtee_client_env` 初始化（第 1 步）、`/persist` 预装与三路 QSEE 监听器（第 2 步）、`qwes` TA（第 3 步）和基带 CPFM UID 119（第 4 步）耦合在一起。

改造设计将第 1 步抽为 `static int qtee_ensure_client_env_locked(void)`，受 `qtee_lock` 保护，且不含 `qtee_vfs_seed_from_persist()`，使 N0 与 UFS `/persist` 挂载解耦。`annibale_qtee_init()` 先调该函数再原样执行第 2～4 步，基带 CPFM 路径保持不变，共享 `qtee_in_shm`／`qtee_out_shm` 继续由 `qtee_lock` 串行化。

新增 `annibale_qtee_nfc_secure_check()` 对照 `nxp-nci.ko:0x334..0x500` 执行：持锁确保 `qtee_client_env` 就绪（绝不释放持久 `qtee_client_env`），调用 `QTEE_CLIENTENV_OP_OPEN` 打开 UID `0x108` 获取 `sec_obj`，成功后对 `sec_obj` 调用 op `1`（输入 4 字节小端 `0x506`，输出 1 字节 `nfc_sec_state`，`counts = 0x11`），所有出口均通过 `QTEE_OP_RELEASE` 释放 `sec_obj`。

`qtee_invoke()`（`annibale_qtee.c:567-571`）会把 `bo[i].out_len` 截断为 `MIN((size_t)rlen, bo[i].size)`。为在保持线上 `bo[0].size = 1`（匹配 `nxp-nci.ko:0x454,0x470`）的同时检出 `rlen == 0` 与 `rlen > 1`，在 `struct qtee_buf_arg` 新增 `size_t raw_len` 保存原始 `rlen`。

遵循[外设设计 §5.1](../plan/2026-12-20-nonstandard-peripherals-design.md#51-先判定是否允许接管)的默认拒绝原则，结合原厂 `nxp-nci.ko`（`.data+0x0` `secure_peripheral_not_found = 1`、`0x334..0x500` 与 `0x375c..0x379c`）反汇编及 K90 Round 1 实机读数（`transport_err=0, open_res=0 (obj=11), invoke_res=10, raw_len=0`），UID `0x108` 打开成功且 op `1` 对 `0x506` 返回 `10`（`0x0a`，Mink `Object_ERROR_USERBASE`，设备不在 TZ 安全外设表内）时，原厂在 `0x4ac` 保持 `secure_peripheral_not_found = 1` 并返回 `0`（`nfc secure_zone = false`），随后正常执行 `nfc_post_init()`。

`annibale_qtee_nfc_secure_check()` 按以下三档返回归属判定并记录完整五元组。

- `AP`：`transport_err == 0`、`open_res == 0`，且满足 `invoke_res == 0 && raw_len == 1 && sec_state == 0`，或 `invoke_res == 10`。
- `SECURE`：`transport_err == 0`、`open_res == 0`、`invoke_res == 0`、`raw_len == 1` 且 `sec_state == 1`。
- `UNKNOWN`：其余所有结果（含 `open_res == 12`、其他非零 `invoke_res`、异常长度或传输错误），一律拒绝后续操作。

## 5. 静默刷卡最小 NCI 2.x 序列与内核生命周期

以下报文均对照 AOSP `android16-release` `packages/modules/Nfc`（`nci_defs.h`、`nci_hmsgs.cc`、`nfa_ee_act.cc`、`nfa_dm_discover.cc`、`RoutingManager.cpp`）与 `hardware/nxp/nfc`（`phNxpNciHal.cc`、`phNxpNciHal_ext.cc`）核对。

### 5.1 上电到监听发现的最小 NCI 2.x 序列

1. VEN 上电（仅在 N0 确认 `AP` 归属后）：GPIO34 为低时拉高并等待 10 ms（`10000..10100 µs`）；需冷复位时按高（10 ms）-> 低（20 ms，`20000..20100 µs`）-> 高（10 ms）执行。若 GPIO75 拉高，先读空自发 `60 00`（`reason = 0x01`）。
2. `CORE_RESET_CMD`（强制保留配置）：发 `20 00 01 00` 后等 10 ms，严禁发 `0x01`（会清除 SN220U 闪存 RF 校准、38.4 MHz PLL 配置 `A0 11` 与 Android 路由）。收 RSP `40 00 01 00` 与 NTF `60 00 <len> 02 00 <ver>=0x20 <mfr_id> <mfr_len> <mfr_info...>`；遇到下载模式帧或 `0xA4`（时钟丢失）立即中止。
3. `CORE_INIT_CMD`（NCI 2.x）：发 `20 01 02 00 00`，收 `40 01 <len> 00 <features[4]> ...`，确认 `status = 0x00`、最大控制负载长度与功耗子状态支持位。
4. `RF_GET_LISTEN_MODE_ROUTING_CMD`：发 `21 02 00`，收 `41 02 01 00` 与 `61 02 ...`，用于诊断 Android 闪存路由留存情况并交叉核对线上 eSE `NFCEE_ID`。
5. 动态发现 eSE（禁止硬编码 `NFCEE_ID`）：发 `22 00 00`（NCI 2.0 负载为 0 字节），收 `42 00 02 00 <num_nfcee>` 及对应条数 `62 00 <len> <nfcee_id> <status> ...`。K90 实测返回 2 条 `62 00`：`0x80`（`DISABLED`、`protos=[]`、`hci_host_id=0x02`、`pwr_supply=0x00`）与 `0xC0`（`DISABLED`、`protos=[]`、`hci_host_id=0xC0`、`pwr_supply=0x01`），驱动动态选中 `0xC0`（跳过 `0x01`、`0x10` 与 `0x80`）。
6. 启用 eSE（`NFCEE_MODE_SET_CMD`）：若 `<status> == 0x01`（已连接但停用），发 `22 01 02 <ese_id> 01`，收 RSP `42 01 01 00` 后必须等待 NTF `62 01 01 00`（`phNxpNciHal_ext.cc:332-337`），并收集 `RF_NFCEE_DISCOVERY_REQ_NTF`（`61 0A`）。K90 实测在 `42 01 01 00` 与 `62 01 01 00` 之间依次上报三条 `61 0A`（Listen A `0x80`／ISO-DEP `0x04`、Listen B `0x81`／ISO-DEP `0x04`、Listen F `0x82`／T3T `0x03`）。电源链接默认保持 `0x00`。
7. `RF_SET_LISTEN_MODE_ROUTING_CMD`：按 `61 0A` 报告的能力筛选技术项，功耗掩码采用原厂 `0x3B`，空 AID 默认兜底项采用 NCI 2.0 前缀匹配类型 `0x12`（`NFC_ROUTE_TAG_AID 0x02 | NCI_ROUTE_QUAL_LONG_SELECT 0x10`）。Round 2 实机验证 SN220U 严格校验条目优先级顺序，须按 AID（`0x12`）-> Proto（`0x01`）-> Tech（`0x00`）排列（与 HyperOS 闪存路由表顺序一致）；将 Tech 排在 Proto／AID 之前会返回 `41 01 01 03`（`STATUS_FAILED`）。完整 5 项报文（26 字节负载 `0x1A`）见下方代码块，实测返回 `41 01 01 00` 且回读一致。
8. `RF_DISCOVER_CMD`（纯监听，零轮询）：发 `21 03 07 03  80 01  81 01  82 01`（Listen A、Listen B、Listen F，无 Poll 项，不主动发射射频场以降低待机功耗，对齐 `phNxpNciHal.cc:2684-2685`），实测返回 `41 03 01 00`。

```text
# 步骤 7：5 项 Listen 路由（严格按 AID 0x12 -> ISO-DEP 0x04 -> Tech A/B/F 顺序，功耗 0x3B）
TX: 21 01 1A 00 05  12 02 <ese_id> 3B  01 03 <ese_id> 3B 04  00 03 <ese_id> 3B 00  00 03 <ese_id> 3B 01  00 03 <ese_id> 3B 02
RX: 41 01 01 00
```

### 5.2 亮熄屏切换、休眠与退回 loader 静默

- 亮熄屏子状态：挂接 `annibale_panel_power(bool on)`（`annibale_rest.c:37`，由 `MiniFramebufferUserClient.inc:288` 调用）唤醒异步 NFC 工作线程，不在显示回调内执行阻塞 I2C。亮屏发 `20 09 01 00`（`SCREEN_STATE_ON_UNLOCKED`），熄屏发 `20 09 01 03`（`SCREEN_STATE_OFF_LOCKED`，由 `0x3B` bit 5 放行），均期望收 `40 09 01 00`。
- 休眠与通知排空：静默刷卡模式下不把 GPIO75 设为 PDC 唤醒源，避免熄屏刷卡唤醒 AP；在系统清醒时读空待处理的 `RF_NFCEE_ACTION_NTF`（`61 09`）。🔍 步骤 3 需验证休眠期间未读出的 `61 09` 会否阻塞连续多次刷卡。
- 退回 loader 静默（`loader_return.c`）：正常停机阶段（`loader_stop_poll`／`loader_return_timer`，与 `annibale_wifi_stop()` 并列）停止 NFC 工作线程，发送 `21 06 01 00` -> `21 03 07 03 80 01 81 01 82 01`（或保留配置 `20 00 01 00`）以保留关机刷卡，恢复 GPIO32／33 休眠配置并清除 `ANNIBALE_BUSY_NFC`。最终无锁 `loader_return()`（`loader_return.c:920`，与 `annibale_ir_quiesce()` 并列）仅在 `nfc_pins_borrowed` 置位时经有界无锁 MMIO 恢复借用的 GPIO32／33。

### 5.3 与后续读卡及纯 UID 模拟的统一接口

`/dev/annibale-nfc` 按[外设设计 §5.3](../plan/2026-12-20-nonstandard-peripherals-design.md#53-设备接口与-i2c)暴露原始 NCI 包读写与 ioctl。无用户态独占打开时，由内核静默配置（或启动一次性 `nfctool ce-start`）保持 eSE 纯监听；用户态打开 `/dev/annibale-nfc` 后暂停静默会话并接管原始 NCI 通道，既可切入纯 UID 模拟（写 `NFCC_CONFIG_CONTROL 0x85 = 0x00`、`0x30`～`0x33`、Tech A 路由至 DH `0x00` 与 Listen A），也可执行普通标签读取（`RF_DISCOVER_MAP`、Poll `RF_DISCOVER` 与 `ConnID 0` 收发），关闭设备后发送 `RF_DEACTIVATE(Idle)`，并按需恢复 `0x85 = 0x01` 与 eSE 纯监听。

## 6. 实机验证记录与待核实项

### 6.1 无卡实机联调结果（2026-12-25，3 轮）

以下三轮无卡联调均使用 `nfc=1` 显式启动，基带 QTEE CPFM（UID 119 `handle=10`）、后置光感／GPIO35（全程保持 `0x00000801`）、Goodix 触摸、Wi-Fi（`en0` UP）与运行态桌面巡检（`render-report.txt` 0 重启／0 GPU 停转／0 合并缺口）均无回归。原始串口流已按工作区规范清理，摘要留存在对应 `docs/progress/evidence/k90auto/` 目录。

| 轮次与内核 | 覆盖步骤 | 实机结论与关键读数 |
|---|---|---|
| Round 1（`kernel-12377-nfc1-nfc-r1`） | N0 只读归属与冷态快照 | ✅ 零引脚／总线写入停在 N0 门控；采得实时五元组 `qtee=(0,0,10,0,0xffffffff)`、冷态 `GPIO32..35=0x00000801`、`GPIO75=0x00000001` 与 `se0_cbcr=0x88004000`（`se0_clk_seen_on=0`），据此反汇编 `nxp-nci.ko:0x4ac` 并核对 `pinctrl-sm8750.c` bit 11／12／13 |
| Round 2（`kernel-12377-nfc2-nfc-r2`） | N0 + N1 `nfctool init` + `ce-start` 排障 | ✅ N0 与 N1 全通（124 ms、`tx=4 rx=8`、零 `0xA4`）：读出 SN220U `nci_ver=0x20`、`mfr_id=0x04`、`mfr_info=11 c1 01 01 3f`、`features=0x00063e3a`（`hci_net=0`、`switched_off=1`、`pwr_substate=1`）、6 个 RF 接口（`0x00/0x01/0x02/0x80/0x81/0x83`）、9 条 HyperOS NV 路由及 `NFCEE 0x80`/`0xC0`（`protos=[]`、`hci_host_id=0xC0`、`pwr_supply=0x01`）；经 `nfctool raw` 定位 `RF_SET_LISTEN_MODE_ROUTING` 必须采用 `AID -> PROTO -> TECH` 顺序（原 `TECH -> PROTO -> AID` 返回 `0x03`） |
| Round 3（`kernel-12377-nfc3-nfc-r3`，`xnu12377-nfc3.bin`） | N0 + N1 + `ce-start` + 亮熄屏切换 + 休眠检查 + `loader_return` | ✅ 全链路通过：Round 2 `recover-loader.py` 经 `annibale_nfc_stop()` 收敛至 `result: idle`；N1（107 ms、`wired=0`）读回 SN220U 持久化的 5 条路由；`ce-start`（154 ms）返回 `CE_ACTIVE`（`ese_id=0xc0`、`pwr=0x3b`、`routing_entries=5`）；反复锁屏／亮屏异步更新 `ce_screen_state`（`OFF_LOCKED 0x3` <-> `ON_UNLOCKED 0x0`，累计 `power_updates=8`、`errors=0`、`clock_lost=0`、`timeouts=0`、`short_io=0`、`i2c_nack_retries=6`）；`ce-stop`（15 ms）-> `ce-start`（219 ms）通过；20 s `oem usb-rest` 下 `kern.annibale.chip_sleep` 中 `nfc` 阻塞计数为 `0` 且空闲无标星 |

### 6.2 分步验证计划与待核实清单

| 步骤 | 执行内容 | 状态与通过标准 |
|---|---|---|
| 0（零代码基线） | 在 Android 小米钱包开启 NFC 并启用默认门卡，确认亮屏／熄屏刷门禁后正常重启到 iOS，依次在亮屏、熄屏、待机及暖重启后刷门禁 | 🔍 待持卡实测：确认关机卡模拟重启后是否直接可用及实际读卡距离，同时核实解锁 BL + KernelSU 下小米钱包开卡条件 |
| 1（N0 归属与冷态只读） | `annibale_qtee_nfc_secure_check()` 与只读 TLMM／CBCR 探测（零写入） | ✅ 已通过（Round 1～3）：`owner=AP`（`invoke_res=10`）、`egpio_blocked_mask=0`、`se0_cbcr=0x88004000` 持续停钟、基带 `qtee_pfm_ok` 无回归 |
| 2（N1 VEN + 开漏 I2C + NCI 初始化） | `/dev/annibale-nfc` 开漏 I2C（含待机 NACK 重试与 `loader_return.c` 静默）及 `nfctool init` | ✅ 已通过（Round 2～3）：SN220U NCI `0x20`、`mfr_id=0x04`、零 `0xA4`、动态选中 `0xC0`、GPIO35／后置光感／触摸／Wi-Fi 无回归 |
| 3（静默刷卡与休眠验收） | 启用 eSE `0xC0`、下发 `0x3B` 监听路由（`AID -> PROTO -> TECH`）、纯监听 `RF_DISCOVER(80/81/82)` 与 `annibale_panel_power()` | ⚠️ 无卡控制面 ✅ 已通过（Round 3）；🔍 待补测真实门禁连续 5 次亮屏／熄屏／深度休眠刷卡，以及开机 5 min 后长待机 `slept > 0`（`SS3`、`xo.lvl=0`）下零 `0xA4` 与未读 `61 09` 连续刷卡表现 |

### 6.3 剩余待实机核实项

1. 🔍 Android 开卡与关机刷卡基线（步骤 0）：HyperOS `OS3.0.303.0.WPKCNXM` 在 `_b` 槽解锁 BL 与 KernelSU 下，小米钱包能否直接开通门禁卡，以及正常重启进入 iOS 后的关机卡模拟（PLM）可用性与耦合距离。
2. 🔍 真实门禁刷卡与深睡时钟／通知表现（步骤 3 尾项）：开机 5 min 后进入 `kern.annibale.chip_sleep` `slept > 0` 深度 `SS3` 芯片休眠（`xo.lvl = 0`）期间是否仍零 `0xA4`（`INPUT_CLOCK_LOST`），AP 休眠期间未读出的 `RF_NFCEE_ACTION_NTF`（`61 09`）会否阻塞连续多次刷卡，以及亮屏／熄屏／深睡态真实门禁刷卡通过率。
3. 🔍 方向二备选扩展边界（仅在未来考虑独立管理 App 时核实）：实测 `62 00` 报 `protos=[]` 与 `hci_net=0`，需核实 K90 `eSE2` NCI Wired Mode 是否需要厂商私有配置开启、小米 MIFARE 虚拟卡是否支持 CRS 查询／切换（不返回 `6985`），以及 `libsn220u_fw.so` 是否接受 `LA_SEL_INFO = 0x08` 与熄屏锁屏态下 DH Tech A `0x39` 路由。

## 7. 静态资料来源与核对范围

- 顶层文档与板级数据：`docs/plan/2026-12-20-nonstandard-peripherals-design.md`、`docs/analysis/annibale-hw-map.md`、`docs/analysis/data/annibale.dts.gz` 与 `annibale-backup/README.md`。
- 内核与用户态子模块：`hackios-xnu-kernel`（`annibale_qtee.{c,h}`、`annibale_nfc.{c,h}`、`annibale_nfc_{i2c,ce}.inc`、`annibale_modem_qteels.inc`、`annibale_sensors*.{c,inc}`、`annibale_touch_bus_private.h`、`mhi_pcie_power.c`、`annibale_rpmh_sleep.inc`、`annibale_rest.{c,h}`、`loader_return.c` 与 `xnuloader/identity_v57.h`）以及 `hackios-xnu-userland`（`nfctool.c`、`nfc_nci.h`、`mkjobs.py`、`init_mount.inc` 与 `inject_sb26.c`）。
- iOS 26.6.2（23G90）系统二进制：`23G90__iPhone18,3` `dyld_shared_cache`（`SpringBoard.framework`、`NearField.framework`、`PassKitCore.framework`、`PassKitUI.framework`、`libMobileGestalt.dylib`、`libPN548_API.dylib`）与 `rootfs`（`passd`、`nfcd`、`seserviced`、`com.apple.passd.plist`、`com.apple.nfcd.plist`）。
- 原厂驱动与板级配置：本地 `OS3.0.303.0.WPKCNXM` `vendor_dlkm.img` 提取的 `nxp-nci.ko`（SHA-256 `4a1a36f9a49e768124f754142b72efade2bd9144498fd2b6af315081c762f293`）；公开 `annibale` 提取树 `SM8750-AB/vendor_xiaomi_annibale@5d498c3f` 与 `soytony/proprietary_vendor_xiaomi_annibale@1e150983` 的 `vendor/etc/libnfc-nxp.conf`、`vendor/etc/libnfc-nci.conf`、`vendor/libnfc-nxp_RF.conf` 与 VINTF 清单。
- 上游驱动与协议规范：小米 `gcc-sun.c`（`f66f8c8b`）、Linux 主线 `pinctrl-sm8750.c` 与 `pinctrl-msm.c`、AOSP `android16-release`（`hardware/nxp/nfc`、`hardware/nxp/secure_element`、`packages/modules/Nfc`、`packages/apps/SecureElement`）、`NXPNFCProject`（`nfcandroid_wiredse`、`NFC_NCIHAL_Nfc`）以及 GlobalPlatform Card Specification Amendment C。
