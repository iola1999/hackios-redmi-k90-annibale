# 只读反编译分析 Prompt

## 1. 使用方式

本文的 Prompt 交给能力较弱、只适合做只读工作的模型或 agent 执行。它用本地的 iOS 26.6.2 系统文件、dyld_shared_cache、iPhone 17 设备树、K90 设备树与固件、项目源码和已有真机轮次记录，配合 idalib MCP，提前查清后续问题需要的苹果原生契约、高通侧参数和性能热点，把结论写成 `docs/analysis/` 下的新文档。执行方不改代码、不碰设备、不提交，产出由主会话审阅后入库。

- 题目取自[待办目录](../backlog/README.md)中不需要真机就能推进的条目。每批结束后把第 4 节的「题目」换成下一批，其余约束按上一批审阅发现的问题补充。
- 23G90 iPhone18,3 的 kernelcache 已用 `tools/ipsw/fetch.py` 从 IPSW 单独取出（`kernelcache.release.v57`，LZFSE 解压后为含 298 个内核扩展的 fileset Mach-O），放在 `hackios-xnu-kernel/out/ipsw/v57/26/`，IDA 库在 `out/ida/kc-23G90/`。K90 的 ADSP 固件是 Hexagon 代码，只做字符串与段结构分析。
- 题目也可以是只出清单、不动手的工程整理，例如按 AGENTS.md 第 7 节列出可清理的本地产物，清单写在 Git 忽略的 `out/cleanup-<日期>/`。
- Prompt 要求执行方把题目拆给后台子 agent 并行处理。执行环境不支持后台子 agent 时，按题目顺序自己做。
- 第 5 节是发给执行方的启动消息，执行方需要在本工作区运行，才能读到本文和本地材料。

## 2. 批次记录

- 第一批（2026-11-30）：[传感器 HID 接入契约](../analysis/2026-11-30-ro-sensor-hid-contract.md)、[充电触感与苹果马达模型](../analysis/2026-11-30-ro-charging-haptics.md)、[BBUpdater 第二阶段与 Sahara 通道](../analysis/2026-11-30-ro-baseband-sahara.md)、[键盘区域拖动卡顿](../analysis/2026-11-30-ro-keyboard-drag-backdrop.md)。审阅时 7 处地址复核一致；发现的问题是对项目现状的判断没有对照源码、建议与自身缺口矛盾、推测写进了「已确认」，第 4 节的约束已据此补充。
- 第二批（2026-11-30）：14 份文档列在[文档入口](../README.md)第 5、7 节。审阅时 IDA 抽查 31 处地址全部成立，其中 4 处补了限定条件，BBUpdater 外层循环另补出 Done 返回 0 时的回环赋值。对照源码与进展记录改了 4 处项目现状：IOPMrootDomain 随 XNU 编入并由补丁默认拒绝休眠、mediaanalysisd 已有 `hv_vmm_present` 进程级报告与 macOS 权重部署、K90 正常亮度上限已由设备树确认、ir3 编译队列探针已在构建内。问题仍是判断项目现状时漏查上游源码、补丁与进展记录，第 4 节约束 6 已据此补充。另有 5 份文档的 IDA 复核因 worker 被占满而跳过，第三批起同时最多 3 个子 agent，复核不许跳过。
- 第三批（2026-11-30）：题目见第 4 节，13 份文档列在[文档入口](../README.md)第 5、7 节，清理清单与日志摘录核对写在 `out/cleanup-2026-11-30/`。审阅时 IDA 抽查 26 处地址全部成立，用 `git grep` 核实了接近服务 usage、背光 millinits 范围、IOSurface 已实现的 selector、AnnibaleSMC 与触觉 boot-arg 等项目现状。发现的问题：
  - kernelcache 题按「同一时间只派一个」执行，8 题从 16:28 到 22:12 依次跑完，其余题 17:46 前已结束；执行方的 idalib-mcp 按缺省 `--max-workers 4` 运行。第 4 节已改为每题克隆自己的 kernelcache 库，可同时进行。
  - 题 6 没有答出通知参数；题 7 的文档漏写 notes 里已查清的服务属性、ReportInterval 处理与坐标系，由主会话补写。
  - 题 11、12 的复核有一半用字符串存在性代替地址复核。
  - 剩余缺口见第 4 节末尾的「第三批补做」。

## 3. 审阅与入库

