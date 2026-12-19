# 内核性能悬浮窗实现与验收（2026-12-19）

## 1. 本轮结果

内核、用户态和打包链路已完成性能悬浮窗。开发轮次通过 `fb_overlay=1` 默认开启，release 与日常载荷默认关闭，运行中保留 `kern.annibale.fb_overlay` 开关。

最终真机内核为 `xnu12377-fb-overlay6.bin`，SHA-256 `950cae71765279277eb9a4e1585e95e1062c9aa05825c97dbc730528eade9742`。根盘 SHA-256 为 `e4f343876935b9a5ba01c8080c59ce851321bac48f92138643eabb50d5647cfa`，`orientd` SHA-256 为 `6f79e585bd63b5d513586b1fdcba212e9066be0c2d6dfe00f79c0aec7c20b66c`。

## 2. 验证结果

- 宿主测试 `tools/tests/test-framebuffer-overlay.py` 成功，覆盖帧统计、镜像裁剪、旋转布局和渲染器。
- XNU 26 内核构建成功，`orientd` 用户态目标构建成功，`package.py` 的 launchd 缓存一致性断言通过。
- `fbov4` 启动巡回完成，渲染报告没有 `submissions closed`、fence timeout、GPU fault、panic 或缺帧记录。
- 王者荣耀验证中 `kern.annibale.fb_orientation` 从 1 变为 3，回桌面恢复 1；横屏画面里的悬浮窗方向与游戏文字一致。
- 运行时关闭后原区域无残留，重新开启后悬浮窗恢复。
- 桌面连续滑动读数 60～61，静止 5 秒回落到 10，符合 `fbov4` 的硬件锁存序列。

详细口径、开销数据和材料路径见[内核帧缓冲性能悬浮窗](../analysis/2026-12-19-framebuffer-performance-overlay.md)。

## 3. 性能结论

同轨迹开关对照中，悬浮窗使面板拷贝与合成阶段中位数增加约 0.25～0.48 ms/帧。120 Hz 下占单帧预算的 3%～6%。对照未出现稳定的 FPS 或触摸延迟回退；绝对帧率受电池约 42 °C、GPU 342 MHz 档和诊断日志参数影响。

严格性能测量前仍应关闭悬浮窗。日常 release 默认关闭符合这一定位。

## 4. 材料位置

- 最终轮材料：`docs/progress/evidence/k90auto/kernel-12377-fb-overlay6-fbov4/`
- 横屏查看图：`docs/progress/evidence/k90auto/kernel-12377-fb-overlay6-fbov4/run/smoba-landscape2-view-ccw.jpg`
- 开关对照：`fps6-off-crop.png` 与 `fps6-on-crop.png`
- FPS 对照：`fps6-active2-crop.png` 与 `fps6-idle2-crop.png`
