# REDMI K90 v0.3.14 发布说明

适用于 REDMI K90（annibale），系统为 iOS 26.6.2（23G90）。本项目为实验性移植，安装或升级前请备份重要数据。

## 1. 显示修复

修复实体屏中央的竖缝和斜线经过中线时的局部折弯（[#78](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/78)、[#84](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/84)）。主画面由一条显示管线将完整的 1206×2622 画面缩放到 1156×2510，再由两个混合器分别输出左右半屏。保留零拷贝直出、灵动岛和性能悬浮窗。

## 2. 验证范围

K90 诊断内核的同次开机实屏对照中，左右独立缩放时可见中线，整幅硬件缩放时斜线连续，未察觉画面裁剪。正式版采用整幅缩放。本版未另做正式内核的性能和场景回归。[实屏对照记录](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.14/docs/analysis/2026-12-01-rca-s7-dpu-scale-vsync.md#1011-单管线和双管线切换2026-12-30)

## 3. 安装与升级

下载 `hackios-k90-v0.3.14.tar.gz` 和同名 `.sha256` 校验文件。校验失败时请停止操作并重新下载。

- 已安装 `v0.3.x` 的用户可复用同一台手机的固件、Wi-Fi 出厂地址和 IPSW 文件，按[使用说明第 6 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.14/docs/user-guide.md#6-合成引导镜像)重新合成 `boot-ios.img`。合成成功后按[第 10 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.14/docs/user-guide.md#10-刷入引导镜像)只刷入 HackiOS 所在的引导槽，保留现有分区、系统卷和数据卷。
- 首次安装或从更早的版本升级，请按[使用说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.14/docs/user-guide.md)和[升级表](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.14/CHANGELOG.md#1-升级说明)选择步骤。

## 4. 源码

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.13...v0.3.14) · [内核修复](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/commit/c0a4c281ce2ab885a41b7a1c1f11a38fce43fcee) · [用户态](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/tree/v0.3.14)

本版沿用 `v0.3.13` 的用户态和 Apple 账户兼容配置。`hackios-k90-v0.3.14-sapd-src.tar.gz` 为对应源码包。
