# S12 天气查询延迟与桌面组件异常：根因与解决方案分析（2026-12-21）

适用 K90、XNU 12377、原版 iOS 26.6.2（23G90）。本文汇总 2026-12-21 的静态分析与真机结果，范围包括天气主程序新城市查询延迟、桌面天气组件无数据、`weatherd` 与上游 `sapd` 的职责。[技术设计](../plan/2026-12-20-s12-mescal-forwarding-design.md)记录执行步骤，[原始分析](2026-12-01-rca-s12-weather-fairplay.md)保留反汇编与日志细节，[真机记录](../progress/2026-12-21-s12-weather-device-baseline.md)记录轮次和截图。

## 1. 结论摘要

| 问题 | 已确认原因 | 当前状态 |
|---|---|---|
| 新城市预报查询延迟 | 第一次 WDS 请求在本地 `AMSFairPlayGetHardwareInfo` 返回 `-42184`，`WeatherDaemon` 仍等待竞速的第二路请求。运行时通用配置 `raceDelayTimeIntervals=[4]`，两路启动相隔约 `4.20 s`；两次都失败后，主程序转 CloudKit，用时约 `1.6 s`。应用自报加载 `6.579906 s` | 认证缺口未解决。可以减少等待的配置入口没有公开用户开关 |
| 桌面天气组件显示“天气不可用” | 最初的定位等待来自 `input26-service` 修改 HID 注册属性后触发 `locationd` 在 CoreMotion 回调中崩溃；修正后该问题消失。组件随后在本地 JWT 签名处收到 `-42184`，实时数据未取到；旧缓存中的当前、小时和日预报已成功读取，但部分可选产品缺少显式 unavailable 标记，`allowsMissingProducts=false` 使整个缓存判定失败 | 定位崩溃已修复并真机验证。签名与缓存策略仍未解决 |
| 启动 `sapd` 是否改善天气 | 上游 `sapd` 是独立的本机签名服务，目标进程必须调用它才会生效。当前 `Weather` 和 `WeatherWidget` 的实际请求没有进入 `sapd` | 未建立调用路径；启动独立进程不能改变当前请求 |

## 2. 实际运行链路

```text
新城市查询
  Weather.app（进程内 WeatherDaemon.framework）
    -> WDS 请求竞速 -> 两路本地 Mescal 失败
    -> CloudKit fallback -> 写入当前、小时、日和比较数据

桌面天气组件
  WeatherWidget.appex
    -> CoreLocation -> locationd
    -> WeatherDataService -> 本地 JWT / Mescal 签名
    -> 失败后读取 WeatherDaemon cache
    -> 返回时间线 -> chronod -> WidgetRenderer_Default

其他进程
  weatherd：APS、后台 URLSession、数据库维护；不在本次交互查询的关键路径
  sapd：本机 HTTP 签名服务；只有调用方转发请求时才参与
```

`WeatherDaemon` 是链接进 `Weather` 与 `WeatherWidget` 的框架名，`weatherd` 是独立守护进程。两者名称相近，职责不同。交互式查询和组件时间线的日志中都没有 `weatherd` 参与取数的直接记录。

## 3. 新城市查询延迟

### 3.1 时间账本

| 阶段 | 证据 | 结果 |
|---|---|---|
| 第一次尝试 | 批 27 日志记录 `AMSFairPlayGetHardwareInfo` 返回 `-42184`、`AMSErrorDomain Code=12`、`Ignoring error found during request racing` | 请求在本地失败，未取得预报响应 |
| 竞速等待 | 相邻微秒标记换算为 `4203.511～4205.662 ms`；两路启动间隔为 `4203.955～4208.635 ms` | 与配置的 4 秒延迟一致 |
| 第二路尝试 | 第二路在约 4 秒后启动，同样返回本地 `-42184` 和错误 12 | 仍未取得预报响应 |
| 放弃普通重试 | 父请求记录 `Retrying: false` 和 `Request failed` | 竞速阶段结束 |
| CloudKit 回退 | 同一 CloudKit 操作起止换算为 `1601.094～1624.683 ms`，取回后写入缓存 | 主程序显示当前、小时和日预报 |
| 应用自报 | `User witnessed 6.579906s of loading` | 包含上述两段等待及应用自身处理 |

批 27 没有保存到第一张含温度的完整录屏帧，因此这里的 `6.58 s` 是应用自报加载时间；不能把它换算成用户看见画面的精确时间。

### 3.2 4 秒从哪里来

从设备 `group.com.apple.weather` 共享容器的 `Library/Caches/AppConfiguration` 读取远程配置，解压 `weather2ConfigRequest` 得到以下运行值：

