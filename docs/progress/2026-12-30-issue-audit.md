# K90 开放 Issue 核查与真机回归（2026-12-30）

## 1. 核查范围

北京时间 02:17，GitHub Issues 接口和 `gh issue list` 均返回 23 个开放问题。内核、用户态和 TrollStore 子仓未开启 Issues。以下按原始现象区分验收条件，状态变更以各条 Issue 为准。截至北京时间 05:40，#70 与 #102 已关闭，其余 21 条仍开放。[问题清单](../backlog/experience-and-performance.md)跟踪后续验收。

| Issue | 复核结果 | 仍需核对的场景 |
| --- | --- | --- |
| [#102](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/102) | [线程计时与对照](../analysis/2026-12-30-early-boot-io-latency.md#9-介质类型与进程类别的对照)定位到 I/O 限速。默认类别约 103.6 秒，交互类别 ≤1.321 秒即开始监听 | [已关闭](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/102#issuecomment-8200444649)。[无探针复测](../analysis/2026-12-30-early-boot-io-latency.md#10-正式实现和复测)已通过启动和本地应答。空载功耗另按 #54 跟踪 |
| [#101](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/101) | 前摄安装角已由[前后摄切换](2026-11-28-batch18-results.md)核定为 0 度。后摄对焦另有独立复现 | 分开检查通话本地与对端方向。扫码要固定目标，记录镜头位置和解码结果 |
| [#100](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/100) | 旧版半屏评论滚动与收起后单层显示的帧间隔差异见 [G53](../analysis/2026-10-28-iomfb-selector-names.md#108-视频遮挡评论头76w10) | 上下切视频、展开评论、持续滚动和收起分别取样，记录最慢帧 |
| [#97](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/97) | #98、#99 已作为重复项关闭。已复现[限值写入中断及旧供电能力残留](../analysis/2026-12-27-wave3-charging-chls-and-probes.md#6-充电限值写入和供电采样2026-12-30)。本轮满电且充电上限为 80%，电池处于停充状态 | 低电量时同时读端口类型、输入限流、输入功率、电池净电流和温度 |
| [#95](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/95) | 停用流的旧音频回调可改变路由。两个活动流同时输出仍可能在写入前切换路由 | 分开测接近状态、消息播放输出、通话最低音量和扬声器串音 |
| [#92](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/92) | 留存的崩溃栈匹配 v0.3.9。内核 `179f6d77` 校验 MHI 门铃，[K90 设置页 42 次扫描均收到完成事件](../analysis/2026-12-01-rca-p3-wifi-stability.md#196-最终内核复测)。#93 为已关闭的机型验证记录 | POCO 原始故障机的休眠和基带客户端关闭场景，含带卡服务与蓝牙共存 |
| [#91](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/91) | 跟帖更正为重启后主动拨号可用，首次来电失败后电话应用卡住。日志仅列出诊断文件名 | 同一故障时刻的电话、来电界面和音频线程栈及受控来电 |
| [#88](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/88) | 登录时闪退与未登录扫一扫黑屏分开记录，见 [M24、M25](../backlog/multimedia.md#1-当前验证) | 需要异常栈、前摄首帧和进程退出时间 |
| [#84](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/84) | 包含双路相位修复的版本仍有竖缝 | 同 #78 的实屏验收，保留原版本复现记录 |
| [#81](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/81) | 报告为系统相机预览黑屏，缺少相机方向和模组信息 | 对照前后摄启动、画面交付与保存结果 |
| [#79](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/79) | 报告已更正为通知中心。首次录入失败和重启后无信号属于两次启动 | 锁屏密码键盘、通知中心动画、录入、图标与应用冷启动分别复测。Siri 区分本地音频和远端请求 |
| [#78](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/78) | 单路缩放去掉竖缝后出现横带及上下不同步。[v0.3.14 已撤回](2026-12-30-release-v0.3.14.md)，主干恢复双路 | 保留用户实屏对照，等在场观察后再测 |
| [#74](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/74) | 既有记录覆盖 Sileo 升级、Irisin 安装、停用与恢复，见[设备实装](../plan/2026-12-27-control-app-rootless-and-settings-expansion.md) | 区分软件源选择、脚本退出和实际可用性。保留现有安装与用户选择 |
| [#70](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/70) | [反馈者复测](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/70#issuecomment-8140457331)半小时未再白闪，评论区正常 | [已关闭](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/70#issuecomment-8197884021)。滑动掉帧由 #100 跟踪 |
| [#68](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/68) | 系统录入和锁屏解锁已有记录。应用内生物识别另有硬件及应用策略条件 | 需要应用侧正常授权结果。设备持有人在场时再核对 |
| [#66](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/66) | 现有无卡麦克风复测只覆盖资源释放 | 带卡接听、挂断后再次来电与锁屏来电分别验收 |
| [#62](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/62) | [P33](2026-12-26-p33-p13-handoff.md) 记录了看门狗和黑屏现场，实际拔线仍是必要条件 | 实际拔线后亮屏、熄屏各 30 分钟，核对面板与复位记录 |
| [#54](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/54) | 旧版帧率与电池供电测法见[滚动功率](../analysis/2026-12-22-display-clock-and-scroll-power.md) | 同亮度、供电与温度比较长帧、净功率和可持续时间 |
| [#46](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/46) | 复核外置扩展提案与当前[交付范围](2026-12-30-release-v0.3.13.md) | 仍属扩展范围与兼容性讨论，本轮未改动相关服务 |
| [#40](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40) | [第 7 项复测](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/40#issuecomment-8119555771)覆盖 Wi-Fi 重新关联和网络可用性 | [USB 正常重启与重挂](../analysis/2026-12-01-rca-p20-shutdown-restart.md#11-基带内存在停核前归还2026-12-30)已验。其余按音频、录屏、蓝牙、按键、服务及独立断电逐项核对 |
| [#31](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/31) | [Type-C 核查](../analysis/2026-12-26-usbc-headset-and-s8-d0-r0.md)区分供电、模拟开关和数字音频路径 | 需对应耳机实物，检查插入识别及拔出后扬声器恢复 |
| [#7](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/7) | [副卡绑定与网络选择](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#930-副卡网络偏好的确认顺序2026-12-30)的宿主回放已通过，拒绝或超时后不发送排队中的偏好 | 双卡实际生效的订阅、弱信号切换与数据恢复 |
| [#6](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/6) | 已与 #46、#74 和 v0.3.13 的发布范围对照 | 账号使用及授权需单独验收，本轮仅核对已发布的功能边界 |

## 2. 版本与采样边界

首组原生 USB 快照取自撤回前的 v0.3.14。首屏 60.021 秒内计数增加 570 帧。13 个 USB 输入样本按时间积分为 1.486 W，电池电流为 0 mA。这段包含时钟图标刷新，无法用于估计纯电池熄屏功耗。原始记录保存在本地 `docs/progress/evidence/k90auto/audit-1230/native-readings.json`。

回退后的内核 `efb690c3` 与 v0.3.13 的 `ca6fb971` 具有相同 Git 树。独立构建的内核与发行文件仅 `__symbolsets` 不同。使用 v0.3.13 的辅助盘和启动卷，首轮开启 `touch_lat=1`。CPU 两域前两窗峰值分别为 95.0／103.1 °C 和 91.5／98.9 °C。按[温控要求](../plan/k90auto-run-protocol.md)停止，恢复至空闲 loader，未进入手势测试。

下一轮仅增加 `cpufreq_mhz=1800`，读回两域上限为 1785／1689 MHz。前两窗峰值分别为 52.7／52.7 °C 和 51.9／50.4 °C。该上限仅用于本批同条件对照。首轮日志见本地 `kernel-12377-db30-dual-clean-lat/run/s026.log` 与 `s040.log`，限频对照在同批 `reuse-db30-dual-clean-1800/`。

## 3. 触屏手势基准

限频轮在桌面、通知中心、控制中心和 App 资源库各执行六次手势。下表只统计触摸移动期间的显示锁存间隔。单周期指相邻两帧相隔一次 120 Hz 刷新。

| 场景 | 间隔数 | 帧率（fps） | 单周期占比 | P95（ms） | 最长（ms） |
| --- | ---: | ---: | ---: | ---: | ---: |
| 桌面 | 241 | 103.7 | 92.9% | 16.67 | 83.33 |
| 通知中心 | 192 | 102.4 | 86.5% | 16.67 | 33.33 |
| 控制中心 | 113 | 64.6 | 42.5% | 25.00 | 100.00 |
| App 资源库 | 261 | 113.9 | 95.0% | 8.33 | 25.00 |

控制中心有两次间隔超过 90 ms。一次在合成开始后出现多次管线编译，另一次在合成开始前已等了约 88 ms。后两次手势没有新建管线，合计仍只有约 65 fps。[同条件 GPU 时间线](../analysis/2026-12-22-display-clock-and-scroll-power.md#19-双路缩放下的控制中心长帧2026-12-30)已分开核对命令入队、执行和显示锁存。数据见同批 `reuse-db30-dual-clean-1800/assess/` 下 `desk`、`nc`、`cc`、`library` 的 `result.json`。目前缺少 iPhone 17 和原厂 Android 的同条件读数。

同一计时盘的 1800／2400 MHz 对照把控制中心移动段从 62.88 提到 71.54 fps，稳态六批从 57.88 提到 69.40 fps，主提交中位从 7.150 降到 5.239 毫秒。2400 MHz 同时把移动段最长帧从 100 增到 125 毫秒，domain 0 峰温由 51.9 升到 60.1 °C，日常默认频率保持 1800 MHz。起步阶段第二个新换入帧在重复下拉时为 105～132 毫秒，输入派发只能解释百微秒级等待，详见[主提交对照与起步延迟](../analysis/2026-12-22-display-clock-and-scroll-power.md#192-控制中心主提交与-2400-mhz-对照)。

桌面空闲期间还观察到相机服务反复预热和超限。单次释放闲置管线后占用仍超过非活跃限额；随后 C、D 临时诊断包在真机门控阶段未触发通知，D 未运行，G56 仍未解决，见 [G56 分项回放](../analysis/2026-12-27-idroid-reference-review.md#106-重复启动的相机服务)。

第九批用三份临时内核按单变量依次验证 [#97](../analysis/2026-12-27-wave3-charging-chls-and-probes.md#6-充电限值写入和供电采样2026-12-30) 写入保护、[#7](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#930-副卡网络偏好的确认顺序2026-12-30) 副卡确认与 [#100](../analysis/2026-12-30-framebuffer-bgra-single-write.md) 单次合成。三轮共 539 秒、249 份样本，峰温 55.0 °C；设置服务在 USB 请求后 2.46～3.70 秒监听，开屏 48.5～54.6 秒，第三轮桌面 106.6 fps、通知中心 104.4 fps。满电保持下 `en=0`、`stop_unconf=0`，无 SIM 时基带服务正常；三轮新增 6 次 MCA USB 输入电流读取超时，归因见 #97 分析。手势前后功率点值重叠，不能据此判断基带或 BGRA 的省电效果。

## 4. 其他反馈

- 无密码时新建 VPN 已有独立验收。关闭设备密码时先后两次输入的条件见 [S40](../backlog/system.md#1-当前批次)。保留系统授权流程，待与同版本、同保护状态的 iPhone 对照。
- iGhostVT 1.7.7（480）前台退出。第 12 线程在图形编译期间访问地址 `0x98`，第 13 线程也停在同一函数。K90 已通过独立管线绘制与应用启动复测，见 [G58](../analysis/2026-12-30-air-graphics-exits.md#4-k90-启动与绘制)。
- [#95](../analysis/2026-12-30-audio-camera-host-fixes.md#2-音频停用流) 与 [#101](../analysis/2026-12-30-audio-camera-host-fixes.md#3-相机对焦) 的用户态修复通过宿主回归与离线编译。候选根盘上系统相机后摄预览、拍照与前后摄两次往返通过，对焦命令已记录；扫码、低照度、元数据与音频路由仍未验收。双活动输出流的路由竞争仍需确定跨仓接口，两项 Issue 保持开放。
