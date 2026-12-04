# Notificaciones e integraciones

## Flujo
El backend y el worker de limpieza **solo insertan eventos** (`events`). El servicio `notification-worker` los reparte cada 5 s a cada canal (`deliveries`) con reintentos exponenciales (8 intentos, hasta 1 h entre intentos). Todo el estado está en PostgreSQL: un reinicio retoma lo pendiente.

| Evento | Destinatario | Cuándo |
|---|---|---|
| `transfer.created` | propietario | al completarse la carga |
| `transfer.received` | usuario cuyo correo es el destinatario | al completarse (queda vinculada a su cuenta: `GET /transfers?role=received`) |
| `transfer.downloaded` | propietario | cada descarga contabilizada |
| `transfer.expiring` | propietario | una vez, a min(24 h, 25 % de la duración) antes de vencer |
| `transfer.expired` / `transfer.deleted` / `transfer.failed` | propietario | vencimiento, borrado por otra persona, carga abandonada o malware |
| `storage.level` | administradores | al **subir** de nivel (70/85/95/100 %) |
| `storage.unavailable`, `worker.failure`, `server.error` | administradores | disco no disponible, worker sin latidos o con ciclo fallido (máx. 1 aviso/hora) |

Canales: push APNs, correo (admin y "próxima a vencer" si se activa), webhooks (todos los eventos que se suscriban), Telegram (solo eventos de administración). Cada usuario puede activar/desactivar categorías (`PUT /notifications/prefs`). `GET /notifications` alimenta la pestaña **Actividad** de la app.

## APNs
1. En Apple Developer cree una clave APNs (`.p8`) y anote *Key ID* y *Team ID*.
2. Copie el `.p8` a `./secrets/` (ignorado por Git) y configure en `.env`:
   `APNS_KEY_PATH=/run/secrets/apns/AuthKey_XXXX.p8`, `APNS_KEY_ID`, `APNS_TEAM_ID`, `APNS_BUNDLE_ID`.
3. `docker compose up -d notification-worker`.
- La app registra su token con `POST /devices {token, environment: sandbox|production, lang}`. Compilaciones de desarrollo usan `sandbox`; TestFlight/App Store, `production`.
- Los tokens se asocian a la sesión: cerrar o revocar la sesión elimina el token. Apple responde 410/`BadDeviceToken`/`Unregistered` → el token se borra.
- El payload solo lleva texto genérico, el tipo y el id de la transferencia: sin nombres de archivo, títulos ni enlaces.

## Webhooks
`POST /admin/webhooks {name, url, events}` devuelve el `secret` **una sola vez**. Cada entrega es un POST JSON con cabeceras `X-Transfer-Event`, `X-Transfer-Delivery` y `X-Transfer-Signature: t=<unix>,v1=<hmac>`, donde `hmac = HMAC_SHA256(secret, "<t>." + cuerpo_crudo)`. Verifique la firma y rechace marcas de tiempo con más de 5 min.

```python
import hmac, hashlib, time
def valid(secret, header, raw_body):
    t, v1 = (p.split("=", 1)[1] for p in header.split(","))
    ok = hmac.compare_digest(v1, hmac.new(secret.encode(), f"{t}.".encode() + raw_body, hashlib.sha256).hexdigest())
    return ok and abs(time.time() - int(t)) < 300
```
Respuestas 2xx = entregado; 408/429/5xx y errores de red se reintentan; otros 4xx fallan sin reintento. **n8n:** use el nodo *Webhook* y verifique la firma en un nodo *Code*. Por defecto se **bloquean destinos en redes privadas** (SSRF); si n8n corre en su red local ponga `WEBHOOK_ALLOW_PRIVATE=true`. No se siguen redirecciones.

## API keys
`POST /api-keys {name, scopes, rate_limit_per_minute}` (clave `tk_<prefijo>_<secreto>`, mostrada una vez; solo se guarda su hash). Scopes: `transfers:read`, `transfers:write`, `admin:read` (solo administradores). Una API key **solo** accede a transferencias/cargas (y lectura admin); nunca a autenticación, cuenta, dispositivos ni gestión de claves. Límite por minuto por clave (429). Se revoca con `DELETE /api-keys/{id}`. Combine con la cabecera `Idempotency-Key` para reintentos seguros.

## Telegram (opcional)
Cree un bot con @BotFather, obtenga el `chat_id` y configure `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID`.

## Antivirus ClamAV (opcional)
`docker compose --profile antivirus up -d clamav` y `CLAMAV_ENABLED=true` (reinicie `backend`). Se escanea al completar cada transferencia; si hay una detección, la transferencia se bloquea, se elimina y se notifica (`422 malware_detected`). **Falla cerrado**: si clamd no responde, no se publica (`503 antivirus_unavailable`). Consume ~1.5 GB de RAM y la imagen `clamav/clamav` no tiene arm64: se usa `clamav-debian`.

## Monitoreo
`docker compose --profile monitoring up -d` levanta Prometheus (interno), node/postgres/redis exporters y Grafana en `127.0.0.1:${GRAFANA_PORT:-3001}` (usuario `admin`, contraseña `GRAFANA_ADMIN_PASSWORD`), con el dashboard *Transfer Platform* ya provisionado. Reglas de alerta en `monitoring/alerts.yml` (visibles en Prometheus; para enrutarlas añada Alertmanager). Consumo total ≈ 200 MB.

## Denuncias de abuso
`POST /d/{token}/report` (público, limitado a 5/h por IP) → panel *Denuncias*: eliminar la transferencia o descartar.
