# mediaanalysisd 人脸模型、Espresso/E5RT 回退与 ANE 门控只读分析

适用版本：iOS 26.6.2（23G90）、iPhone18,3／V57AP。分析日期：2026-11-30。范围：mediaanalysisd 人脸调用链、VisionCore/E5RT 模型加载与编译、传统 Espresso 平台门控、ANE IOKit 契约与 K90 现状。结论全部来自静态反编译、字符串、设备树与 rootfs 文件清点，未触设备。所有地址为共享缓存抽出镜像中的原始地址。

## 1. 核对

1. 主会话在 `Espresso.flat` 原始字节中核对：`Can't run tunneled_ane_op on cpu` 字符串位于文件偏移 `0xdecc62`，`kern.hv_vmm_present` 位于 `0xdd99c0`。与 notes 一致。
2. 主会话清点 rootfs：`anodv5_drop1_8b` 与 `anodv4_drop6_fp16` 各有完整 `.net/.shape/.weights` 加 H18 `.hwx` 与 `.precompilation_info`，`.weights` 位于 `System/Library/Frameworks/Vision.framework/`。与 notes 一致。
3. 主会话在设备树导出中核对：`ane,t8132exclave`、`dart-ane`、`sart-ans`、`ANEExclave` 节点均存在。与 notes 一致。
4. 主会话审阅时补做 IDA 复核：VisionCore mask 分支与 `tunneled_ane_op` CPU launch 一致；mask 判断实为低 3 位等于 4，`supports_platform` 另要求 `hasANE`，第 2、4 节已按反编译写。E5RT factory switch 尾部仍未复核。
5. 主会话核对项目现状：notes 未覆盖项目已有的 `hv_vmm_present` 进程级报告与 macOS 权重绑定部署，第 5、6 节已按源码与批 5 记录写。

复核原文见 `out/ida/ro-2026-11-30/b2-5/review-main.md`。

## 2. 总体结论

1. mediaanalysisd 的人脸链路同时存在两条栈：Vision／VisionCore 请求链，以及 MediaAnalysis 自带的 `VCPCNNModelEspressoV2` E5RT 包装链。`VCPFaceAnalyzer` 的 `_performAnalysis` 先执行一组检测请求，再做逐脸属性与质量处理；入口在 `MediaAnalysis.flat:0x1ccc76094`。
2. VisionCore 模型入口先尝试 `.E5.espresso.bundle` 预编译程序库；找不到且 `allowCompilation` 为真时，从 `.espresso` 模型源即时编译。关键实现是 `VisionCoreE5RTInferenceFunctionDescriptor loadOrCompileProgramLibrary:...`（`VisionCore.flat:0x1e2a1552c`）。
3. E5RT 编译期存在明确的 CPU 回退宽限：compute device mask 先截成低 3 位（`& 7`），结果等于 4（ANE-only）且 `fullyANEResident` 为假时，VisionCore 把 mask 改成 5（ANE+CPU）；mask 为 0 时不设置。实现见 `VisionCore.flat:0x1e2a13ce0`，判断在 `0x1e2a13d6c..0x1e2a13d88`。
4. 该宽限只发生在编译参数生成阶段。E5RT runtime 内存在 `BnnsCpuInferenceOperation::Impl` 与 `MpsGraphInferenceOperation::Impl`，但 precompiled compute operation 创建路径按程序库中的操作类型实例化实现；未发现 ANE 打开失败后把同一 operation 改建为 CPU/GPU 的代码。CPU/GPU 必须在编译产物或编译 mask 中已经出现。
5. 传统 Espresso 栈在虚拟机中主动避开 ANE 平台。`Espresso::hardware::supports_platform`（`0x194ece634`）对 `(unsigned)platform >> 1 == 5003`（平台 10006／10007）的平台族要求 `hasANE` 为真（dispatch_once 块 `0x194ece814` 取值）且 `kern.hv_vmm_present` 为 0（`0x194ece7c0` 读取，sysctl 失败按 0 处理）才返回支持。
6. 相机链的 `tunneled_ane_op` 没有 CPU 实现。`Espresso::tunneled_ane_op_kernel_cpu::__launch`（`Espresso.flat:0x1951eda50`）函数体只有一句抛出 `Can't run tunneled_ane_op on cpu.`。
7. 只伪造 IOKit 服务存在性最多可能通过早期的设备可用判断，无法完成模型加载和执行。ANE 服务伪造只能作为诊断探针。

