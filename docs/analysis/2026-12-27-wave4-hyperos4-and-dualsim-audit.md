# Wave 4 专题分析：#10 澎湃 OS 4 固件兼容性核查与双卡基带链路审计（2026-12-27）

本分析对应 `#10`（澎湃 OS 4 `OS4.0.6.0.XPKCNXM` / Android 17）与双卡基带尾项（`#7` / `#18` / `#20`），基于 2026-12-27 顶层与内核源码、Issue 讨论记录及 23G90 原版用户态组件反汇编结果编写。

## 1. `#10` 澎湃 OS 4（`OS4.0.6.0.XPKCNXM`）兼容性核查

### 1.1 历史故障归因与已关闭项

逐条核对 `#10` 全部 25 条评论与当前仓库构建脚本、内核固件加载器后，此前归因到澎湃 OS 4 差异的多项故障已定位并关闭：

- **v0.2.8 无基带版本号与 v0.3.3 短暂一格信号后断网**：前者来自 v0.2.8 尚未将 `/private/var/annibale/baseband/Mav25/` 打包进基带镜像（已随 `ff43603` / v0.3.0 修复），后者来自 MPSS 启动期 82 帧 RPMB 上限（已随 `c8102945` / v0.3.4 修复）。报告者在 v0.3.4 已确认基带版本号显示正常、5G 四格持续稳定。
- **`assemble.py` 与 `localfiles.py` 校验**：[assemble.py](../../tools/release/assemble.py) 与 [localfiles.py](../../tools/release/localfiles.py) 对固件产物只做非阻塞差异提示，不按澎湃 OS 3 的 SHA-256 阻断构建；`mk-fw-wifi.py` 与 `mk-fw-bt.py` 已实测从澎湃 OS 4 的 `modem_a`（`211,812,352` 字节）与 `bluetooth_a`（`8,388,608` 字节）正常提取 `image/kiwi/` 与 `image/hmt*`。
- **Android 17 移除 HIDL `bootctl`**：澎湃 OS 4 移除 HIDL `bootctrl@1.0`，改用 AIDL `android.hardware.boot.IBootControl/default`，该步骤已记录在[用户指南](../user-guide.md)与[双系统部署手册](../plan/dual-boot-setup.md)。[recover-loader.py](../../tools/k90auto/recover-loader.py) 与 [reboot-lk.py](../../tools/k90auto/reboot-lk.py) 均经 `adb reboot bootloader` 与 `fastboot set_active` 切槽，不依赖 `bootctl`。
- **内核固件与分段加载上限**：核查 `mhi_pcie_fw.c`（`amss20.bin` 上限 16 MiB，澎湃 OS 4 `WLAN.HMT.2.0-02977-...-1.117143.17` 已在 v0.2.8 实测扫描 98 信道并完成四次握手）、`adreno8_zap.c`（1 MiB / 32 段）、`annibale_bt_hci.c`（16 B 至 1 MiB，TLV 类型 2 与 4）、`annibale_ipa_mdt.inc`（64 KiB MDT / 128 段）、`annibale_adsp_fw.inc`（64 KiB MDT / 64 段）与 `annibale_iris_hw.c`（32 段），均留有足够余量。

### 1.2 本轮发现并修复的澎湃 OS 4 边界缺口

| 编号 | 文件与位置 | 根因 | 修复 | 状态 |
| --- | --- | --- | --- | --- |
| H1 | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ufs.c`（`ufs_check()`） | `ufs_references[]` 固定写死 `modem = 214,265,856` 字节，澎湃 OS 4 `modem_a` 仅 `211,812,352` 字节，启用 `ufs_check=1/2` 时会越界读取导致校验失败。 | 读取前按 `ufs_part_bytes(part)` 钳制待校验字节数（分区大小非零且参考长度超界时取实际分区长度）。 | ✅ 通过/已完成 |
| H2 | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ufs_rw.inc`（`ufs_fat16_path_read_impl()`） | 簇链循环上限为 `hop < 8192`，4 KiB 簇且 OTA 碎片化严重的 `.bNN` 分段超过 32 MiB 时会被截断。 | 将上限放宽到 FAT16 有效簇空间全范围 `hop < 65536`，同时继续防止坏 FAT 死循环。 | ✅ 通过/已完成 |
| H3 | `hackios-xnu-kernel/tools/mk-fw-wifi.py`（`Fat16`，同时被 `mk-fw-bt.py` 复用） | 缺少 BPB 与簇链边界检查，遇到 FAT32（`root_entries=0` 或 `fat_size=0`）、截断镜像或环状 FAT 时抛出底层 `struct.error` 或死循环；0 字节文件也会计算负偏移。 | 补齐 BPB 校验（扇区大小 512/4096、非 FAT32、数据区未越界）、0 字节文件直接返回空串、簇链越界与成环检查并输出明确 `SystemExit` 提示。 | ✅ 通过/已完成 |

