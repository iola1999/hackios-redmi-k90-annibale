# Release 执行清单

每次发版按本清单从上到下执行。命令和脚本行为见[开发指南 §10](../development.md#10-生成-release)，版本号规则见[开发指南 §11](../development.md#11-版本号)；本清单列出每一步的检查点，以及以前发版时出过的问题和现在的检查方法。发版中遇到新问题，修好后把检查写回本清单，与发布记录一起提交。

## 1. 定版本号与发布范围

- 按开发指南第 11 节定版本号。要调整分区、迁移或清空 `darwin_var`、换 iOS 版本时升次版本号；用户只需重新合成并刷入 `boot-ios.img` 时升修订号。
- 三个仓库各自执行 `git log <上一版标签>..HEAD`，按用户可见的变化归类。每一条进展都要有提交说明、进度表或专题文档里的真机或主机验证来源，没有来源的不写进发布说明。
- 按用户的来源版本分别列出升级操作：只刷引导镜像、迁移数据盘、调整分区，还是重写系统盘。每种操作都要对应体验说明或部署手册里的一节，发布说明只写顺序和链接。
- 在[更新日志](../../CHANGELOG.md)按版本倒序列出用户能看到的变化，核对升级表的适用版本。标明哪些功能仅在实验包上验证，发布后补上发布日期和对应的 Release 链接。

## 2. 发版前的仓库状态

- 三个仓库的改动已提交并推送。提交前运行 `python3 tools/check-docs.py` 和改动相关的主机测试，推送前按 AGENTS.md 第 3 节检查推送范围的隐私信息。
- 判断某个改动有没有进入发布分支时，用 `git log k90-port -- <文件>` 看文件历史，再比对文件内容。只看某个提交是否为祖先会误判：内容可能经整合提交合入。v0.2.0 准备时曾以为硬件 CRC32 没有合入，实际 11-13 已由内核 `c722b945` 合入，`v0.1.4` 也带着它。
- 日常工作区的构建树不能作为发布依据。`xnu26/build-macos.sh` 只把覆盖目录里的文件复制进 `xnu-src`，不会还原已经不在覆盖目录里的文件，构建过其他分支后树里会留下那些文件。发布一律在新克隆里构建，并按第 4 节比对内核字节。

## 3. 新克隆与仓库外的输入

在工作区旁边新建克隆，目录名带版本号，例如 `git clone --recurse-submodules https://github.com/iola1999/hackios-redmi-k90-annibale.git ../hackios-release-vX.Y.Z`，再按开发指南第 10 节第 2 步复用 IPSW、提取结果、固件和参考 loader。

- `hackios-xnu-userland/fw-camera` 在日常工作区是指向 `../hackios-xnu-kernel/out/fw-camera` 的符号链接，`cp -R` 只复制链接本身。开发指南第 10 节第 2 步的命令同时复制 `hackios-xnu-kernel/out/fw-camera` 目录；漏掉时 `build-all.sh` 开头报缺少 `com.qti.sensormodule.*`。
- `build-all.sh` 的 ios 步骤把 `hackios-xnu-kernel/out/ipsw/v57/26` 作为 `IPSW_DIR` 传给 `fetch.sh`（顶层 `36dbbfb`）。此前 `fetch.sh` 按内核检出里的 `ios26` 链接推算 IPSW 目录，新克隆还没有这个链接，ios 步骤报 `no ../out/ipsw/v57/26/os.dmg`。
- 内核检出里指向用户态仓库的链接（`userland`、`ios26`、`tools/apfs`、`tools/mesa`）由 `package.py` 启动时补建，不需要手工创建。
- 需要的 Docker 镜像：`hackios-dev:latest`（Mesa 补丁准备）和 `ubuntu:24.04` 的 arm64、amd64 两个平台（Linux 版 `apfs-tool`，第一次构建会联网拉取镜像和软件包）。

## 4. 构建与比对

在新克隆根目录执行 `RELEASE_VERSION=vX.Y.Z tools/release/build-all.sh > out-build-all.log 2>&1`，每一步的日志在 `out/release-build/<步骤>.log`。脚本退出码为 0 只说明每一步的命令成功，下面几项还要逐一核对。

「K90 控制」在独立构建和发布构建中共用 `hackios-xnu-userland/userland/control_ipa.py`。检查两条路径用相同输入生成的 IPA 摘要一致，图标与 `CFBundleIcons` 对应，签名验证成功。复用打包目录时，`verify_app_pack` 会核对控制应用、设置服务、软件包导入程序、打包脚本及源码清单，并比对 IPA 内的软件包清单与许可文件。

发布入口将 `AV_TEST` 置为 `0` 并清空 `AX`。验证系统盘不含测试短片和界面诊断库，控制应用只附带下载清单与许可，不内置第三方安装包。

- 每一步的用时与上一版对照，明显偏快或偏慢时先读日志再继续。v0.2.0 在本机（30 核）上内核全量构建约 80 秒、Mesa 37 秒、打包 9 秒；`v0.1.4` 的内核用了约 40 分钟，当时告警屏蔽没有生效，日志约 800 MB。
- 内核：新克隆的 `hackios-xnu-kernel/out/xnu12377-local.bin` 与最后一次真机验证的内核比 SHA-256。不同时先查清差异来源，不能直接发布。v0.2.0 与 `12377-nvram1` 逐字节相同。日常增量构建按 [k90auto 说明](../../tools/k90auto/README.md)每次换新的 `KERNEL_UUID`，发布构建用 `xnu26/build-macos.sh` 的默认值，两者的 LC_UUID 不同；比对前先把真机内核的 LC_UUID 改成默认值，再比 SHA-256。
- 组装前核对发布清单中的 `payload/kernel.bin` SHA-256。日常诊断和独立发布载荷均拒绝 `modem_enroll` 参数；该检查与清单摘要校验均不能代替上面的内核构建来源核对。
- loader：`build-all.sh` 用最后一个改动 `xnuloader/` 的提交作为 `BUILD_ID`，与测试机上 `fastboot -s xnuloader getvar build-id` 读到的值对照。
- loader 版本：`build-all.sh` 把 `RELEASE_VERSION` 作为 `LOADER_VERSION` 传给 `xnuloader/build.sh`，`out/release-build/loader.log` 里的 `build.sh: loader version` 一行应为 `vX.Y.Z`。漏设时得到 12 位提交哈希（有改动时带 `-dirty`），第 5 节的 `build-release.py` 会拒绝打包。
- 引导镜像：`python3 -I hackios-xnu-kernel/prebuilt/avb/avbtool.py info_image --image hackios-xnu-kernel/out/boot-a-ios.img` 显示 96 MiB 的镜像和指向 vbmeta 的页脚。原因见第 9 节的 AVB 页脚一项。
- `apfs-tool`：`out/apfs-tool/` 里有 `apfs-tool-Darwin`、`apfs-tool-Linux-x86_64`、`apfs-tool-Linux-aarch64`。macOS 版用 `lipo -info` 确认含 arm64 与 x86_64，`vtool -show-build` 的 `minos` 为 13.0，`otool -L` 只依赖 `/usr/lib` 下的系统库；Linux 版用 `file` 确认为静态链接。
- 每个 `apfs-tool` 都用转换测试跑一遍：`APFS_TOOL=<程序> python3 hackios-xnu-userland/tools/apfs/test_annfs.py --rounds 2 --objects 3000`。测试用 `hackios-xnu-userland/xnu-deps/build/apfsprogs/apfsck/apfsck` 检查结果，新克隆里没有它，在日常工作区运行，或先在新克隆执行 `build-apfsck.sh`。`tools/apfs` 自上一版没有改动、程序与上一版发布记录的 SHA-256 相同时，至少跑本机架构一遍。x86_64 的 macOS 版用 `arch -x86_64` 包一层，Linux 版用 `docker run --platform linux/<平台>` 包一层，并把 `/var/folders` 挂到容器里的同一路径。

## 5. 生成发布包

在新克隆根目录执行开发指南第 10 节第 4 步的 `build-release.py`，带上 `--expect-boot hackios-xnu-kernel/out/boot-a-ios.img`。

- `build-release.py` 从 `hackios-xnu-kernel/xnuloader/loader-phone.efi` 读出 loader 版本，与命令行的版本号不一致时停止。按提示执行 `RELEASE_VERSION=vX.Y.Z tools/release/build-all.sh loader` 重建 loader 与 `boot-a-ios.img`，再重新生成。

- 如果应用库、注入清单或其打包记录与当前检出不符，`build-release.py` 会停止。运行 `tools/release/build-all.sh package` 重建根盘，再按本节重建参考引导镜像并生成发布包。这项 SHA-256 检查只用于发现旧产物或文件混用。

- 报「firmware this script does not know」时，根盘 `fw/` 里多了手机来源的文件，按开发指南第 10 节「发布配方的维护」补生成配方、`assemble.py` 的输入和体验说明第 5 步。改动先在日常工作区提交推送，克隆里 `git pull` 和 `git submodule update` 后再生成；改之前可以把改过的脚本复制进克隆，用 `--allow-dirty -o out/release-trial` 试跑，试跑后还原。

- 解包核对文件清单：新增的脚本和程序都在包里（v0.2.0 起包括 `annfs-to-apfs.py`、`build-apfsck.sh`、`apfsprogs-host.patch`、`avbtool.py` 和三个 `apfs-tool`），`manifest.json` 的三个提交与已推送的提交一致。
- 与上一版的发布包逐项比对文件清单，新增的每个文件都要确认来源。
- 末尾的 review 行逐个确认来源，「property list edits carry N bytes」与上一版对照没有明显增大。
- 生成手机固件的脚本（`camsensor.py`、`camtuning.py`）在 `userland/build.sh` 里的参数有变化时，同步 `build-release.py` 的 `CAMERA_PROFILES`、`CAMERA_TUNINGS` 和 `assemble.py` 的调用。`build-release.py` 不重新生成这些文件，参数不一致只在第 6 节合成时报「the phone's firmware differs」。
- `assemble.py` 或 `localfiles.py` 有改动时，按开发指南第 10 节第 5 步在 Linux 容器里解包合成一次。

## 6. 上机验证

用发布包在 macOS 上执行一次 `assemble.py build`，把得到的 `boot-ios.img` 刷进测试机，确认用户拿到的镜像能启动。设备操作遵守 AGENTS.md 第 5 节。

- 经 `tools/k90auto/reboot-lk.py` 从驻留 loader 进入 LK，记录 `fastboot getvar max-download-size`。loader 外壳有变化时，按体验说明第 7 步用 `fastboot boot payload/loader-shell.img` 临时启动一次，看到开机菜单后再回到 LK。
- 刷入 HackiOS 所在槽位（如以 A 槽为例执行 `fastboot flash boot_a`、`set_active a`、`reboot`），确认 loader 的 `build-id`、内核版本与第 4 节一致，开机菜单的 `Loader` 一行和 `getvar version-bootloader` 为 `vX.Y.Z`。核对 iOS 标题的版本及构建号与已安装系统卷的 `SystemVersion.plist` 一致，确认默认镜像自动启动到锁屏和主屏。
- 体验说明里新增或改动的命令，在测试机的 Android 下原样执行一遍，再用读出的文件合成刷机用的镜像。
- 按本版的进展逐项抽查，至少覆盖需要用户操作的部分（v0.2.0 为 APFS 数据卷、NVRAM 与背光、panic 日志保存）。功能结论看用户最终看到的状态：背光要看开机完成后的亮度，不能只看驱动启动时的值。
- 核对独立启动载荷的实际 cmdline 带 `pcie=10`，且所用内核含本树的[内核默认值](../../hackios-xnu-kernel/xnu/files/pexpert/gen/annibale_boot_defaults.h)（`mkstandalone.py` 拒绝缺少默认值的内核），其中有 `wifi_station=1`。用默认镜像打开「设置 → 无线局域网」，确认能扫描并加入受控热点。
- 从 `v0.3.1` 起同时核对 `wifi_awdl=1`、`awdl0` 的 IPv6 链路本地地址和「照片」分享页的设备发现。若基带停在 `modem_state=2`，记录两次 PAS 调用的实际返回值或未执行阶段，保留首次启动日志，再用同一镜像重启复测。将基带就绪、SIM 状态和驻网结果分开记录，见 [v0.3.1 验收](../progress/2026-12-14-release-v0.3.1.md#3-真机验收)。
- 从 `v0.3.2` 起，核对默认包的 `libannibale-vt.dylib` 包含 Iris AVC 编码器，`etc/inject.conf` 列出 `airplayd`。按[屏幕镜像检查](../../tools/k90auto/README.md#屏幕镜像检查)连接 macOS 原版接收器，核对桌面翻页和停止镜像。分别记录接收帧数、解码丢帧和连续操作期间的显示帧数。
- 验证结束后设备留在 iOS 桌面。

## 7. 发布说明

[下一版发布说明草稿](release-next.md)按本版进展、已知问题与验证范围、安装与升级、源码四节编写。定版时与[更新日志](../../CHANGELOG.md)同步填写版本号和更新日期，按三仓实际选用的提交核对候选改动、默认开关和升级方式。发布前将草稿中的主分支链接改为本版标签链接。

图形数据按 [K90 分场景对照](../analysis/2026-12-27-idroid-reference-review.md#10-k90-真机对照2026-12-28)引用。区分界面帧率和片源帧率，列出实验功能的开启条件。引用耗时降幅时写明测量的是呈现阶段、合成函数还是单条管线。

- 进展只写有来源的结果，数字与出处一致。
- 按[文档写作约定](../../AGENTS.md#1-文档写作约定)核对[中文 README](../../README.md)、[英文 README](../../README.en.md)和[体验说明](../user-guide.md)。只同步本版会改变用户选择、操作或风险判断的内容。对照发布包检查命令、选项和菜单名称，确认升级链接指向对应版本的步骤。
- 安装与升级按来源版本分别写。需要用户执行命令的，给出完整命令或带标签的文档链接（`blob/vX.Y.Z/...`），写明顺序、每一步失败时数据是否已改动、能否回退。
- 已知问题包括本版新引入的风险和没有验证的路径。
- 中文写作规则同其他文档：直接写结论和操作，不写宣传语。

## 8. 发布、标签与记录

- `gh release create vX.Y.Z <tar.gz> <.sha256> <sapd-src.tar.gz> <sapd-src.tar.gz.sha256> --title "vX.Y.Z（YYYY-MM-DD）" --notes-file <发布说明>`，不勾选 pre-release。发布后用 `gh release view` 核对附件摘要与本地一致。
- 三个仓库在发布提交上打 `vX.Y.Z` 标签并推送。
- 写发布记录 `docs/progress/<日期>-release-vX.Y.Z.md`（范围、产物摘要、构建与上机校验、本次发现的问题），进度表加一行，文档入口加链接；本次遇到的新问题同时写进本清单第 9 节。

## 9. 历次发版遇到的问题

`v0.3.9` 的 USB 注入测试会优先使用发布内核已有的预留节。构建内核后运行 `python3 hackios-xnu-kernel/tools/tests/test-usb-inject.py`，检查正式内核只含一组预留节、注入结果通过校验、畸形输入被拒绝。重新构建草稿时先核对目标提交，替换附件后再比对三仓标签、包内清单和下载摘要。

| 版本 | 问题 | 处理与现在的检查 |
|---|---|---|
| v0.1.4 | 新克隆缺少内核检出里指向用户态仓库的未跟踪链接，`package.py` 和 Mesa 准备步骤找不到文件 | `package.py` 启动时补建（第 3 节） |
| v0.1.4 | 日常 Mesa 构建树缺补丁 `0018`，从仓库重建的 AIR 库与设备上的不同 | `build-air.py` 比对补丁摘要后才构建 |
| v0.1.4 | `build-macos.sh` 的告警屏蔽参数不生效，全量构建日志约 23 万条告警 | 已修正；第 4 节对照各步骤用时 |
| v0.1.4 | GPU 固件的文档位置写错；相机寄存器表、`AVCaptureSession.plist` 和 Angel 任务的缓存键没有发布配方 | 已补齐；新增手机来源文件时按开发指南第 10 节「发布配方的维护」处理 |
| v0.1.4 | 设备恢复时 `oem recovery` 两次中一次赶不上启动菜单窗口 | 上机前按[引导目标切换 SOP](device-boot-target-sop.md) 收敛到 `idle` 的驻留 loader |
| v0.2.0 | 复制输入时 `fw-camera` 只复制了符号链接 | 开发指南第 10 节第 2 步同时复制 `hackios-xnu-kernel/out/fw-camera`（第 3 节） |
| v0.2.0 | 新克隆的 ios 步骤找不到 IPSW | `build-all.sh` 显式传入 `IPSW_DIR`（第 3 节） |
| v0.2.0 | 把已合入的硬件 CRC32 误判为只在本地构建树里 | 按文件历史和内容判断（第 2 节）；第 4 节比对内核字节 |
| v0.2.0 | 测试机刷入 24,373,248 字节的 loader 镜像后，A 槽被 LK 标为不可启动：`boot_a` 末尾残留的 AVB 页脚指向 23,699,456 字节处的 vbmeta，被新镜像覆盖 | `reseal-loader-img.py` 输出 96 MiB 并带镜像自己的页脚（内核 `db943b83`）；第 4 节检查 `info_image` |
| v0.2.0 | 根盘新增由手机 Chromatix 调校文件生成的 `fw/camera-*.isp`，`build-release.py` 报未知固件 | `build-release.py` 加 `CAMERA_TUNINGS`，`assemble.py` 从 `--camera` 目录读取调校文件，体验说明第 5 步增加读取命令（第 5 节） |
| v0.2.0 | `camtuning.py` 说明把调校文件的手机路径写成 `/vendor/lib64/camera/`，实际在 `/odm/lib64/camera/` | 体验说明新增的命令在测试机上原样执行（第 6 节） |
| v0.2.0 | 发布说明草稿按驱动启动值写了「亮度跨重启保留」，发布镜像上 CoreBrightness 随后把亮度设为 140 nits | 功能结论按开机完成后用户看到的状态核对（第 6 节） |
| v0.2.0 | 本机编出的 `apfs-tool` 的 `minos` 是本机系统版本（27.0），并依赖 Homebrew 的 OpenSSL 动态库；Linux 上新写入引擎用到的 `ENOATTR`、`__unused` 和 `os/base.h` 在 glibc 里没有 | macOS 版用 CommonCrypto 并指定最低 macOS 13，Linux 版补兼容头并静态链接（用户态 `c86af29`）；第 4 节检查依赖并逐个跑转换测试 |
| v0.2.1 | 在新克隆里运行 `test_annfs.py` 报找不到 `apfsck` | 在日常工作区运行或先编译 `apfsck`（第 4 节） |
| v0.2.2 | 新克隆的内核与真机验证的 `12377-lens` 有 16 字节不同，位置是 LC_UUID：日常构建每次换 `KERNEL_UUID`，发布构建用固定值 | 把真机内核的 LC_UUID 改成默认值后比 SHA-256（第 4 节） |
| v0.2.2 | `camtuning.py` 改为按传感器模式的读出区域映射镜头阴影表（内核 `aa069aef`），多了模块文件和模式号两个参数；`assemble.py` 仍只传调校文件，用户合成的 `camera-*.isp` 与根盘里的不同，合成时报「the phone's firmware differs」 | `CAMERA_TUNINGS` 同时记录模块文件和模式号，`assemble.py` 一并传给 `camtuning.py`。`build-release.py` 不重新生成手机固件，这类差异只在第 6 节合成时出现；生成固件的脚本参数有变化时，对照 `userland/build.sh` 检查发布配方 |
| v0.2.3 | 新克隆 `xnu26/apply.sh` 因 `30-iokit%conf%files.patch` 块头行数未随新增 `+iokit/Kernel/AnnibaleSMC.cpp` 更新（`+80,25` 实际 `+80,26`）报错退出；`TrollStore` 新提交 `582b283` 未推送到远端导致 `git clone --recurse-submodules` 中止 | 改动 `xnu26/patches/*.patch` 后用 `git apply --check` / `patch --dry-run` 校验块头行数；新克隆或发版前先核对包括 `TrollStore` 在内的全部子模块指向提交均已推送远端 |
| v0.2.4 | XNU `newvers.pl` 在发布构建生成的 `Darwin Kernel Version` 字符串中默认嵌入宿主机当前构建用户名 | 发布构建前核对内核版本字符串，后续已在 `KERNEL_BUILDER` 路径统一覆盖为固定构建名 `builder:xnu12377` |
| v0.2.5 | `xnu12377-local.bin` 与真机增量编出内核同长且符号名一致，但 `__DATA`/`OSMetaClass` 段内符号按并行编译顺序排列不同导致字节偏移diff；历史提交信息重写时需同步更新子模块 gitlink 与远端标签 | 核对 `otool -l` 段布局、长度与 `nm -n` 排序符号全集一致性；全仓提交重写按「子模块优先、核对无树差、更新标签与指针」流程并提前建立本地备份引用 |
| v0.2.6 | 最后一次真机验证的 `12377-s2s` 在暂存根里构建，`__cstring` 里的源码路径带工作区绝对前缀，比发布内核大 16,632 B，SHA-256 无法直接比 | 比 `otool -l` 各节大小与 `nm` 符号名集合，`__cstring` 去掉路径前缀后比字符串集合 |
| v0.2.7 | `build-release.py` 仍要求已删除的 `inject_cellular.inc`；macOS 清理 `/tmp/mesa-rebase/venv/bin/meson`；`deps-macos.sh` 从 GitHub 拉取 `theo-xnu` 停顿 | 在 `6657a009` 修复 `build-release.py` 来源清单与单测；通过 `AIR_VENV` 指定含 `meson` 的环境；复用同提交本地干净 `theo-xnu` 副本完成 `kernel` 构建 |
| v0.3.0 | `package.py` 新增 `lib/CommCenter` 无本地合成配方且 `flashboot.apfs` 携带 `Info.plist`；`xnu26/patches/series` 将 `netinet6` 误写为 `netinet`；独立载荷达 60.05 MiB 超过 `handoff-loader-v19.img` 的 55 MiB BootShim 上限 | 在 `bd79f16`/`b613d1e` 将 `mkcommcenter.py` 改为纯 Python 原地重算 CodeDirectory 哈希并新增 `commcenter` 配方（`FORMAT=3`），`mkbbfw.py`/`bbfw_extract.c` 改为全符号链接提取；在 `1f184a6d` 修正 `series`；改用 128 MiB 的 `handoff-loader-limit.img` 封装并更新 `build-all.sh` 默认值 |
| v0.3.1 | macOS 在 `umask 077` 下解包并合成时，文件树一致但根盘字节与参考不同，两端 zlib 版本相同 | 在仅当前用户可访问的目录里用 `umask 022` 重新解包并合成，核对根盘和通用引导镜像均匹配。设备专用镜像仍按 `0600` 保存 |
| v0.3.3 | 新克隆的内核步骤在 `mk-ath12k.sh` 下载 FreeBSD 源码包时失败退出，`curl -s` 不输出原因，`kernel.log` 只留下启动 `mk-ath12k.sh` 的一行 | 把日常工作区 `hackios-xnu-kernel/xnu-deps/build/ath12k/` 下的 `freebsd-15.1-src.txz` 硬链接进新克隆，脚本仍校验 SHA-256，再只重跑 `kernel loader android apfstool` 四步 |
| v0.3.3 | `mkstandalone.py` 开始读取内核默认值头文件，发布包没有带上它，解包后 `assemble.py build` 在封装引导镜像时报找不到 `annibale_boot_defaults.h` | 头文件加入 `build-release.py` 的 `BUNDLED_TOOLS`；`test-build-release-provenance.py` 检查 `mkstandalone.py` 读取的头文件在清单里。第 5 节解包后的合成必须在发布前跑通 |
| v0.3.4 | 干净构建的基础盘已有 `com.annibale.orientd.plist`，打包仍要求它是新增文件，校验失败却只显示 `unexpected files: []` | 计算新增作业时扣除基础盘已有路径。失败时分别列出意外新增和缺少的文件，继续检查 `orientd` 摘要、作业属性和启动缓存 |
| v0.3.5 | 准备阶段用时远超以往：从 GitHub 克隆用了 591 秒，容器里的 apt 从 `ports.ubuntu.com` 下载只有约 150 KB/s，Mesa 源码包也重新下载 | 从本地路径克隆，源码包和依赖先从日常工作区复制，apt 换就近镜像站（同一批软件包 12 秒装完），命令见[开发指南第 10 节](../development.md#10-生成-release)第 1、2 步 |
| v0.3.5 | 把日常工作区的 Mesa 源码包硬链接进新克隆后，容器没有及时看到该文件，`curl` 又下载一次并写进同一个文件，日常工作区的源码包被截断 | 从另一份独立副本恢复并校验 SHA-256。下载工具可能写入的文件一律用 APFS 克隆（`cp -c`）复制 |
| v0.3.5 | 根盘的 `bin/bluetoothd` 是改过两条指令并重签名的 iOS 程序，被当作本项目文件放进发布包。预发布包 `v0.3.5-g48.1` 已带有它，正式版在发布前与上一版比对文件清单时发现 | 改为由用户从自己的 IPSW 生成（`FORMAT=4`）。`build-release.py` 按 `LC_UUID` 检查包内程序，发现改过的 iOS 程序即停止。第 5 节仍要与上一版逐项比对文件清单 |
| v0.3.10 | 新克隆缺少 `hackios-xnu-userland/xnu-deps -> ../hackios-xnu-kernel/xnu-deps` 符号链接，与后台 `kernel` 并行执行的 `mesa` 阶段因找不到 `xnu-deps/host/bin` 提前退出；`e814362` 为 `assemble.py` 增加 APFS 元数据校验后，`test-usb-inject.py` 的合成桩用例因写入伪造 `root.apfs` 报错 | 新克隆阶段预先建立 `hackios-xnu-userland/xnu-deps` 符号链接并创建 `xnu-deps/host/bin`；独立校验用 `usb_inject.py verify` 核对正式内核并保持 `residual_stock_vas=0` |
| v0.3.15 | `test-loader-boot-line.py` 和 `test-loader-nvram-bootargs.py` 单独编译引导参数代码时缺少 `struct xnuloader_device_identity` 的完整定义 | 两组测试均引入引导程序的 `efi.h` 和 `device_identity.h`，使用实际机型结构校验 NVRAM 参数。调整机型字段时同时运行这两组测试和 `test-loader-identity-audio.py` |
| v0.3.15 | USB 组装测试原先写入四个占位字节，无法通过 APFS 元数据检查。改用真实卷后，参考文件名不同也会改变卷 UUID | 参考卷与组装卷分别在独立目录生成，均命名为 `root.apfs`。用生产工具建卷，核对根盘摘要和交给封装步骤的内核。发布前同时运行 `test-usb-inject.py` 与独立校验 |
