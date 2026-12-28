// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "K90Remote",
    platforms: [.macOS(.v15)],
    dependencies: [
        .package(url: "https://github.com/swiftlang/swift-subprocess.git", exact: "1.0.3"),
    ],
    targets: [
        .executableTarget(
            name: "K90Remote",
            dependencies: [
                .product(name: "Subprocess", package: "swift-subprocess"),
            ]
        ),
        .testTarget(
            name: "K90RemoteTests",
            dependencies: ["K90Remote"]
        ),
    ]
)
