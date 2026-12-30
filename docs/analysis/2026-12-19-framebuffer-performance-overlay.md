# 内核帧缓冲性能悬浮窗

适用版本：REDMI K90，iOS 26.6.2（23G90）。初始实现见内核 `xnu12377-fb-overlay7.bin`（`4aae580f`）与用户态 `35b0533`；2026-12-24 经 `frametime2`、`frametime3b` 升级为单帧制作耗时反推等效 FPS 与 125 ms（8 Hz）时间桶柱图。

2026-12-26 Wave 2（`a4483556`，`12377-w2a`）新增充放电功率条、热限频与大核停驻指示及分传感器温度着色（440×180）；2026-12-27 Wave 3 新增 `fb_overlay=2` 单行紧凑条（440×36）、120 帧 `P99`、1 秒卡顿计数 `J<n>` 与息屏休眠驻留率（`AOSD`／`SS3`／`SLP`）；Wave 5 新增 SM8750 DPU 12.0 专用 `DMA0` SSPP 硬件叠加层（`MiniFramebufferDirectHud.inc`），在 `fb_direct=1` 直读零拷贝下保持零拷贝扫描主画面。

## 1. 功能与开关

悬浮窗支持两种可见形态，均在面板扫描输出前由内核直接合成：

- **完整模式（`fb_overlay=1`，440×180）**：顶部左侧显示等效 FPS、最近 120 帧 `P99` 与 1 秒卡顿计数 `J<n>`（卡顿为 0 时隐藏），主数字下方列出窗口平均 `CA`／`FB` 耗时；顶部右侧显示最近一次息屏（>= 3 s）的芯片休眠驻留率（`AOSD`/`SS3`/`SLP`）、0～120 fps 趋势柱图与按阈值着色的 CPU／GPU／电池温度（触发热限频时前缀切为红色 `CAP`）；中部三列列出 CPU／GPU／内存占用、双簇频率（大核停驻时显示 `/P`）与内存已用／总量；底部以细分隔线隔出独立充放电功率与电池状态条。
- **单行紧凑模式（`fb_overlay=2`，440×36）**：紧贴灵动岛下缘的单行状态条，左侧显示按 FPS 与 1 秒卡顿数着色的帧率（如 `120F`），中部沿用与完整模式一致的充放电功率门控与协议规则（如 `-2.8W 82%`、`NC -2.8W 82%`、`+14.2/18.0W 55%`、`CP +48/55W 40%`、`LOW IN4.9W 100%`），右侧右对齐显示分传感器着色温度（`58/52/35C`）或热限频红色警告（`CAP 92/43C`）。
- 开发轮次经 `fb_overlay=1` 默认开启，`cycle.py` 已将该参数加入诊断启动参数；release 与日常载荷默认关闭，运行中可用 `sysctl kern.annibale.fb_overlay=0|1|2` 在关闭、完整卡片与单行紧凑条之间无撕裂切换（超出 `0..2` 返回 `EINVAL`）。
- 运行时关闭会立即原地恢复当前正在扫描显示的缓冲，静止页面也能即刻消除悬浮窗，另一块后台缓冲在下次重绘前完成擦除；完整与紧凑模式互相切换时保留旧布局镜像并在下一帧先恢复旧区域再绘制新尺寸，不留像素残留。
- 在 `fb_direct=1` 下，悬浮窗优先挂载至 SM8750 DPU 12.0 空闲 `DMA0` SSPP 硬件管线（位于主画面 `vig0`/`vig1` 与灵动岛 `vig2`/`vig3` 之上的独立混合级），不使用 GPU 额外提交，也不迫使主画面回退 CPU 复制路径；若 `fb_direct=0` 或硬件挂载校验失败，则自动回退到 CPU 面板拷贝路径并从 `fb_dpu_scale` 切回面板原生几何绘制。

## 2. 绘制与方向链路

K90 的扫描缓冲始终保持面板原生竖屏几何。横屏应用的画面已经由系统合成器旋转后放入同一竖屏缓冲，内核不能按宽高或交换矩形判断界面方向。

实现采用两条方向来源：

