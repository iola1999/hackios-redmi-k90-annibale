# 键盘区域拖动卡顿只读分析

适用版本：iOS 26.6.2（23G90）、iPhone18,3／V57AP。分析日期：2026-11-30。范围：QuartzCore、UIKitCore、TextInputUI 及批 29 的键盘区域拖动卡顿现象；只读分析，不修改代码，不触碰设备。本文只列候选和依据，不对根因下定论。

## 1. 核对

1. `UIKBBackdropGroupName` 捕获组：主会话复核 `UIKitCore.flat` `sub_189813D14` 前 90 条指令，确认 `0x189813da8` 取 `_UIKBBackdropGroupName`、`0x189813db0` 载入 cfstr `"UIKBBackdropGroupName"`；后续调用桩经 `uikitcore.stubs.txt` 核对依次为 `_setGroupName:`、`_captureGroup`、`setGroupNamespace:`、`setBackgroundEffects:`。结论一致。
2. QuartzCore backdrop 捕获与收集：主会话复核字符串 `0x184295730`、`0x1842957a6`、`0x1842957cc`、`0x18428c80a` 及 xref，确认捕获日志唯一数据引用在 `sub_183F2AE04`，收集日志唯一数据引用在 `_CARenderBackdropCollect_0`。结论一致；“逐帧”完整调用链本轮未重新展开，文档保留为机制存在加上下文推测。
3. legacy 键盘模糊参数：主会话复核 `sub_189DA79E4` 反编译、`setBlurRadius:`／`setSaturationDeltaFactor:` 桩解析和四个常量，确认高质量档为饱和度因子 1.8、模糊半径 20.0，低质量档为 1.0、0.0。结论一致。复核原文见 `out/ida/ro-2026-11-30/t4/review-main.md`。

主会话审阅时另核对一处：共享缓存 0x18ae56af8 起的双精度常量为 1.0、1.8、0.0、10.0、20.0（0x18ae56b18），含 3.3 引用的 1.8 与 20.0。

## 2. 分析方法与材料说明

- 材料：`out/ida/ro-2026-11-30/t4/` 下已抽出的 QuartzCore、TextInputUI、UIKitCore（均来自 `hackios-xnu-kernel/ios26/23G90__iPhone18,3/` 共享缓存，iOS 26 23G90）。抽出库装载地址与共享缓存地址一致（QuartzCore `0x183ed3000`、UIKitCore `0x189128000`、TextInputUI `0x1907ab000`），下文未特别说明的地址均为共享缓存地址。
- 关键工具问题与解决：抽出文件中的数据指针是 v5 slide-info 压缩编码（`dyld_chained_ptr_arm64e_shared_cache_rebase` 位域，链式拓扑在各 subcache 的 slide info blob 里），idalib 不解码，导致 ObjC 元数据与 xref 全灭。本目录 `flatten_cache_ptrs.py` 按 dyld 公开格式（`dyld_cache_slide_info5`，实测 `page_start[]` 单位为字节、`next` 单位为 8 字节步长，与 dyld 文档伪代码不一致，已按实测修正）把链槽还原成最终地址，产出 `*.flat`；`objc_methods.py` 解析类/方法/IMP 映射（`*.methods.txt`），`resolve_stubs.py` 把 `__objc_stubs` 的每个桩解析成选择器名（`*.stubs.txt`）。
- 后续：指针还原已并入 `dsc.py extract --flatten-pointers`，见 [QuartzCore 静态分析](2026-10-29-quartzcore-vtable-26.md)。
- 已知工具缺口 1：约 4～15% 的类（含 CABackdropLayer 本体）的方法列表被缓存构建器去重到 libobjc 共享区（`__OBJC_RO` 子缓存），使用另一套紧凑序列化（实测头部 `entsizeAndFlags=8 count=2/3`、8 字节条目，格式未破解），这些类的 ObjC 方法表缺一角；不影响本 notes 的主要结论，因为关键依据均来自已解码的类与 C++ 渲染层。
- 已知工具缺口 2：UIKitCore 扁平化时 445504 个指针槽中 257 个解码目标越界未写入（占 0.06%，疑为高字节标记指针），影响极小。
- 跨镜像常量：部分被引用对象在镜像外的共享区（如 `.33.dylddata` 的共享 GOT 区），已通过整缓存读取核实。