执行方结束后，主会话按下面的步骤处理产出：

1. 每份文档至少抽查两条「已确认」结论：用 idalib 重新打开对应库，按文档给的地址反编译，核对片段是否一致。不一致的结论降为推测或删除。
2. 涉及项目现状的结论（「本项目缺少 X」「已经实现 Y」）用 `git grep` 对照源码核实。
3. 推测类结论在用于代码改动之前，先用真机日志或设备树数据核实。性能采集方案由主会话按 AGENTS.md 第 5 节安排真机轮次。
4. 把通过审阅的文档加入[文档入口](../README.md)，在对应待办行补上指针，随相关实现或阶段结论一起提交（AGENTS.md 第 4 节）。
5. `out/ida/ro-<日期>/` 下的中间产物在这批结束后按 AGENTS.md 第 7 节清理，还要继续用的 IDA 库保留，`out/ida/kc-23G90/` 的 kernelcache 库长期保留。分析用过的真机原始串口日志，在结论入库后按 AGENTS.md 第 7 节删除。
6. 清理清单只是候选，主会话逐项核对引用与用途后再删除，删除记录写进同一个 `out/cleanup-<日期>/`。

## 4. 可复制的 Prompt

```text
你在 REDMI K90（SM8750，annibale）移植 iOS 26 的工作区根目录做只读分析：用本地的 iOS 26.6.2（23G90，iPhone18,3／V57AP）系统文件、dyld_shared_cache、kernelcache、iPhone 17 设备树、K90 设备树与固件、项目源码和已有真机轮次记录，结合 idalib MCP，提前查清后续实现需要的苹果原生契约，并整理本地产物的清理清单。你不改代码、不碰设备、不删除任何文件，产出由主会话审阅后决定是否采用。

## 先读
- AGENTS.md 全文，重点是 §1 文档写作、§3 隐私、§7 批次与本地产物清理、§8 检索禁令。
- docs/plan/readonly-analysis-prompt.md 第 2 节：前两批的产出和审阅发现的问题，本批不要重犯。
- docs/backlog/ 下 platform.md、graphics.md、multimedia.md、system.md 中与本批题目对应的行，以及这些行链接的进展记录。
- 与题目对应的前两批分析（docs/analysis/2026-11-30-ro-*.md）：每题下面写了要跟进的文档和缺口编号，先读它们，不要重复已有结论。
- docs/analysis/2026-10-29-quartzcore-vtable-26.md 里 dsc.py 的用法。

## 硬性限制
1. 只读。不修改任何已有文件（包括 docs/README.md、docs/backlog/、源码、脚本），不删除、不移动、不压缩任何文件，不执行 git add/commit/push，不构建，不运行宿主测试，不运行 fastboot、adb 或 tools/k90auto/ 下会连接设备的脚本。手机可能连着电脑，不要对它发任何命令。允许运行只读离线工具（dsc.py、tdsym.py 等）和只读 git 命令（git grep、git log、git show），中间产物只写到 out/ida/ro-<运行日期>/，清理类题目的清单只写到 out/cleanup-<运行日期>/。
2. 检索禁令（AGENTS.md §8，必须遵守）：禁用内置 grep 工具；shell 里禁止任何目录级递归 grep（grep -r、grep -R、grep -rl、grep -rn、egrep -r、fgrep -r 等）；禁止对 out/、docs/progress/evidence/、docs/analysis/local/、hackios-xnu-kernel/out/、hackios-xnu-kernel/xnu-src/、hackios-xnu-kernel/BUILD/、hackios-xnu-userland/out/、hackios-xnu-userland/build/、annibale-backup/ 以及仓库根目录做递归内容检索或宽泛正则（如 .、.*、^）。查跟踪文件只用 git grep -n '<字面关键词>' -- <具体子目录>（项目源码在 hackios-xnu-kernel/xnu/files/、hackios-xnu-kernel/xnu26/patches/、hackios-xnu-kernel/xnuloader/、hackios-xnu-userland/userland/，子模块内用 git -C <子模块> grep）；列未跟踪目录只用 ls、du -sh 或 find <已知子目录> -maxdepth 2；单个文本文件先看体积，再用 rg -F --max-count 点名路径读取；二进制用 strings <单个文件> | rg -F '<关键词>' 或 dsc.py findstr。超过 50 MB 的文件不得整体读入内存。
3. 真机轮次日志（docs/progress/evidence/k90auto/<轮次>/run/sNNN.log 等）只能按具体文件路径读：先用 ls 列出文件，再逐个文件用 rg -a -F --max-count 或 Python 流式读取。
4. 不联网下载任何文件。不读 annibale-backup/（分区备份，只做恢复用）。
5. 隐私：文档和清单只写项目相对路径，不写本机用户目录等绝对路径、设备序列号、IMEI、Wi-Fi／蓝牙地址、主机名。真机日志和 out/fw-sensors/ 含本机校准数据和设备标识，只引用文件名、传感器名和数据类型，不抄数值和标识。
6. 结论涉及「本项目缺少 X」「本项目已实现 Y」时，必须先用 git grep 查项目源码，并在文档里写出源码路径；没查就不能下这类结论。项目内核由上游 XNU 源码、hackios-xnu-kernel/xnu26/patches/ 补丁与 hackios-xnu-kernel/xnu/files/ 覆盖文件三部分组成，上游已有的子系统默认存在，要查的是补丁有没有改它。写项目现状前还要读对应待办行及其链接的进展记录，已做过的方案在那里。

## 材料位置
- iOS 根文件系统：hackios-xnu-userland/ios26/rootfs/；Cryptex：hackios-xnu-userland/ios26/cryptex/；文件清单：hackios-xnu-userland/ios26/system.files。
- dyld_shared_cache：hackios-xnu-kernel/ios26/23G90__iPhone18,3/。用 python3 -I hackios-xnu-kernel/tools/dsc/dsc.py images --filter <名字> 找库，用 dsc.py extract <库名> -o out/ida/ro-<日期>/<子题>/<库名> --flatten-pointers 抽出单个库再交给 IDA，不要把整个共享缓存交给 IDA。ObjC 方法表与调用桩解析脚本在 out/ida/ro-2026-11-30/t4/objc_methods.py、resolve_stubs.py（复制到本批目录使用）。前两批抽出的库和 .i64 在 out/ida/ro-2026-11-30/ 下，各题列出了可复用的库。
- kernelcache：out/ida/kc-23G90/kernelcache.release.v57（fileset Mach-O，298 个内核扩展），IDA 库是同目录的 .i64，已完成自动分析。内核扩展清单用 otool -l <该文件> | rg -A4 LC_FILESET_ENTRY 查看。符号大多被剥掉：先用 get_string／find_regex 找类名、方法名和日志字符串，再用 xrefs_to 回到函数。IOKit user client 的 selector 表是 IOExternalMethodDispatch2022 或 IOExternalMethodDispatch 结构数组，定义见 hackios-xnu-kernel/xnu-src/xnu-12377.121.6/iokit/IOKit/IOUserClient.h（只按这个文件路径读）。
- iPhone 17 设备树：hackios-xnu-kernel/out/ipsw/v57/26/DeviceTree.v57ap.bin；导出文本在 out/ida/ro-2026-11-30/devicetree.txt。
- K90 设备树：docs/analysis/data/annibale.dts.gz（用 Python gzip 流式读取，或 gzip -dc 后接 rg -F）。
- 真机轮次记录（Git 忽略）：docs/progress/evidence/k90auto/ 下的各轮目录；每轮的 run/commands.jsonl 记录每条命令与时间，render-report.txt 是该轮摘要。
- idalib MCP 用法：idb_list → idb_open（每个子 agent 一次只开一个库，用完 idb_close）→ lookup_funcs、find_regex、get_string、xrefs_to、decompile、disasm、get_bytes。同一时间打开的库总数受 idalib-mcp 的 worker 上限约束（启动参数 --max-workers，缺省 4），满了会报 Maximum idalib worker count reached，排队等即可。

## 并行方式
你是这次分析的主 agent，负责准备、派发、审查和写文档；具体子题交给后台子 agent 并行处理。环境不支持后台子 agent 时，按题目顺序自己做。
1. 准备（主 agent 自己做）：读完「先读」里的文档；建好 out/ida/ro-<日期>/、out/cleanup-<日期>/ 和各子题目录；把 ObjC 方法表与调用桩解析脚本复制到本批目录。
2. 派发：每题一个后台子 agent，同时运行的子 agent 不超过 6 个，先派 kernelcache 题和耗时长的题。子 agent 不再派发下一级子 agent。
3. 子 agent 的任务说明必须自含，原样附上本 Prompt 的「硬性限制」「材料位置」「证据与写法要求」三节和对应题目段落，写明它的题号和输出目录。子 agent 只在自己的目录里写文件，不写 docs/，把结论写成 notes.md：每条结论带出处，并按已确认、推测、缺口分类。
4. 同一个 .i64 同一时间只允许一个子 agent 打开。需要同一个库的题目各自准备副本：kernelcache 库用 `cp -c out/ida/kc-23G90/kernelcache.release.v57.i64 <子题目录>/kc.i64` 克隆（APFS 克隆，不另占空间，改动后才分开存储），共享缓存库用 dsc.py extract 各抽一份。副本在结束时列给主会话，由主会话审阅后删除。
5. 后台子 agent 结束时会通知你，不要轮询，也不要重复派发同一题。等待期间可以审查已经结束的题目。
6. 审查不许跳过：每份 notes.md 至少挑两条「已确认」结论，自己重新核对（反编译地址、设备树行、日志原文或源码行）。IDA worker 被占满时排队等，不能改用字符串存在性代替地址复核。不一致的降为推测，或带着具体问题让该子 agent 返工。另外检查有没有把推测写进「已确认」、有没有没查源码和进展记录就断言项目现状。核对了哪几条、结果如何，写进对应文档的「核对」小节。
7. 清理类题目（13、14）的审查：抽查至少五项，确认路径存在、体积属实、引用检查的 git grep 命令确实跑过。

## 题目

### 第一组：实现前要弄清的用户态问题

### 题 1：HID 服务匹配的内部规则（P14）
跟进：docs/analysis/2026-11-30-ro-sensor-hid-followup.md 缺口 3、4，以及 2026-11-30-ro-sensor-hid-contract.md。
要查清：
- IOKit 的 IOHIDServiceClientConformsTo（共享缓存 0x197f4c008）内部查的是 PrimaryUsagePage／PrimaryUsage、DeviceUsagePairs，还是两者都认；backboardd 的 BKIOHIDServiceMatcher 用的 DeviceUsagePage／DeviceUsage 匹配走的是哪条路径。
- CoreMotion 读取的 IMULocationID 来自哪个配置（偏好域、MobileGestalt 键或 plist），iPhone18,3 上的取值。
- 汇总成一张表：加速度计（0xFF00/3）、陀螺仪（0xFF00/9）、接近（0xFF00/8）、环境光（0xFF00/4）四类服务各自必须发布的属性与取值，每项写出要求它的消费者和出处；再对照 hackios-xnu-userland/userland/src/services/input26_service.c 当前发布的属性，写出差异。
可复用的库：out/ida/ro-2026-11-30/b2-4/IOKit.flat.i64、b2-6b/CoreMotion.i64、t1a/backboardd.i64。
产出：一份新文档。

### 题 2：触感服务端的事件 ID 数组（P2）
跟进：docs/analysis/2026-11-30-ro-haptic-synthesis.md 缺口 1、2。
要查清：queryCapabilities 返回的 HapticTransientEventIDs、HapticContinuousSustainedEventIDs、HapticContinuousNonsustainedEventIDs 在哪个进程或库里生成、元素值与顺序；这些事件 ID 与 V57 hapticengineconfig.plist 的 zone 如何对应；Concave 曲线系数 A、B 的数学式。据此算出充电（sharpness 0.422601）、键盘（0.31）、开关（0.4）落在哪个 zone 与频率，算不出就写明还缺什么。
可复用的库：out/ida/ro-2026-11-30/t2b/ 下的 audiomxd、AudioToolbox、VirtualAudio、CoreHaptics 的 .i64，b2-3/ 下的 AudioToolbox.flat、libEmbeddedSystemAUs.flat。
产出：一份新文档。

### 题 3：CoreBrightness 能力字典的生成路径（P19）
跟进：docs/analysis/2026-11-30-ro-brightness-edr-hbm.md 缺口 1、2。
要查清：getBrightnessCapabilities 怎样从背光服务属性和设备树数据组装能力字典；本项目只发布 backlight-calibration-parameters 与 backlight-marketing-table、不发布 EDR 键时，initialiseEDR 拿到的是 nil 字典（用缺省值）还是缺键的字典（得 0）；关掉 EDR 和打开 EDR 各自最少要发布哪些键。本项目发布的属性见 hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp。
可复用的库：out/ida/ro-2026-11-30/b2-11a/ 下的 CoreBrightness.flat、BrightnessControl.flat。
产出：一份新文档。

### 题 4：BBUpdater 外层循环与能力函数（P13）
跟进：docs/analysis/2026-11-30-ro-baseband-itemlist-followup.md 第 5 节新增的回环赋值与缺口 1。
要查清：外层函数 sub_20E1094E4 在 Done 返回 0 时置的 256，会不会被下一次 connect（sub_20E108444）写入的 Hello mode 覆盖，回环后主机实际按哪个 mode 走；MEMORY[0x2118087F0] 在共享缓存里属于哪个库、是什么函数（预计 libTelephonyCapabilities 的 capabilities::radio::maverick()）。
可复用的库：out/ida/ro-2026-11-30/b2-6a/libBBUpdaterDynamic.dylib.i64。
产出：一份新文档。

### 题 5：G35 采集的前置条件
跟进：docs/analysis/2026-11-30-ro-perf-capture-plan.md 第 7 节与第 13 节。
要查清：
- 自动脚本怎样稳定进入「设置」搜索页并弹出键盘：Preferences 的 URL scheme（rootfs 里 Preferences.app 的 Info.plist）、搜索入口的 URL 或 NSUserActivity，以及项目现有工具（tools/k90auto/ui.py 等）能用哪种方式发起；给出可直接执行的步骤，不能确定的写明。
- QuartzCore 是否读取 CA_DUMP_BACKDROPS 等调试环境变量，读到后做什么（out/ida/ro-2026-11-30/t4/QuartzCore.flat.i64）。
- ANNIBALE_PASS_LOG 的来历：用 git log -S ANNIBALE_PASS_LOG 查顶层与两个子模块的历史，确认它是否实现过、何时被删或改名。
产出：一份新文档。

### 第二组：kernelcache 内核扩展专题
本组每题先按「并行方式」第 4 条把 out/ida/kc-23G90/ 的 IDA 库克隆到自己的子题目录再打开，各题可以同时进行。每题先列出相关内核扩展的类名与 user client 类，再回答问题；看不到的细节写进缺口。

### 题 6：IOSurface.kext 的 selector 17／18（G34）
跟进：docs/analysis/2026-11-30-ro-iosurface-selector17.md 第 8 节。
要查清：IOSurfaceRootUserClient 的 selector 表（每个 selector 的标量与结构大小、是否异步）；selector 17 登记的数据怎样保存、什么条件下发通知（两个 use count 类别各自归零还是合计归零、是否覆盖其他进程的递减）、通知带几个参数及各自含义；重复登记、删除不存在的 key 的返回值；客户端退出时怎样清理。对照 hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOSurface.cpp 的 selector 枚举，列出其余未实现的 selector。
产出：一份新文档。

### 题 7：传感器内核驱动发布的服务（P14）
跟进：docs/analysis/2026-11-30-ro-sensor-hid-contract.md 第 8 节缺口 1，以及 2026-11-30-ro-sensor-hid-followup.md 缺口 1、2。
要查清：AppleSPU 系列（AppleSPU、AppleSPURose、AppleSPUSphere）、AppleHIDALSService、AppleALSColorSensor、AppleProxDriver 发布的加速度计、陀螺仪、环境光、接近 HID 服务：每类服务的属性（PrimaryUsagePage／PrimaryUsage、DeviceUsagePairs、Built-In、LocationID、Placement、SensorLocation 等）及取值；事件类型、字段、单位与坐标系；对 ReportInterval 的处理。
产出：一份新文档。

### 题 8：AppleSMC 温度分发（P10）
跟进：docs/analysis/2026-11-30-ro-thermalmonitord.md 缺口 3。
要查清：AppleSMCSensorDispatcher 的 user client selector 0～3 的输入输出结构与语义、温度值的编码与单位、selector 3 写入的作用；thermalmonitord 依赖的 Tarc 等键由谁提供。
产出：一份新文档。

### 题 9：亮度属性的内核侧发布与消费（P19）
跟进：docs/analysis/2026-11-30-ro-brightness-edr-hbm.md 缺口 4。
要查清：在 AppleARMPlatform、AppleMobileDispH18P-DCP、AppleDCP 等扩展里，谁发布 IODisplayParameters（含 BrightnessMilliNits）、谁消费 VirtualBrightnessLimits、brightness-nits-cap、IOMFBBrightnessLevel，用户态改亮度后内核做什么，EDR 余量是否在内核侧另有上限。
产出：一份新文档。

### 题 10：AppleBasebandPCI 的用户态接口（P13）
跟进：docs/analysis/2026-11-30-ro-baseband-sahara.md 末尾关于 AppleBasebandPCIInterface 的缺口。
要查清：libPCITransport 打开的 user client 的 selector 表、读写的超时、ring buffer 与帧边界语义，第二阶段 Sahara 通道在内核侧如何建立；与项目基带桥（git grep 'baseband' -- hackios-xnu-kernel/xnu/files/）对照，列出模拟 SBL 时内核侧要满足的行为。
产出：一份新文档。

### 题 11：触觉驱动对校准数据的使用（P2）
跟进：docs/analysis/2026-11-30-ro-charging-haptics.md 第 164、274、365 行一带的 kernelcache 缺口。
要查清：AppleHapticsSupportLEAP、AppleHapticsSupportNVM、AppleAOPHaptics、IOPHaptics 怎样读取 TCal、PSCl、CLCL 等校准数据与 /product/haptics 节点；AHSFirmwareReadyNotifier 在什么条件下发布（项目里 hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIONetworkStack.cpp 提到它）；内核侧对执行器波形的电压或电流限制。
产出：一份新文档。

### 题 12（可选）：AppleAVE2 与 ANE 接口
- AppleAVE2 的 user client selector 表与 Prepare（0x1a0a0）输入结构的字段（M10，跟进 2026-11-30-ro-video-encode-contract.md 第 5 节）。
- AppleH16ANEInterface 的 user client 接口概要（S11，跟进 2026-11-30-ro-mediaanalysis-ane.md 第 7 节）。
产出：每项一份文档。

### 第三组：工程整理（只出清单，不动手）

### 题 13：本地产物清理清单
背景：docs/progress/evidence、out、hackios-xnu-kernel/out 合计约 31 GiB，超过 AGENTS.md 第 7 节开新一批前的 20 GiB 上限。
要做：用 du -sh、ls -la、find <目录> -maxdepth 2 列出这三个目录以及 hackios-xnu-userland/out、hackios-xnu-userland/build 的占用（不要递归读内容）。按 AGENTS.md 第 7 节的保留与清理规则逐项归类：上机载荷只保留文档登记的基线和每条内核线最新一个、构建目录、超过 50 MB 未压缩的构建日志、可转 jpg 的截图、已结束批次的源码副本与中间根目录等。每个候选项用 git grep -n -F '<文件或目录名>' -- docs tools hackios-xnu-kernel/tools 查有没有被文档或脚本引用。
产出：out/cleanup-<运行日期>/inventory.md，一张表：路径、体积、类别、可删理由、引用检查结果、建议动作（删除、压缩、保留、待主会话确认）；最后给出按建议执行后的预计总占用。不得删除任何文件。

### 题 14：批 29 原始日志的摘录核对
背景：AGENTS.md 第 7 节要求结论入库后删除原始串口流。前两批分析引用了 docs/progress/evidence/k90auto/ 下 s1b、s2b、s2c、s2d、s2j、s2r、s2s 各轮的原始日志行号。
要做：用 git grep -n -F 'kernel-12377-' -- docs 找出所有引用这些轮次的跟踪文档位置；逐条判断文档是否已经写出该事实本身（删日志后结论仍成立），还是只给了日志行号（删日志后无法复核）。再列出每个轮次目录里属于结论材料（RESULTS.md、render-report.txt、manifest.json、commands.jsonl、结果 JSON、崩溃报告、截图、线程样本）和属于原始串口流（sNNN.log、cmd-N.log、device-*.log 等）的文件及体积。
产出：out/cleanup-<运行日期>/raw-log-check.md：需要补摘录的条目清单（文档位置、引用的日志行、应摘录的事实），以及各轮可删除的原始文件清单。不得删除任何文件。

## 证据与写法要求
- 每条结论都要带出处：二进制相对路径加函数名或地址，再加几行关键反编译片段或字符串原文；kernelcache 写内核扩展名与地址；设备树写节点路径与行号；日志写轮次目录、文件名与行号；源码写路径与行号。地址要写明来源：共享缓存、抽出后的库，还是 kernelcache。
- 结论分三类标注：已确认（有反编译、数据、日志或源码出处）、推测（只有间接依据，写明依据）、缺口（需要真机日志或其他材料，写明需要什么）。推测不能放进「已确认」小节；看不到的细节不要补全，不确定就直接写不确定。
- 第一、二组每题新建一份文档：docs/analysis/<运行日期>-ro-<主题>.md，开头注明跟进的是哪份文档的哪条缺口。遵守 AGENTS.md §1：一个段落一行，不按宽度硬换行；二级标题按 `## 1. 标题` 连续编号；单段不超过约 500 字符；有两个以上独立事实点时用列表或表格。开头写明适用版本（iOS 26.6.2 23G90、iPhone18,3；涉及 K90 时写明来源文件）、日期和分析范围。
- 中文正文统一用全角标点，直接写结论，不用比喻，不写夸大的评价词。
- 每份文档写完运行 python3 tools/check-docs.py <新文档路径>。新文档尚未加入文档入口，「不可达」一类报错可以忽略；链接、标题编号、硬换行和长段落问题要修掉。
- 中间产物（抽出的库、IDA 数据库副本、脚本、临时文本）只放 out/ida/ro-<日期>/；清理清单只放 out/cleanup-<日期>/。

