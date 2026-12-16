# G42：桌面与应用之间亮度跳变（2026-12-16）

适用版本：iOS 26.6.2（23G90）、XNU 12377、`k90-port` 当前工作树。真机读数来自 `reuse-m2probe`、`reuse-bltrace` 与 `reuse-edroff` 三轮，均复用 `kernel-12377-g40a-wp1` 载荷。

## 1. 结论

桌面玻璃材质让 CoreAnimation 申请 1.2 倍 EDR headroom，libEDR 批准后 CoreBrightness 把背光一直提到 SDR 目标亮度的 1.2 倍。CoreAnimation 只对带 EDR 内容的帧在 GPU 上乘 1/1.2，应用帧不缩放，所以应用画面比桌面亮约 20%（线性光），来回切换就出现亮度跳变。

真机 V57AP 走逐帧同步亮度路径，每帧把 headroom 提示交给显示硬件补偿未缩放的帧。K90 上 MobileGestalt 的 `DeviceSupportsFrameSynchronousBrightness` 为假，CoreAnimation 改走 libEDR 软件 EDR，提示不会发出，也没有任何一方补偿。

修复方法是在数据卷模板里加入 libEDR 自己的偏好 `MinEDRScalingFactorLimit = 1`，声明这块屏没有 EDR 余量。代价是 HDR 内容按 SDR 色调映射显示。恢复 EDR 需要补全逐帧同步亮度契约，登记在 [P19](../backlog/platform.md)。

## 2. 现象

- 用户报告：从桌面打开设置或 PiliPlus，100～200 ms 后画面变白；在应用内上滑手势让卡片出现时立即变暗，放回后又变亮。
- 帧缓冲截图：桌面与启动快照帧的每个像素统一乘约 0.92（8 bit sRGB 编码值，过原点拟合 0.916～0.920），黑色不变，白色 255 变为 235，状态栏电池绿色也同比例变暗。换算到线性光约为 1/1.2。
- 亮度滑块拉满时桌面恢复 255，跳变消失。

## 3. 根因链

### 3.1 CoreAnimation

- `sub_183EF958C`：合成系数为 `(update+0x132 & 3) ? 1/update[0x194] : 1`。标志位来自帧内是否有 EDR 内容；`update[0x194]` 取显示当前 headroom，即 libEDR 通知换算的值。
- `sub_183EFDD00`：非逐帧同步显示上，headroom 请求经 `EDRRequestDisplayHeadroomLimit` 交给 libEDR。SpringBoard 的上下文一直在显示树里，应用在前台时请求仍保持 1.2。
- `sub_183F55994`：每帧计算 headroom 提示（有 EDR 内容取当前 headroom，否则为 1），只有 `display[0x7391]`（逐帧同步）为真时才经 `IOMobileFramebufferSwapSetDisplayEdrHeadroom` 发给 IOMFB。`display[0x7391]` 的条件是内置面板，且 MobileGestalt 报告 `DeviceSupportsFrameSynchronousBrightness` 或 `IsVirtualDevice`；K90 上 `mg_test` 读到前者为 false。
- `sub_183F55B14`：逐帧同步显示上经 `IOMobileFramebufferSwapSetDisplayEdr` 随帧下发显示 EDR 值，其他显示改用 `IOMobileFramebufferSetParameter(fb, 6, 1, …)`，值为 16.16 定点。
- `display+0x7370`（显示硬件 EDR 缩放）在本二进制里没有写入方，非 DCP 显示只能走 GPU 缩放。

### 3.2 libEDR 与 CoreBrightness

