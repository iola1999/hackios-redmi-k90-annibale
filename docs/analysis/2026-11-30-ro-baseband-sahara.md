# BBUpdater 第二阶段与 Sahara 通道只读分析

适用版本：iOS 26.6.2（23G90）、iPhone18,3／V57AP。分析日期：2026-11-30。范围：本地 rootfs、dyld shared cache、`out/ida/bb-1129/` 已有 IDA 库，以及本题抽出的 `libETLSAHDynamic.dylib`；不修改代码，不触碰设备。

## 1. 核对

主 agent 抽查了三条已确认结论，均与 notes 一致。核对对象是 `_ETLSAHCommandReceive`、`_ETLSAHCommandParseHello` 与 `sub_20E108444`；详细片段如下。

1. `out/ida/ro-2026-11-30/t3/libETLSAHDynamic.dylib` `_ETLSAHCommandReceive`（session `review-t3-etlsah`）：IDA 反编译 0x2a2df1838 起显示 `a4 < 8` 返回失败；从 ring buffer 读前两个 u32 到 `a3`/`a3+4`；`length >= 8` 且调用者缓冲 `a4-8` 可容纳时复制 `length-8` 字节并前进 ring buffer；否则打印 `Command of type %u, length %u has invalid length`。与 notes §1.2 一致。
2. 同一库 `_ETLSAHCommandParseHello`：IDA 反编译 0x2a2df1e24 起显示 type 必须为 1，`a1[2]`、`a1[3]`、`a1[4]`、`a1[5]` 依次写入 version/supported/status/mode 输出；reserved 指针为 `a1+6`，长度为 `length-24`。与 notes §1.2 一致。
3. `out/ida/bb-1129/libBBUpdaterDynamic.dylib` `sub_20E108444`（session `review-t3-bbu`）：IDA 反编译 0x20e108518 显示调用 receive 时参数为缓冲 128、超时 40000；0x20e108964 调 create Hello Response 时 reserved 指针参数为 `&v68`、reserved 长度 24；0x20e108998 发送超时 40000。与 notes §1.3 一致。

结论：抽查的三条“已确认”均一致。notes 中 Hello Response 固定 length 48 是由 create 函数保证，本轮复核直接确认的是 BBUpdater 传入 128 字节输出缓冲与 24 字节 reserved；固定 48 仍建议在文档中引用 `_ETLSAHCommandCreateHelloResponseExt` 本身的反编译作为出处。


主会话审阅时另核对两处：`sub_20E10B46C` 0x20e10b4b0 以超时 `0x2710`（10000）接收，随后按 type 4 与 3 分派；`sub_20E10BD7C` 0x20e10be7c 以超时 `0xEA60`（60000）发送镜像数据。与第 2 节 1.3 时序表第 5、6 行一致。

地址说明：`libBBUpdaterDynamic.dylib` 与 `libPCITransport.dylib` 的地址是 `out/ida/bb-1129/` 下抽出后的库地址（与共享缓存原地址相同）；`libETLSAHDynamic.dylib` 是本题抽到 `out/ida/ro-2026-11-30/t3/` 后的库地址（也与共享缓存原地址相同）。「主机」指 iOS/BBUpdater，「设备」指 Sahara 对端（原生为 SBL/programmer）。

## 2. 已确认

### 1.1 第二阶段使用的类与传输对象

