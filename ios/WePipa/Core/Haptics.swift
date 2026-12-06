#if os(iOS)
import UIKit

enum Haptics {
    static func success() { UINotificationFeedbackGenerator().notificationOccurred(.success) }
    static func error() { UINotificationFeedbackGenerator().notificationOccurred(.error) }
    static func tap() { UIImpactFeedbackGenerator(style: .light).impactOccurred() }
    static func selection() { UISelectionFeedbackGenerator().selectionChanged() }
}
#else
/// En Mac no hay respuesta háptica equivalente para estos eventos: no hace nada.
enum Haptics {
    static func success() {}
    static func error() {}
    static func tap() {}
    static func selection() {}
}
#endif
