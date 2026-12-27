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

### 10.6 黑屏时单次查询切换器宿主

使用带有本节诊断的载荷。将 `/private/var/tmp/layers-query.txt` 的内容设为 `filter=_UISceneLayerHostContainerView below=0 full=0`，黑屏期间触发一次 `com.annibale.layers.query`。只有 SpringBoard 输出匹配的容器，每行只含状态和计数。旧版查询会读取图像并输出对象描述。新版本在查询文件缺失、空白或读取失败时直接返回。

核对 `sb26 hosts begin` 和 `sb26 hosts end lines=N` 之间的 `sb26 host` 行。W7-3 仅在确认切换器归属时紧跟一条 `sb26 switcher`，末行的 `N` 只计容器。查询从窗口图层向下遍历至深度 64，最多输出 32 个容器，达到上限标记 `(cut)`。字段值 `-1` 表示未知。缺少切换器记录时，无法判断场景是否已创建。

| 判断项 | 读数与限制 |
|---|---|
| 归属 | `depth` 是容器层相对窗口层的深度。查询从响应链进入控制器，沿父控制器最多查找至总深度 64。找到 `CSPosterSwitcherViewController` 或其子类且两侧已有场景为同一非空对象时，`switcher=1`。两个非空场景不同时为 0，其他情况为 −1。 |
| 场景 | `scene=1` 表示容器返回了场景。若 `valid=1 active=1 foreground=1`，按 §10.5 判读 `content` 的就绪状态。即使 `content=2`，控制器是否已出现、是否已请求首次过渡仍需另查。 |
| 挂载 | `layers` 是场景图层数。`hosted`、`views`、`excluded` 分别表示 `_hostedLayers`、`_hostViews`、`_hiddenLayers` 是否非空，`presentation` 表示是否有 `_presentationContext`。W7-3 从这个上下文读取 `mode`，见 §10.8。远程路径下仅凭 `views=0` 无法判定挂载失败。 |
| 可见性 | `area=0` 表示容器宽或高未大于零。`hidden=1`、`transparent=1` 分别表示容器层隐藏、透明度为零。`ancestorBlocked=1` 表示到窗口层之间有祖先层隐藏或透明度为零。这些值仅描述采样时的模型层，未覆盖动画当前帧、裁剪、遮挡和面板实际输出。 |

以下为 W7-3 的宿主合成示例。

```text
sb26 switcher appeared=1 handled=1 committed=0 transferred=0 overlaySource=1 contentSource=0 floatingSource=-1
```

`appeared`、`handled`、`committed`、`transferred` 分别表示曾经出现、已处理首次过渡、同步提交回调确认就绪、已开始转交初始触摸。三个 `Source` 字段对应背景叠层、实时内容和实时浮层。只查已有设置，源层与上下文两项均非零时为 1，缺项或值为零时为 0，设置表或类型无法核实时为 −1。来源值齐全仍需核对首帧的实际画面。

宿主运行 `python3 hackios-xnu-userland/tools/tests/test-sb-scene-diagnostics.py`，24 组合成场景成功，覆盖中间控制器、场景相同与不同、已有场景为空、来源判读、敏感字段访问检查和输出上限。该测试未复现真机黑屏，首个黑帧与查询时刻仍需对齐。

### 10.7 W7 黑屏前后的宿主状态

2026-12-27 的三次查询见本地 `docs/analysis/local/w7-camera-test/g52/` 下的 `before.log`、`during.log` 和 `after.log`。三段分别记录 5、6、5 个容器，均未截断。逐行比较 17 项匿名字段并保留相同记录的出现次数，进入前和退出后的结果一致。黑屏期间多出以下一行。

```text
sb26 host depth=18 switcher=-1 scene=1 valid=1 active=1 foreground=1 content=2 layers=1 mode=-1 hosted=1 views=1 excluded=0 presentation=1 area=1 hidden=0 transparent=0 ancestorBlocked=0
```

该容器的场景处于前台且内容已就绪，场景有一层，宿主集合和宿主视图集合均非空。查询时容器面积为正，沿模型层向上未检测到隐藏或透明度为零的祖先。三段全部 16 行均为 `switcher=-1 mode=-1`，尚未确认新增容器的控制器归属和显示路径。深度只描述图层位置，匿名字段相同的两次记录也可能来自不同对象。

