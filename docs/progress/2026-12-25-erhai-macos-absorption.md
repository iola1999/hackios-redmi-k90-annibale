# 一加平板 2 Pro macOS 参考项吸收与验证进展（2026-12-25）

本文记录[一加平板 2 Pro macOS 移植参考对照](../analysis/2026-12-24-erhai-macos-reference.md)中候选项的逐项吸收结果。候选来源、对方提交与评估依据只在分析文档展开，本文登记状态、落点和验证范围。

## 1. 状态说明

- `✅ 真机通过`：改动已进入工作树，宿主测试与审阅通过，并在真机专项探针或运行态取得实测通过读数。
- `✅ 已有等价实现`：K90 现有代码已具备等价能力，无需改动。
- `⚠️ 仅宿主验证/待专项真机`：宿主测试和审阅通过，尚未在真机触发专项场景（或部分验证发现剩余卡点）。
- `❌ 跳过`：附具体卡点与根因。

## 2. 分工

| 成员 | 范围 |
|---|---|
| mesa-ir3 | Mesa `ir3` 补丁 `0012`～`0019`、A830 退化三角形规避 |
| gpu-core | `adreno8`／`AnnibaleGPU` 的 512 GiB VA、单一所有权、单任务挂起恢复、`A830Governor` |
| xnu-perf | ARM64 微架构、共享库读盘重试、调度器、休眠诊断、SMC、UFS 核查 |
| wireless-bt | 蓝牙 HCI 垫片、Wi-Fi AWDL 聚合帧与一致性 DMA |
| video-iris | Iris 多路预算、码流兼容、非对齐零拷贝 |
| verifier | `MTLCompilerService` 可行性、协议契约核对脚本、各路改动审阅 |
| device | 集成构建、打包与真机验证 |

## 3. 候选项状态

| 编号 | 候选项 | 负责 | 状态 | 落点与验证范围 |
|---|---|---|---|---|
| A1 | `ir3` 补丁 `0012`～`0019` | mesa-ir3 | ✅ 真机通过 | 吸收 `0041`～`0047` 及 Gallium 线性导入 `0049`（Turnip 3D store ❌ 跳过）；`gpu_erhai_probe` 真机全通过，详见 §4.3、§9 |
| A2 | A830 32768 退化三角形规避 | mesa-ir3 | ✅ 真机通过 | 新增 `0048-a830-degenerate-prims-quirk.patch`；真机 35000 退化三角形 + `17x5` 线性 `IOSurface` 渲染通过，详见 §4.3、§9 |
| B1 | GPU 512 GiB 每任务虚拟地址空间 | gpu-core | ✅ 真机通过（60 GiB 共享 VA） | 共享 BO VA 扩至 60 GiB 且不跨 4 GiB，真机 8 块 592 MiB 零跨越；512 GiB 独立分区与 L2 回收 ❌ 跳过，详见 §4.3、§10 |
| B2 | BO 单一所有权与按 `IOSurface` 写后读排序 | gpu-core | ✅ 真机通过（多槽与写后读） | 真机跨队列 `IOSurface` 写后读与 48 轮快速释放零故障；替换 MSM GEM 核心对象模型 ❌ 跳过，详见 §4.3、§10 |
| B3 | 单任务 10 秒挂起与 7 ms 隔离重放 | gpu-core | ⚠️ 部分真机验证 | 真机证实 10 s 超时归因（10091–11149 ms）与 GMU 复位至 `gbif qsb`，但 GMU 恢复后 `backboardd` 未恢复提交，详见 §4.3、§10 |
| B4 | `A830Governor` 周期无关调频 | gpu-core | ⚠️ 真机对照完成（维持默认 0） | 已接 `frameInfoFlushed`；桌面滑屏 `0` 档 110.1 fps（`over_50ms=0`）优于 `1` 档 98.6 fps（`over_50ms=2`），维持默认 0，详见 §4.3、§10 |
| C1 | ARM64 微架构（SSBS、Inner Shareable、`FEAT_*`） | xnu-perf | ✅ 真机通过 | 补丁 `99`、`43`、`100`；`xnu-perf-probe` 实测 `el0_ssbs=1`、2M 先写后读 3.22 ms vs 关闭 7.44 ms、AES 944.2 MB/s、SHA256 1359.9 MB/s，详见 §4.3 |
| C2 | 共享库读盘中断重试 | xnu-perf | ❌ 跳过 | 对方修复的邻页读取路径在 K90 不存在，详见 §6.1 |
| C3 | 看门狗卡死核采样与 panic 调用栈落盘 | xnu-perf | ⚠️ 仅宿主验证/待专项真机 | `annibale_panic_trace.h`、`annibale_stuck_cpu.h` 等；真机无异常触发，故障注入待专项测，详见 §4、§6.1 |
| C4 | 音频实时 work interval 与审计令牌查 persona | xnu-perf | ✅ 真机通过 | 补丁 `101`～`105`；`xnu-perf-probe` 实测 `CREATE2`/`START`/`UPDATE`/`FINISH`（`inst_id=71259`）、`wi_id=0` 返 `EINVAL`、`persona` op 10 对照与负测全部通过，详见 §4.3 |
| C5 | clutch 调度器修复与核簇放置 | xnu-perf | ⚠️ 仅宿主验证/待专项真机 | clutch 修复已吸收并随集成内核运行；AMP 核簇放置 ❌ 跳过，详见 §4、§6.1 |
| C6 | LLCC／SMEM／BCM 休眠诊断与 `s2idle` 骨架 | xnu-perf | ✅ 真机通过（诊断部分） | 真机 `subsystem_sleep` `+asleep` 实时叠加、`rpmh_sleep_tcs` 与 `ddr_stats` 均正常；`s2idle` 骨架 ❌ 跳过，详见 §4.3 |
| C7 | `AnnibaleSMC` 枚举终止核查 | xnu-perf | ✅ 已有等价实现 | 无改动，提交 `3c7f1352` 已修复并经真机验证，详见 §6.1 |
| C8 | `mach_absolute_time` EL0 快速路径 | xnu-perf | ✅ 真机通过 | 升级补丁 `80`，新增 `109`、`110`；`xnu-perf-probe` 实测 `timebase=125/3`、`abs_1M=83.7 ns/call`、`cont_1M=92.2 ns/call` 且严格单调，详见 §4.3 |
| C9 | UFS per-bank SMMU ASID 检查与 `UHES`／`UHXS` 恢复 | xnu-perf | ✅ 真机通过（监控部分） | `xnu-perf-probe` 实测 `F_NOCACHE` 读写 + 120 ms AH8 后 `hw_enter=2011->2012`、`hw_exit=2010->2012`、`ah8_err=0`；SMMU ASID ❌ 不适用，详见 §4.3 |
| D1 | 蓝牙 HCI 垫片（LE 特性裁剪、512 B MTU、SCO） | wireless-bt | ✅ 真机通过（LE 掩码） | 真机 `le_mask_edits=1 ready=1 bad_h4=0`；SCO 重写 ⚠️ 待通话实测；WBS、512 B MTU、BT 5.0 扩展广播 ❌ 跳过，详见 §4.3、§7.1 |
| D2 | Wi-Fi AWDL 聚合帧与一致性 DMA | wireless-bt | ✅ 真机通过（AWDL 唤醒） | 真机 `en0` 连通正常，无服务时 `awdl0` 出包 `Oerrs=4`、0 次离信道 ROC；聚合帧、一致性 DMA、校验和卸载、WPA3-SAE ❌ 跳过／不适用，详见 §4.3、§7.2 |
| E1 | Iris 多路预算、码流兼容与非对齐零拷贝 | video-iris | ✅ 真机通过 | 轮次 C `video_iris_e1_probe` 全项通过（含 H.264 POC1、HEVC 10-bit、854x480 `'420f'`、VP9 alt-ref 与 `no_output`、AV1 12/12、4:2:2 拒收、16 路解码、6 路 VP9、15x1080p60 OPP、3 路并发编码）；物理页零拷贝、HEIC 网格、全局硬编注册 ❌ 跳过，详见 §4.3、§8 |
| F1 | `MTLCompilerService` 进程外编译插件 | verifier | ❌ 跳过 | 契约核查成立，接入受 Gallium 后端限制，详见 §5.1 |
| F2 | Metal 协议契约核对脚本 | verifier | ✅ 已吸收并通过（宿主契约脚本） | 新增 `hackios-xnu-userland/tools/tests/test-metal-driver-contract.py`，已随集成构建通过，详见 §4、§5.2 |

