/*
 * The window is the phone screen, edge to edge: the window's content aspect
 * ratio is locked to the scanout (1156×2510) so resizing scales proportionally
 * and letterboxing never appears. Controls live in the native toolbar —
 * gestures and device menus on the leading side, the pause button, the console
 * popover and the status dot on the trailing side. The console is a fixed-size
 * dark panel, so command output and status text never resize the layout.
 */
import ScreenCaptureKit
import SwiftUI

struct ContentView: View {
    @StateObject private var model = RemoteModel()
    @State private var consoleShown = false
    @State private var confirmReturnLoader = false
    @State private var aspect = WindowAspect()

    private func toolButton(_ icon: String, _ help: String, action: @escaping @MainActor () -> Void) -> some View {
        Button(action: action) { Image(systemName: icon) }
            .help(help)
    }

    var body: some View {
        ScreenView(image: model.frame,
                   rotated: model.rotated,
                   mirrored: model.mirrored,
                   angle: model.rotationAngle,
                   onTap: model.tap,
                   onSwipe: model.swipe,
                   onHold: model.hold,
                   onInteract: { down in down ? model.beginInteraction() : model.endInteraction() },
                   onWindow: configureWindow)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .toolbar {
                // The window is narrow by design (phone aspect), so only the
                // most frequent actions get direct toolbar buttons; everything
                // else sits in the two menus, which never overflow.
                ToolbarItemGroup(placement: .navigation) {
                    toolButton("lock.open", "解锁上滑", action: model.swipeUp)
                    toolButton("house", "回桌面") { model.button("home") }
                    // Landscape apps arrive rotated inside the always-portrait
                    // scanout. orientprobe flips the presentation every third
                    // frame; this flips it by hand until the next probe answers.
                    toolButton(model.rotated ? "rectangle.landscape.rotate" : "rectangle.portrait.rotate",
                               model.rotated ? "转回竖屏" : "转为横屏") { model.rotateTo(rotated: !model.rotated, mirrored: false) }
                    Menu {
                        Button("多任务", action: model.appSwitcher)
                        Button("通知中心", action: model.notifications)
                        Button("控制中心", action: model.controlCenter)
                    } label: {
                        Image(systemName: "square.stack")
                    }
                    .help("手势")
                    Menu {
                        Button("解锁通知", action: model.unlockNotify)
                        Button("锁屏") { model.button("lock") }
                        Button("音量−") { model.button("voldown") }
                        Button("音量+") { model.button("volup") }
                        Divider()
                        Button("存截图", action: model.saveShot)
                        Button("截一帧", action: model.requestFrame)
                        if model.activeTransport == .usbmux {
                            Divider()
                            Button("返回引导器 (Fastboot)") { confirmReturnLoader = true }
                        }
                    } label: {
                        Image(systemName: "ellipsis.circle")
                    }
                    .help("设备")
                    .confirmationDialog("返回引导器 (Fastboot)",
                                        isPresented: $confirmReturnLoader,
                                        titleVisibility: .visible) {
                        Button("立即重启到 Fastboot", role: .destructive) { model.returnToLoader() }
                        Button("取消", role: .cancel) {}
                    } message: {
                        Text("设备将单次重启进入 xnuloader Fastboot，不会更改持久化原生 USB 设置。")
                    }
                }
                ToolbarItemGroup(placement: .primaryAction) {
                    ProgressView().controlSize(.small).opacity(model.busy ? 1 : 0)
                    toolButton(model.pauseNote == nil ? "pause.circle" : "play.circle",
                               model.pauseNote == nil ? "暂停自动刷新" : "恢复自动刷新",
                               action: model.togglePause)
                    Button { consoleShown.toggle() } label: { Image(systemName: "terminal") }
                        .help("命令台")
                        .popover(isPresented: $consoleShown, arrowEdge: .bottom) {
                            ConsoleView(model: model)
                        }
                    Circle()
                        .fill(model.shotError != nil || model.commandError != nil ? Color.red
                              : model.probeError != nil ? Color.yellow : Color.green)
                        .frame(width: 9, height: 9)
                        .help(model.statusDetail)
                }
            }
            .overlay(alignment: .top) {
                if let note = model.pauseNote {
                    Text(note)
                        .font(.caption)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 4)
                        .background(.regularMaterial, in: Capsule())
                        .padding(.top, 8)
                        .allowsHitTesting(false)
                }
            }
            .onAppear { model.start() }
            .onAppear { snapshotIfAsked() }
            .onChange(of: model.animatedRatio) { _, new in aspect.ratio = new }
    }

    /// Pin the window to the scanout aspect so every resize is proportional.
    /// Frame restoration is off: past sessions remember whatever cramped
    /// geometry they had, while the aspect lock only governs live resizes.
    /// The window comes from PadView, not NSApp.windows.first: a closed window
    /// stays first in that list, and a window opened after it never got the
    /// lock, so orientation flips resized the hidden one.
    private func configureWindow(_ window: NSWindow) {
        Task { @MainActor in
            window.isRestorable = false
            window.titleVisibility = .hidden
            aspect.attach(window)
            watchBackgrounding(window)
        }
    }

    /// Polling slows when the user cannot see the frames anyway: the app is
    /// inactive or another window fully covers this one.
    private func watchBackgrounding(_ window: NSWindow) {
        let center = NotificationCenter.default
        let update: @MainActor @Sendable () -> Void = { [weak window] in
            guard let window else { return }
            self.model.backgrounded = !(NSApp.isActive && window.occlusionState.contains(.visible))
        }
        for name in [NSApplication.didResignActiveNotification, NSApplication.didBecomeActiveNotification] {
            center.addObserver(forName: name, object: nil, queue: .main) { _ in
                Task { @MainActor in update() }
            }
        }
        center.addObserver(forName: NSWindow.didChangeOcclusionStateNotification, object: window, queue: .main) { _ in
            Task { @MainActor in update() }
        }
        Task { @MainActor in update() }
    }

    /// Debug/verification hook: K90_SNAPSHOT=/path.png captures the app's own
    /// window there once, a few seconds in. ScreenCaptureKit needs no TCC grant
    /// for one's own windows, and unlike cacheDisplay it includes the window
    /// background and layer-hosted text.
    private func snapshotIfAsked() {
        // Trigger: K90_SNAPSHOT env, or a path written to /tmp/k90remote-snapshot —
        // the file form also works when the app is started via `open`, which
        // strips environment variables.
        var path = ProcessInfo.processInfo.environment["K90_SNAPSHOT"]
        if path == nil, let req = try? String(contentsOfFile: "/tmp/k90remote-snapshot", encoding: .utf8) {
            path = req.trimmingCharacters(in: .whitespacesAndNewlines)
            try? FileManager.default.removeItem(atPath: "/tmp/k90remote-snapshot")
        }
        guard let path, !path.isEmpty else { return }
        // /tmp/k90remote-rotate existing alongside the snapshot request turns
        // rotated presentation on — the verification path for landscape.
        if FileManager.default.fileExists(atPath: "/tmp/k90remote-rotate") {
            try? FileManager.default.removeItem(atPath: "/tmp/k90remote-rotate")
            model.rotated = true
        }
        Task {
            guard let window = NSApp.windows.first else { return }
            var size = window.frame.size
            size.height = min(size.height, 860)
            window.setContentSize(size)
            aspect.fit(window)
            // The verification is worthless if the phone is asleep and the frame
            // is black — wake and unlock it first, then let frames refresh.
            model.unlockNotify()
            try? await Task.sleep(for: .seconds(6))
            if let cv = window.contentView {
                func probe(_ v: NSView, _ depth: Int = 0) {
                    fputs("k90remote: probe d\(depth) \(type(of: v)) frame=\(v.frame) bounds=\(v.bounds)\n", stderr)
                    if depth < 4 { for sub in v.subviews { probe(sub, depth + 1) } }
                }
                probe(cv)
                fputs("k90remote: probe content=\(window.contentRect(forFrameRect: window.frame).size) layout=\(window.contentLayoutRect.size)\n", stderr)
            }
            do {
                let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
                let mine = content.windows.filter { $0.owningApplication?.processID == ProcessInfo.processInfo.processIdentifier }
                for (i, scWindow) in mine.enumerated() {
                    let filter = SCContentFilter(desktopIndependentWindow: scWindow)
                    let config = SCStreamConfiguration()
                    config.captureResolution = .best
                    config.width = Int(scWindow.frame.width * 2)
                    config.height = Int(scWindow.frame.height * 2)
                    config.showsCursor = false
                    let cg = try await SCScreenshotManager.captureImage(contentFilter: filter, configuration: config)
                    let rep = NSBitmapImageRep(cgImage: cg)
                    if let png = rep.representation(using: .png, properties: [:]) {
                        let out = i == 0 ? path : path.replacingOccurrences(of: ".png", with: "-\(i).png")
                        try? png.write(to: URL(fileURLWithPath: out))
                        fputs("k90remote: snapshot → \(out) \(cg.width)×\(cg.height)\n", stderr)
                    }
                }
            } catch {
                fputs("k90remote: snapshot failed: \(error)\n", stderr)
            }
        }
    }
}

