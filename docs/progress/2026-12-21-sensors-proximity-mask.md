# 接近传感器近态掩码与模式处理（2026-12-21）

## 1. 本轮结果

用户态 `input26-service` 的近态掩码由 `0x41` 改为 `0x440`。被动检测路径现在同时得到 `Receiver` 的 `0x40` 和 `ReceiverCrudeMonitoring` 的 `0x400`。`DetectionMode` 增加“未收到”状态和单调请求序号，显式模式 0 停止主动派发及 `copyEvent` 返回，非零模式变化重发当前状态。

本轮没有修改内核。真机使用现有 `12377-fb-overlay7` 内核启动，kernel SHA-256 为 `56850863b25bdc78688611f6d6856100af60d18e2eb4245ffdf08b878af11711`，启动盘 SHA-256 为 `dc89ae3046f18e4f182d5dc4690ffbb32708a2906edd9be70fabdcaa9748de42`。部署的 `input26-service` SHA-256 为 `88bccbb3d68069aa058ef7aa6525233f8b7f757b407ddc7fef33f2a514de34f9`。

## 2. 宿主验证

- `tools/tests/test-input26-proximity.py` 读取真实 IOKit 事件字段，确认 near 事件 `0xe0000` 为 `0x440`，far 为 0。
- `tools/tests/test-input26-environment.py` 新增模式场景，覆盖未知模式首派发、near/far、显式 0 停发与 copy 为空、非零恢复重发、非零到非零重发。
- 现有 ALS 字段、环境事件、HID 队列和内核 SSC 宿主回归继续通过。

## 3. 真机验证

轮次目录为 `docs/progress/evidence/k90auto/kernel-12377-fb-overlay7-proxmask1/`。解锁后 backboardd 向服务发送 `passive/1`，input26 派发首份 far，backboardd 记录：

```text
send mode passive/1 to proximity service 11F865A000002
input26: dispatched proximity near=0 (mode=0x1)
Proximity [passive]: (<none>) ... [HID zero mask]
```

用现有 `kern.annibale.prox_near` 注入 near 后，input26 派发 `near=1`，backboardd 在同一 passive 模式识别到两个信号位：

```text
input26: dispatched proximity near=1 (mode=0x1)
Proximity [-] (Receiver|ReceiverCrudeMonitoring)
send prox event:Proximity [passive]: (ReceiverCrudeMonitoring)
```

再注入 far，事件恢复为零掩码，并记录 `[client mask mismatch]`，与本次 far 后客户端期望状态一致：

```text
input26: dispatched proximity near=0 (mode=0x1)
Proximity [passive]: (<none>) ... [client mask mismatch]
```

本轮只验证软件注入和 passive 路径。主动通话模式尚未触发，显式 `DetectionMode=0` 未在系统流程中出现。物理遮挡、贴耳灭屏、移开亮屏和通话结束恢复仍待人工操作。SSC 的 proximity SUID 本轮也未取得，登记结果为 `count=0`。

## 4. 构建与回退

用户态以 `IOS=../ios26 COMPILE_ONLY=1 bash build.sh` 构建，`obj/input26-service` 与 `root/bin/input26-service` 哈希一致。旧版 `0x41` 只有在主动模式能覆盖接收器位，passive 路径会丢失近态；回退会恢复该缺陷。

后续停流实验必须保留本节 passive 掩码验收，并先确认 SSC 数据源。`DetectionMode=0` 的停流尚未实现，本轮只停止用户态派发和同步查询。
