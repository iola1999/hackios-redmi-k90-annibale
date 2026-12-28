# K90Remote — K90 远控小窗

一个 macOS SwiftUI 应用，给正在跑 iOS 的 K90 开一面可点击的镜像窗口，支持 `Fastboot` 与 `原生 USB (usbmux)` 自动双通道切换：Fastboot 模式下画面走 loader 的扫描输出（`oem screenshot` + `get_staged`）、输入与命令走 `oem sh` 调设备上的 `annsh`／`anntouch`；启用原生 USB 模式（`annibale_usb=1`）时自动经 macOS `/var/run/usbmuxd` 连接设备侧按需守护进程 `annibale-remoted`（`K90M` v1 协议），支持 `zlib` 压缩截屏、命令执行、文件传输与一键退回引导器，无需额外安装 `iproxy`。整机一条 USB 通道由应用内一条任务链串行复用，够点按操作，不看动画。

## 1. 构建与启动

前提：macOS 15 及以上，装有完整 Xcode（含 Swift 6 工具链与 iPhoneOS SDK）和 fastboot。`build.sh` 用 `xcrun --sdk iphoneos` 编译设备端的 `orientprobe`，只装 Command Line Tools 时这一步会失败。

```sh
tools/k90remote/build.sh        # swift build -c release，装进 out/K90Remote.app 并同步进 /Applications
open /Applications/K90Remote.app
```

构建末尾用 rsync --delete 把 bundle 同步进 `/Applications/K90Remote.app` 替换旧版，并强制 `lsregister -f` 重新注册——LaunchServices 按注册缓存图标，早期无图标版本留下的空白缓存不刷新不会消失。只确认能否编译、不替换已安装的应用时，在 `tools/k90remote/` 下执行 `swift build -c release`，产物留在 `.build/release/`。

