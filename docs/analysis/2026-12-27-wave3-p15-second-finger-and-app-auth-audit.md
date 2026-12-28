# Wave 3 审计：P15 第二指录入与第三方 App 指纹支付（23G90）

适用版本：iOS 26.6.2（23G90）、`hackios-xnu-kernel` 与 `hackios-xnu-userland` 当前 `k90-port` 分支。日期：2026-12-27。本轮设备无锁屏密码与已录指纹，且处于 Wave 2 冻结窗口内，所有结论来自 23G90 二进制静态反汇编、历史设备日志与宿主单元测试，真机实测留待 Wave 2 合入与后续手动复测。

## 1. 背景与范围

本审计对应两项 Wave 3 排查任务：

- P15 第二指录入与取消路径的目录一致性审计，核查 [2026-12-26 P15 录入评审](2026-12-26-p15-enrollment-review.md) 与 [Touch ID 可行性记录](2026-12-25-touchid-feasibility.md) 修复后是否仍存在会导致指纹丢失或永久 `ESTALE` 的缺口。
- 第三方 App（支付宝、微信等）应用内 Touch ID 支付失败的 23G90 全链路审计，拆解内核 `MiniACM` / `MiniAKSRefKey` 与用户态 `LocalAuthentication` / `BiometricKit` / `libBKDM1.dylib` 两侧的契约缺口。

## 2. P15 第二指录入与目录一致性剩余缺口

结合 `fp-b10r2/second-finger` 实测日志与 23G90 `BiometricSupport`、`PasscodeAndBiometricsSettings` 反汇编，核对 `ea58f63` 与 `6e070a27` 之后的当前实现，确认两处剩余缺口。

### 2.1 `performEnrollCommand:` 提交与取消竞态导致永久 `ESTALE`

在 `hackios-xnu-userland/userland/src/services/bkdm1_mesa.m`（L721–L775）中，驱动 `ANNIBALE_FP_IOC_ENROLL_STEP` 返回 `es.done != 0 && es.committed != 0` 时，新指纹已写入 TA SFS 与内核 `fp_ids`，随后 `_hwQueue` 通过 `dispatch_async(cmdQ, ...)` 异步调用 `publishEnrolledIdentity:`。存在两条路径会留下驱动 `N+1`、目录 `N` 的永久不一致：

- **提交后被取消或抢占**：若 `performCancelCommand` 或新操作在 `cmdQ` 执行该回调前递增 `_activeSeq`，回调命中 `atomic_load(&_activeSeq) != seq` 后直接返回（`enroll.stale done=1`），既不发布也不回滚内核中的新 UUID。
- **提交后目录发布失败**：若 `publishEnrolledIdentity:` 在内核提交后因写入 `user_000001f5.cat` 或更新属性失败返回错误，方法会撤回内存对象，但内核 `fp_ids` 仍保留新 UUID。

一旦驱动与目录计数不一致，`verifyMesaCatalog` 在后续所有 `match`、`enroll`、`removeIdentity` 与 `removeUserData` 上都会返回 `ESTALE`，用户无法通过设置页删除恢复。

修复设计（先落入独立无依赖头文件 `hackios-xnu-userland/userland/src/services/bkdm1_policy.h`）：

- 在 `isDone` 分支改用 `dispatch_sync(cmdQ, ...)`（与 `performMatchCommand:` 一致，且 `cmdQ` 不反向同步等待 `_hwQueue`）。
- 若此时已失效或 `publishEnrolledIdentity:` 失败（且 `rc != EEXIST`），在 `catacombLock` 下经 `bkdm1_enroll_rollback_authorized()` 严格校验回滚前置条件：只有当驱动列表恰好等于「当前内存目录并上本次新生成的 `uuid`」，且其余条目与 `uid == 501` 一一对应时，才对这个新 `uuid` 执行一次 `ANNIBALE_FP_DELETE_BY_UUID` 回滚；若原本已存在目录失配则拒绝删除，保持 `ea58f63` 的防误删约束不变。

### 2.2 `loadCatacomb` 清空内存列表后未清除 `kBKCatalogLoaded`

反汇编 23G90 `BiometricKitXPCServer::loadCatacomb`（`0x229511770`）显示，首次解锁恢复目录时服务端先持 `catacombLock` 调用 `[self clearTemplateList]`（`0x22951181c`）清空内存列表，再调用 `readCatacombState` 与 `loadCatacombForUser:501`。