三次查询均未记录首帧时刻、过渡动画进度或实际像素，无法据此判定切换器完成了首次过渡。需先核对宿主归属，再判断画面在哪一步消失。

### 10.8 23G90 的宿主归属和首次过渡判据

**显示路径。** UIKitCore 在 `0x1891bf9b0–0x1891bf9bc` 先取容器的 `_presentationContext`，再向该对象发送 `renderingMode`。容器的 `_presentationContext` 返回类型为 `@16@0:8`，`UIScenePresentationContext` 的 `renderingMode` 位于 `0x1891e415c`，类型为 `Q16@0:8`。W7 诊断直接在容器上查找 `q16@0:8` 方法，因而返回未知值。宿主夹具把该方法放在模拟容器上，未覆盖实际调用关系。

**切换器归属。** `CSPosterSwitcherViewController` 在 `0x22407fe30` 创建子控制器，`0x22407feac` 添加该控制器，`0x22407ffbc` 挂入视图。诊断在首个控制器处停止，可能遇到中间宿主。可从视图响应链进入控制器，再逐级查找 `parentViewController`，复用现有深度上限。

`_sceneIfExists`（`0x22408192c`）通过 `SBSceneHandle.sceneIfExists`（`0x223b747c4`）取得已有的 `FBScene`。容器的 `scene`（`0x18a25aff0`）也返回 `FBScene`。只有找到切换器或其子类，且两端返回同一非空对象，才确认归属。比较只在进程内进行，输出匹配状态即可。

**首帧与过渡。** `sceneHandle:didUpdateContentState:` 在 `0x224081614` 评估首次过渡。`0x2240819f0` 先设置 `handledInitialTransition`，`0x224081a34` 才请求布局切换。`0x224081684` 注册同步提交后的回调，回调在 `0x2240816d0–0x2240816dc` 重读就绪状态并写入 `hasCommittedInContentReadyState`。若能确认归属，可用 `_appearState`、`hasEverAppeared` 及上述两个布尔值区分控制器出现、请求过渡和同步提交。最终画面仍须另验。

`0x224081b08–0x224081b5c` 在就绪提交成立、客户端上下文有效且场景处于前台时设置 `hasTransferredInitialTouches`。只读该布尔值即可核对初始触摸转交是否已开始。

**Portal 来源。** CoverSheet 在 `0x224081418–0x224081430` 分别更新背景叠层、实时内容和实时浮层的场景设置。PosterBoard 共用的更新函数在 `0x220760b1c–0x220760b24` 比较两项来源值。值未变时沿用现有对象。值改变后，任一项为零时返回空对象，两项均非零时创建或复用视图，并在 `0x220760c14–0x220760c20` 设置源层和上下文。可按三组分别核对源层是否存在、两项是否均非零，结合实际布局判断该组是否必需。W7 未采集这些状态，尚无依据将黑屏归因于 Portal。

**卡片内的层次。** `LockScreenPosterCollectionViewCell` 在 `0x22072c848–0x22072c84c` 发现实时内容为空时直接返回，有内容时在 `0x22072c9b4–0x22072c9e4` 将其插到主图快照上方。`0x2207339ec–0x220733a24` 所在的布局分支可将实时层和主图快照的透明度都设为 1，随后按实时浮层是否存在调整浮层快照。单独缺少一个来源还不足以解释整屏黑。应分开核对主图有无内容、上层是否遮挡及场景合成结果。`layers=1` 只统计场景图层，无法据此推算卡片内的 Portal 数量。

### 10.9 长按黑屏时切换器已就绪（W7-3、W8）

W7-3 录制从交换 648 开始。第 1 帧下区有内容，按下约 1.079 秒后、松开前约 176 ms，第 2 帧开始变黑。接下来的 253 帧（交换 649～901，首末相隔 2.615 秒）下区均为零。表面编号按 2、1、15 轮换，每帧都提交了槽 0，表面查找成功，矩形非空，均观测到 `CTL_FLUSH`。本轮的三份宿主日志重复了触发前的同一段，只采用本地 `docs/analysis/local/w7-hosts/g52/` 中的 `tl.log` 和 `nonzero.json` 判断录制结果。

