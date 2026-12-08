# Distribución con TestFlight

Requisitos previos: [`docs/ios-build.md`](ios-build.md) (identificadores, App Group, clave APNs) y un servidor accesible por HTTPS.

## Configuración de esta instancia

La configuración local usa el equipo `ANHWVXY62D`, el servidor `https://we.pipa.one` y el Bundle ID `one.pipa.we`. El 5 de diciembre de 2026 Xcode obtuvo los perfiles de firma de la app y ambas extensiones, creó el archivo y exportó el IPA para App Store Connect correctamente. La exportación tiene `get-task-allow = false` y APNs de producción. Tras restaurar la ficha previamente eliminada, la subida de We Pipa 1.0.0 (2) terminó correctamente el 5 de diciembre de 2026 a las 22:24 (America/Santiago). Xcode confirmó `Upload succeeded` y `Uploaded package is processing`. Falta comprobar el resultado del procesamiento en TestFlight y asignar el build a un grupo de probadores. Los identificadores derivados son `one.pipa.we.share`, `one.pipa.we.widgets` y el App Group `group.one.pipa.we`.

Para el registro de App Store Connect: plataforma iOS, idioma español, nombre propuesto **We Pipa** (sujeto a disponibilidad), Bundle ID `one.pipa.we`, SKU `we-pipa-ios`.

Artefactos locales (ignorados por Git): `ios/build/WePipa-2.xcarchive` y `ios/build/export-2/WePipa.ipa`, versión 1.0.0 (2). Comando utilizado para subir el archivo desde `ios/` (no repetir el build 2 ya enviado):
```bash
xcodebuild -exportArchive -archivePath build/WePipa-2.xcarchive \
  -exportOptionsPlist build/UploadOptions.plist -exportPath build/upload-2 \
  -allowProvisioningUpdates
```
`UploadOptions.plist` se preparó localmente con destino `upload`, firma automática y el equipo indicado. No volver a subir el build 2 si Apple ya lo aceptó; para builds posteriores use el script con un número nuevo.

En el despliegue del backend, configure estas variables sin reemplazar el resto del archivo de entorno:
```dotenv
APPLE_TEAM_ID=ANHWVXY62D
IOS_BUNDLE_IDS=one.pipa.we,one.pipa.we.staging,one.pipa.we.dev
APNS_TEAM_ID=ANHWVXY62D
APNS_BUNDLE_ID=one.pipa.we
```
APNs también necesita `APNS_KEY_ID` y `APNS_KEY_PATH` con una clave de Apple montada en el servidor; no guardar esa clave en Git. Reinicie/recree el servicio backend después de actualizar el entorno. El 5 de diciembre de 2026 la API pública respondió HTTP 200, pero `/.well-known/apple-app-site-association` devolvió `appIDs: []`: la asociación del servidor está pendiente. Después del despliegue, ese documento debe incluir `ANHWVXY62D.one.pipa.we`.

## Versión 1.0.1 para App Store (6 de diciembre de 2026)

Se configuró `MARKETING_VERSION = 1.0.1` y `CURRENT_PROJECT_VERSION = 4`. El archivado Production firmado terminó correctamente y se verificó la versión 1.0.1 (4) en la app, ShareExtension y Widgets, con servidor HTTPS y APNs de producción.

La subida a App Store Connect terminó correctamente el 6 de diciembre de 2026 a las 13:57 (America/Santiago). Xcode confirmó `Upload succeeded` y `Uploaded package is processing`. Archivo local: `ios/build/WePipa-1.0.1-4.xcarchive`; opciones de subida: `ios/build/UploadOptions-4.plist`. No volver a subir el build 4; para cambios posteriores use un número superior.

Falta comprobar el procesamiento de Apple, crear o seleccionar la versión de App Store **1.0.1**, asociar el build **4**, completar la ficha (capturas, privacidad, soporte y cuenta de demostración) y enviar a revisión. Esta subida no envía automáticamente la app a revisión ni la publica.

## Comprobación del build 5 para App Store (7 de diciembre de 2026)

Se comprobó el archivo local `ios/build/WePipa-1.0.1-5.xcarchive`: la app, ShareExtension y Widgets tienen versión 1.0.1 (5) y contienen `PrivacyInfo.xcprivacy`. La app fue compilada con el SDK `iphoneos27.2`. Hay 7 capturas por idioma y dispositivo (28 en total) en `ios/app-store/1.0.1/screenshots`.

