# 上游 HakiOS 与 UniXNU 专题与工程对照（2026-12-01）

本轮接续 [11-12 上游与同类项目对照](2026-11-12-upstream-review.md)，核查 HakiOS 与 UniXNU 在 2026-11-12 至 2026-12-01 间的公开提交、源码与文档。重点分析 HakiOS 新增的 `tools/sapd`，对比 APNs、App Store、FairPlay 天气签名与原生 USB 四项能力在三方的现状与边界，并梳理两家上游的工具链与工程实践。本轮为纯静态源码与公开提交核查，未运行上游脚本或真机测试。

## 1. 核对范围

以下列出本轮查阅的上游仓库、分支及最新提交。日期按 UTC 提交记录标注，实测结论均保留各自机型、系统版本与验证边界。

| 仓库与分支 | 核对提交 | 日期 | 主要内容 |
|---|---|---|---|
| [oosexgang/hakios-xnu-kernel (`common`)](https://github.com/oosexgang/hakios-xnu-kernel/tree/a5f7baeb) | `a5f7baeb` | 12-01 | Linux 风格仓库重构、`tools/sapd`、App Store 首页与 Mescal 签名、QEMU 与 `workbench` 测试 |
| [oosexgang/xnu-opencore (`main`)](https://github.com/oosexgang/xnu-opencore) | `main` | 12-01 | 基于 OpenDuet 通用 UEFI 的高通手机引导工具套件 |
| [UniXNU/UniXNU (`main`)](https://github.com/UniXNU/UniXNU/commit/47657585) | `47657585` | 11-29 | PR `#324`（`FairPlayIOKit` 预链接与 `vmm-hide`）、声明式构建配置与组件管理 |
| [UniXNU/XnuPrelink (`main`)](https://github.com/UniXNU/XnuPrelink/commit/34c80648) | `34c80648` | 11-27 | PR `#8`（`e1b222b7`）绑定 `FairPlayIOKit` 内部指针偏移槽 |
| [UniXNU/SoftwareAES (`main`)](https://github.com/UniXNU/SoftwareAES/commit/e060206f) | `e060206f` | 11-27 | PR `#3`（`b8cecefa`）软件派生每设备 `0x899` FairPlay 包装密钥与选择器计数 |
| [UniXNU/AppleKeyStoreState (`main`)](https://github.com/UniXNU/AppleKeyStoreState/commit/309cf585) | `309cf585` | 11-27 | 软件 keybag 封装与 macOS 单用户会话句柄处理 |
| [UniXNU/QcomDwc3 (`main`)](https://github.com/UniXNU/QcomDwc3/commit/f5edd26d) | `f5edd26d` | 11-16 | DWC3 原生 USB 驱动（`AppleUSBXDCI`／`AppleUSBXHCI` 子类）及运行期集成更新 |
| [UniXNU/UniXNU-sheng (`main`)](https://github.com/UniXNU/UniXNU-sheng/commit/9a69dc2d) | `9a69dc2d` | 11-29 | SM8550 设备仓、PR `#150`（`vmm-hide` 默认值与 `kern.unixnu_fairplay_diag`）、`porting.toml` |
| [UniXNU/LLM-Docs (`main`)](https://github.com/UniXNU/LLM-Docs/commit/7c08b710) | `7c08b710` | 12-01 | GPU 与显示栈开发指南、路线图与 PR 自测门禁规范 |

我方当前基线以 [FairPlay 与 App Store 可行性调研](2026-11-27-fairplay-appstore-feasibility.md)、[原生 USB 与调试通道核查](2026-11-12-usb-debugging.md)、[批 27 天气记录](../progress/2026-11-28-batch27-weather-air-bo-cache.md)及[系统待办](../backlog/system.md)、[外设待办](../backlog/platform.md)、[工程待办](../backlog/engineering.md)为准。

## 2. HakiOS `tools/sapd` 的用途与实现

`tools/sapd`（合入于 [提交 `a5f7baeb`](https://github.com/oosexgang/hakios-xnu-kernel/commit/a5f7baeb)）是运行在设备本机（iOS arm64）的 FairPlay SAP（Mescal）签名服务及其 Linux 交叉编译脚本。它让 App Store、Weather 等依赖 Apple Media Services（AMS）的应用在本机生成通过 Apple 服务端校验的 `X-Apple-ActionSignature` 请求头，无需依赖外部宿主机。

### 2.1 工作原理与上下游配合

非苹果设备缺少合法的 FairPlay 硬件置备且 `fairplayd` 无法正常工作，系统原生 `AMSMescal`／`CoreFP` 签名链路会直接失败（上游 `components/apple-id/src/inject_mescal.m` 注释记录 `CoreFP` 返回 `-42184`、`SAPInit` 返回 `-42605`），导致 App Store 获取 storefront token（`sf-api-token-service/apiToken`）收到服务端 `401`。该类请求签名由软件层 FairPlay SAP 算法生成，无需依赖 Secure Enclave。

- **签名引擎**：`sapd` 复用 [ipatool v2.7.0](https://github.com/majd/ipatool/tree/v2.7.0) 的 `internal/sap`，在 iOS arm64 设备上通过 Unicorn 2.1.4 模拟运行提取自 Apple 更新包的 macOS x86 `CoreFP` 等组件。手机连上 Wi-Fi 后，`sapd` 自行与 `s.mzstatic.com/sap/setupCert.plist` 和 `fpinit.itunes.apple.com/v1/signSapSetup/legacy` 完成 SAP 握手。
- **打包与自启动**：构建 ramdisk 时设置 `STOREFRONT=1`，`darwin/userland/root26-darwin.sh` 将 `/usr/local/sapd >> /var/sapd.log &` 写入 `etc/rc.jobs`。构建系统镜像时由 `darwin/tools/mkimage26.py` 读取 `SAPD_DIR`，把可执行文件和只读资产目录放到系统分区的 `/usr/local/sapd` 与 `/usr/local/sapd-home/Library/Caches/ipatool/sap/apple-assets-v2/`。
- **本地调用链路**：`sapd` 监听 `http://127.0.0.1:8099/sign`，接收 `POST` 原始数据并返回二进制签名。上游配套注入库 `components/apple-id/src/inject_mescal.m`（编译为 `libhakios-mescal.dylib`）挂钩 `-[AMSMescalSession signData:bag:error:]` 与 `+[AMSMescal signaturePromiseFromData:type:bag:]`，将待签字节转发至本机 `sapd`，取回结果后交由 AMS 填入 `X-Apple-ActionSignature`。

### 2.2 目录内文件清单

| 文件 | 职责 |
|---|---|
| `main.go` | Go 编写的 HTTP 服务。启动后先监听 `127.0.0.1:8099/sign` 并在后台异步预热 SAP 握手，避免开机初期 Wi-Fi 未就绪阻塞监听；签名报错时丢弃并重建 signer 重试一次；检测到同级 `sapd-home` 缓存目录时自动覆盖 `HOME`，适配 `init` 固定 `HOME=/var/mobile` 的环境。 |
| `build-ios.sh` | Linux 交叉编译脚本。拉取 `ipatool v2.7.0` 与 Unicorn 2.1.4（校验 SHA-256 并打入 `unicorn-ios.patch`），用 iPhoneOS 16.5 SDK 与 cctools `ld64` 编译静态库 `libunicorn.a` 与 arm64 Mach-O 可执行文件 `sapd-ios`，经 `ldid` 签名后连同 4 个资产文件输出至目标目录。 |
| `cache.go.in` | 构建期在宿主机运行的小程序，调用 `internal/sap/assets.Load` 校验并在缺失时从 Apple 软件更新提取 `CommerceKit`、`CommerceCore`、`CoreFP`、`CoreFP.icxs` 四个文件（这些文件不入仓库）。 |
| `sapd-ent.plist` | `sapd-ios` 签名权限，声明 `get-task-allow`、`com.apple.private.security.no-container` 与 `dynamic-codesigning`（Unicorn JIT 翻译需要动态代码签名权限）。 |
| `README.md` | 宿主机依赖、编译步骤、镜像集成参数及开机日志排查说明。 |

本工作区 `hackios-xnu-kernel/tools/` 下尚未同步上游 `common` 分支这部分改动。

## 3. 四项专题能力的可行性与三方现状

| 专题 | K90 当前状态 | HakiOS（`common`） | UniXNU（`sheng`） | K90 现实可行性 |
|---|---|---|---|---|
| FairPlay 天气签名与天气小组件 | 搜城触发 Mescal `-42184`，`RequestRacing` 固定等 `4.20 s` 后转 CloudKit 备用路径；小组件无备用授权报 `noWeatherData` | 已解决：本机 `sapd` 配合 `libhakios-mescal.dylib` 注入 `Weather`、`WeatherWidget` 与 `com.apple.weatherkit.authservice` | 仅在 macOS 27.3 预链接 `FairPlayIOKit` 使 `fairplayd` 存活；iPadOS 天气未见记录 | 可行。SAP／Mescal 属软件层签名，无 SEP 依赖 |
| App Store（浏览／登录／安装） | 浏览阻塞于 storefront 与 `fairplayd`；第三方安装走离线解密加 `TrollStore` | 首页与目录已加载；登录停在 `adid` `-42410`／`MID is invalid (-80009)`；无法直接安装官方加密包 | macOS 27.3 实测 Apple ID 登录返回 `Authenticated=1`，BAA 与 iCloud Keychain 仍失败；未见原生安装加密包 | 分层可行：浏览可通；登录依赖内核 `FairPlayIOKit` 路线（iOS 26 待验）；加密 IPA 直接运行不可行 |
| APNs 推送服务 | 禁用 `apsd`，无有效激活记录与设备证书 | 未实现；`inject_mad.c` 仅本地短路激活态，无证书 | 未实现；无真实 SEP，BAA 报 `-26275` | 当前不可行，受硬件信任链与激活证书阻断 |
| 原生 USB 支持 | 暂缓；DWC3 由驻留 `xnuloader` 占用，自编 XNU 未接入闭源 USB kext | 未实现内核原生 USB，控制器始终归 UEFI loader | `QcomDwc3` 已通 USB 2／3 枚举、信任弹窗、Mac 配对与 `lockdownd` 启动；SM8750 社区移植 `Pagani` 已通 USB 2 枚举与 62078 端口 | 技术可行，需先补齐 23G90 闭源 kext 预链接与 DWC3 控制权交接 |

### 3.1 FairPlay 天气签名与小组件

我方[批 27 记录](../progress/2026-11-28-batch27-weather-air-bo-cache.md)实测天气搜城总加载耗时 `6.58 s`，其中 `4.20 s` 耗在 `AMSFairPlayGetHardwareInfo` 返回 `-42184` 后 `WeatherDaemon` `RequestRacing` 等待超时再切 CloudKit 备用路径；[系统待办 S12](../backlog/system.md) 记录天气小组件因缺少 CloudKit 备用授权而直接报 `noWeatherData`。此前分析把该问题与 FairPlay DRM 页面解密归入同一硬件边界，对照上游源码后应拆成两层。

- **DRM 页面解密层**：App Store 官方加密包（`LC_ENCRYPTION_INFO_64` `cryptid=1`）的运行期解密依赖苹果芯片硬件 UID／GID 密钥链，K90 无法原生提供，[FairPlay 调研 §2](2026-11-27-fairplay-appstore-feasibility.md) 对这一层的结论保持不变。
- **网络请求签名层（FairPlay SAP／Mescal）**：生成 `X-Apple-ActionSignature` 仅涉及软件层 FairPlay 协议。HakiOS 的 `darwin/userland/root26-darwin.sh`（第 477 行）直接把 `libhakios-mescal.dylib` 注入 `Weather`、`WeatherWidget`、`com.apple.weatherkit.authservice` 以及商店与媒体进程，请求转发到本机 `sapd` 过签。我方内核 `kern_minimac.c` 已放行 `MAP_JIT` 与动态代码页（见[系统待办 S17](../backlog/system.md)），具备运行 Unicorn 2.1.4 的条件。

在决定是否引入 `sapd` 之前，需核对[工作区约束 §6](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守)的取舍：走 `sapd` + AMS 转发实现成本低且能直接消除 4.20 s 等待并恢复天气小组件，但需在 `Weather` 相关进程内替换 AMS 签名方法；若坚持零注入、走内核原生 `FairPlayIOKit` + `fairplayd` 路线，则需具备 UniXNU 的闭源 kext 预链接与软件 `IOAESAccelerator` 底座。

### 3.2 App Store 分层边界

- **首页与目录浏览**：HakiOS 在 [提交 `be9b2107`](https://github.com/oosexgang/hakios-xnu-kernel/commit/be9b2107)、[`705f1f1e`](https://github.com/oosexgang/hakios-xnu-kernel/commit/705f1f1e) 与 [`ea3a10b7`](https://github.com/oosexgang/hakios-xnu-kernel/commit/ea3a10b7) 跑通 iOS 27 App Store Today 页与 `amp-api` 目录。
  - `sapd` 配合 `inject_mescal.m` 产出 Mescal 签名；`inject_store.c` 补齐 storefront 并修复 `jetpackassetd` 首发加图死锁。
  - `inject_mad.c` 拦截 `mobileactivationd` 四个 MobileGestalt 熔断键使其短路激活；`inject_fairplay.c` 接管 `com.apple.fairplayd` MIG 立即返回错误防阻塞；挂钩 `NSPPrivateAccessTokenFetcher` 立即拒绝 Private Access Token，省去每次打开 App Store 固定等待 30 s 的超时。
- **Apple ID 登录（HakiOS 路线）**：`components/apple-id/src/inject_kc.c` 将 `akd` 写入 GrandSlam token 时的无密码不可用保护类 `akpu` 改写为 `cku`，并用 `absinthe_bag.h` 补齐 `absinthe-requests` bag。登录仍在 `adid` 的 `ADIProvisioningEnd` 报 `-42410`（服务端报 `MID is invalid`，`ec -80009`），`drivers/iokit/MiniFairPlay.cpp` 目前只记录 selector。
- **Apple ID 登录（UniXNU 路线）**：[PR `#324`](https://github.com/UniXNU/UniXNU/pull/324) 与 [PR `#150`](https://github.com/UniXNU/UniXNU-sheng/pull/150) 针对 macOS 27.3（`26C5035r`）预链接原版 `com.apple.driver.FairPlayIOKit`，在 `SoftwareAES` 派生 `0x899` 本地包装密钥，并以 `vmm-hide=adid,fairplayd,fairplaydeviceidentityd,akd` 让这四个进程读到 `kern.hv_vmm_present=0`。
  - 在 Xiaomi Pad 6S Pro（SM8550，12 GiB）上实测 `fairplayd` 持续存活、`akd` 完成 `LoginAndUpdateAccount Authenticated=1` 并创建 CloudKit、Find My 与 IdentityServices 子账号。
  - 实测同时列出三项剩余限制：`0x89c` selector 未支持；BAA 因缺少 SEP 密钥创建失败（`-26275`，非阻塞）；iCloud Keychain 因无本地密码、IDMS `401` 与 machine ID 不在列表而无法加入（`CDPStateError -5304`）。
- **下载并运行官方加密 IPA**：两家上游均未打通。HakiOS 在 `inject_store.c` 注释中明确商店会拒绝安装，UniXNU 的 macOS 27.3 实测仅止步于账户登录与子账号创建。我方继续维持[可行性调研](2026-11-27-fairplay-appstore-feasibility.md)定下的主力路径：宿主机离线下载解密后由 `TrollStore` 安装，或经 `TrollApps` 安装已解密 IPA。

### 3.3 APNs 推送服务

检索 HakiOS 全仓、`darwin/userland/root26-darwin.sh` 以及 UniXNU 全组织仓库与 issue／PR，均未发现 APNs 或 `apsd` 实现。`apsd` 连接 Apple 推送网关要求由苹果硬件信任链签发的有效激活记录与客户端证书。HakiOS 的 `inject_mad.c` 在本地短路 `mobileactivationd` 状态时明确不生成激活记录与证书，仅满足本地接口检查；UniXNU 即使预链接了 `FairPlayIOKit`，在 BAA 阶段仍因无真实 SEP 报 `-26275`。在没有真机合法证书体系的前提下，APNs 短期不可行。

2026-12-11 补充：NX789J 后续公开的实现记录了设备侧 `apsd` 使用软件证书身份连接 APNs，身份初始化仍需要一次外部 macOS 环境准备；K90 尚未验证该路径，也没有第三方应用远程通知端到端结果。前述判断仅反映 2026-12-01 对 HakiOS 与 UniXNU 的核查范围。更新后的 NX789J 与 K90 对照见 [APNs 专题分析](2026-12-11-nx789j-apns.md)。

### 3.4 原生 USB 支持

- **HakiOS 现状**：`drivers/board/` 与 `drivers/iokit/` 下无内核侧 USB 驱动，仅在 UEFI 侧新增了共享传输层（[提交 `958c7733`](https://github.com/oosexgang/hakios-xnu-kernel/commit/958c7733)），USB 控制器全程留给驻留 loader 运行 Fastboot。
- **UniXNU 现状**：[UniXNU/QcomDwc3](https://github.com/UniXNU/QcomDwc3)（SM8550，iPadOS 27 `24A446`）通过 `QcomDwc3Xdci : AppleUSBXDCI` 和 `QcomDwc3Xhci : AppleUSBXHCI` 复用未改动的 `IOUSBDeviceFamily`、`AppleUSBDeviceMux`、`IOUSBHostFamily`、`USBDeviceConfiguration` 与 `lockdownd`。
  - 文档记录 USB 3（10 Gbps）与 USB 2（480 Mbps）以 `05ac:12ab` 枚举、重新枚举、信任弹窗、Mac 配对及 `lockdownd` 启动通过；持续传输、安装应用、USB 3 反插与 Host 外设枚举待验。
  - `AppleUSBXDCI` 不执行缓存维护，驱动为 USB SMMU stream `0x40` 建立独立 stage-1 context，以 1 GiB 块做 write-back inner-shareable 恒等映射。
- **同 SoC 参考**：社区移植 `IssacL04/UniXNU-Pagani_SM8750` 已验证 Windows USB 2.0 枚举、USBMux 激活与 62078 端口连接，停留在 `lockdownd` `QueryType` 超时。
- **K90 落地前提**：对照[原生 USB 核查](2026-11-12-usb-debugging.md)，K90 暂缓原因为工程前置尚未满足。要落地原生 USB 需补齐三项：建立 23G90（arm64e／PAC）原版 kernelcache 闭源 USB kext 的预链接机制（或完整自写协议栈）；解决 DWC3 从 `xnuloader` 高通 `EFI_USB_DEVICE_PROTOCOL` 交出并在退回时恢复的协议（或在独立启动模式专供、保留明确看门狗复位）；放行 `mkjobs.py` 对 `lockdown`／`usb` 的过滤并支持按 `Sockets`／`LaunchEvents`／`RunAtLoad` 拉起 `com.apple.mobile.lockdown`。

## 4. HakiOS 工具链与工程实践的可借鉴项

1. **QEMU 零苹果资产全链路引导（`tools/qemu-kernel.sh`、`tools/qemu-root.sh`）**：使用静态构建的 `qemu-init` 打包极简 APFS 镜像，在 `qemu-system-aarch64` 中完整运行 UEFI -> loader -> XNU -> `/sbin/launchd`，支持串口日志、截屏、多核 SMP 与虚拟磁盘。适合在不连接真机时回归测试 XNU 核心补丁、APFS 写路径、loader 内存窗口算法与 bootargs。
2. **宿主硬件桩与统一变异测试（`workbench/`、`fakekernel/`、`mutate.sh`）**：`workbench/` 收录超过 100 项纯宿主 C／Python 测试，提供 `fakekernel`（覆盖 `proc_find(0)`、GIC、SPMI、TLMM、RSC、I2C 模型），默认开启 ASan 与 UBSan，支持 `qemu-aarch64` 交叉运行，并以 `mutate.sh`／`mutants.py` 统一校验单测检出能力。我方已有若干带 `--mutations` 的宿主测试，可收拢为统一框架。
3. **自动化代码卫生与防泄露门禁（`tools/lint.sh`）**：包含四项实用脚本。`tools/heredoc-python.py` 提取 Shell 脚本中内嵌的 `python3 - <<'PY'` 代码块交给 pyflakes／ruff 静态检查；`tools/check-publishable.sh` 扫描二进制、固件、苹果着色器、本机路径与密钥，可直接自动化[隐私提交约束](../../AGENTS.md#3-隐私信息提交约束必须遵守)；`tools/analyze-userland.sh` 与 `kernel/syntax-check.sh --analyze` 对双端驱动运行 Clang Static Analyzer；`tools/logcheck.py --against OLD` 按子系统解析运行日志并输出跨轮差异。
4. **板级数据与原厂设备树自动对照（`tools/boards.py`）**：将机型信息抽离为类 DTS 的设备包（`board.dts` + `soc.dtsi`）并统一生成内核、loader 与用户态表。`boards.py compare BOARD --dts FILE` 可把手工维护的硬件参数与原厂 Android 设备树逐项比对；`boards.py features` 从校验表自动生成文档并由测试防失同步。我方维护 K90 相机、传感器、温控与供电表时可复用同类核对方法。
5. **跨工作区设备锁与实时活日志（`bench`）**：多工作副本共享一台测试机时通过外部锁避免并发访问设备；`BENCH_FOLLOW` 在内核运行期间周期性抓取日志写入 `.live` 文件，内核挂死时仍保留完整前序输出。
6. **去苹果资产分发与通用引导（`tools/image.py`、`xnu-opencore`）**：`image.py publish` 产出不含苹果数据的镜像，用户通过 `image.py personalize` 用自有 IPSW 注入设备身份。`xnu-opencore` 则以通用 OpenDuet UEFI 加 `config.plist` 替代按机型编译 Mu-Silicium，支持经 ADB 采集参数并从内存引导。
7. **图形启动与缓存维护**：将 `backboardd` 中 CoreAnimation 着色器预热移出主线程（[提交 `236d3425`](https://github.com/oosexgang/hakios-xnu-kernel/commit/236d3425)），并用 `metal-cache-pull` 只保留匹配当前构建的 stage 缓存（[提交 `5aa84f50`](https://github.com/oosexgang/hakios-xnu-kernel/commit/5aa84f50)）。

## 5. UniXNU 工具链与工程实践的可借鉴项

1. **`XnuPrelink` 原版 `MH_FILESET` kernelcache 重链接体系**：直接解析苹果官方 `MH_FILESET` kernelcache，将原版内核替换为自编 XNU，保留指定闭源 kext 及其依赖；通过 `fileset_match.py` 做函数与数据符号匹配，支持人工审核的内部偏移绑定（如 `_ipc_kernel_map + 4`），重算 split-segment v2 重定位与 `corecrypto` HMAC，并以 `BTI c; B` 跳板加 `<stub>.original` 符号供自研驱动继承苹果基类。这套机制是 UniXNU 复用原生 USB 与 `FairPlayIOKit` 的底层基础。
2. **软件密码学观测与按进程参数隔离（`SoftwareAES`、`vmm-hide`）**：`SoftwareAES` 实现软件 `IOAESAccelerator` 派生每设备 `0x8a4`／`0x899` 密钥，并统计全部被拒绝的硬件 selector（例如在 macOS 27.3 实测捕出 `0x89c`），便于定位系统守护进程的实际依赖。`macos-vmm-present-proc-filter.patch` 通过 `vmm-hide` 仅对白名单进程将 `kern.hv_vmm_present` 报为 `0`，保持 AMFI 与其他进程行为不变，影响面清晰且可由启动参数开关。
3. **机器可校验的结构化移植档案（`porting.toml`、`porting-record.py`）**：`UniXNU-sheng` 将每个子系统的源码路径、输入、配置、步骤、实测结果与宿主检查项集中登记在 `porting.toml`，并由 `porting-record.py check` 在提交前核验改动路径对应的区域是否同步更新记录。这种路径与档案强绑定方式可降低多轮次协作时的文档漏同步风险。
4. **声明式多仓配置与协作规范（`board.toml`、`components.toml`、`unixnu.lock`、`LLM-Docs`）**：按 `ARM64 -> SoC -> OS -> Device` 分层合并配置，`./unixnu status --json` 统一输出组件锁定版本与补丁顺序。`UniXNU/LLM-Docs` 配套制定了未自测 PR 强制保持 Draft、负结果入库、多仓合并顺序与验证分级规则。

## 6. 对 K90 项目的建议顺序与核对边界

1. **优先吸收的工具链项**：落地 `check-publishable` 隐私与二进制防泄露扫描、`heredoc-python` 内嵌脚本检查，以及最小 QEMU 启动回归（验证 `xnuloader`、APFS 与基础内核补丁）；同步对照 `236d3425` 核查我方 `backboardd` 启动期着色器预热路径。
2. **需先决策的体验项**：若优先消除天气搜城 `4.20 s` 延迟并恢复天气小组件 `noWeatherData`（及可选的 App Store 首页浏览），可评估将 `tools/sapd` 适配到 K90。动手前须先决定是否接受在 `Weather`／`WeatherWidget` 内转发 AMS Mescal 签名，以对齐[原生对齐约定](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守)。
3. **中长期底座抉择**：原生 USB（[外设待办 S8](../backlog/platform.md)）与原生 `FairPlayIOKit`／Apple ID 登录共用同一前置条件，即 `23G90`（arm64e／PAC）kernelcache 闭源 kext 预链接能力；原生 USB 另需解决 DWC3 与 `xnuloader` 无人值守通道的归属冲突。在明确需要这两项能力前暂不展开。
4. **维持现状项**：APNs 推送与原生 App Store 加密 IPA 直接运行在两家上游均无突破，继续维持既有边界；第三方应用分发沿用离线解密加 `TrollStore` 路线。

本轮结论全部来自 2026-12-01 前可公开访问的上游提交、源码与文档，以及本仓已记录的真机实测结果。涉及 `sapd` 在 K90 的 `arm64e` 构建与运行、`23G90` `FairPlayIOKit` 请求的 selector 集合以及 DWC3 控制器交接，实际实施前均需单独做针对性验证。
