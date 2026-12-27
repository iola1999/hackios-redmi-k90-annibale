# 锁屏壁纸：MercuryPosterExtension 的渲染链路（2026-10-31）

本文记录默认壁纸由谁绘制、怎样送到屏幕，以及让壁纸和锁屏时钟显示出来的改动。主屏与锁屏从 `bo37` 起显示壁纸，锁屏时钟从 `bo45` 起显示。逐轮读数见[开机次序与性能记录](../progress/2026-10-31-boot-order-and-performance.md) §1。

## 1. 结论

- 默认锁屏海报是 `com.apple.MercuryPoster:configuration:space.dynamic`（PosterBoard 日志里的 `PosterActivated`）。它由 ExtensionKit 扩展 MercuryPosterExtension 用自己 bundle 里的 Metal 着色器（`default.metallib`、`Space.metallib`）和 KTX 纹理绘制，SpringBoard 用 `CALayerHost` 挂载扩展的 context（§2）。
- 壁纸黑屏由一串依次出现的缺口叠成，前一个不去掉就看不到后一个。缺口与修改方案见 §4，翻译器与驱动的改动见 §5。
- backboardd 拒收 SpringBoard 壁纸窗口的 commit（「CompressedImage port is MACH_PORT_NULL!」）：PosterUIFoundation 默认把海报快照存成 ATX 格式，SpringBoard 为它建的 memory entry 大小为 0。快照改存 PNG 后不再被拒，见 §6。
- 扩展用 4 倍多重采样画壁纸，解析出的 drawable 全部为 0。驱动在没有 `ANNIBALE_MSAA` 时把多重采样请求一律按单采样处理，主屏与锁屏随之显示壁纸，见 §7。
- 锁屏时钟由 backboardd 的 SDF 玻璃管线画出，依赖驱动按 mip 级别绘制、AIR 库接受尺寸不同的附件、AIR 翻译器支持指针存进局部再读回，见 §8。
- 单采样与 `POSTER_METAL` 现在都是默认配置。默认配置下开机全程有壁纸，滑动帧率与温度和没有壁纸的 `bo23` 相当（`bo38`）。

## 2. 壁纸的绘制与挂载

- MercuryPosterExtension 没有 launchd 任务，由 PosterBoard 经 ExtensionKit 启动。它的标准输出与标准错误是 `/dev/null`。`package.py` 默认给它插入 Metal 设备登记库（`POSTER_METAL=0` 不插入，壁纸为黑色），这是它拿到 Metal 设备的唯一途径。
- 扩展进程里有三个 `PRPosterWindow`。第二个窗口里的 `MercuryPosterExtension.WallpaperMetalView` 是 `CAMetalLayer`，内容为 `CAImageQueue`。渲染通道是 1125x2436、4 倍多重采样。
- SpringBoard 的 `_SBWallpaperSecureWindow` 里，三个 `_UISceneLayerHostContainerView` 分别挂载扩展三个窗口的 context。另有一个 `PBUISnapshotReplicaView`，其下的 `UIImageView` 显示 1125x2436 的海报快照。
- 绘制前扩展先建「coordinator」：创建计算与渲染管线，加载 KTX 纹理。任何一步失败都会打印「couldn’t set up coordinator」，之后不再绘制，也不再提交。

## 3. 观测

