# G46：原神进入 3D 场景后的残余渲染异常

适用版本：iOS 26.6.2（23G90），内核 `12377-v033`，AIR 库 UUID `85b7535c-2dfe-3c99-9d1a-be6e98003fc9`。本文从 `kernel-12377-v033-g45uclz` 轮开始跟踪，结论未定时只记录已核实事实和待验证假设。

## 1. 当前现象

用户提供的两张实屏图已保存在 `docs/progress/evidence/genshin-g46/`。加载图里建筑与地面大多只剩深色轮廓，背景呈现高饱和绿色、橙色和蓝色渐变；3D 场景图里地形、水面和角色整体偏暗并呈蓝色单色化，右侧有一片亮绿色草地，画面中部有一大块青色光束。

这两张图证明异常贯穿进入场景前后。它们还不能单独说明每一类颜色来自哪一个丢失的资源或哪一条失败的命令，需要和日志中的时间、队列号及源码契约逐项对应。

## 2. 日志中已经核实的事实

`kernel-12377-v033-g45uclz` 轮的原神进程是 pid 333。跨 68 份环形日志快照按提交号去重后，压缩纹理创建失败共有 824 个「提交号 + 纹理形状」事件，涉及 155 种形状。格式包括 `MTLPixelFormatASTC_4x4/6x6/8x8/10x10/12x12` 的 LDR 与 sRGB 版本，也包括少量 `MTLPixelFormatPVRTC_*`；类型同时有 `MTLTextureType2D` 和 `MTLTextureTypeCube`。

这些创建调用的共同点是 `usage 0x15`，即 `MTLTextureUsageShaderRead | MTLTextureUsageRenderTarget | MTLTextureUsagePixelFormatView`。首批集中在 q2601～q3716，对应启动与加载；第二批集中在 q82491～q82927，对应进入试玩场景。进入场景后还出现 128×128 和 256×256 的 ASTC cube 纹理创建失败。

同一轮日志中有 11 个 `MTLPixelFormatStencil8` 创建失败事件。尺寸包括 2622×1206、1620×744、810×372 和 128×128；usage 多数也是 `0x15`。报错文本为 Adreno 不能让该格式作为 2D 纹理同时采样和测试。

q82620 出现一次 `command buffer failed: texture copy requires identical pixel formats`。随后 q82624～q82629 连续六个提交号都因 `colour attachment 0 is a MTLTextureTypeCube` 而失败。整轮按提交号去重共有 90 个这样的 draw failure，后续大致按每帧六个提交号重复，符合逐面渲染 cube 纹理的形态；这是当前推断，尚未用调用参数直接证明六个提交号分别对应六个面。

## 3. 源码中的三条过严检查

`hackios-xnu-userland/tools/mesa/air/air_metal_allocation.inc` 目前在创建阶段直接拒绝带 `MTLTextureUsageShaderWrite` 或 `MTLTextureUsageRenderTarget` 的压缩纹理。问题在于 usage 是能力声明，Unity 给大量只采样资源也传 `0x15`；如果原生 Metal 允许这种创建，当前检查会把大量 ASTC/PVRTC 资源直接变成 nil。

同一文件按 `usage` 同时请求采样、写入和渲染绑定。`Stencil8` 因 `0x15` 中的 read 位被迫走「采样 + 深度模板」组合查询，freedreno 不支持该组合时整个纹理创建失败。若原生 Metal 只禁止实际采样或实际写入，创建阶段同样过严。

`hackios-xnu-userland/tools/mesa/air/air_metal_render_draw.inc` 的 `attachment_shape_fits` 要求单采样附件类型精确等于 `MTLTextureType2D`。Metal 的渲染附件描述符有 `slice` 字段，cube 的一个面可以作为渲染目标；这条检查需要 macOS 原生矩阵复核。

`hackios-xnu-userland/tools/mesa/air/air_metal_copy.inc` 目前要求 copy 两端 Gallium 格式和 Metal 格式完全一致，并在 `copy_texture_box` 中拒绝压缩纹理。q82620 的失败还没有记录源格式和目的格式，需要先补日志或做原生矩阵，不能提前认定契约。

## 4. macOS 原生契约矩阵（2026-12-18 已测）

探针在 `docs/progress/evidence/genshin-g46/mtl-contract-probe.mm`，逐 case 单进程执行，分别测 release 与 `MTL_DEBUG_LAYER=1` 验证层，主机为 Apple M5 Ultra。原始结果在 `mtl-contract-matrix.jsonl` 与 `mtl-creation-matrix.jsonl`。

创建矩阵 80 项全部通过：RGBA8、Stencil8、Depth32Float_Stencil8、ASTC 4x4/6x6 的 LDR 与 sRGB、PVRTC，各乘 2D/cube 与 usage 0x0/0x1/0x4/0x5/0x15，release 与验证层行为一致，全部返回非 nil 纹理。**Metal 的创建对 usage 不做能力拒绝**，当前 AIR 在创建阶段拒绝压缩纹理和 Stencil8 组合直接违反原生契约。

