# HackiOS 跨层契约注册表

本目录集中登记 `hackios-xnu-kernel` 与 `hackios-xnu-userland` 之间共享的数值编号与字符串契约，由 [numbers.toml](numbers.toml) 作为唯一注册表，并由 [check-contracts.py](../../tools/check-contracts.py) 在宿主测试（[test-contracts.py](../../tools/tests/test-contracts.py)）中双向校验唯一性与代码一致性。

## 1. 登记范围

- **内核 sysctl（`[sysctls.kern_annibale]` 与 `[sysctls.kern_custom]`）**：登记 `hackios-xnu-kernel/xnu/files/` 下的全部 `kern.annibale.*` 与自定义 `kern.*` 节点、类型及定义位置，并核查 `annibale_settings_catalog.inc` 引用的每个 `kern.annibale.*` 均已登记。
- **自定义 IOKit UserClient 选择子与命令号（`[iokit_selectors.*]`）**：登记 `AnnibaleGPU`（同时跨仓核查 `AnnibaleGPU.cpp`、`annibalemetal.m`、`annibaledrawable.m`、`annibale_drm.c` 与 `air_metal_texture.inc` 的编号一致）、`IOMobileFramebuffer` 与其通知类型、`AppleKeyStore` 以及 `AppleCredentialManager` DRCS 命令号。
- **Darwin `notifyd` 通道（`[notifyd.channels]`）**：登记用户态与驱动中全部 `com.annibale.*` 通知通道，并核查跨进程宏（如 `ANNIBALE_FOD_HUD_NOTIFY` 与 `FOD_HUD_NOTIFY`）字面值一致。
- **NVRAM 键与启动参数白名单（`[nvram.keys]` 与 `[nvram.annibale_boot_args]`）**：登记托管 NVRAM 键，并双向核查 `annibale-boot-args` 白名单在 `xnuloader/loader_04b_nvram_bootargs.inc` 与 `userland/src/apps/annibale_settings_catalog.inc` 之间逐项一致。

## 2. 变更与保留区间规则

- 新增、删除或修改上述四类契约时，在同一批改动中同步更新 [numbers.toml](numbers.toml) 并运行 `python3 tools/check-contracts.py --summary`（检查工作树）；如仅需核对已提交子模块 `HEAD`，可加 `--git-head`。
- 临时实验或私有分支如需占用自定义编号，使用 `[policy]` 中的保留区间（GPU 选择子 `0x60..0x6f`、Framebuffer／KeyStore 选择子 `0xf0..0xff`、`notifyd` 前缀 `com.annibale.exp.`），避免与主线共享编号冲突；正式合入主线时再迁移至共享区间并登记。
- 面向 XNU／APFS／Metal 运行时行为的对照回归测试见 [ABI 回归测试框架](../../tools/abi/README.md)。