- 驱动在检测到标准输出是 `/dev/null` 时，把每行写进 `kern.annibale.say`（`annibalemetal_console.inc`），每行间隔 5 毫秒，内核日志里是 `say PID MercuryPosterExtension: ...`。
- os_log 要在 libSystem 初始化时读到 `OS_ACTIVITY_DT_MODE`，插入库的构造函数运行时已经晚了。`EXT_ENV="MercuryPosterExtension:OS_ACTIVITY_DT_MODE=YES"` 把变量写进根盘的 `/annibale/etc/env/MercuryPosterExtension`；`inject_posterboard.c` 读到文件后设置变量、重新执行一次进程，并把标准错误转进 `kern.annibale.say`。
- backboardd 的「serialization error from context X」之前还有一行 `进程路径 (pid) : 原因`，原因来自 QuartzCore 解码器的报错函数。用 `sb26 layer window N 类名 context X` 行把 context 对到 SpringBoard 的窗口。
- 提交末尾的采样（`ANNIBALE_THUMBS`）有 `res` 一项，采样颜色附件的 resolve 目标。多重采样的附件本身不能采样（`rwa_texture_thumbnail` 拒绝）。
- 宿主机上的 `air2nir --report` 有 `group_free=1` 字段（§5）。
- 内核 `12377-cmd47` 起 `annibale_tl` 一行最长 319 字节，超长时截断并保留换行。原先的上限是 192 字节，`say` 行超长后丢掉换行、与下一行连在一起，64 像素宽的采样行读不出来。
- 插入库的 `__interpose` 拦不到 QuartzCore 对 libsystem_kernel 的调用：共享缓存里这类调用走直接跳转的 stub（`adrp`、`add`、`br`），没有可供 dyld 改写的指针。SpringBoard 的 `mach_make_memory_entry_64` 失败最后由内核探针读到（§6）。

## 4. 缺口与修改方案

| 缺口 | 读数 | 修改方案 |
|---|---|---|
| 扩展没有 Metal 设备 | 壁纸黑 | 插入 Metal 设备登记库（`POSTER_METAL`） |
| 扩展的输出全部丢失 | 驱动行和 os_log 都不可见 | 驱动的 `/dev/null` 输出改走 `kern.annibale.say`；`EXT_ENV` 与重新执行（§3） |
| AIR 拒绝管线 | 「couldn’t set up coordinator: Error Domain=AnnibaleMetal Code=1」 | AIR 翻译器的改动（§5） |
| 库拒绝压缩格式 | `albedo-a.ktx` 是 `ASTC_6x6_sRGB`（像素格式 190） | ASTC 与 BC 格式（§5） |
| 顶点阶段的纹理被丢弃 | `space::rasterizeMeshVertex` 在顶点阶段采样 | 驱动处理 `setVertexTexture:` 与 `setVertexSamplerState:`（§5） |
| 绑定检查 | `space::rasterizeBackgroundFragment reads texture 3 and 9 textures were bound` | 运行时选择的纹理可不绑定（§5） |
| blit 缺 selector | 缺 `copyFromTexture:...sliceCount:levelCount:` | `copyFromBuffer:...toTexture:` 与整级拷贝（§5） |
| 网格不能被线程组尺寸整除的派发 | freedreno 没有部分线程组 | `group_free` 的内核降低线程组尺寸（§5） |
| constexpr 的 bicubic 采样器 | 「the shader's own sampler at index 0 asks for filter::bicubic」 | 按 linear 采样 |
| SpringBoard 壁纸窗口的 commit 被拒 | 「CompressedImage port is MACH_PORT_NULL!」 | 海报快照存成 PNG（§6） |
| 多重采样的 drawable 为 0 | resolve 目标颜色与 alpha 都是 0 | 多重采样请求按单采样处理（§7） |

## 5. 翻译器与运行时的改动

AIR 翻译器（`tools/mesa/air/`）：

- 写入运行时计算的 mip 级别的图像（`VariableBlurrer::downsample`）：每个级别占一个图像槽（`image_level_slot`，每个纹理最多 15 级，ir3 共 32 个 bindless 图像），运行时按级别建视图。
- 运行时选择的纹理：`select` 与 `phi` 在纹理之间选择时，指针的 `binding` 置 0，槽号放进 `offset`，采样时用作 `nir_tex_src_texture_offset`。被选择的各个纹理标记为可不绑定（`air_texture_may_be_unbound`），因为应用只绑定选中的那一个（`rasterizeBackgroundFragment` 的四个 gobo 纹理）。
- 空纹理：`air.get_null_texture_*` 与 `air.is_null_texture_*`；对空纹理写入不做事，读取与采样得 0，尺寸为 0。
- 函数调用的聚合参数（`CALL_PARAM_AGG`）、`insertvalue` 进嵌套聚合的 undef 常量、`llvm.smax`／`smin`／`umax`／`umin`。
- 计算着色器是否读线程组（`reads_threadgroup`）：不读线程组位置与尺寸、不用 SIMD 组操作、屏障和线程组内存的内核记为 `group_free`。

