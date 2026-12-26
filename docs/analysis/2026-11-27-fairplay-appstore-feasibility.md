# FairPlay 与 App Store 可行性及第三方仓库调研（2026-11-27）

本文基于 `gh` 实查外部仓库源码与 README，对照看雪 `thread-293705`《IPA-Decrypt：从App Store 原包下载到离线FairPlay 解密的实现-iOS安全》摘要，并结合 `hackios-xnu-userland/userland/src/inject/` 与 `hackios-xnu-kernel/xnu/` 现有实现，评估 REDMI K90（SM8750 / XNU 12377 / iOS 26.6.2 `23G90`）在原生 FairPlay、App Store 与离线解密安装路径上的可行性。既有 `fairplayd.H2` 实测见[历次反馈复核 §3.6](2026-11-08-issue-reassessment.md#36-天气签名与-unfairplay-参考范围)与[架构审查 §12.1、§12.5](2026-11-08-architecture-review.md#121-weathermaps-与-fairplay)。

§3 为 2026-11-29 补充的第三方应用商店与侧载工具评估；§4 为 2026-12-27 补充的解耦外置无根扩展包参考架构。

APP、iPadn 的设备侧授权要求及 NX789J Wave 43 的软件后端见 [12 月 11 日备选方案](2026-12-11-appstore-alternative.md)。下文关于原生 FairPlay 的结论适用于 K90 当时的苹果原版服务，软件后端另行评估。

## 1. 外部目标仓库源码核查

- **`Re13orn/IPA-Decrypt`（下载与模拟执行层，对应看雪 `thread-293705`）**：`apps/ios/Tools/ipatool/{main.go,transfer.patch}`、`apps/ios/Tools/build-ipatool.sh` 与 `AppleAuth` 基于 `majd/ipatool` 实现 App Store / TestFlight 登录、版本选择及带 `SC_Info/*.sinf`/`.supf` 原包下载。iOS 端内嵌 `unicorn-2.1.4`（`unicorn-ios.patch`）模拟客户端 SAP，运行期需 `mmap` + `mprotect(PROT_READ|PROT_EXEC)` 动态执行页权限（`ipalab_can_execute_dynamic_code`）。
- **`Re13orn/IPA-Decrypt`（解密与凭据路径）**：包含两条互不兼容的解密路径——`apps/{ios,macos}/App/FairPlay.swift` 基于 `EthanArbuckle/fairplay-decrypt` 用 16 字节 `credential.bin` 离线解密；`apps/macos/App/MacEnrollment.swift`（`apps/macos/Package.swift` 要求 Apple Silicon 与 `macOS 15+`）调用 `bin/unfairplay`（`DrWhax/unfairplay`）导出已登录 Mac App Store 的本机 FairPlay 快照并解密，仅支持在 Mac 端运行。`CredentialExtraction.swift` 与 `apps/macos/Resources/Extractor/` 内置 `credential-retrieval` 通过 SSH 从越狱机提取 `credential.bin`。
- **`EthanArbuckle/fairplay-decrypt`（离线解密算法）**：`core.py` 与 `decrypt.py` 纯用户态实现 AES-128、MD5 与平方混合网络，覆盖 `.supf`（v3）、`.v5.supf`（v5）、440B/448B `priv` SINF 与 arm64 Mach-O。`derive_work16()` 以 `MD5(name + iviv)` 为 IV、`credential XOR ('0'*16)` 为密钥解开 `priv` 得 16B `work`，`derive_page_key()` 逐 4 KiB 页按 `.supf` 32B 条目派生页密钥解密，并将 `LC_ENCRYPTION_INFO_64`（`0x2C`）的 `cryptid` 置 `0`。
- **`EthanArbuckle/fairplay-decrypt`（16B 凭据提取前提）**：`credential-retrieval/{retrieve.py,credential/credential.c,driver/driver.c,trigger/trigger.c}` 须运行于已越狱（iOS 10+）、已登录目标 Apple ID 且装有至少一个同账号 App 的真机上。其通过 USB SSH 拦截 `fairplayd` 解出的 `uid-layer.bin`（或 Arcade `arcade-capture` + `IC-Info.sido`），再结合 `descriptor_key`（`UniqueDeviceID` + 静态表）与 `driver.c` 调用 `com_apple_driver_FairPlayIOKit` selector `9`/`21` 算出 16B `credential.bin`；取出 `credential.bin` 后，`decrypt.py` 可完全脱离原设备离线运行。
- **`vnc0/fairplay-scinfo`（`SC_Info` 格式与 ImHex 模式）**：`patterns/{sinf,supp,supf,supx}.hexpat` 记录旧版 `.supp`（`0x01`）/ `.supf`（`0x03`）与新版 `.v4.supp`（`0x04`）/ `.v5.supf`（`0x05`，去掉 `LC_CODE_SIGNATURE` 的 20B SHA-1 块）结构差异，以及 `.supx` TLV 索引与 `.sinf` MP4 atom 树（`user`/`key `/`iviv`/`priv`），含 708B RSA-1024 证书与 128B 签名校验，仅作格式参考而无解密实现。
- **`morzelowski/FairPlayed`（免越狱真机解密）**：`fpcore.c`、`main.m` 与 `fpdecrypt.sh` 将目标 App 嵌入开发签名 Helper，经 `mmap(PROT_READ)` 后执行 `SYS_mremap_encrypted`（`489`，传 `cryptid=2` 绕过 `PROT_EXEC` 与 AMFI 校验），直接触发内核 `vm_map_apple_protected` -> `text_crypter_create` -> `FairPlayIOKit` -> `fairplayd` 解密页并回写。运行前提为本机具备完整 `FairPlayIOKit`、活跃 `fairplayd` 且已登录购买该 App 的 Apple ID。
- **纯 AirPlay 与同名无关项目边界**：`mazer666/PhairPlay`（`FairPlay.kt`、`fairplay_jni.c`、`playfair/`）仅处理 AirPlay 2 `POST /fp-setup`（v2/v3）握手与音视频流密钥 `playfair_decrypt`，README 明确不解密 FairPlay DRM 视频，与 IPA 加解密无关。`Hackcraft-Labs/Fairplay` 为红队样本与 IOC 监测框架，`FairPlayTeam/fairplay-docs` 及 `FairPlayTeam` 全组织仓库（`backend-v1`/`v2`、`frontend`、`transcoding-worker`、`discord-bot`、`ShortBlocker`）为开源视频分享平台工程，均与 Apple FairPlay 无关。

## 2. K90 四层面可行性评估

| 评估层面 | 结论 | 核心依据与阻塞条件 |
|---|---|---|
| 1. 原生 `fairplayd.H2` + `FairPlayIOKit` 运行时解密（含 `FairPlayed`、`credential-retrieval`） | ❌ 不可行 | `inject_fairplay.c` 与真机六次加载确认 `fairplayd.H2` 查找 `com_apple_driver_FairPlayIOKit` 返回空 iterator 后 `exit(0)`（`mkjobs.py` 已禁用 `fairplayd.H2`）；`hackios-xnu-kernel/xnu/` 不含 `FairPlayIOKit`、`text_crypter_create` 与 `SYS_mremap_encrypted` 解密路径。原版算法依赖苹果芯片 UID/GID 硬件密钥链（`IOAESAccelerator`），K90 缺少硬件密钥根，无法作为 `FairPlayed` 运行端或 `credential.bin` 提取端 |
| 2. 原生 `AppStore` / `appstored` 登录与直接安装 | ❌ 短期不可行 | `inject_store.c` 与 `inject_store_storefront.inc` 实测 `appstored` 阻塞于 `_ams_localiTunesAccountAfterUpdatingStorefront:` 与 `_AMSFairPlayGetDeviceType`（等待 `fairplayd`）；即使绕过 storefront 校验，真实 Apple ID 登录、`anisette`/`Mescal` 签名、购买授权与加密页运行仍受硬件信任链、Keychain、`fairplayd` 与加密页内核支持阻塞 |
| 3. 宿主机离线下载解密 + `TrollStore` 安装工作流 | ✅ 主力可行路线 | 零依赖 K90 内核改造。在 macOS 宿主机由 `Re13orn/IPA-Decrypt`（Apple Silicon + `macOS 15+` 经 `MacEnrollment` + `unfairplay`，或导入外部已越狱 iOS 10+ 设备提取的 16B `credential.bin`）或 `majd/ipatool` + `EthanArbuckle/fairplay-decrypt`（`decrypt.py --credential`）下载并清零 `cryptid`（常规与 TestFlight App 可解密；Apple Arcade 需单独 Arcade 凭据），再经 K90 已就绪的 `TrollStore.app` / `trollstorehelper` 安装持久化 |
| 3b. K90 机端运行离线解密或下载（进阶可选） | ⚠️ 仅纯解密无阻断，机端下载需验页权限 | 纯离线解密端（`fairplay-decrypt` `core.py`/`decrypt.py` 或 `IPA-Decrypt` `FairPlay.swift`）只用标准 AES/MD5 与 ZIP/Mach-O 读写，可编译运行于 K90（导入外部 `credential.bin` 与加密 IPA 后解密送 `TrollStore`）。若在 K90 机端运行 `IPA-Decrypt` iOS 版下载（`ipatool` + `unicorn-2.1.4`），需另行核查 K90 XNU/AMFI 是否允许匿名页 `mprotect(PROT_READ\|PROT_EXEC)`，且机端仍无法提取 `credential.bin` 或运行 `unfairplay` |
| 4. 同名与纯投屏项目排除 | 已明确排除 | `mazer666/PhairPlay`、`Hackcraft-Labs/Fairplay` 与 `FairPlayTeam/*` 仅处理 AirPlay 2 握手或属同名无关项目，不列入 K90 FairPlay/App Store 路线 |

## 3. 第三方应用商店与侧载工具评估

2026-11-29 补充评估爱思助手移动端、AltStore、SideStore 与 TrollApps 能否在 K90 上提供应用商店式的安装入口。依据为本工作区源码与作业配置、各项目 GitHub 仓库与发布记录（2026-11-29 查询）、AltStore FAQ 和爱思助手官网安装说明。本节只做只读核查，TrollApps 的上机验收见[系统待办](../backlog/system.md) S21。

### 3.1 K90 的前提条件

- **签名**：`hackios-xnu-kernel/xnu/files/libkern/amfi/miniamfi.c` 代替 AMFI kext 注册函数表，trust cache 为空且没有签名策略，进程持有其签名列出的权限。TrollStore 生成的 ad-hoc 签名应用可以长期运行，不需要苹果证书和描述文件。
- **安装**：`TrollStore/build_k90.sh` 把 `trollstorehelper` 同时放进 `TrollStore.app` 包内与 `/annibale/bin/`。安装入口有「文件」选择器、分享菜单和 `apple-magnifier://install?url=` URL Scheme，卸载见系统待办 S4／S14 归档。
- **缺失的系统服务**：`hackios-xnu-userland/userland/mkjobs.py` 的 `DENY` 含 `lockdown` 与 `usb`，`tools/k90auto/package.py` 对 `DENY` 的放行项不含这两项。iOS 侧没有 USB 设备模式，见[外设待办](../backlog/platform.md) S8。
- **激活与推送**：当前 `mkjobs.py` 注释称 `apsd` 从早期配置开始就被排除，尚未试跑；同一注释提到 `Device is probably unactivated`，但没有对应的 K90 实测记录，因此不据此判定服务端连接结果。K90 尚无经验证的 APNs 身份路径。NX789J 后续公开了一种依赖一次外部 macOS 准备、再由设备侧 `apsd` 独立连接的方案；K90 尚未验证，见 [NX789J APNs 分析](2026-12-11-nx789j-apns.md)。
- **FairPlay**：见 §2 第 1、2 行。

### 3.2 逐项结论

| 方案 | 原设备上的工作方式 | K90 上的阻塞条件 | 结论 |
|---|---|---|---|
| 爱思助手移动端 | 电脑端经数据线对设备做「正版授权」并推送安装移动端；移动端的「共享正版」是爱思账号购买的 App Store 原包（`www.i4.cn/pros/ios.html`、`m.i4.cn/article/56330.html`） | 授权与推送需要 lockdown 和 USB 设备模式，原包运行需要 FairPlay 解密。官网安装说明写明未授权安装的应用会闪退（`m.i4.cn/installHelp`） | ❌ 不可行 |
| AltStore Classic | 电脑上的 AltServer 用 Apple ID 开发证书重签应用，经 USB 或 Wi-Fi 同步连接设备的 lockdown 服务安装 | lockdownd 未注册，iOS 侧没有 USB 设备模式 | ❌ 不可行 |
| AltStore PAL | 欧盟区替代应用市场，要求欧盟区 Apple 账户，安装经系统 MarketplaceKit | Apple 账户登录受 §2 第 2 行的条件阻塞 | ❌ 不可行 |
| SideStore | 设备自行完成 AltServer 的工作：LocalDevVPN 把流量回环到本机，用电脑生成的配对文件建立 lockdown 会话，再经 `installation_proxy` 与 `misagent` 安装应用和描述文件；Apple ID 登录使用远程 anisette 服务，iOS 26.4 起改用 Remote Pairing（`SideStore/SideStore` 发布 `0.6.3`、issue `#1222`／`#1720`） | 配对文件需电脑经 USB 生成；lockdownd 未注册；NetworkExtension VPN 未验证；需把 K90 的设备标识登记到 Apple 开发者账号 | ❌ 不引入。打通后得到的苹果开发证书签名对 MiniAMFI 没有作用，还要受未付费 Apple ID 的限制：同时最多 3 个应用，7 天过期需续签（AltStore FAQ） |
| TrollApps | 读取与 AltStore 兼容的 JSON 应用源，下载 IPA 后调用 TrollStore 包内的 `trollstorehelper install`（`TheResonanceTeam/TrollApps` 的 `Managers/InstallManager.swift`），GPL-3.0 | 依赖项在 K90 上齐备；最新版本 `2.3` 发布于 2024-08-27，仓库 2025-03 后无提交，iOS 26 下的运行情况未知 | ⚠️ 候选，🔍 待上机 |
| 自研应用源页 | 在 `iola1999/TrollStore-redmi-k90-annibale` 分支增加读取 AltStore 格式源的页面，或用网页目录经 `apple-magnifier://install?url=` 调起 TrollStore 安装 | K90 构建的 `TrollStore/TrollStore/Resources/Info.plist` 已声明 `apple-magnifier`，从 Safari 或其他应用调起安装没有实测记录 | 🔍 TrollApps 不可用时的备选 |

### 3.3 应用来源的边界

- AltStore 格式的源要求发布者提供可直接下载的 IPA，微信、支付宝等商业应用没有这类分发。
- App Store 原包经 FairPlay 加密，商店前端只能安装已解密的 IPA。解密路线见 §2 第 3 行，限于本人购买或允许再分发的应用。
- 依赖推送、App Attest／DeviceCheck 或应用内购买的应用，装上后的可用性要逐个验证。当前有安装与启动记录的第三方应用为微博、bilibili 与 Kumone，见[多主题调研 §12](2026-11-16-multi-topic-research.md#12-trollstore-安装大-ipa-报-181)。

### 3.4 TrollApps 首轮上机（2026-11-29）

- TrollApps `2.3` 经 Safari 下载、用户在 TrollStore 中安装后可以启动。CommCenter 日志记录 `org.resonance.store` 的数据策略为 Wi-Fi 与蜂窝均允许。
- 默认的 3 个源都放在 `raw.githubusercontent.com`，在 TrollApps 中全部加载失败。内核 TCP 连接摘要显示 TrollApps 经 IPv6 直连该域名：三次握手完成，发出约 1.5 KB 的 TLS ClientHello 后收到 RST，没有收到任何数据。
- 宿主机绕过本机代理、走同一家庭网络直连复现：SNI 为 `raw.githubusercontent.com` 时 TLS 阶段被重置，同一 IPv6 地址换成 `release-assets.githubusercontent.com` 可以正常响应。结论是家庭网络的直连路径会重置该域名的 TLS 连接，与 K90 无关。
- 同一时段设备上由 root 运行的 `net_test fetch` 访问同一地址成功，其 DNS 结果是局域网代理分配的地址。设备的 DNS 列表同时含路由器通告的 IPv6 DNS，部分查询会拿到真实地址并绕过代理。
- 默认源收录的多是面向真 iPhone 的越狱与漏洞工具（Jaility、TrollBoard、DirtyJIT 等），在 K90 上没有用途。`alt.getutm.app` 与 AltStore 官方源 `cdn.altstore.io/file/altstore/apps.json` 能按 TrollApps 的数据结构解析，宿主机直连可达。

## 4. 解耦外置无根扩展包参考架构（2026-12-27）

参考 `iDroid` 生态中的 `iDroid Apple Auth` 与 `iAuth` 做法，可将 Apple 账户登录、App Store 通用包下载与下载后离线解密彻底拆出基础系统镜像，改由用户通过无根包管理器按需安装独立外置扩展包。

### 4.1 项目边界与前置条件

- **核心仓库边界**：本仓库与官方 Release 始终不包含任何苹果系统二进制文件与 FairPlay 解密逻辑，基础固件的构建、打包与日常安装路径保持独立。
- **运行前置条件**：依赖用户主动开启的可选无根 `/var/jb` 环境（Procursus + `dpkg`/`apt` + Sileo）、独立的可选插件注入开关（`ElleKit`）以及安全模式防循环崩溃保护；相关基础架构设计见[控制应用无根环境与设置扩展设计](../plan/2026-12-27-control-app-rootless-and-settings-expansion.md)（列为 `v0.3.6` 之后评估项）。

### 4.2 外置扩展包职责划分

该模式下，外置包由用户在 Sileo 中添加独立第三方 APT 源后自行安装，与基础系统解耦，覆盖三部分能力：

- **独立账户登录与退出**：提供独立的 Apple 账户／iCloud 登录（支持双因素认证 2FA）与干净退出流程，在缺少部分原厂硬件服务时不卡住退出链路。
- **App Store 浏览与通用 `.ipa` 下载**：支持在 App Store 浏览并下载用户本人 Apple 账户获取或购买的通用 `.ipa` 安装包。
- **个人授权导入与下载后离线解密（`iAuth` 模式）**：由独立辅助应用通过「文件」App 或文档选择器导入用户本人的解密授权，对同一 Apple 账户经 App Store 下载的应用执行下载后离线解密，使其正常启动。用户自备授权支持两种来源：
  - **Apple Silicon Mac `.fpauth`**：在用户本人登录同一 Apple 账户的 Apple Silicon Mac 上，使用 `iOSStore` 的 `ipadownload-fpauth` 或 `ipatool-rs fairplay-export-auth` 导出。
  - **已越狱 iPhone 16 字节 `credential`**：在登录同一 Apple 账户的已越狱 iPhone 上经 `ipadecrypt` 导出。

### 4.3 风险、合规与当前状态

- 解密授权材料须由用户本人从本人登录同一 Apple 账户的设备自行导出并仅在本地使用；本仓库不提供、不托管也不分发任何授权凭据、苹果系统二进制或 FairPlay 绕过产物。
- 本节仅记录该外置扩展参考架构，目前不安排代码实现；相关需求待 `v0.3.6` 发布及可选无根 `/var/jb` 环境评估落地后再行决定，详见 [#46](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/46) 与 [#6](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/6)。

## 5. 结论与下一步安排

- 维持不在缺少硬件密钥根的 K90 上实现原生 `FairPlayIOKit`、`fairplayd.H2`、`FairPlayed` 与 `AppStore` 直接登录安装。
- 若后续需要打通受 Apple ID 加密分发的第三方 IPA 安装流程，短期优先按「macOS 宿主机（`IPA-Decrypt` 或 `ipatool` + `fairplay-decrypt`）下载解密 -> K90 `TrollStore` 安装」验证流程；中长期可参考 §4 的解耦外置无根扩展包模式（在 `v0.3.6` 之后结合可选无根 `/var/jb` 环境再评估，当前不实现）。
- 如需在 K90 本机提供离线导入解密能力，仅移植 `fairplay-decrypt` 纯离线解密逻辑即可；若额外追求机端 `ipatool` 登录下载，须先单独验证 `unicorn-2.1.4` `PROT_EXEC` 页权限边界与 AMFI 策略。
- 不引入爱思助手移动端、AltStore 与 SideStore；应用商店式入口在现有 TrollStore 上补齐，先上机验证 TrollApps，验收条件见[系统待办](../backlog/system.md) S21。
