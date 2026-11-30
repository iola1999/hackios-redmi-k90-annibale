# BBUpdater 镜像清单、Hello mode 与 Maverick 跟进只读分析

本文是 `docs/analysis/2026-11-30-ro-baseband-sahara.md` 第 4 节缺口的跟进：item list 内部编号与文件名／发送顺序、Hello mode 0／1 语义、MAV25 是否强制 Maverick。适用版本：iOS 26.6.2（23G90）、iPhone18,3。分析日期：2026-11-30。范围：`libBBUpdaterDynamic.dylib` 只读反编译。地址为共享缓存地址，抽出库保留同一地址。

## 1. 核对

1. 主会话在 `b2-6a/libBBUpdaterDynamic.dylib` 原始字节中核对：`item not found in item list`、`Next image requested`、`All images transferred`、`unexpected hello disconnect mode`、`not performing disconnect as the previous mode was CommandMode`、`OQC Magic is not supported on MAV basebands` 全部存在。与 notes 一致。
2. 主会话核对 saveImages 提取顺序涉及的 18 个文件名字符串：全部存在于二进制中。与 notes 一致。
3. 主会话审阅时补做 IDA 复核：38 路跳表的类型范围断言与 16396→8、16397→25、16417→5、16403→`CAL\0`、16428→`POW\0` 五项映射一致；Disconnect 把 Done Response +8 写入模式变量、外层 0／1／2／3／256 分支与 sendImage 按 item+24 匹配均一致。外层对值 0 的回环处理补在第 5 节。

复核原文见 `out/ida/ro-2026-11-30/b2-6a/review-main.md`。本题材料用 `dsc.py extract --flatten-pointers` 重新抽出，4851 个数据指针被还原；离线 ADRP+ADD／BL 扫描补齐了 IDA 未建的数据 xref。

## 2. item 对象模型与编号映射

`sub_20E107830`（来源文件字符串 `BBUEUR10Programmer.cpp`）是 `EUR10Item` 构造函数，签名 `(item, type, imageObject)`。type 必须落在 16391～16428，否则断言 `Unrecognized BBU Programmer item type`。38 路 switch（跳表 `jpt_20E107890`）按 type 把另一个常量写入 `item+24`，并对 imageObject 做 dynamic_cast 类型校验。

`sendImage`（`sub_20E10AA84`）用 `item+24` 与设备 Read Data 的 image id 匹配。因此 +24 是线上协议编号（Sahara image id），+8 是主机内部镜像类型枚举，设备请求的是 +24 值。

完整映射表（type → 线上 id → 校验类 → 文件）：

