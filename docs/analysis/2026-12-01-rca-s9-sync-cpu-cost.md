# S9 持久化同步 CPU 开销根因排查（2026-12-01）

适用版本：分支 k90-port 当前工作树（APFS 已接管）。详细出处见 `out/rca-2026-12-01/s1/notes.md` S9 节。

## 1. 结论（部分定因）

早期 ramfs 同步的 CPU 问题已有历史定因。APFS 的 s9r4 在 512、128 和 72 MiB 三个空闲水位完成操作序列。在 512 MiB 目标下，s9r4～r6 从早期观测开头到末次观测结束均净少 84.83～88.03 MiB。原测法只按最后 5 秒决定是否继续，s9r4 通过，r5、r6 中止后回收填充文件。现有结果支持已测范围内的事务与读回检查，64、32 MiB 的操作序列和后台块消耗的具体写入者尚未验证。

## 2. 现象与已有记录

- 历史高 CPU 场景发生在 ramfs 满槽后。
- 实测记录为 760 次失败打包。
- 实测占锁等待比例为 84.4%。

## 3. 根因与证据链（已确认）

- ramfs 满槽后，`ramfs_disk_sync_impl()` 容量失败出口保留 dirty。
- 保留 dirty 后，每个同步请求都会重新拿锁并全量打包。
- APFS 已改为增量事务。
- APFS 已改为 CoW 检查点。
- commit 不再序列化全量文件系统。
- ENOSPC 静态链完整。
- 写前预检使用 `need_blocks + APFS_WSPARE_BLOCKS`。
- 写前预检不足时直接返回 `ENOSPC`。
- 写前预检不足时不留毒化事务。
- 零字节失败通过 `apfs_wtx_discard_solo()` 完整回滚。
- 部分写会收缩到实际末尾。
- 上述 ENOSPC 行为均有宿主测试覆盖。
- 静态写预留为 64 MiB，对应 `APFS_WSPARE_BLOCKS 16384`。
- `kern.apfs_wstats` 已具备按触发原因分类的 commit 计数。
- `kern.apfs_wstats` 已具备数据等待总时长。
- `kern.apfs_wstats` 已具备最长 commit。

## 4. 推测

- 高频 fsync/IO_SYNC 可能触发频繁事务提交，实际开销待真机量化。
- 每次提交的数据写 drain 等待可能形成同步开销，实际占比待真机量化。
- checkpoint 写加两次 flush 构成每次提交的固定成本，实际影响待真机量化。
- 小文件/目录变更可能产生 CoW 元数据放大，实际影响待真机量化。
- 64 MiB 静态写预留在容量接近上限时可能偏保守。

## 5. 已排除的原因

- ramfs 满槽后的重复全量打包：该历史机制不再适用于当前 APFS 路径，证据见第 3 节。

## 6. 修复方向

先采集真机连续样本量化当前开销，再按用户决定处理写预留。

## 7. 缺口与所需条件

- s9r4 已在标称 128、72 MiB 两档执行操作序列。触发 64、32 MiB 两档之前已中止的轮次和实际可用块数见第 8、9 节。
- 64/32 MiB 水位经 write(2) 填充数学上不可达：预检要求 `free >= need + 16384`，最细 256 KiB 步进停在约 64.3 MiB 有效空闲。s9fs_test 检测到停住后在实际到达的水位照常执行序列。真正抵达 32 MiB 需要非写路径的空间消耗（大量小文件元数据）。
- `longest` 类 wstats 计数不可清零，只能与既有峰值比较。
- 用户决定项：是否接受 64 MiB 静态写预留与每操作 256 块元数据预留。
- 可选调整方向：按卷大小、事务规模或碎片动态计算预留。
- 该项已列 needs-user 候选。

## 8. 轮次与产物

`kernel-12377-sdp1-s9r3`（2026-12-01，s9fs_test 首轮，水位 512/128/72）。产物：`out/rca-2026-12-01/s9/s9r3-report.txt`（outbox 原文）、轮目录 tour-x*.log。实验程序存档见 `out/rca-2026-12-01/probes/s9-original/s9fs_test.c.txt`，宿主通过 tour 轮询其状态。

512 MiB 水位全序列通过，与预期矩阵一致：

- 填充速率 589 MiB/s（61941 MiB / 105.2 s，3909 次迭代，落点 gap 17 块）。
- 扩展写 1 MiB/4 KiB 成功，errno 0，读回 hash 一致；写延迟 2～3 ms（页缓存吸收）。
- 零字节/部分写竞态未触发（8/8 完整写，压力线程 9 MiB 未达 ENOSPC）。
- 40 MiB+1 MiB xattr clone 成功，数据与 xattr hash 全对，耗时 1842 ms。
- 4 线程并行 mmap 覆写 fsync：各线程 37～44 ms，墙钟时间 44 ms。四个调用在时间上重叠，线程内部等待仍需分段读数。
- 序列 wstats 差值：17 commits，commit_avg 1.65 ms，38.1 元数据块/commit，drain_ratio 0.04，drain_free_ratio 0.00，无 failed/slow drain。
- probe 全零 errno，rdonly=0，无事务毒化迹象。
- 清理后空闲恢复到 15,980,092 块（对比 prepare 基线 15,990,206，差值由当轮元数据与后台写入解释）。

128 MiB 水位在填充完成后中止：后台 5 秒掉 3558 块（512 MiB 水位时同窗口只掉 346 块），安全判据触发 unsafe-background，状态机自动中止并完整清理。安全设计按预期工作。

