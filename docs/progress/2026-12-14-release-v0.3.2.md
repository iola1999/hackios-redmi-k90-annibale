# v0.3.2 发布与真机验证记录（2026-12-14）

## 1. 发布范围

[v0.3.2](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/tag/v0.3.2) 沿用 iOS 26.6.2（23G90）和 XNU 12377。控制中心的屏幕镜像可以直接连接同一局域网内的 Mac。从 `v0.3.0` 或 `v0.3.1` 升级只需重新合成并刷入引导镜像，其他版本见[升级说明](../../CHANGELOG.md#1-升级说明)。

| 仓库 | 发布提交 |
|---|---|
| 主仓 | `0e297cf` |
| `hackios-xnu-kernel` | `f3f0e7bf` |
| `hackios-xnu-userland` | `324c685` |
| `TrollStore` | `0aa937c`，沿用 `v0.2.7` |

主仓、内核和用户态的远端 `v0.3.2` 标签均与包内清单一致。硬件编码实现见 [M10](../analysis/2026-12-01-rca-m10-video-encode.md#12-iris-硬件编码2026-12-14)，开发阶段的画面转换对照测试见 [P17](../analysis/2026-12-01-rca-p17-airdrop-awdl.md#165-iris-编码与画面转换)。

## 2. 构建与合成校验

在独立克隆中按[发布清单](../plan/release-checklist.md)构建。八个阶段均成功：`ios` 13 秒、`userland` 12 秒、`mesa` 38 秒、`package` 10 秒、`kernel` 106 秒、`loader` 3 秒、`android` 不足 1 秒、`apfstool` 133 秒。内核与用户态并行构建。

- 发布工具 21 项、界面工具 20 项、进入 LK 的主机测试 32 项和启动参数检查均成功。
- 发布内核与 `12377-m10e7` 均为 22,118,776 字节。归一化 `LC_UUID` 后仍有差异。93,124 个符号和 38,889 个非空字符串的内容及出现次数一致。常量区中蓝牙与基带符号排列顺序不同，`__TEXT,__const` 少 16 字节，`__cstring` 多 1 字节。
- 三个 `apfs-tool` 的 SHA-256 与 [v0.3.1](2026-12-14-release-v0.3.1.md#2-构建与合成校验) 一致。macOS 版包含 arm64 和 x86_64，最低版本 13.0，仅依赖系统库。两个 Linux 版均静态链接。macOS 转换测试每轮 3,000 个对象，两轮成功。
- 发布配方包括 564 项 plist 编辑、14 项复制、13 项固件，以及数据卷模板、基带程序和启动缓存各 1 项。plist 编辑共 79,029 字节。`etc/com.apple.AppleBasebandManager.plist` 由项目的 `mkbbfw.py` 生成。
- 包内 165 个普通文件未检出本机用户路径、测试机 Wi-Fi 地址或 OpenH264 标识。`libannibale-vt.dylib` 与 `m10-clean` 真机测试所用文件逐字节相同，`airplayd` 只加载这一项注入库。

在 macOS 上解包并执行 `assemble.py build`，根盘和通用引导镜像与发布参考逐字节一致。设备专用镜像仅在本机保存。`assemble.py` 和 `localfiles.py` 与上一版相同，本轮未在 Linux 重新合成。

| 通用产物 | 字节数 | SHA-256 |
|---|---:|---|
| `payload/kernel.bin` | 22,118,776 | `9e0dd677b6926a1dabfb8dfe44c02be3e4fd46391eda678dfd1631a31d3132f0` |
| `root.apfs` | 36,593,664 | `0cf1c846f428b73a4a52ff0d222b1c091f9e09ad2a84a666e9cafcc6be8b7409` |
| `flashboot.apfs` | 4,194,304 | `50033588b40217b688a506b51fa77da417f7a2f4c0ba542bf0f04995e036ef03` |
| `boot-a-ios.img` | 100,663,296 | `aad1bcdb98316e11ca882e7a796058cbd51be3fcd82b1c5f3d363eedaa8fc618` |

## 3. 真机验收

在一台 REDMI K90 上核对 B 槽 Android 可启动后，将 96 MiB 的设备专用镜像写入 `boot_a`。AVB 页脚指向偏移 39,055,360 的 VBMeta。开机菜单倒计时内，USB 查询返回 `version-bootloader: v0.3.2` 和 `build-id: c9665805…`。后者取自最后一次修改 `xnuloader/` 的提交。倒计时结束后自动启动，锁屏和桌面显示正常，`kern.osversion` 为 `23G90`。

### 3.1 网络与系统服务

实际启动参数含 `pcie=10 wifi=1 wifi_station=1 wifi_awdl=1`。首次检查时蓝牙固件仍在加载，HTTPS 请求失败。约半分钟后蓝牙就绪，Wi-Fi 自动连接，HTTPS 返回 200。设置界面显示已连接的网络和附近可用网络。

`awdl0` 有 IPv6 链路本地地址。「照片 → 分享 → 隔空投送」可以看到此前配对的 Mac。本轮检查到设备发现，双向传图见 [P17](../analysis/2026-12-01-rca-p17-airdrop-awdl.md#13-原版配对和-png-双向传输)。

基带就绪，系统报告无 SIM 卡。未复测移动数据、通话和短信。

### 3.2 Mac 原版接收器

Mac 接受请求后，手机的 Iris 驱动以 884×1920 编码。接收端截图确认桌面第一页、第二页和滑回第一页的画面随手机更新。

| 统计范围 | Mac 接收端读数 |
|---|---|
| 整场会话 | 收到并解码 1,669 帧，解码丢帧 0，显示队列丢弃 61 帧 |
| 连续翻页期间的两个完整统计区间 | 12.029 秒显示 684 帧，约 56.9 fps，显示丢帧 0，超过 16 毫秒才显示的帧数为 0 |

显示计数可能包含重复帧。尚未测量触控到接收端显示的延迟、横屏、音画同步及长时间负载。小米电视的连接、发送和断开在开发阶段验证，本轮正式镜像只投到 Mac。

停止镜像后，Iris 会话关闭，无线显示断开，HTTPS 再次返回 200。`SpringBoard`、`backboardd`、`cameracaptured` 和 `CommCenter` 的进程号与开机后首次检查相同。日志未见 GPU 拒绝提交或系统界面反复重启，设备留在 iOS 桌面。

## 4. 发布附件

GitHub 最新版本为 `v0.3.2`。两个附件的远端摘要与本地一致，重新下载后逐字节比较成功。

| 附件 | 字节数 | SHA-256 |
|---|---:|---|
| `hackios-k90-v0.3.2.tar.gz` | 18,304,638 | `cb44b15a3881c7585f83c82efe4b54b74417a231ae0311a6f04d3655237c6df8` |
| `hackios-k90-v0.3.2.tar.gz.sha256` | 92 | `76c3f161981aa7cb3a0a2d771dd0433e543300f2e6060cbd3f46fff634fe6a99` |