## 3. iOS 26 键盘背景图层与滤镜

### 3.1 键盘背景视图把自身加入具名捕获组「UIKBBackdropGroupName」【已确认】

`-[UIKBBackdropView initWithFrame:style:]`（UIKitCore，`0x189813d14`）开头反汇编（共享缓存地址）：

```
189813da8  ADRL X8, _UIKBBackdropGroupName      ; -> 0x1e6522f30
189813db0  LDR  X2, [X8]                        ; cfstr "UIKBBackdropGroupName"
189813db4  MOV  X0, X19
189813db8  BL   _setGroupName:                  ; [self _setGroupName:@"UIKBBackdropGroupName"]
...
189813dcc  BL   _captureGroup                   ; [self _captureGroup]
189813ddc  MOV  X2, X21                         ; X21 = 常量字符串 "global"
189813de0  BL   setGroupNamespace:              ; [captureGroup setGroupNamespace:@"global"]
189813e1c  BL   setBackgroundEffects:           ; [self setBackgroundEffects:...]
```

- cfstr 对象在 `0x1ef30ebe8`（isa `0x1eccb24c0`、串 `0x18ae8b9c0`、长度 0x15），串原文 `UIKBBackdropGroupName`。
- 常量 `"global"` 是 QuartzCore `__const` 里的 CFString（结构体在 QuartzCore `0x1ee9a83c0`，串 `0x18427cd8b` 原文 `global` 长 6），经共享 GOT（`.33.dylddata` `0x1e5d31ac8` → `0x1e61fff38`）双重间接引用。
- 同串还被 `-[UIKeyboardMenuView initWithFrame:]`（`0x18a39a004`）与 `+[UISystemInputViewController _iOS_systemInputViewControllerForResponder:...]`（`0x18a3b5b18`）等引用，说明整组系统输入 UI 共用该组名。
- 语义依据（间接）：UIKitCore 存在 `_UIVisualEffectViewBackdropCaptureGroup` 类，方法含 `groupName`/`setGroupName:`（`0x1892d30d0`，内部就是比较并保存 `_groupName` 再调 `updateAllBackdropViews` 链）、`setGroupNamespace:`（`0x189813e8c`）、`addBackdrop:update:`（`0x1892d11f8`）、`removeBackdrop:update:`（`0x18945a6f4`）、`updateAllBackdropViews`（`0x1892d3234`）、`allowInPlaceFiltering`/`setDisableInPlaceFiltering:`、`minimumScale`/`applyScaleHint:`。即 UIKit 的视觉特效共享捕获组机制：同名捕获组跨多个 backdrop 共享一份捕获图像，按 scale 提示缩放，且支持 in-place filtering 开关。

### 3.2 iOS 26 键盘背景走 Swift `_Glass` 材质（Liquid Glass）路径【已确认】

- `-[UIKBBackdropView _applyGlassBackground:]`（UIKitCore `0x18997faa8`）直接调用 `sub_18997F8B4`。
- `sub_18997F8B4`（UIKitCore `0x18997f8b4`）反编译可见：`type metadata accessor for _Glass._GlassVariant`、`_Glass.init(_:smoothness:)`（`_$s5UIKit6_GlassV_10smoothnessA2C01_B7VariantV_12CoreGraphics7CGFloatVtcfC`）、`protocol witness table for _Glass`、最后 `UIView._background.setter`（`_$sSo6UIViewC5UIKitE11_backgroundAbCE8Material_pSgvs`）。即把 `_Glass` 材质赋给视图的 `_background`（`Material` 协议）。另一个变体 `sub_18997FB60`（`0x18997fb60`）同样构造 `_Glass` 并设置 `_background`。
- 键盘侧还有一整套光照特效背景类 `_UIKBLightEffectsBackground`（UIKitCore，类对象 `0x1edba8a78`），方法含 `addLightSourceViews`、`bringupWaveEffectViewForDisplayScale:`（`0x18a50b4b0`）、`animatedTransitionToRenderConfig:`（`0x18a50b38c`）、`backdropGradientMaskView`、`backdropClippingView`、`isUsingAnimatedBackdrop`/`setIsUsingAnimatedBackdrop:`、`removeAnimatedBackdropEffects`（`0x18a50a944`）。即键盘背景由光源视图、渐变遮罩、裁剪视图、动画波浪效果等多层组成。
- 玻璃/材质相关的捕获链路 在 UIKitCore 中还有：`_UIMTCaptureView mt_captureGroupName`（`0x18a2b5ac4`）、UIView 位域里的 `mt_hasCustomizedCaptureGroup`、`mt_backgroundMergeBehavior`（见 UIView 标志位串）、`_UIViewGlass`/`_UIViewGlassGroup`/`_GlassGroupView`/`MaterialBackdropContext` 等 Swift 类。

