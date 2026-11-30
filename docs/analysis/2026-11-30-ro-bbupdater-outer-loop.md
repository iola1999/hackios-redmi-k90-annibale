# BBUpdater 外层循环与能力函数只读分析（题 4）

跟进：`docs/analysis/2026-11-30-ro-baseband-itemlist-followup.md` 第 5 节新增的回环赋值与缺口 1。适用版本：iOS 26.6.2（23G90）、iPhone18,3；地址为抽出库地址（与共享缓存原地址相同）。分析日期：2026-11-30。范围：只读逆向，未碰设备。子题 notes 在 `out/ida/ro-2026-11-30/b3-4/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话用 idalib 复核两条（session 14e1e809、b30d0d72）：

1. decompile 0x1cde36964：函数为 `capabilities::radio::mav25Plus`，once 初始化后返回缓存字节 =（`_TelephonyRadiosGetRadio()` == 18），与 notes 逐行一致。复核成立。
2. get_bytes 核对两处指令：`CMP W8,#2`+`CSEL`+`STR` 覆写序列与回环点 `MOV W8,#0x100; STR` 序列字节级一致。复核成立。

## 2. 回环 256 是死存储（问题 1 答案，已确认）

外层函数 `sub_20E1094E4` 的模式变量是栈上 u32：入口初始化 256；回环点（0x20e109900）先重置 256 再进 connect。但 connect（`sub_20E108444`）在 parse Hello 成功后、组 Hello Response 前无条件执行 `*a2 = v6`（0x20e10857c），v6 = 设备 Hello mode（override 字段 ==2 时强制 2），所有成功返回路径都经过该写。dispatch 调用点在 connect 返回后重新 `LDR W1,[SP,#var_FC]`。

结论：回环后主机实际按下一次 connect 收到的设备 Hello mode 走，主机自置的 256 在重连路径永远不生效。mode 256 到 dispatch 的唯一主机侧路径是 a4 bit0==1 的首轮直派（跳过 connect、无 Hello 交换），且该路径恰好一轮后必退出（回环点 bit0==1 直接返回成功）。a4 bit0 在 dispatch 内另控制跳过 config 步，三处行为一致指向「Maverick 续传／免重连单轮」语义；调用方实传值未确认（缺口 1），若恒传 0 则该路径为死路径，回环行为完全由设备驱动。

补充修正 followup §5 的一处表述：置 256 不只发生在 Done==0 回环，mode 0／3／256 三条回环支路都汇到同一回环点。

## 3. MEMORY[0x2118087F0] 是 mav25Plus()（问题 2 答案，已确认）

该地址在共享缓存子缓存 .37 的跳板区（不属于任何 image text 段；两库相距约 1 GB 超 BL 范围必须走跳板），16 字节 ADRP+ADD+BR trampoline 解码目标 0x1cde36964，`dsc.py exports` 精确命中 `__ZN12capabilities5radio9mav25PlusEv`。followup §7 推测 1 猜的 `maverick()` 被证伪——maverick() 真实存在于 0x1cde34d08 且有相邻跳板 0x2118087E0，但 mode 256 分支调的是 mav25Plus()。

实现（已确认）：

- `mav25Plus()` = 缓存的（`_TelephonyRadiosGetRadio()` == 18），探测函数在 libTelephonyUtilDynamic（0x1aaee6c5c）。
- `maverick()` = 缓存的（`_TelephonyRadiosGetRadioVendor()` == 1），探测函数在 0x1aaee6df0。
- BBUpdater 内 mav25Plus() 有 14 处调用：dispatch 0x20e0c8544、nonce、hash query 解析、`sub_20E0E7D8C` 起 8 处成簇（EUR25 清单 SequencerRam 等 MAV25 专有镜像项门控，item type 16419）；maverick() 5 处。
- hash query 解析按 mav25Plus() 真假选 248／200 字节两种结果布局，与 sahara 文档 type 165 协议版本长度差异互相印证。

## 4. 对桥模拟的直接影响（已确认推论）

- Done Response +8 给 0 只会让主机重连等设备下一个 Hello；主机不会自行进入 Maverick。桥里模拟端要哪个 mode 就在每次 Hello 的 mode 字段给哪个值（override==2 除外）。
- 主机进入 Maverick 分派的现实路径只有设备 Hello mode=256；进入后的布局版本由主机侧 mav25Plus() 决定，而它取决于主机对电台类型的探测——K90 桥环境下该探测返回什么未知（缺口 2），这决定 MAV25 专有镜像项是否进清单。

## 5. 推测

1. a4 bit0 语义为「复用已有连接做一轮免 Hello 的 Maverick／跳过 config」，调用方实传值未确认。
2. dispatch mode 256 分支 mav25Plus() 真假两支差异为 Maverick 协议版本／哈希个数选择（协议 4 vs 3）。
3. 电台枚举 18 对应 MAV25 代、vendor 枚举 1 对应 Maverick 系厂商，枚举值表未见。
4. dispatch 默认 a4 取 Hello status 字段减 8，推测与哈希个数或镜像计数相关。

## 6. 缺口

1. 外层循环 a4 的最终调用方与实传值（需沿三张虚表向上追虚调用链或真机日志）。
2. `_TelephonyRadiosGetRadio()` 的电台枚举来源（IORegistry／设备树／boot-args 探测链）及 K90 桥环境下的取值。需要分析 libTelephonyUtilDynamic 初始化路径或真机日志。
3. dispatch mode 256 分支两支的逐字段差异。
4. override 字段（对象 +4284）的写入方。
5. `maverick()` 5 处调用点上下文未逐个展开。

## 7. 统计与产物

已确认 4 组（10+1+11+2 条）、推测 4 条、缺口 5 条。IDA 库：`out/ida/ro-2026-11-30/b2-6a/libBBUpdaterDynamic.dylib.i64`、`out/ida/ro-2026-11-30/b3-4/libTelephonyCapabilities.dylib.i64`（本题新抽）；主会话复核同两库。工具坑记录：dsc.py 的 disasm/vcalls 需要 capstone，须用 python3.12 不带 -I；vcalls 认不出 PAC 认证虚调用。
