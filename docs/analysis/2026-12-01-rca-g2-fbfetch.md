# G2 framebuffer fetch 根因排查（2026-12-01）

跟进：docs/backlog/graphics.md G2。适用版本：分支 k90-port 当前工作树。静态分析及 A830、Apple GPU 像素对照。逐条出处见 `out/rca-2026-12-01/g2/notes.md` G2 节（已确认 10/推测 3/缺口 4）。

## 1. 结论（部分覆盖）

已实现双附件 framebuffer fetch，源码可定位 sRGB 描述符位、样本索引和分块地址重设，跨 bin 相干性 bug 已被 0003b 补丁根因修复过一次（CA 标签阴影现场实证）。4× MSAA 逐样本比较见 §11，memoryless 附件尚缺分配路径。sRGB、格式 94 与大画布的实测见 §10。2026-11-28 的 [批 18 记录](../progress/2026-11-28-batch18-results.md) 给出 b5r55 的 18/18 通过结果。8 位附件允许 1 个码值，RGBA16F 的实测最大误差为 0.0014648。

## 2. 现象与已有记录

硬件描述符实证：fb-read 描述符带 SRGB 位（`fd6_gmem.cc:460`）与 MSAA 采样数（`:449`），GMEM 模式按 bin 重补丁到 tile 内存（`:439`）。

## 3. 复核依据

userland 的 Mesa 0003b 已调整跨 bin 的 framebuffer fetch 相干性。批 18 b5r55 的 ENG-09 为 18/18，两个 glass 样本保留独立像素容差。

## 4. 推测

格式 94 的剩余偏差发生在使用硬件线性过滤的材质中。两端过滤权重及最终量化各贡献多少，尚无分项读数。

## 5. 已排除的原因

memoryless 子项——本移植尚缺对应的分配路径。整数 fbfetch——设计决策非缺陷。

## 6. 修复方向

大画布使用独立进程请求 `FD_MESA_DEBUG=gmem` 和 `FD_MESA_DEBUG=sysmem`，以 pass times 的实际路径和分块数为准。`nobin` 仅关闭硬件 binning。整数 fbfetch 建议保持拒绝（用户决定小项，已列 needs-user 候选）。

## 7. 缺口与所需条件

格式 94 的线性过滤仍有超差像素。4× MSAA 已验收双 BGRA8 附件，memoryless 分配仍待核对实际消费者。

## 8. 轮次与产物

12 月 1 日的分析记录位于 `out/rca-2026-12-01/g2/notes.md`。

## 9. b5r55 两个附件的像素复核

逐字节对比 `out/b5r52/ref/` 的 Apple GPU 参考图和 `out/b5r55/a830/` 的同名输出。两个附件均为 16×16，比较范围为全图，alpha 在两个附件的全部 256 个像素都一致。

| 附件 | 格式 | 有差异的像素 | 按存储顺序的通道最大绝对差 |
|---|---|---:|---|
| glass_fbfetch_c0 | BGRA8，80 | 170/256 | B、G、R 各 1 个码值，A 为 0 |
| glass_fbfetch_c1 | RGBA16F，115 | 170/256 | R 0.0009765625，G 0.00048828125，B 0.00146484375，A 0 |

c1 在两个像素上超过绝对差 0.001，最大值出现在 (x=6, y=13) 的蓝通道。现行比较器对该样例的绝对容差为 0.002。该样例覆盖格式 80 和 115，不能由同批其它格式测试的通过结果推断其 framebuffer fetch 路径也通过。

## 10. 12 月 5 日的附件格式与跨分块像素对照

K90 的 A830 在 2048×1536 双 BGRA8 附件上分别执行就地读取和交换写回。Mesa 日志确认了 GMEM 三个分块和 sysmem 两条路径。每条路径的 8 个场景各合计 50,331,648 个像素，与预期逐字节一致。故意让第二个附件读第一个附件后，8 个场景都检出了失配。[GMEM 实测](../../out/g2-formats.xuvdMGkD/device/multi-gmem.log) · [sysmem 实测](../../out/g2-formats.xuvdMGkD/device/multi-sysmem.log) · [错误附件对照](../../out/g2-formats.xuvdMGkD/device/multi-wrong.log)

