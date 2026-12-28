/*
 * The window's model. Every device operation — a scanout capture, a gesture,
 * a shell command — is funneled through one chained task so the fastboot USB
 * channel is never touched by two calls at once. Frame polling drops new
 * requests while one is in flight or a finger is down. Each operation first
 * checks that no exclusive tools/k90auto script runs and that xnuloader is
 * enumerated, and skips itself otherwise. Automatic refresh stops by itself
 * when the loader runs no kernel or captures keep failing, until the user
 * resumes it.
 */
import AppKit
import SwiftUI

@MainActor
final class RemoteModel: ObservableObject {
    @Published var frame: CGImage?
    @Published var frameAspect = 1156.0 / 2510.0
    /// The scanout buffer never leaves portrait: landscape apps are composited
    /// rotated into it. The true interface orientation comes from orientprobe
    /// on the device (SpringBoardServices MIG), polled every few frames — the
    /// window flips aspect and PadView draws the frame turned to match. The
    /// toolbar toggle still flips by hand but the next probe wins.
    @Published var rotated = false
    /// landscapeLeft content rotates the other way than landscapeRight.
    @Published var mirrored = false
    /// Animated presentation state, both driven by one clock: the picture
    /// sweeps through rotationAngle while the window morphs through
    /// animatedRatio, so the two never drift apart mid-turn.
    @Published var rotationAngle: Double = 0
    @Published var animatedRatio = 1156.0 / 2510.0
    @Published var status = "starting" { didSet { fputs("k90remote: \(status)\n", stderr) } }
    /// The user's pause switch, kept across launches.
    @Published var autoRefresh = UserDefaults.standard.object(forKey: "autoRefresh") as? Bool ?? true {
        didSet {
            UserDefaults.standard.set(autoRefresh, forKey: "autoRefresh")
            if !autoRefresh { Task { await self.mux.closeIdle() } }
            refreshTimer()
        }
    }
    /// Why automatic refresh stopped by itself; it stays off until resume().
    @Published var halted: String? {
        didSet {
            if halted != nil { Task { await self.mux.closeIdle() } }
            refreshTimer()
        }
    }
    @Published var interval = 1.5 { didSet { refreshTimer() } }
    /// The app is inactive or its window is occluded: polling slows to a
    /// fraction on Fastboot, and pauses completely on Native USB so K90 sleeps
    /// with zero background wakeups.
    @Published var backgrounded = false {
        didSet {
            if backgrounded {
                Task { await self.mux.closeIdle() }
                refreshTimer()
            } else {
                refreshTimer()
                if oldValue && autoRefresh && halted == nil && !stopped {
                    requestFrame()
                }
            }
        }
    }
    @Published var activeTransport: TransportKind? {
        didSet {
            if oldValue != activeTransport { refreshTimer() }
        }
    }
    @Published var busy = false
    /// Kept apart so a good frame does not hide a failed gesture or probe.
    @Published var shotError: String?
    @Published var commandError: String?
    @Published var probeError: String?
    @Published var commandText = ""
    @Published var outputText = ""

    private let fb = Fastboot()
    private let mux = UsbmuxTransport()
    private var timer: Timer?
    private var rotAnim: (from: Double, to: Double, rFrom: Double, rTo: Double, start: Date)?
    private var rotTimer: Timer?
    private var framesSinceProbe = 99
    private var shotFailures = 0
    private var shotInFlight = false
    private var interacting = false
    private var stopped = false
    private var tail: Task<Void, Never>?

    /// annsh reads one mailbox and runs only its newest seq; it looks every
    /// 250 ms when idle and not at all while a command runs. An `oem sh` sent
    /// before the previous line was picked up replaces it, so the next line
    /// waits until the previous one should be done.
    private var mailboxFreeAt = ContinuousClock.now
    /// Added to a gesture's own time: annsh's 250 ms idle poll, anntouch's own
    /// 16 + 50 ms of pauses, and an allowance for spawn and exit.
    private static let mailboxSlackMs = 450

