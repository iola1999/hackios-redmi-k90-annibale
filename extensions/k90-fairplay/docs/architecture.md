# 技术架构：K90 hackios App Store 登录下载与安装后 FairPlay 离线解密

## 1. 定位与范围

- 目标设备：REDMI K90（annibale / SM8750），hackios iOS 26.6.2。
- 验证版本：项目 v0.3.3 与 v0.3.4。
- 性质：外置、opt-in、实验性扩展，不属于项目官方“原生 FairPlay”目标。
- 不涉及：`FairPlayIOKit`、`fairplayd.H2`、`FairPlayed` 原生实现；不修改内核 FairPlay 路径；不恢复硬件密钥根。
- 凭据边界：只使用用户本人 Apple ID 对应的 16 字节 FairPlay 凭证，仅处理本人购买或允许再分发的应用。
- 相关文档：触发时机与重复执行见 `docs/install-decryption-flow.md`；构建命令见 `docs/build.md`；源码/许可证缺口见 `docs/source-map.md`。

## 2. 总体链路

```text
App Store 登录
  └─ 本地 redwood_anisetted 提供 Anisette 数据
       └─ redwood26_store / libatap / libstoretap 注入 Store 与账号进程
            └─ 请求携带本地生成的 AMD/MD 签名，适配 Variant B 下载与 SINF
                 └─ appstored 下载 IPA，libbuysolve 处理购买/下载校验
                      └─ installd / installcoordinationd 安装，libredwood26_fp 放行 SINF 校验
                           └─ fpdec 扫描已安装应用，用个人 16 字节凭证离线解密 Mach-O 加密页
                                └─ 应用启动，无需硬件 FairPlay 实时解密
```

## 3. 组件清单

| 路径 | 类型 | 作用 |
|---|---|---|
| `/annibale/redwood/bin/redwood_anisetted` | 可执行文件 | 本地 Anisette 服务，监听本机并提供设备身份/签名数据 |
| `/annibale/redwood/bin/redwood_bio_ctl` | 可执行文件 | 当前扩展只用 `anisette local` 写入 `/private/var/hakios_sapd/anisette_url.txt`；其余 bio 子命令不在启用范围 |
| `/annibale/redwood/lib/redwood26_store.dylib` | 注入库 | 注入 Store/账号/安装相关进程，处理 Store 请求与 FairPlay/账号适配 |
| `/private/var/hakios_sapd/sapd/sapd`（数据盘运行） | 守护进程 | 辅助 SAPD 服务（源码在目标仓库 `hackios-xnu-userland/userland/src/sapd/`） |
| `/annibale/lib/libatap.dylib` | 注入库 | 注入 `AppStore`、`appstored`，拦截/补齐 App Store 请求 |
| `/annibale/lib/libstoretap.dylib` | 注入库 | 注入 `AppStore` 及测试工具，辅助 Store 请求链路 |
| `/private/var/fpdec/libbuysolve.dylib` | 注入库 | 注入 `appstored`，拦截 `AMSURLSession` 的 `buyProduct` POST；检测授权弹窗后重放 POST 并刷新 Anisette 请求头 |
| `/private/var/fpdec/libredwood26_fp.dylib` | 注入库 | 注入 `installd`、`installcoordinationd`、`fileproviderd`，放行安装阶段 SINF 校验 |
| `/private/var/fpdec/fpdec` | 可执行文件 | 读取应用 Mach-O 加密信息，使用 16 字节凭证离线解密 `__TEXT` 加密页 |
| `/private/var/fpdec/state/` | 数据目录 | fpdec 运行状态 |
| `/private/var/hakios/fairplay/<selector>.cred` | 用户数据 | 用户本人 Apple ID 的 16 字节 FairPlay 凭证，按 `user_id:key_id` 命名；不入仓库、不随镜像分发 |
| `/private/var/hakios_sapd/anisette_url.txt` | 用户数据 | 由 `redwood_bio_ctl anisette local` 写入，触发本地 Anisette 地址配置 |
| `/private/var/hakios_sapd/sapd/` | 用户数据 | SAPD 运行状态与 home |

