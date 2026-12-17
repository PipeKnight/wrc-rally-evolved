import AppKit
import Foundation

// Start the shell driver without passing the player's file name through a shell command.
let bundle = Bundle.main
let title = bundle.object(forInfoDictionaryKey: "CFBundleName") as! String
let version = bundle.object(forInfoDictionaryKey: "CFBundleShortVersionString") as! String
let args = Array(CommandLine.arguments.dropFirst())
if args == ["--version"] {
    print("\(title) \(version)")
    exit(0)
}

let fm = FileManager.default
let data = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
    .appendingPathComponent(bundle.bundleIdentifier!)
let gui = args.isEmpty
func show(_ message: String) {
    if gui {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = message
        alert.runModal()
    } else {
        FileHandle.standardError.write(Data((message + "\n").utf8))
    }
}
if gui {
    NSApplication.shared.setActivationPolicy(.regular)
    NSApp.activate(ignoringOtherApps: true)
}
let process = Process()
let resources = bundle.resourceURL!
var env = ProcessInfo.processInfo.environment
env["PATH"] = resources.path + "/tools:/opt/homebrew/opt/coreutils/libexec/gnubin:/opt/homebrew/opt/gnu-sed/libexec/gnubin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
env["CC"] = "/usr/bin/clang"
env["CXX"] = "/usr/bin/clang++"
let bash = "/opt/homebrew/bin/bash"
let required = [bash, "/opt/homebrew/bin/ninja", "/opt/homebrew/bin/cmake",
                "/opt/homebrew/opt/coreutils/libexec/gnubin/sha256sum",
                "/opt/homebrew/opt/gnu-sed/libexec/gnubin/sed"]
if !required.allSatisfy({ fm.isExecutableFile(atPath: $0) }) {
    show("Install the Xcode command line tools and run this in Terminal with Homebrew installed.\n\nbrew install bash coreutils gnu-sed cmake ninja sdl2 pkgconf python")
    exit(3)
}
process.executableURL = URL(fileURLWithPath: bash)
process.environment = env
let log = data.appendingPathComponent("setup.log")
do {
    var options = args
    if gui {
        let picker = NSOpenPanel()
        picker.title = "Choose your PS2 disc image"
        picker.allowsMultipleSelection = false
        guard picker.runModal() == .OK, let disc = picker.url else { exit(0) }
        options = ["--disc", disc.path]
    }
    if !options.contains("--data-dir") {
        options += ["--data-dir", data.path]
    }
    try fm.createDirectory(at: data, withIntermediateDirectories: true)
    if gui {
        try Data().write(to: log, options: .atomic)
        let handle = try FileHandle(forWritingTo: log)
        process.standardOutput = handle
        process.standardError = handle
        process.currentDirectoryURL = data
    }
    process.arguments = [resources.appendingPathComponent("AppRun").path] + options
    try process.run()
    if gui {
        let panel = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 440, height: 72),
                             styleMask: [.titled, .miniaturizable], backing: .buffered, defer: false)
        panel.title = title
        let label = NSTextField(labelWithString: "Preparing or running the game. First setup can take several minutes.")
        label.frame = NSRect(x: 10, y: 22, width: 420, height: 26)
        label.font = NSFont.systemFont(ofSize: 12)
        panel.contentView?.addSubview(label)
        panel.center()
        panel.orderFront(nil)
        while process.isRunning { RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.25)) }
        panel.orderOut(nil)
    }
    process.waitUntilExit()
    if gui && process.terminationStatus != 0 {
        show("The game stopped with code \(process.terminationStatus). Check \(log.path) for details.")
    }
    exit(process.terminationStatus)
} catch {
    show(error.localizedDescription)
    exit(3)
}
