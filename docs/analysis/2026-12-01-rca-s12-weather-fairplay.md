# S12 天气预报加载延迟与桌面组件无数据（2026-12-21 复核）

适用于 K90、iOS 26.6.2（23G90，iPhone18,3）。[系统待办 S12](../backlog/system.md) 仍未关闭。[执行设计](../plan/2026-12-20-s12-mescal-forwarding-design.md) 列出离线复核步骤、修改条件和验收方法。

## 1. 结论

- 主程序在点选新城市后加载预报。§18 的两路请求都在本地报错，先后相隔约 4.20 秒。框架等到两路都失败后决定不再重试，随后走 CloudKit，约 1.6 秒后取得数据。应用自报加载 6.579906 秒。城市联想另计，见 §15。
- 组件最初的 CoreLocation 等待来自 `locationd` 在 CoreMotion/HID 回调中的崩溃。`input26-service` 运行时改写 HID 注册属性字典触发该崩溃；修正后 `locationd` 保持单 PID，组件完成定位并进入 WeatherDataService，见 §24。
- 组件取得位置后，WeatherDataService 生成本地 JWT 签名时收到 `AMSFairPlayGetHardwareInfo=-42184`。它随后成功读到当前天气、24 条小时预报和 10 日预报，但请求集合中的 `airQuality`、`weatherChange`、`weatherAlerts` 缺少显式 unavailable 标记，缓存整体仍被判为未命中。
- 两个进程都有本地硬件信息读取失败的记录。原版服务在 K90 上能否完成正常认证仍待验证。当前有资料支持的工作包括检查缓存复用、核对刷新调度和复测首帧。各项结果分开登记。

## 2. 现象与已有记录

本次从两份历史原始日志复核事件顺序，并读取本地系统卷的实际可执行文件、共享缓存与打包产物。12 月 1 日的笔记在 `out/rca-2026-12-01/s12/notes.md`。引用日志只保留轮次、行号、静态错误和相对时间。

## 3. 已确认的现象

`s1d` 留存的 `run/returned.log` 可复核定位成功、`-42184`、`Retrying: false` 和 `noWeatherData`。早期笔记引用的 `run/cmd-1.log` 在本次检查时未找到。两份材料不能计为两次独立复现。

## 4. 推测

[平台服务记录](2026-11-27-fairplay-appstore-feasibility.md)与本地硬件信息失败相符。仅凭 `-42184` 无法区分硬件、服务启动和客户端内部的具体失败点。组件缺少主程序声明的 CloudKit 容器，尚无同一请求被 CloudKit 明确拒绝的记录。

## 5. 已排除的原因

`s1d` 中 `chronod` 相关报错没有挡住这次扩展运行和定位。后续是否重新调度仍需独立验证。批 27 主程序的本地错误早于预报响应，缺少把这段等待归因于 DNS 或传输层的依据。

## 6. 处理范围

分别看城市联想、详情预报、桌面时间线和后台下载。主程序显示温度时，先区分本地缓存、CloudKit 和实时预报来源。

## 7. 缺口

原始样本缺少运行时生效的网络配置、与请求对齐的首个含温度画面，以及主程序写入后同一城市的组件读取结果。详见 §23。

## 8. 轮次与产物

以下文件相对于 `docs/progress/evidence/k90auto/`，仅存于本地。行号按原始换行符计，解码失败的行也保留。

| 样本 | 文件 | SHA-256 前缀 |
|---|---|---|
| 主程序 | `kernel-12377-b27-b5r83/weather-search-oslog-b5r83.log` | `2da757921288194e` |
| 桌面扩展 | `kernel-12377-b28r3-s1d/run/returned.log` | `f0e6353130e3b07d` |

两轮 `manifest.json` 中 `ramdisk.sha256` 与 `pack.root_sha256` 各自相符。`b5r83` 的内核与辅助盘摘要前缀为 `370d5a260f4a`、`46857dc16c33`，`s1d` 为 `481ff89a9836`、`0286b4db05ab`。两份 `pack.jobs_effective` 均列出执行设计 §4 的六项作业。清单只验证名称，不能推断两轮作业内容相同。两轮涉及不同进程、场景和载荷，无法据此归因于单一变量。

## 9. weatherd 后台 URLSession 唤起

23G90 原版 `weatherd` 声明 `LaunchEvents` 下的 `com.apple.nsurlsessiond-events`，以 `LaunchOnDemand` 让后台会话完成时拉起 `weatherd`。打包重建该字典时漏掉了此声明。已仅为 `weatherd` 保留原版事件。宿主回归使用内置样本和 23G90 原版作业，均确认单独的作业 plist 与 launchd 缓存保留同一声明，启动条件和其他作业不变。[打包回归](../../tools/k90auto/tests/test-package-weatherd-urlsession.py)

macOS 回环测试已验证后台下载客户端退出后，新进程用同一会话标识重新连接并收到原任务的下载和完成回调。两组分别在新进程启动前和重新连接后回复，均只有一次 HTTP 请求。macOS 测试由运行器启动新进程。K90 的自动启动结果见第 16 节。`weatherd` 的实际唤起与原厂天气的 `-42184` 签名失败需分别验证。

## 10. 旧时钟开机的主程序与组件对照

