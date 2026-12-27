# Wave 5 Track I2：Metal、AIR 与 OpenGL ES 底层契约对齐与 120 Hz 显示链路静态审计

日期：2026-12-27  
适用范围：iOS 26.6.2（`23G90`）、REDMI K90（SM8750，Adreno 830）、Mesa 26.2.5 Freedreno、`libannibaleair.dylib` 与 `AnnibaleMetal`。相关规划见[iDroid 参考项吸收计划与 120 Hz 流畅度专项](../plan/2026-12-27-idroid-absorption-plan.md)和[iDroid 参考对照与对 K90 的借鉴建议](2026-12-27-idroid-reference-review.md)。

本轮参照上游 `tiann/iDroid` 所暴露的 iOS Metal、OpenGL ES 与 `QuartzCore` 契约，以洁净室方式逐项核对 K90 现有 AIR 编译器、`AnnibaleMetal` 驱动和 Freedreno 路径，并补齐实际缺口与验证工具。文中同步汇总 Track P-PERF 的显示、触控与 GMEM 静态审计结论，真机数据待 K90 实测轮补全。

## 1. 核查结论总览

| 编号 | 主题 | K90 原始状态 | 本轮处理 |
| --- | --- | --- | --- |
| I2.1 | Compute `threadgroup` 共享内存归零 | 静态与动态共享内存均未归零，Adreno 局部内存跨工作组残留旧值 | `air_zero_shared.h` + `air_entry.inc` + `air_metal_compute.inc` + `air_metal_dispatch.inc` + `NIRC_VERSION=5u` |
| I2.2 | `MTLLoadActionDontCare` 加帧缓冲读取（`[[color(n)]]`） | 未归零导致自读残留，直接全清会回退 Mesa `0039` 省带宽补丁 | 仅归零 `DontCare & fbfetch_targets`，在驱动 `endEncoding` 与 `air_metal_render_draw.inc` 双层生效 |
| I2.3 | 按 Scissor 并集收窄 GMEM `renderArea` | Freedreno A6xx+ 固定用全屏尺寸布局，且清深度时跳过条件瓦片裁剪 | 落地纯 C11 `air_render_area.h`（A830 对齐 `192×32`），待真机 `ANNIBALE_DAMAGE_PROBE` 数据再决定是否接入 Freedreno 单分块路径 |
| I2.4a | OpenGL ES `TRIANGLE_FAN` 与 clip/window 深度 | `air_metal_reflect_vertex.inc` 与 `air_metal_rast.inc` 均已原生支持 | 核对通过，无多余改动 |
| I2.4b | 分离 `Depth32Float` 与 `Stencil8` 附件 | 底层均用 `Z32_FLOAT_S8X24_UINT`，但独立模板纹理未在 Pass 前后同步 | 新增 `rwa_texture_copy_stencil()` 与 `RW_COPY_STENCIL_{LOAD,STORE}` |
| I2.4c | 延迟 MSAA Resolve 与跨格式 `RGBA8<->BGRA8` | `endEncoding` 未回填晚绑定 `_resolve[i]`，且 `air_metal_clear.inc` 拒绝跨格式解析 | `endEncoding` 统一在 `_lastDraw` 生效并支持延迟存储动作，放行 `RGBA8<->BGRA8` 及对应 sRGB |
| I2.4d | `VFX.framework` 不透明指针反射 | `air_reflection.c` 仅允许 `void*` 省略大小与对齐，拒绝不完整结构体指针 | 放行无 `air.struct_type_info` 的 `device`/`constant` 不透明指针为 `MTLDataTypeNone` |
| I2.5 | `CA_VIBRANT_CLAMP_LIMIT=1`（`U5`/`G42`） | `23G90` `QuartzCore` 默认关闭（`0.0`），8 位 SDR 目标叠加高光易溢出发白 | 已完成 `23G90` 共享缓存反汇编核实，提供实机对照参数 |
| I2.6 | 自测探针与 `G31` 页面夹具 | 缺少单二进制多契约像素自测与非对称瓦片重绘页面 | 新增 `metal-contracts-probe.m` 与 `tools/k90auto/fixtures/surface-cache.html` |

## 2. Compute `threadgroup` 共享内存并行归零

Metal 规范要求 `threadgroup` 内存首次读取前内容为零。Gallium 与 Freedreno `ir3` 分配片上局部内存（LM）时不做清零，连续派发会读到上一个工作组留下的残留数据。

