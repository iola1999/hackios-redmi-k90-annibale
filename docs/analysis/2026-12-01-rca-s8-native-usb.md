# S8 原生 USB 根因排查（2026-12-01）

现行状态见[平台待办](../backlog/platform.md#2-电源与尚未完成的硬件能力)。初始分析基于 k90-port 和两份 EFI 二进制，记录见 `out/rca-2026-12-01/s8/notes.md`。后续宿主验证与真机恢复边界见第 9 节。

## 1. 结论（已定因：四层同时未闭合）

原生 USB 卡在四层同时未闭合：loader/固件控制权与恢复、K90 DWC3 板级接管、23G90 闭源 USB kext ABI、lockdownd/configd 用户态启动。当前 loader 的固件 USB 仍是无人值守恢复通道，不得先破后立。

## 2. 现象与已有记录

现有开发依赖 loader fastboot 通道做全部恢复操作；内核侧只有共存读取（电池用 DCTL/DSTS 判断主机连接）。

## 3. 根因与证据链（已确认）

- USB 控制权仍在 loader/固件：loader 经 Qualcomm `EFI_USB_DEVICE_PROTOCOL` 调 start_ex（`loader_06_usb_entry.inc:53-92`），XNU 运行期 watch loop 每轮仍执行 `usb_poll_command()`（`loader_03_ufs_block_watch.inc:832`）；全树无 `USB->stop` 调用点，内核返回路径无 USB 归还步骤（`loader_05_layout_run_kernel.inc:301-318`）。
- 内核只读 DWC3 状态未接管：`annibale_battery.c:824-833/1016-1021/1150`。
- 固件 Stop 路径静态存在（新进展）：`UsbDeviceDxe.efi` Stop 槽位 `.text 0x1b94` abort 控制传输并释放；`UsbfnDwc3Dxe.efi` `.text 0x4d34-0x4d74` 清 DCTL bit31 并等 DSTS 停止位。但时钟/供电/PHY/SMMU/IRQ 回收与重新 StartEx 未证明。
- 23G90 kernelcache 原版组件存在（IOUSBDeviceFamily/AppleUSBXDCI/AppleUSBXDCIARM/AppleUSBDeviceMux），但 XDCIARM personalities 只匹配 Apple `usb-drd,t*` 节点，全无 dwc3/sm8750 命中——问题重心转为 arm64e/PAC prelink、闭源 ABI、内核 exports 与高通外层集成。
- 项目侧硬阻断：`build-macos.sh:4-5` 不生成 kext 符号集、`31a-OSKext.cpp.patch` 确认无 kext 加载、无 DWC3/XDCI 实现；`mkjobs.py:159-164` 默认过滤 lockdown 与 usb。

## 4. 推测

见 notes（Stop 后恢复可行性、ABI 嫁接成本），均标注推测。

## 5. 已排除的原因

「原版 USB 组件不存在」——kernelcache 扫描确认存在，排除。

## 6. 修复方向

三轮递进验证路径（只描述）：先验证 loader 内 Stop/StartEx 或重新 locate protocol 后 fastboot 能否恢复（不动 XNU USB）→ 有恢复路径后验证内核 probe/枚举 → 再开 configd/lockdownd。

## 7. 缺口与所需条件

时钟/供电/PHY/SMMU/IRQ 回收序列、PAC prelink 可行性、闭源 ABI 细节——缺口 6 条见 notes。

## 8. 轮次与产物

原始静态分析记录在 `out/rca-2026-12-01/s8/notes.md`，其中核对了 `usb_start` 使用的 EFI GUID，以及 `USB->stop` 和 `stop_ex` 的调用范围。

## 9. 固件停止状态与 loader 初始化回归

K90 的 `UsbfnDwc3Dxe.efi` 在 RVA `0x4d34–0x4d74` 清除运行位并等待 `DSTS` 停止位；超时分支仍进入部分软件清理。有效实例的 `StopController` 包装在 RVA `0x33cc` 无条件返回成功。后续所有权交接需独立核对硬件已停、端点完成、DMA、IRQ 和 SMMU 映射。该固件协议的 `Stop` 契约也要求停用后停止访问旧实例，重新取得 Fastboot 的入口仍待验证。

loader 现在只在 `StartEx` 和两块传输缓冲均就绪后发布 USB 协议。调用过 `StartEx` 的半初始化状态留待复位。宿主新增五种故障和重复调用检查，现有恢复与持有状态各 16 种检查通过。手机版 EFI 在隔离目录编译、链接成功，尚未上机。USB 控制器交接仍待验证。[USB 启动回归](../../hackios-xnu-kernel/tools/tests/test-loader-usb-start.py)

固件在清除 `RUN_STOP` 前还有一段按待处理事件计数重试的循环，未找到独立迭代上限。首轮停止测试前须先确认不依赖被测 USB 和 XNU 调度的有界恢复。新增[离线判读器](../../hackios-xnu-kernel/tools/s8-usb-stop-report.py)分别报告 EFI 返回值、硬件停止位、事件环 0 遮罩及残留；即使两次样本均已停止，IRQ、SMMU、DMA 释放和恢复仍列为未验证。判读器不访问设备。

Haven 看门狗已有 loader 停止喂狗后复位的实测，未覆盖 EFI USB Stop 卡住、XNU 运行或其他核仍在喂狗。宿主检查确认 `armed` 只反映首次 `PET` 成功，不能确认请求的超时已生效。

- 当前驻留 Fastboot 可用：USB 枚举后保持 Fastboot、结束菜单倒计时，再重新查询 `product`、`build-id`、`result` 和 `ramdisk-state`。核对 `product=xnuloader`、预期 build-id、空闲状态和空常驻区，并确认后续查询成功。P13 沿用现行共享恢复流程。
- S8 独立复位：另需能区分复位前的 loader 实例与本次新启动的观测，并确认复位来源和耗时。原实例也可能以相同序列号应答新的查询；只有上述驻留读回时，复位仍记为未验证。原生接管前仍须确认有界的独立恢复、控制器实际停止及 DMA 清理。
