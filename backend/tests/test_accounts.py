import datetime as dt

import pyotp
from sqlalchemy import text

from app.db import engine
from tests.conftest import make_transfer


async def outbox():
    async with engine.begin() as c:
        return (await c.execute(text("SELECT to_addr, subject, body FROM email_outbox ORDER BY id"))).all()


def token_from(body: str) -> str:
    return body.split("token=")[1].split()[0]


async def test_2fa_flow_with_recovery_code(client, admin):
    setup = (await client.post("/api/v1/auth/2fa/setup", headers=admin)).json()
    totp = pyotp.TOTP(setup["secret"])
    assert (await client.post("/api/v1/auth/2fa/enable", headers=admin, json={"code": "000000"})).status_code == 422
    code = totp.now()  # un único código: evita falsos fallos si cambia el intervalo de 30 s durante la prueba
    codes = (await client.post("/api/v1/auth/2fa/enable", headers=admin, json={"code": code})).json()["recovery_codes"]
    cred = {"email": "admin@example.com", "password": "admin-password-123"}
    r = await client.post("/api/v1/auth/login", json=cred)
    assert r.status_code == 401 and r.json()["error"]["code"] == "mfa_required"
    assert (await client.post("/api/v1/auth/login", json={**cred, "totp_code": "123456"})).status_code == 401
    # el mismo código TOTP no se puede reutilizar (replay) dentro de su intervalo
    assert (await client.post("/api/v1/auth/login", json={**cred, "totp_code": code})).status_code == 401
    # código de recuperación: funciona una sola vez
    assert (await client.post("/api/v1/auth/login", json={**cred, "totp_code": codes[0]})).status_code == 200
    assert (await client.post("/api/v1/auth/login", json={**cred, "totp_code": codes[0]})).status_code == 401


async def test_password_reset_flow_revokes_sessions(client, admin):
    assert (await client.post("/api/v1/auth/forgot-password", json={"email": "nobody@example.com"})).status_code == 204
    assert await outbox() == []  # no revela existencia
    assert (await client.post("/api/v1/auth/forgot-password", json={"email": "admin@example.com"})).status_code == 204
    (to, subject, body), = await outbox()
    tok = token_from(body)
    assert (await client.post("/api/v1/auth/reset-password", json={"token": tok, "password": "short"})).status_code == 422
    assert (await client.post("/api/v1/auth/reset-password", json={"token": tok, "password": "brand-new-password"})).status_code == 204
    assert (await client.post("/api/v1/auth/reset-password", json={"token": tok, "password": "another-password-1"})).status_code == 400
    assert (await client.get("/api/v1/me", headers=admin)).status_code == 401   # sesiones revocadas
    assert (await client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "brand-new-password"})).status_code == 200


async def test_email_verification_required_blocks_transfers(client, admin):
    await client.put("/api/v1/admin/settings", headers=admin, json={"registration_mode": "open", "require_email_verification": True})
    reg = await client.post("/api/v1/auth/register", json={"email": "v@example.com", "password": "long-enough-pass"})
    h = {"Authorization": f"Bearer {reg.json()['access_token']}"}
    r = await client.post("/api/v1/transfers", headers=h, json={"files": [{"name": "a", "size": 1}]})
    assert r.status_code == 403 and r.json()["error"]["code"] == "email_not_verified"
    (_, _, body), = await outbox()
    assert (await client.post("/api/v1/auth/verify-email", json={"token": token_from(body)})).status_code == 204
    r = await client.post("/api/v1/transfers", headers=h, json={"files": [{"name": "a", "size": 1}]})
    assert r.status_code == 201


async def test_web_login_uses_httponly_cookie_only(client, admin):
    r = await client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "admin-password-123", "platform": "web"})
    assert "refresh_token" not in r.json()
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=strict" in sc and "path=/api/v1/auth" in sc
    r2 = await client.post("/api/v1/auth/refresh", json={})   # el cliente conserva la cookie
    assert r2.status_code == 200 and "refresh_token" not in r2.json() and "access_token" in r2.json()


async def test_recipient_email_and_download_notification(client, user):
    from tests.conftest import token_of
    t = await make_transfer(client, user, [("a", b"hello")], recipient_email="dest@example.com",
                            sender_email="me@example.com", notify_on_download=True, title="Fotos")
    rows = await outbox()
    assert rows[0][0] == "dest@example.com" and t["public_url"] in rows[0][2]
    fid = (await client.get(f"/api/v1/d/{token_of(t)}")).json()["files"][0]["id"]
    await client.get(f"/api/v1/d/{token_of(t)}/files/{fid}")
    assert [r[0] for r in await outbox()] == ["dest@example.com", "me@example.com"]


async def test_outbox_worker_retries_and_marks_sent(client, monkeypatch):
    from app.services import mail
    await client.post("/api/v1/auth/forgot-password", json={"email": "admin@example.com"})
    monkeypatch.setattr(mail.settings, "smtp_host", "smtp.invalid")
    calls = []
    async def fake(row):
        calls.append(row.to_addr)
        if len(calls) == 1:
            raise OSError("down")
    monkeypatch.setattr(mail, "_send", fake)
    assert (await mail.process_outbox())["sent"] == 0
    async with engine.begin() as c:
        await c.execute(text("UPDATE email_outbox SET next_attempt_at = now()"))
    assert (await mail.process_outbox())["sent"] == 1
    async with engine.begin() as c:
        row = (await c.execute(text("SELECT status, attempts, body FROM email_outbox"))).one()
    assert row[0] == "sent" and row[1] == 1 and "eliminado" in row[2]


async def test_aasa_and_min_app_version(client, user, admin, monkeypatch):
    from app.routers import system
    monkeypatch.setattr(system.settings, "apple_team_id", "ABCDE12345")
    monkeypatch.setattr(system.settings, "ios_bundle_ids", "com.example.app, com.example.app.dev")
    r = await client.get("/.well-known/apple-app-site-association")
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/json")
    d = r.json()["applinks"]["details"][0]
    assert d["appIDs"] == ["ABCDE12345.com.example.app", "ABCDE12345.com.example.app.dev"] and d["components"][0]["/"] == "/d/*"
    await client.put("/api/v1/admin/settings", headers=admin, json={"min_app_version": "1.2.0"})
    body = {"files": [{"name": "a", "size": 1}]}
    old = await client.post("/api/v1/transfers", headers={**user, "X-Client-Platform": "ios", "X-App-Version": "1.1.9"}, json=body)
    assert old.status_code == 426 and old.json()["error"]["code"] == "app_update_required"
    ok = await client.post("/api/v1/transfers", headers={**user, "X-Client-Platform": "ios", "X-App-Version": "1.2.0"}, json=body)
    assert ok.status_code == 201