- MAV25 的 loader 类型名是 `BBUEUR25Loader`，但 Sahara programmer 类型名是 `BBUEUR20Programmer`。类型名证据：`18BBUEUR20Programmer` 在 `libBBUpdaterDynamic.dylib` `__TEXT.__const` 0x20e16d808；`19BBUEUR25Initializer`、`14BBUEUR25Loader` 分别在 0x20e169b01、0x20e16d308。
- `BBUEUR20Programmer` 虚表在 0x28237d608。关键槽位：+0xa0 `sub_20E1094E4`（Sending Images 循环）、+0xb8 `sub_20E108444`（Hello 连接）、+0xd8 `sub_20E0C8454`（按 Hello mode 分派）、+0xe0 `sub_20E10AA84`（发送镜像）、+0xe8 `sub_20E10B46C`（接收 Read Data / End of Image Transfer）、+0xf0 `sub_20E10BD7C`（发送镜像数据）、+0xf8 `sub_20E108DE0`（Done/断开）、+0x100 `sub_20E0C8FD8`（Command Mode）、+0x108 `sub_20E0C8E4C`（Switch Mode）、+0x110 `sub_20E0C950C`（DDR Cal Data）。
- programmer 构造把 `capabilities::programmer::connectAttemptCount()`、connectTimeout、commandTimeout 存入对象 +68/+72/+76：`sub_20E0FA86C` 0x20e0fa8a8-0x20e0fa8c0。对 23G90 `libTelephonyCapabilities.dylib` 的机器码读出常量：connectTimeout 10000、connectAttemptCount 8、commandTimeout 1000（函数 0x1cde348dc、0x1cde34974、0x1cde34a0c 中的 `mov w8,#10000/8/1000`）。单位在函数名和二进制中没有直接写出；从调用点数值形态看是毫秒，但这层解释见「推测」。
- `libETLSAHDynamic.dylib` 是独立协议库，导出符号给出了全部包构造函数名称和地址，例如 `_ETLSAHCommandReceive` 0x2a2df1838、`_ETLSAHCommandParseHello` 0x2a2df1e24、`_ETLSAHCommandCreateHelloResponseExt` 0x2a2df1f2c、`_ETLSAHCommandSend` 0x2a2df1750、`_ETLSAHSendReadData` 0x2a2df17c0。

### 1.2 Sahara 包头与包类型

所有普通命令至少以两个 little-endian u32 开头：`command`、`length`。`_ETLSAHCommandReceive`（0x2a2df1838）先等 ring buffer 中有至少 8 字节，再读 length；length 小于 8 或调用者缓冲区放不下时记 `Command of type %u, length %u has invalid length` 并失败。它按 length 收满一整包后才返回；复制内容包括 8 字节头。

| type | 名称 | 已确认字段 | 出处 |
|---:|---|---|---|
| 1 | Hello | +8 version，+12 supported/min version，+16 status，+20 mode，+24 起 reserved；parse 返回 reserved 指针和 `length-24` | `_ETLSAHCommandParseHello` 0x2a2df1e24 |
| 2 | Hello Response | 固定 length 0x30；+8/+12/+16/+20 同 Hello；+24..+47 为 24 字节 reserved | `_ETLSAHCommandCreateHelloResponseExt` 0x2a2df1f2c |
| 3 | Read Data | length 至少 20；+8 image id，+12 data offset，+16 data length | `_ETLSAHCommandParseReadData` 0x2a2df2b14 |
| 4 | End of Image Transfer | +8 image id，+12 status；length 为 8 或 12 时 parse 失败，正常形式是 16 | `_ETLSAHCommandParseEndOfImageTransfer` 0x2a2df2bd0 |
| 5 | Done | length 8，无额外字段 | `_ETLSAHCommandCreateDone` 0x2a2df2c9c |
| 6 | Done Response | +8 一个 u32；length 为 8 时 parse 失败，正常至少 12 | `_ETLSAHCommandParseDoneResponse` 0x2a2df2cbc |
| 11 | Command Ready | parse 只检查 type 11 | `_ETLSAHCommandParseCommandReady` 0x2a2df2e28 |
| 12 | Switch Mode | length 12，+8 mode | `_ETLSAHCommandCreateSwitchMode` 0x2a2df2eb0 |
| 13 | Command Execute | length 12，+8 command id | `_ETLSAHCommandExecute` 0x2a2df196c 内联 create |
| 14 | Command Execute Data | +8 command id，+12 data length，后面由设备继续发 payload | `_ETLSAHCommandExecute` 0x2a2df1a34-0x2a2df1aa0 |
| 15 | Command Execute Response | length 12，+8 command id；主机发完后按 data length 读 payload | `_ETLSAHCommandExecute` 0x2a2df1b60-0x2a2df1be8 |
| 165 (0xa5) | Maverick Send Hashes Query | 版本相关布局；协议 4 至少 0xf0 字节哈希数据，协议 3 至少 0xc0，协议 1 至少 0x140 | `_ETLSAHCommandParseMaverickSendHashesQuery` 0x2a2df300c |

