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
                // annsh answers a missing probe with an error line, not a channel
                // failure: no exception fires, the parse simply finds nothing.
                self.probeAvailable = false
                self.lastError = "orientprobe 无有效输出"
                self.ensureProbe()
            } catch {
                // The probe is gone — most often because /private/var/tmp is
                // wiped by the reboot the user just flashed, while this app
                // instance kept running. Deploy it again, throttled so a
                // phone that cannot take it does not cost a push every probe.
                self.probeAvailable = false
                self.lastError = "orientprobe: \(error)"
                self.ensureProbe()
            }
        }
    }

    private var deployInFlight = false
    private var lastDeployAttempt = Date.distantPast

    /// orientprobe as one ustar archive (mode 755, root): untar on the phone
    /// restores the executable bit, which a raw inbox pull would not. Only
    /// the failure path leads here — a working probe costs one command reply
    /// per app run, and a phone never screencast at carries a 50 KB file in
    /// tmp and nothing else: no daemon, no boot cost.
    func ensureProbe() {
        // No probeInFlight guard: the failure path that leads here runs inside
        // the probe's own enqueued task, where the flag only clears at its end.
        guard !deployInFlight,
              Date().timeIntervalSince(lastDeployAttempt) > 60,
              let probeURL = Bundle.main.url(forResource: "orientprobe", withExtension: nil),
              let probe = try? Data(contentsOf: probeURL) else { return }
        deployInFlight = true
        lastDeployAttempt = Date()
        enqueue {
            defer { self.deployInFlight = false }
            do {
                // Fast path: the probe answers "0 <orient>", nothing to do.
                if let (lines, _) = try? await self.fb.command("/private/var/tmp/orientpush/orientprobe"),
                   lines.contains(where: { $0.hasPrefix("0 ") }) {
                    self.probeAvailable = true
                    return
                }
                let tar = Self.ustar(name: "orientprobe", data: probe)
                try await self.fb.pushInbox(tar)
                _ = try await self.fb.command("pull /private/var/tmp/annibale-tree.tar")
                _ = try await self.fb.command("untar /private/var/tmp/annibale-tree.tar /private/var/tmp/orientpush")
                let (lines, _) = try await self.fb.command("/private/var/tmp/orientpush/orientprobe")
                if lines.contains(where: { $0.hasPrefix("0 ") }) {
                    self.probeAvailable = true
                    self.status = "orientprobe deployed"
                } else {
                    self.lastError = "orientprobe 部署后仍无输出"
                }
            } catch {
                self.lastError = "orientprobe deploy: \(error)"
            }
        }
    }

    /// Single-entry ustar archive: 512-byte header, data padded to 512, two
    /// zero blocks. Octal fields are zero-padded and NUL-terminated, chksum
    /// with its field taken as spaces.
    private static func ustar(name: String, data: Data) -> Data {
        func octal(_ value: Int, _ width: Int) -> [UInt8] {
            let text = String(value, radix: 8)
            let padded = String(repeating: "0", count: width - 1 - text.count) + text
            return Array(padded.utf8) + [0]
        }
        var header = [UInt8](repeating: 0, count: 512)
        func put(_ bytes: [UInt8], at offset: Int) {
            header.replaceSubrange(offset..<offset + bytes.count, with: bytes)
        }
        put(Array(name.utf8), at: 0)
        put(octal(0o755, 8), at: 100)
        put(octal(0, 8), at: 108)
        put(octal(0, 8), at: 116)
        put(octal(data.count, 12), at: 124)
        put(octal(Int(Date().timeIntervalSince1970), 12), at: 136)
        header[156] = UInt8(ascii: "0")
        put(Array("ustar".utf8) + [0], at: 257)
        put(Array("00".utf8), at: 263)
        for i in 148..<156 { header[i] = UInt8(ascii: " ") }
        let checksum = header.reduce(0) { $0 + Int($1) }
        let chkText = String(checksum, radix: 8)
        let chkPadded = String(repeating: "0", count: max(0, 6 - chkText.count)) + chkText
        put(Array(chkPadded.utf8) + [0, UInt8(ascii: " ")], at: 148)
        var tar = Data(header)
        tar.append(data)
        let remainder = tar.count % 512
        if remainder != 0 { tar.append(Data(count: 512 - remainder)) }
        tar.append(Data(count: 1024))
        return tar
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
