import AppKit
import WebKit

/// Work cards: a double-clicked task in a small window of its own (todoit/ui/pop.html), the same as
/// todoit/popout.py on Windows. An edit in one is announced to the main window and the other cards.
final class Popouts {
    static let shared = Popouts()
    weak var main: Bridge?
    private(set) var open: [String: PopWindow] = [:]
    fileprivate var color = "#00050F"
    fileprivate var dark = true

    private static let notEdits = ["app.", "window.", "license.", "m365.", "phone.", "pop."]
    private static let reads = #"(^|\.)(list|get|status|search|parse|today|week|month|day|history|pages|insights|suggestions|info|agenda|all|path)$"#

    /// Did this call change something? (reply is the core's raw JSON)
    static func edited(_ method: String, _ reply: String) -> Bool {
        reply.contains("\"ok\":true") && !notEdits.contains(where: { method.hasPrefix($0) })
            && method.range(of: reads, options: .regularExpression) == nil
    }

    func show(id: String, occ: String?) {
        if let w = open[id], let a = occ, let b = w.occ, a != b { w.finish() }   // another date of the same repeating task
        let w = open[id] ?? PopWindow(id: id, occ: occ, index: open.count)
        open[id] = w
        w.window.deminiaturize(nil)
        w.window.makeKeyAndOrderFront(nil)
    }

    fileprivate func closed(_ w: PopWindow) { if open[w.id] === w { open[w.id] = nil } }

    /// Tell every card (except the one that made the change) to read its task again.
    func tell(except source: PopWindow? = nil) {
        for w in open.values where w !== source { w.emit("{\"type\":\"edited\"}") }
    }

    fileprivate func edited(by source: PopWindow) {
        main?.emit(Core.json(["type": "edited", "id": source.id]))
        tell(except: source)
    }

    func theme(_ color: String, dark: Bool) {
        self.color = color
        self.dark = dark
        for w in open.values { w.tint(); w.emit("{\"type\":\"theme\"}") }
    }

    /// Before the app quits: have every card hand over what was typed in the last moment.
    func flushAll(_ done: @escaping () -> Void) {
        let group = DispatchGroup()
        for w in open.values { group.enter(); w.flush { group.leave() } }
        group.notify(queue: .main, execute: done)
    }
}

final class PopWindow: NSObject, WKScriptMessageHandlerWithReply, WKNavigationDelegate, NSWindowDelegate {
    let id: String
    let occ: String?
    let window: NSWindow
    let web: WKWebView
    private var closing = false

    init(id: String, occ: String?, index: Int) {
        self.id = id
        self.occ = occ
        let config = WKWebViewConfiguration()
        config.preferences.setValue(true, forKey: "allowFileAccessFromFileURLs")
        config.websiteDataStore = .default()
        let size = NSRect(x: 0, y: 0, width: 440, height: 700)
        web = WKWebView(frame: size, configuration: config)
        web.setValue(false, forKey: "drawsBackground")
        window = NSWindow(contentRect: size, styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        super.init()
        web.configuration.userContentController.addScriptMessageHandler(self, contentWorld: .page, name: "todoit")
        web.navigationDelegate = self
        window.isReleasedWhenClosed = false
        window.title = "ToDo It"
        window.titlebarAppearsTransparent = true
        window.minSize = NSSize(width: 280, height: 240)
        window.contentView = web
        window.delegate = self
        tint()
        if !window.setFrameUsingName("pop-\(id)") { place(index) }
        let ui = Bundle.main.resourceURL!.appendingPathComponent("app/todoit/ui")
        var c = URLComponents(url: ui.appendingPathComponent("pop.html"), resolvingAgainstBaseURL: false)!
        c.queryItems = [URLQueryItem(name: "id", value: id)] + (occ.map { [URLQueryItem(name: "occ", value: $0)] } ?? [])
        web.loadFileURL(c.url!, allowingReadAccessTo: ui)
    }

    private func place(_ index: Int) {
        guard let m = Popouts.shared.main?.window, let area = (m.screen ?? NSScreen.main)?.visibleFrame else { return window.center() }
        let step = CGFloat(index % 6) * 30
        let h = min(window.frame.height, area.height - 20)
        window.setFrame(NSRect(x: min(m.frame.midX - 220 + step, area.maxX - 450),
                               y: max(area.minY + 10, min(m.frame.maxY - 80 - step, area.maxY) - h),
                               width: window.frame.width, height: h), display: false)
    }

    func tint() {
        let c = NSColor(hex: Popouts.shared.color)
        window.backgroundColor = c
        window.appearance = NSAppearance(named: Popouts.shared.dark ? .darkAqua : .aqua)
        web.underPageBackgroundColor = c
    }

    func emit(_ raw: String) { web.evaluateJavaScript("window.API && API._emit(\(raw))", completionHandler: nil) }

    /// Wait (at most a second) for the page to save its note.
    func flush(_ done: @escaping () -> Void) {
        var called = false
        let once = { if !called { called = true; done() } }
        web.callAsyncJavaScript("await (window.flushNow && window.flushNow()); return true", arguments: [:], in: nil, in: .page) { _ in once() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1) { once() }
    }

    // ---- page -> here
    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard let body = message.body as? [String: Any], let method = body["method"] as? String else {
            return replyHandler(Core.json(["ok": false, "error": "bad request"]), nil)
        }
        let payload = (body["payload"] as? String) ?? "{}"
        let a = (try? JSONSerialization.jsonObject(with: Data(payload.utf8))) as? [String: Any] ?? [:]
        let ok: (Any) -> Void = { replyHandler(Core.json(["ok": true, "data": $0]), nil) }
        switch method {
        case "pop.title":
            window.title = (a["title"] as? String) ?? "ToDo It"
            ok(true)
        case "pop.pin":
            window.level = (a["on"] as? Bool ?? false) ? .floating : .normal
            ok(true)
        case "pop.close":
            ok(true)
            DispatchQueue.main.async { self.window.performClose(nil) }
        case "pop.main":
            ok(true)
            Popouts.shared.main?.window?.makeKeyAndOrderFront(nil)
            Popouts.shared.main?.emit(Core.json(["type": "open", "id": id, "occ": occ ?? NSNull()] as [String: Any]))
        case "app.open_path":
            ok(Files.open((a["target"] as? String) ?? ""))
        default:
            if ["app.", "window.", "license.", "m365.", "phone.", "pop."].contains(where: { method.hasPrefix($0) }) {
                return replyHandler(Core.json(["ok": false, "error": "not available here"]), nil)
            }
            Core.shared.call(method, payloadJSON: payload) { [weak self] raw in
                replyHandler(raw, nil)
                if let self, Popouts.edited(method, raw) { Popouts.shared.edited(by: self) }
            }
        }
    }

    // only this page is ever shown here; links open in the browser
    func webView(_ w: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let u = action.request.url else { return decisionHandler(.cancel) }
        if u.isFileURL && u.lastPathComponent == "pop.html" { return decisionHandler(.allow) }
        if ["http", "https", "mailto"].contains(u.scheme ?? "") { NSWorkspace.shared.open(u) }
        decisionHandler(.cancel)
    }

    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { w.reload() }

    // ---- closing: save the note first
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        if !closing { closing = true; window.orderOut(nil); flush { self.finish() } }
        return false
    }

    func finish() {
        window.saveFrame(usingName: "pop-\(id)")
        web.configuration.userContentController.removeScriptMessageHandler(forName: "todoit", contentWorld: .page)
        Popouts.shared.closed(self)
        window.delegate = nil
        window.close()
    }
}
