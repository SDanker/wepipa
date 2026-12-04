# Transfer Platform

Plataforma autohospedada de transferencia temporal de archivos (estilo WeTransfer/SwissTransfer): web, API, worker de limpieza y app iOS nativa, todo sobre la misma API, base de datos y almacenamiento.

## Estado del proyecto

| Componente | Estado |
|---|---|
| API FastAPI (auth, transferencias, cargas reanudables, descargas Range/ZIP, admin, métricas) | **Implementado y probado** (52 pruebas automatizadas + prueba de humo en Docker) |
| Cuota de almacenamiento (reservas atómicas, niveles 70/85/95/100 %, disco desmontado, reconciliación) | **Implementado y probado** |
| Worker de limpieza (vencidos, abandonados, huérfanos, reintentos, reconciliación) | **Implementado y probado** |
| Docker Compose (postgres, redis, backend, worker, nginx) | **Implementado y desplegado** en `127.0.0.1:8200` |
| Cuota física de 2 TB (volumen ext4 loop) | Script listo; **pendiente de ejecutar con sudo** (ver `docs/storage-quota.md`) |
| Frontend web Next.js (carga fragmentada reanudable, carpetas, QR, descarga, historial, cuenta) y panel admin (dashboard, usuarios, transferencias, configuración, marca, auditoría) | **Implementado**; probado en navegador real (Chromium/Playwright) y typecheck TS limpio |
| 2FA TOTP + códigos de recuperación, verificación de correo, recuperación de contraseña, cola SMTP con reintentos | **Implementado y probado** (34 pruebas). SMTP se configura por variables de entorno (`SMTP_*`); sin SMTP los correos quedan en cola |
| Notification-worker (eventos → push/correo/webhooks firmados/Telegram), preferencias, API keys con scopes y límites, denuncias de abuso | **Implementado y probado** (52 pruebas). APNs probado contra un servidor simulado: **no verificado contra Apple** (requiere su clave `.p8`) |
| Prometheus/Grafana + exporters (perfil `monitoring`), ClamAV (perfil `antivirus`) | **Implementado y verificado en vivo** (targets arriba, dashboard provisionado, EICAR bloqueado) |
| App iOS (SwiftUI), Share Extension, Widgets, Live Activities, Universal Links, push, cargas/descargas en segundo plano, admin móvil | **Código completo, NO compilado** (no hay macOS/Xcode aquí). Verificado: sintaxis de todos los archivos, typecheck y **23 pruebas XCTest ejecutadas en Linux** de la lógica sin UI, localización es/en. Ver `docs/ios-build.md` |
| Manuales iOS: compilación, TestFlight, App Store, política de privacidad, plan de pruebas | **Escritos** (`docs/ios-*.md`, `docs/privacy-policy.md`) |

## Instalación

```bash
sudo ./scripts/setup-storage.sh          # simulación; añada --yes para crear el volumen de 2 TB
./scripts/install.sh                     # genera .env con secretos y ejecuta docker compose up -d --build
```

API y documentación interactiva: `http://127.0.0.1:8200/api/v1/docs`. Para publicarla use Cloudflare Tunnel apuntando a `http://127.0.0.1:8200` (ver `docs/operations.md`).

## Pruebas

```bash
python3 -m venv .venv && .venv/bin/pip install -r backend/requirements-dev.txt
docker run -d --name transfer-test-pg -p 127.0.0.1:55433:5432 -e POSTGRES_USER=transfer -e POSTGRES_PASSWORD=transfer -e POSTGRES_DB=transfer --tmpfs /var/lib/postgresql/data postgres:16-alpine
docker run -d --name transfer-test-redis -p 127.0.0.1:56380:6379 redis:7-alpine
(cd backend && DATABASE_URL=postgresql+asyncpg://transfer:transfer@127.0.0.1:55433/transfer SECRET_KEY=$(openssl rand -hex 32) ../.venv/bin/alembic upgrade head)
(cd backend && ../.venv/bin/python -m pytest)
```
Las pruebas usan una cuota de 100 KB y un directorio temporal: nunca llenan el disco real.

Documentación: `ios/README.md`, `docs/ios-build.md`, `docs/integrations.md`, `docs/architecture.md`, `docs/storage-quota.md`, `docs/operations.md`.
