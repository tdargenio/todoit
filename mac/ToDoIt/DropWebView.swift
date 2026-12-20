import AppKit
import UniformTypeIdentifiers
import WebKit

/// Files and emails dragged onto the window from Finder, Mail or Outlook become "drag" / "drop"
/// events for the page (the same ones the Windows app sends). Drags inside the page (cards,
/// steps) are left to the page.
final class DropWebView: WKWebView {
    var onDrag: ((String) -> Void)?
    private var external = false
    private var last = Date.distantPast

    /// Also accept emails dragged from Mail / Outlook (file promises), on top of WebKit's own types.
    func enableFileDrops() {
        registerForDraggedTypes(registeredDraggedTypes + [.fileURL]
            + NSFilePromiseReceiver.readableDraggedTypes.map { NSPasteboard.PasteboardType($0) })
    }

    private func isExternal(_ info: NSDraggingInfo) -> Bool {
        let types = info.draggingPasteboard.types ?? []
        return types.contains(.fileURL) || types.contains(NSPasteboard.PasteboardType(UTType.fileURL.identifier))
            || types.contains(where: { $0.rawValue == "com.apple.NSFilePromiseItemMetaData" || $0.rawValue.hasPrefix("com.apple.pasteboard.promised-file") })
            || info.draggingPasteboard.canReadObject(forClasses: [NSFilePromiseReceiver.self], options: nil)
    }

    private func point(_ info: NSDraggingInfo) -> (Int, Int) {
        let p = convert(info.draggingLocation, from: nil)
        return (Int(p.x.rounded()), Int((isFlipped ? p.y : bounds.height - p.y).rounded()))
    }

    private func send(_ ev: [String: Any]) { onDrag?(Core.json(ev)) }

    override func draggingEntered(_ info: NSDraggingInfo) -> NSDragOperation {
        external = isExternal(info)
        guard external else { return super.draggingEntered(info) }
        let (x, y) = point(info)
        send(["type": "drag", "state": "over", "x": x, "y": y])
        return .copy
    }

    override func draggingUpdated(_ info: NSDraggingInfo) -> NSDragOperation {
        guard external else { return super.draggingUpdated(info) }
        if Date().timeIntervalSince(last) > 0.05 {
            last = Date()
            let (x, y) = point(info)
            send(["type": "drag", "state": "over", "x": x, "y": y])
        }
        return .copy
    }

    override func draggingExited(_ info: NSDraggingInfo?) {
        guard external else { return super.draggingExited(info) }
        external = false
        send(["type": "drag", "state": "leave"])
    }

    override func prepareForDragOperation(_ info: NSDraggingInfo) -> Bool {
        external ? true : super.prepareForDragOperation(info)
    }

    override func performDragOperation(_ info: NSDraggingInfo) -> Bool {
        guard external else { return super.performDragOperation(info) }
        external = false
        let (x, y) = point(info)
        let pb = info.draggingPasteboard
        var files = (pb.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] ?? []).map { $0.path }
        let promises = pb.readObjects(forClasses: [NSFilePromiseReceiver.self], options: nil) as? [NSFilePromiseReceiver] ?? []
        if promises.isEmpty || !files.isEmpty {
            send(["type": "drop", "files": files, "x": x, "y": y])
            return true
        }
        // emails from Mail / Outlook arrive as promises: have them written into the app's folder first
        let dest = Bridge.dataDir.appendingPathComponent("dropped/\(UUID().uuidString.prefix(8))")
        try? FileManager.default.createDirectory(at: dest, withIntermediateDirectories: true)
        let group = DispatchGroup()
        let lock = NSLock()
        for p in promises {
            group.enter()
            p.receivePromisedFiles(atDestination: dest, options: [:], operationQueue: OperationQueue()) { url, err in
                if err == nil { lock.lock(); files.append(url.path); lock.unlock() }
                group.leave()
            }
        }
        group.notify(queue: .main) { [weak self] in self?.send(["type": "drop", "files": files, "x": x, "y": y]) }
        return true
    }
}
