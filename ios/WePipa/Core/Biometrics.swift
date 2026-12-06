import Foundation
import LocalAuthentication

enum Biometrics {
    enum Kind { case none, faceID, touchID, opticID }

    static var kind: Kind {
        let ctx = LAContext()
        var err: NSError?
        guard ctx.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &err) else { return .none }
        switch ctx.biometryType {
        case .faceID: return .faceID
        case .touchID: return .touchID
        case .opticID: return .opticID
        default: return .none
        }
    }

    /// Desbloqueo local: complementa (no sustituye) la autenticación del servidor. Permite código del dispositivo como alternativa.
    static func authenticate(reason: String) async -> Bool {
        let ctx = LAContext()
        ctx.localizedCancelTitle = NSLocalizedString("common.cancel", comment: "")
        do { return try await ctx.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason) } catch { return false }
    }
}
