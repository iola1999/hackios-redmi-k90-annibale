# 真机引导目标切换 SOP（Android／LK／loader）

本文件给出 K90 上三种引导目标之间切换的固定命令与成功判据，耗时取自 2026-10-28 至 10-29 的实测。设备序列号通过环境变量 `ANDROID_SERIAL` 提供，loader 固定用 `xnuloader`；同一设备的命令串行执行。

槽位说明：HackiOS（`<hackios_slot>`）与 Android（`<android_slot>`）可位于 A／B 任一槽位。当前自动化脚本（`tools/k90auto/cycle.py`、`reboot-lk.py`、`recover-loader.py`）默认按「HackiOS 在 A 槽、Android 在 B 槽」编写（固定执行 `set_active a`，`recover-loader.py` 断言 Android `ro.boot.slot_suffix` 为 `_b`）；下文中具体 `a`／`b` 示例以此布局为例，Android 在 A 槽时对调 `a`／`b` 并同步调整脚本。

## 1. 先判当前身份

枚举只用 `fastboot devices`，不对尚未出现的序列号发 `fastboot -s xnuloader …`（原因见 §4 第 2 条）。

| 身份 | 判别命令 | 判别串 | 说明 |
|---|---|---|---|
| Android | `adb -s "${ANDROID_SERIAL}" get-state` | `device` | 进一步核 `getprop sys.boot_completed` 与 `getprop ro.boot.slot_suffix` |
| LK fastboot | `fastboot -s "${ANDROID_SERIAL}" getvar product` | `annibale`，且 `getvar is-userspace` 返回 `no` | 可返回 `current-slot`、`slot-*` 一组变量 |
| Android fastbootd | 同上 | `is-userspace` 返回 `yes` | 本项目的实验不走 fastbootd |
| 驻留 loader | `fastboot devices` | 出现 `xnuloader` | 再核对 `getvar result` 与 `getvar ramdisk-state` |

`getvar result`、`getvar build-id`、`getvar ramdisk-state` 三个变量只有 loader 返回，向 LK 查询会返回 `GetVar Variable not found`，据此判断 loader 是否已驻留。能返回这三个变量但状态异常时（例如 `result: hung-held`），loader 本身在运行，异常出在内核或运行状态。

新版 xnuloader 在启动 USB 前读取 UFS LUN 4 主 GPT 的表头和分区条目。它检查表头和条目 CRC、范围及 `boot_a`、`boot_b` 的唯一性与区间重叠。之后的 `getvar` 只读内存中的快照。loader 自己完成槽位同步后更新快照，失败时作废。

`slot-retry-count`、`slot-successful`、`slot-unbootable` 分别取自两项的 GPT 属性。`current-slot` 按活动标志和优先级判断。快照不可用时槽位查询返回 `FAIL`，优先级无法区分时 `current-slot` 也返回 `FAIL`。快照只覆盖 LUN 4 主表，不核验 LUN 0、备份 GPT、UFS Boot LUN 或当前运行镜像的来源。

