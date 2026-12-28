# NX789J 零虚拟机 Apple 服务、APNs 与原厂运行环境对齐方案分析（2026-12-27）

本文核查 [GIT-LINCC/nx789j-hakios-ios26](https://github.com/GIT-LINCC/nx789j-hakios-ios26) 在 2026-12-23 至 12-26 推送的六笔核心提交（对应其 Release `v77` 与 `v78`），拆解其在红魔 10 Pro（SM8750，iOS 26.6.2 / `23G90`）上脱离外部虚拟机运行 Apple 服务的具体做法，覆盖机内 FairPlay 凭证生成、端侧 arm64 NAC 守护进程与设置页退登、独立 APNs 自动签发以及 App Store 原厂运行环境对齐，并对照 REDMI K90 现有源码、许可证边界与待办项给出分层借鉴建议。

核查方式为静态阅读上游源码、提交记录、许可证声明与测试脚本，并比对 K90 现有内核与用户态实现，未在 K90 真机执行对应代码，也未修改 K90 实现代码。

## 1. 核查基准与背景对照

本轮对照的仓库提交如下。

| 仓库 | 分支与提交 | 日期 | 说明 |
| --- | --- | --- | --- |
| [GIT-LINCC/nx789j-hakios-ios26](https://github.com/GIT-LINCC/nx789j-hakios-ios26) | `main` `ddd2fa2` | 2026-12-26 | 核查提交含 `27f726f`、`e7c1c1d`、`e778058`、`404d307`、`4c48531`、`c2b358b` |
| 顶层仓库 | `main` `cc99d7a` | 2026-12-27 | 文档、规范、待办与前期对照记录 |
| `hackios-xnu-kernel` | `k90-port` `2cf2dcf2` | 2026-12-27 | XNU 12377、`miniamfi.c`、`kern_minimac.c` 与可写 APFS |
| `hackios-xnu-userland` | `k90-port` `ce76982` | 2026-12-27 | `sapd`（S12 天气签名）、注入库与作业配置 |

本项目此前在 [NX789J APNs 分析](2026-12-11-nx789j-apns.md)、[自定义应用商店备选方案](2026-12-11-appstore-alternative.md) 与 [APNs 本机化设计](../plan/2026-12-25-apns-design.md) 中跟踪过该仓库的早期版本。当时 NX789J 仍有三处依赖外部 macOS 15 虚拟机或旧 Mac：提取 16 字节 FairPlay `credential.bin`、首次登录 iCloud 时由 `macos_nac_relay` 代签 NAC，以及关闭 SIP 后用 `mint_macos_apns_identity.sh` 一次性签发 `apns_identity.p12`。

12-24 至 12-26 的几笔更新将上述三处外部虚拟机依赖全部迁移至手机本机，同时在内核层增加了面向 App Store 应用的原厂运行环境隔离（Wave 57）。下文逐项拆解其实现机制，核实哪些环节真正脱机、哪些环节仍依赖苹果官方 CDN 资产与合成设备身份。

## 2. 四条核心链路的实现拆解

### 2.1 纯机内 FairPlay 凭证自生成与内核按页透明解密

NX789J 在提交 `404d307` 将 FairPlay 账号凭证提取改写为纯机内流程，不再使用 Intel macOS 虚拟机加 `Music.app` 硬件断点提取，配套的运行期解密则延续 Wave 43 的内核 `/dev/hakios_fp` 按页解密后端。

- **协议与算法来源**：`userland/redwood_fp_enroll.{h,cpp}` 与 `userland/redwood_fp_enroll_assets.h` 移植自开源项目 [hyperion-cs/appleseum](https://github.com/hyperion-cs/appleseum)（`Apache-2.0`，提交 `9122070`），以 C++20 和 MbedTLS 3.6.2 实现，内置 3,377 字节协议常量表，不链接苹果闭源库，也不使用 CPU 模拟器。
- **基础 Anisette 底座**：端侧守护进程 `redwood_anisetted`（绑定 `127.0.0.1:6969`）基于 `MIT` 许可的 `apple-auth/apple-auth` 实现纯软件 macOS 软 ADI（`MacBookPro13,3`，`Mac OS X;26.6;25F84`）注册与 OTP 生成，并持久化 6 字节设备标识 `store_guid`。
- **触发与自动授权**：用户在 App Store 登录或点击下载应用时，`inject_store26.m` 从 `appstored` 请求中捕获实时 `DSID`、`X-Token`、pod 与 storefront，检查本地缺少 `.rw_fpdec_armed` 标记后，异步请求 `POST http://127.0.0.1:6969/v1/fairplay/auto_enroll`。
- **密钥交换与解包**：`redwood_anisetted` 以 `(hw6, dsid)` 派生 212 字节 type-2 Store 机器授权 `kbsync` 与 52 字节随机会话载荷，携带 `X-Token`、GSA `X-Apple-I-MD*` 与 Store `X-Apple-AMD*` 向 `https://p<pod>-buy.itunes.apple.com/commerce/machine/authorize` 发起一次电脑授权请求（`needDiv="1"`，`reason="refetchApps"`）。
- **凭证落盘与槽位保护**：收到苹果返回的加密 `keybag` 后，`unwrap_keybag_to_keys()` 在内存中完成解密与 HMAC-SHA1 验签，还原 `0x0007000b SC Info.sidb` 容器，解析 `type=110` 条目得到 `(user_id, key_id, model_key[16])`，按 `model_key ^ 0x30` 写入 `0600` 权限的 `/private/var/hakios/fairplay/<user8>_<key8>.cred`。复用持久化 `store_guid` 可避免重复占槽；若服务端返回 5 台上限错误码（`failureType` `2015`、`3005`、`5002`），守护进程持久化记录该 DSID 并停止重试。
- **内核态按页透明解密**：内核驱动 `HakiosFairPlayCore.h` 与 `hakios_fairplay.c`（`MIT` 许可）向 XNU 原生 `apple_protect_pager` 注册 `text_crypter_create` 回调，另配 15 行 `vm-apple-protect-decrypt-err.patch` 使解密失败返回 `KERN_MEMORY_ERROR` 触发 `SIGBUS` 以防死循环。安装至 80% 阶段由 `redwood_fpdec` 将 SINF 派生的 `work16` 和每页 32 字节 SUPF 页表经 `/dev/hakios_fp` ioctl 登记进内核内存，磁盘上保留原始 `cryptid=1` 密文与苹果官方 CMS 证书链、CodeDirectory、TeamID 及 Entitlements，无需改盘重签。重启后由 `redwood_anisetted` 开机重扫重新注册进内核。

上游文档记录，在清空本地凭证后的真机冷测试中，纯机内生成的 16 字节 `.cred` 与此前通过 Intel macOS 15.8.3 虚拟机加 `Music.app` 提取的结果逐字节 SHA-256 一致；`hw.nx789j_fp_stats` 录得 109 个已注册切片、603,100 页与 5,756 页运行期解密零错误。

### 2.2 纯 arm64 端侧 NAC 守护进程与设置页干净退登

iOS 设置页登录 Apple 账户时，`setup.icloud.com/setup/signin/v2/login` 要求携带 Absinthe/NAC 签名头 `X-MMe-Nas-Qualify`，无 SEP 设备本地调用原厂 `AppleAccount` 会返回 `-42184`。提交 `404d307` 与 `4c48531` 将原先运行在 macOS 虚拟机上的 `macos_nac_relay` 替换为手机端常驻守护进程 `redwood_nacd`。

- **上游来源与编译方式**：`userland/redwood_nacd.mm` 移植自 [tiann/iauth](https://github.com/tiann/iauth)（`GPL-3.0-or-later`）的 `idroid_nacd.mm`，静态链接 [WindySha/iOSStore](https://github.com/WindySha/iOSStore)（`MIT`）的 HTTP Range、AEA、APFS、dyld 缓存导出与 Mach-O shim 子集，以及 `Unicorn 2.1.1`（`GPL-2.0-or-later`）。编译脚本 `scripts/userland/build_nacd_deps.sh` 对 Unicorn `translate-all.c` 打入严格 W^X 补丁（初始 `PROT_READ|PROT_WRITE`，执行前切 `PROT_READ|PROT_EXEC`），并将 `redwood_nacd` 编译为纯 `arm64` 非 PAC 可执行文件。
- **按需抽取 macOS 二进制**：仓库与启动镜像内不包含苹果二进制文件。`redwood_nacd` 首次运行时通过 `PinnedRestore` 访问固定的 `macOS 27.0.1 (26A434)` 官方恢复包，用 HTTP Range 按需拉取 AEA/APFS 与 dyld 共享缓存切片（约 55 MB 一次）导出 `AppleAccount.framework`，校验硬编码 SHA-256 后缓存至 `/private/var/hakios_sapd/nac/AppleAccount_26A434`。
- **模拟器运行与内存回收**：`Arm64NacEngine` 在 Unicorn 中加载 `AppleAccount` 导出符号（`_KxmB0CKvgWt`、`_nDYmeMqvWb`、`_t1BoNctgaUu66` 等），并硬编码 35 个 dyld 预链接函数跳板表（`aa_funcs[]`）与 3 个全局槽位，同时向其提供由本地种子确定性派生的合成 `Mac14,2` 身份（含 `IOPlatformUUID`、序列号、MLB、Wi-Fi MAC、ECID），经 `setup.icloud.com/setup/qualify/{cert,session}` 建立 9 分钟会话并输出签名。监听 `127.0.0.1:19836` 自动写入 `0644 root:wheel` 权限的 `nac_signer.conf`（供 `uid=501` 的系统进程读取），空闲 180 秒自动释放 Unicorn 32 MiB JIT 内存。
- **全链路身份对齐与设置页退登**：`inject_store26.m` 在 `akd`、`accountsd`、`appleaccountd`、`Preferences`、`ind`、`familycircled`、`cloudd` 与 `com.apple.sbd` 中对 `gsa`/`idmsa`/`*.icloud.com` 请求统一对齐软 ADI 身份，消除 token 签发与消费身份冲突导致的 `401` 续签循环，并将 Keychain `akpu` 类降级为 `cku`。设置页退登钩子同样移植自 `tiann/iauth`，在 `Preferences` 与 `accountsd` 中改写 `_completedRestoreFromiCloud:`、`AAUIDeviceLocatorService`、退登界面开关、`ACDAccountNotifier` 插件拒绝错误 `17`，并将 `IDSSignInController` 等待上限压至 5 秒，避免缺少 `backupd` 与 SEP 激活锁时退登报错或卡死。

### 2.3 零虚拟机独立 APNs 证书自动签发

2026 年 9 月起 `albert.apple.com` 对推送证书签发强制校验 `FairPlayCertChain` 与 `FairPlaySignature`。提交 `c2b358b` 在 `redwood_nacd` `v1.1.0` 中增加了 Stage C 自动签发路径，配纯 C++20 辅助头 `userland/rw_apns_crypto.h`，移除了最后一项外部 macOS 依赖。

1. **按需抽取 macOS `apsd`**：复用 NAC 同源的 `macOS 27.0.1 (26A434)` 官方恢复包，经 AEA/APFS HTTP Range 直接读取常规文件 `/System/Library/PrivateFrameworks/ApplePushService.framework/apsd`（文件约 4.68 MB，单次传输约 17.6 MB，无需解析 dyld 共享缓存），核对 SHA-256 后缓存为 `apsd_26A434`。
2. **调用静态内嵌激活签名器**：该版 macOS `apsd` 在加载偏移 `0x1287cc` 处静态链接了激活签名函数，无外部 `CoreFP`、IOKit 或 `MobileActivation` 依赖。`redwood_nacd` 在内存生成 RSA-1024 密钥，用 `rw_apns_crypto.h` 组装 PEM 格式 PKCS#10 CSR 与 `ActivationInfoXML` plist（`DeviceClass=MacOS`、`ProductType=Mac14,2`、`BuildVersion=26A434` 及派生序列号），算出 35 字节 SHA-1 DigestInfo 后启动一次性 Unicorn 实例调用 `0x1287cc`，拿到 128 字节 `FairPlaySignature` 与 2,809 字节 `FairPlayCertChain`。
3. **签发证书并打包 PKCS#12**：将外层 plist 表单 POST 至 `https://albert.apple.com/deviceservices/deviceActivation?device=MacOS`，提取返回的 `DeviceCertificate`（`Apple iPhone Device CA` 签发，1 年期）。再用 `rw_apns_crypto.h` 打包为 RFC 7292 `PBE-SHA1-3DES + SHA-1 MAC` 传统 PKCS#12，经 `SecPKCS12Import` 自检后原子写入主路径 `/private/var/hakios_sapd/apns_identity.p12` 与沙箱回退路径（`0600 mobile:mobile`），释放 Unicorn 内存并重启 `apsd`。距到期不足 30 天自动续签。
4. **设备侧 `apsd` 消费钩子**：证书落地后，设备原生 `apsd` 仍需 `inject_store26.m` PART 4F 的 6 个 ObjC 钩子配合。代码在 `APSIdentityUtilities` 关闭 BAA 与多身份探测（`baaPushIdentityEnabled=NO`、`useMultiIdentityProvider=NO`、`deviceIdentitySupported=NO`、`albertIdentitySupported=YES`），在 `APSKeychainClientIdentityProvider` 用导入的身份替换 `_copyClientIdentityFromKeychain:` 并令 `hasUnderlyingIdentityChanged` 返回 `NO`，配合 `akpu -> cku` Keychain 降级。
5. **激活状态钩子**：同一注入库也对 `MobileActivationDaemon` 挂接了方法替换，将未激活返回改写为 `ActivationState = @"Activated"`。

验证范围核实：上游提交日志与指南给出冷启 15 秒签发 1,804 B 证书、重启 `apsd` 后 5.4 秒完成生产 Courier TLS 握手并注册 43 个 Topic 的运行记录。对于 Bark 等第三方应用实际收到并弹出远程横幅通知，指南正文列出的是验收步骤，仓库内未附可关联的发送端与设备收包日志，该边界与 [前期 APNs 分析](2026-12-11-nx789j-apns.md#2-nx789j-的实现与依赖) 一致。

### 2.4 Wave 57 App Store 原厂运行环境对齐与银行应用兼容

提交 `e7c1c1d`（`v77`）在内核层面向 `CS_VALIDATION_CATEGORY_APP_STORE` 类别进程补齐原厂 iOS 沙盒与系统信息契约，全程不向第三方 App 注入 dylib，也不修改 App 本体，并提供引导参数开关 `hakios_hide_jb_apps=0`。上游记录在农行 App `v11.3.0`（`MbapMPaaS.app`）上完成实测进入首页且无越狱弹窗。

| 对齐维度 | 上游补丁位置 | 具体做法与范围限定 |
| --- | --- | --- |
| 代码签名与分类 | `MiniSandboxPolicyCore.h`、`kern_minimac.c`、`app-stock-parity-w57c.patch` | 对 `/private/var/containers/Bundle/Application/` 下第三方应用取消误标的 `CS_PLATFORM_BINARY`，标记为 `CS_VALIDATION_CATEGORY_APP_STORE (4)`；`CS_OPS_STATUS` 补齐 `CS_HARD \| CS_KILL \| CS_RESTRICT \| CS_ENFORCEMENT \| CS_REQUIRE_LV \| CS_ENTITLEMENTS_VALIDATED`；从 entitlements 回退提取 `TeamIdentifier`；配合 `/dev/hakios_fp` 保持磁盘原始 `cryptid=1` 与苹果 CMS 签名 |
| VFS 路径与目录隔离 | `vfs-hide-jb-apps.patch`、`MiniSandboxPolicyCore.h`、`kern_minimac.c` | 仅对 `APP_STORE` 进程在 `namei()` 隐藏 `/var/jb`、`/jb`、越狱应用目录、`/bin/*`、`/sbin/*`、`/etc/inject.conf`、`/redwood/{bin,etc,...}`（保留 `/redwood/lib` 供 GPU/音频驱动使用）及 `var/mobile/Library` 下已知越狱/侧载包名残留；拒绝容器外系统目录的写探针、顶级系统目录的 `readdir` 与只读目录 `open` |
| 挂载表与文件系统语义 | `vfs-hide-jb-apps.patch`、`app-stock-parity-w57d.patch`、`apfs_vnops.c` | 在 `getfsstat`/`getfsstat64` 中过滤 `/redwood` 与 `bindfs`；对 `/` 与 `/private/var` 上报 `apfs`、`/dev/disk1s1s1`、`/dev/disk1s2`（带 `MNT_NOSUID\|MNT_NODEV`）；修复只读 APFS 目录的 `va_nlink` 与 `va_data_size` |
| 内核 sysctl 返回值 | `app-stock-parity-w57c.patch`、`app-stock-parity-w57d.patch` | 仅对 `APP_STORE` 进程将 `kern.secure_kernel` 报为 `1`、`kern.osrelease` 报为 `25.6.0`、`kern.version` 报为 `RELEASE_ARM64_T8150`、`kern.osbuildconfig` 报为 `release`、`osvariant_status` 低字节报为 `0xaa`、`hw.cpufamily` 兜底 `CPUFAMILY_ARM_TILOS`、`brand_string` 报为 `Apple processor` |
| AMFI 与 Seatbelt 契约 | `MiniSandboxPolicyCore.h`、`kern_minimac.c` | 拒绝 `kern.bootargs`、`kern.exec_inject`、`kern.proc.all` 与 `PRIV_GLOBAL_PROC_INFO`；AMFI `0x5a` 返回 `0x001`（仅允许 `@rpath`）、`0x60` 返回 `0`；`sandbox_check` 对空操作、`process-fork`、`process-exec*`、`mach-task-name` 及跨进程 `pidinfo` 报受限；`fork`/`vfork`/`posix_spawn` 报 `EPERM` |
| 回环端口与 IOKit 属性 | `MiniSandboxPolicyCore.h`、`kern_minimac.c` | 对 `APP_STORE` 进程拦截访问回环地址的 `22`、`44`、`2222`、`6969`、`8099`、`27042` 端口并返回 `ECONNREFUSED`；隐藏 IOKit 中 `debug-enabled`、`boot-manifest-hash`、`IOKitBuildVersion`、`IOKitDiagnostics`、`hakios,*` 属性 |
| 运行期诊断工具 | `app-stock-parity-w57d.patch`、`kern_minimac.c` | 新增默认关闭的 root 专用 sysctl `debug.nx789j_systrace_{name,level}`（4000 行上限与噪声过滤）和 `hw.nx789j_jb_diag_*` 双环形缓存，用于抓出金融应用触发拦截的具体系统调用 |

## 3. 隐含依赖、风险与合规边界核查

结合源码与上游文档，这套零虚拟机方案存在五项必须写清的前提与风险。

- **首次运行仍依赖苹果官方 CDN 固定版本恢复包**：`redwood_nacd` 的 NAC 与 APNs 两条路径分别硬编码了 `macOS 27.0.1 (26A434)` 的 `AppleAccount`（35 个 dyld 预链接地址表）和 `apsd`（函数偏移 `0x1287cc`）及各自 SHA-256。一旦苹果下线该恢复包链接、调整 CDN 鉴权，或服务端拒绝旧版本签名器，两条路径都会失效并需要重新提取和重定偏移。
- **使用合成设备身份与账号风控边界**：软 ADI（`MacBookPro13,3`）、NAC 与 `albert.apple.com`（`Mac14,2`）均提交本地派生的合成 Mac 序列号、MLB 与 ECID。FairPlay 自动授权会占用用户 Apple ID 的 5 台电脑授权配额之一，账号设备列表中也会出现虚拟 Mac 记录；上游文档同时指出短时频繁退登重登可能触发 Apple 安全风控锁。
- **无法突破无 SEP 硬件上限**：方案仅适用于标准数据保护（non-ADP）账户，不支持 iCloud 高级数据保护（ADP）、Apple Pay 与基于硬件 SEP 的生物识别密钥封装。
- **1.6 万行单文件注入的维护负担与原则冲突**：`userland/inject_store26.m` 单文件达 16,181 行，覆盖十余个系统进程，深度耦合 `23G90` 私有框架选择器，且包含强制 `MobileActivationDaemon` 返回 `Activated` 与强制 `apsd` 跳过 BAA 的方法交换。这与本项目 [AGENTS.md §2、§6](../../AGENTS.md#6-根因定位与原生对齐约定) 的代码规模约束和禁止表象绕过红线存在直接冲突。
- **开源许可证隔离红线**：本项目顶层仓库与 `hackios-xnu-userland` 采用 `MIT`，`hackios-xnu-kernel` 采用 `APSL-2.0`（与 `GPL-3.0` 不兼容）。NX789J 在提交 `e778058` 中因集成 `tiann/iauth`（`GPL-3.0-or-later`）与 `Unicorn`（`GPL-2.0-or-later`），已将 `userland/`、`scripts/fairplay/`、`scripts/apns/` 整体变更为 `GPL-3.0-or-later`，仅内核 `HakiosFairPlayCore.h` 与 `hakios_fairplay.c` 保留 `MIT`。若在 K90 中直接混入其 `GPL-3.0` 用户态代码，会违反三仓既有许可证结构。

## 4. 与 K90 现有架构的对照与差异

核对 K90 当前三仓代码与计划后，两边的起点存在三处关键差异。

- **存储层 K90 已原生走可写 APFS**：NX789J 的 `/private/var` 采用 HFSX，需要额外补丁把 `statfs` 伪报为 `apfs`、模拟 `MIFileManager` HFSX 行为并补 `FPFS` ioctl。K90 的 `/private/var` 已落地原生可写 APFS（`/dev/disk1s2`）及共享 extent `clonefile`（见 [系统待办 S35](../backlog/system.md#3-已解决归档)），无需移植任何 HFSX 兼容绕过。
- **按需拉取 CDN 资产加 Unicorn 独立进程在 K90 已有合规先例**：K90 在 [S12 天气签名本机化方案](../plan/2026-12-20-s12-mescal-forwarding-design.md#11-天气签名本机化方案已定进程内就地改写) 中已实现将独立 `sapd` 进程装入 `flashboot.apfs`（`/private/preboot/bin/sapd`），零苹果资产入仓，首次联网自动按固定偏移和 SHA-256 拉取 `CoreFP` 缓存至 `/private/var/annibale-sapd/sapd-home`，并随发版独立提供 `GPL-2.0` 对应源码包。该工程与许可隔离范式可直接复用于独立签名守护进程。
- **K90 内核 `MiniAMFI` / `MiniSandbox` 的现状缺口**：核查 [kern_minimac.c](../../hackios-xnu-kernel/xnu/files/bsd/kern/kern_minimac.c) 可知，K90 已对 `/private/var/containers/Bundle/` 下未声明 `platform-application` 的应用取消 `CS_PLATFORM_BINARY`（解决微博 `EXC_GUARD`），并实现了 `sandbox_check` 容器状态查询与 AMFI `0x5a`/`0x60`/`0x66`。目前尚未区分 `CS_VALIDATION_CATEGORY_APP_STORE`、未隔离第三方应用的 VFS/挂载/`fork`/端口探测，也无运行期 `systrace`。

## 5. 对 K90 的分层参考价值与建议路径

结合 K90 既有架构边界（[AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定)、[APNs 本机化设计](../plan/2026-12-25-apns-design.md)、[FairPlay 调研 §4](2026-11-27-fairplay-appstore-feasibility.md#4-解耦外置无根扩展包参考架构2026-12-27)），建议将 NX789J 本轮进展拆分为四档处理，具体排期由用户拍板后再实施。

### 5.1 优先借鉴（内核层原生契约补齐，改善金融与应用兼容性）

参考 Wave 57 的内核设计，面向第三方非平台应用（`/private/var/containers/Bundle/Application/`，赋予 `CS_VALIDATION_CATEGORY_APP_STORE`）补齐缺失的原厂 iOS 沙盒与 AMFI 语义，且全程不向第三方应用注入 dylib。

- **可直接对齐的原生契约**：在 `kern_minimac.c` 补齐 `CS_VALIDATION_CATEGORY_APP_STORE` 分类与 `TeamIdentifier` 提取；对第三方应用收紧 AMFI `0x5a`（仅开放 `@rpath`）与 `0x60`（返回 `0`），按容器沙盒语义限制 `fork`/`posix_spawn`、容器外系统目录写与枚举、`PRIV_GLOBAL_PROC_INFO`、`kern.bootargs`/`kern.exec_inject`/`kern.proc.all` 以及 `sandbox_check` 的受限查询。
- **挂载与调试端口隔离**：在 `getfsstat` 过滤 `bindfs` 与 `/annibale` 内部挂载，对第三方应用拦截回环调试或签名端口（如 `22`、`8099`）的探测；同步引入默认关闭的运行期 `systrace` sysctl 辅助排障。
- **须用户确认的边界项**：将 `kern.version`、`kern.osbuildconfig`、`hw.cpufamily`、`machdep.cpu.brand_string` 与 `CS_OPS_STATUS` 改写为零售 iPhone 固定值属于返回值伪装。是否只在遇到银行或风控应用实测触发后再按需评估，建议由用户确认后再决定，不默认开启。
- **配套约束**：在 [控制应用无根环境设计](../plan/2026-12-27-control-app-rootless-and-settings-expansion.md)（S37）推进 `/var/jb` 之前，提前规划对第三方应用隐藏 `/var/jb` 与内部路径的 VFS 规则，可避免启用可选无根环境后破坏银行和商业应用的正常使用。

### 5.2 重新评估 S22（APNs 推送本机化）的前提与卡点

NX789J Stage C 推翻了 [APNs 本机化设计 §2.1](../plan/2026-12-25-apns-design.md#21-推送身份由谁签发) 中「K90 无 SEP 与硬件 FairPlay，设备本机签发推送证书不可行」的旧前提。借助与 S12 `sapd` 相同的「独立进程 + 按需从 Apple CDN 校验抽取 macOS `apsd` + 临时 Unicorn 执行」机制，理论上可在 K90 端侧自动完成 `albert.apple.com` 签发与 30 天续签，无需用户自备关闭 SIP 的 Mac。

推进 S22 前仍有两项架构决策须由用户拍板。

1. **签发身份来源**：是否接受在端侧以合成 `Mac14,2` 身份调用按需拉取的 macOS `apsd` 激活签名器申请真实证书，还是坚持原有「仅使用用户自有 Mac 签发」的约束。
2. **消费侧例外范围**：NX789J 的 `apsd` 消费侧仍依赖关闭 `APSIdentityUtilities` 四个 BAA 开关，且仓库整体存在 `MobileActivationDaemon` 激活态钩子。K90 若评估 S22，仍应沿用设计稿阶段 1 的测卡点顺序，先确认只替换客户端身份读取方法而不伪造激活态或关闭 BAA 时 `apsd` 具体卡在哪一步，再决定是否放宽 [APNs 设计 §9](../plan/2026-12-25-apns-design.md#9-限定范围的例外条文草案) 的例外范围，并按 [前期 APNs 分析 §5](2026-12-11-nx789j-apns.md#5-后续验收边界) 用真实第三方推送横幅完成端到端验收。

### 5.3 归入外置无根扩展包参考（Apple ID、iCloud 与 App Store 完整闭环）

将 `appleseum` 自动授权（`redwood_fp_enroll`）、端侧 `redwood_nacd` 与设置页退登组合内核 `/dev/hakios_fp` 按页透明解密，构成了无需 Mac 即可登录 Apple ID、使用非 ADP iCloud 并运行原版 App Store 应用的完整技术方案。其中 `/dev/hakios_fp`（`MIT`）保留磁盘原始密文与官方签名的思路，也解开了「离线改盘重签破坏苹果签名导致微信与银行风控异常」的耦合问题。

该整套方案受限于三项项目边界：一是 [FairPlay 调研 §4](2026-11-27-fairplay-appstore-feasibility.md#4-解耦外置无根扩展包参考架构2026-12-27) 已明确核心仓库与官方 Release 不包含苹果二进制和 FairPlay 解密逻辑；二是 `inject_store26.m` 覆盖十余个系统进程且含激活态绕过，维护成本与随 iOS 升级失效风险高；三是 `tiann/iauth` 与 `Unicorn` 引入的 `GPL-3.0` 许可须与 `MIT` 用户态仓库及 `APSL-2.0` 内核隔离。建议将该路线纳入 `v0.3.6` 之后可选无根 `/var/jb` 外置扩展包生态的参考方向，与 `iDroid Apple Auth` / `iAuth` 一并评估，当前不合入 K90 主干。

### 5.4 明确不照搬的部分

- **HFSX 兼容层与伪造 `apfs` 挂载名**：K90 已具备原生可写 APFS `/private/var`，不引入 HFSX 相关兼容代码。
- **直接复制 `GPL-3.0` 代码进入 `MIT` / `APSL-2.0` 仓库**：若后续决定吸收端侧 `nacd` 或 APNs 签发能力，须借鉴 S12 `sapd` 先例将其拆为独立进程与独立源码发布包，或基于 `MIT`/`Apache-2.0` 上游（`WindySha/iOSStore`、`apple-auth`、`appleseum`）及公开协议净室重写，并保留原作者与上游项目署名。
- **单文件巨石注入与全局激活态伪造**：遵守单文件 1200 行拆分约定，不照搬 1.6 万行混合注入库，也不未经明确授权添加全局 `MobileActivationDaemon` 激活态伪造。

## 6. 参考出处与署名记录

- [GIT-LINCC/nx789j-hakios-ios26](https://github.com/GIT-LINCC/nx789j-hakios-ios26)（`ddd2fa2`，`GPL-3.0-or-later` / `MPL-2.0` / `MIT` 分层许可）：零虚拟机 FairPlay 自动授权集成、端侧 `redwood_nacd` 与 Stage C 独立 APNs 自动签发、`/dev/hakios_fp` 内核按页解密与 Wave 57 运行环境对齐实现，参考文档见其 `docs/fairplay_appstore_guide.md`、`docs/icloud_apns_guide.md` 与 `NOTICE`。
- [hyperion-cs/appleseum](https://github.com/hyperion-cs/appleseum)（`Apache-2.0`，提交 `9122070`）：type-2 Store 机器授权 `kbsync`、`keybag` 解包与 `SC Info.sidb` 密钥提取协议实现。
- [tiann/iauth](https://github.com/tiann/iauth)（`GPL-3.0-or-later`）：端侧纯 arm64 Unicorn W^X NAC 守护进程与设置页退登兼容设计。
- [WindySha/iOSStore](https://github.com/WindySha/iOSStore)（`MIT`）：HTTP Range、AEA、APFS 与 dyld 共享缓存按需抽取及 Mach-O shim 子集。
- [apple-auth/apple-auth](https://github.com/apple-auth/apple-auth)（`MIT`）与 [unicorn-engine/unicorn](https://github.com/unicorn-engine/unicorn) v2.1.1（`GPL-2.0-or-later`）：纯软件 ADI 注册与严格 W^X arm64 模拟执行基础组件。