| 字段 | 运行时值 |
|---|---|
| `network.requestRacingEnabledV2` | `true` |
| `network.raceDelayTimeIntervals` | `[4]` |
| `network.attemptTimeoutTimeIntervals` | `[8]` |
| `network.tokenTimeoutTimeInterval` | `10` |
| `network.maxRetryCount` | `5` |
| `namedNetworkConfigurations` | 只有 `weatherd`，没有 `Weather` 或 `WeatherWidget` |

`WeatherCore` 按 `NSProcessInfo.processName` 查找命名配置。`Weather` 和 `WeatherWidget` 未命中命名项，使用通用 `network`。两段 4 秒受控等待与实测 `4.20 s` 区间相符；约 `0.20 s` 来自调度和采样误差。请求竞速本身由 Apple 配置控制，DNS、无线电或 `weatherd` 启动时间不能解释这段时间。

### 3.3 为什么两路失败后还能显示预报

两路本地错误在 `WeatherKit` 中落入允许回退的错误分类，日志随后出现 `Should fetch weather data from CloudKit because of an unknown error`。这个分支属于回退策略，不能证明实时 WDS 请求成功。

CloudKit 路径只请求以下产品：

| CloudKit 回退产品 | 本地结果 |
|---|---|
| `currentWeather` | 写入缓存并用于显示 |
| `forecastNextHour` | 标记为 unavailable |
| `forecastHourly` | 写入缓存，批 27 为 274 条 |
| `forecastDaily` | 写入缓存，通常为 10～11 日 |
| `historicalComparisons` | 写入并用于天气比较 |

`airQuality`、`dataNotice`、`weatherAlerts` 和 `weatherChanges` 没有进入这条回退请求，因此没有对应的 unavailable 状态。

### 3.4 可能解法

| 方案 | 作用 | 前提与风险 | 判断 |
|---|---|---|---|
| A. 接通有效的原生 AMS/Mescal 签名 | 第一路请求成功，竞速和 CloudKit 回退都不再承担主路径；组件也能取得实时预报 | 需要设备上可用的 FairPlay 授权或 Apple 支持的本机委托；当前 `AMSFairPlayGetHardwareInfo=-42184`。不得伪造授权或绕过服务端校验 | 功能层面最完整的方案 |
| B. 为 `Weather`/`WeatherWidget` 增加命名网络配置，关闭竞速或把延迟设为 `0` | 两路请求快速失败后直接进入 CloudKit，可消除约 4 秒等待 | AppConfiguration schema 支持按进程名覆盖，但运行值来自 Apple 远程配置，当前没有公开的本地更新接口。直接改缓存文件会在刷新后失效，属于未验证的兼容层 | 仅适合作为受控诊断或经明确批准的本机兼容策略；不能修复实时取数 |
| C. 修改 WeatherDaemon 的错误分类，让本地 Mescal 失败提前结束竞速 | 可保留其他正常请求的竞速行为 | 需要替换或注入系统二进制；错误分类可能影响其他 AMS 请求。当前没有证据证明配置层可以表达“本地签名失败立即短路” | 风险高，不建议作为发布修复 |
| D. 在新应用中使用公开 WeatherKit REST API | 可绕开系统 Weather 当前签名链，取得由开发者账户授权的数据 | 需要 Apple Developer Team、Key ID、私钥或服务端签名端点；不能直接修复系统天气组件 | 适合独立应用，不属于原系统组件修复 |
| E. 只优化 CloudKit 回退等待 | 缩短回退操作本身的 1.6 秒 | CloudKit 延迟受网络和服务端影响，且 4 秒竞速等待仍在 | 单独收益有限 |

在新城市查询这个目标上，方案 A 同时解决延迟和实时数据。方案 B 只能把 `6.58 s` 降到约 `1.6 s` 加应用开销，主程序仍然依赖 CloudKit，组件仍然显示“天气不可用”。

## 4. 桌面组件异常

### 4.1 最初的 CoreLocation 等待

`kernel-12377-fb-overlay7-s12-widget-stack` 的 `spindump` 显示 WeatherWidget 主任务和 WeatherCore 位置队列等待 CoreLocation。后续崩溃报告把原因定位到 `locationd` 的 `com.apple.CoreMotion.MotionThread`：

