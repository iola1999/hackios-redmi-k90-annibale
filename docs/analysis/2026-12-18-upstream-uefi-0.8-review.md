# 上游 hackios uefi 0.8.0 与 darwin 分支对照（2026-12-18）

本轮核查上游 [oosexgang/xnu-uefi v0.8.0](https://github.com/oosexgang/xnu-uefi/releases/tag/v0.8.0) 发布与 [oosexgang/hackios-xnu-kernel `darwin` 分支](https://github.com/oosexgang/hackios-xnu-kernel/tree/darwin) 当前提交，对照 K90 现有启动链、显示、内存、固件与功耗实现逐项判断参考价值。本轮为纯静态源码核查：未构建上游代码、未在真机运行、未修改本仓代码。文中候选改动均未排期，执行前需各自单独评审与实测。

## 1. 核对范围

| 仓库与分支 | 核对提交 | 日期 | 主要内容 |
|---|---|---|---|
| [oosexgang/xnu-uefi](https://github.com/oosexgang/xnu-uefi)（v0.8.0 快照） | `5dd464a` | 12-18 | loader 内置 super／ext4／EROFS／FAT／exFAT 文件系统、`fwread` 固件打包、`spill` 内存外溢、OpenDuet／TWRP 装机链、UEFI 内 adb |
| [oosexgang/hackios-xnu-kernel (`darwin`)](https://github.com/oosexgang/hackios-xnu-kernel/tree/darwin) | `4c336d72` | 12-18 | scanout 直扫、`fb_calm_hz`、cpufreq／thermal 重构、`rdtail`、固件按 board id 校准、Arcturus GPU 引擎 |

`darwin` 分支本轮重点核对的提交（均为 12-18）：

| 提交 | 内容 |
|---|---|
| [`3128d79c`](https://github.com/oosexgang/hackios-xnu-kernel/commit/3128d79c) | 显示：4 GiB 以下预留在编 scanout 内存、直扫 window server 帧；无人触摸时最多 60 fps；`rdtail=` |
| [`53f5832a`](https://github.com/oosexgang/hackios-xnu-kernel/commit/53f5832a) | cpufreq／thermal：限频之下仍按负载调速；触摸顶格、自发降帧分档；watchdog 杀掉进程时给出卡死位置 |
| [`93a2728d`](https://github.com/oosexgang/hackios-xnu-kernel/commit/93a2728d) | 内存：`rdtail` 映射到内核映像下方而非设备用 1 GiB；zone 地址预算 24 GiB 缩到 16 GiB |
| [`dbdc7bce`](https://github.com/oosexgang/hackios-xnu-kernel/commit/dbdc7bce) | 主板：内核固件改从 loader 的固件包读取，含触摸固件 |
| [`ae48a6aa`](https://github.com/oosexgang/hackios-xnu-kernel/commit/ae48a6aa) | Wi-Fi：按板卡上报的 board id 从手机分区读取校准；probe 请求携带速率与 802.11n 信息 |
| [`c20743ab`](https://github.com/oosexgang/hackios-xnu-kernel/commit/c20743ab) | 主板：Wi-Fi 地址由 loader 经 `/chosen` 传入；音频 DSP 放弃后不再保留最后的充电状态 |
| [`331049a6`](https://github.com/oosexgang/hackios-xnu-kernel/commit/331049a6) | 主板：兼容哈希紧跟 ELF 头的 `.mdt` 布局，与 Linux `qcom_mdt_read_metadata()` 一致 |
| [`7ea1b30a`](https://github.com/oosexgang/hackios-xnu-kernel/commit/7ea1b30a)、[`d65e8486`](https://github.com/oosexgang/hackios-xnu-kernel/commit/d65e8486) | 镜像：`METAL=1` 时补齐小型 metallib 与 CoreImage／NanoUniverse 着色器、safetyalerts 字符串 |

K90 基线以 [K90 物理内存与 XNU 启动窗口](2026-12-10-k90-memory-window.md)、[根文件系统策略](rootfs-strategy.md)、[P23 锁屏功耗对照](../plan/2026-12-14-p23-power-and-frame-pacing.md)、[G37 帧率分析 §5](2026-12-08-rca-g37-honor-of-kings-rendering.md) 与 `hackios-xnu-kernel` 提交 `879298d1` 为准。内核默认启动参数见 `xnu/files/pexpert/gen/annibale_boot_defaults.h`，现行默认含 `fb_flip=2 fb_beat=0 fb_hz=120 fb_ca_hz=120`、`cpufreq=1`、`pcie_bdf=bd_p11.elf`、`wifi_mlo=1 wifi_station=1`。

## 2. 总体结论

- 上游 0.8.0 对 K90 的参考价值集中在两处：`fb_calm_hz` 空闲限帧（机制可直接移植），以及零拷贝 scanout 的生命周期与回退设计（设计细节可借鉴，内存方案不可用）。
- 固件分区直读有分层价值：Wi-Fi 校准动态选择最具体，`super`／ext4／EROFS 全量移植成本高，且需先决定固件版本策略。
- 公告的主打项中，「最多 900 MB 内存」、Wi-Fi 驱动、通用背光、装机链路对应的是 K90 已解决或本来就没有的问题。
- 不建议在 K90 上试跑该 release：上游 `device/` 只有 redwood／enchilada／beryllium／oneplus2 四个具体产品，`sm8xxx.json` 的 `soc_examples` 虽列出 SM8750，但没有 `annibale` 产品配置，通用档为单核、`thermal=0` 的初始 bring-up 参数。即使 `fastboot boot` 能进早期画面，诊断价值也低；install 包会写分区。
- 两个仓库没有共同 merge base（本仓初始导入为压缩历史），上游又把 loader 迁往 `xnu-uefi` 并重排为 Kconfig 目录，后续同步只能按文件与功能手工移植。

## 3. 可直接借鉴项

### 3.1 `fb_calm_hz` 空闲限帧

上游实现（`MiniIOMobileFramebuffer.cpp`，提交 `3128d79c`）：

- 启动参数 `fb_calm_hz=N`，默认 60，`0` 为不限制；`CALM_AFTER_MS` 为 3000。
- 机制：最后一次触摸超过 3 秒后，按面板刷新周期计算间隔 `every`，用 `clock_delay_until(due)` 压住出帧节奏；面板刷新率不变，window server 的时钟从它等待的那一帧重新起算（`fb_queue`）。
- 上游动机注释：动态壁纸、锁屏这类自主动画在无人观看时按 120 fps 绘制，redwood 上全天占用 window server 约半个核及配套 GPU。
- 触摸时间戳复用 cpufreq 的 `darwin_touched_at()`，与 cpufreq 的触摸升频共用同一输入。

K90 适配条件已具备：`annibale_cpufreq_touched()` 提供同样的触摸时间戳，presenter 循环已有节拍对齐框架。`fb_calm_hz` 与 `fb_beat` 相互独立，现行默认 `fb_beat=0` 不影响移植。移植量为 presenter 内数十行加一处时间戳读取。

执行前需要实测确认：P23 锁屏与亮屏静置功耗变化、首次触摸的响应延迟、视频与游戏过场动画在 3 秒无触摸后被压到 60 fps 是否可接受。收益目前只有上游 redwood 的定性记录，K90 上未验证。

### 3.2 热限频联动背光上限

上游实现（`drivers/board/thermal.c`、`drivers/board/backlight.c`）：

- thermal 按限频进度线性收紧背光上限：`darwin_backlight_set_cap(th_backlight_cap(s, most, 600))`，无限制时为全亮，全部限到底时为 60%；注释说明 AMOLED 全白本身也是热源，参照 iPhone 发热降亮度；用户态可读 `hw.backlight.cap`。
- `thermal=1` 只观察记录，`thermal=2` 才主动限制；阈值为 `th_trip`／`th_clear`／`th_critical` 启动参数。
- 配套 cpufreq 重构（`53f5832a`）：此前 `thermal=2` 与 governor 互斥，所有核在空载时也停在顶档电压，POCO X5 Pro 静置桌面最热传感器 55～58 °C；现在 governor 在限频 cap 之下继续按负载调速。触摸底档（`GOV_TOUCH_MS=2000`、顶格）与自发帧底档（`GOV_FRAME_MS=40`、`GOV_FRAME_PCT=60`）分开：主屏无人操作时约 10 fps 的自主出帧曾把全部簇顶在最高档（1136 次采样全中，频率不曾低于 2400 MHz），分档后自发帧只抬到 60% 档。

K90 现状：cpufreq 已有负载 governor、step-wise 温控、电池 42／45 °C 护栏与 work interval 自发帧识别（见[温控策略对齐](2026-12-15-thermal-policy-and-geekbench7.md)），上游 governor 侧没有净增量。缺口在显示侧：全仓没有背光上限机制，热限频不影响屏幕功耗。

候选做法：在 `MiniAppleARMBacklight` 服务层最终输出前应用温控上限，需要处理三件事——上限变化时重发当前目标亮度、上限解除后恢复原亮度、DCS 失败走软件调光时同样受限。上游 60% 下限可作初始参考，K90 是否采用需实测热收益与亮度体验。

### 3.3 零拷贝 scanout 的生产化细节

上游 `3128d79c` 的 scanout 实现记录了多条只有真机迭代才能得到的经验，可直接作为 K90 `fb_direct` 的评审清单：

- **surface 识别**：window server 为显示合成的帧由 `backboardd` 申请且属性 `IOSurfaceMemoryRegion=PurpleGfxMem`，同时满足单 plane、`bpe=4`、尺寸等于显示尺寸。只按尺寸判断会误收 window server 的其他同尺寸 surface：上游记录启动早期另有一张不带该属性的同尺寸 surface 也会占用 slot，此后第三帧起无 slot 可用，三分之一的帧回退拷贝（scan5 轮）。
- **slot 数量与预留时机**：4 个 slot 在显示启动时一次性预留。上游注释记录 window server 启动后再申请已拿不到连续内存（内核 4 GiB 以下窗口此时已被分页占满）。
- **生命周期**：帧入 flip 时 retain 并 `shownReading++`，`pollFlipSettle`／`flipSettle` 确认硬件锁存后才释放前一帧；GPU 在 surface 仍被显示读取期间不会回写。
- **崩溃回收**：backboardd 崩溃后 surface 内存可能仍被 GPU 映射或显示侧持有，slot 标记 `lingering`，等 retain count 落回基准后才复用。上游记录过泄漏后果：后继帧全部回退 CPU 拷贝，帧释放晚约 14 ms，主屏只有 30 fps（hometl2 轮）。
- **直扫判定**：`scanoutOf` 要求单层、目标矩形覆盖全屏、源矩形覆盖整张 surface、BGRA、地址 64 字节对齐；录屏（`rec_secs`）与 `fb_diff` 开启时整体停用直扫。
- **缩放与回退**：pipe 的 QSEED scaler 把 surface 尺寸拉伸到面板尺寸；前若干次 flip 若出现 interface underrun，说明控制器取不到内核内存，整体撤销 flip 回到固件 framebuffer。
- **退出交还**：回 loader 前把当前 surface 单线程重绘进固件 framebuffer（多线程在该路径触发过 `Attempt to take mutex with preemption disabled` panic）。
- **收益证据**：上游注释记录拷贝路径在 A78s 上每帧耗 presenter 2～4 ms，内核每两秒消耗一秒处理器时间，整机 85 °C、核被压在 1.2～1.5 GHz。

K90 侧对应数据：修复灵动岛遮罩回读后，满屏变化时 CPU 缩放加拷贝每帧约 2.4 ms（[G37 §5](2026-12-08-rca-g37-honor-of-kings-rendering.md)）；该节同时记录长期方向为 DPU 直接扫出交换 surface 并做硬件缩放，背景见 [S7](2026-12-01-rca-s7-dpu-scale-vsync.md)。

## 4. 需要适配的候选项

### 4.1 零拷贝 scanout 的内存路径

上游方案依赖 4 GiB 以下、物理连续的 scanout 内存，K90 用不了：K90 的 IOSurface 是普通可分页内存，物理页分散且内核窗口整体在 4 GiB 以上；显示 TBU 的 IOVA 宽度为 32 位，`SSPP_SRC0_ADDR` 也是 32 位寄存器，bypass 或恒等映射都够不到任何 surface。

K90 的可行路线仍是本地草稿 `docs/analysis/local/wip-dpu-direct-2026-12-09/`（未入库）的方向：为显示流在 apps SMMU 建独立的 stage-1 翻译域（39 位 IOVA、4 KB 粒度、3 级页表），把 surface 的分散物理段映射成连续 IOVA，配合双 VIG pipe 硬件缩放（1206×2622 → 1156×2510）。草稿已包含 `MiniFramebufferDisplaySmmu.inc`、`MiniFramebufferDirect.inc` 与宿主测试 `test-fb-direct.py`。

执行时按 §3.3 清单补全生命周期与回退，并逐项真机验证：underrun 行为、flush 锁存时序、cache 一致性、多图层与视频回退、退回 loader 的交还路径、截图语义。

### 4.2 固件分区直读

上游实现（`xnu-uefi` 的 `arch/arm64/boot/src/fwread.c` 及配套文件系统）：

- loader 每次启动只读打开 `/vendor/firmware`（super 内 ext4 或 EROFS）、modem 分区（FAT）、蓝牙分区（FAT）与 `/odm`，按当前槽位后缀解析分区。
- 要读哪些文件由手机自身设备树推导：`qcom,firmware-name`、各类 `*fw*` 字符串、GPU 型号、Wi-Fi／蓝牙／触摸 compatible 等；modem、视频核与安全虚拟机明确排除。
- 命中的文件在内存中拼成 `FWPK` 包（上限 160 MB），经 `/chosen/memory-map` 的 `FirmwarePack` 交给内核，驱动按原先 RAM 盘 `fw/` 的方式取用。
- 文件系统实现（`super.c`、`ext4.c`、`erofs.c`、`fsfat.c`、`exfat.c`、`lz4.c`、`slot.c`）有宿主测试 `arch/arm64/boot/tests/fs/fstest.c`，直接编译同一批 C 文件对镜像做 `ls/cat/find/parts/slot/lz4` 验证。

K90 现状：内核已有 `modem_a/modemfirmware_a/modem_b/modemfirmware_b` 的 FAT16 读取与流式加载（`annibale_ufs_fat16_fw_read/fw_stream`），另有针对 `persist` 的最小 ext4 读取用于 RTC 同步；发布流程从手机抽取 GPU、相机、VPU、modem、蓝牙固件烘进镜像 `fw/` 并记录 SHA-256。Wi-Fi 运行时本已支持按 firmware 上报的 board id 选择 `bdwlan.eNN`，但默认启动参数固定 `pcie_bdf=bd_p11.elf`，发布包只放 `amss20.bin/regdb.bin/bd_p11.elf/phy_ucode20.elf` 约 6.9 MB（全套约 27 MB 因空间未放）。

分层评估：

1. **Wi-Fi 校准动态读取**：最具体的候选。用现有 FAT16 链从 modem 分区 `image/kiwi/` 读取 `bdwlan.eNN`、`regdb.bin`、`phy_ucode20.elf`，去掉固定 `pcie_bdf` 与打包体积限制。需先确认 Wi-Fi 初始化时 UFS 已就绪，或有明确的延后加载与回退。
2. **蓝牙与 modem 系**：沿用现有 FAT16 分区读取扩展即可，成本适中。
3. **GPU zap、相机 sensor、触摸等 `/odm` 或 super 内文件**：需要 super 逻辑卷加 ext4／EROFS 完整实现，成本最高。若做，上游文件系统源码与 `fstest` 宿主测试框架是现成参照。

动手前需要先决定固件版本策略，这是架构层取舍：

- 现行发布把固件烘进镜像并记录哈希，版本可复现、可回退，且 Android 分区被擦除后 HackiOS 仍能启动。
- 运行时直读跟随分区内容，能覆盖板卡差异并省去抽取步骤，但 Android OTA 会改变 HackiOS 的运行时输入，且依赖 Android 分区存续。
- 槽位语义需单独定义：HackiOS 常驻 `boot_a`，Android OTA 可能只写另一槽，上游「跟当前槽」的规则不能直接套用。

### 4.3 Arcturus GPU 引擎

`darwin` 分支包含完整的 Arcturus 引擎（`graphics/arcturus/`）：PM4 命令流编译、GMEM/sysmem 自适应调度、draw state 去重、control-byte folding 着色器特化、持久化 stage 缓存、UBWC 压缩与 `fake_gpu` 宿主验证。其 README 明确面向 Adreno A6xx／A7xx，K90 是 A830，寄存器、命令流与 HFI 路径存在代际差异，整体移植不合适。

K90 已有自己的 AIR→NIR→ir3 编译链、nircache 持久化、GPU 恢复与 A830 提交链。仅在遇到具体瓶颈时按点对照 Arcturus 的对应设计，不做整体跟进。

## 5. 不适合或无需跟进项

| 上游项 | 结论与理由 |
|---|---|
| OpenDuet／OpenCore／TWRP zip／机上自动构建 | 与 K90 的 Mu-Silicium + BootShim + `xnuloader` 体系结构性不同；K90 发布链已有完整的 fastboot／oem 工具 |
| UEFI 内 adb | 上游价值在于 shell、日志与分区读取；K90 的 `xnuloader` fastboot 通道已有日志、截图、分区读写、内存读取、录屏与槽位维护，无净增量 |
| `rdtail`／「最多 900 MB 内存」 | 解决 RAM 常驻系统镜像挤出内核窗口的问题。K90 自 11-08 起用 4 MiB `flashboot` 加 UFS `darwin` 系统卷，镜像不再常驻内存；16 GB 机型已用 13 GiB 窗口，zone map 也已独立缩到 16 GiB（见[内存窗口](2026-12-10-k90-memory-window.md)） |
| metallib 镜像修复（`7ea1b30a`、`d65e8486`） | 上游问题源于裁剪后的 RAM 系统镜像缺 CoreImage／NanoUniverse 着色器与 safetyalerts 资源。K90 在 `darwin` 分区部署完整原版系统卷，这些文件本来存在；K90 的 `ANNIBALE_SB_METAL`／`ICON_METAL` 处理的是哪些进程拿到 Metal 设备，层次不同 |
| ath11k Wi-Fi 驱动与 802.11n probe 修复 | 上游刚达到能扫到网络；K90 已走 WCN7850／ath12k mission mode 加 mac80211 移植层并可联网，probe 请求由 mac80211 构造，无对应缺口 |
| Wi-Fi 地址由 loader 传入（`c20743ab`） | 上游用本地管理地址或 seed 生成；K90 自 v0.2.3 起导入本机出厂 MAC，继续保留现方案 |
| 通用背光驱动 | K90 已有 DCS 0x51 写入与读回校验、CoreBrightness 仲裁、软件调光回退与亮度映射，上游无净增量 |
| `park_small` | 面向含小核簇的 Snapdragon 布局；SM8750 全为 Oryon 大核 |
| `.mdt` 哈希布局兼容（`331049a6`） | K90 的 PAS 加载链已跳过哈希段并传递完整 `.mdt` 头，当前无对应缺口 |
| iOS 27.2 迁移 | 本项目目标为未修改 iOS 26.6.2 |
| Kconfig 仓库重构 | 仅作结构参考，不跟进 |

另有一项小而清晰的健壮性修复值得记录：`c20743ab` 中音频 DSP 放弃后，电池状态不再把最后一次「插着充电器」当作当前状态，只保留最后电量。K90 电池状态链与上游不同，如日后观察到充电状态残留再对照核对。

## 6. 上游同步方式

`hackios-xnu-kernel` 与上游 `darwin` 分支没有共同 merge base：本仓初始导入是压缩后的单点历史，`git merge-base` 为空，`rev-list` 的 ahead／behind 计数不反映真实分叉。上游同时把 loader 从内核仓删除并迁入 `xnu-uefi`，内核仓重排为 Kconfig 风格目录。

后续同步按文件与功能手工移植，上游两仓作为只读参照。不建立 vendor 分支、不尝试 merge 或直接 cherry-pick。

## 7. 候选项的决策点与验证要求

本轮不执行任何改动。各候选项动手前的前置条件与验收要求：

| 候选项 | 动手前的决策 | 验收要求 |
|---|---|---|
| `fb_calm_hz` 空闲限帧 | 默认值取 60 还是其他档位，是否默认开启 | P23 功耗 A/B、首次触摸响应、120 Hz 手势、视频与游戏过场动画回归 |
| 热限频联动背光上限 | 下限比例与生效温度段 | 重负载下后摄附近温升与功耗变化、亮度恢复正确性、软件调光路径一致性 |
| 零拷贝 scanout（`fb_direct`） | 继续评审本地草稿，无需新决策 | underrun 回退、锁存时序、cache 一致性、多图层回退、loader 交还、P23 与帧间隔实测 |
| Wi-Fi 校准动态读取 | 固件版本策略（烘入跟随发布，还是运行时跟随分区） | UFS 就绪时序、board id 覆盖矩阵、回退到打包固件的路径 |
| `super`／ext4／EROFS 固件直读 | 同上，且需确认收益足以覆盖文件系统移植成本 | 上游 `fstest` 类宿主测试先行，真机分步切换 |
