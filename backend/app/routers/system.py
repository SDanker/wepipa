import json
import time

from fastapi import APIRouter, Depends, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .. import metrics, storage
from ..config import API_VERSION, SERVER_VERSION, get_settings
from ..db import get_session
from ..deps import get_redis
from ..errors import AppError
from ..models import Transfer
from ..services import cleanup, runtime

settings = get_settings()
router = APIRouter()


@router.get("/health/live", tags=["system"])
async def live():
    return {"status": "ok"}


@router.get("/health/ready", tags=["system"])
async def ready(session: AsyncSession = Depends(get_session)):
    checks = {}
    try:
        await session.execute(text("SELECT 1"))
        checks["postgres"] = True
    except Exception:  # noqa: BLE001
        checks["postgres"] = False
    try:
        checks["redis"] = bool(await get_redis().ping())
    except Exception:  # noqa: BLE001
        checks["redis"] = False
    try:
        storage.check_available()
        checks["storage"] = True
    except storage.StorageUnavailable:
        checks["storage"] = False
    if not all(checks.values()):
        raise AppError(503, "not_ready", "Servicio no disponible", checks)
    return {"status": "ready", "checks": checks}


@router.get("/api/v1/config", tags=["system"])
async def public_config(session: AsyncSession = Depends(get_session)):
    """Configuración pública: la usan la web y la app iOS al conectarse a una instancia."""
    rt = await runtime.load(session)
    try:
        storage.check_available()
        accepting = (await runtime.snapshot(session, rt))["level"] != "full"
    except storage.StorageUnavailable:
        accepting = False
    return {
        "name": rt.branding["name"], "branding": rt.branding, "server_version": SERVER_VERSION,
        "api_version": API_VERSION, "min_app_version": rt.min_app_version, "timezone": settings.app_timezone,
        "limits": {"max_file_bytes": rt.max_file_bytes, "max_transfer_bytes": rt.max_transfer_bytes,
                   "chunk_max_bytes": settings.chunk_max_bytes, "max_files_per_transfer": settings.max_files_per_transfer},
        "expiration": {"allowed_seconds": rt.allowed_expirations, "default_seconds": rt.default_expiration_seconds,
                       "max_days": settings.max_expiration_days},
        "features": {"guest_uploads": rt.allow_guest_uploads, "registration": rt.registration_mode == "open",
                     "password_protection": True, "max_downloads": True, "resumable_uploads": True},
        "accepting_uploads": accepting,
    }


@router.get("/metrics", include_in_schema=False)
async def prometheus(session: AsyncSession = Depends(get_session)):
    """Expuesto solo en la red interna (nginx no enruta /metrics hacia el exterior)."""
    rt = await runtime.load(session)
    snap = await runtime.snapshot(session, rt)
    metrics.STORAGE_MAX.set(snap["max_bytes"])
    metrics.STORAGE_USED.set(snap["used_bytes"])
    metrics.STORAGE_RESERVED.set(snap["reserved_bytes"])
    metrics.STORAGE_FS_FREE.set(snap["fs_free_bytes"])
    try:
        storage.check_available()
        metrics.STORAGE_AVAILABLE.set(1)
    except storage.StorageUnavailable:
        metrics.STORAGE_AVAILABLE.set(0)
    for status, n in (await session.execute(select(Transfer.status, func.count()).group_by(Transfer.status))).all():
        metrics.TRANSFERS_BY_STATUS.labels(status).set(n)
    metrics.PENDING_PURGE.set((await session.execute(
        select(func.count()).select_from(Transfer).where(
            Transfer.status.in_(cleanup.TERMINAL), Transfer.physical_deleted_at.is_(None)))).scalar_one())
    from ..models import Delivery  # noqa: PLC0415
    for ch, stt, n in (await session.execute(select(Delivery.channel, Delivery.status, func.count()).group_by(Delivery.channel, Delivery.status))).all():
        metrics.DELIVERIES.labels(ch, stt).set(n)
    nlast = await get_redis().hget("notifier:status", "last_run_ts")
    metrics.NOTIFIER_OK.set(1 if nlast and time.time() - float(nlast) < 60 else 0)
    last = await get_redis().hget("worker:status", "last_run_ts")
    if last:
        metrics.WORKER_LAST_RUN.set(float(last))
        metrics.WORKER_OK.set(1 if time.time() - float(last) < settings.cleanup_interval_seconds * 3 + 30 else 0)
    else:
        metrics.WORKER_OK.set(0)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@router.get("/.well-known/apple-app-site-association", include_in_schema=False)
async def aasa():
    """Universal Links: la app abre /d/<token> directamente. Debe servirse sin redirecciones y como JSON."""
    ids = [f"{settings.apple_team_id}.{b.strip()}" for b in settings.ios_bundle_ids.split(",") if b.strip()] \
        if settings.apple_team_id else []
    body = {"applinks": {"details": [{"appIDs": ids, "components": [{"/": "/d/*", "comment": "Transfer download links"}]}]}}
    return Response(json.dumps(body), media_type="application/json", headers={"Cache-Control": "public, max-age=3600"})
