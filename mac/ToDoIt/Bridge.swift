import AppKit
import UniformTypeIdentifiers
import WebKit

/// The page's `API.call`: native things (windows, files, the App Store) are done here; everything
/// else goes to the Python core. Replies go back through WKScriptMessageHandlerWithReply.
final class Bridge: NSObject, WKScriptMessageHandlerWithReply, WKNavigationDelegate, WKUIDelegate {
    weak var web: WKWebView?
    weak var window: NSWindow?
    private var revealed = false
    private var buying = false
    private let smoke = ProcessInfo.processInfo.arguments.contains("--smoke")
    private let shots = ProcessInfo.processInfo.arguments.contains("--shots")   // App Store screenshots (GitHub)

    static var dataDir: URL {
        FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("ToDoIt")
    }

    // ---- page -> here
    func userContentController(_ uc: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard let body = message.body as? [String: Any], let method = body["method"] as? String else {
            replyHandler(Core.json(["ok": false, "error": "bad request"]), nil)
            return
        }
        let payloadJSON = (body["payload"] as? String) ?? "{}"
        let args = (try? JSONSerialization.jsonObject(with: Data(payloadJSON.utf8))) as? [String: Any] ?? [:]
        let ok: (Any?) -> Void = { replyHandler(Core.json(["ok": true, "data": $0 ?? NSNull()]), nil) }
        if native(method, args, ok) { return }
        Core.shared.call(method, payloadJSON: payloadJSON) {
            replyHandler($0, nil)
            if Popouts.edited(method, $0) { Popouts.shared.tell() }
        }
    }

    /// Events from the core / the App Store / drags, for the page's API.on listeners.
    func emit(_ raw: String) {
        web?.evaluateJavaScript("window.API && API._emit(\(raw))", completionHandler: nil)
    }

    func reveal() {
        guard !revealed, let w = window else { return }
        revealed = true
        NSAnimationContext.runAnimationGroup { c in
            c.duration = 0.25
            w.animator().alphaValue = 1
        }
        if smoke { runSmoke() }
        if shots { runShots() }
    }

