# [Draft] ext: add opt-in K90 FairPlay/App Store post-install decryption extension

> 关联 Issue：#46
> 状态：Draft，等待维护者确认目录位置、许可证放置与 `buysolve.c` 重建来源后再转正式 PR。
> 本 PR **不包含**任何二进制、镜像、日志、Apple 系统文件/固件、FairPlay 凭据或个人设备信息。

## 1. 这个 PR 做什么

在 `extensions/k90-fairplay/`（路径可按维护者要求调整）新增一份**外置、opt-in、实验性**的 K90 扩展材料，使 hackios iOS 26.6.2 上可以：

- 通过本地 Anisette + Store/账号进程注入完成 App Store 登录与下载安装；
- 安装阶段由 `libredwood26_fp.dylib` 放行 SINF 校验；
- 安装完成后由数据盘上的 `fpdec --scan-installed --offline-decrypt --no-resign` 使用用户本人 Apple ID 的 16 字节 FairPlay 凭证做离线解密；
- 不实现原生 `FairPlayIOKit` / `fairplayd.H2`，不修改内核 FairPlay，不影响项目默认构建与原有 TrollStore 路径。

## 2. 维护者要求重点核对的实现：周期扫描 vs 安装后解密

### 2.1 周期扫描（K90 当前实际生效路径）

- 模板：`templates/launchdaemons/com.annabale.fpdecperiodic.plist`
- `RunAtLoad=true`、`StartInterval=20`、`UserName=root`、无 `KeepAlive`
- 命令：

```text
/private/var/fpdec/fpdec --scan-installed --offline-decrypt --no-resign
```

- 扫描目录：`/private/var/containers/Bundle/Application`
- 凭证目录：`/private/var/hakios/fairplay`（最多加载 32 个凭证）
- 触发时机：开机立即跑一次，之后每 20 秒一轮；应用安装完成到下一轮扫描之间存在最长约 20 秒窗口。
- 重复执行：`redwood_fpdec.c` 的 `process_bundle()` 遇到 `cryptid=0` 会 `binaries_already_clear++` 并跳过；解密通过临时文件 + `fsync` + 原子 `rename()` 完成，失败保留原文件。周期扫描本身没有显式 `flock`，依赖 launchd 单实例调度与上述幂等逻辑；外部手工并发调用不属于严格互斥保证。
- `--no-resign`：不调用 `ldid`，直接清零 `LC_ENCRYPTION_INFO_64.cryptid`，依赖 K90 hackios 当前 MiniAMFI/无签名策略，不是通用 iOS 可用方案。

### 2.2 安装 finalize 同步路径（源码存在，但当前 K90 未启用）

- 代码位置：`source/upstream-redwood/userland/inject_fp26.c`
  - `rw_fp_hook_mi_finalize_install()` hook `-[MIInstallableBundle finalizeInstallationWithError:]`
  - 需要 `/private/var/containers/Bundle/Application/.rw_fpdec_armed` 存在；
  - 通过 HTTP 或 `.rw_fpdec_req_<pid>_<seq>` 请求 `redwood_anisetted`，最多轮询约 45 秒。
- `redwood_anisetted.mm` 默认调用 `/redwood/bin/redwood_fpdec` 并带 `--resign /var/jb/usr/bin/ldid`。
- K90 当前部署与默认值不一致：解密器在 `/private/var/fpdec/fpdec`，且使用 `--no-resign`，没有 `/var/jb/usr/bin/ldid`。因此**该 finalize 同步路径不是 K90 当前有效路径**，文档和 Issue 不应描述为“安装完成即同步解密”。
- 保留该源码用于说明上游来源、安装阶段逻辑和未来可选的同步触发改造；完整核对表见 `docs/install-decryption-flow.md`。

### 2.3 与安装流程的关系

```text
安装阶段：libredwood26_fp 只负责 SINF 校验放行
   ↓
安装结束：.app 落到 Bundle/Application
   ↓（≤约 20 秒窗口）
周期扫描：fpdec 发现 cryptid=1 → 离线解密 → 原子替换
   ↓
应用可启动
```

若在扫描完成前立即打开新装应用，可能短暂失败/闪退；等待下一轮扫描后恢复。

## 3. 变更内容（建议目录）

```text
extensions/k90-fairplay/
├── README.md
├── PR_DESCRIPTION.md
├── docs/
│   ├── architecture.md
│   ├── install-decryption-flow.md
│   ├── build.md
│   ├── source-map.md
│   └── safety-and-redlines.md
├── templates/
│   ├── inject.conf.custom-lines.txt
│   ├── launchd-cache-entries.txt
│   └── launchdaemons/*.plist
└── source/
    ├── k90/{atap.c,storetap.c,buysolve.c}
    └── upstream-redwood/
        ├── LICENSE-MPL-2.0
        ├── fairplay_appstore_guide.md
        ├── userland/*.c *.h *.m *.mm
        └── patches/xnu-12377/added/bsd/sys/redwood_camera.h
```

所有文件均为新增的 opt-in 材料；不修改项目顶层构建脚本、默认镜像、默认 `inject.conf` 或既有文档。

