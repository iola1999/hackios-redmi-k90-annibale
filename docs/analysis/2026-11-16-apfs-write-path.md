# 可写 APFS：事务引擎与 VFS 接入（2026-11-16）

适用范围：`hackios-xnu-kernel`（`k90-port`）的 [bsd/miscfs/apfs](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/) 与 `hackios-xnu-userland`（`k90-port`）的 [tools/apfs](../../hackios-xnu-userland/tools/apfs/)，随本文同批提交。主机测试见第 6 节；2026-11-16 测试机已迁移到 APFS 并上机验证，结果见第 8 节。init 按 `darwin_var` 的格式选择挂载方式，分区转为 APFS 之前 `/private/var` 仍是 `ANNFS001`（ramfs）。

## 1. 结论

- 写入引擎已重写为单个打开事务加检查点提交。B-tree 支持多层分裂与合并，空间管理器支持多个 chunk，卷与容器两级对象映射和检查点环都随提交推进。旧的 `apfs_txn.inc`、`apfs_txn_btree.inc`、`apfs_write_ops*.inc` 已删除。
- 内核 VFS 已接到新引擎。文件内容走 UBC 与 cluster 层（`vnop_blockmap`、`vnop_strategy`），与 ramfs 对齐的接口均已实现，详见第 5 节。
- 挂载时未带 `MNT_RDONLY` 且卷可写即为可写挂载，boot-arg `apfs_rw=0` 强制只读。系统卷、cryptex 与 `/annibale` 都以 `MNT_RDONLY` 挂载，行为不变。
- APFS 挂载开启扩展安全：ACL 存在 `com.apple.system.Security` 扩展属性里，由 VFS 读写和检查，与 iOS 相同。容器目录的权限位是 000，访问靠 ACL。
- `darwin_var` 块 0 是 APFS 容器超级块时，init 把 Data 卷挂到 `/private/var`，否则挂 ramfs。`tools/apfs/annfs-to-apfs.py` 把现有的 `ANNFS001` 分区原地转为 APFS，容器比分区小 32 MiB，末尾这一段之后拆为 `darwin_nvram`（第 7 节）。真机验收见第 8 节。

## 2. 事务模型

引擎代码在 `apfs_wbt.inc`（B-tree）、`apfs_wspace.inc`（空间管理器）、`apfs_wtx.inc`（事务与提交）、`apfs_wfs.inc`（文件系统记录）、`apfs_wops.inc`、`apfs_wxattr.inc`、`apfs_wclone.inc`（操作），模型说明在 `apfs_wtx.h`。

- 同一时刻只有一个打开的事务。改动过的元数据块留在内存覆盖层（overlay），读路径 `nx_block` 先查覆盖层，所以同一事务内的读能看到未提交的改动。
- 每个操作先完成查找、检查和空间预留，第一次修改之后的失败（设备错误或内存耗尽）会作废整个事务，挂载转为只读，上一个检查点保持有效。
- 提交顺序：等已映射的数据写完成（第 4 节），写出全部新元数据块、检查点映射和临时对象，刷盘，写容器超级块，再刷盘，最后更新块 0 的副本。刷盘通过 `DKIOCSYNCHRONIZECACHE`。
- 数据块在把它们移出文件的那次提交之后才释放（`wsp_free_later`），同一事务内分配又释放的元数据块立即回收。
- 分配出去的块会从元数据缓存中清掉（`wsp_taken`），见第 6 节的问题 2。

## 3. 提交时机

- 第一次改动后约 1 秒（`APFS_WCOMMIT_MS`）。定时提交先把上次提交后写过的文件的脏页推到设备（`apfs_wpush`），再提交。
- 事务中脏元数据块超过 4096 块时，在当前操作末尾立即提交。在 `vnop_blockmap` 里超过时改由定时提交线程立即执行，因为这次映射要等 blockmap 返回后才会发出。
- `fsync(2)`（该文件有未提交改动时）、`F_FULLFSYNC`、`F_BARRIERFSYNC`、`IO_SYNC` 写、`sync(2)` 和卸载时提交。`F_FULLFSYNC` 在没有未提交改动时只刷盘。`fsync` 和 `IO_SYNC` 写拿到卷写锁时，如果等锁期间别的提交已经包含了这个文件的改动，就不再提交。
- 断电时可能丢失的范围：最后约 1 秒内未经 fsync 的改动。独占数据块的原地覆盖不经过检查点，断电时这些块可能是新旧混合内容；元数据始终停在某个完整的检查点。

## 4. 数据路径与写入顺序

- 可写挂载上未压缩的普通文件用 `cluster_read`、`cluster_write`、`cluster_pagein`、`cluster_pageout`。压缩文件保留原读路径，写入和截断返回 `EPERM`。
- `vnop_blockmap` 在写映射时给空洞和共享块分配新块，独占块可以原地写。每个写映射都登记到 `wm_map`，`vnop_strategy` 发出对应缓冲区时扣除，并给缓冲区装上完成回调计入 `wm_io`。
- 提交先等 `wm_map` 清空，再等 `wm_io` 归零。`cluster_io` 可能只发出一个映射的一部分（例如截到页边界），剩余部分要等它下一次调用 `vnop_blockmap` 才发出，所以映射在 20 ms（`APFS_WDRAIN_HELD_MS`）内没有全部发出时，提交放开卷写锁，等到全部发出再取回锁。已发出的写不需要锁就能完成，等 `wm_io` 时持锁。检查点在持锁、映射全部发出且写全部完成后写出，不会指向内容还没写到设备的块。
- 等待上限 2 秒（`APFS_WDRAIN_MS`）。超时说明有映射被 cluster 层放弃，这些页仍是脏页，之后会重新映射；内核打印未发出的映射（文件号、文件内偏移、块数，最多 4 个）后继续提交。
- `vnop_blockmap` 先登记映射，再标记事务有改动，事务满时也不在 blockmap 里提交。
- 写入扩展文件时先在元数据中把长度设好（新增部分为空洞），数据页在推出时才分配块，提交早于数据推出时，崩溃后新增部分读作零。
- 用新文件替换旧文件的 `rename` 先推出源文件的脏页，提交在这些写完成后才进行。
- 延迟分配的空间检查：可用块少于本次写入块数加 16384 块（64 MiB，`APFS_WSPARE_BLOCKS`）时 `write(2)` 返回 `ENOSPC`。

## 5. 与 ramfs 对齐的接口

