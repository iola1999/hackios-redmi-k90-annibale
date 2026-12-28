# K90 原生 iOS 系统控制与持久化设置 App 技术设计（2026-12-27）

本文档规划运行在 HackiOS（iOS 26.6.2，23G90）上的原生系统控制应用 `AnnibaleControl.app`、配套特权守护进程 `annibale-settingsd` 与跨重启持久化链路，使用户与开发者无需重编内核或重新打包载荷即可在机内调整系统特性、灵动岛挖孔遮罩、屏下 Touch ID 视觉样式、性能悬浮窗、充电开关及开发者实验项。

## 1. 可行性审计与平台边界

基于对现有代码库的实测核查，机内原生控制应用完全可行，但必须严格遵循 HackiOS 的权限、存储与显示管线契约，不采用脆弱的环境变量硬编码或表象绕过。

- **应用进程权限边界**：SpringBoard 启动的 UIKit 应用以 `mobile`（UID 501）运行。实测 `hackios-xnu-kernel/xnu/files/bsd/kern/kern_minimac.c` 与各驱动的 `SYSCTL_*` 定义可知，普通应用可直接读取 `kern.annibale.*` 只读状态，但写入未带 `CTLFLAG_ANYBODY` 的内核 `sysctl`（如 `fb_overlay`、`battery_only`、`fb_still`、`ddr_sleep_mode`、`wifi_powersave`、`cpufreq_park`、`adreno8_governor`）、写入 `IODTNVRAM`（`IODeviceTree:/options`）及维护 root 属主配置文件均要求 UID 0。因此不能由 App 直接写内核参数，必须拆分为 UIKit 前端与 root 守护进程。
- **持久化存储与 NVRAM 分区边界**：`darwin_var`（可写 APFS 数据卷，挂载在 `/private/var`）与 `darwin_nvram`（32 MiB 独立分区）均已跨重启持久化。根据[持久化 NVRAM 分析](../analysis/2026-11-16-persistent-nvram.md)及 `xnuloader/loader_04_fault_payload_nvram.inc`，`IODTNVRAM` 占用 `darwin_nvram` 的 `[0x0000, 0x4000)` 双 8 KiB CHRP bank，loader 的一次性 Fastboot 标记 `ANNFAST1` 占用 `[0x4000, 0x5000)`，后续一键切回 Android 标记 `ANNBNXT1` 预留 `[0x5000, 0x6000)`，panic 日志在 `16 MiB` 处；向 `IODTNVRAM` 写入普通键值不会与这些区域冲突。
- **启动参数覆盖现状与两层落地路径**：实测 `xnuloader/loader_05_layout_run_kernel.inc`（第 715～845 行）与 `xnu26/patches/92-pexpert%gen%bootargs.c.patch` 发现，`xnuloader` 目前已读出 `darwin_nvram` 并注入 `/chosen/nvram-proxy-data`，但尚未把 NVRAM 中的自定义参数合并进内核 `commandLine`。因此系统设置天然分为两层：运行时设置通过 `/private/var/annibale-settings/settings.plist` 持久化，由 root LaunchDaemon 立即生效并在每次开机自动重放；仅在内核早期初始化消费的启动参数则写入白名单化的 NVRAM 变量 `annibale-boot-args`，在 Phase 2 为 `xnuloader` 补齐受控白名单读取器后即可原生跨重启生效。
- **显示灵动岛与双管合成契约**：实测 `MiniFramebufferIsland.h`、`MiniFramebufferRows.inc` 与 `MiniFramebufferDirect.inc`，K90 在 `1206x2622` 逻辑分辨率上的出厂静息岛坐标为 `x=415, y=44, w=376, h=107, radius=53.5`（对应 `42+2` 顶缩进与 `152-1` 底缩进）。在 `fb_direct=1` 路径下，硬件遮罩位图映射到 `FBD_IOVA_ISLAND`（`0x7fe00000..0x80000000`，总窗口 2 MiB）并由 `vig2`/`vig3` 叠加在左右 LM 接缝（`seam=578` 面板像素）两侧。运行时调整位置与尺寸必须限制在安全盒内，并在单侧越过接缝或关闭时正确卸载／单管编程。
- **Touch ID 屏下提示契约**。`inject_sb26_fod.c` 在 `SBStatusBarWindow.layer` 上绘制指纹提示，`com.annibale.fp.hud` 通知驱动状态 `0/1/2`。五种样式共用 `sb26_refresh_fod_target()`，隐藏提示时仍向内核上报 `kern.annibale.fp_lock_target`。

