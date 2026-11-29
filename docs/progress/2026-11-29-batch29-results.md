# 2026-11-29 批 29 用户可感知问题：触觉、相机马达、GPU 地址空间、开机转场、充电与基带（s1a～s2d）

本批从用户反馈出发，在一天内跑了 s1a～s2f 十一轮真机，内核从 `12377-b28r3` 推进到 `12377-s2f`，AIR 库加入 Mesa `0033`、`0034`。用户在 s2d 上逐项确认：后摄打开与前后切换不再有咔嗒，后摄预览不再黑白闪烁，长按菜单收起不再出现黑块，Safari 新建标签页不再整屏闪烁。中断与续做的交接见 [11 月 29 日交接](2026-11-29-handoff.md)，各轮证据在 `docs/progress/evidence/k90auto/` 下同名目录（Git 忽略）。

## 1. 轮次与版本

| 轮次 | 内核 | loader | 主要变量 | 结论 |
|---|---|---|---|---|
| s1a～s1c | `12377-b28r3` | v0.2.5 | 性能基线、`cpufreq_mhz=2400` 对照 | 基线见第 7 节；限频 2.4 GHz 让转场掉帧，不采用；s1a 早期复位未定因 |
| s1d | `12377-b28r3` | v0.2.5 | 触觉 UID 改回、黑屏补偿第 1 版 | 执行器端口建出，触觉虚拟设备仍缺 |
| s1e | `12377-s1e` | v0.2.5 | 基带桥第 1 版、电池第 1 版、传感器阶段机 | 显示电量到 100%；CommCenter 判为无基带 |
| s2a | `12377-s1e` | 新 loader 临时启动 | `/product/audio` acoustic-id | 触觉链路走通 |
| s2b | `12377-s2b` | 新 loader 临时启动 | 本批大部分修复 | 新问题：后摄咔嗒更重、拔线后复位 |
| s2c | `12377-s2b` | v0.2.5 | 取回电池取证记录 | 无触觉（未带新 loader） |
| s2d | `12377-s2d` | `cae66523`（已刷入 `boot_a`） | 相机、触觉第 2 版、GPU 回收、传感器、PMIC 开机原因日志 | 用户确认四项问题解决 |

新 loader 提交为内核子模块 `cae66523`，重新封装后刷入 `boot_a`：读出手机现有 `boot_a`，只替换 XNUP 容器里的 `loader.efi`，内核、常驻启动卷与命令行逐字节不变，`reseal-loader-img.py` 补 AVB 页脚。独立启动进入 v0.2.5 的 iOS 正常，开机菜单倒计时下显示 `Loader cae66523962e` 和内核版本串。

## 2. 触觉

- **虚拟设备**：批 28 把 HAL 插件执行器 UID 改成 `"VirtualAudioDevice_Actuator"`，和 VirtualAudio 自己的触觉虚拟设备重名，已改回 `"Actuator"`。loader 设备树补 `/product/audio` 的 `acoustic-id = 8023` 后，VirtualAudio 按 AID8023 调音建出 `'vzzz'`（DSP chain `actuator_general`），AVHapticServer 正常处理请求。批 28 记录里的 `resolved: 51` 在 b5r86 日志中不存在。
- **手感**：原驱动用 pattern engine 的 DIRECT_PLAY 单一幅度跟随 iOS 波形响度，电压约 0.3～0.5 V，点击被拉长到 60 ms 以上。小米设备树的短效果是 3.6 V、2～6 个谐振周期的 FIFO 满幅脉冲。现改为 FIFO 流式：48 kHz 降到 8 kHz、8 位量化，每段前 34 ms 上限 3.6 V，之后限 1.3 V，保留故障即停用、单次 1 s 上限与写回校验。s2b 用户反馈手感变好；第 2 版加强度曲线（三下点击约 2.35/1.75/1.17 V）与包络，s2d 用户反馈节奏正常、强弱层次仍不明显。
- **插件格式**：插件流是双声道，原写入只送出每段前一半，现取峰值较大的声道转成单声道。
- **键盘无振动**：iOS 把键盘客户端设为只出声（`AudioOnly 1`），「设置 > 声音与触感 > 键盘反馈 > 触感」默认关闭，属原生行为。
- **长按时的咔嚓**：SpringBoard 每次长按同时起「触觉 + 音频」客户端，向扬声器写约 30 ms 低电平样本，待静音模式对照确认来源。