### 3.3  legacy 键盘 backdrop 设置（模糊半径、色调）仍在二进制中【已确认（存在性）；是否生效未确认】

`-[_UIBackdropViewSettingsLightKeyboard setDefaultValues]`（UIKitCore `0x189da79e4`）反编译（选择器名由桩解析确认）：

```
setRequiresColorStatistics:, setUsesColorTintView:, setUsesGrayscaleTintView:,
setUsesColorBurnTintView:, setUsesDarkeningTintView:
setGrayscaleTintLevel:(1.0)  setGrayscaleTintAlpha:(0.5)  setLightenGrayscaleWithSourceOver:
setColorTint:(_defaultColorTintColorWithOpacity:)  setColorTintAlpha:(1.0)
setColorBurnTintLevel:(0.87) setColorBurnTintAlpha:(1.0)
若 _shouldUseDarkeningTintLayer：setDarkeningTintAlpha:(0.3) setDarkeningTintHue:(0.602777778)
  setDarkeningTintSaturation:(0) setDarkeningTintBrightness:(0.5) setDarkenWithSourceOver:
按 graphicsQuality 分档（100/40 与 10 两组常量，见下）：
  setBackdropVisible:, setUsesBackdropEffectView:,
  setBlurRadius:(常量) setSaturationDeltaFactor:(常量) setFilterMaskAlpha:(1.0) setFilterMaskImage:
```

常量（UIKitCore 数据段，`0x18ae56af8` 起）：quality 100/40 → `saturationDeltaFactor 1.8`、`blurRadius 20.0`；quality 10 → `saturation 1.0`、`blurRadius 0.0`。即 legacy 键盘模糊参数：模糊半径 20pt、饱和度 1.8 倍（高质量档）。

### 3.4 QuartzCore 侧 CABackdropLayer / 捕获机制属性面【已确认（字符串与属性注册）】

QuartzCore 字符串（共享缓存地址）：

- 属性：`allowsBackdropGroups`/`setAllowsBackdropGroups:`、`disablesOccludedBackdropBlurs`（`0x184262a83`）、`rasterizationPrefersWindowServerAwareBackdrops`、`backdropRect`、`reuseBackdrops`（`0x184266b00`）、`trackBackdropReuseFailures`、`backdropNamespace`（`0x184264667`）。
- 调试/环境变量：`CA_BACKDROP_THROTTLE_CONSTANT`（`0x18427bf1d`）、`CA_BACKDROP_SCALE`、`CA_BACKDROP_LUMA_RATE_OVERRIDE`、`CA_DISABLE_BACKDROP_CACHE`、`CA_DUMP_BACKDROPS`、`CA_PRINT_BACKDROPS`、`CA_COLOR_BACKDROPS`。
- 渲染通道/对象名：`capturing-backdrop-below`（`0x184260873`）、`capture-backdrop-mesh-detached-surface`（`0x18427ce2a`）、`capture-backdrop-mesh-filtered-surface`（`0x18427ce72`）、`image-capture-backdrop`（`0x18427cdfe`）、`backdrop-copy`（`0x18426057d`）、`backdrop-state`（`0x184264bb2`）、`ImageCaptureBackdrop`、`BackdropCopy`、`ImageRenderBackdrop`、`RenderImageRenderVibrantBackdrop`、`ImageFilterBackdropTemporarySurface`、`backdropAwareVibrantColorMatrixSourceOver`。
- 报错串：`Unable to render backdrop-aware vibrant color matrix filter while existing memoryless offscreen surface in use`；`The layer is using backgroundFilters which are a legacy API ... Replace with a CABackdropLayer with appropriate filters set.`
- 逐层渲染 signpost 格式串含 `backdrop_group=%{public, name=backdrop_group}s` 字段，即渲染服务器按层上报耗时并标注所属 backdrop group。

