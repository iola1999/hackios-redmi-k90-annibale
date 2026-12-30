# 标题：实验性外置扩展反馈：在 K90 hackios v0.3.3 / v0.3.4 上实现 App Store 登录下载 + 安装后 FairPlay 离线解密（非原生 FairPlay）

## 背景

我参考 nx789j 的公开方法论，在 REDMI K90（annibale / SM8750，hackios iOS 26.6.2）上自行验证了一套**外置、实验性**方案，使 App Store 可以登录、下载本人 Apple ID 已购买/免费应用，并在安装后通过用户态 `fpdec` 对 FairPlay 加密的 Mach-O 页面做离线解密，应用可直接启动；重启后配置仍然有效。

我了解项目 README 和 `docs/analysis/2026-11-27-fairplay-appstore-feasibility.md` 已明确：K90 缺少硬件密钥根，原生 `FairPlayIOKit` / `fairplayd.H2` / `FairPlayed` 与原生 App Store 不列入项目目标。因此本帖不是主张原生 FairPlay，而是询问是否接受/如何接收这份外置扩展材料。

## 已验证内容

- 基于项目 v0.3.3 镜像和 v0.3.4 release 分别制作并启动验证通过（只刷 iOS 所在槽位，未清 `/private/var` 数据卷）。
- App Store 登录、点击获取、下载安装正常。
- 新下载应用首次打开前由 `fpdec --scan-installed --offline-decrypt --no-resign` 完成离线解密，可正常启动；已测试多个第三方应用。
- 重启后 Anisette、SAPD、FairPlay 注入与周期解密任务仍生效。
- v0.3.4 升级时保留项目新增的 `orientd`、`keybagd`、`mediaplaybackd/replayd` 等改动，并合并自定义注入与 LaunchDaemon。

## 方案概要（四层）

1. **本地 Anisette**：`redwood_anisetted` 监听本地提供 Anisette 数据，`redwood_bio_ctl` 写入触发地址并按需拉起；`sapd` 提供辅助守护。
2. **Store/账号注入**：`libatap.dylib`、`libstoretap.dylib`、`redwood26_store.dylib` 注入 App Store `appstored`、`akd`、`accountsd`、`storekitd`、`itunesstored`、`installd`、`installcoordinationd` 等进程，让请求携带本地生成的 AMD/MD 签名并适配 Variant B 下载/SINF。
3. **FairPlay 购买校验**：`libbuysolve.dylib` 注入 `appstored`，`libredwood26_fp.dylib` 注入 `installd` / `installcoordinationd` / `fileproviderd`。
4. **安装后离线解密**：数据盘 `/private/var/fpdec/fpdec` 由 `com.annabale.fpdecperiodic.plist` 每 20 秒执行 `--scan-installed --offline-decrypt --no-resign`，使用用户本人 Apple ID 对应的 16 字节 FairPlay 凭证解密应用二进制。

## 边界与安全说明

- 不实现、不模拟硬件 FairPlay；不修改内核 `FairPlayIOKit` / `fairplayd`。
- 凭据由用户本人在本人设备/本人 Apple ID 授权流程中获取，只保存在本机 `/private/var/hakios/fairplay/`；不随代码分发。
- 仅适用于本人购买或允许再分发的应用；不提供、不分发任何 Apple 系统文件、固件、预构建镜像或第三方二进制。
- 刷写范围仅限项目文档规定的 iOS 引导槽位；不触碰 Android `boot_a`、`vendor_boot`、GPT、LUN5/modemnv/persist，不清数据卷。

## 可提供的材料

- 架构与验证文档（脱敏）
- `etc/inject.conf` 最小追加行
- 自定义 LaunchDaemon plist 模板
- v0.3.4 合并说明与验证清单
- 如维护者接受，可在确认第三方组件许可证与源码来源后，再整理源码 patch / 构建脚本

## 想请教维护者

1. 项目是否接受这类“外置、opt-in、非原生 FairPlay”的文档、脚本或 companion 仓库链接？
2. 如果接受文档，放在 `docs/analysis/` 还是单独讨论区更合适？
3. 如果接受 PR，是否要求所有组件源码可复现构建、禁止附带任何二进制？对第三方许可证有什么具体要求？

我可以按维护者指定的形式整理提交，不会提交成品镜像或个人凭据。