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

## 9. Stencil8 仿真实现（g46tex 轮之后，待验证）

设计已定并实现，未上机。要点：

- Adreno 的模板只与深度组合存在（`fd_pipe2depth` 不支持 `PIPE_FORMAT_S8_UINT`），仿真把 Stencil8 的存储换成 `PIPE_FORMAT_Z32_FLOAT_S8X24_UINT`，深度通道闲置，模板字节在同一texel里。选 Z32F 组合而不用 Z24 的理由：它就是 Metal 自己的 Depth32Float_Stencil8，是这条栈上唯一被真实分配和渲染过的组合格式。
- 替换只发生在 resource 层：shape 保持 253，管线格式校验仍按 Stencil8 对 Stencil8；aspect 回读经 util_format 解包器，`unpack_s_8uint` 对组合格式取出同一字节，回读语义不变。
- 采样无法诚实仿真（Metal 模板采样读字节，组合存储的采样读到深度），所以 Stencil8 不给 SAMPLER_VIEW 绑定，着色器绑定模板纹理会在 draw 处按句拒绝；usage 回退也改为 DEPTH_STENCIL。
- 每条全屏模板纹理内存从约 3 MiB 变为约 25 MiB，可接受。

## 10. g46st8 轮实测：Stencil8 仿真暴露出真正的结构阻塞（决定性证据）

模板仿真按设计生效（Stencil8 创建失败归零），但同一轮立刻暴露它此前掩盖的问题，日志签名计数：

- `the depth attachment and the stencil attachment are two different textures; one texture carries both aspects here, so this pass is encoded with neither`：37429 行，贯穿全程。
- `this render pipeline is refused: a depth attachment of pixel format 252 and a stencil attachment of 253`：38 条独立管线。
- Stencil8 创建失败：0；command buffer failed：0；纹理 copy 拒绝：0。

因果链：g46tex 轮 Stencil8 创建整体失败，Unity 拿不到模板纹理，pass 只挂深度附件，深度测试照常，所以没有命中此路径；模板创建一旦成功，Unity 在场景主 pass 同时挂独立的 Depth32Float（252）与 Stencil8（253）两张纹理——Metal 原生允许，但 Gallium framebuffer 只有一个 zsbuf。现有实现把两个附件都丢弃，这些 pass 的深度测试随之失效；另有 38 条管线在创建时被整体拒绝。也就是说角色暗色、天空瑕疵等残余问题首先要怀疑的不是模板内容，而是"分离深度+模板附件"这个原生契约根本未实现。

物理约束：Adreno 的模板位只存在于深度组合格式里，一个 pass 的深度与模板数据在硬件上必然同buffer；Apple GPU 允许分开放。要在 Adreno 上仿真分离附件，唯一正确的通用方案是选定一张纹理的存储作 zsbuf，另一个 aspect 按需做 aspect 选择的拷贝（整texel拷贝会把另一通道的垃圾一起带过去，不可行）。拷贝是否必要取决于实测的 load/store action 与跨 pass 数据流，本轮先取证。

本轮现象记录：游戏进程存活且持续渲染（GPU 命令计数正常），但 scanout 截图全黑，tap 唤醒无效——与主流 pass 深度/模板全部缺失、38 条管线拒绝相互印证，视作该结构阻塞的直接后果。

## 11. 分离深度+模板附件的实现（g46zs 轮，待验证）

按 9a 的证据实现，跨 AIR 与前端两层，真机验证前记录设计要点：

- **两张纹理都按组合格式分配**：Stencil8 之外，Depth32Float 的存储也改为 Z32_FLOAT_S8X24_UINT。理由：pass 的 zsbuf 选深度纹理（深度内容跨 pass 延续性比模板重要，且深度 load 居多），它的存储就必须自带模板通道；usage 位无法预告哪张深度纹理会和模板同 pass，所以全部按组合分配。代价是每 texel 8 字节取代 4 字节。格式链已核实：fdl 格式表把 Z32_FLOAT_S8X24 采样为 32_FLOAT（深度采样语义不变），fd6_pipe2depth 映射 DEPTH6_32，`is_format_supported` 的 DEPTH_STENCIL 与 SAMPLER_VIEW 两项均满足。
- **管线创建接受 252+253**：Metal 原生允许两个附件格式不同，逐 aspect 校验后放行。
- **pass 编码不再丢弃**：分离附件时深度纹理作 zsbuf，模板的 clear/参考值/测试/写入都作用在同一份存储的模板通道上。契约层 `rwa_draw` 末尾追加 `stencil` 字段（两侧结构断言同步更新为 352/偏移 344）。
- **刻意留缺的半截**：两张纹理之间的 aspect 拷贝未实现。整 texel 拷贝会把另一通道的垃圾一起带过去（拷贝进向会毁掉深度纹理的真实深度），正确的拷贝需要专用着色器按 aspect 读写。是否需要拷贝取决于实测的 load/store action 组合，编码器对每种分离 pass 形状只打印一次签名日志（两边尺寸、格式、样本数、四个 load/store action），用这轮数据决定下一步。
- stencil-only pass 不受影响：单附件照旧走 `draw->depth`，zsbuf 是模板纹理自身的组合存储，模板语义完整。

