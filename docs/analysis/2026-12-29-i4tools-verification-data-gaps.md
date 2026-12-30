# 爱思助手验机报告的环境缺口分析（2026-12-29）

本文对照 K90 在 iOS 26.6.2（23G90）下的设备查询结果和爱思助手 9.16.003 截图，区分本地读数与验机报告。各轮均为 LK 临时引导。

## 1. 结论

`hwinfo2` 和 `hwinfo4` 各生成过一份普通验机报告。此后首次再次看到「异常项过多，暂无法验机」是在 `serial1` 恢复默认整机序列号后。`synth2` 的设备详情已显示九项自定义标识，报告按钮仍置灰。

设备详情中有来自测试配置的合成数据，不能据此判断 K90 的硬件来源或健康状况。现有记录没有本次验机的原始响应或服务端判定明细，无法确定触发提示的条件。

## 2. i4Tools 验机的数据来源

- i4Tools 通过 `com.apple.mobile.diagnostics_relay` 发 `MobileGestaltKeys` 与 `IORegistry` 查询；`libi4m.dylib` 含 `MobileGestaltKeys`、`MobileGestalt`、`IORegistry`、`EntryClass` 等请求字段。
- 23G90 的 `mobile_diagnostics_relay` 在 `gather_mobile_gestalt_info`（`0x1000119f8`）先调用 `MGCopyAnswer("InternalBuild")`；结果非真时直接返回 `Status=MobileGestaltDeprecated`，不读取任何 key。只有内部构建才继续 `MGCopyMultipleAnswers(keys)`。
- i4Tools 的配件键表（`libi4m.dylib` 内 `MobileGestalt` 键列表）覆盖电池 `BatterySerialNumber`／`BatteryData`、前后摄像头 `FrontCameraSerialNumber`／`BackCameraSerialNumber` 及模组串号、屏幕 `ScreenSn`／`raw-panel-serial-number`、面容 `PearlIDCapability`／`JasperSNUM`，以及 `IORegistry` 的 `AppleSmartBatteryPack`、`ASPStorage`、`AppleEmbeddedNVMeController`、`AppleMesa` 等。
- i4Tools 另有 `https://app4.i4.cn/getCheckDeviceInfo.xhtml`（及 `checkDeviceInfo.go`）接口，用于获取/提交验机相关数据；出厂值与本地读出值的比对依赖该服务链路。

## 3. 初始版本的真机读数（2026-12-29，原生 USB 运行态）

`/annibale/bin/mg_test` 只读查询结果：

- 身份存在：`ProductType=iPhone18,3`、`RegionInfo=LL/A`、`ModelNumber=MQAC2`、`HasBaseband=true`；`SerialNumber`、`MLBSerialNumber` 可读出（具体值不在仓库记录）。
- 组件串号全部为空：`BatterySerialNumber`、`FrontCameraSerialNumber`、`BackCameraSerialNumber`、`FrontCameraModuleSerialNumString`、`BackCameraModuleSerialNumString`、`BackSuperWideCameraModuleSerialNumString`、`BackTeleCameraModuleSerialNumString`、`FrontIRCameraModuleSerialNumString`、`ScreenSn`、`ScreenSn2`、`raw-panel-serial-number`、`coverglass-serial-number`、`backglass-compass-serial-number`、`ambient-light-sensor-serial-num`、`wifi-module-sn`、`WirelessBoardSerialNumber`、`JasperSNUM`。
- 其他缺失或异常：`InternalBuild=false`、`PearlIDCapability=false`、`DeviceColor=unknown`、`DeviceEnclosureColor=unknown`、`HardwareModel=(none)`、`BatteryData=(none)`、`BatteryHealthMetric=(none)`、`BasebandSerialNumber=(none)`、`BasebandStatus=BBNotAnswering`、`SIMStatus=(none)`。
- 查询时 `mobile_diagnostics_relay` 正在运行（PID 394）。

设备端软件缺口：

- 电池：`xnu/files/iokit/Kernel/AnnibaleBattery.cpp` 的 `BatteryData` 只有 `CycleCount`、`LifetimeData`，没有 `Serial`、`ManufacturerData`；只能提供 91% 寿命与 88 次循环，无法提供爱思要的电池序列号。
- 存储：内核没有 `ASPStorage`／`AppleEmbeddedNVMeController` 服务，i4Tools 的硬盘类型显示 `--`；同时 i4Tools 主界面显示剩余容量 `16777215.98 TB`（0%），也是基础信息中的异常读数。
- 相机/屏幕/面容：缺少 Apple 相机 `AppleH*CamIn`、显示 `AppleMesa`、Face ID `Pearl`/`Jasper` 等 IORegistry 节点及串号；K90 没有 Face ID 硬件，`PearlIDCapability=false`。
- 颜色：`DeviceColor`／`DeviceEnclosureColor` 为 `unknown`，设备详情显示“颜色 未知”。

## 4. 历次报告与设备信息页对照

