import datetime as dt
import uuid

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import get_session
from ..deps import client_ip, rate_limit, require_user
from ..errors import AppError
from ..models import AuthSession, Device, Transfer, User, UserInvitation, utcnow
from .. import crypto
from ..security import (create_access_token, hash_password, new_token, sha256_hex, tokens_equal,
                        verify_password)
import pyotp
from ..services import accounts, cleanup, mail, runtime

settings = get_settings()
router = APIRouter(prefix="/api/v1", tags=["auth"])


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    device_name: str | None = Field(default=None, max_length=200)
    platform: str | None = Field(default=None, pattern="^(web|ios|api)$")
    totp_code: str | None = Field(default=None, max_length=32)


class RegisterIn(Credentials):
    password: str = Field(min_length=10, max_length=256)
    display_name: str | None = Field(default=None, max_length=200)


class AcceptInvitationIn(RegisterIn):
    token: str = Field(max_length=200)


class RefreshIn(BaseModel):
    refresh_token: str | None = None  # la web usa cookie httpOnly en su lugar


COOKIE = "refresh_token"


def _cookie_secure() -> bool:
    return settings.public_base_url.startswith("https://")


def _finish(response: Response, out: dict, platform: str | None) -> dict:
    """Para la web el refresh token viaja solo en cookie httpOnly (inaccesible para JavaScript/XSS)."""
    if platform == "web":
        response.set_cookie(COOKIE, out.pop("refresh_token"), max_age=settings.refresh_token_days * 86400,
                            httponly=True, secure=_cookie_secure(), samesite="strict", path="/api/v1/auth")
    return out


def user_out(u: User) -> dict:
    return {"id": str(u.id), "email": u.email, "display_name": u.display_name, "role": u.role,
            "email_verified": u.email_verified, "totp_enabled": u.totp_enabled, "quota_bytes": u.quota_bytes, "created_at": u.created_at}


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


async def _register_account(session: AsyncSession, body: RegisterIn,
                            quota_bytes: int | None = None) -> tuple[User, dict]:
    user = await session.scalar(
        insert(User).values(
            email=body.email.lower(), display_name=body.display_name, password_hash=await hash_password(body.password),
            quota_bytes=quota_bytes,
        ).on_conflict_do_nothing(index_elements=[User.email]).returning(User)
    )
    if user is None:
        raise AppError(409, "email_in_use", "El correo ya está registrado")
    await accounts.send_verification(session, user)
    return user, await _issue(session, user, body.device_name, body.platform)


@router.post("/auth/register", status_code=201)
async def register(body: RegisterIn, request: Request, response: Response, session: AsyncSession = Depends(get_session)):
    await rate_limit(f"register:{client_ip(request)}", 10, 3600)
    rt = await runtime.load(session)
    if rt.registration_mode != "open":
        raise AppError(403, "registration_closed", "El registro de usuarios está deshabilitado")
    _, out = await _register_account(session, body)
    await session.commit()
    return _finish(response, out, body.platform)


@router.post("/auth/accept-invitation", status_code=201)
async def accept_invitation(body: AcceptInvitationIn, request: Request, response: Response,
                            session: AsyncSession = Depends(get_session)):
    await rate_limit(f"invite-register:{client_ip(request)}", 10, 3600)
    invitation = (await session.execute(
        delete(UserInvitation).where(
            UserInvitation.token_hash == sha256_hex(body.token), UserInvitation.expires_at > utcnow(),
        ).returning(UserInvitation.id, UserInvitation.quota_bytes)
    )).first()
    if invitation is None:
        raise AppError(400, "invalid_invitation", "La invitación no es válida, ya se utilizó o venció")
    user, out = await _register_account(session, body, quota_bytes=invitation.quota_bytes)
    await runtime.audit(session, str(user.id), "invitation.accepted", str(invitation.id))
    await session.commit()
    return _finish(response, out, body.platform)


