# APNs 推送本机化设计（2026-12-25）

适用于 REDMI K90、iOS 26.6.2（`23G90`，`V57AP`）。本稿覆盖设备侧 `apsd` 连接 Apple 推送网关所需的客户端身份由谁签发、如何接入、卡点与可行性边界，属于离线设计。当前失败点与原始读数来自 [NX789J APNs 分析](../analysis/2026-12-11-nx789j-apns.md)。本稿只允许使用用户自己拥有的 Apple 设备签发的身份，不包含伪造设备激活状态、伪造证书属性或 FairPlay 设备类型的步骤。

## 1. 结论与适用范围

K90 的 `apsd` 在运行但从未连接 Courier，没有有效的客户端证书身份，`mobileactivationd` 只能给出未激活答案。设备本机无 SEP、无硬件 FairPlay，不能本机申请推送证书。唯一在约束界内的签发路线是用户自己的 Mac 一次性签发一份专用推送证书，再把身份文件转入设备，由设备侧 `apsd` 使用。

身份签发这一步在界内且可做。设备侧使用该身份时，`apsd` 是否必须强制 BAA 排除或必须读到已激活答案才能连上 Courier，当前未在 K90 验证，是决定可行性的卡点。若实测证明必须强制激活态或强制 BAA 排除，该部分超出本稿约束，须由用户决定是否放宽，未决定前不实现。本稿第 10 节给出测卡点的第一步。

## 2. 最可能调整的决策

### 2.1 推送身份由谁签发

- 选项 a（推荐，唯一在界内）：用户自己的 Mac 一次性签发。在关闭 SIP 的用户 Mac 或 macOS 虚拟机上，对 Apple 原版 `apsd` 的私有副本用 `DYLD_INSERT_LIBRARIES` 注入代码，用该 Mac 自带的 FairPlay 激活签名经 `albert.apple.com` 申请一份新的推送证书，私钥为可导出 RSA-1024，产出证书与私钥文件，全程不触碰 Mac 的 `/Library/Keychains/apsd.keychain`。证书由 Apple 为该 Mac 的身份签发，属于用户自有 Apple 设备产生的身份。
- 选项 b：设备本机签发。K90 无 SEP、无硬件 FairPlay，无法本机申请推送证书。不可行。

推荐选项 a，并注明这是一次性离线步骤，需要用户的 Mac，私钥强度为 RSA-1024。

### 2.2 身份材料存放与撤销

- 材料：PKCS#12 身份文件（证书加私钥）与可选口令文件。存放在设备受保护目录（建议 `/private/var/db/annibale-apns/`，权限 0600，不入库）。
- 撤销：移除设备上的身份文件即停止使用；证书与该 Mac 的身份绑定，可在签发侧按需作废。
- 私钥为可导出 RSA-1024，须 0600、不进日志、不入库。身份文件在 Git 忽略目录保存与转移。

### 2.3 对账号的影响

推送证书在该 Mac 的 FairPlay 身份下签发，与用户在设备上登录 Apple ID 分属不同链路。把该身份用于设备推送，会把设备的 APNs 客户端身份与该 Mac 的激活身份关联。对用户 Apple 账号的具体影响，包括是否影响该 Mac 的推送、是否触发账号风控，由用户评估决定。现有材料没有 K90 端到端推送到达的结果。

### 2.4 网络不可达时的表现

`apsd` 连不上 Courier 时退避重试，设备收不到远程推送，应用只能收到本机通知，不崩溃。K90 当前即处于此状态。

## 3. K90 当前失败点与原始读数

K90 从未连上 Courier，没有主 Token 与 Per-App Token。2026-12-19 留机取证的逐项读数（`apsd` 在运行但无 APNs 适配库映射、`aps.db` 只有四个系统 Topic 且收发消息均为 0 行、间隔 5 秒的 TCP 样本无 `apsd` 连接、`mobileactivationd` 只能给未激活答案、第三方应用唯一已送达通知为本机通知）见 [NX789J APNs 分析](../analysis/2026-12-11-nx789j-apns.md) 第 6 节，本稿不重复。

上述为确认事实。注入软件证书身份后 `apsd` 能否连上 Courier 为待测，卡点见第 4 节。

## 4. 能否在服务边界补齐与卡点

- 身份使用点在 `apsd` 进程内，没有可替换的外部守护进程边界，身份只能进入 `apsd`。
- 激活门：K90 `mobileactivationd` 返回未激活，账号与推送栈会先问它（见 [`mkjobs.py`](../../hackios-xnu-userland/userland/mkjobs.py) 注释）。`apsd` 的 Courier 认证是否以激活态为前置，待测。
- BAA：K90 无 SEP，硬件 BAA 认证无法成功。上游做法是强制 BAA 排除。强制 BAA 排除、以及任何强制激活态，可能离开本稿约束。
- 结论：签发在界内，设备侧身份注入是可起草的第 9 节例外。若设备上实测证明 `apsd` 必须强制激活态或强制 BAA 排除才能连 Courier，则在当前约束下端到端 APNs 不可行，须由用户决定是否放宽；在此之前先只测卡点。

## 5. 组件与接口

- 签发工具（在用户 Mac 上，一次性）：对原版 `apsd` 私有副本注入，调用 `-[APSCertificateProvisioner generateClientIdentity]`，产出 PKCS#12 身份文件。不入库，不随镜像分发。
- 设备侧适配库（新增）：注入 `apsd`，从设备受保护文件按 `SecPKCS12Import` 载入身份，替换 `apsd` 读取客户端身份的方法，使之使用载入的软件证书身份连接 `courier.push.apple.com:5223`。
- 打包接入：`apsd` 纳入作业放行（当前未在 `DENY`），身份文件随辅助盘放到受保护目录。