/// The popover console: annsh input, a dark scrollback, the refresh interval
/// and the status line. Everything has a fixed frame, so arriving output scrolls
/// inside its box instead of pushing siblings around.
struct ConsoleView: View {
    @ObservedObject var model: RemoteModel

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                TextField("annsh 命令", text: $model.commandText,
                          prompt: Text("ls /private/var/mobile"))
                    .textFieldStyle(.roundedBorder)
                    .font(.system(.body, design: .monospaced))
                    .onSubmit { model.runCommand() }
                Button("执行") { model.runCommand() }
                    .controlSize(.small)
            }

            ScrollViewReader { proxy in
                ScrollView {
                    Text(model.outputText.isEmpty ? "命令输出会显示在这里" : model.outputText)
                        .font(.system(.caption, design: .monospaced))
                        .foregroundStyle(Color(white: 0.85))
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .textSelection(.enabled)
                        .padding(8)
                        .id("tail")
                }
                .frame(height: 200)
                .background(Color(white: 0.12), in: RoundedRectangle(cornerRadius: 8))
                .onChange(of: model.outputText) {
                    withAnimation(.none) { proxy.scrollTo("tail", anchor: .bottom) }
                }
            }

            HStack {
                Spacer()
                Stepper(value: $model.interval, in: 0.5...10, step: 0.5) {
                    Text("间隔 \(model.interval, specifier: "%.1f") s").font(.callout)
                }
                .controlSize(.small)
            }

            Text(model.status)
                .font(.caption)
                .foregroundStyle(.secondary)
                .lineLimit(1)
                .truncationMode(.middle)
                .frame(height: 14)
                .frame(maxWidth: .infinity, alignment: .leading)
                .help(model.status)
        }
        .padding(12)
        .frame(width: 320)
    }
}
