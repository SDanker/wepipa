# Transfer — app iOS / iPadOS

SwiftUI, iOS 17+, MVVM con `@Observable`. Lea **[docs/ios-build.md](../docs/ios-build.md)** (compilación y estado de verificación), [docs/ios-testflight.md](../docs/ios-testflight.md) y [docs/ios-app-store.md](../docs/ios-app-store.md).

```
ios/
├── project.yml                  # XcodeGen (genera TransferApp.xcodeproj)
├── Config/                      # xcconfig: Base, Development, Staging, Production (+ Local.xcconfig propio)
├── TransferApp/                 # App/ Core/ (Shared/ = común con extensiones) Models/ Views/ ViewModels/ Services/ Resources/
├── ShareExtension/              # «Enviar con Transfer» desde otras apps (prepara el envío)
├── Widgets/                     # WidgetKit: transferencias, envío rápido, almacenamiento (admin)
├── LiveActivities/              # ActivityKit: atributos (también en la app) + UI de Isla Dinámica / pantalla bloqueada
├── TransferAppTests/            # XCTest (la lógica sin UI también se ejecuta en Linux)
├── TransferAppUITests/          # XCUITest
└── scripts/check_localization.py
```
Ningún secreto del servidor está en el código: la app solo conoce la URL del servidor que el usuario configura.
