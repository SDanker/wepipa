"""notification-worker: reparte eventos a push (APNs), webhooks, Telegram y correo, con reintentos.
Todo el estado vive en PostgreSQL: tras un reinicio retoma las entregas pendientes."""
import asyncio
import datetime as dt
import logging
import signal
import time

import httpx
from sqlalchemy import delete, select, text

from .config import get_settings
from .db import SessionLocal
from .deps import get_redis
from .main import bootstrap
from .models import Delivery, Device, Event, User, Webhook, utcnow
from .services import events as ev
from .services import mail, push, webhooks

settings = get_settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s notifier %(message)s")
log = logging.getLogger("notifier")
MAX_ATTEMPTS = 8
apns = push.Apns()


def telegram_configured() -> bool:
    return bool(settings.telegram_bot_token and settings.telegram_chat_id)


async def fan_out(limit: int = 100) -> int:
    n = 0
    async with SessionLocal() as s:
        events = (await s.execute(select(Event).where(Event.processed_at.is_(None)).order_by(Event.id)
                                  .limit(limit).with_for_update(skip_locked=True))).scalars().all()
        if not events:
            return 0
        hooks = (await s.execute(select(Webhook).where(Webhook.active.is_(True)))).scalars().all()
        admins = (await s.execute(select(User).where(User.role == "admin", User.is_active.is_(True)))).scalars().all()
        for e in events:
            for h in hooks:
                if "*" in h.events or e.type in h.events:
                    s.add(Delivery(event_id=e.id, channel="webhook", target_id=str(h.id)))
            if e.admin:
                users = admins
                if telegram_configured():
                    s.add(Delivery(event_id=e.id, channel="telegram"))
            else:
                u = await s.get(User, e.user_id) if e.user_id else None
                users = [u] if u and u.is_active else []
            cat = ev.CATEGORY.get(e.type, "admin")
            for u in users:
                prefs = ev.prefs_for(u)
                if not prefs.get(cat, True):
                    continue
                devs = (await s.execute(select(Device).where(Device.user_id == u.id))).scalars().all()
                for d in devs:
                    s.add(Delivery(event_id=e.id, channel="push", target_id=str(d.id)))
                if (e.admin and prefs.get("email_admin")) or (e.type == "transfer.expiring" and prefs.get("email_expiring")):
                    title, body = push.TEXT["es"].get(e.type, ("", ""))
                    mail.enqueue(s, u.email, title, body + (f"\n\n{settings.public_base_url}" if not e.admin else f"\n\n{e.data}"))
            e.processed_at = utcnow()
            n += 1
        await s.commit()
    return n


def _backoff(attempts: int) -> dt.timedelta:
    return dt.timedelta(seconds=min(15 * 2 ** attempts, 3600))


async def send_pending(client: httpx.AsyncClient, limit: int = 50) -> dict:
    out = {"sent": 0, "failed": 0, "retry": 0}
    async with SessionLocal() as s:
        rows = (await s.execute(select(Delivery).where(Delivery.status == "pending", Delivery.next_attempt_at <= utcnow())
                                .order_by(Delivery.id).limit(limit).with_for_update(skip_locked=True))).scalars().all()
        for d in rows:
            event = await s.get(Event, d.event_id)
            result, detail = "fail", "target_missing"
            try:
                if d.channel == "push":
                    dev = await s.get(Device, d.target_id)
                    if dev:
                        user = await s.get(User, dev.user_id)
                        result, detail = await apns.send(dev.token, dev.environment,
                                                         push.build_payload(event.type, dev.lang, str(event.transfer_id) if event.transfer_id else None))
                        if result == "invalid":  # token revocado/inválido: se elimina
                            await s.delete(dev)
                elif d.channel == "webhook":
                    wh = await s.get(Webhook, d.target_id)
                    if wh and wh.active:
                        result, detail = await webhooks.deliver(client, wh, event, d.id)
                elif d.channel == "telegram":
                    lang_text = push.TEXT["es"].get(event.type, ("", ""))
                    r = await client.post(f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage", timeout=15,
                                          json={"chat_id": settings.telegram_chat_id, "text": f"{lang_text[0]}: {lang_text[1]}\n{event.data or ''}"})
                    result, detail = ("ok", "") if r.status_code == 200 else (("retry" if r.status_code >= 429 else "fail"), str(r.status_code))
            except Exception as exc:  # noqa: BLE001  (incluye AppError por URL de webhook no permitida)
                result, detail = "fail", f"{type(exc).__name__}: {getattr(exc, 'message', exc)}"[:300]
            d.attempts += 1
            if result == "ok":
                d.status, d.sent_at, d.last_error = "sent", utcnow(), None
                out["sent"] += 1
            elif result in ("retry",) and d.attempts < MAX_ATTEMPTS:
                d.last_error, d.next_attempt_at = detail, utcnow() + _backoff(d.attempts)
                out["retry"] += 1
            else:
                d.status, d.last_error = "failed", detail
                out["failed"] += 1
                log.warning("delivery %s (%s) failed: %s", d.id, d.channel, detail)
        await s.commit()
    return out


