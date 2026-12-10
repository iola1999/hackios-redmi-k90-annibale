# K90 自定义应用商店备选方案

2026-12-11，适用 REDMI K90、iOS 26.6.2（`23G90`）。本轮对照 [Issue #6](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/6)、NX789J `992e736` 及两个自定义商店的公开源码。结论来自静态核查和 K90 的既有试验记录。

## 1. 原始需求与验收条件

目标是在刷入自定义 XNU 内核的 K90 上安装一个第三方商店，作为原版 App Store 无法使用时的备选。日常操作应在 K90 上完成，APP 和 iPadn 是候选界面，TrollStore 负责侧载。

- 首次使用：在第三方商店登录自己的 Apple ID，完成需要的双重验证。初始化目标是尽量在 K90 本机完成，减少对专门准备的 macOS 主机或虚拟机的依赖；目前仍未确认可在 K90 完成本地授权初始化的路径。面向原版 App Store 无法使用的场景，由第三方商店承担登录与应用获取入口。
- 搜索和下载：在商店内搜索 Apple 目录，用同一账号下载一款本人有权获取的 iOS 应用。下载结果是完整的加密 IPA，包含该包对应的许可文件。
- 设备端处理：在 K90 本机完成 FairPlay 处理，得到一份可侧载的明文 IPA。主程序和随包交付的可执行组件都应通过检查；仅有部分组件处理成功时，验收保持未通过。
- 安装和启动：从第三方商店将产物交给 TrollStore，在主屏打开新装应用，并在重启后再次打开。应用自身的登录、推送、购买等功能另行验证。

Apple Silicon 宿主处理只用作对照。TrollApps 安装发布者提供的 IPA 可以满足一部分商店体验，应用范围由该源决定。这两条路线各自有用，原需求的验收仍以 K90 本机完成全部步骤为准。

## 2. 调研结论

**现有组件无法在 K90 上只靠第三方商店登录完成整条流程。** APP 和 iPadn 的公开源码都包含登录、搜索、下载和 IPA 导出，K90 上尚未实测。iPadn 也实现了把解密结果重新打包为 IPA 的流程。该流程调用系统 FairPlay 接口，要求运行设备已有匹配授权，默认还要求可用的 App Group。K90 此前未能启动可用的原版 FairPlay 服务。

NX789J 的 Wave 43 提供软件后端，接收匹配的 FairPlay 凭据后在内存中按页解密。[上游指南](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/992e736/docs/fairplay_appstore_guide.md)记录了一次由 macOS 环境完成的授权初始化；当前核查未确认该环节能否在 K90 本机完成。内核模式的输出是可运行的内存映射，磁盘上的程序保持加密。

**首要缺口是 K90 缺少已经验证的设备侧 FairPlay 授权和解密后端。** IPA 重新打包在 iPadn 已有实现；单独移植 NX789J 内核模式时，仍没有明文 IPA 可交给 TrollStore。TrollStore 的安装和签名已在 K90 验证，适用于可以侧载的 IPA。iPadn 的原生安装依赖本机配对通道，K90 尚未验证；即使能够安装，运行加密程序仍需要 FairPlay。

现阶段建议单独验证 iPadn 的登录、搜索、下载和导出，`APP` 可作为前端对照。需要先在 K90 提供商店式安装体验时，可用 TrollApps 读取发布者授权分发的 IPA，验收见 [S21](2026-12-01-rca-s21-trollapps-store.md)。

## 3. 两套商店可复用的部分

| 项目及核查版本 | Apple 账号、搜索和下载 | iOS IPA 解密 | 安装与 K90 适配 |
|---|---|---|---|
| [`pxx917144686/APP` `5438f47`](https://github.com/pxx917144686/APP/tree/5438f47f9776e942595c53fc45007b1e5e48c89d)，[Release 3.1.1](https://github.com/pxx917144686/APP/releases/tag/3.1.1) | `AuthenticationManager` 处理登录和双重认证；`iTunesAPI` 查询目录，下载管理器保存 IPA 并写入 `.sinf` 许可 | `FairPlayDecryptor` 在 App Group 中暂存文件，经 `FairPlayedCore` 调用系统 `mremap_encrypted`；需要运行端的系统 FairPlay 授权 | `DownloadView` 有分享和 OTA 安装入口。可用可侧载的 IPA 验证分享到 TrollStore；OTA 在 K90 上仍需验证 |
| [`mengangs/ipadn` `40aa8dd`](https://github.com/mengangs/ipadn/tree/40aa8ddc76ed06d63d7707a303c4af8674d258c5)，[公开 Release v2.3.5](https://github.com/mengangs/ipadn/releases/tag/v2.3.5) | `AppleService` 和 `StoreService` 处理登录、搜索、版本选择和下载；按包内清单关联 `.sinf` | `FairPlayCore` 调用系统 `mremap_encrypted`，依赖系统 FairPlay 服务及匹配的本机授权；默认暂存流程要求签名提供可用 App Group | `InstallCoordinator` 有保存／分享、OTA 和原生安装三种方式。原生安装需要远程配对和本机回环通道，K90 尚无验证记录。下载后直接保存或分享，拿到的仍是原包 |

两者均通过 `WKWebView` 运行 SAP 签名组件。两仓的 `sap.wasm`、`unicorn_x86.js`、`wasm_exec.js`、`libCoreADI.so` 和 `libstoreservicescore.so` Git blob 一致。iPadn 的来源清单将两个 `.so` 归于 Apple Music for Android。商店里的 Apple ID 会话用于商店 API 登录和下载；源码没有显示该会话会自动建立 K90 系统 FairPlay 授权，也没有显示它会导出 NX789J 所需的 `credential.bin` 或 enrollment model。切换前端仍需验证 K90 的 WebKit、回环和账号认证。[iPadn 第三方组件说明](https://github.com/mengangs/ipadn/blob/40aa8ddc76ed06d63d7707a303c4af8674d258c5/iPadn-iOS/THIRD_PARTY_NOTICES.md)

APP 的 README 声明 Unlicense，iPadn 公开版声明 GPL-2.0-or-later，公开源码停留在 v2.3.5。内置的专有库和预编译签名资源有各自的来源与分发条件。若验证后考虑随 K90 镜像发布，按 [ENG-19](../backlog/engineering.md) 核对各组件许可。[APP README](https://github.com/pxx917144686/APP/blob/5438f47f9776e942595c53fc45007b1e5e48c89d/README.md) · [iPadn README](https://github.com/mengangs/ipadn/blob/40aa8ddc76ed06d63d7707a303c4af8674d258c5/README.md)

## 4. 商店下载授权与设备侧解密

| 环节 | 已核对的行为 | 对备选方案的影响 |
|---|---|---|
| 商店请求认证 | K90 的本机 `sapd` 在 `k36` 轮完成 SAP 握手。既有记录尚未覆盖发出签名请求 | 第三方商店自带请求签名组件，可独立验证下载。[K90 本机 `sapd`](2026-12-01-rca-s12-weather-fairplay.md#17-本机-sapd-签名服务) |
| 下载包与 FairPlay 授权 | 两套商店源码都有带许可的下载流程。iPadn 在系统拒绝解密时，会提示检查系统侧的账号授权 | IPA 内的许可文件随包保存。已有源码未显示商店登录会在 K90 建立设备侧 FairPlay 授权。 |
| NX789J 软件内核后端 | [Wave 43 源码提交](https://github.com/GIT-LINCC/nx789j-hakios-ios26/commit/d2ce731d755797e0a0c1ab96754851b551b2c1a5)把运行时解密接入 XNU 的 `apple_protect_pager`；用户态仍须先提供匹配的授权材料 | [上游 README](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/992e736/README.md)报告 NX789J 真机微信样本为 28 个二进制、42,412 页、零解密错误。K90 尚未独立复测，也未确认当前构建有可用的对应回调和驱动。 |
| 明文 IPA 与安装 | iPadn 在系统解密成功后可重新打包，并将有残留加密部分的输出标为不完整。NX789J 同时保留独立的离线模式，该模式也依赖匹配的 FairPlay 凭据 | NX789J 的内核模式保留磁盘上的密文与原签名。单独移植这一路径无法给 TrollStore 提供明文 IPA。[K90 安装签名实测](2026-11-09-ipa-codesign.md) |

K90 构建树此前查到 `mremap_encrypted` 入口，设备测试记录 `fairplayd.H2` 启动后即退出。现有记录尚未验证该系统调用可以在 K90 上解密 App Store IPA。[K90 FairPlay 既有实测](2026-11-27-fairplay-appstore-feasibility.md#2-k90-四层面可行性评估)

APNs 与 App Store 的 FairPlay 授权属于不同链路。NX789J 的 APNs 方案需要一次外部 macOS 身份准备；设备侧取得身份后可由 `apsd` 独立连接服务。它不提供 IPA 解密所需的 FairPlay 授权，细节见 [NX789J APNs 分析](2026-12-11-nx789j-apns.md)。

### 4.1 源码核对范围

- [iPadn 的 FairPlayCore 接口说明](https://github.com/mengangs/ipadn/blob/40aa8ddc76ed06d63d7707a303c4af8674d258c5/iPadn-iOS/FairPlayCore/include/FairPlayCore.h) 确认系统调用委托给 FairPlay 服务。[导出实现](https://github.com/mengangs/ipadn/blob/40aa8ddc76ed06d63d7707a303c4af8674d258c5/iPadn-iOS/iPadn/Services/FairPlay/FairPlayDecryptor.swift) 会重新检查打包后的 IPA，失败或仍加密的组件会影响结果。
- [APP 的 FairPlayedCore](https://github.com/pxx917144686/APP/blob/5438f47f9776e942595c53fc45007b1e5e48c89d/APP/Vendor/FairPlayedCore/fpcore.c) 使用同一系统调用。替换商店前端可以对照登录和下载，两者在系统解密方面有相同的前提。
- NX789J 的用户态代码在选择内核模式或离线模式前就要求匹配凭据。公开源码里找到了内核回调的注册调用和构建符号检查，尚未确认该回调定义由哪个构建输入提供。K90 的现有系统调用入口不足以确认兼容性。

## 5. 可选路线

| 路线 | 已知范围 | 尚缺条件 |
|---|---|---|
| K90 上用 iPadn 登录、搜索和导出 | 公开版已有相关源码。可先测启动、公开搜索，再分别验证账号登录和授权下载 | K90 上尚未实测；即使通过，也只得到加密 IPA |
| K90 上用 TrollApps 或文件分享安装 | 使用发布者授权分发的 IPA，或从自己的源码构建 IPA。TrollStore 安装与启动已有真机记录 | 应用目录取决于发布者提供的包。S21 仍需验收选定的应用源 |
| Apple Silicon 宿主作为对照 | 11 月调研记录了面向 Apple Silicon 的宿主方案，仍有宿主侧 FairPlay 登记要求 | 尚无 K90 端到端实测，未确认宿主方案能处理 iPadn 或 APP 导出的包。该路线仍需外部授权环境 |
| 全程在 K90 完成 | NX789J 可作为软件后端的能力参考，iPadn 可作为前端候选 | 需要先确认 K90 能通过受支持的授权流程获得匹配的设备侧授权，再验证解密、明文 IPA 导出和安装。当前没有已验证路线 |

## 6. 当前状态

本轮完成公开源码核对，暂不开始实现。K90 上的登录、下载和 FairPlay 处理均待验证。本轮未登录账号、操作设备或测试新的 IPA。

恢复工作时，先单独验收 iPadn 从启动到导出加密 IPA。安装端可用发布者提供的 IPA 验证。端到端验证要等设备侧 FairPlay 授权和后端都具备后再安排。
