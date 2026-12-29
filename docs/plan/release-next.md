# REDMI K90 v0.3.13 发布说明

| 版本号 | 更新日期 |
|---|---|
| `v0.3.13` | 2026-12-30 |

## 1. 本版进展

本版修复 Apple Auth 兼容包在 K90 上的后台续签循环。`0.7.0-k90.2` 的 `accountsd` 续签钩子只缓存成功续签 60 秒；K90 保留了原版 `com.apple.icloud.fmflocatord`，该进程持续发起续签请求，导致 `accountsd` 约每 60–75 秒完成一次完整 Apple 账户登录（实测 31 分钟 30 次），约半小时后系统弹出「Apple 账户验证」要求到设置中输入密码。

[iAuth 上游](https://github.com/tiann/iauth)同样存在 60 秒缓存和 `fmflocatord` 不在 Find My 屏蔽列表内的代码；iDroid 通过 [`fwprep` PR #4768](https://github.com/tiann/iDroid/pull/4768) 禁用了 `com.apple.icloud.fmflocatord`。K90 的 `AuthCompat 0.7.0-k90.3` 将 `fmflocatord` 纳入续签屏蔽，把成功续签缓存延长到 6 小时，并在缓存窗口内统一返回续签成功，避免后台客户端收到 `Rejected` 后反复重试；同时为 iOS 26 的 `ACDKeychainManager` 更新选择器增加实例方法回退，减少启动日志中的 hook 不可用提示。

「K90 控制」不再在应用包内写死兼容包版本：每次进入或刷新「Apple 账户与 App Store」时，从 iAuth 最新 GitHub Release 读取 `appleauth.json`，校验版本、发布地址、文件名、大小和 SHA-256 后下载，并把清单暂存给 `annibale-bootstrap` 校验安装。当前最新为 `0.7.0-k90.3`；后续 iAuth 发布新版本时只需在页面刷新更新，不需要更新控制应用。本版沿用 iOS 26.6.2（23G90），为修订号更新。

## 2. Apple 账户与 App Store 使用指引与常见情况

1. **Rootless 环境。** 在「K90 控制」→「无根环境与插件管理」使用 Rootless 布局（不能使用 RootHide），安装 ElleKit 1.2，并在「Apple 账户与 App Store」安装兼容包（页面读取当前最新发布，现为 `0.7.0-k90.3`）。打开插件注入并按提示重启；首次安装若选中 OwnGoal，等待逐文件解包完成。
2. **登录与授权。** 在「设置」登录 Apple 账户并完成双重认证，再打开 App Store 单独登录。只下载应用不需要 FairPlay 授权；运行加密应用前，在「FairPlay 授权」导入与下载应用同一 Apple ID 的 `.fpauth` 或 16 字节 credential。完整步骤见[使用指南](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.13/docs/apple-account-guide.md)。
3. **重启后的等待。** 本地 Anisette/NAC 服务可能需要约 1–2 分钟就绪，早期认证请求会自动等待；等待三项后台服务运行中后再操作，避免连续重试。
4. **密码框显示 `[?]`。** 这是 App Store 在登录前启动时账号显示名未刷新；输入当前 Apple ID 密码即可，必要时先关闭 App Store，在设置登录成功后重新打开。
5. **点获取后转圈 2–3 分钟。** FairPlay 服务正在后台下载原包并做明文转换，App Store 没有进度显示；保持网络，不要重启或强制退出。转换完成（日志出现 `READY ... plaintext_verified=1`）后安装很快，常可直接打开。
6. **`Authentication Failed` / HTTP 429。** 连续触发认证会被 Apple 暂时限流；停止重试，等待冷却后只试一次。若出现「Apple 账户验证」弹窗，先点「以后」；需要恢复账号服务时再输入一次密码，不要连续输入。
7. **安装后启动立即闪退。** 通常是 FairPlay 转换被重启、断网打断，或未导入授权、在导入授权前安装的加密包。确认授权可用后删除应用，重新下载并等转换完成再打开。
8. **App Store 刷新多次或要求密码。** 免费应用也可能需要密码确认，认证、购买确认和下载准备分步完成；等待当前步骤完成，不要反复切换账号或点按。

Apple 账户与 App Store 为可选扩展，不随固件预装；APNs 推送、第三方应用「通过 Apple 登录」、Apple Music、iCloud 云盘及依赖 SE 硬件的 Apple Pay 等能力不包含在本版内。

## 3. 已知问题与验证范围

- `AuthCompat 0.7.0-k90.3` 已通过宿主包测试（`tests/test_k90_package.py`、`test-control-appleauth.py`）；按本轮要求未在真机上复验续签修复，发布镜像仅完成构建、离线合成和入口校验。若更新后仍出现 Apple 账户验证提示，请保留 `auth-compat.log` 并反馈。
- 开机后 `annibale-settingsd` 的早期文件操作仍可能出现 15–29 秒等待，本地 jb 守护进程约在开机 85–100 秒后就绪；根因调查见 [issue #102](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/102)。当前兼容包会等待本地服务就绪，不阻止就绪后的登录和下载。
- 加密 App Store 应用的运行依赖本人账号的 FairPlay 授权；安装后未完成明文转换仍可能启动失败，按第 2 节重新下载处理。

## 4. 安装与升级

- **新安装。** 按[体验说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.13/docs/user-guide.md)完成分区、合成和刷入，再按[使用指南](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.13/docs/apple-account-guide.md)安装 Rootless、ElleKit 和兼容包 `0.7.0-k90.3`。
- **从 `v0.3.12` 及更早 `v0.3.x` 升级。** 本版为修订号更新，只需复用固件、Wi-Fi 出厂地址和 `ipsw/` 重新合成并刷入 `boot-ios.img`；不需要重新分区、重写系统盘或清空数据卷。Rootless 环境、软件包、Apple 账户登录状态、兼容包和已导入的 FairPlay 授权均保留。
- **更新兼容包。** 刷入本版后内置「K90 控制」随镜像更新；打开「Apple 账户与 App Store」，页面会读取最新发布清单，如提示更新兼容包，安装当前最新版 `0.7.0-k90.3` 并按提示重启。已导入的 FairPlay 授权无需重新导入；`v0.3.12` 内置控制应用只识别 `0.7.0-k90.2`，因此需要刷入本版更新控制应用后才能在页面中获取最新版。之后再发布 iAuth 新包时无需更新控制应用，刷新页面即可。
- **后续版本与旧格式边界。** 后续 `v0.3.x` 修订版默认同样只需刷引导镜像，兼容包在 K90 控制内独立更新；只有发布说明明确要求时才需调整分区、系统盘或数据卷。已由 `v0.3.6` 或更高版本挂载的数据卷，请勿降级到 `v0.3.5` 或更早版本。

## 5. 源码与记录

- [主仓差异（v0.3.12..v0.3.13）](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.12...v0.3.13)
- [用户态差异（v0.3.12..v0.3.13）](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.12...v0.3.13)
- [iAuth K90 兼容包 0.7.0-k90.3](https://github.com/iola1999/hackios-redmi-k90-iauth/releases/tag/v0.7.0-k90.3)
- [Apple 账户、iCloud 与 App Store 使用指南](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.13/docs/apple-account-guide.md)
