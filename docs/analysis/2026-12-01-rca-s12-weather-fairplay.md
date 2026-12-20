# S12 天气签名、组件无数据与查询延迟根因分析（2026-12-01，2026-12-20 静态分析更新）

跟进：docs/backlog/system.md S12。适用版本：分支 k90-port 当前工作树。分析范围：23G90 共享缓存静态反汇编、导入/导出表与宿主 codesign 权限对比。旧轮逐条出处见 `out/rca-2026-12-01/s12/notes.md`；第 18～23 节为 2026-12-20 增补的静态分析。

## 1. 结论

s1d 轮的 WeatherWidget 在定位成功后报告本地签名所需硬件信息获取失败（`-42184`），最后返回 `noWeatherData`。主程序的签名权限包含 CloudKit 与 `com.apple.weather.fallback`；扩展缺少这两个键。

2026-12-20 的 23G90 静态分析补齐了数秒延迟的组成：`WeatherDaemon` 在首个 Mescal 请求本地失败后，按 `WDSClientConfiguration.raceDelayDurations` 等待约 `4.2035 s` 才启动第二路请求；第二路再次以 `-42184` 失败后，主程序通过 `com.apple.weather.fallback` 拉取 CloudKit 数据，耗时 `1.6013 s`。这一轮没有新的真机测量，时间数据沿用批 27 的 `b5r83` 记录。

Safari 刷新问题不参与此处判断。

## 2. 现象与已有记录

关键新证据：宿主 codesign 提取系统卷内 Weather 主程序与 WeatherWidget.appex 内嵌权限逐一对比（此前批 29 只有推断）；s1d 原始日志逐行失败链（日志含真实坐标与区县名，notes 只写结论不抄数值）。chronod 的 bssendp/persona 报错实证不阻塞。

## 3. 已确认的现象

s1d 的 cmd-1.log 有 CoreLocation fetch was successful、-42184、Retrying: false 和 noWeatherData。宿主用 codesign 读取当前系统卷 Weather、WeatherWidget 的嵌入权限，只有 Weather 声明 com.apple.weather.fallback 及 CloudKit。mkjobs.py 的 DENY 列出 fairplayd.H2。

## 4. 推测

此次本地签名失败与系统服务缺失相符。权限差异约束了组件使用主程序兜底容器的能力，尚无本轮对同一请求的服务端返回。

## 5. 已排除的原因

「chronod/persona 报错阻塞」——实证不阻塞，排除。

## 6. 处理范围

按当前系统配置保留签名失败与组件缓存未命中的记录。主程序及组件应分别验收。

## 7. 缺口

需要将下一次失败与对应的组件、签名阶段及缓存结果关联。其它应用的普通 HTTP 成功不覆盖这一步。

## 8. 轮次与产物

本次静态排查记录在 `out/rca-2026-12-01/s12/notes.md`，含 `com.apple.weather.fallback` 权限核对。

## 9. weatherd 后台 URLSession 唤起

23G90 原版 `weatherd` 声明 `LaunchEvents` 下的 `com.apple.nsurlsessiond-events`，以 `LaunchOnDemand` 让后台会话完成时拉起 `weatherd`。打包重建该字典时漏掉了此声明。已仅为 `weatherd` 保留原版事件。宿主回归使用内置样本和 23G90 原版作业，均确认单独的作业 plist 与 launchd 缓存保留同一声明，启动条件和其他作业不变。[打包回归](../../tools/k90auto/tests/test-package-weatherd-urlsession.py)

macOS 回环测试已验证后台下载客户端退出后，新进程用同一会话标识重新连接并收到原任务的下载和完成回调。两组分别在新进程启动前和重新连接后回复，均只有一次 HTTP 请求。macOS 测试由运行器启动新进程。K90 的自动启动结果见第 16 节。`weatherd` 的实际唤起与原厂天气的 `-42184` 签名失败需分别验证。

## 10. 旧时钟开机的主程序与组件对照

