# 第三批存储、生物识别 ACL、EL0 时钟与蓝牙会话修复分析（2026-12-27）

[Touch ID 可行性与进展](2026-12-25-touchid-feasibility.md) · [S19 19.2 MHz 换算评估](2026-12-01-rca-s19-timebase-scale.md) · [蓝牙接入详细设计](../plan/2026-12-20-bluetooth-design.md) · [双系统部署手册](../plan/dual-boot-setup.md)

本文记录第三批四个独立项的 23G90 静态反汇编定因、内核与测试实现及宿主验证结果。在第二批冻结提交完成前，新增内核能力全部落在独立头文件与宿主测试中，待解冻后接入现有调用点。

## 1. 应用内 Touch ID 支付的钥匙串生物识别 ACL 缺口

用户反馈支付宝与微信无法在应用内完成指纹支付。按 23G90 `/usr/libexec/securityd`、`Security.framework`、`ModuleACM.bundle` 与 `AppleKeyStore` 反汇编核对，定位到内核 `MiniAppleCredentialManager` 与 `MiniAKSRefKey` 四处契约缺口（用户态 `libBKDM1` 侧的 `0x208` 锁态掩码与 `catacombUUID` 持久化由 `@peripherals` 同步补齐）。

| 组件 | 23G90 实测契约 | 原实现缺口与后果 | 第三批修复模块 |
|---|---|---|---|
| `Security.framework` `SecAccessControlCreateWithFlags`（`0x188fb80dc`） | 按标志生成 `{"acl": {"oe": true, "od": <约束>, "odel": true}}`；`biometryAny` 生成 `cbio.pbioc`（16 B UUID），`biometryCurrentSet` 追加 `cbio.pbioh`（32 B 指纹库哈希），`userPresence` 为 `{"cpo": "DeviceOwnerAuthentication"}`，`devicePasscode` 为 `{"cup": true}`，组合项用 `pkofn` | `MiniAKSRefKey.h` 仅接受 `<= 48` B 且纯布尔值的 `ed`，同时只允许 `bc == 10`（`cku`），拒绝 `bc == 12`（`akpu`，`WhenPasscodeSetThisDeviceOnly`）与 `bc == 9`（`aku`），导致应用开通指纹支付调用 `SecItemAdd` 即返回 `0xe00002c7` 失败 | [`MiniAKSRefAcl.h`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniAKSRefAcl.h) |
| `/usr/libexec/securityd` 错误映射（`0x10000e38c`、`0x1001b3de0..0x1001b3f60`） | `aks_ref_key_decrypt` 返回 `0xe007c008`（`kAKSReturnPolicyError`）时转为 `-25330`（`errSecAuthNeeded`）触发 `coreauthd` 指纹验证并重试；返回 `0xe007c009`（`kAKSReturnPolicyInvalid`）或 `0xe007c013` 时转为 `-26275`（`errSecDecode`）；返回 `0xe00002e2` 时转为 `-25308`（`errSecInteractionNotAllowed`） | 原实现未校验 `acmh` 也未返回 `0xe007c008`/`0xe007c009` | `MiniAKSRefAcl.h` 接入 `MiniACMAcl` 回调，支持 `bc = 6..12` 全访问类与多字节 DER 长度，保留现有 `bc == 10` 的 `HKRK-v1:bag0:cku:sym` 域逐字节兼容 |
| `ModuleACM` 需求树与命令（`_DeserializeRequirement` `0x1a6ac`、`ACMRequirementGetPropertyData` `0x208ac`） | `VerifyAclConstraint*`（`cmd 11`/`32`）按约束返回 `type 1`（4 B 密码）、`type 3`（221 B = `0xdd` 生物识别，含 `+0x14` `pbioc` 与 `+0x34` `pbioh`）、`type 4/5/7`（`And`/`Or`/`KofN`，最多 10 项） | `MiniAppleCredentialManagerBio.h` 未解析 DER 约束，未满足时固定返回 `type 1`（密码），导致应用内不弹出指纹界面；另缺失 `cmd 12`/`17`/`30`/`31`（`ProcessAcl`/`ParseAcl`/`GetAclAuthMethod`），触发 `-3` 错误 | [`MiniACMAcl.h`](../../hackios-xnu-kernel/xnu/files/iokit/Kernel/MiniACMAcl.h) |
| `LocalAuthenticationCore` 策略名 | iOS 26 新增 `DeviceOwnerAuthenticationWithBiometricsOrCompanion`（原 `OrWatch`） | `MiniAppleCredentialManagerBio.h` 仅匹配旧名 | `MiniACMAcl.h` `mini_acm_acl_is_biometry_only_policy()` 覆盖三者 |

