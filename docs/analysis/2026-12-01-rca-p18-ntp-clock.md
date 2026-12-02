# P18 网络校时与时钟根因排查（2026-12-01）

跟进：docs/backlog/platform.md P18。适用版本：分支 k90-port 当前工作树。分析范围：静态+批 29 进程快照。逐条出处见 `out/rca-2026-12-01/p17/notes.md` P18 节（已确认 9/推测 3/缺口 3）。

## 1. 结论（已定因：NTP 校正永不持久化）

开机时间有 RTC+persist ats 来源且链路正确，timed 真机实证在运行（批 29 快照 pid 40 uid 266），但 `GenericARMPE::setGMTTimeOfDay` 只写内存 `gBootEpoch`（`GenericARMPE.cpp:403-411` 逐字核实：`gBootEpoch = secs - uptime` 无任何介质写回）——NTP 校正重启即回退，且 timed 是否真正完成过 NTP 校时无证据。

## 2. 现象与已有记录

timed 是否运行的原缺口经批 29 快照消除。rtc 相关内核补丁复查均不触碰 time-of-day/持久化路径，无干扰。

## 3. 根因与证据链（已确认）

setGMTTimeOfDay 函数体全文核对：只更新 gBootEpoch/gBootEpochKnown 两个内存变量，无 persist/nvram/RTC 写回。

## 4. 推测

持久化三选一：`persist/time/ats_*`（与 Android 共享需内核新增 ext4 写）vs `darwin_nvram`（已有写回通道）vs PMK8550 RTC 直写（影响 Android 基线）——需用户决定（已列 needs-user）。

## 5. 已排除的原因

「timed 未运行」——快照排除；「补丁干扰时钟路径」——复查排除。

## 6. 修复方向

按用户选定介质实现 NTP 偏移持久化（只描述不实现）。

## 7. 缺口与所需条件

UDP 123 出站、校时前后误差变化、重启后误差量三项观测——纯观测轮成本最低优先排。

## 8. 轮次与产物

notes：`out/rca-2026-12-01/p17/notes.md`。复核记录：`GenericARMPE.cpp:403-411` 函数体逐字核对一致。
