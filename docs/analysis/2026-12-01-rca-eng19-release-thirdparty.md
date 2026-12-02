# ENG-19 后续 Release 的第三方内容分发核对评估（2026-12-01）

跟进：docs/backlog/engineering.md ENG-19。适用版本：分支 k90-port 当前工作树。分析范围：静态（流程评估项）。

## 1. 结论（已定因：核对链已完善并过审，无未结根因）

批 16 已完善 `tools/release/build-release.py`（419 行）并过审：LICENSES 补齐 TrollStore.LICENSE（MIT+BSD-4-Clause）与 qualcomm-gpu-firmware.NOTICE.txt，sources() 补入 4 仓 commit 校验，新增 LICENSES/THIRD_PARTY_PROVENANCE.json 覆盖 mkbootimg/avbtool/apfs-tool 与 VENDOR_FIRMWARE 本地提取项；三项前置测试通过。

## 2. 现象与已有记录

开源准备记录与开发指南 §10 在案。

## 3. 发布脚本核查

VENDOR_FIRMWARE 列出本地提取输入。sources() 检查输入归属，未登记的固件文件会导致打包失败。测试覆盖的是脚本行为，发布附件还需逐版本核对。[发布构建脚本](../../tools/release/build-release.py)

## 4. 推测

无。

## 5. 已排除的原因

「第三方内容登记不全」——已补齐并测试，排除。

## 6. 修复方向

无；后续若 P14 新增手机侧传感器提取文件须同步登记进 VENDOR_FIRMWARE，下次发版按 build-release.py 复核输出清单。

## 7. 缺口与所需条件

下次发版时复核（流程驱动）。

## 8. 本次校验

本次复跑[发布来源测试](../../tools/release/test-build-release-provenance.py)，5 项成功。
