import datetime as dt

import pyotp
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import crypto
from ..config import get_settings
from ..models import Transfer, User, UserToken, utcnow
from ..security import new_token, sha256_hex
from . import mail, runtime

settings = get_settings()


async def delete_user(session: AsyncSession, user: User, actor_id: str) -> None:
    await session.execute(
        update(Transfer).where(Transfer.owner_id == user.id, Transfer.status.in_(("uploading", "active")))
        .values(status="deleted", ended_at=utcnow())
    )
    await runtime.audit(session, actor_id, "user.deleted", str(user.id))
    await session.delete(user)
    await session.commit()


async def create_user_token(session: AsyncSession, user: User, purpose: str, ttl: dt.timedelta) -> str:
    raw = new_token(32)
    session.add(UserToken(user_id=user.id, purpose=purpose, token_hash=sha256_hex(raw), expires_at=utcnow() + ttl))
    return raw


async def consume_token(session: AsyncSession, raw: str, purpose: str) -> User | None:
    t = (await session.execute(select(UserToken).where(
        UserToken.token_hash == sha256_hex(raw), UserToken.purpose == purpose).with_for_update())).scalar_one_or_none()
    if not t or t.used_at or t.expires_at < utcnow():
        return None
    t.used_at = utcnow()
    return await session.get(User, t.user_id)


async def send_verification(session: AsyncSession, user: User) -> None:
    raw = await create_user_token(session, user, "verify_email", dt.timedelta(days=2))
    mail.enqueue(session, user.email, f"Verifique su correo - {settings.app_name}",
                 f"Para verificar su correo abra este enlace (válido 48 horas):\n\n{settings.public_base_url}/verify?token={raw}\n")


async def send_reset(session: AsyncSession, user: User) -> None:
    raw = await create_user_token(session, user, "reset_password", dt.timedelta(hours=1))
    mail.enqueue(session, user.email, f"Restablecer contraseña - {settings.app_name}",
                 f"Para restablecer su contraseña abra este enlace (válido 1 hora). Si no lo solicitó, ignore este mensaje.\n\n"
                 f"{settings.public_base_url}/reset?token={raw}\n")


def totp_ok(user: User, code: str) -> bool:
    """Valida el código TOTP y evita reutilizar el mismo intervalo (replay)."""
    if not user.totp_secret:
        return False
    totp = pyotp.TOTP(crypto.unseal(user.totp_secret, "totp"))
    code = code.strip().replace(" ", "")
    now = dt.datetime.now(dt.timezone.utc)
    for w in (0, -1, 1):
        step = int(now.timestamp() // 30) + w
        if totp.at(step * 30) == code and (user.totp_last_step is None or step > user.totp_last_step):
            user.totp_last_step = step
            return True
    return False


def _recovery_hash(code: str) -> str:
    return crypto.keyed_hash(code.strip(), "recovery-code")


def new_recovery_codes() -> tuple[list[str], list[str]]:
    codes = [new_token(6) for _ in range(8)]
    return codes, [_recovery_hash(c) for c in codes]


def recovery_code_ok(user: User, code: str, consume: bool = True) -> bool:
    """Acepta el HMAC actual y el SHA-256 sin clave de los códigos emitidos antes del cambio."""
    stored = user.recovery_hashes or []
    for h in (_recovery_hash(code), sha256_hex(code.strip())):
        if h in stored:
            if consume:
                user.recovery_hashes = [x for x in stored if x != h]
            return True
    return False
