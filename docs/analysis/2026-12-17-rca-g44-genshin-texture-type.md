# G44：原神进入场景后白屏（2026-12-17）

适用版本：iOS 26.6.2（23G90）。本次采样时设备处于运行中的 `xnuloader` 会话，`Yuanshen` 为 pid 5550；原神版本与设备上当前用户态提交未记录。

## 1. 现象与范围

- 启动画面背景为黑，账号已能登录。
- 点击有响应，能进入后续页面；进入游戏场景后画面全白。
- 屏幕快照 `scanout-1.png` 主要是白色，仍可见系统顶部黑色胶囊区域和侧边的 `UID: 361407987` 文本。
- 采样后进程仍存活：`resident_bytes 2230501376`，路径为 `/private/var/containers/Bundle/Application/.../Yuanshen.app/Yuanshen`。
- 输入、进程生命期与至少一部分 2D 合成仍在工作；异常集中在游戏 3D 场景输出。

## 2. 内核实时日志

原始环形日志保存在 `docs/progress/evidence/genshin-white-20261217/kernel-live-1.log`。本次窗口内所有绘制失败都有同一条原因：

```text
annibalemetal[Yuanshen 5550]: the draw failed: xlatMtlMain declares texture 3 as a texturecube and the texture bound there is a MTLTextureType2D
```

计数如下。

| 日志模式 | 次数 |
| --- | ---: |
| `the draw failed: xlatMtlMain declares texture 3 as a texturecube` | 1909 |
| `command buffer failed: xlatMtlMain declares texture 3 as a texturecube` | 1910 |
| 其他原因的 `the draw failed` | 0 |
| 其他原因的 `command buffer failed` | 0 |

周期统计有 63 条有效读数，采样间隔内每秒约 30 个命令缓冲，错误数等于完成数，`completed` 始终为 0。典型读数：

```text
tl: mt at 121493870008 commits 30 encode 167679/9021 refresh 27/2 flush 16956/1191 completions 30 completed 0 errors 30 queue 903/43 fence 142194/5253 writeback 0/0 total 143097/5283 slow_lines 2
```

同一日志中 `would not allocate` 为 0 次，`no GPU addresses` 为 0 次。当前白屏窗口没有 GPU 内存或地址分配失败，G37 已修复的资源耗尽路径不适用于这份现场。

## 3. macOS Metal 原生对照

本机 macOS Metal 矩阵程序为 `docs/progress/evidence/genshin-white-20261217/mtl-texture-type-matrix.mm`，输出保存在同目录 `mtl-texture-type-matrix.txt`。程序给每种纹理填入不同颜色，用 1×1 颜色附件执行一次三角形绘制，再读出像素。

49 个组合全部得到 `status=4` 且 `error=nil`。下表中「内容」表示片元输出了所绑定纹理的填充色，`0` 表示输出 RGBA 全为 0。

| shader 声明 \ 绑定对象 | 1D | 1DArray | 2D | 2DArray | Cube | CubeArray | 3D |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `texture1d` | 内容 | 内容 | 0 | 0 | 0 | 0 | 0 |
| `texture1d_array` | 内容 | 内容 | 0 | 0 | 0 | 0 | 0 |
| `texture2d` | 0 | 0 | 内容 | 内容 | 0 | 0 | 0 |
| `texture2d_array` | 0 | 0 | 内容 | 内容 | 0 | 0 | 0 |
| `texturecube` | 0 | 0 | 0 | 0 | 内容 | 内容 | 0 |
| `texturecube_array` | 0 | 0 | 0 | 0 | 内容 | 内容 | 0 |
| `texture3d` | 0 | 0 | 0 | 0 | 0 | 0 | 内容 |

这组矩阵给出以下规则。

- 1D 与 1DArray 双向兼容，采样实际绑定对象的内容。
- 2D 与 2DArray 双向兼容，采样实际绑定对象的内容。
- Cube 与 CubeArray 双向兼容，采样实际绑定对象的内容。
- 跨这三组维度族，以及与 3D 之间互换时，命令照常完成，该纹理采样返回 0。
- 原神命中的组合是 shader 声明 `texturecube`、绑定 `MTLTextureType2D`；原生结果为该纹理采样返回 0，命令缓冲继续完成。

矩阵给 cube 的所有面和层填入同色，只判定是否读取绑定对象，不判定面或层索引映射。

Multisample 对照程序为 `docs/progress/evidence/genshin-white-20261217/mtl-texture-ms-probe.mm`，输出保存在同目录 `mtl-texture-ms-probe.txt`。程序把 MS 与 MSArray 纹理分别清成红色和蓝色，再与 2D、2DArray、Cube、CubeArray、1D、3D 交叉绑定；所有命令都得到 `status=4` 且 `error=nil`。

| shader 声明 \ 绑定对象 | MS | MSArray | 2D | 2DArray | Cube | CubeArray | 1D | 3D |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `texture2d_ms` | 内容 | 内容 | 内容 | 内容 | 0 | 0 | 0 | 0 |
| `texture2d_ms_array` | 内容 | 内容 | 内容 | 内容 | 0 | 0 | 0 | 0 |
| `texture2d` | 0 | 0 | 内容 | 内容 | 0 | 0 | 0 | 0 |
| `texture2d_array` | 0 | 0 | 内容 | 内容 | 0 | 0 | 0 | 0 |