### 1.3 待继续跟踪的边界

- **跨槽混刷的 `_a` / `_b` 优先级**：`ufs_fat16_path_read_impl()` 当前固定按 `modem_a -> modemfirmware_a -> modem_b -> modemfirmware_b` 查找。若设备一槽为澎湃 OS 4、另一槽为澎湃 OS 3 且 HackiOS 从 B 槽启动，内核仍会先读 `modem_a`。现阶段 `xnuloader` 尚未向 XNU 传递 `loader_slot`，后续如需支持跨槽混刷，需在 `loader_block` 增加活动槽位字段并同步修改 UFS 查找顺序。
- **`#10` v0.3.3/v0.3.4 Wi-Fi 扫描列表为空**：仍缺少澎湃 OS 4 报告者在 v0.3.4 或 v0.3.5+ 上的 `oem log`。v0.3.4 之后仓库已合入 `ec1eecce`（WCN7850 `peer_id=0`、RX 短缺补帧、保留 DMA 槽与 VHT160/BA 修复）与 `76c1a8d0`/`a3147b27`（AWDL ROC 门控与开放热点支持），待报告者回传新日志复核。

## 2. 双卡基带链路静态审计（`#7` / `#18` / `#20`）

### 2.1 23G90 原版组件与四大中文运营商包核查结论

- **QMI NAS `0x004B`（`SetDualStandbyPref`）**：反汇编 23G90 `libCommCenterMCommandDrivers.dylib`（`0x23e20bd98..0x23e20c0c8`，`QMIBasebandSettingsDriver::sendActiveSubs`）确认，原版 CommCenter 在双卡激活时原生发送 NAS `0x004B` 并携带 TLV `0x14`（`activeSubs` 位掩码：bit 0 对应卡 1，bit 1 对应卡 2），内核桥无需伪造该请求。
- **`CardProvisionedState` 与双卡激活**：核对 23G90 `CommCenter`（`0x1012e3084..0x1012e3148`），`ec1eecce` 已通过 BSP `0xb00c` 线值 `0x50=3` 与（卡 2 存在时）`0x51=3` 驱动槽位状态转入 `kCardProvisionedStateProvisioned`，拔卡省略 `0x51` 时回退到 `Unknown`。
- **四大运营商 4G 标签核查**：解析 23G90 `CMCC_cn`、`Unicom_cn`、`ChinaTelecom_USIM_cn` 与 `CBN_cn` 四个运营商包，均设置 `DataIndicatorOverrideForLTE = "4G"`，且 `CBN_cn.bundle`（`46015`）的 `supported_devices.plist` 已包含 `V57`。
- **`#18` 广电卡（`CBN_cn`）归因**：`CBN_cn.bundle/overrides_V53_V54_V57.plist` 已启用 `SupportsImsCapability`、`SupportsVoNR`、`EnableVoNRByDefault` 与 `IMSConfig.SMS.SupportedDomains.NR`；其 `carrier.plist` 关闭 CS 回落与非 VoLTE 短信（`BlockCallsOverCS=True`、`allowCSFBInVolteMode=False`、`IMSConfig.SMS.enableInNonVoLTEMode=False`），IMS APN 为大写 `"IMS"` 且要求 `UseIPSec=True` / `AKAv1-MD5`。`#18` 反馈广电卡在 v0.3.2 仅数据可用、无法通话与发短信属于纯 IMS/VoNR 注册或承载问题，待实机广电卡 `oem log` 进一步定位。
- **PDP 接口上限评估**：当前 `annibale_ipa.c` 的 `IPA_PDP_COUNT = 4` 与 `annibale_bb_qmux.h` 的 `BBQ_WDS_PDP_MAX = 4` 提供 `pdp_ip0..3`（`mux_id 1..4`），可同时承载双卡各自的 Internet + IMS 共 4 路 PDN；`AnnibaleBaseband.cpp` 的 `BB_APPENDER_MAX_PDP_UNITS = 8`，`CommCenter` 的 `supportedPDPContextCount()` 为 10。本轮无实机双卡日志表明触发 `mux >= 5`，保持 4 路默认配置不变；若后续双物理卡真机日志出现 `BBQ_WDS_ERR_INVALID_OPERATION`（如双卡并发 Internet + IMS + XCAP），再同步提升两处常量。

### 2.2 本轮发现并修复的三个双卡内核缺陷

