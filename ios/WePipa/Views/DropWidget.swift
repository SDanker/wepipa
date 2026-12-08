#if os(macOS)
import AppKit
import SwiftUI
import UniformTypeIdentifiers

/// Widget de escritorio para Mac: panel flotante siempre visible al que se arrastran archivos o carpetas para empezar a subirlos.
///
/// Los widgets de WidgetKit en macOS no aceptan arrastrar y soltar, por eso el «widget» es un `NSPanel` propio de la app:
/// no roba el foco, aparece en todos los Escritorios y recuerda su posición y si estaba abierto.
@MainActor @Observable
final class DropWidgetController: NSObject, NSWindowDelegate {
    static let shared = DropWidgetController()
    static let visibleKey = "dropWidget.visible"
    private static let recentKey = "dropWidget.recentJobs"
    private static let maxRecent = 4

    private(set) var isVisible = false
    var isTargeted = false
    private(set) var isImporting = false
    var errorMessage: String?
    /// Cargas iniciadas desde el widget, la más reciente primero.
    private(set) var recentJobIDs: [UUID] = (UserDefaults.standard.stringArray(forKey: DropWidgetController.recentKey) ?? []).compactMap(UUID.init(uuidString:))

    @ObservationIgnored private var panel: NSPanel?

    // MARK: Visibilidad

    func restore() {
        if UserDefaults.standard.bool(forKey: Self.visibleKey) { show() }
    }

    func toggle() { isVisible ? hide() : show() }

    func setVisible(_ visible: Bool) { visible ? show() : hide() }

    func show() {
        let p = panel ?? makePanel()
        panel = p
        p.orderFrontRegardless()
        isVisible = true
        UserDefaults.standard.set(true, forKey: Self.visibleKey)
    }

    func hide() {
        panel?.orderOut(nil)
        isVisible = false
        UserDefaults.standard.set(false, forKey: Self.visibleKey)
    }

    func windowWillClose(_ notification: Notification) {
        isVisible = false
        UserDefaults.standard.set(false, forKey: Self.visibleKey)
    }

    private func makePanel() -> NSPanel {
        let p = NSPanel(contentRect: NSRect(x: 0, y: 0, width: 260, height: 220),
                        styleMask: [.titled, .closable, .fullSizeContentView, .nonactivatingPanel],
                        backing: .buffered, defer: false)
        p.title = tr("dropwidget.name")
        p.titleVisibility = .hidden
        p.titlebarAppearsTransparent = true
        p.isFloatingPanel = true
        p.level = .floating
        p.becomesKeyOnlyIfNeeded = true
        p.hidesOnDeactivate = false
        p.isReleasedWhenClosed = false
        p.isMovableByWindowBackground = true
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
        p.standardWindowButton(.miniaturizeButton)?.isHidden = true
        p.standardWindowButton(.zoomButton)?.isHidden = true
        p.delegate = self

        let model = AppModel.shared
        let root = DropWidgetView(controller: self)
            .environment(model)
            .tint(Color(hex: model.branding?.primaryColor) ?? .accentColor)
        let host = NSHostingController(rootView: root)
        host.sizingOptions = [.preferredContentSize]   // el panel crece o se achica con la lista de cargas
        p.contentViewController = host

        if !p.setFrameUsingName("WePipaDropWidget"), let screen = NSScreen.main {
            let v = screen.visibleFrame
            p.setFrameTopLeftPoint(NSPoint(x: v.maxX - p.frame.width - 24, y: v.maxY - 24))
        }
        p.setFrameAutosaveName("WePipaDropWidget")
        return p
    }

    // MARK: Estado de la app

    /// Motivo por el que no se puede subir ahora (clave localizable), o `nil` si se puede.
    func blockedReason(_ model: AppModel) -> String? {
        if model.phase != .ready || model.activeProfile == nil || model.user == nil { return "dropwidget.need_login" }
        if model.isLocked { return "dropwidget.locked" }
        return nil
    }

    func openApp(_ tab: AppTab = .transfers) {
        NSApp.activate(ignoringOtherApps: true)
        if let window = NSApp.windows.first(where: { $0 !== panel && $0.canBecomeMain && ($0.isVisible || $0.isMiniaturized) }) {
            if window.isMiniaturized { window.deminiaturize(nil) }
            window.makeKeyAndOrderFront(nil)
            AppModel.shared.tab = tab
        } else if let url = URL(string: "\(AppGroup.urlScheme)://\(tab.rawValue)") {
            NSWorkspace.shared.open(url)   // sin ventana abierta: el enlace profundo hace que SwiftUI cree una
        }
    }

