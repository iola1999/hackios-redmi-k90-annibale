# REDMI K90 v0.3.10 发布说明

| 版本号 | 更新日期 |
|---|---|
| `v0.3.10` | 2026-12-29 |

## 1. 本版进展

**修复 [#90](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/90) 第三方 VPN 配置无法保存的问题。** 内核复合认证改为 iOS 26 原生 `KofN`（密码或指纹），补齐 ACM 上下文容量上报并保留指纹内存池；同时修复未设密码时移动用户（`-501`）查询设备锁屏状态失败导致仍误弹密码框的问题。K90 实测已设密码、录入指纹及未设密码三种状态下均可正常授权并保存配置。

**修复 Sileo 软件包安装与「彻底清除」报错。** 日常启动卷在受管 Sileo 环境启用时通过只读联合挂载提供 `/bin/{mv,cp,ln,mkdir,chmod,rm}`，K90 实测完成 `uikittools`、`launchctl`、`debianutils` 升级与 `ElleKit 1.2` 安装，原有 `shell-cmds 309` 未降级。同步修复 `uicache -a` 将受管无根应用注册至 `/private/var/annibale-jb/` 后被 `TrollStore` 误判为不可变系统应用、导致「彻底清除」报错未完成的问题，K90 实测卸载并清空目录返回 `OK wiped=1`。

**「K90 控制」1.3（4）新增 Irisin 安装入口与默认软件源。** Rootless 默认补齐 Havoc 与 Chariz 并保留 Procursus 1900，各源指定独立公钥。首次安装可选择 RootHide 或 Rootless 布局与 OwnGoal 基础包选项，固件预注册按需服务 `wiki.qaq.irisind.plist`，已安装 Sileo 的设备保留原环境。

**半屏播放 10 位视频时，滚动列表的呈现耗时降低了 11.2%。** 在一台 REDMI K90 上播放 30 fps 的 10 位视频，界面合成时直接写出混合后的像素，省去对显示缓冲的重复读写。约 5 秒滚动测试中，每次呈现的耗时中位数从 30.121 ms 降至 26.755 ms。

**双层硬件合成（实验功能，默认关闭）。** 当系统将底图和界面拆成两个符合条件的 BGRA 图层时，显示控制器可以直接读取两层。只滚动列表时，底图可以沿用上一帧。自制样例中，底图每秒更新约 30 次。开启硬件合成后，列表滚动从 70.88 fps 提升到 119.80 fps，相邻两帧只隔一次屏幕刷新的比例从 30.70% 升至 99.83%。暂停底图后，列表仍可独立滚动。

**USB 与启动可靠性。** 原生 USB 停用路径持有 XDCI 工作循环门锁，延迟启动卷 XPC 绑定，发布构建封装引导镜像前增加 APFS 元数据校验。

## 2. 已知问题与验证范围

- 图形数据来自同一台 K90 的分项对照（iOS 26.6.2 / 23G90，120 Hz，测试期间关闭基带）。两组测试分别使用 10 位视频和双 BGRA 图层，119.80 fps 只适用于后一组的界面。桌面翻页两轮均约 119.4 fps，控制中心首次展开仍有长帧。双层硬件合成的实体屏中缝、缩放边缘和半透明混合效果还需实拍核对。
- 视频缩放和管线预热缓存后台清理已合入内核与用户态：同进程交替运行新旧视频缩放算法，六组对照中合成函数耗时中位数降低 17.35%；缓存清理移至后台后，同一条管线的首次构建耗时从 13.25 秒降至 63.16 毫秒。两项数据仅覆盖对应局部测试。
- Irisin 5.2.2 两种布局已完成真机校验、解压、IPA 构建与服务状态验证，空白环境下的完整首次安装、服务通信与 OwnGoal 附加包安装仍待进一步覆盖。在 Sileo 中安装 `ElleKit 1.2` 时，其上游安装脚本会在未识别越狱环境下尝试运行 `ellekit/loader` 并输出一行错误提示，随后继续完成安装，不影响 `libellekit.dylib` 写入与插件注入开关。
- 在「触控 ID 与密码」详情页关闭密码时，当前会先弹出全屏密码验证再弹出底部「输入当前密码」，两次输入后可正常关闭（追踪编号 S40）。

## 3. 安装与升级

沿用 iOS 26.6.2（23G90）。本版为修订号更新，升级保留原分区、系统盘和数据卷。

- 首次安装会调整分区。请先备份个人数据，再按[安装说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.10/docs/user-guide.md)准备固件、校验镜像并检查临时启动。临时启动异常时先停止，保留原分区。
- 从 `v0.3.7`～`v0.3.9` 升级时，可复用同一台手机的固件、Wi-Fi 出厂地址和含 `kernelcache.macho` 的 `ipsw/` 目录。保留可启动的旧引导镜像，按[第 6 步](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.10/docs/user-guide.md#6-合成引导镜像)重新合成。校验或合成失败时停止，手机分区尚未写入。确认 HackiOS 槽位后再按[第 10 步](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.10/docs/user-guide.md#10-刷入引导镜像)刷入。若更新后无法启动，可在同一槽位刷回保留的旧镜像。
- 从更早版本升级时，先按[升级说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.10/CHANGELOG.md#1-升级说明)核对固件、系统盘和数据卷要求。已由 `v0.3.6` 或更高版本挂载的数据卷，请勿降级到 `v0.3.5` 或更早版本。

## 4. 源码

- [主仓差异（v0.3.9..v0.3.10）](https://github.com/iola1999/hackios-redmi-k90-annibale/compare/v0.3.9...v0.3.10)
- [内核差异（v0.3.9..v0.3.10）](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/compare/v0.3.9...v0.3.10)
- [用户态差异（v0.3.9..v0.3.10）](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/compare/v0.3.9...v0.3.10)
- [图形性能实测与测试条件](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.10/docs/analysis/2026-12-27-idroid-reference-review.md#10-k90-真机对照2026-12-28)
- [认证与第三方 VPN 分析](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.10/docs/analysis/2026-12-27-wave3-p15-second-finger-and-app-auth-audit.md#69-移动用户读取设备状态)
- [无根环境与「K90 控制」验证记录](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/v0.3.10/docs/plan/2026-12-27-control-app-rootless-and-settings-expansion.md#710-k90-实装与彻底清除排查2026-12-29)
