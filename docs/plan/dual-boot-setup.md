# 双系统分区与持久化部署手册

本文记录 REDMI K90（`annibale`）在 UFS LUN 0（`/dev/block/sda`）上划分 iOS 26 专用分区、写入系统盘与双启动 `xnuloader`，并在 iOS 26 与 Android 之间切换的步骤。

## 1. 分区规划

UFS LUN 0（`/dev/block/sda`）逻辑块大小为 4096 字节，原厂分区表末尾的 `userdata`（`/dev/block/sda34`，经 `dm-default-key` 映射为 `/dev/block/dm-55` 挂载到 `/data`）一直延伸到磁盘末尾。双系统部署从 `userdata` 尾部无损缩容出一块空间，新增三个分区（`darwin` 与 `darwin_var` 的类型 GUID 为 APFS Container `7C3457EF-0000-11AA-AA11-00306543ECAC`）：

- `darwin`（默认 `16 GiB`，Android 侧 `/dev/block/sda35`，XNU 侧 `/dev/ufs_darwin`）：存放原版未裁剪 iOS 26 系统镜像（`os.dmg` + `systemos.dmg` + `appos.dmg`，共 15.03 GB）或 `system26.apfs`，挂载为 iOS 26 只读系统盘。
- `darwin_var`（自定义大小，Android 侧 `/dev/block/sda36`，XNU 侧 `/dev/ufs_darwin_var`）：挂载为 `/private/var` 可写数据盘，经 `annibale_ufshc` 原生 `WRITE(10)` 落盘。分区为 APFS 容器时挂载其中的 Data 卷；早期安装是内核直写块持久化层 `ANNFS001`，可按第 4 节原地转为 APFS。
- `darwin_nvram`（32 MiB，划分区域的最后一段，Android 侧 `/dev/block/sda37`，XNU 侧 `/dev/ufs_darwin_nvram`）：开头是 NVRAM bank，16 MiB 处是 panic 日志，见[持久化 NVRAM](../analysis/2026-11-16-persistent-nvram.md)。`v0.1.4` 及更早版本划分的分区表没有这个分区，NVRAM 只在一次运行内有效，按第 4 节拆出。

不同整机存储容量可按需传入 `--var-gib` 调整划分大小；下文以 **256 GB 机型划分 120 GiB（16 GiB `darwin` + 104 GiB `darwin_var` 与 `darwin_nvram`）** 为例，512 GB／1 TB 等机型或不同空间分配需求请按实际情况填写 `--var-gib`，并以 `userdata-dual-carve.py` 根据本机 GPT 计算出的块数与 LBA 为准：

| 分区名 | Android 节点 | XNU 节点 | 256 GB 机型示例 LBA 范围 | 示例容量 | 用途 |
|---|---|---|---|---|---|
| `userdata` | `/dev/block/sda34` | `/dev/ufs_userdata` | `3518464..32584698` | 110.879 GiB | Android `/data` 分区（56,415 个 2 MB 主段） |
| `darwin` | `/dev/block/sda35` | `/dev/ufs_darwin` | `32584704..36779007` | 16.000 GiB | iOS 26 只读系统盘（存放 `os.dmg + systemos.dmg + appos.dmg` 或 `system26.apfs`） |
| `darwin_var` | `/dev/block/sda36` | `/dev/ufs_darwin_var` | `36779008..64033786` | 103.969 GiB | iOS 26 `/private/var` 可写数据盘（APFS，早期安装为 `ANNFS001`） |
| `darwin_nvram` | `/dev/block/sda37` | `/dev/ufs_darwin_nvram` | `64033787..64041978` | 32 MiB | NVRAM bank 与 panic 日志 |

## 2. 在线缩容与写入 GPT 分区表

Android 每次开机时，`fs_mgr` 会调用 `resize.f2fs` 将 `/data` 文件系统扩回 `userdata` 分区的大小，在线缩小 `/data` 与写回新 GPT 分区表因此必须在同一个 Android root 会话内连续完成，中途不要重启。

操作前确认 `/data` 剩余可用空间充足（`adb -s "$ANDROID_SERIAL" shell df -h /data`），并已按[分区备份与恢复](../backup/README.md)备份重要分区与个人数据。

下文的 `sda34`、`dm-55`、总块数和 LBA 都是测试机的值。在本机先用 `adb -s "$ANDROID_SERIAL" shell su -c "ls -l /dev/block/by-name/userdata"` 和 `adb -s "$ANDROID_SERIAL" shell su -c "grep ' /data ' /proc/mounts"` 查出 `userdata` 的分区节点与 `/data` 所在的 `dm` 节点，命令里的数值以这两条和 `userdata-dual-carve.py` 的输出为准。