## 12. g46zs2 轮实测：分离附件实现生效，驱动层报错归零

载荷 `kernel-12377-v033-g46zs2`（AIR 库 uuid fb8c4517）。整轮签名计数：render pipeline is refused 0、different textures 0、command buffer failed 0、Unhandled ALU 0。Stencil8 创建失败 0。门页 pillars 的远近层次、雾效、发光门体全部正确；世界场景山体遮挡、树木、水面、HUD 全部正确。证据图：`docs/progress/evidence/k90auto/kernel-12377-v033-g46zs2/`。

途中发现并修复的一个原生契约：Unity 的深度管线把 `stencilAttachmentPixelFormat` 直接设为深度格式（252），Apple 接受此创建（模板 aspect 视为不存在），此前实现按校验拒绝（59 条管线，含门页与世界主 pass），这解释了 g46zs 轮的全黑画面。现按原生语义在管线创建时归一化为 stencil_format 0。

分离 pass 签名全集（load/store：0 dontcare、1 load/store、2 clear）：

| 尺寸 | depth load/store | stencil load/store | 推断用途 |
|---|---|---|---|
| 2622x1206 | clear/dontcare | clear/dontcare | 主屏 pass，全部瞬态，无需任何拷贝 |
| 1620x744 | load/dontcare | load/dontcare | 世界渲染链，两种 aspect 都要跨 pass 连续 |
| 1620x744 | load/store | load/store | 同上，全连续 |
| 1620x744 | clear/store | clear/store | 世界渲染链，每 pass 清但保留 |
| 810x372 | dontcare/dontcare | clear/dontcare | 半分辨率链，瞬态 |
| 810x372 | clear/store | clear/dontcare | 半分辨率链，深度保留 |
| 128x128 | clear/store | clear/store | 小尺寸（阴影类） |

关键判读：深度 continuity 永远免费成立，因为深度纹理本身就是 zsbuf，深度数据不搬家。模板方面：1620x744 世界渲染链存在 stencil load=1，但拷贝是否必要取决于写端——若模板掩码由同样使用分离附件的 pass 写入（zsbuf 同为该深度纹理），数据已在正确位置；只有当 stencil-only pass 参与同一逻辑表面时才需要 aspect 拷贝。角色暗色是否源于模板仍未证实，存疑候选转向纹理内容本身（与天空瑕疵同源可能）。

## 13. 角色暗色的近距离取证与缩略图取证轮（g46thumb）

放大 zs2 世界截图的角色区域后确认：角色的暖色装饰件（头部橙金色件）与浅色围巾边（淡蓝白）色彩正确，而衣袖、衣身与皮肤区域整体呈蓝紫暗化。场景环境（沙地暖棕、树木绿色）暖色通道正常，说明最终输出链路能表达暖色，问题集中在角色光照链：ramp LUT、ToonLightBuffer 或环境探针任一损坏都会造成这种选择性暗化，反照率纹理本身基本正常。

取证轮 g46thumb 不动任何驱动代码，只加诊断：打包时 `EXT_ENV` 给 Yuanshen 注入 `ANNIBALE_SYNC_MATCHED_DRAWS=12`、`ANNIBALE_THUMB_MATCH=Dynamic`（匹配 Dynamic Sky 全部管线 label）、`ANNIBALE_THUMBS=200`、`ANNIBALE_THUMB_DRAWS=1`、`ANNIBALE_THUMB_ARM=1`、`ANNIBALE_THUMB_ONLY` 限定 pre0/out/in 槽位；package.py 新增按 EXT_ENV 把 Yuanshen 加入 libannibale-app 注入列表（`/annibale/etc/env/Yuanshen` 由注入库构造函数读入）。

arm 用 `anntouch notify com.annibale.thumbs.arm`，每次 arm 重置 matched 与 thumbs 预算，可在一轮内分批采样。已知限制：`rwa_texture_thumbnail` 拒绝压缩纹理与多重采样纹理，天气图等运行时生成纹理与渲染输出为非压缩格式，不受影响；压缩的素材纹理本轮采不到。

## 14. g46thumb 轮实测：天空管线输入输出采样结果

载荷 `kernel-12377-v033-g46thumb` 在门页场景 arm 后，commit 3630 的 12 个匹配 draw 采样到 92 个缩略图（`thumbs-0.png`、`thumbs.txt`）。管线身份全部由 label 行确认：

| work | 管线 | 输出 | 关键输入 |
|---|---|---|---|
| 3 | Dynamic Sky/Generate Weather Map | 128x128 BGRA8 | 64x64 噪声、256x256 A8 噪声、810x372 R8 覆盖、405x186 RG11B10 |
| 131-175 | Dynamic Sky/Cloud Particle_Login_New | 810x372 RGBA16Float | 深度 1620x744、R32Float 810x372、128x128 噪声 |
| 188 | Dynamic Sky/Atmosphere Layer | 1620x744 RG11B10 双输出 | 512x512+256x256 A8 噪声、16x1 渐变 LUT、全尺寸 sRGB/BGAR8 各一 |
| 189 | Dynamic Sky/Stars Mesh | 同上 | 同上 |
| 190-192 | Dynamic Sky 云/日/月层 | 1620x744 RG11B10 双输出 | 128x128 RGBA8、16x1 LUT、全尺寸两张 |

