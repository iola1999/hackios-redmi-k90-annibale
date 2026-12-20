# S12 天气 Mescal 转发详细设计（2026-12-20）

跟进：`S12`（[系统待办](../backlog/system.md)）。适用版本：XNU 12377（`k90-port`）+ 原版 iOS 26.6.2（`23G90`，iPhone18,3／V57AP，arm64e）。文档性质：只读静态分析与实施规格，未改动代码，未操作真机。

## 1. 目标、边界与结论

目标是在 `Weather`、`WeatherWidget` 和 `com.apple.weatherkit.authservice` 进程内，把 AMS 请求的 Mescal 签名交给本机 `sapd`，让 WDS 第一次请求就得到可用的 `X-Apple-ActionSignature`。预期结果是 `-42184`、`RequestRacing` 的 `4.2035 s` 等待和主程序 CloudKit 兜底不再出现在正常路径；组件缓存为空时也能拿到真实预报。

本设计不修改 WDS、WeatherDaemon、WeatherKit 的业务代码，不在系统二进制上打补丁，不伪造签名，不改变 CloudKit 兜底。实现范围仅包含一个新的注入库、`sapd` 的启动与就绪接口、构建打包和验收工具。

当前静态结论：

- `WeatherDaemon.WDSJWTMescalSigner.sign(data:bundleIdentifier:)` 返回 `TeaFoundation.Promise<Foundation.Data>`，位于 `0x1b857b70c`。
- `AppleMediaServices` 同时存在 Swift 入口 `AMSMescal.signature(fromData:type:bag:)`（`0x19339a864`）和旧式 Objective-C 入口族，包括 `+[AMSMescal signatureFromData:type:bag:error:]`、`+[AMSMescal signaturePromiseFromData:type:bag:]`、`-[AMSMescalSession signData:bag:]`、`-[AMSMescalSession signData:bag:error:]`、`-[AMSMescalFairPlay signData:error:]` 和 `-[AMSMescalFairplaySession signData:bag:logKey:completionHandler:]`。[签名分析](../analysis/2026-12-01-rca-s12-weather-fairplay.md#18-23g90-天气请求路径的静态还原)
- 23G90 的 AppleMediaServices 字符串表含 `AMSMescalSession`、`AMSMescalFairPlay`、`AMSMescalFairplaySession` 及上述 selector；符号表能直接看到 `AMSMescal` 与 `AMSMescalFairplaySession` 的 ObjC class 导出，`AMSMescalSession` 和 `AMSMescalFairPlay` 按字符串与 runtime 探测处理。`AMSMescalFairplaySession` 的 completion block 类型为 `v@?<v@?@"NSData"@"NSError">`。
- `Weather` 与 `WeatherWidget` 已有天气请求权限；`com.apple.weatherkit.authservice` 的宿主 entitlements 含 `com.apple.security.network.client`、`com.apple.private.applemediaservices` 和 `fairplay-client`。三者都可以连接本机回环地址。
- `weatherd` 不在这条交互式签名链路上，不加入 Mescal 注入目标；后台 URLSession、APS 和通知继续单独验收。

## 2. 方案选择

| 方案 | 实现位置 | 覆盖范围 | 风险 | 结论 |
|---|---|---|---|---|
| A. Hook `WDSJWTMescalSigner.sign` | WeatherDaemon Swift 方法 | 只覆盖天气 WDS | Swift Promise/元数据 ABI 复杂，WeatherKit 认证服务不一定经过 | 不选 |
| B. Hook Swift `AMSMescal.signature(fromData:type:bag:)` | AppleMediaServices Swift async 方法 | 可覆盖 AMS 公共入口 | 需要精确的 async ABI 和 Swift 类型元数据，未验证 | 备用 |
| C. Hook AMS Objective-C Mescal 方法族 | AppleMediaServices ObjC runtime | 天气主程序、组件、认证服务及同进程 AMS 调用 | 需要探测 23G90 实际走哪个入口，底层 init 可能需补丁 | 主选 |
| D. 模拟 FairPlay 硬件信息 | `AMSFairPlayGetHardwareInfo` 前端 | 让原 AMS 继续执行 FairPlay | 没有真实 SAP 会话，无法产出服务端接受的签名 | 不选 |
| E. 修改 WDS 请求或 CloudKit 权限 | WeatherDaemon／ entitlements | 不产生签名 | 仍会失败或只改变等待位置 | 不选 |

选择 C 的理由是 HakiOS 已在同一条 AMS 请求签名链验证过 `AMSMescalSession`、`AMSMescal` 和 `AMSMescalFairPlay` 方法 hook，且 23G90 仍保留这些类和 selector。高层方法 hook 成功时不需要触碰 FairPlay 初始化；只有探针确认高层入口没有命中，才启用底层 init 兼容。

上游实现与 K90 的差异见[HakiOS 与 UniXNU 专题](../analysis/2026-12-01-upstream-review.md#2-hakios-toolssapd-的用途与实现)。HakiOS 的注入库在 2026-12-01 的公开提交中已有可运行的 hook 顺序，K90 需要把其中依赖旧类名、`AMSPromise` 和 `sapd` 30 秒等待的部分按 23G90 重新核对。

## 3. 总体架构

```text
Weather / WeatherWidget / com.apple.weatherkit.authservice
        |
        |  进程内加载 libannibale-mescal.dylib
        v
AMS Mescal 方法 hook
  - +[AMSMescal signatureFromData:type:bag:error:]
  - +[AMSMescal signaturePromiseFromData:type:bag:]
  - -[AMSMescalSession signData:bag:]
  - -[AMSMescalSession signData:bag:error:]
  - -[AMSMescalFairplaySession signData:bag:logKey:completionHandler:]
  - -[AMSMescalFairPlay signData:error:]
        |
        |  POST http://127.0.0.1:8099/sign
        v
/usr/local/sapd/sapd
  - /readyz  已建立 SAP 会话时返回 200
  - /sign    调用 Unicorn 中的 CoreFP SAP 引擎
        |
        v
Apple SAP setup / sign 端点
```

签名链只在目标进程内增加一次本地 HTTP 调用。`AMS` 继续负责 JWT 组装、Base64、`X-Apple-ActionSignature`、请求发送和 CloudKit 回退。`sapd` 返回的签名不缓存，不跨进程共享，不写入日志。

## 4. `sapd` 接口与生命周期

### 4.1 HTTP 契约

现有 `POST /sign` 的行为保持不变：请求体为原始字节，成功返回 `200 application/octet-stream` 和原始签名；空请求返回 `400`；超过 `1 MiB` 返回 `413`；SAP 会话或签名失败返回 `503`。

新增以下只读接口，供注入库和验收工具判断是否值得发起签名：

| 方法 | 路径 | 成功 | 失败 | 说明 |
|---|---|---|---|---|
| `GET` | `/healthz` | `200 text/plain`，正文 `ok` | 进程未监听 | 只表示 HTTP 服务在运行，不表示 SAP 会话可用 |
| `GET` | `/readyz` | `200 text/plain`，正文 `ready` | `503`，正文 `not-ready` | 只有 `signer != nil` 时成功；不得在请求处理中触发新的 SAP setup |
| `POST` | `/sign` | `200 application/octet-stream` | `400`／`413`／`503` | 只在 `/readyz` 成功后调用 |

所有响应设置 `Cache-Control: no-store`。`/readyz` 和 `/healthz` 不记录请求正文；`/sign` 只记录输入字节数、输出字节数、状态和耗时，不记录签名内容或输入内容。

### 4.2 就绪状态与并发

`sapd` 新增两个独立状态：

- `signer`：当前可用的 SAP 签名器，由现有互斥锁保护。
- `ready`：只在 `signer` 成功建立后置为真；`discard()` 重建前清零。

`/readyz` 只在 `ready` 为真时返回 200，不调用会阻塞的 `current()`。`/sign` 仍按现有 `current()` 等待最多 `2 min` 的首次握手，但注入库在调用 `/sign` 前已经检查 `/readyz`，因此正常路径不会把客户端的 `3 s` 超时耗在初始化上。

`sapd` 的 `Sign` 调用增加独立的 `signMu`：

| 操作 | 锁 |
|---|---|
| 建立或替换 signer | 现有 `mu` |
| 调用 `signer.Sign` | 新增 `signMu` |
| `/readyz` 读取 ready | 原子变量或短临界区 |

`signMu` 不能覆盖 `current()` 的初始化等待，否则并发请求会被初始化阻塞；`mu` 不能覆盖实际签名，否则重建会话时会和正在执行的签名相互等待。错误后重建 SAP 会话的重试次数保持一次，避免在天气请求上无限重试。

### 4.3 启动与资源位置

`sapd` 和资产不放入 `/annibale` 根盘。根盘是和内核一起加载的辅助盘，容量不足以容纳 SAP 资产；`sapd` 放入系统卷的 `/usr/local/sapd`：

```text
/usr/local/sapd/sapd
/usr/local/sapd/sapd-home/Library/Caches/ipatool/sap/apple-assets-v2/
  CommerceKit  CommerceCore  CoreFP  CoreFP.icxs
```

`sapd` 以 root 运行，使用 `-home /usr/local/sapd/sapd-home`，监听 `127.0.0.1:8099`。资产和二进制在系统卷上保持只读；`sapd` 的 `HOME` 只指向资产缓存，不写用户容器。

`/usr/local/sapd` 由系统卷构建步骤从本机 `SAPD_DIR` 复制。系统卷当前没有 `/usr/local` 目录，构建步骤要先创建 `sysroot/usr/local/sapd`，再复制 `sapd` 和 `sapd-home`；现有 `system26.apfs` 文件容量足以容纳约 38 MB 的 SAP 资产。`SAPD_DIR` 是构建输入，不进入 Git；Apple 资产和静态链接的 Unicorn 产物也不提交。若要分发包含 `sapd` 的镜像，必须按 GPL-2.0 提供对应 Unicorn 源码和构建说明。

`sapd` 启动时校验 `-listen` 的主机部分只接受 `127.0.0.1` 或 `::1`，其他地址直接退出。HTTP 服务不提供认证，安全边界依赖回环绑定、`1 MiB` 请求上限和不记录正文。

构建时保持 `userland/src/sapd/build.sh` 的 `GOTOOLCHAIN=go1.25.5`。Go 1.26 的 arm64 运行时自旋会读取 `CNTFRQ_EL0` 和 `CNTVCT_EL0`，K90 内核在 EL0 拦截这两个寄存器，设备上的 `sapd` 会以 `SIGILL` 退出。

## 5. LaunchDaemon 与启动顺序

新增 `/annibale/LaunchDaemons/com.annibale.sapd.plist`，由 `package.py` 放入 `/annibale/LaunchDaemons` 和 launchd cache：

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
	<key>Label</key>
	<string>com.annibale.sapd</string>
	<key>ProgramArguments</key>
	<array>
		<string>/usr/local/sapd/sapd</string>
		<string>-listen</string>
		<string>127.0.0.1:8099</string>
		<string>-home</string>
		<string>/usr/local/sapd/sapd-home</string>
	</array>
	<key>RunAtLoad</key>
	<true/>
	<key>KeepAlive</key>
	<true/>
	<key>ProcessType</key>
	<string>Background</string>
	<key>ThrottleInterval</key>
	<integer>5</integer>
	<key>StandardOutPath</key>
	<string>/private/var/log/sapd.log</string>
	<key>StandardErrorPath</key>
	<string>/private/var/log/sapd.log</string>
</dict>
</plist>
```

启动顺序要求：

1. launchd 加载 `com.annibale.sapd`，`RunAtLoad` 立即启动 `sapd`。
2. `sapd` 先监听 `127.0.0.1:8099`，后台执行 `warm()`；Wi-Fi 尚未就绪时允许握手失败并按下一次请求重试。
3. `Weather`、`WeatherWidget` 或 `authservice` 启动后，注入库先请求 `/readyz`；未就绪时直接走失败回退，不阻塞等待 `sapd` 的 `2 min` 初始化。
4. `sapd` 不可用时，`sapd` 的 `KeepAlive` 只负责重启进程，不改变 Weather 的请求路径。

若首轮测试不把 `sapd` 放进系统卷，必须设置 `MESCAL=0` 或不打包 `com.annibale.sapd`，避免注入库在没有签名服务时仍被加载。不要在每次真机轮中通过临时命令启动 `sapd` 代替 launchd。

## 6. 注入库设计

### 6.1 文件和构建目标

新增 `hackios-xnu-userland/userland/src/inject/inject_mescal.m`，构建为 `/annibale/lib/libannibale-mescal.dylib`。文件职责只有 AMS Mescal 方法 hook、`sapd` 客户端和诊断日志，不包含 WDS 业务逻辑。

`userland/compile_targets.py` 新增目标：

| 字段 | 值 |
|---|---|
| `name` | `libannibale-mescal.dylib` |
| `install_name` | `/annibale/lib/libannibale-mescal.dylib` |
| `sources` | `src/inject/inject_mescal.m` |
| `flags` | `-O2 -fobjc-arc -fblocks -Wall -Wextra -framework Foundation -framework CoreFoundation -lobjc` |

`tools/k90auto/package.py` 增加同样的编译目标，并在 `MESCAL=1` 时把它加入 `INJECT`：

```text
/annibale/lib/libannibale-mescal.dylib Weather WeatherWidget com.apple.weatherkit.authservice
```

`userland/build.sh` 的默认 `INJECT` 也加入同一行；两处配置必须同时存在，`package.py` 生成的 manifest 要记录这一行的哈希和实际注入目标。新增行后重新执行现有 `etc/inject.conf` 的 4094 字节上限检查。

不把 Mescal 逻辑放进 `libannibale-app.dylib`。`libannibale-app` 已经覆盖多个天气进程的网络与 UI 诊断，复用它会扩大每次注入的失败面；独立库可以在非天气进程不加载、在失败时单独禁用。

### 6.2 激活条件

构造函数按以下顺序执行，任一步失败都只写一条日志并返回：

1. 读取进程名 `getprogname()`，只允许 `Weather`、`WeatherWidget`、`com.apple.weatherkit.authservice`。
2. 用 `objc_getClass("AMSMescal")`、`objc_getClass("AMSMescalSession")`、`objc_getClass("AMSMescalFairPlay")` 或 `objc_getClass("AMSMescalFairplaySession")` 检查目标框架是否已经加载。
3. 如果类尚未出现，调用一次 `dlopen("/System/Library/PrivateFrameworks/AppleMediaServices.framework/AppleMediaServices", RTLD_LAZY)`，再次检查。`dlopen` 失败或类仍未出现时，注册一次 `_dyld_register_func_for_add_image`；回调只比较 image 名称，把安装任务派发到串行队列，不在 dyld loader lock 内调用 ObjC runtime。安装只允许一次，不轮询进程列表。
4. 通过 `/annibale/etc/mescal.conf` 读取模式；文件不存在时使用编译默认值。
5. 安装方法 hook，记录已找到和未找到的 selector；未找到时只记录，不中止安装。

配置文件格式：

```text
mode=probe|forward|off
fallback=error|native
allow_bare=0|1
ready_timeout_ms=300
sign_timeout_ms=3000
debug=0|1
```

默认值：

| 构建阶段 | `mode` | `fallback` | 说明 |
|---|---|---|---|
| 首次设备探针 | `probe` | `native` | 只记录哪个 AMS 入口被调用，不改变行为 |
| 天气灰度 | `forward` | `error` | 签名失败立即返回同一错误，避免原生 `4.2 s` 等待 |
| 回归对照 | `forward` | `native` | 失败时回到原 AMS 路径，验证兼容性 |
| 紧急关闭 | `off` | `native` | 注入库加载但不 hook，只保留构造日志 |

`mode=forward` 和 `fallback=error` 是天气三个目标的默认组合；`fallback=native` 只用于对照轮，不作为发布默认。

### 6.3 方法 hook 表

所有 replacement 都使用 `method_setImplementation`，保存原 IMP。安装前用 `method_getTypeEncoding` 检查 selector 的类型编码；编码不匹配时跳过并记录，不按 `id` 或 `NSInteger` 读取参数。

| 类与方法 | 返回 | 处理 | 失败策略 |
|---|---|---|---|
| `+[AMSMescal signatureFromData:type:bag:error:]` | `NSData *` | 调用 `sapd`，成功返回签名 | `fallback=error` 时设置 `NSError` 并返回 `nil` |
| `+[AMSMescal signatureFromData:type:bagContract:error:]` | `NSData *` | 同上，`type` 为 `NSInteger`，contract 为 `id` | 同上 |
| `+[AMSMescal signatureFromData:type:bagContract:logKey:error:]` | `NSData *` | 同上，logKey 只用于日志 | 同上 |
| `+[AMSMescal signaturePromiseFromData:type:bag:]` | `AMSPromise *` | 成功时调用 `+[AMSPromise promiseWithResult:]` | `error` 调用 `+[AMSPromise promiseWithError:]`；类或 selector 不存在时调用原 IMP |
| `-[AMSMescalSession signData:bag:]` | `AMSPromise *` | 同上 | 同上 |
| `-[AMSMescalSession signData:bag:error:]` | `NSData *` | 调用 `sapd`，成功返回签名 | 设置 `AMSErrorDomain` code 12 |
| `-[AMSMescalFairplaySession signData:bag:logKey:completionHandler:]` | `void` | 在私有队列调用 `sapd`，再调用 completion | completion 接收 `nil` 和 error |
| `-[AMSMescalFairPlay signData:error:]` | `NSData *` | 调用 `sapd`，成功返回签名 | 设置 error 并返回 `nil` |
| `-[AMSMescalFairPlay initWithMescalType:logKey:error:]` | `id` | 先调用原 IMP；仅在 `allow_bare=1` 且原 IMP 返回 `nil` 时返回裸实例 | 默认不启用，探针确认必要时再开 |
| `-[AMSMescalFairPlay isComplete]` | `char` | 仅在上一项启用时返回 `1` | 默认不改 |

`AMSMescalFairplaySession` 的 completion selector 按 `NSData *`、`NSError *` 两个参数调用。`type` 参数在 `AMSMescal` 方法中是 `NSInteger`，不能声明成 `id`。HakiOS 在这一点上曾触发 `objc_retain` 读取整数 `1` 的崩溃，23G90 也不能重复。[上游实现](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996adea7dabcc63fe323a8170e1e8b9dd3/components/apple-id/src/inject_mescal.m)

### 6.4 `sapd` 客户端

客户端使用 Foundation 的专用 `NSURLSession`，不使用共享 session：

```objc
NSURLSessionConfiguration *configuration =
    [NSURLSessionConfiguration ephemeralSessionConfiguration];
configuration.timeoutIntervalForRequest = 3.0;
configuration.timeoutIntervalForResource = 6.0;
configuration.HTTPMaximumConnectionsPerHost = 1;
configuration.connectionProxyDictionary = @{};
configuration.HTTPCookieStorage = nil;
configuration.URLCache = nil;
```

请求流程：

1. 发送 `GET /readyz`，超时 `300 ms`；非 `200` 时按 `fallback` 处理，不调用 `/sign`。
2. 发送 `POST /sign`，`Content-Type: application/octet-stream`，请求体为 `NSData` 原始字节，超时 `3 s`。
3. 只接受 `HTTPURLResponse.statusCode == 200` 且正文长度在 `1..1048576` 字节之间。
4. 超时或非 200 时取消 task；不读取正文中的错误原文作为用户界面文案。
5. 签名成功时清除 `NSError`，返回 `NSData`；签名失败时构造 `AMSErrorDomain` code 12 错误，并在 `NSUnderlyingErrorKey` 中保留本地错误类别。

注入库为每个进程创建一个 session，并用一个串行 `dispatch_queue_t` 或信号量限制并发。`sapd` 内部再用 `signMu` 串行签名；两层限制防止天气组件和主程序同时请求时在 Unicorn 引擎内并发调用。

### 6.5 安装顺序与回退

安装顺序固定为：

1. 高层 `AMSMescal` 同步和 promise 方法。
2. `AMSMescalSession` 的同步和 promise 方法。
3. `AMSMescalFairplaySession` 的 completion 方法。
4. `AMSMescalFairPlay` 的 primitive 方法。
5. 只有在 `allow_bare=1` 时安装 init/isComplete 兼容。

顺序的含义是：高层方法能返回完整签名时，不进入 FairPlay 初始化；只有探针证明高层方法没有命中，才让底层方法进入。不要在首版同时启用所有底层补丁，否则无法区分是 `sapd` 还是裸实例导致的异常。

失败回退的优先级：

- `forward + error`：`/readyz` 失败、`/sign` 超时、HTTP 503 或空签名时，直接返回 `AMSErrorDomain` code 12；主程序继续按既有逻辑走 CloudKit，组件返回错误时间线。此模式把签名失败提前返回；WDS 是否仍按自己的请求竞速逻辑等待，要在主程序灰度中单独记录，不能把失败路径当作 `4.2 s` 已消除的证据。
- `forward + native`：同一失败调用原 IMP；用于确认原生路径和 hook 并存不崩溃，耗时回到原状。
- 高层 hook 未找到：不安装替代，日志记录一次；进程继续使用原生 AMS。
- 任何一个 replacement 抛出 Objective-C 异常或崩溃：外层只能依赖进程重启；因此首次设备轮必须用 `probe` 模式确认 selector 编码和 block 签名。

## 7. 构建与打包改动

| 文件 | 改动 | 验收 |
|---|---|---|
| `hackios-xnu-userland/userland/src/inject/inject_mescal.m` | 新增注入库，Objective-C/ARC，使用 Foundation、objc runtime、dispatch | `COMPILE_ONLY=1` 编译通过，`codesign` adhoc |
| `hackios-xnu-userland/userland/compile_targets.py` | 增加 `libannibale-mescal.dylib` 目标 | 产物架构为 arm64e，安装名为 `/annibale/lib/libannibale-mescal.dylib` |
| `hackios-xnu-userland/userland/build.sh` | 默认 `INJECT` 增加 Mescal 行；系统卷复制 `SAPD_DIR` | `root/etc/inject.conf` 含目标行且不超 4094 字节；system image 含 `/usr/local/sapd` |
| `hackios-xnu-userland/userland/src/sapd/main.go` | 增加 `/healthz`、`/readyz`、`ready` 状态和 `signMu` | Go 测试覆盖 200/503、并发签名、空体、超限体 |
| `hackios-xnu-userland/userland/com.annibale.sapd.plist` | 新增 launchd job | plist 与 launchd cache 一致，`KeepAlive=true` |
| `tools/k90auto/package.py` | 增加 Mescal 编译目标、注入行、sapd job 条件 | manifest 记录库哈希、注入哈希和 job；未设置 `SAPD_DIR` 时拒绝 `MESCAL=1` |
| `tools/k90auto/jobs/` 或 `userland/` | Mescal 调试配置 `mescal.conf`，仅测试轮 | 目标和 default 配置可核验 |

`package.py` 的 `EXTRA_JOBS` 增加 `com.annibale.sapd.plist`，`add_extra_jobs()` 将该 job 纳入 `KeepAlive=true` 的例外；`JOB_USERS` 设为 `root`。`SAPD_DIR` 未设置或缺少 `sapd` 时，`MESCAL=1` 必须报错退出，不能生成一个没有签名服务的注入载荷。

当前 `build.sh` 和 `package.py` 还没有 `SAPD_DIR`、`MESCAL` 这两个入口；下列命令是实施后的构建入口，不能在只读阶段直接运行。实现时先补齐变量、目标表和 plist，再执行命令。

具体落点：

- `hackios-xnu-userland/userland/src/sapd/main.go:37` 的 `service` 增加 `ready` 和 `signMu`；`:46` 的 `current()` 成功后置 ready；`:74` 的 `discard()` 清零 ready；`:85` 的 `sign()` 用 `signMu` 包住实际 `Sign`；`:194` 的 `main()` 注册 `/healthz`、`/readyz` 并校验回环地址。
- `hackios-xnu-userland/userland/compile_targets.py` 在 `libannibale-fairplay.dylib` 目标后增加 `libannibale-mescal.dylib`。
- `hackios-xnu-userland/userland/build.sh:102` 的 `INJECT` 默认列表增加 Mescal 行；系统卷分支在 `sysroot/usr/local/sapd` 创建目录并复制 `sapd`/`sapd-home`。
- `tools/k90auto/package.py:165` 的 `INJECT` 增加 Mescal 行；`:236` 的 `EXTRA_JOBS` 增加 `com.annibale.sapd.plist`；`:284` 的 `JOB_USERS` 增加 root；`:779` 附近的 `commands` 增加 Mescal 编译目标。

系统卷构建入口：

```sh
cd hackios-xnu-userland
userland/src/sapd/build.sh out/sapd
SAPD_DIR="$PWD/out/sapd" IOS=../ios26 bash userland/build.sh
```

根盘构建入口：

```sh
cd hackios
MESCAL=1 SAPD_DIR="$PWD/hackios-xnu-userland/out/sapd" python3 tools/k90auto/package.py
```

第一条命令产出的系统卷是 `system26.apfs`，`SAPD_DIR` 中的 `sapd` 和 `sapd-home` 会被复制到 `sysroot/usr/local/sapd`。第二条命令只构建注入库和根盘；它不负责生成系统卷。首次实现时，`MESCAL` 默认值设为 `0`，完成探针和回归后再改成 `1`，避免旧根盘配上新注入库。

系统卷复制步骤的等价命令如下，实施时放进 `build.sh` 的系统卷分支，并在 `SAPD_DIR` 缺失时明确失败：

```sh
install -d -m 0755 sysroot/usr/local/sapd
cp -a "$SAPD_DIR/sapd" "$SAPD_DIR/sapd-home" sysroot/usr/local/sapd/
chmod -R u=rwX,go=rX sysroot/usr/local/sapd
```

## 8. 验收矩阵

### 8.1 只读阶段

| 检查 | 命令或判据 | 通过条件 |
|---|---|---|
| 方法符号 | `strings -a` 或 `dsc.py findstr` 查看 AppleMediaServices | 找到上表 selector 和类名；缺失项被记录，不阻断 probe 构建 |
| WDS 入口 | `dsc.py exports WeatherDaemon --filter WDSJWTMescalSigner` | `sign` 和 `generateToken` 地址不变 |
| 权限 | `codesign -d --entitlements :-` 读取 `authservice`、`Weather`、`WeatherWidget` | 三者有 network client；目标进程没有新增权限声明 |
| 构建 | `COMPILE_ONLY=1` 与 `MESCAL=1` 根盘构建 | 库、launchd job、inject.conf 三处一致，哈希写入 manifest |
| `sapd` 接口 | Go 宿主测试或本地 `httptest` | `/readyz` 在 signer 未建立时 503，建立后 200；`/sign` 空体 400、超限 413、成功 200 |
| 客户端 | 假 `sapd` 服务器加 ObjC 宿主测试 | ready 探测、超时、空签名、非 200 都按 `fallback` 选择原生或错误 |

### 8.2 首次设备探针：`mode=probe`

这一轮只确认 hook 命中，不改变用户可见行为。注入目标仍为三个进程，`MESCAL=1`，`mescal.conf` 写 `mode=probe`。

需要记录：

- 进程名、AppleMediaServices 是否加载、找到的类名和 selector、类型编码是否匹配。
- 每次 hook 进入的类名、方法名、输入字节数、是否调用原 IMP、返回类型；不记录输入和签名内容。
- 主程序搜城、组件刷新、`authservice` 认证各一次事件中，哪个 hook 实际命中。
- 若高层方法命中，底层 FairPlay init 不应被启用；若底层 init 进入且返回 nil，记录其 selector 和错误码。

通过条件：三个进程都至少有一个目标方法命中，且没有崩溃、没有无限重试、没有 Weather 进程反复重启。若只有某个进程没有命中，重新核对进程名和 selector，不直接扩大 hook 范围。

### 8.3 天气主程序灰度：`forward + error`

只对 `Weather` 启用 `mode=forward`，组件和 authservice 暂时保持 `probe`：

| 场景 | 观测 | 通过条件 |
|---|---|---|
| 已缓存城市打开 | WDS 第一次签名、`X-Apple-ActionSignature` 请求 | 不再出现 `-42184`；不等待 `4.2 s` 竞速 |
| 新城市搜索 | 点选到首帧、`WeatherDaemon` 日志、`sapd` 日志 | 第一次 WDS 请求使用 sapd 签名；CloudKit 兜底不再出现在正常路径 |
| `sapd` 未就绪 | `/readyz` 503、Weather 日志、CloudKit 兜底 | 不阻塞超过 `3.3 s`；主程序仍能显示缓存或 CloudKit 数据 |
| `sapd` 返回 503 | hook 错误、Weather 日志 | 没有伪签名；进程不崩溃；按 `fallback=error` 进入既有回退。WDS 仍可能自行执行一次请求竞速，验收时把这段等待和 `sapd` 失败分开记录 |
| 并发请求 | 两个城市或前后台请求 | 不出现 Unicorn 并发崩溃、SIGSEGV、SIGABRT、Weather 反复重启 |

### 8.4 组件与认证服务

主程序通过后，加入 `WeatherWidget`：

- 冷启动组件、缓存为空的组件、已有缓存组件各一次。
- 观察 `WeatherTimelineProvider` 是否还返回 `.noWeatherData`。
- 观察 `WeatherWidget` 是否加载 `libannibale-mescal.dylib`、是否命中 Mescal hook。
- 组件刷新由 `chronod`／`WidgetRenderer_Default` 触发，签名应由 `WeatherWidget` 进程自己完成；不能用主程序日志代替。

再加入 `com.apple.weatherkit.authservice`：

- 观察认证服务启动、AMS 是否加载、哪个 Mescal hook 命中。
- 认证服务签名失败不能影响主程序或组件的既有回退。
- 认证服务若没有 Mescal 调用，保持 `probe`，不强行修改它。

### 8.5 性能与回归

| 指标 | 基线 | 目标 |
|---|---|---|
| 新城市内部加载 | `6.579906 s` | 第一次 WDS 请求成功时，去除 `4.2035 s` 竞速等待；目标 `<3 s` |
| CloudKit 兜底 | `1.6013 s` | 正常签名路径不出现；失败路径仍可用 |
| 主程序首帧 | `7,277.7 ms` | 签名成功后按同一路径复测，记录 DNS、geocoding 和渲染的剩余耗时 |
| 组件 | `noWeatherData` | 缓存为空时返回真实预报；后续刷新有独立记录 |
| 冷启动 `sapd` | `4.262 s` SAP 会话 | `/readyz` 在前台天气请求前为 200；若未就绪，记录回退，不把 4.262 s 算作签名成功 |
| 稳定性 | 零重复崩溃 | 三进程无 SIGSEGV／SIGABRT／`No system apps remain`，无 `sapd` 频繁重启 |

## 9. 风险与处置

| 风险 | 触发条件 | 处置 |
|---|---|---|
| Swift/ObjC 方法选择错误 | 23G90 实际调用 Swift `AMSMescal.signature` 而不经过 ObjC 方法 | 先用 probe 记录；若高层 ObjC 不命中，再单独评估 Swift ABI；不把 Swift interpose 作为首版 |
| 类型编码不一致 | selector 同名但 `type` 为指针、completion block 参数不同 | 安装前检查 `method_getTypeEncoding`；不匹配则跳过，不修改 |
| `AMSMescalFairPlay` 裸实例不安全 | 底层 init 返回 nil，强行构造实例 | 仅在 `allow_bare=1` 和 probe 证据下启用；失败回退原生 |
| `sapd` 未就绪造成冷启动回退 | launchd 启动晚于天气首请求 | `KeepAlive`＋后台 `warm()`；客户端 `/readyz` 快速失败；不阻塞 2 分钟 |
| `sapd` 签名阻塞或并发崩溃 | 多个天气进程同时请求 | 客户端串行队列，`sapd` `signMu`，3 s 超时；并发测试纳入灰度 |
| Jetsam | Unicorn 1 GiB 翻译缓存与天气进程内存叠加 | 记录 `sapd` RSS／虚拟内存；`KeepAlive` 重启；必要时降低并发，不改变签名超时 |
| 安全边界 | 本机任意进程可连接 8099 | 只绑定回环地址，限制 1 MiB，不记录正文；不加网络监听 |
| 许可 | 分发含 Unicorn/CoreFP 的系统卷 | 发布说明提供 GPL-2.0 源码和构建步骤；Apple 资产不提交 |

## 10. 实施顺序

1. **静态探针和宿主构建**：新增 `inject_mescal.m` 和 `sapd` 接口，`MESCAL=1` 只编译、不打包到日常载荷；完成 ObjC 类型编码检查、假 HTTP 服务和 Go 测试。
2. **probe 轮**：只把注入库加入三个目标，`mode=probe`；记录实际命中的类、selector 和进程。此轮不修天气。
3. **主程序 forward 轮**：`mode=forward`、`fallback=error`，只启用 `Weather`；完成新城市、缓存城市、`sapd` 不可用和并发回退。
4. **组件与认证服务轮**：扩大注入目标，分别验组件时间线、缓存为空、刷新和 authservice 签名。
5. **默认开启**：探针和回归通过后，将 `MESCAL=1`、`mode=forward`、`fallback=error` 作为日常载荷默认值；保留 `MESCAL=0` 作为回退开关。
6. **发布收尾**：更新 `system.md` S12、分析文档和用户可见的天气验收记录；清理本地 `sapd` 构建目录、`out/` 中间产物和临时日志，保留 `manifest.json`、结果 JSON 与必要截图。

## 11. 仍然待静态确认的事项

| 事项 | 当前边界 | 下一步 |
|---|---|---|
| 23G90 实际调用哪一组 AMS 方法 | 类和 selector 已由字符串与共享缓存确认；连续 call edge 未闭合 | probe 轮记录命中；必要时用 `dsc.py`／`idalib` 补调用图 |
| `AMSMescalFairplaySession` 是否执行 ObjC completion | 类型编码存在，方法是否被 WDS 使用未确认 | probe 只读记录，不先启用底层 init |
| `sapd` 在系统卷的 Jetsam 与持久性 | 代码和资产已具备，未以 launchd 常驻验证 | 后续设备轮查看 `launchctl`、RSS、重启记录 |
| `Weather` 的 `libannibale-app` 与新库共存 | 两者都注入同一进程，构造函数顺序未测 | 首次探针记录加载顺序和重复 hook 计数 |
| `sapd` 的 `/readyz` 客户端超时 | 本机回环、Foundation session 行为未在 K90 验证 | 宿主假服务器先验，设备轮记录 300 ms 内返回值 |

## 12. 回退与关闭

- 运行期：把 `/annibale/etc/mescal.conf` 改为 `mode=off`，进程仍加载库但不 hook；下次启动生效。
- 构建期：`MESCAL=0` 不加入 inject.conf 和编译目标，系统卷保留 `/usr/local/sapd` 也不影响 Weather。
- 设备异常：删除或停用 `com.annibale.sapd` job，`Weather` 仍走原生 `-42184`＋CloudKit 路径；不修改 WDS、CloudKit 或 entitlements。
- 排查时先看 `sapd` 的 `/readyz` 和日志，再看注入库的 probe 计数；不能用主程序已显示预报判定组件链路通过。