## 2. 总体架构与特权安全 IPC

系统控制链路采用单向特权隔离架构，UI 应用只负责交互展示与实时遥测读取，所有写操作均经过 root 守护进程的静态白名单与边界校验。

```mermaid
flowchart LR
    App["AnnibaleControl.app (UID 501)"] -->|"UNIX Socket (LOCAL_PEERCRED)"| Daemon["annibale-settingsd (UID 0)"]
    App -->|"只读 sysctlbyname"| KernelRead["内核实时遥测 (Battery / HUD / Display)"]
    Daemon -->|"sysctlbyname (白名单 RW)"| KernelWrite["kern.annibale.* 运行时控制"]
    Daemon -->|"notify_set_state + notify_post"| SB["SpringBoard (inject_sb26_fod.c)"]
    Daemon -->|"IOKit IODTNVRAM + SYNCNOW"| NVRAM["darwin_nvram (annibale-boot-args)"]
    Daemon -->|"原子写入 + fsync"| Plist["/private/var/annibale-settings/settings.plist"]
    Daemon -->|"标志文件"| Mescal["MESCAL / sapd 开关"]
```

- **进程与部署形态**：
  - `AnnibaleControl.app`：原生 UIKit 应用（Bundle ID `com.annibale.control`），采用 `UITableViewStyleInsetGrouped`、`UINavigationController` 大标题与 SF Symbols，遵循 `AnnibaleRemote` 与 `AnnibaleGPS` 的打包方式（`platform-application` 与 `com.apple.private.security.no-container`），既可内置进 `/Applications` 也可打包为 `.ipa` 经 `trollstorehelper` 安装。
  - `annibale-settingsd`：单二进制兼任 root LaunchDaemon（`com.annibale.settingsd`，`UserName=root`，`RunAtLoad=true`，`KeepAlive=true`）与命令行工具（`apply-boot`、`get`、`set`、`reset`、`reset-group`、`status`、`bootargs`）。启动时自动执行一次 `apply-boot` 恢复数据卷配置，随后监听控制套接字。
- **IPC 通道与调用方鉴权**：
  - 使用本地流式 UNIX Domain Socket `/private/var/run/annibale-settingsd.sock`（权限 `0666`，目录 `0755`，启动前 `unlink` 清理残留节点），报文采用单行定界键值协议（单条上限 1024 字节，读写超时 2 秒），不调用 shell，不依赖 `launchd` `MachServices` 缓存改造。
  - 每次 `accept()` 后通过 `LOCAL_PEERCRED`（`struct xucred`）校验对端 UID，仅放行 `uid == 0`（root 工具）或 `uid == 501`（mobile 应用），拒绝其余用户。
  - 守护进程内置静态编译期配置表（`annibale_settings_core.c`），所有 `SET` 请求必须命中已登记键名并满足类型与上下界校验；任何未登记键、越界值、非法字符或禁止的引导参数均返回 `EINVAL`/`EACCES` 并拒绝落盘。
- **原子持久化与损坏自愈**：
  - 配置文件固定位于 `/private/var/annibale-settings/settings.plist`（标准 Apple XML 1.0 plist，权限 `0644`，root 属主），自 `44df1c2` 起采用 `schema_version=2` 稀疏覆盖格式（仅落盘偏离 `default_val` 的键，写入时先写临时文件、`fsync()` 后 `rename()` 原子替换并刷父目录）；正常启动遇到旧版 `schema_version=1` 文件时自动丢弃陈旧的已提升默认零值（`fb_pcc`、`adreno8_governor`、`fb_relbuf`、`fb_framephase`、`launch_boost`），保留真实用户修改并原子升级至 `v2`，避免固件升级回滚新默认开关。
  - 启动加载时若文件缺失、截断或语法损坏，自动回退全量出厂默认值并记录日志，不阻断开机流程；若某项运行时 `sysctl` 在旧版内核上返回 `ENOENT` 或 `ENOTSUP`，仅记录跳过并继续恢复其余项。

