# 已知问题与硬件限制

提交新的 Issue 前请先查阅本文、[更新日志](CHANGELOG.md)和[体验说明](docs/user-guide.md)。已在下文列出的问题无需重复开单；若掌握新的复现条件或日志，请直接补充到对应的跟踪 Issue 下。

## 1. 硬件支持范围与项目边界

以下限制来自硬件条件或项目定位，不属于待修复缺陷：

| 项目 | 当前边界与说明 |
|---|---|
| 验证机型与容量 | 目前只在一台 256 GB 的 REDMI K90（SM8750，`annibale`）上完成完整验证。512 GB 与 1 TB 机型切分区前须先用 `loader-shell.img` 确认开机菜单正常显示，并在缩容时传入匹配的 `--var-gib`；1 TB 启动排查在 [#58](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/58) 跟进。其他手机型号需要独立移植。 |
| 锁屏密码与屏下指纹安全边界 | 锁屏密码与超声波屏下指纹（Touch ID）仅保护系统界面操作。K90 没有 Apple SEP 硬件隔离，APFS 数据卷也未启用原生文件数据保护，请勿依赖锁屏密码或指纹防止离线读取存储。详见[锁屏密码分析](docs/analysis/2026-12-19-s33-passcode-ratchet.md)与[指纹边界说明](docs/analysis/2026-12-25-touchid-feasibility.md)。 |
| App Store、Apple Pay 与原生 FairPlay | 原生 FairPlay、App Store 下载安装与 Apple Pay 不列入项目目标。日常请使用预装的 `TrollStore` 安装解密后的 `.ipa`／`.tipa` 应用；离线解密研究记录在 [#6](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/6) 与 [#46](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/46)。 |
| NFC | NFC 门禁卡模拟与标签读取默认关闭（需启动参数开启），模拟刷卡依赖 Android 侧已预置的默认门禁卡，不支持原生 Apple Wallet 或在 iOS 内写卡。详见[NFC 可行性与状态](docs/analysis/2026-12-25-nfc-access-card-feasibility.md)。 |
| 红外遥控学习 | K90 机身只有红外发射头、没有红外接收头，配套红外遥控应用支持内置码库控制家电，不能学习实体遥控器信号。 |

## 2. 当前开放问题清单

下表汇总目前仍处于开启状态的 GitHub Issue 与临时规避方式。

| Issue | 现象 | 当前状态与临时规避 |
|---|---|---|
| [#34](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/34) | 相机视频模式无法保存录像 | 视频模式支持 30 fps 实时彩色预览，系统相机录像视频轨落盘仍在修复中。 |
| [#41](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/41) | 开启 Siri 后扬声器无声且音量滑块无法拖动 | 正在定位 Siri 音频路由异常。临时规避：关闭 Siri 后重启设备。 |
| [#31](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/31) | Type-C 有线耳机不被识别 | 拔出后外放音频恢复已修复；USB 数字耳机（UAC）依赖原生 USB 主机模式，持续跟进中。 |
| [#68](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/68) | 第三方应用内屏下指纹验证或支付不可用 | 应用内生物识别校验修复已合入主干；依赖 Apple SEP 硬件私钥的支付项受硬件边界限制。 |
| [#62](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/62) | 拔线日常使用时偶发黑屏后卡死重启 | 控制台锁竞争加固已合入主干，持续观察长时间拔线使用表现。 |
| [#66](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/66) | 部分场景来电无响应，通话应用打不开需重启 | 通话音频回收与数据通路缓冲修复已合入主干，持续跟进插卡实网反馈。 |
| [#58](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/58) | 1 TB 版 REDMI K90 无法进入 iOS | 等待反馈者提供 `loader-shell.img` 显示结果与分区布局信息。 |
| [#7](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/7) | 蜂窝网络与双卡同时驻网尾项 | 单张实体 SIM 卡支持 5G SA／LTE 数据、VoNR 通话与短信；双卡并存与运营商细项持续跟进。 |
| [#54](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/54) | 120 Hz 流畅度、待机功耗与温控优化 | 测试机熄屏待机平均 0.29 W，持续优化 120 Hz 滑动掉帧与高负载散热表现。 |
| [#40](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40) | 社区综合体验反馈清单 | 持续跟进蓝牙耳机通话、自动亮度、贴耳灭屏及系统设置细项。 |

## 3. 反馈问题与日志采集

反馈新问题或补充复现记录时，请尽量提供以下信息以便定位：

1. **版本与设备信息**：使用的发布包版本号或提交哈希、手机存储容量（256 GB／512 GB／1 TB）与原厂 HyperOS 版本。
2. **复现步骤与现象**：触发前的具体操作、发生频率、是否连接 USB，以及复现时能否通过五指长按屏幕 1.5 秒（亮屏状态下）退回 `xnuloader`。
3. **关键日志**：优先在「K90 控制」应用内一键导出脱敏诊断报告，或附上 `fastboot oem log` 输出与进程崩溃记录（`.ips`）；详细采集方式见[排查与协作手册](docs/plan/debugging-and-collaboration.md)。
4. **隐私脱敏**：上传日志与截图前，请务必移除本机路径、设备序列号、IMEI、IMSI、ICCID、MAC 地址、Wi-Fi 名称与内网地址（参考 [AGENTS.md §3](AGENTS.md#3-隐私信息提交约束必须遵守)）。
