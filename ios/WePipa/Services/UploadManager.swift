import Foundation
import Observation
#if os(iOS)
import UIKit
#endif

/// Gestor de cargas con `URLSession` en segundo plano.
///
/// Diseño (respeta las restricciones de iOS):
/// - Cada fragmento se escribe a un archivo local y se sube con `uploadTask(with:fromFile:)` (requisito de las sesiones en segundo plano).
/// - El servidor exige offsets secuenciales, así que el siguiente fragmento se programa cuando el anterior termina
///   (iOS despierta la app para entregar el evento). No se depende de `BGTaskScheduler`.
/// - Si el usuario fuerza el cierre, iOS cancela las tareas: al abrir la app, `reconcile()` consulta al servidor los offsets
///   confirmados y continúa desde ahí. Los offsets locales son una pista, el servidor es la fuente de la verdad.
@MainActor @Observable
final class UploadManager: NSObject {
    static let sessionIdentifier = (Bundle.main.bundleIdentifier ?? "transfer.app") + ".uploads"
    private static let maxAttempts = 8

    private(set) var jobs: [UploadJobRecord] = []
    private(set) var progress: [UUID: JobProgress] = [:]

    @ObservationIgnored var clientProvider: ((UUID) -> APIClient?)?
    @ObservationIgnored var profileProvider: ((UUID) -> ServerProfile?)?
    @ObservationIgnored var onJobsChanged: (() -> Void)?
    @ObservationIgnored var onProgress: ((UploadJobRecord, JobProgress) -> Void)?
    @ObservationIgnored var backgroundCompletion: (() -> Void)?

    @ObservationIgnored private var session: URLSession!
    @ObservationIgnored private var inFlight: Set<UUID> = []
    @ObservationIgnored private var chunkSent: [UUID: Int64] = [:]
    @ObservationIgnored private var samples: [UUID: [(Date, Int64)]] = [:]
    @ObservationIgnored private var lastEmit: [UUID: Date] = [:]
    @ObservationIgnored private var retryTasks: [UUID: Task<Void, Never>] = [:]

    static func manageAccount(_ id: UUID) -> String { "manage.\(id.uuidString)" }
    static func passwordAccount(_ id: UUID) -> String { "job.password.\(id.uuidString)" }
    static func stagingDir(_ id: UUID) -> URL { AppGroup.directory("Staging/\(id.uuidString)") }
    private static var chunkDir: URL {
        var dir = AppGroup.directory("Chunks")
        var values = URLResourceValues(); values.isExcludedFromBackup = true
        try? dir.setResourceValues(values)
        return dir
    }

    // MARK: Ciclo de vida

    func start() {
        jobs = JobStore.load()
        let cfg = URLSessionConfiguration.background(withIdentifier: Self.sessionIdentifier)
        cfg.sharedContainerIdentifier = AppGroup.identifier
        cfg.isDiscretionary = false
        cfg.sessionSendsLaunchEvents = true
        cfg.waitsForConnectivity = true
        cfg.timeoutIntervalForResource = 7 * 24 * 3600
        cfg.httpMaximumConnectionsPerHost = 2
        session = URLSession(configuration: cfg, delegate: self, delegateQueue: nil)   // reasocia las tareas vivas tras un relanzamiento
        // Un job que estaba "preparing/uploading" cuando la app murió se reconcilia con el servidor.
        Task { await reconcile() }
    }

    private func persist() {
        JobStore.save(jobs)
        onJobsChanged?()
    }
    private func index(_ id: UUID) -> Int? { jobs.firstIndex { $0.id == id } }
    private func mutate(_ id: UUID, _ change: (inout UploadJobRecord) -> Void) {
        guard let i = index(id) else { return }
        change(&jobs[i])
        persist()
    }

    // MARK: API pública

