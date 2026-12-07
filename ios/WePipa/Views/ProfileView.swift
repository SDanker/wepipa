import SwiftUI

struct ProfileView: View {
    @Environment(AppModel.self) private var model
    @State private var showAddServer = false
    @State private var confirmDelete = false
    @State private var deletePassword = ""
    @State private var deleteError: String?
    @State private var confirmLogout = false

    @AppStorage(SettingsKey.biometricLock) private var biometricLock = false
    @AppStorage(SettingsKey.liveActivities) private var liveActivities = true

    var body: some View {
        NavigationStack {
            List {
                Section("profile.account") {
                    LabeledContent("profile.email", value: model.user?.email ?? "—")
                    if model.isAdmin { Label("profile.admin_role", systemImage: "checkmark.shield").foregroundStyle(.tint) }
                    if model.user?.totpEnabled == true { Label("profile.2fa_on", systemImage: "lock.shield") }
                }

                Section("profile.server") {
                    ForEach(model.profiles) { p in
                        Button {
                            if p.id != model.activeProfile?.id { model.switchProfile(p.id) }
                        } label: {
                            HStack {
                                VStack(alignment: .leading) { Text(p.name); Text(p.host).font(.caption).foregroundStyle(.secondary) }
                                Spacer()
                                if p.id == model.activeProfile?.id { Image(systemName: "checkmark.circle.fill").foregroundStyle(.tint).accessibilityLabel(Text("profile.active")) }
                            }
                        }
                        .foregroundStyle(.primary)
                        .swipeActions { Button("profile.remove_server", role: .destructive) { Task { await model.removeProfile(p.id) } } }
                    }
                    Button { showAddServer = true } label: { Label("profile.add_server", systemImage: "plus") }
                    if let c = model.config { LabeledContent("profile.server_version", value: c.serverVersion) }
                }

                Section("profile.settings") {
                    NavigationLink("settings.notifications") { NotificationSettingsView() }
                    NavigationLink("settings.network") { NetworkSettingsView() }
                    NavigationLink("settings.sessions") { SessionsView() }
                    if Biometrics.kind != .none {
                        Toggle(isOn: $biometricLock) { Label { Text(LocalizedStringKey(Biometrics.kind == .faceID ? "settings.lock_faceid" : "settings.lock_touchid")) } icon: { Image(systemName: "faceid") } }
                    }
                    Toggle(isOn: $liveActivities) { Label("settings.live_activities", systemImage: "platter.filled.bottom.iphone") }
                    #if os(macOS)
                    Toggle(isOn: Binding(get: { DropWidgetController.shared.isVisible },
                                         set: { DropWidgetController.shared.setVisible($0) })) {
                        Label("dropwidget.toggle", systemImage: "square.and.arrow.down.on.square")
                    }
                    #endif
                }

                if model.isAdmin { Section { NavigationLink { AdminView() } label: { Label("admin.title", systemImage: "gauge.with.dots.needle.67percent") } } }

                Section("profile.about") {
                    LabeledContent("profile.version", value: AppModel.appVersion)
                    if let base = model.activeProfile?.url {
                        Link("profile.privacy_policy", destination: base.appendingPathComponent("privacy"))
                    }
                }

                Section {
                    Button("profile.logout", role: .destructive) { confirmLogout = true }
                    Button("profile.delete_account", role: .destructive) { confirmDelete = true }
                } footer: { Text("profile.delete_account.help") }
            }
            .readableWidth()
            .navigationTitle("tab.profile")
            .sheet(isPresented: $showAddServer) { ServerSetupView(isInitial: false) }
            .confirmationDialog("profile.logout_confirm", isPresented: $confirmLogout, titleVisibility: .visible) {
                Button("profile.logout", role: .destructive) { Task { await model.logout() } }
            }
            .alert("profile.delete_account", isPresented: $confirmDelete) {
                SecureField("login.password", text: $deletePassword)
                Button("common.delete", role: .destructive) {
                    Task {
                        do { try await model.deleteAccount(password: deletePassword) }
                        catch { deleteError = error.localizedDescription; Haptics.error() }
                        deletePassword = ""
                    }
                }
                Button("common.cancel", role: .cancel) { deletePassword = "" }
            } message: { Text("profile.delete_account.confirm") }
            .alert("common.error", isPresented: Binding(get: { deleteError != nil }, set: { if !$0 { deleteError = nil } })) {
                Button("common.ok", role: .cancel) {}
            } message: { Text(deleteError ?? "") }
        }
    }
}

