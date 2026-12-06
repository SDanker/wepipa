import asyncio
import datetime as dt
import hashlib
import os
import unicodedata
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, Header, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from .. import crypto, metrics, storage
from ..config import DAY, get_settings
from ..db import get_session
from ..deps import aware, client_ip, current_user_optional, get_redis, rate_limit
from ..errors import AppError
from ..models import Transfer, TransferFile, User, utcnow
from ..security import hash_password, new_token, sha256_hex, tokens_equal
from ..services import cleanup, clamav, events, mail, runtime

settings = get_settings()
router = APIRouter(prefix="/api/v1", tags=["transfers"])
HEX64 = "^[0-9a-fA-F]{64}$"


# ---------------------------------------------------------------- esquemas

def clean_relpath(name: str, rel: str | None) -> str:
    p = (rel or name).replace("\\", "/")
    if p.startswith("/"):
        raise ValueError("ruta absoluta no permitida")
    parts = []
    for seg in p.split("/"):
        seg = unicodedata.normalize("NFC", seg).strip()
        if seg in ("", "."):
            continue
        if seg == "..":
            raise ValueError("'..' no permitido")
        if any(ord(c) < 32 or ord(c) == 127 for c in seg):
            raise ValueError("caracteres de control no permitidos")
        parts.append(seg[:255])
    if not parts:
        raise ValueError("nombre vacío")
    return "/".join(parts)[:1024]


