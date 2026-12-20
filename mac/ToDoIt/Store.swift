import Foundation
import StoreKit
import AppKit

/// The App Store subscription ($4.99/month, the "ToDo It Premium" group in App Store Connect).
/// The core keeps its own 7-day trial; this only says whether the subscription is active.
@MainActor
final class Store {
    static let shared = Store()
    static let productID = "com.tdargenio.todoit.premium.monthly"
    private var updates: Task<Void, Never>?
    var onChange: ((String) -> Void)?   // purchase status for the page: succeeded, canceled, ...

    func startListening() {
        updates = Task.detached { [weak self] in
            for await result in Transaction.updates {   // renewals, refunds, Ask to Buy, other devices
                if case .verified(let t) = result { await t.finish() }
                await self?.report()
            }
        }
        Task { await report() }
    }

    func isActive() async -> Bool {
        for await result in Transaction.currentEntitlements {
            guard case .verified(let t) = result, t.productID == Store.productID, t.revocationDate == nil else { continue }
            if let end = t.expirationDate, end < Date() { continue }
            return true
        }
        return false
    }

    /// Tell the core (it stores it as the license cache) and the page (it redraws Membership).
    func report(purchase: String? = nil) async {
        let active = await isActive()
        Core.shared.call("license.apple", ["active": active]) { [weak self] _ in
            var ev: [String: Any] = ["type": "license"]
            if let p = purchase { ev["purchase"] = p }
            self?.onChange?(Core.json(ev))
        }
    }

    func purchase() async -> String {
        do {
            guard let product = try await Product.products(for: [Store.productID]).first else { return "not_configured" }
            switch try await product.purchase() {
            case .success(let v):
                guard case .verified(let t) = v else { return "error" }
                await t.finish()
                return "succeeded"
            case .userCancelled: return "canceled"
            case .pending: return "pending"
            @unknown default: return "error"
            }
        } catch {
            NSLog("purchase failed: %@", String(describing: error))
            return "error"
        }
    }

    /// The hidden 5-tap: Apple's own "Redeem code" sheet for the free-access offer codes made in
    /// App Store Connect (Subscriptions > Offer Codes). Apple unlocks it, so it's allowed (rule 3.1.1).
    func redeem() {
        if #available(macOS 15.0, *), let vc = NSApp.mainWindow?.contentViewController ?? NSApp.windows.first?.contentViewController {
            Task {
                do { try await AppStore.presentOfferCodeRedeemSheet(from: vc) }
                catch { NSLog("redeem sheet failed: %@", String(describing: error)); Store.openRedeemPage() }
                await report()
            }
        } else {
            Store.openRedeemPage()
        }
    }

    /// Older macOS: the App Store's redeem page (the code is applied to this Apple Account).
    static func openRedeemPage() {
        if let u = URL(string: "https://apps.apple.com/redeem?ctx=offercodes&id=6849720529") { NSWorkspace.shared.open(u) }
    }

    /// "Restore purchases": ask the App Store for this Apple Account's purchases again.
    func restore() async -> Bool {
        do { try await AppStore.sync() } catch { NSLog("restore failed: %@", String(describing: error)) }
        await report()
        return await isActive()
    }
}
