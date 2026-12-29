# G58 图形着色器提前返回与跨阶段数据类型

## 1. 崩溃现场

iGhostVT 1.7.7（480）在 iOS 26.6.2（23G90）前台退出。报告中触发异常的是第 12 线程 `ir3q1`，第 13 线程 `ir3q2` 的调用栈也落在相同编译位置。主线程当时正在创建终端视图并查询字体信息。

| 核对项 | 结果 |
| --- | --- |
| 异常 | `EXC_BAD_ACCESS (SIGSEGV)`，`KERN_INVALID_ADDRESS`，地址 `0x98` |
| 库 | `libannibaleair.dylib` 的 Mach-O UUID 为 `973BDA2B-78EF-370D-B930-6CADAFAB2A1F`，匹配本地编译产物 |
| 指令 | 库内偏移 `0x46efa0`，`schedule + 28` 的 `ldr x8, [x1, #0x98]`。报告中的 `x1` 为 0 |
| 调用者 | `ir3_postsched + 2220`，上一层为 `ir3_compile_shader_nir`。两个线程都由 `create_initial_variants_async` 发起 |

Mesa 26.2.5 的 `ir3_postsched.c` 在待调度列表非空时循环选取指令。若依赖图中没有可选节点，`choose_instr()` 会返回空指针。原始报告没有着色器名称或依赖图，无法从栈中确认是哪条依赖阻止了调度。

## 2. 宿主复现与对照

[iGhostVT 的依赖记录](https://github.com/owngoal-dev/iGhostVT/blob/6d255ffdb261b11dd109c40ea4d9fcf8944bf54e/iGhostVT.xcodeproj/project.xcworkspace/xcshareddata/swiftpm/Package.resolved)指定 GhosttyKit 2.2.2026122402。[包清单](https://github.com/Lakr233/libghostty-spm/blob/02251de7ba9568b299058ab799e61adb4e068682/Package.swift)指向 [GhosttyKit.xcframework](https://github.com/Lakr233/libghostty-spm/releases/tag/upstream.5123a918e0fc)。归档的 SHA-256 与清单一致，iOS arm64 库内的 Metal 资源共 9 个函数。

在隔离的 Mesa 26.2.5 构建中分别运行 AIR 翻译、与设备相同的图形输入输出转换和 A830 初始变体编译。使用用户态 `d630c50` 的前端时，`bg_image_vertex` 在 `ir3_lower_copies` 处理并行复制时退出，另 8 个函数完成编译。宿主触发点早于设备的后调度阶段，两处是否由同一个输入触发仍需设备对照。

- `bg_image_vertex` 的分支条件掩码为 3，`switch` 覆盖 0～3，默认分支为 `unreachable`。AIR 将它连接到函数出口，结构化控制流后产生一条提前返回路径。正常分支的输出无法覆盖另一条路径。旧版并行复制的 7 个目的寄存器没有分配，首个物理编号为 65534。
- 仅运行 `nir_lower_returns` 后，调试版仍在 `handle_live_in` 失败。第 0 块无前驱却需要第 19 块的定义。用临时变量合并各分支的输出，再在共同出口写入，优化版和调试版均能编译。
- `bg_image_vertex` 的布尔输出原先写入整型变量。`cell_text_vertex` 和 `cell_text_fragment` 另有 8 位图集编号与 32 位传递槽宽度不符。开启 NIR 校验可独立复现这些类型错误。

## 3. 改动与验证

[入口转换](../../hackios-xnu-userland/tools/mesa/air/air_entry.inc)使用 Mesa 的返回指令和输出变量转换。针对布尔值和 8 位整数，[接口声明](../../hackios-xnu-userland/tools/mesa/air/air_interface.inc)保留布尔类型，[输出写入](../../hackios-xnu-userland/tools/mesa/air/air_cfg.inc)将字节零扩展到 32 位，片元读取时取低 8 位。原有编译器标识包含这三个源文件，更新前端后会重新生成相应 NIR 缓存。

[回归测试](../../hackios-xnu-userland/tools/mesa/tests/test-air-graphics-exits.py)用 Xcode 编译含穷举分支、布尔值和 8 位索引的独立 Metal 着色器，检查 NIR 出口及两端变量位宽。Ghostty 的 9 个函数在优化版和开启断言的调试版中均编译成功。arm64e 动态库已通过构建、源码同步检查和签名验证。

`tools/air/check.sh -q` 成功。四份系统库的 456 个模块均通过读取对照，321 个能翻译。255 个可与 LLVM 比较的模块全部匹配，软件绘制的像素也匹配。该脚本缺少独立的 `ir3_compiler` 命令，系统库的 IR3 步骤跳过。另用单独链接 `libfreedreno_ir3` 的宿主程序复测，AppleMetalGLRenderer 的 271 个片元和 3 个顶点函数均成功生成 A830 变体。

本地记录位于 `docs/progress/evidence/k90auto/audit-1230/air/`。`orig-bt.log`、`diagnose1.log` 和 `debug-boolret.log` 对应旧版及中间对照，`ghost-results.txt` 为最终两种构建的逐函数结果。

## 4. K90 启动与绘制

以 v0.3.13 的辅助盘为基准，临时载荷使用双路缩放，`cpufreq_mhz=1800`。首次打包时宿主私有目录的权限掩码使新库的模式为 `0600`。SpringBoard 读取失败（`errno=13`），随后在 MPS 创建计算管线时退出。修改[用户态装配](../../hackios-xnu-userland/userland/build.sh)与[辅助盘打包](../../tools/k90auto/package.py)后，系统盘内副本固定为 `0644`，宿主源文件仍为 `0600`。对比两次生成的 780 个 APFS 条目，仅该库的模式位不同。

用户态 `4f2c2ee` 的图形库在 K90 的 Adreno 830 上创建了 5 组管线。背景着色器使用 4 种缩放方式，分别关闭和打开重复取样。8 个画面各核对中心 12×12 像素，1,152 个像素均与 Mac Metal 参考值一致。该对照使用不透明纯色输入，未覆盖纹理边界的插值精度。

另从桌面启动已安装的 iGhostVT。系统记录了应用进入前台，42.5 秒内 6 次采样均为同一进程。应用实际构建了 5 种管线，31 次提交全部完成，未记录编译或 GPU 错误。返回桌面后进程仍在。原报告未给出触发异常的着色器，当前验收覆盖启动和首次绘制。

本地 `docs/progress/evidence/k90auto/audit-1230/reuse-db30-dual-g58b-1800/` 中，`g58/result.json` 为独立绘制结果，`g58/app/session.json` 和 `run/s094.log`、`run/s106.log` 对应应用启动。首轮装配失败见同批 `reuse-db30-dual-g58-1800/run/s007.log`。