class FileIn(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    size: int = Field(ge=0)
    relative_path: str | None = Field(default=None, max_length=1024)
    mime: str | None = Field(default=None, max_length=200)
    sha256: str | None = Field(default=None, pattern=HEX64)

    @field_validator("relative_path")
    @classmethod
    def _rel(cls, v, info):
        return v

    def path(self) -> str:
        try:
            return clean_relpath(self.name, self.relative_path)
        except ValueError as exc:
            raise AppError(422, "invalid_path", f"Nombre de archivo inválido: {exc}", {"name": self.name}) from exc


class TransferCreate(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    sender_name: str | None = Field(default=None, max_length=200)
    sender_email: EmailStr | None = None
    recipient_email: EmailStr | None = None
    message: str | None = Field(default=None, max_length=5000)
    expires_in_seconds: int | None = None
    password: str | None = Field(default=None, min_length=4, max_length=256)
    max_downloads: int | None = Field(default=None, ge=1, le=100000)
    notify_on_download: bool = False
    files: list[FileIn] = Field(min_length=1)


class TransferPatch(BaseModel):
    title: str | None = Field(default=None, max_length=300)
    message: str | None = Field(default=None, max_length=5000)
    expires_in_seconds: int | None = None  # contado desde ahora, acotado por hard_expires_at
    max_downloads: int | None = Field(default=None, ge=1, le=100000)
    password: str | None = Field(default=None, max_length=256)  # "" elimina la contraseña


# ---------------------------------------------------------------- utilidades

def file_out(f: TransferFile) -> dict:
    return {"id": str(f.id), "name": f.name, "relative_path": f.relative_path, "size": f.size,
            "mime": f.mime, "received_bytes": f.received_bytes, "status": f.status, "sha256": f.sha256}


def transfer_out(t: Transfer, files: list[TransferFile] | None = None, manage_token: str | None = None) -> dict:
    exp = aware(t.expires_at)
    remaining = max(0, int((exp - utcnow()).total_seconds())) if exp and t.status == "active" else 0
    out = {
        "id": str(t.id), "status": t.status, "title": t.title, "sender_name": t.sender_name,
        "sender_email": t.sender_email, "recipient_email": t.recipient_email, "message": t.message,
        "total_bytes": t.total_bytes, "created_at": t.created_at, "completed_at": t.completed_at,
        "expires_at": t.expires_at, "hard_expires_at": t.hard_expires_at, "seconds_remaining": remaining,
        "download_count": t.download_count, "max_downloads": t.max_downloads,
        "password_protected": t.password_hash is not None, "notify_on_download": t.notify_on_download,
        "source": t.source,
        "public_url": f"{settings.public_base_url}/d/{t.public_token}" if t.status == "active" else None,
    }
    if files is not None:
        out["files"] = [file_out(f) for f in files]
        out["file_count"] = len(files)
    if manage_token:
        out["manage_token"] = manage_token
    return out


async def _load_transfer(session: AsyncSession, tid: uuid.UUID, lock: bool = False) -> Transfer:
    q = select(Transfer).where(Transfer.id == tid)
    if lock:
        q = q.with_for_update()
    t = (await session.execute(q)).scalar_one_or_none()
    if not t:
        raise AppError(404, "not_found", "Transferencia no encontrada")
    return t


def authorize(t: Transfer, user: User | None, manage_token: str | None) -> None:
    if manage_token and tokens_equal(sha256_hex(manage_token), t.manage_token_hash):
        return
    if user and (user.role == "admin" or (t.owner_id is not None and t.owner_id == user.id)):
        return
    if user is None and not manage_token:
        raise AppError(401, "unauthorized", "Autenticación requerida", headers={"WWW-Authenticate": "Bearer"})
    raise AppError(404, "not_found", "Transferencia no encontrada")  # no revelar existencia


async def _files(session: AsyncSession, tid: uuid.UUID) -> list[TransferFile]:
    return list((await session.execute(
        select(TransferFile).where(TransferFile.transfer_id == tid).order_by(TransferFile.position))).scalars())


def _vtuple(v: str) -> tuple[int, ...]:
    try:
        return tuple(int(x) for x in v.split(".")[:3])
    except ValueError:
        return (0,)


# ---------------------------------------------------------------- creación

@router.post("/transfers", status_code=201)
async def create_transfer(
    body: TransferCreate,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
    user: User | None = Depends(current_user_optional),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=100),
    platform: str | None = Header(default=None, alias="X-Client-Platform"),
    app_version: str | None = Header(default=None, alias="X-App-Version"),
):
    rt = await runtime.load(session)
    if platform == "ios" and app_version and _vtuple(app_version) < _vtuple(rt.min_app_version):
        raise AppError(426, "app_update_required", "Actualice la aplicación para continuar",
                       {"min_app_version": rt.min_app_version})
    if user is None and not rt.allow_guest_uploads:
        raise AppError(401, "unauthorized", "Inicie sesión para enviar archivos",
                       headers={"WWW-Authenticate": "Bearer"})
    if user is not None and rt.require_email_verification and not user.email_verified:
        raise AppError(403, "email_not_verified", "Verifique su correo electrónico para enviar archivos")
    await rate_limit(f"create:{user.id if user else client_ip(request)}", 60, 3600)
    storage.require_available()

    # Serializa las solicitudes con la misma clave hasta que la transferencia y sus archivos sean visibles.
    idempotency_key = idempotency_key or None
    if idempotency_key:
        await session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"transfer-create:{idempotency_key}"},
        )
        existing = (await session.execute(select(Transfer).where(Transfer.idempotency_key == idempotency_key))
                    ).scalar_one_or_none()
        if existing:
            if (existing.owner_id or None) != (user.id if user else None):
                raise AppError(409, "idempotency_conflict", "Clave de idempotencia en uso")
            response.status_code = 200
            return transfer_out(existing, await _files(session, existing.id))

    # Validaciones de límites (siempre en el servidor)
    expiry = body.expires_in_seconds or rt.default_expiration_seconds
    if expiry not in rt.allowed_expirations:
        raise AppError(422, "invalid_expiration", "Duración no permitida",
                       {"allowed_seconds": rt.allowed_expirations})
    if expiry > settings.max_expiration_days * DAY:
        raise AppError(422, "invalid_expiration", "La duración supera el máximo absoluto")
    if len(body.files) > settings.max_files_per_transfer:
        raise AppError(422, "too_many_files", f"Máximo {settings.max_files_per_transfer} archivos")
    total = sum(f.size for f in body.files)
    for f in body.files:
        if f.size > rt.max_file_bytes:
            raise AppError(413, "file_too_large", f"'{f.name}' supera el tamaño máximo por archivo",
                           {"max_file_bytes": rt.max_file_bytes})
    if total > rt.max_transfer_bytes:
        raise AppError(413, "transfer_too_large", "La transferencia supera el tamaño máximo",
                       {"max_transfer_bytes": rt.max_transfer_bytes})

    # Rutas limpias y sin duplicados
    seen: dict[str, int] = {}
    paths = []
    for f in body.files:
        p = f.path()
        key = p.lower()
        if key in seen:
            seen[key] += 1
            stem, dot, ext = p.rpartition(".") if "." in p.rsplit("/", 1)[-1] else (p, "", "")
            p = f"{stem} ({seen[key]}){dot}{ext}"
            seen[p.lower()] = 0
        else:
            seen[key] = 0
        paths.append(p)

    # Cuota individual (serializada con bloqueo de la fila del usuario)
    if user is not None and user.quota_bytes is not None:
        await session.execute(select(User.id).where(User.id == user.id).with_for_update())
        used = (await session.execute(
            select(func.coalesce(func.sum(Transfer.total_bytes), 0)).where(
                Transfer.owner_id == user.id, Transfer.physical_deleted_at.is_(None)))).scalar_one()
        if used + total > user.quota_bytes:
            raise AppError(413, "user_quota_exceeded", "Cuota individual superada",
                           {"quota_bytes": user.quota_bytes, "used_bytes": int(used)})

    # Reserva atómica de capacidad
    if not await runtime.reserve(session, rt, total):
        metrics.UPLOAD_ERRORS.labels("storage_full").inc()
        raise AppError(507, "insufficient_storage", "No hay espacio suficiente en la plataforma")

    manage_token = new_token(32)
    t = Transfer(
        owner_id=user.id if user else None, public_token=new_token(24), manage_token_hash=sha256_hex(manage_token),
        idempotency_key=idempotency_key, title=body.title, sender_name=body.sender_name,
        sender_email=body.sender_email, recipient_email=body.recipient_email, message=body.message,
        password_hash=await hash_password(body.password) if body.password else None,
        max_downloads=body.max_downloads, notify_on_download=body.notify_on_download,
        source=platform if platform in ("web", "ios") else "api", expiry_seconds=expiry, total_bytes=total,
    )
    session.add(t)
    await session.flush()
    files = []
    for i, (f, p) in enumerate(zip(body.files, paths)):
        fid = uuid.uuid4()
        tf = TransferFile(
            id=fid, enc_key=crypto.new_file_key(fid) if settings.encrypt_files and f.size > 0 else None,
            transfer_id=t.id, position=i, name=p.rsplit("/", 1)[-1], relative_path=p, mime=f.mime, size=f.size,
            sha256_expected=f.sha256.lower() if f.sha256 else None,
            status="complete" if f.size == 0 else "pending",
        )
        session.add(tf)
        files.append(tf)
    await session.commit()
    metrics.TRANSFERS_CREATED.labels(t.source).inc()
    return transfer_out(t, files, manage_token)