`hackios-xnu-userland/tools/mesa/air/air_zero_shared.h` 新增 `air_nir_zero_shared_mem(nir, base_bytes, size_bytes)`，在计算着色器入口块最前端插入按工作组总线程数步进的 32 位并行归零循环，并在循环后插入 `SCOPE_WORKGROUP` 级别 `NIR_MEMORY_ACQ_REL` 的 `nir_var_mem_shared` 屏障，同步置位 `uses_control_barrier` 与 `uses_memory_barrier`。插入点位于核函数任何边界早退分支之前，避免部分工作组提前返回引发屏障死锁。

静态共享内存由 `air_entry.inc` 在 `air_to_nir()` 阶段归零 `[0, ALIGN_POT(shared_size, 4))`，同时把 `c.nir->info.shared_size` 与 `c.info->threadgroup_bytes` 对齐到 4 字节。

动态共享内存长度仅在派发时通过 `-setThreadgroupMemoryLength:atIndex:` 给出。`air_metal_dispatch.inc` 按 `air_entry.inc` 与 `air_imageblock.inc` 的指针布局计算 `dyn_tg_base = ALIGN_POT(static_shared_bytes, 16) + ib_bytes` 与 `dyn_tg_bytes = ALIGN_POT(threadgroup_bytes, 4)`，传入 `compute_state_for_ib()` 按 `(dyn_tg_base, dyn_tg_bytes)` 缓存克隆编译后的 CSO，并继续受 Adreno 32 KiB 共享内存上限约束。

因为静态共享内存归零改变了 `air_to_nir()` 的 NIR 输出，本轮把 `air_metal_nircache.inc` 的 `NIRC_VERSION` 从 `4u` 升至 `5u`，并在 `tools/k90auto/build-air.py` 中把 `air_zero_shared.h` 同时加入 `FILES` 与 `NIR_COMPILER_FILES`（同时把 `air_render_area.h` 加入 `FILES`），确保新旧构建不会复用到未归零的旧缓存项。

## 3. `MTLLoadActionDontCare` 与帧缓冲读取兼容 Mesa `0039`

着色器通过 `[[color(n)]]` 读取当前渲染目标，且对应附件 `loadAction` 为 `MTLLoadActionDontCare` 时，未写入像素会读出旧显存残留。若将所有 `DontCare` 附件一律改为清零，会破坏 `tools/mesa/rebase-26/0039-fd-no-gmem-for-unused-cbufs.patch` 对 CoreAnimation 25 MiB `RGBA16Float` 内存省带宽优化，导致未读写附件重新进入 GMEM。

本轮在 `air_clear_plan.h` 新增 `rwa_fbfetch_dontcare_mask()`，仅返回同时满足 `DontCare`、未被显式 `Clear` 且被着色器 `fbfetch_targets` 读取的附件掩码。为覆盖多 Draw Pass 中「第 0 次普通绘制、第 1 次帧缓冲读取」场景，驱动与 AIR 库分两层协同处理。

- `libannibaleair.dylib` 导出 `rwa_render_fbfetch_targets()` 并在 `air_metal_render_draw.inc` 中对单次调用路径清零 `fbfetch_zero` 并从 `fd_cbufs_undefined()` 剔除。
- `AnnibaleMetalRenderPipeline` 缓存 `_fbfetchTargets`，`AnnibaleMetalRenderEncoder` 记录 `_dontCareInitialMask`、Pass 首个工作项 `_firstPassWork`（`RW_COPY_CLEAR` 或首个 Draw）与 `_passFbfetchMask`。在 `endEncoding` 阶段仅把 `_dontCareInitialMask & _passFbfetchMask` 提升为 `_firstPassWork` 上的零清屏，其余未被帧缓冲读取的 `DontCare` 附件保留未定义位，不进入 GMEM。

## 4. OpenGL ES 与 VFX 契约核查与修复

### 4.1 已原生具备的项目

- `TRIANGLE_FAN`（Metal 内部图元号 `6`）：`air_metal_reflect_vertex.inc` 已直接映射为 `MESA_PRIM_TRIANGLE_FAN`，由 Freedreno `fd6_draw.cc` 下发 `DI_PT_TRIFAN`。
- OpenGL ES 深度裁剪与窗口深度：`air_metal_rast.inc` 已按 `pass_gl` 切换 `.clip_halfz = pass_gl ? 0 : 1`，`air_metal_render_draw.inc` 使用 `zscale = zfar - znear`、`ztranslate = znear` 承接 `AppleMetalGLRenderer` 已折叠好的 `[0.5, 0.5]` 视口深度变换。

### 4.2 分离 `Depth32Float` 与 `Stencil8` 附件同步

