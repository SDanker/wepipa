import UIKit
import SwiftUI
import UniformTypeIdentifiers
import UserNotifications

/// Share Extension: "Enviar con We Pipa" desde Fotos, Archivos, Safari, Mail, etc.
///
/// Limitaciones de las extensiones (≈120 MB de memoria, tiempo limitado, sin sesiones en segundo plano propias):
/// la extensión SOLO prepara el envío — copia los archivos al App Group (sin cargarlos en RAM), guarda un manifiesto y la
/// contraseña (opcional) en el llavero compartido. La app principal toma la bandeja de salida y realiza la carga larga con
/// su sesión de URLSession en segundo plano. Se avisa con una notificación local para que el usuario abra la app.
final class ShareViewController: UIViewController {
    private let model = ShareModel()

    override func viewDidLoad() {
        super.viewDidLoad()
        let host = UIHostingController(rootView: ShareView(model: model, onDone: { [weak self] in self?.finish() }, onCancel: { [weak self] in self?.cancel() }))
        addChild(host)
        view.addSubview(host.view)
        host.view.translatesAutoresizingMaskIntoConstraints = false
        NSLayoutConstraint.activate([
            host.view.topAnchor.constraint(equalTo: view.topAnchor), host.view.bottomAnchor.constraint(equalTo: view.bottomAnchor),
            host.view.leadingAnchor.constraint(equalTo: view.leadingAnchor), host.view.trailingAnchor.constraint(equalTo: view.trailingAnchor),
        ])
        host.didMove(toParent: self)
        let items = (extensionContext?.inputItems as? [NSExtensionItem]) ?? []
        Task { await model.load(items: items) }
    }

    private func finish() { extensionContext?.completeRequest(returningItems: nil) }
    private func cancel() {
        model.discard()
        extensionContext?.cancelRequest(withError: NSError(domain: "transfer.share", code: NSUserCancelledError))
    }
}

@MainActor
final class ShareModel: ObservableObject {
    @Published var files: [OutboxFile] = []
    @Published var loading = true
    @Published var title = ""
    @Published var message = ""
    @Published var password = ""
    @Published var expiry: Int = 604800
    @Published var allowedExpiry: [Int] = [604800]
    @Published var error: String?
    @Published var saved = false
    let entryID = UUID()
    private(set) var profile: ServerProfile?
    private var folder: URL { Outbox.folder(for: entryID) }

    init() {
        profile = ProfileStore.active()
        if let p = profile, let cfg = CachedConfig.load(profileID: p.id) {
            allowedExpiry = cfg.allowedSeconds.isEmpty ? [604800] : cfg.allowedSeconds
            expiry = cfg.defaultSeconds
        }
    }

    var totalBytes: Int64 { files.reduce(0) { $0 + $1.size } }

    /// Copia cada adjunto al App Group usando la API de archivos (sin cargarlo en memoria).
    func load(items: [NSExtensionItem]) async {
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        for provider in items.flatMap({ $0.attachments ?? [] }) {
            let types = [UTType.movie, .image, .pdf, .data, .item]
            guard let type = types.first(where: { provider.hasItemConformingToTypeIdentifier($0.identifier) }) else { continue }
            if let f = await copy(provider: provider, type: type) { files.append(f) }
        }
        loading = false
        if files.isEmpty { error = NSLocalizedString("share.error.nothing", comment: "") }
    }

    private func copy(provider: NSItemProvider, type: UTType) async -> OutboxFile? {
        await withCheckedContinuation { (cont: CheckedContinuation<OutboxFile?, Never>) in
            _ = provider.loadFileRepresentation(forTypeIdentifier: type.identifier) { url, _ in
                guard let url else { cont.resume(returning: nil); return }
                // La URL temporal solo es válida dentro de este bloque: se copia aquí mismo.
                let name = url.lastPathComponent
                let stored = "\(UUID().uuidString)-\(name)"
                do {
                    try FileManager.default.copyItem(at: url, to: self.folderURL.appendingPathComponent(stored))
                    let size = (try FileManager.default.attributesOfItem(atPath: self.folderURL.appendingPathComponent(stored).path)[.size] as? NSNumber)?.int64Value ?? 0
                    cont.resume(returning: OutboxFile(name: name, relativePath: name, size: size,
                                                      mime: UTType(filenameExtension: url.pathExtension)?.preferredMIMEType, storedName: stored))
                } catch { cont.resume(returning: nil) }
            }
        }
    }
    nonisolated private var folderURL: URL { Outbox.folder(for: entryID) }

