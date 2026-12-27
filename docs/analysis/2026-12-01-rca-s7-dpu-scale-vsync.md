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

[用户反馈](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/78)中，实体屏正中有带折射感的竖线。主屏、锁屏左侧页面、Safari 网页、照片和第三方应用均可见，K90 Remote 和隔空播放到 Mac 时均未见。[直出镜像](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDirect.inc#L819)复制的是面板缩放之前的源表面。实屏中线同时经过双显示管线的交界和面板 DSC 分片边缘，仅凭两份远端画面无法确定是哪一级引入差异。

默认桌面将 1206×2622 映射到 1156×2510。左管线读取源列 0～602，输出列 0～577，右管线读取源列 603～1205，输出列 578～1155。原厂面板配置中的 DSC 分片宽 578、高 10。按[驱动配置](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDpuScale.inc#L204)，横向步长为 2187859/2097152，两个初相分别为 45353 和 45199。交界两列的源坐标为 601.978300 和 603.021553，恰好相隔一个步长。

[宿主回归](../../hackios-xnu-kernel/tools/tests/test-fb-dpu-scale.py)对照下表四组几何，覆盖全部 1156 列。每列都与整幅统一步长计算一致，双线性取样需要的相邻列均落在对应管线的输入范围内。该检查无法测出实际硬件滤波和面板分片接合处的亮度。

| 输入尺寸 | 输出到面板时的缩放 | 实屏对照目的 |
| --- | --- | --- |
| 1156×2510 | 无 | 保留两路混合器及 DSC |
| 1156×2622 | 仅纵向 | 排除水平缩放 |
| 1206×2510 | 仅横向 | 隔离横向滤波 |
| 1206×2622 | 两个方向 | 对照当前桌面 |

[离线中线检查页](../../tools/k90auto/fixtures/panel-seam.html)用一张连续画布显示中灰、深灰、渐变和斜线。轻点画面隐藏工具栏，横向滑动并松手后平移图案。对照同一位置的实屏和远程画面，记录竖线是否随图案位移。[K90 控制](../k90-control.md#11-检查屏幕中线)也可直接全屏显示这四种图案。网页和应用只改变内容，表中四组驱动输入尺寸需另行切换。

实屏复验需用同一组纯灰、平滑渐变和跨中线的斜线固定亮度拍摄。平移内容后，若竖线固定在面板中央且仅横向缩放时出现，核对 QSEED 的跨界取样。若无缩放也存在，继续核对两路混合器、显示压缩及面板分片。要确认实体屏成因，仍需有光学对照。

### 10.1 奇数宽度的取样边界

[整幅直出和裁剪复制回归](../../hackios-xnu-kernel/tools/tests/test-fb-direct.py)发现一处独立的缺列问题。1205 列的输入映射到 1156 列时，左路末点落在源列 601.478773，双线性取样需要列 601 和 602。原先给左路的范围止于列 601。现在按末点的向上取整值计算所需列数。两路只在需要时共用一列输入，输出位置和相位保持不变。

[缩放回归](../../hackios-xnu-kernel/tools/tests/test-fb-dpu-scale.py)逐列检查 1156、1205、1206、1207 四种源宽和两种源高。日常 1206 宽仍使用左右各 603 列。已复现的奇数宽缺列无法解释全部应用的固定中线。

### 10.2 斜线实拍与直出源帧（W12-1）

两张外拍照片中，多条斜线跨过同一条竖线时发生局部折弯。第一张的连续七条斜线均能看到同向偏移，第二张在前摄区域上、下均可见。远离交界后斜线恢复原走向。用户在中灰、深灰和渐变中未看出接缝。相机焦距、拍摄角度和面板像素间距未经标定，不能直接按照片的像素数调整偏移。

同次开机检查 [K90 控制绘制的图案](../../hackios-xnu-userland/userland/src/apps/control_app_system_vc.m#L221)。1206×2622 BGRA 源帧第 420～1939 行中，中灰、深灰、渐变和斜线与公式逐点相符。横移前后斜线相位从 27 变为 2，中央七列各自同相。第 602 与 603 列之间分别出现 95 和 96 次预期明暗变化，跨行沿斜线方向的错配为 0。交换 2458 显示单层直出，随后 228 帧均直出。原始统计见本地 `docs/analysis/local/w12-control/` 下的 `diagonal.json`、`diagonal-shifted.json` 和 `after-diagonal-path.json`。

下一组对照保留同一条斜线，先区分原尺寸与横向缩放。若只在横向缩放时出现，再对照源宽 1204、1206、1208 列，检查右路起始列奇偶和左右取样预载。若原尺寸也出现，核对两侧同一混合级的管线顺序和 DSC 分片。[原厂右管线选择](https://github.com/MiCode/vendor_opensource_display-drivers/blob/annibale-w-oss/msm/sde/sde_hw_sspp.c#L307-L329)与启动时的配置有差异，尚需检查图案显示时的实际状态。本轮未变更右路顺序。

### 10.3 活动期 DPU 12.0 寄存器读回与相位／右路顺序修复（W13）

W13 在 K90 实机 `1206×2622 → 1156×2510` 直出活动期执行只读 MMIO 读回，确认 `QSEED3_HW_VERSION = 0x3004`、`QSEED3_DE_LPF_BLEND = 0x3ff00000`、`LM0/LM1` 输出均为 `2510×578`（`LM1 OP_MODE = 0x80000000`），且 `DSC0`/`DSC1`（`0x0ae81100`／`0x0ae81200`，共享基址 `0x0ae81000`；`0x0ae81400` 未映射）全部参数与 RC 量化表逐字一致，排除 `LM` 输出与 `DSC` 分片失配。

读回定位到两处与高通 `annibale-w-oss` 及主线 Linux `dpu_plane.c` 的差异。第一处为 `QSEED3_PHASE_INIT_Y_H/V`（21 位有符号 `S5.15` 定点，`1.0 = 1 << 15`）：旧版 [MiniFramebufferDpuScale.inc](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDpuScale.inc) 将 `Q21` 初相（`0x00b129`、`0x00b08f`、`0x00b6c5`）直接写入该寄存器，使双路整体右移 `+1.38` 像素；`vig0`（`src_w = 603`，`SW_PIX_EXT = 0`）在交界末两列 `x = 576, 577` 越过第 602 列发生钳位，`vig1` 从 `604.38` 恢复原斜线走向，与实拍「斜线在中线局部折弯、远离交界恢复、纯灰与平滑渐变不可见」的现象逐条对应。

第二处为 `vig1` 的 `SSPP_SRC_OP_MODE` 读回 `0x80000000`（`BIT(4)` 为 `0`）。设备树 `annibale.dts.gz` 声明 `qcom,sde-pipe-order-version = <0x01>` 与 `qcom,sde-has-src-split`，原厂 `sde_crtc.c` 对同级双 VIG 右路置位 `MDSS_MDP_OP_SPLIT_ORDER`（`BIT(4)`）。

修复后，[MiniFramebufferDpuScale.inc](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDpuScale.inc) 在对称整除切分（含日常 `1206 → 603+603`、`1204`、`1208`）下将双路 `QSEED3_PHASE_INIT_*` 置零，对齐主线 `dpu_plane.c` 与高通 `sde_plane.c` 默认双线性路径。奇数宽残余相位按 `S5.15`（`>> 6`）编码，避免第 20 位符号溢出。

双路右管线同步补齐 `BIT(4)`（含缩放 `vig1` 与 [MiniFramebufferDirect.inc](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniFramebufferDirect.inc) 双管线灵动岛 `vig3`），并在退回启动态时按快照恢复。宿主回归 [test-fb-dpu-scale.py](../../hackios-xnu-kernel/tools/tests/test-fb-dpu-scale.py) 与 [test-fb-direct.py](../../hackios-xnu-kernel/tools/tests/test-fb-direct.py) 已覆盖验证，实体屏斜线实拍复验待下一轮 K90 构建验收。