`air_metal_allocation.inc` 已为 `MTLPixelFormatDepth32Float`（`252`）与 `MTLPixelFormatStencil8`（`253`）统一分配 `PIPE_FORMAT_Z32_FLOAT_S8X24_UINT` 资源，Freedreno `fd6_blitter.cc` 也原生支持 `PIPE_MASK_S` 直接在两个资源的 `stencil` 平面间拷贝。原有 `AnnibaleMetalRenderEncoder` 在检测到独立深度与模板纹理时，仅把深度纹理挂为 `zsbuf`，未将独立模板纹理传入或传回。

本轮在 `air_metal_clear.inc` 新增 `rwa_texture_copy_stencil()` 执行 `PIPE_MASK_S` 最近邻 blit 并标记目标已写。

驱动侧在 `annibalemetal_work_private.h`、`annibalemetal_blit.inc` 与 `annibalemetal_renderencoder*.inc` 新增 `RW_COPY_STENCIL_LOAD` 与 `RW_COPY_STENCIL_STORE`：模板 `loadAction == MTLLoadActionLoad` 时在首清或首绘前由 `_stencil` 拷入 `_depth`；Pass 实际执行过模板清屏或绘制且最终 `storeAction`（含晚调用 `setStencilStoreAction:` 覆盖后的结果）不为 `MTLStoreActionDontCare` 时，在 `endEncoding` 结束前由 `_depth` 拷回 `_stencil`。同时补齐了 `dealloc` 中漏释放的 `[_stencil release]`。

### 4.3 延迟 MSAA Resolve 与跨格式 `RGBA8<->BGRA8`

`AppleMetalGLRenderer` 对 MSAA `CAEAGLLayer` 常见流程是先以 `storeAction = MTLStoreActionUnknown`、`resolveTexture = nil` 编码绘制，结束前再调用 `setColorResolveTexture:...yInvert:atIndex:` 与 `setColorStoreAction:MTLStoreActionMultisampleResolve atIndex:`，且 MSAA 渲染缓冲常为 `RGBA8Unorm` 而呈现目标为 `BGRA8Unorm`。

原有实现存在两处缺口：一是 `recordDraw:` 仅在绘制当下拷贝 `_resolve[i]`，`endEncoding` 未将后绑定的 `_resolve[i]` 与 `_resolveYInvertMask` 同步到 `_lastDraw`（同时每次中间绘制都会重复触发一次全屏 resolve blit）；二是 `air_metal_clear.inc` 要求源与目标格式严格相等，拒绝 `RGBA8<->BGRA8`。本轮将 resolve 挂载收口到 `endEncoding` 的 `_lastDraw`（经 `AnnibaleMetalWork -setResolveTexture:atIndex:` 保持引用计数一致，并支持被晚调用的 `setColorStoreAction:DontCare/Store` 取消），并在 `air_metal_clear.inc` 新增 `resolve_formats_compatible()` 放行 `RGBA8Unorm<->BGRA8Unorm` 与 `RGBA8_SRGB<->BGRA8_SRGB`。

### 4.4 `VFX.framework` 不透明指针反射

`VFX.framework` 与部分系统着色器包含前向声明结构体指针或 `constant metal::rasterization_rate_map_data *`，其 AIR 元数据省略 `air.arg_type_size`、`air.arg_type_align_size` 与 `air.struct_type_info`。`air_reflection.c` 原先只对 `"void"` 放行缺失尺寸，其余指针直接报错失败。

本轮在 `air_reflection.c` 对 `addrspace == 1 || addrspace == 2` 且无 `air.struct_type_info` 的不透明指针返回 `data_type = 0`（`MTLDataTypeNone`）、`data_size = 0`、`alignment = alignment ? alignment : 1`（`annibalemetal_reflection.inc` 已将其映射为 `details = nil`），同时继续拒绝缺失尺寸的 `threadgroup`（`addrspace == 3`）非 `void` 指针。

## 5. `CA_VIBRANT_CLAMP_LIMIT=1` 的 `23G90` `QuartzCore` 静态核实

为评估 `U5`/`G42` 下系统材质高亮与按压反馈在 8 位 `BGRA8Unorm` 目标上过曝发白的原因，对 `23G90` `QuartzCore` 共享缓存进行了反汇编核查。