这组矩阵补充两条规则。

- MS 声明可读取所有 2D 形绑定，包含 MS、MSArray、2D 与 2DArray；数组性和多重采样性互换都输出绑定对象的内容。
- 反向不兼容：2D 与 2DArray 声明绑定 MS 或 MSArray 时采样返回 0。

矩阵仍未覆盖 texture buffer、depth texture、整数纹理和 image write。texture buffer 在当前前端没有可绑定对象；image write 继续按严格类型相等处理，等待独立原生矩阵。depth 与整数格式的跨维度行为仍需单独对照；当前实现只在同族兼容时执行原有元素校验，跨族统一走零采样。

## 4. 当前根因判断

已确认的直接原因在用户态 Metal 绑定点 `hackios-xnu-userland/tools/mesa/air/air_metal_bind.inc`：修复前的绑定校验把 shader 声明的 sampler 维度和 `struct rwa_texture` 保存的 Metal 纹理类型做严格匹配，维度不一致时写入上面的错误并返回失败。调用链随后丢弃当前 draw，上层命令缓冲也被标为失败。

这个实现比原生 Metal 严格。对 `texturecube` 绑定 `MTLTextureType2D` 的组合，原生结果只有该纹理采样为 0；本机实现把整个命令缓冲判为失败。原神每秒约 30 个命令缓冲全部命中这条路径，场景帧从未完成，最终只剩白色底和仍可交互的界面元素。

因果链已经覆盖当前现象。重新打包根盘并重启后，原神日志中的纹理维度错误和命令缓冲失败清零，游戏开始显示 3D 画面；首次真机运行后暴露的 `uclz` 编译退出另见 [G45 分析](2026-12-18-rca-g45-genshin-ir3-uclz.md)。G37 中岩壁纯黑、贴图内容疑似为 0 的现象可能触及同一契约，但当前没有同一 shader 与绑定组合的现场，不能并入 G44。

## 5. 当前实现与宿主验证

实现已写入 `hackios-xnu-userland`，尚未提交。

- `tools/mesa/air/air_metal_texture_shape.inc` 把声明类型与绑定类型的组合分为精确匹配、同族兼容、零采样和不支持四类，覆盖 49 项基础矩阵和 MS 方向规则。
- `tools/mesa/air/air_metal_bind.inc` 在采样绑定为零采样时改用设备持有的替代纹理；image write 继续要求类型精确匹配。
- 替代纹理按声明类型创建，格式为 RGBA8Unorm，尺寸 1×1，视图 swizzle 固定为常量 0。非 MS 类型逐层写入 0；MS 类型使用 4 个采样点，并通过 `clear_texture` 清零。
- `air_metal_resource_private.h` 增加按 `MTLTextureType` 缓存的 `null_textures[10]`，`rwa_device_close` 统一释放。
- 同族数组互换继续使用调用方绑定的原纹理，保留原有元素类型与 depth-compare 校验；跨族零采样不再对原纹理执行这些校验。

宿主回归 `tools/mesa/tests/test-air-texture-type-bind.py` 抽取生产文件中的类型判决代码编译执行，共 64 项检查，包含 49 项基础矩阵、MS 方向组合、texture buffer 拒绝和未声明形状的计算绑定；静态检查同时确认绑定路径使用零纹理、写入路径保持严格匹配、设备关闭时释放缓存。`python3 tools/run-host-tests.py texture-type` 结果为 1 passed, 0 failed。

`python3 tools/k90auto/build-air.py` 已把新文件复制进 arm64e 构建树并完成编译。产物为 `out/ios26-resume/bbmetal-device/libannibaleair.dylib`，14506704 字节，SHA-256 `538b78a0736ad2f68fb06cba034bde1f8a772057d195345a6ff5a3d045944711`。

真机独立探针已经验证 Adreno 像素结果。探针源文件与输出在 `docs/progress/evidence/genshin-white-20261217/device-probe/`；进程启动时通过 `DYLD_LIBRARY_PATH` 指向新库，输出中的 `air-image /private/var/tmp/g44probe/libannibaleair.dylib` 证明加载的是本次产物。

- 49 个非 MS 组合全部得到 `status=4` 且 `error=nil`，没有 `the draw failed`。
- `texturecube` 绑定 2D 的输出为 `0,0,0,0`，命令完成；这正是原神命中的组合。
- 同族交叉绑定输出实际内容：1D/1DArray 输出红与橙，2D/2DArray 输出绿与青，Cube/CubeArray 输出蓝与品红，3D 精确绑定输出灰。
- 跨族绑定全部输出 `0,0,0,0`。
- 对照进程在 `main` 里才设置 `DYLD_LIBRARY_PATH`，dyld 没有重新读取它，仍加载 `/annibale/lib/libannibaleair.dylib`；同一探针在旧库下 7 个精确组合完成、42 个不匹配组合报 `the draw failed`。这证明探针能区分新旧语义，也说明 `DYLD_LIBRARY_PATH` 必须在进程启动时已经存在。