实测结论：

- 天气图输出（128x128）在 32x32 采样下呈连贯的蓝黄斑块结构，无矩形空洞或平坦区，矩形缺口的天气图假说证据不足。
- 云粒子与云层的 in0/in6 等槽位缩略图读取失败——这些是压缩纹理（ASTC），`rwa_texture_thumbnail` 对压缩格式返回 -1，本轮证据链的缺口正在这里：云渲染的主要噪声纹理不可见。
- 瑕疵截图跨 40 秒完全静止（shot-01831 与 shot-10199 对比），指向静态纹理内容而非时序或参数问题。
- 门页瑕疵高倍放大形态：不同尺寸的轴向对齐矩形，部分纯平（黄、黄绿）、部分内部有清晰噪声纹理但色彩极端。扁平区与噪声区共存，疑似同一纹理不同 mip 级内容，mip 链上传错位是候选根因之一。
- RG11B10 输出缩略图因 HDR 值域无法直接判读，云层输出是否已含瑕疵本轮不可判定。

补证据能力（g46raw 轮）：AIR 新增 `ANNIBALE_THUMB_RAW=1` 路径——压缩纹理首次被缩略图采样时，把全部 mip 级首层压缩字节以 base64 逐行进日志（单纹理上限 192 KB），主机侧 thumbs.py 重组为 bin+manifest，再用 macOS Metal 硬解 ASTC 还原 PNG（tools/k90auto/astc-decode）。

## 15. g46raw 轮实测：压缩纹理内容判定（决定性）

载荷 `kernel-12377-v033-g46raw` 用日志 base64 通道转储了压缩纹理。重组与 macOS Metal ASTC 解码结果：

- `0x130e46580`（ASTC_6x6_sRGB 512x512 10 级）解码为云图集，结构连贯；mip 链一致性 L1 对 down(L0) 相关 0.87-0.92，小 mip 红通道递增符合密度纹理特征——压缩输入内容完好。
- 三个 ASTC_6x6_LDR 1024x1024（各 467856 字节）超出 192 KB 单纹理上限未转储，成为当轮缺口。
- **瑕疵 pass 定位（决定性）**：对比 work 196（`Dynamic Sky/Atmosphere Layer`）的 pre0 与 out0 缩略图——pre0 干净（白亮天空），out0 已含全部瑕疵（cmp-196/198/200.png）。瑕疵在 Atmosphere Layer 这一 pass 内写入，上游输入纹理无瑕疵。
- 管线映射确认：work 3 = Generate Weather Map（0x13a279000），works 139-182 = Cloud Particle_Login_New（0x145a1a000），work 196 = Atmosphere Layer（0x14613a000），work 197 = Stars Mesh，works 198-200 = Cloud Particle（0x1475ba000）。
- 时间对比：相隔 40 秒两帧瑕疵完全静止（mean abs diff 3.748，含 UI 差异），纯绿区域 mean [150.8, 184.8, 52.8]、G 通道 std 仅 1.9——大面积平坦色块。

## 16. g46files 轮实测：文件转储通道与全量纹理取证（决定性）

日志环带宽（约 10 KB/s 的 cat 通道）撑不起全尺寸纹理，改取证通道：AIR 在 `ANNIBALE_THUMB_RAW=1` 下把被缩略采样的纹理逐 mip 级写成二进制文件到进程 TMPDIR（`annibale-raw-<ptr>-L<n>.bin` + 同名 txt 清单），主机侧经 annsh outbox（root 无沙箱，USB 速度，5 MB 秒级）拉取。工具链：tools/k90auto/rawfetch.py。实测拉取 25 个纹理、107 个 mip 级文件，全部完整。

关键纹理解码判读（`raw/` 目录）：

| 纹理 | 内容 | 判定 |
|---|---|---|
| out0 主链 `173c8f200` RG11B10 1620x744 | 平坦灰天空+蓝色几何体 | 捕获于当帧大气层写入之前，作基线 |
| out1 辅助 `125d85040` RG11B10 1620x744 | 红绿平滑渐变+蓝色几何体 | 数据型输出，待解读 |
| in3 `315650c80` BGRA8_sRGB 1620x744 | 橙色直射光几何缓冲，天空区黑 | 内容正确（此前 32x32 缩略图的"对角条纹"为欠采样伪影） |
| in4 `315651040` BGRA8 1620x744 | 法线缓冲（粉绿法线色） | 内容正确 |
| `173094a00`/`173096300` ASTC_6x6_LDR 1024x1024 | 云形状法线图集（2x4 网格云团，绿青边缘蓝紫内部红品红渐变），两张边缘色相分布不同 | 创作素材，内容完好 |
| 全部 HDR 链 | 无 NaN/Inf，最大值 2.25 | 数值范围正常 |

