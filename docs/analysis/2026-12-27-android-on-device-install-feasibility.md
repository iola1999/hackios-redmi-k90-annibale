# 纯 Android（解锁 + Root）从零刷入 K90 HackiOS 的可行性评估（2026-12-27）

[体验说明](../user-guide.md) · [双系统部署手册](../plan/dual-boot-setup.md) · [引导目标切换 SOP](../plan/device-boot-target-sop.md) · [`k90prep` 与 Android 伴侣设计](../plan/2026-12-27-k90prep-companion-and-dualboot-share.md)

适用于 REDMI K90（`annibale`、SM8750）、XNU 12377 与 iOS 26.6.2（`23G90`）。本文评估在设备已解锁 Bootloader 并取得 Android root 权限的前提下，脱离电脑、基于官方 Release 预构建包从零完成本项目安装的可行性与边界。本轮只依据仓库源码与既有文档做静态核查，尚未在真机执行纯 Android 首装流程。

## 1. 结论

基于官方 Release 预构建包时，在已解锁并具备 root 权限的纯 Android 设备上从零刷入并启动 iOS 26 **主链路可行**。从缩容分区、写入系统盘与初始化数据卷，到本机提取固件合成 `boot-ios.img` 并写盘切槽，全链路底层都不依赖外部主机。

现有发布包脚本目前不能零改动直接在裸 Android 上运行。[assemble.py](../../tools/release/assemble.py) 与 [annfs-to-apfs.py](../../hackios-xnu-userland/tools/apfs/annfs-to-apfs.py) 按主机侧 `adb` 与 `fastboot` 编写，且裸 Android 缺少 Python 3.10+、`7zz` 23+ 和 `lzfse`，需要通过 Termux 适配或封装独立 `arm64` 工具完成编排。

单机纯 Android（无电脑、无第二台 OTG 主机）存在明确边界，集中在屏幕兼容性预检与异常救砖，以及 USB 调试日志和源码构建。具体分级见下表。

| 能力范围 | 评估结果 | 说明 |
|---|---|---|
| 下载与校验 Release、下载并解密 Apple IPSW | ✅ 可行（需补 `lzfse`） | [k90prep](../../tools/k90prep/README.md) 已实现纯 Go 零依赖校验、Range 下载与 HPKE 解包，仅 LZFSE 解码需附带静态 `arm64` 版 `lzfse` |
| 提取本机固件、合成 `root.apfs` 与 `boot-ios.img` | ✅ 可行（需补 Python 与 `7zz`） | 除 `7zz` 23+ 与 `lzfse` 外，固件提取、二进制补丁重签、APFS 打包、原生 USB 注入与 AVB 封装均为纯 Python 标准库 |
| 在线缩容 `/data`、写 GPT、写 `darwin` 与初始化 `darwin_var` | ⚠️ 可行，需控顺序与保活 | 原本即在 Android root 下执行；纯单机须先缩容重启再下载 IPSW，并防止后台被杀中断写入窗口 |
| 直接写入闲置 `boot` 槽位并在 Android 侧切槽 | 🔍 可行，首装链路待真机实测 | 96 MiB 完整镜像 `dd` 与 `fastboot flash` 落盘一致；切槽可走 HIDL `bootctl` 或 HyperOS 4 AIDL `IBootControl` |
| 不修改闪存的临时屏幕预检（`fastboot boot`） | ❌ 单机不可行 | 高通 LK 的 `fastboot boot` 需外部主机经 USB 下发；强行写盘试启存在黑屏后无法自动回退的风险 |
| 刷坏或黑屏后的单机救砖、USB 日志与源码构建 | ❌ 单机不可行 | LK Fastboot 无本机客户端，原厂 Recovery 不支持切槽；USB 调试与源码编译均需电脑 |

## 2. 逐环节可行性核查

按[体验说明](../user-guide.md)与[双系统部署手册](../plan/dual-boot-setup.md)的安装顺序，逐阶段核对纯 Android root 环境下的实现条件与源码依据。