- libEDR 按型号表给出默认最小缩放系数。表中 65 个 `hw.model` 没有 V57AP，回退按 MobileGestalt `HardwarePlatform` 与 `OLEDDisplay` 取值：早于 t8011 为 1.0，更新平台的 LCD 为 0.5，t8011／t8020 的 OLED 为 0.25，t8030 及其他 OLED 为 0.125。K90 报告 t8150、OLED，取 0.125。
- 缩放下限为 `SDR 目标 / maxLuminance`，maxLuminance 为 400 nits；滑块拉满时下限为 1，所以不出现跳变。
- `EDRServerEnableSBIM` 在 IOMFB 服务上设置 `enableSBIM`，内核返回 `0xe00002c7` 后 libEDR 在本次开机内不再使用 SBIM，EDR 开启不受影响。
- CoreAnimation 请求 1.2 后，libEDR 把缩放系数设为 0.833198 并发出 EDR 开启通知，CoreBrightness 进入 `edrState 2`，此后按 libEDR 给出的背光值写 `brightness-nits`。
- 背光写入路径本身符合约定：内核 `bl_trace` 显示帧缓冲路径与背光服务路径数值逐次一致，`bl_arb` 没有吞掉提亮。

## 4. 实测数据

| 项 | 读数 | 出处 |
|---|---|---|
| 桌面帧与设置帧 | 电池绿色 183.2 对 199.7（0.917），桌面最大值 251，设置 255 | `reuse-bltrace` 同次开机截图 |
| 背光提亮 | SDR 159 nits 时 `DisplayBrightness={ NitsPhysical=191 Nits=159 }`，`brightness-nits` 191.242 nits | 同上，内核日志 |
| 桌面与设置切换 | 8 秒内无背光写入；CoreAnimation 只打印 `setting display headroom hint to 1` 与 `to 1.2002` | backboardd 注入调试 oslog 钩子后的日志 |
| libEDR 状态 | `min scaling factor set to: 0.833198`，`DefaultMinScalingFactor=0.125000`，CoreBrightness `Setting BL nits value to` 为 SDR 的 1.2 倍 | 同上 |
| 加入偏好后 | `looked up value 1 for key MinEDRScalingFactorLimit`，`DefaultMinScalingFactor=1.000000`；桌面电池绿色 197.8、最大值 255，设置 199.7、255 | 重启 backboardd 后的同次开机 |
| 偏好在位重新开机 | `DisplayBrightness={ NitsPhysical=159 Brightness=0 Nits=159 }`，背光不再提亮；桌面电池绿色 197.5～197.7、最大值 255，设置 199.5，PiliPlus 199.8 | `reuse-edroff` 开机与随后的手动截图 |

调试钩子由 `oslogwatch.c` 以 debug 级别和 EDR 关键字编译，经 `kern.exec_inject` 临时加入 backboardd，不入库。

## 5. 修复

- `hackios-xnu-userland/userland/var/preferences/com.apple.libEDR.plist`：`MinEDRScalingFactorLimit = 1.0`。`build.sh` 把 `userland/var` 下的文件拷进镜像并生成 `f 644 0 0 /private/var/preferences/com.apple.libEDR.plist` 模板行，init 在目标缺失时复制，已有安装在下次开机补上。
- 路径依据：CoreFoundation `sub_183567A50` 对 `kCFPreferencesAnyUser` 一律使用 `/private/var/preferences`，`sub_183567864` 对任意用户不加主机后缀，文件名为 `com.apple.libEDR.plist`。ByHost 子目录与 `..plist` 命名均不会被读取，真机已逐一排除。
- 载荷需要重新运行 `userland/build.sh` 生成基础根目录后才包含该文件。

## 6. 遗留与后续

- 逐帧同步亮度契约：MobileGestalt 报告支持、内核解析 swap 中的亮度与 EDR headroom 字段并按帧写 DCS、对提示小于当前 headroom 的帧做像素补偿、CoreBrightness 切到 CBEDR 模式。内核 `MiniFramebufferSwap.h` 目前只读 0x588 字节请求中的图层字段，其后的协议字段未使用。完成后移除本偏好以恢复 EDR，登记在 P19。
- 调试时手动重启 backboardd 后，CoreBrightness 把重启前的物理背光（已含 1.2 倍）当作新的 SDR 目标，亮度从 159 nits 升到 191 nits。重新开机后内核保留用户亮度 159 nits，`reuse-edroff` 未再出现。
- `reuse-bltrace` 开机后自动亮度把背光从 117.6 nits 降到 98 nits，之后桌面仍按 1/1.2 缩放、背光未提亮。推测是同一机制在 EDR 状态切换时的另一种表现；加入偏好后 EDR 不再开启，这条路径不会出现。
