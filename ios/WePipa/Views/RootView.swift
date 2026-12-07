import SwiftUI

struct RootView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        ZStack {
            switch model.phase {
            case .launching: ProgressView().controlSize(.large)
            case .needsServer: ServerSetupView(isInitial: true)
            case .needsLogin: LoginView()
            case .ready: MainTabView()
            }
            if let v = model.updateRequired { UpdateRequiredView(version: v) }
            if model.isLocked { LockView() }
        }
        .animation(.default, value: model.phase)
        .sheet(item: $model.receiveRequest) { req in ReceiveView(request: req).largeSheetOnPad() }
        .sheet(isPresented: Binding(get: { model.configureURL != nil }, set: { if !$0 { model.configureURL = nil } })) {
            ServerSetupView(isInitial: false, prefill: model.configureURL?.absoluteString)
        }
    }
}

struct MainTabView: View {
    @Environment(AppModel.self) private var model
    var body: some View {
        @Bindable var model = model
        TabView(selection: $model.tab) {
            HomeView().tabItem { Label("tab.home", systemImage: "house") }.tag(AppTab.home)
            SendView().tabItem { Label("tab.send", systemImage: "paperplane.fill") }.tag(AppTab.send)
            TransfersView().tabItem { Label("tab.transfers", systemImage: "arrow.up.arrow.down.circle") }.tag(AppTab.transfers)
            ActivityTabView().tabItem { Label("tab.activity", systemImage: "bell") }.tag(AppTab.activity)
            ProfileView().tabItem { Label("tab.profile", systemImage: "person.crop.circle") }.tag(AppTab.profile)
        }
    }
}

struct UpdateRequiredView: View {
    let version: String
    var body: some View {
        VStack(spacing: 16) {
            Image(systemName: "arrow.down.app").font(.system(size: 56)).foregroundStyle(.tint).accessibilityHidden(true)
            Text("update.title").font(.title2.bold())
            Text(String(format: tr("update.message"), version)).multilineTextAlignment(.center).foregroundStyle(.secondary)
        }
        .padding(32)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(.background)
    }
}

/// Bloqueo local con Face ID / Touch ID (o código del dispositivo). Complementa, no sustituye, la sesión del servidor.
struct LockView: View {
    @Environment(AppModel.self) private var model
    var body: some View {
        ZStack {
            Rectangle().fill(.ultraThickMaterial).ignoresSafeArea()
            VStack(spacing: 16) {
                Image(systemName: "lock.fill").font(.system(size: 48)).accessibilityHidden(true)
                Text("lock.title").font(.title3.bold())
                Button("lock.unlock") { Task { await unlock() } }.buttonStyle(.borderedProminent)
            }
        }
        .task { await unlock() }
    }
    private func unlock() async {
        if await Biometrics.authenticate(reason: tr("lock.reason")) { model.isLocked = false; Haptics.success() }
    }
}
