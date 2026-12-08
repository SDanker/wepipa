import Foundation
import Observation
#if os(macOS)
import AppKit
#else
import UIKit
#endif
import UserNotifications

enum AppPhase { case launching, needsServer, needsLogin, ready }
enum AppTab: String, CaseIterable { case home, send, transfers, activity, profile }
struct ReceiveRequest: Identifiable, Equatable { let id = UUID(); let server: URL; let token: String }

/// Estado global. Cada perfil de servidor tiene su propia sesión (llavero), caché y descargas.
@MainActor @Observable
final class AppModel {
    static let shared = AppModel()

    var phase: AppPhase = .launching
    var tab: AppTab = .home
    var profiles: [ServerProfile] = []
    var activeProfile: ServerProfile?
    var config: PublicConfig?
    var user: User?
    var receiveRequest: ReceiveRequest?
    var configureURL: URL?
    var openTransferID: String?
    var isLocked = false
    var updateRequired: String?
    var transfers: [TransferDTO] = []
    var adminStorage: AdminStorage?
    var pushToken: String?

    let uploads = UploadManager()
    let downloads = DownloadManager()
    let liveActivities = LiveActivityManager()

    @ObservationIgnored private var clients: [UUID: APIClient] = [:]
    @ObservationIgnored private var auths: [UUID: AuthSession] = [:]
    @ObservationIgnored private var started = false
    @ObservationIgnored private var bootstrapped = false
    @ObservationIgnored private var lastBackground: Date?

    static var appVersion: String { (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String) ?? "1.0.0" }
    static var allowInsecureHTTP: Bool { (Bundle.main.object(forInfoDictionaryKey: "AllowInsecureHTTP") as? String) == "YES" }

    var api: APIClient? { activeProfile.map(client(for:)) }
    var isAdmin: Bool { user?.isAdmin ?? false }
    var branding: Branding? { config?.branding }

    // MARK: Arranque

    /// Idempotente: también lo invoca el AppDelegate cuando iOS relanza la app en segundo plano para entregar eventos de URLSession.
    func startServices() {
        guard !started else { return }
        started = true
        AppSettings.registerDefaults()
        if ProcessInfo.processInfo.arguments.contains("-uitest-reset") { ProfileStore.save([]); ProfileStore.setActive(nil) }   // solo pruebas de UI
        profiles = ProfileStore.load()
        activeProfile = ProfileStore.active()
        uploads.clientProvider = { [weak self] id in self?.client(forID: id) }
        uploads.profileProvider = { [weak self] id in self?.profiles.first { $0.id == id } }
        downloads.profileProvider = { [weak self] id in self?.profiles.first { $0.id == id } }
        uploads.onJobsChanged = { [weak self] in self?.jobsChanged() }
        uploads.onProgress = { [weak self] job, p in self?.liveActivities.update(job: job, progress: p) }
        NetworkMonitor.shared.onChange = { [weak self] in self?.uploads.applyNetworkPolicy() }
        uploads.start()
        downloads.start()
    }

    func bootstrap() async {
        // Todas las ventanas comparten el modelo; reservar el arranque antes del primer await.
        guard !bootstrapped else { return }
        bootstrapped = true
        startServices()
        guard let profile = activeProfile else { phase = .needsServer; return }
        await restoreSession(for: profile)
    }

    private func restoreSession(for profile: ServerProfile) async {
        let auth = authSession(for: profile)
        guard await auth.hasRefreshToken else { phase = .needsLogin; await loadConfig(); return }
        user = Self.cachedUser(profile.id)
        phase = user == nil ? .launching : .ready
        do {
            _ = try await auth.token()
            let me: User = try await client(for: profile).send("GET", "/me")
            user = me
            Self.cacheUser(me, profile.id)
            phase = .ready
            await afterLogin()
        } catch let e as APIError where e.isUnauthenticated {
            user = nil; phase = .needsLogin
        } catch {
            if user != nil { phase = .ready } else { phase = .needsLogin }   // sin red: se usa el usuario en caché
            await loadConfig()
        }
    }

    private func afterLogin() async {
        await loadConfig()
        uploads.applyNetworkPolicy()
        await uploads.reconcile()
        ingestOutbox()
        await registerForPush()
        await refreshTransfers()
    }

    // MARK: Perfiles