## 3. 设置项完整目录与分组

应用设置目录有 44 项，按电源、性能、悬浮窗、显示、指纹、常规和开发者分组。首页和搜索结果使用同一组页面入口。搜索选择先记录目标组，等 `didDismissSearchController:` 后再跳转。

### 3.1 电源、性能和悬浮窗

电源页管理 USB 充电和电池状态。性能页管理 CPU、应用启动提速及帧时序。悬浮窗单独设置样式和内容。服务保留电源分组名 `power_hud`，新增 `performance` 和 `overlay`，所有已保存的设置键不变。

| 键名 | UI 展示 | 类型与范围 | 默认值 | 落地通道 | 跨重启 |
|---|---|---|---|---|---|
| `battery_only` | 仅电池供电（暂停充电） | 布尔 `0/1` | `0` | `kern.annibale.battery_only` | 否（重启自动归 0，防止耗尽后无法充入） |
| `cpufreq_park` | 空闲停用大核 | 布尔 `0/1` | `1` | `kern.annibale.cpufreq_park` | 是 |
| `cpufreq_boost` | 触摸升频基线（MHz） | 整数 `600 .. 3000` | `1500` | `kern.annibale.cpufreq_boost` | 是 |
| `cpufreq_mhz` | CPU 最高频率上限（MHz） | 整数 `0`（不限）或 `1200 .. 4320` | `0` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `fb_frameinfo` | 帧时序回调 | 布尔 `0/1` | `1` | `kern.annibale.fb_frameinfo` | 是 |
| `fb_frameinfo_hold` | 早到帧等待刷新 | 布尔 `0/1` | `1` | `kern.annibale.fb_frameinfo_hold` | 是 |
| `fb_framephase` | 自适应帧时序 | 布尔 `0/1` | `1` | `kern.annibale.fb_framephase` | 是 |
| `launch_boost` | 应用启动提速 | 布尔 `0/1` | `1` | `kern.annibale.launch_boost` | 是 |
| `fb_overlay` | 顶部性能悬浮窗 | 枚举 `0` 关 / `1` 完整卡片 / `2` 精简条 | `0` | `kern.annibale.fb_overlay` | 是 |
| `fb_overlay_items` | 悬浮窗显示内容 | 整数 `0..255` | `0` | `kern.annibale.fb_overlay_items` | 是 |

`fb_overlay_items` 从低位到高位依次控制帧率、帧时间、CPU、GPU、内存、温度、功耗和充电信息。写入 `0` 恢复当前样式的默认内容，完整卡片为 `0xff`，精简条为 `0xe1`。显式选择的内容跨样式保留，至少选择一项。关闭悬浮窗用 `fb_overlay=0`，保留原选择。

开启自适应帧时序需要启动时具备帧回调能力，运行时仍受帧回调开关限制。按组恢复默认时，服务根据目录中是否含启动参数决定是否同步 NVRAM。

- 实时遥测卡片每 1.5 秒直接读取 `kern.annibale.battery_soc`、`battery_voltage_mv`、`battery_current_ma`、`battery_temperature_c`、`battery_charger_present`、`battery_charging`、`battery_cycles`、`battery_full_uah`、`battery_design_uah`，并兼容读取可选的 `kern.annibale.charger_state` 与 `kern.annibale.bl_nits_cap`，实时换算电池净功率（W）与健康度。

### 3.2 显示与灵动岛遮罩（Display & Island）