- 环境变量 `CA_VIBRANT_CLAMP_LIMIT` 位于 `QuartzCore` 浮点调试表 `0x1e61ff608[0x4a]`（地址 `0x1e61ff858`），初始化函数在 `0x183f99fb4` 将其写入全局偏移 `0x1ecd992e8 + 0x128`（`0x1ecd99410`），默认值为 `0.0`。
- 全局值在 5 处材质着色路径被读取（`0x183f24ed4`、`0x183f2f768`、`0x183f2fbf8`、`0x183fc071c`、`0x1840f88cc`）。全局值为 `0.0` 时，代码回退到图层或上下文属性 `0x166`（由 `0x183ef2230` 读取），随后在 `0x186bec070` 执行 `powf(limit, 1.0f / gamma)` 作为饱和或亮度钳制上限；非零值直接覆盖上限。
- 即使已设置 `MinEDRScalingFactorLimit = 1.0`，部分系统 vibrancy 混合路径在 8 位 SDR 缓冲上仍可能使用大于 `1.0` 的增益。设置 `CA_VIBRANT_CLAMP_LIMIT=1` 可将其钳制在 `1.0` 内，但需在 K90 真机对控制中心、桌面图标按压与锁屏材质做 A/B 对比，确认不影响正常暗色半透明观感后再决定是否默认开启。
- **2026-12-28 `U5` 亮度计算核核查**：反汇编 23G90 `QuartzCore` 的 `calculate_average_luma`（`0x18414fa3c..0x1841504f4`）与 `QuartzCore.framework/default.metallib` 的 `compute_average_luma`（`0x3832`）／`compute_sum_luma`（`0x38ca`）确认，浅色模式下状态栏与底部搜索栏自适应配色依赖两段共享内存归约计算核（`air.wg.barrier(2, 1)` + 动态 `threadgroup` 内存 + `MTLBuffer` 完成回调读回）。`air_metal_compute.inc` 已在 Wave 5 补齐动态共享内存清零，`air_metal_dispatch.inc` 在每次计算派发后发出 `PIPE_BARRIER_SHADER_BUFFER`。
- **2026-12-28 `CA_VIBRANT_CLAMP_LIMIT` 透传**：[mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py) 现支持透传可选环境变量 `CA_VIBRANT_CLAMP_LIMIT`（默认不设置，行为保持不变），并在 [test_mkjobs.py](../../hackios-xnu-userland/userland/test_mkjobs.py) 验证显式任务、`--rest` 守护进程与 `LaunchAngels` 的透传路径，供下一轮 K90 实机直接开展 `U5` A/B 对比。

## 6. Track P-PERF：120 Hz 桌面滑动与局部重绘静态审计

结合 `@thermal-sched` 的 CPU/调度审计和 `@display-gpu` 的 GPU HFI 审计，本轮从显示、触控与 Freedreno GMEM 三条链路完成静态排查。

- **触控采样与投递**：`annibale_goodix.c` 的 GT9916S 报告率为 240 Hz（可选 `GOODIX_CMD_HIGH_RATE=0xc0` 480 Hz），激活态内核轮询间隔 `GOODIX_ACTIVE_POLL_US = 2000 us`（500 Hz），抬手空闲后回落至 `GOODIX_IDLE_POLL_US = 8000 us`（125 Hz），`input26_service.c` 通过阻塞读取 `/dev/annibale-touch` 投递事件。连续滑动阶段轮询抖动不超过 2 ms；唯一潜在开销是静止后首次触碰可能承担最多 8 ms 的空闲档等待。
- **显示直扫与释放相位**：`MiniFramebufferDirect.inc` 在 `fb_direct=1` 下由 DPU 直接扫描 `backboardd` IOSurface，避免每帧 1206×2622 CPU 拷贝。`MiniFramebufferFrameInfo.inc` 中 `fb_relbuf`（type-7 `RelbufInfo` 释放回调）与 `fb_framephase`（自适应 `FrameInfo` 提前量）当前默认均为 `0`，需待 K90 真机 `ui-fps.py` 采集确认相位余量后再评估默认开启。
- **Freedreno A830 GMEM 局部重绘瓶颈**：`freedreno_devices.py` 定义 A830 为 `num_ccu=6`、`num_slices=3`、`tile_align_w=96`、`tile_align_h=32`。`freedreno_gmem.c` 在 A6xx+ 上固定以 `(0, 0, pfb->width, pfb->height)` 计算 GMEM 布局，因为 `fd6_gmem.cc` 的 `update_vsc_pipe()` 与硬件分块裁剪均假设 VSC 坐标原点为 `(0, 0)`。同时 `fd6_gmem.cc` 的 `emit_conditional_ib()` 只要检测到 `batch->cleared != 0` 就会关闭 `CP_COND_EXEC` 瓦片跳过，导致「颜色 `Load+Store` + 深度/模板 `Clear`」的局部 Scissor 重绘仍会强制全屏恢复和回写 1206×2622 全部瓦片。
- **A830 `renderArea` 对齐准备**：`hackios-xnu-userland/tools/mesa/air/air_render_area.h` 已实现纯 C11 资格判定与外扩对齐算法（`rwa_render_area_step()` 取 `lcm(tile_align_w, 64) × lcm(tile_align_h, 32)`，A830 上为 `192×32`），仅在全部颜色附件为 `Load`、无 Resolve、且 Pass 内每次绘制均带 Scissor 时收窄。由于 A830 仅在单分块（`nbins_x == 1 && nbins_y == 1`，不启用 VSC）下可直接脱离 `(0, 0)` VSC 约束，Mesa 侧 `fd6_gmem.cc` 改动需先等待 K90 实机 `ANNIBALE_DAMAGE_PROBE=1` 统计桌面滑动与日常界面的全 Scissor 帧占比后再决定投入。

