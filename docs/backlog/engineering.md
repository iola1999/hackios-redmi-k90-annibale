# 工程、构建与系统版本待办

本文记录工程维护、测试环境和系统版本的下一项验收。历史结果见各项来源，其他主题见[待办入口](README.md)。

## 1. 构建、发布与测试环境

| 编号 | 事项 | 状态 | 下一步与验收条件 | 来源 |
|---|---|---|---|---|
| ENG-01 | 正式 Release 的干净克隆验证 | `v0.3.6` 在独立干净克隆中完成构建，复用 IPSW 提取结果与源码包。macOS 合成的根盘和通用引导镜像与发布参考逐字节一致，设备专用镜像已在 K90 上启动并通过真机检查 | 下次按实际候选版本核对四仓输入、构建和发布产物，记录该版真机验证范围 | [开发指南](../development.md#10-生成-release) · [发布清单](../plan/release-checklist.md#9-历次发版遇到的问题) · [v0.3.6 发布与真机验证](../progress/2026-12-27-release-v0.3.6.md) |
| ENG-21 | Wi-Fi 下的 SSH 调试 | 11-23 `tgl40` 验证运行期落盘（`oem push` + `annsh pull` 写入 `/var/jb`，sshd、zsh、sftp 均实测可用）；持久化需装进 UFS 系统镜像再刷机一次或每次开机脚本化落盘 | 按需补齐 `zsh/zle` 模块并决定是否编入后续系统盘或 `rc.jobs` 脚本；SSH 仍依赖 iOS 网络栈，不作恢复通道 | [SSH 真机验证记录](../progress/2026-11-23-ssh-over-wifi.md)、[USB 与调试方式核查 §4](../analysis/2026-11-12-usb-debugging.md#4-现有调试方式的可用范围)、[12 月复核](../analysis/2026-12-01-rca-eng21-ssh-wifi.md) |
| ENG-28 | K90 启动内存窗口按本机容量分配 | 默认请求 13 GiB，USB 运行器可接收较小的有效窗口。16 GB 样机通过 USB 与独立启动、多应用交互和有界内存压力测试 | 在 12 GB 真机记录 UEFI 最大连续区、独立启动的实际窗口与日常操作结果 | [实测与契约](../analysis/2026-12-10-k90-memory-window.md) · [GitHub #11](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/11) |

## 2. Mesa、AIR 与代码维护

原列于本节的 `ENG-07`（拆分 `statusbar26.m` 并对齐包投递校验）已在批 20（`b5r61`）完成拆离与真机验收，详见 §6；其余注入项移除对照测试按[注入钩子分析](../analysis/2026-11-09-injection-hooks.md#2-逐项归类)按需开展。

## 3. 着色器覆盖与对照验证

| 编号 | 事项 | 状态 | 下一步与验收条件 | 来源 |
|---|---|---|---|---|
| ENG-08 | 23G90 着色器清单与最小 corpus | 离线 Mesa 26.2.5 Adreno A830（`0x44050001`）编译器与 `96904a3` 前端修复（32 槽 varying 分量打包与计算 `[[stage_in]]` 翻译期拒绝）使 21 份 23G90 系统 `.metallib`（1,910 模块）全部已翻译模块实现 `1,587/1,587`（100.00%）`ir3` 零失败编译，详见 [§10–§11](../analysis/2026-12-01-rca-eng08-shader-corpus.md#11-2026-12-28-前端修复与全量-100-ir3-通过复验hackios-xnu-userland96904a3) | 随下一轮打包更新 `libannibaleair.dylib` 并在 K90 回归；按需提炼可公开最小自编着色器 | [架构审查 §7.2](../analysis/2026-11-08-architecture-review.md#72-air-翻译器的完整性) · [corpus.py](../../hackios-xnu-userland/tools/air/corpus.py) · [12 月复核](../analysis/2026-12-01-rca-eng08-shader-corpus.md) |
| ENG-10 | Mesa 26 主机检查跳过的 A830 指令与执行语义 | 离线 Mesa 26.2.5 A830（`0x44050001`）复测 `0 SKIPPED`：`discardcheck.py` `2/2`（`96904a3` 修复 `(ss)` 同步前缀匹配，检出 `(ss)kill p0.x`）、`fbfetchcheck.py` `7/7`、`vattrcheck.py` `16/16` 与 `QuartzCore` 50/58 VFD 取值全过 | 在 K90 真机按需补跑对应像素执行对照 | [Mesa 分析 §8](../analysis/mesa-rebase-2026-10.md#8-剩余工作) · [12 月复核 §9](../analysis/2026-12-01-rca-eng10-a830-instruction-semantics.md#9-2026-12-28-离线-mesa-2625-a830-isa-实测) |

`tools/air/check.sh` 当前默认读取 iOS 26 的 AV1SW、AppleMetalGLRenderer 和 PortraitFilters 共四个 metallib 文件，缺少输入会退出。ENG-08 需要扩充框架覆盖范围，并明确本地原版库与可公开测试样本的存放边界；已有局部编译结果见来源文档。

## 4. 系统版本与低优先级候选

| 编号 | 事项 | 状态 | 下一步与验收条件 | 来源 |
|---|---|---|---|---|
| ENG-11 | Mesa 26.3.x 升级评估 | 已完成全量 67 个在用补丁（11 共用 + 56 `rebase-26`，`--fuzz=0` 全过）6 类盘点（4 项上游已覆盖可弃、50+ 项功能补丁），建议继续停留在 `26.2.5` 直至 `26.3.x` 引入高收益 A830 改动 | 决定升级时按目标版本重核补丁、双端编译及 ENG-09 像素回归 | [架构审查](../analysis/2026-11-08-architecture-review.md#18-上游与同类项目更新截至-2026-11-08) · [迁移评估 §9](../analysis/2026-12-01-rca-eng11-mesa-upgrade.md#9-2026-12-28-全量-67-补丁分类与-263x-升级取舍) |
| ENG-12 | iOS 27 用户态与内核 ABI 评估 | 批 16 只读核对 `iPhoneOS27.1.sdk`（`#594`）：`xnu-12377.121.6` 已覆盖 iOS 26 全部 449 个 BSD syscall、63 个 Mach trap 与 6 GiB 共享区；iOS 27 新增 5 类未合入项（0/5 合入）——8 个 BSD syscall（`148`/`149`/`214`/`215`/`246`/`247`/`249`/`352`）、4 个 MIG（`4904` 与 `866900..866902`）、共享区 `0x185804000` 溢出 6 GiB、`_posix_spawnattr` 从 `0xf8` 增至 `0x100`（`psa_ports` `0xc0 -> 0xc8` 冲突）及 `security.mac.lockdown_mode_state_public` | 当前内核继续专注 iOS 26.6.2；后续升级 iOS 27 时优先解决 `_posix_spawnattr` 布局冲突与 `>=7–8 GiB` 共享区扩容，或待苹果公开对应 XNU 源码 | [路线图 §3](../plan/2026-10-26-roadmap.md#3-系统版本升级)、[ABI 分析](../analysis/2026-10-26-ios26-27-kernel-abi.md)、[12 月复核](../analysis/2026-12-01-rca-eng12-ios27-abi.md) |
| ENG-13 | 后续系统镜像容量与 `darwin` 扩容流程 | 批 16（`#597 §2`）核验 `darwin-expand-plan.py`（269 L）与 `test-darwin-expand-plan.py`（380 L）已就绪且 21/21 全部通过；作为条件项待目标镜像超过 16 GiB 后复用 | 按实际镜像测量容量，复用离线规划与测试补齐备份、数据搬移、校验及回退步骤后操作设备 | [架构审查 §15](../analysis/2026-11-08-architecture-review.md#15-存储网络与双系统)、[扩容规划工具](../../hackios-xnu-kernel/tools/darwin-expand-plan.py)、[规划测试](../../hackios-xnu-kernel/tools/tests/test-darwin-expand-plan.py)、[12 月复核](../analysis/2026-12-01-rca-eng13-darwin-expand.md) |
| ENG-16 | 多进程场景的 `cpus=4` 与 `cpus=7` 对照 | 已测多应用切换和手势，七核无一致收益。12-22 起默认使用 4 个中核加 2 个平时停用的大核（`cpumask=0x3f bootcpu=5`），见[大核停用](../analysis/2026-12-22-display-clock-and-scroll-power.md#14-大核停用)。安装命令在既有轮次未执行 | 在缓存、温度和其余参数可比的条件下，确认实际在线核数，验证安装与前台手势确实重叠，再比较耗时和长帧 | [性能采集方案](../analysis/2026-11-30-ro-perf-capture-plan.md) · [核心数对照](../analysis/2026-12-01-rca-eng16-cpus-ab.md) |
| ENG-17 | 超出现有选择的系统架构调整 | 条件项，需用户决定 | iOS 27 差异较小时切换已有授权；若评估要求改变设备身份、内核路线或构建平台，先说明具体契约差异、迁移成本与功能影响，再请用户选择。Linux 构建、PAC、调度和内存配置按路线图列出的重评条件触发。 | [路线图 §3.2](../plan/2026-10-26-roadmap.md#32-选择-ios-26-与-iphone-17)、[§3.3](../plan/2026-10-26-roadmap.md#33-ios-26-移植的决策)、[12 月复核](../analysis/2026-12-01-rca-eng17-arch-decision.md) |

## 5. 许可证与分发维护

| 编号 | 事项 | 状态 | 下一步与验收条件 | 来源 |
|---|---|---|---|---|
| ENG-19 | 后续 Release 的第三方内容分发核对 | 批 16（`#588`/`#590`）已完善 `tools/release/build-release.py`（419 L）并过审：`LICENSES` 补齐 `TrollStore.LICENSE`（MIT + BSD-4-Clause）与 `qualcomm-gpu-firmware.NOTICE.txt`，`sources()` 补入 4 仓 commit 校验，新增 `LICENSES/THIRD_PARTY_PROVENANCE.json` 覆盖 `mkbootimg.py`、`avbtool.py`、`apfs-tool-*` 与 `VENDOR_FIRMWARE` 本地提取项，`test-build-release-provenance.py`（`3/3`）、`test-localfiles.py`（`8/8`）与 `test-assemble-wifi.py`（`4/4`）通过 | 后续若 `P14` 新增手机侧传感器提取文件须同步登记进 `VENDOR_FIRMWARE`，并在下次发版按 `build-release.py` 复核输出清单 | [开源准备记录](../analysis/2026-10-23-open-source-readiness.md)、[开发指南 §10](../development.md#10-生成-release)、[12 月复核](../analysis/2026-12-01-rca-eng19-release-thirdparty.md) |

## 6. 已解决归档

| 编号 | 事项 | 解决结论与验证范围 | 来源 |
|---|---|---|---|
| ENG-29 | K90 临时引导与槽位状态 | 内核 `193e2fde` 严格校验槽位优先级、阻断 RAM 临时引导回退后覆写 GPT 并校验刷写镜像头部；Wave 18 K90 临时 `fastboot boot` 启动 `6ff465d1` 编出的 `loader-phone.efi`，7/7 项槽位变量（`current-slot`、`slot-retry-count:a/b`、`slot-unbootable:a/b`、`slot-successful:a/b`）与 LK 完全一致，GH `#75` 已关闭 | [#75](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/75) · [现场记录](../analysis/annibale-uefi-build.md#6-w6e-2-临时引导后进入-android2026-12-27) |
| ENG-02 | Adreno 与 IR3 的外部输入对照测试 | 12 月 5 日补齐 22 个 Adreno 输入，13 项驱动对照全部成功。Mesa 26.2.5 的 IR3 对照单独复跑成功。 | [输入与验证范围](../analysis/2026-12-01-rca-eng02-adreno8-external-inputs.md#6-12-月-5-日复跑) |
| ENG-27 | 构建目录迁移后内核代码段不同 | 旧编译输入引用原源码路径。默认目录已按来源重建，四种构建结果逐字节一致，新内核通过 K90 桌面和设置检查。启动重启另记 S31。 | [构建核对](../analysis/2026-12-01-rca-g28-camera-gpu-tail.md#20-eng-27-内核构建目录迁移后的对照) |
| ENG-26 | 截图解码失败后原图被删除 | 复测同名旧图和截断原图，脚本返回失败并保留两个输入。换上完整原图后，RGB 导出、单图拼图和正常清理均成功。 | [回归用例](../../tools/k90auto/tests/test-shotraw.py) · [历史截图复算](../analysis/2026-12-01-rca-g31-safari-alpha-grid.md#14-原始帧与-rgb-导出复核) |
| ENG-09 | 材质样本的原生 Metal 与 A830 像素对照 | 日常驱动通过 40/40 项。新增非方形纹理、边缘寻址及线性与最近邻切换，升级 Mesa 后复跑。 | [材质回归](../analysis/2026-12-01-rca-eng09-material-regress.md) · [日常载荷对照](../analysis/2026-12-01-rca-g2-fbfetch.md#14-日常驱动的单级线性采样修复) |
| ENG-14 | loader 菜单显示自身与系统版本 | v0.2.6 的菜单标签与同轮 Fastboot 查询一致。修复后 K90 菜单显示系统卷的版本和构建号，更换镜像或读取失败时的未知版本显示经过宿主回归。 | [正式版与修复后的真机结果](../analysis/2026-12-01-rca-eng14-version-menu.md) |
| ENG-24 | k90auto 环境检查、恢复超时与 `tracev3` 离线解码 | 全部残余已闭环验证：`test-tools.py`（52 项）、`recover-loader.py` 重枚举等待、`cycle.py` NumPy 检查、`prof.py` 共享缓存过滤、内核日志互斥去重（`say3` `1308->82`）、`annsh sysctl`（`9146fd0`）、`trollstorehelper`（`582b283`）、`test-annibale-gpu-dispatch.py`、`test-annibale-apple80211-events.py`、`make-payload.py` `--memsize`/`--identity` 校验（`6/6`、`b349219`）；批 14（`#442`/`#444`）新增 `build-logarchive.py`（`530` 行）离线提取 `23G90__iPhone18,3`（`hcsd` v2）与 `ios26/{rootfs,cryptex,cryptex-app}`（`0x66778899` v2.1）组装 `.logarchive`（全量产出 `uuidtext=3520`/`dsc_uuids=4315`/`dsc_ranges=7114`、`test-build-logarchive.py` `4/4` 含本机 `/usr/bin/log show --archive --style json` 通过） | [全局现状分析 §6](../analysis/2026-11-22-global-review.md#6-工具链)、[批 6 进展 §8](../progress/2026-11-26-batch6-stall-verdict.md#8-残余问题与下轮输入)、[离线组装脚本](../../tools/k90auto/build-logarchive.py) |
| ENG-25 | 宿主侧着色器回放 | 11-24 在 macOS 重建 `air2nir`、`air_run` 与顶点回放程序（内核 `fdf59ad4`、用户态 `ab2eb6c`），使用 `g25capture1` 两次图库绘制的特化顶点 AIR 在 `llvmpipe` 与 Mac Metal 逐像素对比，差异均为 `0/16,384`，已验收 `G25` 顶点几何 | [构建与回放步骤](../../tools/k90auto/README.md#81-用-mac-回放图库的顶点着色器) |
| ENG-15 | 多任务下的压缩与换页行为 | 六应用各约 20 秒，两分钟内收到 244 个滑动，最低采样可用内存 6005 MB；所有样本的压缩和换页计数均为零。 | [两组实测](../analysis/2026-12-01-rca-eng15-memory-compression.md#9-六应用驻留和完整两分钟滑动) |
| ENG-03 | AIR 参考编译的 LLVM 基线 | 批 14（`#485`/`#487`）固定 Homebrew LLVM `22.1.7`（支持 opaque `ptr`）并更新 `tools/air/argbufcheck.py`（`1112` 行）：将跨不同成员指针 `phi`（`air_ptr_phi.inc` `resolve_pointer_phi_places()` / `AIR_VAL_PTR_SELECT`）移入正向 `cases()`（16/16 字与参考编译一致）、在 `a sampler and two textures` 区分 `llvmpipe` 与 `softpipe`、保留 8/8 有效拒绝用例；`argbufcheck.py`（5/5 正向 + 8/8 拒绝）与 `ffma_contractcheck.py` 全过 | [多媒体验证 §9](../analysis/2026-11-11-multimedia-validation.md#9-air-常规检查与缓存)、[argbufcheck.py](../../hackios-xnu-userland/tools/air/argbufcheck.py) |
| ENG-04 | Mesa 补丁按支持版本严格应用 | 批 14（`#511`/`#518`）拆分为 `tools/mesa/*.patch`（11 份共用）、`rebase-25/*.patch`（20 份 `25.0.7` 专用）与 `rebase-26/*.patch`（39 份 `26.2.5` 专用，刷新 `ir3_nir.c` `.modes` 与 `0024` `freedreno_query_acc.c` 上下文并剔除 `26.x` 失效 hunk），`mk-mesa.sh`（303 行）/`mesa-stamp.sh`（42 行）/`mk-host.sh`（120 行）启用 `--fuzz=0`；`mesa-26.2.5.tar.xz` `50/50` 零 reject/skip/fuzz 通过，与 `mesa-arm64e` `diff -rq` 一致，macOS 宿主与 iOS `arm64e` `libannibaleair.dylib` 双端构建通过 | [Mesa 分析 §2](../analysis/mesa-rebase-2026-10.md#2-fork-补丁在-2625-上的应用结果)、[mk-mesa.sh](../../hackios-xnu-userland/tools/mk-mesa.sh) |
| ENG-05 | OSMesa 恢复补丁与平台适配分开维护 | 批 14（`#470`/`#473`）将原 `0003` 拆为 `0003-restore-osmesa.patch`（13 个纯 OSMesa 文件，剔除 6 个 CI/文档回滚噪音）与 `0003b-darwin-26.x-adaptations.patch`（3 个非 OSMesa 26.x 文件：`fd6_draw.cc`、`freedreno/meson.build`、`src/util/meson.build`），更新 `rebase-26/README.md` 与文档引用；`--fuzz=0` 零 reject/fuzz/skip，`smoke-osmesa.c` 与 `smoke-osmesa-es.c` 链接 `libOSMesa.8.dylib` 通过 | [Mesa 分析 §3](../analysis/mesa-rebase-2026-10.md#3-osmesa-恢复)、[smoke-osmesa.c](../../hackios-xnu-userland/tools/mesa/rebase-26/smoke-osmesa.c) |
| ENG-06 | AIR 主文件与超长文件按职责拆分 | 批 14/15 陆续完成并过审全套用户态拆分：`tools/mesa/air/`（`air_module.c` 988 + 2 `.inc`、`air_run.c` 1174 + 1 `.inc`、`air_to_nir.c` 971 + 3 `.inc`、`air_metal_test.c` 1077 + 7 `.inc`、`air_metal.h` 673 + `air_metal_render.h` 763、`air_metal.c` 751 + 7 `.inc`）、`userland/src/`（`metal_drv_test.m` 1078 + 8 `.inc`、`triangle_app.m` 762 + 1 `.inc`、`inject_store.c` 1064 + 1 `.inc`、`camera_isp.c` 1011 + 1 `.inc`、`camera_device_stream.inc` 888 + 1 `.inc`）与 `tools/air/`（`metalcheck.py` 920 + `metalcheck_sweep.py` 488、`intrincheck.py` 1138 + `intrincheck_ref.py` 715 + `intrincheck_suite.py` 636、`kinput.py` 1095 + `kinput_check.py` 371，均过 `#492`/`#495`/`#500`/`#507`/`#510`/`#518`/`#529`/`#533`/`#536`）。`hackios-xnu-userland/{userland,tools}/` 全仓源码与脚本超 `1200` 行文件数为 `0`（内核仓存量文件按 `AGENTS.md §2` 在大改时拆分） | [架构审查 §7.2](../analysis/2026-11-08-architecture-review.md#72-air-翻译器的完整性)、[AGENTS.md §2](../../AGENTS.md#2-代码行数约定) |
| ENG-07 | 拆离 `statusbar26.m` 与发布包投递校验 | 批 20 将 `statusbar26.m`（`124` L）从 `ax.m`（`170` L）拆离为独立 `libannibale-statusbar.dylib`，补齐 `package.py`（`1199` L）`SB26_EXTRA`、`build-all.sh`（`AX="" SHARE=1`）与 `build-release.py`（`435` L）`verify_release_root()`；`test-ui.py`（`14/14`）、`test-tools.py`（`52/52`）与 `test-build-release-provenance.py`（`4/4`）均通过，`b5r61` 验证 `/annibale/etc/inject.conf`（`957` B）与主屏/通知中心/设置/控制中心截图全正常（其余可选清理项见 `2026-11-09-injection-hooks.md`） | [注入钩子 §2](../analysis/2026-11-09-injection-hooks.md#2-逐项归类)、[批 20 记录 §2、§3](../progress/2026-11-28-batch20-results.md#2-批-20-已合入代码与宿主测试) |
