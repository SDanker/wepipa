import datetime as dt
import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_session
from ..deps import client_ip, rate_limit, require_user
from ..errors import AppError
from ..models import AuthSession, Transfer, User, utcnow
from ..security import (create_access_token, hash_password, new_token, sha256_hex, tokens_equal,
                        verify_password)
from ..services import cleanup, runtime

settings = get_settings()
router = APIRouter(prefix="/api/v1", tags=["auth"])


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    device_name: str | None = Field(default=None, max_length=200)
    platform: str | None = Field(default=None, pattern="^(web|ios|api)$")


class RegisterIn(Credentials):
    password: str = Field(min_length=10, max_length=256)
    display_name: str | None = Field(default=None, max_length=200)


class RefreshIn(BaseModel):
    refresh_token: str


def user_out(u: User) -> dict:
    return {"id": str(u.id), "email": u.email, "display_name": u.display_name, "role": u.role,
            "email_verified": u.email_verified, "quota_bytes": u.quota_bytes, "created_at": u.created_at}


async def _issue(session: AsyncSession, user: User, device: str | None, platform: str | None) -> dict:
    secret = new_token(32)
    sess = AuthSession(
        user_id=user.id, refresh_hash=sha256_hex(secret), device_name=device, platform=platform or "api",
        expires_at=utcnow() + dt.timedelta(days=settings.refresh_token_days),
    )
    session.add(sess)
    await session.flush()
    return {
        "access_token": create_access_token(user.id, sess.id),
        "refresh_token": f"{sess.id}.{secret}",
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "session_id": str(sess.id),
        "user": user_out(user),
    }


@router.post("/auth/register", status_code=201)
async def register(body: RegisterIn, request: Request, session: AsyncSession = Depends(get_session)):
    await rate_limit(f"register:{client_ip(request)}", 10, 3600)
    rt = await runtime.load(session)
    if rt.registration_mode != "open":
        raise AppError(403, "registration_closed", "El registro de usuarios está deshabilitado")
    email = body.email.lower()
    if (await session.execute(select(User.id).where(User.email == email))).first():
        raise AppError(409, "email_in_use", "El correo ya está registrado")
    user = User(email=email, display_name=body.display_name, password_hash=await hash_password(body.password))
    session.add(user)
    await session.flush()
    out = await _issue(session, user, body.device_name, body.platform)
    await session.commit()
    return out


@router.post("/auth/login")
async def login(body: Credentials, request: Request, session: AsyncSession = Depends(get_session)):
    email = body.email.lower()
    await rate_limit(f"login-ip:{client_ip(request)}", 30, 600)
    await rate_limit(f"login-email:{email}", 10, 900)
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    ok = await verify_password(user.password_hash if user else None, body.password)
    if not ok or not user or not user.is_active:
        raise AppError(401, "invalid_credentials", "Correo o contraseña incorrectos")
    out = await _issue(session, user, body.device_name, body.platform)
    await session.commit()
    return out


@router.post("/auth/refresh")
async def refresh(body: RefreshIn, request: Request, session: AsyncSession = Depends(get_session)):
    await rate_limit(f"refresh:{client_ip(request)}", 60, 600)
    bad = AppError(401, "invalid_refresh_token", "Refresh token inválido")
    try:
        sid_s, secret = body.refresh_token.split(".", 1)
        sid = uuid.UUID(sid_s)
    except ValueError:
        raise bad from None
    sess = (
        await session.execute(select(AuthSession).where(AuthSession.id == sid).with_for_update())
    ).scalar_one_or_none()
    if not sess or sess.revoked_at or sess.expires_at < utcnow():
        raise bad
    h = sha256_hex(secret)
    if sess.prev_refresh_hash and tokens_equal(h, sess.prev_refresh_hash):
        # Reutilización de un refresh token ya rotado: posible robo. Se revoca la sesión.
        sess.revoked_at = utcnow()
        await session.commit()
        raise AppError(401, "refresh_token_reused", "Sesión revocada por seguridad")
    if not tokens_equal(h, sess.refresh_hash):
        raise bad
    user = await session.get(User, sess.user_id)
    if not user or not user.is_active:
        raise bad
    new_secret = new_token(32)
    sess.prev_refresh_hash, sess.refresh_hash = sess.refresh_hash, sha256_hex(new_secret)
    sess.last_used_at = utcnow()
    sess.expires_at = utcnow() + dt.timedelta(days=settings.refresh_token_days)
    await session.commit()
    return {
        "access_token": create_access_token(user.id, sess.id),
        "refresh_token": f"{sess.id}.{new_secret}",
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "session_id": str(sess.id),
    }


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    await session.execute(
        update(AuthSession).where(AuthSession.id == request.state.session_id).values(revoked_at=utcnow())
    )
    await session.commit()


@router.get("/auth/sessions")
async def list_sessions(request: Request, user: User = Depends(require_user),
                        session: AsyncSession = Depends(get_session)):
    rows = (
        await session.execute(
            select(AuthSession).where(AuthSession.user_id == user.id, AuthSession.revoked_at.is_(None),
                                      AuthSession.expires_at > utcnow()).order_by(AuthSession.last_used_at.desc())
        )
    ).scalars().all()
    return [
        {"id": str(s.id), "device_name": s.device_name, "platform": s.platform, "created_at": s.created_at,
         "last_used_at": s.last_used_at, "current": s.id == request.state.session_id}
        for s in rows
    ]


@router.delete("/auth/sessions/{session_id}", status_code=204)
async def revoke_session(session_id: uuid.UUID, user: User = Depends(require_user),
                         session: AsyncSession = Depends(get_session)):
    res = await session.execute(
        update(AuthSession).where(AuthSession.id == session_id, AuthSession.user_id == user.id)
        .values(revoked_at=utcnow())
    )
    if res.rowcount == 0:
        raise AppError(404, "not_found", "Sesión no encontrada")
    await session.commit()


@router.get("/me")
async def me(user: User = Depends(require_user)):
    return user_out(user)


class DeleteAccountIn(BaseModel):
    password: str


@router.post("/me/delete", status_code=204)
async def delete_account(body: DeleteAccountIn, user: User = Depends(require_user),
                         session: AsyncSession = Depends(get_session)):
    """Eliminación de cuenta (requisito de la App Store). Elimina transferencias, sesiones y el usuario."""
    if not await verify_password(user.password_hash, body.password):
        raise AppError(403, "invalid_credentials", "Contraseña incorrecta")
    if user.role == "admin":
        n = (await session.execute(select(User.id).where(User.role == "admin", User.is_active.is_(True)))).all()
        if len(n) <= 1:
            raise AppError(409, "last_admin", "No se puede eliminar al único administrador")
    now = utcnow()
    await session.execute(
        update(Transfer).where(Transfer.owner_id == user.id, Transfer.status.in_(("uploading", "active")))
        .values(status="deleted", ended_at=now)
    )
    await runtime.audit(session, str(user.id), "user.deleted", str(user.id))
    await session.flush()
    await session.delete(await session.get(User, user.id))  # transferencias: owner_id -> NULL
    await session.commit()
    await cleanup.run_cleanup()