W8 沿用同一次开机，先停录，再独立发送三次查询。按命令开始之后新出现的 `sb26 hosts begin` 和 `end` 配对。主屏、编辑器、返回主屏分别有 0、1、0 个确认归属于切换器的宿主。两次主屏记录一致。见本地 `docs/analysis/local/w8-hostq/` 下的 `initial.log`、`editor.log` 和 `restored.log`。

W8-2 恢复非流式录制并保留独立查询。共 308 帧，全部为单层提交并匹配锁存。每帧 144×313，从第 41 行开始的 39,168 个 RGB 采样点仅首帧有非零值。下表按 `docs/analysis/local/w8-hostsync/tl.log` 第 1141～1159 行及同目录的 `counts.json` 排列，时间为设备启动后的微秒数。

| 物理索引 | 交换 | 表面编号 | 记录时间 | 锁存观测时间 | 下区非零点数 |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 161 | 10754 | 1 | 1127914679 | 1127919352 | 0 |
| 162 | 10755 | 15 | 1127922972 | 1127928963 | 0 |
| 163 | 10756 | 2 | 1127930285 | 1127937199 | 0 |
| 164 | 10757 | 1 | 1127940891 | 1127945231 | 0 |

宿主记录位于交换 10755 与 10756 的两条锁存日志之间，间隔 8,236 µs。深度 18 的容器为 `switcher=1 foreground=1 content=2 layers=1 mode=0`，有宿主视图和正面积，未检测到隐藏、完全透明或被祖先隐藏。`appeared`、`handled`、`committed`、`transferred` 均为 1，三组来源也都为 1。详见同目录的 `editor.log` 第 8～9 行和 `query.json`。

查询时切换器已处理首次过渡并确认场景就绪，对应画面仍黑。上滑可退出，关键系统进程保持运行。该次黑屏与 G51 仅更新其他槽位时丢失视频的条件不同。

[逐帧录制](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferRecord.inc)在单层直出时读取源表面。缓冲编号固定、无行复制记录，符合直出特征。日志未逐帧记录直出标志和像素格式，读到的低 24 位也不能还原所有 10 位格式。锁存日志只记录驱动观察到提交生效的时间。仍需分开验证远程场景中卡片是否已绘出、宿主合成后是否保留这些内容和面板实际输出。

### 10.10 单层直出源表面的复验（W9）

沿用 W7-3 根卷和启动参数，只改变内核逐帧录制。补录直出状态和像素格式，同时修正 `l10r` 到 8 位 RGB 的转换及 DPU 缩放复制时的行跨度和取样位置。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-framebuffer-yuv-composite.py)用 10 位红色值 512 复现旧版把纯红记录为黑色，另一个带行尾填充的样本会读到填充值。修正后两条路径均得到 `128,0,0`。

K90 上再次从通知中心长按，263 帧均为 `direct=1 fmt=0x42475241`。全部匹配锁存，单层录制直接读取 BGRA 源表面。交换 1014 的下区 39,168 个点均有非零值。交换 1015～1276 连续 262 帧的下区 RGB 最大值均为 0，首末锁存观测相隔 2.571 秒。表面 2、1、14 分别出现 88、87、87 次。

切换器就绪记录位于 1131 与 1132 两次锁存之间，间隔 8,368 µs。两次下区均为黑色。见本地 `docs/analysis/local/w9-fmt/` 的 `tl.log` 第 951～966 行、`editor.log` 第 8～9 行、`counts.json` 和 `query.json`。上滑后返回主屏，系统进程未重启。

本轮确认送显前的源表面采样已经为黑，排除旧镜像、缩放复制及 10 位颜色误读对本次记录的影响。下一步需核实远程卡片本身是否绘出内容，以及宿主合成时是否被遮挡。首两帧的锁存观测相隔约 448 ms，无法精确标定开始变黑的时刻。

### 10.11 远程上下文与宿主可见性（W10-1）

[宿主状态查询](../../hackios-xnu-userland/userland/src/inject/inject_sb26_layers_extra.inc)仅在确认切换器归属且为普通显示路径时，查找容器内唯一的 `CALayerHost`。在进程内比较该宿主的上下文与场景层提供的上下文，只记录是否存在、是否相同和几何状态。模型层与展示层分别沿各自祖先检查，缺失信息记为 −1。

