# Cuota de almacenamiento de 2 TB

El disco `/dev/sda1` (3.6 TB ext4, montado en `/home/floppi2/drive`) es compartido con otros datos. En lugar de modificar particiones o activar *project quotas* (requiere desmontar), se usa un **volumen ext4 de tamaño fijo dentro de un archivo sparse**, montado por loop en `STORAGE_HOST_PATH`.

```bash
sudo ./scripts/setup-storage.sh          # simulación: muestra qué haría
sudo ./scripts/setup-storage.sh --yes    # crea /home/floppi2/drive/transfer-storage.img (2000G sparse), mkfs.ext4, fstab, mount
```

- Garantía física: la plataforma no puede escribir más allá del tamaño del volumen; sus archivos no pueden consumir el resto del disco.
- El script **no sobrescribe** una imagen existente, no toca particiones y comprueba espacio libre antes de crear nada.
- Un sparse file solo ocupa espacio a medida que se escribe; al borrar archivos, ext4 reutiliza bloques pero el `.img` no se encoge. Por eso su tamaño máximo es exactamente el tope que se desea.
- El marcador `.transfer-storage-marker` se crea dentro del volumen: si el montaje falla, el directorio queda vacío, la plataforma lo detecta (`/health/ready`, `storage_available=false`), bloquea cargas y no da por eliminados archivos.

## Capas de límite (se aplica el menor)
1. Tamaño del volumen (físico).
2. `MAX_STORAGE_BYTES` / ajuste en el panel: **nunca** supera la capacidad del sistema de archivos (el servidor lo rechaza con `exceeds_physical_quota`).
3. `MIN_FREE_DISK_BYTES`: reserva libre mínima del sistema de archivos.
4. Cuota por usuario (`quota_bytes`).

## Alertas
`usage_ratio = (used + reserved) / max`: 70 % `warning`, 85 % `high`, 95 % `critical`, 100 % `full` (cargas bloqueadas con HTTP 507). Cada cambio de nivel queda en `audit_log` (`storage.level_changed`); el envío por correo/push llegará con el notification-worker.

## Notas de operación
- Fragmentación del `.img`: es un archivo único en un ext4; su rendimiento es el del disco USB subyacente, con una capa extra mínima.
- Un respaldo del `.img` NO es necesario ni deseable (contiene archivos temporales).
