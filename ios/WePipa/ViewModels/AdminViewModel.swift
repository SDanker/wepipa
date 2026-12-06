import Foundation
import Observation

@MainActor @Observable
final class AdminViewModel {
    var storage: AdminStorage?
    var stats: AdminStats?
    var transfers: [TransferDTO] = []
    var cleanupResult: String?
    var errorMessage: String?

    func load(model: AppModel) async {
        guard let api = model.api else { return }
        do {
            async let s: AdminStorage = api.send("GET", "/admin/storage")
            async let st: AdminStats = api.send("GET", "/admin/stats")
            async let t: AdminTransfers = api.send("GET", "/admin/transfers", query: [URLQueryItem(name: "limit", value: "100")])
            let a = try await s
            let b = try await st
            let c = try await t
            storage = a; stats = b; transfers = c.items
            model.adminStorage = a
            errorMessage = nil
        } catch { errorMessage = error.localizedDescription }
    }

    func runCleanup(model: AppModel) async {
        guard let api = model.api else { return }
        do {
            let data = try await api.request("POST", "/admin/cleanup/run").0
            cleanupResult = String(data: data, encoding: .utf8)
            await load(model: model)
        } catch { errorMessage = error.localizedDescription }
    }

    func delete(_ t: TransferDTO, model: AppModel) async {
        guard let api = model.api else { return }
        do { try await api.sendVoid("DELETE", "/transfers/\(t.id)"); transfers.removeAll { $0.id == t.id } }
        catch { errorMessage = error.localizedDescription }
    }
}
