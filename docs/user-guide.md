# 体验说明

当前开放问题见 [GitHub Issues](https://github.com/iola1999/hackios-redmi-k90-annibale/issues)，项目进度见[进度表](plan/2026-10-23-tracking.md)。

本文面向想在自己的 REDMI K90 上体验 iOS 26 的用户：从 Release 下载预构建包，在电脑上用自己的 IPSW 和手机固件合成引导镜像，再划分分区、写入系统盘并刷入引导镜像。全程不需要 Xcode 和 Docker。

项目处于实验阶段。[社区用户已在 1 TB 版 K90 上进入 iOS 桌面](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/58#issuecomment-8149782719)。写分区和刷机有风险，开始前请备份个人数据。

## 1. 交给 AI Agent

把下面这段话交给 AI Agent，它会按本文做完检查和准备，再分区、启动：

```text
请协助我体验 https://github.com/iola1999/hackios-redmi-k90-annibale 。按仓库里的 docs/user-guide.md 操作，遇到细节再读其中链接的手册。先问清我的电脑系统、手机存储容量和想给 iOS 数据盘分多少空间；只读核对机型、bootloader 解锁状态、root、当前 Android 槽位和 UFS LUN 0 分区表，并建议我先备份。从 Releases 下载最新版并校验，准备 IPSW、读取手机固件、合成引导镜像，划分区之前先临时启动确认屏幕能显示开机菜单。每次写分区、写系统盘、刷引导镜像或切换槽位前，列出设备、目标分区、LBA 范围、文件哈希和恢复方法，等我确认。
```

## 2. 准备条件

手机：

- REDMI K90（代号 `annibale`），bootloader 已解锁（小米解锁会清空 `/data`，解锁前请先备份数据），Android 已用 Magisk 或 KernelSU 获取 root。
- `/data` 剩余空间要能让出 iOS 的分区：系统盘 16 GiB，数据盘大小自选，其中末尾 32 MiB 划为 NVRAM 分区 `darwin_nvram`。写系统盘时还要在 `/data/local/tmp` 暂存单个最大约 9.8 GB 的文件。

电脑（macOS 或 Linux）：

- Python 3.10 或更新版本，以及 Python 包 `cryptography`（`pip install cryptography`，Ubuntu 也可以 `apt install python3-cryptography`）。
- 7-Zip 23 或更新版本：macOS 用 `brew install sevenzip`，Ubuntu 24.04／Debian 12 用 `apt install 7zip`。
- Linux 另外需要 LZFSE 库，用于解密 IPSW：`apt install liblzfse1`。
- `adb` 与 `fastboot`，以及约 30 GB 空闲磁盘空间。
- 解包目录和合成时的临时目录都需要保留 POSIX 权限和符号链接。使用 WSL 时，建议在 Linux 文件系统内解包和合成，例如在 `~/hackios` 下操作，临时目录使用 `/tmp`。

开始前按[分区备份与恢复](backup/README.md)备份两个槽位的 `boot` 等分区和个人数据。下文命令里的 `$ANDROID_SERIAL` 是手机的序列号（`adb devices` 第一列），每条设备命令都带上它。

## 3. 下载 Release

在 [Releases](https://github.com/iola1999/hackios-redmi-k90-annibale/releases) 下载 `hackios-k90-vX.Y.Z.tar.gz` 和同名的 `.sha256` 文件，校验后解包：

```sh
shasum -a 256 -c hackios-k90-vX.Y.Z.tar.gz.sha256    # Linux 可用 sha256sum -c
tar xzf hackios-k90-vX.Y.Z.tar.gz
cd hackios-k90-vX.Y.Z
```

- 包里有内核、loader 与启动卷，本项目的根盘文件，合成脚本、安卓端分区工具和数据盘工具；不含 iOS 文件和手机厂商固件。
- `manifest.json` 记录版本号、构建日期、对应的 iOS 版本（目前是 iOS 26.6.2，23G90）和三个仓库的源码提交。
- 下文命令都在解包后的目录里执行。
- 顶层项目的原创脚本和本文采用 MIT 许可证。分发副本或实质性部分时，保留随包的 `LICENSES/hackios-redmi-k90-annibale.LICENSE`；其他组件按各自的许可分发。

## 4. 准备 iOS 系统镜像

从 Apple 的服务器下载 iPhone 17 的 IPSW 里的三个磁盘镜像并解密，约下载 10.4 GB，解密后约占 15 GB：

```sh
python3 tools/release/assemble.py ipsw ipsw
```

完成后 `ipsw/` 里有 `os.dmg`、`systemos.dmg` 与 `appos.dmg`。下载中断可以重新执行同一条命令，已下载完的镜像会跳过。

## 5. 读取手机固件

GPU、Wi-Fi、蓝牙、Iris 视频固件、相机传感器模块与相机调校文件从你自己的手机读出，Android 开机并连接电脑后执行（`modem_<slot>` 与 `bluetooth_<slot>` 按当前 Android 所在槽位选择，下面以 `a` 槽为例，Android 在 `b` 槽时改读 `modem_b` 与 `bluetooth_b`）：

```sh
mkdir -p fw/camera
python3 tools/release/assemble.py wifi-mac --serial "$ANDROID_SERIAL" -o fw/wifi-mac.txt
adb -s "$ANDROID_SERIAL" pull /odm/firmware/gen80000_zap.mbn fw/
adb -s "$ANDROID_SERIAL" pull /odm/lib64/camera/com.qti.sensormodule.annibale_sunny_ov20b40_front_i.bin fw/camera/
adb -s "$ANDROID_SERIAL" pull /odm/lib64/camera/com.qti.sensormodule.annibale_aac_ovx8000_wide_i.bin fw/camera/
adb -s "$ANDROID_SERIAL" pull /odm/lib64/camera/com.qti.tuned.annibale_sunny_ov20b40_front_i.bin fw/camera/
adb -s "$ANDROID_SERIAL" pull /odm/lib64/camera/com.qti.tuned.annibale_aac_ovx8000_wide_i.bin fw/camera/
adb -s "$ANDROID_SERIAL" shell su -c "dd if=/dev/block/by-name/modem_a bs=4096 2>/dev/null" | gzip -1 > fw/modem_a.img.gz
adb -s "$ANDROID_SERIAL" shell su -c "dd if=/dev/block/by-name/bluetooth_a bs=4096 2>/dev/null" | gzip -1 > fw/bluetooth_a.img.gz
adb -s "$ANDROID_SERIAL" shell 'find /odm/firmware /vendor/firmware -name vpu35_4v.mbn 2>/dev/null'
```

将最后一条命令找到的固件路径填入 `IRIS_FIRMWARE_PATH`，再读取文件：

```sh
IRIS_FIRMWARE_PATH=<找到的固件路径>
adb -s "$ANDROID_SERIAL" pull "$IRIS_FIRMWARE_PATH" fw/vpu35_4v.mbn
```

`wifi-mac` 从所选手机的原厂 Android 读取 `wlan0` 的永久地址，保存到仅当前用户可读写的文件。固件和地址文件只在本机用于这台手机。已下载的旧发布包若没有 `wifi-mac` 子命令，按包内同版本《体验说明》合成。

## 6. 合成引导镜像

REDMI K90 默认用 v1。全球版 POCO F8 Pro（2510DPC44G）可先按第 7 节临时启动 v3。确认菜单显示正常且能回到 Android 后，在下面的 `build` 命令中加上对应的 `--header-version` 参数。

```sh
python3 tools/release/assemble.py build --ipsw ipsw --modem fw/modem_a.img.gz \
  --bluetooth fw/bluetooth_a.img.gz --zap fw/gen80000_zap.mbn --iris fw/vpu35_4v.mbn --camera fw/camera \
  --wifi-mac-file fw/wifi-mac.txt -o out
```

脚本从 IPSW 取出系统配置并合并手机固件，生成 `out/root.apfs`。封装引导镜像前，脚本会回读根盘，按发布清单核对文件类型、文件和目录的权限以及符号链接目标。核对失败时，先检查解包目录和临时目录所在的文件系统，再重新解包和合成。

固件与发布参考相同时，脚本还会核对根盘文件内容。根盘字节也相同时，脚本另行构建通用引导镜像并比对发布参考的 SHA-256。固件版本有差异时，输出列出具体文件。

最终的 `out/boot-ios.img` 包含这台手机导入的 Wi-Fi 出厂地址，供 Wi-Fi 固件未提供地址时使用。请将设备专用镜像保存在本机。升级时可复用这台手机的地址文件，更换手机则重新执行第 5 节。

## 7. 临时启动，检查屏幕

划分分区前，先在内存中启动发布包里的 loader，检查菜单显示和返回 Android 的操作。临时镜像只带启动菜单。按下表选择镜像和第 6 节的合成参数，升级时沿用同一版本。

| 镜像头 | 临时启动文件 | 合成参数 |
|---|---|---|
| v1 | `payload/loader-shell.img` | 默认值 |
| v3 | `payload/loader-shell-v3.img` | `--header-version 3` |
| v4 | `payload/loader-shell-v4.img` | `--header-version 4` |

下面以 v1 为例。选用 v3 或 v4 时，将第二条命令末尾的文件名替换为表中对应的文件。

```sh
adb -s "$ANDROID_SERIAL" reboot bootloader
fastboot -s "$ANDROID_SERIAL" boot payload/loader-shell.img
```

- 约 20 秒后屏幕出现「HACKIOS K90 BOOT MENU」和 5 秒倒计时，菜单项后面不显示槽位，因为两个 `boot` 分区里都还没有 loader 镜像。
- 在倒计时内选「[2] BOOT ANDROID」并按电源键确认，手机重启回到 Android。不操作时倒计时结束后屏幕显示「NO KERNEL - FASTBOOT MODE」，进入 USB 调试模式，执行 `fastboot -s xnuloader reboot` 或长按电源键重启，同样回到 Android。
- 如果黑屏、花屏或无法正常返回 Android，停止分区和刷写。长按电源键重启后，记录手机型号、Android 版本和所用镜像头版本，附在 Issue 中。

## 8. 划分分区

按[双系统分区与持久化部署手册](plan/dual-boot-setup.md#2-在线缩容与写入-gpt-分区表)第 2 节，在同一个 Android root 会话里缩小 `/data` 并写入新的分区表，中途不要重启。

- 手册用到的脚本 `hackios-xnu-kernel/tools/userdata-dual-carve.py` 已在 Release 包的同一路径下。
- 手册第一步编译的 `f2fs-resize` 不用自己编译，改为推送 Release 包里的 `android/f2fs-resize`。
- 手册里的 `sda34`、`dm-55`、LBA 等数值来自测试机，以本机实际读到的值和脚本打印的命令为准。
- 如果放了 `segment_info-before.txt` 且 `userdata-dual-carve.py` 提示 `segments past new boundary`，表示待划出的 `/data` 尾部段里仍有有效数据。此时可先清理 `/data` 空间并执行 `fstrim /data`、等待 f2fs GC 腾空尾部后重导 `segment_info-before.txt`，或改小 `--var-gib` 避开尾部占用，也可以备份数据并格式化 `userdata` 后重试。

## 9. 写入系统盘与建立数据卷

按部署手册[第 3 节](plan/dual-boot-setup.md#3-写入-ios-系统盘)把三个镜像写入 `darwin` 分区，命令里的 `IPSW_DIR` 改成第 4 步的 `ipsw`。`seek` 偏移以第 8 步脚本打印的 `darwin` 起始 LBA 为准。

写完后重启 Android，按部署手册[第 4 节](plan/dual-boot-setup.md#4-建立数据卷)在 `darwin_var` 建空的 APFS 数据卷：

```sh
python3 hackios-xnu-userland/tools/apfs/annfs-to-apfs.py --serial "$ANDROID_SERIAL" --format
```

## 10. 刷入引导镜像

先确认第 6 节合成时使用的镜像头版本与临时启动成功的版本一致。查清当前 Android 所在的槽位后，把引导镜像刷进另一个槽位。下面以 Android 在 `b` 槽为例；Android 在 `a` 槽时改用 `boot_b` 与 `set_active b`：

```sh
adb -s "$ANDROID_SERIAL" reboot bootloader
fastboot -s "$ANDROID_SERIAL" getvar current-slot
fastboot -s "$ANDROID_SERIAL" flash boot_a out/boot-ios.img
fastboot -s "$ANDROID_SERIAL" set_active a
fastboot -s "$ANDROID_SERIAL" reboot
```

`boot-ios.img` 填满 96 MiB 的 `boot` 分区，末尾带自己的 AVB 页脚，刷入后不依赖分区里原有的内容。loader 开机时检查两个槽位的 `boot` 分区，装着 loader 镜像的是 iOS 这一侧，另一侧是 Android，不需要额外设置。

## 11. 日常使用与切换

- 开机进 iOS 26：按电源键开机，开机菜单倒计时 5 秒后自动进入 iOS 26。
- 从 iOS 退回 `xnuloader`：开机前用数据线连接电脑并保持连接。五指同时按住屏幕 1.5 秒，内核会将 `/private/var` 脏块与元数据落盘、停止 Wi-Fi 并退回 `xnuloader`。此时 Fastboot 会一直等待，结束后用 `fastboot -s xnuloader reboot` 重启。未连接电脑时五指手势无效。
- 从 iOS 切回 Android：重启后在倒计时内选「[2] BOOT ANDROID」并按电源键确认，loader 会切换活动槽位并重启进入 Android。
- 从 Android 切回 iOS（免电脑，需 root）：在 root 终端或 `adb shell` 中直接用系统自带的 `service` 调用 AIDL `IBootControl` 切到 loader 所在槽位（`<目标槽位>` 为 `0` 对应 `a` 槽、`1` 对应 `b` 槽），再回读确认生效后重启：先执行 `su -c 'service call android.hardware.boot.IBootControl/default 9 i32 <目标槽位>'`，再执行 `su -c 'service call android.hardware.boot.IBootControl/default 1'`；待返回结果的第二个 32 位十六进制字变为目标槽位（`00000000` 为 `a` 槽、`00000001` 为 `b` 槽）后，执行 `su -c reboot`。
- 切槽说明与替代方式：原厂 `user` 固件不含 `bootctl`，KernelSU 自带的旧版 HIDL `bootctl` 在 K90 的 AIDL HAL 上会报 `Error getting bootctrl v1.0 module.`，因此统一以 AIDL `IBootControl` 为准；无 root 或使用电脑时在 FASTBOOT 下执行 `fastboot -s "$ANDROID_SERIAL" set_active <loader槽位> && fastboot -s "$ANDROID_SERIAL" reboot`，也可在 TWRP「重启 → 切换槽位」中切换。完整原理与槽位判定见[双系统部署手册 §5.1](plan/dual-boot-setup.md#51-android-侧切槽原理与接口选择)。
- 联网：在「设置 → Wi-Fi」中加入网络，重启后自动保留；连网后天气预报与主屏天气小组件随即自动刷新。
- 隔空投送：默认开启。打开 Wi-Fi 和蓝牙，从照片的分享菜单选择「隔空投送」。若对方看不到手机，可在控制中心临时选择「所有人（10 分钟）」。收到的图片可在「照片 → 图库」中查看。
- 屏幕镜像：手机和 Mac 接入同一局域网后，在 Mac 的「系统设置 → 通用 → 隔空投送与连续互通」中打开「隔空播放接收器」。若两端使用不同的 Apple 账户，可在可信网络中[允许同一网络中的用户连接](https://support.apple.com/zh-cn/guide/mac-help/mchl6a407f99/mac)。打开手机「控制中心 → 屏幕镜像」，选择 Mac，在 Mac 上接受请求。结束时在手机的同一面板点「停止镜像」。
- 蜂窝：插入实体 SIM 卡后支持 5G SA／LTE 移动数据、VoNR 双向通话与短信收发。
- [K90 控制](k90-control.md)随固件自动安装和更新，同一版本内手动卸载后不会强制重装。「电源」「性能」「性能悬浮窗」分别管理充电、运行性能与屏上信息，并内置本地 IPA 预检、可选的原生 USB 设备模式开关（默认保持 Fastboot 调试）及单次安全启动入口。新配置的指纹样式默认使用白色液态玻璃。无根环境和插件默认关闭，账户服务的适用范围见[使用指南](k90-control.md#4-apple-账户和-iauth)。
- 安装应用：用 Safari 下载已解密的 `.ipa`／`.tipa`，文件保存在「文件」App 的「我的 iPhone > 下载」。打开主屏的「TrollStore」，点击右上角 `+` 并选择「Install IPA File」，通过文件选择器安装；也可在「文件」App 的共享菜单中用 TrollStore 打开，或通过 URL Scheme 安装。
- 应用管理：「TrollStore」的「Apps」列表可打开或彻底卸载应用，可调试应用还提供「Open with JIT」。已安装应用跨正常重启保留，命令行安装与管理见[k90auto 说明](../tools/k90auto/README.md#7-payload-打包)。
- 图标缓存：在「TrollStore」的「Settings」中选择「Rebuild Icon Cache」重建。

## 12. 升级

自行重封过 v3 或 v4 的设备，使用带对应临时镜像的发布包重新合成 `boot-ios.img`，更新其中的 loader。先在[更新日志与升级说明](../CHANGELOG.md#1-升级说明)中查找已安装的版本。Release 的版本号是 `v主版本.次版本.修订号`，升级方式取决于哪一段变了。

- 只有修订号变化（例如 `v0.1.0` → `v0.1.1`）：按第 3、5、6 步合成新的 `boot-ios.img`，按第 10 步刷进 loader 所在的槽位即可，数据保留。第 4 步的 `ipsw/` 可以沿用。
- 次版本号或主版本号变化：可能需要重写系统盘、调整分区或清空数据盘，按该版本的发布说明操作。
- 数据盘还是 `ANNFS001` 的安装（`v0.1.2`～`v0.1.4` 装的）升级到 `v0.2.0` 及以后的版本前，先在 Android 下把数据盘转为 APFS 并拆出 `darwin_nvram`，步骤见部署手册[第 4 节](plan/dual-boot-setup.md#4-建立数据卷)。`v0.1.0`／`v0.1.1` 的数据盘不能转换，按同一节用 `--format` 重建。

Android 系统更新对双系统的影响分三种情况。

- 系统内 OTA 不改动 `darwin`、`darwin_var` 与 `darwin_nvram`，iOS 数据保留。
- 完整包 OTA 会把新 Android 写进 loader 所在的槽位，覆盖引导镜像。更新完成后把 `boot-ios.img` 刷进新的闲置槽位并切换过去即可，细节见部署手册第 6 节。
- 原厂线刷包的 `flash_all.sh` 会重建分区表并清空 `userdata`，`darwin`、`darwin_var` 与 `darwin_nvram` 也会被抹掉。

## 13. 卸载

1. 切回 Android，按部署手册[第 7 节](plan/dual-boot-setup.md#7-恢复原厂分区表)写回第 8 步备份的分区表，重启后 `/data` 自动扩回原来的大小。
2. 在 LK 的 fastboot 里把第 2 步备份的原厂 `boot` 刷回 loader 所在的槽位。

## 14. 已知问题

- 钥匙串类密钥已启用本机硬件绑定加密，但 K90 没有 Apple SEP，iOS 数据卷未启用原生逐文件数据保护，照片与普通应用文件仍可从数据分区离线读取。[保护范围](plan/2026-12-25-keychain-class-key-design.md)
- 熄屏时五指退出手势无效，先点亮屏幕再操作。
- 不同容量或屏幕批次的机器在划分分区前，都要按第 7 步确认菜单显示正常，并能返回 Android。
- 当前开放问题见 [GitHub Issues](https://github.com/iola1999/hackios-redmi-k90-annibale/issues)，功能完成情况见 [README](../README.md)，排查方法见[排查与协作手册](plan/debugging-and-collaboration.md)。
