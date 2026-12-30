# 一加平板 2 Pro macOS 移植（v0.6～v0.15.0）与 TurnipMetal 对 K90 iOS 26 的参考对照（2026-12-24）

当前切换建议见[第 8 节](#8-turnipmetal-100-切换评估2026-12-29)，含独立版 TurnipMetal 1.0.0、AetherMetal 的 iOS 移植和 K90 控制中心长帧复算。

本轮核查 [yzddmr6/onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos) 从早期版本（`v0.6`～`v0.14.1`）到新版 `v0.15.0`（提交 `c5dee36f`，及 `dev` 分支 `742018e5`）的架构演进与驱动源码，重点评估其自研图形栈 TurnipMetal 在 REDMI K90（`annibale`，SM8750）iOS 26.6.2 移植上的参考价值，并系统梳理其余子系统中可借鉴项与无需跟进项。12 月 24 日初版为纯静态源码核查，12 月 25 日已完成候选项的分层吸收与宿主验证，实施结果见第 7 节与[吸收与验证进展](../progress/2026-12-25-erhai-macos-absorption.md)。

## 1. 核对范围与双方基线

| 仓库与阶段 | 核对版本／提交 | 主要关注内容 |
|---|---|---|
| `onepluspad-2pro-macos`（旧版转译期） | `v0.6`～`v0.10.1`（`5c7882b4`）～`v0.14.1` | `metal2vulkan` 转译层教训、AirDrop／WPA3／AWDL、16 路视频硬解、512 GiB GPU VA、ARM64 微架构补丁、UFS 一致性 DMA、软件 `SecureEnclave`、AppleSMC 枚举、`s2idle` 系统休眠 |
| `onepluspad-2pro-macos`（新版原生期） | `v0.15.0`（`c5dee36f`）及 `dev`（`742018e5`） | TurnipMetal（`driver/`、`backend/`、`compiler/`）、Mesa `ir3`／Turnip 19 项精选补丁、`Sm8750Gpu/core/` 单一所有权核心、`A830Governor.h` 调频、共享库缺页重试、无线事件驱动化 |
| K90 iOS 26 基线（本仓） | 截至 2026-12-24 | `AnnibaleMetal` + `libannibaleair`（Gallium `freedreno` + 全局递归锁 `rwa_lock`）+ `AnnibaleGPU`（12 GiB 共享 VA）；已落地零拷贝 DPU 直扫、TE 刷新时钟对齐、memoryless 附件、UFS 50 ms Auto-Hibern8 与一致性 DMA、Wi-Fi L1.2/M2 与芯片级睡眠（见[刷新时钟对齐](2026-12-22-display-clock-and-scroll-power.md)、[息屏待机与芯片睡眠](2026-12-23-soc-sleep-standby.md)） |

需要说明的是，`onepluspad-2pro-macos` 本身也反向引用过 K90 的 5 处硬件实测结论（仅参考硬件事实，未拷贝代码）：`Sm8750ScmLock.h`（SCM 安全调用不可并发重叠）、`A830Regs.h` 与 12 份 GPU 宿主测试（避开 SMMU CB1 防止同步外部中止，及 `A830ProfileAnnibale` 基线）、`Sm8750Power/UPSTREAM`（ADSP EL1 启动顺序与 TCS）、`Sm8750Dpu/UPSTREAM`（访问 MDSS 前检查显示时钟）以及 `Sm8750Audio/UPSTREAM`（软件音量缩放）。

## 2. 总体结论

- **TurnipMetal 对 K90 iOS 26 有明确参考价值，建议分层吸收，不整体照搬。** 最具立刻落地价值的是 Mesa `ir3` 的 8 项通用编译器正确性补丁、内核 GPU 层的单一所有权与按 `IOSurface` 排序模型、512 GiB 大地址空间、单任务 10 秒挂起隔离恢复，以及 `A830Governor.h` 周期无关调频。
- **编译器进程外分离值得做前置调研。** TurnipMetal 将着色器编译放入系统 `MTLCompilerService`，直接复用系统缓存、反射与沙盒隔离；K90 在 [G41](2026-12-15-rca-g41-photo-wallpaper.md) 已确认 23G90 同样存在 `MTLCompilerService` 调用链，若能打通沙盒与信任缓存契约，可一并消除 `rwa_lock` 锁内编译、应用冷启等待与手工修补反射的维护负担。
- **旧版 `v0.6`～`v0.14` 的 `metal2vulkan` + Rust 桥架构明确不借鉴。** 对方在 [TurnipMetal 设计文档](https://github.com/yzddmr6/onepluspad-2pro-macos/blob/c5dee36f/docs/METAL.md) 中已用实测证明四层转译和多份内存账本是花屏、内存泄漏和合成器注销的根源，并于 `v0.15.0` 将其全部删除。
- **非图形侧有 6 块直接对应 K90 现存待办的参考点**：Mesa `ir3` 修复与 GPU 恢复（对应 G37／G43／G33／G30）、蓝牙 HCI 垫片与 A2DP／SCO（对应 P5／P6）、Iris 16 路并发与多参数集／VP9／非对齐零拷贝（对应 M1／M10／M12）、Wi-Fi AWDL 聚合帧与一致性 DMA（对应 P3／P17）、XNU ARM64 微架构与调度补丁（对应 P11／P22）、以及 `s2idle` 系统休眠与 LLCC／DDR 诊断（对应 P9／P23）。
- **K90 已独立完成的功能无需重复跟进**：UFS Auto-Hibern8 与硬件一致 DMA、CoreAnimation memoryless 附件、零拷贝 DPU 直扫与刷新时钟锁相在 K90 上均已实现，只需核对边角细节差异。

## 3. TurnipMetal 与 GPU 栈专题评估

### 3.1 双方图形架构对比

| 维度 | K90 现行架构（`AnnibaleMetal`） | `onepluspad-2pro-macos` `v0.15.0`（TurnipMetal） | 差异影响 |
|---|---|---|---|
| Metal 前端基类 | 继承 `_MTLDevice`、`annibalemetal.m` 等 39 份源码，含 GLVM（OpenGL ES）与 iOS 26 私有 SPI | 继承 `_MTLDevice`，`userland/metal/driver/` 约 7,500 行，面向 macOS 27.3，无 GLVM | K90 不能丢弃已验证的 iOS 26 私有契约与 GLES 路径 |
| 着色器编译位置 | 应用进程内 `dlopen` 加载 `libannibaleair.dylib`，自写 `air2nir.c` 解析位码并调用 `ir3` | `userland/metal/compiler/`（约 3,400 行）作为插件运行在系统 `MTLCompilerService` 内，用上游 LLVM 读 AIR 转 NIR 再调用 `ir3` | 进程外编译可自带系统磁盘缓存、反射、常量特化与崩溃隔离，减少应用初始化耗时 |
| 后端命令录制 | Gallium `freedreno`；全进程共用单个 `pipe_context` 与全局递归互斥锁 `rwa_lock`（`air_metal.c`） | 静态链接 Mesa Turnip 作为库（`userland/metal/backend/` 约 1,500 行），驱动直接调 Turnip 录制命令，仅 19 项 Mesa 补丁 | K90 存在 `rwa_lock` 锁竞争（对应 G29）与 Gallium 状态机冗余；Turnip 后端本身更贴近 Metal 显式模型 |
| 屏障与冲突追踪 | 分散在命令缓冲提交与 Gallium 批次冲洗逻辑中 | 集中由 `Hazards.h`（约 200 行）按作用域跟踪读写并在冲突处插入最小硬件屏障 | 更易审计同步遗漏与多余管线停顿 |
| 内核 GPU 核心与内存所有权 | `AnnibaleGPU`（MSM GEM 风格 ioctl）+ 12 GiB 共享用户地址空间；用户态有延迟释放和 BO 缓存 | `Sm8750Gpu/core/`（约 2,600 行，10 个方法、3 种对象：内存／时间线／队列）；内核唯一决定内存回收；512 GiB 独立 VA（合成器 63.5 GiB、每应用 7 GiB） | 单一所有权直接消除用户态与内核地址生命周期错位，大 VA 消除大块分配碎片（对应 G33／G43） |
| 跨进程同步与挂起恢复 | 按客户端槽位隔离（G30 待真机异常演练）；照片分析 SMMU fault 曾触发整卡关闭提交（G43） | 提交时声明读写的 `IOSurface`，内核按表面追踪最后写入并排序；单任务 10 秒超时仅杀故障任务、7 ms 内恢复并重放其余客户端，1 分钟内连续 3 次挂起禁用该进程（合成器豁免） | 直接命中 K90 的 G11、G30 与 G43 痛点 |
| 帧缓冲压缩与调频 | IOSurface 以线性格式导入；按窗末与触摸／WI 策略调频 | 合成器画面直接用 UBWC 压缩供 DPU 读取；`A830Governor.h` 基于实际周期占比与帧预算计算与当前频率无关的目标档位 | UBWC 需核对 K90 Command Mode DPU 扫描支持；周期无关调频可直接参照 |

### 3.2 可直接吸收的 Mesa `ir3` 与 Turnip 补丁

`onepluspad-2pro-macos` 在 `userland/metal/mesa/` 维护了 19 项精简补丁，其中针对 `src/freedreno/ir3/` 与 `src/freedreno/fdl/` 的多项修复独立于 Turnip 前端，可直接对照移植到 K90 的 `hackios-xnu-userland/tools/mesa/`：

| 补丁编号与主题 | 修复的根因 | 对 K90 的对应价值 |
|---|---|---|
| `0012` `ir3_legalize` 特殊寄存器越界 | 跟踪寄存器最后一次使用时用地址／谓词寄存器编号索引定长数组，写穿栈内存 | 通用 `ir3` 内存安全缺陷，建议直接核对 K90 Mesa 版本是否受影响 |
| `0013` `ir3` 编译失败返回错误而非终止进程 | 遇到无法处理的着色器或溢出失败时调用 `abort()`／`exit()`，直接带走宿主进程 | 直接避免复杂应用着色器编译失败导致闪退（与 G45 同类风险） |
| `0014` compute shader 逐线程梯度 | `samgq` 在计算着色器中对四线程共享同一梯度，改走几何阶段独立梯度路径 | 补齐计算着色器带显式／隐式梯度采样的正确性 |
| `0015` 外部内存图像无 padding 的 GMEM blit 越界 | `BLIT` 按 16×4 块搬运，导入外部 `IOSurface` 末尾无 padding 时越界写脏相邻页或触发 SMMU fault | 值得重点核对 K90 的外部 `IOSurface` 导入边界与非对齐尺寸（关联 G37／G43／M5） |
| `0016` 64 位常量基址加偏移 | 超过 1 KiB 的 UBO 偏移仍按双 32 位拆拼 64 位地址 | 消除大常量缓冲寻址截断风险 |
| `0017` 禁止 `nir_opt_if` 重新引入 64 位 phi | `nir_opt_if()` 在 `nir_lower_64bit_phis()` 之后把循环指针的 `pack_64_2x32_split` 合并成 64 位 phi，后端误按 32 位处理丢失高 32 位地址 | **重点排查**：K90 已启用 4 GiB 以上（`0x1_0000_0000`～`0x4_0000_0000`）GPU 指针，循环递增指针一旦触发就会直接访问低 32 位非法地址（关联 G37／G43） |
| `0018` compute 线程 lane 取自硬件 | 非对齐派发边缘工作组存在空洞，由局部索引推算 lane 会导致 shuffle／ballot 读错通道 | 补齐计算着色器 SIMD 通信在非整除网格下的正确性 |
| `0019` `ir3_legalize` 保留循环出口 `(jp)` | `opt_jump()` 跳过仅含跳转的汇合块时丢失 `(jp)`，提前退出循环的 fiber 永不恢复导致 GPU 挂起 | 直接消除 scan／elect 循环触发的 GPU 超时挂起隐患 |
| `v0.12.3` A830 32768 退化三角形规避 | 索引绘制含约 32768 个退化三角形且走 sysmem 渲染时触发 A830 GPU 故障；上游 Linux 默认仅在 Android 路径开启 | K90 使用原厂固件且未置位该硬件位，大型 3D 游戏（王者荣耀、原神）有触发风险，值得核对回移 |

### 3.3 内核 GPU 核心与调频设计

`Sm8750Gpu/core/`（提交 `0af88f3f`）与 `A830Governor.h`（提交 `bbe979e2`）在架构上可按模块逐步引入 `adreno8`／`AnnibaleGPU`，不依赖用户态换掉 `AnnibaleMetal`：

1. **内存单一所有权与按 `IOSurface` 排序**：进程关闭 BO 时由内核记录最后引用它的任务并在完成后回收，用户态去掉地址复用的延迟队列；提交任务时附带读写的 `IOSurface` 列表，内核按表面串行化写后读并让显示／视频编码等待同一事实，取代全局最新 fence 等待。该模型直接对应 K90 在 [G43](2026-12-15-rca-g41-photo-wallpaper.md#5-后续问题-g43内容分析把-gpu-打停) 中观测到的「4 秒前已释放缓冲区地址被复用后触发 SMMU fault 0x8」以及 [G37](2026-12-08-rca-g37-honor-of-kings-rendering.md#71-静态场景随机损坏) 贴图内容异常。
2. **每任务大虚拟地址空间（512 GiB）**：`v0.12.0` 将 WindowServer 地址空间扩至 63.5 GiB、普通应用扩至 7 GiB、单对象上限提至约 4 GiB，仅命令缓冲限制不跨 4 GiB 边界，并把小块显存集中到地址空间顶部。可直接解决 K90 [G33](../backlog/graphics.md#1-渲染与资源契约) 中 12 GiB 共享空间碎片化导致 40 MiB 分配失败的问题。
3. **细粒度单任务 hang 恢复**：仅放弃挂起任务、约 7 ms 重启硬件并重放其他进程排队任务，同时把计算超时上限放宽到 10 秒，连续三次 1 分钟内挂起才禁用该进程（合成器豁免）。可直接对照完善 K90 `G11`／`G30`／`G43` 的故障隔离策略。
4. **周期无关 GPU 调频（`A830Governor.h`）**：只依赖窗口内 GPU 忙碌周期占比和已显示帧相对帧预算的实际消耗周期，两者都不随当前频率变化，避免「帧略晚 → 提频 → 下一帧仍晚 → 再次翻倍锁死 1100 MHz」的自激。对方桌面模型实测轻重绘由 1100 MHz 降至 342 MHz 而保持 120 fps，可直接对照优化 K90 的 [P11／P22](../backlog/platform.md#2-电源与尚未完成的硬件能力) 交互温控与滚动功耗。

### 3.4 进程外 `MTLCompiler` 插件与前端迁移边界

TurnipMetal 通过 `-[AdrenoDevice newCompiler]` 创建系统 `MTLCompiler`，在 `MTLCompilerService` 沙盒中加载仅导出 4 个 C 符号（`MTLCompilerCreate`、`MTLCompilerDelete`、`MTLCompilerBuildRequestWithSerializedBitcode`、`MTLCompilerReleaseReply`）的编译器动态库，并把编译器哈希写入 `cacheUUID` 自动管理缓存失效。

- **在 K90 iOS 26 上的前置核验**：K90 已在 [G41](2026-12-15-rca-g41-photo-wallpaper.md) 证实 23G90 的 `Metal.framework` 同样通过 `-[_MTLDevice compiler]` 请求 `MTLCompilerService` 执行反射与编译，当前因返回 `nil` 才由驱动手工拦截反射并自建 `annibale-nircache`。若在 iOS 26 上接入标准 `MTLCompiler` 插件，需要核实三点：iOS 26 `MTLCompilerService` 的沙盒能否加载系统卷外（或绑定挂载进 `/System/Library/Extensions`）的插件动态库、插件经信任缓存签名后是否通过 XPC 校验、以及 iOS 26 `MTLCompiler` 的 `initWithTargetData:cacheUUID:pluginPath:device:compilerFlags:` 私有签名是否与 macOS 27.3 一致。
- **前端与后端切换的取舍**：不建议直接把 K90 的 `AnnibaleMetal` + Gallium `freedreno` 整体替换成 TurnipMetal。一方面 K90 已围绕 iOS 26 补齐大量特有契约（GLES/GLVM `G40`、IOSurface `yInvert` `G48`、`'l10r'` `S6`、PVRTC、各类 iOS 私有 SPI 与主流手游兼容）；另一方面从 Gallium 切到 Turnip 属于大范围底层重写。更稳妥的节奏是：**先移植 `ir3` 补丁与内核 GPU 核心／调频，再评估接入 `MTLCompilerService` 解耦进程内编译；仅当 `rwa_lock` 单上下文竞争或 UBWC 带宽被实测证实为桌面／游戏主要瓶颈时，再评估是否把后端由 Gallium `freedreno` 迁向 Turnip。**

## 4. 非图形子系统的可借鉴项（旧版与新版汇总）

### 4.1 蓝牙配对、A2DP 与 AirDrop（对应 P5／P6／P17）

`onepluspad-2pro-macos` 的 [ErhaiBtHciShim.h](https://github.com/yzddmr6/onepluspad-2pro-macos/blob/c5dee36f/drivers/soc/bluetooth/ErhaiBtHciShim.h) 与蓝牙提交（`v0.11.0`、`v0.12.0`、`0743ce5f`）直接覆盖 K90 蓝牙当前推进中的高阶能力：

- **HCI 特性位裁剪与 MTU 适配**：针对高通芯片过滤不被固件接受的 LE 特性位（如 bit 40 避免控制器报错、屏蔽未实现的 Erroneous Data Reporting），并将蓝牙 GATT MTU 扩至 512 字节以容纳超过 512 字节的外设 HID 描述符（如蓝牙键盘／触控板）。
- **全 MTU A2DP 保真与语音链路（HFP／SCO）**：垫片层保持完整 L2CAP／ACL 帧不拆断、丢弃未知 H4 指示字节防协议错位；提交 `0743ce5f` 补齐蓝牙耳机语音链路的编解码声明与 HCI 数据通路，可直接对照 K90 [P5](../backlog/platform.md#1-已有实现的验收与连接问题) 尚未验收的 HFP／SCO。
- **BT 5.0 扩展广播与 AirDrop**：`v0.11.0` 在不改动常规数据通路的前提下补全 BT 5.0 扩展广播与扫描，供系统层 AirDrop 发现使用。

### 4.2 视频编解码与多路并发（对应 M1／M10／M12）

`drivers/soc/video/` 在 `v0.11.0`～`v0.15.0` 累积了大量针对 SM8750 Iris VPU 3.5 的生产化修复，与 K90 共用同一硬件块（`0x9c300000+0x800000`）：

- **16 路并发与宏块预算准入（`1d544c9e`、`223a9dfc`）**：统一能力表维护每类编解码的宽高与会话上限，按 Linux `iris` 的宏块×帧率总预算接纳最多 16 路会话并按总负载在 7 档频率间切换，超限时优雅拒绝让系统回退软解。
- **码流兼容与 VP9／AV1 修复（`7d755afc`、`87892727`、`70adfaee`）**：向解码器传递 `avcC`／`hvcC` 中的全部参数集、放宽 HEVC 时域元数据与 `SAR=0` 校验、支持 H.264 POC type 1 与 HEVC 默认显示窗口、支持全范围 `420f`/`xf20`、在建会话时拒绝 4:2:2／4:4:4 防止硬件报错、修复 AV1 分块组与 VP9 不显示帧识别。可直接对照排查 K90 [M12](../backlog/multimedia.md#2-可选择的后续事项) 中 VP9 会话无输出帧与 [M1](../backlog/multimedia.md#1-当前验证) 中第三方视频流损坏问题。
- **单客户端多编码会话与沙盒插件（`a0fef982`、`v0.12.0`）**：允许单个应用同时开启多路硬编，并将解码器封装为系统视频插件供 `VTDecoderXPCService` 沙盒调用，可对照 K90 [M10](../backlog/multimedia.md#2-可选择的后续事项) 推进普通应用的硬件编码注册分发。
- **非对齐尺寸零拷贝显示与 HEIC 网格硬解（`d49f153e`、`2a4e7298`）**：按硬件要求发布对齐的 `IOSurface` 分配，使 854×480、640×480、1600×900 等尺寸解码后直接交给显示层而无需 CPU 拷贝；支持 HEIC 网格分块走 VPU 直接写入调用方画布。

### 4.3 Wi-Fi 吞吐、AWDL 与省电（对应 P3／P17／P23）

虽然对方无线芯片为 WCN7860（K90 为 WCN7850），但二者同属高通 Wi-Fi 7 `ath12k` 家族，协议栈与数据面经验高度相通：

- **AWDL 开启时的聚合帧修复（`c9a186e1`、`a808791d`、`6c2cdadd`、`d39895bb`）**：系统开启 AirDrop（AWDL）期间，聚合 A-MSDU 的后续子帧丢失 `mpdu_start` 元数据会导致下载速率跌至 1 Mbps 以下；修复为沿用首帧地址元数据并在无对端时保持常规接收路径，且 AWDL 关闭时不唤醒处理线程。K90 已默认开启隔空投送（[P17](../backlog/platform.md#2-电源与尚未完成的硬件能力)），值得核查 `ath12k` 是否存在同类降速与空闲唤醒。
- **硬件一致 DMA、校验和卸载与事件驱动（`v0.11.0`、`d98f342d`、`f5787f23`）**：启用硬件一致性缓存映射、批处理收发、TCP／UDP 校验和卸载与 A-MSDU 接收后，对方 5 GHz 单流吞吐由 650 Mbps 提至 919 Mbps（+41%）；同时将关闭 Wi-Fi 时的 50 Hz 轮询和环检查替换为中断／`IOLock` 事件驱动。
- **WPA3-SAE 与 802.11w 受保护管理帧（`v0.11.0`、`v0.12.0`）**：实现 WPA3-SAE（含 H2E）、PMF 与 802.1X 认证，可作为 K90 [P28](../backlog/platform.md#1-已有实现的验收与连接问题)（部分路由器输入密码无法加入网络）核查 PMF 与安全模式时的对照参照。

### 4.4 XNU 微架构、调度与虚拟内存补丁（对应 P11／P22／系统流畅度）

`kernel/patches/xnu-12377.121.6/` 中有若干芯片通用且与 macOS／iOS 无关的 XNU 补丁值得逐项评估合入 K90 `xnu26/patches/`：

| 补丁来源与内容 | 效果与实测数据（对方同 SoC 实测） | K90 现状与评估 |
|---|---|---|
| ARM64 微架构三件套（`v0.11.0`，源自 Snapdragon-Hackintosh）：用户态默认允许 SSBS、普通内存与页表改为 Inner Shareable、`commpage` 如实报告 `FEAT_AES`／`PMULL`／`SHA1`／`SHA256` | 先写后读密集测试 57→7.5 ms；256 MiB 随机访存 125.5→117.7 ns；核间往返 67.6→61.3 ns；第三方加密库启用硬件加速 | K90 当前 `xnu26/patches/` 未见对应补丁；收益直接来自 SM8750 Oryon 核心，风险低、优先级高 |
| 调度器优化（`ad435941`、`v0.12.2`）：合成器线程组标为 UI 关键、修复 clutch 调度器三处计分／老化缺陷、将后台与实用工具优先级任务限制在六核中核簇不占超大核 | 8 线程满载最热核 102→68 °C，整机功耗 16.0→9.0 W，空闲 5.7→4.6 W | K90 已做大核停用（12-22），双簇调度仍在 [P11 设计](../plan/2026-12-20-cpu-cluster-scheduling-design.md) 阶段，可直接吸收其 clutch 修复与线程组放置逻辑 |
| `mach_absolute_time`／`mach_continuous_time` EL0 快速路径（`397ba248`） | 单次调用从约 170 ns 降至约 40 ns | K90 因 [S19](../backlog/system.md#2-可选择的后续事项) 需维持 24 MHz `×5/4` 换算陷入 `SVC`，直接移除陷入会破坏音频时钟；可核查其实现是如何在 19.2 MHz 硬件计数器上提供 24 MHz 用户态快路径，再评估是否适用于 K90 |
| 共享库短暂读盘失败重试（`53f55056`、`07cedfb8`） | 读取 `dyld_shared_cache` 被打断时重试而非直接报错退出应用，同时单次读完 slide 页剩余部分 | 提升系统稳定性与冷启动读取效率，改动面较小 |
| 音频实时工作区间接口（`ce0e012a`）与审计令牌查 persona（`7e146065`） | 补齐 Apple 未开源的实时线程组 start／update／finish 操作 | 可核对 K90 `14-bsd%kern%sys_work_interval.c.patch` 是否已覆盖，改善音频与相机实时线程调度 |
| 加密磁盘交换与压缩池配置（`v0.11.0`） | 硬件 AES 加密交换、恢复交换文件上限与压缩池比例，降低多任务内存抖动 | iOS 内存管理偏重 jetsam，但压缩池参数调整仍可作对照 |

### 4.5 系统休眠（`s2idle`）与芯片休眠诊断（对应 P9／P23）

K90 在 2026-12-23 已实现芯片普通空闲下的 `cxsd` 整片睡眠（平均 0.29 W），但仍有两处未闭合缺口：iOS 原生系统休眠未接入，以及开启内存低功耗（DDR 休眠）后在 Wi-Fi 开启状态下会不定时复位（见[息屏待机与芯片睡眠 §10.14](2026-12-23-soc-sleep-standby.md)）。`onepluspad-2pro-macos` 在以下三处有直接参考价值：

1. **`IOPMrootDomain` `s2idle` 骨架（`0062`、`0064`）**：在无法调用 Gunyah `SYSTEM_SUSPEND` 的约束下，通过绑定内核线程把非引导核停在 PSCI 深度状态、由引导核循环进入目标睡眠状态并轮询唤醒源，唤醒后回退 `mach_absolute_time()` 并经 `clock_wakeup_calendar()` 补偿墙钟，同时提供 `sm8750-sleep-cancel` 供驱动在不可休眠时安全中止。可作为 K90 [P9](../backlog/platform.md#2-电源与尚未完成的硬件能力) 接入 iOS 系统休眠的蓝图。
2. **LLCC `ISLAND1` 早期预留与 SMEM 阻塞诊断（`arm64-observe-s2idle-sleep-blockers-and-reserve-LLCC-ISLAND1.patch`）**：在 `EARLY_BOOT` 启动 ADSP 之前按 Linux `llcc-qcom.c` 预留 `LLCC ISLAND1`（SCID 12），并只读映射 SMEM 解码各子系统 `sleep_stats` 与 `DDR_STATS`（`+0xb8`）差值，用于核对休眠前后究竟是哪个子系统阻断或触发异常。
3. **非保活 BCM 撤票与 MMCX 保留策略（`arm64-withdraw-non-keepalive-BCMs-on-sleep-and-dump-RPMh-TCS.patch`、`arm64-preserve-mmcx-sleep-vote-and-log-ddr-stats.patch`）**：按 Linux `bcm-voter.c` 为非保活 `SLV_BCM` 自动清零 `sleep_val`，并输出完整的 APPS DRV2 SLEEP／WAKE TCS 转储；可供 K90 排查 DDR 休眠复位时对照各 BCM 票值。

### 4.6 安全隔区、SMC 与 USB 主机外设（对应 S8／S33／S34／P26）

- **`AppleSMC` 完整枚举修复（`v0.12.1`）**：修复 `PerfPowerServices` 经 `libSMC` 枚举 SMC 键时因连接类型被拒而陷入死循环占满一核的问题。建议检查 K90 的 `AnnibaleSMC.cpp` 是否已正确应答通用枚举终止条件。
- **软件 `SecureEnclave` 密钥（`v0.15.0`）**：允许应用创建软件保护的 `SecureEnclave` 密钥并明确拒绝要求生物识别／用户到场确认的受保护项，可与 K90 [S33／S34](2026-12-19-s33-passcode-ratchet.md) 的 AKS 引用密钥实现相互印证。
- **USB 主机中断与角色切换（`v0.14.0`、`v0.15.0`）**：将 xHCI 传输完成事件改走接了中断线的 0 号中断器以消除 U 盘／音频外设超时，并在外设同次连接内切换数据角色时恢复主机模式。可作为 K90 [S8](../plan/2026-12-20-native-usb-design.md) 与 [P26 有线 CarPlay](2026-12-14-p26-carplay.md) 进入 Host 阶段的参照。同目录的 `Sm8750Dwc3` 还实现了设备模式、固件接管和冷启动，见[原生 USB 可行性 §5.1](2026-12-25-native-usb-feasibility.md#51-同-soc-的现成参考)。

### 4.7 工程验证与故障诊断体系

- **Metal 协议契约自动校验（`tests/metal/driver_contract.py`）与 201 项真机一致性测试**：直接对照系统协议检查驱动每个必需与可选方法，避免未实现方法静默返回空值；以及用系统卷全量 27,578 个着色器做批量离线编译覆盖率回归。K90 已有宿主测试和 `dsc.py`，引入协议契约扫描与系统着色器批量覆盖回归可提前暴露新应用渲染缺口。
- **看门狗中断卡死核采样（`bbfaf9ea`）与 panic 调用栈落盘（`0956dd10`）**：当某个核心停止响应中断时记录该核正在执行的地址并随重启带出，便于定位难以复现的硬死机与无日志复位。

## 5. K90 已有等价实现或无需跟进项

| 对方项目内容 | 结论与理由 |
|---|---|
| UFS 150 ms Auto-Hibern8 与硬件一致性 DMA（`v0.14.0`） | K90 `annibale_ufshc.c` 已默认启用 `ufs_native_auto_hibern8=2`（50 ms）与 `hc_dma_coherent=true`；仅建议核对 `a1ee0762`（per-bank SMMU ASID 与 S1 冲突检查）及 `UHES`/`UHXS` 错误恢复两处边角细节 |
| CoreAnimation memoryless 临时颜色附件优化（`v0.12.2`） | K90 已在 2026-12-22 按 iPhone 语义实现并消除了整屏 25 MB 冗余读写（见[刷新时钟对齐 §13.2](2026-12-22-display-clock-and-scroll-power.md)） |
| DPU 零拷贝翻转与刷新时钟对齐（`Sm8750Dpu`） | K90 已完成单 DSI Command Mode 零拷贝直扫与 TE 刷新时钟对齐，翻页达 119.5～120.0 fps；对方 `Sm8750Dpu` 面向双 DSI Video Mode（`INTF1+INTF2`），寄存器路径不同 |
| 旧版 `metal2vulkan` + Rust 桥转译层（`v0.6`～`v0.14`） | 性能开销高且结构性引入多份内存账本，已被对方在 `v0.15.0` 淘汰 |
| 板级外设驱动（KTZ8868 背光、NT36536 触控与手写笔、磁吸键盘盖、AW88261 六功放、WCD9390 录音、OPLUS 双 SC8547A 充电） | 与 K90 硬件完全不同（K90 为 DCS 0x51 调光、Goodix SPI 触控、TFA9866/SIA9197x 双扬声器、小米 MCA + SC8585 + BQ27Z561） |
| 引导与装机链（Stage 0、SunUEFI、`UniXNU.efi`、`DarwinBoot`、LVGL 机内安装器、macOS APFS 卷组构建） | 面向 macOS 与平板多系统；K90 已有成熟的 Mu-Silicium + `xnuloader` + 无损缩容部署与 `tools/release/assemble.py` |
| `ErhaiStatus` 状态栏应用与 `erhai-osk` 屏幕键盘 | 面向 macOS 桌面交互，iOS 原生系统自带对应能力 |

## 6. 候选项优先级、决策点与验收要求

下表记录 12 月 24 日确定的优先级与前置条件，以及 12 月 25 日吸收与宿主验证结果（详情见[吸收与验证进展](../progress/2026-12-25-erhai-macos-absorption.md)）：

| 优先级 | 候选项 | 对应 K90 问题 | 动手前的决策与前置检查 | 验收要求 | 实施状态（2026-12-25） |
|---|---|---|---|---|---|
| 高 | Mesa `ir3` 8 项补丁（`0012`～`0019`）与 A830 退化三角形规避 | G37／G43／G45 | 逐条对照 K90 当前 Mesa 26.2.5 源码确认尚未包含的补丁 | 宿主编译与 `ir3` 单元测试通过；王者荣耀／原神长时对局与照片分析无新增崩溃或挂起 | ✅ 真机探针全通过（`0041`～`0049` 均通过 `gpu_erhai_probe`；跳过 Turnip 3D store） |
| 高 | ARM64 微架构补丁（SSBS、Inner Shareable、`FEAT_*`）与共享库读盘重试 | P22／系统流畅度 | 确认在 K90 XNU 12377 4 KiB／16 KiB 配置下无安全边界或兼容冲突 | Geekbench／访存微基准对照、120 Hz 手势回归与长时间多应用稳定性通过 | ✅ 微架构、work interval／persona、EL0 快速路径与 UFS 监控真机全通过；共享库读盘重试 ❌ 不适用 |
| 高 | 内核 GPU 512 GiB VA、单一所有权回收与 `A830Governor` 调频 | G33／G43／G30／P11／P22 | 评估与 `AnnibaleGPU` 现有 `adreno8` 架构的接口切分，避免破坏已有 16 槽隔离 | 宿主覆盖大块分配、挂起隔离与周期无关调频；真机验照片分析无 SMMU fault 0x8、滚动功耗下降且帧率不回退 | ✅ 60 GiB VA、多槽延迟释放与跨槽写后读真机通过；⚠️ B3 恢复收尾待查、B4 对照后维持默认 0；512 GiB 分区与替换 MSM GEM ❌ 跳过 |
| 中 | 蓝牙 HCI 垫片改进（LE 特性裁剪、512 B MTU、SCO 语音链路） | P5／P6 | 对照 23G90 `bluetoothd` 实测需求，避免引入与 WCN7850 冲突的过滤位 | 蓝牙耳机 A2DP + HFP 通话、蓝牙键鼠配对与跨重启重连通过 | ✅ LE bit 40 裁剪真机生效（`le_mask_edits=1`）；SCO 重写 ⚠️ 待通话实测；WBS、512 B MTU 与 BT 5.0 扩展广播 ❌ 跳过 |
| 中 | Iris VPU 多路预算、VP9／AV1／多参数集与非对齐零拷贝 | M1／M10／M12 | 核对 `annibale_iris` 现有会话表与 `VideoToolbox` 插件的并发锁边界 | 多路同时解码（含 Safari 与第三方视频流）、VP9 播放与录屏／相机录像帧率回归通过 | ✅ 真机全项通过（轮次 C 含 AV1 12/12、VP9 18/18、16 路、OPP、3 路硬编）；物理页零拷贝与 HEIC 网格 ❌ 跳过 |
| 中 | Wi-Fi AWDL 聚合帧修复与一致性 DMA | P3／P17 | 确认 WCN7850 `ath12k` 路径与对方 WCN7860 差异，先抓开启 AirDrop 时的真实吞吐基线 | 开启 AirDrop 期间下载速率无骤降、5 GHz 单流吞吐提升且无空载唤醒回归 | ✅ AWDL 无服务唤醒真机通过（`Oerrs=4`、0 离信道 ROC）；聚合帧 ❌ 不适用，一致性 DMA、校验和卸载与 WPA3-SAE ❌ 跳过 |
| 中 | `MTLCompilerService` 进程外编译插件可行性验证 | G29／G41／启动速度 | 先做静态与单点探针验证 iOS 26 沙盒加载路径、信任缓存与私有 API 签名 | 若可行再立项；验收应用冷启动耗时、系统着色器缓存跨重启命中与 `[[stitchable]]` 原生反射 | ❌ 跳过（23G90 契约核查成立，受 Gallium `freedreno` 后端模型限制暂不接入） |
| 中 | `s2idle` 系统休眠骨架与 LLCC／SMEM 阻塞诊断 | P9／P23 | 先用 SMEM／DDR 统计与 BCM 撤票核查完成当前 DDR 休眠复位定因，再接 iOS 原生休眠 | 全部功能启用下连续 10 万次 DDR 休眠不复位，熄屏待机电流进一步贴近原厂 | ✅ SMEM 实时时长与 `rpmh_sleep_tcs` 诊断真机可读；`s2idle` 骨架 ❌ 跳过 |
| 低 | `AppleSMC` 枚举核查、软件 `SecureEnclave` 对照、协议契约自动校验 | S33／S34／工程质量 | 检查 `PerfPowerServices` 在 K90 上是否存在高 CPU 空转后再决定是否改动 | 对应宿主测试入库，系统无新增空转守护进程 | ✅ `AnnibaleSMC` 已有等价实现（`3c7f1352`），协议契约脚本已随集成构建通过 |

## 7. 实施进展（2026-12-25）

2026-12-25 本轮完成全部候选项的逐项核对、代码吸收、独立审阅、集成编译（`12377-erhai-absorb1`～`absorb3` 与 `root.apfs`）与多轮真机专项探针验收；详细文件清单、宿主测试名、实测读数、失败修复记录与跳过根因见[吸收与验证进展](../progress/2026-12-25-erhai-macos-absorption.md)。

- **真机专项通过（图形与编译）**：Mesa `ir3` 补丁 `0041`～`0049`（含 A830 35000 退化三角形与 `17x5` 非对齐线性导入）、GPU 60 GiB VA（8 块 592 MiB 零跨 4 GiB）、多槽延迟 BO 释放（48 轮零故障）与跨槽 `IOSurface` 写后读（`gpu_erhai_probe` 7/7 项 94 ms 通过）；只读 Metal 协议契约脚本 `test-metal-driver-contract.py` 随集成构建通过。
- **真机专项通过（内核与系统）**：ARM64 微架构（SSBS 2M 先写后读 3.22～3.91 ms vs 关闭 7.44～18.17 ms、AES 944～995 MB/s、SHA256 1360～1521 MB/s）、work interval op 6/7/8 与 persona op 10、EL0 24 MHz 快速路径（74.7～83.7 ns/call）、UFS `UHES`／`UHXS` 监控（`ah8_err=0`）与休眠诊断（`subsystem_sleep` `+asleep` 与 `rpmh_sleep_tcs`）。
- **真机专项通过（无线与视频）**：蓝牙 LE bit 40 裁剪（`le_mask_edits=1`）、Wi-Fi AWDL 无服务唤醒抑制（0 离信道 ROC）；Iris 全项真机通过（轮次 C `12377-erhai-absorb3`，含 H.264 POC1、HEVC 10-bit、854x480 `'420f'`、VP9 alt-ref 18/18 与 `no_output`、AV1 12/12 零错、4:2:2 `-12910` 零硬件打开、16 路解码、6 路 VP9、15x1080p60 OPP 与 3 路并发编码）。
- **真机部分验证或待续**：B3 挂起测试在真机证实 10 秒超时归因（`10091–11149 ms`）与 GMU 复位至 `gbif qsb`，已静态定因缺少 GBIF halt 与 GX 掉电复位；B4 `adreno8_governor` 已完成显示侧接入与桌面滑屏对照（`0` 档 110.1 fps / `over_50ms=0` 优于 `1` 档 98.6 fps / `over_50ms=2`），维持默认 0；HFP 通话 SCO 重写待真机通话交互验证。
- **已有等价实现**：`AnnibaleSMC` 枚举终止（`3c7f1352`）、蓝牙 Erroneous Data Reporting 与全 MTU ACL 透传、Wi-Fi AWDL 按需 MO 过滤与中断驱动 `wifi_lpi=3`。
- **跳过或不适用**：`MTLCompilerService` 进程外编译插件（受 Gallium `freedreno` 后端模型限制）、GPU 512 GiB 独立分区与替换 MSM GEM 核心对象模型、共享库 16 KiB 邻页重试、AMP 双簇放置、`s2idle` 骨架、UFS per-bank SMMU ASID、蓝牙 WBS／512 B ATT／BT 5.0 扩展广播、Wi-Fi `mpdu_start` 聚合帧／一致性 DMA／校验和卸载／WPA3-SAE、Iris 内核直连 `IOSurface` SMMU 物理页零拷贝与 HEIC 网格硬解。

## 8. TurnipMetal 1.0.0 切换评估（2026-12-29）

**建议 K90 保留 AnnibaleMetal，优先用 TurnipMetal 的用例验证计算着色器输入和控制中心合成开销。** 若后续需要 Metal 4 或长计算与界面并行运行，再用同一台 K90 对照两套驱动。此次核查涵盖源码、宿主布局检查和已有真机日志复算，未在 K90 上运行 TurnipMetal。

核查版本为 [TurnipMetal v1.0.0](https://github.com/yzddmr6/TurnipMetal/tree/v1.0.0)（`33f30f7`）、[AetherMetal](https://github.com/AristraHane/AetherMetal/tree/78ef592)（`78ef592`）和 K90 iOS 26.6.2（23G90，内核 `daf2267c`、用户态 `5b29b50`）。第 1～7 节保留 12 月 24～25 日的版本和验证范围。

### 8.1 哪些收益适用于 K90

[原文](https://mp.weixin.qq.com/s/7lGMpLTT-SUk1q-76-bJmg)和[上游分版本结果](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/docs/ARCHITECTURE.zh-CN.md)对比的是一加平板 2 Pro 上的 macOS 驱动。`0.14.1` 经 Rust 和 `metal2vulkan` 转译，`0.15.0` 改用 TurnipMetal 时，网页滚动已从 84 升至 115 fps。此后增加了多队列调度和 Metal 4 等能力。三个版本的测试结果不能用来预测 K90 更换驱动后的增幅。

| 一加平板上的测量 | 0.14.1 | 0.15.0 | 1.0.0 |
|---|---:|---:|---:|
| MotionMark 1.3.1，同一脚本 | 1,015 | 3,471 | 3,971 |
| 单次计算提交往返中位数 | 204 µs | 24 µs | 32 µs |

[提交测试](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/bench/Benchmark.mm#L243-L278)连续运行 3,000 次，每次派发 64 个线程，从创建命令缓冲计时到 `waitUntilCompleted` 返回。它只测小任务的端到端延迟。原文的整机功耗还受同期内存调频和外设唤醒改动影响。

K90 与 TurnipMetal 都走 AIR → NIR → ir3，直接生成 Adreno 机器码。K90 用 [Gallium freedreno](../../hackios-xnu-userland/tools/mesa/air/air_metal.c) 录制命令，同一进程内的绘制共用一个上下文和 `rwa_lock`。[硬件管线状态创建](../../hackios-xnu-userland/tools/mesa/air/air_metal_render_create.inc)已单独加锁。TurnipMetal 静态链接 Turnip，改用显式命令录制，交给系统编译服务生成着色器变体。录制、同步和编译各自占用的时间需要分开测量。

上游维护的 [Mesa 补丁序列](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/mesa/series)从平板版 0.15.0 的 19 项增至 1.0.0 的 52 项，涉及 Turnip 内部接口和 ir3。升级 Mesa 仍需逐项适配。macOS 的 358 项一致性用例可作为测试来源，K90 还需覆盖现有的 [iOS 图形行为](2026-12-27-wave5-metal-air-gles-contracts.md)和 [PVRTC 贴图](../../hackios-xnu-userland/tools/mesa/air/air_metal_allocation.inc)。

### 8.2 控制中心第二遍滑动仍有长帧

复算 [12 月 28 日 A、B 两轮](2026-12-27-idroid-reference-review.md#101-air-与界面帧间隔)的第二遍手势。两轮均为 120 Hz、关闭基带，每遍每个场景 6 次手势。用 [hitch.py](../../tools/k90auto/hitch.py) 的 `analyze` 统计手指移动期间的相邻锁存间隔。跨两次及以上刷新计为多拍。两轮控制中心首遍分别记录到 28 和 35 条 `backboardd` 新建渲染管线日志，第二遍均为 0 条。

| 第二遍场景 | 多拍间隔 / 总间隔 | 帧率 | 单拍间隔前 8.33 ms 内的 GPU 执行时间中位数 | 多拍间隔前 8.33 ms 内的 GPU 执行时间中位数 |
|---|---:|---:|---:|---:|
| A 桌面 | 0 / 290 | 120.00 fps | 3.28 ms | 无多拍 |
| B 桌面 | 0 / 288 | 120.00 fps | 3.10 ms | 无多拍 |
| A 控制中心 | 55 / 192 | 90.71 fps | 4.27 ms | 6.47 ms |
| B 控制中心 | 62 / 185 | 87.75 fps | 4.07 ms | 7.21 ms |

原始日志在 `out/graphics-013/live/{a,b}/ui{1,2}/{cc,desktop}/run/s000.log`。按 [GMU 完成记录](../../hackios-xnu-kernel/xnu/files/bsd/dev/adreno8/adreno8_hfi.c)的 `tl: R clock` 将 A、B 的 `sop` 和 `eop` 分别减去 773、772 µs，对齐到系统时钟。只累计各执行区间与锁存后首个 8,333 µs 窗口的交集，截止到下次锁存。各组的观察窗口最长为一拍。

多拍间隔内，GPU 在首拍执行任务的时间更长。日志包含所有进程的提交，缺少 `tl: Q` 的进程归属，无法区分合成器自身工作与其他任务排队的影响。建议分别测首次建管线和重复滑动期间的录制、屏障及每个渲染通道的 GPU 周期。没有新建渲染管线时也会出现多拍间隔。开启基带时每 1.280 秒出现的[射频共存停顿](../plan/2026-12-27-idroid-absorption-plan.md#46-wave-2732-基带ipa-共存边界收口与-launch_boost-p0-竞态修复)应单独统计。

### 8.3 移植边界

- **硬件和内核接口。** K90 的[芯片编号](../../hackios-xnu-kernel/xnu/files/bsd/dev/adreno8/adreno8_gmu.c)与 [TurnipMetal 的 A830 目标](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/shader_abi.h#L14-L22)同为 `0x44050001`。[K90 早期 Turnip 探针](../progress/2026-10-26-gpu-desktop-acceleration.md#6-turnip-探针)已通过复制、计算和三角形读回。该探针使用 [AnnibaleGPU 的 MSM GEM 接口](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleGPU.cpp)。TurnipMetal 另有队列和事件时间线，提交时声明每张 IOSurface 的读写，还需要内核配合管理内存回收和故障恢复。
- **iOS 适配。** [TurnipMetal 移植指南](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/docs/PORTING.zh-CN.md)的同芯片复用条件适用于 macOS。[AetherMetal](https://github.com/AristraHane/AetherMetal/blob/78ef592/README.zh-CN.md)基于平板项目 `0.15.0`，用小米 17 Pro 的 A840 和 iOS 27.2.1 验证。可参照它适配 `backboardd` 和 OpenGL ES。
- **显示同步。** AetherMetal 的[板级代码](https://github.com/AristraHane/AetherMetal/blob/78ef592/ports/xnu-sm8850/README.md)需另行提供。按其[移植说明](https://github.com/AristraHane/AetherMetal/blob/78ef592/docs/PORTING.md)，上报 Apple7 前还需让显示驱动等待并回送共享事件，否则合成器可能一直等不到信号。
- **两份 ABI 有冲突。** [TurnipMetal](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/gpu_abi.h) 的 `GpuOpenType` 为 `0x41330002`，`GpuInfo.flags` 的掩码 `2` 表示硬件光线追踪。[AetherMetal](https://github.com/AristraHane/AetherMetal/blob/78ef592/drivers/soc/gpu/Sm8750Gpu/gpu_abi.h) 使用 `0x4133`，同一位表示稀疏资源。两者的稀疏绑定请求和执行顺序也不同。若立项，建议以同一版本的 A830 编译器、后端和内核协议为准，单独核对 iOS 26 接口。
- **调度和恢复。** K90 已有第 7 节的跨槽同步及延迟释放。[周期调频](../../hackios-xnu-kernel/xnu/files/bsd/dev/adreno8/adreno8_hfi_speed.inc)在常规启动时已默认开启。[抢占和恢复](../../hackios-xnu-kernel/xnu/files/bsd/dev/adreno8/adreno8.c)仍需显式启用，[G30](../backlog/graphics.md#2-显示完成与性能)已验证恢复后新客户端可提交。[上游四环调度](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/kernel/GpuHardware.h)面向长计算与前台并发。验证收益时要同时看前台等待、后台吞吐和故障后其他队列能否继续完成任务。

### 8.4 计算着色器输入与压缩送显

**计算着色器输入。** [23G90 离线语料](2026-12-01-rca-eng08-shader-corpus.md#11-2026-12-28-前端修复与全量-100-ir3-通过复验hackios-xnu-userland96904a3)中，1,910 个模块有 1,587 个完成翻译，这部分全部通过 ir3。SceneKit 和 VFX 各有 17 个计算内核因 `[[stage_in]]` 在[翻译阶段](../../hackios-xnu-userland/tools/mesa/air/air_interface.inc)被拒。[命令编码器](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_compute_argencoder.inc)也未处理输入区域。原文 99.87% 来自 macOS 语料，无法比较两套驱动在 iOS 上的覆盖率。

TurnipMetal 依靠系统服务先把输入转换成缓冲区读取。[编译器](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/compiler/stage_io.cpp#L615-L616)仍会拒绝未经转换的输入。可用 [compute.stage-input](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/tests/conformance/cases/Compute.mm#L541-L615) 核对格式、步长和直接或间接指定的区域，再对照上述 34 个内核的实际管线描述符与输出。[23G90 静态核查](../progress/2026-12-25-erhai-macos-absorption.md#51-f1-mtlcompilerservice-进程外编译插件)已确认服务入口。还需验证插件加载和跨进程缓存。Gallium 会随绘制状态生成着色器变体，接入服务还需核对变体选择和缓存键。

**压缩送显。** 用 v1.0.0 的 [surfacePixels](https://github.com/yzddmr6/TurnipMetal/blob/v1.0.0/SurfacePixels.h#L34-L47) 在宿主编译期检查 K90 的 1206×2622 单平面 BGRA，行距 4,864 字节、偏移 0。即使声明 AGX 压缩，现有 12,763,136 字节仍走线性布局。扩到 12,849,152 字节才容得下 86,016 字节的 UBWC 元数据。未声明压缩时扩大分配也走线性布局。结果与 [K90 的 Mesa 布局测试](2026-12-27-idroid-reference-review.md#91-单层送显与片上渲染)及 `out/graphics-013/ubwc.log` 相符。

[AetherMetal 的 iOS 插件](https://github.com/AristraHane/AetherMetal/blob/78ef592/userland/metal/driver/Plugin.mm#L16-L21)关闭了 Core Animation 的帧缓冲和 IOSurface 压缩。K90 已有 [DPU 直扫](2026-12-22-display-clock-and-scroll-power.md)，启用 UBWC 还要让分配方、GPU 和 DPU 约定布局，并验证截图、录屏与软件合成读到的像素。宿主检查只覆盖布局选择。

### 8.5 改变默认驱动的条件

建议沿用[现有基线方案](2026-12-25-unixnu-nativemetal.md#8-决策选项)，补测上游 `metal-bench` 的小任务、批量录制及管线构建场景。若现用驱动的命令录制或同步持续占用帧预算，或目标应用需要当前缺失的 Metal 功能，再开展 K90 单进程对照。单进程测试也需要匹配的内核接口，不能测出整机合成和功耗变化。

切换前需在同机同版本上交替运行两套完整驱动，固定亮度、温度区间和基带状态，分开报告首次和重复操作。控制中心和网页滚动比较多拍占比、P95 帧间隔及每帧能耗。游戏对照持续帧率和画面正确性。只有目标场景反复获益，且桌面、OpenGL ES、相机与视频、截图录屏和休眠恢复均通过回归，才建议更换默认驱动。
