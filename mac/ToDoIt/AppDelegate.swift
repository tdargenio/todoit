import AppKit
import WebKit

@main
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    var window: NSWindow!
    var web: DropWebView!
    let bridge = Bridge()

    static func main() {
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.delegate = delegate
        app.setActivationPolicy(.regular)
        app.run()
    }

    func applicationDidFinishLaunching(_ note: Notification) {
        Core.shared.start()
        buildMenu()

        let config = WKWebViewConfiguration()
        config.userContentController.addScriptMessageHandler(bridge, contentWorld: .page, name: "todoit")
        config.preferences.setValue(true, forKey: "allowFileAccessFromFileURLs")
        config.websiteDataStore = .default()   // page storage (focus timer, display choices) survives restarts
        web = DropWebView(frame: .zero, configuration: config)
        web.setValue(false, forKey: "drawsBackground")
        if #available(macOS 13.3, *) { web.isInspectable = ProcessInfo.processInfo.environment["TODOIT_DEV"] == "1" }
        web.navigationDelegate = bridge
        web.uiDelegate = bridge
        bridge.web = web
        web.onDrag = { [weak self] ev in self?.bridge.emit(ev) }
        web.enableFileDrops()

        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1440, height: 900),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "ToDo It"
        window.titlebarAppearsTransparent = true
        window.backgroundColor = NSColor(hex: "#00050F")
        window.appearance = NSAppearance(named: .darkAqua)
        window.minSize = NSSize(width: 1180, height: 720)   // the layout's smallest size (same as Windows); fits every MacBook
        let host = NSViewController()   // a view controller, so StoreKit can show its sheets (offer codes)
        web.frame = NSRect(x: 0, y: 0, width: 1440, height: 900)
        host.view = web
        window.contentViewController = host
        window.setFrameAutosaveName("ToDoItMain")
        if !window.setFrameUsingName("ToDoItMain") {
            if let screen = NSScreen.main?.visibleFrame {
                window.setFrame(NSRect(x: 0, y: 0, width: min(1440, screen.width - 40), height: min(900, screen.height - 20)), display: false)
            }
            window.center()
        }
        window.alphaValue = 0   // shown once the page is drawn (app.reveal), so there's no white flash
        window.makeKeyAndOrderFront(nil)
        DispatchQueue.main.asyncAfter(deadline: .now() + 8) { [weak self] in self?.bridge.reveal() }
        bridge.window = window
        window.delegate = self
        Popouts.shared.main = bridge

        Core.shared.onEvent = { [weak self] raw in
            self?.bridge.emit(raw)
            if raw.contains("\"type\":\"changed\"") { Popouts.shared.tell() }   // e.g. ticked off on the phone
        }
        Store.shared.onChange = { [weak self] raw in self?.bridge.emit(raw) }
        // --shots (screenshot runs on GitHub, quits by itself): keep the demo data's state, don't ask the App Store
        if !ProcessInfo.processInfo.arguments.contains("--shots") { Store.shared.startListening() }

        let ui = Bundle.main.resourceURL!.appendingPathComponent("app/todoit/ui")
        web.loadFileURL(ui.appendingPathComponent("index.html"), allowingReadAccessTo: ui)
        NSApp.activate(ignoringOtherApps: true)
    }

    // the main window takes its work cards with it
    func windowWillClose(_ n: Notification) { NSApp.terminate(nil) }

    func applicationShouldTerminate(_ app: NSApplication) -> NSApplication.TerminateReply {
        if Popouts.shared.open.isEmpty { return .terminateNow }
        Popouts.shared.flushAll { app.reply(toApplicationShouldTerminate: true) }
        return .terminateLater
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ app: NSApplication) -> Bool { true }

    func applicationShouldHandleReopen(_ app: NSApplication, hasVisibleWindows: Bool) -> Bool {
        window?.makeKeyAndOrderFront(nil)
        return true
    }

    private func buildMenu() {
        let main = NSMenu()
        func add(_ title: String, _ items: [NSMenuItem]) {
            let m = NSMenu(title: title)
            items.forEach { m.addItem($0) }
            let it = NSMenuItem(title: title, action: nil, keyEquivalent: "")
            it.submenu = m
            main.addItem(it)
        }
        func item(_ t: String, _ a: Selector?, _ k: String, _ mods: NSEvent.ModifierFlags = .command) -> NSMenuItem {
            let i = NSMenuItem(title: t, action: a, keyEquivalent: k)
            i.keyEquivalentModifierMask = mods
            return i
        }
        add("ToDo It", [item("About ToDo It", #selector(NSApplication.orderFrontStandardAboutPanel(_:)), ""), .separator(),
                        item("Hide ToDo It", #selector(NSApplication.hide(_:)), "h"),
                        item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option]),
                        item("Show All", #selector(NSApplication.unhideAllApplications(_:)), ""), .separator(),
                        item("Quit ToDo It", #selector(NSApplication.terminate(_:)), "q")])
        // the text boxes in the page need these for copy / paste / undo
        add("Edit", [item("Undo", Selector(("undo:")), "z"), item("Redo", Selector(("redo:")), "z", [.command, .shift]), .separator(),
                     item("Cut", #selector(NSText.cut(_:)), "x"), item("Copy", #selector(NSText.copy(_:)), "c"),
                     item("Paste", #selector(NSText.paste(_:)), "v"), item("Select All", #selector(NSText.selectAll(_:)), "a")])
        add("Window", [item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m"),
                       item("Zoom", #selector(NSWindow.performZoom(_:)), ""),
                       item("Close", #selector(NSWindow.performClose(_:)), "w")])
        NSApp.mainMenu = main
    }
}

extension NSColor {
    convenience init(hex: String) {
        var s = hex.trimmingCharacters(in: .whitespaces)
        if s.hasPrefix("#") { s.removeFirst() }
        var v: UInt64 = 0
        Scanner(string: s).scanHexInt64(&v)
        if s.count == 3 { v = ((v >> 8) * 17) << 16 | (((v >> 4) & 0xF) * 17) << 8 | (v & 0xF) * 17 }
        self.init(srgbRed: CGFloat((v >> 16) & 0xFF) / 255, green: CGFloat((v >> 8) & 0xFF) / 255,
                  blue: CGFloat(v & 0xFF) / 255, alpha: 1)
    }
}

enum NSWorkspaceOpen {
    static func open(_ url: URL) { NSWorkspace.shared.open(url) }
}
