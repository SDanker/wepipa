import datetime as dt
import uuid

import redis.asyncio as aioredis
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_session
from .errors import AppError
from .models import ApiKey, AuthSession, User, utcnow
from .security import decode_access_token, sha256_hex, tokens_equal

settings = get_settings()
_redis: aioredis.Redis | None = None


def get_redis() -> aioredis.Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(settings.redis_url, decode_responses=True)
    return _redis


async def rate_limit(key: str, limit: int, window: int) -> None:
    if not settings.rate_limit_enabled:
        return
    r = get_redis()
    k = f"rl:{key}"
    n = await r.incr(k)
    if n == 1:
        await r.expire(k, window)
    if n > limit:
        ttl = await r.ttl(k)
        raise AppError(429, "rate_limited", "Demasiados intentos. Intente más tarde.",
                       headers={"Retry-After": str(max(ttl, 1))})


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def current_user_optional(request: Request, session: AsyncSession = Depends(get_session)) -> User | None:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return None
    bearer = auth[7:].strip()
    if bearer.startswith("tk_"):
        return await _api_key_user(request, session, bearer)
    claims = decode_access_token(bearer)
    if not claims:
        raise AppError(401, "invalid_token", "Token inválido o expirado")
    sess = await session.get(AuthSession, uuid.UUID(claims["sid"]))
    if not sess or sess.revoked_at or sess.expires_at < utcnow():
        raise AppError(401, "session_revoked", "La sesión ya no es válida")
    user = await session.get(User, uuid.UUID(claims["sub"]))
    if not user or not user.is_active:
        raise AppError(401, "invalid_token", "Usuario inactivo")
    request.state.session_id = sess.id
    return user


async def require_user(user: User | None = Depends(current_user_optional)) -> User:
    if user is None:
        raise AppError(401, "unauthorized", "Autenticación requerida", headers={"WWW-Authenticate": "Bearer"})
    return user


async def require_admin(user: User = Depends(require_user)) -> User:
    if user.role != "admin":
        raise AppError(403, "forbidden", "Se requieren permisos de administrador")
    return user


def aware(d: dt.datetime | None) -> dt.datetime | None:
    if d is not None and d.tzinfo is None:
        return d.replace(tzinfo=dt.timezone.utc)
    return d


KEY_SCOPES = {"transfers:read", "transfers:write", "admin:read"}


def _needed_scope(method: str, path: str) -> str | None:
    """Las API keys solo alcanzan transferencias (y lectura admin); nunca auth, cuenta ni gestión de claves."""
    p = path.removeprefix("/api/v1")
    if p.startswith("/transfers") or p.startswith("/uploads"):
        return "transfers:read" if method == "GET" else "transfers:write"
    if p.startswith("/admin/") and method == "GET":
        return "admin:read"
    return None


async def _api_key_user(request: Request, session: AsyncSession, raw: str) -> User:
    bad = AppError(401, "invalid_api_key", "API key inválida o revocada")
    parts = raw.split("_", 2)
    if len(parts) != 3:
        raise bad
    key = (await session.execute(select(ApiKey).where(ApiKey.prefix == parts[1]))).scalar_one_or_none()
    if not key or key.revoked_at or not tokens_equal(sha256_hex(raw), key.key_hash):
        raise bad
    need = _needed_scope(request.method, request.url.path)
    if need is None or need not in key.scopes:
        raise AppError(403, "insufficient_scope", "La API key no tiene permiso para este recurso", {"required": need})
    await rate_limit(f"apikey:{key.id}", key.rate_limit_per_minute, 60)
    user = await session.get(User, key.owner_id)
    if not user or not user.is_active:
        raise bad
    key.last_used_at = utcnow()
    request.state.api_key = key
    request.state.session_id = None
    return user
