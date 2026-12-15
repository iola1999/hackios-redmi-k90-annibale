# G40：PiliPlus 播放入口 OpenGL ES context 创建失败（2026-12-14；2026-12-15 归档）

状态：✅ 已修复并归档。PiliPlus 播放入口的 ES3 context 创建失败由两处平台缺口叠加造成：`IOAcceleratorES` 缺少 iOS 26 GLEngine 用于发现 Metal GL renderer 的注册表属性，`AppleMetalGLRenderer` 交给驱动的 GL shader 流和私有渲染状态又没有被完整接收。当前内核、Metal 驱动与 AIR 编译器库已补齐这条链路，原应用路径在 `kernel-12377-g40a-g40p6` 通过播放、暂停、恢复、退出和音频计数验收。

## 1. 原始崩溃链

2026-12-14 的两次复现产生两份独立 `Runner-2026-12-14-*.ips`，异常类型均为 `EXC_BREAKPOINT / SIGTRAP`。栈顶链一致：`media_kit_video` 的 `TextureHW.init` 调用 `EAGLContext initWithAPI:.openGLES3`，返回 `nil` 后继续对 `context` 强解包，在 `0xae48` 的 `brk #0x1` 停止。崩溃发生在 mpv 完成视频输出初始化之前，VideoToolbox 与 Iris 解码链尚未参与。

`media_kit_video` 的源码与该栈一致：`OpenGLESHelpers.swift` 创建 context 后直接写 `context!`。这段代码对系统正常设备成立，因为原生 iOS 可以创建 ES3 context；它暴露的是 K90 当时无法满足系统 OpenGL ES 契约。

## 2. 注册表契约与第一次实验

修复前的最小探针在同一进程里得到三组结果：

- `MTLCreateSystemDefaultDevice()` 能创建 `AnnibaleMetalDevice`，说明 Metal 设备发现链已经可用。
- ES1、ES2、ES3 的 `EAGLContext` 全部返回 `nil`。
- `IOAcceleratorES` 上 `IOGLESBundleName`、`IOGLESMetalBundleName`、`IOGLESDefaultUseMetal` 均不存在，`MetalPluginName` 与 `MetalPluginClassName` 存在。

逆向 `GLEngine` 与 `libGFXShared` 后确认，iOS 26 的 GLES-over-Metal renderer 发现依赖 `IOGLESMetalBundleName`。绕开注册表枚举、直接加载系统自带 `AppleMetalGLRenderer` 时，`gldCreateDevice` 返回 `rc=0`，说明 GLD 插件本身可以启动，第一批失败发生在发现阶段。

内核随后在发布原生 Metal 属性的同一条件下补发 `IOGLESMetalBundleName=AppleMetalGLRenderer`。最小探针在这一步后已经能创建 ES1、ES2、ES3 context。该实验把注册表属性缺失定成一个独立根因；后续黑屏、闪退或渲染异常仍需要继续沿 GLD 与驱动的契约排查。

## 3. GLD 到 Adreno 的缺口

能创建 context 只说明发现链打通。继续验收暴露的第二组问题在 GLD shader 输入与私有渲染状态：

