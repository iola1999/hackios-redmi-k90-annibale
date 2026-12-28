/*
 * The loader's fastboot channel: `xnuloader` answers `-s` commands while iOS
 * runs. Display comes from "oem screenshot" + "get_staged" (tools/k90auto/
 * shotraw.py); input and commands go through "oem sh" into annsh/anntouch on
 * the phone, with rsh.py's direct-mode "oem log" + "get_staged" read-back for
 * output. Callers serialize through RemoteModel's op chain: the loader owns the
 * USB channel alone.
 */
import CoreGraphics
import Foundation
import Subprocess
import System

final class Fastboot: DeviceTransport, Sendable {
    let kind: TransportKind = .fastboot
    let maxCommandBytes: Int? = 119
    let needsMailboxSpacing: Bool = true
    let supportsReturnToLoader: Bool = false
    enum Failure: Error, CustomStringConvertible {
        case failed(String)
        case timedOut(String)
        case missingBinary(String)
        case badShot(Int)
        case noCommandReply
        /// No "annsh SEQ exit" in the loader log within the wait; `lines` is the output seen so far.
        case noExit(seq: Int, started: Bool, lines: [String])

        var description: String {
            switch self {
            case .failed(let text): return text.isEmpty ? "fastboot failed" : text
            case .timedOut(let cmd): return "timed out: \(cmd)"
            case .missingBinary(let path): return "fastboot not found: \(path)"
            case .badShot(let size): return "bad shot: \(size) bytes"
            case .noCommandReply: return "loader 没有接受命令"
            case .noExit(let seq, let started, _):
                return started ? "annsh \(seq) 45 s 内没有结束" : "annsh \(seq) 45 s 内没有开始（annsh 可能没在跑）"
            }
        }
    }

    static let serial = "xnuloader"
    static let touchBin = "/annibale/bin/anntouch"

    /// tools/k90auto scripts that need the device alone (tools/k90auto/README.md);
    /// while one runs the app sends nothing.
    static let exclusiveTools = ["cycle", "run-auto", "recover-loader", "reboot-lk", "rsh",
                                 "push-tree", "devpush", "fetch"]

    let binaryPath: String

    /// The .app gets launchd's minimal PATH, so resolution asks the user's login
    /// shell first and then tries the usual SDK/homebrew locations.
    init() {
        let env = ProcessInfo.processInfo.environment
        if let custom = env["FASTBOOT"], !custom.isEmpty { binaryPath = custom; return }
        for key in ["ANDROID_HOME", "ANDROID_SDK_ROOT"] {
            if let root = env[key] {
                let candidate = root + "/platform-tools/fastboot"
                if FileManager.default.isExecutableFile(atPath: candidate) { binaryPath = candidate; return }
            }
        }
        for shell in ["/bin/zsh", "/bin/bash"] {
            if let resolved = Self.whichInLoginShell(shell), !resolved.isEmpty {
                binaryPath = resolved
                return
            }
        }
        for candidate in [
            "/opt/homebrew/bin/fastboot",
            "/usr/local/bin/fastboot",
            NSHomeDirectory() + "/Library/Android/sdk/platform-tools/fastboot",
        ] where FileManager.default.isExecutableFile(atPath: candidate) {
            binaryPath = candidate
            return
        }
        binaryPath = "fastboot"
    }