```sh
# 1. 编译并推送在线缩容工具，读取本机 LUN 0 总块数并导出主备 GPT 表与 f2fs 超级块
bash hackios-xnu-kernel/tools/android/build.sh
adb -s "$ANDROID_SERIAL" root
adb -s "$ANDROID_SERIAL" push hackios-xnu-kernel/tools/android/f2fs-resize /data/local/tmp/f2fs-resize
adb -s "$ANDROID_SERIAL" shell chmod 755 /data/local/tmp/f2fs-resize
mkdir -p out/gpt-carve
BLOCKS=$(($(adb -s "$ANDROID_SERIAL" shell blockdev --getsize64 /dev/block/sda | tr -d '\r') / 4096))
adb -s "$ANDROID_SERIAL" shell "dd if=/dev/block/sda bs=4096 count=8" > out/gpt-carve/gpt-head.bin
adb -s "$ANDROID_SERIAL" shell "dd if=/dev/block/sda bs=4096 skip=$((BLOCKS - 8)) count=8" > out/gpt-carve/gpt-tail.bin
adb -s "$ANDROID_SERIAL" shell "dd if=/dev/block/dm-55 bs=4096 count=1" > out/gpt-carve/userdata-meta-before.bin

# 2. 生成新主备 GPT 表（--var-gib 104 为 256 GB 机型示例，其他容量机型按需调整）
python3 hackios-xnu-kernel/tools/userdata-dual-carve.py out/gpt-carve --root-gib 16 --var-gib 104

# 3. 按脚本输出的 Execution Sequence 块数与 seek 偏移执行缩容并写回主备 GPT 表
#    （下述数值为 256 GB 机型 64041984 块示例，其他容量机型请替换为脚本实际打印的命令）
adb -s "$ANDROID_SERIAL" shell "/data/local/tmp/f2fs-resize /data 29065728"
adb -s "$ANDROID_SERIAL" push out/gpt-carve/gpt-head.new /data/local/tmp/gpt-head.new
adb -s "$ANDROID_SERIAL" push out/gpt-carve/gpt-tail.new /data/local/tmp/gpt-tail.new
adb -s "$ANDROID_SERIAL" shell "dd if=/data/local/tmp/gpt-head.new of=/dev/block/sda bs=4096 skip=2 seek=2 count=2 conv=notrunc,fsync"
adb -s "$ANDROID_SERIAL" shell "dd if=/data/local/tmp/gpt-head.new of=/dev/block/sda bs=4096 skip=1 seek=1 count=1 conv=notrunc,fsync"
adb -s "$ANDROID_SERIAL" shell "dd if=/data/local/tmp/gpt-tail.new of=/dev/block/sda bs=4096 skip=4 seek=64041980 count=4 conv=notrunc,fsync"
```

如果工作目录里同时放了 `segment_info-before.txt` 且 `userdata-dual-carve.py` 报 `segments past new boundary` 退出，表示待划出区域对应的 f2fs 尾部主段里还有有效数据块，直接缩容会丢失这部分数据。遇到这种情况时，可以先在 Android 下清理 `/data` 空间后执行 `fstrim /data` 并等待 f2fs GC 腾空尾部主段再重新导出 `segment_info-before.txt`，也可以改用更小的 `--var-gib`（如 `--var-gib 48`）避开尾部占用，或在备份后格式化 `userdata` 再重新划分。

部分第三方 Android 17 ROM 的 SELinux 策略会拒绝 root 进程对 `/dev/block/sda`（`vendor_gpt_block_device`）的裸写，且内核禁止 `setenforce 0`。遇到 `Permission denied` 时，需先通过 Magisk 模块的 `sepolicy.rule` 为对应 root 域放行 `vendor_gpt_block_device` 和 `block_device` 的块设备读写与 `ioctl` 权限后再写入；如果分段写入主备 GPT 在第二段被拒，可改为单次 `dd` 写入主表前 4 块（`LBA 0..3`）和备表末尾 8 块，并在写入后整段读回比对校验。

## 3. 写入 iOS 系统盘

