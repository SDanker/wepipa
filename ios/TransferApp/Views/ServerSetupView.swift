import SwiftUI

struct ServerSetupView: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let isInitial: Bool
    var prefill: String? = nil
    @State private var vm = ServerSetupViewModel()
    @State private var showScanner = false

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    Image(systemName: "server.rack").font(.system(size: 44)).foregroundStyle(.tint).frame(maxWidth: .infinity).accessibilityHidden(true)
                    Text("server.intro").font(.callout).foregroundStyle(.secondary)
                }
                Section("server.address") {
                    TextField("server.placeholder", text: $vm.address)
                        .textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL).textContentType(.URL)
                        .onSubmit { Task { await vm.validate() } }
                        .accessibilityIdentifier("server.address")
                    Button { showScanner = true } label: { Label("server.scan_qr", systemImage: "qrcode.viewfinder") }
                    Button { Task { await vm.validate() } } label: { Label("server.validate", systemImage: "checkmark.seal") }
                        .disabled(vm.address.isEmpty || vm.phase == .checking)
                        .accessibilityIdentifier("server.validate")
                }
                switch vm.phase {
                case .idle: EmptyView()
                case .checking: Section { HStack { ProgressView(); Text("server.checking") } }
                case .failed(let msg): Section { Label(msg, systemImage: "exclamationmark.triangle.fill").foregroundStyle(.red) }
                case .ok:
                    if let c = vm.config {
                        Section("server.found") {
                            LabeledContent("server.name", value: c.name)
                            LabeledContent("server.version", value: c.serverVersion)
                            LabeledContent("server.api", value: "v" + c.apiVersion)
                            LabeledContent("server.connection") {
                                Label(LocalizedStringKey(vm.secureConnection ? "server.https_valid" : "server.http_insecure"), systemImage: vm.secureConnection ? "lock.fill" : "lock.open.fill")
                                    .foregroundStyle(vm.secureConnection ? .green : .orange)
                            }
                            LabeledContent("server.max_file", value: Fmt.bytes(c.limits.maxFileBytes))
                            LabeledContent("server.features") {
                                Text([c.features.guestUploads ? tr("server.feature.guests") : nil, c.features.registration ? tr("server.feature.registration") : nil,
                                      tr("server.feature.resumable")].compactMap { $0 }.joined(separator: ", ")).multilineTextAlignment(.trailing)
                            }
                        }
                        Section {
                            Button { connect(c) } label: { Text("server.connect").frame(maxWidth: .infinity).font(.headline) }
                                .buttonStyle(.borderedProminent)
                        }
                    }
                }
            }
            .navigationTitle("server.title")
            .toolbar { if !isInitial { ToolbarItem(placement: .cancellationAction) { Button("common.cancel") { dismiss() } } } }
            .sheet(isPresented: $showScanner) {
                NavigationStack {
                    QRScannerView { text in showScanner = false; vm.apply(scanned: text); Task { await vm.validate() } }
                        .ignoresSafeArea()
                        .navigationTitle("server.scan_qr").navigationBarTitleDisplayMode(.inline)
                        .toolbar { ToolbarItem(placement: .cancellationAction) { Button("common.cancel") { showScanner = false } } }
                }
            }
            .task { if let p = prefill { vm.address = p; await vm.validate() } }
        }
    }

    private func connect(_ c: PublicConfig) {
        guard let url = vm.url else { return }
        model.addProfile(name: c.name, url: url)
        model.configureURL = nil
        if !isInitial { dismiss() }
    }
}