    /// Crea el job con los archivos ya copiados a almacenamiento propio y comienza a prepararlo.
    @discardableResult
    func enqueue(files: [PickedFile], options: SendOptions, profile: ServerProfile, senderEmail: String?, jobID: UUID = UUID()) -> UploadJobRecord {
        let dir = Self.stagingDir(jobID)
        var records: [UploadFileRecord] = []
        for f in files {
            let stored = "\(UUID().uuidString)-\(f.name)"
            let dest = dir.appendingPathComponent(stored)
            if f.url.path != dest.path { try? FileManager.default.moveItem(at: f.url, to: dest) }
            records.append(UploadFileRecord(id: UUID(), name: f.name, relativePath: f.relativePath, size: f.size, mime: f.mime,
                                            localName: stored, sha256: nil, serverFileID: nil, offset: 0))
        }
        if !options.password.isEmpty { KeychainStore.set(options.password, account: Self.passwordAccount(jobID)) }
        let job = UploadJobRecord(
            id: jobID, profileID: profile.id, title: options.title.nilIfEmpty, message: options.message.nilIfEmpty,
            senderName: options.senderName.nilIfEmpty, senderEmail: senderEmail, recipientEmail: options.recipientEmail.nilIfEmpty,
            expiresInSeconds: options.expiresInSeconds, maxDownloads: options.maxDownloads, notifyOnDownload: options.notifyOnDownload,
            hasPassword: !options.password.isEmpty, state: .preparing, files: records, serverTransferID: nil, publicURL: nil,
            expiresAt: nil, createdAt: Date(), error: nil, attempts: 0, salt: 0, hashingProgress: 0)
        jobs.insert(job, at: 0)
        persist()
        Task { await prepare(jobID) }
        return job
    }

    func pause(_ id: UUID) {
        guard let j = jobs.first(where: { $0.id == id }), j.state == .uploading || j.state == .queued else { return }
        mutate(id) { $0.state = .paused }
        cancelTasks(id)
        pump()
    }

    func resume(_ id: UUID) {
        guard let j = jobs.first(where: { $0.id == id }), [.paused, .failed, .waitingForNetwork].contains(j.state) else { return }
        mutate(id) { $0.state = $0.serverTransferID == nil ? .preparing : .queued; $0.error = nil; $0.attempts = 0 }
        if jobs.first(where: { $0.id == id })?.state == .preparing { Task { await prepare(id) } } else { Task { await reconcile(only: id) } }
    }

    func cancel(_ id: UUID) async {
        guard let j = jobs.first(where: { $0.id == id }) else { return }
        retryTasks[id]?.cancel()
        mutate(id) { $0.state = .cancelled }
        cancelTasks(id)
        if let tid = j.serverTransferID, let client = clientProvider?(j.profileID), let manage = KeychainStore.get(Self.manageAccount(id)) {
            try? await client.sendVoid("DELETE", "/transfers/\(tid)", headers: ["X-Manage-Token": manage], authenticated: false)
        }
        cleanupLocal(id, keepManage: false)
        pump()
    }

    func remove(_ id: UUID) {
        jobs.removeAll { $0.id == id }
        persist()
    }

    func clearFinished() {
        jobs.removeAll { $0.state == .done || $0.state == .cancelled }
        persist()
    }

    // MARK: Preparación (hash + creación de la transferencia)

    private func prepare(_ id: UUID) async {
        guard var job = jobs.first(where: { $0.id == id }), let client = clientProvider?(job.profileID) else { return }
        let dir = Self.stagingDir(id)
        // 1) SHA-256 en streaming de cada archivo (el servidor lo verifica al finalizar)
        for i in job.files.indices where job.files[i].sha256 == nil {
            let url = dir.appendingPathComponent(job.files[i].localName)
            let fileIndex = i, count = job.files.count
            do {
                let digest = try await Task.detached(priority: .utility) { try Hashing.sha256(of: url) }.value
                mutate(id) { $0.files[fileIndex].sha256 = digest; $0.hashingProgress = Double(fileIndex + 1) / Double(count) }
            } catch { fail(id, String(format: NSLocalizedString("error.file_read", comment: ""), error.localizedDescription)); return }
        }
        job = jobs.first(where: { $0.id == id }) ?? job
        guard job.state == .preparing else { return }
        // 2) Crear la transferencia (idempotente: reintentos no duplican ni reservan dos veces)
        let body = TransferCreate(
            title: job.title, message: job.message, senderName: job.senderName, senderEmail: job.senderEmail,
            recipientEmail: job.recipientEmail, expiresInSeconds: job.expiresInSeconds,
            password: KeychainStore.get(Self.passwordAccount(id)), maxDownloads: job.maxDownloads,
            notifyOnDownload: job.notifyOnDownload,
            files: job.files.map { FileIn(name: $0.name, size: $0.size, relativePath: $0.relativePath, mime: $0.mime, sha256: $0.sha256) })
        do {
            let t: TransferDTO = try await client.send("POST", "/transfers", body: body,
                                                       headers: ["Idempotency-Key": "\(id.uuidString)-\(job.salt)"])
            if let m = t.manageToken { KeychainStore.set(m, account: Self.manageAccount(id)) }
            guard KeychainStore.get(Self.manageAccount(id)) != nil else {
                // Respuesta repetida sin token (perdimos el original): recrear con otra clave de idempotencia.
                try? await client.sendVoid("DELETE", "/transfers/\(t.id)")
                mutate(id) { $0.salt += 1 }
                await prepare(id); return
            }
            KeychainStore.delete(Self.passwordAccount(id))
            let serverFiles = t.files ?? []
            mutate(id) { j in
                j.serverTransferID = t.id
                j.expiresAt = t.expiresAt
                for k in j.files.indices where k < serverFiles.count {
                    j.files[k].serverFileID = serverFiles[k].id
                    j.files[k].offset = serverFiles[k].receivedBytes ?? 0
                }
                j.state = .queued
            }
            pump()
        } catch let e as APIError {
            if e.status == 0 { scheduleRetry(id, resumePrepare: true) } else { fail(id, e.localizedDescription) }
        } catch { fail(id, error.localizedDescription) }
    }

