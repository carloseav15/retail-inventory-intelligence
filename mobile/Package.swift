// swift-tools-version: 6.0
import PackageDescription
let package = Package(
    name: "InventoryIQ",
    platforms: [.macOS(.v14), .iOS(.v17)],
    targets: [
        .target(name: "Counter"),
        .executableTarget(name: "InventoryIQ", dependencies: ["Counter"]),
        .testTarget(name: "CounterTests", dependencies: ["Counter"])
    ])
