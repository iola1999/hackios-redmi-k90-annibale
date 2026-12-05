# G35 键盘拖动卡顿根因排查（2026-12-01）

跟进：docs/backlog/graphics.md G35。适用版本：分支 k90-port 当前工作树；首轮真机证据采自内核 12377-sdp1（aca29956 系）+ iOS 26.6.2（23G90，V57AP），轮次 `docs/progress/evidence/k90auto/kernel-12377-sdp1-g35a/`（hold 模式，单轮内多臂对照），g35b～g35h 各轮内核与配置见第 9～12 节。分析范围：真机多臂实测、逐事件序列深挖、静态机制核对与多轮探针取证。首轮逐条出处见 `out/rca-2026-12-01/g35/notes.md`（已确认 25/推测 5/缺口 6，第三环见 notes.md:77-134）。

## 1. 结论（部分定因）

g35a 的键盘拖动窗口内，backboardd 两次提交间隔可达 218 ms，GPU 完成单次工作约需 1～2 ms。g35b 至 g35e 的采样显示触摸继续投递，键入与候选栏可更新。连续移动时的消费、图层更新和下一次提交之间仍缺少直接对应关系。

g35e 三次拖动各自的最长帧间隔中，上一帧复制完成到下一帧 SwapBegin 占 162.91～186.10 ms，期间仍收到 20～23 条输入，分段见第 13 节。

g35e 的 Preferences 焦点句柄有有效的场景标识。g35h 改善了 InputUI 日志采集，在覆盖的回调上仍未观察到拖动事件。现有记录未能把断点归因到 SpringBoard 解析目标场景失败。各轮观测的进程、时间窗和限制见第 9 至 12 节。

## 2. 现象与已有记录

实验设计：设置搜索页（根列表底部搜索框 `tap 0.4 0.935` 唤出键盘）三臂对照，每臂前 `kern.annibale.prof_pid` + `prof_on=1` 清采、臂后 `prof` 读取。

- 臂 A：键盘区竖向 zigzag（`zigzag 0.5 0.68 0.92 400 6`，602 个触摸事件，4.9s），设备时钟窗 260.79～265.64s。
- 臂 B：空格长按 trackpad 拖动（`drag 0.45 0.885 → 0.25 0.885`，1.9s），时钟窗 276.82～278.68s；第一遍该臂样本量小（760 条）未检出特征差异，第二遍逐事件序列才分出前后两段形态。
- 臂 C：键盘上方建议列表区 zigzag（对照，同参数 602 事件，4.9s），时钟窗 288.74～293.53s；已知缺陷：建议列表仅四项、不可滚动，臂 C 只验证「键盘区域之外的触摸事件流」，不能作正常滚动动画对照。

臂 A 断供定量（hitch.py 全轮分析+原始 `tl:` 序列）：

- 25ms+ 长间隔按超拍段落归因：P（backboardd swap 间期）102 次、G+C 16 次、P+G+C 12 次；最严重 12 帧中 9 帧落在臂 A 窗口（261.19～265.19s），P 108.6～225.5ms 而 G 仅 1.1～2.3ms、C 0.6～1.5ms；臂 C 窗口无任何严重帧。
- 臂 A 窗口原始 `tl:` 序列（cmd-26.log）：一次提交突发（两行 `tl: Q` + `tl: s` + `tl: v`）在 2ms 内完成，随后 30～218ms 完全静默；静默期面板 latch 计数器按 120Hz 正常步进（frame 31046→31072 跨 26 步 ≈216ms 只有一次 swap）。
- 突发帧逐帧组成=整屏重绘：每次突发含两次 GPU 提交，buffer/words 签名（约 62 缓冲区/5598 词 + 约 33/4351）与 218s 健康期每帧完全一致，突发之间无中间态；79 次突发 × 每次 3-5ms 合成 CPU ≈ 0.24-0.4s，解释 backboardd 臂 A 窗口 CPU 的大头（notes 已确认 18）。

CPU 差分与采样定量：

