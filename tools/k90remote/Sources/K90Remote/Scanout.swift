/*
 * Scanout geometry and pixel decode, ported from tools/k90auto/shotraw.py:
 * `getvar screen` prints "width height stride bgra|l10r"; bgra is BGRA8888,
 * l10r is packed BGR10A2. KNOWN_SIZES covers the same three shapes when the
 * getvar reply is missing or unparsable.
 */
import CoreGraphics
import Foundation

struct Geometry {
    var width: Int, height: Int, stride: Int, format: String
}

func parseGeometry(_ text: String, byteCount: Int) -> Geometry {
    if let match = text.range(of: #"(?:^|\n)\s*(?:screen:\s*)?(\d+)\s+(\d+)\s+(\d+)(?:\s+(bgra|l10r))?"#,
                              options: .regularExpression) {
        let parts = text[match].split(whereSeparator: { $0 == " " || $0 == "\n" || $0 == ":" })
            .compactMap { Int($0) }
        let fmt = text[match].contains("l10r") ? "l10r" : "bgra"
        if parts.count >= 3, parts[0] > 0, parts[2] >= parts[0] * 4, parts[1] * parts[2] == byteCount {
            return Geometry(width: parts[0], height: parts[1], stride: parts[2], format: fmt)
        }
    }
    switch byteCount {
    case 1156 * 2510 * 4: return Geometry(width: 1156, height: 2510, stride: 1156 * 4, format: "bgra")
    case 2622 * 4864:     return Geometry(width: 1206, height: 2622, stride: 4864, format: "bgra")
    case 1206 * 2622 * 4: return Geometry(width: 1206, height: 2622, stride: 1206 * 4, format: "bgra")
    default:              return Geometry(width: 0, height: 0, stride: 0, format: "")
    }
}

func cgImage(data: Data, geom: Geometry) -> CGImage? {
    guard geom.width > 0, geom.height > 0, data.count == geom.stride * geom.height else { return nil }
    if geom.format == "bgra" {
        guard let provider = CGDataProvider(data: data as CFData) else { return nil }
        let info = CGBitmapInfo.byteOrder32Little.rawValue | CGImageAlphaInfo.premultipliedFirst.rawValue
        return CGImage(width: geom.width, height: geom.height, bitsPerComponent: 8, bitsPerPixel: 32,
                       bytesPerRow: geom.stride, space: CGColorSpaceCreateDeviceRGB(),
                       bitmapInfo: CGBitmapInfo(rawValue: info), provider: provider,
                       decode: nil, shouldInterpolate: false, intent: .defaultIntent)
    }
    // l10r: little-endian u32, b in bits 0-9, g in 10-19, r in 20-29 → 8-bit RGB rows.
    var rgb = [UInt8](repeating: 0, count: geom.width * geom.height * 3)
    data.withUnsafeBytes { raw in
        let src = raw.bindMemory(to: UInt8.self)
        for y in 0..<geom.height {
            let row = y * geom.stride
            for x in 0..<geom.width {
                let p = row + x * 4
                let v = UInt32(src[p]) | UInt32(src[p + 1]) << 8 | UInt32(src[p + 2]) << 16 | UInt32(src[p + 3]) << 24
                let o = (y * geom.width + x) * 3
                rgb[o]     = UInt8(((v >> 20 & 0x3FF) * 255 + 511) / 1023)
                rgb[o + 1] = UInt8(((v >> 10 & 0x3FF) * 255 + 511) / 1023)
                rgb[o + 2] = UInt8(((v & 0x3FF) * 255 + 511) / 1023)
            }
        }
    }
    guard let provider = CGDataProvider(data: Data(rgb) as CFData) else { return nil }
    return CGImage(width: geom.width, height: geom.height, bitsPerComponent: 8, bitsPerPixel: 24,
                   bytesPerRow: geom.width * 3, space: CGColorSpaceCreateDeviceRGB(),
                   bitmapInfo: CGBitmapInfo(rawValue: CGImageAlphaInfo.none.rawValue), provider: provider,
                   decode: nil, shouldInterpolate: false, intent: .defaultIntent)
}
