# ENG-15 多任务下的压缩与换页行为评估（2026-12-01）

跟进：docs/backlog/engineering.md ENG-15。适用版本：分支 k90-port 当前工作树（12377-sdp1）。完整数据 `out/rca-2026-12-01/eng15-research.md` 与 eng15r1 轮目录。

## 1. 结论

六个系统应用各打开约 20 秒，随后在多任务选择器持续滑动两分钟。手势期间最低采样可用内存为 6005 MB。基线至恢复的压缩、解压、换入、换出和 pageout 计数均为零；手势前至恢复，六应用的 PID 均保持一致。触摸期间最长锁存间隔为 55.569 ms。这次长间隔可排除内存压缩和换页的影响。[采集口径](2026-11-30-ro-perf-capture-plan.md#9-eng-15多任务下的压缩与换页行为)

## 2. 现象与已有记录

架构审查 §13 与路线图 §3.3 在案；低优先级表征测量项。采集设计见 `docs/analysis/2026-11-30-ro-perf-capture-plan.md` §9。

## 3. 根因与证据链（已确认）

`eng15r1` 实测证据（2026-12-01，`memorystatus_log_level=1`）：

- 峰值负载点（6 应用驻留+scrub 进行中）：`memory: free 1611, programs 3784, wired 2615 (66 surfaces 214), compressor 0 (holding 0) MB; available 5875`。
- 补采恢复点（静置数分钟后）：`free 1453, programs 3952, available 5907, compressor 0`；6 个应用（MobileSafari/Weather/Maps/Camera 等）全部驻留，无 jetsam kill。
- `vm_stat` 全开机累计：Compressions 0、Decompressions 0、Swapins 0、Swapouts 0、Pageouts 0、compressor 页数 0。
- hitch 交叉验证：同轮 worst 手势间隔 swap 2253（9 拍，P 93.4 ms+G 87.4 ms）发生在零内存压力窗口——这次长帧出现在累计压缩、换页均为零的轮次。
- 基线对照：开机后空载 `free 6591, available 9449`。

采样时可用内存高于 972 MB 和 486 MB 两个 jetsam 阈值。压缩活动以 vm_stat 累计量判断。

动作时长另以命令退出记录复核。设备端命令 17 执行了 20.729 秒，以退出码 2 结束（`run/cmd-17.log`）。`eng15r1-cycle.log` 保留了第 42 个 swipe 的结束记录与第 43 个动作的 `bad step "swipe"`。该命令时间包含解析及相邻动作等待。第一条 scrub 失败后 tour 停止，后续静置日志和累计 VM 计数无法补回原设计的两分钟持续手势。

## 4. 推测

原计划两分钟 scrub 的后段及更重负载是否达到内存压力阈值，有待测量。

## 5. 已排除的原因

- 内存压缩/换页参与多任务卡顿：实测全零活动排除。
- jetsam 杀进程导致应用重载卡顿：6 应用全程驻留排除。
- 观测工具缺失：`kern.annibale_memory` sysctl、`/usr/bin/vm_stat`、`/usr/libexec/jetsam_priority`、`/usr/bin/footprint` 全部真机验证可用（eng15-research.md §10 的四项待验证全部闭合）。

## 6. 修复方向

无需修复。若未来出现更大内存负载场景（更多应用或大型游戏），可用已验证工具链复测；eng15r1 证明观测通道完备。

## 7. 缺口与所需条件

此前单条命令达到参数上限，第一轮仅覆盖约 18 秒。12 月 6 日的两组实测均已覆盖两分钟输入和恢复采样，见第 9 节。此项验收限于规定的六应用负载。

## 8. 轮次与产物

- `kernel-12377-sdp1-eng15r1`：30 步 tour 执行至步骤 17 中止（截断事故），有效数据覆盖 6 应用加载+scrub1。
- 产物：轮目录 cmd-*.log、`out/rca-2026-12-01/eng15-research.md`（调研与判读表）、`out/rca-2026-12-01/eng15r1-cycle.log`。
- 补采：赛后经 rsh 直采 recover 状态 vm_stat/sysctl/jetsam_priority/footprint/ps，输出入轮目录 cmd 日志流。

## 9. 六应用驻留和完整两分钟滑动

正式测试依次打开设置、Safari、天气、地图、照片、相机，单项持续 20.7 至 21.1 秒，逐项返回桌面。相机预览报告 304 帧、交付 304 张图像后正常停流。截图确认进入多任务选择器后，设备执行 122 次往返滑动，退出码为 0。内核收到 244 个滑动，首末触摸相隔 120.873 秒，执行器用时 120.935 秒。

| 采样点 | 可用内存（MB） |
|---|---:|
| 启动六应用前 | 6403 |
| 进入选择器后、滑动前 | 6015 |
| 手势中最低采样值（第 104 秒） | 6005 |
| 手势末次采样 | 6009 |
| 回到桌面后 | 5973 |

手势中每约 8 秒采样一次。基线、手势中样本及恢复点的压缩器页数、压缩、解压、pageout 和 swapin／swapout 均为零。六应用及三个关键系统进程在手势前至恢复期间保持相同 PID，内核日志未报告 jetsam 杀进程。在按住屏幕期间，10,319 对相邻锁存可完整计时，最长 55.569 ms（7 拍）。

另一组将相机前台时间缩至约 4.3 秒，其余五应用各约 20 秒。内核同样收到 244 个滑动，持续 120.857 秒。手势中最低采样可用内存 5877 MB，最长触摸中锁存间隔 52.746 ms，压缩及换页计数也为零。[正式轮读数](../../out/eng15-six-apps.g2lzkKzh/results.json) · [短相机组读数](../../out/eng15-switcher.MbDervDt/results.json)
