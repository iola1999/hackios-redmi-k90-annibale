# G47：原神兼容模式画面冻结（2026-12-18）

适用版本：iOS 26.6.2（23G90），`kernel-12377-v033-g46coarse` 真机轮。该轮给 Yuanshen 注入 `AIR_COARSE_DERIVATIVES=1`；本问题与该变量尚无关联结论。

## 1. 现象与范围

用户在原神设置中开启兼容模式后，3D 场景画面停在一帧。地图可以打开和关闭，角色仍能移动和交互，关闭地图后画面仍停在地图或上一帧场景。

进程没有退出。重启游戏后，pid 从 383 变为 428，兼容模式设置保留，进入场景后同一现象复现。

## 2. 真机日志时间线

本轮从 2026-12-18 20:14:05（+0800）启动，`s000`～`s058` 没有本条失败。20:25:21、20:25:26 和 20:25:37，游戏日志连续出现 `[SetShadowQuality Finish]`；20:25:28 后首次出现下列错误，首个失败 command buffer 是 pid 383 的 commit 13295：

```text
the draw failed: xlatMtlMain samples texture 5 with a comparison and the texture bound there is MTLPixelFormatRGBA8Unorm_sRGB, which is a colour format: Metal declares sample_compare on depth2d alone, and this GPU answers a comparison of a colour texture with the texel instead of 0 or 1
command buffer failed: xlatMtlMain samples texture 5 with a comparison and the texture bound there is MTLPixelFormatRGBA8Unorm_sRGB, which is a colour format: Metal declares sample_compare on depth2d alone, and this GPU answers a comparison of a colour texture with the texel instead of 0 or 1
```

首次失败前，`s059.log` 记录了 `miHoYo/Shadow/LowQualityShadow`、`miHoYo/Misc/RGBMCopy`、`Hidden/PostProcessing/Uber` 和 `Hidden/PostProcessing/FidelityFXSR` 管线构建。失败行只带 `xlatMtlMain`，不能据此把某一个已构建 label 定为失败管线；时间上它紧随兼容模式下的阴影重配。

重启后 pid 428 在 20:32:50 打开 GPU 客户端。`s090.log` 中，游戏在 20:33:29 完成一次 `SetShadowQuality`，首个失败是 commit 549，时间约为 20:34:36；该 commit 记录了 571 个 works，耗时 53 ms。后续失败纹理槽位随 pass 变为 5、8、4。

`s140.log` 覆盖 pid 428 的 commit 14220～15110 窗口，单份快照内有 891 条 draw failure 和 891 条 command buffer failure，全部指向同一比较采样原因。该窗口的周期统计连续为 `completed 0 errors 19` 或 `completed 0 errors 20`，说明游戏进程提交的 3D command buffer 基本没有完成。画面停在最后一帧与这个状态一致；输入和游戏逻辑由 CPU 继续执行。

环形日志快照互相重叠，以上计数只按单份快照统计，不把多份快照相加。

## 3. macOS 原生对照

本机对照程序为 `docs/progress/evidence/genshin-compat-20261218/mtl-depth-compare-color-probe.mm`，输出为同目录 `mtl-depth-compare-color-probe.txt`。运行环境是 macOS 27.0（26A428）、arm64、Apple M5 Ultra。

探针让 fragment shader 声明 `depth2d<float>` 并调用 `sample_compare`，实际绑定 1×1 颜色纹理或 Depth32Float 纹理。颜色纹理覆盖 `RGBA8Unorm` 与 `RGBA8Unorm_sRGB`，compare function 覆盖 never、less、less_equal、greater、greater_equal、always，参考值覆盖 0.25、0.50、0.75。

颜色纹理的全部组合都得到 `status=4` 且 `error=nil`。结果不随 compare function 或参考值变化：

| 绑定纹理 | 输入 R 字节 | 输出字节 | 含义 |
| --- | ---: | ---: | --- |
| `RGBA8Unorm` | 128 | 128 | 返回归一化 texel |
| `RGBA8Unorm_sRGB` | 128 | 55 | 返回 sRGB 解码后的 texel |
| `RGBA8Unorm` | 64 | 64 | 返回归一化 texel |
| `RGBA8Unorm_sRGB` | 64 | 13 | 返回 sRGB 解码后的 texel |

Depth32Float 对照能区分 compare function 和参考值。例如深度 0.50 时，less 在参考值 0.25 下输出 1、在 0.50 和 0.75 下输出 0；never 恒为 0，always 恒为 1。探针本身能够测量真实比较结果，颜色纹理返回 texel 属于绑定组合的行为。

这条结果推翻了此前对 Metal 契约的判断。Apple 原生不会失败该 command buffer；它让比较采样返回颜色纹理的转换后 texel。`docs/air.md` 记录的 Adreno 初次测量也返回 texel，两边在这一组合上方向一致。