    // MARK: Cargas

    /// Destino de `dropDestination`: devuelve `false` si no hay archivos locales o la app no puede subir ahora.
    @discardableResult
    func accept(_ urls: [URL]) -> Bool {
        let files = urls.filter(\.isFileURL)
        guard !files.isEmpty, !isImporting else { return false }
        if let reason = blockedReason(AppModel.shared) { errorMessage = tr(reason); return false }
        guard let profile = AppModel.shared.activeProfile, let user = AppModel.shared.user else { return false }
        isImporting = true
        Task { await upload(files, profile: profile, user: user) }
        return true
    }

    func chooseFiles() {
        guard blockedReason(AppModel.shared) == nil else { openApp(.home); return }
        NSApp.activate(ignoringOtherApps: true)
        let open = NSOpenPanel()
        open.canChooseFiles = true
        open.canChooseDirectories = true
        open.allowsMultipleSelection = true
        open.prompt = tr("send.send")
        guard open.runModal() == .OK else { return }
        accept(open.urls)
    }

    private func upload(_ urls: [URL], profile: ServerProfile, user: User) async {
        let model = AppModel.shared
        errorMessage = nil
        isImporting = true
        defer { isImporting = false }

        // Mismo camino que la pantalla Enviar: copia local, comprobación de espacio y límites del servidor.
        let staging = SendViewModel()
        await staging.add(urls: urls)
        let error = staging.errorKey.map(tr) ?? staging.validationError(config: model.config)
        // La importación puede tardar: nunca redirigir archivos a otro servidor o usuario.
        guard error == nil, !staging.files.isEmpty,
              model.activeProfile?.id == profile.id, model.user?.id == user.id,
              blockedReason(model) == nil else {
            errorMessage = error ?? tr("send.error.import")
            for f in staging.files { staging.remove(f) }
            return
        }
        var options = SendOptions()
        options.expiresInSeconds = model.config?.expiration.defaultSeconds
        let job = model.uploads.enqueue(files: staging.files, options: options, profile: profile, senderEmail: user.email)
        recentJobIDs.removeAll { $0 == job.id }
        recentJobIDs.insert(job.id, at: 0)
        saveRecent()
    }

    func copyLink(_ job: UploadJobRecord) {
        guard let link = job.publicURL else { return }
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(link, forType: .string)
    }

    func dismiss(_ id: UUID) {
        recentJobIDs.removeAll { $0 == id }
        saveRecent()
    }

    /// Cargas del widget que siguen existiendo en el gestor (se descartan las borradas o limpiadas).
    func recentJobs(_ uploads: UploadManager) -> [UploadJobRecord] {
        recentJobIDs.compactMap { id in uploads.jobs.first { $0.id == id } }.prefix(Self.maxRecent).map { $0 }
    }

    private func saveRecent() {
        recentJobIDs = Array(recentJobIDs.prefix(Self.maxRecent * 2))
        UserDefaults.standard.set(recentJobIDs.map(\.uuidString), forKey: Self.recentKey)
    }
}

// MARK: - Vista

