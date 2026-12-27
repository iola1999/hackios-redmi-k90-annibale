# S22 阶段 1：`23G90` `apsd` 激活门与 BAA 卡点反汇编分析（2026-12-28）

适用于 REDMI K90、iOS 26.6.2（`23G90`，`V57AP`）。本轮基于 `23G90` 原版 `apsd`（`hackios-xnu-userland/ios26/rootfs/System/Library/PrivateFrameworks/ApplePushService.framework/apsd`，`arm64e`，`2,109,584` 字节）、`System/Library/FeatureFlags/Domain/APS.plist` 及 `23G90` dyld 共享缓存中的 `DeviceIdentity.framework` 与 `ApplePushService.framework` 完成只读反汇编，定位 [APNs 推送本机化设计](../plan/2026-12-25-apns-design.md) 中阶段 1 的两项决定性卡点。本轮未修改任何代码，未实现进程内替换，未操作设备。

## 1. 结论

反汇编核对给出三项明确结论，均指向 `23G90` 物理设备上的 `APSKeychainClientIdentityProvider` 路径：

- **无需强制 BAA 排除**：`23G90` 物理非内部构建上，`APS.plist` 仅启用 `BAASupport`，未配置 `BAAPhysicalDevicesInternal` 与 `BAAPhysicalDevices`，且 K90 的 `kern.hv_vmm_present == 0`。`apsd` 身份提供者工厂原生选择 `APSKeychainClientIdentityProvider`，不会实例化或调用 `APSBAAClientIdentityProvider` 与 `DeviceIdentityIssueClientCertificateWithCompletion`。
- **初始建连无需强制 `mobileactivationd` 激活态**：全二进制（`292,765` 条指令）仅有两处 `MobileActivation.framework` 调用。`_MAEGetActivationStateWithError` 仅位于未选中的 `APSBAAClientIdentityProvider`；`_MAECopyLegacyDeviceIdentityWithError` 在 `isReadyToFetchIdentity` 与 `clientIdentity` 中均作为 `_copyClientIdentityFromKeychain:` 返回 `NULL` 后的回退路径，只要 `_copyClientIdentityFromKeychain:` 返回有效 `SecIdentityRef`，两处方法直接返回就绪与身份，不调用 `MobileActivation` 也不读取 `ShouldHactivate`。
- **存在一处次级事件门**：`-[APSKeychainClientIdentityProvider hasUnderlyingIdentityChanged]`（`0x100091028`）会无条件调用 `_MAECopyLegacyDeviceIdentityWithError` 并与 Keychain／缓存身份比对。常规启动与建连不触发该方法；仅在收到 `kLockdownNotificationIdentityChanged` 或推送令牌丢失（`_handleLostPushTokens`）时触发，且若在未激活设备上触发会返回 `YES`，继而调用 `forceIdentityRefresh:` 执行 `SecItemDelete`。

## 2. 身份提供者选择与 BAA 路径（`0x1000d7bb4..0x1000d7c84`）

`apsd` 启动后在 `0x1000d7bb4..0x1000d7c84` 选择当前用户的 `APSClientIdentityProvider`，指令顺序如下：

1. 分别分配 `APSKeychainClientIdentityProvider`（类地址 `0x1001cec90`，寄存器 `x26`）与 `APSBAAClientIdentityProvider`（类地址 `0x1001ceb00`，寄存器 `x24`）。
2. 调用 `[[APSDaemon identityUtilities] useMultiIdentityProvider]`（`0x10000d8f0`）：首先检查 `_os_feature_enabled_impl("APS", "BAAPhysicalDevicesInternal")`（`0x10000d928`）。检索 `23G90` 根文件系统全部 `System/Library/FeatureFlags/**/*.plist`，仅有 `Domain/APS.plist` 含 BAA 键，且其中仅启用 `BAASupport`（`FeatureComplete`），`BAAPhysicalDevicesInternal` 与 `BAAPhysicalDevices` 均不存在。因此 `useMultiIdentityProvider` 在客户版物理设备上直接返回 `NO`（`0`），不构造 `APSMultiClientIdentityProvider`。
3. 跳转到 `0x1000d7c50`，调用 `[[APSDaemon identityUtilities] albertIdentitySupported]`（`0x10000db08`）。该方法先调用 `0x10000db44`（经 `dispatch_once` 执行 `0x100098798`，查询 `sysctlbyname("kern.hv_vmm_present", ...)`）。物理机上 `kern.hv_vmm_present == 0`，`0x10000db44` 返回 `0`，`albertIdentitySupported` 在 `0x10000db34` 直接返回 `YES`（`1`）。
4. `0x1000d7c7c` 执行 `csel x8, x26, x24, ne`，选中 `APSKeychainClientIdentityProvider`（`x26`）。