`darwin` 分区支持直接写入苹果原版未裁剪的 3 个 iOS 26 APFS 容器镜像（`os.dmg` 9.76 GB、`systemos.dmg` 5.26 GB、`appos.dmg` 14.68 MB，按 4096 字节块边界顺序拼接，总计 15.03 GB），也支持写入合成单容器镜像 `system26.apfs`。未重启前以脚本输出的 `darwin` 起始 LBA 为 `seek`（256 GB 机型示例为 `32584704`），重启后可直接按块偏移写入 `/dev/block/by-name/darwin`（`/dev/block/sda35`）：

```sh
# 写入苹果原版未裁剪三容器镜像（os.dmg @ LBA+0, systemos.dmg @ LBA+2382336, appos.dmg @ LBA+3666944）
IPSW_DIR=hackios-xnu-kernel/out/ipsw/v57/26
adb -s "$ANDROID_SERIAL" push "$IPSW_DIR/os.dmg" /data/local/tmp/os.dmg
adb -s "$ANDROID_SERIAL" shell "dd if=/data/local/tmp/os.dmg of=/dev/block/sda bs=4096 seek=32584704 conv=notrunc,fsync && rm -f /data/local/tmp/os.dmg"
adb -s "$ANDROID_SERIAL" push "$IPSW_DIR/systemos.dmg" /data/local/tmp/systemos.dmg
adb -s "$ANDROID_SERIAL" shell "dd if=/data/local/tmp/systemos.dmg of=/dev/block/sda bs=4096 seek=$((32584704 + 2382336)) conv=notrunc,fsync && rm -f /data/local/tmp/systemos.dmg"
adb -s "$ANDROID_SERIAL" push "$IPSW_DIR/appos.dmg" /data/local/tmp/appos.dmg
adb -s "$ANDROID_SERIAL" shell "dd if=/data/local/tmp/appos.dmg of=/dev/block/sda bs=4096 seek=$((32584704 + 3666944)) conv=notrunc,fsync && rm -f /data/local/tmp/appos.dmg"
```

## 4. 建立数据卷

`darwin_var` 是 APFS 容器，内核把其中的 Data 卷挂载为 `/private/var`。下面的脚本在 Android 下经 adb 执行，需要 root（`su`）。写入分区表后要先重启一次 Android，`/dev/block/by-name/darwin_var` 和 `darwin_nvram` 出现后再执行。

新装时用 `--format` 建空的 APFS 数据卷。分区表里有 `darwin_nvram` 时容器覆盖整个 `darwin_var`。脚本先把分区前 512 MiB 保存到 `BACKUP_DIR`（默认 `out/annfs-to-apfs`），分区原有内容全部丢弃，这一步只用到 Python。

```sh
python3 hackios-xnu-userland/tools/apfs/annfs-to-apfs.py --serial "$ANDROID_SERIAL" --format
```

