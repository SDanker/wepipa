import Foundation
import Observation

/// Descargas en segundo plano y reanudables (datos de reanudación de `URLSession`).
/// El servidor sirve `Accept-Ranges`, por lo que una descarga interrumpida continúa donde quedó.
@MainActor @Observable
final class DownloadManager: NSObject {
    static let sessionIdentifier = (Bundle.main.bundleIdentifier ?? "transfer.app") + ".downloads"

    private(set) var records: [DownloadRecord] = []
    private(set) var fractions: [UUID: Double] = [:]

    @ObservationIgnored var profileProvider: ((UUID) -> ServerProfile?)?
    @ObservationIgnored var backgroundCompletion: (() -> Void)?
    @ObservationIgnored private var session: URLSession!

    private static var stateURL: URL { AppGroup.directory("State").appendingPathComponent("downloads.json") }
    nonisolated static func downloadsRoot(_ profileID: UUID) -> URL { AppGroup.directory("Downloads/\(profileID.uuidString)") }
    private static var resumeDir: URL { AppGroup.directory("Resume") }

    func start() {
        if let d = try? Data(contentsOf: Self.stateURL) { records = (try? JSONDecoder.iso.decode([DownloadRecord].self, from: d)) ?? [] }
        let cfg = URLSessionConfiguration.background(withIdentifier: Self.sessionIdentifier)
        cfg.sharedContainerIdentifier = AppGroup.identifier
        cfg.sessionSendsLaunchEvents = true
        cfg.isDiscretionary = false
        cfg.waitsForConnectivity = true
        session = URLSession(configuration: cfg, delegate: self, delegateQueue: nil)
    }

    private func persist() {
        if let d = try? JSONEncoder.iso.encode(records) { try? d.write(to: Self.stateURL, options: .atomic) }
    }
    private func update(_ id: UUID, _ change: (inout DownloadRecord) -> Void) {
        guard let i = records.firstIndex(where: { $0.id == id }) else { return }
        change(&records[i]); persist()
    }

    func fileURL(_ r: DownloadRecord) -> URL? {
        guard let rel = r.localPath else { return nil }
        let url = Self.downloadsRoot(r.profileID).appendingPathComponent(rel)
        return FileManager.default.fileExists(atPath: url.path) ? url : nil
    }

    /// Ruta local segura: se descartan componentes `..`, absolutos y vacíos, aunque el servidor ya los sanea.
    nonisolated static func safeRelativePath(_ path: String) -> String {
        let parts = path.replacingOccurrences(of: "\\", with: "/").split(separator: "/").map(String.init)
            .filter { !$0.isEmpty && $0 != "." && $0 != ".." }
        return parts.isEmpty ? "file" : parts.joined(separator: "/")
    }

    func enqueue(files: [PublicFile], transferToken: String, title: String?, downloadToken: String?, profile: ServerProfile) {
        for f in files {
            let rec = DownloadRecord(id: UUID(), profileID: profile.id, transferToken: transferToken, transferTitle: title, fileID: f.id,
                                     name: f.name, relativePath: Self.safeRelativePath(f.relativePath), size: f.size,
                                     downloadToken: downloadToken, state: .queued, localPath: nil, error: nil, createdAt: Date(), resumeDataName: nil)
            records.insert(rec, at: 0)
            persist()
            begin(rec, profile: profile)
        }
    }

    private func begin(_ rec: DownloadRecord, profile: ServerProfile) {
        var task: URLSessionDownloadTask
        if let name = rec.resumeDataName, let data = try? Data(contentsOf: Self.resumeDir.appendingPathComponent(name)) {
            task = session.downloadTask(withResumeData: data)
            try? FileManager.default.removeItem(at: Self.resumeDir.appendingPathComponent(name))
        } else {
            var comps = URLComponents(url: profile.url.appendingPathComponent("api/v1/d/\(rec.transferToken)/files/\(rec.fileID)"), resolvingAgainstBaseURL: false)!
            if let t = rec.downloadToken { comps.queryItems = [URLQueryItem(name: "dl", value: t)] }
            var req = URLRequest(url: comps.url!)
            req.allowsCellularAccess = AppSettings.current.downloadOverCellular
            req.allowsConstrainedNetworkAccess = !AppSettings.current.respectLowDataMode
            task = session.downloadTask(with: req)
        }
        task.taskDescription = "\(rec.id.uuidString)|\(rec.profileID.uuidString)|\(rec.transferToken)|\(Data(rec.relativePath.utf8).base64EncodedString())"
        update(rec.id) { $0.state = .downloading; $0.resumeDataName = nil }
        task.resume()
    }

    func retry(_ id: UUID) {
        guard let rec = records.first(where: { $0.id == id }), let profile = profileProvider?(rec.profileID) else { return }
        begin(rec, profile: profile)
    }

