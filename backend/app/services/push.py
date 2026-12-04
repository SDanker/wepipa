"""Cliente APNs (HTTP/2 + JWT ES256). Sin información privada en el payload: solo texto genérico e id."""
import logging
import time

import httpx
import jwt

from ..config import get_settings

settings = get_settings()
log = logging.getLogger("apns")

TEXT = {
    "es": {
        "transfer.created": ("Transferencia lista", "Su transferencia ya está disponible para compartir."),
        "transfer.failed": ("Error en la transferencia", "Una transferencia no pudo completarse."),
        "transfer.downloaded": ("Transferencia descargada", "Alguien descargó una de sus transferencias."),
        "transfer.expiring": ("Próxima a vencer", "Una de sus transferencias vencerá pronto."),
        "transfer.expired": ("Transferencia vencida", "Una de sus transferencias ha vencido."),
        "transfer.received": ("Nueva transferencia", "Recibió una nueva transferencia."),
        "transfer.deleted": ("Transferencia eliminada", "Una transferencia fue eliminada."),
        "storage.level": ("Almacenamiento", "El nivel de almacenamiento requiere atención."),
        "storage.unavailable": ("Error de almacenamiento", "El almacenamiento no está disponible."),
        "worker.failure": ("Fallo del worker", "El worker de limpieza dejó de responder."),
        "server.error": ("Problema del servidor", "Se detectó un problema en el servidor."),
    },
    "en": {
        "transfer.created": ("Transfer ready", "Your transfer is ready to share."),
        "transfer.failed": ("Transfer error", "A transfer could not be completed."),
        "transfer.downloaded": ("Transfer downloaded", "Someone downloaded one of your transfers."),
        "transfer.expiring": ("Expiring soon", "One of your transfers will expire soon."),
        "transfer.expired": ("Transfer expired", "One of your transfers has expired."),
        "transfer.received": ("New transfer", "You received a new transfer."),
        "transfer.deleted": ("Transfer deleted", "A transfer was deleted."),
        "storage.level": ("Storage", "Storage level needs attention."),
        "storage.unavailable": ("Storage error", "Storage is unavailable."),
        "worker.failure": ("Worker failure", "The cleanup worker stopped responding."),
        "server.error": ("Server problem", "A server problem was detected."),
    },
}


def build_payload(type_: str, lang: str, transfer_id: str | None) -> dict:
    title, body = TEXT.get(lang, TEXT["es"]).get(type_, TEXT["es"]["server.error"])
    p = {"aps": {"alert": {"title": title, "body": body}, "sound": "default", "thread-id": type_}, "type": type_}
    if transfer_id:
        p["tid"] = transfer_id
    return p


class Apns:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client
        self._jwt: tuple[str, float] | None = None
        self._key: str | None = None

    @property
    def configured(self) -> bool:
        return all([settings.apns_key_path, settings.apns_key_id, settings.apns_team_id, settings.apns_bundle_id])

    def _token(self) -> str:
        if self._jwt and time.time() - self._jwt[1] < 40 * 60:  # Apple exige renovar entre 20 y 60 min
            return self._jwt[0]
        if self._key is None:
            with open(settings.apns_key_path) as f:
                self._key = f.read()
        now = int(time.time())
        tok = jwt.encode({"iss": settings.apns_team_id, "iat": now}, self._key, "ES256",
                         headers={"kid": settings.apns_key_id})
        self._jwt = (tok, time.time())
        return tok

    async def send(self, device_token: str, environment: str, payload: dict) -> tuple[str, str]:
        """Devuelve (resultado, detalle): ok | invalid (borrar token) | retry | fail."""
        if not self.configured:
            return "fail", "apns_not_configured"
        host = "api.sandbox.push.apple.com" if environment == "sandbox" else "api.push.apple.com"
        client = self._client or httpx.AsyncClient(http2=True, timeout=15)
        try:
            r = await client.post(
                f"https://{host}/3/device/{device_token}", json=payload,
                headers={"authorization": f"bearer {self._token()}", "apns-topic": settings.apns_bundle_id,
                         "apns-push-type": "alert", "apns-priority": "10", "apns-expiration": str(int(time.time()) + 86400)})
        except httpx.HTTPError as exc:
            return "retry", f"{type(exc).__name__}"
        finally:
            if self._client is None:
                await client.aclose()
        if r.status_code == 200:
            return "ok", ""
        reason = ""
        try:
            reason = r.json().get("reason", "")
        except Exception:  # noqa: BLE001
            pass
        if r.status_code == 410 or reason in ("BadDeviceToken", "Unregistered", "DeviceTokenNotForTopic"):
            return "invalid", reason or str(r.status_code)
        if r.status_code in (429, 500, 502, 503, 504) or reason in ("ExpiredProviderToken", "InternalServerError"):
            if reason == "ExpiredProviderToken":
                self._jwt = None
            return "retry", reason or str(r.status_code)
        return "fail", f"{r.status_code} {reason}"
