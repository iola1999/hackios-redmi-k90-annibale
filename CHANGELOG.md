# REDMI K90 更新日志

[下载最新版](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest) · [首次安装](docs/user-guide.md) · [全部发布包](https://github.com/iola1999/hackios-redmi-k90-annibale/releases)

## 1. 升级说明

升级到 `v0.3.x` 前，先备份个人数据。按手机上已安装的版本选择步骤：

| 当前版本 | 升级步骤 |
|---|---|
| `v0.2.3`～`v0.2.8`、`v0.3.0`～`v0.3.3`、`v0.3.4-rpmb.1` | 复用同一台手机的固件和 Wi-Fi 出厂地址，重新[合成](docs/user-guide.md#6-合成引导镜像)并[刷入引导镜像](docs/user-guide.md#10-刷入引导镜像)。保留原分区、系统盘和数据盘。 |
| `v0.2.0`～`v0.2.2` | 先在 Android 下按[第 5 步](docs/user-guide.md#5-读取手机固件)补采 `wifi-mac`，再合成并刷入引导镜像。 |
| `v0.1.2`～`v0.1.4` | 先按[部署手册](docs/plan/dual-boot-setup.md#4-建立数据卷)将 `ANNFS001` 数据盘转为 APFS 并划出 `darwin_nvram`，再补采 Wi-Fi 地址、合成并刷入引导镜像。 |
| `v0.1.0`、`v0.1.1` | 旧数据盘无法转换。备份后按[部署手册](docs/plan/dual-boot-setup.md#4-建立数据卷)重建数据卷，再按[体验说明](docs/user-guide.md)准备固件和引导镜像。重建会清空原 iOS 数据。 |

若升级期间更新过 Android，刷入前先按[槽位轮换说明](docs/plan/dual-boot-setup.md#6-android-系统内更新ota与槽位轮换)确认当前闲置槽位。

## 2. v0.3.x

### [v0.3.4](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.4)（2026-12-20）

- 支持在设置中启用和更改锁屏密码，修复闲置时反复弹出密码输入框的问题。密码由软件校验，缺少 Apple SEP 硬件隔离和原生文件数据保护。[保护范围](docs/analysis/2026-12-19-s33-passcode-ratchet.md)
- 修复蓝牙启动握手失败后服务反复重启的问题。控制器转储时可以独立复位蓝牙并重新握手。[实测](docs/analysis/2026-12-01-rca-p5-bluetooth-transport.md#26-p6-低速握手失败后的蓝牙服务重启)
- 修复屏幕录制结束时保存失败或画面丢帧的问题。超出硬件编码尺寸的 SDR 录屏会缩小后用 H.264 编码。[录屏验证](docs/analysis/2026-12-01-rca-m10-video-encode.md)
- 修复《原神》角色表面大片暗色和面部色块，加入可选的[屏幕性能面板](docs/analysis/2026-12-19-framebuffer-performance-overlay.md)。[渲染验证](docs/analysis/2026-12-18-rca-g46-genshin-residual-rendering.md)
- 修复基带启动时部分 RPMB 读取请求超出旧上限的问题。双卡分别跟踪卡信息和网络注册状态，双卡同时驻网和数据业务仍待实机验证。[基带记录](docs/analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md)

### [v0.3.3](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.3)（2026-12-16）

- 修复从桌面打开应用后画面变亮、回到桌面又变暗的问题。HDR 内容暂按普通亮度范围显示。[分析](docs/analysis/2026-12-16-rca-g42-edr-brightness.md)
- 修复 PiliPlus 打开视频即闪退的问题。第三方应用现在可以创建 OpenGL ES 上下文，已验证 PiliPlus 播放、暂停、恢复和退出。[分析](docs/analysis/2026-12-14-rca-g40-opengles-registry.md)
- 修复从「照片」选照片设为墙纸时，编辑界面转圈后墙纸选择器反复重新加载的问题。[分析](docs/analysis/2026-12-15-rca-g41-photo-wallpaper.md)
- CPU 和 GPU 温控按原厂设备树调整：90 °C 开始降频，95 °C 降到最低档，电池到 42 °C 和 45 °C 时分两级限频。CPU 频率上限放开到原厂的中核 3532 MHz、大核 4320 MHz
- 存储空闲 50 ms 后进入低功耗状态（UFS Auto-Hibern8），发布包首次默认开启。日常测试载荷的五组 USB 供电锁屏对照中，开启后整机负载低 0.56～0.98 W。[依据](docs/analysis/2026-12-01-rca-p23-idle-power-gap.md#纳入日常载荷)
- 修复系统普通重启时停在卸载 `/dev` 的问题。USB 临时启动下 loader 已能收到重启请求，从开机菜单启动后能否自动重新进入 iOS 尚未验证。[复测](docs/analysis/2026-12-01-rca-p20-shutdown-restart.md#10-修复后复测2026-12-14)
- 修复连接 Wi-Fi 时设置页排队的扫描请求被丢弃的问题。

### [v0.3.2](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.2)（2026-12-14）

- 控制中心的「屏幕镜像」可以直接投到同一局域网内的 Mac。打开 Mac 自带的隔空播放接收器，在手机上选中这台 Mac，然后在 Mac 上接受请求。[使用方法](docs/user-guide.md#11-日常使用与切换)
- H.264 编码改用骁龙 SM8750 的 Iris 视频硬件，优化桌面缩放和色彩转换。用发布包刷入一台 K90 后连续翻页，Mac 在 12.029 秒内显示 684 帧，约 56.9 fps。开始和停止镜像时仍有丢帧。[发布验证记录](docs/progress/2026-12-14-release-v0.3.2.md#3-真机验收)

### [v0.3.1](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.1)（2026-12-14）

- 隔空投送默认开启。在「照片」里可以向 Mac 发送图片，Mac 发来的图片会存入图库。已用 PNG 验证双向传输，首次接收偶尔超时，大文件传输较慢。[真机记录](docs/analysis/2026-12-01-rca-p17-airdrop-awdl.md#15-默认配置验收)
- 修复 PiliPlus 只有页面布局、文字和图标空白的问题。已在 2.2.1 上验证首页、搜索页和重新启动后的显示。[Issue #14](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/14)
- 控制中心的「屏幕镜像」可以列出同一局域网内的接收设备。发布包未包含实验性 H.264 编码器，实时画面仅在本地实验包与 Mac 上修改过的 UxPlay 之间验证通过。[接收端测试](docs/analysis/2026-12-01-rca-p17-airdrop-awdl.md#163-接收端结果)
- 恢复无线 CarPlay 所需的配件服务。可在「设置 → 通用 → CarPlay 车载」搜索车辆，尚未连接车机验证。[测试范围](docs/analysis/2026-12-14-p26-carplay.md#7-12-月-14-日无车实测)

测试机首次开机时基带启动失败，重启后恢复。系统报告无 SIM 卡，本轮未复测移动数据、通话和短信。[发布验证记录](docs/progress/2026-12-14-release-v0.3.1.md)

### [v0.3.0](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.0)（2026-12-13）

- 实体 SIM 卡支持 5G SA/LTE 双栈移动数据、VoNR 双向通话和原生短信收发。
- 修复基带启动约 217 秒后停机的问题，以及在控制中心快速开关 Wi-Fi 时的连接异常。独立启动容器上限由 55 MiB 提高到 128 MiB。

## 3. v0.2.x

### [v0.2.8](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.8)（2026-12-09）

修复部分设备开机加载固件时因内核映射空间耗尽而崩溃的问题。[Issue #4](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/4)

### [v0.2.7](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.7)（2026-12-09）

支持实体 SIM 卡驻网并显示运营商和信号。改善 120 Hz 桌面滚动和电脑 USB-A 口充电，新增 macOS 远控窗口 K90Remote。

### [v0.2.6](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.6)（2026-11-30）

调整多任务、长按、开关和键盘的触觉反馈。插拔充电线后，电池图标和充电状态会在 1 秒内更新。

### [v0.2.5](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.5)（2026-11-28）

恢复天气城市卡片、预报温标和空气质量地图的显示。改进 Safari 视频播放、后摄自动对焦和媒体音量调节。

### [v0.2.4](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.4)（2026-11-28）

修复锁屏和通知中心黑屏、后摄无法打开及前摄方向问题。蓝牙可以扫描附近设备。

### [v0.2.3](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.3)（2026-11-27）

支持内置麦克风录音，修复图库缩略图空白和桌面翻页冻结。合成引导镜像时开始导入本机 Wi-Fi 出厂地址。

### [v0.2.2](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.2)（2026-11-22）

拍照后可保存到图库。修复后摄条纹和前摄偏色，支持点按对焦与曝光补偿。

### [v0.2.1](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.1)（2026-11-18）

修复蓝牙启动失败导致的设置和控制中心卡死。重启解锁后保留屏幕亮度，内核崩溃日志加入调用栈。

### [v0.2.0](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.2.0)（2026-11-16）

iOS 数据盘改用 APFS，新增独立的 `darwin_nvram` 分区。引导镜像带有自己的 AVB 页脚，修复刷入较大镜像后直接进入 Android 的问题。

## 4. v0.1.x

### [v0.1.4](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.1.4)（2026-11-16）

修复 Safari、短信和相机闪退。扬声器可以播放声音，支持 H.264 硬件解码和通过 TrollStore 从「文件」安装应用。

### [v0.1.3](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.1.3)（2026-11-13）

Wi-Fi 开机后自动连接已保存的网络。修正亮度滑块与屏幕亮度不同步的问题，支持调节手电筒亮度。

### [v0.1.2](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.1.2)（2026-11-10）

引入 `ANNFS001` 数据盘、GPU 按需调频和跨重启着色器缓存。

### [v0.1.1](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.1.1)（2026-11-09）

替代已撤下的 `v0.1.0`。提供预构建内核、引导程序和本地合成工具，支持在 REDMI K90 上启动 iOS 26.6.2。
