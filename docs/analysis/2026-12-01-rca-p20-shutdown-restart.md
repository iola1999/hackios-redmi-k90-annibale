# P20 iOS 关机与重启后 loader 处理

适用 iOS 26.6.2（23G90）和 XNU 12377。2026-12-02 复核 p20r1 至 p20r9 的重启测试。关机未实测。

## 1. 结论

部分定因。p20r9 在卸载 `/dev` 时进入 `dounmount` 的预清理，`vflush` 调用前的枚举已返回，至外部停止前未见该调用返回。系统根卷持有底层块设备的一份 iocount，而同一卸载线程先处理该设备所在的 devfs。这两处依赖可以从源码和本轮顺序对齐。停顿时所处的 vnode 和等待函数仍缺线程栈或逐项日志。

## 2. 原始现象

p20r1 中 launchd 打印 `Will be calling reboot(2)`，之后 loader 没有报告系统发起重启。主机结束测试后取回控制权。此种返回不能验收菜单启动后的自动复位。

## 3. 已确认的执行位置

- p20r2 的阶段计时为 procshutdown 778 ms、sync 115 ms、首次 unmount 89 ms、termdext 0 ms。停顿出现在第二次 unmount。卸载日志先打印路径再调用 dounmount，单行 `unmount(0) /dev` 只标记开始。
- p20r3 的 APFS 探针记录了该轮所观测卷的 commit、detach 和卸载返回。此前出现的写入 EFAULT 缺少与本轮停顿的因果联系。
- p20r9 的 `kernel-12377-vfsp-p20r9/run/returned.log` 在开机后 528.345447 秒记录 `dounmount enter`，挂载点为 `/dev`，文件系统为 devfs。528.345458 秒记录 `preflush enter`，528.345567 秒记录 `vflush pre busy=5 devbusy=4 devfsbusy=5 termbusy=0 shown=5 iter=0`。后续记录未见该挂载点的 `preflush done` 或 `vfsunmount enter`。
- 这五项为 null、md0、ufs_darwin、console 及 devfs 根目录。四个设备的 `out` 均为 0。`vnode_iterate` 在执行回调时持有一个 iocount，四个设备的 `io` 读数依次为 1、1、2、1。ufs_darwin 另有一份 iocount，来源未知。iocount 计 vnode 的使用引用，不能据此计算实际块 I/O 的数量。

## 4. 系统根卷与 devfs 的卸载依赖

p20r9 的启动行给出 `rootdev=md0 root_apfs=ufs_darwin`。用户态 `flash_root` 先用 `mount("apfs", "/flash", MNT_RDONLY, devpath)` 挂载系统卷，再把它切为根目录。日志依次记录 `will preserve mountpoint across pivot: /dev` 和切根成功。该系统卷走的是路径挂载，初始 RAM 根盘走另一条入口。[启动挂载源码](../../hackios-xnu-userland/userland/src/boot/init_mount.inc)

路径挂载调用 `vnode_lookup`，成功后把返回的设备 vnode 存入 `am_devvp`，设置 `am_owns_devvp`。这份 iocount 跨越挂载期，`apfs_volume_close` 才执行配对的 `vnode_put`。OS 和 App 两个 Cryptex 也曾打开同一设备，r9 记录它们在 528.341611 秒前均已关闭，528.341714 秒 Preboot 卸载成功。此后仍挂载的系统根卷本身就需要一份设备引用。[APFS 路径挂载与关闭](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_mount.inc)

将 r9 前置快照逐项代入 XNU 12377 `bsd/vfs/vfs_subr.c` 的 `vflush` 条件，`vfflags=0x1b` 包含 SKIPSYSTEM、FORCECLOSE、SKIPSWAP、SKIPROOT。下表给出按快照预测的分支。程序实际进入分支时尚未留记录。

| 快照中的对象 | 扣除枚举引用后的 iocount | 按快照判断的处理 |
|---|---:|---|
| null、md0、console | 各 0 | 有非内核 usecount，三个设备走 `vclean(vp, 0)` |
| ufs_darwin | 1 | 标志未命中跳过条件，usecount 为零，进入 `vnode_reclaim_internal` |
| devfs 根目录 | 0 | VROOT 与 SKIPROOT 匹配，跳过 |

对 ufs_darwin，`vflush` 在 reclaim 之前还会自增一次 iocount。若执行到该节点且快照中的一份引用仍在，`vnode_drain` 的 `v_iocount > 1` 条件成立。r9 实际启动参数未设置 `-no_vnode_drain`，该分支没有定时返回。此时同一线程仍在 `dounmount("/dev")` 内，后续系统根卷的关闭无法通过这条调用链释放引用。这一依赖解释了为什么单查写队列会漏掉挂起条件。现有日志仍无法排除该线程先在另一个 vnode 或获取锁时停住。

## 5. 已排除的解释

p20r9 的停顿早于进入 devfs 的 `VFS_UNMOUNT` 回调。APFS 在其他阶段报告写错误仍值得单独排查。该错误不能解释本轮最后进入的挂载点和函数。

## 6. 后续判据

最小区分读数是 shutdown 线程的等待位置及所等 vnode。若等待在 ufs_darwin 的 `vnode_drain`，记录该 vnode 与仍挂载的系统根卷 `am_devvp` 是否为同一对象，并保留等待前的 iocount。若等待栈先落在其他 vnode 或挂载锁，按该栈继续查。

## 7. 引导链的验证边界

`GenericARMPE::haltRestart`、`loader_return_for` 与 loader 的 intent 识别构成源码上的请求传递链。本轮尚未执行到该段。菜单模式的复位、再次枚举与重新进入桌面仍待验证。实际关机后需要按键恢复，留待用户在场验证。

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