- **策略边界**：本轮保持 `/usr/libexec/securityd` 调用者限制与 `kt == 0` 钥匙串对称引用键范围，符合[可行性分析](2026-12-25-touchid-feasibility.md#1-结论)的软件信任边界。`CryptoTokenKit.framework` 侧 `com.apple.setoken` 的 `kt == 4` EC P-256 密钥仍暂不纳入，若后续实测发现目标应用强制依赖 Secure Enclave 签名密钥再单独评估。
- **验证状态**：因当前设备无锁屏密码且未录入指纹，本轮通过宿主测试 [`test-mini-acm-aks-bio-acl.py`](../../hackios-xnu-kernel/tools/tests/test-mini-acm-aks-bio-acl.py)（ASan+UBSan 及真实 XNU 12377 `arm64` 语法检查）验证全链路，真机应用内支付待用户后续录入指纹后手动复测。

## 2. GH `#8`（S19）EL0 读取 `CNTFRQ_EL0` 与 `CNTVCT_EL0` 触发 `SIGILL`

Go 1.26 运行时（`runtime.procyieldAsm`）在 EL0 直接执行 `mrs x1, cntfrq_el0` 与 `cntvct_el0`。当前补丁 `42-osfmk%arm64%machine_routines.c.patch` 在 `user_timebase_type() == USER_TIMEBASE_NONE` 时同时清空 `CNTKCTL_EL1_PL0PCTEN` 与 `CNTKCTL_EL1_PL0VCTEN`，导致 EL0 访问两寄存器均陷入 EL1 并触发 `SIGILL`。

- **23G90 系统库扫描结论**：遍历 25 个以上核心 DSC 动态库（`libsystem_kernel`、`libsystem_platform`、`libdispatch`、`CoreAudio`、`AudioToolboxCore`、`AVFAudio`、`MediaToolbox`、`Metal`、`JavaScriptCore`、`Foundation`、`QuartzCore`、`UIKitCore` 等）及 `dyld`、`bluetoothd`、`audiomxd`、`launchd`，确认 0 处执行 `MRS CNTFRQ_EL0` 或 `MRS CNTPCT_EL0`。
- **commpage 门控实测**：全部 `MRS CNTVCT_EL0`（`libsystem_kernel` `0x232f09e88`/`0x232f0a188`、`dyld` `0xcfdc`/`0x8fcec`、`libsystem_platform` `0x2a53623c4`/`0x2a53675d0`）均受 commpage 标志（`_COMM_PAGE_USER_TIMEBASE == 0`、`_COMM_PAGE_CONT_HWCLOCK == 0`）严格保护。
- **修复方案**：新增 [`arm64_el0_cntkctl_policy.h`](../../hackios-xnu-kernel/xnu/files/osfmk/arm64/arm64_el0_cntkctl_policy.h) 并在第二批解冻后接入 `_enable_timebase_event_stream()`（覆盖主核启动、辅核及 S2R 恢复、非保持唤醒三条路径）：当 `user_timebase_type() == USER_TIMEBASE_NONE` 时置位 `CNTKCTL_EL1_PL0VCTEN`（bit 1）并保持 `CNTKCTL_EL1_PL0PCTEN`（bit 0）清零。
- **兼容性**：ARMv8-A 规范中 `EL0VCTEN = 1` 同时放行 EL0 读取 `CNTVCT_EL0` 与 `CNTFRQ_EL0`（同源硬件 `19,200,000 Hz`，无陷入开销），`EL0PCTEN = 0` 继续在 EL1 拦截 `CNTPCT_EL0` 避免 Gunyah EL2 物理计数器异常，且 `USER_TIMEBASE_NONE` 与 `locore.s` 24 MHz 5/4 `SVC` 快路径保持不变。已通过 [`test-el0-cntkctl-policy.py`](../../hackios-xnu-kernel/tools/tests/test-el0-cntkctl-policy.py) 与真实 XNU 12377 `machine_routines.c` 副本编译检查。

## 3. GH `#40-5a` 蓝牙开关切换与 `#41-5b` `bluetoothd` 崩溃排查

- **`#40-5a`（关闭蓝牙无响应）**：v0.3.4 的主因已由提交 `c6528e359`/`1c76ff28` 修复（`package_bluetooth.py` 跳过 `sub_100581080` 默认关闭启动期的 `power_on`/`power_off` 连续调用并设 `KeepAlive=false`）。
- **新增发现的快速重开竞态**：反汇编 23G90 `bluetoothd` 传输关闭流程确认 `D+19382c` 先关闭控制 socket（触发 `bt_kctl_disconnect` 立即清零 `bt_kctl_up`），待 RX 线程退出后才在 `D+193860` 调用 `os_channel_destroy`（触发 `bt_sk_pre_disconnect`/`bt_sk_disconnected`）。快速开关切换或按需重启在该窗口内会通过 `bt_kctl_connect`，随后在 `bt_sk_pre_connect` 因旧通道尚未清零而立刻收到 `EBUSY`，导致 `bluetoothd` 以 `1201` 退出。
- **修复方案**：新增 [`annibale_bt_session_handoff.h`](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_bt_session_handoff.h) 在 `bt_ring_lock` 下以递增纪元关联控制单元与 Skywalk 通道：同一活跃会话重复建通道仍立即返回 `EBUSY`；遇到旧纪元或正在拆除的通道时在 `bt_sk_pre_connect` 做最长 2000 ms 可中断等待，由 `bt_sk_disconnected` 唤醒，绝不在 `bt_kctl_disconnect` 内阻塞。已通过多线程宿主测试 [`test-bt-session-handoff.py`](../../hackios-xnu-kernel/tools/tests/test-bt-session-handoff.py) 与 XNU 12377 语法检查。
- **`#41-5b`（`bluetoothd` `EXC_BAD_ACCESS`）**：核查历史会话确认报告者尚未上传 `bluetoothd-*.ips` 崩溃日志，故障指令地址待补充日志后定位。

## 4. 其余第三批事项与解冻后收口清单

- **GH `#38` 宿主测试修复（已完成并通过）**：修复 `hackios-xnu-userland/tools/tests/test-flash-root.py`（补入 `annibale_boot_args.h` 声明）与 `hackios-xnu-userland/tools/tests/test-sb-native-uninstall.py`（补入 FOD HUD 符号及 `CFPreferences` 宿主隔离桩）。
- **HyperOS 4 / Android 17 切槽说明（已完成）**：已在[双系统部署手册](../plan/dual-boot-setup.md)与[用户指南](../user-guide.md)补充 `service call android.hardware.boot.IBootControl/default 9 i32 <槽位编号>`，并通过文档格式检查。
- **待第二批提交解冻后接入的改动**：
  1. `tools/release/assemble.py:190` 补入非 root `adb shell` 下的 `su -c 'ethtool -P wlan0'` 回退及 `tools/release/test-assemble-wifi.py` 用例。
  2. 将 `MiniACMAcl.h`、`MiniAKSRefAcl.h`、`arm64_el0_cntkctl_policy.h`、`annibale_bt_session_handoff.h` 分别接入对应内核文件与补丁，并同步接入 `@peripherals` 提供的 `annibale_fp_current_bio_hash()` 回调及 `docs/README.md` 索引链接。
