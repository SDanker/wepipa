import asyncio
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import text

from app.db import engine
from tests.conftest import make_transfer  # noqa: F401


async def test_registration_invitation_is_admin_only_and_single_use(client, admin, user):
    create_path = "/api/v1/admin/invitations"
    accept_path = "/api/v1/auth/accept-invitation"
    assert (await client.post(create_path)).status_code == 401
    assert (await client.post(create_path, headers=user)).status_code == 403
    invitation = await client.post(create_path, headers=admin)
    assert invitation.status_code == 201
    link = urlsplit(invitation.json()["url"])
    assert link.path == "/register"
    token = parse_qs(link.query)["invite"][0]
    password = "invited-password-123"

    duplicate = await client.post(accept_path, json={"token": token, "email": "u@example.com", "password": password})
    assert duplicate.status_code == 409

    responses = await asyncio.gather(*(
        client.post(accept_path, json={"token": token, "email": email, "password": password, "role": "admin"})
        for email in ("invitee@example.com", "second@example.com")
    ))
    assert sorted(r.status_code for r in responses) == [201, 400]
    rejected = next(r for r in responses if r.status_code == 400)
    assert rejected.json()["error"]["code"] == "invalid_invitation"
    created = next(r for r in responses if r.status_code == 201).json()["user"]
    assert created["role"] == "user" and created["email_verified"] is False
    assert (await client.post("/api/v1/auth/login", json={"email": created["email"], "password": password})).status_code == 200


async def test_expired_registration_invitation(client, admin):
    invitation = await client.post("/api/v1/admin/invitations", headers=admin)
    token = parse_qs(urlsplit(invitation.json()["url"]).query)["invite"][0]
    async with engine.begin() as connection:
        await connection.execute(text("UPDATE user_invitations SET expires_at = now() - interval '1 minute'"))
    response = await client.post("/api/v1/auth/accept-invitation", json={
        "token": token, "email": "expired@example.com", "password": "invited-password-123",
    })
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_invitation"


async def test_invitation_sets_quota_and_admin_can_change_it(client, admin):
    invalid = await client.post("/api/v1/admin/invitations", headers=admin, json={"quota_bytes": -1})
    assert invalid.status_code == 422
    invitation = await client.post("/api/v1/admin/invitations", headers=admin, json={"quota_bytes": 5000})
    assert invitation.status_code == 201 and invitation.json()["quota_bytes"] == 5000
    token = parse_qs(urlsplit(invitation.json()["url"]).query)["invite"][0]
    accepted = await client.post("/api/v1/auth/accept-invitation", json={
        "token": token, "email": "quota@example.com", "password": "invited-password-123", "quota_bytes": 1,
    })
    assert accepted.status_code == 201
    created = accepted.json()["user"]
    assert created["quota_bytes"] == 5000          # la cuota la fija la invitación, no quien se registra
    invited = {"Authorization": f"Bearer {accepted.json()['access_token']}"}
    over = await client.post("/api/v1/transfers", headers=invited, json={"files": [{"name": "a.bin", "size": 6000}]})
    assert over.status_code == 413 and over.json()["error"]["code"] == "user_quota_exceeded"

    changed = await client.patch(f"/api/v1/admin/users/{created['id']}", headers=admin, json={"quota_bytes": 10000})
    assert changed.status_code == 200 and changed.json()["quota_bytes"] == 10000
    await make_transfer(client, invited, [("a.bin", b"x" * 6000)])
    listed = next(u for u in (await client.get("/api/v1/admin/users", headers=admin)).json() if u["id"] == created["id"])
    assert listed["quota_bytes"] == 10000 and listed["used_bytes"] == 6000

    unlimited = await client.patch(f"/api/v1/admin/users/{created['id']}", headers=admin, json={"quota_bytes": None})
    assert unlimited.status_code == 200 and unlimited.json()["quota_bytes"] is None

    plain = await client.post("/api/v1/admin/invitations", headers=admin)
    assert plain.status_code == 201 and plain.json()["quota_bytes"] is None


async def test_register_closed_then_open(client, admin):
    body = {"email": "n@example.com", "password": "long-enough-pass"}
    assert (await client.post("/api/v1/auth/register", json=body)).status_code == 403
    await client.put("/api/v1/admin/settings", headers=admin, json={"registration_mode": "open"})
    r = await client.post("/api/v1/auth/register", json=body)
    assert r.status_code == 201 and r.json()["user"]["role"] == "user"
    assert (await client.post("/api/v1/auth/register", json=body)).status_code == 409
    short = await client.post("/api/v1/auth/register", json={"email": "z@example.com", "password": "short"})
    assert short.status_code == 422


async def test_login_wrong_password_and_refresh_rotation_reuse_detection(client, admin):
    assert (await client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "bad"})).status_code == 401
    login = (await client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "admin-password-123", "platform": "ios", "device_name": "iPhone"})).json()
    r1 = await client.post("/api/v1/auth/refresh", json={"refresh_token": login["refresh_token"]})
    assert r1.status_code == 200
    new = r1.json()
    # reutilizar el refresh anterior revoca toda la sesión
    reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": login["refresh_token"]})
    assert reuse.status_code == 401 and reuse.json()["error"]["code"] == "refresh_token_reused"
    assert (await client.post("/api/v1/auth/refresh", json={"refresh_token": new["refresh_token"]})).status_code == 401
    assert (await client.get("/api/v1/me", headers={"Authorization": f"Bearer {new['access_token']}"})).status_code == 401


