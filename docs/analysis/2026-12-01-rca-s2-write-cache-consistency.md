# S2 异常复位与写缓存一致性根因排查（2026-12-01）

适用版本：分支 k90-port 当前工作树。详细出处见 `out/rca-2026-12-01/s1/notes.md` S2 节。

## 1. 结论（已定因，设计取舍待用户确认）

元数据一致性链完整；剩余问题是文件数据页原位覆写不具备掉电原子性，以及 loader mailbox 非 native 写路径的非易失性保证尚未确认。

## 2. 现象与已有记录

- 常规文件系统写路径没有生产者设置 `B_FUA` 标志。

## 3. 根因与证据链（已确认）

- commit 先执行 `apfs_wio_drain()`，等待全部数据写完成。
- 数据写等待超过 2000 ms 时返回 `ETIMEDOUT`，不进入 commit。
- commit 落盘顺序为「新块/检查点对象/checkpoint map → flush → 容器超级块 → flush → block zero」。
- flush 走 `DKIOCSYNCHRONIZECACHE`。
- UFS 原生 `ufshc_sync_cache()` 已实现。
- 命令白名单在案。
- `B_FUA` 传输能力已存在。
- `WRITE(10)` FUA 位按 `buf_flags & B_FUA` 设置。
- 该逻辑实现位于 `annibale_ufshc_rw.inc:220-222`。
- 普通 APFS commit 的正确性依赖显式 `SYNCHRONIZE CACHE` 排序，逐写 FUA 不参与该路径。
- panic/loader 轮询写路径始终使用 FUA。
- panic/loader 轮询写路径在结尾追加 cache flush。
- 文件数据页存在原位覆写路径：`vnop_blockmap()` 对已分配 extent 直接映射写。
- pwrite/MAP_SHARED 原位改写不具备掉电原子性。
- 异常复位可能留下同页新旧字节混合。
- 上述剩余一致性边界与 backlog 原文一致。

## 4. 推测

无

## 5. 已排除的原因

无

## 6. 修复方向

- 若接受当前设计，常规写不强制 FUA，commit 继续依靠显式 cache flush。
- 若要求原位数据页掉电原子性，需推进数据页 CoW 与延迟复用；这属于更大的格式与性能改动。

## 7. 缺口与所需条件

- 用户决定项：是否接受「常规写不强制 FUA，commit 靠显式 cache flush」。
- 该项已列 needs-user 候选。
- loader mailbox 非 native 写路径无 FUA 表达，能否保证写入非易失介质需按 loader Block I/O 契约另行确认。

## 8. 轮次与产物

- 复核记录：`annibale_ufshc_rw.inc:220-222` `WRITE(10)` 与 `fua ? 0x08 : 0x00` 逐字核对一致。
- 复核记录：全仓库无 `buf_markfua()` 上层生产者一项由子 agent 静态检索得出。
- 复核记录：主会话抽查 APFS 目录无 `B_FUA` 命中，结果一致。
- 本轮产物为静态复核记录；详细出处为开头所列 notes。
