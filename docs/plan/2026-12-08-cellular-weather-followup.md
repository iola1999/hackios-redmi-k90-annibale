# 蜂窝网络与天气的遗留问题和后续方向（2026-12-08）

本文整理 12 月 8 日夜间批次结束时蜂窝网络（P13）、天气签名（S12）与功耗（P23）尚未解决的问题，以及可试的方向。轮次读数和判据在各专题文档展开，这里只给结论和出处。适用版本：内核 `432c7a29`、用户态 `15a40ad`、iOS 26.6.2（23G90）。

## 1. 当前接入方式

原版 CommCenter、BBUpdater 都没有改写。[AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守) 授权的「改写系统二进制副本」做法至今没有用到，[P13 分析](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md)里也没有改写记录。现在的做法是由内核基带桥扮演 Apple 基带，把标准 QMI 转给真实的高通 MPSS。

基带这一层的「已激活」由桥模拟：

- BBUpdater 的 Sahara 交换由桥接收；BBUpdater 需要的 APTicket 是 `mkbbfw.py` 写入的未签名 IM4M，只列出 loader 的模拟身份（[P13 9.22.2](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9222-放入-apticket-后进入-amss)）。
- Apple 私有服务 BSP（`0xe2`）按 Coachz 的做法应答：芯片信息 `0xb001`、激活登记 `0xb00c` 及激活指示（状态为已激活、已预配、SIM 锁接受）（[P13 9.22.3](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9223-bsp-最小应答与实体基带接入)）。默认只发 iPadOS 17 的五个 TLV；`bb_sim_activation=1` 时另发 23G90 的激活结果、卡的 ICCID 与 IMSI、64 位序列号。
- NAS、DMS、UIM、WMS、VOICE 等标准服务经 QMUX 到 QRTR 转给 MPSS，CommCenter 的全部 NAS 客户端共用一个模块端口。
- 桥自行应答的请求：五条 COEX Apple 扩展、`modem_no_wds=1` 下的附着 APN、绑定卡 2 的 NAS 请求、只带 Apple 扩展 TLV 的 `0x33`，以及 20 秒内模块没有应答的请求（[P13 9.22.5](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9225-复位后不再恢复与-commcenter-的复位来源)）。

设备这一层的激活不是真实结果：

- SpringBoard 的 `SBLockdownManager _setupActivationState` 由既有注入库改为已激活（[`inject_sb26.c`](../../hackios-xnu-userland/userland/src/inject/inject_sb26.c)，早于本批次）。这是一处方法交换，属于 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守) 要求逐步移除的类型。
- `mobileactivationd` 报 `Unbrick failed`，CommCenter 的数据设置记录 `kDataNotSupported{ActivationStatus failed in DataSettings}`，移动数据在激活检查处被拦下（[P13 9.22.3](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9223-bsp-最小应答与实体基带接入)）。

## 2. 蜂窝网络

### 2.1 共用 NAS 端口停顿 ⚠️

- 现象：模块在共用端口上收到 CommCenter 的某条 `0x33` 后不再应答任何 NAS 请求，本次开机不再注册。`k24`、`k35` 的起点是只带 Apple TLV（`0xa5`、`0xa4`、`0xa6`）的 `0x33`；`daily-k36b` 的起点是带标准 TLV `0x31` 与 Apple TLV `0xa0` 的混合请求。同一条请求在其他开机中有应答。
- 已做：`k36` 起只带 Apple TLV 的 `0x33` 由桥应答，带这条规则、进入 NAS 阶段的 9 次开机中 8 次注册到 5G。
- 已知：`k35` 停顿后结束 CommCenter 进程，桥开的新端口先应答约 60 条请求，再遇到同样的请求又停住。
- 方向一：转发 `0x33` 前去掉类型 `0xa0` 及以上的 TLV，只剩标准 TLV 时再转发，去空后由桥应答。
- 方向二：共用端口上 NAS 请求超过时限无应答时，关闭并重开该端口，重放卡 1 的 Bind Subscription（`0x45`）与 Register Indications（`0x03`）。
- 方向三：从 MPSS 侧日志查 `0x33` 处理卡在哪里，确认停顿是否只和 Apple TLV 有关。
- 验收：连续 10 次开机均注册，且卡刷新后恢复注册。

### 2.2 卡刷新后的恢复 🔍

- 中国移动卡在就绪后约 110～117 秒出现一次卡刷新（`k26`、`k29`）。共用端口的订阅修复后，`k31` 刷新后自行重新注册到 5G。
- `k36` 起的几轮观察时间较短，没有记到刷新，修复后的恢复只有 `k31` 一次记录。
- 方向：记录 UIM 刷新指示的原因和模式，确认刷新由卡、网络还是 CommCenter 的操作触发；延长留机时间复核恢复。

### 2.3 5G 下信号格为空 ❌

- `k36c` 的 CommCenter 日志：`Data-only attached, reporting zero bars`。5G 只有分组域注册，没有 CS 附着也没有 IMS 注册时，CommCenter 把信号格定为 0。
- LTE 注册时信号格正常（`native-bars` 轮显示 3 格）。
- 方向一：接通 IMS 注册（VoNR／VoLTE），依赖移动数据通路（第 2.7 节）。
- 方向二：用户选「4G」时让模块留在 LTE 并完成联合附着，依赖第 2.4 节。

