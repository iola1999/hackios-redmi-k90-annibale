# S12 天气预报加载与桌面组件刷新技术设计

2026-12-21 复核并完成第一项修复。适用 K90、XNU 12377、原版 iOS 26.6.2（23G90，iPhone18,3，arm64e）。[系统待办](../backlog/system.md) · [静态分析与原始日志索引](../analysis/2026-12-01-rca-s12-weather-fairplay.md) · [真机基线](../progress/2026-12-21-s12-weather-device-baseline.md)

## 1. 实施决定

**2026-12-21 已完成 `input26-service` 的 HID 属性所有权修复并通过真机复测；2026-12-25 完成天气进程内 20 字节 `SHA-1` 摘要转发启动卷内置 `sapd`（`MESCAL=1` 默认开启），真机验证主屏天气小组件冷启动显示、搜新城市即时返回及空缓存首次联网自动拉取 Apple 资产全部通过（见 §11）。** 旧转发草案（未构建验证的 Swift async 符号 dyld interpose）作废。受 12-25 立项更新的旧表述与仍成立的旧约束逐条见 §11.1，正文中被推翻的 §1 表、§10.3 第 1 项、§9、§2.1 已就地改正。本文保留原文件路径，供已有链接继续使用。

| 交付目标 | 当前判断 | 下一项有判别力的检查 |
|---|---|---|
| 点选城市后尽快显示真实预报 | 2026-12-25 `mescal3` 轮接入 `SHA-1` + `sapd` 签名后，`/v3/token` 与 17 个实时预报请求全部 `HTTP 200`，无需回退 CloudKit；真机交互搜新城市立即返回结果 | 日常运行中继续观察弱网下的超时回退 |
| 组件从无缓存状态获得预报 | 定位问题已修复。2026-12-25 `mescal3` 轮冷启动未开主程序即收到 `/v3/token` `HTTP 200` 与实时预报，桌面组件直接显示有效温度与天气现象；`mescal4` 轮清空资产后首次连 Wi-Fi 47.7 秒自动拉取校验 4 个 `CoreFP` 文件并建立 SAP 会话 | 已设为默认开启（`MESCAL=1`） |
| 主程序已有预报后，组件可复用有效数据 | `mescal3` 轮实时响应已将 `currentWeather`、24 条 `hourlyForecast`、10 条 `dailyForecast`、`airQuality`、`weatherAlerts`、`weatherChange` 及 `nextHourForecast` 的显式 unavailable 标记写入共享缓存，组件后续缓存读取全部命中 | 按 §7 复核跨实例与到期后的刷新行为 |
| 到期后组件更新 | 普通错误路径申请约五分钟后的刷新。是否按期得到执行未知 | 关联旧时间线、下一次扩展调用、有效条目和桌面显示 |
| 后台下载能交付给 `weatherd` | 宿主打包和普通测试应用已分别验证 | 单独核对 `weatherd` 自己提交的任务，见 §8 |

实施以保留原版进程、系统权限、时间线和数据来源为前提。签名经立项由 `sapd` 转发提供（§11）；若 `sapd` 签名仍被服务端拒，保留原生失败结果并登记依赖，不添加伪造步骤。即使缓存复用成功，首次取数与内容更新仍须独立通过。

## 2. 旧设计中的问题