> 源码位置：`source/k90/buysolve.c`（按设备回收的 `/private/var/fpdec/libbuysolve.dylib` 重建；默认 DSID 为占位符，编译时通过 `-DBUYSOLVE_DSID` 传入），详见 `docs/source-map.md`。

## 4. `etc/inject.conf` 最小追加行

在保持上游原有行不变的前提下，仅追加以下内容：

```text
/annibale/lib/libatap.dylib AppStore appstored
/annibale/lib/libstoretap.dylib AppStore annsh net_test store_test
/annibale/redwood/lib/redwood26_store.dylib AppStore appstored akd accountsd storekitd itunesstored jetpackassetd appleaccountd mobileactivationd amsaccountsd amsengagementd passd itunescloudd amsondevicestoraged adprivacyd promotedcontentd absd installd installcoordinationd cdpd cloudd bird cloudphotod dataaccessd calaccessd com.apple.sbd ProtectedCloudKeySyncing apsd ind familycircled
/private/var/fpdec/libbuysolve.dylib appstored
/private/var/fpdec/libredwood26_fp.dylib installd installcoordinationd fileproviderd
```

说明：v0.3.4 上游 `libannibale-vt.dylib` 行新增了 `mediaplaybackd replayd`，合并时必须保留上游版本，不要覆盖成旧行。

## 5. LaunchDaemon 清单

模板见 `templates/launchdaemons/`：

| Label | 作用 |
|---|---|
| `com.redwood.anisetted` | 常驻本地 Anisette 服务，KeepAlive |
| `com.annibale.anisetteurl` | 开机执行 `redwood_bio_ctl anisette local` |
| `com.annibale.sapd` | 启动 `/private/var/hakios_sapd/sapd/sapd` |
| `com.annabale.fpdecperiodic` | 每 20 秒执行 `fpdec --scan-installed --offline-decrypt --no-resign` |

此外，需要在 `xpc/launchd.plist` 的 `LaunchDaemons` 缓存中补充这些 plist 的路径，确保 launchd 能按 Label 加载。缓存路径清单见 `templates/launchd-cache-entries.txt`：

```text
/System/Library/LaunchDaemons/com.redwood.anisetted.plist
/System/Library/LaunchDaemons/com.annibale.anisetteurl.plist
/System/Library/LaunchDaemons/com.annibale.sapd.plist
/System/Library/LaunchDaemons/com.annabale.fpdecperiodic.plist
```

（实际路径按项目打包时 LaunchDaemon 在系统卷中的落点为准。`com.annabale.fpdecperiodic` 拼写保留原名，不要改成 `annibale`。）

触发时机、重复执行和安装 finalize 同步路径的核对见 `docs/install-decryption-flow.md`：当前 K90 有效路径是周期扫描；`inject_fp26.c` 中的 finalize hook 未在 K90 路径配置下启用。

## 6. 飞书/数据盘与 root 镜像分工

写入 root 镜像（只读系统卷）：

- `/annibale/lib/libatap.dylib`
- `/annibale/lib/libstoretap.dylib`
- `/annibale/redwood/bin/redwood_anisetted`
- `/annibale/redwood/bin/redwood_bio_ctl`
- `/annibale/redwood/lib/redwood26_store.dylib`
- `/annibale/etc/inject.conf` 的追加行
- 4 个自定义 LaunchDaemon plist
- 更新后的 `xpc/launchd.plist` LaunchDaemon 缓存

保存在数据盘（`/private/var`，升级/重启不清）：

- `/private/var/hakios/fairplay/*.cred`（用户本人凭证）
- `/private/var/hakios_sapd/`
- `/private/var/fpdec/{fpdec,libbuysolve.dylib,libredwood26_fp.dylib,state}`
- `/private/var/log/redwood_fpdec.log`、`/private/var/log/fpdec_periodic.log`、`/private/var/anisetted.log`、`/private/var/sapd.log`

这样升级只刷引导/root 镜像不会清掉登录数据和凭证；但不包含凭据的公开镜像也不应包含任何个人设备 MAC 或设备唯一信息。

## 7. v0.3.3 → v0.3.4 合并说明

v0.3.4 release 中与自定义文件同名的只有 `etc/inject.conf`。合并步骤：