async def housekeeping(redis) -> None:
    async with SessionLocal() as s:
        # Próximas a vencer: un único aviso, a min(24 h, 25 % de la duración) antes del vencimiento
        rows = (await s.execute(text(
            "SELECT id FROM transfers WHERE status='active' AND expiry_notified_at IS NULL AND owner_id IS NOT NULL "
            "AND expires_at <= now() + LEAST(:mx, expiry_seconds / 4) * interval '1 second' LIMIT 200"),
            {"mx": settings.expiring_notice_max_seconds})).all()
        from .models import Transfer
        for (tid,) in rows:
            t = await s.get(Transfer, tid)
            t.expiry_notified_at = utcnow()
            ev.emit(s, "transfer.expiring", user_id=t.owner_id, transfer=t)
        await s.commit()
    # Vigilancia del worker de limpieza (aviso a administradores, como máximo 1 por hora)
    h = await redis.hgetall("worker:status")
    stale = (not h) or time.time() - float(h.get("last_run_ts", 0)) > settings.cleanup_interval_seconds * 3 + 30
    if (stale or h.get("ok") == "0") and await redis.set("alert:worker", "1", nx=True, ex=3600):
        async with SessionLocal() as s:
            ev.emit(s, "worker.failure", data={"reason": h.get("last_error") or ("sin latidos" if stale else "ciclo fallido")})
            await s.commit()


async def retention() -> None:
    cutoff = utcnow() - dt.timedelta(days=settings.record_retention_days)
    async with SessionLocal() as s:
        await s.execute(delete(Event).where(Event.ts < cutoff))  # deliveries caen en cascada
        await s.commit()


async def main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    await bootstrap()
    redis = get_redis()
    last_hk = last_ret = 0.0
    log.info("started (apns=%s telegram=%s smtp=%s)", apns.configured, telegram_configured(), mail.smtp_configured())
    async with httpx.AsyncClient(http2=False) as client:
        apns._client = httpx.AsyncClient(http2=True, timeout=15) if apns.configured else None
        while not stop.is_set():
            now = time.time()
            try:
                fanned = await fan_out()
                sent = await send_pending(client)
                mailed = await mail.process_outbox()
                if now - last_hk > 30:
                    await housekeeping(redis); last_hk = now
                if now - last_ret > 86400:
                    await retention(); last_ret = now
                await redis.hset("notifier:status", mapping={"last_run_ts": now, "ok": 1, "fanned": fanned, "last_error": ""})
                if fanned or sent["sent"] or sent["failed"]:
                    log.info("fanned=%s deliveries=%s mail=%s", fanned, sent, mailed)
            except Exception as exc:  # noqa: BLE001
                log.exception("cycle failed")
                try:
                    await redis.hset("notifier:status", mapping={"last_run_ts": now, "ok": 0, "last_error": f"{type(exc).__name__}: {exc}"[:300]})
                except Exception:  # noqa: BLE001
                    pass
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.notifier_interval_seconds)
            except asyncio.TimeoutError:
                pass
        if apns._client:
            await apns._client.aclose()


if __name__ == "__main__":
    asyncio.run(main())
