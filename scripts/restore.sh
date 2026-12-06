#!/usr/bin/env bash
# Importa y valida el respaldo antes de sustituir la base activa.
set -euo pipefail
cd "$(dirname "$0")/.."
file="${1:?Uso: restore.sh <archivo.sql.gz | archivo.sql.gz.gpg>}"
[[ -f "$file" && -r "$file" ]] || { echo "No se puede leer el respaldo: $file" >&2; exit 1; }
# Respaldos cifrados con BACKUP_GPG_RECIPIENT: se descifran a un temporal privado (requiere la clave privada).
if [[ "$file" == *.gpg ]]; then
    plain=$(mktemp -- "${TMPDIR:-/tmp}/transfer-restore-XXXXXXXX.sql.gz")
    chmod 600 -- "$plain"
    trap 'rm -f -- "$plain"' EXIT
    gpg --batch --quiet --decrypt --output - -- "$file" > "$plain"
    file=$plain
fi
read -r -p "Esto reemplaza la base actual. Escriba RESTAURAR para continuar: " answer
[[ "$answer" == RESTAURAR ]] || { echo "Cancelado"; exit 1; }

# pg_dump escribe esta marca sólo después de completar los objetos y los datos.
if ! gzip -dc -- "$file" | tail -n 8 | grep -Fx -- '-- PostgreSQL database dump complete' > /dev/null; then
    echo "El respaldo está dañado o incompleto" >&2
    exit 1
fi

suffix="$(date -u +%Y%m%d%H%M%S)_$$_$RANDOM"
staging="transfer_restore_$suffix"
previous="transfer_previous_$suffix"
psql=(docker compose exec -T postgres psql -X -U transfer -v ON_ERROR_STOP=1)
services=()
restart=0
cleanup() {
    status=$?
    [[ -n "${plain:-}" ]] && rm -f -- "$plain"
    "${psql[@]}" -d postgres -c "DROP DATABASE IF EXISTS $staging" || status=1
    if ((restart)); then docker compose start "${services[@]}" || status=1; fi
    exit "$status"
}
"${psql[@]}" -d postgres -c "CREATE DATABASE $staging TEMPLATE template0"
trap cleanup EXIT
gzip -dc -- "$file" | "${psql[@]}" -d "$staging" --single-transaction -f - > /dev/null
# Un gzip vacío también se importa sin error. Exigir las tablas de la aplicación.
"${psql[@]}" -d "$staging" -c 'SELECT version_num FROM alembic_version; SELECT id FROM users LIMIT 0; SELECT id FROM transfers LIMIT 0;' > /dev/null

running=$(docker compose ps --services --status running)
while IFS= read -r service; do
    case "$service" in backend|worker|notification-worker|postgres-exporter) services+=("$service");; esac
done <<< "$running"
if ((${#services[@]})); then
    restart=1
    docker compose stop "${services[@]}"
fi
# Ambos cambios de nombre se confirman juntos. Si alguno falla, transfer sigue siendo la original.
"${psql[@]}" -d postgres --single-transaction -f - <<SQL
SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = 'transfer';
ALTER DATABASE transfer RENAME TO $previous;
ALTER DATABASE $staging RENAME TO transfer;
SQL
echo "Base anterior conservada como $previous hasta verificar el arranque."
if ((restart)); then
    docker compose up -d --wait "${services[@]}"
    restart=0
fi
"${psql[@]}" -d postgres -c "DROP DATABASE $previous"
echo "Restaurado."