## 结束时
回复一份清单：每题的文档或清单路径、三到五行结论摘要、已确认／推测／缺口各几条、每题核对了哪几条及结果（写明是否用 IDA 按地址复核），以及用到的 IDA 库路径。没做的题写明未做和原因。不要提交，由主会话审阅后整理入库。

## 第三批补做
第三批的题 1～14 已经完成，不要重做。本节补齐其中六处缺口，前面的「硬性限制」「材料位置」「并行方式」「证据与写法要求」照旧适用，只有一处例外：允许修改下面各题点名的第三批文档（它们还没有提交），其余已有文件仍然只读；第三批的其他文档由主会话在改，不要动。每题的中间产物写到 out/ida/ro-2026-11-30/b3x-<题号>/。更新文档时，新结论写进对应小节，已经回答的缺口从「缺口」小节删除，「核对」小节追加本次复核。

### 补 A（kernelcache）：IOSurface 通知的发送路径
跟进：docs/analysis/2026-11-30-ro-iosurface-kernel-selectors.md 缺口 1、2、4。
要查清：trap 1（kSurfaceTrapDecrementUseCount）的内核 handler 与通知发送循环（候选 sub_FFFFFE0009EC85D4）；通知消息带几个参数、各自含义（第一个 u64 是 category、surface ID 还是登记项 +0x50 的值），发给全部登记项还是按条件筛选；client+0x127 bit0 在什么条件下置位，即哪些客户端拿到受限表；登记项 +0x50（structInput[2]）的用途。