    func client(for profile: ServerProfile) -> APIClient {
        if let c = clients[profile.id] { return c }
        let c = APIClient(baseURL: profile.url, auth: authSession(for: profile), appVersion: Self.appVersion)
        clients[profile.id] = c
        return c
    }
    private func client(forID id: UUID) -> APIClient? { profiles.first { $0.id == id }.map(client(for:)) }

    func authSession(for profile: ServerProfile) -> AuthSession {
        if let a = auths[profile.id] { return a }
        let a = AuthSession(baseURL: profile.url, store: RefreshTokenStore(profileID: profile.id))
        auths[profile.id] = a
        return a
    }

    func addProfile(name: String, url: URL) {
        if let existing = profiles.first(where: { $0.url == url }) { switchProfile(existing.id); return }
        let p = ServerProfile(id: UUID(), name: name, url: url, lastUsed: Date())
        profiles.append(p)
        ProfileStore.save(profiles)
        switchProfile(p.id)
    }

    func switchProfile(_ id: UUID) {
        guard let p = profiles.first(where: { $0.id == id }) else { return }
        activeProfile = p
        ProfileStore.setActive(id)
        config = nil; user = nil; transfers = []; adminStorage = nil
        SnapshotWriter.clear()
        phase = .launching
        Task { await restoreSession(for: p) }
    }

    /// Quita un servidor: cierra la sesión, borra credenciales y datos locales de ese perfil.
    func removeProfile(_ id: UUID) async {
        if let p = profiles.first(where: { $0.id == id }) {
            try? await client(for: p).sendVoid("POST", "/auth/logout")
            await authSession(for: p).signOut()
            downloads.purge(profileID: id)
            Self.cacheUser(nil, id)
        }
        profiles.removeAll { $0.id == id }
        clients[id] = nil; auths[id] = nil
        ProfileStore.save(profiles)
        if activeProfile?.id == id {
            if let next = profiles.first { switchProfile(next.id) }
            else { activeProfile = nil; ProfileStore.setActive(nil); config = nil; user = nil; SnapshotWriter.clear(); phase = .needsServer }
        }
    }

    // MARK: Sesión

    func login(email: String, password: String, totp: String?) async throws {
        guard let profile = activeProfile else { return }
        let c = client(for: profile)
        let res = try await c.login(email: email, password: password, totp: totp, device: Self.deviceName)
        await authSession(for: profile).setTokens(access: res.accessToken, refresh: res.refreshToken, expiresIn: res.expiresIn)
        user = res.user
        if let u = res.user { Self.cacheUser(u, profile.id) }
        phase = .ready
        Haptics.success()
        await afterLogin()
    }

    func logout() async {
        guard let profile = activeProfile else { return }
        try? await client(for: profile).sendVoid("POST", "/auth/logout")   // el servidor también elimina el token push de esta sesión
        await authSession(for: profile).signOut()
        Self.cacheUser(nil, profile.id)
        user = nil; transfers = []; adminStorage = nil
        SnapshotWriter.clear()
        phase = .needsLogin
    }

    func deleteAccount(password: String) async throws {
        guard let profile = activeProfile else { return }
        struct Body: Encodable { var password: String }
        try await client(for: profile).sendVoid("POST", "/me/delete", body: Body(password: password))
        await removeProfile(profile.id)
    }

    private static func cacheUser(_ u: User?, _ id: UUID) {
        let key = "user.\(id.uuidString)"
        if let u, let d = try? JSONEncoder().encode(u) { UserDefaults.standard.set(d, forKey: key) } else { UserDefaults.standard.removeObject(forKey: key) }
    }
    private static func cachedUser(_ id: UUID) -> User? {
        UserDefaults.standard.data(forKey: "user.\(id.uuidString)").flatMap { try? JSONDecoder().decode(User.self, from: $0) }
    }

    // MARK: Datos

    func loadConfig() async {
        guard let profile = activeProfile else { return }
        do {
            let c = try await client(for: profile).publicConfig()
            config = c
            c.cached.save(profileID: profile.id)
            UserDefaults.standard.set(Int(c.limits.chunkMaxBytes), forKey: "chunkMax.\(profile.id.uuidString)")
            if let i = profiles.firstIndex(where: { $0.id == profile.id }), profiles[i].name != c.name {
                profiles[i].name = c.name; ProfileStore.save(profiles)
            }
            updateRequired = Self.isOlder(Self.appVersion, than: c.minAppVersion) ? c.minAppVersion : nil
        } catch { /* sin red: se conserva la última configuración */ }
    }