mode 字符串表（`_ETLSAHModeAsString` 0x2a2df16b8）：0 `ETLSAHModePending`，1 `ETLSAHModeComplete`，2 `ETLSAHModeMemoryDebug`，3 `ETLSAHModeCommand`，256 `ETLSAHModeMaverick`。

Command Mode 的 execute command id 字符串表在 `libETLSAHDynamic` 0x2ae6f8b70：0 NoOperation，1 SerialNumberRead，2 MSMHardwareIDRead，4 SwitchToDMSSDLOAD，5 SwitchToStreamingDLOAD，8 GetCommandsID，9 GetDDRCalData；3、6、7 为 Unknown。

### 1.3 第二阶段消息时序

| 顺序 | 方向 | 包/动作 | 关键字段与长度 | 超时 | 函数与证据 |
|---:|---|---|---|---|---|
| 1 | 主机 | 打开/连接 sahara 通道，然后只读等待 | 接收缓冲 128 字节 | 40000 | `sub_20E108444` 0x20e108518 调 `_ETLSAHCommandReceive(..., 128, 40000)`；日志 `Waiting for Hello` |
| 2 | 设备 | Hello(type 1) | 至少含 version/supported/status/mode；reserved 从 +24 开始 | — | `_ETLSAHCommandParseHello`；`sub_20E108444` 0x20e108548 |
| 3 | 主机 | Hello Response(type 2) | length 48；version/supported 取 Hello 中 supported 字段；status=0；mode 默认回显 Hello mode，override mode=2 时强制 2；reserved 24 字节 | 40000 写超时 | `sub_20E108444` 0x20e108964 调 create，0x20e108998 调 send |
| 4 | 主机 | 按 mode 分派 | 0 Pending、1 Complete、2 MemoryDebug、3 Command、256 Maverick | — | `sub_20E0C8454` 0x20e0c848c 起；mode 字符串见 §1.2 |
| 5 | 设备 | Read Data(type 3) | image id、offset、length；接收缓冲 1 MiB | 10000 | `sub_20E10B46C` 0x20e10b4b8 调 receive(..., a3=0x100000, 10000)，0x20e10b4e0 parse |
| 6 | 主机 | 镜像 payload 原始字节 | 不带 Sahara 头；每段最多 1 MiB；可多次写 | 每次 60000 | `sub_20E10BD7C` 0x20e10be84 调 `_ETLSAHSendReadData(..., 60000)`；外层缓冲在 `sub_20E10AA84` 0x20e10aac4 分配 0x100000 |
| 7 | 设备 | 继续 Read Data，直到末段后 End of Image Transfer(type 4) | End: image id、status；status=0 正常；非 0 时 BBUpdater 组字符串 `End of Image Transfer due to: <status>` | 每次等待 10000 | `sub_20E10B46C` 0x20e10b5b8 parse End；0x20e10b740 设置结束标志 |
| 8 | 主机 | Done(type 5) | length 8 | 40000 写 | `sub_20E108DE0` 0x20e108e3c create，0x20e108e50 send |
| 9 | 设备 | Done Response(type 6) | length 至少 12；+8 一个 u32，BBUpdater 用 mode 字符串打印 | 40000 读 | `sub_20E108DE0` 0x20e108e6c receive、0x20e108e84 parse；日志 `status is %s` |
| 10 | 主机/设备 | 视 mode 重连或结束 | mode 3 进入 Command Mode；mode 256 进入 Maverick 序列 | — | `sub_20E1094E4` 0x20e10992c-0x20e109cfc |

Hello Response 的 reserved 24 字节包含非零字段：BBUpdater 在 `sub_20E108444` 0x20e1086a0-0x20e108964 组三个 u64。低 32 位来自产品类型与硬件配置（默认由系统属性/启动参数合成，十六进制字符串override路径在 0x20e1087f4）；`a1+4302==1` 时高 32 位 bit0 置 1，日志为 `Sending Erase BB EEPROM in Reserved%lu`；恢复模式条件下第二个 u32 写 0x52535452（ASCII `RSTR` little-endian），日志 `Sending restore mode cookie in Reserved%lu`。设备端是否校验这些字段尚未看到。

### 1.4 Command Mode 已确认流程

Hello mode=3 时，`sub_20E0C8454` 0x20e0c85e0 调虚函数 +0x100，即 `sub_20E0C8FD8`：

