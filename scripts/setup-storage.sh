#!/usr/bin/env bash
# Crea un volumen ext4 de tamaño FIJO (cuota física real) dentro del disco existente, sin tocar
# particiones ni datos. El volumen es un archivo sparse montado por loop: el disco anfitrión NO puede
# ser consumido más allá de ese tamaño por la plataforma.
#
# Uso:  sudo ./scripts/setup-storage.sh [--yes]      (sin --yes solo muestra lo que haría)
set -euo pipefail

IMAGE_PATH="${IMAGE_PATH:-/home/floppi2/drive/transfer-storage.img}"
MOUNT_POINT="${STORAGE_HOST_PATH:-/mnt/storage/transfers}"
SIZE="${STORAGE_IMAGE_SIZE:-2000G}"
OWNER_UID="${APP_UID:-1000}"; OWNER_GID="${APP_GID:-1000}"
YES="${1:-}"

echo "Imagen   : $IMAGE_PATH ($SIZE, sparse)"
echo "Montaje  : $MOUNT_POINT"
echo "Propietario: $OWNER_UID:$OWNER_GID"
df -h "$(dirname "$IMAGE_PATH")" | tail -1
if [[ "$YES" != "--yes" ]]; then echo; echo "Simulación. Ejecute con --yes para aplicar."; exit 0; fi
[[ $EUID -eq 0 ]] || { echo "Requiere root (sudo)"; exit 1; }
[[ -e "$IMAGE_PATH" ]] && { echo "ERROR: $IMAGE_PATH ya existe; no se sobrescribe."; exit 1; }

AVAIL=$(df --output=avail -B1 "$(dirname "$IMAGE_PATH")" | tail -1)
NEED=$(numfmt --from=iec "$SIZE")
(( AVAIL > NEED )) || { echo "ERROR: el disco no tiene $SIZE libres"; exit 1; }

truncate -s "$SIZE" "$IMAGE_PATH"
chmod 600 "$IMAGE_PATH"
mkfs.ext4 -q -F -m 0 -L transfer-data "$IMAGE_PATH"       # -m 0: sin reserva de root
mkdir -p "$MOUNT_POINT"
if ! grep -qs "$IMAGE_PATH" /etc/fstab; then
  echo "$IMAGE_PATH $MOUNT_POINT ext4 loop,nofail,noatime,x-systemd.requires-mounts-for=$(dirname "$IMAGE_PATH") 0 2" >> /etc/fstab
fi
mount "$MOUNT_POINT"
chown "$OWNER_UID:$OWNER_GID" "$MOUNT_POINT"
# Marcador DENTRO del volumen: si el montaje falta, la plataforma detecta el disco como no disponible.
sudo -u "#$OWNER_UID" touch "$MOUNT_POINT/.transfer-storage-marker"
df -h "$MOUNT_POINT"
echo "Listo. Capacidad física limitada a $SIZE."
