# annibale 真机调试手册

本手册覆盖驻留 loader 安装、测试轮启动、日志采集和故障恢复。开发者诊断轮用 `tools/k90auto/cycle.py`，见 [k90auto 说明](../../tools/k90auto/README.md)；日常启动与切换见[体验说明 §11](../user-guide.md#11-日常使用与切换)。Android／LK／loader 之间的切换见[引导目标切换 SOP](device-boot-target-sop.md)，USB 超时与无应答见 [USB 恢复经验](../analysis/2026-10-25-usb-recovery-lessons.md)。当前进度见[进度表](2026-10-23-tracking.md)，UFS 系统卷和启动卷的验证范围见[根文件系统说明](../analysis/rootfs-strategy.md)。

## 1. 槽位假设与当前启动方式

本项目的 `xnuloader` 与双系统架构不限定槽位，HackiOS（`<hackios_slot>`）与 Android（`<android_slot>`）可位于 A／B 任一槽位。当前自动化脚本（`tools/k90auto/cycle.py`、`reboot-lk.py`、`recover-loader.py`）默认按「HackiOS 在 A 槽、Android 在 B 槽」编写（固定执行 `set_active a`，`recover-loader.py` 断言 Android `ro.boot.slot_suffix` 为 `_b`）；Android 在 A 槽的设备需对调命令里的 `a`／`b`，并同步调整上述脚本。

各产物按以下方式选择并确定来源。

- loader：以设备实际 `getvar build-id` 和本轮镜像构建记录核对。`cycle.py` 通过 [`recover-loader.py`](../../tools/k90auto/recover-loader.py) 进入已枚举的空闲 loader；显式指定 `LOADER_IMAGE=FILE` 或设置 `CYCLE_CHECKPOINT=1` 时，经 LK 执行检查点，需要 `ANDROID_SERIAL`。`LOADER_IMAGE` 指定完整调试镜像，未指定时从 HackiOS 所在槽位启动；具体步骤见 [k90auto 说明 §8](../../tools/k90auto/README.md#8-渲染问题的无人值守检查)。Wi-Fi 需要 loader 在 4 GB 以下为 Wi-Fi 卡保留 128 MB 内存，v16 起提供这一内存区域。
- 内核：构建后用 `register-kernel.py` 登记，再用 `cycle.py --kernel <内核名>` 选择；缺省值由 [`cycle.py`](../../tools/k90auto/cycle.py) 的 `KERNEL` 定义，新环境需先登记本地构建。`make-payload.py` 从 `kernel.json` 取内核并核对哈希，再与辅助盘打包成载荷，构建与登记见 [k90auto 说明 §1](../../tools/k90auto/README.md#1-前提与产物位置)。
- 系统卷：部署在 UFS `darwin` 分区，由内核 APFS 驱动按需读取。`userland/flashboot.apfs` 是本轮构建为 4 MiB 的启动卷，用作 `md0`；`root.apfs` 是辅助盘 `md1`，挂载到 `/annibale`。部署见[双系统分区与持久化部署手册](dual-boot-setup.md)。
- 启动参数：已完成功能的参数是内核默认值，见 [`annibale_boot_defaults.h`](../../hackios-xnu-kernel/xnu/files/pexpert/gen/annibale_boot_defaults.h)；命令行上的桌面配置由 [`boot_profile.py`](../../tools/k90auto/boot_profile.py) 定义，见第 8 节。需要复用上一轮的内核和启动卷时用 `cycle.py --reuse`。

每轮收尾的 PSCI 复位会重新启动 HackiOS 所在槽位（`boot_<hackios_slot>`）里的镜像，重新枚举后执行 `oem recovery` 进入 Fastboot 空闲态，开机菜单的判读见第 6 节。`cycle.py` 每轮检查 `slot-retry-count:<hackios_slot>`（脚本默认 `a`），低于 3 时经 LK 重置重试次数。启动测试轮与收尾均需核验 `product=xnuloader`、`result=idle` 和空的启动卷常驻区，恢复要求见第 6 节。

## 2. 操作前检查

1. 确认本轮内核、loader、载荷、辅助盘和启动卷的文件大小与 SHA-256；修改源码后重新构建对应产物。`cycle.py`／`run-auto.py` 按 `manifest.json` 自动核对，手工运行时自己核对。
2. 先看 `adb devices -l` 和 `fastboot devices`，把目标 Android／LK 序列号设为环境变量 `ANDROID_SERIAL`；驻留 loader 使用 `xnuloader`。每次切换后重新确认身份，判别方法见 [SOP §1](device-boot-target-sop.md#1-先判当前身份)。`adb` 和 `fastboot` 只覆盖 Android、LK 与驻留 loader；**运行中的 HackiOS 通过苹果原生 USB 枚举，不能因 `adb devices`／`fastboot devices` 为空判定设备离线**。先用 Finder 或 `ioreg` 查看 Apple iPhone 设备、`/var/run/usbmuxd` 列出设备，并用 `tools/k90auto/usbmux.py` 的 `discover()` 读取 K90M `OP_INFO`（返回 `board=annibale`、`osversion`）确认；`system_profiler` 可能列不出该设备，不作为唯一依据。
3. 确认当前槽位与 HackiOS 所在槽位的重试次数（`slot-retry-count:<hackios_slot>`）。写启动镜像只刷 HackiOS 所在槽位的 `boot_<hackios_slot>`，不覆盖对侧 Android 槽位。连续实验耗尽重试次数后 LK 会回退到对侧 Android 槽位，经 ADB 回到 LK 执行 `set_active <hackios_slot>` 即可恢复已有 loader，无需重写镜像，见 [SOP §4](device-boot-target-sop.md#4-常见问题与注意事项均为实测) 第 4 条。
4. 无人值守测试轮遵守 [AGENTS.md](../../AGENTS.md) 第 5 节。

## 3. 安装驻留 loader

loader 镜像是 Git 忽略的本地构建产物，构建步骤见 [annibale UEFI 与 loader 镜像构建](../analysis/annibale-uefi-build.md#3-装配-loader-镜像)。将本轮完整 loader 镜像路径设为 `LOADER_IMAGE`，核对文件大小、SHA-256 与构建记录后再操作。其中的 UEFI 源码在 [iola1999/hackios-mu-silicium-redmi-k90-annibale](https://github.com/iola1999/hackios-mu-silicium-redmi-k90-annibale) 的 `k90-port` 分支；历史 v17 镜像沿用 v16 的 loader，替换了 UEFI，标签 `loader-v17` 对应其中的 FD。

镜像可以先不刷写：在 LK 执行 `fastboot -s "${ANDROID_SERIAL}" boot "$LOADER_IMAGE"`，2026-10-31 实测 loader 约 18 秒后枚举，不改 `boot_<hackios_slot>`，也不扣槽位重试次数（[SOP §4](device-boot-target-sop.md#4-常见问题与注意事项均为实测) 第 1 条）。`cycle.py` 用环境变量 `LOADER_IMAGE=FILE` 指定检查点要启动的镜像。

刷写前先进入 LK：Android 可连接时用 `adb -s "${ANDROID_SERIAL}" reboot bootloader`；loader 驻留时用 `reboot-lk.py`（[SOP §2](device-boot-target-sop.md#2-五条切换路径)）；软件入口都不可用时请用户长按电源键和音量下进入 FASTBOOT（[USB 恢复经验 §4](../analysis/2026-10-25-usb-recovery-lessons.md#4-按当前环境选择恢复方式)）。下面命令以 HackiOS 在 `a` 槽、Android 在 `b` 槽为例（Android 在 `a` 槽时改用 `boot_b` 与 `set_active b`）：

```sh
fastboot -s "${ANDROID_SERIAL}" getvar product
fastboot -s "${ANDROID_SERIAL}" getvar current-slot
fastboot -s "${ANDROID_SERIAL}" flash boot_a "$LOADER_IMAGE"
fastboot -s "${ANDROID_SERIAL}" set_active a
fastboot -s "${ANDROID_SERIAL}" reboot
fastboot -s xnuloader getvar product
fastboot -s xnuloader getvar build-id
fastboot -s xnuloader getvar screen
```

成功条件为 `product: xnuloader`，`build-id` 与本轮构建时的 `BUILD_ID` 一致。屏幕几何应为 `1156 2510 4624`，该值来自固件配置，物理面板的显示仍要目视验证。`reboot` 的主机返回结果只能确认命令已发送，后续状态需要另行读取。

## 4. 启动测试轮

日常测试和无人值守轮统一用 `cycle.py`。它在切换设备前准备载荷，自动收敛到空闲 loader，核对 HackiOS 所在槽位重试余量、启动卷和内存窗口。联机测试加 `--require-wifi`；检查通过前不开始后续操作。

```sh
python3 tools/k90auto/cycle.py weather-check --kernel "$KERNEL_NAME" --require-wifi --tour 'home@2*1'
python3 tools/k90auto/cycle.py nas-check --kernel "$NAS_KERNEL_NAME" --nas-read-only --require-wifi --tour 'home@45*1' --teardown
```

读取运营商配置时，用支持 PDC 查询的内核和同一个 `--nas-read-only` 入口。在轮次日志中检查 `PDC primary` 和 `PDC secondary` 两条结果；PDC 查询与 NAS 注册结果分开判读。WDS 保持关闭。

比较卡槽时，用同一张 SIM 和同一内核分别运行 `--nas-read-only`。每轮先核对物理槽映射及 `active=1` 所在订阅，再对照该订阅的两次注册、附着及小区读数。默认数据以独立的 DSD 查询为准；槽位变化期间不调整默认数据，不开启 WDS。收尾后用 `cycle.py --reuse` 恢复基带关闭的日常载荷。[读数说明](../../tools/k90auto/README.md#8-渲染问题的无人值守检查)

日常载荷默认提供原版蜂窝设置入口，实体基带保持关闭。验收时按第 4.1 节用 `ui.py` 打开设置、点选「蜂窝网络」并截图。系统可显示蜂窝网络简介；SIM 列表和移动数据另行验收。

排查蜂窝网络警告时，复用 `modem=0 bb=1` 的日常配置，保持实体基带关闭。对支持该读数的内核，用 `python3 tools/k90auto/rsh.py "$ROUND_DIR" sysctl kern.annibale.bb_sahara` 读取握手计数。`peak_openers` 是同时打开连接的峰值；`completed` 是内核完成的读请求。两者都不需要向基带发请求。[握手阶段判据](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#921-分开核对-sahara-的打开与首读)

用 `cycle.py` 重新打包时可加 `OSLOG=CommCenter OSLOG_DEBUG=1 OSLOG_MASK_PRIVATE=1 OSLOG_MATCH='com.apple.telephony.ipc:PCI|boot.ctrl|boot.mod' OSLOG_LINES=950`，启动参数保持 `modem=0 bb=1 modem_no_wds=1`。看接口 `1` 同次打开是否记录两次 `open pipe complete 0x0`，随后是否创建 `notify` 和发出 `read`。日志到达 `line limit reached` 后只能使用已覆盖的尝试。恢复日常桌面时去掉这些环境变量，再用同一内核执行 `cycle.py --require-wifi --tour 'home@2*1'`。

需要区分 BBUpdater 的退出阶段时，只采集 `com.apple.telephony.abm:bbu|com.apple.telephony:boot.ctrl`。这两类日志中的阶段文本和结果字典含私有参数；启用私有日志前确认采集范围，原始记录仅存本机，分享时只摘录脱敏后的阶段名、状态码和完成标志。判读见 [BBUpdater 退出条件](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#922-bbupdater-在首读前打开-apticket-失败)。

`--reuse` 使用原轮次的内核、辅助盘和启动卷，校验哈希后另存新载荷，只改启动参数并按需导入出厂 Wi-Fi 地址。每次使用新标签，复用轮结果保存在 `docs/progress/evidence/k90auto/reuse-<标签>/`。需要换内核或固件时走普通 `cycle.py --kernel`。日常轮次使用脚本完成上传、启动和收尾；以下 Fastboot 步骤仅供调试 loader 协议。

```sh
fastboot -s xnuloader stage out/handoff-<内核名>-<标签>.bin
fastboot -s xnuloader oem ramdisk
fastboot -s xnuloader stage userland/flashboot.apfs
fastboot -s xnuloader getvar ramdisk-state
# 核对长度与窗口后再运行
fastboot -s xnuloader oem run
fastboot -s xnuloader getvar result
```

- 先上传载荷，再执行 `oem ramdisk` 并上传启动卷。运行前核对 `ramdisk-state` 的已接收长度和总长度均等于启动卷大小。K90 的常规 iOS 26 载荷要求实际窗口至少 6 GiB、按 32 MiB 对齐，且至多为载荷指定的 `memsize`。例如 4 MiB 启动卷和 9 GiB 实际窗口对应 `ready 400000 400000 240000000`。
- `bootcpu=5` 让内核从 MPIDR `0x500` 的中核启动，loader 留在核 0 上处理 USB。`cpumask=0x3f` 从启动核起依次取核 5、6、4、7、3、2。
- 结束运行用 `fastboot -s xnuloader oem stop`，或在触摸屏五指同时按住 1.5 秒（`annibale_input.c` 的 `exit_hold_elapsed()`，退回前自动同步 `/private/var` 并停止 Wi-Fi），再查询 `result`。五指只在插着线开机、线仍插着时生效；退回后 loader 停在 Fastboot 不自动重启。
- 通过 `fastboot -s xnuloader oem "sh ..."` 执行命令时，命令正文长度必须 `<= 119` 字节（建议统一用 `tools/k90auto/rsh.py`），超长包（`> 511` 字节）会导致 DWC3 `USB_EP_OUT` 返回 `CompleteError` 并在本次启动周期内置 `usb_out_lost = 1` 隔离接收端点，详见 [USB 恢复经验 §6.6](../analysis/2026-10-25-usb-recovery-lessons.md#66-oem-sh-超长命令导致-usb_ep_out-端点永久隔离与五指退回问题)。
- 带 GPU 的载荷（`make-payload.py` 默认 `adreno8=23 adreno8_keep=1 adreno8_return=0`）停止后不返回 loader，约 50 秒后 loader 报 `hung-held`，按第 5、6 节保存日志后复位，过程见[无人值守收尾](../analysis/2026-10-28-unattended-teardown.md)。`GPU_STAGE=0` 打包的载荷不启用 GPU，内核可以返回 loader。
- `loader_return_after=N` 让内核限时返回，取消不了 GPU 资源保留；`make-payload.py` 生成的载荷禁止带这个参数。
- 屏幕停在最后一帧时先查询 `result`，避免重复调查已经退出的系统。

### 4.1 唤醒、解锁与打开应用

系统已运行、`annsh` 可用后，直接使用 [`ui.py`](../../tools/k90auto/ui.py)。`ROUND_DIR` 用本轮目录，运行器会继续统一处理 USB 命令；`cycle.py` 已留机的轮次由脚本通过 `rsh.py` 直连。

```sh
python3 tools/k90auto/ui.py "$ROUND_DIR" unlock
python3 tools/k90auto/ui.py "$ROUND_DIR" home
python3 tools/k90auto/ui.py "$ROUND_DIR" lock
python3 tools/k90auto/ui.py "$ROUND_DIR" open com.apple.Preferences
```

按目的选一条即可：`unlock` 只唤醒和解锁，`home` 解锁后返回桌面，`open` 解锁后打开指定应用。脚本最多请求三次解锁，只接受本次命令期间 SpringBoard 确认的结果。命令失败时先查本轮日志和屏幕状态；需要用户输入时暂停自动操作。脚本不改变自动锁定设置。验收应用画面时，打开后仍需截图。

确认亮屏后用 `lock` 发送一次侧键短按。待机对照用 `idle-sample.py "$ROUND_DIR"`，采样窗口内不触屏；测试后用 `home` 恢复桌面。

应用启用辅助功能探针时用 `ui.py "$ROUND_DIR" tap 文字`。没有探针时先取当前画面的截图，再用 `ui.py "$ROUND_DIR" tap-at X Y`，坐标为从左上起算的宽、高比例。

冷启动后先等运行器写出 `run/boot-unlocked`。已在运行的轮次要开始联机测试时，先运行 `python3 tools/k90auto/wifi-ready.py "$ROUND_DIR"`，再用 `ui.py ... open`。检查读取 `en0` 的链路、IPv4 和默认路由，不发送探测流量。若截图已显示桌面但解锁确认迟到，等启动活动结束后重跑同一条 `ui.py` 命令。

### 4.2 待机功耗与整片睡眠

接着 USB 时芯片不进入整片睡眠。测量前先用 `ui.py "$ROUND_DIR" lock` 熄屏，写 `kern.annibale.battery_only=1` 只用电池，再让 loader 停止访问 USB：

```sh
fastboot -s xnuloader oem usb-rest 300   # 1～900 秒，期间手机不响应任何命令
```

- 时间到后 25 秒内必须发出一条命令，例如 `fastboot -s xnuloader getvar product`。loader 收不到命令会重启手机。
- 长时间待机在首尾各读一次 `kern.annibale.battery_charge_uah`，中间不采样。电量计分辨率为 1 mAh，时长至少取 15 分钟。
- `kern.annibale.soc_sleep` 给出晶振停止（`aosd`）和内存自刷新（`ddr`）的次数与时间，`kern.annibale.chip_sleep` 给出整片睡眠次数、各设备的拦截次数和唤醒中断号，带星号的设备当前正在工作。现在的内核在整片睡眠期间让内存保持工作，`aosd` 与 `ddr` 一直为 0 属于正常。
- 开机后 4～5 分钟内基带的定位会话会让这两项停住。先确认 `kern.annibale.subsystem_sleep` 中 modem 的次数在增加。
- `fastboot -s xnuloader getvar core-sleep` 给出 loader 所在核心的睡眠统计。`oem core-sleep off|core|cluster|system` 在同一次开机内限制它能请求的深度，用于对照。
- 查找唤醒来源时，把观察时长（毫秒）写入 `kern.annibale.thread_wakes_ms`，再读 `kern.annibale.thread_wakes`，得到这段时间内切换次数最多的线程及运行时间。`kern.annibale.task_io` 列出各进程启动以来的存储读写量。
- 测完写 `kern.annibale.battery_only=0` 恢复充电。

计数的含义与原厂对照见[息屏待机功耗与芯片级睡眠](../analysis/2026-12-23-soc-sleep-standby.md)。

### 4.3 锁屏与唤醒回归

刷写或发布前必须做一次。待机轮次全程熄屏，不会执行 SpringBoard 的亮屏代码，不能代替这项检查。

```sh
python3 tools/k90auto/rsh.py - ps                                  # 记下 SpringBoard 与 backboardd 的进程号
python3 tools/k90auto/rsh.py - "/annibale/bin/anntouch button lock"  # 熄屏，等待几秒
python3 tools/k90auto/rsh.py - "/annibale/bin/anntouch button lock"  # 亮屏，等待 3 秒后再读一次进程号
```

- 至少重复三次，其中一次熄屏 20 秒以上。两个进程号都不变为成功。
- 再列出 `/private/var/mobile/Library/Logs/CrashReporter`，确认没有新的 `SpringBoard-*.ips`。
- 熄屏后用 `anntouch tap 0.5 0.4 wait 0.3 tap 0.5 0.4` 连点两次，屏幕应点亮并保持。日志应有 `received tapToWake`，不应有 `[Button] Lock`。
- 模拟按键不经过按键和触控芯片的中断。手指单击和实体电源键仍需用手各试一次。

### 4.4 本机认证与 VPN 配置回归

按[本机认证分析](../analysis/2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#6-s39-第三方-vpn-新建配置时的本机认证)区分应用请求、系统弹窗、认证结果和配置写入。先记录是否已设密码、是否已录指纹、是否完成开机后的首次解锁及原有 VPN 配置数量。由机主在设备上完成密码和指纹验证。

| 场景 | 操作与判据 |
|---|---|
| 第三方 VPN 取消 | 从应用发起新建并点「允许」，确认设置出现本机认证界面。取消认证后，应用应收到失败或取消结果，系统列表保持原样。 |
| 第三方 VPN 保存 | 再次发起请求，完成认证后重新进入设置并从应用重新加载配置。两端都应看到同一条新增配置。只删除本轮创建的测试项，再次添加并检查是否重复。 |
| VPN 对照 | 分开记录已有配置连接、手动 IKEv2 保存和第三方新建的结果。手动保存只验证系统设置路径。 |
| 钥匙串 | 运行 `keychain_test acl` 和 `keychain_test acl-presence`。前者应读回相同内容。后者禁用交互，写入成功后读取应返回 `-25308` 且无数据。两项均检查清理结果。 |
| 应用内认证与锁屏 | 分别记录应用内密码验证、指纹验证和取消的结果。按第 4.3 节再次锁屏唤醒，检查认证界面和解锁结果。 |

只记录操作时间、返回码及配置数量变化。认证输入期间停止截图和录屏。收尾时恢复原有 VPN 状态，确认本轮测试项已清理。

## 5. 读取日志和截图

常规轮次从 `run/` 读取运行器采集的 `sNNN.log`、`reboot.json` 和截图。用 `python3 tools/k90auto/ui.py "$ROUND_DIR" shot NAME` 拍一张并导出 PNG。采样期间由运行器处理；`cycle.py` 留机后脚本直接读取 USB，此时不要并发运行其他设备命令。需要执行设备命令时用 `rsh.py "$ROUND_DIR" ...`。

HackiOS 正常运行时不会出现 `adb` 或 `fastboot` 设备；采集运行态现场先按 §2 核对 usbmuxd／K90M 通道，再选择 `usbmux.py`、`rsh.py` 或对应工具，不要因 Android 通道为空就判定离线。

留机后要测点击到画面的时间，使用 [`screenrec.py --touch`](../../tools/k90auto/README.md#10-长录屏)。由录屏脚本安排点击和采集，无需并行运行 `ui.py`。

检查播放画面里的横向接缝时，用 [`fb_filmstrip.py --scanout --usb-shots`](../../tools/k90auto/README.md#9-内核逐帧录屏与拼接检测) 在同一录制窗口采集 USB 截图，比较截图与内核保存的帧。

验证应用退出后能否收到原后台下载的回调时，使用 [URLSession 回环探针](../../tools/k90auto/README.md#后台-urlsession-回环检查) 的 `--relaunch` 模式，无需重启设备。

以下 Fastboot 步骤仅用于单独调试协议或故障采集：

```sh
fastboot -s xnuloader oem log
fastboot -s xnuloader get_staged /tmp/hackios-kernel.log
fastboot -s xnuloader getvar screen
fastboot -s xnuloader oem screenshot
fastboot -s xnuloader get_staged /tmp/hackios-screen.raw
```

`oem log` 和 `oem screenshot` 只准备数据，`get_staged` 才把数据传回主机；没有暂存数据时 `get_staged` 得到 `FAIL no staged data`。截图为原始帧缓冲，按 `getvar screen` 的宽、高和每行字节数解码。主机 fastboot CLI 使用 `get_staged`，线上的 USB 协议命令名为 `upload`。

内核返回或 loader 判定 `hung`／`hung-held` 后，loader 已把那一刻的内核日志快照组装进暂存区。顺序是先 `get_staged <名字>.log` 取快照，再 `oem log`、`get_staged <名字>-serial.log` 取 loader 串行日志，最后才 `reboot`。先执行 `oem log` 会走 `compose_logs(NULL, 0)`，清空暂存、只复制 loader 自己的日志（最多 32,767 字节），快照被覆盖。`oem screenshot` 同样会替换暂存内容。

只有 loader 启动时已插着的数据线能让电脑连上手机，开机后再插线不会枚举，取日志前要插着线开机，原因与方案见[开机后插线无法连接](../analysis/2026-12-11-usb-hotplug-after-boot.md)。

`oem stop` 后 `result` 迟迟不离开 `running` 时，`oem log` 读的是内核实时环形缓冲。先 `oem log` 加 `get_staged /tmp/hackios-stop1.log`，约 2～3 秒后再取一次存为 `stop2.log`，到此为止，不做循环轮询；按取回内容区分内核主动 park 与驱动卡住的三档判据见[无人值守收尾 §4](../analysis/2026-10-28-unattended-teardown.md#4-怎样区分内核主动-park与驱动卡住)。

## 6. 故障定位与恢复

- `result: running`：内核仍在运行，读取 USB 日志判断进度。
- `result: returned ...` 或 `checkpoint ...`：先保存终态与日志。下一轮必须重新进入已枚举的 loader，独立核验 `product=xnuloader`、`result=idle` 和空的启动卷常驻区。
- `result: returned ...`、`oem stop` 成功和 annsh 退出码 0 只说明对应调用结束。one-shot loader 在内核返回后会进入 recovery 界面；启动测试轮前检查 `result`、`ramdisk-state`、UFS 在途请求和 GPU 日志。出现 `retained until cold reset` 时，保留原内核内存与映射，保存返回快照后执行共享恢复入口。终态硬校验失败即停止后续轮次。
- recovery 界面的 `getvar screen` 可能返回空值。空的可选显示字段不得阻塞已授权的测试；K90 原始帧按已验证的 1156×2510、每行 4624 字节解码，并保留实际字节数校验。
- standalone 复位后可能直接运行 HackiOS 所在槽位（`boot_<hackios_slot>`），读到 `result: running 0 0`。更换候选使用 `tools/k90auto/recover-loader.py <新恢复目录>`，通过 `ANDROID_SERIAL` 和 `LOADER_IMAGE` 选择已识别的设备与完整 loader-only 镜像。工具先停止运行中的内核并保存终态日志，再经 LK 或对侧 Android 槽位返回空闲 loader；原停止现场保留常驻 RAM。
- `result: hung ...`：先保存可读日志，核对资源保留状态，再复位。
- `result: hung-held ...`、`returned-held ...` 或带 fault：设备可能仍在访问原内核的内存和映射。loader 拒绝 `oem ramdisk`、`download:`、`oem run` 等会改写资源的命令（完整列表见 `xnuloader/loader_01_base_log_dt.inc` 的 `lc_blocked_cmd`），查询、日志、截图和 `reboot` 保留；没有运行中的内核可通知时，`oem stop` 返回 `FAIL`。先按第 5 节保存日志，再执行共享恢复入口；确认 USB 重新枚举与三项终态硬校验后，按第 4 节上传载荷与启动卷。
- 带 GPU 的内核在普通退出与 panic 返回时都检查 `adreno8_reset_required` 和 `adreno8_memory_retained()`，ACK 成功、失败或分配中途失败都可能要求保留资源；需要保留时内核停在 `adreno8_quiesce()` 不返回，只能复位后再上传下一份内核，源码链见[无人值守收尾 §2](../analysis/2026-10-28-unattended-teardown.md#2-判断依据源码链)。
- 开机菜单倒计时（插着 USB 时 15 秒，否则 5 秒）期间，`getvar`、`oem log`、`get_staged`、截图等查询不打断启动，屏幕保持菜单，倒计时结束后自动启动 `boot_<hackios_slot>` 里的载荷。`download`、`oem ramdisk`、`oem run`、`flash` 等运行中会被拒绝的命令先结束菜单再执行。
- 倒计时期间 `result` 同样回答 `idle`，用 `getvar boot-menu` 区分：`active` 表示菜单仍在倒计时，`off` 表示不在菜单。v0.2.5 及之前的 loader 不认识这个变量，回答空值。判据见 [USB 恢复经验 §6.7](../analysis/2026-10-25-usb-recovery-lessons.md#67-刚开机的菜单与-fastboot-空闲)。
- 复位后重新枚举且 `result: idle`：loader 已重新启动。`boot-menu` 为 `active` 时先发 `oem recovery` 锁定 Fastboot 空闲态，再按第 4 节重新上传载荷与启动卷。`run-auto.py` 收尾遇到这种状态时在 `reboot.json` 记 `restarted: true`，见 [k90auto 说明 §3](../../tools/k90auto/README.md#3-排队方式运行测试轮)。
- `result: reset-failed`：PSCI 复位调用返回，直接读取日志中的返回值；loader 保留 USB 命令循环。
- `result: no-such-core ...`：先保存 loader 原始日志，核对目标 MPIDR 和 PSCI 返回值。屏幕上的旧画面不能用来评估本轮。
- USB 有枚举记录但命令无响应：可能是内核占用 loader 的 CPU、USB 传输等待或固件异常。记录命令、耗时、USB 枚举与画面，按 [USB 恢复经验](../analysis/2026-10-25-usb-recovery-lessons.md)分别排查；设备从 USB 整个消失时的处置也在该文档第 4 节。
- loader 看门狗：`a1c40aed` 起，显式进入 Fastboot 驻留后，只要内核未运行、资源已释放、无固件故障且 USB 端点可用，loader 持续刷新 Haven 虚拟看门狗；200 秒无主机命令已验证。其他非运行状态保留 180 秒主机静默期限（`HOST_SILENCE_SECONDS`，`xnuloader/loader_04_fault_payload_nvram.inc`）；运行中的内核自行刷新看门狗。复位目标仍由活动槽位与实际重试预算决定，见[驻留验证](../analysis/2026-11-11-multimedia-validation.md#16-显式-fastboot-驻留)。
- 返回 Android 使用开机菜单的「Boot Android」或空闲 loader 的 `oem android`。旧版 loader 切槽后停在 LK Fastboot 的恢复方法见 [SOP §2](device-boot-target-sop.md#2-五条切换路径)。
- `oem logwrite` 会覆盖 `boot_a` 开头，不能用于保存启动后的日志；真机调试使用 USB 日志。
- 桌面 wch 串口属于其他设备。手机 UART 为 GENI `0xa9c000`、`115200n8`，当前没有连接调试线，默认保持关闭。
- Android 整组 `pinmux-pins`／`pinconf-pins` 调试读取后曾发生重启。优先使用已保存的设备树和驱动定义，再决定定点读取；读取硬件调试文件前按实现检查副作用。

## 7. 四阶段验收

| 阶段 | 本轮需要取得的结果 |
|---|---|
| loader 已运行 | `getvar product` 返回 `xnuloader`，可读取 loader 日志 |
| 内核已运行 | 内核检查点返回或 USB 日志中出现内核初始化输出 |
| 系统卷已挂载并切根 | 日志先出现 `BSD root: md0`，随后确认 `/dev/ufs_darwin` 挂载、根目录切换和 launchd 缓存绑定成功 |
| SpringBoard 已显示 | SpringBoard 进程日志、帧缓冲截图和手机实际画面相互确认 |

图形交互验收同时检查 SpringBoard、backboardd、前台应用的 `userabort`／`usertrap` 与断言，并记录 SpringBoard／backboardd 的 PID，可用 `tools/k90auto/ui-health.py`（[k90auto 说明 §6](../../tools/k90auto/README.md#6-界面进程状态检查)）。原始日志可能含 NUL，检索使用文本模式。采集和软件恢复成功后，界面进程中止或重启时功能结果仍记为失败。

### 7.1 图像审阅与短暂异常

涉及渲染、显示或交互的批次，执行者必须用图像查看工具打开本轮截图，分别记录可见画面、像素探针、进程与日志结果。自动计数和图像规则用于筛选待查画面；实际图像审阅应覆盖下列场景，具体故障与进度见[图形待办](../backlog/graphics.md)。

- 桌面：先查看完整屏幕，再查看两个大组件的原尺寸区域，记录内容是否可读，以及白块／黑块遮挡、错误颜色、裁剪和残留。冷启动、解锁与返回桌面分别观察。
- 多任务：确认应用已显示，再上滑停留进入多任务，横滑查看卡片，最后返回应用。核对卡片内容、边缘、背景与激活后的界面；动作注入成功后仍需用截图确认实际进入的场景。
- 采样：由唯一 device 成员通过现有队列串行采集动作前、转场期间可取得的画面、动作结束及短暂稳定观察的截图。记录动作标识、请求和实际采集时刻、截图间隔、失败与缺样；缩略拼图用于定位，异常帧与相邻帧按原尺寸审阅。
- 短暂异常：截图未覆盖的转场阶段继续记为待验。未拍到既往报告的异常，记录「本次未捕获」及实际覆盖范围；随后调整触发动作、采样相位或有界采样密度，仍遵守每批最多 3 轮和单变量约束。
- 采集边界：先核对截图来源、尺寸、行距与颜色格式。帧缓冲读取覆盖到的显示阶段需按实现确认；物理面板扫描结果单独验收。出现画面与日志不一致，先确认截图的新旧、动作时序及读取位置。
- 截图一致性：[`oem screenshot`](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc) 在 `fb_flip=2` 运行期间通过 `running_live->scanout_pa` 读取当前在屏扫描缓冲并刷回缓存，退回或未开双缓冲时读取 `SCREEN.base`，随后分块上传，未创建冻结副本。动态更新期间仍可能跨刷新周期读取，需结合实际传输耗时核对，不能从请求频率推定有效帧率。
- 录屏：短暂异常可由 device 成员使用有界 `rec_secs`／`rec_start`／`rec_mb` 配置采集，并用 [`recording.py --frames`](../../hackios-xnu-kernel/tools/recording.py) 导出原始采样帧。30 fps 转码可能遗漏短帧；当前[录屏实现](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOMobileFramebuffer.cpp) 读取提交的 layer 0 surface，按 `rec_step` 降采样，需结合帧缓冲截图审阅，并记录内存占用与复制开销。
- 性能影响：采集截图与传输可能改变时序，视觉验证记录采样配置；性能对照保持同样的采样安排，耗时测量窗口中的额外采集截图单独说明。
- 结果：每项记录轮次与产物、实际场景、截图文件及异常区域、发生阶段和下一项定位步骤。无崩溃、探针通过或单张截图正常，只支持各自检查覆盖的范围；已有可见故障继续保留在待办中。

## 8. 外设开关（修改 kernel payload 的 cmdline）

桌面载荷默认启用 Wi-Fi、蓝牙、相机、GPU、调频、触摸、按键、电量计和数据卷写入。`--boot-args` 只写本轮要改的键，打包器为每项保留唯一取值。Wi-Fi 地址从 `K90_WIFI_MAC_FILE` 或本机 `hackios-xnu-kernel/fw-wifi/mac` 导入。缺少出厂地址或已启用外设所需的 Wi-Fi／蓝牙固件时，桌面打包停止。

首次准备 Wi-Fi 地址时，在原厂 Android 运行期间用已有导出脚本。蜂窝状态检查用 `--nas-read-only`，该参数选择独立客户端并关闭 WDS。日常配置不开启蜂窝数据。

```sh
python3 tools/release/assemble.py wifi-mac --serial "$ANDROID_SERIAL" -o hackios-xnu-kernel/fw-wifi/mac
```

- `touchscreen=2`：annibale Goodix 触摸。先查芯片身份、报告模式和有效触点，再验证用户滑动与点击的坐标及延迟。`ready` 日志和自动操作脚本的手势都不足以完成手指操作验收。`cycle.py` 另带 `touch_poll_us=4000`，每 4 ms 读一次。
- `buttons=1`：音量键与电源键，只读 PMIC，不写入（`annibale_buttons.c`）。音量上是 PMI GPIO slave 1 function `0x18d`，低有效带上拉；电源和音量下是 PMK8550 PON（KPDPWR／RESIN）。事件进 USB 日志的 `buttons:` 行和 `/dev/annibale-input`，`buttons_hv_steps=1..5` 分步诊断。验收依次查看 arbiter、通道表、TYPE/SUBTYPE、引脚状态和 `buttons:` 事件，再核对 iOS 行为。
- `battery=1`：读取 I²C 地址 `0x55` 的 BQ27Z561，经 GPIO52/53 传输并在采样后恢复引脚（`annibale_battery.c`）。检查电量、电压、温度及 `AnnibaleBattery` 发布结果；充电状态显示仍不准，见[默认参数与充电状态](../progress/2026-11-05-defaults-and-charging.md)，读法见[桌面交互案例](../analysis/2026-10-24-interactive-runtime.md) §4。
- 日常使用 `cpufreq=1`，支持按负载调频、空闲降档和触摸提升。CPU 达到 90 °C 后逐档限制，达到 95 °C 或整组无温度时请求最低档，低于 82 °C 后逐档恢复。`cpufreq=2` 只报告 CPU 档位，`cpufreq=3` 请求上限且保留热限制。详见[温控与调频设计](2026-12-20-thermal-clpc-design.md)。
- `fbwidth=1206 fbheight=2622 fbpitch=460`：桌面配置的 iPhone 17 画布，见[状态栏布局分析](../analysis/2026-11-02-status-bar-layout.md)。内核缺省是 1125×2436，需要支持 `fbpitch` 的内核；`fbpitch=0` 保留按宽度缩放的密度。
- `pcie=N`：Wi-Fi 卡（WCN7850）执行第 1～N 步，最多 10（`mhi_pcie.c` 文件头）。第 1～6 步是诊断读取，7～9 步启动卡上固件并与 WLFW 服务交换，第 10 步由 ath12k 驱动代替第 7～9 步。`cycle.py` 固定带 `pcie=10` 一组、`wifi=1` 和 `wifi_station=1`，见 [Wi-Fi 驱动记录](../progress/2026-11-01-wifi-ath12k-driver.md)。
- 手电（`annibale_torch.c`，需要内核 `4d6eee3` 及以后）：`torch_secs=3` 亮 3 秒后自动熄灭（驱动内最多 5 秒），`torch_ma=1..500` 调电流，默认 125；`torch=3` 提供 `/dev/annibale-torch` 给 iOS 的 AVFlashlight 与 mediaserverd，默认不设超时上限（由电池温度上限 45 °C 与 PMIC 实时故障保护守卫），`torch_max_s` 可选设为 1..3600 秒上限。驱动先验 TYPE/SUBTYPE 且无 fault 才写，每次写入都回读，遇到 fault 或超温拒绝点亮并返回错误。
- 内置扬声器：`annibale_speaker=0` 跳过 AudioReach 初始化、功放探测和冷校准。内置麦克风也无法使用，蓝牙和外接音频需单独确认。启动日志应出现 `built-in speaker disabled by annibale_speaker=0`。静默试验结束后，从日常载荷重新启动再交给用户。`--reuse` 会保留来源轮次的开关，恢复时应选择静默试验之前的载荷，并检查 AudioReach 启动及 `/dev/annibale-audio`。
- 震动（`annibale_haptic.c`，需要内核 `5847dd3` 及以后）：`hv_haptic=3` 起内核后直驱马达 30 ms，靠手感验收，没感觉时加 `haptic_amp=128`，仍没有就读 USB 日志的 `haptic:` 行；`hv_haptic=4` 让 iOS 触感反馈经 `/dev/annibale-haptic` 驱动马达，单次最长 1 秒，出现 fault 后停用。`hv_haptic=0` 禁用马达，运行态应不出现 `/dev/annibale-haptic`。
- 更早的内核用 Extended Register Write 写 PMIC，寄存器值不变，驱动在第一次读回不一致时停止，见[手电与震动实测](../progress/2026-10-26-torch-and-haptics.md)。手电筒已获用户确认，iOS 26 下的振动待验收。

## 9. 启动卷与内存窗口检查

在 `hackios-xnu-userland/userland/` 执行 `FLASHBOOT=1 FLASHBOOT_ONLY=1 CRYPTEXES=flash bash build.sh`，生成 `flashboot.apfs`。本轮产物为 4 MiB，包含 `stage0` 与挂载目录。`stage0` 挂载辅助盘并执行 `/annibale/sbin/init`，后者从 UFS 挂载系统卷并切换根目录。

- 启动卷上限为 64 MiB；完整 XNUP 容器上限为 `0x03700000` 字节（55 MiB），以未压缩长度校验。
- `getvar ramdisk-protocol` 应返回 `1`；`getvar ramdisk-state` 返回状态、已接收长度、总长度和窗口长度，三个长度均为十六进制。
- 自动流程先检查 loader idle 且启动卷常驻区为空，再按第 4 节顺序上传。若上次操作已分配不同大小的窗口，先复位清除该分配。
- 独立启动由 `mkstandalone.py --boot-image ...` 将启动卷写入 `rdimage` 条目，loader 校验布局后复制到常驻区。
- `ufs_native=1` 请求原生 UFS 读取；验收需记录实际读取方式、切根结果与可用内存，详见[根文件系统说明](../analysis/rootfs-strategy.md)。当前完整原版系统已通过真机切根与重启验证。
