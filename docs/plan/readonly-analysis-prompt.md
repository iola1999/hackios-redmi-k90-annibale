# 只读反编译分析 Prompt

## 1. 使用方式

本文的 Prompt 交给能力较弱、只适合做只读工作的模型或 agent 执行。它用本地的 iOS 26.6.2 系统文件、dyld_shared_cache、iPhone 17 设备树、K90 设备树与固件、项目源码和已有真机轮次记录，配合 idalib MCP，提前查清后续问题需要的苹果原生契约、高通侧参数和性能热点，把结论写成 `docs/analysis/` 下的新文档。执行方不改代码、不碰设备、不提交，产出由主会话审阅后入库。

- 题目取自[待办目录](../backlog/README.md)中不需要真机就能推进的条目。每批结束后把第 4 节的「题目」换成下一批，其余约束按上一批审阅发现的问题补充。
- 本地没有苹果 kernelcache，涉及 iOS 内核扩展的问题只能记为缺口。K90 的 ADSP 固件是 Hexagon 代码，只做字符串与段结构分析。
- Prompt 要求执行方把题目拆给后台子 agent 并行处理。执行环境不支持后台子 agent 时，按题目顺序自己做。
- 第 5 节是发给执行方的启动消息，执行方需要在本工作区运行，才能读到本文和本地材料。

## 2. 批次记录

- 第一批（2026-11-30）：[传感器 HID 接入契约](../analysis/2026-11-30-ro-sensor-hid-contract.md)、[充电触感与苹果马达模型](../analysis/2026-11-30-ro-charging-haptics.md)、[BBUpdater 第二阶段与 Sahara 通道](../analysis/2026-11-30-ro-baseband-sahara.md)、[键盘区域拖动卡顿](../analysis/2026-11-30-ro-keyboard-drag-backdrop.md)。审阅时 7 处地址复核一致；发现的问题是对项目现状的判断没有对照源码、建议与自身缺口矛盾、推测写进了「已确认」，第 4 节的约束已据此补充。
- 第二批（2026-11-30）：题目见第 4 节，14 份文档列在[文档入口](../README.md)第 5、7 节。审阅时 IDA 抽查 31 处地址全部成立，其中 4 处补了限定条件，BBUpdater 外层循环另补出 Done 返回 0 时的回环赋值。对照源码与进展记录改了 4 处项目现状：IOPMrootDomain 随 XNU 编入并由补丁默认拒绝休眠、mediaanalysisd 已有 `hv_vmm_present` 进程级报告与 macOS 权重部署、K90 正常亮度上限已由设备树确认、ir3 编译队列探针已在构建内。问题仍是判断项目现状时漏查上游源码、补丁与进展记录，第 4 节约束 6 已据此补充。

## 3. 审阅与入库

执行方结束后，主会话按下面的步骤处理产出：

1. 每份文档至少抽查两条「已确认」结论：用 idalib 重新打开对应库，按文档给的地址反编译，核对片段是否一致。不一致的结论降为推测或删除。
2. 涉及项目现状的结论（「本项目缺少 X」「已经实现 Y」）用 `git grep` 对照源码核实。
3. 推测类结论在用于代码改动之前，先用真机日志或设备树数据核实。性能采集方案由主会话按 AGENTS.md 第 5 节安排真机轮次。
4. 把通过审阅的文档加入[文档入口](../README.md)，在对应待办行补上指针，随相关实现或阶段结论一起提交（AGENTS.md 第 4 节）。
5. `out/ida/ro-<日期>/` 下的中间产物在这批结束后按 AGENTS.md 第 7 节清理，还要继续用的 IDA 库保留。分析用过的真机原始串口日志，在结论入库后按 AGENTS.md 第 7 节删除。

## 4. 可复制的 Prompt