    private static func whichInLoginShell(_ shell: String) -> String? {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: shell)
        process.arguments = ["-l", "-c", "command -v fastboot"]
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = FileHandle.nullDevice
        let exited = DispatchSemaphore(value: 0)
        process.terminationHandler = { _ in exited.signal() }
        guard let _ = try? process.run() else { return nil }
        // This runs at launch on the main thread: a profile that hangs must not hang the app.
        if exited.wait(timeout: .now() + 5) == .timedOut {
            process.terminate()
            return nil
        }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        guard process.terminationStatus == 0 else { return nil }
        let path = String(decoding: data, as: UTF8.self)
            .components(separatedBy: .newlines).first?.trimmingCharacters(in: .whitespaces)
        return path.flatMap { $0.hasPrefix("/") ? $0 : nil }
    }

    /// One child process with a deadline. Cancelling the task (the deadline
    /// included) makes Subprocess kill the child.
    private static func exec(_ path: String, _ args: [String], timeout: Duration) async throws -> (ok: Bool, text: String) {
        try await withThrowingTaskGroup(of: (ok: Bool, text: String).self) { group in
            group.addTask {
                let result = try await Subprocess.run(
                    .path(FilePath(path)),
                    arguments: Arguments(args),
                    output: .string(limit: 1 << 22),
                    error: .combinedWithOutput
                )
                return (result.terminationStatus.isSuccess, result.standardOutput)
            }
            group.addTask {
                try await Task.sleep(for: timeout)
                throw Failure.timedOut(args.joined(separator: " "))
            }
            let value = try await group.next()!
            group.cancelAll()
            return value
        }
    }

    /// One fastboot call: args already exclude the implicit `-s xnuloader`.
    /// Returns combined output; throws on non-zero/FAILED or timeout.
    @discardableResult
    func run(_ args: [String], timeout: Duration = .seconds(10)) async throws -> String {
        guard FileManager.default.isExecutableFile(atPath: binaryPath) else {
            throw Failure.missingBinary(binaryPath)
        }
        let (ok, text) = try await Self.exec(binaryPath, ["-s", Self.serial] + args, timeout: timeout)
        guard ok, !text.contains("FAILED") else {
            throw Failure.failed(text.trimmingCharacters(in: .whitespacesAndNewlines))
        }
        return text
    }

    /// Whether xnuloader is enumerated. `fastboot devices` only lists; a `-s`
    /// call against a serial that is not there waits for it and can hold the
    /// USB channel other fastboot clients need (device-boot-target-sop.md §4).
    func listed() async throws -> Bool {
        guard FileManager.default.isExecutableFile(atPath: binaryPath) else {
            throw Failure.missingBinary(binaryPath)
        }
        let (_, text) = try await Self.exec(binaryPath, ["devices"], timeout: .seconds(5))
        return text.split(separator: "\n").contains {
            $0.split(whereSeparator: \.isWhitespace).first == Substring(Self.serial)
        }
    }

    func isAvailable() async throws -> Bool {
        try await listed()
    }

    func isKernelRunning() async -> Bool {
        guard let reply = try? await run(["getvar", "result"], timeout: .seconds(8)) else {
            return true
        }
        return reply.contains("result: running")
    }

    func pushFile(_ data: Data, to remotePath: String, mode: UInt32) async throws {
        _ = mode
        let dir = (remotePath as NSString).deletingLastPathComponent
        try await pushInbox(data)
        for line in ["mkdir -p \(dir)", "pull \(remotePath)"] {
            let reply = try await command(line)
            guard reply.status == 0 else {
                throw Failure.failed("\(line): exit \(reply.status) \(reply.lines.joined(separator: " "))")
            }
        }
    }

    func returnToLoader() async throws {
        throw Failure.failed("当前已在 Fastboot 通道")
    }

    func closeIdle() async {}

    /// The exclusive tools/k90auto script running now, if any. Only Python
    /// command lines count, so an editor open on a script does not.
    static func busyTool() async -> String? {
        let names = exclusiveTools.joined(separator: "|")
        let pattern = "[Pp]ython.* ([^ ]*/)?(\(names))\\.py( |$)"
        guard let (found, text) = try? await exec("/usr/bin/pgrep", ["-fl", pattern], timeout: .seconds(5)),
              found else { return nil }
        return exclusiveTools.first { text.contains("\($0).py") }.map { "\($0).py" } ?? "k90auto 脚本"
    }

    /// SIGTERM to every child of this process. Called on app exit: a fastboot
    /// left behind would still deliver its command, or keep waiting for the
    /// device, after the app is gone.
    static func terminateChildren() {
        var pids = [pid_t](repeating: 0, count: 64)
        _ = proc_listchildpids(getpid(), &pids, Int32(pids.count * MemoryLayout<pid_t>.stride))
        for pid in pids where pid > 0 { kill(pid, SIGTERM) }
    }

    /// Fire-and-forget annsh line: the loader takes "sh LINE" and answers a seq;
    /// the phone finishes it on its own.
    func sh(_ line: String) async throws {
        try await run(["oem", "sh \(line)"], timeout: .seconds(8))
    }

    /// One piece into the kernel's 16 MB inbox, the way devpush.py does it:
    /// "oem push" arms the loader, "stage" then carries the bytes. annsh pull
    /// on the phone writes the inbox into a file.
    func pushInbox(_ data: Data) async throws {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("k90remote-\(UUID().uuidString).piece")
        defer { try? FileManager.default.removeItem(at: url) }
        try data.write(to: url)
        try await run(["oem", "push"], timeout: .seconds(8))
        try await run(["stage", url.path], timeout: .seconds(30))
    }

    /// One scanout sample → decoded image and its geometry.
    func screenshot() async throws -> (CGImage, Geometry) {
        try await run(["oem", "screenshot"], timeout: .seconds(8))
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("k90remote-\(UUID().uuidString).raw")
        defer { try? FileManager.default.removeItem(at: url) }
        try await run(["get_staged", url.path], timeout: .seconds(30))
        let data = try Data(contentsOf: url)
        var geom = Geometry(width: 0, height: 0, stride: 0, format: "")
        if let text = try? await run(["getvar", "screen"], timeout: .seconds(8)) {
            geom = parseGeometry(text, byteCount: data.count)
        }
        if geom.width == 0 {
            geom = parseGeometry("", byteCount: data.count)
        }
        guard let image = cgImage(data: data, geom: geom) else {
            throw Failure.badShot(data.count)
        }
        return (image, geom)
    }

    /// rsh.py's direct cycle for one annsh line (≤119 UTF-8 bytes): send it,
    /// then poll the loader log until "annsh SEQ exit". Returns the command's
    /// output lines, exit status (127: annsh could not spawn the program) and
    /// run time; throws noExit when the end record does not arrive in 45 s.
    func command(_ line: String) async throws -> (lines: [String], status: Int, ms: Int) {
        let sent = try await run(["oem", "sh \(line)"], timeout: .seconds(10))
        let seqRe = try NSRegularExpression(pattern: #"\(bootloader\) (\d+)"#)
        guard let seqMatch = seqRe.firstMatch(in: sent, range: NSRange(sent.startIndex..., in: sent)),
              let seqRange = Range(seqMatch.range(at: 1), in: sent),
              let seq = Int(sent[seqRange]) else {
            throw Failure.noCommandReply
        }
        let endRe = try NSRegularExpression(pattern: "annsh \(seq) exit (-?\\d+) (\\d+) ms")
        let mark = "annsh \(seq)| "
        let logURL = FileManager.default.temporaryDirectory
            .appendingPathComponent("k90remote-\(UUID().uuidString).log")
        defer { try? FileManager.default.removeItem(at: logURL) }

        var collected: [String] = []
        var started = false
        let deadline = ContinuousClock.now + .seconds(45)
        while ContinuousClock.now < deadline {
            try await Task.sleep(for: .milliseconds(200))
            try? FileManager.default.removeItem(at: logURL)
            do {
                try await run(["oem", "log"], timeout: .seconds(8))
                try await run(["get_staged", logURL.path], timeout: .seconds(20))
            } catch {
                // Keep polling only while the loader is still on USB.
                guard try await listed() else { throw Failure.failed("xnuloader 已不在 USB 上") }
                continue
            }
            guard let text = try? String(contentsOf: logURL, encoding: .utf8) else { continue }
            collected = text.split(separator: "\n", omittingEmptySubsequences: false)
                .filter { $0.contains(mark) }
                .map { row in String(row[row.range(of: mark)!.upperBound...]) }
            started = started || text.contains("annsh \(seq) start")
            if let m = endRe.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)),
               let status = Int(text[Range(m.range(at: 1), in: text)!]),
               let ms = Int(text[Range(m.range(at: 2), in: text)!]) {
                return (collected, status, ms)
            }
        }
        throw Failure.noExit(seq: seq, started: started, lines: collected)
    }
}
