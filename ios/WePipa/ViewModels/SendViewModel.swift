import Foundation
import Observation
import PhotosUI
import SwiftUI

@MainActor @Observable
final class SendViewModel {
    var files: [PickedFile] = []
    var options = SendOptions()
    var isImporting = false
    var errorKey: String?
    var showCellularWarning = false
    var previewURLs: [URL]?
    var photoSelection: [PhotosPickerItem] = []

    var totalBytes: Int64 { files.reduce(0) { $0 + $1.size } }

    func validationError(config: PublicConfig?) -> String? {
        guard let l = config?.limits else { return nil }
        if files.count > l.maxFilesPerTransfer { return tr("send.error.too_many") }
        if files.contains(where: { $0.size > l.maxFileBytes }) { return tr("send.error.file_too_large") }
        if totalBytes > l.maxTransferBytes { return tr("send.error.transfer_too_large") }
        return nil
    }

    func add(urls: [URL]) async {
        isImporting = true; defer { isImporting = false }
        do {
            let picked = try await FileStaging.importURLs(urls)
            append(picked)
        } catch { errorKey = "send.error.import" }
    }

    func add(photos items: [PhotosPickerItem]) async {
        isImporting = true; defer { isImporting = false; photoSelection = [] }
        for item in items {
            do {
                if let media = try await item.loadTransferable(type: PickedMedia.self) { append([try media.asPickedFile()]) }
            } catch { errorKey = "send.error.import" }
        }
    }

    func append(_ new: [PickedFile]) {
        for f in new where !files.contains(where: { $0.relativePath == f.relativePath && $0.size == f.size }) { files.append(f) }
        if !FileStaging.hasSpace(for: totalBytes) { errorKey = "send.error.no_space" }
    }

    func remove(_ f: PickedFile) {
        files.removeAll { $0.id == f.id }
        try? FileManager.default.removeItem(at: f.url.deletingLastPathComponent())
    }

    func reset() { files = []; options = SendOptions(); errorKey = nil }

    /// ¿Hace falta avisar antes de enviar archivos grandes por datos móviles?
    func needsCellularWarning() -> Bool {
        AppSettings.current.warnLargeOnCellular && NetworkMonitor.shared.status == .cellular
            && AppSettings.current.uploadOverCellular && totalBytes >= AppSettings.largeTransferThreshold
    }

    func send(model: AppModel) {
        guard let profile = model.activeProfile, !files.isEmpty else { return }
        if options.expiresInSeconds == nil { options.expiresInSeconds = model.config?.expiration.defaultSeconds }
        model.uploads.enqueue(files: files, options: options, profile: profile, senderEmail: model.user?.email)
        files = []; options = SendOptions()
        Haptics.success()
        model.tab = .transfers
    }
}