**结论推进**：Atmosphere Layer 的全部输入纹理（噪声、LUT、云法线图集、G-buffer 直射光/法线）内容完好，瑕疵由该 pass 的着色器执行从正确输入算出错误颜色——指向 AIR→NIR→ir3 翻译链的指令级错误或 uniform/采样器状态，资产损坏与纹理上传路径排除。角色暗色（反照率正常、光照链路异常）与天空瑕疵可能同源于着色器翻译。

## 17. 半分辨率云缓冲与模板取证（g46files 续）

- 半分辨率云缓冲 `12651b700`（RGBA16Float 810x372）非零像素仅占 0.08%——Cloud Particle_Login_New 系列 pass（works 131-175）实际未渲染出云，与缩略图轮"输出近全黑带白点"一致。半精度范围与 NaN/Inf 检查均正常。
- 深度 `173c8f480`（Z32_S8X24，8 字节/texel）读取正常：reverse-Z 分布合理（天空 z==0 占 51.3%，几何 z 在 (0,0.08)）；模板字节非零与几何覆盖 100% 对应，几何值 128、门体 129、天空 0——模板写入路径在门页场景工作。
- 噪声纹理 mip 链健康：A8 256x256 九级均值恒定 132、std 平滑递减至 0，是正确过滤的 mipmap；A8 512x512 为稀疏内容（均值 0.5，零星亮值）。
- 翻译链已有导数相关已知问题记录（air_intrinsics.c:437）：`fwidth.f16` 在 Adreno 830 上测得 inf/NaN 而 Apple GPU 为 0.5；驱动已对 f16 输入先升 f32 再取 fine 导数，`AIR_COARSE_DERIVATIVES=1` 可切回 coarse 对比——原生逐像素导数与 ir3 按 quad 导数的差异是天空/角色着色器错误的头号嫌疑方向。

## 18. 下一步

先实现三条已确认根因的修复：压缩纹理创建放宽、cube 附件 slice 视图收敛、Stencil8 绑定降级。同时给纹理 copy 失败补源格式、目的格式、类型、level 和 slice 的一次性诊断。

真机复测以原神同一路径验收：启动页、进入场景、角色与地面材质、光照和反射分别核对，并重新统计三类报错的计数变化。copy 格式对拿到实测后再对照 macOS release 的字节语义定契约。

## 19. 本地材料

这些文件位于 Git 忽略的本地目录，整理结论时只引用路径和哈希。

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `docs/progress/evidence/genshin-g46/user-loading-anomaly.png` | 612064 | `b2b4df6c42ce703017948094c524918b9638804199348520beea9d64cc9fe1ca` |
| `docs/progress/evidence/genshin-g46/user-game-anomaly.png` | 470010 | `0ab388d26d260c059387b3011b5f4492647dc220c98a2d752c52f8826edbfddb` |

## 20. g48capture 轮：目标 draw 取证与顶点纹理探针（进行中）

`kernel-12377-v033-g48capture` 去掉了上一轮反向对照用的 `AIR_COARSE_DERIVATIVES=1`，保留 fine 导数路径。目标 draw 是 commit 1298 的 `Dynamic Sky/Atmosphere Layer`；已取回 vertex/fragment AIR bitcode、NIR、顶点与索引数据、fragment uniform 缓冲。本地目录为 `docs/progress/evidence/k90auto/kernel-12377-v033-g48capture/run/capture1298/`。

已核实的着色器结构：

- vertex stage 读取 POSITION0/TEXCOORD0，输出 TEXCOORD0～8；`VGlobals` 中大量 half 值。它还以 lod 0 两次采样 `_SkyGradientTex`，两次都只取 sample 结果的 `.y` 分量，结果参与 TEXCOORD4 的天空基色计算。
- fragment stage 读取 TEXCOORD1/2/3/4/8，`FGlobals` 同样混有 half 与 float 值；采样 `_StarsTex`、`_NoiseTex`、`_StarsColorPalette`，向 SV_Target0 与 SV_Target1 写同一个颜色。
- fragment NIR 标记 `needs_coarse_quad_helper_invocations: true`，但整条 shader 没有显式导数指令。上一轮 coarse/fine 导数开关造成的噪点不能当作本轮基线。
- uniform 按 fp16 解读得到合理大气参数，按 fp32 解读得到无意义数值，说明 half 打包判断成立。fp16 UBO 取数仍需在最终 ir3 机器码层核对。

新增 `vtex_probe` 对照实验（源码在 `hackios-xnu-userland/userland/src/tests/vtex_probe.m` 与 `vtex_probe.metal`）：vertex stage 用 `texture2d<half>` + `level(0)` 采样 4x1 RGBA8 纹理，fragment 参考路径采样同一纹理。macOS 原生四项全部成功；同一二进制与 metallib 推到 g48capture 设备后，四项也全部成功，顶点路径与 fragment 路径读回一致。结论：设备上的顶点纹理绑定、`setVertexTexture`、基本 half 纹理采样和 lod 0 取色链路可以工作，不能把天空瑕疵归因于顶点纹理整体未实现。

