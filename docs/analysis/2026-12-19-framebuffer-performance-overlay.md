# 内核帧缓冲性能悬浮窗

适用版本：REDMI K90，iOS 26.6.2（23G90），初始实现见内核 `xnu12377-fb-overlay7.bin`（提交 `4aae580f`），用户态 `35b0533`；2026-12-24 于 `12377-fb-frametime2`（轮次 `frametime2`）升级为单帧制作耗时反推等效 FPS 口径，随后于 `12377-fb-frametime3`（轮次 `frametime3b`）改为 125 ms（8 Hz）采样重绘与时间桶聚合柱图。

## 1. 功能与开关

悬浮窗尺寸为 440×150，在面板扫描输出前由内核直接合成。面板显示等效 FPS、0～120 fps 趋势柱图、最近 48 帧的 `P95` 耗时与 `CA`／`FB` 分段耗时，并列出 CPU/GPU 占用、内存占用和频率。CPU 频率分两簇，温度分 CPU、GPU、电池三项。

- 开发轮次经 `fb_overlay=1` 默认开启，`cycle.py` 已将该参数加入诊断启动参数并默认指向 `12377-fb-overlay7`。
- release 与日常载荷默认关闭，运行中可用 `sysctl kern.annibale.fb_overlay=1` 开启，`sysctl kern.annibale.fb_overlay=0` 关闭。
- 运行时关闭会立即原地恢复当前正在扫描显示的缓冲，静止页面也能即刻消除悬浮窗，另一块后台缓冲在下次重绘前完成擦除。
- 悬浮窗经过 CPU 面板拷贝路径，不使用 GPU 额外提交，也不参与 WindowServer 图层树；启用时自动从 `fb_dpu_scale` 回退到面板原生几何绘制，防止源缩放缓冲与面板步幅冲突。

## 2. 绘制与方向链路

K90 的扫描缓冲始终保持面板原生竖屏几何。横屏应用的画面已经由系统合成器旋转后放入同一竖屏缓冲，内核不能按宽高或交换矩形判断界面方向。

实现采用两条方向来源：

- `orientd` 在用户态读取 SpringBoardServices 的 `SBGetInterfaceOrientation`。悬浮窗开启时约 250 ms 查询一次方向，方向变化或距上次写入约 1 s 时写入 `kern.annibale.fb_orientation`。
- 悬浮窗关闭时，`orientd` 约 1 s 检查一次开关，不查询方向。
- `orientd` 数据缺失或超过 3 秒未更新时，内核才在 125 ms 采样周期内读取加速度传感器估计方向；`orientd` 正常在岗时不访问 `sensors_lck`。

底层像素通过普通内存镜像保存，避免逐像素回读写合并显存。在 `drawRows()` 的非灵动岛行中，缩放路径按水平三段直写，只将悬浮窗覆盖的水平跨度写入镜像再拷向扫描缓冲，不把整行 1156 像素拖进 `islandRow` 中转。横屏下覆盖高度 440 行但宽度仅 150 像素，三段直写把横屏行中转搬运量压低约 87%。

悬浮窗内容最多每 125 ms（8 Hz）重绘一次，背景主体按行分段填充，只在四个 16×16 圆角区做圆角判定。透明合成仅在本帧底层确实绘制（`!flip.ready || flip.drew`）时执行，使用无除法精确位运算的 4 像素向量化行混合（`fb_pixel_src_over_opaque_row`）写满普通内存行缓冲后整行 `memcpy` 到扫描缓冲。无变化帧（`dirtyBand()` 返回 `false`）直接跳过，不触发翻页，也不会拉宽下一帧的 `flip.stale`。

切方向或首次开启遇到全屏重绘时，`overlayPrepareMirror()` 先擦除后台缓冲的旧区域并将镜像直接指向新布局，整屏绘制完成后直接标为有效，省去 66,000 像素的写合并显存回读。位图、旋转缓存和两个扫描目标镜像合计约 1.0 MiB 内核内存。

## 3. FPS 与指标采样口径

早期版本直接按面板锁存间隔倒数计算 FPS；由于 iOS 按需刷新，静止页面归零、桌面时钟秒针 10 Hz 局部刷新显示 10 fps，容易将空闲误判为卡顿。2026-12-24 起改为「单帧制作耗时反推等效 FPS + 大面积连续更新帧间隔封顶」口径：