    // MARK: Cola y política de red

    func networkAllowsUpload() -> Bool {
        let s = AppSettings.current
        let net = NetworkMonitor.shared
        switch net.status {
        case .offline: return false
        case .cellular: if !s.uploadOverCellular { return false }
        default: break
        }
        if net.isConstrained && s.respectLowDataMode { return false }
        return true
    }

    /// Llamado cuando cambia la conectividad o los ajustes.
    func applyNetworkPolicy() {
        let allowed = networkAllowsUpload()
        for j in jobs {
            if j.state == .uploading && !allowed {
                mutate(j.id) { $0.state = .waitingForNetwork }
                cancelTasks(j.id)
            } else if j.state == .waitingForNetwork && allowed {
                mutate(j.id) { $0.state = $0.serverTransferID == nil ? .preparing : .queued }
                if jobs.first(where: { $0.id == j.id })?.state == .preparing { Task { await prepare(j.id) } }
            }
        }
        pump()
    }

    private func pump() {
        guard networkAllowsUpload() else { return }
        let limit = AppSettings.current.maxConcurrent
        var running = jobs.filter { $0.state == .uploading }.count
        for j in jobs.reversed() where j.state == .queued && running < limit {   // más antiguos primero
            running += 1
            mutate(j.id) { $0.state = .uploading }
            scheduleNext(j.id)
        }
    }

    // MARK: Fragmentos

    private func chunkSize(_ profileID: UUID) -> Int {
        let serverMax = Int64(UserDefaults.standard.integer(forKey: "chunkMax.\(profileID.uuidString)"))
        return ChunkPlanner.chunkSize(serverMax: serverMax > 0 ? serverMax : 32 * 1024 * 1024,
                                      cellular: NetworkMonitor.shared.status == .cellular)
    }

    private func scheduleNext(_ id: UUID) {
        guard let job = jobs.first(where: { $0.id == id }), job.state == .uploading, !inFlight.contains(id) else { return }
        guard let next = ChunkPlanner.next(sizes: job.files.map(\.size), offsets: job.files.map(\.offset),
                                           chunkSize: chunkSize(job.profileID)) else {
            Task { await finalize(id) }
            return
        }
        guard let profile = profileProvider?(job.profileID), let manage = KeychainStore.get(Self.manageAccount(id)),
              let fid = job.files[next.fileIndex].serverFileID else {
            fail(id, "Falta información de la transferencia; reintente.")
            return
        }
        inFlight.insert(id)
        let source = Self.stagingDir(id).appendingPathComponent(job.files[next.fileIndex].localName)
        let dest = Self.chunkDir.appendingPathComponent("\(id.uuidString)-\(next.fileIndex)-\(next.offset).part")
        let allowsCellular = AppSettings.current.uploadOverCellular
        let constrained = !AppSettings.current.respectLowDataMode
        Task.detached(priority: .utility) { [weak self] in
            do {
                try Self.writeChunk(source: source, offset: next.offset, length: next.length, to: dest)
                await self?.startTask(id: id, chunk: next, file: fid, manage: manage, base: profile.url, dest: dest,
                                      cellular: allowsCellular, constrained: constrained)
            } catch {
                await self?.chunkPreparationFailed(id, error)
            }
        }
    }

