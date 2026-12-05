# Operación

## Cloudflare Tunnel / proxies inversos
Apunte el túnel a `http://127.0.0.1:8200`. Restricciones a considerar:
- **Cloudflare (plan gratuito): máximo 100 MB por petición.** Por eso las cargas son fragmentadas; los clientes deben usar fragmentos ≤ 50 MB (el límite del servidor es `CHUNK_MAX_BYTES`, 64 MiB). `GET /api/v1/config` publica `limits.chunk_max_bytes`.
- Timeouts: una descarga/ZIP puede durar horas; en proxies propios use `proxy_read_timeout`/`proxy_send_timeout` altos y `proxy_buffering off`, `proxy_request_buffering off` (ya configurado en `nginx/nginx.conf`).
- Cloudflare puede almacenar en caché; las respuestas de descarga llevan `Cache-Control: private, no-store`.
- IP real: nginx confía en `CF-Connecting-IP` solo si la petición llega desde redes privadas/loopback.
- `/metrics` y `/health/ready` no se enrutan hacia el exterior (404); Prometheus los consulta dentro de la red `internal`.

## Respaldo y restauración
`scripts/backup.sh` vuelca solo PostgreSQL (usuarios, configuración, permisos, personalización) con rotación (`BACKUP_KEEP`, 14 por defecto). Los archivos transferidos no se respaldan.

`scripts/restore.sh <archivo>` importa el respaldo en una base temporal. PostgreSQL necesita espacio para ambas bases durante la operación. Tras validar la importación, el script intercambia los nombres en una transacción y vuelve a iniciar los servicios que estaban activos. Si falla el arranque, conserva la base anterior con el nombre `transfer_previous_…` que muestra en pantalla. El worker reconcilia después los contadores y elimina huérfanos. No use snapshots del volumen de archivos: conservarían archivos vencidos.

## Worker
Pasada cada `CLEANUP_INTERVAL_SECONDS` (60 s): vence transferencias, abandona cargas incompletas (`INCOMPLETE_UPLOAD_TTL_HOURS`), borra físicamente con reintentos, elimina directorios huérfanos con nombre UUID (nunca otros archivos) y, cada hora, reconcilia contadores, detecta archivos faltantes y purga metadatos antiguos (`RECORD_RETENTION_DAYS`). Un bloqueo asesor de PostgreSQL impide pasadas simultáneas. Ejecución manual: `POST /api/v1/admin/cleanup/run`.

## Credenciales
`.env` (modo 600) contiene los secretos y está en `.gitignore`. Rote `SECRET_KEY` invalida todas las sesiones y tokens de descarga.

## SMTP
Variables: `SMTP_HOST`, `SMTP_PORT` (587), `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_STARTTLS`. Los correos (verificación, recuperación, aviso al destinatario, aviso de descarga) se encolan en `email_outbox` y el worker los envía con reintentos exponenciales (8 intentos); el cuerpo se borra tras el envío. Con `SMTP_HOST` vacío permanecen en cola. Para pruebas locales puede usar MailHog/Mailpit.

## Web
El refresh token de la web viaja solo en una cookie `httpOnly; SameSite=Strict; path=/api/v1/auth` (`Secure` cuando `PUBLIC_BASE_URL` es https). Use https en producción (Cloudflare Tunnel lo proporciona).