对照核查 `-[APSIdentityUtilities baaPushIdentityEnabled]`（`0x1000a4338`）与 `DeviceIdentity.framework`：

| 检查项 | 地址 | `23G90` 逻辑 | K90（物理非内部机）求值 |
|---|---|---|---|
| `DeviceIdentityIsSupported()` | `0x22baf52e0`（DSC） | 调用 `0x22baf531c` 查 `kern.hv_vmm_present`；为 `0` 时直接返回 `1` | `1`（不探测 SEP） |
| `_os_feature_enabled_impl("APS", "BAASupport")` | `0x1000a435c` | 读取 `Domain/APS.plist` | `1`（`FeatureComplete`） |
| 虚拟机判定 `0x10000db44` | `0x100098798` | `sysctlbyname("kern.hv_vmm_present")` 非零为 `1` | `0`（物理机） |
| `_os_feature_enabled_impl("APS", "BAAPhysicalDevicesInternal")` | `0x1000a4384` | 读取 `Domain/APS.plist` | `0`（未配置） |
| `baaPushIdentityEnabled` 返回值 | `0x1000a43bc` | 非虚拟机且 `BAAPhysicalDevicesInternal` 为 `0` 时直接返回 `0` | `0`（BAA 关闭） |

## 3. `MobileActivation` 全部调用点与激活门分析

扫描 `apsd` 全部 `__TEXT,__text` 指令，所有 `MobileActivation.framework` 导入符号（`_MAEGetActivationStateWithError`、`_MAECopyLegacyDeviceIdentityWithError`、`_kMAActivationStateUnactivated`、`_kNotificationActivationStateChanged`）仅出现在两处：

| 调用点 | 所在方法 | 触发条件 | 已有软件身份时的行为 |
|---|---|---|---|
| `0x100089c20`（`_MAEGetActivationStateWithError`） | `-[APSBAAClientIdentityProvider isReadyToFetchIdentity]`（`0x100089c04`） | 仅在使用 BAA 提供者时调用，比对 `_kMAActivationStateUnactivated` | 物理 `23G90` 未选中 BAA 提供者，路径不可达 |
| `0x100090f50`（`_MAECopyLegacyDeviceIdentityWithError`） | 辅助函数 `0x100090f2c`（`_APSCopyActivationIdentity`） | 见下表三处调用者 | 仅第 3 处无条件调用 |

辅助函数 `0x100090f2c` 在 `APSKeychainClientIdentityProvider` 中共有三处调用者：

