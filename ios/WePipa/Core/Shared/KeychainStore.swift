import Foundation
#if canImport(Security)
import Security

/// Llavero: tokens y secretos. `AfterFirstUnlockThisDeviceOnly` permite continuar subidas con el dispositivo bloqueado
/// y evita que se copien a otros dispositivos mediante respaldos.
enum KeychainStore {
    private static let service = "transfer.app"

    private static func base(_ account: String) -> [String: Any] {
        var q: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
                                kSecAttrService as String: service,
                                kSecAttrAccount as String: account]
        if let group = AppGroup.keychainGroup { q[kSecAttrAccessGroup as String] = group }
        #if os(macOS)
        q[kSecUseDataProtectionKeychain as String] = true   // en Mac, mismo llavero (y grupos de acceso) que en iOS
        #endif
        return q
    }

    @discardableResult
    static func set(_ value: String, account: String) -> Bool {
        let data = Data(value.utf8)
        var query = base(account)
        let status = SecItemUpdate(query as CFDictionary, [kSecValueData as String: data] as CFDictionary)
        if status == errSecSuccess { return true }
        query[kSecValueData as String] = data
        query[kSecAttrAccessible as String] = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly
        return SecItemAdd(query as CFDictionary, nil) == errSecSuccess
    }

    static func get(_ account: String) -> String? {
        var query = base(account)
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        guard SecItemCopyMatching(query as CFDictionary, &out) == errSecSuccess, let data = out as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    static func delete(_ account: String) {
        SecItemDelete(base(account) as CFDictionary)
    }
}
#else
/// Sustituto en memoria para compilar/probar la lógica en Linux. No se usa en iOS.
enum KeychainStore {
    nonisolated(unsafe) private static var mem: [String: String] = [:]
    @discardableResult static func set(_ value: String, account: String) -> Bool { mem[account] = value; return true }
    static func get(_ account: String) -> String? { mem[account] }
    static func delete(_ account: String) { mem[account] = nil }
}
#endif
