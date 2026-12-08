import AppKit
import SwiftUI

@main
struct K90RemoteApp: App {
    init() {
        NSApplication.shared.setActivationPolicy(.regular)
    }

    var body: some Scene {
        // One window, one op chain: a WindowGroup would let ⌘N open a second
        // window polling the device in parallel. Closing it quits the app.
        Window("K90 Remote", id: "main") {
            ContentView()
        }
        .windowResizability(.contentMinSize)
        .defaultSize(width: 377, height: 820)
    }
}
