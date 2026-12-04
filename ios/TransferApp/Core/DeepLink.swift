import Foundation

/// Rutas aceptadas:
///  - https://<servidor>/d/<token>                       (Universal Link)
///  - <esquema>://d?server=<url>&token=<token>            (desde la web: "Abrir en la app")
///  - <esquema>://configure?server=<url>                  (QR de configuración)
///  - <esquema>://transfers | send | activity             (notificaciones y widgets)
enum DeepLink: Equatable {
    case receive(server: URL, token: String)
    case configure(server: URL)
    case tab(String)

    static func parse(_ url: URL, scheme: String) -> DeepLink? {
        if url.scheme == "https" || url.scheme == "http" {
            let parts = url.pathComponents.filter { $0 != "/" }
            guard parts.count == 2, parts[0] == "d", Self.validToken(parts[1]) else { return nil }
            var c = URLComponents(); c.scheme = url.scheme; c.host = url.host; c.port = url.port
            return c.url.map { .receive(server: $0, token: parts[1]) }
        }
        guard url.scheme == scheme else { return nil }
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        func q(_ n: String) -> String? { items.first { $0.name == n }?.value }
        switch url.host {
        case "d":
            guard let s = q("server").flatMap(URL.init(string:)), let t = q("token"), validToken(t), s.host != nil else { return nil }
            return .receive(server: s, token: t)
        case "configure":
            guard let s = q("server").flatMap(URL.init(string:)), s.host != nil else { return nil }
            return .configure(server: s)
        case "transfers", "send", "activity", "home", "profile":
            return .tab(url.host!)
        default: return nil
        }
    }

    static func validToken(_ t: String) -> Bool {
        !t.isEmpty && t.count <= 64 && t.allSatisfy { $0.isLetter || $0.isNumber || $0 == "-" || $0 == "_" }
    }
}
