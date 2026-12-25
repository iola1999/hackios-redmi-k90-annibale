# UniXNU NativeMetal 核查与对 K90 的参考价值（2026-12-25）

UniXNU 在 12 月下旬的更新说明中称 NativeMetal「已经足够稳定，建议所有 adreno 的移植都采用它」。本文核对它的构成、支持范围、A830 移植进度和第三方实测，并与 K90 现用的 `AnnibaleMetal` 栈对照。同期其他更新见[更新日志对照](2026-12-25-unixnu-changelog-review.md)。

核查方式为源码与提交记录阅读，外加两个 Mac 原生 Metal 对照程序。没有在 K90 上运行 NativeMetal，也没有改动 K90 代码。

## 1. 结论

- **NativeMetal 是 UniXNU 自研的 Adreno Metal 用户态驱动。** 它把 AIR 位码直接编成 Adreno 机器码并自行生成 GPU 命令流，用来替换原先经 Vulkan 转译的 `AdrenoMetal`（metal2vulkan）。
- **上游的建议针对仍在用转译路线的移植。** K90 从一开始就是 AIR → NIR → ir3 直接编译，已经具备它相对旧路线的主要优势。
- **「足够稳定」目前只覆盖 A740 和 A750。** 主线遇到其他芯片 ID 直接返回不支持；A830 有三组移植，都没有合入主线。
- **不建议 K90 整体切换，建议按项吸收。** 许可证为 BSD-2-Clause-Patent，可以借用代码并保留署名。
- **对照过程查出 K90 两处与原生 Metal 不一致的行为**，见第 6 节。一处会拒绝合法的渲染管线，另一处会丢弃命令缓冲里的工作。两处都尚未在 K90 真机上确认触发场景。

是否采用属于架构决策，选项列在第 8 节，由用户确定。

## 2. 仓库位置与核对版本

本机已有 UniXNU 主仓库的克隆。跟踪文档不写本机绝对路径，统一用环境变量 `UNIXNU_DIR` 指代，实际路径记在不入库的 `docs/analysis/local/reference-repos.md`。

```sh
git -C "$UNIXNU_DIR" fetch origin
git -C "$UNIXNU_DIR" log --oneline -20
```

主仓库只含子模块指针和跨平台补丁，驱动代码在各自的仓库里。本轮核对的版本如下。

