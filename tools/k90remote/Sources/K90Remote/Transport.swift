/*
 * Transport abstraction for K90Remote: supports both xnuloader Fastboot
 * (USB loader channel) and Native USB (macOS /var/run/usbmuxd -> K90M v1
 * on-demand daemon on device 127.0.0.1:29090).
 */
import CoreGraphics
import Foundation

enum TransportKind: String, Sendable, Equatable {
    case fastboot = "Fastboot"
    case usbmux = "原生 USB"
}

protocol DeviceTransport: Sendable {
    var kind: TransportKind { get }
    var maxCommandBytes: Int? { get }
    var needsMailboxSpacing: Bool { get }
    var supportsReturnToLoader: Bool { get }

    func isAvailable() async throws -> Bool
    func screenshot() async throws -> (CGImage, Geometry)
    func sh(_ line: String) async throws
    func command(_ line: String) async throws -> (lines: [String], status: Int, ms: Int)
    func pushFile(_ data: Data, to remotePath: String, mode: UInt32) async throws
    func isKernelRunning() async -> Bool
    func returnToLoader() async throws
    func closeIdle() async
}
