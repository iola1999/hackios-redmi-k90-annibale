# ENG-01 后续正式 Release 的干净克隆验证评估（2026-12-01）

跟进：docs/backlog/engineering.md ENG-01。适用版本：分支 k90-port 当前工作树。分析范围：静态（流程评估项）。

## 1. 结论（已定因：验证链对 v0.2.4 完整闭合，无未结根因）

v0.2.4 已完成新克隆全量构建、四平台 apfs-tool、双平台 assemble.py 与 boot_a 真机验证。批 24 合入 `85-config%newvers.pl.patch` 固定 KERNEL_BUILDER 并在 12377-b24 生效。发版前置单测 test-build-release-provenance（4/4）、test-localfiles（8/8）、test-assemble-wifi（4/4）均通过。

## 2. 现象与已有记录

backlog 行与批 24 记录 §2/§6 在案。Release 执行清单 §9 列历次发版问题。

## 3. 复核依据

批 24 留有 v0.2.4 构建核对。发布清单第 9 节以及发布提交 0a34fb2、52d073c 分别记录 v0.2.5、v0.2.6，已改正报告时态。

## 4. 推测

无。

## 5. 发布后的核对

v0.2.5 和 v0.2.6 均已发布。两个版本各自的内核差异及核对方法记在[发布清单](../plan/release-checklist.md)。

## 6. 后续版本

下次发布按实际候选版本重新进行干净克隆构建与产物核对。历史构建结果只适用于其版本。

## 7. 验收范围

每版保留构建输入、产物校验与对应真机轮次。

## 8. 轮次与产物

纯静态评估，无轮次。
