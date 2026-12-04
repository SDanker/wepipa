"""Configuración editable por el administrador (tabla app_settings) sobre los valores por defecto del entorno."""
import datetime as dt
from dataclasses import dataclass, field

from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import DAY, get_settings
from ..models import AppSetting, AuditLog, DailyStat, StorageState
from .. import storage

settings = get_settings()

DEFAULT_BRANDING = {
    "name": settings.app_name,
    "logo_url": None,
    "background_url": None,
    "primary_color": "#2563eb",
    "accent_color": "#0ea5e9",
}


@dataclass
class Runtime:
    registration_mode: str = settings.registration_mode
    allow_guest_uploads: bool = settings.allow_guest_uploads
    allowed_expirations: list[int] = field(default_factory=lambda: list(settings.allowed_expiration_list))
    default_expiration_seconds: int = settings.default_expiration_days * DAY
    max_file_bytes: int = settings.max_file_bytes
    max_transfer_bytes: int = settings.max_transfer_bytes
    max_storage_bytes: int = settings.max_storage_bytes
    show_sender: bool = True
    require_email_verification: bool = settings.require_email_verification
    min_app_version: str = "1.0.0"
    branding: dict = field(default_factory=lambda: dict(DEFAULT_BRANDING))


EDITABLE = set(Runtime.__dataclass_fields__.keys())


async def load(session: AsyncSession) -> Runtime:
    rt = Runtime()
    rows = (await session.execute(select(AppSetting))).scalars().all()
    for row in rows:
        if row.key in EDITABLE:
            setattr(rt, row.key, row.value)
    rt.branding = {**DEFAULT_BRANDING, **(rt.branding or {})}
    return rt


async def save(session: AsyncSession, key: str, value) -> None:
    stmt = insert(AppSetting).values(key=key, value=value)
    await session.execute(stmt.on_conflict_do_update(index_elements=["key"], set_={"value": stmt.excluded.value}))


async def audit(session: AsyncSession, actor: str | None, action: str, target: str | None = None, detail=None):
    session.add(AuditLog(actor=actor, action=action, target=target, detail=detail))


async def bump_stat(session: AsyncSession, **cols: int) -> None:
    day = dt.datetime.now(dt.timezone.utc).date()
    stmt = insert(DailyStat).values(day=day, **cols)
    await session.execute(
        stmt.on_conflict_do_update(
            index_elements=["day"],
            set_={k: getattr(DailyStat, k) + stmt.excluded[k] for k in cols},
        )
    )


# ---------------- Cuota / reservas ----------------

LEVELS_ORDER = ["ok", "warning", "high", "critical", "full"]
LEVELS = [(1.0, "full"), (0.95, "critical"), (0.85, "high"), (0.70, "warning"), (0.0, "ok")]


def level_for(ratio: float) -> str:
    for threshold, name in LEVELS:
        if ratio >= threshold:
            return name
    return "ok"


def effective_max(rt: Runtime) -> int:
    """Límite configurado, acotado SIEMPRE por la capacidad física del sistema de archivos."""
    total, _ = storage.fs_stats()
    return max(0, min(rt.max_storage_bytes, total))


async def reserve(session: AsyncSession, rt: Runtime, nbytes: int) -> bool:
    """Reserva atómica: la comparación y la suma ocurren en un único UPDATE,
    por lo que cargas simultáneas no pueden superar el límite (el bloqueo de fila las serializa)."""
    _, free = storage.fs_stats()
    if free < nbytes + settings.min_free_disk_bytes:
        return False
    mx = effective_max(rt)
    res = await session.execute(
        text(
            "UPDATE storage_state SET reserved_bytes = reserved_bytes + :n "
            "WHERE id = 1 AND used_bytes + reserved_bytes + :n <= :mx RETURNING id"
        ),
        {"n": nbytes, "mx": mx},
    )
    return res.first() is not None


async def snapshot(session: AsyncSession, rt: Runtime) -> dict:
    st = (await session.execute(select(StorageState).where(StorageState.id == 1))).scalar_one()
    total, free = storage.fs_stats()
    mx = effective_max(rt)
    ratio = (st.used_bytes + st.reserved_bytes) / mx if mx else 1.0
    return {
        "max_bytes": mx,
        "configured_max_bytes": rt.max_storage_bytes,
        "used_bytes": st.used_bytes,
        "reserved_bytes": st.reserved_bytes,
        "available_bytes": max(0, mx - st.used_bytes - st.reserved_bytes),
        "usage_ratio": round(ratio, 6),
        "level": level_for(ratio),
        "fs_total_bytes": total,
        "fs_free_bytes": free,
    }
