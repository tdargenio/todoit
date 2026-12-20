import Foundation

/// The embedded Python core (todoit/machost.py): start it, send it the page's calls, collect replies and events.
final class Core {
    static let shared = Core()
    private(set) var startError: String?
    private var nextId = 1
    private var waiting: [Int: (String) -> Void] = [:]   // call id -> reply (raw JSON {"ok":..})
    private var timer: Timer?
    var onEvent: ((String) -> Void)?                     // raw JSON of one event for the page

    func start() {
        setenv("TODOIT_MAS", "1", 1)  // the App Store build: Apple subscriptions, no access codes
        todoit_py_callbacks(
            { url in
                guard let url, let u = URL(string: String(cString: url)) else { return 0 }
                DispatchQueue.main.async { NSWorkspaceOpen.open(u) }
                return 1
            },
            { key, data, len in
                guard let key else { return 0 }
                let bytes = (data != nil && len > 0) ? Data(bytes: data!, count: len) : Data()
                return Keychain.set(String(cString: key), bytes) ? 1 : 0
            },
            { key, len in
                guard let key, let d = Keychain.get(String(cString: key)), !d.isEmpty else { return nil }
                let p = malloc(d.count)!
                d.copyBytes(to: p.assumingMemoryBound(to: UInt8.self), count: d.count)
                len?.pointee = d.count
                return p
            })
        let fw = Bundle.main.privateFrameworksURL!.appendingPathComponent("Python.framework")
        let versions = fw.appendingPathComponent("Versions")
        let tag = (try? FileManager.default.contentsOfDirectory(atPath: versions.path))?
            .filter { $0 != "Current" }.sorted().last ?? "Current"
        let home = versions.appendingPathComponent(tag).path
        let res = Bundle.main.resourceURL!
        var err: UnsafeMutablePointer<CChar>?
        let rc = todoit_py_start(home, res.appendingPathComponent("app").path, res.appendingPathComponent("app_packages").path, &err)
        if rc != 0 {
            startError = err.map { String(cString: $0) } ?? "Python didn't start"
            free(err)
            NSLog("ToDo It core failed: %@", startError!)
            return
        }
        timer = Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { [weak self] _ in self?.pump() }
        RunLoop.main.add(timer!, forMode: .common)
    }

    /// Send a call; `reply` gets the raw {"ok":..} JSON on the main thread.
    func call(_ method: String, payloadJSON: String, reply: @escaping (String) -> Void) {
        if let e = startError {
            reply(Core.json(["ok": false, "error": e]))
            return
        }
        let id = nextId
        nextId += 1
        waiting[id] = reply
        let msg = "{\"id\":\(id),\"method\":\(Core.quote(method)),\"payload\":\(payloadJSON.isEmpty ? "{}" : payloadJSON)}"
        DispatchQueue.global(qos: .userInitiated).async { todoit_py_submit(msg) }
    }

    func call(_ method: String, _ payload: [String: Any] = [:], reply: ((String) -> Void)? = nil) {
        call(method, payloadJSON: Core.json(payload), reply: reply ?? { _ in })
    }

    private var pumping = false
    private func pump() {
        guard !pumping else { return }
        pumping = true
        DispatchQueue.global(qos: .userInitiated).async {
            guard let p = todoit_py_drain() else { DispatchQueue.main.async { self.pumping = false }; return }
            let raw = String(cString: p)
            free(p)
            DispatchQueue.main.async {
                self.pumping = false
                guard raw != "[]", let items = (try? JSONSerialization.jsonObject(with: Data(raw.utf8))) as? [[String: Any]] else { return }
                for item in items {
                    if let ev = item["event"] {
                        self.onEvent?(Core.json(ev))
                    } else if let out = item["out"] {
                        let id = (item["id"] as? Int) ?? -1
                        if let r = self.waiting.removeValue(forKey: id) { r(Core.json(out)) }
                    }
                }
            }
        }
    }

    static func json(_ v: Any) -> String {
        guard JSONSerialization.isValidJSONObject([v]),
              let d = try? JSONSerialization.data(withJSONObject: [v], options: [.fragmentsAllowed]),
              var s = String(data: d, encoding: .utf8) else { return "null" }
        s.removeFirst(); s.removeLast()   // unwrap the [ ... ] used to allow plain values
        return s
    }

    static func quote(_ s: String) -> String { json(s) }
}

/// Keychain items for the Microsoft 365 sign-in (never written to a plain file on the Mac).
enum Keychain {
    static let service = "ToDo It"

    static func set(_ key: String, _ data: Data) -> Bool {
        let q: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
                                kSecAttrService as String: service, kSecAttrAccount as String: key]
        SecItemDelete(q as CFDictionary)
        if data.isEmpty { return true }
        var add = q
        add[kSecValueData as String] = data
        add[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlock
        return SecItemAdd(add as CFDictionary, nil) == errSecSuccess
    }

    static func get(_ key: String) -> Data? {
        let q: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
                                kSecAttrAccount as String: key, kSecReturnData as String: true,
                                kSecMatchLimit as String: kSecMatchLimitOne]
        var out: CFTypeRef?
        return SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess ? out as? Data : nil
    }
}