```text
你在 REDMI K90（SM8750，annibale）移植 iOS 26 的工作区根目录做只读分析：用本地的 iOS 26.6.2（23G90，iPhone18,3／V57AP）系统文件、dyld_shared_cache、iPhone 17 设备树、K90 设备树与固件、项目源码和已有真机轮次记录，结合 idalib MCP，提前查清后续问题需要的苹果原生契约、高通侧参数和性能热点，把结论写成文档。你不改代码、不碰设备，产出由主会话审阅后决定是否采用。

## 先读
- AGENTS.md 全文，重点是 §1 文档写作、§3 隐私、§8 检索禁令。
- docs/plan/readonly-analysis-prompt.md 第 2 节：上一批的产出和审阅发现的问题，本批不要重犯。
- docs/backlog/ 下 platform.md、graphics.md、multimedia.md、system.md 中与本批题目对应的行。
- docs/progress/2026-11-29-batch29-results.md 第 4～6 节与第 12 节（最近一批的现状）。
- docs/analysis/2026-10-29-quartzcore-vtable-26.md 里 dsc.py 的用法；tools/k90auto/tdsym.py 文件头的用法说明。
- 上一批的四份分析：docs/analysis/2026-11-30-ro-sensor-hid-contract.md、2026-11-30-ro-charging-haptics.md、2026-11-30-ro-baseband-sahara.md、2026-11-30-ro-keyboard-drag-backdrop.md。

## 硬性限制
1. 只读。不修改任何已有文件（包括 docs/README.md、docs/backlog/、源码、脚本），不执行 git add/commit/push，不构建，不运行宿主测试，不运行 fastboot、adb 或 tools/k90auto/ 下会连接设备的脚本。手机可能连着电脑，不要对它发任何命令。允许运行只读离线工具（dsc.py、tdsym.py、kernsym.py 等），输出只写到 out/ida/ro-<运行日期>/。
2. 检索禁令（AGENTS.md §8，必须遵守）：禁用内置 grep 工具；shell 里禁止任何目录级递归 grep（grep -r、grep -R、grep -rl、grep -rn、egrep -r、fgrep -r 等）；禁止对 out/、docs/progress/evidence/、docs/analysis/local/、hackios-xnu-kernel/out/、hackios-xnu-kernel/xnu-src/、hackios-xnu-kernel/BUILD/、hackios-xnu-userland/out/、hackios-xnu-userland/build/、annibale-backup/ 以及仓库根目录做递归内容检索或宽泛正则（如 .、.*、^）。查跟踪文件只用 git grep -n '<字面关键词>' -- <具体子目录>（项目源码在 hackios-xnu-kernel/xnu/files/、hackios-xnu-kernel/xnuloader/、hackios-xnu-userland/userland/，子模块内用 git -C <子模块> grep）；列未跟踪目录只用 ls 或 find <已知子目录> -maxdepth 2；单个文本文件先看体积，再用 rg -F --max-count 点名路径读取；二进制用 strings <单个文件> | rg -F '<关键词>' 或 dsc.py findstr。超过 50 MB 的文件不得整体读入内存。
3. 真机轮次日志（docs/progress/evidence/k90auto/<轮次>/run/sNNN.log 等）只能按具体文件路径读：先用 ls 列出文件，再逐个文件用 rg -a -F --max-count 或 Python 流式读取。这些日志单轮可达数百 MB，不要一次性加载。
4. 不联网下载任何文件。不读 annibale-backup/（分区备份，只做恢复用）。本地没有苹果 kernelcache；需要内核扩展（kext）才能回答的点写进「缺口」，说明要查哪个 kext、查什么。
5. 隐私：文档只写项目相对路径，不写本机用户目录等绝对路径、设备序列号、IMEI、Wi-Fi／蓝牙地址、主机名。out/fw-sensors/android-1129/ 与真机日志含本机校准数据和设备标识，只能引用文件名、传感器名、型号和数据类型，不抄校准数值和标识。
6. 结论涉及「本项目缺少 X」「本项目已实现 Y」时，必须先用 git grep 查项目源码，并在文档里写出源码路径；没查就不能下这类结论。项目内核由上游 XNU 源码、`hackios-xnu-kernel/xnu26/patches/` 补丁与 `hackios-xnu-kernel/xnu/files/` 覆盖文件三部分组成，上游已有的子系统（如 IOPMrootDomain）默认存在，要查的是补丁有没有改它。写项目现状前还要读对应待办行及其链接的进展记录，已做过的方案在那里。

## 材料位置
- iOS 根文件系统：hackios-xnu-userland/ios26/rootfs/；Cryptex：hackios-xnu-userland/ios26/cryptex/；文件清单：hackios-xnu-userland/ios26/system.files。
- dyld_shared_cache：hackios-xnu-kernel/ios26/23G90__iPhone18,3/。用 python3 -I hackios-xnu-kernel/tools/dsc/dsc.py images --filter <名字> 找库，用 dsc.py extract <库名> -o out/ida/ro-<日期>/<子题>/<库名> 抽出单个库再交给 IDA。不要把整个共享缓存交给 IDA。
- 共享缓存指针还原：抽出的库里数据指针默认是压缩编码，IDA 不解码时 ObjC 元数据和交叉引用会缺失。抽取时加 --flatten-pointers（dsc.py extract <库名> -o <输出> --flatten-pointers）即可还原。解析 ObjC 方法表与调用桩可以用上一批的 out/ida/ro-2026-11-30/t4/objc_methods.py、resolve_stubs.py（复制到本批目录使用）；上一批抽出的库和 .i64 也在 out/ida/ro-2026-11-30/ 下，可以直接复用。
- iPhone 17 设备树：hackios-xnu-kernel/out/ipsw/v57/26/DeviceTree.v57ap.bin；上一批导出的文本在 out/ida/ro-2026-11-30/devicetree.txt，解析脚本是同目录的 dt_export.py。
- K90 设备树：docs/analysis/data/annibale.dts.gz（gzip 压缩的文本，用 Python gzip 流式读取，或 gzip -dc 后接 rg -F）；硬件图谱：docs/analysis/annibale-hw-map.md。
- K90 ADSP 固件：hackios-xnu-userland/fw-adsp/（adsp.mdt 与 adsp.bNN 分段、adsp_dtb.*）。Hexagon 代码，只做 strings 与段表分析。
- K90 原厂 Android 传感器配置：out/fw-sensors/android-1129/（vendor-etc-sensors、odm-etc-sensors、persist；含校准，见限制 5）。
- 已有 IDA 库：out/ida/bb-1129/（libBasebandManager、libBBUpdaterDynamic、libPCITransport 的 .i64）。
- 真机轮次记录（Git 忽略）：docs/progress/evidence/k90auto/ 下：kernel-12377-s2j-s2j（转场帧率与键盘区域拖动，含冻结时的线程样本）、kernel-12377-b28r3-s1b（同一套手势的基线）、kernel-12377-s2b-s2b 与 kernel-12377-s2d-s2d（开机耗时；s2b 也是第一次拔线复位）、kernel-12377-s2r-s2r（用户拔线录屏时复位）、kernel-12377-s2s-s2s（开机读到的 PMIC 开机记录）。每轮的 run/commands.jsonl 记录了每条命令与时间，render-report.txt 是该轮摘要。
- idalib MCP 用法：idb_list → idb_open（一次只开一个库，用完 idb_close）→ lookup_funcs、find_regex、get_string、xrefs_to、decompile、analyze_function、imports_query。大二进制首次分析较慢，等分析完成再查询。

## 并行方式
你是这次分析的主 agent，负责准备、派发、审查和写文档；具体子题交给后台子 agent 并行处理。环境不支持后台子 agent 时，按题目顺序自己做。
1. 准备（主 agent 自己做）：读完「先读」里的文档；建好 out/ida/ro-<日期>/ 和各子题目录；把上一批的 ObjC 方法表与调用桩解析脚本复制到本批目录。
2. 派发：按下面的子题表派后台子 agent，每个子题一个。同时运行的子 agent 不超过 4 个，按表中顺序派，有子 agent 结束、空出名额后再派下一个。子 agent 不再派发下一级子 agent。标为可选的子题在必做子题全部派完后再派。
   - 1a：powerd 与 IOPM 的系统休眠、唤醒流程。
   - 1b：backboardd／SpringBoard 的熄屏、亮屏与唤醒来源。
   - 2：thermalmonitord 的输入、档位与动作。
   - 3：触感合成的锐度、强度映射与 K90 马达参数。
   - 4：IOSurface selector 17。
   - 5：人脸检测与 ANE 缺失时的回退。
   - 6a：基带缺口跟进。
   - 6b：传感器缺口跟进。
   - 7：K90 原厂传感器清单与订阅参数。
   - 8：拔线复位线索。
   - 9a：s2j 键盘区域拖动的冻结样本符号化。
   - 9b：s2j 与 s1b 转场长帧的冻结样本对照。
   - 9c：开机阶段 backboardd 的耗时来源。
   - 10：性能采集方案。
   - 11a（可选）：亮度上限与 EDR／HBM。
   - 11b（可选）：bluetoothd 配对对控制器的要求。
   - 11c（可选）：录像硬件编码的用户态契约。
3. 子 agent 的任务说明必须自含，原样附上本 Prompt 的「硬性限制」「材料位置」「证据与写法要求」三节和对应题目段落，写明它的子题编号和输出目录 out/ida/ro-<日期>/<子题>/。子 agent 只在这个目录里写文件，不写 docs/，把结论写成 notes.md：每条结论带出处，并按已确认、推测、缺口分类。
4. 同一个 .i64 同一时间只允许一个子 agent 打开；需要同一个库的子题，各自抽出副本到自己的目录，或者等前一个子 agent 结束再派。
5. 后台子 agent 结束时会通知你，不要轮询，也不要重复派发同一子题。等待期间可以审查已经结束的子题。
6. 审查：每份 notes.md 至少挑两条「已确认」结论，自己重新核对（反编译地址、设备树行、日志原文或源码行）。不一致的降为推测，或带着具体问题让该子 agent 返工。另外检查有没有把推测写进「已确认」、有没有没查源码就断言项目现状。核对了哪几条、结果如何，写进对应文档的「核对」小节。
7. 同一题的子题都审查完以后，由你合并成这一题的文档。合并时统一小节编号，删掉重复内容；建议与缺口互相矛盾时以缺口为准，把建议改为「未确认」。

## 题目

### 题 1：熄屏、系统休眠与唤醒的原生流程（P9）
背景：本项目的显示电源 selector 直接返回成功，系统休眠默认禁用；按电源键熄屏后，iOS 期望内核做什么还没查清。
要查清：
- 1a：powerd 发起系统休眠的条件与步骤（IOPMAssertion、空闲判定、IOPMrootDomain 的休眠请求与通知、`kIOMessageSystemWillSleep` 等确认顺序），以及唤醒后用户态等待的通知与属性。
- 1b：backboardd、SpringBoard 在熄屏和亮屏时对 IOMobileFramebuffer 与背光调用哪些 selector 或属性、顺序如何；唤醒来源（电源键、抬起唤醒、通知、充电插入）在用户态如何识别。
- 本项目现有实现对照：在 hackios-xnu-kernel/xnu/files/iokit/Kernel/ 中查 MiniIOMobileFramebuffer 与背光相关文件的电源 selector 处理，写出差异。
产出：熄屏到休眠、唤醒到亮屏两张时序表（进程、调用、内核需要的行为），以及「本项目需要补的契约」清单。

### 题 2：原生温控 thermalmonitord 的输入与动作（P10、P22）
背景：本项目目前只在内核按 70／75 °C 软限频，iOS 的 thermalmonitord 没有拿到原生的温度输入。
要查清：
- thermalmonitord 在 iPhone18,3 上读取哪些温度来源（IOHIDEventService 温度服务的 usage、AppleSMC 键或其他 IOKit 服务），按产品选择的配置在哪里（rootfs 内的 plist 或二进制内嵌表）。
- 热压力档位如何计算、对外发布到哪里（`com.apple.system.thermalpressurelevel` 等通知、IOKit 属性），以及档位变化时它调用哪些限制动作（CPU／GPU 上限、背光上限、充电限流）。
- 对照 K90 设备树里的 tsens 与 vadc 通道（docs/analysis/data/annibale.dts.gz），列出哪些 K90 传感器可以对应苹果的哪类温度输入。
产出：输入表、档位与动作表，以及「本项目需要补的契约」清单。

### 题 3：触感合成的锐度、强度映射与 K90 马达参数（P2）
背景：上一批查清了充电振动用 0.4 s 连续事件（Intensity 1、Sharpness 0.422601），马达模型参数来自 AID8023 调音；还不知道 iPhone 把锐度和强度换算成什么驱动频率与幅度。本项目马达谐振约 173.7 Hz，内核驱动在 hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_haptic.c。
要查清：
- CoreHaptics／AudioToolbox 的触感合成器（AUHapticSynth 等）对 HapticContinuous 与 HapticTransient 的换算：锐度到频率、强度到幅度的公式或查表，是否受 AID8023 调音文件影响（rootfs Library/Audio/Tunings/ 下与触感相关的文件）。
- 按上述换算，算出充电振动 0.4 s 段和常见 transient（键盘、开关）的目标频率与幅度。
- K90 设备树里 hv-haptics 节点的参数（LRA 周期、vmax、刹车与预设波形），以及驱动源码里已经使用了哪些。写出测量马达 Q 值可用的硬件手段（如自动谐振跟踪或过零检测寄存器），只列方案，不操作设备。
产出：换算公式或表（带出处）、目标参数表、K90 马达参数表和 Q 值测量方案。

### 题 4：IOSurface selector 17（G34）
背景：天气小组件等客户端调用 MiniIOSurface 的 selector 17 时返回未实现。实现在 hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniIOSurface.cpp。
要查清：IOSurface.framework 里调用 selector 17 的函数、输入输出结构的大小与字段、对返回值和输出的使用方式，以及哪些上层 API 会走到它；判断它对应的功能（例如通知端口或事件对象），并给出内核实现需要满足的最小契约。
产出：selector 17 的参数表、调用方清单与最小契约。

### 题 5：人脸检测与 ANE 缺失时的回退（S11、M6）
背景：mediaanalysisd 的人脸检测受 BWE5／E5RT 门控，K90 没有苹果神经网络引擎（ANE）。之前的尝试见 docs/progress/2026-11-25-batch5-ane-fallback.md。
要查清：mediaanalysisd 用到的人脸检测模型包与加载路径；Espresso／E5RT 在打开 ANE 设备失败时是否有 CPU 或 GPU 回退、由什么条件决定；需要哪些 IOKit 服务或属性（如 H11ANE 相关的用户客户端）才能让门控通过。
产出：模型与加载链路表、回退条件表，以及可行路径与外部边界的结论。

### 题 6：上一批缺口跟进（P13、P14）
- 6a 基带：BBUpdater 的镜像清单（item list）中每个内部编号对应的文件名与发送顺序（参考上一批文档提到的 `sub_20E119D04` 与 `BBUEUR25UpdateSource`）；Hello mode 0 与 1 的确切语义；MAV25 是否强制走 Maverick（type 165）流程，强制条件是什么。
- 6b 传感器：CoreBrightness 匹配环境光服务的条件（usage、Built-In、位置等，从 `ALS service %p: builtIn=%u location=%lu` 的打印函数回溯）；CoreMotion 匹配陀螺仪与加速度计服务的完整字典（`CLAccelerometer::openHidDevice`、`CLGyro::openHidDevice` 插入的常量）。
产出：分别追加为两份新文档（不改上一批文档），开头注明是对哪份文档哪条缺口的跟进。

### 题 7：K90 原厂传感器清单与订阅参数（P14，高通侧）
背景：内核已能经 ADSP 传感器域订阅加速度计（hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors_ssc.inc 等），光感、接近、陀螺仪还没接。
要查清：从 out/fw-sensors/android-1129/ 的配置和 hackios-xnu-userland/fw-adsp/ 的字符串，整理 K90 实际装的传感器（数据类型、厂商驱动名、是否常开）、订阅时需要的属性（采样率、批处理、校准来源）；registry 写回 persist 时用到的文件操作（与 apps_std `frename` 的关系）。对照内核现有订阅代码，列出接光感、接近、陀螺仪各自缺什么。
产出：传感器清单表（不含校准数值）、订阅参数表与缺口清单。

### 题 8：拔线复位线索（P8）
背景：开发轮（loader 经 USB 启动内核，主机侧脚本持续交互）中拔掉数据线后数秒复位，PMIC 记录为 `PS_HOLD@RESET` 的 HARD_RESET，属于 SoC 侧发起；从开机菜单独立启动时拔线不复位。
要查清：
- 读 hackios-xnu-kernel/xnuloader/ 与内核源码中会触发复位的路径（PSCI 复位、看门狗、loader 返回、USB 断开或主机心跳超时的处理），找出哪些只在开发轮（主机发起的运行）里生效。
- 读 kernel-12377-s2b-s2b 与 kernel-12377-s2r-s2r 拔线前后的最后日志（用 run/commands.jsonl 定位时间），以及 kernel-12377-s2s-s2s 开机时读到的 PMIC 开机记录，按时间对照。
产出：候选复位路径表（源码位置、触发条件、是否只在开发轮生效）、日志时间线，以及下一次真机复测要看的判据。

### 题 9：冻结时线程样本的符号化（G35、G27、G29）
背景：内核在触摸开始后连续多帧没出画面时，会打印 backboardd、SpringBoard 与 input26-service 的线程样本（日志行以 `freeze:` 和 `tl: td` 开头，含 slide 与 exec 基址）。用 tools/k90auto/tdsym.py 可以把 pc 解析到共享缓存里的库加偏移。
- 9a：kernel-12377-s2j-s2j 中设置搜索页键盘区域拖动期间的冻结样本，统计 backboardd 各线程停在哪些函数，结合上一批键盘背板分析判断是捕获组、软件渲染还是其他路径。
- 9b：kernel-12377-s2j-s2j 与 kernel-12377-b28r3-s1b 中控制中心、App 上滑回桌面两类手势的冻结样本对照，列出 s2j 仍然存在的长帧集中在哪些函数。
- 9c：kernel-12377-s2b-s2b 与 kernel-12377-s2d-s2d 开机日志中 backboardd 加载 Accessibility 相关 bundle 约 8.4 s 的时间段，找出这段时间里它在等什么（日志时间线、可用的线程样本）。
用 run/commands.jsonl 的时间把样本对到具体手势。地址需要反编译确认时，用 dsc.py extract 抽出对应库。
产出：每类场景的热点函数表（库、偏移、符号、出现次数、所在线程）与解释，解释里区分已确认与推测。

### 题 10：性能采集方案（G12、G27、G29、G10、G35、P22、ENG-15、ENG-16、M11）
背景：这些待办都需要真机采集数据，主会话会按 AGENTS.md 第 5 节安排轮次（一轮一个变量、一批至多 3 轮）。
要做：读 tools/k90auto/README.md 与相关脚本（cycle.py 的 --tour、prof.py、tdsym.py、battery_trace、ANNIBALE_PASS_TIMES 等已有开关），为每个待办写一份可直接执行的采集方案：用哪些开机参数与环境变量、做哪些动作、采哪些读数、怎样判读、通过与失败的判据，以及可以合并在同一轮的项目。不能确定某个开关是否存在时，写明需要主会话确认。
产出：一份方案文档，按待办编号分节，最后给出建议的轮次编排。

### 题 11（可选）
- 11a 亮度上限与 EDR／HBM（P19）：CoreBrightness 与 backboardd 如何决定最大亮度和 EDR 余量，读取哪些 IOMobileFramebuffer 或背光属性；对照 V57AP `/backlight` 节点和 K90 面板的正常与 HBM 上限。
- 11b bluetoothd 配对（P5）：bluetoothd 初始化与配对时对控制器发送的 HCI 命令（含厂商命令）、需要控制器支持的能力，以及 A2DP 音频路由需要的服务；对照本项目蓝牙代码（hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_*.c）。
- 11c 录像硬件编码（M10）：VideoToolbox 的 H.264／HEVC 硬件编码插件、它打开的 IOKit 服务与用户客户端 selector、cameracaptured 录像时的编码会话参数。
产出：每项一份文档，结构同前。

## 证据与写法要求
- 每条结论都要带出处：二进制相对路径加函数名或地址，再加几行关键反编译片段或字符串原文；设备树写节点路径与行号；日志写轮次目录、文件名与行号；源码写路径与行号。地址要写明来源：共享缓存里的地址，还是抽出后的库里的地址。
- 结论分三类标注：已确认（有反编译、数据、日志或源码出处）、推测（只有间接依据，写明依据）、缺口（需要 kernelcache、真机日志或其他材料，写明需要什么）。推测不能放进「已确认」小节；看不到的细节不要补全，不确定就直接写不确定。
- 每题新建一份文档：docs/analysis/<运行日期>-ro-<主题>.md，例如 docs/analysis/2026-12-01-ro-sleep-wake.md。遵守 AGENTS.md §1：一个段落一行，不按宽度硬换行；二级标题按 `## 1. 标题` 连续编号，三级标题也在文档内统一编号，不保留子题笔记的旧编号；单段不超过约 500 字符；有两个以上独立事实点时用列表或表格。开头写明适用版本（iOS 26.6.2 23G90、iPhone18,3；涉及 K90 时写明来源文件）、日期和分析范围。
- 中文正文统一用全角标点，直接写结论，不用比喻，不写夸大的评价词。
- 每份文档写完运行 python3 tools/check-docs.py <新文档路径>。新文档尚未加入文档入口，「不可达」一类报错可以忽略；链接、标题编号、硬换行和长段落问题要修掉。
- 中间产物（抽出的库、IDA 数据库、脚本、临时文本）只放 out/ida/ro-<日期>/。

