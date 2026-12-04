import Foundation

/// Identificadores configurables por xcconfig (Info.plist los expone). Compartido por app, Share Extension y widgets.
enum AppGroup {
    static var identifier: String {
        (Bundle.main.object(forInfoDictionaryKey: "AppGroupID") as? String) ?? "group.com.example.transfer"
    }
    /// Grupo de llavero compartido (incluye el prefijo del equipo).
    static var keychainGroup: String? {
        let v = Bundle.main.object(forInfoDictionaryKey: "KeychainGroup") as? String
        return (v?.isEmpty ?? true) ? nil : v
    }
    static var urlScheme: String {
        (Bundle.main.object(forInfoDictionaryKey: "AppURLScheme") as? String) ?? "transferapp"
    }
    static var apnsEnvironment: String {
        (Bundle.main.object(forInfoDictionaryKey: "APNSEnvironment") as? String) ?? "production"
    }
    static var defaultServerURL: String {
        (Bundle.main.object(forInfoDictionaryKey: "DefaultServerURL") as? String) ?? ""
    }

    static var defaults: UserDefaults { UserDefaults(suiteName: identifier) ?? .standard }

    static var containerURL: URL {
        let fallback = FileManager.default.temporaryDirectory.appendingPathComponent("group-fallback", isDirectory: true)
        #if os(Linux)
        return fallback   // solo para compilar/probar la lógica en Linux
        #else
        return FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: identifier) ?? fallback
        #endif
    }

    /// Crea (si hace falta) y devuelve un subdirectorio del contenedor compartido.
    static func directory(_ path: String) -> URL {
        let url = containerURL.appendingPathComponent(path, isDirectory: true)
        try? FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }
}