# ---------------------------------------------------------------- carga por fragmentos

def _open_part(path: Path, offset: int):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o640)
    f = os.fdopen(fd, "r+b")
    actual = os.fstat(fd).st_size
    if actual < offset:
        f.close()
        return None, actual
    f.truncate(offset)  # descarta restos de un fragmento interrumpido
    f.seek(offset)
    return f, actual


def _close_part(f) -> None:
    f.flush()
    os.fsync(f.fileno())
    f.close()


async def _file_for_upload(session, file_id, user, manage_token) -> tuple[TransferFile, Transfer]:
    f = await session.get(TransferFile, file_id)
    if not f:
        raise AppError(404, "not_found", "Archivo no encontrado")
    t = await _load_transfer(session, f.transfer_id)
    authorize(t, user, manage_token)
    return f, t


@router.api_route("/uploads/{file_id}", methods=["HEAD"], include_in_schema=True)
async def upload_status(file_id: uuid.UUID, session: AsyncSession = Depends(get_session),
                        user: User | None = Depends(current_user_optional),
                        x_manage_token: str | None = Header(default=None)):
    f, t = await _file_for_upload(session, file_id, user, x_manage_token)
    return Response(status_code=200, headers={"Upload-Offset": str(f.received_bytes), "Upload-Length": str(f.size),
                                              "Cache-Control": "no-store"})