1. 以 v0.3.4 root overlay 覆盖基线；
2. 保留自定义文件（`redwood/`、`libatap`、`libstoretap` 等）；
3. 重写 `etc/inject.conf`：自定义头两行 + v0.3.4 标准行（含 `mediaplaybackd replayd`）+ 自定义末尾三行；
4. 按 v0.3.4 生成/保留 `com.apple.mobile.keybagd.plist`；
5. 在 `xpc/launchd.plist` 中补充自定义 job 以及 v0.3.4 新增的 `com.annibale.orientd`、`com.apple.mobile.keybagd` 等缓存；
6. 重新生成 root APFS，封包时嵌入用户本人设备的 Wi-Fi 出厂 MAC（脚本从本机读取，不在仓库写死），刷入 iOS 槽位。

## 8. 验证结果（脱敏）

| 项目 | v0.3.3 | v0.3.4 |
|---|---|---|
| 系统启动、`/annibale/bin/orientd` 存在/运行 | — | 通过 |
| App Store 登录 | 通过 | 通过 |
| 点击“获取”下载安装（免费/本人账号应用） | 通过 | 通过 |
| 新安装应用离线解密后可打开 | 通过 | 通过 |
| 重启后配置/解密能力保持 | 通过 | 通过 |
| `redwood_anisetted`、`sapd`、`fpdec`、`appstored`、`installd`、`fileproviderd` 进程存在 | 通过 | 通过 |
| 数据卷保留（未清 `/private/var`） | 通过 | 通过 |

## 9. 与 nx789j 方案的异同

相同点（属于同一方法论/组件体系）：

- 本地 Anisette 提供设备身份，配合 Store 注入完成登录与购买请求；
- 使用用户本人 Apple ID 的 16 字节 FairPlay 凭证做用户态离线解密；
- 因为 K90 和 nx789j 都没有 Apple SEP/硬件 FairPlay，均不依赖硬件实时解密应用页。

不同点（K90 上的实际实现做了适配，并非照搬 nx789j 流程）：

- **解密触发方式不同**：nx789j 文档是在 `installd` 的 `finalizeInstallationWithError:` 阶段同步触发 `redwood_fpdec + ldid` 重签；当前 K90 方案主要由 `com.annabale.fpdecperiodic` 每 20 秒执行 `fpdec --scan-installed --offline-decrypt --no-resign` 周期扫描完成，安装完成后可能有极短等待窗口。
- **签名处理不同**：nx789j 使用 `ldid` 保留 entitlements 重签；K90 当前使用 `--no-resign`，依赖 hackios MiniAMFI 无签名策略的环境，不执行 ldid 重签。
- **注入与路径适配不同**：K90 root 路径为 `/annibale/...`，注入进程表、测试工具进程、LaunchDaemon 和 launchd 缓存均按 K90 iOS 26.6.2 与项目 v0.3.3/v0.3.4 重新配置；不是 nx789j 的原路径和原镜像布局。
- **凭证获取环境不同**：仅在用户本人 Apple ID 授权环境下，用 Intel macOS Music.app 等条件在本地提取个人凭证；不携带 nx789j 设备或他人的凭证。
- **版本集成不同**：K90 方案需要随项目 v0.3.3 → v0.3.4 重新合并自定义注入、库与启动项，未改变项目原生 FairPlay 路径。

## 10. 已知限制

- 依赖用户本人 Apple ID 的 16 字节凭证；换账号需要重新获取/导入对应 selector 凭证。
- 仅适用于本人购买或允许再分发的应用，不处理 Apple Arcade 等需要单独凭据的内容。
- 每次项目上游更新后需要重新合并自定义 dylib、inject.conf、LaunchDaemon 与 launchd 缓存。
- `fpdecperiodic` 为周期扫描（20 秒），新应用安装完成后存在极短等待窗口；如需“安装完成即解密”需进一步接入安装 finalize 阶段。
- 本方案不提供硬件 FairPlay 能力，也不应被描述为原生 FairPlay。
- 不保证所有应用可用：带 App Attest、DeviceCheck、强反调试/越狱检测或应用内购买校验的应用需逐个验证。