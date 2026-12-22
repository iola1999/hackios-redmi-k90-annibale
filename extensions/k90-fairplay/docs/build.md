# 构建说明

本目录是 Draft PR 的源码与模板集合，不包含任何预构建二进制、镜像、日志或凭据。构建产物需自行在本地生成并验证，不能直接提交到仓库。

> 说明：下面命令按 nx789j 上游构建脚本与现有二进制元数据整理；部分 K90 构建脚本未保留在材料中，因此不声称可以字节级复现当前设备上的二进制。若维护者要求，下一步可补最小 `build.sh` 并在干净环境验证。

## 1. 目录约定

以下变量以提交包根目录为当前目录：

```bash
ROOT="$(pwd)"
UP="$ROOT/source/upstream-redwood/userland"
PATCH_INC="$ROOT/source/upstream-redwood/patches/xnu-12377/added/bsd/sys"
K90="$ROOT/source/k90"

export IOS_SDK="$(xcrun --sdk iphoneos --show-sdk-path)"
XNU_CLANG="${XNU_CLANG:-$(xcrun --sdk iphoneos -f clang)}"
```

`source/upstream-redwood/patches/xnu-12377/added/bsd/sys/redwood_camera.h` 只是 `redwood_bio_cam.h` 的编译期头文件依赖，不表示本 PR 修改或包含内核补丁。

## 2. 依赖与版本

| 组件 | 依赖 |
|---|---|
| `libredwood26_fp.dylib` | iPhoneOS SDK 26.x，`-lobjc` |
| `libredwood26_store.dylib` | iPhoneOS SDK 26.x，Objective-C ARC/Blocks，Foundation、CoreFoundation、Security，`-lobjc` |
| `fpdec` | iPhoneOS SDK 26.x，C 编译器；使用 CommonCrypto（Security/系统库） |
| `redwood_bio_ctl` | iPhoneOS SDK 26.x；头文件搜索路径包含 `$UP` 与 `$PATCH_INC` |
| `redwood_anisetted` | C++20；apple-auth v0.1.3（commit `98c862f`，MIT）与 MbedTLS v3.6.2（commit `107ea89`）的 arm64e 静态库及头文件；Foundation、Security |
| `libatap.dylib` / `libstoretap.dylib` | Android NDK clang 21 / lld，`-target arm64-apple-ios16.0`，iOS 26.6 SDK；`-lobjc -lSystem` |
| `sapd` | 已在目标仓库 `hackios-xnu-userland/userland/src/sapd/` 内提供 Go 源码与 build.sh，本 PR 不重复携带 |

`apple-auth` 与 `MbedTLS` 的具体获取方式、静态库命名参考上游 nx789j 构建脚本；本材料不附第三方二进制。

示例变量（按本机实际路径修改）：

```bash
ANI_DEPS="/path/to/redwood_anisette_deps"
# 期望存在：
#   $ANI_DEPS/include/apple_auth/core.hpp
#   $ANI_DEPS/include/apple_auth/store_core.hpp
#   $ANI_DEPS/arm64e/libapple_auth_adi_arm64e.a
#   $ANI_DEPS/arm64e/libmbedcrypto_arm64e.a
```

## 3. 上游 redwood 组件

### 3.1 `libredwood26_fp.dylib`

```bash
"$XNU_CLANG" -arch arm64e -isysroot "$IOS_SDK" -miphoneos-version-min=26.0 \
  -Os -dynamiclib -Wall -Wextra -Werror \
  -install_name /redwood/lib/libredwood26_fp.dylib \
  -lobjc "$UP/inject_fp26.c" \
  -o libredwood26_fp.dylib

codesign --force --sign - libredwood26_fp.dylib
```

运行部署路径：`/private/var/fpdec/libredwood26_fp.dylib`（安装时改名放置，`install_name` 保持上游值）。

### 3.2 `libredwood26_store.dylib`

```bash
"$XNU_CLANG" -arch arm64e -isysroot "$IOS_SDK" -miphoneos-version-min=26.0 \
  -Os -fobjc-arc -fblocks -dynamiclib \
  -I"$UP" \
  -install_name /redwood/lib/libredwood26_store.dylib \
  -framework Foundation -framework CoreFoundation -framework Security -lobjc \
  "$UP/inject_store26.m" \
  -o libredwood26_store.dylib

codesign --force --sign - libredwood26_store.dylib
```

