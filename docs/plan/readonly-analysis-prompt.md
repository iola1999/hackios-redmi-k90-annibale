# 只读反编译分析 Prompt

## 1. 使用方式

本文的 Prompt 交给能力较弱、只适合做只读工作的模型或 agent 执行。它用本地 iOS 26.6.2 系统文件、dyld_shared_cache、iPhone 17 设备树和 idalib MCP，提前查清后续问题需要的苹果原生契约，并把结论写成 `docs/analysis/` 下的新文档。执行方不改代码、不碰设备、不提交，产出由主会话审阅后入库。

- 题目取自[待办目录](../backlog/README.md)中能靠苹果用户态文件回答的条目。待办变化后直接修改第 3 节的「题目」部分，其余约束保持不变。
- 2026-11-30 核对过本地材料：根文件系统、共享缓存、`DeviceTree.v57ap.bin` 和 `out/ida/bb-1129/` 的基带 IDA 库都在；本地没有苹果 kernelcache，涉及 iOS 内核扩展的问题只能记为缺口。
- Prompt 要求执行方把题目拆给后台子 agent 并行处理。执行环境不支持后台子 agent 时，按题目顺序自己做。

## 2. 审阅与入库

执行方结束后，主会话按下面的步骤处理产出：

1. 每份文档至少抽查两条「已确认」结论：用 idalib 重新打开对应库，按文档给的地址反编译，核对片段是否一致。不一致的结论降为推测或删除。
2. 推测类结论在用于代码改动之前，先用真机日志或设备树数据核实。
3. 把通过审阅的文档加入[文档入口](../README.md)，在对应待办行补上指针，随相关实现或阶段结论一起提交（AGENTS.md 第 4 节）。
4. `out/ida/ro-<日期>/` 下的中间产物在这批结束后按 AGENTS.md 第 7 节清理，还要继续用的 IDA 库保留。

## 3. 可复制的 Prompt