### 3.5 小结（题 1）

- 键盘背景在 iOS 26 同时存在两条实现路径：新的 Swift `_Glass` 材质（含光照特效多层结构）与 legacy `_UIBackdropView`+`_UIBackdropViewSettingsLightKeyboard`（半径 20 高斯模糊 + 灰度/色彩灼烧/压暗多层 tint）。两条路径都把键盘加入共享捕获组 `UIKBBackdropGroupName`、命名空间 `global`。【路径存在性已确认；实际机型/场景走哪条未确认——推测为 Glass 为主、legacy 兜底，依据是 `_applyGlassBackground:` 位于 `UIKBBackdropView` 初始化直接调用链，而 LightKeyboard 设置类仍存在】
- vibrancy：QuartzCore 存在 backdrop-aware vibrant color matrix 渲染对象（`RenderImageRenderVibrantBackdrop`），文本/图标在模糊层上的增艳渲染是渲染服务器内置路径。【已确认存在；键盘是否启用未确认】

## 4. 键盘区域拖动触发的手势与模式

### 4.1 已确认的键盘手势识别器族（UIKitCore，类对象地址附后）

- `_UIKBProductivityPanGestureRecognizer`（`0x1ecd13f20`）：光标/文本操作 pan。`touchesMoved:withEvent:`（`0x189700838`）反编译：调 `analyzeTouches:`（transformAnalyzer）、逐触点比对 `beginTouchLocations` 与 `locationInView:`，单触点位移超过 20pt 即 `setTooMuchSingleMovement:1`，按 `shiftTouches` 计数与 `state` 决定是否推进识别状态（`setState:`）。属轻量计算。
- `_UIKBProductivityPinchGestureRecognizer`、`_UIKBProductivityLongPressGestureRecognizer`（`0x1ecd151a0`）：捏合与长按（长按空格进入 trackpad 模式的入口候选）。
- `UIKeyboardFloatingPinchGestureRecognizer`、`UIKeyboardPinchGestureRecognizer`：浮动键盘拖拽/捏合。
- `UIKBResizingKeyplanePanGestureRecognizer`：键盘尺寸调整 pan。
- `_UIKeyboardTextSelectionTouchesObservingGestureRecognizer`、`_UIKeyboardBasedTextSelectionInteraction`（`0x1ecd188f8`）、`_UIKeyboardTextSelectionInteraction`：键盘驱动的文本选择。
- `UITextIndirectKeyboardInteraction`：间接键盘（触控板）交互。
- trackpad 模式方法面：`-[UIKeyboardLayoutStar setTrackpadMode:animated:]`（`0x18a44953c`）、`-[UIKeyboardImpl isTrackpadMode]`（`0x18a525e94`）、`-[UIKeyboardLayoutStar isTrackpadMode]`、`willBeginTrackpadModeForServerSideDictation`/`didEndTrackpadModeForServerSideDictation`、`+[_UICubicPolyTangent keyboardTrackpadCurve]`（`0x18aab3e4c`，trackpad 位移曲线）。字符串 `Trackpad finger down count went from 0 to 1, so recognizing: %@`、`trackpadFingerDownCount changed from %ld to %ld`。
- 字符串 `Spacebar pan`（cfstr 在 `0x1ef2f1828`，串 `0x18aee348c`）存在，作为空格键拖动手势的命名；未找到独立类，推测由 productivity pan/long-press 组合实现【推测，依据：没有独立 SpacebarPan 类而串被常量引用】。