    nonisolated static func writeChunk(source: URL, offset: Int64, length: Int, to dest: URL) throws {
        let input = try FileHandle(forReadingFrom: source)
        defer { try? input.close() }
        try input.seek(toOffset: UInt64(offset))
        FileManager.default.createFile(atPath: dest.path, contents: nil)
        let output = try FileHandle(forWritingTo: dest)
        defer { try? output.close() }
        var remaining = length
        while remaining > 0 {
            guard let data = try input.read(upToCount: min(remaining, 1_048_576)), !data.isEmpty else {
                throw APIError(status: 0, code: "short_read", message: "El archivo cambió o no se pudo leer")
            }
            try output.write(contentsOf: data)
            remaining -= data.count
        }
    }

    private func chunkPreparationFailed(_ id: UUID, _ error: Error) {
        inFlight.remove(id)
        fail(id, error.localizedDescription)
    }

    private func startTask(id: UUID, chunk: ChunkPlanner.Chunk, file fid: String, manage: String, base: URL, dest: URL,
                           cellular: Bool, constrained: Bool) {
        guard let job = jobs.first(where: { $0.id == id }), job.state == .uploading else {
            inFlight.remove(id); try? FileManager.default.removeItem(at: dest); return
        }
        var req = URLRequest(url: base.appendingPathComponent("api/v1/uploads/\(fid)"))
        req.httpMethod = "PUT"
        req.setValue(manage, forHTTPHeaderField: "X-Manage-Token")
        req.setValue(String(chunk.offset), forHTTPHeaderField: "Upload-Offset")
        req.setValue("application/octet-stream", forHTTPHeaderField: "Content-Type")
        req.allowsCellularAccess = cellular
        req.allowsConstrainedNetworkAccess = constrained
        let task = session.uploadTask(with: req, fromFile: dest)
        task.taskDescription = "\(id.uuidString)|\(chunk.fileIndex)|\(chunk.offset)|\(chunk.length)"
        chunkSent[id] = 0
        task.resume()
    }

    private func cancelTasks(_ id: UUID) {
        let prefix = id.uuidString
        session.getAllTasks { tasks in
            for t in tasks where (t.taskDescription ?? "").hasPrefix(prefix) { t.cancel() }
        }
    }

    // MARK: Resultados

    fileprivate func handleCompletion(desc: String?, status: Int?, offsetHeader: String?, error: Error?) {
        guard let desc, let parsed = Self.parse(desc) else { return }
        let id = parsed.job
        inFlight.remove(id)
        chunkSent[id] = 0
        try? FileManager.default.removeItem(at: Self.chunkDir.appendingPathComponent("\(id.uuidString)-\(parsed.file)-\(parsed.offset).part"))
        guard let job = jobs.first(where: { $0.id == id }) else { return }

        if let error {
            if (error as NSError).code == NSURLErrorCancelled {
                if job.state == .uploading { scheduleNext(id) }     // cancelación por pausa/reanudación rápida
                return
            }
            guard job.state == .uploading else { return }
            scheduleRetry(id)
            return
        }
        guard job.state == .uploading else { return }
        switch status ?? 0 {
        case 204:
            mutate(id) { j in
                j.files[parsed.file].offset = parsed.offset + Int64(parsed.length)
                j.attempts = 0
            }
            emitProgress(id, force: true)
            scheduleNext(id)
        case 409:
            if let h = offsetHeader, let o = Int64(h), o >= 0, o <= job.files[parsed.file].size {
                mutate(id) { $0.files[parsed.file].offset = o }
                scheduleNext(id)
            } else {
                Task { await reconcile(only: id) }
            }
        case 404, 410:
            fail(id, NSLocalizedString("error.transfer_gone", comment: ""))
        case 401, 403, 413, 422, 426, 507:
            fail(id, HTTPURLResponse.localizedString(forStatusCode: status ?? 0))
        default:   // 429, 5xx, 503 de proxy...
            scheduleRetry(id)
        }
    }