验证：宿主机上编译 `air2nir`，对 176 个系统 metallib 加 `Space.metallib` 与扩展的 `default.metallib` 共 11398 个模块比较改动前后的 `--report`。翻译成功从 3590 个增加到 3858 个，没有原先成功、现在失败的模块，原先成功的模块 NIR 指令数全部不变。`Space.metallib` 里 `space::*`、`tori::*`、`VariableBlurrer::*` 全部翻译成功。

运行时（`air_metal.c` 与驱动）：

- 顶点阶段的纹理与采样器：驱动原先丢弃 `setVertexTexture:` 与 `setVertexSamplerState:`，`space::rasterizeMeshVertex` 在顶点阶段采样。
- 压缩格式：ASTC 的 LDR 与 sRGB 两组（186～200、204～218）和 BC1～BC7（130～153）按块规格直接对应 Gallium 格式，只能采样；上传按块计算行宽与层跨度。扩展的 KTX 是 `ASTC_6x6`（`albedo-a.ktx`）、`ASTC_4x4`（`normals-*.ktx`、`jurin_0*`）和 BC1（`jurin_innerglow*`、`jurin_unwrap_mask*`）。
- blit：`copyFromBuffer:...toTexture:` 在命令缓冲执行到它时由处理器从 buffer 写入纹理；`copyFromTexture:...sliceCount:levelCount:` 拆成逐级逐层的区域拷贝。
- 网格不能被线程组尺寸整除的 `dispatchThreads:`：freedreno 没有部分线程组。`group_free` 的内核按维把线程组尺寸降到能整除网格的最大值（`space::updateCylinderVertexPositions` 的 3602 个线程按 2 个一组），其余内核仍拒绝。
- constexpr 的 bicubic 采样器按 linear 采样，与 API 采样器的 cubic 一致；放大处比原图软。

## 6. SpringBoard 的 commit 被拒

- 报错位置：QuartzCore 解码 `CA::Render::CompressedImage` 时端口为空，报「CompressedImage port is MACH_PORT_NULL!」，整次 commit 记为 serialization error。每轮两次，都来自 SpringBoard 的 `_SBWallpaperSecureWindow`。
- CompressedImage 是块压缩格式的图像：构造函数按像素格式 186～218（ASTC）分支。编码时若还没有端口，QuartzCore 调用 `mach_make_memory_entry_64(task, &size, 数据地址, VM_PROT_READ | MAP_MEM_USE_DATA_ADDR | MAP_MEM_VM_COPY, &port, MACH_PORT_NULL)`；解码端用 `mach_vm_map` 把这个 entry 只读映射进 backboardd。端口为空说明 SpringBoard 里这次调用失败了。
- 内核探针 `xnu26/patches/74-osfmk%vm%vm_memory_entry.c.patch` 在 `mach_make_memory_entry_cleanup` 打印每次失败的拷贝型调用，每次开机最多 16 行（内核 `12377-cmd46` 起）。读数是 `SpringBoard[33] copy entry for 0x1154e0000 + 0x0 permission 0x300001 failed 4`，另一个地址 `0x1154e8000` 相同：大小为 0，在参数检查一步返回 `KERN_INVALID_ARGUMENT`。
- 这张图是海报快照：图层转储里 `PBUISnapshotReplicaView` 下的 `UIImageView` 内容是 `<ATX >` 格式的 CGImage。PosterUIFoundation 的 `PUIImageOnDiskFormat` 默认用 ATX 写快照（`+defaultATX`、`+atxWithBlockSize:twiddling:`）。
- 修改方案：`inject_posterboard.c` 在 PosterBoard、SpringBoard 与扩展里把这两个类方法换成 `+png`。`bo35` 起快照是 `<PNG >`，没有 serialization error。

## 7. 多重采样的 drawable 为空