### 4.2 拖动期间应用侧会发生什么【部分已确认、部分推测】

- 已确认（代码存在性）：trackpad 模式下键盘驱动光标移动——`UIKeyboardLayoutStar`/`_UIKeyboardBasedTextSelectionInteraction` 全套方法存在；文本输入 UI（搜索框光标、选区）随之更新是 UIKit 文本输入的标准行为【推测成分：具体在设置搜索页的连锁更新未实测，依据是上述交互类的语义】。
- 已确认（代码存在性）：拖动划过按键时按键高亮/样式更新——TextInputUI `TUIKBKeyView` 有 `updateStyle:`（`0x1907c606c`）、`updateStateFrom:to:`（`0x1907b69c4`）、`prepareUpdatesForStyle:toStyle:startRows:endRows:`、`updateForTransitionProgress:`；按键视图样式更新会标脏对应视图/layer【标准 UIKit 行为，属推测：每次移动是否触发 setNeedsDisplay/布局未逐行核实】。
- 已确认（代码存在性）：`TUIPredictionViewCell _updateForAnimatedBackdropIfNeeded:highlighted:`（TextInputUI `0x1907cb90c`）与 `_updateViewForAnimatedBackdrop:usingAlpha:darkConfiguration:`——候选字条目的「动画背板」会随高亮状态更新，即键盘区域拖动导致候选条背板参数变化【推测：是否每帧触发未确认】。

### 4.3 小结（题 2）

在键盘区域拖动，候选触发链按可能性列出：

1. 普通按键划过：触点移动 → 按键高亮态变化 → 键盘窗口内 layer 提交（每帧）。【机制已确认存在；是否为本场景主因未确认】
2. 长按空格/双指拖动 → trackpad 模式 → 光标/选区持续移动 → 文本输入 UI（设置搜索框）每帧更新 → 应用层树提交（每帧）。【机制已确认存在】
3. 浮动键盘拖移/调整（若键盘处于浮动态）→ 键盘窗口位置/形变逐帧变化。【存在性已确认；本场景是否浮动未确认】
4. 滑动输入（slide typing）路径：未在本次方法面中单独确认到 glide/swipe 识别器类名，记为缺口。

## 5. backboardd／QuartzCore 渲染路径与每帧重复工作

### 5.1 渲染服务器 backdrop 捕获管线【已确认（机制存在）】

- QuartzCore 渲染服务器侧有一个约 14.6KB 的核心捕获/渲染函数 `sub_183F2AE04`（`0x183f2ae04`，3093 行反编译），其日志串原文：
  - `backdrop 0x%lx; update %d; group %p "%s" size %zu; [%d %d; %d x %d]:\n  copying to surface [%d %d; %d x %d] scale %g:`（`0x184295730`）
  - `backdrop 0x%lx rect [%d %d; %d x %d]`（`0x1842957a6`）
  - `backdrop 0x%lx complete`（`0x1842957cc`）
  - 内部还引用 cfstr `ImageCaptureBackdrop`、`CaptureBackdrop`（表面标签）、`backdrop-0x%lx`/`backdrop-0x%lx_%s`（表面命名，`snprintf`），即捕获时把组内容离屏渲染/拷贝进一张以 backdrop 命名的 surface，带缩放。