struct DropWidgetView: View {
    @Environment(AppModel.self) private var model
    let controller: DropWidgetController
    @State private var copiedID: UUID?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                BrandLogo(url: model.branding?.logoUrl, height: 16)
                Text(model.config?.name ?? model.activeProfile?.name ?? tr("dropwidget.name"))
                    .font(.caption.weight(.semibold)).lineLimit(1)
                Spacer()
                Button { controller.openApp() } label: { Image(systemName: "arrow.up.forward.app") }
                    .buttonStyle(.borderless).help(Text("dropwidget.open_app"))
            }
            .padding(.leading, 52)   // deja sitio al botón de cerrar de la barra de título transparente

            dropZone

            if let error = controller.errorMessage {
                Label(error, systemImage: "exclamationmark.triangle.fill")
                    .font(.caption).foregroundStyle(.red).lineLimit(3)
                    .onTapGesture { controller.errorMessage = nil }
            }

            let jobs = controller.recentJobs(model.uploads)
            if !jobs.isEmpty && controller.blockedReason(model) == nil {
                Divider()
                ForEach(jobs) { job in row(job) }
            }
        }
        .padding(.horizontal, 12)
        .padding(.top, 6)
        .padding(.bottom, 12)
        .frame(width: 260)
        .background(.regularMaterial)
        .dropDestination(for: URL.self) { urls, _ in
            controller.accept(urls)
        } isTargeted: { controller.isTargeted = $0 }
    }

    private var dropZone: some View {
        let blocked = controller.blockedReason(model)
        return Button { controller.chooseFiles() } label: {
            VStack(spacing: 6) {
                if controller.isImporting {
                    ProgressView().controlSize(.small)
                    Text("send.importing").font(.caption)
                } else {
                    Image(systemName: blocked == nil ? "arrow.up.doc.on.clipboard" : "lock")
                        .font(.system(size: 26, weight: .light))
                        .symbolEffect(.bounce, value: controller.isTargeted)
                    Text(LocalizedStringKey(blocked ?? "dropwidget.drop_here"))
                        .font(.callout.weight(.medium)).multilineTextAlignment(.center)
                    if blocked == nil { Text("dropwidget.or_click").font(.caption2).foregroundStyle(.secondary) }
                }
            }
            .frame(maxWidth: .infinity, minHeight: 108)
            .contentShape(Rectangle())
            .foregroundStyle(controller.isTargeted ? AnyShapeStyle(.tint) : AnyShapeStyle(.secondary))
            .background(RoundedRectangle(cornerRadius: 12).fill(controller.isTargeted ? AnyShapeStyle(.tint.opacity(0.12)) : AnyShapeStyle(Color.clear)))
            .overlay(RoundedRectangle(cornerRadius: 12)
                .strokeBorder(style: StrokeStyle(lineWidth: controller.isTargeted ? 2 : 1.2, dash: [6, 4]))
                .foregroundStyle(controller.isTargeted ? AnyShapeStyle(.tint) : AnyShapeStyle(.tertiary)))
            .animation(.easeOut(duration: 0.15), value: controller.isTargeted)
        }
        .buttonStyle(.plain)
        .disabled(controller.isImporting)
        .accessibilityLabel(Text("dropwidget.drop_here"))
    }

    @ViewBuilder
    private func row(_ job: UploadJobRecord) -> some View {
        let p = model.uploads.progress[job.id]
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 6) {
                Text(job.displayTitle).font(.caption.weight(.medium)).lineLimit(1).truncationMode(.middle)
                Spacer(minLength: 4)
                StatusBadge(status: job.state.rawValue).controlSize(.mini)
            }
            switch job.state {
            case .preparing:
                ProgressView(value: job.hashingProgress).controlSize(.small)
            case .queued, .uploading, .completing, .waitingForNetwork, .paused:
                ProgressView(value: p?.fraction ?? (job.totalBytes > 0 ? Double(job.confirmedBytes) / Double(job.totalBytes) : 0))
                    .controlSize(.small)
                if let p, job.state == .uploading, p.speed > 0 {
                    Text("\(Fmt.percent(p.fraction)) · \(Fmt.bytes(Int64(p.speed)))/s · \(Fmt.duration(p.eta))")
                        .font(.caption2).foregroundStyle(.secondary).monospacedDigit()
                }
            case .done:
                HStack {
                    Button {
                        controller.copyLink(job)
                        copiedID = job.id
                    } label: {
                        Label(LocalizedStringKey(copiedID == job.id ? "dropwidget.copied" : "dropwidget.copy_link"),
                              systemImage: copiedID == job.id ? "checkmark" : "link")
                    }
                    .controlSize(.small).disabled(job.publicURL == nil)
                    Spacer()
                    dismissButton(job.id)
                }
            case .failed:
                if let e = job.error { Text(e).font(.caption2).foregroundStyle(.red).lineLimit(2) }
                HStack {
                    Button("transfers.retry") { model.uploads.resume(job.id) }.controlSize(.small)
                    Spacer()
                    dismissButton(job.id)
                }
            case .cancelled:
                HStack { Spacer(); dismissButton(job.id) }
            }
        }
        .contextMenu {
            Button("dropwidget.open_app") { controller.openApp() }
            Button("common.remove") { controller.dismiss(job.id) }
        }
    }

    private func dismissButton(_ id: UUID) -> some View {
        Button { controller.dismiss(id) } label: { Image(systemName: "xmark.circle.fill") }
            .buttonStyle(.borderless).foregroundStyle(.tertiary).help(Text("common.remove"))
    }
}
#endif
