// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "K90Remote",
    platforms: [.macOS(.v15)],
    dependencies: [
        .package(url: "https://github.com/swiftlang/swift-subprocess.git", exact: "1.0.3"),
        .package(url: "https://github.com/apple/swift-system.git", from: "1.9.0"),
    ],
    targets: [
        .executableTarget(
            name: "K90Remote",
            dependencies: [
                .product(name: "Subprocess", package: "swift-subprocess"),
                .product(name: "SystemPackage", package: "swift-system"),
            ]
        )
    ]
)
