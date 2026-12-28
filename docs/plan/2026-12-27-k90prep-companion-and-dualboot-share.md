# K90 准备工具 `k90prep`、无 Gradle Android 伴侣与双系统文件共享设计（2026-12-27）

本文记录 Wave 5 Track I10 的三项工程设计与落地边界：单文件纯 Go 发布包准备工具 [tools/k90prep/README.md](../../tools/k90prep/README.md)、无 Gradle Android Root 双系统伴侣 [tools/android-companion/README.md](../../tools/android-companion/README.md)，以及裸机双系统共享交换分区与 iOS 26 `NSFileProviderExtension` 契约。三项设计在模式上参考 `tiann/iDroid` 的工具链与文件提供者接口，并按 REDMI K90（`annibale`）裸机双系统架构重新编写。

## 1. 纯 Go 单文件准备工具（`tools/k90prep/`）

### 1.1 设计目标与并行边界

现有 [assemble.py](../../tools/release/assemble.py) 依赖本机 Python 3.10+、`cryptography`、`7zz` 与系统 `liblzfse`／`libcompression`，在跨平台部署或移动侧驱动时门槛较高。`tools/k90prep/` 使用纯 Go 标准库实现零第三方依赖单文件工具（`CGO_ENABLED=0` 可交叉编译至 macOS、Linux、Windows），与 `assemble.py` 并行共存而不破坏现有发布脚本。

### 1.2 子命令与核心契约

- **`verify-release`**：读取解压发布包的 `manifest.json`，校验 `payload/kernel.bin` 已声明，拒绝绝对路径、`..` 目录穿越与符号链接逃逸，逐项流式核对 SHA-256，并可选校验 IPSW 目录内 `os.dmg`、`systemos.dmg`、`appos.dmg` 及 `kernelcache.macho` 的长度与哈希。
- **`fetch-ipsw`**：经 HTTP `Range` 读取远端 ZIP64／ZIP32 中央目录（支持 `PK\x06\x06` 与 `PK\x05\x06`，并校验 `206 Partial Content` 与 `Content-Range` 起始字节）；对未压缩大成员经 `.part` 文件断点续传，对 Deflate 成员流式解压，完成长度、CRC-32 与可选 SHA-256 校验后原子重命名落盘。
- **`aea-key` 与 `decrypt-aea`**：内置纯 Go RFC 9180 HPKE Base Mode（`DHKEM(P-256, HKDF-SHA256)` + `HKDF-SHA256` + `AES-256-GCM`），限定 WKMS 地址前缀为 `https://wkms-public.apple.com/fcs-keys/`，并支持本地 PEM 私钥离线验证；AEA1 Profile 1 解密器严格认证根头、每簇头、每分段与尾部填充 HMAC-SHA256 及分段 SHA-256，未压缩分段纯 Go 直接输出，LZFSE 分段经外部 `lzfse` 或既有 `tools/ipsw/aea.py` 处理。
- **`extract-fw` 与 `wifi-mac`**：纯 Go FAT16 读取器支持 `.img` 与 `.img.gz`，包含 BPB 合法性检查、显式 FAT32 拒绝、扇区对齐 `data_start`、LFN 与 8.3 文件名、0 字节文件处理与簇链成环检测，输出与 `mk-fw-wifi.py`／`mk-fw-bt.py` 一致的 `manifest.json`；`wifi-mac` 复用 `xnuloader/wifi_mac.py` 单播非零校验并以 `0600` 权限原子写入。
- **`assemble`**：串联发布包校验、IPSW 校验、固件提取并调用 `tools/release/assemble.py build` 完成 APFS 打包与 AVB 封装，支持 `--progress` 输出 `step <name>` 与 `progress <done> <total>` 结构化进度行。

## 2. 无 Gradle Android Root 双系统伴侣（`tools/android-companion/`）

### 2.1 架构与构建链

REDMI K90 运行裸机 A/B 槽位双系统，Android 侧只需要轻量 Root 切槽与只读预检工具。`tools/android-companion/` 仅依赖 Android SDK 命令行工具（`aapt2`、`javac`、`d8`、`zipalign`、`apksigner`），无 Gradle、无外部 Maven 依赖、无隐藏 API 反射，也没有后台定时轮询。

### 2.2 核心安全门控

