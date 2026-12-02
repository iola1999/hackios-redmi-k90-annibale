# S8 原生 USB 根因排查（2026-12-01）

跟进：docs/backlog/system.md S8。适用版本：分支 k90-port 当前工作树。分析范围：静态（含两个 EFI 二进制只读反汇编）。逐条出处见 `out/rca-2026-12-01/s8/notes.md`（已确认 28/推测 6/缺口 6）。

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

本轮纯静态；notes：`out/rca-2026-12-01/s8/notes.md`。复核记录：`loader_06_usb_entry.inc:53-58` usb_start 与 EFI guid 逐字核对一致；全树 `USB->stop`/`stop_ex` 仅命中 endpoint 辅助函数（控制权停止确实缺失）。