- 该函数被 `sub_183F2AC08`（`0x183f2ac08`，做 rect/scale 预处理后落入）与 `sub_183F04468`（`0x183f04468`）调用。
- `sub_183F04468`（344 行反编译）是逐帧的 update-layer 渲染循环：按 `a2` 链表逐层处理，层树节点写入 `*(_QWORD *)(v4 + 1392) = a2`，并引用 signpost 格式串 `ID is update layer=%{public,name=layer}s begin=%{public,signpost.description:begin_time}llu`（`0x184289137`）与 `RenderLayer`（`0x184289193`）。即捕获发生在渲染服务器每帧处理「更新层」集合的循环内——backdrop 层或其捕获内容进入当帧更新集时就会走捕获拷贝路径。【已确认：捕获在每帧更新循环内被调起；何种变化会把 backdrop 层放入更新集仍未逐行确认】
- 每帧收集：`CARenderBackdropCollect`（`0x183f5d0b0`）遍历渲染上下文与组链表，按 update seed/帧号（参数 a1）匹配，日志 `collected backdrop group %p buffer %p`（`0x18428c80a`），并对过期组做释放。即每个渲染帧渲染服务器都会收集各捕获组与其缓冲。
- 结合 3.4 的 `CA_BACKDROP_THROTTLE_CONSTANT`、`reuseBackdrops`、`trackBackdropReuseFailures`、`CA_DISABLE_BACKDROP_CACHE` 等字符串，渲染服务器对 backdrop 捕获有缓存复用与节流机制。【已确认机制存在；命中/失效的具体判据（何种类型的内容变化会使捕获失效）未逐行确认——缺口，见 5.4】

### 5.2 拖动键盘时每帧重复的 CPU 侧工作候选【推测为主，逐条标注依据】

候选 A：键盘窗口内容（按键高亮、候选条背板、光照特效层参数）逐帧变化 → 应用进程逐帧提交 layer transaction → 渲染服务器(backboardd)逐帧执行提交处理、层树遍历、`CARenderBackdropCollect`、捕获组失效判定与离屏捕获拷贝。
- 依据：3.1 的捕获/收集机制 + 4.2/4.3 的键盘 UI 更新机制 + UIKit 材质更新链（`_UIVisualEffectViewBackdropCaptureGroup updateAllBackdropViews` 会在 groupName 等参数变化时全量更新 backdrop 视图，已确认逻辑存在）。
- 与现象的对应：设置首页拖动（滚动）没有键盘捕获组参与；键盘区域拖动多了一个必须每帧维护的具名捕获组。

候选 B：trackpad 模式下文本输入 UI 逐帧变化（光标/选区/候选），既更新应用内容，又间接使键盘捕获组所捕获的「键盘下方内容」保持稳定与否成为关键变量；若搜索页内容（列表/光标）位于键盘捕获区内或与其相交，则每帧触发重捕获。
- 依据：捕获语义是「捕获组内容之下的画面」（串 `capturing-backdrop-below`）；捕获 rect 与更新区域的关系在上述日志格式中体现（`update %d`、`rect`、`copying to surface ... scale %g`）。
- 推测成分高：设置搜索页布局中文本框与键盘捕获区的几何关系未实测。

候选 C：CPU 侧离屏/回读路径。`ImageFilterBackdropTemporarySurface`、`capture-backdrop-mesh-detached-surface`、`capture-backdrop-mesh-filtered-surface`、`ImageCaptureBackdrop` 等串显示存在临时 surface 与网格捕获路径；报错串 `Unable to render backdrop-aware vibrant color matrix filter while existing memoryless offscreen surface in use` 显示存在 memoryless offscreen surface 的兼容分支。
- 补充依据（字符串，已确认存在）：QuartzCore 含软件渲染回退路径——`%s compressed texture not supported on this device, falling back to software`、`beginExternalUpdate:usingSoftwareRenderer:`、`software-temp-surface`、`%d by %d image is too large for software renderer, ignoring`。即渲染服务器在设备不支持某些纹理/表面能力时会落到软件渲染。
- 推测：在本移植机上若 GPU 驱动对部分表面/过滤能力不完整，渲染服务器可能走 CPU 侧拷贝或软件过滤，造成「GPU 仅 1 ms、CPU 150～500 ms」的倒挂。键盘 backdrop 捕获区面积大（约半屏），软件路径成本随面积放大，且只有键盘弹出时存在该捕获组——与「设置首页拖动正常」的差异一致。此点无直接证据（未确认真机是否落入软件路径），是解释 GPU/CPU 倒挂的主要候选方向；验证需要渲染服务器在真机的耗时分布与是否命中软件回退（见缺口）。

