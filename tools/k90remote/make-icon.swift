/*
 * Renders the K90Remote app icon into an .iconset directory: a blue-gradient
 * squircle carrying a white phone glyph with a tap ripple on its screen. Run:
 *   swift make-icon.swift <output.iconset>
 * then package with `iconutil -c icns`.
 */
import CoreGraphics
import Foundation
import ImageIO

func render(_ px: Int) -> CGImage? {
    let size = CGFloat(px)
    guard let ctx = CGContext(data: nil, width: px, height: px, bitsPerComponent: 8,
                              bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                              bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
    else { return nil }

    // Squircle-ish plate, inset to the macOS icon grid margins.
    let inset = size * 0.10
    let plate = CGRect(x: inset, y: inset, width: size - inset * 2, height: size - inset * 2)
    let radius = plate.width * 0.235
    let platePath = CGPath(roundedRect: plate, cornerWidth: radius, cornerHeight: radius, transform: nil)

    ctx.saveGState()
    ctx.addPath(platePath)
    ctx.clip()
    let gradient = CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(),
                              colors: [CGColor(red: 0.23, green: 0.42, blue: 0.95, alpha: 1),
                                       CGColor(red: 0.05, green: 0.13, blue: 0.45, alpha: 1)] as CFArray,
                              locations: [0, 1])!
    ctx.drawLinearGradient(gradient,
                           start: CGPoint(x: plate.midX, y: plate.maxY),
                           end: CGPoint(x: plate.midX, y: plate.minY),
                           options: [])
    ctx.restoreGState()

    // Hairline top sheen so the plate reads as glass rather than flat fill.
    ctx.saveGState()
    ctx.addPath(platePath)
    ctx.clip()
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 0.08))
    ctx.fill(CGRect(x: plate.minX, y: plate.midY, width: plate.width, height: plate.height / 2))
    ctx.restoreGState()

    // Phone glyph: white stroked portrait rounded rect, centered.
    let phoneW = plate.width * 0.34
    let phoneH = plate.height * 0.58
    let phone = CGRect(x: plate.midX - phoneW / 2, y: plate.midY - phoneH / 2,
                       width: phoneW, height: phoneH)
    let phonePath = CGPath(roundedRect: phone, cornerWidth: phoneW * 0.22, cornerHeight: phoneW * 0.22, transform: nil)
    ctx.setStrokeColor(CGColor(red: 1, green: 1, blue: 1, alpha: 0.96))
    ctx.setLineWidth(plate.width * 0.028)
    ctx.addPath(phonePath)
    ctx.strokePath()

    // Screen fill inside the glyph.
    let screenInset = plate.width * 0.045
    let screen = phone.insetBy(dx: screenInset, dy: screenInset)
    let screenPath = CGPath(roundedRect: screen, cornerWidth: phoneW * 0.12, cornerHeight: phoneW * 0.12, transform: nil)
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 0.22))
    ctx.addPath(screenPath)
    ctx.fillPath()

    // Tap ripple on the screen: two concentric translucent rings, upper-right.
    let rippleCenter = CGPoint(x: screen.midX + screen.width * 0.14, y: screen.midY + screen.height * 0.10)
    for (r, a) in [(0.13, 0.9), (0.23, 0.45)] as [(CGFloat, CGFloat)] {
        ctx.setStrokeColor(CGColor(red: 1, green: 1, blue: 1, alpha: a))
        ctx.setLineWidth(plate.width * 0.02)
        ctx.addEllipse(in: CGRect(x: rippleCenter.x - screen.width * r, y: rippleCenter.y - screen.width * r,
                                  width: screen.width * r * 2, height: screen.width * r * 2))
        ctx.strokePath()
    }
    ctx.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 0.95))
    let dot = screen.width * 0.075
    ctx.addEllipse(in: CGRect(x: rippleCenter.x - dot / 2, y: rippleCenter.y - dot / 2, width: dot, height: dot))
    ctx.fillPath()

    return ctx.makeImage()
}

let out = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "AppIcon.iconset"
try? FileManager.default.removeItem(atPath: out)
try! FileManager.default.createDirectory(atPath: out, withIntermediateDirectories: true)

// iconutil expects these exact file names and pixel sizes.
let entries: [(String, Int)] = [
    ("icon_16x16.png", 16),
    ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32),
    ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128),
    ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256),
    ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512),
    ("icon_512x512@2x.png", 1024),
]
for (name, px) in entries {
    guard let image = render(px) else { fputs("render \(px) failed\n", stderr); continue }
    let url = URL(fileURLWithPath: out + "/" + name) as CFURL
    guard let dest = CGImageDestinationCreateWithURL(url, "public.png" as CFString, 1, nil) else { continue }
    CGImageDestinationAddImage(dest, image, nil)
    CGImageDestinationFinalize(dest)
}
print("iconset → \(out)")
