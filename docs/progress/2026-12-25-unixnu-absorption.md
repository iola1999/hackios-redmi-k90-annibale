# UniXNU 参考项吸收进展（2026-12-25）

本文登记 [UniXNU 更新对照](../analysis/2026-12-25-unixnu-changelog-review.md)与 [NativeMetal 核查](../analysis/2026-12-25-unixnu-nativemetal.md)中各项的实现状态、离线验证范围和真机验收步骤。来源与取舍理由只在两份分析文档展开。

## 1. 状态

改动都在本地工作树，离线构建和宿主测试成功。设备可能被其他工作占用，真机验收等用户确认后再安排。

| 编号 | 改动 | 落点 | 状态 |
|---|---|---|---|
| G49 | 8／16 位整数顶点格式可提供给浮点输入 | `air_metal_reflect_vertex.inc` | 🔍 待真机验收 |
| G50 | 等待未提交的命令缓冲时阻塞到完成 | `annibalemetal_commandbuffer.inc`、`annibalemetal_completion.inc` | 🔍 待真机验收 |
| P17 | 隔空投送按 Wi-Fi 流量让路 | `lx_awdl_pace.h`、`lx_awdl.c` | 🔍 待真机验收 |
| P27 | 注册射频时设国家码 `CN`，扫描后按信标更新 | `lx_country.h`、`lx_country.c`、ath12k 补丁 `0012` | 🔍 待真机验收 |
| M6 | 相机自动曝光避开 50／60 Hz 灯光条纹 | `camera_isp.c` | 🔍 待真机验收 |
| P19 | 亮度曲线改用 K90 原厂 33 点表 | `MiniAppleARMBacklight.cpp` | 🔍 待真机验收 |
| P22 | 缓存容量识别与按组清理 | 补丁 `36`、`111`～`113` | 🔍 待真机验收 |
| P22、G29 | 指令缓存按行失效 | `ctr_el0_policy.h`、补丁 `113` | 🔍 待真机验收 |
| P22 | 去掉开发版统计与溢出检查 | `MASTER.arm64.bcm2837`、`build-macos.sh` | 🔍 待真机验收 |
| P33 | 中断风暴保护 | `gic_v3_irq.c` | 🔍 待真机验收 |
| P13 | 基带通过 TFTP 删除 `/readwrite/` 文件 | `annibale_tftp.inc` | 🔍 待真机验收 |

只写入文档、没有实现的事项：

- 天气签名转发（S12）、APNs（S22）、钥匙串类密钥加密（S23）。
- 扬声器原厂音色（M3）、UBWC 压缩画面直接送显（P22、S7）、视频半虚拟化通道（M10）。
- P13 基带重启前停止 GSI 通道的流程，设计稿已改正。

## 2. 离线验证

| 检查 | 结果 |
|---|---|
| 完整内核构建 | ✅ 成功，编译参数变化后全部对象重编 |
| 用户态编译（`COMPILE_ONLY=1`） | ✅ 成功，没有生成镜像 |
| 溢出检查范围 | 1180 个编译单元中剩 2 个 |
| 内核反汇编 | `InvalidatePoU_IcacheRegion` 与 `CleanPoC_Dcache` 和设计一致，新增占用的寄存器不影响调用方 |
| 中断、缓存、TFTP、背光、帧锁存、Metal 完成语义的宿主测试 | ✅ 成功 |
| Wi-Fi、AWDL、ath12k 的 15 项宿主测试 | ✅ 成功 |
| Metal 整数顶点格式宿主绘制 | ✅ 与 Mac 原生 Metal 的规则一致，64 个像素差异为 0 |

`test-metal-format94`、`test-metal-matched-sync`、`test-air-clear-plan`、`test-air-g29-decoupling` 与 `test-air-nircache` 失败。它们在改动前的提交上同样失败，与本批改动无关。

## 3. 真机验收

内核有四项同时改动，先整体运行一轮回归，再按需要逐项对照。

