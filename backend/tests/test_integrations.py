import asyncio
import hashlib
import hmac
import json
import struct

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import text

from app import notifier
from app.config import get_settings
from app.db import engine
from app.services import cleanup, push, webhooks
from tests.conftest import STORAGE, make_transfer, token_of

S = get_settings()
TOKEN = "ab" * 32


async def sql(q, **p):
    async with engine.begin() as c:
        r = await c.execute(text(q), p)
        return r.all() if r.returns_rows else []


@pytest.fixture
def apns(tmp_path, monkeypatch):
    key = ec.generate_private_key(ec.SECP256R1())
    p = tmp_path / "k.p8"
    p.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    for k, v in dict(apns_key_path=str(p), apns_key_id="KEYID12345", apns_team_id="TEAM123456", apns_bundle_id="com.example.app").items():
        monkeypatch.setattr(push.settings, k, v)
    calls = []
    state = {"status": 200, "reason": None}

    def handler(req: httpx.Request):
        calls.append(req)
        body = {"reason": state["reason"]} if state["reason"] else {}
        return httpx.Response(state["status"], json=body)
    notifier.apns._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    notifier.apns._jwt = None
    yield calls, state
    notifier.apns._client = None


async def run_notifier():
    async with httpx.AsyncClient() as c:
        await notifier.fan_out()
        return await notifier.send_pending(c)


async def register(client, user, token=TOKEN, env="sandbox"):
    r = await client.post("/api/v1/devices", headers=user, json={"token": token, "environment": env, "lang": "es"})
    assert r.status_code == 201, r.text


async def test_push_on_complete_is_private_and_correct(client, user, apns):
    calls, _ = apns
    await register(client, user)
    await make_transfer(client, user, [("secreto-confidencial.pdf", b"x")], title="Contrato privado")
    out = await run_notifier()
    assert out["sent"] == 1
    req = calls[0]
    assert req.url.host == "api.sandbox.push.apple.com" and req.url.path == f"/3/device/{TOKEN}"
    assert req.headers["apns-topic"] == "com.example.app" and req.headers["authorization"].startswith("bearer ")
    body = req.content.decode()
    assert "secreto" not in body and "Contrato" not in body and "http" not in body   # sin datos privados ni enlaces
    assert json.loads(body)["type"] == "transfer.created"


async def test_invalid_token_removed_and_transient_retried(client, user, apns):
    calls, state = apns
    await register(client, user)
    await make_transfer(client, user, [("a", b"x")])
    state.update(status=503, reason=None)
    out = await run_notifier()
    assert out["retry"] == 1 and (await sql("SELECT count(*) FROM devices"))[0][0] == 1
    await sql("UPDATE deliveries SET next_attempt_at = now()")
    state.update(status=410, reason="Unregistered")
    out = await run_notifier()
    assert out["failed"] == 1 and (await sql("SELECT count(*) FROM devices"))[0][0] == 0   # token inválido eliminado


async def test_preferences_disable_category(client, user, apns):
    await register(client, user)
    assert (await client.put("/api/v1/notifications/prefs", headers=user, json={"complete": False})).status_code == 200
    assert (await client.put("/api/v1/notifications/prefs", headers=user, json={"bogus": True})).status_code == 422
    await make_transfer(client, user, [("a", b"x")])
    assert (await run_notifier())["sent"] == 0
    inbox = (await client.get("/api/v1/notifications", headers=user)).json()
    assert inbox[0]["type"] == "transfer.created"       # sigue en la pestaña Actividad


async def test_logout_removes_device_from_session(client, user):
    await register(client, user)
    assert (await client.post("/api/v1/auth/logout", headers=user)).status_code == 204
    assert (await sql("SELECT count(*) FROM devices"))[0][0] == 0


async def test_download_and_received_events_and_listing(client, user, admin):
    await client.post("/api/v1/admin/users", headers=admin, json={"email": "dest@example.com", "password": "dest-password-12"})
    t = await make_transfer(client, user, [("a", b"hola")], recipient_email="dest@example.com")
    fid = (await client.get(f"/api/v1/d/{token_of(t)}")).json()["files"][0]["id"]
    await client.get(f"/api/v1/d/{token_of(t)}/files/{fid}")
    types = sorted(r[0] for r in await sql("SELECT type FROM events"))
    assert types == ["transfer.created", "transfer.downloaded", "transfer.received"]
    login = await client.post("/api/v1/auth/login", json={"email": "dest@example.com", "password": "dest-password-12"})
    dh = {"Authorization": f"Bearer {login.json()['access_token']}"}
    rec = (await client.get("/api/v1/transfers?role=received", headers=dh)).json()
    assert rec["total"] == 1 and rec["items"][0]["id"] == t["id"]


# ---------------- webhooks ----------------

async def test_webhook_ssrf_blocked_by_default(client, admin):
    r = await client.post("/api/v1/admin/webhooks", headers=admin, json={"name": "x", "url": "http://127.0.0.1:5678/hook"})
    assert r.status_code == 422 and r.json()["error"]["code"] == "webhook_private_address"
    assert (await client.post("/api/v1/admin/webhooks", headers=admin, json={"name": "x", "url": "ftp://example.com/x"})).status_code == 422


