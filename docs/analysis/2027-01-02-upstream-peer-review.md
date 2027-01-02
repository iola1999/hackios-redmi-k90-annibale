# 上游与同类生态全量核查及分级吸收对照（2027-01-02）

本文以 REDMI K90（`annibale`，SM8750，iOS 26.6.2 / `23G90`，XNU `12377.121.6`）的 `v0.3.15` 发布基线（主仓 `fe9f47e`，内核 `1ddda4fb` 与用户态 `e86a9ce`）为参照，汇总截至 2027-01-02 的公开仓库演进与 `23G90` 反汇编核对结论。前序脉络承接 [2026-11-12 上游对照](2026-11-12-upstream-review.md)与 [TurnipMetal 参考对照](2026-12-24-erhai-macos-reference.md)，并衔接 12 月下旬的 [UniXNU 更新对照](2026-12-25-unixnu-changelog-review.md)，以及 [iDroid 参考对照](2026-12-27-idroid-reference-review.md)和 [NX789J 服务分析](2026-12-27-nx789j-zero-vm-apple-services-review.md)。

全部候选项按工程边界分为三级：Tier 1 为由 `23G90` 原生 ABI、硬件手册或编译器语义直接确定且可经宿主测试与交叉编译离线校验的改动；Tier 2 为耦合面板时序、被动散热热容或实机状态的真机待验证项，统一登记入[待办目录](../backlog/README.md)；Tier 3 为 K90 已具备实现、异构硬件不兼容或违反 `AGENTS.md §6` 及开源许可证边界的排除项。

## 1. 核查范围与生态拓扑演进

截至 2027-01-02，五个上游与同类生态分支均发生了仓库结构或协议层更新。下表汇总本次核查的版本范围与架构差异。

