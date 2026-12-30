# 红魔 10 Pro (`NX789J`) 原生 iOS 26 + App Store 自动解密完整指南（GitHub 发布版方法论 & 脚本手册）

> 本文档面向 [GIT-LINCC/nx789j-hakios-ios26](https://github.com/GIT-LINCC/nx789j-hakios-ios26) 整理，涵盖**同机型用户的完整复现流程与全脚本用法**：从零刷入双系统 → 开启端侧 Anisette 登录 Apple ID → 配合 Intel macOS 虚拟机一次性提取个人 `credential.bin` → App Store 下载安装完成即可秒开使用。

---

## 一、核心原理与全链路架构

在无 Apple SEP（安全隔区）的第三方硬件上，原版 App Store 流程会在两个环节受阻：
1. **下载端（Variant A / Variant B 错配）**：iOS 默认向苹果请求需硬件 FairPlay 密钥协商的 Variant A，且即使 `AppInstallDownloadTask` 在内存中改写了 Variant B IPA 与 SINF，`AppInstallInstallTask` 仍会从 `storeSystem.db` 读回 Variant A 的旧 SINF 交给 `installd`。
2. **安装与运行期（`cryptid=1` 加密二进制）**：App Store 下发的 IPA 内 `__TEXT` 页经过 Apple FairPlay 对称加密，需用户自己的 16 字节账号凭证 `credential.bin = modelKey XOR 0x30`（按 `user_id:key_id` 选择器索引）在设备端原地解密并以 ad-hoc 重签。若安装动画结束后才异步解密，用户刚一完成下载立刻点击图标就会触发 `cryptid=1` 闪退。

本项目通过以下**四段闭环架构**解决上述全部问题（无需借用 Apple Silicon Mac 或越狱 iPhone）：

```mermaid
flowchart TD
    A["1. 设备准备与系统刷入 (Android Slot B -> Slot A 单次试跑)"] --> B["2. 端侧 Anisette 与 Apple ID 登录 (127.0.0.1:6969)"]
    B --> C["3. 一次性跨机凭证提取 (NX789J arm64e kbsync <-> Intel macOS VM Music.app 4-HWBP 中继)"]
    C --> D["4. 导入个人 credential.bin 至 /private/var/hakios/fairplay/ (0600)"]
    D --> E["5. App Store 点击获取/下载"]
    E --> F["inject_store26: AppInstallDownloadTask 改写 Variant B IPA + SINF 缓存 -> AppInstallInstallTask 同步注入 SINF"]
    F --> G["inject_fp26: installd finalizeInstallationWithError (80% 进度动画保持旋转)"]
    G --> H["redwood_anisetted + redwood_fpdec + ldid 同步完成 4KB 页解密与保留 Entitlements 重签"]
    H --> I["LaunchServices 注册完成 -> 安装动画结束 -> 秒开零闪退"]
```

---

## 二、仓库核心脚本速查表

### 2.1 镜像构建与跨机 FairPlay 提取脚本（Linux / WSL2 / VM）

| 脚本路径 | 职责与适用对象 | 关键参数与用法 |
| :--- | :--- | :--- |
| [scripts/userland/build_jb_t114.py](../scripts/userland/build_jb_t114.py) | 普通用户构建 `/var/jb` 无根越狱树（Procursus + Sileo + ElleKit + OpenSSH + `ldid` + `libredwood-tweaks.dylib`）；`ldid` 为重签必备组件 | `--cache-dir <dir>` `--stage-dir <dir>` `--offline` `--dylib-only` |
| [scripts/userland/build_system_full_t119.py](../scripts/userland/build_system_full_t119.py) | **所有新用户必跑**：基于自备 `iPhone18,1_26.6.2_23G90_Restore.ipsw` 本地组装 `7.72 GiB` 的只读系统卷 `system-full-t119.apfs` | 修改文件顶部 `BASE`/`IPSW`/`OUT_DIR` 后执行：`--local --workers 6`（或 `--dry-run` 仅离线核验清单） |
| [scripts/fairplay/](../scripts/fairplay/README.md) | **一次性个人凭证提取套件**：含 `prepare_arm64e_relay.py`、`vm_catch_swap.py`、`probe_export.go` + `probe_arm64e_main.go`（零硬编码/零专有二进制） | 配合自备 Intel macOS Sequoia VM 与 `DrWhax/unfairplay` 恢复个人 16 字节 `credential.bin` |
| [scripts/uefi/extract-uefi-drivers.py](../scripts/uefi/extract-uefi-drivers.py) | 开发者重编 UEFI 时，从自己设备原厂固件提取闭源 `.efi` 驱动 | 参照 [scripts/uefi/build_uefi_nx789j.sh](../scripts/uefi/build_uefi_nx789j.sh) |
| [scripts/pack/pack_t155_full_platform.py](../scripts/pack/pack_t155_full_platform.py) | 开发者全平台离线打包 XNU、UEFI Loader、全部用户态 daemon/dylib（含 `inject_store26`/`inject_fp26`/`redwood_anisetted`/`redwood_fpdec`）与 `vendor_boot.img` | `--out-dir <DIR>` `--gpu-tier <TAG>` `--turnip-remote-path <PATH> --turnip-sha <SHA>` `--metal-remote-path <PATH> --metal-sha <SHA>` `--add-boot-arg <K=V>` `--drop-boot-arg <K=V>` `--reuse-remote-rootfs` |
| [dualboot/scripts/build_dualboot_boot_img.py](../dualboot/scripts/build_dualboot_boot_img.py) | **可选**：基于用户自己备份的 Android `boot_b.img` 编译/打包 120 Hz 触控开机双系统选择菜单 | `--stock-boot <boot_b.img>` `--uefi-dir <dir> --mu-dir <dir>`（或 `--uefi-fd <SILICIUM_UEFI_DUALBOOT.fd>`）`--save-fd <fd>` `--out <dualboot_boot.img>` |

### 2.2 跨平台安全刷机与日常 USB 调试脚本（Windows / macOS / Linux，均在 Android `_b` 执行）

| 脚本路径 | 职责 | 关键参数与用法 |
| :--- | :--- | :--- |
| [scripts/host/backup_stock_slots.py](../scripts/host/backup_stock_slots.py) | 黄金备份 `boot_{a,b}` 与 `vendor_boot_{a,b}`（防 PowerShell `>` UTF-16 破坏二进制），生成 `sha256sums.json` | `--out ./work/backup` `[--serial <ID>]` `[--force]` |
| [scripts/host/flash_hkfont01.py](../scripts/host/flash_hkfont01.py) | 校验并刷入 73 MiB CJK 中文字体包至 `unixnu @ 20 GiB`（首次安装需刷入，写入后全程硬件只读） | `--image ./release/hkfont01.bin` `--dry-run` / `--backup-dir ./work/backup` `[--serial <ID>]` |
| [scripts/host/flash_system_full_t119.py](../scripts/host/flash_system_full_t119.py) | 以 512 MiB 分块流式安全刷入 `system-full-t119.apfs` 到 `unixnu[0..13.8 GiB)`，写前写后强制回读保护 `Slot B`、`[14 GiB] HFSX` 与 `[20 GiB] HKFONT01` | `--image ./release/system-full-t119.apfs`（或 `--parts-dir`）`--dry-run` / `--backup-dir ./work/backup` `[--allow-blank-hfs]` `[--allow-blank-hkfont]` |
| [scripts/host/run_stage1_trial.py](../scripts/host/run_stage1_trial.py) | 核验 Slot B 黄金哈希与 6 LUN GPT CRC，刷入 `boot_a` + `vendor_boot_a` 并 96 MiB 回读比对，武装 Slot A `retries=1` 单次试启进入 iOS 26 | `--trial-dir <DIR>` `--backup-dir ./work/backup` `--run-dir ./work/run` `[--allow-any-prior-a]` `[--boot-b-sha <SHA>]` `[--collect-only --restore-a]` |
| [scripts/host/hot.py](../scripts/host/hot.py) | iOS 启动后走 Dual-CDC USB 高速通道（`VID_1209&PID_316E&MI_02`，`~22 MiB/s`）与设备交互 | `ping`、`push <local> <remote> [--mode 0755] [--respring]`、`pull <remote> <local>`、`run <cmd...>`、`tunnel <local_port> <host:port>`、`respring`、`sysctl <name> [val]`、`ps`、`stat` |
| [dualboot/scripts/deploy_dualboot.py](../dualboot/scripts/deploy_dualboot.py) | **可选**：安全试跑/固化/回滚开机双系统菜单 | `--mode slot-a\|boot-b\|restore-boot-b` `--image <img_path>` `--backup-dir ./work/backup` `[--confirm-boot-b]` `[--allow-custom-boot-b]` `[--boot-b-sha <SHA>]` |

### 2.3 iOS 设备端 App Store / FairPlay 内置组件与诊断 CLI

| 组件 / 二进制 | 安装位置 / 注入目标 | 关键命令与接口 |
| :--- | :--- | :--- |
| `redwood_bio_ctl`（[userland/redwood_bio_ctl.c](../userland/redwood_bio_ctl.c)） | 随镜像内置 `/redwood/bin/redwood_bio_ctl` | `redwood_bio_ctl anisette local`（写入 `/private/var/hakios_sapd/anisette_url.txt` 并拉起 `com.redwood.anisetted`）、`anisette`（查状态）、`anisette off`、`test-anisette` |
| `redwood_anisetted`（[userland/redwood_anisetted.mm](../userland/redwood_anisetted.mm)） | `/redwood/bin/redwood_anisetted`（监听严格绑定 `127.0.0.1:6969`） | HTTP：`GET /health`、`GET /v1/fairplay/status`、`POST /v1/fairplay/scan`、`POST /v1/fairplay/decrypt`；自动维护 `/private/var/containers/Bundle/Application/.rw_fpdec_armed`（`0644`），并通过 `kqueue` 零防抖处理 `.rw_fpdec_req_*` 与兜底热扫 |
| `redwood_fpdec`（[userland/redwood_fpdec.c](../userland/redwood_fpdec.c)） | `/redwood/bin/redwood_fpdec`（纯 C CommonCrypto 流式解密器，默认凭据目录 `/private/var/hakios/fairplay`，默认 `/var/jb/usr/bin/ldid`） | `--import <cred_or_fpsenr2> [--dir <dir>] [--selector <8hex_user:8hex_key>] [--json]`<br>`--inspect <bundle_or_macho> [--cred <file> \| --cred-dir <dir>] [--json]`<br>`--bundle <App.app> [--cred <file> \| --cred-dir <dir>] [--resign <ldid> \| --no-resign] [--dry-run] [--json]`<br>`--scan-installed [--apps-root <dir>] [--cred-dir <dir>] [--resign <ldid> \| --no-resign] [--dry-run] [--json]` |
| `libredwood26_store.dylib`（[userland/inject_store26.m](../userland/inject_store26.m)） | `/etc/inject.conf` 注入 `AppStore`、`appstored`、`accountsd`、`akd`、`Preferences` 等 | 自动下载改写（`ClonedAppStoreBuy` / 5 级回退）并将 Variant B `sinf` 经内存 LRU + `/private/var/tmp/rw_sinf_<itemId>.bin`（`0600`）传递给 `AppInstallInstallTask` |
| `libredwood26_fp.dylib`（[userland/inject_fp26.c](../userland/inject_fp26.c)） | `/etc/inject.conf` 注入 `installd`、`installcoordinationd`、`fileproviderd` 等 | `MIFileManager` HFSX `/private/var` 兼容、`MIExecutableBundle validateSinfWithError:` 放行、及 `-[MIInstallableBundle finalizeInstallationWithError:]`（80% 安装阶段同步触发 `redwood_fpdec` + `ldid` 重签） |
| [scripts/kernel/verify_store_install_live.py](../scripts/kernel/verify_store_install_live.py) | 宿主机只读验收脚本 | `--com7 <COMx>`、`--offline-fixture all`、`--serial-log <log>`、`--report-md <out.md>` |
| [scripts/kernel/run_all_host_tests.py](../scripts/kernel/run_all_host_tests.py) | 开发者全量主机回归门禁 | `--tier fast\|core\|full`、`--subsystem store`、`--filter <glob>`、`--jobs <N>` |

### 2.4 外部脚本、工具链与源码重编依赖速查（避免“找不到外部脚本”）

| 外部依赖 | 用途与适用阶段 | 确切来源与用法 |
| :--- | :--- | :--- |
| `xnu-clang` + `codesign`（或 `ldid`） | **阶段 3.2** `prepare_arm64e_relay.py` 编译 `arm64e` 中继组件 | • **macOS 本机 / VM（推荐，免交叉链）**：安装 Xcode 后直接运行，脚本自动使用 `xcrun -sdk iphoneos clang` 与 `/usr/bin/codesign`；<br>• **Linux / WSL2**：来自 [superboyyy/hakios-arm64e-dada](https://github.com/superboyyy/hakios-arm64e-dada) 的 `base/xnu-deps/host/bin/{xnu-clang,codesign}`（配合 `/opt/unixnu-linux` CLT 与自备 `iPhoneOS.sdk`），运行脚本时传 `--extra-path <bin_dir> --sdk <iPhoneOS.sdk>`（也可用 `--cc` / `--codesign` 单独覆盖） |
| [DrWhax/unfairplay](https://github.com/DrWhax/unfairplay) | **阶段 3.4** 离线恢复 16 字节 `credential.bin` | 需 `Go >= 1.26.0`；上游仓库本身不含 `cmd/probe_arm64e/`，须先执行 `mkdir -p unfairplay/cmd/probe_arm64e` 再复制本仓 `probe_export.go` 与 `probe_arm64e_main.go` |
| `mkapfs.py` / `apfs-tool.c` / `unzbm.c` / `apfsck` / AEA 解密 | **阶段 1.2** 本地组装 `system-full-t119.apfs` | • `mkapfs.py`、`apfs.py`、`check-image.sh`、`apfs-tool.c`、`unzbm.c`、`mk-jb.sh`、`jb-preinstall.py`：[superboyyy/hakios-arm64e-dada](https://github.com/superboyyy/hakios-arm64e-dada)；<br>• `apfsck`：[linux-apfs/apfsprogs](https://github.com/linux-apfs/apfsprogs)（不在 `hakios-arm64e-dada` 内）；<br>• `.dmg.aea` 解密：使用支持 AEA/FCS 密钥解包的工具（如 [blacktop/ipsw](https://github.com/blacktop/ipsw) `ipsw extract --dmg fs` 或自备 `aea_decrypt`；不在 `hakios-arm64e-dada` 内） |
| `apple-auth` + `MbedTLS` + `UniXNU/scripts` | **仅开发者从源码重编 `vendor_boot.img` / `redwood_anisetted` 时需要**（直接用 GitHub Release 启动镜像无需准备） | • [apple-auth/apple-auth](https://github.com/apple-auth/apple-auth)（`v0.1.3` / `98c862f`，MIT）+ [Mbed-TLS/mbedtls](https://github.com/Mbed-TLS/mbedtls)（`v3.6.2` / `107ea89`）：交叉编译为 `$ANI_DEPS/arm64e/{libapple_auth_adi_arm64e.a,libmbedcrypto_arm64e.a}`（默认 `$SYSOPT/deps`）；<br>• [UniXNU/UniXNU](https://github.com/UniXNU/UniXNU)：克隆后设置 `UNIXNU_SCRIPTS=/path/to/UniXNU/scripts` 供 `pack_t155_full_platform.py` 导入 `unixnu.vendor_boot` |
| `sapd-ios`（`com.redwood.sapd.plist` / `127.0.0.1:8099`） | 历史可选 Mescal 签名回退服务 | **当前 App Store Path B + `redwood_anisetted` 全流程无需部署 `sapd-ios`**；`com.redwood.sapd.plist` 仅按 `PathState` 在二进制存在时才拉起，本仓不包含也不需要 `sapd-ios` |

---

## 三、给其他红魔 10 Pro (`NX789J`) 用户的完整分步操作流程

### 阶段 0：硬件与环境准备

1. **手机端（`NX789J`）**：已解锁 Bootloader，当前停留在已 Root 的 **Android 15（Slot `_b`）**，开启 USB 调试，电量 `>= 40%`。
2. **电脑端（刷机 + 日常操作）**：Python `3.10+`、`adb` / `fastboot`（Android Platform-Tools）、`pip install pyserial Pillow`，克隆仓库并创建目录：
   ```bash
   git clone https://github.com/GIT-LINCC/nx789j-hakios-ios26.git
   cd nx789j-hakios-ios26
   mkdir -p release work/backup
   ```
3. **一次性组装 `system-full-t119.apfs` 的 Linux / WSL2 环境**：Ubuntu 24.04（`>= 16 GB` 内存、`>= 60 GB` 可用空间），自备合法的 `iPhone18,1_26.6.2_23G90_Restore.ipsw`。
4. **一次性提取个人 `credential.bin` 的 Intel `x86_64` macOS Sequoia 虚拟机**：
   - 使用 VMware / QEMU + OpenCore 安装 **Intel macOS Sequoia（如 `15.8.3`）**；
   - 确保 VM 与手机**使用同一个你的个人 Apple ID** 完成 `Music.app` 与系统账户登录；
   - VM 需已安装 Xcode Command Line Tools（含 `/usr/bin/lldb`、`/usr/bin/python3`），记录 VM `en0` 网卡 MAC 地址（在 VM 终端执行 `ifconfig en0 | awk '/ether/{gsub(":",""); print $2}'` 记作 `<VM_EN0_MAC_HEX>`，12 位小写十六进制）。
   - 提取完 16 字节 `credential.bin` 后，该虚拟机即可永久关闭，后续日常 App Store 下载不再需要开虚拟机。

---

### 阶段 1：刷入 iOS 26 双系统（严守物理安全红线）

> **不可逾越的硬件红线**：
> - 绝不对 **`LUN 5`（`/dev/block/sdf`：`modemst1`/`modemst2`/`fsg`/`fsc`/`ztecfg`）** 执行任何写入；
> - 绝不修改 **`vendor_boot_b`**，也不要跳过 `boot_b` 黄金备份。
>
> **老用户快速通道**：若此前已安装过较早版本的 iOS 26（已刷好 `hkfont01.bin` 和 `system-full-t119.apfs`），只需下载新版 `vendor_boot.img` / `boot-images.zip` 直接执行本阶段第 6 步升级 `Slot A` 即可（保留全部 `/private/var` 数据与越狱环境）。

1. **下载预编译启动与字体包**（从项目 GitHub Releases 下载对应版本压缩包与 `hkfont01.bin`，放入 `./release/` 并解压启动包至 `./release/boot-images/`）：
   ```bash
   gh release download <RELEASE_TAG> -R GIT-LINCC/nx789j-hakios-ios26 -D ./release
   python -m zipfile -e ./release/<BOOT_IMAGES_ZIP> ./release/boot-images
   ```
2. **本地组装 `system-full-t119.apfs`（Linux / WSL2）**：
   按仓库 [README.md](../README.md) 第六节与上表 2.4 准备好 `$WORKDIR` 中的依赖工具：来自 [superboyyy/hakios-arm64e-dada](https://github.com/superboyyy/hakios-arm64e-dada) 的 `mkapfs.py`/`apfs-tool`/`unzbm`、来自 [linux-apfs/apfsprogs](https://github.com/linux-apfs/apfsprogs) 的 `apfsck`、AEA 解密工具（如 `ipsw` / 自备 `aea_decrypt`），以及已完成初始 IPSW 解包的 `ios26pro/` 工作区与 `iPhone18,1_26.6.2_23G90_Restore.ipsw`。将 [build_jb_t114.py](../scripts/userland/build_jb_t114.py) 与 [build_system_full_t119.py](../scripts/userland/build_system_full_t119.py) 头部的 `BASE` / `IPSW` / `OUT_DIR` 指向你的路径后执行：
   ```bash
   python3 scripts/userland/build_jb_t114.py
   python3 scripts/userland/build_system_full_t119.py --local --workers 6
   ```
   > 说明：`build_system_full_t119.py` 默认复用先前 `ios26pro/{rootfs,cryptex,fcs-keys.json,rootfs.slt,system.manifest}` 与 `system-zh.manifest` 基线增量产出，将生成的 `system-full-t119.apfs` 与 `system-full-t119.apfs.sha256` 放入 `./release/`。
3. **黄金备份原厂 Slot A & Slot B（手机在 Android `_b`）**：
   ```bash
   adb devices
   python scripts/host/backup_stock_slots.py --out ./work/backup
   ```
4. **划分 `32.0 GiB` `unixnu` 分区（`/dev/block/sda13`）**：
   使用配套 Recovery [GIT-LINCC/skyward-nx789j](https://github.com/GIT-LINCC/skyward-nx789j) 或 `sgdisk` 从 `userdata` 尾部无损划分 `34,359,738,368 B`（4K 对齐）命名为 `unixnu`，回到 Android `_b` 核实：
   ```bash
   adb shell "su -c 'readlink -f /dev/block/by-name/unixnu; blockdev --getsize64 /dev/block/by-name/unixnu; sgdisk --info=13 /dev/block/sda'"
   ```
   > 确认 `/dev/block/sda13` 为精确 `34359738368` 字节；若起始 4K LBA 非标准 `115482368`，需按 README 第五节修改 `loader/loader.c` 与 XNU `redwood_ufshc.h` 的写窗 LBA 并重编。
5. **刷入字体包与系统卷（Android `_b`）**：
   ```bash
   python scripts/host/flash_hkfont01.py --image ./release/hkfont01.bin --dry-run
   python scripts/host/flash_hkfont01.py --image ./release/hkfont01.bin --backup-dir ./work/backup

   python scripts/host/flash_system_full_t119.py --image ./release/system-full-t119.apfs --dry-run
   # 首次全新安装（[14 GiB] HFSX 尚未格式化）加 --allow-blank-hfs；升级重刷必须省略该参数以保护 /private/var 数据
   python scripts/host/flash_system_full_t119.py --image ./release/system-full-t119.apfs --backup-dir ./work/backup --allow-blank-hfs
   ```
6. **刷入 Slot A 启动镜像并单次试启进入 iOS 26**：
   ```bash
   python scripts/host/run_stage1_trial.py --trial-dir ./release/boot-images --backup-dir ./work/backup --run-dir ./work/run-ios26
   # 注：若已刷过 DualBoot 菜单或从旧 Slot A 升级，请按需附加 --boot-b-sha <boot_b_SHA256> 与 --allow-any-prior-a
   ```
   等待 `~35–45 s` 首次启动进入 iOS 桌面（系统自动格式化 `5.5 GiB` HFSX+Journal `/private/var`），用高速通道验证上线：
   ```bash
   python scripts/host/hot.py ping
   ```
7. **（可选）构建脱离电脑的开机 120 Hz 双系统选择菜单**：
   参照 [docs/dualboot.md](dualboot.md)，基于自己的 `./work/backup/boot_b.img` 运行 `dualboot/scripts/build_dualboot_boot_img.py`，先用 `deploy_dualboot.py --mode slot-a` 单次试跑，确认无误再按需部署或保持原厂 `boot_b` 不动。

---

### 阶段 2：在 NX789J 端开启本地 Anisette 并登录个人 Apple ID

在电脑连接开启后的 NX789J（iOS 26 桌面），通过 `hot.py` 激活并验证内置纯软件 Anisette 守护进程（注意真机未预装 `curl`，请使用内置 `redwood_bio_ctl` 或通过 `hot.py tunnel` 在电脑端查询）：

```bash
# 1. 写入 /private/var/hakios_sapd/anisette_url.txt，触发 launchd 按需拉起 redwood_anisetted
python scripts/host/hot.py run /redwood/bin/redwood_bio_ctl anisette local

# 2. 验证 Anisette、Store AMD 与 kbsync 服务健康状态（首次请求会完成惰性配网）
python scripts/host/hot.py run /redwood/bin/redwood_bio_ctl test-anisette
```

随后在手机端 **设置 → 登录 Apple 账户**（或直接在 App Store）登录你自己的 Apple ID：
- 登录成功后，尝试点击下载一个小体积免费 App（例如 TestFlight，作为后续密码学校验的 `.sinf` 样本），此时系统能完成账号鉴权与 Variant B IPA 下载，但因尚未导入个人 `credential.bin`，先不要期望它直接免解密运行。

---

### 阶段 3：一次性提取个人 `credential.bin`（Intel macOS VM + NX789J 跨机 `kbsync` 中继）

> **为什么需要跨机中继而不是直接跑原版 `unfairplay`？**
> 在 Intel `x86_64` macOS VM 上，`fairplayd` 是精简薄代理且 `CoreFP` 使用专属白盒封装；经 128-bit 跨机验证确认：**Intel VM 本地生成的 `SC Info.sidb` 无法用 `accountClassKey(en0)` 解出 `type=110` 的 `modelKey`**。而 Intel macOS 安装盘/虚拟机内部自带 Universal Fat 格式的 **`CoreFP` 与 `fairplayd` 等组件的真 `arm64e` 切片**，放在同为 `arm64e Darwin` 的 NX789J 上运行即可产出标准 `accountClassKey(en0)` 封装的 `arm64e SC Info.sidb`，整个过程仅向 Intel VM 的 `Music.app` 借用一次 HTTPS 传输通道（**全程跳过对 VM 本地 `SC Info.sidb` 的覆盖**）。

按以下步骤执行（完整命令与脚本已收编在 [scripts/fairplay/README.md](../scripts/fairplay/README.md)，**每个 Apple ID 仅需做一次**，得到的 `credential.bin` 永久有效）：

#### 3.1 虚拟机一次性准备（操作完建议恢复）
1. 在 OpenCore `config.plist` 中临时关闭 VM 的 SIP（设置 `csr-active-config` 为 `0x087f`，即 Base64 `fwgAAA==`），以便 `lldb` 附加 `/System/Applications/Music.app`（**务必保留原始 `opencore.iso` 备份**）。
2. 启动 Intel macOS VM，确认网络连通 Apple 认证域（若 NAT 默认 DNS 异常，可改为公共 DNS 如 `223.5.5.5` / `1.1.1.1`），并在 VM 的 `Music.app` 登录与手机相同的个人 Apple ID。
3. 在 VM 中用 `lipo -thin arm64e` 提取自备 `arm64e` 切片与资源至 `/tmp/vm_slices/`：
   - `CoreFP_arm64e.bin` ← `/System/Library/PrivateFrameworks/CoreFP.framework/Versions/A/CoreFP`
   - `fairplayd_arm64e.bin` ← `/System/Library/PrivateFrameworks/CoreFP.framework/Versions/A/fairplayd`
   - `storedownloadd_arm64e` ← `/System/Library/PrivateFrameworks/CommerceKit.framework/Versions/A/Resources/storedownloadd`
   - `AMPLibraryAgent_arm64e` ← `/System/Library/PrivateFrameworks/AMPLibrary.framework/Versions/A/Support/AMPLibraryAgent`
   - `CoreFP.icxs` ← `/System/Library/PrivateFrameworks/CoreFP.framework/Versions/A/Resources/CoreFP.icxs`

#### 3.2 准备 NX789J 侧一次性中继程序（支持 macOS 原生或 Linux / WSL2 交叉编译）
使用仓库内置脚本 [scripts/fairplay/prepare_arm64e_relay.py](../scripts/fairplay/prepare_arm64e_relay.py) 一键完成所有 `arm64e` 切片重定位、调用桩生成、`libinproc_fpd.dylib` 与 `e2e_arm64e_wait` 编译签名：
```bash
# 方式 A（推荐，直接在装有 Xcode / iPhoneOS SDK 的 macOS 本机或 VM 执行，自动探测 xcrun clang 与 codesign）：
python3 scripts/fairplay/prepare_arm64e_relay.py --slices-dir /tmp/vm_slices --out-dir /tmp/fp_out

# 方式 B（Linux / WSL2 交叉编译：xnu-clang 与 codesign 来自 superboyyy/hakios-arm64e-dada 的 base/xnu-deps/host/bin/，
# 也可使用 --cc / --codesign / --sdk 或环境变量 IOS_SDK / XNU_CLANG / CODESIGN 单独指定）：
python3 scripts/fairplay/prepare_arm64e_relay.py \
  --slices-dir /tmp/vm_slices \
  --out-dir /tmp/fp_out \
  --extra-path "$WORKDIR/hakios-arm64e-dada/base/xnu-deps/host/bin" \
  --sdk /path/to/iPhoneOS.sdk
```
通过 `hot.py push` 将产物推送至手机 `/tmp/fp_test/`（`CoreFP_ios.dylib` 放到 `/tmp/fp_test/CoreFP.framework/Versions/A/CoreFP`，`CoreFP.icxs` 放到 `/tmp/fp_test/CoreFP.framework/Versions/A/Resources/CoreFP.icxs`）。

#### 3.3 双端握手：一次授权换取 `arm64e SC Info.sidb`
1. **在 NX789J 后台启动保活等待会话**（传入你自己的 64 位 Apple DSID 与 `<VM_EN0_MAC_HEX>`）：
   ```bash
   python scripts/host/hot.py run /var/jb/usr/bin/sh -c "export PATH=/var/jb/usr/bin:/var/jb/bin:/usr/bin:/bin; mkdir -p '/tmp/fp_test/arm64e_enroll/SC Info'; DYLD_INSERT_LIBRARIES=/tmp/fp_test/libinproc_fpd.dylib FP_FPSD_ROOT=/tmp/fp_test/arm64e_enroll FP_MAC_HEX=<VM_EN0_MAC_HEX> FP_DSID=<YOUR_DSID> /tmp/fp_test/e2e_arm64e_wait > /tmp/fp_test/wait.log 2>&1 &"
   ```
   `e2e_arm64e_wait` 在同进程内启动 `fairplayd_ios_bypass` 的 Mach `com.apple.fpsd` 服务，仅生成 **1 次 `tx=2` 的 212 B `arm64e kbsync`**（`kb_tx2.bin`）后保持进程存活以锁住本次一次性会话密钥。用 `hot.py pull` 拉出 `kb_tx2.bin` 并传给 VM（`/tmp/fpd_test/nx_kb_tx2.bin`）。
2. **在 Intel macOS VM 上挂载纯 4-HWBP（硬断点）脚本 [scripts/fairplay/vm_catch_swap.py](../scripts/fairplay/vm_catch_swap.py)**：
   - 先将本仓库的 `scripts/fairplay/vm_catch_swap.py` 拷贝到 Intel macOS VM（例如 `/tmp/fpd_test/vm_catch_swap.py`）；
   - 切勿对 `CoreFP` 入口或自校验区设软断点（`0xCC` 会触发反调试 `-42408` 或崩溃），脚本内置 `SetAsync(True)` + **`breakpoint set -H`** 仅设 4 个硬件断点；
   - 在 `Music` 调用 `FPGenerateKBSync` 返回点替换为 `nx_kb_tx2.bin` 并**立即删除该断点**，同时截获苹果服务器返回的 `904 B` `arm64e keybag` 与 `diversity-bag`（约 `200 KB`）落盘，并跳过 VM 写盘以保持 VM 自身 `SC Info.{sidb,sidd}` 原封不动：
     ```bash
     sudo /usr/bin/python3 /tmp/fpd_test/vm_catch_swap.py $(pgrep -x Music | head -n 1) --kbsync /tmp/fpd_test/nx_kb_tx2.bin --out-dir /tmp/fpd_test/captured_swap
     ```
3. **在 VM 的 `Music.app` 界面手动点击一次授权**：
   点击菜单栏 **`帐户` → `授权` → `授权这台电脑...`**。
4. **回灌 NX789J 写出原生 `arm64e SC Info.sidb`**：
   从 VM 拉回捕获到的 `swap_divbag_*.bin` 与 `swap_keybag_*.bin`，趁手机端 `e2e_arm64e_wait` 仍在保活期，通过 `hot.py push` 推入 `/tmp/fp_test/arm64e_enroll/{server_div.bin,server_kb.bin}` 并写入 `go.flag` 唤醒它执行 `FPImportDiversityBag`（`rc=0`）与 `FPImportKeybag`（`rc=0`），随即在手机 `/tmp/fp_test/arm64e_enroll/SC Info/SC Info.sidb` 生成 `864 B` 的真 `arm64e` 凭据库，拉回电脑即可。

#### 3.4 离线解码生成 16 字节 `credential.bin` 并清理 VM
1. 克隆开源 [DrWhax/unfairplay](https://github.com/DrWhax/unfairplay)（需 `Go >= 1.26.0`），创建 `cmd/probe_arm64e/` 目录并将本仓 [probe_export.go](../scripts/fairplay/probe_export.go) 与 [probe_arm64e_main.go](../scripts/fairplay/probe_arm64e_main.go) 复制到位后运行：
   ```bash
   git clone https://github.com/DrWhax/unfairplay.git
   mkdir -p unfairplay/cmd/probe_arm64e
   cp scripts/fairplay/probe_export.go unfairplay/internal/recovery/probe_export.go
   cp scripts/fairplay/probe_arm64e_main.go unfairplay/cmd/probe_arm64e/main.go
   cd unfairplay
   go run ./cmd/probe_arm64e --sinf <阶段2下载App的.sinf> --sidb <SC Info.sidb> --mac <VM_EN0_MAC_HEX> --out credential.bin
   ```
   解码器自动枚举 `key_id ∈ {1, 2}` 与 `accountClassDigest` / `legacyAccountDigest`、`valu` 窗口并验证 SINF，命中后以 **`0600` 权限写出 16 字节个人 `credential.bin`**，同时打印你的账号选择器 `<8hex_user>:<8hex_key>`（`8hex_user` 为 64 位 Apple DSID 的低 32 位十六进制，`8hex_key` 通常为 `00000002`）。
2. **清理与收尾**：
   - 删除手机 `/tmp/fp_test/` 临时目录；
   - 删除 VM `/tmp/fpd_test/` 临时目录，并**务必还原 VM 原版 `opencore.iso`（重新开启 SIP）与原 DNS 设置**；
   - **安全保管好本地 `credential.bin`**（不要上传到网络或与他人共享，同一份可反复重刷复用）。

---

### 阶段 4：导入 `credential.bin` 并享受 App Store 无感自动解密安装

1. **推送并持久化导入个人凭据（自动启用 `0600` 保护与触发器）**：
   ```bash
   # 将个人 16 字节 credential.bin 推送至手机临时位置
   python scripts/host/hot.py push ./credential.bin /private/var/tmp/my_cred.bin --mode 0600

   # 调用内置 /redwood/bin/redwood_fpdec 导入并规范化存储到 /private/var/hakios/fairplay/<8hex_user>_<8hex_key>.cred (0600)
   python scripts/host/hot.py run /redwood/bin/redwood_fpdec --import /private/var/tmp/my_cred.bin --selector <8hex_user>:<8hex_key> --json

   # 立即删除临时明文；redwood_anisetted 通过 kqueue 监听到新凭据后会自动置位 .rw_fpdec_armed 并补扫已有应用
   python scripts/host/hot.py run /bin/rm -f /private/var/tmp/my_cred.bin
   ```
   > 若需手动确认守护进程状态，可在电脑端开启一次 USB 端口转发后查看：
   > ```bash
   > # 终端 1：建立本地转发
   > python scripts/host/hot.py tunnel 16969 127.0.0.1:6969
   > # 终端 2：查询 status（期望看到 "cred_count":1 及你的 selector）
   > curl -fsS http://127.0.0.1:16969/v1/fairplay/status
   > ```
   > （如未自动生效，可再执行 `redwood_bio_ctl anisette off` 后 `redwood_bio_ctl anisette local` 手动拉起刷新。）

2. **日常 App Store 下载体验（安装动画同步解密，下载即用）**：
   - 现在直接在 NX789J **App Store** 中点击任意已购/免费应用下载：
   - 下载阶段由 `libredwood26_store.dylib`（[inject_store26.m](../userland/inject_store26.m)）切换至 Variant B 并透传配套 `.sinf` 到 `AppInstallInstallTask`；
   - 安装阶段当 `installd` 执行到 **`-[MIInstallableBundle finalizeInstallationWithError:]`（桌面转圈进度约 80%）** 时，[inject_fp26.c](../userland/inject_fp26.c) 检测到 `.rw_fpdec_armed` 后会**同步阻塞通知 `redwood_anisetted`** 调用 `redwood_fpdec --bundle <App.app> --resign /var/jb/usr/bin/ldid`；
   - **只有全部主二进制与 App Extensions/Frameworks 解密重签完成后**，`installd` 才会继续执行 `LaunchServices` 注册并结束桌面安装转圈动画。因此**安装动画刚一结束即可直接点击秒开**，无需再额外等待！

3. **补救处理（针对导入凭证前已下载但尚未解密的老应用）**：
   ```bash
   python scripts/host/hot.py run /redwood/bin/redwood_fpdec --scan-installed --resign /var/jb/usr/bin/ldid --json
   ```

---

## 四、端侧运行验收与排障速查

### 4.1 常规状态巡检命令

```bash
# 1. 一键只读体检（需当前仓库 verify_store_install_live.py 通过检查）
python scripts/kernel/verify_store_install_live.py --com7 <COM_PORT>

# 2. 检查 FairPlay 凭据与激活标记
python scripts/host/hot.py run /var/jb/usr/bin/ls -la /private/var/containers/Bundle/Application/.rw_fpdec_armed /private/var/hakios/fairplay/

# 3. 查看最新下载改写与安装动画同步解密日志（注意：切勿把含个人 token 的原始网络日志直接公开上传）
python scripts/host/hot.py run /var/jb/usr/bin/tail -n 50 /private/var/tmp/store_console.log
python scripts/host/hot.py run /var/jb/usr/bin/tail -n 30 /private/var/log/redwood_fpdec.log
```

### 4.2 常见异常与精确对应排查点

| 现象 / 错误 | 根因位置 | 排查与解决方法 |
| :--- | :--- | :--- |
| 下载后点击“打开”或桌面图标立刻闪退 | 解密未触发或失败，二进制仍为 `cryptid=1` | 1. 查 `/private/var/log/redwood_fpdec.log` 是否有 `trigger=installd_http` 或 `trigger=installd_req` 且 `errors=0`；<br>2. 用 `redwood_fpdec --inspect /private/var/containers/Bundle/Application/<UUID>/<App>.app --json` 检查 `encrypted_binaries` 与 `credential_match`；<br>3. 若 `key_mismatch`，说明机内 `.cred` 对应的 Apple ID 与下载该 App 的账号不一致。 |
| 新装 App 日志未出现 `installd_http` / `installd_req` | `.rw_fpdec_armed` 未生成或镜像尚无该挂钩 | 1. 确认 `vendor_boot_a` 包含最新 `inject_fp26.c`（`wave30-fpinstall` 及之后版本）；<br>2. 确认 `/private/var/containers/Bundle/Application/.rw_fpdec_armed` 存在且 `/redwood/bin/redwood_anisetted` 存活。 |
| `PRE_DEC` 页面校验全 0 匹配或 `sig_binding_mismatch` | `AppInstallInstallTask` 读取了 Variant A 的旧 `.sinf` | 检查 `/private/var/tmp/store_console.log` 是否出现 `AppInstallInstallTask injected rewritten SINF (... src=mem_item|disk_tmp)`（需使用修复后的 `inject_store26.m` 版本）。 |
| `Anisette` 服务掉线或无法连接认证服务器 | `anisette_url.txt` 缺失或网络 DNS 问题 | 重新执行 `redwood_bio_ctl anisette local` 与 `redwood_bio_ctl test-anisette`。 |
| 开机失败或升级 `vendor_boot_a` 后卡死 | 单次试跑触发保护机制 | 强制长按电源键重启即自动回落至原厂无损 **Android Slot `_b`**；在 Android `_b` 执行 `run_stage1_trial.py ... --collect-only --restore-a` 即可恢复原厂 Slot A。 |
