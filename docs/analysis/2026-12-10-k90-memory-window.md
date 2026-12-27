# K90 物理内存与 XNU 启动窗口（2026-12-10）

REDMI K90 标准版（`annibale`）有 12 GB 和 16 GB 两档内存。本文的实测载荷为 XNU 12377 与 iOS 26.6.2。[小米规格页](https://www.mi.com/prod/redmi-k90/specs) · [GitHub #11](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/11)

## 1. 物理内存、Android 与 UEFI 读数

| 16 GB 样机 | 读数 | 口径 |
|---|---:|---|
| 原厂设备树 `ddr_size` | 16 GiB | 装机 DRAM |
| 原厂设备树 `/memory/reg` | 15.1169 GiB | 多段物理内存范围之和，16,231,610,368 字节 |
| Android `MemTotal` | 14.7597 GiB | Linux 纳入管理的总量，15,476,716 KiB |
| 空闲 loader 的 UEFI type 7 合计 | 约 14.75 GiB | 约 15,100 MiB，来自另一条启动路径 |
| 空闲 loader 的最大连续区间 | 13 GiB | `[0x8c0000000, 0xc00000000)` |

原厂设备树列出的范围比装机容量少约 0.88 GiB。基带镜像（246 MiB）、音频 DSP 镜像区（69.5 MiB）、GPU 微码（8 KiB）和 Gunyah（18 MiB）均位于设备树列出的 RAM 范围之外。显示启动帧缓冲（43 MiB）位于其中，另由 `reserved-memory` 标记，UEFI 同址列为保留。Linux 管理的 `MemTotal` 比设备树范围之和少约 0.36 GiB，剩余差额尚未逐段归因。[真机设备树资源图谱](annibale-hw-map.md#10-reserved-memory-全表按基址排序)

HackiOS 的 UEFI 内存图中，常规可分配内存比装机容量少约 1.25 GiB，图中约有 813 MiB 标为 type 0 保留区。其余可分配内存中，约 1.75 GiB 分布在最大连续区间之外。当前 HackiOS 启动接口只向 XNU 传递一组 `physBase` 和 `memSize`。给通用页分配器使用其余可分配区间，需要扩展启动接口和早期物理页管理。原厂 Android 则通过 Linux 的 memblock 管理多个物理内存区间。[Linux 启动期内存管理](https://docs.kernel.org/core-api/boot-time-mm.html#memblock-overview)

## 2. 默认值与兼容性

独立启动和日常 USB 测试默认请求最多 13 GiB，即 `memsize=340000000`。loader 在实际 UEFI 内存图中选择最大的可分配连续区间，按 32 MiB 对齐后取该区间与请求上限中的较小值。载荷解析器允许请求 14 GiB。按该样机的内存图计算，发出 14 GiB 请求仍会得到 13 GiB。

两种 K90 内存规格共用一套打包配置，实际窗口由各自的 loader 分配。12 GB + 256 GB 报告者在旧版日志中记录 `max_mem_actual=9663676416`，即 9 GiB。v0.2.8 修复了当时基带固件映射触发的启动 panic，报告者随后确认正常启动。13 GiB 请求下的实际窗口及日常使用仍需 12 GB 真机复核。[GitHub #4](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/4) · [旧版启动日志](https://gist.github.com/WangKai-878787/75347bf444cfe41425825b29fbce855a)

USB 日常启动通过 `oem ramdisk` 单次上传启动卷。运行器接受经过下限与对齐检查的较小实际窗口，并记录请求值和实际值。分块入口的 `oem ramdisk begin SIZE WINDOW` 由调用方显式指定精确窗口，继续按该协议校验。

## 3. 13 GiB 真机复测

16 GB 样机通过 USB 启动公开 v0.2.8 发布包中的内核和引导卷，辅助盘复用已核对哈希的桌面轮次。运行器和 XNU 都读回 13,958,643,712 字节。Wi-Fi 保持连通，SpringBoard 和 backboardd 的 PID 在测试前后相同。

依次打开设置、Safari、天气、地图、照片和相机，随后在多任务界面完成 168 次滑动，宿主计时 121.029 秒。六个应用在滑动前后的 PID 相同。六应用加载后可用内存为 5,433 MiB，滑动期间最低采样为 7,402 MiB。各采样点的压缩、解压、换页和交换计数均为零。

同一 16 GB 样机也通过原厂 LK 临时启动了使用 v0.2.8 发布附件合成的独立镜像。loader 和 XNU 实读 13 GiB，桌面正常显示，Wi-Fi 连通，两次采样的系统进程 PID 一致。镜像使用发布包的 loader 外壳，运行时 loader 版本为 `432c7a29a313`。本次改动的 loader 进度文案已通过编译。

使用同一独立镜像补测内存压力。36 个进程共写入 9 GiB 匿名页并保持 40 秒，可用内存最低采样为 1,932 MiB，释放后回升至 9,676 MiB。压缩池最高占用 347 MiB，累计压缩 143,543 页、解压 109 页、换出 9 页，交换读写均为零。36 个进程全部正常退出，四个主要系统进程 PID 保持一致，Wi-Fi 在测试前与释放后均连通。

USB 与独立启动在结束测试时均记录基带停机未确认，loader 进入 `returned-held`。重置后恢复驻留的 12 GiB 日常系统并核对桌面。退出路径归 [P20](../backlog/platform.md) 跟踪。

旧版 24 GiB zone map 曾在 11 GiB 物理窗口下触发 `kmem_range_init` panic。当前配置已将 zone map 虚拟地址预算缩到 16 GiB，默认压缩池上限为 4 GiB。本轮验证了 13 GiB 下的启动和压缩回收。压缩池达到上限或窗口扩大到 13 GiB 以上时，需要复查内核堆虚拟地址余量。[路线图](../plan/2026-10-26-roadmap.md#3-系统版本升级)

## 4. 1 TB 机型的安装容量和启动窗口（#58，2026-12-27）

[问题 #58](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/58) 中的 1 TB 指整机 UFS 的标称容量。安装时，GPT 划给 `darwin` 和 `darwin_var` 的空间决定 iOS 可用的存储范围。启动时，loader 从 UEFI 的连续可分配内存中为 XNU 选择物理窗口。

本节对照 v0.3.4（内核 `9ff16cf3`、用户态 `9bbdfc09`）和本次核查版本（内核 `dd7886cf`、用户态 `36627b4f`）。宿主实验使用合成内存图、GPT、F2FS 元数据和空 Data 卷。现有资料不足以确认报告设备的实际内存窗口、分区范围、卷根权限或故障原因。

### 4.1 USB 启动与常驻卷位置

[日常 USB 入口](../../tools/k90auto/cycle.py#L276)默认请求 13 GiB。单次上传启动卷后，[运行器](../../tools/k90auto/run-auto.py#L476)从 `ramdisk-state` 的第四项按十六进制读取实际窗口字节数，写入 `staged-payload.json` 的 `actual_window_bytes`。例如 `340000000` 为 13,958,643,712 字节，等于 13 GiB。§3 的 16 GB 样机实测为此值。§2 的 12 GB 样机曾报告 9 GiB。

宿主编译六版 [choose_window](../../hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc#L80) 和 [plan_layout](../../hackios-xnu-kernel/xnuloader/loader_05_layout_run_kernel.inc#L157)。请求 13 GiB、最大可用连续区间 9 GiB 时得到 9 GiB。请求 14 GiB、可用 13 GiB 时得到 13 GiB。省略 `memsize` 时 loader 取 6 GiB。已分配的窗口会复用，[运行器](../../tools/k90auto/run-auto.py#L411)在上传前会拒绝与本次请求不符的非零空闲窗口。

内核 `e24e8bb3` 调整了常驻启动卷相对 `physBase` 的偏移。实验将内核最高段末端固定在窗口起点后 96 MiB，常驻卷固定为 4 MiB，逐次改变辅助盘大小。表中末端指[按 16 KiB 对齐](../../tools/k90auto/make-payload.py#L180)后的辅助盘末端相对窗口起点的偏移。

| loader 版本 | 常驻卷起点 | 末端 160 MiB | 末端 192 MiB | `topOfKernelData − physBase` |
| --- | ---: | --- | --- | ---: |
| v0.3.4、v0.3.4-rpmb.1、v0.3.5、v0.3.5-g48.1 | 128 MiB | 重叠 | 重叠 | `0x08414000`（末端 128 MiB） |
| v0.3.6、`dd7886cf` | 192 MiB | 通过 | 通过 | `0x0c414000`（末端 128 MiB） |

两版布局都拒绝越过各自起点 1 字节的输入。偏移增加 64 MiB 后，XNU 窗口大小不变。[常驻卷上限](../../hackios-xnu-kernel/xnuloader/loader_01_base_log_dt.inc#L24)仍为 64 MiB，宿主验证 64 MiB 可放入、再加 1 字节即拒绝。[XNUP 容器上限与 UEFI 预留区](../../hackios-xnu-kernel/xnuloader/loader_01_base_log_dt.inc#L61)分别为 128 MiB 和 129 MiB，表中只验证内存布局。

### 4.2 UFS、分区与 APFS 容量

按 1 TB = 10¹² 字节、每块 4096 字节计算，共 244,140,625 块。内核以 [64 位字段](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ufs.c#L59)保存块数和起始 LBA。这个块数低于 [UFS 读写命令](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_ufshc_rw.inc#L749)的 `0xffffffff` 边界。挂载 Data 后，[文件系统容量](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_vfsops_sync.inc#L32)按 `darwin` 分区字节数与 Data 容器字节数之和上报，剩余空间取自 Data 分配器。

v0.3.4 至本次核查版本，[分区脚本](../../hackios-xnu-kernel/tools/userdata-dual-carve.py#L293)仅扩充了尾段占用时的报错说明，[在线缩容工具](../../hackios-xnu-kernel/tools/android/f2fs-resize.c#L63)仍使用 64 位块数。合成布局让 `userdata` 从 16 GiB 处开始并延伸到最后可用块，F2FS 每段 512 块，系统分区取 16 GiB，末尾单独保留 32 MiB NVRAM。以下为两版一致的计算结果，仅适用于该合成布局。

| `--var-gib` | F2FS 目标块数 | APFS Data 实际块数 | 内部池块数 | 空卷布局末端块偏移 |
| ---: | ---: | ---: | ---: | ---: |
| 104 | 208,488,960 | 27,254,348 | 2,517 | 30,494 |
| 496 | 105,728,512 | 130,014,796 | 12,000 | 39,977 |
| 864 | 9,259,520 | 226,483,788 | 20,901 | 48,878 |

三组 GPT 主备校验、分区顺序和范围检查均成功。[空卷布局](../../hackios-xnu-userland/tools/apfs/mkapfs.py#L599)的内部池位图均为 1 块，内部池未超过 [32,768 块限制](../../hackios-xnu-kernel/xnu/files/bsd/miscfs/apfs/apfs_wspace.inc#L136)，空卷元数据均落在首 512 MiB 内。尾段含有效块或 `userdata` 后还有分区时，两版均拒绝生成新表。

在同一布局下请求 16 GiB 系统空间和 904 GiB 数据空间时，两版旧脚本均返回成功，主备表 CRC 正确，但 `userdata` 末块早于首块，F2FS 主段数为 −2,396。尚未确认 #58 的报告设备曾使用这组参数。

[分区工具](../../hackios-xnu-kernel/tools/userdata-dual-carve.py)现核对主备表、分区起止顺序和可用范围，拒绝非正容量、耗尽 `userdata` 或 F2FS 主段、元数据越界及分区重叠。上面的 904 GiB 反例现已拒绝，三组合规布局的结果保持一致。另用[合成回归](../../hackios-xnu-kernel/tools/tests/test-userdata-dual-carve.py)核对 10 个无效输入，均在写出两份新表之前退出。未读写设备分区。

如果同时提供 `segment_info-before.txt`，脚本要求提供对应的 F2FS 超级块，并逐段核对待移除区域。以 16＋104 GiB 为例，旧正例只列了尾部 61,440 段中的 3 段。新测试先确认缺行时拒绝生成，再提供完整尾段记录复核合法末块。

本地 23G90 的三个原始容器分别占 2,382,336、1,284,608、3,584 个 4 KiB 块，合计 3,670,528 块，超过 14 GiB 分区 512 块。自定义小分区仍可用于尺寸合适的其他镜像。分区工具只在容量足够时输出这三份镜像的写入示例。

### 4.3 新建 Data 卷的根目录权限

v0.3.4 的空卷根目录会继承宿主 `umask` 影响下的目录权限。用户态 `9b525ef` 在[新建空 Data 卷](../../hackios-xnu-userland/tools/apfs/annfs-to-apfs.py#L167)时显式设置 `0755`。该变更随 v0.3.5 正式版发布，v0.3.5-g48.1 仍使用旧脚本。通用 [mkapfs.py](../../hackios-xnu-userland/tools/apfs/mkapfs.py#L131)只对卷根按位补入 `0755`，保留已有额外权限和子项权限。

用两版程序创建并解析 14 个 8 MiB 合成容器。新建空卷的根 inode 2 均为 UID 0、GID 0，权限读数如下。另用带子目录的树验证，子目录 `0700` 和文件 `0600` 均原样保留。

| 宿主 `umask` | `077` | `027` | `022` | `002` | `000` |
| --- | --- | --- | --- | --- | --- |
| v0.3.4 空 Data 根目录 | `0700` | `0750` | `0755` | `0775` | `0777` |
| `36627b4f` 空 Data 根目录 | `0755` | `0755` | `0755` | `0755` | `0755` |

[转换脚本](../../hackios-xnu-userland/tools/apfs/annfs-to-apfs.py#L146)识别到已有 APFS 且未要求重新格式化时直接返回。[启动初始化](../../hackios-xnu-userland/userland/src/boot/init_mount.inc#L326)只为缺失目录设置权限。升级系统后，存量卷根目录仍可能保留 `0700`，影响其他用户遍历。[旧 ANNFS 迁移](../../hackios-xnu-userland/tools/apfs/cmd_annfs.c#L344)会从源目录恢复权限，需与新建空卷分开判断。以上样本没有经过真实缩容、挂载、刷写和开机。

本地复验脚本及同名读数保存在 `docs/analysis/local/w7-layer-review/`。从工作区根目录用 `python3 -B` 分别运行 `loader-window.py`、`issue58-tail.py` 和 `data-mode.py`，依次复查内存布局、合成分区与空卷权限。

### 4.4 反馈设备的终态和日志覆盖（2026-12-27）

[#58 补充的真机结果](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/58#issuecomment-8121166377)显示当前设备使用 16＋104 GiB 布局。用户复核了主表的 37 个有效分区，未发现起止倒置或重叠。本例应排除 §4.2 的超额反例。默认启动已打开 `annibale` 卷，随即有序关机。降低 GPU 初始化级别后出现的异常需要单独分析。

挂载 `/annibale` 由启动卷上的 [stage0](../../hackios-xnu-userland/userland/src/boot/stage0.c) 执行。它在执行辅助卷的 `init` 失败时也会请求关机。仅凭挂载成功和关机意图无法判断是否已进入 [flash_root](../../hackios-xnu-userland/userland/src/boot/init_mount.inc)。还要检查系统卷、切根、Cryptex、相机资源绑定、Data 和启动脚本各阶段。

[一次性启动入口](../../hackios-xnu-kernel/xnuloader/loader_06_usb_entry.inc)旧实现收到关机意图后再次刷新串行日志，覆盖了已暂存的内核快照。内核 `29bcc851` 在 USB 连接时保留原快照。启动器仍使用原有缓冲区容量，显式请求串行日志仍会替换快照。[宿主回归](../../hackios-xnu-kernel/tools/tests/test-loader-poweroff-log.py)检查了 64、65,536 和 1,835,008 字节的模拟内核日志，最大样本在关机分支前后同为 1,835,067 字节，尾行完整。

[启动失败记录](../../hackios-xnu-userland/userland/src/boot/boot_failure.h)仅在阶段异常时写入固定阶段名与错误码或失败计数。`stage0.jobs`、`stage0.xpc` 和 `init.data.prepare` 出现后仍可能继续启动，需结合后续阶段判断。宿主验证覆盖日志写入失败时保留原错误码，详见[系统卷](../../hackios-xnu-userland/tools/tests/test-flash-root.py)和[数据卷](../../hackios-xnu-userland/tools/tests/test-init-data-mount.py)回归。现场复验要使用包含新启动器、启动卷和辅助卷的同一构建。尚未取得该台 1 TB 设备的新阶段记录。

[恢复工具](../../tools/k90auto/recover-loader.py)原先将 `poweroff-usb` 归入未知状态，先请求串行日志，仍会覆盖启动器保留的内核快照。现先取出 `poweroff-usb.log`，成功后再请求并保存 `poweroff-usb-serial.log`。首次取出失败时立即停止。此状态无法确认内核静默，工具保存后返回非零，不发复位或切槽命令。[模拟回归](../../tools/k90auto/tests/test-recover-loader.py)检查了成功和失败两种命令顺序。
