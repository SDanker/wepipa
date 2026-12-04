import Foundation
import Observation

@MainActor @Observable
final class ActivityViewModel {
    var events: [ActivityEvent] = []
    var loading = false

    func load(model: AppModel) async {
        guard let api = model.api else { return }
        loading = true; defer { loading = false }
        events = (try? await api.send("GET", "/notifications", query: [URLQueryItem(name: "limit", value: "100")])) ?? events
    }

    static func titleKey(_ type: String) -> String { "activity.event." + type.replacingOccurrences(of: ".", with: "_") }
}
