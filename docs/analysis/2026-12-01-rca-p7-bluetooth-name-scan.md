# P7 蓝牙名称与扫描根因排查（2026-12-01）

跟进：docs/backlog/platform.md P7。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/p17/notes.md` P7 节（已确认 7/推测 3/缺口 4）。

## 1. 结论

本项目 userland 源码中只在 mg_test 看到 UserAssignedDeviceName 查询；打包器过滤了 lockdown 服务。当前资料未给出苹果闭源服务的完整写入路径，也没有设备重命名前后的 HCI 名称读回。扫描过滤差异仍待设置页与命令行对照。

## 2. 现象与已有记录

bluetoothd 真机实证在运行（批 29 快照 pid 46）。批 24 教训：MobileGestalt 缓存全清策略曾致相机图标回归，改保留策略需用户知情。

## 3. 已确认的范围

mg_test.c 的查询清单包含 UserAssignedDeviceName。mkjobs.py 的 DENY 包含 lockdown。两处源码可分别确认查询入口和打包选择。

## 4. 推测

改名后重启会因缓存清除致名称丢失（可真机验证）。

## 5. 已排除的原因

当前材料仅覆盖移植源码和已检查的系统服务，未定位名称丢失的具体步骤。

## 6. 修复方向

随 P18 持久化决策一起定名称写入路径；不单独立项。

## 7. 缺口与所需条件

`mg_test` 读数、HCI `0x0c13/0x0c14` 实发内容、设置页 vs 命令行扫描对照——纯观测轮。

## 8. 轮次与产物

notes：`out/rca-2026-12-01/p17/notes.md`。复核记录：UserAssignedDeviceName 命中分布核对一致。
