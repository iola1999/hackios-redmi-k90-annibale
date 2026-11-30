# 性能采集方案三项可行性只读分析（题 5）

跟进：`docs/analysis/2026-11-30-ro-perf-capture-plan.md` 缺口 1、2、4（跳过缺口 3：静态二进制无法分辨其归属运行分支，该问题本质上依赖运行时链路，注明即可）。适用版本：iOS 26.6.2（23G90）用户态与当前项目仓库状态；分析日期：2026-11-30。范围：只读分析，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-5/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话独立复核两条：

1. `git show fcfe752`（顶层，2026-11-09）确为 redwood→annibale 改名提交；两个子模块对 `REDWOOD_PASS_LOG`／`ANNIBALE_PASS_LOG` 的 `git log -S` 均无命中。复核成立。
2. Preferences 二进制 `strings` 核对：`settings-navigation://com.apple.Settings.` 前缀恰好 44 条、含 Search 条目；`prefs:root=` 无命中。复核成立。
3. 入库前主会话另行核对：顶层与两个子模块 `git log --all -S PASS_LOG` 只命中顶层的文档提交；工作区里没有 `.userland.git`；userland 的 `tools/mesa/rebase-26/0008-u-trace-annibale-pass-times.patch` 只实现 `ANNIBALE_PASS_TIMES`。第 4 节结论成立。

## 2. 进入设置搜索页（已确认可执行，有前提）

`settings-navigation://com.apple.Settings.Search` 等 44 条 URL 全是面板导航地址：打开的是「搜索」设置面板这个普通列表页，不会激活搜索框、弹不出键盘。`prefs:root=` 形式字符串在 iOS 26 的 Preferences 二进制中已不存在。

可行路径是纯触摸：`trollstorehelper open com.apple.Preferences`（`tools/k90auto/cycle.py` 现行用法）→ 点根列表底部的搜索框。证据是旧轮 ax dump：不开 accessibility 时 `UISearchBarTextFieldLabel 搜索` 也能被 ui.py 读到，位置 y≈0.94 首屏可见，可直接 `anntouch tap 0.5 0.94`。文本输入能力对 G35 不构成阻塞（批 29 原现象就无文本输入）。

不确定项：开机首开在现行画布是否必落根列表、键盘精确几何，第一轮需截图核校。

## 3. CA_DUMP_BACKDROPS（机制已确认，可用性未实测）

QuartzCore（`out/ida/ro-2026-11-30/t4/QuartzCore.flat.i64`）有 353 项调试变量名表（0x1e61fede8），集中读取函数 `sub_183F99EC4` 前 260 项按布尔、后 93 项按浮点读入平行数组。`CA_DUMP_BACKDROPS` 是第 274 项＝浮点索引 14，值存于 0x1ecd99320，语义为帧数倒数。

捕获函数 `sub_183F2AE04` 在该值非零时把 backdrop 表面命名 `backdrop-0x%lx[_%s]` 并调导出函数写 PNG（文件名形如 `ca-image-%03d-%s-%d.png`，落 confstr 临时目录或 `/tmp`），`end_rendering` 每帧递减计数。真机可用性未实测，需一轮 `CA_DUMP_BACKDROPS=20` 验证 `/tmp` 落盘。

## 4. ANNIBALE_PASS_LOG（实现不可考，需重写）

原名 `REDWOOD_PASS_LOG`，c7 轮（2026-11-02）与 fp16 轮（2026-11-05）真机实际用过并产出附件表/writeMask 读数（附件表例：颜色 0 BGRA8Unorm（80）1206×2622 Load/Store、颜色 1 RGBA16Float（115）DontCare/Store）。2026-11-09 顶层提交 `fcfe752` 改名为现名，配套用户态提交 `51deaf6`。

但两个子模块全部历史（`git log -S` 四个变体）与当前构建的 libannibaleair.dylib 均无该字符串：实现从未进入可考历史。userland 仓库经 `.userland.git` 迁移快照与开源 squash 两次压缩，原始细粒度历史不在工作区。结论：实现随本机构建丢失，需按 `docs/analysis/2026-11-02-120hz-after-gpu-clock.md` 第 66 行的语义在 Mesa/AIR 层重写。

## 5. 方法学注意与统计

capstone 线性扫描对 arm64e 共享缓存抽出库覆盖率只有约 9%（数据岛导致失步），阴性结果不可信，本题结论全部以 IDA 的 xref 为准。后续离线扫描应改用定长指令逐字解码（参照 `out/ida/ro-2026-11-30/dsc_xref.py`）。

统计：已确认 17、推测 7、缺口 8（按条目未去重）。IDA：`t4/QuartzCore.flat.i64` 会话已关闭未保存。