async def test_sessions_list_and_remote_revoke(client, admin):
    other = (await client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "admin-password-123", "platform": "ios", "device_name": "iPad"})).json()
    sessions = (await client.get("/api/v1/auth/sessions", headers=admin)).json()
    ipad = next(s for s in sessions if s["device_name"] == "iPad")
    assert (await client.delete(f"/api/v1/auth/sessions/{ipad['id']}", headers=admin)).status_code == 204
    assert (await client.get("/api/v1/me", headers={"Authorization": f"Bearer {other['access_token']}"})).status_code == 401


async def test_change_password_keeps_current_session_and_revokes_others(client, user):
    old_login = {"email": "u@example.com", "password": "user-password-123"}
    other = (await client.post("/api/v1/auth/login", json=old_login)).json()
    other_headers = {"Authorization": f"Bearer {other['access_token']}"}
    device = await client.post("/api/v1/devices", headers=other_headers, json={"token": "a" * 64})
    assert device.status_code == 201
    path = "/api/v1/auth/change-password"
    body = {"current_password": old_login["password"], "new_password": "replacement-password"}
    assert (await client.post(path, json=body)).status_code == 401
    incorrect = await client.post(path, headers=user, json={**body, "current_password": "wrong"})
    assert incorrect.status_code == 403 and incorrect.json()["error"]["code"] == "incorrect_current_password"
    assert (await client.post(path, headers=user, json={**body, "new_password": "short"})).status_code == 422
    assert (await client.get("/api/v1/me", headers=other_headers)).status_code == 200

    assert (await client.post(path, headers=user, json=body)).status_code == 204
    assert (await client.get("/api/v1/me", headers=user)).status_code == 200
    assert (await client.get("/api/v1/me", headers=other_headers)).status_code == 401
    assert (await client.get("/api/v1/devices", headers=user)).json() == []
    assert (await client.post("/api/v1/auth/login", json=old_login)).status_code == 401
    assert (await client.post("/api/v1/auth/login", json={**old_login, "password": body["new_password"]})).status_code == 200


async def test_normal_user_can_delete_own_account(client, admin, user):
    credentials = {"email": "u@example.com", "password": "user-password-123"}
    login = await client.post("/api/v1/auth/login", json={**credentials, "platform": "web"})
    assert login.status_code == 200
    assert login.json()["user"]["role"] == "user"
    assert "refresh_token" in client.cookies
    h = {"Authorization": f"Bearer {login.json()['access_token']}"}
    t = await make_transfer(client, h, [("a", b"hello")])
    assert (await client.post("/api/v1/me/delete", headers=h, json={"password": "wrong"})).status_code == 403
    assert (await client.post("/api/v1/me/delete", headers=h, json={"password": credentials["password"]})).status_code == 204
    assert "refresh_token" not in client.cookies
    assert (await client.get("/api/v1/me", headers=h)).status_code == 401
    assert (await client.get("/api/v1/me", headers=user)).status_code == 401
    assert (await client.get("/api/v1/me", headers=admin)).status_code == 200
    from tests.conftest import STORAGE
    assert not (STORAGE / "objects" / t["id"]).exists()
    assert (await client.post("/api/v1/auth/login", json=credentials)).status_code == 401


async def test_sole_admin_cannot_delete_self(client, admin):
    r = await client.post("/api/v1/me/delete", headers=admin, json={"password": "admin-password-123"})
    assert r.status_code == 409


async def test_admin_can_reset_password_and_delete_normal_user(client, admin, user):
    u = (await client.get("/api/v1/me", headers=user)).json()
    administrator = (await client.get("/api/v1/me", headers=admin)).json()
    path = f"/api/v1/admin/users/{u['id']}"
    transfer = await make_transfer(client, user, [("account-file", b"hello")])
    credentials = {"email": u["email"], "password": "admin-reset-password"}

    assert (await client.patch(path, headers=user, json={"password": credentials["password"]})).status_code == 403
    assert (await client.delete(path, headers=user)).status_code == 403
    assert (await client.delete(f"/api/v1/admin/users/{administrator['id']}", headers=admin)).status_code == 403

    assert (await client.patch(path, headers=admin, json={"password": credentials["password"]})).status_code == 200
    assert (await client.get("/api/v1/me", headers=user)).status_code == 401
    assert (await client.post("/api/v1/auth/login", json={**credentials, "password": "user-password-123"})).status_code == 401
    login = await client.post("/api/v1/auth/login", json=credentials)
    assert login.status_code == 200
    new_session = {"Authorization": f"Bearer {login.json()['access_token']}"}

    assert (await client.delete(path, headers=admin)).status_code == 204
    assert (await client.delete(path, headers=admin)).status_code == 404
    assert (await client.get("/api/v1/me", headers=new_session)).status_code == 401
    assert (await client.get("/api/v1/me", headers=admin)).status_code == 200
    from tests.conftest import STORAGE
    assert not (STORAGE / "objects" / transfer["id"]).exists()


async def test_public_config_and_health(client):
    c = (await client.get("/api/v1/config")).json()
    assert c["features"]["guest_uploads"] is False and c["expiration"]["max_days"] == 30
    assert (await client.get("/health/live")).status_code == 200
    assert (await client.get("/health/ready")).status_code == 200
    assert b"transfer_storage_max_bytes" in (await client.get("/metrics")).content
