import asyncio
import datetime as dt
import hashlib
import os
import zipfile
import io

import pytest
from sqlalchemy import text

from app import storage
from app.db import engine
from app.services import cleanup
from tests.conftest import STORAGE, make_transfer, token_of

DATA = os.urandom(70000)


async def sql(q, **p):
    async with engine.begin() as c:
        res = await c.execute(text(q), p)
        return res.all() if res.returns_rows else []


async def test_auth_required_and_guest_disabled(client):
    r = await client.post("/api/v1/transfers", json={"files": [{"name": "a", "size": 1}]})
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"


async def test_upload_download_roundtrip_with_range(client, user):
    t = await make_transfer(client, user, [("a.bin", DATA)], title="hola")
    tok = token_of(t)
    info = (await client.get(f"/api/v1/d/{tok}")).json()
    fid = info["files"][0]["id"]
    assert info["files"][0]["sha256"] == hashlib.sha256(DATA).hexdigest()
    full = await client.get(f"/api/v1/d/{tok}/files/{fid}")
    assert full.status_code == 200 and full.content == DATA
    assert "attachment" in full.headers["content-disposition"]
    part = await client.get(f"/api/v1/d/{tok}/files/{fid}", headers={"Range": "bytes=100-199"})
    assert part.status_code == 206 and part.content == DATA[100:200]
    assert part.headers["content-range"] == f"bytes 100-199/{len(DATA)}"
    suffix = await client.get(f"/api/v1/d/{tok}/files/{fid}", headers={"Range": "bytes=-50"})
    assert suffix.content == DATA[-50:]
    bad = await client.get(f"/api/v1/d/{tok}/files/{fid}", headers={"Range": f"bytes={len(DATA)}-"})
    assert bad.status_code == 416
    # reanudar (start>0) no cuenta como nueva descarga
    n = (await client.get(f"/api/v1/transfers/{t['id']}", headers=user)).json()["download_count"]
    assert n == 1


async def test_resume_and_offset_mismatch(client, user):
    r = await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "a", "size": 60000}]})
    t = r.json(); fid = t["files"][0]["id"]; mt = {"X-Manage-Token": t["manage_token"]}
    ok = await client.put(f"/api/v1/uploads/{fid}", headers={**mt, "Upload-Offset": "0"}, content=DATA[:20000])
    assert ok.status_code == 204 and ok.headers["upload-offset"] == "20000"
    wrong = await client.put(f"/api/v1/uploads/{fid}", headers={**mt, "Upload-Offset": "5000"}, content=b"x")
    assert wrong.status_code == 409 and wrong.headers["upload-offset"] == "20000"
    head = await client.head(f"/api/v1/uploads/{fid}", headers=mt)
    assert head.headers["upload-offset"] == "20000"
    # completar antes de tiempo falla
    inc = await client.post(f"/api/v1/transfers/{t['id']}/complete", headers=mt)
    assert inc.status_code == 409 and inc.json()["error"]["code"] == "upload_incomplete"
    # exceder el tamaño declarado
    big = await client.put(f"/api/v1/uploads/{fid}", headers={**mt, "Upload-Offset": "20000"}, content=b"x" * 45000)
    assert big.status_code == 413
    await client.put(f"/api/v1/uploads/{fid}", headers={**mt, "Upload-Offset": "20000"}, content=DATA[20000:60000])
    assert (await client.post(f"/api/v1/transfers/{t['id']}/complete", headers=mt)).status_code == 200


async def test_integrity_failure_resets_file(client, user):
    r = await client.post("/api/v1/transfers", headers=user,
                          json={"files": [{"name": "a", "size": 10, "sha256": "0" * 64}]})
    t = r.json(); mt = {"X-Manage-Token": t["manage_token"]}
    await client.put(f"/api/v1/uploads/{t['files'][0]['id']}", headers={**mt, "Upload-Offset": "0"}, content=b"0123456789")
    c = await client.post(f"/api/v1/transfers/{t['id']}/complete", headers=mt)
    assert c.status_code == 409 and c.json()["error"]["code"] == "integrity_failed"
    st = (await client.get(f"/api/v1/transfers/{t['id']}", headers=mt)).json()
    assert st["files"][0]["received_bytes"] == 0 and st["status"] == "uploading"


async def test_zip_multi_and_folder_structure(client, user):
    files = [("dir/a.txt", b"AAAA"), ("dir/sub/b.txt", b"BB" * 100), ("empty.txt", b"")]
    t = await make_transfer(client, user, files)
    r = await client.get(f"/api/v1/d/{token_of(t)}/zip")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert z.testzip() is None
    assert {n: z.read(n) for n in z.namelist()} == dict(files)


