from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.config import settings
from app.db import get_engine, get_session_factory, init_db
from seed.seed_data import ensure_seeded


@asynccontextmanager
async def lifespan(_: FastAPI):
    engine = get_engine()
    init_db(engine)
    factory = get_session_factory()
    with factory() as db:
        ensure_seeded(db)
    yield


def create_app() -> FastAPI:
    application = FastAPI(title="RehabTrack", lifespan=lifespan)

    @application.get("/health")
    def health() -> dict[str, str]:
        olostep_status = "configured" if settings.olostep_api_key else "not_configured"
        return {"status": "ok", "olostep": olostep_status}

    return application


app = create_app()