本地 `docs/analysis/local/w10-plane/editor.log` 第 8～10 行显示场景就绪、上下文一致，两棵树中宿主面积为正，均未完全透明、隐藏或裁掉。`counts.json` 的 305 帧均为 BGRA 单层直出，前两帧下区有非零值，后 303 帧全黑。查询位于交换 4237 和 4238 的锁存记录之间，两次观测相隔 8,061 µs。

再次进入编辑器，画面稳定后触发一次现有的单帧渲染检查。`audit.json` 中三个进程均收到通知。`audit-following.json` 表明首次受检提交出现在退出手势之后，不能用这些提交推断进入时的渲染。宿主几何检查尚未覆盖其他视图的遮挡及远程卡片绘制结果。

### 10.12 切换器窗口和卡片内容（W10-3）

`docs/analysis/local/w10-glass/editor.log` 第 1 行来自 PosterBoard，早于 SpringBoard 的 `hosts begin`。确认归属的切换器窗口可见，共有 3 张卡片，2 张在可见区域。该次记录出现在交换 655 和 656 的锁存之间，两帧下区均黑。`counts.json` 的 292 帧均为 BGRA 单层直出，只有首帧下区含非零像素。稍后宿主仍报告上下文一致，日志中没有下一次锁存，无法将这一行精确匹配到单独一帧。

卡片内三项状态均为 −1。宿主对照显示，Swift 私有对象即使能按字段名查到，Objective-C 类型编码仍可能为空，不能从 −1 推断视图不存在。后续改按已挂载子层分类，记录中心卡片内图像视图、实时图层及可见内容引用数量。`centerBacked` 只表示几何范围包含窗口中心且有内容对象，仍需另查实际显示结果。

### 10.13 中心卡片与宿主同窗检查（W11）

W11 保持 W10-3 的内核与启动参数，仅替换匿名图层统计。`docs/analysis/local/w11-cards/editor.log` 和 `tl.log` 中，窗口包含 3 张卡片，2 张位于可见区域。中心卡片有 4 个图像视图，其中 2 个可见，1 个可见视图具有内容引用。11 个实时图层或宿主中有 2 个可见。覆盖窗口中心的可见层中有 1 个带内容引用。遍历没有截断。

卡片记录位于交换 964 与 965 的锁存之间，宿主记录位于 1018 与 1019 之间，两组对应帧均为黑色。远程上下文仍然匹配。未发现后绘制的全屏纯黑兄弟层或覆盖卡片的纯色叶层。检查范围限于现有图层树中的常规绘制顺序和可判断的属性。`counts.json` 记录的 299 帧均为 BGRA 单层直出，首帧后 298 帧的下区采样值全为零。

`audit.json` 中，长按前请求的单次渲染检查捕获了手势开始后的一次 1122×444 提交，含两份颜色附件和一条全黑警告。它只能说明该次局部绘制的状态。仍需确定卡片引用的内容实际绘制结果，以及窗口服务器在全屏合成时是否使用这些内容。

### 10.14 黑帧期间的绘制计划与原版驱动恢复（W11-2）

**下区持续为黑时，窗口服务器仍在提交带纹理的绘制。** 本地 `docs/analysis/local/w11-plan/` 下的 `counts.json` 与 `tl.log` 按录制索引和时间戳逐帧复核，476 帧全部匹配单层 BGRA 直出和 `CTL_FLUSH`。144×313 的采样从第 41 行起有 39,168 个点。交换 1515～1518 的下区每帧均有 39,168 个非零点，1519～1990 连续 472 帧的下区 RGB 最大值均为 0。三张表面 14、1、2 各出现 158、157、157 次，首末黑帧的锁存观测相隔 4,910,455 µs。

`tl.log` 第 599～613 行记录长按始于 189,475,051 µs，上一张有内容的表面在 189,875,529 µs 观测到锁存，首张黑帧在 190,157,959 µs 观测到锁存。两次观测相隔 282,430 µs，无法精确标定变黑时刻。提交 `c1526` 和 `c1527` 的统计都早于交换 1519 的录制，`c1528` 则晚于交换 1520 的录制。提交序号仅在进程内有效，日志没有把提交和交换一一关联的标识。

临时驱动收到请求后，每进程最多统计 4 秒或 480 次提交。`window_plan` 在逐项执行前读取命令列表，筛选带 IOSurface、宽至少 1,000 且高至少 2,000 的颜色附件。计数代码见本地 `docs/analysis/local/w11-build-review/` 的 `annibalemetal_diag.inc` 第 1105～1122 行和 `annibalemetal_commandbuffer_submit.inc` 第 79～129、559～561 行。

