# 内核性能悬浮窗实现与验收（2026-12-19）

## 1. 本轮结果

内核、用户态和打包链路已完成性能悬浮窗实现与问题修复。开发轮次由 `cycle.py` 默认指向 `12377-fb-overlay7` 并携带 `fb_overlay=1` 开启，release 与日常载荷保持默认关闭且保留 `kern.annibale.fb_overlay` 运行时开关。

最终真机内核为 `xnu12377-fb-overlay7.bin`（内核提交 `4aae580f`，SHA-256 `56850863b25bdc78688611f6d6856100af60d18e2eb4245ffdf08b878af11711`），用户态提交 `35b0533`（`orientd` SHA-256 `6f79e585bd63b5d513586b1fdcba212e9066be0c2d6dfe00f79c0aec7c20b66c`）。

## 2. 第二轮修复与验证结果

在初版（`9974a515` / `fbov4`）基础上，本轮静态审计并修复了空帧强翻页、与 `fb_dpu_scale` 冲突、每帧抢占 `sensors_lck`、横屏整行中转开销、固定 48 帧队列低帧率拖尾、60～120 fps 柱图截断以及 3 项被破坏的内核宿主回归测试。

- 8 项内核宿主测试全部成功：`test-framebuffer-overlay.py`、`test-framebuffer-yuv-composite.py`、`test-fb-dpu-scale.py`、`test-fb-flip-rows.py`、`test-fb-scale.py`、`test-fb-island.py`、`test-annibale-gpu-dispatch.py`、`test-annibale-cpufreq.py`。
- XNU 26 内核构建成功，`fbov5`（`fb_src_tl=1`，冷机 38 °C）启动巡回完成，渲染报告无 `submissions closed`、fence timeout、GPU fault、panic 或 SpringBoard 重启。
- 静止设置页与控制中心连续截图像素变化为 `0.0`，FPS 正确归零；桌面静止因时钟图标秒针 10 Hz 刷新 190 行显示 10 fps，CPU 占用 7%～8%。
- 静止桌面执行 `sysctl kern.annibale.fb_overlay=0` 后 0.25 s 截屏即彻底无残留；桌面滑动瞬间拉升至 109 fps，0～120 fps 柱图层次清晰。
- 王者荣耀验收中 `kern.annibale.fb_orientation` 由 1 切到 3，横屏旋转正确；退回桌面恢复 1 且无残留。

详细口径、优化机理与材料路径见[内核帧缓冲性能悬浮窗](../analysis/2026-12-19-framebuffer-performance-overlay.md)。

## 3. 性能结论

在冷机 38 °C、`fb_src_tl=1` 剔除 VSync 等待的纯净对照中：

- 竖屏桌面翻页：`overlayAfterLayers()` 净耗时中位数 **0.050 ms/帧**（p90 **0.073 ms/帧**），无变化帧仅 1 µs；整条拷贝+合成路径 p90 净增约 0.064 ms，占 120 Hz 单帧预算不到 1%。
- 横屏王者荣耀（440 行覆盖）：`overlayAfterLayers()` 净耗时中位数 **0.077 ms/帧**（p90 **0.109 ms/帧**），含游戏画面波动的整条拷贝+合成增量约 0.08～0.33 ms/帧。

严格帧率基线对比前仍建议关闭悬浮窗；日常 release 默认关闭。

## 4. 材料位置

- 最终轮材料：`docs/progress/evidence/k90auto/kernel-12377-fb-overlay7-fbov5/`
- 纯净耗时汇总：`ab-portrait-summary.json` 与 `ab-landscape-summary.json`
- 静止即时关闭：`fbov5-idle-on.png` 与 `fbov5-idle-off-instant.png`
- 滑动与横屏验收：`fbov5-active-swipe.png`、`fbov5-smoba-landscape-view.jpg`、`fbov5-after-smoba-home.png`

## 5. 充放电功率与日常指标扩展（2026-12-26）

在 440×150 面板基础上将尺寸调整为 440×180，新增底部充放电功率与电池状态条及多项零锁日常观测指标：

- 通过顺序锁无锁快照 `annibale_battery_power_hud()` 与无锁 `annibale_cpufreq_hud_state()` 接入电池电量、电池净功率、USB 输入功率、充电协议／母线电压、热限频状态与大核停驻状态，显示呈现路径零互斥锁、零 I2C／ADSP 调用。
- 严格区分整机放电测量与外电保持：仅纯电池供电或 `INPUT_SUSPEND=1` 稳定生效（`battery_only=1`／硬件隔离）后显示负向放电瓦数；充电态并排显示电池净功率（`+X.XW`）与 USB 输入功率／协议／电压（`IN<W> <TYPE> <V>V`）；弱充亏电（`LOW`）、满充（`FULL`）与停充保持（`HOLD`）隐藏负向电池功率并保留输入功率读数。
- 同步补充 CPU／GPU／电池分传感器温度着色、热限频 `CAP` 前缀、大核停驻 `/P` 与内存已用／总量显示。
- 验证状态：`test-framebuffer-overlay.py`（ASan + UBSan）覆盖全部 10 种供电状态、门控规则、过期边界、防抖跳变与字符宽度／字形边界全部成功；XNU 12377 arm64 `MiniIOMobileFramebuffer.cpp` 语法编译检查通过（0 新增告警）；真机视觉截屏与 `battery_only` 切换验收待下一批真机轮次完成。
