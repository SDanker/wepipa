"""Acceso al disco. Los nombres en disco se derivan solo de UUID: nunca de datos del usuario."""
import os
import shutil
import uuid
from pathlib import Path

from .config import get_settings
from .errors import AppError

settings = get_settings()
MARKER = ".transfer-storage-marker"
OBJECTS = "objects"


class StorageUnavailable(Exception):
    pass


def root() -> Path:
    return Path(settings.storage_container_path)


def objects_root() -> Path:
    return root() / OBJECTS


def check_available() -> None:
    """Falla si el disco no está montado/escribible. El marcador lo crea scripts/setup-storage.sh
    DENTRO del volumen montado, de modo que un punto de montaje vacío se detecta."""
    r = root()
    if not r.is_dir():
        raise StorageUnavailable("storage root missing")
    if settings.require_storage_marker and not (r / MARKER).is_file():
        raise StorageUnavailable("storage marker missing (disk not mounted?)")
    if not os.access(r, os.W_OK):
        raise StorageUnavailable("storage not writable")
    objects_root().mkdir(exist_ok=True)


def require_available() -> None:
    try:
        check_available()
    except StorageUnavailable as exc:
        raise AppError(503, "storage_unavailable", "El almacenamiento no está disponible", str(exc)) from exc


def fs_stats() -> tuple[int, int]:
    """(total, libre) del sistema de archivos que contiene el almacenamiento."""
    st = os.statvfs(root())
    return st.f_blocks * st.f_frsize, st.f_bavail * st.f_frsize


def transfer_dir(tid: uuid.UUID) -> Path:
    return objects_root() / str(tid)


def file_path(tid: uuid.UUID, fid: uuid.UUID, part: bool = False) -> Path:
    return transfer_dir(tid) / f"{fid}.{'part' if part else 'bin'}"


def open_for_download(tid: uuid.UUID, fid: uuid.UUID):
    p = file_path(tid, fid)
    if p.is_symlink() or transfer_dir(tid).is_symlink():
        raise FileNotFoundError("symlink rejected")
    return open(p, "rb")


def purge_dir(tid: uuid.UUID) -> int:
    """Elimina el directorio de una transferencia. Devuelve bytes liberados. Idempotente."""
    d = transfer_dir(tid)
    if d.is_symlink():  # nunca seguir enlaces: se elimina solo el enlace
        d.unlink()
        return 0
    if not d.exists():
        return 0
    freed = 0
    for p in d.rglob("*"):
        try:
            if p.is_file() and not p.is_symlink():
                freed += p.stat().st_size
        except OSError:
            pass
    shutil.rmtree(d)
    return freed