- GLD 给 GLSL shader 的 `bitcodeData` 采用 libGLProgrammability 的流式编码；小端首字为 tag `3`。驱动现在只拦截这种 tag `3` 输入，调用系统 `OpenGLES.framework/libGLVMPlugin.dylib` 的 `oglCodeGenServiceGenerateIR`，再用系统 libLLVM 的 bitcode writer 转成现有 AIR reader 能读的模块。普通 bitcode 原样通过，解码失败按具名原因拒绝建管线。
- 编译库 ABI 结构按追加字段对齐。`rwa_render_shape` 增加 `opengl_mode_enabled`，`rwa_draw` 增加 resolve y-inversion、pass OpenGL mode、point-coordinate y-flip 与 alpha-test reference。两侧静态断言会拦下半重编译的驱动或库组合。
- 管线状态补齐 OpenGL mode、rasterizer discard、logic op、alpha test、point smooth、clip-distance mask、alpha-to-coverage、alpha-to-one、depth/stencil write disable。alpha-test reference 属于每次 draw 的动态状态，驱动按 8 bit 量化后缓存合并状态。
- encoder SPI 补齐 provoking vertex、viewport-transform disable、primitive restart、point-coordinate y-flip、动态 resolve y-inversion、blend colour 与 scissor/viewport 状态。GLD 的 framebuffer blit 会关闭 viewport transform，该模式按 Mesa/NIR 的 window-space position 实现；禁用后顶点坐标按 framebuffer 像素坐标解释，原点在左上角。
- Mesa/AIR 侧按 GL mode 选择深度裁剪空间、clip-distance 来源、 provoking vertex、scissor 变体和 resolve y-inversion。pass flag 开启时 ir3 的 `VARYING_SLOT_PNTC` 替换已与 Metal 方向一致；flag 关闭时在克隆 shader 上再补偿 `y = 1 - y`。
- 同批修复了 AIR 的 bool、bfloat16、FP8、exact `fmod`、workgroup barrier 等编译语义。`air.wg.barrier` 缺少 `uses_control_barrier` 标记曾让 llvmpipe 生成畸形 coroutine module 并在 LLVM 内崩溃；该问题影响宿主验证，也会影响后续 compute shader 的可靠性。

这些改动遵循系统 GLD 的原生调用链。没有为 PiliPlus 单独硬编码分支，也没有用固定色管线或软件回退遮挡渲染错误。

## 4. g40p6 载荷与 GLES 验收

`kernel-12377-g40a-g40p6` 是本轮最终验收轮。载荷身份：

| 对象 | 值 |
| --- | --- |
| 内核 | `hackios-xnu-kernel/out/xnu12377-g40a.bin`，22,118,800 bytes，sha256 `f88c1e3232283089b4151d030fe7339126bdcd134209a06950391bbe57b3e4d7` |
| 根盘 | `root.apfs`，37,072,896 bytes，sha256 `b39c3f95854e7a62ae68fb83a5111f7bb26820363b4b034f20c844ff9df573e6` |
| AIR 编译器库 | sha256 `5ad85e8032687c8131c033d490016ebef6e6b1f122255db39a972fd80cef5478` |
| Metal 驱动 | sha256 `1b4f50d316d0d6adf40f252a01363245eb44a9694848cc8d142348f5b6521869` |
| boot cmdline 相关项 | `metal=1 gpu_log=1 touch_lat=1` |

`gles_render_probe`（pid 362）读数：

- ES3 `EAGLContext` 创建成功，返回非空指针。
- `GL_VENDOR` 为 `Apple Inc.`，`GL_RENDERER` 为 `Adreno 7c+ Gen 3 (chip 0x44050001, Annibale)`，`GL_VERSION` 为 `OpenGL ES 3.0 Metal - 104.1`。
- framebuffer complete 状态为 `0x8cd5`。
- clear/readback、绿色三角形、纹理绘制均返回预期像素，各步 `glGetError=0x0`。
- 单采样 `glBlitFramebuffer` 与 4× MSAA resolve blit 均成功；方向敏感像素 `(8,8)` 与 `(8,56)` 分别在 bottom-left/top-left 读到预期颜色。
- GLD 的 blit 使用 `blitFramebuffer Pipeline`，应用 shader 管线标签为 `com.apple.metal.gl`，两条链都进入同一 Metal 驱动。
- `CVOpenGLESTextureCache`、pixel buffer 与 CV texture 创建均返回 `cvret=0`；结束读取 `glGetError=0x0`。

原始输出保留在 `docs/progress/evidence/k90auto/kernel-12377-g40a-g40p6/run/gles-render-probe.out`。

## 5. Metal 驱动回归

同一轮补跑了 Metal 驱动检查，结果保留在 `metal-drv-drawall.out`、`metalcheck-drawall.out` 与 `metal-drv-depth.out`。

