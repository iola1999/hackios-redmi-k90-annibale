# REDMI K90 下一版发布说明（草稿）

| 版本号 | 更新日期 |
|---|---|
| 待填写 | 待填写 |

## 1. 本版进展

**半屏播放 10 位视频时，滚动列表的呈现耗时降低了 11.2%。** 在一台 REDMI K90 上播放 30 fps 的 10 位视频，界面合成时直接写出混合后的像素，省去对显示缓冲的重复读写。约 5 秒滚动测试中，每次呈现的耗时中位数从 30.121 ms 降至 26.755 ms。

**双层硬件合成（实验功能，默认关闭）。** 当系统将底图和界面拆成两个符合条件的 BGRA 图层时，显示控制器可以直接读取两层。只滚动列表时，底图可以沿用上一帧。自制样例中，底图每秒更新约 30 次。开启硬件合成后，列表滚动从 70.88 fps 提升到 119.80 fps，相邻两帧只隔一次屏幕刷新的比例从 30.70% 升至 99.83%。暂停底图后，列表仍可独立滚动。

## 2. 已知问题与验证范围

以上数据来自同一台 K90 的分项对照。系统为 iOS 26.6.2（23G90），屏幕设为 120 Hz，测试期间关闭基带。两组测试分别使用 10 位视频和双 BGRA 图层，119.80 fps 只适用于后一组的界面。桌面翻页两轮均约 119.4 fps，控制中心首次展开仍有长帧。现有采样不足以判断续航变化。

双层滚动测试中，软件合成时共显示 356 帧，开启硬件合成后 602 帧全部直接扫描。驱动准备送显的耗时中位数从 7.855 ms 降到 0.011 ms，这段计时只覆盖呈现阶段。录屏由两张图层重建，实体屏中缝、缩放边缘和半透明混合效果还需实拍核对。

以下两项已合入内核仓，仍需在最终组合上复验。

- 在同一进程中交替运行新旧视频缩放算法，六组对照中合成函数耗时中位数降低 17.35%，输出像素一致。滚动复测时电池升至 42 °C，CPU 限频，呈现耗时增至 34.428 ms。仍需在同温度下复测。
- 将管线预热缓存清理移到后台后，同一条渲染管线的首次构建耗时从 13.25 秒降至 63.16 毫秒。该数字只覆盖一次构建调用。包含预热临时文件冲突修复的最终组合仅完成离线验证。

## 3. 安装与升级

本页为发布前草稿。当前可下载的版本见[正式发布页](https://github.com/iola1999/hackios-redmi-k90-annibale/releases/latest)。

- 首次安装会调整分区。请先备份个人数据，再按[安装说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/docs/user-guide.md)准备固件、校验镜像并检查临时启动。临时启动异常时先停止，保留原分区。
- 从 `v0.3.9` 升级时，若本版仅变更修订号，可复用同一台手机的固件、Wi-Fi 出厂地址和原有 `ipsw/` 目录。保留可启动的旧引导镜像，按[第 6 步](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/docs/user-guide.md#6-合成引导镜像)重新合成。校验或合成失败时停止，手机分区尚未写入。确认 HackiOS 槽位后再按[第 10 步](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/docs/user-guide.md#10-刷入引导镜像)刷入。若仅更新引导镜像后无法启动，可在同一槽位刷回保留的旧镜像。
- 从更早版本升级时，先按[升级说明](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/CHANGELOG.md#1-升级说明)核对固件、系统盘和数据卷要求。已由 `v0.3.6` 或更高版本挂载的数据卷，请勿降级到 `v0.3.5` 或更早版本。

## 4. 源码

- [图形性能实测与测试条件](https://github.com/iola1999/hackios-redmi-k90-annibale/blob/main/docs/analysis/2026-12-27-idroid-reference-review.md#10-k90-真机对照2026-12-28)
- [显示与合成改动](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/commit/193d91cce8bbb1292b27706e7419da8512258f88)
- [视频缩放与管线预热](https://github.com/iola1999/hackios-xnu-kernel-redmi-k90-annibale/commit/d1150aaf8713325f1edd843ca12243d4b26262b1)
- [Metal 渲染改动](https://github.com/iola1999/hackios-xnu-userland-redmi-k90-annibale/commit/31f21d65779b594074e979ad06081838db340167)
