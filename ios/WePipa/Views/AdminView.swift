import SwiftUI

/// Sección administrativa: el servidor decide qué se puede ver y hacer (rol admin); la app solo la muestra.
struct AdminView: View {
    @Environment(AppModel.self) private var model
    @State private var vm = AdminViewModel()

    var body: some View {
        List {
            if let s = vm.storage {
                Section("admin.storage") {
                    Gauge(value: min(1, s.usageRatio)) { Text("admin.usage") } currentValueLabel: { Text(Fmt.percent(s.usageRatio)) }
                        .tint(s.usageRatio >= 0.95 ? .red : s.usageRatio >= 0.85 ? .orange : s.usageRatio >= 0.7 ? .yellow : .green)
                    LabeledContent("admin.capacity", value: Fmt.bytes(s.maxBytes))
                    LabeledContent("admin.used", value: Fmt.bytes(s.usedBytes))
                    LabeledContent("admin.reserved", value: Fmt.bytes(s.reservedBytes))
                    LabeledContent("admin.available", value: Fmt.bytes(s.availableBytes))
                    if !s.storageAvailable { Label("admin.storage_unavailable", systemImage: "exclamationmark.triangle.fill").foregroundStyle(.red) }
                }
            }
            if let st = vm.stats {
                Section("admin.stats") {
                    LabeledContent("admin.users", value: "\(st.users)")
                    LabeledContent("admin.sessions", value: "\(st.activeSessions)")
                    LabeledContent("admin.active_transfers", value: "\(st.transfersByStatus["active"] ?? 0)")
                    LabeledContent("admin.uploading", value: "\(st.transfersByStatus["uploading"] ?? 0)")
                    ForEach(st.transfersBySource.sorted(by: { $0.key < $1.key }), id: \.key) { LabeledContent($0.key, value: "\($0.value)") }
                }
            }
            Section {
                Button { Task { await vm.runCleanup(model: model) } } label: { Label("admin.run_cleanup", systemImage: "sparkles") }
                if let r = vm.cleanupResult { Text(r).font(.caption2).foregroundStyle(.secondary) }
            }
            Section("admin.transfers") {
                ForEach(vm.transfers) { t in
                    TransferRow(t: t)
                        .swipeActions { if t.isActive || t.status == "uploading" { Button("common.delete", role: .destructive) { Task { await vm.delete(t, model: model) } } } }
                }
            }
            if let e = vm.errorMessage { Section { Text(e).foregroundStyle(.red) } }
        }
        .navigationTitle("admin.title")
        .refreshable { await vm.load(model: model) }
        .task { await vm.load(model: model) }
    }
}
