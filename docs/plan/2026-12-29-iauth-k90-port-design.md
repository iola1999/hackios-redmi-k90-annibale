# K90 的 iAuth 方案移植与 Apple 账户、App Store 接入设计（2026-12-29）

本文记录把 [tiann/iauth](https://github.com/tiann/iauth) 的 Apple 账户、iCloud 与 App Store 能力移植到 REDMI K90（annibale，iOS 26.6.2 / 23G90）的方案和已确认决策。2026-12-29 确定采用 iAuth 的用户态路线，第一阶段完整实现，代码放在独立的 GPL-3.0-or-later 仓库，APNs 推送本阶段不做。本文是设计与验收约定，实现和真机验收状态以后续记录为准。

## 1. 决策摘要

- 路线：移植 iAuth 的用户态组件 `idroid-anisetted`、`idroid-nacd`、`idroid-fairplayd`、`AuthCompat` 注入库与 `AppleAuthImporter` 导入应用。兼容包只支持 Rootless 布局（`/var/jb`），不能使用 RootHide。主仓内核保持现有实现，不加入 `/dev/hakios_fp` 或按页 FairPlay 解密，也不自动申请 FairPlay 电脑授权。
- 第一阶段范围：Apple 账户与 iCloud 登录及退出、App Store 浏览、搜索、下载与安装、用户导入授权后的离线 FairPlay 解密与加密应用运行、授权导入应用与清除入口。
- 本阶段不做：APNs 推送与客户端证书签发、通过 Apple ID 自动注册 FairPlay 电脑授权、第三方应用「通过 Apple 登录」、Apple Music、iCloud 云盘。后三项沿用 iAuth 0.7.0 的已知限制。
- 分发：移植包在独立仓库构建 `.deb`，作为本仓 GitHub Release 的资产。K90 控制提供下载、长度与 SHA-256 校验、安装和状态入口，不新建独立 APT 软件源。用户也可手动下载 `.deb` 并用 Irisin 或 Sileo 打开安装。
- 仓库边界：GPL-3.0-or-later 的移植源码、构建脚本与二进制放独立仓库；主仓和固件不放 iAuth 源码、iAuth 二进制、苹果二进制或 FairPlay 授权文件。主仓只加入无根环境适配、下载安装界面和状态展示。
- 上游基线：tiann/iauth 0.7.0（2026-12-29 核对），包名 `dev.idroid.ext.appleauth`，Rootless 包架构 `iphoneos-arm64`，依赖 `ellekit (>= 1.2)`。上游文档只支持 iDroid 的 iOS 27.2.1（`24B156`，`iPhone14,7`），K90 需要自己的移植与验收。

## 2. 目标用户流程

1. 更新到带「Apple 账户与 App Store」入口的 K90 控制版本。无根环境与插件注入默认保持关闭。
2. 打开「K90 控制」→「无根环境与插件管理」，安装 Irisin 并选择 Rootless 布局。K90 控制已默认选择 Rootless；当前 ElleKit 插件功能和 iAuth 的 Rootless 包都使用 `/var/jb` 前缀。开启无根环境并按界面提示重启。
3. 在 Irisin 或 Sileo 中安装 ElleKit 1.2。Rootless 默认源已经配置 ElleKit，安装后确认 `/var/jb/usr/lib/libellekit.dylib` 可用。
4. 在 K90 控制的「Apple 账户与 App Store」页安装兼容包。控制服务从固定 GitHub Release 资产下载 `.deb`，核对长度与 SHA-256 后交给无根环境安装；用户也可以手动下载 `.deb` 后在 Irisin 或 Sileo 中安装。
5. 回到 K90 控制打开「插件注入」开关并重启手机，让系统守护进程加载兼容层。该开关独立于无根环境，需二次确认且要求 ElleKit 已安装。
6. 在「Apple 账户与 App Store」页的「后台服务」中逐个启用三个守护进程：Anisette 认证服务（`idroid-anisetted`）、NAC 签名服务（`idroid-nacd`）、FairPlay 解密服务（`idroid-fairplayd`）。状态应显示运行中；安全模式或关闭无根环境时它们停止启动。
7. 打开系统「设置」→「登录 iPhone」，输入 Apple ID 邮箱、密码和双重认证验证码。首次 iCloud 登录等待 nacd 从 Apple CDN 下载约 55 MB 的 macOS 26A434 `AppleAccount` 组件，之后使用本地缓存。
8. 打开 App Store 搜索应用，点「获取」或下载已购买应用，按提示输入 Apple ID 密码。只支持 iPhone 的应用自动走 Apple Configurator 下载通道。
9. 运行加密 App Store 应用需要导入用户自己的 FairPlay 授权：从登录同一 Apple ID 的 Apple Silicon Mac 导出 `.fpauth`，或从已越狱的 iPhone 导出 16 字节 credential，放入「文件」后，在 K90 控制的「FairPlay 授权」中选择「导入 FairPlay 授权文件」。状态显示「已导入」后重新下载或重装目标应用，再启动。
10. 清理入口：「FairPlay 授权」提供清除授权；K90 控制提供关闭三个后台服务、关闭插件注入和卸载兼容包；关闭无根环境或彻底清除无根环境会移除 `/var/jb` 可用性并停止相关服务。

## 3. 组件与工作方式

### 3.1 本地服务

- `idroid-anisetted`（`127.0.0.1:6969`）：基于 apple-auth 与 MbedTLS，提供软件 ADI Anisette、Store AMD、按 DSID 的 Store V1 MD、KBSYNC 和 SAP-200 Mescal 签名。身份持久化在 `<jbroot>/var/db/idroid-auth/identity.json`，包含 device_id、20 字节 hw、local_user_hash 与 12 位十六进制 store_guid。用户不需要填写任何设备信息。
- `idroid-nacd`（`127.0.0.1:19836`）：端侧 Absinthe/NAC 签名服务。首次按需用 HTTP Range、AEA、APFS 与 dyld 共享缓存导出方式，从 Apple 官方 macOS 27.0.1（26A434）恢复包提取 `AppleAccount.framework`（约 4.77 MB），核对固定 SHA-256 `3ce4f8abcfadbd1728983b7f55b23098ef2ac14a3ea6f821d43e47dd79bbd145` 后缓存。它在 Unicorn ARM64 严格 W^X 环境中以确定性合成 Mac 身份调用 `setup.icloud.com/setup/qualify/{cert,session}`，为登录载荷提供 `X-MMe-Nas-Qualify` 签名。
- `idroid-fairplayd`（`127.0.0.1:6968`）：可选的离线 FairPlay IPA 解密服务。它只处理用户导入的 `.fpauth`（IPATFPA1，来自 Apple Silicon Mac 的 `ipadownload-fpauth` 或 `ipatool-rs fairplay-export-auth`）或 16 字节 iPhone credential（来自越狱 iPhone 的 `ipadecrypt`）。

### 3.2 兼容层与导入应用

- `AuthCompat.dylib` 通过 ElleKit 按白名单加载到 Apple 账户、设置与商店相关进程，负责 GSA/iCloud 请求身份头对齐、无 SEP 环境下的 BAA 豁免、Keychain `akpu` 到 `cku` 的降级、CDP 修复循环短路、设置页登录与退登兼容、mobileactivationd 本地激活状态、缺少 `fairplayd.H2` 时的 FairPlay XPC 短路，以及 Storefront、媒体令牌、购买、下载和安装流程的改写。
- `idroid-fairplayd` 解密流程：在下载阶段取得原始 IPA，必要时注入商店提供的 `SC_Info/*.sinf`，从授权派生每个应用的 work key，离线解密全部加密 Mach-O 页（含 frameworks 和 extensions），校验解密前的 CodeDirectory 页哈希，在私有工作目录生成 `cryptid=0` 的新 IPA，原 IPA 不动。它记录每个新鲜解密 Mach-O 的 SHA-256（15 分钟有效，清除授权时清空）；installd 中的 AuthCompat 钩子只放行这些精确哈希，并从原 `LC_CODE_SIGNATURE` 重建 MIS 信息，保留应用的真实 entitlements、TeamID、CdHash 和叶证书。
- `AppleAuthImporter.app`（iAuth 导入应用）：内置本地文件浏览器，扫描「我的 iPhone」、iAuth 文稿、iDroidShare、下载目录和 `<jbroot>/tmp`，也支持手动输入路径和从「文件」打开；调用 `idroid-fairplayd` 的本地 HTTP 接口导入授权、显示状态和清除授权。移植后应用名称与共享目录改为 K90 自己的名称，不依赖 iDroid 宿主。
- 账号安全：anisetted 与 nacd 的合成身份由守护进程自动派生和持久化，用户不配置序列号、UDID 或 MAC。`.fpauth` 和 16 字节 credential 属于账号级机密，只在本机导入和保存，日志不记录邮箱、密码、Cookie、令牌或密钥。

## 4. K90 适配要点

- 无根环境：K90 使用 `darwin_var` 上的可写 APFS `/private/var/annibale-jb/procursus`，开启 Rootless 后维护 `/var/jb` 链接。移植包按 Rootless 布局发布，直接使用 `/var/jb` 前缀；RootHide 布局不作为本阶段目标。
- 后台服务管理：K90 的 `/var/jb/Library/LaunchDaemons` 由 `annibale-settingsd` 的受管守护进程管理器发现和启动，只运行用户批准的项，路径限制在受管前缀内，安全模式或关闭无根环境时不启动。当前管理器只拉起一次并检查存活，没有实现 plist 的 `KeepAlive` 自动重启。需要为 iAuth 三个常驻服务增加受控的存活监测与重启（带退避与次数上限），同时保留用户逐项启用和安全模式停止行为。
- 插件加载位置：现有 `libannibale-tweaks.dylib` 由 SpringBoard 相关注入库和普通应用注入库按需 `dlopen`，默认的 `etc/inject.conf` 不包含 `akd`、`accountsd`、`appleaccountd`、`cdpd`、`cloudd`、`apsd`、`ind`、`identityservicesd`、`familycircled`、`appstored`、`installd`、`amsaccountsd`、`itunesstored`、`amsengagementd`、`storekitd`、`jetpackassetd`、`weatherd`、`WeatherWidget` 等目标。需要在 `kern.exec_inject` 的 4094 字节上限内把这些目标接入 tweak loader，或提供等效的受控加载方式；加载仍需通过无根环境、插件注入和安全模式门控。
- 硬排除列表：`annibale_safemode.c` 当前把 `installd`、`mobileactivationd`、`securityd`、`lsd`、`containermanagerd` 等列入硬排除。`AuthCompat.plist` 需要 `installd` 和 `mobileactivationd` 的钩子。实现时应把这两个进程的第三方插件加载限制在插件注入开启、插件白名单命中且非安全模式的条件下，其他系统进程继续硬排除，并补齐宿主测试。
- Filter 匹配语义：iAuth 的 `AuthCompat.plist` 同时填写 `Bundles` 和 `Executables`；当前 K90 tweak loader 默认按 AND 匹配各目标类别，使用 `Mode = Any` 才按 OR 匹配。移植包应提供 K90 可正确匹配的 plist（拆分或显式 `Mode = Any`），或在主仓调整匹配规则并验证与 ElleKit 行为一致。
- 私有接口适配：iAuth 0.7.0 的钩子按 iOS 27.2.1 编写，需要按 23G90 / iOS 26.6.2 核对 `AKDevice`、`AKAnisetteProvisioningService`、`AKAnisetteProvisioningController`、`AMS*`、`ACDKeychain`、`CDPD*`、`AppInstallDownloadTask`、`MISDBManager` 等类与选择器。缺失类或方法应记录诊断并保持原行为，不能导致守护进程崩溃循环。
- 构建与路径：用 K90 的 iPhoneOS 26.6.2 SDK 工具链从独立仓库交叉编译，按组件需要产出 arm64e 和 arm64 二进制；取消 iDroid 宿主的 `IDROID_JB_ROOT` 依赖、SystemHook 注入依赖和 iDroid ikernel 行为假设，改为 K90 的 `/var/jb` 路径、受管守护进程和 `libannibale-tweaks.dylib` 加载链。
- K90 控制集成：把现有「Apple 账户和 iAuth」说明区改为实际的状态与操作页，提供兼容包版本与来源展示、下载校验与安装、三个服务状态与启用、授权导入入口和清除/卸载操作。下载与安装由控制服务按固定资产和摘要执行，不接收任意 URL 或路径；界面不采集也不展示账号凭据。

## 5. 安全、许可与边界

- 本方案不修改内核，不实现 FairPlay 自动电脑授权，不绕过付款或应用购买校验，只处理用户本人账号已获取的应用和用户自己导入的 FairPlay 授权。
- 独立仓库采用 GPL-3.0-or-later，不把 iAuth 代码、Unicorn 或 iOSStore 代码并入现有 MIT / APSL-2.0 仓库。移植包不含苹果二进制和授权文件，首次运行时从 Apple 官方 CDN 拉取组件并核对固定摘要。
- 合成 Mac 身份会触发 Apple 的陌生 Mac 登录提醒，账号存在风控边界；不将真实 Apple ID、密码、验证码或授权文件写入仓库、日志和诊断导出。
- 已知能力边界沿用上游：第三方应用「通过 Apple 登录」、Apple Music、iCloud 云盘不可用；加密应用没有同账号 FairPlay 授权时可以安装但无法启动；Apple 服务或恢复包链接变化会导致组件失效，需要更新固定摘要与适配。
- APNs 推送不在本阶段范围，待 iAuth 或 iDroid 侧具备可用方案后再单独设计。

## 6. 实施拆分与验收

| 阶段 | 交付 | 验收 |
| --- | --- | --- |
| M1 独立仓库与移植构建 | 独立 GPL-3.0-or-later 仓库或 fork；调整路径、守护进程清单、Filter 与 23G90 私有接口；构建 `.deb` 与导入应用 | 宿主构建通过；`.deb` 元数据、依赖、文件清单与校验值固定；不含苹果二进制与授权文件；组件自测通过 |
| M2 主仓无根环境适配 | tweak loader 注入目标、Filter 语义与硬排除例外；守护进程受控重启；K90 控制 Apple 账户页与安装服务；宿主回归测试 | 宿主测试覆盖默认关闭、插件门控、安全模式、下载失败/取消/校验、服务启停与卸载；主仓不含 GPL 代码；`python3 tools/check-docs.py` 通过 |
| M3 真机验收 | K90 iOS 26.6.2 完整流程 | Irisin Rootless 与 ElleKit 安装；插件注入开启；兼容包安装与三个服务运行；Apple ID 与 2FA 登录、首次 iCloud 下载校验与本地缓存；App Store 未付费与已购应用下载安装；只支持 iPhone 的应用走 Configurator；导入 `.fpauth` 与 16 字节 credential 后加密应用可启动；重启保持状态；退出登录、清除授权、关闭服务与卸载后无残留 |

真机验收需要用户本人在 K90 上输入 Apple ID 密码与验证码，不采集或转发凭据。验收记录写入进度或实测文档并附脱敏日志。

## 7. 风险与开放项

- Apple 官方 macOS 26A434 恢复包、固定 SHA-256、`setup.icloud.com` 与 `albert.apple.com` 行为变化会使 nacd 或商店通道失效，需要重新提取与重新验证。
- iOS 26.6.2 与上游 27.2.1 的私有类、选择器和进程行为差异是移植主要工作量，升级 iOS 版本时需要重新适配和回归。
- 当前用户流程需要 Rootless 布局、开启插件注入并逐个启用三个后台服务，步骤较多；K90 控制可以合并状态与引导，但无根环境与插件开关保持默认关闭。
- 独立仓库名称、包标识符与发布资产名在开工时确定。包标识符不使用 `dev.idroid.ext.appleauth`，避免与上游 iDroid 包冲突；是否向上游回馈 K90 适配另行评估，不作为本阶段依赖。

## 8. 参考

- [tiann/iauth](https://github.com/tiann/iauth) 与 [架构说明](https://github.com/tiann/iauth/blob/main/docs/architecture.md)、[兼容机制与边界](https://github.com/tiann/iauth/blob/main/docs/compatibility.md)
- [iAuth 使用说明](https://iauth.cc/zh/)
- [FairPlay 与 App Store 可行性及第三方仓库调研](../analysis/2026-11-27-fairplay-appstore-feasibility.md)
- [NX789J 零虚拟机 Apple 服务、APNs 与原厂运行环境对齐方案分析](../analysis/2026-12-27-nx789j-zero-vm-apple-services-review.md)
- [「K90 控制」可选无根越狱、插件注入与设置扩展设计](2026-12-27-control-app-rootless-and-settings-expansion.md)
- [K90 控制使用指南](../k90-control.md)
