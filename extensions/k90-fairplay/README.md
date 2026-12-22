# K90 实验性 App Store / FairPlay 离线解密扩展（Issue #46 / Draft PR 提交包）

本目录是把 K90 外置 FairPlay 扩展整理成 Draft PR 的完整材料。对应 Issue：[#46](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/46)。

维护者 iola1999 在 Issue 中的要求：接受协作者邀请后新建分支并提交 Draft PR，PR 中提供源码和构建说明，并单独标明**周期扫描**与**安装后解密**的实现，方便核对触发时机、重复执行以及与安装流程的关系。

**当前状态：已作为 Draft PR 提交。** 目录放置、MPL-2.0 源码 vendoring、`libbuysolve.dylib` 源码缺口与 `atap.c` 版本一致性仍待维护者确认。

## 文件索引

| 文件 | 内容 |
|---|---|
| `PR_DESCRIPTION.md` | 可直接作为 Draft PR 描述的正文（含维护者关注点、验证清单、待确认项） |
| `docs/install-decryption-flow.md` | **重点**：周期扫描 vs 安装 finalize 同步路径的触发时机、幂等/并发、与安装流程关系 |
| `docs/architecture.md` | 技术架构、组件清单、运行时路径、v0.3.4 合并说明、验证结果与已知限制 |
| `docs/build.md` | 各组件构建命令、依赖、部署映射与配置合并步骤 |
| `docs/source-map.md` | 逐文件源码来源、许可证（MPL-2.0）、缺失源码与待确认事项 |
| `docs/safety-and-redlines.md` | 安全红线、脱敏清单与合规边界 |
| `templates/inject.conf.custom-lines.txt` | 纯 5 行 `inject.conf` 追加内容（已去掉注释行，避免被注入器误读） |
| `templates/launchd-cache-entries.txt` | `xpc/launchd.plist` 需补充的 4 条 LaunchDaemon 缓存路径 |
| `templates/launchdaemons/*.plist` | 4 个 LaunchDaemon 模板（无个人数据） |
| `source/k90/atap.c`、`storetap.c` | K90 侧注入库源码快照（`atap.c` 文件内标识为 v7，未逐字节验证与部署版本一致） |
| `source/upstream-redwood/` | 来自 `GIT-LINCC/nx789j-hakios-ios26` commit `2399474bf91ca7bde0b535b628e609440dfd3cf6` 的源码与依赖头文件；附 `LICENSE-MPL-2.0` 与 `fairplay_appstore_guide.md` |
| `ISSUE_DRAFT.md` | 已提交 Issue #46 的征询稿存档 |

## 核心结论（供快速核对）

1. **K90 当前有效解密路径是周期扫描**：`com.annabale.fpdecperiodic`（`StartInterval=20`、`RunAtLoad=true`）执行 `/private/var/fpdec/fpdec --scan-installed --offline-decrypt --no-resign`。
2. **安装 finalize 同步解密在当前 K90 未启用**：`inject_fp26.c` 里存在 `finalizeInstallationWithError:` hook，但 `redwood_anisetted.mm` 默认使用 `/redwood/bin/redwood_fpdec` 和 `/var/jb/usr/bin/ldid`，与 K90 部署路径不一致；当前不能描述为“安装完成即同步解密”。
3. **重复执行是幂等的**：`cryptid=0` 直接跳过；解密使用临时文件 + `fsync` + 原子 `rename()`，失败保留原文件。周期任务没有显式 `flock`，依赖 launchd 调度与幂等逻辑，不提供严格跨进程互斥。
4. **与安装流程的关系**：安装阶段只由 `libredwood26_fp.dylib` 放行 SINF；离线解密在安装后由周期扫描完成，存在最长约 20 秒等待窗口。
5. **源码缺口**：`libbuysolve.dylib` 未找到源码，仅保留部署路径与配置引用，不伪造、不附二进制；`sapd` 已在目标仓库 `hackios-xnu-userland/userland/src/sapd/` 提供，不重复携带。

## 提交前绝对不能上传的内容

- `/private/var/hakios/fairplay/*.cred`、`credential.bin`、任何 FairPlay 密钥或 selector
- Apple ID、密码、DSID、授权令牌、iCloud/APNs 数据
- 手机 UDID、序列号、IMEI、出厂 Wi-Fi MAC
- `boot_*.img`、`payload_*.bin`、`root_*.apfs`、`staging*` 目录中的预构建产物
- `redwood_*.log`、`sapd.log`、`anisetted.log`、`fpdec*.log` 等运行日志
- 从 IPSW/固件提取的 Apple 或厂商文件
- 许可证不明确的第三方二进制（含 `libbuysolve.dylib` 等未确认来源文件）

## 重要边界说明

该方案**不是原生 FairPlay**，不实现 `FairPlayIOKit`、`fairplayd.H2` 或硬件密钥链；它依赖用户本人 Apple ID 的 16 字节 FairPlay 凭证做安装后离线解密，只适用于本人购买或允许再分发的应用。项目 README 与可行性文档已明确将原生 FairPlay/App Store 排除在官方目标之外，因此应以“外置实验性扩展”而非“官方功能”提交。