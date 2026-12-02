# G7 语料剩余 13 项翻译失败根因排查（2026-12-01）

跟进：docs/backlog/graphics.md G7。适用版本：分支 k90-port 当前工作树。分析范围：静态+宿主 air2nir 复跑。逐条出处见 `out/rca-2026-12-01/g2/notes.md` G7 节（已确认 9/推测 3/缺口 2）。

## 1. 结论（已定因：显式拒绝即正确，P3 分级正确，无需实现）

剩余 13 项逐项核实为 QuartzCore 的 Apple4+ tile 优化 kernel（`tile_downsample_{1,2,4,8}`、`tile_simd_blur_{5..27}`、`tile_average_luma{,_quad}`），失败点是翻译器对隐式 imageblock 的显式拒绝（`air_imageblock.inc:17-18`）——当前翻译器缺少此输入契约。设备只声称 Apple3（profile 4），本轮援引的生产样本未见该错误，语料中的 fragment/compute 后备函数翻译成功。

## 2. 现象与已有记录

宿主复跑 189 模块 176 ok/13 fail 与批 18 精确吻合；`b5r64` 1.4 MB 生产日志实证 imageblock/tile 零命中、feature profile 4 在产。

## 3. 根因与证据链（已确认）

`air.load.implicit_imageblock` intrinsic 在翻译器零实现——实现需三层工作（接口、intrinsic、驱动 pass 拆分），佐证「仅在上调 Apple4+ 时实现」的决策；QuartzCore 存在完整 fragment/compute 后备模糊路径（`narrow_blur_*_frag_lpf`、`variable_blur_*_compute`）全部翻译通过。

## 4. 推测

批 17 「当前仅报 Apple1/Common1」与现行 profile 4 存在口径差异，不影响结论（两种配置均不声称 Apple4）。

## 5. 已排除的原因

后备函数通过翻译验证。实际选择哪种模糊管线取决于设备 profile 和具体场景。

## 6. 修复方向

无；若未来上调 Apple4+ 声称才需三层实现（条件触发）。

## 7. 缺口与所需条件

缺口 2 条见 notes（不阻塞）。

## 8. 轮次与产物

无需真机轮；notes：`out/rca-2026-12-01/g2/notes.md`。

## 9. 相同模块的两次翻译

按模块名对齐 11 月 27 日 `out/eng10-corpus.json` 的 QuartzCore 行与 12 月 1 日 `out/rca-2026-12-01/g2/qc-report.txt`。两边的 189 个模块名全部对应。前一次 174 项翻译成功，后一次 176 项成功。

新增成功的两项均为 fragment 模块。旧报告在 `fixed_frag_lph_cpf` 和 `fixed_frag_lph_cph` 报告从空指针加载，后一次分别输出 33,893 和 33,740 条 NIR 指令。其余 13 项仍因 compute 阶段引用隐式 imageblock 而被拒绝。两次记录确认了翻译结果的差异，尚缺对应 GPU 执行和图像结果。
