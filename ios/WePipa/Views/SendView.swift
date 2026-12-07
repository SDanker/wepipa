import SwiftUI
import PhotosUI
import UniformTypeIdentifiers

struct SendView: View {
    @Environment(AppModel.self) private var model
    @State private var vm = SendViewModel()
    @State private var showFiles = false
    @State private var showCamera = false
    @State private var showPreview = false
    @State private var advanced = false
    @State private var maxDownloads = ""

    var body: some View {
        NavigationStack {
            Form {
                Section("send.add") {
                    Button { showFiles = true } label: { Label("send.from_files", systemImage: "folder") }
                    PhotosPicker(selection: $vm.photoSelection, matching: .any(of: [.images, .videos]), photoLibrary: .shared()) {
                        Label("send.from_photos", systemImage: "photo.on.rectangle")
                    }
                    #if os(iOS)
                    if CameraPicker.isAvailable { Button { showCamera = true } label: { Label("send.from_camera", systemImage: "camera") } }
                    #endif
                    if vm.isImporting { HStack { ProgressView(); Text("send.importing") } }
                }

                if !vm.files.isEmpty {
                    Section {
                        ForEach(vm.files) { f in
                            HStack {
                                Image(systemName: icon(f)).foregroundStyle(.tint).accessibilityHidden(true)
                                VStack(alignment: .leading) {
                                    Text(f.relativePath).lineLimit(1).truncationMode(.middle)
                                    Text(Fmt.bytes(f.size)).font(.caption).foregroundStyle(.secondary)
                                }
                                Spacer()
                                Button { vm.previewURLs = [f.url]; showPreview = true } label: { Image(systemName: "eye") }
                                    .buttonStyle(.borderless).accessibilityLabel(Text("send.preview"))
                            }
                            .swipeActions { Button("common.remove", role: .destructive) { vm.remove(f) } }
                        }
                        .onDelete { idx in idx.map { vm.files[$0] }.forEach { vm.remove($0) } }
                    } header: { Text("send.selected") } footer: {
                        Text(String(format: tr("send.total"), vm.files.count, Fmt.bytes(vm.totalBytes)))
                    }

                    Section("send.options") {
                        TextField("send.title", text: $vm.options.title)
                        TextField("send.message", text: $vm.options.message, axis: .vertical).lineLimit(1...4)
                        Picker("send.expires", selection: Binding(
                            get: { vm.options.expiresInSeconds ?? model.config?.expiration.defaultSeconds ?? 604800 },
                            set: { vm.options.expiresInSeconds = $0 })) {
                            ForEach(model.config?.expiration.allowedSeconds ?? [604800], id: \.self) {
                                Text(Fmt.expiry(seconds: $0, spanish: Locale.current.language.languageCode?.identifier != "en")).tag($0)
                            }
                        }
                        SecureField("send.password", text: $vm.options.password).textContentType(.newPassword)
                        DisclosureGroup("send.advanced", isExpanded: $advanced) {
                            TextField("send.recipient", text: $vm.options.recipientEmail).inputKind(.email)
                            TextField("send.max_downloads", text: $maxDownloads).inputKind(.number)
                            Toggle("send.notify", isOn: $vm.options.notifyOnDownload)
                        }
                    }

                    if let err = vm.validationError(config: model.config) {
                        Section { Text(err).foregroundStyle(.red) }
                    }
                    if let k = vm.errorKey { Section { Text(LocalizedStringKey(k)).foregroundStyle(.red) } }

                    Section {
                        Button {
                            vm.options.maxDownloads = Int(maxDownloads)
                            if vm.needsCellularWarning() { vm.showCellularWarning = true } else { vm.send(model: model); maxDownloads = "" }
                        } label: { Text("send.send").frame(maxWidth: .infinity).font(.headline) }
                        .buttonStyle(.borderedProminent)
                        .disabled(vm.validationError(config: model.config) != nil || model.config?.acceptingUploads == false)
                    }
                }
            }
            .readableWidth()
            .navigationTitle("tab.send")
            .fileImporter(isPresented: $showFiles, allowedContentTypes: [.item, .folder], allowsMultipleSelection: true) { result in
                if case .success(let urls) = result { Task { await vm.add(urls: urls) } }
            }
            #if os(iOS)
            .fullScreenCover(isPresented: $showCamera) { CameraPicker { vm.append([$0]) }.ignoresSafeArea() }
            #endif
            .quickLook(isPresented: $showPreview, urls: vm.previewURLs ?? [])
            .onChange(of: vm.photoSelection) { _, items in if !items.isEmpty { Task { await vm.add(photos: items) } } }
            .confirmationDialog("send.cellular_title", isPresented: $vm.showCellularWarning, titleVisibility: .visible) {
                Button("send.cellular_continue") { vm.send(model: model) }
                Button("send.cellular_wait_wifi") {
                    UserDefaults.standard.set(false, forKey: SettingsKey.uploadCellular); vm.send(model: model)
                }
                Button("common.cancel", role: .cancel) {}
            } message: { Text(String(format: tr("send.cellular_message"), Fmt.bytes(vm.totalBytes))) }
        }
    }

    private func icon(_ f: PickedFile) -> String {
        guard let t = UTType(mimeType: f.mime ?? "") else { return "doc" }
        if t.conforms(to: .image) { return "photo" }
        if t.conforms(to: .movie) { return "film" }
        if t.conforms(to: .pdf) { return "doc.richtext" }
        return "doc"
    }
}
