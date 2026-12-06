import Foundation

enum JobState: String, Codable {
    case preparing, queued, uploading, paused, waitingForNetwork, completing, done, failed, cancelled
    var isActive: Bool { [.preparing, .queued, .uploading, .waitingForNetwork, .completing].contains(self) }
    var isFinished: Bool { self == .done || self == .cancelled }
}

struct UploadFileRecord: Codable, Identifiable, Equatable {
    var id: UUID
    var name: String
    var relativePath: String
    var size: Int64
    var mime: String?
    var localName: String          // archivo dentro de Staging/<job>/
    var sha256: String?
    var serverFileID: String?
    var offset: Int64              // bytes confirmados por el servidor
}

struct UploadJobRecord: Codable, Identifiable, Equatable {
    var id: UUID
    var profileID: UUID
    var title: String?
    var message: String?
    var senderName: String?
    var senderEmail: String?
    var recipientEmail: String?
    var expiresInSeconds: Int?
    var maxDownloads: Int?
    var notifyOnDownload: Bool
    var hasPassword: Bool          // la contraseña vive en el llavero hasta crear la transferencia
    var state: JobState
    var files: [UploadFileRecord]
    var serverTransferID: String?
    var publicURL: String?
    var expiresAt: Date?
    var createdAt: Date
    var error: String?
    var attempts: Int
    var salt: Int                  // se incrementa si hay que recrear la transferencia (nueva Idempotency-Key)
    var hashingProgress: Double

    var totalBytes: Int64 { files.reduce(0) { $0 + $1.size } }
    var confirmedBytes: Int64 { files.reduce(0) { $0 + $1.offset } }
    var displayTitle: String { (title?.isEmpty == false ? title : nil) ?? files.first?.name ?? "—" }
}

struct SendOptions {
    var title: String = ""
    var message: String = ""
    var senderName: String = ""
    var recipientEmail: String = ""
    var expiresInSeconds: Int?
    var password: String = ""
    var maxDownloads: Int?
    var notifyOnDownload: Bool = false
}

/// Archivo elegido por el usuario, ya copiado a un directorio local propio de la app.
struct PickedFile: Identifiable, Equatable {
    let id = UUID()
    var url: URL
    var name: String
    var relativePath: String
    var size: Int64
    var mime: String?
}

struct JobProgress: Equatable {
    var sent: Int64 = 0
    var total: Int64 = 0
    var speed: Double = 0          // bytes/s
    var eta: TimeInterval = .infinity
    var fraction: Double { total > 0 ? min(1, Double(sent) / Double(total)) : 0 }
}

enum JobStore {
    private static var url: URL { AppGroup.directory("State").appendingPathComponent("jobs.json") }
    static func load() -> [UploadJobRecord] {
        guard let d = try? Data(contentsOf: url) else { return [] }
        return (try? JSONDecoder.iso.decode([UploadJobRecord].self, from: d)) ?? []
    }
    static func save(_ jobs: [UploadJobRecord]) {
        guard let d = try? JSONEncoder.iso.encode(jobs) else { return }
        try? d.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }
}

struct DownloadRecord: Codable, Identifiable, Equatable {
    enum State: String, Codable { case queued, downloading, done, failed, cancelled }
    var id: UUID
    var profileID: UUID
    var transferToken: String
    var transferTitle: String?
    var fileID: String
    var name: String
    var relativePath: String
    var size: Int64
    var downloadToken: String?
    var state: State
    var localPath: String?         // relativo al directorio de descargas del perfil
    var error: String?
    var createdAt: Date
    var resumeDataName: String?
}