    static func isOlder(_ a: String, than b: String) -> Bool {
        func t(_ s: String) -> [Int] { s.split(separator: ".").map { Int($0) ?? 0 } }
        let x = t(a), y = t(b)
        for i in 0..<max(x.count, y.count) {
            let l = i < x.count ? x[i] : 0, r = i < y.count ? y[i] : 0
            if l != r { return l < r }
        }
        return false
    }

    func refreshTransfers() async {
        guard let api, user != nil else { return }
        if let list: TransferList = try? await api.send("GET", "/transfers", query: [URLQueryItem(name: "limit", value: "100")]) {
            transfers = list.items
        }
        if isAdmin { adminStorage = try? await api.send("GET", "/admin/storage") }
        writeSnapshot()
    }

    private func jobsChanged() {
        writeSnapshot()
        for j in uploads.jobs where j.state.isActive || j.state == .done || j.state == .failed { liveActivities.update(job: j, progress: uploads.progress[j.id]) }
        if uploads.jobs.contains(where: { $0.state == .done }) { Task { await refreshTransfers() } }
    }

    private func writeSnapshot() {
        guard user != nil, let name = config?.name ?? activeProfile?.name else { return }
        SnapshotWriter.write(serverName: name, transfers: transfers, uploading: uploads.jobs.filter { $0.state.isActive }.count, admin: adminStorage)
    }

    // MARK: Notificaciones push

    func registerForPush() async {
        guard user != nil else { return }
        let granted = await LocalNotifier.requestAuthorization()
        #if os(macOS)
        if granted { NSApplication.shared.registerForRemoteNotifications() }
        #else
        if granted { UIApplication.shared.registerForRemoteNotifications() }
        #endif
    }

    /// Nombre del equipo que se muestra en las sesiones y dispositivos del servidor.
    static var deviceName: String {
        #if os(macOS)
        Host.current().localizedName ?? "Mac"
        #else
        UIDevice.current.name
        #endif
    }

    func deviceTokenReceived(_ token: String) {
        pushToken = token
        guard let api, user != nil else { return }
        Task {
            let lang = Locale.current.language.languageCode?.identifier == "en" ? "en" : "es"
            let body = DeviceBody(token: token, environment: AppGroup.apnsEnvironment, lang: lang, name: Self.deviceName)
            try? await api.sendVoid("POST", "/devices", body: body)
        }
    }

    // MARK: Bandeja de salida (Share Extension)

    func ingestOutbox() {
        guard let profile = activeProfile else { return }
        for m in Outbox.pending() where m.profileID == profile.id {
            let folder = Outbox.folder(for: m.id)
            let files = m.files.map { f in
                PickedFile(url: folder.appendingPathComponent(f.storedName), name: f.name, relativePath: f.relativePath, size: f.size, mime: f.mime)
            }
            var opts = SendOptions()
            opts.title = m.title ?? ""; opts.message = m.message ?? ""; opts.expiresInSeconds = m.expiresInSeconds
            if m.hasPassword, let pw = KeychainStore.get(Outbox.passwordAccount(m.id)) { opts.password = pw }
            KeychainStore.delete(Outbox.passwordAccount(m.id))
            uploads.enqueue(files: files, options: opts, profile: profile, senderEmail: user?.email, jobID: m.id)
            try? FileManager.default.removeItem(at: folder.appendingPathComponent(Outbox.manifestName))
            try? FileManager.default.removeItem(at: folder)
            tab = .transfers
        }
    }

    // MARK: Enlaces profundos

    func handle(url: URL) {
        guard let link = DeepLink.parse(url, scheme: AppGroup.urlScheme) else { return }
        switch link {
        case .receive(let server, let token): receiveRequest = ReceiveRequest(server: server, token: token)
        case .configure(let server): configureURL = server
        case .tab(let name):
            if let t = AppTab(rawValue: name) { tab = t }
        }
    }

    func openTransfer(id: String) {
        tab = .transfers
        openTransferID = id
    }

    // MARK: Ciclo de vida

    func scenePhaseChanged(_ phase: ScenePhaseValue) {
        switch phase {
        case .background:
            lastBackground = Date()
            if AppSettings.current.biometricLock, user != nil { isLocked = true }   // oculta contenido en el selector de apps
        case .active:
            if let t = lastBackground, Date().timeIntervalSince(t) < 30 { isLocked = false }
            guard user != nil else { return }
            ingestOutbox()
            Task { await uploads.reconcile(); await refreshTransfers() }
        case .inactive: break
        }
    }
    enum ScenePhaseValue { case active, inactive, background }
}
