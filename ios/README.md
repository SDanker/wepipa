# We Pipa — app iOS / iPadOS

SwiftUI, iOS 17+, MVVM con `@Observable`. Lea **[docs/ios-build.md](../docs/ios-build.md)** (compilación y estado de verificación), [docs/ios-testflight.md](../docs/ios-testflight.md) y [docs/ios-app-store.md](../docs/ios-app-store.md).

```
ios/
├── project.yml                  # XcodeGen (genera WePipa.xcodeproj)
├── Config/                      # xcconfig: Base, Development, Staging, Production (+ Local.xcconfig propio)
├── WePipa/                 # App/ Core/ (Shared/ = común con extensiones) Models/ Views/ ViewModels/ Services/ Resources/
├── ShareExtension/              # «Enviar con We Pipa» desde otras apps (prepara el envío)
├── Widgets/                     # WidgetKit: transferencias, envío rápido, almacenamiento (admin)
├── LiveActivities/              # ActivityKit: atributos (también en la app) + UI de Isla Dinámica / pantalla bloqueada
├── WePipaTests/            # XCTest (la lógica sin UI también se ejecuta en Linux)
├── WePipaUITests/          # XCUITest
└── scripts/check_localization.py
```
Ningún secreto del servidor está en el código: la app solo conoce la URL del servidor que el usuario configura.

## macOS

El target `WePipa` es multiplataforma: iOS/iPadOS y **macOS 14+ nativo** (SwiftUI, no Catalyst). En Xcode elija el destino «My Mac».

- Usa `Resources/Info-macOS.plist` y `Resources/WePipa-macOS.entitlements` (App Sandbox, red saliente, archivos elegidos por el usuario, Fotos, push, App Group y llavero).
- Share Extension, Widgets y Live Activities son solo iOS: no se embeben en la versión Mac.
- Diferencias en Mac: sin cámara ni lector QR (la URL del servidor se escribe o pega), «Exportar» copia a una carpeta elegida, compartir usa el selector nativo y la vista previa el panel de Quick Look.
- Para firmar: registre el App Group y el identificador también para macOS en el portal de desarrolladores (mismo bundle ID que iOS).
