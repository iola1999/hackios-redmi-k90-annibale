# G48：OpenGL ES 颜色输出 yInvert 丢失导致画面上下镜像（2026-12-22）

状态：✅ 根因已修复，宿主回归、arm64e 编译与真机复测通过。GitHub issue #38 的网易云音乐播放页大号歌词与自绘特效层已恢复正立；星露谷与植物大战僵尸未安装在测试机，对应场景待验收。

## 1. 现象与范围

- 星露谷与植物大战僵尸横屏时整幅画面上下镜像，触控 Y 方向相反。
- 网易云音乐竖屏播放页的大号歌词与特效层上下镜像；系统 UI、控件、小字歌词和左右方向正常。
- 现象位于应用内 OpenGL ES（GLD，`com.apple.metal.gl`）的颜色输出路径，与横竖屏旋转无关。旋转映射与视口公式已在原生 Metal 探针中对照，未发现偏差。

## 2. 根因

`AppleMetalGLRenderer` 在 IOSurface-backed 颜色附件描述符上设置 `yInvert = YES`，并在部分路径通过私有 encoder SPI `setColorResolveTexture:...yInvert:` 传递同一标志。

本机驱动原先只在 resolve 纹理路径处理了 `yInvert`。普通颜色附件写入（`storeAction = 4`，无 `resolveTexture`）的翻转被丢弃，AIR 的 `rwa_render_draw` 也没有颜色输出翻转的实现。

网易云音乐的 drawable 实测为 `1206x2622`、`samples 1`、`store 4`、`yinvert 1`、无 `resolveTexture`，每帧有多次 pass 写同一 IOSurface。只对整张目标做翻转会把前一个 pass 的结果翻回去，画面在翻转与不翻转之间交替，与用户看到的“一下翻转、一下不翻转”一致。

原生 Metal（M5 Ultra 探针）的 `yInvert` 行为：

- 只翻转 IOSurface-backed 颜色目标的 store 行，普通堆纹理不翻转。
- fragment 的 `[[position]]`、culling、深度与模板保持逻辑行。
- draw 未覆盖的像素保持原内存内容。
- 无 draw 的 load/store 不翻转已有内容。
- 同一纹理既作颜色附件又作 resolve 目标时，单采样 yInvert resolve 仍执行翻转。

## 3. 修复

### 3.1 驱动（annibalemetal）

- `annibalemetal_renderencoder.inc` 初始化时读取每个颜色附件的描述符 `yInvert`；带标志且附件为 IOSurface-backed 时置位 `_outputYInvertMask`，供 AIR 识别颜色输出需要翻转的附件。
- 保存原始附件视图 `_attachment`；带 `yInvert` 时禁用“直接重定向到 resolve 纹理”和“末尾普通拷贝”两条优化路径。
- encoder SPI 设置 resolve 时恢复被直接重定向的 `_color`、释放旧的 `_resolveTo`；非翻转、单采样、同格式的 resolve 继续走末尾普通拷贝，其余交给 AIR 的 `resolve_yinvert_mask` 处理。
- 颜色附件与 resolve 目标指向同一纹理时不在每个 draw 上重复翻转，避免把已经正确的结果再次翻回去。
- `struct rwa_draw` 末尾追加 `output_yinvert_mask`（偏移 376，总长 384）；`annibalemetal.m` 与 `air_metal_render_create.inc` 的静态断言同步更新。

### 3.2 AIR（libannibaleair）

- `rwa_render_draw` 对 `output_yinvert_mask` 标出的单采样颜色附件创建临时纹理：先把目标内容按行翻转拷贝进临时纹理，用正常视口与逻辑坐标绘制，结束后再把临时纹理按行翻转拷贝回真实目标。
- 临时纹理只承载本次 draw 的颜色输出；未绘制像素在两次翻转后保持原值，多次 pass 写同一 drawable 时不会互相抵消。
- 深度与模板附件保留在原纹理上；颜色附件支持多附件（MRT）逐个重定向与回写。
- framebuffer 切换放在 `bind_stage` 之前，避免 `state_framebuffer` 清空刚绑定的采样视图。
- `resolve_color_attachments` 的“颜色已翻转”参数改为逐附件位掩码 `color_flipped_mask`；`resolve_yinvert_mask` 的 resolve 翻转语义保留，同资源 alias resolve 仍先 blit 到临时纹理再翻转写回。