@router.put("/uploads/{file_id}", status_code=204)
async def upload_chunk(
    file_id: uuid.UUID,
    request: Request,
    upload_offset: int = Header(alias="Upload-Offset", ge=0),
    session: AsyncSession = Depends(get_session),
    user: User | None = Depends(current_user_optional),
    x_manage_token: str | None = Header(default=None),
):
    f, t = await _file_for_upload(session, file_id, user, x_manage_token)
    if t.status != "uploading":
        raise AppError(409, "transfer_not_uploading", "La transferencia ya no acepta datos")
    storage.require_available()
    redis = get_redis()
    lock_key = f"lock:upload:{file_id}"
    if not await redis.set(lock_key, "1", nx=True, ex=600):
        raise AppError(409, "upload_in_progress", "Ya hay un fragmento en curso para este archivo")
    metrics.ACTIVE_UPLOADS.inc()
    handle = None
    try:
        if upload_offset != f.received_bytes:
            raise AppError(409, "offset_mismatch", "Offset incorrecto",
                           {"expected_offset": f.received_bytes}, {"Upload-Offset": str(f.received_bytes)})
        part = storage.file_path(t.id, f.id, part=True)
        if f.size == 0:
            raise AppError(409, "file_complete", "El archivo está vacío")
        handle, actual = await asyncio.to_thread(_open_part, part, upload_offset)
        if handle is None:  # el .part perdió datos: reconciliar offset con el disco
            f.received_bytes = actual
            await session.commit()
            raise AppError(409, "offset_mismatch", "Datos locales inconsistentes; reanude desde el offset indicado",
                           {"expected_offset": actual}, {"Upload-Offset": str(actual)})
        cipher = crypto.FileCipher(f.enc_key, f.id) if f.enc_key else None

        def write(data: bytes, at: int) -> None:  # el texto plano nunca llega al disco
            handle.write(cipher.stream_xor(data, at) if cipher else data)

        limit = min(f.size - upload_offset, settings.chunk_max_bytes)
        written, flushed, buf = 0, 0, bytearray()
        async for chunk in request.stream():
            written += len(chunk)
            if written > limit:
                metrics.UPLOAD_ERRORS.labels("chunk_too_large").inc()
                raise AppError(413, "chunk_too_large", "El fragmento supera el límite permitido",
                               {"max_chunk_bytes": settings.chunk_max_bytes, "remaining": f.size - upload_offset})
            buf += chunk
            if len(buf) >= 1024 * 1024:
                await asyncio.to_thread(write, bytes(buf), upload_offset + flushed)
                flushed += len(buf)
                buf.clear()
        if buf:
            await asyncio.to_thread(write, bytes(buf), upload_offset + flushed)
        await asyncio.to_thread(_close_part, handle)
        handle = None
        if written == 0:
            raise AppError(422, "empty_chunk", "Fragmento vacío")
        new_offset = upload_offset + written
        f.received_bytes = new_offset
        if new_offset == f.size:
            f.status = "complete"
        t.last_activity_at = utcnow()
        await session.commit()
        metrics.UPLOAD_BYTES.inc(written)
        return Response(status_code=204, headers={"Upload-Offset": str(new_offset)})
    finally:
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass
        metrics.ACTIVE_UPLOADS.dec()
        await redis.delete(lock_key)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def _reset_part(path: Path) -> None:
    if path.exists() and not path.is_symlink():
        path.unlink()


