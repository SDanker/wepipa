# Plan de pruebas de la app iOS (manual + automatizado)

Automatizado: `TransferAppTests` (XCTest) y `TransferAppUITests` (XCUITest). Todo lo demás requiere dispositivo(s) físicos; marque cada fila al ejecutarla.

| # | Prueba | Cómo | Esperado |
|---|---|---|---|
| 1 | Inicio de sesión (con/sin 2FA) | Servidor → credenciales | Entra; con 2FA pide código; con código de recuperación entra una vez |
| 2 | Configurar servidor por QR | Panel admin → Configuración → QR; escanear | Valida y muestra nombre/versión/HTTPS |
| 3 | Servidor incompatible / HTTP | Apuntar a un servidor `http://` (Production) | Rechaza (HTTPS requerido) |
| 4 | Fotos, documentos, carpeta, cámara | Enviar → cada origen | Aparecen con tamaño; vista previa; se pueden quitar |
| 5 | Carga múltiple | 5 archivos, uno de >1 GB | Progreso, velocidad y ETA; el servidor muestra la transferencia activa |
| 6 | Carga en segundo plano | Iniciar carga grande y salir de la app (Home) | Continúa; notificación al terminar |
| 7 | Pérdida de conexión | Modo avión 30 s durante la carga | Pasa a «Esperando red»; reanuda sola |
| 8 | Wi-Fi ↔ datos móviles | Ajustes: datos móviles desactivados; cambiar de red | Pausa en celular; reanuda al volver Wi-Fi; aviso si >100 MB en celular |
| 9 | Cierre forzado | Deslizar la app fuera durante la carga; reabrir | Reconcilia y continúa desde el offset del servidor |
| 10 | Reinicio del dispositivo | Reiniciar durante la carga; abrir la app | Igual que 9 |
| 11 | Share Extension | Fotos/Archivos/Safari/Mail → Compartir → Transfer | Prepara; notificación; la app toma el envío y lo sube |
| 12 | Universal Link | Abrir `https://<dominio>/d/<token>` desde Notas/Mensajes | Abre la app en la transferencia; sin app → abre la web |
| 13 | Descargas | Recibir; descargar 1 y todos; contraseña | Progreso; reanuda tras cortar red; Quick Look, Compartir, Exportar a Archivos, Guardar en Fotos |
| 14 | Push | Con clave APNs real: completar/descargar/vencer | Llega, sin nombres ni enlaces en el texto; tocar abre la transferencia |
| 15 | Preferencias push | Desactivar «Descargas» | No llegan push de ese tipo |
| 16 | Face ID / Touch ID | Activar bloqueo; segundo plano >30 s | Pide biometría; sin ella no se ve el contenido |
| 17 | Widgets | Añadir los 3 | Datos coherentes; administrador ve almacenamiento; no-admin ve «Solo administradores» |
| 18 | Live Activity | Carga en curso, pantalla bloqueada | Isla dinámica y pantalla bloqueada con progreso; la carga sigue si se descarta |
| 19 | Sincronización | Crear en la web; borrar desde otro dispositivo | Aparece/desaparece al refrescar (tirar para actualizar) |
| 20 | Vencimiento externo | Vencer/eliminar una transferencia desde la web | La app lo refleja; carga en curso falla con «ya no existe» |
| 21 | Cambio de servidor | Dos perfiles | Sesiones, descargas y datos separados |
| 22 | Servidor caído | Detener `backend` | Mensajes de red; la carga reintenta con espera; sin cierres inesperados |
| 23 | iPhone y iPad; orientación; multitarea | Split View, rotación | Interfaz adaptada (NavigationSplitView en Transferencias) |
| 24 | Accesibilidad | VoiceOver, Dynamic Type XXL, Modo oscuro | Todo etiquetado y legible |
| 25 | Eliminar cuenta | Perfil → Eliminar mi cuenta | Cuenta y transferencias eliminadas; vuelve a configuración |