## 4. 验证

### 4.1 宿主

- `hackios-xnu-userland/tools/air/resolvecheck.sh`：PASS。覆盖普通与 yInvert 多采样 resolve、单采样 yInvert resolve、单采样 alias resolve、输出 yInvert 重定向（整幅与带 scissor 的局部绘制）、深度测试拒绝时颜色保持、双颜色附件 MRT 的逐附件翻转与未写入附件保持清屏值。
- `hackios-xnu-kernel/tools/tests/test-metal-rotation-resolve.py`：PASS。覆盖 32 组 resolve 记录与生命周期组合、SPI yInvert 切换、单采样 alias、临时纹理两步 blit 与逐附件 `color_flipped_mask`。
- `python3 tools/k90auto/build-air.py`：arm64e `libannibaleair.dylib` 14,507,056 字节，sha256 `7be9f2dcd91eb661a6fbac9c8a447db819fd63552233913b70cf1b9edd0819a7`。
- `GPU_SPEED=14 python3 tools/k90auto/package.py`：`libannibalemetal.dylib` sha256 `baa98f286e03c7ed7689b725b9307a64de4e0c4f5282122a459254d26ebaee5d`，`root.apfs` sha256 `031daa1d6713fff58d74ba4daa19dacbab8e259408b64374f4958f1f94540105`。

### 4.2 真机

`kernel-12377-v033-issue38-g48t7` 轮使用上述驱动与 AIR（payload sha256 `e0cd732d6b10c9e3de4061a55e3be731622aab4f9c1094beed157409aecdb9e0`）。

- GLESPresent 全屏无深度探针：`1206x2622`、`store 4`、`yinvert 1`，画面正立（顶部蓝色、底部红色、右上黄色块）。截图 `../progress/evidence/k90auto/kernel-12377-v033-issue38-g48t5/run/issue38-g48t5-glespresent2.png`（与 t7 同一驱动/AIR 哈希）。
- GLESPresent 全屏深度探针：`colour 1 depth 1 samples 1`，commit 完成且 `errors 0`，画面正立。截图 `../progress/evidence/k90auto/kernel-12377-v033-issue38-g48t7/run/issue38-g48t7-glesdepth.png`。
- 网易云音乐播放页：大号歌词「制作人：郑润泽/苗柏杨」与金色粒子特效层正立，连续多张截图方向一致，无整面翻转交替；`neteasemusic` 日志 `errors 0`。截图 `../progress/evidence/k90auto/kernel-12377-v033-issue38-g48t7/run/issue38-g48t7-netease5.png`、`issue38-g48t7-netease-play1.png` 与 `../progress/evidence/k90auto/kernel-12377-v033-issue38-g48t6/run/issue38-g48t6-netease-play1.png`。
- 系统桌面与状态栏方向正常，无新增 GPU 错误或进程重启。
- 星露谷与植物大战僵尸未安装在测试机，未直接复测。

## 5. 未验证与边界

- 星露谷、植物大战僵尸两个原场景缺少安装包，待设备上装有对应应用时复核横屏画面与触控 Y 方向。
- 多颜色附件（MRT）的 yInvert 重定向由宿主像素测试覆盖，测试机没有使用该组合的应用。
- 非全屏 `320x480` CAEAGLLayer 测试视图在本机黑屏，但 `presentRenderbuffer:` 返回成功、GL error 为 0、驱动 commit 正常；该现象与本修复无关，本轮未展开。
- 深度探针最初把深度 renderbuffer 留在 `GL_RENDERBUFFER` 绑定上，导致 `presentRenderbuffer:` 报 `GL_INVALID_OPERATION`（0x502）而 GLD 未提交 encoder；修正探针绑定后验证通过。
