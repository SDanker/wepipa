import datetime as dt
import hashlib
import hmac
import secrets
import uuid

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from starlette.concurrency import run_in_threadpool

from .config import get_settings

settings = get_settings()
_ph = PasswordHasher()  # Argon2id por defecto
_DUMMY_HASH = _ph.hash("dummy-password-for-timing")


async def hash_password(password: str) -> str:
    return await run_in_threadpool(_ph.hash, password)


async def verify_password(password_hash: str | None, password: str) -> bool:
    """Tiempo aproximadamente constante incluso si no existe el hash."""
    target = password_hash or _DUMMY_HASH
    try:
        ok = await run_in_threadpool(_ph.verify, target, password)
    except (VerificationError, InvalidHashError):
        return False
    return ok and password_hash is not None


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def tokens_equal(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> str:
    exp = _now() + dt.timedelta(minutes=settings.access_token_minutes)
    return jwt.encode(
        {"sub": str(user_id), "sid": str(session_id), "typ": "access", "exp": exp}, settings.secret_key, "HS256"
    )


def decode_access_token(token: str) -> dict | None:
    try:
        claims = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    return claims if claims.get("typ") == "access" else None


def create_download_token(transfer_id: uuid.UUID) -> tuple[str, int]:
    ttl = settings.download_token_minutes * 60
    exp = _now() + dt.timedelta(seconds=ttl)
    return jwt.encode({"tid": str(transfer_id), "typ": "download", "exp": exp}, settings.secret_key, "HS256"), ttl


def download_token_valid(token: str | None, transfer_id: uuid.UUID) -> bool:
    if not token:
        return False
    try:
        claims = jwt.decode(token, settings.secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return False
    return claims.get("typ") == "download" and claims.get("tid") == str(transfer_id)
