# 批 N 真机记录（2026-12-02）

三轮均使用登记内核 `12377-sdp1`。最后一轮于 17:23 收尾，`netn3/run/reboot.json` 中产品为 `xnuloader`，状态为 `idle`。下文的轮次文件均在 `docs/progress/evidence/k90auto/kernel-12377-sdp1-<轮次>/` 下。时间取自主机。

## 1. Safari 实际刷新的页面

netn3 期间宿主同时提供两个测试站点。8765 端口返回旧版 270 字节页面，80 端口返回新版 4200 字节页面。新版页面带多标签链接。netm3 的 NSURLSession 对照访问了 80 端口，netn3 的 MobileSafari 前台标签访问了 8765 端口。只检查新版站点的访问记录会漏掉 Safari 的请求。

| 操作 | 设备侧 | 8765 端口的宿主响应 |
|---|---|---|
| 打开 Safari | `tour-xsafari.log`，Networking PID 331 的主文档 URL 带端口 8765 | 17:11:47，`GET / HTTP/1.1` 返回 200，`GET /favicon.ico` 返回 404 |
| 重启 Networking，第一次刷新 | `tour-xkill.log` 记录 PID 331 退出，`tour-xps3.log` 已出现 PID 356，`tour-xreload.log` 记录触摸完成 | 17:12:18，`GET /` 返回 200 |
| 第二次刷新 | `tour-xreload2.log` 记录触摸完成，`tour-xpsf.log` 中仍为 PID 356 | 17:12:53，`GET /` 返回 200 |

设备端取自 `run/s042.log` 与 `run/commands.jsonl`。Networking 的连接记录含 `bundle id: com.apple.mobilesafari` 和页面 URL。`Connection refused` 出现在 QUIC 子连接，主机同一窗口收到三次 HTTP 请求。宿主的 `g31web-server.log` 和 `g31web.log` 分别记录 8765 和 80 端口。前者还在 xpcn2 两次刷新窗口记录了 200。

三张前台截图都显示渐变页面。旧版页面正文包含高 2000 像素的渐变区。截图、访问日志和测试页内容相符。NET-APP 的网络故障假设可以关闭。G31 仍缺出现网格伪影时的绘制记录，天气应用有独立的服务错误。见 [G31 图形分析](../analysis/2026-12-01-rca-g31-safari-alpha-grid.md) 和 [S12 天气分析](../analysis/2026-12-01-rca-s12-weather-fairplay.md)。

## 2. 照片快速分析

| 轮次 | 实际动作和结果 | 可确认的范围 |
|---|---|---|
| cloudn1 | 核对到 cloudphotod 的声明和程序。轮内缺少计划使用的 `launchctl`。 | 本轮未测到计划的强制拉起动作。 |
| xpcn2 | 探针建立并恢复两个连接，直接执行 cloudphotod 时出现进程。 | 探针没有发业务消息。直接启动验证了程序可执行。 |
| netn3 | `tour-xprobe.log` 记录向两个服务发出 ping，并记录一个事件。发送前的 `tour-xps0.log` 未见 cloudphotod，后续四份快照均有同一 PID 267。 | 放在一起支持按需启动。事件类型地址不足以说明服务认可请求，样本没有给出初始下载任务已完成或照片分析已运行的记录。 |

登记、启动、任务完成和产出照片分析结果是不同的阶段。后续按 [S11 分析](../analysis/2026-12-01-rca-s11-mediaanalysis-bluetooth.md) 核对后两项。
