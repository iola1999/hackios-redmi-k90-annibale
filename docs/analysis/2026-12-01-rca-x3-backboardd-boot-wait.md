# X3 backboardd 开机约 8.4 秒静默根因排查（2026-12-01）

跟进：第五组（11-30 handoff 遗留「s1a A/B 实验」）。适用版本：分支 k90-port 当前工作树（12377-sdp1）。出处：`docs/analysis/2026-11-30-ro-freeze-sample-analysis.md` §3、`out/rca-2026-12-01/x3-research.md`、s1aa 轮。

## 1. 结论（主线程采样位置已确认，等待对象未知）

s1aa 静默窗内 15 个 backboardd 主线程样本都位于 CFRunLoop 的 mach_msg 接收路径。现有栈无法识别随后到达的消息或发送进程，也没有给出 SpringBoard 对该时间窗的因果贡献。

## 2. 现象与已有记录

s2b：17:28:37.997 `start Accessibility...` → 17:28:38.357 `Accessibility ready in 0.360319s` → 17:28:38.360 `startup complete`；静默 17:28:42.101→51.343 计 9.24 s，其中到 boot logo 撤下正好 8.41 s。s2d 同构（静默 11.2 s）。s1aa（2026-12-01）：静默 00:27:16.812→00:27:26.661 计 9.85 s，形态一致。

## 3. 根因与证据链（已确认）

s1aa 实测证据（watcher 方法，见 `out/rca-2026-12-01/x3-research.md`）：

- 覆盖：15 个 `dump backboardd` 样本落入静默窗（墙钟 18.7～25.96 s vs 窗口 16.81～26.66 s），超设计预期 5～9 个；另有恢复后对照样本。
- 栈形：主线程 tid 290 全部 176 次捕获（含 ring 重叠重复）呈现同一 bt——`_mach_msg2_trap` ← `_mach_msg_overwrite` ← `_mach_msg` ← CoreFoundation+0x65374 ← CoreFoundation+0x2f310 ← CoreFoundation+0x2e54c ← exec+0x30788 ← dyld start。
- 关键对照：CoreFoundation+0x65374 与 b2-9a 已符号化的「主线程 CFRunLoop 空闲等消息」签名同偏移（`out/ida/ro-2026-11-30/b2-9a/symbolized.pkl` 体系）；链中无任何 xpc_connection_send_message_with_reply_sync、dispatch_sync 或 libdispatch 同步原语帧。
- 状态：186 次 WAITING(state 1)、1 次 RUNNING 采样噪声，wait event 0——mach_msg 接收等待的典型形态。
- axbundle 加载 0.33～0.36 s 完成、整体启动 1.1～1.2 s 的既有实测推翻「加载 axbundle 花 8.4 s」原始记录。

推断链：dyld start → main 二进制单帧 → CoreFoundation 三帧 → mach_msg 接收，是 main() 进入 CFRunLoop 主循环的标准形态；主线程在静默期执行的是正常 runloop 空转等待，记录在 9.85 s 后恢复输出。对应事件尚未辨认。

## 4. 推测

可能在等 SpringBoard 产生的事件，也可能在等其他消息源。要区分，需将恢复时收到的消息与发送端事件按时间核对。

## 5. 已排除的原因

- 「axbundle 加载耗时 8.4 s」：两轮 0.33～0.36 s 实测直接排除。
- 主线程同步 IPC 阻塞（xpc 同步/dispatch_sync）：s1aa 全部样本无此类帧，排除。
- 主线程 CPU 空转或死循环：state 持续 WAITING、单一栈形，排除。

## 6. 修复方向

暂无依据修改 backboardd 主线程。SpringBoard 开机阶段的文件 I/O、图像解码和同步等待可独立测量。

## 7. 缺口与所需条件

- 可选收尾：exec+0x30788 反编译核对（backboardd.i64 已在 `out/ida/ro-2026-11-30/b2-9c/`）。
- SpringBoard 开机链耗时分解属新课题，不在本题范围。

## 8. 轮次与产物

- `kernel-12377-sdp1-s1aa`（2026-12-01）：watcher 触发式采样首轮即成功；产物含 cmd-*.log 20+ 次 dump 原始行、`out/rca-2026-12-01/x3-watcher.py`（可复用触发采样器）、`x3-watcher-run.log`。
- s1ab（A/B 第二轮）失去执行必要：首轮样本覆盖与一致性已满足判据（同一问题不堆轮次）。
- 静态出处：`docs/analysis/2026-11-30-ro-freeze-sample-analysis.md` §3、`out/ida/ro-2026-11-30/b2-9c/`。
