# M11 编译 47 秒耗时根因排查（2026-12-01）

跟进：docs/backlog/multimedia.md M11。适用版本：分支 k90-port 当前工作树。分析范围：静态+宿主计时实测。逐条出处见 `out/rca-2026-12-01/m7/notes.md` M11 节（已确认 10/推测 3/缺口 3）。

## 1. 结论（历史耗时已确认，阶段归因未确定）

11 月 11 日设备探针记录 slm_calc_eyes 的 native_duration_ms 为 47,705。原始测量覆盖整个探针，缺少按库读取、管线创建和反射检查拆分的时间。历史探针自身没有创建命令缓冲或提交 GPU 派发。

## 2. 原始测量

`kernel-12377-codex-1111-cd11-safe-reflection/run/probe-results.jsonl` 同时记录了 native_duration_ms 与主机看到完成的时间。slm_calc 一项为 3,141 ms，slm_calc_eyes 为 47,705 ms。

用当轮 manifest 中 `pack.source_sha256` 核对内核子模块提交 `1c7628669137` 的 `tools/userland-driver/metal_reflection_test.m`，文件 SHA-256 前缀为 `8725b8d61f0d3eef`，完整哈希一致。带两个实参时，程序执行构造器检查、读取 metallib、创建库及指定名称的函数，再同步调用 `newComputePipelineStateWithFunction:options:reflection:error:` 并核对反射信息。源码中没有创建 command buffer 或编码该着色器的 GPU 派发。

两次命令退出码均为 0。相邻两次探针的总时长相差 44,564 ms，所选函数和执行顺序都不同。只有进程总时间，无法单独测得管线创建耗时；该同步调用在探针内所占的墙钟时间只能限定为 0 至 47,705 ms。

## 3. 宿主对照

`m7/air2nir-slm_calc_eyes.out` 记录离线翻译成功，输出 535 条 NIR 指令。同目录 .time 文件记录了另一次因输入文件名错误而退出的调用，该计时不能作为成功翻译的依据。

## 4. 推测

旧版存储同步竞争、初次 IR3 变体编译或驱动等待都是可能来源。S9 的锁等待比例来自另一项观测，缺少与本次探针相同线程、相同时间窗的关联。

## 5. 排除范围

宿主 AIR→NIR 翻译只覆盖前端。设备探针没有提交 slm_calc_eyes 的运行工作量，程序内的同步管线创建仍可能等待驱动或编译器。相机 g28v2 的 175.037 ms 取自另一构建、进程及计时位置，不能用来拆分这 47,705 ms。[G28 原始计时](2026-12-01-rca-g28-camera-gpu-tail.md)

## 6. 复核方向

如需评估当前版本，分别记录管线创建、提交与完成，以及冷暖缓存条件。结果描述当前版本，旧版 47,705 ms 的逐段耗时仍未知。

## 7. 缺口

历史轮次缺少设备端分阶段计时。

## 8. 轮次与产物

notes 与中间产物：`out/rca-2026-12-01/m7/`（含 ccportrait.metallib 提取与 air2nir 计时输出）。
