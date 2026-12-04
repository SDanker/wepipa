import SwiftUI

struct LoginView: View {
    @Environment(AppModel.self) private var model
    @State private var email = ""
    @State private var password = ""
    @State private var code = ""
    @State private var needsCode = false
    @State private var error: String?
    @State private var busy = false
    @State private var showServers = false
    @FocusState private var focus: Field?
    private enum Field { case email, password, code }

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    VStack(spacing: 8) {
                        if let s = model.branding?.logoUrl, let u = URL(string: s) {
                            AsyncImage(url: u) { $0.resizable().scaledToFit() } placeholder: { Color.clear }.frame(height: 56).accessibilityHidden(true)
                        } else { Image(systemName: "arrow.up.doc.fill").font(.system(size: 48)).foregroundStyle(.tint).accessibilityHidden(true) }
                        Text(model.branding?.name ?? model.activeProfile?.name ?? "Transfer").font(.title2.bold())
                        Text(model.activeProfile?.host ?? "").font(.footnote).foregroundStyle(.secondary)
                    }.frame(maxWidth: .infinity)
                }
                Section {
                    TextField("login.email", text: $email).textContentType(.username).keyboardType(.emailAddress)
                        .textInputAutocapitalization(.never).autocorrectionDisabled().focused($focus, equals: .email).submitLabel(.next)
                        .onSubmit { focus = .password }
                    SecureField("login.password", text: $password).textContentType(.password).focused($focus, equals: .password).submitLabel(.go)
                        .onSubmit { Task { await submit() } }
                    if needsCode {
                        TextField("login.code", text: $code).keyboardType(.numberPad).textContentType(.oneTimeCode).focused($focus, equals: .code)
                        Text("login.code.help").font(.footnote).foregroundStyle(.secondary)
                    }
                }
                if let error { Section { Text(error).foregroundStyle(.red) } }
                Section {
                    Button { Task { await submit() } } label: {
                        if busy { ProgressView().frame(maxWidth: .infinity) } else { Text("login.submit").frame(maxWidth: .infinity).font(.headline) }
                    }
                    .buttonStyle(.borderedProminent).disabled(email.isEmpty || password.isEmpty || busy)
                }
                Section {
                    if let base = model.activeProfile?.url {
                        Link("login.forgot", destination: base.appendingPathComponent("forgot"))
                        if model.config?.features.registration == true { Link("login.register", destination: base.appendingPathComponent("register")) }
                    }
                    Button("login.change_server") { showServers = true }
                }
            }
            .navigationTitle("login.title")
            .sheet(isPresented: $showServers) { ServerSetupView(isInitial: false) }
        }
    }

    private func submit() async {
        guard !busy else { return }
        busy = true; error = nil; defer { busy = false }
        do { try await model.login(email: email.trimmingCharacters(in: .whitespaces), password: password, totp: needsCode ? code : nil) }
        catch let e as APIError {
            if e.code == "mfa_required" { needsCode = true; focus = .code }
            else if e.code == "invalid_mfa_code" { error = tr("login.error.code") ; Haptics.error() }
            else if e.code == "invalid_credentials" { error = tr("login.error.credentials"); Haptics.error() }
            else if e.status == 429 { error = tr("login.error.rate_limited") }
            else { error = e.message; Haptics.error() }
        } catch { self.error = error.localizedDescription }
    }
}
