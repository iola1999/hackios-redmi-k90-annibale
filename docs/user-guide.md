# 体验说明

首次在 REDMI K90 上安装 iOS 时，先在电脑上合成引导镜像，再为 iOS 划分空间。使用发布包无需 Xcode 或 Docker。已有 HackiOS 的用户请先看[升级说明](#12-升级)。

**项目处于实验阶段。解锁会清空用户数据，分区和刷机也有数据丢失风险。开始前请备份。**

## 1. 交给 AI Agent

把下面这段话发给 AI 编程助手。

```text
请按 https://github.com/iola1999/hackios-redmi-k90-annibale 的 docs/user-guide.md 引导我安装。先确认电脑系统、手机型号、存储容量和 iOS 数据盘大小。只读核对机型、bootloader 解锁状态、root、当前 Android 槽位和 UFS LUN 0 分区表，提醒我备份。下载并校验发布包，准备 IPSW、读取本机固件、合成引导镜像。分区前先临时启动，确认菜单显示正常且能返回 Android。每次改分区、写入镜像或切换槽位前，说明设备、目标槽位或分区、适用的 LBA 范围和文件哈希、风险及恢复方法，等我确认。
```

## 2. 准备条件

### 手机

- REDMI K90（代号 `annibale`），已解锁 bootloader，Android 已用 Magisk 或 KernelSU 获取 root。
- 在 `/data` 中预留 16 GiB 系统空间和自选大小的数据空间，其中数据空间的末尾 32 MiB 用于 NVRAM。划分分区后，`/data` 还要留出约 9.8 GB 暂存系统镜像。

### 电脑（macOS 或 Linux）

- Python 3.10 或更新版本，以及 Python 包 `cryptography`（`pip install cryptography`，Ubuntu 也可以 `apt install python3-cryptography`）。
- 7-Zip 23 或更新版本：macOS 用 `brew install sevenzip`，Ubuntu 24.04／Debian 12 用 `apt install 7zip`。
- Linux 另外需要 LZFSE 库，用于解密 IPSW：`apt install liblzfse1`。
- `adb` 与 `fastboot`，以及约 30 GB 空闲磁盘空间。
- 解包目录和临时目录所在的文件系统必须保留 POSIX 权限和符号链接。使用 WSL 时，建议在 Linux 主目录中解包和合成，临时目录用 `/tmp`。

按[分区备份与恢复](backup/README.md)备份两个槽位的 `boot` 等分区，并单独备份个人数据。下文的 `$ANDROID_SERIAL` 是手机的序列号，取自 `adb devices` 第一列。执行设备命令前，确认该变量指向目标手机。

## 3. 下载 Release

从 [Releases](https://github.com/iola1999/hackios-redmi-k90-annibale/releases) 下载主包 `hackios-k90-vX.Y.Z.tar.gz` 和同名的 `.sha256` 文件。将 `vX.Y.Z` 换成下载的版本号，校验成功后再解包。

```sh
shasum -a 256 -c hackios-k90-vX.Y.Z.tar.gz.sha256    # Linux 可用 sha256sum -c
tar xzf hackios-k90-vX.Y.Z.tar.gz
cd hackios-k90-vX.Y.Z
```

后续命令都在解包后的目录执行。发布包不含 iOS 系统文件和厂商固件，接下来分别从 Apple 和你的手机获取。[许可说明](../LICENSE)

## 4. 准备 iOS 系统镜像

运行以下命令，从 Apple 下载并解密 iPhone 17 的系统镜像。下载量约 10.4 GB，解密后约占 15 GB。

```sh
python3 tools/release/assemble.py ipsw ipsw
```

完成后检查 `ipsw/` 中的 `os.dmg`、`systemos.dmg`、`appos.dmg` 和 `kernelcache.macho`。下载中断时重复执行同一命令即可。

## 5. 读取手机固件

启动 Android 并连接电脑。先用 `adb -s "$ANDROID_SERIAL" shell getprop ro.boot.slot_suffix` 确认当前槽位。以下示例假设返回 `_a`。若返回 `_b`，将两条 `dd` 命令中读取的分区改为 `modem_b` 和 `bluetooth_b`，本地输出文件名保持不变，以便直接使用第 6 节的命令。

```sh
mkdir -p fw/camera
python3 tools/release/assemble.py wifi-mac --serial "$ANDROID_SERIAL" -o fw/wifi-mac.txt
python3 tools/release/assemble.py sensors --serial "$ANDROID_SERIAL" -o fw/sensors.tar
adb -s "$ANDROID_SERIAL" pull /odm/firmware/gen80000_zap.mbn fw/
adb -s "$ANDROID_SERIAL" pull /odm/lib64/camera/com.qti.sensormodule.annibale_sunny_ov20b40_front_i.bin fw/camera/
adb -s "$ANDROID_SERIAL" pull /odm/lib64/camera/com.qti.sensormodule.annibale_aac_ovx8000_wide_i.bin fw/camera/
adb -s "$ANDROID_SERIAL" pull /odm/lib64/camera/com.qti.tuned.annibale_sunny_ov20b40_front_i.bin fw/camera/
adb -s "$ANDROID_SERIAL" pull /odm/lib64/camera/com.qti.tuned.annibale_aac_ovx8000_wide_i.bin fw/camera/
adb -s "$ANDROID_SERIAL" shell su -c "dd if=/dev/block/by-name/modem_a bs=4096 2>/dev/null" | gzip -1 > fw/modem_a.img.gz
adb -s "$ANDROID_SERIAL" shell su -c "dd if=/dev/block/by-name/bluetooth_a bs=4096 2>/dev/null" | gzip -1 > fw/bluetooth_a.img.gz
adb -s "$ANDROID_SERIAL" shell 'find /odm/firmware /vendor/firmware -name vpu35_4v.mbn 2>/dev/null'
```

把 `IRIS_FIRMWARE_PATH` 的值换成最后一条命令找到的完整路径，再读取文件。

```sh
IRIS_FIRMWARE_PATH='<找到的固件路径>'
adb -s "$ANDROID_SERIAL" pull "$IRIS_FIRMWARE_PATH" fw/vpu35_4v.mbn
```

`fw/wifi-mac.txt` 保存本机的 Wi-Fi 出厂地址，`fw/sensors.tar` 保存本机的传感器配置与出厂校准数据。固件和本机数据文件仅供这台手机使用，请保存在本地。

## 6. 合成引导镜像

REDMI K90 默认使用 v1。全球版 POCO F8 Pro（2510DPC44G）先按[第 7 节](#7-临时启动检查屏幕)试用 v3。若临时启动用的是 v3 或 v4，合成时加上表中对应的 `--header-version` 参数。

```sh
python3 tools/release/assemble.py build --ipsw ipsw --modem fw/modem_a.img.gz \
  --bluetooth fw/bluetooth_a.img.gz --zap fw/gen80000_zap.mbn --iris fw/vpu35_4v.mbn --camera fw/camera \
  --wifi-mac-file fw/wifi-mac.txt --sensors fw/sensors.tar -o out
```

新安装或传感器未初始化时，建议带上 `--sensors fw/sensors.tar`，首次启动会自动写入运动、光线与距离传感器配置及出厂校准；保留已有正常数据卷升级时可省略该参数。合成成功后，`out/boot-ios.img` 是这台手机专用的引导镜像，含本机 Wi-Fi 出厂地址与传感器校准数据，请保存在本机。换手机时重新执行第 5、6 节。

如果校验报告文件权限、类型或符号链接不符，先检查解包目录和临时目录所在的文件系统，再重新解包和合成。校验失败时停止刷写。

## 7. 临时启动，检查屏幕

划分分区前，先从内存临时启动，确认菜单显示正常且能返回 Android。这一步只测试开机菜单。正式刷入和以后升级时，使用与临时启动成功时相同的镜像头版本。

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

- 出现「HackiOS Startup」菜单后，在 5 秒倒计时内用音量键选中「Android」，按电源键确认，检查手机能否正常返回 Android。
- 错过倒计时后，如果进入 Fastboot 调试模式，执行 `fastboot -s xnuloader reboot` 或长按电源键重启，再重新试启。
- **如果黑屏、花屏或无法正常返回 Android，停止分区和刷写。** 长按电源键重启，提交 [Issue](https://github.com/iola1999/hackios-redmi-k90-annibale/issues) 时附上手机型号、Android 版本和所用镜像头版本。

## 8. 划分分区

按[双系统部署手册第 2 节](plan/dual-boot-setup.md#2-在线缩容与写入-gpt-分区表)备份原分区表、缩小 `/data` 并写入新分区表。缩容和写分区表必须在同一个 Android root 会话内完成，**中途不要重启**。

- 使用发布包中的 `android/f2fs-resize`，跳过手册里的编译步骤。`hackios-xnu-kernel/tools/userdata-dual-carve.py` 可直接使用。
- 分区节点、块数和 LBA 必须按本机读数和脚本输出填写。手册中的 `sda34`、`dm-55` 和偏移量都是示例。
- 如果脚本报告 `segments past new boundary`，说明要划出的空间仍有数据。先停止写入。可减小 `--var-gib`，或清理 `/data` 并执行 `fstrim /data`，等待文件系统回收空间。重新导出 `segment_info-before.txt` 后再运行脚本。

## 9. 写入系统盘与建立数据卷

按部署手册[第 3 节](plan/dual-boot-setup.md#3-写入-ios-系统盘)把三个镜像写入 `darwin` 分区，命令里的 `IPSW_DIR` 改成第 4 步的 `ipsw`。`seek` 偏移以第 8 步脚本打印的 `darwin` 起始 LBA 为准。

写完后重启 Android，确认 `darwin_var` 和 `darwin_nvram` 已出现，再按[部署手册第 4 节](plan/dual-boot-setup.md#4-建立数据卷)建立 APFS 数据卷。

**以下格式化命令会清空 `darwin_var` 中的全部数据。首次安装时才执行。已有数据卷请按[升级说明](#12-升级)处理。**

```sh
python3 hackios-xnu-userland/tools/apfs/annfs-to-apfs.py --serial "$ANDROID_SERIAL" --format
```

## 10. 刷入引导镜像

确认第 6 节的镜像头版本与第 7 节试启成功的版本一致。从 Android 进入 Fastboot，先查询当前槽位。

```sh
adb -s "$ANDROID_SERIAL" reboot bootloader
fastboot -s "$ANDROID_SERIAL" getvar current-slot
```

**只刷入 Android 所在槽位的另一侧。** 如果无法确认当前槽位，停止刷写。

| 当前 Android 槽位 | 写入分区 | 激活槽位 |
| --- | --- | --- |
| `a` | `boot_b` | `b` |
| `b` | `boot_a` | `a` |

下面以 Android 在 `a` 槽为例。若当前为 `b`，按表格同时替换写入分区和激活槽位。每条命令成功后再执行下一条。

```sh
fastboot -s "$ANDROID_SERIAL" flash boot_b out/boot-ios.img
fastboot -s "$ANDROID_SERIAL" set_active b
fastboot -s "$ANDROID_SERIAL" reboot
```

## 11. 日常使用与切换

### 启动、切换与恢复

- 开机菜单倒计时 5 秒后自动**进入 iOS**。
- 要**切回 Android**，重启后在倒计时内用音量键选中「Android」，按电源键确认。
- **从 Android 切回 iOS** 时，有 root 权限的用户可以按[切槽步骤](plan/dual-boot-setup.md#51-android-侧切槽原理与接口选择)在手机上操作，回读确认目标槽位后再重启。使用电脑时可在 Fastboot 中执行 `fastboot -s "$ANDROID_SERIAL" set_active <iOS槽位>`，成功后执行 `fastboot -s "$ANDROID_SERIAL" reboot`。将占位符替换为 iOS 所在的 `a` 或 `b`。
- 要**从 iOS 退出到 Fastboot**，需在开机前用数据线连接电脑并保持连接。亮屏时用五指同时按住屏幕 1.5 秒，设备会保存数据并进入 Fastboot 调试模式。执行 `fastboot -s xnuloader reboot` 重启。

### 连接与共享

- 在「设置 → Wi-Fi」中加入网络，重启后会自动重连。
- **隔空投送**默认开启。打开 Wi-Fi 和蓝牙，从照片的分享菜单选择「隔空投送」。若对方看不到手机，可在控制中心临时选择「所有人（10 分钟）」。收到的图片可在「照片 → 图库」中查看。
- 使用**屏幕镜像**时，先把手机和 Mac 接入同一局域网，再在 Mac 的「系统设置 → 通用 → 隔空投送与连续互通」中打开「隔空播放接收器」。若两端使用不同的 Apple 账户，可在可信网络中[允许同一网络中的用户连接](https://support.apple.com/zh-cn/guide/mac-help/mchl6a407f99/mac)。打开手机「控制中心 → 屏幕镜像」，选择 Mac，在 Mac 上接受请求。结束时在手机的同一面板点「停止镜像」。
- 插入实体 SIM 卡后可使用 5G SA／LTE 移动数据、VoNR 通话和短信。

### 系统设置与应用

- [K90 控制](k90-control.md)随固件安装和更新，可调整充电、性能、显示和指纹样式，切换 USB 模式或选择单次安全启动。无根环境和插件默认关闭。[Apple 账户与 App Store 使用指南](apple-account-guide.md)
- 安装应用时，在「文件」中选中已解密的 `.ipa` 或 `.tipa`，从共享菜单用 TrollStore 打开。也可在 TrollStore 点右上角 `+`，选择「Install IPA File」。
- 在 TrollStore 的「Apps」中打开或卸载应用。可调试的应用还可以选「Open with JIT」。如需重建图标缓存，选择「Settings → Rebuild Icon Cache」。

## 12. 升级

### 升级 HackiOS

先备份个人数据，再按[升级说明](../CHANGELOG.md#1-升级说明)查找手机上已安装的版本，确认是否需要补齐系统文件、迁移或重建数据卷。重建会清空原有 iOS 数据。降级前也要核对数据卷兼容性。

如果只需更新引导镜像，按[第 6 节](#6-合成引导镜像)重新合成，再按[第 10 节](#10-刷入引导镜像)刷入。曾自行重封 v3 或 v4 镜像的设备，请使用带对应临时启动镜像的发布包，保留原先试启成功的镜像头版本。

新安装按第 4～10 节操作。此前的 `v0.3.x` 均可直接升级到 `v0.3.15`，包括已撤回的 `v0.3.14`。复用同一台手机的固件、Wi-Fi 出厂地址和 `ipsw/` 目录重新合成并刷入 `boot-ios.img`，保留原分区、系统盘和数据卷。Rootless 环境、软件包、Apple 账户登录状态、兼容包和已导入的 FairPlay 授权保存在数据卷或无根环境中，正常刷入引导镜像后会保留。

刷入本版后，内置的「K90 控制」随固件更新。打开「Apple 账户与 App Store」，如果页面提示更新兼容包，下载安装当前发布版本并按提示重启；已登录的 Apple 账户和已导入的 FairPlay 授权无需重新导入。Apple 账户与 App Store 仅支持 Rootless；当前若是 RootHide，需要先备份并清除，再安装 Rootless 环境、ElleKit 和兼容包。具体步骤与常见现象见 [Apple 账户、iCloud 与 App Store 使用指南](apple-account-guide.md)。

后续 `v0.3.x` 修订版默认同样只需重新合成并刷入引导镜像，分区、系统盘、数据盘和兼容包状态保留；只有该版发布说明明确要求时，才需要迁移数据卷、调整分区或重写系统盘。Apple Auth 兼容包与固件分开更新：只更新兼容包时在「K90 控制」中下载安装，不需要重新刷机；需要新内核、loader 或控制应用功能时再刷对应引导镜像。

### 更新 Android

- 系统内 OTA 会保留 iOS 分区和数据。完整包 OTA 会覆盖 iOS 引导镜像。更新后先确认 Android 当前槽位，再把 `boot-ios.img` 刷入新的闲置槽位并激活。详见[槽位轮换说明](plan/dual-boot-setup.md#6-android-系统内更新ota与槽位轮换)。
- **原厂线刷包的 `flash_all.sh` 会重建分区表，清空 Android 用户数据和全部 iOS 分区。**

## 13. 卸载

卸载会移除 iOS 分区，先备份需要保留的 iOS 数据。

1. 切回 Android，按[部署手册第 7 节](plan/dual-boot-setup.md#7-恢复原厂分区表)写回第 8 节备份的原分区表。重启后 `/data` 自动扩回原来的大小。
2. 从第 2 节的备份中选出与 iOS 槽位对应的原厂 `boot` 镜像，进入原厂 Fastboot 后刷回该槽位。

## 14. 已知问题

- 钥匙串类密钥已启用本机硬件绑定加密，但 K90 没有 Apple SEP，iOS 数据卷未启用原生逐文件数据保护，照片与普通应用文件仍可从数据分区离线读取。[保护范围](plan/2026-12-25-keychain-class-key-design.md)
- [功能支持情况](../README.md#2-支持状态) · [查看或反馈问题](https://github.com/iola1999/hackios-redmi-k90-annibale/issues)
