# P20 iOS 关机与重启后 loader 处理

适用 iOS 26.6.2（23G90）和 XNU 12377。2026-12-02 复核 p20r1 至 p20r9，12 月 14 日用 `p20-native` 核对等待对象。关机未实测。

## 1. 结论

已修复 K90 普通 `reboot(0)` 卡在 `/dev` 卸载的问题。旧版 APFS 把设备路径查找取得的 iocount 一直保留到关卷。卸载线程在 `vnode_drain` 等待这份引用，无法继续关闭系统根卷。改用 usecount 后，USB 临时载荷完成两轮卸载，loader 收到重启请求。复现和复测见第 9、10 节。

## 2. 原始现象

p20r1 中 launchd 打印 `Will be calling reboot(2)`，之后 loader 没有报告系统发起重启。主机结束测试后取回控制权。此种返回不能验收菜单启动后的自动复位。

## 3. 已确认的执行位置

- p20r2 的阶段计时为 procshutdown 778 ms、sync 115 ms、首次 unmount 89 ms、termdext 0 ms。停顿出现在第二次 unmount。卸载日志先打印路径再调用 dounmount，单行 `unmount(0) /dev` 只标记开始。
- p20r3 的 APFS 探针记录了该轮所观测卷的 commit、detach 和卸载返回。此前出现的写入 EFAULT 缺少与本轮停顿的因果联系。
- p20r9 的 `kernel-12377-vfsp-p20r9/run/returned.log` 在开机后 528.345447 秒记录 `dounmount enter`，挂载点为 `/dev`，文件系统为 devfs。528.345458 秒记录 `preflush enter`，528.345567 秒记录 `vflush pre busy=5 devbusy=4 devfsbusy=5 termbusy=0 shown=5 iter=0`。后续记录未见该挂载点的 `preflush done` 或 `vfsunmount enter`。
- 这五项为 null、md0、ufs_darwin、console 及 devfs 根目录。四个设备的 `out` 均为 0。`vnode_iterate` 在执行回调时持有一个 iocount，四个设备的 `io` 读数依次为 1、1、2、1。ufs_darwin 另有一份 iocount。这个计数记录 vnode 的 I/O 引用，无法据此计算实际块 I/O 的数量。

## 4. 系统根卷与 devfs 的卸载依赖

p20r9 的启动行给出 `rootdev=md0 root_apfs=ufs_darwin`。用户态 `flash_root` 先用 `mount("apfs", "/flash", MNT_RDONLY, devpath)` 挂载系统卷，再把它切为根目录。日志依次记录 `will preserve mountpoint across pivot: /dev` 和切根成功。该系统卷走的是路径挂载，初始 RAM 根盘走另一条入口。[启动挂载源码](../../hackios-xnu-userland/userland/src/boot/init_mount.inc)

修复前，路径挂载调用 `vnode_lookup`，成功后把返回的设备 vnode 存入 `am_devvp`，设置 `am_owns_devvp`。这份 iocount 跨越挂载期，`apfs_volume_close` 才执行配对的 `vnode_put`。OS 和 App 两个 Cryptex 也曾打开同一设备，r9 记录它们在 528.341611 秒前均已关闭，528.341714 秒 Preboot 卸载成功。此后仍挂载的系统根卷本身就需要一份设备引用。

将 r9 前置快照逐项代入 XNU 12377 `bsd/vfs/vfs_subr.c` 的 `vflush` 条件，`vfflags=0x1b` 包含 SKIPSYSTEM、FORCECLOSE、SKIPSWAP、SKIPROOT。下表给出按快照预测的分支。程序实际进入分支时尚未留记录。

| 快照中的对象 | 扣除枚举引用后的 iocount | 按快照判断的处理 |
|---|---:|---|
| null、md0、console | 各 0 | 有非内核 usecount，三个设备走 `vclean(vp, 0)` |
| ufs_darwin | 1 | 标志未命中跳过条件，usecount 为零，进入 `vnode_reclaim_internal` |
| devfs 根目录 | 0 | VROOT 与 SKIPROOT 匹配，跳过 |

对 ufs_darwin，`vflush` 在 reclaim 之前还会自增一次 iocount。加上根卷持有的一份，`vnode_drain` 的 `v_iocount > 1` 条件成立。r9 实际启动参数未设置 `-no_vnode_drain`，该分支没有定时返回。此时同一线程仍在 `dounmount("/dev")` 内，后续系统根卷的关闭无法通过这条调用链释放引用。第 9 节记录了实际进入等待分支的设备和引用计数。

## 5. 已排除的解释

p20r9 的停顿早于进入 devfs 的 `VFS_UNMOUNT` 回调。APFS 在其他阶段报告写错误仍值得单独排查。该错误不能解释本轮最后进入的挂载点和函数。