- ps 累计 CPU 差分（臂 A 4.9s 窗口）：Preferences（pid 311）user/kernel 恰为 0/0，InputUI（pid 369）恰为 0/0；backboardd +0.52/+0.36s，SpringBoard +0.32/+0.15s。这两次 ps 读数没有分辨出客户端 CPU 增量。
- CPU 差分两轮独立复测量级一致：臂 A2 窗口 backboardd 合计 +0.88s、臂 A3 窗口 +0.22s（user+kernel 合并计）；Preferences/InputUI 两轮均严格为零。
- `prof_pid=311` 时两种 zigzag 采样均为零条，与 ps 零增量互证；无手势 5s 空闲基线 backboardd 仅 2 条采样，手势期扰动为真实负载。
- 内核 prof 画像两臂不具区分度：`_hw_lck_ticket_contended`（workq park/unpark/threadreq 路径）合计约 21%、`_ml_set_interrupts_enabled_with_debug` 约 12～14%；两臂触摸事件数相同（602），该扰动反映 zigzag 事件流本身的线程调度成本。

第二遍逐事件序列（`tl-events.json` 5128 条）修正画像：

- 臂 C 基线证空：臂 C 帧比臂 A 更稀（49 vs 79 次 swap），69% 时间处于 >100ms 无帧空窗（臂 A 为 41%），有 5 段 480-520ms 全静默——列表 zigzag 期间本无内容变化，无帧是正确行为，只作事件流对照；臂 C 有帧产出时 `tl: v` ready→done 1～1.5ms。
- 臂 B 内部自对照：touch down 后前 400ms 帧稀疏（与臂 A 相同断供形态），约 472ms 起连续 33 帧每 8.3ms 一帧，结尾段（930-991ms）又一段连续 8ms 帧。该手势的连续出帧能力已有观测，普通键移动时的消费仍需单独判断。

## 3. 根因与证据链（已确认）

管线与注入侧：

- 已核对帧缓冲接口（`MiniFramebufferUserClient.inc:217-250`）：`kFBMethodSwapBegin` 只发号、`kFBMethodSwapEnd` 直接 present、`kFBMethodSwapWait` 是无条件立即成功的空操作。g35e 的耗时分段见第 13 节。
- g35a 全轮零条 `tl: X` fence 等待失败行（`AnnibaleGPU.cpp:424-443` 探针语义）；`tl: F` fence 等待全部正常完成，慢等待也就 2-5ms。
- 管线能力健康：键盘唤出动画窗口（开机 218.45-218.50s）swap 间隔约 7ms 连续成行，每帧两次 GPU 提交、fence 2ms 内完成——真动画时管线能跑满 120fps。
- 注入侧无背压：断供期间 input26-service 已排空内核队列且在 read 空等（freeze1 转储 pid 39 唯一工作线程 tid 284 pc=_read+0x8，cmd-32.log 行 10716-10845）；注入链经 `IOHIDVirtualServiceClientDispatchEvent` 同步 MIG RPC 派发（input26_service.c:466-520/611-660），内核侧为 512 深环形队列（annibale_input.c:288-296）。
- 两次 freeze 自动转储正是断供现场：「freeze: no frame for 303 ms after frames 50 ms apart, touched 6 ms ago」（cmd-32.log 行 10716/11674）；freeze 时刻 backboardd（pid 38，27 线程）全线程空闲——主线程在 CFRunLoop mach_msg，QuartzCore 渲染线程（tid 546/550/551/2517）mach_msg 空等，12 个以上 workq 线程停在 `__workq_kernreturn` 泊驻态，Metal/AIR 助手线程在条件变量等待，无任何线程在 HID 事件处理、hit-test 或投递路径上（freeze-symbolicated.txt）。

消费端画像：