    // ---- native methods (the Windows app's window hooks)
    private func native(_ method: String, _ a: [String: Any], _ ok: @escaping (Any?) -> Void) -> Bool {
        switch method {
        case "window.titlebar":
            let color = NSColor(hex: (a["color"] as? String) ?? "#00050F")
            window?.backgroundColor = color
            window?.appearance = NSAppearance(named: (a["dark"] as? Bool ?? true) ? .darkAqua : .aqua)
            if #available(macOS 12.0, *) { web?.underPageBackgroundColor = color }
            Popouts.shared.theme((a["color"] as? String) ?? "#00050F", dark: a["dark"] as? Bool ?? true)
            ok(true)
        case "window.pop":
            Popouts.shared.show(id: a["id"] as? String ?? "", occ: a["occ"] as? String)
            ok(true)
        case "app.smoke_card":   // test runs only: run a line of JS in the open work card, or list the cards
            guard smoke, let w = Popouts.shared.open.values.first else { ok(NSNull()); return true }
            if let js = a["js"] as? String { w.web.evaluateJavaScript(js) { r, e in ok(r ?? e?.localizedDescription ?? NSNull()) } }
            else { ok(["count": Popouts.shared.open.count, "title": w.window.title, "level": w.window.level.rawValue, "visible": w.window.isVisible] as [String: Any]) }
        case "app.info":
            let v = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? ""
            ok(["version": v, "data_dir": Bridge.dataDir.path, "dev": false, "remote": false, "mac": true, "popout": true,
                "privacy_url": Bundle.main.infoDictionary?["TodoItPrivacyURL"] as? String ?? ""])
        case "app.reveal":
            DispatchQueue.main.async { self.reveal() }
            ok(true)
        case "app.open_data_folder":
            try? FileManager.default.createDirectory(at: Bridge.dataDir, withIntermediateDirectories: true)
            NSWorkspace.shared.open(Bridge.dataDir)
            ok(true)
        case "app.open_path":
            ok(Files.open((a["target"] as? String) ?? ""))
        case "app.pick":   // answer now, the paths arrive as a "picked" event (like Windows)
            let token = a["token"] as? String ?? ""
            Files.pick(folder: (a["kind"] as? String) == "folder", multiple: true, in: window) { paths in
                self.emit(Core.json(["type": "picked", "token": token, "paths": paths]))
            }
            ok(["token": token])
        case "app.pick_files":
            Files.pick(folder: false, multiple: true, in: window) { ok($0) }
        case "app.pick_file":
            Files.pick(folder: false, multiple: false, in: window) { ok($0.first) }
        case "app.pick_folder":
            Files.pick(folder: true, multiple: false, in: window) { ok($0.first) }
        case "app.pick_save":
            Files.save(name: (a["name"] as? String) ?? "ToDo It export.xlsx", in: window) { ok($0) }
        case "license.purchase":
            if buying { ok(["status": "busy"]); return true }
            buying = true
            ok(["status": "started"])
            Task { @MainActor in
                let st = await Store.shared.purchase()
                self.buying = false
                let text: [String: String] = ["succeeded": "Welcome to Premium. Thank you for supporting ToDo It!",
                                              "pending": "Your purchase is waiting for approval.",
                                              "not_configured": "The subscription isn't available yet. Please try again later.",
                                              "error": "The App Store couldn't finish the purchase. Please try again."]
                if let t = text[st] { self.emit(Core.json(["type": "toast", "icon": "ti-crown", "text": t])) }
                await Store.shared.report(purchase: st)
            }
        case "license.offer_code":   // 5 taps on the version (Mac): Apple's Redeem Code sheet
            ok(["status": "started"])
            Task { @MainActor in Store.shared.redeem() }
        case "license.restore":
            ok(["status": "started"])
            Task { @MainActor in
                let active = await Store.shared.restore()
                self.emit(Core.json(["type": "toast", "icon": "ti-crown",
                                     "text": active ? "Your Premium membership is restored." : "No active subscription was found for this Apple Account."]))
            }
        case "app.smoke_card_picture":
            guard smoke, let w = Popouts.shared.open.values.first else { ok(false); return true }
            w.web.takeSnapshot(with: nil) { img, _ in
                if let img, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
                   let png = rep.representation(using: .png, properties: [:]) {
                    try? png.write(to: Bridge.dataDir.appendingPathComponent("card.png"))
                }
                ok(true)
            }
        case "app.smoke_done":   // test runs only (--smoke): save results and a picture, then quit
            saveSmoke(a)
            ok(true)
        default:
            return false
        }
        return true
    }