## 6. 修复与验收条件

内核 `840f0631` 参照 XNU 12377 `bsd/vfs/vfs_syscalls.c` 中 `VFC_VFSLOCALARGS` 的设备引用管理，保留 APFS 自行解析挂载路径的入口。

- [路径挂载](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_mount.inc)和 [Cryptex 嫁接](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_graft.inc)各用 `vnode_ref` 保留一份 usecount，挂载完成即归还查找取得的 iocount。初始 RAM 根盘的设备仍由 VFS 管理。
- 读写和刷盘期间临时取得 iocount。关闭时先取得 iocount，再释放 usecount，保证 `spec_close` 能判断剩余用户。借用已有打开状态的卷只释放引用。
- [宿主回归](../../hackios-xnu-kernel/tools/tests/test-apfs-device-lifetime.py)在旧代码上因挂载完成后仍持有 iocount 而失败。修复后，路径挂载、共享设备、失败清理和 VFS 传入设备的用例均成功。

## 7. 引导链的验证边界

USB 临时载荷已经通过 `GenericARMPE::haltRestart` 和 `loader_return_for` 把重启请求交给 loader。[自动复位分支](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc)要求从菜单启动内置载荷且 `!pi.usb_mode`。菜单模式下自动复位、再次枚举和重新进入桌面仍待验证。实际关机后需要按键恢复，留待用户在场验证。

## 8. 启动轮次与资料

`docs/progress/evidence/k90auto/` 保存 p20r1 至 p20r9 的九份 cycle 记录；编号各有一次启动。r5 至 r8 算四次启动，均未形成有效的关机故障对照。

| 轮次 | 可复核的结果 |
|---|---|
| r1、r2 | x4f5 和 p20sp 内核分别观察正常退出流程和阶段耗时。 |
| r3、r4 | apfsp 与 devp 分别观察 APFS、devfs 回调。 |
| r5 | 默认 tour 没有执行重启触发步骤。 |
| r6 | `tour-xtrigger-reboot.log` 报 `No such file or directory`，退出 127。 |
| r7 | 已启动测试，`commands.jsonl` 中未见向设备发出运行 reboot_now 的命令。本轮不能细分为缺二进制或目标卷只读。 |
| r8 | `commands.jsonl` 可见多次向 `/annibale/bin` 取文件并执行的尝试。目标路径及命令调用方式均有问题，未取得成功触发的记录。 |
| r9 | 触发器在可写数据卷执行，取回到 `/dev` 预清理处的日志。 |

## 9. K90 普通重启实测（2026-12-14）

`kernel-12377-p20vid-p20-native` 由 v0.3.2 的 loader 从 USB 临时启动。诊断内核在 APFS 挂载、关卷和 `vnode_drain` 的等待分支记录 vnode 代号（`vid`）。辅助盘与 `p27-saved` 逐项比较，原有 755 项一致，仅增加调用 `sync()` 和 `reboot(0)` 的程序。没有触发还原任务。

本地 `issue10-1214/after-restart/returned-held.log` 记录了以下顺序。时间从这次内核启动起算，`vid` 只在本次运行内比较。

| 时间（秒） | 观测 |
|---|---|
| 挂载时 | 系统根卷设备 `2,34`，`vid=888475000`；Data 卷设备 `2,35`，`vid=888191960`。 |
| 65.448415 | launchd 记录 `Will be calling reboot(2) with flags: 0x0`。 |
| 65.609338 | `/private/var` 进入 Data 关卷路径，随后第一轮卸载结束。日志未报告最终提交失败。 |
| 65.756387～65.756542 | 两个 Cryptex 先后关闭，均使用系统卷设备。系统根卷仍挂载。 |
| 65.758769 | `unmount(0) /dev`。 |
| 65.758804 | `vnode_drain` 等待 `vid=888475000 dev=2,34 io=2 use=0 out=0`。其中一份 iocount 由 `vflush` 为回收临时取得。 |

请求发出后第 2 至 40 秒的七次采样都停在同一处，未见第二次卸载结束或 `MACH Reboot`。主机通过 `recover-loader.py` 保存终态，在复位后确认 loader 空闲、常驻区为空。原 v0.3.2 随后从 A 槽启动，挂载原数据卷，进入桌面并恢复 Wi-Fi。此次恢复由主机触发，原生重启仍失败。

## 10. 修复后复测（2026-12-14）

`kernel-12377-p20ref1-p20-check` 与第 9 节使用相同的启动卷、辅助盘和启动参数。内核换为 `12377-p20ref1`，撤下诊断日志。首次打开设置时自动化工具等待约 15 秒后报错，随后截图确认设置已打开，返回桌面后触发 `reboot(0)`。

