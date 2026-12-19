# 内核帧缓冲性能悬浮窗

适用版本：REDMI K90，iOS 26.6.2（23G90），内核 `xnu12377-fb-overlay6.bin`（SHA-256 `950cae71765279277eb9a4e1585e95e1062c9aa05825c97dbc730528eade9742`），根盘 SHA-256 `e4f343876935b9a5ba01c8080c59ce851321bac48f92138643eabb50d5647cfa`。实测日期：2026-12-19。

## 1. 功能与开关

悬浮窗尺寸为 440×150，在面板扫描输出前由内核直接合成。面板显示 FPS 与近 12 秒趋势，并列出 CPU/GPU 占用、内存占用和频率。CPU 频率分两簇，温度分 CPU、GPU、电池三项。

- 开发轮次经 `fb_overlay=1` 默认开启，`cycle.py` 已将该参数加入诊断启动参数。
- release 与日常载荷默认关闭，运行中可用 `sysctl kern.annibale.fb_overlay=1` 开启，`sysctl kern.annibale.fb_overlay=0` 关闭。
- 关闭后内核把先前覆盖的区域写回底层像素；方向变化时也先恢复旧区域，再按新几何绘制。
- 悬浮窗用于开发诊断。它经过 CPU 面板拷贝路径，不使用 GPU 额外提交，也不参与 WindowServer 图层树。

## 2. 绘制与方向链路

K90 的扫描缓冲始终保持面板原生竖屏几何。横屏应用的画面已经由系统合成器旋转后放入同一竖屏缓冲，内核不能按宽高或交换矩形判断界面方向。

实现采用两条方向来源：

- `orientd` 在用户态读取 SpringBoardServices 的 `SBGetInterfaceOrientation`。悬浮窗开启时约 250 ms 查询一次方向，方向变化或距上次写入约 1 s 时写入 `kern.annibale.fb_orientation`。
- 悬浮窗关闭时，`orientd` 约 1 s 检查一次开关，不查询方向。
- `orientd` 数据缺失或超过 3 秒未更新时，内核使用加速度传感器估计方向。传感器数据不足或朝向接近转轴时保留上一次方向。

竖屏直接使用 440×150 位图。横屏先把位图旋转成 150×440 的连续内存，再合成到扫描缓冲。`orientd` 只发布有效方向值，内核不依赖用户态进程绘制像素。

底层像素通过普通内存镜像保存。面板显存是写合并内存，逐像素回读做 alpha 混合的代价高于本次合成。位图内容最多每 250 ms 重绘一次，透明合成在每个扫描帧执行；这保证桌面和游戏连续出帧时悬浮窗不会被下一帧底层画面盖掉。位图、旋转缓存和两个扫描目标镜像合计约 1.0 MiB 内核内存。

## 3. FPS 统计口径

FPS 统计面板实际锁存帧，链路为 `noteLatch()`、`INTF_FRAME_COUNT` 差值、刷新率换算、`overlayNoteFrame()`。统计对象是最终扫描输出；游戏引擎提交率和 CoreAnimation 的提交时间戳不参与该口径。

统计规则如下：

- 有效样本是相邻两次锁存之间的硬件刷新拍数，120 Hz 时一拍为 8.33 ms。
- FPS 是最近最多 48 个样本平均间隔的倒数；120 fps 时窗口约 0.4 s，60 fps 时约 0.8 s。
- 90 ms 以上的单个间隔按动画暂停处理，不进入活动帧率样本。
- 连续第二个 90 ms 以上间隔表示画面已进入持续低速刷新，先清空旧样本，再按真实长间隔统计。桌面静止后约 10 fps 的维持帧会显示为 10。
- 500 ms 没有任何锁存帧时清空样本。完全静止且没有新扫描帧时，面板不会继续合成，最后一帧上的旧数字可能留在屏幕里；系统产生维持帧时数字会随新帧更新。

这个口径适合观察游戏和连续动画。桌面手势之间存在自然停顿，孤立停顿不会拉低活动帧率；持续静止会回落到低刷新值。趋势图每 250 ms 记录一次该数字，反映的是同一面板帧率口径。

## 4. 合成开销实测

开销对照在 `kernel-12377-fb-overlay4` 上进行，启动参数包含 `gpu_log=1 touch_lat=1 fb_overlay=1`。同一桌面轨迹按 `on1 → off1 → off2 → on2` 交错执行，每段 6 次翻页，只统计手指移动期间的显示间隔。`C` 是内核把图层拷进面板并完成附加合成的耗时。

