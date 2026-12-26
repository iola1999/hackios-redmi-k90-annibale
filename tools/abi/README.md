# HackiOS Mac 原生 ABI 回归测试框架

本目录提供与 macOS 原生 XNU／APFS／Metal 对照的 ABI 回归测试框架（参考 `tiann/iDroid` 的录制对照与双向偏差清单思路，面向 HackiOS 实机与宿主引擎重新编写）。每个探针不做断言，只输出 `@ <key>: <value>` 格式的确定性观测并以 `@ __end__: ok` 结束；macOS 原生录制结果存于 `expected/<probe>.txt`，刻意保留的平台或硬件差异登记在 `deviations.txt`。

## 1. 常用命令

```sh
python3 tools/abi/run-abi.py record           # 在 macOS 上双跑防抖并刷新 expected/*.txt
python3 tools/abi/run-abi.py xnu              # 在 macOS 上严格零偏差复核 expected/*.txt
python3 tools/abi/run-abi.py host             # 运行 HackiOS 宿主实现并与 expected/*.txt 双向比对
python3 tools/abi/run-abi.py build-ios        # 交叉编译 arm64e iOS 探针至 out/abi-ios/（可选实机运行）
python3 tools/run-host-tests.py abi-harness   # 运行全套比较器单测 + xnu + host 回归
```

## 2. 双向偏差清单规则（`deviations.txt`）

每条记录格式为 `probe | key | hackios_value | reason`。比较器 [abi_compare.py](abi_compare.py) 同时检查两个方向：

- 实测值与 macOS 基线不一致且未在 `deviations.txt` 登记，或演变为第三个值，判定失败（捕获新回归）。
- 已登记在 `deviations.txt` 的键如果实测值已重新与 macOS 基线一致，同样判定失败（捕获陈旧偏差，要求及时删除条目）。
- 登记的键在 `expected/<probe>.txt` 中不存在时判定失败（捕获孤立条目）。

## 3. 首批探针范围

- `apfs_write`：对比 macOS 原生 APFS 与 `hackios-xnu-kernel` 实际 `apfs_write.c` 在建文件、硬链接、重命名（含 `RENAME_EXCL`／`RENAME_SWAP`）、截断扩缩与空洞清零、内联及 6 KiB 外置扩展属性、非空目录删除、符号链接与写入代数（`ATTR_CMN_GEN_COUNT`）上的行为。
- `apfs_clone`：对比 macOS 原生 `clonefile(2)` 与 HackiOS S35 `apfs_w_clone()` 的独立 inode、写时复制隔离、源文件删除后幸存、扩展属性复制隔离与目录树克隆行为。
- `metal_caps`：对比 macOS 原生 `MTLCreateSystemDefaultDevice()` 与 `annibalemetal_{device_caps,texture}.inc` 提取出的真实 Objective-C 方法在统一内存、线程组上限、共享内存大小、采样数与线性纹理／纹理缓冲对齐规则上的行为。
- `el0_timer`：面向真实 ARM64 EL0 的通用定时器探针（GH `#8`／S19），验证 `MRS CNTFRQ_EL0` 与换行分隔的 `isb\nmrs CNTVCT_EL0` 无 `SIGILL`、目标寄存器确实被改写、32 次连续读单调、1 ms 推进且 `CNTVCT/CNTFRQ` 与 `mach_absolute_time()` 换算时长一致；`build-ios` 同步用 `objdump -d` 校验产物真实包含两条 `mrs` 指令（在 macOS 运行 `xnu` 基线，在 K90 实机运行 `out/abi-ios/abi_el0_timer`）。
- 跨仓库共享的 sysctl、IOKit 选择子、`notifyd` 通道与 NVRAM 契约登记见 [跨层契约注册表](../../docs/contracts/README.md)。
