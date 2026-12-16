# G41：从相册选照片设为墙纸时编辑器反复重启（2026-12-15）

## 1. 现象与范围

从相册选一张照片设为墙纸，编辑界面转圈几秒后墙纸选择器重新加载，照片始终进不了编辑界面。设备运行 iOS 26.6.2（23G90），内核 `12377-g40a`，用户态 `51595b4`。

- 21:59:57～22:01:35 之间，照片墙纸扩展 `PhotosPosterProvider` 产生 8 份崩溃报告，每次在启动后 4～37 秒内崩溃，PosterBoard 随即重新拉起扩展。
- 取回分析的 5 份中，第一份的崩溃线程是 `NUJobQueue.Interactive_Prepare.run`，`EXC_BAD_ACCESS` 写地址 0，位置为 `CIKernelReflection::consolidate`。调用链为 `_PIParallaxColorAnalysisJob prepare` → `PIIPTHueChromaFilter hueChromaKernels` → `+[CIKernel kernelsWithString:]`。
- 另外 4 份的触发线程没有栈帧，崩溃时机相同，按同一原因处理。
- 任何 CIKL 内核都会触发，与相册无关：独立探针用 PhotoImaging 的同一段 CIKL 源码调用 `+[CIKernel kernelsWithString:]`，进程以 SIGSEGV 退出。

## 2. 根因

CoreImage 把 CIKL 内核编译成 `[[stitchable]]` Metal 函数，再读函数的参数反射；这份反射在本机为空，CoreImage 写空数组时崩溃。各环节的地址取自 23G90 共享缓存。

1. `+[CIKernel kernelsWithString:andCIKernelLibrary:messageLog:]`（CoreImage `0x19e01f33c`）在 Metal DAG 路径下用 `+[CIKernelLibrary libraryWithSource:error:]` 把生成的 Metal 源码交给 `-newLibraryWithSource:options:error:`，得到的函数类型为 5（`MTLFunctionTypeVisible`）。
2. `0x19e01b780` 逐个读取函数的 `returnType` 与 `arguments`，生成一份参数描述；`0x19e01a9b8` 从 CIKL 自身的解析结果生成另一份。
3. `CIKernelReflection::consolidate`（`0x19e01d09c`）先复制 Metal 那份的类型数组，再按 CIKL 那份的长度逐项写入。Metal 那份为空时，第一次写入就落在地址 0。
4. 类型为 5 的函数，其 `-[_MTLFunctionInternal arguments]` 由 `-initializeStitchableFunctionMetadata`（Metal `0x186245788`）填写。该方法在函数的 `_functionQueue` 上调用 `[[device compiler] reflectionWithFunction:options:0x20000000 sync:YES completionHandler:]`，即只取反射的后端编译。
5. `-compiler` 由 GPU 驱动提供。`_MTLDevice` 自身的实现返回 nil（`0x1861fb994`），AGX 驱动用 `AGXCompilerCore` 插件和 GPU 目标数据创建 `MTLCompiler`。本机驱动没有 compiler，这条消息发给 nil，回调不执行，`arguments` 和 `returnType` 都是 nil。

真机探针的读数：`[device compiler]` 为 nil；同一源码里 `[[stitchable]]` 函数和普通 kernel 函数的 `arguments`、`returnType` 均为 nil。

## 3. 修复

函数自带的 AIR 模块已经有这份反射需要的信息。`!air.visible` 的 `air.stitching_info` 依次列出返回值的 stitching type（void 函数为 null）和每个参数的 `air.stitching_argument`，类型描述的写法见 `air_function_reflection.c` 文件头，覆盖标量、向量、矩阵、数组、结构体、指针与引用、sampler，以及各类 texture 和 depth。

- 用户态 AIR 前端新增 `air_function_reflection.c`，导出 `rwa_function_get_reflection()` 与 `rwa_function_reflection_destroy()`，输出沿用管线反射的 `rwa_reflection_type`。
- 驱动新增 `annibalemetal_function_reflection.inc`，替换 `-[_MTLFunctionInternal initializeStitchableFunctionMetadata]`。替换后的方法同样在 `_functionQueue` 上执行并设置同一个标志，按 Metal 读取函数公开元数据的方式（`readFunctionPublicOrPrivateMetadata`，`0x1860f6c80`）为每个参数构造 binding type 为 18 的 `MTLBindingInternal`，再通过 `setArguments:`、`setReturnType:` 写回。
- 结构体保留 Metal 类型名。CoreImage 靠 `coreimage::Sampler`、`coreimage::Destination` 等名字识别自己的参数种类（`0x19e01b780` 中的字符串比较）。

被替换的实现在本机不会填写任何内容，替换不影响其他函数类型，替换方式与 `newArgumentEncoderWithBufferIndex:` 的处理一致（`annibalemetal_compute_argencoder.inc`）。

## 4. 验证

- 宿主：`hackios-xnu-userland/tools/tests/test-air-function-reflection.py` 用 Xcode 编译覆盖全部类型种类的 stitchable 函数和一个 void 函数，36 项全部匹配。
- 真机探针（同一次开机，仅探针进程通过 `DYLD_LIBRARY_PATH` 加载新驱动与新 libannibaleair）：
  - `[[stitchable]] float4 probe_mul(float4, float)` 的 `arguments` 为 2 项，`returnType` 为 `MTLDataTypeFloat4`。普通 kernel 函数仍为 nil，与修复前相同。
  - PhotoImaging 的 7 个 IPT 内核经 `+[CIKernel kernelsWithString:]` 全部编译成功，进程正常退出。
  - 纯色 `(0.5, 0.25, 0.75, 1)` 经 `ipt_from_srgb` 在 GPU 上输出 `0.67484 0.16028 -0.25529 1.00000`，与 CPU 计算一致；IPT 往返 sRGB 最大误差 `8e-5`；`ipt_hue_chroma_scale_hue(2, 0.5)` 的色相分量为 `0.82056`。
