# USB 恢复与减少人工按键的调试经验

## 1. 适用范围与检查顺序

本篇用于排查 USB 命令超时、内核停止及重启后的身份变化。先核对当前执行环境和主机实际返回，再保存可读日志、选择软件恢复入口，并检查复位后的身份。软件恢复无法完成，再请求用户按键。具体命令见[真机调试手册](../plan/device-test-playbook.md)，各引导目标之间的切换见[引导目标切换 SOP](../plan/device-boot-target-sop.md)。

下文的 A／B 槽按本项目脚本的槽位假设书写：Android 在 B 槽、loader 写在 A 槽的 boot 分区，`cycle.py`、`reboot-lk.py`、`recover-loader.py` 固定执行 `set_active a`。Android 在 A 槽的设备需要对调 A／B 并修改这些脚本，见 SOP 开头。

## 2. 先区分主机等待、USB 协议和内核状态

一次主机超时只能确认该请求未在限时内完成。主机进程退出后，设备上的 DMA 请求仍可能存在；再次启动 fastboot 客户端也会继续使用同一个设备端状态。记录命令、耗时、退出码、stdout、stderr、枚举身份及最后成功动作，再判断下一步。`getvar` 经常把正文写入 stderr，检查必须合并两个输出流；退出码之外还要检查 `FAILED` 和预期字段。

USB 枚举确认描述符可见；短命令应答确认协议可达；日志和故障寄存器用于判断内核执行。`hung-held` 是 loader 对内核及资源状态的报告，该状态下仍可有可用的 USB 命令循环。屏幕停止更新也需要按上述层次检查。

GPU 初始化可能已经把内存交给设备或安全固件。日志 `GPU probe requires host cold reset before reusing kernel memory` 对应资源保留与内核停止路径，该函数本身没有 USB 操作。应保存现场并复位，继续保护这些页。`oem stop` 和 `loader_return_after` 受内核所处阶段及资源状态限制，无法保证取消早期停滞或允许重用内存。

`fastboot reboot` 同样需要设备接收并分派 USB 命令。annibale 分支先尝试回复，再调用 PSCI_SYSTEM_RESET；回复失败后仍可能执行复位，最终结果要检查 USB 断开、重新枚举和新身份。loader 停在命令接收之前时，继续发送 reboot 也可能无效。

## 3. USB 请求生命周期的约束

设备提交 IN 传输后，需要持续记录缓冲所有权。主机放弃传输或等待超时，设备仍可能保留在途请求；缺少匹配的终止通知会阻止后续应答。恢复逻辑需要同时处理等待预算、完成事件和缓冲释放条件。

提交 `7160d4d` 的生产实现位于 [loader_06_usb_entry.inc](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc)，关键约束如下。

- 所有等待都有预算：内核运行、资源保留或固件故障状态为 3 秒，普通命令循环为 10 秒。软件循环的预算仍依赖固件调用能返回。
- 每笔陈旧 IN 请求最多申请一次 abort。abort 返回只说明调用返回；释放缓冲必须取得经过校验的终止通知。
- IN 与 OUT 使用统一事件校验。等待应答期间收到的 OUT 命令完成事件要保留并交付一次，复位命令才能继续执行。
- 空闲命令接收与数据传输分开记录。空闲等待超时后，后续完整命令仍可交付；已经放弃的数据传输迟到后，只结束原请求，不交付旧数据。
- 无法确认终止或结构异常的请求继续保留缓冲，复位后再开始新的生命周期。恢复逻辑不得仅因等待结束就重新使用设备可能仍在访问的内存。

恢复逻辑应复用统一的事件处理。多个事件循环分别消费同一事件源，会增加完成事件遗漏和重复释放的机会；测试需要覆盖事件交错和失败后的下一条有效请求。

## 4. 按当前环境选择恢复方式

同一设备只允许一个任务发送命令。旁路分析通过已保存材料进行；多个 fastboot／ADB 调用应串行执行。每次环境切换后重新枚举，设备参数使用 `ANDROID_SERIAL`，驻留 loader 使用 `xnuloader`。