| 项目 | 观测 |
|---|---|
| 异常 | `-[__NSDictionaryM value]: unrecognized selector`，报错栈位于 `CLIoHidInterface::Apply all dirty device properties` |
| 崩溃线程 | CoreMotion 的 MotionThread，调用链经过 `CLAccessoryNotifier::numberOfSpectatorsChanged` 和 `CLSPU` |
| 输入 | CoreMotion 写入虚拟陀螺仪的 `Shake` 属性为 CFDictionary |
| 代码问题 | `input26-service` 在 HID 注册后继续用同一个可变属性字典保存动态属性，读写没有共用锁 |

修正将 `service.properties` 固定为注册快照，把运行期属性放入 `dynamic_properties`，读写和 `CFRetain` 由 `service_properties_lock` 保护。修正版真机轮次中 `locationd` 保持单 PID，没有新增 `userabort` 或崩溃报告，WeatherWidget 日志出现 `CoreLocation fetch was successful`。

### 4.2 定位成功后的请求失败

定位修正后，WeatherWidget 继续执行到以下链路：

1. `WeatherDataService Starting to generate JWT token request`。
2. `AMSFairPlayGetHardwareInfo` 返回 `-42184`。
3. `AMSMescal` 返回 `AMSErrorDomain Code=12`。
4. WeatherDataService 记录 `Retrying: false` 和 `Request failed`。
5. 组件转入旧缓存读取。

这条路径没有取得实时天气响应。`WeatherWidget` 也没有主程序的 `CloudKit` 容器和 `com.apple.weather.fallback` 权限，无法像主程序直接在组件进程内执行 CloudKit 回退。

### 4.3 已有缓存仍然被判为不可用

组件读取同一共享缓存时已经取得以下数据：

| 产品 | 结果 |
|---|---|
| `currentWeather` | 成功读取 |
| `hourlyForecast` | 成功读取 24 条切片 |
| `dailyForecast` | 成功读取 10 条 |
| `nextHourForecast` | 命中显式 unavailable 记录，按 expected 处理 |
| `airQuality` | 无数据，也无 unavailable 记录，报 unexpected |
| `weatherChange` | 无数据，也无 unavailable 记录，报 unexpected |
| `weatherAlerts` | 无数据，也无 unavailable 记录，报 unexpected |

原因已经分成两层：

1. CloudKit 回退没有请求 `airQuality`、`weatherChange`、`weatherAlerts`，因此没有服务端状态可写入。
2. WeatherDaemon 的 `WeatherDataCacheReadConfig` 默认 `allowsMissingProducts=false`。WeatherWidget 当前经 `WeatherKit.WeatherService.cachedWeather` 的七产品重载读取缓存，实际路径没有启用 WeatherKit 导出的 `WeatherServiceCaching.Options.allowsMissingProducts`。

即使当前天气、小时和日预报有效，缺少可选产品的 unavailable 状态也会让缓存读取整体失败，WeatherWidget 最后返回错误时间线，桌面显示“天气不可用”。

### 4.4 可能解法

| 方案 | 作用 | 限制与验收 |
|---|---|---|
| A. 组件缓存启用 `allowsMissingProducts` | 允许使用当前、小时、日预报等已存在数据，缺失的可选产品按不可用处理；不伪造天气内容 | 需要修改系统 WeatherWidget/WeatherKit 调用路径，属于系统组件行为变更；当前二进制没有引用 WeatherKit 的该选项，也没有公开用户开关。验收时日志不得再出现对应 unexpected miss，时间线必须包含有效温度和数据时间，缺失的空气质量/预警/变化需要显示为不可用 |
| B. 取得有效原生认证并让服务端返回完整产品集合 | 从源头写入真实数据或真实 unavailable 状态，同时解决实时查询延迟 | 需要有效的 FairPlay/Mescal 能力，当前返回 `-42184` |
| C. 通过 WeatherDaemon 的原生存储接口补状态 | 使用 `WeatherDataService.insertIntoCache`、`DataUnavailable.write` 等接口写入真实响应 | 需要服务端响应或明确的产品状态来源；直接修改 SQLite 或伪造 unavailable 记录会让缺失告警被误解为没有告警，不采用 |
| D. 给 WeatherWidget 增加 CloudKit 权限并复制主程序回退 | 让组件自行取 CloudKit 数据 | 需要修改系统应用 entitlements、重签和权限配置，维护成本高，也不能补齐 CloudKit 没有的产品 |
| E. 新建使用公开 WeatherKit 或自有数据的组件 | 提供可由项目控制的天气展示 | 属于新组件，不会修复系统自带 WeatherWidget，且需要独立的 API 凭证或数据服务 |

在目前找到的接口中，方案 A 可以在没有有效 FairPlay 的情况下让系统桌面使用已有的当前和小时预报，但会改变系统组件行为，需要明确的产品策略；缺失的空气质量和天气预警需要明确显示为不可用。

