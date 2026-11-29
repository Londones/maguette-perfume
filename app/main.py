"""FastAPI entrypoint for Chez Maguette."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.config import get_settings
from app.database import expire_stale_reservations, init_db
from app.migrations import run_migrations
from app.notifications import ensure_vapid_keys
from app.routes import admin, shop, webhooks
from app.seed import seed_initial_data

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("maguette.app")

STATIC_DIR = Path(__file__).resolve().parent / "static"


async def _expiration_worker() -> None:
    while True:
        try:
            await asyncio.sleep(300)
            expired = expire_stale_reservations()
            if expired:
                logger.info("%d réservation(s) expirée(s) remise(s) en stock.", expired)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            logger.warning("Erreur dans la tâche d'expiration : %s", exc)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    init_db()
    seed_initial_data()
    run_migrations()
    expire_stale_reservations()
    ensure_vapid_keys()
    logger.info("Base SQLite prête : %s", settings.db_path)

    task = asyncio.create_task(_expiration_worker())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Chez Maguette", lifespan=lifespan)

settings = get_settings()
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
app.mount("/uploads", StaticFiles(directory=str(settings.uploads_dir)), name="uploads")

app.include_router(webhooks.router)
app.include_router(shop.router)
app.include_router(admin.router)
