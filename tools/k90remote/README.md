# K90Remote — K90 远控小窗

一个 macOS SwiftUI 应用，给正在跑 iOS 的 K90 开一面可点击的镜像窗口：画面走 loader 的 fastboot 扫描输出（`oem screenshot` + `get_staged`，与 `tools/k90auto/shotraw.py` 同路径），输入与命令走 `oem sh` 调设备上的 `annsh`／`anntouch`（与 `tools/k90auto/rsh.py` 直连模式同路径，含 `oem log` + `get_staged` 回读输出）。整机一条 USB 通道由应用内一条任务链串行复用，帧率约 0.7 帧/秒，够点按操作，不看动画。

## 1. 构建与启动

```sh
tools/k90remote/build.sh        # swift build -c release，装进 out/K90Remote.app 并同步进 /Applications
open /Applications/K90Remote.app
```

构建末尾用 rsync --delete 把 bundle 同步进 `/Applications/K90Remote.app` 替换旧版，并强制 `lsregister -f` 重新注册——LaunchServices 按注册缓存图标，早期无图标版本留下的空白缓存不刷新不会消失。

SwiftPM 包在 `tools/k90remote/`：`Package.swift` + `Sources/K90Remote/`（`Fastboot.swift` 通道、`Scanout.swift` 解码、`RemoteModel.swift` 模型、`PadView.swift` 触屏、`ContentView.swift` 界面、`K90RemoteApp.swift` 入口）。子进程调用用官方 [swift-subprocess](https://github.com/swiftlang/swift-subprocess)（1.0.3），`FilePath` 来自 apple/swift-system。

fastboot 解析顺序：`FASTBOOT` 环境变量 → `ANDROID_HOME`／`ANDROID_SDK_ROOT` 的 `platform-tools/fastboot` → 登录 shell 的 `command -v fastboot` → homebrew 与常见 SDK 位置。.app 双击启动拿不到终端的 PATH，登录 shell 这一条是兜底主路径。

构建脚本另外两件事：用 `make-icon.swift` 程序化绘制图标并 `iconutil` 打包（仅脚本比 icns 新时重生成）；把二进制拷进 bundle 后重新 ad-hoc 签名。重签名必须存在——swift 链接器产的 ad-hoc 签名声明了密封资源段但实际没写，二进制原样能用，一旦放进 bundle 被识别为应用就会因页校验失败被 SIGKILL（崩溃报告 `SIGKILL (Code Signature Invalid)`、`CODESIGNING / Invalid Page`）；`codesign --force --sign -` 重签后该资源规则消失。

## 2. 窗口与操作

窗口内容区就是画面本身，尺寸由 `WindowAspect`（`NSWindowDelegate`）实时校正：缩放动作在 `windowWillResize` 里被吸附到手机比例，度量基准是 SwiftUI 布局区（内容区减去工具栏重叠的 38 pt）——直接用 `NSWindow.contentAspectRatio` 锁的是含工具栏的整个内容区，布局区实际比例会偏，两侧黑边就是这么来的。窗口比例跟随设备方向（检测原理见第 5 节），翻转时画面旋转与窗口变形在同一个 60 fps 时钟下锁步推进：角度做 cubic 缓动，宽高比按对数插值（中点恰好过正方形），旋转中段画面按 cover 放大裁边而不是留出黑三角，0.42 秒完成，观感与 iPhone 本机旋转一致。翻转时窗口面积不变、宽度不超出屏幕。应用失焦或窗口被完全遮挡时轮询间隔放大 6 倍（下限 9 秒），回到前台恢复——后台不看画面时不白耗 USB 与电量。控件全在原生工具栏里，窗口窄（手机比例）所以只有高频直放按钮，其余收进菜单：

- 直放：解锁上滑、回桌面（`button home`）。
- 「手势」菜单：多任务（上滑停住）、通知中心、控制中心（取值与 `cycle.py` 巡屏一致）。
- 「设备」菜单：`com.annibale.unlock` 通知解锁、锁屏、音量±、存截图（PNG 保存面板）、截一帧。
- 终端按钮打开命令台弹窗：输一条 annsh 命令（≤119 字节单行，如 `ls /private/var/mobile`、`/annibale/bin/trollstorehelper list`）回车或点执行，输出从 loader 日志回读进深色回滚框，最长等 45 s；弹窗里还有自动刷新开关、间隔步进和单行状态。弹窗全部固定尺寸，输出到达不会推挤布局。
- 末尾圆点是健康指示：绿 = 最近操作成功，红 = 上一次出错（悬停看状态文本）；旁边的 spinner 常驻占位，忙时才显形，不会顶动其它图标。

画面区：单击 = `tap`，拖动 = `swipe`（用时取实际按住时长，位移超过 12 pt 才判定为拖，避免点击手抖变成零长 swipe），原地按住 0.55 s 以上 = `hold`；按住期间自动刷新暂停，抬起恢复。坐标按屏幕比例换算，窗口缩放不影响落点；没有键盘文字输入通道（anntouch 不支持）。

## 3. 自检

`K90_SNAPSHOT=/path.png` 环境变量让应用在启动数秒后把自己所有窗口（主窗口 + 命令台弹窗）用 ScreenCaptureKit 各存一张 PNG（抓自己的窗口不需要录屏权限），保存前会先发解锁通知点亮设备屏幕——用来无人值守核对界面，例如：

```sh
K90_SNAPSHOT=/tmp/k90ui.png timeout 14 out/K90Remote.app/Contents/MacOS/K90Remote
```

## 4. 限制

- 只读扫描输出，熄屏时画面停在最后合成的一帧；设备退回 loader 后截图会失败并在状态栏报错。
- 命令轮询期间自动刷新让路（同一任务链）；需要多行脚本或超 119 字节的命令继续用 `tools/k90auto/rsh.py -`（inbox 通道）。
- stderr 打每帧尺寸与报错（终端里启动可见）。

## 5. 横竖屏

扫描输出缓冲永远保持面板原生竖屏几何（1156×2510），横屏应用的内容由合成器旋转 90° 排进竖屏缓冲，`getvar screen` 与帧尺寸都不变，几何检测不可用（已实测证伪）。真正的方向信号来自 SpringBoard：设备上的 `orientprobe` 调用 SpringBoardServices 私有框架的 `SBGetInterfaceOrientation`（MIG 例程，需要 `com.apple.springboard.services` 服务端口，反编译确认签名），返回 1 竖屏 / 3 landscapeRight / 4 landscapeLeft。应用每三帧查询一次，按结果自动翻转窗口比例、旋转画面校正方向并换算触摸坐标；landscapeLeft 是镜像旋转，两个方向都支持。

orientprobe 由应用自愈部署：build.sh 把它编进 bundle 的 Resources，探测失败（典型场景是设备重刷重启清空了 /private/var/tmp，而 Mac 上的应用实例一直在跑）时应用自动把它打成 ustar 归档经内核 inbox 推送、untar 恢复 755 权限并验证，60 秒节流。无 probe 时它不执行任何重试循环之外的逻辑；设备上它只是一个 50 KB 静态文件，不常驻、零开销，不投屏时没有任何成本。手工部署（应用外的场景）：

```sh
xcrun clang -arch arm64 -isysroot $(xcrun --sdk iphoneos --show-sdk-path) \
    -miphoneos-version-min=15.0 -O2 orientprobe.c -o orientprobe
mkdir -p /tmp/orientpush && cp orientprobe /tmp/orientpush/
python3 tools/k90auto/push-tree.py - /tmp/orientpush /private/var/tmp/orientpush
```

源码在 `orientprobe.c`，触摸坐标总是面板原生竖屏空间（实测 anntouch 输入与界面方向无关）。探测节奏为每三帧一次，前台进横屏应用有几秒感知延迟属正常；自动部署失败时静默退回不旋转，工具栏的旋转按钮仍可手动切换。