### 补 B（kernelcache）：AppleBasebandPCI 读写的逐指令行为
跟进：docs/analysis/2026-11-30-ro-baseband-pci-kernel.md 缺口中的 writeGated／readGated。
要查清：write、read、sendImage 合并成的多入口函数（0x23f4 字节）各入口的归属；一次 write 的最大长度与切分粒度，ring 满时阻塞、返回错误码还是排队；没有待读数据时 read 悬挂还是立即返回；abortChannel 与 flush 对悬挂请求的返回值。结论写回该文档第 6 节的模拟清单。
补充：主会话复核时看到 initWithTask（kc 0xfffffe000875c814）在 boot-arg `abp-skip-entitlement` 非零时跳过 entitlement 检查，写进第 2 节。

### 补 C（kernelcache）：IOMFBBrightnessLevel 的内核处理
跟进：docs/analysis/2026-11-30-ro-backlight-kernel.md 缺口第 2 条。
要查清：IOMobileGraphicsFamily 或 AppleMobileDispH18P-DCP 收到属性 19 后的换算函数，输入的取值范围与单位（0～1 浮点、16.16 定点还是 nits），换算后发给 DCP 的命令与参数。对照 hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAppleARMBacklight.cpp 754～767 行与 MiniIOMobileFramebuffer.cpp 367 行的现有转发，写出单位是否一致。

