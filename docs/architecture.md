# Arquitectura

```mermaid
flowchart LR
  Web[Navegador] --> CF[Cloudflare Tunnel / proxy]
  iOS[App iOS] --> CF
  CF --> NGX[nginx :8080]
  NGX -->|/api| API[backend FastAPI]
  NGX -.->|X-Accel-Redirect /_files| DISK[(volumen ext4 2 TB)]
  API --> PG[(PostgreSQL)]
  API --> RD[(Redis)]
  API --> DISK
  WK[worker] --> PG
  WK --> RD
  WK --> DISK
  PROM[Prometheus] -.->|/metrics red interna| API
```

## Decisiones y cambios tecnológicos justificados

- **Sin servicio `upload-service` separado (por ahora).** FastAPI recibe los fragmentos en streaming (nunca carga un archivo completo en RAM) y comparte modelo de datos y autorización con el resto de la API. Separarlo en un segundo proceso duplicaría autenticación y acceso a PostgreSQL en una Raspberry Pi con 7.6 GB compartidos. Puede extraerse después sin cambiar el protocolo.
- **Protocolo de carga propio, estilo TUS, en lugar de TUS completo.** `PUT /uploads/{file}` con cabecera `Upload-Offset`, `HEAD` para consultar el offset y verificación SHA-256 al completar. Cada fragmento es una petición independiente con un cuerpo de tamaño conocido, lo que encaja con `URLSession` en segundo plano en iOS (que sube archivos locales por tarea) y con proxies que limitan el tamaño por petición (100 MB en Cloudflare gratuito). Las extensiones TUS (creation-with-upload, concatenation) no aportan aquí.
- **Entrega de descargas por nginx.** El backend autoriza y cuenta la descarga, y responde `X-Accel-Redirect`; nginx sirve con `sendfile` y `Range` nativos, sin pasar los bytes por Python (importante en una Pi). Los ZIP se generan en streaming desde el backend sin crear copias.
- **Contabilidad en PostgreSQL.** `storage_state` guarda `used` y `reserved`. Reservar es un único `UPDATE ... WHERE used + reserved + n <= max`, por lo que cargas simultáneas no pueden superar la cuota. El worker reconcilia periódicamente contra la tabla de transferencias.
- **Nombres en disco = UUID.** El nombre original solo vive en la base de datos y se sanea (sin `..`, rutas absolutas ni caracteres de control); no existe path traversal posible. Se abre con `O_NOFOLLOW` y se rechazan enlaces simbólicos.
- **Estados de transferencia:** `uploading → active → expired | deleted`; `uploading → cancelled | abandoned`. Un enlace deja de funcionar en el mismo instante en que `expires_at` pasa, aunque el worker aún no haya borrado los archivos (la comprobación es por petición). El borrado físico y el ajuste de `used`/`reserved` son idempotentes y se reintentan.
- **Disco desmontado ≠ archivos borrados.** Antes de borrar se comprueba el marcador `.transfer-storage-marker` dentro del volumen; si falta, la eliminación se pospone y se reintenta.
- **Sesiones:** access token JWT de 15 min vinculado a una sesión en BD (revocación inmediata) y refresh token con rotación y detección de reutilización (si un refresh viejo reaparece, se revoca la sesión). Argon2id para contraseñas.

## Límite conocido
`max_downloads` cuenta una descarga cada vez que se pide un archivo desde el byte 0 (o un ZIP). Reanudar con `Range` desde un byte > 0 no vuelve a contar; un cliente malicioso podría obtener un archivo sin su primer byte sin consumir descargas, lo que no produce un archivo utilizable.
