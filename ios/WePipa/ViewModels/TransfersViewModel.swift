import Foundation
import Observation

@MainActor @Observable
final class TransfersViewModel {
    enum Scope: String, CaseIterable { case sent, received }
    var scope: Scope = .sent
    var items: [TransferDTO] = []
    var loading = false
    var errorMessage: String?

    func load(model: AppModel) async {
        guard let api = model.api else { return }
        loading = true; defer { loading = false }
        do {
            let list: TransferList = try await api.send("GET", "/transfers", query: [
                URLQueryItem(name: "limit", value: "200"), URLQueryItem(name: "role", value: scope.rawValue)])
            items = list.items
            if scope == .sent { model.transfers = list.items }
            errorMessage = nil
            await model.refreshTransfers()
        } catch { errorMessage = error.localizedDescription }
    }

    func delete(_ t: TransferDTO, model: AppModel) async {
        guard let api = model.api else { return }
        do { try await api.sendVoid("DELETE", "/transfers/\(t.id)"); items.removeAll { $0.id == t.id }; Haptics.success() }
        catch { errorMessage = error.localizedDescription; Haptics.error() }
    }

    /// El servidor decide el límite (30 días desde la finalización original); aquí solo se refleja el resultado.
    func setExpiry(_ t: TransferDTO, seconds: Int, model: AppModel) async -> String? {
        guard let api = model.api else { return nil }
        struct Body: Encodable { var expiresInSeconds: Int }
        do {
            let updated: TransferDTO = try await api.send("PATCH", "/transfers/\(t.id)", body: Body(expiresInSeconds: seconds))
            if let i = items.firstIndex(where: { $0.id == t.id }) { items[i] = updated }
            return updated.expirationClamped == true ? tr("detail.expiry_clamped") : nil
        } catch { errorMessage = error.localizedDescription; return nil }
    }
}
