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
- 孤儿文件剩余按需边界包括 rename 替换。
- 孤儿文件剩余按需边界包括 hard link。
- 孤儿文件剩余按需边界包括崩溃后 private dir 清理。

## 4. 推测

- 真机抽检中，创建后执行 pwrite/truncate/setattr/setxattr 时，静态预期 write_gen 不递增。

## 5. 已排除的原因

无

## 6. 修复方向

- 若 E5RT 缓存正确性依赖 write_gen，建议直接修复写路径递增。
- 若 readdir 需长期承载系统目录，建议实现稳定游标。
- 孤儿文件语义按需复核 rename 替换。
- 孤儿文件语义按需复核 hard link。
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
- 真机轮设计（语义抽检）：孤儿文件打开后 unlink。
- 孤儿文件抽检检查 `st_nlink==0` 与回收。
- 复核记录：`apfs_vnops.c:423` `va_write_gencount` 上报行逐字核对一致。
- 复核记录：写路径 write_gen 零命中核对一致。
- 本轮为静态复核与语义抽检设计，真机抽检尚未执行；详细出处为开头所列 notes。

## 9. 目录续读的宿主对照

从当前 `apfs_vnops.c` 直接编译 `apfs_vnop_readdir_one`，以宿主函数代替用户缓冲区复制；每次调用沿用前一次的字节偏移，从第一项开始遍历。此对照只验证目录回调的续读逻辑。

- 固定 4096 个等宽条目，每次容纳 16 个，读完需要 256 次调用，共访问回调 526,591 次。这包括每次发现缓冲区已满的那一项。数字是条目访问次数，不能换算为设备 I/O 次数。
- 编号从 0 起，第一页结束于 15。目录保持不变时，第二页从 16 开始。在前缀插入一个等宽条目时，第二页从 15 开始，重复一项。在前缀移除一项时，第二页从 17 开始，漏掉一项。测试在两次读取之间更改目录，未引入线程竞争。
- 复算脚本为 `out/rca-2026-12-01/s18-directory-window.py`。真实应用是否要求跨目录修改的快照语义，需要按其使用的 API 和错误表现另行判断。
