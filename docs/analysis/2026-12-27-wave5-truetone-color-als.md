# REDMI K90 前置 CCT 传感器与原生 True Tone 颜色 ALS 契约（Wave 5 Track I4）

日期：2026-12-27。关联专题：[K90 传感器清单](2026-11-30-ro-k90-sensor-inventory.md)、[iOS HID 服务契约](2026-11-30-ro-sensor-hid-contract.md)、[传感器内核服务](2026-11-30-ro-sensor-kernel-services.md)、[P14 传感器最后一跳](2026-12-01-rca-p14-sensors-last-mile.md)。适用范围：Wave 5 Track I4 的前端颜色光感与色温通道（与 `IOMobileFramebufferSetMatrix` 硬件 DPU PCC 通路配合，无文件重叠）。

## 1. 背景与结论

本轮实现了 REDMI K90 前置 Goodix GLS6151 色温传感器到 iOS 26.6.2（23G90）`CoreBrightness` 的原生颜色光感链路。内核 `annibale_sensors_ssc.inc` 通过 ADSP QMI `SNS_CLIENT` 订阅 `cct_front` 并将校准后的开尔文色温通过新增的 168 字节 `ANNIBALE_SENSORS_GET_ENVIRONMENT_V3` 快照导出给用户态。`input26-service` 在内置环境光虚拟 HID 服务（`0xFF00/4`）上发布 `ALSSensorType=9`、`Placement=1`、`Orientation=1`，并将色温与照度转换为 CIE 1931 XYZ（`ColorSpace=1`）写入每个 type-12 光感事件。

所有宿主测试（9 项传感器与 `input26` 测试，含 ASan+UBSan）、XNU 12377 `arm64` 语法检查与 iPhoneOS `arm64e` 编译检查均已通过。真机 True Tone 实测与 Settings 开关可见性待合并构建后在 K90 验证。

## 2. K90 ADSP 固件 `cct_front` 实测协议

依据 K90 原厂持久化清单 `persist/sensors/sensors_list.txt` 与 ADSP 固件段（`adsp.b25`、`adsp.b31`、`adsp.b34`）的 Hexagon 反汇编，GLS6151（`sns_glsx`，I2C bus 13，地址 `0x31`，IRQ 163）在 QSH 上发布的色温传感器数据类型名称为 `cct_front`（变化上报）与 `cct_front_strm`（连续流），固件中不存在裸名 `cct`；后置 STK6A2x 仅提供照度通道，无后置色温。

| 固件位置 | 函数或模块 | 确认事实 |
|---|---|---|
| `adsp.b25` `0x232663` / `0x232d00` | `glsx_cct_oc_publish_attributes` | 发布前置变化上报色温传感器，数据类型字符串为 `cct_front`，对应 Android HAL 层的前置 CCT 服务 |
| `adsp.b31` `0xb2049d0c..0xb204a040` | `glsx_generate_cct_response` | 响应 `SNS_STD_SENSOR_MSGID_ON_CHANGE (514)` 并输出 `SNS_STD_SENSOR_EVENT (1025)`；`data[0]` 为应用 `glsx_platform.als.cct_coef` 后的开尔文色温（浮点，固件裁剪至 `[2500.0, 10000.0]` 并带 10% 迟滞），`data[3]` 为浮点照度 |
| `adsp.b34` `0xb212b680..0xb212b740` | `sns_dual_cct_inst_notify_event` | 消费 `cct_front` 事件：`data[0]`（`r29+#0x50`）转为整型写入前置 CCT 槽位（`r21+#0x3c`），`data[3]`（`r29+#0x5c`）转为整型写入前置照度槽位（`r21+#0x34`） |

驱动保留现有 `ambient_light`（`SSC_ALS`）作为主照度来源，避免自动亮度受色温 10% 迟滞影响，同时新增 `SSC_CCT`（`cct_front`）专责前置色温。`SSC_CCT` 纳入 `SSC_RESTS`，息屏时随光感与运动流一起停止，亮屏时重新订阅；ADSP 服务离线上线时清除来自 SSC 的色温缓存并保留通过 `sysctl` 注入的调试值。