| 仓库 | 提交 | 用途 |
|---|---|---|
| [UniXNU/UniXNU](https://github.com/UniXNU/UniXNU) | `4a9aab7`（12-25） | 主仓库，子模块指针与 XNU 补丁 |
| [UniXNU/NativeMetal](https://github.com/UniXNU/NativeMetal) | `13fdbea`（12-25） | Metal 用户态驱动 |
| [UniXNU/Adreno740](https://github.com/UniXNU/Adreno740) | `7bc4d61`（12-24） | 配套内核 GPU 驱动 |
| [kerrinz/UniXNU-zorn](https://github.com/kerrinz/UniXNU-zorn) | `1185244`（12-23） | 红米 K80，SM8650／A750，iOS 26.6.2 |
| [yzddmr6/onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos) | `v0.15.0` | 一加平板 2 Pro，SM8750／A830，自研 TurnipMetal |

## 3. 构成与双方对照

NativeMetal 仓库创建于 2026-11-26，到核对时约四周。它由四层组成：

- `cpp/air-to-nir`：解析 AIR 位码，生成 NIR，再交给 Mesa ir3 编译。
- `cpp/pm4-a740`：自写的 PM4 命令流发射器。
- `rust/`：渲染计划、资源跟踪与内核接口。
- `objc/NativeAdrenoMetalV2`：Metal 协议前端，主体是一个约 4.9 万行的 Objective-C++ 文件。

旧的 `AdrenoMetal` 仍可用 `--gpu-backend m2v` 选回。

| 维度 | K90 现用 | NativeMetal |
|---|---|---|
| 着色器 | `libannibaleair`：AIR → NIR → ir3 | `air-to-nir`：AIR → NIR → ir3 |
| 命令流 | Mesa Gallium `freedreno` | 自写 PM4 发射器 |
| 内核接口 | `AnnibaleGPU`，MSM GEM 风格 | `NativeAdrenoABI v2`，与 `Adreno740` 驱动配套 |
| 主线支持的 GPU | A830 | A740、A750 |
| 主线支持的系统 | iOS 26.6.2 | macOS 27.3、iOS／iPadOS 27 |
| OpenGL ES、`yInvert`、PVRTC | 已实现并在应用中验证 | 主线没有 `yInvert` 处理 |
| 上报的 GPU family | Apple3 | 合成器单独上报 Apple4，以使用 tile compute 模糊 |

双方着色器路线相同，差别集中在命令流。K90 复用 Mesa 的状态管理和 A8xx 硬件勘误，代价是 Gallium 的 CPU 开销和全局锁；NativeMetal 自己掌握命令流，每项硬件勘误也要自己处理。

## 4. 「足够稳定」的适用范围

12 月 18 日以来主线有 45 个提交，稳定性修复仍在进行。12 月 25 日的 HEAD 是一次整体回退：为隔离另一机型的改动，主线恢复到 `349bfcf`，#123～#129 共 7 项随之撤回。

更新日志中列为已修复的两项，图形部分仍有未关闭的条目：

| 日志条目 | 已合入 | 仍开放 |
|---|---|---|
| Chromium／Electron GPU 加速 | #81、#84、#95 | #90：A740 macOS 上 Electron／Chromium 视频花屏，哔哩哔哩 GPU 进程卡在内核 |
| 天气应用持续报错 | #87：提交时保留未结束的 pass | #118：`waitUntil*` 隐式提交导致退出天气时崩溃，作者记录修复前可稳定复现 |

其他未关闭的问题包括 #101（Photoshop Camera Raw 关闭 GPU 加速）和 #120（`simdgroup_matrix` 逐元素运算编译错误）。

## 5. A830 与 iOS 26 的移植情况

### 5.1 A830 与 A840

A830 的三组移植都以 SM8750 平板的 macOS 为目标，尚无 iOS 版本。

| 来源 | 状态 | 作者自报结果 |
|---|---|---|
| #93（BapiGso） | 维护者要求拆分后关闭，拆出的 #98、#99 开放，其余 7 部分未提交 | 拖动窗口 102 → 117.6 fps |
| #97（deanu） | 开放草稿，基于较旧的主线 | 拖动窗口 119.3～119.6 fps，天气 48.8 fps（同机 Turnip 20.6） |
| #104、#106、#107（snwct） | 作者自行关闭，在自己的分支继续开发 | 配合 UBWC 直扫，应用切换平均帧率提高 21% |

同为 Gen8 的 A840 另有一例：一加平板 3 Pro 移植 [UniXNU-iceland](https://github.com/zhangxucheng018/UniXNU-iceland)（SM8850P，macOS 27.3）自带 A8xx 支持，仓库记录为真机可用。它同样没有合入主线，`porting.toml` 仍把 GMEM 分块调优和一项 A840 回归列为待办。

### 5.2 同 SoC 项目的独立评估

一加平板 2 Pro 的作者在同一台设备上评估过 #93，没有采用，另写了基于 Turnip 的 TurnipMetal。理由和数据见其 [METAL.md](https://github.com/yzddmr6/onepluspad-2pro-macos/blob/v0.15.0/docs/METAL.md) 与 issue #432。

| 场景 | NativeMetal #93 | TurnipMetal |
|---|---|---|
| 网页滚动 | 67～73 fps | 115 fps |
| 录制一次计算派发 | 2.2 µs | 1.6 µs |
| 提交并等待 | 67 µs | 24 µs |

另外两份第三方数据的结论不一致。issue #519 中，NativeMetal 离屏 3D 快 3.2～8.5 倍，全屏模糊慢 15.8%，正式采样前累计出现 3 次 watchdog 恢复。issue #590 中，双遍模糊 TurnipMetal 为 70 fps，NativeMetal 分支为 404 fps。

这些数字来自不同版本、不同测法，只能说明自写命令流在大量小绘制和部分离屏场景有优势，桌面合成没有稳定的领先结论。

### 5.3 iOS 26

红米 K80 是目前与 K90 系统版本相同的 NativeMetal 实例：iOS 26.6.2（23G90）、A750，记录中可运行 48 个系统应用。它的滑动基准最新为 102.00 fps，提升同时来自零拷贝、三缓冲和触控中断。

该项目需要一个 1923 行的构建脚本改写上游源码，内容包括旧版内核接口的传输层、iOS 26 SDK 适配，以及限制 Apple3 family 的上报范围。K90 若切换，除同类工作外还要叠加 A830 支持。

K90 现有读数为翻页稳定段 119.5～120.0 fps、桌面滑屏 110.1 fps（见[刷新时钟对齐](2026-12-22-display-clock-and-scroll-power.md)与[吸收进展](../progress/2026-12-25-erhai-macos-absorption.md)）。双方测法不同，不能直接比较。

## 6. 对照中查出的 K90 行为差异

以下两项用 Mac（M5 Ultra）上的原生 Metal 程序取得参照结果，再与 K90 源码对照得出。K90 真机上哪些应用会触发尚未核实。

### 6.1 整数顶点格式绑定到浮点输入被拒绝（G49）

原生 Metal 允许 8 位和 16 位整数顶点格式提供给 `float`／`half` 输入，并按数值转换。K90 原来在 `air_metal_reflect_vertex.inc` 中要求两侧基础类型相同，不同就拒绝创建管线。

| 顶点格式 → 着色器输入 | 原生 Metal | K90（修复前） |
|---|---|---|
| `UChar4` → `float4` | 接受，得到 `(2, 4, 200, 255)` | 拒绝 |
| `UChar2` → `half2` | 接受，得到 `(7, 9)` | 拒绝 |
| `Short4` → `float4` | 接受，得到 `(-3, 5, 1000, -1000)` | 拒绝 |
| `Short2` → `half2` | 接受，得到 `(-7, 9)` | 拒绝 |
| `UInt4` → `float4` | 拒绝 | 拒绝 |

上游 #105 遇到的症状是 Apple 地图导航路线颜色错误。它把 32 位整数也一并放行，范围超出原生。

✅ 12 月 25 日已修复，🔍 真机未验收：

- **放行范围。** 在 Mac 上用 49 种顶点格式逐一搭配 8 种输入类型实测。8／16 位整数可提供给 `float`／`half`；32 位整数提供给浮点、整数符号不同，原生都拒绝。K90 采用同一规则。
- **取数方式。** 改用 `_USCALED`／`_SSCALED`，与原整数格式是同一个硬件格式，只多置 `VFD_DECODE_INSTR._float`。
- **宿主结果。** `air_metal_test --draw-attrib` 新增步骤 2b，`Short4` 位置加 `UChar4` 坐标的画面与归一化布局相差 0／64 个字；13 项拒绝用例保持拒绝。
- **真机入口。** `metal_drv_test --draw-attrib` 新增步骤 3b，预期与步骤 2 相差 0／64 个字。

### 6.2 对未提交的命令缓冲等待会丢弃工作（G50）

原生 Metal 中，另一个线程对尚未提交的命令缓冲调用 `waitUntilCompleted` 或 `waitUntilScheduled`，会一直阻塞到该缓冲提交并达到相应状态。对照程序延迟约 200 ms 提交，两个调用分别在 208.7 ms 和 200.3 ms 返回，数据正确。

K90 修复前的行为不同：

1. `waitUntilCompleted`（`annibalemetal_commandbuffer.inc`）发现缓冲未提交时，直接冲刷 Mesa 并把阶段改为已完成。
2. 之后真正的 `commit`（`annibalemetal_commandbuffer_submit.inc`）检查到阶段已变，直接返回。后续录制的工作被丢弃，完成回调也不会执行。
3. `waitUntilScheduled` 是空实现，立即返回。

上游 #118 的触发场景是天气应用进入后台，主线程等待一个仍在 VFX 线程上编码的缓冲。

✅ 12 月 25 日已修复，🔍 真机未验收：

- 两个等待都改为阻塞到缓冲达到「已调度」或「已完成」阶段，删除了冲刷 Mesa 并直接标记完成的分支。
- 缓冲中有未触发的事件时，原生在事件触发前不算已调度。对照程序在约 300 ms 后触发事件，`waitUntilScheduled` 随之返回；K90 的阶段变化时机相同。
- 宿主测试新增「提交前就有线程等待」的场景，确认等待期间继续录制的工作也被提交。恢复旧行为、去掉调度通知的两个变异都被拦截。
- 进程第一次走到这条路径时打印 `a thread waits for a command buffer that is not committed yet`，用于在真机上确认触发的应用。

### 6.3 待核查项

- 🔍 **计算着色器的 SIMD 宽度。** Apple GPU 固定为 32，K90 返回 ir3 的实际宽度 64。`docs/air.md` 已把它记为已知取舍。上游 #108 在 A830 上实测 MPSGraph 的 RMS norm 12 次错 8 次，改成虚拟 32 宽后全部正确。K90 的照片分析走 Espresso GPU 路径（G41、G43），应先与 CPU 结果对照再决定是否处理。
- ✅ **浮点原子运算。** `air_intrinsics.c` 原来只按操作名选择整数原子，`atomic_float` 的加法把浮点位当整数相加，结果错误且没有报错。
  - 系统相机的白平衡步骤 `MIWB::makeIlluminantMap` 会用到它，与上报 Apple3 无关。12 月 25 日先改成明确拒绝，真机上照片引擎因此初始化失败，前后摄都拍不成照片。
  - 现在加法经 Mesa 的 `nir_lower_atomics` 展开成比较交换循环，交换保持原样，其余浮点原子运算明确拒绝。`atomiccheck.py` 增加了设备内存与线程组内存的浮点用例。

## 7. 可吸收项与无需跟进项

### 7.1 可吸收

| 项目 | 上游来源与效果 | K90 现状 | 建议 |
|---|---|---|---|
| 8／16 位整数顶点格式转浮点 | #105 | ✅ 已修复，待真机验收 | G49 |
| 未提交缓冲的等待语义 | #118 | ✅ 已修复，待真机验收 | G50 |
| `device const` 加载允许重排 | `4e85bc3`；A740 `fetch_blend_heavy` 11.0 → 3.85 ms，作者推测为主因，未单独验证 | SSBO 加载没有访问标志；`constant` 已走 UBO | 本批不改，原因见表后说明 |
| 超大着色器的 spill 内存占用 | #102；编译峰值内存 2322.8 → 559.4 MiB，耗时 30.5 → 3.3 s | Mesa 同为稠密矩阵；桌面着色器经函数常量裁剪后很小 | 大型游戏编译出现内存问题时采用 |
| UBWC 压缩画面直接送显 | #104 与一加平板 PR #549 | 送显画面为线性格式 | 见[更新日志对照](2026-12-25-unixnu-changelog-review.md) |
| `nm-gpubench` 测试场景 | 有多个 A830 公开读数 | 无同类跨项目基准 | 源码不改即可编译为 iOS 程序，待真机取基线 |

`device const` 重排标志会让 ir3 把缓冲读取从 `ldib` 换成 `isam`（`ir3_compiler_nir.c` 的 `emit_intrinsic_load_ssbo`）。`isam` 经过纹理缓存，写缓冲后需要对应的失效操作，影响范围是所有读取缓冲的着色器。离线无法确认缓存一致性，A830 上的收益也没有数据，因此等 `nm-gpubench` 基线显示缓冲读取是瓶颈后再做。

### 7.2 已有等价实现

- 未绑定颜色附件的写掩码（上游 #92）：`fd6_emit.cc` 按已绑定附件屏蔽。
- 无法满足的 workgroup barrier 不终止进程（上游 #122）：补丁 `0022`、`0042` 已覆盖。
- A830 私有内存按 wave 翻倍的硬件勘误：补丁 `0038` 已覆盖。
- A830 片元着色器只用单倍线程宽度：Gallium 已处理。

### 7.3 不适用

- FP16 除法和导数展宽：只针对 A8xx 之前的 GPU。
- BC1～BC7、OpenGL-over-Metal、OpenCL 和 WindowServer 专用路径：面向 macOS。
- 按调用栈判断调用者再上报不同 GPU family：属于 `AGENTS.md` 第 6 节禁止的做法。

## 8. 决策选项

| 选项 | 内容 | 收益 | 风险 |
|---|---|---|---|
| A（12 月 25 日用户已选定） | 保留现有栈，修复 G49、G50，用 `nm-gpubench` 场景取得 K90 基线后再定性能项 | 改动范围小，已验证的 iOS 26 行为不变 | Gallium 的 CPU 开销和全局锁仍在 |
| B | 在 A 之外做单进程 A/B 探针，让一个测试程序加载 NativeMetal 的 A830 分支 | 得到同机、同系统的直接对比 | 需要适配内核接口；A830 分支更新频繁，结论会过期 |
| C | 整体切换到 NativeMetal | 与 UniXNU 共用后续修复 | A830 与 iOS 26 支持都要自行维护；GLES、`yInvert`、PVRTC 和游戏兼容需重新实现并回归 |

选择 A 的依据是目前没有测到必须更换命令流才能解决的 K90 问题。若基线显示 CPU 录制耗时是桌面或游戏的主要瓶颈，再考虑 B；届时 TurnipMetal 的方案也应一起比较，见[一加平板 2 Pro 对照](2026-12-24-erhai-macos-reference.md)。

## 9. 核查限制

- 上游性能数字多为单机单轮自报，本文只转述，没有复测。
- 第 6 节的修复只通过宿主测试与 arm64e 编译，没有上真机。参照结果来自 macOS 原生 Metal，没有在 iPhone 上重复。
- 上游主线变动频繁，引用具体实现前应重新核对提交。