## 4. 构建与真机验证

device 成员在全部 5 路审阅放行后完成全量集成编译、打包与真机运行态验收（看板 #42、#43），当前未执行提交。

### 4.1 集成构建与离线校验

- **内核**：将更新的 7 份补丁与新增 `99`–`110` 同步应用至 `xnu-src/xnu-12377.121.6`，执行 `xnu26/build-macos.sh` 零报错编译链接完成，登记为 `12377-erhai-absorb1`（`hackios-xnu-kernel/out/xnu12377-erhai-absorb1.bin`，22,605,776 字节，sha256 前缀 `aafb21cd8515f549`）。
- **Mesa 与 AIR**：将 `rebase-26/0041`–`0049`（`--fuzz=0`）应用至 `mesa-arm64e/mesa-26.2.5`，编译产出 `libannibaleair.dylib`（14,507,104 字节，sha256 前缀 `12a69fcbbbad2b85`）。
- **用户态与打包**：`userland/build.sh` 与 `BT_FW=1 python3 tools/k90auto/package.py` 产出 `root.apfs`（37,126,144 字节，`root_sha256: 496a98d9b13ae377`）。
- **契约与参数检查**：`test-metal-driver-contract.py` 对新编出的 `AnnibaleMetal` 退出码为 0（15 类 / 1403 协议方法 / 6 dylib / 263 外部符号 0 缺失）；`test-annibale-boot-args.py` 通过；已运行 `python3 tools/bootargs.py` 将 `adreno8_governor` 同步写入[启动参数说明](../analysis/boot-args.md)并通过 `python3 tools/bootargs.py --check`。

### 4.2 真机运行态验收（`12377-erhai-absorb1`）

设备在线处于 `xnuloader`（`slot-retry-count:a: 7`），刷入 `12377-erhai-absorb1` 与 `root.apfs` 后留机在 iOS 运行态，实测读数如下：