    func cancel(_ id: UUID) {
        session.getAllTasks { tasks in for t in tasks where (t.taskDescription ?? "").hasPrefix(id.uuidString) { t.cancel() } }
        update(id) { $0.state = .cancelled }
    }

    func delete(_ id: UUID) {
        if let r = records.first(where: { $0.id == id }), let url = fileURL(r),
           !records.contains(where: { $0.id != id && $0.profileID == r.profileID && $0.localPath == r.localPath }) {
            try? FileManager.default.removeItem(at: url)
        }
        records.removeAll { $0.id == id }
        persist()
    }

    /// Elimina todas las descargas de un perfil (al quitar un servidor o eliminar la cuenta).
    func purge(profileID: UUID) {
        try? FileManager.default.removeItem(at: Self.downloadsRoot(profileID))
        records.removeAll { $0.profileID == profileID }
        persist()
    }

    fileprivate func finished(id: UUID, localPath: String?, error: String?, resumeName: String?) {
        update(id) { r in
            if let localPath { r.state = .done; r.localPath = localPath; r.error = nil }
            else { r.state = .failed; r.error = error; r.resumeDataName = resumeName }
        }
        fractions[id] = localPath != nil ? 1 : fractions[id]
        if localPath != nil { LocalNotifier.post(id: "dl-\(id.uuidString)", titleKey: "notif.download.title", bodyKey: "notif.download.body") }
    }
    fileprivate func setFraction(_ id: UUID, _ f: Double) { fractions[id] = f }
}

extension DownloadManager: URLSessionDelegate, URLSessionDownloadDelegate {
    nonisolated private static func parse(_ desc: String?) -> (id: UUID, profile: UUID, token: String, rel: String)? {
        guard let p = desc?.split(separator: "|", omittingEmptySubsequences: false), p.count == 4,
              let id = UUID(uuidString: String(p[0])), let pid = UUID(uuidString: String(p[1])),
              let relData = Data(base64Encoded: String(p[3])), let rel = String(data: relData, encoding: .utf8) else { return nil }
        return (id, pid, String(p[2]), rel)
    }

    nonisolated func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didWriteData bytesWritten: Int64,
                                totalBytesWritten: Int64, totalBytesExpectedToWrite: Int64) {
        guard let p = Self.parse(downloadTask.taskDescription), totalBytesExpectedToWrite > 0 else { return }
        let f = Double(totalBytesWritten) / Double(totalBytesExpectedToWrite)
        Task { @MainActor [weak self] in self?.setFraction(p.id, f) }
    }

    /// El archivo temporal se elimina al salir de este método: hay que moverlo aquí mismo.
    nonisolated func urlSession(_ session: URLSession, downloadTask: URLSessionDownloadTask, didFinishDownloadingTo location: URL) {
        guard let p = Self.parse(downloadTask.taskDescription) else { return }
        let status = (downloadTask.response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else {
            let body = (try? Data(contentsOf: location)).map { APIClient.parseError(data: $0, status: status).localizedDescription } ?? "HTTP \(status)"
            Task { @MainActor [weak self] in self?.finished(id: p.id, localPath: nil, error: body, resumeName: nil) }
            return
        }
        let rel = Self.safeRelativePath(p.rel)
        let stored = "\(p.id.uuidString)/\(rel)"
        let dest = Self.downloadsRoot(p.profile).appendingPathComponent(stored)
        do {
            try FileManager.default.createDirectory(at: dest.deletingLastPathComponent(), withIntermediateDirectories: true)
            try? FileManager.default.removeItem(at: dest)
            try FileManager.default.moveItem(at: location, to: dest)
            // Protección de datos: accesible solo tras el primer desbloqueo.
            try? FileManager.default.setAttributes([.protectionKey: FileProtectionType.completeUntilFirstUserAuthentication], ofItemAtPath: dest.path)
            Task { @MainActor [weak self] in self?.finished(id: p.id, localPath: stored, error: nil, resumeName: nil) }
        } catch {
            let msg = error.localizedDescription
            Task { @MainActor [weak self] in self?.finished(id: p.id, localPath: nil, error: msg, resumeName: nil) }
        }
    }

    nonisolated func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard let error, let p = Self.parse(task.taskDescription) else { return }
        let ns = error as NSError
        if ns.code == NSURLErrorCancelled, ns.userInfo[NSURLSessionDownloadTaskResumeData] == nil { return }
        var name: String?
        if let data = ns.userInfo[NSURLSessionDownloadTaskResumeData] as? Data {
            name = "\(p.id.uuidString).resume"
            try? data.write(to: AppGroup.directory("Resume").appendingPathComponent(name!), options: .atomic)
        }
        let msg = ns.localizedDescription, resume = name
        Task { @MainActor [weak self] in self?.finished(id: p.id, localPath: nil, error: msg, resumeName: resume) }
    }

    nonisolated func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        Task { @MainActor [weak self] in
            self?.backgroundCompletion?()
            self?.backgroundCompletion = nil
        }
    }
}
