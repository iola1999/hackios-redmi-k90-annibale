/*
 * Keeps the window sized so the SwiftUI layout rect — the region PadView
 * actually occupies, which is the content rect minus the toolbar strip — always
 * matches the scanout aspect. NSWindow.contentAspectRatio cannot express that:
 * it proportions the whole content area including the toolbar overlap, which is
 * exactly where the black bars came from. The delegate snaps every interactive
 * resize in flight; orientation flips call fit() to re-center the window on the
 * new ratio.
 */
import AppKit

@MainActor
final class WindowAspect: NSObject, NSWindowDelegate {
    /// width / height of the scanout; flips with device orientation.
    var ratio = 1156.0 / 2510.0 {
        didSet { if ratio != oldValue, let window { fit(window) } }
    }

    private weak var window: NSWindow?

    /// Toolbar overlap: content height minus layout height, measured live.
    private func chromeHeight(_ window: NSWindow) -> CGFloat {
        let content = window.contentRect(forFrameRect: window.frame).height
        return max(0, content - window.contentLayoutRect.height)
    }

    func attach(_ window: NSWindow) {
        self.window = window
        window.delegate = self
        fit(window)
    }

    /// Resize the window so the layout rect matches the ratio. The window keeps
    /// its area — preserving height alone would fling a landscape window off
    /// the screen sides — and the result is capped to the visible frame.
    func fit(_ window: NSWindow) {
        let chrome = chromeHeight(window)
        let current = window.contentRect(forFrameRect: window.frame).size
        let area = current.width * (current.height - chrome)
        var layoutH = (area / ratio).squareRoot()
        var layoutW = layoutH * ratio
        if let screen = window.screen ?? NSScreen.main {
            let cap = screen.visibleFrame.size
            let scale = min(1, cap.width * 0.92 / layoutW, (cap.height - chrome) * 0.92 / layoutH)
            layoutW *= scale
            layoutH *= scale
        }
        let content = NSSize(width: layoutW, height: layoutH + chrome)
        let target = window.frameRect(forContentRect: CGRect(origin: .zero, size: content)).size
        var frame = window.frame
        frame.size = target
        window.setFrame(frame, display: true, animate: false)
    }

    func windowWillResize(_ sender: NSWindow, to frameSize: NSSize) -> NSSize {
        let chrome = chromeHeight(sender)
        let current = sender.contentRect(forFrameRect: sender.frame).size
        var proposed = sender.contentRect(forFrameRect: CGRect(origin: .zero, size: frameSize)).size
        // Width drives whenever it is moving — including every corner drag — and
        // height only when the drag is purely vertical. Comparing the two deltas
        // flip-flops the driver on noise, which was the corner-resize flicker.
        if abs(proposed.width - current.width) < 0.5 {
            proposed.width = (proposed.height - chrome) * ratio
        } else {
            proposed.height = proposed.width / ratio + chrome
        }
        return sender.frameRect(forContentRect: CGRect(origin: .zero, size: proposed)).size
    }
}
