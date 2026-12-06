import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .. import crypto
from ..config import get_settings
from ..db import get_session
from ..deps import KEY_SCOPES, client_ip, get_redis, rate_limit, require_admin, require_user
from ..errors import AppError
from ..models import (AbuseReport, ApiKey, Delivery, Device, Event, Transfer, User, Webhook, utcnow)
from ..security import new_token, sha256_hex
from ..services import events as ev
from ..services import mail, runtime, webhooks
from ..services.push import Apns

settings = get_settings()
router = APIRouter(prefix="/api/v1", tags=["integrations"])


def _no_key(request: Request):
    if getattr(request.state, "api_key", None):
        raise AppError(403, "insufficient_scope", "Este recurso no está disponible con API keys")


# ---------------- dispositivos APNs ----------------

class DeviceIn(BaseModel):
    token: str = Field(pattern=r"^[0-9a-fA-F]{32,200}$")
    environment: str = Field(default="production", pattern="^(sandbox|production)$")
    lang: str = Field(default="es", pattern="^(es|en)$")
    name: str | None = Field(default=None, max_length=200)


@router.post("/devices", status_code=201)
async def register_device(body: DeviceIn, request: Request, user: User = Depends(require_user),
                          session: AsyncSession = Depends(get_session)):
    _no_key(request)
    d = (await session.execute(select(Device).where(Device.token == body.token.lower()))).scalar_one_or_none()
    if d is None:
        d = Device(token=body.token.lower(), user_id=user.id)
        session.add(d)
    d.user_id, d.session_id, d.environment, d.lang, d.name = user.id, request.state.session_id, body.environment, body.lang, body.name
    d.last_seen_at = utcnow()
    await session.commit()
    return {"id": str(d.id), "environment": d.environment}