| 阶段 | 状态 | 纯 Android 实现条件与源码依据 |
|---|---|---|
| 1. 备份原厂分区与 GPT | ⚠️ 需外置备份 | Android root 可直接 `dd` 读出 `boot_a/b`、`init_boot_a/b`、`vendor_boot_a/b`、`dtbo_a/b`、`modem_a`、校准分区及 LUN 0 首尾各 8 块 GPT（见[分区备份与恢复](../backup/README.md)）。备份不能仅留存于 `/data`，必须先拷出至 Type-C U 盘或外部存储，避免缩容或写 GPT 出错时连同备份丢失 |
| 2. 下载 Release 与 IPSW 并解密 | ✅ 可行（需 `lzfse`） | [k90prep](../../tools/k90prep/README.md) 使用纯 Go 标准库（`CGO_ENABLED=0`），可直接交叉编译为 `linux/arm64` 静态二进制运行，覆盖 Release 清单校验、ZIP64 HTTP Range 断点下载与 RFC 9180 HPKE 密钥解包。[aea.py](../../tools/ipsw/aea.py) 与 [usb_macho.py](../../hackios-xnu-kernel/tools/usb_macho.py) 的 LZFSE 解码可在 Termux 编译或内置静态 `arm64` 版 `lzfse` |
| 3. 读取本机固件与出厂 Wi-Fi MAC | ✅ 可行 | `/odm/firmware/gen80000_zap.mbn`、`vpu35_4v.mbn`、`/odm/lib64/camera/*.bin`、`/dev/block/by-name/modem_a`、`/dev/block/by-name/bluetooth_a` 与 `ethtool -P wlan0` 均在本机直接访问，省去 `adb pull`。现有 [assemble.py](../../tools/release/assemble.py) 的 `wifi-mac` 子命令写死了 `adb` 调用，本机模式直接执行 `ethtool -P wlan0` 写入即可 |
| 4. 合成 `root.apfs` 与 `boot-ios.img` | ✅ 可行（需 Python 与 `7zz`） | 核对 [assemble.py](../../tools/release/assemble.py) 全部子步骤，除读取 DMG 内 APFS 文件与 `var.skel` 依赖 `7zz` 23+ 外，其余脚本均为纯 Python 标准库，细节见 §2.1。在 Termux 安装 `python` 与 `7zip`，或内置静态 `arm64` 版 `7zz` 即可跑通 |
| 5. 临时内存试启检验屏幕 | ❌ 单机不可行 | `fastboot boot payload/loader-shell.img` 依赖电脑向 LK 下发临时镜像。Android 本机无法触发 LK 从内部存储直接 RAM 启动，详情见 §3.1 |
| 6. 在线缩容 `/data` 与写 LUN 0 GPT | ⚠️ 需控顺序与保活 | [f2fs-resize](../../hackios-xnu-kernel/tools/android/f2fs-resize.c) 本身为静态无 libc 的 `aarch64` Linux 二进制，直接调用 `F2FS_IOC_RESIZE_FS`；[userdata-dual-carve.py](../../hackios-xnu-kernel/tools/userdata-dual-carve.py) 为纯 Python 标准库。纯单机须避免提前把大镜像落到 `/data` 尾部，并在同一开机周期内连续完成缩容与 GPT 写回，见 §4.1、§4.3 |
| 7. 写入 `darwin` 与建空 `darwin_var` | ✅ 可行 | 重启 Android 待分区节点出现后，直接本机 `dd` 写入 `os.dmg`、`systemos.dmg`、`appos.dmg` 至 `/dev/block/by-name/darwin`（4 KiB 块偏移 `0`、`2382336`、`3666944`），省去经 USB 推送 15.03 GB。[annfs-to-apfs.py](../../hackios-xnu-userland/tools/apfs/annfs-to-apfs.py) 的 `--format` 新装路径只调用纯 Python `mkapfs.py` 生成前 512 MiB APFS 容器元数据，去掉 `adb` 包装即可本机写入；旧版 `ANNFS001` 迁移所需的 `apfs-tool-Linux-aarch64` 在 Release 中也已是静态链接 |
| 8. 刷入闲置 `boot` 与切槽启动 | 🔍 待真机实测 | 闲置槽位 `boot_a` 或 `boot_b` 可在 Android root 下用 `dd` 直接写入 96 MiB 镜像，并经 `bootctl` 或 AIDL `IBootControl` 切槽重启，细节见 §2.2 |

### 2.1 镜像合成链路的底层依赖

