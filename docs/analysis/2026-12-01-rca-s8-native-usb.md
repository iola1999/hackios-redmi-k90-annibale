# S8 原生 USB 根因排查（2026-12-01，2026-12-25 复核）

## 1. 结论与适用范围

K90 目前由 loader 运行 Fastboot。23G90 的 USB Device 组件可以划出独立的静态依赖范围，现有 K90 内核和上游预链接器不能直接组合启动。上游预链接路线的阻断点是内核重定位输入、fileset 修正代码遇到认证项即停止、驻留区冲突和缺少主动启动 XDCI 的入口。固件控制权及复位条件另见第 9 节。

12 月 25 日的[可行性与门槛](2026-12-25-native-usb-feasibility.md)给 448 个内核目标全部命名，核对了虚表与类大小，并提出不经过 fileset 的填入方式，该方式已于当日选定。当前判断以该文为准，本文保留地址、板级参数和计算过程。

[技术设计](../plan/2026-12-20-native-usb-design.md)给出实现顺序、接口与验收条件。[平台待办](../backlog/platform.md#2-电源与尚未完成的硬件能力)保留 S8 状态。本次只读分析未生成 KC，未操作设备。本文的内核源码路径相对 `hackios-xnu-kernel/`，XNU 源文件相对其 `xnu-src/xnu-12377.121.6/`。

## 2. 输入与复核方法

| 输入 | 版本及校验 |
|---|---|
| 原版 KC | `out/ipsw/v57/26/kernelcache.release.v57.macho`，同目录 `BuildManifest.plist` 为 23G90，72,712,192 字节。SHA-256 `a17cd978b8c20c5a1099d2bbd5a142e5cbc80f36fc85a6676d4b7fa9ea7d6165` |
| K90 样本 | `out/xnu12377-s33-aks12.bin`，22,198,896 字节。SHA-256 `51b62fa4d1a628e4671d280b3eaa5f509f1c0fb98504572b9d3e9ac9c548bae2` 与 `docs/progress/evidence/k90auto/kernel-12377-s33-aks12/kernel.json` 一致。登记为 `v0.3.0-15-g4aae580f04c8-dirty`，仅用于静态比对 |
| 用户态 | `hackios-xnu-userland` 的 `ios26/rootfs`、23G90 共享缓存和 `e01ea0a` 的任务生成路径。原版插件 Info.plist 的 SDK 标记为 23G81，不能单靠该标记判断系统构建号 |
| 上游 | [XnuPrelink 1e1e0f0](https://github.com/UniXNU/XnuPrelink/tree/1e1e0f006da7a807e96e91f5919cff16255aa514)、[24A446 ABI](https://github.com/UniXNU/UniXNU-sheng/blob/0f4b772a8606042fbe934f16ef28db4bd28b4bab/scripts/usb-xdci-24A446.json)、[QcomDwc3 094920d](https://github.com/UniXNU/QcomDwc3/blob/094920db1ce8348b079add904d037b815867c1b3/QcomDwc3.cpp) |

1. 按偏移读 Mach-O 头及载入命令。原版为 arm64e `MH_FILESET`，基址 `0xfffffe0007004000`，298 条 `LC_FILESET_ENTRY`。按子镜像段的半开 VA 区间归属引用，排除共享 `__LINKEDIT`。本文 KC 地址均为未滑动 VA。
2. 在文件偏移 `0x3efc000` 读取 `__PRELINK_INFO,__info` 的 `0x278000` 字节，取结尾填零前的 XML。`_PrelinkInfoDictionary` 有 316 项，含无代码的 KPI 记录。嵌套 plist 中负数地址按 64 位无符号数还原。
3. 外层 `LC_DYLD_CHAINED_FIXUPS` 在文件偏移 `72695808`，长 1362 字节。9 个段索引中 2、3、7 有链表。依照段起点和每页起点遍历，页长 `0x4000`。只对相交页读取数据，保留源地址落在目标组件的项，不能从组件首字自行起链。
4. 格式 8、cacheLevel 0 的指针目标为 `KC 基址 + (raw & 0x3fffffff)`，位 32–47 为 diversity，位 48 为地址参与标志，位 49–50 为 key，位 51–62 为下一项距离（单位 4 字节），位 63 为认证标志。步长为零结束。检查页界、重复位置和目标归属。
5. 对四个 `__TEXT_EXEC` 分段反汇编。以指令地址加符号扩展的 `imm26 × 4` 解析 B/BL，另按上游 `kc_image.py:scan` 跟踪 ADR、ADRP 与 ADD/LD/ST。未知指令终止寄存器跟踪，未解的页生产指令逐处核对。该方法统计静态位置，运行时经虚表、回调、类名和属性匹配产生的行为另判。

## 3. 最小设备栈与实际引用

[设备仓的 24A446 配置](https://github.com/UniXNU/UniXNU-sheng/blob/bdf1634c1dd5a153018588325080877a752880af/board.toml#L265)同时包含主机、存储、图形等组件。仅取设备模式时选三个显式根：`com.apple.iokit.IOUSBDeviceFamily`、`com.apple.driver.AppleUSBXDCI`、`com.apple.driver.AppleUSBDeviceMux`。

- 三个根经 `OSBundleLibraries` 引入 `com.apple.driver.usb.AppleUSBCommon` 及 `com.apple.kpi.{bsd,iokit,libkern,mach,private,unsupported}`。共 10 条元数据、4 个有代码的条目。六个 KPI 的版本均为 25.6.0。另保留 `com.apple.kernel` 文件集入口。
- [fileset_emit.py:rebase_collection](https://github.com/UniXNU/XnuPrelink/blob/1e1e0f006da7a807e96e91f5919cff16255aa514/fileset_emit.py#L123)会移除仅作依赖载入的 personality。只指定 XDCI、Mux 会丢掉 Family 的 configurator。XDCI 自身没有 personality。Mux 还要求 `IOResourceMatch=IOBSD`。
- `AppleUSBXDCIARM` 依赖 AppleARMPlatform、AppleTypeCPhy、IOAccessoryManager、IOPortFamily、IOUSBHostFamily 等，匹配 AppleARMIODevice 的 `usb-drd,t*`。这四个设备组件的声明和下表直接引用均未要求 IOPortFamily。`AppleUSBDeviceNCM` 另需 AppleARMPlatform、usb.networking、IONetworkingFamily。

以下是对同一份 XML 逐层展开依赖的对照，不做排除或裁剪。各行都以 S8 四组件为起点。代码数按具有 fileset entry 的 bundle 计，不含内核自身。

| 额外选根 | 元数据条目 | 有代码的条目 |
|---|---:|---:|
| 无 | 10 | 4 |
| AppleUSBXDCIARM | 41 | 33 |
| AppleUSBDeviceNCM | 41 | 33 |
| AppleUSBDeviceNCM、IOAccessoryPortUSB | 42 | 34 |
| IOUSBHostFamily、AppleUSBXHCI、AppleUSBHub | 41 | 33 |
| 上一行再加 AppleUSBDeviceNCM、IOAccessoryPortUSB | 44 | 36 |

### 3.1 引用计数

斜线前为指向原内核的位置数，后为该行按目标 VA 去重的数量。跨组件两列排除组件自身及内核。C、F 分别指 Common 和 Family。

| 组件 | 代码文件偏移、长度 | 全部链项（认证项） | 指向内核的链项 | 指向内核的 B/BL | 跨组件链项 | 跨组件 B/BL | 初始化项 |
|---|---|---:|---:|---:|---|---|---:|
| Common | `0x2693b80 + 0x5118` | 379（316） | 219/105 | 225/53 | 0 | 0 | 5 |
| Family | `0x30e12f0 + 0x27bd8` | 1820（1637） | 1377/343 | 1298/109 | C 3 | C 4 | 11 |
| XDCI | `0x3108ed0 + 0x1ec88` | 647（538） | 358/237 | 941/64 | C 1、F 72 | F 37 | 4 |
| Mux | `0x269bfa0 + 0x5890` | 354（302） | 285/261 | 291/68 | F 9 | F 18 | 2 |

- 共 3200 个链项，2793 个需要认证。2239 个位置指向 448 个不同的内核地址，其中 412 个在 `__TEXT_EXEC`、22 个在 `__DATA_CONST`、14 个在 `__DATA`。2755 处直接分支指向 186 个内核地址，全部包含在这 448 个地址内。448 是待绑定目标全集的静态统计，尚未在新内核上取得逐项匹配报告。
- 共解析 4624 处 PC 相对数据引用，均落在各自组件内。4625 条 ADRP 中 4623 条有直线消费者。另两条在 `0xfffffe0009697c1c`、`0xfffffe0009697dec`，分别经 x25、x20 访问 `0xfffffe000b437038`，仍在 Common 的 `__DATA`。这两个位置在移动 Common 数据页时也要处理。
- 原版内核和四个组件的 `LC_SYMTAB.nsyms` 均为零，外层 `imports_count=0`。`__auth_got` 中是链式编码。iOS 镜像自身没有内核地址的名字，可用同代 macOS 内核缓存的符号对照命名，见[可行性 §4.2](2026-12-25-native-usb-feasibility.md#42-无名地址可以自动命名)。删去 XDCI 后仍有 426 个不同内核目标，单独重写控制器驱动只能减少 22 个。

复算摘要使用 SHA-256。原 VA 均按 8 字节小端无符号整数连续编码，无头部或分隔符。

- 448 个内核目标 VA 去重后按数值升序排列：`a085deba5285bf703074391b9697a0f62c16bc11e58315b161f8cfa4e40671e3`。
- XDCI 虚表 280 个目标 VA 按槽序排列，保留重复项：`b04c58b746ccb43f2bfb2e0c162c5b416e7d75a378989312c4f183af19f06b3e`。全部 280 个 diversity 互异，每槽的认证标志和 addrDiv 都为 1，key 为 0。

### 3.2 可复核的绑定起点

| 23G90 目标 | 语义与复核位置 | K90 样本的对应符号 |
|---|---|---|
| `0xfffffe0007d97750` | IOService 虚表，构造路径 `0xfffffe000adb7590` 写地址点 `+16` | `__ZTV9IOService` |
| `0xfffffe000b256d28` | Family 元类构造从 `0xfffffe0008218ee8` 取父类 | `__ZN9IOService10gMetaClassE` |
| `0xfffffe000adb7584`、`0xfffffe000adb75dc` | Controller 父类构造、析构调用目的地 | `__ZN9IOServiceC2EPK11OSMetaClass`、`__ZN9IOServiceD2Ev` |
| `0xfffffe000aeede48` | 引用 `__cxa_pure_virtual`、`OSRuntime.cpp` 及行号 103 | `___cxa_pure_virtual` |
| `0xfffffe000adf7120` | 索引 0 查询，下一函数读取 `iommu-parent` | `__ZN8IOMapper19copyMapperForDeviceEP9IOService` |
| `0xfffffe000ac54658` | Mux 的 `newSession` 构造 IPv4 地址后调用，失败记录 `sock_connect failed` | `_sock_connect` |

原版 IOService 类名、大小参数见 `0xfffffe000adb766c` 至 `0xfffffe000adb7680`。K90 样本 `0xfffffff007b86428` 同样传入 `0x88`。自编 `__ZTV9IOService` 位于 `0xfffffff0072576a0`，跳过两项后有 168 个连续方法指针。23G90 XDCI 前 168 槽与原版 IOService 的 diversity 全同，其中 152 项直接继承，按槽对照 K90 得 152 对互不重复的候选地址。其余 16 槽由 USB 类覆盖。槽位相同仍需核对原型、成员布局和最终构建。

独立遍历原内核虚表所在页，确认 168 个地址点槽全部在 fixup 链上。四组件引用的 448 个内核目标中有 165 个也出现在这张表里。比 XDCI 直接继承的 152 个多出的 13 个，来自其他类对原版槽的引用。覆盖率计算先对目标 VA 去重，不能将 152 和 165 相加。

两份 `__LINKINFO,__symbolsets` 都是声明表。按 `AliasTarget` 优先、否则取 `SymbolName`，忽略仅含前缀的记录，保留原始空格。原版 6126 条记录得到 6075 个目标名，自编 5938 条得到 5887 个。比对自编样本 `nm -Uj` 分别缺 237、68 个名字，其中还含末尾带空格的声明。两项全局差集均不能用于计算 USB 的缺失数量。

## 4. 预链接工具与启动限制

### 4.1 输入格式与首次失败点

- `xnu26/build-macos.sh:173` 选择 ARM64、BCM2837、默认 DEVELOPMENT、`BUILD_LTO=0`，并设 `KEXT_CREATE_SYMBOL_SET=/usr/bin/true`。`31a-libkern%c++%OSKext.cpp.patch` 仅给回溯遍历加空表保护。
- 样本为 arm64 subtype 0 的 `MH_EXECUTE`，25 条载入命令，存在符号表和函数起点。没有 `LC_SEGMENT_SPLIT_INFO` 或 `LC_DYLD_CHAINED_FIXUPS`，`__thread_starts` 为空，也没有 `__fips_hmacs`。符号表无法说明每一处需要移动的指令和数据位于何处。

`makedefs/MakeInc.def:1123` 在 ARM64 构建中给 arm64e 子架构选取 `-Wl,-add_split_seg_info` 和 `-Wl,-kernel`。`:1143` 按 `ARCH_STRING_FOR_CURRENT_MACHINE_CONFIG` 选择子架构，同时独立嵌入 `__LINKINFO,__symbolsets`。当前构建脚本指定 arm64，解释了样本同时有声明表、缺少 split 记录的现象。`xnu26/patches/33-makedefs%MakeInc.def.patch` 还明确跳过 BCM2837 的 KDK KernelSupport 库。宿主 `xcrun ld -version_details` 报 27200 且列出 arm64e，只证明链接器识别这一架构。
- [fileset_names.py](https://github.com/UniXNU/XnuPrelink/blob/1e1e0f006da7a807e96e91f5919cff16255aa514/fileset_names.py#L36)的按名匹配要求原版保留符号。23G90 只能走 [fileset_match.py](https://github.com/UniXNU/XnuPrelink/blob/1e1e0f006da7a807e96e91f5919cff16255aa514/fileset_match.py#L1002) 的函数与数据比对。上游 [RELEASE-LTO 参考说明](https://github.com/UniXNU/UniXNU/blob/2d8ccca90233ae45f4e100ca7e97bdf668e2db4a/docs/drivers/xnu-prelink.md)使用额外内核辅助辨名。固定版本的 fixtures 只有 23F84、24A446、26C5035r。
- 即使提供完整匹配表，[fileset_layout.py:split_references](https://github.com/UniXNU/XnuPrelink/blob/1e1e0f006da7a807e96e91f5919cff16255aa514/fileset_layout.py#L46) 在本样本上也会进入 `Native image has no split-segment relocation information` 分支。它要求 v2 数据首字节 `0x7f`。后续 [fileset_segmented.py:patch_entry_header](https://github.com/UniXNU/XnuPrelink/blob/1e1e0f006da7a807e96e91f5919cff16255aa514/fileset_segmented.py#L291) 还要求唯一的 32 字节 `__fips_hmacs`。这是源码条件推导，未运行发射器。

### 4.2 地址空间预算

原 KC 在 `0xfffffe0007004000`。按上游算法迁至 K90 `VM_KERNEL_LINK_ADDRESS=0xfffffff007004000`，差值为 `0x1f000000000`。下表均为相对 **新 KC 根头** 的偏移。只代入现有样本的段尺寸，采用 [Layout](https://github.com/UniXNU/XnuPrelink/blob/1e1e0f006da7a807e96e91f5919cff16255aa514/fileset_layout.py#L103) 的保留位置与 16 KiB 对齐规则。

| 约束 | 计算结果 |
|---|---|
| 头和只读段 | 根头占 `[0,0x8000)`。原生 `__TEXT` 可放在 `[0x8000,0x1dc000)`，最早保留的 kext 文本从 `0x77bca0` 开始 |
| 常量 | 原生 `__DATA_CONST` 从 `0xc78000` 开始，加 `0x148000` 和 `__LASTDATA_CONST` 的 `0x4000`，到 `0xdc4000`。首个保留常量在 `0x10a36f0` |
| 代码 | XDCI 末端 `0x3127b58`，下一页 `0x3128000`。加原生 `__TEXT_EXEC=0xaa4000`、`__KLD=0x4000` 到 `0x3bd0000`。距离根 `__DATA` 的 `0x4174000` 尚有 `0x5a4000` |
| 数据 | 原生 `__DATA.vmsize=0x16f8000`，文件仅 `0xf8000`，其余 `0x1600000` 需要清零。原 KC 整个 `__DATA` 只有 `0x324000`。上游会在末尾另排 `__NATIVE_DATA` 并将该段按虚拟长度写入文件 |
| 集合下限 | 原文件 `0x4558000` 加原生 `__LINKINFO 0x48000`、`__LINKEDIT 0x540000`、搬出的 XML `0x278000`、`__KLDDATA 0x8000`、`__BOOTDATA 0xdc000` 和延后数据 `0x16f8000`，合计 `0x6534000`。尚未计入新增链表与函数起点表 |

loader 的 `boot_args.virtBase=0xfffffff004000000`。原内核最高段末端相对它为 `0x5b30000`，给辅助盘留 `0x24d0000`。按上表换成 KC 后，最低需求已达 `0x3004000 + 0x6534000 = 0x9538000`，零长度辅助盘也超过 `RESIDENT_RD_OFFSET=0x08000000` 达 `0x1538000`。四组件自身除共享 LINKEDIT 外的段长合计仅 `0x69266`，保留原集合跨度才是空间开销的主要来源。

- `tools/k90auto/make-payload.py:179` 和 `xnuloader/loader_05_layout_run_kernel.inc:182` 分别在宿主与 loader 检查同一驻留区边界。前者目前整文件读取，不能直接拿来检查这份大 KC。后者在驻留模式下要求内核末端和辅助盘之和不越界。普通容器另有 `PAYLOAD_CONTAINER_MAX=0x08000000`，包括头和填充。二者约束不同。
- 现有空 `__PRELINK_TEXT` 位于 `0xfffffff004004000`。直接填入旧段会低于 loader 检查的 `0xfffffff007000000`，触发 `unexpected kernel layout`。按上游重排的 fileset 根头能通过这道最低地址检查，仍受驻留区限制。

### 4.3 页长与返回入口

样本 `_arm_hardware_page_size` 在 `0xfffffff007009640`，文件偏移 `0x5640` 的 32 位值为 4096。`loader_return.c:648` 只在 `ARM_PGSHIFT == 12` 时实现 `loader_jump`。换成 16 KiB CPU 页会进入空分支。原始 KC 的链页和 loader 的 `PAGE_SIZE_MAX` 均为 16 KiB。

上游 `fileset_emit.py:18` 定义 `PAGE=0x4000`。`fileset_segmented.py:96` 用它分组并写入链页长度，`--page-size` 影响布局检查。XNU 的 `dyld_kernel_fixups.h:161` 用表内 `segInfo->page_size` 定位链。还需区分 CPU 翻译粒度、ADRP 固定的 4 KiB 页、mapper 页长和 IOVA 页表粒度。

### 4.4 早期启动与认证指针

| 位置 | 现有行为与影响 |
|---|---|
| `osfmk/arm64/start.s:751`、`osfmk/arm/arm_init.c:240` | 内层 `_mh_execute_header` 要有 `MH_DYLIB_IN_CACHE`，首条命令为 `LC_SEGMENT_64` 的 `__TEXT`。由当前头址减该段 VM 地址求 slide，再加 `VM_KERNEL_LINK_ADDRESS` 找外层头。loader 的 VA 到 PA 差值另算 |
| `osfmk/mach/dyld_kernel_fixups.h:114`、`:298` | 非 `HAS_APPLE_PAC` 分支遇到 `isAuth` 设置 stop，在写目标值前返回。外层停止遍历后续页与段。`arm_init.c:267` 调用处未检查返回值，日志宏为空。此时还没到 `loader_checkpoint(10)` |
| `xnu26/files/pexpert/pexpert/arm64/BCM2837.h:25` | 内核编译为 arm64，`SCTLR_EL1` 的四个认证使能位清零，EL1 与 EL0 都不做认证。四组件中静态可见 2876 条 BLRAA、263 条 BRAA、575 条 RETAB，此时按普通跳转执行，指针须以未签名形式写入。QEMU 的 EL1 测试见[可行性 §4.1](2026-12-25-native-usb-feasibility.md#41-指针认证不再是障碍) |
| `osfmk/arm64/arm_vm_init.c:2025` | 内层 `__PLK_TEXT_EXEC`、`__PLK_DATA_CONST`、`__PRELINK_DATA`、`__PRELINK_TEXT`、`__PRELINK_INFO` 保留有效地址与零长度。代码、常量与可写区从外层范围和内层边界导出。要求 `__LAST` 有地址、`__LASTDATA_CONST` 非空、`__PRELINK_TEXT` 小于 `0x03000000`。代码与常量区须同时成立 |
| `libsa/bootstrap.cpp:195`、`:244`、`:572` | 从 primary KC 读取非空 `__PRELINK_INFO,__info`，解 XML 后调用 `addKextsFromKextCollection`。引导器按名单加载内核组件、KEC，再发送 personality。登记扩展和启动其 C++ 运行时是两个步骤 |
| `libkern/c++/OSKext.cpp:2055`、`:6928`、`:8426` | 载入地址、长度、来源地址和 kmod 必须有效。fileset 内的扩展跳过单独 slide。`OSRuntimeInitializeCPP` 成功后才调用 `kmod_info->start`。`iokit/Kernel/IOCatalogue.cpp:636` 通过匹配项触发模块加载 |

四个 kmod 的 `address` 字段均在 `+0x9c`，是未入链的原版文本 VA。`start/stop` 位于 `+0xb4/+0xbc` 且都在链内。要区分这两类地址，尤其不能只遍历 8 字节对齐位置。XDCI 的 kmod 在 `0xfffffe000b4706f0`，入口分别指向 `0xfffffe000a12b178`、`0xfffffe000a12b1d8`。

## 5. 23G90 控制器 ABI

### 5.1 类边界与调用链

| 项 | 23G90 原始地址或偏移 | 核对方式 |
|---|---|---|
| `IOUSBDeviceController` | 大小 `0x430`，虚表符号起点 `0xfffffe000821b1b8` | `0xfffffe000a0f6b8c` 构造，`0xfffffe000a0f6bf4` 传大小，父类为 IOService |
| `__ZN12AppleUSBXDCIC2EPK11OSMetaClass` | `0xfffffe000a10f78c` | ARM 子类 `0xfffffe000a14bed0` 和 `0xfffffe000a14bf04` 调用，先构造父类再写 vptr |
| `__ZN12AppleUSBXDCID2Ev` | `0xfffffe000a10f7c0` | ARM 子类 `0xfffffe000a14bf30`、`0xfffffe000a14bf38` 尾调用。此处再跳到父类析构 |
| `__ZN12AppleUSBXDCI10gMetaClassE` | `0xfffffe000b470840` | 槽 7 返回该对象，`0xfffffe000a127fb0` 取相同地址。`0xfffffe000821d688` 是指向该对象的存储位置 |
| `__ZTV12AppleUSBXDCI` | `0xfffffe000821d698` | 地址点 `0xfffffe000821d6a8`，文件偏移 `0x12196a8`，280 个连续认证链项，结束偏移 `0x1219f68`。逐槽与 24A446 对照，280 项 diversity 全同 |
| 实例大小 | `0x2638` | 类名和大小见 `0xfffffe000a10f7e4`、`0xfffffe000a127fc8`。24A446 为 `0x2650` |
| `start/stop` | 槽 86、87，`0xfffffe000a1101c4`、`0xfffffe000a110e04` | start 从 `0xfffffe000821d2a8` 取父类表，经 `+0x2c0` 调用 `0xfffffe000a0f88b4`。部分失败路径在 `0xfffffe000a11094c` 已调用虚 stop |
| 寄存器映射与 VA | `+0x430/+0x438` | 平台层写入 `0xfffffe000a12be6c`、`0xfffffe000a12be9c`。基类 `0xfffffe000a110488` 检查两项，`0xfffffe000a111314`、`0xfffffe000a111330` 以字节偏移访问 |
| 参数块 | `+0x2610` 起四个 uint32 | `0xfffffe000a12be14` 写 16 字节，该苹果子类常量为 `[4,13,4,4]`。基类读取位置依次为 `0xfffffe000a110440`、`0xfffffe000a11e198`、`0xfffffe000a11e1e0`、`0xfffffe000a127650` |
| 周期端点计数 | `+0x574` | `0xfffffe000a115920` 递增，`0xfffffe000a116908` 对应释放，槽 276 的 `0xfffffe000a127f94` 读取该字段 |

24A446 的映射字段 `+0x448/+0x450` 和参数起点 `+0x2628` 在这里有其他用途。23G90 在 `0xfffffe000a110468` 已使用 `+0x448`，`+0x2628` 为日志缓冲指针，写入和释放路径见 `0xfffffe000a10fa60`、`0xfffffe000a110f40`。把 16 字节参数写到旧位置会破坏对象尾部。

`0xfffffe000a111080` 从 `+0x430` 取映射对象，调用其槽 5，随后在 `0xfffffe000a1110a8` 将两个字段一次清零。`0xfffffe000a11053c` 查询 provider 上的 `usb2phy-suspend`，按存在性写到 `+0x25dd`。后续两个分支在 `0xfffffe000a126a58`、`0xfffffe000a126e14` 检查该字节。参数块第二字写入 `GCTL[31:19]`，第三字写入 `DCFG[21:17]`，见 `0xfffffe000a11e1c4` 和 `0xfffffe000a11e20c`。

### 5.2 平台虚方法

编号从地址点的第 0 项开始。方法名取自 macOS 26.6.2（25G83）内核缓存中 AppleUSBXDCI 与 AppleUSBXDCIARM 的符号，按 diversity 对应到 23G90 的槽。返回类型不在符号里，参考 [QcomDwc3.cpp](https://github.com/UniXNU/QcomDwc3/blob/094920db1ce8348b079add904d037b815867c1b3/QcomDwc3.cpp#L521) 和 [gen-usb27-abi.py](https://github.com/UniXNU/UniXNU-sheng/blob/bdf1634c1dd5a153018588325080877a752880af/scripts/gen-usb27-abi.py)，括号内为该上游自拟的名称。23G90 的七个纯虚项都指向第 3 节的 `__cxa_pure_virtual`。每个槽还要保留原始 target、认证类型、key、地址参与标志和 diversity。

| 槽 | diversity | 方法（上游名称，省略 XDCI_） | 23G90 行为或调用点 |
|---:|---|---|---|
| 179 | `0x0e01` | `bool connectedWithAccessoryCable()`（KEEP_CONFIGURATIONS） | 纯虚，Family 在 `0xfffffe000a101a84` 选择配置处理路径 |
| 227 | `0x8455` | `uint32_t IOUSBDeviceController::defaultPowerState()`（DESIRED_POWER） | 原实现 `0xfffffe000a0fb2d8`，Family 在 `0xfffffe000a0fa6ac` 调用 |
| 267 | `0x2ece` | `bool connectedToUSBHost()`（TRANSPORT_ACTIVE） | 纯虚，`0xfffffe000a12046c` |
| 268、269 | `0xe49c`、`0xdb0b` | `IOReturn powerOn()`、`IOReturn powerOff()`（POWER_ON、POWER_OFF） | 纯虚，`0xfffffe000a11974c`、`0xfffffe000a119ca0` |
| 270 | `0x57aa` | `void initializePlatformSettings()`（PARAMETERS） | 纯虚，`0xfffffe000a110434` 调用，随后检查参数首字 |
| 275 | `0x7bca` | `IOReturn controllerReset()`（CONTROLLER_RESET） | 原实现 `0xfffffe000a11d42c`，`0xfffffe000a11dc64` 调用并检查返回值 |
| 276 | `0x9f75` | `uint32_t periodicTrafficActive()` | `0xfffffe000a127f90` 返回计数是否非零，上游保留此实现 |
| 277、278 | `0x2ab9`、`0xa1a7` | `uint32_t getPeriodicBandwidthUsage()`、`void updateSystemPowerManagement(XDCIPeriodicBandwidthUsage)`（PERIODIC_USAGE、PERIODIC_SET） | 纯虚，`0xfffffe000a115948` 返回值传给 `0xfffffe000a115984` |

### 5.3 延迟注册所需的现成能力

[UsbProbe.cpp](https://github.com/UniXNU/UniXNU-sheng/blob/bdf1634c1dd5a153018588325080877a752880af/package/UsbProbe.cpp) 在板级工作线程主动加载 XDCI，再用内核 kmod 上下文注册派生类。[构建入口 661–703 行](https://github.com/UniXNU/UniXNU-sheng/blob/bdf1634c1dd5a153018588325080877a752880af/scripts/build-gop-legacy-display-27.py#L661) 生成声明，752–812 行检查对象的虚表重定位、生成函数与数据绑定，并从指定对象分离早期初始化入口。

- 样本有 `_OSKextLoadKextWithIdentifier`（`0xfffffff007b4ca50`）、`_g_kernel_kmod_info`（`0xfffffff007ea9330`）、`OSMetaClass::preModLoad/postModLoad`（`0xfffffff007b1dbb0/0xfffffff007b1dc9c`）。现有 `ANNIBALE_OBJECTS` 入口还在传 Wi-Fi 对象，必须保留。
- `libkern/libkern/OSKextLib.h:688` 规定 Deferred 是等待 kextd 异步处理，其他错误也不能确认模块启动。上游额外放行 `kOSKextReturnStartStopError`，本方案只接受成功并复查元类。
- `libkern/c++/OSMetaClass.cpp:780` 在 preModLoad 成功后保持注册锁直到 postModLoad。postModLoad 按名称查找所属 kext 并拒绝重复类。区间内不能等待硬件或嵌套加载父模块。

## 6. DMA、配置与 mux 的实际调用

### 6.1 Mapper 查询

- 父类 start 在 `0xfffffe000a0f88d0` 保存 provider，`0xfffffe000a0f8cfc` 以该对象调用 `0xfffffe000adf7120`，结果存入 `this+0x3d8`。目标以索引 0 进入 `0xfffffe000adf712c` 并查询 `iommu-parent`。与 `iokit/Kernel/IOMapper.cpp:168` 对照一致。
- 有 mapper 时读虚表偏移 `0x548`，发布 `MapperPageSize`。无 mapper 分支可以继续到 `0xfffffe000a0f8f30`。XDCI 在 `0xfffffe000a110498`、`0xfffffe000a1104b4` 把它传给两次分配，Family 在 `0xfffffe000a0fd35c` 将其放入 x6 传给 DMA 命令创建路径。已选定的[恒等映射](../plan/2026-12-20-native-usb-design.md#63-恒等映射)使用无 mapper 分支，进入 start 前要确认没有全局 mapper。
- `IOMapper::copyMapperForDeviceWithIndex` 接受直接的 IOMapper 对象，传 OSData 时查 `gIOMapperIDKey` 并等待匹配。`IOMapper::start` 仅在 `fIsSystem` 为真时替换 `gSystem`。`IODMACommand.cpp:293` 在未给 mapper 且允许映射时查询全局 mapper。

### 6.2 描述符与命令

- 按 Apple DeviceTree 的节点头、32 字节属性名、长度低 24 位及四字节填充递归解析 `DeviceTree.v57ap.bin`，消费 359172 字节。`/device-tree/arm-io/usb-drd` 为 `usb-drd,t8150`，`configuration-string=stdMuxPTPEthValIDA`。另一处 `muxNcm` 属于 `rsm`。
- Family 先写 `ConfigurationType=unknownHardware`。`0xfffffe000a0f7e40` 和 `0xfffffe000a0f7f90` 分别对应启动参数和 provider 的 `configuration-string` 路径。成功后经 `0xfffffe000a0f7e68` 设置控制器的 `ConfigurationType`，随后写 `DefaultDeviceDescription`。
- 用 `tools/dsc/dsc.py` 查 `IOKit.framework/Versions/A/IOKit`。`IOUSBDeviceDescriptionCreateFromDefaultsAndController` 在 `0x197f339bc` 获取 service，`0x197f33a00` 先尝试 `/System/Library/AppleUSBDevice/USBDeviceConfigurationOverride.plist`，失败再读同目录 `USBDeviceConfiguration.plist`。本机只有后者。`0x197f34618` 路径通过 `IORegistryEntryCreateCFProperty` 读取默认描述及配置类型，并查 `configurations`。
- 23G90 plist 的 `standardMuxOnly` 与 `standardBringup` 都只有 `Interfaces=[AppleUSBMux]`、`Description=Apple Mobile Device`。`stdMuxPTPEthValIDA` 有九项，默认项为 PTP 加 mux。Family 自带四个 configurator personality，仅 `standardBringup` 只含 mux，其余为 `ncmBringup`、`ncmAuxBringup`、`iBridgeBringup`。`standardMuxOnly` 走用户态配置。
- `DeviceModeCarplay` 有一个默认配置，接口为 `AppleUSBNCMControlDirect`、`AppleUSBNCMData` 和 `IapOverUsbHid`。`DeviceModeCarplay2` 另加 `AppleUSBMux`。前两个功能由 `AppleUSBDeviceNCM` 匹配，第三个由 `IOAccessoryPortUSB` 的 `IAP USB Port` 匹配（`IOAccessoryDevicePort=2`）。该组件直接依赖 AppleARMPlatform、AppleOnboardSerial、IOAccessoryManager、IOSerialFamily 和 IOUSBDeviceFamily。
- `configd` 与 `USBDeviceConfiguration.bundle` 的 plist 都声明 `com.apple.SystemConfiguration.USBDeviceConfig`。插件导入控制器到达回调、创建描述、设置序列号与 UDID、选择配置和提交描述的 API。`SetPreferredConfiguration`（`0x197f34af4`）和 `SetDescription`（`0x197f34b88`）均走 `IOUSBDeviceControllerSendCommand`（`0x197f34a30`）。后者组装 `USBDeviceCommand` 与 `USBDeviceCommandParameter`，在 `0x197f34aa4` 调用 `IORegistryEntrySetCFProperties`。命令值分别为 `SetDevicePreferredConfiguration`、`SetDeviceDescription`。

### 6.3 设备端连接

`AppleUSBDeviceMux` 的 `newSession` 在 `0xfffffe00096a33bc` 构造长度 16、AF_INET 的 sockaddr，从会话 `+0x18` 复制两字节端口，写入小端字 `0x0100007f`，即 IPv4 回环 `127.0.0.1`。`0xfffffe00096a33ec` 调用第 3 节的连接函数。端口来自会话，62078 只用于 lockdown 入口。组件还包含 `handleMuxVersionInput`、`handleMuxTCPInput`、`IOSocketEventSource` 和接口激活、停用消息。

- 原版 `lockdownd` 在 `0x1000173d4` 匹配并释放 `AppleUSBDeviceMux` 服务，`0x100025f40` 注册通知，`0x100025fc0` 匹配 `IOUSBDeviceInterface`。唯一直接 `IOServiceOpen` 调用 `0x1000abeb4` 遍历从 `0x10011e808` 开始、步长 `0xa8` 的存储控制器表。`0x10008f328` 和 `0x10008f41c` 的结构体调用属于 CoreDebugTunnel 路径。
- `lockdownd` 接受回环连接前检查对端进程号为 0，并要求 `AppleUSBDeviceMux` 服务存在，用户态转发会被拒绝，见[可行性 §6](2026-12-25-native-usb-feasibility.md#6-配对对连接来源的要求)。
- 原版启动事件包含 `com.apple.lockdown.USBHost`，匹配 `IOResources` 的 `AppleUSBCableType=USBHost`，另三项 USB2.Device、USB3.Device、KIS 匹配 `IOPortTransportState`。`userland/build.sh:91` 在未显式传 JOBS 时加入 lockdown。`mkjobs.py:335` 保留 Unix socket、限制两种 IP 回环并删除 RemoteServices、LaunchEvents、RunAtLoad。缺少继承的 IP socket 会导致自行监听通配地址，见该处注释和 `userland/test_mkjobs.py`。
- 本地 `userland/root/xpc/launchd.plist` 是 30 项的基础缓存，含 lockdown，未见 configd。`tools/k90auto/package.py:add_rest_jobs` 默认另跑 `mkjobs.py --rest` 并检查标签和 Mach 服务冲突。该路径删除 KeepAlive 等启动条件。基础缓存、原版 plist 和最终载荷分开核对。

## 7. K90 板级资源

依据[合并设备树](data/annibale.dts.gz)解压后 25924–26055、12487 行附近及小米 `f66f8c8`。下列时钟和参数是原厂驱动选择，电源实际持有者、固件退出后的状态和物理链路仍需测量。

| 资源 | 地址、配置与范围 |
|---|---|
| wrapper | `ssusb@a600000` 覆盖 `0x0a600000 + 0x100000`。TCSR 动态状态地址 `0x01fc6000`。QSCRATCH 为 wrapper 加 `0xf8800`，HS_PHY_CTRL 再加 `0x10`，`UTMI_OTG_VBUS_VALID` 为 bit 20 |
| DWC3 | 核心从 `0x0a600000` 起，长度 `0xd93c`。全局窗口从 `0x0a60c000` 起。SPI 133 对应 INTID 165，电平高。wrapper 的电源事件和 DP/DM 唤醒源另列。`num-hc-interrupters` 属于主机路径，`qcom,num-gsi-evt-buffs` 属于 GSI |
| PHY | `qcom,usb-m31-eusb2-phy`，`0x088e3000 + 0x29c`。EUD enable/detect 为 `0x088e2000` 和 `0x0c278000`。第二 PHY 为 nop，QMP disabled，`maximum-speed=high-speed`，`dr_mode=otg` |
| 路由 | `/soc/qcom,pmic_glink/qcom,ucsi` 的 connector 连到 USB port。`qcom,wcd_usbss` 指向 SE3 上已禁用的 WCD939x 开关 `@e`。同总线 `fsa4480@42` 启用。repeater 位于 PMIH010X SID 7，基址 `0xfd00` |
| DMA | `dma-coherent`，apps SMMU SID `0x40`，`qcom,iommu-dma=atomic`。另有独立 USB audio SID。设备树 `dwc3_mem_region` 只有 `iommu-addresses`，没有 `reg` |

[of_iommu.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/iommu/of_iommu.c#L184)把无物理区域的声明处理为 `IOMMU_RESV_RESERVED`。按 64 位起点和长度解码，保留 `[0,0x90000000)` 与 `[0xf0000000,2^64)`。两者之间的 `[0x90000000,0xf0000000)` 是候选 IOVA，仍须扣除活动映射和设备限制。不能据此认定一段物理内存归 USB 使用。

### 7.1 时钟、复位与 PHY 顺序

1. [dwc3-msm-core.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/usb/dwc3/dwc3-msm-core.c#L4409) 在电源域丢失后的恢复路径先投票互连、启用 USB3_GDSC，再拉住 core_reset 1000–1200 µs 后释放。另有 sleep_clk_bcr 条件分支。不能对固件保留的工作域无条件重复此序列。
2. 同文件 4097–4146 行依次处理 XO、按条件打开 sleep、iface、可选 noc_aggr、core、utmi、bus_aggr。DTS 给出 core 常规 200000000、HS 66666667、断开 133333333 Hz。这里的 HS 降频分支还检查主机角色。内核只操作板上实际提供的时钟。
3. [gcc-sun.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/clk/qcom/gcc-sun.c#L1561) 中主时钟 RCGR、master、mock UTMI、sleep 的 GCC 相对偏移依次为 `0x39030/0x39018/0x3902c/0x39028`。CFG NoC 和 AGGRE AXI 为共享投票分支 `0x3908c/0x39090`。USB30_PRIM_BCR、QUSB2PHY_PRIM_BCR 位于 `0x39000/0x12000`。
4. [M31 驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/usb/phy/phy-msm-m31-eusb2.c#L553) 的常规 Device 路径依次开 vdd_refgen、vdd、vdda12，启动 repeater，再开 ref_clk_src、ref_clk，等待 1500–2000 µs。拉住 PHY reset 100–150 µs 后释放。EUD 调试已活动时原厂 Device 分支跳过后续复位和参数表。
5. [repeater-qti-pmic-eusb2.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/usb/repeater/repeater-qti-pmic-eusb2.c#L465) 先供 vdd18、vdd3，打开 `+0x46[7]`。普通 Device 路径按值、偏移成对读取 `qcom,param-override-seq`。`+0x50..+0x5b` 依次为 `00 0b 07 07 00 03 03 03 02 03 01 02`。Host、工厂和 global 表不合并。清 `+0xe8[6]`、`+0xed[6]` 的 Host 强制值。原厂最多读 5 次 `+0x08[7]`，未就绪时睡眠 10–20 µs，最后仍返回 0。K90 以真实 RPTR_OK 为准。

M31 的掩码写按下表从左到右执行，每项为十六进制的 `偏移/掩码/已移位值`。执行方式为保留掩码以外的位并回读，对应 [M31 表](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/usb/phy/phy-msm-m31-eusb2.c#L147) 和同文件 504 行。原厂明确选择 38.4 MHz 的 FSEL 编码，未测量本机实际时钟波形。

| 次序 | 内容 |
|---|---|
| init、FSEL | `94/02/02 50/02/02 b8/01/01 54/70/60` |
| override | `16c/0c/00 17c/0f/07 168/07/00 15c/03/00`，再处理板级 parameter override |
| reset | `64/08/08 64/04/04 3c/01/01 54/02/02 54/04/00 50/02/00 64/08/00 94/02/00` |

### 7.2 寄存器坐标

下表以 core 为基址，参见 [DWC3 core.h](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/usb/dwc3/core.h) 和 [gadget.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/usb/dwc3/gadget.c)。给 AppleUSBXDCI 的窗口已向前移到 core 加 `0xc000`，访问下表时应从偏移减去 `0xc000`。

| 组 | core 偏移与含义 |
|---|---|
| 全局 | `GCTL 0xc110`，`GSNPSID 0xc120`。`GHWPARAMS0..7` 从 `0xc140` 起每项 4 字节，`GHWPARAMS8 0xc600` |
| PHY | `GUSB2PHYCFG0 0xc200`，SUSPHY bit 6。DTS 有 `snps,dis_u2_susphy_quirk`、`snps,disable-clk-gating`、`snps,usb2-lpm-disable` 和 `snps,usb2-gadget-lpm-disable` |
| 事件环 n | ADRLO、ADRHI、SIZ、COUNT 为 `0xc400/0xc404/0xc408/0xc40c + 0x10*n`。SIZ bit 31 屏蔽中断，COUNT 用 `0xfffc` 取待处理字节数。只确认已消费字节 |
| 设备 | `DCFG 0xc700` 速度低三位为 0 表示 HS。`DCTL 0xc704` 的 CSFTRST 是 bit 30，RUN_STOP 是 bit 31。`DEVTEN 0xc708` 控制设备事件。`DSTS 0xc70c` 的 DEVCTRLHLT 是 bit 22，USBLNKST 在 21:18，4 表示断开 |
| 端点 | `DALEPENA 0xc720`。物理端点 n 的命令组从 `0xc800 + 0x10*n` 起，依次为 PAR2、PAR1、PAR0 和 CMD。Setup 由 EP0 传输状态机处理，XferComplete 属于端点事件 |

### 7.3 UCSI 与现有 GLINK 入口

设备树 13750 行起确认 `qcom,ucsi-glink` 与 MCA 共用 `PMIC_RTR_ADSP_APPS`。匹配的原厂驱动是 [ucsi_qti_glink.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/usb/typec/ucsi/ucsi_qti_glink.c#L25)，状态位见 [ucsi.h](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/usb/typec/ucsi/ucsi.h#L245)。

- `annibale_adsp.c:720` 打开通道，`:832`、`:862` 在收包锁下把完整消息传给 `annibale_pmic_glink_rx`。`annibale_battery.c:435` 只接受 BATTMGR owner 32778。UCSI owner 32779 会被丢弃。`adsp_pmic_glink_tx` 最多接受 512 字节，内部主动轮询 RX，不能在收包锁内调用。
- [UniXNU 的 QcomUcsi.h](https://github.com/UniXNU/QcomDwc3/blob/094920db1ce8348b079add904d037b815867c1b3/QcomUcsi.h#L138) 支持 48 和 528 字节两种缓冲。小米 QTI 驱动固定 48 字节，读、写和通知均按结构体长度校验。含 528 字节缓冲的写请求共 544 字节，会超过当前 K90 发送上限。真实回复长度由设备验收。
- `dwc3-msm-core.c:6276` 读取 `qcom,wcd_usbss`、`wcd_equ` 和 `wcd_equ_host`。`:7639` 描述 WCD 路径可用时按实际速度更新 DP/DM 和均衡器的逻辑。两份 K90 树中 `qcom,wcd_usbss` 与 `qcom,dp-aux-switch` 均需核对目标状态。`wcd_equ=0xc0` 仅保留作属性记录。SE3 的独立器件和路由判据见[外设设计 §8](../plan/2026-12-20-nonstandard-peripherals-design.md#8-type-c-模拟开关)。

## 8. 当前所有者与返回约束

- `xnuloader/loader_06_usb_entry.inc:64` 的 `start_attempted` 限制重复启动。菜单前即调用 `usb_start`。`loader_04_fault_payload_nvram.inc:391` 的载荷项 `usb` 用于留在 loader 等命令。`loader_06a_screen_ui.inc` 多处轮询，`loader_03_ufs_block_watch.inc:862` 在内核运行中仍然轮询。`loader_05_layout_run_kernel.inc` 返回时没有 USB 重新获取流程。
- `xnu/files/bsd/dev/annibale/annibale_battery.c:846` 和采样处直接读 `DCTL/DSTS`。映射失败时 `annibale_usb_host_attached` 返回 true、link 为 `0xff`。`annibale_input.c:208` 在明确无主机时忽略五指退出。停钟、断开、无映射都需要明确状态。
- `loader_04_fault_payload_nvram.inc:49` 在 `running_live` 有效时刷新主机活动时间。`wdt_arm` 请求 30000 ms，`wdt_set_ms` 将请求限制在 65000 ms 内并立即 PET。`loader_05_layout_run_kernel.inc:1018` 交接前请求 60000 ms，返回时改回默认值。以上均为请求值。
- `loader_03_ufs_block_watch.inc:849` 在预算为零或尚未超过预算加 60 秒时每 5 秒尝试喂狗。`loader_05_layout_run_kernel.inc:655` 在 armed 时预置 `hv_wdt_pet=1`。`xnu/files/osfmk/arm64/loader_return.c:1060` 立即运行并每 10 秒重新调度，另有返回路径与 `GenericARMPE::haltRestart` 直接调用 `hv_wdt_pet_NOW`。只停止一侧的定时任务无法保证停止全部 PET。
- 装载时 loader 在内核物理跨度内逐 8 字节找首个 `XNULIVE!` 和 `XNULDRST`。当前样本的文件偏移分别为 `0xdd9360` 和 `0x56a7f0`，各命中一次。前者包含指向日志、邮箱和录制区的指针，后者位于可执行段，loader 在跳转前写返回地址、checkpoint 和 VA 到 PA 差值。重排后须按加载后的内存检查，不能沿用文件偏移。

`loader_04_fault_payload_nvram.inc:542` 的 `nvram_fastboot_set` 在 `darwin_nvram` 两个 bank 后的 `[0x4000,0x5000)` 写一次性 `ANNFAST1` 标记。仅在无运行内核、无资源保留、无固件故障且 UEFI 持有 UFS 时可用。`:566` 的 consume 在菜单前读取，清除写入和 flush 结果未强制检查。此标记只能请求下次停留 Fastboot，不能独立说明复位来源或实例号。
- 原始静态记录见 `out/rca-2026-12-01/s8/notes.md`。`UsbDeviceDxe.efi` 的 Stop 入口为 RVA `0x1b94`。协议约束见 UEFI 源码 `Silicon/Qualcomm/QcomPkg/Include/Protocol/EFIUsbDevice.h:337`。恢复时先核查新启动实例，再允许发起下一轮。

## 9. 固件停止状态与 loader 初始化回归

K90 的 `UsbfnDwc3Dxe.efi` 在 RVA `0x4d34–0x4d74` 清除运行位并等待 `DSTS` 停止位；超时分支仍进入部分软件清理。有效实例的 `StopController` 包装在 RVA `0x33cc` 无条件返回成功。后续所有权交接需独立核对硬件已停、端点完成、DMA、IRQ 和 SMMU 映射。该固件协议的 `Stop` 契约也要求停用后停止访问旧实例，重新取得 Fastboot 的入口仍待验证。

loader 现在只在 `StartEx` 和两块传输缓冲均就绪后发布 USB 协议。调用过 `StartEx` 的半初始化状态留待复位。宿主新增五种故障和重复调用检查，现有恢复与持有状态各 16 种检查通过。手机版 EFI 在隔离目录编译、链接成功，尚未上机。USB 控制器交接仍待验证。[USB 启动回归](../../hackios-xnu-kernel/tools/tests/test-loader-usb-start.py)

固件在清除 `RUN_STOP` 前还有一段按待处理事件计数重试的循环，未找到独立迭代上限。首轮停止测试前须先确认不依赖被测 USB 和 XNU 调度的有界恢复。新增[离线判读器](../../hackios-xnu-kernel/tools/s8-usb-stop-report.py)分别报告 EFI 返回值、硬件停止位、事件环 0 遮罩及残留；即使两次样本均已停止，IRQ、SMMU、DMA 释放和恢复仍列为未验证。判读器不访问设备。

Haven 看门狗已有 loader 停止喂狗后复位的实测，未覆盖 EFI USB Stop 卡住、XNU 运行或其他核仍在喂狗。宿主检查确认 `armed` 只反映首次 `PET` 成功，不能确认请求的超时已生效。

- 当前驻留 Fastboot 可用：USB 枚举后保持 Fastboot、结束菜单倒计时，再重新查询 `product`、`build-id`、`result` 和 `ramdisk-state`。核对 `product=xnuloader`、预期 build-id、空闲状态和空常驻区，并确认后续查询成功。P13 沿用现行共享恢复流程。
- S8 独立复位：另需能区分复位前的 loader 实例与本次新启动的观测，并确认复位来源和耗时。原实例也可能以相同序列号应答新的查询；只有上述驻留读回时，复位仍记为未验证。原生接管前仍须确认有界的独立恢复、控制器实际停止及 DMA 清理。
