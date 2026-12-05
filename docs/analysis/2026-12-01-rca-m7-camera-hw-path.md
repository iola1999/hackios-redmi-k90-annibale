# M7 相机条纹与硬件 ISP 路径根因排查（2026-12-01）

跟进：docs/backlog/multimedia.md M7。适用版本：分支 k90-port 当前工作树。分析范围：静态。逐条出处见 `out/rca-2026-12-01/m7/notes.md` M7 节（已确认 7/推测 3/缺口 3）。

## 1. 结论（驱动资源已核对，硬件 ISP 试验另计）

现有软件管线的条纹有历史修复记录。设备树中 cam_clk-supply 指向 cam_cc_titan_top_gdsc，资源地址为 0xadf134c。清理记录列出本地诊断目录 cam1-diag-1121，能否从其他已登记输入重建其内容仍待核对。

## 2. 现象与已有记录

条纹结案与硬件核对记录在批文档。TFE2 删除属清理批事实。

## 3. 复核依据

m7/notes.md 中记录了设备树 phandle、供电资源地址和旧诊断目录。现行软件管线的历史条纹与新试验的硬件 ISP 路径分别记录。

既有真机对照定位到了 RAW 生产端。gl1u 后摄的 24,000 个 256 字节块中恰有 12,000 个未写入，CAMNOC 记录地址译码错误。TFE2 诊断中单独恢复写入器 `system_cache_cfg` 的复位值后写全整帧，最终修复内核上前后摄的 24,000、18,498 个块均写入。该对照支持旧竖条纹属于写入器配置。它验证的是 RAW 帧完整性，后续硬件 ISP 质量和稳定录像需要不同的输出测量。[相机写入器逐项对照](../progress/2026-11-21-user-test-issues.md)

## 4. 推测

无新增。

## 5. 已排除的原因

「cam_clk-supply 归属不明」——已静态证实，排除。

## 6. 修复方向

是否继续验证 TFE2，取决于硬件 ISP 的具体需求及试验输入是否可复现。

## 7. 缺口与所需条件

当前缺少旧诊断补丁的可重建输入、TFE2 持续输出图像的读数及与当前软件处理链的同场景画质对照。

## 8. 轮次与来源

设备树与驱动地址对照见本地 m7/notes.md。已有条纹定位见[相机管线记录](2026-11-17-camera-pipeline-and-isp-fixes.md)。

## 9. 后摄首次识别与重新上电后的读取

12 月 5 日，K90 前摄 mode 4 能读到一帧 2592×1458 RAW，后摄 mode 24 在同次开机中出现两种失败。首次打开时未读到后摄 ID，能力查询返回 `ENOTSUP`。另一次打开时先读到 `0x5650`，传感器重新上电后对寄存器 `0x300a` 的 CCI 读取超时，采集返回 `ENXIO`。驱动已将 `cci_ready` 清零，随后三次重新识别都未发起新的总线事务。[前后摄单帧对照](../../out/g18-camera-settings.igibyBKD/native/summary.json) · [重新识别日志](../../out/g18-camera-id.n4f78atO/device/app/camera-signals.json)

| 对照 | 实测结果 |
| --- | --- |
| 只延长身份读取等待 | 等待预算从约 2.5 ms 增至 100 ms，仍有 4 条命令待执行、4 条已配置执行、当前命令 `0xa3029`。FIFO 为空，未收到读完成中断。[队列记录](../../out/g18-camera-id.n4f78atO/queue-device/observed/signals.json) |
| 使用 SM8750 的完整复位序列 | 同代驱动在首次初始化时向复位寄存器依次写 `0x0f73f3f7` 和 `1`，复位完成由状态位 24 确认。K90 在一次真实读取失败后重新初始化 CCI，收到复位确认，系统相机随后交付了 76 帧预览。[寄存器定义](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/camera-kernel/drivers/cam_sensor_module/cam_cci/cam_cci_hwreg.h#L11-L14) · [初始化顺序](https://github.com/OnePlusOSS/android_kernel_modules_and_devicetree_oneplus_sm8750/blob/d50b305f7da9e14715a25120a4ac7b1a4b8b97c3/vendor/qcom/opensource/camera-kernel/drivers/cam_sensor_module/cam_cci/cam_cci_soc.c#L58-L74) · [K90 恢复记录](../../out/g18-camera-id.n4f78atO/reset-device/observed/camera-signals.json) |

正式内核使用原有身份读取时限。初始化须等到复位确认，确认超时则保持 CCI 不可用。后摄重新识别前若上次传输失败，会重新初始化主控制器。正、反例覆盖复位时序及确认失败后的总线占用。后摄连续两次打开分别采集 58 和 65 帧，实际交付 57 和 65 帧。前后摄单帧均成功，退出后相机已断电。[正式内核验收](../../out/g18-camera-id.n4f78atO/final-device/app/camera-signals.json)
