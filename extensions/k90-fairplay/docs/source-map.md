# 源码、许可证与缺口对照

本文件说明提交包内每份源码的来源、用途、许可证线索和已知缺口，避免评审时误以为所有二进制都能由包内源码完整复现。

## 1. 许可证

| 范围 | 许可证 / 来源 | 处理方式 |
|---|---|---|
| K90 目标项目（`iola1999/hackios-redmi-k90-annibale`） | MIT（项目既有顶层声明） | 本扩展作为独立子目录提交，不改动原有 LICENSE |
| `source/upstream-redwood/` 来自 `GIT-LINCC/nx789j-hakios-ios26` | 仓库声明 MPL-2.0；原仓库 `LICENSE-MPL-2.0` 已原样附在 `source/upstream-redwood/LICENSE-MPL-2.0` | 保留原文件、版权头和许可证副本；MPL-2.0 为文件级 copyleft，提交前请维护者确认是否接受在 MIT 仓库内以 `extensions/k90-fairplay/source/upstream-redwood/` 子目录 vendoring |
| `source/k90/atap.c`、`storetap.c`、`buysolve.c` | K90 侧自研适配源码，无第三方二进制；`buysolve.c` 按部署二进制重建 | 随 PR 以源码形式提供，供维护者审阅；`buysolve.c` 的 DSID 用占位符，不入库真实值 |
| `apple-auth`、`MbedTLS` | apple-auth v0.1.3 (commit `98c862f`, MIT)；MbedTLS v3.6.2 (commit `107ea89`) | 仅作为构建依赖说明，不随包分发源码或静态库 |
| `sapd` | 目标项目 `hackios-xnu-userland/userland/src/sapd/` 已有 | 本包不重复携带 |

上游参考仓库与提交：

- Repo: `https://github.com/GIT-LINCC/nx789j-hakios-ios26`
- Commit: `2399474bf91ca7bde0b535b628e609440dfd3cf6`
- 下载方式：按仓库原始相对路径保存到 `source/upstream-redwood/`；`userland/` 与 `patches/xnu-12377/added/bsd/sys/` 目录结构保持相对引用关系，使 `redwood_bio_cam.h` 中的 `#include "../patches/xnu-12377/added/bsd/sys/redwood_camera.h"` 可直接解析。

## 2. 源码清单

### 2.1 K90 专属源码（`source/k90/`）

| 文件 | 对应部署产物 | 用途 | 备注 |
|---|---|---|---|
| `atap.c` | `/annibale/lib/libatap.dylib` | `AppStore` / `appstored` 注入，观察并自动确认 buyProduct 授权对话框 | 文件头与日志字符串仍写 v7，当前设备运行版本与源码快照是否完全一致未验证 |
| `storetap.c` | `/annibale/lib/libstoretap.dylib` | `AppStore` 及测试工具注入，观察 `NSURLSessionTask` 的恢复/取消/完成 | 文件内注释含 v17/v18 适配说明；日志写入 `/private/var/tmp/storetap.log`，日志不入库；DSID 兜底值改为 `TAP_FALLBACK_DSID` 宏（默认空，不提交真实 DSID） |
| `buysolve.c` | `/private/var/fpdec/libbuysolve.dylib` | 注入 `appstored`，拦截 `AMSURLSession` 的 `buyProduct` POST；检测授权弹窗后重放 POST 并设置 Anisette 头 | 按设备回收的部署二进制重建（见 2.4）；真实 DSID 不提交，构建时通过 `-DBUYSOLVE_DSID` 传入 |

### 2.2 上游 redwood 源码（`source/upstream-redwood/userland/`）

