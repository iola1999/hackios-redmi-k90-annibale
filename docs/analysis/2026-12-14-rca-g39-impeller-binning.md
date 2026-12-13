# G39：PiliPlus 文字与图标空白（2026-12-14）

## 1. 复现范围

[Issue #14](https://github.com/iola1999/hackios-redmi-k90-annibale/issues/14) 报告 PiliPlus 只显示页面布局，文字和字体图标全部空白。K90 的 Adreno 830 在硬件分箱时读错了顶点位置寄存器。触发条件是顶点着色器先输出普通插值数据，再输出位置，分箱编译又移除了前面的插值数据。

- 设备运行 iOS 26.6.2（23G90），基线为 `12377-p17fq4` 内核和用户态 `01f9664`。
- [PiliPlus 发布页](https://github.com/bggRGjQaUbCoE/PiliPlus/releases) 的 `PiliPlus_ios_2.2.1+5655.ipa` 共 25,053,075 字节，SHA-256 为 `79f2bea84ec9a89dc08cfbb67bc9a1c973a14eb6f58a4e8b90cb70f1f317ff79`。
- 同一次开机，默认配置下搜索图标、顶部和底部标签空白。仅给测试进程设置 `FD_MESA_DEBUG=nobin` 后，中文、数字和图标恢复。清空设置并重新启动应用，空白复现。

## 2. 从字形图集到顶点输出

按 `imp_glyph_atlas` 匹配首个绘制，记录到 `commit 11 work 3` 提交了 6 个索引。输入纹理为 `4096×1024` 的 `A8Unorm`，缩略采样读到非零 Alpha。实际片元 AIR 从第 3 号分量读取覆盖率，顶点 AIR 的返回字段依次为 `v_uv` 和 `gl_Position`。

`Failed to submit glyph atlas command buffer` 出现在 IPA 的 Flutter 二进制字符串中。基线和恢复默认配置后的设备日志均未记录这条错误。

独立 Metal 测试使用 IPA 内的 `GlyphAtlas` 着色器，在图集左上角写入一块 `64×64` 的测试图案。第 0 至 31 列不透明，第 32 至 63 列透明。绘制 `55×55` 的四边形时从第 1 列开始采样，覆盖 31 列不透明像素，预期改变 `31×55 = 1,705` 个像素。

测试读回整个画布，统计与清屏色不同的像素数（`drawn`）。另在 `64×64` 区域逐点对照原始字形着色器的预期颜色（`bad`）。换用 UV 或纯色片元着色器后，颜色会改变，改用覆盖像素数和采样点颜色判断结果。

| 基线驱动上的条件 | 变化像素数 |
| --- | ---: |
| `320×480`，默认配置 | 1,705 |
| `1206×2622`，默认配置 | 0 |
| 同一大画布，指定 `gmem` | 0 |
| 同一大画布，指定 `sysmem` | 1,705 |
| 同一大画布，指定 `nobin` | 1,705 |
| 同一大画布，默认配置，自编顶点着色器先输出 UV | 0 |
| 同一大画布，默认配置，自编顶点着色器先输出位置 | 1,705 |

换用无纹理采样的片元着色器后，先输出 UV 仍是 0 像素，先输出位置则画满 3,025 个像素。去掉深度附件、改用 RGBA 图集或交换顶点输入顺序都未恢复绘制。此测试不依赖字体服务、字体文件或 Flutter 排版。

## 3. 分箱阶段为何丢失位置

1. [AIR 输出翻译](../../hackios-xnu-userland/tools/mesa/air/air_interface.inc) 按返回字段顺序分配 `driver_location`。本例的 UV 占第 0 项，位置占第 1 项。
2. Mesa 26.2.5 的 `ir3_nir.c:remove_nonbinning_output()` 移除分箱阶段不需要的 UV 写入，位置仍在第 1 项。`ir3_compiler_nir.c` 按最高输出下标加一设置 `outputs_count`，先把各项寄存器设为 `INVALID_REG`，再填入实际分配的寄存器。
3. 第 0 项留空，`slot` 初值 0 与 `VARYING_SLOT_POS` 相同。`ir3_shader.h:ir3_find_output()` 原先返回首个编号匹配项，`fd6_program.cc` 因此取到 `INVALID_REG`，跳过位置输出关联。

[Mesa 补丁 0035](../../hackios-xnu-userland/tools/mesa/rebase-26/0035-ir3-skip-unassigned-outputs.patch) 让查找跳过既无寄存器又无 `alias.rt` 分量的空槽。顶点字段顺序、应用配置、字体和硬件分箱策略均保持原样。

顶点与片元阶段共用这个查找函数。`fd6_program.cc` 还需要读取片元输出的 `aliased_components`，即使四个分量都通过 `alias.rt` 写入，通用寄存器为 `INVALID_REG`。只按寄存器过滤时，`g39-bin` 轮恢复了文字，但首页搜索框和底部导航栏丢失底色。独立纯色测试也从 3,025 个像素降到 0。

## 4. 回归

[ir3 宿主测试](../../hackios-xnu-userland/tools/mesa/tests/README.md) 编译两种输出顺序，分别检查绘制和分箱版本，另检查四个分量全部使用 `alias.rt` 的片元输出。原生 Mesa 26.2.5 在位置排第二时复现 `INVALID_REG`，位置排第一时成功。

应用 `0018` 和 `0035` 后，ir3 的 24 项检查全部成功。用户态宿主回归运行 61 个测试程序，全部成功，无跳过项。

`kernel-12377-p17fq4-g39-alias` 轮使用默认配置，未设置 `FD_MESA_DEBUG`。新旧辅助盘各 753 个条目，仅 `/lib/libannibaleair.dylib` 有变化。两轮均使用相同的内核、IPA 及已安装的字体。

| `1206×2622` 真机测试 | 结果 |
| --- | --- |
| 分别用 IPA 原始顶点着色器、先输出 UV 和先输出位置的两个自编版本，搭配原始片元着色器 | 三组各改变 1,705 个像素，检查区域均无错误像素 |
| 两种输出顺序，片元按 UV 着色 | 两组各改变 3,025 个像素 |
| 两种输出顺序，四个分量均为常量 | 两组各改变 3,025 个像素，左右采样点均为预期绿色 |
| PiliPlus 首次启动、进入搜索后返回、结束进程再启动 | 中文标题、英文、数字、字体图标、搜索框和底部导航栏底色均正常 |
| 系统桌面和设置 | 前后台切换后能正常显示，未观察到 SpringBoard 重启或 GPU 停转 |

首页搜索框中只显示放大镜。PiliPlus 2.2.1 的[搜索词设置](https://github.com/bggRGjQaUbCoE/PiliPlus/blob/217fb54f51f6764176319bbdedab2a7522d75401/lib/utils/storage_pref.dart#L725-L726)默认关闭，[首页控制器](https://github.com/bggRGjQaUbCoE/PiliPlus/blob/217fb54f51f6764176319bbdedab2a7522d75401/lib/pages/home/controller.dart#L25-L53)将搜索词初始化为空字符串，开启后才请求推荐词。进入搜索页后，输入框显示“搜索”，热搜列表文字和图标均可见。

本轮 `wifi_awdl=1` 在生成的启动参数中出现一次。蓝牙就绪，`awdl0` 和 `en0` 均存在，普通 Wi-Fi 的 HTTPS 请求返回 200。双向文件传输结果见 [P17](2026-12-01-rca-p17-airdrop-awdl.md)，本轮未重测传输速度。