| 当前观测 | 下一步 | 成功条件 |
|---|---|---|
| `xnuloader` 枚举且短查询有应答 | 按实际 `result` 保存日志；需要恢复则执行 loader reboot | 观察断开及重新枚举，核对 product、完整 build-id 和 `idle` |
| `xnuloader` 枚举但短查询超时 | 停止追加日志／截图传输；确认没有遗留主机客户端后，在有界等待内尝试 reboot | 设备发生复位并读取到新身份；主机收到 OKAY 只覆盖命令应答 |
| 驻留 loader 可达，需要进入 LK，且状态与 RAM 符合 `reboot-lk.py` 前置条件 | 使用 `tools/k90auto/reboot-lk.py` 准备并读回目标字段，再调用 loader reboot | 实际读取到指定设备的 LK product 与槽位；用法见 [k90auto 说明 §5](../../tools/k90auto/README.md#5-软件进入-lk-fastboot) |
| LK fastboot 可达 | 核对 product、current-slot 与 A/B 槽状态，按实验目标选择槽位 | 启动后出现预期 loader 身份及状态 |
| Android 已启动且 ADB 为 `device` | 核对机型与 `ro.boot.slot_suffix`，通过 ADB reboot bootloader 返回 LK | LK 身份可读，再决定是否恢复 A 槽 |
| 软件入口不可达，或可达入口的恢复动作失败 | 保存已有输出，并请用户按电源键＋音量下进入 FASTBOOT | 用户确认画面后，主机重新枚举并查询身份 |
| `adb devices`、`fastboot devices`、`ioreg -p IOUSB` 三处同时查不到设备 | 停止一切命令尝试，请用户长按电源键冷启 | 主机重新枚举；下一轮前先读 `slot-retry-count:a`，不足 3 时先 `set_active a` |
| `adb devices` 列出一行但序列号为空 | 按未枚举处理，只轮询，不发任何命令 | 序列号能原样读出来，才算枚举 |

复位后同时检查 fastboot 与 ADB 枚举。A 槽连续实验启动未标记成功，重试次数耗尽后可能回退到 B 槽 Android。ADB 可用就通过 reboot bootloader 返回 LK，检查 `slot-successful:a`、`slot-unbootable:a` 和 `slot-retry-count:a`，核对 A 槽镜像后再决定是否执行 `set_active a`。

恢复目标要写清楚：回到 loader idle 可以使用已验证的普通 reboot；进入 LK 需要对应的目标切换入口。请求按键前，记录当前状态下的软件恢复尝试及返回。一次调用被中止、空 stdout、真正超时和 USB 断开分别记录。同一故障尚在等待用户操作时，保留一个明确请求即可；收到新的画面或状态反馈，先重新枚举，再决定后续动作。

设备整个从 USB 上消失与「枚举了但不答」的处置不同。2026-10-29 一天内连续启动十余轮测试后出现过一次：`adb devices` 曾短暂列出一台但序列号为空，`adb reboot bootloader` 返回 `unknown command`，随后两分钟内 `adb devices` 与 `fastboot devices` 都是空，`ioreg -p IOUSB` 与 `system_profiler SPUSBDataType` 也查不到 `annibale`。这种形态软件侧没有恢复路径，反复发命令只会增加主机残留客户端，唯一做法是请用户长按电源键冷启。由此定下的无人值守约束见 [AGENTS.md](../../AGENTS.md) 第 5 节。

### 4.1 持久化原生 USB 交接后未重新枚举（2026-12-28）

[`v0.3.8` 验收](../progress/2026-12-28-release-v0.3.8.md#3-真机验收)先在默认配置下从闪存启动，再将 `annibale_usb=1` 写入 NVRAM。后两次启动分别在 76.2 秒、76.1 秒恢复原生 USB 枚举。升级前在同一台 K90 读取 `kern.bootargs`，再次确认该选项已启用，本次对照在 68.3 秒枚举。原始记录见本地 `docs/analysis/local/release-039-device/` 下的 `current-038-summary.json` 和 `current-038-bootargs.txt`。

`v0.3.9` 首份候选包（主仓 `8c24899`，尚未包含启动保护）的 v1 临时引导和驻留引导均识别出 HackiOS 槽 A 和 Android 槽 B。`boot-status.json` 与 `usb-commands.jsonl` 记录重启后 18.76 秒出现菜单，34.21 秒时主机失去 Fastboot 连接。`host.jsonl` 记录 183、196 和 256 秒时 IORegistry 和 usbmuxd 均未发现手机。`unseen-recover/commands.json` 记录 113 次 Fastboot 和 112 次 ADB 空枚举，软件恢复未发出重启或切槽命令。

同日 13:44～13:47（UTC+8）复查，Mac 上的 `usbmuxd` 正常响应，设备数为 0。IORegistry 与系统信息中均未找到手机，上次连接所用的 USB-A 端口没有设备。主机日志中上一版在 12:52:10 连接、12:52:47 断开，此后到复查时未见该端口新的原生 USB 连接记录。仅凭主机记录无法区分手机已运行但未枚举、连接中断和启动停滞。

[loader](../../hackios-xnu-kernel/xnuloader/loader_04a_usb_handoff.inc) 在持久化交接时设置 `deadline_ticks=0` 并停止处理固件 USB 请求。[内核](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleUsbRuntime.inc) 跳过诊断模式的定时复位。只有主机枚举到原生 USB 设备后，才能通过 [usbmux 运维通道](../plan/2026-12-28-usbmux-sidechannel-design.md)请求返回 loader。单凭菜单结束时的断开无法判定 iOS 是否成功启动。

`v0.3.8` 与首份候选包的 USB 交接源码、注入配方、设备端运维程序及启动配置、主机传输脚本一致。已验证设备专用镜像中的内核与通过注入检查的内核逐字节一致。

同日晚间在同一 USB-A 端口复查。内核记录的开机时间为 18:43:56，Mac 的 `usbmuxd` 在 18:44:12 记录连接，19:58 通过 K90M 读到系统状态。中午未枚举的原因和 18:43 这次启动的触发条件仍不清楚。

20:07:18 从驻留 loader（`v0.3.9`，`build-id=26ac1beb`）重启，保持线缆、镜像和 USB 偏好不变。全程无需手动点屏或上滑。

| 观察点 | 结果 |
|---|---|
| 重启后 34.48 秒 | 菜单退出，Mac 失去 Fastboot 连接 |
| 重启后 50.79 秒 | IORegistry 和 `usbmuxd` 都发现原生 USB 设备 |
| 重启后 50.81 秒 | K90M 返回内核运行时间 16 秒 |
| 内核运行 115 秒 | 亮度请求已降至 0，USB 仍可用 |
| 20:20:23 | 下一轮图形测试主动退回 loader，Mac 记录断开 |

这台设备未设置锁屏密码（`has_pin=0`）。[MiniAKS](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAKSV2Runtime.h) 加载无密码的密钥包时将 `unlocked_since_boot` 设为真。本轮 `bluetoothd` 在 20:08:00 已报告 `fDeviceFirstUnlocked:1 fDeviceLocked:0`，之后 USB 控制器解除 `lockdownd` 的限制，注册 `AppleUSBMux` 并完成配置。设置密码后首次输入密码前的连接情况仍待验证。

本地记录见 `docs/analysis/local/usb-039-reconnect/` 下的 `host-times.json`、`device/timeline.jsonl`、`device/first.log` 和 `device/stable-*.txt`。

### 4.2 持久模式启动保护

[引导器](../../hackios-xnu-kernel/xnuloader/loader_04a_usb_handoff.inc)将交接时的 USB 连接状态记在 `ANNUSBH1` 的标志位 4（`FW_CONNECTED`），并将开发/预发布版本标识记在标志位 5（`DEV_BUILD`，仅当引导器版本不是纯 `vX.Y.Z` 正式发布标签时置位）。只有从闪存启动、启用持久化原生 USB、固件报告已连接且属于开发/预发布构建时，[内核](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleUsbBootGuard.inc)才启动一次 120 秒计时。正式发布版默认不启用该超时重启，避免影响日常用户；在开发版中，一旦检测到设备设置了锁屏密码（`MiniAppleKeyStoreHasPasscode()` 为真），保护会主动取消并不再触发重启，防止 BFU 锁屏等待输入密码期间误重启。默认 Fastboot 和限时诊断路径保持原有行为。

现有 UCSI 线程检查 DWC3 地址和非控制端点。地址非零且 IN、OUT 端点均启用，或收到已验证的原生 usbmux 连接，均结束本次保护。有效的拔线通知或关机也会取消保护，同一次启动中重新插线不会再次计时。

超时后，内核复查枚举状态、外部供电和数据连接。UCSI 确认设备模式，或近期充电控制器读数同时满足 SDP／CDP 与 VBUS 高于 4 V 时，才允许请求恢复。内核将 `ANNFAST1` 写入独立的单次启动块，刷盘并读回确认后走正常重启。引导器消费标记后停在 Fastboot，用户的原生 USB 偏好保留。内核无法运行、存储不可用或连接条件无法确认时，这条路径无法保证恢复。

`kern.annibale.usbc_state` 中的 `guard` 依次用 0～5 表示未启用、等待枚举、已配置、已取消、请求恢复和恢复失败。宿主回归见 [test-annibale-usb-boot-guard.py](../../hackios-xnu-kernel/tools/tests/test-annibale-usb-boot-guard.py) 和 [test-loader-usb-handoff.py](../../hackios-xnu-kernel/tools/tests/test-loader-usb-handoff.py)。超时退回和热拔插仍需真机验收。

### 4.3 原生 USB 退回引导器时的内核崩溃（2026-12-28）

`RETURN_LOADER` 收到确认、引导器回到空闲态时，上一轮内核仍可能在退出过程中崩溃。下列三次退回都通过了空闲态检查，`panic.log` 均记录 `invalid commandSleep while not holding the gate @IOCommandGate.cpp:319`，进程均为 `annibale-remoted`。中午启动时未枚举的原因仍待确认。

| 运行镜像 | `Boot` | `Calendar` |
|---|---|---|
| `v0.3.8` | 12:51:36 | 12:52:48 |
| `v0.3.9` 首份候选包 | 18:43:56 | 20:06:13 |
| 同一候选包再次启动 | 20:07:53 | 20:20:25 |

#### 退出时的锁要求

用首份候选镜像的内核符号还原 20:06:13 的调用栈。下表按调用顺序列出关键位置，偏移量只适用于该镜像。

| 函数 | 偏移 | 调用行为 |
|---|---|---|
| [`loader_return_for`](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c) | `+0x10` | 通过 `annibale_usb_graceful_quiesce` 停止原生 USB |
| [`annibale_usb_quiesce_worker`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleUsbRuntime.inc) | `+0x11c` | 释放 `state_lock` 后直接调用 `xdci->stop(nub)` |
| [`annibale_xdci_ov_stop`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleUsbDwc3Platform.h) | `+0xa0` | 关闭会话并屏蔽中断后调用父类 `stop` |
| `IOCommandGate::commandSleep` | `+0x4c` | 检测到当前线程未持有工作循环的锁，触发 panic |

23G90 的 `IOUSBDeviceController::start` 用虚表槽 111 的 `getWorkLoop()` 取得控制器工作循环，将 `IOCommandGate` 注册到该循环并保存到对象偏移 `0x88`。`stop` 调用 `thread_call_enter1` 后可能在同一个命令门上调用 `commandSleep`。`v0.3.9` 正式版仍直接调用 `stop`。

内核 `b6dc4ba9` 在释放 `state_lock` 后，调用控制器自身的 `IOWorkLoop::runAction` 执行 `stop`，并保留工作循环的引用直到 `runAction` 返回。停核后的 `annibale_usb_return_quiesce` 保留无锁硬件操作。

#### 回归方法

[宿主测试](../../hackios-xnu-kernel/tools/tests/test-annibale-usb-quiesce.py)从 `AnnibaleUsbRuntime.inc` 提取退出代码，用模拟工作循环检查调用线程是否持锁。两条退出路径在旧代码上都触发断言，修复后 21 项相关测试全部成功。

| 场景 | 检查项 |
|---|---|
| 正常退出 | 调用 `stop` 时持有控制器工作循环的锁，已释放运行状态锁 |
| `start` 完成前已开始退出 | 在工作循环内停止刚启动的控制器，禁止再次发布该实例 |
| 重复退出 | `stop` 只执行一次，工作循环退出后引用计数归零 |

真机验收通过 [usbmux 运维通道](../plan/2026-12-28-usbmux-sidechannel-design.md)发送退回请求，分三步核对结果。

1. 退出前记录 `kern.bootargs`、`kern.annibale.usbc_state` 和 `/private/var/db/panic.log`。同时记录设备的运行时间，区分旧日志和本轮新增崩溃。
2. 用 [recover-loader.py](../../tools/k90auto/recover-loader.py) 发送一次 `RETURN_LOADER`。确认收到应答，核对 `product=xnuloader`、`result=idle` 和 `ramdisk-state=idle 0 0 0`。限时诊断还要核对实际返回时间，排除定时复位。
3. 再次启动 iOS 后读取同一份日志，比对完整内容和 `Boot`、`Calendar`。若时间落在退出窗口，按本轮崩溃排查。

#### 真机复测

21:29 从空闲 loader 临时启动内核 `193d91cc` 加本次 USB 修复，沿用首份候选包的根盘和启动卷。`device-hs` 限时交接的内核返回期限为 180 秒，引导器复位期限为 210 秒。

| 从 `oem run` 起算 | 观察结果 |
|---|---|
| 43.75 秒 | IORegistry 和 `usbmuxd` 识别原生 USB |
| 43.77 秒 | K90M 可达，`stage=3 pers=0 q=0 guard=0` |
| 44.00 秒 | 发出一次退回请求，2.95 秒后收到应答 |
| 71.54 秒 | 退回完成，距发出请求 27.54 秒，早于两项期限 |

从原驻留镜像重启后，持久模式（`pers=1`）恢复，K90M 在 75.62 秒时可达。退出前后 `panic.log` 均为 262,079 字节，内容逐字节相同，最近一次崩溃时间仍为 20:20:25。两次采样间隔 8.19 秒，10 个系统进程的 PID 均未变化，未见 GPU 拒绝提交。此次只验证了临时内核主动退回引导器，驻留镜像保持原样。

旧版崩溃与符号解析见本地 `docs/analysis/local/usb-039-reconnect/` 下的 `device/pre-panicraw.txt`、`device/first-panicraw.txt` 和 `return-loader-stack.json`。第三次崩溃记录见 `out/graphics-013/device/a-panic.log`。修复后的构建、注入校验与宿主测试见 `docs/analysis/local/usb-exit-039/`，真机时间线及退出前后日志见该目录下的 `device/one-run/`。

## 5. 把恢复纳入每轮验收

先验证调试通道，再执行可能使内核停止的实验。验收覆盖正常传输、异常后的下一条请求，以及复位后的真实身份。

| 检查场景 | 验收条件 |
|---|---|
| 连续身份查询与空闲后的首条查询 | 均能返回预期字段，记录实际耗时 |
| 完整日志或截图上传 | 实际文件长度与预期一致 |
| 主机中止上传 | 经过配置的等待预算后，下一条查询及后续恢复操作仍可执行 |
| 内核停止并保留资源 | 保存可读日志，检查 loader 查询与 reboot 是否可用 |
| 软件复位 | 先观察 USB 断开，再确认重新枚举、完整 build-id 和预期状态 |
| 复位后进入 Android | 核对 ADB 身份，验证返回 LK 及选择实验槽位的流程 |

每次实验保存输入哈希、启动参数、最后成功阶段、首次失败动作，以及复位后的真实身份。主机模型需要检查错误后的下一条有效命令，真机继续验证固件响应与时序。仅有代码修改、构建成功或设备枚举，恢复验收仍未完成。

上传等待预算应按镜像长度与实测耗时配置。普通采集中止传输会改变设备状态，不能依靠不断杀掉客户端来缩短每轮等待；故障注入应单独安排，并保留恢复入口。已有请求持续无应答后，应切换到身份检查和恢复判断。固件同步调用停滞、完成通知缺失或结构异常、loader CPU／共享硬件受损等情况仍可能需要外部复位。

## 6. 独立双系统引导（boot_a）的故障自愈与免按键恢复

2026-11-06 在真机验证 `boot_a` 独立双系统引导（21 MB LZ4 压缩载荷封装进 `hackios-xnu-kernel/out/boot-a-ios.img`，开机由 `rdfile` 从 UFS `darwin` 分区直读 5.9 GB 系统盘）时，连续排查并解决了五项影响启动耗时与无人值守恢复的问题。

### 6.1 启动早期 UFS 刷屏与读取耗时

- 现象：选择启动系统后屏幕连续刷屏 `ufs: firmware table ...` 与分区信息十余秒。
- 根因：[`loader_02_platform_cpu_ufs_survey.inc`](../../hackios-xnu-kernel/xnuloader/loader_02_platform_cpu_ufs_survey.inc) 的 `inspect_storage()` 默认遍历全部 GPT 分区并对 `bluetooth`、`abl`、`aop`、`xbl`、`tz`、`hyp`、`dsp`、`modem` 共约 290 MB 分区做 FNV-1a 校验；[`loader_06_usb_entry.inc`](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc) 的 `efi_main()` 在 `block_start()` 与 `inspect_storage()` 之后才打开 `screen_quiet = 1`，导致 UEFI 文本控制台逐行滚屏。
- 修复：`efi_main()` 在 `wdt_arm()` 后立即置 `screen_quiet = 1`；`inspect_storage()` 仅在命令行显式传入 `ufs_probe=1` 时执行全量分区 FNV-1a 校验，日常启动只定位 `darwin` 分区。修复后 5.9 GB `darwin` 分区经 `rdfile_load()` 读入 RAM 实测耗时 1412 毫秒。

### 6.2 启动菜单音量键与电源键 SPMI 直读

- 现象：`HACKIOS K90 BOOT MENU` 界面按音量加、音量减、电源键均无响应。
- 根因：Mu-Silicium 的 `ButtonsDxe` 在 `annibale` 上未把 PMIC 实体按键边沿转换为 `ST->con_in->read_key_stroke` 输入事件。
- 修复：在 [`loader_06a_screen_ui.inc`](../../hackios-xnu-kernel/xnuloader/loader_06a_screen_ui.inc) 中实现 SM8750 SPMI v7 仲裁器直读（通道表 `0x0c400000`、观察者读口 `0x0c440000`），由 `spmi_buttons_init()` 扫描并绑定 PMK8550 `pon_hlos`（`ppid 0x013`，实测通道 581，偏移 `0x10` bit 7 电源键、bit 6 音量减）与 PM8550 `GPIO6`（`ppid 0x18d`，实测通道 610，偏移 `0x10` bit 0 低有效音量加），含双采样消抖与初始按下态过滤。用户按键交互后菜单倒计时立即暂停，等待电源键确认。

### 6.3 停在 `SYSTEM READY` 与 3 分钟看门狗自动重启

- 现象一：独立引导进度条走完停在 `SYSTEM READY`，约 3 分钟后手机自动重启。
- 根因一：通过 `fastboot -s xnuloader oem log` 拉取 3602 行完整日志定位到两处原因：
  1. 独立调用 [`tools/k90auto/package.py`](../../tools/k90auto/package.py) 打包根盘时未传 `PAYLOAD_PROGRAMS`，且 `userland/root/lib/libannibale*.dylib` 缺少 ad-hoc 签名；`launchd.ios` 完成早期启动 0.5 秒后启动无签名二进制触发 `userspace panic: unexpected exec of non-platform binary`，此时 `SpringBoard` 尚未绘制首帧。
  2. 内核 panic 经 [`loader_return.c`](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c) 调用 [`adreno8.c`](../../hackios-xnu-kernel/xnu/files/bsd/dev/adreno8/adreno8.c) 的 `adreno8_quiesce()`，因 `adreno8_memory_retained()` 为真打印 `adreno8: GPU probe requires host cold reset before reusing kernel memory` 并停在 `wfe`。

     - Core 0 在 [`loader_03_ufs_block_watch.inc`](../../hackios-xnu-kernel/xnuloader/loader_03_ufs_block_watch.inc) 等待 `SILENCE_SECONDS`（50 秒）无心跳后判定 `hung-held` 并进入 `usb_command_loop()`。
     - 随后 [`loader_04_fault_payload_nvram.inc`](../../hackios-xnu-kernel/xnuloader/loader_04_fault_payload_nvram.inc) 的高通 Haven 虚拟看门狗（SMC `0x86000007`）在主机静默满 `HOST_SILENCE_SECONDS`（180 秒）后停止刷新看门狗，30 秒咬合超时触发硬件复位。
- 现象二：修复签名后，进度条走满 `5643 / 5643 MB` 且顶部白点仍在左右移动，但屏幕长时间停在 `SYSTEM READY`（`MiniIOSurface: 0 surfaces`）。
- 根因二：
  1. [`userland/build.sh`](../../hackios-xnu-userland/userland/build.sh) 追加 `var.skel.extra` 时包含与基础模板重复的 `/private/var/mobile/Containers`、`/private/var/mobile/Containers/Data`、`/private/var/mobile/Containers/Shared` 目录项；[`init.c`](../../hackios-xnu-userland/userland/src/boot/init.c) 的 `mount_writable()` 遇到已存在目录返回 `EEXIST` 并提前终止，跳过了第 157～158 行 `/private/var/keybags/persona.kb` 的创建，导致 `usermanagerd` 反复崩溃退出、`SpringBoard` 无法完成初始化。
  2. 批量重签 `userland/root/bin/` 时未携带 `.entitlements`，导致 `input26-service` 丢失 `com.apple.private.hid.client.event-dispatch` 权限退出。
- 修复：`userland/build.sh` 合并 `var.skel.extra` 时过滤已存在的 `d\t` 目录项，使 `/private/var/keybags/persona.kb` 成功创建；重签时保留 `.entitlements`。
  3. 为 `input26-service`、`store_test`、`battery_test`、`keychain_test`、`wifipw_test` 按各自 `.entitlements` 重签，并在 [`mkstandalone.py`](../../hackios-xnu-kernel/xnuloader/mkstandalone.py) 默认启动参数中加入 `epoch=` 时间戳。

### 6.4 LUN 4 Vendor GUID 路径识别与槽位属性同步

- 现象：启动日志报 `slot: maintaining current Slot c`、`slot: LUN 4 not found`，或在 `attr_a=0x37`、`attr_b=0x7a` 时误判 `loader_slot=b`。
- 根因：`UFSDxe` 为 UFS 逻辑单元生成的设备路径是 Vendor GUID 节点 `1.4[85193fd3...]`，不含 messaging UFS 子类型 `0x19`，[`loader_03_ufs_block_watch.inc`](../../hackios-xnu-kernel/xnuloader/loader_03_ufs_block_watch.inc) 的 `device_path_print()` 返回 `lun = 0xff`；[`loader_01_base_log_dt.inc`](../../hackios-xnu-kernel/xnuloader/loader_01_base_log_dt.inc) 的 `print()` 仅支持 `%s`、`%x`、`%d`，不支持 `%c`；`slot_detect()` 原先按 `(attr >> 48) & 0x0f` 比较优先级时把 bit 3（`tries_remaining` 最低位）算入其中，导致 `0x37 & 0x0f = 7` 低于 `0x7a & 0x0f = 10`。
- 修复：

  - [`loader_06a_screen_ui.inc`](../../hackios-xnu-kernel/xnuloader/loader_06a_screen_ui.inc) 的 `lun4_get_bio()` 改为先查 `boot_a` 分区所属 `unit`（默认 4），再匹配 `block_shared.part[i].unit == target_unit` 的整盘 `BlockIo` 句柄。
  - 所有槽位日志格式串统一改用 `%s`。
  - `slot_detect()` 改为检查 bit 2（`0x04`，`active` 位）与 bit 7（`0x80`，`unbootable` 位）。
  - `slot_maintain_current()` 将活动槽属性字节写为 `0x6f`（`priority=3, active=1, tries=7, successful=1, unbootable=0`），同时将非活动槽属性字节写为 `0x6a`（`priority=2, active=0, tries=5, successful=1, unbootable=0`），不置 bit 7（`unbootable`）。

### 6.5 无人值守免按键拦截、屏幕 Panic 提示与四层恢复步骤

- 根因分析：旧版 `efi_main()` 在启动菜单结束后才调用 `usb_start()`，macOS 主机完成 USB 枚举需约 1.8 秒，而 `rdfile_load()`（1.41 秒）加 `EARLY_BOOT`（45 毫秒）合计仅 1.46 秒；等主机枚举出 `xnuloader` 时内核已进入 `adreno8_init()`，错过 `EARLY_BOOT` 末尾 [`loader_return.c`](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/loader_return.c) `loader_stop_poll_init` 的干净退回窗口。内核进入 `adreno8_init()` 或 `hung-held` 后，`lc_cmd_denied()` 又会拒绝 `download:`、`oem flash_boot` 和 `oem android`。
- 四层恢复与屏幕故障提示实现（[`loader_06_usb_entry.inc`](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc)、[`loader_06a_screen_ui.inc`](../../hackios-xnu-kernel/xnuloader/loader_06a_screen_ui.inc)）：
  1. **启动菜单前置 USB 与显式打断**：`efi_main()` 在 `ui_boot_menu()` 之前调用 `usb_start()`，菜单倒计时设为 5 秒并在循环内轮询 `usb_poll_command()`；常规只读查询（如 `getvar`）不阻断 5 秒自动引导，仅显式发送 `fastboot -s xnuloader oem recovery` 时打断自动引导并进入 `[3] FASTBOOT USB DIAGNOSTICS`。
  2. **全状态单次强制恢复命令 `oem recovery`**：`fb_command()` 在 `lc_cmd_denied()` 之前响应 `oem recovery`（调用 `menu_enter_fastboot()`），在菜单倒计时期间进入 Fastboot 诊断循环。
  3. **独立引导异常退回自动解锁与红屏 Panic 横幅（`boot_fallback_enter()`、`ui_draw_fault_banner()`）**：`run_kernel(0, 0)` 因 panic、同步异常、五指长按退回或 50 秒心跳超时返回 `efi_main()` 时，自动调用 `boot_fallback_enter()` 置 `UI.ready = 1` 并由 `ui_draw_fault_banner()` 与 `ui_flush_splash_fb()` 向 `0xfc800000` 及 `0xfd400000` 双显示缓冲绘制红底白字 `KERNEL FAULT / HUNG - FASTBOOT RECOVERY` 横幅、故障状态、最后一条 `panic` 行和末尾 14 行内核日志，并对两个缓冲执行 `clean_dcache()`，直观区分「仍在启动」与「已退回／崩溃」。
  4. **120 秒无主机自动冷复位与 USB 端点隔离自愈（`boot_fallback_check()`）**：进入 `BOOT FALLBACK` 后若发现 `usb_out_lost` 或 `usb_in_lost`（USB 端点因超长包等原因在本次启动周期内被隔离），立即调用 `reboot()` 冷复位恢复 USB 链路；若 120 秒内未收到主机 USB 命令，`boot_fallback_check()` 自动调用 `reboot()` 重启，防止停留在退回画面。2026-12-11 起（内核与 loader `3cf5f17f`），没有电脑连着时返回后直接重启；五指退回停在 Fastboot 不限时，屏幕标题为 `BACK FROM IOS`，详见[引导目标切换 SOP](../plan/device-boot-target-sop.md) 第 4 节第 10 条。

### 6.6 `oem sh` 超长命令导致 `USB_EP_OUT` 端点永久隔离与五指退回问题

- 现象：iOS 26 在 Core 1..7 上交互正常，但主机执行 `fastboot -s xnuloader getvar product` 或 `getvar result` 全部超时无应答；此时在屏幕五指长按 1.5 秒触发 `exit_hold_elapsed()` 退回 `xnuloader`，旧版镜像画面冻结在最后一帧 iOS 桌面且不自动重启。
- 根因：
  1. [`loader_06_usb_entry.inc`](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc) 的 `usb_poll_command()` 向 DWC3 提交的 Bulk OUT 接收缓冲长度为 511 字节（`USB->send(USB_EP_OUT, 511, usb_rx_buf)`），且 `oem_shell()` 限制命令长度不超过 119 字节（`sizeof(live->cmd) - 1`）。

     - 主机发送超过 511 字节的 `fastboot oem "sh ..."` 命令时，DWC3 返回 `UsbDeviceTransferStatusCompleteError`，`usb_notification()` 调用 `usb_stop_endpoint(1, ...)` 将 `usb_out_lost` 置为 1。
     - 在本次启动周期内 Core 0 不再投递 `USB_EP_OUT` 接收 TRB，而 Core 1..7 上的 iOS 26 仍独立运行并持续通过 `wdt_pet()` 刷新 `host_last_cmd`。
  2. 五指长按 1.5 秒触发 `loader_return()` 后，所有 iOS 核心关闭，最后一帧画面留在 `0xfc800000`；旧版 `boot_fallback_enter()` 未置 `UI.ready = 1` 且未对 `0xfc800000` 执行 `clean_dcache()`，同时 `boot_fallback_check()` 每 120 秒重置 `host_last_cmd`，在 `usb_out_lost == 1` 下无法接收主机命令也无法触发看门狗复位。
- 约束与修复：
  1. 主机侧调用 `fastboot -s xnuloader oem "sh ..."` 时，单条命令总长必须控制在 119 字节以内（优先使用 `tools/k90auto/rsh.py`，其在发送前强制校验 `len(text) <= 119`），严禁发送超过 511 字节的 Fastboot 命令。
  2. `boot_fallback_enter()` 显式置 `UI.ready = 1` 并通过 `ui_flush_splash_fb()` 同步刷新 `0xfc800000` 与 `0xfd400000` 的数据缓存；`usb_command_loop()` 在 `boot_fallback_active && (usb_out_lost || usb_in_lost)` 时立即调用 `reboot()` 冷复位恢复 USB 端点。

### 6.7 刚开机的菜单与 Fastboot 空闲

适用于 2026-11-29 的 loader 与主机脚本改动，两者均未上机验证。

- 现象：开机菜单倒计时期间 `getvar result` 回答 `idle`，与 `oem recovery` 之后的 Fastboot 空闲态相同；倒计时结束后菜单自动启动 `boot_a` 的载荷。2026-11-29 的 s1a 轮次在内核早期复位，设备重新开机进入菜单，收尾读到 `idle` 后把这一轮记成没有复位，随后菜单启动了 `boot_a` 的独立载荷。
- 判据：
  - `last_result` 的初值是 `idle`（[`loader_05_layout_run_kernel.inc`](../../hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc)），运行内核后只会改写为 `running`、`returned`、`hung` 等状态。`oem run` 之后再读到 `idle`，说明 loader 已重新启动。
  - `getvar boot-menu` 在倒计时和随后的 iOS 启动画面期间回答 `active`，其余时间回答 `off`。v0.2.5 及之前的 loader 不认识这个变量，回答空值。
  - 倒计时期间的查询（`getvar`、`oem log`、`get_staged`、截图）不切换到 Fastboot 页面，也不取消倒计时。`lc_blocked_cmd` 列出的命令（`download`、`oem ramdisk`、`oem run`、`flash` 等）先结束菜单再执行，菜单不会再启动主机正在替换的载荷。
- 主机处理：`run-auto.py`、`recover-loader.py` 读到 `idle` 后查询 `boot-menu`，为 `active` 时发 `oem recovery` 锁定 Fastboot 空闲态。`run-auto.py` 收尾遇到这种情况时在 `reboot.json` 记 `restarted: true` 并以失败结束；`cycle.py` 的终态核验把仍在倒计时的菜单视为未就绪。查询回答空值或错误时按原逻辑处理，三项终态硬校验不变。
