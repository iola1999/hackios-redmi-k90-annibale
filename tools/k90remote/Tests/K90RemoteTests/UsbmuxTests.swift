import AppKit
import Darwin
import Foundation
import Testing
import zlib
@testable import K90Remote

private final class MockMuxServer: @unchecked Sendable {
    let sockPath: String
    private let listenFd: Int32
    private let queue = DispatchQueue(label: "k90remote.test.mockmux")
    private let lock = NSLock()
    private var stop = false
    private(set) var closedConnections = 0
    private(set) var pushedFiles: [String: Data] = [:]
    private(set) var returnLoaderCount = 0

    init(sockPath: String) throws {
        self.sockPath = sockPath
        unlink(sockPath)
        let fd = Darwin.socket(AF_UNIX, SOCK_STREAM, 0)
        guard fd >= 0 else { throw UsbmuxError.socketFailed("mock socket") }
        var addr = sockaddr_un()
        addr.sun_family = sa_family_t(AF_UNIX)
        let bytes = Array(sockPath.utf8)
        withUnsafeMutableBytes(of: &addr.sun_path) { raw in
            for (i, b) in bytes.enumerated() { raw[i] = b }
            raw[bytes.count] = 0
        }
        let len = socklen_t(MemoryLayout.offset(of: \sockaddr_un.sun_path)! + bytes.count + 1)
        let brc = withUnsafePointer(to: &addr) { ptr in
            ptr.withMemoryRebound(to: sockaddr.self, capacity: 1) { Darwin.bind(fd, $0, len) }
        }
        guard brc == 0, Darwin.listen(fd, 16) == 0 else {
            Darwin.close(fd)
            throw UsbmuxError.socketFailed("mock bind/listen")
        }
        self.listenFd = fd
        queue.async { [weak self] in self?.acceptLoop() }
    }

    func shutdown() {
        lock.withLock { stop = true }
        Darwin.close(listenFd)
        unlink(sockPath)
    }

    private func acceptLoop() {
        while !lock.withLock({ stop }) {
            let client = Darwin.accept(listenFd, nil, nil)
            if client < 0 { break }
            DispatchQueue.global().async { [weak self] in
                self?.handle(client)
            }
        }
    }

    private func sendMux(_ fd: Int32, tag: UInt32, dict: [String: Any]) throws {
        let body = try PropertyListSerialization.data(fromPropertyList: dict, format: .xml, options: 0)
        var pkt = Data(capacity: 16 + body.count)
        K90M.appendLE(&pkt, UInt32(16 + body.count))
        K90M.appendLE(&pkt, UInt32(1))
        K90M.appendLE(&pkt, UInt32(8))
        K90M.appendLE(&pkt, tag)
        pkt.append(body)
        try UsbmuxIO.writeAll(fd, pkt)
    }

    private func handle(_ fd: Int32) {
        defer {
            Darwin.close(fd)
            lock.withLock { closedConnections += 1 }
        }
        UsbmuxIO.setTimeout(fd, seconds: 5.0)
        guard let hdr = try? UsbmuxIO.readExact(fd, count: 16) else { return }
        let hb = [UInt8](hdr)
        let rlen = Int(K90M.readLE32(hb, 0))
        let tag = K90M.readLE32(hb, 12)
        guard rlen >= 16,
              let body = try? UsbmuxIO.readExact(fd, count: rlen - 16),
              let req = try? PropertyListSerialization.propertyList(from: body, format: nil) as? [String: Any],
              let mtype = req["MessageType"] as? String else { return }

        if mtype == "ListDevices" {
            let devs: [[String: Any]] = [
                [
                    "DeviceID": 10,
                    "Properties": ["ConnectionType": "USB", "ProductID": 0x12A8, "SerialNumber": "IPHONE-REAL"],
                ],
                [
                    "DeviceID": 20,
                    "Properties": ["ConnectionType": "USB", "ProductID": 0x12A8, "SerialNumber": "K90-SWIFT-1"],
                ],
            ]
            try? sendMux(fd, tag: tag, dict: ["DeviceList": devs])
            return
        }
        if mtype == "Connect" {
            let devID = req["DeviceID"] as? Int ?? -1
            let rawPort = UInt16(truncatingIfNeeded: req["PortNumber"] as? Int ?? 0)
            let port = UInt16(bigEndian: rawPort)
            guard devID == 20, port == K90M.port else {
                try? sendMux(fd, tag: tag, dict: ["MessageType": "Result", "Number": 3])
                return
            }
            guard (try? sendMux(fd, tag: tag, dict: ["MessageType": "Result", "Number": 0])) != nil else { return }
            serveK90M(fd)
        }
    }

