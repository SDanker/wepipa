import Foundation

// MARK: - Perfiles de servidor

struct ServerProfile: Codable, Identifiable, Equatable, Hashable {
    let id: UUID
    var name: String
    var url: URL
    var lastUsed: Date

    var host: String { url.host ?? url.absoluteString }
}

/// Persistencia de perfiles en el App Group (la Share Extension necesita saber cuál está activo).
enum ProfileStore {
    private static let listKey = "profiles.v1"
    private static let activeKey = "profiles.active"

    static func load(defaults: UserDefaults = AppGroup.defaults) -> [ServerProfile] {
        guard let data = defaults.data(forKey: listKey) else { return [] }
        return (try? JSONDecoder.iso.decode([ServerProfile].self, from: data)) ?? []
    }
    static func save(_ profiles: [ServerProfile], defaults: UserDefaults = AppGroup.defaults) {
        if let data = try? JSONEncoder.iso.encode(profiles) { defaults.set(data, forKey: listKey) }
    }
    static func activeID(defaults: UserDefaults = AppGroup.defaults) -> UUID? {
        defaults.string(forKey: activeKey).flatMap(UUID.init(uuidString:))
    }
    static func setActive(_ id: UUID?, defaults: UserDefaults = AppGroup.defaults) {
        defaults.set(id?.uuidString, forKey: activeKey)
    }
    static func active(defaults: UserDefaults = AppGroup.defaults) -> ServerProfile? {
        let all = load(defaults: defaults)
        return all.first { $0.id == activeID(defaults: defaults) } ?? all.first
    }
}

extension JSONDecoder {
    static var iso: JSONDecoder { let d = JSONDecoder(); d.dateDecodingStrategy = .iso8601; return d }
}
extension JSONEncoder {
    static var iso: JSONEncoder { let e = JSONEncoder(); e.dateEncodingStrategy = .iso8601; return e }
}

// MARK: - Bandeja de salida (Share Extension -> app principal)

struct OutboxFile: Codable, Equatable {
    var name: String
    var relativePath: String
    var size: Int64
    var mime: String?
    var storedName: String   // nombre del archivo dentro de la carpeta de la entrada
}

struct OutboxManifest: Codable, Identifiable, Equatable {
    var id: UUID
    var profileID: UUID
    var createdAt: Date
    var title: String?
    var message: String?
    var expiresInSeconds: Int?
    var hasPassword: Bool      // la contraseña viaja por el llavero compartido (nunca en el manifiesto)
    var files: [OutboxFile]
}

enum Outbox {
    static var root: URL { AppGroup.directory("Outbox") }
    static func folder(for id: UUID) -> URL { root.appendingPathComponent(id.uuidString, isDirectory: true) }
    static let manifestName = "manifest.json"
    static func passwordAccount(_ id: UUID) -> String { "outbox.password.\(id.uuidString)" }

    static func pending() -> [OutboxManifest] {
        let fm = FileManager.default
        guard let dirs = try? fm.contentsOfDirectory(at: root, includingPropertiesForKeys: nil) else { return [] }
        return dirs.compactMap { dir in
            guard let data = try? Data(contentsOf: dir.appendingPathComponent(manifestName)) else { return nil }
            return try? JSONDecoder.iso.decode(OutboxManifest.self, from: data)
        }.sorted { $0.createdAt < $1.createdAt }
    }
}

// MARK: - Configuración pública en caché (la usa la Share Extension sin red)

struct CachedConfig: Codable {
    var name: String
    var allowedSeconds: [Int]
    var defaultSeconds: Int
    var maxFileBytes: Int64
    var maxTransferBytes: Int64

    static func load(profileID: UUID, defaults: UserDefaults = AppGroup.defaults) -> CachedConfig? {
        guard let d = defaults.data(forKey: "config.\(profileID.uuidString)") else { return nil }
        return try? JSONDecoder().decode(CachedConfig.self, from: d)
    }
    func save(profileID: UUID, defaults: UserDefaults = AppGroup.defaults) {
        if let d = try? JSONEncoder().encode(self) { defaults.set(d, forKey: "config.\(profileID.uuidString)") }
    }
}

// MARK: - Datos para widgets (sin tokens; solo lo mínimo)

struct WidgetSnapshot: Codable, Equatable {
    struct Item: Codable, Equatable { var title: String; var secondsRemaining: Int; var totalBytes: Int64 }
    struct Admin: Codable, Equatable { var usageRatio: Double; var availableBytes: Int64; var maxBytes: Int64; var level: String; var storageAvailable: Bool }
    var updatedAt: Date
    var serverName: String
    var activeCount: Int
    var uploadingCount: Int
    var expiringSoonCount: Int
    var latest: [Item]
    var admin: Admin?

    /// Igualdad de contenido ignorando `updatedAt`: evita recargar los widgets (presupuesto limitado de WidgetKit) sin cambios reales.
    func sameContent(as other: WidgetSnapshot?) -> Bool {
        guard var o = other else { return false }
        o.updatedAt = updatedAt
        return o == self
    }

    static let key = "widget.snapshot.v1"
    static func load(defaults: UserDefaults = AppGroup.defaults) -> WidgetSnapshot? {
        guard let d = defaults.data(forKey: key) else { return nil }
        return try? JSONDecoder.iso.decode(WidgetSnapshot.self, from: d)
    }
    func save(defaults: UserDefaults = AppGroup.defaults) {
        if let d = try? JSONEncoder.iso.encode(self) { defaults.set(d, forKey: Self.key) }
    }
    static var placeholder: WidgetSnapshot {
        WidgetSnapshot(updatedAt: Date(), serverName: "Transfer", activeCount: 3, uploadingCount: 1, expiringSoonCount: 1,
                       latest: [Item(title: "Fotos", secondsRemaining: 86400, totalBytes: 52_000_000)], admin: nil)
    }
}