## 3. 模型资产清单

下表是 iOS rootfs 原样状态，项目补齐权重后的状态见第 5 节。

| 功能 | 模型 | rootfs 资产状态 | 结论 |
|---|---|---|---|
| 人脸矩形检测（新） | `anodv5_drop1_8b` | `.net/.shape/.weights`、H18 `.hwx`、`.precompilation_info` 均存在 | 资产完整，具备 CPU/GPU 编译材料 |
| 人脸矩形检测（旧） | `anodv4_drop6_fp16` | 同上，均存在 | 资产完整 |
| faceprint | `facerec_fp3.1.3b_fa1.3` | `.net/.shape` 与 H18 件存在，`.weights` 缺失 | portable 权重缺口 |
| 轻量 faceprint | `facerec_fa1.3_lightweight_fp16` | 同上 | portable 权重缺口 |
| 新 faceprint 描述符 | `facerec_fp4.0_fa1.4_md2_2_fp16` | VisionCore 字符串引用存在，rootfs 无对应资产 | 资产缺口明确 |
| landmarks flow | `landmarksflow-gwkf986dmy_63053_plus_8dtz95rnyx_quantized` | `.net/.shape`、H18 件存在，`.weights` 缺失 | CPU/GPU 编译缺权重 |
| solo landmarks | `solo_landmarks_s9min6ugm8_opt` | `.net/.shape/.weights`、H18 件均存在 | 少数权重完整的 Vision 人脸相关模型 |
| 人脸语义 | `faceSemantics_v1_15class_quant` | `.net/.shape`、H18 件存在，`.weights` 缺失 | CPU/GPU 编译缺权重 |
| scene/quality | `SCL_v0.3.1_9c7zcipfrc_558001` | 同上 | CPU/GPU 编译缺权重 |
| torso/pet/shotflow/anst | 多个 Vision 模型 | 多数有 `.net/.shape` 和 H18 件，无 `.weights` | 同一资产缺口 |
| MediaAnalysis H18 bundle | `mubb_md7/md8` H18 `.e5` | 存在，7424／8024 字节 | H18 专用，无 portable 替代 |

## 4. 回退条件表

| 场景 | 条件 | 结果 | 置信度 |
|---|---|---|---|
| 传统 Espresso 平台选择 | `hasANE` 为假或 `kern.hv_vmm_present != 0` | ANE 平台族不支持，只能选 CPU/GPU 等平台 | 已确认 |
| VisionCore 编译 mask | `mask & 7 == 4` 且 `fullyANEResident == false` | 改成 5，允许 ANE+CPU | 已确认 |
| VisionCore 编译 mask | `mask & 7 == 4` 且 `fullyANEResident == true` | 保持 4，ANE-only | 已确认 |
| VisionCore ANE 代次 | device type 为 4 且本机 generation 低于 `supportedOnANEFrom` | 直接报错，不编译 | 已确认 |
| 即时编译 portable 模型 | 有 `.net/.shape/.weights`、mask 含 CPU/GPU、算子被 BNNS/MPS 支持 | 可生成 CPU/GPU operation | 推测 |
| 即时编译 portable 模型 | 缺少 `.weights` | 无法构成完整 CPU/GPU 图 | 已确认资产缺口 |
| 已加载 H18/ANE operation | ANE device open/ioctl 失败 | 未找到改建 CPU/GPU 的代码 | 高置信推测 |
| tunneled camera op | 落到 CPU kernel | 无条件抛错 | 已确认 |

## 5. ANE 设备树与 K90 现状

iPhone18,3 设备树包含 `/arm-io/ane`（`compatible = 'ane,t8132exclave'`）、`/arm-io/dart-ane` 与多个 `mapper-ane*`、`/arm-io/sart-ans`、`com.apple.service.ANEExclave` 与 `com.apple.service.ANEExclave_EDK`。Espresso 同时使用 `_ANEDeviceInfo`、`_ANEClient`、`_ANEModel`、`_ANERequest`、`_ANEIOSurfaceObject`、shared events、QoS 和性能统计对象。