- InputUI 的 pid 369 仅 4 线程（其余进程 7-20，SpringBoard 20、backboardd 15），终身 CPU 0.03/0.02s 全程恒定——862s 跨键盘唤出与全部 zigzag 臂零增长。
- InputUI/inputanalyticsd 敲键盘时才按需拉起：218.45-218.50s 串口日志出现 xpcproxy[368]→inputanalyticsd[368]→InputUI[369] 的 dyld shared region unnest 级联，inputanalyticsd 自有日志「inputanalyticsd started!」。
- InputUI 部分存活：点按打字路径功能正常（搜索框「stick」为测试前期键入，截图 g35-shot1/2，经过按下→高亮→抬手→字符插入→转发进 app 全链路）；僵死是部分性的，特定于需要持续应答的连续 move 反馈路径。
- Preferences 的 GPU fence 活动只出现在臂 A zigzag 结束后 240ms 内（13 条 `tl: F 311` 集中在 265743-265983ms）：抬手落在某键相当于键入一个字符，搜索框文本变化引发一次性渲染，臂期间零活动。
- iOS 输入管线骨架（backboardd 二进制 ObjC 类型编码）：事件经 `BKHIDEventBuffer`→`BKHIDEventDeliverySequence`→`BKSHIDEventDeferringResolution` 链投递；deferring 体系有 keyboardFocusEnvironment/keyboardFocusTarget/keyboardFocusTargetWithDeferringToken 概念，存在 `BKHIDEventBufferingEnabled` 缓冲开关。

第三环机制归属（静态核对，notes.md:77-134）：

- 消歧/延迟派发机制真实存在，载体是 `BKSTouchStream` 系统手势仲裁：注册链 `BKSTouchStream initWithContextID:displayUUID:identifier:policy:`（BackBoardServices `0x1869b41c8`）→ 服务端 `addTouchStreamForContextID:display:versionedPID:identifier:shouldSendAmbiguityRecommendations:`（backboardd `0x10006438c`）；`BKSSystemGesturesTouchStreamPolicy` 默认开启 `shouldSendAmbiguityRecommendations`（`0x1869612c4`/`0x186961300`）。
- 注册参数改变服务端行为：任务端口无效时注册链失败并记录 `BKDigitizerTouchStreamCreate: invalid taskPort (0x%X) for contextID:0x%X ...`（`0x10006468c-0x100064744`）；有效时创建 `BKTouchDestination`，`_predicate` 默认 2、开 ambiguity recommendations 后为 6（`0x1000645c4-0x1000645e0`），位语义未解。
- 客户端应答链存在：`BKSTouchStream setEventDispatchMode:ambiguityRecommendation:lastTouchTimestamp:`（`0x186953c58`）经 `_BKSHIDTouchStreamSetEventDispatchMode` 回报 backboardd；服务端状态机含 defer/sending/stealing/ignoring 语义（字符串常量 `0x1000e69e0` 起），有 `sg transition` 状态迁移日志与 `systemGestureStateChange=1` 合成 digitizer 事件。
- 直接触摸事件尾部直发：主处理函数 `sub_10000deb8` 完成 hit-test 与触摸流拼装后，经 `BKHIDEventHitTestDispatcher sendEvent:toClientTaskPort:`（`0x10000621c`）调 `BKSendHIDEventToClientWithTaskPort` 按任务端口直发；该段无 `deferEventsMatchingPredicate`/`bufferEventsMatchingPredicate`/`BKSHIDEventSendToResolvedProcessForDeferringEnvironment` 调用。
- 扣留点位置推论：若 move 被扣住，扣留点在 hit-test/目的地准入/触摸流状态机更靠前的位置；已完成拼装的直接触摸事件不会在尾部进入通用 deferring resolution 缓冲。
- 客户端归属：UIKitCore 导入 `_OBJC_CLASS_$_BKSTouchStream`（导入项 `0x1ef5e2018`）与 `_OBJC_CLASS_$_BKSSystemGesturesTouchStreamPolicy`，`_UISystemGestureWindow` 元数据含 `T@"BKSTouchStream",&,N,V_touchStream`——UIKit 系统手势窗口层是已确认的消歧机制使用方。
- InputUI 可执行文件无 `BKSTouchStream`/`setEventDispatchMode`/`ambiguity`/`keyboardFocus` 字符串、无 BackBoardServices 导入，TextInputUI 同样无直接引用；这只排除本体直接调用，InputUI 进程经 UIKit 间接使用系统手势层的可能性保留。
- 通用 `BKSHIDEventDeferringResolution`/`keyboardFocusEnvironment` 体系确实存在，但已逆向的直接触摸尾部未使用这些 API，`keyboardFocusEnvironment` 只证明通用 deferring 体系存在，不能证明键盘区连续 move 在该体系内等待消歧。

