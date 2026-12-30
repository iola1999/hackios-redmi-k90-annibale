# REDMI K90 v0.3.15 发布说明

适用于 REDMI K90（annibale），沿用 iOS 26.6.2（23G90）。这是实验性移植。升级前请备份重要数据。已装 v0.3.13 或已撤回的 v0.3.14 时，只需重新合成并刷入 HackiOS 引导镜像，保留现有系统卷和数据卷。

## 1. 本版变化

- **显示与图形**。沿用 v0.3.13 的左右双路缩放。已装 v0.3.14 的设备升级后恢复这条显示路径，避开整幅缩放下主屏横滑出现的横向色带。优化双层 BGRA 合成，修正部分着色器提前返回时的画面错误。
- **响应与耗电**。减少图形预热重复写盘、文件替换时的额外同步和绘制统计开销。修正触摸过程中偶发的意外降频。「K90 控制」的后台服务更早开始接受请求，空闲时等待事件。
- **无线与充电**。改进 Wi-Fi 中断后的恢复、基带重启时的资源释放和蜂窝数据服务绑定。修正充电应答滞留和切换供电后读数更新过慢的问题。
- **相机与音频**。修正锁定对焦后重新搜索焦点的问题，降低重复纹理对相位对焦的干扰。停止使用的音频流不再切换输出设备，减少重复音量写入。
- **机型与地区**。默认机型标识改为美版 iPhone 17（`MG4H4LL/A`、`A3258`）。保留原数据升级后，应用已有的联网权限和首次联网提示仍需在原场景核对，见 [#108](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/108)。

## 2. 已知问题与验证范围

- 双路缩放在部分画面上仍可能出现[中央细缝](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/78)。后台相机服务可能[反复预热并重启](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/103)，[控制中心展开](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/104)仍有长帧。扫码、弱光对焦和通话音频路由仍需分别验证。
- [性能与功耗实测](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.15/docs/progress/2026-12-30-issue-audit.md#5-性能与功耗复测)使用 USB 临时启动的开发盘。四次独立开机对照中，复用相同预热记录后，亮屏静置平均功率从 2.296 降至 2.037 W，熄屏从 1.058 降至 0.715 W。测量时暂停 USB 供电，数据线仍连接，未测拔线待机续航。
- 12 月 30 日的 [Geekbench 7 六核测试](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.15/docs/analysis/2026-12-15-thermal-policy-and-geekbench7.md#21-12-月-30-日六核日常配置)使用 1,800 MHz 上限。正式镜像默认使用固件频率表和温控策略。跑分结束后记录的温度不能用于判断满载峰温。
- 正式包已做构建、合成和镜像一致性校验。真机验证覆盖发版前的性能改动。未在测试机上刷入本版正式镜像，地区变化后的应用联网行为仍待复验。

## 3. 安装与升级

下载 `hackios-k90-v0.3.15.tar.gz` 和同名 `.sha256` 文件。按[体验说明第 3 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.15/docs/user-guide.md#3-下载-release)校验，失败时停止操作并重新下载。

- 已安装 v0.3.x 的设备可复用同一台手机的固件、Wi-Fi 出厂地址和 IPSW 提取目录。若缺少 `kernelcache.macho`，先按[第 4 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.15/docs/user-guide.md#4-准备-ios-系统镜像)补齐。按[第 6 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.15/docs/user-guide.md#6-合成引导镜像)重新合成 `boot-ios.img`。合成在电脑上完成，失败时手机数据未改动。
- 刷入前核对 HackiOS 所在槽位和原先试启成功的镜像头版本。按[第 10 节](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.15/docs/user-guide.md#10-刷入引导镜像)只更新 HackiOS 引导镜像。刷入失败时停止后续步骤，保留可启动的 Android 槽。已由 v0.3.6 或更新版本挂载的数据卷请勿交给 v0.3.5 或更早内核挂载。
- 首次安装请按[体验说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.15/docs/user-guide.md)逐步操作。更早版本升级前先看[升级表](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.15/CHANGELOG.md#1-升级说明)，确认是否需要补采固件或迁移数据。

## 4. 源码

[主仓差异](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.13...v0.3.15) · [内核差异](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/ca6fb9717701a85d71a371d522791c26f80a9a58...v0.3.15) · [用户态差异](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.13...v0.3.15)

内核对照从 v0.3.13 发布包实际使用的提交开始。`hackios-k90-v0.3.15-sapd-src.tar.gz` 为 `sapd` 对应源码包。