### 2.4 设置中的「4G」选项无效 ❌

- 「语音与数据」由「自动 5G」改为「4G」时，CommCenter 只发出只带 Apple TLV 的 `0x33`：`0xa5` 由 1 变为 0，`0xa4`、`0xa6` 同时变化（`k36e`）。设置保持「4G」时，CommCenter 每次开机都发 `0xa5=0`（`k37b`）。
- `k37`、`k38` 把 `0xa5` 转成模块的模式偏好（TLV `0x11`，去掉 NR5G 位）。模块答成功，仍注册在 5G。改动已撤回，补丁保存在 Git 忽略的 `docs/progress/evidence/k90auto/cellular-native/k38-5g-switch.patch`。
- 对照：`k33` 在注册之后发出不含 5G 的设置，模块转到了 LTE，但随后只有紧急服务。
- 方向：在注册后重发；用 NAS Get System Selection Preference（`0x34`）读回模块实际生效的设置；查模块的运营商策略是否覆盖了模式偏好；核对 `0xa4`、`0xa6` 的含义。
- 设备上的设置已改回「自动 5G」。

### 2.5 状态栏制式文字 🔍

- LTE 下状态栏显示 `LTE`，国行 iPhone 显示 `4G`。5G 仅数据注册时信号格为空，也没有制式文字。
- 方向：在 23G90 的 CommCenter 与 SystemStatus 中查 LTE 显示名的取值条件（运营商包、地区或设备配置），用 `dsc.py` 或 `idalib-mcp` 定位。

### 2.6 短信 ❌

- 默认参数：点发送后 CommCenter 记录 `Cannot compose SMS [ready: false, ecbm for text: false, bb activated: false]` 和 `Sending SMS not allowed`，请求不发给基带（`k36c`）。
- `bb_sim_activation=1`：短信控制器的 `baseband activated` 变为真，CommCenter 发出 WMS Raw Send（`0x20`）三次，模块都答 `0x35`（`QMI_ERR_NETWORK_NOT_READY`），这时只有 5G 分组域注册（`k36d`）。
- 同一参数的 `k37` 在 BSP 激活应答后停住，没有设置工作模式，结束 CommCenter 进程后仍然停住，原因未查。
- 方向一：在 CommCenter 中查短信控制器的 `baseband activated` 来自激活指示的哪一项，确认最少需要哪几个 TLV。
- 方向二：用完整的 CommCenter 启动日志查 `k37` 停住的位置，解决后再考虑把 `bb_sim_activation=1` 设为默认。
- 方向三：网络侧需要 LTE 的 CS 附着（经 SGs 发短信）或 IMS 注册，依赖第 2.3、2.4 节。
- 其他：WMS `0x3c`、`0x43` 偶有模块无应答，由桥代答，影响未查。
- 验收：发往 10086 的短信送达并收到回复。

### 2.7 移动数据 ❌

