# Wave 5 轨 I4：硬件色彩矩阵（Night Shift 与 True Tone）DPU PCC 实现分析

适用版本：iOS 26.6.2（`23G90`）、REDMI K90（SM8750，DPU 12.0）、2026-12-27。本文记录 `IOMobileFramebufferSetMatrix`（selector 55）与 `IOMobileFramebufferGetMatrix`（selector 54）接入 SM8750 DPU 12.0 DSPP PCC v6.0 硬件管线的原生协议核实、定点编码设计与宿主验证结论。前摄环境色温传感（`cct_front` 与 `ALSSensorType=9`）由外设轨独立交付。

## 1. 用户态原生契约核实

通过静态反汇编 `23G90` 系统共享缓存中的 `IOMobileFramebuffer.framework`、`QuartzCore.framework` 与 `CoreBrightness.framework`，确认色彩矩阵的完整用户态调用链路与二进制布局。

| 组件与符号 | 23G90 虚拟地址 | 核实契约 |
|---|---|---|
| `IOMobileFramebuffer` `_IOMobileFramebufferGetMatrix` | `0x2294b8a58` | selector `54`（`0x36`），输入 1 个标量 `matrixType`，输出 `72` 字节（`0x48`）结构体，返回时核对 `outputStructCnt == 0x48` |
| `IOMobileFramebuffer` `_IOMobileFramebufferSetMatrix` | `0x2294b89f8` | selector `55`（`0x37`），输入 1 个标量 `matrixType` 与 `72` 字节（`0x48`）结构体 |
| `QuartzCore` 色彩矩阵下发路径 | `0x183efeb00..0x183efebec` | 将 `3x3` 行主序线性 RGB 浮点矩阵转换为 9 个补码有符号 `S31.32` `int64_t`（`1.0 = 1LL << 32`，`fcvtzs` 配合 `cneg`），调用 `_IOMobileFramebufferSetMatrix(fb, 9, matrix)` |
| `CoreBrightness` `HarmonySupported` | `0x1e26d6544` | 不额外查询 `IOMobileFramebuffer` 自定义 IORegistry 属性；开启 True Tone 取决于前摄色温 ALS（`ALSSensorType=9`）上报 |

## 2. SM8750 DPU 12.0 DSPP PCC v6.0 硬件映射

