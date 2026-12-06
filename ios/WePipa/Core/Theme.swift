import SwiftUI

extension Color {
    init?(hex: String?) {
        guard var s = hex?.trimmingCharacters(in: .whitespaces), !s.isEmpty else { return nil }
        if s.hasPrefix("#") { s.removeFirst() }
        guard s.count == 6, let v = UInt32(s, radix: 16) else { return nil }
        self.init(red: Double((v >> 16) & 255) / 255, green: Double((v >> 8) & 255) / 255, blue: Double(v & 255) / 255)
    }
}

struct StatusBadge: View {
    let status: String
    var body: some View {
        Text(LocalizedStringKey("status." + status))
            .font(.caption.weight(.medium))
            .padding(.horizontal, 8).padding(.vertical, 3)
            .background(color.opacity(0.15), in: Capsule())
            .foregroundStyle(color)
    }
    private var color: Color {
        switch status {
        case "active", "done": return .green
        case "uploading", "preparing", "queued", "completing": return .blue
        case "paused", "waitingForNetwork": return .orange
        case "failed": return .red
        default: return .secondary
        }
    }
}

struct ProgressRow: View {
    let fraction: Double
    var body: some View {
        ProgressView(value: fraction)
            .accessibilityLabel(Text("common.progress"))
            .accessibilityValue(Text(Fmt.percent(fraction)))
    }
}

func tr(_ key: String) -> String { NSLocalizedString(key, comment: "") }

/// Tipo de dato de un campo de texto: en iOS elige el teclado; en macOS no hay teclado en pantalla y no aplica.
enum InputKind { case email, url, number }

extension View {
    /// Teclado adecuado (y sin mayúscula inicial para correos y URL) en iOS. Sin efecto en macOS.
    @ViewBuilder func inputKind(_ kind: InputKind) -> some View {
        #if os(iOS)
        switch kind {
        case .email: keyboardType(.emailAddress).textInputAutocapitalization(.never)
        case .url: keyboardType(.URL).textInputAutocapitalization(.never)
        case .number: keyboardType(.numberPad)
        }
        #else
        self
        #endif
    }

    /// Título compacto en la barra de navegación de iOS. En macOS los títulos ya son compactos.
    func inlineNavigationTitle() -> some View {
        #if os(iOS)
        navigationBarTitleDisplayMode(.inline)
        #else
        self
        #endif
    }
}
