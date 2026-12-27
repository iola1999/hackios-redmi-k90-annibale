# M12 软件解码覆盖与线程开销根因排查（2026-12-01）

跟进：docs/backlog/multimedia.md M12。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/m10/notes.md` M12 节（已确认 9/推测 4/缺口 5）。

12 月 5 日，本地 160×96 H.264 High 短片在 K90 上以硬件会话解出 12/12 帧，首末帧均有图像，丢帧、空帧及像素错误均为零。此回归覆盖 1 秒本地片段。应用原片持续播放仍待验收。

## 1. 结论（部分定因）

同一 H.264 输入在旧版软件请求与后续 Iris 硬件会话中各产生 30 帧，按 PTS 对齐后逐帧像素校验一致。同一构建、同一电池温度的 160×96 短片已取得请求方式、进程耗时和客户端 CPU 对照，见第 14 节。系统解码服务开销和持续播放仍待测量。23G90 的独立 VP9 会话和 Safari 播放均未取得帧，见第 15 节。

## 2. 现象与已有记录

H.264 端到端验证记录在批文档；VP9 开关属性与注入库现状见 notes 出处。

## 3. 已有记录

软件与硬件是否被选择应由实际解码会话的属性和帧输出判断。仅注册类型无法确认目标进程已选中有效解码器。[视频解码分析](2026-11-05-video-decode.md)

### 同输入跨构建像素对照

cd11-safe-reflection 与 cd28-iris-production 的 manifest 均在 `pack.diagnostic_samples` 登记 `/bin/h264.mp4`，完整 SHA-256 相同（前缀 `ce02161860e2badb`）。320×192 样本的 30 个 PTS 可一一对应，`probe-software-h264.txt` 和 `probe-hardware-h264-first.txt` 每帧的 FNV1a64 全部相等。两侧均输出 2,764,800 字节，回调错误、丢帧和空帧均为零。

| 会话 | 选择与结果 | 原生探针总时长 |
|---|---|---:|
| cd11 H.264 软件请求 | software=1，硬件属性查询返回 -12900，hardware=-1 | 6,845 ms |
| cd28 H.264 硬件首次、再次 | require_hardware=1，hardware=1，分别完成 30 帧 | 1,289 / 273 ms |
| cd11 HEVC 软件请求 | 320×192，30 个回调、30 帧有效输出，software=1，hardware=-1 | 413 ms |

时间取自两轮 `run/probe-results.jsonl`，包含进程与会话启动。软件行确认请求方式和像素结果，属性查询未给出实际硬件状态；硬件行有明确的会话属性。这些跨版本数据尚不能换算当前版本的加速比或持续播放功耗。

## 4. 推测

软解吞吐可能受 CPU 频率档位影响（推测，依据为 P22 频率结论），真机判据为 swdec1 对照。

## 5. 已排除的原因

「软解完全不可用」——H.264 验证排除。

## 6. 修复方向

iris 硬解扩展 vp09 注册（只描述不实现）。

## 7. 缺口与所需条件

缺口 5 条见 notes；真机一轮 swdec1：同一样本 `--software`/`--require-hardware` 对照测吞吐/CPU/冷启动。

## 8. 轮次与产物

轮次设计见 notes §4.3；notes：`out/rca-2026-12-01/m10/notes.md`。

## 9. 12 月 2 日 CiliCili 和静默短片对照

trio3 启动后，用户在 21:29 左右看到 CiliCili 视频闪烁。同一窗口内 bili 和 videocodecd 均在运行。保存的截图拍摄于退出应用之后，无法把某一次闪烁与某一帧对应起来。

Iris 的会话 4、5 和 6 先后正常关闭。会话 7 收到 1280×720 的流参数后，固件请求至少九个输出缓冲区。驱动提交九个，随即收到固件会话错误 `0x04000003`。videocodecd 的首个输入请求返回 `EIO`，关闭请求也失败。此时驱动报告四个解码槽位全部保留。

| 同一时段的无声对照 | H.264 | HEVC Main10 |
|---|---|---|
| 软件解码 | 15 帧按 PTS 与主机 NV12 参考图像逐帧相符 | 15 帧交付，默认与软件路径共同的 12 帧逐帧相符；主机 10 位转 8 位的参考图像与设备不同 |
| 默认选择 | 12 帧按 PTS 与主机逐帧相符，实际硬件属性未知 | 12 帧交付，回调错误与丢帧均为零 |
| 要求硬件解码 | 创建会话返回 `-12911`，零帧 | 创建会话返回 `-12911`，零帧 |

`iris_hfi_session_close` 在固件错误后保留 DMA 缓冲区。四个槽位都被占用后，`iris_ioctl_open_session` 无法再分配槽位。这个结果解释了随后两个独立短片的硬解失败。前面三个槽位各自最初遇到什么错误，现有记录无法还原。[设备接口](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_iris.c) · [会话关闭](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_iris_hfi.c)

会话 7 的固件错误码只说明该会话无法继续。当前驱动按固定八份计算并声明运动矢量缓冲区，输出缓冲区数量可随视频调整。原厂对照记录和 Linux Iris 3.x/4.x 的实现均按输出最低数量计算运动矢量缓冲区。此次日志没有进一步的固件错误文本，该差异与画面闪烁的关系仍待确认。[原厂缓冲区核对](2026-11-11-multimedia-validation.md) · [Linux Iris 缓冲区计算](https://github.com/torvalds/linux/blob/master/drivers/media/platform/qcom/iris/iris_vpu_buffer.c) · [固件会话错误处理](https://github.com/torvalds/linux/blob/master/drivers/media/platform/qcom/iris/iris_hfi_gen2_response.c)

## 10. 红果短剧加载页

22:05 的两张截图分别显示第 3 集和第 4 集。两集都已加载封面和交互控件，画面中间持续显示加载指示。红果主进程 Eggplant 在整个窗口内存活。

红果的 HTTP 解析器记录一笔请求的文件大小为 2,942,004 字节，读取位置为 2,505,265 字节。两张截图之间持续建立的 TCP 连接合计又收到 146,230 字节。连接统计没有区分视频、封面和应用其他请求。

在加载期间，系统尝试创建 HEVC 解码器。解码对象创建成功，启动时四个槽位仍被占用，VideoToolbox 返回 `-12911`。红果更早的日志也记录过创建自带 ByteVC1 解码器。现场没有该解码器成功交付首帧的记录。已知的系统硬解故障会影响这条播放路径，仍需在硬解可用时复看同一集。

本轮统一日志在 22:03:19 前记录过 Chromium TLS 连接关闭。两张加载页同一窗口内，媒体连接完成了 TLS 1.2 握手，HEVC 解码仍在启动时报错。

USB 临时开机进入 `btearc1` 后，用同一 H.264 和 HEVC Main10 样本再次请求硬解。两种格式各交付 15 帧，报告硬件解码成功，无回调错误、空帧和丢帧。各自的软硬解输出按 PTS 逐帧相同。本轮只改动蓝牙驱动，清空解码槽发生在重启时。红果与 CiliCili 的同片复播仍待验证。

## 11. Iris 运动矢量缓冲区按首个 PSC 扩容

两段 1280×720、60 帧的无声 H.264 片源在同一载荷测试，首个 PSC 要求的输出数量分别为 6 和 10。要求 10 个时，固件已收到 10 个 DPB 和 10 个 RAW 输出缓冲，但明确报告 `num of col buffer not enough. host 8 < fw 10`。此后失败会话保留了一个槽位。用仅调整 COMV 数量及容量的诊断载荷复测，同一片完整输出了 60 帧。

正式内核在首个 PSC 要求超过初始八份时，按编码尺寸和固件数量分配新的 COMV 缓冲。收到与旧映射匹配的 `RELEASE_DONE` 后回收旧页。irispsc1 实测记录了 10 份、4,915,200 字节的新缓冲以及旧缓冲的归还通知。修复后原失败片、对照片和 H.264／HEVC Main10 基线分别输出 60、60、15、15 帧，逐 PTS 与软件参考相同，四个会话均关闭并复用同一槽位。

宿主的 HFI 对照还覆盖 9 和 16 的缓冲区请求。12 月 3 日在仍运行 `simboot1` 的设备上，用无音轨短片按 ref3、ref8、ref8 的顺序复测。三次均为 `hardware=1`，各输出 60/60 帧，按 PTS 与软件参考一致，无回调错误、丢帧或空帧。同一槽位三次建立新会话并正常关闭。测试输入已清理，设备留在原载荷。红果与 CiliCili 原视频再次播放仍待验收。

宿主回归让生产关闭路径连续遇到 CLOSE 超时和上一笔请求的过期确认。测试确认每次都保留槽位与内存，直到收到匹配确认才释放。随后同一宿主槽可重新打开，使用新的固件会话编号。测试用模拟回复，不验证目标固件是否接受重复 CLOSE，也未覆盖系统级固件错误。

运行中收到固件 PSC 后，固定尺寸 ABI 继续拒绝同会话重配置。驱动允许该会话经匹配的两端口 STOP、CLOSE 和 TLB 同步释放旧 DMA。宿主测试覆盖无确认、错误确认、旧会话迟到回包及并行会话；237 项 HFI 会话测试和 24 项诊断测试通过。静默真机使用同一会话提交合成 AVC，切换尺寸的 AU31 返回 `EOPNOTSUPP`。旧会话双端口 STOP 和 CLOSE 均收到匹配确认。新会话解出 30 帧并正常关闭。该窗口未见 RAW 或独立 info 分支必有的拒绝日志，符合原先没有单独记录的 BITSTREAM 尺寸变化拒绝分支。内核现对该分支按会话输出一条日志；回归确认正常解码、RAW 和 info 标记不输出此行。下一次健康静默开机可用此行确认原测试的拒绝来源。

## 12. 红果全屏与横向 framebuffer 分配

12 月 3 日保留的 `hung-held.log` 中，backboardd 的横向 `2622×1206` BGRA framebuffer 分配失败覆盖 00:16:40.633 至 00:16:53.017。驱动同时读到 `1206×2622` 的 IOSurface，并按不含旋转的尺寸规则拒绝。保留区间里有 1487 条可识别的分配失败记录、1343 条形状拒绝记录，以及各 1487 个唯一的 `ctl_flush` 锁存和显示完成序号。仍缺新画面和输入响应读数，快照也未捕获 Iris 解码会话或 GPU 停转标记。

用户报告点全屏前已经无法正常播放。应用播放异常和全屏时的图形分配分别验收。[故障日志保留入口](../../tools/k90auto/recover-loader.py#L161-L166)

宿主原生 Metal 对照确认横向逻辑纹理可以导入竖向物理 IOSurface，四角像素用于检查转置方向。早期候选记录单采样 resolve blit 后过早释放目标；现行候选在记录旋转写回后释放。撤回该变更会复现写回命令数不足。

无 draw 的真实多采样 pass 也需要 resolve。原生 Metal 的 clear-only 与 load-only 对照各核对 247 个像素；旧候选在这类 pass 中直接旋转写回。现行 Metal 编码器在结束时为这类旋转目标记录 resolve，再记录旋转写回。AIR 的 `air_metal_clear.inc` 先定义 resolve 函数，再定义 clear 入口；`air_metal_render_draw.inc` 在 draw 定义前包含它，继续复用同一个 resolve 函数。生产 work 同时持有颜色和 resolve 纹理，资源随命令缓冲完成后释放。

- [旋转宿主回归](../../hackios-xnu-kernel/tools/tests/test-metal-rotation-resolve.py)覆盖 32 组记录与持有条件、无 draw resolve，以及旋转和普通目标的 Load／Clear／DontCare。普通 pass 仍在首个有效 draw 前记录 clear；没有有效 draw 的 clear-only pass 在 `endEncoding` 记录一次。夹具调用生产 clear 与结束方法，以标记模拟通过校验的 draw；未执行完整 draw 参数校验。撤回无 draw resolve 或旋转 load 均导致断言失败。
- [提交与完成回归](../../hackios-xnu-kernel/tools/tests/test-metal-completion.py)通过 15 个用例、6 个故障变异及 TSan 正反对照。模拟旋转 store 拒绝后，后续工作停止，已提交工作仍等待 fence，命令缓冲以 `Error` 完成。宿主检查覆盖生产代码的顺序及拒绝返回，未测 A830 实际提交拒绝。普通格式 94、BGRA8、纹理视图、IOSurface 别名与 AIR 反射回归通过。
- 用当前共享源码在隔离目录编译并链接两份 iPhoneOS 26.0 `arm64e` 库。Metal 从两份生产 Objective-C 源码重建，AIR 用现有 Ninja 参数重编 `air_metal.c`，复用已构建的 Mesa 静态依赖后重链接。依赖清单确认引用了共享候选的 clear、draw 与 copy 文件。两库的架构、安装名和临时签名通过检查；Metal 保留 `rwa_texture_rotate` 动态查找，AIR 导出该符号及 `rwa_render_clear`、`rwa_compute_get_reflection`。该隔离构建阶段验证到动态库链接。

此前的静默配对在 K90 的 Adreno 830 上使用同一探针，早于本节两项 resolve 修复。普通 48×80 IOSurface 在两份载荷上均通过；转置用例在原驱动导入时返回空纹理，候选以 48×80 存储正确导入 80×48 逻辑纹理，完成渲染并读回预期的四角像素。该结果覆盖转置导入和写回。该早期候选的启动快照记录了两个不同的 SpringBoard shell PID，未通过留机巡检。

12 月 3 日另做两轮静默冷启动。两轮使用相同内核、启动卷及 `modem=0`，并关闭扬声器和触觉。读回辅助盘 747 个条目，确认文件内容仅有三处差异，分别为 Metal 驱动、AIR 库及 `AnnibaleMetal.bundle` 的可执行文件。相关压缩属性也随二进制内容变化。

| 载荷 | 桌面巡检范围 | SpringBoard shell 与 GPU |
|---|---|---|
| 对照 | 启动后 24.4～75.9 秒，11 张截图 | 同一 PID。记录 2041 次 GPU 提交，未见停止提交 |
| 现行候选 | 启动后 24.0～75.3 秒，11 张截图 | 同一 PID。记录 1808 次 GPU 提交，未见停止提交 |

两轮均进入健康桌面。现行候选完成本次静默冷启动验收。横向 framebuffer 仍待原应用验收；竖屏清屏模式的后续结果见第 16 节。

在现行候选运行时，只读检查确认红果仍已安装。旧记录仅有集数序号和加载失败，缺少可定位并复播的固定视频。播放验收停在片源确认，本轮未启动红果。

## 13. Iris 多切片样本的提交长度

长度域为 2 字节的 1080p AVC 样本含 4,061 个 NAL 单元。每个长度域转成 4 字节 Annex B 起始码后都多出 2 字节。旧插件分配固定 1 KiB 余量，送入 Iris 前就拒绝了这帧。用户态 `5f11e60` 按转换后的长度分配，并计入本帧实际附加的参数集。[生产实现](../../hackios-xnu-userland/userland/src/inject/videotoolbox_iris.c)

HFI 需预留 512 字节，有效提交上限为 4,193,792 字节。使用正常编码的 AVC 连续帧验证了短长度域、4 字节长度域、带 38 字节前缀及后续无前缀样本。等于上限的输出与参考字节一致，超出 1 字节时插件返回 `BadDataErr`。Iris、解码和播放器的宿主测试均成功，arm64e 插件已链接并验签。原应用、真实硬件解码和连续播放仍待验收。[边界测试](../../out/m1-multislice.fiFm8DTH/size-cases-final.log)

同次设备测试使用正常编码的 2 字节长度域样本。客户端读到 2,748,168 字节，硬件解码属性为 1，但首帧回调返回 `-12909`，无输出帧。客户端加载了候选库，日志缺少候选的 create/start/decode 记录，因此本轮无法确认实际会话选用了候选实现。[真机单帧日志](../../out/m1-singleframe.q2qahetk/run.log)

在同次系统直接调用项目的 Iris 解码接口，两份正常编码的 1080p 素材分别开启新会话。低切片素材含 86 个媒体 NAL，输出 3,110,400 字节 NV12，行宽 1920，像素摘要与 FFmpeg 一致。4,061 个 NAL 的样本返回 `IRIS_FRAME_CORRUPT`，无有效输出。用户态长度修复保证转换后的数据完整，高切片失败还涉及驱动或固件处理。两个会话均已关闭。[低切片对照](../../out/m1-iris-frames.mpg_ee8a/low2.annexb.log) · [高切片对照](../../out/m1-iris-frames.mpg_ee8a/high2.annexb.log)

## 14. K90 同一构建的 H.264 短片对照

用同一段 160×96、12 帧、1 秒的 H.264 High 无声短片，在同次开机交替启动软件请求和硬件请求各三次。六次采样的电池温度均为 34.55 °C。每次交付 12 帧、276,480 字节，按 PTS 对齐后全部 NV12 帧的 FNV1a64 一致，空帧、丢帧和回调错误均为零。

| 请求 | 墙钟时间，按运行顺序（ms） | 客户端 user + system，按运行顺序（ms） | 会话硬件属性 |
|---|---|---|---|
| 禁用硬件 | 431.447、158.431、145.833 | 70.607、75.740、69.031 | 查询返回 −12900，属性未知 |
| 要求硬件 | 266.813、181.535、168.575 | 64.302、79.359、75.412 | 三次均为 1 |

墙钟覆盖进程启动至退出，包含打开文件、建会话、解码、图像校验与清理。CPU 取自对探针子进程的 `wait4`，系统解码服务单独运行。两种模式各自的首次运行耗时最长，软件请求先执行。本次未重置系统缓存，持续播放吞吐、系统服务 CPU 和音画同步仍待测量。

## 15. K90 的 VP9 会话与 Safari 播放

使用常规编码的 160×96、12 帧 VP9 Profile 0 无声 MP4。AVAssetReader 能读出 `vp09` 轨道。默认、禁用硬件和要求硬件三种 VideoToolbox 请求均在创建会话时返回 `-12906`（`kVTCouldNotFindVideoDecoderErr`），输入提交、回调和输出均为零。AVPlayer 播放位置到达 1 秒并报告结束，像素输出仍为零。

同一 Safari 页面先后播放 H.264 对照与 VP9。H.264 自然结束，视频帧回调记录 12 个时间点，取样画面有 12 个不同的校验值，尺寸为 160×96。VP9 返回 `NotSupportedError`，媒体错误码为 4，输出尺寸 0×0，未收到视频帧回调。页面和片源在设备回环接口提供。

旧应用库查找的预注册入口不在 23G90 的导出表中。独立测试进程使用系统库的实际导出入口后，加入逐会话 VP9 选项前后都返回 `-12906`。在应用初始化阶段调用实际入口的候选导致 Safari 启动退出，崩溃报告显示媒体注册表在进程初始化中创建。已撤回该候选，并从源码移除原先无效的预注册调用。最终库已在 K90 通过 Safari 启动回归。H.264 播放至结束，系统呈现 12 帧，页面帧回调取到 11 个不同画面；VP9 仍返回错误码 4、零帧。

## 16. 红果推荐流的旧版 AIR 着色器

12 月 6 日，红果推荐流的进度条在动，视频停在同一画面。两张基线截图的中央区域中，180 万个 RGB 分量只有 629 个变化。`Eggplant` 的 Metal 日志显示 `texture_vertex` 与 `nv12_rgb` 创建管线失败：片元模块使用 LLVM bitcode 版本 1，旧 AIR 读取器要求版本 2 的字符串表。

应用的两份 metallib 共提取了三个模块。旧库拒绝读取 `processor.metallib` 的 `pro_nv12_rgb` 和 `pro_texture_vertex`。AIR 库现接受版本 1 的符号表、旧元数据和 GEP 记录，并从带类型的指针读取省略的缓冲区地址空间。旧版纹理采样内联状态沿用现有采样器绑定，按该调用格式补默认的最小 LOD。

- [宿主回归](../../hackios-xnu-userland/tools/air/test-air-legacy.py)覆盖合成版本 1 模块及 Metal 1.0 编译的双纹理片元。应用的三个模块均可转成 NIR。`reader-check.sh` 的三份差异都来自 `--ll` 省略的参数属性；另行对齐属性和格式后，指令及元数据与 `llvm-dis` 一致。现代采样、MSAA 读取和 Weather VFX 的宿主检查也成功。
- 系统样本的 456 个模块均可读取，321 个可独立转成 NIR。余下 135 个都在 `air.visible` 阶段被拒绝，属于供链接使用的库函数；这组读数未覆盖实际链接或渲染。
- K90 候选使用同一内核和启动卷，蜂窝关闭。两个候选轮中，红果实际调用的 `nv12_rgb` 均创建成功并被复用。最终轮同一集相隔约 9 秒的两张截图显示不同镜头和字幕，期间相邻采样的中央区域有 89.35%～93.19% 的 RGB 分量变化超过 8 灰阶。首轮 BMF-SR 报告 `vrsrlut is nil` 后仍能看到画面。
- 首次正片复测中，`ui.py open` 的三次解锁请求均超时。截图和 AX 树已显示桌面，SpringBoard 的确认随后才出现在日志里。下一轮等桌面和 Wi-Fi 就绪后再操作，解锁确认正常返回。
- 同载荷经 Wi-Fi 从推荐流进入第 1 集，两张截图显示不同镜头。切换竖屏清屏模式后，取样先显示双指放大提示，提示消失后画面和字幕仍在变化。退出清屏后互动控件恢复，随后返回推荐流和系统桌面。
- 正片的 `episode-a.png` 可见一条贯穿画面宽度的横向接缝，同一对照的 `episode-b.png` 未见同样接缝。USB 截图读取活动扫描缓冲，缺少冻结副本；仅凭这组截图还无法定位接缝出现在合成、截图读取还是更早阶段。横屏输出、指定原片复播、帧率及音画同步仍待验。

### 留机复测

`reuse-hongguo-silent-check` 经 Wi-Fi 复播同一部剧的第 1 集。推荐流、正片和竖屏清屏的成对截图里，画面中央分别有 95.80%、84.26%、97.94% 的像素变化超过 8 灰阶。第 2 集暂停后同区域的两张截图一致。

- 正片与清屏的部分 USB 截图再次出现横向接缝，见本轮 `hg-controls.png` 和 `hg-clear-a.png`。另一路内核录屏以最高 10 帧／秒采了 44 帧，缩略图中未见同样接缝。两次采集未覆盖同一时刻，面板是否出现接缝仍待直接确认。
- 本片的菜单提供清屏播放。进入和退出均保持竖屏，本轮未触发横屏。录屏上限由采集工具设定，未测内容帧率或音画同步。
- 静默试验明确设置了 `annibale_speaker=0`。随后 `reuse-hongguo-audio-restored` 以相同内核和辅助盘恢复默认扬声器，保持 `modem=0`。真机重新发布 `/dev/annibale-audio`，两个 AudioReach 播放图启动成功，318 个 PCM 周期全部完成，驱动未报告完成错误。该读数来自启动后的系统音频，红果扬声器实听待复核。
- 在同轮经 Wi-Fi 复播红果推荐流。`hg-audio-play-b.png` 和 `hg-audio-play-c.png` 中的镜头不同，两张截图各有横向接缝。返回桌面后，驱动报告该段写入 24.00 秒 PCM，其中 21.48 秒有声音样本，峰值为满幅的 13%。AudioReach 累计提交和完成各 1647 个周期，完成错误为 0。SpringBoard 与 backboardd 的 PID 未变。现有采样覆盖驱动输出，扬声器实际响度和音画同步仍待验证。

### 同一窗口对照 USB 截图与扫描帧

`reuse-desktop-cmcc-settled` 留机轮经 Wi-Fi 播放红果《她执锋他藏刃》第 1、2 集。第 1 集可暂停后继续播放，竖屏清屏可进入和退出。安装包在 iPhone 上只声明竖屏，横屏声明仅适用于 iPad。本次未触发横向 framebuffer。

- 第 1 集两段逐帧录制分别取得 49 帧和 38 帧，各约 2 秒。未检测到中部黑带或整屏黑闪；隔帧检测的命中仍需按内容区分。报告未匹配到 GPU 分配或提交错误。这些样本不用于估算片源帧率。
- 第 2 集同一窗口采到 14 张 USB 截图与 104 帧内核扫描缓冲。`usb-10.raw` 在 1129 行附近出现接缝：上半匹配第 80 帧，下半匹配第 82 帧，两帧相差 94.55 ms。按一整帧匹配的平均误差为 3.54 灰阶，分段后为 0.57。
- loader 直接暂存扫描缓冲地址，USB 分段发送时该缓冲可以被复用。这张截图内的接缝来自不同帧。当前还没有确认实际面板是否也出现类似接缝。[同窗口采集入口](../../tools/k90auto/README.md#9-内核逐帧录屏与拼接检测)
- 第 1 集测试回到桌面后，驱动报告写入 114.58 秒 PCM，其中 109.18 秒含声音样本，峰值为满幅的 82%。AudioReach 累计提交、完成各 6193 个周期，错误为 0。实际出声、响度和音画同步待测。

### 日常载荷下的画面与音频复测

12 月 7 日复用 `reuse-wifi-msi-global-known-restore` 的运行态。在红果推荐流播放《铁牛我的东北老妈》第 1 集，依次采样播放、暂停和继续播放。实体基带关闭，保持原音量。

| 阶段 | 扫描帧数 | 中央视频区域有变化的相邻帧对 | AudioReach 提交与完成 |
|---|---:|---:|---|
| 播放 | 52 | 47/51 | 录制命令前后各增加 250 |
| 暂停 | 98 | 0/97 | 排空时累计提交、完成均为 2041 |
| 继续播放 | 57 | 46/56 | 录制命令前后各增加 250 |

- 暂停时的 98 帧在中央区域逐像素相同。播放及继续播放时，该区域实际显示的镜头发生变化。每段录制约 2 秒，帧数仅用于核对画面更新。
- 暂停和返回桌面后的两段 PCM 分别含 29.58 秒、9.38 秒非静音样本。两次均排空；最后提交、完成均为 2764，完成错误为 0。读数含录制命令前后的一段时间，未测扬声器出声或口型同步。
- 轮次内核 SHA-256 前缀 `0a3e02a03d32`，实载 `34bd77cfcd08`。采样见 `run/hongguo-fresh-check/roi-metrics.json` 和 `pcm.log`。SpringBoard 和 backboardd 的 PID 未变，退出后留在 iOS 桌面，Wi-Fi 默认路由复查通过。

## 17. 23G90 Safari VP9／AV1 能力探测链静态核查（2026-12-28）

第 15 节的 Safari 错误码 4 实测早于 12 月 25 日 `12377-erhai-absorb3` 在内核与 `videotoolbox_iris.c` 中注册 `'vp09'`（含 `VTRegisterSupplementalVideoDecoderIfAvailable('vp09')`）和 `'av01'`。反汇编 23G90 `VideoToolbox` 与 `WebCore` 确认能力探测链如下：

- `VideoToolbox`：`VTIsHardwareDecodeSupported('vp09')`（`0x1903bc288`）先检查 `VTIsVP9DecodeEnabledForCurrentProcess()`（`0x1903d804c`，读取 `0x1ea162cbc`），再搜索当前进程已注册的硬件解码器；`VTCopyVP9DecoderCapabilitiesDictionary`（`0x1903d68c0`）与 `VTCopyAV1DecoderCapabilitiesDictionary`（`0x1903d7abc`）均先经 `0x1903c5c2c` 与 `0x1903d8198` 确认当前进程存在 `IsHardwareAccelerated` 解码器后，才走 `videocodecd` XPC `'dcap'` 或本地构建能力字典，否则直接返回空。
- `WebCore`：`0x1a32dd4d8` 与 `0x1a3325690` 通过软链接分别调用进程内 `VTIsHardwareDecodeSupported('vp09')` 与 `VTIsHardwareDecodeSupported('av01')`，`0x1a345fee0` 调用 `VTRegisterSupplementalVideoDecoderIfAvailable('vp09')` 并在原缓存为 0 时清除 `0x1ea9120b8`。
- 当前 `userland/build.sh` 已向 `com.apple.WebKit.GPU`、`videocodecd`、`mediaserverd` 与 `mediaplaybackd` 注入 `libannibale-vt.dylib`，未向 `com.apple.WebKit.WebContent` 或 `MobileSafari` 注入（第 15 节曾记录应用构造期初始化媒体注册表导致启动退出）。后续需在已含 `'vp09'`／`'av01'` 注册的现行载荷上直接复测 Safari 本地回环 VP9 与 AV1 实片，区分能力探测是否已完全经 `com.apple.WebKit.GPU` 转发，或仍受 `com.apple.WebKit.WebContent` 进程内查询阻塞。

## 18. Wave 26A 真机收口与原版 iOS 26.6.2 `V57/MediaValidator.plist` 边界（2026-12-28）

Wave 26A 在 K90 真机（`c6f9206f`/`145bc8e`）使用独立样本完成了 VP9 与 AV1 硬件解码、`AVPlayer` 与 Safari 本地回环全路径验收，`M12` 正式归档：

- **VideoToolbox 硬解直测（`video_decode_test --require-hardware`，3/3 通过）**：`h264.mp4`（`0x61766331`）、`vp9.mp4`（`0x76703039`）与 `av1.mp4`（`0x61763031`）全部以 `hardware=1 software=0 frames=12/12 pixel_errors=0 output_bytes=276480` 通过。
- **`AVPlayer` 播放直测（`video_player_test`，3/3 通过）**：`h264.mp4`（首帧 `526 ms`）、`vp9.mp4`（首帧 `217 ms`）与 `av1.mp4`（首帧 `150 ms`）均 `ready=1 playing=1 advanced=1 ended=1 frames=12 pixel_errors=0 stalls=0`。
- **Safari 本地回环（`127.0.0.1:18081/m12.html`，120/120 FPS）**：`canPlayType` 5/5（`avc1`、`mp4/vp09`、`webm/vp09`、`mp4/av01`、`webm/av01`）全部返回 `"probably"`；`h264.mp4`、`vp9.webm`、`av1.mp4` 与 `av1.webm` 4/4 完整播放至 `ended`（`err=0`、`160x96`、`readyState=4`、`frames=12`），`videocodecd` 确认启用 Iris `'vp09'` 与 `'av01'` 硬件会话。

| 测试路径 | 样本 | 编解码器 | 结果与关键指标 |
|---|---|---|---|
| `video_decode_test --require-hardware` | `h264.mp4` | `avc1` | `hardware=1 software=0 frames=12/12 pixel_errors=0` |
| `video_decode_test --require-hardware` | `vp9.mp4` | `vp09` | `hardware=1 software=0 frames=12/12 pixel_errors=0` |
| `video_decode_test --require-hardware` | `av1.mp4` | `av01` | `hardware=1 software=0 frames=12/12 pixel_errors=0` |
| `video_player_test`（`AVPlayer`） | `h264`/`vp9`/`av1.mp4` | 3 路全部通过 | `frames=12 pixel_errors=0 stalls=0`，首帧 `526`/`217`/`150 ms` |
| Safari 本地回环（`m12.html`） | `h264.mp4`/`vp9.webm`/`av1.mp4`/`av1.webm` | 4/4 通过 | `ended`、`err=0`、`160x96`、`readyState=4`、`frames=12`（120 FPS） |
| Safari 本地回环（`m12.html`） | 渐进式 `vp9.mp4` | `vp09` | `err=4`（原版 iOS 26.6.2 `V57/MediaValidator.plist` 静态白名单行为） |

- **渐进式 `vp9.mp4` 返回 `err=4` 属原版 iOS 26.6.2 行为**：反汇编 23G90 `WebCore` 与 `MediaToolbox` 确认，`MediaPlayerPrivateWebM` 仅匹配 `webm`，渐进式 `vp9.mp4` 经 `MediaPlayerPrivateAVFoundationObjC` 查询 `AVURLAsset.isPlayable`；iOS 26.6.2 的 `MediaToolbox.framework/V57/MediaValidator.plist` 在 `vide` 静态白名单（21 项，含 `avc1`/`av01`）中未列 `vp09` 与 `AnyDecodableCodecType`（而 `canPlayType` 走运行时能力表，`video_player_test` 与 WebM／MSE 路径不经 `isPlayable` 拦截）。按 `AGENTS.md §6` 保持与原版 iOS 26.6.2 一致，不改写原版白名单或方法交换 `isPlayable`。
