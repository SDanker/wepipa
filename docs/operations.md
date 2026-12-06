# Operación

## Cloudflare Tunnel / proxies inversos
Apunte el túnel a `http://127.0.0.1:8200`. Restricciones a considerar:
- **Cloudflare (plan gratuito): máximo 100 MB por petición.** Por eso las cargas son fragmentadas; los clientes deben usar fragmentos ≤ 50 MB (el límite del servidor es `CHUNK_MAX_BYTES`, 64 MiB). `GET /api/v1/config` publica `limits.chunk_max_bytes`.
- Timeouts: una descarga/ZIP puede durar horas; en proxies propios use `proxy_read_timeout`/`proxy_send_timeout` altos y `proxy_buffering off`, `proxy_request_buffering off` (ya configurado en `nginx/nginx.conf`).
- Cloudflare puede almacenar en caché; las respuestas de descarga llevan `Cache-Control: private, no-store`.
- IP real: nginx confía en `CF-Connecting-IP` solo si la petición llega desde redes privadas/loopback.
- `/metrics` y `/health/ready` no se enrutan hacia el exterior (404); Prometheus los consulta dentro de la red `internal`.

## Respaldo y restauración
`scripts/backup.sh` vuelca solo PostgreSQL (usuarios, configuración, permisos, personalización) con rotación (`BACKUP_KEEP`, 14 por defecto). Los archivos transferidos no se respaldan. Con `BACKUP_GPG_RECIPIENT` (en el entorno o en `.env`) cada respaldo se cifra con esa clave pública GPG (`.sql.gz.gpg`); la clave privada solo hace falta para restaurar y conviene guardarla fuera del servidor. `restore.sh` acepta ambos formatos.

`scripts/restore.sh <archivo>` importa el respaldo en una base temporal. PostgreSQL necesita espacio para ambas bases durante la operación. Tras validar la importación, el script intercambia los nombres en una transacción y vuelve a iniciar los servicios que estaban activos. Si falla el arranque, conserva la base anterior con el nombre `transfer_previous_…` que muestra en pantalla. El worker reconcilia después los contadores y elimina huérfanos. No use snapshots del volumen de archivos: conservarían archivos vencidos.

## Worker
Pasada cada `CLEANUP_INTERVAL_SECONDS` (60 s): vence transferencias, abandona cargas incompletas (`INCOMPLETE_UPLOAD_TTL_HOURS`), borra físicamente con reintentos, elimina directorios huérfanos con nombre UUID (nunca otros archivos) y, cada hora, reconcilia contadores, detecta archivos faltantes y purga metadatos antiguos (`RECORD_RETENTION_DAYS`). Un bloqueo asesor de PostgreSQL impide pasadas simultáneas. Ejecución manual: `POST /api/v1/admin/cleanup/run`.

## Credenciales
`.env` (modo 600) contiene los secretos y está en `.gitignore`. Rotar `SECRET_KEY` invalida todas las sesiones y tokens de descarga y, si no se definió `DATA_ENCRYPTION_KEY`, también la clave de cifrado (ver abajo). Respalde `.env` por separado: los respaldos de la base sin esa clave no permiten recuperar los secretos TOTP ni los archivos activos.

## Cifrado en reposo
- **Archivos** (`ENCRYPT_FILES=true`): cada archivo tiene su propia clave aleatoria, guardada en la base envuelta con una clave maestra derivada (HKDF) de `DATA_ENCRYPTION_KEY` o, si no existe, de `SECRET_KEY`. Durante la carga el `.part` se cifra con ChaCha20 (admite reanudar en cualquier offset); al completar se sella en segmentos de 64 KiB con ChaCha20-Poly1305, que detecta cualquier alteración o truncado. Nunca se escribe texto plano en el disco de transferencias. Se eligió ChaCha20 porque la Raspberry Pi 4 no tiene AES por hardware (≈285 MiB/s por núcleo frente a ≈55 MiB/s de AES-GCM).
- **Borrado criptográfico**: al vencer o eliminar una transferencia se borra su clave antes de borrar el archivo; los sectores que queden en el disco ya no se pueden descifrar.
- **Descargas**: el backend descifra al vuelo (Range y ZIP incluidos), por lo que nginx deja de servir esos archivos con `X-Accel-Redirect`. Los archivos subidos antes del cambio siguen sin cifrar y se sirven como antes hasta que vencen.
- **Base de datos**: el secreto TOTP y el de los webhooks se guardan cifrados (prefijo `enc:v1:`; la migración 0005 cifra los existentes). Los códigos de recuperación se guardan como HMAC con clave del servidor.
- **Claves JWT** separadas de la clave de datos (HKDF). Los tokens de descarga de una transferencia con contraseña caducan al cambiar o quitar esa contraseña.
- Lo que el cifrado en reposo **no** cubre: quien controle el servidor en ejecución (o lea `.env`) puede descifrar. Protege ante el robo o desecho del disco externo, copias del volumen y volcados de la base sin `.env`.

## SMTP
Variables: `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS`. Los correos (verificación, recuperación, aviso al destinatario, aviso de descarga) se encolan en `email_outbox` y el worker los envía con reintentos exponenciales (8 intentos); el cuerpo se borra tras el envío. Con `SMTP_HOST` vacío permanecen en cola. Para pruebas locales puede usar MailHog/Mailpit.

## Web
El refresh token de la web viaja solo en una cookie `httpOnly; SameSite=Strict; path=/api/v1/auth` (`Secure` cuando `PUBLIC_BASE_URL` es https). Use https en producción (Cloudflare Tunnel lo proporciona).
