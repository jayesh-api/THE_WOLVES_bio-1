from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.auth_routes import router as auth_router
from app.api.clinician_routes import router as clinician_router
from app.api.patient_routes import router as patient_router
from app.api.sim_routes import router as sim_router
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

    application.include_router(auth_router)
    application.include_router(patient_router)
    application.include_router(clinician_router)
    application.include_router(sim_router)

    return application


app = create_app()
