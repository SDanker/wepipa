#!/usr/bin/env bash
# Restaura un respaldo de base de datos. DESTRUCTIVO: reemplaza la base actual.
set -euo pipefail
cd "$(dirname "$0")/.."
F="${1:?Uso: restore.sh <archivo.sql.gz>}"
read -r -p "Esto reemplaza TODA la base de datos actual. Escriba RESTAURAR para continuar: " a
[[ "$a" == "RESTAURAR" ]] || { echo "Cancelado"; exit 1; }
docker compose stop backend worker
docker compose exec -T postgres psql -U transfer -d postgres -c "DROP DATABASE transfer WITH (FORCE);" -c "CREATE DATABASE transfer OWNER transfer;"
gunzip -c "$F" | docker compose exec -T postgres psql -U transfer -d transfer -v ON_ERROR_STOP=1
docker compose up -d backend worker
echo "Restaurado. El worker reconcilia el espacio y elimina archivos huérfanos en su próximo ciclo completo."