设备侧替换的方法为 `-[APSKeychainClientIdentityProvider _copyClientIdentityFromKeychain:]` 或等价的客户端身份读取方法，须在 `23G90` 的 `apsd` 反汇编核对后再最终确定。

## 6. 数据流

1. 用户在自己的 Mac 上一次性签发推送证书与私钥，得到 PKCS#12 身份文件。
2. 身份文件经 Git 忽略目录转入设备受保护目录。
3. 设备启动后 `apsd` 由 launchd 拉起，适配库载入身份并替换身份读取方法。
4. `apsd` 用软件证书身份向 `courier.push.apple.com:5223` 发起连接与认证。
5. 认证通过后取得主 Token 与 Per-App Token，注册 Topic，写入 `aps.db`。
6. 发送端向目标应用发推送，设备收包，应用回调并显示横幅。

第 4 步能否在不强制激活态或 BAA 排除下通过，是全链路的卡点，待测。第 5、6 步在第 4 步通过后才验收。

## 7. 失败处理

- 身份文件缺失或 `SecPKCS12Import` 失败时，适配库调用原方法，返回无身份，`apsd` 不连 Courier，与当前行为一致。
- Courier 连接失败时 `apsd` 退避重试，设备只保留本机通知。
- 身份文件校验：限定文件权限、大小上限与 PKCS#12 可解析，异常即放弃载入并回到原方法。

## 8. 密钥、令牌的保存与日志脱敏

- 私钥与 PKCS#12 身份 0600，不入库，不进日志。
- 主 Token、Per-App Token、设备 Token 不写入仓库文档，核对时只记录环境与 Topic 归属，不公开完整 Token。
- 签发工具不硬编码证书、私钥、序列号、口令或 Token，不打印私钥、证书、Common Name 或序列号。
- 原始数据库、plist 与完整日志保存在 Git 忽略目录，摘录入库前脱敏并检查可读字符串。

## 9. 限定范围的例外条文草案

本草案须用户确认后才写入 [AGENTS.md](../../AGENTS.md) 第 6 节例外，未确认前不实现。

- 进程：`apsd`。
- 方法：`-[APSKeychainClientIdentityProvider _copyClientIdentityFromKeychain:]` 或经反汇编确认的等价客户端身份读取方法。
- 返回值来源：从设备受保护文件按 `SecPKCS12Import` 载入的、由用户 Mac 签发的推送身份。
- 失败时回到原行为：文件缺失或导入失败时调用原方法，返回无身份，`apsd` 不连 Courier。
- 边界：只在 `apsd`、只替换身份读取方法，不伪造激活状态、不伪造证书属性或 FairPlay 设备类型。
- 激活门与 BAA：若设备实测证明 `apsd` 必须强制激活态或强制 BAA 排除才能连 Courier，该部分超出上述边界，须单独向用户汇报取舍并由用户决定是否放宽，未决定前不实现。

## 10. 分阶段实现与每阶段验收

| 阶段 | 工作 | 验收条件 |
|---|---|---|
| 0 离线 | 本设计稿，不改打包、不签发身份、不操作设备 | 文档通过 `python3 tools/check-docs.py` |
| 1 测卡点 | 用户提供 Mac 签发的身份并确认例外后，适配库载入身份并替换身份读取方法，`apsd` 纳入作业，不加激活或 BAA 强制 | 读回 `apsd` 是否尝试连 `courier.push.apple.com:5223`、握手是否完成、`mobileactivationd` 是否拦截、BAA 是否报错 |
| 2 按卡点决定 | 依阶段 1 结果走向 | 不需强制即连上则验收主 Token、Per-App Token、Topic 注册；必须强制则停下向用户汇报不可行与放宽约束的取舍 |
| 3 端到端 | 受控发送端向目标应用发测试推送 | 同时检查设备收包、应用回调与横幅，分别覆盖前台、后台、锁屏与重启 |

第一步测法：先做阶段 1，只载入身份、不加任何激活或 BAA 强制，读回 `apsd` 在 K90 上到底卡在哪一步，再据此判定可行性。

## 11. 停止条件与可行性边界

- 阶段 1 显示 `apsd` 必须强制激活态或强制 BAA 排除才能连 Courier，停下，判当前约束下端到端 APNs 不可行，交用户决定是否放宽。
- Courier 握手被服务端拒绝，停下记录服务端响应，不添加伪造步骤。
- 出现整屏闪烁、系统进程反复重启或隐私字段进日志，按真机约束停下退回 loader。
- 一个批次最多 3 轮；Token、私钥、序列号严禁进日志。

## 12. 与现有文档的关系

- 当前失败点与留机读数：[NX789J APNs 分析](../analysis/2026-12-11-nx789j-apns.md)。
- `23G90` `apsd` 激活门与 BAA 卡点静态反汇编：[S22 阶段 1 反汇编分析](../analysis/2026-12-28-s22-apsd-23g90-blocking-points.md)。
- 激活与服务前提：[FairPlay 与 App Store 可行性 §3.1](../analysis/2026-11-27-fairplay-appstore-feasibility.md)。
- 上游 APNs 做法对照：[上游对照 §3.3](../analysis/2026-12-01-upstream-review.md)。
- 作业放行与 `apsd` 现状：[`mkjobs.py`](../../hackios-xnu-userland/userland/mkjobs.py)。