1. 主机先等设备 Command Ready(type 11)，缓冲 1024，超时 1000；失败日志 `no response from baseband when trying to receive next action` / `failed to parse CommandReady`（0x20e0c9024、0x20e0c9030）。
2. 主机用 `_ETLSAHCommandExecute` 执行 command 8(GetCommandsID)：先发 Execute(type 13,length 12,id 8)，收 Execute Data(type 14,id 8,len<=4)，再发 Execute Response(type 15,length 12,id 8)，最后读 len 字节 payload；总超时 1000。收到过多数据日志 `received too much data ( max expected: %lu, received: %zu )`。
3. 若返回的 command id 是 9(GetDDRCalData)，`sub_20E0C950C` 再用 command 9 收最多 0x20000 字节 DDR 数据，保存为 `mdmddr.mbn`，随后发 Switch Mode(type 12,length 12,mode 0)；成功日志 `successfully switched Sahara mode to ETLSAHModePending`。超时也是 1000。

### 1.5 失败日志与返回值

- Hello 接收失败：`failed receiving sahara hello`；parse 失败：`failed parsing sahara hello`；create response 失败：`failed creating hello response`；send response 失败：`failed sending hello response`。出处 `sub_20E108444` 0x20e1085e4、0x20e108650、0x20e108b0c、0x20e108b7c；对应返回码分别 3、12、11、3。
- Done：create/send/receive/parse 失败日志分别是 `failed creating done command`、`failed sending done command`、`failed receiving done response`、`failed parsing done response`；出处 `sub_20E108DE0` 0x20e108f38-0x20e10905c。
- 镜像段：等不到请求 `no response from baseband after segment transfer`；Read parse 失败 `Failed parsing read command`；End parse 失败 `Failed parsing image end command`；发送失败 `Failed sending data at offset 0x%x, chunk %u`。出处 `sub_20E10B46C`、`sub_20E10BD7C`。
- 未识别镜像号：`item not found in item list`；BBUpdater 接受的小整数 id 映射为 6→9、8→7、16→15、21→1、23→3、28→8、29→10、30→14、31→11；16408..16418→23..33；特殊 id `CAL\0`(0x43414c00)→18、`PROV`(0x50524f56)→19、`PAC\0`(0x50414300)→20、`CFG\0`(0x43464700)→22。出处 `sub_20E10AA84` 0x20e10ac0c-0x20e10aeac。
- 当前桥对非 qmux 通道只记录写、不回帧：`hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp` 242-259 行，注释原文 `Nothing answers the other channels yet`，所以第二阶段必然停在等 Hello。

### 1.6 libPCITransport 打开与读写形状

- `TelephonyBasebandPCITransportCreate` 0x2a3572a8c 填充 transport 函数表：offset 0 write(`sub_2A356CCE4`)、+8 read(`sub_2A3572EBC`)、+16 unblockRead、+24 flushRead、+32 sendImage、+40 readRegister、+48 free、+56 isValid。这个是反编译里函数名字符串确认的布局。
- 参数校验 `validateParams`/`sub_2A358216C`：`PCITransportParameters` 第一个 u32 是 interface number，必须小于 35；+16 必须有 status block；某些 optimized/ioPool 组合被拒绝。出错日志包括 `invalid interface number %d`、`status block is required`。
- 初始化内部对象 `sub_2A3581228` 保存 interface number、status block、runloop/dispatch queue、async/ioPool 标志；`sub_2A35807CC` 在未显式给服务名时构造 `com.apple.WirelessIPC.baseband.pci_client_<interface>`，随后创建底层 bh/kernel 对象和 open in/out 任务。channel 表中 sahara 是 interface 1；这与文档既有结论及 `sahara` 字符串 0x2a358c723 相符。
- 每次 write 在桥看来就是一帧；read 也按帧交给调用者。BBUpdater/ETLSAH 在帧内自行按 Sahara length 字段拼包；因此模拟端不能把 Sahara 包拆成多帧。写长度按包的 length；payload transfer 是没有 Sahara 头的原始字节帧，单次最长 1 MiB。

## 3. 推测