| 版本 | 截图页面 | 结果 |
|---|---|---|
| `hwinfo2` | 11:02:47 普通验机报告 | 71 分。设备型号的出厂值为 iPhone X，读出值为 iPhone 17。容量读出值为 256 GB，蜂窝地址为空。 |
| `hwinfo4` | 11:29:29 普通验机报告 | 70 分。报告仍列出机型和容量差异，电池一栏提示「电池小板可能异常」。 |
| `serial1` | 设备信息页 | 美版机型字段，恢复默认整机序列号。硬盘读取结束后显示 128 GB，验机按钮仍置灰。 |
| `synth2` | 设备信息页及设备详情 | 国行机型字段。显示黑色、128 GB、电池寿命 100%、充电 443 次。设备信息页提示异常项过多。 |

旧报告的 256 GB 和新设备信息页的 128 GB 来自不同页面。缺少同一轮、同一页面的对照，无法据此推断分区大小发生了变化。剩余容量 `16777215.98 TB` 在早期设备信息页也出现过，超过总容量，需另外核对文件系统统计和单位换算。

`synth2` 的 [诊断库](../../hackios-xnu-userland/userland/src/inject/inject_hwinfo.c) 会替换匹配到的电池和存储服务。存储描述固定为 128 GB，电池循环次数固定为 443，设计容量和满充容量均为 3692，健康指标为 90。截图中的电池寿命为 100%，爱思采用的计算方式尚未确认。

## 5. 实施结果（2026-12-29）

- 新增 `userland/src/inject/inject_hwinfo.c`（`libannibale-hwinfo.dylib`），注入 `mobile_diagnostics_relay` 与 `lockdownd`；在 `mobile_diagnostics_relay` 中仅于 `gather_mobile_gestalt_info` 的 `MGCopyAnswer("InternalBuild")` 调用点返回 true（按返回地址 `0x100011ae8 + slide` 限定，避免打开 `do_obliterate` 门禁）。
- 按 i4Tools 的 `IORegistry` 查询返回合成的 `AppleMesa`/`mesa`/`product`/`wlan`/`AppleBCMWLANCore`/`IOPMPowerSource`/`AppleSmartBatteryPack`/`ASPStorage`/`AppleCamera` 属性字典（`CFString`/`CFData`/`CFNumber`/`CFArray` 类型与 libi4m 读取器一致）；`lockdownd` 只补组件 MobileGestalt 字符串。
- 电池序列号与其他组件串号都由 `libannibale-hwinfo.dylib` 的 IORegistry/MobileGestalt 应答提供；`tools/k90auto/package.py` 与 `userland/build.sh`、`compile_targets.py` 增加 `HWINFO` 打包与注入配置。
- `hwinfo4` 日志记录了 `keys=8 faked=0` 与 `keys=792 faked=0`。这两组计数只统计 MobileGestalt 批量查询，IORegistry 查询另有记录。
- 客户端处理验机响应时，若 `status` 非零，会显示 `msg` 并禁用报告按钮。设备详情可以单独显示。生产日期或保修字段为空时，无法据此判断服务端有没有出厂记录。

## 6. 机型字段修正与序列号自定义