    // ---- links open in the browser, never inside the app window
    func webView(_ w: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        if let u = action.request.url, ["http", "https", "mailto"].contains(u.scheme ?? "") {
            NSWorkspace.shared.open(u)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ w: WKWebView, createWebViewWith c: WKWebViewConfiguration, for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let u = action.request.url { NSWorkspace.shared.open(u) }
        return nil
    }

    // file inputs in the page (<input type=file>)
    func webView(_ w: WKWebView, runOpenPanelWith p: WKOpenPanelParameters, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = p.allowsMultipleSelection
        panel.canChooseDirectories = p.allowsDirectories
        panel.beginSheetModal(for: window!) { completionHandler($0 == .OK ? panel.urls : nil) }
    }

    func webView(_ w: WKWebView, runJavaScriptAlertPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping () -> Void) {
        let a = NSAlert(); a.messageText = m; a.runModal(); completionHandler()
    }

    func webView(_ w: WKWebView, runJavaScriptConfirmPanelWithMessage m: String, initiatedByFrame f: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        let a = NSAlert(); a.messageText = m; a.addButton(withTitle: "OK"); a.addButton(withTitle: "Cancel")
        completionHandler(a.runModal() == .alertFirstButtonReturn)
    }

    func webViewWebContentProcessDidTerminate(_ w: WKWebView) { w.reload() }

    // ---- test runs: the GitHub check opens the app with --smoke and reads what it saved
    private func runSmoke() {
        let js = """
        (async () => { const r = {}; try {
          r.mac = API.mac; r.inApp = API.inQt;
          r.info = await API.call('app.info', {});
          const t = await API.call('task.create', { title: 'Mac smoke test', date: new Date().toISOString().slice(0, 10) });
          r.created = t.title;
          r.today = (await API.call('today', {})).items?.length ?? 'n/a';
          r.license = await API.call('license.status', {});
          // Outlook calendar, with a pretend account (the check sets TODOIT_M365_FAKE)
          const nap = ms => new Promise(res => setTimeout(res, ms));
          await API.call('m365.allow_calendar', {}); await nap(4000);
          r.calendar = await API.call('m365.status', {});
          r.meetings = ((await API.call('today', {})).meetings || []).map(m => m.subject);
          document.querySelector('.nav[data-v=today]').click(); await nap(1500);
          r.meeting_rows = document.querySelectorAll('.mrow').length;
          if (r.meetings.length) { const m = (await API.call('today', {})).meetings.find(x => x.id === 'budget'); r.meeting_step = (await API.call('meeting.link', { id: m.id, to: t.id })).link?.kind; await API.call('meeting.unlink', { id: m.id }); }
          await API.call('m365.calendar_off', {}); r.meetings_off = (await API.call('today', {})).meetings.length;
          r.code = await API.call('license.redeem', { code: '9T3U-TR2A-TRHZ' }).then(() => 'accepted', e => 'refused');
          // phone sync, through a plain folder in the app's own container (no Microsoft sign-in here)
          await API.call('settings.set', { key: 'phone_sync', value: { on: true, via: 'folder', folder: r.info.data_dir + '/phone-smoke' } });
          await API.call('phone.sync', {});
          await new Promise(res => setTimeout(res, 4000));
          r.phone = await API.call('phone.status', {});
          document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
          document.querySelector('.nav[data-v=settings]').click();
          await new Promise(res => setTimeout(res, 2000));
          document.querySelector('#phonec')?.scrollIntoView({ block: 'center' });
          r.phone_card = document.querySelector('#phonec')?.innerText || null;
          // work card: a real double-click on a tracker row, then edits both ways
          const wait = ms => new Promise(res => setTimeout(res, ms)), card = js => API.call('app.smoke_card', { js });
          await API.call('task.update', { id: t.id, fields: { notes: 'First line', steps: [{ text: 'Step one' }, { text: 'Step two' }], people: [{ role: 'Reviewer', name: 'Dana' }] } });
          document.querySelector('.nav[data-v=tracker]').click(); await wait(1500);
          const row = document.querySelector(`.tr[data-id="${t.id}"] .tt`);
          const hit = d => row.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, detail: d }));
          hit(1); await wait(100); hit(2); await wait(3000);
          r.card = await API.call('app.smoke_card', {});
          r.card_text = await card('document.body.innerText');
          await card("(() => { const a = document.querySelector('#pNote'); a.value += ' + typed on the card'; a.dispatchEvent(new Event('input')); document.querySelector('[data-step]').click(); return 1 })()");
          await wait(1500);
          const n = await API.call('task.get', { id: t.id });
          r.card_note = n.notes; r.card_step = n.steps[0].done;
          await API.call('task.update', { id: t.id, fields: { title: 'Renamed in the main window' } }); await wait(900);
          await card("document.querySelector('#pPin').click()"); await wait(700);
          r.card_after = await API.call('app.smoke_card', {});
          await API.call('app.smoke_card_picture', {});
          await card("(() => { const a = document.querySelector('#pNote'); a.value += ' LAST'; a.dispatchEvent(new Event('input')); API.call('pop.close'); return 1 })()"); await wait(1500);
          r.card_kept = (await API.call('task.get', { id: t.id })).notes.endsWith('LAST'); r.card_closed = (await API.call('app.smoke_card', {})) === null;
          r.title = document.title; r.views = document.querySelectorAll('.nav').length;
          r.text = document.body.innerText.slice(0, 400);
        } catch (e) { r.error = String(e && e.stack || e); }
        await new Promise(res => setTimeout(res, 1500));
        await API.call('app.smoke_done', r); })();
        """
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) { self.web?.evaluateJavaScript(js, completionHandler: nil) }
        DispatchQueue.main.asyncAfter(deadline: .now() + 60) { NSApp.terminate(nil) }
    }

