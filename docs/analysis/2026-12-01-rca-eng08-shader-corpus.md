# ENG-08 23G90 着色器清单与最小 corpus 评估（2026-12-01）

跟进：docs/backlog/engineering.md ENG-08。适用版本：分支 k90-port 当前工作树。分析范围：静态（评估项）。

## 1. 结论（跳过：本地部分已验收，剩余属外部环境条件项）

批 14 实测 `corpus.py --ir3`：container 3971/3971、reader 3971/3971、translate 549/3971（各库分项在案），`ir3 SKIPPED 549`、`archives SKIPPED 5`——IR3 编译与执行统计需在具备离线/真机 A830 IR3 编译器与 GPU 执行环境的节点补跑，属环境条件项。

## 2. 现象与已有记录

`metallib.py`/`air_env.py`/`corpus.py`/`test-corpus-discard.py`（4/4 通过）在案。

## 3. 语料覆盖

23G90 的 3971 项均通过容器读取；已有翻译结果覆盖 549 项。IR3 阶段跳过 549 项，另有 5 个 archive 跳过。本次复跑工具级 test-corpus-discard.py，4 项成功，未执行目标 GPU 上的全部语料。

## 4. 推测

无。

## 5. 已排除的原因

「corpus 工具链缺失」——齐备且测试通过，排除。

## 6. 修复方向

具备环境后补跑 IR3 编译与执行统计；为拒绝项提炼可公开的自编最小 shader（条件触发）。

## 7. 缺口与所需条件

A830 IR3 编译器与 GPU 执行环境（外部条件）。

## 8. 来源

[语料运行器](../../hackios-xnu-userland/tools/air/corpus.py)与[工具级测试](../../hackios-xnu-userland/tools/air/test-corpus-discard.py)。

## 9. 未翻译项分类

按 `out/eng10-corpus.json` 的模块行统计，11 月 27 日的 3422 个失败结果分成六类。同一错误只去掉具体指令位置，保留失败阶段和接口名称。

| 翻译器报告的原因 | 模块数 |
|---|---:|
| 库函数 air.visible | 1956 |
| 缺入口元数据 | 1145 |
| 输入接口 air.visible_function_table | 300 |
| compute 阶段隐式 imageblock | 13 |
| builtin read sampler 签名 | 6 |
| 从空指针加载 | 2 |

前三类共 3401 项。采集对象包括库函数，不能用 3422 除以 3971 作为应用绘制失败率。两项空指针失败在后续 QuartzCore 单库报告已有翻译输出。后续报告只覆盖该库，整套语料未在同一工具版本复跑。[QuartzCore 两次翻译对照](2026-12-01-rca-g7-tile-kernels.md#9-相同模块的两次翻译)
