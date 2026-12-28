# REDMI K90 v0.3.11 发布说明

| 版本号 | 更新日期 |
|---|---|
| `v0.3.11` | 2026-12-29 |

## 1. 本版进展

**完整适配 Irisin RootHide 原生契约，跑通 OwnGoal 基础包安装。** `v0.3.10` 将 RootHide 目录放在 `/private/var/annibale-jb/procursus` 且缺少 `.jbroot` 符号链接，导致 `dash`、`roothideinit.dylib` 与 `irisin-install` 无法按 RootHide 模式工作。

本版将受管 RootHide 目录迁移至 `/private/var/containers/Bundle/Application/.jbroot-<16HEX>`（符合 `is_jbroot_name` 异或校验规则并保留 `.annibale-bootstrap` 归属校验），自动维护 `.jbroot` 符号链接（含 `usr/libexec/sudo`、`usr/lib/pam`、`Applications/*.app` 等嵌套 Mach-O 目录）、`rootfs`/`dev`/`var/tmp`、`pwd_mkdb` 账户库与 `ssh-keygen -A` 主机密钥；`WIPE_JB` 仅删除受管目录且兼容清除 `v0.3.10` 遗留在 `procursus` 下的旧 RootHide 目录。

**内核 `MiniAMFI` 适配 RootHide 与 `ldid` 平台工具。** `kern_minimac.c` 为校验通过的 `.jbroot-<16HEX>` 路径及声明 `platform-application` 的 `ldid` 签名程序（例如 `com.icli.icli`）授予 `CS_PLATFORM_BINARY`，保持第三方 UUID 应用容器的非平台策略不变，解决 `wiki.qaq.fila.postinst` 调用 `icli svc load` 报 `launchd status 154` 的问题。K90 实测完成 `INSTALL_IRISIN_ROOTHIDE`、`INSTALL_OWNGOAL`（`owngoal-bootstrap-vphone 1.2.0`、`irisin-install exit 0`）、`id`/`jbroot`/`jbrand`/`sudo` 与 `WIPE_JB`（`OK wiped=1`）全流程验收。

**「K90 控制」1.4（5）支持英文与简体中文界面。** 为应用补齐 `en.lproj` 与 `zh-Hans.lproj` 本地化资源（697 项文案静态与运行时校验通过），系统切换为英文或中文时随首选语言显示对应界面，升级固件后自动更新至 `1.4 (5)`。

**收敛原生 USB 120 秒启动守卫策略。** loader 向内核传入开发版标识位，120 秒枚举守卫仅在开发版或预发布版 loader 且未设置锁屏密码时生效；正式版（`vMAJOR.MINOR.PATCH`）或开启锁屏密码（BFU）后不再触发超时自动重启回退 Fastboot。

## 2. 已知问题与验证范围

- 若此前在 `v0.3.10` 上尝试安装过 RootHide 并留下未完成的旧目录，升级到 `v0.3.11` 后先在「K90 控制 → 无根环境与插件管理」点击「彻底清除无根环境」，再重新安装 Irisin RootHide 与 OwnGoal 基础包。
- 在「触控 ID 与密码」详情页关闭密码时，当前会先弹出全屏密码验证再弹出底部「输入当前密码」，两次输入后可正常关闭（追踪编号 S40）。

## 3. 安装与升级

沿用 iOS 26.6.2（23G90）。本版为修订号更新，升级保留原分区、系统盘和数据卷。

- 首次安装会调整分区。请先备份个人数据，再按[安装说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.11/docs/user-guide.md)准备固件、校验镜像并检查临时启动。临时启动异常时先停止，保留原分区。
- 从 `v0.3.7`～`v0.3.10` 升级时，可复用同一台手机的固件、Wi-Fi 出厂地址和含 `kernelcache.macho` 的 `ipsw/` 目录。保留可启动的旧引导镜像，按[第 6 步](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.11/docs/user-guide.md#6-合成引导镜像)重新合成。校验或合成失败时停止，手机分区尚未写入。确认 HackiOS 槽位后再按[第 10 步](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.11/docs/user-guide.md#10-刷入引导镜像)刷入。若更新后无法启动，可在同一槽位刷回保留的旧镜像。
- 从更早版本升级时，先按[升级说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.11/CHANGELOG.md#1-升级说明)核对固件、系统盘和数据卷要求。已由 `v0.3.6` 或更高版本挂载的数据卷，请勿降级到 `v0.3.5` 或更早版本。

## 4. 源码

- [主仓差异（v0.3.10..v0.3.11）](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.10...v0.3.11)
- [内核差异（v0.3.10..v0.3.11）](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.10...v0.3.11)
- [用户态差异（v0.3.10..v0.3.11）](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.10...v0.3.11)
- [无根环境与 RootHide 适配记录](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.11/docs/plan/2026-12-27-control-app-rootless-and-settings-expansion.md#711-roothide-原生契约适配与-owngoal-真机验收2026-12-29)
