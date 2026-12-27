# K90 原生 USB 设备模式技术设计（S8／P26，2026-12-20，2026-12-25 改写）

适用于 REDMI K90（annibale、SM8750）、XNU 12377 与 iOS 26.6.2（23G90、V57AP）。[可行性与门槛](../analysis/2026-12-25-native-usb-feasibility.md)记录判断依据、空间计算和已定决策，[S8 静态分析](../analysis/2026-12-01-rca-s8-native-usb.md)记录镜像版本、地址、反汇编和板级参数。本文给出拟实施的接口与验收顺序，未改代码、未构建候选、未上机。

> 状态：K0（192 MiB 驻留线与 loader 单向 USB 交接锁存）、K1（`usb-bind-23G90.json`、`usb_inject.py`、`assemble.py` 接入、544 KiB 预留段与 `AnnibaleUsbInit` 骨架）、K2（QEMU 完整类注册与字典发布：`ctors=22 personalities=6 controller=0x430 xdci=0x2638`）及真机 D0／R1／D1／D2-Full（Wave 15～21，`hackios-xnu-kernel@bd24e0ef`：`480 Mbps` 枚举、Trust 配对、`TLSv1.2`、`AFC` 只读元数据、`DiagnosticsRelay` `4096 B` ZLP TX / `65537 B` 批量 TX / `202,102 B` `IOService` 批量 RX、自动静默回落 `xnuloader idle`）均已通过验证。默认仍保持 `annibale_usb=0`（Fastboot）。
>
> Wave 22 已完成 Stage D3 安全持久化可选启用实现与宿主 ASan／UBSan 及 XNU `arm64` 编译校验（闪存引导在 `annibale_usb=1` 且非安全模式下启用无 120 s 自动复位的持久化交接，保持 `annibale_usb=0` 默认值、菜单与安全模式 Fastboot 恢复及关机／重启／`loader_return` 完整静默），待真机在 D3 稳定性、热拔插与功耗回归中验收。12 月 20 日版本的 fileset 路线与紧凑布局演算已由预留段填入方式取代，原文见提交 `3aedc11`。

## 1. 结论与路线选择

**原版 USB 组件填入内核的预留段，由用户在自己的电脑上从 IPSW 提取。** Release 不含苹果代码。实现前先把 loader 的驻留线从 128 MiB 上移，给后续功能留出空间。

| 决策 | 方案 | 何时停止 |
|---|---|---|
| 组件来源（已定） | `assemble.py` 从用户的 IPSW 取内核缓存，提取四个组件和匹配字典，合成引导镜像时填入预留段，见 §2 | 摘要与本版本不符时停止合成 |
| 内核空间（已定） | 驻留线上移到 192 MiB，见 §3 | 新旧 loader 与载荷的组合检查不通过时不发布 |
| DMA 映射（已定） | 只覆盖系统内存的恒等映射，见 §6.3 | 出现全局映射器、路由冲突或翻译错误时中止 |
| 默认模式（已定） | 验收前默认 Fastboot。验收后从手机闪存启动默认原生 USB，电脑下发的载荷保持 Fastboot，见 §5.1 | 验收项回退时恢复默认 Fastboot |
| 真机时机（已定） | 宿主部分可随时做，真机部分等 [P33 拔线黑屏](../backlog/platform.md)定因 | P33 未定因时停在 K2 |
| 首个对外功能 | USB 2.0 High Speed Device，单个 AppleUSBMux 接口。按发现、QueryType、Trust、配对、会话、服务和持续传输分别验收 | 任一层失败，在该层保留现场。单次枚举只记枚举成功 |
| 交接 | 只在显式选择的一次性诊断载荷中交出 Fastboot。首次试验退出统一经过新一轮复位 | 没有独立截止机制、新实例标识或停止观测时，保持 Fastboot |
| P26 | [有线 CarPlay](../analysis/2026-12-14-p26-carplay.md) 单列 Host、角色切换、NCM、iAP2 与供电 | S8 通过后再扩大范围，现有无线任务和蓝牙流程保持原状 |

