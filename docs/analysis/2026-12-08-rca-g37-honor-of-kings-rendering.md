# G37：王者荣耀对局的地面缺失、闪退与渲染异常

适用版本：iOS 26.6.2（23G90），王者荣耀 `com.tencent.smoba` 12.1.1.1，内核 `xnu12377-trim1208` 起的 12 月 8 日各轮。地面缺失和 G33 的大块分配失败同根因。

## 1. 现象

- 训练营对局里地面出现成片的天空云层纹理，边缘笔直；其下另有一片浅灰白区域（12-08 第一、二轮截图）。
- 第一轮小兵呈白色或淡黄色碎块，第二轮小兵正常。
- 部分岩壁在某些机位不显示，换一个位置又显示。偶有小块区域闪烁。
- 22:52:21 对局中闪退。
- 场景元素多时 34～49 fps，元素少时 60 fps，高刷下 119 fps。

## 2. 地面缺失：地形烘焙贴图分配失败

`g37b` 轮按管线标签抓取天空盒绘制前的颜色附件：画面里只有岩石等物件，地形还没有画上去。缺失处露出的是天空盒和清屏色，地形本身没有绘制。

地形管线 `AutoOptimization/Yarp/LOD0/PBRStandardLite_TerrainBake` 的着色器很简单：顶点阶段按世界坐标和 `_offside` 算贴图坐标，片元阶段只采样一张 `_AlbedoMap` 再乘曝光色。这张烘焙贴图是 RGBA8 的大纹理，游戏申请了两张：5400×6000 与 6000×6600，对应 128 MiB 与 160 MiB 的缓冲区。两次申请都被内核拒绝：

```text
adreno8: no GPU addresses for a buffer of 131072 KB: 1485 buffers hold 3158 MB, 168 MB free in 234 runs, the longest 106216 KB; ... reserve NO_RANGE ...
annibalemetal[smoba]: the GPU driver would not allocate a 6000x6600x1 MTLTextureType2D of MTLPixelFormatRGBA8Unorm.
```

所有进程共用 `0x10000000`–`0xe0000000` 这段 32 位 GPU 地址（3.25 GiB）。游戏连同系统进程占到约 3.1 GB 后，剩余空间碎成两百多段，放不下 128 MiB。SMMU 上下文本来按 39 位虚拟地址配置，只有分配器限定在 32 位以内。

第一步修复（内核 `218e9383`）：用户缓冲区改放 `0x1_0000_0000`–`0x4_0000_0000` 的 12 GiB 窗口，内核自用的环形缓冲、GMU 共享内存和安全区仍留在原范围。页表槽位按 16 GiB 以下全覆盖预留。`g37d` 轮桌面、设置与控制中心正常，无 GPU 故障；160 MiB 的贴图分配成功，大片地面恢复。

128 MiB 的那张仍然失败，原因换成了内核虚拟地址：

```text
AnnibaleGPU: no memory for a buffer of 134217728 bytes (141 buffers, 1172 MB with this client)
```

`gemNew` 用 `IOBufferMemoryDescriptor::inTaskWithOptions(kernel_task, kIOMemoryKernelUserShared | ...)` 分配每个缓冲区，内存常驻映射在内核的 `kmem_data_shared_range`。这个范围在本内核只有 3895 MB（开机日志），还与其他内核共享数据共用。

第二步修复（内核 `218e9383`）：`gemNew` 改为 `inTaskWithOptions(TASK_NULL, kIOMemoryPageable | kIOMemoryPurgeable | ...)`，分配不映射进任何地址空间的内存，`prepare()` 后在缓冲区存续期间常驻。`g37e` 与 `g37g` 轮均未再出现大纹理分配失败，地板漏天空问题消除。