第四环静态判决（2026-12-01，`out/rca-2026-12-01/g35/notes-ring4.md`）：

- 候选 1 排除：系统手势流是 SpringBoard 开机注册的单实例全显示屏仲裁流（串口实证 valid:YES），键盘上下文无专属流注册需求，全轮零条 invalid taskPort。
- 候选 2 排除注册缺失：流已注册且 stealing/defer 状态字只能来自应答链，客户端在回报；臂 A 期间应答及时性不可判——竞速日志是 DEBUG 级，串口拿不到。
- 候选 3 静态机制链完整：首次触摸强制 defer→latent 准入→仅客户端回报 sending/process 后解除；臂窗口内零 canceling paths，与「投递前扣留」一致。
- g35b 的运行记录显示 SpringBoard 已回报 dispatch mode，消歧期间仍有键盘坐标交给命中目标。时序见第 9 节。
- 枚举解出：dispatchMode 0-3=unspecified/ignoring/sending/stealing，ambiguityRec 0-2=unspecified/defer/process。
- 未找到固定超时常量——30-90ms 突发属事件驱动冲刷。
- 下一轮观测：backboardd TouchEvents DEBUG 级日志（sg transition/Assuming/adding latent）。

## 4. 推测

普通键拖动时，按键高亮状态、手势识别和图层更新均可能影响下一次提交的时刻。三次拖动的最长间隔都跨过上端折返点。相同坐标的其他折返也出现过短间隔，命中同一坐标不足以解释差异。现有截图在手势结束后取得，无法识别这段时间里键帽、候选栏或光标是否需要更新。

## 5. 已排除的原因

g35b 的事件按输入节奏送往系统手势和命中测试目的地，未观察到成批等待仲裁后才送达。g35e 三次键盘拖动的最长帧间隔里，约 97% 的时间在上一帧复制完成后至下一次 SwapBegin 前。上一次 GPU 完成与面板拷贝的耗时无法解释这些间隔的主体。

## 6. 修复方向

静态追踪 Preferences 的事件转发、InputUI 的消费及首个图层更新，按同一时间窗匹配到 backboardd 的下一次提交。现阶段没有足够依据修改焦点解析。

## 7. 缺口与所需条件

- 需要同一时钟上的事件消费、按键状态变更或图层提交记录，才能在 backboardd 已投递与下一帧 SwapBegin 之间进一步定位。g35a 的 freeze 栈没有覆盖当时的 Preferences 和 InputUI。
- 需要帧窗内的像素或图层版本才能给某次提交分配对应的视觉反馈。手势结束后的截图仅能确认键入结果。
- `sub_10000DEB8` 中的目标上下文选择与客户端内的实际接收路径仍需区分。命中 remote-keyboard 上下文、SpringBoard 场景壳 active、InputUI 中某个回调触发是三个不同观测点。

## 8. 轮次与产物

- 下一轮真机设计四项探针（notes）：freeze watchdog 转储名单加 pid 369/311；`prof_pid=369` 跑臂 A；zigzag 臂期间连续截图（每秒 2-3 帧）+ 键盘可见时 `notify com.annibale.layers.full` 层树 dump；touch_lat 采样预算扩大或按类型过滤。静态侧并行：`sub_10000DEB8` 投递决策逆向（重点 keyboardFocusEnvironment 仲裁应答方与 contextID 注册路径），不需要设备。
- 第一遍拟定的补充实验中仍有效的项：`prof_pid=29` 采 SpringBoard 对照其 0.3～0.5s CPU 去向；「收起键盘后在相同屏幕区域 zigzag，区分屏幕下半区域与键盘特有」已由臂 B 内部对照回答，不再需要。
- 产物：`out/rca-2026-12-01/g35/notes.md`、`tl-events.json`、`bbs-methods.txt`、`freeze-symbolicated.txt`；真机原始数据在轮次目录 `run/cmd-26.log`（臂 A/B/C 全部 `tl:` 行）、`run/cmd-32.log`（两次 zigzag 中 dump 与线程栈）、`run/cmd-36.log` 起（pid 311 采样与 CPU 差分对照）。
- 分析脚本：`out/rca-2026-12-01/profall.py`（分 printout 采样汇总）、`out/rca-2026-12-01/frame-split-win.py`（分窗逐帧，长卡帧因帧链断裂不进表，需读原始序列）、`tools/k90auto/hitch.py` 与 `frame-split.py` 直接读轮次目录。
- 复核记录：`tl-events.json` 5128 条事件计数核实；SwapBegin 结构逐字核对；hitch.py 输出 12 个最严重帧时间戳与 cmd-26.log 原始 `tl: s` 行逐条核对一致（261.19/262.79/263.21/264.40/264.82/265.19s 等 swap 间隔实测 108～225ms）；dump 线程栈的 `__workq_kernreturn` 泊驻与 mach_msg 等待为 cmd-32.log 原始 backtrace 行符号化结果。