K90 没有 Apple ANE，项目内核也不发布 ANE 节点与服务。项目已经走过的 CPU 路线记录在[批 5 记录](../progress/2026-11-25-batch5-ane-fallback.md)：

- 内核补丁 `hackios-xnu-kernel/xnu26/patches/81-bsd%kern%hvg_sysctl.c.patch` 只对 `mediaanalysisd` 把 `kern.hv_vmm_present` 报为 1（启动参数 `ane_vmm_procs` 可替换名单），传统 Espresso 据第 2 节第 5 条改选 CPU 引擎；cameracaptured 等进程仍读到真实值。
- iOS rootfs 缺的 portable 权重取自同版本 macOS x86_64 安装包，24 个条目在开机时绑定挂载（批 5 §7、§11、§15）。
- `mubb_md7/md8` backbone 离线编译为 universal／jit CPU 产物部署，场景 embedding 链在 b5r10 端到端打通（批 5 §19）。
- 人脸检测结果 `ZDETECTEDFACE` 仍为 0。NV12 输入被拒已修复（批 5 §21），剩余条件是能触发重处理的新导入资产通道，待办见 S11。

## 6. 可行路径排序

### 6.1 短期：人脸链收尾

有了能触发重处理的导入通道后，先确认 mediaanalysisd 实际选择的 face rectangle revision 与 compute mask，以及 `VCPCNNModelEspressoV2` 初始化传入的 `computeUnits` 是否为 ANE-only。`anodv5_drop1_8b`、`anodv4_drop6_fp16` 和 `solo_landmarks_s9min6ugm8_opt` 在 rootfs 中自带 portable 权重。mask 已含 CPU 仍失败时，下一嫌疑是资产入口优先选中 H18 `.E5.espresso.bundle`，再逐个核对算子覆盖率。

### 6.2 中期：核对权重覆盖面

第 3 节的「缺失」指 iOS rootfs 原样状态，项目已用 macOS 安装包补齐绑定清单内的条目。仍需核对的是 rootfs 完全没有资产的 `facerec_fp4.0_fa1.4_md2_2_fp16`，以及相机链只有 H18／hwx 编译件的模型；后者没有可重新编译的源资产，从 `.hwx` 还原尚无可行依据。

### 6.3 长期：实现真实 ANE exclave/IOKit 契约

最低范围包括 `/arm-io/ane` 节点与 exclave service、DART/IO memory mapper 与 IOSurface 共享内存映射、ANEClient 编译／加载／执行／事件同步 ioctl、QoS 与 power/performance 查询、SART 语义。iPhone18,3 使用 `ane,t8132exclave`，不能按旧 H11 用户态客户端复制。

### 6.4 边界

- `tunneled_ane_op` CPU 回退不可行，CPU launch 直接抛错。
- 前摄人像模式受 Pearl/TrueDepth 外部硬件边界限制，与人脸检测 CPU/GPU 路线无关。
- 无 `.weights` 的模型不能通过修改 compute mask 解决。

## 7. 缺口

1. `Espresso::abstract_engine_factory`、`engine_for_platform`、`set_compatible_fallback_platform` 未完整还原。
2. operation factory switch（`sub_19484BFC4`）尾部未完全反编译；ANE 失败后无跨后端重建是高置信结论，仍缺最后一段反证。
3. `ANEServices.flat` 中 `_ANEDeviceInfo` 与 IOService 匹配逻辑未逐函数分析。内核侧 AppleH16ANEInterface 的 user client 与 selector 表见 [ANE 内核接口](2026-11-30-ro-ane-kernel-interface.md)。
4. Vision 请求 revision 到具体模型的精确映射未完成。
5. `mubb_md7/md8` 的 H18 `.e5` bundle 内部 operation 类型未解析。

## 8. 统计与产物

- notes 在 `out/ida/ro-2026-11-30/b2-5/notes.md`；主会话复核记录在 `out/ida/ro-2026-11-30/b2-5/review-main.md`。
- 主要 IDA 输入：`out/ida/ro-2026-11-30/b2-5/Espresso.flat.i64`、`out/ida/ro-2026-11-30/b2-5/VisionCore.flat.i64`、`out/ida/ro-2026-11-30/b2-5/MediaAnalysis.flat.i64`。
