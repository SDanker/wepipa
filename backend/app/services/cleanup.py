"""Limpieza, eliminación física, reconciliación. Usado por el worker y por /admin/cleanup/run."""
import asyncio
import datetime as dt
import logging
import time
import uuid

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import storage
from ..config import get_settings
from ..db import SessionLocal, engine
from ..models import Transfer, TransferFile, utcnow
from . import events, runtime

log = logging.getLogger("cleanup")
settings = get_settings()
LOCK_KEY = 727001
TERMINAL = ("expired", "deleted", "cancelled", "abandoned", "blocked")


async def purge_transfer(session: AsyncSession, t: Transfer) -> bool:
    """Elimina físicamente y ajusta la contabilidad de forma idempotente.
    El llamador debe tener la fila bloqueada (FOR UPDATE) y hacer commit."""
    if t.physical_deleted_at is not None:
        return True
    # Borrado criptográfico: sin la clave, lo que quede en el disco (o en sectores no sobrescritos) es ilegible,
    # aunque la eliminación física falle ahora y se reintente después.
    await session.execute(update(TransferFile).where(TransferFile.transfer_id == t.id).values(enc_key=None))
    try:
        storage.check_available()  # un disco desmontado NO debe contarse como "eliminado"
        freed = await asyncio.to_thread(storage.purge_dir, t.id)
    except Exception as exc:  # noqa: BLE001
        t.delete_attempts += 1
        t.last_delete_error = f"{type(exc).__name__}: {exc}"[:500]
        log.error("purge failed transfer=%s attempts=%s err=%s", t.id, t.delete_attempts, t.last_delete_error)
        return False
    t.physical_deleted_at = utcnow()
    t.last_delete_error = None
    col = "used_bytes" if t.completed_at else "reserved_bytes"
    await session.execute(
        text(f"UPDATE storage_state SET {col} = GREATEST({col} - :n, 0) WHERE id = 1"), {"n": t.total_bytes}
    )
    await runtime.bump_stat(session, bytes_freed=t.total_bytes if t.completed_at else freed)
    await runtime.audit(session, "system", "transfer.purged", str(t.id),
                        {"status": t.status, "bytes": t.total_bytes, "freed_on_disk": freed})
    return True


async def _expire_and_abandon(session: AsyncSession) -> tuple[int, int]:
    now = utcnow()
    r1 = await session.execute(
        update(Transfer)
        .where(Transfer.status == "active", Transfer.expires_at <= now)
        .values(status="expired", ended_at=now)
        .returning(Transfer)
    )
    expired_rows = r1.scalars().all()
    expired = len(expired_rows)
    for t in expired_rows:
        if t.owner_id:
            events.emit(session, "transfer.expired", user_id=t.owner_id, transfer=t)
    cutoff = now - dt.timedelta(hours=settings.incomplete_upload_ttl_hours)
    r2 = await session.execute(
        update(Transfer)
        .where(Transfer.status == "uploading", Transfer.last_activity_at < cutoff)
        .values(status="abandoned", ended_at=now)
        .returning(Transfer)
    )
    ab_rows = r2.scalars().all()
    abandoned = len(ab_rows)
    for t in ab_rows:
        if t.owner_id:
            events.emit(session, "transfer.failed", user_id=t.owner_id, transfer=t, data={"reason": "abandoned"})
    if expired:
        await runtime.bump_stat(session, transfers_expired=expired)
    await session.commit()
    return expired, abandoned