- connectTimeout/connectAttemptCount/commandTimeout 的单位很可能是毫秒/次数：capabilities 常量分别为 10000、8、1000，且 BBUpdater 的所有 ETLSAH 调用直接用 1000、10000、40000、60000 这些毫秒量级数值。但二进制中未见单位符号，故不列为已确认。
- 桥里最小可模拟路径：第一帧发 Hello(type1,len48,version=2,supported=1,status=0,mode=0,reserved 24 字节零)。收到 Hello Response 后，发 Read Data(type3,len20) 请求一个 BBUpdater 认识的镜像（例如 id 21），offset=0，length 不超过 1 MiB。之后按 host 已写字节继续发后续 Read Data；最后发 End(type4,len16,image id 相同,status=0)。主机回 Done(type5) 后回 Done Response(type6,len12,+8=0)。这条路可避开 Maverick(type165)、Command Mode 和 DDR Cal Data。
- mode=1 标为 Complete，但 `sub_20E0C8454` 对 mode 0/1 的分派在反编译里都落到镜像发送路径，而 `sub_20E1094E4` 后处理又把 mode 1 记为 `All images transferred`。两处表面不一致，可能意味着 Hello mode 表达的是上一轮完成状态；也可能表达「本轮不再传」以外的状态，也可能有反编译/参数含义误差。因此不能把「第一包直接发 mode 1 可完成全部传输」当成已确认做法。
- 若目标只是让 BBUpdater 继续走流程，模拟端不必实现真实镜像内容校验：主机发送的是它自己从固件目录读出的字节，模拟端只需计数并随后确认 End。真正需要真实基带参与的，是这些字节是否能在 SBL/programmer 中验签、写入并启动；模拟不会证明固件可 boot。
- Command Mode 可以完全避开：不发 mode 3 即可。若发 mode 3，桥至少要实现 Command Ready、Execute/Data/Response 三次握手和 GetDDRCalData payload；该路径超出最小路径范围。
- Maverick 可以避开的方式是 Hello mode 不取 256。若真实 MAV25 强制要求 Maverick 鉴权/哈希流程，模拟 mode 0 只能推动 BBUpdater 软件流程，不能代表真实 SBL 可接受镜像；这一点需要真机或苹果/高通资料确认。

## 4. 缺口

- 已回答：Done Response +8 决定是否继续，回环后按设备 Hello mode 走，见 [BBUpdater 清单与 Hello mode](2026-11-30-ro-baseband-itemlist-followup.md)第 5 节与[BBUpdater 外层循环](2026-11-30-ro-bbupdater-outer-loop.md)。
- 尚未确认每个内部镜像 index 对应的文件名，因此不能给出「最小模拟应请求哪一个镜像才能让后续原生启动语义正确」。需要继续分析 `sub_20E119D04` 建 item list 与 `BBUEUR25UpdateSource` 文件顺序。
- 尚未完整确认 libPCITransport 最底层 open pipe 的 IOConnectCall 参数；已确认 interface number、服务名构造、任务创建和读写函数表，但未逐个核对 `pci::transport::kernel` 的 open/read/write 实现。若需要内核桥精确模拟 native 行为，应继续分析 `libPCITransport.dylib` 中 `pci::transport::kernel` 与 `PCITransportBH.cpp` 对应函数。
- `Done Response` +8 字段在标准 Sahara 资料中常被称为 status，但 BBUpdater 用 `ETLSAHModeAsString` 打印；这里只能确认 BBUpdater 把它当 mode 字符串显示，实际语义需真机抓包或高通协议资料。
- Hello reserved 24 字节中产品类型、硬件配置、erase bit、restore cookie 的设备端校验规则未知；需要真实 SBL 抓包或高通 Sahara/programmer 文档。
- 若必须模拟 Maverick，需要进一步分析 type 165 的版本选择、哈希顺序、root manifest/config/end 包，以及 BBUpdater 的 nonce 来源；本题只确认了入口和包长度版本差异，未完成全部字段语义。
- 部分回答：AppleBasebandPCIUserClient 的 13 项 selector 表、内核侧不设超时、一次 write 一帧与 Sahara 通道的建立方式见 [AppleBasebandPCI 用户态接口](2026-11-30-ro-baseband-pci-kernel.md)；writeGated／readGated 的逐指令行为仍未查。
