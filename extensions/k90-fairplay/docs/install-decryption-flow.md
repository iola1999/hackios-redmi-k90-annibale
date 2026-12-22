# 触发时机、重复执行与安装流程关系

本文对应维护者要求重点核对的两套机制：

1. **周期扫描**：`com.annabale.fpdecperiodic` → `/private/var/fpdec/fpdec --scan-installed --offline-decrypt --no-resign`
2. **安装后同步解密**：`inject_fp26.c` 对 `-[MIInstallableBundle finalizeInstallationWithError:]` 的 hook

结论先说清楚：**K90 当前实际生效的是第 1 套周期扫描；第 2 套代码存在于从 nx789j 引入的 `inject_fp26.c` 中，但当前 K90 部署没有为它提供所需路径/重签工具，因此不是当前有效触发路径。**

---

## 1. 当前 K90 的实际链路

```text
开机
 ├─ com.redwood.anisetted         常驻，本地 Anisette HTTP 服务
 ├─ com.annibale.anisetteurl      RunAtLoad 执行 redwood_bio_ctl anisette local
 │                                → 写 /private/var/hakios_sapd/anisette_url.txt
 ├─ com.annibale.sapd             启动 /private/var/hakios_sapd/sapd/sapd
 └─ com.annabale.fpdecperiodic    RunAtLoad + StartInterval=20
                                  → /private/var/fpdec/fpdec --scan-installed --offline-decrypt --no-resign

用户使用 App Store
 ├─ 登录 / 下载 / 安装请求进入已注入进程
 │    libatap、libstoretap、redwood26_store（Store/账号/安装进程）
 │    libbuysolve（appstored）
 │    libredwood26_fp（installd / installcoordinationd / fileproviderd，放行 SINF 校验）
 └─ 安装完成，.app 落到 /private/var/containers/Bundle/Application/<UUID>/<Name>.app

周期扫描（最多等待约 20 秒）
 └─ fpdec 遍历已安装 bundle
      ├─ 已是 cryptid=0：计入 binaries_already_clear 并跳过
      ├─ 仍是 cryptid=1：读取 SC_Info 的 sinf/supf，用本机账号凭证离线解密
      │    → 写临时文件 → fsync → 原子 rename 覆盖原 Mach-O（新 inode）
      └─ 缺少匹配凭证 / 文件未完整 / 解析失败：计入 errors，不改原文件，等下一轮
```

### 1.1 触发时机

| 阶段 | 由谁触发 | 是否执行离线解密 |
|---|---|---|
| 系统启动 | launchd 加载 4 个自定义 job | `fpdecperiodic` 因 `RunAtLoad=true` 立即执行一次；`anisetted`、`sapd` 常驻；`anisetteurl` 写配置后退出 |
| 登录/浏览/下载 | 注入的 Store/账号进程 | 否，不涉及 `fpdec` |
| 安装校验 | `installd` / `installcoordinationd` 中的 `libredwood26_fp.dylib` | 否，只负责放行/绕过安装阶段 FairPlay SINF 校验 |
| 安装完成后 | **`com.annabale.fpdecperiodic` 的 20 秒周期扫描** | 是，扫描已安装应用并离线解密 |
| 安装后想立即打开 | 应用进程自身 | 若正好落在两轮扫描之间，可能仍看到 `cryptid=1`，表现为启动失败/闪退；等待下一轮扫描（≤约 20 秒）后再启动通常恢复 |

### 1.2 与安装流程的关系

- `libredwood26_fp.dylib` 被注入 `installd`、`installcoordinationd`、`fileproviderd`，作用是让安装阶段接受 App Store 下发的 SINF，不负责解密应用页。
- 当前 K90 **没有**把离线解密挂在安装的 finalize 阶段；安装结束与解密开始之间有一个最长约 20 秒的窗口。
- 因此当前行为是“**安装完成 → 后台周期补解密 → 用户可启动**”，而不是“**安装完成瞬间应用已可启动**”。文档和 Issue 里不应描述成同步完成。
- 如果安装流程因 SINF 校验失败而回滚，应用不会落到 `Bundle/Application`，周期扫描自然不会处理它。

---

## 2. `inject_fp26.c` 中的安装 finalize 同步路径（当前 K90 未启用）

`source/upstream-redwood/userland/inject_fp26.c` 中确实存在：

- hook 目标：`-[MIInstallableBundle finalizeInstallationWithError:]`
- 前置条件：`/private/var/containers/Bundle/Application/.rw_fpdec_armed` 存在；不存在时快速返回
- 触发方式：优先 HTTP 通知 `redwood_anisetted`；否则在 `Bundle/Application` 写 `.rw_fpdec_req_<pid>_<seq>` 请求文件
- 等待：最多约 45 秒轮询请求文件被消费，超时后删除请求文件
- `redwood_anisetted` 侧默认调用：
  - 解密器：`/redwood/bin/redwood_fpdec`
  - 重签：`/var/jb/usr/bin/ldid`
  - 扫描参数带 `--resign <ldid>`，不是 `--no-resign`

K90 当前部署与这些默认值不一致：

| 项目 | nx789j 同步路径期望 | K90 当前实际 |
|---|---|---|
| 解密器路径 | `/redwood/bin/redwood_fpdec` | `/private/var/fpdec/fpdec` |
| 重签工具 | `/var/jb/usr/bin/ldid` | 不使用 `ldid`，参数为 `--no-resign` |
| armed 标记 | 由 anisetted 按凭证 + 解密器存在性维护 | 当前没有把 anisetted 的解密器路径改到 K90，因此该同步路径不应当被视为可用 |
| 触发来源 | 安装 finalize hook | `com.annabale.fpdecperiodic` 每 20 秒扫描 |

