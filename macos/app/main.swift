// Home Reels.app: starts the server that comes inside the app, and stops it on Quit.
//
// The app is only running while the server is. It sits in the Dock like any other
// app; quitting it stops the server, and when the server stops by itself (the power
// button on the page, or a minute after the last tab closes), the app quits too.
import AppKit

final class AppDelegate: NSObject, NSApplicationDelegate {
    private let server = Process()
    private var quitting = false
    private let port = ProcessInfo.processInfo.environment["HOMEREELS_PORT"] ?? "8765"
    private let log = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Logs/Home Reels.log")

    func applicationDidFinishLaunching(_ note: Notification) {
        makeMenu()
        let resources = Bundle.main.resourceURL!
        #if arch(arm64)
        let python = "python-arm64"
        #else
        let python = "python-x86_64"
        #endif
        server.executableURL = resources.appendingPathComponent("\(python)/bin/python3")
        // -E and -s ignore Python settings and packages from the rest of the Mac.
        server.arguments = ["-E", "-s", "-B", "-u", resources.appendingPathComponent("app/server.py").path, "--open"]
        var env = ProcessInfo.processInfo.environment
        let path = env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin"
        env["PATH"] = resources.appendingPathComponent("bin").path + ":" + path
        env["PYTHONDONTWRITEBYTECODE"] = "1"  // writing into the app would break its signature
        server.environment = env
        server.currentDirectoryURL = FileManager.default.homeDirectoryForCurrentUser

        try? FileManager.default.createDirectory(at: log.deletingLastPathComponent(), withIntermediateDirectories: true)
        FileManager.default.createFile(atPath: log.path, contents: nil)  // starts empty each time
        let output = FileHandle(forWritingAtPath: log.path) ?? FileHandle.nullDevice
        server.standardInput = FileHandle.nullDevice
        server.standardOutput = output
        server.standardError = output
        server.terminationHandler = { process in
            DispatchQueue.main.async { self.serverStopped(process) }
        }
        do {
            try server.run()
        } catch {
            show("Home Reels couldn't start", error.localizedDescription)
            NSApp.terminate(nil)
        }
    }

    private func serverStopped(_ process: Process) {
        if quitting {
            NSApp.reply(toApplicationShouldTerminate: true)
            return
        }
        if process.terminationReason != .exit || process.terminationStatus != 0 {
            let text = (try? String(contentsOf: log, encoding: .utf8)) ?? ""
            show("Home Reels stopped with an error", String(text.suffix(600)))
        }
        NSApp.terminate(nil)
    }

    func applicationShouldTerminate(_ app: NSApplication) -> NSApplication.TerminateReply {
        guard server.isRunning else { return .terminateNow }
        if !quitting {
            quitting = true
            server.interrupt()  // like Ctrl+C: saves the watch history and stops every ffmpeg
        }
        return .terminateLater
    }

    // Clicking the Dock icon, or opening the app again, brings the page back.
    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool {
        openPage()
        return false
    }

    @objc private func openPage() {
        NSWorkspace.shared.open(URL(string: "http://127.0.0.1:\(port)/")!)
    }

    private func makeMenu() {
        let menu = NSMenu()
        menu.addItem(withTitle: "Open Home Reels in Browser", action: #selector(openPage), keyEquivalent: "o").target = self
        menu.addItem(.separator())
        menu.addItem(withTitle: "Quit Home Reels", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let item = NSMenuItem()
        item.submenu = menu
        let bar = NSMenu()
        bar.addItem(item)
        NSApp.mainMenu = bar
    }

    private func show(_ title: String, _ text: String) {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = text
        NSApp.activate(ignoringOtherApps: true)
        alert.runModal()
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
