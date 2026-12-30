# K90 无人值守桌面测试

这组脚本在没有人操作手机的情况下完成一轮桌面测试：启动带 GPU 加速的 iOS 26，自动解锁、执行一段固定的点按和滑动，截图并拉取日志，结束后复位回 loader，再汇总帧率、温度、CPU 档位和渲染错误。日常入口是 `cycle.py`（第 8 节）；第 3 节是按目录排队的方式。设备操作的约束见 [AGENTS.md](../../AGENTS.md) 第 5 节，命令细节见[真机调试手册](../../docs/plan/device-test-playbook.md)。

槽位说明：HackiOS 与 Android 可位于 A／B 任一槽位；本组脚本目前默认按「HackiOS（loader）在 A 槽、Android 在 B 槽」编写（`cycle.py`、`reboot-lk.py`、`recover-loader.py` 默认执行 `set_active a`，`recover-loader.py` 断言 Android `ro.boot.slot_suffix` 为 `_b`）。Android 在 A 槽的设备需对调命令里的 `a`／`b`，并同步调整这些脚本。

## 1. 前提与产物位置

- 设备通过 USB 连接主机；`cycle.py` 自动将独立运行态、收尾态或对侧 Android 槽位收敛到驻留 loader 的 `idle` 状态（`fastboot -s xnuloader getvar result` 输出 `result: idle`）。同一设备一次只跑一个队列。
- 设备连接枚举按通道区分：`adb` 只覆盖 Android，`fastboot` 只覆盖 LK 与驻留 loader；运行中的 HackiOS 通过苹果原生 USB（usbmuxd）枚举，`adb devices`／`fastboot devices` 为空不能判定离线。先用 Finder、`ioreg`、`/var/run/usbmuxd` 和 `tools/k90auto/usbmux.py` 的 `discover()`／OP_INFO（返回 `board=annibale`、`osversion`）核对设备在线，再执行命令；`system_profiler` 可能列不出该设备。
- 驻留双启动 loader 刷写在 HackiOS 所在槽位的 `boot` 分区（本地默认产物 `hackios-xnu-kernel/out/boot-a-ios.img`），构建见 [annibale UEFI 与 loader 镜像构建](../../docs/analysis/annibale-uefi-build.md)，刷写见[真机调试手册 §3](../../docs/plan/device-test-playbook.md#3-安装驻留-loader)。
- 主机需要 Python 3.12 或更新版本、`adb`、`fastboot`；截图转换需要 `ffmpeg`，截图统计需要 NumPy。
- 输出目录默认是 `docs/progress/evidence/k90auto`（Git 忽略），可用 `K90_EVIDENCE` 改。一轮的目录是 `kernel-<内核名>-<标签>/`，含 `manifest.json` 和 `run/`（`s###.log` 日志快照、截图、`commands.jsonl`、`reboot.json`、`tour.json`）。
- `run-auto.py` 按 `manifest.json` 校验载荷、辅助盘与启动卷的大小和 SHA-256，核对载荷实际启动参数；要求 loader 报告 `ramdisk-protocol: 1` 且常驻区为空。这里的常驻启动区只接收不超过 64 MiB 的 `flashboot.apfs` 引导卷，系统卷和可变数据都不放入该区域。`EXPECT_PAYLOAD_SHA256`、`EXPECT_ROOT_SHA256`、`EXPECT_BOOT_SHA256` 可再指定期望值，build-id 记入 `reboot.json`。
- loader 版本：`getvar version-bootloader` 返回开机菜单 `Loader` 一行显示的版本（发布版为 tag，开发版为 `xnuloader/` 的 12 位提交哈希，有改动时加 `-dirty`），来源见 [loader 镜像构建 §3](../../docs/analysis/annibale-uefi-build.md#3-装配-loader-镜像)。`getvar version`（`0.5`）与 `getvar build-id` 不变；v0.2.5 及之前的 loader 不认识这个变量，回答空值。

各产物的来源：

- 系统盘 `hackios-xnu-userland/userland/system26.apfs`：构建见[开发指南](../../docs/development.md) §6，磁盘部署见[双系统分区与持久化部署手册](../../docs/plan/dual-boot-setup.md)。
- 启动卷 `hackios-xnu-userland/userland/flashboot.apfs`：在 `hackios-xnu-userland/userland/` 执行 `FLASHBOOT=1 FLASHBOOT_ONLY=1 CRYPTEXES=flash bash build.sh`，只编译 `stage0` 并生成小型 APFS 启动卷。系统卷从 UFS 挂载，切根路径与待完成的真机验收见[根文件系统说明](../../docs/analysis/rootfs-strategy.md)。
- iOS 26 内核（12377 线）从头构建按[内核仓库说明](../../hackios-xnu-kernel/README.md)（[GitHub](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/blob/k90-port/README.md)）§2，构建完执行 `python3 tools/k90auto/register-kernel.py 12377-<名字>`：内核复制为 `hackios-xnu-kernel/out/xnu12377-<名字>.bin`，记录写进 `kernel-12377-<名字>/kernel.json`，`cycle.py --kernel 12377-<名字>` 和 `make-payload.py` 从这份记录取内核并核对哈希。默认内核记录名见 [`cycle.py`](cycle.py) 的 `KERNEL`，新环境先登记本地构建，再用 `--kernel` 指定。
- iOS 26 内核在 Mac 上增量构建：在 `hackios-xnu-kernel/` 下按上一版 `kernel-12377-<名字>/kernel.json` 里 `build.command` 记录的命令执行 `xnu26/build-macos.sh`（`KERNEL_UUID` 换新值）。实际构建树由 [`xnu26/env-macos.sh`](../../hackios-xnu-kernel/xnu26/env-macos.sh) 的 `XNU26_SRC` 选择，`build-macos.sh` 自动同步 `xnu/files/` 的改动。完成后用 `register-kernel.py 12377-<名字> <实际构建树>` 复制产物并登记新的 `kernel.path`、`kernel.bytes`、`kernel.sha256`，`make-payload.py` 从这份记录取内核并核对哈希。
- AIR 库：`build-air.py` 是唯一的构建入口，先把 `hackios-xnu-userland/tools/mesa/air/` 的源码复制进 arm64e 构建树再编译、签名，记录写在 `out/ios26-resume/mesa-arm64e/air-build-record.json`；`--check` 只核对。构建树由 `setup-mesa-arm64e.py` 建立，步骤见 [arm64e 用户态构建 §6](../../docs/analysis/2026-10-28-arm64e-userland-build-path.md#6-构建树从仓库重建)。
- 根盘、Metal 驱动与注入库：`package.py`（第 7 节）。
- Wi-Fi 固件：`hackios-xnu-kernel/tools/mk-fw-wifi.py` 从手机的 modem 分区取出，放在 `hackios-xnu-kernel/out/fw-wifi/`。

## 2. 根盘里的操作脚本与 launchd 任务

- `rc.jobs.desktop`：包含自动屏幕操作的 `etc/rc.jobs` 候选。32 s 滑动解锁，约 120 s 起循环 8 轮，每轮下拉控制中心停 8 s、按 home 收起，再左右翻页。init 每行最多 63 个参数，所以每轮单独一行。
- `jobs/rc.jobs.interactive`：`package.py` 默认优先选择、`cycle.py` 使用的脚本，只启动 `annsh`、`lsprobe`、`framewatch` 等常驻程序，不碰屏幕；屏幕操作由主机经 `rsh.py`／`tour.py` 发送。
- `jobs/` 下其余 `rc.jobs.*` 是诊断轮的操作脚本，用 `JOBS_SOURCE` 选择。
- `jobs/*.plist`：`package.py` 补进根盘的 launchd 任务（chronod、PosterBoard、replicatord、installd、biomed、ReportCrash、linkd、contextstored、dasd、appprotectiond）。chronod 约 120 s 后启动，installd 以 root 运行，biomed 等保持 Apple 的按需启动；理由写在 `package.py` 的注释里。

## 3. 排队方式运行测试轮

```sh
MEMSIZE=340000000 IDENTITY=v57 python3 tools/k90auto/make-payload.py NAME LABEL out/ROOT.apfs "EXTRA BOOT-ARGS"
bash tools/k90auto/run-queue.sh docs/progress/evidence/k90auto/kernel-NAME-LABEL ...
bash tools/k90auto/sheets.sh docs/progress/evidence/k90auto/kernel-NAME-LABEL/run    # 生成 PNG、缩略图和拼图，单帧转换成功后清理对应原图；cycle.py 在每轮结束时自动执行
python3 tools/k90auto/summary.py --markdown docs/progress/evidence/k90auto/kernel-NAME-LABEL ...
python3 tools/k90auto/gestures.py docs/progress/evidence/k90auto/kernel-NAME-LABEL ...
python3 tools/k90auto/frame-split.py docs/progress/evidence/k90auto/kernel-NAME-LABEL 120   # 第二个参数是 fb_hz
```

`make-payload.py` 把内核、辅助盘和启动参数打成载荷，打印本轮目录。已完成功能的启动参数是内核默认值，见 [`annibale_boot_defaults.h`](../../hackios-xnu-kernel/xnu/files/pexpert/gen/annibale_boot_defaults.h)；命令行只带 loader、init、launchd 与注入库要读的参数（[`boot_profile.py`](boot_profile.py) 的桌面配置）和基带一组参数。第四个参数覆盖默认值和配置中的同名键。旧内核缺少当前默认表时，`make-payload.py` 展开兼容参数。SPU 的三项传感器开关随支持它们的内核提供，仍可在命令行显式指定。`--minimal` 传 `boot_defaults=0` 关闭内核默认值，只保留必需参数和显式传入的参数，供底层诊断。常规测试直接使用 [`cycle.py`](cycle.py)。

`wifi_station=1` 和 `wifi_ba=1` 是内核默认值，桌面配置和独立启动镜像在命令行传 `wifi_awdl=1`。接收范围沿用系统设置。对照测试可给 `cycle.py` 传 `--boot-args wifi_awdl=0`，保留普通 Wi-Fi。隔空投送验收前先确认 `kern.annibale.bt_ready=1`，再检查 `awdl0`、发送完成状态和收件内容。

| 变量 | 默认值 | 作用 |
|---|---|---|
| `CPU_ARGS` | `cpus=2 bootcpu=7 small_cores_after=0` | CPU 部分的启动参数 |
| `K90_WIFI_MAC_FILE` | 本机 `hackios-xnu-kernel/fw-wifi/mac` | `pcie=10` 时必需。使用 [发布装配工具](../release/assemble.py) 的 `wifi-mac` 子命令从对应 Android 导出。个人载荷单独保存，manifest 只记录占位符及完整参数的 SHA-256 |
| `GPU_SPEED` | `3` | GPU 档位上限 `adreno8_speed` |
| `GPU_STAGE` | `23` | `adreno8=`；`0` 不起 GPU，内核可以返回 loader |
| `BOOT_IMAGE` | `hackios-xnu-userland/userland/flashboot.apfs` | 启动卷，大小上限 64 MiB（工作区相对路径） |
| `MEMSIZE`、`IDENTITY` | 直接运行 `make-payload.py` 时必填 | 分别指定窗口请求上限和设备身份，也可用 `--memsize`、`--identity` |

`cycle.py` 新建载荷时默认用 `MEMSIZE=340000000 IDENTITY=v57`，并将 `CPU_ARGS` 设为 `cpumask=0x3f bootcpu=5 small_cores_after=0`（从中核启动，4 个中核加 2 个大核）。可通过 `MEMSIZE` 指定对照轮的请求上限，`--reuse` 沿用来源载荷。loader 在缺少 memsize 时按 6 GiB 请求，缺少 identity 时使用 iPhone X（d22）身份，曾导致 UIKit 进程弹出 Misconfigured Device。[批 4 记录](../../docs/progress/2026-11-25-batch4-identity.md)

GPU 档位：`1` 固定 160 MHz；`2`～`N` 时内核按负载和触摸在下限（`adreno8_floor`，默认第 3 档）与第 N 档之间切换。第 3～7 档为 342、389、443、525、607 MHz，8～10 档为 660、734、832 MHz，K90 这颗芯片（speed bin 232）另有 11～14 档 900、967、1050、1100 MHz（`adreno8_cx.c` 的 `adreno8_boot_speeds`，`12377-rate5` 起）。超过本芯片档位数的取值截到最高档（`12377-rate6` 起）；`34209c1` 之前的内核只支持 1。`make-payload.py` 默认 3、`cycle.py` 默认 14，对比轮次时要显式写档位。

`run-queue.sh` 依次运行各目录，每轮默认 420 s，100 s 起每 3 s 截图，每 20 s 拉一次日志（`RUN_SECONDS`；`RUN_TIMING` 格式为 `截图间隔,截图起点,日志间隔`）。它先核对 `manifest.json` 里的载荷存在；复位后退回 Android 时调 `recover-loader.py` 切回 loader；loader 不处于 idle 或该轮失败时停止整个队列。

持续功能测试使用现有持续运行入口：

```sh
K90_FREEZE_OFF=1 python3 tools/k90auto/run-auto.py ROUND_DIR 0 0,0,5
```

- 时长参数 `0` 使用现有持续运行分支，同一运行器串行处理命令和按需截图。相机、Safari、播放等测试复用本次开机，单项完成后设备保持 iOS 运行。
- 结束运行或更换启动载荷时，通过 `run/stop-request` 执行下面的收尾步骤；内核的 DMA 停止、同步和资源保留要求继续生效。

`run-auto.py` 的其余行为与开关：

- USB 启动默认在上传前用主机 UTC 刷新 `boot_epoch`。模板及其授权摘要不变，`run/staged-payload.json` 记录当次上传的载荷摘要、启动参数和采样至启动的间隔。每次重试重新取时。验证设备自身 RTC 时用 `K90_BOOT_CLOCK=rtc`，载荷模板须不含 `boot_epoch`。

- 先上传载荷，再通过 `oem ramdisk` 让 loader 分配内存窗口并接收小型 `flashboot.apfs` 启动卷。运行器核对启动卷长度，接受在请求上限以内、通过下限和对齐检查的实际窗口，并把两个字节数记入 `run/staged-payload.json`。该卷只提供 `stage0` 和挂载目录，系统卷由内核从 `darwin` 分区按需读取，`/private/var` 由 `darwin_var` 直接持久化。
- 亮屏时帧停止达到 `K90_FREEZE_SECONDS`（默认 20）秒，工具提前收尾。背光日志确认熄屏时，冻结检查改看运行时间和 SpringBoard／backboardd 的 Metal 心跳，两者都停止达到同一时限时收尾。唤醒后重新计时。`K90_FREEZE_OFF=1` 关闭这项检查，运行时长由时长参数决定。
- `run/shot-request` 出现时拍一张（`shot-now.py` 写这个文件，`SHOT_ON_ACTION=0` 忽略）；`run/stop-request` 出现时提前收尾。
- `rsh.py ROUND_DIR COMMAND...` 把一行命令（最多 119 UTF-8 字节）交给 `run-auto.py`，经 `oem sh` 发给设备上的 `annsh`，输出从日志取回；内建命令见 `hackios-xnu-userland/userland/src/apps/annsh.c`。输出等待默认为 40 秒，慢原生调用可通过 `RSH_OUTPUT_TIMEOUT` 延长，调用方的子进程期限也要相应放宽。`rsh.py - COMMAND...` 不经过 `run-auto.py`，自行用 `fastboot oem sh` 发送并读取 loader 日志直到命令结束；`run/reboot.json` 中 `left` 为 `running-held` 的留机轮次也走这条路径，已退回 loader 的轮次直接拒绝。直连期间不要让其他进程操作设备。
- `run-auto.py` 先把日志和命令回执写入同目录的 `.part` 文件，写完再替换 `cmd-序号.log`、`sNNN.log` 或回执 JSON。下载失败时保留上次成功的文件。若环形日志在复制时绕回，同一命令的 `exit` 可能排在 `start` 前。`rsh.py` 会继续读取该序号的后续快照，原命令只发一次。超时后仍然乱序时，返回 3 并丢弃乱序输出。
- `ios-state.py ROUND_DIR [--ls PATH] [--sysctl NAME] [--threads PID]` 通过 `rsh.py` 采集只读状态，默认覆盖进程、`trollstorehelper list`、`/Applications`、下载目录和 IPA 暂存目录，结果写入 `run/ios-state-*.json`。`trollstorehelper list` 列出 `/private/var/containers/Bundle/Application` 中已安装的应用；系统应用可通过 `trollstorehelper open` 和主屏复核。命令返回非零会保留在对应记录中；传输失败停止后续查询，并在报告里标明失败命令。
- `ios-state.py ROUND_DIR --bluetooth` 只采集进程和蓝牙启动状态，包含 `bt_ready`、`bt_ended`、`bt_piece`、`bt_uart_baud`、`bt_uart_rx_overruns`。仅对当前轮使用。若该轮为 `running-held`，先确认设备空闲，`rsh.py` 会直连设备。两次采集可比较 `bluetoothd` 的 PID 和累计 CPU 时间，结合[握手与重启记录](../../docs/analysis/2026-12-01-rca-p5-bluetooth-transport.md#26-p6-低速握手失败后的蓝牙服务重启)判读。
- `fetch.py ROUND_DIR DEVICE_PATH OUT` 在设备空闲时先尝试 `outbox`，也可经 `annsh cat` 分块读取。`cat` 路径遇到丢行、缺少结尾行或 `rsh.py` 失败时，从该块起点最多重读 3 次。最终失败时，保留已有目标文件，已校验的连续数据写到 `OUT.partial`。
- 启动日志核对：每份采样日志出现 `== XNULOADER v3 ==`、缺少 `== XNULOADER run (usb) ==`，或 `payload entry 'kernel' size` 与 `manifest.json` 的内核字节数不一致时，判定设备回退到常驻旧内核，`reboot.json` 记 `fallback` 并以非零退出。
- 留机运行：`run/leave-running` 出现时取最后一份日志后结束，内核继续运行，`reboot.json` 的 `left` 记为 `running-held`；下一轮启动前由 `cycle.py` 的 `ensure_loader_idle()` 收敛到空闲 loader。
- 收尾：`oem stop` 后按秒轮询状态（`K90_STOP_WAIT`，默认 70 秒），离开 running 后先 `get_staged` 保存 loader 持有的快照，再取串口日志。自动复位仅接受 `returned`、`returned-held`、`hung`、`hung-held` 及其完整零错误状态；未知状态、格式错误或复位命令失败会停止队列。内核始终不应答时不复位，保存 `running.log` 并以非零退出。`reboot.json` 的 `left` 记复位前的状态，完成条件是 loader 重新应答 idle 且启动卷常驻区为空。源码与实测见[无人值守收尾](../../docs/analysis/2026-10-28-unattended-teardown.md)。
- `returned-held` 表示设备或内存未完成交接。复位成功时 `ready_for_next_run` 仍可为真，但本轮以非零退出；`reboot.json` 的 `failed` 保留失败状态。
- 开机菜单：倒计时期间 `getvar result` 同样回答 `idle`，倒计时结束后菜单自动启动 HackiOS 所在槽位（`boot_<hackios_slot>`）的载荷。`getvar boot-menu` 在倒计时期间回答 `active`，其余时间回答 `off`；判据见 [USB 恢复经验 §6.7](../../docs/analysis/2026-10-25-usb-recovery-lessons.md#67-刚开机的菜单与-fastboot-空闲)。
- `run-auto.py` 在上传前和收尾读到 `idle` 时都查询 `boot-menu`，为 `active` 就发 `oem recovery` 锁定 Fastboot 空闲态；上传前锁定失败则拒绝上传。旧 loader 回答空值或错误时按原逻辑处理。
- 收尾时菜单仍在倒计时，说明设备曾复位后重新开机：输出 `RESTARTED` 一行，`reboot.json` 的 `restarted` 记为 `true`，本轮以失败结束（`failed.state` 为 `idle` 或 `restarted`）。其余情况 `restarted` 为 `false`。

`round-run.py ROUND_DIR [SECONDS] [TIMING]` 是 `cycle.py` 的测试轮启动入口，在 `run-auto.py` 外面加两项：一轮 5 秒内以 `returned` 结束且日志有 `PANIC caller` 时视为早期启动 panic，最多重试 `K90_PANIC_RETRY`（默认 3）次，全部 panic 时以 3 退出；设备处于 LK 时检查 HackiOS 所在槽位重试计数（默认 `slot-retry-count:a`），低于 3 先执行 `set_active` 重置。

### 3.1 向手机推送目录

`push-tree.py` 把主机上的一个目录写到手机数据卷的指定目录，例如把基带固件镜像写入 `/private/var/annibale/baseband/Mav25/`。经 USB 传输，不需要 sshd。默认把整棵目录打成一个 ustar 归档传过去，由 annsh 的 `untar` 解包；`--per-file` 是逐文件传输，用于 annsh 还没有 `untar` 的旧根镜像。

```sh
python3 tools/k90auto/push-tree.py docs/progress/evidence/k90auto/kernel-NAME-LABEL 本机目录 /private/var/annibale/baseband/Mav25 [--owner UID:GID]
python3 tools/k90auto/push-tree.py - 本机目录 /private/var/annibale/baseband/Mav25 --per-file [--force]
python3 tools/k90auto/push-tree.py - 本机目录 /private/var/annibale/baseband/Mav25 --verify-only
```

- 通道：与 `rsh.py` 相同。`run-auto.py` 运行该轮时经 `run/` 下的命令与推送请求文件中转；留机轮次（`reboot.json` 的 `left` 为 `running-held`）或第一个参数为 `-` 时直接调用 `fastboot`，此时不得有其他进程访问设备。
- 归档传输（默认）：主机把目录下的文件和子目录（含空文件、空目录）写成一个 ustar 归档，按至多 15 MiB 分片经 `oem push` 进内核的 16 MiB 收件区。第一片用 `pull /private/var/tmp/annibale-tree.tar` 整体覆盖写入，其余分片用带偏移的 `pull` 续写，最后执行 `untar 归档 目标目录`。往返次数为每片两次（推送与 `pull`）再加一次 `untar`。
- 解包规则：`untar` 先对目标目录执行 `mkdir -p`，只接受普通文件和目录条目，每个目录须排在其内容之前。绝对路径、含 `..`、`.` 或空分量的名字，链接、设备、pax／GNU 扩展头，头部校验和错误，以及提前结束的归档，都会让解包停在该条目并输出一行错误。
- 覆盖与清理：已有同名文件先写到同目录的临时名再 `rename` 替换，已有目录保留；目标位置是普通文件或符号链接而条目是目录时报错。无论成败，`untar` 都删除归档和写到一半的临时文件。
- 属主、权限与时间：属主由 `--owner UID:GID` 指定，默认 `0:0`，与 annsh 自己建的文件相同。目录权限为 755，主机上带执行位的文件为 755，其余文件为 644；从 Android 导出的树多为 600，原样保留会让 root 属主的文件对其他守护进程不可读。mtime 取主机文件的 mtime。
- 核对：`untar` 最后一行给出文件数、目录数、数据字节数、归档字节数和归档的 CRC-32，主机与发出的归档逐项比对，全部一致才以 0 退出，所以传输内容也得到了校验。旧根镜像的 annsh 没有 `untar` 时，工具删除已传的归档并提示改用 `--per-file`。
- 逐文件传输（`--per-file`）：远端先 `mkdir -p` 目标目录和各级子目录，每个文件分片经 `pull /private/var/tmp/annibale-tpiece 偏移` 写进临时文件，到齐后 `mv` 到目标路径，再按目录 `ls` 核对大小。远端已有且大小一致的文件跳过，`--force` 全部重传。空文件无法发送（loader 拒收长度为 0 的推送）。
- `--verify-only`：按目录列出远端文件，逐个核对大小，不发送任何内容。annsh 没有哈希命令，这一项和逐文件传输只核对大小，输出最后一行会注明。
- 限制：目标目录须在 `/private/var` 下，与临时文件同在数据卷，`rename` 才能成功；归档传输期间数据卷要同时放下归档和解出的文件。`pull` 一行不超过 119 字节，`mkdir`、`mv`、`untar` 较长时经收件区发送，这时没有待取的分片。路径不得含空白（annsh 按空白分词），名字须能放进 ustar 的前缀 155 字节加名字 100 字节，`.DS_Store` 不推送。参数错误或轮次已结束时以 2 退出，名字放不进归档时以 1 退出，这几种情况都不发设备命令。
- 速度：`kernel-12377-s2h-s2h` 与 `kernel-12377-s2n-s2n` 两轮的 `commands.jsonl` 中，一个 15 MiB 分片的 `stage` 用时 0.43～0.52 s（约 30 MB/s），annsh 写入这一片用时 32～70 ms；每条 annsh 命令或每次推送的往返中位约 1 s，其中约 0.5 s 是 `run-auto.py` 主循环的固定休眠。逐文件传输每个文件 5 次往返，s2n 推送 323 个传感器小文件平均每个 4.6～5.1 s，s2h 推送基带镜像合计 1.9 MB/s。`run-auto.py` 现在在休眠期间发现请求即提前处理；归档传输的实测速度待上机补充。

`devpush.py` 的 `push_archive` 与 `push_tree` 实现两种传输，`push-weights.py` 也调用 `push_tree`；设备侧解包在 [`annsh_untar.inc`](../../hackios-xnu-userland/userland/src/apps/annsh_untar.inc)。离线检查为 `python3 tools/k90auto/tests/test-push-tree.py`：用模拟的 annsh 与 fastboot 覆盖两种传输的分片、跳过与重传、各类失败的退出码、三种通道，以及 `push-weights.py` 经 `devpush.py` 的推送与核对；模拟手机的 `untar` 运行本机编译的 `annsh_untar.inc`。`hackios-xnu-userland/tools/tests/test-annsh-untar.py` 在 ASan／UBSan 下检查解包规则。

### 3.2 启动命令行容量

长度按实际写入的字节计算，包含展开后的 Wi-Fi 地址和运行时加入的 `boot_epoch`。两种格式均预留 174 字节给 loader，末尾再留一个空字符。

| 载荷参数长度 | XNUP 内核条目 | 使用条件 |
|---|---|---|
| 0 至 849 字节 | `kernel` | 沿用第 2 版启动参数布局，可用原驻留 loader |
| 850 至 3921 字节 | `kernel4k` | 新内核和支持 4096 字节参数区的 loader，用户态也需更新以读取完整的 `kern.bootargs` |

`mkpayload.py` 按内核能力和命令行长度选择格式。第 3 版在 `memSizeActual` 后追加参数区，保留原有字段的偏移。旧 loader 跳过 `kernel4k` 条目，无法启动长命令行载荷。

`run-auto.py` 刷新时间后重新选择格式。长命令行要求 `getvar boot-line-length` 返回 `4096`，能力不足时在上传前停止。使用主机时钟时，模板还要为 `boot_epoch` 和分隔空格留出 22 字节。

## 4. 判读

- `summary.py` 每轮一行：内核提交、关键启动参数、运行秒数、panic 次数、动画窗口帧率、显示驱动每帧耗时、GL 帧耗时 p50／p90、帧间隔分布（低于 18 ms、18～35 ms、更长）、大核最高温度、最低档时间占比、截图数与异常截图数、崩溃记录数（内核报的进程退出行）。`--verify` 检查合并结果包含每份快照里的帧窗口，缺失时以 1 退出。
- 帧间隔只统计帧数不少于 20 且帧率不低于 10 帧/秒的窗口。`summary.py` 只将 `s[0-9]*.log` 视作日志快照，按重叠部分对接，同一窗口只算一次。loader 的日志区是 263,349 字节的头加 1,048,576 字节的环，环满之后开头的内容被覆盖；容量与快照频率见[运行协议](../../docs/plan/k90auto-run-protocol.md)的日志环一节。
- `gestures.py` 按手势统计主动画的帧间隔（控制中心下拉取首帧起 1.8 s，翻页取 600 ms），输出 p50／p95／最长间隔、超过 18 ms 的比例、帧率和触摸到首帧的时间。需要 `touch_lat=1`，加 `glslow=3000` 时还给出窗口服务器每帧绘制时间。
- `frame-split.py` 把每个动画帧拆成 backboardd 交帧（P）、GPU（G）、等节拍（bw）、拷进面板（C）四段，给出长帧归因和每段动画的帧率；需要 `touch_lat=1`。新日志另有 `panel_obs`，表示拷屏完成到观测 `CTL_FLUSH` 清零的上界。带 `tl: l` 时用 `INTF_FRAME_COUNT` 的差值计算显示间隔和长帧分组，`at` 只表示观测时刻；没有 `tl: l` 的旧日志沿用 `shown` 为拷屏开始的 copy 口径，P/G/bw/C 等原有数值不变，不将该口径视为实测面板时刻。
- `camera-preview-timing.py LOG [LOG ...]` 对齐快门请求、后摄预览交付和连续显示交换。使用含分段记录的媒体库，打开相机前放置空文件 `/private/var/tmp/annibale-preview-trace`，停流后收集 `preview_us`、`worker_us` 和同一次开机的 `touch_lat=1` 日志，再移除标记。工具默认统计每次请求后的 1.2 秒，以微秒报告传感器、缓冲区、渲染和回调间隔。对最长预览间隔的相邻帧，按传感器时间和序号关联测光、对焦等阶段的实际经过时间及线程 CPU 时间。各阶段的微秒起止来自收帧时钟和逐段取整的耗时，可与同次开机的调度事件对齐。旧日志可单独分析已有字段。另有同次开机、同一采集线程的事件文件时，传入 `--acquisition FILE`。文件用 `event 微秒 事件 返回状态` 记录 `ioctl_start`、`ioctl_end`、`read_start`、`read_end`；状态 0 表示成功。工具按完整调用及时间范围匹配最长间隔的相邻帧，缺少匹配时输出 `null`。
- 同一事件文件可含诊断内核的 `csid Mach微秒 帧序号 当前SOF 当前EOF 前一EOF` 行，三个硬件时间均为 RDI0 的 19.2 MHz 原始计数。工具核对采集调用、帧序号和软件观察时间，输出两次 SOF 和 EOF 的间隔、后一帧的硬件 EOF 周期，以及前后两条读数是否共享同一 EOF。两个时钟只分别计算差值。[K90 实测](../../docs/analysis/2026-12-01-rca-g28-camera-gpu-tail.md#23-两次实拍的硬件帧间隔与预览交付)
- `/annibale/bin/video_combined_test --odd-planes` 在 K90 上分别读写奇数尺寸 NV12 和 P010 的两个平面，无需着色器文件。原生 Mac 对照加 `--native`。
- `python3 tools/k90auto/check-format-scanout.py SCREENS` 检查格式切换用例的七张独立原图和行距，并逐字节比较同格式重复与切回 BGRA 的画面。[七步顺序与适用几何](../../docs/analysis/2026-12-01-rca-s7-dpu-scale-vsync.md#9-同一份像素的格式切换)
- `hitch.py` 按同一触点的坐标变化筛选两端都在按住期间的显示间隔，折返和 90 ms 以上的间隔照常统计。有 `tl: fi` 时，用同一交换编号的 `tl: l` 确认锁存，再由 `taken` 和面板周期算节拍。缺少可配对的 `tl: fi` 时，采用 `tl: l` 的观测时间和 `INTF_FRAME_COUNT` 差值。用 `--hz` 指定实测对应的面板刷新率，默认 120 Hz。输出单拍占比、p50／p95／p99／最长间隔、25／50／90 ms 以上的次数，以及触摸到首个新 swap 被锁存的观测延迟。`--labels 6:page-fast,6:page-slow` 按按下顺序命名，`--all` 另计手指不动的间隔。需启用 `touch_lat=1`。
- 对至少 100 ms 的锁存间隔，`hitch.py` 将前帧复制完成至下一帧 SwapBegin 的时间限制在该锁存窗口内，报告匹配数和中位数。
- 与 `touch_lat=1` 同时指定 `fb_src_tl=1` 可记录 `showLayers()` 前后的时刻。`hitch.py` 用 swap ID 关联这条锁外日志和既有完成记录，分别报告一拍和三拍以上间隔的匹配数，并按表面位掩码给出源帧前、`showLayers()` 和提交三段中位数。缺少探针记录时仍统计锁存间隔。用同一内核和镜像比较 `fb_src_tl=0/1`，先核对探针有没有改变锁存分布。
- 单独的第 0 层为 CPU 绘制的 RGB 表面时，源帧行末还记录 `dirtyBand()`、行绘制和候选面板行数。`hitch.py` 按手势标签和间隔组分别报告匹配数与耗时中位数。`unchanged` 表示检测后跳过绘制；缺少分段的帧仍计入锁存分布。`dirtyBand()` 含跳过哈希的分支及 helper 等待。行绘制含 helper 派工及等待。候选面板行数可含绘制循环跳过的行。 `mode dpu` 表示此帧由 DPU 缩放。它的行数按源图计，检测与复制时间分别来自 `dirty` 和 `draw`。
- 抬手后的转场另用已标定的动画窗口，直接核对连续 `tl: l`、`tl: s` 和 `tl: v`。`gestures.py` 和 `frame-split.py` 默认的动画统计筛掉 90 ms 及以上的间隔，不能用它们的帧率判定该窗口的长帧。没有连续的显示记录或缺少输入覆盖的窗口需标为样本不足。
- `ui-fps.py` 在已运行 `touch_lat=1` 的设备上免重启复测桌面翻页（`desktop`）、App 资源库分组滚动（`applib`）、通知栏下拉收起（`nc`）与控制中心下拉收起（`cc`）。每个场景开始前取当前日志最大 `tl: p` 时间戳作基线，切分日志时仅丢弃旧触摸行并保留完整 `tl: l/s/b/v/Q` 上下文。
- `ui-fps.py` 的跟手阶段直接调用 `hitch.py`，保留 90 ms 以上间隔与 `P/G/C` 归因。松手后动画与全过程在抬手后遇到首个不小于 90 ms 的静止间隙时截断。用 `--out DIR` 保存分场景日志与核验截图，`--analyze DIR` 离线复算，`--json` 输出结构化结果，`--no-shots` 跳过截图。默认使用临时目录并在结束后自动清理。离线测试为 `python3 tools/k90auto/tests/test-ui-fps.py`，基线读数见[四场景 120 Hz 实测基线](../../docs/analysis/2026-12-09-ui-gestures-120hz-baseline.md)。
- 比较起步等待时，用 `--json` 查看 `touch_windows`。每段从按下到抬手，只有同一 `backboardd` 进程的合成开始、合成结束与显示锁存都在段内且顺序正确才计一次新交换。`first_us` 和 `second_us` 记录前两次新交换距按下的微秒数。分组的 `touch_window.fps` 用新交换总数除以按住的总秒数，包含等首帧的时间。缺少锁存、序号不连续、合成记录缺失或冲突时，该段计数与所在分组的速率为 `null`。交换计数无法判定画面内容是否变化。
- `touch_clock` 标明时间来源。`frame_info` 取面板刷新时间的估算值，同时在 `ctl_flush_windows` 中列出按驱动观测到 `CTL_FLUSH` 清零的时间计算的结果。两者跨过抬手时刻时，末帧计数会不同。只有 `ctl_flush` 时，主表已经采用观测时间，`ctl_flush_windows` 为 `null`。
- 现有异常截图计数针对 GMEM 分 bin 边界下方的状态栏蓝色块（2026-10-25 的 framebuffer fetch 缓存问题）。每个图形批次还需实际打开截图，检查桌面组件、多任务卡片及转场画面；采样、原图审阅和缺样判定见[真机调试手册 §7.1](../../docs/plan/device-test-playbook.md#71-图像审阅与短暂异常)。
- 温度和 CPU 档位来自 `cpufreq=1` 或 `2` 时内核每 30 s 写的日志。`N by temperature, M without a reading` 区分限频由读数触发还是没有读数触发；判断限频是否守住看紧跟的 `hot ticks` 一行。
- backboardd 的 GPU 时间按 pass 拆分：`JOB_ENV` 加 `com.apple.backboardd.plist:ANNIBALE_PASS_TIMES=1` 和 `com.apple.backboardd.plist:FD_GPU_TRACEPOINT=-all,+render_pass,+draw_ib,+compute,+blit,+nondraw,+tile_loads,+tile_stores`，日志每 5 秒打印一组 `pass times`。AIR 库要带 `tools/mesa/rebase-26/0008`，读法见[GPU 提频后的 120 Hz](../../docs/analysis/2026-11-02-120hz-after-gpu-clock.md) §6；带 `0018` 时还会为不低于 2 ms 的 draw 打印 `draw gpu slow`，每个进程每 5 秒最多 4 行。
- `triage-log.py [--top N | --all] [--baseline PATH] [--json] [--ips PATH ...] TARGET...` 按频次聚类单轮日志、合并轮次目录和 `.ips` 崩溃报告中的 `usertrap`（自动减去共享缓存 slide）、`userabort`、payload 终止、`SIGKILL`／jetsam、核心守护进程多 PID 重启、GPU 卡死／SMMU 故障与 `pmic-pon` 复位记录。
- `bench-compare.py [--rounds N] [--warmup W] [--limit PCT] [--higher-is-better] [--summary FILE] [--json]` 按 `BASE HEAD HEAD BASE ...` 交替顺序运行或离线比对配对指标（含 `ui-fps.py --json`），用十进制算术要求中位数和最佳值同时越界才判回归，避免热波动和单次噪声误报。
- `frame-gaps.py [--hz 120] [--min-ms 50] [--pause-ms MS] [--top 10] [--markdown] [--json] TARGET` 统计无触摸或带触摸日志的帧呈现间隔（中位数、P95、P99、最大、`>=50 ms`、`>=100 ms`）、刷新倍数直方图及 `ready->present` 延迟，兼容 `k90auto` 轮次目录与三列纳秒延迟采样文件。
- 震动、亮度、声音等需要人感知的项目不在判定范围内。

离线检查：`python3 tools/k90auto/tests/test-tools.py` 用临时替身代替 fastboot，覆盖帧间隔分组、快照合并、队列失败后停止、收尾状态、开机菜单的锁定与 `restarted` 记录、启动卷上传顺序及大小和状态不符的拒绝路径。`recover-loader.py`、`cycle.py`、`triage-log.py`、`bench-compare.py` 与 `frame-gaps.py` 的离线回归分别位于 `tests/test-*.py`（`tools/run-host-tests.py` 自动发现）。

## 5. 软件进入 LK FASTBOOT

`reboot-lk.py` 从驻留 loader 进入 LK，不需要人按键。它运行已校验的最小准备载荷：内核以 `annibale_reboot_lk=1 cpus=1` 启动（`hackios-xnu-kernel/xnu/files/bsd/dev/annibale_reboot_probe.inc`），在 PMK8550 SID 0 的 SDAM `0x7148` 写入 bootloader 重启原因 2（保留 bit 0）并读回，再返回 loader；主机确认 prepared 日志后调用 loader 的普通 reboot，读到指定设备的 LK product 和槽位后停止。准备载荷是本地构建产物，放在 Git 忽略的 `hackios-xnu-kernel/out/ios26-resume/reboot-lk-prepare/`。

调用前设备需处于 idle 或无 held 的 returned 状态，启动卷常驻区为空，没有其它主机任务访问该设备；不满足时工具拒绝并保留现有内容，按[真机手册 §6](../../docs/plan/device-test-playbook.md#6-故障定位与恢复)保存日志并复位后再试。

```sh
python3 tools/k90auto/reboot-lk.py docs/progress/evidence/k90auto/reboot-lk-RUN \
  --payload hackios-xnu-kernel/out/ios26-resume/reboot-lk-prepare/annibale-reboot-lk-prepare.bin \
  --sha256 6b81e800ae789cf30adbaaa9c98768012e264c66a4e56110c6449cecf93fb7d7 \
  --serial "${ANDROID_SERIAL}"
```

- `--serial` 缺省时读 `ANDROID_SERIAL`。输出目录必须尚未存在。载荷变更后重新核对完整哈希。
- `--payload` 必须是这份准备载荷；误传轮次载荷时内核会再起一次并停在 `hung-held`，工具报 `Probe return timed out; reboot not sent`。
- 每条命令的 stdout、stderr、退出码、时限和耗时写入 `commands.jsonl`，准备日志与最终状态写入 `prepared.log`、`result.json`。哈希、状态或 prepared 校验失败时不发送 reboot；复位应答丢失后仍有界检查枚举，成功条件是实际读到 LK。
- `--return-loader` 往返回到 loader，用于恢复 HackiOS 所在槽位重试次数（当前脚本默认 HackiOS 在 `a`、Android 在 `b`）：在 LK 要求对侧 Android 槽位 `slot-successful:<android_slot>=yes`、`slot-unbootable:<android_slot>=no`，执行 `set_active <hackios_slot>`，读回 `slot-retry-count:<hackios_slot>=7`、`slot-unbootable:<hackios_slot>=no` 才发回程 reboot；回程要求重新读到同一 build-id 的 xnuloader、`result=idle`、空的启动卷常驻区、协议 1 和下载窗口 `0x08000000`（旧 loader 构建为 `0x03700000`）。任一条件不满足就停下并保留现场。只改活动槽位与启动元数据，不刷写镜像，实测往返约 26 秒。

离线检查为 `python3 tools/k90auto/test-reboot-lk.py`，用 fastboot 替身跑 19 项测试，不操作设备。

## 6. 界面进程状态检查

`ui-health.py` 检查同一次启动的多份日志，默认跟踪 SpringBoard 和 backboardd，日志含 NUL 也继续解析。进程中止、异常、断言、内核 panic 或同一进程名出现多个 PID 判为失败；进程记录缺失或断言没有进程前缀要求人工审阅。多次启动的日志必须分开检查，否则正常重启也会触发 PID 变化判定。

```sh
python3 tools/k90auto/ui-health.py docs/progress/evidence/k90auto/RUN/device-*.log \
  --output docs/progress/evidence/k90auto/RUN/ui-health.json
```

`--process Preferences` 等参数增加预期进程。退出码 0 表示进程状态已观察到且未检出上述故障，2 表示失败，3 表示需要审阅；显示内容、手势与帧率另行验收。离线检查为 `python3 tools/k90auto/test-ui-health.py`。

## 7. payload 打包

`package.py` 组装 iOS 26 根盘：用 xcrun clang 编译 shim、Metal 驱动（`hackios-xnu-kernel/tools/userland-driver/`）和 SpringBoard 适配库等 arm64e 库，把 `build-air.py` 签好名的 AIR 库与这些库装进根盘副本，写入 `etc/inject.conf`、backboardd 的 `ANNIBALE_SB_METAL=1` 与 `etc/rc.jobs`，补上 `jobs/` 里的 launchd 任务，用 `mkapfs.py` 打包，最后逐文件回读校验并把哈希写进 `manifest.json`。从工作区根目录运行 `python3 tools/k90auto/package.py`。

基线根盘是 `userland/build.sh` 的暂存目录 `hackios-xnu-userland/userland/root/`（`package.py` 的 `BASE`）。打包前在 `hackios-xnu-userland/userland/` 执行 `IOS=../ios26 bash build.sh`（只要根盘时加 `COMPILE_ONLY=1`，不写镜像），需要 macOS 与 Xcode。`package.py` 把基线打成 `base.apfs`，打包后核对两份镜像之间变化的路径都在它要改的范围内。

产物在 Git 忽略的 `hackios-xnu-kernel/out/ios26-resume/bbmetal-device/`（`root.apfs`、各个库、`manifest.json`、构建日志）。基线没有按 iOS 26 暂存、AIR 库的构建记录或 adhoc 签名不符、变更超出范围，任一项成立就退出；AIR 库漏签名会让 dyld 拒绝加载，整轮退回 CPU 合成。

打包开关（环境变量，`cycle.py` 原样传给 `package.py`）：

| 变量 | 默认 | 作用 |
|---|---|---|
| `JOBS_SOURCE` | `tools/k90auto/jobs/rc.jobs.interactive`，文件不存在时用 `tools/k90auto/rc.jobs.desktop` | 换掉根盘里的 `etc/rc.jobs`；选择逻辑见 [`package.py`](package.py) 的 `DEFAULT_JOBS` |
| `JOBS_DROP` | 空 | 不打包列出的 `jobs/*.plist` |
| `OPENH264_ARCHIVE` | 空 | 默认使用 Iris 硬件编码。指定本地 OpenH264 2.7.0 源码包时改用软件编码，仅用于本地对照。发布前清除此变量并重新打包。 |
| `REST` | `1` | 登记其余 iOS 26 任务（`userland/mkjobs.py --rest`），有人查其 Mach 服务时才启动；`REST_ALLOW` 额外放行 DENY 表里的项 |
| `ICON_METAL` | `1` | iconservicesagent 用 Metal 设备；`0` 时软件渲染，设置页图标是灰块 |
| `POSTER_METAL` | `1` | MercuryPosterExtension 插入 Metal 设备登记库；`0` 时壁纸为黑色，见[锁屏壁纸](../../docs/analysis/2026-10-31-mercury-wallpaper.md) |
| `DIRTY_REGIONS` | `1` | backboardd 默认只重绘变化区域；`0` 设置 `CA_DISABLE_DIRTY_REGIONS=1`，整帧重绘供对照，定义见 [`package.py`](package.py) |
| `MSAA` | 关 | `1` 时 backboardd 与 SpringBoard 的渲染 pass 用 4 倍采样 |
| `WIFI_FW` | 自动 | `out/fw-wifi/` 里有驱动读的四个文件（`amss20.bin`、`regdb.bin`、`bd_p11.elf`、`phy_ucode20.elf`，约 6.9 MB）时放进根盘；`1` 放入全部文件（约 27 MB）；`0` 不放 |
| `AV_TEST` | `0` | 设为 `1` 时把本地 `hackios-xnu-userland/out/av-test-4s.mp4` 放到测试盘。日常和发布包默认不含该文件。若旧的 `userland/root` 已带样片，先用 `COMPILE_ONLY=1 SHARE=1 AV_TEST=0 bash hackios-xnu-userland/userland/build.sh` 重建。 |
| `AX` | `SpringBoard Preferences MobileSafari Weather MobileSMS MobileNotes MobileMail MobileCal Files` | 插入 `libannibale-ax.dylib` 的进程，默认列表见 [`package.py`](package.py) 的 `AX_PROCESSES`；空字符串时不插入。供 `ui.py` 按文字查找和点按；发版打包时通过 `AX=""` 剥离。整个注入配置写进 `kern.exec_inject`；`package.py` 要求去掉末尾换行和空格后的 UTF-8 长度至多 4094 字节 |
| `STATUSBAR` | 同 `AX` 默认列表 | 插入独立状态栏布局库 `/annibale/lib/libannibale-statusbar.dylib`（`statusbar26.m`）的进程，默认列表见 [`package.py`](package.py) 的 `STATUSBAR_PROCESSES`；把状态栏的时间和电池各向屏幕边缘移 12 点（[状态栏布局分析](../../docs/analysis/2026-11-02-status-bar-layout.md) §6），空字符串时不插入 |
| `AUDIO` | `1` | 放行音频任务（audiomxd 等）并把 `AnnibaleAudio.driver` 按 arm64e 重新编译，音量键、音量条和控制中心的音量滑块可用（还没有声音）；`0` 不放行 |
| `TOUCHID_TRACE` | 关 | 打包 Touch ID 组件时设为 `1`，将指纹操作的顺序、状态和返回值追加到设备的 `/private/var/annibale/fingerprint/bkdm1.log`，权限 `0600`。下一条记录会使文件超过 256 KiB 时，旧文件移至 `bkdm1.log.1`，再写入新文件。判读见 [P15 第二阶段录入诊断](../../docs/analysis/2026-12-25-touchid-feasibility.md#101-第二阶段录入诊断)。 |
| `MESCAL` | `1` | 向 `Weather`、`WeatherWidget`、`com.apple.weatherkit.authservice` 插入 `libannibale-mescal.dylib`，并在 `etc/rc.jobs` 后台启动启动卷内的 `/private/preboot/bin/sapd -home /private/var/annibale-sapd/sapd-home`（Apple 资产首次联网自动拉取缓存至数据卷；`sapd` 未就绪时自动回退原函数）；`0` 时关闭 |
| `MAD` | `1` | 向 `mobileactivationd` 插入 `libannibale-mad.dylib`，使 `MobileActivation.framework` 调用方收到 `ActivationState = Activated`；`0` 时关闭 |
| `HWINFO` | `1` | 向 `mobile_diagnostics_relay` 与 `lockdownd` 插入 `libannibale-hwinfo.dylib`。组件串号默认从可读的设备标识派生，所有输入均缺失时使用固定种子。电池和存储诊断含固定测试数据，不能用于判断实际健康状况或容量。`0` 时关闭 |
| `PAYLOAD_PROGRAMS` | 空 | `路径[:路径]`，把重新构建的程序装进根盘 |
| `GPU_SPEED` | `3` | 记进 manifest，与载荷的 `adreno8_speed` 不一致时 `make-payload.py` 拒绝 |

开机自动运行的程序（`jobs/rc.jobs.interactive`，`cycle.py` 在产物存在时打包，构建脚本见 `TrollStore/build_k90.sh`）：

- `trollstorehelper watch`（`TrollStore/RootHelper/main.m`）：开机确保 `TrollStore.app` 已注册到 LaunchServices，并监听 `/private/var/tmp/ipa/`，出现完整的 `.ipa` 就解压签名安装。`trollstorehelper install|remove|list|open|url` 也可以经 `rsh.py` 直接调用。

运行中的操作工具：

- `python3 tools/k90auto/passcode-log.py ARCHIVE.logarchive --start 'YYYY-MM-DD HH:MM:SS' --end 'YYYY-MM-DD HH:MM:SS'`：离线读取 `build-logarchive.py` 生成的日志归档。按设备时间筛选设置与认证服务的请求编号和错误码，用 `activity` 关联后台钥匙串请求、访问控制检查和最终写入结果，识别 23G90 共享缓存中的已知调用点。输出省略消息正文。若设置卡住，先用 `rsh.py 轮次目录 ps` 确认 Preferences 的 PID，再执行 `rsh.py 轮次目录 dump PID`，从本轮内核日志读取 `tl: td` 调用栈。

- `install-ipa.py 轮次目录 App.ipa [--open]`：经 USB 把 IPA 分块（每块不超过 15 MB）推进内核的 16 MB 收件区，annsh 的 `pull 路径 偏移` 写到 `/private/var/tmp/ipa/`，等 `trollstorehelper list` 出现该应用。重签名保留各二进制声明的 App Group。需要带 `serve_pushes` 的 `run-auto.py` 和支持偏移的 annsh。
- `ui.py 轮次目录 dump|tap 文字|wait 文字|shot 名称|accessibility`：用 `libannibale-ax.dylib` 读取界面元素，按文字点按。目标没有辅助功能探针时，先用 `shot` 截图，再用 `tap-at X Y` 按画面宽、高比例点按。`tap-at` 和 `anntouch` 的坐标按机身竖屏触控板归一化，与 raw 扫描帧一致；横屏应用如果按界面方向旋转过截图，先把逻辑横屏坐标换回竖屏坐标再点按。

其余诊断开关（`PAYLOAD_SRC_ROOT`、`PAYLOAD_AIR_STRINGS`、`PROBE`、`XPCWATCH`、`OSLOG`、`OSLOG_LINES`、`OSLOG_MATCH`、`TOUCH_LAT`、`ANNIBALE_DIAG`、`ROUND_NOTES`）的含义写在 `package.py` 里各变量定义处的注释中。`OSLOG="进程名 ..."` 把这些进程的 os_log（default 级及以上）经 `kern.annibale.say` 转进内核日志（`say PID 进程名: oslog 级别: 内容`），用于标准错误没有去处的应用、扩展和守护进程。`OSLOG_MATCH="词|词"` 只转含其中一个词的消息。检查天气或会话服务时用 `OSLOG_MASK_PRIVATE=1` 保留系统日志原有的隐私遮蔽。原始日志仍只保存在本地。

`JOB_ENV="任务.plist:变量=值 ..."` 给指定任务的 plist 和 launchd 缓存各加一个环境变量，一项一个变量。常用的几个：

- `OS_ACTIVITY_DT_MODE=YES`：os_log 随 stderr 进控制台日志；backboardd、iconservicesagent、chronod 已带。SpringBoard 的 os_log 量大，两次拉取之间日志环会转过多圈，开机解锁那一行被覆盖，不要给它打开。
- `ANNIBALE_SYNC_DRAWS=1`：驱动每个绘制后提交并等待完成，没完成的打印 `sync: commit N work M did not finish`，并以 `AIRFAIL begin hung-vertex`／`hung-fragment` 打出该管线的着色器，用 `hackios-xnu-userland/tools/mesa/air/airfail-extract.py` 取回。每个绘制都要等 GPU，只给怀疑的进程打开。
- `FD_MESA_DEBUG=...`：freedreno 的调试开关，例如 `sysmem` 让所有批次不走 GMEM。
- `IR3_SHADER_DEBUG=vs`／`fs`：把这一类着色器的 NIR 和 A830 机器码打进 stderr，量大，只给一个进程打开。

`EXT_ENV="进程名:变量=值 ..."` 给没有 launchd 任务的进程加环境变量，目前只对 MercuryPosterExtension 生效：变量写进根盘的 `/annibale/etc/env/进程名`，插入的库设置后让进程重新执行一次（`OS_ACTIVITY_DT_MODE` 在 libSystem 初始化时就已读取）。该进程的 stdout／stderr 是 `/dev/null`，输出经 `kern.annibale.say` 进内核日志（`say PID MercuryPosterExtension: ...`）。

### 配件与视频编码检查

默认配置保留无线 CarPlay 配件任务和原有 HEVC 编码器。H.264 使用 [Iris 硬件编码](../../docs/analysis/2026-12-01-rca-m10-video-encode.md#12-iris-硬件编码2026-12-14)。内核与视频插件需配套构建，检查 `video_encode_test` 返回 `encoder=org.hackios.avc.iris` 和 `hardware=yes`。

如需软件编码对照，仅在打包或执行 `cycle.py` 时将 `OPENH264_ARCHIVE` 设为 [OpenH264 v2.7.0 源码包](https://github.com/cisco/openh264/archive/refs/tags/v2.7.0.tar.gz)路径。[构建脚本](package_video.py)核对 SHA-256，调用 `make` 为 iOS 26 的 arm64e 编译静态库。需要支持 `tarfile` 的 `data` 过滤器的 Python、Xcode 和 iPhoneOS SDK。实验包不进入发布流程。

按 §3 启动对应载荷后，在工作区根目录执行以下命令。`BATCH_DIR` 指向本轮独占的临时目录，设备输出路径须尚未使用。

```bash
python3 tools/k90auto/rsh.py - /annibale/bin/video_encode_test avc1 1280 720 300 /private/var/tmp/p26.h264
python3 tools/k90auto/fetch.py - /private/var/tmp/p26.h264 "$BATCH_DIR/p26.h264"
python3 tools/k90auto/check-encoded-video.py avc1 1280 720 300 "$BATCH_DIR/p26.h264"
```

只传 `avc1` 或 `hvc1` 时保留原有 12 帧内存测试。指定宽、高、帧数和路径后，按 30 fps 提交合成画面，最多 300 帧。`check-encoded-video.py` 调用 `ffprobe` 和 `ffmpeg` 核对尺寸、帧数、关键帧与方格位置。测 HEVC 时两条命令均用 `hvc1`，另选输出路径。

配件探针单独编译，仅读取可用性和服务数。带 `transport` 时额外请求原版配件服务按需启动。`AVRouteDetector` 可能启动 `airplayd`。不改变 Siri、配对和接收设置。

```bash
mkdir "$BATCH_DIR/probe"
xcrun -sdk iphoneos clang -O2 -arch arm64e -fobjc-arc -framework Foundation -framework AVFoundation \
  -framework ExternalAccessory hackios-xnu-userland/userland/src/tests/carplay_probe.m -o "$BATCH_DIR/probe/carplay_probe"
codesign -s - -f "$BATCH_DIR/probe/carplay_probe"
python3 tools/k90auto/push-tree.py - "$BATCH_DIR/probe" /private/var/tmp/p26-probe
python3 tools/k90auto/rsh.py - /private/var/tmp/p26-probe/carplay_probe transport
```

### 屏幕镜像检查

日常打包默认启用 Iris 投屏。核对辅助盘 `etc/inject.conf` 中 `libannibale-vt.dylib` 的目标包含 `airplayd`。接收端与手机接入同一局域网。

Mac 原版接收器在「系统设置 → 通用 → 隔空投送与连续互通」中开启。若选择「当前用户」，只有登录同一 Apple 账户的设备可以看到它，详见[苹果的接收范围说明](https://support.apple.com/zh-cn/guide/mac-help/mchl6a407f99/mac)。原版接收器会占用全屏。

在 Mac 上及时接受来自测试机的请求。连接前可用 `log stream --level debug --style compact --predicate 'subsystem == "com.apple.airplay" OR (process == "ControlCenter" AND (eventMessage CONTAINS[c] "frames decoded" OR eventMessage CONTAINS[c] "recent frames: enqueued"))'` 观察接收端。日志可能含设备信息，只在本机保存。

`APReceiverScreenSessionUDP` 表示走 AVConference，默认走 TCP 的 `APReceiverScreenSession`。记录连续翻页的起止时间，用完整落在区间内的 `displayed` 计数和对应时长计算显示帧率。停止镜像后核对 `finished frame processing` 中的接收帧数和手机端 `iris: close done`。实测见 [P17](../../docs/analysis/2026-12-01-rca-p17-airdrop-awdl.md#165-iris-编码与画面转换)。

窗口测试可使用 [UxPlay](https://github.com/FDH2/UxPlay)，需要提供 `vtdec` 和 `glimagesink` 的 GStreamer。下例只接收视频，`AIRPLAY_DEVICE_ID` 是已核对的发送端标识。测试所用版本及短帧兼容问题见 [P17](../../docs/analysis/2026-12-01-rca-p17-airdrop-awdl.md#163-接收端结果)。

```bash
uxplay -n 'K90 Monitor' -nh -m -restrict -allow "${AIRPLAY_DEVICE_ID:?}" \
  -as 0 -vd vtdec -vs glimagesink -vsync no -s 1920x1080@30
```

1. 打开控制中心的「屏幕镜像」，关闭并重新打开，核对目标仍在列表中。点选目标后检查勾选和「停止镜像」。
2. 收起控制中心，在主屏静置后左右翻页。核对接收窗口依次显示两页桌面，再回到原页。手机端的勾选只能确认连接状态。
3. 点「停止镜像」，检查接收窗口停止更新。重新连接并复测翻页，结束后检查手机桌面、蓝牙和普通 Wi-Fi。

需要核对接收帧数时，临时给接收程序增加 `-vdmp "$BATCH_DIR/received"`。结束接收后在本地检查完整文件。录制期间只展示测试画面，录像留在本地。

```bash
ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=width,height,nb_read_frames "$BATCH_DIR/received.h264"
ffmpeg -v error -xerror -i "$BATCH_DIR/received.h264" -f null -
```

### 后台 URLSession 回环检查

等测试轮写出 `run/boot-unlocked`，然后执行以下命令。脚本支持仍有运行器的 `cycle.py --hold` 轮次和已留机的轮次。测试只请求设备自身的 `127.0.0.1`，结束后回桌面并卸载本次安装的测试应用。

```sh
python3 tools/k90auto/tests/test-background-urlsession.py "$ROUND_DIR"
python3 tools/k90auto/tests/test-background-urlsession.py "$ROUND_DIR" --relaunch
```

默认模式检查活进程能否收到前台、后台下载回调。`--relaunch` 在初始客户端退出后才放行 HTTP 响应，检查系统能否自动启动新进程并交付原会话、原任务的回调。

## 8. 渲染问题的无人值守检查

`cycle.py` 从工作树跑完一轮：打包、做载荷、上传启动卷并启动，等 SpringBoard 报出 `sb26: boot unlock done` 后执行一段固定的操作与截图，写出 `render-report.txt`，并让设备留在 iOS 运行态（`run/leave-running`）。加 `--teardown` 时改为提前结束这一轮并退回空闲 loader。日常使用见[体验说明 §11](../../docs/user-guide.md#11-日常使用与切换)。

```sh
ANDROID_SERIAL=<序列号> python3 tools/k90auto/cycle.py LABEL --baseline docs/progress/evidence/k90auto/kernel-NAME-上一轮
python3 tools/k90auto/render-health.py docs/progress/evidence/k90auto/kernel-NAME-LABEL [--baseline 另一轮]
python3 tools/k90auto/tour.py docs/progress/evidence/k90auto/kernel-NAME-LABEL "home@3*2" "settings=/annibale/bin/anntouch tap 0.385 0.70@4*2"
ANDROID_SERIAL=<序列号> python3 tools/k90auto/cycle.py LABEL --kernel 12377-cmd15 --hold --seconds 2400
python3 tools/k90auto/respin.py docs/progress/evidence/k90auto/kernel-NAME-LABEL --env iconservicesagent:-FD_MESA_DEBUG --restart iconservicesagent --wait 30 --tour "home@3*2"
```

- 默认值：内核记录由 [`cycle.py`](cycle.py) 的 `KERNEL` 定义，可用 `--kernel` 选择；其余为 `--seconds 900`、`jobs/rc.jobs.interactive`、`GPU_SPEED=14`、CPU 参数 `cpumask=0x3f bootcpu=5 small_cores_after=0`。启动测试轮后最多等 420 s 看到开机解锁，等不到就跳过操作并结束这一轮。
- 桌面启动参数见 [`boot_profile.py`](boot_profile.py) 与内核默认值 [`annibale_boot_defaults.h`](../../hackios-xnu-kernel/xnu/files/pexpert/gen/annibale_boot_defaults.h)；`cycle.py` 另启用 `gpu_log=1 touch_lat=1 fb_overlay=1` 并默认指向包含悬浮窗修复的 `12377-fb-overlay7` 内核；前两项参数供报告使用，最后一项在开发轮默认绘制性能悬浮窗。`--boot-args` 覆盖桌面配置或内核默认值中的单个键。`CYCLE_FIXED_ARGS` 整组替换桌面配置并关闭内核默认值，`CYCLE_CPU_ARGS` 和 `GPU_SPEED` 分别设置 CPU 参数与 GPU 档位。`CYCLE_PROGRAMS=路径[:路径]` 往辅助盘的 `/annibale/bin` 添加程序。
- 默认桌面载荷使用 `modem=0 bb=1 modem_no_wds=1`。可打开原版「设置 → 蜂窝网络」，实体基带保持关闭。对照旧版无入口的桌面时用 `--boot-args 'bb=0'`。从该日常载荷复用并显式启动实体基带时，`bb` 默认改为 `0`；测试原版 CommCenter 接管须显式指定 `bb=1`。
- `--reuse ROUND_DIR` 从指定轮次复制载荷，只改启动参数，并按需导入出厂 Wi-Fi 地址。原内核、辅助盘和启动卷用哈希核对，重新编译或更换固件时使用 `--kernel`。
- 打包从当前源码构建并签名 `input26-service` 和 `annsh`。清单的 `input26_sha256`、`annsh_sha256` 来自生成后的辅助盘。复用旧轮次前，先核对实际辅助盘内的程序版本。
- `--require-wifi` 在冷启动解锁后等待 `en0` 链路、IPv4 和 IPv4 默认路由，失败时跳过操作并返回非零。已有留机轮用 `wifi-ready.py ROUND_DIR` 执行相同检查；报告写到 `run/wifi-ready-*.json`，其中只有状态和耗时。
- `idle-sample.py ROUND_DIR --seconds 60` 在区间两端各获取一次电量计、CPU 中断计数和进程 CPU 时间，保存到 `run/idle-sample-*.json`。先确认屏幕状态并等启动活动结束；只按相同亮度、供电和开机时长比较。USB 接着时，电池电流只反映电池端电流。
- 支持 `c4_call_us` 的内核还会输出各核成功执行 C4 调用的累计耗时。`idle-sample.py` 记录区间增量 `c4_call_us_by_cpu`。计时在 XNU 发出调用前后取样，包含固件和虚拟机开销。
- 加 `--power` 在内核内存记录 USB 输入和电池电流，采样前须关闭磁盘跟踪。只有样本覆盖采样区间、相邻读数间隔不超过 7 秒、USB 读数有效且电池全程满电停充时，才给出平均功率。其余情况保留原始样本。电池电流为负时，把放电功率计入估算负载。
- 加 `--wifi-rings` 读取支持 `kern.annibale.wifi_rings` 的内核。`timeout` 是定时等待结束后的扫描，`signal` 是发送或停机等软件事件触发的扫描，`irq` 是由 CE/DP 中断处理函数触发的扫描，`other` 是首轮或不等待就继续的扫描。`work` 是 ath12k 给出的 DP 预算用量，不含所有 CE 与发送完成事件。
- 加 `--ufs` 记录 UFS 控制器的中断、请求和读写字节增量。加 `--process-io` 通过 `annsh ps io` 读取 XNU 记到各进程名下的读写字节和逻辑写入量，两次读数按进程 PID 和启动时刻匹配。进程计数不含归到内核的全部 I/O，也不覆盖只在区间内短暂运行的进程。
- 复用载荷做长时间待机对照前，先核对所需计数是否可读。使用 `--process-io` 时，先运行 `rsh.py ROUND_DIR 'ps io'` 检查输出有 `io` 记录；旧辅助盘上的 `annsh` 可能只输出普通进程表。采样只需控制器负载时，保留 `--ufs` 即可。
- 支持 `kern.annibale.ufs_native_bandwidth` 的内核可在采样首尾另读该 sysctl。`requested_us` 是驱动保持峰值带宽请求的累计微秒数，`rises` 是请求次数，`vote_errors` 是提交或撤回失败的次数。此读数来自软件状态，未测量实际总线带宽或 UFS 链路驻留时间。
- 对照 Wi-Fi 空闲轮询时，用同一内核和载荷分别设置 `wifi_idle_poll_ms=5` 和 `wifi_idle_poll_ms=10`。仅接受 `10` 作为试验值，其余取日常的 5 ms。两轮在相同开机时长锁屏，再用 `idle-sample.py --wifi-rings` 采样。解锁后复查 Wi-Fi 默认路由；两轮都保持实体基带关闭。
- 检查 PCIe 是否收到 Wi-Fi 数据环发出的 MSI 时，用 `cycle.py --boot-args 'wifi_msi_probe=1 modem=0' --require-wifi` 启动支持该选项的内核。联网后用 `rsh.py ROUND_DIR sysctl kern.annibale.wifi_msi_status` 读取第 0 组锁存位；`& 0xff00` 只看 DP 向量。该试验保留轮询，未给 GIC 注册处理函数。完成后用 `cycle.py --reuse ROUND_DIR --boot-args 'wifi_msi_probe=0 modem=0' --require-wifi` 恢复日常配置。
- 同轮用 `rsh.py ROUND_DIR sysctl kern.annibale.wifi_msi_route` 读取 DesignWare 第 0 组、PARF 两组全局事件及 GIC 状态。`global_*` 对应 INTID 172，`global_group` 是 `GICD_IGROUPR` 的单个位，`global_are=1` 时 `global_route` 取 `GICD_IROUTER`。`intx_pending` 的位 0～3 对应 INTID 181～184。读取不清除状态、不更改屏蔽位。各字段分次读取，快照不能确认中断来源或 CPU 投递。
- `--nas-read-only` 以 `modem=3 bb=0 modem_no_wds=1 modem_nas_subscription=1 modem_nas_trace=1` 查询主、辅订阅。支持相应查询的内核用 `NAS subscription ... system info` 报告 LTE／NR 服务和拒绝原因，用 `NAS subscription ... selection` 报告制式、选网方式、业务域与注册限制。`-1` 表示字段缺省或无效。切换设备前校验载荷参数，要求关闭原版基带接管、WDS、PIN 验证、预配和自动定位探针。
- 支持就绪前全局查询的内核，可在卡已识别但 USIM 尚未就绪时读取 `NAS standby` 与 `DSD current DDS`。逐订阅绑定和射频查询使用已确认的 USIM 就绪区间；区间变化即停止采样。两项全局读取均不修改订阅选择。
- 复用旧内核前先核对定位行为。旧内核可能在基带上线后自行启动定位。支持 `modem_loc_probe` 的内核仅在显式设为 `1` 时自动启动 15 秒定位探针，原有手动定位入口仍可用。
- 单卡射频复查使用 `--tour 'home@45*1' --teardown`，给活动订阅留出第二次采样时间。先核对两次注册及附着记录的 `ready` 相同且非零，再按 `sample` 对照 `NR cell`、`RF` 和 `signal`。`NR cell` 的三项测量以十分之一单位记录（RSRP 用 dBm，RSRQ 和 SNR 用 dB）。`signal` 的 RSRP 为 dBm，对应的 `present=0` 时忽略该值。
- 支持两槽对照的内核对 `active=1` 的订阅监听服务状态及拒绝通知，首组读数后约 20 秒再查注册、系统信息、小区、频段和信号。`NAS subscription ... cell` 中，`lte_serving_in_list=1` 表示 LTE 同频列表包含服务小区 PCI，`nr_pci_valid=1` 表示 NR 小区的 PCI 在协议范围内。使用[真机手册的诊断入口](../../docs/plan/device-test-playbook.md#4-启动测试轮)留足采样时间。
- 以 `msg=0x3` 确认活动订阅的服务状态和网络拒绝通知已启用，再对照 `serving indication`、`network reject` 和 `recheck serving_events=… reject_events=…`。计数只覆盖本次客户端收到并成功解析的通知。两项均为 0 时，只确认采样窗口内没有取得这些通知。
- 支持 NAS `0x005c` 的内核在第二次射频采样后输出 `NAS standby`。用 `default_data` 和 `active_mask` 对照逐订阅读数：订阅编号和掩码位从 0 开始，`active_mask_present=0` 表示应答未提供掩码；`single_active` 仅在 `mode=1`（单待机）时使用。
- 如果 MPSS 公告 DSD 服务，接着读 `DSD current DDS` 对照当前数据订阅。该行的 `subscription` 从 1 开始，`-1` 表示没有返回该字段。轮次不发送 DSD 切换命令。
- 支持 PDC 查询的内核另在日志中以 `PDC primary` 和 `PDC secondary` 报告运营商软件配置。`active` 和 `pending` 分别表示是否返回活动配置和待切换配置；两项订阅都返回活动配置时，`matches_primary` 记录其是否相同。查询只读取配置，不打印配置 ID，也不切换订阅。
- `PDC … info` 记录活动配置的版本。`cmcc=1` 表示配置说明中找到中国移动标识，`0` 表示说明存在但没有该标识，`-1` 表示说明缺省。
- 启动测试轮前由 `ensure_loader_idle()` 将运行态（`oem stop` 后 `reboot` 加 `oem recovery`）、收尾态或对侧 Android 槽位（`recover-loader.py`）收敛到已枚举的 `xnuloader` 且 `result` 为 `idle`、启动卷常驻区为空，`boot-menu` 为 `active` 时视为未就绪。`recover-loader.py` 读到菜单仍在倒计时时输出 `RESTARTED` 一行，`cycle.py` 原样打印。显式指定 `LOADER_IMAGE` 或设置 `CYCLE_CHECKPOINT=1`（配合 `ANDROID_SERIAL`）时经 `reboot-lk.py` 进 LK、重置 HackiOS 所在槽位重试计数（脚本默认 `set_active a` 并读回 `slot-retry-count:a: 7`），再启动对应镜像。
- `--hold` 在操作截图并写出 `render-report.txt` 后不结束这一轮，运行满 `--seconds` 或收到 `respin.py --stop` 才结束。期间用 `respin.py` 改驱动设置、重启进程，不必重新打包和上传辅助盘；需要 12377-cmd14 起的内核和带 `setenv`、`addenv`、`restart` 的 annsh。SpringBoard 被结束后停在 backboardd 的转圈界面，所以修改 SpringBoard 的设置仍须重新启动测试轮。
  - `--env` 把 `kern.annibale.env` 设为给出的词（`进程名:变量=值` 或 `进程名:-变量`），超过 119 字符时拆成一条 `setenv` 和若干条 `addenv`；不带词时清空。
  - `--restart` 向同名进程发 SIGKILL，由 launchd 重新启动；驱动在进程加载时把本进程名下的设置写进环境变量，覆盖 plist 里的同名变量，每条打印 `kern.annibale.env: 词`。
  - `--wait` 是重启后等待的秒数（默认 30），`--until` 改为等日志出现指定文字，`--tour` 接着执行 `tour.py` 的步骤。
  - 驱动的 `ANNIBALE_THUMB_MATCH`、`ANNIBALE_SYNC_MATCHED_DRAWS` 与 `ANNIBALE_DUMP_AIR` 除函数名外也匹配管线标签（Unity 的函数都叫 `xlatMtlMain`，标签才是着色器名）。`ANNIBALE_THUMB_ARM=1` 让同步与缩略图预算保持为零，到出问题的画面时由 annsh 执行 `notify com.annibale.thumbs.arm` 再生效。内核单行日志约 270 字节，`ANNIBALE_THUMB_SIZE` 取 48 以内。正在运行的留机轮（无 run-auto）可直接用 `rsh.py - 'setenv 进程名:变量=值 ...'` 与 `addenv` 设置，进程下次启动时生效。
- `render-health.py` 合并 `s*.log` 后，把驱动、AIR 库、QuartzCore 的 Metal 日志、MiniIOSurface 与 GPU 驱动里的失败行按类别计数，每类写明屏幕上的后果，未归类的列在 unclassified 下；`--baseline` 给出另一轮的计数并标出只在一侧出现的行。驱动的部分拒绝只在首次或 2 的幂次打印，计数 1 或 2 的幂可能代表更多次。
- `tour.py` 的每一步是 `标签=命令@等待秒数*截图张数`，命令经 `rsh.py` 发给 annsh；同一步拍两张以上时比较前后两张，状态栏以下的变化写进 `run/tour.json`，用于发现闪烁。全部截图缩成 `run/tour-sheet.png`，编号与 `tour.json` 一致。
- GPU 挂起后，12377-cmd4 起的内核打印 RBBM 与 CP 状态和各级 IB 在 CP 位置前后的命令字；`python3 tools/k90auto/cp-words.py ROUND_DIR` 把它们按 type 7／type 4 包头解成包名并标出 CP 位置。CP 会预取，停住的包可能在标记之前一两个。
- SpringBoard 的图层树用 annsh 的 `notify com.annibale.layers.<过滤词>` 打到日志里（`all`、`Icon`、`Wallpaper`、`Poster`、`StatusBar`、`Battery`、`Widget`）。`animated` 改为列出所有挂着动画的图层：动画的键、类、时长、重复次数与帧率范围。过滤词在任意层级匹配图层类或所属视图类，向下再列 3 层；每行是层级、图层类、视图类、尺寸、位置、隐藏与透明度、内容类型和尺寸，用来区分「图层没有内容」和「有内容但没有画出来」。

### 8.1 用 Mac 回放图库的顶点着色器

Mac 需要 Xcode 的 Metal 编译工具、Meson、Ninja 和 LLVM。运行 `hackios-xnu-userland/tools/air/mk-host.sh --replay` 构建 `air2nir`、`air_run` 和两套顶点回放程序。脚本使用 Mesa 26.2.5 和用户态子模块当前的 AIR 前端。`AIR_HOST_DIR` 可指定构建目录，`MESA_ARCHIVE` 可指定本机的 Mesa 源码包。

在持有真机的测试轮给 Photos 设置 `Photos:ANNIBALE_SYNC_MATCHED_DRAWS=2 Photos:ANNIBALE_THUMB_MATCH=vertex_main Photos:ANNIBALE_REPLAY_VERTEX=1`，重新打开图库。每次匹配后，驱动等之前提交的 GPU 工作完成，将实际送编译的顶点模块、从各绑定偏移到末尾的缓冲区字节和绘制参数写进应用临时目录。日志 `vertex capture: N bytes at PATH` 给出文件大小和路径。

```sh
python3 tools/k90auto/fetch.py "$ROUND" "$DEVICE_PATH" "$ROUND/run/vertex.plist"
python3 hackios-xnu-userland/tools/air/replay-vertex.py "$ROUND/run/vertex.plist"
```

回放支持顶点与实例起点均为零、通过缓冲区取顶点的无索引三角形绘制。llvmpipe 和 Mac Metal 运行同一顶点模块，使用固定白色片段输出，在 128×128 的 RGBA8 图像上逐像素比较三角形覆盖。两边都画出像素且读回结果完全相同时，脚本返回 0。图库纹理、原片段着色器和混合效果仍通过真机截图验收。

## 9. 内核逐帧录屏与拼接检测

`fb_filmstrip.py` 控制内核 `MiniIOMobileFramebuffer` 的 96 MiB 录制缓冲。K90 常用的 `RWREC003` 帧为 `385×836` RGB24，缓冲可保存 104 帧。工具将逐帧画面与 `tl: rec`、`tl: s` 关联，输出 `filmstrip.png` 与 `report.json`。

```sh
python3 tools/k90auto/fb_filmstrip.py --arm 5 --scanout \
  --cmd "/annibale/bin/anntouch hold 0.618 0.700 1500 wait 0.6 tap 0.1 0.15 wait 0.4" \
  --out-dir out/rec-home-longpress
python3 tools/k90auto/fb_filmstrip.py --recording out/rec-home-longpress/recording.bin \
  --log out/rec-home-longpress/loader.log --out-dir out/rec-home-longpress
python3 tools/k90auto/fb_filmstrip.py --arm 4 --scanout --usb-shots 8 --out-dir out/rec-usb-compare
```

- `--arm N` 经 `rsh.py` 写 `sysctl kern.annibale.rec_arm=N`，执行 `--cmd`，命令一结束就置 `0` 停止录制。省略命令时等待 `N` 秒。加 `--scanout` 时写 `-N`，合成路径采样刚交给显示控制器的缓冲，直出路径仍可采样源表面。录制完成后拉回 `recording.bin` 与 `loader.log`。
- 留机后使用 `--scanout --usb-shots N`，由同一脚本在录制窗口内采集最多 N 张 USB 截图。`report.json` 的 `usb_overlap` 按截图与录制尺寸推算步长 2～8，只有唯一匹配才输出 `rec_step`、单帧误差、上下两段分别匹配录制帧的误差和分界行。比较使用同轮录制的全部帧。若只有截图出现拼接，需另查面板和录制帧是否也有闪烁。
- 自动异常检测覆盖四类规则：整屏瞬态黑闪 `BLACK_FLASH`、中部横向黑带 `HORIZ_BAND`、相邻帧大幅往复跳变 `FLICKER_ALT` 与非全屏边缘暗带 `DARK_FRINGE`，同时收集输入日志中的 `annibalemetal` 与 `adreno8` 分配／提交错误。离线单测见 `python3 tools/k90auto/tests/test-fb-filmstrip.py`。

分析半屏白闪时，给同一段视频分别保存半屏和全屏的 `--scanout` 短录屏及日志。只有日志时运行 `python3 tools/k90auto/fb_filmstrip.py --log loader.log --out-dir out/rec-log`，读取图层变化和最近一次非流式录制的记录。流式录屏不会逐帧输出 `tl: rec`。

### 9.1 比较合成与硬件直出

采集时加 `touch_lat=1 fb_src_tl=1`，保留同一轮的 `recording.bin` 和 `loader.log`。用上面的 `--recording` 命令离线分析。`report.json` 中的 `source_summary` 按图层掩码和 `direct` 分组，列出样本数 `count` 及呈现耗时的 `p50_us` 和 `p95_us`。只有唯一匹配录屏、能确认送显路径且有有效计时的帧才计入。

| `frame_stats[].tl.source` | 含义 |
|---|---|
| `layers` | 实际参与呈现的槽位掩码，汇总表用十六进制显示 |
| `before_us` | `shown` 到 `begin`，可能包含等待上一帧锁存的时间 |
| `duration_us` | `begin` 到 `end`，包含准备送显和可能的刷新等待 |
| `after_us` | `end` 到 `done` 的剩余时间 |

逐帧核对时，`tl: rec` 与 `tl: v` 必须有相同的交换号和完成时间，且 `tl: src` 的起止时刻落在 `shown` 与 `done` 之间。缺少有效配对的帧仍可用于画面检查。若汇总为空，先核对采集参数和日志保留范围。

例如[半屏滚动对照](../../docs/analysis/2026-12-27-idroid-reference-review.md#105-双-bgra-硬件扫描)中，两轮的 `layers` 都为 `0x3`，`direct` 分别为 0 和 1。呈现阶段耗时看 `duration_us`，界面帧率看相邻帧的 `refreshes_to_next`，不要用呈现耗时的倒数估算帧率。

### 9.2 长时间滚动与环形缓冲

连续滑动几十秒时，诊断载荷用 `rec_ring=1 rec_step=8 touch_lat=1 rec_secs=0`，每个场景单次 `--arm 45 --scanout`，半屏、全屏各用一个新目录。把滑动持续到结束前几秒。环形缓冲覆盖最旧的帧，45 秒是录制窗口。以 1156×2510 面板、实际分配 96 MiB 为例，步长 8 的 144×313 画面可留 744 帧，每秒写 120 或 60 帧时分别保留末尾约 6.2 或 12.4 秒。默认步长 3 只能留 104 帧。

按 `kern.annibale.rec_info` 第七项实际字节数扣除 32 字节头，再除以 `8 + 宽 × 高 × 3` 并向下取整。运行时复用已分配的缓冲，`rec_secs=0` 时单改 `rec_mb` 不会扩大它。读取扫描缓冲、缩小和写入都在显示锁内，录制可能影响交互时序。日志环独立覆盖，只分析两者都保留的时段。缩略图默认最多展示 48 帧，逐帧核对用完整的 `frame_stats`。

`report.json` 的 `frame_stats` 按 `rec_idx` 和时间戳匹配 `tl: rec`。环形缓冲覆盖旧帧后，`rec_idx` 仍按物理位置编号。对照画面时选 `tl_match=matched` 的帧，检查 `drew`、`set`、`clr` 和 `sids`。

差分提交中，`set` 和 `clr` 保留请求原值，`sids` 列出入队后各槽的表面编号。`slot0` 的 `submitted` 表示本次提交了表面，`retained` 表示沿用上次设置的表面，`omitted` 表示未更新且快照没有表面，`cleared` 表示明确清空。旧驱动仅记录本次提交的 ID。还要核对 `resolved` 和有效矩形，才能确定是否可以绘制。

只需数值时运行 `python3 tools/k90auto/fb_flash_check.py --recording recording.bin --log loader.log --split 0.5`。`--split` 是上区高度占比，按实际评论区分界调整。工具逐帧读取，输出上下区域的短暂近白、近黑、恢复和锁存统计。稳定的亮底不会触发短闪判据。闪烁时若露出的底图既不白也不黑，还需按图层提交状态对比亮度变化。 明确清除图层后很快恢复，也可能出现同样的像素变化。判断故障前需结合 `clr`、锁存间隔和控件的预期行为。

已有脱敏数值时，可用 `python3 tools/k90auto/fb_flash_check.py --metrics metrics.json --report report.json --log tl.log` 复算提交、锁存、区域均值和相邻帧变化。`metrics.json` 按录制顺序逐帧保存 `[rec_idx, ns, video_mean, ui_mean, video_mad, ui_mad]`。后两项为区域内逐通道绝对差的平均值。仅有数值时无法重算像素覆盖率或与更早画面的逐像素差异。

[无声测试应用](../../hackios-xnu-userland/userland/src/tests/inline_movie/Inline.m)另有固定标记和列表。运行 `python3 tools/k90auto/tests/check-inline-movie.py --recording recording.bin --log tl.log --mode half` 核对半屏滚动，改用 `--mode full` 核对全屏。应用未铺满面板时以物理像素指定 `--window X Y W H`。这些位置和颜色只适用于测试应用。

`frame_stats[].tl` 的 `named` 按非零 ID 计算。新日志追加 `resolved`、`en`、`empty_src`、`empty_dst`，分别标记查找成功、启用字段非零、源宽高至少一项非正、目标宽高至少一项非正的槽位。四项按十六进制掩码导出，旧日志为 `null`。后缀截断时保留原始基础字段，四项均置为 `null`，`tl_incomplete_lines` 加一。对照白闪前后图标和视频区域，分别检查未提交、主动清除、查找失败和空矩形，见 [G51 合成对照](../../docs/analysis/2026-10-28-iomfb-selector-names.md#102-合成与锁存的对照)。

现行日志在四项掩码后追加 `direct` 和 `fmt`，分别表示取样时直出是否活跃和录制所读像素的格式。旧记录缺少的字段为 `null`。`0x42475241` 为 BGRA，`0x6c313072` 为 `l10r`。录制按各通道位宽将 10 位颜色转换为 8 位。DPU 缩放复制时按源宽高和行跨度取样。面板亮度、硬件叠层和色彩校正仍需独立核对。

非流式环形录制每隔 32 个物理位置核对多层重叠区。`tl: overlap` 给出交换编号、两层的源和目标矩形及各自的格式。`zero` 和 `full` 是第一层在 64 行、每行 7 个采样点中完全透明和完全不透明的点数。`rows` 的两个十六进制掩码分别表示该行至少 4 个点完全透明或完全不透明，最低位为顶行。视频是否为 10 位须查对应平面格式。`tl: rec` 中的取样格式可能已经是合成后的 BGRA。

`latch_status=latched` 需要录制帧唯一匹配、`drew=1`，且下一次录制前的首条 `tl: l` 为同一交换编号，时间不早于本次录制。`not_drawn` 表示未重绘，`unconfirmed` 表示缺少对应锁存，`unmatched` 表示录制帧未能唯一匹配日志。只有连续确认的两帧才计算 `observation_gap_us`，硬件帧计数差有效时另给 `refreshes_to_next`。观测时间包含驱动读取延迟。半屏的白闪帧应同时核对视频和控件，再查同一段全屏画面的对照结果。

`layer_changes` 按输入日志的行号列出 `MiniIOMobileFramebuffer: swap #` 记录。只有非零 IOSurface ID 所在的槽位变化时才打印。`layers=0x3` 表示槽 0 和 1 均有 ID，`0x2` 表示只有槽 1 有 ID。后面四个数是各槽的 ID。

- `shown` 取自 `#` 后的处理计数，包含画面未改变的提交。`swap_id` 是该次交换的实际编号。旧行缺少 `swap_id`、`set` 和 `clr`，缺失字段为 `null`，`slot0` 为 `unknown`。
- `direct` 表示走直出路径，`drew` 表示驱动判定本帧有绘制，`black` 表示执行了空图层清黑。要判断显示时长和白闪，仍须核对锁存记录和同一时段的画面。

## 10. 长录屏

`screenrec.py` 在测试轮进行期间持续录屏。内核 `kern.annibale.rec_stream=N`（12377-rec1 起）把在屏画面按每秒至多 N 帧写进 96 MiB 录制缓冲，写满后覆盖最旧的帧；`run-auto.py` 每次循环经 `oem stage` 读出新帧，编码成 `run/rec-NAME/screen.mp4`。用法和输出格式写在 `screenrec.py` 文件头。

```sh
python3 tools/k90auto/screenrec.py docs/progress/evidence/k90auto/kernel-NAME-LABEL start --fps 10
python3 tools/k90auto/screenrec.py docs/progress/evidence/k90auto/kernel-NAME-LABEL stop
```

- 录制尺寸为面板的三分之一（385×836），缓冲约容纳 104 帧，每秒 10 帧时约 10 秒。
- 已留机且没有运行器时，可用 `screenrec.py - record 12 --fps 15 --out "$OUTPUT_DIR" --touch 'tap X Y'` 记录一次点击及其后续画面。录屏脚本独占 USB，开始录制后安排设备执行触控，无需再运行 `ui.py`。用 `frames.jsonl` 的内核时间与 `tl: p` 的触控时间对齐。
- 每帧左上角印估算的北京时间和内核时间，`frames.jsonl` 每行记一帧的内核时间，用于和日志对时。
- 启动参数 `wifi_quiet=1` 关掉 Wi-Fi 驱动每次扫描打印的邻近网络列表，日志环能覆盖更长时间。

## 11. 常见失误与排错

日常操作里反复出现的坑记在这里，新踩到的继续往后补。

- 解释器：通过安装了 NumPy 和 Pillow 的 Python 环境运行 `tools/k90auto/*.py`。
- `--kernel` 不带 `kernel-` 前缀：`cycle.py --kernel 12377-say16`。写成 `kernel-12377-say16` 会按 `kernel-kernel-12377-say16/kernel.json` 找登记文件，或生成双前缀轮次目录。
- `--boot-args` 只放本轮要变更的参数，每个键写一次。验证蜂窝注册用 `--nas-read-only`。脚本检查桌面载荷所需的 Wi-Fi 地址和固件。
- 需要保留实体基带做离线对照时，沿用日常 `pcie=10`，只覆盖 `pcie_power=0`，省略 `--require-wifi`。核对启动日志中的根端口状态、链路断开和 MPSS 就绪。`pcie=0 bt=0` 会跳过 `lowdma` 预留，曾导致基带设备树加载失败，详见 [P23 离线对照](../../docs/analysis/2026-12-01-rca-p23-idle-power-gap.md#1125-gpu-与无线芯片的锁屏对照12-月-14-日)。
- 标签一次性：`make-payload.py` 断言 `kernel-<内核>-<标签>/` 不存在，失败的轮次也占住标签，重跑换下一个标签。
- `register-kernel.py` 只登记当前 `mach.development.bcm2837`，不知道构建是否刚失败过：构建失败的输出树里留着上一次成功的产物，`&&` 链接里 `tail` 永远成功会继续登记旧内核。构建失败修复后重登记同一名会被拒绝（同名记录已存在），删掉 `out/xnu12377-<名>.bin` 和 `docs/progress/evidence/k90auto/kernel-12377-<名>/` 再登记；登记后用 `kernel.json` 的 `sha256` 对照 `BUILD/obj/DEVELOPMENT_ARM64_BCM2837/mach.development.bcm2837` 的 `shasum -a 256` 确认一致。
- `rsh.py` 两种走法：`rsh.py ROUND_DIR 命令` 经 `run-auto.py` 转发；`rsh.py - 命令` 对 `reboot.json` 里 `left: running-held` 的留机轮直连 `fastboot oem sh`。命令正文 ≤119 UTF-8 字节。输出经日志通道取回，有数秒延迟；`rsh: exit 3` 加 `no end of the output in cmd-N.log` 时去 `run/cmd-N.log` 或后续 `s*.log` 找输出。`rsh: exit 127` 表示设备侧命令不存在，通道本身正常。
- 设备侧命令集：根盘没有 `killall`、`ps`、`kill`、`echo` 这些常规工具，进程和文件操作走 `/annibale/bin/annsh` 内建：`restart 名字...`（SIGKILL 后由 launchd 拉起，冷启动某个守护进程的标准做法）、`ps`、`kill SIG PID`、`cat`、`ls`、`rm`、`mkdir -p`、`chmod`、`sysctl`、`pull`、`outbox`、`inbox`、`process`、`maps`、`threads`。完整列表在 `hackios-xnu-userland/userland/src/apps/annsh.c` 的命令表。`annsh` 不带参数和 `annsh help` 都进交互模式挂住，不要跑。
- `oem` 是 loader 侧 fastboot 命令，经 rsh 发给 annsh 会报 `oem: No such file or directory`。用 `ui.py ROUND_DIR shot NAME` 取得 `run/NAME.png`。采样中的轮次由运行器处理，已留机的轮次直接读取 USB，操作期间须独占设备。检查 Alpha 时保留原始 `.raw` 和对应的 `.raw.json`。
- 目录超过 annsh 的输出上限时，可用 `ls PATH NAME_PREFIX` 按名称前缀筛选。例如查看某个进程已写完的崩溃报告时，用 `MessagesBlastDoorService-` 匹配正式文件名。
- 带内存功率采样的内核可用 `rsh.py ROUND sysctl kern.annibale.battery_power_capture=1` 开始采样，写 `0` 停止，然后读 `kern.annibale.battery_power_report`。最多保存 512 条，重新开始时清空，重启后不保留。末列 `slept_ms` 为整片睡眠的累计毫秒数。采样自身会唤醒芯片，长时间待机改为首尾各读一次 `kern.annibale.battery_charge_uah`。保持 `battery_trace=0` 可避免同步写数据卷；内存采样只在常规电池轮询中加读 USB 输入电流。USB 电压和电流须在同一轮轮询内取得，否则两列均为 `0`。电池电流为负表示放电。
- 对照锁屏停刷时，`fb_idle_probe=2` 允许向 `kern.annibale.display_autorefresh_probe` 写 `3` 停刷至多 80 秒、写 `4` 提前恢复。每段首尾读取 `kern.annibale.display_activity`，核对刷新状态与帧计数；按完整区间校验充电状态和功率读数。[锁屏手动恢复](../../docs/analysis/2026-12-01-rca-p9-sleep-wake-chain.md#106-锁屏内手动恢复刷新)
- 唤醒、解锁、返回桌面和打开应用统一使用 `ui.py ROUND_DIR unlock|home|open`，用法见[真机调试手册 §4.1](../../docs/plan/device-test-playbook.md#41-唤醒解锁与打开应用)。`autounlock=1` 只负责冷启动。测相机照片模式时，打开 `com.apple.camera` 后用 `anntouch tap 0.5 0.83` 按快门，从 `emit` 和 DCIM 新文件确认拍照结果。
- 冷启动相机测首拍：`annsh restart cameracaptured Camera` 后立刻开相机点快门，会话初始化提交在 GPU 排队最久，是复现跨命令缓冲时序问题的窗口。
- `respin.py ROUND_DIR --stop` 只对 running/held 轮次有效；报 `is not a running round` 时先 `fastboot devices` 与 `getvar product` 读设备实际状态。
- `/annibale` 分区只读挂载：热替换库不可行（`annsh pull` 写不进），改库必须重新 `package.py` 打包开新轮。
- 主机侧：macOS 没有 `timeout` 命令；`cat -A` 不支持（逐字查看用 `sed -n l`）；`fetch.py` 取设备文件，`fetch-recording.sh` 取录屏。