渲染矩阵：cube 纹理直接作为颜色附件、slice 取 0/2/5，release 与验证层都成功，读回像素证明写入了正确的面。验证层对 cube 附件没有任何反对。ASTC 纹理作为颜色格式创建渲染管线时直接断言中止（`MTLPixelFormatASTC_4x4_sRGB is not color renderable`），这是管线创建期的拒绝，压缩纹理本身仍然可以创建、上传和采样。

纹理视图类型矩阵：cube→2D、cubeArray→2D、cubeArray→2DArray、2DArray→2D、2D→2DArray 单 slice 视图在两种模式下都合法；cube/cubeArray 的 cube 类型视图要求 slice 长度是 6 的倍数。这证明 Unity 渲染 cube 面有两种原生路径：直接附加 cube 纹理加 slice 索引，或先建 2D 类型视图。

纹理 copy 矩阵：同格式 copy（含 ASTC 同格式）全部成功；跨格式 copy 在验证层下全部断言拒绝，在 release 下静默完成。也就是说跨格式 copy 是「验证层非法、生产环境静默接受」的灰色行为，release 下的字节语义还需要按格式对实测。当前 AIR 直接拒绝跨格式 copy 与验证层一致，但原神确实发出了这种 copy，需要先补齐源/目的格式日志再定契约。

## 5. 已确认的根因（按证据强度排序）

**根因一：压缩纹理创建被错误拒绝。** 原神整轮有 824 个创建失败事件、155 种形状，全部仅因 usage 带 `0x15`。Unity 给普通采样纹理也标 RenderTarget/PixelFormatView 位，原生 Metal 全部允许创建。修复方向：创建时忽略压缩纹理的写入/渲染 usage 位，只给采样绑定；实际把压缩纹理当颜色附件时按原生在管线创建期失败。这条解释进入游戏前后的大面积贴图缺失。

**根因二：渲染附件的 slice 丢失且 cube 被类型检查拒绝。** 前端读了 `[attachment slice]` 但只用于 resolve；`rw_attachment_level` 只处理 level 且视图保持原纹理类型；`rwa_draw` 契约没有 slice 字段；AIR 的 `attachment_shape_fits` 要求附件类型精确等于 2D。原生契约是附件纹理加 slice 索引直接合法。修复方向：前端把附件收敛为「该 level、该 slice 的 2D（或多重采样 2D）类型视图」，复用已有 `rwa_texture_view`/`rwa_texture_set_view_slices` 机制；类型兼容表按原生矩阵补齐 cube→2D 等。

**根因三：Stencil8 创建因绑定组合不支持而整体失败。** 原生全部允许创建。修复方向：按位探测绑定能力，硬件不支持的组合在创建时降级为子集，真正用到不支持的绑定时再报错。

**待定：纹理 copy 格式对。** 需要先打印两端格式再对照 release 字节语义，本轮只补诊断。

## 6. 第四类问题：管线拒绝与阴影（已发现，未定位）

日志中还有一类与纹理无关的渲染失败：`Hidden/Internal-ScreenSpaceShadows-PCF-Specify` 渲染管线创建被拒（`(refused 0x0)`，帧 fragment 模块 7360 字节）。屏幕空间阴影是主阳光阴影的来源，它的缺失直接影响整个场景的光照。

拒绝原因尚未拿到：前端用 `RW_AGAIN` 打印原因，但首次构建发生在开机 prewarm 重放期，运行期计数不再落在 2 的幂上，整轮日志没有原因行。两个取证改进已随本轮实现：每台前 16 次拒绝无条件打印原因；`airfail-extract.py` 已把 fragment 模块保存在 `docs/progress/evidence/genshin-g46/airfail/fragment-xlatMtlMain-a059ad42.metallib`（7360 字节，FNV `a059ad42`），供主机侧复现。vertex 模块转储被日志环截断，未恢复。

## 7. 本轮实现（待真机验证）

按三条已确认根因完成实现，均未上机：

- 压缩纹理创建放宽：`air_metal_allocation.inc` 不再拒绝带写入/渲染 usage 的压缩纹理，创建时只不给压缩格式用不到的绑定；同文件给深度模板格式加了绑定降级，组合不支持时退掉采样绑定、保留模板绑定。
- cube 渲染附件：前端新增 `rw_attachment_view`，把每个附件收敛为该 level、该 slice 的 2D（或 2DMultisample）类型视图；视图类型兼容表按原生矩阵补齐 cube/cubeArray→2D/2DArray 与多重采样对。深度附件同样处理。多重采样降级纹理按底层单样本实际类型判断，不为 level 0、slice 0 的普通附件创建多余视图。
- 纹理 copy：同格式压缩 copy 在块对齐时放行（原生验证层下合法），cube 目标放行；跨格式拒绝信息现在带两端格式名、Metal 格式号、level 和 slice。