## 4. 源码来源与许可证

- `source/upstream-redwood/` 来源：`GIT-LINCC/nx789j-hakios-ios26`，commit `2399474bf91ca7bde0b535b628e609440dfd3cf6`；原仓库声明 MPL-2.0，`LICENSE-MPL-2.0` 已原样保留。MPL-2.0 为文件级 copyleft，是否接受在 MIT 仓库内以子目录 vendoring，请维护者确认。
- `source/k90/atap.c`、`source/k90/storetap.c`：K90 侧适配源码快照（`atap.c` 文件内为 v7 标识，当前设备运行版本未逐字节验证；`storetap.c` 含 v17/v18 适配注释；旧有硬编码个人 DSID 兜底值已移除，改为 `TAP_FALLBACK_DSID` 宏，默认空）。
- `source/k90/buysolve.c`：按设备回收的 `/private/var/fpdec/libbuysolve.dylib` 重建；默认 DSID 为 `YOUR_DSID` 占位符，构建时通过 `-DBUYSOLVE_DSID` 传入本人 DSID，不提交任何真实 DSID。
- 构建依赖：apple-auth v0.1.3（`98c862f`, MIT）、MbedTLS v3.6.2（`107ea89`）仅通过构建说明引用，不随 PR 分发。
- `sapd` 已存在于目标仓库 `hackios-xnu-userland/userland/src/sapd/`，不重复携带。
- 详细清单与逐文件说明见 `docs/source-map.md`。

## 5. 构建说明

见 `docs/build.md`，包含：

- `libredwood26_fp.dylib`、`libredwood26_store.dylib`、`fpdec`、`redwood_anisetted`、`redwood_bio_ctl` 的 arm64e 编译命令；
- K90 `libatap.dylib`、`libstoretap.dylib` 的 NDK clang 21/lld、`-target arm64-apple-ios16.0` 编译说明；
- K90 `libbuysolve.dylib` 的 arm64e `-O0` 编译命令与 `-DBUYSOLVE_DSID` 脱敏参数说明；
- root 只读卷与 `/private/var` 数据卷的部署路径对照表；
- `inject.conf` 5 行纯配置追加、4 个 LaunchDaemon 模板与 launchd 缓存路径。

说明：`atap.c` 源码标识与部署版本的关系尚未逐字节验证，且部分 K90 打包脚本未保留，因此不声称可字节级复现现有设备二进制；若维护者要求，可补最小构建脚本并在干净环境验证。

## 6. 来源说明与不在本 PR 中的内容

- **`libbuysolve.dylib` 来源说明**：原始临时源码 `/tmp/stage4_build/buysolve.c` 未保留，本 PR 提供的是按设备回收的部署二进制重建的 `source/k90/buysolve.c`；默认 DSID 为占位符，真实 DSID 由使用者编译时自行传入。
- 不包含任何 `.dylib`、可执行文件、`boot_*.img`、`root_*.apfs`、日志、`.cred` 凭证。
- 不包含 Apple 系统文件/固件、IPSW 提取物、设备 UDID/序列号/IMEI/MAC、Apple ID 或密码。
- 不修改 Android `boot_a`、`vendor_boot`、GPT、LUN5、modem/persist 分区，不清 `/private/var` 数据卷。

## 7. 验证记录（脱敏）

历史设备验证（项目 v0.3.3 与 v0.3.4）：

- 系统启动正常，自定义 LaunchDaemon 与注入进程存在；
- App Store 登录、免费/本人账号应用点击获取、下载安装通过；
- 新安装应用等待周期扫描后可正常启动；
- 重启后 `/private/var` 凭证、anisette 配置与已解密应用保持可用；
- v0.3.4 合并时保留 `orientd`、`keybagd`、`mediaplaybackd/replayd` 等上游改动。

复测清单：

- [ ] `launchctl print system/com.annabale.fpdecperiodic` 显示 `StartInterval=20` 且 job 已加载；
- [ ] `fpdec --inspect <App.app>` 对已处理应用显示 `cryptid=0`；
- [ ] 连续多轮扫描无重复解密、无 `errors` 累积；
- [ ] 安装后立即启动 vs 等待 20 秒后启动的行为符合文档描述；
- [ ] 重启后功能保持；
- [ ] 未触碰 Android/基带/校准分区与数据卷。

## 8. 请维护者确认

1. 目录放在 `extensions/k90-fairplay/` 是否合适，还是希望改成 `docs/` + `tools/` 分布；
2. 是否接受 MPL-2.0 的 nx789j 源码以子目录形式随 MIT 仓库提交并保留 `LICENSE-MPL-2.0`；
3. 是否接受 `buysolve.c` 以“按部署二进制重建源码、默认 DSID 占位”的形式提交；
4. 是否需要把 `inject_fp26.c` 的 finalize 同步触发正式适配到 K90 路径（属于后续功能，不在当前 Draft 范围）；
5. `source/k90/atap.c` 是否要按设备实际版本补齐到一致快照后再转 Ready for review。