| 文件 | 对应部署产物 | 用途 | 备注 |
|---|---|---|---|
| `redwood_fpdec.c` / `redwood_fpdec.h` | `/private/var/fpdec/fpdec` | 已安装应用的 FairPlay `cryptid=1` 离线解密核心；支持 `--scan-installed`、`--offline-decrypt`、`--no-resign`、`--inspect` | 周期扫描实现主体；凭证默认目录 `/private/var/hakios/fairplay` |
| `inject_fp26.c` | `/private/var/fpdec/libredwood26_fp.dylib` | 注入 `installd` / `installcoordinationd` / `fileproviderd`，放行 SINF 并包含 finalize 同步触发 hook | **同步触发在 K90 当前未启用**，原因见 `docs/install-decryption-flow.md` |
| `inject_store26.m` | `/annibale/redwood/lib/redwood26_store.dylib` | 注入 Store/账号/安装相关进程，处理 Anisette/账号/Store 请求适配 | 依赖 `redwood_anisette_util.h` |
| `redwood_anisetted.mm` | `/annibale/redwood/bin/redwood_anisetted` | 本地 Anisette 服务；同时包含自动扫描/请求处理代码（但 K90 当前以 launchd 周期任务为准） | 需要 apple-auth + MbedTLS 静态库 |
| `redwood_bio_ctl.c` | `/annibale/redwood/bin/redwood_bio_ctl` | K90 当前只用 `anisette local` 写入 `/private/var/hakios_sapd/anisette_url.txt` | 还包含 NX789J 生物识别控制代码，不属于本扩展启用范围；仅作源码完整性与编译依赖保留 |
| `redwood_anisette_util.h` | 供编译 | Anisette 路径与工具声明 | 本地 include |
| `redwood_bio_cam.h`、`redwood_bio_face.h`、`redwood_bio_ui_geom.h` | 供编译 | `redwood_bio_ctl.c` 间接依赖 | 本地 include |
| `fairplay_appstore_guide.md` | 无运行产物 | 上游方法/操作说明参考 | 文档参考，不代表 K90 已验证其中全部路径 |

### 2.3 内核头文件（仅编译依赖）

| 文件 | 来源 | 说明 |
|---|---|---|
| `source/upstream-redwood/patches/xnu-12377/added/bsd/sys/redwood_camera.h` | nx789j 仓库对应 commit | `redwood_bio_cam.h` 的 include 依赖；**本 PR 不修改内核、不包含内核补丁、不提供 `/dev/redwood-camera` 支持承诺** |

### 2.4 重建源码说明：`libbuysolve.dylib`

- 部署路径：`/private/var/fpdec/libbuysolve.dylib`
- 形态：arm64e Mach-O 动态库，86,688 字节，SHA-256 `e579380821a5f528a2f10596f43121b5b156f0e7186cabe3ac05895c61f4e825`
- 原始临时源码 `/tmp/stage4_build/buysolve.c` 未保留；本 PR 的 `source/k90/buysolve.c` 是按设备回收的完整符号、字符串表和反汇编重建的版本。
- 静态核对：用 iPhoneOS SDK、Xcode clang、arm64e、`-O0 -fblocks` 编译后，所有原函数的指令条数和控制流与原二进制一致；剩余差异仅为栈槽位、字符串池偏移及已脱敏的 DSID 字符串。
- DSID 脱敏：源码默认 `BUYSOLVE_DSID` 为 `"YOUR_DSID"`，编译时使用 `-DBUYSOLVE_DSID='"<本人DSID>"'` 注入真实值；仓库中不保存真实 DSID。

## 3. 缺失源码与不随包提供项

| 项目 | 状态 | PR 中的处理 |
|---|---|---|
| `/private/var/fpdec/libbuysolve.dylib` 的真实 DSID | 个人敏感数据，不随包提供 | 源码已提供，默认 DSID 为 `YOUR_DSID` 占位符，构建时由使用者传入本人 DSID |
| `sapd` | 目标仓库已有 `hackios-xnu-userland/userland/src/sapd/` | 不重复携带 |
| K90 精确构建脚本（含全部 NDK flags / 打包脚本） | 当前材料只有元数据与参考命令 | `docs/build.md` 给出参考构建命令并明确不保证字节级复现 |
| 预构建 dylib、可执行文件、boot/root 镜像 | 按安全红线禁止提交 | 仅提供源码与文档 |
| `.cred` 凭证、日志、Apple 文件、设备标识 | 禁止提交 | 仅文档说明路径与流程，不包含真实数据 |

## 4. 需要维护者确认的事项

1. 是否接受将扩展集中放在 `extensions/k90-fairplay/`（或维护者指定的 `docs/`、`tools/` 路径），保持默认构建完全不动；
2. 是否接受 MPL-2.0 的 nx789j 源码以子目录 vendoring 方式随 MIT 仓库提交，并保留 `LICENSE-MPL-2.0`；
3. 是否接受 `buysolve.c` 以“按部署二进制重建源码、默认 DSID 占位”的形式提交；
4. `source/k90/atap.c` 当前文件内为 v7 标识，是否需要按设备实际运行版本补齐到一致快照后再提交。