该探针尚未覆盖游戏实际条件的差异：16x1 LUT、线性过滤、fp16 坐标计算、只取 `.y` 分量、复杂 vertex attribute 输入和成千上万顶点的插值。下一步按这些差异逐项逼近，而不是直接宣告 fp16 UBO 或顶点采样已排除。

## 21. macOS 原生回放：同输入下参考图像正确（决定性）

capture1298 的完整输入（bitcode、uniform、顶点、索引、替代纹理）已在 macOS 上用 Metal 原生回放，工具为 `hackios-xnu-userland/tools/air/replay-metal.m`。回放中解决的几个事实问题：

- 捕获的 bitcode 原 triple 为 `air64-apple-ios11.0.0`、AIR 版本 2.0.0，macOS Metal 拒绝直接加载。用 MetalToolchain 的 `metal-opt -mtriple=air64_v20-apple-macosx14.0.0` 重写 triple 后可编译为 metallib 使用。
- 顶点 POSITION 属性实测为 half3@0、stride 24B（TEXCOORD0 为 half2@16）。用 float3 或其他偏移解释时回放覆盖率为零，half3@0 时 920x424 画面 390080 像素全部非零。逐顶点布局暴测的覆盖率是本节结论的判据。
- 网格为平带状天空条带：obj2world 缩放 600、平移 (0,6,-30)，世界坐标 x∈[-8.4,8.4]、y≈10.7、z∈[-34.7,-25.3]，距相机 4.7～10.7。
- uniform 起始数据高度可信：时间、相机位置、600 缩放、VP 矩阵纵横比 2.16 均与场景吻合。

回放结果对比：

- 宿主输出（`capture1298/host-replay-out0.rg11b10` 及同目录 PNG）为正确的黄橙日落渐变加太阳光晕，HDR 最大值 190。
- 设备同 draw 输出（thumbs 拼图）为绿红渐变块。
- 两侧几何覆盖率一致，逐像素差异在颜色计算。几何、绑定、纹理输入三条线据此排除，问题集中在着色器颜色计算的执行结果。

## 22. fp16 UBO 与 ir3 const-file 提升：已排除（2026-12-19 离线编译对照）

本节原先记录的分析假设 fp16 UBO 数据经 const-file 提升后无法正确读回。用宿主机构建的 ir3 离线编译器（`out/g45-ir3-uclz/build`，Adreno 830 目标）按 vertex.nir 的真实负载形态复刻编译后，该假设被否定：

- 复刻输入：7 个 vec3 fp16 负载（0xc0/0xc8/0xd0/0xd8/0xe0/0xf0/0x100，align_mul 8/16）、4 个标量 fp16 负载（0xe8/0xea/0xf8/0xfa，含 ≡2 mod 4 偏移）、1 个 fp32 vec4。
- 最终机器码中每个 fp16 分量都得到正确的半字提取：`cov.u32u16` 取 dword 低半、`shr.b c, 16` 取高半，逐分量核对 0xc0～0xfa 全部 25 个分量，偏移与高低半选择全部正确。
- `IR3_SHADER_DEBUG=nouboopt` 对照产生 `ldc.u` 内存加载路径的不同机器码，两条路径各自成立。

结论：该 mesa 版本的后端在机器层把 fp16 const-file 读数正确合法化为整数位操作，fp16 UBO 数据无论走提升路径还是 LDC 路径都能正确取回。本节对应的补丁尝试已撤销，不当分析留存于本地工作记录。天空颜色错误的剩余嫌疑方向：顶点阶段纹理采样（游戏实际参数的覆盖缺口）、fp16 算术在设备上的执行结果、fragment 合成阶段。

可用的真机 A/B 环境变量（无需重新构建）：`IR3_SHADER_DEBUG=nofp16` 禁止 mediump 降 fp16，`nouboopt` 禁用 UBO 提升，`vs,disasm` 打印顶点着色器 nir 与机器码。

## 23. g49disasm 轮：调试标志对照与噪声特征取证（2026-12-19 凌晨）

**动机。** 为抓取天空着色器在真机上的最终 ir3 机器码，打包时向 Yuanshen 注入 `IR3_SHADER_DEBUG=vs,fs,disasm,nocache` 启动 g49disasm 轮。视觉对照为附加产物。

**调试标志与缓存的对照结论。**

- 注入标志的启动与随后 `respin` 去除标志（日志确认新进程无反汇编输出，kern.annibale.env 覆盖生效）的两次启动，画面观感一致；g48capture 轮（无标志）与之的差异实为游戏内时段与场景状态不同，不能归因于调试标志或着色器磁盘缓存——编译是确定性的，缓存命中与否不改变机器码内容。
- 用户现场确认：当前登录页与游戏内画面仍然明显错误（大量噪点、颜色异常），此前"画面变正常"的判断不成立。
- 反汇编抓取部分成功：设备进程 stdout 中的 `MESA: info` 多行块会随编译线程交错，且环形快照 1.3 MB 上限会冲掉早期内容，1000 余个编译 shader 中仅提取出 13 个完整去重块；天空着色器（2 输入 10 输出、inputs_read 15-16）的 nir 提取被机器码块穿插污染。该通道不能作为可靠的反汇编取证手段。

