import Foundation
#if canImport(WidgetKit)
import WidgetKit
#endif

/// Publica en el App Group un resumen mínimo para los widgets (sin tokens ni contenido de archivos).
enum SnapshotWriter {
    static func write(serverName: String, transfers: [TransferDTO], uploading: Int, admin: AdminStorage?) {
        let active = transfers.filter { $0.isActive }
        let soon = active.filter { $0.secondsRemaining < 24 * 3600 }.count
        let latest = active.prefix(3).map { WidgetSnapshot.Item(title: $0.title ?? "—", secondsRemaining: $0.secondsRemaining, totalBytes: $0.totalBytes) }
        let adminSnap = admin.map {
            WidgetSnapshot.Admin(usageRatio: $0.usageRatio, availableBytes: $0.availableBytes, maxBytes: $0.maxBytes, level: $0.level, storageAvailable: $0.storageAvailable)
        }
        let snap = WidgetSnapshot(updatedAt: Date(), serverName: serverName, activeCount: active.count, uploadingCount: uploading,
                                  expiringSoonCount: soon, latest: Array(latest), admin: adminSnap)
        guard !snap.sameContent(as: WidgetSnapshot.load()) else { return }
        snap.save()
        #if canImport(WidgetKit)
        WidgetCenter.shared.reloadAllTimelines()
        #endif
    }

    static func clear() {
        AppGroup.defaults.removeObject(forKey: WidgetSnapshot.key)
        #if canImport(WidgetKit)
        WidgetCenter.shared.reloadAllTimelines()
        #endif
    }
}
