import SwiftUI

/// Recibir una transferencia: no requiere cuenta ni sesión.
struct ReceiveView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var vm: ReceiveViewModel
    @State private var preview: [URL]?
    @State private var exporting: [URL]?
    @State private var sharing: [Any]?

    init(request: ReceiveRequest) { _vm = State(initialValue: ReceiveViewModel(request: request)) }

    private var records: [DownloadRecord] { model.downloads.records.filter { $0.transferToken == vm.request.token } }

    var body: some View {
        NavigationStack {
            Group {
                if vm.loading && vm.info == nil { ProgressView() }
                else if let k = vm.errorKey {
                    ContentUnavailableView { Label(LocalizedStringKey(k), systemImage: "exclamationmark.triangle") } actions: {
                        Button("common.retry") { Task { await vm.load(model: model) } }
                    }
                }
                else if let info = vm.info { content(info) }
            }
            .navigationTitle("receive.title")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("common.close") { dismiss() } } }
        }
        .task { await vm.load(model: model) }
        .sheet(isPresented: Binding(get: { preview != nil }, set: { if !$0 { preview = nil } })) { QuickLookView(urls: preview ?? []) }
        .sheet(isPresented: Binding(get: { exporting != nil }, set: { if !$0 { exporting = nil } })) { DocumentExporter(urls: exporting ?? []) }
        .sheet(isPresented: Binding(get: { sharing != nil }, set: { if !$0 { sharing = nil } })) { ShareSheet(items: sharing ?? []) }
    }

    @ViewBuilder private func content(_ info: PublicInfo) -> some View {
        if info.passwordRequired {
            Form {
                Section { Label("receive.password_required", systemImage: "lock.fill") }
                Section {
                    SecureField("login.password", text: $vm.password).submitLabel(.go).onSubmit { Task { await vm.unlock(model: model) } }
                    if let e = vm.unlockError { Text(e).foregroundStyle(.red) }
                    Button("receive.unlock") { Task { await vm.unlock(model: model) } }.disabled(vm.password.isEmpty)
                }
            }
        } else {
            List {
                Section {
                    if let t = info.title { Text(t).font(.headline) }
                    if let s = info.senderName { LabeledContent("receive.from", value: s) }
                    if let m = info.message { Text(m).font(.callout) }
                    LabeledContent("receive.expires_in", value: Fmt.duration(TimeInterval(info.secondsRemaining)))
                    if let left = info.downloadsRemaining { LabeledContent("receive.downloads_left", value: "\(left)") }
                }
                Section("receive.files") {
                    ForEach(info.files ?? []) { f in
                        let rec = records.first { $0.fileID == f.id }
                        VStack(alignment: .leading, spacing: 4) {
                            HStack { Text(f.relativePath).lineLimit(1).truncationMode(.middle); Spacer(); Text(Fmt.bytes(f.size)).foregroundStyle(.secondary).font(.caption) }
                            if let rec { DownloadRow(record: rec, preview: $preview, exporting: $exporting, sharing: $sharing) }
                            else { Button("receive.download") { vm.download([f], model: model) }.buttonStyle(.bordered).controlSize(.small) }
                        }
                    }
                    Button { vm.download((info.files ?? []).filter { f in !records.contains { $0.fileID == f.id } }, model: model) } label: {
                        Label("receive.download_all", systemImage: "arrow.down.circle.fill")
                    }
                }
            }
        }
    }
}
