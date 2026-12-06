"""Página/API pública de descarga: sin cuenta ni app. Descargas siempre como adjunto."""
import asyncio
import datetime as dt
import logging
import re
import uuid
from urllib.parse import quote

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
from stream_zip import ZIP_64, async_stream_zip

from .. import crypto, metrics, storage
from ..config import get_settings
from ..db import get_session
from ..deps import aware, client_ip, rate_limit
from ..errors import AppError
from ..models import Transfer, TransferFile, User, utcnow
from ..security import create_download_token, download_token_valid, verify_password
from ..services import events, mail, runtime
from .transfers import transfer_out

settings = get_settings()
log = logging.getLogger("download")
router = APIRouter(prefix="/api/v1/d", tags=["public-download"])
RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
CHUNK = 256 * 1024

GONE = {
    "expired": ("transfer_expired", "Esta transferencia ha vencido"),
    "deleted": ("transfer_deleted", "Esta transferencia fue eliminada"),
    "cancelled": ("transfer_deleted", "Esta transferencia fue eliminada"),
    "abandoned": ("transfer_deleted", "Esta transferencia fue eliminada"),
    "blocked": ("transfer_deleted", "Esta transferencia fue bloqueada"),
}


async def _get_public(session: AsyncSession, token: str) -> Transfer:
    t = (await session.execute(select(Transfer).where(Transfer.public_token == token))).scalar_one_or_none()
    if not t or t.status == "uploading":
        raise AppError(404, "not_found", "Transferencia no encontrada")
    if t.status in GONE:
        code, msg = GONE[t.status]
        raise AppError(410, code, msg)
    exp = aware(t.expires_at)
    if t.status == "active" and exp <= utcnow():  # bloqueo inmediato aunque el worker aún no haya corrido
        raise AppError(410, "transfer_expired", "Esta transferencia ha vencido")
    return t


def _check_unlocked(t: Transfer, dt_token: str | None) -> None:
    if t.password_hash and not download_token_valid(dt_token, t.id, t.password_hash):
        raise AppError(401, "password_required", "Esta transferencia requiere contraseña")


def _limit_reached() -> AppError:
    return AppError(410, "download_limit_reached", "Se alcanzó el límite de descargas de esta transferencia")


async def _count_download(session: AsyncSession, t: Transfer, kind: str) -> None:
    res = await session.execute(text(
        "UPDATE transfers SET download_count = download_count + 1 WHERE id = :id AND status = 'active' "
        "AND expires_at > now() AND (max_downloads IS NULL OR download_count < max_downloads) RETURNING download_count"),
        {"id": t.id})
    if res.first() is None:
        await session.rollback()
        raise _limit_reached()
    await runtime.bump_stat(session, downloads=1)
    if t.owner_id:
        events.emit(session, "transfer.downloaded", user_id=t.owner_id, transfer=t, data={"kind": kind})
    if t.notify_on_download:
        to = t.sender_email or (await session.get(User, t.owner_id)).email if t.owner_id or t.sender_email else None
        if to:
            mail.enqueue(session, to, "Su transferencia fue descargada",
                         f"Alguien descargó «{t.title or 'su transferencia'}» (descarga {t.download_count + 1}).")
    await session.commit()
    metrics.DOWNLOADS.labels(kind).inc()


@router.get("/{token}")
async def info(token: str, session: AsyncSession = Depends(get_session),
               dl: str | None = Header(default=None, alias="X-Download-Token")):
    t = await _get_public(session, token)
    if t.max_downloads is not None and t.download_count >= t.max_downloads:
        raise _limit_reached()
    rt = await runtime.load(session)
    locked = bool(t.password_hash) and not download_token_valid(dl, t.id, t.password_hash)
    exp = aware(t.expires_at)
    base = {
        "title": t.title, "message": t.message if not locked else None,
        "sender_name": t.sender_name if rt.show_sender and not locked else None,
        "expires_at": t.expires_at, "seconds_remaining": max(0, int((exp - utcnow()).total_seconds())),
        "password_required": locked, "total_bytes": t.total_bytes,
        "downloads_remaining": None if t.max_downloads is None else t.max_downloads - t.download_count,
    }
    if locked:
        return {**base, "files": None}
    files = (await session.execute(select(TransferFile).where(TransferFile.transfer_id == t.id)
                                   .order_by(TransferFile.position))).scalars().all()
    base["files"] = [{"id": str(f.id), "name": f.name, "relative_path": f.relative_path, "size": f.size,
                      "mime": f.mime, "sha256": f.sha256} for f in files]
    return base


class UnlockIn(BaseModel):
    password: str


@router.post("/{token}/unlock")
async def unlock(token: str, body: UnlockIn, request: Request, session: AsyncSession = Depends(get_session)):
    await rate_limit(f"unlock:{token}:{client_ip(request)}", 10, 600)
    await rate_limit(f"unlock-global:{token}", 100, 3600)
    t = await _get_public(session, token)
    if not t.password_hash:
        return {"download_token": None, "expires_in": 0}
    if not await verify_password(t.password_hash, body.password):
        raise AppError(403, "invalid_password", "Contraseña incorrecta")
    tok, ttl = create_download_token(t.id, t.password_hash)
    return {"download_token": tok, "expires_in": ttl}


def _disposition(name: str) -> str:
    ascii_name = re.sub(r'[^A-Za-z0-9._ -]', "_", name)[:200] or "file"
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name, safe='')}"


SAFE_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store",
                "Content-Security-Policy": "sandbox; default-src 'none'"}