| 编号 | 文件与位置 | 根因 | 修复 | 状态 |
| --- | --- | --- | --- | --- |
| B1 | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_activation.h`（`bba_uim_absent_slots()`）、`hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandPolicy.inc`（`bb_sim_answer()`） | `bba_uim_absent_slots()` 在 `0x0032`（`UIM STATUS_CHANGE_IND`）缺少旧版 TLV `0x10` 时错查 TLV `0x11` 作为 `extended_card_status`；按高通 QMI UIM IDL 及同仓 `annibale_modem_uim.inc` 实测，TLV `0x11` 为 `card_status_validity`，真正的扩展卡状态在 `0x0032` 为 TLV `0x12`，在 `0x002F`（`GET_CARD_STATUS` 应答）为 TLV `0x13`（且需校验结果 TLV `0x02 == 0`）。此外 `bb_sim_answer()` 此前未对 `0x002F` 应答做离槽清理，且未按 `msg == 0x0020` 过滤读透明应答循环。 | 修正 `bba_uim_absent_slots()` 同时支持 `0x0032`（`0x10` / `0x12`）与 `0x002F`（`0x02 == 0` 且 `0x10` / `0x13`），绝不将 `0x11` 当扩展卡状态；`bb_sim_answer()` 在 `0x0032` 与 `0x002F` 上均触发离槽清理，并仅对 `0x0020` 应答消费 `bb_sim_reads`。 | ✅ 通过/已完成 |
| B2 | `hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandPolicy.inc`（`bb_sim_answer()`） | 卡槽在未先收到 `ABSENT` 的情况下热插拔换卡时，新卡的 `EF_ICCID` 应答覆盖了 `iccid`，却保留了旧卡的 `imsi_known`/`imsi` 与旧卡在途 `EF_IMSI` 读请求，立即向 CommCenter 推送「新 ICCID + 旧 IMSI」错配激活通知。 | 当某槽已有 `iccid_known` 且新读到的 `EF_ICCID` 发生变化时，先清空该槽 `imsi_known`/`imsi` 与在途 `BBA_EF_IMSI` 记录，再发出激活通知；首次开机 `EF_IMSI` 先于 `EF_ICCID` 返回时保留合法 IMSI。 | ✅ 通过/已完成 |
| B3 | `hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bb_qmux.h`（`bbq_mux_modem()`、`bbq_mux_idle()`）、`hackios-xnu-kernel/xnu/files/iokit/Kernel/AnnibaleBasebandPolicy.inc`（`bb_nas_sub_local()`） | `bbq_mux_client_index()` 对 `nas_sub >= BBQ_NAS_SUBS`（如副卡之外的第三订阅 `sub=2`）回落返回 `0`，导致该客户端除 `0x45`/`0x33` 之外的 NAS 请求（如 `0x24`、`0x4f`、`0x03`）被转发到卡 1 的共享端口 `bb_mux_port[0]`，且卡 1 的广播指示会泄漏到该客户端并阻止 `mux[0]` 空闲关闭。 | 保留 `bbq_mux_client_index()` 原实现以兼容既有变异测试，在 `bbq_mux_modem()` 与 `bbq_mux_idle()` 过滤 `nas_sub < BBQ_NAS_SUBS`；`bb_nas_sub_local()` 拦截全部 `nas_sub >= BBQ_NAS_SUBS` 请求（`0x45`/`0x33`/`0x03` 本地返回成功，其余查询返回 `BBQ_ERR_NOT_SUPPORTED`）。 | ✅ 通过/已完成 |

## 3. 宿主验证与真机剩余项

### 3.1 宿主验证结果

- 新增 [test-annibale-bb-dualsim.py](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-dualsim.py) 与 [test-mk-fw-extract.py](../../hackios-xnu-kernel/tools/tests/test-mk-fw-extract.py)，并扩展 [test-annibale-bb-activation.py](../../hackios-xnu-kernel/tools/tests/test-annibale-bb-activation.py)，在 ASan + UBSan 下验证 B1/B2/B3 与 H1/H2/H3 全部路径。
- `python3 tools/run-host-tests.py bb-activation bb-bridge bb-mux bb-ctl-log bb-dualsim mk-fw-extract ufs-fat16 ufs-handback` 全部通过（8/8 成功），`test-annibale-bb-mux.py --mutations` 全部变异用例成功拦截。
- 使用真实 XNU 12377 `arm64` 编译参数对 `AnnibaleBaseband.cpp` 与 `annibale_ufs.c` 执行 `-Wshadow -fsyntax-only`，返回码均为 `0` 且无新增告警。

### 3.2 真机待验证项

- 🔍 双物理 SIM 卡同时插卡驻网、副卡 WDS 数据附着、切换默认数据卡（`BBQ_DSD_SWITCH_DDS`）与热插拔换卡，以及验证双卡并发场景下是否触及 `mux >= 5`。
- 🔍 澎湃 OS 4 设备运行 `ufs_check=1` 校验 `modem_a`（`211,812,352` 字节）与新版本 Wi-Fi 扫描日志（`#10`），以及广电卡实机 IMS/VoNR 注册日志（`#18`）。