    private func serveK90M(_ fd: Int32) {
        while true {
            guard let hdr = try? UsbmuxIO.readExact(fd, count: 16) else { return }
            let hb = [UInt8](hdr)
            let op = K90M.readLE16(hb, 6)
            let flags = K90M.readLE32(hb, 8)
            let plen = Int(K90M.readLE32(hb, 12))
            guard let payload = try? UsbmuxIO.readExact(fd, count: plen) else { return }

            var status: Int32 = 0
            var rsp = Data()
            switch op {
            case K90M.opInfo:
                rsp = Data("board=annibale\nosversion=23G90\nprotocol=1\n".utf8)
            case K90M.opExec:
                let cmd = String(decoding: payload.dropFirst(4), as: UTF8.self)
                K90M.appendLE(&rsp, UInt32(0))
                K90M.appendLE(&rsp, UInt32(5))
                rsp.append(Data("ok:\(cmd)\n".utf8))
            case K90M.opScreenshot:
                let w: UInt32 = 4, h: UInt32 = 4, stride: UInt32 = 16
                let pixels = Data((0..<64).map { UInt8(($0 * 7) & 0xFF) })
                let useZlib = (flags & K90M.flagShotZlib) != 0
                var body = pixels
                if useZlib {
                    var destLen = compressBound(uLong(pixels.count))
                    var comp = Data(count: Int(destLen))
                    _ = comp.withUnsafeMutableBytes { dst in
                        pixels.withUnsafeBytes { src in
                            compress2(dst.baseAddress!.assumingMemoryBound(to: Bytef.self),
                                      &destLen,
                                      src.baseAddress!.assumingMemoryBound(to: Bytef.self),
                                      uLong(pixels.count), 1)
                        }
                    }
                    body = comp.prefix(Int(destLen))
                }
                K90M.appendLE(&rsp, w)
                K90M.appendLE(&rsp, h)
                K90M.appendLE(&rsp, stride)
                K90M.appendLE(&rsp, K90M.shotFmtBGRA)
                K90M.appendLE(&rsp, useZlib ? K90M.shotCompZlib : K90M.shotCompRaw)
                K90M.appendLE(&rsp, UInt32(pixels.count))
                rsp.append(body)
            case K90M.opPush:
                let pb = [UInt8](payload)
                let crc = K90M.readLE32(pb, 12)
                let pathLen = Int(K90M.readLE16(pb, 16))
                let path = String(decoding: payload[20..<(20 + pathLen)], as: UTF8.self)
                let content = payload.dropFirst(20 + pathLen)
                if K90M.crc32IEEE(Data(content)) != crc {
                    status = EILSEQ
                } else {
                    lock.withLock { pushedFiles[path] = Data(content) }
                }
            case K90M.opReturnLoader:
                lock.withLock { returnLoaderCount += 1 }
            default:
                status = ENOTSUP
            }

            var rhdr = Data(capacity: 16)
            rhdr.append(contentsOf: K90M.magic)
            K90M.appendLE(&rhdr, K90M.version)
            K90M.appendLE(&rhdr, op)
            K90M.appendLE(&rhdr, UInt32(bitPattern: status))
            K90M.appendLE(&rhdr, UInt32(rsp.count))
            guard (try? UsbmuxIO.writeAll(fd, rhdr)) != nil else { return }
            if !rsp.isEmpty, (try? UsbmuxIO.writeAll(fd, rsp)) == nil { return }
        }
    }
}