| 键名 | UI 展示 | 类型与范围 | 默认值 | 落地通道 | 跨重启 |
|---|---|---|---|---|---|
| `fb_island` | 灵动岛／挖孔黑条遮罩 | 布尔 `0/1` | `1` | `kern.annibale.fb_island`（Phase 2 新增） | 是 |
| `fb_island_x` | 水平位置 X（显示像素） | 整数 `0 .. (1206 - w)` | `415` | 合并写入 `kern.annibale.fb_island_rect` | 是 |
| `fb_island_y` | 垂直位置 Y（显示像素） | 整数 `0 .. 360`，且 `y + h <= 500` | `44` | 合并写入 `kern.annibale.fb_island_rect` | 是 |
| `fb_island_w` | 遮罩宽度 W（显示像素） | 整数 `48 .. 720` | `376` | 合并写入 `kern.annibale.fb_island_rect` | 是 |
| `fb_island_h` | 遮罩高度 H（显示像素） | 整数 `24 .. 240` | `107` | 合并写入 `kern.annibale.fb_island_rect` | 是 |
| `fb_island_r` | 圆角半径 R（显示像素） | 整数 `0 .. (min(w,h)+1)/2` | `54` | 合并写入 `kern.annibale.fb_island_rect`（内核钳位至 `min(w,h)*Q/2 = 53.5`） | 是 |
| `fb_still` | 静止画面节能 | 枚举 `0` 关 / `1` 暂停送帧 / `2` 暂停且降 60 Hz | `2` | `kern.annibale.fb_still` | 是 |
| `fb_pcc` | 原彩与夜览色彩调整 | 布尔 `0/1` | `1` | `kern.annibale.fb_pcc` | 是 |

### 3.3 Touch ID 屏下视觉样式（Touch ID UI）

| 键名 | UI 展示 | 类型与范围 | 默认值 | 落地通道 | 跨重启 |
|---|---|---|---|---|---|
| `fod_style` | 指示器视觉样式 | 枚举 `0` 经典指纹纹路 / `1` 极简液态玻璃环 / `2` 柔光定位点 / `3` 隐藏 / `4` 液态玻璃 | `4` | `notifyd` `com.annibale.fod.style` | 是 |
| `fod_scale_pct` | 指示器缩放 | 整数 `70 .. 140`（步进 5%） | `100` | `notifyd` `com.annibale.fod.style` | 是 |
| `fod_opacity_pct` | 指示器不透明度 | 整数 `20 .. 100`（步进 5%） | `100` | `notifyd` `com.annibale.fod.style` | 是 |
| `fod_color_preset` | 强调色 | 枚举 `0` 超声波青 / `1` 纯白 / `2` 系统蓝 / `3` 翠绿 / `4` 琥珀 | `1` | `notifyd` `com.annibale.fod.style` | 是 |

新配置和恢复默认使用白色「液态玻璃」。旧版保存设置时会写入全部持久项，无法从 `0/0` 区分默认值与手动选择的经典指纹纹路和超声波青。升级保留已保存的有效值，缺项或越界时仅恢复对应项。

首页搜索同时匹配分组、设置标题、说明、键名和枚举选项。输入「电源」或「玻璃环」可直接进入相应页面。

分组重置与全局重置先读取当前仅运行时有效的值，再应用分组内的默认值，最后写入涉及的启动参数和配置文件。若遇到实际写入错误，服务恢复原配置并重放原来的运行值，回复原错误码与恢复失败数。缺少对应接口时在响应中单独统计跳过项。`test-annibale-settings.py` 覆盖指纹通知失败、悬浮窗写入失败和旧内核缺少选项。

### 3.4 常规硬件与系统特性（General & Hardware）

| 键名 | UI 展示 | 类型与范围 | 默认值 | 落地通道 | 跨重启 |
|---|---|---|---|---|---|
| `mescal_enabled` | 原生天气本地签名（`sapd`） | 布尔 `0/1` | `1` | 标志文件 `/private/var/annibale-settings/mescal.disabled` + `sapd` 启停 | 是 |
| `wifi_powersave` | Wi-Fi 省电模式 | 布尔 `0/1` | `1` | `kern.annibale.wifi_powersave` | 是 |
| `wifi_card_sleep` | Wi-Fi PCIe 待机休眠 | 布尔 `0/1` | `1` | `kern.annibale.wifi_card_sleep` | 是 |
| `torch_max_s` | 手电筒自动限时（秒） | 整数 `0 .. 3600`（`0` 不限时） | `0` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `nfc_enabled` | NFC 硬件驱动（`nfc`） | 布尔 `0/1` | `0` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `ir_enabled` | 红外发射驱动（`ir`） | 布尔 `0/1` | `1` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `mesa_enabled` | Touch ID 指纹驱动（`mesa`） | 布尔 `0/1` | `1` | NVRAM `annibale-boot-args`（需重启） | 是 |