async def test_path_traversal_rejected(client, user):
    for bad in ("../../etc/passwd", "/etc/passwd", "a/../../b"):
        r = await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "x", "size": 1, "relative_path": bad}]})
        assert r.status_code == 422, bad
    r = await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "x", "size": 1}, {"name": "x", "size": 1}]})
    assert r.status_code == 201
    assert [f["relative_path"] for f in r.json()["files"]] == ["x", "x (1)"]


async def test_password_and_download_limit(client, user):
    t = await make_transfer(client, user, [("a", b"hello")], password="secret1", max_downloads=1)
    tok = token_of(t)
    locked = (await client.get(f"/api/v1/d/{tok}")).json()
    assert locked["password_required"] and locked["files"] is None
    fid = (await client.get(f"/api/v1/transfers/{t['id']}", headers=user)).json()["files"][0]["id"]
    assert (await client.get(f"/api/v1/d/{tok}/files/{fid}")).status_code == 401
    assert (await client.post(f"/api/v1/d/{tok}/unlock", json={"password": "nope"})).status_code == 403
    dl = (await client.post(f"/api/v1/d/{tok}/unlock", json={"password": "secret1"})).json()["download_token"]
    ok = await client.get(f"/api/v1/d/{tok}/files/{fid}", params={"dl": dl})
    assert ok.status_code == 200 and ok.content == b"hello"
    again = await client.get(f"/api/v1/d/{tok}/files/{fid}", params={"dl": dl})
    assert again.status_code == 410 and again.json()["error"]["code"] == "download_limit_reached"


async def test_concurrent_quota_never_exceeded(client, user):
    # cuota 100000: 20 solicitudes de 15000 -> como máximo 6 (90000) tienen éxito
    async def one(i):
        return await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": f"f{i}", "size": 15000}]})
    res = await asyncio.gather(*(one(i) for i in range(20)))
    codes = [r.status_code for r in res]
    assert codes.count(201) == 6 and codes.count(507) == 14
    s = (await client.get("/api/v1/admin/storage", headers=await _admin(client))).json()
    assert s["reserved_bytes"] == 90000 and s["used_bytes"] == 0


async def _admin(client):
    r = await client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "admin-password-123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def test_cancel_releases_reservation(client, user):
    adm = await _admin(client)
    r = await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "a", "size": 50000}]})
    t = r.json()
    assert (await client.get("/api/v1/admin/storage", headers=adm)).json()["reserved_bytes"] == 50000
    assert (await client.delete(f"/api/v1/transfers/{t['id']}", headers={"X-Manage-Token": t["manage_token"]})).status_code == 204
    s = (await client.get("/api/v1/admin/storage", headers=adm)).json()
    assert s["reserved_bytes"] == 0 and s["used_bytes"] == 0


async def test_expiry_blocks_immediately_then_worker_deletes_and_frees(client, user):
    adm = await _admin(client)
    t = await make_transfer(client, user, [("a", DATA[:5000])])
    tok = token_of(t)
    assert (await client.get("/api/v1/admin/storage", headers=adm)).json()["used_bytes"] == 5000
    assert (STORAGE / "objects" / t["id"]).is_dir()
    await sql("UPDATE transfers SET expires_at = now() - interval '1 second' WHERE id = :i", i=t["id"])
    r = await client.get(f"/api/v1/d/{tok}")      # bloqueada antes de que corra el worker
    assert r.status_code == 410 and r.json()["error"]["code"] == "transfer_expired"
    assert (STORAGE / "objects" / t["id"]).is_dir()
    summary = await cleanup.run_cleanup()
    assert summary["expired"] == 1 and summary["purged"] == 1
    assert not (STORAGE / "objects" / t["id"]).exists()
    s = (await client.get("/api/v1/admin/storage", headers=adm)).json()
    assert s["used_bytes"] == 0
    stats = (await client.get("/api/v1/admin/stats", headers=adm)).json()
    assert stats["daily"][0]["bytes_freed"] == 5000
    assert (await cleanup.run_cleanup())["purged"] == 0   # idempotente: no resta dos veces
    assert (await client.get("/api/v1/admin/storage", headers=adm)).json()["used_bytes"] == 0


async def test_extension_capped_at_30_days_from_completion(client, user):
    t = await make_transfer(client, user, [("a", b"x")])
    ok = await client.patch(f"/api/v1/transfers/{t['id']}", headers=user, json={"expires_in_seconds": 2592000})
    assert ok.status_code == 200
    # simular que ya pasaron 10 días desde la finalización: 30d desde hoy superaría el tope
    await sql("UPDATE transfers SET completed_at = now() - interval '10 days', "
              "hard_expires_at = now() + interval '20 days' WHERE id = :i", i=t["id"])
    clamped = await client.patch(f"/api/v1/transfers/{t['id']}", headers=user, json={"expires_in_seconds": 2592000})
    j = clamped.json()
    assert clamped.status_code == 200 and j["expiration_clamped"] is True and j["expires_at"] == j["hard_expires_at"]
    # una vez superado el tope absoluto ya no hay nada que extender
    await sql("UPDATE transfers SET hard_expires_at = now() - interval '1 second' WHERE id = :i", i=t["id"])
    bad = await client.patch(f"/api/v1/transfers/{t['id']}", headers=user, json={"expires_in_seconds": 86400})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "expiration_exceeds_limit"
    invalid = await client.patch(f"/api/v1/transfers/{t['id']}", headers=user, json={"expires_in_seconds": 12345})
    assert invalid.status_code == 422