@Test func k90mHeaderAndZlibCodec() throws {
    let req = K90M.encodeRequestHeader(op: K90M.opScreenshot, flags: K90M.flagShotZlib, length: 0)
    #expect(req.count == 16)
    var rsp = Data()
    rsp.append(contentsOf: K90M.magic)
    K90M.appendLE(&rsp, K90M.version)
    K90M.appendLE(&rsp, K90M.opScreenshot)
    K90M.appendLE(&rsp, UInt32(0))
    K90M.appendLE(&rsp, UInt32(128))
    let decoded = try K90M.decodeResponseHeader(rsp)
    #expect(decoded.op == K90M.opScreenshot)
    #expect(decoded.status == 0)
    #expect(decoded.length == 128)

    let info = K90M.parseInfo(Data("board=annibale\nannibale_usb=1\n".utf8))
    #expect(info["board"] == "annibale")
    #expect(info["annibale_usb"] == "1")
}

@Test func usbmuxTransportRoundTrip() async throws {
    let sockPath = "/tmp/k90remote-test-\(UUID().uuidString).sock"
    let server = try MockMuxServer(sockPath: sockPath)
    defer { server.shutdown() }

    let transport = UsbmuxTransport(sockPath: sockPath)
    #expect(try await transport.isAvailable())
    let (img, geom) = try await transport.screenshot()
    #expect(img.width == 4 && img.height == 4)
    #expect(geom.format == "bgra")

    let longCmd = "echo " + String(repeating: "Z", count: 180)
    let reply = try await transport.command(longCmd)
    #expect(reply.status == 0)
    #expect(reply.lines == ["ok:\(longCmd)"])

    let bin = Data([0xCF, 0xFA, 0xED, 0xFE, 0x01, 0x02])
    try await transport.pushFile(bin, to: "/private/var/tmp/orientpush/orientprobe", mode: 0o755)
    #expect(server.pushedFiles["/private/var/tmp/orientpush/orientprobe"] == bin)

    try await transport.returnToLoader()
    #expect(server.returnLoaderCount == 1)
    await transport.closeIdle()
    try await Task.sleep(for: .milliseconds(50))
    #expect(server.closedConnections >= 2)
}

@Test(.enabled(if: ProcessInfo.processInfo.environment["K90_LIVE_USBMUX"] == "1"))
func liveUsbmuxTransportAcceptance() async throws {
    let transport = UsbmuxTransport()
    defer { Task { await transport.closeIdle() } }

    #expect(try await transport.isAvailable())
    let (img, geom) = try await transport.screenshot()
    #expect(img.width > 0 && img.height > 0 && geom.stride >= img.width * 4)
    if let cfData = img.dataProvider?.data {
        let raw = cfData as Data
        var nonZero = 0
        let step = max(1, raw.count / 4096)
        for i in stride(from: 0, to: raw.count, by: step) where raw[i] != 0 {
            nonZero += 1
        }
        #expect(nonZero > 0)
    }
    if let pngPath = ProcessInfo.processInfo.environment["K90_LIVE_PNG"], !pngPath.isEmpty {
        let rep = NSBitmapImageRep(cgImage: img)
        let png = try #require(rep.representation(using: .png, properties: [:]))
        try png.write(to: URL(fileURLWithPath: pngPath), options: .atomic)
    }

    let reply = try await transport.command("sysctl kern.annibale.fb_pcc")
    #expect(reply.status == 0)
    #expect(reply.lines.joined(separator: "\n").contains("kern.annibale.fb_pcc"))
    await transport.closeIdle()
}