**游戏内噪声特征（定量，决定性）。** 同轮游戏内两张间隔约 2 秒的截图对比（shot-18976/shot-19022.raw，纯天空区域 x800-1000 y1500-1900）：

- 天空均值色 (195,152,22)，整片天空呈饱和黄橙色；
- 相邻像素差均值 8.88（正确平滑渐变应小于 1），帧间 80% 像素变化超过 6 级——噪声是逐帧变化的时间性噪声，幅度约 ±30/255，远超抖动噪声设计量级（1-2 LSB）；
- 噪点覆盖天空与植被，UI 文字图标干净——噪声在 3D 场景渲染链内产生，与合成/显示通道无关。

**宿主回放的噪声对照。** g48capture 同输入 macOS 回放输出 host-replay-out0 的天空渐变区域相邻像素差 0.0-1.14，完全平滑。着色器逻辑与输入纹理（噪声纹理 mip 链已在第 18 节验证健康）都不会产生可见噪声——噪声由设备侧执行链引入。

**缩小的根因范围。** 同着色器、同输入下宿主正确而设备错误，问题位于设备侧着色器执行链：ir3 编译产物在 Adreno 830 上的执行行为（fp16 算术/转换、纹理采样与 mip 选择、uniform 数据的运行时投递），与游戏数据、着色器源码无关。注意噪声纹理在 fragment 中经 `tex` 隐式导数采样，mip 选择依赖硬件导数——若设备 mip 选择恒取 mip0，噪声纹理会以原始幅度直接可见，与观测吻合；但该假设无法解释角色暗化等其他症状，多症状并发提示更系统的执行层问题。

## 24. 根因定位：varying linkage 错位一节位（2026-12-19 决定性实验链）

**结论。** 根因不是着色器执行错误，而是 AIR 前端在跨阶段 varying 对接时按声明顺序压缩编号：顶点输出与片元输入各自从 `VARYING_SLOT_VAR0` 起按声明顺序占用连续槽位，再按槽位序号对接。片元输入集合不是顶点输出集合的前缀时，每个输入都接到错误的顶点输出上。天空着色器顶点输出 TEXCOORD0～8（10 个），片元只读 TEXCOORD1/2/3/4/8（5 个），全部输入错位一位；真正的天空基色（顶点 TEXCOORD4）到不了片元，片元的 TEXCOORD8 输入实际收到顶点 TEXCOORD4，而非金属语义下正确的顶点 TEXCOORD8。Metal 原生按 `user(TEXCOORDn)` 语义名对接，无此问题。

**决定性实验链（同输入回放 + 阶段隔离 + 逐 varying 对照）。**

1. capture1298 的着色器与输入原样搬到设备回放（`tools/air/replay-metal.m` 编译为 arm64e 设备版）：设备输出红/绿/黑象限色块、蓝色通道全零；macOS 宿主同输入回放是正确的蓝紫夜空渐变。几何覆盖一致，差异在颜色。问题锁定设备侧，与游戏数据无关。
2. 对照实验排除项（均在设备上与 macOS 逐位一致或字节相同）：mip 选择（mip_probe）、fp16 算术与半精度插值（fp16_probe）、顶点纹理 lod0 采样（vtex_probe）、UBO 提升路径（`nouboopt,nocache` 重编译后输出与基线逐字节相同；注意早期 nouboopt 对照因缺 nocache 缓存命中而无效，本次带 nocache 重做）。
3. 环境变量注入机制修正：`annsh` 无 shell 语法（不支持 `env VAR=x cmd`、分号、重定向），设备环境变量需在进程 main 内 setenv 或走 kern.annibale.env；ir3 磁盘缓存命中会跳过编译使调试标志不生效，实验必须带 `nocache`。
4. 阶段隔离实验：编写自定义片元着色器直接输出各 varying（`user(TEXCOORDn)` 声明，宿主 metal 工具链编译 ios26 metallib），与捕获顶点着色器组成管线在设备回放，并与宿主同构回放逐 varying 对比：

   | varying | 宿主值（正确） | 设备值 | 设备实际收到 |
   |---|---|---|---|
   | TEXCOORD1 | [3.8, 9.4, 7.6] | [287.7, 287.5, 0] | 顶点 TEXCOORD0 |
   | TEXCOORD2 | [10.9, 24.7, 19.2] | [3.8, 9.4, 7.6] | 顶点 TEXCOORD1 |
   | TEXCOORD3 | [0.19, 0.14, 0] | [10.9, 24.7, 19.2] | 顶点 TEXCOORD2 |
   | TEXCOORD4 | [0.02, 0.02, 0.13] 蓝紫 | [0.19, 0.14, 0] | 顶点 TEXCOORD3 |
   | TEXCOORD8 | [0.19, 0.14, 0] 象限 | [0.02, 0.02, 0.13] | 顶点 TEXCOORD4 |

   设备每个输入恰好错一位，循环移位关系与压缩编号机制的预测完全一致。此前误判"顶点阶段执行错误"的中间结论（tc4 转储与最终输出均值相近）随之澄清：红绿象限图本来就是顶点 TEXCOORD8 的正确内容（方向类数据），它在宿主正确渲染中也不进入天空基色。