### 补 D（用户态）：触感事件 ID 的 zone 原始值
跟进：docs/analysis/2026-11-30-ro-haptic-event-ids.md 缺口 1、2、4。
要查清：V57 上 AudioToolbox 或 audiomxd 实际加载哪份 hapticengineconfig.plist，路径怎样拼出。先查 hackios-xnu-userland/ios26/system.files 与 cryptex 文件清单里有哪些候选；系统卷只有 Library/Audio/Tunings/Generic/Haptics/Config/hapticengineconfig.plist 时，确认 V57 是否回退到它，并解析其中 Zones 的 ZoneTypeID。queryCapabilities 回复块（AudioToolbox.flat sub_1BC3D8470）里每个 isEqualToString 分支对应的键名用反汇编读出 ADRL 加载的 cfstring，不依赖 Hex-Rays。据此重算充电、键盘、开关三个例子，并解释约 134 Hz 的现场观测。

### 补 E（用户态）：电台类型探测
跟进：docs/analysis/2026-11-30-ro-bbupdater-outer-loop.md 缺口 2。
要查清：libTelephonyUtilDynamic 的 `_TelephonyRadiosGetRadio()`、`_TelephonyRadiosGetRadioVendor()` 读取什么来源（IORegistry 属性、设备树节点、MobileGestalt 键或 boot-args），枚举值各代表什么；再用 git grep 查本项目在 hackios-xnu-kernel/xnuloader/、hackios-xnu-kernel/xnu/files/、hackios-xnu-userland/userland/ 中提供的对应来源，判断 mav25Plus() 与 maverick() 在 K90 上取真还是假。

