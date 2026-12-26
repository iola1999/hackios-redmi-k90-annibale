# 已知问题与硬件限制

提交新的 Issue 前请先查阅本文、[更新日志](CHANGELOG.md)和[体验说明](docs/user-guide.md)。已在下文列出的问题无需重复开单；若掌握新的复现条件或日志，请直接补充到对应的跟踪 Issue 下。

## 1. 硬件支持范围与项目边界

以下限制来自硬件条件或项目定位，不属于待修复缺陷：

| 项目 | 当前边界与说明 |
|---|---|
| 验证机型与容量 | 目前只在一台 256 GB 的 REDMI K90（SM8750，`annibale`）上完成完整验证。512 GB 与 1 TB 机型切分区前须先用 `loader-shell.img` 确认开机菜单正常显示，并在缩容时传入匹配的 `--var-gib`；1 TB 无法启动问题在 [#58](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/58) 跟进。其他手机型号需要独立移植，不受当前发布包支持。 |
| 锁屏密码与屏下指纹安全边界 | 锁屏密码与高通超声波屏下指纹（Touch ID）仅保护系统界面操作。K90 没有 Apple SEP 硬件隔离，APFS 数据卷也未启用原生文件数据保护，请勿依赖锁屏密码或指纹防止离线读取存储。详见[锁屏密码分析](docs/analysis/2026-12-19-s33-passcode-ratchet.md)与[指纹边界说明](docs/analysis/2026-12-25-touchid-feasibility.md)。 |
| App Store、Apple Pay 与原生 FairPlay | 原生 FairPlay、App Store 下载安装与 Apple Pay 不列入项目目标。日常请使用预装的 `TrollStore` 安装解密后的 `.ipa`／`.tipa` 应用；离线解密扩展研究记录在 [#6](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/6) 与 [#46](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/46)。 |
| NFC 与门禁卡 | SN220U 驱动与 eSE 静默刷卡默认关闭（需启动参数 `nfc=1` 开启），刷卡依赖 Android 侧已预置的默认门禁卡，不支持原生 Apple Wallet 或在 iOS 内写卡。详见[NFC 可行性与状态](docs/analysis/2026-12-25-nfc-access-card-feasibility.md)。 |
| 红外遥控学习 | K90 机身只有红外发射头、没有红外接收头，配套 `AnnibaleRemote` 应用支持内置码库控制家电，不能学习实体遥控器信号。 |
| 系统设置「还原所有设置」 | 请勿使用「设置 → 通用 → 传输或还原 iPhone → 还原所有设置」。`v0.2.8` 已知执行后会停在苹果标志和进度条超过 20 分钟；若误触，请保留原数据卷并记录开机菜单状态。 |

## 2. 当前开放问题清单

下表汇总截至 2026-12-27 仍处于开启状态的 GitHub Issue、当前进展与临时规避方式。

| Issue | 现象 | 当前状态与临时规避 |
|---|---|---|
| [#34](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/34) | 相机视频模式无法保存录像 | 主干已支持视频模式 30 fps 实时彩色预览，1080p30 H.264（`avc1`）`.MOV` 编码落盘修复已合入代码，正在等待 K90 真机实测确认。 |
| [#41](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/41) | 开启 Siri 后扬声器无声且音量滑块无法拖动 | 真机已复现并定位到 Siri 开启后音频输出路由异常，修复开发中。临时规避：关闭 Siri 后重启设备。 |
| [#31](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/31) | Type-C 有线耳机无法识别，插拔后外放失效 | 主干已补齐 OTG 5 V 保护、被动 UCSI 通知与拔出后外放音频路由恢复；USB 数字耳机（UAC）依赖原生 USB 主机模式，持续跟进中。 |
| [#68](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/68) | 支付宝等第三方应用内指纹验证或支付不可用 | 主干已合入 DER ACL 与 `ModuleACM` 生物识别校验修复并通过宿主测试，待真机人工设置密码与指纹后复测。依赖 Apple SEP 硬件私钥的支付项仍受平台硬件边界限制。 |
| [#62](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/62) | 拔线日常使用时偶发黑屏后卡死重启 | 已查明 `console_write` 锁竞争与日志风暴触发 265 秒 workqueue 超时，主干已合入控制台批量加锁加固，待拔线长时间压测确认。 |
| [#66](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/66) | 部分场景来电无响应，通话应用打不开需重启 | 主干已合入通话音频会话释放与 IPA RX 错误缓冲回收修复，仍需插卡实网复现日志确认无残留。 |
| [#58](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/58) | 1 TB 版 REDMI K90 无法进入 iOS | 已提供 `loader-shell.img` 与分区布局诊断步骤，等待反馈者回复排查读数。 |
| [#7](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/7) | 蜂窝网络与双卡同时驻网尾项 | 单张实体 SIM 卡已支持 5G SA/LTE 数据、VoNR 双向通话与短信；主干已补齐双槽 UIM 扩展 TLV 与热插拔隔离，双卡同时驻网与广电 VoNR 仍在真机验收。 |
| [#54](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/54) | 待机功耗、高负载温控与 120 Hz 流畅度 | 测试机电池供电熄屏待机平均 0.29 W，连续高负载会触发 90 °C 温控降频；桌面 120 Hz 滑动掉帧专项分析与优化正在进行。 |
| [#40](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40) | 社区综合体验反馈清单 | 持续跟进语音备忘录录音、蓝牙耳机通话、自动亮度、贴耳灭屏以及 Safari 多标签概览等体验项。 |

## 3. 已在主干修复的问题

下列问题在 `v0.3.4` 或 `v0.3.5` 中曾被反馈，修复代码已合入 `main` 分支并将随下一正式版发布（自行源码构建可提前验证，无需重复报告）：

- **手电筒 30 秒自动熄灭**（[#59](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/59)）：已解除单次点亮限时，真机连续点亮超过 38 秒并正常关闭。
- **相机切入视频退回桌面**（[#39](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/39)）：已恢复视频模式 30 fps 实时彩色预览（录像保存另在 `#34` 跟进）。
- **应用闪退与显示修复**（[#55](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/55)、[#65](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/65)、[#61](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/61)）：已修复抖音视频层白闪、预览「扫描文稿」闪退，以及 `mobileassetd` 与 `cryptexd` 开机崩溃。
- **大文件安装或克隆卡顿并致蓝牙断开**（`v0.3.5` 已知问题）：独立 APFS 数据卷已支持共享区写时复制克隆，消除了大安装包全量复制造成的阻塞。
- **Wi-Fi、澎湃 OS 4 与锁屏交互**（[#28](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/28)、[#10](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10)、[#37](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/37)、[#63](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/63)、[#64](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/64)）：已补齐开放 Wi-Fi 明文关联与 Captive Portal 链路、澎湃 OS 4 分区与固件提取边界、熄屏芯片级休眠和单击唤醒，以及锁屏密码与熄屏指纹解锁修复。
- **非 root 环境下 `assemble.py` 读取 Wi-Fi MAC 失败**（[#69](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/69)）：已修复读取回退逻辑并通过宿主测试。

## 4. 反馈问题与日志采集

反馈新问题或补充复现记录时，请尽量提供以下信息以便定位：

1. **版本与设备信息**：使用的发布包版本号（如 `v0.3.5`）或四仓提交短哈希、手机存储容量（256 GB／512 GB／1 TB）与原厂 HyperOS 版本。
2. **复现步骤与现象**：触发前的具体操作、发生频率、是否连接 USB，以及复现时能否通过五指长按屏幕 1.5 秒（亮屏状态下）退回 `xnuloader`。
3. **关键日志**：优先附上通过 `fastboot oem log` 导出的内核日志、相关进程崩溃记录（`.ips`）或启动参数摘要；详细采集方式见[排查与协作手册](docs/plan/debugging-and-collaboration.md)。
4. **隐私脱敏**：上传日志与截图前，请务必删除或遮挡本机用户目录路径、设备序列号、IMEI、IMSI、ICCID、MAC 地址、Wi-Fi 名称与内网地址（参考 [AGENTS.md §3](AGENTS.md#3-隐私信息提交约束必须遵守)）。