- GPU 仍按物理页映射。程序经 `clientMemoryForType` 映射；内核需要清零或清缓存时走物理地址窗口（`gpuPagesToMemory()`）。
- `setOwnership(fTask, kIOMemoryLedgerTagGraphics, ...)` 把内存记进创建进程的 footprint，标为 graphics，与 iOS 对 IOKit 图形内存的记账方式一致。选可清除内存是因为 `mach_memory_entry_ownership()` 只接受这类条目，IOKit 将其设为仅内核可改，不会被程序设成 volatile。
- 上限从内核共享数据范围变为物理内存。宿主 `test-annibale-gpu-lifetime.py` 新增 5400×6000 RGBA8 分配、用户映射、复用清零与 IOSurface 导入场景，46×2 个场景成功、27 个变异全部检出。

## 3. 闪退：缓冲区句柄耗尽

闪退前最后一条相关日志：

```text
smoba: annibaledrm[403]: gemNew 49152 bytes flags 0x20000 refused: the client's GPU handles are all in use (IOReturn 0xe00002be)
smoba: annibalemetal[smoba 403]: Mesa would not allocate 48480 bytes ...
```

每个进程的句柄上限为 8192（`AnnibaleGPU.cpp` 的 `GPU_BUFFERS`）。`g37c` 轮在驱动周期统计里加了存活对象计数，训练营约 6 分钟的读数：

| 时刻 | 已提交命令缓冲 | 存活 MTLBuffer | 存活纹理 |
| --- | --- | --- | --- |
| 23:02:29 | 1536 | 1888 | 1921 |
| 23:03:49 | 3904 | 2118 | 1920 |
| 23:06:30 | 8320 | 2197 | 1920 |
| 23:08:11 | 11008 | 2321 | 1924 |

- 游戏持有的 Metal 对象在进入对局后很快稳定，之后只缓慢增长。
- 同期每 4 秒新建 13～15 个 GPU 缓冲区（`0x42`），游戏进程从未调用 `GEM_CLOSE`（`0x09`）；SpringBoard 同类统计里有 `0x09`。
- Mesa 每 5 秒的统计里，新建的都是 `0x110` 标志的 48 KB 缓冲区，`exp=0 evict=0` 始终为零，缓存从不过期也不逐出。

游戏释放了 Metal 缓冲区，背后的 GPU 缓冲区却没有还给内核，约 20 分钟后句柄用尽。23:41 第二次闪退前日志相同，对局持续约 39 分钟。

根因在 AIR 库的顶点流绑定。`rwa_render_draw`（`air_metal_render_draw.inc`）每次绘制给每个顶点流的资源调用一次 `pipe_resource_reference`，再交给 `set_vertex_buffers`，之后不释放。

- Mesa 25.0.7 的 freedreno 以 `take_ownership=true` 接管调用方的引用，原写法正确。
- Mesa 26.2.5 的 `fd_set_vertex_buffers` 改调 `util_set_vertex_buffers_mask`，由 `pipe_vertex_buffer_reference` 自取引用（`u_helpers.c`），调用方的那份无人释放。接口签名没变，10 月的 Mesa 迁移没有发现这处语义变化。
- 当过顶点流的 MTLBuffer，其 `pipe_resource` 引用数永远不归零，`fd_resource_destroy` 与 `fd_bo_del` 都不执行，BO 不进缓存（所以 `exp=0`），也不发 `GEM_CLOSE`。

修复（用户态 `3de9c7b`）：三处改为只填指针，不取引用，与 st/mesa 的做法相同。新增 `hackios-xnu-userland/tools/mesa/tests/test-air-vertex-buffer-refs.py`，用真实的 AIR 顶点流代码、Mesa 26.2.5 的 `util_set_vertex_buffers_mask` 与 `freedreno_bo*.c`：修复前 64 个缓冲区一个也没关闭，修复后 64 个全部 `GEM_CLOSE`，两个变异均能检出。

## 4. 其他观测

- 一张 PVRTC 纹理（像素格式 166）因库不支持该压缩格式而创建失败。用户态 `3de9c7b` 与内核 `218e9383` 已补齐 PVRTC 纹理格式 160–167 解码与 Metal 规则校验（`test-air-pvrtc.py` 与本机 Apple GPU 一致）；`g37g` 轮实测龙仍发白发粉，对应渲染异常仍在排查。
- 岩壁随机黑色与局部缺失问题在 `g37g` 轮仍存在，待继续定位。
- 英雄升级时偶尔整屏闪一下，画面某一块（如河道地面）短暂变黑。用户记录的时刻为 23:20:32、23:21:10、23:21:19、23:21:20、23:21:27，同时段日志里没有分配失败、管线新建或慢提交。不能稳定复现，暂缓排查。
- 帧率见第 5 节。