## 5. SAPd 与 `weatherd` 的职责边界

### 5.1 上游 `sapd`

上游 HakiOS 的 `tools/sapd` 是一个独立 Go 进程，负责生成本机 FairPlay SAP/Mescal 签名。它运行 HTTP 服务，接收原始数据并返回签名结果；上游另有注入库把系统天气进程的签名请求转发到该服务。`sapd` 不抓天气数据，不维护时间线，也不替代 WeatherDaemon。

### 5.2 本机 `sapd`

本仓的 [`sapd`](../../hackios-xnu-userland/userland/src/sapd/README.md) 已实现服务端和签名会话，历史上在 K90 上完成过约 4.26 秒的 SAP 建链。当前没有把 `Weather`、`WeatherWidget` 或 `weatherkit.authservice` 的原生 Mescal 调用转给它的受支持路径；真机日志中的组件请求仍在本进程走到 `AMSFairPlayGetHardwareInfo=-42184`。

因此，启动 `sapd` 只能提供本机 HTTP 端点；没有调用方和授权链，它不会改变天气请求结果。独立的 `POST /sign` 成功不能作为天气取数成功的验收。

### 5.3 `weatherd`

`weatherd` 在此前的调试样本中负责 APS 清理、后台 URLSession 和天气数据库维护。当前交互式新城市查询、组件时间线和 CloudKit 回退的关键日志都由 `Weather` 或 `WeatherWidget` 进程内完成。没有证据支持把查询延迟归因于 `weatherd` 未启动，组件缓存失败也不能归因于 `kvsd` 缺失。

## 6. 已经完成与仍缺证据

已完成并有证据：

- `input26-service` HID 属性所有权修复，五个宿主测试通过，真机主程序定位和组件 CoreLocation 均可用。
- 主程序显示“我的位置／萧山区”预报，真机确认 CloudKit 缓存写入。
- 组件成功读取共享缓存中的当前天气、24 条小时和 10 条日预报，确认缓存共享链路可达。
- 运行时 AppConfiguration 读取，确认 4 秒竞速延迟来自通用网络配置。
- 组件实际失败日志 `-42184`、`AMSErrorDomain Code=12` 与缓存 unexpected miss 已对齐。

仍缺证据：

- 组件开启 `allowsMissingProducts` 后的真机画面和时间线，以及错误提示语义。
- 是否存在 Apple 支持的 `Weather`/`WeatherWidget` 命名网络配置覆盖入口；当前只找到远程配置值，没有公开更新 API。
- 有效原生认证下的实时天气请求、返回状态码、签名与组件刷新闭环。
- 基于真实天气数据的组件刷新周期和后续时间线更新。

## 7. 建议的下一步

1. **如果目标是让系统天气真正取回实时数据**：先解决 `AMSFairPlayGetHardwareInfo=-42184` 的授权条件。没有这一步，新城市查询和组件实时刷新都只能停留在缓存或 CloudKit 回退。
2. **如果目标是先让系统桌面组件显示已有预报**：评审并决定是否允许系统 WeatherWidget 的缓存读取启用 `allowsMissingProducts`。实现前先做只影响单个测试进程的验证，验收重点为有效条目、数据年代和可选产品不可用提示。
3. **如果目标是缩短主程序等待**：只考虑 Apple 支持的按进程网络配置入口；没有受支持入口时保持 4 秒配置，不修改远程配置缓存或系统二进制。
4. **继续保留 `sapd` 为独立实验服务**：只在出现受支持的 AMS 委托路径后接入，不以“启动成功”或“本机 `/sign` 成功”作为天气验收。

## 8. 上游项目对照

2026-12-21 检索 HakiOS、UniXNU 主仓及其公开设备仓的 issue、PR、提交和代码。未见直接针对“新城市 4 秒竞速等待”或 WeatherWidget 缓存产品完整性的 issue。公开处理集中在签名、状态恢复和 Weather 渲染。

### 8.1 HakiOS

