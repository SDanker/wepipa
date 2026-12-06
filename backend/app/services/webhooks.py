import hashlib
import hmac
import ipaddress
import json
import socket
import time
from urllib.parse import urlparse

import httpx

from .. import crypto
from ..config import get_settings
from ..errors import AppError

settings = get_settings()


def check_url(url: str) -> None:
    """Rechaza esquemas no http(s) y destinos de red privada (SSRF), salvo WEBHOOK_ALLOW_PRIVATE=true."""
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise AppError(422, "invalid_webhook_url", "La URL debe ser http(s)")
    if settings.webhook_allow_private:
        return
    try:
        infos = socket.getaddrinfo(u.hostname, u.port or (443 if u.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise AppError(422, "invalid_webhook_url", "No se pudo resolver el host") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise AppError(422, "webhook_private_address", "Destino en red privada no permitido",
                           {"hint": "WEBHOOK_ALLOW_PRIVATE=true para n8n u otros servicios internos"})


def sign(secret: str, ts: int, body: bytes) -> str:
    return hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()


async def deliver(client: httpx.AsyncClient, wh, event, delivery_id: int) -> tuple[str, str]:
    check_url(wh.url)
    body = json.dumps({"id": event.id, "type": event.type, "created_at": event.ts.isoformat(),
                       "transfer_id": str(event.transfer_id) if event.transfer_id else None, "data": event.data},
                      separators=(",", ":")).encode()
    ts = int(time.time())
    try:
        r = await client.post(wh.url, content=body, timeout=10, follow_redirects=False, headers={
            "Content-Type": "application/json", "User-Agent": "Transfer-Webhook/1",
            "X-Transfer-Event": event.type, "X-Transfer-Delivery": str(delivery_id),
            "X-Transfer-Signature": f"t={ts},v1={sign(crypto.unseal(wh.secret, "webhook"), ts, body)}"})
    except httpx.HTTPError as exc:
        return "retry", type(exc).__name__
    if 200 <= r.status_code < 300:
        return "ok", ""
    if r.status_code in (408, 429) or r.status_code >= 500:
        return "retry", str(r.status_code)
    return "fail", str(r.status_code)