async def _seal_encrypted(t: Transfer, f: TransferFile) -> bool:
    """Convierte el .part cifrado en flujo en el .bin con segmentos autenticados y verifica el SHA-256.
    Si el .part ya se selló en un intento anterior, verifica el .bin. False = el archivo debe volver a cargarse."""
    part, final = storage.file_path(t.id, f.id, True), storage.file_path(t.id, f.id)
    cipher = crypto.FileCipher(f.enc_key, f.id)
    digest = None
    try:
        if part.is_file() and not part.is_symlink():
            tmp = final.with_name(f"{f.id}.{uuid.uuid4().hex}.tmp")
            digest = await asyncio.to_thread(cipher.seal_part, part, tmp, f.size)
            if f.sha256_expected and digest != f.sha256_expected:
                await asyncio.to_thread(_reset_part, tmp)
            else:
                os.replace(tmp, final)
                await asyncio.to_thread(_reset_part, part)
        elif final.is_file() and not final.is_symlink():
            digest = await asyncio.to_thread(cipher.sha256, final, f.size)
    except crypto.DecryptionError:
        digest = None
    if digest is None or (f.sha256_expected and digest != f.sha256_expected):
        await asyncio.to_thread(_reset_part, part)
        await asyncio.to_thread(_reset_part, final)
        f.received_bytes, f.status = 0, "pending"
        return False
    f.sha256 = digest
    return True


