# G45：原神在 ir3 编译 `uclz` 时退出（2026-12-18）

适用版本：iOS 26.6.2（23G90），内核 `12377-v033`。第 1～5 节的崩溃分析针对 UUID `c03f2e12-c1fb-30a9-b8e2-7d5025e728cc` 的 `libannibaleair.dylib`，该库只包含 G44 的纹理维度绑定修复；第 6 节的真机验证使用 UUID `85b7535c-2dfe-3c99-9d1a-be6e98003fc9` 的修复库。

## 1. 现象与范围

G44 修复后的首次原神验证中，游戏已经能显示 3D 画面并响应交互。01:52 进程首次退出；02:15 起连续多次启动都在进入画面前立即退出。

五份崩溃报告均为 `EXC_CRASH/SIGABRT`，崩溃线程为 `Yuanshen:ir3q0` 或 `Yuanshen:ir3q1`。崩溃发生在 ir3 着色器变体编译线程，调用栈稳定为：

```text
abort
ir3_context_error +196
emit_alu +7856
emit_block +308
emit_cf_list
ir3_compile_shader_nir +1380
compile_variant +76
create_variant +352
create_initial_variants_async +244
```

进程在编译一个片段着色器变体时主动调用 `abort()`。`ir3_context_error` 会打印当前 NIR，再按本机补丁的行为中止进程，以便保留可诊断现场。

## 2. 崩溃库与符号对应

崩溃报告中的库为 `/annibale/lib/libannibaleair.dylib`，arm64e，UUID `c03f2e12-c1fb-30a9-b8e2-7d5025e728cc`。主机保留的同一份文件为 `hackios-xnu-kernel/out/ios26-resume/bbmetal-device/libannibaleair.dylib`，SHA-256 `538b78a0736ad2f68fb06cba034bde1f8a772057d195345a6ff5a3d045944711`。

在该库中 `_emit_alu` 起点为 `0x42e740`，崩溃帧 `emit_alu+7856` 对应 `0x4305f0`。附近字符串包含 `Unhandled ALU op: %s`；`ir3_compiler_nir.c` 的默认分支用该字符串调用 `ir3_context_error()`。

## 3. 直接复现与确切 opcode

03:09 直接后台执行设备上的 `/private/var/containers/Bundle/Application/5AF0EA38-6B92-4788-B201-32EFCD4921E7/Yuanshen.app/Yuanshen`，进程号为 693。控制台先打印 `air_uuid=c03f2e12-c1fb-30a9-b8e2-7d5025e728cc`，确认仍加载 G44 修复库；随后打印完整 NIR 错误并中止。

关键行如下：

```text
div 32    %285 = f2i32 %576.x
div 32    %286 = uclz %285 Unhandled ALU op: uclz
div 1     %287 = ieq %286, %50 (0xffffffff)
div 32    %496 = isub %51 (0x20), %286
div 32    %290 = bcsel %287, %39 (0x0), %496
```

同一 shader 后面还出现 `%351 = uclz %350`。直接输出把中止点确定为 `nir_op_uclz`；早前按崩溃寄存器 `x5=28` 查 enum 得到 `b32any_fnequal16` 的推断已被这份输出否定。那些寄存器取自 `__pthread_kill` 帧，不能回推 `ir3_context_error` 最初调用时的参数。

AIR 前端在 `hackios-xnu-userland/tools/mesa/air/air_intrinsics.c` 中把 Metal/AIR 的 `clz` intrinsic 映射为 `nir_uclz()`。`ir3_compiler_nir.c` 在 26.2.5 移植树中没有 `nir_op_uclz` 分支，所以该 shader 一到后端发射阶段就中止。

## 4. NIR 与 Adreno 语义

Mesa 26.2.5 的 `nir_opcodes.py` 对 `uclz` 的定义是统计 32 位输入的前导零位数；输入 0 时结果是位宽 32。`uclz` 只有一个输入，输入和输出类型都是 `nir_type_uint32`。