## 3. 后摄对焦马达咔嗒（M16）

马达驱动芯片是 GT9764V（CCI0 master1，7 位地址 0x0c），双向驱动：位置寄存器 512 是零电流、镜头停在弹簧中位，0 是反向满电流。上电读回为 `control 0 position 0x200`，即输出已开、电流为零。

- s2b 版本上电后先写 0，等于一步加反向满电流把镜头砸到止点，用户听到更响的咔嗒并感到机身震动。
- 现按小米配置只写 4 条初始化寄存器、不碰位置寄存器，从读到的位置每步不超过 32、间隔 10.8 ms 走到 275；离开时走回 512 再进待机断电。s2d 日志为 `lens: 512 -> 275 in 8 steps`、`lens: 415 -> 512 in 4 steps`，用户确认无咔嗒。
- OIS 记录更正：CamX 里的 `ak7323_wide_i_ois` 是空条目，真机 OIS 是 ADSP 传感器 `gt978x`（`ois_manager`），由 SSC 驱动，仍属外部边界。

## 4. GPU 地址空间耗尽：后摄预览闪烁、长按菜单黑块、Safari 闪烁

所有进程共用一个 SMMU context，GPU 地址区间 `0x10000000`～`0xe0000000`（3.25 GiB）。转场期间 Mesa BO cache 每 5 s 新建数百个 BO，3 s 才过期，各客户端的 keep 池（每个最多 256 MiB）只在自己分配时才回收。s2a、s2b 中 backboardd 的整屏 RGBA16Float 中间纹理、相机帧 IOSurface 导入和 WebKit 图块被拒（`no GPU addresses`），分别对应模糊材质缺块、预览黑帧和整屏闪烁。

- 内核 `AnnibaleGPUMemory.inc`：分配找不到空闲段时，先回收所有客户端 GPU 已用完的待释放缓冲和全部 keep 池再重试，必要时最多等 50 ms；`adreno8_bo.c` 被拒时打印空间统计。
- Mesa `0034`：内核拒绝新建 BO 或 IOSurface 导入失败时，清空 bo/ring 缓存再请求一次。
- s2d 实测：一次 16 MB 请求时 2429 个缓冲占 3294 MB，回收 341 MB 后找到空间；另一次 40 MB 请求时 203 MB 空闲分成 489 段、最长 9.5 MB，回收后仍被拒。用户操作中未再看到异常。剩余风险是总量接近上限并伴随碎片，长期方向是按进程分页表或给缓存加字节上限，记入图形待办。

## 5. 开机：SpringBoard 启动慢与 logo 后黑屏

- 黑屏的直接原因：锁屏 6 s 空闲计时在 logo 遮罩后到期。补偿在 `inject_sb26.c`：开机后每 1 s 重置一次空闲计时，`FBSystemShell` 就绪（状态 ≥2）后停止。开发轮的 loader 会给未写 `autounlock=` 的载荷自动补 `autounlock=1`，验证必须显式写 `autounlock=0`，待验证。
- SpringBoard 主队列阻塞的主因是优先级反转：annibalemetal 的请求线程用条件变量等 `QOS_CLASS_UTILITY` 的预热线程构建同一管线，开机负载下单次等到 9.3 s，而自行构建只要毫秒级。改为请求线程不等待、按自身优先级自建，重复的副本由 `rw_pipe_keep` 去重。`finished startup after` 由 s1d 的 19.74 s 降到 s2b 的 13.72 s、s2d 的 15.21 s（s2d 同时开着基带）。另有一部分时间在 backboardd 加载 Accessibility bundle（约 8.4 s），待查。

