"""Cifrado del servidor.

Claves
  Todas se derivan con HKDF-SHA256, una por propósito, de modo que ninguna se reutiliza:
  - raíz "secret" = SECRET_KEY: firma de JWT y HMAC de códigos de recuperación.
  - raíz "data"   = DATA_ENCRYPTION_KEY (o SECRET_KEY si no se define): datos cifrados en reposo.
  Perder o cambiar la raíz "data" deja ilegibles los archivos y secretos ya cifrados.

Archivos (ChaCha20: esta Raspberry Pi 4 no tiene AES por hardware)
  - Cada archivo tiene su propia clave aleatoria (DEK) guardada envuelta con la KEK en transfer_files.enc_key.
    Al eliminar una transferencia se borra la DEK: lo que quede en el disco ya no se puede descifrar.
  - Durante la carga (.part): ChaCha20 en modo flujo con una subclave de la DEK. Admite escribir en cualquier
    offset y truncar al reanudar, sin dejar nunca texto plano en el disco.
  - Al completar (.bin): segmentos de 64 KiB con ChaCha20-Poly1305 (AEAD). Nonce = índice del segmento y
    bandera de último segmento (detecta reordenamiento y truncado); AAD = id del archivo (detecta intercambios).

Campos de la base de datos
  seal()/unseal(): ChaCha20-Poly1305 con prefijo "enc:v1:". unseal() devuelve tal cual los valores heredados
  sin prefijo, que la migración 0005 vuelve a guardar cifrados.
"""
import base64
import functools
import hashlib
import hmac
import os
import struct
import uuid
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .config import get_settings

SEG = 64 * 1024          # texto plano por segmento
TAG = 16                 # etiqueta Poly1305
ENC_SEG = SEG + TAG
FIELD_PREFIX = "enc:v1:"
KEY_PREFIX = "v1:"
_STREAM_SPAN = (1 << 32) * 64  # bytes cubiertos por el contador de 32 bits de ChaCha20 con un mismo nonce


class DecryptionError(OSError):
    """Datos cifrados alterados, truncados o con una clave incorrecta."""


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _hkdf(ikm: bytes, info: str) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"wepipa/v1", info=info.encode()).derive(ikm)


@functools.lru_cache
def derive(purpose: str, root: str = "data") -> bytes:
    s = get_settings()
    material = s.data_encryption_key if root == "data" and s.data_encryption_key else s.secret_key
    return _hkdf(material.encode(), f"{root}:{purpose}")


# ---------------------------------------------------------------- campos de la base de datos

def seal(value: str | None, purpose: str) -> str | None:
    if value is None:
        return None
    nonce = os.urandom(12)
    ct = ChaCha20Poly1305(derive(f"field:{purpose}")).encrypt(nonce, value.encode(), purpose.encode())
    return FIELD_PREFIX + _b64e(nonce + ct)


def unseal(value: str | None, purpose: str) -> str | None:
    if value is None or not value.startswith(FIELD_PREFIX):
        return value  # valor heredado en texto plano
    raw = _b64d(value[len(FIELD_PREFIX):])
    try:
        return ChaCha20Poly1305(derive(f"field:{purpose}")).decrypt(raw[:12], raw[12:], purpose.encode()).decode()
    except InvalidTag as exc:
        raise DecryptionError(f"no se pudo descifrar el campo {purpose}") from exc


def keyed_hash(value: str, purpose: str) -> str:
    """HMAC-SHA256 con clave del servidor: un volcado de la BD no permite probar valores por fuerza bruta."""
    return hmac.new(derive(purpose, root="secret"), value.encode(), hashlib.sha256).hexdigest()


# ---------------------------------------------------------------- archivos

def _dek_aad(file_id: uuid.UUID) -> bytes:
    return b"file-dek:" + file_id.bytes


def new_file_key(file_id: uuid.UUID) -> str:
    """Genera la DEK de un archivo y la devuelve envuelta (para transfer_files.enc_key)."""
    nonce = os.urandom(12)
    wrapped = ChaCha20Poly1305(derive("file-kek")).encrypt(nonce, os.urandom(32), _dek_aad(file_id))
    return KEY_PREFIX + _b64e(nonce + wrapped)