## 5. 帧率：灵动岛遮罩回读面板缓冲区

用户在训练营找到两处画面内容相近的位置：靠近河道约 30 fps，另一处 120 fps；在 120 fps 区域内移动时约 40 fps，对局暂停后河道处也回到 120 fps。`g37d` 轮两处的读数（12-08 23:30–23:45）：

| 读数 | 河道（约 30 fps） | 另一处（120 fps） |
| --- | ---: | ---: |
| 游戏每秒提交命令缓冲 | 25～32 | 91～122 |
| 每帧 GPU 执行（`fence` 均值） | 约 4.3 ms | 约 2.0 ms |
| 每帧变化的源行（共 2622 行） | 2330～2621 | 约 2100 |
| 内核上屏每帧耗时（5 秒统计） | 35～37 ms | 4.4～5.4 ms |
| 内存拷贝带宽／单帧 12.7 MB 拷贝 | 8.07 GB/s／1.05 ms | 6.02 GB/s／1.51 ms |

游戏和 GPU 都不忙，面板两处都按 120 Hz 刷新，慢在内核上屏。排除过的方向：内存带宽与 DDR 档位（上表）、缩放计算本身（同一段 `MiniFramebufferScale.h` 在手机用户态、按内核编译参数编译，每帧 2.5～6 ms）、CPU 降频。

`g37f` 轮给 `tl: src` 加了分段计时（主线程与辅助线程各自那半屏、顶部到灵动岛底部的行、当前核主频）。河道处 150 帧的中位数：

| 项目 | 耗时 |
| --- | ---: |
| 主线程那半屏（约 1255 行） | 25.4 ms |
| 其中顶部到灵动岛底部的 146 行 | 23.6 ms |
| 辅助线程那半屏（约 1255 行） | 2.4 ms |
| 主线程所在核主频 | 3048 MHz |

根因：灵动岛遮罩（面板 397,40 起 362×106 像素）由 `fb_island_row()` 在面板缓冲区里就地读出、变暗、写回。面板缓冲区是写合并内存，每次读都要等写缓冲排空再去内存取，约 3.8 万次读合计 20～30 ms。只有灵动岛所在的行有变化时才重画这些行：横屏游戏里这些行对应画面最左侧约 100 像素宽的竖条，竖条里有草、水或人物在动就慢，静止就快。相邻位置的差别、移动掉帧和暂停恢复都由此而来。

修复（内核 `218e9383`）：`drawRows()` 把灵动岛所在的行先画在每个绘制线程自己的普通内存行里，在那里加遮罩，再一次写进面板缓冲区，不再回读。宿主 `test-fb-flip-rows.py`、`test-fb-island.py`、`test-iomfb-selectors.py` 成功，输出与原来逐像素一致。`g37g` 轮真机实测河道与全图恢复 120 fps；四场景日常手势实测见[120 Hz 实测基线](2026-12-09-ui-gestures-120hz-baseline.md)。`fb_dpu_scale=1` 的 `copyDpuRows()` 仍在写合并的槽位里就地加遮罩，留给 DPU 直接扫出一并处理。

修复后每帧仍要由 CPU 把 1206×2622 的合成结果缩放写入面板（满屏变化时约 2.4 ms）。长期方案是让 DPU 直接扫出交换用的 surface 并做硬件缩放，背景见 [S7](2026-12-01-rca-s7-dpu-scale-vsync.md)。12-09 安排的离线设计与实现因额度中断，没有留下可用产物，待重新安排。

## 6. 本批新增的诊断手段