| 原判断 | 复核后的处理 |
|---|---|
| 看见方法名即可确定调用方式 | 字符串只能确定名称。导出表只能确定目标存在。异步任务、协议调用、进程归属要分别核对。删除以某种方法必然命中为前提的实现顺序 |
| 三个进程必须各命中一次 | `Weather` 和 `WeatherWidget` 各有独立失败记录。认证服务同轮出现，缺少同一请求关联。跨进程只凭时间相近时不归因 |
| 提前返回本地错误可以跳过 4.20 秒 | 原日志已经出现快速失败后继续等待的情况。竞速判断、重试判断和 CloudKit 决策分属不同位置，见 [RCA §19](../analysis/2026-12-01-rca-s12-weather-fairplay.md#19-请求竞速退避和超时) |
| 出错后自然能回退 | `WeatherKit` 对请求错误、授权错误、断网和取消有明确拒绝回退的分支。批 27 走的是未知错误分支 |
| 组件缺权限足以定因 | 原生扩展没有同一 CloudKit 容器声明。该轮直接看到的是请求失败和缓存结果不可用，未看到同一操作被 CloudKit 拒绝 |
| 7.28 秒是首帧，优化后必定低于 3 秒 | 旧终点对应图形缓冲区导入。保留应用自报加载和独立录屏数据，去掉无同口径对照的性能承诺 |
| 启动服务、看到就绪或收到本机成功响应即可验收 | 这些状态都不能证明原生预报成功。验收以可关联的预报来源、有效期、时间线和画面为准 |

### 2.1 本机服务的工程审查

本机服务只有独立实验记录。`k36` 的 4.262 秒来自另一轮的会话建立，未参与批 27。宿主读数不能推算 K90 上的请求耗时。[历史范围](../analysis/2026-12-01-rca-s12-weather-fairplay.md#17-本机-sapd-签名服务)

- [现有服务](../../hackios-xnu-userland/userland/src/sapd/main.go) 的 `main()` 只注册一个 POST 路由。草案所列两个 GET 健康检查没有实现。先查就绪再请求也无法保证两次操作之间状态不变。
- `current()` 在互斥区内建立会话，使用独立的两分钟上下文。它不继承客户端的取消信号。等待锁、重新建立和排队时间均不能用这个超时推导端到端上限。`warm()` 失败时自行退避，从五秒起逐次加倍，最多一分钟，首次成功后退出。
- ipatool v2.7.0 的 `sap.Signer` 在 `Sign` 和 `Close` 内使用同一互斥量，关闭会等待在途签名完成，现有调用不会产生对象并发破坏。服务层关闭旧 signer 时，排队请求可能收到 closed 错误并触发一次重建；并发路径需要验证重试计数。单独维护就绪布尔值仍会引入陈旧状态。
- 回环地址只限制网络范围，不能证明本机请求方身份。草案缺少调用方授权，且没有说明为何需要高权限常驻。服务会返回原始错误，日志也可能包含本机路径。发布配置在 §11 接入前保持现状，接入由用户确认例外后进行，接入前须按 §11.4 收紧日志脱敏。

### 2.2 构建与恢复约束

| 核对位置 | 实际行为与设计影响 |
|---|---|
| [用户态构建](../../hackios-xnu-userland/userland/build.sh)、[编译目标](../../hackios-xnu-userland/userland/compile_targets.py) | `verify_arm64e_arch` 检查对象目录顶层的动态 Mach-O。`build.sh` 另有库复制清单和 AIR 架构检查。不能据此断言系统卷所有独立程序都经过这一检查 |
| [日常打包](../../tools/k90auto/package.py) | 日常打包从基线复制后重新生成配置与作业缓存。先核对实际 `BASE`、`SRC_ROOT`、额外作业、按需作业及最终镜像。单改基线目录不足以证明产物变化 |
| [系统卷布局](../development.md)、[启动卷](../../hackios-xnu-userland/userland/src/boot/stage0.c) | 原版三个镜像与合成 `system26.apfs` 是两种输入。构建系统卷的分支可能被跳过。现有镜像总大小无法证明可用空间。`/annibale` 按只读挂载，运行期间编辑其配置文件不能用于恢复 |
| [发布检查](../../tools/release/build-release.py) | 只读审查未找到旧草案的 `MESCAL` 和 `SAPD_DIR` 生产入口。环境变量、源目录存在、库可编译均不足以证明实际装载。发布不能依赖本地私有资产或未经验证的开机作业 |

## 3. 离线复核步骤

在工作区根目录使用 macOS、Xcode 命令行工具、Python 3 与本仓 `dsc.py` 的 Capstone 环境执行。下面的命令只读取本地输入，宿主打包测试使用自清理的临时目录。缺少历史文件时记录缺项，保留其余独立检查的结果。

### 3.1 固定输入

```sh
export PYTHONDONTWRITEBYTECODE=1
system_root=hackios-xnu-userland/ios26/rootfs
weather_bundle="$system_root/private/var/staged_system_apps/Weather.app"
widget_bundle="$weather_bundle/PlugIns/WeatherWidget.appex"
cache_tool=hackios-xnu-kernel/tools/dsc/dsc.py
packed=hackios-xnu-kernel/out/ios26-resume/bbmetal-device
apfs_tool=hackios-xnu-userland/tools/apfs/apfs.py
rounds=docs/progress/evidence/k90auto
app_log="$rounds/kernel-12377-b27-b5r83/weather-search-oslog-b5r83.log"
widget_log="$rounds/kernel-12377-b28r3-s1d/run/returned.log"
git rev-parse HEAD
git -C hackios-xnu-kernel rev-parse HEAD
git -C hackios-xnu-userland rev-parse HEAD
python3 "$cache_tool" info
plutil -extract ProductBuildVersion raw "$system_root/System/Library/CoreServices/SystemVersion.plist"
ls -lh "$weather_bundle/Weather" "$widget_bundle/WeatherWidget" "$app_log" "$widget_log" "$packed/root.apfs" "$packed/manifest.json"
shasum -a 256 "$app_log" "$widget_log" "$widget_bundle/WeatherWidget"
```

本次使用共享缓存 UUID `46e741b70e753f19a3080464f4140b00`。历史文件哈希见 [RCA §8](../analysis/2026-12-01-rca-s12-weather-fairplay.md#8-轮次与产物)。版本、UUID 或扩展哈希变化时，按导出符号和日志字符串重新定位。行号仅适用于对应日志。

### 3.2 核对进程、权限与缓存查询

```sh
for bundle in "$weather_bundle" "$widget_bundle"
do
    executable=$(plutil -extract CFBundleExecutable raw "$bundle/Info.plist")
    plutil -extract CFBundleIdentifier raw "$bundle/Info.plist"
    plutil -extract CFBundleVersion raw "$bundle/Info.plist"
    otool -L "$bundle/$executable" | rg -F --max-count 10 'Weather'
    codesign -d --entitlements :- "$bundle/$executable" 2>/dev/null | plutil -p - | rg -F --max-count 12 -e 'group.com.apple.weather' -e 'storage.Weather' -e 'icloud-services' -e 'icloud-container-identifiers' -e 'com.apple.weather.fallback' -e 'network.client'
done
otool -tvV "$widget_bundle/WeatherWidget" | rg -F --max-count 15 -e '5 min to next refresh' -e 'Returning policy: .never' -e 'Cache retrieval attempt' -e 'NO cached weather data' -e 'Timeline: failed to fetch or interpolate'
dyld_info -fixups "$widget_bundle/WeatherWidget" | xcrun swift-demangle --simplified | rg -F --max-count 15 -e 'TimelineReloadPolicy' -e 'Calendar.Component.minute' -e 'Calendar.date(byAdding' -e 'WeatherService.cachedWeather' -e 'WeatherQuery' | cut -c1-180
```

按 [RCA §20](../analysis/2026-12-01-rca-s12-weather-fairplay.md#20-主程序回退与组件缓存) 比较权限、查询参数和时间线。确认输入来自 `staged_system_apps`。若命令上游失败、输出只有占位资源或类型名缺失，记为无法核实。裁剪后的输出只用来定位，不能凭一行缺失判定权限不存在。

### 3.3 复核网络配置和回退分支

```sh
python3 "$cache_tool" exports WeatherCore --filter 'networkD0' | xcrun swift-demangle --simplified
python3 "$cache_tool" exports WeatherDaemon --filter WDSClientConfiguration | xcrun swift-demangle --simplified
python3 "$cache_tool" disasm 0x1cc37e290 --count 119
python3 "$cache_tool" disasm 0x1cc37e504 --count 90
python3 "$cache_tool" refs WeatherDaemon 0x1b866bd10 0x1b866bd90 0x1b866bdf0 0x1b866be60 --mode data
python3 "$cache_tool" refs WeatherKit 0x242108370 0x2421083c0 0x242108400 0x242108450 0x2421084a0 --mode data
```

先查名称匹配与通用配置，再核对两组时长转换。最后把四条 WDS 日志和五条回退日志的引用位置与 RCA 对照。`--filter` 按字面子串筛选。`refs --mode call` 只查直接 `bl`，不覆盖尾跳、跨映像跳板和间接调用。`macho.function_starts` 使用符号表地址，不能据稀疏的相邻符号给整段指令命名。

### 3.4 只读复算历史事件

```sh
rg -a -n -o -F --max-count 40 -e 'Starting request:' -e 'Ignoring error found during request racing' -e 'Short circuiting request race' -e 'Retrying: false' -e 'Delaying request' -e 'Should fetch weather data from CloudKit because of an unknown error' -e 'CKFetchRecordsOperation' -e 'User witnessed 6.579906s' "$app_log"
rg -a -n -o -F --max-count 40 -e 'CoreLocation fetch was successful' -e 'Starting request:' -e 'Retrying: false' -e 'trying old cached data first' -e 'About to fetch cached weather data' -e 'noWeatherData' -e 'Returning error timeline' "$widget_log"
```

这些命令只输出命中的固定文本及行号。第一份样本预期两次启动、两次等待、一次放弃重试、一次未知错误回退和同一 CloudKit 操作的开始与结束。第二份样本预期一次启动、一次放弃重试、19 次缓存读取、两次提到 `noWeatherData` 和一次错误时间线返回。多次出现错误名称只计一次失败。新样本先按 §5 分组，再核对事件。

## 4. 从原版作业核对到辅助盘

### 4.1 现有打包路径

1. [mkjobs.py](../../hackios-xnu-userland/userland/mkjobs.py) 的按需作业分支先保留 `com.apple.xpc.activity`。对 `com.apple.weatherd` 另保留 `com.apple.nsurlsessiond-events`，随后移除通用启动触发项，再放回保留的事件。
2. [package.py](../../tools/k90auto/package.py) 的 `add_extra_jobs` 处理 `chronod`。当前 `LATE_JOBS` 设置 `StartInterval=120`、`RunAtLoad=false`。该值控制作业启动，不能用来计算天气刷新周期或首次实际启动时刻。
3. `REST` 启用时，`add_rest_jobs` 合并剩余作业。已存在路径、同名作业或服务冲突都可能使候选被跳过。核对最终 plist 和 `xpc/launchd.plist`，不能只看 `rest-jobs`。已有作业也可能由基线提供。
4. [stage0.c](../../hackios-xnu-userland/userland/src/boot/stage0.c) 挂载只读辅助盘，并按条件绑定作业目录和缓存。宿主回读能核对打包内容，运行时实际挂载和事件交付另验。

### 4.2 在宿主复核

继续使用 §3.1 的 shell 变量。测试会在临时目录生成样本，不会启动设备或天气服务。若正在重打包，先等当前打包结束。读取前后复算哈希，发生变化时整组结果作废。

```sh
python3 tools/k90auto/tests/test-package-weatherd-urlsession.py
python3 tools/k90auto/tests/test-package-weatherd-urlsession.py --ios-rootfs "$system_root"
shasum -a 256 "$packed/root.apfs"
plutil -extract root_sha256 raw "$packed/manifest.json"
python3 "$apfs_tool" cat "$packed/root.apfs" /xpc/launchd.plist | cmp - "$packed/root/xpc/launchd.plist"
for label in com.apple.weatherd com.apple.chronod com.apple.nsurlsessiond com.apple.dasd com.apple.contextstored com.apple.biomed
do
    python3 "$apfs_tool" cat "$packed/root.apfs" "/LaunchDaemons/$label.plist" | cmp - "$packed/root/LaunchDaemons/$label.plist"
done
python3 "$apfs_tool" cat "$packed/root.apfs" /LaunchDaemons/com.apple.weatherd.plist | plutil -extract LaunchEvents xml1 -o - -
shasum -a 256 "$packed/root.apfs"
```

`cmp` 成功只说明镜像和目录中的对应文件逐字节一致。还要按下表比较解析后的字典。键名含点号，路径键包含斜杠。按完整字符串查字典，逐层访问，不能用点号直接拼成 `plutil` 键路径。

| 输入 | 比较方式 | 失败处理 |
|---|---|---|
| `manifest.json`、`root.apfs` | `root_sha256`、`root_bytes` 与镜像一致，记录 `rest` 和 `jobs_dropped` | 不一致时停止分析该产物，不能与另一批次的源码合并判断 |
| `xpc/launchd.plist` 的 `LaunchDaemons` | 每个目标 `Label` 唯一，键为原始系统作业路径。对应值逐键等于镜像中单独的 plist | 查 `add_extra_jobs`、`add_rest_jobs` 及后续配置覆盖的顺序 |
| 原版与产物 `weatherd` | 分别比较 `MachServices`、`LaunchEvents`。应保留原版 `LaunchOnDemand.ClientIdentifier = com.apple.weatherd` 和原有 XPC 活动 | 原版有而中间作业缺失，检查 `mkjobs.py`。中间作业正确而最终缺失，检查作业去重、基线和缓存合并 |
| `chronod`、`dasd`、`contextstored`、`biomed`、`nsurlsessiond` | 作业、缓存、可执行文件来源均可定位。`chronod` 按 §4.1 核对，其余作业保持各自启动条件 | 缺失时先查实际包和系统卷。仅当调度请求确实依赖缺失服务时才改对应作业 |

本次复核的两个本地镜像 SHA-256 前缀分别为 `dc89ae3046f1`、`c613be52b1fa`，均为 37,089,280 字节，`rest=true`，缓存均有 563 项。两份镜像内上述六项作业各一份，独立文件、打包目录与缓存一致。原版 `weatherd` 的两组事件和 Mach 服务均保留。本次没有将这些产物与历史开机样本绑定。

现有[打包测试](../../tools/k90auto/tests/test-package-weatherd-urlsession.py)在隔离目录验证作业生成和缓存合并。它使用模拟 APFS 模块。镜像回读是独立检查。本次两种输入均通过，暂时没有依据修改作业声明。

## 5. 记录格式和关联规则

以下是结果文件规格，供复核已有记录或后续实现离线分析工具使用。运行时没有新增接口。每次动作占一行，保存到既有轮次的 `RESULTS.md`。若已有同类结构化结果，直接补字段。日志和录屏只保留在本地。

| 字段 | 类型和取值 | 填写规则 |
|---|---|---|
| `sample`、`action` | 轮次内编号、`suggest / preview / reopen / timeline / background` | 一次用户动作或一次扩展调用独立编号。主程序与组件分行 |
| `build`、`image`、`process` | 系统构建号、镜像摘要、进程名 | 历史样本无法确认载荷时用 `unknown`。记录网络类型、冷启动或复用、固定或当前位置 |
| `cache`、`source` | `hit / miss / stale / error / unknown`，`wds / cloudkit / cache / none / unknown` | 分开记读取结果和最终来源。请求已发出但未取得结果时不填成功来源 |
| `attempts`、`race_waits`、`retry` | 非负整数或空值，`yes / no / unknown` | 统计同组启动和等待记录。普通重试只取明确决定，缺记录填 `unknown` |
| `stage`、`result` | `location / cache / request / fallback / provider / render / delivery`，`success / failure / unknown` | 记录最后可确认阶段。另保留脱敏错误域、错误码、首尾行号与截断标志 |
| `time_kind`、`duration_ms` | `reported / bracket / frame / unknown`，毫秒数或空值 | 区间用 `lower_ms` 与 `upper_ms` 两列，点值留空。记录帧号、缺帧和时钟来源 |
| `policy`、`next_invocation` | `after / atEnd / never / unknown`，下次调用相对耗时或空值 | 策略、实际再入和用户界面更新分别记录。只有建议日期时不填实际时间 |

处理顺序如下。

1. 流式读取并保留原行号，按轮次、动作、进程实例分组。重复快照先按共同片段去重。出现 `line limit reached`、进程重启、关键时间倒序或日志缺段时标注不完整。缺失信息不可记为零。
2. 进程内用启动标识合并 `Starting request` 和 `Attempting request`，用父标识合并竞速和普通重试。对独立的本地错误按阶段匹配。只有单一候选时才作时序关联。存在多个候选就保留未知，不能用最近一条错误强行归属。
3. CloudKit 按操作标识配对并核对容器与天气结果。上传、新闻和遥测另计。相同位置的判断只在本地做，输出只保留是否匹配。标识映射仅在内存中使用，结果中使用轮次内顺序号。
4. 诊断以原有隐私遮蔽为前提。[诊断选项](../../tools/k90auto/package_diagnostics.py)中的 `OSLOG_MASK_PRIVATE=1` 保留系统遮蔽。公开字段也可能带位置，导出只允许上表的摘要。省略坐标、地点、原始请求标识、路径、请求头和正文。

### 5.1 离线分析工具的实现规格

手动复核可直接按 §3、§4 执行。需要批量对照时，使用顶层 `tools/k90auto/weather-timing.py` 的以下离线接口，测试位于 `tools/k90auto/tests/test-weather-timing.py`。参考[相机计时工具](../../tools/k90auto/camera-preview-timing.py)的逐行解析与 JSON 输出，避免将相机和天气的事件定义混在一起。

| 输入 | 契约 |
|---|---|
| `--log FILE`、`--manifest FILE` | 指定同轮的一份日志和一份清单。拒绝目录。核对 `ramdisk.sha256` 与 `pack.root_sha256`。用流式摘要核对历史样本，保留载荷身份和缺项 |
| `--action`、`--lines FIRST-LAST` | 每次只分析一个动作，范围是从 1 开始、两端包含的物理行号。允许向前后各查一个相邻的内核时间标记，但不能跨重启。动作和进程不匹配时报告无样本 |
| `--frames FILE`、`--first-valid-frame N` | 两项一起给出。由已脱敏画面标注第一张含目标地点温度的帧号。检查帧号唯一、递增、时间不倒退、前帧存在和抬手事件唯一。无帧输入时仍可计算应用自报用时 |
| 标准输出 | 一条 JSON 记录，字段按 §5。补充 `schema=1`、`complete`、`missing` 和 `warnings`。缺数用 `null`。不复制原始日志或清单。诊断信息仅输出行号与固定原因 |
| 退出结果 | 拟定 0 表示解析完成，1 表示输入不一致或读取失败，2 表示参数错误。业务结果单看 `result`，材料不全时 `complete=false`。真实故障样本也能成功解析 |

解析器只保留当前动作的事件和前一条时间标记。新时间标记到达时给待定事件补齐右侧标记。文件结束仍没有右侧标记时保留事件顺序，相关时长留空。不可通过行数估算秒数。`timeline` 动作按普通时间线、配件时间线和快照分组，分别在返回条目或错误时间线处结束。

### 5.2 最小回归集合

使用合成的短日志和帧索引。每个测试只保留固定事件文本、相对时间和自造编号。旧轮次原始材料只在本地复算。

| 输入 | 预期结果 |
|---|---|
| 一次预报动作，两次启动和两条等待，父标识一致，普通重试为假，回退操作完成且天气可用 | `attempts=2`、`race_waits=2`、`retry=no`、`source=cloudkit`。缺少帧索引时首帧留空 |
| 上例中夹入上传失败和不同操作的完成记录 | 启动次数不变。仅匹配同一操作。删掉原完成记录后不得报告该操作耗时 |
| 一次启动，19 条缓存查询，两个含 `noWeatherData` 的记录，最后一条错误时间线 | 一次业务失败，缓存查询数 19。标注未取到可用结果。无法推断缓存物理为空 |
| 第三个窗口取得有效结果，随后返回有效条目 | 缓存查询数 3，保留缓存来源。缺少桌面画面时渲染未验证 |
| 同时出现两个无法消歧的父请求，或出现日志截断、实例重启 | `complete=false`，缺项列出歧义阶段。不把新的请求拼到旧请求上 |
| 抬手为 2,000,000 µs，录制起点为 1,500,000,000 ns，首个有效帧的相对时间为 800,000,000 ns | `kernel_s=2.3`，抬手到有效帧为 300 ms。仅提供 `tl: S` 或 `tl: v` 时首帧仍为空 |
| 清单摘要冲突、输入含坐标或私有路径 | 摘要冲突直接失败。隐私样本的标准输出和错误输出都不含原值 |

## 6. 主程序的执行与判定

### 6.1 定义时间点

| 指标 | 起止点 | 无效条件 |
|---|---|---|
| 城市联想 | 最后一个字符抬手到首次出现与完整输入匹配的候选 | 只有旧候选、输入未完成或使用不同起点。若按完整输入显示帧计时，单独列出 |
| 点选到首个有效预报 | 同一手指 `tl: p 3` 抬手到目标地点首次显示有效温度的帧 | 占位符、旧地点、只有背景或画面缺段。仅有图形事件时没有有效终点 |
| 应用加载 | 取 `User witnessed` 的秒数乘 1000 | 不从触摸或网络分段倒推 |
| 两路启动间隔 | 同组第二路启动减第一路启动 | 只有一路或不能归组，填未知 |
| 等待间隔 | 第二路启动减首条 `Ignoring error` | 与两路启动间隔重叠，不能求和 |
| 回退取数 | 同一 CloudKit 操作结束减开始 | 只有回退意向、操作未配对或跨进程未关联 |

历史日志按 [RCA §21](../analysis/2026-12-01-rca-s12-weather-fairplay.md#21-历史计时的精度) 计算。若开始标记在 `[a,b]`、结束在 `[c,d]`，报告 `[max(0,c-b), d-a]`。时间倒序先查来源。异步打印形成的是估计值。后续录屏按[长录屏说明](../../tools/k90auto/README.md#10-长录屏)核对 `frames.jsonl`。

[screenrec.py](../../tools/k90auto/screenrec.py) 的 `encode` 将 `kernel_s` 计算为 `(began + ns) / 10⁹`，写入时保留四位小数。`ns` 是相对录制起点的偏移。用 `n` 匹配画面左上角的帧号，按 `1000 × kernel_s − 抬手时间_µs / 1000` 计算毫秒差。保留前一张无温度帧和第一张有温度帧。若有原始录制头，可直接用 `began + ns` 对齐同一开机的内核时间。视频编码可能重复帧，不能按播放帧号直接除以设定帧率。

### 6.2 对照顺序

1. 等网络和系统时间正常后再开始计时。固定语言、单位、时区、网络类型、载荷与录制方式。先选未查询的城市，以缓存日志确认实际未命中。冷进程与冷缓存分列。
2. 记录输入和点选，分别计算联想和预报时间。按 §5 区分两路、普通重试、回退和实际来源。只有实时返回的有效预报才计为实时请求成功。
3. 在同一进程重开同一地点，再在新进程重开。已有缓存可先显示并异步刷新。分别记录首次显示和最后一次更新，不能要求缓存命中时完全没有网络请求。
4. 对照基线与候选，报告每个样本、有效数量、中位数和范围。来源变化、缓存状态不同或样本只有一次时，保留个案，不计算确定收益。首帧提前但地点或数据过期，判功能失败。

## 7. 组件缓存复用与刷新

### 7.1 一次只改变一个条件

| 样本 | 操作与前提 | 判读 |
|---|---|---|
| W0 固定城市，缺缓存 | 选未访问过的地点，先观察扩展，后打开主程序。需要扩展实际执行和缓存未命中记录 | 记录首次新鲜数据请求及最终时间线。无有效缓存且实时失败时，保留首次取数阻塞 |
| W1 同地点，已有写入 | 主程序取得同地点预报，记录数据来源、有效期及各产品写入。等待组件下一次实际执行 | 对照同一地点、时区、单位、语言和查询窗口。记录是新请求成功还是缓存命中。仅有写入日志时可见性仍未知 |
| W2 重新启动扩展 | 保持地点和数据有效期不变，在新的扩展实例复查 | 仅原实例可见时，优先核对持久化和重新打开。两个实例均失败再检查产品和容器 |
| W3 当前位置 | 只将固定地点改为当前位置，分别记录已授权定位成功和已有拒绝样本 | 定位未完成时停止天气归因。已拒绝时核对独立权限策略。保留原有授权选择 |
| W4 错误后恢复 | 同一地点等待建议日期，再记录第一次实际回调和下一条时间线 | 依次检查调度、取数、条目生成和画面。超过建议日期未回调时记录观察窗口和调度状态 |

不清空个人数据。无法证实冷缓存时将 W0 标为未知。先用相同地点及成功写入做 W1，再单独变更地点或缓存年龄。开着主程序读取预报和桌面自行更新必须分开验证。

### 7.2 从现象决定修改位置

- **看不到扩展调用**。先查实际安装的是可执行扩展、系统注册完成时间、`chronod` 作业与调度请求。确认服务缺失或事件被裁剪后才按 §4 修正作业生成。若已返回错误时间线，转到取数或缓存检查。
- **写后读不到**。只记录应用组解析是否成功、两端是否指向同一存储、打开与提交结果、重新打开是否可读。若出现容器或文件错误，先用非个人测试数据在相同权限下复现，再检查容器初始化、VFS 或 APFS。没有文件层异常时不改内核。
- **存储可见但结果不可用**。比较有效期、查询所需产品和小时范围。按 [RCA §20.3](../analysis/2026-12-01-rca-s12-weather-fairplay.md#203-组件为什么读取了-19-次缓存) 区分完整遍历、提前命中和异常退出。记录具体缺项。只有某个产品缺失时，不扩大到全库故障。
- **有效时间线与桌面不一致**。确认条目属于当前配置且已生效，再检查 `chronod`、`WidgetRenderer_Default` 与 SpringBoard 的交付和渲染。仅收到 `noWeatherData` 时保持数据层归因。
- **错误后没有刷新**。区分 `.after`、`.atEnd`、`.never`。建议时间已到但没有执行记录时查调度预算和扩展注册。已有新调用却仍报同一错误时回到取数步骤。

## 8. 后台任务单独验收

普通应用的回环结果见 [RCA §16](../analysis/2026-12-01-rca-s12-weather-fairplay.md#16-k90-后台下载唤起新进程)。只有出现 `weatherd` 发起的真实后台任务才进入本项。以同一会话和任务关联以下事件。

1. 提交时核对客户端、任务建立和服务端接受情况。无提交记录时无法判断唤起行为。
2. 确认原进程退出时任务仍在途。若进程始终存活，只能验收存活进程回调。
3. 核对 `nsurlsessiond` 完成、launchd 事件、新进程启动、重连、任务交付与完成处理。出现缺段时报告最后确认点。仅看到新 PID 无法说明启动原因。
4. 若同组任务产生组件更新，另附时间线和画面记录。缺少任务关联时，两项各自保留结果。

## 9. 实现顺序、回退和关闭

| 阶段 | 可执行工作 | 停止条件和输出 |
|---|---|---|
| 离线 | 运行 §3、§4，按 §5 重放两个样本 | 输入身份、两路分组、缓存次数与作业一致性可复核。任何差异先记录原始位置 |
| 原场景复测 | 真机阶段开放后，按 §6、§7 先取同一载荷基线 | 一次只变一个条件。缺少请求、画面或缓存来源时先调整采集。每批最多三轮启动 |
| 修改候选 | 有可重现的作业、容器、存储或渲染偏差时，只改负责该行为的模块 | 写清实际值、期望值、触发输入和最小回归。签名按 §11 由 `sapd` 转发；若转发后仍为原生认证失败，平台依赖继续保留，不发布修复声明 |
| 回归 | 对照新城市、保存城市、冷缓存、写后复用、后续刷新与失败恢复 | 异常重启、位置错误、旧预报冒充更新、耗时退化或隐私字段泄漏时停止。恢复上次验证过的整套镜像和配置，复核摘要并重测原场景 |

S12 关闭需要主程序在同口径下改善，组件可在无旧数据时取得真实预报，后续刷新产生有来源和时效的条目，相关回归通过。普通后台测试和独立服务实验均单列。原生认证条件未满足时，只能报告分项结果。

## 10. 2026-12-21 已实施修复与剩余执行项

### 10.1 input26 HID 属性所有权修复

`locationd` 在 WeatherWidget 定位期间收到 `AMSFairPlay` 之前先发生崩溃。真机崩溃报告显示异常线程为 `com.apple.CoreMotion.MotionThread`，`CLIoHidInterface::Apply all dirty device properties` 对 `__NSDictionaryM` 发送 `value`，导致 `SIGABRT` 或 `EXC_BAD_ACCESS`。日志显示 CoreMotion 以 CFDictionary 类型 18 写入 `Shake` 属性。

[`input26_service.c`](../../hackios-xnu-userland/userland/src/services/input26_service.c) 原先将传给 `IOHIDVirtualServiceClientCreateWithCallbacks` 的可变字典保留下来，并在服务回调中继续修改。修复后的约束如下。

- `service.properties` 保存注册时的只读属性快照，创建服务后不再修改。
- `service.dynamic_properties` 保存运行期属性；首次写入时创建，不替换注册快照。
- `service_store_property()` 与 `service_copy_property()` 共用 `service_properties_lock`。
- `service_copy_property()` 在锁内查找并 `CFRetain`，返回后调用方拥有引用；注册属性与动态属性查找顺序为动态表、注册表。
- `ReportInterval`、`Shake`、`DeviceOpenedByEventSystem` 等回调行为保持不变；本修改只调整属性和 HID 注册数据的存储边界。

宿主回归命令为 `python3 hackios-xnu-userland/tools/tests/test-input26-motion.py`。两个方向都已覆盖：设置动态属性后注册属性计数仍为零，`service_copy_property()` 能返回已设置的值。另运行同目录下其余四个 input26 测试，均成功。

真机验收条件为：修正版辅助盘启动后，主程序请求定位和 WeatherWidget 请求定位期间 `locationd` 保持单 PID；系统日志中不再出现 `userabort: locationd` 或同一崩溃报告；WeatherWidget 日志进入 `CoreLocation fetch was successful`。2026-12-21 的 `input26-props` 与 `widget-only` 两轮满足前三项，详见[验证 §6、§7](../progress/2026-12-21-s12-weather-device-baseline.md#6-2026-12-21-组件定位等待的根因修正)。

### 10.2 组件当前请求与缓存判定

定位修正后，WeatherWidget 的请求顺序已经可核对。`WeatherDataService Starting to generate JWT token request` 之后立即出现 `AMSFairPlayGetHardwareInfo` 返回 `-42184` 和 `AMSMescal` 返回 `AMSErrorDomain Code=12`，没有该请求对应的实时预报 HTTP 响应。WeatherDataService 记录 `Retrying: false` 和 `Request failed` 后回退到缓存。

| 查询产品 | 主程序 CloudKit 写入后的状态 | WeatherWidget 的判定 |
|---|---|---|
| `currentWeather` | 有数据 | 成功命中 |
| `hourlyForecast` | 有 274 条数据 | 24 条切片成功命中 |
| `dailyForecast` | 有 10～11 日数据 | 成功命中 |
| `nextHourForecast` | 有 unavailable 标记 | 按预期缺失，不阻断查询 |
| `airQuality` | 无数据、无 unavailable 标记 | `Cache miss ... (unexpected)` |
| `weatherChange` | 无数据、无 unavailable 标记 | `Cache miss ... (unexpected)` |
| `weatherAlerts` | 无数据、无 unavailable 标记 | `Cache miss ... (unexpected)` |

因此，主程序和组件使用同一缓存的事实已经确认。CloudKit 回退请求的产品集合仅为 currentWeather、forecastNextHour、forecastHourly、forecastDaily、historicalComparisons；其余三个组件请求产品没有上游响应来源。

`WeatherDaemon` 提供 `WeatherDataCacheReadConfig.allowsMissingProducts`，WeatherKit 也导出 `WeatherServiceCaching.Options.allowsMissingProducts` 和同名读取配置属性。默认构造器将 WeatherDaemon 的值清零；WeatherWidget 的动态绑定没有引用 WeatherKit 的该选项，并经 `WeatherKit.WeatherService.cachedWeather` 七产品重载进入缓存读取，实际仍按 unexpected 拒绝缺失产品。当前可执行方案分为两条。

- **数据路径**：取得有效授权响应，让服务端为 airQuality、weatherChange、weatherAlerts 返回数据或显式 unavailable 状态。该路径受当前 `AMSFairPlayGetHardwareInfo=-42184` 阻断。
- **缓存策略路径**：由 WeatherKit/WeatherWidget 调用方显式设置 `allowsMissingProducts=true`。这要求修改系统组件或新建使用 WeatherKit 的组件，属于产品策略决定；当前实现没有改动系统权限、数据库记录或系统组件行为。

### 10.3 剩余任务的执行顺序

| 顺序 | 任务 | 实现入口和约束 | 完成条件 |
|---|---|---|---|
| 1 | 按 §11 接入 `sapd` 转发并验证签名 | 用户确认例外后，`sapd` 纳入开机作业，转发库注入 `Weather`、`WeatherWidget`、`com.apple.weatherkit.authservice`，替换经反汇编确认的 Mescal 签名方法，失败回原方法；不改系统二进制、不伪造激活状态、证书属性或 FairPlay 设备类型 | 同一请求不再出现 `-42184`、`WeatherDataService` 发出请求、收到有效预报响应；缺失任一项保持外部依赖 |
| 2 | 组件使用部分缓存 | 可用原生接口是 `WeatherDataCacheReadConfig.allowsMissingProducts`；默认值为假。A 路径取得有效服务响应后写入缺失产品状态；B 路径由组件调用方显式开启缺失产品允许策略。禁止直接写 SQLite、伪造 unavailable 记录或在没有产品确认时修改系统组件 | A 路径以有效服务响应和真实产品状态为准；B 路径需组件返回有效时间线且明确不把缺失的可选产品显示为“无数据” |
| 3 | 主程序 4.20 秒等待 | 运行配置已确认通用 `network.raceDelayTimeIntervals=[4]`、`requestRacingEnabledV2=true`，命名配置只有 `weatherd`。保留实际配置值和进程名，寻找 Apple 支持的按进程覆盖入口；当前没有可发布的用户设置 | 若存在允许的覆盖入口，在同一城市、网络和缓存下复测两路启动间隔与首个有效帧；若不存在，保留认证依赖，不修改远程配置缓存 |
| 4 | `sapd` 并发验收 | 给 `/sign` 增加并发请求日志，验证多个客户端同时签名时是否出现 closed-signer 重试。上游 `Signer` 已串行化 `Sign`，服务层只有在日志证明重复重建会影响请求时再增加单飞或引用计数 | 并发请求不产生内存安全错误；每个请求至多重试一次；就绪状态和错误计数可关联 |

缓存策略和网络配置都已有运行值，不再需要猜字段。当前没有找到公开用户开关同时控制 `allowsMissingProducts` 或 Weather/WeatherWidget 的命名网络配置；下一步若要继续，只能选择有效的服务端授权路径，或明确允许修改系统组件/远程配置策略。

### 10.4 复核命令和判据

以下命令在工作区根目录执行，日志路径按对应轮次替换。宿主机上的日志文件名以实际抓取结果为准，避免把本机路径写入文档。

```sh
python3 hackios-xnu-userland/tools/tests/test-input26-motion.py
python3 hackios-xnu-userland/tools/tests/test-input26-environment.py
python3 hackios-xnu-userland/tools/tests/test-input26-hid-queue.py
python3 hackios-xnu-userland/tools/tests/test-input26-proximity.py
python3 hackios-xnu-userland/tools/tests/test-input26-als-fields.py
```

```sh
rg -a -n -F \
  -e 'CoreLocation fetch was successful' \
  -e 'AMSFairPlayGetHardwareInfo' \
  -e 'AMSMescal' \
  -e 'WeatherDataService Starting to generate JWT token request' \
  -e 'Cache miss for airQuality (unexpected)' \
  -e 'Successfully retrieved currentWeather from cache' \
  weather-widget-log.txt
```

通过判定同时包含四项：`locationd` 没有因 WeatherWidget 定位再次出现 `userabort` 或崩溃报告；日志出现 `CoreLocation fetch was successful`；日志能区分签名失败和缓存读取结果；截图属于同一地点且显示有效温度的用户界面。只看到缓存读取成功、只有 `AMSMescal` 错误文本或只有主程序画面都不能替代组件时间线与画面验收。

## 11. 天气签名本机化方案（已定，进程内就地改写）

2026-12-25 用户授权天气签名转发，并同意用合成标识 `020000000001` 先试。dsc 与 idalib 实测确认天气取数的签名走 Swift，采用方案 A：在 WeatherDaemon 的 `WDSJWTMescalSigner.sign` 入口就地改写，把待签字节转发本机 `sapd`，由 Apple 自带 FairPlay 库在 Unicorn 中算出真实 SAP 签名，失败回原函数。该就地改写与 [AGENTS.md](../../AGENTS.md) 第 6 节已授权的 CommCenter 进程内改写同机制，仍不替换系统二进制，不改激活、鉴权、运营商包签名校验、证书属性或 FairPlay 设备类型。例外条文草案见 §11.5。

### 11.1 立项前后的结论对照

| 原结论 | 立项后的处理 |
|---|---|
| 只有存在 Apple 提供的本地委托接口时才增加签名适配（旧 §10.3 第 1 项） | 改正。认证在进程内完成，无可替换的 XPC 守护进程边界（见 §11.2），改为在 `WDSJWTMescalSigner.sign` 入口就地改写转发 `sapd` |
| 不通过 dyld interpose（旧 §10.3 第 1 项） | 改正。目标是 WeatherDaemon 内部自调用的 Swift 函数，interpose 只改 import 绑定、截不到，改用进程内入口就地改写 |
| 用 Objective-C 方法替换 | 改正。23G90 的签名是 Swift，`method_setImplementation` 截不到；`AMSMescalSession` 等 ObjC 方法只是给 ObjC 调用方的桥，天气进程不经过 |
| 不得通过进程替换绕过认证（旧 §1 表） | 改正。就地改写把签名交给 `sapd` 产生真实签名，认证由真实签名满足，不伪造授权绕过 |
| 不系统二进制替换或伪造授权绕过 FairPlay（旧 §10.3 第 1 项） | 仍成立。不改系统二进制，不伪造激活状态、证书属性或 FairPlay 设备类型 |
| 签名成功以可关联的实时预报响应为准（旧 §1、§10.3） | 仍成立。`sapd` 就绪或转发连通不计为成功，须 WeatherKit 收到有效响应、组件读到三项缺失产品 |
| 不直接写 SQLite、不伪造 unavailable 记录（旧 §10.3 第 2 项） | 仍成立。缓存产品集合只由有效服务响应补齐 |

### 11.2 实测的签名路径与挂接层

以下地址为 `23G90` 共享缓存内未加滑动的虚拟地址，来自 dsc 提取与 idalib 反编译。

- Mescal 类在 23G90 为 `AMSMescal`、`AMSMescalFairplaySession`、`AMSMescalAccountPrimeSession`。`AMSMescalSession`、`AMSMescalFairPlay` 作为 Swift 背书的 `@objc` 类在运行时存在，其 `-signData:bag:` 等方法是 ObjC 调用方入口桥（`-[AMSMescalSession signData:bag:]` 在 `0x193398f88`，取 `self->_session` 后进入 Swift），Swift 调用方不经过它们。静态 `nm` 的 `_OBJC_CLASS_$_` 不列这些背书类，运行时为准。
- 签名入口是 Swift：`AMSMescal.signature(fromData:type:bag:)`（静态 async，`0x19339a864`）、`MescalFairplaySession.signData(_:bag:logKey:)`（async，`0x19339a8fc`）。
- 天气取数的调用方是 WeatherDaemon 的 `WDSJWTMescalSigner.sign(data:bundleIdentifier:)`，返回 `TeaFoundation.Promise<Data>`，未加滑动地址 `0x1b857b70c`，日志「About to request a signature」，产物头 `X-Apple-ActionSignature`。它只引用 `_OBJC_CLASS_$_AMSMescal`，`__objc_methname` 无 `signData:bag:`、`sessionWithType:`、`defaultSession` 选择器，确认走 Swift 直连。
- `WDSJWTAuthenticatorService` 传入的 `data` 是未哈希的 JSON 请求体 `{"bundleId":"<bundleId>"}`（`0x1b8562e7c`：主程序 32 字节、组件 39 字节、`com.apple.maps.destinationd` 经认证服务 42 字节）。
- `WDSJWTMescalSigner.sign` 的异步闭包（`0x1b857ba5c`）先用 `CryptoKit.Insecure.SHA1`（元数据访问器 `0x1a937a0e8`、`init()` `0x1a9327378`、`update` `0x1b85c8f78`、`finalize()` `0x1a9327a6c`）算出 20 字节 `SHA-1` 摘要，再以 `type=1`、`AMSBag("appstored","1")`（`0x1b857b61c`）调 `AMSMescal.signature(fromData:type:bag:)`。
- `-[AMSMescalFairPlay exchangeData:error:]`（`0x1933bcdf0`）在 `mescalType == 1` 时选 `sapVersion=200`，`-[AMSMescalFairPlay signData:error:]`（`0x193425898`）把这 20 字节原样送入 FairPlay `SAPSign`（`_Fc3vhtJDvr`）。
- 挂接选在 Swift 符号 `WDSJWTMescalSigner.sign` 入口。它是 WeatherDaemon 内部自调用函数，通过进程内就地改写入口接管；因入口接管跳过了原函数的异步闭包，转发库须先对入参 `data` 计算 20 字节 `CC_SHA1` 摘要，再把该摘要发给 `sapd`。
- 回填 `Promise<Data>` 要调用五个原版 Swift 符号，地址与调用约定见 §11.5 的登记表。

### 11.3 组件、接口与数据流

- `sapd`（内置于启动卷）：监听 `127.0.0.1:8099`，`POST /sign` 收待签字节返回签名，空体 400，无会话 503。iOS 版由 `userland/build.sh`（`FLASHBOOT=1`）调用 `userland/src/sapd/build.sh --no-assets` 构建进 `flashboot.apfs` 的 `/bin/sapd`（运行期挂载于 `/private/preboot/bin/sapd`，总镜像 4.6 MiB，避开内核后方 128 MiB 内的 `root.apfs` 窗口上限）；约 36 MiB Apple `CoreFP` 资产不入库、不进发布包，设备首次联网时由 `sapd` 自动按固定偏移与 SHA-256 拉取并持久化缓存至 `/private/var/annibale-sapd/sapd-home`。
- 转发库 `libannibale-mescal.dylib`（新增，`userland/src/inject/inject_mescal.m` 加 `mescal_patch.c`、`mescal_sapd.c`）：仅注入 `Weather`、`WeatherWidget`、`com.apple.weatherkit.authservice`。构造函数核对进程名，`dlsym` 解析 `WDSJWTMescalSigner.sign`，就地改写其入口为跳到本库跳板，并建跳板保留原函数首 16 字节加跳回 `sign+16` 供回退。
- 转发客户端 `mescal_sapd.c`：`POST /sign` 到 `127.0.0.1:8099`，默认单阶段超时 8 秒（覆盖冷启动 `sapd` 首次握手耗时，低于 `tokenTimeoutTimeInterval=10s`）；连接拒绝、超时、非 200、空体一律判失败由调用方回退；每次用独立套接字，并发安全。
- 打包开关与发版合规：`tools/k90auto/package.py` 默认开启 `MESCAL=1`（可设 `MESCAL=0` 关闭），核对 `flashboot.apfs` 内含无宿主路径泄露的 `/bin/sapd`、注入三进程，并把 `/private/preboot/bin/sapd -home /private/var/annibale-sapd/sapd-home &` 写入开机 `rc.jobs`；`tools/release/build-release.py` 随包附带 Unicorn（GPL-2.0）与 ipatool（MIT）许可证，并同步产出完整对应源码包 `hackios-k90-vX.Y.Z-sapd-src.tar.gz`。
- 数据流：`WDSJWTMescalSigner.sign` 入口改写跳到本库 `mescal_entry_shim`，shim 保存 Swift ABI（`x0/x1`=data、`x2/x3`=bundleIdentifier、`x20`=self、`x30`=返回地址）后调 `mescal_on_sign`。处理函数用 `Data._bridgeToObjectiveC` 取出 JSON 请求体字节，经 `CC_SHA1` 计算 20 字节摘要后 `POST /sign`，`sapd` 用 SAP 会话（`sapVersion=200`）签名返回，日志经 `kern.annibale.say` 输出以便沙盒扩展可见。
- 返回值：处理函数用 `CFDataCreate` 加 `Data._unconditionallyBridgeFromObjectiveC` 把签名还原为 `Data`，经小汇编 `mescal_make_promise` 调 `Promise.__allocating_init(value:)`，由 `x0` 返回已解析的 `Promise<Data>`。原路径的 `MescalFairplaySession.signData` 返回 `Data`，`sapd` 返回原始签名字节，两者类型一致。
- 回退与短路：shim 判断处理函数返回非空 Promise 就恢复 `x30` 与栈、`ret` 把 Promise 交给 `sign` 的调用方（原函数不执行）；返回空就恢复入参跳回跳板执行原函数。`sapd` 不可达、503、空体、超时，或 `Data`/`Promise` 任一符号未解析，均返回空走回退。实时响应能否覆盖三项缺失产品、能否短路两路竞速，待测。

### 11.4 身份、失败处理与日志脱敏

- 身份：已定接受 `sapd` 的 `-hwid` 合成标识 `020000000001`（本地管理型地址，用户同意）。它在 SAP 握手时提交给 Apple，与 K90 和用户名下设备无对应关系；`sapd` 不登录 Apple ID、不读 SEP、不涉及用户私钥。SAP 会话按开机临时建立、退出即销毁。`k36` 轮握手 4.262 秒、12-25 复测 2.757 秒，前提成立。
- 失败处理：`sapd` 不可达、503 或空签名时回退原函数（当前 `-42184`，走缓存与 CloudKit）。入口改写前核对原函数首 16 字节必须是位置无关指令，任一不符即不改写、原函数保持不变。页改写用 `VM_PROT_READ|WRITE|COPY` 临时放开、写后恢复，并读回校验。
- 日志脱敏：`sapd` 与转发库只记进程名、方法与字节数、耗时、结果码，不记请求内容、签名、JWT、令牌或账号标识；SAP 资产与身份不入库；原始日志存 Git 忽略目录，摘录前脱敏。

### 11.5 改写登记与例外条文草案

每处改写登记如下（地址为 23G90 未加滑动虚拟地址；设备上按滑动定位，首 16 字节含位置相关指令时拒绝改写）。

| 对象 | 原地址 | 原首指令（16 字节） | 改写 | 理由 |
|---|---|---|---|---|
| `WDSJWTMescalSigner.sign(data:bundleIdentifier:)` | `0x1b857b70c` | `PACIBSP; STR X28,[SP,#-0x60]!; STP X27,X26,[SP,#0x10]; STP X25,X24,[SP,#0x20]`（`7f 23 03 d5 fc 0f 1a f8 fb 6b 01 a9 f9 63 02 a9`） | 首 16 字节改为 `LDR X16,#8; BR X16; .quad 跳板`；原 16 字节搬到跳板后跳回 `sign+16` | 天气签名唯一可挂接的 Swift 入口，入参即待签字节，返回签名供 `X-Apple-ActionSignature`；就地改写是 dyld 缓存内 Swift 函数唯一的进程内接管方式 |

改写只有上表一处（`sign` 入口首 16 字节）。回填路径另外调用以下原版 Swift 符号，不改写它们。系统版本变化时须重新核对地址与调用约定：

| 调用 | 地址 | ABI（反汇编所得） | 用途 |
|---|---|---|---|
| `Data._bridgeToObjectiveC()` | `0x180811780` | `self` 借用（`x0:x1` 入、不转移），返回 `+1` 的 `NSData*` | 从入参 `Data` 取待签字节 |
| `Data._unconditionallyBridgeFromObjectiveC(_:)` | `0x1807874c8` | `NSData*` 在 `x0`、返回 `Data` 于 `x0:x1`，不吃入参、无元类型入参 | 用签名 `CFData` 还原 `Data` |
| `Promise` 元数据访问器 `$s13TeaFoundation7PromiseCMa` | `0x1c1cb9948` | 请求值在 `x0`（0 表示取完整元数据）、`Data` 元数据在 `x1`，返回 `Promise<Data>` 类元数据于 `x0` | 取下一项所需的类元数据 |
| `Promise.__allocating_init(value:)` | `0x1c1d07438` | 值按指针在 `x0`、`Promise<Data>` 类元数据在 `x20`（Swift 的 self 寄存器），消费传入的值，返回 `+1` 的 `Promise` 于 `x0` | 构造已解析的 `Promise<Data>` |
| `$s10Foundation4DataVN` | `0x1ee66d250` | `dlsym` 得地址即 `Data` 元数据指针 | 传给元数据访问器作泛型参数 |

例外条文草案（须用户确认后写入 [AGENTS.md](../../AGENTS.md) 第 6 节；用户已授权本方案，条文正文由 lead 撰写）：

- 进程：`Weather`、`WeatherWidget`、`com.apple.weatherkit.authservice`。
- 对象与改写：仅就地改写上表登记的 `WDSJWTMescalSigner.sign` 入口，跳到本库跳板转发 `sapd`。
- 返回值来源：本机 `sapd` 的 `POST /sign` 对同一请求字节产生的 Apple SAP 签名。
- 失败回到原行为：`sapd` 不可达、503 或空签名，或入口字节校验不符时，执行原函数（当前 `-42184`）。
- 边界：只在上述进程、只改写该入口，不改激活、鉴权、运营商包签名校验、证书属性或 FairPlay 设备类型，不载入其他进程。

### 11.6 分期实现与 ABI 验证

- 已完成并通过宿主测试：`sapd` iOS 版构建；转发客户端 `mescal_sapd.c`（转发、超时、503、空体、并发、回退，见 `tools/tests/test-mescal-sapd.py`）；入口改写器 `mescal_patch.c`（位置无关判定、跳板与入口字节、就地改写拒绝与回退，见 `tools/tests/test-mescal-patch.py`，含真实首 16 字节）；`package.py` 的 `MESCAL=1` 开关（见 `tools/k90auto/tests/test-ui.py`）；库编译为 arm64e 并 ad hoc 签名，`otool` 反汇编核对 shim 与回填路径与设计一致。
- 第一轮真机探针取到入参布局，留存的 17 条主程序样本除堆指针外完全一致（`docs/progress/evidence/k90auto/unixnu-absorb/mescal-probe.log`）：
  - `data`：`x0` = `0x0000002000000000`，低 32 位是起点 0、高 32 位是终点 32，对应 `{"bundleId":"com.apple.weather"}` 的 32 字节 UTF-8 原文；`x1` = 存储对象指针加第 62 位的切片标记。组件与认证服务分别为 39 字节与 42 字节。
  - `self`（`x20`）与 `bundle`（`x2:x3`，Swift String）各样本相同。
- 回填已实现：`mescal_on_sign` 取字节、计算 20 字节 `CC_SHA1` 摘要、转发 `sapd`、构造并返回 `Promise<Data>`；任一步失败返回空，由 shim 跳回原函数。
- 所有权已由反汇编确认：`sign` 在捕获 `data` 前自行 retain，入参为借用，回填路径不释放它；`Promise` 初始化函数复制后销毁传入的值，本库不再释放。
- 整库宿主测试 `tools/tests/test-mescal-promise.py` 把本库按 macOS arm64e 编译，载入名为 `Weather` 的 Swift 程序，对本机 `TeaFoundation` 执行构造函数、入口改写、跳板与回填。覆盖 20 字节 `SHA-1` 摘要转发与签名回填、503 与连接失败回退、原函数抛错、内存所有权和进程名限定，指针认证处于开启状态。
- 真机对照矩阵（内核 `12377-unixnu5`，合成标识 `020000000001`）：
  - `mescal2` 轮（未做 `SHA-1`，直接转发 32／39／42 字节原始 JSON）：三进程无崩溃，宿主机同口径复现确认 `https://weatherkit.apple.com/v3/token` 对未哈希签名返回 `HTTP 401 Unauthorized`，桌面组件保持「天气不可用」（`docs/progress/evidence/k90auto/unixnu-absorb/mescal2-result.log`）。
  - `mescal3` 轮（补齐 20 字节 `CC_SHA1` 摘要，记录见 `docs/progress/evidence/k90auto/unixnu-absorb/mescal3-result.log`）：
    - 冷启动未打开主程序时，`WeatherWidget`（39 -> 20 -> 501 字节）与 `com.apple.weatherkit.authservice`（代 `com.apple.maps.destinationd` 签 42 -> 20 -> 501 字节）均收到 `https://weatherkit.apple.com/v3/token` `HTTP 200` 并生成 JWT。
    - 组件实时拉回并缓存 `currentWeather`、24 条 `hourlyForecast`、10 条 `dailyForecast`、`airQuality`、`weatherAlerts`、`weatherChange` 及 `nextHourForecast` unavailable 标记，构建有效时间线，桌面天气组件直接显示当前定位地点的实时温度与天气现象。
    - 随后打开 `Weather` 主程序（32 -> 20 -> 501 字节），`/v3/token` 返回 `HTTP 200`（231 字节），后续 17 个 `weatherkit.apple.com` 预报请求全部 `http_status=200` 完成，未触发 CloudKit 回退；用户实测搜索新城市立即出现结果。
  - `mescal4` 轮（清空 `/private/var/annibale-sapd` 旧程序与缓存资产，纯默认打包启动 `/private/preboot/bin/sapd -home /private/var/annibale-sapd/sapd-home`）：
    - 冷启动连上 Wi-Fi 后，`sapd`（PID 54）在 47.7 秒内自动从 Apple 官方更新包按固定偏移拉取、校验并落盘 `CoreFP`（29,014,912 B）、`CoreFP.icxs`（5,288,352 B）、`CommerceKit`（3,271,840 B）、`CommerceCore`（207,744 B）四个文件并建立 SAP 会话；整轮零进程重启，桌面天气组件与主程序画面均正常。
- 指针认证：K90 内核关闭了认证，见[原生 USB 可行性 §4.1](../analysis/2026-12-25-native-usb-feasibility.md#41-指针认证不再是障碍)。本库仍按 arm64e 约定处理：`dlsym` 所得函数用 `blraaz` 调用，改写用到的地址先经 `ptrauth_strip`。

### 11.7 真机步骤与成功判据

设备操作由 device 成员执行，lead 先审实际 diff、构建树同步与编译日志。

1. 构建：`userland/build.sh`（`FLASHBOOT=1`）默认将 `sapd` 装入 `flashboot.apfs`（`/private/preboot/bin/sapd`），`package.py` 默认开启 `MESCAL=1` 生成带 `libannibale-mescal.dylib` 注入三进程的根盘；Apple `CoreFP` 资产在首次联网启动时自动拉取并缓存至 `/private/var/annibale-sapd/sapd-home`（跨重启保留在数据卷）。
2. 启动与就绪：开机后读 `sapd` 日志出现 `listening on 127.0.0.1:8099` 与 `SAP session ready in …`；读转发库日志 `annibale: mescal: entry hook installed at …` 与 `annibale: mescal: symbols to_ns=… from_ns=… data_md=… promise_md=… promise=…`（五个符号任一为 `0x0` 时只会回退，须排查 `dlsym`）。没命中钩子的判据是三进程日志没有 `mescal: sign`。
3. 触发与判读：打开天气组件或主程序触发签名，成功回填输出 `annibale: mescal: signed N -> 20 (sha1) -> M bytes, promise=…`，失败回退输出 `annibale: mescal: fallback on N bytes (rc=…)`。区分五态：无 `mescal: signed` 且无 `mescal: fallback`（没命中钩子）；输出 `mescal: fallback`（取字节、转发或构造任一失败，已回退原函数）；有 `signed …` 但 `/v3/token` 返回 401（服务端拒绝）；有 `signed …` 且 `/v3/token` 返回 200、组件读到 `airQuality`、`weatherChange`、`weatherAlerts` 数据或显式 unavailable（取数成功）；回填后进程崩溃（保存崩溃报告，对照 §11.5 登记的调用约定排查，立即退回 loader）。
4. 成功判据：组件从「天气不可用」变为有数据的同地点有效界面，且日志能把该界面关联到一次成功签名与一次有效 WeatherKit 响应；只有 `sapd` 就绪、只有转发连通或只有主程序画面都不计成功。
5. 停止条件沿用 §9、§10.3：`sapd` 在设备上 `SIGILL` 或反复退出、签名被服务端拒、整屏闪烁或隐私字段进日志即停，每批最多三轮。
