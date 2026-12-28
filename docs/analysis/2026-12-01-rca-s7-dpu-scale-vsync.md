# S7 DPU 硬件缩放与 vsync 根因排查（2026-12-01）

S7 的 12 月 1 日分析覆盖 DPU 12.0 的缩放、截图格式与 vsync。12 月 5 日在 K90 上验证了两种截图几何，并按同开机时长比较主屏和 App 资源库翻页。

## 1. 结论（已定因：主路径完整、截图条纹定案。vsync 缺硬件事件为架构缺口）

DPU 缩放主路径已实现：单层全屏帧复制到 splash A/B 槽，QSEED3LITE 做 1206×2622→1156×2510 硬件缩放（`MiniFramebufferDpuScale.inc:2-11`、`:175-229`）。`fb_threads` 并行复制接入同一行分片 helper，批 23 实测均值 2.69 ms（`MiniFramebufferRows.inc:207-250`、`:483-549`，helper 结构经主会话逐字核对）。截图条纹根因定案：驻留旧 xnuloader 缺 `KERNEL_LIVE_MAGIC6` 仍按启动几何误读缩放源，批 21/23 像素差重解释均支持。vsync 现状：硬件翻页靠 CTL_FLUSH 清除轮询，用户态 `kFBNotifyVSync` 按 refreshHz() 用软件定时器触发，缺面板硬件 vsync 事件（`MiniFramebufferFlip.inc:233-253`、`:289-305`、`MiniFramebufferUserClient.inc:88-134`）。

## 2. 现象与已有记录

内核→loader→主机工具链源码层已连通（`loader_return.c:90-120`/`:541-575`、`MiniFramebufferDpuScale.inc:338-346`、`loader_04_fault_payload_nvram.inc:594-665`、`loader_06_usb_entry.inc:706-714`/`:823-830`、`run-auto.py:421-434`、`shotraw.py:27-90`）。

## 3. 复核依据

MiniFramebufferDpuScale.inc 的 QSEED3LITE 配置。MiniFramebufferFlip.inc。批 21/23 对照

## 4. 推测

`scanout_pa` 在 flush 后立即发布严格说指向下一帧 buffer。实时几何没有序号或双读一致性协议，模式切换瞬间存在配错地址与几何的低概率窗口（推测，影响截图正确性边缘场景）。

## 5. 已排除的原因

「缩放/并行复制未实现」——已落地并实测，排除。截图条纹旧解释——像素差重解释定案为 loader 几何误读。

## 6. 面板刷新事件

两组开机日志在 200 ms 内分别看到 INTF1 帧计数增加 24 和 25，INTF2 保持为零。用户态 vsync 通知仍由每连接的定时器发出。锁存记录里的 INTF 帧号可核对间隔，核对通知相位仍需要面板刷新事件。