旧版 loader 的重试数、成功位和不可引导位固定返回 `7`、`yes`、`no`。使用旧版、查询失败或读数与实际启动槽位冲突时，先在 LK 核对两槽。新版快照已通过宿主内存盘测试，真机与 LK 的对照仍待完成。见[W6E-2 引导记录](../analysis/annibale-uefi-build.md#6-w6e-2-临时引导后进入-android2026-12-27)。

## 2. 五条切换路径

| 起点 → 目标 | 命令 | 成功判据 | 实测耗时 |
|---|---|---|---|
| Android → LK | `adb -s "${ANDROID_SERIAL}" reboot bootloader` | `fastboot devices` 出现该序列号，`getvar product` 返回 `annibale` | 8～11 秒 |
| LK → Android | `fastboot -s "${ANDROID_SERIAL}" set_active <android_slot>`，再 `reboot` | USB 断开后重新枚举，`adb -s "${ANDROID_SERIAL}" get-state` 返回 `device`；`sys.boot_completed=1` | 15～19 秒 |
| LK → loader | `set_active <hackios_slot>`，再 `reboot` | `fastboot devices` 出现 `xnuloader`，`getvar result` 返回 `idle`，`getvar ramdisk-state` 返回 `idle 0 0 0` | 17 秒 |
| loader → LK | `python3 tools/k90auto/reboot-lk.py <新目录> --payload hackios-xnu-kernel/out/ios26-resume/reboot-lk-prepare/annibale-reboot-lk-prepare.bin --sha256 6b81e800ae789cf30adbaaa9c98768012e264c66a4e56110c6449cecf93fb7d7 --serial "${ANDROID_SERIAL}"` | 工具输出 `LK FASTBOOT verified on slot <a\|b>`，`result.json` 的 `lk_entered` 为真 | 8 秒 |
| loader 复位（PSCI） | `fastboot -s xnuloader reboot` | 先断开约 10 秒，再重新枚举为 `xnuloader`，`result` 返回 `idle`，`ramdisk-state` 返回 `idle 0 0 0` | 11 秒 |

- 在 LK 中使用 `set_active` 选择目标槽，再执行 `reboot`。LK 的 `set_active` 同步更新 GPT 活动槽和 UFS Boot LUN。
- 切到 `<hackios_slot>` 前先核对对侧 Android 槽位可用：`slot-successful:<android_slot>=yes`、`slot-unbootable:<android_slot>=no`。`reboot-lk.py --return-loader` 会自动检查这两个量（脚本默认 `b`），手工切槽时须自行核对。
- 从 loader 回 Android，使用开机菜单的「Boot Android」，或在 loader 处于空闲状态且常驻区为空后执行 `fastboot -s xnuloader oem android`。内核提交 `c755e776` 起，这两个入口共用切槽逻辑。loader 更新 LUN 4 和 LUN 0 的 GPT，再写入并回读目标 UFS Boot LUN。写入或校验失败时留在 loader Fastboot。
- 旧版 loader 切槽只更新 GPT。2026-11-20 真机复现活动槽已变为 B，LK 仍报告 `LoadImageAndAuth Fail`。已进入 LK 的设备可以用 `set_active b` 同步 Boot LUN，再 `reboot` 恢复 Android。修正版从 A 槽启动后以 `oem android` 通过验证，Android 启动完成且 UFS Boot LUN 为 2。
- 从运行中的 iOS 退回驻留 loader：除主机执行 `fastboot -s xnuloader oem stop` 外，也可在触摸屏五指同时按住 1.5 秒（`annibale_input.c` 的 `EXIT_FINGERS=5`、`EXIT_HOLD_MS=1500`），内核依次调用 `annibale_var_save_on_return()` 同步 `/private/var`、`annibale_wifi_stop()` 停止 Wi-Fi，再经 `loader_return_by_gesture()` 退回 `xnuloader`（`getvar result` 返回 `returned ...`）。内核 `3cf5f17f` 起，五指只在 USB 链路连着电脑时生效（DWC3 `DCTL.RUN_STOP` 置位且 `DSTS` 链路状态为 0），否则忽略；开机后再插的线不会建立链路，见[开机后插线无法连接](../analysis/2026-12-11-usb-hotplug-after-boot.md)。
- `reboot-lk.py` 的前置条件、记录文件与往返模式见 [k90auto 说明 §5](../../tools/k90auto/README.md#5-软件进入-lk-fastboot)。

表中的 `idle` 判据适用于等待主机载荷的调试镜像。内置 standalone 的日常镜像会自动启动 iOS，需要核对 `build-id`、`running 0 0`、启动卷实际长度和启动日志；2026-11-08 的镜像使用 4 MiB 启动卷。`run-auto.py` 和 `cycle.py` 只接受空闲且常驻区为空的 loader，更换正在运行的镜像按 §4 第 8 条先正常停止并保存日志。

## 3. 一次进 loader 的最短序列

从 Android 出发，原四条命令实测约 30 秒。下例假定 HackiOS 在 A、Android 在 B。按步骤执行，反向布局对调两槽。进入 LK 后先按 §1 确认设备和引导环境，再按 §6 记录槽位。确认 B 已成功启动且可引导，才能选择 A。

```sh
adb -s "${ANDROID_SERIAL}" reboot bootloader
fastboot -s "${ANDROID_SERIAL}" getvar current-slot
fastboot -s "${ANDROID_SERIAL}" set_active a
fastboot -s "${ANDROID_SERIAL}" reboot
```

随后用 `fastboot devices` 等 `xnuloader` 出现，再核 `result: idle` 与 `ramdisk-state: idle 0 0 0`。

## 4. 常见问题与注意事项（均为实测）

1. LK `fastboot boot <handoff payload>` 无法启动 loader。2026-10-28 两次实测命令均返回 `Booting OKAY`，之后 80 与 90 秒内 `xnuloader` 从未枚举，`result`／`build-id`／`ramdisk-state` 均返回 `GetVar Variable not found`。命令返回 OKAY 不能说明 loader 已驻留，判别只看 `fastboot devices` 与这三个变量。
   - LK 临时引导需要含 BootShim、FD、XNUP 和 DTB 的完整 loader 镜像。2026-10-31 的[临时引导记录](../progress/2026-10-31-boot-order-and-performance.md) §5 中，18 秒后 `xnuloader` 枚举，重试数未变。W6E-2 也保留了原有重试数，但 A 被标为不可引导，随后进入 B 槽 Android。临时引导没有刷写 `boot_a`，仍需检查两槽的可引导状态。
   - `tools/device-boot-once.py --image` 和 `tools/k90auto/recover-loader.py` 的 `LOADER_IMAGE` 共用 [lk_image.py](../../tools/k90auto/lk_image.py)。脚本在设备操作前检查 `ANDROID!`、头版本（1、3 或 4）、非零 `os_version`、各段边界和 gzip 前缀。v3、v4 还需匹配 [loader 专用标识](dual-boot-setup.md#5-刷入双启动-loader-与切换系统)。这些检查只覆盖头和段边界。完整构建步骤见[镜像装配](../analysis/annibale-uefi-build.md#3-装配-loader-镜像)。单次引导工具还会在设备查询前和下发前核对批准的 SHA-256。
   - 原始返回 `Booting OKAY` 或 USB 读失败后，都要以重新枚举、loader 身份和实际状态为准。核对 `build-id` 与本轮目标、`product`、`result` 和 `ramdisk-state`。意外进入对侧或槽位状态变化时，先保留 LK 与两块 GPT 的读数，核实驻留镜像，暂停后续下发。
2. 对未枚举的序列号发送 `fastboot -s xnuloader getvar …` 会挂住。该客户端进入 `< waiting for xnuloader>` 并可能成为后台作业，与其他 fastboot 客户端并发时会把 USB 命令通道阻塞。枚举一律用 `fastboot devices`。
3. LK 的 `reboot` 在目标槽被标为不可引导时无效。实测 `slot-unbootable:b=yes` 时 `reboot` 返回 `OKAY` 而设备仍停在 LK；`set_active b` 会清除这个标志（读回 `slot-unbootable:b=no`），`set_active a` 同样清除 A 槽。判断是否真的复位看 USB 是否断开：`ioreg` 250 毫秒采样能看到设备消失再重现，仅靠命令返回值判断不出来。
4. 早期 loader 的 `slot-retry-count:<hackios_slot>` 每执行一轮扣 2 次，约三轮后归 0，LK 随即把该槽标成不可引导并回退对侧 Android 槽位。该版本经 loader 启动 iOS 不写成功引导记录，`slot-successful:<hackios_slot>` 始终是 `no`，计数器持续递减，与 panic 无关。`set_active <hackios_slot>` 把计数重置为 7 并把 `slot-unbootable:<hackios_slot>` 清回 `no`。
   - 当前启动测试轮前由 [`cycle.py`](../../tools/k90auto/cycle.py) 的 `slot_preflight()` 读取重试次数，低于 3 时经 `reboot-lk.py` 和 `recover-loader.py` 进入 LK，执行 `set_active <hackios_slot>`（脚本默认 `a`）并读回 7；`round-run.py` 只在设备处于 LK 时读这个计数，低于 3 时重置。
   - 手工操作先读取实际重试次数，低于 3 时在 LK 执行 `set_active <hackios_slot>`，再核对活动槽、重试次数和不可引导位。指定临时镜像时检查点的执行条件见 §6。
5. 安卓侧点屏不能用 `input keyevent`。adb shell 缺 `INJECT_EVENTS`，会抛 `SecurityException`；用 `svc power stayon usb` 能把屏幕点亮。`screencap` 全黑先看 `mWakefulness` 与 `Display State`，两者都是 OFF 时黑屏来自休眠，与面板无关。
6. `reboot-lk.py` 的 `--payload` 必须是 prepare 载荷。误传轮次载荷时，工具 `stage` 后把内核重新启动了一次并停在 `hung-held`，报 `Probe return timed out; reboot not sent`；那次引导的日志是 `Process 1 exec of /sbin/launchd failed, errno 2`（历史启动路径缺少常驻系统盘）。
7. `boot_a` 分区尾部残留 `AVBf` 页脚且偏移 `0x022b9000` 的 `AVB0` 块被覆盖时，LK 执行 `set_active a && reboot` 会在第 1 次引导立即将 `boot_a` 标为 `unbootable` 并回退 B 槽 Android：
   - 高通 ABL（`LinuxLoader.efi`）的 `LoadImageAndAuthVB2`（`0x3a6d4`）调用 `avb_slot_verify`（`0x43af0`）与 `load_and_verify_vbmeta`（`0x44374`）校验链式分区 `"boot_a"`。
   - `boot_a` 分区总长 96 MiB（`0x06000000`），分区末尾 `0x05ffffc0` 处的 64 字节 `AVBf` 页脚指向 `vbmeta_offset = 0x022b9000`（34.72 MiB）、`vbmeta_size = 0x00000980`。
   - 曾写入过超过 `34.72 MiB` 的镜像（如 51.3 MiB 旧镜像）覆盖了 `0x022b9000` 处的 `"AVB0"` 魔数，而后续刷入 23 MiB 的 `boot-a-ios.img` 仅覆盖 `[0, 0x01700000)`，保留了 `0x022b9000` 的非 AVB 数据与 `0x05ffffc0` 的 `AVBf` 页脚。
   - `avb_vbmeta_image_verify`（`0x44744`）在 `0x022b9000` 未读到 `"AVB0"`，返回 `2`（`AVB_VBMETA_VERIFY_RESULT_INVALID_VBMETA_HEADER`）；在跳转表 `0x44758` 中，返回码 `4`（哈希不匹配）与 `5`（签名不匹配）在解锁状态下按 `allow_verification_error` 放行，而返回码 `2` 直接跳转 `0x44998` 打印 `"boot_a: Data does not look like a vbmeta image.\n"` 并无条件返回 `6`（`AVB_SLOT_VERIFY_RESULT_ERROR_INVALID_METADATA`）。
   - `LoadImageAndAuthVB2`（`0x3af3c`）仅放行位掩码 `0x39`（返回码 `{0, 3, 4, 5}`），遇到返回码 `6` 立即跳转 `0x3aa3c` 调用 `HandleActiveSlotUnbootable(0)`（`0x1cd34`），在第 1 次尝试即将 `boot_a` 置为 `unbootable=1`（`attrs=0x00b2000000000000`，`retries=6`）并切回 B 槽启动 Android。
   - `LoadImageAndAuthVB2`（`0x3be58`）在无 AVB 属性时还会检查本次实测的 v1 `boot.img` 头部偏移 `0x2c` 的 `os_version`，若为 `0` 则报 `"Boot image header OS version == 0 \n"` 拒绝启动；`reseal-loader-img.py` 必须向 `mkbootimg.py` 传入 `--os_version 15.0.0 --os_patch_level 2026-02`（写入 `0x1e0001a2`），且 `boot_a` 末尾 `0x05ffffc0` 的 `AVBf` 页脚必须指向有效的 `AVB0`。
   - 页脚指向的偏移随最后一次刷入的完整 96 MiB 镜像而变。2026-11-16 测试机的页脚指向 `0x0169a000`（上一个完整镜像的 vbmeta），刷入 24,373,248 字节的镜像覆盖了那里，LK 同样把 A 槽标为不可启动。
   - `reseal-loader-img.py` 现在用 AOSP `avbtool`（`hackios-xnu-kernel/prebuilt/avb/`）的 `add_hash_footer` 把输出补成 96 MiB，并写入镜像自己的 vbmeta 与页脚：`--partition_size 100663296 --partition_name boot --hash_algorithm sha256 --algorithm NONE`，盐值与 `--rollback_index 1769904000` 取自原厂 `boot_a`。刷入这样的镜像后不再依赖分区里残留的页脚；用其他工具封装的镜像按同样参数处理，记录见[持久化 NVRAM §7](../analysis/2026-11-16-persistent-nvram.md#7-改写测试机-gpt-与刷写-loader)。
8. 重刷运行中的 standalone 前，先执行一次 `fastboot -s xnuloader oem stop`，等待内核真实返回，并核对 `result`、次级核心停止与 UFS 控制器归还日志。返回后的原内核内存与常驻启动卷保持原状，保存日志后通过 `recover-loader.py` 的共享入口恢复，具体参数见[设备测试手册](device-test-playbook.md#6-故障定位与恢复)。旧 loader 的 standalone 入口会在内核运行期间误报 `idle`，旧 `oem recovery` 还会强制修改资源状态，不能据其返回值执行刷写；新 loader 已修正状态更新和资源检查。`oem log` 会覆盖 staging，完整内核日志须先取回。
9. standalone 将 4 MiB 启动卷嵌入 `rdimage`，由 `init` 挂载 UFS `darwin` 系统卷并切根；2026-11-08 临时启动已验证切根、Cryptex 挂载、数据盘恢复与锁屏显示，见[根文件系统说明](../analysis/rootfs-strategy.md)。封装自包含 `boot-a-ios.img` 必须使用 `mkstandalone.py` 生成的未压缩 `XNUP` 容器 `out/standalone-payload.bin`，直接传给 `reseal-loader-img.py`：
   - 第一步：`python3 hackios-xnu-kernel/xnuloader/mkstandalone.py -k hackios-xnu-kernel/out/xnu12377-st4.bin -r hackios-xnu-kernel/out/ios26-resume/bbmetal-device/root.apfs --boot-image hackios-xnu-userland/userland/flashboot.apfs -o hackios-xnu-kernel/out/standalone-payload.bin`（内部调用 `mkpayload.py` 将 `loader.efi`、`kernel`、`ramdisk`、`rdimage`、`cmdline` 打包为未压缩 `XNUP` 容器 `standalone-payload.bin`）。
   - 第二步：`python3 hackios-xnu-kernel/tools/reseal-loader-img.py hackios-xnu-kernel/out/handoff-loader-limit.img hackios-xnu-kernel/out/standalone-payload.bin -o hackios-xnu-kernel/out/boot-a-ios.img`（将 `BootShim + FD + standalone-payload.bin` 整体经 zlib level 9 压缩并封装为 `boot-a-ios.img`）。
   - 严禁将 `standalone-payload.bin.lz4` 直接传给 `reseal-loader-img.py`（头部为 `LZ4S`，非 `XNUP`），也严禁再用 `mkpayload.py` 把 `payload.lz4=` 二次包装进外层 `XNUP` 容器（`parse_payload()` 只解析顶层 `kernel` 与 `ramdisk` 条目，遇到 `payload.lz4` 条目会报 `no kernel in payload: entering Fastboot debug mode`）。
10. 菜单启动的内核返回后，loader 按返回原因处理（`3cf5f17f` 起）：没有电脑连着时直接复位回开机菜单；五指退回（`LOADER_INTENT_GESTURE`）停在 Fastboot 不限时，并持续刷新看门狗，由人长按电源键或主机命令重启；其余返回进入自动启动失败界面，由 `boot_fallback_check()` 在主机静默 120 秒后复位；其他非驻留状态的看门狗保留 180 秒主机静默限制。显式 `oem recovery`、手动 Fastboot 和 loader-only 入口使用驻留状态，取消自动 fallback；资源空闲且 USB 端点正常时持续刷新看门狗。启动内核、再次自动 fallback、资源保留或端点故障均按各自状态处理。旧 loader `06f259e1` 未完整实现显式驻留，静默后可能重启并运行 `boot_a`；新版的实现和真机验证范围见[多媒体验证结果](../analysis/2026-11-11-multimedia-validation.md)。
11. `tools/k90auto/package.py` 默认从 `hackios-xnu-userland/userland/` 读取用户态源码编译注入库，并基于 `hackios-xnu-userland/userland/root/` 打包 `root.apfs`。
12. `hackios-xnu-kernel/xnu26/build-macos.sh` 从 `XNU26_SRC` 读取实际构建树。未设置该变量时，优先使用 `xnu-src/xnu-12377.121.6`，该目录不存在才使用 `out/xnu12377-cmd`。脚本启动后自动将 `xnu/files/` 的变更同步到实际构建树，并更新被复制文件的时间戳；核对源码与产物时以本轮实际构建树为准。

## 5. 三种复位的差别

同一台设备上的「复位」有三种，清掉的状态不同。

### 5.1 PSCI 复位

- 命令：`fastboot -s xnuloader reboot`。annibale 上 loader 的 `reboot` 分支一律调用 `psci_reset_attempt()`（`xnuloader/loader_06_usb_entry.inc`），该调用返回时 `result` 记为 `reset-failed`。
- 判据：`fastboot devices` 先变空、随后重新列出 `xnuloader`，再读 `getvar result` 得 `idle`、`getvar ramdisk-state` 得 `idle 0 0 0`。`run-auto.py` 的 `reboot.json` 记 `off_seen: true`、`mode: loader`，实测断开到重新可用 16.9～17.8 秒。
- 适用：一轮跑完或内核停住后，把设备带回可再用的 loader。`run-auto.py` 每轮收尾做的就是这一种，复位后启动的是 HackiOS 所在槽位（`boot_<hackios_slot>`）里刷着的 loader。

### 5.2 宿主冷复位

- 命令：这台设备上没有主机侧命令能做到。`loader_06_usb_entry.inc` 的 `reboot` 分支在 annibale 上只有 PSCI 一条路径；要断电只能由人长按电源键强制关机再开机。
- 判据：未实测。
- 何时需要：内核在 `adreno8_quiesce()` 里打印 `adreno8: GPU probe requires host cold reset before reusing kernel memory` 后停在 `wfe` 循环（`xnu/files/bsd/dev/adreno8.c`，触发条件是 `adreno8_reset_required` 或 `adreno8_memory_retained()`）。这条打印表示 GMU 的 RPMh 投票或 GMU 内存没有收回，loader 不应把那段内存再分给下一个内核。实测 GPU 轮次的收尾日志末行都有这句，PSCI 复位后设备仍回到可用 loader，下一轮也能启动；PSCI 复位能否清干净 GPU 状态，没有功率计对照之前仍未确定。

### 5.3 走 LK 的整轮重启

- 命令：安卓侧 `adb reboot bootloader` → LK 侧 `fastboot -s "${ANDROID_SERIAL}" set_active <hackios_slot>` → `fastboot -s "${ANDROID_SERIAL}" reboot`（或 `fastboot boot <完整 loader 镜像>`）；从 loader 出发时先用 `tools/k90auto/reboot-lk.py` 进入 LK。
- 判据：LK 侧 `getvar product` 得 `annibale`、`current-slot` 与切换后一致；进入 loader 后 `result: idle` 加 `ramdisk-state: idle 0 0 0`；回到安卓后 `adb` 出现 `device`、`sys.boot_completed=1`。
- 实测耗时：安卓到 LK 8～11 秒、LK 到 loader 17 秒、loader 到 LK 8 秒、LK 到安卓 15～19 秒。
- 适用：恢复 HackiOS 所在槽位重试次数（§4 第 4 条），以及启动一个没有刷进 `boot_<hackios_slot>` 的 loader（§4 第 1 条）。`cycle.py` 的检查点就是这一种。

## 6. 连续启动测试轮

无人值守的硬约束见 [AGENTS.md](../../AGENTS.md) 第 5 节：启动测试轮与收尾均收敛到 `getvar product` 为 `xnuloader` 且 `getvar result` 为 `idle`，序列号必须能原样读出，HackiOS 所在槽位重试有预算，一个批次最多 3 轮。设备从 USB 整个消失的形态与处置见 [USB 恢复经验](../analysis/2026-10-25-usb-recovery-lessons.md) 第 4 节。

`cycle.py` 已把启动测试轮前后的收敛与核对写进脚本：

- 启动测试轮前由 `recover_loader()` 调用 `recover-loader.py`。恢复脚本保存运行态停止后的终态日志，按原状态选择复用空闲 loader 或重新引导。重新枚举后执行 `oem recovery`，最终要求精确列出一个 `xnuloader`、`product=xnuloader`、`result` 完整返回 `idle` 或 `idle 0 0`，且 `ramdisk-state=idle 0 0 <window>`。已确认 idle 的 loader 可清除尚未使用的常驻启动卷，随后重新核验。
- 配置 `LOADER_IMAGE` 或 `CYCLE_CHECKPOINT=1` 时需提供 `ANDROID_SERIAL`。若初始恢复已通过 LK 下发指定镜像并验证 loader 空闲，`cycle.py` 独立复核后跳过本次重复的 LK 检查点。初始恢复只找到原有空闲 loader 时仍执行检查点（§5.3）。两条路径都继续执行 §4 第 4 条的重试预算检查。
- 载荷、辅助盘、启动卷的身份由 `make-payload.py`、`run-auto.py` 按 `manifest.json` 的 SHA-256 核对，不符就拒跑。实际载荷参数固定包含 `rootdev=md0 root_apfs=ufs_darwin ufs=2 ufs_native=1`。上传顺序为 payload、`oem ramdisk`、启动卷；运行前核对接收长度与内存窗口。
- 轮次结束后再经 `ensure_loader_idle()` 收敛并核对 loader 状态，软件恢复失败以非零退出。

手工启动测试轮时，在 LK 侧读下面七项并记下，供后续核对。

```sh
fastboot -s "${ANDROID_SERIAL}" getvar current-slot
fastboot -s "${ANDROID_SERIAL}" getvar slot-retry-count:a
fastboot -s "${ANDROID_SERIAL}" getvar slot-retry-count:b
fastboot -s "${ANDROID_SERIAL}" getvar slot-successful:a
fastboot -s "${ANDROID_SERIAL}" getvar slot-successful:b
fastboot -s "${ANDROID_SERIAL}" getvar slot-unbootable:a
fastboot -s "${ANDROID_SERIAL}" getvar slot-unbootable:b
```

轮次中途发现设备身份与预期不符（例如 `adb devices` 变空、`fastboot devices` 列出 `xnuloader`，或槽位与启动测试轮时读到的不一致），立即停下并报告用户，不自行续跑；身份不符时继续发命令，后续读数无法归因。

轮次收尾停在 loader，不回到安卓。回到安卓只在两种情况下执行：用户需要使用手机，或接下来较长时间不测试。

## 7. 与其它文档的关系

操作命令、日志读取与故障恢复见[真机调试手册](device-test-playbook.md)；异常后的资源保留与 USB 恢复判断见[USB 恢复经验](../analysis/2026-10-25-usb-recovery-lessons.md)；`reboot-lk.py` 的用法见 [k90auto 说明](../../tools/k90auto/README.md)；轮次怎么跑见[k90auto 运行协议](k90auto-run-protocol.md)。