| type | 线上 id | 校验类 | 文件 |
|---:|---:|---|---|
| 16391 | 21 | BBUEURSBLImage | sbl1.mbn（EUR20 系） |
| 16392 | 23 | BBUEURRPMElfImage | RPM elf（EUR10 系） |
| 16393 | 6 | BBUEURELFImage | ELF（EUR10 系） |
| 16394 | 28 | BBUEURDSPImage | DSP |
| 16395 | 31 | BBUEURMBAImage | mba（EUR10 系） |
| 16396 | 8 | BBUEURQDSP6SWImage | qdsp6sw.mbn |
| 16397 | 25 | BBUEURTZImage | tz.mbn |
| 16398 | 30 | BBUEURWDTImage | WDT |
| 16399 | 29 | BBUEURACDBImage | acdb.mbn |
| 16400 | 16 | BBUEURXblCfgImage | xbl_cfg.elf |
| 16401 | 17 | BBUEUREFSImage | efs（efs1/2/3.bin 系） |
| 16402 | 20 | BBUEURMBAImage | mba |
| 16403 | `CAL\0` | BBUEUREFSImage | 校准文件 |
| 16404 | `PROV` | BBUEUREFSImage | provisioning 文件 |
| 16405 | `PAC\0` | BBUEUREFSImage | PAC 文件 |
| 16406 | `ACT\0` | BBUEUREFSImage | 未确认具体文件 |
| 16407 | `CFG\0` | BBUEURBBCFGImage | bbcfg.mbn |
| 16408 | 40 | BBUEURAPDPImage | apdp.mbn |
| 16409 | 41 | BBUEURDevcfgImage | devcfg.mbn |
| 16410 | 42 | BBUEURSecImage | sec.elf |
| 16411 | 33 | BBUEURHYPImage | hyp.mbn |
| 16412 | 23 | BBUEURAOPImage | aop.mbn |
| 16413 | 34 | BBUEURMDMDDRImage | mdmddr（EUR20 系） |
| 16414 | 37 | BBUEUROEMMiscImage | multi_image.mbn |
| 16415 | 36 | BBUEURQTIMiscImage | multi_image_qti.mbn |
| 16416 | 38 | BBUEURXblCfgImage | xbl_cfg.elf |
| 16417 | 5 | BBUEURUEFIImage | uefi.elf |
| 16418 | 48 | BBUEURXblSupportImage | xbl_support.elf |
| 16419 | 21 | BBUEURSequencerRamImage | sequencer_ram.elf |
| 16420 | 21 | BBUEURSignedFirmwareSOCViewImage | signed_firmware_soc_view.elf |
| 16421 | 21 | BBUEURXBLscImage | xbl_sc.elf |
| 16422 | 49 | BBUEURShrmImage | shrm.elf |
| 16423 | 50 | BBUEURCpucpImage | cpucp.elf |
| 16424 | 51 | BBUEURAOPDevCfgImage | aop_devcfg.mbn |
| 16425 | 53 | BBUEURQdsp6SwDtbsImage | qdsp6sw_dtbs.elf |
| 16426 | 54 | BBUEURQupv3FwImage | qupv3fw.elf |
| 16427 | 34 | BBUEUR25MDMDDRImage | mdmddr.mbn（EUR25） |
| 16428 | `POW\0` | BBUEURPTImage | pt.mbn |

四个 type（16391／16419／16420／16421）同写线上 id 21，均属 boot chain 镜像；设备请求 id 21 时命中列表中第一个 +24==21 的项。type 16412 与 16392 同写线上 id 23。推测真实列表里同一设备代只装其中一部分，不会冲突。

## 3. 清单组装与提取顺序

item 工厂 `sub_20E1199E4` 按 type 范围分四族：16391～16428 对应 EUR10Item（32 字节），20480～20487 对应 ICE16 系，16385～16390 与 8192／8193 对应 EUR2 系。工厂调用点共三簇：32 个在 EUR25 清单（0x20e066xxx），22 个在 0x20e087xxx，8 个在 ICE16 系（0x20e0acaxxx）。

`BBUEUR25UpdateSource::saveImages`（`sub_20E068FA4`）按固定嵌套级联把 24 个文件从 zip 提取到 bbfw 目录，顺序为：sequencer_ram.elf → signed_firmware_soc_view.elf → xbl_sc.elf → apps.mbn → qdsp6sw.mbn → tz.mbn → acdb.mbn → bbcfg.mbn → apdp.mbn → devcfg.mbn → sec.elf → hyp.mbn → aop.mbn → multi_image.mbn → multi_image_qti.mbn → xbl_cfg.elf → uefi.elf → xbl_support.elf → shrm.elf → cpucp.elf → aop_devcfg.mbn → qdsp6sw_dtbs.elf → qupv3fw.elf → pt.mbn。

item list 的插入顺序按槽位读序为 SequencerRam、SignedFirmwareSOCView、XBLsc、APDP、Devcfg 等，boot chain 三件套最先插入清单。

## 4. 发送顺序由设备驱动

第二阶段每次会话由设备在 Read Data（type 3）里按线上 id 请求单个镜像；主机在 item list 里找 `item+24 == id` 的项发送，找不到记 `item not found in item list`。主机没有主动推送顺序；sendImage 里的 id 到 1～33 的映射只写入统计对象，不影响发送内容。

对模拟端的意义：设备请求哪个 id，主机就发哪个文件，顺序由设备决定。

