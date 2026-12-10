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
