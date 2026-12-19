from __future__ import annotations

import os
from collections.abc import Generator
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import NullPool, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

_UNSUPPORTED_LIBPQ_PARAMS = {
    "pgbouncer",
    "connection_limit",
    "pool_timeout",
    "schema",
    "statement_cache_size",
    "direct",
    "supa",
}


class Base(DeclarativeBase):
    pass


def normalize_database_url(url: str) -> str:
    rewritten = url
    if url.startswith("postgres://"):
        rewritten = "postgresql+psycopg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://"):
        rewritten = "postgresql+psycopg://" + url[len("postgresql://") :]
    elif url.startswith("postgresql+psycopg2://"):
        rewritten = "postgresql+psycopg://" + url[len("postgresql+psycopg2://") :]

    if not rewritten.startswith("postgresql+psycopg://"):
        return rewritten

    parts = urlsplit(rewritten)
    if not parts.query:
        return rewritten
    filtered = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() not in _UNSUPPORTED_LIBPQ_PARAMS]
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(filtered), parts.fragment))


def _is_serverless() -> bool:
    return bool(
        os.getenv("VERCEL")
        or os.getenv("VERCEL_ENV")
        or os.getenv("VERCEL_URL")
        or os.getenv("AWS_LAMBDA_FUNCTION_NAME")
    )


def build_engine(database_url: str | None = None) -> Engine:
    raw_url = database_url or settings.database_url
    url = normalize_database_url(raw_url)
    kwargs: dict = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["connect_args"] = {"prepare_threshold": None, "connect_timeout": 8}
        if _is_serverless():
            kwargs["poolclass"] = NullPool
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