## 3. 23G90 CoreBrightness 颜色 ALS 契约

反汇编本地 23G90 共享缓存中的 `CoreBrightness.framework` 确认了颜色光感服务识别与事件字段布局：

- **服务属性判定**：`0x1e264dc84..0x1e264dd3c` 与 `0x1e277eed0..0x1e277ef50` 通过 `IOHIDServiceClientCopyProperty(service, CFSTR("ALSSensorType"))` 读取整型编号，仅当值为 `8` 或 `9` 时置位 `colorSupport` 并将该服务接入颜色 ALS 客户端。`CBALSNode` 属性加载器（`0x1e2651aac`）同批读取 `Orientation`、`Placement` 与 `ALSSensorType`。
- **Harmony 可用性与硬件矩阵**：`0x1e26d6544` 初始化默认 Harmony 参数表并返回 `true`，未读取额外的 `IOMobileFramebuffer` IORegistry 属性；`0x1e27a4e40..0x1e27a5130` 根据颜色 ALS 服务是否存在决定 `harmony available`。
- **事件字段与比例**：`CBALSEvent`（`0x1e260dc84..0x1e260dd58`）与 `CBColorSample`（`0x1e27ac8cc..0x1e27aca44`）要求 `0xc0006`（`ColorSpace`）等于 `1`（CIE 1931 XYZ），随后读取 `0xc0007..0xc0009`（`ColorComponent0..2` = `X/Y/Z`）与 `0xc000b`（`Illuminance` = `lux`）。`CoreBrightness` 自身在 `0x1e26d2380..0x1e26d23c4` 按 `new_lux / Y` 重缩放 `X/Y/Z`，确认 `Y` 应直接等于 `lux`。当 `X == 0` 或 `Y == 0` 时 `CBALSEvent` 将色度清零，暗场（`0 lux`）输出 `(0, 0, 0)` 安全无除零风险。
- **待真机确认的辅助门控**：`CoreBrightness` 还包含 `sub_1E26F68E8`（遍历 `IODeviceTree:/arm-io/aop/iop-aop-nub` 子节点搜索 `als-supports-color`）和 `CBU_IsHarmonySupported`（`0x1e26f64d0`，检查 `kern.bootargs` 中的 `FORCE_HARMONY_SUPPORT`）。二者在 `CoreBrightness` 内部无直接调用点，需在真机上确认 Settings 显示与亮度界面是否依赖这两个标志。

## 4. 内核与用户态实现

实现严格保持既有 `V1`（48 字节）与 `V2`（144 字节）ioctl 结构体不变，新增 `V3` 接口与独立色度学头文件：

- **内核 ABI 与驱动**（[annibale_sensors.h](../../hackios-xnu-kernel/xnu/files/bsd/sys/annibale_sensors.h)、[annibale_sensors.c](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors.c)、[annibale_sensors_ssc.inc](../../hackios-xnu-kernel/xnu/files/bsd/dev/annibale/annibale_sensors_ssc.inc)）：
  - 新增 168 字节固定布局 `struct annibale_environment_snapshot_v3`（`ANNIBALE_SENSORS_GET_ENVIRONMENT_V3`，`_IOR('S', 15, ...)`）与有效位 `ANNIBALE_ENV_VALID_FRONT_CCT`（`1 << 3`）。`V2` 快照保持原有标志位不变。
  - `annibale_sensors_ssc.inc` 无浮点指令解码 `cct_front` 的 `f32[0]`，拒绝 `NaN`/`Inf` 以及 `[1000 K, 30000 K]` 之外的异常值。
  - 新增可读写 `sysctl kern.annibale.als_cct` 与 `/dev/annibale-sensors` 文本写入命令 `cct <kelvin>`（写入 `0` 清除注入），用于无外置光源时的确定性验证，且不置位 ALS 发布标志 `ANNIBALE_SENSOR_SRC_INJECTED`。
