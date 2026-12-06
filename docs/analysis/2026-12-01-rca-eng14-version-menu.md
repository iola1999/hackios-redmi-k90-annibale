# ENG-14 启动菜单的 loader、内核与 iOS 版本

## 1. 正式版菜单

12 月 6 日，K90 启动菜单倒计时内的截图与同轮 Fastboot 查询得到以下结果。11 月批 29 已核对过开发版菜单中的提交号。[批 29 交接](../progress/2026-11-29-handoff.md) · [v0.2.6 发布记录](../progress/2026-11-30-release-v0.2.6.md)

| 项目 | v0.2.6 真机结果 |
| --- | --- |
| Loader | 菜单与 `getvar version-bootloader` 均为 `v0.2.6`，当时 `getvar boot-menu` 返回 `active`。 |
| 内核 | 菜单显示 `Kernel Darwin 25.6.0  xnu12377[xnu-12377.121.6-1-gaec10a9-dirty]`，来自启动载荷内的内核版本串。 |
| iOS | 菜单标题固定显示 `iOS 26`。系统启动后，本机 `SystemVersion.plist` 读到 `ProductVersion=26.6.2` 和 `ProductBuildVersion=23G90`。原始 `os.dmg` 中同一路径的两个字段与真机相符。 |

## 2. 菜单如何确定系统版本

`boot_a` 与 `darwin` 可单独更换。构建手机 loader 时，APFS 读取器打开目标镜像中首个具有根目录的卷，按路径读出 `SystemVersion.plist`，记录本次读取涉及的块，包括检查点、目录、文件元数据及内容。生成的数据只有版本文字、块位置、长度和 CRC32。[构建说明](../development.md#8-构建-loader-与双系统引导镜像) · [生成脚本](../../hackios-xnu-kernel/xnuloader/menu_system_version.py)

loader 菜单从 `darwin` 分区读回这些块。全部匹配才显示版本号与构建号，缺少输入、分区读取失败或校验不符时显示 `iOS (version unknown)`。单次读取最多 32 KiB，合计最多 1 MiB。CRC32 用于识别系统镜像的变化。[菜单实现](../../hackios-xnu-kernel/xnuloader/loader_06a_screen_ui.inc)

## 3. 验证范围

| 输入或场景 | 结果 |
| --- | --- |
| 23G90 原版 `os.dmg` | 生成 `iOS 26.6.2 (23G90)`，40 次读取合计 452 KiB。宿主逐段读回与生成时相符。 |
| 本地合成 `system26.apfs` | 通过 APFS 读取器取得相同版本，29 次读取合计 388 KiB。合成镜像使用自身的块位置和校验值。 |
| 菜单宿主回归 | 已覆盖 512 和 4096 字节介质块、文件块变化、分区过短和读取出错。槽位后缀及菜单绘制沿用原回归。 |
| K90 临时启动 | 从 LK 在 RAM 中启动候选。倒计时内，菜单标题为 `iOS 26.6.2 (23G90)`，与运行态系统卷一致。页脚显示 `Loader eng14`。该测试镜像只含 loader，内核行显示 `Kernel unknown`。 |