@router.get("/devices")
async def list_devices(request: Request, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    _no_key(request)
    rows = (await session.execute(select(Device).where(Device.user_id == user.id))).scalars().all()
    return [{"id": str(d.id), "name": d.name, "environment": d.environment, "lang": d.lang, "last_seen_at": d.last_seen_at} for d in rows]


@router.delete("/devices/{did}", status_code=204)
async def delete_device(did: uuid.UUID, request: Request, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    _no_key(request)
    await session.execute(delete(Device).where(Device.id == did, Device.user_id == user.id))
    await session.commit()


# ---------------- preferencias e inbox ----------------

@router.get("/notifications/prefs")
async def get_prefs(request: Request, user: User = Depends(require_user)):
    _no_key(request)
    p = ev.prefs_for(user)
    return {k: v for k, v in p.items() if user.role == "admin" or not k.endswith("admin")}


@router.put("/notifications/prefs")
async def put_prefs(body: dict, request: Request, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    _no_key(request)
    if any(k not in ev.DEFAULT_PREFS or not isinstance(v, bool) for k, v in body.items()):
        raise AppError(422, "invalid_prefs", "Preferencias inválidas", {"allowed": list(ev.DEFAULT_PREFS)})
    u = await session.get(User, user.id)
    u.notif_prefs = {**(u.notif_prefs or {}), **body}
    await session.commit()
    return ev.prefs_for(u)


@router.get("/notifications")
async def inbox(request: Request, limit: int = 50, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    """Actividad reciente (pestaña Actividad de la app): eventos propios y, si es admin, los de administración."""
    _no_key(request)
    cond = Event.user_id == user.id
    if user.role == "admin":
        cond = cond | (Event.admin.is_(True))
    rows = (await session.execute(select(Event).where(cond).order_by(Event.id.desc()).limit(min(limit, 200)))).scalars().all()
    return [{"id": e.id, "type": e.type, "ts": e.ts, "transfer_id": str(e.transfer_id) if e.transfer_id else None, "data": e.data} for e in rows]


# ---------------- API keys ----------------

class KeyIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    scopes: list[str] = Field(min_length=1)
    rate_limit_per_minute: int = Field(default=120, ge=1, le=6000)


@router.post("/api-keys", status_code=201)
async def create_key(body: KeyIn, request: Request, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    _no_key(request)
    if not set(body.scopes) <= KEY_SCOPES or ("admin:read" in body.scopes and user.role != "admin"):
        raise AppError(422, "invalid_scopes", "Scopes inválidos", {"allowed": sorted(KEY_SCOPES)})
    prefix, secret = new_token(6).replace("_", "x")[:8], new_token(32)
    raw = f"tk_{prefix}_{secret}"
    k = ApiKey(owner_id=user.id, name=body.name, prefix=prefix, key_hash=sha256_hex(raw), scopes=body.scopes,
               rate_limit_per_minute=body.rate_limit_per_minute)
    session.add(k)
    await session.commit()
    return {"id": str(k.id), "name": k.name, "scopes": k.scopes, "key": raw}  # se muestra una sola vez


@router.get("/api-keys")
async def list_keys(request: Request, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    _no_key(request)
    rows = (await session.execute(select(ApiKey).where(ApiKey.owner_id == user.id).order_by(ApiKey.created_at.desc()))).scalars().all()
    return [{"id": str(k.id), "name": k.name, "prefix": f"tk_{k.prefix}_…", "scopes": k.scopes, "rate_limit_per_minute": k.rate_limit_per_minute,
             "created_at": k.created_at, "last_used_at": k.last_used_at, "revoked": k.revoked_at is not None} for k in rows]


@router.delete("/api-keys/{kid}", status_code=204)
async def revoke_key(kid: uuid.UUID, request: Request, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    _no_key(request)
    k = await session.get(ApiKey, kid)
    if not k or k.owner_id != user.id:
        raise AppError(404, "not_found", "API key no encontrada")
    k.revoked_at = utcnow()
    await session.commit()


# ---------------- webhooks (admin) ----------------

class WebhookIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: str = Field(max_length=1000)
    events: list[str] = Field(default=["*"], min_length=1)
    active: bool = True


def _wh_out(w: Webhook, secret: str | None = None) -> dict:
    o = {"id": str(w.id), "name": w.name, "url": w.url, "events": w.events, "active": w.active, "created_at": w.created_at}
    if secret:
        o["secret"] = secret
    return o


def _check_events(events: list[str]):
    if not all(e == "*" or e in ev.CATEGORY for e in events):
        raise AppError(422, "invalid_events", "Eventos inválidos", {"allowed": ["*", *ev.CATEGORY]})


@router.post("/admin/webhooks", status_code=201)
async def create_webhook(body: WebhookIn, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    webhooks.check_url(body.url)
    _check_events(body.events)
    secret = new_token(32)
    w = Webhook(name=body.name, url=body.url, events=body.events, active=body.active,
                secret=crypto.seal(secret, "webhook"))
    session.add(w)
    await runtime.audit(session, str(admin.id), "webhook.created", body.name)
    await session.commit()
    return _wh_out(w, secret=secret)  # el secreto se muestra una sola vez


@router.get("/admin/webhooks")
async def list_webhooks(admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    return [_wh_out(w) for w in (await session.execute(select(Webhook).order_by(Webhook.created_at))).scalars()]


@router.patch("/admin/webhooks/{wid}")
async def patch_webhook(wid: uuid.UUID, body: dict, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    w = await session.get(Webhook, wid)
    if not w:
        raise AppError(404, "not_found", "Webhook no encontrado")
    if "url" in body:
        webhooks.check_url(body["url"]); w.url = body["url"]
    if "events" in body:
        _check_events(body["events"]); w.events = body["events"]
    if "active" in body:
        w.active = bool(body["active"])
    if "name" in body:
        w.name = str(body["name"])[:100]
    await session.commit()
    return _wh_out(w)


@router.delete("/admin/webhooks/{wid}", status_code=204)
async def delete_webhook(wid: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    await session.execute(delete(Webhook).where(Webhook.id == wid))
    await runtime.audit(session, str(admin.id), "webhook.deleted", str(wid))
    await session.commit()


@router.post("/admin/webhooks/{wid}/test", status_code=202)
async def test_webhook(wid: uuid.UUID, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    """Genera un evento de prueba que el notification-worker entrega con el flujo normal."""
    w = await session.get(Webhook, wid)
    if not w:
        raise AppError(404, "not_found", "Webhook no encontrado")
    e = Event(type="server.error", admin=False, user_id=None, data={"test": True, "message": "webhook test"})
    session.add(e)
    await session.flush()
    session.add(Delivery(event_id=e.id, channel="webhook", target_id=str(w.id)))
    e.processed_at = utcnow()
    await session.commit()
    return {"queued": True}


@router.get("/admin/deliveries")
async def deliveries(status: str | None = None, limit: int = 100, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    q = select(Delivery, Event.type).join(Event, Event.id == Delivery.event_id).order_by(Delivery.id.desc()).limit(min(limit, 500))
    if status:
        q = q.where(Delivery.status == status)
    return [{"id": d.id, "event": t, "channel": d.channel, "status": d.status, "attempts": d.attempts, "last_error": d.last_error,
             "created_at": d.created_at, "sent_at": d.sent_at} for d, t in (await session.execute(q)).all()]


@router.get("/admin/integrations")
async def integration_status(admin: User = Depends(require_admin)):
    from ..notifier import telegram_configured  # noqa: PLC0415
    st = await get_redis().hgetall("notifier:status")
    return {"smtp": mail.smtp_configured(), "apns": Apns().configured, "telegram": telegram_configured(),
            "clamav": settings.clamav_enabled, "webhook_allow_private": settings.webhook_allow_private,
            "notifier": st or None, "event_types": list(ev.CATEGORY)}


class SmtpTest(BaseModel):
    to: str


@router.post("/admin/smtp/test", status_code=202)
async def smtp_test(body: SmtpTest, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    if not mail.smtp_configured():
        raise AppError(409, "smtp_not_configured", "SMTP no está configurado (variables SMTP_*)")
    mail.enqueue(session, body.to, "Prueba de correo", "El envío por SMTP funciona.")
    await session.commit()
    return {"queued": True}


# ---------------- denuncias de abuso ----------------

class ReportIn(BaseModel):
    reason: str = Field(pattern="^(malware|illegal|copyright|spam|other)$")
    details: str | None = Field(default=None, max_length=2000)
    contact: str | None = Field(default=None, max_length=320)


@router.post("/d/{token}/report", status_code=201)
async def report_abuse(token: str, body: ReportIn, request: Request, session: AsyncSession = Depends(get_session)):
    await rate_limit(f"report:{client_ip(request)}", 5, 3600)
    t = (await session.execute(select(Transfer).where(Transfer.public_token == token))).scalar_one_or_none()
    if not t:
        raise AppError(404, "not_found", "Transferencia no encontrada")
    session.add(AbuseReport(transfer_id=t.id, reason=body.reason, details=body.details, contact=body.contact))
    await session.commit()
    return {"received": True}


@router.get("/admin/reports")
async def list_reports(status: str = "open", admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(AbuseReport).where(AbuseReport.status == status).order_by(AbuseReport.id.desc()).limit(200))).scalars().all()
    return [{"id": r.id, "transfer_id": str(r.transfer_id), "reason": r.reason, "details": r.details, "contact": r.contact,
             "created_at": r.created_at} for r in rows]


class ReportAction(BaseModel):
    action: str = Field(pattern="^(delete_transfer|dismiss)$")


@router.post("/admin/reports/{rid}/resolve", status_code=204)
async def resolve_report(rid: int, body: ReportAction, admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    from ..services import cleanup  # noqa: PLC0415
    r = await session.get(AbuseReport, rid)
    if not r:
        raise AppError(404, "not_found", "Denuncia no encontrada")
    if body.action == "delete_transfer":
        t = (await session.execute(select(Transfer).where(Transfer.id == r.transfer_id).with_for_update())).scalar_one_or_none()
        if t and t.status in ("uploading", "active"):
            t.status, t.ended_at = "deleted", utcnow()
            await cleanup.purge_transfer(session, t)
        r.status = "actioned"
    else:
        r.status = "dismissed"
    await runtime.audit(session, str(admin.id), "report.resolved", str(rid), {"action": body.action})
    await session.commit()