### 3.5 开发者与实验选项（Developer & Experimental）

| 键名 | UI 展示 | 类型与范围 | 默认值 | 落地通道 | 跨重启 |
|---|---|---|---|---|---|
| `gpu_log` | GPU 提交诊断日志 | 布尔 `0/1` | `0` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `adreno8_governor` | GPU 调频策略 | 枚举 `0` 经典负载 / `1` 周期动态 | `1` | `kern.annibale.adreno8_governor` | 是 |
| `gpu_target` | GPU 负载目标（‰） | 整数 `200 .. 950` | `600` | `kern.annibale.gpu_target` | 是 |
| `cpufreq_ddr_mhz` | 触摸内存频率下限（MHz） | 整数 `0 .. 4224` | `4224` | `kern.annibale.cpufreq_ddr_mhz` | 是 |
| `cpufreq_get_ms` | SCMI 周期回读间隔（ms） | 整数 `0 .. 5000`（`0` 关闭） | `500` | `kern.annibale.cpufreq_get_ms` | 是 |
| `cpu_idle_depth` | CPU 空闲休眠深度 | 整数 `0 .. 3`（WFI/C4/CL5/SS3） | `3` | `kern.annibale.cpu_idle_depth` | 是 |
| `ufs_native_spin` | UFS 原生轮询等待（µs） | 整数 `0 .. 5000` | `250` | `kern.annibale.ufs_native_spin` | 是 |
| `battery_unplugged` | 模拟拔出 USB 线缆 | 布尔 `0/1` | `0` | `kern.annibale.battery_unplugged` | 否（重启归 0） |
| `ddr_sleep_mode` | DDR 睡眠 TCS 模式 | 枚举 `0` 安全 / `1` MC0+SH0 / `2` LDO / `3` 组合 | `0` | `kern.annibale.ddr_sleep_mode` | 否（重启归 0，防异常锁死） |
| `syssleep` | PSCI 系统休眠（`syssleep`） | 布尔 `0/1` | `0` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `fb_relbuf` | 显示 RelbufInfo 回调 | 布尔 `0/1` | `1` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `ipa_q6_halt` | 基带 SSR 停机 IPA Q6 | 布尔 `0/1` | `0` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `fb_dim_dcs` | 面板 DCS 渐变位 | 布尔 `0/1` | `0` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `annibale_usb` | 原生 USB 骨架（仅 S8 注入内核） | 布尔 `0/1` | `0` | NVRAM `annibale-boot-args`（需重启） | 是 |
| `pmic_adc5` | PMIC ADC5 探针模式（`pmic_adc5`） | 枚举 `0` 关 / `1` 只读探针 / `2` 采样 | `0` | NVRAM `annibale-boot-args`（需重启） | 是 |

## 4. 灵动岛遮罩运行时调整契约

为避免修改几何参数需要重新编译内核，Phase 2 将在 `MiniFramebufferIsland.h`、`MiniFramebufferDirect.inc`、`MiniFramebufferRows.inc` 与 `MiniFramebufferSysctls.inc` 中以最小增量引入运行时可控遮罩参数。

- **新增两个 `kern.annibale.*` RW `sysctl`**：
  - `kern.annibale.fb_island`（`INT`，`0` 关闭遮罩 / `1` 开启遮罩，默认 `1`）。关闭时软件路径清空 `fIsland`/`fIslandCopy`，`fb_direct` 路径在持有 `fLock` 且等待前帧锁存后调用 `fbd_island_unstage()` + `fbd_island_free()`，立即恢复未遮挡画面。
  - `kern.annibale.fb_island_rect`（`STRING`，读写格式 `"%d,%d,%d,%d,%d"` 即 `x,y,w,h,r`，写入 `"default"` 恢复出厂默认值 `415,44,376,107,54`）。