- **槽位识别**：`RootCommands.classifyBootHeader()` 按[双系统部署手册 §5](dual-boot-setup.md#5-刷入双启动-loader-与切换系统) 的判据读取 `boot_a`／`boot_b` 前 2 页，`header_version == 1` 且第 1 页为 gzip 魔数（`0x1f 0x8b`）记为 `xnuloader`，`header_version == 4` 记为原厂 Android。
- **切槽前置拒绝**：`RootCommands.planSwitchToIos()` 在任一不安全条件成立时禁用切槽按钮：当前活动槽未知、`update_engine` 处于下载／合并期、`darwin_var` 已在 Android 侧挂载、双槽均为 `xnuloader`、或双槽均无 `xnuloader`。
- **AIDL 优先切槽与回读校验**：弹窗二次确认后优先经 `/system/bin/service` 调用 Stable AIDL `android.hardware.boot.IBootControl/default`（事务 `9` 切槽并校验 `Parcel(00000000...)`，再调事务 `1` 回读确认活动槽位已切到目标编号），仅在 AIDL 不可用或回读不符时回退 `bootctl set-active-boot-slot <idx>`，任一路径确认生效后才执行 `reboot`；失败时合并标准错误并展示给用户而不重启。
- **只读自检**：按需检查 `darwin`／`darwin_var`／`darwin_nvram` 分区节点、`/proc/mounts`、`ethtool -P wlan0` 出厂 MAC 可读性与固件源存在性，不向任何分区执行写操作。

## 3. 裸机双系统共享文件交换与 `NSFileProviderExtension` 设计

### 3.1 裸机双系统与同机虚拟机的本质差异

在 `tiann/iDroid` 等虚拟机方案中，Android 与 iOS 同时运行，`NSFileProviderExtension` 可经本地套接字实时转发请求到 Android。REDMI K90 为裸机双启动，两侧系统互斥运行：Android `/data` 由硬件内联加密（`dm-default-key` / FBEv2）保护，XNU 无法解密；iOS `darwin_var` 为 S35 共享块 APFS，Android 侧直接写入会带来跨版本元数据风险（见[可写 APFS §5.3](../analysis/2026-11-16-apfs-write-path.md)）。双系统交换目录必须与 `userdata` 和 `darwin_var` 物理隔离。

### 3.2 存储层方案对比

| 方案 | 分区与文件系统 | Android 侧挂载 | XNU / iOS 侧挂载 | 风险与取舍 |
| --- | --- | --- | --- | --- |
| 方案 A（推荐） | 在 UFS LUN 0 单独划出可选 `darwin_share`（如 2～8 GiB，Microsoft Basic Data GUID，exFAT 或 FAT32） | 原生 `vold` 或伴侣 App 按需挂载为 `/mnt/k90_share`（无 FBE 密钥冲突） | XNU 原生 `msdosfs`／`exfat` 只读或读写挂载至 `/private/var/mnt/darwin_share` | 不触碰 `darwin_var` APFS 元数据与 Android FBE；需要用户显式执行一次 GPT 扩容／切分。 |
| 方案 B（备选） | 不新增分区，在 `darwin_var` 内预留交换目录由 Android 侧 `apfs-tool` 离线写入 | 每次交换需离线运行严格对齐 S35 共享块语义的 `apfs-tool` | iOS 侧直接读取 `/private/var/mobile/Media/AndroidExchange` | 引入 Android 侧改写 `darwin_var` 的一致性面与回退风险，不推荐作为首期方案。 |

### 3.3 iOS 26 `NSFileProviderExtension` 接口契约

当方案 A 挂载 `/private/var/mnt/darwin_share` 就绪后，可在宿主 App（如 `AnnibaleControl.app` 或独立 `K90Exchange.app`）内嵌 `PlugIns/K90Share.appex`，直接对接 iOS 26 原生「文件」App（此前[FileProvider 对文件系统的要求](../analysis/2026-11-09-safari-download-fileprovider.md)已验证 23G90 `fileproviderd` 所需的 persona、sync-root fsctl、`va_document_id` 与 `va_write_gencount` 均已就位）：

- **扩展声明（`Info.plist` 与签名）**：`CFBundlePackageType = XPC!`，`NSExtensionPointIdentifier = com.apple.fileprovider-nonui`，配置 `NSExtensionFileProviderDocumentGroup`、`NSExtensionFileProviderSupportsEnumeration = true`、`NSFileProviderDefaultDomainEnabled = true`、`NSFileProviderDefaultDomainVisible = true`，首期置 `NSExtensionFileProviderReadOnly = true`；扩展与宿主共享同一 App Group entitlement 并经 `uicache` 注册。
- **稳定条目与版本语义**：以相对路径编码的不可变键作为 `itemIdentifier`（根目录为 `NSFileProviderRootContainerItemIdentifier`，拒绝 `..` 与符号链接逃逸出挂载点），`NSFileProviderItemVersion` 由 `(mtime_ms, size)` 生成，`NSFileProviderSyncAnchor` 对排序后的目录条目摘要取 SHA-256，确保每次切回 iOS 后「文件」App 能增量刷新变更。
- **分阶段权限**：第一阶段仅开放 `AllowsReading` 与 `AllowsContentEnumerating`（Android -> iOS 只读导入，零写入损坏风险）；待 exFAT／FAT32 写入路径与卸载同步在真机稳定后再启用第二阶段双向读写（`AllowsWriting`、`AllowsAddingSubItems`、`AllowsDeleting`）。

## 4. 验证覆盖与后续动作

- **已完成宿主验证**：`tools/tests/test-k90prep.py`（`go test -race` 覆盖发布包防穿越校验、ZIP32／ZIP64 断点续传与 CRC／SHA 核对、RFC 9180 HPKE 与 AEA1 篡改检测、FAT16 固件提取与 FAT32／成环拒绝，以及 4 平台 `CGO_ENABLED=0` 交叉编译）；`tools/tests/test-android-companion.py`（纯 Java `RootCommandsTest` 覆盖全部切槽安全门控与 Android 17 AIDL 回退，并在具备 `ANDROID_HOME` 时实编并验证 `k90-companion.apk` 签名）。
- **待真机验证项**：🔍 在 K90 Android 侧实装 `k90-companion.apk` 验证槽位探测与切槽重启；🔍 若用户同意在 LUN 0 增划 `darwin_share`，再实现并实测方案 A 的挂载与 `K90Share.appex`。