- **稳定性与零错误**：1.84 MB 实时内核日志中 `submissions closed`、`AnnibaleGPU client refused`、`SMMU fault`、`PANIC_BT`、`annibale-stuck`、`No system apps remain` 均为 0 次。核心进程无重启循环（`SpringBoard` pid 30、`backboardd` pid 39、`bluetoothd` pid 47、`cameracaptured` pid 148、`videocodecd` pid 274）。
- **C1 ARM64 微架构**：`hw.optional.arm.FEAT_AES=1`、`FEAT_PMULL=1`、`FEAT_SHA1=1`、`FEAT_SHA256=1`，Inner Shareable 与 SSBS 正常运行。
- **C6 休眠诊断**：`kern.annibale.rpmh_sleep_tcs`、`kern.annibale.soc_sleep`、`kern.annibale.ddr_stats` 均可正常读取。
- **C9 UFS Auto-Hibern8 监控**：`kern.annibale.ufs_native_hibern8` 报 `ahit=0xc32 hw_enter=116 hw_exit=116 ah8_err=0`。
- **D1 蓝牙与 D2 Wi-Fi**：WCN7850 固件加载并交 `bluetoothd`，`kern.annibale.btstat` 报 `ready=1 bad_h4=0 last_opcode=0x200c last_status=0 le_mask_edits=1 sco_rewrites=0`（LE 事件掩码 bit 40 裁剪已在真机生效）；`en0` `status: active`，IPv4／IPv6 正常连通。
- **B1～B4 GPU 与 A1～A2 Mesa**：`kern.annibale.adreno8_governor=0` 可读；120 Hz 合成正常（`adreno8` 5.2 s 内 687 次页表发布、5.0 s 内 369 次外部缓冲解映射，0 SMMU fault），界面渲染清晰无异常。
- **待后续专项实测场景**：HFP 通话 SCO 重写（`sco_rewrites=0`）、VP9／AV1 实片硬解、`adreno8_governor=1` 调频对比与显示侧接入、GPU 10 秒挂起恢复实测、AirDrop 开关前后 `awdl0` 离信道行为。大体积原始串口流与临时暂存镜像已清理。

### 4.3 真机专项探针实测（轮次 A、B、C，看板 #55、#59、#70、#73、#83）

在完成 `12377-erhai-absorb1` 基础运行态验收后，补齐 B4 显示侧接入（`MiniIOSurface.h`、`AnnibaleGPUSubmit.inc`、`MiniIOMobileFramebuffer.cpp`、`MiniFramebufferFrameInfo.inc`）与三份真机 `arm64e` 探针，依次执行轮次 A（`12377-erhai-absorb2`、`adreno8_governor=0`）、轮次 B（`adreno8_governor=1 gpu_recover=1`）与轮次 C（`12377-erhai-absorb3`、`adreno8_governor=0`）。

- **`xnu-perf-probe`（C1／C4／C6／C8／C9，真机 `SUMMARY: ALL PASS`，退出码 0）**：
  - C1：`FEAT_AES=1`、`FEAT_PMULL=1`、`FEAT_SHA1=1`、`FEAT_SHA256=1`、`FEAT_SSBS=1`、`el0_ssbs=1`；200 万次先写后读微基准默认开启 SSBS 为 `3.22`～`3.91 ms`，临时关闭 SSBS 为 `7.44`～`18.17 ms`；16 MiB AES-128-CBC 吞吐 `944.2`～`995.1 MB/s`，`CC_SHA256` 吞吐 `1359.9`～`1520.7 MB/s`。
  - C4：探针初版未切入实时线程触发 `EINVAL`，按 XNU `osfmk/kern/work_interval.c` 要求切入 `THREAD_TIME_CONSTRAINT_POLICY` 后复测通过：`wi` op 6/7/8 全部返回 0（`inst_id=71259`）、`wi_id=0` 返 `EINVAL(22)`；`persona` op 10 返回 0 且与 op 6 一致（`id=200 type=6`），无效 token 返 `ESRCH(3)`。
  - C8：`timebase=125/3`，100 万次 `mach_absolute_time` 均耗 `74.7`～`83.7 ns/call`，`mach_continuous_time` 均耗 `92.2`～`96.4 ns/call`，严格单调且 `cont>=abs`。
  - C9：64 KiB `F_NOCACHE` 读写并休眠 120 ms 后 `hw_enter=2011->2012`、`hw_exit=2010->2012`、`ah8_err=0`。
  - C6：`subsystem_sleep` 实时 `+asleep` 叠加与 `rpmh_sleep_tcs`、`ddr_stats` 均实测正常。
- **`gpu_erhai_probe` 默认模式（A1／A2／0049／B1／B2，真机 7/7 全部通过，耗时 94 ms）**：
  - 探针先后修复两处工具问题后复测全通：`build-gpu-erhai-probe.py` 修正 `MTLB` 头 `funcs_len`（不含 4 字节计数并补 `UUID`+`ENDT`）并通过 macOS `Metal.framework` 自检；开启 `-fobjc-arc` 修复 MRC 下 `B2_deferred_release` 末尾等待已释放对象的问题。
  - 实测项全部通过：`A1_phi64_ubo`（32 线程 64 位循环指针 phi + 1536 B UBO + 早退 `(jp)`）、`A1_fiber_id`（37 线程非对齐 `getfiberid` + shuffle）、`A1_bad_compile`（无效指令返回 `nil` 不 `abort`）、`A2_dgen_0049`（35000 退化三角形 + `17x5` 非 4 行对齐线性 `IOSurface` 渲染）、`A1_samgq_B2_raw`（compute `samgq` + 跨队列 `IOSurface` 写后读）、`B1_va_4g`（8 块共 592 MiB 大 BO 位于 `[0x152a35000, 0x1cb4a6000)` 零跨 4 GiB）、`B2_deferred_release`（48 轮快速提交并立即释放零故障）。