```text
你在 REDMI K90（SM8750，annibale）移植 iOS 26 的工作区根目录做只读分析：用本地的 iOS 26.6.2（23G90，iPhone18,3／V57AP）系统文件、dyld_shared_cache 和设备树，结合 idalib MCP 反编译，提前查清几个后续问题需要的苹果原生契约，把结论写成文档。你不改代码、不碰设备，产出由主会话审阅后决定是否采用。

## 先读
- AGENTS.md 全文，重点是 §1 文档写作、§3 隐私、§8 检索禁令。
- docs/progress/2026-11-29-batch29-results.md 第 12 节（各线现状）；docs/backlog/platform.md 的 P2、P13、P14 行；docs/backlog/graphics.md 的 G35 行。
- docs/analysis/2026-10-29-quartzcore-vtable-26.md 里 dsc.py 的用法。
- 做基带题前另读 docs/analysis/2026-11-29-baseband-commcenter.md。

## 硬性限制
1. 只读。不修改任何已有文件（包括 docs/README.md、docs/backlog/、源码、脚本），不执行 git add/commit/push，不构建，不运行 fastboot、adb 或 tools/k90auto/ 下的设备脚本。手机可能连着电脑，不要对它发任何命令。
2. 检索禁令（AGENTS.md §8，必须遵守）：禁用内置 grep 工具；shell 里禁止任何目录级递归 grep（grep -r、grep -R、grep -rl、grep -rn、egrep -r、fgrep -r 等）；禁止对 out/、docs/progress/evidence/、docs/analysis/local/、hackios-xnu-kernel/out/、hackios-xnu-kernel/xnu-src/、hackios-xnu-kernel/BUILD/、hackios-xnu-userland/out/、hackios-xnu-userland/build/、annibale-backup/ 以及仓库根目录做递归内容检索或宽泛正则（如 .、.*、^）。查跟踪文件只用 git grep -n '<字面关键词>' -- <具体子目录>；列未跟踪目录只用 ls 或 find <已知子目录> -maxdepth 2；单个文本文件先看体积，再用 rg -F --max-count 点名路径读取；二进制用 strings <单个文件> | rg -F '<关键词>' 或 dsc.py findstr。超过 50 MB 的文件不得整体读入内存。
3. 不联网下载 IPSW 或其中任何文件。本地没有苹果 kernelcache；需要内核扩展（kext）才能回答的点，写进文档的「缺口」小节，说明要查哪个 kext、查什么。
4. 隐私：文档只写项目相对路径，不写本机用户目录等绝对路径、设备序列号、Wi-Fi 地址。
5. 辅助脚本（如解析设备树的 Python）和所有中间产物只放在 out/ida/ro-<运行日期>/ 下。

## 材料位置
- 根文件系统：hackios-xnu-userland/ios26/rootfs/（如 usr/libexec/backboardd、usr/libexec/locationd、usr/libexec/audiomxd、System/Library/LaunchDaemons/）；Cryptex：hackios-xnu-userland/ios26/cryptex/；文件清单：hackios-xnu-userland/ios26/system.files。
- dyld_shared_cache：hackios-xnu-kernel/ios26/23G90__iPhone18,3/。用 python3 -I hackios-xnu-kernel/tools/dsc/dsc.py images --filter <名字> 找库，用 dsc.py extract <库名> -o out/ida/ro-<日期>/<子题>/<库名> 抽出单个库再交给 IDA。不要把整个共享缓存交给 IDA。
- 设备树：hackios-xnu-kernel/out/ipsw/v57/26/DeviceTree.v57ap.bin（iPhone 17 的 Apple 设备树二进制，只读）。仓库里没有现成的解析工具，由主 agent 在准备阶段写一个只读解析脚本，导出为文本供各子题使用。
- 已有 IDA 库：out/ida/bb-1129/ 下的 libBasebandManager、libBBUpdaterDynamic、libPCITransport（.i64），基带题直接使用。
- idalib MCP 用法：idb_list → idb_open（一次只开一个库，用完 idb_close）→ lookup_funcs、find_regex、get_string、xrefs_to、decompile、analyze_function、imports_query。大二进制首次分析较慢，等分析完成再查询。

## 并行方式
你是这次分析的主 agent，负责准备、派发、审查和写文档；具体子题交给后台子 agent 并行处理。环境不支持后台子 agent 时，按题目顺序自己做。
1. 准备（主 agent 自己做）：读完「先读」里的文档；建好 out/ida/ro-<日期>/ 和各子题目录；写设备树解析脚本，把 DeviceTree.v57ap.bin 导出为 out/ida/ro-<日期>/devicetree.txt（节点路径加属性名、长度、可读值）。
2. 派发：按下表拆成子题，每个子题派一个后台子 agent。同时运行的子 agent 不超过 4 个；题 4 等前面有子 agent 结束、空出名额后再派。子 agent 不再派发下一级子 agent。
   - 1a：backboardd 与 IOHID 侧的传感器匹配条件，以及 `missing accel HID service plugin` 的出处。
   - 1b：locationd／CoreMotion 与自动亮度组件读取的传感器服务、事件格式和上报频率。
   - 1c：devicetree.txt 里的传感器节点和属性，并在用户态二进制里找哪些属性名被读取。
   - 2a：插上充电线时触发触感的进程、模式或资源及参数，开机时已插线是否播放。
   - 2b：马达模型参数的来源，以及 `com.apple.audio.hapticd` 由谁提供、为何首次连接会超时。
   - 3：基带第二阶段与 Sahara 通道（整题一个子 agent，独占 out/ida/bb-1129/ 的三个库）。
   - 4：键盘区域拖动卡顿（G35）。
3. 子 agent 的任务说明必须自含，原样附上本 Prompt 的「硬性限制」「材料位置」「证据与写法要求」三节和对应题目段落，写明它的子题编号和输出目录 out/ida/ro-<日期>/<子题>/。子 agent 只在这个目录里写文件，不写 docs/，把结论写成 notes.md：每条结论带出处，并按已确认、推测、缺口分类。
4. 同一个 .i64 同一时间只允许一个子 agent 打开；需要同一个库的子题，各自抽出副本到自己的目录，或者等前一个子 agent 结束再派。
5. 后台子 agent 结束时会通知你，不要轮询，也不要重复派发同一子题。等待期间可以审查已经结束的子题。
6. 审查：每份 notes.md 至少挑两条「已确认」结论，自己用 idalib 打开对应库，按地址重新反编译核对片段。不一致的降为推测，或带着具体问题让该子 agent 返工。核对了哪几条、结果如何，写进对应文档的「核对」小节。
7. 同一题的子题都审查完以后，由你合并成这一题的文档。

## 题目

### 题 1：iOS 侧运动与环境传感器的接入契约（P14）
背景：内核已从高通 ADSP 拿到加速度计样本（约 9.8 m/s²），iOS 读不到；backboardd 日志报 `missing accel HID service plugin`。
要查清：
- backboardd、locationd（CoreMotion）以及自动亮度相关组件（如 CoreBrightness）在 iPhone 上分别按什么 IOKit 匹配条件找加速度计、陀螺仪、环境光、接近传感器：类名，PrimaryUsagePage／PrimaryUsage、DeviceUsagePairs、Built-In、Transport 等属性的取值。
- `missing accel HID service plugin` 在哪个函数打出、打出前检查了什么。
- 样本经 IOHIDEvent 上报时的事件类型、字段、单位和坐标系，上报频率由哪个属性或调用设置。
- 设备树 V57AP 里对应的传感器节点（SPU／AOP 一类）及其属性，哪些属性会被用户态读取。
产出：按「服务 → 匹配属性 → 事件格式 → 读取方」列表格；最后单列一节「本项目内核需要提供什么」。

### 题 2：充电振动与苹果马达模型（P2）
背景：内核按 iOS 写给虚拟执行器（VirtualAudioDevice_Actuator）的波形驱动马达，多数触感已和 iPhone 对齐，只有插上充电线时的振动偏弱。已知苹果马达约为 f0 130 Hz、Q 7.23。
要查清：
- 插上充电线时由哪个进程触发这次触感，用的是哪个模式、AHAP 或内置资源，以及它的强度、锐度、频率和时长参数。
- 开机过程中已经插着线时，iOS 会不会也播放这次振动，判断条件是什么。
- 马达模型参数（谐振频率、Q、驱动电压上限、制动）在 iOS 里从哪里读取：设备树属性还是框架内常量。
- `com.apple.audio.hapticd` XPC 首次连接超时的可能原因：这个 Mach 服务由哪个进程提供、对应 launchd plist 的 MachServices 与启动条件。
产出：参数表（每项带出处），以及一节「对本项目调参的含义」。

### 题 3：基带 BBUpdater 第二阶段与 Sahara 通道（P13）
背景：BBUpdater 第一阶段已通过，第二阶段要等 SBL 经 sahara 通道（通道 1）发来 Hello。项目里的基带桥（hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBaseband.cpp，约 254 行）对 qmux 以外的通道只记录写入，不回包。
要查清：
- libBBUpdaterDynamic 第二阶段完整的消息序列：等哪些 Sahara 包（Hello、Read Data、End of Image Transfer、Done、Command Mode 等），各包的字段、期望值、超时与重试次数，失败时打什么日志。
- libPCITransport 打开 sahara 通道的方式，以及读写长度与超时。
- 如果在桥里模拟 SBL，最少要回应哪些包、每一步填什么字段；哪些步骤必须有真实基带参与、无法模拟。
产出：时序表（主机发／设备回／字段／函数地址），以及「可模拟／不可模拟」的结论。

### 题 4：键盘区域拖动卡顿（G35）
背景：设置搜索页弹出键盘后在键盘区域拖动，backboardd 每帧 150～500 ms，GPU 只用约 1 ms；设置首页拖动正常。
要查清：iOS 26 键盘背景用到的图层和滤镜（CABackdropLayer、模糊、材质等类）；在键盘区域拖动会触发哪些手势（如空格键移动光标、轨迹板模式），以及它们让 backboardd／QuartzCore 走哪条渲染路径、哪些 CPU 侧工作可能每帧重复。只列候选和依据，不下定论。

## 证据与写法要求
- 每条结论都要带出处：二进制相对路径，加函数名或地址，再加几行关键反编译片段或字符串原文。地址要写明来源：共享缓存里的地址，还是抽出后的库里的地址。
- 结论分三类标注：已确认（有反编译或数据出处）、推测（只有间接依据，写明依据）、缺口（需要 kernelcache、真机日志或其他材料，写明需要什么）。看不到的细节不要补全，不确定就直接写不确定。
- 每题新建一份文档：docs/analysis/<运行日期>-ro-<主题>.md，例如 docs/analysis/2026-12-01-ro-sensor-hid-contract.md。遵守 AGENTS.md §1：一个段落一行，不按宽度硬换行；二级标题按 `## 1. 标题` 连续编号；单段不超过约 500 字符；有两个以上独立事实点时用列表或表格。开头写明适用版本（iOS 26.6.2 23G90、iPhone18,3）、日期和分析范围。
- 中文表述直接写结论，不用比喻，不写夸大的评价词。
- 每份文档写完运行 python3 tools/check-docs.py <新文档路径>。新文档尚未加入文档入口，「不可达」一类报错可以忽略；链接、标题编号、硬换行和长段落问题要修掉。

## 结束时
回复一份清单：每题的文档路径、三到五行结论摘要、已确认／推测／缺口各几条、每题核对了哪几条及结果，以及用到的 IDA 库路径。不要提交，由主会话审阅后整理入库。
```