- **边界与内存安全约束**：
  - 逻辑分辨率非 `1206x2622` 时保持原有无岛行为；有效范围强制限制为 `48 <= w <= 720`、`24 <= h <= 240`、`0 <= x <= 1206 - w`、`0 <= y <= 360`、`y + h <= 500`、`0 <= r <= (min(w,h) + 1) / 2`。
  - 最大遮罩位图内存为 `720 * 240 * 4 = 691,200` 字节，远小于 `FBD_IOVA_ISLAND`（`0x7fe00000..0x80000000`，2 MiB）地址窗，且 `y + h <= 500` 保证遮罩始终位于顶部状态栏区域，无法遮挡屏幕主体或锁屏密码键盘。
  - 当 `r >= min(w, h) / 2`（包括默认值 `54` 对应 `h=107`）时，内核将半径精确钳位为 `min(w, h) * FB_ISLAND_Q / 2`，与原厂 `fb_island_capsule_of()` 的 `53.5 px` 胶囊逐像素一致。
- **双 LM 接缝适配**：`fb_direct=1` 路径按 `left`、`right` 与 `seam`（578 面板像素）的关系自动选择双管（跨接缝用 `vig2`+`vig3`）或单管（完全位于左侧仅启 `vig2`，完全位于右侧仅启 `vig3`）；重编程前先等待当前帧锁存并同步刷新全屏脏标记。

## 5. Touch ID 屏下提示 5 套样式与即时同步

Touch ID 视觉样式由 `annibale-settingsd` 编码为一个 64 位无符号状态字，经 Darwin `notifyd` 通道 `com.annibale.fod.style` 即时广播给 SpringBoard 的 `inject_sb26_fod.c`，零磁盘轮询、毫秒级生效。

- **64 位紧凑编码 ABI**（定义在 `annibale_settings_core.h`）：
  - `bits [0..3]` 的版本魔数为 `0x5`。读到未初始化或格式错误的值时，SpringBoard 使用白色「液态玻璃」，缩放与不透明度均为 100%。
  - `bits [4..7]`：`style`（`0` 经典指纹纹路 / `1` 极简液态玻璃环 / `2` 柔光定位点 / `3` 隐藏 / `4` 液态玻璃）。
  - `bits [8..15]`：`scale_pct`（钳位 `70..140`）。
  - `bits [16..23]`：`opacity_pct`（钳位 `20..100`）。
  - `bits [24..27]`：`color_preset`（`0` 超声波青 / `1` 纯白 / `2` 系统蓝 / `3` 翠绿 / `4` 琥珀）。
- **5 套独立视觉设计**（共享核心路径与调色板定义在 `annibale_fod_render.h`，App 交互预览与 SpringBoard 使用同一套几何与配色）：
  1. **经典指纹纹路（Classic Fingerprint Glyph）**：保留 K90 当前 Scheme B 识别度，包含 7 段同心椭圆指纹脊线、半透明光晕底盘与按压加速扩散的超声波脉冲环。
  2. **极简液态玻璃环（Minimal Ring / Liquid Glass）**：贴合 iOS 26 视觉语言，由高对比外镜面描边、低饱和玻璃内填充与细腻内同心环组成，按压时以平滑呼吸缩放与高光环反馈，无复杂脊线。
  3. **柔光定位点（Soft Halo Dot）**：低视觉干扰方案，以 14 pt 柔和中心光点配双层羽化外光环指示超声波传感器圆心，在浅色与深色壁纸上均不突兀。
  4. **隐藏（Hidden / Off）**：隐藏全部视觉子图层并停止脉冲动画，但 `sb26_refresh_fod_target()` 仍依据 `com.annibale.fp.hud` 与 `SBLockScreenManager` 正常上报 `kern.annibale.fp_lock_target=1`，保证盲按指纹解锁功能完全可用。
  5. **液态玻璃**使用透明中心、细亮边与弧形高光模拟玻璃质感。按压时增强高光。默认状态字为 `0x01646445`，对应纯白、大小 100%、不透明度 100%。

