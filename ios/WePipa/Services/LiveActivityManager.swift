import Foundation
#if canImport(ActivityKit) && os(iOS)   // ActivityKit existe en el SDK de macOS, pero sin Live Activities
import ActivityKit

/// Live Activities para cargas activas. Apple limita la frecuencia de actualización: se envían como máximo cada ~2 s.
@MainActor
final class LiveActivityManager {
    private var activities: [UUID: Activity<TransferActivityAttributes>] = [:]
    private var lastUpdate: [UUID: Date] = [:]

    private func status(_ s: JobState) -> TransferActivityAttributes.Status {
        switch s {
        case .preparing, .queued: return .preparing
        case .uploading: return .uploading
        case .paused: return .paused
        case .waitingForNetwork: return .waiting
        case .completing: return .completing
        case .done: return .done
        case .failed, .cancelled: return .failed
        }
    }

    func update(job: UploadJobRecord, progress: JobProgress?) {
        guard AppSettings.current.liveActivities, ActivityAuthorizationInfo().areActivitiesEnabled else { return }
        let p = progress ?? JobProgress(sent: job.confirmedBytes, total: job.totalBytes)
        let state = TransferActivityAttributes.ContentState(
            fraction: p.fraction, sentBytes: p.sent, totalBytes: p.total, bytesPerSecond: p.speed,
            etaSeconds: p.eta.isFinite ? p.eta : -1, status: status(job.state))
        let finished = job.state == .done || job.state == .failed || job.state == .cancelled
        if let activity = activities[job.id] {
            let now = Date()
            if !finished, let last = lastUpdate[job.id], now.timeIntervalSince(last) < 2 { return }
            lastUpdate[job.id] = now
            Task {
                if finished {
                    await activity.end(ActivityContent(state: state, staleDate: nil), dismissalPolicy: .after(Date().addingTimeInterval(8)))
                } else {
                    await activity.update(ActivityContent(state: state, staleDate: Date().addingTimeInterval(120)))
                }
            }
            if finished { activities[job.id] = nil }
        } else if !finished, job.state == .uploading {
            let attrs = TransferActivityAttributes(jobID: job.id.uuidString, fileCount: job.files.count)
            if let a = try? Activity.request(attributes: attrs, content: ActivityContent(state: state, staleDate: nil), pushType: nil) {
                activities[job.id] = a
                lastUpdate[job.id] = Date()
            }
        }
    }
}
#else
@MainActor final class LiveActivityManager {
    func update(job: UploadJobRecord, progress: JobProgress?) {}
}
#endif