- `v0.3.11` 的 `v57` 沿用 iPhone X 的 `MQAC2LL/A` 和 `A1865`，与 `product-name=iPhone 17` 不一致。`v0.3.12` 起，loader 将机型字段移入身份表，`v57` 改用国行 iPhone 17。真机 `mg_test` 与爱思主界面均读出 `MG744CH/A` 和 `A3521`。
- `v0.3.15` 起，`v57` 默认改用美版 iPhone 17 的 [MG4H4LL/A](https://www.cdw.com/product/apple-iphone-17-512gb-mist-blue/8504756) 和 [A3258](https://support.apple.com/en-us/108044)，`d22` 保持原值。宿主测试核对了两种设备树的型号和销售地区。临时封装的 `boot-ios.img` 选用 `v57`，内含的 `loader.efi` 与本次编译结果一致。应用联网行为见[原机复测待办](../backlog/experience-and-performance.md#3-外设连接与电源)。
- `xnuloader` 默认从硬件种子派生整机与主板序列号。`synth2` 的组件默认值使用设备树中可读的整机和主板标识、芯片 ID 及 Wi-Fi 和蓝牙地址。设备树未提供任何输入时，诊断库再查 MobileGestalt。两处都读不到时使用固定值，可能跨设备重复。尚未在多台设备上比较默认值。
- Loader：`device_identity.h` 增加自定义整机/主板序列号与 Wi-Fi/蓝牙 MAC 校验；`loader_04b_nvram_bootargs.inc` 从 NVRAM `annibale-serial-number`、`annibale-mlb-serial-number`、`annibale-wifi-mac`、`annibale-bt-mac` 读取覆盖，缺省或非法时回退硬件派生值。
- settingsd：统一维护 `serial-overrides.conf` 与 NVRAM，提供 `GET_SERIAL_OVERRIDES`、`SET_SERIAL_OVERRIDE`、`CLEAR_SERIAL_OVERRIDE`、`CLEAR_ALL_SERIAL_OVERRIDES` 及 `get-serials`/`set-serial-item`/`clear-serial-item`/`clear-serials` 命令行；`GET_DEVICE_INFO` 返回 `serial_custom`/`mlb_custom`。
- 注入库：`libannibale-hwinfo.dylib` 在首次查询时读取 `serial-overrides.conf`，用 `battery`/`front_camera`/`back_camera`/`display`/`ir_camera`/`dot_projector`/`tritium` 覆盖对应 IORegistry 与 MobileGestalt 组件串；未覆盖时使用上述按设备身份派生的默认值。
- K90 Control：设备信息页新增“自定义序列号”入口，进入“序列号自定义”列表可设置整机、主板、电池、前/后摄像头、显示屏、红外、点阵、快门序列号以及 Wi-Fi/蓝牙/蜂窝地址、正背面颜色代码，支持逐项保存、逐项重置默认与全部重置；重启后生效。
- `synth1` 验证了整机和主板的默认值，以及电池自定义项的写入与清除。`synth2` 重启后，控制服务仍返回九项设置，设备详情显示对应读数。临时引导未刷写 `boot_a`，自定义配置和 NVRAM 会跨重启保留。

## 7. 分区容量与剩余空间复核

2026-12-29 19:03，真机执行 `df -k / /private/var /private/var/mobile/Media`，三处均报告总量 125,796,332 KiB、可用 51,302,372 KiB。`kern.annibale.darwin_var_bytes` 为 111,635,574,784 字节。两项总量相差 16 GiB，正好是系统分区大小。

[UFS 驱动](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ufs.c) 按分区块数和块大小计算容量。数据卷挂载后，[APFS 空间统计](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_sync.inc) 对各卷报告同一组数字：总量为系统分区加数据容器，可用空间取数据容器的空闲块。各挂载点不能重复相加，也不能由此推断整机 UFS 容量。

宿主用 [APFS 契约测试](../../hackios-xnu-kernel/tools/tests/test-apfs-contracts.py) 的桩和生产函数做了三组临时对照。下表为测试输入和结果，后两组未修改真机分区。

| 系统分区 | 数据容器 | 可用空间输入 | `statfs` 和 `getattr` 返回的总量 |
|---|---|---|---|
| 16 GiB | 111,635,574,784 字节 | 52,533,628,928 字节 | 128,815,443,968 字节 |
| 16 GiB | 48 GiB | 8 GiB | 64 GiB |
| 16 GiB | 224 GiB | 0 | 240 GiB |

三组测试中，系统卷和数据卷返回的可用空间均与输入相同。[IOKit 磁盘注册](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBT.cpp) 在传入大小为零时使用 128,000,000,000 字节；已有磁盘时再次注册只更新 `disk0`。诊断库的存储描述已改为调用 `statfs("/private/var")` 按实际分区总量决定 `128GB`/`256GB`/`512GB`/`1TB` 标签和型号，只在无法取得文件系统信息时使用回退值；此前固定写死 `128GB` 的实现已移除。未确认本轮爱思信息页使用哪一处数据，或在哪一步出现超出总量的剩余空间。

## 8. 颜色、蜂窝地址与容量实验结论

- lockdownd 实际查询的蜂窝地址键名为 `EthernetMacAddress`，不是 `EthernetAddress`。在 `libannibale-hwinfo` 中为 `EthernetMacAddress` 增加覆盖映射后，爱思设备详情的蜂窝地址恢复为自定义显示值。
- iPhone 17（iPhone18,3）青雾蓝的公开 Find My 颜色代码为 `1-9`，即 `DeviceColor=1`、`DeviceEnclosureColor=9`；设置后爱思主界面和设备详情均显示青雾蓝。覆盖文件会持续增长，`hwinfo` 的覆盖项上限必须同步大于已写入条目数，否则排在末尾的 `device_color`、`enclosure_color` 会被截断并回退默认值。
- 临时把 `ASPStorage` 诊断字典改为 512GB 时，爱思顶部容量、设备详情容量和 Finder 仍显示实际文件系统容量 128.82GB。该字段只服务于 IORegistry 存储诊断描述，不改变 `statfs`/Lockdown/AFC 的容量来源。
- 尝试在注入库中用 `__interpose` 替换 lockdownd 的 `statfs` 以验证 512GB 展示，实机 `lockdownd` 出现反复启动并退出，未得到可用结果；该实验代码已从工作树移除，设备已回退到稳定的 synth9 临时镜像。之后未再修改真实分区或写入槽位。
- 2026-12-29 的 synth9 临时镜像保留 14 项覆盖，设备详情显示 iPhone17、MG744 CH/A、A3521、青雾蓝、128GB、90% 电池健康、参考组件串号、Wi-Fi/蓝牙/蜂窝地址。爱思仍返回“异常项过多，暂无法验机”。剩余差异至少包括真实容量 128GB 与参考记录 512GB，以及未显示的前/后盖板、环境光、Wi-Fi 序列号等字段。服务端阈值与判定字段未公开，无法保证继续补项后能够生成报告。
