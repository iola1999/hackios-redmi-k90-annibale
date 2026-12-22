# 安全红线、脱敏清单与合规边界

## 1. 项目既有边界

根据 `iola1999/hackios-redmi-k90-annibale` README 与 `docs/analysis/2026-11-27-fairplay-appstore-feasibility.md`：

- 原生 FairPlay 与 App Store 不列入项目官方目标；
- 仓库和 Release 不包含、不分发任何 iOS 系统文件与手机厂商固件；
- 顶层脚本和文档采用 MIT 许可证，分发时须保留版权和许可声明；
- 设备刷写、分区修改存在风险，项目要求用户自行备份并确认写入操作。

因此提交材料必须定位为“外置实验性扩展”，不能声称项目已原生支持 FairPlay/App Store。

## 2. 绝对不能提交的数据

- `/private/var/hakios/fairplay/*.cred`
- 任何 16 字节 `credential.bin`、`modelKey`、FairPlay selector 密钥文件
- Apple ID 邮箱、密码、DSID、授权 token、iCloud/APNs 凭据
- 设备 UDID、序列号、IMEI、Wi-Fi 出厂 MAC、蓝牙 MAC
- 个人设备生成的 `boot_*.img`、`payload_*.bin`、`root_*.apfs`
- `staging*` 工作目录、预构建 dylib/二进制（除非确认许可证且维护者明确要求）
- 运行日志：`redwood_fpdec.log`、`fpdec_periodic.log`、`anisetted.log`、`sapd.log` 等
- 任何从 IPSW/固件提取的 Apple 或厂商文件
- 含个人信息的截图、终端记录、shell history

## 3. 提交前脱敏检查

- [ ] 搜索是否残留 `@qq.com`、`DSID`、`UDID`、`IMEI`、MAC 地址
- [ ] 确认没有 `.cred`、`.bin` 密钥、`.img`、`.apfs`、`.dylib` 二进制
- [ ] 确认示例路径使用占位符，不写死个人目录
- [ ] 确认脚本中的 Wi-Fi MAC 从本机读取或作为参数传入，不写默认个人 MAC
- [ ] 确认日志与构建产物已加入 `.gitignore` 或完全排除
- [ ] 保留 MIT 版权声明；确认第三方组件许可证与源码来源

## 4. 设备刷写安全红线

扩展说明和脚本不得要求或自动执行：

- 写入 Android 所在 `boot_a` 或 `vendor_boot`
- 修改 GPT / 分区表 / 缩容 userdata
- 触碰 LUN5、`modemst1`、`modemst2`、`fsg`、`fsc`、`persist` 等基带/校准分区
- 清除或格式化 `/private/var` 数据卷
- 未确认设备槽位时自动 `fastboot flash` 或自动重启

只允许在项目既有部署文档规定的 iOS 槽位操作；提交的脚本应默认 dry-run/只读，任何写入都要求显式确认。

## 5. 凭据与法律边界

- 16 字节 FairPlay 凭证是用户个人 Apple ID 的账号级敏感数据，必须由用户本人在本人设备/本人授权流程中获取；
- 不提供凭证提取结果、不提供绕过他人账号授权的工具；
- 仅用于本人购买或允许再分发的应用；
- 不提交或分发 Apple 专有文件、解密后的 App Store 应用或任何侵权内容；
- 提交前确认所用第三方组件（redwood/anisette/fairplay 相关库等）的许可证允许再分发或仅提交构建说明/源码 patch。

## 6. 建议的 PR/Issue 声明模板

> 本方案为个人实验性外置扩展，不实现硬件 FairPlay，不随仓库分发任何 Apple 系统文件、设备固件、FairPlay 凭据或预构建镜像。所有自定义功能默认关闭/opt-in，不影响项目原有 TrollStore 路径。使用者需自行提供本人 Apple ID 凭证并自行承担刷机风险。