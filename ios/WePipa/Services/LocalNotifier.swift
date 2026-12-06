import Foundation
import UserNotifications

enum LocalNotifier {
    static func requestAuthorization() async -> Bool {
        (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])) ?? false
    }

    /// Notificaciones locales genéricas (sin nombres de archivo en pantalla bloqueada).
    static func post(id: String, titleKey: String, bodyKey: String, deepLink: String? = nil) {
        let c = UNMutableNotificationContent()
        c.title = NSLocalizedString(titleKey, comment: "")
        c.body = NSLocalizedString(bodyKey, comment: "")
        c.sound = .default
        if let deepLink { c.userInfo = ["deeplink": deepLink] }
        let req = UNNotificationRequest(identifier: id, content: c, trigger: nil)
        UNUserNotificationCenter.current().add(req)
    }
}
