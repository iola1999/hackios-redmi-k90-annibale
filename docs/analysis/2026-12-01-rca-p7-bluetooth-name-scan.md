# P7 关于本机名称与蓝牙扫描

适用 iOS 26.6.2（23G90）。2026-12-02 在 trio3 真机检查了设置读取和服务监听。蓝牙控制器的本机名称与设置页扫描另见[平台待办 P7](../backlog/platform.md)。

## 1. 关于本机名称为何改不动

设置能读出现有名称。保存改名时，Preferences 框架需要连接 `/var/run/lockdown.sock`，当前镜像缺少提供这个入口的服务。写入在连接阶段就会失败。

| 位置 | 核对结果 |
| --- | --- |
| 设置 → 通用 → 关于本机 → 名称 | `GeneralSettingsUI` 在 `0x222032130` 调用 Preferences 的 `SetDeviceName`，随后直接调用 `performUpdatesAnimated:usingBlock:` 更新界面。读取时，Preferences 的 `DeviceName` 调用 `MGCopyAnswer` 查询 `UserAssignedDeviceName`。 |
| Preferences 的 `SetDeviceName`（`0x18b8b9f1c`） | `lockdown_connect` 失败时记录 `failed to connect to lockdown` 并返回 −1。连接成功后调用 `lockdown_set_value` 和 `lockdown_disconnect`，返回 0。重新读值才能验证是否保存。 |
| liblockdown 的 `lockdown_connect`（`0x2a45f29c8`） | 创建 Unix 流套接字并连接 `/var/run/lockdown.sock`。 |
| lockdownd 的 `set_device_name`（`0x1000073b0`） | 锁定系统配置，依次调用 `SCPreferencesSetComputerName`、`SCPreferencesSetHostName`、`SCPreferencesSetLocalHostName`，再调用 `SCPreferencesCommitChanges` 和 `SCPreferencesApplyChanges`。 |
| 当前打包器 | `userland/mkjobs.py` 的 `DENY` 包含 `lockdown`。`--rest` 要求作业声明 `MachServices`，原厂 `com.apple.mobile.lockdown.plist` 通过 `Sockets` 提供入口。 |

## 2. 真机基线

只读探针调用与设置相同的 `DeviceName` 得到非空字符串，只记录是否有值。文件检查与原厂 `netstat` 的 Unix 表均未发现 `/var/run/lockdown.sock`。TCP 表没有端口 62078 的监听项，IPv4、IPv6 回环连接都返回 `ECONNREFUSED`（61）。本轮未写设备名称。[只读探针源码](../../tools/k90auto/name-status.m)

在装有 Xcode 的主机编译探针，交给设备测试成员在手机上无参数运行。它输出套接字文件的权限或查询错误码。进程退出状态只表示观测是否完成。

```sh
mkdir -p out/name-check
xcrun --sdk iphoneos clang -target arm64e-apple-ios16.0 -fobjc-arc -framework Foundation tools/k90auto/name-status.m -o out/name-check/name-status
codesign -f -s - out/name-check/name-status
```

## 3. 为什么恢复单条作业仍不够

原厂作业同时声明 Unix 套接字（权限 `0777`）、两个 TCP 62078 监听、USB 事件以及两项远程服务。该版本的 `lockdownd` 会在启动时自行建立缺失的 IP 监听。

- `main` 在 `0x10000f52c` 初始化 Unix 服务，再于 `0x10000f53c` 初始化远程服务。两步都须成功才会进入事件循环。
- 远程服务在 `0x100025b48` 和 `0x100025b58` 分别初始化 IPv4、IPv6。任一协议缺少 launchd 传入的描述符时，`0x100025ce0` 调用 `create_inet_sock`，对该协议的通配地址绑定并监听。只删除 plist 中的 TCP 套接字仍会扩大端口开放范围。
- `main` 在 `0x10000f548` 调用另一处 IOKit 初始化，直接注册 `AppleUSBDeviceMux` 和 `IOUSBDeviceInterface` 匹配。把两个 TCP 监听都设为回环地址，仍会注册这些 USB 匹配。

本轮保留了现有作业配置。恢复改名还需找到能够限定到本机 Unix 客户端、保留原厂鉴权和持久化的配置。届时用中性临时名称在设置内保存，重新进入页面并重启复读，最后恢复原名并再次核对。

## 4. 蓝牙广播名与扫描仍待实测

23G90 的 `bluetoothd` 从 MobileGestalt 读取 `UserAssignedDeviceName`。批 29 记录过 `bluetoothd` 运行。本轮尚未采到 HCI `0x0c13` 写本机名和 `0x0c14` 读本机名的配对记录。等系统改名可用后，再核对控制器名称与设置是否一致。

蓝牙设置和 CoreBluetooth 命令行工具使用不同的扫描入口。同场、同外设的可见性对照仍待完成。[扫描入口及过滤条件](2026-11-12-upstream-review.md#26-蓝牙名称与扫描条件)

## 5. 12 月 5 日的本机保存端点

P14 原始 Data 基线启动后，设备 shell 可响应。完整的 `/var/run` 目录清单里没有 `lockdown.sock`，进程清单里也没有 `lockdownd`。设置保存名称仍缺少本机服务端点。该轮只读取目录和进程，广播名持久化和两类扫描入口仍待实测。[同次开机记录](../../out/p14-original-device.w10irquv/RESULTS.md)