SwiftPM 包在 `tools/k90remote/`：`Package.swift` + `Sources/K90Remote/`（`Transport.swift` 通道抽象、`Fastboot.swift` Fastboot 通道、`Usbmux.swift` 原生 USB `usbmux` 通道、`Scanout.swift` 解码、`RemoteModel.swift` 模型、`PadView.swift` 触屏、`WindowAspect.swift` 窗口比例、`ContentView.swift` 界面、`K90RemoteApp.swift` 入口）及 `Tests/K90RemoteTests/`。子进程调用用官方 [swift-subprocess](https://github.com/swiftlang/swift-subprocess)（1.0.3），`FilePath` 来自 macOS SDK 的 System 框架。

fastboot 解析顺序：`FASTBOOT` 环境变量 → `ANDROID_HOME`／`ANDROID_SDK_ROOT` 的 `platform-tools/fastboot` → 登录 shell 的 `command -v fastboot`（5 秒超时）→ homebrew 与 Android Studio 默认 SDK 位置。双击启动的 .app 拿不到终端的 PATH，通常靠登录 shell 这一步找到 fastboot。

构建脚本另做两件事：

- 用 `make-icon.swift` 程序化绘制图标并 `iconutil` 打包，仅脚本比 icns 新时重生成。
- 把二进制拷进 bundle 后重新 ad-hoc 签名。swift 链接器产的 ad-hoc 签名声明了密封资源段但实际没写，二进制原样能用，一旦放进 bundle 被识别为应用就会因页校验失败被 SIGKILL（崩溃报告 `SIGKILL (Code Signature Invalid)`、`CODESIGNING / Invalid Page`）。`codesign --force --sign -` 重签后该资源规则消失。

## 2. 窗口与操作

窗口内容区就是画面本身，尺寸由 `WindowAspect`（`NSWindowDelegate`）实时校正：缩放动作在 `windowWillResize` 里被吸附到手机比例，度量基准是 SwiftUI 布局区（内容区减去工具栏重叠的 38 pt）。直接用 `NSWindow.contentAspectRatio` 锁的是含工具栏的整个内容区，布局区实际比例会偏，两侧会出现黑边。

窗口比例跟随设备方向（检测原理见第 6 节）。翻转时画面旋转与窗口变形在同一个 60 fps 时钟下同步推进：角度做 cubic 缓动，宽高比按对数插值（中点恰好过正方形），旋转中段画面按 cover 放大裁边，0.42 秒完成。翻转时窗口面积不变、宽度不超出屏幕。

应用只有一个窗口，关闭窗口即退出；退出时任务链停止并立即关闭 `usbmux` 连接，仍在运行的 fastboot 子进程收到 SIGTERM。应用失焦或窗口被完全遮挡时，Fastboot 模式将轮询间隔放大 6 倍（下限 9 秒），原生 USB 模式直接暂停自动轮询并主动断开空闲连接（暂停刷新或自动停止时同样立即断连），配合设备侧 `annibale-remoted` 2 秒空闲退出机制实现零额外待机功耗，回到前台即自动恢复。

控件全在原生工具栏里。窗口窄（手机比例），只有高频操作直放按钮，其余收进菜单：

- 左侧直放：解锁上滑、回桌面（`button home`）、横竖屏切换（手动翻转画面，下一次方向探测的结果会覆盖它）。
- 「手势」菜单：多任务（上滑停住）、通知中心、控制中心（取值与 `cycle.py` 巡屏一致）。
- 「设备」菜单：`com.annibale.unlock` 通知解锁、锁屏、音量±、存截图（PNG 保存面板）、截一帧、返回引导器 (Fastboot)（在原生 USB 模式下向设备发送 `RETURN_LOADER` 写入 `ANNFAST1` 并重启回 `xnuloader` Fastboot 空闲态，不清除用户的 `annibale_usb=1` 偏好）。
- 暂停／恢复按钮：暂停自动刷新，状态存进 `UserDefaults`，下次启动保持。自动刷新自行停止后（第 4 节）也用它恢复。暂停或停止期间画面顶部显示原因，手动操作仍可使用。
- 终端按钮打开命令台弹窗：输一条 annsh 命令（≤119 字节单行，如 `ls /private/var/mobile`、`/annibale/bin/trollstorehelper list`）回车或点执行，输出从 loader 日志回读进深色回滚框，末行是 `exit 状态 耗时`。最长等 45 s，超时则列出已收到的输出并注明命令没有结束或没有开始。弹窗里还有刷新间隔步进和单行状态，全部固定尺寸，输出到达不会推挤布局。
- 末尾圆点是健康指示：绿 = 正常，红 = 最近一次截图或命令出错，黄 = 只有方向探测出错。悬停显示当前状态，以及截图、命令、方向探测三类错误各自的最新一条。旁边的 spinner 常驻占位，忙时才显形，不会顶动其它图标。

画面区：单击 = `tap`，拖动 = `swipe`（用时取实际按住时长，位移超过 12 pt 才判定为拖，避免点击手抖变成零长 swipe），原地按住 0.55 s 以上 = `hold`；按住期间自动刷新暂停，抬起恢复。坐标按屏幕比例换算，窗口缩放不影响落点；没有键盘文字输入通道（anntouch 不支持）。

## 3. 自检

下列任一请求存在时，应用在启动数秒后把自己所有窗口（主窗口 + 命令台弹窗）用 ScreenCaptureKit 各存一张 PNG（抓自己的窗口不需要录屏权限），保存前先发解锁通知点亮设备屏幕，用来无人值守核对界面。自检会访问设备，先退出正在运行的 K90Remote，避免两个实例同时发命令。

- `K90_SNAPSHOT=/path.png` 环境变量，直接运行 bundle 里的二进制时用。
- 把目标路径写进 `/tmp/k90remote-snapshot`，经 `open` 启动时用（`open` 不传环境变量）。应用启动时读取并删除该文件。
- 截图请求存在时若同时有 `/tmp/k90remote-rotate`，应用以横屏呈现，用来核对横屏界面；该文件同样读取后删除。

例如在终端里运行，stderr 出现 `snapshot →` 行后关闭窗口退出：

```sh
K90_SNAPSHOT=/tmp/k90ui.png out/K90Remote.app/Contents/MacOS/K90Remote
```

## 4. 设备占用与自动停止

应用与 `tools/k90auto` 的脚本共用一条 USB 通道和 annsh 的同一个命令槽。

- 每次访问设备前先做两项检查，任一不满足就跳过这一轮；手动操作则在状态里提示未发送：
  - 没有需要独占设备的 `tools/k90auto` 脚本在运行：`cycle.py`、`run-auto.py`、`recover-loader.py`、`reboot-lk.py`、`rsh.py`、`push-tree.py`、`devpush.py`、`fetch.py`，按 Python 命令行用 `pgrep -f` 匹配。脚本运行期间应用不发任何设备命令，脚本结束后恢复。
  - `fastboot devices` 列出了 `xnuloader`。对未枚举的序列号发 `-s xnuloader` 会一直等待设备，并可能阻塞其他 fastboot 客户端，见[引导目标切换 SOP §4](../../docs/plan/device-boot-target-sop.md#4-常见问题与注意事项均为实测)。
- annsh 只有一个命令槽：loader 每收到一条 `oem sh` 就覆盖槽里的命令并递增序号，annsh 空闲时每 250 ms 查看一次，执行命令期间不查看，取到时只执行最新序号。上一条还没被取走时发出的下一条会把它顶掉。
- 应用据此给 `oem sh` 排队：手势发出后按「手势自身时长 + 450 ms」估算 annsh 处理完的时间，下一条 `oem sh`（手势、方向探测或命令台命令）等到这个时间之后才发；回读输出的命令等到 annsh 打出结束记录。连续快速点按时，相邻两次点按至少相隔约 0.5 s。
- 自动刷新在下列情况自行停止，画面顶部显示原因，直到点工具栏的恢复按钮：
  - 设备回到 loader、没有内核在跑。没有内核时 loader 仍能截图（面板保留最后一帧），应用每三帧查一次 `getvar result`，结果不以 `running` 开头即停止；`oem sh` 或 `oem push` 收到 `no kernel is running`／`no kernel with an inbox is running` 时同样停止。
  - 连续 3 次截图失败。
- 停止轮询的原因之一是 loader 的主机静默计时：每条主机命令都会重置它，启动回退模式下主机 120 秒没有命令 loader 才会自动重启，持续轮询会让这次重启一直不发生。

## 5. 限制

- 只读扫描输出，熄屏时画面停在最后合成的一帧。设备退回 loader 后截图仍会成功，画面停在最后一帧，内核是否在跑由第 4 节的检查判断。
- 命令轮询期间自动刷新让路（同一任务链）。需要多行脚本或超 119 字节的命令改用 `tools/k90auto/rsh.py -`（inbox 通道）；它和其他 `tools/k90auto` 设备脚本都需要独占设备，运行期间应用自动跳过设备操作（第 4 节）。不在检测名单里的 fastboot 命令同样需要独占设备，使用前先暂停自动刷新，并且不在窗口里操作。
- stderr 打每帧尺寸与报错（终端里启动可见）。

## 6. 横竖屏

扫描输出缓冲永远保持面板原生竖屏几何（1156×2510），横屏应用的内容由合成器旋转 90° 排进竖屏缓冲，`getvar screen` 与帧尺寸都不变，几何检测不可用（已实测证伪）。真正的方向信号来自 SpringBoard：设备上的 `orientprobe` 调用 SpringBoardServices 私有框架的 `SBGetInterfaceOrientation`（MIG 例程，需要 `com.apple.springboard.services` 服务端口，反编译确认签名），返回 1 竖屏 / 3 landscapeRight / 4 landscapeLeft。应用每三帧查询一次，按结果自动翻转窗口比例、旋转画面校正方向并换算触摸坐标；landscapeLeft 是镜像旋转，两个方向都支持。

orientprobe 由应用自行部署，build.sh 把它编进 bundle 的 Resources。

- annsh 执行 orientprobe 返回 127（文件不存在）时才部署。典型场景是设备重刷重启清空了 /private/var/tmp，而 Mac 上的应用实例一直在跑。
- 部署经内核 inbox 推送文件，先 `mkdir -p /private/var/tmp/orientpush`，再用 `pull` 写到原路径（`pull` 写出的文件权限为 755），然后重新查询。每一步都检查退出状态。
- 查询没有应答、loader 报告没有内核、或 orientprobe 运行了但没给出方向（例如 SpringBoard 未就绪时的 `lookup failed`）时不重新部署，60 秒后再试。期间画面保持当前方向，健康圆点变黄，工具栏的旋转按钮仍可手动切换。
- 设备上它只是一个约 50 KB 的文件，不常驻。

手工部署（应用外的场景，`push-tree.py` 同样需要独占设备）：

```sh
xcrun clang -arch arm64 -isysroot $(xcrun --sdk iphoneos --show-sdk-path) \
    -miphoneos-version-min=15.0 -O2 orientprobe.c -o orientprobe
mkdir -p /tmp/orientpush && cp orientprobe /tmp/orientpush/
python3 tools/k90auto/push-tree.py - /tmp/orientpush /private/var/tmp/orientpush
```

源码在 `orientprobe.c`，触摸坐标总是面板原生竖屏空间（实测 anntouch 输入与界面方向无关）。探测节奏为每三帧一次，前台进横屏应用有几秒感知延迟属正常。