## 9. g35b 观测轮判决：仲裁扣留否证，断点下移至消费侧（2026-12-01 深夜）

g35b 轮（bbtrace/sgtrace 注入探针+oslog TouchEvents DEBUG 直读+input26 扩容）完整分析在 `out/rca-2026-12-01/g35b-analysis.md`。

**系统手势仲裁扣留假说被强证据否证**：xza1 臂全部 602 个注入事件在 backboardd 内逐事件、按输入节奏（间隔 p50 8.0ms、全窗口零个 >20ms 缺口）同时路由到系统手势流目的地与命中测试目的地，逐事件配对延迟均亚毫秒，无批冲刷、无合并；消歧窗口内事件也照常放行（sgp 标记位在 transition 后第一个 move 起消失，时序精确咬合）。仲裁本身健康：sgtrace 实测 SpringBoard 在 +35.9ms 即报 mode=2/rec=2，服务端 sg transition 同步完成。g35a 第四环「SpringBoard 应答未及时」结论本轮证伪。

**真实断点在 InputUI/UIKit 消费侧与 CA 提交**：帧间隔臂 A 系 p50 25-31ms、max 175-210ms（与 g35a 症状形态一致）与事件畅通并存；InputUI 贫血复现（pid 293 仅 7 线程全闲、终身 CPU 0.04s）；新疑点——键盘区命中测试目的地落在 Preferences 场景、不在 InputUI，该形态是否为 iOS 26 原生契约需静态核对。

**顺带排除与通道产出**：原生 oslog 通道（OS_ACTIVITY_MODE=debug 环境方案）产出全量 TouchEvents DEBUG 流（含每事件 digitizer 路由行），无需任何系统卷修改；bbtrace 两 hook 因 `_dyld_get_image_vmaddr_slide(0)` 返回错误 slide 未安装（encoding/prologue 均匹配，修法=按名遍历 dyld 镜像取基址）；`ts` 字段单位实证为 mach 秒。

**下一轮（g35c）方向**：观测重心从仲裁移至消费侧——prof_pid 采样 Preferences(266)/InputUI(293)、bbtrace slide 修复补全最后一跳 sendEvent 验证、input26 采样上限再提升（本轮 xza3 撞 2048 顶）、freeze 名单扩充未生效原因核查。


## 10. g35c 与 g35d 的场景激活假设（适用边界见第 11 节）

g35c 轮完整分析在 `out/rca-2026-12-01/g35c-analysis.md`：posted→sendEvent 投递 p50 0.460ms max 1.1ms 健康，最长 217.9ms 帧缺口内 28 输入事件持续送达；InputUI 三次 prof 采样全 0/0、臂内 Preferences/InputUI 零 GPU 提交——断点实证在客户端消费链。

g35d 轮（cstrace 消费侧探针首验，`hackios-xnu-userland/userland/src/inject/cstrace.c`）按 `out/rca-2026-12-01/g35-consumer-probe-report.md` §9 判定矩阵布点，双进程八链 hook 全部安装成功零验签失败。判决矩阵落定：

- Preferences 侧触摸分发链完整穿透：kbdobs→UIApplication sendEvent→UIWindow sendEvent→触摸消费全触发（n=57+），键盘窗口实证为 `UIRemoteKeyboardWindow`（iOS 26 键盘宿主窗口在应用进程内创建属原生契约，非移植异常）。
- InputUI 侧 hook 全装（hid/appse/winse/touch/deliver/scene/session/kbdhit 八链）但**事件全零**——连 `InputUISceneDelegate scene:willConnectToSession:options:` 都从未触发，TUIKeyplaneView 从未出现。
- 当时怀疑 InputUI 场景激活环节，依据为键盘外壳窗口已呈现，InputUI 进程已 spawn（pid 285），该轮未记录到 scene 连接回调。

