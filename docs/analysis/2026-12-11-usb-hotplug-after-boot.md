# 开机后插入的数据线无法连接 xnuloader（P25）

适用 v0.2.8（loader build-id `218e9383`）及内核 `3cf5f17f`。现象为 2026-12-10 真机实测，原因来自 UEFI 驱动反汇编，修复方案尚未实现。2026-12-11 用户决定暂不处理，先记录。

## 1. 结论

- 只有 loader 启动时已经插着的数据线能让电脑枚举出 `xnuloader`。开机后才插上的线，无论在 iOS 运行期间还是内核返回 loader 之后，电脑都看不到手机。
- 插线检测由 UEFI 的 `UsbConfigDxe` 每 100 ms 的定时事件完成。内核运行期间以及资源保留返回之后，loader 屏蔽了本核中断，定时事件不再执行，插线状态一直停在「未连接」。
- loader 主动分派固件事件是候选方案。实现以[详细设计 §7](../plan/2026-12-21-power-sleep-usb-design.md#7-p25-首次插线与-loader-恢复)的事件寿命、中断状态与资源检查为准。
- 在修复之前，取日志必须插着数据线开机。内核 `3cf5f17f` 起，五指退回也只在连着电脑时生效。

## 2. 实测现象

主机每秒执行一次 `fastboot devices`，记录 `xnuloader` 出现与消失的时刻。

| 场景 | 结果 |
|---|---|
| 插线开机，iOS 运行中及内核返回后 | 一直可枚举，`oem log`、`get_staged` 正常 |
| 不插线开机，iOS 运行中插上 Mac 并等待 10 秒以上 | 不枚举 |
| 同上，插着线五指退回 | 返回后仍不枚举 |
| 插线开机后在 iOS 中拔线 | 消失；之后五指退回时 loader 记录的 `usb_connected` 仍为 1 |

未测场景有两个：插线开机后在 iOS 中拔线再插回；内核启动前停在 loader 自身 Fastboot 界面时插线。

## 3. 固件中的插线检测

以下地址均为镜像内相对地址，驱动位于 `hackios-xnu-kernel/Mu-Silicium/Binaries/annibale/QcomPkg/Drivers/`。

- `UsbConfigDxe` 在 `0x4378`～`0x43d0` 创建定时通知事件，回调 `0x4740`，事件句柄存于 `0x147C0`，随后立即触发一次，再设为 100 ms 周期。
- 回调经 `0x75AC`（`UsbConfigPortsQueryConnectionChange`）调用 UsbPwrCtrl 协议的 `GetTypeCPortStatus`，结果写入端口句柄 `+0x10`：0 为未连接，1 为设备侧，2 为主机侧。设备模式下插入分支还会执行 `InitCommon` 与 `InitDevice`。
- loader 调用的 `handle_event` 进入 `UsbDeviceDxe` `0x1764`，再到 `UsbfnDwc3Dxe` 的 `UsbfnDwcCorePoll`（`0x6350`）。后者只读取上面缓存的连接状态（`0x78E8`），不访问硬件。
- `UsbfnDwc3Dxe` 的 `0x6174` 在端口类型持续为 8 时最多执行 101 次 10 ms 等待，耗尽后仍有初始化路径。实际耗时需分别测量事件回调与 `handle_event`。
- `QCOM_USB_INIT_EVENT_GUID` 只在启动时由 `0x1C84` 处理一次，负责安装设备实例并绑定 `UsbfnDwc3Dxe`，与插线检测无关。

## 4. loader 轮询时检测停住的原因

- 内核启动时，`run_on_other_cpu` 调用 `held_irq_mask()`，屏蔽本核中断并清零 `ICC_IGRPEN1_EL1`（`hackios-xnu-kernel/xnuloader/loader_03_ufs_block_watch.inc`）。
- UEFI 定时事件只由定时器中断推进，软件无法代为推进（Mu 的 `ArmPkg/Drivers/TimerDxe/TimerDxe.c` 中 `TimerDriverGenerateSoftInterrupt` 返回 `EFI_UNSUPPORTED`）。
- 资源保留的返回（例如基带运行时的五指退回，`device 4`）不恢复中断，所以返回后同样不检测插线。
- 插线开机时，插入流程在屏蔽中断之前已经走完，控制器保持运行，之后只靠轮询就能维持连接。

## 5. loader 侧方案（未实现）

- `BS->signal_event` 可能触发其他待处理的事件，Mu 在降低 TPL 时还可能开启中断。先在独立环境验证分派范围和整个回调期间的中断状态。
- 事件句柄定位：用 UsbConfig 协议 GUID `e722b03f-b250-42ce-8ebd-5bd51812d037` 取得接口，由接口 `+0x30` 处的函数指针减 `0x159C` 得到驱动基址，取基址 `+0x147C0` 的事件句柄。
- 除接口版本、镜像范围和地址外，还要验证当前事件的类型、回调、代次与有效期。两个关闭点都会清空句柄槽。
- 首版只处理本次启动的首次连接。排除传输等待、在途端点、故障与保留状态，按详细设计逐项确认。

## 6. 风险与待核

- 端口状态的主路径与后备路径由配置选择。核对实际后端，以及它和 XNU 的 SPMI、GLINK 并发访问。
- 当前 Mu 构建的变量查找使用内存。两个 DXE 分别有 `UsbfnMaxSpeed` 的写入与读取点，见[变量服务复核](../plan/2026-12-21-power-sleep-usb-design.md#72-变量服务的实际行为)。
- 回调还会经 NPA／RPMh 投票，需要确认不会与内核冲突。
- 按完整同步调用的最大耗时核对块请求和看门狗预算。无法保证服务间隔时关闭运行态分派。
- Mac 口若被识别为 DCP 或浮空，固件会标记已插入但不启动控制器，需要实测 Mac 口的识别结果。

## 7. 验证步骤

1. 改动前：不插线开机，在菜单选 Fastboot，再插上 Mac，确认内核运行前热插拔可用。
2. 改动后：不插线开机进入 iOS，在桌面插上 Mac，确认约 2 秒内 `getvar product`、`build-id`、`result` 都能应答。
3. 同一轮核对 loader 日志中的事件地址与连接记录，以及 `render-report` 的 restart、gpu 两段、存储错误和看门狗复位。
4. 记录每次 `signal_event` 耗时，分别取空转和插入两种情况。
5. iOS 中插上电脑后做五指退回，确认 Fastboot 可用。
6. iOS 中插上充电头，确认不卡死。