DPU B 留机期间，桌面组件显示「天气不可用」，天气主程序打开后可见预报。打开前 weatherd 和 nsurlsessiond 均已运行，未观测到可关联到同一后台任务的请求结果和回调。这个样本无法区分预报来自缓存还是实时响应。该轮墙钟慢约 42 分钟。随后使用刷新 UTC 的静默基线，桌面组件仍显示「天气不可用」，主程序仍可见预报；预报来源未确认。此前已通过请求日志确认 Mescal `-42184` 和组件无 CloudKit 备用授权；本轮画面观察不改变这项结论。[USB 时钟记录](2026-12-01-rca-p18-ntp-clock.md#12-复用载荷中的旧-usb-启动时间)

## 11. 上游请求签名方案

[上游对照](2026-12-01-upstream-review.md#31-fairplay-天气签名与小组件)记录了其他版本的实验。上一版据方法名和导出符号推断 23G90 的实际请求路径，缺少调用方和同一请求的运行记录。上游目标与 K90 的系统版本、配置和启动方式需分别验收。

## 12. 12 月 6 日桌面复查

K90 冷启动时 Wi-Fi 尚未关联，天气主程序显示无法联网。随后 `en0` 取得 IPv4，默认路由经 `en0`，主程序再次打开后显示已保存城市的逐小时和十日预报；桌面组件仍显示「天气不可用」。本轮没有关联到预报请求的返回，主程序预报的数据来源未确认。

`weatherd` 和 `nsurlsessiond` 在打开主程序前均已运行。原版 `weatherd` 后台 URLSession 条目再次通过打包检查，真机的按需唤起与回调尚未验证。

23G90 的 `WeatherDaemon` 引用了 `AMSMescal`，缓存中也能找到 `com.apple.weatherkit.authservice` 的引用。已有[签名路径分析](2026-11-08-issue-reassessment.md#36-天气签名与-unfairplay-参考范围)覆盖生成令牌请求的 Mescal 分支。移植前仍需在真机关联发起签名的进程、请求返回和组件刷新。后台 URLSession 回调使用独立的受控下载验收，不能用主程序已显示的预报判定。

## 13. 23G90 真机签名与后台会话对照

`weather-oslog` 轮保留系统日志原有的隐私遮蔽，同时采集主程序、组件、`weatherd` 和 WeatherKit 认证服务。Wi-Fi 默认路由已走 `en0`。组件与主程序各自在调用 `AMSFairPlayGetHardwareInfo` 时收到 `-42184`，随后报 `AMSErrorDomain Code=12`。组件放弃重试，回到桌面后仍显示「天气不可用」。认证服务在同轮启动，也记录了一条 Mescal 校验日志，但尚未和组件的失败请求关联。

`urlsession-identity` 轮的 `nsurlsessiond` 拒绝了命令行探针及第一次注册应用探针，日志给出的原因是无法识别客户端的 bundle ID。客户端收到 `NSURLErrorDomain/-1`，回环服务器未收到后台请求。

`reuse-urlsession-registered` 轮使用 [回环下载工具](../../tools/k90auto/tests/test-background-urlsession.py)，将探针注册为普通应用并签入与其 bundle ID 同名的 `application-identifier`。应用以 mobile 身份保持运行，前台和后台会话各完成一次本机回环请求，均收到 HTTP 200、预期的 14 字节与成功完成回调。测试应用随后卸载。

[weatherd 打包回归](../../tools/k90auto/tests/test-package-weatherd-urlsession.py)仍通过。真机回环已验证活进程接收后台回调，跨进程交付结果见第 16 节。

## 14. 查询延迟的测量范围

批 27 从点选结果开始观察，原始日志和精度复核见 §18、§21。联想列表与点选后的预报预览分别计时。

第 13 节复现了本地错误，该轮没有重新测量两路请求间隔。

Apple 公开的 [WeatherKit REST API](https://developer.apple.com/documentation/weatherkitrestapi/request-authentication-for-weatherkit-rest-api) 可供独立应用或组件使用。请求使用开发者账户签发的令牌。原厂天气组件仍使用系统私有接口，本轮未验证它能否接入开发者授权的数据源。

## 15. 城市联想与预报预览分别计时

`reuse-desktop-after-pdc-info` 轮在 Wi-Fi 默认路由就绪、基带关闭后输入 `Oslo`。按最后一个字母的抬手时间对齐内核录屏：第 52 帧在 523.4 毫秒时显示上一段输入的候选；第 59 帧在 668.4 毫秒时显示更新后的奥斯陆候选。结果是否来自缓存未核实。

点选挪威奥斯陆后，约 1.86 秒时录屏仍显示没有温度的预报页，稍后的截图已显示温度、逐小时和十日预报。逐帧缓冲先写满，未采到第一帧有数据的画面。这次点选的精确加载时间未知；既有武汉样本的请求计时见第 14 节。

`12377-weather-recording-city-timing-clean` 轮用连续录屏复测伯尔尼：从输入框显示完整的 `Bern` 到对应候选出现约半秒。从点选候选的抬手到首个显示温度的录制帧为 6.74 秒。同轮没有请求日志，无法区分预报来自缓存或网络，也无法按请求阶段拆分这 6.74 秒。桌面组件仍显示「天气不可用」。

录屏复测前修复了一个采集故障：设备文件经 outbox 导出后，录屏查询仍从 loader 的共享槽取地址，主机因此读到了导出的文件。内核现在从帧缓冲的描述符及录制头读取地址和长度；开始新录制时才重新发布录制地址。已在 [k90auto 长录屏说明](../../tools/k90auto/README.md#10-长录屏) 记录触控和对时的入口。

最终内核冷启动后，先经 outbox 导出 572 字节的系统版本文件，再安排桌面滑动并录屏。返回 48 帧，视频可解码，采集和编码日志无错误。退出搜索界面后，Wi-Fi 默认路由仍有效，桌面组件仍显示「天气不可用」。测试全程关闭基带。

## 16. K90 后台下载唤起新进程

在 `reuse-desktop-cmcc-settled` 留机轮使用 [回环探针](../../tools/k90auto/tests/test-background-urlsession.py) 复测。基带关闭，启动载荷 SHA-256 前缀 `3154a309bdd2`，内核 `d31cdb309c46`。

- 回环服务器收到第 1 号任务的 HTTP 请求后暂缓响应。客户端回桌面时自行退出。运行器确认原 PID 已消失，才通知服务器返回 HTTP 200。
- 系统自动启动新的 mobile 进程，UIKit 交付同一个后台会话标识。新进程重连后收到第 1 号任务的原始 14 字节、成功完成回调，并调用系统提供的事件完成处理程序。
- 同一载荷的前台及活进程后台回调也通过。测试应用均已卸载，Wi-Fi 默认路由复查通过。

从真机读回 `weatherd` 作业 plist 和 launchd 缓存，两处均有以 `com.apple.weatherd` 为 `ClientIdentifier` 的原版 `LaunchOnDemand` 声明。自动唤起实测覆盖普通应用的 UIKit 回调。仍需在 `weatherd` 未运行时取得一笔由它提交的后台下载，核对完成事件、进程启动和任务交付。本轮未改变天气签名或预报加载时间。

## 17. 本机 sapd 签名服务

12 月 8 日在用户态仓库加入 [`userland/src/sapd`](../../hackios-xnu-userland/userland/src/sapd/README.md)，签名引擎为 ipatool v2.7.0 的 `internal/sap` 加 Unicorn 2.1.4，服务结构参考 HakiOS `tools/sapd`（第 11 节），源码为本仓自行编写。

- `k36` 轮把构建产物推送到 `/private/var/annibale-sapd` 并前台启动，日志为 `listening on 127.0.0.1:8099` 和 `SAP session ready in 4.262s`，与 Apple 端点的 SAP 握手在设备上完成。
- 用 Go 1.26 构建的版本启动即退出，信号为 `SIGILL`，出错指令是 `runtime.procyieldAsm` 中的 `mrs x1, cntfrq_el0`：本机内核在 EL0 拦截该寄存器。构建脚本默认改用 go1.25.5，它的自旋只用 `YIELD`。iPhone 内核是否允许 EL0 读取 `CNTFRQ_EL0`、`CNTVCT_EL0`，本机是否需要对齐，待核。
- 未完成：设备上还没有发出过 `POST /sign` 请求；天气主程序、组件与 WeatherKit 认证服务把 Mescal 签名转给 `sapd` 的部分未实现，首版转发草稿按 AMS 的 Swift async 符号做 dyld interpose，未构建验证，没有入库；`sapd` 未纳入开机自启。同轮桌面的天气组件仍显示「天气不可用」。
- ipatool v2.7.0 的 `sap.Signer` 在 `Sign` 和 `Close` 内使用同一互斥量，关闭会等待正在执行的签名完成；现有 `sapd` 不会因这些调用产生内存并发破坏。服务层仍会在关闭旧 signer 时让排队请求收到 closed 错误并触发一次重建，并发验收应记录这个行为。

## 18. 23G90 天气请求路径的静态还原

[批 27](../progress/2026-11-28-batch27-weather-air-bo-cache.md#3-线-3新城市天气查询延迟拆分定位) 的 `Weather` 日志可以按下表复核。`WeatherDaemon` 是框架名。独立进程 `weatherd` 只在此次采样中留下 6 条 `APSConnection` 清理记录，均早于点选。该结论限于这个采样窗口。

| 行号 | 观测 | 解释 |
|---|---|---|
| 10874、10929～10930 | 禁用过期数据的缓存查询未取得可用结果，插值也失败，转到 WDS | 天气请求发生在缓存查询之后 |
| 10933～10946 | 第一路启动，记录 `8.000000` 的请求超时设置、本地 `-42184`、`AMSErrorDomain Code=12` 和 `Ignoring error found during request racing` | 仍在等待另一路，未见这次尝试耗尽 8 秒 |
| 15194～15214 | 第二路启动，打印的资源描述与第一路一致，启动标识不同。超时设置仍为 `8.000000`，再次报相同类型的错误 | 两条竞速错误日志使用同一父请求标识 |
| 15215、15217 | 同一父请求记录 `Retrying: false` 和 `Request failed` | 这次竞速结束，没有启动下一轮普通重试 |
| 15219～15231 | 预报子集出错，随后有 `Received Weather Data from Service` 和 `Should fetch weather data from CloudKit because of an unknown error` | 前一句不足以判定 WDS 成功。后一句直接给出回退分类 |
| 16441～16450 | 取回 CloudKit 记录，解压后使用插值的当前天气 | 起止两条 `CKFetchRecordsOperation` 的操作标识相同，容器为 `com.apple.weather.fallback` |
| 16452～16498、16542 | 日、小时、当前天气等缓存写入日志，随后允许读取过期数据。应用报告 `User witnessed 6.579906s of loading` | 已看到应用层缓存动作，跨进程可见性仍需核对 |

整份日志有 8 条 `-42184` 和 6 条 `Upload service failed to sign`。预报窗口只取两次与 `WeatherRequest`、本地错误和竞速分支相邻的失败。第 15446 行的上传 `401` 不能归到预报请求。父请求、每路请求、本地错误和 CloudKit 操作分别有自己的标识。不同标识之间按上下文关联，有并发歧义时保留未知。

## 19. 请求竞速、退避和超时

使用 `tools/dsc/dsc.py`（内核子模块）读取 23G90 arm64e 共享缓存。下列地址均未加运行时偏移。静态结果解释了各项配置怎样传递；§19.3 补充了 2026-12-21 从设备共享缓存文件读取的运行值。

### 19.1 按进程选择配置

| 位置 | 反汇编结果 |
|---|---|
| `WeatherCore` 的 `AppConfigurationSettingsProvider.networkConfiguration`，`0x1cc37e1ec` | `0x1cc37e290`、`0x1cc37e298` 调用 `NSProcessInfo` 的 `init`、`processName`。两个选择器引用分别为 `0x1e782a790`、`0x1e782aa50` |
| `0x1cc37e30c` 至 `0x1cc37e354` | 按 `0x50` 字节步长比较 `namedNetworkConfigurations` 的名称。匹配时在 `0x1cc37e3ec` 取该项的网络配置，未命中时在 `0x1cc37e39c` 读取通用 `network` |
| `0x1cc37e468` 调用 `0x1cc37e504` | 两条路径都进入 `WDSClientConfiguration.init(networkConfiguration:)`。竞速间隔与退避间隔在 `0x1cc37e584`、`0x1cc37e5f8` 分别调用 `Duration.seconds(Double)`，在 `0x1cc37e668` 进入 WDS 构造器 |
| `NetworkConfiguration.init`，`0x1cc41a934` | 仅就可选参数缺省的构造分支，竞速开关为假，间隔数组取 `__swiftEmptyArrayStorage`。`0x1cc5a48e0` 的内嵌 JSON 没有顶层 `network` 或 `namedNetworkConfigurations`。其他配置、缓存与运行时选择仍可能影响结果 |

`Weather` 与 `WeatherWidget` 可选中不同配置。命名项查找使用进程名。应用组、bundle ID 和进程名要分开记录。只凭构造器、默认 JSON 或未找到浮点常量，都无法断定 4.20 秒的具体配置来源。

### 19.2 配置字段和错误处理

`WeatherDaemon` 的 `WDSClientConfiguration` 构造器在 `0x1b85758ec`，各 getter 在 `0x1b85758a0` 至 `0x1b85758e4`。

| 结构偏移 | 字段 | 用途 |
|---|---|---|
| `+0x00`、`+0x08` | `isRequestRacingEnabled`、`raceDelayDurations` | 竞速开关及启动间隔，来源字段含 `raceDelayTimeIntervals` |
| `+0x10`、`+0x11`、`+0x12` | `shouldRetry503Errors`、`shouldRetryTimeOutsAndLostNetworkConnectionErrors`、`shouldRetryInvalidAuthorizationErrors` | 三类重试条件 |
| `+0x18`、`+0x38` | `maxRetryCount`、`retryBackoffDurations` | 额外重试次数及退避时间 |
| `+0x20`、`+0x28`、`+0x30` | `tokenTimeoutTimeInterval` 的值与可选标志、`attemptTimeoutTimeIntervals` | 获取令牌和单次尝试的超时分别配置 |

- **竞速判定**。`0x1b84b0ef4` 尝试转换成 `WDSNetworkError`。类型引用从 `0x1b865ac20` 经 `0x1b867d94e`、`0x1f263f2b0` 指到协议描述符 `0x1b86783e8`。转换失败或协议表 `+0x28` 的布尔结果为假时，控制流汇合到 `0x1b84b1114`，日志引用在 `0x1b84b120c`。另一方向在 `0x1b84b1340` 引用 `Short circuiting request race`。日志只区分这两个结果，无法分辨进入等待分支的两个条件。
- **重试判定**。`0x1b84b0bdc` 调用 `0x1b85754e4`，后者在 `0x1b8575590` 起读取三个开关。`0x1b84b0d3c` 引用 `Retrying:`。网络错误检查在 `0x1b84c6d40` 读取 `NSURLErrorDomain`，随后比较 `-1001` 和 `-1005`，还会检查 `userInfo`。`0x1b84b0a80` 引用 `Delaying request`，属于另一个记录点。
- **批 27 的判断**。两次均进入等待分支，只有一次普通重试决定，结果为假。未发现对应的 `Delaying request`。§19.3 的应用配置含 `raceDelayTimeIntervals=[4]`，与两路间隔 4203.955～4208.635 ms 相符。让本地错误更快返回仍不会跳过竞速等待。

### 19.3 2026-12-21 运行时配置核对

从 `group.com.apple.weather` 共享容器的 `Library/Caches/AppConfiguration` 只读复制二进制 plist，解出其中的 `weather2ConfigRequest` Keyed Archive，再解压 `gzippedConfigurationData` 得到实际 JSON。容器 UUID、配置标识和用户字段未写入仓库。

| 配置位置 | 运行值 |
|---|---|
| 顶层 `network` | `requestRacingEnabledV2=true`、`raceDelayTimeIntervals=[4]`、`raceDelayTimeInterval=4`、`attemptTimeoutTimeIntervals=[8]`、`tokenTimeoutTimeInterval=10`、`retryBackoffTimeIntervals=[0,2.5,5,10]`、`maxRetryCount=5` |
| 顶层 `network` 重试条件 | `shouldRetry503Errors=false`、`shouldRetryTimeOutsAndLostNetworkConnectionErrors=false`、`shouldRetryInvalidAuthorizationErrors=true` |
| `namedNetworkConfigurations` | 只有 `weatherd` 一项，`requestRacingEnabledV2=false`；没有 `Weather` 或 `WeatherWidget` 项 |

`Weather` 与 `WeatherWidget` 的进程名没有命名覆盖，按 §19.1 读取通用 `network`。因此主程序两路请求的发起点由配置规定相隔 4 秒；历史日志的 4.20 秒区间中约 0.20 秒为调度、日志采样和计算误差。该值来自 Apple 的远程 AppConfiguration，不是设备嵌入 JSON 或公开用户设置。

## 20. 主程序回退与组件缓存

### 20.1 WeatherKit 的回退条件

`WeatherKit` 决定是否尝试 CloudKit。`WeatherDaemon` 中 `0x1b8552b38`、`0x1b8552f90` 与 `0x1b8608ce4` 分别引用拉取、取得记录和使用插值天气的日志。仅在回退判断、实际操作和结果均可关联时，才记录为回退成功。

| `WeatherKit` 日志引用 | 判断 | 判据 |
|---|---|---|
| `0x242019d84`、`0x24201a0cc` | 未知错误、其他错误允许尝试 | 返回真分支 `0x24201a0fc`。批 27 命中未知错误 |
| `0x242019cc0` | 请求错误分支拒绝回退 | `0x242019c44` 和 `0x242019c54` 比较 `statusCode` 的 401 和 400 |
| `0x242019ea4` | 授权错误分支拒绝回退 | 该分支返回假。仅凭底层错误描述无法判断外层分类 |
| `0x24201a014` | 所查网络错误分支拒绝回退 | `0x242019f5c` 和 `0x242019f70` 比较 `code` 的 −1009 和 −999，转到返回假分支 |

`WeatherCore.CloudKitFallbackConfiguration` 还包含启用标志、最大距离和地点更新间隔。`WeatherDaemon` 在 `0x1b860831c` 有关闭细粒度存储时跳过缓存的日志。一次回退有结果，仍需检查后续写入、读取和数据时效。

### 20.2 两个可执行文件的权限

从 `private/var/staged_system_apps/Weather.app` 读取实际 Mach-O。主程序和扩展的 `CFBundleVersion` 均为 `1318`，都直接链接 `WeatherKit`、`WeatherCore`、`WeatherDaemon`。`System/Library/AppPlaceholders` 只有占位资源，权限核对使用实际可执行文件。

| 声明 | `Weather` | `WeatherWidget` |
|---|---|---|
| `com.apple.security.application-groups` | `group.com.apple.weather` | 同组 |
| `com.apple.private.security.storage.Weather`、`com.apple.security.network.client` | 均为真 | 均为真 |
| `com.apple.developer.icloud-services` | 包含 `CloudKit` | 无该键 |
| `com.apple.developer.icloud-container-identifiers` | 数组包含 `com.apple.weather.fallback` | 无该键 |
| `com.apple.security.exception.mach-lookup.global-name` | 包含 `com.apple.weatherd.database` 等天气服务 | 此数组中未见同类天气服务 |

`com.apple.weather.fallback` 是容器数组的成员。共享应用组提供了核对缓存复用的理由。实际数据库、访问结果、产品集合和过期策略仍需逐项对齐。权限声明本身无法证明本地连接成功或服务端拒绝。

### 20.3 组件为什么读取了 19 次缓存

`s1d` 第 9237 行定位成功。第 9241～9247 行只有一条启动记录，随后本地失败、`Retrying: false`、请求失败。第 9248 行进入普通 `Timeline` 的旧缓存分支。第 9250～9272 行共 19 条 `About to fetch cached weather data`，`startTime` 均相同。第 9273～9276 行依次记录取数失败、`noWeatherData`、确定错误刷新策略、返回错误时间线。

扩展二进制 SHA-256 前缀 `36b9a89370412aa7`。使用 `otool -tvV` 跟踪分支，结合 `__auth_stubs` 和 `dyld_info -fixups` 核对下列调用。

| 位置 | 逻辑 |
|---|---|
| `0x1000dfd44`、`0x1000e0294` | 普通时间线的旧缓存尝试与失败日志。`Accessory - Timeline` 和 `Snapshot` 有独立日志，不能合计 |
| `0x10006a38c`、`0x10006a448` | 迭代编号从 0 开始，小时范围的结束参数从 24 开始 |
| `0x10006a57c` 至 `0x10006a58c` | `WeatherQuery.hourly(relativeTo:start:end:)` 接收 `start = end - 24` 与 `end`。首组参数为 `(0, 24)`，末组为 `(-18, 6)`，端点是否包含在返回结果中未核实 |
| `0x10006a674` | 调用七项产品的 `WeatherService.cachedWeather`，对应共享缓存 `0x24201dea4`。调用前分别取得当前、分钟、小时、日、空气质量、变化和预警查询。返回类型是可选的 `Result` |
| `0x10006a75c` 至 `0x10006a790` | 未取得结果时，迭代编号加一，结束参数减一，减到 5 时停下。完整遍历为 24 到 6，共 19 个窗口。成功和异常另有退出路径 |

实测次数与遍历上限一致。19 次属于本地缓存查询，无法据此认定有 19 次网络请求或整个数据库为空。即使主程序已显示温度，组件请求的产品组合、相对小时范围与新鲜度仍可能不匹配。

### 20.4 错误时间线怎样刷新

`0x100008a7c` 引用错误条目策略日志。`0x100008ad0` 检查错误枚举，定位拒绝分支有独立日志并在 `0x100008b64` 返回 `.never`。普通错误路径在 `0x100008ae0` 调用 `0x100006dbc`。

- `0x1000070e8` 通过 `0x1001233f8` 取 `Calendar.Component.minute`，`0x10000712c` 传 5，`0x10000713c` 调用 `Calendar.date(byAdding:value:to:wrappingComponents:)`。
- 成功时 `0x1000073e8` 调用 `TimelineReloadPolicy.after(_:)`，日期计算失败时 `0x10000722c` 取 `.atEnd`。这两处和 `.never` 分别经 `0x100121a68`、`0x100121a70`、`0x100121a78` 绑定。
- `s1d` 记录到 `noWeatherData` 和返回错误时间线。日志没有给出实际回调时间。五分钟是普通错误路径建议的刷新时间，系统调度可能推迟。`chronod` 的启动配置和正常预报的刷新配置要分别核对。

## 21. 历史计时的精度

`oslog` 行没有独立的单调时间戳。用相邻内核 `tl:` 行的微秒值估算打印间隔。下表按输出顺序计算，异步输出、跨线程交错与日志缓冲都会影响估算。区间只描述相邻采样点，无法保证事件本身落在区间内。

| 事件 | 前后两条 `tl:` 的行号 | 时间标记（µs） |
|---|---|---|
| 第一路启动 | 10914、10941 | 1006402242、1006405215 |
| 第一次进入竞速等待 | 10941、10947 | 1006405215、1006405659 |
| 第二路启动 | 15193、15200 | 1010609170、1010610877 |
| CloudKit 操作开始 | 15230、15233 | 1010613700、1010613893 |
| CloudKit 操作结束 | 16440、16460 | 1012214987、1012238383 |

- 第一次进入等待至第二路启动，按后事件的前标记减前事件的后标记，得到 4203.511 ms。反向选取外侧标记得到 4205.662 ms。两路启动之间估算为 4203.955～4208.635 ms。
- CloudKit 操作开始至结束按相同方法得到 1601.094～1624.683 ms。两段合计约占应用自报加载时间的 88%。新路径自身仍有耗时，不能直接预报能节省多少秒。
- 第一次请求签名起止之间没有足够的独立时间点。批 27 的亚毫秒数和第二路 3 ms 只能保留为旧估计。两路均先报本地错误，没有相应预报 HTTP 响应记录。其他网络活动与此并存。
- 第 8812 行 `tl: p 1` 为按下，第 8903 行 `tl: p 3` 为抬手，相隔 64.174 ms。第 16901 行 `tl: S` 的时间 1012562379 µs 是图形缓冲区导入记录。按下到此相差 7277.665 ms。邻近 `tl: v` 也没有标识帧内容。批 27 所列 7.28 秒缺少可确认温度的对应画面。首个含温度画面的可用样本见 §15，伯尔尼约 6.74 秒。

事件定义见内核子模块 `xnu/files/bsd/sys/annibale_input.h`、`xnu/files/iokit/Kernel/AnnibaleGPU.cpp` 的 `tl: S` 说明、`AnnibaleGPUMemory.inc` 和 `MiniIOMobileFramebuffer.cpp` 的输出点。地理编码、键盘动画与 GPU 记录可能重叠，不能把所有阶段相加求应用内部用时。

## 22. 修复条件与验收

执行[技术设计](../plan/2026-12-20-s12-mescal-forwarding-design.md)中的离线检查和分场景验收。`input26-service` 的 HID 属性所有权修复已通过宿主回归和真机复测，`locationd` 不再因 WeatherWidget 定位请求崩溃。剩余验收集中在原生签名、缓存产品完整性和主程序 4.20 秒竞速等待。若原生请求仍在本地失败且组件无完整缓存，首次取数继续记为未解决。

## 23. 待核事项

| 问题 | 仍缺的材料 |
|---|---|
| 4 秒竞速延迟是否有可发布修改入口 | 运行值已确认来自远程 AppConfiguration 的通用 `network`；没有找到 Weather/WeatherWidget 的命名覆盖或公开用户开关。直接改缓存文件会被远程刷新还原，不能作为发布方案 |
| 组件能否使用主程序写出的部分缓存 | 当前、小时和日预报已能读取；仍缺少 `airQuality`、`weatherChange`、`weatherAlerts` 的显式 unavailable 标记，需找到原生合法写入入口 |
| 后续刷新由谁执行 | 错误时间线建议日期、实际扩展再入、数据来源和画面。后台下载另需同一任务的交付记录 |
| 原生认证链是否可用于实时预报 | 需要可关联的 AMSFairPlay 请求、成功签名、WeatherDataService HTTP 请求和有效预报响应；当前收到 `-42184` 和 `AMSErrorDomain Code=12` |
| 真实改善幅度 | 同一场景的请求时间与首个含温度帧，以及独立的冷、热缓存对照 |

## 24. 2026-12-21 定位崩溃、缓存完整性与实现结果

### 24.1 locationd 崩溃与 input26 属性所有权

早期 `spindump` 只显示 WeatherWidget 主任务和 `WeatherCore.LocationManager.locationActivityQueue` 等待 CoreLocation。后续保留 `locationd` 崩溃报告后，可以确定其直接原因在 `com.apple.CoreMotion.MotionThread`。

| 证据 | 内容 |
|---|---|
| 异常报告 | `reuse-s12-location-crash` 中 17:39:54 的 `locationd` 为 `EXC_CRASH`、`SIGABRT`；异常原因为 `-[__NSDictionaryM value]: unrecognized selector sent to instance`。较早的 17:29:53 报告在相同调用点触发 `EXC_BAD_ACCESS` |
| 崩溃栈 | 最内层调用点位于 `CLIoHidInterface` 的 `Apply all dirty device properties`；外层经过 `CLAccessoryNotifier::numberOfSpectatorsChanged`、`CLSPU` 与 WeatherCore 的定位回调 |
| 属性输入 | `input26: motion shake property service=0x11e0303c0 type=18` 表明 CoreMotion 以 CFDictionary（type 18）写入 `Shake` 属性 |
| 所有权问题 | `input26_service.c` 把传给 `IOHIDVirtualServiceClientCreateWithCallbacks` 的可变属性字典继续作为动态属性存储，`service_set_property()` 在锁外修改，`service_copy_property()` 同时读取 |

修正把注册属性归为只读快照，运行期属性写入独立的 `dynamic_properties`；读写由同一互斥量保护，`service_copy_property()` 在锁内保留返回值。该修改不改变事件格式、服务 usage、ReportInterval 语义或 `sapd` 路径，详见[真机验证 §6](../progress/2026-12-21-s12-weather-device-baseline.md#6-2026-12-21-组件定位等待的根因修正)。

五个 input26 宿主回归、用户态编译和辅助盘镜像回读均通过。修正版 `input26-service` SHA-256 为 `869e83c188373437caedd436ced02c6ed54b72364f3adb5f7c9bf17ebb70efd3`。

### 24.2 修正后的天气组件链路

修正版在 `kernel-12377-fb-overlay7-s12-input26-props` 中保持 `locationd` 单 PID；主程序打开天气后显示“我的位置／萧山区”的 3° 预报。`kernel-12377-fb-overlay7-s12-widget-only` 只采集 WeatherWidget 日志，结果如下。

| 阶段 | 可复核日志 |
|---|---|
| 定位 | `CoreLocation fetch was successful` 多次出现；`locationd` 保持 PID 70，18 点后无新增崩溃报告 |
| 认证 | `WeatherDataService` 开始生成 JWT 后，记录 `AMSFairPlayGetHardwareInfo` 返回 `-42184`，`AMSMescal` 返回 `AMSErrorDomain Code=12` |
| 请求收敛 | WeatherDataService 记录 `Retrying: false` 和 `Request failed`，随后进入旧缓存尝试 |
| 缓存 | 成功读取 `currentWeather`、24 条 `hourlyForecast` 和 10 条 `dailyForecast` |

组件画面仍为“天气不可用”。该结果消除了 CoreLocation 等待，并把剩余失败点收敛到本地签名和缓存产品完整性；`sapd` 没有出现在这条组件请求中。

### 24.3 缓存产品集合为何仍被拒绝

主程序进入 CloudKit 回退时只请求 `currentWeather`、`forecastNextHour`、`forecastHourly`、`forecastDaily` 和 `historicalComparisons` 五项，缓存因此只包含这些数据，并把 `forecastNextHour` 标为 unavailable。`airQuality`、`weatherChange`、`weatherAlerts` 没有请求，也没有对应的 unavailable 记录。

WeatherDataService 把“没有数据也没有 unavailable 记录”判为异常缓存缺失。组件日志中的 `Cache miss for airQuality (unexpected)`、`Cache miss for weatherChange (unexpected)` 和 `Cache miss for weatherAlerts (unexpected)` 与逻辑一致。`nextHourForecast` 有 unavailable 记录，日志标为 expected。

因此，主程序写入与组件读取已经连到同一缓存，问题落在产品集合完整性。修复方向只能来自 WeatherDaemon 的原生写入入口或带有效授权的请求；直接修改数据库、伪造 unavailable 记录或绕过 FairPlay 认证都不作为实现方案。

### 24.4 缓存读取策略与可用接口

`WeatherDaemon` 导出 `WeatherDataCacheReadConfig.allowsMissingProducts`（getter `0x1b85e2ab0`，结构偏移 `0x1a`）。四参数构造器 `0x1b85e35c0` 及 `0x1b85e35dc` 会把偏移 `0x19`、`0x1a` 两个布尔值清零，默认拒绝缺失产品；只有一个更长的构造器显式接收该参数。

WeatherKit 也导出 `WeatherServiceCaching.Options.allowsMissingProducts`（`0x2420b68ec`）和 `WeatherServiceCacheReadConfig.allowsMissingProducts`。WeatherWidget 可执行文件的动态绑定没有引用该选项；其调用目标是 `WeatherKit.WeatherService.cachedWeather` 七产品泛型重载 `0x24201dea4`。该轮真实日志对缺少 unavailable 记录的产品打印 `Cache miss ... (unexpected)`，表明当前调用路径没有启用该选项。共享配置、用户偏好和已导出 WeatherCore 设置中没有找到控制该参数的公开开关。

WeatherDaemon 还导出 `WeatherDataService.insertIntoCache(requestUrl:responseJson:)`、`DataUnavailable.write(to:)` 和 `WeatherDataStore` 的 unavailable 只读属性。这些接口要求有效的请求 URL、服务响应或原生存储上下文；当前没有服务端响应可提供，不能据此补写 unavailable 记录。

## 25. 2026-12-25 根因收尾与真机验收

反编译 23G90 共享缓存中的 `WeatherDaemon` 与 `AppleMediaServices` 查明签名入参契约：

- `WDSJWTAuthenticatorService`（`0x1b8562e7c`）传给 `WDSJWTMescalSigner.sign(data:bundleIdentifier:)`（`0x1b857b70c`）的 `data` 是原始 UTF-8 JSON 请求体 `{"bundleId":"<bundleId>"}`（`Weather` 32 字节、`WeatherWidget` 39 字节、`com.apple.maps.destinationd` 经认证服务 42 字节）。
- `WDSJWTMescalSigner.sign` 的异步闭包（`0x1b857ba5c`～`0x1b857bbe8`）先通过 `CryptoKit.Insecure.SHA1`（`0x1a937a0e8`、`0x1a9327378`、`0x1b85c8f78`、`0x1a9327a6c`）计算 20 字节 `SHA-1` 摘要，再以 `type=1`（`-[AMSMescalFairPlay exchangeData:error:]` `0x1933bcdf0` 选定 `sapVersion=200`）和 `AMSBag("appstored","1")`（`0x1b857b61c`）调用 `AMSMescal.signature(fromData:type:bag:)`（`0x19339a864`），最终由 `-[AMSMescalFairPlay signData:error:]`（`0x193425898`）将这 20 字节原样送入 FairPlay `SAPSign`（`_Fc3vhtJDvr`）。
- 进程内入口接管在跳过原异步闭包时若直接发送原始 JSON，Apple `https://weatherkit.apple.com/v3/token` 校验摘要不匹配返回 `HTTP 401 Unauthorized`（`mescal2` 轮）。`libannibale-mescal.dylib` 补齐 `CC_SHA1` 20 字节摘要计算后，三进程签名均通过服务端校验。

打包与两轮真机验收（内核 `12377-unixnu5`，默认开启 `MESCAL=1`，详情与改写登记见 [S12 设计 §11](../plan/2026-12-20-s12-mescal-forwarding-design.md#11-天气签名本机化方案已定进程内就地改写)）：

- **启动卷内置与发版合规**：因内核末尾到 `RESIDENT_RD_OFFSET`（128 MiB）之间的 `root.apfs` 窗口上限为 36.77 MiB，`userland/build.sh`（`FLASHBOOT=1`）将剔除宿主编译路径的 `sapd` 编入启动卷 `flashboot.apfs` 的 `/bin/sapd`（运行期为 `/private/preboot/bin/sapd`，启动卷总大小 4.6 MiB，上限 64 MiB）；`tools/release/build-release.py` 随包附带 Unicorn（GPL-2.0）与 ipatool（MIT）许可证并自动生成完整对应源码包 `hackios-k90-vX.Y.Z-sapd-src.tar.gz`。
- **已有缓存冷启动与搜新城市（`mescal3` 轮）**：冷启动未打开主程序时，`sapd` 7.03 秒就绪，`WeatherWidget`（39 -> 20 -> 501 字节）取得 `/v3/token` `HTTP 200` 并实时拉回缓存 `currentWeather`、24 条 `hourlyForecast`、10 条 `dailyForecast`、`airQuality`、`weatherAlerts`、`weatherChange` 及 `nextHourForecast` unavailable 标记，主屏小组件直接显示实时温度与天气现象；主程序 17 个实时预报请求全部 `HTTP 200`，交互测试搜索新城市立即返回结果。
- **全新空缓存首次连网自动拉取（`mescal4` 轮）**：清空 `/private/var/annibale-sapd` 后冷启动，连上 Wi-Fi 后 `/private/preboot/bin/sapd` 在 47.7 秒内从 Apple 官方更新包按固定偏移拉取并按 SHA-256 校验落盘全部 4 个 `CoreFP` 资产文件至 `/private/var/annibale-sapd/sapd-home`，随即完成 SAP 握手，整轮零进程重启。
