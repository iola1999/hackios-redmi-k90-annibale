# REDMI K90 v0.3.12 发布说明

| 版本号 | 更新日期 |
|---|---|
| `v0.3.12` | 2026-12-30 |

## 1. 本版进展

**新增 Apple 账户、iCloud 与 App Store 支持（Rootless）。** 「K90 控制」新增「Apple 账户与 App Store」页面，可下载、校验、安装、更新兼容包，管理 Anisette、NAC、FairPlay 三个后台服务，以及导入或清除 FairPlay 授权。兼容包 `0.7.0-k90.2` 来自独立的 iAuth K90 移植仓库，只支持 Rootless（`/var/jb`），不能使用 RootHide，需要安装 ElleKit 并开启插件注入。

登录 Apple 账户后可使用设置、iCloud 与 App Store，下载安装未付费或已购买的通用应用；加密应用使用本人账号的 FairPlay 授权在下载阶段完成明文转换。APNs 推送、第三方应用「通过 Apple 登录」、Apple Music 与 iCloud 云盘不包含在本版内。完整步骤见[Apple 账户、iCloud 与 App Store 使用指南](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.12/docs/apple-account-guide.md)。

- **修复早期守护进程注入。** `tools/k90auto/package.py` 重新生成 `etc/inject.conf` 时保留固定守护进程注入 clause，akd、accountsd、appleaccountd、cdpd、cloudd、apsd、identityservicesd、installd、appstored、storekitd、amsaccountsd、itunesstored、amsengagementd、jetpackassetd 等 19 个目标在首次 exec 时加载 AuthCompat。
- **启动等待与会话保持。** `AuthCompat 0.7.0-k90.2` 在开机 240 秒窗口内对已启用的 `anisetted`/`nacd` 连接失败每 250 ms 重试，最长等待 150 秒，避免本地服务尚未就绪时拒绝账号续签；`annibale-settingsd` 也将 jb 守护进程启动提前到设置应用之前。自然重启验证中，本地服务就绪后认证与商店请求继续完成，`anisette HTTP ... failed` 计数为 0。

**设备信息、自定义序列号与容量显示。** 「K90 控制」的「设备信息与关于」新增「自定义序列号」入口，可设置整机、主板、电池、前后摄像头、显示屏、红外、点阵、快门序列号以及 Wi-Fi、蓝牙、蜂窝地址和正背面颜色代码，支持逐项保存、逐项重置和全部重置，重启后生效；修改的是系统报告与页面显示的信息，不改变硬件真实标识。loader 补齐 iPhone 17 的公开机型字段 `MG744`、`CH/A`、`A3521`，并支持从 NVRAM 覆盖整机/主板序列号、Wi-Fi MAC 和蓝牙 MAC。注入库 `libannibale-hwinfo` 支持组件序列号、蜂窝地址键 `EthernetMacAddress` 和颜色代码覆盖，修复覆盖项数量上限截断末尾字段的问题；设备信息的存储容量按实际文件系统分区动态判断，不再固定显示 128 GB。

**首次安装 Rootless 默认与 OwnGoal 进度。** Irisin 首次安装默认选择 Rootless（仍可在界面选择其他布局）；OwnGoal 基础包安装显示步骤与已用时进度，减少长时间等待时的疑惑。Apple 账户与 App Store 是可选扩展，不随固件预装，也不要求普通用户登录 Apple 账户。

## 2. Apple 账户与 App Store 使用指引