当前 `bkdm1_catacomb.inc` 未覆写 `clearTemplateList` 或 `clearTemplateListForUser:`。若 `loadCatacombForUser:501` 因瞬时错误提前返回，内存列表已被清空为 0，而 `_userCatalogFlags` 仍保留 `kBKCatalogLoaded`（`0x2`），导致 `performGetCatacombStateCommand:` 持续上报 `Present|Loaded`（`0x3`）。由于 `checkCatacombForUser:`（`0x2294f3740`）仅在 `(state & 3) == 1` 时重载目录，内存列表会一直停留在空状态直到 `biometrickitd` 重启。

修复设计：覆写 `clearTemplateList` 与 `clearTemplateListForUser:`，在 `catacombLock` 下调用 `bkdm1_catalog_flags_on_clear()` 清除 `kBKCatalogLoaded` 并保留 `kBKCatalogDirty`，使瞬时失败后下一次 `checkCatacombForUser:` 可自动重载恢复，同时仍保护未落盘的删除操作。

## 3. 第三方 App Touch ID 支付全链路审计（23G90）

通过对 23G90 `Security`、`ModuleACM`、`MechTouchId`、`LocalAuthenticationCore`、`BiometricKit`、`BiometricSupport` 与 `libBKDM2.dylib` 的反汇编，确认支付宝/微信等应用内指纹支付失败同时受内核与用户态两类缺口影响。

### 3.1 23G90 原生契约汇总

| 组件与入口 | 实测地址 | 原生契约 |
| --- | --- | --- |
| `SecAccessControlCreateWithFlags` | `Security @ 0x188fb80dc` | 生成 DER ACL：`UserPresence (0x01)` -> `{"cpo": "DeviceOwnerAuthentication"}`；`BiometryAny (0x02)` -> `{"cbio": {"pbioc": <16B>}}`；`BiometryCurrentSet (0x08)` -> `{"cbio": {"pbioc": <16B>, "pbioh": <32B>}}`；`DevicePasscode (0x10)` -> `{"cup": true}`；`Or`/`And` -> `{"pkofn": 1\|N, ...}`；私钥签名使用 `osgn`。 |
| `ModuleACM::_fillConstraint:` | `ModuleACM @ 0xae44..0xb17c` | `cbio` 中 `pbioc` 或 `pbioh` 为空时，分别调用 `LACBiometryHelper::catacombUUID:`（`0x1b238b51c`，取 `NSUUID` 原始 16 字节）和 `biometryDatabaseHashForUser:error:`（`0x1b238b3e0`，32 字节 SHA-256），再校验 `isEnrolledWithoutHardware:error:`。 |
| `ACMContextGetExternalForm` | `ModuleACM @ 0x2928..0x2a18` | 调用 `cmd 19` 并将原始 16 字节句柄作为 `externalizedContext`，经 `BKOptionMatchForCredentialSet` 写入 `BiometricMatchOperation.acmContext` 且 `forCredentialSet = YES`。 |
| `ACMRequirement` 反序列化 | `LocalAuthenticationCore @ 0x1b235c734`、`ModuleACM @ 0x1a6ac` | 16 字节头（`type`, `state` `1=Unsatisfied/2=Satisfied`, `priority`, `data_len`）。`type=3`（`BiometryMatched`）载荷固定 221 字节：`+0x10` 4B flags（常规 Touch ID 为 0）、`+0x14` 16B prop 300、`+0x24` 16B prop 302、`+0x34` 32B prop 301、`+0x54` 80B prop 303（最多 5 个 UUID，长度须等于 `prop 304 * 16`）、`+0xa4` 4B prop 304 计数、`+0xa8` 4B prop 305、`+0xac` 65B prop 308。`type=4/5` 为 `And/Or`，`type=7` 为 `KofN`（`+0x10 u32 K`, `+0x14 u32 count`）。 |
| `BKMatchResultInfo` | `BiometricKit @ 0x1cb087e7c` | 读取 `BKMatchDetailLockoutState`、`BKMatchDetailUnlocked`、`BKMatchDetailCredentialAdded`、`BKMatchDetailResultIgnored`，与 `bkdm1_mesa.m` 发送键一致；`libBKDM2 @ 0x2a221b8a4` 确认 `outHash` 为 32 字节。 |

### 3.2 内核侧缺口（由 `@sys-apfs` 负责）