核对 [assemble.py](../../tools/release/assemble.py) 与 [build-release.py](../../tools/release/build-release.py) 引入的全部脚本，除 `7zz` 与 `lzfse` 外其余均为纯 Python 标准库。

- **纯 Python 标准库脚本（无需外部二进制与 C 扩展）**：`mk-fw-wifi.py`、`mk-fw-bt.py`、`camsensor.py`、`camtuning.py`、`mkapfs.py`、`full-system.py`、`mkstandalone.py`（配合 `--no-lz4`）、[reseal-loader-img.py](../../hackios-xnu-kernel/tools/reseal-loader-img.py)、`mkbootimg.py` 与 `usb_inject.py inject`。
- **二进制补丁与重签**：[mkcommcenter.py](../../hackios-xnu-userland/userland/mkcommcenter.py) 与 [package_bluetooth.py](../../tools/k90auto/package_bluetooth.py) 在纯 Python 中原地重算 CodeDirectory 页哈希，不依赖 macOS `codesign` 或 `ldid`。
- **AVB 页脚封装**：[reseal-loader-img.py](../../hackios-xnu-kernel/tools/reseal-loader-img.py) 调用 [avbtool.py](../../hackios-xnu-kernel/prebuilt/avb/avbtool.py) 时传入 `--algorithm NONE` 与固定原厂盐值，不调用外部 `openssl`。
- **仅有的两项原生二进制依赖**：解包 `os.dmg`、`systemos.dmg`、`appos.dmg` 内的指定文件与目录列表依赖 `7zz` 23+；解密 AEA1 与解压 IM4P `kernelcache` 依赖 `liblzfse` 或 `lzfse` 可执行程序。两者均有公开源码，均可在 Android `aarch64` 侧直接运行。

### 2.2 闲置 `boot` 分区写入与 Android 侧切槽

