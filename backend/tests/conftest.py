import os
import shutil
import tempfile
from pathlib import Path

STORAGE = Path(os.environ.get("STORAGE_CONTAINER_PATH") or tempfile.mkdtemp(prefix="transfer-test-"))
(STORAGE / ".transfer-storage-marker").write_text("ok")
os.environ.update({
    "SECRET_KEY": "x" * 48,
    "DB_NULL_POOL": "1",
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", "postgresql+asyncpg://transfer:transfer@127.0.0.1:55433/transfer"),
    "REDIS_URL": os.environ.get("TEST_REDIS_URL", "redis://127.0.0.1:56380/0"),
    "STORAGE_CONTAINER_PATH": str(STORAGE),  # evita doble import (tests.conftest vs conftest)
    "MAX_STORAGE_BYTES": "100000",       # cuota diminuta: nunca se llena el disco real
    "MIN_FREE_DISK_BYTES": "1000",
    "CHUNK_MAX_BYTES": "50000",
    "MAX_FILE_BYTES": "80000",
    "MAX_TRANSFER_BYTES": "90000",
    "ORPHAN_GRACE_MINUTES": "0",
    "RATE_LIMIT_ENABLED": "false",
    "ADMIN_EMAIL": "admin@example.com",
    "ADMIN_PASSWORD": "admin-password-123",
})

import pytest, pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import engine  # noqa: E402
from app.main import app, bootstrap  # noqa: E402


@pytest_asyncio.fixture(autouse=True)
async def clean():
    async with engine.begin() as c:
        await c.execute(text("TRUNCATE transfers, users, app_settings, audit_log, daily_stats, storage_state, email_outbox, user_tokens, events, deliveries, webhooks, api_keys, devices, abuse_reports CASCADE"))
    import app.deps as deps
    import redis.asyncio as aioredis
    tmp = aioredis.from_url(os.environ["REDIS_URL"])
    await tmp.flushdb()
    await tmp.aclose()
    deps._redis = None  # se recrea dentro del loop del test
    shutil.rmtree(STORAGE / "objects", ignore_errors=True)
    (STORAGE / ".transfer-storage-marker").write_text("ok")
    await bootstrap()
    yield


@pytest_asyncio.fixture
async def client():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def admin(client):
    r = await client.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "admin-password-123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest_asyncio.fixture
async def user(client, admin):
    r = await client.post("/api/v1/admin/users", headers=admin,
                          json={"email": "u@example.com", "password": "user-password-123"})
    assert r.status_code == 201
    r = await client.post("/api/v1/auth/login", json={"email": "u@example.com", "password": "user-password-123"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def make_transfer(client, headers, files, **kw):
    """Crea y sube por completo. files: lista de (nombre, bytes)."""
    import hashlib
    body = {"files": [{"name": n, "size": len(d), "sha256": hashlib.sha256(d).hexdigest()} for n, d in files], **kw}
    r = await client.post("/api/v1/transfers", headers=headers, json=body)
    assert r.status_code == 201, r.text
    t = r.json()
    mt = {"X-Manage-Token": t["manage_token"]}
    for meta, (_, data) in zip(t["files"], files):
        for off in range(0, max(len(data), 1), 30000):
            if not data:
                break
            rr = await client.put(f"/api/v1/uploads/{meta['id']}", headers={**mt, "Upload-Offset": str(off)},
                                  content=data[off:off + 30000])
            assert rr.status_code == 204, rr.text
    r = await client.post(f"/api/v1/transfers/{t['id']}/complete", headers=mt)
    assert r.status_code == 200, r.text
    return r.json() | {"manage_token": t["manage_token"]}


def token_of(t):
    return t["public_url"].rsplit("/", 1)[-1]


def pytest_collection_modifyitems(items):
    for item in items:  # todos los tests comparten un único event loop (pool de conexiones asyncpg)
        item.add_marker(pytest.mark.asyncio(loop_scope="session"))
