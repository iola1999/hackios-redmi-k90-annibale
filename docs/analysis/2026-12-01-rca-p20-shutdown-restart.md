# P20 iOS 关机与重启后 loader 处理

适用 iOS 26.6.2（23G90）和 XNU 12377。2026-12-02 复核 p20r1 至 p20r9 的重启测试。关机未实测。

## 1. 结论

部分定因。p20r9 在卸载 `/dev` 时进入 `dounmount` 的预清理，`vflush` 调用前的枚举已返回，至外部停止前未见该调用返回。现有日志只能把停顿定位到这段调用，具体 vnode、等待函数及引用持有者待查。

## 2. 原始现象

p20r1 中 launchd 打印 `Will be calling reboot(2)`，之后 loader 没有报告系统发起重启。主机结束测试后取回控制权。此种返回不能验收菜单启动后的自动复位。

## 3. 已确认的执行位置

- p20r2 的阶段计时为 procshutdown 778 ms、sync 115 ms、首次 unmount 89 ms、termdext 0 ms。停顿出现在第二次 unmount。卸载日志先打印路径再调用 dounmount，单行 `unmount(0) /dev` 只标记开始。
- p20r3 的 APFS 探针记录了该轮所观测卷的 commit、detach 和卸载返回。此前出现的写入 EFAULT 缺少与本轮停顿的因果联系。
- p20r9 的 `kernel-12377-vfsp-p20r9/run/returned.log` 在开机后 528.345447 秒记录 `dounmount enter`，挂载点为 `/dev`，文件系统为 devfs。528.345458 秒记录 `preflush enter`，528.345567 秒记录 `vflush pre busy=5 devbusy=4 devfsbusy=5 termbusy=0 shown=5 iter=0`。后续记录未见该挂载点的 `preflush done` 或 `vfsunmount enter`。
- 这五项为 null、md0、ufs_darwin、console 及 devfs 根目录。四个设备的 `out` 均为 0。`vnode_iterate` 在执行回调时持有一个 iocount，四个设备的 `io` 读数依次为 1、1、2、1。ufs_darwin 另有一份 iocount，来源未知。iocount 计 vnode 的使用引用，不能据此计算实际块 I/O 的数量。

## 4. 待验证的解释

`bsd/vfs/vfs_subr.c` 的 `vflush` 会先筛除可跳过的 vnode。对没有普通使用引用的节点，代码进入 `vnode_reclaim_internal`，其中调用 `vnode_drain`。对仍有普通使用引用的强制关闭设备，代码调用 `vclean(vp, 0)`。这两个调用位置不同。p20r9 在前置快照中看到 ufs_darwin 的 `use=0`，但快照未记录它进入上述任一分支时的状态。

移植 APFS 的 apfs_open_device 为经路径挂载的卷保留 vnode_lookup 返回的 iocount，apfs_volume_close 在 am_owns_devvp 成立时释放它。该机制为 ufs_darwin 多出的一份引用提供了一种可检查的来源；本轮未观测到引用的取得者和释放顺序。

## 5. 已排除的解释

p20r9 的停顿早于进入 devfs 的 `VFS_UNMOUNT` 回调。APFS 在其他阶段报告写错误仍值得单独排查。该错误不能解释本轮最后进入的挂载点和函数。

## 6. 后续判据

如需进一步区分，在隔离探针中记录进入各分支的 vnode 身份和函数返回点，或取得 shutdown 线程的等待栈。只有捕获到具体等待及持有方后才能选择修复位置。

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