### 补 F（用户态）：能力字典到 CA 显示对象的传递
跟进：docs/analysis/2026-11-30-ro-brightness-capabilities.md 第 7 节缺口第一条。
要查清：CAWindowServerDisplay 的 brightnessCapabilities 首次从哪里取得：由 CoreBrightness 转发 BrightnessControl 的字典，还是 QuartzCore 经 `_IOMobileFramebufferGetBrightnessControlCapabilities` 向 IOMFB 取；如果走 IOMFB，内核要返回什么，对照 hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOMobileFramebuffer.cpp 写出项目现状。

### 补做的并行与结束
六题同时派发：A、B、C 各克隆一份 kernelcache 库，D、E、F 各用自己的用户态库副本。审查与「并行方式」第 6 条相同，每题至少两条新结论按地址复核。结束时回复：每题改了哪份文档的哪几节、新结论摘要、复核了哪几条，以及新建的 IDA 库副本路径。不要提交。
```

## 5. 启动消息

把下面这段发给执行方：

```text
请在本工作区根目录做第三批只读分析的补做。任务说明在 docs/plan/readonly-analysis-prompt.md：先读第 2 节第三批的审阅结果，再执行第 4 节代码块末尾的「第三批补做」（补 A～F）。代码块里的「硬性限制」「材料位置」「并行方式」「证据与写法要求」照旧适用；题 1～14 已经完成，不要重做。

