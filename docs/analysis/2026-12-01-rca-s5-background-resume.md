# S5 后台应用切回前台根因排查（2026-12-01）

跟进：docs/backlog/system.md S5。日期：2026-12-01。适用版本：分支 k90-port 当前工作树。分析范围：静态源码与既有真机记录复核。详细出处见 `out/rca-2026-12-01/g28/notes.md` S5 节。

## 1. 结论（无法定因：通用恢复链无缺陷证据，历史第三方应用证据不足）

设置应用在两次图标切回时均复用了后台实例。s11a2 的已安装应用清单给出 KumoneIOS 的 Bundle ID 为 `sb.moe.kumone-ios`，netm3 的进程采样也看到了应用。12 月 2 日用 sdp1 载荷两次发起打开该应用的请求，均未观察到可复用的前台进程。历史失败当时的启动来源、assertion 和 scene 回应仍不完整。

## 2. 现象与已有记录

- 11-24 真机对照中，已有后台 Preferences 进程两次从图标切回均恢复「通用」页面，PID、启动时间与 audit token 不变，第二次 scene valid=1、active=1、content=2、layers=1。
- 设置冷启动诊断轮已显示首页：PID 366、user_stop_count=0、scene valid=1、active=1、content=2、layers=1、finishedLaunching=1。
- 历史故障记录只有显示名 Kumone 与主程序名 KumoneIOS，缺少可定位的原始轮次与进程状态。

## 3. 根因与证据链（已确认）

- 23G90 原生启动分支静态闭合：finishedLaunching=true 走 `_queue_finishProcessLaunch:YES`，未完成走 `_executeBlockAfterLaunchCompletes:`，无进程才新建（`2026-11-12-app-foreground.md:15-25`）。
- RunningBoard 恢复链包含 assertion 获取、preventSuspend 变化、pid_resume 与 notify_resume_pid（`app-foreground.md:27-39`）。
- XNU pid_suspend/pid_resume 仍经权限与 MAC 检查后调 task_pidsuspend/task_pidresume，没有通用 resume 系统调用损坏的静态证据（`app-foreground.md:39`）。
- 系统应用同实例恢复已有阳性真机对照（`app-foreground.md:246-250`）。
- KumoneIOS 历史记录无 Bundle ID、后台启动请求、原始轮次、assertion、scene 回应或失败阶段 PID 状态（`app-foreground.md:5-9`、`157-162`）。

12 月 2 日 review1202 的两次打开请求均由 trollstorehelper 报告 opened。两份请求后的进程清单都没有 KumoneIOS；同窗口分别出现 PID 371、383 的 `load code signature error 4 for file "KumoneIOS"`。两次请求后截图 shot-00664、shot-00743 均停在桌面。该组读数将本次未打开的现象定位在应用开始加载到出现前台进程之间，尚不能解释历史已有进程无法切回的原因。

reviewg27 同一次留机期间，在截图确认的主屏第二页直接点按 Kumone 图标。点按后进程清单未见 KumoneIOS，截图仍是第二页。该窗口的日志也记录 KumoneIOS 载入错误，最后已回到桌面首页。对应文件为该轮 queries 目录下的 icon-page.jpg、icon-after.jpg、icon-after.txt、held-after.log 和 icon-return.jpg。

## 4. 推测

设置同实例恢复通过，说明系统应用的一般后台复用、assertion、resume 与 scene 激活链在当前构建可工作；历史第三方故障更可能与开机后台启动来源、启动是否完成、注册身份或 scene 状态有关。后续 APFS、渲染或启动链修复可能间接消除旧症状，但没有同应用同场景对照，不能据此下根因结论。

## 5. 已排除的原因

- 通用 pid_resume 系统调用损坏：静态链路与系统应用阳性对照均不支持。
- 原生启动分支整体缺失：finishedLaunching 三分支已静态闭合。
- 系统应用后台复用普遍失效：Preferences 两次同实例恢复已实测通过。

## 6. 修复方向

当前没有已确认的修复对象。先用同一开机对照补齐 KumoneIOS 或替代应用的启动来源、assertion、scene 与 PID 状态；若定位到 RunningBoard、FrontBoard 或 XNU 恢复语义缺口，再按原生契约修复对应层，不用强制重建进程或伪造 scene 状态掩盖问题。

## 7. 缺口与所需条件

- KumoneIOS 的 Bundle ID 已在 s11a2 的 `run/tour-xtshlist.log` 确认。netm3 的 `run/returned.log` 列出 KumoneIOS（PID 395），但该轮未成对记录图标切回前后的进程。待查开机后台启动发起者与 launch intent。
- 历史窗口缺 RunningBoard/FrontBoard 日志。
- 多任务卡片存在性与点选复用未测。
- 结束重启新实例与同实例复用未对照。

## 8. 轮次与产物

真机轮设计为同一开机对照：用已确认的 Bundle ID 识别 KumoneIOS；点击前记录 PID、启动时间、audit token、user_stop_count、scene 与启动来源；图标切回后在 +0.5/+3/+10 秒截图与取日志；再用多任务卡片对照点选，最后结束 P1 并重启 P2 对照新实例。产物为 `out/rca-2026-12-01/g28/notes.md` S5 节与本文档。复核记录：`2026-11-12-app-foreground.md:246-250` 阳性对照原文逐字核对一致。