- 驱动的 `render pipelines:` 行附带管线标签。Unity 的函数一律名为 `xlatMtlMain`，标签才区分着色器。
- `ANNIBALE_THUMB_MATCH`、`ANNIBALE_SYNC_MATCHED_DRAWS` 与 `ANNIBALE_DUMP_AIR` 也匹配管线标签；导出的模块名为「标签.函数名@地址」，标签中的非字母数字字符换成 `_`。
- `ANNIBALE_THUMB_ARM=1` 让同步与缩略图预算先保持为零，annsh 执行 `notify com.annibale.thumbs.arm` 后才生效，便于在用户走到出问题的机位时再抓。
- `command buffers:` 周期行末尾给出本进程存活的 MTLBuffer 与纹理数。
- 内核 `say` 单行约 270 字节，缩略图边长超过 48 时每行像素被截断，`ANNIBALE_THUMB_SIZE` 取 48 以内。
- 启动参数 `fb_src_tl=1` 的 `tl: src` 行末尾追加交换的 surface 编号与像素格式、主线程与辅助线程各自那半屏的耗时与所在 CPU（`p 微秒@CPU h 微秒@CPU`）、顶部到灵动岛底部的行耗时与行数（`top`），以及主线程所在核的实测主频（`clk`，一串相互依赖的加法计时）。`hitch.py` 对行尾字段改为前缀匹配。

## 7. 待查问题的初步分析（12-09）

以下几项只做了初步观察，没有定因，记录现有读数和下一步。

### 7.1 静态场景随机损坏

每次进入对局，坏的是不同的一块静态场景，同一局内一直坏：

| 轮次与内核 | 现象 | 同期日志 |
| --- | --- | --- |
| `g37e`，`12377-g37e` | 地面完整，墙体在原地偶尔闪现 | 无分配失败 |
| `g37f` 第一次进入，`12377-g37f` | 地面露出天空纹理与浅灰白清屏色 | 无分配失败、无贴图写入错误、无 GPU 故障 |
| `g37f` 重新进入 | 地面完整，龙坑岩壁整块纯黑 | 同上 |
| `g37g`，`12377-island1` | 岩壁纯黑，龙发白发粉；PVRTC 纹理已正常上传 | 同上 |
| `g37h`，旧内核 `12377-va12g`，同一用户态 | 大量白色地面（该内核 128 MiB 贴图仍分配失败，属预期），龙发粉，岩壁纯黑 | 128 MiB 分配失败 |

