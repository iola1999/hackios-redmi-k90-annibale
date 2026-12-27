# ENG-08 23G90 着色器清单与最小 corpus 评估（2026-12-01）

跟进：docs/backlog/engineering.md ENG-08。适用版本：分支 k90-port 当前工作树。分析范围：静态（评估项）。

## 1. 结论（跳过：本地部分已验收，剩余属外部环境条件项）

批 14 实测 `corpus.py --ir3`：container 3971/3971、reader 3971/3971、translate 549/3971（各库分项在案），`ir3 SKIPPED 549`、`archives SKIPPED 5`——IR3 编译与执行统计需在具备离线/真机 A830 IR3 编译器与 GPU 执行环境的节点补跑，属环境条件项。

## 2. 现象与已有记录

`metallib.py`/`air_env.py`/`corpus.py`/`test-corpus-discard.py`（4/4 通过）在案。

## 3. 语料覆盖

23G90 的 3971 项均通过容器读取；已有翻译结果覆盖 549 项。IR3 阶段跳过 549 项，另有 5 个 archive 跳过。本次复跑工具级 test-corpus-discard.py，4 项成功，未执行目标 GPU 上的全部语料。

## 4. 推测

无。

## 5. 已排除的原因

「corpus 工具链缺失」——齐备且测试通过，排除。

## 6. 修复方向

具备环境后补跑 IR3 编译与执行统计；为拒绝项提炼可公开的自编最小 shader（条件触发）。

## 7. 缺口与所需条件

A830 IR3 编译器与 GPU 执行环境（外部条件）。

## 8. 来源

[语料运行器](../../hackios-xnu-userland/tools/air/corpus.py)与[工具级测试](../../hackios-xnu-userland/tools/air/test-corpus-discard.py)。

## 9. 未翻译项分类

按 `out/eng10-corpus.json` 的模块行统计，11 月 27 日的 3422 个失败结果分成六类。同一错误只去掉具体指令位置，保留失败阶段和接口名称。

| 翻译器报告的原因 | 模块数 |
|---|---:|
| 库函数 air.visible | 1956 |
| 缺入口元数据 | 1145 |
| 输入接口 air.visible_function_table | 300 |
| compute 阶段隐式 imageblock | 13 |
| builtin read sampler 签名 | 6 |
| 从空指针加载 | 2 |

