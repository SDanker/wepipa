"""Cliente mínimo del protocolo INSTREAM de clamd (sin dependencias)."""
import asyncio
import struct
from pathlib import Path

from ..config import get_settings

settings = get_settings()
CHUNK = 1024 * 1024


async def scan_file(path: Path, cipher=None, size: int | None = None) -> tuple[bool, str]:
    """(limpio, detalle). Lanza OSError si clamd no responde: el llamador decide (fail-closed).
    Con `cipher` (crypto.FileCipher) el .bin se descifra en memoria: clamd recibe el contenido original."""
    reader, writer = await asyncio.wait_for(asyncio.open_connection(settings.clamav_host, settings.clamav_port), 10)
    try:
        writer.write(b"zINSTREAM\0")
        with open(path, "rb") as f:
            pos = 0
            while True:
                if cipher is None:
                    chunk = await asyncio.to_thread(f.read, CHUNK)
                else:
                    chunk = await asyncio.to_thread(cipher.read, f, pos, CHUNK, size)
                if not chunk:
                    break
                pos += len(chunk)
                writer.write(struct.pack(">I", len(chunk)) + chunk)
                await writer.drain()
        writer.write(struct.pack(">I", 0))
        await writer.drain()
        resp = (await asyncio.wait_for(reader.read(1024), 600)).rstrip(b"\0\n").decode(errors="replace")
    finally:
        writer.close()
    if resp.endswith("OK"):
        return True, ""
    if resp.endswith("FOUND"):
        return False, resp.split(":", 1)[-1].replace("FOUND", "").strip()
    raise OSError(f"clamd: {resp}")
