"""Cola de correo (outbox) con reintentos. La procesa el worker; el backend solo encola."""
import datetime as dt
import logging
from email.message import EmailMessage

import aiosmtplib
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import SessionLocal
from ..models import EmailOutbox, utcnow

settings = get_settings()
log = logging.getLogger("mail")
MAX_ATTEMPTS = 8


def smtp_configured() -> bool:
    return bool(settings.smtp_host)


def human_size(n: int) -> str:
    v = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if v < 1024 or unit == "TB":
            return f"{int(v)} B" if unit == "B" else f"{v:.1f} {unit}"
        v /= 1024


def transfer_received_body(who: str, t, files, base_url: str, max_listed: int = 20) -> str:
    """Cuerpo del correo al destinatario: quién envía, archivos con peso, mensaje, enlace y caducidad."""
    lines = [f"{who} le ha enviado {len(files)} archivo(s) ({human_size(t.total_bytes)} en total).", ""]
    if t.title:
        lines += [f"Asunto: {t.title}"]
    if t.message:
        lines += ["Mensaje:", t.message, ""]
    lines += ["Archivos:"]
    lines += [f"  - {f.name} ({human_size(f.size)})" for f in files[:max_listed]]
    if len(files) > max_listed:
        lines += [f"  … y {len(files) - max_listed} más"]
    lines += ["", f"Descargar: {base_url}/d/{t.public_token}"]
    if t.password_hash:
        lines += ["Protegido con contraseña: el remitente se la comunicará por separado."]
    lines += [f"Disponible hasta: {t.expires_at:%Y-%m-%d %H:%M} UTC"]
    return "\n".join(lines) + "\n"


def enqueue(session: AsyncSession, to: str, subject: str, body: str) -> None:
    session.add(EmailOutbox(to_addr=to, subject=subject[:300], body=body))


async def _send(row: EmailOutbox) -> None:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, row.to_addr, row.subject
    msg.set_content(row.body)
    await aiosmtplib.send(
        msg, hostname=settings.smtp_host, port=settings.smtp_port, username=settings.smtp_user,
        password=settings.smtp_password, start_tls=settings.smtp_starttls, timeout=20)


async def process_outbox(limit: int = 20) -> dict:
    if not smtp_configured():
        return {"sent": 0, "failed": 0, "smtp": "not_configured"}
    sent = failed = 0
    async with SessionLocal() as s:
        rows = (await s.execute(
            select(EmailOutbox).where(EmailOutbox.status == "pending", EmailOutbox.next_attempt_at <= utcnow())
            .order_by(EmailOutbox.id).limit(limit).with_for_update(skip_locked=True))).scalars().all()
        for r in rows:
            try:
                await _send(r)
                r.status, r.sent_at, r.last_error, r.body = "sent", utcnow(), None, "[eliminado tras el envío]"
                sent += 1
            except Exception as exc:  # noqa: BLE001
                r.attempts += 1
                r.last_error = f"{type(exc).__name__}: {exc}"[:500]
                if r.attempts >= MAX_ATTEMPTS:
                    r.status = "failed"
                    failed += 1
                r.next_attempt_at = utcnow() + dt.timedelta(minutes=min(2 ** r.attempts, 120))
                log.warning("email %s failed (%s): %s", r.id, r.attempts, r.last_error)
        await s.commit()
    return {"sent": sent, "failed": failed}


async def purge_old(days: int) -> None:
    from sqlalchemy import text
    async with SessionLocal() as s:
        await s.execute(text("DELETE FROM email_outbox WHERE status <> 'pending' AND created_at < now() - make_interval(days => :d)"), {"d": days})
        await s.commit()
