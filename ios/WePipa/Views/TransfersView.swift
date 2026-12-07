import SwiftUI
import CoreImage.CIFilterBuiltins

struct TransfersView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.horizontalSizeClass) private var sizeClass
    @State private var vm = TransfersViewModel()
    @State private var selected: String?
    @State private var preview: [URL]?
    @State private var exporting: [URL]?
    @State private var sharing: [Any]?

    private var jobs: [UploadJobRecord] { model.uploads.jobs }
    private var downloads: [DownloadRecord] { model.downloads.records }

    var body: some View {
        NavigationSplitView {
            List(selection: $selected) {
                Picker("transfers.scope", selection: $vm.scope) {
                    Text("transfers.sent").tag(TransfersViewModel.Scope.sent)
                    Text("transfers.received").tag(TransfersViewModel.Scope.received)
                }.pickerStyle(.segmented).listRowSeparator(.hidden)

                if vm.scope == .sent, !jobs.isEmpty {
                    Section("transfers.uploads") { ForEach(jobs) { JobRow(job: $0) } }
                }
                if !downloads.isEmpty && vm.scope == .received {
                    Section("transfers.downloads") {
                        ForEach(downloads) { DownloadRow(record: $0, preview: $preview, exporting: $exporting, sharing: $sharing) }
                    }
                }
                Section(LocalizedStringKey(vm.scope == .sent ? "transfers.sent" : "transfers.received")) {
                    if vm.items.isEmpty && !vm.loading { Text("transfers.empty").foregroundStyle(.secondary) }
                    ForEach(vm.items) { t in
                        TransferRow(t: t).tag(t.id)
                            .swipeActions { Button("common.delete", role: .destructive) { Task { await vm.delete(t, model: model) } } }
                    }
                }
            }
            .navigationTitle("tab.transfers")
            // En iPad la columna mínima del sistema (~320 pt) corta los títulos aunque el detalle tenga espacio de sobra.
            .navigationSplitViewColumnWidth(min: 320, ideal: 400, max: 480)
            .refreshable { await vm.load(model: model) }
            .overlay { if vm.loading && vm.items.isEmpty { ProgressView() } }
            .toolbar {
                if jobs.contains(where: { $0.state.isFinished }) {
                    ToolbarItem { Button("transfers.clear") { model.uploads.clearFinished() } }
                }
            }
        } detail: {
            if let id = selected, let t = vm.items.first(where: { $0.id == id }) {
                TransferDetailView(transfer: t, vm: vm)
            } else { ContentUnavailableView("transfers.select", systemImage: "tray") }
        }
        .task(id: vm.scope) { await vm.load(model: model) }
        .onChange(of: model.openTransferID) { _, id in
            if let id { vm.scope = .sent; selected = id; model.openTransferID = nil; Task { await vm.load(model: model) } }
        }
        .fileActions(preview: $preview, exporting: $exporting, sharing: $sharing)
    }
}

struct TransferRow: View {
    let t: TransferDTO
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline) { Text(t.title ?? "—").font(.headline).lineLimit(2); Spacer(); StatusBadge(status: t.status) }
            HStack(spacing: 8) {
                Text("\(t.fileCount ?? t.files?.count ?? 0) · \(Fmt.bytes(t.totalBytes))")
                if t.isActive { Text("·"); Text(Fmt.duration(TimeInterval(t.secondsRemaining))) }
                Text("·"); Label("\(t.downloadCount)", systemImage: "arrow.down.circle").labelStyle(.titleAndIcon)
            }.font(.caption).foregroundStyle(.secondary)
        }
        .accessibilityElement(children: .combine)
    }
}

struct JobRow: View {
    @Environment(AppModel.self) private var model
    let job: UploadJobRecord

