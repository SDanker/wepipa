import asyncio
import hashlib
import os
import struct
import uuid

import pyotp
import pytest
from sqlalchemy import text

from app import crypto
from app.config import get_settings
from app.db import engine
from tests.conftest import STORAGE, make_transfer, token_of

S = get_settings()
BIG = os.urandom(200_000)   # pruebas unitarias: varios segmentos de 64 KiB, el último parcial
DATA = os.urandom(70_000)   # integración (límite de pruebas: 80 KB por archivo): dos segmentos


async def sql(q, **p):
    async with engine.begin() as c:
        res = await c.execute(text(q), p)
        return res.all() if res.returns_rows else []


def _stored(tid: str, fid: str, part: bool = False) -> bytes:
    return (STORAGE / "objects" / tid / f"{fid}.{'part' if part else 'bin'}").read_bytes()


# ---------------------------------------------------------------- unidades

async def test_segments_detect_tampering_truncation_and_swaps(tmp_path):
    fid = uuid.uuid4()
    c = crypto.FileCipher(crypto.new_file_key(fid), fid)
    (tmp_path / "p").write_bytes(c.stream_xor(BIG, 0))
    assert c.seal_part(tmp_path / "p", tmp_path / "b", len(BIG)) == hashlib.sha256(BIG).hexdigest()
    enc = (tmp_path / "b").read_bytes()
    assert len(enc) == crypto.encrypted_size(len(BIG))
    with open(tmp_path / "b", "rb") as fh:
        assert c.read(fh, 65530, 20, len(BIG)) == BIG[65530:65550]
        assert c.read(fh, 0, len(BIG), len(BIG)) == BIG

    flipped = bytearray(enc); flipped[70_000] ^= 1
    (tmp_path / "x").write_bytes(flipped)
    with pytest.raises(crypto.DecryptionError):
        c.sha256(tmp_path / "x", len(BIG))
    # eliminar el último segmento: el anterior no lleva la marca de "último"
    (tmp_path / "x").write_bytes(enc[:crypto.ENC_SEG])
    with open(tmp_path / "x", "rb") as fh, pytest.raises(crypto.DecryptionError):
        c.read(fh, 0, crypto.SEG, crypto.SEG)
    # la clave envuelta no sirve para otro archivo
    with pytest.raises(crypto.DecryptionError):
        crypto.FileCipher(crypto.new_file_key(fid), uuid.uuid4())


async def test_stream_is_seekable():
    fid = uuid.uuid4()
    c = crypto.FileCipher(crypto.new_file_key(fid), fid)
    whole = c.stream_xor(BIG, 0)
    for off in (1, 63, 64, 65, 65_537):
        assert c.stream_xor(BIG[off:off + 999], off) == whole[off:off + 999]


async def test_field_sealing():
    s = crypto.seal("JBSWY3DPEHPK3PXP", "totp")
    assert s.startswith("enc:v1:") and "JBSWY3DPEHPK3PXP" not in s
    assert crypto.unseal(s, "totp") == "JBSWY3DPEHPK3PXP"
    assert crypto.unseal("legacy-plain", "totp") == "legacy-plain"
    with pytest.raises(crypto.DecryptionError):
        crypto.unseal(s, "webhook")  # el propósito forma parte de los datos autenticados


# ---------------------------------------------------------------- integración

async def test_no_plaintext_on_disk_during_and_after_upload(client, user):
    marker = b"PLAINTEXT-MARKER-" * 2000
    r = await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "a.txt", "size": len(marker)}]})
    t = r.json(); fid = t["files"][0]["id"]; mt = {"X-Manage-Token": t["manage_token"]}
    await client.put(f"/api/v1/uploads/{fid}", headers={**mt, "Upload-Offset": "0"}, content=marker[:10_000])
    part = _stored(t["id"], fid, part=True)
    assert len(part) == 10_000 and b"PLAINTEXT-MARKER" not in part
    await client.put(f"/api/v1/uploads/{fid}", headers={**mt, "Upload-Offset": "10000"}, content=marker[10_000:])
    done = await client.post(f"/api/v1/transfers/{t['id']}/complete", headers=mt)
    assert done.status_code == 200 and done.json()["files"][0]["sha256"] == hashlib.sha256(marker).hexdigest()
    assert not (STORAGE / "objects" / t["id"] / f"{fid}.part").exists()
    stored = _stored(t["id"], fid)
    assert len(stored) == crypto.encrypted_size(len(marker)) and b"PLAINTEXT-MARKER" not in stored
    got = await client.get(f"/api/v1/d/{token_of(done.json())}/files/{fid}")
    assert got.content == marker and "x-accel-redirect" not in got.headers


async def test_tampered_file_is_rejected_at_completion(client, user):
    r = await client.post("/api/v1/transfers", headers=user, json={"files": [{"name": "a", "size": len(DATA)}]})
    t = r.json(); fid = t["files"][0]["id"]; mt = {"X-Manage-Token": t["manage_token"]}
    for off in (0, 35_000):
        await client.put(f"/api/v1/uploads/{fid}", headers={**mt, "Upload-Offset": str(off)}, content=DATA[off:off + 35_000])
    # simula un .bin ya sellado y luego alterado en el disco
    p = STORAGE / "objects" / t["id"] / f"{fid}.part"
    fake = STORAGE / "objects" / t["id"] / f"{fid}.bin"
    fake.write_bytes(os.urandom(crypto.encrypted_size(len(DATA))))
    p.unlink()
    c = await client.post(f"/api/v1/transfers/{t['id']}/complete", headers=mt)
    assert c.status_code == 409 and c.json()["error"]["code"] == "integrity_failed"
    assert not fake.exists()