async def test_abandoned_upload_cleanup(client, user):
    adm = await _admin(client)
    r = await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "a", "size": 30000}]})
    t = r.json()
    await client.put(f"/api/v1/uploads/{t['files'][0]['id']}", headers={"X-Manage-Token": t["manage_token"], "Upload-Offset": "0"}, content=b"z" * 10000)
    assert (STORAGE / "objects" / t["id"] / f"{t['files'][0]['id']}.part").exists()
    await sql("UPDATE transfers SET last_activity_at = now() - interval '48 hours'")
    summary = await cleanup.run_cleanup()
    assert summary["abandoned"] == 1 and summary["purged"] == 1
    assert not (STORAGE / "objects" / t["id"]).exists()
    assert (await client.get("/api/v1/admin/storage", headers=adm)).json()["reserved_bytes"] == 0


async def test_disk_unmounted_blocks_and_does_not_fake_delete(client, user):
    t = await make_transfer(client, user, [("a", b"hello")])
    marker = STORAGE / ".transfer-storage-marker"
    marker.unlink()
    try:
        r = await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "b", "size": 1}]})
        assert r.status_code == 503 and r.json()["error"]["code"] == "storage_unavailable"
        assert (await client.get("/health/ready")).status_code == 503
        fid = (await client.get(f"/api/v1/d/{token_of(t)}")).json()["files"][0]["id"]
        assert (await client.get(f"/api/v1/d/{token_of(t)}/files/{fid}")).status_code == 503
        await sql("UPDATE transfers SET expires_at = now() - interval '1 second'")
        s = await cleanup.run_cleanup()
        assert s["purged"] == 0 and s["purge_failed"] == 1       # NO se marca como eliminado
        row = (await sql("SELECT physical_deleted_at, delete_attempts FROM transfers"))[0]
        assert row[0] is None and row[1] == 1
    finally:
        marker.write_text("ok")
    s = await cleanup.run_cleanup()                                # reintento tras remontar
    assert s["purged"] == 1


async def test_orphans_removed_but_foreign_files_untouched(client, user):
    import uuid
    orphan = STORAGE / "objects" / str(uuid.uuid4()); orphan.mkdir(parents=True); (orphan / "x.bin").write_bytes(b"1" * 10)
    foreign = STORAGE / "objects" / "mis-fotos"; foreign.mkdir(); (foreign / "f.jpg").write_bytes(b"keep")
    outside = STORAGE / "lost+found"; outside.mkdir(); (outside / "k").write_text("keep")
    s = await cleanup.run_cleanup()
    assert s["orphans_removed"] == 1 and s["foreign_entries_ignored"] == 1
    assert not orphan.exists() and (foreign / "f.jpg").exists() and (outside / "k").exists()


async def test_reconcile_fixes_drift(client, user):
    adm = await _admin(client)
    await make_transfer(client, user, [("a", b"hello")])
    await sql("UPDATE storage_state SET used_bytes = 999999, reserved_bytes = 12345")
    r = await cleanup.reconcile()
    assert r["drift"] == (5 - 999999, -12345)
    s = (await client.get("/api/v1/admin/storage", headers=adm)).json()
    assert s["used_bytes"] == 5 and s["reserved_bytes"] == 0


async def test_idempotency_key(client, user):
    body = {"files": [{"name": "a", "size": 100}]}
    h = {**user, "Idempotency-Key": "abc-123"}
    r1 = await client.post("/api/v1/transfers", headers=h, json=body)
    r2 = await client.post("/api/v1/transfers", headers=h, json=body)
    assert r1.status_code == 201 and r2.status_code == 200 and r1.json()["id"] == r2.json()["id"]
    s = (await client.get("/api/v1/admin/storage", headers=await _admin(client))).json()
    assert s["reserved_bytes"] == 100