- `g37h` 换回改用 `TASK_NULL` 内存之前的内核，岩壁和龙照样坏，内核 GPU 内存分配方式的改动可以排除。
- 龙发白发粉与 PVRTC 无关：`g37g` 中那张 PVRTC 纹理创建、上传都没有报错。
- 岩壁纯黑说明网格画了、颜色为 0；地面露天空可以理解为地形着色器按贴图 alpha 丢弃了片元。两者都指向部分贴图内容为 0，原因待查。
- `g37f` 抓到的一次地形绘制（当次地面正常）：180 个索引，顶点与常量数据数值正常，绑定 10 张贴图，深度比较 `GreaterEqual`。逐绘制缩略图没有输出这 10 张贴图，原因未核对（可能不支持压缩格式）。
- 怀疑方向：闪退修复后缓冲区开始大量回收复用（`g37e` 一局 3017 次新建、585 次关闭、2893 次缓存命中，修复前关闭为 0 次），而 Mesa 补丁 0029～0032 改过缓存与子分配的复用规则。尚未核对修复前的用户态是否也有黑墙：`g37d` 的岩壁是在某些机位不显示，与纯黑不同。
- 2026-12-27 静态审计结论：核查 Mesa 补丁 `0029`～`0034`（`freedreno_bo_cache.c`、`freedreno_bo_heap.c`、`freedreno_bo.c`、`fd_bo_state()`、`fd6_blitter.cc`、`fd6_texture.cc`）与 `g37f`/`g37g` 日志，确认 BO 缓存复用、`heap_clean`、`texture_start_zeroed()`、`fd6_sampler_view_update()` 与 `6000x6600` A2D 步幅位宽均满足围栏与硬件位宽约束。
- 12-09 之后已陆续合入多项 Unity 纹理与着色器修复（`0cf74fb` 纹理类型失配归零、`244fa89` 压缩纹理 `usage 0x15`、`5135c76` 按名称链接 varying、`e01ea0a` 动态背面剔除、`e221e51` Mesa `0041`～`0049`）；本轮在用户态复制与上传路径查明并修复了三处根因缺陷：
  1. **缓冲区到纹理复制漏同步镜像缓冲与 `bytesPerImage`（`annibalemetal_blit.inc`、`air_metal_copy.inc`、`air_metal_copy.h`、`annibalemetal_mesa.inc`、`annibalemetal_work_private.h`）**：`RW_COPY_BUFFER_TEXTURE` 此前在 `mesa.finish()` 后直接读取 `[buffer contents]`，漏拉取 `-newBufferWithBytesNoCopy:` 镜像缓冲的调用方写入、漏回写源缓冲纹理、丢弃 `sourceBytesPerImage` 且缺源偏移越界检查。现新增 `rwa_buffer_copy_to_texture()`（旧 dylib 回退路径保留 3D 切片步幅写入与越界校验）。
  2. **缓冲区到缓冲区复制漏同步镜像与缓冲纹理（`air_metal_copy.inc`）**：`rwa_buffer_copy()` 与 `rwa_buffer_copy_nowait()` 此前缺少 `buffer_mirror_pull(src/dst)`、已写缓冲纹理下载与 `dst->mirror` 写回，且 `rwa_buffer_copy()` 遗漏目标缓冲纹理重传。现已合并为 `do_buffer_copy()` 与 `rwa_buffer_fill()` 保持一致。
  3. **压缩纹理读回按像素尺寸拷贝越界（`air_metal_texels.inc` `rwa_texture_read()`）**：此前使用 `box.width * blocksize` 与 `box.height` 而未按压缩块行列计算，读取 `ASTC`/`BC` 压缩纹理时会按块面积倍数越界读写。现改为 `util_format_get_stride()` 与 `util_format_get_nblocksy()`。
- 宿主验证：`hackios-xnu-userland/tools/mesa/tests/test-air-copy-sync.py`（含 5 条变异用例）与 `hackios-xnu-kernel/tools/tests/test-metal-blit-copy.py` 在 ASan+UBSan 下全部通过。剩余真机项：待 Wave 3 用户态上机后在王者荣耀对局复测，若仍出现偶发全零静态贴图，再对照 `FD_MESA_DEBUG=nobocache` / `e9f7c2e` 并对缩略图工具补压缩格式全零检查。
- 本地保留的材料（Git 忽略，不入库）：`docs/progress/evidence/k90auto/g37-handoff/` 下 `g37e`、`g37f`、`g37g` 三轮对局期间每 20 秒一份的内核日志快照（`g37f/thumbs1.log` 含上面那次地形绘制的抓取），`smoba-ipa/` 为王者荣耀安装包（供 UnityFramework 反汇编），`tools/` 为日志轮询脚本和截断缩略图解码脚本。本节问题定因后即可删除。

### 7.2 多任务界面横屏卡片四角的半透明遮罩

用户反馈：在多任务界面里，横屏运行的王者荣耀卡片四角有一圈半透明遮罩，左上角露出一块蓝色；竖屏应用的卡片正常。`reuse-g38card` 轮已用 loader 截图复现：王者荣耀停在横屏蓝色服务器选择页时，稳定多任务卡片四角露出浅色底层；竖屏设置卡片的同批对照四角干净。原始 scanout、层树摘录和局部图保留在 `docs/progress/evidence/k90auto/reuse-g38card/run/`（Git 忽略），主要文件是 `shot-blue-center-switcher.raw`、`blue-center-switcher-ccw.png`、`settings-control.png`、`layers-pageview-excerpt.txt`。

像素几何说明卡片内容后面有底层露出：

- 旋转读图后，蓝色内容在中线 `y=500` 到达 `x=393..2111`；顶边附近 `y=180` 只到 `x=472..2032`。
- 四角外侧的浅色区域仍延伸到 `x≈2111` 的直边，典型颜色约 `RGB(170,170,170)`；旁边卡片外背景约 `RGB(130,127,130)`。应用内容按圆角收缩，下层内容在四角形成接近直边的浅色区。
- 同一王者荣耀前台全屏截图的四角为正常蓝黑内容，没有这圈浅色。竖屏设置卡片四角直接接到模糊背景，也没有这层浅色区。

