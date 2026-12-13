# P7 关于本机名称与蓝牙扫描

适用 iOS 26.6.2（23G90）。12 月 14 日在 K90 上验证了设置改名和重启持久化，结果见第 7 节。蓝牙控制器的本机名称与设置页扫描另见[平台待办 P7](../backlog/platform.md)。

## 1. 关于本机名称为何改不动

设置能读出现有名称。保存改名时，Preferences 框架需要连接 `/var/run/lockdown.sock`。12 月 13 日的镜像缺少提供这个入口的服务，写入在连接阶段失败。

| 位置 | 核对结果 |
| --- | --- |
| 设置 → 通用 → 关于本机 → 名称 | `GeneralSettingsUI` 在 `0x222032130` 调用 Preferences 的 `SetDeviceName`，随后直接调用 `performUpdatesAnimated:usingBlock:` 更新界面。读取时，Preferences 的 `DeviceName` 调用 `MGCopyAnswer` 查询 `UserAssignedDeviceName`。 |
| Preferences 的 `SetDeviceName`（`0x18b8b9f1c`） | `lockdown_connect` 失败时记录 `failed to connect to lockdown` 并返回 −1。连接成功后调用 `lockdown_set_value` 和 `lockdown_disconnect`，返回 0。重新读值才能验证是否保存。 |
| liblockdown 的 `lockdown_connect`（`0x2a45f29c8`） | 创建 Unix 流套接字并连接 `/var/run/lockdown.sock`。 |
| lockdownd 的 `set_device_name`（`0x1000073b0`） | 锁定系统配置，依次调用 `SCPreferencesSetComputerName`、`SCPreferencesSetHostName`、`SCPreferencesSetLocalHostName`，再调用 `SCPreferencesCommitChanges` 和 `SCPreferencesApplyChanges`。 |
| 按需作业筛选 | `userland/mkjobs.py` 的 `DENY` 包含 `lockdown`。`--rest` 要求作业声明 `MachServices`，原厂 `com.apple.mobile.lockdown.plist` 通过 `Sockets` 提供入口。 |

## 2. 真机基线

只读探针调用与设置相同的 `DeviceName` 得到非空字符串，只记录是否有值。文件检查与原厂 `netstat` 的 Unix 表均未发现 `/var/run/lockdown.sock`。TCP 表没有端口 62078 的监听项，IPv4、IPv6 回环连接都返回 `ECONNREFUSED`（61）。本轮未写设备名称。[只读探针源码](../../tools/k90auto/name-status.m)

在装有 Xcode 的主机编译探针，交给设备测试成员在手机上无参数运行。它输出套接字文件的权限或查询错误码。进程退出状态只表示观测是否完成。

```sh
mkdir -p out/name-check
xcrun --sdk iphoneos clang -target arm64e-apple-ios16.0 -fobjc-arc -framework Foundation -framework SystemConfiguration tools/k90auto/name-status.m -o out/name-check/name-status
codesign -f -s - out/name-check/name-status
```

## 3. 为什么恢复单条作业仍不够

原厂作业同时声明 Unix 套接字（权限 `0777`）、两个 TCP 62078 监听、USB 事件以及两项远程服务。该版本的 `lockdownd` 会在启动时自行建立缺失的 IP 监听。

- `main` 在 `0x10000f52c` 初始化 Unix 服务，再于 `0x10000f53c` 初始化远程服务。两步都须成功才会进入事件循环。
- 远程服务在 `0x100025b48` 和 `0x100025b58` 分别初始化 IPv4、IPv6。任一协议缺少 launchd 传入的描述符时，`0x100025ce0` 调用 `create_inet_sock`，对该协议的通配地址绑定并监听。只删除 plist 中的 TCP 套接字仍会扩大端口开放范围。
- `main` 在 `0x10000f548` 调用另一处 IOKit 初始化，直接注册 `AppleUSBDeviceMux` 和 `IOUSBDeviceInterface` 匹配。把两个 TCP 监听都设为回环地址，仍会注册这些 USB 匹配。

因此需要向原版进程传入两个已绑定回环地址的描述符，同时保留 Unix 套接字。USB 匹配由进程自行注册，需与 launchd 的触发条件分开检查。

## 4. 蓝牙广播名与扫描仍待实测

23G90 的 `bluetoothd` 从 MobileGestalt 读取 `UserAssignedDeviceName`。目前尚未采到 HCI `0x0c13` 写本机名和 `0x0c14` 读本机名的配对记录，控制器名称与设置是否一致仍待验证。

