"""Cliente mínimo del protocolo INSTREAM de clamd (sin dependencias)."""
import asyncio
import struct
from pathlib import Path

from ..config import get_settings

settings = get_settings()


async def scan_file(path: Path) -> tuple[bool, str]:
    """(limpio, detalle). Lanza OSError si clamd no responde: el llamador decide (fail-closed)."""
    reader, writer = await asyncio.wait_for(asyncio.open_connection(settings.clamav_host, settings.clamav_port), 10)
    try:
        writer.write(b"zINSTREAM\0")
        loop = asyncio.get_running_loop()
        with open(path, "rb") as f:
            while True:
                chunk = await loop.run_in_executor(None, f.read, 1024 * 1024)
                if not chunk:
                    break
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