ENG-09 使用 Apple GPU 生成参考图。新增的 sRGB 输出在 256 个像素中最大相差 1 个码值，满足现有容差。格式 94 使用每个 RGB 通道最多相差 1 个码值的严格标准。默认、GMEM 和 sysmem 三组都在同一材质上超过该标准。[默认](../../out/g2-formats.xuvdMGkD/device/normal-compare.log) · [GMEM](../../out/g2-formats.xuvdMGkD/device/gmem-compare.log) · [sysmem](../../out/g2-formats.xuvdMGkD/device/sysmem-compare.log)

| 格式 94 采样与混合 | 256 个像素中超差的数量 | 最大 RGB 码值差 |
| --- | ---: | ---: |
| 硬件双线性过滤、开启混合 | 13 | 2 |
| 硬件双线性过滤、关闭混合 | 15 | 2 |
| 最近邻采样、关闭混合 | 0 | 1 |
| 四次 texel 读取后在着色器内做双线性插值、关闭混合 | 0 | 1 |

每组都与 Apple GPU 运行相同着色器和混合设置的结果比较。关闭混合后仍有偏差，替换采样方式后通过。原材质仍保留硬件双线性过滤，严格比较为 21/22。[关闭混合](../../out/g2-formats.xuvdMGkD/device/nb-compare.log) · [最近邻](../../out/g2-formats.xuvdMGkD/device/near-compare.log) · [显式插值](../../out/g2-formats.xuvdMGkD/device/manual-compare.log)

## 11. 4× MSAA 双附件的逐样本读回

Apple GPU 和 K90 使用相同的着色器，在两个 BGRA8 附件中为四个样本索引写入可区分的值，交换附件后逐样本读取。K90 仅对探针进程开启 `ANNIBALE_MSAA=1`。两端正常组的 512 个通道值均符合预期，跳过交换后两端均检出 512 个失配。该用例覆盖多样本附件的读取和写回，日用应用仍使用当前设备能力设置。[探针用法](../../hackios-xnu-userland/tools/air/fbfetch-mrt.md) · [K90 正常组](../../out/g2-formats.xuvdMGkD/device/msaa-final/normal.log) · [K90 反例](../../out/g2-formats.xuvdMGkD/device/msaa-final/wrong.log)

另用 2×2 图案分离线性采样的两个轴和交叉项，读回 16×16 个 RGBA16F 像素。与 Apple GPU 相比，A830 的 R、G、B 分别有 138、142、180 个值不同，最大绝对差依次为 0.00048828、0.00051880、0.00036621。Alpha 全部相同。该实验测得采样到半精度写回的差异，原材质的 13 个超差像素仍按 §10 的标准跟踪。[Apple GPU 读回](../../out/g2-formats.xuvdMGkD/weights/native-pixels/glass_bgr10a2_c1.bin) · [K90 读回](../../out/g2-formats.xuvdMGkD/device/weights/glass_bgr10a2_c1.bin)

## 12. 线性过滤的输入格式

使用第 11 节的同一 2×2 图案，将取值为 0 和 1 的 BGRA8 纹理换成相同通道值的 RGBA16Float 纹理。采样坐标、着色器和附件格式相同。Apple GPU 与 A830 的 RGBA16Float 附件中，R 通道的 256 个值全部相同；G、B 分别有 16、204 个值不同，最大绝对差为 0.00048828、0.00024414。两端在 10 位附件上的各通道最大相差 1 个码值。

回到原始玻璃材质，保留混合和硬件线性过滤，只将源纹理的归一化通道值换算为半精度浮点。BGRA8 输入时有 13/256 个像素超过 1 个码值，RGBA16Float 输入时仍有 9/256 个超差，两种输入最大都差 2 个码值。源纹理格式能改变误差分布。严格验收仍使用原始 BGRA8 输入。两种输入分别运行完整 22 项，均只有格式 94 玻璃材质的首个附件超差。

运行 `material_regress_check.py --work-dir DIR --float-source` 可以生成浮点输入的 Apple GPU 参考，K90 探针使用相同的 `--float-source` 参数。比较器核对两端清单中的源格式，旧版清单按 BGRA8 处理。[探针与比较器](../../hackios-xnu-userland/tools/air/material_regress_check.py)
