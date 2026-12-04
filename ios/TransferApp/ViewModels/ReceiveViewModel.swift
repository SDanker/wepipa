import Foundation
import Observation

@MainActor @Observable
final class ReceiveViewModel {
    var info: PublicInfo?
    var loading = true
    var errorKey: String?
    var password = ""
    var downloadToken: String?
    var unlockError: String?
    var needsServer = false
    let request: ReceiveRequest

    init(request: ReceiveRequest) { self.request = request }

    private func client(model: AppModel) -> (APIClient, ServerProfile)? {
        guard let p = model.profiles.first(where: { $0.url.host == request.server.host && $0.url.port == request.server.port }) else { return nil }
        return (model.client(for: p), p)
    }

    /// Descargar nunca exige cuenta: se usa un cliente sin sesión. Si el servidor no está guardado, se guarda al descargar.
    func load(model: AppModel) async {
        loading = true; errorKey = nil
        let c = client(model: model)?.0 ?? APIClient(baseURL: request.server, appVersion: AppModel.appVersion)
        do {
            info = try await c.send("GET", "/d/\(request.token)", headers: downloadToken.map { ["X-Download-Token": $0] } ?? [:], authenticated: false)
        } catch let e as APIError {
            errorKey = Self.errorKey(e)
        } catch { errorKey = "receive.error.network" }
        loading = false
    }

    static func errorKey(_ e: APIError) -> String {
        switch e.code {
        case "transfer_expired": return "receive.error.expired"
        case "transfer_deleted": return "receive.error.deleted"
        case "download_limit_reached": return "receive.error.limit"
        case "not_found": return "receive.error.not_found"
        default: return e.status == 0 ? "receive.error.network" : "receive.error.generic"
        }
    }

    func unlock(model: AppModel) async {
        unlockError = nil
        let c = client(model: model)?.0 ?? APIClient(baseURL: request.server, appVersion: AppModel.appVersion)
        struct Body: Encodable { var password: String }
        do {
            let r: UnlockResponse = try await c.send("POST", "/d/\(request.token)/unlock", body: Body(password: password), authenticated: false)
            downloadToken = r.downloadToken
            await load(model: model)
        } catch let e as APIError { unlockError = e.code == "invalid_password" ? tr("receive.wrong_password") : e.message; Haptics.error() }
        catch { unlockError = error.localizedDescription }
    }

    func download(_ files: [PublicFile], model: AppModel) {
        guard let info else { return }
        var profile = client(model: model)?.1
        if profile == nil {   // servidor desconocido: se guarda como perfil (sin sesión) para poder descargar y conservar los archivos
            let p = ServerProfile(id: UUID(), name: request.server.host ?? "Server", url: request.server, lastUsed: Date())
            model.profiles.append(p); ProfileStore.save(model.profiles)
            if model.activeProfile == nil { model.activeProfile = p; ProfileStore.setActive(p.id) }
            profile = p
        }
        guard let profile else { return }
        model.downloads.enqueue(files: files, transferToken: request.token, title: info.title, downloadToken: downloadToken, profile: profile)
        Haptics.success()
    }
}
