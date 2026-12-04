"""Eventos de dominio. El backend/worker solo insertan filas; el notification-worker las reparte."""
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from ..models import Event, Transfer

ADMIN_EVENTS = {"storage.level", "storage.unavailable", "worker.failure", "server.error"}
# categoría de preferencia de cada evento
CATEGORY = {
    "transfer.created": "complete", "transfer.failed": "error", "transfer.downloaded": "downloaded",
    "transfer.expiring": "expiring", "transfer.expired": "expired", "transfer.received": "received",
    "transfer.deleted": "deleted",
    "storage.level": "admin", "storage.unavailable": "admin", "worker.failure": "admin", "server.error": "admin",
}
DEFAULT_PREFS = {"complete": True, "error": True, "downloaded": True, "expiring": True, "expired": True,
                 "received": True, "deleted": False, "admin": True, "email_admin": True, "email_expiring": False}


def prefs_for(user) -> dict:
    return {**DEFAULT_PREFS, **(user.notif_prefs or {})}


def transfer_data(t: Transfer, nfiles: int | None = None) -> dict:
    d = {"title": t.title, "total_bytes": t.total_bytes, "status": t.status,
         "expires_at": t.expires_at.isoformat() if t.expires_at else None, "download_count": t.download_count}
    if nfiles is not None:
        d["file_count"] = nfiles
    return d


def emit(session: AsyncSession, type_: str, *, user_id: uuid.UUID | None = None, transfer: Transfer | None = None,
         data: dict | None = None, nfiles: int | None = None) -> None:
    payload = dict(data or {})
    if transfer is not None:
        payload = {**transfer_data(transfer, nfiles), **payload}
    session.add(Event(type=type_, user_id=user_id, admin=type_ in ADMIN_EVENTS,
                      transfer_id=transfer.id if transfer is not None else None, data=payload))