- **`video_iris_e1_probe`（E1，轮次 C 全项真机通过，`summary passed=9 failed=0`，退出码 0，耗时 1980 ms）**：
  - 首轮与轮次 A 先后定位并修复三处真机问题（看板 #65、#67、#71、#72）：用户态在注册 `'vp09'` 前经 `dlsym` 调用 `VTRegisterSupplementalVideoDecoderIfAvailable('vp09')` 解锁 23G90 门控；内核修正 `HFI_PICTURE_NOSHOW=0x40`、补齐 VP9／AV1 开会话静态属性与 `HFI_BUFFER_PARTIAL`；针对多帧 AV1 Temporal Unit 中隐藏子帧先回 `NOSHOW` 导致提前回收令牌的问题，改用显式输入标志 `IRIS_FRAME_EXPECT_NO_OUTPUT = 0x40u`，编译打包为 `12377-erhai-absorb3`（sha256 前缀 `6ed98b871899e2da`）与 `root.apfs`（`root_sha256` 前缀 `4799cef6670743a9`）。
  - 轮次 C 全部子项真机通过：`av1_main`（`hw=1 frames=12/12 errors=0 dim=640x360 bpr=640 hash=7367ad72146bc427`）、`vp9_altref`（18/18 零错、`hash=828fd23882f26cc4`）、`vp9_no_output`（2/2 `dropped=1 empty=1` 零错）、`h264_poc1`（12/12）、`hevc_10bit`（12/12 P010）、`h264_854x480_full`（12/12 `'420f'` `bpr=896`）、`h264_422_reject`（返 `-12910` 零硬件打开）、`iris_info`（`mask=0x1e`）、`multi_decode_16`（16 路第 17 路 `EBUSY`）、`vp9_limit_6`（6 路第 7 路 `EBUSY`）、`mbps_budget_opp`（15 路 1080p60 第 16 路 `EBUSY`）、`vt_multi_encode`（3 路并发 6/6/6 帧零错）。
  - 轮次 C 全程 0 SMMU fault、0 GPU 停转、0 核心进程重启循环（`SpringBoard` pid 30、`backboardd` pid 39、`bluetoothd` pid 47、`cameracaptured` pid 135、`videocodecd` pid 265）；原始串口流、暂存镜像与设备端临时探针目录已清理，设备健康留在 iOS 26 桌面（120/120 FPS，P95 4.2 ms）。
- **B4 `adreno8_governor` 桌面滑屏对照（`ui-fps.py --scenes desktop --swipe-rounds 3`）**：
  - `adreno8_governor=0`：`moving=110.1 fps`（`one_beat=93.4%`，`p50=8.33 ms`，`p95=16.67 ms`，`over_50ms=0`），`post_release=112.1 fps`，`touch_anim=110.9 fps`，`touch_to_latch_p50=14.34 ms`。
  - `adreno8_governor=1`：`moving=98.6 fps`（`one_beat=92.8%`，`p50=8.33 ms`，`p95=16.67 ms`，`p99=75.0 ms`，`over_50ms=2`，长帧主因 `P_ms=99.0/74.7 ms` 准备阶段），`post_release=95.8 fps`，`touch_anim=98.5 fps`，`touch_to_latch_p50=16.36 ms`。结论：维持 `adreno8_governor=0` 默认不变。
- **B3 `--hang-test` 挂起隔离实测与当前阻塞**：
  - 轮次 B 实测证实 10 秒超时收敛与按进程归因：strike 2 触发耗时 `10091–11149 ms`，内核记录 `pid 347: the GPU stood in its submission at a recovery; 2 in all` 并进入 GMU 复位重装至 `gbif qsb`。但 GMU 恢复未能让 `backboardd` 恢复提交，随即按安全规范经 `recover-loader.py` 退回。
  - 看板 #78 的静态分析发现，`adreno8_step_gmu_start()` 写入 `GPU_GBIF_QSB_SIDE0` 时处于死循环的着色器仍在通电 GX 上访问 GBIF。
    - `adreno8_gmu_reset_for_recovery()`（`adreno8_gmu.c:710-732`）仅置 `GMU_CM3_SYSRESET = 1`，缺少 `RBBM_GBIF_HALT`、`GBIF_HALT`、GMU 下电前导（`FALNEXT`/`KEEPALIVE`/TCS 空闲/`AHB_FENCE`）、`GX_GDSCR` 掉电复位以及 RSCC 的休眠和唤醒步骤（配套需在 HWSCHED `gpu_register_config()` 清除 `GEN8_RBBM_GBIF_HALT`）。
    - `context_wait_slot()` 与 `adreno8_context_reset_for_recovery()` 对同一超时提交重复记次（解释首次恢复即报 `2 in all`）。
    - `adreno8_return_quiesce()` 同样未停 GBIF／GX，在 GX 持续 DMA 时执行 `oem stop` 接 `reboot-fastboot` 存在总线挂死风险。
  - 轮次 B 退回阶段 `oem reboot-fastboot` 后设备一度未重新枚举，用户手动重启复位后已恢复上线并完成轮次 C。
- **D1／D2 真机专项**：D1 `le_mask_edits=1`、`bad_h4=0`、`ready=1`（HFP SCO 需真机通话交互）；D2 无服务时 `awdl0` 出包 `Oerrs=4`、0 次离信道 ROC。

## 5. 已有结论的候选

### 5.1 F1 `MTLCompilerService` 进程外编译插件

验证官在 23G90 共享缓存上做静态核查，结论为跳过接入。以下契约核查结果成立：

- `Metal.framework` 存在 `-[MTLCompiler initWithTargetData:cacheUUID:pluginPath:device:compilerFlags:]`，地址 `0x1861226b8`。
- `MTLCompilerService.xpc` 接受 `llvmVersion` 为 `32023` 或 `32024`，`AGXG18PFamilyDevice` 实测返回 `32023`，与 TurnipMetal 一致。
- `MTLCompiler` 按名 `dlsym` 四个符号：`MTLCompilerCreate`、`MTLCompilerDelete`、`MTLCompilerBuildRequestWithSerializedBitcode`、`MTLCompilerReleaseReply`，与 TurnipMetal `plugin.cpp` 一致。
- `pluginPath` 必须以 `/System/Library/Extensions/` 或 `/System/Library/PrivateFrameworks/` 开头并包含 `.framework` 或 `.bundle`，否则 `abort()`。K90 `init_mount.inc` 已把 `AnnibaleMetal.bundle` 绑定挂载到 `/System/Library/Extensions/AnnibaleMetal.bundle`，路径符合要求。
- 内核 MiniAMFI 对系统卷外的 ad-hoc 签名库授予平台二进制标记，信任缓存无需修改。`xpcproxy` 拉起 `com.apple.MTLCompilerService` 的临时目录初始化仍需真机单点验证。