前三类共 3401 项。采集对象包括库函数，不能用 3422 除以 3971 作为应用绘制失败率。两项空指针失败在后续 QuartzCore 单库报告已有翻译输出。后续报告只覆盖该库，整套语料未在同一工具版本复跑。[QuartzCore 两次翻译对照](2026-12-01-rca-g7-tile-kernels.md#9-相同模块的两次翻译)

## 10. 2026-12-28 离线 A830 ir3 实测语料扫描（Mesa 26.2.5 全 67 补丁）

本轮在隔离目录基于 `mesa-26.2.5.tar.xz` 严格应用全部 67 份补丁（11 份公用补丁与 56 份 `rebase-26/*.patch`，`--fuzz=0` 零拒绝），直接链接 `libair` 与 `libfreedreno_ir3` 构建离线 A830（`0x44050001`）编译器，补齐此前 26.x 上 `ir3 SKIPPED` 的空缺，并在 `hackios-xnu-userland@58e9c59` 下实测 22 份 iOS 26.6.2（`23G90`）系统图形、界面、壁纸与媒体 `.metallib`。

全量 22 份库共含 1910 个模块（另 1 份 `MercuryPosterExtension.appex/Space.metallib` 为预编译 Mach-O 二进制跳过），`reader` 通过 1910/1910，`translate` 通过 1621/1910，真实 A830 `ir3` 编译与汇编通过 **1577/1621（97.3%）**，零超时、零 `ir3` 后端缺陷或崩溃。

其中常规核心图形与渲染库（`QuartzCore` 176/176、`AppleMetalGLRenderer` 274/274、`CoreImage/default` 60/60、`PortraitFilters/default` 36/36、`AV1SW` 11/11、`MetalFX` 63/63、`PencilKit` 33/33、`DynamicBackgroundPosterExtension` 31/31、`SpriteKit` 19/19、`StickerKit` 20/20、`ImageIO` 15/15、`MonogramPosterExtension` 6/6、`VideoToolbox` 3/3）的已翻译模块 100% 通过 A830 `ir3` 编译。

| 库（23G90） | 模块数 | translate | A830 ir3 成功 | A830 ir3 失败 |
|---|---:|---:|---:|---:|
| `AppleMetalGLRenderer.bundle/default.metallib` | 274 | 274 | 274 | 0 |
| `QuartzCore.framework/default.metallib` | 189 | 176 | 176 | 0 |
| `CoreImage.framework/default.metallib` | 60 | 60 | 60 | 0 |
| `PortraitFilters.cifilter/default.metallib` | 36 | 36 | 36 | 0 |
| `PortraitFilters.cifilter/portrait_filters.metallib` | 135 | 0 | 0 | 0 |
| `VideoDecoders/AV1SW.metallib` | 11 | 11 | 11 | 0 |
| `MercuryPosterExtension.appex/default.metallib` | 44 | 33 | 23 | 10 |
| `DynamicBackgroundPosterExtension.appex/default.metallib` | 35 | 31 | 31 | 0 |
| `SceneKit.framework/default.metallib` | 339 | 323 | 306 | 17 |
| `VFX.framework/default.metallib` | 587 | 516 | 499 | 17 |
| 其余 11 份图形/UI/媒体库合计 | 200 | 161 | 161 | 0 |
| 合计（21 份 AIR + 1 份跳过二进制） | 1910 | 1621 | 1577 | 44 |

全部 44 项 `ir3` 失败完全归因于两处 `air_to_nir`（`tools/mesa/air/air_interface.inc`）前端缺陷，无一例属 `ir3` 后端错误：

- **40+ 标量 varying 溢出 32 槽上限（10/44，均为 `MercuryPosterExtension.appex/default.metallib` 的 `tori::{one..five}::{torusVertex,torusFragment}`）**：`air_interface.inc` 的 `varying_slot()` 直接返回 `VARYING_SLOT_VAR0 + (*next_varying)++`，未校验 32 个 `VARYING_SLOT_VAR0..31` 上限且未对标量 varying 做分量打包。5 组环面壁纸着色器各含 40～55 个 `vec3`/`float` varying（总分量仅需 12～16 个 `vec4` 槽），溢出进入 `VARYING_SLOT_PATCH*`（`>= 64`）触发 `outputs_written`/`inputs_read` 64 位掩码越界与 `ir3` 的 `ctx->so->inputs_count < ARRAY_SIZE(ctx->so->inputs)` 断言。
- **计算着色器 `[[stage_in]]` 发出非法 `load_input`（34/44：`SceneKit` 17/17 与 `VFX` 17/17，如 `skin_LBS`、`skin_var`、`blend_generic`、`copy_indexed_*`）**：`air_interface.inc` 将计算阶段的 `air.location_index` 翻译为 `location=32` 的 `nir_intrinsic_load_input`，而计算阶段在 `ir3` 无顶点输入硬件，后续需在前端按 `MTLStageInputOutputDescriptor` 降级为缓冲读取或在翻译期显式拒绝。

后续在 `tools/mesa/` 解除构建冻结后，可将离线 `air_ir3_compiler.c` 合入仓库并优先修复 `air_interface.inc` 的标量 varying 打包与 32 槽校验（解锁 `MercuryPosterExtension` 10 项壁纸着色器）及计算阶段 `stage_in` 检查。

## 11. 2026-12-28 前端修复与全量 100% ir3 通过复验（`hackios-xnu-userland@96904a3`）

`hackios-xnu-userland@96904a3` 在 `tools/mesa/air/` 与 `tools/air/` 落地了 §10 定位的全部两处前端修复与一处工具正则修正。所有已翻译模块在离线 Mesa 26.2.5 Adreno A830（`0x44050001`）编译器上的 `ir3` 通过率由 `1577/1621`（97.3%）提升至 **`1587/1587`（100.00%）**，`ir3` 失败数归零。

- **32 槽 varying 分量打包（`nir_air.h`、`air_interface.inc`、`air_entry.inc`）**：用户 varying 数量不超过 32 个的阶段维持单槽单变量行为（`component = 0`）；超过 32 个时按 6 位隔离键（`flat`、`no_perspective`、`centroid`、`sample`、整型与浮点区分、16 位与 32 位区分）做首次适配分量打包，同槽共享 `driver_location`，超出 32 个 `vec4` 槽时返回显式错误。
- **按 `(slot, component)` 链接与缓存序列化（`air_metal_render_create.inc`、`air_metal_nircache.inc`）**：`link_fragment_inputs_by_name()` 支持最多 128 个标量 varying 按名匹配 `(slot, component)`，未匹配片元输入优先分配空槽，槽满后再按 6 位键回退部分空槽，并重排紧凑 `driver_location`。`NIRC_VERSION` 升至 `6u` 并序列化 `air_varying.component`。
- **计算阶段 `[[stage_in]]` 翻译期拒绝（`air_interface.inc`）**：对非顶点、非片元阶段的有效 `air.stage_in`、`air.vertex_input`、`air.fragment_input` 返回 `air_error(c, "interface: %s in a %s shader", ...)`，`air.arg_unused` 继续返回 `nir_undef`。`SceneKit` 17 项与 `VFX` 17 项共 34 个计算内核改为在翻译期显式拒绝，不再向 `ir3` 传递无效计算阶段 `nir_var_shader_in`。
- **A830 `ir3` 同步前缀匹配（`tools/air/discardcheck.py`）**：将 `kill`/`demote` 正则更新为接受 `(ss)`、`(sy)` 等可选前缀，实测 `discard_all` 与 `discard_quad` 在 A830 `ir3` 反汇编中均检出 1 条 `(ss)kill p0.x`。

| 库（23G90，`96904a3` 复验） | 模块数 | translate | A830 ir3 成功 | A830 ir3 失败 | 相对 §10 变化 |
|---|---:|---:|---:|---:|---|
| `MercuryPosterExtension.appex/default.metallib` | 44 | 33 | 33 | 0 | 10 项 `tori` 着色器全部编译成功（原 23/33） |
| `SceneKit.framework/default.metallib` | 339 | 306 | 306 | 0 | 17 项计算 `stage_in` 翻译期显式拒绝（原 306/323） |
| `VFX.framework/default.metallib` | 587 | 499 | 499 | 0 | 17 项计算 `stage_in` 翻译期显式拒绝（原 499/516） |
| `QuartzCore.framework/default.metallib`（arch0） | 189 | 176 | 176 | 0 | 保持 176/176 |
| 其余 17 份 AIR 图形/UI/媒体库合计 | 751 | 573 | 573 | 0 | 保持 573/573 |
| 合计（21 份 AIR + 1 份跳过二进制） | 1910 | 1587 | 1587 | 0 | `ir3` 失败 44 项清零（100.00%） |

新增宿主 ASan+UBSan 测试 [test-air-varying-pack.py](../../hackios-xnu-userland/tools/mesa/tests/test-air-varying-pack.py) 覆盖 40 项（`tori::one` -> 12 槽）与 55 项（`tori::three` -> 16 槽）打包、插值与位宽隔离、32 槽溢出拒绝、非对称打包链接、未匹配输入空槽优先与 16 位隔离、计算 `[[stage_in]]` 拒绝、`NIRC_VERSION >= 6` 序列化以及 `(ss)` 正则匹配。`run-host-tests.py` 8 项 AIR 宿主测试与 iPhoneOS `arm64e` Mesa 26.2.5 `-fsyntax-only`（`air_to_nir.c`、`air_metal.c`）均通过。真机 `libannibaleair.dylib` 重编纳入下一轮打包载荷。