async def test_purge_destroys_file_keys(client, user):
    t = await make_transfer(client, user, [("a", DATA[:60_000])])
    assert (await sql("SELECT count(*) FROM transfer_files WHERE enc_key IS NOT NULL"))[0][0] == 1
    assert (await client.delete(f"/api/v1/transfers/{t['id']}", headers=user)).status_code == 204
    assert (await sql("SELECT count(*) FROM transfer_files WHERE enc_key IS NOT NULL"))[0][0] == 0


async def test_legacy_unencrypted_files_still_download(client, user, monkeypatch):
    monkeypatch.setattr(S, "encrypt_files", False)
    t = await make_transfer(client, user, [("a", DATA[:60_000]), ("b", DATA[:10])])
    fid = t["files"][0]["id"]
    assert _stored(t["id"], fid) == DATA[:60_000]
    assert (await sql("SELECT count(*) FROM transfer_files WHERE enc_key IS NOT NULL"))[0][0] == 0
    r = await client.get(f"/api/v1/d/{token_of(t)}/files/{fid}", headers={"Range": "bytes=50000-50009"})
    assert r.status_code == 206 and r.content == DATA[50000:50010]
    assert (await client.get(f"/api/v1/d/{token_of(t)}/zip")).status_code == 200


async def test_clamav_receives_decrypted_content(client, user, monkeypatch):
    from app.services import clamav
    received = bytearray()

    async def handle(reader, writer):
        await reader.readexactly(10)
        while (n := struct.unpack(">I", await reader.readexactly(4))[0]):
            received.extend(await reader.readexactly(n))
        writer.write(b"stream: OK\0"); await writer.drain(); writer.close()
    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    monkeypatch.setattr(S, "clamav_enabled", True)
    monkeypatch.setattr(clamav.settings, "clamav_host", "127.0.0.1")
    monkeypatch.setattr(clamav.settings, "clamav_port", server.sockets[0].getsockname()[1])
    await make_transfer(client, user, [("a", DATA[:60_000])])
    server.close()
    assert bytes(received) == DATA[:60_000]


async def test_download_token_invalidated_when_password_changes(client, user):
    t = await make_transfer(client, user, [("a", b"hello")], password="secret1")
    tok = token_of(t)
    dl = (await client.post(f"/api/v1/d/{tok}/unlock", json={"password": "secret1"})).json()["download_token"]
    assert not (await client.get(f"/api/v1/d/{tok}", headers={"X-Download-Token": dl})).json()["password_required"]
    await client.patch(f"/api/v1/transfers/{t['id']}", headers=user, json={"password": "another-pass"})
    assert (await client.get(f"/api/v1/d/{tok}", headers={"X-Download-Token": dl})).json()["password_required"]


async def test_totp_and_webhook_secrets_encrypted_in_db(client, admin, monkeypatch):
    setup = (await client.post("/api/v1/auth/2fa/setup", headers=admin)).json()
    stored = (await sql("SELECT totp_secret FROM users WHERE email = 'admin@example.com'"))[0][0]
    assert stored.startswith("enc:v1:") and setup["secret"] not in stored
    code = pyotp.TOTP(setup["secret"]).now()
    codes = (await client.post("/api/v1/auth/2fa/enable", headers=admin, json={"code": code})).json()["recovery_codes"]
    hashes = (await sql("SELECT recovery_hashes FROM users WHERE email = 'admin@example.com'"))[0][0]
    assert hashlib.sha256(codes[0].encode()).hexdigest() not in hashes  # HMAC con clave, no SHA-256 simple

    from app.services import webhooks
    monkeypatch.setattr(webhooks.settings, "webhook_allow_private", True)
    wh = (await client.post("/api/v1/admin/webhooks", headers=admin, json={"name": "n", "url": "http://n.local/h"})).json()
    stored = (await sql("SELECT secret FROM webhooks"))[0][0]
    assert stored.startswith("enc:v1:") and wh["secret"] not in stored


async def test_legacy_recovery_code_hash_still_accepted(client, admin):
    setup = (await client.post("/api/v1/auth/2fa/setup", headers=admin)).json()
    await client.post("/api/v1/auth/2fa/enable", headers=admin, json={"code": pyotp.TOTP(setup["secret"]).now()})
    await sql("UPDATE users SET recovery_hashes = CAST(:h AS jsonb) WHERE email = 'admin@example.com'",
              h=f'["{hashlib.sha256(b"old-code").hexdigest()}"]')
    cred = {"email": "admin@example.com", "password": "admin-password-123"}
    assert (await client.post("/api/v1/auth/login", json={**cred, "totp_code": "old-code"})).status_code == 200
    assert (await client.post("/api/v1/auth/login", json={**cred, "totp_code": "old-code"})).status_code == 401


async def test_received_listing_requires_verified_email(client, user, admin):
    await client.post("/api/v1/admin/users", headers=admin, json={"email": "dest@example.com", "password": "dest-password-12"})
    await sql("UPDATE users SET email_verified = false WHERE email = 'dest@example.com'")
    await make_transfer(client, user, [("a", b"hola")], recipient_email="dest@example.com")
    assert (await sql("SELECT count(*) FROM events WHERE type = 'transfer.received'"))[0][0] == 0
    login = await client.post("/api/v1/auth/login", json={"email": "dest@example.com", "password": "dest-password-12"})
    dh = {"Authorization": f"Bearer {login.json()['access_token']}"}
    r = await client.get("/api/v1/transfers?role=received", headers=dh)
    assert r.status_code == 403 and r.json()["error"]["code"] == "email_not_verified"