跳过原因：`AnnibaleMetal` 后端是 Gallium `freedreno`，`air_metal.c` 在进程内把 `nir_shader*` 交给 `pipe_context`，结合渲染状态动态生成 `ir3_shader_variant`。该路径无法输出独立机器码的 `MTLFunctionVariant`。`[[stitchable]]` 反射（G41）已由 `air_function_reflection.c` 在进程内解决。后端迁出 Gallium 或明确立项进程外编译时再启用。

### 5.2 F2 Metal 协议契约核对脚本

新增 `hackios-xnu-userland/tools/tests/test-metal-driver-contract.py`（647 行，仅用 Python 标准库），读取 23G90 split `dyld_shared_cache_arm64e` 中的 `Metal`、`MetalTools`、`AGXMetalG18P`、`IOGPU` 与已链接的 `userland/obj/AnnibaleMetal`。宿主运行退出码为 0：

- 覆盖 15 个 `AnnibaleMetal*` 类共 1403 项协议方法。
- 6 个链接 dylib 的 263 个外部导入符号在 23G90 导出表中全部存在。
- 基线记录 78 项未实现必需方法和 4 项已知 ABI 编码差异。`--strict-required` 与 `--strict-encodings` 按预期返回 1。
- 缺少缓存时输出 `SKIP` 并返回 0。

该脚本只做静态核对，不涉及设备，状态为仅宿主验证。

## 6. xnu-perf 结果（C1～C9）

### 6.1 逐项结果

以下内容来自 xnu-perf 的回报，宿主测试均在 `hackios-xnu-kernel/tools/tests/` 下运行。验证官已审阅放行（看板 #17），并独立重跑 12 项宿主测试，结果均为成功。

| 编号 | 改动与依据 |
|---|---|
| C1 | `99-osfmk%arm64%status.c.patch` 在存在 `FEAT_SSBS` 时为 EL0 默认开启 `PSR64_SSBS_64`，EL1 不变。`43-osfmk%arm64%proc_reg.h.patch` 增加 `TCR_SH0_INNER`、`TCR_SH1_INNER`。`100-osfmk%arm%commpage%commpage.c.patch` 从 `ID_AA64ISAR0_EL1` 报告 `FEAT_AES`、`PMULL`、`SHA1`、`SHA256`。测试 `test-arm64-microarch.py` 成功 |
| C2 | 跳过。上游 `vm_shared_region_pager.c` 已处理 `VM_FAULT_RETRY` 等返回值。对方补丁修复的是 4 KiB 内核拼装 16 KiB slide 页的邻页读取辅助函数，K90 运行 iOS 26 的 4 KiB v3 slide 页，没有该路径 |
| C3 | 新增 `annibale_panic_trace.h`、`annibale_stuck_cpu.h`。`loader_return.c` 在写入早期 UFS 检查点前采集最多 8 帧返回地址。`psci_smp.c` 记录每核 idle／IRQ 时间戳，在 `DebuggerXCallEnter` 超时及停核超时时输出 `annibale-stuck:` 诊断。测试 `test-xnu-perf-diag.py`、`test-psci-idle.py` 成功 |
| C4 | 新增补丁 `101`～`103` 与更新 `14`、`58`、`59`，补齐 `work_interval_id==0` 拒绝、创建者任务身份校验和 `machine_work_interval_ctl` 挂接。新增补丁 `104`、`105` 提供 `PERSONA_OP_PIDINFO_AUDIT_TOKEN = 10`。测试 `test-xnu-perf-diag.py` 成功 |
| C5 | 新增 `sched_clutch_interactivity.h` 与补丁 `106`～`108`，更新 `58`，修复 `blocked==0` 除零、`uint8_t` 周期回绕、非运行移除时 pending 时间戳重置，并为渲染服务与合成器线程组标记关键交互。测试 `test-sched-clutch-interactivity.py` 成功。后台与实用工具核簇放置跳过：K90 为单簇 `MAX_CPU_CLUSTERS=1`，大核由 `annibale_cpufreq_park.inc` 动态停用，双簇布局由[核簇调度设计](../plan/2026-12-20-cpu-cluster-scheduling-design.md)独立管理 |
| C6 | K90 已有 `annibale_llcc.c`（含 `ISLAND1` SCID 12）、`annibale_apss_sleep_stats.inc`、`annibale_ddr.c` 与 `annibale_rpmh_sleep.inc`。本轮在 `annibale_apss_sleep_stats.inc` 增加在睡子系统实时时长叠加与可选 SMEM 项，在 `annibale_ddr.c` 新增只读 `kern.annibale.rpmh_sleep_tcs`，回读 APPS DRV2 SLEEP／WAKE TCS 供[息屏待机 §10.14](../analysis/2026-12-23-soc-sleep-standby.md)排查。`s2idle` 骨架跳过：需要改写 `IOPMrootDomain`、`IOCPU` 与全部驱动挂起契约，且当前受阻于 §10.14 与 `xnuloader` core-0 协调 |
| C7 | 无改动。提交 `3c7f1352` 已修复 `kSMCGetKeyFromIndex` 返回 `0xB8` 与 `#KEY` 返回 0。复跑 `test-annibale-smc.py` 成功 |
| C8 | `80-osfmk%arm64%locore.s.patch` 原有 24 MHz 5/4 快速路径，与 S19 不冲突。本轮补齐四处缺口：普通系统调用与缺页路径的压栈和 `ESR_EL1` 读取、`kdebug_enable` 与 `timebase_validation` 检查、`-4` 缺少 `dmb ishld`、`-3` 误读 `mach_absolutetime_asleep`。新增 `arm64_timebase_fasttrap_policy.h` 与补丁 `109`、`110`。测试 `test-el0-timebase-fasttrap.py` 成功 |
| C9 | `UHES`／`UHXS` 监控：运行时 Auto-Hibern8 生效且无手工 UIC 时开启中断，ISR 计数 `hc_ah8_errors` 并关闭 `AHIT` 降级回活跃链路，不复位 `HCE`。测试 `test-ufs-handback.py`、`test-annibale-ufshc-power.py`、`test-ufshc-async-errors.py` 成功。SMMU ASID 检查跳过：`annibale_ufshc.c` 不分配也不编程 `apps_smmu` 上下文 bank，复用 UEFI 的 UFS SMMU 映射 |