MS 清零依赖 freedreno 的 `clear_texture` 路径，尚未在真机命中。MS 不阻塞原神验证，因为原神当前失败组合是 cube+2D。

## 6. 原神真机验证

重新打包后的根盘包含新库，内核沿用 `12377-v033`。01:45 启动解锁后，系统日志中的 `air_uuid=c03f2e12-c1fb-30a9-b8e2-7d5025e728cc` 与新库 Mach-O UUID 一致。

01:46～01:52 的环形日志逐项扫描结果如下。

- `declares texture 3 as a texturecube` 为 0 次。
- `the draw failed` 为 0 次。
- `command buffer failed` 为 0 次。
- `genshin-after-resource.png` 已显示原神 3D 画面，截图仍可见旋转或切片异常；用户实机也报告了多项画面缺陷，残余缺陷等待 G45 解除后单独复核。
- 01:52:53 进程在 ir3 编译线程中止，01:53 截图回到主屏。该退出属于 G45，不影响本文的纹理绑定结论。

MS 方向规则已按 macOS 对照实现，但当前没有消费者证据。独立探针可后续扩展到 MS、depth-compare 与整数格式；这些扩展不影响 G44 关闭条件。

2026-12-18 09:22 的 G45 验证轮在同一游戏流程中复查了本文场景。整轮快照内 `declares texture 3 as a texturecube`、`the draw failed: xlatMtlMain declares texture` 和 `command buffer failed: xlatMtlMain declares texture` 均为 0；原神进入可操作 3D 场景，见 [G45 分析 §7](2026-12-18-rca-g45-genshin-ir3-uclz.md#7-真机验证)。G44 按原验收关闭，剩余画面缺陷转入 G46。

## 7. 本地材料

这些文件位于 Git 忽略的本地目录，整理结论时只引用路径和哈希。

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `docs/progress/evidence/genshin-white-20261217/kernel-live-1.log` | 1316213 | `0a0e678ab57c50b0dc2ca098fc69ef8f9e1ef9904c46ef1c0a6ae921a71e3e3f` |
| `docs/progress/evidence/genshin-white-20261217/scanout-1.raw` | 11606240 | `d7a2ceee7aa80a1d6a48c652413aa52a4d80b6ae18ea1d36853a66ee0e47d6e6` |
| `docs/progress/evidence/genshin-white-20261217/scanout-1.png` | 29318 | `0ba5759d1b903d1b3a3aa528eb86d12454b1f7caa86d8147790ec8d36e3a0d98` |
| `docs/progress/evidence/genshin-white-20261217/mtl-texture-type-matrix.mm` | 6510 | `97f40064d63b09b26adb9a9d674ef06b6462221b12b140aa2075c70105507325` |
| `docs/progress/evidence/genshin-white-20261217/mtl-texture-type-matrix.txt` | 1980 | `2cce7b638107fb776effe8d8fb51ec7a2645a72d921da1ec7b323f41b52b2f36` |
| `docs/progress/evidence/genshin-white-20261217/mtl-texture-ms-probe.mm` | 8235 | `c5a99daa5cdf397d619276cbcd3345453ef702a95c488f2de48386d564368329` |
| `docs/progress/evidence/genshin-white-20261217/mtl-texture-ms-probe.txt` | 1651 | `72cb7f7164c7336061f0780ab788acb0914015ccb9953d608fec42f651ed5f8f` |
| `docs/progress/evidence/genshin-white-20261217/device-probe/mtl-texture-type-device.mm` | 6876 | `a8f7da31c32fa9de0453b93b779c5545d70e571298f42185a25dbb32fa550cf2` |
| `docs/progress/evidence/genshin-white-20261217/device-probe/device-matrix-run.txt` | 10843 | `3a54b78e5abea50f60958065c362887e8379120273d99c8dd524886948c7ac2b` |
| `docs/progress/evidence/genshin-white-20261217/device-probe/mtl-texture-type-selfenv.mm` | 6961 | `42969af04c8403865ec53ecfb2aa6bf034ebd04219fd03400f76ae2ff87afa65` |
| `docs/progress/evidence/genshin-white-20261217/device-probe/selfenv-run.txt` | 27565 | `dd0067e94d0014293fa5dc92adb097bbc5208371a1d21f6ba133075cd2f3dea0` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/run/cmd-6.log` | 1313685 | `b8343c5899c3bc296b06ebe8f51a52298db23ad9cdea7b4462f7673332a3d766` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/run/genshin-g44fix.png` | 1517205 | `598cb5ad92ad2b87dc36bdc079b7036736a5e8992e05b34af72cb87aa2c97d92` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/run/genshin-after-resource.png` | 1552261 | `ac2872527ad5f6a5a43251d6afcc6eb3ec5cf1299ba7060120f1127b2b4358e6` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g44fix/run/genshin-later.png` | 1582209 | `6f2193654a1e23c61931f9b3de0a344f341e9dd19f84eb5e417a346fadb76fd6` |
