import Foundation
#if canImport(ActivityKit) && os(iOS)   // ActivityKit existe en el SDK de macOS, pero sin Live Activities
import ActivityKit

/// Compartido entre la app (que inicia/actualiza) y la extensión de widgets (que la dibuja).
/// La carga NO depende de que la Live Activity siga activa.
struct TransferActivityAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        var fraction: Double          // 0...1
        var sentBytes: Int64
        var totalBytes: Int64
        var bytesPerSecond: Double
        var etaSeconds: Double        // <0 = desconocido
        var status: Status
    }
    enum Status: String, Codable, Hashable { case preparing, uploading, paused, waiting, completing, done, failed }

    var jobID: String
    var fileCount: Int
}
#endif