本机设备树为 MDSS 指定电平触发的 SPI 83，INTF1 的 tear 中断区位于 MDSS 偏移 `0x36800`。Linux v6.18 的 SM8750 描述将命令模式读指针分配给 INTF1 tear 中断位 2，命令模式编码器注册这个来源。需在现行 loader 设置下验证实际事件频率及与帧计数、通知时刻的对应关系。[SM8750 接口表](https://github.com/torvalds/linux/blob/v6.18/drivers/gpu/drm/msm/disp/dpu1/catalog/dpu_12_0_sm8750.h) · [命令模式编码器](https://github.com/torvalds/linux/blob/v6.18/drivers/gpu/drm/msm/disp/dpu1/dpu_encoder_phys_cmd.c)

## 7. 主屏与 App 资源库同龄对照

三组均使用 `1206×2622` 画布、两个绘制线程及 120 Hz 设置。软件组和 DPU 整帧组的亮度为 27.234 nits，按行复制组为 30.830 nits。从启动命令后 140 秒开始，每 5 秒执行一次 300 ms 横向手势，每次记录 38 个移动事件。截图逐步确认前三段为普通主屏翻页，第 4、7、8 段分别为首次进入 App 资源库、退出、再次进入。第 5、6 段停在库内。

此前 DPU 将整幅源图拷入交替使用的两个显示缓冲区。改后复用软件绘制已有的行校验与缓冲区序号，连续变化行一起复制。缓冲区第一次接收一种像素格式或行距时需要整幅写入。灵动岛的边缘遮罩只作用于刚复制的行。

| 普通主屏三次翻页 | 一拍间隔／有效间隔 | p95 | 行检测与绘制合计中位数 |
|---|---:|---:|---:|
| 默认软件缩放 | 73/78 | 2 拍 | 2.442 ms |
| DPU 整帧复制 | 0/39 | 7 拍 | 15.457 ms |
| DPU 按变化行复制 | 73/77 | 2 拍 | 0.543 ms |

App 资源库进、出、再次进入三段，软件、DPU 整帧、DPU 按行复制分别有 21/21、19/22、19/20 个间隔达到三拍。按行复制的首次和再次进库首帧锁存分别为 173.20 和 147.36 ms，软件组为 177.67 和 45.83 ms。三组首段邻近 30 秒内，两个 CPU 域的最高温度分别为 46.5／50.4、46.1／48.0、43.8／46.1 °C。日常载荷继续使用软件缩放。资源库全幅变化时仍需降低拷贝与首次提交耗时。

## 8. 截图与回归

| 捕获路径 | 像素尺寸 | 行距 | 原始字节数 |
|---|---:|---:|---:|
| 默认软件缩放 | 1156×2510 | 4624 B | 11,606,240 |
| DPU 的两组载荷 | 1206×2622 | 4864 B | 12,753,408 |

两种行距都与 loader 报告和原始文件长度相符。两个 DPU 载荷相同阶段的十张截图按行比对，裁剪区内没有任何一行超过 80% 的像素相差至少 35 级。另在同一次开机打开设置和相机预览，再回主屏，已校验返回后的截图几何与进程状态。实屏的亚帧变化仍需外部观测。

测试脚本曾把线程回溯末尾的数字解析为时间戳，导致运行中的设备被判为停帧。修复后重放原快照，末帧与最新 Mach 时刻相差 0.529 秒。模拟输入事件比末帧晚 22 秒时，停帧保护仍会触发。正式的按行复制读数来自修复后的重跑。

## 9. 同一份像素的格式切换

12 月 5 日在软件缩放路径验收内核 `8e5f0cbd` 的行缓存修复。诊断启动镜像在 init 交接给 launchd 前运行显示用例。两个 IOSurface 共享像素和几何，分别声明 BGRA 与 `l10r`。测试结束后，init 继续启动系统桌面。桌面进程与默认网络路由均通过检查。

七个连续交换依次提交 BGRA、重复 BGRA、切换为 `l10r`、重复 `l10r`、切回 BGRA、修改第一段像素、再修改第二段。扫描输出缓冲区依次为 1、1、0、0、1、0、1。两次同格式重复都跳过绘制，两次格式切换都重画全屏，最后一个缓冲区保留了两处修改。

每步各采一张 1156×2510、行距 4624 字节的 BGRA 原图。逐行核对避开灵动岛和色带滤波边界的 2,691,168 个像素，七张图的三个颜色通道全部符合预期。同格式重复的整图字节一致，切回 BGRA 后也与第一张完全一致。原图检查可用 [check-format-scanout.py](../../tools/k90auto/check-format-scanout.py) 重跑。

<a id="10-桌面实体屏中央竖缝782026-12-27"></a>

## 10. 跨应用实体屏中央竖缝（#78，2026-12-27）

[用户反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/78)中，实体屏正中有带折射感的竖线。主屏、锁屏左侧页面、Safari 网页、照片和第三方应用均可见，K90 Remote 和隔空播放到 Mac 时均未见。[直出镜像](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDirect.inc#L882)复制的是面板缩放之前的源表面。实屏中线同时经过双显示管线的交界和面板 DSC 分片边缘，仅凭两份远端画面无法确定是哪一级引入差异。

默认桌面将 1206×2622 缩放到 1156×2510。左管线读取源列 0～602，输出列 0～577，右管线读取源列 603～1205，输出列 578～1155。面板 DSC 分片宽 578、高 10。按[当前驱动](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDpuScale.inc#L209)的零初相和横向步长 2187859/2097152 计算，输出列 577 和 578 分别取自源坐标 601.956674 和 603。两者间距比一个步长多 154/2097152 个源像素。

[宿主回归](../../hackios-xnu-kernel/tools/tests/test-fb-dpu-scale.py#L373)逐列对照整幅统一步长，容差为 1/1024 个源像素，同时检查双线性取样用到的相邻列是否落在各自的输入范围内。下表列出需实拍对照的四组尺寸。

| 输入尺寸 | 输出到面板时的缩放 | 实屏对照目的 |
| --- | --- | --- |
| 1156×2510 | 无 | 保留两路混合器及 DSC |
| 1156×2622 | 仅纵向 | 排除水平缩放 |
| 1206×2510 | 仅横向 | 隔离横向滤波 |
| 1206×2622 | 两个方向 | 对照当前桌面 |

[离线中线检查页](../../tools/k90auto/fixtures/panel-seam.html)用一张连续画布显示中灰、深灰、渐变和斜线。轻点画面隐藏工具栏，横向滑动并松手后平移图案。对照同一位置的实屏和远程画面，记录竖线是否随图案位移。[K90 控制](../k90-control.md#11-检查屏幕中线)也可直接全屏显示这四种图案。网页和应用只改变内容，表中四组驱动输入尺寸需另行切换。

### 10.1 奇数宽度的取样边界

[整幅直出和裁剪复制回归](../../hackios-xnu-kernel/tools/tests/test-fb-direct.py)发现一处独立的缺列问题。1205 列的输入映射到 1156 列时，按当前零初相计算，左路末点落在源坐标 601.457579，双线性取样需要列 601 和 602。原先给左路的范围止于列 601。现在按末点的向上取整值计算所需列数。两路只在需要时共用一列输入，输出位置和相位保持不变。

[缩放回归](../../hackios-xnu-kernel/tools/tests/test-fb-dpu-scale.py)逐列检查含 1205 和 1207 在内的八种源宽、两种源高和两种输出切分。日常 1206 宽仍使用左右各 603 列。已复现的奇数宽缺列无法解释全部应用的固定中线。

### 10.2 斜线实拍与直出源帧（W12-1）

两张外拍照片中，多条斜线跨过同一条竖线时发生局部折弯。第一张的连续七条斜线均能看到同向偏移，第二张在前摄区域上、下均可见。远离交界后斜线恢复原走向。用户在中灰、深灰和渐变中未看出接缝。相机焦距、拍摄角度和面板像素间距未经标定，不能直接按照片的像素数调整偏移。

同次开机检查 [K90 控制绘制的图案](../../hackios-xnu-userland/userland/src/apps/control_app_system_vc.m#L221)。1206×2622 BGRA 源帧第 420～1939 行中，中灰、深灰、渐变和斜线与公式逐点相符。横移前后斜线相位从 27 变为 2，中央七列各自同相。第 602 与 603 列之间分别出现 95 和 96 次预期明暗变化，跨行沿斜线方向的错配为 0。交换 2458 显示单层直出，随后 228 帧均直出。原始统计见本地 `docs/analysis/local/w12-control/` 下的 `diagonal.json`、`diagonal-shifted.json` 和 `after-diagonal-path.json`。

### 10.3 活动期 DPU 12.0 寄存器与驱动调整（W13～W14）

W13 在 K90 实机 `1206×2622 → 1156×2510` 直出期间读到 `QSEED3_HW_VERSION = 0x3004`、`QSEED3_DE_LPF_BLEND = 0x3ff00000`。`LM0/LM1` 输出均为 578×2510，`LM1 OP_MODE = 0x80000000`。`DSC0` 和 `DSC1`（`0x0ae81100`、`0x0ae81200`，共享基址 `0x0ae81000`，`0x0ae81400` 未映射）的参数和 RC 量化表逐字一致。该次读回只核对了配置，未测量两路交界处的输出像素。

`vig1` 的 `SSPP_SRC_OP_MODE` 当时为 `0x80000000`。[设备树](data/annibale.dts.gz)声明 `qcom,sde-pipe-order-version = <0x01>` 和 `qcom,sde-has-src-split`。原厂驱动[按位置选择同级右管线](https://github.com/MiCode/vendor_opensource_display-drivers/blob/annibale-w-oss/msm/sde/sde_crtc.c#L2074-L2119)，并[设置顺序位](https://github.com/MiCode/vendor_opensource_display-drivers/blob/annibale-w-oss/msm/sde/sde_hw_sspp.c#L307-L329)。内核 `df79f460` 给右路 `vig1` 和双管线灵动岛的 `vig3` 设置 `BIT(4)`，退回启动态时按快照恢复。

同一提交将整除切分时的双路初相置零，非整除时将右路余量从 Q21 舍入到 S5.15。[原厂寄存器写入](https://github.com/MiCode/vendor_opensource_display-drivers/blob/annibale-w-oss/msm/sde/sde_hw_util.c#L617-L637)和 [Linux 主线实现](https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/msm/disp/dpu1/dpu_hw_util.c#L346-L366)对初相取低 21 位，对步长取低 24 位。掩码无法确定初相有多少位小数。[宿主测试](../../hackios-xnu-kernel/tools/tests/test-fb-dpu-scale.py#L411)按 S5.15 解读旧初相后算出的 1.38 像素偏移仍需硬件验证。

[W14 的 K90 日志](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/78#issuecomment-8126352435)记录 `vig0 op=80000000 init=0/0`、`vig1 op=80000010 init=0/0`。[日志代码](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDpuScale.inc#L376)只在首次配置时打印 `plan` 中的值。它没有从硬件读回这些寄存器，也没有测量实屏。

### 10.4 发布后实屏复测与斜线对照（#84，2026-12-28）

[#84](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/84) 反馈从 `v0.3.6` 升级到 `v0.3.8-bb.1` 并重启后，实体屏中央仍有竖缝。反馈未附新照片或斜线平移结果。`v0.3.7`、`v0.3.8-bb.1` 和 `v0.3.9` 的内核分别为 `f6772ccc`、`6267be2e` 和 `2e41e149`，三版的 `MiniFramebufferDpuScale.inc` 与 `df79f460` 完全相同。主干 `193d91cc` 把双路寄存器写入提取到 `dpu_program_pair`，沿用相同的取样计算。

宿主分别编译调整前的 `e95d3706`、反馈版 `6267be2e` 和主干 `193d91cc` 的缩放代码。用 `AnnPanelPixels` 绘制 W12 的两组斜线，从模拟寄存器读取取样参数。双路模型把取样范围限制在各自的输入列，整幅模型从左路初相连续取样。两者都做双线性插值，最后四舍五入到 8 位灰度。结果见本地 `docs/analysis/local/g54-84/host.json`。

| 1206×2622 输入，输出列 574～581，共 20,080 个像素 | 横移量 27 的差异像素数 | 横移量 2 的差异像素数 | 两次最大灰度差 |
| --- | ---: | ---: | ---: |
| `e95d3706`，假设初相有 15 位小数 | 1,209 | 1,182 | 140 |
| `e95d3706`，假设初相有 21 位小数 | 0 | 0 | 0 |
| `6267be2e` 与 `193d91cc`，初相均为零 | 6 | 5 | 1 |

反馈版与主干在其余三组尺寸下，中央八列均与整幅模型一致。缩放、直出和双图层宿主测试均成功。反馈版的双线性模型未复现实拍中的折弯，模型也未模拟硬件内部滤波、混合器及 DSC 编解码。

### 10.5 保持同一源帧的横向缩放对照

在宿主模拟寄存器上，用 `193d91cc` 的 `dpu_scale_plan` 和 `dpu_program_pair` 对照两种读法。第一组读取完整的 1206×2622 斜线图。第二组从同一帧左右各裁去 25 列，读取源列 25～602 和 603～1180，使横向步长从 `0x216253` 变为 `0x200000`（1:1）。两组的中央源列仍为 602 和 603，行距均为 4864 字节，纵向步长均为 `0x216d8a`，双路各输出 578×2510。模拟结果见本地 `docs/analysis/local/g54-84/crop.json`。

实屏对照需要在驱动内切换取样范围。[单层直出](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDirect.inc#L783)只接收整幅源表面，应用提交裁剪矩形会改走复制路径。只设 `fb_dpu_scale=0` 时，[`fb_direct=1` 仍会启用硬件缩放](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDpuScale.inc#L25)。

实拍时固定亮度和机位，确认两组都在直出，分别记录斜线平移前后的交界。若只有整幅缩放时折弯，优先检查双路水平取样和边缘处理。若横向 1:1 时仍有竖缝，再测 1156×2510 原尺寸。原尺寸下仍可见时，继续核对双路拼接、混合器和 DSC 分片输出。