- `MiniAppleCredentialManagerCore.h` 缺少 `cmd 31`（`ACMGetAclAuthMethod`）。
- `MiniAppleCredentialManagerBio.h` 的 `VerifyAclConstraint`（`cmd 11`/`32`）未解析 DER ACL（`cbio`/`pbioc`/`pbioh`/`cup`/`cpo`/`pkofn`），硬编码返回 `kACMReqPasscodeValidated`（`type=1`，4 字节），未返回 `type=3`（221 字节）或 `type=7/5/4` 复合需求。
- `MiniAKSRefKey.h`（selector `0x2b`）仅放行 `bc == 10`（拒绝 `bc=12` `akpu` 与 `bc=9` `aku`），拒绝所有非布尔 ACL、限制 `external.len <= 48`、未校验 `acmh`，且拒绝 `kt != 0`（Secure Enclave EC P-256 密钥）。

### 3.3 用户态侧已确认缺口（由 `@peripherals` 负责）

- **SKS 锁定状态缺少 bit 9（`0x200`）**：
  - 23G90 `+[BKDevice extendedLockoutState:fromDeviceLockoutState:error:]`（`0x1cb082d94`）检查 `tbnz w3, #9`，未置位时固定置起 `extended |= 0x20`；`BiometricKitXPCServer::updateExpressModeStateWithLockoutState:`（`0x22950b3a4`）同样以 `0x208`（bit 3 与 bit 9）判断健康状态。
  - `LACBiometryHelper::_biolockoutStateForUser:request:error:`（`0x1b238aa88`）在 `isPurposeApplePay` 为真时保留 `0x20`，随后 `_lockoutErrorForExtendedState:userId:`（`0x1b238ad20`）直接报错 `LAErrorSubcode 27 ("Biometry is disabled for ApplePay")`。
  - 当前 `bkdm1_private.h` 的 `bkdm1_session_state()` 仅返回 `0x008`，从未置位 bit 9，且将密码退避与 5 次指纹失败合并为 `0x004`，未区分 bit 1（`0x002`，passcode lockout）与 bit 2（`0x004`，bio lockout）。`bkdm1_policy.h` 中的 `bkdm1_sks_lockout_state()` 按 23G90 位定义补齐，默认健康态返回 `0x208`。
- **`_catacombUUID`（`pbioc`）跨重启持久化缺口**：`bkdm1_catacomb.inc` 的 `loadPersistedConfig` 在 `protected_config.plist` 尚不存在时每次启动生成新的随机 `_catacombUUID`，而 `publishEnrolledIdentity:` 与 `performLoadCatacombCommand:` 均未同步写回 `protected_config.plist`。若重启后在 `loadCatacombForUser:` 之前查询 `identitiesDatabaseUUIDForUser:`，或后续仅修改受保护配置导致落盘，会造成 `pbioc` 变化，使绑定 `BiometryAny`/`BiometryCurrentSet` 的 Keychain 项失效。`bkdm1_catacomb_uuid_needs_persist()` 用于在录入发布或目录加载后同步持久化 `_catacombUUID`。

## 4. Wave 3 独立产出与后续集成

- 本轮在 Wave 2 冻结期间以纯新增文件交付 `hackios-xnu-userland/userland/src/services/bkdm1_policy.h` 与宿主测试 `hackios-xnu-userland/tools/tests/test-bkdm1-policy.py`（C11 与 C++17 ASan+UBSan），并修复两项损坏的宿主测试 `hackios-xnu-kernel/tools/tests/test-annibale-input.py` 与 `hackios-xnu-kernel/tools/tests/test-annibale-spu.py`。
- 待 Wave 2 提交解冻后，将 `bkdm1_policy.h` 接入 `bkdm1_private.h`、`bkdm1_mesa.m`、`bkdm1_catacomb.inc` 与 `test-bkdm1-catalog.py` / `test-bkdm1-align.py`，并在需要原生 `pbioh` 校验时按 `@sys-apfs` 的 `MiniACMCallbacks` 接口补接内核指纹列表 SHA-256 回调。

## 5. Wave 13 复核：S34 跨重启契约、ModuleACM 偏移与 GH #68 硬件边界

2026-12-28 针对 23G90 `ModuleACM.bundle/ModuleACM`、`Security.framework`、`AppleKeyStore.framework` 与 `/usr/libexec/securityd` 对当前已合入的 `MiniACM`、`MiniAKSRefAcl` 与 `annibale-fp` 做了全链路复核，确认并修复 5 处残余契约缺陷，同时明确 GH `#68` 的硬件边界：

