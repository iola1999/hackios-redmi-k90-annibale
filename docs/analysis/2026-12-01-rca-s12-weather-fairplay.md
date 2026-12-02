# S12 天气无数据根因排查（2026-12-01）

跟进：docs/backlog/system.md S12。适用版本：分支 k90-port 当前工作树。分析范围：静态+宿主 codesign 权限提取对比。逐条出处见 `out/rca-2026-12-01/s12/notes.md`（已确认 7/推测 2/缺口 1）。

## 1. 结论

s1d 轮的 WeatherWidget 在定位成功后报告本地签名所需硬件信息获取失败（-42184），最后返回 noWeatherData。主程序的签名权限包含 CloudKit 与 com.apple.weather.fallback；扩展缺少这两个键。Safari 刷新问题不参与此处判断。

## 2. 现象与已有记录

关键新证据：宿主 codesign 提取系统卷内 Weather 主程序与 WeatherWidget.appex 内嵌权限逐一对比（此前批 29 只有推断）；s1d 原始日志逐行失败链（日志含真实坐标与区县名，notes 只写结论不抄数值）。chronod 的 bssendp/persona 报错实证不阻塞。

## 3. 已确认的现象

s1d 的 cmd-1.log 有 CoreLocation fetch was successful、-42184、Retrying: false 和 noWeatherData。宿主用 codesign 读取当前系统卷 Weather、WeatherWidget 的嵌入权限，只有 Weather 声明 com.apple.weather.fallback 及 CloudKit。mkjobs.py 的 DENY 列出 fairplayd.H2。

## 4. 推测

此次本地签名失败与系统服务缺失相符。权限差异约束了组件使用主程序兜底容器的能力，尚无本轮对同一请求的服务端返回。

## 5. 已排除的原因

「chronod/persona 报错阻塞」——实证不阻塞，排除。

## 6. 处理范围

按当前系统配置保留签名失败与组件缓存未命中的记录。主程序及组件应分别验收。

## 7. 缺口

需要将下一次失败与对应的组件、签名阶段及缓存结果关联。其它应用的普通 HTTP 成功不覆盖这一步。

## 8. 轮次与产物

本次静态排查记录在 `out/rca-2026-12-01/s12/notes.md`，含 `com.apple.weather.fallback` 权限核对。

## 9. weatherd 后台 URLSession 唤起

23G90 原版 `weatherd` 声明 `LaunchEvents` 下的 `com.apple.nsurlsessiond-events`，以 `LaunchOnDemand` 让后台会话完成时拉起 `weatherd`。打包重建该字典时漏掉了此声明。已仅为 `weatherd` 保留原版事件。宿主回归使用内置样本和 23G90 原版作业，均确认单独的作业 plist 与 launchd 缓存保留同一声明，启动条件和其他作业不变。[打包回归](../../tools/k90auto/tests/test-package-weatherd-urlsession.py)

真机需先确认 `weatherd` 未运行，再关联同一后台会话的完成事件、launchd 启动和回调送达。该修复覆盖后台会话唤起，桌面天气的 `-42184` 签名失败、缓存和搜城超时仍需按前文分别验证。