1. **`-[APSKeychainClientIdentityProvider isReadyToFetchIdentity]`（`0x100090ed8`）**：先读 `self->_cachedClientIdentity`（`[x0, #0x10]`），非空即返回 `YES`（`0x100090ee0`）；否则调用 `[self _copyClientIdentityFromKeychain:&tmp]`（`0x100090f00`），若 `tmp != NULL` 则 `CFRelease(tmp)` 并直接返回 `YES`（`0x100090f08..0x100090f18`），不调用 `0x100090f2c`。仅在 Keychain 未命中时才调用 `0x100090f2c`。
2. **`-[APSKeychainClientIdentityProvider clientIdentity]`（`0x10003b0c0`）**：先检查 `self->_cachedClientIdentity`，非空直接返回；否则调用 `[self _copyClientIdentityFromKeychain:&self->_cachedClientIdentity]`（`0x10003b150`），若非空则记录日志并直接返回（`0x10003b178`），跳过 `0x100090f2c` 与 `MGGetBoolAnswer(@"ShouldHactivate")`（`0x10003b210`）。仅当 Keychain 返回 `NULL` 时才回退到 `0x100090f2c`，失败后输出日志 `Unable to copy activation identity: _APSCopyActivationIdentity() failed. Device is probably unactivated...`（`0x10011d8dc`）。
3. **`-[APSKeychainClientIdentityProvider hasUnderlyingIdentityChanged]`（`0x100091028`）**：无条件调用 `0x100090f2c` 取得 `mobileActivationIdentity`（`x19`），同时调用 `_copyClientIdentityFromKeychain:` 取得 `apsKeychainIdentity`。当 `x19 == NULL`（未激活设备）而 `apsKeychainIdentity != NULL` 或 `self->_cachedClientIdentity != NULL` 时，跳转到 `0x100091110` 输出 `device lost mobile activation identity from lockdown keychain`（`0x10011d9e8`）并返回 `YES`（`1`）。

## 4. 次级门 `hasUnderlyingIdentityChanged` 的触发范围与影响

全二进制调用关系表明，`hasUnderlyingIdentityChanged` 不在正常启动、就绪检查（`-[APSUserCourier _isIdentityAvailable]`，`0x10002af8c`）或建连检查（`-[APSUserCourier shouldConnectToCourier:]`，`0x10006318c`）路径上。它仅有两处调用者：

- `-[APSKeychainClientIdentityProvider _processPotentialIdentityChanged]`（`0x100090b24`）：由 `kLockdownNotificationIdentityChanged` Darwin 通知回调（`0x10000d62c`、`0x100090984`）触发。返回 `YES` 时调用 `identityAvailabilityDidChangeBlock(self.isReadyToFetchIdentity)`。
- `-[APSUserCourier _processPotentialIdentityChanged]`（`0x10005f184`）：仅由 `-[APSUserCourier _handleLostPushTokens]`（`0x10005e600`，在服务器或本地清空 `publicToken` 时经 `0x1000563a0` 调用）及弱引用回调 `0x1000559b4` 触发。由于 `-[APSKeychainClientIdentityProvider identityStatus]`（`0x100090fb0`）恒返回 `1`，一旦 `hasUnderlyingIdentityChanged` 返回 `YES`，便调用 `[_processInvalidIdentityAndConnectImmediately:YES]`（`0x10005f1f8`），经 `0x10005e190` 触发 `-[APSKeychainClientIdentityProvider forceIdentityRefresh:]`（`0x100090cf8`）。

`forceIdentityRefresh:` 会按 `(kSecClassIdentity, kSecAttrAccessGroup="com.apple.apsd", kSecAttrLabel="APSClientIdentity")` 执行 `SecItemDelete`（`0x100090de4`）并清空 `_cachedClientIdentity`。这说明两项约束：

- 若仅将身份导入 `securityd` Keychain 而无进程内重载，一旦发生令牌丢失或 `kLockdownNotificationIdentityChanged`，`forceIdentityRefresh:` 会直接删除导入的 Keychain 身份项。
- 若按设计稿第 9 节限定范围仅重载 `_copyClientIdentityFromKeychain:`（从受保护文件加载内存 `SecIdentityRef`），`SecItemDelete` 不会删除磁盘上的身份文件，但触发 `_handleLostPushTokens` 时仍会经历一次无效身份重建循环；阶段 1 真机测卡点须明确记录日志中是否出现 `device lost mobile activation identity from lockdown keychain`。

## 5. `23G90` 身份读取、证书提取与 Courier 签名契约

核对 `APSKeychainClientIdentityProvider` 的读取、打包与签名全链路，确认设计稿第 5 节与第 9 节的目标方法签名在 `23G90` 上完全成立：

