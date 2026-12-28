/*
 * Pure-Swift macOS /var/run/usbmuxd client + K90M v1 binary side-channel
 * transport. Uses Darwin BSD AF_UNIX sockets, Foundation PropertyListSerialization,
 * and system zlib (zero external Homebrew or SwiftPM dependencies).
 *
 * Connection lifecycle preserves zero standby power on K90: one socket is kept
 * open only while K90Remote is actively polling in the foreground; closeIdle()
 * closes it immediately on pause, backgrounding, error, or app quit so
 * launchd's on-demand annibale-remoted exits right away.
 */
import CoreGraphics
import Darwin
import Foundation
import zlib

enum K90M {
    static let port: UInt16 = 29090
    static let magic: [UInt8] = [0x4B, 0x39, 0x30, 0x4D] // "K90M"
    static let version: UInt16 = 1

    static let opInfo: UInt16 = 0x0001
    static let opExec: UInt16 = 0x0002
    static let opScreenshot: UInt16 = 0x0003
    static let opPush: UInt16 = 0x0004
    static let opPull: UInt16 = 0x0005
    static let opLog: UInt16 = 0x0006
    static let opReturnLoader: UInt16 = 0x0007
    static let opSafeModeReboot: UInt16 = 0x0008

    static let flagShotZlib: UInt32 = 1 << 0
    static let flagPushAppend: UInt32 = 1 << 0

    static let shotFmtBGRA: UInt32 = 0
    static let shotFmtL10R: UInt32 = 1
    static let shotCompRaw: UInt32 = 0
    static let shotCompZlib: UInt32 = 1

    static let maxReqPayload = 32 * 1024 * 1024
    static let maxRspPayload = 64 * 1024 * 1024
    static let pushChunkBytes = 16 * 1024 * 1024
    static let appleIOSPidMin = 0x1290
    static let appleIOSPidMax = 0x12AF

    static func encodeRequestHeader(op: UInt16, flags: UInt32, length: UInt32) -> Data {
        var buf = Data(capacity: 16)
        buf.append(contentsOf: magic)
        appendLE(&buf, version)
        appendLE(&buf, op)
        appendLE(&buf, flags)
        appendLE(&buf, length)
        return buf
    }

    static func decodeResponseHeader(_ data: Data) throws -> (op: UInt16, status: Int32, length: UInt32) {
        guard data.count == 16 else { throw UsbmuxError.badHeader("length \(data.count)") }
        let bytes = [UInt8](data)
        guard bytes[0] == magic[0], bytes[1] == magic[1], bytes[2] == magic[2], bytes[3] == magic[3] else {
            throw UsbmuxError.badHeader("bad magic")
        }
        let ver = readLE16(bytes, 4)
        guard ver == version else { throw UsbmuxError.badHeader("bad version \(ver)") }
        let op = readLE16(bytes, 6)
        let status = Int32(bitPattern: readLE32(bytes, 8))
        let length = readLE32(bytes, 12)
        return (op, status, length)
    }

    static func parseInfo(_ data: Data) -> [String: String] {
        let text = String(decoding: data, as: UTF8.self)
        var out: [String: String] = [:]
        for line in text.split(separator: "\n") {
            guard let eq = line.firstIndex(of: "=") else { continue }
            let k = line[..<eq].trimmingCharacters(in: .whitespaces)
            let v = line[line.index(after: eq)...].trimmingCharacters(in: .whitespaces)
            if !k.isEmpty { out[k] = v }
        }
        return out
    }

    static func crc32IEEE(_ data: Data) -> UInt32 {
        data.withUnsafeBytes { raw -> UInt32 in
            guard let base = raw.baseAddress?.assumingMemoryBound(to: Bytef.self) else {
                return UInt32(zlib.crc32(0, nil, 0))
            }
            var crc = zlib.crc32(0, nil, 0)
            var offset = 0
            let chunkMax = Int(uInt.max / 2)
            while offset < data.count {
                let n = min(chunkMax, data.count - offset)
                crc = zlib.crc32(crc, base.advanced(by: offset), uInt(n))
                offset += n
            }
            return UInt32(crc & 0xFFFF_FFFF)
        }
    }

