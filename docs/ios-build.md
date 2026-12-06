# Compilar la app iOS

> **Verificación local (4 de diciembre de 2026):** proyecto generado con XcodeGen 2.44.1 y compilación **Production para iOS arm64 correcta** con Xcode 27.2, sin firma (`CODE_SIGNING_ALLOWED=NO`). Se corrigió un error de compilación en ShareExtension. El 5 de diciembre se verificaron también el archivado firmado y la exportación de distribución para `one.pipa.we`, equipo `ANHWVXY62D`, servidor `https://we.pipa.one`. Tras restaurar la ficha de App Store Connect, We Pipa 1.0.0 (2) se subió correctamente y Apple inició su procesamiento; ver [TestFlight](ios-testflight.md). No hay un destino de simulador instalado disponible para ejecutar las pruebas en esta máquina.

## Requisitos
- macOS con **Xcode 26 o posterior**. Desde el 28 de abril de 2026 App Store Connect solo acepta apps compiladas con Xcode 26 y el SDK de iOS 26 ([Apple: Upcoming Requirements](https://developer.apple.com/news/upcoming-requirements/)). El objetivo de despliegue sigue en **iOS 17.0** (configurable en `Config/Base.xcconfig`, `IPHONEOS_DEPLOYMENT_TARGET`).
- Una cuenta de **Apple Developer Program** (de pago) para push, Associated Domains, App Groups, TestFlight y App Store.
- [XcodeGen](https://github.com/yonaskolb/XcodeGen): `brew install xcodegen`.

## 1. Generar el proyecto
```bash
cd ios
# Opcional: cp Config/Local.xcconfig.example Config/Local.xcconfig
xcodegen generate
open WePipa.xcodeproj
```
`project.yml` es la fuente de verdad (el `.xcodeproj` no se versiona). Los valores de publicación de We Pipa ya están en `Config/Base.xcconfig`: equipo `ANHWVXY62D`, Bundle ID `one.pipa.we`, dominio `we.pipa.one` y servidor `https://we.pipa.one`. No contienen claves privadas. `Config/Local.xcconfig` es opcional y permite reemplazarlos para otra instancia sin modificar Git:
```
DEVELOPMENT_TEAM = ABCDE12345            # Team ID (developer.apple.com → Membership)
BUNDLE_ID_BASE = com.suempresa.transfer
ASSOCIATED_DOMAIN = transfer.suempresa.com
DEFAULT_SERVER_URL = https:/$()/transfer.suempresa.com
```
## 2. Entornos
| Esquema | Configuración | Bundle ID | APNs | Uso |
|---|---|---|---|---|
| `WePipa-Development` | Development | `<base>.dev` | sandbox | Simulador y dispositivo desde Xcode; permite `http://` en red local |
| `WePipa-Staging` | Staging | `<base>.staging` | producción | TestFlight interno / pruebas con testers |
| `WePipa-Production` | Production | `<base>` | producción | App Store |

Cada entorno tiene su propio App Group (`group.<bundle>`) y llavero, por lo que pueden convivir instalados. Versión pública: `MARKETING_VERSION`; build: `CURRENT_PROJECT_VERSION` (**debe aumentar en cada subida**).

## 3. Capacidades (Signing & Capabilities)
XcodeGen ya declara los entitlements; con firma automática, Xcode crea los identificadores. Verifique en cada target:
- **WePipa:** Push Notifications, Background Modes (*Remote notifications*), App Groups, Keychain Sharing, Associated Domains (`applinks:<dominio>`).
- **ShareExtension** y **Widgets:** App Groups y Keychain Sharing con los mismos identificadores.
- Live Activities no requiere capacidad; está activado con `NSSupportsLiveActivities` en el Info.plist.

Pasos manuales en [developer.apple.com](https://developer.apple.com/account) si no usa firma automática:
1. *Identifiers → App IDs*: cree `<bundle>`, `<bundle>.share`, `<bundle>.widgets` con las capacidades anteriores.
2. *Identifiers → App Groups*: `group.<bundle>`; asócielo a los tres App IDs.
3. *Keys*: cree una **clave APNs** (`.p8`), anote *Key ID* y *Team ID*; **descárguela una sola vez** y guárdela fuera de Git (el servidor la monta desde `secrets/`; ver `docs/integrations.md`).
4. *Profiles*: Development (con sus dispositivos) y Distribution (App Store) para los tres identificadores.
Nunca suba `.p8`, `.p12`, `.cer` ni `.mobileprovision` a Git (están en `.gitignore`).

## 4. Servidor: Universal Links
En `.env` del servidor: `APPLE_TEAM_ID=<Team ID>` e `IOS_BUNDLE_IDS=<bundle>,<bundle>.staging,<bundle>.dev`. El servidor publica `https://<dominio>/.well-known/apple-app-site-association` (sin redirecciones, `application/json`). Compruebe:
```bash
curl -sI https://transfer.suempresa.com/.well-known/apple-app-site-association
```
Los Universal Links solo funcionan para el dominio de `ASSOCIATED_DOMAIN` (se fija al compilar). Para otros servidores, la página web ofrece el botón **«Abrir en la app»** (esquema `transferapp://`), y el panel de administración muestra el **QR de configuración** de la instancia.

## 5. Ejecutar y probar
- Simulador: elija `WePipa-Development` y un iPhone/iPad. Push y Share Extension desde Fotos requieren dispositivo real para su prueba completa.
- Pruebas unitarias y de UI: `xcodebuild test -scheme WePipa-Development -destination 'platform=iOS Simulator,name=iPhone 16'` (y otro destino iPad).
- Plan de pruebas manuales (las que exige la especificación y que **no** pueden automatizarse del todo) en `docs/ios-test-plan.md`.

## Qué se verificó
| Verificación | Resultado |
|---|---|
| Sintaxis de **todos** los archivos Swift (`swiftc -parse`, Swift 6.0 en Linux) | OK |
| Typecheck de la lógica sin UI (modelos, cliente HTTP, sesión/refresh, planificador de fragmentos, deep links, perfiles) | OK |
| **23 pruebas XCTest ejecutadas en Linux** sobre esa lógica (decodificación, errores, rotación de refresh token, una sola renovación concurrente, reanudación, deep links, formatos) | 23/23 |
| Claves de localización es/en: todas las usadas existen y ambos idiomas coinciden (`scripts/check_localization.py`) | OK (264) |
| Plists, entitlements, privacy manifests y `project.yml` bien formados | OK |
| Compilación Production con SwiftUI/UIKit/ActivityKit/WidgetKit y enlazado (app y extensiones) | **OK**, iOS arm64 con Xcode 27.2, sin firma |
| Firma, archivo y exportación de distribución | **OK**, versión 1.0.0 (2), nombre **We Pipa**, `one.pipa.we`, 5 de diciembre de 2026 |
| Subida a TestFlight | **OK**, build 1.0.0 (2) enviado; Apple confirmó inicio del procesamiento |
| Ejecución en simulador/dispositivo (carga en segundo plano, Share Extension, Widgets, Live Activities, APNs, Face ID, Universal Links) | **NO verificado** |
| Targets de pruebas unitarias y UI | **Compilación Development correcta** con `build-for-testing`; no ejecutadas por falta de simulador/dispositivo |

Los esquemas Staging y Production ejecutan sus pruebas con Development para habilitar `@testable import`; sus acciones Archive conservan Staging y Production respectivamente. Queda una advertencia de concurrencia en `Pickers.swift` al enumerar archivos desde un contexto async (Swift 5); no impide la compilación actual.

## Diseño: puntos que conviene conocer
- **Cargas en segundo plano:** `URLSession` background con `uploadTask(fromFile:)`; cada fragmento (8 MB en datos móviles, 32 MB en Wi-Fi, siempre ≤ lo que declare el servidor) es una tarea. Como el servidor exige offsets secuenciales, el siguiente fragmento se programa al terminar el anterior (iOS relanza la app en segundo plano para entregar el evento). **No** se usa BGTaskScheduler.
- **Cierre forzado:** iOS cancela las tareas. Al volver a abrir, `reconcile()` consulta al servidor (`GET /transfers/{id}`) y continúa desde los bytes confirmados.
- **Share Extension:** solo *prepara* el envío (copia archivos al App Group sin cargarlos en RAM, guarda un manifiesto y la contraseña en el llavero compartido) y avisa con una notificación; la app principal hace la carga larga. Es una limitación deliberada de las extensiones (memoria ≈120 MB, tiempo limitado).
- **Live Activities:** se actualizan localmente (máx. cada 2 s). La carga no depende de ellas. No se usan push de Live Activity.
- **Widgets:** leen un resumen mínimo del App Group (sin tokens ni red). Los títulos se marcan `privacySensitive`.
- **Documentos sin SwiftData:** el estado de las cargas se guarda en JSON atómico en el App Group (compartible con extensiones y fácil de reconciliar), alternativa permitida por la especificación.
- **Descargar varios archivos** descarga cada archivo por separado (iOS no tiene descompresión ZIP nativa y el ZIP del servidor no es reanudable). Cada archivo cuenta como una descarga para `max_downloads`.