- **目标读取方法**：`-[APSKeychainClientIdentityProvider _copyClientIdentityFromKeychain:]`（`0x1000909b8`，类型编码 `v24@0:8^^{__SecIdentity}16`，即 `void (*)(id, SEL, SecIdentityRef *)`）。
- **Keychain 查询字段**：原实现构造字典 `{ kSecAttrAccessGroup: APSBundleIdentifier ("com.apple.apsd"), kSecAttrLabel: @"APSClientIdentity", kSecClass: kSecClassIdentity, kSecReturnRef: kCFBooleanTrue }`，仅当 `[[APSMultiUserMode sharedInstance] isMultiUser]` 为真时附加 `kSecUseSystemKeychain: kCFBooleanTrue`（单用户 iPhone 为假），随后调用 `SecItemCopyMatching`（`0x100090ab8`）。
- **证书提取无本地属性校验**：`fetchClientIdentityWithReason:hasExistingToken:completionHandler:`（`0x10003adb8`）调用 `[self clientIdentity]` 后，依次调用 `SecIdentityCopyPrivateKey`（`0x10003ae28`）、`SecIdentityCopyCertificate`（`0x10003ae94`）和 `SecCertificateCopyData`（`0x10003af9c`）封装单元素 DER 证书数组传入回调。全过程不校验 Common Name、颁发者、BAA OID 或 FairPlay 硬件类型（仅检查调试开关 `debugOverrides.forceInvalidAlbertCert`，默认关闭）。
- **Presence 与签名类型**：`flagsForPresence`（`0x1000912d4`）返回 `0`，`signatureTypeForSigning`（`0x10003bbdc`）返回 `0`，对应 `kSecKeyAlgorithmRSASignatureMessagePKCS1v15SHA1`（`0x10003b9b8`）与 2 字节签名头 `{0x01, 0x01}`（`0x10003ba78`）。
- **Nonce 签名兼容软件 RSA-1024 私钥**：`generateNonceAndSignatureWithPublicKey:...`（`0x10003b6c4..0x10003bbdc`）组装 17 字节 Nonce（1 字节版本 + 8 字节大端毫秒时间戳 + 8 字节随机数）与待签数据拼接，调用 `SecKeyCreateSignature`（`0x10003b9e8`）签名并用 `SecKeyVerifySignature`（`0x10003ba0c`）自检。由 `SecPKCS12Import` 导入的软件 RSA-1024 `SecIdentityRef` 完整支持上述 Security 框架接口，不依赖 SEP。

## 6. 对 S22 阶段 1 与用户确认项的建议

- **可行性判断更新**：静态反汇编证明，`23G90` 上不存在必须伪造激活态或强制排除 BAA 的前置硬阻塞。设计稿第 9 节的最小例外范围（仅在 `apsd` 内重载 `-[APSKeychainClientIdentityProvider _copyClientIdentityFromKeychain:]`）在理论路径上足以让 `apsd` 进入 `courier.push.apple.com:5223` 的 TCP／TLS 与 Connect 帧握手。
- **仍需用户确认后方可编码与上机**：
  1. 确认写入 `AGENTS.md` 第 6 节的限定范围例外条文（设计稿第 9 节，仅限 `apsd` 的 `_copyClientIdentityFromKeychain:`）。
  2. 由用户在自有 Mac 上完成一次性离线证书签发并提供 PKCS#12 身份文件（不入库）。
  3. 阶段 1 真机测卡点重点观测四项：Courier TLS／Connect 握手服务端响应、`publicToken` 下发、`aps.db` Topic 注册，以及是否触发 `device lost mobile activation identity from lockdown keychain`。

## 7. 来源与关联文档

- [APNs 推送本机化设计](../plan/2026-12-25-apns-design.md)
- [NX789J APNs 方案与 K90 移植边界](2026-12-11-nx789j-apns.md)
- [系统待办 S22](../backlog/system.md#2-可选择的后续事项)
