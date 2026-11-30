# 开发轮拔线复位线索只读分析

适用对象：K90 开发轮（loader 经 USB 启动内核）拔线后数秒复位问题。分析日期：2026-11-30。范围：xnuloader 与内核源码、`docs/progress/evidence/k90auto/` 下 s2b、s2r、s2s 三轮主机命令记录与设备日志、批 29 文档既有结论。本题是纯源码与日志分析，未使用 IDA，未接触设备。

## 1. 核对

1. 主会话直接读 `loader_06_usb_entry.inc` 1004～1021 行：USB 断线分支只更新 `usb_connected`、清零未执行命令、把 owned 传输记录标为不可交付，随后 return，没有复位动作。与 notes 一致。
2. 主会话直接读 `loader_04_fault_payload_nvram.inc` 45～55 行：`wdt_pet()` 在 `running_live != NULL` 时刷新 `host_last_cmd`，并在 fastboot 驻留或主机静默未满阈值时喂狗。与 notes 一致。
3. 主会话直接读 `loader_05_layout_run_kernel.inc` 647～651 行：`hv_wdt_pet=1` 只在 `wdt_armed` 成立时追加。与 notes 一致。

复核原文见 `out/ida/ro-2026-11-30/b2-8/review-main.md`。

## 2. 结论摘要

s2b 与 s2r 都是在 Fastboot 仍回答 `result: running 0 0` 后失去 USB 应答，重新出现时回答 `result: idle`。这说明设备完成了复位并重新进入 loader，单纯断开 USB 不能解释状态变化。

两轮内核命令行都带 `hv_wdt_pet=1`、`battery=1`、`battery_trace=1`。`hv_wdt_pet=1` 由 loader 仅在 Haven 虚拟看门狗已成功启用时注入，因此两轮都有内核侧每 10 秒喂狗路径。

PMIC PON 记录中的相关复位类型是 `PS_HOLD@RESET type HARD_RESET fault none`，属于 SoC 主动复位记录，没有 PMIC fault 码。现有记录不能给出墙钟时间。

xnuloader 的 USB 断线分支只更新 `usb_connected`、丢弃未完成命令并把在途传输标为不可交付，没有直接调用 `reboot()`、`psci_reset_attempt()` 或关掉看门狗。源码内没有「拔线后数秒主动复位」的明确实现。

## 3. 候选复位路径表

| 候选路径 | 触发条件 | 与秒级拔线复位的匹配 |
|---|---|---|
| Fastboot `reboot`／`oem reboot` | 主机显式发命令 | 不匹配。拔线后主机无法再发命令 |
| fallback 120 秒静默复位 | 内核已返回并进入 fallback，120 秒无主机命令 | 不匹配。失联前仍是 running，时间只有数秒 |
| USB 端点隔离后立即复位 | 已处于 fallback 且端点隔离 | 不匹配。运行中的内核不处于 fallback |
| UEFI 同步异常／SError | CPU 异常进入 loader handler | 弱。正常计时下 handler 提供最长 300 秒 USB fault 服务；数秒复位只在计时异常、嵌套异常或异常发生在 handler 外时成立 |
| Haven 虚拟看门狗超时 | 停止喂狗 | 不匹配秒级；内核运行期间 loader 看守循环每 5 秒喂狗并刷新 host_last_cmd，内核另按 `hv_wdt_pet` 每 10 秒喂狗 |
| 专有 USB device 固件／DWC3／hypervisor／平台电源 | 活跃 Fastboot 链路被物理断开 | 当前最能解释现象的方向，无源码级直接证明，属推测 |
| 电池线程拔线后采样或写充电参数 | 每 5 秒采样并经 ADSP pmic_glink 写参数 | 不能排除。s2b 复位窗口收敛到 18:15:43～18:15:48，正好覆盖第一次可能看到拔线状态的采样；但 s2b 版本的限值不随充电器类型改变，周期性写入在插线状态已长期重复 |

已核对的关键事实：启动内核前 loader 把看门狗咬合时间改为 60 秒；内核看守循环每 5 秒调 `wdt_pet()`，每轮还调 `usb_poll_command()`。项目既有 USB 调试分析记录同一结论：XNU 运行期间仅 USB 失联不会自然进入静默复位。

USB 开发轮与独立轮的关键差异：`oem run` 返回后只在失败时置 not-started，成功返回时保留内核最后一帧，不按内核 poweroff/restart intent 自动复位；一次性菜单启动路径才会在 RESTART 调 `reboot()`、POWEROFF 调 `PSCI_SYSTEM_OFF`。这造成「iOS 主动关机／重启之后」的差异，但不能解释运行中拔线。

电池侧事实：电池线程每次采样读 DWC3 的 `DCTL` 与 `DSTS`。新版电池逻辑按充电器类型决定限值，UNKNOWN 为 100/100 mA，SDP 为 500/500 mA；电脑 USB 拔开后类型回到 UNKNOWN，下一次采样可能写一组新限值。v0.2.5 每次固定按 charging enabled 控制，未按拔线后的类型重算。

## 4. 基本排除或弱匹配

