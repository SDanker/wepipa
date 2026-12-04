# Publicación en App Store

## Requisitos vigentes de Apple (consultados el 2026-12-04; **verifique en la fuente antes de enviar**, cambian con frecuencia)
- **SDK:** desde el 28-abr-2026 las apps subidas a App Store Connect deben compilarse con **Xcode 26 y el SDK de iOS 26** o posterior; el objetivo de despliegue de la app (iOS 17) no está afectado. Fuente: [Upcoming Requirements](https://developer.apple.com/news/upcoming-requirements/).
- **Contenido generado por usuarios (Guideline 1.2):** si la plataforma permite cargas públicas/anónimas, la app debe tener: filtrado de contenido objetable, un mecanismo para **denunciar** contenido con respuesta oportuna, la posibilidad de **bloquear** a usuarios abusivos y **datos de contacto** publicados. En octubre de 2026 Apple reforzó 1.2 sobre imágenes íntimas no consentidas (incluidas las generadas con IA). Fuente: [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/).
- **Eliminación de cuenta (5.1.1(v)):** si la app permite crear cuentas, debe permitir eliminarla dentro de la app. *(No pude reconfirmar el texto vigente con la búsqueda; es un requisito establecido desde 2022 — verifíquelo en las guías.)* Esta app lo cumple: **Perfil → Eliminar mi cuenta** (`POST /me/delete`).
- **Privacy Manifest:** incluido (`PrivacyInfo.xcprivacy` en app, extensión y widgets) con los motivos de API requeridos (UserDefaults, marcas de tiempo de archivos, espacio en disco).

## Cómo cumple la plataforma con 1.2 si habilita cargas públicas
| Requisito | Dónde |
|---|---|
| Denuncia de contenido | Página de descarga → «Denunciar contenido» (`POST /d/{token}/report`); cola en panel admin → *Denuncias* |
| Respuesta oportuna | El administrador elimina la transferencia o descarta la denuncia (acción inmediata y auditada) |
| Antivirus | ClamAV opcional (`docs/integrations.md`); falla cerrado |
| Bloquear usuarios abusivos | Admin → *Usuarios* → desactivar (revoca sesiones) |
| Contacto publicado | **Debe agregarlo usted** en la política de privacidad y en App Store Connect (campo *URL de soporte*) |
| Filtrado de contenido | **No hay filtrado automático de imágenes**; si deja `ALLOW_GUEST_UPLOADS=false` (valor por defecto) y registro cerrado, el riesgo UGC es mínimo. Evalúe esto antes de abrir cargas públicas. |

Recomendación para la primera publicación: **cargas anónimas deshabilitadas y registro cerrado o por invitación** (valores por defecto).

## Ficha de la app
1. **Capturas** para iPhone 6.9″ y iPad 13″ (obligatorias para el tamaño más grande), en español e inglés.
2. **URL de política de privacidad** (obligatoria): publique `docs/privacy-policy.md` adaptada y enlácela; la app abre `<servidor>/privacy` desde Perfil (cree esa página en su servidor o cambie el enlace en `ProfileView`).
3. **URL de soporte** y contacto.
4. **Clasificación por edades:** responda el cuestionario (la app no crea contenido por sí misma; si habilita cargas públicas, indique contenido generado por usuarios).
5. **Etiquetas de privacidad (App Privacy):** declare, vinculados a la identidad y solo para *funcionalidad de la app* y sin seguimiento: *correo electrónico*, *ID de usuario*, *ID de dispositivo* (token push), *otro contenido del usuario* y *fotos o videos* (los archivos que el usuario elige enviar). Coincide con `PrivacyInfo.xcprivacy`.
6. **Notas para el revisor (crítico):** la app necesita un servidor propio. Indique: URL de un servidor de demostración activo, **usuario y contraseña de prueba** (sin 2FA), y cómo probar Share Extension, push y widgets. Sin esto la revisión suele rechazarse por no poder iniciar sesión (Guideline 2.1).
7. **Cumplimiento de exportación:** cifrado estándar (HTTPS) → exento.
8. **Apple Sign-In:** no es obligatorio (no se ofrece inicio de sesión con terceros).

## Enviar a revisión
1. Suba el build (`docs/ios-testflight.md`), selecciónelo en la versión, complete lo anterior → *Enviar a revisión*.
2. Elija liberación manual o automática. Tras la aprobación, para actualizar: nueva versión → mismo procedimiento.
3. **Después de publicar:** verifique que el servidor de producción tenga `APPLE_TEAM_ID`/`IOS_BUNDLE_IDS` correctos (Universal Links) y la clave APNs configurada.

## Antes de enviar: verificaciones que no se pudieron hacer aquí
Compilar en Xcode 26, ejecutar `docs/ios-test-plan.md` en iPhone y iPad físicos, probar push real con su clave APNs, probar Universal Links con su dominio, y validar el archivo con *Product → Archive → Validate App*.
