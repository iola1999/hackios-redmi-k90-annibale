# S12 天气系统真机基线（2026-12-21）

范围：XNU 12377 内核 `12377-fb-overlay7`、原版 iOS 26.6.2（23G90）和当前用户态辅助盘。五轮都只启动现有内核与根盘，未修改代码。设备结束在 `xnuloader` 空闲态。

## 1. 轮次与观察

| 轮次 | 采集范围 | 观察 |
|---|---|---|
| `12377-fb-overlay7-s12-baseline` | `Weather`、`WeatherWidget`、`weatherd`、`com.apple.weatherkit.authservice` 的 default 日志 | 主程序打开后显示 4° 的现有预报，打开瞬间为 `--` |
| `12377-fb-overlay7-s12-narrow` | 上述进程，按 `AMSMescal`、`AMSFairPlay`、`CloudKit`、`WeatherData`、`Timeline`、`NoWeatherData` 等关键词筛选 | 主程序经 CloudKit 取数并缓存；同轮桌面组件显示「天气不可用」 |
| `12377-fb-overlay7-s12-widget` | 仅 `WeatherWidget` 的完整 default 日志 | 组件执行 `getTimelines`，进入 `WeatherDataService Sending request`，约 30 秒后 watchdog 取消 |
| `12377-fb-overlay7-s12-widget-debug` | `WeatherWidget`、`weatherd`、`com.apple.weatherkit.authservice` 的 default 与 debug 日志 | 组件选择在进程内认证，发送请求后没有继续进入 AMS 签名路径；授权服务的 XPC 连接也没有在组件日志中出现 |
| `12377-fb-overlay7-s12-widget-stack` | `WeatherWidget` 的 debug 日志，组件请求期间执行 `spindump` | 主任务和 WeatherCore location 队列都阻塞在 CoreLocation 的 XPC/等待链；随后 `getTimelines` watchdog 取消 |

## 2. 主程序

`kernel-12377-fb-overlay7-s12-narrow/run/s049.log`：

- 第 3454 行记录 `Fetched weather for location from CloudKit`；第 3466～3486 行记录 metadata、小时、日、当前天气等缓存写入。
- 第 3549～3577 行记录第二次 `WeatherDataService` 请求、`AMSFairPlayGetHardwareInfo` 返回 `-42184`、`AMSMescal` 返回 `AMSErrorDomain Code=12`、`Ignoring error found during request racing`。
- 第 3594 行之后仍有组件/其他请求日志；主程序截图 `weather-2s.png`、`weather-8s.png` 显示预报，首次打开瞬间为 `--`。这轮可以确认 CloudKit 取数成功，无法把显示数据归因为 K90 `sapd` 签名成功。

## 3. 桌面组件

`kernel-12377-fb-overlay7-s12-widget/run/s037.log`：

- 第 3772 行记录 `chronod` 对 `weather.widget` 的 `getTimelines(1)` watchdog fired；第 3817～3818 行记录 `Reload failed; 0 retries remaining`、`CHSErrorDomain 1050`。
- 第 6293～6294 行显示 `AuthService` 选择 `This is a weather process so authenticate in process`。
- 第 6320 行显示 `WeatherDataService Sending request with User Agent=WeatherKit_WeatherWidget_iOS_Version 26.6.2 (Build 23G90)`；同一轮 `WeatherWidget` 日志没有记录 `AMSMescal`、`AMSFairPlayGetHardwareInfo` 或带签名结果的响应。
- `home-after-weather.png` 和 `home-after-debug.png` 均显示「天气不可用」。主程序在同一次开机中已经显示并缓存 CloudKit 数据，组件仍未交付有效时间线。

`kernel-12377-fb-overlay7-s12-widget-debug/run/s015.log` 的 debug 采集进一步显示：

- 第 7270～7271 行仍选择进程内认证；
- 第 7306 行发送 WeatherKit 用户代理请求后，没有后续 `WeatherDataService` 完成记录；
- 设备在一轮中反复记录 `com.apple.kvsd` 的 `No such process`，随后组件请求在 `chronod` watchdog 处取消。`kvsd` 是 `com.apple.syncdefaultsd` 的 Mach 服务，当前打包器有意排除该作业，且 `mkjobs.py` 记录其 23G90 启动会因 nil 路径异常退出；这里只记录相关性，尚未证明它是请求挂起的唯一原因。

