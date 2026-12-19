from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.core.clock import DEFAULT_SIM_NOW, parse_dt
from app.db import build_engine, build_session_factory, init_db, reset_engine_cache
from seed.seed_data import ensure_seeded

EXPECTED_DIR = Path(__file__).resolve().parent.parent / "seed" / "expected"


@pytest.fixture
def sim_now():
    return parse_dt(DEFAULT_SIM_NOW)


@pytest.fixture
def db_session(tmp_path, monkeypatch) -> Session:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    db_file = tmp_path / "test_rehabtrack.db"
    engine = build_engine(f"sqlite:///{db_file}")
    init_db(engine)
    factory = build_session_factory(engine)
    db = factory()
    ensure_seeded(db)
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


@pytest.fixture
def make_fresh_db(tmp_path, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    counter = 0
    created: list[tuple[Session, object]] = []

    def _create() -> Session:
        nonlocal counter
        counter += 1
        db_file = tmp_path / f"perm_{counter}.db"
        engine = build_engine(f"sqlite:///{db_file}")
        init_db(engine)
        factory = build_session_factory(engine)
        db = factory()
        ensure_seeded(db)
        created.append((db, engine))
        return db

    yield _create

    for db, engine in created:
        db.close()
        engine.dispose()


@pytest.fixture
def clean_app_env(tmp_path, monkeypatch):
    from app.api.auth_routes import reset_login_rate_limits

    db_file = tmp_path / "app_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")
    monkeypatch.setenv("SESSION_SECRET", "test-session-secret-not-for-prod")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OLOSTEP_API_KEY", raising=False)
    monkeypatch.delenv("APP_LOGIN_USERNAME", raising=False)
    monkeypatch.delenv("APP_LOGIN_PASSWORD", raising=False)
    monkeypatch.delenv("APP_LOGIN_USERNAME_HASH", raising=False)
    monkeypatch.delenv("APP_LOGIN_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.delenv("VERCEL_URL", raising=False)
    reset_login_rate_limits()
    reset_engine_cache()
    yield db_file
    reset_login_rate_limits()
    reset_engine_cache()


@pytest.fixture
def meera_expected() -> dict:
    with (EXPECTED_DIR / "meera_wed.json").open("r", encoding="utf-8") as f:
        return json.load(f)
