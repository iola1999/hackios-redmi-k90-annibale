# AGENTS.md — hackios-redmi-k90-annibale 工作区约定

HackiOS（XNU + 未修改的 iOS 用户态，当前为 iOS 26.6.2）移植到 REDMI K90（SM8750，代号 `annibale`）的顶层工作区。代码位于两个 submodule（`hackios-xnu-kernel/`、`hackios-xnu-userland/`，工作分支均为 `k90-port`），本仓库存放文档、脚本与配置。项目概况见 [README.md](README.md)，专题入口见 [docs/README.md](docs/README.md)，待办方向见[待办目录](docs/backlog/README.md)。

> **严厉禁令**：禁止在 shell 中执行目录级递归 `grep`，严禁对 `out/`、`docs/` 整目录等大目录做任何递归内容检索；违规会耗尽主机内存并触发系统查杀进程，细则见 [§8](#8-检索与大目录访问禁令)。

## 1. 文档写作约定

1. **禁止按字符宽度硬换行。** 一段一行、一列表项一行、一引用段一行（`> ` 开头）；仅在确实需要视觉换行时使用行尾双空格；代码块、表格行与标题行保持原样。存量文件用 `python3 tools/unwrap_md.py [--check] <file.md> ...` 批量处理。
2. **禁止巨型段落与堆砌长句。** 单段只说一件事，控制在 3～5 句、约 500 字符以内；包含两个以上独立事实点时拆成列表、表格或子小节，不把多个事实串进同一长句。
3. **标题编号、排版与路径。** 二级标题按每篇文档从上到下连续编号（`## 1. 标题`），调整后同步更新页内链接；西文／数字／反引号与中文间可留一格，中文与全角标点间不留空格；仓库引用一律用项目相对路径，设备与备份参数按 §3 经环境变量或本地配置传入。
4. **事实分层与即时清理。** 哈希链、计数、命令原文写入所属取证或实测小节，正文只留结论与指针，同一事实不重复抄写；已撤销结论、旧排期与已结案待核删去过程叙述，只留一行结果与出处，往来过程不入库。
5. **按用途分类存放与职责划分。** `backlog` 放未完成项与验收条件，`plan` 放批次计划、架构决策与常设规则，`analysis` 放结论与实测数据，`progress` 只记单轮结果与指针；全项目入口在 [docs/README.md](docs/README.md)，本文件只保留工作约束与任务路由，工具用法就近放工具 README。
6. **区分现行与历史，改动先查既有。** 手册引用当前脚本与参数来源，阶段分析注明版本、日期与验证范围；同主题优先更新原文档，独立主题新建后同步登记入口；移改前查全仓链接，导入资料保留来源，生成文档通过脚本更新。
7. **按读者要做的决定取舍内容。** `README.md` 和 `README.en.md` 帮读者判断机型是否适用、功能能否满足需求、需要哪些准备、有哪些风险。`docs/user-guide.md` 指导安装、使用、升级与恢复。逐句检查。删掉这句话，读者会做错哪项判断、漏掉哪步操作或忽略哪种风险？答不出来就删掉或不写。
   - 先用 Issue 和测试记录核实功能与限制，再决定哪些结论对读者有用。个别用户的经历、测试机数量或容量、单次读数、排查过程和修复经过留在原记录中。即使有链接或精确数字，也不写进面向用户的说明。删除个案时，不换另一个个案，也不改写成笼统的成功率或普遍兼容承诺。
   - 只有差异会改变操作或结果时，才按机型、容量或版本区分。写清适用条件、要做什么、何时停止和如何恢复。保留会影响空间分配、设备选择、数据安全的数字和执行命令所需的路径。安全提醒放在相关操作之前。
   - 支持表按子系统概述实际能力和安全边界，不罗列显而易见的硬件限制、冷门未支持项、第三方应用或游戏名。内部守护进程、sysctl 字段、实现路径和提交统计留在专题文档。已有操作手册或升级表时，写清选择条件并链接到对应章节，避免重复维护多套步骤。
   - 提交前对照中英文 README 和体验说明，逐项核对适用机型、功能限制、操作前提和风险提示。删除内容时同步检查另一种语言、摘要、表格、常见问题和链接，同一意思的其他说法也要删干净。
8. **支持状态表按领域拆表、左列只放模块名。** 状态条目增多时按领域拆分为多个小表（如系统与安全、显示与交互、网络与外设、媒体与电源）；左列只放纯粹的硬件或子系统名称（如 `NFC`、`蓝牙`、`卫星定位`），无关模块分列独立行，具体用途与边界写在右列说明中。
9. **门面措辞干脆、去掉无谓保留并及时保鲜。** AI 助手引导直接面向读者表述，不加试探性铺垫。代码逻辑与基础校验完备的功能默认按已完成支持呈现，不堆砌「尚未实测」「未测试」「待更多测试」「待实测」「待验证」等保留口径；README、使用说明和开发手册只陈述当前能力与真实硬件边界，不写「某版本之后合入」「后续计划」「仍在开发中」「仍在修复中」「持续跟进」等临时进展，版本增量统一记录在 `CHANGELOG.md`，路线与待办放 `docs/backlog/` 与 `docs/plan/`。问题修复后同步保鲜门面文档、已知问题与进度待办，已修条目从「已知问题」中直接彻底删除，不留「X 已修复」式残留说明。
10. **提交前运行文档检查。** 运行 `python3 tools/check-docs.py` 检查三仓链接、锚点与可达性，及顶层二级标题编号、硬换行与长段落（范围见[文档入口](docs/README.md#11-放置与检查)）；改动启动参数来源后另运行 `python3 tools/bootargs.py --check`。事实、适用范围与隐私仍须人工审阅。

## 2. 代码行数约定

代码类文件（C／Python／Shell 等）单文件控制在 **1200 行以内**，按层或职责拆分，私有声明放入 `*_private.h` 等内部头。结构上确实无法拆分的（如生成表、单入口状态机）须在文件头说明理由，禁止压行凑数。存量超标文件不强制回溯，新增文件及本次改动后净增长越线的文件必须遵守。

## 3. 隐私信息提交约束

适用于顶层仓库、两个代码子模块及 PR、Issue、Git LFS 与发布附件。

- **禁止提交个人与环境信息**：不得出现本机用户目录、项目目录、挂载盘或 NAS 绝对路径，设备序列号、IMEI／IMSI／ICCID、Android ID、MAC 地址、实际内网地址、主机名、Wi-Fi 名称，及私有会话标识、链接或个人资料；仓库内使用相对路径与 `ANDROID_SERIAL`、`BACKUP_DIR` 等参数（固定系统路径、设备节点、公开上游 URL、许可证及已授权 Git 署名除外）。
- **禁止提交凭据**：不得提交密码、API 密钥、访问令牌、私钥、Cookie、认证请求头、设备 token 或带凭据 URL；示例用占位符，真实值走环境变量或未跟踪本地配置。
- **原始材料本地留存与脱敏**：原始日志、截图、分区备份、转储与会话导出保存在 Git 忽略目录；需要提交的摘录或图片须先脱敏，并检查文件名、文字、EXIF 元数据、压缩包及二进制可读字符串。
- **提交前核查与泄露处置**：提交前审阅各仓暂存差异、新增文件与提交说明，推送前检查待推范围（注意 `.gitignore` 不管已跟踪文件）。发现已提交或已发布内容泄露时，立即停止发布并报告影响范围，按用户授权清理并复验；处理边界见[隐私检查记录](docs/analysis/2026-10-23-open-source-readiness.md)。

## 4. 提交频率与提交信息约定

三仓通用：提交必须对应可复核的阶段成果，同一阶段的代码、验证结果、文档与子模块指针合并提交。

- **累积成批、拒绝碎提交**：连续排查、实现与复测均在本地工作树累积，禁止因零散进展、单轮读数、状态摘要或少量待办改动单独提交；文件数、耗时或单次会话结束均不能单独构成提交理由，短时间同类小提交须在推送前合并。
- **量化下限与钩子校验**：单次提交通常应含 5 个以上文件且有效增删不少于 60 行（不含子模块指针），禁止微改多份文档凑数。三仓通过 `tools/git-hooks/pre-commit` 校验（新克隆执行 `sh tools/git-hooks/install.sh`）；仅单行紧急修复或发版收尾可用 `NO_CHECK=1 git commit` 或 `--no-verify`。
- **英文提交信息格式**：标题 `<area>: <summary>`（`area` 为小写子系统名，`summary` 祈使小写无句号，整行 ≤72 字符、尽量 ≤50 字符）；空一行后正文每行 ≤72 字符，先写原因与关键数据再写改动，不逐文件复述 diff；末尾写 `Tested:`（或 `Not tested:` 及原因）与 `Refs:`，更新子模块时写明目标短哈希与标题；不写工具署名或 `Co-authored-by`，遵守 §3 隐私约束。

```text
power: restore 2500/3000 mA limits for SDP ports

Bump hackios-xnu-kernel to d86250f9. With Xiaomi's MCA table an SDP
port got a 500 mA input limit; on Mac USB-A input was 494 mA and the
battery discharged at -261 mA. Restore 2500 mA input / 3000 mA charge.

Tested: 40 host tests pass; device (sdp1) input 2.29 A, battery +1.6..1.9 A.
Refs: P8
```

## 5. 真机无人值守约束

真机命令与完整 SOP 见[真机调试手册](docs/plan/device-test-playbook.md)与[真机轮运行规则](docs/plan/k90auto-run-protocol.md)；下列安全红线必须严格执行：

- **开轮前自动收敛至驻留 loader**：运行中 iOS 先 `oem stop` 等内核静默再 `reboot` 并 `oem recovery` 锁空闲态，对侧 Android 槽位经 `recover-loader.py` 切回；退回后须满足 `result: idle`、`product: xnuloader` 与常驻区为空三项硬校验，软件恢复失败则记录现场并报告用户。
- **序列号为空视同未枚举**：`adb devices` 序列号为空时除轮询外不发任何命令，必须原样读出序列号。
- **设备枚举先核对通道**：`adb` 只覆盖 Android，`fastboot` 只覆盖 LK 与驻留 loader；运行中的 HackiOS 通过苹果原生 USB（usbmuxd）枚举，`adb devices`／`fastboot devices` 为空不能判定离线。先查 Finder、`ioreg`、`/var/run/usbmuxd` 与 `tools/k90auto/usbmux.py` 的 K90M `OP_INFO`，详见[真机调试手册](docs/plan/device-test-playbook.md)。
- **单轮完成默认留在 iOS 运行态**：复用同一次开机依次执行多项测试，单项完成清理对应测试进程，整轮验收后留在桌面供观察；换载荷、开下轮或恢复故障时再执行退回 loader 与三项硬校验。
- **运行态稳定性巡检与整屏闪烁紧急停**：留机前核查三项（系统进程反复重启、GPU `submissions closed`／`AnnibaleGPU client refused`、整屏亮暗交替），`cycle.py` 与 `--hold` 收尾检查 `render-report.txt` 的 restart 与 gpu 段。遇整屏闪烁立即单次 `oem screenshot` 与 `oem log` 取证，随即经 `recover-loader.py` 退回 loader 停闪。
- **高耗能状态限时保持**：相机传感器、高亮度与 GPU 满载仅在测试动作期间保持，单项完成即退出应用并恢复常规亮度，连续轮次间隙回桌面待机。
- **声音与振动边界**：日常快门与系统提示音照常；主动播放可能扰人的测试音、音乐或专项振动测试前，须说明时长与音量／强度并征得同意；测试音从低电平起（如 `sound_test level 0.05`），能用采样或日志判读的优先静默方式。
- **HackiOS 槽位重试预算与 GPT GUID 相位**：开轮前检查 HackiOS 所在槽位的 `slot-retry-count:<slot>`（低于 3 先执行 `set_active <slot>`）；切槽确保 LUN 4 与 LUN 0 活动槽持有各自 `PartitionTypeGUID`（非活动槽为 `77036cd4-...`），防止 LK `ValidateSlotGuids` 失败。
- **连续诊断上限与单变量合并探针**：每批最多 3 轮，随后停下复盘并换测法或换变量；每轮只改一个变量，相关观测点合并进同一份库取完。仅在需人工按键或用户授权时停下等待。
- **单一设备归属与 USB 命令长度红线**：仅 `device` 成员执行真机命令（lead 仅枚举与只读查询，其余角色不碰 `fastboot`／`adb`），命令一律带序列号。`oem "sh ..."` 正文不得超过 119 字节（优先用 `tools/k90auto/rsh.py`），严禁发送超 511 字节的 Fastboot 命令以免触发 DWC3 `CompleteError` 导致 `usb_out_lost = 1` 端点隔离，见 [USB 恢复经验 §6.6](docs/analysis/2026-10-25-usb-recovery-lessons.md#66-oem-sh-超长命令导致-usb_ep_out-端点永久隔离与五指退回问题)。
- **设备离线转入静态分析与离线编译**：设备离线或待人工复位时不空等，立即通过 §7 反汇编工具与源码分析推进根因修复、宿主回归及编译打包验证（`xnu26/build-macos.sh`、`userland/build.sh`、`tools/k90auto/package.py`），改动留在工作树按 §4 合并提交。

## 6. 根因定位与原生对齐约定

- **先核查全仓背景**：修复、派工或复测前按 §8 定向核查三仓计划、历史反馈、RCA、待办、上游对照与源码测试；重开已定因问题时列出冲突新观测。
- **研究过程及时记录**：排查确认的观测、实验矩阵、否定结果与根因变化实时写入所属专题文档，未定结论标注待验证并引用本地原始记录路径。
- **体验与性能问题按验收结论关闭**：在[问题清单](docs/backlog/experience-and-performance.md)沿用或新增专题编号；同根因共用编号并保留各自验收条件；仅在根因完整修复并通过原场景与回归、或有经验证约束证明不可修时关闭。
- **功能默认开启**：发布与日常载荷默认启用已完成、可日常使用的功能；改开关时核对内核默认值、发布与本地合成入口、日常真机入口、用户态依赖及实际 cmdline。诊断、自检与未完成路径保持显式选择。
- **GitHub Issue 及时收口**：问题修复并合入主干后及时在对应 Issue 回复提交哈希并关闭；长期无反馈者补充信息的 `needs-info`／`needs-manual-test` Issue 及时清理关闭，避免积压。
- **面向用户的控制与配置工具随固件自动内置安装**：控制与配置类内置应用（如「K90 控制」`AnnibaleControl.app`）随固件根盘内置并在首次开机自动安装、随新版本固件自动更新，同时尊重用户在同版本下的手动卸载选择；应用包构建与测试必须校验图标声明（`CFBundleIcons`）与图标资源一致性，避免主屏空白图标。
- **严禁表象绕过与硬编码掩盖**：遇功能异常、权限循环、渲染错误、图标空白、守护进程退出、主线程卡死或文件失败，必须用反汇编／反编译（见 §7）与源码查明 iOS 原生底层契约（VFS、IOKit、BSD／Mach、launchd／XPC、Bundle／字体、GPU IR），在内核、驱动或构建层补齐；禁止用方法交换改 UI 背景色或伪造授权返回值、禁止渲染管线编译失败回退纯色掩盖错误、禁止单应用环境变量硬编码绕过容器初始化、禁止用户态轮询打包代替块设备直写。
- **存储分区与设备节点对齐 iPhone 拓扑**：双系统使用 UFS LUN 0 独立分区 `darwin`（只读 APFS 系统卷与 Cryptex）、`darwin_var`（可写 APFS Data 卷，旧 `ANNFS001` 已移除）与 `darwin_nvram`（32 MiB NVRAM 与 panic 日志）；内核与 `devfs` 对齐 `disk0 -> disk1 (disk1s1/s2/s3)`，`statfs` 统一报 `"apfs"`。详见[双系统部署手册](docs/plan/dual-boot-setup.md)、[持久化 NVRAM](docs/analysis/2026-11-16-persistent-nvram.md)与[架构总览](docs/plan/architecture.md)。
- **主 Agent 过程与产物审查**：提交或采信子任务结论前，主 Agent 亲自核查 `git diff`、构建树同步状态、编译日志与真机原始日志／截图，排查空壳实现、契约遗漏、锁与中断上下文错误、无关改动混入及返回码 0 但内核报错等偏差；批次内已审查改动可继续留在工作树参与下轮打包。子 Agent 模型分档见[排查与协作手册 §8](docs/plan/debugging-and-collaboration.md#8-与用户和其他会话协作)。

## 7. 任务路由与操作入口

| 场景 | 权威入口 | 关键注意点 |
|---|---|---|
| 协作、排障、合入检查与批次清理 | [排查与协作手册](docs/plan/debugging-and-collaboration.md) | 接手核对源码、产物与实测时间；含模型分档、合入前主机测试与[批次产物清理](docs/plan/debugging-and-collaboration.md#11-批次与本地产物清理)（收尾运行 `python3 tools/check-batch-clean.py`） |
| 项目进度、待办与专题目录 | [docs/README.md](docs/README.md) · [进度表](docs/plan/2026-10-23-tracking.md) · [待办目录](docs/backlog/README.md) | 上游参考见[近期对照](docs/analysis/2026-11-12-upstream-review.md)，经验整理用[经验整理 Prompt](docs/plan/experience-review-prompt.md) |
| 源码构建、内核日志与发版 | [开发指南](docs/development.md) · [Release 执行清单](docs/plan/release-checklist.md) | XNU 26 构建（`xnu26/build-macos.sh`，通过 `RC_NONARCH_CFLAGS` 屏蔽保留标识符告警）必须将 stdout／stderr 全量重定向到磁盘日志防管道反压；UEFI／loader 见 [UEFI 构建说明](docs/analysis/annibale-uefi-build.md)（源码 `hackios-mu-silicium-redmi-k90-annibale` `k90-port`） |
| 真机操作、槽位与故障恢复 | [真机调试手册](docs/plan/device-test-playbook.md) · [引导目标切换 SOP](docs/plan/device-boot-target-sop.md) | USB 异常见 [USB 恢复经验](docs/analysis/2026-10-25-usb-recovery-lessons.md)；`xnuloader` 槽位判据见 `slot_choice.h`；LK `fastboot boot` 只能启动完整 loader 镜像；读硬件调试节点前核对寄存器副作用 |
| 双系统分区、系统卷与备份 | [双系统部署手册](docs/plan/dual-boot-setup.md) · [根文件系统](docs/analysis/rootfs-strategy.md) · [分区备份与恢复](docs/backup/README.md) | 用户安装见[体验说明](docs/user-guide.md)；`annibale-backup/` 勿删；Android 界面异常见[系统界面修复记录](docs/analysis/2026-10-23-android-systemui-recovery.md) |
| iOS 26 反汇编与反编译 | `hackios-xnu-kernel/tools/dsc/dsc.py` · `idalib-mcp` | 共享缓存虚表与用法见 [QuartzCore 静态分析](docs/analysis/2026-10-29-quartzcore-vtable-26.md)；伪代码与交叉引用经 `idalib-mcp`（大文件 `idb_open` 设 `run_auto_analysis: false`，`idb_close` 设 `save: false`） |

## 8. 检索与大目录访问禁令

- **严禁扫描大目录、产物目录与 `docs/` 整目录**：严禁对工作区根目录 `.`、`docs/` 整目录（含 55 GB 实测留证）、`out/`、`docs/progress/evidence/`、`docs/analysis/local/`、`hackios-xnu-kernel/out/`、`hackios-xnu-kernel/xnu-src/`、`hackios-xnu-kernel/BUILD/`、`hackios-xnu-userland/out/`、`hackios-xnu-userland/build/`、`annibale-backup/` 执行任何递归 `grep`/`rg` 或宽泛通配正则（如 `.`、`.*`、`^`、`\S`）；检索已跟踪文档或源码一律使用 `git grep`，或仅对排除 `evidence/` 与 `local/` 后的具体子目录与文件点名检索。
- **单文件读取与大文件边界**：检索日志或文本必须点名具体文件路径，先确认单文件体积，再用 `rg -F --max-count`、Python 流式按行读取或 `sed`／`head`／`tail` 提取；对超过 50 MB 的二进制或镜像文件只用 `strings` 管道或流式 `bytes.find`，严禁把整文件读入内存。
- **二进制与 DSC 解析脚本内存护栏**：编写临时 Python 脚本解析 `dyld_shared_cache`、Mach-O 或二进制结构体时，循环计数必须做上限校验（`assert 0 <= cnt <= 65536`），解引用 ObjC 指针前必须剥离 tagged-pointer 位（`& ~1`／`& ~7`），并严禁将无界列表或整段反汇编直接 `print()` 到 stdout。
- **子代理强制继承**：主 Agent 派发任何子代理或并行任务时，必须在任务说明中明确附带本节禁令，禁止子代理自行调用内置 `grep` 或递归扫描上述目录。