| 内核时间（秒） | `issue10-1214/ref1-recovery/returned-held.log` 记录 |
|---|---|
| 125.687343 | launchd 调用 `reboot(2)`，参数为 0。 |
| 125.838478～125.971845 | 卸载 `/private/var`，第一轮卸载结束。未见 APFS 最终提交失败。 |
| 126.162017～126.163165 | 从 `unmount(0) /dev` 进入 `unmount(0) /`。 |
| 126.210534 | `vfs_unmountall(system) end`。 |
| 126.211895～126.211965 | `MACH Reboot` 和 `GenericARMPE::haltRestart(1)`。 |

loader 记录 `iOS asked to restart`，状态为 `returned-held`。主机取回日志并复位 loader，确认空闲且常驻区为空。

`kernel-12377-p20ref1-p20-clean` 沿用修复版内核，移除重启测试程序。辅助盘与 `p27-saved` 的 755 个条目逐项一致。原 Data 卷重新挂载，两个 Cryptex 嫁接成功，Wi-Fi 获得 IPv4 地址和默认路由。设置打开并返回桌面，两次采样的 SpringBoard、backboardd 和 cameracaptured 进程号一致。

## 11. 基带内存在停核前归还（2026-12-30）

### 11.1 中断栈上的互斥锁

临时辅助盘中图形库的模式错误导致 SpringBoard 多次退出，详见 [G58](2026-12-30-air-graphics-exits.md#4-k90-启动与绘制)。系统随后请求重启。`GenericARMPE::haltRestart(1)` 进入 `loader_return_for`，PSCI 把退出工作转给启动核。此时调用栈经过 `gic_irq_handler` 和 `psci_smp_stop_here`，已在中断上下文。基带的两次 `PAS_SHUTDOWN` 均成功，接着 `modem_dsm_unassign` 经 `ipa_ensure_tz_hdr_pages` 获取 `ipa_lock`，触发 `__lck_mtx_preemption_disabled_panic`。

内核 `904df85c` 的[退出入口](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c)在未发生 panic 且允许抢占时，先停基带，再结束 USB 服务。关机、重启和五指退回共用此入口。PSCI 交接后的[基带停机](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_modem_boot.inc)只收尾仍有效的固件状态。DSM 分配、启动失败回收与正常停机共用同一份 PAS 状态，尚未归还的区域保留至复位。

[基带回放](../../hackios-xnu-kernel/tools/tests/test-annibale-modem-ssr.py)在旧版的停核后归还路径触发断言。修正后 26 个宿主脚本成功，覆盖重启、断电请求、五指退回、部分归还失败及禁止抢占时的处理。[loader 返回测试](../../hackios-xnu-kernel/tools/tests/test-annibale-iris-return.py)覆盖 42 个场景，10 组移除保护的变体均被识别。

### 11.2 USB 临时启动与复位后重挂

K90 使用双路缩放，`modem=3 ipa_data=1 cpufreq_mhz=1800`，启动卷与辅助盘均取自 v0.3.13。内核 SHA-256 为 `bf0d1c5fd1445e7f110df5ce6a84a7b6cae0a7da38c275d25d971782eab26f9c`。正常调用 `reboot(0)` 一次，约 7.12 秒后 loader 返回 `returned-held`。

| 设备单调时间（秒） | 事件 |
| --- | --- |
| 284.971275 | launchd 调用 `reboot(2)`，参数为 0 |
| 285.150467～285.797694 | 卸载 Data、`/dev` 与根卷，`vfs_unmountall(system) end` |
| 285.800665～285.800751 | `MACH Reboot`、`GenericARMPE::haltRestart(1)` |
| 288.239327～288.243338 | 基带固件与设备树分别停机，两个返回码均为 0 |
| 288.283273 | `HYP_UNASSIGN` 两项成功，`mask=0`，随后进入 `return: gpu` |

本轮没有 panic。loader 同时记录了 `iOS asked to restart` 和 `KERNEL DEVICE SHUTDOWN FAILED: device 4`。后者在原版内核由主机结束运行时也出现。[IPA 判据](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ipa_data.inc)在 IPA 启动供电后保留该标志，即使基带共享区均已归还，也要求复位后才能复用设备内存。

复位后已核对 loader 空闲且常驻区为空。后续 USB 临时启动重挂原 Data 卷和两个 Cryptex，临时程序已清除，桌面与 Wi-Fi 正常。菜单启动后的自动重启、实际断电与按键恢复仍需独立验收。

本地记录位于 `docs/progress/evidence/k90auto/audit-1230/`。故障栈见 `reuse-db30-dual-g58-1800/shutdown-stack.json`，复测见 `reuse-db30-dual-p20-intent-1800/assess/return/returned-held.log` 和 `summary.json`，复位后见 `reuse-db30-dual-bootwait-1800/assess/p20-remount.json`，宿主日志见 `p20/`。
