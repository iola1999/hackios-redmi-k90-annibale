# 批 L 复盘（2026-12-02，g18r2 / g31r7 / g31r8 三轮）

## 1. 轮次与结果

| 轮次 | 题目 | 结果 |
| --- | --- | --- |
| g18r2 | G18 冷开黑闪收官验证 | 两个应用各录制三次，均未检出 BLACK_FLASH；采样间隔无法验证 10 ms 上限。 |
| g31r7 | G31 EXT_ENV trace 取证 | ❌ 机制未通：env 文件在设备、进程有 metal 活动，但 trace 零产出；Safari 无内容渲染 |
| g31r8 | G31 修正轮（修时钟假设 + trace） | ⚠️ 部分成功：时钟假设证伪，但 trace 机制在 held 窗口内打通（arm 文件）并捕获 11 行基线样本 |

## 2. 关键收获

1. G18 六组报告均保留了采样帧数和时间。验收范围见 [G18 复核](../analysis/2026-12-01-rca-g18-opening-black-window.md)。
2. **G31 trace 机制全解**：四要件缺一不可——env 文件、app 库注入名单含 GPU 进程、metal 库探针、`/var/tmp/g31-arm` arm 文件。批 20 之后「重抓证据」的机制前置全部就绪，arm 文件可在 held 窗口内随时推送启停，无需重启。
3. **时钟错位假设证伪**：设备时钟两场截图均正确，TLS 时钟警告零命中；天气不可用与 URL 加载失败需另行定性（网络栈或测法问题，与时钟无关）。

## 3. 测法教训（全部入库 G31 文档第 9.4 节）

- ramdisk 无 `sleep` 命令，多行脚本 exit 127；fb_filmstrip `--cmd` 必须单行。
- `trollstorehelper open` 只接受 bundle id。
- `swipe up` 是退 home 手势，毁前台状态。
- annsh 无 `pkill`/`kill` 内建；`restart` 对 MobileSafari 无效。
- 滚动静止页面零新增 render pass——fresh 光栅化窗口才是取证窗口。
- annsh 内建调用形式：`pull X` 直接内建名，不带 annsh 前缀（批 K 已沉淀，本轮再次验证）。

## 4. 遗留缺口

1. G31 缩略图网格场景取证：iOS 26 Safari 概览进入方式未确定（底部栏第二图标是页面设置菜单）；需要先开多 tab。这是批 M 候选轮的核心设计点。
2. Safari 内容加载测法：本轮测试页来自编排自带本地 HTTP，两个宿主端口的区别见[批 N 核对](2026-12-02-batch-n-results.md)。
3. fresh 光栅化触发：杀 WebKit.GPU 进程或可靠重启 Safari 的手段缺失。

## 5. 纪律检查

- 温度：轮前 33.75°C 合规，轮间冷却执行。
- 标签冲突事故：g31r4 与历史标签冲突空转一次，发现后改 g31r7；教训是启动前先列既有标签。
- 批间复盘纪律：本复盘在批 L 结束后、批 M 开始前完成。