| 生态方向 | 本轮核查范围 | 仓库演进与对 K90 的适配边界 |
| --- | --- | --- |
| `GIT-LINCC/nx789j-hakios-ios26` | `ddd2fa2..0ff1974`（Wave 60～99，共 80 个提交） | 同为 SM8750 + Adreno 830 + WCN7850 + SDX71M + `23G90`；但数据卷仍为 HFSX 垫片，配主动风扇与双电芯旁路充电，且仓库采用 `GPL-3.0-or-later`，主仓严禁复制其 GPL 源码或应用层 Swizzle，仅按硬件手册与 `23G90` 反汇编独立实现公开 ABI 修复 |
| `tiann/iDroid` 与 `tiann/iauth` | `iDroid v0.13.0..v0.15.2`；`iauth v0.7.0..v0.9.0` 及开放 PR `#63`、`#65`～`#68` | `iauth` 协议更新与本地守护进程安全加固已同步至独立 `GPL-3.0-or-later` 仓库 `iola1999/hackios-redmi-k90-iauth`（[`v0.7.0-k90.4`](https://github.com/iola1999/hackios-redmi-k90-iauth/releases/tag/v0.7.0-k90.4)，提交 `aadff5d`）；`iDroid` 针对用户态模拟层的二进制补丁不适用于原生 XNU |
| `UniXNU` 组件仓 | `NativeMetal`、`QcomIris`、`Ath12kWifi`、`QcomSdx70Baseband`、`QcomQshSensors`、`AppleKeyStoreState`、`QcomCs35l41Audio`（截至 `2027-01-01`） | 旧 `AdrenoMetal` 已于 `2026-12-17`（`a28c12ee`）废弃，主线切换至 `AIR -> NIR -> ir3` 路线的 `NativeMetal`；各外设拆分为独立驱动组件仓 |
| SM8750 同 SoC 移植 | `yzddmr6/TurnipMetal` `1.3.0`（70 份补丁）、`onepluspad-2pro-macos` `1.3.0`、`oneplus13-macos` `0.2.0`、`UniXNU-Pagani_SM8750`、`UniXNU-OnePlus13T` | `TurnipMetal` 采用 MIT / BSD-2-Clause-Patent 许可，其纯 `ir3`/`nir` 补丁与 MSL 内建函数可直接对照；`Pagani` 与 `OnePlus13T` 自 2026 年 11 月至 12 月起无新增驱动代码提交 |
| `oosexgang` HakiOS 与 Mesa 上游 | HakiOS 重组五仓；Mesa `main` `2026-11-10..2027-01-01` `ir3`/`fd6`/`fdl` 提交 | `hakios-xnu-kernel` 已拆分为 `hxnu-mainline-kernel`、`hxnu-metal-engine`、`xnu-hackios-userland`、`hxnu-modem-engine` 与 `xnu-uefi`；[11-12 对照 §5](2026-11-12-upstream-review.md#5-mesa) 登记的 6 项 Mesa 修复中，`8511f446` 与 `5a9db0be` 已在 `rebase-26/0018` 合入，其余 4 项并入本批 Tier 1 |

## 2. 本批离线吸收的确定性契约与编译器修复（Tier 1）

### 2.1 图形驱动、Mesa A830 与 AIR 前端

下表列出本批在 `hackios-xnu-userland/tools/mesa/` 与 `hackios-xnu-kernel/tools/userland-driver/` 离线合入并通过宿主测试及 `arm64e` 编译的图形修复。

| 子项与上游参考 | K90 目标位置 | 根因与契约核对结论 | 关联问题 |
| --- | --- | --- | --- |
| Mesa `f968168a`、`313d972d`、`c51e70c3`、`2d2b3a98`、`466b755b` 及 `fd_resource_get_address` | 用户态 `3906ff2`（`rebase-26/0052-fd6-a830-fence-gmem-and-descriptors.patch`） | 新增 `FD_CACHE_FLUSH_TS`（`needs_seqno=true`）修复 `fd6_fence_write<CHIP>` 不写序号导致的 `autotune.pending_results` 持续泄漏；在 `FD_GMEM_FB_READ` 的 `tile_loads` 与 `subpass_clears` 后补齐 4 事件 `CCU_CLEAN_BLIT_CACHE` 与 `SUBPASS_SLICE_FENCE`；修正 `vsc_prim_strm` 溢出标记为 `3 + pitch`；A8XX `DESC_BUFFER` 改用 32 位 `NUM_ELEMENTS`，拦截 `> 4 GiB` 纹理布局并导出 BO IOVA（`988037f5` 针对 `26.2.5` 之后提交，无需移植） | `#54`、`#100`、`#104`、`#119`、`G2`、`G4` |
| Mesa `ir3` 正确性与编译降耗补丁集（`1af2863`、`906e07e`、`a4a7807c`、`9b0a38ca`、`3b9f4532`、`11acc2d9`、`175382d0`、`71b1ea63`、`d1ceff6d`、`7e40a350`、`0055`、`c0eb605a`、`d0af0d6e`、`d520ae90`、`2f8478ce`、`df4ac901`） | 用户态 `3906ff2`（`rebase-26/0053..0055`） | 补齐 A830 顶点着色器双波 `(jp)` 重收敛、32 位双分量 `isam.v` 标量拆分、`opt_jump` `(ss)/(sy)` 同步保留与延迟死块清理、1-bit 子组结果归一化、UBO 范围 32 位溢出与 `BASE` 偏移、`ir3_cf` 转换折叠、8 位 `icsel_eqz`、单块自循环回边搬移、`bary.f -> kill` DAG 边、64 KiB/fiber `pvtmem` 上限与 `lower_fquantize2f16`；并用双支配栈消除 `ir3_merge_regs` 二次方退化 | `#54`、`#104`、`#119`、`G4` |
| AIR 位移钳制、非宽松原子序与算术内建（`NativeMetal` `fe03d635`、`2931a976`、`cd8757a2`；`TurnipMetal` `3488f2a7`、`2b635346`） | 用户态 `3906ff2`（`tools/mesa/air/`）、内核 `095790bf`（`annibalemetal_device.inc`） | 钳制位码对齐指数至 `2^29` 防 32 位左移未定义行为；对非 `relaxed` 内存序的 `air.atomic.*` 与 `cmpxchg` 发射 `NIR_MEMORY_ACQ_REL` 屏障并支持整数 `sub` RMW；补齐 8～64 位有符号／无符号整数 `mad_sat`、`hadd`、`rhadd` 及 `fdim`、`copysign`、`asinh`、`acosh`、`atanh`；导出 `rwa_buffer_gpu_address` 并透传 `MTLSamplerDescriptor.lodBias` | `#119` |
| Metal 预热缓存并发清理保护 | 内核 `095790bf`（`annibalemetal_prewarm_store.h`、`annibalemetal_prewarm_policy.h`） | 通过 `.prune.active` 与 `.publish.lock` 无死锁 `flock` 顺序及 `(st_dev, st_ino, st_mtimespec)` 复核，消除后台 `rw_prewarm_prune` 误删前台刚复用字节码的竞态（ASan+UBSan+TSan 通过，限速扫描期前台写入平均 `0.36 ms`） | `#111` |
| `AnnibaleMetal` 三平面 I420、`gpuAddress` 与 `8 MiB` 栈异步 PSO 线程池（`nx789j` `8c565e2` 及 `23G90` 反汇编） | 内核 `095790bf`（`annibaledrawable.m`、`annibalemetal_texture.inc`、`annibalemetal_yuv.inc`、`annibalemetal_buffer_pipeline.inc`、`annibalemetal_async_pso.inc`） | 支持软件解码器 `'y420'`/`'f420'` 三平面绑定、`'420v'/'420f'` 平面 0 `A8Unorm`/`R8Unorm_sRGB`、`-newTextureWithDescriptor:iosurface:plane:slice:` 与 YCbCr 矩阵 `2`/`7`；经 `rwa_buffer_gpu_address` 填充 `MTLBuffer.gpuAddress` IOVA；将 4 个异步 `completionHandler:` PSO 接口迁入显式 `8 MiB` 栈有界线程池 | `#104`、`#119` |

### 2.2 显示与多媒体及传感器契约

下表列出多媒体与感知子系统对齐 `23G90` 二进制契约的离线修复项。

| 子项与上游参考 | K90 目标位置 | 根因与契约核对结论 | 关联问题 |
| --- | --- | --- | --- |
| `MiniM2Scaler` 翻转位序修正（`nx789j` `0ff1974`、`23G90` `VTPixelRotationSession`） | 内核 `095790bf`（`MiniM2Scaler.cpp`） | `IOSurfaceAccelerator` 3 位对称变换定义为 `bit 0 = FlipV (1)`、`bit 1 = FlipH (2)`、`bit 2 = CW90 (4)`；修正此前反置的 `FlipH`/`FlipV` 位序，消除前摄通话水平镜像被叠加 180° 上下颠倒的缺陷（16 种组合全覆盖） | `#101` |
| Iris 同步／异步解码输出顺序拆分与 AV1 分隔符重排（`nx789j` `66114a6`、`QcomIris` `3944d594`） | 内核 `095790bf`（`annibale_iris_hfi.c`）、用户态 `aceebc2`（`videotoolbox_iris.c`、`videotoolbox_iris_codec.inc`） | 同步解码保留 `HFI_PROP_DECODE_ORDER_OUTPUT = 1`（1 进 1 出），异步重排会话以 `IRIS_CODEC_FLAG_DISPLAY_ORDER` 设为 `0` 由 VPU DPB 按 POC 显示序输出并支持中途 `IRIS_FRAME_DRAIN`；按 AV1 §7.5 将 `av1C` 序列头插在起始 `OBU_TEMPORAL_DELIMITER`（type 2）之后，且核实线性 `HFI_PORT_RAW` 未下发 `HFI_PROP_UBWC_STRIDE_SCANLINE` | `#100`、`#119`、`M28` |
| `CLSensorFusionService9AxisSPU` 九轴 `type=2` 报文与新装传感器提取（`23G90` `locationd` `0x1010f56f4`／`CoreMotion` `0x19c6147f8` 反汇编、`nx789j` `829bb2c`） | 用户态 `aceebc2`（`input26_motion_fusion.c`、`input26_mag.c`、`input26_service.c`）、内核 `13865b09`（`annibale_adsp_sensors_seed.inc`）、`tools/release/assemble.py` | `CoreMotion` 在 `type == 3` 六轴分支清零磁场并写 `headingAccuracy = -1.0f`；绑定 `0xff0c / usage 4` 输出 100 字节原生 `type = 2` 九轴 SPU 报文（`XMagneticNorthZVertical` 四元数与 `[0, 360)` 倾角补偿航向）并在静止期冻结硬铁球面拟合，同时补齐 `assemble.py sensors` 提取与内核首启落盘校验 | `#114`、`#119` |
| 通话 `HAC` 控件、VPIO 参考环回、双流路由仲裁与 `VoiceMemos` 非 FOA 声明（`23G90` `VirtualAudio`／`VoiceMemos` 反汇编、`nx789j` `2361025`） | 用户态 `aceebc2`（`audio_plugin.c`、`audio_plugin_controls.inc`、`avfcapture_caps.inc`）、内核 `13865b09`（`annibale_audio_amp.c`、`annibale_audio_reach.c`） | 在 `OBJECT_RECEIVER` 补齐独立 `HAC_ELEMENT = 5`（`'phac'`）消除通话激活路由异常，补发 `'sact'` 通知，收窄 `TIMESTAMP_PERIOD = 1920`（`40 ms`），新增淘汰最旧帧的 `8192` 帧 VPIO 参考环回、双输出流 `500 ms` 持锁仲裁与听筒 `+12 dB` 数字衰减，并在 `gAVGQBoolDict` 将 `AVGQX3DWIDHL6QYY3OCER3G5UEM2QU` 设为 `false` 使语音备忘录走常规 `AVAudioSession` | `#91`、`#95`、`#117` |

### 2.3 内核、平台服务与无根环境

下表列出内核、平台服务与无根生态已通过离线编译及宿主测试的改动。

| 子项与上游参考 | K90 目标位置 | 根因与契约核对结论 | 关联问题 |
| --- | --- | --- | --- |
| `hw.cpufamily` 非 SME 兜底（`nx789j` `545a57f`） | 内核 `13865b09`（`36-osfmk%arm%cpuid.c.patch`） | 非 Apple `MIDR_EL1` 兜底返回 `CPUFAMILY_ARM_COLL`（`0x2876f5b5`，A17 Pro）与 `CPUSUBFAMILY_ARM_HP`，匹配 Oryon `BF16/I8MM` 且 `FEAT_SME=0` 的指令集，消除 `cpufamily == 0` 断言及 A18 代号引发的 `smstart` `SIGILL` | `#88`、`#101`、`#119` |
| `DEVELOPMENT` `memorystatus` 对齐 `RELEASE`、大进程 Corpse 抑制与 `V57` Jetsam 表（`nx789j` `dbad23a`、`5afe912`；`HakiOS` `e10c46ac`） | 内核 `13865b09`（`10-bsd%kern%kern_memorystatus.c.patch`、`116-osfmk%kern%task.c.patch`、`117-osfmk%kern%recount.c.patch`）、`tools/k90auto/package_jetsam.py` | `proc_memstat_skip()` 对齐 `RELEASE` 空操作，抑制 `>= 1024 MiB` 进程的 `EXC_RESOURCE` Corpse 与崩溃报告派生，Band `100..149` 杀进程后增加至多 `750 ms` 有界健康复检；修复 `recount_startup()` 稀疏核簇掩码长度计算；补齐 `keyboard-service`、`NTKFaceSnapshotService`、`gamepolicyd` 与 `CallHistorySyncHelper` Jetsam 限额 | `#103`、`#119` |
| UFS 刷盘 `UNIT ATTENTION` 重试与 `MiniAppleKeyStore` selector 57（`HakiOS` `23728a72`；`AppleKeyStoreState` `1c71b832`） | 内核 `13865b09`（`annibale_ufshc_rw.inc`、`annibale_ufs_rw.inc`、`MiniAppleKeyStore.cpp`）、[numbers.toml](../contracts/numbers.toml) | `ufshc_sync_cache()` 收到 `CHECK CONDITION` + `UNIT ATTENTION`（`0x06`）时有界重试一次，兼容 `DKIOCSYNCHRONIZE`；`MiniAppleKeyStore` 处理 `kAKSRemotePeerGetState = 0x39`（`57`）返回 `kIOReturnNotReady`（0 输出），并对齐 `battery_only` `PROC` 契约登记 | `S1`、`S2`、`S33` |
| 来电 Mach 沙盒扩展、`callservicesd` 唤醒事件、MPSS DSM 守卫与指纹熄屏重热（`iDroid` `#5746`/`#5913`；`nx789j` `2361025`；`QcomSdx70Baseband` `bd8c7e3a`） | 内核 `13865b09`（`kern_minisandbox_extension.inc`、`annibale_modem_ssr.inc`、`annibale_bb_activation.h`）、用户态 `aceebc2`（`mkjobs.py`、`bkdm1_mesa.m`） | 实现 `MINISANDBOX_EXTENSION_TYPE_MACH` 与 `TARGET_PID` 扩展消费（解决 `chronod` `InCallActivities` 报错），保留 `callservicesd` 与 `StatusKitAgent` `LaunchEvents`；为 `modem_dsm_unassign()` 加 `released && ipa_quiescent` 守卫，补齐 `bkdm1_mesa.m` 面板熄屏 `ECANCELED` 挂起与唤醒重热及 ITU-T E.118 `0x89` 十六进制兼容 ICCID 校验 | `#7`、`#91`、`#119` |
| Wi-Fi `1447` B 尾字节修正、`NATIVE_WIFI` A-MSDU 解封装、空闲收包保活与严格 RX 校验和（`nx789j` `b81d4f8`、`43c40ef`） | 内核 `3f93fefc`（`lx_80211.c`、`lx_80211_heard.inc`、`lx_base.c`、`0015-fix-wcn7850-rx-decap-and-coalesce.patch`、`annibale_net_csum.h`、`annibale_apple80211.c`） | 修正 `lx_ethernet_send` 多算 2 字节尾空间导致的 `1447/1448` B 局域网帧超长丢弃；修复 `NATIVE_WIFI` 下 `ldesc` `msdu_end`、`lx_pskb_expand_head`、`DP_RX_DECAP_TYPE_8023` 与软件 QoS A-MSDU 拆包四项公网 TLS 大突发丢包缺陷；设 `dynamic_ps_timeout = 200` 与关联扫描 `idle_time = 25`；收紧 `HOST_AP_MODE` `EOPNOTSUPP` 并启用非分片无选项 IPv4/IPv6 TCP/UDP RX 校验和标记 | `#54`、`#107`、`#112`、`#116`、`#119` |
| Rootless `ContainerBundleMirror`、受限 `launchd` 服务与双架构 `libannibale-tweaks.dylib`（`nx789j` `b2e4345`；`iauth` `v0.9.0`） | 用户态 `1ec6044`（`userland/src/bootstrap/`、`annibale_jb_daemons*`、`compile_targets.py`、`inject_tweaks.c`）、`hackios-redmi-k90-iauth` `aadff5d` | 同步 `irisin.app` 容器 `0:0` `go-w` 逐字节镜像并兼容 `5.3.x` APT 升级；经受限 `launchctl`/`icli` 托管 `MachServices`（一次性启用 `ighostvtd` 等 4 项配套服务，卸载未启用 `sshd`）；产出 `arm64 + arm64e` 双切片 `libannibale-tweaks.dylib` 并排除包管理与认证进程；外置发布 `appleauth 0.7.0-k90.4`（GSA `Xcode` 请求头、无锁代际预配、`403` Origin/Host 守卫、`16` 连接上限与临时缓存 `O_NOFOLLOW`） | `#74`、`#110`、`#115`、`#118`、`#119` |

## 3. 23G90 `fileproviderd` 与 APFS VFS 契约核查

`tiann/iDroid#6249` 与 `tiann/iauth#58` 报告登录 Apple 账户后 `fileproviderd` 每秒重启约 18 次并占满大核。反汇编 `23G90` 的 `FileProviderDaemon`（`shouldDisconnectWithStartupError` `0x1d206f1e8` 与 `checkVolumeCapabilities` `0x1d20d78a0`）及 `FileProvider`（`_FPVolumeFPFSSupported` `0x1acb4a70c` 与 `_fpfs_fset_acl` `0x1acb177a0`），配合 `GenerationalStorage`、`APFS`（`_APFSVolumeRole` `0x243e99ac0`）和 K90 源码对照，得到三层边界。

1. **启动重试门控已在 K90 `v0.3.15` 全部满足**。`checkVolumeCapabilities` 要求的 `MNT_LOCAL`、非 `MNT_RDONLY`、`VOL_CAP_FMT_DOCUMENT_ID | VOL_CAP_FMT_WRITE_GENERATION_COUNT`（`0x00180000`）、`VOL_CAP_INT_CLONE | VOL_CAP_INT_RENAME_EXCL`（`0x00090000`）、`disk1s2` `"RoleValue" = 0x0040`、原生 XNU `fchmod_extended(-101, -101, -1, filesec)` `"com.apple.system.Security"` ACL 持久化以及 `APFS_IOC_SET_SYNCROOT`／`FSIOC_CAS_BSDFLAGS` 均已在 `apfs_vfsops_*.inc`、`apfs_wxattr.inc` 与 `AnnibaleBT.cpp` 实现，不存在 `iDroid` 用户态模拟层的 `ENODEV` 死循环。
2. **非占位 `VNOP_IOCTL` 保留三项既有实现并在 Tier 1 新增三项契约（内核 `13865b09`）**。保留既有的 `0x40104a7b`、`0xc0e84a70` 与 `0xc1104a71`（可清理状态与目录统计）；将 `apfs_vnop_ioctl` 从 `apfs_vnops_write.inc` 拆分为 `apfs_vnops_ioctl.inc`，新增 `0xc0104a5d`（`APFS_IOC_DOC_ID_TO_FILE_ID`）、`0x80046820`（`HFSIOC_TRANSFER_DOCUMENT_ID` 单事务原子转移 `doc_id` 与 `UF_TRACKED` 并递增两节点 `write_gen`）、`0x40084a73`（`APFS_IOC_GET_SYNC_ROOT` 含自身同步根查询）及 `wi_sync_docid`（清除 `UF_TRACKED` 时移除残留 `DOCUMENT_ID`）。
3. **四项 `SF_DATALESS` 占位接口严禁单独放开（归入 Tier 2 `S43`）**。`0x80104a39`（写入 `type = 0x80000001/2` `com.apple.decmpfs` 头并置位 `SF_DATALESS | UF_COMPRESSED`）及配套 `0x80044a7a`、`0x80204a4c`、`0xc0204a5f` 必须与 `apfs_lib.c` `cfile_header()` 占位头识别、各 `apfs_vnop_*` 主动调用 `vfs_materialize_{file,dir,reparent}`、`ATTR_CMNEXT_RECURSIVE_GENCOUNT` 以及用户态 `filecoordinationd`／`com.apple.bird`（当前位于 `mkjobs.py` `DENY` 表）整链联调；单独放开会在数据卷留下返回 `ENOTSUP` 的不可读占位节点。

## 4. 受真机遥测门控的待办候选项（Tier 2）

下表汇总不可在离线环境盲目默认开启、须经 K90 实机单变量测量的候选项及其在分领域待办中的归口编号。

| 待办归口 | 候选内容与上游参考 | 必须由 K90 真机完成的门控验证条件 |
| --- | --- | --- |
| [图形 `G60`](../backlog/graphics.md#1-渲染与资源契约) | Mesa `4a8bf17d`+`b6d490ea` A8XX FS 四波寄存器模型；`TurnipMetal` `9af80024` 可变模糊动态 mip 前导码预取核查与 `0069` 纹理批处理 | 捆绑双补丁防分箱空指针，单变量对比桌面／控制中心（`#104`）与 3D 游戏帧率及 SMMU 零缺页 |
| [图形 `G61`](../backlog/graphics.md#1-渲染与资源契约) | `iDroid#5626`（`3187ca77`）无硬件 DCP LUT 线性面板播放 HDR 视频的 EDR 余量与色调映射核查 | 在 K90 播放抖音／TikTok HDR 样本（`#100`、`#119`），核对 `EDRPotentialHeadroom` 与 SDR UI 亮度无压暗或色偏 |
| [图形 `G62`](../backlog/graphics.md#2-显示完成与性能) | `nx789j` `0f6906e` Command-Mode DPU `INTF_TEAR_AUTOREFRESH_CONFIG` 静置 `120 -> 60 -> 30 Hz` 分频降刷 | 实屏低亮度灰阶观察零闪烁（遵守 `AGENTS.md §5` 紧急停机红线），同供电条件对比亮屏静置净功率（`#54`） |
| [图形 `G30`](../backlog/graphics.md#2-显示完成与性能) | `nx789j` `f55c231` 默认 `gpu_recover=1` 与解除 `gGPUReported` 单向永久锁死的隔离边界评估 | 真机注入超时着色器触发连续恢复，验证跨客户端页表与 fence 零污染后再评估默认策略（`#103`、`#119`） |
| [多媒体 `M28`](../backlog/multimedia.md#1-当前验证) | `UniXNU/QcomIris` `3944d594`+`aff7b7f9` AV1 `OBU_TEMPORAL_DELIMITER` 顺序（已在 `videotoolbox_iris_codec.inc` 离线合入，且核实未下发 `HFI_PROP_UBWC_STRIDE_SCANLINE`） | 真机用 TikTok 与网页无内联序列头 AV1 及含 B 帧视频流核对首帧解码与连续播放（`#100`、`#119`、`M1`） |
| [多媒体 `M29`](../backlog/multimedia.md#1-当前验证) | `nx789j` `1b48504`、`1284b44`、`2361025` 扬声器 120 Hz 高通防破音、`40 ms` 自适应低延迟缓冲与免提仅底扬回声隔离 | 在 K90 双 TFA9866 上按 `AGENTS.md §5` 从低电平起实测失真、欠载计数与免提通话回声隔离（`#95`） |
| [系统 `S43`](../backlog/system.md#2-可选择的后续事项) | `SF_DATALESS` 四项 `fsctl` 与 XNU `vfs_materialize_*` 整链接入，及登录 Apple 账户后 `com.apple.bird` 裁剪遥测 | 真机登录态静置采集 `top`、`ENOTTY` 速率与 `com.apple.bird` XPC 连接失败频次，再决定整链启用（`#119`） |
| [系统 `S44`](../backlog/system.md#2-可选择的后续事项) | `nx789j` `426b3c3`、`8dddd2f` UFSHCI 4.0 多槽位读写公平性与 `outstanding_reqs != 0` 时禁止时钟缩放 | 真机后台大文件下载叠加前台 120 Hz 滑动，对比同步读尾延迟与吞吐（`#104`、`#119`） |
| [外设 `P36`](../backlog/platform.md#2-电源与尚未完成的硬件能力) | `QcomQshSensors` `c6d6e7a3`／`95e23587` ADSP GLINK 无锁回调与 400 Hz 相机陀螺仪；`nx789j` `5c477a2` 亮屏静置 `20 Hz` IMU 合并与退订 `mag_cal` | 真机核对相机扫码陀螺仪采样率（`#101`、`#114`），以及静置节流后拿起唤醒与横竖屏旋转延迟（`#54`） |
| [外设 `P3`／`P8`／`P13`／`P22`](../backlog/platform.md) | `Ath12kWifi` 恢复自取消保护与 AWDL ROC 退避；`QcomSdx70Baseband` `SMP2P_FATAL` 排空与 `QcomCs35l41Audio` 通话路由；`HakiOS` `5b1f065b` 电池剩余时间；`nx789j` 被动散热斜率与后台线程能效核隔离 | 分别在 K90 弱网／热点（`#112`、`#116`）、实卡在网通话（`#7`、`#91`、`#117`）、充放电设置页及无风扇被动散热基线（`#54`、`#119`）实测核验 |

## 5. 已具备能力及按架构与许可边界排除项（Tier 3）

| 排除类别 | 上游项目与具体改动 | 排除依据 |
| --- | --- | --- |
| K90 `v0.3.15` 已合入或具备更优原生实现 | Mesa `8511f446`、`5a9db0be`（已在 `0018`）、`e9532f4a`（已在 `0048`）；`nx789j` 进程级 `52/1` 时基特判、自建 `.metallib` `-fcikernel` 解析、13 GiB 窗口、IPsec 空指针防护、`mag_cal` 解码；`HakiOS` `5dcb7027` UFS `buf_map` | K90 已在全局导出 `24 MHz` 时基、委托原生 `_MTLLibrary` 解析 `TYPE=5` `RETR`/`ARGR`、提供完整 `3DES-CBC` IPsec 与 13 GiB 窗口；另核实 `nx789j` `HOST_AP_MODE`（`#112`）与 K90 同样为空桩 |
| 严禁叠加的冲突补丁 | Mesa `f6e1717e` + `791d6d0f`（`QCTDD10982019_double_pvtmem_size`） | K90 `rebase-26/0038` 已设 `fibers_per_sp = 128*2*32 = 8192`，与上游 `4096 * 2` 等效；若叠加 `791d6d0f` 会令每纤维私有内存翻倍至 16,384 份 |
| 异构硬件、转译层与 HFSX 垫片 | `nx789j` 主动风扇、2S 旁路充电、`RM692H5` 面板、`AW9620x` 肩键、HFSX `DIR_STATS` 垫片；`iDroid` A6xx Turnip、`metal2vulkan` 与 Linux `ikernel` `RWF_NOAPPEND` | K90 使用原生可写 APFS `darwin_var`、真 XNU 12377 内核、Gallium/AIR A830 直驱、被动散热与单电芯充电，路径完全不同 |
| 违反 `AGENTS.md §2, §6` 或许可证隔离红线 | `nx789j` 16,000 行 `GPL-3.0` `inject_store26.m`、`CLLocationManager`／`VoiceMemos`／`SBIconImageView`／`SBTelephonyManager` 方法交换；`iDroid` `9ea0a9e4` `FileProviderDaemon` 机器码补丁；`AppleAuthStore` 伪造媒体令牌与 Fake-IP；`HakiOS` `a9dbd6ae` `addAnimation:` 帧率篡改 | 违反单文件 1200 行上限、禁止表象绕过与伪造授权红线，或与主仓 MIT / APSL-2.0 许可证冲突 |