`s12-widget-stack` 在组件进程仍运行时执行 `spindump 390 1 10`，原始报告只保留在本机临时目录。主 Swift Task 从 `WidgetKit` 进入 `WeatherWidget` 后停留在 CoreLocation、Foundation、XPC 和 CFRunLoop 等待链；另一条 `com.apple.weatherCore.LocationManager.locationActivityQueue` 也在 CoreLocation 调用链上等待。该时刻没有捕获到 `WeatherDataService` 或 WeatherKit 网络帧。等待点因此落在位置获取/授权链，不能把组件 watchdog 直接归因于 WeatherDataService，也不能归因于 SAPd。

同轮 `s037.log` 的 `locationd[297]`（第 5433 行起）之后又出现 `locationd[298]`（第 5975 行起），表明该轮组件启动期间定位服务发生过进程变化。进程变化原因与定位授权状态尚未核对，不能直接当作组件请求挂起的最终原因。

## 4. 结论

- 主程序当前仍是本地 `-42184` 后走 CloudKit；主程序显示预报不能作为 SAPd 签名成功的验收。
- 组件在最初的样本中没有走到 AMS 签名方法。进程栈在 CoreLocation 等待链时捕捉到的是 `input26-service` 运行时改写 HID 注册属性字典后触发的 `locationd` 崩溃；§6 已修复该问题并复测。
- 现有 `sapd` 未进入这两条实际请求；把 `sapd` 启动或让主程序显示数据都不能解释组件 watchdog 失败。
- 本轮没有修改代码，没有启用 FairPlay 绕过或系统权限变更，设备已回到 `xnuloader`。

## 5. 下一步

1. 使用 §6 的输入服务修正复测主程序和组件，确认 `locationd` 保持单 PID，并记录组件是否越过 CoreLocation 进入 WeatherDataService。
2. 对组件失败后的完整缓存标记建立矩阵，确认当前天气、小时、日预报可用时仍缺少哪些 unavailable 标记。
3. SAPd 签名链仍保持独立依赖；只有出现可关联的 AMS 请求、签名结果和实时预报响应后，才能进入签名路径验收。

## 6. 2026-12-21 组件定位等待的根因修正

`kernel-12377-fb-overlay7-s12-widget-stack` 的 `spindump` 只表明当时主任务和 `WeatherCore.LocationManager.locationActivityQueue` 阻塞在 CoreLocation 等待链。后续 `reuse-s12-location-crash` 在同一内核、同一用户态和 WeatherWidget 定位请求下取得 `locationd` 崩溃报告。

- 17:39:54 的 `.ips` 报告为 `EXC_CRASH`、`SIGABRT`，异常原因是 `-[__NSDictionaryM value]: unrecognized selector sent to instance`；17:29:53 的较早报告为同一调用点的 `EXC_BAD_ACCESS`。
- 崩溃线程为 `com.apple.CoreMotion.MotionThread`。调用点位于 `CLIoHidInterface` 的 `Apply all dirty device properties`，沿调用链经过 `CLAccessoryNotifier::numberOfSpectatorsChanged`、`CLSPU` 和 `WeatherCore` 的 CoreLocation 回调。
- 日志中 `input26: motion shake property service=0x11e0303c0 type=18` 说明 CoreMotion 把 `Shake` 属性以 CFDictionary 写入虚拟陀螺仪服务。`input26-service` 把传给 `IOHIDVirtualServiceClientCreateWithCallbacks` 的注册属性字典直接保存，运行期 `service_set_property()` 又在锁外改写同一个可变字典；该字典同时被 HID 注册和动态属性读取使用。
- 修正把注册属性改为只读快照，运行期属性单独存入受锁保护的 `dynamic_properties`，`service_copy_property()` 先在动态表中读取并在锁内 `CFRetain`。修改文件为 [`input26_service.c`](../../hackios-xnu-userland/userland/src/services/input26_service.c) 和宿主回归 [`test-input26-motion.py`](../../hackios-xnu-userland/tools/tests/test-input26-motion.py)。
- 五个 input26 宿主测试通过，用户态编译通过；新辅助盘中的 `input26-service` SHA-256 为 `869e83c188373437caedd436ced02c6ed54b72364f3adb5f7c9bf17ebb70efd3`，镜像回读与构建目录逐字节一致。

## 7. 修正后的真机结果

`kernel-12377-fb-overlay7-s12-input26-props` 使用修正后的辅助盘，同一内核、同一系统卷和同一 Wi-Fi 环境。

| 观察 | 结果 |
|---|---|
| 主程序天气 | 打开后显示“我的位置／萧山区／3°”，有逐小时和十日预报；截图 `run/prop-check.png` |
| 定位服务 | `locationd` 保持 PID 71，无新增崩溃报告；主程序打开天气后仍存活 |
| 组件画面 | 桌面天气组件仍显示“天气不可用” |

