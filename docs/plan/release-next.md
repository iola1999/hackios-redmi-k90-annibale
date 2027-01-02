# REDMI K90 v0.3.16 预发布说明（未经过真机实测）

> **预发布版说明：本版未经过 K90 真机实测。** 本次发布仅完成静态分析、iOS 26.6.2 共享缓存反汇编核对、宿主回归测试与离线构建合成校验。日常使用建议继续留在最新正式版 [v0.3.15](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.15)。刷入测试前请先备份重要数据，并保留上一版可正常启动的 `boot-ios.img`；本版未改动引导程序、分区表、系统卷与 `darwin_var` 数据卷落盘结构，若遇到启动或运行异常，可通过开机 5 秒菜单或 Fastboot 直接刷回 `v0.3.15` 的 `boot-ios.img` 恢复。

适用于 REDMI K90（annibale），沿用 iOS 26.6.2（23G90）。这是实验性移植。已安装 v0.3.x 的设备只需重新合成并刷入 HackiOS 引导镜像，保留现有分区、系统卷、数据卷、无根环境与已导入的 FairPlay 授权。

## 1. 本版变化

- **无线局域网**。修复 1,447 和 1,448 字节 TCP 报文在发送端多算 2 字节尾长、超出以太网 1,514 字节上限被路由器丢弃的问题（[#116](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/116)）。修正 WCN7850 原生 Wi-Fi 模式的多缓冲聚合帧接收与头部扩展，动态省电超时调整为 200 ms（[#112](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/112)、[#119](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/119)）。个人热点请求直接返回不支持状态码，停止无效重试（[#107](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/107)）。
- **图形与管线**。管线预热后台清理增加文件锁与打开后元数据复核，消除清理旧记录时误删前台新管线文件的竞态（[#111](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/111)）。移植 Adreno 830 缓存刷写时间戳释放、帧缓冲自读屏障与双波顶点重收敛等 `fd6`/`ir3`/AIR 修复，异步管线编译改用 4 线程固定池（[#54](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/54)、[#104](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/104)）。
- **视频与相机**。硬件缩放器修正水平与垂直翻转位序以解决微信前摄画面倒置（[#101](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/101)）；补齐三平面 YUV 纹理与 Iris 异步 B 帧显示序输出（[#100](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/100)）；相机关闭多摄并发标记并开启人脸检测元数据（[#88](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/88)）。
- **音频与通话**。听筒补齐助听兼容控制项、会话激活通知与数字增益调整，音频插件增加双输出流 500 ms 保持仲裁与回声消除参考环回，语音备忘录改用单声道采集配置（[#95](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/95)、[#117](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/117)）。补齐 Mach 服务沙盒扩展与通话服务按需拉起事件（[#91](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/91)）。
- **传感器与指南针**。新增 `assemble.py sensors` 从 Android 提取传感器配置与出厂校准，配合 100 字节九轴融合报告供指南针与定位读取（[#114](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/114)）。
- **系统与存储**。APFS 补齐文档标识查询、转移与同步根查询三项接口；对齐 iPhone 17 内存水位表、开发态内存统计与后台进程回收检查，黑屏时暂停指纹后台轮询（[#119](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/119)）。
- **无根环境与兼容层**。修正 Rootless 下 Irisin 应用镜像同步、软件包工具升级自愈与后台服务按需加载，应用兼容层改为 `arm64` 与 `arm64e` 双架构（[#74](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/74)、[#110](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/110)、[#118](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/118)）。
- **Apple 账户兼容包**。外置 Apple Auth 兼容包已同步更新至 `0.7.0-k90.4`（[#115](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/115)），可在「K90 控制 → Apple 账户与 App Store」中直接在线更新，无需为此重刷固件。

## 2. 已知风险与验证范围

- **未做真机启动与外设回归**。本版涉及 WCN7850 原生 Wi-Fi 接收内存路径、Iris 硬件解码器显示序重排、Adreno 830 缓存刷写与自读硬件屏障、音频听筒路由仲裁、九轴传感器融合报告及内核 Jetsam 回收循环，均尚未在 K90 实机上运行验证。
- 沿用 v0.3.13 与 v0.3.15 的左右双路显示缩放，部分画面仍可能出现[中央细缝](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/78)。后台相机预热重启（[#103](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/103)）、控制中心展开长帧（[#104](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/104)）以及以上修复对应的原场景表现，均需真机复测后确认。
- K90 没有 Apple SEP，锁屏密码与屏下指纹仅保护系统界面，数据卷未启用原生逐文件数据保护。已由 v0.3.6 或更新版本挂载的数据卷请勿交给 v0.3.5 或更早内核挂载。

## 3. 安装、升级与回退

下载 `hackios-k90-v0.3.16.tar.gz` 和同名 `.sha256` 文件。按[体验说明第 3 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.16/docs/user-guide.md#3-下载-release)校验摘要，失败时停止操作并重新下载。

- **从 v0.3.x 升级**：复用同一台手机的固件、Wi-Fi 出厂地址和含 `kernelcache.macho` 的 `ipsw/` 目录，按[第 6 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.16/docs/user-guide.md#6-合成引导镜像)重新合成 `boot-ios.img`；已有正常数据卷升级可不传 `--sensors`。如需补齐指南针与传感器出厂校准，可先在 Android root 下按[第 5 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.16/docs/user-guide.md#5-读取手机固件)执行 `assemble.py sensors` 提取 `fw/sensors.tar`，再在合成时加上 `--sensors fw/sensors.tar`。合成在电脑上完成，失败时手机数据未改动。
- **刷入与回退**：刷入前保留上一版可正常启动的 `v0.3.15` `boot-ios.img`，核对 HackiOS 所在槽位和原先试启成功的镜像头版本，按[第 10 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.16/docs/user-guide.md#10-刷入引导镜像)只更新 HackiOS 引导镜像。若刷入后无法进入桌面或出现严重异常，重启在开机菜单进入 Android 或进入 Fastboot，将保留的 `v0.3.15` `boot-ios.img` 刷回同一 HackiOS 槽位即可恢复，无需格式化或改动 `darwin_var`。
- **首次安装与旧版升级**：首次安装请按[体验说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.16/docs/user-guide.md)逐步操作（建议先用正式版 `v0.3.15` 完成首次装机）。从 `v0.2.x` 或 `v0.1.x` 升级前先查[升级表](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.16/CHANGELOG.md#1-升级说明)。

## 4. 源码

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.15...v0.3.16) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.15...v0.3.16) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.15...v0.3.16)

`hackios-k90-v0.3.16-sapd-src.tar.gz` 为启动卷内 `sapd` 的对应源码包。分项技术说明见[上游与同类生态全量核查](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.16/docs/analysis/2027-01-02-upstream-peer-review.md)。