## 6. 充电、电量与拔线复位

- **显示**：小米设备树规定原始电量 97% 显示为 100%，已按其映射发布；电量计读数偶发 0xFFFF 时重读并按 TI 手册范围校验，`AppleRawCurrentCapacity` 取 RemainingCapacity。
- **充电判据**：外接电源以 ADSP 12 s 内的 VBUS 应答为准；`IsCharging` 按 MCA `0x2001` 充电状态（1～4 为充电，5 为终止）。
- **充满**：自 `a03d809f` 起没写浮充电压，充电停在约 4.39 V；现按设备树 CN 温区写 `0x2007`/`0x2006` 与电流上限，s2b 实测充到 4452 mV、显示 100%、状态 5（终止）。`0x2015` 实为 AICL 阈值（mV），不再写 1。
- **拔线复位** 🔍：s2b（开发轮，经 USB 启动）拔线后约 5 s 内复位，取证记录最后一行仍读到 VBUS 5.06 V，NVRAM 无 panic。v0.2.5 独立启动下拔线约 40 s 未复位。s2d 起内核开机读取 PMIC SDAM 中的 PON 日志：那次记录与 loader 正常重启相同，为 `PS_HOLD@RESET type HARD_RESET fault none`，属于 SoC 侧发起的复位，不是掉电。开发轮下的拔线复测未做。
- **电流对齐小米**：输入限流与快充电流改为按 MCA `0x2000c` 充电器类型与温区取值（SDP 500/500、CDP 900/900、DCP 1500/2000、PD 1600/3000 mA，ITERM 374 mA）；热等级由 Android 用户态下发、默认 0 级不限制，未实现。s2h 插电脑时按 SDP 限流，电池约 −226 mA 缓慢放电。

## 7. 性能

s1b 基线（51 次触摸）：控制中心 61.9 fps（3 拍以上 19.5%）、App 上滑回桌面 59.4 fps（3 拍以上 32.7%）、回主屏 66 fps，翻页 106～114 fps，设置与 Safari 拖动 116～119 fps，多任务 120 fps；最高 75.2 °C。s1c 限频 2.4 GHz 后控制中心 55.3、回主屏 51.4 fps，不采用。

已合入、未复测的两项：adreno8 的 GPU 地址查找跳过已占用段（约占 backboardd 样本 2.5%），Mesa `0033` 让 `heap_clean()` 只拿一次 `fence_lock` 并把堆分配统计的时钟读取降到每 256 次一次（锁竞争与时钟陷入上限约 16% 与 4%）。剩余热点按收益排序：psynch 锁竞争、面板 CPU 拷贝 `drawRows`（7.8%）、GPU 健康检查（7.2%）、`gpuWait` 锁。

## 8. 传感器（P14）

这版 ADSP 的 fastrpc 静态保护域名单只有 `audiopd`、`oispd`，原来的 `INIT_CREATE_STATIC(sensorspd)` 必然失败。阶段机改为根保护域 attach、`remotectl_open`、register、`adsp_listener_init2`、next2 循环，修正了三处：

- `remotectl_open` 必须用完整 URI `file:///libadsp_default_listener1_skel.so?adsp_default_listener1_skel_handle_invoke&_modver=1.0`，裸模块名会返回句柄 0。
- 句柄 0 后阶段机静默停住，现打印原因并对除 next2 外的阶段设 2 s 超时。
- 零参数调用也要带一页元数据头，否则 DSP 对静态句柄 3 返回 `0x8000040e`。

s2d 上 init2 返回 0，DSP 开始发反向文件请求（`apps_std fopen_env missing './/lowi//lowi_lp.conf'`），`accel` 仍为 `count=0`。

## 9. 基带（P13）

