from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.api.auth_routes import router as auth_router
from app.api.clinician_routes import router as clinician_router
from app.api.extras_routes import router as extras_router
from app.api.patient_routes import router as patient_router
from app.api.sim_routes import router as sim_router
from app.api.sources_routes import router as sources_router
from app.config import settings
from app.db import get_engine, get_session_factory, init_db
from app.integrations.sources_config import load_reference_sources
from app.web.routes import router as web_router
from seed.seed_data import ensure_seeded

STATIC_DIR = Path(__file__).resolve().parent / "web" / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    load_reference_sources()
    engine = get_engine()
    init_db(engine)
    factory = get_session_factory()
    with factory() as db:
        ensure_seeded(db)
    yield


def _ensure_bootstrap_once() -> None:
    load_reference_sources()
    engine = get_engine()
    init_db(engine)
    factory = get_session_factory()
    with factory() as db:
        ensure_seeded(db)


def create_app() -> FastAPI:
    application = FastAPI(title="Rejoy", lifespan=lifespan)
    bootstrapped = False

    @application.middleware("http")
    async def ensure_ready_middleware(request, call_next):
        nonlocal bootstrapped
        if not bootstrapped and request.url.path not in ("/health",):
            _ensure_bootstrap_once()
            bootstrapped = True
        elif not bootstrapped and request.url.path == "/health":
            _ensure_bootstrap_once()
            bootstrapped = True
        return await call_next(request)

    @application.get("/health")
    def health() -> dict[str, str]:
        olostep_status = "configured" if settings.olostep_api_key else "not_configured"
        return {"status": "ok", "olostep": olostep_status}

    application.mount("/static", StaticFiles(directory=str(STATIC_DIR), check_dir=False), name="static")
    application.include_router(auth_router)
    application.include_router(patient_router)
    application.include_router(clinician_router)
    application.include_router(extras_router)
    application.include_router(sim_router)
    application.include_router(sources_router)
    application.include_router(web_router)

    return application


app = create_app()