| 阶段 | 跟手 FPS | 触摸到首个锁存 p50 | `C` 中位数 | `C` 均值 | `C` p90 |
|---|---:|---:|---:|---:|---:|
| on1 | 48.2 | 63.76 ms | 5.504 ms | 5.471 ms | 6.557 ms |
| off1 | 44.5 | 68.64 ms | 5.254 ms | 5.369 ms | 6.095 ms |
| off2 | 47.2 | 63.40 ms | 5.106 ms | 5.399 ms | 6.757 ms |
| on2 | 44.9 | 68.30 ms | 5.583 ms | 6.053 ms | 7.904 ms |

相邻对照中，悬浮窗使 `C` 中位数增加约 0.25～0.48 ms/帧。均值差受长帧噪声影响较大，一组约 0.10 ms，另一组约 0.65 ms。120 Hz 下 0.25～0.48 ms 占单帧 8.33 ms 预算的 3%～6%，但只占整张面板拷贝路径的一小部分。

同一对照没有出现稳定的 FPS 或触摸延迟回退。`on1` 高于 `off1`，`on2` 低于 `off2`，触摸到首个锁存的顺序也交叉，差异主要由桌面后台 GPU 提交和交帧等待造成。长间隔归因以 `P+G` 或 `G` 为主，`C` 没有成为主导项。

分段统计保存在 `../progress/evidence/k90auto/kernel-12377-fb-overlay4-fbov2/run/cost-summary.json` 和 `cost-on1/off1/off2/on2-analysis.json`。

测试期间电池温度约 42 °C，GPU 频率反复处于 342 MHz 档，且 `gpu_log=1 touch_lat=1` 本身带诊断成本。这组数据只适合判断悬浮窗的相对开销；设备冷却后的最高桌面帧率需要另行测量。已完成的低风险优化包括横屏旋转缓存和跳过目标像素 alpha 通道计算；进一步的收益主要来自 DPU 直扫，仍属于独立的显示架构改造。

## 5. 真机验收

最终验收内核为 `12377-fb-overlay6`，轮次 `fbov4`。启动巡回完成，渲染报告没有 `submissions closed`、fence timeout、GPU fault、panic 或缺帧记录；剩余未实现 selector 与基线一致。

| 项目 | 结果 | 材料 |
|---|---|---|
| 竖屏绘制 | 桌面右上角显示完整，底层内容可恢复 | `../progress/evidence/k90auto/kernel-12377-fb-overlay6-fbov4/run/fps6-on-crop.png` |
| 运行时关闭 | 关闭后同一区域无悬浮窗残留 | `../progress/evidence/k90auto/kernel-12377-fb-overlay6-fbov4/run/fps6-off-crop.png` |
| 方向发布 | `orientd` 常驻，`kern.annibale.fb_orientation` 在桌面为 1，进入王者荣耀后为 3，回到桌面后恢复 1 | `../progress/evidence/k90auto/kernel-12377-fb-overlay6-fbov4/run/smoba-landscape2-view-ccw.jpg` |
| 横屏绘制 | 王者荣耀横屏画面中悬浮窗随界面方向旋转，文字方向与游戏一致 | 同上 |
| FPS 活动值 | 桌面连续滑动时读数 60～61，符合硬件锁存序列计算结果 | `../progress/evidence/k90auto/kernel-12377-fb-overlay6-fbov4/run/fps6-active2-crop.png` |
| FPS 静止值 | 静止 5 秒后读数回落到 10，与桌面约 100 ms 一帧的维持锁存一致 | `../progress/evidence/k90auto/kernel-12377-fb-overlay6-fbov4/run/fps6-idle2-crop.png` |
| 方向恢复 | 退回桌面后竖屏布局恢复，静止读数为 10 | `../progress/evidence/k90auto/kernel-12377-fb-overlay6-fbov4/run/after-smoba-home.png` |

`fbov3` 的静止样本仍可能滞留旧的高速值。`fbov4` 在连续长间隔出现时先清空旧样本，再按低速帧统计；表中静止值来自修复后的内核。

## 6. 使用边界

- 悬浮窗有实测开销。需要严格测量游戏或桌面性能时，用 `sysctl kern.annibale.fb_overlay=0` 关闭后再测。
- FPS 只适合与同一口径比较。它低于游戏内计数器时，先确认游戏计数器统计的是提交帧还是面板锁存帧。
- 面板完全不出新帧时无法重绘悬浮窗；要强制刷新只能制造额外扫描帧，这会偏离性能监控工具的低干扰目标。
- 方向依赖 SpringBoardServices 私有接口。接口失效时加速度兜底仍能保持主要横屏场景，但倒置竖屏当前按普通竖屏处理。
