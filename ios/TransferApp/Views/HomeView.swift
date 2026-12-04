import SwiftUI

struct HomeView: View {
    @Environment(AppModel.self) private var model
    @State private var link = ""
    @State private var linkError = false

    private var activeJobs: [UploadJobRecord] { model.uploads.jobs.filter { $0.state.isActive || $0.state == .paused } }
    private var expiringSoon: [TransferDTO] { model.transfers.filter { $0.isActive && $0.secondsRemaining < 86400 } }

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(spacing: 20) {
                    header
                    Button { Haptics.tap(); model.tab = .send } label: {
                        Label("home.new_transfer", systemImage: "plus.circle.fill")
                            .font(.title3.weight(.semibold)).frame(maxWidth: .infinity).padding(.vertical, 18)
                    }
                    .buttonStyle(.borderedProminent).controlSize(.large)
                    .accessibilityHint(Text("home.new_transfer.hint"))

                    if !activeJobs.isEmpty { card("home.in_progress") {
                        ForEach(activeJobs) { j in
                            VStack(alignment: .leading, spacing: 6) {
                                Text(j.displayTitle).font(.subheadline.weight(.medium)).lineLimit(1)
                                ProgressRow(fraction: model.uploads.progress[j.id]?.fraction ?? Double(j.confirmedBytes) / Double(max(j.totalBytes, 1)))
                            }
                        }
                    } }

                    if !expiringSoon.isEmpty { card("home.expiring_soon") {
                        ForEach(expiringSoon) { t in
                            HStack { Text(t.title ?? "—").lineLimit(1); Spacer(); Text(Fmt.duration(TimeInterval(t.secondsRemaining))).foregroundStyle(.secondary) }
                                .font(.subheadline)
                        }
                    } }

                    card("home.receive_link") {
                        HStack {
                            TextField("home.paste_placeholder", text: $link).textInputAutocapitalization(.never).autocorrectionDisabled().keyboardType(.URL)
                            Button("home.open") { open() }.disabled(link.isEmpty)
                        }
                        if linkError { Text("home.invalid_link").font(.footnote).foregroundStyle(.red) }
                    }
                }
                .padding()
            }
            .navigationTitle(model.branding?.name ?? "Transfer")
            .refreshable { await model.refreshTransfers() }
        }
    }

    private var header: some View {
        HStack(spacing: 12) {
            if let s = model.branding?.logoUrl, let u = URL(string: s) {
                AsyncImage(url: u) { $0.resizable().scaledToFit() } placeholder: { Color.clear }.frame(height: 36).accessibilityHidden(true)
            }
            VStack(alignment: .leading) {
                Text(String(format: tr("home.hello"), model.user?.displayName ?? model.user?.email ?? "")).font(.headline)
                Text(model.activeProfile?.host ?? "").font(.footnote).foregroundStyle(.secondary)
            }
            Spacer()
        }
    }

    private func card<Content: View>(_ title: LocalizedStringKey, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(title).font(.headline)
            content()
        }
        .padding().frame(maxWidth: .infinity, alignment: .leading)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 16))
    }

    private func open() {
        guard let url = URL(string: link.trimmingCharacters(in: .whitespacesAndNewlines)), DeepLink.parse(url, scheme: AppGroup.urlScheme) != nil else {
            linkError = true; Haptics.error(); return
        }
        linkError = false; model.handle(url: url); link = ""
    }
}