    static func zlibDecompress(_ compressed: Data, expectedSize: Int) throws -> Data {
        guard expectedSize >= 0, expectedSize <= maxRspPayload else {
            throw UsbmuxError.badPayload("invalid uncompressed size \(expectedSize)")
        }
        if expectedSize == 0 { return Data() }
        var output = Data(count: expectedSize)
        var destLen = uLongf(expectedSize)
        let rc: Int32 = output.withUnsafeMutableBytes { dstRaw in
            compressed.withUnsafeBytes { srcRaw in
                guard let dst = dstRaw.baseAddress?.assumingMemoryBound(to: Bytef.self),
                      let src = srcRaw.baseAddress?.assumingMemoryBound(to: Bytef.self) else {
                    return Z_BUF_ERROR
                }
                return uncompress(dst, &destLen, src, uLong(compressed.count))
            }
        }
        guard rc == Z_OK, Int(destLen) == expectedSize else {
            throw UsbmuxError.badPayload("zlib uncompress failed (rc=\(rc), got=\(destLen), expected=\(expectedSize))")
        }
        return output
    }

    static func appendLE(_ data: inout Data, _ v: UInt16) {
        var le = v.littleEndian
        withUnsafeBytes(of: &le) { data.append(contentsOf: $0) }
    }

    static func appendLE(_ data: inout Data, _ v: UInt32) {
        var le = v.littleEndian
        withUnsafeBytes(of: &le) { data.append(contentsOf: $0) }
    }

    static func readLE16(_ b: [UInt8], _ o: Int) -> UInt16 {
        UInt16(b[o]) | (UInt16(b[o + 1]) << 8)
    }

    static func readLE32(_ b: [UInt8], _ o: Int) -> UInt32 {
        UInt32(b[o]) | (UInt32(b[o + 1]) << 8) | (UInt32(b[o + 2]) << 16) | (UInt32(b[o + 3]) << 24)
    }
}

enum UsbmuxError: Error, CustomStringConvertible, Sendable {
    case socketFailed(String)
    case refused(Int)
    case badHeader(String)
    case badPayload(String)
    case remoteStatus(op: UInt16, status: Int32, detail: String)
    case notFound
    case ambiguous(Int)

    var description: String {
        switch self {
        case .socketFailed(let msg): return "usbmux: \(msg)"
        case .refused(let num): return "usbmux Connect refused (\(num))"
        case .badHeader(let msg): return "K90M header error: \(msg)"
        case .badPayload(let msg): return "K90M payload error: \(msg)"
        case .remoteStatus(let op, let st, let detail):
            let suffix = detail.isEmpty ? "" : ": \(detail)"
            return "K90M op 0x\(String(op, radix: 16)) errno \(st)\(suffix)"
        case .notFound: return "原生 USB K90 未连接"
        case .ambiguous(let n): return "检测到 \(n) 台 K90，请设置 K90_USBMUX_SERIAL"
        }
    }
}

struct UsbmuxDeviceEntry: Sendable {
    let deviceID: Int
    let serial: String
    let productID: Int
}

/// Pure-POSIX Unix-socket helpers for macOS /var/run/usbmuxd and K90M framing.
enum UsbmuxIO {
    static let defaultSocketPath = "/var/run/usbmuxd"

    static func socketPath() -> String {
        if let custom = ProcessInfo.processInfo.environment["USBMUXD_SOCKET"], !custom.isEmpty {
            return custom
        }
        return defaultSocketPath
    }