自写设备栈与内核 mux 留作备选，原版路线在真机失败时再评估，比较见[可行性 §7](../analysis/2026-12-25-native-usb-feasibility.md#7-路线比较)。

### 1.1 上游可复用范围

- [HakiOS Fastboot](https://github.com/oosexgang/hakios-xnu-kernel/blob/af2c28996a/arch/arm64/boot/src/usb.c) 和[独立 UEFI DWC3](https://github.com/oosexgang/xnu-uefi/blob/07b862a2a8b6272fa8167c5ac7e5b1208e252a67/boot/opencore/Platform/OpenDuet/Dwc3.h) 可用于核查固件枚举、端点和轮询。在已查的 common、darwin 材料中未找到原生 iOS 配对实测。
- [UniXNU QcomDwc3](https://github.com/UniXNU/QcomDwc3/tree/094920db1ce8348b079add904d037b815867c1b3) 与 [sheng 设备记录](https://github.com/UniXNU/UniXNU-sheng/blob/bdf1634c1dd5a153018588325080877a752880af/porting.toml#L1067) 在 SM8550、24A446 上报告 USB2/3 枚举、重枚举、Trust、Mac 配对、lockdown 会话与服务启动。持续传输、装应用、USB3 反插和 Host 外设实测仍缺。复用职责划分和验收流程，按 K90 重做私有偏移、PHY、时钟与 DMA。
- [Pagani 的 SM8750 记录](../analysis/2026-11-12-usb-debugging.md#1-上游已有的范围)在 21H461 达到 Windows 枚举、Mux 激活与 62078 连接，QueryType 超时。这是将传输、协议和配对分开验收的直接原因。

## 2. 苹果组件的提取与填入

### 2.1 发布与用户侧流程

| 环节 | 内容 |
|---|---|
| 开发时 | 用同代 macOS 内核缓存的符号给 448 个内核目标命名，生成绑定表。macOS 镜像只在本机使用 |
| Release 包 | 带空白预留段的内核、绑定表、填入脚本。绑定表只含偏移、名字和摘要，不含苹果代码与匹配字典 |
| `assemble.py ipsw` | 在现有三个磁盘镜像之外，多下载约 22 MB 的内核缓存并解压 |
| `assemble.py build` | 核对内核缓存摘要，提取、搬移、绑定、复核，再把填好的内核装入引导镜像 |
| 用户操作 | 命令和步骤不变，更新时重新执行合成并刷入 `boot-ios.img` |

`CommCenter` 与 `bluetoothd` 已按同样方式从用户的 IPSW 生成。填入脚本登记到同一套生成方法，发布参考的引导镜像摘要按填入后的结果计算。日常真机构建复用同一个脚本，避免两套实现。

### 2.2 构建产物

K1 已按下列接口实现并入库（位于 `hackios-xnu-kernel/tools/` 与 `hackios-xnu-kernel/xnu/files/`）。

| 产物 | 必填信息 | 拒绝条件 |
|---|---|---|
| `usb-bind-23G90.json` | iOS 内核缓存摘要、内核提交、四个组件的段范围、每个引用位置的类型与目标。内核目标写符号名，组件目标写组件内偏移 | 有目标未命名、同一地址对应不同含义、依赖未审核的猜测 |
| 内核预留段描述 | 各段起点、容量、填入标记的位置和版本 | 预留段重叠、容量不足、不在对应权限的映射内 |
| 填入标记 | 魔数、格式版本、iOS 构建号、绑定表摘要、各段实际长度 | 缺失或不匹配时内核不启用原生 USB |
| 复核报告 | 各类改写数量、反向解码结果、首个错误位置 | 存在未解析目标、越界、重复改写或残留的旧地址 |

### 2.3 绑定表的生成与维护

1. 四个组件是 `com.apple.driver.usb.AppleUSBCommon`、`com.apple.iokit.IOUSBDeviceFamily`、`com.apple.driver.AppleUSBXDCI`、`com.apple.driver.AppleUSBDeviceMux`。按函数顺序与 macOS 同名组件配对，再由调用目标、虚表校验值和数据引用得出名字，方法见[可行性 §10](../analysis/2026-12-25-native-usb-feasibility.md#10-复核数据)。
2. 每次内核构建都核对 448 个名字全部存在、1835 个继承虚表槽一致、基类大小一致。任何一项变化即构建失败。
3. 控制器类大小、虚表地址、280 个槽、七个纯虚项和私有字段偏移从[ABI 表](../analysis/2026-12-01-rca-s8-native-usb.md#5-23g90-控制器-abi)生成头文件，编译后逐槽比较。
4. 更换 iOS 版本时重新生成绑定表。摘要不符的内核缓存一律拒绝，不沿用旧表。

### 2.4 填入规则

- **指针与内层头**：3200 个链式指针改写为最终地址，不带认证签名。K90 内核关闭了指针认证，见[可行性 §4.1](../analysis/2026-12-25-native-usb-feasibility.md#41-指针认证不再是障碍)。同时将四个组件内层 Mach-O 头的 77 处段节原地址及 `__DATA` 中 4 处四字节对齐的 `kmod_info.address`（`+0x9c`）清零或改写为新地址，保证按字节扫描无 `0xfffffe00` 旧地址残留。
- **代码**：改写 4625 条 ADRP 和 5103 处 B/BL。各段搬移后保留地址的低 12 位，页内偏移指令不用改；唯一一处 `switch` 跳转表（`IOUSBDeviceFamily` `0xfffffe000a10c180`）以同在 `__TEXT_EXEC` 内的 `ADR` 锚点寻址，段间距离变化不影响目标计算。分支要求四字节对齐且落在 ±128 MiB 内。
- **匹配字典**：Mux 有一条，IOUSBDeviceFamily 有五条，按 XML 计约 5 KB。它们取自内核缓存的 `__PRELINK_INFO`，随只读段一起填入。填入前同时去掉 `CFBundleIdentifier`、`CFBundleIdentifierKernel` 与 `IOPersonalityPublisher`，使 `IOCatalogue.cpp:611` 的 `isModuleLoaded()` 直接按内建驱动处理，且不向 `OSKext::recordIdentifierRequest()` 登记未装载标识。
- **复核**：用独立的解码程序从填好的内核反向恢复每个引用，与绑定表逐项比较。脚本要能在 Linux 上运行，只依赖 Python 标准库。

## 3. 内核空间与布局

### 3.1 预留段

四段分别并入内核的同权限区域，容量按 16 KiB 对齐，已计入各组件保留页内偏移的最大填充。

| 段 | 组件实际字节 | 预留 | 权限 |
|---|---:|---:|---|
| 只读文本与匹配字典 | 64,690 + 约 5 KB | 96 KiB | 只读 |
| 代码 | 332,296 | 352 KiB | 只读、可执行 |
| 只读数据 | 31,688 | 64 KiB | 启动后只读 |
| 可写数据 | 2,020 | 32 KiB | 读写、不可执行 |
| 合计 | 430,694 + 约 5 KB | 544 KiB | |

未填入的内核同样带着这 544 KiB。预留段内容为零，现有功能不读取它。

### 3.2 驻留线上移

内核与根盘现在必须一起放在 128 MiB 以内，只余约 1.18 MB。这条线是 loader 的常量，各项限制与余量见[可行性 §4.4](../analysis/2026-12-25-native-usb-feasibility.md#44-空间)。

定为 192 MiB（`RESIDENT_RD_OFFSET=0x0C000000`）。填入 USB 组件后还余约 67.7 MB，主机模式组件和后续固件都放得下。

| 改动 | 位置 |
|---|---|
| 常量与交接锁存 | `xnuloader/loader_01_base_log_dt.inc` 的 `RESIDENT_RD_OFFSET`，以及 `loader_06c_usb_rest.inc`／`loader_03_ufs_block_watch.inc` 的单向 USB 交接锁存 |
| 打包检查 | `tools/k90auto/make-payload.py` 目前另写了一份 `0x08000000`，改为读取 loader 源码中的常量 |
| 测试 | `test-loader-ramdisk.py`、`test-payload-contract.py`、`test-boot-safety`（`xnuloader/test_boot_safety.py`）、`test-make-payload.py` 及单向交接回归，加入越过 128 MiB 的用例 |
| QEMU | K2 直接使用 `qemu/run.sh`（设 `QEMU_CPU=neoverse-n2` 与 `QEMU_EFI`）装载 `loader.efi` 和 `payload.bin`；`qemu/run-ios.sh` 的系统盘预置地址同步更新 |
| 说明 | `loader_return.c` 的收件区注释、[根文件系统](../analysis/rootfs-strategy.md) §4 的驻留偏移与容器上限表 |

| 组合 | 结果 |
|---|---|
| 新 loader，旧载荷 | 可启动，启动卷由 loader 按自己的常量放置 |
| 新 loader，新载荷 | 可启动 |
| 旧 loader，合计未超过 128 MiB 的新载荷 | 可启动 |
| 旧 loader，合计超过 128 MiB 的新载荷 | `plan_layout()` 在改写内存前拒绝，打印 `kernel and ramdisk overlap the resident image` |

上表由源码推出，需要用宿主测试和一次真机启动确认。Release 的引导镜像自带 loader，用户更新时会一起换掉。通过 USB 下发载荷的开发机要先刷新 loader。

根盘末尾到驻留线之间的内存归入内核静态区，不会还给系统。上移 64 MiB 就少 64 MiB 可用内存，占 13 GiB 窗口约 0.5%，占 9 GiB 窗口约 0.7%。

### 3.3 启动与回退

1. 预留段随内核段一起由 loader 装载，loader 的段检查、入口和地址换算不变。
2. 内核先核对填入标记的魔数、版本、构建号和各段长度，再读取其他内容。标记缺失或不符时记录原因，不登记任何苹果类，Fastboot 与其余功能照常。
3. 代码段与只读数据段在内核收紧权限之前已填好，启动过程中不改写代码。
4. 原生 USB 由启动参数控制，关闭时跳过全部初始化。参数名在实现时登记到[启动参数表](../analysis/boot-args.md)。

## 4. 模块启动与控制器接口

### 4.1 类注册顺序

组件不经过 OSKext 装载，由内核自己的一个入口按下列顺序初始化。板级代码编译在内核里，继承 AppleUSBXDCI，苹果方法的地址由预留段起点加固定偏移得出。

1. `AnnibaleDwc3Xdci` 与关联辅助类不定义文件作用域的 C++ 动态静态构造器，确认该编译单元不向内核全局 `__mod_init_func` 发射条目，从源头保证未填入或未启用时零执行。其 `OSMetaClass` 实例改为在注册函数内显式构造。
2. 在 `GenericARMPE` 注册及匹配目录就绪后启动一次工作线程。用明确的就绪通知替代固定休眠。
3. 核对填入标记，校验 66 个固定大小（`__kalloc_type`）和 13 个可变大小（`__kalloc_var`）的内存类型视图保持未处理静态初值（`kt_zv.zv_zone == NULL`、`KT_PROCESSED == 0`、`kt_heap_start == 0`）。XNU 仅在早期 `STARTUP_SUB_ZALLOC` 摄入类型视图，并在 `STARTUP_SUB_LOCKDOWN` 将 `__DATA_CONST` 锁为只读；四个组件统一经 `IOMallocTypeImpl` 与 `IOMallocTypeVarImpl` 的外部未处理分支落入 `KHEAP_DEFAULT` 或 `KHEAP_DATA_PRIVATE`，运行期不写 `__DATA_CONST`。
4. 调用 `OSMetaClass::preModLoad(g_kernel_kmod_info.name)`，返回空则停止。依次执行 Common、Family、XDCI、Mux 的 22 个初始化项，再显式构造 K90 子类元类，最后配对调用 `postModLoad(handle)` 并检查成功。四个组件的 `_realmain` 与 `_antimain` 均为空，没有其他启动函数要调用。
5. 查询 AppleUSBXDCI、IOUSBDeviceController、AppleUSBDeviceMux 等类，确认唯一可查、大小与绑定表一致。
6. 解析填入的匹配字典，用 `gIOCatalogue->addDrivers()` 登记。Mux 在接口与 IOBSD 到达后按原版条件触发。
7. K2 与 D0 阶段到此为止。D1 起先校验控制器已交出且板级资源齐备，再创建 `AnnibaleUsbNub : IOService`，设置属性、设备内存和中断上下文，注册后创建 `AnnibaleDwc3Xdci`，按 init、attach、start 各调用一次。采用显式实例化，不新增匹配同一 nub 的字典。

任何一步失败都不在本次开机重试，也不释放已登记的类。重复通知、软断开和拔插不得重复登记。部分 start 失败已触发虚 stop，按已取得资源幂等清理。无法确认 DMA、回调或映射停用时保留对象至复位。首版只做 Device，不加载 XHCI。

### 4.2 provider 与子类

| 接口 | 输入与行为 | 失败处理 |
|---|---|---|
| 设备内存 | nub 的 index 0 提供从 `0x0a60c000` 开始的全局窗口，首个映射参考上游长 `0x1000`。所有访问检查偏移和宽度。QSCRATCH、PHY、GCC 由板级代码单独持有 | 窗口不足或映射失败时拒绝 start。不能将 wrapper 起点直接传给基类 |
| 属性 | `bus-number` 为一字节零，`configuration-string` 为含结尾零的 16 字节 OSData `standardMuxOnly`。`u1-init-disable`、`u2-init-disable` 按 DTS 设布尔值。省略 `usb2phy-suspend`，基类按属性是否存在决定挂起行为。不设置 `iommu-parent`，见 §6.3 | 确认类型和有效长度。读取控制器最终 ConfigurationType，出现 unknownHardware 时先查属性和启动参数 |
| 中断 | 仅 source 0，返回 `kIOInterruptTypeLevel`。登记 target、action、refCon，严格配对 enable、disable、unregister。第二次 register 返回资源占用 | 不覆盖已注册 action。注销后不允许继续分发到旧对象 |
| 映射寿命 | `mapDeviceMemoryWithIndex(0,kIOMapInhibitCache)` 成功后写入 `+0x430/+0x438`，再进入原版 start。基类 free 会释放映射并清零两个字段。交付后派生类不得重复释放该引用 | 不用苹果 ARM 子类的 index 2。映射、VA、对象大小和字段偏移必须与[ABI 表](../analysis/2026-12-01-rca-s8-native-usb.md#5-23g90-控制器-abi)一致 |

生成头文件时保持 IOService 的 168 槽前缀，父类大小 `0x88`，Controller 大小 `0x430`，XDCI 大小 `0x2638`。平台私有状态放在派生类尾部，禁止复用基类保留位。将最终编译出的虚表逐槽与源清单比较。除构造析构、元类、start 等有明确覆盖意图的位置外，必须落到正确的原实现。七个纯虚项必须全部替换。

对 XDCI 覆盖的 IOService 槽 0、1、7、14、21、44、86、87、94、111、117、155、156、157、159、160 单独检查。除析构和元类外，依次涉及 free、init、setProperties、start、stop、terminate、getWorkLoop、callPlatformFunction 和五个电源管理方法。派生类未覆盖时必须保留 XDCI 或 Family 的实现。声明槽 168–279 时逐项核对目标文件重定位，方法原型只引用已经确认的调用约定。

| 平台职责 | 设计 |
|---|---|
| 槽 179、267、227 | `connectedWithAccessoryCable` 返回 false。`connectedToUSBHost` 只在当前角色为 Device、数据伙伴有效且板级准备完成时为真。禁止上总线时 desired power 返回 0，允许时限定调用 Family 原实现 |
| 槽 268、269 | 开启时复核数据角色和 VBUS，再按设备模式设置会话有效位。关闭时撤销会话、阻止新提交。硬件断电在 DMA 和中断退出后进行。错误返回 IOReturn，不能在状态未知时报告成功 |
| 槽 270 | 以单事件环、单中断验证，四字参数的上游初值为 `[1,0,4,4]`。23G90 反汇编确认槽 209（`0xfffffe000a12764c`）读取 `params[3]`（`+0x261c`）作为 `fMaxSpeed`（`2` 为 HS，`4` 为 SSP 10 Gbps），本机 HS-only 模式传入 `[1, 0, rx_nump, 2]`。苹果平台的四环参数不用于本机 |
| 槽 275 | 调基类 reset，检查成功再处理 GCTL。保存复位后的 PwrDnScale 到第二字，按硬件 RAM 和总线宽度计算第三字。设 Device、HS 及相应 quirks。基类后续还会写寄存器，启用总线前再读回 |
| 槽 276–278 | 276 保留。277 从 `+0x574` 取周期端点使用状态。首版仅接受 EP0 和 bulk，278 对零用量无需调节带宽。出现非零请求时停止当前配置并报告，不宣称具有周期带宽能力 |

## 5. 独立恢复与固件交接

### 5.1 选择方式与记录

原生 USB 与 Fastboot 占用同一个控制器，每次开机只能选一个。

| 启动来源 | 验收前 | D3 验收通过后 |
|---|---|---|
| 手机闪存中的引导镜像 | Fastboot | 原生 USB，菜单与启动参数可选回 Fastboot |
| 电脑通过 USB 下发的载荷 | Fastboot，诊断载荷可显式交出控制器 | Fastboot，诊断载荷可显式交出控制器 |

原生 USB 模式下 `oem log`、`oem sh`、截图和五指退回 Fastboot 都不可用，改用 [Wi-Fi SSH](../progress/2026-11-23-ssh-over-wifi.md) 或配对后经 USB mux 转发的 SSH。以下为验收前诊断载荷的约定。

使用单独的诊断载荷条目 `usb_handoff`，拟定值为 `stop-test` 或 `device-hs`，缺省由固件持有。只接受本轮显式下载并已校验的载荷。重复条目、未知版本、菜单自动启动、已有资源保留、selftest、与 `pi.usb_mode` 同时出现均拒绝。现有 `usb` 载荷项和 `usb_run_requested` 语义不变。

`xnuloader/mkpayload.py:add` 使用 16 字节名称、32 位长度及保留字。新条目沿用该格式，数据为小写 ASCII 原文，长度精确匹配，尾部按现有规则填充。解析器只接受已完整下载、长度和终止记录有效的容器。旧 loader 会忽略陌生条目，故宿主还须先校验支持本契约的 build-id 和接口版本。普通打包路径显式禁止该条目。

| 记录 | 写入者 | 字段与作用 |
|---|---|---|
| 单次授权 | loader | 版本、长度、启动实例、请求模式、载荷摘要、截止计数、计数频率。通过校验后消费一次；重启后默认失效 |
| 交接结果 | loader | `chosen` 下拟加 `annibale-usb-handoff`，版本化定长记录。含实例、模式、状态、Stop 返回、停机前后关键寄存器、已核验资源位图。缺失或不完整时 XNU 禁止访问控制器 |
| 运行状态 | XNU | 在已验证的 live 区扩展独立版本字段。单写者更新线缆代次、阶段、错误、IRQ、事件、映射计数、最后进展和是否静默。接收端核对版本、启动实例与序列前后一致 |
| 跨复位记录 | loader 与宿主 | 使用现有经确认可跨本类复位保留的独立记录区，登记实例号、最后阶段、截止时刻、最后 PET、复位来源和错误。与 panic、NVRAM、引导卷、载荷区隔离。没有确认可用的记录区或外部等价观测时，停在恢复演练前 |

宿主在停机前记录预期实例及时间。复位后先确认出现新的实例和独立复位来源，再检查菜单停留、`product=xnuloader`、预期 build-id、`result=idle`、空 ramdisk-state 和后续查询。必须验证异常重启不会自动重放诊断载荷。仅发生 USB 断连再枚举无法证明重新启动。

复用 `nvram_fastboot_set` 请求下次启动停留 Fastboot。必须在 loader 空闲、UEFI 仍持有 UFS、`block_enabled` 有效且无 held/fault 时完成写入、flush 和读回。随后才允许进入不可逆交接。若当前启动路径不满足这些条件，拒绝试验。新实例记录消费结果并验证标记已清除，再接受下一轮。`ANNFAST1` 块不存放观测日志。

在 `run_kernel` 完成窗口检查、`hc_init` 和 `block_start` 成功后，进入 `loader_save_ctx` 与 `kernel_resources_held` 置位前检查写入前提。此时当前请求仍由 loader 处理。先验证最后一次 Fastboot 回复的 IN 完成事件及队列排空，再写入并回读 `ANNFAST1` 标记，随即置位单向交接锁存（`usb_handed_off = 1`）。不调用固件 `UsbDeviceProtocol->Stop()`（`UsbfnDwc3Dxe.efi` 存在无界事件重试循环且 `StopController` 无条件返回成功），改由 loader 在本次开机剩余生命周期内永久禁止 CPU 0 访问固件 USB，硬件停机由 XNU 在内核侧执行（`stop-test` 与 `device-hs` 共用同一套单向锁存，前者在 XNU 完成硬件停机采样后直接等待限时复位，不启动 AppleUSBXDCI）。标记写入后取消试验也要保持下一次回到 Fastboot。

### 5.2 看门狗与截止条件

- 现有 `oem usb-rest N`（`loader_06c_usb_rest.inc`）在 N 秒到期后的 25 秒 `USB_RETURNING` 窗口以及内核退出时的 `usb_rest_run_over()` 都会恢复固件 USB 轮询，不能原样用于控制器接管。K0 在 loader 独立核心上扩展单向交接锁存：一旦进入交接，到期或内核异常退出均跳过固件 USB 轮询，仅经 UFS 刷写日志后执行 `psci_reset_attempt()` 并停止喂狗。
- 先在固件仍持有 USB 的前提下演练独立复位（R0）。用统一的硬截止时刻管理 loader 和 XNU 的全部 PET、SET_TIME、返回与异常路径。硬截止从准备交接前开始，后续心跳、主机流量和重试均不能延长。每个发送 PET 的入口都检查截止，试验期间优先只留一个喂狗方。
- 计时以硬件计数器与频率换算。要求设置、启用、查询及首次 PET 全部返回可接受状态，记录有效超时的实测上界。现有 `getvar watchdog`、主机静默超时、`loader_return_after` 和心跳检查都不足以承担该职责。各喂狗点见[静态分析 §8](../analysis/2026-12-01-rca-s8-native-usb.md#8-当前所有者与返回约束)。
- 分别演练 loader 无进展、XNU 继续调度但 USB 无进展、其他核仍活跃、正常退出和早期未到达。每种情形核对最后 PET、新实例、复位来源、实际耗时及下轮可启动。上界取本轮预设的硬截止预算加实测 watchdog 和引导恢复上界。缺少任一上界就不进入 Stop。
- 复位演练使用可丢弃的测试状态，停止写入、同步并保留全部未确认释放的 DMA 页。受控退出优先正常静默与复位。强制复位仅处理失联故障。五指、SSH、人工按键和失联后的 Fastboot 命令不参与独立恢复判定。

### 5.3 单一所有者状态机

| 状态 | 允许操作 | 退出条件 |
|---|---|---|
| `FW_ACTIVE` | 现有菜单和 Fastboot。正常载荷始终走现有路径 | 完成载荷、窗口、独立复位和当前资源检查，进入 DRAIN |
| `DRAIN` | 等最后一次回复的 IN 终态，停收新命令。只允许处理已提交传输的完成事件 | IN 回复完成、无排队命令、独立截止与 `ANNFAST1` 回读就绪后置位单向锁存进入 `RELEASED`；未改硬件且未锁存才允许退回 `FW_ACTIVE` |
| `RELEASED` | loader 永久停用本轮固件 USB 轮询与恢复，保留 UFS 存储与限时看门狗。XNU 校验交接记录并准备停机 | 交接记录完整且无 loader 并发访问时进入 `STOPPING` |
| `STOPPING` | XNU 屏蔽 `DEVTEN`，清 `DCTL.RUN_STOP` 并有界等待 `DSTS.DEVCTRLHLT=1`，遮罩活动事件环，随即将 SID `0x40` 切至内核恒等映射以隔离固件旧缓冲 | 超时或读回不一致进入 `RESET_REQUIRED`；连续两次采样满足停止判据进入 `HALTED` |
| `HALTED` | 保持必要供电，核对停止位、事件环屏蔽、IRQ、SMMU 隔离与固件定时器静默 | `stop-test` 记录两份样本后进入 `RESET_REQUIRED`。`device-hs` 完成 `DCTL.CSFTRST` 软复位且判据全部通过后进入 `DEVICE_IDLE` |
| `DEVICE_IDLE` | 注册 provider、控制器和配置，等待有效 Device 伙伴。未授权时保持软断开 | 有效角色、会话、描述符和 IRQ 齐备后允许 RUN_STOP |
| `ON_BUS` | 原版控制器消费事件，连接和总线复位由设备栈处理 | 拔线撤销连接代次、停端点并回 DEVICE_IDLE。退出、异常或无法确认角色变化进入 QUIESCE |
| `QUIESCE` | 先正常工作线程退出，随后执行不依赖调度的最终检查 | 记录已静默或资源保留。交接后的首版统一进入 RESET_REQUIRED |
| `RESET_REQUIRED` | 只允许保存安全的状态、等待独立复位或触发已验证的受控复位 | 下一次引导确认新实例后才允许 FW_ACTIVE |

### 5.4 单向锁存与内核停机细节

1. `loader_06_usb_entry.inc` 在 `oem run` 中先发 OKAY 后进入 `run_kernel`。现有 `fb_reply` 返回 void，忽略 `usb_tx` 的结果。诊断交接路径必须显式检查发送返回和本次 IN 的匹配完成事件，失败时拒绝交接。单向锁存置位后统一封锁菜单、`usb_poll_command`、IN 恢复、OUT 重排队、异常服务、`usb_rest_run_over`、返回菜单和 `usb_start`，仅停 watch loop 一处不足。保留非 USB 的 UFS 块服务。
2. 固件在 `EP1 OUT` 上常驻接收 TRB 且 `GEVNTADR0` 指向固件内存。不调用固件 `Stop()`，改由 XNU 在 `STOPPING` 阶段按序清零 `DEVTEN`、清除 `DCTL.RUN_STOP`、有界等待 `DSTS.DEVCTRLHLT=1`、置位 `GEVNTSIZn` bit 31 屏蔽中断，随即将 SMMU 流 `0x40` 切换至仅覆盖内核内存窗口的 stage 1 bank（从 SMMU 侧阻断固件旧事件环与旧端点缓冲），最后在进入 `DEVICE_IDLE` 前执行 `DCTL.CSFTRST` 复位全部端点与 FIFO 状态机。
3. 同时核查 [UsbConfigDxe 定时回调](../analysis/2026-12-11-usb-hotplug-after-boot.md#3-固件中的插线检测)。内核运行期间 loader 已屏蔽本核中断使该定时器不触发（见[热插拔分析 §4](../analysis/2026-12-11-usb-hotplug-after-boot.md#4-loader-轮询时检测停住的原因)），而单向锁存进一步保证内核退出或异常返回后直接走 `psci_reset_attempt()`，不恢复本核固件中断与菜单循环。
4. 以 [s8-usb-stop-report.py](../../hackios-xnu-kernel/tools/s8-usb-stop-report.py) 的输入格式保留 `board=annibale`、`stop_status`（内核停机路径填 `kernel-halt` 或对应错误码）、`before`、`after`。样本含递增 tick 及 `gsnpsid/dctl/dsts/gevntadrlo0/gevntadrhi0/gevntsiz0/gevntcount0`。其他环、IRQ、SMMU 与恢复记录另存，判读器严格检查键集合。
5. 基线须观察运行中且未 halt。供电和时钟可读时取两份停止后样本，核心 ID 一致、RUN_STOP 为 0、DEVCTRLHLT 为 1，所有活动事件环屏蔽且计数稳定。链路断开只用于解释主机状态。不得写零或主动消费旧固件事件来制造通过样本。
6. 锁存生效后禁止在本次开机再通过旧 UEFI USB 协议指针调用任何方法，首次恢复仅用完整复位。

## 6. 板级接管与 DMA

### 6.1 UCSI 与线缆状态

复用 [K90 的 PMIC GLINK 通道](../analysis/2026-12-01-rca-s8-native-usb.md#73-ucsi-与现有-glink-入口)。在完整消息交给电池解析前按 owner 分发。32778 维持 MCA 原行为，32779 由 UCSI 处理。收包锁内只检查、复制和唤醒，不发送新请求。工作线程在释放 RX 锁和电池锁后发包。与电池共享发送串行化，等待对端响应时不得占用发送锁。

| 字段或操作 | 首版契约 |
|---|---|
| GLINK 头 | 小端 owner、type、opcode 各 32 位。请求 owner=32779、type=1。每个连接代次最多一个在途 UCSI 命令。通道断开即使旧请求失效，清连接状态 |
| 读 `0x11` | 请求 12 字节，回复 64 字节。头后为 48 字节缓冲和 4 字节 ret_code，返回非零或长度不符均停止本次处理 |
| 写 `0x12` | 请求 64 字节，缓冲先清零，在 CONTROL 偏移 8 放 64 位命令，结尾保留字为零。回复 16 字节，检查返回值。写入确认与命令完成分开等待 |
| 通知 `0x13` | 24 字节，头后依次是 notification、receiver、reserved。记录 CCI 并安排工作线程读取最新状态。通知可早于写回复到达，分别缓存完成位 |
| 缓冲布局 | VERSION、CCI、CONTROL、MESSAGE_IN 相对数据区偏移为 0、4、8、16。CCI 的 7:1 为连接器，15:8 为响应长度，25–31 位依次为不支持、取消完成、复位完成、忙、ACK 完成、错误、命令完成 |

1. 先读版本和 CCI。SM8750 ADSP（`ver=0x110`）开机时可能已锁存 `CCI = 0x08000000`（`UCSI_CCI_RESET_COMPLETE`），且 `PPM_RESET=0x01` 与复位前 `SET_NOTIFICATION_ENABLE(0)` 采用异步写（仅等 `0x12` 写响应，不发射 `0x13` 通知），随每 20 ms 轮询 `READ (0x11)` 直到出现 `RESET_COMPLETE`（对应原厂 `ucsi_reset_ppm`）。复位后再启用 `SET_NOTIFICATION_ENABLE=0x05`、`GET_CAPABILITY=0x06` 并只操作已确认端口。每次事务受整体截止约束；原厂 `UCSI_WAIT_TIME_MS=5000` 用于单次 GLINK 等待，不能无限续期。
2. `GET_CONNECTOR_STATUS=0x12 | (connector << 16)`。确认完成且返回长度至少覆盖前四字节、未越 MESSAGE_IN 边界。先读 16 位 change，再读 16 位 flags。flags bit 3 表示 connected、bit 4 表示电源方向、bit 5 表示 USB 伙伴、15:13 表示伙伴类型。伙伴为 DFP（1）且确认数据连接后才进入 Device，UFP（2）、纯充电、音频、调试和未知状态不得请求设备上总线。
3. 消费结果后发 `ACK_CC_CI=0x04`，bit 17 确认命令，bit 16 仅在状态已读取后确认连接变化。忙时等待同一请求，收到错误、不支持或等待超时时撤销可用状态。重新读 CCI 处理合并通知。change bit 14 或连接断开重建时更新代次。超时后隔离旧回复，通道重新同步前不接续同 opcode 请求。首版不发 SET_UOR，不修改充电合同。

### 6.2 控制器启动顺序

1. 校验 RELEASED、实际实例、独立截止时间和资源位图。切断电池驱动的直接 MMIO 读取，等待旧读者退出。保存固件最后有效状态、资源持有者、时钟、复位、端口状态和旧 SMMU 路由。来源不明时复位。
2. 先验证固件保留供电的路径。检查 wrapper 的 TCSR 动态状态。原厂 `dwc3-msm-core.c:3727` 要求值为 `0xf`，读到禁用状态即停止。按[板级资源表](../analysis/2026-12-01-rca-s8-native-usb.md#7-k90-板级资源)核实供电、时钟和 EUD 状态，确认 MMIO 可读后检查 GSNPSID 与硬件参数。读到全一、零、错误 IP 或前后不一致时停止。
3. 先在无 DMA、无软连接的状态建立 §6.3 的恒等映射与 IRQ 上下文。只在确认旧控制器已停后允许 core reset。掉电恢复另按原厂 GDSC、BCR、时钟、M31、repeater 次序验证。未知板级资源、共享电源投票、SPMI 归属或 EUD 调试状态不得盲写。ADSP 正持有的 PMIC 外设须经其支持的控制路径操作。
4. 确认 USB2 数据伙伴和 Device 角色后才允许 QSCRATCH 会话有效。SM8750 eUSB2 HS-only 模式在 `QSCRATCH_HSPHY_CTRL` 置位 `bit 20 | bit 28`（`UTMI_OTG_VBUS_VALID | SW_SESSVLD_SEL`），不能沿用 SM8550 的 TCSR 地址和 SS 上电序列。方向由端口伙伴状态判定，禁止只凭 VBUS 或充电器在线作决定。
   - `:6313` 和 `:7640` 的 WCD 路径取决于实际开关。K90 的 `qcom,wcd_usbss` 指向已禁用的 `wcd939x_i2c@e`。本板跳过该均衡器写入，保留固件的数据通路。两种插头方向分别验收枚举和重连。
   - SE3 上的 `fsa4480@42` 有独立的寄存器定义。按[外设设计 §8](2026-12-20-nonstandard-peripherals-design.md#8-type-c-模拟开关)核实型号与布线，USB Device 阶段不切换模拟音频。
5. 通过基类 reset 管理 `DCTL.CSFTRST`，等待 bit 30 自清。按 `GCTL[13:12]=2` 选择设备模式，保留 `PwrDnScale` 并置位 `GCTL.DSBLCLKGTNG`；清 `GUSB2PHYCFG0.SUSPHY` 与 `ENBLSLPM`，清 `GUSB3PIPECTL0.SUSPHY`，并将 `DCFG` 限制为 HS 且清 `DCFG.LPMCAP`。只应用本机 DTS 声明且当前 IP 需要的 quirks，不复制上游对其他 PHY 的写入。所有硬件等待均受阶段截止约束，超时保存最后一次有效状态并停机。
6. 按[小米 gadget.c](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/f66f8c8bcbe38044fab61d44ea7f7c224f82b3ea/drivers/usb/dwc3/gadget.c#L2832)取 `depth=GHWPARAMS7[31:16]`、`width=GHWPARAMS0[15:8]`，仅 DWC32 再并入 `GHWPARAMS6 & 0x300`。用宽整数计算 `bytes=depth*width/8`，先排除不足 40 字节或不合理的参数，再计算 `min(16,(bytes-40)/1024)`。结果为零时停止并记录版本，不猜测硬件容量。核对 `DCFG[21:17]` 与第二、第三参数的最终值。
7. 由 AppleUSBXDCI 独占事件环、TRB、端点命令、EP0 三阶段和总线复位处理。平台层只提供映射、中断、PHY 和电源。按[寄存器坐标](../analysis/2026-12-01-rca-s8-native-usb.md#72-寄存器坐标)核对事件环地址、长度、pending bytes 及 EP0，检查软连接前没有并发消费者。禁止另起轮询器确认事件。

### 6.3 恒等映射

控制器的数据流 `0x40` 使用一个独立的 stage 1 翻译上下文，总线地址等于物理地址，属性为回写。映射只覆盖 XNU 管理的内存窗口，不包含 loader、固件和其他子系统的保留内存。参考实现是同 SoC 的 [`SmmuIdentity.h`](https://github.com/yzddmr6/onepluspad-2pro-macos/blob/c5dee36f/drivers/common/smmu/SmmuIdentity.h)。

取舍：控制器或设备栈使用了错误地址时，可能写坏系统内存中的其他内容，映射只能拦住窗口之外的访问。换来的是不用自写 `IOMapper`，传输路径上也没有逐次建立和撤销映射的步骤。

**建立**

1. 先准备页表和所需时钟，再获取 `annibale_apps_smmu.c` 提供的共享路由锁。锁内只做路由检查和有界寄存器事务，不分配、不等待服务。不得重置整个 apps SMMU。
2. 读 IDR0/1 求可访问的槽、bank 和寄存器页尺寸。检查每个有效 SMR 的 `((id ^ 0x40) & 0xffff & ~mask) == 0`。多重命中、宽掩码、读出全一、未释放的旧路由或来源不明均拒绝。即使 SMR 无效，TYPE_TRANS 的 S2CR 所指 bank 仍列为占用。
3. 排除保留、非 S1、已有 CBAR/CBA2R 配置、摄像头保留以及 LPASS 使用的 bank。读回目标槽未变才允许写。记录本次持有的 slot、bank、原 SMR/S2CR、上下文和代次。选择和提交必须在同一锁周期内完成或重新验证。
4. 先保持流量阻断，写入 TTBR、TCR、MAIR 和页表，验证 hypervisor 返回的 VMID，校验页粒度与输入输出位宽。样机的内存窗口上界为 `0xc00000000`，在 36 位以内，位宽按实际窗口检查。对页表写入做必要的可见性与 TLB 同步，确认无错误后才发布精确 SID 的翻译路由。

**使用与撤销**

1. nub 不设置 `iommu-parent`。`IOMapper::copyMapperForDevice()` 因此返回空，AppleUSBXDCI 走自带的无映射器分支，见[静态分析 §6.1](../analysis/2026-12-01-rca-s8-native-usb.md#61-mapper-查询)。反汇编确认 23G90 的 `IOUSBDeviceFamily`（`0xfffffe000a0fd374`）向 `IODMACommand` 传 64 位地址宽度，`AppleUSBXDCI`（`0xfffffe000a117864`）以 `-align` 生成 64 位物理掩码，无映射器路径支持高于 4 GiB 的物理地址。
2. `IODMACommand` 在没有设备映射器时会查询全局映射器。启动前确认本机没有注册全局映射器，启动后核对事件缓冲的总线地址与物理地址相同，不符即中止。
3. 传输页由 `IODMACommand` 在 prepare 与 complete 之间保持驻留。`dma-coherent` 仍需满足描述符发布和完成读取的内存顺序。
4. 映射在控制器整个使用期间保持不变。退出时先停控制器并排空事件，再阻断该流、失效 TLB，最后释放页表。无法确认控制器已停时保留页表和路由，报告 held。
5. 记录首个翻译错误的 SID、访问方向、地址和阶段。禁止通过扩大映射掩盖错误。

### 6.4 中断、拔插与退出

- `gic_v3_irq.c:289` 的 `gic_v3_spi_attach(165,false,...)` 在成功返回前会解除 GIC 屏蔽。`AppleUSBXDCIEventRing` 使用 `IOFilterInterruptEventSource`（`kIOInterruptTypeLevel`，`autoDisable=true`），在 ISR 内调 `disableInterrupt(0)`、在 `checkForWork()` 内调 `enableInterrupt(0)`，而 `GEVNTSIZ(0).INTMASK` 由 `EventRing` 自行管理。`AnnibaleUsbNub` 在 `fIrqLock` 保护下以 `gic_v3_spi_mask(165)`／`gic_v3_spi_unmask(165)` 控制 GICv3 电平源，不读写 `GEVNTSIZ(0)`，也不在 ISR 中操作共享路由锁。
- 工作线程注销时先阻止新分发，屏蔽源和 INTID，调用 `gic_v3_spi_detach` 等在途 ISR 退出，再清空引用，取消延迟回调并等待 workloop 排空。detach 内存在 busy 等待，不能从本 ISR 调用，也不能依赖在停核后完成。
- 每次插入产生新连接代次。区分数据伙伴、纯充电、挂起、断开和未知。断开时撤销会话有效状态及连接资源、停用接口、终止旧会话并等待在途命令收回。旧代次完成只能释放自己的资源。总线 reset 清地址、配置和会话状态，USB 栈重新接受枚举。角色变为 Host 时退出 Device，首版保持空闲。
- 改造 `annibale_battery.c` 和 `annibale_input.c` 的读取契约。FW_ACTIVE 保留现行读数，交接中或时钟不可用时返回未知，Device 使用控制器发布的带代次快照。电池 VBUS 继续依赖 MCA。五指手势只在明确允许时请求受控退出。插线前开机、开机后插线、拔插、纯充电都须验证功率和输入行为。
- 正常退出先在可调度上下文停用接口、停 DMA、排空 ISR、封锁 SID、同步并撤销映射。最终 `loader_return.c` 在 `psci_smp_others_stopped()` 成功后仅做有界、无锁核查。其他核未停、panic、仍有 DMA 或无法确认静默时走 `loader_jump(reason=3)` 保留资源。新增设备编号前核对现有编号及宿主解析，保留原有首个失败设备和其他失败位图。
- 即使静默成功，也不进入原 Fastboot 命令循环。返回侧不恢复可重新初始化 USB 的定时器，使用已验收的复位入口。若复位调用返回，维持资源保留并等待独立截止，禁止重用控制器或启动另一载荷。

## 7. 原版用户态与配对

### 7.1 从发布控制器到连接回环

| 顺序 | 责任方与操作 | 观察与失败定位 |
|---|---|---|
| 1 | 设备持有者发布 nub 和控制器，真实数据伙伴为主机时在 IOResources 发布字符串 `AppleUSBCableType=USBHost` | 线缆属性描述对端角色。不能伪造 IOPortTransportState。拔线撤销状态并核对事件可再次触发 |
| 2 | configd 加载原版 USBDeviceConfiguration 插件，注册到达回调，读取默认描述和配置表 | 查插件是否加载、服务是否签入、到达回调是否执行。单有 MachServices 声明仍缺运行确认 |
| 3 | IOKit 选择 `standardMuxOnly`，插件设置原生 serial 和 UDID 并发送描述与首选配置 | 对照[配置路径](../analysis/2026-12-01-rca-s8-native-usb.md#62-描述符与命令)检查命令及返回值。身份由系统提供，不硬编码上游 VID/PID、序列号或设备身份 |
| 4 | Family 创建 `IOUSBDeviceInterface`，接口带 `USBDeviceFunction=AppleUSBMux`。IOBSD 就绪后 Mux 匹配 | 核对接口归属和激活、停用消息。不能在控制器上添加同名属性代替接口 |
| 5 | 主机读取描述符、设置配置、完成 Mux 版本协商。设备端 Mux 按请求端口连接回环 | 检查端点方向与 HS 批量包长、传输完成、Mux 输入和 socket 错误。只见服务节点时继续核查接口激活 |
| 6 | 主机从 Mux 请求 62078，lockdownd 处理 QueryType 和配对，服务端口按会话返回 | 先确认 TCP 接通，再检查 plist 响应。日志出现 `Peer is unsafe` 时核对对端进程号和 mux 服务。记录错误类型与阶段，禁止保存配对私钥和完整设备身份 |

`IOService.cpp:5171` 的 `publishResource` 在值为空时会改用 `gIOServiceKey`。拔线时经 `IOService::getResourceService()` 撤销本驱动发布的属性，再通知匹配方。只清理仍属于当前代次的值。在通知锁外发布，检查第二次插入可重新匹配。

就绪条件允许乱序到达，配置前后都可能收到控制器、电源或线缆通知。所有回调在同一工作队列按当前代次重新计算是否允许上总线。重复通知不创建第二个控制器或重复提交描述。未准备好的依赖使用匹配通知，禁止同步等待自身所在的工作队列。

### 7.2 任务与载荷

1. `hackios-xnu-userland/userland/build.sh` 的显式任务列表保留 `com.apple.mobile.lockdown`。若覆盖 JOBS，仍须在最终缓存里验证该标签。Device 诊断载荷在 `mkjobs.py` 专用分支保留原版 `com.apple.iokit.matching → com.apple.lockdown.USBHost`，包括 IOMatchAll、IOMatchLaunchStream 和原始 IOPropertyMatch。初版不同时恢复 RunAtLoad 或其他匹配项。
2. 保持 MyUnixSocket、MyIPv4Socket、MyIPv6Socket 及其继承语义。TCP 62078 只监听 `127.0.0.1` 和 `::1`。保持 RemoteServices 当前策略。不要开放通配监听或全局放宽 DENY。单独验证设置中修改设备名、Wi-Fi 及既有服务。
3. 在相同诊断载荷中显式保留 configd 的原版启动条件和 `com.apple.SystemConfiguration.USBDeviceConfig`。若由 REST 收集，检查 `startup_triggers` 过滤及 Mach 服务去重。若需要显式任务，先登记后由 `add_rest_jobs` 排除重复项。对比原版、独立 plist、`mkcache.py` 结果与 `package.py` 最终 `xpc/launchd.plist` 的标签、socket、MachServices 和 LaunchEvents。仅改系统卷旁的 plist 无效。
4. 锁屏和 Trust 验收显式选择 `autounlock=0`，检查最终 cmdline 不含 `autounlock=1`。`tools/k90auto/boot_profile.py` 的桌面参数和 `loader_05_layout_run_kernel.inc:717` 的自动追加都要检查。区分首次未解锁、已解锁、重新锁定、拒绝信任与已配对重连。只用真实用户选择和系统授权结果。

## 8. 分阶段执行与验收

按表逐项推进，当前未排期。K0～K2 可随时做，D0 起等 P33 定因并取得真机授权。K0 的启动确认不涉及控制器接管，更新 loader 时另行取得授权。组件填入与恢复演练可分别准备，真正交接前两项都必须通过。真机阶段遵守[协作手册](debugging-and-collaboration.md)与[设备测试手册](device-test-playbook.md)。每批最多三轮，单轮只改变一个变量。下列阶段不构成当前真机操作授权。

| 阶段 | 动作及通过条件 | 失败时保留的结果 |
|---|---|---|
| K0 空间与锁存 | 按 §3.2 上移驻留线至 192 MiB，并在 loader 合入单向 USB 交接锁存，更新打包检查和测试。宿主测试通过后，随一次 loader 更新在真机确认新旧载荷都能启动 | 失败组合、loader 日志和布局数值 |
| K1 填入 | 绑定表、填入脚本、复核程序、内核预留段与初始化入口入库。填入后的内核逐项复核无误且无旧地址残留，变造单个目标、页界或长度必须被拒绝。未填入的内核与现状行为相同。Linux 上合成一次 | 第一个错误位置、所属组件和预期目标 |
| K2 QEMU | 用 `qemu/run.sh`（`QEMU_CPU=neoverse-n2`）启动填入后的内核，执行 §4.1 的第 1～6 步，类全部登记，匹配字典可查 | 内核日志、未登记的类和失败的初始化项 |
| D0 只登记类 | 真机启动填入后的内核，不访问控制器。桌面、Fastboot、睡眠与现状一致 | 早期 checkpoint、内核错误、重启和退出状态 |
| R0 独立恢复 | 按 §5.2 演练并确认停止全部 PET 后能在界限内回到新实例，下一轮仍可启动 | 缺任何独立观测时维持固件所有权 |
| R1 锁存与停机 | 使用 `stop-test`，验证 loader 单向锁存、XNU 清除 `RUN_STOP` 并等待 `DEVCTRLHLT`、两次采样、SMMU 隔离与限时复位。全程不启动 AppleUSBXDCI | 分开报告锁存状态、硬件停止位、事件环屏蔽、IRQ、SMMU 和复位恢复 |
| D1 接管与枚举 | 使用 device-hs。先保持软断开，完成资源核验、恒等映射建立与撤销、IRQ 注册与释放。再接通总线，主机完成 GET_DESCRIPTOR、SET_ADDRESS、SET_CONFIGURATION。检查单 mux 接口、bulk IN/OUT、HS 速度和实际连接代次 | 路由读回、翻译错误、最后一个成功的控制请求、实际速度、事件计数和首个失败端点 |
| D2 会话 | Mux 发现 → 版本协商 → 62078 → QueryType 返回 `com.apple.mobile.lockdown` → 用户确认 Trust → 配对 → StartSession → 启动获准服务并完成一次请求响应 | 分别记录协议返回和服务错误，配对拒绝必须按预期拒绝 |
| D3 稳定性 | 用可丢弃文件做双向连续传输，比较字节数和摘要，记录持续时间、有效吞吐、错误和重连。测试两种方向、热拔插、总线复位、挂起恢复、纯充电、锁屏和下轮启动 | 每轮记录 IRQ、未完成命令和映射数、功耗、充电、系统进程及退出状态。480 Mbit/s 是链路标称速率 |

内核仓宿主回归沿用 `tools/tests/` 下的 `test-loader-usb-start.py`、`test-s8-usb-stop-report.py`、`test-loader-lifecycle.py`、`test-loader-nvram.py`、`test-annibale-apps-smmu.py` 和 `test-psci-smmu-reclaim.py`。载荷与任务另看 `tools/k90auto/tests/test-make-payload.py`、`hackios-xnu-userland/userland/test_mkjobs.py`。

新增用例覆盖跨页指针、旧实例、重复 Stop、超时后迟到的完成、共享 bank、角色切换和缓存不一致。执行前先确认测试所需构建及临时目录，在同一批次内清理。

## 9. P26 有线 CarPlay 边界

传统有线流程中车机先作主机，随后手机切换成主机。S8 的单 mux 配置只用于验证原生设备连接。后续按[CarPlay 专题](../analysis/2026-12-14-p26-carplay.md)独立验收以下能力。

1. 核实车机要求的初始 Device 配置、配件识别、角色切换请求和供电保持。将 USB 数据角色与 Type-C 电源角色分别记录。未确认电源策略时不驱动 VBUS。
2. 停用 Device，撤销接口和会话，确认无旧 DMA、IRQ 和翻译后复位控制器，再进入 Host。新建 XHCI、HostFamily、Hub 和配件驱动的依赖与空间表。手机保持 USB2 速度上限，需实际枚举外设。
3. `accessoryd` 的原版 `com.apple.accessoryd.matching.usbHost` 需要 `IOUSBHostInterface`、`SupportsIAP=true`、`IOMatchLaunchStream=true`。当前 REST 仅保留相关无线触发。确认真实 provider 后再恢复对应事件，测试 iAP2、认证、NCM 接口、IP 会话、音视频和输入。
4. 针对只使用 Device 模式的配件，按[23G90 配置和接口](../analysis/2026-12-01-rca-s8-native-usb.md#62-描述符与命令)区分 `DeviceModeCarplay` 和含 mux 的 `DeviceModeCarplay2`。仅加入 NCM 和 IOAccessoryPortUSB，声明依赖就扩至 34 个可执行条目。单独验证配件要求、拔线、连接失败、切回 Device、重新配对和退出后恢复。

## 10. 当前交付与下一步

- ✅ 已完成：四个组件的依赖及引用计数、类布局和纯虚项、448 个内核目标的命名与存在性核对、1835 个继承虚表槽和类大小核对、板级参数及用户态回环路径。
- ✅ 已完成（K0 宿主验证）：`RESIDENT_RD_OFFSET` 上移至 `0x0C000000`（192 MiB），`make-payload.py` 改为直接读取 loader 常量并禁用 `usb_handoff`，`mkpayload.py` 支持 `--usb-handoff stop-test|device-hs`，`xnuloader/loader_04a_usb_handoff.inc` 实现单向 USB 交接锁存、`ANNFAST1` 回读验证、硬截止喂狗与中断屏蔽保持；`loader.c` 通用与手机双目标编译及 20 项 loader 宿主测试全部通过。
- ✅ 已完成（K1 宿主验证）：正式绑定表 `hackios-xnu-kernel/tools/usb-bind-23G90.json`（448 目标、1835 继承槽、零苹果代码）、纯标准库提取／填入／反向解码复核工具 `usb_inject.py` + `usb_macho.py`、`tools/release/assemble.py` 可选 `usb_bind` 接入、544 KiB 文件承载预留段 `osfmk/arm64/annibale_usb_reserve.s`、零静态构造器注册骨架 `iokit/Kernel/AnnibaleUsbInit.cpp`（由 `annibale_usb=1` 显式开启，默认 0）与 `AnnibaleUsbStamp.h` 校验器；`test-annibale-usb-stamp.py`、`test-usb-inject.py` 及 3 项发布脚本测试全部通过（实测 23G90 内核缓存填入复核 0 处 `0xfffffe00` 残留）。
- ✅ 已完成（K2 宿主与 QEMU 验证）：QEMU `neoverse-n2` 通过完整 4 组件类注册与 6 项匹配字典发布；`usb_inject.py` 对 `0e3bcccf` 内核与 23G90 内核缓存复核 0 处旧地址残留。
- ✅ 已完成（D0 真机验收，Wave 15，`hackios-xnu-kernel@c63f0c02`）：普通 Fastboot 载荷带 `annibale_usb=1`（不交接控制器）在 K90 真机通过 `D0 survey`，`kern.annibale.usbc_state` 报 `s8 stage=1`、`gsnpsid=0x33313130`、`tcsr=0xf`、`smmu=0/3/5`（`free_cb=5/77`）、`cls=1`，Fastboot 与桌面无回归。
- ✅ 已完成（R1 真机验收与 UCSI 异步复位修复，Wave 16，`hackios-xnu-kernel@b5a209f3`）：合入 `PPM_RESET` 异步写与 20 ms CCI 轮询回退、`ucsi_glink_gen` 同步及 `s8_stop_report` 缓存；K90 `--usb-handoff stop-test`（60 秒）实测 `s8 stage=2 ho=0 own=4 smmu=0/3/81 ucsi=0/0`，`s8-usb-stop-report.py` 校验 `rc=0`（`halted-observed`、`dctl=0x90f00000 -> 0x10f00000`），到期经 `ANNFAST1` 自动回到 `xnuloader idle`（`t=83s`）；同版 `device-hs` 探针确认 UCSI `ver=0x110`、`allow_dev=1`（`ucsi=0/1`、`cable=1`）。
- ✅ 已完成（D1 高速枚举真机验收，Wave 17，`hackios-xnu-kernel@6ff465d1`）：合入 GICv3 SPI 165 `disableInterrupt`/`enableInterrupt` 掩码、`params[3]=2` HS 最大速度与 SM8750 eUSB2 DWC3 quirks；K90 以 `--usb-handoff device-hs` + `annibale_usb=1 autounlock=0`（120 秒预算）完成 `480 Mbps` 枚举（`SET_ADDRESS 12`、`SET_CONFIGURATION 1`、`AppleUSBDeviceMux` 激活、`irq=8716`）。
- ✅ 已完成（D2 发现／`QueryType`／`GetValue` 与自动回落，Wave 17，`hackios-xnu-userland@2461816`）：Mac 侧 `usbmuxd` 识别 `ProductID=0x12a8`（`480000000 bps`），经 `62078` 端口 `lockdownd` `QueryType` 返回 `com.apple.mobile.lockdown`，`GetValue` 返回 `iPhone`／`iPhone18,3`／`26.6.2`／`23G90`；到期前 5 秒自动预静默断连（`t=123s`）并回落至 `xnuloader idle`（`t=141s`，`ramdisk-state: idle 0 0 0`）。
- ✅ 已完成（D2-Full 端到端配对、TLS、AFC 与 ZLP／批量传输真机验收，Wave 18B～21，`hackios-xnu-kernel@e446743c`、`bd24e0ef`）：补齐 23G90 `AppleUSBXDCIARM` 拔插电源状态切换、`0x13` 空闲通知轮询与 `state_lock` 串行化；真机运行 `hackios-xnu-kernel/tools/s8-usb-d2-verify.py` 以 `rc=0` 端到端通过（`PID=0x12a8` `480 Mbps` → `QueryType`／`GetValue` → 人工 Trust `Pair` `EscrowBag=32 B` → `TLSv1.2` → `AFC` 元数据与目录 → `DiagnosticsRelay` `4096 B` ZLP TX、`65537 B` 批量 TX、`202,102 B` `IOService` 批量 RX → `Goodbye`／`Unpair` → 自动回落 `xnuloader idle`）。
- ✅ 已确认（23G90 `libafc.dylib` 未激活写门控，Wave 21）：反汇编 23G90 `/usr/lib/libafc.dylib` 证实 `AFC_OP_FILE_WRITE`（`0x2a39bc1f4` → `0x2a39bd164` → `0x2a39bd02c` → `MAEGetActivationStateWithError`）在未激活设备上返回线缆状态 `1` 属系统激活策略，原生 USB 与 `mini_apfs` 链路无缺陷。
- ✅ 已完成（D3 安全持久化可选启用宿主与内核实现，Wave 22）：在 `xnuloader` 与 `AnnibaleUsbTakeover.h`／`AnnibaleUsbRuntime.inc` 中扩展 `USB_HANDOFF_FLAG_PERSISTENT`（`1 << 3`、`deadline_ticks=0`），仅在闪存启动且合并命令行显式启用 `annibale_usb=1`（非安全模式、无 `loader_return_after`）时生效，默认保持 `annibale_usb=0`（Fastboot）。
- ✅ 已完成（D3 静默、关机与电源隔离契约，Wave 22）：在 `loader_return.c`／`annibale_battery.c`／`annibale_input.c`／`annibale_rest.c` 与 `loader_06_usb_entry.inc` 补齐无锁 `annibale_usb_return_quiesce`（`held_device=14`）、关机前 `annibale_usb_graceful_quiesce`、持久化 `LOADER_INTENT_POWEROFF`、电池单一所有者快照、原生模式五指误触隔离，以及活跃主机防深睡／拔线与纯充电允许深睡契约。
- 🔍 待验证（D3 真机稳定性回归与 D4 默认路径，在全部通过前维持内核默认 `annibale_usb=0`）：
  1. **D3 真机回归（持久化模式、热拔插与功耗）**：在闪存引导启用 `annibale_usb=1` 验证无 120 s 强制复位、USB-C 正反插与热拔插重连、纯充电（DCP）与拔线深睡功耗、iOS 关机／重启静默回落，以及启动菜单／安全模式切回 Fastboot。
  2. **D4（闪存镜像默认启用路径）**：D3 真机稳定性与功耗回归全部通过后，再按 §5.1 评估闪存引导镜像默认启用原生 USB 并保留菜单与启动参数切回 Fastboot。