- `orientd` 在用户态读取 SpringBoardServices 的 `SBGetInterfaceOrientation`。悬浮窗开启时约 250 ms 查询一次方向，方向变化或距上次写入约 1 s 时写入 `kern.annibale.fb_orientation`。
- 悬浮窗关闭时，`orientd` 约 1 s 检查一次开关，不查询方向。
- `orientd` 数据缺失或超过 3 秒未更新时，内核才在 125 ms 采样周期内读取加速度传感器估计方向；`orientd` 正常在岗时不访问 `sensors_lck`。

底层像素通过普通内存镜像保存，避免逐像素回读写合并显存。在 `drawRows()` 的非灵动岛行中，缩放路径按水平三段直写，只将悬浮窗覆盖的水平跨度写入镜像再拷向扫描缓冲，不把整行 1156 像素拖进 `islandRow` 中转。横屏下覆盖高度 440 行但宽度仅 150 像素，三段直写把横屏行中转搬运量压低约 87%。

悬浮窗内容最多每 125 ms（8 Hz）重绘一次，背景主体按行分段填充，只在四个 16×16 圆角区做圆角判定。透明合成仅在本帧底层确实绘制（`!flip.ready || flip.drew`）时执行，使用无除法精确位运算的 4 像素向量化行混合（`fb_pixel_src_over_opaque_row`）写满普通内存行缓冲后整行 `memcpy` 到扫描缓冲。无变化帧（`dirtyBand()` 返回 `false`）直接跳过，不触发翻页，也不会拉宽下一帧的 `flip.stale`。

切方向或首次开启遇到全屏重绘时，`overlayPrepareMirror()` 先擦除后台缓冲的旧区域并将镜像直接指向新布局，整屏绘制完成后直接标为有效，省去写合并显存回读。440×180 位图、旋转缓存和两个扫描目标镜像合计约 1.21 MiB 内核内存。

### 2.1 `fb_direct=1` 下的 DPU 12.0 `DMA0` 硬件叠加层

`MiniFramebufferDirectHud.inc` 复用 `fb_direct=1` 的应用 SMMU 上下文块，在 `FBD_IOVA_HUD = 0x7fc00000`（位于灵动岛窗口 `0x7fe00000` 下方）映射一块 768 KiB 物理连续双缓冲（两槽各 384 KiB，64 字节对齐步幅，同时容纳竖屏 440×180 与横屏旋转后的 180×440 预乘 BGRA 位图）：

- **管线与混合级隔离**：选用 SM8750 DPU 12.0 空闲 `SSPP_DMA0`（`MDP + 0x24000`，无 QSEED3 缩放器，绝不写入 `+0xa00` 缩放寄存器），固定挂载至 `LM0`/`LM1` 源分割对的 `picture + 2` 混合级（K90 为 stage 7，位于 stage 5 主画面 `vig0`/`vig1` 与 stage 6 灵动岛 `vig2`/`vig3` 之上）。`LM_BLENDx_FG_SRC_SEL_V12` 写入 `0xc000`（slot 0 为 `DMA0` `pipe_type=0`、`pipe_id=0`），`LM_BLENDx_OP` 写入预乘 `SRC_OVER`（`0x600`），`CTL_FETCH_PIPE_ACTIVE` 与 `CTL_PIPE_ACTIVE` 经共享基值叠加 `BIT(0)`，与灵动岛 `BIT(18..19)` 任意顺序开关互不覆盖。
- **稳态零开销与 8 Hz 原子双缓冲**：120 Hz 稳态帧中 14/15 帧仅记录 `fb_overlay_note_work()`，零像素渲染、零缓存清理、零 `DMA0` MMIO 写入；每 125 ms 采样刷新时向后台槽渲染并执行 PoC 缓存清理，尺寸未变时只更新 1 条 `DMA0 SRC0_ADDR` 寄存器，并将 `CTL_FLUSH BIT(11)` 合并进 `flip_program()` 的单次提交在同一 TE 原子锁存。运行时通过 `sysctl` 开关 `fb_overlay=0|1|2` 或切换方向时，在 `fLock -> dcs.lock` 锁序下即时挂载／更新／卸载，静止屏同样即时生效。
- **回退、截图镜像与退出清理**：首次挂载核对 `DMA0` 空闲状态、混合级与寄存器回读；任一检查失败则回滚状态并置位 `hudFailed`，无缝回退至软件复制路径，同时不影响 `fb_overlay=0` 下的 `fb_direct=1`。USB 接入执行 `fbd_mirror()` 截屏镜像时（低频空闲 <= 1 Hz）同步叠加当前 `DMA0` 槽位（兼容 `BGRA8888` 与 10 位 `l10r`）；退出至 `xnuloader` 或关机时 `fbd_quiesce()` 无锁无休眠卸载 `DMA0` 与 stage 7，恢复启动期 `CTL_FETCH_ACTIVE`／`CTL_PIPE_ACTIVE` 原值。