激活链逆向（`out/rca-2026-12-01/g35-activation-chain.md`）给出两个修正性架构事实与链程：

- InputUI 是 osservice：pid 存在只证明 input-service/RTI 的 XPC 需求拉起了它，不能证明 scene 请求已发出。
- 可见键盘外壳与触摸穿透可由 Preferences 内 client-side local fallback（`UIKeyboardSceneDelegate waitingForInputUI`/`loadLocalKeyboardForHost:` 状态机）产生，不证明远程 InputUI 内容在场。
- 激活链全程：UIKit arbiter client→KeyboardArbiter 服务（`com.apple.UIKit.KeyboardManagement.hosted`）→`SBKeyboardFocusCoordinator`→`SBInputUISceneController`→FrontBoard delivery→InputUI。
- Rank 1 嫌疑为 SpringBoard 内 focus context 传递与目标场景解析断裂。

**下一轮（g35e）方向**：三进程同轮布点——Preferences 侧 arbiter 连接链（`_UIRemoteKeyboards` enabled/createArbiterConnection/startConnection/failedConnection、inputDestinationDidChange）、SpringBoard 侧激活链（advisor/focusContextDidChange/_createInputUIScene/activateSceneForProcessIdentity 等 20 点）、InputUI 侧分辨关键点（`prepareForInputSession` 触发而 `configurationForConnectingSceneSession` 不触发即 service 独立拉起无 scene 投递之证）；KeyboardArbiter.framework 地址扫描为前置。

## 11. g35e 判决：场景激活定位证否，断点下移至投递后的消费/渲染小段（2026-12-02）

g35e 轮（kernel-12377-sdp1-g35e，2026-12-02 凌晨真机，Preferences/SpringBoard/InputUI 三进程 cstrace 同轮布点+层树 dump+逐事件输入帧对照）完整分析在 `out/rca-2026-12-01/g35-e-analysis.md`，本节矩阵行号、探针读数与截图出处以该报告为准。

**判决一：断点收窄到 backboardd 命中测试投递之后、键盘客户端连续 move 反馈与 CA 产帧之前。**

- backboardd 已把键盘区 move 事件连续送进 `Preferences.262 contextID 8F2CD22`，投递延迟亚毫秒；同一时间段 swap 仍出现 166～190 ms 空窗。
- 断点只剩 Preferences 场景宿主转发、键盘消费实现、键盘端渲染提交这一小段。
- 与既有判决构成连续收窄链：g35b 否证仲裁扣留（维持有效），g35d 把断点定到 InputUI 场景激活环节，g35e 把该定位进一步证否——层树实证 `com.apple.UIKit.remote-keyboard` 场景在 zigzag 期间 `valid 1 active 1 isForeground 1 finishedLaunching 1`，场景其实激活了，断点下移到消费/渲染小段。

**判决二：激活链矩阵分行落定。**

- 第 1～4 行排除：Preferences arbiter client 建成，焦点请求带正确 `sceneID:com.apple.Preferences-default` 与 `contextID:3819494441` 到达 KeyboardArbiter，SpringBoard advisor/handle/apply 链触发并把焦点落到 pid 262。
- 第 5～6 行原判定失效：`sbtargetctx/sbactcoord/sbpresent/sbbind` 等方法零读数与场景 active/foreground 的层树结果冲突——探针覆盖不完整（未覆盖 iOS 26 实际使用的路径），不能按原矩阵解释成 delivery 停滞或场景未激活。
- 第 7～10 行不可判定：InputUI 探针整库未注入，`configurationForConnectingSceneSession`/`willConnectToSession`/`inputSessionDidBegin` 无直接读数；该缺口不影响上下游分界——无论 InputUI 端点内部是哪一站，断点都已在 backboardd 投递之后。

**判决三：关键表型为离散键入存活、连续 move 反馈饥饿。**

