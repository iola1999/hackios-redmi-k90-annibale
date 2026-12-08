/*
 * The window's model. Every device operation — a scanout capture, a gesture,
 * a shell command — is funneled through one chained task so the fastboot USB
 * channel is never touched by two calls at once. Frame polling drops new
 * requests while one is in flight or a finger is down.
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
    /// False once the probe has failed — keeps a sideload-less phone quiet.
    @Published var probeAvailable = true
    @Published var status = "starting" { didSet { fputs("k90remote: \(status)\n", stderr) } }
    @Published var autoRefresh = true { didSet { refreshTimer() } }
    @Published var interval = 1.5 { didSet { refreshTimer() } }
    /// The app is inactive or its window is occluded: polling slows to a
    /// fraction so the device and USB channel are not hammered unseen.
    @Published var backgrounded = false { didSet { refreshTimer() } }
    @Published var busy = false
    @Published var lastError: String?
    @Published var commandText = ""
    @Published var outputText = ""

    private let fb = Fastboot()
    private var timer: Timer?
    private var rotAnim: (from: Double, to: Double, rFrom: Double, rTo: Double, start: Date)?
    private var rotTimer: Timer?
    private var framesSinceProbe = 99
    private var probeInFlight = false
    private var shotInFlight = false
    private var interacting = false
    private var tail: Task<Void, Never>?

    /// Serial op chain: each task awaits the previous one, so shots, sends and
    /// command polls never share the loader at once.
    private func enqueue(_ op: @escaping @MainActor () async -> Void) {
        let prev = tail
        tail = Task { @MainActor in
            _ = await prev?.value
            await op()
        }
    }

    func start() {
        fputs("k90remote: start, fastboot=\(fb.binaryPath)\n", stderr)
        refreshTimer()
        requestFrame()
    }

    func refreshTimer() {
        timer?.invalidate()
        guard autoRefresh else { return }
        let effective = backgrounded ? max(interval * 6, 9) : interval
        timer = Timer.scheduledTimer(withTimeInterval: effective, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.requestFrame() }
        }
    }

    func beginInteraction() { interacting = true }
    func endInteraction() { interacting = false }

    func requestFrame() {
        if shotInFlight || interacting { return }
        shotInFlight = true
        enqueue {
            defer { self.shotInFlight = false }
            do {
                let (image, geom) = try await self.fb.screenshot()
                self.frame = image
                // The scanout's own aspect is the orientation signal: portrait
                // is 1156/2510, in landscape games it flips — the window follows.
                self.frameAspect = Double(geom.width) / Double(geom.height)
                self.status = "\(geom.width)×\(geom.height) \(geom.format) @ \(Self.timeNow())"
                self.lastError = nil
                self.framesSinceProbe += 1
                if self.framesSinceProbe >= 3 { self.probeOrientation() }
            } catch {
                self.status = "shot: \(error)"
                self.lastError = "\(error)"
            }
        }
    }

    /// Fire-and-forget annsh line for gestures (no output read).
    private func send(_ line: String) {
        busy = true
        enqueue {
            defer { self.busy = false }
            do { try await self.fb.sh(line); self.status = line; self.lastError = nil }
            catch { self.status = "send: \(error)"; self.lastError = "\(error)" }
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

    /// Ask the device which way the frontmost interface faces. orientprobe is a
    /// one-file C binary reading SpringBoardServices' SBGetInterfaceOrientation
    /// MIG getter; "0 3" is success + landscapeRight. The scanout itself never
    /// reports this — its geometry is the panel's at all times.
    private func probeOrientation() {
        guard probeAvailable, !probeInFlight else { return }
        probeInFlight = true
        framesSinceProbe = 0
        enqueue {
            defer { self.probeInFlight = false }
            do {
                let (lines, _) = try await self.fb.command("/private/var/tmp/orientpush/orientprobe")
                for line in lines {
                    let parts = line.split(separator: " ")
                    guard parts.count == 2, parts[0] == "0", let orient = Int(parts[1]) else { continue }
                    switch orient {
                    case 3: self.rotateTo(rotated: true, mirrored: false)
                    case 4: self.rotateTo(rotated: true, mirrored: true)
                    default: self.rotateTo(rotated: false, mirrored: false)
                    }
                    return
                }
            } catch {
                // A missing or crashing probe must not spam every frame.
                self.probeAvailable = false
                self.lastError = "orientprobe: \(error)"
            }
        }
    }

    /// A single annsh command with its output read back from the loader log.
    func runCommand() {
        let line = commandText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !line.isEmpty else { return }
        commandText = ""
        if line.utf8.count > 119 || line.contains("\n") {
            appendOutput("> \(line)\n(超 119 字节或多行：直连模式不支持，走 rsh.py inbox)")
            return
        }
        busy = true
        appendOutput("> \(line)")
        status = line
        enqueue {
            defer { self.busy = false }
            do {
                let (lines, end) = try await self.fb.command(line)
                for l in lines { self.appendOutput(l) }
                self.appendOutput(end)
            } catch {
                self.appendOutput("send: \(error)")
                self.lastError = "\(error)"
            }
        }
    }

    private func appendOutput(_ line: String) {
        var lines = outputText.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
        lines.append(line)
        if lines.count > 200 { lines = Array(lines.suffix(200)) }
        outputText = lines.joined(separator: "\n")
    }

    private static func f(_ v: Double) -> String { String(format: "%.4f", v) }

    func tap(_ x: Double, _ y: Double) { send("\(Fastboot.touchBin) tap \(Self.f(x)) \(Self.f(y))") }
    func swipe(_ x0: Double, _ y0: Double, _ x1: Double, _ y1: Double, _ ms: Int) {
        send("\(Fastboot.touchBin) swipe \(Self.f(x0)) \(Self.f(y0)) \(Self.f(x1)) \(Self.f(y1)) \(ms)")
    }
    func hold(_ x: Double, _ y: Double, _ ms: Int) {
        send("\(Fastboot.touchBin) hold \(Self.f(x)) \(Self.f(y)) \(ms)")
    }
    func button(_ name: String) { send("\(Fastboot.touchBin) button \(name)") }

    // Named gestures; coordinates from cycle.py's proven tour steps.
    func unlockNotify() { send("\(Fastboot.touchBin) notify com.annibale.unlock") }
    func swipeUp() { send("\(Fastboot.touchBin) swipe 0.5 0.995 0.5 0.55 200") }
    func appSwitcher() { send("\(Fastboot.touchBin) drag 0.5 0.995 0.5 0.6 200 800") }
    func notifications() { send("\(Fastboot.touchBin) swipe 0.3 0.005 0.3 0.7 300") }
    func controlCenter() { send("\(Fastboot.touchBin) swipe 0.9 0.005 0.9 0.6 300") }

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