硬件寄存器定义对照主线 Linux `drivers/gpu/drm/msm/disp/dpu1/dpu_hw_dspp.c` 与 `dpu_crtc.c`（Qualcomm 提交 `4259ff7ae5`），并与[显示刷新与亮度设计 §5.6.3](../plan/2026-12-20-display-vsync-brightness-design.md#563-sm8750-dpu-120-dspp-pcc-v60-原子硬件补偿)中的 K90 设备树偏移一致。

- 基址与通道：`DSPP(n) = MDSS + 0x55000 + 0x2000 * n`，PCC v6.0 位于 `DSPP(n) + 0x1700`；开机阶段按只读方式读取 `CTL_LAYER_ACTIVE` 低 4 位确定活动 DSPP 掩码（K90 双 LM 通路对应 `DSPP_0` 与 `DSPP_1`）。
- 线性项布局：行主序 `M[row][col]`（`row` 为输出 R/G/B，`col` 为输入 R/G/B）直接对应偏移 `0x10 + 4 * (3 * row + col)`，即 `0x10..0x30`（`0x10=M[0][0]`、`0x14=M[0][1]`、`0x18=M[0][2]`、`0x1c=M[1][0]`、`0x20=M[1][1]`、`0x24=M[1][2]`、`0x28=M[2][0]`、`0x2c=M[2][1]`、`0x30=M[2][2]`），无需转置。
- 二次项与系数格式：对角二次项 `RR/GG/BB` 位于 `+0x64`、`+0x74`、`+0x84`。所有 33 个系数采用 18 位补码有符号定点 `s3.15`（`1.0 = 0x8000`，范围 `[-131072, +131071]`，高位按 `0x3ffff` 掩码截断）。
- 刷新顺序：逐个活动 DSPP 先写满 33 个系数寄存器（`+0x04..+0x84`），再写 `PCC_EN`（`+0x00`），随后写 `CTL_DSPP_n_FLUSH`（`CTL(ctl) + 0x13c + 4*n`）为 `BIT(4)`（`0x10`），最后将 `BIT(29)`（`FB_DPU_CTL_FLUSH_DSPP_SUBBLK`）并入 `CTL_FLUSH` 在同一 TE 边界锁存。

## 3. 色彩域自动适配与纯整数内核实现

XNU `arm64` 内核使用 `-mgeneral-regs-only` 编译，禁止浮点指令。编码逻辑封装在纯整数头文件 `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferColorMatrix.h`，由 `MiniFramebufferPCC.inc` 接入 `MiniFramebufferFlip.inc`、`MiniFramebufferUserClient.inc` 与 `MiniFramebufferSysctls.inc`。

- 自动检测线性域与 sRGB 域：在 `flip_start()` 期间只读检查所有活动 DSPP 的 `IGC`（`+0x1260`）与 `GC`（`+0x17c0`）使能位。仅当全部活动 DSPP 同时开启 `IGC` 与 `GC` 时按线性光直接量化为 `s3.15`；若 `IGC`/`GC` 处于 UEFI 旁路状态（sRGB 编码域），则自动启用伽马感知编码，避免线性增益直接作用于 sRGB 像素导致蓝通道偏暗约 3.5 倍。
- sRGB 域编码策略：对单位区间纯对角矩阵（如 Night Shift），复用 `MiniFramebufferTrack3.h` 中的 `fb_pcc_srgb_coeffs()` 生成二阶多项式 `V' = a*V + b*V^2`（写入线性对角与 `RR/GG/BB` 二次项）；对包含非对角项的一般 `3x3` 矩阵（如 True Tone 色适应与色彩滤镜），将满足 `0 < row_sum < 1` 的各行按 `srgb_oetf(row_sum) / row_sum` 等比缩放，使中性灰白点与目标色度一致。
- 16 槽位存储与静态屏即时刷新：用户态可按 `matrixType` `0..15` 读写 72 字节矩阵，默认初始化为单位阵；写入 `matrixType == 9` 且硬件 PCC 已启用时，在 `fLock -> dcs.lock` 锁序下校验 MDSS 电源与时钟状态，若屏幕静止暂停自动刷新则先恢复并立即提交单次 PCC 刷新，否则随下一次 `flip_program()`（覆盖 copy 与 `fb_direct` 两条路径）合并提交。
- 安全默认值与退出清理：在真机单帧确认 SM8750 CPU MMIO 刷新通路前，`fb_pcc` 默认保持 `0`（仅缓存与回读选择器 54/55，不触发硬件写入与静止态唤醒），支持通过启动参数 `fb_pcc=1..3` 或运行时 `sysctl -w kern.annibale.fb_pcc=1..3` 切换模式（`1` 自动、`2` 强制 sRGB、`3` 强制线性），并经只读 `kern.annibale.fb_color_matrix` 观测计数与千分比矩阵。`MiniIOMobileFramebufferQuiesce()` 与 `MiniIOMobileFramebufferPowerOff()` 均调用终端态 `fb_color_pcc_quiesce()`，关闭活动 PCC 并清除策略位，确保随后的 `flip_program(0)` 不会在退回 `xnuloader` 前重新打开 PCC。

## 4. 变更清单与验证结果

| 文件 | 变更内容 |
|---|---|
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferColorMatrix.h` | 新增纯整数 `S31.32` 编解码、sRGB/线性自动适配、16 槽位状态机、DPU PCC v6.0 写入与终端清理逻辑 |
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferPCC.inc` | 新增 `fb_pcc` 可调开关、只读附着、flip 刷新钩子、静态屏即时刷新与 quiesce 封装 |
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOMobileFramebuffer.cpp` | 新增 `kFBMethodGetMatrix = 54`、`kFBMethodSetMatrix = 55` 枚举定义（全文件 1193 行） |
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferUserClient.inc` | 实现 selector 54/55，严格校验 1 标量、槽位范围（防止 64 转 32 位截断）与 72 字节结构长度 |
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferFlip.inc` | 在 `flip_start()` 附着 PCC、在 `flip_program()` 合并 `BIT(29)`、在 `Quiesce()`/`PowerOff()` 执行硬件清理 |
| `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferSysctls.inc` | 新增读写 `kern.annibale.fb_pcc` 与只读 `kern.annibale.fb_color_matrix` |
| `hackios-xnu-kernel/tools/tests/test-fb-color-matrix.py` | 新增 C11/C++17 ASan+UBSan、`arm64 -mkernel -mgeneral-regs-only -Wconversion` 及 6 项变异测试 |
| `hackios-xnu-kernel/tools/tests/test-iomfb-selectors.py` | 补齐 selector 54/55 正常回读、槽位隔离与畸形参数拒绝用例 |
| `hackios-xnu-kernel/tools/tests/test-frame-latch.py` | 补齐 `flip_program()` 合并 `BIT(29)` 与 `Quiesce()` 校验 PCC 清理失败回退用例 |

宿主与编译检查结果如下：

- `python3 tools/run-host-tests.py fb-color-matrix iomfb-selectors frame-latch fb-track3-pcc fb-direct fb-flip-rows fb-still-over fb-frame-info fb-island framebuffer-overlay`：10 项全部通过（0 跳过、0 失败），含 6/6 变异检测命中（转置非对角项、缺失 18 位负数掩码、缺失 `CTL_DSPP_n_FLUSH`、缺失 `BIT(29)`、先开 `PCC_EN` 再写系数、quiesce 后保留策略位）。
- 实机内核同参编译校验（基于 `xnu-12377.121.6` `DEVELOPMENT_ARM64_BCM2837` `MiniIOMobileFramebuffer.cpo.json` 追加 `-Wshadow -fsyntax-only`）：退出码 `0`，新增与修改行 `0` 新增告警。

## 5. 待实机确认项

1. 读取 K90 启动态 `kern.annibale.fb_pcc_probe`，确认 `ctl0` 活动 `DSPP` 掩码与 `IGC`/`PCC`/`GC` 初值。
2. 在 K90 运行态执行 `sysctl -w kern.annibale.fb_pcc=1`，切换 Night Shift 与 True Tone，核对 `kern.annibale.fb_color_matrix` 中 `wr`/`byp`/`m9`、`fb_pcc_probe` 读回 `pcc=0x1,0x1` 与实拍屏幕色温变化，确认 CPU MMIO 刷新路径无需 `reg_dma` 即可在下个 TE 锁存；验收通过后再将 `fb_pcc` 默认值切换为 `1`。
3. 核对退出回 `xnuloader` 时 `MiniIOMobileFramebufferQuiesce()` 将 `PCC_EN` 恢复为 `0` 且 loader 界面无色偏残留。
