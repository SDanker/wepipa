"""Worker independiente: limpieza cada CLEANUP_INTERVAL_SECONDS. Se recupera solo tras reinicios,
porque todo el estado pendiente vive en PostgreSQL (nada depende de memoria)."""
import asyncio
import logging
import signal
import time

from .config import get_settings
from .deps import get_redis
from .main import bootstrap
from .services import cleanup, mail

settings = get_settings()
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s worker %(message)s")
log = logging.getLogger("worker")
FULL_EVERY_SECONDS = 3600


async def main() -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    await bootstrap()
    redis = get_redis()
    last_full = 0.0
    failures = 0
    log.info("started, interval=%ss", settings.cleanup_interval_seconds)
    while not stop.is_set():
        started = time.time()
        full = started - last_full >= FULL_EVERY_SECONDS
        try:
            summary = await cleanup.run_cleanup(full=full)
            summary["mail"] = await mail.process_outbox()
            if full:
                await mail.purge_old(settings.record_retention_days)
            if full:
                last_full = started
            failures = 0
            await redis.hset("worker:status", mapping={
                "last_run_ts": started, "ok": 1, "last_summary": str(summary), "consecutive_failures": 0})
            if any(summary.get(k) for k in ("expired", "abandoned", "purged", "purge_failed", "orphans_removed")):
                log.info("cycle %s", summary)
        except Exception as exc:  # noqa: BLE001
            failures += 1
            log.exception("cleanup cycle failed")
            try:
                await redis.hset("worker:status", mapping={
                    "last_run_ts": started, "ok": 0, "last_error": f"{type(exc).__name__}: {exc}"[:300],
                    "consecutive_failures": failures})
            except Exception:  # noqa: BLE001
                pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=settings.cleanup_interval_seconds)
        except asyncio.TimeoutError:
            pass
    log.info("stopped")


if __name__ == "__main__":
    asyncio.run(main())
