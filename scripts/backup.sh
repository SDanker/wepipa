#!/usr/bin/env bash
# Respalda la base de datos. Los archivos transferidos son temporales.
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="${BACKUP_DIR:-./backups}"
KEEP="${BACKUP_KEEP:-14}"
[[ "$KEEP" =~ ^[1-9][0-9]*$ ]] || { echo "BACKUP_KEEP debe ser un entero positivo" >&2; exit 1; }
umask 077
mkdir -p -- "$DEST"
chmod 700 -- "$DEST"
# El temporal está en el mismo sistema de archivos que el respaldo final.
temp=$(mktemp -- "$DEST/.transfer-db-$(date -u +%Y%m%dT%H%M%SZ-%N)-XXXXXXXX")
trap 'rm -f -- "$temp"' EXIT
docker compose exec -T postgres pg_dump -U transfer -d transfer --no-owner | gzip > "$temp"
name=${temp##*/}
file="$DEST/${name#.}.sql.gz"
mv -- "$temp" "$file"

# Los nombres UTC se ordenan cronológicamente, también para respaldos anteriores.
export LC_ALL=C
backups=("$DEST"/transfer-db-*.sql.gz)
for ((i=0; i < ${#backups[@]} - KEEP; i++)); do
    rm -f -- "${backups[i]}"
done
echo "Respaldo: $file"