- 快照改存 PNG 后，backboardd 导入了扩展的 1125x2436 surface（`annibaledrawable: backboardd import N: surface 12` 等），合成链路上没有报错，快照内容是不透明黑色（`mean 000000ff`）。
- 在扩展里打开 `ANNIBALE_SYNC_DRAWS` 与提交末尾的采样（`ANNIBALE_THUMBS`，`ANNIBALE_THUMB_ONLY=res0,out0`）后，1125x2436（surface）与 562x1218 两个 resolve 目标读到的部分全部是 0，颜色与 alpha 都是 0。
- 扩展的渲染通道是 4 倍多重采样，每个 draw 结束时 AIR 库用 blit 把颜色附件 resolve 进 resolve 目标。驱动对 `-supportsSampleCount:4` 默认返回 NO，只在 `ANNIBALE_MSAA=1` 时返回 YES；扩展不查询这个结果，仍使用 4 倍。
- 扩展打开 `ANNIBALE_ONE_SAMPLE=1` 后，驱动把多重采样纹理和管线都建成单采样，带 resolve 目标的通道直接画进 resolve 目标，主屏与锁屏显示壁纸（`bo37`）。
- 默认行为（`annibalemetal_diag.inc` 的 `rw_one_sample`）：没有 `ANNIBALE_MSAA` 时，驱动对 `-supportsSampleCount:4` 返回 NO，仍要 4 倍的应用拿到单采样。纹理对象照旧报告应用要的采样数，编码器据此区分这类附件与 CoreAnimation 的单采样附件；后者也带 resolve 目标，Metal 规定这时不写 resolve 目标。
- 单采样也去掉了每个带 resolve 目标的 draw 之后对整张 drawable 的 resolve blit。

## 8. 锁屏时钟与玻璃效果

- 时钟的图层：`CSProminentTimeView` 下是 SwiftUI 的 `TitleLabelView`，其中 `SwiftUI.SDFLayer`（`CABackdropLayer` 子类）下挂 `CASDFLayer` 与 `CASDFElementLayer`，后者的内容是 723x267 的 CGImage。时间数字由 backboardd 的 SDF 玻璃管线（`glass_background_lph`、`glass_foreground_sdf_lph`、`glass_background_sdf_no_bleed_lph`）画出。日期走 `BSUIVibrancyEffectView`，一直正常显示。
- 模糊金字塔：玻璃采样的模糊背景由 `variable_blur_downsample_frag_lph` 逐级画进一张 384x256 纹理的各个 mip 级别，每个通道用颜色附件的 `level` 指定级别。驱动原先忽略 `level`，所有通道都画进第 0 级，每个通道开头的清屏又把上一级清除，玻璃读到的模糊背景为空。驱动改为对 `level` 非 0 的颜色附件建这一级的纹理视图（`annibalemetal_texture.inc` 的 `rw_attachment_level`）。
- 附件尺寸：这些通道的第二个颜色附件没有指定级别，和级别视图大小不同，AIR 库按「所有附件同尺寸」拒绝，一轮里 96 个命令缓冲失败，锁屏闪烁。库改为按所有附件共有的区域绘制，与 Metal 一致。之后 Dock 的玻璃底板显示，时钟仍不显示。
- 时间的 SDF 输入：玻璃管线采样的 SDF 是 SpringBoard 渲染的 `RGhA` 654x270 IOSurface，backboardd 读出为空，玻璃只画出包围盒形状。SpringBoard 每轮有一条 SwiftUI custom effect 管线被拒（`custom_effect_vertex` 加 `ffgea5cmba5dhmhba3`，链接 `custom_fn`）：`custom_fn` 把纹理句柄存进局部结构体 `RB::Layer`。
- 翻译器改动：存进局部（常量偏移的 alloca）的指针记在翻译期的槽里，同一位置读回指针时取回它（`air_ptr_slot.inc`）。宿主机上带 `--link` 的这条管线可以翻译；系统 metallib 语料 11398 个模块翻译成功 3858 个，没有回退。AIR 库重新编译后 SpringBoard 的管线拒绝为 0，锁屏显示时间（`bo45`）。
- 归因：同一次开机内把 backboardd 的导数切回旧算法（`AIR_COARSE_DERIVATIVES=1`）、把 SpringBoard 的单采样 resolve 切回旧行为（`ANNIBALE_RESOLVE_BLIT=1`）并重启进程，时间都仍然显示，所以时钟是指针槽改动修好的。这两处改动的来由见[参考仓库对照](2026-10-31-dada-reference-comparison.md) §3.1。
- `package.py` 不编译 AIR 库。改了 `tools/mesa/air/` 之后要先运行 `tools/k90auto/build-air.py`，否则打进根盘的还是旧库。