SpringBoard 层树给出三个关键事实：

- 可见的王者荣耀卡片保留 live scene 路径：`SBHitTestExtendedView` 为 `874x402`、`corner=62.0(continuous)`、`masks=1`；其下 `SBDeviceApplicationSceneView`、`_UISceneWindowLayerPresentationView` 与 `CALayerHost` 都是 `874x402`。场景设置明确写着 `interfaceOrientation = landscapeRight (3)`。
- 同一张卡片还有快照分支：`SBAppSwitcherReusableSnapshotView` 为 `874x402`、`corner=62.0(continuous)`；底层占位 `UIView` 为 `873x401`、`bg=c7c7ccff`、同样的 continuous corner；`UIImageView` 为 `874x402`、`masks=1`，内容是 `1835x844` JPEG CGImage，alpha 类型为 opaque，平均色已是蓝色 `2b466bff`。该快照分支模型 opacity 当时为 `0.00`，实际参与程度还要结合 presentation 层或绘制命令确认。
- 卡片层级里同时存在 `BSUIOrientationTransformWrapperView` 与 `_UIDirectionalRotationLayer`。早先的简单几何解释是“竖屏图像直接套了横屏圆角”；层树尺寸不支持这一版本：叶子视图尺寸、CGImage 宽高比和卡片宽高比已经对齐，问题更可能出在旋转坐标系下的圆角轮廓或离屏裁剪结果。

目前原因收窄到两类，按可能性排序：

1. 横屏方向变换下的 continuous corner 几何不一致。多张层都使用 `62 pt` continuous corner，父层负责裁剪，快照或 live 内容也带圆角；如果其中一条路径按旋转前坐标、另一条路径按旋转后坐标或交换了宽高，内容轮廓会比底层轮廓内缩，四角刚好露出下层浅色、阴影或相邻卡片。竖屏没有这项横屏方向变换，所以各层轮廓重合。
2. `masksToBounds` 触发的离屏圆角裁剪 pass 在横屏尺寸下覆盖不完整。若该 pass 使用 `load=dontcare`，或复用了含浅色、蓝色内容的旧 tile，缺口会表现为半透明环和局部蓝色块；这与 G31 正在追查的小掩码纹理、`loadAction` 和进程内缓存复用属于同一类检查。当前还没有对应的 draw trace，不能判定。

两条路径的优先级可以降低：

- 内核 scanout 合成不生成卡片圆角。现有 swap 日志中最终 surface 是单张全屏 `1206x2622` BGRA，`MiniIOMobileFramebuffer` 只按 layer 复制或合成整张 surface。
- 应用旋转写回仍待核对，但全屏前台四角正常，live host 层也填满了 `874x402` 卡片。`rwa_texture_rotate()` 的 compute shader按物理 surface 全网格做 `(x,y) -> (height-1-y,x)` 转置，没有明显的角部空洞；若仍有问题，更可能在边缘 alpha、采样或离屏合成阶段。

下一步按三条线取证：新轮在 `backboardd` 与快照渲染相关进程启用 `ANNIBALE_G31_TRACE`，对照稳定横屏卡片和竖屏卡片的 pipeline、`loadAction`、scissor、小纹理与 blend 参数；增强 `inject_sb26_layers.c`，导出 CGImage 四角像素、transform matrix 与 presentation opacity，先判断快照本身四角是否已经发白；再找一个内容较深的第二个横屏应用复核，确认该问题是否只跟王者荣耀的 live scene 有关。

### 7.3 GPU 频率多停在最低档

`g37f` 对局期间内核周期行多为 `AnnibaleGPU: GPU at 160 MHz`，偶有 342 MHz。灵动岛修复后全图已到 120 fps，目前没有限制帧率。场景更重时是否需要调整 GPU 调频，留待后续单独测量。
