#!/usr/bin/env bash
# Instala/actualiza la plataforma. Genera .env con secretos aleatorios si no existe.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -f .env ]]; then
  cp .env.example .env
  rnd() { python3 -c "import secrets;print(secrets.token_urlsafe($1))"; }
  ADMIN_PW=$(rnd 18)
  sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$(rnd 24)|; s|^SECRET_KEY=.*|SECRET_KEY=$(rnd 48)|; s|^ADMIN_PASSWORD=.*|ADMIN_PASSWORD=$ADMIN_PW|" .env
  sed -i "s|^APP_UID=.*|APP_UID=$(id -u)|; s|^APP_GID=.*|APP_GID=$(id -g)|" .env
  chmod 600 .env
  echo "Creado .env. Revise ADMIN_EMAIL, PUBLIC_BASE_URL y STORAGE_HOST_PATH."
  echo "Contraseña inicial del administrador: $ADMIN_PW   (cámbiela tras el primer acceso)"
fi
set -a; source .env; set +a
if [[ ! -f "$STORAGE_HOST_PATH/.transfer-storage-marker" && "${REQUIRE_STORAGE_MARKER:-true}" == "true" ]]; then
  echo "ERROR: $STORAGE_HOST_PATH no está preparado (falta .transfer-storage-marker)."
  echo "Ejecute scripts/setup-storage.sh, o cree el directorio y el marcador manualmente."
  exit 1
fi
docker compose up -d --build
docker compose ps
