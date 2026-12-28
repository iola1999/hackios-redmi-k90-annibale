# Android Root 双系统伴侣应用（`tools/android-companion/`）

面向 REDMI K90（`annibale`）裸机双系统的极简无 Gradle Android Root 伴侣应用。仅使用 Android SDK 命令行工具（`aapt2`、`javac`、`d8`、`zipalign`、`apksigner`）构建，不依赖 Gradle 或外部 Maven 仓库。

## 1. 功能与安全边界

- **槽位探测**：读取 `ro.boot.slot_suffix` 与 `boot_a`／`boot_b` 镜像头，按 [双系统部署手册 §5](../../docs/plan/dual-boot-setup.md#5-刷入双启动-loader-与切换系统) 的规则区分 `xnuloader`（v1 或带专用标识的 v3、v4）与 Android（v4 头和未压缩 arm64 内核）。
- **安全门控切槽重启**：仅在单侧为 `xnuloader`、另一侧为当前 Android、`update_engine` 不处于 OTA 合并期且 `darwin_var` 未在 Android 下挂载时才允许点击「Reboot to iOS 26」，并在弹窗二次确认后优先调用 Stable AIDL `android.hardware.boot.IBootControl/default`（事务 `9` 切槽并经事务 `1` 回读确认目标槽位生效），仅在 AIDL 不可用时回退旧版 `bootctl`，核验通过后才执行重启。
- **分区与固件只读核查**：按需检查 `darwin`／`darwin_var`／`darwin_nvram` 分区节点、出厂 `wlan0` MAC 可读性及本地固件源是否存在，不做后台轮询，也不直接向分区写入数据。

## 2. 构建与测试

```sh
ANDROID_HOME=/path/to/android-sdk sh tools/android-companion/build-apk.sh
python3 tools/run-host-tests.py android-companion
```
