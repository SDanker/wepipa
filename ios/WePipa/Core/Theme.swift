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
    /// `.increased` cuando la fila está seleccionada (fondo de acento): el color de estado no se leería sobre él.
    @Environment(\.backgroundProminence) private var prominence
    var body: some View {
        let onAccent = prominence == .increased
        Text(LocalizedStringKey("status." + status))
            .font(.caption.weight(.medium))
            .padding(.horizontal, 8).padding(.vertical, 3)
            .background((onAccent ? Color.white.opacity(0.25) : color.opacity(0.15)), in: Capsule())
            .foregroundStyle(onAccent ? Color.white : color)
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

struct ReadableWidth: ViewModifier {
    let maxWidth: CGFloat
    @State private var width: CGFloat = 0

    func body(content: Content) -> some View {
        Group {
            // contentMargins reemplaza los márgenes por defecto de List/Form: solo se aplica cuando sobra ancho,
            // si no, en iPhone las tarjetas quedarían pegadas a los bordes.
            if width > maxWidth {
                content.contentMargins(.horizontal, (width - maxWidth) / 2, for: .scrollContent)
            } else {
                content
            }
        }
        .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { width = $0 }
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

    /// Limita el ancho del contenido desplazable (ScrollView, List, Form) y lo centra en pantallas anchas como el iPad.
    /// Usa márgenes de contenido, así el fondo y la barra de desplazamiento siguen ocupando todo el ancho.
    func readableWidth(_ maxWidth: CGFloat = 700) -> some View { modifier(ReadableWidth(maxWidth: maxWidth)) }

    /// Hoja de tamaño página en iPad (iOS 18+): la hoja de formulario por defecto corta la lista de archivos.
    @ViewBuilder func largeSheetOnPad() -> some View {
        if #available(iOS 18, macOS 15, *) { presentationSizing(.page) } else { self }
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