**机制定位（源码）。** `tools/mesa/air/air_interface.inc`：`translate_input` 与 `translate_output` 均以 `VARYING_SLOT_VAR0 + (*next_varying)++` 按声明顺序分配槽位（docs/air.md 表格注明设计意图是片元输入按名字匹配顶点输出槽位，但该跨阶段匹配从未实现，分离编译下翻译单侧也无法实现）。Mesa/ir3 的跨阶段对接按 nir 槽位号进行，两侧压缩编号错位即连锁错位。

**修复。** 前端改为从语义名解析索引分配槽位：`user(TEXCOORD4)`/`TEXCOORD4` 统一归一化后取尾部数字，槽位 = `VARYING_SLOT_VAR0 + index`，两侧独立翻译天然一致；无尾数字的名字回退声明顺序（与原来相同，不会更差）。已知限制：同一着色器内不同语义族同编号（如 COLOR0 与 TEXCOORD0）会共享槽位，实际语料（Unity/hlslcc 只用 TEXCOORDn）不出现。`air2nir --interface` 验证：捕获的顶点输出 TEXCOORDn → slot 32+n，片元输入 TEXCOORD1/2/3/4/8 → slot 33/34/35/36/40，两侧逐名对齐。

**症状覆盖性推断。** 原神角色黑、草地纯色、天空黄绿噪点块、水面异常等多发现象，均可由同一机制解释：凡片元输入语义不连续或不从 TEXCOORD0 开始的着色器对，输入全部错位，画面对应材质颜色计算整体错误。 contiguous 且从零开始的着色器对不受影响，与"场景大体结构仍在、多材质颜色错误"的观测一致。修复后需真机回归确认各症状同步消退，并补做 G47 兼容模式回归。

**遗留技术备注。** 设备反汇编取证通道改善：回放程序 main 内 `freopen` 把 stderr 重定向到设备文件再拉回，可避免多线程交错与环形日志截断（本次已验证拿到完整无污染的 nir+机器码）。宿主 metallib 重建：`metal-opt -mtriple` 重写 triple 后，`metal` 编译时需 `-target air64_v20-apple-macosx14.0.0` 保持同 triple，否则被强制升级到 air64_v29 并因 AIR 版本 2.0.0 拒链。

## 25. 修复真机验证：回放输出与宿主逐位对齐（2026-12-19 g50linkfix 轮）

g50linkfix 轮（内核 12377-v033、libannibaleair.dylib sha256 ee53cc5b4e825d41，含语义索引槽位修复与 nir 缓存版本 3）上以 capture1298 原输入重放同一 draw：

- 设备输出 mean [0.0200, 0.0241, 0.1296]，宿主 mean [0.0200, 0.0241, 0.1296]；mean abs diff [1e-5, 2e-5, 4e-5]，max diff 0.0078；蓝色通道 390080/390080 全非零（修复前全零），覆盖率从 318479 恢复为 390080 全像素。
- 视觉上设备输出与宿主参考一致：蓝紫夜空渐变、星星、光晕完整。

修复前同条件输出 mean [0.187, 0.143, 0]、红绿黑象限色块。同输入、同着色器、同 harness，唯一变量是驱动库，证明 varying linkage 修复消除了该 draw 的全部设备/宿主差异。残留的 max diff 0.0078 在噪声纹理合成路径的精度量级内，不构成症状。

工程备注：nir 缓存（/private/var/db/annibale-nircache，数据卷跨轮次持久）按 bitcode 哈希索引且缓存内容含槽位分配，修复不生效于旧缓存项；本次同步把 NIRC_VERSION 2 升为 3 作废旧条目。后续任何改变翻译结果的修复都必须升该版本号。

## 26. 修复方案替换：管线时按名链接（2026-12-19，真机回归发现冲突后重做）

**24 节的语义索引槽位方案在真机游戏验证中暴露缺陷并被替换，记录于此以免误读前文。**

g50linkfix 轮真机游戏内验证：登录场景（天空、云、门柱）渲染正确——24 节修复对纯 TEXCOORDn 着色器有效；但随后的白底文字界面全部渲染为竖直色条，游戏停在警告/公告界面。对照 g49 轮（修复前）游戏内 UI 文字渲染正常，判定文字着色器回归。查 g49disasm 轮反汇编日志：14 个界面/2D 类顶点着色器同时输出 `COLOR0` 与 `TEXCOORD0`——两者尾部数字都是 0，按 24 节的语义索引方案共享同一槽位 `VARYING_SLOT_VAR0`，片元输入随之对接混乱，字形图集 UV 取数错误，字形矩形成为实心条。24 节"实际语料不出现"的推断错误：Unity 界面与文字着色器恰好是 COLOR0+TEXCOORD0 组合。

