# M12 软件解码覆盖与线程开销根因排查（2026-12-01）

跟进：docs/backlog/multimedia.md M12。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/m10/notes.md` M12 节（已确认 9/推测 4/缺口 5）。

## 1. 结论（部分定因）

同一 H.264 输入在旧版软件请求与后续 Iris 硬件会话中各产生 30 帧，按 PTS 对齐后逐帧像素校验一致。现有材料缺相同构建、温度与缓存条件下的软硬解耗时、CPU 与同步对照。23G90 的 VP9 可选解码路径及当前硬件注册后的选择行为需要独立验证。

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
- 用当前共享源码在隔离目录编译并链接两份 iPhoneOS 26.0 `arm64e` 库。Metal 从两份生产 Objective-C 源码重建，AIR 用现有 Ninja 参数重编 `air_metal.c`，复用已构建的 Mesa 静态依赖后重链接。依赖清单确认引用了共享候选的 clear、draw 与 copy 文件。两库的架构、安装名和临时签名通过检查；Metal 保留 `rwa_texture_rotate` 动态查找，AIR 导出该符号及 `rwa_render_clear`、`rwa_compute_get_reflection`。共享构建树未改动，未组装载荷或装载新库。

此前的静默配对在 K90 的 Adreno 830 上使用同一探针，早于本节两项 resolve 修复。普通 48×80 IOSurface 在两份载荷上均通过；转置用例在原驱动导入时返回空纹理，候选以 48×80 存储正确导入 80×48 逻辑纹理，完成渲染并读回预期的四角像素。该结果覆盖转置导入和写回。候选的启动快照记录了两个不同的 SpringBoard shell PID，未通过留机巡检。原应用的全屏切换和持续交互尚未复测。