@router.post("/auth/login")
async def login(body: Credentials, request: Request, response: Response, session: AsyncSession = Depends(get_session)):
    email = body.email.lower()
    await rate_limit(f"login-ip:{client_ip(request)}", 30, 600)
    await rate_limit(f"login-email:{email}", 10, 900)
    user = (await session.execute(select(User).where(User.email == email))).scalar_one_or_none()
    ok = await verify_password(user.password_hash if user else None, body.password)
    if not ok or not user or not user.is_active:
        raise AppError(401, "invalid_credentials", "Correo o contraseña incorrectos")
    if user.totp_enabled:
        if not body.totp_code:
            raise AppError(401, "mfa_required", "Se requiere el código de autenticación de dos factores")
        code = body.totp_code.strip()
        used_recovery = False
        if not accounts.totp_ok(user, code):
            if accounts.recovery_code_ok(user, code):
                used_recovery = True
            else:
                await session.commit()  # conserva totp_last_step
                raise AppError(401, "invalid_mfa_code", "Código de dos factores incorrecto")
        if used_recovery:
            await runtime.audit(session, str(user.id), "user.recovery_code_used", str(user.id))
    out = await _issue(session, user, body.device_name, body.platform)
    await session.commit()
    return _finish(response, out, body.platform)


@router.post("/auth/refresh")
async def refresh(body: RefreshIn, request: Request, response: Response, session: AsyncSession = Depends(get_session)):
    await rate_limit(f"refresh:{client_ip(request)}", 60, 600)
    bad = AppError(401, "invalid_refresh_token", "Refresh token inválido")
    from_cookie = body.refresh_token is None
    raw = body.refresh_token or request.cookies.get(COOKIE) or ""
    try:
        sid_s, secret = raw.split(".", 1)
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
    out = {
        "access_token": create_access_token(user.id, sess.id),
        "refresh_token": f"{sess.id}.{new_secret}",
        "token_type": "bearer",
        "expires_in": settings.access_token_minutes * 60,
        "session_id": str(sess.id),
        "user": user_out(user),
    }
    return _finish(response, out, "web" if from_cookie else None)


@router.post("/auth/logout", status_code=204)
async def logout(request: Request, response: Response, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    response.delete_cookie(COOKIE, path="/api/v1/auth")
    await session.execute(delete(Device).where(Device.session_id == request.state.session_id))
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
    await session.execute(delete(Device).where(Device.session_id == session_id))
    await session.commit()


@router.get("/me")
async def me(user: User = Depends(require_user)):
    return user_out(user)


class DeleteAccountIn(BaseModel):
    password: str = Field(min_length=1, max_length=256)


@router.post("/me/delete", status_code=204)
async def delete_account(body: DeleteAccountIn, response: Response, user: User = Depends(require_user),
                         session: AsyncSession = Depends(get_session)):
    """Eliminación de cuenta (requisito de la App Store). Elimina transferencias, sesiones y el usuario."""
    await rate_limit(f"delete-account:{user.id}", 10, 900)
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
    response.delete_cookie(COOKIE, path="/api/v1/auth", secure=_cookie_secure(), httponly=True, samesite="strict")
    await cleanup.run_cleanup()


# ---------------- verificación de correo y recuperación de contraseña ----------------

class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class EmailIn(BaseModel):
    email: EmailStr


class ResetIn(TokenIn):
    password: str = Field(min_length=10, max_length=256)


class ChangePasswordIn(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=10, max_length=256)


@router.post("/auth/change-password", status_code=204)
async def change_password(body: ChangePasswordIn, request: Request, user: User = Depends(require_user),
                          session: AsyncSession = Depends(get_session)):
    await rate_limit(f"change-password:{user.id}", 10, 900)
    current_hash = user.password_hash
    if not await verify_password(current_hash, body.current_password):
        raise AppError(403, "incorrect_current_password", "La contraseña actual es incorrecta")
    result = await session.execute(
        update(User).where(User.id == user.id, User.password_hash == current_hash, User.is_active.is_(True))
        .values(password_hash=await hash_password(body.new_password))
    )
    if result.rowcount == 0:
        raise AppError(403, "incorrect_current_password", "La contraseña actual es incorrecta")
    revoked = await session.scalars(
        update(AuthSession).where(
            AuthSession.user_id == user.id, AuthSession.id != request.state.session_id,
            AuthSession.revoked_at.is_(None),
        ).values(revoked_at=utcnow()).returning(AuthSession.id)
    )
    await session.execute(delete(Device).where(Device.session_id.in_(revoked.all())))
    await runtime.audit(session, str(user.id), "user.password_changed", str(user.id))
    await session.commit()


@router.post("/auth/verify-email", status_code=204)
async def verify_email(body: TokenIn, session: AsyncSession = Depends(get_session)):
    user = await accounts.consume_token(session, body.token, "verify_email")
    if not user:
        raise AppError(400, "invalid_token", "Enlace inválido o vencido")
    user.email_verified = True
    await session.commit()


@router.post("/auth/resend-verification", status_code=204)
async def resend_verification(request: Request, user: User = Depends(require_user),
                              session: AsyncSession = Depends(get_session)):
    await rate_limit(f"resend:{user.id}", 3, 3600)
    if not user.email_verified:
        await accounts.send_verification(session, user)
        await session.commit()


@router.post("/auth/forgot-password", status_code=204)
async def forgot_password(body: EmailIn, request: Request, session: AsyncSession = Depends(get_session)):
    """Siempre 204: no revela si el correo existe."""
    await rate_limit(f"forgot-ip:{client_ip(request)}", 10, 3600)
    await rate_limit(f"forgot-email:{body.email.lower()}", 3, 3600)
    user = (await session.execute(select(User).where(User.email == body.email.lower()))).scalar_one_or_none()
    if user and user.is_active:
        await accounts.send_reset(session, user)
        await session.commit()


@router.post("/auth/reset-password", status_code=204)
async def reset_password(body: ResetIn, request: Request, session: AsyncSession = Depends(get_session)):
    await rate_limit(f"reset:{client_ip(request)}", 10, 3600)
    user = await accounts.consume_token(session, body.token, "reset_password")
    if not user:
        raise AppError(400, "invalid_token", "Enlace inválido o vencido")
    user.password_hash = await hash_password(body.password)
    user.email_verified = True  # el enlace llegó a su correo
    await session.execute(update(AuthSession).where(AuthSession.user_id == user.id).values(revoked_at=utcnow()))
    await runtime.audit(session, str(user.id), "user.password_reset", str(user.id))
    await session.commit()


# ---------------- 2FA (TOTP) ----------------

class CodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=32)


