import AppKit
import SwiftUI

@main
struct K90RemoteApp: App {
    init() {
        NSApplication.shared.setActivationPolicy(.regular)
    }

    var body: some Scene {
        WindowGroup("K90 Remote") {
            ContentView()
        }
        .windowResizability(.contentMinSize)
        .defaultSize(width: 377, height: 820)
    }
}
