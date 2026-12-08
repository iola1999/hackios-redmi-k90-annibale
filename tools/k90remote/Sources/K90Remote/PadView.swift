/*
 * The touch surface behind the image: aspect-fits the frame inside its bounds
 * (black elsewhere) and turns mouse gestures into fractional callbacks — click
 * is tap, drag is swipe, a stationary press past 0.55 s is hold. The view keeps
 * the default unmirrored coordinates (y up) so CGContext.draw renders the
 * scanout right side up; fraction() maps back to top-left-origin shares.
 */
import AppKit
import SwiftUI

final class PadView: NSView {
    var image: CGImage? { didSet { needsDisplay = true } }
    /// Presentation rotation: the buffer arrives portrait with landscape apps
    /// composited into it turned 90° counterclockwise; true draws it rotated
    /// back — clockwise — so landscape content reads upright.
    var rotated = false { didSet { needsDisplay = true } }
    /// landscapeLeft content is mirrored against landscapeRight: the touch
    /// transform reverses with the correction rotation.
    var mirrored = false { didSet { needsDisplay = true } }
    /// Presentation angle in radians, animated by the model in lockstep with
    /// the window's shape morph — PadView only draws what it is told.
    var angle: CGFloat = 0 { didSet { needsDisplay = true } }

    var onTap: ((Double, Double) -> Void)?
    var onSwipe: ((Double, Double, Double, Double, Int) -> Void)?
    var onHold: ((Double, Double, Int) -> Void)?
    var onInteract: ((Bool) -> Void)?
    /// The window this view lands in — the one the aspect lock must govern.
    var onWindow: ((NSWindow) -> Void)?

    override var acceptsFirstResponder: Bool { true }

    override func viewDidMoveToWindow() {
        super.viewDidMoveToWindow()
        if let window { onWindow?(window) }
    }

    private var down: (at: CGPoint, time: Date)?
    private var dragging = false

    private func imageRect() -> CGRect {
        guard let image = image else { return .zero }
        // Rotated presentation swaps the displayed width and height.
        let iw = CGFloat(rotated ? image.height : image.width)
        let ih = CGFloat(rotated ? image.width : image.height)
        let scale = min(bounds.width / iw, bounds.height / ih)
        let size = NSSize(width: iw * scale, height: ih * scale)
        return CGRect(x: (bounds.width - size.width) / 2, y: (bounds.height - size.height) / 2,
                      width: size.width, height: size.height)
    }

    /// Point → (x, y) as fractions of the panel-native scanout measured from
    /// its top-left — the space anntouch always speaks. In rotated presentation
    /// the display is the buffer turned 90° counterclockwise, so a display
    /// fraction (dx, dy) is buffer fraction (1 − dy, dx).
    private func fraction(_ point: CGPoint) -> (Double, Double)? {
        let rect = imageRect()
        guard rect.contains(point) else { return nil }
        let dx = Double((point.x - rect.minX) / rect.width)
        let dy = Double(1 - (point.y - rect.minY) / rect.height)
        if !rotated { return (dx, dy) }
        // landscapeRight: display is the buffer turned counterclockwise, so
        // buffer = (1 − dy, dx); landscapeLeft mirrors both axes of the turn.
        return mirrored ? (dy, 1 - dx) : (1 - dy, dx)
    }

    override func draw(_ dirty: NSRect) {
        NSColor.black.setFill()
        dirty.fill()
        guard let image = image, let ctx = NSGraphicsContext.current?.cgContext else { return }
        let iw = CGFloat(image.width), ih = CGFloat(image.height)
        // Cover-fit the bounding box of the rotating frame: at rest, cover and
        // contain coincide because the window matches the aspect exactly;
        // mid-turn the picture zooms slightly and crops instead of ever
        // showing black triangles, which is what makes the sweep look real.
        let c = abs(cos(angle)), sn = abs(sin(angle))
        let boxW = iw * c + ih * sn
        let boxH = iw * sn + ih * c
        let scale = max(bounds.width / boxW, bounds.height / boxH)
        ctx.saveGState()
        ctx.translateBy(x: bounds.midX, y: bounds.midY)
        ctx.rotate(by: angle)
        let size = CGSize(width: iw * scale, height: ih * scale)
        ctx.draw(image, in: CGRect(x: -size.width / 2, y: -size.height / 2,
                                   width: size.width, height: size.height))
        ctx.restoreGState()
    }

    override func mouseDown(with event: NSEvent) {
        let at = convert(event.locationInWindow, from: nil)
        guard fraction(at) != nil else { return }
        down = (at, Date())
        dragging = false
        onInteract?(true)
    }

    override func mouseDragged(with event: NSEvent) {
        guard let start = down else { return }
        let at = convert(event.locationInWindow, from: nil)
        // Latch the drag only past the tap threshold — otherwise a click with a
        // few pixels of jitter becomes a zero-length swipe instead of a tap.
        if !dragging, hypot(at.x - start.at.x, at.y - start.at.y) > 12 {
            dragging = true
        }
    }

    override func mouseUp(with event: NSEvent) {
        defer { onInteract?(false) }
        guard let start = down else { return }
        down = nil
        let up = convert(event.locationInWindow, from: nil)
        guard let (x0, y0) = fraction(start.at), let (x1, y1) = fraction(up) else { return }
        let ms = max(0, Int(-start.time.timeIntervalSinceNow * 1000))
        let dist = hypot(up.x - start.at.x, up.y - start.at.y)
        if dist > 12 || dragging {
            onSwipe?(x0, y0, x1, y1, max(ms, 40))
        } else if ms >= 550 {
            onHold?(x0, y0, ms)
        } else {
            onTap?(x0, y0)
        }
    }
}

struct ScreenView: NSViewRepresentable {
    let image: CGImage?
    let rotated: Bool
    let mirrored: Bool
    let angle: CGFloat
    let onTap: (Double, Double) -> Void
    let onSwipe: (Double, Double, Double, Double, Int) -> Void
    let onHold: (Double, Double, Int) -> Void
    let onInteract: (Bool) -> Void
    let onWindow: (NSWindow) -> Void

    func makeNSView(context: Context) -> PadView {
        let view = PadView()
        view.onTap = onTap
        view.onSwipe = onSwipe
        view.onHold = onHold
        view.onInteract = onInteract
        view.onWindow = onWindow
        return view
    }

    func updateNSView(_ view: PadView, context: Context) {
        view.image = image
        view.rotated = rotated
        view.mirrored = mirrored
        view.angle = angle
    }
}