| 接口 | 实现 |
|---|---|
| `create`、`mkdir`、`mknod`（套接字、FIFO、字符和块设备）、`symlink`、`link` | `apfs_vnops_dir.inc`，创建后清掉目录的否定名称缓存 |
| `remove`、`rmdir` | 文件仍被打开时移入私有目录成为孤儿，`vnop_inactive` 回收；挂载时回收崩溃留下的孤儿 |
| `rename`、`renamex`（`RENAME_SWAP`、`RENAME_EXCL`） | 被替换的目标仍被打开时同样成为孤儿 |
| `setattr`、`setxattr`、`removexattr` | 超过 3804 字节的扩展属性存为独立数据流，上限 1 MiB |
| `clonefile` | 复制文件、符号链接和目录树，按物理 extent 共享数据，见第 5.2 节 |
| `FSIOC_CAS_BSDFLAGS` | 设置 `UF_TRACKED` 时分配文档 ID，`getattr` 返回 `va_document_id` |
| APFS fsctl `'J' 2`、`68`、`72`、`74` | 目录统计与可清除标记只应答；同步根标记存为 inode 内部标志 `APFS_INODE_IS_SYNC_ROOT` |
| `statfs` | 容器总量为 `darwin` 分区与 `darwin_var` 容器之和，可用量为数据容器的空闲块；无可写数据卷时沿用 ramfs 的数值 |

可写挂载的统计读 `sysctl kern.apfs_wstats`：提交次数、写出块数与耗时、提交失败次数、等待超时次数和空闲块数。

### 5.1 克隆大文件时其他进程的等待

12 月 24 日的测试机上，`bluetoothd` 在 14:43～15:18 中止 5 次、21:46 中止 1 次，签名都是 `BT XPC Timeout`。它的看门狗连续 3 次发现同一个 XPC 请求没有处理完，就写一份全系统线程快照再中止进程。取回 6 份快照后得到：

- 6 份里 `bluetoothd` 的请求线程都停在 `guarded_pwrite_np`，由 `LeDeviceCache` 写 SQLite 数据库触发。
- 同一次开机的 5 份快照等待的是同一个内核对象，另有 `launchd`、`logd`、`cfprefsd`、`searchd` 等 8～18 个线程在等它，对应数据卷的锁。
- 下午 5 份快照里，占用处理器的是 `TrollStore` 或「文件」的 `clonefileat`，单个线程已在内核里运行 11～17 秒。
- 21:44 的快照里是 `STExtractionService`，累计 764 秒内核时间。它的原因是按偏移查找文件位置时每次从头数，已在内核 `7e4c7dcd` 修复。

