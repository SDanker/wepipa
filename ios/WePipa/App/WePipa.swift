import SwiftUI
import UserNotifications

@main
struct WePipa: App {
    #if os(macOS)
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    #else
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    #endif
    @State private var model = AppModel.shared
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(model)
                .tint(Color(hex: model.branding?.primaryColor) ?? .accentColor)
                .onOpenURL { model.handle(url: $0) }
                .onContinueUserActivity(NSUserActivityTypeBrowsingWeb) { activity in
                    if let url = activity.webpageURL { model.handle(url: url) }
                }
                .task { await model.bootstrap() }
        }
        #if os(macOS)
        .defaultSize(width: 960, height: 700)
        .commands {
            CommandGroup(after: .windowArrangement) {
                Button("dropwidget.toggle") { DropWidgetController.shared.toggle() }
                    .keyboardShortcut("u", modifiers: [.command, .shift])
            }
        }
        #endif
        .onChange(of: scenePhase) { _, new in
            switch new {
            case .active: model.scenePhaseChanged(.active)
            case .background: model.scenePhaseChanged(.background)
            default: model.scenePhaseChanged(.inactive)
            }
        }
    }
}

#if os(macOS)
final class AppDelegate: NSObject, NSApplicationDelegate, UNUserNotificationCenterDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        UNUserNotificationCenter.current().delegate = self
        Task { @MainActor in
            AppModel.shared.startServices()
            DropWidgetController.shared.restore()   // el widget de carga vuelve a abrirse si estaba visible
        }
    }

    func application(_ application: NSApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        let hex = deviceToken.map { String(format: "%02x", $0) }.joined()
        Task { @MainActor in AppModel.shared.deviceTokenReceived(hex) }
    }

    func application(_ application: NSApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        // Sin push (sin capacidad configurada): la app sigue funcionando; solo se pierden los avisos remotos.
    }
}
#else
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        Task { @MainActor in AppModel.shared.startServices() }   // recrea las sesiones en segundo plano si iOS nos relanzó
        return true
    }

    func application(_ application: UIApplication, handleEventsForBackgroundURLSession identifier: String, completionHandler: @escaping () -> Void) {
        Task { @MainActor in
            let m = AppModel.shared
            m.startServices()
            if identifier == UploadManager.sessionIdentifier { m.uploads.backgroundCompletion = completionHandler }
            else if identifier == DownloadManager.sessionIdentifier { m.downloads.backgroundCompletion = completionHandler }
            else { completionHandler() }
        }
    }

    func application(_ application: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken deviceToken: Data) {
        let hex = deviceToken.map { String(format: "%02x", $0) }.joined()
        Task { @MainActor in AppModel.shared.deviceTokenReceived(hex) }
    }

    func application(_ application: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        // Sin push (simulador, sin capacidad configurada): la app sigue funcionando; solo se pierden los avisos remotos.
    }
}
#endif

extension AppDelegate {
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification) async -> UNNotificationPresentationOptions {
        [.banner, .sound]
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse) async {
        let info = response.notification.request.content.userInfo
        let link = info["deeplink"] as? String
        let tid = info["tid"] as? String
        await MainActor.run {
            if let link, let url = URL(string: link) { AppModel.shared.handle(url: url) }
            else if let tid { AppModel.shared.openTransfer(id: tid) }
            else { AppModel.shared.tab = .activity }
        }
    }
}
