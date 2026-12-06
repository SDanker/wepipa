import Foundation
import Observation

@MainActor @Observable
final class ServerSetupViewModel {
    enum Phase: Equatable { case idle, checking, ok, failed(String) }
    var address = AppGroup.defaultServerURL
    var phase: Phase = .idle
    var config: PublicConfig?
    var url: URL?
    var secureConnection = false
    var needsUpdate = false

    /// Normaliza lo que escribe el usuario: añade https://, quita rutas, query y barras finales.
    static func normalize(_ raw: String) -> URL? {
        var s = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !s.isEmpty else { return nil }
        if !s.contains("://") { s = "https://" + s }
        guard var c = URLComponents(string: s), let host = c.host, !host.isEmpty, c.scheme == "https" || c.scheme == "http" else { return nil }
        c.path = ""; c.query = nil; c.fragment = nil; c.user = nil; c.password = nil
        return c.url
    }

    /// Acepta una URL normal o el contenido de un QR (`<esquema>://configure?server=...`).
    func apply(scanned text: String) {
        if let u = URL(string: text), let link = DeepLink.parse(u, scheme: AppGroup.urlScheme), case .configure(let server) = link {
            address = server.absoluteString
        } else { address = text }
    }

    func validate() async {
        guard let u = Self.normalize(address) else { phase = .failed(tr("server.error.invalid_url")); return }
        // HTTPS obligatorio en producción; HTTP solo si la configuración de compilación lo permite (desarrollo/red local).
        if u.scheme == "http" && !AppModel.allowInsecureHTTP { phase = .failed(tr("server.error.https_required")); return }
        phase = .checking; config = nil; url = u; needsUpdate = false
        let client = APIClient(baseURL: u, appVersion: AppModel.appVersion)
        do {
            let c = try await client.publicConfig()     // la validación del certificado TLS la hace URLSession (ATS)
            guard c.apiVersion == "1" else { phase = .failed(tr("server.error.incompatible")); return }
            config = c
            secureConnection = u.scheme == "https"
            needsUpdate = AppModel.isOlder(AppModel.appVersion, than: c.minAppVersion)
            phase = needsUpdate ? .failed(tr("server.error.update_required")) : .ok
        } catch let e as APIError {
            let description = e.localizedDescription
            phase = .failed(e.code == "network" ? tr("server.error.unreachable") + " (\(description))" : description)
        } catch { phase = .failed(error.localizedDescription) }
    }
}
