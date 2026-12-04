from tests.conftest import make_transfer  # noqa: F401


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


async def test_logout_and_account_deletion(client, admin):
    await client.post("/api/v1/admin/users", headers=admin, json={"email": "d@example.com", "password": "delete-me-please"})
    login = (await client.post("/api/v1/auth/login", json={"email": "d@example.com", "password": "delete-me-please"})).json()
    h = {"Authorization": f"Bearer {login['access_token']}"}
    t = await make_transfer(client, h, [("a", b"hello")])
    assert (await client.post("/api/v1/me/delete", headers=h, json={"password": "wrong"})).status_code == 403
    assert (await client.post("/api/v1/me/delete", headers=h, json={"password": "delete-me-please"})).status_code == 204
    assert (await client.get("/api/v1/me", headers=h)).status_code == 401
    from tests.conftest import STORAGE
    assert not (STORAGE / "objects" / t["id"]).exists()
    assert (await client.post("/api/v1/auth/login", json={"email": "d@example.com", "password": "delete-me-please"})).status_code == 401


async def test_sole_admin_cannot_delete_self(client, admin):
    r = await client.post("/api/v1/me/delete", headers=admin, json={"password": "admin-password-123"})
    assert r.status_code == 409


async def test_public_config_and_health(client):
    c = (await client.get("/api/v1/config")).json()
    assert c["features"]["guest_uploads"] is False and c["expiration"]["max_days"] == 30
    assert (await client.get("/health/live")).status_code == 200
    assert (await client.get("/health/ready")).status_code == 200
    assert b"transfer_storage_max_bytes" in (await client.get("/metrics")).content