    private static let probeDir = "/private/var/tmp/orientpush"
    private static let probePath = probeDir + "/orientprobe"
    /// A failed probe waits this long before the next attempt.
    private var probeRetryAt = ContinuousClock.now

    /// Serial op chain: each task awaits the previous one, so shots, sends and
    /// command polls never share the loader at once.
    private func enqueue(_ op: @escaping @MainActor () async -> Void) {
        let prev = tail
        tail = Task { @MainActor in
            _ = await prev?.value
            guard !self.stopped else { return }
            await op()
        }
    }

    func start() {
        fputs("k90remote: start, fastboot=\(fb.binaryPath)\n", stderr)
        NotificationCenter.default.addObserver(forName: NSApplication.willTerminateNotification,
                                               object: nil, queue: .main) { [weak self] _ in
            MainActor.assumeIsolated { self?.shutdown() }
        }
        refreshTimer()
        requestFrame()
    }

    /// App exit (closing the single window quits): the chain stops and the
    /// fastboot children it started are terminated.
    private func shutdown() {
        stopped = true
        timer?.invalidate()
        tail?.cancel()
        Task { await mux.closeIdle() }
        Fastboot.terminateChildren()
    }

    func refreshTimer() {
        timer?.invalidate()
        timer = nil
        guard autoRefresh, halted == nil, !stopped else { return }
        if backgrounded && activeTransport == .usbmux { return }
        let effective = backgrounded ? max(interval * 6, 9) : interval
        timer = Timer.scheduledTimer(withTimeInterval: effective, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.requestFrame() }
        }
    }

    private func closeMuxIfIdle() async {
        if !autoRefresh || halted != nil || backgrounded {
            await mux.closeIdle()
        }
    }

    /// The toolbar's pause button. Resuming also clears a halt.
    func togglePause() {
        if autoRefresh && halted == nil {
            autoRefresh = false
            status = "自动刷新已暂停"
        } else {
            shotFailures = 0
            halted = nil
            autoRefresh = true
            requestFrame()
        }
    }

    /// The line shown over the picture while automatic refresh is off.
    var pauseNote: String? { halted ?? (autoRefresh ? nil : "自动刷新已暂停") }

    var statusDetail: String {
        var lines: [String] = []
        if let activeTransport { lines.append("通道：\(activeTransport.rawValue)") }
        lines.append(status)
        if let halted { lines.append("停止：\(halted)") }
        if let shotError { lines.append("截图：\(shotError)") }
        if let commandError { lines.append("命令：\(commandError)") }
        if let probeError { lines.append("方向探测：\(probeError)") }
        return lines.joined(separator: "\n")
    }

    private func halt(_ why: String) {
        guard halted == nil else { return }
        halted = why
        status = why
    }

    /// The loader answers "no kernel is running" (oem sh) or "no kernel with an
    /// inbox is running" (oem push) once iOS is gone.
    private func noteFailure(_ error: Error) {
        if "\(error)".contains("no kernel") { halt("设备在 loader，没有内核在跑") }
    }

    /// Select active transport (xnuloader Fastboot or Native USB usbmux), or return why blocked.
    private func resolveTransport() async -> (transport: (any DeviceTransport)?, blocker: String?) {
        if let tool = await Fastboot.busyTool() {
            await mux.closeIdle()
            return (nil, "\(tool) 正在用设备")
        }
        if activeTransport == .usbmux {
            do {
                if try await mux.isAvailable() { return (mux, nil) }
            } catch {
                activeTransport = nil
                return (nil, "\(error)")
            }
            await mux.closeIdle()
        }
        var fbMissing: String?
        do {
            if try await fb.isAvailable() {
                if activeTransport != .fastboot { await mux.closeIdle() }
                activeTransport = .fastboot
                return (fb, nil)
            }
        } catch {
            fbMissing = "\(error)"
        }
        do {
            if try await mux.isAvailable() {
                activeTransport = .usbmux
                return (mux, nil)
            }
        } catch {
            activeTransport = nil
            return (nil, "\(error)")
        }
        activeTransport = nil
        return (nil, fbMissing ?? "未检测到 xnuloader 或原生 USB K90")
    }

    func beginInteraction() { interacting = true }
    func endInteraction() { interacting = false }

    func requestFrame() {
        if shotInFlight || interacting || stopped { return }
        shotInFlight = true
        enqueue {
            defer { self.shotInFlight = false }
            let (transport, why) = await self.resolveTransport()
            guard let transport else {
                self.status = "\(why ?? "设备不可用")，本轮跳过"
                await self.closeMuxIfIdle()
                return
            }
            do {
                let (image, geom) = try await transport.screenshot()
                self.frame = image
                // The panel's geometry; rotateTo() turns it into the window
                // ratio. Orientation itself comes from orientprobe.
                self.frameAspect = Double(geom.width) / Double(geom.height)
                self.status = "[\(transport.kind.rawValue)] \(geom.width)×\(geom.height) \(geom.format) @ \(Self.timeNow())"
                self.shotError = nil
                self.shotFailures = 0
            } catch {
                self.status = "shot: \(error)"
                self.shotError = "\(error)"
                self.shotFailures += 1
                if self.shotFailures >= 3 { self.halt("连续 3 次截图失败") }
                await self.closeMuxIfIdle()
                return
            }
            self.framesSinceProbe += 1
            if self.framesSinceProbe >= 3 {
                self.framesSinceProbe = 0
                await self.probeRound(using: transport)
            }
            await self.closeMuxIfIdle()
        }
    }

    private func waitMailbox(for transport: any DeviceTransport) async {
        guard transport.needsMailboxSpacing else { return }
        try? await Task.sleep(until: mailboxFreeAt)
    }

    /// One command with its output read back.
    private func execCommand(_ line: String, using transport: any DeviceTransport) async throws -> (lines: [String], status: Int, ms: Int) {
        await waitMailbox(for: transport)
        defer { if transport.needsMailboxSpacing { mailboxFreeAt = .now } }
        return try await transport.command(line)
    }

    /// One anntouch line, no output read back. `ms` is the gesture's own time
    /// from its arguments; with mailboxSlackMs it sets when the next line may go.
    private func send(_ line: String, runs ms: Int) {
        busy = true
        enqueue {
            defer { self.busy = false }
            let (transport, why) = await self.resolveTransport()
            guard let transport else {
                let msg = "未发送：\(why ?? "设备不可用")"
                self.status = msg
                self.commandError = msg
                await self.closeMuxIfIdle()
                return
            }
            await self.waitMailbox(for: transport)
            do {
                try await transport.sh(line)
                if transport.needsMailboxSpacing {
                    self.mailboxFreeAt = .now + .milliseconds(ms + Self.mailboxSlackMs)
                }
                self.status = line
                self.commandError = nil
            } catch {
                self.status = "send: \(error)"
                self.commandError = "\(error)"
                self.noteFailure(error)
            }
            await self.closeMuxIfIdle()
        }
    }

    /// Orientation change with the window-and-picture sweep. The angle goes to
    /// ±π/2 or back to 0; the ratio morphs in log space so the area-preserving
    /// resize looks even. One timer drives both, 60 fps, cubic ease-in-out.
    func rotateTo(rotated target: Bool, mirrored flip: Bool) {
        let targetAngle: Double = target ? (flip ? -.pi / 2 : .pi / 2) : 0
        let targetRatio = target ? 1 / frameAspect : frameAspect
        mirrored = flip
        rotated = target
        var delta = targetAngle - rotationAngle
        while delta > .pi { delta -= 2 * .pi }
        while delta < -.pi { delta += 2 * .pi }
        guard delta != 0 || targetRatio != animatedRatio else { return }
        rotTimer?.invalidate()
        rotAnim = (rotationAngle, rotationAngle + delta, animatedRatio, targetRatio, Date())
        rotTimer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60, repeats: true) { [weak self] _ in
            Task { @MainActor in
                guard let self else { return }
                guard let anim = self.rotAnim else { self.rotTimer?.invalidate(); return }
                let progress = min(1, Date().timeIntervalSince(anim.start) / 0.42)
                let eased = progress < 0.5 ? 4 * progress * progress * progress
                                           : 1 - pow(-2 * progress + 2, 3) / 2
                self.rotationAngle = anim.from + (anim.to - anim.from) * eased
                self.animatedRatio = exp(log(anim.rFrom) + (log(anim.rTo) - log(anim.rFrom)) * eased)
                if progress >= 1 {
                    self.rotTimer?.invalidate()
                    self.rotTimer = nil
                    self.rotAnim = nil
                }
            }
        }
    }

    /// Every third frame: is a kernel still running, and which way does the
    /// frontmost interface face. orientprobe is a one-file C binary reading
    /// SpringBoardServices' SBGetInterfaceOrientation MIG getter; "0 3" is
    /// success + landscapeRight. The scanout itself never reports this — its
    /// geometry is the panel's at all times.
    private func probeRound(using transport: any DeviceTransport) async {
        // A loader without a kernel still answers screenshots with the panel's
        // last frame; its result reads "running" exactly while a kernel runs.
        if !(await transport.isKernelRunning()) {
            halt("设备在 loader，没有内核在跑")
            return
        }
        guard ContinuousClock.now >= probeRetryAt else { return }
        do {
            var reply = try await execCommand(Self.probePath, using: transport)
            // 127: could not spawn it, the file is gone — most often a
            // reboot cleared /private/var/tmp while this app kept running.
            if reply.status == 127 {
                try await deployProbe(using: transport)
                reply = try await execCommand(Self.probePath, using: transport)
            }
            guard let orient = Self.orientation(in: reply.lines) else {
                throw Fastboot.Failure.failed("exit \(reply.status) \(reply.lines.first ?? "无输出")")
            }
            probeError = nil
            switch orient {
            case 3: rotateTo(rotated: true, mirrored: false)
            case 4: rotateTo(rotated: true, mirrored: true)
            default: rotateTo(rotated: false, mirrored: false)
            }
        } catch {
            // No answer, no kernel, or the probe ran and failed (SpringBoard not
            // up yet answers "lookup failed"): try again a minute later.
            probeError = "\(error)"
            probeRetryAt = .now + .seconds(60)
            noteFailure(error)
        }
    }

    private static func orientation(in lines: [String]) -> Int? {
        for line in lines {
            let parts = line.split(separator: " ")
            if parts.count == 2, parts[0] == "0", let orient = Int(parts[1]) { return orient }
        }
        return nil
    }

    /// build.sh puts orientprobe in the bundle's Resources.
    private func deployProbe(using transport: any DeviceTransport) async throws {
        guard let url = Bundle.main.url(forResource: "orientprobe", withExtension: nil) else {
            throw Fastboot.Failure.failed("bundle 里没有 orientprobe")
        }
        let data = try Data(contentsOf: url)
        if transport.kind == .usbmux {
            _ = try? await execCommand("mkdir -p \(Self.probeDir)", using: transport)
        }
        try await transport.pushFile(data, to: Self.probePath, mode: 0o755)
        status = "orientprobe deployed"
    }

    /// Request one-shot return to xnuloader Fastboot (preserves user's annibale_usb setting).
    func returnToLoader() {
        busy = true
        enqueue {
            defer { self.busy = false }
            let (transport, why) = await self.resolveTransport()
            guard let transport else {
                self.status = "未执行：\(why ?? "设备不可用")"
                return
            }
            do {
                try await transport.returnToLoader()
                self.activeTransport = nil
                self.shotFailures = 0
                self.status = "已请求返回引导器 (Fastboot)"
                self.commandError = nil
            } catch {
                self.status = "return-loader: \(error)"
                self.commandError = "\(error)"
            }
        }
    }

    /// A single command with its output read back.
    func runCommand() {
        let line = commandText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !line.isEmpty else { return }
        commandText = ""
        busy = true
        appendOutput("> \(line)")
        status = line
        enqueue {
            defer { self.busy = false }
            let (transport, why) = await self.resolveTransport()
            guard let transport else {
                self.appendOutput("未发送：\(why ?? "设备不可用")")
                return
            }
            if let limit = transport.maxCommandBytes, line.utf8.count > limit || line.contains("\n") {
                self.appendOutput("(Fastboot 直连限制 \(limit) 字节/单行，请改走 rsh.py 或原生 USB)")
                return
            }
            do {
                let reply = try await self.execCommand(line, using: transport)
                for l in reply.lines { self.appendOutput(l) }
                self.appendOutput("exit \(reply.status) \(reply.ms) ms")
                self.commandError = nil
            } catch {
                if case let Fastboot.Failure.noExit(_, _, lines) = error {
                    for l in lines { self.appendOutput(l) }
                }
                self.appendOutput("send: \(error)")
                self.commandError = "\(error)"
                self.noteFailure(error)
            }
            await self.closeMuxIfIdle()
        }
    }

    private func appendOutput(_ line: String) {
        var lines = outputText.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
        lines.append(line)
        if lines.count > 200 { lines = Array(lines.suffix(200)) }
        outputText = lines.joined(separator: "\n")
    }

    private static func f(_ v: Double) -> String { String(format: "%.4f", v) }

    func tap(_ x: Double, _ y: Double) { send("\(Fastboot.touchBin) tap \(Self.f(x)) \(Self.f(y))", runs: 60) }
    func swipe(_ x0: Double, _ y0: Double, _ x1: Double, _ y1: Double, _ ms: Int) {
        send("\(Fastboot.touchBin) swipe \(Self.f(x0)) \(Self.f(y0)) \(Self.f(x1)) \(Self.f(y1)) \(ms)", runs: ms)
    }
    func hold(_ x: Double, _ y: Double, _ ms: Int) {
        send("\(Fastboot.touchBin) hold \(Self.f(x)) \(Self.f(y)) \(ms)", runs: ms)
    }
    func button(_ name: String) { send("\(Fastboot.touchBin) button \(name)", runs: 80) }

    // Named gestures; coordinates from cycle.py's proven tour steps.
    func unlockNotify() { send("\(Fastboot.touchBin) notify com.annibale.unlock", runs: 0) }
    func swipeUp() { send("\(Fastboot.touchBin) swipe 0.5 0.995 0.5 0.55 200", runs: 200) }
    func appSwitcher() { send("\(Fastboot.touchBin) drag 0.5 0.995 0.5 0.6 200 800", runs: 1000) }
    func notifications() { send("\(Fastboot.touchBin) swipe 0.3 0.005 0.3 0.7 300", runs: 300) }
    func controlCenter() { send("\(Fastboot.touchBin) swipe 0.9 0.005 0.9 0.6 300", runs: 300) }

    func saveShot() {
        guard let cg = frame, let rep = NSBitmapImageRep(cgImage: cg).representation(using: .png, properties: [:]) else {
            status = "save: 还没有帧"
            return
        }
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "k90-" + Self.timeStamp() + ".png"
        panel.allowedContentTypes = [.png]
        panel.begin { response in
            guard response == .OK, let url = panel.url else { return }
            do { try rep.write(to: url); self.status = "saved \(url.lastPathComponent)" }
            catch { self.status = "save: \(error)" }
        }
    }

    private static func timeNow() -> String {
        let fmt = DateFormatter()
        fmt.dateFormat = "HH:mm:ss"
        return fmt.string(from: Date())
    }

    private static func timeStamp() -> String {
        let fmt = DateFormatter()
        fmt.dateFormat = "yyyyMMdd-HHmmss"
        return fmt.string(from: Date())
    }
}
