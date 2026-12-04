import SwiftUI
import WidgetKit

// Los widgets solo leen el resumen que la app deja en el App Group: no hacen red ni tienen acceso a tokens.
// Los títulos se marcan como `privacySensitive` (se ocultan en pantalla bloqueada si el usuario lo configura).

struct SnapshotEntry: TimelineEntry {
    let date: Date
    let snapshot: WidgetSnapshot?
}

struct SnapshotProvider: TimelineProvider {
    func placeholder(in context: Context) -> SnapshotEntry { SnapshotEntry(date: Date(), snapshot: .placeholder) }
    func getSnapshot(in context: Context, completion: @escaping (SnapshotEntry) -> Void) {
        completion(SnapshotEntry(date: Date(), snapshot: context.isPreview ? .placeholder : WidgetSnapshot.load()))
    }
    func getTimeline(in context: Context, completion: @escaping (Timeline<SnapshotEntry>) -> Void) {
        // WidgetKit limita la frecuencia de recarga; la app además fuerza una recarga cuando cambia el estado.
        let entry = SnapshotEntry(date: Date(), snapshot: WidgetSnapshot.load())
        completion(Timeline(entries: [entry], policy: .after(Date().addingTimeInterval(30 * 60))))
    }
}

// MARK: Transferencias activas y próximas a vencer

struct TransfersWidgetView: View {
    @Environment(\.widgetFamily) private var family
    let entry: SnapshotEntry

    var body: some View {
        if let s = entry.snapshot {
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Image(systemName: "arrow.up.arrow.down.circle.fill").foregroundStyle(.tint)
                    Text(s.serverName).font(.caption.weight(.semibold)).lineLimit(1)
                }
                HStack(alignment: .firstTextBaseline, spacing: 14) {
                    stat(s.activeCount, "widget.active")
                    stat(s.uploadingCount, "widget.uploading")
                    stat(s.expiringSoonCount, "widget.expiring")
                }
                if family != .systemSmall {
                    ForEach(Array(s.latest.prefix(3).enumerated()), id: \.offset) { _, item in
                        HStack {
                            Text(item.title).lineLimit(1).privacySensitive()
                            Spacer()
                            Text(Fmt.duration(TimeInterval(item.secondsRemaining))).foregroundStyle(.secondary)
                        }.font(.caption)
                    }
                }
                Spacer(minLength: 0)
            }
            .widgetURL(URL(string: "\(AppGroup.urlScheme)://transfers"))
        } else {
            VStack(spacing: 6) { Image(systemName: "person.crop.circle.badge.questionmark"); Text("widget.signin").font(.caption).multilineTextAlignment(.center) }
        }
    }

    private func stat(_ n: Int, _ key: LocalizedStringKey) -> some View {
        VStack(alignment: .leading) { Text("\(n)").font(.title2.bold()); Text(key).font(.caption2).foregroundStyle(.secondary) }
    }
}

struct TransfersWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "TransfersWidget", provider: SnapshotProvider()) { entry in
            TransfersWidgetView(entry: entry).containerBackground(.fill.tertiary, for: .widget)
        }
        .configurationDisplayName("widget.transfers.name")
        .description("widget.transfers.desc")
        .supportedFamilies([.systemSmall, .systemMedium])
    }
}

// MARK: Acceso rápido para enviar

struct QuickSendWidgetView: View {
    var body: some View {
        VStack(spacing: 8) {
            Image(systemName: "paperplane.circle.fill").font(.system(size: 42)).foregroundStyle(.tint)
            Text("widget.send").font(.headline)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .widgetURL(URL(string: "\(AppGroup.urlScheme)://send"))
    }
}

struct QuickSendWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "QuickSendWidget", provider: SnapshotProvider()) { _ in
            QuickSendWidgetView().containerBackground(.fill.tertiary, for: .widget)
        }
        .configurationDisplayName("widget.quicksend.name")
        .description("widget.quicksend.desc")
        .supportedFamilies([.systemSmall])
    }
}

// MARK: Almacenamiento (solo administradores; el servidor decide quién ve estos datos)

struct StorageWidgetView: View {
    let entry: SnapshotEntry
    var body: some View {
        if let a = entry.snapshot?.admin {
            VStack(alignment: .leading, spacing: 6) {
                Text("widget.storage").font(.caption.weight(.semibold))
                Gauge(value: min(1, a.usageRatio)) { EmptyView() } currentValueLabel: { Text(Fmt.percent(a.usageRatio)) }
                    .gaugeStyle(.accessoryCircularCapacity).tint(color(a))
                Text(String(format: NSLocalizedString("widget.available", comment: ""), Fmt.bytes(a.availableBytes))).font(.caption2)
                Label(LocalizedStringKey(a.storageAvailable ? "widget.ok" : "widget.problem"), systemImage: a.storageAvailable ? "checkmark.circle" : "exclamationmark.triangle")
                    .font(.caption2).foregroundStyle(a.storageAvailable ? .green : .red)
            }
            .widgetURL(URL(string: "\(AppGroup.urlScheme)://profile"))
        } else {
            Text("widget.admin_only").font(.caption).multilineTextAlignment(.center)
        }
    }
    private func color(_ a: WidgetSnapshot.Admin) -> Color { a.usageRatio >= 0.95 ? .red : a.usageRatio >= 0.85 ? .orange : a.usageRatio >= 0.7 ? .yellow : .green }
}

struct StorageWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "StorageWidget", provider: SnapshotProvider()) { entry in
            StorageWidgetView(entry: entry).containerBackground(.fill.tertiary, for: .widget)
        }
        .configurationDisplayName("widget.storage.name")
        .description("widget.storage.desc")
        .supportedFamilies([.systemSmall])
    }
}

@main
struct TransferWidgetsBundle: WidgetBundle {
    var body: some Widget {
        TransfersWidget()
        QuickSendWidget()
        StorageWidget()
        TransferLiveActivity()
    }
}
