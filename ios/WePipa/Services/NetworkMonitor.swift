import Foundation
import Network
import Observation

enum NetworkStatus: Equatable {
    case offline, wifi, cellular, other
    var isOnline: Bool { self != .offline }
}

/// Estado de conectividad. Las transferencias lo usan para pausar/reanudar según las preferencias del usuario.
@MainActor @Observable
final class NetworkMonitor {
    static let shared = NetworkMonitor()
    private(set) var status: NetworkStatus = .other
    private(set) var isConstrained = false      // Modo de datos bajos
    var onChange: (() -> Void)?
    private let monitor = NWPathMonitor()

    private init() {
        monitor.pathUpdateHandler = { [weak self] path in
            let s: NetworkStatus
            if path.status != .satisfied { s = .offline }
            else if path.usesInterfaceType(.wifi) || path.usesInterfaceType(.wiredEthernet) { s = .wifi }
            else if path.usesInterfaceType(.cellular) { s = .cellular }
            else { s = .other }
            let constrained = path.isConstrained
            Task { @MainActor in
                guard let self else { return }
                let changed = self.status != s || self.isConstrained != constrained
                self.status = s
                self.isConstrained = constrained
                if changed { self.onChange?() }
            }
        }
        monitor.start(queue: DispatchQueue(label: "net.monitor"))
    }
}