`targets` 按附件出现次数累加，同一张纹理可重复计数。`rgb` 统计允许写入至少一个 RGB 通道的绘制，`tex` 统计顶点或片元阶段显式绑定了纹理的绘制。`full` 只看裁剪矩形，不能据此判断实际覆盖面积。`plan.log` 中 `backboardd` 有 269 次提交，SpringBoard 只有启动统计的记录，未见 PosterBoard 启动统计，无法判断它在这段时间是否提交了卡片。

| `plan.log` 中的 `backboardd` 提交 | 绘制计划 | 同一时间范围的录制 |
|---|---|---|
| `c1527`～`c1554`，28 次 | 每次均有两笔绘制指向同一目标，均允许写 RGB，均无显式纹理绑定 | 交换 1519～1546，28 帧下区全黑 |
| `c1555`～`c1788`，234 次 | 每次均有输入纹理的宽、高分别达到目标的一半以上 | 交换 1548～1767，220 帧下区全黑 |
| 其中 `c1621`～`c1788`，168 次 | 每次命中 74 次绘制，其中 55 次允许写 RGB，72 次绑定纹理。34 次裁剪范围覆盖全屏，40 次局部裁剪 | 交换 1601～1767，167 帧下区全黑 |

表中每段取首末提交的时间为界，因此交换 1547 落在两段之间。第 2 段持续 2,192,813 µs，所有命中附件均未标记为丢弃，未记录显式颜色清除、空裁剪或多重采样解析目标。最后一条计划只覆盖到第 249 个黑帧附近，之后 223 帧没有同期计划。

`control/plan.log` 另有 151 次 `backboardd` 提交，其中 147 次命中大尺寸附件，145 次有显式纹理绑定。按面积最大的输入纹理统计，黑屏轮 268 次命中大尺寸附件的提交里有 221 次为 1206×2630，对照轮为 0 次。两轮目标均为 1206×2622。输入尺寸不同可能来自不同绘制内容，尚未确认其来源、用途或有效采样范围。对照只比较提交结构。

**可检验的渲染契约。** 现有计数没有记录片元是否通过模板测试、采样到的输入是否已更新，或卡片最终由哪次绘制写入。优先用合成内容分别检验以下两项，每次只改一个条件。

1. **模板与颜色写入。** 在同一渲染通道中，第一笔关闭颜色写入、只在中心矩形写入模板值 1，第二笔在黑底上绘制亮色矩形。固定几何和裁剪，只将模板比较从始终通过改成等于 1。中心区应保持亮色。若只有后者变黑，再检查[模板参考值与实际裁剪范围](../../hackios-xnu-kernel/tools/mesa/air/air_metal_render_draw.inc)。[编码器](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_renderencoder.inc)已为独立模板附件安排必要的载入和存储。W11-2 的 269 次 `backboardd` 提交均为 `b=0`，未见这类显式复制，尚无依据判断模板值在渲染通道之间丢失。
2. **共享表面的写后读取。** [纹理导入](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_texture.inc)的复制路径按表面、平面、格式、尺寸和通道映射复用纹理。[提交前刷新](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_commandbuffer_submit.inc)和[完成后写回](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_completion.inc)发生在命令缓冲区两端。用同一份初始为黑的合成 IOSurface，先写入中性灰，再在同一命令缓冲区的下一遍读取。仅改变读取视图的红蓝通道映射，中心灰度应相同。若第二个视图仍读到旧黑色，再查不同视图共享写入的时机。现有 `io`、`big` 和 `max` 各自汇总，无法确认它们指向同一张纹理。

**恢复核对。** 两版构建清单 `w11-cards-manifest.json` 与 `w11-plan-manifest.json` 中，AIR 的 SHA-256 前缀均为 `04750e46e432c3a3`，驱动分别为 `b4a07e56e714e6c8` 和 `91edcb31b96f6b77`。`docs/progress/evidence/k90auto/reuse-w11-restore/manifest.json` 的 `pack` 与前者一致，根盘为 `be222e020d3ba852`，内核为 `a3a10ba3af52940c`，复用载荷为 `db4d2870135cec7d`。这些摘要来自构建清单。