候选 D：命中测试与事件分发成本。拖动产生的每个触摸事件都要经 backboardd 命中测试（层树遍历）并路由到键盘所在进程。
- 缺口：backboardd 侧未在本题材料内（backboardd 二进制在 t1a 材料中），HitTest 成本无直接依据。正常拖动（设置首页滚动）同样有此路径，因此即便存在也不太可能是键盘区域特异的主因【推测，依据：两条场景共享事件路径，差异只在键盘窗口及其捕获组】。

候选 E：手势识别自身 CPU。productivity pan 识别器逐触点做几何计算（4.1），量级微秒级，可排除为 150ms 级主因【推测，依据：计算量是几次 sqrt/距离比较】。

### 5.3 键盘背板更新的 UIKit 驱动链【已确认（调用关系）】

`-[UIKeyboardSceneDelegate updateLightEffectsBackdropAnimated:]`（`0x18987893c`）反编译：`keyboardWindow` → `rootViewController` → 若是 `UIInputWindowController` 则走 `hosting`，否则 `containerRootController` → 以 `showingKeyboard` 为参调 `updateCombinedBackdropViewAnimated:forKeyboardUp:`。即键盘场景在键盘出现状态变化时统一刷新「组合背板视图」。`_UIKBLightEffectsBackground` 的多层结构（光源、波浪、渐变遮罩）随此更新。【该函数是状态切换时调用，非每帧调用——依据：调用链上无 RunLoop/DisplayLink 字样；未逐行确认是否有逐帧驱动者，缺口】

### 5.4 缺口汇总

1. 捕获失效判据：内容何种变化会使具名捕获组逐帧重捕获，需逐行读 `sub_183F2AE04`（3093 行）与 `CARenderBackdropCollect` 的 update seed 比较逻辑；或核对 `reuseBackdrops`/`trackBackdropReuseFailures` 的注册属性在 render layer 上的消费点。需要更多 QuartzCore 静态分析时间，或真机开 `CA_DUMP_BACKDROPS`/signpost 观测。
2. CABackdropLayer 本体方法表：其方法列表被去重到共享区且格式未破解（见 0 节工具缺口 1），`groupName`/`groupInclusive`/`backdropRect`/`scale` 等属性的精确语义未能从实现确认。
3. backboardd 事件路径：命中测试、事件路由、触摸转发在 backboardd/BackBoardServices/BackBoardHIDEventProcessors 内，本题材料未含；需查 `backboardd` 二进制（t1a 材料）与 `BackBoardHIDEventProcessors` 中键盘窗口/系统手势相关处理器。
4. CPU/GPU 倒挂根因：为何合成工作几乎不占 GPU——需要本移植机 GPU 驱动（AnnibaleGPU）与 QuartzCore 渲染后端（`render-backdrop-layer.cpp` 所属渲染器是 metal/opengl/软件 何者）的对照分析；kernelcache 不在手边，若涉及 IOGPU/AGX 交互需 kext 材料（本题无内核依赖点，但若查 GPU 驱动需 `IOGPU`/`AppleMesa` 类 kext——本机无苹果 kernelcache，已按规则记录）。
5. 滑动输入（slide/glide typing）识别路径未在方法面确认到独立类，需补查 TextInputUI 全部类名（可能有 Swift 实现）。
6. 玻璃材质在 QuartzCore 层树中的具体节点类型（是否落地为 `CABackdropLayer`+私有滤镜链，或新材质 layer 类型）：`MaterialBackdropContext`/`_UIViewGlass` 的 Swift 实现未逐行读。
7. 场景活性：设置搜索页实际使用的是 Glass 还是 legacy 键盘背板、是否浮动键盘，需真机层树 dump（`CA_DUMP_BACKDROPS` 或 layer 调试）确认。

## 6. 结论分类速查

### 已确认（有反编译或数据出处）

