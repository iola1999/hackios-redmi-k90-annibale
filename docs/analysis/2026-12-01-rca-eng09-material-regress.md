# ENG-09 材质样本的原生 Metal 与 A830 像素对照评估（2026-12-01）

跟进：docs/backlog/engineering.md ENG-09。适用版本：分支 k90-port 当前工作树。分析范围：静态（评估项）。

## 1. 结论（已定因：18/18 全量实机对照验收已完成，无根因可挖）

批 18 接通 blend color 链并校准 `glass_fbfetch_c1` 容差（ASan+UBSan 通过）；`b5r55` 真机运行 material_regress_ios 对比参考输出 COMPARE total=18 failed=0（18/18 PASS；blend_const_color max_err=1、glass_fbfetch_c1 max_err=0.0014648、g3_* max_err=0）。

## 2. 现象与已有记录

批 18～19 记录 §3 与多媒体验证 §5 在案。

## 3. 测试范围

b5r55 把 18 个样例的设备输出与固定参考图按各自容差比较，结果为 COMPARE total=18 failed=0。该结论覆盖这一组材质场景。[批 18～19 记录](../progress/2026-11-28-batch18-results.md)

## 4. 推测

无。

## 5. 已排除的原因

不适用（验收项已闭合）。

## 6. 修复方向

无；作为回归基线保留。

## 7. 缺口与所需条件

无。

## 8. 轮次与产物

纯静态评估，无轮次。

## 9. 12 月 6 日的日常载荷回归

在 K90 上使用系统安装的驱动，与 Apple GPU 生成的参考图比较。22 项材质和 18 项纹理寻址全部通过。运行 `material_regress_check.py --work-dir DIR` 生成参考与设备探针，`--compare REF_DIR DEVICE_DIR` 核对全部像素。[格式 94 与寻址回归](2026-12-01-rca-g2-fbfetch.md#14-日常驱动的单级线性采样修复)