@pytest.mark.parametrize("same_owner", [True, False])
async def test_concurrent_transfer_creation_with_same_key(client, user, admin, same_owner):
    headers = {"Idempotency-Key": "simultaneous-upload", "X-Client-Platform": "ios"}
    body = {"files": [{"name": "a.bin", "size": 80000}]}
    responses = await asyncio.gather(
        client.post("/api/v1/transfers", headers={**user, **headers}, json=body),
        client.post("/api/v1/transfers", headers={**(user if same_owner else admin), **headers}, json=body),
    )
    created = next(r for r in responses if r.status_code == 201)
    repeated = next(r for r in responses if r is not created)
    if same_owner:
        assert repeated.status_code == 200
        assert repeated.json()["id"] == created.json()["id"]
        assert repeated.json()["files"] == created.json()["files"]
        assert "manage_token" not in repeated.json()
    else:
        assert repeated.status_code == 409
        assert repeated.json()["error"]["code"] == "idempotency_conflict"
    assert (await sql("SELECT reserved_bytes FROM storage_state")) == [(80000,)]


async def test_limits_and_expiration_validation(client, user):
    assert (await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "a", "size": 80001}]})).status_code == 413
    assert (await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "a", "size": 1}], "expires_in_seconds": 99999999})).status_code == 422


async def test_admin_cannot_exceed_physical_quota_or_30_days(client, admin):
    r = await client.put("/api/v1/admin/settings", headers=admin, json={"max_storage_bytes": 10**18})
    assert r.status_code == 422 and r.json()["error"]["code"] == "exceeds_physical_quota"
    r = await client.put("/api/v1/admin/settings", headers=admin, json={"allowed_expirations": [3600, 31 * 86400]})
    assert r.status_code == 422
    r = await client.put("/api/v1/admin/settings", headers=admin, json={"allowed_expirations": [3600, 86400], "default_expiration_seconds": 86400})
    assert r.status_code == 200 and r.json()["allowed_expirations"] == [3600, 86400]


async def test_permissions_isolation(client, user, admin):
    t = await make_transfer(client, user, [("a", b"x")])
    other = await client.post("/api/v1/admin/users", headers=admin, json={"email": "o@example.com", "password": "other-password-1"})
    login = await client.post("/api/v1/auth/login", json={"email": "o@example.com", "password": "other-password-1"})
    oh = {"Authorization": f"Bearer {login.json()['access_token']}"}
    assert (await client.get(f"/api/v1/transfers/{t['id']}", headers=oh)).status_code == 404
    assert (await client.delete(f"/api/v1/transfers/{t['id']}", headers=oh)).status_code == 404
    assert (await client.get("/api/v1/admin/storage", headers=oh)).status_code == 403
    assert (await client.get("/api/v1/admin/storage")).status_code == 401
    assert (await client.get(f"/api/v1/transfers/{t['id']}", headers=admin)).status_code == 200


async def test_manual_delete_blocks_and_removes_files(client, user):
    t = await make_transfer(client, user, [("a", b"hello")])
    assert (await client.delete(f"/api/v1/transfers/{t['id']}", headers=user)).status_code == 204
    assert not (STORAGE / "objects" / t["id"]).exists()
    r = await client.get(f"/api/v1/d/{token_of(t)}")
    assert r.status_code == 410 and r.json()["error"]["code"] == "transfer_deleted"


async def test_guest_upload_when_enabled(client, admin):
    await client.put("/api/v1/admin/settings", headers=admin, json={"allow_guest_uploads": True})
    t = await make_transfer(client, {}, [("a", b"guest")])
    assert t["status"] == "active"
    assert (await client.get(f"/api/v1/transfers/{t['id']}")).status_code == 401
    assert (await client.get(f"/api/v1/transfers/{t['id']}", headers={"X-Manage-Token": "wrong"})).status_code == 404


async def test_symlink_in_storage_not_followed(client, user):
    t = await make_transfer(client, user, [("a", b"hello")])
    secret = STORAGE / "secret.txt"; secret.write_text("TOP-SECRET")
    info = (await client.get(f"/api/v1/d/{token_of(t)}")).json()
    fid = info["files"][0]["id"]
    p = STORAGE / "objects" / t["id"] / f"{fid}.bin"
    p.unlink(); p.symlink_to(secret)
    r = await client.get(f"/api/v1/d/{token_of(t)}/files/{fid}")
    assert r.status_code == 503 and b"TOP-SECRET" not in r.content


async def test_recipient_email_lists_sender_files_and_sizes(client, user):
    a, b = os.urandom(2048), os.urandom(5000)
    await make_transfer(client, user, [("informe.pdf", a), ("foto.jpg", b)], title="Entrega",
                        message="Revisa esto", sender_name="Ana Pérez", recipient_email="dest@example.com")
    rows = await sql("SELECT to_addr, subject, body FROM email_outbox WHERE to_addr = 'dest@example.com'")
    assert len(rows) == 1
    to, subject, body = rows[0]
    assert "Ana Pérez" in subject and "Ana Pérez" in body
    assert "informe.pdf (2.0 KB)" in body and "foto.jpg (4.9 KB)" in body
    assert "6.9 KB en total" in body and "Revisa esto" in body
    assert "/d/" in body and "Disponible hasta" in body