- 三轮键盘区 zigzag 后搜索词依次为 `y`/`yy`/`yyy`，候选栏同步更新——「键盘整体死亡」与「所有键入路径断开」均被排除。
- 同三轮 swap 间隔 p50 15.5～25.6 ms、max 166.6～190.5 ms；最长空窗内仍有 21～24 个输入事件持续投递并离开 backboardd，posted→bbtrace hook p50 447～501 µs、无超 2 ms 样本。
- 断点性质是部分消费/产帧饥饿：持续 move 的视觉反馈断供与离散键入成功并存。

**两条误判修正**：

- `(null)` 场景身份只属于 SpringBoard 与 MercuryPoster 的初始 client 注册；Preferences 两轮 `kareqfocus` 都带非空 `contextID:3819494441` 与正确 scene 前缀，不能引用 `(null)` 判定 Preferences 焦点链失败。
- `sbfocusctx` 打印 `ctxid=-1 sid=nil` 是探针参数读取不适配的产物，只能证明 `focusContextDidChange:` 被调用，不能判定焦点身份为空。

**InputUI 注入缺席头号嫌疑为 xpcproxy re-exec。** 同一注入配置在 Preferences 安装 25 点、SpringBoard 安装 20 点全部成功，InputUI 适用 12 点连 dylib constructor 都未执行——hook 地址与指纹尚未进入问题域，需先单独核查 `kern.exec_inject` 对 osservice/xpcproxy re-exec 与 dyld closure 的适用性。

**下一轮方向**：观测重心移入消费/渲染小段——用 `activateHandle:`/`createSceneWithCompletion:`/`_createSceneWithIdentifier:initialClientSettings:` 等探针接替失效的 S4 presenter 方法组，zigzag 期间 2～3 fps 截图并在最长帧空窗前后各做一次层树 dump，freeze watchdog 在 100 ms 级无帧时立即转储 Preferences/InputUI/SpringBoard/backboardd，采集 SceneManager 与 TextInputUI 相关 oslog DEBUG 通道；细项见报告 §8。


## 12. g35f 至 g35h 的探针覆盖

g35f 的启动日志记录了 InputUI constructor。g35g 发现输出有每秒 200 行的全局限额。g35h 提高限额后，记录到 InputUI 侧 11 个 hook 安装成功。拖动窗口里有 Preferences 的回调，InputUI 被监测的回调没有命中。已安装 hook 只覆盖列出的函数，另一路事件处理、已激活场景中没有再次调用激活函数，以及采样丢失仍需分别检验。

g35e 的 `kareqfocus` 记录区分了初始注册与 Preferences 的场景。SpringBoard 和 MercuryPoster 初始注册时的空句柄无法说明设置页请求解析失败。第 11 节中该轮的 remote-keyboard 层树显示 active、foreground。定位需要同一进程和时间窗中的正向调用记录与对应帧交付点。按续做约定，本题保留静态分析。

## 13. g35e 长短帧与手势位置的同窗对照

以 backboardd 连续编号的两个 `tl: s`（SwapEnd）为一对，将前一帧 `tl: v ... done`（复制完成）和后一帧 `tl: b`（SwapBegin）放入同一微秒时钟。下表统计两时刻之间位于该对帧内的时间。若后一帧已经在前一帧复制完成之前开始，这个间隔记为 0。配对要求四个时刻全部可读。

| 键盘拖动 | ≥100 ms 的帧对 | 其中复制完成至下帧开始的时长中位数 | 占各自帧间隔的比例中位数 | 同臂 <16.7 ms 帧对数与该段中位数 |
|---|---:|---:|---:|---|
| xza1 | 5 | 137.65 ms | 97.1% | 63 对，0 ms |
| xza2 | 9 | 123.11 ms | 97.4% | 17 对，6.17 ms |
| xza3 | 12 | 124.80 ms | 96.9% | 24 对，6.16 ms |

三组最长间隔分别发生在帧 595→596、908→909、1425→1426。总间隔分别为 183.19、190.53、166.55 ms，其中复制完成至下一帧开始占 179.05、186.10、162.91 ms。在这三个子窗口分别记录到 23、23、20 条 `tl: p` 触摸输入，均无 `tl: Q` 队列提交记录。例如帧 1425 于 1702912438 µs 完成复制，帧 1426 于 1703075345 µs 开始交换。由此能定位时间集中在哪个阶段，仍缺用户态在此阶段是否请求新画面的记录。

