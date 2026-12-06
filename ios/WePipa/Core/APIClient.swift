import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

private struct AnyEncodable: Encodable {
    let value: Encodable
    func encode(to encoder: Encoder) throws { try value.encode(to: encoder) }
}
private struct Empty: Decodable {}

/// Cliente REST. Todas las restricciones (cuotas, vencimientos) las valida el servidor; la app solo las refleja.
final class APIClient: @unchecked Sendable {
    let baseURL: URL
    private let session: URLSession
    private let auth: AuthSession?
    private let appVersion: String

    init(baseURL: URL, auth: AuthSession? = nil, session: URLSession = .shared, appVersion: String = "1.0.0") {
        self.baseURL = baseURL
        self.auth = auth
        self.session = session
        self.appVersion = appVersion
    }

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        d.dateDecodingStrategy = .custom { decoder in
            let s = try decoder.singleValueContainer().decode(String.self)
            guard let date = DateParser.parse(s) else {
                throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: "Fecha inválida: \(s)"))
            }
            return date
        }
        return d
    }()
    static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .convertToSnakeCase
        return e
    }()

    func url(_ path: String, query: [URLQueryItem] = []) -> URL {
        var comps = URLComponents(url: baseURL.appendingPathComponent("api/v1" + path), resolvingAgainstBaseURL: false)!
        if !query.isEmpty { comps.queryItems = query }
        return comps.url!
    }

    func request(_ method: String, _ path: String, query: [URLQueryItem] = [], body: Encodable? = nil,
                 headers: [String: String] = [:], authenticated: Bool = true, forceRefresh: Bool = false) async throws -> (Data, HTTPURLResponse) {
        var req = URLRequest(url: url(path, query: query))
        req.httpMethod = method
        req.timeoutInterval = 30
        req.setValue("ios", forHTTPHeaderField: "X-Client-Platform")
        req.setValue(appVersion, forHTTPHeaderField: "X-App-Version")
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        if let body {
            req.httpBody = try Self.encoder.encode(AnyEncodable(value: body))
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        for (k, v) in headers { req.setValue(v, forHTTPHeaderField: k) }
        if authenticated, let auth {
            let token = try await auth.token(forceRefresh: forceRefresh)
            req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        let data: Data, resp: URLResponse
        do { (data, resp) = try await session.data(for: req) } catch { throw APIError.network(error) }
        guard let http = resp as? HTTPURLResponse else { throw APIError.invalidResponse }
        if http.statusCode == 401, authenticated, auth != nil, !forceRefresh {
            return try await request(method, path, query: query, body: body, headers: headers, authenticated: true, forceRefresh: true)
        }
        guard (200..<300).contains(http.statusCode) else { throw Self.parseError(data: data, status: http.statusCode) }
        return (data, http)
    }

    func send<T: Decodable>(_ method: String, _ path: String, query: [URLQueryItem] = [], body: Encodable? = nil,
                            headers: [String: String] = [:], authenticated: Bool = true, as type: T.Type = T.self) async throws -> T {
        let (data, _) = try await request(method, path, query: query, body: body, headers: headers, authenticated: authenticated)
        do { return try Self.decoder.decode(T.self, from: data) }
        catch { throw APIError(status: 0, code: "decoding", message: "Respuesta inesperada del servidor: \(error)") }
    }

    func sendVoid(_ method: String, _ path: String, query: [URLQueryItem] = [], body: Encodable? = nil,
                  headers: [String: String] = [:], authenticated: Bool = true) async throws {
        _ = try await request(method, path, query: query, body: body, headers: headers, authenticated: authenticated)
    }

    static func parseError(data: Data, status: Int) -> APIError {
        if let env = try? JSONDecoder().decode(ErrorEnvelope.self, from: data), let e = env.error {
            return APIError(status: status, code: e.code ?? "error", message: e.message ?? "Error \(status)", details: e.details)
        }
        return APIError(status: status, code: "http_\(status)", message: "Error \(status)")
    }

    // MARK: Atajos de endpoints
    func publicConfig() async throws -> PublicConfig { try await send("GET", "/config", authenticated: false) }

    func login(email: String, password: String, totp: String?, device: String) async throws -> AuthResponse {
        try await send("POST", "/auth/login", body: LoginBody(email: email, password: password, deviceName: device, totpCode: totp), authenticated: false)
    }
}