运行部署路径：`/annibale/redwood/lib/redwood26_store.dylib`。

### 3.3 `fpdec`

```bash
"$XNU_CLANG" -arch arm64e -isysroot "$IOS_SDK" -miphoneos-version-min=26.0 \
  -Os -Wall -Wextra -Werror \
  -I"$UP" "$UP/redwood_fpdec.c" \
  -o fpdec

codesign --force --sign - fpdec
```

运行部署路径：`/private/var/fpdec/fpdec`。

### 3.4 `redwood_anisetted`

```bash
"$XNU_CLANG" -arch arm64e -isysroot "$IOS_SDK" -miphoneos-version-min=26.0 \
  -std=c++20 -Os -fobjc-arc -fblocks \
  -I"$UP" -I"$ANI_DEPS/include" \
  -framework Foundation -framework Security -lobjc \
  "$UP/redwood_anisetted.mm" \
  "$ANI_DEPS/arm64e/libapple_auth_adi_arm64e.a" \
  "$ANI_DEPS/arm64e/libmbedcrypto_arm64e.a" \
  -o redwood_anisetted

codesign --force --sign - redwood_anisetted
```

运行部署路径：`/annibale/redwood/bin/redwood_anisetted`。

> 注意：`redwood_anisetted.mm` 内默认解密器路径为 `/redwood/bin/redwood_fpdec`、默认重签工具为 `/var/jb/usr/bin/ldid`，与 K90 当前 `--no-resign` 周期扫描路径不同。参见 `docs/install-decryption-flow.md` 第 2 节；当前 K90 不依赖 anisetted 的同步解密路径。

### 3.5 `redwood_bio_ctl`

```bash
"$XNU_CLANG" -arch arm64e -isysroot "$IOS_SDK" -miphoneos-version-min=26.0 \
  -Os -I"$UP" -I"$PATCH_INC" \
  "$UP/redwood_bio_ctl.c" \
  -o redwood_bio_ctl

codesign --force --sign - redwood_bio_ctl
```

运行部署路径：`/annibale/redwood/bin/redwood_bio_ctl`。

## 4. K90 侧注入库

`atap.c` / `storetap.c` 使用自带运行时声明，不依赖完整 SDK 头文件，但链接目标为 Apple arm64 平台，需要使用 NDK clang/lld 并指定 iOS 目标与 SDK。

### 4.1 `libatap.dylib`

```bash
NDK_CLANG="/path/to/android-ndk/toolchains/llvm/prebuilt/darwin-x86_64/bin/clang"

"$NDK_CLANG" -target arm64-apple-ios16.0 -isysroot "$IOS_SDK" \
  -dynamiclib -Os -fblocks \
  -Wl,-install_name,/annibale/lib/libatap.dylib \
  -lobjc -lSystem \
  "$K90/atap.c" \
  -o libatap.dylib
```

部署路径：`/annibale/lib/libatap.dylib`。

> `source/k90/atap.c` 文件内仍标记为 v7；当前设备曾部署的二进制版本与源码快照是否完全一致尚未逐字节验证。请维护者以源码审阅为准，不要把本命令描述为已验证的字节级复现。

### 4.2 `libstoretap.dylib`

```bash
"$NDK_CLANG" -target arm64-apple-ios16.0 -isysroot "$IOS_SDK" \
  -dynamiclib -Os -fblocks \
  -Wl,-install_name,/annibale/lib/libstoretap.dylib \
  -lobjc -lSystem \
  "$K90/storetap.c" \
  -o libstoretap.dylib
```

部署路径：`/annibale/lib/libstoretap.dylib`。

> `storetap.c` 的旧源码曾把个人 DSID 写死为 `/md?dsid=` 的兜底值；当前源码已改为 `TAP_FALLBACK_DSID` 宏，默认空字符串。若设备请求不带 `X-DSID` 头且需要注入 `X-Apple-MD`，编译时自行加上 `-DTAP_FALLBACK_DSID='"<本人DSID>"'`；否则该路径会记录 `MDINJ no-dsid` 并跳过。

### 4.3 `libbuysolve.dylib`

设备上的原文件为 iOS 17.0 SDK、arm64e、`-O0` 构建；以下命令可用当前 iPhoneOS SDK 复现同结构产物。`BUYSOLVE_DSID` 必须在构建时传入本人 DSID，仓库中默认是占位符：

