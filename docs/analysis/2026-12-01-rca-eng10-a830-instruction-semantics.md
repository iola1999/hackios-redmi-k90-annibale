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

## 9. 2026-12-28 离线 Mesa 26.2.5 A830 ISA 实测

本轮使用隔离构建的 Mesa 26.2.5（全 67 份补丁）离线 A830（`0x44050001`）`ir3` 编译器，直接复跑 `discardcheck.py`、`fbfetchcheck.py` 与 `vattrcheck.py`，主机侧指令形态检查不再跳过 `ir3`：

- **`discardcheck.py -v`（2/2 通过，`ir3: 2 compiled, 0 SKIPPED`）**：真实 A830 反汇编确认 `nir_intrinsic_demote` 在 `0x44050001` 上编译为 `(ss)kill p0.x`，并保留辅助泳道存活直至导数计算完成。`discard_all` 生成 `cmps.s.ne hup0.x, h(1), hc0.x` → `(ss)kill p0.x` → `end`（4 条主指令 + 10 条前导码指令）；`discard_quad` 在 `(ss)kill p0.x` 之后执行 `mul.f r0.x, (last)r0.x, c0.z`、`dsxpp.1` 与 `dsxpp.1.p`，最后在 `(eogm)nop` 处结束辅助泳道（`last-helper = 27`，未将 `3 * x` 上提越过 `kill`），符合 Metal `discard_fragment()` 保留 quad 导数的语义。
- **`discardcheck.py` 正则缺口**：实测发现 `tools/air/discardcheck.py` 第 242～243 行的统计正则 `^\s*(kill|demote) ` 未兼容 `(ss)` 同步前缀，导致反汇编含 `(ss)kill p0.x` 时仍打印 `0 kill, 0 demote`；后续解除 `tools/air/` 冻结后应改为允许可选括号前缀。
- **`fbfetchcheck.py`（7/7 通过，`0 SKIPPED`）**：`float4`（target 0）、`half4`（target 0）与标量 `float`（target 2 读 / target 0 写）在 A830 上均编译为 `isamm.a.s2en.uniform.base0 (f32)(...)r1.z, r0.x, r40.x`，验证 `0016-nir-lower-fb-read-zero-layer.patch` 与 A830 帧缓冲读取指令生成正常；其余整数目标拒绝、未使用参数不触发读取、`raster_order_group` 提示与越界拒绝均通过。
- **`vattrcheck.py`（16/16 通过）**：`QuartzCore` 37 个顶点模块中 18 个含 `air.vertex_input`（58 个属性，其中 50 个生成 VFD 读取、8 个 `air.arg_unused` 零开销），与 `ENG-08` 实测的 `QuartzCore` 顶点模块 100% 通过 A830 `ir3` 编译一致。

主机侧 ISA 与降级契约均已闭环；剩余需真机 GPU 执行的项仅限 `discard_all`/`discard_quad` 的实际像素输出比对（`discardcheck.py --emit` / `--check`）与 `ENG-09` 真机像素回归。