    static func connectUnix(_ path: String, timeoutSec: Double) throws -> Int32 {
        let fd = Darwin.socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { throw UsbmuxError.socketFailed("socket() errno \(errno)") }
        var one: Int32 = 1
        _ = setsockopt(fd, SOL_SOCKET, SO_NOSIGPIPE, &one, socklen_t(MemoryLayout<Int32>.size))
        setTimeout(fd, seconds: timeoutSec)

        var addr = sockaddr_un()
        addr.sun_family = sa_family_t(AF_UNIX)
        let utf8 = Array(path.utf8)
        let cap = MemoryLayout.size(ofValue: addr.sun_path)
        guard utf8.count < cap else {
            Darwin.close(fd)
            throw UsbmuxError.socketFailed("socket path too long")
        }
        withUnsafeMutableBytes(of: &addr.sun_path) { raw in
            for (i, byte) in utf8.enumerated() { raw[i] = byte }
            raw[utf8.count] = 0
        }
        let len = socklen_t(MemoryLayout.offset(of: \sockaddr_un.sun_path)! + utf8.count + 1)
        let rc = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { sa in
                Darwin.connect(fd, sa, len)
            }
        }
        if rc != 0 {
            let e = errno
            Darwin.close(fd)
            throw UsbmuxError.socketFailed("connect(\(path)) errno \(e)")
        }
        return fd
    }

    static func setTimeout(_ fd: Int32, seconds: Double) {
        let sec = Int(seconds)
        let usec = Int32((seconds - Double(sec)) * 1_000_000)
        var tv = timeval(tv_sec: sec, tv_usec: usec)
        _ = setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, socklen_t(MemoryLayout<timeval>.size))
        _ = setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, socklen_t(MemoryLayout<timeval>.size))
    }

    static func writeAll(_ fd: Int32, _ data: Data) throws {
        try data.withUnsafeBytes { raw in
            guard let base = raw.baseAddress else { return }
            var sent = 0
            while sent < data.count {
                let n = Darwin.write(fd, base.advanced(by: sent), data.count - sent)
                if n < 0 {
                    if errno == EINTR { continue }
                    throw UsbmuxError.socketFailed("write errno \(errno)")
                }
                if n == 0 { throw UsbmuxError.socketFailed("write EOF") }
                sent += n
            }
        }
    }

    static func readExact(_ fd: Int32, count: Int) throws -> Data {
        if count == 0 { return Data() }
        var data = Data(count: count)
        try data.withUnsafeMutableBytes { raw in
            guard let base = raw.baseAddress else { return }
            var got = 0
            while got < count {
                let n = Darwin.read(fd, base.advanced(by: got), count - got)
                if n < 0 {
                    if errno == EINTR { continue }
                    throw UsbmuxError.socketFailed("read errno \(errno)")
                }
                if n == 0 { throw UsbmuxError.socketFailed("unexpected EOF (\(got)/\(count))") }
                got += n
            }
        }
        return data
    }

    static func usbmuxRPC(_ fd: Int32, payload: [String: Any], tag: UInt32) throws -> [String: Any] {
        let body = try PropertyListSerialization.data(fromPropertyList: payload, format: .xml, options: 0)
        var pkt = Data(capacity: 16 + body.count)
        K90M.appendLE(&pkt, UInt32(16 + body.count))
        K90M.appendLE(&pkt, UInt32(1))
        K90M.appendLE(&pkt, UInt32(8))
        K90M.appendLE(&pkt, tag)
        pkt.append(body)
        try writeAll(fd, pkt)

        let rhdr = try readExact(fd, count: 16)
        let hb = [UInt8](rhdr)
        let rlen = Int(K90M.readLE32(hb, 0))
        guard rlen >= 16, rlen <= 4 * 1024 * 1024 else {
            throw UsbmuxError.badHeader("usbmuxd len \(rlen)")
        }
        let rbody = try readExact(fd, count: rlen - 16)
        guard let dict = try PropertyListSerialization.propertyList(from: rbody, format: nil) as? [String: Any] else {
            throw UsbmuxError.badPayload("usbmuxd response is not a plist dict")
        }
        return dict
    }

    static func listUSBDevices(sockPath: String, timeoutSec: Double = 2.0) throws -> [UsbmuxDeviceEntry] {
        let fd = try connectUnix(sockPath, timeoutSec: timeoutSec)
        defer { Darwin.close(fd) }
        let rsp = try usbmuxRPC(fd, payload: [
            "MessageType": "ListDevices",
            "ProgName": "K90Remote",
            "ClientVersionString": "1.0",
        ], tag: 1)
        let rawList = rsp["DeviceList"] as? [[String: Any]] ?? []
        var out: [UsbmuxDeviceEntry] = []
        for item in rawList {
            guard let devID = item["DeviceID"] as? Int,
                  let props = item["Properties"] as? [String: Any],
                  (props["ConnectionType"] as? String) == "USB" else { continue }
            let serial = props["SerialNumber"] as? String ?? ""
            let pid = props["ProductID"] as? Int ?? 0
            out.append(UsbmuxDeviceEntry(deviceID: devID, serial: serial, productID: pid))
        }
        return out
    }

    static func connectPort(sockPath: String, deviceID: Int, port: UInt16, timeoutSec: Double) throws -> Int32 {
        let fd = try connectUnix(sockPath, timeoutSec: timeoutSec)
        do {
            let rsp = try usbmuxRPC(fd, payload: [
                "MessageType": "Connect",
                "DeviceID": deviceID,
                "PortNumber": Int(port.bigEndian),
                "ProgName": "K90Remote",
                "ClientVersionString": "1.0",
            ], tag: 2)
            let num = rsp["Number"] as? Int ?? -1
            guard num == 0 else { throw UsbmuxError.refused(num) }
            return fd
        } catch {
            Darwin.close(fd)
            throw error
        }
    }

    static func exchange(_ fd: Int32, op: UInt16, payload: Data = Data(), flags: UInt32 = 0) throws -> Data {
        guard payload.count <= K90M.maxReqPayload else {
            throw UsbmuxError.badPayload("request too large: \(payload.count)")
        }
        let hdr = K90M.encodeRequestHeader(op: op, flags: flags, length: UInt32(payload.count))
        try writeAll(fd, hdr)
        if !payload.isEmpty { try writeAll(fd, payload) }
        let rhdr = try readExact(fd, count: 16)
        let (rspOp, status, rlen) = try K90M.decodeResponseHeader(rhdr)
        guard rspOp == op else { throw UsbmuxError.badHeader("unexpected op 0x\(String(rspOp, radix: 16))") }
        guard Int(rlen) <= K90M.maxRspPayload else { throw UsbmuxError.badPayload("response too large: \(rlen)") }
        let body = try readExact(fd, count: Int(rlen))
        if status != 0 {
            let detail = String(decoding: body, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            throw UsbmuxError.remoteStatus(op: op, status: status, detail: detail)
        }
        return body
    }

    private static func normSerial(_ s: String) -> String {
        s.trimmingCharacters(in: .whitespacesAndNewlines).uppercased().replacingOccurrences(of: "-", with: "")
    }

    static func discoverK90(sockPath: String, port: UInt16 = K90M.port,
                            wantedSerial: String? = ProcessInfo.processInfo.environment["K90_USBMUX_SERIAL"],
                            timeoutSec: Double = 1.5) throws -> (device: UsbmuxDeviceEntry, info: [String: String])? {
        let wanted = wantedSerial.flatMap { $0.isEmpty ? nil : normSerial($0) }
        let devices = try listUSBDevices(sockPath: sockPath, timeoutSec: timeoutSec)
        var found: [(UsbmuxDeviceEntry, [String: String])] = []
        for dev in devices {
            if let wanted {
                if normSerial(dev.serial) != wanted { continue }
            } else if dev.productID < K90M.appleIOSPidMin || dev.productID > K90M.appleIOSPidMax {
                continue
            }
            guard let fd = try? connectPort(sockPath: sockPath, deviceID: dev.deviceID, port: port, timeoutSec: timeoutSec) else {
                continue
            }
            defer { Darwin.close(fd) }
            guard let body = try? exchange(fd, op: K90M.opInfo) else { continue }
            let info = K90M.parseInfo(body)
            if info["board"] == "annibale" {
                found.append((dev, info))
            }
        }
        if found.count > 1 { throw UsbmuxError.ambiguous(found.count) }
        return found.first
    }
}

