# Safari 下载与「我的 iPhone」：FileProvider 对文件系统的要求

Safari 下载完成后，文件要交给 FileProvider 的 LocalStorage 域，落到「文件」App「我的 iPhone」的「下载」目录。这条路径在本机上依次卡在七处：开机没有 persona，`/private/var` 不回答 sync-root fsctl 和 `FSIOC_CAS_BSDFLAGS`，不支持文档 ID、`RENAME_EXCL`、目录统计请求和写入代数。本文记录每一处的现象、原生行为和修复位置，真机结果见第 9 节。

## 1. 开机补齐 persona

- 现象：`usermanagerd` 没有建立系统与用户 persona，fileproviderd 拿不到用户会话，LocalStorage 域不出现。
- 原因：`launchd` 读 `kern.bootargs`，其中含字面串 `rd=md0` 时打印「Restore environment starting.」，按恢复环境启动，跳过内嵌任务表里的开机任务，`usermanagerd --init` 是其中之一。
- 修复（启动参数）：内核在 `bsd_init.c` 与 `IOKitBSDInit.cpp` 里对 `rd` 与 `rootdev` 一视同仁，载荷只带 `rootdev=md0`，根盘不变。`xnuloader/mkstandalone.py`、`tools/k90auto/make-payload.py` 与 `run-auto.py` 拒绝带 `rd=` 的参数。
- 修复（内核 ramfs）：非恢复模式下，`dirs_cleaner` 用 `renamex_np(RENAME_SWAP)` 把 `/private/var/tmp`、`/private/var/run`、`/private/var/mobile/tmp` 与新建的空目录交换。ramfs 原先只交换文件，目录返回 `ENOTSUP`（errno 45），开机停在这一步。现在 `ramfs_renamex()` 也交换目录：先确认两个目录都不会移到自己下面，再更新目录的 `rn_parent`（`..` 和 `darwin_var` 节点记录的 `parent_ino` 都取自它）；目录与非目录跨父目录交换时，同时调整两个父目录的链接数。
- 开机任务：`fsck`、`mount-phase-1`、`mount-phase-2`、`data-protection`、`keybag`、`usermanagerd`、`dirs_cleaner`、`tzinit`、`launchd_cache_loader` 依次执行，日志以「Early boot complete. Continuing system boot.」结束，没有出现 `recovery-mode`（`nvram auto-boot=false`）。换下的旧目录留在 `/private/var/dirs_cleaner/` 下。用户态 `rc.launchd` 不再手动运行 `usermanagerd --init`，开机后 persona 99、199、100、1000、200 都在。

## 2. sync-root fsctl

LocalStorage 域把自己的 `File Provider Storage` 目录标为 sync root，并用 `'J' 72`（设置与读取）和 `'J' 74`（最近的 sync-root 祖先）检查每一项。ramfs 在 `ramfs_fsctl.inc` 回答这三个调用，标记随节点保存。

## 3. `FSIOC_CAS_BSDFLAGS`

revisiond 用 BSD flags 的比较交换给 LocalStorage 新建的每一项设置 `UF_TRACKED`。`vfs_syscalls.c` 检查调用者的权限后把交换交给文件系统，HFS 与 APFS 都实现了它。ramfs 不回答时返回 `ENOTTY`，「下载」目录建不出来。`ramfs_cas_bsdflags()` 在挂载锁内读出当前 flags 写入 `actual_flags`，与 `expected_flags` 相同才换成 `new_flags`。

## 4. 文档 ID

