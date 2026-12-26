# Wave 4 专题分析：#28 开放 Wi-Fi Captive Portal 全链路审计与 P27/P28 修复（2026-12-27）

日期：2026-12-27。适用版本：`hackios-xnu-kernel` `k90-port`（`a3147b27` 及之后）与 `hackios-xnu-userland` `k90-port`。分析范围：23G90 dyld 共享缓存反汇编、内核与用户态源码审计、ASan+UBSan 宿主回归；开放 AP 实机认证弹窗与 WPA/WPA2 混合路由器关联留待真机轮次验收。

## 1. 结论

GH #28 所需的内核开放网络明文关联已由 `a3147b27` 合入。本轮逐层核对 23G90 Captive Portal 链路，确认核心守护进程、Mach 服务、`captiveagent` 无状态探测、NECP 策略权限以及 `WebSheet` 拉起路径均无阻断；同时发现一处启动次序竞态，并在 `init.c` 补齐原生 POSIX 信号量 `"purplebuddy.sentinel"` 预创建。P27（98 信道 6 GHz 扫描泄漏与初始国家码等待）与 P28（`_buildRSNIE` 缺少 TKIP 能力位导致未发 `set 20`）的根因与修复同步记录于 [P3 Wi-Fi 分析 §15.2](2026-12-01-rca-p3-wifi-stability.md#152-2026-12-27-6-ghz-信道泄漏与初始国家码等待修复) 与 [§16.4](2026-12-01-rca-p3-wifi-stability.md#164-2026-12-27-23g90-_buildrsnie-tkip-组播拒绝根因与修复)。

## 2. 23G90 Captive Portal 端到端链路核对

| 环节 | 关键组件与核对结果 | 状态 |
|---|---|---|
| 内核开放 Wi-Fi 关联 | `a3147b27` 已实现 `ANNIBALE_STA_OPEN` 明文关联、`auth_lower=1/auth_upper=0`、跳过四次握手并走 `ath12k` `HAL_ENCRYPT_TYPE_OPEN` | 已核对，待实机复测 |
| 系统守护与 Mach 服务 | `mkjobs.py --rest` 已包含 `configd`（自动加载 `CaptiveNetworkSupport.bundle`）、`captiveagent`、`nehelper-embedded`、`nesessionmanager`、`symptomsd`、`mDNSResponder`、`trustd`、`nsurlsessiond` 与 `wifid`，零项在 `DENY` 列表 | 已核对 |
| `captiveagent` 探测沙箱 | 23G90 `captiveagent` 的 `CNCaptiveProber` 将 Cookie、URLCache、Credential 与 AlternativeServices 存储均置空，`_captiveagent`（uid 258）主目录 `/var/empty` 无写入需求 | 已核对 |
| NECP 与权限契约 | `necp.c` 直接通过代码签名 blob 检查 `com.apple.private.necp.match`（由 `MiniAMFI` 提供）；`kern_minimac.c` 已映射 `PRIV_NET_PRIVILEGED_NECP_POLICIES`、`DROP_ALL_BYPASS` 与 `SOCKET_DELEGATE` | 已核对 |
| WebSheet 触发与展示 | `CaptiveNetworkSupport` 在 `UIAllowed`（`0x29ff53a00`，前台为 Wi-Fi 设置或联网应用且未抑制）允许时经 `FBSOpenApplicationService` 启动 `com.apple.WebSheet`，由其激活 `SBSRemoteAlertHandle`（`CaptiveWebSheet`） | 已核对，待实机复测 |

## 3. `SetupAssistantCaptivePortalMitigation` 启动竞态根因与修复

反汇编 23G90 `CaptiveNetworkSupport`（`0x29ff5c034`）显示，门户探测在启动 `WebSheet` 前调用 `0x29ff621f0`（封装 `BYSetupAssistantNeedsToRun()`）与 `0x29ff620dc`（`MAEGetActivationStateWithError()`）。若前者返回需要运行且设备未激活（HackiOS 常态），`CaptiveNetworkSupport` 会触发 `SetupAssistantCaptivePortalMitigation`，拒绝拉起 `WebSheet`（日志 `WebSheet cannot be used in setup assistant mode anymore.`）并将该开放 Wi-Fi 加入不自动加入列表。

反汇编 `SetupAssistant`（`0x1baced3c4` 与 `0x1bacfeacc`）确认 `_BYIsLaunchSentinelSet()` 通过 `sem_open("purplebuddy.sentinel", 0)` 判定初始化已完成，而 `_BYSetLaunchSentinel()` 以 `sem_open("purplebuddy.sentinel", O_CREAT, 0444, 1)` 创建该命名信号量，平时由 `SpringBoard` 的 `-[SBSetupManager init]` 创建。若开机后 `en0` 关联开放 AP 并完成 DHCP 早于 `SpringBoard` 完成初始化，`configd` 会在信号量存在前触发上述抑制路径。

核对 XNU `posix_sem.c`（`L594`、`L683-772`、`L811-868`、`L954`）确认：ad-hoc 签名的 `init` 与苹果平台进程 `configd`/`SpringBoard` 的 `csproc_get_teamid()` 均为 `NULL`，共享同一全局命名空间；`mode 0444` 允许 uid 0 与 uid 501 读取并复用既有信号量；`sem_open`（系统调用 `268`）返回句柄索引（可为 `0`，失败为 `SEM_FAILED` 即 `-1`），`sem_close`（`269`）直接关闭句柄并保留内核缓存项。

本轮在 [libmini 头文件](../../hackios-xnu-userland/userland/libmini/mini.h) 与 [libmini 实现](../../hackios-xnu-userland/userland/libmini/mini.c) 补齐 `sem_open` / `sem_close` 封装，并在 [init.c](../../hackios-xnu-userland/userland/src/boot/init.c) 的 `restore_var()` 之后、`run_rc("/etc/rc")` 启动 `launchd` 之前新增 `configure_setup_sentinel()`：仅当 `/private/var/mobile/Library/Preferences/com.apple.purplebuddy.plist` 存在时预创建 `"purplebuddy.sentinel"`（`O_CREAT`、`0444`、`1`）并关闭描述符。

## 4. 验证与剩余真机验收

- 宿主回归：[init 哨兵测试](../../hackios-xnu-userland/tools/tests/test-init-setup-sentinel.py) 与 [TKIP 与扫描过滤回归](../../hackios-xnu-kernel/tools/tests/test-annibale-wifi-tkip-scan.py) 及全套既有 12 项 Wi-Fi 宿主测试与 `wpa-test`（195 项）均在 ASan+UBSan 下通过。
- 编译校验：`init.c` + `libmini` 的 arm64 静态链接（`-Wall -Wextra -Werror`）、`wifi/lx` 三个 C 文件的 `arm64-apple-ios16.5` 语法检查，以及 `annibale_apple80211.c` 的 XNU 12377 `arm64` `-Wshadow` 语法检查均通过。
- 待真机验证：开机日志确认 `init: purplebuddy.sentinel ready`、首次 Wi-Fi 扫描信道数不超过 38（CN 为 26，零 6 GHz 信道）、连接 WPA/WPA2 混合 TKIP 组播路由器正常完成 `set 20` 与四次握手，以及连接需门户认证的开放 Wi-Fi 后正常弹出 `WebSheet` 并完成认证放行。
