# ENG-10 Mesa 26 主机检查跳过的 A830 指令与执行语义评估（2026-12-01）

跟进：docs/backlog/engineering.md ENG-10。适用版本：分支 k90-port 当前工作树。分析范围：静态（评估项）。

## 1. 结论（跳过：剩余项依赖 A830 实际执行环境，属环境条件项）

批 14 已验收：fbfetchcheck 7/7、vattrcheck 16/16、QuartzCore 18/37 顶点着色器 58 个输入属性核对完成。discardcheck 输出 2 of 2 shapes as expected 且 ir3 0 compiled 2 SKIPPED——剩余 discard/demote、framebuffer fetch 与 vertex fetch 编译和像素结果对照需实际 A830 执行环境，属环境条件项。

## 2. 现象与已有记录

Mesa 分析 §8/§10.2/§10.3 在案。26.x 无离线 ir3 编译入口已确认。

## 3. 复核依据

fbfetchcheck.py、vattrcheck.py 和工具级 test-corpus-discard.py 覆盖结构、属性和跳过统计。结构通过可用来设计设备试验。

## 4. 推测

无。

## 5. 验证范围

主机结构检查可判断着色器形状和属性映射。A830 指令执行与输出像素需要相应的设备测试。

## 6. 修复方向

具备 A830 环境后补跑三项对照（条件触发）。

## 7. 缺口与所需条件

A830 实际执行环境（外部条件。ENG-09 的 material_regress_ios 真机路径是现成载体候选）。

## 8. 来源

[fbfetchcheck.py](../../hackios-xnu-userland/tools/air/fbfetchcheck.py)、[vattrcheck.py](../../hackios-xnu-userland/tools/air/vattrcheck.py)及[Mesa 版本分析](mesa-rebase-2026-10.md)。