`v0.1.2`～`v0.1.4` 建的数据盘是内核直写块持久化层 `ANNFS001`，不带参数执行同一个脚本原地转为 APFS。脚本把分区前 512 MiB 与末尾 32 MiB 保存到 `BACKUP_DIR`，在本机建 APFS 元数据，文件数据留在原处，只写回前 512 MiB。原理与校验见[可写 APFS §7](../analysis/2026-11-16-apfs-write-path.md#7-分区末尾与迁移)。

```sh
python3 hackios-xnu-userland/tools/apfs/annfs-to-apfs.py --serial "$ANDROID_SERIAL"
# 回到转换前的 ANNFS001：用上一步打印的备份文件
python3 hackios-xnu-userland/tools/apfs/annfs-to-apfs.py --serial "$ANDROID_SERIAL" --rollback out/annfs-to-apfs/darwin_var-head-<时间>.img
```

- 转换要用 `apfs-tool`。Release 包的 `hackios-xnu-userland/tools/apfs/prebuilt/` 里有 macOS 13 及以后版本（arm64、x86_64）和 Linux（x86_64、aarch64）的预编译版本。从源码仓库执行时脚本用 `tools/apfs/build-tool.sh` 现场编译，需要 C 编译器和 zlib，Linux 上还要 OpenSSL。
- 本机能编译 apfsck（需要 git、make 和 C 编译器）时，脚本用它检查新容器，检查不通过时不写回；编译不了时跳过检查继续转换。
- `v0.1.0`／`v0.1.1` 建的数据盘是 `RDWFS001`，脚本不能转换，用 `--format` 重建，数据盘里的应用和设置会清空。

已有 `darwin_nvram` 时容器覆盖整个 `darwin_var`。没有时（`v0.1.4` 及更早版本划分的分区表）容器比分区小 32 MiB，转换或 `--format` 之后在同一个 Android root 会话里把这一段拆成 `darwin_nvram`：读出 LUN 0 的 GPT 和 `darwin_var` 块 0，生成新表，再按脚本打印的 `dd` 命令写回主备 GPT，重启 Android 后生效。工具检查块 0 的 APFS 容器止于新的分区末尾，`ANNFS001` 分区会被拒绝。测试机的执行记录见[持久化 NVRAM §7](../analysis/2026-11-16-persistent-nvram.md#7-改写测试机-gpt-与刷写-loader)。

```sh
mkdir -p out/gpt-nvram
BLOCKS=$(($(adb -s "$ANDROID_SERIAL" shell su -c "blockdev --getsize64 /dev/block/sda" | tr -d '\r') / 4096))
adb -s "$ANDROID_SERIAL" exec-out su -c "dd if=/dev/block/sda bs=4096 count=8 2>/dev/null" > out/gpt-nvram/gpt-head.bin
adb -s "$ANDROID_SERIAL" exec-out su -c "dd if=/dev/block/sda bs=4096 skip=$((BLOCKS - 8)) count=8 2>/dev/null" > out/gpt-nvram/gpt-tail.bin
adb -s "$ANDROID_SERIAL" exec-out su -c "dd if=/dev/block/by-name/darwin_var bs=4096 count=1 2>/dev/null" > out/gpt-nvram/darwin_var-block0.bin
python3 hackios-xnu-kernel/tools/userdata-dual-carve.py out/gpt-nvram --split-nvram
```

转换后只能启动支持 APFS 数据卷的内核。旧内核的 ramfs 拒绝挂载这个分区，init 停在 launchd 之前；需要换回旧内核时先执行 `--rollback`。回退只适合在转换后不久使用：APFS 下删除文件释放的块可能被之后的写入复用，回退后 ANNFS 中原来使用这些块的文件内容会损坏。

启用 S35 共享 extent 写时复制（内核 `175179f7` 及之后版本）后，`darwin_var` 会包含引用计数 `>= 2` 的共享块，禁止再用 `v0.3.5`（`7e4c7dcd`）及更早的无 S35 内核读写挂载该分区；升级或切回旧内核前的兼容规则见[可写 APFS §5.3](../analysis/2026-11-16-apfs-write-path.md#53-s35-与旧内核的兼容性不变量及防混挂约束2026-12-27)。

## 5. 刷入双启动 loader 与切换系统

REDMI K90 采用 A/B 双槽位设计，当前正在运行的 Android 可能位于 `a` 槽或 `b` 槽。独立双系统引导镜像（[开发指南](../development.md) §8 的 `boot-a-ios.img`，或 Release 用户合成的 `boot-ios.img`，含已链接 `ath12k.o` 的内核、带 Wi-Fi 固件的 `root.apfs` 与 `loader-phone.efi`）应刷入与当前 Android 相对的**闲置槽位**（若 Android 在 `b` 槽则刷入 `boot_a`；若 Android 在 `a` 槽则刷入 `boot_b`）：

```sh
adb -s "$ANDROID_SERIAL" reboot bootloader
fastboot -s "$ANDROID_SERIAL" getvar current-slot   # 查看当前 Android 所在槽位（a 或 b）

# 将 <loader_slot> 替换为与当前 Android 相对的闲置槽位（例如 Android 在 b 槽则取 a，Android 在 a 槽则取 b）：
fastboot -s "$ANDROID_SERIAL" flash "boot_<loader_slot>" "$LOADER_IMG"
fastboot -s "$ANDROID_SERIAL" set_active "<loader_slot>"
fastboot -s "$ANDROID_SERIAL" reboot
```

`xnuloader` 和 Android 助手读取 `boot_a`、`boot_b` 的前 8192 字节。旧版 v1 以页首的 gzip 标记识别。v3、v4 使用 4096 字节页，要求头部大小与版本相符、保留字段为零、系统版本非零、命令行为 `hackios.loader=xnuloader` 且内核段为 gzip。Android 侧要求 v4 头和未压缩内核的 arm64 Image 标记。

只有两侧分别识别为 loader 与 Android 时才确定槽位。两侧相同、读取失败或镜像身份不明时，菜单不显示槽位，loader 保留原槽位属性并拒绝刷写，「Boot Android」直接重启到当前活动槽。临时引导时活动槽可能仍是 Android。手工重封的无标识 v3、v4 需要用新发布包重新合成，见[体验说明 §12](../user-guide.md#12-升级)。

刷入后的启动与切换方式见[引导目标切换 SOP](device-boot-target-sop.md)。

- **日常开机进 iOS 26**：按电源键开机，`xnuloader` 自动维护自身槽位的 `slot-retry-count`，显示启动菜单并倒计时 5 秒；倒计时结束后自动加载内核、挂载 `darwin` 与 `darwin_var` 进入 iOS 26 桌面。
- **从开机菜单切回 Android 或调试模式**：在 5 秒倒计时内按音量上／下键移动光标，按电源键确认，可选「Boot iOS 26」、「Boot Android」（自动将活动槽位切换到另一侧的 `android_slot` 并重启）或「USB Fastboot Debug Mode」。
- **从 Android 切回 iOS 26**：可安装无 Gradle 的 Android Root 双系统伴侣（[tools/android-companion/README.md](../../tools/android-companion/README.md)），自动探测 `xnuloader` 槽位并在确认后执行切槽与重启；发布包准备也可配合单文件纯 Go 工具 [tools/k90prep/README.md](../../tools/k90prep/README.md)。
- **命令行切槽回 iOS 26**：在 Android root 终端或 `adb shell` 中优先经 Stable AIDL `IBootControl` 将活动槽位切到 `xnuloader` 所在槽位（`0` 对应 `a` 槽、`1` 对应 `b` 槽），回读确认生效后再重启（详见下节 §5.1）；无 root 或使用电脑时可在 FASTBOOT 模式下执行 `fastboot -s "$ANDROID_SERIAL" set_active <loader槽位> && fastboot -s "$ANDROID_SERIAL" reboot`，或在 TWRP「重启 → 切换槽位」中切换。

### 5.1 Android 侧切槽原理与接口选择

在 Android 开机状态下从命令行切回 `xnuloader` 槽位，统一以系统原生 `/system/bin/service` 调用 Stable AIDL `android.hardware.boot.IBootControl/default` 为主路径，同时遵循回读校验与槽位无关原则。

- **原厂固件缺省不含 `bootctl`**：AOSP 中 `bootctl` 属于 `userdebug`／`eng` 调试工具，K90 量产 `user` 固件不含 `/system/bin/bootctl` 与 `/vendor/bin/bootctl`，未单独安装时直接提示命令不存在。
- **旧版 root 自带 `bootctl` 与 AIDL HAL 不匹配**：在 KernelSU 环境下，`su -c 'which bootctl'` 命中 `/data/adb/ksu/bin/bootctl`，它是旧版 HIDL 客户端，仅查询 `android.hardware.boot@1.0`。K90（SM8750，HyperOS 3／4）已迁移至 Stable AIDL（`lshal | grep -i boot` 为空，仅 `service list` 注册 `android.hardware.boot.IBootControl/default`），调用旧 `bootctl` 会报 `Error getting bootctrl v1.0 module.`（退出码 70，见 [#10](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/10)）。
- **AIDL `IBootControl` 调用与事务编号**：`service call` 经 Binder 直接调用高通 Boot Control HAL，底层与 OTA 更新一样同步改写 GPT 槽位属性／GUID 及 UFS Boot LUN，且只依赖系统自带 `/system/bin/service`，在 HyperOS 3／4 与各类 root 管理器（Magisk／KernelSU／APatch）上通用。`android.hardware.boot.IBootControl` 声明 `@VintfStability`，事务编号按接口声明顺序冻结不变：`1` 对应 `getActiveBootSlot()`，`9` 对应 `setActiveBootSlot(i32 <slot>)`（`0` 为 `a` 槽，`1` 为 `b` 槽）。
- **必须做回读校验**：`/system/bin/service call` 即使在 Binder 返回权限或服务异常时，进程退出码仍为 `0`，脚本和手工命令不得依赖退出码直接 `reboot`。切槽后应再次调用事务 `1` 检查返回 Parcel 的第二个 32 位十六进制字（`00000000` 为 `a` 槽，`00000001` 为 `b` 槽），确认与目标槽位一致后再重启：

```sh
# 将 <target_idx> 替换为 xnuloader 所在槽位编号：a 槽取 0，b 槽取 1
su -c 'service call android.hardware.boot.IBootControl/default 9 i32 <target_idx>'
su -c 'service call android.hardware.boot.IBootControl/default 1'
# 确认输出第二个 32 位十六进制字已变为 00000000（a 槽）或 00000001（b 槽）后重启：
su -c 'reboot'
```

- **不要写死 A/B 槽位方向**：社区脚本若把 `a` 槽写死为 Android、`b` 槽写死为 iOS，在反向布局的设备上会切错方向。自定义脚本与伴侣工具应先读取 `getprop ro.boot.slot_suffix`（或按 `boot_a`／`boot_b` 镜像头识别 `xnuloader`）自动算出对侧目标编号，再执行事务 `9` 与事务 `1` 校验。
- **无 root 或异常恢复兜底**：有电脑时走 LK Fastboot（`adb reboot bootloader` → `fastboot set_active <loader_slot>` → `fastboot reboot`，与 `tools/k90auto/recover-loader.py` 一致，不依赖 Android HAL 或 root）；无电脑且已刷第三方 Recovery 时可在 TWRP「重启 → 切换槽位」中切换。

## 6. Android 系统内更新（OTA）与槽位轮换

Android 的 Virtual A/B 系统更新（`update_engine`）在后台将新版本系统写入当前的**闲置槽位**，并在重启后将活动槽位切换到新槽位。对双系统分区与引导的具体影响分以下四类。

- **iOS 分区与用户数据完全保留**：系统内 OTA（`update_engine`）只更新 A/B 槽位固件分区（`boot_a/b`、`init_boot_a/b`、`vendor_boot_a/b`、`dtbo_a/b`、`vbmeta_a/b` 等）与 `super` 动态分区（快照 COW 文件暂存在 `/data/gsi/ota`），不会刷写 `gpt_both0.bin`。重启时 Android `fs_mgr` 的 `resize.f2fs` 仅按当前 GPT 表中 `userdata`（`sda34`）的起止块数对齐文件系统，因此 UFS LUN 0 上的 `darwin`（`sda35`）、`darwin_var`（`sda36`）与 `darwin_nvram`（`sda37`）分区及 iOS 26 持久化数据不受影响。
- **增量 OTA 更新**：`update_engine` 会校验源槽位（当前 Android 槽位，若已刷入 Magisk／KernelSU 则 `boot` 或 `init_boot` 哈希已变）及部分目标槽位分区的原厂哈希，校验不通过会拒绝安装。若要安装增量 OTA，需先恢复原厂未修改的 `boot`／`init_boot` 镜像；日常升级建议直接在系统更新中下载并安装**完整包 OTA（Full ROM）**。
- **完整包 OTA 更新与恢复双启动步骤**：
  1. `update_engine` 会直接把新版本 Android 的 `boot`、`init_boot`、`vendor_boot`、`super` 等写入原先存放 `xnuloader` 的闲置槽位（例如原 Android 在 B 槽、HackiOS 在 A 槽时，完整 OTA 会把新 Android 写进 A 槽并覆盖 `boot_a` 中的 `xnuloader`；两侧互换时同理）。
  2. 若当前 Android 已 Root 且希望更新后保留 Root，在系统更新提示「立即重启」前，先打开 Magisk／KernelSU 选择「安装到未使用的槽位（OTA 后）」。
  3. 重启进入新版本 Android（此时活动槽位已轮换到新槽位，原 Android 槽位退为闲置槽位），等待系统后台完成 Virtual A/B 快照合并（`update_engine` 状态回到 idle）。
  4. 查询 `getvar current-slot` 确认退下来的新闲置槽位 `<new_loader_slot>`，将 `xnuloader` 镜像刷入 `boot_<new_loader_slot>` 并切槽（`fastboot -s "$ANDROID_SERIAL" flash "boot_<new_loader_slot>" "$LOADER_IMG" && fastboot -s "$ANDROID_SERIAL" set_active "<new_loader_slot>"`），即可恢复双启动。
- **原厂 Fastboot 线刷包（`flash_all.sh`）**：原厂线刷脚本会刷写 `gpt_both0.bin` 重建 LUN 0 分区表并执行 `fastboot erase userdata`，这会抹除 `darwin`、`darwin_var` 与 `darwin_nvram` 分区。日常升级不要执行未裁剪 `gpt_both0.bin` 的 `flash_all.sh`。

## 7. 恢复原厂分区表

如需移除 `darwin`、`darwin_var` 与 `darwin_nvram` 并把空间归还给 Android `userdata`，在 Android root shell 下将第 2 节备份的 `out/gpt-carve/gpt-head.bin` 与 `out/gpt-carve/gpt-tail.bin` 按相同 `dd` 偏移写回 `/dev/block/sda`，随后重启 Android，系统 `fs_mgr` 的 `resize.f2fs` 会自动将 `/data` 扩回完整分区大小。