## 6. 启动参数持久化与防变砖护栏

针对必须在内核早期初始化读取的开关（如 `syssleep`、`fb_relbuf`、`fb_dim_dcs`、`ipa_q6_halt`、`nfc`、`ir`、`mesa`、`cpufreq_mhz`、`torch_max_s`、`gpu_log`、`annibale_usb`），采用双端强白名单加安全旁路设计，确保任意异常输入都无法阻断启动或锁死 Fastboot 恢复。

- **独立 NVRAM 变量与零默认污染**：
  - 守护进程只读写 `IODTNVRAM` `common` 分区中的专用键 `annibale-boot-args`，绝不覆写苹果原版 `boot-args` 或 `backlight-*` 变量，写后立即触发 `IONVRAM-SYNCNOW-PROPERTY` 同步至 `darwin_nvram`。
  - 当所有启动参数项均处于出厂默认值时，`annibale-boot-args` 置为空字符串，启动命令行与原厂载荷逐字节一致。
- **双端同构正白名单 + 硬拒绝黑名单**：
  - 仅 12 个安全 `key=int` 键允许写入与解析：`torch_max_s`、`cpufreq_mhz`、`nfc`、`ir`、`mesa`、`gpu_log`、`syssleep`、`fb_relbuf`、`ipa_q6_halt`、`fb_dim_dcs`、`annibale_usb`、`pmic_adc5`。
  - 严禁任何引导、根卷、存储、内存布局、多核或 USB 交接参数进入持久化通道，显式黑名单涵盖：`rd`、`rootdev`、`root_apfs`、`ufs`、`ufs_native`、`boot_defaults`、`usb_handoff`、`cpus`、`bootcpu`、`physbase`、`memsize`、`lowdma`、`battery_shared_pa`、`ufs_shared_pa`、`debug`、`serial`、`autounlock`、`launchd_unsecure_cache`。
  - 字符串总长度严格上限 256 字节，字符集仅允许 `[a-z0-9_= ]`，任何非法字符或越界数值直接整项丢弃。
- **Phase 2 loader 合并与安全旁路**：
  - 在 `xnuloader/loader_05_layout_run_kernel.inc` 中，仅在非最小模式（命令行不含 `boot_defaults=0` 且不含 `annibale_nvram_args=0`）且非五指退回恢复路径时，从已通过 Adler-32 校验的 `nvram_image` 提取 `annibale-boot-args`，逐 token 通过同构白名单与数值范围校验后追加到命令行末尾（使显式工具载荷命令行可通过 `annibale_nvram_args=0` 一键绕过全部用户持久化参数，保证 Fastboot 与恢复链路永远不受影响）。
- **一键复位安全网**：App 首页底部与开发者页均提供「恢复全部出厂默认（Reset All to Defaults）」操作，经二次确认后由守护进程原子重置 `settings.plist`、立即回写所有运行时 `sysctl`、广播默认 Touch ID 样式、恢复 `MESCAL` 启用，并清空 NVRAM `annibale-boot-args`。

## 7. 集成和验收

### 7.1 固件内置

`userland/compile_targets.py` 编译控制应用和服务，`userland/build.sh` 与 `tools/k90auto/package_control.py` 使用同一份应用资源和软件包清单。安装服务依照 IPA 摘要判断是否更新。签名包、安装程序和根盘内容分别校验。软件包管理与单次安全启动见[控制应用扩展](2026-12-27-control-app-rootless-and-settings-expansion.md)。

### 7.2 2026-12-27 真机记录

W6D 首轮自动升级成功，`reuse-w6d-control/run/s052.log` 中 `builtin-app status=installed attempts=1 rc=0`。升级前已在运行的旧应用仍显示 40 项，升级完成后重开显示 44 项。新版确认电源、性能和性能悬浮窗独立，搜索 `Fb` 得到 15 项，副标题为正常中文。