**替换方案（已实现）。** 语义索引方案撤回，槽位恢复两侧各自按声明顺序的稠密分配（不浪费 VPC 槽位，且不引入冲突）；对接的正确性在管线创建时实现，即 docs/air.md 7.5 原本的设计：`rwa_render_create_linked` 在同一调用中拿到两侧的 nir 与 `air_shader_info.varyings` 名字表，按名字把片元输入的 nir 变量 location 改写为同名顶点输出的槽位；无对应输出的输入分配到空闲槽位，避免读到其他 varying 的值（Metal 语义下该读数本就未定义）。ir3 自身的链接（`ir3_link_shaders`）按相等槽位对接，重写后即按名对接成功。配套修正：

- 片元输入的 varying 名改用 `air.fragment_input` 携带的语义串（原来用 `air.arg_name`，二者在名字被编译器 mangling 时不同，如 `TEXCOORD0#0`）；
- 两侧语义串形态归一化：顶点输出是裸名 `TEXCOORD4`，片元输入是完整属性 `user(TEXCOORD4)`，`add_varying` 统一剥去 `user(...)` 包裹后入表；
- 重写发生在 `prepare_stage_nir` 克隆与 `nir_lower_io` 固化之前，且缓存命中时反序列化出的 nir 是管线私有副本， nir 磁盘缓存存的是改写前的规范翻译，各管线各自链接，互不污染；
- NIRC_VERSION 升为 4。

**宿主验证。** `air2nir --interface`：捕获的天空着色器对，顶点 TEXCOORDn → slot 32+n 稠密，片元输入归一化后入表名字与顶点一致；按名重映射算法对天空对的输出为 TEXCOORD1→33、TEXCOORD2→34、TEXCOORD3→35、TEXCOORD4→36、TEXCOORD8→40，与顶点输出逐名相等；对 COLOR0+TEXCOORD0 的界面对着色器对为恒等映射，不再冲突。

**验证结果。** 见 27 节。

## 27. g51linkfix 轮真机验证：全部症状消退（2026-12-19 验收）

g51linkfix 轮（内核 12377-v033，libannibaleair.dylib 含 26 节管线时按名链接修复与 NIRC_VERSION 4，未向游戏注入任何调试或取证环境变量，job_env/ext_env 均为空）：

**回放对照。** capture1298 原输入在设备上重放同一天空 draw：输出 mean [0.0200, 0.0241, 0.1296]，与宿主参考完全一致，390080/390080 全像素覆盖。与 g50linkfix 轮结果相同，证明方案替换后回放链路保持正确。

**游戏内验证。** 进入实际游戏场景逐项检查，对照修复前（g49 轮）症状：

| 项目 | g49 修复前 | g51 修复后 |
| --- | --- | --- |
| 登录场景天空 | 黄色噪声块 | 正确渐变、星星、光晕 |
| 文字界面 | 正常（g50 轮曾回归为竖条） | 全部正常：公告、提示、菜单、设置、血条、任务文字均清晰 |
| 角色 | 漆黑剪影 | 服装、头发细节正确 |
| 草地 | 纯色带白斑 | 绿色渐变与花的细节正确 |
| 水面 | 异常 | 蓝绿色带白色波纹，正确 |
| 树木/岩石/沙滩 | 色块异常 | 绿色与秋叶色树、灰色岩石、沙滩均正确 |
| 游戏内天空 | 黄色带噪点 | 蓝色渐变与白云正确 |
| 时域噪点 | 逐帧 ±30 幅度闪烁 | 各区域均无 |

菜单系统（派蒙菜单、设置九页标签、图像/其他设置项）文字与图标全部正确。驱动日志在持续游戏期间 errors 0、无失败行；`tl: mt` 统计 30 次提交 total 均值约 9.5 ms、queue 占比极小，GPU 侧无异常耗时。

**兼容模式回归状态。** 原症状（开兼容模式后画面冻结、只剩 UID）的根因是 G47 修复的 compare 采样校验，该校验在 g47fix 轮已按 macOS 原生语义放开并在设备验证。本轮尝试在设置中开启兼容模式做回归：合成触摸点按"确认"后对话框关闭但开关状态不变（连续四种手法：tap、hold 150 ms、swipe 微拖动、按像素精测坐标重试，均无效），设置行始终显示"点击开启"。同一套合成触摸在菜单、标签页、滚动列表上全部工作正常，唯独该对话框的确认按钮不生效，疑似小尺寸旋转 UI 元素的命中测试问题，属输入链路的独立缺陷，与渲染无关。兼容模式开启后的画面回归未执行，前提条件（compare 校验修复）已就绪。

**结论。** G46 残余画面问题（天空黄绿块、角色暗化、水面光照异常、噪点）的最后一个根因——varying linkage 错位——已修复并通过真机验收。配合此前的 G44（纹理类型匹配）、G45（uclz）、G47（compare 采样校验）与分离深度模板修复，原神默认渲染路径在设备上画面正确。