async def _purge_pending(limit: int = 200) -> tuple[int, int]:
    ok = failed = 0
    async with SessionLocal() as s:
        ids = (
            await s.execute(
                select(Transfer.id)
                .where(Transfer.status.in_(TERMINAL), Transfer.physical_deleted_at.is_(None))
                .order_by(Transfer.ended_at)
                .limit(limit)
            )
        ).scalars().all()
    for tid in ids:
        async with SessionLocal() as s:
            t = (
                await s.execute(
                    select(Transfer).where(Transfer.id == tid).with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if t is None or t.physical_deleted_at is not None or t.status not in TERMINAL:
                continue
            if await purge_transfer(s, t):
                ok += 1
            else:
                failed += 1
            await s.commit()
    return ok, failed


def _scan_orphans_sync(grace_s: int) -> tuple[list[uuid.UUID], int]:
    """Directorios con nombre UUID bajo objects/. Todo lo demás se considera ajeno y NO se toca."""
    found: list[uuid.UUID] = []
    foreign = 0
    now = time.time()
    for p in storage.objects_root().iterdir():
        try:
            u = uuid.UUID(p.name)
        except ValueError:
            foreign += 1
            continue
        if p.is_dir() and now - p.stat().st_mtime > grace_s:
            found.append(u)
    return found, foreign


async def _orphans() -> dict:
    cands, foreign = await asyncio.to_thread(_scan_orphans_sync, settings.orphan_grace_minutes * 60)
    removed = 0
    if cands:
        async with SessionLocal() as s:
            rows = (
                await s.execute(select(Transfer.id, Transfer.physical_deleted_at).where(Transfer.id.in_(cands)))
            ).all()
            known = {r[0]: r[1] for r in rows}
            for u in cands:
                if u not in known or known[u] is not None:
                    await asyncio.to_thread(storage.purge_dir, u)
                    removed += 1
                    await runtime.audit(s, "system", "storage.orphan_removed", str(u))
            await s.commit()
    return {"orphans_removed": removed, "foreign_entries_ignored": foreign}


def _missing_files_sync(paths: list[tuple[uuid.UUID, uuid.UUID, uuid.UUID]]) -> list[uuid.UUID]:
    return [fid for _, tid, fid in paths if not storage.file_path(tid, fid).is_file()]


async def reconcile() -> dict:
    """Recalcula used/reserved desde la base de datos y detecta archivos ausentes en disco."""
    async with SessionLocal() as s:
        await s.execute(text("SELECT 1 FROM storage_state WHERE id = 1 FOR UPDATE"))  # bloquea nuevas reservas
        row = (
            await s.execute(
                text(
                    "SELECT "
                    "COALESCE(SUM(total_bytes) FILTER (WHERE completed_at IS NOT NULL),0), "
                    "COALESCE(SUM(total_bytes) FILTER (WHERE completed_at IS NULL),0) "
                    "FROM transfers WHERE physical_deleted_at IS NULL"
                )
            )
        ).one()
        used, reserved = int(row[0]), int(row[1])
        old = (await s.execute(text("SELECT used_bytes, reserved_bytes FROM storage_state WHERE id=1"))).one()
        drift = (used - old[0], reserved - old[1])
        if drift != (0, 0):
            await s.execute(
                text("UPDATE storage_state SET used_bytes=:u, reserved_bytes=:r WHERE id=1"), {"u": used, "r": reserved}
            )
            await runtime.audit(s, "system", "storage.reconcile_drift", None,
                                {"used_delta": drift[0], "reserved_delta": drift[1]})
        await s.commit()

    missing_marked = 0
    try:
        storage.check_available()
    except storage.StorageUnavailable:
        return {"drift": drift, "missing_files": None, "note": "storage unavailable"}
    async with SessionLocal() as s:
        rows = (
            await s.execute(
                select(TransferFile.transfer_id, TransferFile.id)
                .join(Transfer, Transfer.id == TransferFile.transfer_id)
                .where(Transfer.status == "active", Transfer.physical_deleted_at.is_(None),
                       TransferFile.status == "complete", TransferFile.size > 0)
                .limit(5000)
            )
        ).all()
        missing = await asyncio.to_thread(_missing_files_sync, [(None, r[0], r[1]) for r in rows])
        if missing:
            await s.execute(update(TransferFile).where(TransferFile.id.in_(missing)).values(status="missing"))
            await runtime.audit(s, "system", "storage.files_missing", None, {"count": len(missing)})
            missing_marked = len(missing)
        await s.commit()
    return {"drift": drift, "missing_files": missing_marked}


async def _retention() -> int:
    from ..models import AuditLog  # noqa: PLC0415

    cutoff = utcnow() - dt.timedelta(days=settings.record_retention_days)
    async with SessionLocal() as s:
        r = await s.execute(
            text("DELETE FROM transfers WHERE physical_deleted_at IS NOT NULL AND ended_at < :c"), {"c": cutoff}
        )
        await s.execute(text("DELETE FROM audit_log WHERE ts < :c"), {"c": cutoff})
        await s.commit()
        return r.rowcount or 0


async def _update_level() -> str:
    async with SessionLocal() as s:
        rt = await runtime.load(s)
        snap = await runtime.snapshot(s, rt)
        prev = (await s.execute(text("SELECT last_level FROM storage_state WHERE id=1"))).scalar_one()
        if prev != snap["level"]:
            await s.execute(text("UPDATE storage_state SET last_level=:l WHERE id=1"), {"l": snap["level"]})
            if snap["level"] != "ok" and runtime.LEVELS_ORDER.index(snap["level"]) > runtime.LEVELS_ORDER.index(prev):
                events.emit(s, "storage.level", data={"level": snap["level"], "usage_percent": round(snap["usage_ratio"] * 100, 1)})
            await runtime.audit(s, "system", "storage.level_changed", None,
                                {"from": prev, "to": snap["level"], "ratio": snap["usage_ratio"]})
        await s.commit()
        return snap["level"]


async def run_cleanup(full: bool = False) -> dict:
    """Una pasada completa. Segura frente a ejecuciones concurrentes (advisory lock)."""
    async with engine.connect() as lockconn:
        got = (await lockconn.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": LOCK_KEY})).scalar()
        if not got:
            return {"skipped": "another cleanup is running"}
        try:
            summary: dict = {}
            async with SessionLocal() as s:
                summary["expired"], summary["abandoned"] = await _expire_and_abandon(s)
            summary["purged"], summary["purge_failed"] = await _purge_pending()
            try:
                storage.check_available()
                summary.update(await _orphans())
            except storage.StorageUnavailable as exc:
                summary["storage_unavailable"] = str(exc)
                from ..deps import get_redis  # noqa: PLC0415
                if await get_redis().set("alert:storage", "1", nx=True, ex=3600):
                    async with SessionLocal() as s:
                        events.emit(s, "storage.unavailable", data={"reason": str(exc)})
                        await s.commit()
            if full:
                summary["reconcile"] = await reconcile()
                summary["records_deleted"] = await _retention()
            summary["level"] = await _update_level()
            return summary
        finally:
            await lockconn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": LOCK_KEY})
            await lockconn.commit()