`kernel-12377-fb-overlay7-s12-widget-only` 只转发 WeatherWidget 的 os_log，避免 weatherd 的 debug 日志覆盖环形日志。

| 事件 | 日志结果 |
|---|---|
| 定位 | `CoreLocation fetch was successful` 多次出现，且 `locationd` 保持 PID 70，18 点后没有新增 `locationd` 崩溃报告 |
| 认证 | `WeatherDataService Starting to generate JWT token request` 后，`AMSFairPlayGetHardwareInfo` 返回 `-42184`，`AMSMescal` 返回 `AMSErrorDomain Code=12` |
| 请求重试 | WeatherDataService 记录 `Retrying: false` 和 `Request failed`，随后尝试读取旧缓存 |
| 缓存数据 | 成功读取 `currentWeather`、`hourlyForecast`（24 条）和 `dailyForecast`（10 条）；`nextHourForecast` 命中显式 unavailable 标记 |
| 缓存缺口 | `airQuality`、`weatherChange`、`weatherAlerts` 同时缺少数据和 unavailable 标记，日志为 `Cache miss ... (unexpected)`；主程序同一缓存中也缺少 `dataNotice` 的 unavailable 标记 |
| 最终画面 | 扩展调用仍被 `chronod` 的会话 watchdog 取消，桌面显示“天气不可用”；`run/final-widget.png` |

主程序上一轮 `kernel-12377-fb-overlay7-s12-narrow` 的 `s049.log` 也显示同一缓存缺口：CloudKit 写入 metadata、274 条小时预报、11 日预报、当前天气和 weatherComparisons，并标记 nextHourForecast unavailable，但没有写出 airQuality、dataNotice、weatherAlerts、weatherChange 的 unavailable 记录。

## 8. 当前边界与下一步

- `locationd` 的崩溃已定位并修正；组件现在能够完成定位并进入 WeatherDataService，不再把组件失败归因于 CoreLocation 等待。
- 组件请求失败的直接原因是本机缺少可用的 FairPlay 硬件信息，`AMSFairPlayGetHardwareInfo=-42184` 在进程内发生；`sapd` 未参与该请求，启用或启动 `sapd` 不会改变这条日志。
- 即使主程序已经从 CloudKit 写入当前、小时和日预报，组件仍要求请求产品集合中的每个缺失产品带有显式 unavailable 标记；缺少标记时 WeatherDataService 把已有数据判为不完整缓存。
- 下一步需要在不修改系统权限和不绕过 FairPlay 的前提下，确定原生 WeatherDaemon 写入 unavailable 标记的合法入口。若没有可用入口，保留该平台依赖并只验收已完成的定位修正、主程序 CloudKit 预报和缓存读取事实。
- 设备已通过 `respin.py --stop` 返回 `xnuloader`；本轮未启用系统权限变更、FairPlay 绕过或未验证的网络代理。

## 9. 运行时网络与缓存策略

`reuse-s12-appconfig` 轮通过共享容器读取 `group.com.apple.weather` 的 `Library/Caches/AppConfiguration`，解出 `weather2ConfigRequest` 中的 gzip JSON。以下均为该次开机的实际值，不记录容器 UUID 和用户字段。

| 配置 | 实际值 |
|---|---|
| 顶层 `network.requestRacingEnabledV2` | `true` |
| 顶层 `network.raceDelayTimeIntervals` | `[4]` |
| 顶层 `network.attemptTimeoutTimeIntervals` | `[8]` |
| 顶层 `network.maxRetryCount` | `5` |
| `namedNetworkConfigurations` | 只有 `weatherd`；没有 `Weather` 或 `WeatherWidget` |

所以 `Weather` 和 `WeatherWidget` 使用通用配置，两路请求按设计相隔 4 秒；批 27 的 4.2035～4.2086 秒区间与 4 秒配置相符，剩余约 0.20 秒属于调度和日志采样误差。该配置来自 `weather-edge.apple.com/v1/configs` 的远程响应，没有发现公开的按进程覆盖设置。

缓存策略方面，`WeatherDaemon` 的 `WeatherDataCacheReadConfig.allowsMissingProducts` 默认由短构造器清零；WeatherWidget 当前经 WeatherKit 的七产品 `cachedWeather` 重载读取缓存，实际仍以 `Cache miss ... (unexpected)` 拒绝缺失产品。CloudKit 回退仅请求 `currentWeather`、`forecastNextHour`、`forecastHourly`、`forecastDaily`、`historicalComparisons`，因此 cache 中没有其他产品的服务端状态。

该轮没有修改远程配置缓存、系统组件、数据库或权限，结束时设备已退回 `xnuloader`。