| 处理 | 内容与边界 |
|---|---|
| [`31a28cb`](https://github.com/oosexgang/hakios-xnu-kernel/commit/31a28cb63067244a72483ac54814b9ff73336325) | `inject_weather.c` 修复 iOS 27.2（24B119）的 `StateRestoration` 读写格式差异，共六处。保存的上次城市、已计算预报和动态天空可读回；提交记录冷启动 6 秒内绘出天空。它改善重新打开已有城市，不改变首次查询新城市的 WDS 流程 |
| [`ca47162`](https://github.com/oosexgang/hakios-xnu-kernel/commit/ca471628dff4fc8f9cf958e7e568020bd61d58b6) | `inject_mescal.m` 增加 WeatherDaemon 使用的同步 `+[AMSMescal signatureFromData:type:bag:error:]` 转发；注入列表包含 `Weather`、`WeatherWidget` 和 `com.apple.weatherkit.authservice`。提交说明写明 `weatherd` 当时未列入，且该提交尚未在手机运行 |
| [`a5f7bae`](https://github.com/oosexgang/hakios-xnu-kernel/commit/a5f7baeb48293d39a309268551478fafc69cdada) | 加入本机 `sapd` 和资产构建，供注入库在 `127.0.0.1:8099/sign` 取签名。项目和 `sapd` README 记录签名用于 Weather 预报和 WeatherKit token，未给出新城市首帧耗时或组件空缓存验收 |

在公开可见的 HakiOS 默认分支中，没有发现修改 `raceDelayTimeIntervals`、`WeatherDataCacheReadConfig.allowsMissingProducts` 或补写 unavailable 标记的代码。其路径是让签名请求成功，使第一路请求不再因 `-42184` 立即失败；这样正常请求可在竞速等待之前返回。状态恢复补丁适用于上次已成功保存的城市，不能处理新城市首次查询。

### 8.2 UniXNU

| 范围 | 已公开的处理 |
|---|---|
| [`UniXNU-sheng` PR #224](https://github.com/UniXNU/UniXNU-sheng/pull/224) | 为 macOS 27.3 的 `Weather`、`WeatherWidget` 加入 `vmm-hide`，让 VFX 保留 Metal Tier-2 argument-buffer 编码，修复 3D 云层渲染。它属于图形路径，没有改天气查询、认证或缓存 |
| [`NativeMetal` PR #81](https://github.com/UniXNU/NativeMetal/pull/81) | 修复 Weather/VFX 的 argument buffer、FP16 除法、AIR lowering 等渲染问题，同样属于图形路径 |
| [`Mrioosts/UniXNU-fuxi` `36235ff`](https://github.com/Mrioosts/UniXNU-fuxi/commit/36235ff22589cec7e352bccf01a7d8611fee769f) | 在 iOS 27 的 fuxi 设备上把 AMS Mescal 签名转到 `/mescal-sign`，优先本机 `127.0.0.1:8099`，其次其他本机中继；注入补丁加入 `Weather`、`weatherd`、`WeatherWidget`、`Stocks` 等进程。设备记录标记为硬件验证 `Podcasts/Weather loading via Mescal relay` |
| [`Mrioosts/UniXNU-fuxi` `f7d95cc`](https://github.com/Mrioosts/UniXNU-fuxi/commit/f7d95ccadba5166d6590cdcf520b735c98d717f0) 与 [`3adb9fd`](https://github.com/Mrioosts/UniXNU-fuxi/commit/3adb9fd659481f97c0177092ce57aa547e4e775b) | 把 Mescal 签名改为设备内 `fuxi-sapd`，记录硬件验证纯设备签名和 App Store 流程。相关设备记录同时记录 Weather 加载，但没有公开查询耗时、组件冷缓存或后续刷新数据 |

在 fuxi 的公开代码和记录中没有发现 `allowsMissingProducts`、Weather 缓存 unavailable 标记或竞速延迟修改。UniXNU 的 [Nuwa 设备记录](https://github.com/UniXNU/UniXNU/blob/main/docs/devices/nuwa-pubglite55.md) 在 2026-12-19 仍把主屏 “Weather widget Weather Unavailable” 标为独立的 service-data 问题，应用启动与桌面组件数据需要分别验收。

### 8.3 对本项目的含义

1. HakiOS 和 UniXNU fuxi 都把主问题放在 `AMSMescal` 签名失败上。签名成功后，第一路请求正常返回，4 秒竞速延迟通常不会出现在首屏关键路径；我们没有看到它们专门优化竞速数组。
2. HakiOS 额外处理了 iOS 27.2 的 Weather 状态恢复，使已保存城市和动态背景在冷启动时立即显示；该方案需要按具体系统构建逐指令移植，不能直接套用到 23G90。
3. 公开上游没有给出 WeatherWidget 使用不完整缓存的产品方案。UniXNU Nuwa 的记录仍把组件无数据作为独立服务数据问题，和本项目的缓存产品集合结论一致。
4. 上游实现依赖本机签名服务与目标进程注入，属于已验证的签名改接路线；本项目若要采用，需要先满足当前项目的安全与发布边界。仅启动 `sapd` 仍不足以复现上游效果。

