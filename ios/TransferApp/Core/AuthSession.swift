import Foundation
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif

/// Almacena el refresh token en el llavero (una entrada por perfil de servidor: sesiones separadas).
struct RefreshTokenStore {
    let profileID: UUID
    var account: String { "refresh.\(profileID.uuidString)" }
    func load() -> String? { KeychainStore.get(account) }
    func save(_ token: String) { KeychainStore.set(token, account: account) }
    func clear() { KeychainStore.delete(account) }
}

/// Access token de corta duración en memoria + rotación del refresh token (una sola renovación a la vez).
actor AuthSession {
    private let baseURL: URL
    private let session: URLSession
    private let store: RefreshTokenStore
    private var accessToken: String?
    private var expiresAt: Date = .distantPast
    private var inFlight: Task<String, Error>?

    init(baseURL: URL, store: RefreshTokenStore, session: URLSession = .shared) {
        self.baseURL = baseURL
        self.store = store
        self.session = session
    }

    var hasRefreshToken: Bool { store.load() != nil }

    func setTokens(access: String, refresh: String?, expiresIn: Int) {
        accessToken = access
        expiresAt = Date().addingTimeInterval(TimeInterval(max(expiresIn - 30, 0)))
        if let refresh { store.save(refresh) }
    }

    func signOut() {
        accessToken = nil
        expiresAt = .distantPast
        store.clear()
    }

    /// Token vigente; renueva si expiró. Lanza `.unauthenticated` si la sesión fue revocada.
    func token(forceRefresh: Bool = false) async throws -> String {
        if !forceRefresh, let t = accessToken, expiresAt > Date() { return t }
        if let task = inFlight { return try await task.value }
        let task = Task<String, Error> { try await self.performRefresh() }
        inFlight = task
        defer { inFlight = nil }
        return try await task.value
    }

    private func performRefresh() async throws -> String {
        guard let refresh = store.load() else { throw APIError.unauthenticated }
        var req = URLRequest(url: baseURL.appendingPathComponent("api/v1/auth/refresh"))
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try JSONSerialization.data(withJSONObject: ["refresh_token": refresh])
        let data: Data, resp: URLResponse
        do { (data, resp) = try await session.data(for: req) } catch { throw APIError.network(error) }
        guard let http = resp as? HTTPURLResponse else { throw APIError.invalidResponse }
        if http.statusCode == 401 || http.statusCode == 403 {
            signOut()   // sesión revocada o token reutilizado: el servidor ya la invalidó
            throw APIError.unauthenticated
        }
        guard http.statusCode == 200 else { throw APIError(status: http.statusCode, code: "refresh_failed", message: "No se pudo renovar la sesión") }
        let out = try APIClient.decoder.decode(AuthResponse.self, from: data)
        setTokens(access: out.accessToken, refresh: out.refreshToken, expiresIn: out.expiresIn)
        return out.accessToken
    }
}
