import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from starlette.datastructures import MutableHeaders
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from . import metrics
from .config import API_VERSION, SERVER_VERSION, get_settings
from .db import SessionLocal
from .errors import install_error_handlers
from .models import StorageState, User
from .routers import admin, auth, integrations, public, system, transfers
from .security import hash_password

settings = get_settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("app")


async def bootstrap() -> None:
    async with SessionLocal() as s:
        await s.execute(insert(StorageState).values(id=1, used_bytes=0, reserved_bytes=0).on_conflict_do_nothing())
        has_admin = (await s.execute(select(User.id).where(User.role == "admin").limit(1))).first()
        if not has_admin and settings.admin_email and settings.admin_password:
            s.add(User(email=settings.admin_email.lower(), role="admin", email_verified=True,
                       password_hash=await hash_password(settings.admin_password), display_name="Administrator"))
            log.info("Initial administrator created: %s", settings.admin_email)
        await s.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    await bootstrap()
    yield


app = FastAPI(title=f"{settings.app_name} API", version=SERVER_VERSION, lifespan=lifespan,
              docs_url="/api/v1/docs", redoc_url=None, openapi_url="/api/v1/openapi.json")
install_error_handlers(app)


class SecurityHeaders:
    """Middleware ASGI puro (BaseHTTPMiddleware interfiere con respuestas en streaming)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def wrapped(message):
            if message["type"] == "http.response.start":
                metrics.API_REQUESTS.labels(scope["method"], f"{message['status'] // 100}xx").inc()
                h = MutableHeaders(scope=message)
                h.setdefault("X-Content-Type-Options", "nosniff")
                h.setdefault("X-API-Version", API_VERSION)
                h.setdefault("Referrer-Policy", "no-referrer")
            await send(message)

        await self.app(scope, receive, wrapped)


app.add_middleware(SecurityHeaders)


for r in (system.router, auth.router, transfers.router, public.router, admin.router, integrations.router):
    app.include_router(r)
