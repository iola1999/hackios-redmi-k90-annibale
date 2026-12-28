# S33 锁屏密码设置入口无界面

跟踪：[GitHub #30](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/30)。

v0.3.3 点击「打开密码 / Turn On Passcode」后无界面、无报错。本文结合 iOS 26.6.2（23G90）系统二进制反编译、系统卷 feature flags、当前内核源码、上游实现与 K90 真机受控日志（2026-12-19，`12377-fb-overlay7`）定位根因。

## 1. 初始故障与当前进度

2026-12-20，用户在 K90 上确认密码设置、改密与再次锁屏验收通过。密码页入口见[第 11 节](#11-正确密码验证后返回设置首页)，改密与侧键锁屏见[第 12 节](#12-改密与再次锁屏)。

保护范围限于系统界面的软件锁屏。密码由软件 keybag 校验，设备没有 Apple SEP，数据卷未启用原生文件数据保护。当前实现不能提供 iPhone 的硬件密钥隔离和离线数据保护。

真机日志与反编译共同证实：点击「打开密码」后已通过 `profiled` / ManagedConfiguration 预检并进入 `LAPasscodeChangeService`，但整条 `LocalAuthentication` / `coreauthd` 链路因内核缺少 `AppleCredentialManager` IOKit 服务而连续返回 `-5`，最终被 `PasscodeAndBiometricsSettings` 静默记录并退出，新密码界面不会创建。

实测共命中三处同一根因（`AppleCredentialManager` 缺失，返回 `-5`）：

1. 进入「设置 → 密码」页面时，`coreauthd` 查询 DTO KV 存储（`key: 7`）失败：`Error Domain=com.apple.LocalAuthentication.Storage Code=2 "ACM failed to query the value: -5"`。
2. 点击「打开密码」创建 `LAContext` 时，`ACMContextCreate` 立即失败：`Error Domain=com.apple.LocalAuthentication Code=-10 "ACMContextCreate failed: -5"`。
3. 随后 `LAPSPasscodeChangeAuthorizerDTOAdapter` 因系统卷 `DimpleKey_PassChange = FeatureComplete` 进入 `LARatchet armWithOptions:completion:`，`LACDTORatchetManager` 查询 ratchet 状态经 `_ACMSEPControl`（12 字节载荷 `{1, 2, 0}`）失败：`Error Domain=com.apple.LocalAuthentication Code=-1000 "Failed to fetch ratchet state and config (stat: -5)"`。

该错误外层包装为 `LAPasscodeServiceErrorDomain Code=4` / `LARatchetErrorDomain Code=1` 传回 `PABSPasscodeLockController`，后者在完成块中只写入一条 `os_log_error` 并 dismiss，不弹出任何 UI 或告警，与 issue 描述一致。

## 2. 点击后的完整调用链

`PasscodeAndBiometricsSettings`、`LAEmbeddedUI` 与 `LocalAuthenticationCore` 的静态调用链（已与真机 `senderProgramCounter` 逐帧核对）如下：

| 阶段 | 核对结果 |
|---|---|
| 设置页点击入口 | `PABSPasscodeLockController::togglePasscode:`（`0x2688b5164`）经 `showPINSheet:` 到 `_showLocalAuthenticationPINSheet:`（`0x2688b5bf0`），无密码分支（`case 0: "PMSET"`）调用 `showLocalAuthenticationPasscodeChangeFlowFromPresentingController:...`（`0x2688b626c`）启动 `LAPasscodeChangeService`。 |
| MDM 预检 | `LAPSPasscodeChangeController::_runWithCompletion:`（`0x23f669098`）调 `_checkCanChangePasscodeWithCompletion:`（`0x23f6695dc`），先调 `canChangePasscodeWithError:` 进入 `LAPSPasscodePersistenceMCAdapter::canChangePasscode` 与 MC `isPasscodeModificationAllowed`。真机确认此步通过。 |
| 复合授权器 | `LAPSPasscodeChangeAuthorizerBuilder`（`0x23f656924` / `0x23f656a3c`）先执行受 `PasscodeServicesProtection` 控制的 entitlement 校验，再执行 `LAPSPasscodeChangeAuthorizerDTOAdapter::authorizeWithCompletion:`（`0x23f64d244`）。 |
| feature flag 与 ratchet arm | `_authorizePasscodeChangeWithCompletion:`（`0x23f64d2f8`）检查 `os_feature_enabled("LocalAuthentication", "DimpleKey_PassChange")` 为真，以 `com.apple.LocalAuthentication.passcode.change` 构造六项选项并调 `LARatchet armWithOptions:completion:`（`0x23f64d7e0`）。 |
| policy 评估与状态查询 | `LACDTORatchetManager::_performArmRequestWithContext:options:completion:`（`0x1b237cfe0`）先用 `LAContext` 评估 `evaluateCorePolicy:1026`，其回调（`0x1b237d10c`）再调 `stateCompositeInContext:completion:`；最终回调（`0x1b237d240`）先检查 `stateComposite` 错误，无错后再检查 `evaluateCorePolicy:1026` 错误（`else if (a1[4])`），任一非空均中止流程。 |
| 静默吞错终点 | 错误经 `LAPSPasscodeChangeController`（`0x23f669178`）跳过 `_fetchOldPasscode:` / `_fetchNewPasscode:` 直接回传；`PABSPasscodeLockController` 完成块（`0x2688b6e10`）在错误非空时只调 `0x2688d8e48` 打 `os_log_error` 并 dismiss，不弹任何提示。 |

## 3. 系统卷 feature flag

用 `hackios-xnu-userland/tools/apfs/apfs.py` 直接读取 `userland/system26.apfs` 的 `/System/Library/FeatureFlags/Domain/LocalAuthentication.plist`，以下键均为 `DevelopmentPhase = FeatureComplete`：

- `DimpleKey`
- `DimpleKey_PassChange`
- `PasscodeChangeService`
- `PasscodeVerificationService`
- `PasscodeServicesProtection`

`os_feature_enabled` 由系统盘 `libsystem_featureflags.dylib` 实现，读取 `/System/Library/FeatureFlags/Domain/<domain>.plist` 与 `/Library/Preferences/FeatureFlags/Domain/`。因此未修改的 iOS 用户态固定启用 `DimpleKey_PassChange` 与 `PasscodeServicesProtection` 分支。

## 4. `AppleCredentialManager` 的完整依赖面

反编译 `LocalAuthenticationCore` 中的 ACMLib 传输层（`0x1b234fda0`、`0x1b2350234`、`0x1b23503f8`）确认：ACMLib 初始化使用 `IOServiceMatching("AppleCredentialManager")` 打开 user client，并统一经 `IOConnectCallStructMethod(conn, /*selector=*/0, ...)` 发送由 `LibCall_BuildCommand` 打包的序列化命令；匹配不到服务时返回 `-5`（`0xfffffffb`）。

该通道不仅服务于 ratchet 的 `_ACMSEPControl`（12 字节载荷 `{1, 2, 0}`），`sub_1B234FDA0` 的 24 处交叉引用与 `sub_1B2350234` 的 9 处直接调用覆盖整个 `LocalAuthentication` / `coreauthd` 底座：

- 上下文与凭证管理：`ACMContextCreateWithFlags`、`ACMContextCreateWithExternalForm`、`ACMContextDelete`、`ACMContextGetExternalForm`、`ACMContextAddCredentialWithScope`、`ACMContextRemoveCredentialsByTypeAndScope`、`ACMContextContainsCredentialTypeEx`、`ACMContextSetDataEx`、`ACMContextCopyData`、`ACMContextGetInfo`。
- 策略与环境变量：`ACMContextVerifyPolicy`、`ACMContextVerifyPolicyEx`、`ACMContextVerifyPolicyWithPreflight`、`ACMGetEnvironmentVariable`、`ACMSetEnvironmentVariable`、`ACMSetEnvironmentVariableWithAccessPolicy`。
- 控制与探活：`ACMSEPControl`、`ACMSEPControlEx`、`ACMKernelControl`、`ACMPing`。

无密码场景下，`evaluateCorePolicy:1026` 还会经过 `LACDTOPolicyProcessorEmptyPasscode`（`0x1b238521c`）向 `ACMContext` 注入空密码凭证，且 `LACDTOFeatureController` 经 `LACDTOKVStore` 读写 ACM 存储。因此只补 ratchet 的 4 条 SEP 控制命令不足以让密码界面出现，必须连同基础 `ACMContext`、环境变量/KV 与策略校验契约一并实现。

初始基线的内核源码与 MiniDrivers 注册点没有任何 `AppleCredentialManager` 或 `AppleSEPManager` 实现；`AppleKeyStore` 只由 [MiniAppleKeyStore.cpp](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleKeyStore.cpp) 注册。

## 5. 真机实测验证（2026-12-19）

在 K90 当前运行态（`12377-fb-overlay7`，`profiled[101]` 与 `coreauthd[124]` 均存活）执行一次受控验证：进入「设置 → 密码」（显示「失窃设备保护：关闭」），点击「打开密码」后保持停留在原页面，随后拉取 `/private/var/db/diagnostics/Persist/0000000000000cb8.tracev3`、`Special/0000000000000e24.tracev3`、`timesync/0000000000000004.timesync` 与内核日志核对：

| 时刻 | 进程 / 位置 | 实测日志与结论 |
|---|---|---|
| `20:51:03.917`～`.959` | `coreauthd[124]` (`0x1b23cc4f4`) | 进入密码设置页即触发 3 次 KVS 查询失败：`Finished KVS query: { key: 7, result: (null), error: Error Domain=com.apple.LocalAuthentication.Storage Code=2 "ACM failed to query the value: -5" }`。 |
| `20:51:49.828` | `Preferences[301]` (`0x2688b6718` → `0x23f665a94`) | 点击「打开密码」启动 `LAPasscodeChangeService`，MDM 预检通过。 |
| `20:51:49.835` | `Preferences[301]` (`0x1a92ee53c`) | `LAContext[2:(null)] failed to initialize`: `Error Domain=com.apple.LocalAuthentication Code=-10 "ACMContextCreate failed: -5"`。 |
| `20:51:49.835`～`.836` | `Preferences[301]` (`0x1b237c37c` → `0x1b24ad8f4` → `0x1b237c4e0`) | `LACDTORatchetManager` 调用 `stateCompositeWithCompletion:` 失败：`Error Domain=com.apple.LocalAuthentication Code=-1000 "Failed to fetch ratchet state and config (stat: -5)"`。 |
| `20:51:49.837` | `Preferences[301]` (`0x23f665f58` → `0x2688d8e9c`) | 外层返回 `LAPasscodeServiceErrorDomain Code=4` / `LARatchetErrorDomain Code=1` / `Code=-1000 (stat: -5)`，`PABSPasscodeLockController` 写错误日志后静默退出。 |
| 点击前后 | 内核日志（16482 行） | 无任何新增 `MiniAppleKeyStore ... selector ... not implemented` 记录，证实首阶段阻断完全发生在 `AppleCredentialManager`。 |

## 6. 初始版本的 keybag 能力

在 `12377-fb-overlay7` 上，`MiniAppleKeyStore` 是固定无密码、已解锁模型：`kAKSGetLockState` 返回 `0x6`，device state 的 `sls` 固定为 `kAKSLockStateDisabled`，只支持简化 wrap/unwrap 与若干状态查询／空操作，未实现 selector 在 `MiniAppleKeyStore.cpp:310` 记录 `selector 0x%x not implemented` 并返回 `kIOReturnUnsupported`。

该基线的 `mkjobs.py` DENY 列表包含 `keybagd`、`biometrickitd` 和 `sepd`。即使补齐 `AppleCredentialManager` 使新密码界面出现，实际创建密码、锁屏验证、错误计数、keybag 变更和重启持久化仍需要扩展 `MiniAppleKeyStore` 并评估 `keybagd` 启动条件。

## 7. 上游对照

| 实现 | 已具备能力 | 对本问题的覆盖 |
|---|---|---|
| HakiOS `hakios-xnu-kernel` `e0a081ab` | `drivers/iokit/MiniAppleKeyStore.cpp` 仍是固定无密码模型，未实现 selector 记录同类日志。 | 没有解决密码设置，也没有 `AppleCredentialManager`。 |
| UniXNU `AppleKeyStoreState` `4be1a2f7` | 实现 lock state、unlock device、system bag handle、device/extended state、bag UUID、generation、软件 wrap/unwrap、macOS 软锁屏与 selector 43 ref-key；使用 `native_aks_device_id` 与 `/private/var/.unixnu-aks-identity-v1` 持久身份文件。 | 仍无真实 keybag 与密码流程，也没有 `AppleCredentialManager`；其软件 wrapping、设备身份与 ref-key 可作 keybag 阶段参照。 |
| HackiOS 初始基线 `MiniAppleKeyStore` | 固定无密码状态、简化 wrap/unwrap 与部分通知／断言空操作。 | 缺少 `AppleCredentialManager`、真实 keybag 变更、持久化与 ref-key。 |

## 8. ACMLib 序列化协议反汇编契约

以下协议由 `LocalAuthenticationCore`（23G90 `dyld_shared_cache` 提取）逐函数反编译与反汇编核实。ACMLib 通过 `IOServiceMatching("AppleCredentialManager")` 打开 UserClient，所有调用统一走 `IOConnectCallStructMethod(conn, /*selector=*/0, inBuf, inSize, outBuf, &outSize)`，返回值即 `int32_t` ACM 状态码（`0` 成功、`-3` 参数无效、`-4` 内存不足、`-5` 通信错误、`-7` 未找到、`-14` 拒绝访问）。

### 8.1 请求帧头与命令表

请求头部由 `LibCall_BuildCommand`（`0x1b2350708`）构造，固定 8 字节，紧接命令载荷：

```c
struct acm_cmd_header {
    uint32_t magic;    /* 0x53435244 ('DRCS') */
    uint8_t  cmd_id;   /* 命令编号 */
    uint8_t  flags;    /* 固定 0 */
    uint8_t  sub_id;   /* 子编号 */
    uint8_t  version;  /* 固定 2 */
};
```

| `cmd_id` | 对应 ACMLib API | 输入载荷布局 | 输出布局 |
|---|---|---|---|
| `1` / `36` / `52` | `ACMContextCreate` / `CreateWithFlags` | 可选 flags（`flags & 1` 用 `52`，否则 `36`，返回 `-3` 时回退 `1`） | `handle[16] + u8 flags`，`36/52` 再附 `u32 cs_id`，共 17 或 21 字节 |
| `2` | `ACMContextDelete` | 16 字节句柄 | 空 |
| `3` | `ACMContextVerifyPolicyAndCopyRequirementEx` | 16 字节句柄 + NUL 结尾策略名（≤128B+NUL）+ `u8 preflight` + `u32 purpose` + 序列化参数表 | `u32 satisfied` + 序列化 `ACMRequirement` 树（最大 `0x1000`） |
| `4` | `ACMContextContainsCredentialTypeEx` | 16 字节句柄 + `u32 type` + `u32 scope`（24B） | `u32 found`（`0` 映射为 `-7`） |
| `5` / `15` | `ACMContextAddCredentialWithScope` / `ReplacePassphraseCredentialsWithScope` | 16 字节句柄 + 原始 `ACMCredential`（`32 + data_size` B）+ `u32 scope` | 空 |
| `9` | `ACMContextRemoveCredentialsByTypeAndScope` | 16 字节句柄 + `u32 type` + `u32 scope`（24B） | 空 |
| `13` | `ACMContextContainsPassphraseCredentialWithPurpose` | 16 字节句柄 + `u32 purpose` + `u32 scope`（24B） | `u32 found`（`0` 映射为 `-7`） |
| `18` / `37` | `ACMContextCreateWithExternalForm` | 16 字节 externalForm | `u32 exists + u8 flags`，`37` 再附 `u32 cs_id`，共 5 或 9 字节 |
| `19` | `ACMContextGetExternalForm` | 16 字节句柄 | 空（调用方直接导出原 16 字节句柄） |
| `25` | `ACMGetEnvironmentVariable` | `u32 var` | 原始字节（未设置返回 `-7`） |
| `26` | `ACMKernelControl` | `u32 ctrl` + `data[len]` | 原始字节 |
| `29` / `47` | `ACMPing` | 空 | 空 |
| `40` | `ACMContextSetData` | 16 字节句柄 + `u32 type` + `u32 len` + `data[len]` + 序列化参数表 | 空 |
| `41` | `ACMContextGetData` | 16 字节句柄 + `u32 type` + `u8 flags` + 序列化参数表 | 原始字节（未设置返回 `-7`） |
| `44` | `ACMSetEnvironmentVariable` | `u32 var` + `u32 ver(=2)` + `u32 len` + `handle1[16]` + `handle2[16]` + `data[len]` | 空 |
| `46` | `ACMContextGetInfo` | `u32 ver(=1)` + 16 字节句柄 + `u32 info_type`（24B） | `u32 present` + `u64 value`（≥12B） |
| `51` | `ACMSEPControl` / `ACMSEPControlEx` | 16 字节句柄 + 序列化参数表 + `u32 data_len` + `data[data_len]` | `u32 resp_len` + `resp[resp_len]` |

### 8.2 关键子结构布局

- **序列化参数表**（`sub_1B235FCB0`）：`u32 count` 后紧跟 `count` 项 `{ u32 type; u32 size; u8 data[size]; }`。
- **Passphrase 凭证**（`LibCall_ACMCredentialSetProperty` `0x1b24b6838`，`type == 2`）：偏移 `+0x00` 为 `u32 type(2)`，`+0x1C` 为 `u32 data_size`，`+0x20` 为 `u32 purpose`（属性 201），`+0x24` 为 `u32 len`，`+0x28` 为 `len` 字节密码明文（属性 200）。
- **策略名映射**（`+[LACACMHelper acmPolicyForPolicy:]` `0x1b235f2b0`）：`1` → `DeviceOwnerAuthenticationWithBiometrics`，`2` → `DeviceOwnerAuthentication`，`1023` → `DeviceOwner`，`1025` → `LBDeviceOwnerAuthentication`，`1026` → `BiometricRatchetAuthentication`。
- **Requirement 树**（`DeserializeRequirement` `0x1b235c734`、`Util_AllocRequirement` `0x1b235c190`）：每个节点头为 `{ u32 type; u32 state; u32 priority; u32 payload_len; }`（`state == 2` 表示满足，`1` 表示未满足）。类型 4 和 5 后接 `u32 child_count` 及子节点。创建本机认证界面时，复合条件使用 [`KofN(7)`](2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#63-修复与回归范围)，后接 `u32 k` + `u32 child_count` 及子节点。叶节点载荷长度：`1`（PasscodeValidated）为 4B，`2`（PassphraseEntered）为 136B，`3`（BiometryMatched）为 221B，`26`（Ratchet）为 28B。
- **环境变量映射**（`LACSecureStorage::_acmVariableForKey:` `0x1b2358508`）：`key: 7`（DTO 开关）对应 `var = 0x2b`（43）；`LACSecureStorage::_variable:completionHandler:`（`0x1b23cf2dc`）收到 `-7`（未设置）时正常返回 `(nil, nil)`，等价 DTO 关闭。其余映射为 `1->0xd, 3->0x25, 4->0x26, 6->0x29, 11->0x2e, 12/14->0x33, 15->0x32, 16->0x34, 17->0x35, 18->0x36, 19->0x37, 20->0x3c, 22->0x3e, 23->0x3f, 24->0x43, 25->0x3d, 1001->0x2a`。
- **`ACMSEPControl` Ratchet 载荷**：`+{LACACMHelper}` 调用时载荷前 12 字节为 `{ u32 cmd, u32 sub, u32 flags }`：
  - `{ 1, 2, 0 }`（12B，`ratchetStatusWithConfig:` `0x1b23b28ac`）：`LACDTORatchetSEPStateParser` 直接从返回 `NSData` 偏移 `[0x00..0x38)` 读 56B config（`0x1b23ae000`），从 `[0x100..0x14B)` 读 75B status（`0x1b23ae044`），最小总长 `0x14B`（331 字节）。status 内 `+0x00` 为 `u32 state`（`0` 为 NotStarted，`1..4` 映射为 `1..4`），`+0x4A` 为 `u8 grace_state`（`3` 表示 `LACDTOGracePeriodState.nullInstance`）。
  - `{ 1, 1, 0 }`（12B，`resetRatchet:` `0x1b23b484c`）：复位 ratchet 状态。
  - `{ 1, 4, 0 }`（12B，`notifyBiometricMatchOperationStartAttempted` `0x1b23b5794`）：生物识别尝试通知。
  - `{ 4, 0, 1, secret[32] }`（44B，`setSecretForPasscodeStash:` `0x1b23b4df4`）：记录临时 stash secret。

## 9. `keybagd` 与 `AppleKeyStore` 原生持久化契约

提取 `system26.apfs` 中的 `/usr/libexec/keybagd` 并联动反编译 `MobileKeyBag` 与 `AppleKeyStore`（均来自 23G90），确认 `keybagd` 原生完整支持无 SEP、无 eAPFS、无 `AppleEffaceableStorage` 设备：

1. **无 SEP 分支**：`seshat_is_supported`（`0x10001e238`）在 `MGCopyAnswer("HasSEP")` 为假时返回 `0`，`MKBKeyBagChangeSystemSecret` 经 XPC `com.apple.mobile.keybagd.xpc` 直接进入 `KBChangeSystemNonSeSecret`（`0x10001ce48`），不访问 `Seshat` 或 `sepd`。
2. **无 eAPFS 与无 `MNT_CPROTECT` 分支**：`MKBDeviceSupportsEnhancedAPFS`（`0x100004294`）查询 `IODeviceTree:/filesystems` 的 `e-apfs` 属性，不存在时返回 `0`；`KBMapDeviceBag("/private/var/")`（`0x100004bf0`）检查 `statfs().f_flags & MNT_CPROTECT (0x80)`，未置位时直接返回 `0`。
3. **无 Effaceable Storage 直接落盘**：`KBSaveKeyBag`（`0x10001c150`）调用 `sub_1000054B4()` 检查 `IODeviceTree:/defaults` 是否存在 `"no-effaceable-storage"` 属性（`sub_10001D1FC` 仅检查属性存在）。存在时跳过 `AppleEffaceableStorage`，直接将二进制 plist（`KeyBagKeys`、`OpaqueStuff`、`KeyBagVersion`）原子写入 `/private/var/keybags/systembag.kb`（`renamex_np` + `fsync`）。该属性可由内核 `GenericARMPE::start()` 挂到 `gIODTPlane` 的 `/defaults` 节点，无需重刷 loader。
4. **开机自动加载**：`keybagd --init`（`0x100012bb0` → `load_devicebag` `0x1000130b8`）启动时检查 `aks_get_system(0)`，若未加载则读取 `/private/var/keybags/systembag.kb`，依次调用 `aks_load_bag` → `aks_set_system` → `aks_unload_bag` 完成恢复。
5. **单阶段与双阶段改密**：`KBisxARTBasedKeyBag`（`0x10001c084`）检查 `lock_state & 0x400000`（bit 22）；置位时走单阶段改密，未置位时走 `aks_change_secret_opts`（`0x0f`）→ `aks_save_bag`（`0x03`）→ `KBSaveKeyBag` → `aks_change_secret_epilogue_with_opts`（`0x69`）双阶段事务提交。

`AppleKeyStore`（`AppleKeyStore.flat.i64`）与密码设置、验证及持久化直接相关的 selector 清单：

| Selector | 函数 | 关键参数与语义 |
|---|---|---|
| `0x02` | `aks_create_bag` | 创建新 keybag，输出 scalar `handle` |
| `0x03` | `aks_save_bag` | 输入 scalar `handle`，输出序列化 keybag blob（≤`0x8000` B） |
| `0x04` | `aks_unload_bag` | 释放非 system keybag handle |
| `0x05` | `aks_set_system_with_passcode` | `[handle, uid, secretPtr, secretLen, isACM]`，装载为 system bag |
| `0x06` | `aks_load_bag` | 输入 keybag blob struct，校验并返回 scalar `handle` |
| `0x07` | `aks_get_lock_state` | 返回锁屏位掩码（软件模型沿用 `0x01` locked、`0x02` noPin、`0x04` beenUnlocked。`MKBDeviceUnlockedSinceBoot` 在 `0x1cb44e564` 读取 bit 2） |
| `0x08` / `0x20` | `aks_lock_device` | `(handle, now)` 锁屏并投递 `registerNotificationPort` 状态通知 |
| `0x09` | `aks_unlock_device` / `_with_acm` | `[handle, ptr, len, isACM]` 校验密码（或 ACM 外部句柄），错密递增失败计数并触发退避 |
| `0x0e` | `aks_get_system` | 查询当前 system bag handle |
| `0x0f` | `aks_change_secret_opts` | 12 scalars 输入（旧密/新密指针与长度、ACM 标志等），返回临时 `tempHandle` |
| `0x11` / `0x23` | `aks_get_device_state` / `_extended` | 返回 DER SET（`sb, sr, ss, sas, sfa, sgs, sls, sgpe, srcd`）含 `sfa` 失败次数、`sb` 退避秒数、`sls` 锁状态 |
| `0x1e` / `0x1f` | `aks_set_configuration` / `aks_get_configuration` | 读写 DER SET（`bd` 退避延时、`gp` 宽限期、`mua` 最大尝试次数等） |
| `0x2a` | `aks_verify_password_with_opts` | `[handle, isMemento, packedBufPtr, packedBufLen, isACM]`，`packedBuf` 为 `u32 count=2` + 两段 4B 对齐 `{u32 len, bytes}` |
| `0x69` | `aks_change_secret_epilogue_with_opts` | `[handle, newPtr, newLen, isACM]` 确认双阶段改密生效并切换运行态密钥 |

## 10. 分阶段实现方案

1. **阶段一（内核 `MiniAppleCredentialManager`）**：新建独立内核驱动 `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleCredentialManager.cpp`（与 `MiniAppleKeyStore` 经内核内部接口共享锁屏密码状态），实现 §8 全部已解码的 `DRCS` v2 命令与 ratchet 状态结构，补齐宿主单测并接入 XNU 26 构建；真机验证进入「设置 → 密码」零 `-5` 报错、点击「打开密码」正常弹出原版设置密码界面。
2. **阶段二（`MiniAppleKeyStore` 软 keybag + 启用 `keybagd`）**：在 `GenericARMPE::start()` 为 `IODeviceTree:/defaults` 挂上 `"no-effaceable-storage"`；扩展 `MiniAppleKeyStore` 实现 §9 的软件 keybag（带盐 PBKDF2/SHA-256 密码校验、序列化 blob、锁/解锁状态机、失败计数与退避、状态变更通知、ACM 句柄凭证联动），并从 `userland/mkjobs.py` `DENY` 中移出 `keybagd`。
3. **端到端验收**：覆盖无密码点击「打开密码」设密、锁屏输入正确密码解锁、输错密码计数与退避、修改与关闭密码、重启后 `/private/var/keybags/systembag.kb` 恢复锁屏密码与 keychain 数据保持。

## 11. 正确密码验证后返回设置首页

### 11.1 真机范围

- `s33-acm-p1` 已打开原版输入新密码界面。`s33-aks-p2c` 中 `profiled` 用 `ACMContextSetData(type=7)` 保存新密码。首版只从凭证表查询，写出的软件 keybag 仍为无密码状态。
- `s33-aks-p2d` 增加同一上下文的数据查询后，原版设置页显示关闭密码和更改密码。`reuse-s33-aks-p2g` 重启后显示首次解锁界面，输错后仍停留在密码盘，正确密码可进入桌面。设置内输错一次显示相应提示。
- `aks5-run` 修改锁状态位后仍回到首页。用户在 `aks7-run` 验证两次都无法进入详情。`aks9-run` 和 `aks10-run` 扩大凭证写入范围后也未解决。

### 11.2 同一次验证的时间线

`aks11-quiet`（23G90，2026-12-20）中按 `Preferences[346]`、`coreauthd[128]` 和请求 `rid:3` 对齐设备时间。原始材料为本地 S33 批次的 `q11.log` 和 `diag11/`。统一日志缺少文本时，用共享缓存基址加 `senderProgramCounter` 对照调用点及日志格式串。

| 时间 | 结果 |
|---|---|
| 04:17:04.421 后 | 两次 AKS `0x2a` 均返回 0，第二项长度均为 0。 |
| 04:17:04.497 | `coreauthd` 为设置建立 `ContextProxy[346:1:4:5]`。`LACACMPoolsInfo::_update` 在 `0x1b234f908` 查询 `0x45`，失败后仍创建代理。 |
| 04:17:04.499 | `credentialEncodingSeed rid:3` 返回 `com.apple.LocalAuthentication Code=-1008 "Not found."`。客户端 `0x1a92e47e4` 记录设置凭证时编码失败。 |
| 04:17:04.500 | `LocalAuthenticationEmbeddedUI` 在 `0x23f656228` 记录完成结果，`0x23f663910` 收起界面。 |
| 04:17:04.564 至 04:17:05.062 | PABS 在 `0x2688d0eb4` 记录验证失败，随后更新 `mustPopToSettingsMainView`。`0x2688d46e8` 记录返回首页，设置将选中项清为 `nil`。 |

`ModuleACM` 在 `0xe294` 将 13 传给 `dataWithType:error:`，失败回调在 `0xe2e8`。`LACACMHelper` 在 `0x1b23b2aa0` 把 ACM 的 `-7` 映射到 `-1008`。对应的内核记录为新上下文首次读取 `cmd=41 type=13` 返回 `-7`，随后删除上下文。原实现只读取客户端已写入的数据槽。

### 11.3 编码种子候选与回归范围

`12377-s33-aks12` 在创建 ACM 上下文时用内核随机源生成独立的 32 字节种子。长度为候选值，原版编码器使用非空的变长输入。种子随上下文销毁，存活期间允许查询长度和重复读取。客户端写入和跨上下文复制均返回拒绝。单独验证密码时保留原有锁定状态。

宿主测试 `test-mini-acm.py` 和 `test-mini-aks.py` 成功，覆盖种子隔离、只读、销毁、容量不足时保留已有上下文、重启后仅验证密码仍保持锁定，以及校验缓冲区第二项截断。`reuse-aks12-quiet` 与 `aks11-quiet` 的实际启动参数、启动卷和辅助盘一致。

`aks11-run` 的 `x11.log` 记录蓝牙 ROM 查询两次超时，`aks11-quiet` 的 `q11.log` 记录 `managerState:5`。两轮中设置的两次 `0x2a` 都成功，随后编码种子读取都返回 `-7`。两轮的蓝牙状态不同，编码种子读取结果一致。

`reuse-aks12-quiet` 中，10:07:49.938 验证成功并保存上下文，10:07:50.096 载入密码页。用户确认进入详情。

## 12. 改密与再次锁屏

### 12.1 改密结果

`reuse-aks12-quiet` 中，用户报告两次输入新密码后确认按钮持续加载，随后确认新密码已生效。设备时间 10:08:11.850 认证服务开始收起界面，10:08:11.900 设置依次记录钥匙串状态更新成功、改密请求完成。10:08:14.936 后仍有密码输入框事件。最后一轮用户反馈正常，未单独确定此前界面持续加载的原因。

10:09 和 10:12 两次采样中，设置主线程位于 UIKit 事件循环。后台线程 4437 连续停在 PassKitCore 的同步 XPC 调用，`passd` 中另有线程等待 CoreData。现有材料无法确认这些等待与确认按钮有关。原始材料为本地 S33 批次的 `diag12/threads.log`、`diag12/threads-late.log` 与 `aks12.logarchive`。

### 12.2 电源键锁屏

用户报告电源键锁屏后点亮屏幕仍可免密进入。开机自动解锁已在首次手动解锁前停止。10:13:17.517、10:14:42.465 和 10:14:46.835，SpringBoard 均请求撤销认证，随后反复检查锁定状态。原始材料为 `diag12/power.log` 和同一归档。

23G90 中，`SBFMobileKeyBag` 在 `0x1c16fa4f4` 调用 `AKSEventsRegister`，注册 `AppleKeyStore` 的 `IOGeneralInterest`。事件回调 `0x1e4ae4418` 把 `0xe3ffd00d` 和 `0xe3ffd00f` 分别转为事件 1 和 0，按句柄重读扩展状态。SpringBoard 在 `0x1c16ec0e4` 和 `0x1c16ec0fc` 分别处理状态变化与首次解锁。

`aks12` 缺少上述事件。原有 Mach 端口注册把 `refCon` 错读为 `type`，实际 `type=0`。原版 `keybagd` 在 `0x100001f78` 按消息号分发，42 用于提取备份密钥，43 用于保存。该接口仍沿用基线的空操作。

`12377-s33-aks13` 在系统 keybag 状态变化后发送 IOKit 事件，首次解锁另发首次解锁事件。宿主测试覆盖普通锁屏、重复锁屏、空密码拒绝及正确密码解锁。

`reuse-aks13-quiet` 启动时加载已保存的系统 keybag 并停在锁屏，启动参数和两卷与上一轮一致。用户确认本轮各项功能正常。`aks13-state.log` 中两次 `selector=0x8` 均返回 `rc=0x0 state=1`，首次 `changed=1`，重复锁定 `changed=0`。此轮未单独计时验证非零密码宽限期。

### 12.3 关闭密码时连续输入两次

2026-12-29，K90（23G90）从无密码状态设置临时密码，在同一个「触控 ID 与密码」详情页直接关闭。两次输入都发生在确认关闭之后。期间没有重新进入设置，`Preferences`、`coreauthd` 和 `LocalAuthenticationUIService` 的进程号未变。

| 设备时间 | 操作与结果 |
|---|---|
| 00:42:31 | 设密后页面显示「关闭密码」，`has_pin=1` |
| 00:43:50 | 点击关闭并确认后，全屏显示「输入 iPhone 密码」，用途为「关闭密码」 |
| 00:44:54～00:45:22 | 第一次验证结束，`has_pin=1`。底部弹出「输入当前密码」 |
| 00:45:57～00:45:58 | 第二次输入后页面恢复为「打开密码」，`has_pin=0` |

23G90 的设置在 `0x2688b5c88` 启动密码移除流程。`LAPSPasscodeChangeControllerProvider`（`0x23f662c78`）分别创建操作授权器和处理旧密码的界面。两步用途如下。

1. **操作授权。** `_authorizePasscodeRemovalWithCompletion:`（`0x23f64d51c`）调用 `LARatchet`。`LACDTORatchetManager` 在 `0x1b237d0a0` 评估策略 1026，`LACACMHelper` 在 `0x1b235f430` 将其映射为 `BiometricRatchetAuthentication`。对内核 `a9c6dc3b` 的宿主测试表明，新上下文中已设密且没有凭据时，[MiniACM](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleCredentialManagerBio.h#L197) 对该策略返回未满足的密码要求，允许或禁止生物识别时结果相同。首次实测未取得该屏的实时策略编号。第 12.5 节记录了后续对照。
2. **移除旧密码。** 移除控制器在 `0x23f662e14` 按 `hasPasscode` 决定是否索取旧密码，随后跳过新密码输入。设置只传入标题和提示语。`_shouldInjectOldPasscode`（`0x23f669dbc`）没有收到可用的旧密码，控制器进入 `fetchOldPasscode:completion:`。验证后由 `MCProfileConnection changePasscodeFrom:to:skipRecovery:outError:` 完成更改。第一次授权成功本身没有移除密码。

此处 `MCPasscodeManager isPasscodeSet`（`0x1a93d3f60`）调用 `MKBGetDeviceLockState(NULL)` 查询默认设备。[未设密码时 VPN 误弹密码框](2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#64-未设置密码时仍出现密码输入框)涉及移动用户句柄查询失败。现有结果不支持用该查询失败解释关闭密码时的两步输入。原装 iPhone 在相同安全设置下是否出现第一屏，仍需对照。

本地记录在 `docs/analysis/local/2026-12-29-s39/`。界面标题见 `ui08.json`、`ui10.json`、`ui14.json` 和 `ui16.json`，状态见 `after-set.json`、`after-first-settled.json` 和 `after-second.json`。宿主对照见 `policies.py` 和 `policies.log`。

### 12.4 操作授权和设备密码的要求类型

23G90 的 `ModuleACM` 在 `0x3bf4` 将类型 1 交给密码验证机制。在 `0x3c54` 至 `0x3c78`，只有策略 1026 下的类型 26 和 27 会创建 `MechanismRatchet`。`Util_AllocRequirement` 的跳转表（`0x5bf0`）将类型 26 分派到 `0x1d93c`，结构包含 16 字节头和 28 字节 `ACMRequirementDataRatchet`。类型 27 另指已确认的生物识别匹配。

共享缓存中的 `MechanismRatchet` 在 `0x23f61e2d8` 查询当前安全延迟状态。类型 26 对应 `_shouldAddRatchetCredential`（`0x23f61ea64`），类型 27 对应 `setHandlingBiometryMatchConfirmedRequirement:`（`0x23f61e774`）。`MechanismRatchetFlow shouldFinishSuccessfullyWithoutUI`（`0x23f627364`）分别检查开始延迟、倒计时和宽限期，三项都无需显示时才允许静默完成。这个判断由系统执行，移除密码仍依赖旧密码验证。静态记录见本地 `docs/analysis/local/2026-12-29-s39/` 下的 `module.asm`、`mechmap` 和 `calls.py`。

### 12.5 关闭密码的策略对照

2026-12-29，使用同一套 23G90 启动卷、根盘和启动参数。第一轮内核 `ad903daaa81e894a` 已包含[移动用户状态查询修复](2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#69-移动用户读取设备状态)，仍能复现两次输入。临时日志只记录策略类别、预检标志、要求类型和返回状态。系统读取失窃设备保护配置 `0x2b` 返回 `-7`（未设置）。

| 操作 | 真机观察 |
|---|---|
| 未设密码时打开密码 | 策略 1026 预检已满足，进入设置新密码的界面 |
| 设置密码后直接关闭 | 同一策略返回未满足的类型 1，出现全屏「输入 iPhone 密码」 |
| 全屏验证通过 | 策略 1026 复查已满足，密码仍有效，随后弹出「输入当前密码」 |
| 在底部输入旧密码 | 未新增策略 1026 检查，页面变回「打开密码」，系统确认已无密码 |

第二轮内核 `3d46f5da32afb465` 只改为发出未满足的类型 26，未处理系统的完成回调。策略 1026 连续三次预检均未满足，设置返回详情页，密码仍有效。23G90 的 `MechanismRatchet` 在 `0x23f61e49c` 至 `0x23f61e4a4` 调用 `addCredential:scope:error:`，类型为 22，作用域为当前上下文。复查必须读取这个结果。

本地记录见 `docs/analysis/local/2026-12-29-s39/` 下的 `observe29/22-click-set.json`、`observe29/28-confirm-close.json`、`observe29/30-after-full.json`、`observe29/32-lower-done.json`、`ratchet29/11-preflight.json` 和 `rat-b-failure.json`。

## 13. S34 闲置时反复要求输入设备密码

用户反馈设置停留在前台时多次弹出系统密码框。按设备时间核对，10:17 至 10:23 的归档没有连续认证请求。连续六次请求集中在 `reuse-aks13-quiet` 的 10:27:53 至 10:28:51，调用方是 Safari 密码泄露检测服务 `passwordbreachd[375]`。原始材料保存在本地 S33 批次的 `diag13/` 和 `aks13.logarchive`。

- 10:27:53.243，后台服务调用 `SecItemAdd_ios`。`securityd` 返回 `-25330`，要求认证。随后 `coreauthd` 为进程 375 发起 `evaluateACL`，操作为 `oe`。
- 请求编号依次为 81、88、95、102、109、116。每次均收到认证界面成功回调，随后 `securityd` 在 `class 10, bag: 0` 加密时记录 `aks_ref_key` 返回 `0xe00002c7`，钥匙串写入返回 `-25291`。前四次还有 SafariCore 的 `Failed to create canary keychain item` 记录。
- 23G90 的 `aks_ref_key_create_and_encrypt` 经 `0x1e4aef1e4` 进入公共调用，在 `0x1e4ae4f70` 选择 `0x2b`。`aks13` 的 `MiniAppleKeyStore` 缺少该操作，返回 `kIOReturnUnsupported`。普通项目触发认证的原因见 §13.1。

复查用 `tools/k90auto/passcode-log.py`，按设备时间对照调用方 PID、请求编号、认证成功回调与引用密钥错误。S34 单独跟踪，验收条件见[系统待办](../backlog/system.md)。

### 13.1 无交互写入对照

23G90 的 SafariCore 在 `0x1bab30fb4` 以 `flags=0` 创建访问控制对象，保护类型为 `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`（`cku`）。`securityd` 记录的访问控制对象长 35 字节，默认条件为 `dacl=true`。`LACACMHelper` 从 `0x1b23b4580` 进入验证流程，`0x1b24a18a0` 选择 ACM 命令 32。原有实现跳过条件和操作内容，直接检查密码凭据。

`keychain_test acl` 仅在测试组内写入同类型项目，禁止认证界面，成功后检查回读并删除。10:48:40 在 `aks13` 首次解锁后重新锁屏的状态下，写入返回 `-25308`（交互受限），尚未进入回读。原始记录见本地 S34 批次 `baseline/test.txt` 和 `baseline/after.log`。

`reuse-s34-trace1-quiet` 只记录 ACM 请求类型和判断结果。首次解锁后的独立测试收到命令 32、操作 `oe`、布尔条件 `01 01 01`，尾部 9 字节，返回 `rc=0 ok=0`。原版框架传给 ACM 的是已选出的布尔条件，驱动因缺少密码凭据返回未满足。原始记录见 `trace1/after.log`。

同轮 10:58:24 至 10:59:04，`passwordbreachd[406]` 连续发起请求 5、12、19、26、33、40。前三次均在界面验证成功后出现 `aks_ref_key` 和 `-25291`，随后报告 canary 创建失败。日志见 `trace1/incident/incident.logarchive`。

### 13.2 引用密钥协议

参考 [UniXNU AppleKeyStoreState](https://github.com/UniXNU/AppleKeyStoreState/tree/22556aeea65a4f20655526dffe139d5b40dfb667) 的 selector 43 与外部访问控制字典。适用范围限系统钥匙串服务、系统 bag 和 class 10 对称引用密钥。带用户在场要求的条件仍需单独实现，当前拒绝处理。

- `ref1/after.log`：11:02:07，无交互测试已从 ACM 进入引用密钥创建。请求为 83 字节，`ed` 是 22 字节的 DER SET。仅按 OCTET STRING 解析会触发策略错误 `0xe007c008`，同一调用尝试 20 次，最后返回 `-25293`。
- `ref2/first-after.log`：按原始 SET 解析后，11:06:22 在首次解锁前拒绝创建，返回 `0xe00002e2`，测试程序收到 `-25308`。
- `ref2/unlocked-after.log`：11:06:59 首次解锁后，创建、加密、解密三个请求各成功一次。测试程序写入、回读和删除都返回 0，回读内容一致。
- `ref2/presence-after.log`：11:07:03，`keychain_test acl-presence` 在创建时因不支持用户在场条件返回 `-25293`，同一请求重试了 19 次。未写入测试项，无法验证后续读取。

软件实现复用内核 AES-CTR 和 HMAC-SHA256。每个项目分配随机标识，引用密钥绑定系统 bag、保护类、密钥类型和外部访问条件。解密前先验证引用密钥和密文。系统首次解锁后允许访问 `cku` 项，重新锁屏不改变这一条件。

随机根密钥保存在 Data 卷 `/private/var/.mini-aks-ref-v1`，限 root 读写。备份和恢复时须与钥匙串数据库一起保留，缺失或替换会使已有引用密钥项目无法解密。这条路径没有硬件绑定，完整复制 Data 卷会同时复制根密钥。

宿主测试 `test-mini-acm`、`test-mini-aks`、`test_mc_ce_crypto` 成功。覆盖布尔条件与操作匹配、密文和引用密钥校验、不同根密钥与不同项目隔离。清理诊断日志后的构建对未实现的条件返回 `kIOReturnUnsupported`，避免要求客户端再次认证。此返回码对原版客户端重试次数的影响待真机验证。

### 13.3 原场景复测

12 月 20 日，`reuse-s34-ref2-quiet` 上的 `passwordbreachd[368]` 自行触发后台任务。以下记录来自 `docs/analysis/local/s34-keychain/ref2/idle/idle.logarchive`，均属 `activityIdentifier=25410`。两次写入记录来自 `securityd[66]` 的同一线程 2884。

| 设备时间 | 结果 |
|---|---|
| 11:08:20.847184 | `passwordbreachd` 请求钥匙串服务 |
| 11:08:20.849649 | 首次写入返回 `-25330`，要求检查访问条件 |
| 11:08:20.856891 | `coreauthd` 为进程 368 检查 `oe`，编号 28 |
| 11:08:20.860382 | `securityd` 记录 `inserted <private>` |

至 11:12:30，归档没有第二次 `evaluateACL`、认证界面进程日志、引用密钥错误或 canary 创建失败。日志隐藏了项目名，本轮确认了后台请求写入成功，未核对完整泄露检测结果。11:13:16 在重新锁屏后执行 `keychain_test acl`，写入、回读、删除均成功，内容一致。记录见 `ref2/idle/relocked-after.log`。