### 6.2 汇总与集成提示

- `xnu26/patches/series` 共 112 个补丁，新增 `99`～`110`、更新 7 个，对上游 `ac9718fb1af6` 的 `git apply` 验证通过。
- 12 项宿主测试成功，名单见 xnu-perf 回报（看板 #16）。
- `xnu26/build-macos.sh` 只同步 `xnu/files/`，集成编译前需把新增和更新的补丁应用到 `xnu-src/xnu-12377.121.6`，由 device 成员执行。

## 7. wireless-bt 结果（D1～D2）

以下内容来自 wireless-bt 的回报（看板 #19、#21），改动位于 `hackios-xnu-kernel`。验证官已审阅放行（看板 #22），独立重跑 11 项宿主测试全部成功，无需修改 `xnu26/files` 清单或启动参数。

### 7.1 D1 蓝牙 HCI 垫片

- **已吸收（仅宿主验证）**：新增 `xnu/files/bsd/dev/annibale/annibale_bt_hci_adapt.inc`（245 行），由 `annibale_bt_ios.c`（1169 行）引入，经 `bt_ring_lock` 保护，收发前复制到栈缓冲不直接写 Skywalk buflet。
- **LE 事件掩码 bit 40 裁剪**：控制器未报告 PAwR（LE features 43/44）时清 bit 40 并补 bit 9。依据 `p6-ref2` 日志中 `bluetoothd` 实发掩码 `7f fa 86 3f ff f3 0b 00` 置位了 bit 40，而 Linux 7.0.14 `hci_sync.c` 不设该位。真机待验 BLE HID 与 GATT 连接。
- **HFP／SCO 语音链路改写**：控制器 `Read_Local_Supported_Commands` octet 29 bit 3/4 置位时，把 `0x0428`/`0x0429`（`Voice_Setting` 为 `0x0060` 或透明空口）改写为 `0x043d`/`0x043e` 走 HCI 数据通路，返回的 Command Status 按待决计数改回原 opcode，`btstat` 新增 `le_mask_edits` 与 `sco_rewrites`。依据 23G90 `bluetoothd` 命令表无 `0x043d`/`0x043e`。真机待验通话。
- **已有等价实现**：Erroneous Data Reporting 本地应答与 `0x1002` octet 18 置位、全 MTU ACL 透传与 128 KiB 接收环、帧间未知 H4 字节丢弃并计 `bad_h4`。
- **跳过项与原因**：mSBC／WBS（`0xfdd0 07 04`）缺少 iOS 实发 opcode 核实且 WCN7850 在 HCI 通路上的片内 mSBC 未验证；RX 超长 ACL 头重同步与既有设计文档保留 65535 B 分帧的约定冲突；随机地址类型剥离在 `held.log` 中 `0x2005` 先于 `0x200b` 发出；LE 就绪事件合成为 macOS `bluetoothd` 特有等待；512 B MTU 在对方仅用于 ATT 回放测试，K90 不改 ATT 内容；BT 5.0 扩展广播需把 iOS 厂商广播（`0xfd3c`–`0xfd3f`）与 Legacy 扫描整体翻译成扩展命令，需真机迭代。LE ACL `PB=0b10` 归一列为候选，当前缺少 iOS 发送侧 ACL 头实测数据。
- **宿主测试**：`test-bt-hci-adapt.py`、扩展后的 `test-bt-hci-event.py` 及 8 项既有 `test-bt-*.py` 回归全部成功（ASan+UBSan）。

### 7.2 D2 Wi-Fi AWDL 与数据面

- **已吸收（仅宿主验证）**：`annibale_sta.c` 中 `annibale_sta_awdl_wake()` 入口先判 `AnnibaleAWDLRequested()`（释放 `net_tx_lock` 后取 `sta_lock`），AirDrop 未注册服务时 `awdl0` 出包不再触发 56 ms 离信道 ROC（对应对方 `d39895bb` 同类问题）。`test-annibale-awdl-wake.py` 与 `test-annibale-awdl-queue.py` 均成功，真机待验 AirDrop 开关前后 `awdl0` 行为。
- **已有等价实现**：`lx_awdl.c` 仅在非本信道 ROC 窗口开 MO 过滤并拒绝本信道监听（等价 `6c2cdadd`）；默认 `wifi_lpi=3`，ring 线程中断驱动、sta 线程 `lck_mtx_sleep`（等价 `d98f342d`/`f5787f23`）。
- **不适用与跳过项**：`c9a186e1`/`a808791d` 修复的是对方自研 DP 读取子帧 `mpdu_start` 的缺陷，K90 使用上游 `ath12k`（Linux 7.0.14 `wifi7/dp_rx.c`），单播 peer 取自 REO、`is_mcbc` 取自 `msdu_end`，不受影响。一致性 DMA 需同时改 `mhi_pcie_fw.c` 映射类型、SMMU 属性与 PARF no-snoop，设备离线无法验证，跳过并先测吞吐基线。RX 校验和卸载需跨 `lx_80211.c`、`annibale_lx.c`、`annibale_net.c` 传递 `ip_summed` 并处理分片，本轮跳过。WPA3-SAE 与 PMF（P28）需要整套 ECC 实现且 P28 根因未定，跳过并先采集故障接入点安全配置。