开始前确认以下几点：
1. 先读 AGENTS.md，特别是 §8 检索禁令：禁用内置 grep 工具，禁止递归 grep，禁止对 out/、docs/progress/evidence/ 等大目录做递归内容检索；真机日志只能按具体文件路径逐个读取。派发子 agent 时必须把这条禁令和 Prompt 的「硬性限制」全文写进它的任务说明。
2. 只读，只有一处例外：允许修改补 A～F 各自点名的 6 份第三批文档，以及往 out/ida/ro-2026-11-30/b3x-*/ 下写文件。第三批的其他文档、docs/README.md、docs/backlog/ 都不改；不删除、移动或压缩任何文件，不构建，不运行宿主测试，不 git add/commit/push，不对手机发任何 fastboot、adb 或 tools/k90auto 设备命令。
3. 六题同时派后台子 agent。kernelcache 题（A、B、C）每题先用 cp -c 把 out/ida/kc-23G90/kernelcache.release.v57.i64 克隆到自己的 b3x 目录再打开，不要共用一个库，也不要因为库只有一份而改成串行。idalib 报 worker 上限时排队等。子 agent 跑完会通知你，不要轮询，也不要重复派发。
4. 审查不许跳过：每题至少两条新结论按地址反编译或反汇编复核，不能用字符串存在性代替。涉及本项目现状的结论先用 git grep 查源码和补丁；没把握的写成「推测」或「缺口」。

全部完成后按「补做的并行与结束」一节回复，然后停下，不要提交。
```
