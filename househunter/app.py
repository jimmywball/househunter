"""FastAPI application factory — mounts all routers and lifecycle hooks."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
import os

from househunter.config import settings
from househunter.database import init_db
from househunter.api.properties import router as properties_router
from househunter.api.profiles import router as profiles_router
from househunter.ui.routes import router as ui_router
from househunter.scheduler import create_scheduler


logging.basicConfig(
    level=logging.DEBUG if settings.app_debug else logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown logic."""
    # Create DB tables on first run
    await init_db()
    logger.info("Database initialized")

    # Start background scheduler
    scheduler = create_scheduler()
    scheduler.start()
    logger.info("Scheduler started")

    # Run first scrape immediately on startup (non-blocking)
    from househunter.scheduler import job_scrape_all
    import asyncio
    asyncio.create_task(job_scrape_all())
    logger.info("Initial scrape queued")

    yield

    scheduler.shutdown(wait=False)
    logger.info("Scheduler shut down")


def create_app() -> FastAPI:
    app = FastAPI(
        title="HouseHunter — Akiya Scout",
        description="Find vacant Japanese properties before the aggregators.",
        version="0.1.0",
        lifespan=lifespan,
    )

    # Static files
    static_dir = os.path.join(os.path.dirname(__file__), "ui", "static")
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    # API routers
    app.include_router(properties_router)
    app.include_router(profiles_router)

    # UI (last — catches /)
    app.include_router(ui_router)

    return app


app = create_app()