- `kFBMethodSwapBegin` 在悬浮窗开启时以无锁 16 槽环形表记录 `swap_id -> begin_ts`（关闭时不增加计时调用）；`show()` 扣除 `gOnTheBeat` 节拍睡眠后，在 `overlayAfterLayers()` 中仅对实际发生绘制的帧以 O(1) 记录 `CA = ready - swap_begin`（CoreAnimation 编码提交与 GPU 完成等待）和 `FB = now - copy_began`（内核面板拷贝与合成），单帧制作耗时 `work_us = CA + FB`。
- 每帧等效周期先按刷新周期下限钳位为 `eff_us = max(work_us, budget_us)`（120 Hz 时 `budget_us = 8333 µs`），避免多帧快帧平均后掩盖单帧掉帧。
- 直接复用 `showLayers()` 已计算的脏区行数（`fLastBy0`、`fLastBy1`、`fLastAllDirty`）：当连续两帧及以上发生大面积更新（改动高度达到面板 1/3 以上，或 YUV 全屏层）且相邻帧间隔 `< 250 ms` 时，将 `eff_us` 进一步取 `max(eff_us, gap_us)`，确保 25／30／60 fps 的全屏游戏与视频如实显示自身帧率，同时桌面时钟秒针（约 190 行局部脏区）与静止页面维持 120 fps。
- 主窗口为最近 **500 ms** 内实际绘制的帧（48 槽环形缓冲），按 `count * 100000000 / sum(eff_us)` 计算滑动平均等效 FPS 并封顶至 `refreshHz()`；超过 500 ms 无新帧时保留最近一帧读数不归零，无变化帧直接跳过合成不推进空柱。
- 顶部并排显示最近 48 帧真实制作耗时的 `P95`（超单帧预算按黄／红着色），主数字下方展示窗口平均的 `CA` 与 `FB` 分段毫秒数；趋势柱图独立维护 48 格历史缓冲 `chart_history[48]`，每次 125 ms 采样仅在本周期有新帧到达时按 `bucket_frames * 100000000 / bucket_eff_us` 聚合推入 1 格（48 格跨度约 6 秒，0～120 fps 线性量程，含 30 / 60 / 90 fps 参考虚线），静止无新帧时自动冻结不推进空柱。
- GPU 忙时通过 `__atomic_load_n` / `__atomic_fetch_add` 读写 `adreno8_retired_total`，CPU 占用率由各核 `ml_cpu_idle_time()` 差值求和得出，内存占用按 `max_mem - (vm_page_free_count + vm_page_pageable_external_count) * PAGE_SIZE` 估算。

## 4. 合成开销实测

纯净合成开销对照在 `kernel-12377-fb-overlay7`（轮次 `fbov5`）上执行，启动参数为 `fb_src_tl=1 gpu_log=1 touch_lat=1 fb_overlay=1`，全程电池温度 38 °C（无热节流）。`fb_src_tl=1` 记录每帧纯净内核绘制与合成耗时（`end - begin`，不含 VSync 等待与锁等待），`overhead = (end - begin) - dirty - draw` 对应 `overlayAfterLayers()` 自身成本。

### 4.1 竖屏桌面翻页（`on1 → off1 → off2 → on2`，每段 6 次翻页）

| 阶段 | 状态 | 全屏帧数 | 无变化帧 | `total` p50 | `total` p90 | `draw` p50 | `overhead` p50 | `overhead` p90 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| on1 | 开启 | 485 | 83 | 1624 µs | 2711 µs | 1276 µs | 61 µs | 89 µs |
| off1 | 关闭 | 484 | 89 | 1808 µs | 2634 µs | 1533 µs | 11 µs | 16 µs |
| off2 | 关闭 | 490 | 78 | 1635 µs | 2004 µs | 1359 µs | 11 µs | 15 µs |
| on2 | 开启 | 487 | 76 | 1629 µs | 2068 µs | 1277 µs | 61 µs | 88 µs |

竖屏下 `overlayAfterLayers()` 净耗时中位数为 **50 µs（0.050 ms/帧）**，p90 净增 **73 µs（0.073 ms/帧）**；51 个巡回无变化帧的 `overhead` 为 1 µs。整条 `showLayers + overlayAfterLayers` 总耗时在 `on2` 与 `off2` 之间中位数基本持平、p90 差值约 **0.064 ms/帧**，占 120 Hz 单帧 8.33 ms 预算不到 **1%**。

### 4.2 横屏王者荣耀（440 行覆盖，交错采集每段 4.5 秒）

| 阶段 | 状态 | 绘制帧数 | `total` p50 | `total` p90 | `draw` p50 | `overhead` p50 | `overhead` p90 |
|---|---|---:|---:|---:|---:|---:|---:|
| land_on1 | 开启 | 87 | 2920 µs | 5522 µs | 2270 µs | 75 µs | 689 µs |
| land_off1 | 关闭 | 95 | 3950 µs | 6196 µs | 3267 µs | 17 µs | 18 µs |
| land_off2 | 关闭 | 188 | 4718 µs | 5258 µs | 4326 µs | 17 µs | 18 µs |
| land_on2 | 开启 | 276 | 5144 µs | 6002 µs | 4575 µs | 94 µs | 127 µs |