通过界面依次切换 `fb_overlay/fb_overlay_items`，内核读数为 `1/0 → 2/0 → 2/229 → 2/0 → 1/0`。精简条增加 CPU 后再恢复默认，最后回到原有完整卡片。两种模式下各 255 组非零掩码的像素检查见内核仓库 `test-fb-direct-hud.py` 与 `test-framebuffer-overlay.py`。

W6G 的宿主测试从 44 项设置中选择了 190 次搜索结果。按「电源」「玻璃环」「纯白」「自定义」检索均能进入对应页面。搜索行显示样式名、颜色和带单位的数值。临时程序和摘要见本地 `docs/analysis/local/w6g-review/`。最后一版结果行的显示只完成了宿主复验。

用户态与日常打包共用 [control_ipa.py](../../hackios-xnu-userland/userland/control_ipa.py) 生成图标、签名和固定时间戳的 IPA。独立构建与发布配置打包的应用、设置服务、软件包导入程序分别逐字节相同。调整代码后需重建旧打包目录，构建检查见[发布清单](release-checklist.md#4-构建与比对)。

### 7.3 2026-12-28 稀疏配置迁移、硬件 PCC 默认启用与无根注入验收（Wave 27～32）

Wave 27A 在 K90 上确认 `设置 -> 显示与亮度` 原生显示「原彩显示」与「夜览」开关，切换操作触发 `266` 次 DPU `DSPP_{0,1}` 硬件 PCC 写入（`pcc=0x1,0x1`、零故障零闪烁）。随后内核 `4c88e4f6` 将 `fb_pcc` 默认提升为 `1`（受 `boot_defaults=0` 与安全图形模式守卫），用户态 `c1b769c` 与 `44df1c2` 同步 5 项目录默认值并实现 `settings.plist` `schema_version=2` 稀疏覆盖与 `v1 -> v2` 自动迁移。

Wave 30 与 Wave 32 纯默认启动在 K90 实测 `/private/var/annibale-settings/settings.plist` 由 `1,945 B`（`v1`）自动收敛至 `335 B` 稀疏 `v2`（仅保留用户覆盖项 `fb_overlay=1`、`fb_overlay_items=225`），`annibale-settingsd` `boot-apply ok=4 skipped=0 err=0`，开机即保持 `kern.annibale.fb_pcc=1`（`mode=1 ready=1 dspp=0x3`）、`launch_boost=1`、`adreno8_governor=1`、`fb_relbuf=1`、`fb_framephase=1` 与 `cpufreq_park=1`。

同批用户态 `c1b769c` 修复无根插件注入 4 项缺陷：纠正 `Filter` `Mode`（默认／`All` 为 AND、`Any` 为 OR）与半开区间 `CoreFoundationVersion` 校验；在 `annibale-settingsd` 加入受 21 进程黑名单与 `4094 B` 上限约束的 `kern.exec_inject` 动态目标同步（停用或安全模式自动剥离）；在 SpringBoard 增加单次非阻塞安全模式 `CFUserNotification`；并将 `count_installed_tweaks()` 统一为双目录 `.plist` 配对去重计数。

### 7.4 验收范围

- 安装并启动 `AnnibaleControl.app`，截取首页与实时电池／充电状态卡片截图，确认 UI 无截断、无开发文案泄漏。
- 在「性能悬浮窗」切换模式和显示内容，确认恢复默认保留当前模式。在「电源」切换 `battery_only`，核对电池电流与重启后恢复充电。
- 在 Dynamic Island 页实时拖动 X / Y / W / H / R 与开关并点击「恢复出厂默认」，通过 `oem screenshot` 验证面板遮罩即时移动、关闭与精准复位至 `415,44,376,107,54`。
- 在 Touch ID 页依次切换 5 套视觉样式，对照应用预览与锁屏显示。选择「隐藏图标」后验证指纹解锁。
- 修改至少一项运行时持久化项与一项安全启动参数后执行 `oem stop` 重启，验证开机后 `settings.plist` 与 `annibale-boot-args` 生效，最后执行「恢复全部出厂默认」并确认所有项恢复基线、NVRAM 覆盖清空。
