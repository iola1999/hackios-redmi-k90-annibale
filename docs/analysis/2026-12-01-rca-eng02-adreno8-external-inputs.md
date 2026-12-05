# ENG-02 adreno8 与 ir3 的外部输入对照测试评估（2026-12-01）

跟进：docs/backlog/engineering.md ENG-02。适用版本：分支 k90-port 当前工作树。分析范围：静态（评估项）。

## 1. 对照测试范围

批 16 的 test-ir3-output-contracts.py 使用指定的 Mesa 归档通过。该批核对的 13 项外部输入测试需要厂商源码或设备模块。这个数量只适用于当时选定的子集。

## 2. 现象与已有记录

合入前检查与主机测试入口在案；批 16 `#596`/`#603` 记录在案。

## 3. 测试入口

主机运行器通过 INPUTS 与 GPU_INPUTS 将已配置的外部输入传给各脚本，脚本依约返回跳过或测试结果。输入缺失的项目不计入成功。[运行器](../../tools/run-host-tests.py)

## 4. 推测

无。

## 5. 历史适用范围

批 16 的 failures=0 属于该次 IR3 对照；其他驱动路径的覆盖按各脚本分别统计。

## 6. 12 月 5 日复跑

补齐固定版本的外部输入后，13 项 Adreno 对照测试全部成功。首次复跑有两项测试在编译夹具时失败。内核 `94934c87` 修复了 aperture 测试遗漏的 LPAC 流及匹配槽定义，以及 clock 测试遗漏的运行状态。4 KiB 和 16 KiB 页大小均通过，9 个移除保护条件的变异版本均被检出。[逐项结果](../../out/eng02-adreno.O9c7Javf/host-final.log) · [输入清单](../../out/eng02-adreno.O9c7Javf/sources.json)

输入含 21 份固定版本的公开源码文件和本机原厂 `vendor_dlkm` 分区中的 `msm_kgsl.ko`。模块 SHA-256 为 `14aea73aa60814273a51f8e145e3b491471600466ddf6f42b7c45e1716b2bfd7`。IR3 对照另以本地 Mesa 26.2.5 源码归档复跑成功。[IR3 结果](../../out/platform-recovery.61EgCN7d/ir3-contracts.log)

在同时具备上述输入、Mesa 构建依赖和 WPA 对照依赖的宿主环境中，仓库统一入口最终运行 246 项，全部成功，跳过 0 项。[全量日志](../../out/platform-recovery.61EgCN7d/host-verified.log)
