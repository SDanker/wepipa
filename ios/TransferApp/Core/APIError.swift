import Foundation

struct APIError: Error, LocalizedError, Equatable {
    var status: Int
    var code: String
    var message: String
    var details: JSONValue? = nil

    var errorDescription: String? {
        let key: String
        switch code {
        case "invalid_response", "decoding": key = "error.invalid_response"
        case "unauthorized", "session_revoked": key = "error.session_invalid"
        case "invalid_credentials": key = "login.error.credentials"
        case "invalid_mfa_code": key = "login.error.code"
        case "rate_limited": key = "login.error.rate_limited"
        case "invalid_password": key = "receive.wrong_password"
        case "transfer_expired": key = "receive.error.expired"
        case "transfer_deleted": key = "receive.error.deleted"
        case "download_limit_reached": key = "receive.error.limit"
        case "file_too_large": key = "send.error.file_too_large"
        case "transfer_too_large": key = "send.error.transfer_too_large"
        case "too_many_files": key = "send.error.too_many"
        case "insufficient_storage": key = "error.storage_full"
        case "short_read": key = "error.file_changed"
        default: return message
        }
        return NSLocalizedString(key, comment: "")
    }
    var isUnauthenticated: Bool { status == 401 }
    var isGone: Bool { status == 404 || status == 410 }
    /// Errores definitivos (no tiene sentido reintentar automáticamente).
    var isPermanent: Bool { (400..<500).contains(status) && status != 408 && status != 429 && status != 409 }

    static let invalidResponse = APIError(status: 0, code: "invalid_response", message: "Respuesta inválida del servidor")
    static let unauthenticated = APIError(status: 401, code: "unauthorized", message: "Sesión no válida")

    static func network(_ error: Error) -> APIError {
        APIError(status: 0, code: "network", message: (error as NSError).localizedDescription)
    }
}

struct ErrorEnvelope: Decodable {
    struct Body: Decodable { var code: String?; var message: String?; var details: JSONValue? }
    var error: Body?
}
