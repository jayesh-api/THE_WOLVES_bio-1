from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def build_engine(database_url: str | None = None) -> Engine:
    raw_url = database_url or settings.database_url
    url = normalize_database_url(raw_url)
    kwargs: dict = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_pre_ping"] = True
    return create_engine(url, **kwargs)


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, autocommit=False, future=True)


def init_db(engine: Engine) -> None:
    import app.models  # noqa: F401

    Base.metadata.create_all(bind=engine)


_default_engine: Engine | None = None
_default_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _default_engine
    if _default_engine is None:
        _default_engine = build_engine()
    return _default_engine


def get_session_factory() -> sessionmaker[Session]:
    global _default_session_factory
    if _default_session_factory is None:
        _default_session_factory = build_session_factory(get_engine())
    return _default_session_factory


def reset_engine_cache() -> None:
    global _default_engine, _default_session_factory
    if _default_engine is not None:
        _default_engine.dispose()
    _default_engine = None
    _default_session_factory = None


def get_db() -> Generator[Session, None, None]:
    factory = get_session_factory()
    db = factory()
    try:
        yield db
    finally:
        db.close()
