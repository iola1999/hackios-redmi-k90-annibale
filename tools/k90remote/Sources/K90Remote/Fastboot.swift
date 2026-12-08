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

final class Fastboot: Sendable {
    enum Failure: Error, CustomStringConvertible {
        case failed(String)
        case timedOut(String)
        case missingBinary(String)
        case badShot(Int)
        case noCommandReply

        var description: String {
            switch self {
            case .failed(let text): return text.isEmpty ? "fastboot failed" : text
            case .timedOut(let cmd): return "timed out: \(cmd)"
            case .missingBinary(let path): return "fastboot not found: \(path)"
            case .badShot(let size): return "bad shot: \(size) bytes"
            case .noCommandReply: return "loader 没有接受命令"
            }
        }
    }

    static let serial = "xnuloader"
    static let touchBin = "/annibale/bin/anntouch"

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
            NSHomeDirectory() + "/project/toolchain/android-sdk/platform-tools/fastboot",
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
        guard let _ = try? process.run() else { return nil }
        let data = pipe.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else { return nil }
        let path = String(decoding: data, as: UTF8.self)
            .components(separatedBy: .newlines).first?.trimmingCharacters(in: .whitespaces)
        return path.flatMap { $0.hasPrefix("/") ? $0 : nil }
    }

    /// One fastboot call: args already exclude the implicit `-s xnuloader`.
    /// Returns combined output; throws on non-zero/FAILED or timeout.
    @discardableResult
    func run(_ args: [String], timeout: Duration = .seconds(10)) async throws -> String {
        guard FileManager.default.isExecutableFile(atPath: binaryPath) else {
            throw Failure.missingBinary(binaryPath)
        }
        return try await withThrowingTaskGroup(of: String.self) { group in
            group.addTask {
                let result = try await Subprocess.run(
                    .path(FilePath(self.binaryPath)),
                    arguments: Arguments(["-s", Self.serial] + args),
                    output: .string(limit: 1 << 22),
                    error: .combinedWithOutput
                )
                let text = result.standardOutput
                guard result.terminationStatus.isSuccess, !text.contains("FAILED") else {
                    throw Failure.failed(text.trimmingCharacters(in: .whitespacesAndNewlines))
                }
                return text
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
    /// output lines and its end record.
    func command(_ line: String) async throws -> (lines: [String], end: String) {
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
        var done: String?
        let deadline = ContinuousClock.now + .seconds(45)
        while ContinuousClock.now < deadline, done == nil {
            try await Task.sleep(for: .milliseconds(200))
            _ = try? await run(["oem", "log"], timeout: .seconds(8))
            try? FileManager.default.removeItem(at: logURL)
            guard let _ = try? await run(["get_staged", logURL.path], timeout: .seconds(20)),
                  let text = try? String(contentsOf: logURL, encoding: .utf8) else { continue }
            collected = text.split(separator: "\n", omittingEmptySubsequences: false)
                .filter { $0.contains(mark) }
                .map { row in String(row[row.range(of: mark)!.upperBound...]) }
            if let m = endRe.firstMatch(in: text, range: NSRange(text.startIndex..., in: text)) {
                done = "exit \(text[Range(m.range(at: 1), in: text)!]) \(text[Range(m.range(at: 2), in: text)!]) ms"
            }
        }
        return (collected, done ?? "没有等到命令结束（可能 annsh 没在跑）")
    }
}
