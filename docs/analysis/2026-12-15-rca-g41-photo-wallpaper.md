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

扩展越过内核编译这一步后，继续执行照片内容分析，`wp2` 轮在这一步触发 SMMU 权限故障。根因在 2026-12-22 查明：按地址做的 TLB 失效一直发往错误的地址，见 §5.1。这个缺陷与照片分析无关，任何 GPU 负载都可能触发。

- 分析在 GPU 上跑 Espresso 的卷积网络（`cnnNeuron`、`depthwise_convolution_*`、`TARR_*`、`read_tex2darray_4h_unpacked`）。iPhone 真机把这部分交给神经网络引擎，本机没有该硬件，Espresso 退回 Metal 后端。
- 第 2586 次提交（`pid 310`）写 GPU 地址 `0x1_0f3fa500` 时取不到写权限：`gpu SMMU fault 0x8 ... syndrome 0xe0013`（FSR 位 3 为权限故障，FSYNR0 的 WNR 为 1 表示写）。此后 `adreno8` 关闭提交，SpringBoard 反复重启。
- 该地址所在的页，故障转储时的叶子 PTE 为 `0x80000bf9789f47`：位 7 为 0（AP[2]，可读写）、位 10 为 1（AF）、输出物理地址 `0xbf9789000`。覆盖该地址的是 `pid 310` 在故障前 1 ms 建立的 53248 字节缓冲区，落在 IOVA `0x10f3f1000+0xd000`，故障位于其偏移 38144 处。
- 这块缓冲区由我们自己的用户态驱动分配（`rwa buffer: took 0x145c40000 of 53248 bytes`），不经过 Metal 的只读导入路径。同一 IOVA 上一个占用者是 `pid 39` 的 `0x10f3e0000+0x20000`，4051 ms 前释放。

### 5.1 根因：失效地址的高 32 位被清零

`adreno8_smmu_tlb_invalidate_range()` 用 `va & ~SMMU_GRANULE_MASK` 对齐起止地址。`SMMU_GRANULE` 定义为 `4096u`，取反得到 32 位的 `0xfffff000`，与 64 位地址相与后高 32 位变为 0。外部 GPU 缓冲区全部位于 4 GiB 以上，`0x10fbb0500` 对齐后成了 `0xfbb0000`。

- 影响范围：64 页（256 KiB）及以下的缓冲区，建立和解除映射时都没有真正失效；更大的缓冲区走整上下文失效（`TLBIASID`），不受影响，它们也顺带清掉了大部分残留条目。
- 后果一：同一 IOVA 先后分给不同缓冲区时，GPU 可能沿用旧翻译。旧翻译是只读页（守护页或只读导入）时，写入报权限故障，GPU 停转。
- 后果二：旧翻译指向已释放的物理页时不会报错，GPU 会读写已归还的内存。这可能造成偶发花屏或内存损坏，本次没有直接观测到。
- 引入时间：内核提交 `c7bd8555`（2026-11-15）。
- 修正：两处掩码改为 `~(uint64_t)SMMU_GRANULE_MASK`。`tools/tests/test-adreno8-bo.py` 逐页核对建立与解除映射后失效的地址，并加入「掩码仍为 32 位」的变异用例。

### 5.2 第二次现场（2026-12-22，`perf1222a` 轮）

桌面翻页时触发，出错签名与 `wp2` 相同（`0x8`、`syndrome 0xe0013`）。出错地址 `0x10fbb0500` 属于 `pid 30` 在 2 ms 前建立的可写缓冲区 `0x10fba8000+0x9000`，当时的页表项可读写。

这一页在此前 2.65 秒内没有数据缓冲区使用过，更早一次使用（持续约 10 秒）本来就是可写的。期间能落在这一页上的只读映射只有较小缓冲区末尾的守护页，与 §5.1 的后果一相符。

### 5.3 寄存器解码与残留缺陷审计（2026-12-27）

按 Arm IHI 0062D.c `SMMU_CBn_FSYNR0` 与 Qualcomm Adreno SMMU 故障通道定义，两次现场记录的 `FSR=0x8`、`FSYNR0=0xe0013`、`FSYNR1=0x3` 解码如下：

- `FSR = 0x8`：阶段 1 权限故障（`PF`，位 3）。
- `FSYNR0 = 0xe0013`：`PLVL = 3`（4 KiB 叶子页表项）、`WNR = 1`（写访问）、`PNU = 0`（非特权）、`IND = 0`（数据访问）、`PTWF = 0`（翻译后访问故障）、`S1CBNDX = 0x0e`（位 `[23:16]`）。
- `FSYNR1 = 0x3`：`MID = 0x3`，对应 Adreno `UCHE`（统一二级缓存）管线。

对照 §5.1 修复后的 `adreno8_bo.c`、`adreno8_smmu.c` 与 `AnnibaleGPUSubmit.inc` 做全链路审计，确认并修复了三处残留缺陷：

1. **释放 BO 时未刷出与失效只读守护页（`adreno8_bo.c` `adreno8_bo_release()`）**：`adreno8_bo_unmap()` 只清理并失效 `[address, address + size)`，刻意保留只读守护页 `bo_guard_pte`；此前的 `adreno8_bo_release()` 仅在 CPU 缓存中写 `*guard = 0`，既未刷出到 DRAM 也未执行 `TLBIVA`，导致旧守护页项残留在页表内存与 SMMU TLB。现已在写零后立即调用 `adreno8_space_publish_range(&adreno8_gpu_space, address + size, SMMU_GRANULE)` 完成单页刷出与失效。
2. **未提交预留释放与恢复后残留脏区间（`adreno8_bo.c` `adreno8_bo_release()`、`adreno8_bo_reset_for_recovery()`）**：`adreno8_bo_reserve()` 会将守护页并入 `bo_mapped_low`/`bo_mapped_high`。若 `AnnibaleGPUUserClient::newBuffer()` 在 8192 句柄耗尽或中途映射失败时未提交即释放，或在恢复后遗留旧范围，下一次跨未分配 2 MiB 叶子的 `adreno8_bo_commit()` 会触发 `bo_fail()` 关闭 GPU。现已在释放时收敛未提交范围，并在恢复入口重置 `bo_mapped_low`/`bo_mapped_high`。
3. **关闭回退提交队列跳过在途等待（`AnnibaleGPUSubmit.inc` `submitQueueClose()`）**：此前仅在 `slot >= 2` 时等待 `annibale_gpu_last_for(slot)`，关闭槽位 0 或满槽回退的槽位 1 时直接清空队列记录而不等待 GPU 排空。现改为对所有 `slot >= 0` 执行排空等待，仅对 `slot >= 2` 调用 `annibale_gpu_context_release(slot)`。

宿主验证：`hackios-xnu-kernel/tools/tests/test-adreno8-bo.py` 新增 `RELEASE_SYNC`、`RELEASE_UNCOMMITTED`、`RECOVERY_DIRTY_RESET` 场景及 3 条变异用例；`hackios-xnu-kernel/tools/tests/test-annibale-gpu-submit-close.py` 覆盖槽位 0/1/2+ 排空与释放；真机端若再现 `FSR=0x8`，需附带 `adreno8_tlbiva=0` 对照轮并在故障打印处读取 `UCHE_CLIENT_PF` 以区分具体 UCHE 子客户端。