## 9. 未解决

- 扩展里 `IOSurfaceSharedEventAddEventListener failed: e00002c7` 与 `kIOSurfaceMethodSetCoreVideoBridgedKeys failed: e00002c7`：MiniIOSurface 没有实现 selector 40（`IOSurfaceSharedEventAddEventListener`）和 54（`IOSurfaceClientSetCoreVideoBridgedKeys`）。同样没有实现、开机过程中被调用的还有 17（`IOSurfaceClientSetSurfaceNotify`）、32（`IOSurfaceGetGraphicsCommPageAddress`）、41（`IOSurfaceSharedEventRemoveEventListener`），不插入 Metal 设备登记库时也会调用。selector 与函数的对应来自 iOS 26 IOSurface 框架的反汇编。
- 4 倍多重采样的渲染或 resolve 在 A830 上得到全 0，哪一步出错没有查。查时用 `ANNIBALE_MSAA=1` 给扩展打开 4 倍，再用提交末尾的采样读 `res`。
- Dock 的玻璃在进入桌面后先完整，随后一段时间只剩边缘高光，几分钟后恢复（用户反馈）。一直只剩边缘高光的情况来自 A830 的纹理预取读到全 0，`bo52` 起关掉预取后完整显示（`hackios-xnu-kernel/tools/mesa/rebase-26/README.md` 第 6 项）；时好时坏与预取的关系没有核实。

## 10. G52 通知中心长按黑屏（2026-12-27）