## 8. video-iris 结果（E1）

以下内容来自 video-iris 的回报（看板 #25、#26、#28），改动覆盖 `hackios-xnu-kernel` 与 `hackios-xnu-userland`。验证官在审阅中指出 AV1 `intern_partial` 与 `intern_dpb` 原地扩容存在 IOVA 重叠隐患（看板 #27），修复后已审阅放行（看板 #30），并独立重跑全部 11 项宿主测试成功，无需修改 `xnu26/patches/`、`compile_targets.py` 或启动参数。

### 8.1 已吸收（仅宿主验证）

- **16 路并发与 7 档 OPP 调频**：`annibale_iris_private.h` 将 `IRIS_MAX_SESSIONS` 由 4 扩至 16、`IRIS_SMMU_MAX_TABLES` 由 256 扩至 1024，16 槽 IOVA 不重叠分布于 `[0x25800000, 0xe0000000)` 且保持 0..3 槽原地址。新增 `annibale_iris_budget.inc`（215 行）维护统一能力表与宏块预算（`MBPF=278528`、`MBPS=7776000`、VP9 限 36864 MB 且至多 6 路），超限返回 `EBUSY` 映射 `-12913` 回退软解。新增 `annibale_iris_opp.inc`（162 行）提供 SM8750 7 档 OPP（240..630 MHz）在线改频，升频先升压后升频、降频先降频后降压，休眠前复位回基频。
- **码流兼容与 VP9／AV1**：`annibale_iris.h` 新增 `IRIS_CODEC_VP9`、`IRIS_CODEC_AV1` 与 `IRIS_FRAME_NO_OUTPUT`，保持 v1 结构体 ABI 不变。新增内核 `annibale_iris_codecs.inc`（240 行）补齐 4-pipe 内部缓冲（含 AV1 `HFI_BUFFER_PARTIAL`）及 `HFI_PROP_NO_OUTPUT`／`HFI_PICTURE_NOSHOW` 令牌回收。用户态新增 `videotoolbox_iris_codec.inc`（971 行），接入 `videotoolbox_iris.c`（1126 行）：注册 `'vp09'` 与 `'av01'`，`avcC`／`hvcC` 传递全部参数集，支持 H.264 POC type 1、HEVC 默认显示窗口与放宽时域元数据、`SAR=0`、全范围 `'420f'`／`'xf20'`，建会话前拒收 4:2:2、4:4:4、RExt、High10 返回 `-12910` 且不打开设备。
- **多编码并发与对齐整平面传输**：单客户端支持多路并发编码，受 16 槽与宏块预算统一约束。`videotoolbox_iris.c` 发布 VPU 对齐 `IOSurface` 属性覆盖 854x480、640x480、1600x900 等非对齐尺寸，`videotoolbox_avc.mm`（433 行）声明 `BytesPerRowAlignment=128` 与 `PlaneAlignment=4096`，内核步幅匹配时走整平面单次 `copyout`／`copyin`。
- **宿主测试**：11 项全部成功，含内核 9 项（新增 `test-iris-erhai-absorb.py` 及 8 项既有 Iris 测试）与用户态 2 项（`test-video-decode-test.py`、`test-video-player-test.py`）。

### 8.2 跳过项与根因

- **内核侧直连 `IOSurface` SMMU 物理页零拷贝**：`/dev/annibale-iris` 通过 BSD `cdevsw` ioctl 接收用户态平面地址，改动需涉及 `MiniIOSurface` 与 ioctl ABI 重设计，超出本轮边界；当前以对齐 `IOSurface` 属性加内核整平面单次拷贝替代逐行拷贝。
- **HEIC 网格分块硬解**：对方依赖 macOS 27.3 虚拟化 VT XPC 协议（`dsts`／`dtil`），iOS 26.6.2 为带 ARM64e PAC 判别符的进程内 `CMBaseObject` 虚表，尚未完成逆向。
- **通用应用硬编码器全局注册（M10）**：`VTRegisterVideoEncoderWithInfo` 在 iOS 26 按进程生效，目标进程注入清单由 `init` 与 launchd 配置控制，不在本轮修改范围；内核多编码并发与对齐步幅已就绪。

## 9. mesa-ir3 结果（A1～A2）

以下内容来自 mesa-ir3 的回报（看板 #32、#33），改动位于 `hackios-xnu-userland/tools/mesa/`。验证官已审阅放行（看板 #34），并在干净工作目录独立重跑端到端宿主测试（11/11 基线复现、12/12 修复项与 `libfreedreno.a`/`tu_shader.cc.o`/`tu_pipeline.cc.o` 全部成功），临时产物已清理。

- **A1 `ir3` 补丁（`0012`～`0019`）**。在 `hackios-xnu-userland/tools/mesa/rebase-26/` 新增 `0041`～`0047` 共 7 份补丁。
  - 对应的参考补丁包括 `0012`（`ir3_legalize` 非 GPR 过滤）、`0013`（编译失败改用 `setjmp`／`longjmp` 返回错误，含 Gallium 与 Turnip 空变体防护）、`0014`（非片元阶段 `samgq` 拆分）、`0016`（64 位 UBO 基址偏移）、`0017`（禁止 `nir_opt_if` 还原 64 位循环指针 phi）、`0018`（`has_getfiberid` 保留 `getfiberid`）、`0019`（`ir3_legalize` 保留循环出口 `(jp)`）。
  - 参考 `0015` 的 Turnip 3D load／store 路径因 K90 走 Gallium freedreno 架构跳过，且 K90 已有 `fdl6-linear-import-pitch.patch` 与 `0005-linear-import-last-level-padding.patch`。
  - 针对大 BO 内非 4 行对齐线性导入未标 `sysmem_only` 以及 `freedreno_gmem.c` 未检 `zsbuf` 的缺口，新增 `0049-fd-linear-import-unpadded-sysmem.patch`。