DPU B 留机期间，桌面组件显示「天气不可用」，天气主程序打开后可见预报。打开前 weatherd 和 nsurlsessiond 均已运行，未观测到可关联到同一后台任务的请求结果和回调。这个样本无法区分预报来自缓存还是实时响应。该轮墙钟慢约 42 分钟。随后使用刷新 UTC 的静默基线，桌面组件仍显示「天气不可用」，主程序仍可见预报；预报来源未确认。此前已通过请求日志确认 Mescal `-42184` 和组件无 CloudKit 备用授权；本轮画面观察不改变这项结论。[USB 时钟记录](2026-12-01-rca-p18-ntp-clock.md#12-复用载荷中的旧-usb-启动时间)

## 11. 上游请求签名方案

HakiOS 的 `sapd` 用 Unicorn 在设备本机运行 x86 CoreFP 组件，配套 AMS 转发库用于天气主程序、组件和 WeatherKit 认证服务。它处理请求签名，与后台 URLSession 唤起和 App Store 应用的 DRM 页面解密分开。K90 尚未移植该实现。23G90 的天气主程序、组件与认证服务均链接 AMS；23G90 的 Mescal 初始化器使用 64 位枚举参数，上游适配器把该参数声明为对象。现有日志只确认主程序及组件各自收到签名失败。两者调用的公共 AMS 入口，以及认证服务是否参与，仍待确认。上游适配器还短路了 Private Access Token 流程，不能直接整体移入。构建前须核对 Unicorn 静态链接产物和 Apple 二进制资源的分发条件。[上游对照](2026-12-01-upstream-review.md#31-fairplay-天气签名与小组件)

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

[批 27 的计时](../progress/2026-11-28-batch27-weather-air-bo-cache.md#3-线-3新城市天气查询延迟拆分定位)从点选城市结果开始。应用内部加载用时 6.58 秒；第一次 Mescal 签名不到 1 毫秒就失败，`RequestRacing` 隔 4.20 秒才发起第二次尝试，随后走 CloudKit。4.20 秒发生在预报加载阶段，城市联想列表的响应时间未覆盖。

第 13 节复现了签名错误，该轮未重新测量等待时长。上游 `sapd` 替换的是服务请求签名，K90 未接入。组件获取真实预报、后续刷新及查询耗时仍需在签名可用后分别验收。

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

## 18. 23G90 天气请求路径的静态还原

本轮对 23G90 共享缓存中的 `WeatherDaemon`、`WeatherCore` 与 `AppleMediaServices` 做了符号化反汇编。`Weather.app` 和 `WeatherWidget.appex` 负责发起搜索与时间线刷新，实际请求、JWT 获取和签名都在 `WeatherDaemon.framework` 内完成。`weatherd` 是独立守护进程，现有真机日志中它只记录 `<APSConnection>` 清理，不承担交互式搜城和组件取数。

调用链如下：

```text
Weather / WeatherWidget
  -> WeatherDaemon.WeatherDataService
  -> WeatherDaemon.WDSClient
  -> WDSJWTAuthenticatorService.generateToken(for:endpoint:)
  -> WDSJWTMescalSigner.sign(data:bundleIdentifier:)
  -> AppleMediaServices.AMSMescal.signature(fromData:type:bag:)
  -> AppleMediaServices.MescalFairplaySession.signData(_:bag:logKey:)
  -> AMSFairPlayGetHardwareInfo
  -> -42184 (本地硬件信息失败)
```

这张链按导出符号和失败日志组织出逻辑路径；最后两个箭头由 Swift 元数据和协议派发完成，尚未由连续 call edge 证明。

关键地址与证据：

| 模块 | 入口或字符串 | 静态位置 | 作用 |
|---|---|---|---|
| `WeatherDaemon` | `WDSJWTAuthenticatorService.generateToken(for:endpoint:)` | `0x1b85627cc` | 生成 JWT 请求，构造 `X-Apple-ActionSignature` |
| `WeatherDaemon` | `WDSJWTMescalSigner.sign(data:bundleIdentifier:)` | `0x1b857b70c` | 返回 `TeaFoundation.Promise<Foundation.Data>` 的签名入口 |
| `WeatherDaemon` | `X-Apple-ActionSignature` | `0x1b8667110` | JWT 请求头名称 |
| `WeatherDaemon` | `WDSClientConfiguration` 初始化 | `0x1b85758ec` | 请求竞速、超时、重试和退避配置 |
| `WeatherDaemon` | `Short circuiting request race due to error...` | `0x1b866bd90` | 竞速的错误短路分支 |
| `WeatherDaemon` | `Retrying: ... due to error...` | `0x1b866bdf0` | 请求重试日志 |
| `WeatherDaemon` | `Delaying request ... after iteration ...` | `0x1b866be60` | 请求延迟与重试迭代日志 |
| `WeatherDaemon` | 竞速与重试函数中的字符串引用 | `0x1b84b0d3c`、`0x1b84b1340` | 读取 `WDSClientConfiguration` 的三个重试布尔项并调度请求 |
| `WeatherCore` | `NetworkConfiguration` 初始化 | `0x1cc41a934` | 远端配置中的网络参数模型 |
| `WeatherCore` | `AppConfigurationSettingsProvider.networkConfiguration` | `0x1cc37e1ec` | 把 App 配置转换为 `WeatherDaemon.WDSClientConfiguration` |
| `AppleMediaServices` | `static AMSMescal.signature(fromData:type:bag:)` | `0x19339a864`，async function pointer `0x193af3c00` | Swift 扩展提供的异步 Mescal 签名入口 |
| `AppleMediaServices` | `MescalFairplaySession.signData(_:bag:logKey:)` | `0x19339a8fc`，async function pointer `0x193af3a28` | Mescal 会话的签名实现 |
| `AppleMediaServices` | `AMSFairPlayGetHardwareInfo` 日志串 | `0x193b9e5da` | 本地 FairPlay 硬件信息获取失败日志 |
| `AppleMediaServices` | AMS Mescal 本地失败分支 | `0x19339a804` | 解析硬件信息结果并按错误码返回，未进入天气 HTTP 请求 |

`WeatherDaemon` 的导出表给出 `WDSJWTMescalSigner.sign(data:bundleIdentifier:)` 的 mangled 名 `_$s13WeatherDaemon18WDSJWTMescalSignerC4sign4data16bundleIdentifier13TeaFoundation7PromiseCy0J04DataVGAL_SStKF`，返回类型为 `TeaFoundation.Promise<Foundation.Data>`。AMS 侧的异步入口和实现符号分别位于 `0x19339a864` 与 `0x19339a8fc`。这两处符号解决了先前“AMS 具体方法未知”的缺口，但从 Promise 到 Swift async 的最后几个间接跳转由元数据和协议派发完成，本轮没有把 `WeatherDaemon` 到 AMS 的调用闭合成一条连续 call edge。

`WeatherDaemon` 的导入表确认它链接 `AppleMediaServices`，并引用 `OBJC_CLASS_$_AMSMescal`；`WeatherCore` 的导入表同时包含 `AppleMediaServices`、`CloudKit` 与 `WeatherDaemon`。因此天气主程序和组件共用同一套 WDS 请求、JWT 和 Mescal 签名实现。

## 19. 4.20 秒等待的配置来源

23G90 的 `WeatherDaemon.WDSClientConfiguration` 明确定义了以下字段：

| 字段 | 静态位置 | 语义 |
|---|---|---|
| `isRequestRacingEnabled` | 构造器 `0x1b85758ec`，getter `0x1b85758a0` | 是否同时向多个端点发起请求竞争 |
| `raceDelayDurations` | getter `0x1b85758a8` | 每一路请求相对前一路的启动延迟数组 |
| `shouldRetry503Errors` | getter `0x1b85758b0` | HTTP `503` 是否重试 |
| `shouldRetryTimeOutsAndLostNetworkConnectionErrors` | getter `0x1b85758b8` | 超时和网络断开是否重试 |
| `shouldRetryInvalidAuthorizationErrors` | getter `0x1b85758c0` | 授权失效是否重试 |
| `maxRetryCount` | getter `0x1b85758c8` | 最大重试次数 |
| `tokenTimeoutTimeInterval` | getter `0x1b85758d0` | JWT 获取超时 |
| `attemptTimeoutTimeIntervals` | getter `0x1b85758dc` | 单次请求尝试的超时数组 |
| `retryBackoffDurations` | getter `0x1b85758e4` | 重试退避数组 |

`WeatherCore.AppConfigurationSettingsProvider.networkConfiguration` 从远端 App 配置读取 `NetworkConfiguration`，再经 `WDSClientConfiguration(networkConfiguration:)`（`0x1cc37e504`）转换成上述结构。

- `NetworkConfiguration` 的字段包含 `isRequestRacingEnabled`、`raceDelayTimeIntervals`、`shouldRetry503Errors`、`shouldRetryTimeOutsAndLostNetworkConnectionErrors`、`shouldRetryInvalidAuthorizationErrors`、`maxRetryCount`、`tokenTimeoutTimeInterval`、`attemptTimeoutTimeIntervals` 与 `retryBackoffDurations`。
- 这些参数来自配置。本轮在 `WeatherDaemon` 与 `WeatherCore` 的静态数据段未找到 `4.2 s` 常量，`4.2035 s` 由批 27 的真机日志给出。

批 27 的真机日志显示，第一次 Mescal 签名在不到 `1 ms` 内返回 `-42184`，没有发出天气 HTTP 请求；`RequestRacing` 仍等待 `4,203.5 ms` 后启动第二路，第二路在约 `3 ms` 内再次失败。静态代码解释了这一行为：竞速函数按 `raceDelayDurations` 预排后续请求，并在错误分支中检查重试配置；`Short circuiting request race due to error` 分支没有在这次运行中生效。具体的错误分类映射仍需在编码前从该函数完整恢复，当前可以确认 `-42184` 在本地失败阶段发生，网络栈和天气服务器没有参与这次等待。

## 20. 主程序与组件的结局差异

宿主 `codesign` 读取的 23G90 权限如下：

| 权限或容器能力 | `Weather` 主程序 | `WeatherWidget.appex` |
|---|---|---|
| `com.apple.private.applemediaservices` | 有 | 有 |
| `fairplay-client` | 有 | 有 |
| `com.apple.security.network.client` | 有 | 有 |
| `com.apple.developer.icloud-services` | `CloudKit` | 无 |
| `com.apple.developer.icloud-container-identifiers` | 有，包含 `com.apple.weather.fallback` | 无 |
| `com.apple.weather.fallback` | 有 | 无 |
| `com.apple.private.cloudkit.*` | 有 | 无 |
| `com.apple.security.exception.mach-lookup.global-name` | 含天气数据、通知、WeatherKit、`weatherd.database` 等服务 | 含 `chronoservices`、`routined` 等，未含天气数据服务 |

主程序在 WDS 请求失败后仍能通过 `com.apple.weather.fallback` 的 CloudKit 容器取数，缓存命中或回退成功时界面可以显示预报。组件没有 CloudKit 服务和容器声明，失败后只能读取本地天气缓存；缓存为空时，`WeatherTimelineProvider` 返回 `.noWeatherData`。组件日志中的 `failed to fetch weather data or get cached data ... returning .noWeatherData` 与 `failed to fetch or interpolate fresh weather data ... trying old cached data first` 对应这两条路径。

组件的 `fairplay-client` 只允许它调用 AMS 的 FairPlay/Mescal 客户端接口，不能补齐 CloudKit 授权。主程序有 CloudKit 权限，组件没有，这个差异是同一签名失败得到不同用户结果的原因。签名失败之前，两者都经过 `WeatherDaemon` 的同一签名入口。

## 21. 6.58 秒加载的延迟账本

[批 27 的 `b5r83` 轮](../progress/2026-11-28-batch27-weather-air-bo-cache.md#3-线-3新城市天气查询延迟拆分定位)从城市点选到详情页首帧的总耗时为 `7,277.7 ms`，Weather 内部加载计时为 `6.579906 s`。按现有日志拆分如下：

| 阶段 | 实测耗时 | 是否依赖签名 | 说明 |
|---|---:|---|---|
| 触控响应与收起键盘 | 约 `320 ms` | 否 | 交互层 |
| `geod` 两跳反地理编码 | 约 `726 ms` | 否 | 第一跳复用连接 `52 ms`，第二跳新建连接、TLS 与响应约 `674 ms` |
| 本地 SQLite 反地理编码缓存遍历 | 约 `7 ms` | 否 | 未命中 |
| 第一次 Mescal 签名 | `< 1 ms` | 是 | `AMSFairPlayGetHardwareInfo` 返回 `-42184`，未发包 |
| 请求竞速等待 | `4,203.5 ms` | 是 | 第二路请求按 `raceDelayDurations` 延后启动 |
| 第二路 Mescal 签名 | 约 `3 ms` | 是 | 再次返回 `-42184` |
| CloudKit 兜底拉取 | `1,601.3 ms` | 否 | `CKFetchRecordsOperation`，使用天气主程序的 `com.apple.weather.fallback` 容器 |
| 本地缓存读取与详情页首帧构建 | `347 ms` | 否 | `CKAsset` 读取、VFXScene 与上屏 |

这张账本表明，耗时主要来自签名失败后的竞速等待和 CloudKit 兜底，天气主机名的 DNS、TCP 建连与 QUIC 回退不在关键路径上。现有日志记录的 DNS 为 `0–11 ms`、TCP 建连为 `3–7 ms`，也无法解释 `4.20 s` 的固定等待。

## 22. 修复路径、预期收益与验收条件

正确的修复目标是让 WDS JWT 请求在本地拿到可用的 Mescal 签名，避免第一次请求以 `-42184` 结束。这样第一路请求成功返回后，请求竞速可以按首成功结果结束，固定 `4.2035 s` 等待和后续 CloudKit 兜底都应消失。主程序与组件的签名入口相同，转发实现必须同时覆盖 `Weather` 和 `WeatherWidget`；WeatherKit 认证服务是否参与同一条签名链，仍需按真实请求日志确认。可直接执行的注入钩子、`sapd` 接口和构建步骤见[Mescal 转发详细设计](../plan/2026-12-20-s12-mescal-forwarding-design.md)。

`sapd` 已在 K90 上完成 `4.262 s` 的 SAP 会话建立。首轮验收必须区分两种状态：

- 冷启动且 `sapd` 尚未完成握手时，签名转发可能把 `4.20 s` 竞速等待替换成约 `4.26 s` 的本机 SAP 建链等待，用户感知改善有限。
- `sapd` 在后台预热完成后再发起天气请求时，签名应接近本机毫秒级，才可能获得预期的数秒级下降。

验收需要同时记录：

| 场景 | 观测项 | 通过条件 |
|---|---|---|
| 主机签名可用性 | `sapd` 日志的 `SAP session ready`、`signed ... in ...` | 会话建立完成，连续签名返回 200 与原始签名字节 |
| 主程序新城市搜索 | 点选城市到首帧、`WeatherDaemon` 请求日志 | 第一次 WDS 请求签名成功，不再出现第二次 `-42184` 重试，整体耗时减少约 `4.2 s` 或更多 |
| 主程序缓存命中 | 已保存城市的冷启动与重复打开 | 不触发签名连接或请求竞速，耗时与现状不回归 |
| 组件首次刷新 | `WeatherWidget` 日志、时间线结果 | 不再返回 `.noWeatherData`，缓存为空时也能取得真实预报 |
| 组件后续刷新 | 后台 URLSession 唤醒、`nsurlsessiond` 与 `weatherd` 关联 | 任务完成事件、进程唤起和组件刷新分别有记录 |
| 失败与回退 | 断网、SAP 失败、签名拒绝 | 主程序按原逻辑回退 CloudKit；组件返回错误时间线，不崩溃 |

禁用 `RequestRacing`、虚构 CloudKit 权限或扩大超时只能改变等待位置，无法恢复签名，不能作为修复方案。

## 23. 待核事项

| 待核项 | 当前边界 |
|---|---|
| `raceDelayDurations` 的运行时取值 | 代码确认了配置结构和竞速等待路径，`4.2035 s` 来自批 27 实测；服务器下发的具体数组值仍需在设备上读取 App 配置或增加不涉及隐私的配置日志 |
| `WDSJWTMescalSigner` 到 AMS 的间接调用边 | 已定位 `static AMSMescal.signature(fromData:type:bag:)` 与 `MescalFairplaySession.signData(_:bag:logKey:)` 两个精确符号；Swift 元数据和协议派发把中间跳转拆成多段，尚需恢复完整的连续调用图 |
| 组件和主程序的请求竞速差异 | 两者共用 `WeatherDaemon`，组件是否使用更短的时间线超时或不同的请求数量尚未实测 |
| WeatherKit 认证服务是否参与 | 现有日志只看到认证服务的 Mescal 校验记录，未关联到同一次天气取数 |
| 冷启动 `sapd` 与首请求的最短总耗时 | 需要分别测量 SAP 会话已就绪和未就绪时的签名耗时，确认预热策略是否必要 |