## 5. Hello mode 0／1 语义（缺口闭合）

关键事实：外层循环在断连后判断的 mode 来自 Done Response，不再来自 Hello。`sub_20E108DE0`（Disconnect）解析 Done Response（type 6）后把 +8 的 u32 写入同一个变量，覆盖 connect 写入的 Hello mode。随后外层判断：

- 0（Pending）：日志 `Next image requested`，重连要下一个镜像。
- 1（Complete）：日志 `All images transferred`，退出成功。
- 2（MemoryDebug）：静默退出成功。
- 3 或 256：回环重连；mode 3 时跳过 disconnect。

外层函数是 `sub_20E1094E4`，分支在 `0x20e109c4c` 一带。值为 0 时同样回环：参数 `a4` 的 bit 0 为 0 时把模式变量置 256 后重连，为 1 时直接返回成功。这个 256 会被下一次 connect 写入的设备 Hello mode 覆盖，回环后主机按设备给的 mode 走，见[BBUpdater 外层循环](2026-11-30-ro-bbupdater-outer-loop.md)。
- 其他：日志 `unexpected hello disconnect mode %u, %s`，按错误退出。

上一批「mode 0／1 都走同一条发送路径」的表面矛盾由此消解：本轮该传的镜像照传，设备在 Done Response +8 里告诉主机是否还有后续。Hello 中的 mode 只决定本轮走哪条分派路径（0／1 传镜像、2 memory debug、3 command、256 maverick），主机在 Hello Response 里回显；override 字段为 2 时强制 MemoryDebug。

## 6. Maverick（type 165）主机侧结构

`sub_20E0C8454` 的 mode==256 分支：先调 `capabilities::radio::mav25Plus()`（见[BBUpdater 外层循环](2026-11-30-ro-bbupdater-outer-loop.md)）；取 nonce；调虚表 +192 发送 hashes；按标志位决定是否跳过 config；调虚表 +200 收尾。

除第 5 节 Done 返回 0 时的回环赋值外，未见主机把 mode 改写为 256 的代码，override 只支持 2。按现有证据，走不走 Maverick 由设备在 Hello 里申报决定。旁证：字符串 `OQC Magic is not supported on MAV basebands`、导入符号 `capabilities::radio::mav25Plus()`。推测 Maverick 的强制条件在设备端，主机能力位只决定主机能否配合完成。

## 7. 推测

1. 少数非直读命名（Apps、DSP、MBA、WDT、RPMElf、EFS、ACT）的具体文件名未确认，它们属 EUR10／EUR20 系，saveImages 级联不含。
2. 槽位 0xc0 与 0xc8 两份 xbl_sc 推测分别是 normal 与 restore 用途，未逐个核对文件名字符串。

## 8. 缺口

1. 已回答：`MEMORY[0x2118087F0]` 是共享缓存跳板，目标为 libTelephonyCapabilities 的 `capabilities::radio::mav25Plus()`，见[BBUpdater 外层循环](2026-11-30-ro-bbupdater-outer-loop.md)。
2. MAV25 设备端是否强制 Maverick，需要真机 Sahara 抓包或高通／苹果资料。
3. 32 连发块每个块的 type 常量序列，块内 helper 含条件逻辑，未逐个还原。
4. 16408～16418 在 sendImage 统计映射中出现的原因（线上 id 与内部 type 命名空间混用）未证实。
5. ICE16 系 item 语义与 `a4`／`a5` 标志位的调用方来源未展开。

## 9. 统计与产物

- 已确认 7 组（含 38 行映射表）、推测 5 条、缺口 6 条；notes 在 `out/ida/ro-2026-11-30/b2-6a/notes.md`。
- 主要 IDA 输入：`out/ida/ro-2026-11-30/b2-6a/libBBUpdaterDynamic.dylib`（flatten-pointers 重抽，会话 b2-6a-bbuflat）。
- 辅助产物：`typeinfo_scan.txt`、`factory_args.txt`。