横屏稳定渲染段（`land_on2` 对比 `land_off2`）中，`overlayAfterLayers()` 净耗时中位数为 **77 µs（0.077 ms/帧）**，p90 净增 **109 µs（0.109 ms/帧）**；含游戏画面波动的整条拷贝+合成增量约 0.08～0.33 ms/帧。相比优化前 `fbov2` 的中位数 0.25～0.48 ms（p90 增幅达 1.15 ms），合成成本下降约一个数量级。

分段统计保存在 `../progress/evidence/k90auto/kernel-12377-fb-overlay7-fbov5/run/ab-portrait-summary.json` 和 `ab-landscape-summary.json`。

## 5. 真机验收

最终验收内核为 `12377-fb-overlay7`，轮次 `fbov5`。启动巡回完成，渲染报告无 `submissions closed`、fence timeout、GPU fault、panic 或 SpringBoard 重启记录；8 项内核宿主回归测试全部成功。

| 项目 | 结果 | 材料 |
|---|---|---|
| 竖屏绘制与静止归零 | 巡回中设置页与控制中心静止连续帧变化为 `0.0`，FPS 正确归零；桌面静止因时钟图标秒针 10 Hz 局部刷新 190 行显示 10 fps，CPU 占用 7%～8% | `../progress/evidence/k90auto/kernel-12377-fb-overlay7-fbov5/run/tour-sheet.png`、`fbov5-idle-on.png` |
| 静止态即时关闭 | 静止桌面执行 `sysctl kern.annibale.fb_overlay=0` 后 0.25 s 截屏即彻底无残留 | `../progress/evidence/k90auto/kernel-12377-fb-overlay7-fbov5/run/fbov5-idle-off-instant.png` |
| 活跃滑动与 0～120 柱图 | 桌面翻页瞬间拉升至 109 fps（巡回中 106～120 fps），趋势图在 10 fps 与 110 fps 间切换迅速 | `../progress/evidence/k90auto/kernel-12377-fb-overlay7-fbov5/run/fbov5-active-swipe.png` |
| 横屏方向与渲染 | 王者荣耀启动后 `kern.annibale.fb_orientation` 变为 3，横屏悬浮窗文字方向与游戏一致，25 fps 在 0～120 柱图可见 | `../progress/evidence/k90auto/kernel-12377-fb-overlay7-fbov5/run/fbov5-smoba-landscape-view.jpg` |
| 退回桌面恢复 | 退出王者荣耀回桌面后 `kern.annibale.fb_orientation` 恢复 1，竖屏布局正常、横屏位置无残留 | `../progress/evidence/k90auto/kernel-12377-fb-overlay7-fbov5/run/fbov5-after-smoba-home.png` |
| 等效 FPS 切换（`frametime2`） | `12377-fb-frametime2` 下静止桌面含 10 Hz 秒针稳定显示 `120 /120`（`P95 5.5MS`、`CA2.2 FB0.7`），翻页滑动反映负载为 `98 /120`（`P95 10.4MS`、`CA4.4 FB3.5`），王者荣耀横屏 25 fps 开场动画准确显示 `25 /120`，退出回桌面后恢复 `120 /120` | `../progress/evidence/k90auto/kernel-12377-fb-frametime2-frametime2/run/efps-idle.png`、`efps-swipe.png`、`efps-smoba.png`、`efps-after-home.png` |
| 125 ms 时间桶与 8 Hz 刷新（`frametime3b`） | `12377-fb-frametime3` 下桌面待机 `120 /120`（`CPU 1%` @ 384 MHz、`GPU 1%` @ 160 MHz、`FB 1.2 ms`），间隔 0.8 s 连续 3 次横滑的波动低谷同时保留在 48 格柱图内且回稳 2 秒后仍可见，无重启或 GPU 报错 | `../progress/evidence/k90auto/kernel-12377-fb-frametime3-frametime3b/run/bucket-idle.png`、`bucket-swipe1.png`、`bucket-swipe-seq.png`、`bucket-static.png` |

## 6. 使用边界

- 尽管每帧净开销已压低至 0.05～0.11 ms，做严格帧率基线对比前仍建议 `sysctl kern.annibale.fb_overlay=0` 关闭后测量。
- 等效 FPS 结合单帧制作耗时与大面积连续刷帧间隔；局部小区域低频动画（改动高度低于面板 1/3）若合成耗时在单帧预算内将显示满帧，全屏游戏与视频按实际帧间隔如实封顶。
- 面板完全不出新帧时不会主动制造扫描帧重绘悬浮窗；运行时关闭悬浮窗会原地擦除当前显示缓冲，无需等待新帧。
- 内存占用基于 `max_mem` 减去空闲页与外部可分页缓存，未扣除 speculative 与 purgeable 页，基线高于 iOS App 内存压力口径，适合观察趋势变化。
- 方向依赖 SpringBoardServices 私有接口；接口失效时加速度兜底仍覆盖主要横屏场景，倒置竖屏按普通竖屏处理。