```bash
"$NDK_CLANG" -target arm64-apple-ios17.0 -isysroot "$IOS_SDK" \
  -dynamiclib -O0 -fblocks \
  -DBUYSOLVE_DSID='"YOUR_DSID"' \
  -Wl,-install_name,/private/var/fpdec/libbuysolve.dylib \
  -lobjc -lSystem \
  "$K90/buysolve.c" \
  -o libbuysolve.dylib
```

部署路径：`/private/var/fpdec/libbuysolve.dylib`。

> 不要将真实 DSID 写入源码、构建脚本或提交记录；如在命令历史中出现，请仅在本机使用。

## 5. 运行时文件布局

root 只读镜像侧（项目打包布局中的 `root/` 对应运行时 `/`）：

| 构建产物 | 运行时路径 |
|---|---|
| `libatap.dylib` | `/annibale/lib/libatap.dylib` |
| `libstoretap.dylib` | `/annibale/lib/libstoretap.dylib` |
| `redwood26_store.dylib` | `/annibale/redwood/lib/redwood26_store.dylib` |
| `redwood_anisetted` | `/annibale/redwood/bin/redwood_anisetted` |
| `redwood_bio_ctl` | `/annibale/redwood/bin/redwood_bio_ctl` |
| 4 个 LaunchDaemon plist | `/System/Library/LaunchDaemons/<Label>.plist` |

数据卷侧（`/private/var`，不随 root 镜像覆盖）：

| 构建产物 | 运行时路径 |
|---|---|
| `fpdec`（由 `redwood_fpdec` 编译） | `/private/var/fpdec/fpdec` |
| `libredwood26_fp.dylib` | `/private/var/fpdec/libredwood26_fp.dylib` |
| `libbuysolve.dylib` | `/private/var/fpdec/libbuysolve.dylib`（源码见 `source/k90/buysolve.c`，重建说明见 `docs/source-map.md` 2.4） |
| 用户 FairPlay 凭证 | `/private/var/hakios/fairplay/*.cred`（不入仓库） |
| anisette 配置 | `/private/var/hakios_sapd/anisette_url.txt`（运行时生成） |
| `sapd` | `/private/var/hakios_sapd/sapd/sapd`（由目标仓库已有 `sapd` 源码构建） |

## 6. 配置合并

1. 将 `templates/inject.conf.custom-lines.txt` 的 5 行**追加**到 `/annibale/etc/inject.conf`，不要覆盖项目上游原有行。该模板已去掉 `#` 注释，可直接追加；解释文字放在文档里。
2. 将 `templates/launchdaemons/*.plist` 放到 root 的 `/System/Library/LaunchDaemons/`。
3. 将 `templates/launchd-cache-entries.txt` 的 4 条路径并入 `xpc/launchd.plist` 的 LaunchDaemons 缓存。
4. 合并项目新版本时，保留上游 `libannibale-vt.dylib` 行中的 `mediaplaybackd replayd` 等新增项。

## 7. 验证记录（脱敏）

已有设备验证结果记录在 `docs/architecture.md` 第 8 节：v0.3.3 / v0.3.4 下 App Store 登录、下载安装、安装后周期扫描解密、重启保持均通过。构建后至少应回归：

- `launchctl print system/com.annabale.fpdecperiodic` 可见且 `StartInterval=20`；
- `fpdec --inspect` 对已解密应用显示 `cryptid=0`；
- 新安装应用等待一轮扫描后可启动；
- 重启后 `/private/var/hakios/fairplay` 凭证与已解密应用保持可用；
- 未修改 Android 分区、GPT、LUN5、modem/persist 分区，未清 `/private/var`。

## 8. 不在本 PR 材料内的内容

- `libbuysolve.dylib` 的真实 DSID（源码已提供，构建时用 `-DBUYSOLVE_DSID` 传入本人值）；
- 任何 `.dylib`、可执行文件、`boot_*.img`、`root_*.apfs`、日志；
- Apple 系统文件、固件、IPSW 提取物；
- FairPlay `.cred`、Apple ID、设备 UDID/序列号/IMEI/MAC 等个人数据；
- `sapd` 源码（目标仓库已有，无需重复提交）。