# Apple 账户、iCloud 与 App Store 使用指南（K90）

本指南适用于 REDMI K90（annibale）上的 HackiOS（iOS 26.6.2）。通过「K90 控制」安装 Apple Auth 兼容包后，可在设备上登录 Apple 账户和 iCloud、浏览并从 App Store 下载安装未付费或已购买的通用应用；要运行加密的 App Store 应用，还需要导入你自己账号的 FairPlay 授权文件。该兼容包来自开源项目 iAuth 的 K90 移植版，属于可选扩展，使用前请阅读文末的限制与风险。

**布局要求：必须使用 Rootless 布局（`/var/jb`），不能使用 RootHide。** 兼容包只提供 Rootless 版本，K90 控制的页面也会拒绝在非 Rootless 环境中安装。RootHide 与 Rootless 使用不同的包架构和目录前缀，不能在原环境内直接切换；若当前是 RootHide，请先备份并清除原无根环境，再选择 Rootless 重新安装软件包。

## 1. 准备

- 使用带「Apple 账户与 App Store」入口的 K90 控制与固件版本。Apple Auth 兼容包不随固件预装，由控制应用在用户确认后从固定 GitHub Release 下载安装。
- 手机已连接可访问 Apple 服务与 GitHub Release 的网络。首次 iCloud 登录时，`nacd` 会从 Apple 官方 CDN 下载约 55 MB 的 macOS `AppleAccount` 组件，只下载一次并缓存在本机。
- 准备 Apple ID 邮箱、密码和双重认证设备。登录用户名建议使用邮箱地址；使用手机号作为用户名可能失败。
- 只有运行加密 App Store 应用时才需要准备 FairPlay 授权文件：从登录同一 Apple ID 的 Apple 芯片 Mac 导出 `.fpauth`，或从已越狱的 iPhone 导出 16 字节 credential。授权文件是账号级机密，不要分享或上传。

## 2. 开启无根环境与插件注入

1. 打开「K90 控制」→「无根环境与插件管理」，开启无根环境。首次安装 Irisin 时选择 Rootless，当前版本已默认选择 Rootless。按界面提示重启，让无根环境生效。
2. 在 Irisin 或 Sileo 中安装 ElleKit 1.2。Rootless 默认软件源已经配置 ElleKit；安装时出现 `ellekit/loader` 的错误提示不影响 K90 使用固件自带的注入加载方式，可继续完成。
3. 安装完本指南第 3 节的兼容包后，回到同一页面打开「插件注入」开关并按提示重启手机，让系统守护进程加载兼容层。插件注入是独立于无根环境的开关，首次开启需要二次确认。
4. 如果当前环境是 RootHide，不能直接安装本兼容包；请按开头的布局要求备份并清除原环境，再重新安装 Rootless 环境、ElleKit 和兼容包。
5. 首次安装 OwnGoal 基础包会逐文件解包，可能需要数分钟；页面会显示进度与已用时，期间请留在页面等待，不要退出、重启或反复点击重试。

## 3. 安装 Apple 账户兼容包

1. 打开「K90 控制」→「Apple 账户与 App Store」，在「当前状态」确认「无根环境」已就绪、「ElleKit」已就绪、「插件注入」已开启。
2. 在「兼容包」一栏点「下载并安装兼容包」。控制应用从固定发布地址下载 `.deb`，校验文件大小与 SHA-256 后安装到无根环境；完成后会提示已安装及版本号。
3. 在「后台服务」中启用三个服务：Anisette 认证服务（`idroid-anisetted`）、NAC 签名服务（`idroid-nacd`）和 FairPlay 解密服务（`idroid-fairplayd`）。三行都应显示「运行中」。
4. 若服务显示「未发现服务」，先确认兼容包已安装、无根环境已启用，再点右上角刷新。若「插件注入」显示已开启但尚未生效，重启手机后重新进入本页确认。
5. 以后更新兼容包时重复第 2 步，页面会显示「更新兼容包」或「重新安装兼容包」。

## 4. 登录 Apple 账户与使用 App Store

- 打开系统「设置」→「登录 iPhone」，输入 Apple ID 邮箱、密码和双重认证验证码。首次登录 iCloud 时等待 `nacd` 下载账户组件；网络较慢时请保持页面和网络连接，后续登录使用本地缓存。
- 设置中登录成功不会自动让 App Store 处于登录状态；打开 App Store 后按提示单独登录一次。搜索应用并点「获取」或下载图标，按提示输入 Apple ID 密码。未付费应用和已购买应用都可以下载和安装。
- 只支持 iPhone 的应用会自动切换到 Apple Configurator 下载通道；如果系统要求输入 6 位验证码，按提示完成。
- Apple 的付款确认、购买密码或家庭共享提示按系统正常流程处理。本方案不绕过付款、购买校验或应用内购买。
- 退出登录时打开「设置」→「Apple 账户」→「退出登录」，按系统提示完成。

## 5. 打开加密的 App Store 应用

App Store 应用即使下载时没有传输加密包装，内部 Mach-O 仍可能带 FairPlay 加密。只登录 Apple ID 和下载应用时可以安装应用；启动加密应用需要导入与下载该应用相同 Apple ID 的 FairPlay 授权。

