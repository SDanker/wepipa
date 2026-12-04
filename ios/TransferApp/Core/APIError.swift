import Foundation

struct APIError: Error, LocalizedError, Equatable {
    var status: Int
    var code: String
    var message: String
    var details: JSONValue? = nil

    var errorDescription: String? { message }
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