所以：

- **保留 `inject_fp26.c` 源码**是为了说明上游来源、安装阶段 SINF 放行逻辑以及未来可选的同步触发设计；
- **当前 K90 的有效解密实现是周期扫描**，不是这个 finalize hook；
- PR 不声称同步触发已验证；如果后续要启用，需要把 `redwood_anisetted` 的解密器/重签配置改为 K90 路径（或让 `fpdec` 在临时路径上支持 `--no-resign`），并重新测试安装动画期间的等待窗口与失败回滚。

---

## 3. 重复执行与幂等性

### 3.1 `fpdec` 自身的幂等逻辑

`redwood_fpdec.c` 中 `process_bundle()` 对每个待检查 Mach-O 的行为：

1. 解析 Mach-O 各架构 slice；
2. 若 `encrypted_count == 0`（即 `cryptid` 已为 0），执行 `binaries_already_clear++` 并 `continue`，不会重复写文件；
3. 只有存在 `cryptid=1` 的 slice 才进入解密；
4. 解密输出写到同目录临时文件，`fsync` 后通过 `rename()` 原子替换原 Mach-O；
5. 任一步失败会清理临时文件并保留原文件，不会留下半解密二进制。

因此同一应用被扫描多次时：

- 首次成功后，后续扫描看到 `cryptid=0` 直接跳过；
- 解密失败时原文件不变，下一轮扫描会重试；
- 不会因为 20 秒周期而反复解密已处理应用。

### 3.2 并发与锁

- 当前 `com.annabale.fpdecperiodic.plist` **没有** `flock` 或其它显式跨进程锁。
- 同一 launchd job 由 launchd 调度，通常不会在上一实例未退出时重入；`StartInterval=20` 是两次启动之间至少间隔 20 秒，不是强制重叠执行。
- 如果外部手工同时运行 `fpdec --scan-installed`，两个进程理论上可能同时看到同一 `cryptid=1` 文件并各自生成临时文件。由于每个进程都基于原文件解密、最后原子 rename，结果通常仍是完整明文，但这是**未加锁的并发**，不应作为“严格互斥”宣传。
- 正常路径下扫描耗时远短于 20 秒，且已解密应用会被跳过；如需严格保证，可后续增加 `/private/var/fpdec/state` 下的锁文件，但这不在当前已验证实现中。

### 3.3 扫描范围与默认参数

`redwood_fpdec.h` 当前默认值：

- 应用根目录：`/private/var/containers/Bundle/Application`
- 凭证目录：`/private/var/hakios/fairplay`
- 最多加载 32 个凭证（`RW_FPDEC_MAX_CREDS_LOADED`）
- 默认 `ldid` 路径：`/var/jb/usr/bin/ldid`（K90 通过 `--no-resign` 绕过）

当前 LaunchDaemon 命令：

```text
/private/var/fpdec/fpdec --scan-installed --offline-decrypt --no-resign
```

含义：

- `--scan-installed`：扫描上述应用根目录下的已安装 bundle；
- `--offline-decrypt`：使用本机凭证做用户态离线解密，不依赖 `/dev/hakios_fp` 内核实时解密；
- `--no-resign`：不调用 `ldid`，直接清零 `LC_ENCRYPTION_INFO_64.cryptid`（依赖 K90 hackios 当前 MiniAMFI/无签名策略；不是通用 iOS 行为）。

---

## 4. 失败与边界行为

| 情况 | 行为 |
|---|---|
| 没有 `.cred` 凭证 | `creds_loaded=0`，无法匹配的应用保持 `cryptid=1`，扫描计入未匹配/错误，不会破坏应用 |
| 应用正在安装、bundle 尚不完整 | `discover_bundle_targets()` 或读取 `SC_Info` 失败，计入 `errors`；下一轮重试 |
| 凭证与 `sinf` selector 不匹配 | 不写入原二进制，计入未匹配/错误 |
| 解密页面写入失败 | 删除临时文件，原 Mach-O 保留 |
| `rename()` 成功 | 新 inode 替换原文件，避免 XNU 旧 code-signing blob 缓存；这也是 K90 用 `--no-resign` 时仍能生效的关键之一 |
| 应用启动时还未被扫描到 | 会短暂失败/闪退；等待下一轮 20 秒扫描完成后再启动 |

---

## 5. 给维护者核对的最小结论

- 周期扫描入口：`templates/launchdaemons/com.annabale.fpdecperiodic.plist`；命令固定为 `--scan-installed --offline-decrypt --no-resign`，`StartInterval=20`、`RunAtLoad=true`、用户 `root`、无 `KeepAlive`。
- 安装后同步解密代码：`source/upstream-redwood/userland/inject_fp26.c` 的 `rw_fp_hook_mi_finalize_install()` + `redwood_anisetted.mm` 的自动扫描/请求处理；但按当前 K90 路径配置处于**未启用**状态。
- 重复执行：依赖 `cryptid=0` 跳过 + 临时文件原子 `rename`，非显式锁。
- 与安装流程：安装阶段只放行 SINF；解密发生在安装完成后由 launchd 周期扫描触发，存在 ≤约 20 秒窗口。