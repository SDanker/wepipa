import SwiftUI

struct ActivityTabView: View {
    @Environment(AppModel.self) private var model
    @State private var vm = ActivityViewModel()

    var body: some View {
        NavigationStack {
            List {
                if vm.events.isEmpty && !vm.loading { Text("activity.empty").foregroundStyle(.secondary) }
                ForEach(vm.events) { e in
                    Button {
                        if let id = e.transferId, e.type.hasPrefix("transfer.") { model.openTransfer(id: id) }
                    } label: {
                        HStack(spacing: 12) {
                            Image(systemName: symbol(e.type)).foregroundStyle(color(e.type)).frame(width: 28).accessibilityHidden(true)
                            VStack(alignment: .leading, spacing: 2) {
                                Text(LocalizedStringKey(ActivityViewModel.titleKey(e.type)))
                                if let t = e.data?["title"]?.stringValue { Text(t).font(.subheadline).foregroundStyle(.secondary).lineLimit(1) }
                                Text(e.ts, style: .relative).font(.caption).foregroundStyle(.tertiary)
                            }
                        }
                    }
                    .foregroundStyle(.primary)
                }
            }
            .readableWidth()
            .navigationTitle("tab.activity")
            .refreshable { await vm.load(model: model) }
            .task { await vm.load(model: model) }
        }
    }

    private func symbol(_ t: String) -> String {
        switch t {
        case "transfer.created": return "checkmark.circle.fill"
        case "transfer.downloaded": return "arrow.down.circle.fill"
        case "transfer.expiring": return "clock.badge.exclamationmark"
        case "transfer.expired": return "clock.badge.xmark"
        case "transfer.received": return "tray.and.arrow.down.fill"
        case "transfer.failed": return "exclamationmark.triangle.fill"
        case "transfer.deleted": return "trash"
        case "storage.level", "storage.unavailable": return "externaldrive.badge.exclamationmark"
        default: return "server.rack"
        }
    }
    private func color(_ t: String) -> Color {
        switch t {
        case "transfer.created", "transfer.received": return .green
        case "transfer.failed", "storage.unavailable", "worker.failure": return .red
        case "transfer.expiring", "storage.level": return .orange
        default: return .accentColor
        }
    }
}
