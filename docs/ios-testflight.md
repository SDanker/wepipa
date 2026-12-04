# Distribución con TestFlight

Requisitos previos: [`docs/ios-build.md`](ios-build.md) (identificadores, App Group, clave APNs) y un servidor accesible por HTTPS.

## 1. Registrar la app en App Store Connect
1. [App Store Connect](https://appstoreconnect.apple.com) → *Apps* → **+** → *Nueva app*. Plataforma iOS, nombre, idioma principal, **Bundle ID** = el de su entorno (`<base>` para producción, `<base>.staging` si quiere una app Beta independiente) y SKU.
2. Complete *Información de la app* → *Privacidad* (ver `docs/ios-app-store.md`).

## 2. Archivar y subir
1. En Xcode seleccione el esquema (`TransferApp-Staging` para pruebas, `TransferApp-Production` para publicar) y destino **Any iOS Device (arm64)**.
2. Suba `CURRENT_PROJECT_VERSION` (cada subida necesita un build mayor que el anterior para la misma `MARKETING_VERSION`).
3. *Product → Archive* → *Distribute App* → **App Store Connect** → *Upload*. Use firma automática gestionada por Xcode.
4. Línea de comandos (CI en macOS):
```bash
xcodegen generate
xcodebuild archive -scheme TransferApp-Production -destination 'generic/platform=iOS' -archivePath build/TransferApp.xcarchive
xcodebuild -exportArchive -archivePath build/TransferApp.xcarchive -exportOptionsPlist ExportOptions.plist -exportPath build/export
xcrun altool --upload-app -f build/export/TransferApp.ipa -t ios --apiKey <KEY_ID> --apiIssuer <ISSUER_ID>   # o Transporter
```
(`ExportOptions.plist` con `method = app-store-connect`, su `teamID` y `signingStyle = automatic`. Use una clave de la API de App Store Connect; no la suba a Git.)

## 3. Probar con TestFlight
- El build aparece en *TestFlight* tras el procesamiento (minutos). Complete *Cumplimiento de exportación*: la app solo usa cifrado estándar del sistema (HTTPS), `ITSAppUsesNonExemptEncryption = NO` ya está en el Info.plist.
- **Probadores internos** (hasta 100, miembros de su equipo): disponibles de inmediato.
- **Probadores externos:** cree un grupo, añada correos o un **enlace público**; el primer build de cada versión pasa por *Revisión de TestFlight* (suele ser rápida). Indique en *Información de prueba* **la URL de su servidor y una cuenta de demostración**: la app no funciona sin un servidor.
- Los builds caducan a los 90 días.
- **Push en TestFlight:** usan el entorno de producción de APNs (los esquemas Staging/Production ya lo configuran); la app envía `environment: production` al servidor.

## 4. Actualizar versiones
Corrija → suba `CURRENT_PROJECT_VERSION` (y `MARKETING_VERSION` si es una versión pública nueva) → archive y suba → asigne el build al grupo de testers. Para forzar actualización en los clientes, el administrador sube **«versión mínima de la app»** en el panel (el servidor rechaza con `426` las cargas de versiones anteriores y la app muestra «Actualización necesaria»).