- **A2 A830 32768 退化三角形规避**：核实 K90 `adreno8_gpu_private.h` 写 `GEN8_PC_CHICKEN_BITS_3 = 0x00400000` 未置 bit 20 且载入原厂固件，确认需要该规避。新增 `0048-a830-degenerate-prims-quirk.patch`，为 A830 开启 `indexed_draw_degenerate_prims_quirk`，在 Gallium `fd6_rasterizer.cc` 与 Turnip `tu_pipeline.cc` 将 `POLYMODE6_TRIANGLES` 的 `PC_DGEN_RAST_CNTL` 设为 `POLYMODE6_LINES`。
- **宿主测试**：新增 `tools/mesa/tests/test-ir3-a830-fixes.py`（配 `ir3-a830-fixes.c`、`fd6-a830-fixes.cc`）。全量补丁栈 `--fuzz=0` 应用通过；基线 `0000`～`0040` 复现 11 项缺陷，叠加 `0041`～`0049` 后 12 项运行检查全部成功，`libfreedreno.a`、`tu_shader.cc.o`、`tu_pipeline.cc.o` 编译通过。同步更新 `tools/mesa/rebase-26/README.md` 与 `tools/mesa/tests/README.md`。

## 10. gpu-core 结果（B1～B4）

以下内容来自 gpu-core 的回报（看板 #36、#37），改动均在 `hackios-xnu-kernel` 内，保持现有 ioctl ABI 向后兼容。验证官已审阅放行（看板 #38），独立重跑全部 16 项 GPU 宿主测试成功，未改动 `xnu26/patches/`、`files` 或 `annibale_boot_defaults.h`。

- **B1 GPU 虚拟地址空间**：`adreno8_memory_private.h`、`adreno8_private.h`、`adreno8_bo.c` 与 `AnnibaleGPU.cpp` 将共享 BO VA 窗口由 12 GiB 扩至 60 GiB（`0x1_0000_0000`–`0x10_0000_0000`），`leaf_slot` 扩至 32768 项保持 O(1) 查表，并加入不跨越 4 GiB 块边界规则防止抢占恢复后 IB1 跨边界取指错误。跳过 512 GiB 每客户端独立分区与空 L2 页表动态回收：对方分区服务于用户态 Turnip 自行分配 VA，K90 由内核 `adreno8_bo_reserve` 统一分配共享 CB0 空间且维持 `tables[8224]` 常驻不释放契约（约 16 GiB 活跃叶表高于 12 GiB 物理内存），60 GiB 共享窗口无须改动前端或 SMMU 回收契约。
- **B2 多槽延迟释放与跨槽 `IOSurface` 写后读排序**：`AnnibaleGPU.cpp`、`AnnibaleGPUMemory.inc`、`AnnibaleGPUSubmit.inc` 将 `gpu_left` 扩至 4 槽未完成 fence（汇总客户端全部活跃队列、`b->fence` 与 `b->surface->drawn`），修复 `adreno8_preempt=1` 下仅查默认槽位导致提前解映射的问题；补齐 `adreno8_preempt=1` 跨槽 `IOSurface` 写后读等待及 `MSM_SUBMIT_BO_WRITE` 语义，纯读提交不覆写最后写入者。跳过将 MSM GEM ioctl 替换为对方 `Sm8750Gpu/core/` 对象模型并移除 Mesa BO 缓存：K90 前端依赖 MSM GEM ABI，替换对象模型需要整体重写用户态后端。
- **B3 10 秒单任务超时、选择性重放与进程禁用**：`adreno8_context.c`、`adreno8_context_private.h`、`AnnibaleGPU.cpp`、`AnnibaleGPUWait.inc`、`AnnibaleGPUSubmit.inc` 将停滞超时由 30 秒调至 10 秒（CP 采样步长 2.5 秒），记录每槽在途提交并在恢复时仅放弃卡死提交、重放同槽后续与其余正常槽排队提交；60 秒内累计 3 次挂起禁用该 PID（`backboardd` 豁免），末连接关闭时释放记录；HFI 150 隔离槽释放时直接注销回收。K90 走 HWSCHED 完整 GMU／CP 重启，实际恢复耗时待真机实测。
- **B4 周期无关调频**：新增 `adreno8_governor.h`（263 行，纯 C11），按 K90 100 ms 节拍标定 3 窗、16 迟到帧、8 隔帧视频与 525 MHz 恢复下限；在 `adreno8_hfi.c`、`adreno8.c`、`adreno8_private.h` 接入，提供 boot-arg 与 sysctl `adreno8_governor`（默认 0）与无锁 `adreno8_speed_frame()`，开启时忽略 `adreno8_speed_hurry()`。显示侧 `MiniFramebufferFrameInfo.inc` 与 `MiniIOSurface.h` 不在本路边界内，待后续实机批次将 `frameInfoFlushed()` 接到 `adreno8_speed_frame()`。
- **宿主测试**：16 项全部成功（ASan+UBSan），含新增 `test-annibale-gpu-b2-b3.py`、`test-adreno8-governor.py`，扩展 `test-adreno8-bo.py`、`test-annibale-gpu-lifetime.py`（含 `--mutations`）、`test-annibale-gpu-dispatch.py` 及全部既有 GPU 与 `test-fb-flip-rows.py` 回归。