    var body: some View {
        let p = model.uploads.progress[job.id]
        VStack(alignment: .leading, spacing: 6) {
            HStack { Text(job.displayTitle).font(.headline).lineLimit(1); Spacer(); StatusBadge(status: job.state.rawValue) }
            if job.state.isActive || job.state == .paused || job.state == .failed {
                ProgressRow(fraction: p?.fraction ?? Double(job.confirmedBytes) / Double(max(job.totalBytes, 1)))
                HStack {
                    Text("\(Fmt.bytes(p?.sent ?? job.confirmedBytes)) / \(Fmt.bytes(job.totalBytes))")
                    if let p, job.state == .uploading, p.speed > 0 { Text("· \(Fmt.bytes(Int64(p.speed)))/s · \(Fmt.duration(p.eta))") }
                }.font(.caption).foregroundStyle(.secondary)
            }
            if job.state == .preparing { ProgressRow(fraction: job.hashingProgress); Text("transfers.verifying").font(.caption).foregroundStyle(.secondary) }
            if let e = job.error { Text(e).font(.caption).foregroundStyle(.red) }
            HStack {
                switch job.state {
                case .uploading, .queued: Button("transfers.pause") { model.uploads.pause(job.id) }
                case .paused, .failed, .waitingForNetwork: Button(LocalizedStringKey(job.state == .failed ? "transfers.retry" : "transfers.resume")) { model.uploads.resume(job.id) }
                case .done:
                    if let s = job.publicURL, let u = URL(string: s) { ShareLink(item: u) { Label("common.share", systemImage: "square.and.arrow.up") } }
                default: EmptyView()
                }
                Spacer()
                if job.state.isActive || job.state == .paused || job.state == .failed || job.state == .waitingForNetwork {
                    Button("common.cancel", role: .destructive) { Task { await model.uploads.cancel(job.id) } }
                } else { Button("common.remove", role: .destructive) { model.uploads.remove(job.id) } }
            }.buttonStyle(.borderless).font(.subheadline)
        }
        .padding(.vertical, 4)
    }
}

struct DownloadRow: View {
    @Environment(AppModel.self) private var model
    let record: DownloadRecord
    @Binding var preview: [URL]?
    @Binding var exporting: [URL]?
    @Binding var sharing: [Any]?
    @State private var savedMessage: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack { Text(record.name).lineLimit(1); Spacer(); StatusBadge(status: record.state == .done ? "done" : record.state.rawValue) }
            if record.state == .downloading { ProgressRow(fraction: model.downloads.fractions[record.id] ?? 0) }
            if let e = record.error, record.state == .failed { Text(e).font(.caption).foregroundStyle(.red) }
            if let msg = savedMessage { Text(msg).font(.caption).foregroundStyle(.green) }
            HStack(spacing: 14) {
                if record.state == .done, let url = model.downloads.fileURL(record) {
                    Button { preview = [url] } label: { Image(systemName: "eye") }.accessibilityLabel(Text("dl.preview"))
                    #if os(macOS)
                    // En Mac el selector de compartir se ancla al propio botón.
                    ShareLink(item: url) { Image(systemName: "square.and.arrow.up") }.accessibilityLabel(Text("common.share"))
                    #else
                    Button { sharing = [url] } label: { Image(systemName: "square.and.arrow.up") }.accessibilityLabel(Text("common.share"))
                    #endif
                    Button { exporting = [url] } label: { Image(systemName: "folder.badge.plus") }.accessibilityLabel(Text("dl.export"))
                    if PhotoSaver.canSave(url) {
                        Button { Task { savedMessage = tr(await PhotoSaver.save(url) ? "dl.saved_photos" : "dl.photos_denied") } } label: { Image(systemName: "photo.badge.plus") }
                            .accessibilityLabel(Text("dl.save_photos"))
                    }
                }
                if record.state == .failed { Button("transfers.retry") { model.downloads.retry(record.id) } }
                if record.state == .downloading { Button("common.cancel", role: .destructive) { model.downloads.cancel(record.id) } }
                Spacer()
                if record.state != .downloading { Button(role: .destructive) { model.downloads.delete(record.id) } label: { Image(systemName: "trash") }.accessibilityLabel(Text("common.delete")) }
            }.buttonStyle(.borderless)
        }
    }
}