@router.post("/transfers/{tid}/complete")
async def complete_transfer(
    tid: uuid.UUID, session: AsyncSession = Depends(get_session),
    user: User | None = Depends(current_user_optional), x_manage_token: str | None = Header(default=None),
):
    t = await _load_transfer(session, tid)
    authorize(t, user, x_manage_token)
    files = await _files(session, tid)
    if t.status == "active":
        return transfer_out(t, files)  # idempotente
    if t.status != "uploading":
        raise AppError(409, "invalid_state", f"Estado actual: {t.status}")
    storage.require_available()
    incomplete = [str(f.id) for f in files if f.received_bytes != f.size]
    if incomplete:
        raise AppError(409, "upload_incomplete", "Faltan datos por cargar", {"files": incomplete})

    # Verificación de integridad (SHA-256) fuera de la transacción
    bad: list[str] = []
    for f in files:
        if f.size == 0:
            f.sha256 = hashlib.sha256(b"").hexdigest()
            continue
        if f.enc_key:
            if not await _seal_encrypted(t, f):
                bad.append(str(f.id))
            continue
        part, final = storage.file_path(t.id, f.id, True), storage.file_path(t.id, f.id)
        src = part if part.is_file() else final
        if not src.is_file() or src.is_symlink():
            f.received_bytes, f.status = 0, "pending"
            bad.append(str(f.id))
            continue
        digest = await asyncio.to_thread(_sha256_file, src)
        if os.path.getsize(src) != f.size or (f.sha256_expected and digest != f.sha256_expected):
            await asyncio.to_thread(_reset_part, src)
            f.received_bytes, f.status = 0, "pending"
            bad.append(str(f.id))
        else:
            f.sha256 = digest
    if bad:
        await session.commit()
        raise AppError(409, "integrity_failed", "La verificación de integridad falló; vuelva a cargar esos archivos",
                       {"files": bad})

    if settings.clamav_enabled:  # antivirus: fail-closed (si clamd no responde, no se publica)
        for f in files:
            if f.size == 0:
                continue
            src = storage.file_path(t.id, f.id, True)
            src = src if src.is_file() and not f.enc_key else storage.file_path(t.id, f.id)
            try:
                clean, name = await clamav.scan_file(
                    src, crypto.FileCipher(f.enc_key, f.id) if f.enc_key else None, f.size)
            except OSError as exc:
                raise AppError(503, "antivirus_unavailable", "No se pudo analizar el archivo; intente más tarde") from exc
            if not clean:
                t = await _load_transfer(session, tid, lock=True)
                t.status, t.ended_at = "blocked", utcnow()
                await runtime.audit(session, "system", "transfer.malware_blocked", str(t.id), {"signature": name, "file": f.name})
                if t.owner_id:
                    events.emit(session, "transfer.failed", user_id=t.owner_id, transfer=t, data={"reason": "malware"})
                await cleanup.purge_transfer(session, t)
                await session.commit()
                raise AppError(422, "malware_detected", "Se detectó software malicioso; la transferencia fue bloqueada",
                               {"file": f.name})

    t = await _load_transfer(session, tid, lock=True)
    if t.status == "active":
        return transfer_out(t, files)
    if t.status != "uploading":
        raise AppError(409, "invalid_state", f"Estado actual: {t.status}")
    for f in files:
        part, final = storage.file_path(t.id, f.id, True), storage.file_path(t.id, f.id)
        if f.size == 0:
            final.parent.mkdir(parents=True, exist_ok=True)
            final.touch()
        elif not f.enc_key and part.is_file():  # los cifrados ya se sellaron en su .bin
            os.replace(part, final)
    now = utcnow()
    t.status, t.completed_at, t.last_activity_at = "active", now, now
    t.expires_at = now + dt.timedelta(seconds=t.expiry_seconds)
    t.hard_expires_at = now + dt.timedelta(days=settings.max_expiration_days)
    await session.execute(text(
        "UPDATE storage_state SET reserved_bytes = GREATEST(reserved_bytes - :n, 0), used_bytes = used_bytes + :n "
        "WHERE id = 1"), {"n": t.total_bytes})
    await runtime.bump_stat(session, bytes_uploaded=t.total_bytes, transfers_created=1)
    if t.owner_id:
        events.emit(session, "transfer.created", user_id=t.owner_id, transfer=t, nfiles=len(files))
    if t.recipient_email:
        rcpt = (await session.execute(select(User).where(
            User.email == t.recipient_email.lower(), User.is_active.is_(True), User.email_verified.is_(True))
        )).scalar_one_or_none()
        if rcpt:  # destinatario con cuenta: la transferencia queda vinculada y recibe aviso
            events.emit(session, "transfer.received", user_id=rcpt.id, transfer=t, nfiles=len(files))
        who = t.sender_name or t.sender_email or "Alguien"
        mail.enqueue(session, t.recipient_email, f"{who} le ha enviado archivos",
                     mail.transfer_received_body(who, t, files, settings.public_base_url))
    await session.commit()
    return transfer_out(t, files)


# ---------------------------------------------------------------- consulta / gestión

