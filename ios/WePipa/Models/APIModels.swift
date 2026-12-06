import Foundation

/// JSON arbitrario (para el campo `data` de los eventos).
enum JSONValue: Codable, Equatable {
    case string(String), number(Double), bool(Bool), object([String: JSONValue]), array([JSONValue]), null
    init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let v = try? c.decode(Bool.self) { self = .bool(v) }
        else if let v = try? c.decode(Double.self) { self = .number(v) }
        else if let v = try? c.decode(String.self) { self = .string(v) }
        else if let v = try? c.decode([JSONValue].self) { self = .array(v) }
        else { self = .object(try c.decode([String: JSONValue].self)) }
    }
    func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let v): try c.encode(v)
        case .number(let v): try c.encode(v)
        case .bool(let v): try c.encode(v)
        case .object(let v): try c.encode(v)
        case .array(let v): try c.encode(v)
        case .null: try c.encodeNil()
        }
    }
    var stringValue: String? { if case .string(let s) = self { return s }; return nil }
    var intValue: Int? { if case .number(let n) = self { return Int(n) }; return nil }
    subscript(key: String) -> JSONValue? { if case .object(let o) = self { return o[key] }; return nil }
}

struct Branding: Codable, Equatable {
    var name: String
    var logoUrl: String?
    var backgroundUrl: String?
    var primaryColor: String
    var accentColor: String
}
struct Limits: Codable, Equatable {
    var maxFileBytes: Int64
    var maxTransferBytes: Int64
    var chunkMaxBytes: Int64
    var maxFilesPerTransfer: Int
}
struct ExpirationConfig: Codable, Equatable {
    var allowedSeconds: [Int]
    var defaultSeconds: Int
    var maxDays: Int
}
struct Features: Codable, Equatable {
    var guestUploads: Bool
    var registration: Bool
    var passwordProtection: Bool
    var maxDownloads: Bool
    var resumableUploads: Bool
}
struct PublicConfig: Codable, Equatable {
    var name: String
    var branding: Branding
    var serverVersion: String
    var apiVersion: String
    var minAppVersion: String
    var timezone: String
    var limits: Limits
    var expiration: ExpirationConfig
    var features: Features
    var acceptingUploads: Bool

    var cached: CachedConfig {
        CachedConfig(name: name, allowedSeconds: expiration.allowedSeconds, defaultSeconds: expiration.defaultSeconds,
                     maxFileBytes: limits.maxFileBytes, maxTransferBytes: limits.maxTransferBytes)
    }
}

struct User: Codable, Equatable, Identifiable {
    var id: String
    var email: String
    var displayName: String?
    var role: String
    var emailVerified: Bool
    var totpEnabled: Bool?
    var quotaBytes: Int64?
    var isAdmin: Bool { role == "admin" }
}
struct AuthResponse: Codable {
    var accessToken: String
    var refreshToken: String?
    var expiresIn: Int
    var sessionId: String
    var user: User?
}

struct TransferFileDTO: Codable, Equatable, Identifiable {
    var id: String
    var name: String
    var relativePath: String
    var size: Int64
    var mime: String?
    var receivedBytes: Int64?
    var status: String?
    var sha256: String?
}
struct TransferDTO: Codable, Equatable, Identifiable {
    var id: String
    var status: String
    var title: String?
    var senderName: String?
    var message: String?
    var totalBytes: Int64
    var createdAt: Date?
    var completedAt: Date?
    var expiresAt: Date?
    var hardExpiresAt: Date?
    var secondsRemaining: Int
    var downloadCount: Int
    var maxDownloads: Int?
    var passwordProtected: Bool
    var notifyOnDownload: Bool
    var source: String?
    var publicUrl: String?
    var files: [TransferFileDTO]?
    var fileCount: Int?
    var manageToken: String?
    var expirationClamped: Bool?
    var ownerId: String?
    var isActive: Bool { status == "active" }
}
struct TransferList: Codable { var items: [TransferDTO]; var total: Int }

struct PublicFile: Codable, Equatable, Identifiable {
    var id: String
    var name: String
    var relativePath: String
    var size: Int64
    var mime: String?
    var sha256: String?
}
struct PublicInfo: Codable, Equatable {
    var title: String?
    var message: String?
    var senderName: String?
    var expiresAt: Date?
    var secondsRemaining: Int
    var passwordRequired: Bool
    var totalBytes: Int64
    var downloadsRemaining: Int?
    var files: [PublicFile]?
}
struct UnlockResponse: Codable { var downloadToken: String?; var expiresIn: Int }

struct SessionDTO: Codable, Identifiable, Equatable {
    var id: String
    var deviceName: String?
    var platform: String?
    var lastUsedAt: Date?
    var current: Bool
}
struct ActivityEvent: Codable, Identifiable, Equatable {
    var id: Int
    var type: String
    var ts: Date
    var transferId: String?
    var data: [String: JSONValue]?
}

struct AdminStorage: Codable, Equatable {
    var maxBytes: Int64
    var usedBytes: Int64
    var reservedBytes: Int64
    var availableBytes: Int64
    var usageRatio: Double
    var level: String
    var fsFreeBytes: Int64
    var storageAvailable: Bool
}
struct AdminStats: Codable, Equatable {
    var transfersByStatus: [String: Int]
    var users: Int
    var activeSessions: Int
    var transfersBySource: [String: Int]
    var upcomingExpirations: [TransferDTO]
}
struct AdminTransfers: Codable { var items: [TransferDTO] }

// Cuerpos de petición
struct FileIn: Encodable { var name: String; var size: Int64; var relativePath: String; var mime: String?; var sha256: String? }
struct TransferCreate: Encodable {
    var title: String?; var message: String?; var senderName: String?; var senderEmail: String?
    var recipientEmail: String?; var expiresInSeconds: Int?; var password: String?
    var maxDownloads: Int?; var notifyOnDownload: Bool; var files: [FileIn]
}
struct LoginBody: Encodable { var email: String; var password: String; var platform = "ios"; var deviceName: String?; var totpCode: String? }
struct DeviceBody: Encodable { var token: String; var environment: String; var lang: String; var name: String? }