    private nonisolated static func parse(_ desc: String) -> (job: UUID, file: Int, offset: Int64, length: Int)? {
        let p = desc.split(separator: "|")
        guard p.count == 4, let j = UUID(uuidString: String(p[0])), let f = Int(p[1]), let o = Int64(p[2]), let l = Int(p[3]) else { return nil }
        return (j, f, o, l)
    }

    private func scheduleRetry(_ id: UUID, resumePrepare: Bool = false) {
        guard let job = jobs.first(where: { $0.id == id }) else { return }
        let attempts = job.attempts + 1
        if attempts > Self.maxAttempts {
            fail(id, NSLocalizedString("error.connection_lost", comment: ""))
            return
        }
        mutate(id) { $0.attempts = attempts }
        let delay = min(pow(2.0, Double(attempts)), 60)
        retryTasks[id]?.cancel()
        retryTasks[id] = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(delay * 1_000_000_000))
            guard !Task.isCancelled, let self else { return }
            if resumePrepare { await self.prepare(id) } else { await self.reconcile(only: id) }
        }
    }

    private func fail(_ id: UUID, _ message: String) {
        mutate(id) { $0.state = .failed; $0.error = message }
        cancelTasks(id)
        LocalNotifier.post(id: "fail-\(id.uuidString)", titleKey: "notif.failed.title", bodyKey: "notif.failed.body", deepLink: "\(AppGroup.urlScheme)://transfers")
        pump()
    }

    // MARK: Finalización

    private func finalize(_ id: UUID) async {
        guard let job = jobs.first(where: { $0.id == id }), job.state == .uploading,
              let tid = job.serverTransferID, let client = clientProvider?(job.profileID),
              let manage = KeychainStore.get(Self.manageAccount(id)) else { return }
        mutate(id) { $0.state = .completing }
        #if os(iOS)
        let bg = UIApplication.shared.beginBackgroundTask(withName: "finalize-upload")
        defer { UIApplication.shared.endBackgroundTask(bg) }
        #else
        // En Mac la app no se suspende, pero App Nap podría ralentizar la petición si la ventana está oculta.
        let activity = ProcessInfo.processInfo.beginActivity(options: .userInitiated, reason: "finalize-upload")
        defer { ProcessInfo.processInfo.endActivity(activity) }
        #endif
        do {
            let t: TransferDTO = try await client.send("POST", "/transfers/\(tid)/complete", headers: ["X-Manage-Token": manage], authenticated: false)
            mutate(id) { $0.state = .done; $0.publicURL = t.publicUrl; $0.expiresAt = t.expiresAt; $0.error = nil }
            cleanupLocal(id, keepManage: false)
            LocalNotifier.post(id: "done-\(id.uuidString)", titleKey: "notif.done.title", bodyKey: "notif.done.body", deepLink: "\(AppGroup.urlScheme)://transfers")
            emitProgress(id, force: true)
            pump()
        } catch let e as APIError {
            if e.code == "integrity_failed" {
                // El servidor descartó esos archivos: se vuelven a enviar desde cero.
                if case .array(let ids)? = e.details?["files"] {
                    let bad = Set(ids.compactMap(\.stringValue))
                    mutate(id) { j in for k in j.files.indices where bad.contains(j.files[k].serverFileID ?? "") { j.files[k].offset = 0 } }
                }
                mutate(id) { $0.state = .uploading }
                scheduleNext(id)
            } else if e.code == "upload_incomplete" {
                mutate(id) { $0.state = .uploading }
                await reconcile(only: id)
            } else if e.status == 0 || e.status >= 500 {
                mutate(id) { $0.state = .uploading }
                scheduleRetry(id)
            } else { fail(id, e.localizedDescription) }
        } catch { fail(id, error.localizedDescription) }
    }

    private func cleanupLocal(_ id: UUID, keepManage: Bool) {
        try? FileManager.default.removeItem(at: Self.stagingDir(id))
        KeychainStore.delete(Self.passwordAccount(id))
        if !keepManage { KeychainStore.delete(Self.manageAccount(id)) }
    }

    // MARK: Reconciliación con el servidor

    /// Tras un relanzamiento, cierre forzado o cambio de red: alinea offsets con el servidor y continúa.
    func reconcile(only: UUID? = nil) async {
        let live = await liveJobIDs()
        for j in jobs where (only == nil || j.id == only) {
            switch j.state {
            case .preparing:
                if only == nil { await prepare(j.id) }
            case .queued, .uploading, .completing, .waitingForNetwork:
                if live.contains(j.id) { inFlight.insert(j.id); continue }
                guard let tid = j.serverTransferID, let client = clientProvider?(j.profileID),
                      let manage = KeychainStore.get(Self.manageAccount(j.id)) else { continue }
                do {
                    let t: TransferDTO = try await client.send("GET", "/transfers/\(tid)", headers: ["X-Manage-Token": manage], authenticated: false)
                    if t.status == "active" {
                        mutate(j.id) { $0.state = .done; $0.publicURL = t.publicUrl; $0.expiresAt = t.expiresAt }
                        cleanupLocal(j.id, keepManage: false)
                        continue
                    }
                    guard t.status == "uploading" else { fail(j.id, NSLocalizedString("error.transfer_gone", comment: "")); continue }
                    let serverFiles = Dictionary(uniqueKeysWithValues: (t.files ?? []).map { ($0.id, $0.receivedBytes ?? 0) })
                    mutate(j.id) { job in
                        for k in job.files.indices { if let fid = job.files[k].serverFileID, let o = serverFiles[fid] { job.files[k].offset = o } }
                        job.state = .queued
                    }
                    inFlight.remove(j.id)
                } catch let e as APIError {
                    if e.isGone { fail(j.id, NSLocalizedString("error.transfer_gone", comment: "")) } else { scheduleRetry(j.id) }
                } catch { scheduleRetry(j.id) }
            default: break
            }
        }
        pump()
    }

    private func liveJobIDs() async -> Set<UUID> {
        guard let session else { return [] }
        let tasks: [URLSessionTask] = await withCheckedContinuation { cont in session.getAllTasks { cont.resume(returning: $0) } }
        return Set(tasks.compactMap { t in (t.taskDescription?.split(separator: "|").first).flatMap { UUID(uuidString: String($0)) } })
    }

    // MARK: Progreso

    fileprivate func noteSent(desc: String?, totalSent: Int64) {
        guard let desc, let p = Self.parse(desc) else { return }
        chunkSent[p.job] = totalSent
        emitProgress(p.job, force: false)
    }

    private func emitProgress(_ id: UUID, force: Bool) {
        guard let job = jobs.first(where: { $0.id == id }) else { return }
        let now = Date()
        if !force, let last = lastEmit[id], now.timeIntervalSince(last) < 0.25 { return }
        lastEmit[id] = now
        let sent = min(job.totalBytes, job.confirmedBytes + (chunkSent[id] ?? 0))
        var s = samples[id] ?? []
        s.append((now, sent))
        s = s.filter { now.timeIntervalSince($0.0) < 6 }
        samples[id] = s
        var speed = 0.0
        if let first = s.first, now > first.0 { speed = Double(sent - first.1) / now.timeIntervalSince(first.0) }
        let eta = speed > 1 ? Double(job.totalBytes - sent) / speed : .infinity
        let p = JobProgress(sent: sent, total: job.totalBytes, speed: max(0, speed), eta: eta)
        progress[id] = p
        onProgress?(job, p)
    }
}

// MARK: - URLSession delegate (los callbacks llegan fuera del hilo principal)

extension UploadManager: URLSessionDelegate, URLSessionTaskDelegate, URLSessionDataDelegate {
    nonisolated func urlSession(_ session: URLSession, task: URLSessionTask, didSendBodyData bytesSent: Int64,
                                totalBytesSent: Int64, totalBytesExpectedToSend: Int64) {
        let desc = task.taskDescription
        Task { @MainActor [weak self] in self?.noteSent(desc: desc, totalSent: totalBytesSent) }
    }

    nonisolated func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        let desc = task.taskDescription
        let http = task.response as? HTTPURLResponse
        let status = http?.statusCode
        let offset = http?.value(forHTTPHeaderField: "Upload-Offset")
        Task { @MainActor [weak self] in self?.handleCompletion(desc: desc, status: status, offsetHeader: offset, error: error) }
    }

    nonisolated func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        Task { @MainActor [weak self] in
            self?.backgroundCompletion?()
            self?.backgroundCompletion = nil
        }
    }
}