宿主验证：`test-air-pvrtc.py` 与 `test-air-texture-type-bind.py` 通过；AIR 库 arm64e 构建完成，UUID `EF4F174D-F571-3C4C-A801-D29BFAAAB5FA`；驱动 arm64e 编译通过。

已知未覆盖：Stencil8 在 freedreno 没有 `PIPE_FORMAT_S8_UINT` 的深度模板支持（`fd_pipe2depth` 无此 case），绑定降级对它无效，创建仍会失败。要真正支持需要用 Z24/Z32F+S8 组合格式仿真，留作独立项。

## 8. 修复验证轮 kernel-12377-v033-g46tex（2026-12-18 13:36 起）

载荷与上一轮唯一变量是三处修复加诊断，内核同为 `12377-v033`，启动参数不变。AIR 库 `air_uuid=ef4f174d-f571-3c4c-a801-d29bfaaab5fa`，驱动 uuid `261322ed`。原神 pid 366 走完整流程：数据准备、资源方案、试玩进入、3D 场景，随后按 Home 退后台。

### 报错计数（最终快照，对照为 g45uclz 轮）

| 签名 | g45uclz | g46tex |
|---|---|---|
| `a compressed format can only be sampled`（压缩纹理创建拒绝） | 824 个唯一形状 | 0 |
| `colour attachment 0 is a MTLTextureTypeCube ... renders into a MTLTextureType2D` | 90 个独立 queue | 0 |
| `texture copy requires identical pixel formats` | 1 个事件 | 0 |
| `command buffer failed`（全部原因） | 大量 | 0 |
| `render pipeline is refused` | 1 条（阴影） | 0 |
| `MTLPixelFormatStencil8` 创建失败 | 11 处 | 37 行（仍未支持，预期内） |

### 关键变化

- `Hidden/Internal-ScreenSpaceShadows-PCF-Specify` 本轮编译成功（`(ok 0x16eb57000)`），上一轮的拒绝消失。拒绝与创建失败同期消失，提示它依赖某项纹理创建结果，确切关联未单独验证。
- prewarm 重放 463 条管线，0 拒绝。
- 纹理 copy 跨格式拒绝整轮未出现，增强诊断没有等到样本；同格式压缩 copy 是否有真实流量未单独计数。

### 画面对照（原始截图在证据目录）

- 启动门页（`genshin-loading-g46.png`）：天空蓝色渐变、白云、建筑纵深雾效正确，对照用户原图的纯黑背景为决定性改善。右侧天空区域仍有黄色、绿色块状瑕疵，形态像压缩块级损坏或未初始化内容，疑似天空/云噪声纹理路径问题，未定位。
- 资源方案页：派蒙立绘肤色、发色、服饰颜色全部正确。
- 3D 场景（`genshin-after-enter-g46.png` 的 run 原图）：天空、白云、绿色草地与树木、岩石灰蓝色调和光照层次、水面反光均出现，对照用户原图的蓝色单色化为决定性改善。角色本体仍呈深蓝紫色暗色，缺少皮肤与服装颜色，阴影与材质不完整。

### 剩余缺陷与假设

- Stencil8 创建失败是唯一剩余纹理创建错误：全屏 2622x1206 usage 0x15 一个、810x372、1620x744、128x128 各若干。freedreno `fd_pipe2depth` 不支持 `PIPE_FORMAT_S8_UINT`，模板只能随深度组合格式存在。Unity 的模板遮罩（角色自阴影、物体掩码、粒子 stencil 写入 `Unlit/Util_HalfResParticleStencil`）全部不可用，是角色暗色与材质残缺的首要嫌疑，未证实。
- 天空块状瑕疵：候选方向是 compute 生成的 weather map、压缩纹理 buffer-to-texture 上传的块布局、或未初始化内存。需要单独取证。
- 角色暗色的其他候选：toon ramp 纹理采样、sRGB 解释、屏幕空间阴影虽编译成功但运行语义错误。

## 9. 下一步

先实现三条已确认根因的修复：压缩纹理创建放宽、cube 附件 slice 视图收敛、Stencil8 绑定降级。同时给纹理 copy 失败补源格式、目的格式、类型、level 和 slice 的一次性诊断。

真机复测以原神同一路径验收：启动页、进入场景、角色与地面材质、光照和反射分别核对，并重新统计三类报错的计数变化。copy 格式对拿到实测后再对照 macOS release 的字节语义定契约。

## 10. 本地材料

这些文件位于 Git 忽略的本地目录，整理结论时只引用路径和哈希。

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `docs/progress/evidence/genshin-g46/user-loading-anomaly.png` | 612064 | `b2b4df6c42ce703017948094c524918b9638804199348520beea9d64cc9fe1ca` |
| `docs/progress/evidence/genshin-g46/user-game-anomaly.png` | 470010 | `0ab388d26d260c059387b3011b5f4492647dc220c98a2d752c52f8826edbfddb` |
