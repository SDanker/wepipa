import SwiftUI
import WidgetKit
import ActivityKit

struct TransferLiveActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: TransferActivityAttributes.self) { context in
            LockScreenView(state: context.state, files: context.attributes.fileCount)
                .padding()
                .activityBackgroundTint(Color(.systemBackground).opacity(0.9))
        } dynamicIsland: { context in
            DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    Image(systemName: icon(context.state.status)).font(.title2).foregroundStyle(.tint)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    Text(Fmt.percent(context.state.fraction)).font(.title3.monospacedDigit().bold())
                }
                DynamicIslandExpandedRegion(.center) {
                    Text(label(context.state.status)).font(.subheadline)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    VStack(alignment: .leading, spacing: 4) {
                        ProgressView(value: context.state.fraction)
                        HStack {
                            Text("\(Fmt.bytes(context.state.sentBytes)) / \(Fmt.bytes(context.state.totalBytes))")
                            Spacer()
                            if context.state.bytesPerSecond > 0 { Text("\(Fmt.bytes(Int64(context.state.bytesPerSecond)))/s") }
                            if context.state.etaSeconds >= 0 { Text("· " + Fmt.duration(context.state.etaSeconds)) }
                        }.font(.caption2).foregroundStyle(.secondary)
                    }
                }
            } compactLeading: {
                Image(systemName: icon(context.state.status)).foregroundStyle(.tint)
            } compactTrailing: {
                Text(Fmt.percent(context.state.fraction)).font(.caption2.monospacedDigit())
            } minimal: {
                Gauge(value: context.state.fraction) { EmptyView() }.gaugeStyle(.accessoryCircularCapacity).tint(.accentColor)
            }
            .widgetURL(URL(string: "\(AppGroup.urlScheme)://transfers"))
        }
    }

    private func icon(_ s: TransferActivityAttributes.Status) -> String {
        switch s {
        case .done: return "checkmark.circle.fill"
        case .failed: return "exclamationmark.triangle.fill"
        case .paused, .waiting: return "pause.circle.fill"
        default: return "arrow.up.circle.fill"
        }
    }
    private func label(_ s: TransferActivityAttributes.Status) -> LocalizedStringKey {
        switch s {
        case .preparing: return "live.preparing"
        case .uploading: return "live.uploading"
        case .paused: return "live.paused"
        case .waiting: return "live.waiting"
        case .completing: return "live.completing"
        case .done: return "live.done"
        case .failed: return "live.failed"
        }
    }
}

struct LockScreenView: View {
    let state: TransferActivityAttributes.ContentState
    let files: Int
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Image(systemName: "arrow.up.circle.fill").foregroundStyle(.tint)
                Text(String(format: NSLocalizedString("live.files", comment: ""), files)).font(.headline)
                Spacer()
                Text(Fmt.percent(state.fraction)).font(.headline.monospacedDigit())
            }
            ProgressView(value: state.fraction)
            HStack {
                Text("\(Fmt.bytes(state.sentBytes)) / \(Fmt.bytes(state.totalBytes))")
                Spacer()
                if state.bytesPerSecond > 0 { Text("\(Fmt.bytes(Int64(state.bytesPerSecond)))/s") }
                if state.etaSeconds >= 0 { Text("· " + Fmt.duration(state.etaSeconds)) }
            }.font(.caption).foregroundStyle(.secondary)
        }
    }
}