- 整机轮 `wp2`（内核 `12377-g40a`，`gpu_recover=1`，tour 自动走完桌面 → 照片 → 选第一张 → 分享 → 用作墙纸）：墙纸编辑器打开，`PhotosPosterProvider` 不再崩溃，日志中无 `no arguments`，`CrashReporter` 无新报告。编辑器随后停在「正在准备」，原因是 G43。
- 整机轮 `wp3`（内核 `12377-g43a`，同样的 tour）走完了完整流程：编辑器出图，手动点「添加」「设为墙纸组合」后主屏显示该照片，`CrashReporter` 当天无新报告，内核日志无 SMMU 故障。同一次开机又手动重复两遍选照片到编辑器，均正常。

## 5. 后续问题 G43：内容分析把 GPU 打停

扩展越过内核编译这一步后，继续执行照片内容分析，`wp2` 轮在这一步触发 SMMU 故障。`12377-g40a` 上两次尝试两次命中，换成 `12377-g43a`、`12377-g43b` 后四次尝试均未命中。记录见 [G43 条目](../backlog/graphics.md#1-渲染与资源契约)，排查进行中。

- 分析在 GPU 上跑 Espresso 的卷积网络（`cnnNeuron`、`depthwise_convolution_*`、`TARR_*`、`read_tex2darray_4h_unpacked`）。iPhone 真机把这部分交给神经网络引擎，本机没有该硬件，Espresso 退回 Metal 后端。
- 第 2586 次提交（`pid 310`）写 GPU 地址 `0x1_0f3fa500` 时取不到写权限：`gpu SMMU fault 0x8 ... syndrome 0xe0013`（FSR 位 3 为权限故障，FSYNR0 的 WNR 为 1 表示写）。此后 `adreno8` 关闭提交，SpringBoard 反复重启。
- 该地址所在的页，故障转储时的叶子 PTE 为 `0x80000bf9789f47`：位 7 为 0（AP[2]，可读写）、位 10 为 1（AF）、输出物理地址 `0xbf9789000`。覆盖该地址的是 `pid 310` 在故障前 1 ms 建立的 53248 字节缓冲区，落在 IOVA `0x10f3f1000+0xd000`，故障位于其偏移 38144 处。
- 这块缓冲区由我们自己的用户态驱动分配（`rwa buffer: took 0x145c40000 of 53248 bytes`），不经过 Metal 的只读导入路径。同一 IOVA 上一个占用者是 `pid 39` 的 `0x10f3e0000+0x20000`，4051 ms 前释放。

静态复核与后续两轮的结果如下。

- 按地址失效的编码与 Linux `arm-smmu` 一致：ASID 在 `[63:48]`、VA 右移 12 位在低位；GPU 空间用上下文 0，`TTBR0` 写入的根表物理地址低于 2^36，其 `[63:48]` 同样为 0，两者相符。
- BO 分配器在出错那一页上并没有漏发失效。`adreno8_bo_unmap` 把页面写回失效态并发布 `[address, size)`；`adreno8_bo_release` 要求页面已是失效态才接受；新缓冲区的 `adreno8_bo_commit` 发布 `[0x10f3f1000, 0x10f3ff000)`，14 页，走按地址失效且覆盖出错页。
- `adreno8_bo_release` 有意保留守护页的 TLB 条目（零页、只读），这是设计中唯一一处有意残留的只读翻译；它落在后续缓冲区数据范围内时会被该缓冲区的提交覆盖。
- 本机 SMMU 报 `IDR0.ATOSNS=1`，`ATS1PR`／`ATSR` 不可用，拿不到硬件翻译探针，只读翻译残留无法直接证伪。
- 换内核后的四次尝试都走到了编辑器并出图，同一块 53248 字节缓冲区照常分配，缓冲区回收频率不低于出故障那轮（`wp3` 5.8 秒解映射 361 次，`wp2` 8.7 秒 303 次）。
- `12377-g43a` 在只读导入路径上加过一条串口日志，怀疑它推后了时序；`12377-g43b` 去掉这条日志后 `wp4` 轮仍未复现，这个解释不成立。每页的读写权限记录在 `bo_record`，故障转储中打印。
- 尚未解释的读数：`fsynr1`（`SMMU_CB_FSYNR1`，偏移 `0x6c`）为 3，`syndrome` 的 `[23:16]` 为 14。高通内核把 `FSYNR1` 的低位当作发起传输的 StreamID，但本机启动时全部 SMR 槽位读为 0，驱动只装 stream 0（GPU）与 stream 5（GMU）两条精确匹配路由，且这次故障记在上下文 0 的 FSR、全局 FSR 为 0，所以这两个字段的含义待查。
- 下一步：对照出故障的 `wp1`／`wp2` 与未复现的 `wp3`／`wp4` 两组载荷在内核与用户态上的差异，找出复现条件；复现后再用 `adreno8_tlbiva=0` 把范围失效换成整上下文失效（`TLBIASID`）做单变量对照。