全轮 wstats 记录 6984 次提交、307690 块，failed 和 slow drains 均为 0。来源中 fsync 为 5669、full/barrier fsync 为 1255、tick 为 22、sync 为 15。填充程序在每步写入后调用 fsync，统计包含这部分操作。挂载以来最长 commit 为 282 ms，最长 drain 为 98 ms。

s9r2 中一条 tour 命令超过 40 秒的 rsh 等待窗口。s9r3 启动时空闲约 1600 万块，早先约为 2470 万块。s9r3 的 prepare 清理了测试目录，现有统计缺少全卷文件级占用变化。

验收判据核对：`ENOSPC` 在变化前返回（水位内未达 ENOSPC 区，低压区未测）、事务不毒化（0 failed）、卷不转只读（rdonly=0 全程）、读回校验一致——已测范围内全部满足。

`kernel-12377-sdp1-s9r4`（2026-12-01，s9fs_test 五水位重设计轮，512/128/72/64/32 MiB，fill 后加 settle/background 双相测量）。产物：`out/rca-2026-12-01/s9r4-report.txt`（outbox 原文 7702 字节）。512/128/72 三水位各 13 项序列全部通过，64/32 两水位未执行，原因已定量闭合：

- 64/32 两水位未执行的直接原因是本轮二进制 `NWATERMARKS` 仍为 3（首轮纪律遗留，重设计时未改回），与水位机制无关。write 预检对可达性的理论约束为：fill 末段步长收缩后单步 need 接近 1 块，预检底线 `free >= need + 16384` 决定 write 路径最低可达 16385 块（64 MiB+1 块）——64 MiB 水位理论可达待实测，32 MiB 水位（8192 块）低于预检底线数学上不可达。s9r5 修正轮排入批 A。
- **低水位 commit 开销真实放大**：元数据块/commit 512 水位 33.5、128 水位 161.5（约 5 倍）、72 水位 81.4；commit_ms 45→85→40。free 空间碎片化迫使单事务元数据链变长。
- **双相背景测量分离出两种消耗**：fill 刚结束的 early 相三水位均 20～50 块/5s（填充触发的短暂 commit 反应）；settle 后的持续相 512 水位 25 块/5s、128 水位 353 块/5s、72 水位 0 块/5s。
- 128 MiB 目标的末段少 353 块，72 MiB 目标末段两个端点的空闲数相等。没有该 5 秒窗口内按进程记录的写入、分配和释放，无法从端点相等判定有后台写遭到拒绝。
- probe 在三水位全部 errno 0：小文件 create/write/fsync/del 在 72 MiB 水位仍完全正常，rdonly=0，无事务毒化。
- 填充速率 687 MiB/s（61101 MiB/88.9s）。wall_ms 总计 208.5 秒，清理 4.2 秒完整恢复。
- 轮次教训：wait 步在 done 状态下立即返回导致 tour 提前结束、round 提前 teardown；report 依赖 xoutbox 步在收尾前及时取回（本次成功），后续轮次 wait 步数应按状态机预期时长下限配置或使用条件等待。

`kernel-12377-sdp1-s9r5` 使用五个目标水位，在首档末次观测中止。清理耗时 9.7 秒，报告记录空闲数增加 15,637,722 块，unlink_errors 为 0。s9r6 也在首档中止。原因见第 9 节。

## 9. 512 MiB 目标的三个连续观测区间

重读 `docs/progress/evidence/k90auto/kernel-12377-sdp1-s9r{4,5,6}/run/outbox.bin` 的 `background-early` 与 `background` 两条原始记录。下表用相邻两次读数相减，单位为 4096 字节的块。填充结束后先等待 5 秒，再开始表内的三个区间。中段含报告输出和设置的 20 秒等待，故总时间约 30 秒。

| 轮次 | 早期 5 秒净减少 | 中段净减少 | 末次 5 秒净减少 | 全窗净减少 | 末次结束时实际可用 | 末次判定 |
|---|---:|---:|---:|---:|---:|---|
| s9r4 | 50 | 22460 | 25 | 88.03 MiB | 424.83 MiB | 继续 |
| s9r5 | 139 | 11602 | 9976 | 84.83 MiB | 428.91 MiB | 中止 |
| s9r6 | 38 | 19405 | 2485 | 85.66 MiB | 427.31 MiB | 中止 |

三轮的净消耗量接近，分布在不同区间。s9r4 的中段消耗最高，末段只少 25 块。程序只对末段检查 `drop_blocks > 512`，因此 s9r4 进入操作序列。s9r5 紧接上一轮大文件清理，s9r6 与之相隔数小时。该时间差和最后 5 秒的读数不足以证明上一轮删除引起本轮消耗。

`apfs_container_space` 向 statfs 返回 Data 卷的可用块数，`apfs_wtx_free_blocks` 从空间管理器空闲计数扣除固定的 256 块。在观测范围内，`wsp_mark` 分配块会减少此计数，释放块会增加。因此单纯释放旧块无法解释净减少；分配对象可以是数据或元数据。同时发生的释放会抵消一部分分配。

`wstats` 的块数累计成功提交写出的块，包含检查点。它不标记文件、调用进程，也不会把每一块区分为新增分配和覆盖。测试程序将各 CPU 的 user、nice 和 system tick 分别累计，s9r5 末段 user 与 system 合计为 96.4 tick/s，IPI 为 5138.6 次/s。要区分分配者，仍需同一时段的分配和释放块数，并关联具体事务、文件或调用方。[容量统计](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_sync.inc) · [空间管理](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_wspace.inc) · [事务提交](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_wtx.inc)