恢复轮 `run/s012.log` 第 4474 行记录首帧为开机后 29.381 秒。`render-report.txt` 合并 1,511,027 字节，合并缺口为 0，未报告受监测进程重启或 GPU 停止、故障。此轮核实原版驱动载荷和启动状态，编辑器黑屏仍待原场景验收。

### 10.15 共享表面视图复用与模板契约核对（2026-12-28）

对照 §10.14 的两项可检验渲染契约，逐行核查了驱动侧 [annibalemetal_texture.inc](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_texture.inc) 与 [annibalemetal_renderencoder.inc](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_renderencoder.inc)，并交叉核对 `hackios-xnu-userland/tools/mesa/air/`。

**共享表面复制路径的跨视图断链。** `rw_surface_through_copy` 原先以 `IOSurfaceRef` 指针、精确像素格式与四通道 swizzle 拼键。若同一命令缓冲区内，第一遍经复制路径写入某 IOSurface（如行距非 64 字节对齐、客户端内存表面，或 64 字节对齐但带 `ShaderWrite` 需 128 字节行对齐的 `RGBA16Float`），第二遍以不同通道映射（如红蓝互换或 `RGB1`）、兼容 sRGB 格式（`80`/`81`）或 `IOSurfaceLookup` 返回的新句柄读取同一表面，缓存查找会未命中：窄 `usage` 请求会落回 `ann_texture_for_surface` 直接导入未写回的底层 IOSurface；即便两侧均走复制路径，也会各建独立 `AnnibaleMetalBuffer`，在默认 `gpu_coherent=1` 下 `rwa_buffer_from_memory` 不设 `mirror`，导致同提交内读到旧全黑内容。

**驱动侧修复。** `rw_surface_through_copy` 改为按 `(device, IOSurfaceID 或本地指针, plane, 规范线性格式, WxH)` 维护一份恒等 swizzle 的规范纹理（支持着色器写入的线性格式默认启用 `ShaderWrite`），不同通道映射或 sRGB 请求直接经 `annibaleViewWithPixelFormat:levels:slices:type:swizzle:` 返回共享底层 `rwa_texture` 的视图。

升级 `usage` 时复用既有 `AnnibaleMetalBuffer`，并在调用 `texture_view` 前释放 `shared_lock`。同步修正 [annibalemetal_renderencoder.inc](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_renderencoder.inc) 第 214 行，改用 `rw_same_texture(ztex, stex)` 判断同一合并深度模板资源的双视图绑定。

**验证与待办。** 宿主与探针验证结果如下：

- [test-wrapped-surface.py](../../hackios-xnu-kernel/tools/tests/test-wrapped-surface.py) 新增红蓝互换视图、同提交未写回前可见性、`IOSurfaceLookup` 二次句柄及 `BGRA8Unorm`/`BGRA8Unorm_sRGB`+`RGB1` 视图共享检查（40/40 通过），Metal 宿主测试集 24/24 通过。
- [metal-contracts-probe.m](../../hackios-xnu-kernel/tools/tests/metal-contracts-probe.m) 新增 `stencil-mask-color` 与 `iosurface-swizzle-alias` 两项合成契约自测，已在 macOS 原生 Metal GPU 实跑通过，并通过 iPhoneOS `arm64e` `-Wall -Wextra -Werror` 语法检查。
- 只读核查 AIR 侧发现的两处缺口（单方面 `Stencil8`/`Depth32Float` 升格 `Z32_FLOAT_S8X24_UINT` 后未按管线格式屏蔽缺失方面测试，以及 `buffer_textures_alias` 在 `gpu_coherent=1` 无 `mirror` 缓冲上的别名判别）已同步对应子模块侧跟进。
- 真机 K90 上运行更新后的契约探针与锁屏编辑器原场景复测仍待下一轮构建打包。

### 10.16 锁屏编辑器黑屏根因定位与 PosterBoard LaunchAngel 迁移（2026-12-28）

**图层树对照与真机复现。** 对比常规锁屏基线与长按进入锁屏编辑器后的 SpringBoard 全量图层树，确认根合成窗口 `SBRootSceneWindow` 在进入编辑器后新增了一个全屏纯黑 `_UIScenePresentationView`（`402×874`、`a=1.00`、`bg=000000ff`、无子层），位于 `com.apple.springboard` 之后、`SystemAperture` 之前。