actor UsbmuxTransport: DeviceTransport {
    nonisolated let kind: TransportKind = .usbmux
    nonisolated let maxCommandBytes: Int? = nil
    nonisolated let needsMailboxSpacing: Bool = false
    nonisolated let supportsReturnToLoader: Bool = true

    private let sockPath: String
    private let port: UInt16
    private var activeFd: Int32 = -1
    private var activeDeviceID: Int?

    init(sockPath: String = UsbmuxIO.socketPath(), port: UInt16 = K90M.port) {
        self.sockPath = sockPath
        self.port = port
    }

    deinit {
        if activeFd >= 0 { Darwin.close(activeFd) }
    }

    func closeIdle() async {
        if activeFd >= 0 {
            Darwin.close(activeFd)
            activeFd = -1
        }
        activeDeviceID = nil
    }

    private func ensureConnected(timeoutSec: Double) throws -> Int32 {
        if activeFd >= 0 {
            UsbmuxIO.setTimeout(activeFd, seconds: timeoutSec)
            return activeFd
        }
        guard let hit = try UsbmuxIO.discoverK90(sockPath: sockPath, port: port, timeoutSec: min(timeoutSec, 2.0)) else {
            throw UsbmuxError.notFound
        }
        let fd = try UsbmuxIO.connectPort(sockPath: sockPath, deviceID: hit.device.deviceID, port: port, timeoutSec: timeoutSec)
        activeFd = fd
        activeDeviceID = hit.device.deviceID
        return fd
    }

    private func call(op: UInt16, payload: Data = Data(), flags: UInt32 = 0, timeoutSec: Double = 30.0) throws -> Data {
        for attempt in 0..<2 {
            let hadConn = activeFd >= 0
            let fd = try ensureConnected(timeoutSec: timeoutSec)
            do {
                return try UsbmuxIO.exchange(fd, op: op, payload: payload, flags: flags)
            } catch let err as UsbmuxError {
                if case .remoteStatus = err { throw err }
                if activeFd >= 0 { Darwin.close(activeFd); activeFd = -1 }
                activeDeviceID = nil
                if hadConn && attempt == 0 { continue }
                throw err
            }
        }
        throw UsbmuxError.notFound
    }

    func isAvailable() async throws -> Bool {
        if activeFd >= 0 {
            if (try? call(op: K90M.opInfo, timeoutSec: 2.0)) != nil { return true }
            await closeIdle()
        }
        do {
            return try UsbmuxIO.discoverK90(sockPath: sockPath, port: port, timeoutSec: 1.5) != nil
        } catch let err as UsbmuxError {
            if case .ambiguous = err { throw err }
            return false
        } catch {
            return false
        }
    }

    func isKernelRunning() async -> Bool {
        (try? call(op: K90M.opInfo, timeoutSec: 3.0)) != nil
    }

    func screenshot() async throws -> (CGImage, Geometry) {
        let body = try call(op: K90M.opScreenshot, flags: K90M.flagShotZlib, timeoutSec: 20.0)
        guard body.count >= 24 else { throw UsbmuxError.badPayload("short screenshot header \(body.count)") }
        let hdr = [UInt8](body.prefix(24))
        let width = Int(K90M.readLE32(hdr, 0))
        let height = Int(K90M.readLE32(hdr, 4))
        let stride = Int(K90M.readLE32(hdr, 8))
        let fmtID = K90M.readLE32(hdr, 12)
        let comp = K90M.readLE32(hdr, 16)
        let rawLen = Int(K90M.readLE32(hdr, 20))
        let fmt: String
        switch fmtID {
        case K90M.shotFmtBGRA: fmt = "bgra"
        case K90M.shotFmtL10R: fmt = "l10r"
        default: throw UsbmuxError.badPayload("unknown shot format \(fmtID)")
        }
        let payload = body.dropFirst(24)
        let pixels: Data
        switch comp {
        case K90M.shotCompRaw:
            pixels = Data(payload)
        case K90M.shotCompZlib:
            pixels = try K90M.zlibDecompress(Data(payload), expectedSize: rawLen)
        default:
            throw UsbmuxError.badPayload("unknown shot compression \(comp)")
        }
        let geom = Geometry(width: width, height: height, stride: stride, format: fmt)
        guard pixels.count == rawLen, let image = cgImage(data: pixels, geom: geom) else {
            throw UsbmuxError.badPayload("cannot decode \(width)x\(height) stride=\(stride) bytes=\(pixels.count)")
        }
        return (image, geom)
    }

    func sh(_ line: String) async throws {
        _ = try await command(line)
    }

    func command(_ line: String) async throws -> (lines: [String], status: Int, ms: Int) {
        var req = Data(capacity: 4 + line.utf8.count)
        K90M.appendLE(&req, UInt32(45_000))
        req.append(contentsOf: line.utf8)
        let body = try call(op: K90M.opExec, payload: req, timeoutSec: 55.0)
        guard body.count >= 8 else { throw UsbmuxError.badPayload("short EXEC response \(body.count)") }
        let hdr = [UInt8](body.prefix(8))
        let exitCode = Int(Int32(bitPattern: K90M.readLE32(hdr, 0)))
        let elapsedMs = Int(K90M.readLE32(hdr, 4))
        let text = String(decoding: body.dropFirst(8), as: UTF8.self)
        var lines = text.split(separator: "\n", omittingEmptySubsequences: false).map(String.init)
        if lines.last == "" { lines.removeLast() }
        return (lines, exitCode, elapsedMs)
    }

    func pushFile(_ data: Data, to remotePath: String, mode: UInt32) async throws {
        let pathBytes = Array(remotePath.utf8)
        guard !pathBytes.isEmpty, pathBytes.count <= Int(UInt16.max), !pathBytes.contains(0) else {
            throw UsbmuxError.badPayload("invalid remote path \(remotePath)")
        }
        var offset = 0
        var first = true
        while first || offset < data.count {
            let end = min(data.count, offset + K90M.pushChunkBytes)
            let chunk = data.subdata(in: offset..<end)
            let crc = K90M.crc32IEEE(chunk)
            var req = Data(capacity: 20 + pathBytes.count + chunk.count)
            K90M.appendLE(&req, mode & 0xFFFF)
            K90M.appendLE(&req, UInt32(0)) // uid=root
            K90M.appendLE(&req, UInt32(0)) // gid=wheel
            K90M.appendLE(&req, crc)
            K90M.appendLE(&req, UInt16(pathBytes.count))
            K90M.appendLE(&req, UInt16(0))
            req.append(contentsOf: pathBytes)
            req.append(chunk)
            let flags: UInt32 = first ? 0 : K90M.flagPushAppend
            _ = try call(op: K90M.opPush, payload: req, flags: flags, timeoutSec: 120.0)
            offset = end
            first = false
        }
    }

    func returnToLoader() async throws {
        _ = try call(op: K90M.opReturnLoader, timeoutSec: 15.0)
        await closeIdle()
    }
}