[#71](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/71) 反馈 `v0.3.6` 在通知中心长按进入锁屏编辑器时立即黑屏，上滑可退出。反馈时段内 SpringBoard 没有重启。与 [G41 从相册选择照片](2026-12-15-rca-g41-photo-wallpaper.md) 分开复验。

### 10.1 23G90 调用栈核对

反馈中的 `pb26 error 151–156` 位于墙纸切换器进入后台后的组件清理路径。`PBFPosterSwitcherSceneDelegate sceneDidEnterBackground:` 在 `0x2206a9ad0` 调用 `0x2206ac008`。`PosterBoard+0x1121a8` 所在函数在 `0x2206ac120` 引用 `Poster Switcher did resign active`，经 `0x22075afdc` 调用 `0x22072bf84`。`PosterBoard+0x19200c` 前向组件容器发送 `invalidate`，随后将容器置空。

`PosterKit` 移除组件控制器，`ChronoUIServices+0x2fc4c` 进入 `_tearDownScene`，`+0x3341c` 前调用 `invalidate:nil`。`FrontBoard` 在 `0x1aa79d990–0x1aa79d9ac` 处理主动失效且无已有错误的场景时，也会构造 `FBSceneErrorDomain 2`（`scene-invalidated`）。这组栈无法说明切换器为何失去活动状态。

### 10.2 复现与对照

报告中的 `SnapshotManagerIngest` 和 `ImageEncoding 4` 出现在首组失效日志约 2.5 秒后。`PBFPosterSnapshotManager` 在 `0x22062e920` 取临时目录前缀，图库控制器则在 `0x22068d688` 用错误码 11 包装取数错误。

`PUIImageEncoder createUIImageWithOrientation:scale:error:` 在路径不可达、读取失败或数据无法转成图片时均可返回错误码 4。报告附带的 `Ensure the path is reachable by this process.` 对应 `0x1aaaab17c` 引用的提示和 `0x1aaaab1d4` 写入的错误码。先核对报错进程访问快照 URL 时的结果，仍需区分文件缺失、访问限制及快照被替换的时序。

K90 的 W6C 正常开机日志 `docs/progress/evidence/k90auto/reuse-w6c-drx/run/s040.log` 第 11599～11605 行也有 `NSCocoaErrorDomain 4099` 和 `Fetch from gallery service failed`，当时尚未长按。第 3040、3446 和 10229 行记录 PosterBoard、SpringBoard 与 MercuryPosterExtension 选择 PNG。该轮没有录到反馈中的黑屏。

### 10.3 W6D-1 真机复现

K90 在 23G90 上从通知中心长按时复现一次黑屏。原始日志位于本地 `docs/progress/evidence/k90auto/reuse-w6d-control/run/`，脱敏图为 `docs/analysis/local/w6d-health/sequence-mask.png`。`s123.log` 和 `s124.log` 中的同一组错误按一次计。

| 事件 | 实测结果 |
|---|---|
| 手势与送帧 | `s124.log` 第 16873、18846、23253 行依次为下拉、长按和上滑。长按后 787.572 ms 首次锁存新帧，第 19171～23222 行共锁存 301 帧（6063～6363），相邻锁存最大间隔 33.524 ms。第 23069 行记录 385 帧直出，回退拷贝 0 次。上滑后 426.311 ms 锁存第 6364 帧。 |
| 快照读取 | `s123.log` 第 21228～21604 行有 19 条 `ImageEncoding 4`，全部在 `PosterUIFoundation+0x721e0` 返回，提示路径不可达。8 条在长按后的首个新提交前出现，另 11 条出现在恢复送帧之后。 |
| 临时目录与图库 | `s123.log` 第 21053～21055 行 `NSPOSIXErrorDomain -1` 对应 `PosterBoard+0x9493c`。该处调用 `pf_markPurgableInOneHourWithError:nil` 后继续构建快照。第 21313～21319 行记录图库取数错误 `4099` 和包装后的错误码 11。 |

从长按到上滑，日志未见系统进程重启、APFS 报错或 GPU 停止接收提交。切换器主动清理组件时的 `scene-invalidated` 在本轮未出现。日志缺少首次黑帧与录屏帧号的对应关系，尚不能从这次记录判断快照不可达是否导致黑屏。

### 10.4 快照路径复核

打包诊断载荷时在 `JOB_ENV` 中加入 `com.apple.PosterBoard.plist:ANNIBALE_POSTER_SNAPSHOT_DIAG=1`。确认出现 `pb26 snapshot probe enabled` 后，按编号关联 `pb26 error` 和 `pb26 snapshot`。现有错误入口最多记录 300 条，诊断队列最多接收 64 个匹配的快照 URL。

`at_us` 和 `sample_us` 分别记录错误与异步检查开始时的系统运行时间，单位为微秒。探针仅检查当前进程的本地快照缓存，输出目录类别、格式和父目录打开结果 `dir`。`lstat`、`stat`、`open` 各列依次记录错误码、文件类型和字节数。错误码 0 表示成功，−1 表示跳过。文件在两次记录之间可能被替换，核查时须保留时间差。

### 10.5 W6E-2 的 19 次非主图读取与切换器首帧

通知中心长按后两次截图都只有 HUD 可见，两次上滑后回到桌面。本地 `docs/progress/evidence/k90auto/reuse-w6e-safe/run/s107.log` 第 3205 行确认探针已启用。第 17072～17382 行记录 19 条 `ImageEncoding 4`，底层错误均为 `NSCocoaErrorDomain/260`。探针晚 135～758 微秒采样，19 次都是 `area=bundle fmt=atx dir=0`，父目录打开成功，`lstat`、`stat` 和 `open` 都返回 `ENOENT`。日志未见 `scene-invalidated`。

| 23G90 调用位置 | 读取对象 | 失败次数 |
|---|---|---|
| `PosterBoard+0x115280` 调用 `prepareForPresentation`，返回地址分别为 `PosterUIFoundation+0x29dd8`、`+0x29df8`、`+0x29e08` | 前景、背景、合成图 | 各 5 次 |
| 同次预取的 `PosterUIFoundation+0x29de8` | 浮层 | 2 次 |
| 锁屏卡片调用 `floatingSnapshot` 后返回 `PosterBoard+0x195150` | 浮层 | 2 次 |

第 16540 行长按开始后，第 3699 帧与第 3700 帧之间相隔 481.207 ms，前 8 条快照错误出现在这段时间内。第 17125～21313 行连续锁存 317 帧（3700～4016），相邻锁存最大间隔 25.654 ms。第 22261 行开始上滑，423.020 ms 后锁存第 4017 帧。

第 18262 行记录 PosterBoard 提交的 18 个 Metal 命令缓冲全部完成，错误数为 0。第 21083～21086 行的 5.007 秒统计包含 490 帧，全部直出。直出时内核异步更新截图所用的镜像，发现有下一次交换等待就中断复制，见 `hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDirect.inc` 的 `fbd_mirror`。日志未标记截图对应的帧号。

23G90 的 `PBFPosterSnapshotManager ingestSnapshotCollection:forConfiguration:error:` 在 `0x22062e60c` 检查主图，只为切换器请求主图和浮层。浮层没有 surface 时，`0x22062ec94` 直接跳到下一项。主图用 `allLevelsExceptFloating`，浮层用 `floatingLevelSet`，见 `0x22062ecbc–0x22062ed08`。预取会依次读五种图，单项失败后仍继续。锁屏卡片先在 `0x2206e3d2c` 取主图，随后才在 `0x22072f14c` 取浮层。19 次失败均未落到主图，日志也没有记录主图是否已显示。

`fmt` 仅记录文件后缀。读写双方都用 `0x1aaa61980` 构造组件路径，主图固定名为 `AllLevelsExceptFloating.atx`。写端在 `0x1aaa77c10–0x1aaa77c38` 将格式写入快照元数据，`0x1aaaabd38–0x1aaaabd4c` 按 `typeIdentifier` 调用 `CGImageDestinationCreateWithURL`。读端在 `0x1aaa62b8c` 读取 `PUIPosterSnapshotBundleInfoKeySnapshotImageFormat`。第 3211、3490 行记录 PosterBoard 和 SpringBoard 选择 PNG，PNG 快照同样沿用 `.atx` 后缀。

`PBFPosterSwitcherSceneDelegate` 在 `0x2206ab774–0x2206ab858` 创建窗口、指定根控制器并调用 `makeKeyAndVisible`。宿主 `CSPosterSwitcherViewController` 在 `viewDidAppear:` 和 `sceneHandle:didUpdateContentState:` 检查首次过渡条件。`0x22408199c–0x224081a3c` 要求过渡尚未执行、`_appearState=2`、场景存在且 `isContentReady` 为真，才读取客户端布局并请求切换。

`SBSceneHandle` 在 `0x223b764f8–0x223b76500` 只认 `contentState=2`。FrontBoard 的状态表 `0x1e6d09518` 依次为 `0 notReady`、`1 preparing`、`2 ready`。场景更新成功、场景活跃、前台过渡 ID 相符且仍在前台时才转为 `ready`，见 `0x1aa77fe20–0x1aa77fe68`。

场景就绪后还需核对宿主层。UIKitCore 的 `_UISceneLayerHostContainerView` 在 `0x1891bf9bc` 按 `renderingMode` 选择显示路径。值为 1 时，`0x18a25aa28–0x18a25abdc` 把内部容器挂到远程 `CAContext` 上。普通路径在 `0x1891e4278` 筛选待显示的图层，按图层的 `contextID` 创建宿主并设置透明度。W6E-2 缺少黑屏时的容器状态，尚无法判断切换器在哪一步失去画面。

复验时分别从通知中心和锁屏长按，保留手势前至上滑退出后的非流式录屏和原始日志。对齐首个黑帧、切换器激活与失活、快照写入与读取结果，并核对面板与录屏是否一致。验收要求编辑器可见、能切换和保存墙纸，上滑退出后桌面正常。