- CommCenter 由设备树里名为 `baseband` 的节点决定：MobileGestalt 的 HasBaseband 按节点名判断，launchd 在加载任务时按同一节点在 `com.apple.CommCenter` 与 `com.apple.CommCenter-noncellular` 之间选一个，之后不再复查。`bb=1` 时内核在 `annibale_modem_init()` 里、1 号进程启动前发布 22 个服务并建节点。
- `package.py` 原来按标签去重，把同名的蜂窝版 plist 丢掉了，现放行与已登记任务设备树条件互补的同名任务。s2d 上 CommCenter 以蜂窝版运行，状态栏显示「无服务」。
- 下一个卡点：`modem boot up failure [Baseband Firmware Path Not Found]`。ABM 要求 `/private/preboot/<boot-manifest-hash>/usr/local/standalone/firmware/Baseband/Mav25` 存在，已新增 `userland/mkbbfw.py` 从系统卷的 `Mav25.Release.bbfw` 取出所需文件放进启动卷，待接入 `build.sh`。
- s2d 的 MPSS 开机后报 `DOG detects stalled initialization` 并崩溃，内核未停止也未重启它。同期空闲温度：不开基带 38～40 °C，开基带 45～47 °C，CPU 采样 97.8% 空闲。
- s2e：`mkbbfw.py` 接入 `build.sh` 后不再报固件目录缺失；BBUpdater 要求 23 个镜像（约 204 MB）全部就位，只放 3 个文件时报 `Miss images`，CommCenter 反复重置基带并弹出「接入蜂窝网络时出现问题」通知。`mkbbfw.py` 已改为启动卷放链接、镜像本体放 `/private/var/annibale/baseband/Mav25/`，写入数据卷待做。`bb=1` 只用于基带测试轮。
- s2f（内核 `12377-s2f`）：MPSS 握手后撤回 mss 与 CE0 代理投票，崩溃时按原生顺序停止并最多重启 3 次。本轮 MPSS 未崩溃，rmtfs 读写正常，DMS 读到 `operating_mode=5`（未在线），桌面空闲 10 分钟 CPU 簇约 44 °C，仍比不开基带高约 4 °C；剩余的 cx/mx 等投票未撤，撤到 0 可能影响 UFS，待定。

## 10. 天气小组件与定位

天气小组件取数时 FairPlay Mescal 返回 `-42184`，组件没有 CloudKit 兜底授权，显示「天气不可用」，属外部边界。定位成功来自 iOS 定位服务的 Wi-Fi 网络定位；内核在 `modem=3` 时只在开机探测一次 QMI LOC，结果没有交给 locationd。

## 11. 主机工具

- run-auto、recover-loader、cycle 读到 `getvar boot-menu: active` 时补发 `oem recovery` 锁定 Fastboot，避免把刚开机的菜单当成 loader 未复位。
- 宿主测试中已有失败、与本批无关：`test-annibale-perf2.py`、`test-metal-format94.py`、`test-annibale-camera-smmu.py`、`test-annibale-perf3.py`。

## 12. 剩余事项

- 开发轮下拔线复测（PON 日志判读）与 s1a A/B 实验。
- 黑屏补偿在 `autounlock=0` 下验证；backboardd Accessibility 8.4 s 的来源。
- 51 次触摸复测 `0033` 与 adreno8 改动；触觉强弱层次；长按咔嚓的来源。
- 基带：s2h 已用 `tools/k90auto/push-tree.py` 把 23 个镜像写入 `/private/var/annibale/baseband/Mav25/`（1.9 MB/s），重启 CommCenter 后仍报 `fPhases.size()` 断言，待开 BBUpdater 调试日志查镜像是否可读（链接目标、沙盒）。s2h 内核按原生撤回 MPSS 全部代理投票、UFS 自投 CX/MX 与带宽，开机与读写无错误；s2g 因卸载 `ml_io_map` 永久映射在开机时 panic，已修。传感器：`lowi_lp.conf` 等反向请求与 accel 无数据。
- GPU 地址空间：碎片与总量上限的长期方案。