## 4. 根因判断

直接根因在 `hackios-xnu-userland/tools/mesa/air/air_metal_bind.inc` 的 `texture_fits()`。修复前它发现 shadow sample 绑定颜色纹理时返回失败，错误文字随后传入 draw 和 command buffer。`hackios-xnu-kernel/tools/userland-driver/annibalemetal_commandbuffer.inc` 在 draw 失败后把整条 command buffer 标为失败；原神一帧的场景绘制集中在同一类 command buffer 中，于是一帧主体画面被整条丢弃。

这个运行时拒绝比 Apple 原生严格。兼容模式把 `RGBA8Unorm_sRGB` 纹理绑定到 shader 的比较采样槽位，在原生 Metal 上 command buffer 继续完成并返回 texel；本项目此前把它升级为整条 command buffer 失败。画面冻结由此产生。

`air_texture.inc` 对 shader 声明的编译期检查仍然正确：Metal Shading Language 只在 `depth2d` 和 `depth2d_array` 上声明 `sample_compare`。本次改动的是运行时绑定对象的像素格式处理，不涉及着色器签名解析。

## 5. 当前修复与宿主验证

`texture_fits()` 已移除颜色纹理比较采样的运行时拒绝，并保留注释说明 2026-12-18 原生矩阵结果。跨维度零采样、写入附件精确类型、整数元素类型等既有校验保持不变。

`hackios-xnu-userland/tools/mesa/tests/test-air-texture-type-bind.py` 已同步契约检查：颜色纹理绑定在 `depth2d` 下必须按原生 texel 结果放行。`python3 tools/run-host-tests.py texture-type` 结果为 1 passed, 0 skipped, 0 failed；texture-shape 矩阵为 64 checks, 0 failures。

`python3 tools/k90auto/build-air.py` 已完成 arm64e 编译。产物为 `hackios-xnu-kernel/out/ios26-resume/bbmetal-device/libannibaleair.dylib`，14506752 字节，SHA-256 前缀 `9eb5eeec282801b8`，Mach-O UUID `411A94EB-F85F-3BEA-97C4-200BBEC4EE8E`。

真机载荷已按 `g46coarse` 的启动参数和 Yuanshen 进程环境重打包，包内 AIR SHA-256 为 `9eb5eeec282801b8d6f034c7ae98f776ecad13bcd079c02532019a24f1a1cc42`。`kernel-12377-v033-g47fix` 的根盘 SHA-256 为 `64a8041f3ea37b1130a1034039fda1f497b4cfa2000edcb332250d5ff4aa8840`，载荷 SHA-256 为 `1f89eebc5c9ef60691be82487d6a006c34817242895c5f30c1929f8dfacfcf92`；启动参数、CPU 参数、GPU 档位、内核、Metal 驱动与 Yuanshen 环境均与 `g46coarse` 相同。

## 6. 剩余待验证

⚠️ 真机验证尚未执行。需要用包含新库的根盘重启，确认 Yuanshen 日志中 `samples texture ... with a comparison` 和对应 command buffer failure 清零，再进入兼容模式原场景观察画面是否持续更新。

🔍 阴影画面内容尚未验收。原生行为只保证 command buffer 完成并返回 texel；兼容模式为何把 `RGBA8Unorm_sRGB` 阴影纹理放进比较采样槽位，以及阴影最终是否正确，需要在错误清零后单独判断。

🔍 `depth2d_array` 尚未做独立原生矩阵。当前修复不区分数组性；如后续日志出现数组形态的异常，再扩展同一探针。

## 7. 本地材料

这些文件位于 Git 忽略的本地目录，整理结论时只引用路径和哈希。

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `docs/progress/evidence/genshin-compat-20261218/mtl-depth-compare-color-probe.mm` | 7391 | `38a2d93720e988df131ed52d382d19dce0c41f01aac5065f43c8c437633d8228` |
| `docs/progress/evidence/genshin-compat-20261218/mtl-depth-compare-color-probe.txt` | 6553 | `397e4065dbe87fdfc46c9c18109a8f36d879e42ac94caba6d0c51521829bd24a` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g46coarse/run/s059.log` | 1313685 | `f08d301cf9bda57593630efc28e965cb2ace08aa94e70085a830d6f2d87b9ac5` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g46coarse/run/s090.log` | 1313685 | `9b9dbeb2ddb8b9a5ee482aa98ba60268c4a28d96f576c823c539d7c7dc55ddec` |
| `docs/progress/evidence/k90auto/kernel-12377-v033-g46coarse/run/s140.log` | 1313685 | `15e582ac91cd8cd0bfb5eb91e36ad865d222121d344661680b425655f51ef33f` |