struct NotificationSettingsView: View {
    @Environment(AppModel.self) private var model
    @State private var prefs: [String: Bool] = [:]
    @State private var loaded = false
    private let keys = ["complete", "error", "downloaded", "expiring", "expired", "received"]

    var body: some View {
        Form {
            Section("settings.notifications.types") {
                ForEach(keys + (model.isAdmin ? ["admin"] : []), id: \.self) { k in
                    Toggle(LocalizedStringKey("settings.notif." + k), isOn: Binding(
                        get: { prefs[k] ?? true },
                        set: { v in prefs[k] = v; Task { await save(k, v) } }))
                }
            }
            Section { Button("settings.notifications.system") { openSystemNotificationSettings() } }
        }
        .readableWidth()
        .navigationTitle("settings.notifications")
        .task {
            guard !loaded, let api = model.api else { return }
            if let p: [String: Bool] = try? await api.send("GET", "/notifications/prefs") { prefs = p; loaded = true }
        }
    }
    /// Abre los ajustes de notificaciones del sistema para esta app.
    private func openSystemNotificationSettings() {
        #if os(macOS)
        if let u = URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension") { NSWorkspace.shared.open(u) }
        #else
        if let u = URL(string: UIApplication.openSettingsURLString) { UIApplication.shared.open(u) }
        #endif
    }
    private func save(_ k: String, _ v: Bool) async {
        try? await model.api?.sendVoid("PUT", "/notifications/prefs", body: [k: v])
    }
}

struct NetworkSettingsView: View {
    @Environment(AppModel.self) private var model
    @AppStorage(SettingsKey.uploadCellular) private var upCell = true
    @AppStorage(SettingsKey.downloadCellular) private var downCell = true
    @AppStorage(SettingsKey.respectLowData) private var lowData = true
    @AppStorage(SettingsKey.warnCellular) private var warn = true
    @AppStorage(SettingsKey.maxConcurrent) private var maxConcurrent = 2

    var body: some View {
        Form {
            Section { Toggle("settings.upload_cellular", isOn: $upCell); Toggle("settings.download_cellular", isOn: $downCell) }
                footer: { Text("settings.network.footer") }
            Section { Toggle("settings.low_data", isOn: $lowData); Toggle("settings.cellular_warn", isOn: $warn) }
            Section {
                Stepper(value: $maxConcurrent, in: 1...5) { Text(String(format: tr("settings.concurrent"), maxConcurrent)) }
            }
        }
        .readableWidth()
        .navigationTitle("settings.network")
        .onChange(of: upCell) { _, _ in model.uploads.applyNetworkPolicy() }
        .onChange(of: lowData) { _, _ in model.uploads.applyNetworkPolicy() }
        .onChange(of: maxConcurrent) { _, _ in model.uploads.applyNetworkPolicy() }
    }
}

struct SessionsView: View {
    @Environment(AppModel.self) private var model
    @State private var sessions: [SessionDTO] = []

    var body: some View {
        List {
            ForEach(sessions) { s in
                HStack {
                    Image(systemName: s.platform == "ios" ? "iphone" : "desktopcomputer").accessibilityHidden(true)
                    VStack(alignment: .leading) {
                        Text(s.deviceName ?? s.platform ?? "—").lineLimit(1)
                        if let d = s.lastUsedAt { Text(d, style: .relative).font(.caption).foregroundStyle(.secondary) }
                    }
                    Spacer()
                    if s.current { Text("profile.active").font(.caption).foregroundStyle(.secondary) }
                    else { Button("settings.revoke", role: .destructive) { Task { await revoke(s) } }.buttonStyle(.borderless) }
                }
            }
        }
        .readableWidth()
        .navigationTitle("settings.sessions")
        .task { await load() }
    }
    private func load() async { sessions = (try? await model.api?.send("GET", "/auth/sessions")) ?? sessions }
    private func revoke(_ s: SessionDTO) async {
        try? await model.api?.sendVoid("DELETE", "/auth/sessions/\(s.id)")
        await load()
    }
}
