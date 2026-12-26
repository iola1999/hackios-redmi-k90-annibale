# S35 与巨魔打开 IPA 交接（2026-12-26）

**尚未上机。** 功耗优化会话仍在使用真机并需要启动旧内核，接手前先与该会话确认交接。日用 Data 卷保持原状。新内核一旦建立共享块，旧内核再写入或释放这些块可能损坏其他文件。上机前核实可恢复备份、常驻引导和其他会话的内核版本，优先用隔离卷验收。

## 1. 已完成

- [S35](../analysis/2026-11-16-apfs-write-path.md#52-共享-extent-和写时复制2026-12-26) 已实现物理 extent 引用计数、局部写时复制和最后一次引用释放。内核编译、2.15 GB 镜像克隆、断电模拟和文件系统检查通过。
- [UX-09、UX-15](../analysis/2026-11-30-ro-freeze-sample-analysis.md#73-原地打开与确认期间的文件访问) 已启用原地打开并接管系统交付的临时副本。巨魔构建及启动卷回读通过。macOS 宿主等待 65 秒后仍能读取，替换原件会中止安装。
- 变更未提交。分别基于内核 `9c4ad31d`、用户态 `82017b2`、TrollStore `4e6559f`。工作区另有并行改动。本轮三个子仓的独立差异、日志、内核、`root.apfs`、探针及校验和保存在本地 `docs/progress/evidence/s35-20261226/`。差异已写入工作树，无需重复应用。共享打包目录未改。

## 2. 接手顺序

1. 运行 `python3 tools/run-host-tests.py apfs test_wfs test-ipa-file`。本轮 14 项成功。先核对 [S35 验收条件](../backlog/system.md#1-当前批次)和[真机手册](../plan/device-test-playbook.md)。
2. 在确认可以启用共享块的环境中，用 [apfs-clone](../../tools/k90auto/apfs-clone.c) 的 `DIRECTORY clone 2053` 检查映射写、截断和删除。安装 2 GB 以上 IPA 时并行运行 `DIRECTORY watch 120`，记录小文件新建删除最长耗时及蓝牙进程是否重启。探针已在 Mac 运行，K90 版本只完成编译签名。
3. 用「文件」打开同一份 IPA，分别立即安装、等待两分钟后安装和取消。核对原件、临时文件、弹窗耗时及错误 166。需要分段日志时，构建巨魔设 `HACKIOS_IPA_OPEN_TIMING=1`，检查 `open-in-place` 或 `imported`。
4. [UX-03](../analysis/2026-11-09-safari-download-fileprovider.md#11-12-月-26-日-safari-下载-ipa-时的停顿ux-03) 仍待独立复测。Safari 收完响应至交付最终 URL 期间采集线程栈、卷锁等待和画面提交间隔，确认是否与 S35 同因。