## 结束时
回复一份清单：每题的文档路径、三到五行结论摘要、已确认／推测／缺口各几条、每题核对了哪几条及结果，以及用到的 IDA 库路径。没做的可选题写明未做。不要提交，由主会话审阅后整理入库。
```

## 5. 启动消息

把下面这段发给执行方：

```text
请在本工作区根目录执行一轮只读分析。完整任务说明在 docs/plan/readonly-analysis-prompt.md：先读第 1、2 节了解背景和上一批的问题，然后把第 4 节代码块里的 Prompt 当作你的任务逐条执行；第 3 节由主会话负责，你不用做。

开始前确认以下几点：
1. 先读 AGENTS.md，特别是 §8 检索禁令：禁用内置 grep 工具，禁止递归 grep，禁止对 out/、docs/progress/evidence/ 等大目录做递归内容检索；真机日志只能按具体文件路径逐个读取。派发子 agent 时必须把这条禁令和 Prompt 的「硬性限制」全文写进它的任务说明。
2. 整个过程只读：不改已有文件，不构建，不运行宿主测试，不 git add/commit/push，不对手机发任何 fastboot、adb 或 tools/k90auto 设备命令。只允许新建 docs/analysis/<今天日期>-ro-<主题>.md，以及往 out/ida/ro-<今天日期>/ 下写中间产物。
3. 按 Prompt 的「并行方式」拆题并派后台子 agent，同时最多 4 个，按子题表顺序派，可选题最后派。子 agent 跑完会通知你，不要轮询，也不要重复派发。
4. 每条结论都要带出处。涉及本项目现状的结论先用 git grep 查源码；没把握的写成「推测」或「缺口」，不要补全看不到的细节。日志和传感器配置里的校准数值、序列号、地址不得写进文档。

全部完成后按 Prompt「结束时」一节回复清单，然后停下，不要提交。
```
