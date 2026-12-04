import datetime as dt
import uuid

import redis.asyncio as aioredis
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from .config import get_settings
from .db import get_session
from .errors import AppError
from .models import AuthSession, User, utcnow
from .security import decode_access_token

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
    claims = decode_access_token(auth[7:].strip())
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