struct TransferDetailView: View {
    @Environment(AppModel.self) private var model
    let transfer: TransferDTO
    let vm: TransfersViewModel
    @State private var confirmDelete = false
    @State private var note: String?

    private var t: TransferDTO { vm.items.first { $0.id == transfer.id } ?? transfer }

    var body: some View {
        List {
            Section {
                LabeledContent("detail.status") { StatusBadge(status: t.status) }
                LabeledContent("detail.size", value: Fmt.bytes(t.totalBytes))
                LabeledContent("detail.downloads", value: "\(t.downloadCount)" + (t.maxDownloads.map { " / \($0)" } ?? ""))
                if t.isActive {
                    LabeledContent("detail.time_left") {
                        TimelineView(.periodic(from: .now, by: 1)) { ctx in
                            Text(Fmt.duration(max(0, (t.expiresAt ?? ctx.date).timeIntervalSince(ctx.date))))
                        }
                    }
                }
                if t.passwordProtected { Label("detail.password_protected", systemImage: "lock.fill") }
            }
            if t.isActive, let s = t.publicUrl, let url = URL(string: s) {
                Section("detail.link") {
                    Text(s).font(.footnote).textSelection(.enabled)
                    HStack {
                        Button { Clipboard.copy(s); Haptics.success() } label: { Label("common.copy", systemImage: "doc.on.doc") }
                        Spacer()
                        ShareLink(item: url) { Label("common.share", systemImage: "square.and.arrow.up") }
                    }.buttonStyle(.borderless)
                    if let img = QR.image(s) { Image(img, scale: 1, label: Text("detail.qr")).interpolation(.none).resizable().scaledToFit().frame(width: 160, height: 160).frame(maxWidth: .infinity).accessibilityLabel(Text("detail.qr")) }
                }
                Section("detail.expiry") {
                    Menu {
                        ForEach(model.config?.expiration.allowedSeconds ?? [], id: \.self) { s in
                            Button(Fmt.expiry(seconds: s, spanish: Locale.current.language.languageCode?.identifier != "en")) {
                                Task { note = await vm.setExpiry(t, seconds: s, model: model) }
                            }
                        }
                    } label: { Label("detail.change_expiry", systemImage: "clock.arrow.circlepath") }
                    if let n = note { Text(n).font(.footnote).foregroundStyle(.orange) }
                    if let hard = t.hardExpiresAt { Text(String(format: tr("detail.max_until"), hard.formatted(date: .abbreviated, time: .shortened))).font(.footnote).foregroundStyle(.secondary) }
                }
            }
            if let files = t.files, !files.isEmpty {
                Section("detail.files") { ForEach(files) { f in HStack { Text(f.relativePath).lineLimit(1).truncationMode(.middle); Spacer(); Text(Fmt.bytes(f.size)).foregroundStyle(.secondary) }.font(.subheadline) } }
            }
            Section { Button("common.delete", role: .destructive) { confirmDelete = true } }
        }
        .readableWidth()
        .navigationTitle(t.title ?? "—")
        .inlineNavigationTitle()
        .task { if t.files == nil, let api = model.api, let full: TransferDTO = try? await api.send("GET", "/transfers/\(t.id)") { if let i = vm.items.firstIndex(where: { $0.id == t.id }) { vm.items[i] = full } } }
        .confirmationDialog("detail.delete_confirm", isPresented: $confirmDelete, titleVisibility: .visible) {
            Button("common.delete", role: .destructive) { Task { await vm.delete(t, model: model) } }
        }
    }
}

enum QR {
    static func image(_ text: String) -> CGImage? {
        let f = CIFilter.qrCodeGenerator()
        f.message = Data(text.utf8)
        f.correctionLevel = "M"
        guard let out = f.outputImage?.transformed(by: CGAffineTransform(scaleX: 8, y: 8)) else { return nil }
        return CIContext().createCGImage(out, from: out.extent)
    }
}

enum Clipboard {
    static func copy(_ text: String) {
        #if os(macOS)
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
        #else
        UIPasteboard.general.string = text
        #endif
    }
}