async def test_webhook_signed_delivery_and_retry(client, user, admin, monkeypatch):
    monkeypatch.setattr(webhooks.settings, "webhook_allow_private", True)
    wh = (await client.post("/api/v1/admin/webhooks", headers=admin, json={"name": "n8n", "url": "http://n8n.local/hook", "events": ["transfer.created"]})).json()
    got = []
    mode = {"status": 500}

    def handler(req):
        got.append(req)
        return httpx.Response(mode["status"])
    await make_transfer(client, user, [("a", b"x")], title="T1")
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        await notifier.fan_out()
        assert (await notifier.send_pending(c))["retry"] == 1
        await sql("UPDATE deliveries SET next_attempt_at = now()")
        mode["status"] = 200
        assert (await notifier.send_pending(c))["sent"] == 1
    req = got[-1]
    ts, sig = [p.split("=")[1] for p in req.headers["x-transfer-signature"].split(",")]
    expect = hmac.new(wh["secret"].encode(), f"{ts}.".encode() + req.content, hashlib.sha256).hexdigest()
    assert sig == expect                      # firma HMAC verificable por el receptor
    assert json.loads(req.content)["type"] == "transfer.created"
    assert req.headers["x-transfer-event"] == "transfer.created"
    assert "secret" not in (await client.get("/api/v1/admin/webhooks", headers=admin)).json()[0]


async def test_webhook_event_filter(client, user, admin, monkeypatch):
    monkeypatch.setattr(webhooks.settings, "webhook_allow_private", True)
    await client.post("/api/v1/admin/webhooks", headers=admin, json={"name": "n", "url": "http://n8n.local/h", "events": ["transfer.expired"]})
    await make_transfer(client, user, [("a", b"x")])
    await notifier.fan_out()
    assert (await sql("SELECT count(*) FROM deliveries"))[0][0] == 0


# ---------------- API keys ----------------

async def test_api_key_scopes_ratelimit_and_revocation(client, user, monkeypatch):
    k = (await client.post("/api/v1/api-keys", headers=user, json={"name": "n8n", "scopes": ["transfers:write"], "rate_limit_per_minute": 3})).json()
    h = {"Authorization": f"Bearer {k['key']}"}
    assert (await client.get("/api/v1/transfers", headers=h)).status_code == 403          # sin transfers:read
    monkeypatch.setattr("app.deps.settings.rate_limit_enabled", True)
    r = await client.post("/api/v1/transfers", headers=h, json={"files": [{"name": "a", "size": 1}]})
    assert r.status_code == 201
    assert (await client.get("/api/v1/me", headers=h)).status_code == 403                   # nunca cuenta/auth
    assert (await client.post("/api/v1/api-keys", headers=h, json={"name": "x", "scopes": ["transfers:read"]})).status_code == 403
    assert (await client.get("/api/v1/admin/storage", headers=h)).status_code == 403
    codes = [(await client.post("/api/v1/transfers", headers=h, json={"files": [{"name": "a", "size": 1}]})).status_code for _ in range(3)]
    assert 429 in codes                                                                       # límite de uso por clave
    monkeypatch.setattr("app.deps.settings.rate_limit_enabled", False)
    assert (await client.delete(f"/api/v1/api-keys/{k['id']}", headers=user)).status_code == 204
    r = await client.post("/api/v1/transfers", headers=h, json={"files": [{"name": "a", "size": 1}]})
    assert r.status_code == 401 and r.json()["error"]["code"] == "invalid_api_key"
    listed = (await client.get("/api/v1/api-keys", headers=user)).json()
    assert "key" not in listed[0] and listed[0]["revoked"] is True


async def test_api_key_cannot_exceed_owner_privileges(client, user, admin):
    r = await client.post("/api/v1/api-keys", headers=user, json={"name": "x", "scopes": ["admin:read"]})
    assert r.status_code == 422
    k = (await client.post("/api/v1/api-keys", headers=admin, json={"name": "mon", "scopes": ["admin:read"]})).json()
    assert (await client.get("/api/v1/admin/storage", headers={"Authorization": f"Bearer {k['key']}"})).status_code == 200
    assert (await client.post("/api/v1/admin/cleanup/run", headers={"Authorization": f"Bearer {k['key']}"})).status_code == 403


# ---------------- alertas operativas ----------------

async def test_expiring_notice_once(client, user):
    t = await make_transfer(client, user, [("a", b"x")])
    await sql("UPDATE transfers SET expires_at = now() + interval '1 hour'")
    from app.deps import get_redis
    await notifier.housekeeping(get_redis())
    await notifier.housekeeping(get_redis())
    assert (await sql("SELECT count(*) FROM events WHERE type='transfer.expiring'"))[0][0] == 1