def encrypted_size(size: int) -> int:
    return size + -(-size // SEG) * TAG


class FileCipher:
    def __init__(self, wrapped_key: str, file_id: uuid.UUID):
        if not wrapped_key.startswith(KEY_PREFIX):
            raise DecryptionError("versión de clave desconocida")
        raw = _b64d(wrapped_key[len(KEY_PREFIX):])
        try:
            dek = ChaCha20Poly1305(derive("file-kek")).decrypt(raw[:12], raw[12:], _dek_aad(file_id))
        except InvalidTag as exc:
            raise DecryptionError("no se pudo descifrar la clave del archivo") from exc
        self._aead = ChaCha20Poly1305(dek)
        self._stream_key = _hkdf(dek, "part-stream")
        self._aad = file_id.bytes

    # ---- .part: flujo posicionable

    def stream_xor(self, data: bytes, offset: int) -> bytes:
        """Cifra/descifra `data` situado en `offset` del archivo (la misma operación en ambos sentidos)."""
        out = bytearray()
        pos = 0
        while pos < len(data):
            o = offset + pos
            span, within = divmod(o, _STREAM_SPAN)
            n = min(len(data) - pos, _STREAM_SPAN - within)
            block, skip = divmod(within, 64)
            nonce = struct.pack("<I", block) + struct.pack(">Q", span) + b"\0\0\0\0"
            enc = Cipher(algorithms.ChaCha20(self._stream_key, nonce), mode=None).encryptor()
            enc.update(b"\0" * skip)
            out += enc.update(data[pos:pos + n])
            pos += n
        return bytes(out)

    # ---- .bin: segmentos autenticados

    def _nonce(self, idx: int, last: bool) -> bytes:
        return struct.pack(">QI", idx, 1 if last else 0)

    def seal_part(self, part: Path, dest: Path, size: int) -> str:
        """Convierte el .part (flujo) en el .bin final (segmentos AEAD) sin escribir texto plano.
        Devuelve el SHA-256 del contenido original. Lanza DecryptionError si el tamaño no coincide."""
        nseg = -(-size // SEG)
        h = hashlib.sha256()
        fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o640)
        try:
            with open(part, "rb") as src, os.fdopen(fd, "wb") as out:
                if os.fstat(src.fileno()).st_size != size:
                    raise DecryptionError("tamaño del archivo cargado incorrecto")
                for idx in range(nseg):
                    plain = self.stream_xor(src.read(SEG), idx * SEG)
                    h.update(plain)
                    out.write(self._aead.encrypt(self._nonce(idx, idx == nseg - 1), plain, self._aad))
                out.flush()
                os.fsync(out.fileno())
        except BaseException:
            dest.unlink(missing_ok=True)
            raise
        return h.hexdigest()

    def read(self, fh, pos: int, n: int, size: int) -> bytes:
        """Lee y verifica [pos, pos+n) del contenido original desde un .bin abierto."""
        if n <= 0 or pos >= size:
            return b""
        n = min(n, size - pos)
        nseg = -(-size // SEG)
        first, last = pos // SEG, (pos + n - 1) // SEG
        fh.seek(first * ENC_SEG)
        raw = fh.read((last - first + 1) * ENC_SEG)
        out = bytearray()
        for i, idx in enumerate(range(first, last + 1)):
            ct = raw[i * ENC_SEG:(i + 1) * ENC_SEG]
            try:
                out += self._aead.decrypt(self._nonce(idx, idx == nseg - 1), ct, self._aad)
            except InvalidTag as exc:
                raise DecryptionError(f"segmento {idx} alterado o truncado") from exc
        start = pos - first * SEG
        if len(out) < start + n:
            raise DecryptionError("archivo cifrado truncado")
        return bytes(out[start:start + n])

    def sha256(self, path: Path, size: int) -> str:
        """SHA-256 del contenido original de un .bin; verifica además todos los segmentos."""
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            if os.fstat(fh.fileno()).st_size != encrypted_size(size):
                raise DecryptionError("tamaño cifrado incorrecto")
            for pos in range(0, size, SEG * 16):
                h.update(self.read(fh, pos, SEG * 16, size))
        return h.hexdigest()