该问题按 [S35](../backlog/system.md#1-当前批次) 跟踪。以上快照来自改动前的内核。

### 5.2 共享 extent 和写时复制（2026-12-26）

[克隆操作](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_wclone.inc)在卷写锁内创建独立的 inode 和数据流。普通文件和外置扩展属性共用原来的物理块，内嵌属性随元数据复制。大文件克隆的工作量取决于 extent 和属性数量。克隆前仍须写出源文件脏页，目录克隆会检查整个卷的脏页。

- [物理引用树](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_wref.inc)沿用 APFS 的物理 extent 记录。克隆增加引用，截断、删除和替换只减少涉及范围的引用。计数归零的块才进入待回收列表。空洞保持稀疏。
- 一条文件 extent 可以覆盖多段不同计数的物理块。写映射按引用边界分段，只分离本次改写的共享块。非整块写保留首尾未覆盖的字节。释放共享引用后，还要检查最近一次已提交的物理引用和原属数据流，防止断电后旧文件读到新副本的内容。
- [写入顺序](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_write.inc)要求克隆前已映射的写入全部完成。映射表满时先等空位，超时保留原有映射。底层写入失败或只写入部分数据时，提交前丢弃失败事务并将卷转为只读。

**回退风险。** 旧内核写已分配块时直接覆盖，删除时直接回收。含共享块的 Data 卷交给旧内核写入会损坏其他副本。升级前应保留可恢复的数据卷备份，并核对常驻内核、临时引导和恢复环境。回退到旧内核前须先恢复未建立共享块的备份。

本轮只在宿主隔离镜像上写入共享块。真机验收条件见 [S35](../backlog/system.md#1-当前批次)。

| 检查 | 结果 |
|---|---|
| 184,773,228 字节和 2,152,726,528 字节文件 | 从镜像重读，源和克隆的物理映射逐项相同。大文件局部改写、截断、删除后通过 `apfsck` |
| 12 MiB 文件，建卷指定 `--slack 650` | 同一镜像的旧引擎返回 `ENOSPC`，新引擎克隆成功。克隆、局部改写和删除源文件后分别通过 macOS `fsck_apfs -n` |
| [共享块测试](../../hackios-xnu-userland/tools/apfs/test_wfs_clone.py) | 三份文件共享、局部覆盖、资源分支、跨叶节点的引用计数和最终释放均通过。克隆与删除源文件分属两个事务或在同一事务完成时，各检查 10 个模拟断电点 |
| [随机操作](../../hackios-xnu-userland/tools/apfs/test_wfs_random.py) | `--seed 271 --rounds 16 --ops 420` 通过，第一轮覆盖 507 个写入边界。另用 ASan 和 UBSan 运行 30 组，每组 600 次操作，未报告错误 |

### 5.3 S35 与旧内核的兼容性不变量及防混挂约束（2026-12-27）

**兼容性不变量。** 一旦 `darwin_var` 的 Data 卷在 S35 内核（`175179f7` 及之后）下通过 `clonefile` 建立任何引用计数 `refs >= 2` 的物理共享 extent，就严禁再由 S35 之前的旧内核（如 `v0.3.5`／`7e4c7dcd` 及更早版本）以可写方式挂载。旧内核的 `we_release()` 在删除或截断任一副本时无条件删除对应 `extentref` 记录并将物理块归还空间管理器，忽略 `refs >= 2`，导致幸存副本缺失 `extentref` 且对应块在位图中被标为空闲。后续新分配的元数据节点或文件会复用这些块，引发文件与元数据重叠及跨文件交叉引用；S35 内核随后在 `wpe_change()` 查不到 `extentref` 时按设计返回 `EIO (5)` 并作废当前事务，阻止进一步写入。

**事故复盘与修复记录。** 2026-12-27 测试机因 `boot_a` 仍驻留旧版 `v0.3.5`（`7e4c7dcd`）误启约 45 秒，对含 240 条共享 extent 的 Data 卷造成 17 个 Spotlight 索引文件（`index.spotlightV2/*`）产生 795 块 `extentref` 缺失、784 块位图标空、12 处文件与元数据块重叠（4 块 `fs_tree`、1 块 `vol_omap_tree`、7 块 `extentref_tree`）及 366 块跨文件重叠；S35 内核于事务 `9026885` 返回 `EIO (5)` 拦截了后续写入，UFS 层无硬件错误（`OCS 0`）。

离线只读提取全部元数据并逐块核查属主后，单次 S35 CoW 事务仅移除上述 17 个可重建 Spotlight 文件（6 个后分配合法属主文件、239 条 S35 共享 extent 与全部用户数据完整保留），同时清理 `inode 1134365` 缺失 `doc_id` 的旧 `UF_TRACKED` 标志并校准文件计数。修改经三阶段 `fsync` 写回（先写 160 块数据与树块，再写 2 块 `xp_desc`，最后写块 0，共 163 块／652 KiB；写回前先保存逐块原值回滚备份），重拉实机 UFS 元数据后通过 macOS `/sbin/fsck_apfs -n -s`（退出码 `0`，0 错误／0 警告）、`apfsck -cw`（退出码 `0`）与全树深度审计。

**防混挂与恢复操作约束。**

- 启用 S35 共享 extent 或完成修复后再次启动 iOS 之前，必须同步将设备上所有可启动介质（包括 `boot_a` 常驻内核与 loader、临时引导载荷及恢复镜像）更新为 S35 及以上内核，消除旧内核可写挂载 `darwin_var` 的入口。
- 确需回退至旧内核排查时，只能加 `apfs_rw=0` 只读挂载，或先从不含共享 extent 的 Data 卷备份完整恢复后再可写挂载。
- 离线修复稀疏元数据镜像时，不得直接运行 macOS `fsck_apfs -y`：存在文件与元数据块重叠时，`fsck_apfs` 会将邻近正常文件的连续物理区段合并判为过度分配并清除位图，随后在重叠修复阶段尝试重定位未提取的稀疏零数据块。正确流程是先比对 `fs_tree`、`extentref_tree` 与空间管理器位图确认逐块属主，只摘除受损可重建对象，再保存回滚备份并按「非描述环块 -> `xp_desc` -> 块 0」三阶段 `fsync` 写回及只读重拉复检。
- 内核已在 `apfs_wref.inc` 与 `apfs_wspace.inc`（`5c932a39`）补充致命 `EIO` 路径日志，若再次出现 `apfs_wtx_poison(..., 5)` 可直接从串口日志读取出错的物理块号与原因。

## 6. 主机验证

| 测试 | 结果 |
|---|---|
| `tools/apfs/write-tests.sh` | 92 项通过 |
| `test_wfs_random.py` 默认 8 轮 × 300 次操作，含断电测试 | 通过；每次设备写之后断电，`apfsck -w` 都读到一个完整检查点 |
| `test_wfs_random.py --rounds 30 --no-crash` | 通过 |
| `test_wfs_random.py --big --ops 2500`（文件系统树多层、对象映射多层） | 通过 |
| ASan 与 UBSan 构建下的随机测试和写入测试 | 通过 |
| 内核 `xnu26/build-macos.sh` | 编译通过，APFS 目录下无新增错误 |
| `tools/apfs/test_annfs.py`：随机 `ANNFS001` 分区转换，含硬链接、稀疏页、超长扩展属性、文档 ID 和落在末尾 32 MiB 的数据页 | 20 轮 × 140 个对象通过；每轮写回前 512 MiB 后 `apfsck -cw` 无错误，`apfs.py` 读出的每个对象与模型一致 |
| `test_annfs.py --objects 20000`（文件系统树多层，转换中途多次提交） | 2 轮通过 |
| ASan 与 UBSan 构建下的 `test_annfs.py` | 通过 |
| 真机 `darwin_var` 备份（70,784 个对象、358 个硬链接、13,374 个扩展属性）在主机上转换 | 1.4 秒完成，`apfsck -cw` 无错误；与迁移前在 iOS 下记录的文件清单比对元数据，45,941 个文件中 45,621 个一致，其余是记录清单之后仍在变化的日志和数据库文件 |
| `annfs-to-apfs.py` 在模拟的 adb 上执行转换、重复执行、`--rollback` 与 `--format` | 转换后逐项比对一致，`apfsck -cw` 无错误；重复执行不改动分区；回退后分区与原分区逐字节相同 |

11 月 24 日用当前写入引擎在临时镜像上重跑 8 组随机操作。第一组在 302 个设备写入边界逐个停止，每次重新打开后均匹配一个已提交状态，`apfsck -w` 检查通过。主机驱动用 `pwrite` 写普通文件、用 `fsync` 刷盘；该测试覆盖事务写入顺序，UFS 控制器的掉电行为另见第 8 节。

另测 `rename` 替换已有文件：先分别提交 65,601 字节的旧目标、131,137 字节的新文件，再重命名并提交。在 10 个写入停止条件下重新打开镜像，8 次读到完整旧目标并保留新文件原名，2 次读到完整新目标且新文件原名消失。逐字节比对与 `apfsck` 均通过。该结果适用于重命名替换；已有文件原地覆写的数据块仍有第 3 节所述边界。

同一替换事务还在两次设备刷盘处分别模拟 `EIO`。第一次刷盘失败后没有发布新检查点，重新打开时保留旧目标。第二次刷盘失败后，主机文件中已经可以读到新检查点，调用方仍收到错误。两种情况下 `apfsck -w` 均通过。

可写 APFS 的 `fsync`、`F_FULLFSYNC` 和 `F_BARRIERFSYNC` 现在先检查 `ubc_msync` 的返回值。页写出失败就返回原错误；成功后继续原有提交或刷盘流程。[VFS 同步回归](../../hackios-xnu-kernel/tools/tests/test-apfs-fsync.py) 在宿主模拟 `EIO` 和 `ENOSPC`，检查三个入口的返回值及后续调用次数。真机 `kernel-12377-s21-fsync-fsync1` 分别通过三个入口同步 131,137 字节，关闭文件后重新打开，三次均逐字节读回成功。

随机测试按模型逐项比对目录树、内容、扩展属性、链接数与设备号，并对每轮结果运行 `apfsck`。主机上的 apfsck 由 [build-apfsck.sh](../../hackios-xnu-userland/tools/apfs/build-apfsck.sh) 构建：固定 apfsprogs 版本，应用 `apfsprogs-host.patch`（macOS 上用 `pread` 代替 `mmap`，接受 iOS 使用的保护类 7）。测试和真机备份的转换查出并修复了下面三个问题。

1. `wr_next` 读取下一条记录时按 4096 字节容量往调用方的 64 字节缓冲区拷值，记录值较长时越界写栈（ASan 报 `stack-buffer-overflow`）。改为由调用方传入缓冲区容量。
2. 提交后释放的元数据块在下一个事务里被分配为数据块（如扩展属性数据流），元数据缓存中仍有旧内容，经 `apfs_read_stream` 读到旧数据。改为分配时清掉这些块的缓存条目。
3. B 树节点分裂时按顺序装满前面的节点，乱序插入时反复分裂会留下大量半空节点。转换真机备份时文件系统树长到 8 层，第 16 个事务返回 `EFBIG`。改为分裂时把记录按大小平均分到同样数量的节点（`wn_even`），同一份备份转换后文件系统树 3 层，每个节点约 30 条记录（原来 4～5 条）。

## 7. 分区末尾与迁移

迁移时 APFS 容器比 `darwin_var` 小 32 MiB，末尾这 32 MiB 不属于容器。2026-11-16 起这一段拆成独立的 GPT 分区 `darwin_nvram`，存放 NVRAM bank 和 panic 日志（[annibale_nvram.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_nvram.inc)），布局、loader 与内核的读写见[持久化 NVRAM](2026-11-16-persistent-nvram.md)。

- panic 日志写在 `darwin_nvram` 的 16 MiB 处，格式与 ANNFS 时相同（`KLOG` 头加文本）。没有 `darwin_nvram` 时，内核启动后读一次 `darwin_var` 块 0：`ANNFS001` 的 panic 日志仍在 64 MiB 处，APFS 不写 panic 日志。
- 退回 loader 时（`annibale_var_save_on_return`）先把 APFS 卷全部文件的脏页同步写到设备，再提交。
- init 挂载后读 `kern.annibale.panic_log`，把上一次运行的 panic 日志存为 `/private/var/db/panic.log`，再写这个 sysctl 把它标记为已保存。`var_apfs=1` 启动参数已删除。
- ramfs 在元数据槽无效且前 64 MiB 非零时拒绝挂载，不会格式化 APFS 分区。
- panic 日志在 panic 开始时（`loader_panic_log`）写一次，退回 loader 前（`loader_return`）带上 panic 缓冲区和控制台日志末尾再写一次。没有发生 panic 的退回不写。v0.1.2 起的版本在这一步因中断关闭返回 `EBUSY`，ANNFS 的 64 MiB 处和 APFS 的末尾都从未写入过。
- 这时中断已屏蔽，不能用 `hc_lock`，也不能休眠。`annibale_klog_write` 经 `ufs_part_io` 改走 `ufshc_write_polled`：UTRL 的最后一个槽位只留给它，单独写门铃并轮询门铃位，上一次轮询写还没结束时先等它完成。
- `loader_panic_sync_ufs` 屏蔽 A、I、F 三位。只屏蔽 I、F 时，被调用代码里的 `ml_set_interrupts_enabled(FALSE)` 会因部分屏蔽断言失败。同一时刻只有一个处理器填写并写出日志缓冲区，其他处理器最多等 5 秒，超时放弃；同一处理器在写日志时再次 panic 则直接接手。

迁移在 Android root 下经 adb 执行 [annfs-to-apfs.py](../../hackios-xnu-userland/tools/apfs/annfs-to-apfs.py)，数据块原地不动：

1. 读出 `darwin_var` 前 512 MiB 和末尾 32 MiB 保存到本地，传输都用 SHA-256 校验；分区表已有 `darwin_nvram` 时容器覆盖整个分区，不读末尾。ANNFS 的两个元数据槽和 panic 日志在前 512 MiB，数据页从 512 MiB 开始。
2. `mkapfs.py --blocks` 在主机上建一个与分区减 32 MiB（有 `darwin_nvram` 时为整个分区）等大的空容器，卷角色为 Data。`apfs-tool annfs`（[cmd_annfs.c](../../hackios-xnu-userland/tools/apfs/cmd_annfs.c)）读较新的有效元数据槽，在容器里重建根目录可达的全部对象：inode 号（小于 16 的另行分配）、权限、属主、BSD 标志、四个时间、保护类、文档 ID、同步根标记、扩展属性和硬链接。普通文件的 extent 直接指向原数据页，ANNFS 第 n 页（16 KiB）对应 APFS 块 131072 + 4n 起的 4 块。
3. ANNFS 按 next-fit 在整个分区分配数据页，落在末尾 32 MiB 的页由转换器复制到 512 MiB 以内的新块。转换中的其他分配也都在 512 MiB 以内，所以写回手机的只有镜像的前 512 MiB，脚本在写回前检查镜像 512 MiB 之后没有内容。
4. 写回前 512 MiB 并读回比对。`--rollback` 写回保存的前 512 MiB，分区恢复为 ANNFS，APFS 下的改动丢失。`--format` 不转换，直接建空的 APFS 数据卷。

ANNFS 中有两类 APFS 不允许的状态，转换器按 APFS 的规则处理：

- 文档 ID 小于 3 的对象（APFS 保留这一范围）改用新的文档 ID。
- 带 `UF_COMPRESSED` 标志但没有 `com.apple.decmpfs` 扩展属性的文件去掉这个标志。真机备份中有 12,562 个这样的文件，抽查到的都在微博应用的安装包和应用目录里。内核 `setattr` 也按 XNU `decmpfs_update_attributes` 的规则处理：只有文件已有 decmpfs 头、且同一次调用不改大小时，才允许设置 `UF_COMPRESSED`。

ANNFS 不记录设备号，迁移后字符设备的设备号为 0；套接字和没有目录项指向的对象不迁移。

## 8. 未完成事项与真机验收

### 8.1 真机验收结果

2026-11-16 在测试机上执行。内核为 `hackios-xnu-kernel` 的 `7cb8a4df`，含第 8.4 节第 1～4 项修复。

| 项目 | 结果 |
|---|---|
| 迁移 | B 槽 Android 下执行 `annfs-to-apfs.py`，约 24 秒。70,784 个对象、358 个硬链接、13,374 个扩展属性；1,908,217 个块原地接管，没有复制；1 个文档 ID 改号，12,562 个文件去掉 `UF_COMPRESSED`；`apfsck -cw` 无错误 |
| 挂载 | 内核打印 `apfs: volume "Data" is writable`，init 打印 `mounted the APFS data volume on /private/var`；桌面、壁纸、小组件、应用布局与 Wi-Fi 网络保留 |
| 文件比对 | 迁移前在 iOS 下记录 `/private/var` 的文件清单（45,941 项，含权限、属主、链接数、大小与 SHA-256），约 2 小时、7 次 iOS 启动后再记录一次：44,497 项相同，内容变化 373 项，元数据变化 168 项，新增 1,728 项，删除 903 项。变化都在偏好设置、Spotlight、Biome、缓存和数据库这类运行中会改写的目录，应用包、照片与 MobileAsset 下没有内容变化 |
| 连续读取 | 两次全量读取 `/private/var`（约 8 GB），相隔约 3 分钟，差异只在上面这类目录；期间没有 UFS 错误，也没有 panic |
| 写入后重启读回 | 重命名、硬链接、克隆后改写副本、扩展属性、删除、`mmap` 写、稀疏文件、截断共 10 项，写入后正常退回 loader，重启后全部读回正确 |
| 提交统计 | `kern.apfs_wstats` 提交失败次数为 0 |
| 背光设置、panic 日志 | 未验证：这几轮没有调节亮度；panic 日志当时写不出去，第二轮的结果见第 8.2 节，背光跨重启见[持久化 NVRAM §6](2026-11-16-persistent-nvram.md#6-真机验证) |

### 8.2 第二轮：提交次数、数据写等待与 panic 日志

2026-11-16 下午在同一台测试机上执行，内核依次换了几版，最终版本为 `hackios-xnu-kernel` 的 `d8d9f8a9`，含第 8.4 节第 5～7 项修复。panic 测试用的版本与最终版本只差提交等待的调整，panic 路径相同。`kern.apfs_wstats` 增加了按原因统计的提交次数、等数据写的累计与最长时间（分持锁和放开锁两部分）和最长单次提交时间。

| 项目 | 结果 |
|---|---|
| 提交次数 | 在修复前的内核上，解锁后约 1.5 分钟内记录到 2,461 次提交，其中 `fsync` 1,801 次，`F_FULLFSYNC`／`F_BARRIERFSYNC` 594 次，定时提交 38 次，`IO_SYNC` 23 次，`sync` 4 次。提交本身累计 6,385 ms，平均约 2.6 ms，最长 16 ms。该统计也包含 XNU 回收文件时的同步，见[同名文件替换与普通同步](#87-同名文件替换与普通同步2026-12-30) |
| 等数据写超时 | 同一时段等数据写累计 14,227 ms，其中 7 次到了 2 秒上限，每次都是 1 个映射只发出一部分、在途写为 0（例如文件 1075659 偏移 7647232 处 12 块里 3 块未发出），即第 8.4 节第 5 项。修复后解锁 7 分钟内 3,570 次提交，0 次超时 |
| 开机时的等待 | 解锁后约 10 秒内大量进程同时 `fsync`。第一版修复只要有映射未发出就放开写锁，等数据写累计 22,250 ms（各提交线程相加），单次最长 1,047 ms，panic 后的那次开机单次最长 3,232 ms。加上先持锁等 20 ms 和 `fsync` 合并提交（`67a07ebd`）后，累计 9,670 ms，单次最长 1,238 ms，其中 8,685 ms 在放开锁的阶段，原因见第 8.4 节第 5 项。改为等全部映射发出再取锁后（`d8d9f8a9`），解锁后约 10 秒累计 391 ms，约 70 秒时 393 ms；单次最长 56 ms，持锁部分最长 21 ms |
| 等待的组成 | 诊断内核（未入库）分开记录放开锁后的各段时间：19 次放开锁，放开时已有的映射平均约 5 ms 发完（最长 41 ms）；从登记到发完最慢的映射 142 ms，没有超过 200 ms 的；放开期间新登记的映射没有带来额外等待；重新取锁累计约 50 ms |
| panic 日志 | 用 `sysctl debug.panic_test=4`（两个处理器同时 panic）触发。修复前，日志头有效但正文 CRC 不符，init 没有保存，见第 8.4 节第 7 项。修复后，下次开机 init 保存 `/private/var/db/panic.log`（262,057 字节），含两个处理器的 `PANIC caller ... xnu_vs_xnu panic test` 与 `haltRestart`，`kern.annibale.panic_log` 随后返回 0 字节 |
| panic 后读回 | 两次 panic 前都用 `apfsw write` 写入并 `fsync`，下次开机数据卷正常挂载，`apfsw check` 10 项全部正确 |

### 8.3 与 ANNFS 的对比

同一台手机、同一批载荷的 A/B 没有做过：分区转为 APFS 后，回到 ANNFS 要执行 `--rollback`，迁移后的改动会丢失。下表来自已有轮次的记录和两边的代码，内核与载荷不完全相同，结论只到这个粒度。

| 项目 | ANNFS | APFS |
|---|---|---|
| 一次同步写出的元数据 | 每次检查点把全部元数据打包后整份写出。迁移前 70,784 个对象，payload 17,098,088 字节 | 只写这次改动的元数据块。解锁后约 70 秒 2,281 次提交共写 106,640 块（约 437 MB），平均每次约 190 KB |
| 同步次数与写入量 | 2026-11-16 上午连续 8 轮，每轮（开机加 2～4 分钟）检查点代数增加约 3,100～3,300，按 17 MB 一次估算每轮约 50 GB | 提交次数同一量级（解锁后约 70 秒 2,281 次），每次写入量约为 ANNFS 的 1/90 |
| 同步时其他操作的等待 | 打包在 `rm_lock` 内进行，所有文件操作等它。2026-11-13 的诊断轮一次打包 13.6 ms（139,271 个节点），等锁区间里打包时间占 84%（[性能核查 §2](2026-11-13-performance-log-review.md#2-s9容量失败与重复同步)） | 最长提交 16 ms，等数据写持锁部分最长 21 ms |
| 开机到解锁 | 2026-11-16 当天 15 轮：多数约 25 秒，其余 30～35 秒 | 第 8.4 节第 5 项修复后 7 轮：15～21 秒 |
| 没有对比的项目 | 大文件顺序读写吞吐、小文件随机读、应用启动时间 | 同左 |

开机到解锁的时间从主机命令记录算出：`oem run` 到第一份含 `sb26: boot unlock done` 的串口日志，日志约每 5 秒取一次，误差在 5 秒以内。检查点代数取自每轮开机时的 `ramfs: loaded /private/var from disk` 行，相邻两轮之差即上一轮写出的检查点数。严格的对比需要一块能单独格式化的分区，或者接受回滚。

### 8.4 上机发现并修复的问题

1. `vfs_conf.c` 里 apfs 类型带 `MNT_RDONLY`，`mount_common()` 把它加到每次挂载上，`/private/var` 挂成只读。`tzinit` 写入失败后退出，内核随即 panic。已从类型表删除这个标志（`xnu26/patches/20-bsd%vfs%vfs_conf.c.patch`），其他 APFS 挂载都自己带 `MNT_RDONLY`。
2. APFS 挂载没有开启扩展安全，VFS 忽略 ACL，只按权限位检查。iOS 的容器目录是 000、属主 -2，访问全靠 ACL，迁移前的备份里有 136 个这样的目录。SpringBoard（`BSUIMappedImageCache`）和 installcoordinationd 建目录失败后反复崩溃；在同一个容器目录下以 uid 501 建目录可以复现 `EACCES`。ramfs 挂载时调用 `vfs_setextendedsecurity()`，所以以前没有出现。APFS 挂载现在同样调用，并上报 `VOL_CAP_INT_EXTENDED_SECURITY`。
3. 上机后 `apfsck` 报 `Compressed file: missing decmpfs xattr`，对应 `dirs_cleaner` 下一个新建的 `.mlmodel` 文件：带 `UF_COMPRESSED`，没有 decmpfs 扩展属性，数据全是空洞。`FSIOC_CAS_BSDFLAGS` 由 VFS 直接交给文件系统，不经过 `vnode_setattr`，`setattr` 里的 decmpfs 规则对它不生效，现在 CAS 处理按同一规则去掉这个标志。设置标志的具体调用没有抓到。
4. UFS 异步完成判断有竞争。`hc_ring()` 在 `hc_lock` 内先把槽位标为活动，再写门铃；完成线程不加锁比较活动位和门铃寄存器，会把已标记但还没写门铃的槽位当成已完成：读到初始的 `OCS f`，返回 `EIO` 并归还槽位，控制器随后把数据 DMA 到已释放的页里，内核以 `pmap_assert_free` panic。当天的日志里只有 APFS 数据卷的轮次出现过 `OCS f`，APFS 读写大量走异步路径。完成线程现在在 `hc_lock` 内确认门铃位已清除后再清除活动位。修复后两次全量读取都没有 `OCS f`。

5. 提交等数据写时与 `vnop_blockmap` 互相等待。`cluster_io` 可能只发出一个映射的前一部分（例如一次事务的缓冲区数到了 `max_trans_count` 时截到页边界），剩下的块要等下一轮 `vnop_blockmap` 后才发出；提交此时持有卷写锁等这个映射，blockmap 等这把锁，直到 2 秒超时。超时后提交丢掉这条映射照常写检查点，检查点可能指向还没写入的块，等待期间卷上其他文件操作也都阻塞。现在映射 20 ms 内没有发完时，提交放开写锁，等全部发出再取回锁（第 4 节）。第一版修复放开锁后，任何一次唤醒（例如在途写归零）都会重新取锁，映射还没发完又放开，每次取锁都排在其他等锁的线程后面，开机时单次等待达到 1～3 秒。`vnop_blockmap` 原先在分配新块后、登记映射前就可能因事务满而提交，现在先登记映射，事务满时交给定时提交线程。
6. panic 日志写不出去：`loader_panic_sync_ufs` 屏蔽中断后调用 `annibale_ufs_var_io`，后者在中断关闭时返回 `EBUSY`。现在改走 `ufshc_write_polled`，并且只在发生 panic 后写（第 7 节）。原先每次退回 loader 和 `hv_wdt_pet` 都会调用这条路径，有了可用的写路径后，不加这个条件会在每次退回时覆盖上一次的 panic 日志。
7. 两个处理器同时 panic 时日志正文损坏。原先的锁等 100 万次失败后照样写，两个处理器会同时改写同一个缓冲区。这次 panic 中还出现了一次 `ml_set_interrupts_enabled` 的部分屏蔽断言（DAIF 为 `0xc0`），引起第二次 panic，没有回溯，调用点不确定。现在锁等不到就放弃，屏蔽 A、I、F 三位，轮询写先等上一次写完成，详见第 7 节；修复后的一次测试没有再出现这个断言。

### 8.5 未完成事项与第二阶段收尾（2026-11-16）

- 物理拔电／长按硬断电后的 `fsync` 读回未在无人值守轮次执行（会进入需人工按键恢复状态）；已在 `ufshc_write_polled` 补齐 64 KiB 分块 `FUA`（`cdb[1] = 0x08`）与轮询 `SYNCHRONIZE CACHE(10)`（`0x35`），消除 SoC 复位时 UFS 易失写缓存丢失末尾 32 KiB 块的问题，并在双核并发 `panic_test=4` 复位后完整验证校验和读回（`stage2-r4`）。
- panic 跨核停止与调用栈回溯已在第二阶段补齐（`stage2-r4`）：`GenericARMPE::haltRestart` 忽略非终态通知，`model_dep.c` 增加 `psci_panic_stop_loser`、跳过空 `coresight_base` 的 `dbgwrap` 并放宽 `DebuggerXCallEnter` 同步等待上限至 100 ms，`loader_return.c` 提取 `panic_info` 文本段；双核并发 `panic_test=4` 后 `/private/var/db/panic.log` 完整产出 4 核寄存器、26 帧回溯与 `Stackshot Succeeded`（298,754 字节）。
- 持久化 NVRAM 与 `darwin_nvram` 分区（含 `ufs_native=0` 经 loader 块服务写回与解锁后亮度保留）已完成真机验证，见[持久化 NVRAM](2026-11-16-persistent-nvram.md)。
- 内核 `ramfs_disk*.inc` 与 `init` 按 ANNFS 挂载路径已在第二阶段移除（`S25` 结案）；保留 `annfs-to-apfs.py`、`apfs-tool annfs` 与 `annfs-inspect.py` 供旧安装迁移，`darwin_var` 非 APFS 时 `init` 输出迁移提示并停机。APFS 下实测卸载 183.7 MB `Weibo` 耗时 5.76 s、卸载 24.4 MB `bili` 耗时 0.43 s、覆盖重装耗时 5.35 s（`S21`、`S23` 结案）。
- 当时记录的其他限制：打开中的孤儿文件 `fstat` 报 `nlink` 为 1。目录续读和写入代数的后续复核见第 8.6 节。

### 8.6 S18 目录续读和写入代数

- **目录续读。** 原宿主夹具在内核 `6662e6e7` 的生产回调上复跑：目录不变时从预期的第 16 项续读；在已读前缀删除一项后从第 17 项续读，插入一项后从第 15 项续读。当前回调按合成 dirent 流的字节位置续读。
- **目录接口边界。** [POSIX `readdir`](https://pubs.opengroup.org/onlinepubs/9799919799/functions/readdir.html) 不规定打开或回零后新增、删除的条目是否返回；[`seekdir`](https://pubs.opengroup.org/onlinepubs/9799919799/functions/seekdir.html) 使用同一目录流的 `telldir` 位置。[Darwin `getdirentries(2)`](https://developer.apple.com/library/archive/documentation/System/Conceptual/ManPages_iPhoneOS/man2/getdirentries.2.html) 规定使用已返回的位置或零。两套接口均未承诺目录修改后的快照续读。
- **原生 APFS 参照。** iOS 23G90 的 libc 会回放保存的页首位置，原生 APFS 驱动在目录变更后是否拒绝旧位置尚未实测。macOS 27.0（26A428）原生 APFS 可重放未变更目录的位置；删除条目后，同一位置仍可能读成功，但返回的首项不同。
- **写入代数。** 同一 macOS 版本的原生 APFS 声明支持 `ATTR_CMN_GEN_COUNT`。宿主测得创建为 `1`，首次写入为 `2`，等长覆盖为 `3`，`fsync` 后仍为 `3`，截断后为 `4`，随后 `chmod` 和 `setxattr` 均保持 `4`。内核 `6662e6e7` 的写事务宿主对照中，两次等长覆盖改变了字节，截断将长度从 4096 字节改为 4 字节；每次提交后重新打开镜像，磁盘 inode 的写代数仍为 `0`。K90 后续经过 VFS 验证了 14 个阶段均返回 0，含共享与私有映射，见[卷能力与逐操作读数](2026-12-01-rca-s18-apfs-private-var.md#11-写入代数的卷能力与逐操作读数)。23G90 原生 APFS 的递增时机待核。
- **消费者待核。** 当前 `getattr` 上报磁盘 inode 的 `va_write_gencount`，已修复 E5RT 请求属性时的 `EINVAL`。E5RT 将其与创建时间、文件 ID 一起作为缓存标识，但尚无同一 inode 内容被原位更新后重新查缓存的记录，见[批 5 复核](../progress/2026-11-25-batch5-ane-fallback.md#17-getattrlist-根因闭合与-flipwd8提交待-b5r10-验证)。目录续读待取得具名消费者的接口要求，或复现目录不变时合法位置无法回放；并发增删的宿主结果留作对照。
- **普通文件的最后一次 `unlink`。** [POSIX `unlink`](https://pubs.opengroup.org/onlinepubs/9799919799/functions/unlink.html) 要求删除链接后递减链接数，最后一条链接删除后，有打开引用的文件仍保留内容。macOS 27.0（26A428）原生 APFS 的宿主对照中，保持描述符打开并依次删除两个链接，`fstat` 的 `st_nlink` 从 `2` 降为 `1`、再降为 `0`。inode 不变，两个路径均返回 `ENOENT`，原描述符仍可读取内容。
- **现行 K90 源码。** 内核 `7088fb0b` 在正常删除最后一条链接后保留已打开的 vnode，[设置 `an_orphan`](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vnops_dir.inc#L207-L231)，并[上报链接数 `0`](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vnops.c#L395-L407)。第 8.5 节的历史 `nlink=1` 记录不适用于这条路径。K90 已实测最后一条硬链接删除和 `rename` 替换，详见[描述符与内容对照](2026-12-01-rca-s18-apfs-private-var.md#10-k90-普通文件的硬链接与替换)。失败路径和崩溃清理尚未验收。

### 8.7 同名文件替换与普通同步（2026-12-30）

第 8.2 节使用的 `full/barrier fsync` 统计还包含[普通同步](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vnops_write.inc)触发的提交。文件上次修改已提交或没有记录修改序号时，只要卷内有数据写在途或待刷，`apfs_vnop_fsync` 仍会调用 [`apfs_wflush`](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_write.inc)。此时有未提交的事务就计入这一栏。不能从栏名推断调用方发出了 `F_FULLFSYNC` 或 `F_BARRIERFSYNC`。

在双路内核上只加分类计数，沿用六核、1800 MHz 上限和亮度 862。测试程序在私有临时目录中写入 1,260 B 的文件，保持内容一致，先新建再执行两次同名替换。每次均先写临时文件再用 `renameat` 改名。另 24 个文件在改名前调用 `fsync`，最后读回 48 个文件逐字节核对并清理。

| 操作 | 次数 | 耗时（ms） | 进程 CPU（ms） | 卷提交增量 | 已有提交序号的普通文件触发全卷提交 |
|---|---:|---:|---:|---:|---:|
| 新建 | 24 | 4.899 | 4.524 | 0 | 0 |
| 读取 | 24 | 0.268 | 0.269 | 0 | 0 |
| 更新时间 | 24 | 0.491 | 0.463 | 0 | 0 |
| 首次替换 | 24 | 182.888 | 51.396 | 29 | 21 |
| 再次替换 | 24 | 181.108 | 54.319 | 26 | 22 |
| 新建并同步 | 24 | 183.453 | 47.738 | 27 | 0 |
| 内容核对 | 48 | 1.161 | 0.858 | 0 | 0 |
| 删除 | 48 | 7.051 | 5.034 | 1 | 0 |

表内提交数为全卷读数，期间有其他进程活动。程序各阶段之间，显式强制同步和屏障同步引起的提交数均未增加。所有操作返回成功，程序与目录均已移除。原始记录见本地 `docs/progress/evidence/k90auto/perf-1230/apfs/reuse-perf1230-apfs-1800/assess/` 下的 `stdout.txt`、`before.txt`、`after.txt` 和 `cleanup.json`。

[同名替换](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vnops_dir.inc)会先推出新文件的数据页。旧文件只有最后一条链接且无人打开时，`wunlink` 销毁旧 inode，`apfs_wgone` 将原 vnode 的 UBC 大小设为 0 并请求回收。XNU 12377.121.6 的 `bsd/vfs/vfs_subr.c` 在 `vclean` 的 `DOCLOSE` 路径调用 `VNOP_FSYNC(vp, MNT_WAIT, ctx)`。这批统计尚未区分回收和应用主动同步。

### 8.8 已销毁旧文件的回收与提交

第二份计数内核用原有 `gone` 返回值区分最后一条链接被同名替换或删除的普通文件，并核对 inode 编号。只有 XNU 已开始回收、没有打开引用、UBC 大小为零，才计入这两类。计数点在请求同步时，8.7 节的全卷提交计数点则在取得卷锁、确认事务有修改之后。

两轮对照各有 48 次同名替换。每轮都记录到 47 次回收已提交旧文件时请求全卷同步、1 次回收时文件修改仍待提交。全卷同步分支中普通文件实际触发的提交也是 47 次。新内核让 [`apfs_wgone`](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vnops_dir.inc) 记录已销毁的普通文件。[`apfs_vnop_fsync`](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vnops_write.inc) 仍先检查卷错误、推出数据页、提交本文件尚未提交的修改。剩余情况下，仅对上述正在回收的已销毁文件，省去因卷上其他待刷写入而发起的同步。

新文件的页写出、目录变更、定时提交、检查点顺序和延迟释放数据块的规则均未变化。已打开的文件、仍有其他链接的文件、共享映射写入、`F_FULLFSYNC` 和 `F_BARRIERFSYNC` 仍执行各自的同步路径。需要等待持久化的调用方须使用明确的同步请求。

设备计时为 157.987～158.317 秒时执行 8.7 节的同一程序，亮度均为 862。按主机记录，启动程序距本轮内核启动约 127.3～131.3 秒，距解锁约 81.4～94.8 秒。每轮两批同名替换共 48 次。下表的卷提交数和写入块数只覆盖这两批，含同时发生的其他写入。

| 顺序 | 版本 | 替换耗时（ms） | 进程 CPU（ms） | 提交次数 | 写入块数 | 另 24 次新建并同步（ms） |
|---|---|---:|---:|---:|---:|---:|
| 1 | retire | 387.720 | 167.673 | 48 | 1,668 | 212.154 |
| 2 | vnode | 74.196 | 50.746 | 2 | 105 | 171.662 |
| 3 | vnode-reverse | 68.554 | 50.731 | 2 | 98 | 252.781 |
| 4 | retire-reverse | 326.705 | 128.555 | 48 | 1,703 | 198.889 |

两轮等权平均，替换耗时从 357.213 降到 71.375 ms，缩短 80.0%，进程 CPU 时间减少 65.7%。两轮候选各保留 2 次旧文件仍有待提交修改时的同步。独立的 24 次显式 `fsync` 每轮都有 24 次提交，平均用时从 205.522 增至 212.222 ms，两次对照方向不同。四轮 48 个文件各自读回一致，临时文件和程序均已清理，未见 APFS 提交失败、写等待超时或 UFS 错误。

开机至程序开始前，四轮单次提交内累计持锁等待最大值依次为 39、104、61、21 ms，程序结束后未再增加。该值是 `apfs_wio_drain` 总时间减去中途放开锁的时间，可能包含多段持锁。候选两轮较高，连续持锁区间和同期等待者见下一节。

[同步用例](../../hackios-xnu-kernel/tools/tests/test-apfs-fsync.py)复现了旧版在回收时连带提交的问题。[故障注入](../../hackios-xnu-kernel/tools/tests/test-apfs-fault-injection.py)在临时卷同一事务内连续替换 24 次，正常提交后重新打开读回最后一版，首次刷盘失败时读回原版。另在本地宿主逐一令 9 次设备写入失败，前 8 个位置读回原版，最后的块零副本写入失败时已完成新检查点的第二次刷盘，读回完整新版。没有对真机断电。

本地记录见 `docs/progress/evidence/k90auto/perf-1230/apfs/` 中 `reuse-perf1230-{retire,vnode,vnode-reverse,retire-reverse}-1800/assess/` 下的 `stdout.txt`、`before.txt`、`after.txt` 和 `cleanup.json`。四轮复算见 `perf-1230/host/apfs-abba.json` 和 `perf-1230/apfs/abba-158s.json`。宿主逐次注错见 `perf-1230/review-materials/apfs-vnode/log/cuts.log`。

### 8.9 开机时等待数据写入与其他读写的重叠

沿用 8.8 节的对照和候选，各开机一次，只读取状态。把每次 [`apfs_wio_drain`](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_write.inc) 在中途放锁处拆开，每段从取得卷锁后检查写入状态，到放锁或结束检查。只累计不短于 1 ms 的段。另记录获取卷读锁、写锁和互斥锁时的等待，取等待与当时最近一次长持锁区间的重合部分。多个线程可以同时等待，一个线程也可能经过多个持锁区间。这些重叠值不能直接相加估算用户等待时间。

| 设备时钟约 185 秒时 | 对照 | 候选 |
|---|---:|---:|
| 距本轮内核启动 / 解锁（s，估计） | 122.75 / 75.34 | 159.96 / 123.18 |
| 连续持锁等待至少 1 ms 的段数 / 合计（ms） | 31 / 530.65 | 25 / 417.64 |
| 其中至少 20 ms 的段数 | 23 | 15 |
| 最长连续持锁等待（ms） | 21.09 | 62.51 |
| 读锁 / 写锁 / 互斥锁最长等待（ms） | 217.36 / 87.07 / 518.70 | 240.41 / 64.64 / 824.85 |
| 上述三类的最大重叠（ms） | 21.09 / 21.09 / 21.09 | 62.51 / 21.08 / 62.51 |

候选轮最长连续持锁发生在设备时钟 33.571 秒，约在内核启动后 8.56 秒，早于解锁约 28.22 秒。当时没有尚未发出的映射，只有一笔已提交的数据写入。62.511 ms 全部发生在等待已发出写入的分支，包含写入完成回调将计数降至零后约 9 µs 的等待。现有的 20 ms 放锁条件只针对尚未发出的映射，已发出的数据写入可以在持有卷锁时完成。

候选轮三类锁的长等待中，与最近一次排空写入重叠的时长分别占 1.12%、0.74% 和 0.35%。两次启动的设备时钟起点相差约 37 秒，即便在同一设备读数下，内核运行时长和解锁进度也不同。现有结果能说明长等待发生在哪条路径，无法据此确定修正对开机总耗时的影响。

本地原始记录见同批 `apfs/reuse-perf1230-drain-{control,vnode}-1800/assess/` 的 `mid.txt`、`late.txt`、`end.txt` 及对应时间记录。复算见 `apfs/drain-compare.json` 和 `apfs/window-ages.json`。两份临时内核的增量计数均未加入日常盘。