async def test_storage_level_event_for_admins(client, user, admin):
    await sql("UPDATE storage_state SET used_bytes = 90000")      # 90 % de la cuota de 100000
    await cleanup.run_cleanup()
    await cleanup.run_cleanup()
    rows = await sql("SELECT data, admin FROM events WHERE type='storage.level'")
    assert len(rows) == 1 and rows[0][1] is True and rows[0][0]["level"] == "high"
    inbox = (await client.get("/api/v1/notifications", headers=admin)).json()
    assert inbox[0]["type"] == "storage.level"
    assert (await client.get("/api/v1/notifications", headers=user)).json() == []   # usuarios normales no lo ven


async def test_worker_failure_alert_debounced(client, admin):
    from app.deps import get_redis
    r = get_redis()
    await r.hset("worker:status", mapping={"last_run_ts": 1, "ok": 0, "last_error": "boom"})
    await notifier.housekeeping(r)
    await notifier.housekeeping(r)
    assert (await sql("SELECT count(*) FROM events WHERE type='worker.failure'"))[0][0] == 1
    await notifier.fan_out()
    assert (await sql("SELECT count(*) FROM email_outbox WHERE subject LIKE 'Fallo%'"))[0][0] == 1  # admin recibe correo


async def test_telegram_for_admin_events(client, admin, monkeypatch):
    monkeypatch.setattr(notifier.settings, "telegram_bot_token", "123:abc")
    monkeypatch.setattr(notifier.settings, "telegram_chat_id", "42")
    seen = []
    def handler(req):
        seen.append(req); return httpx.Response(200)
    await sql("INSERT INTO events (ts, type, admin, data) VALUES (now(), 'storage.unavailable', true, '{}')")
    await notifier.fan_out()
    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
        assert (await notifier.send_pending(c))["sent"] == 1
    assert "bot123:abc/sendMessage" in str(seen[0].url) and json.loads(seen[0].content)["chat_id"] == "42"


# ---------------- denuncias y antivirus ----------------

async def test_abuse_report_flow(client, user, admin):
    t = await make_transfer(client, user, [("a", b"x")])
    assert (await client.post(f"/api/v1/d/{token_of(t)}/report", json={"reason": "bogus"})).status_code == 422
    assert (await client.post(f"/api/v1/d/{token_of(t)}/report", json={"reason": "malware", "details": "virus"})).status_code == 201
    rep = (await client.get("/api/v1/admin/reports", headers=admin)).json()
    assert len(rep) == 1
    assert (await client.post(f"/api/v1/admin/reports/{rep[0]['id']}/resolve", headers=admin, json={"action": "delete_transfer"})).status_code == 204
    assert (await client.get(f"/api/v1/d/{token_of(t)}")).status_code == 410
    assert not (STORAGE / "objects" / t["id"]).exists()


async def fake_clamd(verdict: bytes):
    async def handle(reader, writer):
        assert await reader.readexactly(10) == b"zINSTREAM\0"
        total = 0
        while True:
            n = struct.unpack(">I", await reader.readexactly(4))[0]
            if n == 0:
                break
            total += len(await reader.readexactly(n))
        writer.write(verdict + b"\0"); await writer.drain(); writer.close()
    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


@pytest.mark.parametrize("verdict,expected", [(b"stream: OK", 200), (b"stream: Eicar-Test-Signature FOUND", 422)])
async def test_clamav_scan_blocks_infected(client, user, monkeypatch, verdict, expected):
    from app.services import clamav
    server, port = await fake_clamd(verdict)
    monkeypatch.setattr(S, "clamav_enabled", True)
    monkeypatch.setattr(clamav.settings, "clamav_host", "127.0.0.1")
    monkeypatch.setattr(clamav.settings, "clamav_port", port)
    body = {"files": [{"name": "a.bin", "size": 5}]}
    t = (await client.post("/api/v1/transfers", headers=user, json=body)).json()
    mt = {"X-Manage-Token": t["manage_token"]}
    await client.put(f"/api/v1/uploads/{t['files'][0]['id']}", headers={**mt, "Upload-Offset": "0"}, content=b"12345")
    r = await client.post(f"/api/v1/transfers/{t['id']}/complete", headers=mt)
    assert r.status_code == expected
    if expected == 422:
        assert r.json()["error"]["code"] == "malware_detected" and not (STORAGE / "objects" / t["id"]).exists()
        assert (await sql("SELECT used_bytes, reserved_bytes FROM storage_state"))[0] == (0, 0)
    server.close()


async def test_clamav_unreachable_fails_closed(client, user, monkeypatch):
    from app.services import clamav
    monkeypatch.setattr(S, "clamav_enabled", True)
    monkeypatch.setattr(clamav.settings, "clamav_host", "127.0.0.1")
    monkeypatch.setattr(clamav.settings, "clamav_port", 1)
    t = (await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "a", "size": 1}]})).json()
    mt = {"X-Manage-Token": t["manage_token"]}
    await client.put(f"/api/v1/uploads/{t['files'][0]['id']}", headers={**mt, "Upload-Offset": "0"}, content=b"1")
    r = await client.post(f"/api/v1/transfers/{t['id']}/complete", headers=mt)
    assert r.status_code == 503 and r.json()["error"]["code"] == "antivirus_unavailable"
