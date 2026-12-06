import Foundation

enum SettingsKey {
    static let uploadCellular = "set.upload.cellular"
    static let downloadCellular = "set.download.cellular"
    static let respectLowData = "set.lowdata.respect"
    static let maxConcurrent = "set.concurrent.max"
    static let warnCellular = "set.cellular.warn"
    static let liveActivities = "set.liveactivities"
    static let biometricLock = "set.biometric.lock"
}

/// Preferencias locales de red y seguridad. Las vistas usan @AppStorage con las mismas claves.
struct AppSettings {
    var uploadOverCellular = true
    var downloadOverCellular = true
    var respectLowDataMode = true
    var maxConcurrent = 2
    var warnLargeOnCellular = true
    var liveActivities = true
    var biometricLock = false

    static let largeTransferThreshold: Int64 = 100 * 1024 * 1024

    static func registerDefaults() {
        UserDefaults.standard.register(defaults: [
            SettingsKey.uploadCellular: true, SettingsKey.downloadCellular: true, SettingsKey.respectLowData: true,
            SettingsKey.maxConcurrent: 2, SettingsKey.warnCellular: true, SettingsKey.liveActivities: true,
            SettingsKey.biometricLock: false,
        ])
    }

    static var current: AppSettings {
        let d = UserDefaults.standard
        return AppSettings(
            uploadOverCellular: d.bool(forKey: SettingsKey.uploadCellular),
            downloadOverCellular: d.bool(forKey: SettingsKey.downloadCellular),
            respectLowDataMode: d.bool(forKey: SettingsKey.respectLowData),
            maxConcurrent: max(1, min(5, d.integer(forKey: SettingsKey.maxConcurrent))),
            warnLargeOnCellular: d.bool(forKey: SettingsKey.warnCellular),
            liveActivities: d.bool(forKey: SettingsKey.liveActivities),
            biometricLock: d.bool(forKey: SettingsKey.biometricLock))
    }
}
