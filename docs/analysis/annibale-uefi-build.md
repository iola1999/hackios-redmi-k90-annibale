# annibale UEFI 与 loader 镜像构建

驻留 loader 使用 Android boot 镜像，支持 v1、v3、v4。kernel 段为 `gzip(BootShim + UEFI FD + XNUP 容器)`，后接合并设备树。UEFI FD 用 Mu-Silicium 构建，XNUP 容器里是 `xnuloader/` 编出的 loader。`out/` 是 Git 忽略的本地构建目录，镜像需要按本文自己构建。

## 1. 源码

- [iola1999/hackios-mu-silicium-redmi-k90-annibale](https://github.com/iola1999/hackios-mu-silicium-redmi-k90-annibale)：[Project-Silicium/Mu-Silicium](https://github.com/Project-Silicium/Mu-Silicium) 的副本，许可证 BSD-2-Clause。`main` 是上游 `42fe563` 的导入；`k90-port` 增加 `Platforms/Xiaomi/annibalePkg`（从同为 SM8750 的 OnePlus 13R `dodgePkg` 复制后修改）、`Resources/Configs/annibale.toml`，以及 BootManager 里启动 XNU loader 的改动。
- 标签 `loader-v16`：loader v6～v16 镜像里 FD 的源码状态。这些镜像里的 FD 与该状态在 2026-10-23 的构建产物逐字节相同。
- 标签 `loader-v17`（`33dcffa`）：v17 镜像里 FD 的源码状态，2026-11-05 起刷在 `boot_a`。它比 `loader-v16` 多了 BootShim 严格载荷检查、`XNU_Payload` 保留区和 XnuLoader 失败路径的修改，内容与内核仓库的 `uefi/mu-silicium.patch`、`uefi/annibale/`、`uefi/files/` 一致，见第 4 节。
- 高通 DXE 驱动来自子模块 `Binaries`（Project-Silicium/Device-Binaries）。annibalePkg 引用 `Binaries/annibale/...`，上游没有这个目录，需要建一个指向 `dodge` 的符号链接。
- 设备树 `annibalePkg/FdtBlob/sm8750-xiaomi-annibale.dtb`（956,243 字节）由手机 `vendor_boot` 里的 base DT 与本机 `dtbo` overlay 经 `fdtoverlay` 合并而成。只放 dtbo overlay 时 IortDtDxe 挂起。`Resources/DTBs/annibale.dtb` 是同一文件。
- 面板描述 `annibalePkg/RawFiles/Panel_xiaomi_p11_42_0d_0a_dsc_cmd.xml` 由顶层 `tools/dts2panelxml.py` 从设备树的面板节点生成：1156×2510，DSC 1.2 slice 578×10，cmd 模式，4 lane，339 条 DCS 初始化命令。

## 2. 构建 FD

在 hackios-dev 容器里构建（`docker/build.sh` 生成镜像，`docker/dev.sh` 进入容器，工作区挂在 `/work`，见 [docker/README.md](../../docker/README.md)）。容器里有 stuart（edk2-pytool）、clang、lld 和 nasm。

```sh
# 主机上，工作区根目录
git clone -b k90-port --recurse-submodules https://github.com/iola1999/hackios-mu-silicium-redmi-k90-annibale.git hackios-xnu-kernel/Mu-Silicium

# 容器内
cd /work/hackios-xnu-kernel/Mu-Silicium
ln -s dodge Binaries/annibale
bash /work/tools/fixup-mu-nasm.sh      # 用容器的 nasm 代替 NuGet 依赖，可重复执行
python3 build_uefi.py -d annibale
```

- 产物是 `Build/annibalePkg/RELEASE_CLANGPDB/FV/SILICIUM_UEFI.fd`（3 MiB）。复现历史 v17 镜像时，源码选择 `loader-v17` 标签；其中的 FD 由该状态按上面步骤构建。重新构建的 FD 与已有产物不逐字节相同：EDK2 产物带构建时的信息，FV 又经过压缩。2026-11-05 在 `loader-v16` 的干净副本上重建过一次，与 v16 里的 FD 不逐字节相同。
- 工具链是 CLANGPDB，Mu 的 tools_def 没有 GCC5 定义。
- FD 加载地址 `0xA7100000`、大小 `0x300000`，写在 `Resources/Configs/annibale.toml`，与 `hackios-xnu-kernel/common/devices/annibale.conf` 一致。

## 3. 装配 loader 镜像

在 `hackios-xnu-kernel/` 目录执行，先将 `BUILD_ID` 设为本轮构建所用源码提交的完整 40 位小写十六进制值：

```sh
EXTRA_CFLAGS=-DDIRECT_PHONE_PLAT BUILD_ID="${BUILD_ID:?填写本轮源码提交}" xnuloader/build.sh
python3 xnuloader/mkpayload.py -o out/loader-payload.bin loader.efi=xnuloader/loader-phone.efi --identity v57 --usb
PATH="$(brew --prefix llvm)/bin:$PATH" UEFI_TARGET=annibale FD_BASE=0xA7100000 FD_SIZE=0x300000 PAYLOAD_BASE=0xF0000000 PAYLOAD_CAP=0x08000000 \
  python3 mkxnuimg.py -p out/loader-payload.bin -o out/handoff-loader-limit.img
```

- 第一步生成 `xnuloader/loader-phone.efi`。`BUILD_ID` 的格式要求见 [`xnuloader/build.sh`](../../hackios-xnu-kernel/xnuloader/build.sh)，装好后由 `fastboot getvar build-id` 读出，并与本轮构建记录核对。build-id 只标识 loader，UEFI FD 需另行核对文件摘要。
- 开机菜单倒计时下方显示 `Loader <版本>` 和 `Kernel <载荷里内核自带的版本串>`，载荷没有内核时显示 `Kernel unknown`；`getvar version-bootloader` 返回同一个 loader 版本，`getvar version` 仍为 `0.5`。以上为 2026-11-29 的源码改动，尚未上机验证。
- loader 版本来自 `build.sh` 的 `LOADER_VERSION`：未设置时取 `BUILD_ID`（未给出时为 `xnuloader/` 最近一次提交）的前 12 位，`xnuloader/` 相对该提交有改动或未跟踪文件时加 `-dirty`，取不到提交时为 `unknown`。显式设置即覆盖，取值限 1～31 个 `[0-9A-Za-z._+-]` 字符、以字母或数字开头，不合法时在编译前退出。发版由 `tools/release/build-all.sh` 把 `RELEASE_VERSION` 传进来，`tools/release/build-release.py` 从 `loader-phone.efi` 读回并与发布版本号核对。
- `mkxnuimg.py` 默认生成 v1，`reseal-loader-img.py` 默认沿用参考镜像头版本。两者均接受 `--header-version 1|3|4`。v1 系统版本在偏移 44，v3、v4 在偏移 16，默认值为 `0x1e0001a2`。用 v3 或 v4 参考镜像重封现代格式时沿用其非零系统版本。工具通过 [loader_image.py](../../hackios-xnu-kernel/tools/loader_image.py) 共享头部布局和打包参数。
- 临时引导前按[引导目标切换 SOP §4](../plan/device-boot-target-sop.md#4-常见问题与注意事项均为实测)核对完整镜像和槽位。`cycle.py` 通过 `recover-loader.py` 恢复空闲 loader，执行检查点的条件见[连续启动测试轮](../plan/device-boot-target-sop.md#6-连续启动测试轮)。
- 历史 v16 使用 `a48c7fb` 的 loader 源码，v17 沿用同一个 loader，build-id 无法区分两版 FD。2026-11-05 重建的 `loader.efi` 与 v16 里的那份只差 PE 头里 3 字节的链接时间戳。
- `mkxnuimg.py` 发现 `Mu-Silicium/BootShim` 时按给定地址重新编译 BootShim，需要 clang 和 `llvm-objcopy`（macOS 上由 Homebrew 的 llvm 提供）；DTB 取 `Mu-Silicium/Resources/DTBs/annibale.dtb`。
- `common/build.sh annibale` 从 `annibale.conf` 读取 `PAYLOAD_CAP=0x08000000`，允许 128 MiB 的 XNUP 载荷。封装完整 iOS 镜像使用同一上限的 `handoff-loader-limit.img`。
- 2026-11-05 去掉 `PAYLOAD_CAP`、用 v16 的载荷和本地 `loader-v16` 状态的 FD 重建 v16，kernel 段（BootShim、FD、XNUP 容器）和 DTB 与 v16 逐字节相同，只有 gzip 压缩流和头部 id 不同。
- 已经有一份 loader 镜像、只换 loader 时，用 `python3 tools/reseal-loader-img.py 参考镜像 新载荷 -o 新镜像`，它原样保留参考镜像的 shim、FD、DTB 和 ramdisk。
- 若构建免连电脑独立启动的双系统引导镜像（`out/boot-a-ios.img`，内含已链接 `ath12k.o` 的内核与合并了 `out/fw-wifi` 固件的 `root.apfs`），先在顶层工作区执行 `python3 tools/k90auto/package.py`，再在 `hackios-xnu-kernel/` 下执行：

```sh
python3 xnuloader/mkstandalone.py -k out/xnu12377-s1110-v6.bin -r out/ios26-resume/bbmetal-device/root.apfs -o out/standalone-payload.bin --no-lz4
python3 tools/reseal-loader-img.py out/handoff-loader-limit.img out/standalone-payload.bin -o out/boot-a-ios.img
```

装进手机的方法见[真机调试手册](../plan/device-test-playbook.md)。

## 4. v17 的改动与真机验证

`loader-v16` 到 `loader-v17` 之间的提交（`cb43663`、`67a0a75`、`33dcffa`）有三处改动：

| 改动 | 作用 |
|---|---|
| XnuLoader 失败路径 | 载荷里没有 `loader.efi`、载荷格式不对、loader 启动失败或返回时，`loader-v16` 把日志写进 `boot_a` 的第 0 块再冷重启。`boot_a` 正是 loader 镜像所在的分区，这次写入会覆盖镜像头。v17 不写存储，直接向安全监控器发 PSCI SYSTEM_RESET，并检查每个载荷条目的长度不越过容器末尾。复位后 ABL 再次启动 `boot_a`，重试次数用完后回到 B 槽的 Android（AGENTS.md §5），不需要按键 |
| `XNU_Payload` 保留区 | 内存映射里保留 `[0xF0000000, 0xF3800000)`，PEI 阶段就把 BootShim 复制载荷的窗口排除出 DXE 可分配范围。现有 loader 的载荷只有约 100 KB，没有观察到 DXE 占用这段内存 |
| BootShim 严格检查 | 定义 `PAYLOAD_CAP` 时检查 XNUP 容器长度与复制窗口，见第 3 节 |

2026-11-05 的真机验证：

- 失败路径：从 LK 用 `fastboot boot` 启动一份载荷里没有 `loader.efi` 的镜像，计 LK 断开到 `boot_a` 里的 loader 重新枚举的时间。经固件复位服务（`67a0a75` 的 `gRT->ResetSystem(EfiResetCold)`，先执行复位通知回调）用了 5 分 26 秒，耗时原因没有查到；直接发 PSCI SYSTEM_RESET 用了 34 秒，`33dcffa` 改用这条路。
- 正常路径：经 `cycle.py` 的检查点从 LK 启动 v17，跑了三轮完整的 iOS 26（`uefi17a`～`uefi17c`，最后一轮用 `33dcffa` 的 FD），每轮都进入桌面、Wi-Fi 可用，收尾后 loader 回到 idle。
- 刷写：v17 写进 `boot_a`，`set_active a` 并重启后 18 秒 `xnuloader` 枚举，`build-id` 为 `a48c7fbac8fb64e1e8cafe2cf4efc4c79dbae767`。刷写前 `boot_a` 里的 v12 备份在本地 `hackios-xnu-kernel/out/boot_a-before-v17.img`。

xnuloader 正常运行时不会回到 UEFI：`efi_main` 以 `reboot()` 结束，复位失败时原地循环。失败路径只在载荷损坏或 loader 无法启动时才会走到；PSCI SYSTEM_RESET 没有执行复位而返回时，v17 关中断原地循环，这种情况需要长按电源键。验证新 FD 时先从 LK 用 `fastboot boot` 临时启动，不写 `boot_a`。

## 5. 已知事实

- 原厂 `uefi_a` 分区是 AArch64 ELF（入口 `0xa7000000`，单个 RWX LOAD 段 `0x2b3000`），里面的 FV 压缩存放、运行时解出。
- LK 的 `fastboot boot` 曾返回 `Load Error`。再次尝试前要核对镜像、设备身份和两槽状态。`fastboot reboot fastboot` 进入 Android 用户态的 fastbootd，临时引导须先确认处于 LK。
- 同平台的 REDMI K90 Pro Max（myron）有 gbl-chainload-myron，可以从 Android 引导链把自建 UEFI 载入内存。本项目没有采用这条路。

## 6. W6E-2 临时引导后进入 Android（2026-12-27）

K90 本轮从 A 槽的 LK 临时引导新版 loader，随后进入 B 槽 Android。现场记录保存在本地 `docs/analysis/local/w6e-safe/`。

| 本地记录 | 核对结果 |
|---|---|
| `lk-boot-run.log` 第 1～24 行 | 引导前 `product=annibale`、`is-userspace=no`、当前槽 A、A 剩余 5 次且可引导，B 已成功启动且可引导。2220 KB 镜像传输完成，随后主机报 `Booting FAILED (usb_read failed with status e00002ed)`。 |
| `android-gpt-state.json` | LUN 4 和 LUN 0 的 GPT 检查均通过。`boot_a` 属性字节为 `0xea`，非活动、成功位和不可引导位均已置位，重试仍为 5。`boot_b` 为 `0x7f`，活动且可引导。 |
| `resident-verified.json` | 驻留镜像长 96 MiB，头版本 1，`os_version=0x1e0001a2`，检出 `AVBf` 和 `AVB0`，载荷与发布标识匹配。 |
| `lk-slot-check.txt` | 返回 LK 时当前槽 B，A 的不可引导位为 `yes`，重试仍为 5。核对后经一次 `set_active a` 恢复，读回当前槽 A、重试 7、不可引导位 `no`。 |

旧构建入口省略 Android 版本和补丁日期，`mkbootimg.py` 会把这两个字段都写成 0。本轮临时镜像的 `os_version` 为 0，与驻留镜像不同。切换前后 A 的重试次数均为 5，排除预算耗尽。现有记录没有 LK 对这份临时镜像的校验结果，也没有新版 loader 的启动记录，尚不能确定 LK 标记 A 不可引导的直接原因。

设备已从 A 槽原有的 `v0.3.6` 驻留 loader 重新启动，恢复过程未刷写分区。本轮没有验证新版 loader 的真机槽位读数。新版的只读快照范围见[引导目标切换 SOP §1](../plan/device-boot-target-sop.md#1-先判当前身份)。

本轮两条临时引导入口共用 [lk_image.py](../../tools/k90auto/lk_image.py)。它校验 v1 头、非零版本、内核边界和 gzip 起始标记。镜像摘要和实际引导身份由调用方另行核对。宿主用本轮源码分别生成通用和手机版 EFI，手机版封装结果的头部为 `0x1e0001a2`。旧的零版本镜像在本地被拒绝。此次只做离线封装，未用未提交版本替换设备引导程序。

## 7. POCO F8 Pro 的启动镜像与槽位识别（2026-12-28）

[#80 的真机反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/80#issuecomment-8131756529)来自一台全球版 POCO F8 Pro（2510DPC44G，512 GB，PredatorOS 1.0 Apex）。`v0.3.6` 的 `loader-shell.img` 临时引导黑屏，v1 改页大小和加载地址仍黑屏。同一内核段改用 v3、v4 头后均能显示菜单。现有面板配置在这台设备上可用。缺少 ABL 日志和各次重封参数，尚不能确定 v1 失败在哪一步。

报告者将 v3 写入 `boot_b` 后能从分区进入菜单，选择 Android 却又回到菜单。完整的 `boot-ios.img` 重封为 v3 时还匹配了 Android 系统版本并重建 AVB 页脚，随后成功启动 iOS 26.6.2。v4 只验证了临时引导。

### 7.1 修改前的宿主对照

主仓 `c4dc7d7`，内核仓 `1a682468`。`slot_choice.h`、`mkbootimg.py` 和 `reseal-loader-img.py` 与 `v0.3.6` 的 `dc35de99` 逐字节一致。宿主用 `handoff-loader-v19.img` 的同一内核段和 ramdisk 重封，逐份核对两段内容，固定 `os_version=0x1e0001a2`。假定 A 槽为 Android，按 B 槽前 8192 字节运行原版 C 和 Java 判定函数。原始输出在本地 `docs/analysis/local/issue-80-20261228/host.txt`，本轮只检查镜像格式和识别结果。

| B 槽镜像 | xnuloader 识别的 loader / Android 槽 | 临时引导预检 | 重封工具读取参考镜像 | Android 助手 |
|---|---|---|---|---|
| v1，2048 或 4096 字节页 | B / A | 通过 | 成功 | `XNULOADER_V1_GZIP` |
| v3，4096 字节页 | 均未知 | 拒绝 | 解压失败 | `UNKNOWN` |
| v4，4096 字节页 | 均未知 | 拒绝 | 解压失败 | `ANDROID_V4` |

[slot_choice.h](../../hackios-xnu-kernel/xnuloader/slot_choice.h) 只认 v1 加 gzip。两侧均未识别出 loader 时，[slot_set_active_other](../../hackios-xnu-kernel/xnuloader/loader_06b_android_slot.inc) 直接返回，跳过 GPT 和 UFS Boot LUN 更新。[菜单](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc)随后重启到原活动槽。临时引导时活动槽仍是 Android，驻留启动时活动槽是 B，因而两种启动方式的返回结果不同。

槽位未知时，[slot_maintain_current](../../hackios-xnu-kernel/xnuloader/loader_slots.inc) 也会跳过 GPT 维护。这台设备的剩余重试次数未知，需在 LK 读取。旧版 loader 返回固定值，见[引导目标切换 SOP §1](../plan/device-boot-target-sop.md#1-先判当前身份)。

### 7.2 原实现的格式差异与误判风险

[mkbootimg.py](../../hackios-xnu-kernel/prebuilt/uefi/mkbootimg.py) 写入 v3、v4 时固定使用 4096 字节页，ramdisk 长度与系统版本分别在偏移 12 和 16。[重封工具](../../hackios-xnu-kernel/tools/reseal-loader-img.py) 沿用 v1 的偏移 16 和 36 读取 ramdisk 长度和页大小，将 v3、v4 的保留字段读成页大小 0，从镜像开头解压。输出也固定为 v1。[发布打包](../../tools/release/build-release.py)和[本地合成](../../tools/release/assemble.py)共用此工具，后者按发布清单核对通用镜像摘要。

[mkstandalone.py](../../hackios-xnu-kernel/xnuloader/mkstandalone.py) 将发布包里的 `loader-phone.efi` 写入载荷。只改外层镜像头会保留原有的槽位判断。修改前的 [USB 刷写校验](../../hackios-xnu-kernel/xnuloader/loader_06a_screen_ui.inc)还从偏移 44 读取 v1 的系统版本。[Android 助手](../../tools/android-companion/src/org/hackios/k90/companion/RootCommands.java)将所有 v4 头归为 Android。

宿主用普通 gzip 数据替换 v4 的内核段后，同样能在偏移 4096 读到 gzip 标记。仅凭版本和压缩格式区分不了两者，误判会影响切槽与刷写目标。

### 7.3 三种镜像头的离线回归

2026-12-28 用本地 `handoff-loader-limit.img`、新编译的手机版 EFI 与 [SpringBoard 语言修复库](rootfs-strategy.md#62-英文首选语言在-springboard-启动时被改写2026-12-28)合成三种格式。发布工具逐份比较直接封装与经临时镜像重封的结果，再用发布包所带脚本重新合成。三份完整镜像均为 96 MiB，摘要与各自的发布参考相同，`avbtool verify_image` 均成功。相同输入下，v1 临时镜像与原重封工具的输出逐字节一致。

用 K90 的 `boot_a`、`boot_b` 备份头与三份完整镜像头交换 A/B 位置，C 和 Java 均识别出六组正确槽位。双 loader、双 Android 均未选出写入目标。分别破坏 v3、v4 的标识、系统版本、头长度、保留字段、内核长度、ramdisk 长度和 gzip 前缀，三处检查均拒绝这 14 份输入。宿主记录见本地 `docs/analysis/local/issue-80-20261228/verified.txt`。

[双系统部署手册 §5](../plan/dual-boot-setup.md#5-刷入双启动-loader-与切换系统)列出识别条件。上述宿主回归未操作手机。

### 7.4 真机复测结果（2026-12-29）

[#80 报告者](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/80#issuecomment-8158445770)在同台全球版 POCO F8 Pro（2510DPC44G，512 GB）上完成 `v0.3.9` 实机复测，并补充了此前 `v0.3.6` 手工重封 v3 的参数（原样保留 42,957,317 字节内核与 ramdisk、镜像总长 100,663,296 字节、匹配 Android `os_version`、沿用原 salt 与 rollback 重算 AVB 页脚）。

- **内存临时启动**：`v0.3.9` 的 `loader-shell-v3.img` 在 A 槽活动状态下可正常打开启动菜单，且「Boot Android」正常返回 Android。
- **驻留刷入与切槽**：使用 `--header-version 3` 合成全量 `v0.3.9` 并刷入 `boot_b` 后，菜单正确显示 `iOS Slot B` 与 `Android Slot A`，从菜单选择「Boot Android」可无需电脑直接返回 Android。
- **偏好与指纹**：升级 `v0.3.9` 后，切换英文和调整屏幕亮度在重启 iOS 后均保留；设置数字密码并重启后，Touch ID 录入与解锁正常。REDMI K90 的 v1 驻留刷入已随 [v0.3.10 发布记录](../progress/2026-12-29-release-v0.3.10.md#3-真机验收) 验证通过，[S38](../backlog/experience-and-performance.md#4-系统存储与应用) 归档关闭。