- **用户态色度学与 HID 派发**（[input26_als_color.h](../../hackios-xnu-userland/userland/src/services/input26_als_color.h)、[input26_environment.inc](../../hackios-xnu-userland/userland/src/services/input26_environment.inc)、[input26_service.c](../../hackios-xnu-userland/userland/src/services/input26_service.c)）：
  - `input26_als_color.h` 为纯 C11 头文件（无额外库依赖），按公开 CIE 色度学公式将色温转换为 CIE 1931 `(x, y)`：`[1667 K, 4000 K)` 使用 Kang et al.（2002）黑体三次多项式，`[4000 K, 25000 K]` 使用 CIE 15:2004 D 系列日光轨迹（使 `6504 K` 落在 D65 白点 `(0.31271, 0.32912)` 附近），缺失或无效色温回退至 D65 中性白点 `(0.31271, 0.32902)`，并按 `X = lux * x / y`、`Y = lux`、`Z = lux * (1 - x - y) / y` 生成三刺激值。参考了 `tiann/iDroid` 项目关于 `ALSSensorType=9` 与 `ColorSpace=1` 契约的公开文档描述，代码全部独立编写。
  - `input26_service.c` 为 `0xFF00/4` 光感服务写入 `ALSSensorType=9`、`Placement=1`、`Orientation=1`；`input26_environment.inc` 优先读取 `GET_ENVIRONMENT_V3` 并逐级回退 `V2`/`V1`/旧接口，在照度或色温任一变化时派发新事件，并在 `copyEvent` 中返回同步的三刺激值。

## 5. 验证结果与剩余项

| 检查项 | 结果 | 覆盖内容 |
|---|---|---|
| [test-adsp-ipcrtr-sensors.py](../../hackios-xnu-kernel/tools/tests/test-adsp-ipcrtr-sensors.py) | 通过（ASan+UBSan） | `cct_front` SUID 查找与 `514` 变化订阅、168 字节 V3 ABI、有效开尔文解码、`NaN`/`Inf`/越界拒收、`sysctl_als_cct` 注入与清除、息屏停止/亮屏恢复、SSR 复位 |
| [test-input26-als-color.py](../../hackios-xnu-userland/tools/tests/test-input26-als-color.py) | 通过（ASan+UBSan） | 2000 K、CIE Illuminant A（2856 K）、3500 K、D50（5003 K）、D65（6504 K）、D75（7504 K）、D100（10000 K）精度、两段区间严格单调性、越界裁剪、无效值回退 D65、0 照度清零、V3 ABI 偏移一致 |
| [test-input26-als-fields.py](../../hackios-xnu-userland/tools/tests/test-input26-als-fields.py) | 通过（Darwin IOKit） | 真实 Darwin IOKit 读回 `0xc0006=1`、`0xc0007..0xc0009`（D65 与 2856 K / 10000 K）、`0xc000b=lux` 与 `0xc000a=0` |
| [test-input26-environment.py](../../hackios-xnu-userland/tools/tests/test-input26-environment.py) 与其余 5 项 `input26` 测试 | 9/9 全部通过 | `ALSSensorType=9`/`Placement=1`/`Orientation=1` 注册校验、定照度变色温重派发、`copyEvent` 一致性、V3 到 V2 回退、HID 回调队列无阻塞 |
| XNU 12377 `arm64` 与 iPhoneOS `arm64e` 编译 | 0 错误 0 警告 | `annibale_sensors.c`（`-Wall -Wextra -Wshadow`）与 `input26_service.c`（`-Os -Wall -Wextra -Werror`） |

剩余真机待验项：与 `IOMobileFramebufferSetMatrix`（DPU PCC）合并出包后，在 K90 上确认 ADSP `cct_front` 实时读数、`CoreBrightness` 日志出现 `harmony available: 1 ( ... | color ALS available | ... )`，以及不同色温灯光或 `sysctl kern.annibale.als_cct` 注入下 True Tone 白点切换与 Settings 开关行为。