在 [inject_sb26_layers_extra.inc](../../hackios-xnu-userland/userland/src/inject/inject_sb26_layers_extra.inc) 补充 `_UIScenePresentationView` 诊断后，K90 真机实测输出该遮挡层归属：`presenter=_UIScenePresenter[SBRootSceneWindow-SBMainDisplayRootWindowScenePresentationBinder-...]`、`pActive=1`、`pHosting=0`、`sceneID=sceneID:com.apple.PosterBoard-...`、`level=1050`、`proc=<FBProcess; osservice<com.apple.PosterBoard>:34>`。

其呈现上下文携带 `BGColorWhileHosting = UIExtendedGrayColorSpace 0 1`。真实编辑器视图（`SBPriorityDeviceApplicationSceneViewController`，`pHosting=1`）位于 `SBRootSceneWindow` 下层的 `SBCoverSheetWindow` 内，被该重复呈现视图整体遮盖。

**23G90 共享缓存反汇编因果链。** 逐段核查 23G90 `RunningBoardServices`、`RunningBoard`、`FrontBoard` 与 `SpringBoard`，完整定位出根因：

- **打包登记键错位**：23G90 原版根盘中，`com.apple.PosterBoard.plist` 是 `EXTRA_JOBS` 里唯一位于 `System/Library/LaunchAngels/` 的任务。[package.py](../../tools/k90auto/package.py) 曾将 `EXTRA_JOBS` 统一写入 `xpc/launchd.plist` 的 `/System/Library/LaunchDaemons/` 键，并在 `cache_key()` 中排除了 `EXTRA_JOBS`。
- **RunningBoard 身份降级**：`launchd` 按 `/System/Library/LaunchAngels/` 键前缀区分 LaunchAngel 与 LaunchDaemon。`RBLaunchdProperties -_configureDaemonOrAngelWithProperties:path:isAngel:`（`0x26ce65a08`）将非 Angel 任务标为守护进程，使 `RBSOSServiceProcessIdentity` 的 `_type` 落为 `2`（见 `0x18f0119f8`；Angel 为 `3`，见 `0x18f024728`）。
- **FrontBoard 进程类降级**：`-[RBSOSServiceProcessIdentity treatedAsAnAppByFrontBoard:]`（`0x18f024948`）对 `_type == 2` 返回 `NO`、对 `_type == 3` 返回 `YES`。`FrontBoard`（`0x1aa76b284`）据此把 `PosterBoard` 实例化为普通 `FBProcess`（`isApplicationProcess == NO`），缺少 `FBApplicationProcess` 类型。
- **SpringBoard 根窗口误托管**：`-[SBMainDisplaySceneManager _shouldAutoHostScene:]`（`0x224271e94`）对 `isApplicationProcess == YES` 的进程仅自动托管当前进程，对普通 `FBProcess` 返回 `YES`。`-[SBSceneManager _addScene:]`（`0x22427192c`）因此把 `PosterBoard` 场景加入 `SBMainDisplayRootWindowScenePresentationBinder`；同时 `SBDeviceApplicationSceneHandle`（`0x2242731e8`）将该场景共享默认上下文的 `backgroundColorWhileHosting` 设为纯黑，导致整屏呈黑。

**原生修复与验证。** 修改 [package.py](../../tools/k90auto/package.py) 使 `cache_key()` 统一按原版 `LaunchAngels/` 目录判定，`add_extra_jobs()` 与打包校验改用 `cache_key(name)`，将 `com.apple.PosterBoard.plist` 迁回 `/System/Library/LaunchAngels/com.apple.PosterBoard.plist`。

同步在 [com.apple.PosterBoard.plist](../../tools/k90auto/jobs/com.apple.PosterBoard.plist) 补齐原版 `_AdditionalProperties.RunningBoard`（`Managed=true`、`Reported=true`），满足 `RBLaunchdProperties`（`0x26ce65c50`）对显式 Angel 的管理声明要求。[test-package-variants.py](../../tools/k90auto/tests/test-package-variants.py) 覆盖 `cache_key()`、`add_env()` 与 `add_extra_jobs()` 的 `LaunchAngels` 键校验；真机 K90 锁屏编辑器画面复测待下一轮打包验证。