- **`VerifyPolicy` 221 B 需求 `pbioh` 偏移多出 16 B**：23G90 `ModuleACM` `_DeserializeRequirement`（`0x1a714..0x1a754`）按 16 B 头 + 221 B 载荷拷贝，`ACMRequirementGetPropertyData(req, 301)`（`0x20ac4..0x20acc`）从 `req + 0x34` 读 32 B `pbioh`（`prop 303` UUID 位于 `req + 0x54`）。此前 `MiniAppleCredentialManagerBio.h` 写入 `req + 0x44`，已改为 `req + 0x34`；`MiniACMAcl.h` 也在 `BiometryAny` 与 `cpo` 中同步回填 `db_hash`。
- **`VerifyPolicy` 策略变更**：`DeviceOwnerAuthenticationWithPassword` 改为严格仅校验密码、拒绝 `biometry_matched`；该批次在允许生物识别时为 `DeviceOwnerAuthentication` 增加了密码与指纹二选一的要求。23G90 对复合要求的处理及后续修复见[第 6 节](#6-s39-第三方-vpn-新建配置时的本机认证)。
- **S34 重启后 `pbioh` 冷启动预加载**：重启后在 `biometrickitd` 首次触发 `ANNIBALE_FP_IOC_LIST` 之前，`annibale_fp_current_bio_hash()` 此前返回 `false`，使 `securityd` 在冷启动阶段跳过 `BiometryCurrentSet` 的 `pbioh` 校验。现新增 `annibale_fp_prime_bio_hash()`，在 `MiniAppleCredentialManager`（获取 `gACMLock` 前）与 `MiniAppleKeyStore` `kAKSRefKey`（获取 `gRefLock` 前）以无锁方式预读 `/private/var/annibale/fp/identities.bin` 并原子发布摘要，保持锁序无环且不在任何锁内执行 VFS I/O。
- **`acmh` 封装句柄匹配与 `kAKSRefKey` 回复缓冲容量**：`mini_acm_acl_check_keychain_op()` 与 `mini_acm_grant_biometry()` 统一复用 `mini_acm_find_ctx_in_ext()`（支持原始 16 B 及 `<= 256` B 封装外部句柄）；`MiniAppleKeyStore.cpp` `kAKSRefKey` 回复缓冲由 `640` B 扩大至 `MiniAKSRef::kMaxReplyBytes`（`672` B），覆盖带复合生物 ACL 的 `ocwe` 回复。
- **GH `#68` 与 Apple SEP 硬件边界**：23G90 `Security.framework`（`0x188fb80dc`）与 `securityd`（`0x100027140`、`0x10000e298`、`0x1001b3d20`）确认常规带生物 ACL 的 Keychain 项（`kt == 0`、`bc = 6..12`、`oc`/`oe`/`od`/`odel`/`ocwe`、`0xe007c008` / `0xe007c009` 错误码映射）已完整对齐；若第三方支付 SDK 显式要求 `kSecAttrTokenIDSecureEnclave`（`kt != 0`、`osgn` 硬件 EC P-256 签名与设备证明），属于缺失 Apple SEP 硬件的固有边界，内核继续对 `kt != 0` 诚实返回 `kReturnUnsupported` 而不伪造硬件密钥。

## 6. S39 第三方 VPN 新建配置时的本机认证

2026-12-28，[#90](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/90) 反馈两款应用在 v0.3.9 点「允许」后跳到设置，VPN 列表没有新增配置。手动添加 IKEv2 可以保存。[同机对照](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/90#issuecomment-8145350787)中，v0.3.5 创建的配置升级后仍能连接，重新添加失败。

v0.3.7 至 v0.3.9 的内核使用类型 5 表达密码和指纹二选一。23G90 能解析该类型，但创建认证界面时会返回内部错误。S39 已改用类型 7。[设置密码后](#65-仅设置密码时的真机回归)，K90 的独立测试应用已能保存配置并建立本机隧道。[移动用户查询修复](#69-移动用户读取设备状态)后，未设置密码时点「允许」即可保存。

### 6.1 从允许到保存

| 阶段 | 23G90 调用与结果 |
|---|---|
| 应用申请添加配置 | 用户点「允许」后，`nehelper`（`0x10001f218`）在需要本机认证时暂存请求，打开带 `LocalAuthenticationTrigger` 和配置标识的设置页面。 |
| 设置发起认证 | `VPNPreferences` 的 `VPNController handleURL:`（`0x1ac9c`）经 `VPNConnectionStore`（`0x11f5c`）请求认证。`NetworkExtension`（`0x1bd33fd34`、`0x1bd33fda8`）预检和执行都使用策略 2，`LACACMHelper`（`0x1b235f334`）将其映射到 `DeviceOwnerAuthentication`。 |
| 选择认证方式 | `LocalAuthenticationCore` 的 `_DeserializeRequirement`（`0x1b235c804`）保留类型 4 和 5。`ModuleACM`（`0x3acc..0x3ae0`）收到这两种类型后进入 `0x40d8`，以 `Unexpected ACM requirement: %d` 构造内部错误。类型 7 进入 `0x3f88`，通过属性 700（`0x20ad4`）读取所需数量并构造 `MechanismKofN`。 |
| 写入配置 | `nehelper` 的认证回调（`0x100015858`）仅在成功时进入 `0x10001bb64` 调用 `saveConfigurationToDisk:currentSignature:userUUID:isUpgrade:completionQueue:completionHandler:`。 |

### 6.2 版本对照

宿主用各版本的 `test-mini-acm.py` 构造相同的 `DeviceOwnerAuthentication` 预检请求，使用新上下文，不提供密码或指纹凭据。下表列出已设密码且允许使用生物识别时的结果。v0.3.5 尚无生物识别回调。原始记录见本地 `docs/analysis/local/2026-12-28-issue90/verify-policy.txt`。

| 内核 | 未满足认证时返回的要求 | 响应长度 |
|---|---|---|
| v0.3.5、v0.3.6、`21740be0` | 类型 1，密码 | 24 字节 |
| `dbeeae4b`、v0.3.7、v0.3.8、v0.3.9 | 类型 5，密码或指纹任选一项 | 281 字节 |
| S39（内核 `d1fdf6e6`） | 类型 7，2 项中满足 1 项 | 285 字节 |

内核 `dbeeae4b` 改变了返回类型，早于 AKS v2 运行时接入（`7fd2cb63`）。系统已解锁时，[生物识别可用性判断](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleKeyStoreCore.h#L919)检查密码、首次解锁和错误次数等条件，未检查指纹录入数量。因此 v0.3.7 至 v0.3.9 即使未录入指纹也可能返回类型 5。宿主将 `bio_allowed` 设为 `false` 时，v0.3.6 至 v0.3.9 均返回类型 1。

### 6.3 修复与回归范围

[策略验证](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleCredentialManagerBio.h#L148)与[钥匙串用户在场认证](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniACMAcl.h#L461)共用同一套序列化函数。类型 7 的头部声明内存载荷长 `0x58` 字节。序列化时在头部后依次写入所需数量、子项总数（各 4 字节）和各子项。普通本机认证的密码与指纹子项分别从响应偏移 28 和 48 开始，初始状态均为未满足。

[复合 ACL](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniACMAcl.h#L605)保留 `pkofn` 指定的数量。未指定时必须满足全部子项。锁屏解锁由 `MiniAppleKeyStoreArmBioUnlock` 处理，应用内指纹匹配通过 `MiniAppleCredentialManagerGrantBiometry` 更新当前认证上下文，两条路径的授权条件均未改动。

- [策略测试](../../hackios-xnu-kernel/tools/tests/test-mini-acm.py#L528)覆盖预检和执行、响应容量、指纹库摘要偏移，以及验证成功后返回单项结果。另用 6 个策略名、3 组密码和生物识别可用状态、预检和执行两种请求做了 36 组宿主对照，见本地 `docs/analysis/local/2026-12-28-issue90/verify-policy-fixed.txt`。
- [ACL 测试](../../hackios-xnu-kernel/tools/tests/test-mini-acm-aks-bio-acl.py#L301)覆盖命令 11 和 32、嵌套条件、二选一、两项都满足和三选二。要求两项时，仅有指纹匹配仍返回未满足。
- 17 项专项回归全部成功。XNU、用户态、启动卷与根盘已在独立目录构建，XNUP 中的内核、根盘和启动参数均已核对。原始记录见本地 `docs/analysis/local/2026-12-28-issue90/` 下的 `regression.log`、`xnu.log`、`userland.log`、`flashboot.log`、`package.log` 和 `verify.log`。

全仓宿主检查首次运行 532 项。补齐图像工具的 Python 依赖和 GPU、Mesa 对照输入后，按测试文件去重统计，518 项成功、14 项失败、0 项跳过。14 项在未修改的基线（顶层 `ddca75b`、内核 `193d91cc`、用户态 `31f21d6`）也失败，涉及 10 项 Adreno 外部对照、GPU 调度、芯片休眠、引导器行数和真机工具。逐项结果见本地 `docs/analysis/local/2026-12-28-issue90/regression-summary.json`。

真机复现时，按点击「允许」的时间核对 `coreauthd` 和 `nehelper` 的统一日志。`NetworkExtension` 在预检失败时记录 `Device cannot evaluate Local Authentication: %@`，执行认证失败时记录 `User failed Local Authentication, error = %@`。若认证已成功，继续检查保存回调的错误码。

### 6.4 未设置密码时仍出现密码输入框

2026-12-28，K90 从内存启动 `d1fdf6e6` 对应内核，未设锁屏密码、未录入指纹。设备上没有反馈中的两款应用，本轮用独立的 S39 Check 和 Packet Tunnel 扩展调用 `NETunnelProviderManager`。拒绝添加后收到 `NEVPNErrorDomain 5`，重新加载时测试配置数为 0。第二次点「允许」后打开设置并启动 `LocalAuthenticationUIService`，机主看到「输入 iPhone 密码」。该次请求未输入密码。

设备两次报告 `active=1 unavail=0 has_pin=0`。只读程序在同一次开机内调用 `MKBGetDeviceLockState` 和 `LACKeyBagProvider keybagForUserId:`，结果如下。

| 查询对象 | MobileKeyBag | LocalAuthentication | 结果 |
|---|---|---|---|
| 默认设备、系统用户 | 3 | 系统用户为 1 | 未设置密码 |
| 移动用户（UID 501） | -8 | 4 | 查询失败，认证服务判定已设置密码 |

23G90 的 `LACManagedConfiguration isPasscodeSet`（`0x1b2355398`）按调用方有效 UID 查询状态，仅将 1 识别为无密码。设备上的 `coreauthd` 以 UID 501 运行。只读程序自身以系统身份调用 `isPasscodeSet` 返回 0，表中移动用户一行取自显式指定该用户的两项查询。

`MobileKeyBag`（`0x1cb44e3f4`）将 `DeviceHandle` 指定的 UID 取负，`aks_get_device_state`（`0x1e4ae37d0`）用该句柄调用 [AppleKeyStore 的设备状态查询](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleKeyStore.cpp#L798)。[句柄查找](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleKeyStoreCore.h#L657)拒绝负值，查询 `-501` 返回 `kMiniAKSReturnNotFound`。MobileKeyBag 将其映射为 `-8`，认证框架的状态表（`0x1b24d48f0`）再映射为 4。v0.3.6 的句柄查找也有该限制。

实测策略 2 预检返回可用，策略 1 预检和执行都返回 `-7`（未录入指纹）。在未设密码的条件下，MiniACM 返回单项密码要求。

2026-12-29 复核 23G90。若认证服务正确识别无密码，`LACPasscodeUserHelper isPasscodeSetForUser:error:`（`0x1b238fffc`）会返回 `LAErrorPasscodeNotSet`（`-5`）。`NetworkExtension` 的 `shouldPromptForLocalAuthentication`（`0x1bd3402ac`）调用 `canEvaluatePolicy:error:` 预检策略 2。仅当预检失败且错误码为 `-5` 时返回否。用户仍须允许添加 VPN 配置，随后跳过本机认证。该分支没有设置新密码的步骤。此结论来自系统二进制，未用原装 iPhone 对照。

对内核 `a9c6dc3b` 的宿主检查覆盖未设密、已设密解锁、已设密锁定和恢复无密码四种状态。默认句柄依次得到 3、0、1、3，移动用户句柄始终查找失败。已设密时，查询失败与实际状态都会使认证服务判断为已设密码。[关闭密码时连续输入两次](2026-12-19-s33-passcode-ratchet.md#123-关闭密码时连续输入两次)还涉及独立的操作授权。记录见本地 `docs/analysis/local/2026-12-29-s39/` 下的 `state.cpp`、`state.log` 和 `ne_selectors.py`。

独立的 `keychain_test acl` 写入、回读比对和删除均成功。`keychain_test acl-presence` 禁用交互后读取返回 `-25308`，未取得数据，删除成功。原始记录在本地 `docs/analysis/local/2026-12-28-issue90/` 下的 `s39-aks-state.txt`、`s39-pin-check.json`、`s39-mkb.log`、`s39psallow.txt`、`s39-acl.log`、`s39-acl-presence.log` 和 `reuse-s39-vpn1/run/`。

### 6.5 仅设置密码时的真机回归

2026-12-28，机主在同一次开机中设置密码，指纹因[固件加载失败](2026-12-25-touchid-feasibility.md#1015-首次录入在采集前因连续内存不足失败)尚未录入。S39 Check 的策略 1 预检返回 `-7`，策略 2 可用。系统完成密码验证后，应用收到 `VPN save OK`，回调和再次加载都读到 1 条测试配置。设置的 VPN 列表也显示该配置，状态为未连接。

本机 Packet Tunnel 扩展未配置默认路由或外部服务器。启动后依次观察到连接中、已连接、断开中、未连接（`2 → 3 → 5 → 1`）。此项只验证系统能启动和停止扩展。原始记录见本地 `docs/analysis/local/2026-12-28-issue90/` 下的 `s39-vpn-status.json`、`reuse-s39-vpn1/run/s39pinafter.png` 和 `reuse-s39-vpn1/run/s39connect.png`。

### 6.6 删除重建和钥匙串交互读取时的认证上下文

同一轮中，应用内策略 2 验证成功。需要本人认证的测试钥匙串项目写入成功，读取时未出现验证页面，返回 `-25293`，清理成功。VPN 删除成功且重新加载后测试配置数为 0。再次添加时返回 `NEVPNErrorDomain 5`，重新加载后仍为 0，设备密码失败计数为 0。

| 设备时间 | 系统日志 |
|---|---|
| 22:44:38.282～.286 | S39 Check 为钥匙串读取创建上下文 37。`coreauthd` 获取容量信息返回 `-7`，报告无空位，强制删除 37，随后又用标识 37 评估 `od`。 |
| 22:49:19.243～.360 | `nehelper` 使用上下文 40 发起策略 2 验证。另一请求创建上下文时，`coreauthd` 同样报告无空位并使 40 失效，此时尚未完成密码输入。 |

23G90 的 `LACACMPoolsInfo _update`（`0x1b234f908`）通过 `ACMGetEnvironmentVariable(0x45)` 查询容量。回调（`0x1b2350ae0`）读取 26 字节。初始化逻辑（`0x1b234f954..0x1b234f988`）使用偏移 0 和 6 的 16 位字段计算可回收池的容量和已用数，偏移 2 和 8 对应不可回收池。可回收池容量需扣除不可回收池的已用数。

`d1fdf6e6` 的 MiniACM 只查通用变量表，未提供该只读统计。修复版按现有 64 个上下文槽位统计 `in_use`，外部引用不重复计数。宿主检查覆盖复用、满容量、逐次释放与拒绝写入统计值。两次失败的时间线见本地 `docs/analysis/local/2026-12-28-issue90/` 下的 `s39-acl-ui/results.ndjson`、`s39-recreate-ui/results.ndjson` 和 `reuse-s39-vpn1/run/s39reloaded.png`。

### 6.7 补齐容量统计后的真机回归

2026-12-28，第二轮内核加入[指纹固件内存预留](2026-12-25-touchid-feasibility.md#1016-开机预留指纹固件内存)，第三轮在此基础上只增加 MiniACM 容量统计。三轮均从内存启动，启动卷、根盘和启动参数相同。第三轮仍只设置密码，未录入指纹。

| S39 Check 操作 | 第三轮结果 |
|---|---|
| 读取要求本人认证的钥匙串项目 | 密码验证后读回内容一致，写入、读取和删除均返回 0 |
| 新建 VPN、删除后重新添加 | 两次保存均成功，重新加载后的测试配置数依次为 0、1、0、1。设置中可见该配置，状态为未连接 |
| 启动重建后的本机隧道 | 连接 3 秒后自动断开，状态依次为 `2 → 3 → 5 → 1` |
| 删除测试配置 | 删除成功，随后两次查询均为 0 条 |
| 取消应用内策略 2 验证 | 返回 `success=0 error=-2`（用户取消），见 `s39pool-cancelled.png` |

本轮验证了系统 API 和本机扩展。Shadowrocket、Surge、旧配置连接、手动添加 IKEv2 仍待实测。录入指纹后的结果见第 6.8 节。未设置密码时的状态查询问题见第 6.4 节。

18 项专项宿主测试和接口契约检查均成功。记录见本地 `docs/analysis/local/2026-12-28-issue90/s39-fp-2206/` 下的 `host-pool.log`、`contracts-pool.log`、`xnu-pool.log` 和 `xnu-pool-latest.log`。真机结果见 `reuse-s39-fppool1/run/` 下的 `s39pool-key-done.png`、`s39pool-again-done.png`、`s39pool-connect.png` 和 `s39pool-cleanup.png`。

第一轮结束前读取大日志时发生一次内核崩溃，记录为 `annsh` 进程的 `vm_map_range_lock ... no map entry`。恢复后继续第二轮。现场见 `s39-fp-2206/panic-round2.log`，触发原因待查。

第二轮和第三轮的 `render-report.txt` 记录启动时 CPU 峰值分别为 100.8 ℃ 和 97.7 ℃。第三轮回到桌面时，两个 CPU 温区为 38.0 ℃ 和 38.4 ℃，GPU 为 38.6 ℃，电池为 35 ℃。巡检前后 10 个进程的 PID 一致，未见 GPU 拒绝请求或整屏亮暗交替。记录见 `s39-fp-2206/` 下的 `s39-pool-clean-health.json`、`s39-pool-screen-health.json` 和 `s39-pool-final-health.json`。

### 6.8 录入指纹后的真机回归

2026-12-28，机主在第三轮系统中完成首枚指纹录入。S39 Check 使用新建的 `LAContext` 重新预检，策略 1 从 `-7`（未录入）变为可用，策略 2 仍可用。应用重新加载时测试 VPN 配置为 0 条。截图见本地 `docs/analysis/local/2026-12-28-issue90/s39-fp-2206/reuse-s39-fppool1/run/s39-registered-refresh.png`。

两次允许添加 VPN 后，设置都要求输入设备密码，期间未观察到指纹匹配请求。第一次取消认证，应用收到 `NEVPNErrorDomain 5`，重新加载两次均为 0 条。第二次完成密码验证后，设置显示 S39 Local Check，状态为未连接。应用内指纹匹配与锁屏解锁未在本轮验证。

取消结果见上述目录的 `s39-registered-cancelled.png`。设置列表和匹配记录见 `s39-fp-2206/` 下的 `s39reg-confirmvpn.json`、`s39reg-beforeallow.json`、`s39reg-verify.json` 和 `s39reg-postsave.json`。

### 6.9 移动用户读取设备状态

2026-12-29，修复限定在 [MiniAKS 设备状态编码](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleKeyStoreCore.h#L1161)。在单用户 K90 上，仅当系统密钥包已加载且无加载错误时，移动用户的 `-501` 才能读取同一份状态。设备状态和扩展状态共用这一入口。通用句柄查找仍拒绝负值，解锁、改密和密钥操作的权限不变。

[宿主测试](../../hackios-xnu-kernel/tools/tests/test-mini-aks.py)在旧逻辑下复现移动用户查询失败。修复后，无密码时读到 3，锁定并处于密码退避期时两种查询的返回内容逐字节一致。未加载系统密钥包和其他负句柄查询均失败。记录见本地 `docs/analysis/local/2026-12-29-s39/` 下的 `mobile-before.log`、`mobile-after.log`、`host-mobile.log` 和 `xnu-mobile29.log`。

同日 K90 第一轮从内存启动，内核以 `a9c6dc3b` 为基线，包含移动用户状态查询修复和临时策略日志。测试中系统始终报告 `has_pin=0`。默认、系统和移动用户的 MKB 查询均返回 3，两种用户的 LA 状态均为 1。S39 Check 的策略 2 预检从可用变为 `-5`，策略 1 仍为 `-7`。内核对策略 2 的预检仍返回未满足的密码要求。

第一次拒绝添加 VPN，应用收到 `NEVPNErrorDomain 5`，测试配置仍为 0 条。第二次允许后直接收到保存成功回调，未要求输入密码或设置新密码。重新加载后只有 1 条，设置中 S39 Local Check 显示未连接。删除后重新加载为 0 条。

本地记录见同目录的 `reuse-s39-observe29-a/manifest.json`、`obs-a-pinstate.json`、`observe29/10-reload.json`、`obs-a-07deny.json`、`obs-a-09result.json`、`obs-a-10reload.json`、`obs-a-13vpn.json` 和 `obs-a-15removed.json`。