1. **准备 Rootless 环境。** 打开「K90 控制」→「无根环境与插件管理」，确认布局为 Rootless；在 Irisin 或 Sileo 中安装 ElleKit 1.2；在「Apple 账户与 App Store」安装兼容包 `0.7.0-k90.2`，启用 Anisette、NAC、FairPlay 三个后台服务并打开「插件注入」，按提示重启。当前若是 RootHide，需要先备份并清除原环境，再安装 Rootless、ElleKit 和兼容包。
2. **导入 FairPlay 授权。** 只登录账号和下载未加密内容不需要授权；运行加密的 App Store 应用前，在登录同一 Apple ID 的 Apple 芯片 Mac 上导出 `.fpauth`，或从已越狱 iPhone 导出 16 字节 credential，再在「K90 控制」的「FairPlay 授权」导入。授权文件是账号级机密，不要分享或上传。步骤见[指南第 5 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.12/docs/apple-account-guide.md#5-打开加密的-app-store-应用)。
3. **登录与下载。** 在系统「设置」登录 Apple 账户并完成双重认证，再打开 App Store 按提示单独登录一次；点「获取」或下载图标，需要密码时输入当前 Apple ID 密码。免费应用也可能要求密码确认，App Store 刷新几次后继续等待即可。

操作中可能遇到的情况：

| 现象 | 原因与处理 |
|---|---|
| 重启后登录或 App Store 认证失败 | 开机后本地 Anisette/NAC 服务可能需要约 1–2 分钟就绪，早期请求会自动等待。等待后台服务显示运行中后再登录；不要连续重试。 |
| 密码框显示「输入 `[?]` 的密码」 | App Store 进程在登录前已启动时账号显示名可能为空。输入当前 Apple ID 密码即可完成认证；仍不放心可先关闭 App Store，在设置登录成功后重新打开。 |
| 点获取后转圈 2–3 分钟才开始下载 | FairPlay 服务在后台下载完整原包并转换为明文，App Store 界面没有对应进度。保持网络并留在页面，不要重启或强制退出；转换完成后安装很快，常可直接打开。 |
| 输入密码后报 `Authentication Failed` 或 HTTP 429 | 短时间内反复触发认证会被 Apple 暂时限流。停止重试，等待一段时间后再只尝试一次，避免连续点按。 |
| 应用安装完成但启动立即闪退 | 应用可能是在 FairPlay 转换未完成、未导入授权或中途重启时留下的加密包。确认三个服务运行、已导入授权且 FairPlay 可用，删除应用后重新下载并等转换完成再打开。 |
| App Store 刷新多次或重复要求密码 | 购买确认、账号认证与 FairPlay 准备可能分步完成，属于正常流程；等待按钮或下载进度稳定，不要反复切换账号。 |

账号与设备限制：兼容包只支持 Rootless，不能使用 RootHide；不支持 APNs 远程推送、第三方应用「通过 Apple 登录」、Apple Music 或 iCloud 云盘；Apple Pay、iCloud 高级数据保护等依赖 SE 硬件的能力不可用。使用本人 Apple 账户和本人已购买或允许获取的应用；合成 Mac 身份可能触发 Apple 的陌生设备提醒。完整限制、退出与卸载方法见[使用指南](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.12/docs/apple-account-guide.md)。

## 3. 已知问题与验证范围

- 开机后 `annibale-settingsd` 的早期文件操作仍可能出现 15–29 秒等待，本地 jb 守护进程约在开机 85–100 秒后就绪；根因调查与后续采样计划见 [issue #102](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/102)。当前 `AuthCompat 0.7.0-k90.2` 会在本地服务就绪前等待；这不影响就绪后的登录和下载，但开机后首次认证可能比预期慢。
- Apple Auth 兼容包为独立 GPL 扩展，依赖 Apple 在线服务与本地 FairPlay 授权；Apple 调整服务、恢复包链接或组件版本后可能需要更新兼容包。加密 App Store 应用的运行依赖本人账号的 FairPlay 授权，安装后若未完成明文转换仍可能在启动时失败，按第 2 节重新下载处理。
- 设备信息覆盖和自定义序列号在开发轮临时启动中验证了部分字段；自定义值只改变系统显示与报告，不改变硬件真实标识。本版发布镜像的离线组装与构建校验见发布记录；Apple 账户、iCloud、App Store 下载与安装已在本机验证 QQ、抖音可下载安装并正常打开，APNs 及相关限制未包含。

## 4. 安装与升级

- **新安装。** 首次安装会调整分区并写入引导镜像，请先备份数据，按[体验说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.12/docs/user-guide.md)完成固件准备、合成、临时启动检查、分区与刷入。需要使用 Apple ID、iCloud 或 App Store 时，安装完成后按[使用指南](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.12/docs/apple-account-guide.md)在 K90 控制中安装兼容包并开启 Rootless、ElleKit、插件注入和三个后台服务；RootHide 布局不能安装 Apple Auth 兼容包。
- **从 `v0.3.11` 及更早 `v0.3.x` 升级。** 本版为修订号更新。复用同一台手机的固件、Wi-Fi 出厂地址和含 `kernelcache.macho` 的 `ipsw/` 目录，按[体验说明第 6 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.12/docs/user-guide.md#6-合成引导镜像)重新合成引导镜像，再按[第 10 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.12/docs/user-guide.md#10-刷入引导镜像)刷入 `boot-ios.img`。不需要重新分区、重写系统盘或清空数据卷；Rootless 环境、软件包、已登录的 Apple 账户、已安装兼容包和已导入的 FairPlay 授权都保留。
- **RootHide 用户。** 若此前使用 RootHide 且想使用 Apple ID 或 App Store，必须先备份并清除 RootHide，再安装 Rootless、ElleKit 和兼容包。普通 RootHide 用户不使用该功能时无需切换布局。
- **升级后的兼容包。** 刷入本版后，「K90 控制」和固件内置组件随镜像更新；打开「Apple 账户与 App Store」，如页面提示更新兼容包，下载安装 `0.7.0-k90.2` 并按提示重启即可。已登录的 Apple 账户和已导入的 FairPlay 授权无需重新导入；若清除过无根环境或更换 Apple ID，则需重新登录并导入对应授权。
- **后续版本。** 后续 `v0.3.x` 修订版默认同样只需重新合成并刷入引导镜像，分区、系统盘、数据盘和兼容包状态保留。只有发布说明明确要求时，才需要迁移数据卷、调整分区或重写系统盘。已由 `v0.3.6` 或更高版本挂载的数据卷，请勿降级到 `v0.3.5` 或更早版本。
- **兼容包与固件分开更新。** 仅更新 Apple Auth 兼容包时在 K90 控制中下载安装，不需要重新刷机；需要新内核、loader 或控制应用功能时，再刷对应引导镜像。

## 5. 源码

- [主仓差异（v0.3.11..v0.3.12）](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.11...v0.3.12)
- [内核差异（v0.3.11..v0.3.12）](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.11...v0.3.12)
- [用户态差异（v0.3.11..v0.3.12）](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.11...v0.3.12)
- [Apple 账户、iCloud 与 App Store 使用指南](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.12/docs/apple-account-guide.md)
- [K90 控制使用指南](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.12/docs/k90-control.md)
- [iAuth K90 移植仓库](https://github.com/iola1999/hackios-redmi-k90-iauth)