@router.get("/transfers")
async def list_transfers(
    status: str | None = None, limit: int = 50, offset: int = 0, role: str = "sent",
    user: User | None = Depends(current_user_optional), session: AsyncSession = Depends(get_session),
):
    if user is None:
        raise AppError(401, "unauthorized", "Autenticación requerida", headers={"WWW-Authenticate": "Bearer"})
    limit = max(1, min(limit, 200))
    if role == "received":  # transferencias recibidas vinculadas a la cuenta (por correo del destinatario)
        if not user.email_verified:  # si no, cualquiera podría registrarse con el correo ajeno y ver sus enlaces
            raise AppError(403, "email_not_verified", "Verifique su correo electrónico para ver lo recibido")
        q = select(Transfer).where(func.lower(Transfer.recipient_email) == user.email.lower(),
                                   Transfer.status.in_(("active", "expired")))
    else:
        q = select(Transfer).where(Transfer.owner_id == user.id)
    if status:
        q = q.where(Transfer.status.in_(status.split(",")))
    total = (await session.execute(select(func.count()).select_from(q.subquery()))).scalar_one()
    rows = (await session.execute(q.order_by(Transfer.created_at.desc()).limit(limit).offset(offset))).scalars().all()
    counts = dict((await session.execute(
        select(TransferFile.transfer_id, func.count()).where(
            TransferFile.transfer_id.in_([r.id for r in rows])).group_by(TransferFile.transfer_id))).all()) if rows else {}
    items = []
    for r in rows:
        o = transfer_out(r)
        o["file_count"] = counts.get(r.id, 0)
        items.append(o)
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.get("/transfers/{tid}")
async def get_transfer(tid: uuid.UUID, session: AsyncSession = Depends(get_session),
                       user: User | None = Depends(current_user_optional),
                       x_manage_token: str | None = Header(default=None)):
    t = await _load_transfer(session, tid)
    authorize(t, user, x_manage_token)
    return transfer_out(t, await _files(session, tid))


@router.patch("/transfers/{tid}")
async def patch_transfer(tid: uuid.UUID, body: TransferPatch, session: AsyncSession = Depends(get_session),
                         user: User | None = Depends(current_user_optional),
                         x_manage_token: str | None = Header(default=None)):
    t = await _load_transfer(session, tid, lock=True)
    authorize(t, user, x_manage_token)
    if t.status not in ("uploading", "active"):
        raise AppError(409, "invalid_state", "La transferencia ya no es modificable")
    rt = await runtime.load(session)
    fields = body.model_fields_set
    clamped = False
    if "title" in fields:
        t.title = body.title
    if "message" in fields:
        t.message = body.message
    if "max_downloads" in fields:
        t.max_downloads = body.max_downloads
    if "password" in fields:
        t.password_hash = await hash_password(body.password) if body.password else None
    if body.expires_in_seconds is not None:
        if body.expires_in_seconds not in rt.allowed_expirations:
            raise AppError(422, "invalid_expiration", "Duración no permitida",
                           {"allowed_seconds": rt.allowed_expirations})
        if t.status == "uploading":
            t.expiry_seconds = body.expires_in_seconds
        else:
            new_exp = utcnow() + dt.timedelta(seconds=body.expires_in_seconds)
            cap = aware(t.hard_expires_at)
            if cap <= utcnow():  # sin renovaciones indefinidas: tope desde la finalización original
                raise AppError(422, "expiration_exceeds_limit",
                               "Ya se alcanzó el máximo desde la finalización original",
                               {"max_expires_at": cap.isoformat()})
            clamped = new_exp > cap
            t.expires_at = min(new_exp, cap)
            t.expiry_seconds = body.expires_in_seconds
    await session.commit()
    out = transfer_out(t, await _files(session, tid))
    if body.expires_in_seconds is not None and t.status == "active":
        out["expiration_clamped"] = clamped
    return out


@router.delete("/transfers/{tid}", status_code=204)
async def delete_transfer(tid: uuid.UUID, session: AsyncSession = Depends(get_session),
                          user: User | None = Depends(current_user_optional),
                          x_manage_token: str | None = Header(default=None)):
    t = await _load_transfer(session, tid, lock=True)
    authorize(t, user, x_manage_token)
    if t.status in ("uploading", "active"):
        if t.status == "active" and t.owner_id and (user is None or user.id != t.owner_id):
            events.emit(session, "transfer.deleted", user_id=t.owner_id, transfer=t)
        t.status = "cancelled" if t.status == "uploading" else "deleted"
        t.ended_at = utcnow()
        await runtime.audit(session, str(user.id) if user else "manage-token", "transfer.deleted", str(t.id))
    # Bloqueo inmediato por estado; eliminación física inmediata si es posible (el worker reintenta si falla).
    await cleanup.purge_transfer(session, t)
    await session.commit()