## 7. 验证结果与待实机确认事项

主机侧编译与单元测试结果全部通过。

- 真实 `arm64e` Mesa 26.2.5 `-fsyntax-only`（`air_reflection.c`、`air_to_nir.c`、`air_metal.c`）：全部通过（`rc=0`）。
- 真实 iPhoneOS `arm64e` 编译检查（`annibalemetal.m` 与 `-Wall -Wextra -Werror` 下的 `metal-contracts-probe.m`）：全部通过（`rc=0`）。
- 主机 ASan+UBSan 测试套件（`air-zero-shared`、`air-render-area`、`air-resolve-stencil`、`air-clear-plan`、`air-render-reflection`、`air-nircache-key`、`air-surface-alias`、`air-view-writeback`、`air-g29-decoupling`、`air-metal-primitive`、`air-rast-cache`、`air-compute-split-limits`、`metal-i2-contracts`、`metal-rotation-resolve`、`metal-completion`、`metal-matched-sync`、`metal-shared-event`、`metal-blend-color`、`metal-blit-copy`、`metal-console-pacing`、`annibale-perf2`）：全部通过。

K90 真机（`12377-w5a`）首轮 `metal-contracts-probe` 已验证 5/6 项像素契约与动态共享内存归零通过，并对静态共享内存探针做了根因修正。

- ✅ `fbfetch-dontcare`（`L=(64,255,0,255) R=(64,0,0,255)`）、`scissor-load-store`（`in=(0,0,255,255) out=(255,0,0,255)`）、`separate-depth-stencil`（`px=(0,255,0,255)`）、`late-msaa-resolve`（`top=(255,0,0,255) bot=(0,0,255,255)`）、`rotated-srgb-view`（`px=(188,188,188,255)`）及 `threadgroup-zero` 动态分支（`dyn_or=0x00000000`）均在 Adreno 830 上一次通过。
- 首轮 `threadgroup-zero` 静态分支报 `static_or=0xedededde`，经同份 MSL 在 Apple Silicon 原生 Metal 复测，得到完全相同的 `staticThreadgroupMemoryLength=0` 与 `or=0xedededde`（`0xa5a5a59a | 0xcccccccc`）。原因是初版 `tg_check_static` 对内部 `threadgroup` 数组没有任何写入，Apple Metal LLVM 前端将未写内部 `addrspace(3)` 全局变量折叠为 `undef` 并消除整条输出存储。
- 已修正 `metal-contracts-probe.m` 的 `tg_check_static`，加入运行期条件写入（`write_mask=0` 全零复测与 `write_mask=1` 偶通道写／奇通道读零复测）、独立 `poisonBuf` 与 `staticThreadgroupMemoryLength >= 256` 断言；修正后在 Apple Silicon 原生 Metal 5 项通用自测全部通过（`PASS threadgroup-zero: tg_len=256 static=0 partial=0 dyn=0`）。

以下事项待下一轮 K90 真机确认。

- 🔍 在 K90 上复跑修正后的 `metal-contracts-probe.m`，确认 6/6 全通过（含 `tg_len=256 static=0 partial=0 dyn=0`）。
- 🔍 在 K90 Safari 打开 `tools/k90auto/fixtures/surface-cache.html` 并滚动截屏，核对 `G31` 非对称瓦片是否存在行距错位或撕裂。
- 🔍 在 K90 真机实测 `CA_VIBRANT_CLAMP_LIMIT=1` 对控制中心与主屏按压高亮的影响，并结合 `ui-fps.py` 与 `ANNIBALE_DAMAGE_PROBE=1` 数据决定 Freedreno 单分块 GMEM 收窄与 `fb_relbuf=1`/`fb_framephase=1` 后续动作。