蓝牙设置和 CoreBluetooth 命令行工具使用不同的扫描入口。同场、同外设的可见性对照仍待完成。[扫描入口及过滤条件](2026-11-12-upstream-review.md#26-蓝牙名称与扫描条件)

## 5. 12 月 5 日的本机保存端点

P14 原始 Data 基线启动后，设备 shell 可响应。完整的 `/var/run` 目录清单里没有 `lockdown.sock`，进程清单里也没有 `lockdownd`。设置保存名称仍缺少本机服务端点。该轮只读取目录和进程，广播名持久化和两类扫描入口仍待实测。[同次开机记录](../../out/p14-original-device.w10irquv/RESULTS.md)

## 6. 12 月 13 日的改名反馈与上游对照

用户反馈在设置 → 通用 → 关于本机 → 名称中编辑后直接返回，名称未变。复查 23G90 的 `GeneralSettingsUI`，调用 `SetDeviceName` 后直接更新界面，未检查返回值。此次只读核查保留了相册分享页面，未重做改名操作。

- 真机未运行 `lockdownd`，`/annibale/LaunchDaemons/com.apple.mobile.lockdown.plist` 和 `/var/run/lockdown.sock` 均缺失。`configd` 在运行。
- `preferences.plist` 中已有 `CurrentSet`，缺少 `System` 字典。`mg_test` 读到的 `UserAssignedDeviceName` 与 `DeviceName` 一致。检查时只比较是否存在及是否相等。
- `bluetoothd` 和 AirDrop 都记录了 `Failed to get Computer Name, returning device name`。AirDrop 随后启动 Bonjour 浏览，发现对端还缺 [P17 的 Wi-Fi 点对点服务和 AWDL](2026-12-01-rca-p17-airdrop-awdl.md)。

[HakiOS 的基础作业](https://github.com/oosexgang/hakios-xnu-kernel/blob/f6255b626910bede2f147b91f763af359119fd9f/darwin/userland/root26-darwin.sh#L31-L38)显式列入 `com.apple.mobile.lockdown`。[上游记录](https://github.com/oosexgang/hakios-xnu-kernel/blob/f6255b626910bede2f147b91f763af359119fd9f/Documentation/bluetooth.md#L174-L192)还指出，缺少名称读取权限的客户端可能看不到 `Setup:/System`。核对持久化时应直接检查配置，防止开机初始化覆盖已有名称。

[NX789J 的设置适配](https://github.com/GIT-LINCC/nx789j-hakios-ios26/blob/2399474bf91ca7bde0b535b628e609440dfd3cf6/scripts/userland/build_settings_fix_t113.py#L1812-L1826)拦截设置的写入方法，直接更新系统配置。K90 使用原版 `lockdownd`，访问范围见第 3 节。

## 7. 12 月 14 日设置改名与重启复读

[默认作业](../../hackios-xnu-userland/userland/build.sh)显式加入 `com.apple.mobile.lockdown`。[作业生成器](../../hackios-xnu-userland/userland/mkjobs.py)保留原厂 Unix 套接字，限制两项 IP 监听，去掉 `RemoteServices`、`LaunchEvents` 和 `RunAtLoad`。作业仍使用系统卷的 `/usr/libexec/lockdownd`。原厂进程自身的 USB 匹配代码保持原样，未测试 USB 配对。

| 真机轮次 | 观测 |
| --- | --- |
| `p7-local1` | 新增作业仅有 `com.apple.mobile.lockdown`。`lockdownd` 已运行，Unix 表有 `/var/run/lockdown.sock`，TCP 62078 仅监听 `127.0.0.1` 和 `::1`。在设置键入临时名称，关于本机和重新进入的名称编辑页均显示新值。 |
| `p17-peer1` | 重启后关于本机仍显示临时名称。自动打开页面的命令等待 10 秒后返回失败，随后截图确认页面已打开。通过设置恢复原名，MobileGestalt 的 `UserAssignedDeviceName` 和 `DeviceName` 均与原名一致。 |
| `reuse-p17-peer2` | 复用上一轮载荷再次启动，系统配置保留原名。AirDrop 页面显示原名，00:17:50.449 扩展仍两次报告 `Failed to get Computer Name, returning device name`。 |

每次保存及重启后都核对了 Data 卷 `SystemConfiguration/preferences.plist` 内的 `ComputerName`、`HostName` 和 `LocalHostName`，三项都与当时预期值一致。还需区分 `configd` 动态存储的发布状态与各进程的读取权限，不能由扩展日志推断写入失败。

第一轮与此前日常镜像还存在一处差异：用户态 `bd79f16` 改变了 `CommCenter` 的构建方式。后两轮使用同一版本。作业生成测试 5 项成功，另核对了最终启动缓存及实际监听。

## 8. 设备名读取权限

`p17-dwell2` 时系统配置已保存另一名称，AirDrop 显示相同名称。`p17-dwell3` 重启后两处仍一致。测试保留了新名称。命令行 `mg_test` 的 `UserAssignedDeviceName` 和 `DeviceName` 仍返回默认值，`ComputerName` 返回 `(none)`。

`p17-mon2` 中，`net_test store Setup:/System` 能列出键，读取值时返回 `(null)`。`p17-beacon1` 用第 2 节的探针在同一进程中分别调用系统配置和设置框架，得到：

```text
store=unavailable error=1003 computer=unavailable error=10003
getter=present nonempty=1 socket=present mode=0666
```

- 直接读取 `Setup:/System` 返回 `1003`（`kSCStatusAccessError`）。23G90 的 `SCDynamicStoreCopyComputerName` 从 `0x1af2b3de8` 开始，读取 `Setup:/System` 后查找 `kSCPropSystemComputerName`。读值失败时在 `0x1af2b3f1c` 调用 `SCError()`。
- `10003` 进入 `0x1af2b3f9c`，引用 `0x1af327e7e` 的 `SCDynamicStoreCopyComputerName() access denied, missing entitlement`。此结果仅适用于本次无额外权限的命令行探针，未确定 AirDrop 扩展或 `bluetoothd` 的错误码。

设置保存和重启持久化按页面及 Data 卷核验。AirDrop 自身已显示与配置一致的非默认名称。蓝牙控制器实际使用的名称仍需读回。
