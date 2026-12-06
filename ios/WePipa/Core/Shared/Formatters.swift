import Foundation

enum Fmt {
    static func bytes(_ n: Int64) -> String {
        if n < 1024 { return "\(n) B" }
        let units = ["KB", "MB", "GB", "TB"]
        var v = Double(n); var i = -1
        repeat { v /= 1024; i += 1 } while v >= 1024 && i < units.count - 1
        let digits = v >= 100 ? 0 : 1
        return String(format: "%.\(digits)f %@", v, units[i])
    }

    /// 90061 -> "1d 1h"; 3700 -> "1h 1min"; 75 -> "1min 15s"
    static func duration(_ seconds: TimeInterval) -> String {
        guard seconds.isFinite, seconds >= 0 else { return "–" }
        let s = Int(seconds)
        let d = s / 86400, h = (s % 86400) / 3600, m = (s % 3600) / 60, sec = s % 60
        if d > 0 { return "\(d)d \(h)h" }
        if h > 0 { return "\(h)h \(m)min" }
        if m > 0 { return "\(m)min \(sec)s" }
        return "\(sec)s"
    }

    static func expiry(seconds: Int, spanish: Bool) -> String {
        if seconds < 86400 {
            let h = seconds / 3600
            return spanish ? "\(h) hora\(h == 1 ? "" : "s")" : "\(h) hour\(h == 1 ? "" : "s")"
        }
        let d = seconds / 86400
        return spanish ? "\(d) día\(d == 1 ? "" : "s")" : "\(d) day\(d == 1 ? "" : "s")"
    }

    static func percent(_ ratio: Double) -> String { String(format: "%.0f%%", max(0, min(1, ratio)) * 100) }
}

enum DateParser {
    /// Acepta ISO-8601 con 0 a 6 decimales (Python emite microsegundos, que ISO8601DateFormatter no siempre admite).
    static func parse(_ s: String) -> Date? {
        var str = s
        if let dot = str.firstIndex(of: ".") {
            var end = str.index(after: dot)
            while end < str.endIndex, str[end].isNumber { end = str.index(after: end) }
            let digits = str[str.index(after: dot)..<end]
            let trimmed = String(digits.prefix(3)).padding(toLength: 3, withPad: "0", startingAt: 0)
            str = String(str[..<dot]) + "." + trimmed + String(str[end...])
        }
        let withFrac = ISO8601DateFormatter(); withFrac.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let d = withFrac.date(from: str) { return d }
        let plain = ISO8601DateFormatter(); plain.formatOptions = [.withInternetDateTime]
        return plain.date(from: str)
    }
}

/// Planificador de fragmentos (lógica pura y probada).
enum ChunkPlanner {
    struct Chunk: Equatable { let fileIndex: Int; let offset: Int64; let length: Int }

    /// Siguiente fragmento pendiente: archivos en orden, cada uno desde su offset confirmado.
    static func next(sizes: [Int64], offsets: [Int64], chunkSize: Int) -> Chunk? {
        precondition(sizes.count == offsets.count)
        for i in sizes.indices where offsets[i] < sizes[i] {
            let remaining = sizes[i] - offsets[i]
            return Chunk(fileIndex: i, offset: offsets[i], length: Int(min(Int64(chunkSize), remaining)))
        }
        return nil
    }

    /// Tamaño de fragmento según la red: más pequeño en datos móviles (menos retransmisión ante cortes).
    static func chunkSize(serverMax: Int64, cellular: Bool) -> Int {
        let preferred: Int64 = cellular ? 8 * 1024 * 1024 : 32 * 1024 * 1024
        return Int(max(1024 * 1024, min(preferred, serverMax)))
    }
}

extension String {
    var nilIfEmpty: String? { trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : self }
}