def _parse_range(header: str, size: int) -> tuple[int, int] | None:
    m = RANGE_RE.match(header.strip())
    if not m or (m.group(1) == "" and m.group(2) == ""):
        return None  # sintaxis no soportada (p. ej. multi-rango): se sirve completo
    if m.group(1) == "":
        n = int(m.group(2))
        if n == 0:
            raise AppError(416, "range_not_satisfiable", "Rango no satisfacible", headers={"Content-Range": f"bytes */{size}"})
        return max(0, size - n), size - 1
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else size - 1
    if start >= size or end < start:
        raise AppError(416, "range_not_satisfiable", "Rango no satisfacible", headers={"Content-Range": f"bytes */{size}"})
    return start, min(end, size - 1)


def _cipher(f: TransferFile) -> crypto.FileCipher | None:
    return crypto.FileCipher(f.enc_key, f.id) if f.enc_key else None


async def _read_chunks(fh, cipher: crypto.FileCipher | None, size: int, start: int = 0, length: int | None = None):
    """Contenido original de [start, start+length). Con cifrado, cada lectura verifica sus segmentos."""
    pos, end = start, start + (size - start if length is None else length)
    if cipher is None:
        fh.seek(start)
    while pos < end:
        if cipher is None:
            data = await asyncio.to_thread(fh.read, min(CHUNK, end - pos))
        else:  # alinear a segmentos para no descifrar dos veces el mismo
            data = await asyncio.to_thread(cipher.read, fh, pos, min(CHUNK - pos % crypto.SEG, end - pos), size)
        if not data:
            break
        pos += len(data)
        metrics.DOWNLOAD_BYTES.inc(len(data))
        yield data


async def _iter_file(fh, cipher: crypto.FileCipher | None, size: int, start: int, length: int):
    metrics.ACTIVE_DOWNLOADS.inc()
    try:
        async for data in _read_chunks(fh, cipher, size, start, length):
            yield data
    except crypto.DecryptionError:
        log.error("integrity check failed while streaming file (start=%s)", start)
        raise
    finally:
        fh.close()
        metrics.ACTIVE_DOWNLOADS.dec()


@router.get("/{token}/files/{file_id}")
async def download_file(token: str, file_id: uuid.UUID, request: Request, dl: str | None = None,
                        x_download_token: str | None = Header(default=None),
                        session: AsyncSession = Depends(get_session)):
    t = await _get_public(session, token)
    _check_unlocked(t, dl or x_download_token)
    f = await session.get(TransferFile, file_id)
    if not f or f.transfer_id != t.id:
        raise AppError(404, "not_found", "Archivo no encontrado")
    try:
        storage.check_available()
        cipher = _cipher(f)
        fh = storage.open_for_download(t.id, f.id)
    except (storage.StorageUnavailable, FileNotFoundError, OSError):
        raise AppError(503, "file_unavailable", "El archivo no está disponible temporalmente") from None

    rng = _parse_range(request.headers["range"], f.size) if "range" in request.headers else None
    # Solo cuenta como descarga el inicio del archivo; reanudar (Range con start > 0) no vuelve a contar.
    if rng is None or rng[0] == 0:
        try:
            await _count_download(session, t, "file")
        except AppError:
            fh.close()
            raise
    headers = {**SAFE_HEADERS, "Content-Disposition": _disposition(f.name), "Accept-Ranges": "bytes",
               "Content-Type": "application/octet-stream"}
    if settings.x_accel_enabled and cipher is None:  # nginx solo puede servir archivos heredados sin cifrar
        fh.close()
        h = {**headers, "X-Accel-Redirect": f"/_files/{t.id}/{f.id}.bin"}
        return Response(status_code=200, headers=h)
    if rng:
        start, end = rng
        headers.update({"Content-Range": f"bytes {start}-{end}/{f.size}", "Content-Length": str(end - start + 1)})
        return StreamingResponse(_iter_file(fh, cipher, f.size, start, end - start + 1), status_code=206,
                                 headers=headers)
    headers["Content-Length"] = str(f.size)
    return StreamingResponse(_iter_file(fh, cipher, f.size, 0, f.size), headers=headers)


@router.get("/{token}/zip")
async def download_zip(token: str, dl: str | None = None, x_download_token: str | None = Header(default=None),
                       session: AsyncSession = Depends(get_session)):
    t = await _get_public(session, token)
    _check_unlocked(t, dl or x_download_token)
    files = (await session.execute(select(TransferFile).where(TransferFile.transfer_id == t.id)
                                   .order_by(TransferFile.position))).scalars().all()
    handles = []
    try:
        storage.check_available()
        ciphers = [_cipher(f) for f in files]
        for f in files:
            handles.append((f, storage.open_for_download(t.id, f.id)))
    except (storage.StorageUnavailable, FileNotFoundError, OSError):
        for _, h in handles:
            h.close()
        raise AppError(503, "file_unavailable", "Los archivos no están disponibles temporalmente") from None
    try:
        await _count_download(session, t, "zip")
    except AppError:
        for _, h in handles:
            h.close()
        raise
    modified = aware(t.completed_at) or utcnow()

    async def member_chunks(f, fh, cipher):
        try:
            async for data in _read_chunks(fh, cipher, f.size):
                yield data
        finally:
            fh.close()

    async def members():
        for (f, fh), cipher in zip(handles, ciphers):
            yield f.relative_path, modified, 0o600, ZIP_64, member_chunks(f, fh, cipher)

    async def body():
        metrics.ACTIVE_DOWNLOADS.inc()
        try:
            async for chunk in async_stream_zip(members()):
                yield chunk
        finally:
            for _, h in handles:
                h.close()
            metrics.ACTIVE_DOWNLOADS.dec()

    name = re.sub(r"[^\w .-]", "_", t.title or "transfer")[:80] or "transfer"
    return StreamingResponse(body(), media_type="application/zip",
                             headers={**SAFE_HEADERS, "Content-Disposition": _disposition(f"{name}.zip")})
