# S1 退出前全量刷新根因排查（2026-12-01）

源码复核基线：内核 `8b7953f6`，XNU `12377.121.6`。

## 1. 结论

原部分脏 vnode 遗漏及错误丢失已修复。`b5r36` 通过多文件和 `MAP_SHARED` 原位覆写的退出刷新，见[系统待办 S1](../backlog/system.md#1-当前批次)。剩余验收针对非强制卸载失败后的挂载状态和重试，需按错误发生阶段分别判断。

## 2. 已验证范围

- `apfs_data_flush()` 遍历全部 vnode 并返回错误，见[退出刷新实现](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_write.inc#L657-L685)。
- `2b379e15` 的[写回重试测试](../../hackios-xnu-kernel/tools/tests/test-apfs-drain-retry.py)执行生产 drain。虚拟两秒超时后，部分映射、未完成写入和事务均保留；迟到写入完成后，下一次请求只提交一次。
- [卸载错误宿主测试](../../hackios-xnu-kernel/tools/tests/test-apfs-flush-errors.py#L303-L345)直接调用 `apfs_unmount`，验证最终提交错误返回后保留挂载私有数据。该测试替换了 `vfs_setflags`，未验证真实 `unmount(2)` 的预同步、`statfs` 的只读标志或重挂载读回。

## 3. 非强制卸载的三条错误路径

XNU 的 `dounmount` 对可写挂载先调用 `VFS_SYNC(MNT_WAIT)`，成功后才进入 vnode 清理和 `VFS_UNMOUNT`。预同步或卸载回调失败后，VFS 清除卸载状态并返回错误，不恢复旧的 `MNT_RDONLY` 值。APFS 的预同步调用[页刷新与提交](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_sync.inc#L155-L169)。

| 错误位置 | 挂载与事务状态 | 重试条件 |
|---|---|---|
| 预同步的写回 drain 返回 `ETIMEDOUT` | VFS 在进入 APFS 卸载回调前退出。挂载、写事务和未完成写入保留；此分支不设置 `MNT_RDONLY`。 | 迟到 I/O 完成后，下一次卸载可重新同步。新写的结果需实测，无统一的 `EROFS` 判据。 |
| 预同步的元数据 checkpoint 写入或刷新返回 `EIO` | 写事务回滚并标记为损坏，APFS 设置 `MNT_RDONLY`。VFS 保留挂载及只读标志；写事务尚未拆除。 | 再次卸载会跳过预同步，最终提交仍可能返回 `EIO` 并拆除写事务。不能预设第二次卸载成功。 |
| APFS 卸载回调中的最终提交返回错误 | `apfs_wmount_detach` 拆除写事务；非强制卸载保留挂载私有数据并返回该错误。最终 checkpoint 写入或刷新失败会设置 `MNT_RDONLY`，最终 drain 返回 `ETIMEDOUT` 则不设置该标志。 | 后续卸载跳过写事务拆除，仍需通过 vnode 清理。 |

在正常非强制卸载路径上，APFS 的 `vflush(mp, NULLVP, 0)` 成功返回后才进入 `apfs_wmount_detach`。vnode 回收会等待缓存 buffer，UBC 对象回收会等待正在进行的分页和 I/O 活动。已发出的文件写入在这些等待结束前执行 APFS 完成回调。

最终 drain 同时检查已发出写入计数 `wm_io` 和待提交映射计数 `wm_nmap`。即使 `wm_io` 已归零，若 `wm_nmap` 仍有残留，最终 drain 仍可返回 `ETIMEDOUT`。尚未在正常卸载中复现该映射残留。

只涉及原位数据写入、没有打开的元数据事务时，设备 `flush` 失败单独返回错误，并保留待刷新标记。该分支也不设置 `MNT_RDONLY`。见[提交与错误分支](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_write.inc#L318-L375)、[写事务拆除](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_write.inc#L621-L648)和[卸载错误处理](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_mount.inc#L447-L474)。

## 4. 剩余真机验收

仅在可丢弃的测试卷使用获准的故障控制，分别验证真实 drain 超时和元数据 checkpoint 介质错误。先记录错误出现在预同步还是最终提交，再核对以下结果：

- `unmount(2)` 返回的错误码和 `statfs` 显示的挂载状态；只读分支核对新写是否返回 `EROFS`，其余分支记录新写的实际结果。
- 旧文件能否读取，各次卸载返回值，以及重挂载后能读到哪个检查点的文件内容。
- 若进入最终 drain 超时，核对迟到完成回调及再次卸载的结果。

本轮仅做源码与既有宿主测试复核。真实卸载故障尚未验证。