### 3.1 内核

| 项目 | 读数 | 通过条件 |
|---|---|---|
| 旧内核基线 | 刷入前读 `hw.l2cachesize` 与 `kern.ubsan.minimal.fixups` | 前者按推算为 768。后者非 0 说明旧内核确有整数溢出，新内核上不再计数 |
| 缓存容量 | `sysctl hw.l1dcachesize hw.l1icachesize hw.l2cachesize` | 依次为 65536、131072、12582912，取自同芯片的一加平板 2 Pro |
| 指令缓存类型 | `sysctl kern.annibale.ctr_el0` | 位 15:14 为 3 时走按行失效，其他值沿用整体失效 |
| 中断保护 | `sysctl kern.annibale.gic_spi` | `storms=0`，UFS 压测后各中断的 `window_most` 远低于 40000，超过 20000 时重新评估阈值 |
| 系统态开销 | 与 `12377-nfc3` 在同一动作下对比系统态时间和翻页帧率 | 系统态时间不增加，帧率不下降 |
| 应用启动 | 冷启动设置、相机、Safari 与带即时编译的网页 | 没有非法指令崩溃 |

四项改动在同一个内核里，这一轮只做功能验收，要归因性能需分开构建。

出现非法指令崩溃时，先怀疑指令缓存按行失效。出现数据损坏或 UFS 校验错误时，先怀疑缓存清理的改动。系统突然极慢时先读 `gic_spi`，UFS 中断被误屏蔽后只能每 500 ms 推进一次。

### 3.2 图形

- 运行 `metal_drv_test`，步骤 3b 应通过。
- 地图规划一条路线，路线颜色正常。
- 天气反复进出后台，画面不停住。日志若出现 `a thread waits for a command buffer that is not committed yet`，记录进程名，它说明新的等待路径确实被用到。

### 3.3 无线

国家码（P27）按下表读取，带 ath12k 调试行的几项不能设 `wifi_quiet=1`：

| 读数 | 通过条件 |
|---|---|
| `lx: the regulatory domain "CN" (4 rules)` | 早于第一次 `THE DRIVER IS ASKED TO SCAN`，2.4 GHz 与 5 GHz 各 13 个信道，6 GHz 为 0 |
| 首次按名称扫描 | `ASKED TO SCAN 26 channels` |
| `WMI no.of chan` | 射频启动时为 26。为 13 或 0 表示补丁 `0012` 没有生效 |
| `mac start 11d scan` | 不出现 |
| 首次扫描耗时 | 旧值为 98 个信道 12,390 ms、26 个信道 6,550 ms |
| 关闭再打开 Wi-Fi | 仍能扫到并连上 5 GHz 网络 |

🔍 国家码部分尚未核实的行为：

- `CN` 事件若早于驱动的注册标志到达，首次扫描可能仍是 98 个信道，之后自行恢复。出现这种情况时看第二次扫描的信道数。
- 固件扫描时是否严格按下发的信道表过滤。
- 监管域变化后，`wifid` 何时重新询问信道列表。

隔空投送（P17）：

- 打开接收，用同一文件比较改动前后的下载速度。
- 与 Mac 做一次直连传输，确认速度不下降。
- 留意 Wi-Fi 忙时对端首次连接的重试次数。

### 3.4 相机与显示

- **灯光条纹。** 在 50 Hz 灯光下用新旧两份库拍同一场景，前后摄像头各一次。对焦、曝光滑块、拍照和在相册中查看都要走一遍。
- **亮度。** 滑杆在 50% 处约 155 尼特，原来约 258 尼特。检查最低档、最高档、自动亮度，以及熄屏再亮屏后的亮度是否保持。

### 3.5 基带

- 蜂窝注册与数据保持正常，记录日志中是否出现 `unlink` 请求。
- 去掉 `SMS/TransportFallback` 替换项单独运行一次，确认它是否必需，结果写回 [P13 §9.27](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#927-commcenter-注入库的运行时替换项)。
