#!/usr/bin/env bash
# Respalda SOLO la base de datos (usuarios, configuración, permisos, personalización).
# Los archivos transferidos NO se respaldan: son temporales por diseño.
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="${BACKUP_DIR:-./backups}"; KEEP="${BACKUP_KEEP:-14}"
mkdir -p "$DEST"; chmod 700 "$DEST"
F="$DEST/transfer-db-$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
docker compose exec -T postgres pg_dump -U transfer -d transfer --no-owner | gzip > "$F"
chmod 600 "$F"
ls -1t "$DEST"/transfer-db-*.sql.gz | tail -n +$((KEEP+1)) | xargs -r rm -f
echo "Respaldo: $F"