GL renderer 库第一组 16 个 fragment shader 的切片中，12 个完成绘制，0 个在 draw 阶段被拒绝，0 个拿不到管线，4 个因测试工具无法构造 multisample texture 而未绘制。可与 softpipe 对齐的 10 个 shader 在 `(0,0)` 像素位级一致，0 个不明差异；1 个读取 varying/position，受两后端方向差异影响，按既有规则不计入一致或差异。5 个不可比项均给出具名原因，其中 1 个 depth-only shader 不写颜色附件，4 个是 multisample 纹理构造限制。

深度测试顺序符合预期：depth 0.5 先写入，depth 0.75 在 Less 规则下被丢弃，depth 0.25 通过并覆盖，随后 Always 控制在 0.75 写入。读回序列是 `0.5 0.5 0.25 0.75`，说明 compare、write 与 depth buffer 读回在 Adreno 上相互一致。

这组回归的范围有限：只覆盖 GL renderer 库 271 个 fragment shader 中的前 16 个，比较点主要是 `(0,0)`，也没有覆盖全部 multisample 目标。它用于证明回归没有破坏既有 Metal 渲染基线，不能当作全库着色器正确性证明。

## 6. PiliPlus 原路径验收

`com.example.piliplus` 在 g40p6 同一次开机内按原路径测试。测试前已有 7 份旧 `Runner-2026-12-14-*.ips`；播放、暂停、恢复、退出后清单逐名一致，没有新增 `Runner` 崩溃报告。`Runner` 始终保持 pid 389，没有退出后重启。

画面验收结果：

- 视频页打开后进入播放，截图可见连续画面与播放控件。
- 暂停后两张截图均停在 `01:57/19:21`，画面与进度保持一致。
- 恢复后进度推进到 `02:07/19:21`，灵动岛重新显示音频活动指示。
- 返回上一页与回到桌面均正常，线程数在回到桌面后从 27 降到 20，CPU 时间持续累计但没有异常重启。

音频验收来自内核音频计数，不依赖人耳旁听：`annibale-audio` 记录 `56.34 s written at 47986 frames a second, 53.97 s of it sound, peak 20% of full scale`。这证明测试期间有持续非零 PCM 写入扬声器 HAL；没有做听感评价或波形录制。

内核日志中 Runner 的 Metal 提交流水线在播放期间持续前进。最终统计读到 `command buffers: 35328 committed`，`tl` 记录的 completion 错误计数为 0。

解码与输出路径分开核对：

- 21:04 的播放信息显示 `hwdec-current` 为 `no`。
- 21:06 的「音视频设置」截图显示「开启硬解」处于开启状态。
- PiliPlus 源码在该设置开启时填写 media_kit 的 `enableHardwareAcceleration` 与 `hwdec`；media_kit 用前者选择 `TextureHW` 并创建 ES context，用后者设置 mpv 的解码偏好。
- 本轮覆盖原崩溃涉及的 ES context 与 GL 输出路径，VideoToolbox 硬件解码会话仍按多媒体专题验收。

## 7. 验收边界与归档结论

本轮满足登记时的验收目标：PiliPlus 原播放入口不再因 `media_kit_video` 的 `0xae48` 强解包崩溃退出，画面、音频计数、暂停、恢复、退出播放和返回桌面均通过，测试后没有新增 `Runner` 崩溃报告。

仍需保留四条边界：

1. 连续播放证据只覆盖本轮实际操作窗口，未做长时间 soak。
2. Metal drawall 只覆盖 GL renderer 库第一组 16 个 fragment shader，且 multisample texture 构造存在 4 个测试工具限制。
3. 音频结论来自 HAL/内核计数与系统播放指示，没有进行主观听音或录制回放比对。
4. mpv 的 `hwdec-current` 读数为 `no`，本轮没有验收 VideoToolbox 硬件解码会话；该事项沿用多媒体专题的硬件解码验收。

后续若 PiliPlus 或其他 GLES 应用再次崩溃，先按顺序核对：`IOAcceleratorES` 的 `IOGLESMetalBundleName`、进程中 `com.apple.metal.gl` 与 `blitFramebuffer Pipeline` 是否进入 `annibalemetal`、pipeline 创建失败是否给出具名原因、`Runner` 或目标进程是否有新增 `.ips`。G40 本身不再作为开放问题保留；新的症状按具体边界另立问题编号。