class DisableIn(CodeIn):
    password: str


@router.post("/auth/2fa/setup")
async def twofa_setup(user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    if user.totp_enabled:
        raise AppError(409, "mfa_already_enabled", "El segundo factor ya está activo")
    secret = pyotp.random_base32()
    user.totp_secret = crypto.seal(secret, "totp")  # cifrado en la base de datos y en sus respaldos
    await session.commit()
    uri = pyotp.TOTP(secret).provisioning_uri(name=user.email, issuer_name=settings.app_name)
    return {"secret": secret, "otpauth_uri": uri}


@router.post("/auth/2fa/enable")
async def twofa_enable(body: CodeIn, user: User = Depends(require_user), session: AsyncSession = Depends(get_session)):
    if user.totp_enabled or not user.totp_secret:
        raise AppError(409, "invalid_state", "Inicie la configuración primero")
    if not accounts.totp_ok(user, body.code):
        await session.commit()
        raise AppError(422, "invalid_mfa_code", "Código incorrecto")
    codes, hashes = accounts.new_recovery_codes()
    user.totp_enabled, user.recovery_hashes = True, hashes
    await runtime.audit(session, str(user.id), "user.2fa_enabled", str(user.id))
    await session.commit()
    return {"recovery_codes": codes}  # se muestran una sola vez


@router.post("/auth/2fa/disable", status_code=204)
async def twofa_disable(body: DisableIn, user: User = Depends(require_user),
                        session: AsyncSession = Depends(get_session)):
    if not user.totp_enabled:
        return
    if not await verify_password(user.password_hash, body.password):
        raise AppError(403, "invalid_credentials", "Contraseña incorrecta")
    if not (accounts.totp_ok(user, body.code) or accounts.recovery_code_ok(user, body.code, consume=False)):
        await session.commit()
        raise AppError(422, "invalid_mfa_code", "Código incorrecto")
    user.totp_enabled, user.totp_secret, user.recovery_hashes, user.totp_last_step = False, None, None, None
    await runtime.audit(session, str(user.id), "user.2fa_disabled", str(user.id))
    await session.commit()