1. 在登录同一 Apple ID 的 Apple 芯片 Mac 上，从 Mac App Store 安装至少一个 iPhone 或 iPad 应用，然后使用 `WindySha/iOSStore` 的 `ipadownload-fpauth` 或 `ipatool-rs fairplay-export-auth` 导出 `.fpauth` 文件；也可以在已越狱的 iPhone 上使用 `ipadecrypt` 导出 16 字节 credential 文件。
2. 把授权文件传到 K90 的「文件」App 可访问的位置，例如「我的 iPhone」或下载目录。可以通过隔空投送、Safari 下载或文件共享传入；iCloud 云盘不可用。
3. 在「K90 控制」→「Apple 账户与 App Store」的「FairPlay 授权」中确认「FairPlay 服务」显示运行中、「解密可用性」显示可用；点「导入 FairPlay 授权文件」，在文件选择器中选择 `.fpauth` 或 16 字节 credential 文件。
4. 导入成功后「授权文件」显示「已导入」。之后重新下载或重装目标应用：在导入授权前已经安装的加密应用不会被自动处理，需要重新从 App Store 下载或重装，再启动。
5. 不再需要授权时，点「清除 FairPlay 授权」。这会删除已导入的授权文件、设备凭据和尚未完成的解密临时文件，已安装的应用不受影响。

## 6. 退出、停用与卸载

1. 先在系统「设置」中退出 Apple 账户，再在「FairPlay 授权」中点「清除 FairPlay 授权」。
2. 回到「Apple 账户与 App Store」的「后台服务」，关闭 Anisette 认证服务、NAC 签名服务和 FairPlay 解密服务。
3. 如果不再使用插件，在「无根环境与插件管理」中关闭「插件注入」。
4. 点「卸载兼容包」，页面会停止相关后台服务并移除兼容包文件。无根环境、插件开关和已导入的授权会保留，因此建议先完成第 1 步。
5. 若还要停用或彻底清除无根环境，在「无根环境与插件管理」中操作。彻底清除会永久删除受管软件包、配置和下载文件，操作前请先备份需要保留的数据。

## 7. 常见问题

- **安装或登录后没有任何变化**：确认「当前状态」中无根环境、ElleKit、插件注入、兼容包四项都正常；插件注入开启后必须重启手机，让系统守护进程加载兼容层；确认三个后台服务都在运行。
- **首次登录 iCloud 较慢或失败**：首次需要从 Apple 官方 CDN 下载约 55 MB 的 macOS `AppleAccount` 组件；保持网络连接并等待。仍失败时可重启 `nacd` 服务后重试，日志在无根环境的 `/var/jb/tmp/nacd.log`。
- **App Store 登录失败、提示 Authentication Failed 或 HTTP 429**：短时间反复登录会触发 Apple 限流。停止继续尝试，等待一段时间后只重试一次；确认设置中已登录正确的 Apple ID，并有可用网络。若 App Store 仍停在登录页，属于尚未单独完成 App Store 登录。
- **App Store 第一次点获取失败**：按系统提示重试或重新打开 App Store；确认已登录正确的 Apple ID，并有可用网络。
- **只支持 iPhone 的应用**：系统会自动切换 Apple Configurator 下载；要求 6 位验证码时按提示输入。
- **加密应用可以安装但无法启动**：确认已导入与下载应用相同 Apple ID 的 FairPlay 授权，且「FairPlay 服务」运行中、「解密可用性」显示可用；导入授权前安装的应用需要重新下载或重装。
- **出现陌生的 Mac 登录提醒**：iAuth 使用合成的 Mac 身份完成账户服务签名，Apple 可能把它显示为新的 Mac 设备。请确认提醒来自你本人刚刚的登录操作，不要批准来源不明的请求。
- **需要排查服务**：运行日志位于无根环境的 `/var/jb/tmp/`，包括 `anisetted.log`、`nacd.log`、`fairplayd.log` 和 `auth-compat.log`。日志会轮转，不记录邮箱、密码、Cookie 或授权密钥；分享前仍请检查并脱敏。

## 8. 限制与风险

- 本功能依赖开源项目 iAuth 的 K90 移植包和 Apple 在线服务，不是 Apple 官方功能。Apple 调整服务、恢复包链接或组件版本后可能需要更新兼容包。
- 本阶段不包含 APNs 远程推送；第三方应用「通过 Apple 登录」、Apple Music、iCloud 云盘不可用。设备没有 SE 硬件，Apple Pay、iCloud 高级数据保护等依赖硬件密钥的能力不可用。
- 兼容包只支持 Rootless 布局（`/var/jb`），不能使用 RootHide；非 Rootless 环境会被控制页面拒绝安装。
- 合成 Mac 身份会出现在 Apple 账户的设备记录中，并可能触发陌生设备登录提醒；账号存在风控边界，请使用本人 Apple 账户和本人已购买或允许获取的应用。
- `.fpauth` 和 16 字节 credential 属于账号级机密，只在本机导入和保存，不要分享、提交到仓库或写入诊断日志；使用完毕后可立即清除授权。

## 9. 参考与上游指引

- [iAuth 中文说明](https://iauth.cc/zh/) 与 [iAuth 仓库](https://github.com/tiann/iauth)：上游项目面向 iDroid，可参考 Apple 账户、iCloud、App Store 和 FairPlay 授权的概念说明、授权文件导出方式及已知功能限制。
- 上游安装步骤、RootHide 布局、包名 `dev.idroid.ext.appleauth` 和 `iauth.cc` 软件源不适用于 K90；请按本指南通过「K90 控制」安装和配置，不要在 K90 的 Irisin 或 Sileo 中添加 `https://iauth.cc/` 源或安装上游 iDroid 包。