- 现象：LocalStorage 扩展报 `fgetattrlist(3) failed; error 22`，随后 `GSLibraryGetOrAllocateDocumentId failed`，`createItemBasedOnTemplate` 返回 POSIX 22，fileproviderd 报错，`DOCDownloadSettings` 取不到下载目录，Safari 显示任务失败。
- 调用：systrace 记录到 `fgetattrlist`，common 属性 `0x140000`（`ATTR_CMN_FLAGS | ATTR_CMN_DOCUMENT_ID`），选项 `0x20`（`FSOPT_ATTR_CMN_EXTENDED`），返回 22。请求里没有 `ATTR_CMN_RETURNED_ATTRS`，文件系统不提供 `va_document_id` 时 `getattrlist` 返回 `EINVAL`。
- 原生行为：APFS 给带 `UF_TRACKED` 的项分配卷内唯一的文档 ID，并在卷能力里报告 `VOL_CAP_FMT_DOCUMENT_ID`。
- 修复（内核 ramfs）：
  - `ramfs_track()` 在节点带 `UF_TRACKED` 且还没有文档 ID 时，从挂载的计数器分配一个。新建、克隆、`setattr` 改 flags 和 CAS 四处调用它。
  - `getattr` 返回 `va_document_id`，卷能力加上 `VOL_CAP_FMT_DOCUMENT_ID`。
  - 文档 ID 写进 `darwin_var` 的节点记录，记录格式升到版本 3，恢复时重建计数器。内核不读取旧版本的记录，旧数据盘挂载失败，要先清空元数据槽位再开机重建 `/private/var`（在 LK 下把 `darwin_var` 前 64 MiB 写零）。数据盘之后改为 APFS，见[双系统部署手册 §4](../plan/dual-boot-setup.md#4-建立数据卷)。

## 5. `RENAME_EXCL`

- 现象：fileproviderd 把占位文件移进「下载」目录时，`renameatx_np()` 带 `RENAME_EXCL` 调用失败，下载失败。
- 调用：VFS 层确认目标名不存在后，把 `VFS_RENAME_EXCL` 交给 `VNOP_RENAMEX`；ramfs 之前只接受无标志和 `VFS_RENAME_SWAP`，其余返回 `ENOTSUP`。
- 修复：`ramfs_renamex()` 把 `VFS_RENAME_EXCL` 按普通重命名处理，在挂载锁内发现目标名已存在时返回 `EEXIST`，与 APFS 一致。

## 6. 目录统计请求

- 现象：LocalStorage 扩展的 `identifierForItemAtURL` 返回 `ENOTTY`，下载在占位文件移进「下载」之后被回滚。
- 调用：扩展给包类项目取标识前发 `APFSIOC_MAINTAIN_DIR_STATS`（`'J' 2`，参数为 `uint64_t` 标志）。Safari 的 `NAME.download` 占位由 BrowserEngineKit 的 Intermediary 进程建成空的普通文件，所以文件也会收到这个请求。
- 修复：ramfs 不维护目录统计，`ramfs_ioctl()` 对这个请求直接返回 0。统计查询（`'J' 32`）仍不回答，FileProvider 与 libc 的 `dirstat_np()` 收到错误后改为遍历目录。

## 7. 写入代数

- 现象：`identifierForItemAtURL` 的 `fgetattrlist` 返回 22。
- 调用：common 属性 `0x6180009`，其中 `0x80000` 在 `FSOPT_ATTR_CMN_EXTENDED` 下是 `ATTR_CMN_GEN_COUNT`。和文档 ID 一样，文件系统不提供 `va_write_gencount` 时 `getattrlist` 返回 `EINVAL`。
- 原生行为：APFS 与 HFS 给普通文件保存写入代数，内容每变一次加一，并在卷能力里报告 `VOL_CAP_FMT_WRITE_GENERATION_COUNT`。
- 修复：节点新增 `rn_write_gen`，`ramfs_touch()` 在非目录内容变化时加一，回绕时跳过 0；`getattr` 返回它，卷能力加上对应位。代数存进节点记录原来的保留字段，记录格式仍是版本 3，旧记录读出 0，表示内容还没变过。

## 8. 修复位置

| 层 | 文件 |
|---|---|
| 启动参数 | `xnuloader/mkstandalone.py`，`tools/k90auto/make-payload.py` 与 `run-auto.py` |
| 内核 ramfs | `xnu/files/bsd/miscfs/ramfs/ramfs_fsctl.inc`、`ramfs.c`、`ramfs_vnops.inc`、`ramfs_getattr.inc`、`ramfs_clonefile.inc`、`ramfs_rename.inc` |
| 持久化格式 | `ramfs_disk.inc`、`ramfs_disk_restore.inc`、`ramfs_disk_mount.inc`，主机工具 `tools/annfs-inspect.py` |

## 9. 真机结果

2026-11-09 真机验证，内核源码与提交 `01dc100f` 一致：

- Safari 下载 4,001,101 字节的 IPA 完成，文件写入 LocalStorage 的 `File Provider Storage/Downloads`。
- 「文件」App「我的 iPhone > 下载」显示这个文件，大小 4 MB。
- 安装应用时的签名细节见[应用安装的签名](2026-11-09-ipa-codesign.md)。
- 改为只带 `rootdev=md0` 后（内核加上目录交换，用户态 `rc.launchd` 只交给 `launchd`），09:06 重跑一次：开机后没有手动步骤，Wi-Fi 连上后 Safari 下载完成，「网易云Kumone_0.3.26 3.ipa」保存在「我的 iPhone > 下载」。
- 截图与 systrace 日志保存在本地调试目录 `out/s1109/`。

## 10. 12 月 2 日大文件下载后画面停顿

在 23G90 的 trio3 轮次中，Safari 下载了一份 685,084,482 字节的文件。文件创建于 22:03:10.265，内容最后修改于 22:03:52.344。文件时间用于对齐最后写入，Safari 的界面完成时刻仍缺原始消息。

Safari 在前台时，面板从 22:03:55.104 到 22:04:04.633 连续 9.529 秒没有换新画面。硬件帧计数继续增加，11 次触摸正常派发。22:04:04.557，Safari 退出前台。22:04:10 整秒仍有 37 次画面切换，最长间隔约 338 毫秒。记录采用设备墙钟与显示控制器时钟对齐，原始间隔按微秒时间戳相减。

统一日志在 22:04:04.484 开始出现文件协调类别，随后有 FileProvider 和系统卡顿检测类别。Safari 的 Downloads 类别从 22:04:05.172 开始出现。相关消息正文无法解码，当前读数仍不能定位到文件交付或 APFS 提交。下一轮需在文件最后写入前后采集 `kern.apfs_wstats`、UFS 读写等待和前台线程状态。[两次 IPA 打开对照](2026-11-30-ro-freeze-sample-analysis.md)

## 11. 12 月 26 日 Safari 下载 IPA 时的停顿（UX-03）

23G90 的 `fp-b9r2` 轮次中，停顿发生在 WebKit 收完响应之后、向 Safari 交付最终 URL 之前。原始记录在本地 `docs/analysis/local/20261226-184035-safari/`，含 `oem.log`、`diagnostics/` 和 `wstats`。以下均为设备时间（UTC+8）。

| 时间 | 记录 |
|---|---|
| 18:40:30 至 18:40:40 | `backboardd` 相邻 GPU 提交最长间隔 16.711 毫秒。 |
| 18:41:29.407 | HTTP GET 返回 200，正文 184,773,228 字节。WebKit 记录 `Download::didFinish`，下载编号 116。 |
| 18:41:29.999 至 18:41:37.416 | 相邻两笔 GPU 提交编号 31014、31015，相隔 7.417 秒。期间 `backboardd` 记录 10 组触摸按下和抬起。 |
| 18:41:37.209、18:41:37.370 | 系统分别报告 SpringBoard 卡顿 1.37 秒、MobileSafari 卡顿 7.40 秒。 |
| 18:41:38.349 至 18:41:38.353 | WebKit 为同一下载设置最终 URL。Safari 记录 `finished download`，随后导入报 POSIX 2。此错误晚于恢复提交。 |

截至首次采集，数据卷本次挂载后最长一次提交为 83 毫秒，最长一次等待数据写入为 138 毫秒，提交失败和 UFS 原生写错误均为 0。这些计数不覆盖整个文件复制过程。按[数据卷克隆实现](2026-11-16-apfs-write-path.md#51-克隆大文件时其他进程的等待)，复制期间其他进程可能等待卷锁。本次缺少停顿时的线程栈和锁计时，仍需核对下载收尾时的文件操作。后续[从「文件」打开 IPA](2026-11-30-ro-freeze-sample-analysis.md#7-12-月-26-日从文件打开-ipa)能再次读到安装包。

### 11.1 根因复核（2026-12-28）

反汇编 23G90 `com.apple.DocumentManagerCore.Downloads` 确认：`-[DLDocumentDownloads replacePlaceholder:withFinalFileURL:completionHandler:]`（`0x1000012cc`）在收尾阶段调用 `replaceContentsOfFile:withFile:completion:`（`0x100001cc0`），先在目标 APFS 卷建立临时目录，再以 `-[NSFileManager copyItemAtURL:toURL:error:]`（`0x100001e38`，APFS 下经 `copyfile` 走 `clonefile(2)`）复制 `WebKit.Networking` 下载完成的临时文件，最后经协调写入调用 `replaceItemAtURL:withItemAtURL:...`（`0x10000218c`）替换占位项。

- `fp-b9r2` 同目录 `psio`（18:44 采样）显示：`com.apple.WebKit.Networking`（PID 407）磁盘写 `183,070,720` 字节、逻辑写 `185,863,000` 字节；`com.apple.DocumentManagerCore.Downloads`（PID 456）磁盘读 `196,542,464` 字节、磁盘写 `188,145,664` 字节且逻辑写为 `0`。
- 同轮 `psio1845`/`psio1850` 中 `TrollStore` 经 `clonefile(2)` 复制 1 次写 `184,774,656` 字节、3 次写 `554,323,968` 字节，逻辑写同样为 `0`，符合内核内部块拷贝特征。
- `fp-b9r2` 采集于 2026-12-26 18:40～18:52（UTC+8），早于 [S35 共享 extent 写时复制克隆](2026-11-16-apfs-write-path.md#52-共享-extent-和写时复制2026-12-26)合入时间（`175179f7`，同日 23:47）。当时 `apfs_wclone.inc` 在卷排他写锁 `apfs_lock_exclusive(am)` 内逐块复制全部 185 MB 数据，阻塞 `MobileSafari`（7.40 秒）、`SpringBoard`（1.37 秒）与 `backboardd` 提交通路（7.417 秒）。

核查现行内核 `apfs_vnop_clonefile()`（`apfs_vnops_dir.inc:342-406`）确认，源文件脏页刷写 `apfs_wpush_vnode()` 在卷排他锁外执行（仅持单文件共享 `fn->an_rwlock`），进锁后只做在途写排空与 O(extent) 级元数据共享，无需额外修改内核 APFS 代码；下一步在含 S35 内核的真机上复测约 185 MB 与 685 MB 文件下载收尾时延即可闭环。