1. 主机静默 180 秒停止喂狗不匹配秒级复位，且内核运行期间 loader 会刷新 `host_last_cmd` 并喂狗。
2. fallback 120 秒复位要求内核已经返回，失联前未处于该状态。
3. iOS panic、正常关机或正常重启会先经 `loader_return` 改变 loader 状态；USB 开发轮返回后仍等待主机，不会自动整机复位。
4. 电源键加音量减在 s2r 中只是输入事件，buttons 驱动没有复位动作。

## 5. 推测

最优先推测：专有 USB device 固件、DWC3 传输状态或 hypervisor／平台电源逻辑在活跃 Fastboot 链路被物理断开时触发系统复位。它符合时间快、无 panic、无 loader return、PS_HOLD HARD_RESET 的组合，也符合开发轮与独立轮的差异。

次要推测：电池／ADSP 充电控制仍可能参与。s2c 轮 `cmd-12.log`～`cmd-46.log` 中嵌有 base64 分块的 `/private/var/root/battery-trace.log`，子题 agent 已无损重建到 `out/ida/ro-2026-11-30/b2-8/battery-trace-s2b-reconstructed.log`（1664 行，SHA-256 `444a3ea963593431a050c3b392e8fd1871dc734120663513a5d37be981c0a701`）。重建记录显示 18:15:43 的最后一次成功样本仍读到 VBUS 5.061 V、SDP 类型和 USB host link；下一按 5 秒周期的样本约应在 18:15:48，文件没有该样本。复位窗口因此收敛到约 18:15:43～18:15:48，既可能是第一次拔线后采样或写入触发，也可能在采样前已被 USB／平台路径复位。s2b 当时还没有后来按充电器类型改限值的逻辑，不能用现行类型表直接套到 s2b。

UEFI 异常路径不能完全排除：若异常发生在专有固件内部或嵌套发生，最终可能走 `psci_reset_attempt()`，但现有日志没有留下 `UEFI EXCEPTION` 或 `firmware-fault`。

## 6. 缺口

1. s2b 拔线前的连续快照缺失，`run/s564.log` 不在目录中。
2. s2r 的 `/private/var/root/battery-trace.log` 没有取回。s2b 的同名文件已从 s2c 轮的 base64 分块重建，但重建记录在最后样本处中断，复位瞬间的 MCA 写入结果仍不可见。
3. PMIC PON FIFO 没有时间戳，不能凭顺序定论。
4. 批 29 所述 v0.2.5 独立启动拔线测试没有记录线缆类型、是否枚举过 xnuloader、是否先有 Fastboot 流量，对照实验变量未受控。
5. 没有 loader 侧的持久故障标记；若异常发生在专有固件或 hypervisor，loader 日志随复位丢失。
6. 未分析专有 `UsbfnDwc3Dxe`、`UsbDeviceDxe`、hypervisor 或 kernelcache 二进制。

## 7. 下次真机复测判据

先做受控对照：同一内核、同一 rootfs、同一 cmdline、同一 USB 端口与同一主机，变量一次只改一个。

1. 对照一：开发轮 `oem run` 拔电脑 USB，对比同一构建的菜单独立启动接同一电脑并确认枚举后再拔。只有开发轮复位则变量在活跃 Fastboot 流量或 `oem run` 状态；两者都复位则变量在 USB device 链路或平台固件。
2. 对照二：同一独立启动分别接电脑 USB 与只供电充电器后拔线。只有电脑 USB 复位则 VBUS 消失本身可排除。
3. 对照三：开发轮在内核稳定后停止所有轮询静置 2 分钟再拔线，对比保持高频轮询与大文件传输再拔线。静默轮不复位而传输轮复位则重点查专有 USB 传输完成与 DMA 回收。
4. 对照四：同一构建分别以 `battery=1` 与 `battery=0` 启动并拔线。`battery=0` 连续不复位而 `battery=1` 可复现，则电池线程、SPMI 或 ADSP MCA 路径升级为主方向。

时间测量不要依赖 USB 重新枚举：拔线后用外部录像记录黑屏、关机、logo 或菜单出现时刻，并分别按 10、30、70、200 秒延迟重新插线。秒级复位支持直接平台路径，30～70 秒才需要重新评估看门狗类路径，180 秒以上才符合主机静默路径。

复测结束后的下一次开机必须先取 `/private/var/root/battery-trace.log` 再做其他写操作。若复位前没有出现 type 0／chgr 7 后的样本和写回，电池写限值路径在时间上不成立；若出现完整写回序列则需要优先审查 MCA 写入。

可在 loader 中加入持久标记后再复测：USB disconnect event、owned IN/OUT 状态、UEFI exception type/ESR/ELR、进入 PSCI reset 前的调用点写入 PMIC SDAM 或其他复位后仍可读取的位置。PMIC PON 判读时先保持拔线状态直到屏幕出现菜单或 loader 画面再插线，把 HARD_RESET 自动开机与 USB_CHARGER 插入开机的顺序分开。

## 8. 统计与产物

- 已确认 5 组、推测 3 组、基本排除或弱匹配 4 组、缺口 6 条；notes 在 `out/ida/ro-2026-11-30/b2-8/notes.md`。
- 主会话复核记录在 `out/ida/ro-2026-11-30/b2-8/review-main.md`。
- 本题未使用 IDA。