Adreno ir3 已有 `CLZ_B` 指令和 `ir3_CLZ_B*()` 构造器。现有 `nir_op_ufind_msb` 后端序列是：非零输入选择 `31 - clz`，零输入选择原始 `clz` 值。要满足 NIR 对 `ufind_msb(0)` 返回 `-1` 的定义，`CLZ_B(0)` 必须为 `-1`。上游 [MR 44199](https://gitlab.freedesktop.org/mesa/mesa/-/merge_requests/44199) 也说明 `[ui]find_msb_rev` 与 `CLZ.B/CLZ.S` 按多组输入实测一致；这两个 NIR opcode 在输入 0 时同样返回 `-1`。

`SEL_B32` 的条件按零或非零判断，操作数顺序为「条件为真取第一个源，条件为假取第三个源」。现有 `bcsel` 与 `ufind_msb` 代码都按这个顺序使用。

因此 `uclz` 不能直接映射为 `CLZ_B`：输入非零时二者一致，输入 0 时硬件结果是 `-1`，NIR 要求 32。候选实现是：

```text
clz = CLZ_B(src)
dst = SEL_B32(clz, src, 32)
```

这里第二个源 `src` 作为零或非零条件。`src` 非零时取 `clz`，为零时取立即数 32。该实现仍需宿主编译回归和真机数值探针验证。

## 5. 编译器修复与宿主回归

`hackios-xnu-userland/tools/mesa/rebase-26/0037-ir3-uclz.patch` 已在 `emit_alu()` 中实现 `nir_op_uclz`。后端先发射 `CLZ_B`，再用原输入是否非零选择硬件结果或立即数 32。输入为 0 时选择逻辑直接覆盖 `CLZ_B` 的结果，所以该实现对 `CLZ_B(0)` 的硬件取值不作假设。

宿主回归为 `hackios-xnu-userland/tools/mesa/tests/test-ir3-uclz.py` 与 `ir3-uclz.c`。脚本从固定 SHA-256 的 Mesa 26.2.5 发布包重建源码，先运行未补丁版本，再应用 `0037` 补丁复测。03:52 的完整运行结果为：

- 未补丁版本按预期复现 `Unhandled ALU op: uclz`，进程以 `SIGABRT` 退出（返回码 `-6`）。
- 补丁后 varying 输入与 uniform 输入两份最小片段着色器均完成 `ir3_compile_shader_nir()` 和 A830 汇编，`failures=0`。
- varying 反汇编包含 `clz.b r0.y, r0.x` 和 `sel.b32 r0.y, (last)r0.y, r0.x, c0.x`，常量 `c0.x` 为 `0x20`。
- uniform 路径在 preamble 中计算并包含 `clz.b` 与 `(ss)sel.b32`，常量 `c5.x` 为 `0x20`。

宿主测试只验证指令选择、常量上传和 ISA 编码。GPU 上 `uclz(0)` 的实际数值仍需真机探针或游戏 shader 行为复核。

## 6. 构建产物

编译器补丁和宿主回归已完成。Mesa 26.2.5 准备源码已按当前补丁序列重新生成，补丁集 SHA-256 为 `c8bce11589f939ff75963eca5777f454b40a0be563c76c0e257c6d30aab95246`；arm64e 构建树按该源码重建后，`libannibaleair.dylib` 已编译成功。

新库为 `hackios-xnu-kernel/out/ios26-resume/bbmetal-device/libannibaleair.dylib`，14,506,704 字节，SHA-256 `6ea8214fa7caa793b1b3441edf20b2c8d5573469e5a0ba8321bbd06c066ae48a`，UUID `85b7535c-2dfe-3c99-9d1a-be6e98003fc9`。构建记录中的补丁集哈希与准备源码一致，并确认 `_rwa_compute_get_reflection` 仍导出。

对 `direct-console.log` 中触发中止的同一份 shader 做了 opcode 扫描。排除由发射器外层处理的 `load_const`、`phi` 和 `vec2` 后，其余 ALU opcode 在补丁后的 `emit_alu()` 中都有分支；这份 shader 本身预计不会继续命中未处理 opcode。该扫描不覆盖其他 shader。

根盘镜像为 `hackios-xnu-kernel/out/ios26-resume/bbmetal-device/root.apfs`，37,060,608 字节，SHA-256 `a7ab694ae9a1ffb9db27f764bb18a1fc82f625393f3ba85864b0770bb6c63534`；镜像记录确认其中的 AIR 库哈希为 `6ea8214fa7caa793b1b3441edf20b2c8d5573469e5a0ba8321bbd06c066ae48a`。G44 根盘本地保留为同目录 `root.pre-g45.apfs`。

启动载荷模板为 `handoff-12377-v033-g45uclz.bin`，59,180,088 字节，SHA-256 `e9dc57c7bad0cd163acf61981e8c0e392f4dc2d5560ce49e48333909579747c7`。内核沿用 `12377-v033`，启动参数沿用 G44 验证轮的 `gpu_log=1 torch=1`、`cpus=4`、`adreno8_speed=14` 与 v57 身份。`run-auto.py` 写入设备前会填入本次 `boot_epoch`，所以 `run/staged-payload.bin` 的 SHA-256 是 `9bd8a49b961663dc2e2af6fa508388fe1b59f0a7862f52c279b3fb4bd739cb14`。

## 7. 真机验证

2026-12-18 09:22 已按授权把 `kernel-12377-v033-g45uclz` 载荷写入设备并启动。启动解锁用时 22.94 秒；`run/s003.log` 中 backboardd 记录 `air_uuid=85b7535c-2dfe-3c99-9d1a-be6e98003fc9`，与本次修复库 Mach-O UUID 一致。轮次最后按 `leave-running` 留在 iOS，`run/reboot.json` 记录 `left=running-held`、`failed=null`、68 份日志快照。

09:23:30 通过 `trollstorehelper` 打开原神，进程号 333。游戏完成数据准备和资源方案选择，09:35:13 选择继续体验试玩版；09:35:50、09:36:20、09:36:51 三次 `maps Yuanshen` 都返回同一 pid 333。`genshin-game-08710-ccw.png` 已显示可操作的 3D 场景、角色、HUD 与帧延迟文本。09:38 按 Home 回到桌面，`desktop-after-validation.png` 中系统桌面正常。

横屏游戏的触控注入仍按机身竖屏扫描帧归一化。直接按逻辑横屏位置点 `(0.61, 0.86)` 没有触发按钮；换算到竖屏扫描帧后，`tap 0.14 0.61` 打开资源方案页，`tap 0.14 0.48` 选择继续体验试玩版。上一轮使用的 `tap 0.86 0.39` 本次也未触发按钮，当时进入游戏的点击来源不能仅凭这条命令确认。

最终环形日志 `run/s067.log` 中，`Unhandled ALU op`、`uclz`、`ir3_context_error`、`SIGABRT` 和 `died on signal` 均为 0。跨快照按整行去重后有 92 条 `Yuanshen` 的 `ir3 wait` 编译等待记录和 77 个渲染管线标签，本次启动实际经过了着色器编译路径，原中止路径没有再次出现。CrashReporter 只有 01:52、02:15、02:16、03:03 和 03:09 留下的旧报告，09 点后没有新增 `Yuanshen` `.ips` 文件。

G45 的退出问题按原验收通过。`uclz(0)` 的 GPU 数值探针尚未单独执行；后端已经为该输入选择常量 32，当前缺失的是逐值复核，后续可并入 ir3 正确性条目。

## 8. 剩余画面问题

游戏场景仍有明显渲染缺陷。最终截图整体偏暗并呈蓝色单色化，角色与场景轮廓可见，光照、材质和阴影不正确。`genshin-game-8101-ccw.png` 与 `genshin-game-08710-ccw.png` 都没有复现 G44 截图里的横向切片；raw 扫描帧需要按游戏横向方向旋转阅读，方向本身不计入缺陷。

`run/s067.log` 中仍有 24 行 `command buffer failed: colour attachment 0 is a MTLTextureTypeCube and a pass of 1 sample per pixel renders into a MTLTextureType2D`。加载阶段还出现过 `texture copy requires identical pixel formats`，以及 ASTC 压缩纹理带 `MTLTextureUsageShaderWrite or RenderTarget` usage 被拒绝的记录。这些问题划入 G46；下一步先用 macOS Metal 对照渲染附件维度、压缩纹理 usage 和 copy 格式契约，再拆分子问题。

## 9. 本地材料

这些文件位于 Git 忽略的本地目录，整理结论时只引用路径和哈希。

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/Yuanshen-2026-12-18-015259.ips` | 139913 | `f642c2a5d6f31eb6efa613c211964f0bc0dcf92304e6006877d0c28975fa9776` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/Yuanshen-2026-12-18-021541.ips` | 77253 | `b1800cb3de7c47d93c4e3e7329c683455fd9bd7a312d66e97f7de7a49b03e56d` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/Yuanshen-2026-12-18-021553.ips` | 69865 | `fa72c98756266f664cfaa1268c0358981d9598c8208dd617a68177f7b98493d4` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/Yuanshen-2026-12-18-021555.ips` | 65708 | `0074a1741fa93411289760eb7b8775b703ba1e3f9766baa09dcc5b7e6cba4335` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/Yuanshen-2026-12-18-021603.ips` | 68717 | `4c14ea5b79c3a0c2f07588ee42b05e47a0422edef0d1ad611b6e015ea9e207d2` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/direct-console.log` | 1313685 | `f6b53799b7c37ee53cfedc07c8e811304eff7e328cb422a55fd4cd8ac9e9d81d` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/relaunch-console.log` | 1313685 | `f4e57362e21316ab8ea8f06e753dfa5001f4e1c9cb2782b7e18f2a5471b08e0d` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g45uclz/genshin-game-08710-ccw.png` | 1054996 | `d04af96d4299b409eea9f56a55675babc1b25c7049166a5662d87aa4778710ac` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g45uclz/desktop-after-validation.png` | 1600210 | `26fb4e6dd2b2e1bf6d2e3c5d9d12f83812cfc860b860544b1103173275b2bc39` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g45uclz/run/s067.log` | 1313685 | `664ac51aa55a2fc4e5b5862906b7e136a8355acdd1ff36139ee0c136ff6bc2e7` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g45uclz/run/reboot.json` | 2814 | `bacf069a833af22299ae6f3a48fbb80e313e03af628ff76a18c90717556f3d19` |