## 3. FPS 与指标采样口径

温度栏按 CPU、GPU、电池的顺序显示。CPU 取[两簇最近有效读数中较高的一项](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferOverlay.inc)，GPU 和电池分别读取各自的传感器。浮层只反映最近一次更新，无法显示整个任务的峰温或外壳温度。结合调频日志判断热限制时，要核对窗口与实际负载的起止时刻，见[六核跑分记录](2026-12-15-thermal-policy-and-geekbench7.md#21-12-月-30-日六核日常配置)。

早期版本直接按面板锁存间隔倒数计算 FPS；由于 iOS 按需刷新，静止页面归零、桌面时钟秒针 10 Hz 局部刷新显示 10 fps，容易将空闲误判为卡顿。2026-12-24 起改为「单帧制作耗时反推等效 FPS + 大面积连续更新帧间隔封顶」口径：

- `kFBMethodSwapBegin` 在悬浮窗开启时以无锁 16 槽环形表记录 `swap_id -> begin_ts`（关闭时不增加计时调用）；`show()` 扣除 `gOnTheBeat` 节拍睡眠后，在 `overlayAfterLayers()` 中仅对实际发生绘制的帧以 O(1) 记录 `CA = ready - swap_begin`（CoreAnimation 编码提交与 GPU 完成等待）和 `FB = now - copy_began`（内核面板拷贝与合成），单帧制作耗时 `work_us = CA + FB`。
- 每帧等效周期先按刷新周期下限钳位为 `eff_us = max(work_us, budget_us)`（120 Hz 时 `budget_us = 8333 µs`），避免多帧快帧平均后掩盖单帧掉帧。
- 直接复用 `showLayers()` 已计算的脏区行数（`fLastBy0`、`fLastBy1`、`fLastAllDirty`）：当连续两帧及以上发生大面积更新（改动高度达到面板 1/3 以上，或 YUV 全屏层）且相邻帧间隔 `< 250 ms` 时，将 `eff_us` 进一步取 `max(eff_us, gap_us)`，确保 25／30／60 fps 的全屏游戏与视频如实显示自身帧率，同时桌面时钟秒针（约 190 行局部脏区）与静止页面维持 120 fps。
- 主窗口为最近 **500 ms** 内实际绘制的帧（120 槽环形缓冲，覆盖 120 fps 下约 1 秒窗口），按 `count * 100000000 / sum(eff_us)` 计算滑动平均等效 FPS 并封顶至 `refreshHz()`；超过 500 ms 无新帧时保留最近一帧读数不归零，无变化帧直接跳过合成不推进空柱。
- 顶部左侧并排显示最近 120 帧真实制作耗时的 `P99`（超单帧预算按黄／红着色）与近 1 秒卡顿计数 `J<n>`（每帧以 `work_us > budget_us` 判定卡顿，30／60 fps 稳定游戏或视频因单帧制作耗时低于预算不会误报，超过 1 秒自动回零隐藏，上限 99，1～2 次呈黄色、3 次及以上呈珊瑚红）；主数字下方展示窗口平均的 `CA` 与 `FB` 分段毫秒数。
- 趋势柱图独立维护 48 格历史缓冲 `chart_history[48]`，每次 125 ms 采样仅在本周期有新帧到达时按 `bucket_frames * 100000000 / bucket_eff_us` 聚合推入 1 格（48 格跨度约 6 秒，0～120 fps 线性量程，含 30 / 60 / 90 fps 参考虚线），静止无新帧时自动冻结不推进空柱。
- 顶部右侧通过无锁顺序锁接口 `annibale_soc_sleep_hud()` 读取最近一次有效息屏（持续 >= 3000 ms，避免短促锁屏解锁冲掉前一次待机数据）的休眠驻留统计：当 AOP `aosd` 增量 > 0 时显示 `AOSD <pct>% <dur>`，默认 `ddr_sleep_mode=0` 下回退 APSS SS3 统计显示 `SS3 <pct>% <dur>`，0% 休眠显示红色 `SLP 0% <dur>`，尚未完成息屏或 QEMU 等无休眠环境显示 `SLP --`（>= 75% 绿、30～74% 黄、< 30% 红）；整个读取路径零互斥锁、零 MMIO 访问。
- GPU 忙时通过 `__atomic_load_n` / `__atomic_fetch_add` 读写 `adreno8_retired_total`，CPU 占用率由各核 `ml_cpu_idle_time()` 差值求和得出，内存占用按 `max_mem - (vm_page_free_count + vm_page_pageable_external_count) * PAGE_SIZE` 估算并同列展示已用与总容量（如 `4.6/11.5G`、`10.2/12G`）。
- 温度按硬件热阈值分传感器独立着色（CPU 75／90 °C、GPU 70／85 °C、电池 38／42 °C 对应黄／红）；通过无锁 `annibale_cpufreq_hud_state()` 读取 `perf_domain[].cap_mask` 与 `park_parked(1)`，任意热限位生效时前缀由 `TEMP` 切换为红色 `CAP`，大核簇停驻时 CPU 频率显示为 `<中核>/P`（如 `1.5G/P`）。

## 4. 充放电功率口径与日常指标取舍

### 4.1 充放电功率准确度与门控策略

在 K90（SM8750 + PMIH010X + BQ27Z561）供电拓扑中，电量计（`VBAT * IBAT`）测得电池侧净功率，ADSP MCA（`VBUS * IBUS`）测得 USB 端口输入功率，满足 `P_in = P_sys + P_batt + P_loss`。不同供电状态下的物理含义不同：

- **仅在电池承担 100% 整机负载时显示负向放电功率**：纯电池供电（`!phys_external`，取自 `battery_unplugged` 伪装前的真实外电状态），或已确认挂起 USB 输入（`INPUT_SUSPEND=1` 经 DSP 应答确认，如 `kern.annibale.battery_only=1` 或隔离型硬件故障）。后者同时要求 `INPUT_SUSPEND=1` 在读取 BQ27Z561 前后均已确认（消除开启 `battery_only=1` 当轮首采残留旧电流的 1 拍伪影），且若 `IBUS` 有效则须 `<= 100 mA`。该口径与[刷新时钟对齐与滚动功率 §7.1](2026-12-22-display-clock-and-scroll-power.md#71-测量方法)一致（误差 ±0.01～0.03 W）。
- **外电保持态下 `VSYS` 仍由 USB 供电**：满充（`FULL`）、热停充或限充保持（`HOLD`）仅关闭电池充电通路（`CHG_ENABLE=0`）而保留 `INPUT_SUSPEND=0`，此时 `VBAT * IBAT` 接近 0 W 或仅含短暂补流。上述状态以及弱供电口净亏电（`LOW`，接电且未挂起输入但 `IBAT < -50 mA`）均隐藏负向放电瓦数（中列显示 `--`），防止将局部电流误读为整机功耗。
- **充电时并排显示电池净充入与 USB 输入功率**：实测 `trace-sdp1.log` 显示，短暂 1 秒 CPU 突发会让 `VBAT * IBAT` 瞬间跌落，而 `VBUS * IBUS` 保持在 10.5 W 稳定读数。充电态中列显示电池净功率（`+X.XW`），右列显示未经滤波的实测输入功率、协议类型与母线电压（如 `IN10.5W SDP 5V`、`IN18.0W PD 9V`、`IN55.2W PPS 11V`；未来进入电荷泵 `CP_ACTIVE` 时左列自动标为青色 `CP`），便于直观确认限流或快充改动是否生效；`IBUS` 缺失或过期时降级为 `<协议> <VBUS>V`，不伪造 `IN0.0W`。

| 状态 | 左列 | 中列（电池功率） | 右列 | 触发条件 |
|---|---|---|---|---|
| 纯电池放电 | `BAT <SOC>%` | `-X.XW`（按 2.5／5.5 W 绿黄红着色） | `<IBAT>MA <VBAT>V` | `!phys_external` 且 `IBAT <= 50 mA` |
| 禁充测功（已稳定） | `NOCG <SOC>%`（青） | `-X.XW` | `<IBAT>MA <VBAT>V` | `phys_external`、`SUSP_SETTLED`、`IBUS <= 100 mA`（或无效）且 `IBAT <= 50 mA` |
| 禁充切换等待 | `NOCG <SOC>%`（黄） | `--` | `WAIT SUSP` | `SUSP_REQ` 已置位但尚未完成挂起确认与挂起后采样 |
| 充电中 | `CHG <SOC>%` / `CP <SOC>%` | `+X.XW`（绿） | `IN<W> <TYPE> <V>V` | `phys_external`、未挂起、无故障、充电中且 `IBAT >= -50 mA` |
| 弱充净亏电 | `LOW <SOC>%`（黄） | `--` | `IN<W> <TYPE> <V>V` | `phys_external`、未挂起且 `IBAT < -50 mA` |
| 满充／保持 | `FULL` / `HOLD <SOC>%` | `--` | `IN<W> <TYPE> <V>V` | `phys_external`、未挂起且满充或处于停充保持 |
| 硬件故障 | `FLT <SOC>%`（红） | 仅隔离态显示 `-X.XW`，否则 `--` | `ISOL <VBAT>V` / `CHG FAULT` | 充电故障锁存或 `FSM == FAULT` |
| 无样本／过期 | `PWR --` | `--` | `--` | 电池线程未启用、样本非法或超过有效期 |

### 4.2 无锁采样、时效与防抖设计

显示呈现线程持有 `fLock`，禁止访问 `pmic_glink_lock`、I2C、ADSP 或 `ddr_lock`：

- `annibale_battery.c` 在每次 `sample()` 与 `sample_note_invalid()` 结尾通过单写者顺序锁（seqlock）发布 64 字节固定布局快照，由 `annibale_battery_power_hud()` 以最多 4 次有界重试无锁读取，杜绝跨字段撕裂；读取器实时并入 `battery_only` 标志以在 125 ms 内响应 `WAIT SUSP`。
- 有效期判定：外电常规态样本超过 15 s 判过期（对应 `SAMPLE_MS=5 s`），电池／禁充态允许 35 s（覆盖息屏 `SAMPLE_REST_MS=30 s`，亮屏瞬间不闪 `--`）；`VBUS`／`IBUS` 总线对超过 15 s 独立失效。
- 平滑与响应：`VBUS * IBUS` 波动极小，直接展示最新有效值；电池功率仅在 `seq` 递增时更新，同模式、同 `supply_gen`、间隔 <= 12 s 且变化 <= 1.5 W 时采用 `(prev + 2 * cur) / 3` 轻度阻尼，遇到模式切换、插拔重连或超过 1.5 W 的阶跃（如调整充电功率）首样本立即跳变无延迟；`|P| < 50 mW` 统一显示 `0.0W`，避免 `+0.0W` 与 `-0.0W` 抖动。

### 4.3 其他日常指标评估与排除项

- **已纳入**：电池 SOC 与充放电功率条、充电协议与电压、CPU 热限频标志（`CAP`）、大核停驻状态（`/P`）、分传感器温度着色、内存已用／总量、120 帧 `P99` 与 1 秒卡顿计数 `J<n>`、单行紧凑模式（`fb_overlay=2`），以及经顺序锁离线快照传递的最近一次息屏休眠驻留率（`AOSD`／`SS3`）。
- **未纳入及理由**：直读／复制模式标记未在紧凑卡片内重复展示（可通过 `kern.annibale.display_activity` 与 `FB` 耗时直接判断，硬件 `DMA0` 叠加下 `FB` 维持约 0.1～0.3 ms）；Wi-Fi 与蜂窝信号未重复展示（iOS 状态栏位于悬浮窗正上方 20 px 处）；直接调用 `annibale_soc_slept_ms()` 需获取 `ddr_lock` 且可能触发 `ml_io_map`，故改由 `annibale_rest.c` 在亮屏边沿锁外记录快照后经无锁顺序锁供给悬浮窗。

## 5. 合成开销实测

纯净合成开销对照在 `kernel-12377-fb-overlay7`（轮次 `fbov5`）上执行，启动参数为 `fb_src_tl=1 gpu_log=1 touch_lat=1 fb_overlay=1`，全程电池温度 38 °C（无热节流）。`fb_src_tl=1` 记录每帧纯净内核绘制与合成耗时（`end - begin`，不含 VSync 等待与锁等待），`overhead = (end - begin) - dirty - draw` 对应 `overlayAfterLayers()` 自身成本。

### 5.1 竖屏桌面翻页（`on1 → off1 → off2 → on2`，每段 6 次翻页）

| 阶段 | 状态 | 全屏帧数 | 无变化帧 | `total` p50 | `total` p90 | `draw` p50 | `overhead` p50 | `overhead` p90 |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| on1 | 开启 | 485 | 83 | 1624 µs | 2711 µs | 1276 µs | 61 µs | 89 µs |
| off1 | 关闭 | 484 | 89 | 1808 µs | 2634 µs | 1533 µs | 11 µs | 16 µs |
| off2 | 关闭 | 490 | 78 | 1635 µs | 2004 µs | 1359 µs | 11 µs | 15 µs |
| on2 | 开启 | 487 | 76 | 1629 µs | 2068 µs | 1277 µs | 61 µs | 88 µs |

竖屏下 `overlayAfterLayers()` 净耗时中位数为 **50 µs（0.050 ms/帧）**，p90 净增 **73 µs（0.073 ms/帧）**；51 个巡回无变化帧的 `overhead` 为 1 µs。整条 `showLayers + overlayAfterLayers` 总耗时在 `on2` 与 `off2` 之间中位数基本持平、p90 差值约 **0.064 ms/帧**，占 120 Hz 单帧 8.33 ms 预算不到 **1%**。

### 5.2 横屏王者荣耀（440 行覆盖，交错采集每段 4.5 秒）

| 阶段 | 状态 | 绘制帧数 | `total` p50 | `total` p90 | `draw` p50 | `overhead` p50 | `overhead` p90 |
|---|---|---:|---:|---:|---:|---:|---:|
| land_on1 | 开启 | 87 | 2920 µs | 5522 µs | 2270 µs | 75 µs | 689 µs |
| land_off1 | 关闭 | 95 | 3950 µs | 6196 µs | 3267 µs | 17 µs | 18 µs |
| land_off2 | 关闭 | 188 | 4718 µs | 5258 µs | 4326 µs | 17 µs | 18 µs |
| land_on2 | 开启 | 276 | 5144 µs | 6002 µs | 4575 µs | 94 µs | 127 µs |

横屏稳定渲染段（`land_on2` 对比 `land_off2`）中，`overlayAfterLayers()` 净耗时中位数为 **77 µs（0.077 ms/帧）**，p90 净增 **109 µs（0.109 ms/帧）**；含游戏画面波动的整条拷贝+合成增量约 0.08～0.33 ms/帧。相比优化前 `fbov2` 的中位数 0.25～0.48 ms（p90 增幅达 1.15 ms），合成成本下降约一个数量级。

分段统计保存在 `../progress/evidence/k90auto/kernel-12377-fb-overlay7-fbov5/run/ab-portrait-summary.json` 和 `ab-landscape-summary.json`。

## 6. 真机验收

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
| 充放电功率条与日常指标（Wave 2 `12377-w2a`） | 440×180 卡片避开灵动岛，USB 负载态正确显示 `LOW 100% -- IN4.9W SDP 5V`（隐藏非隔离负向瓦数），切换 `battery_only=1` 后即时转为青色 `NOCG 100% -1.0W -254MA 4.44V` 及 `384M/P`、`5.4/13.0G`，`fb_overlay=0` 即刻擦除零残留 | `../progress/evidence/k90auto/kernel-12377-w2a-w2-r1/RESULTS.md` |

## 7. 使用边界

- 尽管每帧净开销已压低至 0.05～0.11 ms，做严格帧率基线对比前仍建议 `sysctl kern.annibale.fb_overlay=0` 关闭后测量。
- 等效 FPS 结合单帧制作耗时与大面积连续刷帧间隔；局部小区域低频动画（改动高度低于面板 1/3）若合成耗时在单帧预算内将显示满帧，全屏游戏与视频按实际帧间隔如实封顶。
- 面板完全不出新帧时不会主动制造扫描帧重绘悬浮窗；运行时关闭悬浮窗会原地擦除当前显示缓冲，无需等待新帧。
- 内存占用基于 `max_mem` 减去空闲页与外部可分页缓存，未扣除 speculative 与 purgeable 页，基线高于 iOS App 内存压力口径，适合观察趋势变化。
- 方向依赖 SpringBoardServices 私有接口；接口失效时加速度兜底仍覆盖主要横屏场景，倒置竖屏按普通竖屏处理。