- **直接写入闲置槽位**：`boot_a` 与 `boot_b` 位于 UFS LUN 4（`sde`），不在硬件只读的 Boot LUN 1／2（`xbl` 所在）。Magisk 与 KernelSU 的「OTA 后安装到未使用槽位」同样在 Android root 下直接写入闲置 `boot`／`init_boot` 分区。
- **AVB 页脚等价性**：[reseal-loader-img.py](../../hackios-xnu-kernel/tools/reseal-loader-img.py) 生成的 `boot-ios.img` 填满全部 96 MiB（100,663,296 字节），末尾自带合法的 `AVBf` 页脚与对应 `AVB0` 块，避免触发 [引导目标切换 SOP §4](../plan/device-boot-target-sop.md#4-常见问题与注意事项均为实测) 第 7 条的 ABL 校验拒启。用 `dd` 全量覆盖闲置 `boot` 分区并核对 96 MiB SHA-256，落盘字节与 `fastboot flash` 完全相同。
- **Android 侧切槽**：[体验说明 §11](../user-guide.md#11-日常使用与切换) 与 [RootCommands.java](../../tools/android-companion/src/org/hackios/k90/companion/RootCommands.java) 已列出 HyperOS 3 的 `bootctl set-active-boot-slot <idx>` 以及 HyperOS 4／Android 17 的 AIDL 回退命令 `service call android.hardware.boot.IBootControl/default 9 i32 <idx>`。高通 BootControl HAL 在切换活动槽位时同步维护 LUN 4 与 LUN 0 的 A/B `PartitionTypeGUID`、槽位重试计数以及 UFS Boot LUN（`bBootLunEn`）。
- **槽位对称性**：[slot_choice.h](../../hackios-xnu-kernel/xnuloader/slot_choice.h) 按 `boot_a` 与 `boot_b` 头部格式（header v1 加 gzip 内核对 header v4）动态判定 loader 槽位与 Android 槽位，不要求固定使用 `a` 槽或 `b` 槽。
- **待实测项**：[k90prep 与 Android 伴侣设计](../plan/2026-12-27-k90prep-companion-and-dualboot-share.md) 已注明 `k90-companion.apk` 尚未在真机验收；「全程不进 LK Fastboot、直接 `dd` 写闲置 `boot` 后以 `IBootControl` 首次切入新刷入的 `boot-ios.img`」这条首装组合链路目前没有真机执行记录，标为 `🔍 未验证/待确认`。

## 3. 纯单机无法做到的事项

脱离电脑且没有第二台支持 OTG Fastboot 的设备时，五类操作存在硬性限制。

1. **无法不修改闪存直接试启 `loader-shell.img` 检验屏幕**：
   - [体验说明 §14 已知问题](../user-guide.md#14-已知问题)说明当前仅在一台 256 GB REDMI K90 上完成完整验证，不同屏幕批次或 512 GB／1 TB 机型在改写分区前必须先用 `fastboot boot payload/loader-shell.img` 从内存试启确认开机菜单可见。
   - 纯 Android 无法让 LK 从内部存储 RAM 启动临时镜像。若改为写入闲置 `boot` 分区再切槽试机，一旦屏幕黑屏，[loader_06_usb_entry.inc](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc) 会在 5 秒倒计时后调用 `slot_maintain_current()` 将 loader 槽位重置为 `active=1, tries=7, successful=1`，高通 LK 的重试耗尽自动回退机制随之失效，单机只能尝试在 5 秒窗口内盲按音量下与电源键切回 Android。
2. **刷机异常或黑屏后缺乏单机救砖通道**：如果出现屏幕不兼容黑屏、开机菜单按键失效、误覆盖当前 Android `boot` 槽位、双槽均为 loader（[slot_choice.h](../../hackios-xnu-kernel/xnuloader/slot_choice.h) 拒绝切槽），或者缩容与写 GPT 中途出错导致 `/data` 无法挂载，设备虽然可通过按键进入 LK Fastboot，但单机环境下没有客户端能发送 `fastboot set_active` 或 `fastboot flash`，小米原厂 Recovery 也不支持 A/B 切槽或写回 GPT。提前安装支持切槽的第三方 Recovery（如 TWRP）仅可部分缓解切槽类故障，超出纯原厂系统范围。
3. **无法使用 USB 调试通道、抓早期日志与五指退回驻留**：`fastboot -s xnuloader oem log`、`oem screenshot`、`oem stop`、`oem recovery` 全部依赖外部 USB 主机。未连接电脑时，亮屏五指长按 1.5 秒退回驻留手势被禁用（[引导目标切换 SOP §2](../plan/device-boot-target-sop.md#2-五条切换路径)），内核异常返回后 [loader_06_usb_entry.inc](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc) 也会直接复位重启而不停留在 Fastboot。首次启动若在 panic 日志落盘到 `darwin_nvram`（16 MiB 偏移）之前停住，单机拿不到任何早期日志。
4. **无法从源码构建内核、用户态或 UEFI**：[开发指南](../development.md) 中的 XNU 12377 内核、arm64e iOS 用户态与 Metal 驱动强依赖 macOS（Xcode、iOS SDK）与 Docker，Mu-Silicium UEFI 同样需主机工具链构建。纯 Android 只能组装官方 Release 预构建包，遇到新屏幕批次需要提取本机设备树重编 UEFI 时，单机无法完成。
5. **前置解锁与首次获取 root 仍依赖外部设备**：本文以「已解锁 + 已 root」为起点。若从原厂未解锁设备起步，小米 Bootloader 解锁与首次刷入修补后的 `init_boot` 获取 Magisk 或 KernelSU 仍需电脑或外部 OTG 主机。

## 4. 纯 Android 实现中的关键工程约束

在纯 Android 落地基于 Release 的安装编排时，有四项与主机刷机不同的工程约束必须处理。

1. **必须先缩容重启再下载 IPSW，避免空间峰值与 f2fs 尾部占用冲突**：
   - 主机安装模式下三镜像存放在电脑磁盘，手机端仅在写入时暂存单个最大 9.76 GB 的 `os.dmg`。纯单机模式下若先在 `/data` 下载并解密约 15～22 GB 文件再执行缩容，f2fs 极易把大文件分配到 `userdata` 尾部主段，触发 [userdata-dual-carve.py](../../hackios-xnu-kernel/tools/userdata-dual-carve.py) 报 `segments past new boundary` 拒绝缩容。
   - 正确顺序为先外置备份并完成 `/data` 在线缩容、写 GPT 与重启 Android，再下载 IPSW。若进一步将合成编排改为「逐个镜像解密后立即 `dd` 写入 `/dev/block/by-name/darwin` 对应偏移，并从 `darwin` 原地读取少量配置文件后删除 `.dmg`」，可将缩容后 `/data` 的临时占用峰值从约 20～22 GB 压至约 7～10 GB。
2. **原厂备份必须脱离 `/data` 保存**：主备 GPT（`gpt-head.bin`、`gpt-tail.bin`）与原厂 `boot`、校准分区备份在动手缩容前必须先复制到 Type-C U 盘或外部存储并校验 SHA-256，严禁只存放在即将被缩容的 `/data` 内。
3. **`f2fs-resize` 到写回 GPT 期间严禁重启或被系统杀后台**：Android 开机时 `fs_mgr` 的 `resize.f2fs` 会把 `/data` 重新扩回旧分区边界（[双系统部署手册 §2](../plan/dual-boot-setup.md#2-在线缩容与写入-gpt-分区表)）。在纯 Android 上执行这两步时，必须以前台常驻进程加 WakeLock 规避 HyperOS 后台冻结与内存查杀，在同一开机周期内连续完成缩容与主备 GPT 写入。
4. **写闲置 `boot` 与切槽前执行完整安全门控**：必须复用 [RootCommands.java](../../tools/android-companion/src/org/hackios/k90/companion/RootCommands.java) 的检查项，确认 `ro.boot.slot_suffix` 明确、`update_engine` 与 `snapshotctl` 不处于 Virtual A/B 下载或合并期、`darwin_var` 未在 Android 侧挂载、目标槽位与当前 Android 槽位不同、写前不同时为双 loader；`dd` 写满 96 MiB 后立即 `sync` 并全量回读核对 SHA-256；执行 `bootctl` 或 AIDL `IBootControl` 切槽后检查返回码并确认活动槽位已切换再重启。

## 5. 后续若落地纯 Android 刷机工具的演进方向

若后续决定把纯 Android 刷入做成面向用户的低门槛工具，可沿两条线推进，并一并覆盖修订版升级与卸载恢复（Android 正常启动时，写回外置备份的 GPT 并恢复原厂 `boot` 即可完成卸载）。

1. **工具链向 `k90prep` 与 `android-companion` 收口**：在现有纯 Go [k90prep](../../tools/k90prep/README.md) 与无 Gradle [android-companion](../../tools/android-companion/README.md) 基础上，打包静态 `arm64` 版 `lzfse` 与 `7zz`（或补齐不依赖 `7zz` 的 APFS 只读提取），增加免 `adb` 的本机固件读取、流式写入 `darwin`、空 APFS 数据卷初始化、安全门控写入闲置 `boot` 与校验切槽模块，摆脱手工 Termux 命令。
2. **为 `loader-shell.img` 增加单机安全的自动回滚试启模式**：改动 `xnuloader` 新增一次性屏幕预检模式，启动时跳过 `slot_maintain_current()`，点亮屏幕显示测试画面后等待用户在 15 秒内按音量加键确认可见；若超时未确认（含屏幕完全黑屏场景），自动调用 `slot_set_active_other()` 切回 Android 槽位并复位。该改动可补齐纯单机场景下最大的屏幕盲测黑屏风险。

## 6. 验证状态与待确认项

- **已完成静态核查**：全流程 8 个阶段的代码路径、依赖库清单、AVB 96 MiB 封装条件、f2fs 尾部约束及 `xnuloader` 槽位维护行为均已按当前工作区源码逐项核实。
- **待真机确认项（`🔍 未验证/待确认`）**：
  - Android root 下对闲置槽位 `/dev/block/by-name/boot_<other>` 执行 96 MiB `dd` 写入（含是否需先 `blockdev --setrw`）并回读核对 SHA-256。
  - HyperOS 3（`bootctl`）与 HyperOS 4／Android 17（AIDL `IBootControl` transaction 9）在首装场景下从未刷过 loader 的闲置槽位切入 `boot-ios.img` 后，LK 校验 LUN 4／LUN 0 GPT GUID、AVB 页脚与 UFS Boot LUN 的实机表现。
  - 「先缩容重启 → 逐镜像流式解密直写 `darwin` → 从 `darwin` 原地提取配置」在 256 GB 与 512 GB K90 上的实际磁盘占用峰值与耗时。
