import Foundation
#if canImport(CryptoKit)
import CryptoKit

enum Hashing {
    /// SHA-256 en streaming (buffer de 1 MiB): nunca carga el archivo completo en memoria.
    static func sha256(of url: URL, progress: ((Double) -> Void)? = nil) throws -> String {
        let handle = try FileHandle(forReadingFrom: url)
        defer { try? handle.close() }
        let total = (try? FileManager.default.attributesOfItem(atPath: url.path)[.size] as? NSNumber)?.int64Value ?? 0
        var hasher = SHA256()
        var read: Int64 = 0
        while true {
            let chunk = try handle.read(upToCount: 1_048_576) ?? Data()
            if chunk.isEmpty { break }
            hasher.update(data: chunk)
            read += Int64(chunk.count)
            if total > 0 { progress?(Double(read) / Double(total)) }
        }
        return hasher.finalize().map { String(format: "%02x", $0) }.joined()
    }
}
#else
enum Hashing {
    static func sha256(of url: URL, progress: ((Double) -> Void)? = nil) throws -> String {
        throw APIError(status: 0, code: "unsupported", message: "SHA-256 requiere CryptoKit (solo Apple)")
    }
}
#endif