用输入纵坐标的局部极值识别折返，只计前后都有输入、能对应连续 swap 编号的折返点。xza3 已覆盖 8 次完整往返中可确定的 7 个内侧上端折返（屏高 0.68），其中 4 次落在超过 100 ms 的帧间隔。8 个下端折返（屏高 0.92）所在间隔为 16.13～25.30 ms。xza2 对应数字分别为 3/5、0/6，xza1 为 2/3、1/4。手势包含按键行和空格键下方区域，这些同机样本不能建立原厂键盘在各个位置的预期刷新率。

原始记录为 `kernel-12377-sdp1-g35e/run/s019.log` 至 `s031.log` 以及 `cmd-4.log` 至 `cmd-11.log`，手势定义见同轮 `tour.json`。按编号和时刻去重。使用第 11 节保存的输入窗口，因此 xza1 和 xza2 的起始部分未计入。复算脚本与逐对统计位于 `out/rca-2026-12-01/g35e-swap-begin.py`、`g35e-swap-begin.json`。

## 14. g35a 键盘区的面板锁存复算

用 `fef63bb` 的 [hitch.py](../../tools/k90auto/hitch.py) 重算第一臂 260.824～265.644 秒的触摸活动窗口。该工具按同一触点在连续锁存之间的位置变化选择样本，折返和迟到锁存仍计入。该窗口新旧算法选出相同的 78 个间隔。最长间隔 27 拍，即 120 Hz 下的 225 ms。20 个间隔达到 90 ms。74 个达到 25 ms 的间隔中，71 个只有交帧前的 P 段超过一拍。

最长间隔对应的 P／GPU／拷屏估计为 225.49／2.03／1.53 ms，各阶段估计的范围有重叠。下一步在同一输入和显示窗口采集客户端消费、按键图层变化及下一次 SwapBegin，确认交帧前的时间主要用在哪里。

## 15. 12 月 5 日的同轨迹对照

在设置列表和设置搜索键盘上分别执行同一纵向折返手势。触点横坐标为屏宽的 0.5，纵坐标在屏高的 0.68 和 0.92 之间移动。每组都记录了 600 个移动事件，面板按 120 Hz 计。

| 页面与条件 | 含触点移动的有效锁存间隔 | 最长间隔 | 至少 100 ms 的间隔 |
|---|---:|---:|---:|
| 列表 | 416 | 25.0 ms | 0 |
| 列表，采样 backboardd | 319 | 25.0 ms | 0 |
| 搜索键盘 | 82 | 233.3 ms | 19 |
| 搜索键盘，采样 backboardd | 49 | 183.3 ms | 10 |

逐一核对这 19 个键盘长间隔，每个都能配对上一帧复制完成和下一帧 SwapBegin。仅计两次锁存之间的交集，该段时长中位数为 77.80 ms，占各自锁存间隔的比例中位数为 71.9%。开启采样的 10 个长间隔对应 77.72 ms 和 71.8%。采样改变了观测到的间隔数量。统计覆盖连续移动中可配对的锁存，客户端何时请求新画面仍待验证。

只采 backboardd 的中断采样在列表拖动、键盘静止、键盘拖动期间分别取得 2,608、114、2,141 个样本。其中内核态样本分别为 1,487、73、1,586。键盘拖动中，有 389 个样本位于从 `workq_thread_set_max_qos` 调用的 ticket lock 争用路径，列表拖动为 85 个。采样表按函数累计，无法把这些样本逐个放入上述 100 ms 窗口，锁持有方及其与交帧的关系仍待定位。

按相邻 SwapEnd 编号另行配对，未开采样的键盘拖动最长间隔为 233.801 ms，其中前帧复制完至下一次 SwapBegin 占 229.325 ms。这段时间记录到 29 个触摸事件，GPU 提交数为 0。两种统计的端点分别是应用交帧和面板锁存。测试结束后清空了搜索框，采样开关和进程筛选均恢复为 0。