    /// --shots: the window at 1440x900, each main view saved as a 2880x1800 picture in the data folder.
    private func runShots() {
        window?.setContentSize(NSSize(width: 1440, height: 900))
        window?.center()
        let views = ["today", "tracker", "week", "cal", "habits", "ins", "notes"]
        let dir = Bridge.dataDir
        var i = 0
        func next() {
            guard i < views.count else { NSApp.terminate(nil); return }
            let v = views[i]; i += 1
            let n = i
            web?.evaluateJavaScript("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape'})); document.querySelector('.nav[data-v=\\'\(v)\\']').click(); 1") { _, _ in
                DispatchQueue.main.asyncAfter(deadline: .now() + 3) {
                    let cfg = WKSnapshotConfiguration()
                    cfg.snapshotWidth = 2880
                    self.web?.takeSnapshot(with: cfg) { img, _ in
                        if let img, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
                           let png = rep.representation(using: .png, properties: [:]) {
                            try? png.write(to: dir.appendingPathComponent("shot-\(n)-\(v).png"))
                        }
                        next()
                    }
                }
            }
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 5) { next() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 120) { NSApp.terminate(nil) }
    }

    private func saveSmoke(_ r: [String: Any]) {
        let dir = Bridge.dataDir
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        var out = r
        out["core_error"] = Core.shared.startError ?? NSNull()
        try? Core.json(out).write(to: dir.appendingPathComponent("smoke.json"), atomically: true, encoding: .utf8)
        web?.takeSnapshot(with: nil) { img, _ in
            if let img, let tiff = img.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff),
               let png = rep.representation(using: .png, properties: [:]) {
                try? png.write(to: dir.appendingPathComponent("smoke.png"))
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { NSApp.terminate(nil) }
        }
    }
}

/// Files the person picks or links: the sandbox lets the app use them while it runs; folders are
/// remembered with security-scoped bookmarks so "open" still works after a restart.
enum Files {
    private static let key = "folderBookmarks"

    static func pick(folder: Bool, multiple: Bool, in window: NSWindow?, done: @escaping ([String]) -> Void) {
        let p = NSOpenPanel()
        p.canChooseFiles = !folder
        p.canChooseDirectories = folder
        p.allowsMultipleSelection = multiple
        p.message = folder ? "Choose a folder to link" : "Attach documents or emails"
        p.directoryURL = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first
        let finish: (NSApplication.ModalResponse) -> Void = { r in
            guard r == .OK else { return done([]) }
            p.urls.forEach(remember)
            done(p.urls.map { $0.path })
        }
        if let w = window { p.beginSheetModal(for: w, completionHandler: finish) } else { finish(p.runModal()) }
    }

    static func save(name: String, in window: NSWindow?, done: @escaping (String?) -> Void) {
        let p = NSSavePanel()
        p.nameFieldStringValue = name
        p.allowedContentTypes = [UTType(filenameExtension: "xlsx") ?? .data]
        p.directoryURL = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first
        let finish: (NSApplication.ModalResponse) -> Void = { r in done(r == .OK ? p.url?.path : nil) }
        if let w = window { p.beginSheetModal(for: w, completionHandler: finish) } else { finish(p.runModal()) }
    }

    static func remember(_ url: URL) {
        guard (try? url.resourceValues(forKeys: [.isDirectoryKey]))?.isDirectory == true,
              let bm = try? url.bookmarkData(options: .withSecurityScope, includingResourceValuesForKeys: nil, relativeTo: nil) else { return }
        var all = UserDefaults.standard.dictionary(forKey: key) as? [String: Data] ?? [:]
        all[url.path] = bm
        UserDefaults.standard.set(all, forKey: key)
    }

    static func open(_ target: String) -> Bool {
        let t = target.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return false }
        let lower = t.lowercased()
        if lower.hasPrefix("http://") || lower.hasPrefix("https://") || lower.hasPrefix("mailto:") {
            return URL(string: t).map { NSWorkspace.shared.open($0) } ?? false
        }
        var url = URL(fileURLWithPath: t)
        var scoped = false
        if let bm = (UserDefaults.standard.dictionary(forKey: key) as? [String: Data])?[t] {
            var stale = false
            if let u = try? URL(resolvingBookmarkData: bm, options: .withSecurityScope, relativeTo: nil, bookmarkDataIsStale: &stale) {
                url = u
                scoped = u.startAccessingSecurityScopedResource()
                if stale { remember(u) }
            }
        }
        let ok = NSWorkspace.shared.open(url)
        if scoped { DispatchQueue.main.asyncAfter(deadline: .now() + 5) { url.stopAccessingSecurityScopedResource() } }
        return ok
    }
}