1. 键盘背景视图加入捕获组 `UIKBBackdropGroupName`、命名空间 `global`（3.1，UIKitCore `0x189813d14` 反汇编原文）。
2. 键盘背景存在 Swift `_Glass` 材质路径且由 `UIKBBackdropView` 直接调用（3.2，`0x18997faa8`→`0x18997f8b4` 反编译）。
3. legacy 键盘模糊参数：半径 20、饱和度 1.8、多层 tint（3.3，`0x189da79e4` 反编译 + 常量 `0x18ae56af8` 起）。
4. UIKit 共享捕获组机制与 in-place filtering、scale hint、groupNamespace（3.1，`_UIVisualEffectViewBackdropCaptureGroup` 方法面）。
5. 渲染服务器 backdrop 捕获/拷贝/逐帧收集机制（5.1，`0x183f2ae04`/`0x183f5d0b0` 及日志串原文）。
6. QuartzCore backdrop 属性/节流/缓存环境变量与 vibrant color matrix 渲染对象存在（3.4 字符串）。
7. 键盘手势族与 trackpad 模式方法面（4.1，类/方法地址）。
8. `_UIKBLightEffectsBackground` 多层光照特效结构与场景驱动的组合背板刷新链（5.3，`0x18987893c` 反编译）。
9. `TUIPredictionViewCell` 候选条动画背板按高亮更新（4.2，TextInputUI `0x1907cb90c`）。

### 推测（只有间接依据）

1. 拖动键盘 → 按键高亮/候选条/光照参数逐帧变化 → 应用逐帧提交 → backboardd 逐帧提交处理+捕获维护，是 150～500 ms 的主要候选链（5.2 候选 A；依据：机制齐备但无逐帧证据）。
2. trackpad 模式 → 搜索框光标/选区逐帧更新 → 若落在捕获区几何内触发重捕获（5.2 候选 B；依据：捕获语义串与交互类存在）。
3. CPU/GPU 倒挂可能源于移植机 GPU 能力不完整导致的 CPU 拷贝/软件过滤路径（5.2 候选 C；依据：仅 GPU 1 ms 现象 + 临时 surface/兼容分支字符串存在）。
4. `Spacebar pan` 由 productivity pan/long-press 组合实现；未找到独立类（2.1；依据：只有命名字符串、无类）。
5. 命中测试/事件分发缺乏键盘区域特异性，作为主因的可能性低（5.2 候选 D；依据：两场景共享事件路径）。

### 缺口（需要更多材料）

1. 捕获失效精确判据（需逐行读 QuartzCore 大函数或真机 signpost）。
2. CABackdropLayer 去重方法列表的紧凑格式（需破解或查 dyld PrebuiltObjC 装载路径）。
3. backboardd 命中测试/事件路由成本（需 backboardd 与 BackBoard* 库分析）。
4. 渲染后端在移植机上的 CPU/GPU 分工（需真机 signpost/采样与 GPU 驱动对照；涉 kext 时无 kernelcache）。
5. 滑动输入识别路径（需补查 TextInputUI）。
6. Glass 材质的层树落地形态（需读 `_UIViewGlass`/`MaterialBackdropContext` Swift 实现）。
7. 场景实际配置（需真机层树 dump）。

## 7. 统计与材料清单

- 已确认 9 条；推测 5 条；缺口 7 类。
- 打开过的 IDA 输入文件（idalib 会话）：
  - `out/ida/ro-2026-11-30/t4/QuartzCore`（初开，发现指针未解码后关闭）
  - `out/ida/ro-2026-11-30/t4/UIKitCore.flat`
  - `out/ida/ro-2026-11-30/t4/QuartzCore.flat`
  - TextInputUI 未在 IDA 打开（其依据均来自 `textinputui.methods.txt`/字符串侦察，未反编译）
- 中间产物（均在 `out/ida/ro-2026-11-30/t4/`）：`flatten_cache_ptrs.py`、`objc_dump.py`、`objc_methods.py`、`resolve_stubs.py`、`selbase.py`、`QuartzCore.flat`、`TextInputUI.flat`、`UIKitCore.flat`、`quartzcore.methods.txt`、`textinputui.methods.txt`、`uikitcore.methods.txt`、`quartzcore.stubs.txt`、`textinputui.stubs.txt`、`uikitcore.stubs.txt`。
