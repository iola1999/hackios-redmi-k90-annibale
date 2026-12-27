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
| `ACMRequirement` 反序列化 | `LocalAuthenticationCore @ 0x1b235d51c`、`ModuleACM @ 0x1a6ac` | 16 字节头（`type`, `state` `1=Unsatisfied/2=Satisfied`, `priority`, `data_len`）。`type=3`（`BiometryMatched`）载荷固定 221 字节：`+0x10` 4B flags（常规 Touch ID 为 0）、`+0x14` 16B prop 300、`+0x24` 16B prop 302、`+0x34` 32B prop 301、`+0x54` 80B prop 303（最多 5 个 UUID，长度须等于 `prop 304 * 16`）、`+0xa4` 4B prop 304 计数、`+0xa8` 4B prop 305、`+0xac` 65B prop 308。`type=4/5` 为 `And/Or`，`type=7` 为 `KofN`（`+0x10 u32 K`, `+0x14 u32 count`）。 |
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
- **`VerifyPolicy` 策略语义补齐**：`DeviceOwnerAuthenticationWithPassword` 改为严格仅校验密码、拒绝 `biometry_matched`；未满足的 `DeviceOwnerAuthentication` 在 `bio_allowed == true` 时输出复合 `Or(PasscodeValidated, BiometryMatched)`，与 `MiniACMAcl.h` 的 `eval_cpo` 保持一致。
- **S34 重启后 `pbioh` 冷启动预加载**：重启后在 `biometrickitd` 首次触发 `ANNIBALE_FP_IOC_LIST` 之前，`annibale_fp_current_bio_hash()` 此前返回 `false`，使 `securityd` 在冷启动阶段跳过 `BiometryCurrentSet` 的 `pbioh` 校验。现新增 `annibale_fp_prime_bio_hash()`，在 `MiniAppleCredentialManager`（获取 `gACMLock` 前）与 `MiniAppleKeyStore` `kAKSRefKey`（获取 `gRefLock` 前）以无锁方式预读 `/private/var/annibale/fp/identities.bin` 并原子发布摘要，保持锁序无环且不在任何锁内执行 VFS I/O。
- **`acmh` 封装句柄匹配与 `kAKSRefKey` 回复缓冲容量**：`mini_acm_acl_check_keychain_op()` 与 `mini_acm_grant_biometry()` 统一复用 `mini_acm_find_ctx_in_ext()`（支持原始 16 B 及 `<= 256` B 封装外部句柄）；`MiniAppleKeyStore.cpp` `kAKSRefKey` 回复缓冲由 `640` B 扩大至 `MiniAKSRef::kMaxReplyBytes`（`672` B），覆盖带复合生物 ACL 的 `ocwe` 回复。
- **GH `#68` 与 Apple SEP 硬件边界**：23G90 `Security.framework`（`0x188fb80dc`）与 `securityd`（`0x100027140`、`0x10000e298`、`0x1001b3d20`）确认常规带生物 ACL 的 Keychain 项（`kt == 0`、`bc = 6..12`、`oc`/`oe`/`od`/`odel`/`ocwe`、`0xe007c008` / `0xe007c009` 错误码映射）已完整对齐；若第三方支付 SDK 显式要求 `kSecAttrTokenIDSecureEnclave`（`kt != 0`、`osgn` 硬件 EC P-256 签名与设备证明），属于缺失 Apple SEP 硬件的固有边界，内核继续对 `kt != 0` 诚实返回 `kReturnUnsupported` 而不伪造硬件密钥。
