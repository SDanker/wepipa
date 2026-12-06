#!/usr/bin/env bash
# Respalda la base de datos. Los archivos transferidos son temporales.
# Con BACKUP_GPG_RECIPIENT (ID o huella de una clave pública GPG) el respaldo se cifra: este equipo solo
# necesita la clave pública y la privada puede guardarse fuera de él.
set -euo pipefail
cd "$(dirname "$0")/.."
DEST="${BACKUP_DIR:-./backups}"
KEEP="${BACKUP_KEEP:-14}"
RECIPIENT="${BACKUP_GPG_RECIPIENT:-$(sed -n 's/^BACKUP_GPG_RECIPIENT=\([^[:space:]#]*\).*/\1/p' .env 2>/dev/null | tail -n 1)}"
if [[ -n "$RECIPIENT" ]] && ! gpg --batch --list-keys -- "$RECIPIENT" > /dev/null 2>&1; then
    echo "No se encontró la clave pública GPG $RECIPIENT" >&2
    exit 1
fi
[[ "$KEEP" =~ ^[1-9][0-9]*$ ]] || { echo "BACKUP_KEEP debe ser un entero positivo" >&2; exit 1; }
umask 077
mkdir -p -- "$DEST"
chmod 700 -- "$DEST"
# El temporal está en el mismo sistema de archivos que el respaldo final.
temp=$(mktemp -- "$DEST/.transfer-db-$(date -u +%Y%m%dT%H%M%SZ-%N)-XXXXXXXX")
trap 'rm -f -- "$temp"' EXIT
if [[ -n "$RECIPIENT" ]]; then
    docker compose exec -T postgres pg_dump -U transfer -d transfer --no-owner | gzip \
        | gpg --batch --yes --trust-model always --encrypt --recipient "$RECIPIENT" --output - > "$temp"
    ext=.sql.gz.gpg
else
    docker compose exec -T postgres pg_dump -U transfer -d transfer --no-owner | gzip > "$temp"
    ext=.sql.gz
fi
name=${temp##*/}
file="$DEST/${name#.}$ext"
mv -- "$temp" "$file"

# Los nombres UTC se ordenan cronológicamente, también para respaldos anteriores y cifrados.
export LC_ALL=C
shopt -s nullglob
backups=("$DEST"/transfer-db-*.sql.gz "$DEST"/transfer-db-*.sql.gz.gpg)
mapfile -t backups < <(((${#backups[@]})) && printf '%s\n' "${backups[@]}" | sort)
for ((i=0; i < ${#backups[@]} - KEEP; i++)); do
    rm -f -- "${backups[i]}"
done
echo "Respaldo: $file"