Se intentó subir el archivo existente usando `UploadOptions-5.plist`, sin volver a compilar. La exportación falló con `exportArchive Failed to Use Accounts`: Xcode requiere acceso a App Store Connect para el equipo `ANHWVXY62D` y pide comprobar la cuenta en Accounts. No se confirmó la subida ni el procesamiento del build 5, ni se envió la versión a revisión. Restablecer el acceso en Xcode → Settings → Accounts y comprobar primero si el build 5 ya aparece en App Store Connect antes de repetir la subida.

Pendiente de confirmar en App Store Connect: asociar el build 5 a la versión 1.0.1, guardar ficha y capturas, completar privacidad y precio/disponibilidad, aportar cuenta de demostración sin 2FA y enviar a revisión. `compliance-status.json` contiene una comprobación anterior del cuestionario de edades, pero esta sesión no verificó el estado remoto. Las peticiones de esta sesión a soporte, privacidad, configuración y asociación de dominio devolvieron HTTP 403; no se pudo confirmar su disponibilidad pública ni resolver el pendiente de Universal Links.

## 1. Registrar la app en App Store Connect
1. [App Store Connect](https://appstoreconnect.apple.com) → *Apps* → **+** → *Nueva app*. Plataforma iOS, nombre, idioma principal, **Bundle ID** = el de su entorno (`<base>` para producción, `<base>.staging` si quiere una app Beta independiente) y SKU.
2. Complete *Información de la app* → *Privacidad* (ver `docs/ios-app-store.md`).

## 2. Archivar y subir
1. En Xcode seleccione el esquema (`WePipa-Staging` para pruebas, `WePipa-Production` para publicar) y destino **Any iOS Device (arm64)**.
2. Suba `CURRENT_PROJECT_VERSION` (cada subida necesita un build mayor que el anterior para la misma `MARKETING_VERSION`).
3. *Product → Archive* → *Distribute App* → **App Store Connect** → *Upload*. Use firma automática gestionada por Xcode.
4. Flujo reproducible desde la raíz del repositorio, con XcodeGen instalado y la cuenta de Apple Developer añadida en Xcode:
```bash
python3 ios/scripts/testflight.py --check
python3 ios/scripts/testflight.py --build-number 5
# Archiva y sube directamente; use un número superior al último enviado:
python3 ios/scripts/testflight.py --build-number 5 --upload
```
El script genera el proyecto, valida la configuración Production, archiva con firma automática y genera `ios/build/ExportOptions.plist`. Sin `--upload` exporta un IPA local; con esa opción lo sube a App Store Connect. No distribuye a grupos de testers automáticamente. Puede indicar la ruta de XcodeGen mediante la variable `XCODEGEN`.

El repo ya incluye el Team ID, Bundle ID y dominio de We Pipa en `ios/Config/Base.xcconfig`, con versión 1.0.1 y build 4. Para otra instancia, reemplace esos valores mediante `ios/Config/Local.xcconfig`. Escriba la URL como `https:/$()/su-dominio`: un `https://` literal se corta por las reglas de comentarios de xcconfig. El script rechaza identificadores de ejemplo, equipo vacío, URL sin HTTPS y APNs de desarrollo. El número de build se aplica a la app y ambas extensiones. La cuenta necesita acceso a certificados y perfiles, y la app debe existir en App Store Connect antes de subirla.

## 3. Probar con TestFlight
- El build aparece en *TestFlight* tras el procesamiento (minutos). Complete *Cumplimiento de exportación*: la app solo usa cifrado estándar del sistema (HTTPS), `ITSAppUsesNonExemptEncryption = NO` ya está en el Info.plist.
- **Probadores internos** (hasta 100, miembros de su equipo): disponibles de inmediato.
- **Probadores externos:** cree un grupo, añada correos o un **enlace público**; el primer build de cada versión pasa por *Revisión de TestFlight* (suele ser rápida). Indique en *Información de prueba* **la URL de su servidor y una cuenta de demostración**: la app no funciona sin un servidor.
- Los builds caducan a los 90 días.
- **Push en TestFlight:** usan el entorno de producción de APNs (los esquemas Staging/Production ya lo configuran); la app envía `environment: production` al servidor.

## 4. Actualizar versiones
Corrija → suba `CURRENT_PROJECT_VERSION` (y `MARKETING_VERSION` si es una versión pública nueva) → archive y suba → asigne el build al grupo de testers. Para forzar actualización en los clientes, el administrador sube **«versión mínima de la app»** en el panel (el servidor rechaza con `426` las cargas de versiones anteriores y la app muestra «Actualización necesaria»).