- 日常参数 `modem_no_wds=1`：桥拒绝 CommCenter 的 WDS 客户端，附着 APN 由桥应答，IPA／GSI 数据通路未接入。
- 设备激活检查拦下数据设置（第 1 节）。上游 [Coachz 说明](../analysis/2026-11-12-upstream-review.md#8-12-月-7-日补查蜂窝网络)提到 iPadOS 17 的 CommCenter 在缺少 Apple 延期票据时阻止上网上下文，Coachz 改写了其中一处条件分支；23G90 是否有同样的检查待查，改写须按 AGENTS.md §6 记录。
- 方向：先接通 IPA 收发（见 [P13 WDS 待办](../backlog/platform.md)），再处理激活检查。
- 验收：`pdp_ip0` 双向流量，按接口抓包与受控对端核对。

### 2.8 语音通话 🔍

- 12 月 8 日凌晨用户实测来电立即挂断，之后未再测。
- 通话需要 CS 回落或 IMS，还需要基带语音与 ADSP 音频之间的通路。
- 方向：先在 LTE 且 CS 附着时核对 QMI VOICE 的来电指示与应答，再处理音频通路。

### 2.9 MPSS 停止后无法恢复 ⚠️

- 语音优先时模块约 90 秒后离开 5G，随后 MPSS 断言 `DS_3GPP_BEARER_SWITCH_COMPLETE_IND not rcvd from DS in 2600ms`；推测与 IPA 未初始化、数据承载无法迁移有关，未证实。日常改为数据优先后未再出现。
- 任何 MPSS 停止或 CommCenter 的 DMS 复位（模式 4）之后，PAS 重启都完成不了，本次开机内蜂窝失效（[P13 9.22.4](../analysis/2026-12-01-rca-p13-baseband-sahara-sbl.md#9224-nas-共用端口与基带的承载切换崩溃)）。
- 方向：补齐 SSR／PAS 重启路径；IPA 接通后复测语音优先下的制式切换。

## 3. 天气签名

### 3.1 sapd ✅

- 已完成：[`userland/src/sapd`](../../hackios-xnu-userland/userland/src/sapd/README.md) 由 `userland/build.sh`（`FLASHBOOT=1`）默认编入启动卷 `flashboot.apfs` 的 `/bin/sapd`（运行期为 `/private/preboot/bin/sapd`，总镜像 4.6 MiB），`MESCAL=1` 默认纳入开机 `rc.jobs` 自启。设备上已有缓存时冷启动约 7.03 秒建立 SAP 会话（`mescal3` 轮），全新空缓存首次连 Wi-Fi 时 47.7 秒自动拉取并按 SHA-256 校验落盘 4 个 Apple `CoreFP` 文件后建立会话（`mescal4` 轮）；真机 `POST /sign` 对 20 字节 `SHA-1` 摘要每次返回 501 字节签名（61～414 毫秒）。
- Go 1.26 构建的版本在设备上因 `SIGILL` 退出，出错指令为 `mrs x1, cntfrq_el0`；构建脚本已固定 go1.25.5（第 5.1 节）。
- Unicorn 以 GPL-2.0 静态链接，`tools/release/build-release.py` 已随包附带 Unicorn（GPL-2.0）与 ipatool（MIT）许可证，并自动生成完整对应源码包 `hackios-k90-vX.Y.Z-sapd-src.tar.gz`。

### 3.2 Mescal 签名转发 ✅

- 2026-12-25 用户授权：在 `Weather`、`WeatherWidget`、`com.apple.weatherkit.authservice` 进程内就地改写 `WDSJWTMescalSigner.sign` 入口（`0x1b857b70c`，Swift 直连），计算 20 字节 `SHA-1` 摘要后转发到本机 `sapd`（合成标识 `020000000001`），失败回原函数。方案、实测路径与改写登记见 [S12 设计 §11](2026-12-20-s12-mescal-forwarding-design.md#11-天气签名本机化方案已定进程内就地改写)，例外正文已写入 [AGENTS.md §6](../../AGENTS.md#6-根因定位与原生对齐约定必须遵守)。
- 2026-12-25 `mescal3`、`mescal4` 轮与交互复测端到端通过：`WeatherWidget`、`Weather` 与 `com.apple.weatherkit.authservice` 全部从 `https://weatherkit.apple.com/v3/token` 取得 `HTTP 200` JWT，组件冷启动自动拉回 `airQuality`、`weatherAlerts`、`weatherChange` 等全部产品并渲染出实时温度与天气现象；主程序 17 个实时预报请求全部 `HTTP 200`，搜索新城市立即返回结果。打包开关 `MESCAL=1` 已默认启用（可设 `MESCAL=0` 关闭）。

## 4. 功耗

- 12 月 14 日修正 ITS 物理页对齐，完成 LPI 和 C4 的锁屏对照。LPI 候选保存在内核仓库忽略的 `out/wifi-lpi-candidate/wifi-lpi-aligned.patch`。尚需验证保留硬件状态的温返回和长时间待机，见 [P23 §11.23～§11.24](../analysis/2026-12-01-rca-p23-idle-power-gap.md#1123-its-表的物理对齐与-wi-fi-工作队列12-月-14-日)。
- 实体基带开启后的锁屏读数只测过 LTE 注册（1.543 W，与关闭时相当）。5G 数据优先下的锁屏功耗未测。

## 5. 内核与工具

### 5.1 EL0 读取计时器寄存器 🔍

- Go 1.26 的 arm64 运行时在 EL0 读 `CNTFRQ_EL0`、`CNTVCT_EL0`，本机内核拦截，进程收到 `SIGILL`。
- 方向：核对 iPhone 内核是否允许用户态读这两个寄存器；如允许，在本机内核对齐 `CNTKCTL_EL1` 的设置，并检查 commpage 的用户态时基。

### 5.2 诊断注意事项

- CommCenter 启动时日志量很大，`OSLOG=CommCenter` 必须配窄的 `OSLOG_MATCH`；每个进程最多转发 4,000 行，`ctivat` 这类宽词会被 XPC 连接日志占满。
- `cycle.py` 的 `--boot-args` 只取最后一次，多个参数写成一个带空格的字符串；`--tour` 的 `home@20*1` 在 zsh 中要加引号。
- 状态读取：`kern.annibale.bb_sahara` 的 `nas_reg`、`nas_radio`、`answered_here`、`mpss_stops`、`dms_sets` 可直接判断注册、桥代答次数和复位。

## 6. 工作区遗留

- 顶层仓库在 `out/` 下还有 3 个早于本批次的 worktree（`p13-rmtfs-prefix`、`p13-service-state-docs`、`p13-uim-events`），来源会话不明，未处理。
- `docs/progress/evidence/k90auto/cellular-native/` 中仍有 41 个没有对应 PNG 的 `.raw` 截图。
- 设备停在 `daily-k36c` 轮的 iOS 桌面（内核 `12377-cc-k36`，默认参数），已注册 5G；下次启动测试轮时由 `cycle.py` 收敛到 loader。
