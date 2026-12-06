# S18 可写 APFS 接管 /private/var 根因排查（2026-12-01）

适用版本：分支 k90-port 当前工作树。详细出处见 `out/rca-2026-12-01/s1/notes.md` S18 节。

## 1. 结论（已定因，剩余为按需功能补齐）

主功能已落地；剩余明确根因是 write_gen 写侧递增缺失与 readdir 续读未实现稳定游标。

## 2. 现象与已有记录

- 可写 APFS 接管 `/private/var` 的主功能已落地。
- 孤儿文件语义已具备主要部分。

## 3. 根因与证据链（已确认）

- write_gen 读取侧已补齐：`apfs_vnops.c:423` 上报磁盘 inode 的 counter。
- 该读取侧修复解决了 E5RT 缓存指纹 getattrlist `EINVAL`。
- 写路径从未递增 `write_generation_counter`。
- 文件内容或属性变化后，上报值保持原值。
- E5RT 等缓存消费者无法仅凭该字段发现文件已变化。
- readdir 续读是位置模拟，未实现稳定游标。
- readdir 续读把 `uio_offset` 当作合成 dirent 流字节位置。
- readdir 每次从头扫描并跳过已输出前缀。
- 该实现位于 `apfs_vnops.c:925-987`。
- 目录并发增删 rename 时可能重复或遗漏。
- 大目录多次读取复杂度接近平方级。
- 当前不支持 `READDIR_EXTENDED`。
- 当前不支持 `REQSEEKOFF`。
- 孤儿文件语义已具备 `an_orphan`。
- 孤儿文件 getattr 返回 `nlink=0`。
- 孤儿文件 inactive 回收已具备。
- 已打开文件被 rename 替换后，两个 inode 的链接数和内容已在 K90 核对，见第 10 节。
- 最后一个硬链接删除后，描述符仍可读写，见第 10 节。
- 孤儿文件剩余按需边界包括崩溃后 private dir 清理。

## 4. 推测

- K90 创建、写入、截断和三组映射的公开计数均为 0，见第 11 节。

## 5. 已排除的原因

无

## 6. 修复方向

- 若 E5RT 缓存正确性依赖 write_gen，建议直接修复写路径递增。
- 若 readdir 需长期承载系统目录，建议实现稳定游标。
- 孤儿文件语义按需复核崩溃后 private dir 清理。

## 7. 缺口与所需条件

- 用户决定项：write_gen 递增是否列必须修复。
- 用户决定项：readdir 是否接受当前位置模型。
- 只服务启动期/小目录时，readdir 稳定游标可暂缓。
- 长期承载系统目录时，建议 readdir 使用稳定游标。
- 上述两项已列 needs-user 候选。
- 硬断电抽检需有人看守，不纳入无人值守轮。

## 8. 轮次与产物

- 真机轮设计（语义抽检）：write_gen 创建后分别执行 pwrite/truncate/setattr/setxattr。
- write_gen 抽检随后读 getattrlist，看计数是否递增。
- 真机轮设计（语义抽检）：readdir 使用数千条目与小 buffer 多次读取。
- readdir 抽检同时执行并发增删。
- readdir 抽检统计重复与遗漏。
- 最后关闭后的私有目录回收尚缺独立测量。
- 复核记录：`apfs_vnops.c:423` `va_write_gencount` 上报行逐字核对一致。
- 复核记录：写路径 write_gen 零命中核对一致。
- 本轮为静态复核与语义抽检设计，真机抽检尚未执行；详细出处为开头所列 notes。

## 9. 目录续读的宿主对照

从当前 `apfs_vnops.c` 直接编译 `apfs_vnop_readdir_one`，以宿主函数代替用户缓冲区复制；每次调用沿用前一次的字节偏移，从第一项开始遍历。此对照只验证目录回调的续读逻辑。

- 固定 4096 个等宽条目，每次容纳 16 个，读完需要 256 次调用，共访问回调 526,591 次。这包括每次发现缓冲区已满的那一项。数字是条目访问次数，不能换算为设备 I/O 次数。
- 编号从 0 起，第一页结束于 15。目录保持不变时，第二页从 16 开始。在前缀插入一个等宽条目时，第二页从 15 开始，重复一项。在前缀移除一项时，第二页从 17 开始，漏掉一项。测试在两次读取之间更改目录，未引入线程竞争。
- 复算脚本为 `out/rca-2026-12-01/s18-directory-window.py`。真实应用是否要求跨目录修改的快照语义，需要按其使用的 API 和错误表现另行判断。

## 10. K90 普通文件的硬链接与替换

12 月 6 日在 K90 的 `/private/var/tmp` 创建独立临时目录，文件系统报告为 APFS。同一程序也在 Mac 的原生 APFS 上运行。两端均完成以下操作并退出 0，K90 上的临时目录和探针已清理。

- 打开文件后创建第二个硬链接，依次删除两个名字。打开描述符的链接数由 1 变为 2、1、0，inode 保持一致，删除最后一个名字后仍能读取、改写并读回一个字节。
- 使用新文件替换仍然打开的目标文件。旧描述符的链接数为 0，重新打开原路径得到新文件的 inode，链接数为 1。旧描述符写入后，新文件保留自己的字节。

本轮只核对进程能观察到的文件身份、内容和链接数。底层块回收及崩溃后清理另行验收。[测试程序](../../tools/k90auto/apfs-file-links.c)


## 11. 写入代数的卷能力与逐操作读数

同一 arm64 探针使用 `fgetattrlist` 查询卷的 `VOL_CAP_FMT_WRITE_GENERATION_COUNT`，再用 `FSOPT_ATTR_CMN_EXTENDED` 读取一个自建文件的 `ATTR_CMN_GEN_COUNT`。K90 的卷能力 valid 与 supported 位均为 0，14 次文件属性查询全部成功、全部返回 0。Mac 原生 APFS 上两个能力位均为 1。[探针源码](../../tools/k90auto/apfs-write-generation.c)

| 操作 | K90 | Mac 原生 APFS |
|---|---:|---:|
| 创建、首次写入、等长覆盖 | 0、0、0 | 1、2、3 |
| fsync、扩展、相同长度截断、chmod | 0、0、0、0 | 3、4、4、4 |
| 只读共享映射、解除映射 | 0、0 | 0、5 |
| 私有可写映射、解除映射 | 0、0 | 5、5 |
| 共享可写映射、解除映射、最终截断 | 0、0、0 | 0、7、8 |

Darwin 将 0 定义为无效代数。消费者可用同一文件的有效代数比较内容是否变化。APFS inode 的磁盘计数为 32 位；内核已能读取它，现有写入实现缺少对应更新。本试验仍缺 23G90 原生 APFS 的逐操作对照和实际 E5RT 消费者对无效代数的处理结果。[Darwin 属性契约](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/man/man2/getattrlist.2) · [Apple File System Reference，j_inode_val_t](https://developer.apple.com/support/downloads/Apple-File-System-Reference.pdf#page=76)