    func remove(_ f: OutboxFile) {
        try? FileManager.default.removeItem(at: folder.appendingPathComponent(f.storedName))
        files.removeAll { $0.storedName == f.storedName }
    }

    func discard() {
        try? FileManager.default.removeItem(at: folder)
        KeychainStore.delete(Outbox.passwordAccount(entryID))
    }

    /// Escribe el manifiesto (la contraseña va al llavero compartido, nunca al disco) y avisa al usuario.
    func prepare() -> Bool {
        guard let profile, !files.isEmpty else { error = NSLocalizedString("share.error.no_server", comment: ""); return false }
        if let cfg = CachedConfig.load(profileID: profile.id) {
            if files.contains(where: { $0.size > cfg.maxFileBytes }) || totalBytes > cfg.maxTransferBytes {
                error = NSLocalizedString("share.error.too_large", comment: ""); return false
            }
        }
        if !password.isEmpty { KeychainStore.set(password, account: Outbox.passwordAccount(entryID)) }
        let manifest = OutboxManifest(id: entryID, profileID: profile.id, createdAt: Date(), title: title.nilIfEmpty, message: message.nilIfEmpty,
                                      expiresInSeconds: expiry, hasPassword: !password.isEmpty, files: files)
        do {
            let data = try JSONEncoder.iso.encode(manifest)
            try data.write(to: folder.appendingPathComponent(Outbox.manifestName), options: .atomic)   // el manifiesto se escribe al final
        } catch { self.error = error.localizedDescription; return false }
        let c = UNMutableNotificationContent()
        c.title = NSLocalizedString("share.notif.title", comment: "")
        c.body = NSLocalizedString("share.notif.body", comment: "")
        c.userInfo = ["deeplink": "\(AppGroup.urlScheme)://transfers"]
        c.sound = .default
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "outbox-\(entryID.uuidString)", content: c, trigger: nil))
        saved = true
        return true
    }
}

struct ShareView: View {
    @ObservedObject var model: ShareModel
    let onDone: () -> Void
    let onCancel: () -> Void

    var body: some View {
        NavigationStack {
            Form {
                if let p = model.profile { Section { Label(p.name + " · " + p.host, systemImage: "server.rack") } }
                else { Section { Text("share.error.no_server").foregroundStyle(.red) } }
                Section("share.files") {
                    if model.loading { HStack { ProgressView(); Text("share.loading") } }
                    ForEach(model.files, id: \.storedName) { f in
                        HStack { Text(f.name).lineLimit(1).truncationMode(.middle); Spacer(); Text(Fmt.bytes(f.size)).foregroundStyle(.secondary).font(.caption) }
                            .swipeActions { Button("common.remove", role: .destructive) { model.remove(f) } }
                    }
                }
                Section("share.options") {
                    TextField("send.title", text: $model.title)
                    TextField("send.message", text: $model.message, axis: .vertical).lineLimit(1...3)
                    Picker("send.expires", selection: $model.expiry) {
                        ForEach(model.allowedExpiry, id: \.self) {
                            Text(Fmt.expiry(seconds: $0, spanish: Locale.current.language.languageCode?.identifier != "en")).tag($0)
                        }
                    }
                    SecureField("send.password", text: $model.password).textContentType(.newPassword)
                }
                if let e = model.error { Section { Text(e).foregroundStyle(.red) } }
                Section { Text("share.footer").font(.footnote).foregroundStyle(.secondary) }
            }
            .navigationTitle("share.title")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("common.cancel") { onCancel() } }
                ToolbarItem(placement: .confirmationAction) {
                    Button("share.prepare") { if model.prepare() { onDone() } }
                        .disabled(model.files.isEmpty || model.profile == nil || model.loading)
                }
            }
        }
    }
}
