import datetime as dt
import uuid

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .. import storage
from ..config import DAY, get_settings
from ..db import get_session
from ..deps import get_redis, require_admin
from ..errors import AppError
from ..models import AuditLog, AuthSession, DailyStat, Transfer, User, UserInvitation, utcnow
from ..security import hash_password, new_token, sha256_hex
from ..services import accounts, cleanup, runtime
from .auth import user_out
from .transfers import transfer_out

settings = get_settings()
router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/storage")
async def storage_info(admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rt = await runtime.load(session)
    try:
        storage.check_available()
        available = True
    except storage.StorageUnavailable:
        available = False
    return {**await runtime.snapshot(session, rt), "storage_available": available}


@router.get("/stats")
async def stats(admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    by_status = dict((await session.execute(select(Transfer.status, func.count()).group_by(Transfer.status))).all())
    users = (await session.execute(select(func.count()).select_from(User))).scalar_one()
    sessions = (await session.execute(select(func.count()).select_from(AuthSession).where(
        AuthSession.revoked_at.is_(None), AuthSession.expires_at > utcnow()))).scalar_one()
    by_source = dict((await session.execute(select(Transfer.source, func.count()).group_by(Transfer.source))).all())
    daily = (await session.execute(select(DailyStat).order_by(DailyStat.day.desc()).limit(60))).scalars().all()
    upcoming = (await session.execute(
        select(Transfer).where(Transfer.status == "active").order_by(Transfer.expires_at).limit(10))).scalars().all()
    hb = await get_redis().hgetall("worker:status")
    return {
        "transfers_by_status": by_status, "users": users, "active_sessions": sessions,
        "transfers_by_source": by_source, "worker": hb or None,
        "upcoming_expirations": [transfer_out(t) for t in upcoming],
        "daily": [{"day": d.day.isoformat(), "bytes_freed": d.bytes_freed, "bytes_uploaded": d.bytes_uploaded,
                   "transfers_created": d.transfers_created, "transfers_expired": d.transfers_expired,
                   "downloads": d.downloads} for d in daily],
    }


@router.get("/settings")
async def get_settings_(admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rt = await runtime.load(session)
    return {k: getattr(rt, k) for k in runtime.EDITABLE}


class SettingsPatch(BaseModel):
    registration_mode: str | None = Field(default=None, pattern="^(open|closed)$")
    allow_guest_uploads: bool | None = None
    allowed_expirations: list[int] | None = None
    default_expiration_seconds: int | None = None
    max_file_bytes: int | None = Field(default=None, ge=1)
    max_transfer_bytes: int | None = Field(default=None, ge=1)
    max_storage_bytes: int | None = Field(default=None, ge=1)
    show_sender: bool | None = None
    require_email_verification: bool | None = None
    min_app_version: str | None = Field(default=None, pattern=r"^\d+\.\d+\.\d+$")
    branding: dict | None = None


@router.put("/settings")
async def put_settings(body: SettingsPatch, admin: User = Depends(require_admin),
                       session: AsyncSession = Depends(get_session)):
    rt = await runtime.load(session)
    changes = body.model_dump(exclude_unset=True)
    cap = settings.max_expiration_days * DAY
    if "allowed_expirations" in changes:
        vals = sorted(set(changes["allowed_expirations"]))
        if not vals or any(v <= 0 or v > cap for v in vals):
            raise AppError(422, "invalid_expiration", f"Las duraciones deben estar entre 1 s y {settings.max_expiration_days} días")
        changes["allowed_expirations"] = vals
    allowed = changes.get("allowed_expirations", rt.allowed_expirations)
    if "default_expiration_seconds" in changes and changes["default_expiration_seconds"] not in allowed:
        raise AppError(422, "invalid_expiration", "La duración por defecto debe estar entre las permitidas")
    if "allowed_expirations" in changes and rt.default_expiration_seconds not in allowed \
            and "default_expiration_seconds" not in changes:
        raise AppError(422, "invalid_expiration", "La duración por defecto actual no está entre las permitidas")
    if "max_storage_bytes" in changes:
        total, _ = storage.fs_stats()
        if changes["max_storage_bytes"] > total:
            raise AppError(422, "exceeds_physical_quota", "El límite no puede superar la capacidad física asignada",
                           {"physical_bytes": total})
    for k, v in changes.items():
        await runtime.save(session, k, v)
    await runtime.audit(session, str(admin.id), "settings.updated", None, changes)
    await session.commit()
    rt = await runtime.load(session)
    return {k: getattr(rt, k) for k in runtime.EDITABLE}


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=256)
    role: str = Field(default="user", pattern="^(admin|user)$")
    display_name: str | None = None
    quota_bytes: int | None = Field(default=None, ge=0)


class UserPatch(BaseModel):
    role: str | None = Field(default=None, pattern="^(admin|user)$")
    is_active: bool | None = None
    quota_bytes: int | None = Field(default=None, ge=0)
    password: str | None = Field(default=None, min_length=10, max_length=256)


class InvitationCreate(BaseModel):
    quota_bytes: int | None = Field(default=None, ge=0)  # cuota de la cuenta que se cree; None = sin cuota


@router.get("/users")
async def list_users(admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(User).order_by(User.created_at))).scalars().all()
    # Mismo cálculo que la comprobación de cuota al crear transferencias.
    used = dict((await session.execute(
        select(Transfer.owner_id, func.sum(Transfer.total_bytes))
        .where(Transfer.owner_id.is_not(None), Transfer.physical_deleted_at.is_(None))
        .group_by(Transfer.owner_id))).all())
    return [user_out(u) | {"is_active": u.is_active, "used_bytes": int(used.get(u.id) or 0)} for u in rows]


@router.post("/invitations", status_code=201)
async def create_invitation(response: Response, body: InvitationCreate | None = None,
                            admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    quota = body.quota_bytes if body else None
    now = utcnow()
    await session.execute(delete(UserInvitation).where(UserInvitation.expires_at <= now))
    token = new_token(32)
    invitation = UserInvitation(id=uuid.uuid4(), token_hash=sha256_hex(token), expires_at=now + dt.timedelta(days=2),
                                quota_bytes=quota)
    session.add(invitation)
    await runtime.audit(session, str(admin.id), "invitation.created", str(invitation.id), {"quota_bytes": quota})
    await session.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"url": f"{settings.public_base_url.rstrip('/')}/register?invite={token}", "expires_at": invitation.expires_at,
            "quota_bytes": quota}


@router.post("/users", status_code=201)
async def create_user(body: UserCreate, admin: User = Depends(require_admin),
                      session: AsyncSession = Depends(get_session)):
    email = body.email.lower()
    if (await session.execute(select(User.id).where(User.email == email))).first():
        raise AppError(409, "email_in_use", "El correo ya está registrado")
    u = User(email=email, role=body.role, display_name=body.display_name, quota_bytes=body.quota_bytes,
             password_hash=await hash_password(body.password), email_verified=True)
    session.add(u)
    await runtime.audit(session, str(admin.id), "user.created", email)
    await session.commit()
    return user_out(u)


@router.patch("/users/{uid}")
async def patch_user(uid: uuid.UUID, body: UserPatch, admin: User = Depends(require_admin),
                     session: AsyncSession = Depends(get_session)):
    u = await session.get(User, uid)
    if not u:
        raise AppError(404, "not_found", "Usuario no encontrado")
    changes = body.model_dump(exclude_unset=True)
    if u.id == admin.id and (changes.get("is_active") is False or changes.get("role") == "user"):
        raise AppError(409, "self_lockout", "No puede quitarse a sí mismo el acceso de administrador")
    if "password" in changes:
        u.password_hash = await hash_password(changes.pop("password"))
        await session.execute(update(AuthSession).where(AuthSession.user_id == u.id).values(revoked_at=utcnow()))
    for k, v in changes.items():
        setattr(u, k, v)
    if changes.get("is_active") is False:
        await session.execute(update(AuthSession).where(AuthSession.user_id == u.id).values(revoked_at=utcnow()))
    await runtime.audit(session, str(admin.id), "user.updated", str(u.id), {k: v for k, v in changes.items()})
    await session.commit()
    return user_out(u)


@router.delete("/users/{uid}", status_code=204)
async def delete_user(uid: uuid.UUID, admin: User = Depends(require_admin),
                      session: AsyncSession = Depends(get_session)):
    user = await session.get(User, uid, with_for_update=True)
    if not user:
        raise AppError(404, "not_found", "Usuario no encontrado")
    if user.role == "admin":
        raise AppError(403, "forbidden", "Solo se pueden eliminar cuentas de usuario desde el panel")
    await accounts.delete_user(session, user, str(admin.id))
    await cleanup.run_cleanup()


@router.get("/transfers")
async def list_transfers(status: str | None = None, limit: int = 50, offset: int = 0,
                         admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    q = select(Transfer)
    if status:
        q = q.where(Transfer.status.in_(status.split(",")))
    rows = (await session.execute(q.order_by(Transfer.created_at.desc()).limit(min(limit, 200)).offset(offset))
            ).scalars().all()
    return {"items": [transfer_out(t) | {"owner_id": str(t.owner_id) if t.owner_id else None,
                                          "physical_deleted": t.physical_deleted_at is not None} for t in rows]}


@router.post("/cleanup/run")
async def run_cleanup(admin: User = Depends(require_admin), session: AsyncSession = Depends(get_session)):
    await runtime.audit(session, str(admin.id), "cleanup.manual_run")
    await session.commit()
    return await cleanup.run_cleanup(full=True)


@router.get("/audit")
async def audit_log(limit: int = 100, admin: User = Depends(require_admin),
                    session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500)))).scalars().all()
    return [{"id": r.id, "ts": r.ts, "actor": r.actor, "action": r.action, "target": r.target, "detail": r.detail}
            for r in rows]
