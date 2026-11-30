# HID 服务匹配的内部规则只读分析（题 1）

跟进：`docs/analysis/2026-11-30-ro-sensor-hid-followup.md` 缺口 3、4 与 `docs/analysis/2026-11-30-ro-sensor-hid-contract.md`。适用版本：iOS 26.6.2（23G90）、iPhone18,3；地址为共享缓存地址。分析日期：2026-11-30。范围：IOKit 匹配评估器、BKIOHIDServiceMatcher 路径、CoreMotion IMULocationID、input26 现状对照。子题 notes 在 `out/ida/ro-2026-11-30/b3-1/notes.md`，主会话复核在同目录 `review-main.md`。

## 1. 核对

主会话用 idalib 复核两条已确认结论（session 2f35e6b7，库 `out/ida/ro-2026-11-30/b2-4/IOKit.flat.i64`）：

1. `IOHIDServiceClientConformsTo`（0x197f4c008）反编译逐行一致：只遍历 service+0x88 的 DeviceUsagePairs 数组，无 Primary 回退。复核成立。
2. `_IOHIDServiceConformsTo`（0x197ee30d8）反编译确认同样只查 `DeviceUsagePairs` 属性数组、逐元素执行 sub_197EE31F4。复核成立。
3. 入库前主会话另行复核 sub_197ECE2CC：匹配字典的 `DeviceUsagePairs` 键逐元素调 sub_197EE3000 并按位或合并，`DeviceUsagePage` 键走同一函数，`Built-In` 键比较 service+0x11C 与「匹配值 CFEqual kCFBooleanTrue」的结果。复核成立。

## 2. usage 匹配只认 DeviceUsagePairs（已确认）

`IOHIDServiceClientConformsTo`（IOKit 0x197f4c008）只遍历服务的 `DeviceUsagePairs` 属性数组逐项精确比对 (usagePage, usage)，不查 `PrimaryUsagePage/PrimaryUsage`，无回退；服务缺该属性返回 0。数组由 `_IOHIDServiceClientCacheProperties`（0x197ec6100）从服务属性构建，填充块 sub_197EC6294 逐元素读 `DeviceUsagePage`/`DeviceUsage` 两个键；缺键元素按 (0,0) 处理，不会误中。

服务端评估路径（`_IOHIDServiceMatchPropertyTable` 0x197ec5628 → 逐键 sub_197ECE2CC，所有键 AND 合并）：

- 匹配字典的扁平 `DeviceUsagePage`/`DeviceUsage` 键经 sub_197EE3000 合并成一条 usage 查询（缺键按 -1 通配），调 `_IOHIDServiceConformsTo`——同样只查服务的 DeviceUsagePairs 数组。
- 匹配字典的 `DeviceUsagePairs` 数组键按元素 OR 语义，任一元素命中即该键通过。
- `Built-In` 比对服务对象构造时缓存的内部位（service+0x11C，由 Built-In 属性 CFEqual kCFBooleanTrue 写入），不对服务属性做对象相等比较。

结论：BKIOHIDServiceMatcher 的扁平键与插件 plist 的数组键最终都由 `_IOHIDServiceConformsTo` 查服务的 DeviceUsagePairs，全程不读 PrimaryUsage*。服务端构造时确实缓存 PrimaryUsagePage/Usage/Transport/LocationID 到内部字段，但未见用 Primary* 合成 DeviceUsagePairs 的逻辑。

## 3. IMULocationID 来源（机制已确认，取值推测）

机制：IMULocationID 是偏好 plist 键，与 MobileGestalt 无关。非 locationd 进程读 `com.apple.CoreMotion` 域、locationd 读 `com.apple.locationd` 域（CLPreferences 构造，cfstring 经展平库解码坐实），载体为 mobile 用户偏好 plist 与同域 Managed Preferences plist。键存在即按 uint32 插入 LocationID（即使值为 0），缺失则匹配字典不含该键。

推测：生产 iPhone18,3 上该键几乎可以肯定不存在——rootfs 不预置这些 plist、CoreMotion 内只有读取没有写入、形态与 MotionThreadPriority 同属调试覆盖键。即工程上 accel/gyro 虚拟服务不需要发布 LocationID。终证需真机 iPhone 或 rootfs 全量扫描（缺口）。内核侧 kernelcache `sub_FFFFFE00092AA100` 读设备树 `sysconfig-location-id-override`，但 iPhone18,3 设备树 accel/gyro 节点无此属性；即使内核服务带 LocationID，无偏好键时匹配字典不含该键，不影响匹配。

## 4. 四类服务必须属性汇总

usage 匹配前提：input26 注册时扁平 `DeviceUsagePage/DeviceUsage` 与 `DeviceUsagePairs` 写同值即可同时满足 CoreMotion 客户端检查与服务端评估器；Primary* 对匹配无作用但会被缓存与诊断读取，建议照常发布。

| 服务 | 必须 | 条件性 | 说明 |
|---|---|---|---|
| 加速度计 0xFF00/3 | DeviceUsagePairs 含 {0xFF00,3}；Built-In=true | LocationID 仅当偏好键存在 | backboardd BKOrientationManager 与 CoreMotion 都要求；ReportInterval/Shake 可写是功能必需（非匹配） |
| 陀螺仪 0xFF00/9 | 同加速度计 | 同加速度计 | backboardd `_gyroMatcher` 与 CoreMotion 都要求 |
| 接近 0xFF00/8 | DeviceUsagePairs 含 {0xFF00,8} | Transport=SPU、VendorID=1452 仅 AppleProxServiceFilter 认领需要 | backboardd 通话息屏匹配字典不含 Built-In |
| 环境光 0xFF00/4 | DeviceUsagePairs 含 {0xFF00,4} | 0x20/0x41 兼容路径另要求 Built-In/VendorID=1452；后置 ALS 需 Placement/SensorLocation 等 | CoreBrightness 主路径 |

## 5. 对照 input26 现状

input26 注册统一发布 Primary*/DeviceUsage*/DeviceUsagePairs 同值、Built-In=true、Transport="SPI"、VendorID=0（`input26_service.c` 306-316 行）。

| 服务 | 现状 | 差异 |
|---|---|---|
| 加速度计 | 未注册 | 需新增 0xFF00/3，按汇总表发布即可；setProperty 需接受 ReportInterval（微秒）与 Shake 字典 |
| 陀螺仪 | 未注册 | 需新增 0xFF00/9，要求同加速度计 |
| 接近 | 已注册 0xFF00/5（input26_service.c:80、:684） | usage 与 backboardd/设备树的 8 不符，不会被 `_proximityServiceWrapper` 匹配，需改为 8 |
| 环境光 | 已注册 0xFF00/4 + Built-In（:589-591） | 主路径无差异；0x20/0x41 兼容路径与后置 ALS 增强属性未发布，属可选 |

推测：`Transport="SPI"` 对四条主路径无匹配影响，仅影响 AppleProxServiceFilter 认领；prox filter 不认领时 backboardd 仍能直接匹配并消费 type 14 事件，但失去校准写入与事件加工，影响程度未验证。

## 6. 统计与产物

已确认 11 项、推测 5 项、缺口 2 项。IDA 库：`out/ida/ro-2026-11-30/b2-4/IOKit.flat.i64`、`out/ida/ro-2026-11-30/b2-6b/CoreMotion.i64`（子 agent 均已关闭）；kernelcache.release.v57.i64 只读查询少量符号。主会话复核用 IOKit.flat.i64 session 2f35e6b7。

kernelcache 的 `sysconfig-location-id-override` 读取逻辑（sub_FFFFFE00092AA100）是题 7 的现成线索。
